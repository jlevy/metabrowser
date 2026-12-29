"""Shared fixtures and helpers extracted from ``tests/test_github_checkout.py``."""

from __future__ import annotations

import asyncio
import json
import os
import stat
import subprocess
import textwrap
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from metabrowser.builtin_plugins.github import pull_catalog, pull_markdown, pulls
from metabrowser.builtin_plugins.github.pull_record import (
    RECORD_REFRESH_OP_KIND,
)
from metabrowser.mirror_refresh import StoreTurn
from tests.checkout_replica import fingerprint
from tests.github_pull_fixture import (
    FETCHED_AT,
    HOSTILE_COMMENT,
    Origin,
    clone_checkout,
    files_scenario,
    install_fake_gh,
    ok,
    page,
)
from tests.golden_harness import Invocation, run_metab
from tests.loop_gate import HELD_POLL_S

REPO_ROOT = Path(__file__).resolve().parent.parent

HOSTILE_LINKS = json.loads(
    (REPO_ROOT / "tests" / "fixtures" / "inert-html-hostile-links.json").read_text(encoding="utf-8")
)

# How long a started refresh may take to queue on its store turn. It queues as soon as its
# task first runs, so this bounds only a stalled loop, not the work under test.
QUEUE_TIMEOUT_S = 5


async def _queued_at(turn: StoreTurn) -> None:
    """Wait until a job waits on *turn*, which a started refresh does only once its task runs.

    ``start_pull_refresh`` and ``POST pull-refresh`` answer ``started`` once the refresh is
    a task, before it has run, so asserting at once that it waits depends on scheduling
    (mb-4mq0). One that took the turn instead never waits, and fails here.
    """

    deadline = asyncio.get_running_loop().time() + QUEUE_TIMEOUT_S
    while not turn._waiting:  # pyright: ignore[reportPrivateUsage]
        assert asyncio.get_running_loop().time() < deadline, "no job queued on the store turn"
        await asyncio.sleep(HELD_POLL_S)


def _logging_tool(directory: Path, name: str, *, then: str | None) -> Path:
    """A *name* first on ``PATH`` that logs each call and its directory, then runs *then*.

    With *then* ``None`` it fails, as a ``gh`` that must never be asked does.
    """

    directory.mkdir(parents=True, exist_ok=True)
    log = directory / f"{name}-calls.log"
    tail = f'exec {then} "$@"' if then is not None else "exit 1"
    tool = directory / name
    tool.write_text(
        f'#!/bin/sh\nprintf "%s\\t%s\\t%s\\n" "$PWD" "${{GIT_DIR:-}}" "$*" >> {log}\n{tail}\n',
        encoding="utf-8",
    )
    tool.chmod(0o755)
    return log


def _calls(log: Path) -> list[str]:
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


# The routes a checkout's page asks for while its Pulls tab is never opened: the shell, the
# tree, and the Git tab's question, which the shell asks of every folder.
_UNOPENED = (
    "/view/",
    "/view/README.md",
    "/api/tree?depth=1",
    "/api/git/repo",
    "/api/source/status",
)

_REPORT = textwrap.dedent(
    """
    import asyncio, json, sys
    from pathlib import Path
    from metabrowser import server
    from metabrowser.cli.asgi_client import InProcessClient

    async def answer(routes):
        async with InProcessClient(server.app, label="shell") as client:
            return [(await client.get(route)) for route in routes]

    server._set_root_dir(Path(sys.argv[1]))
    answers = asyncio.run(answer(sys.argv[2:]))
    loaded = sorted(name for name in sys.modules if name.startswith("metabrowser."))
    sys.stdout.write(json.dumps({
        "status": [response.status_code for response in answers],
        "tab": 'data-tab="pulls"' in answers[0].text(),
        "loaded": loaded,
    }))
    """
)


@pytest.fixture
def read_only_checkout(
    tmp_path: Path, pull_origin: Origin, request: pytest.FixtureRequest
) -> Iterator[Path]:
    """A checkout whose every directory and file is read-only, put back for cleanup."""

    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    roots = [checkout]
    if getattr(request, "param", "main") == "linked":
        linked = tmp_path / "linked-checkout"
        subprocess.run(
            ["git", "-C", str(checkout), "worktree", "add", "--detach", str(linked)],
            check=True,
            capture_output=True,
        )
        roots.append(linked)
    entries = [entry for root in roots for entry in (root, *root.rglob("*"))]
    modes = {path: stat.S_IMODE(os.lstat(path).st_mode) for path in entries}
    for path in sorted(entries, key=lambda entry: len(entry.parts), reverse=True):
        if not path.is_symlink():
            path.chmod(modes[path] & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))
    try:
        yield roots[-1]
    finally:
        for path in sorted(entries, key=lambda entry: len(entry.parts)):
            if not path.is_symlink():
                path.chmod(modes[path])


def _api(root: Path, route: str, body: dict[str, Any] | None, request: Path) -> Invocation:
    if body is None:
        return run_metab(["api", route, "-C", str(root)])
    request.write_text(json.dumps(body) + "\n", encoding="utf-8")
    return run_metab(["api", route, "-C", str(root), "--data", str(request)])


def _hostile_scenario(origin: Origin) -> dict[str, Any]:
    """Pull request 10, every text of it hostile: title, body, branch names, labels, and a
    comment, a review, and a review comment, each carrying the comment and the link corpus."""

    answers = files_scenario(origin)
    # Each link in its own paragraph, so Markdown reads the second spelling as a link too.
    corpus = (
        HOSTILE_COMMENT
        + "\n\n"
        + "\n\n".join(
            f'<a href="{href}">{name}</a> [{name}]({href})'
            for name, href in {**HOSTILE_LINKS["refused"], **HOSTILE_LINKS["kept"]}.items()
        )
    )
    api = dict(answers["api"])
    base = "repos/octo/demo"
    pull = json.loads(json.dumps(api[f"{base}/pulls/10"]["body"]))
    pull["title"] = '<img src=x onerror="alert(1)"> <script>alert(2)</script>'
    pull["body"] = corpus
    pull["head"]["ref"] = '"><svg onload=alert(3)>'
    pull["labels"] = [{"name": "<b onmouseover=alert(4)>label</b>", "color": "ff0000"}]
    api[f"{base}/pulls/10"] = ok(f"{base}/pulls/10", pull)
    who = {"login": "<i>someone</i>"}
    comment = {
        "id": 1,
        "user": who,
        "body": corpus,
        "created_at": pull["created_at"],
        "updated_at": pull["updated_at"],
    }
    review = {
        "id": 2,
        "user": who,
        "body": corpus,
        "state": "COMMENTED",
        "submitted_at": pull["updated_at"],
        "commit_id": pull["head"]["sha"],
    }
    for path, body in (
        (page(f"{base}/issues/10/comments"), [comment]),
        (page(f"{base}/pulls/10/reviews"), [review]),
    ):
        api[path] = ok(path, body)
    return {**answers, "api": api}


_PARTS = ("body", "issue_comment/1", "review/2")


def _rendered(client: Any) -> dict[str, str]:
    answers = {
        part: client.get(f"/api/plugin/github/pull-markdown?number=10&part={part}")
        for part in _PARTS
    }
    for part, answer in answers.items():
        assert answer.status_code == 200, (part, answer.text)
    return {part: answer.json()["html"] for part, answer in answers.items()}


def _unhardened(record: dict[str, Any]) -> dict[str, str]:
    """The texts as KPress alone renders them, before the Markdown child's allowlist."""

    from metabrowser import kpress_adapter
    from metabrowser.builtin_plugins.github.pull_record import PullRecord

    parsed = PullRecord.model_validate(record)
    return {
        part: str(
            kpress_adapter.render_kpress_view(
                source_text=pull_markdown.part_text(parsed, part) or "",
                source_path=f"unhardened-{part.replace('/', '-')}.md",
                kind="markdown",
                view="document",
                ext=".md",
                mtime_hash=f"unhardened-{part}",
                size=0,
                include_toc="off",
                plain_code=True,
            )["html"]
        )
        for part in _PARTS
    }


def _idle_job_stand(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, origin: Origin, events: list[str]
) -> tuple[Any, asyncio.Event, asyncio.Event]:
    """A checkout with a store, whose job phases only note that they ran.

    The idle phase sets the first event and waits for the second, so a test can act
    while it runs.
    """
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github.served_pull import ServedPull, ServedPulls

    checkout = clone_checkout(origin, tmp_path / "checkout")
    repository = checkout_module._resolve(checkout, tmp_path / "home")  # pyright: ignore[reportPrivateUsage]
    assert repository is not None
    monkeypatch.setattr(ServedPulls, "git_dir", property(lambda _self: tmp_path / "store.git"))
    started, release = asyncio.Event(), asyncio.Event()

    async def prepare_idle(_state: Any, companion: ServedPull, _eager: Any) -> None:
        events.append(f"idle {companion.number} starts")
        started.set()
        try:
            await release.wait()
        except asyncio.CancelledError:
            events.append(f"idle {companion.number} cancelled")
            raise
        events.append(f"idle {companion.number} ends")

    async def prepare_foreground(
        _coordinator: Any, _state: Any, _repository: Any, companion: ServedPull
    ) -> str:
        events.append(f"comparison {companion.number}")
        return "done"

    async def refresh(companion: ServedPull, _asks: object) -> None:
        events.append(f"refresh {companion.number}")
        await asyncio.sleep(0.01)

    monkeypatch.setattr(checkout_module, "_prepare_idle", prepare_idle)
    monkeypatch.setattr(checkout_module, "_prepare_foreground", prepare_foreground)
    monkeypatch.setattr(ServedPull, "refresh", refresh)
    return repository, started, release


@pytest.fixture
def fresh_checkout_state(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.storage_lease import cache_use_scope

    # Successful pytest temporary directories may be removed and their names reused.
    monkeypatch.setattr(checkout_module, "_RESOLVED", {})
    monkeypatch.setattr(checkout_module, "_PULLS", {})
    # Several API calls exercise one browser session's held checkout and PR state.
    with cache_use_scope():
        yield


_REFRESH: str = "/api/plugin/github/pull-refresh"


class _Session:
    """One checkout served by one-shot ``--api`` commands, with every Git and gh call logged."""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, origin: Origin) -> None:
        from tests.golden_harness import isolate_cli

        self.home = isolate_cli(tmp_path, monkeypatch).home
        self.origin = origin
        self.tmp_path = tmp_path
        self.checkout = clone_checkout(origin, tmp_path / "checkout")
        for name, value in install_fake_gh(tmp_path, files_scenario(origin)).items():
            monkeypatch.setenv(name, value)
        monkeypatch.setattr("metabrowser.cache.acquire.remote_url_for", lambda _source: origin.url)
        self.monkeypatch = monkeypatch
        self.now(FETCHED_AT)
        real_git = subprocess.run(
            ["sh", "-c", "command -v git"], check=True, capture_output=True, text=True
        ).stdout.strip()
        self.git_log = _logging_tool(tmp_path / "git-bin", "git", then=real_git)
        monkeypatch.setattr(
            "metabrowser.git.process.git_executable", lambda: str(self.git_log.parent / "git")
        )
        self.request = tmp_path / "request.json"
        self.before = fingerprint(self.checkout)

    def now(self, moment: datetime) -> None:
        self.monkeypatch.setattr(pulls, "utc_now", lambda: moment)

    def post(self, body: dict[str, Any]) -> Invocation:
        answer = _api(self.checkout, _REFRESH, body, self.request)
        assert answer.exit_code == 0, answer.stderr
        return answer

    def after(self, body: dict[str, Any]) -> dict[str, Any]:
        from tests.test_cli_github_checkout_golden import (
            _after,  # pyright: ignore[reportPrivateUsage]
        )

        return _after(self.post(body))

    def get(self, route: str) -> Invocation:
        return _api(self.checkout, route, None, self.request)

    def gh(self) -> list[str]:
        from tests.github_pull_fixture import logged_gh_calls

        return logged_gh_calls(self.tmp_path)

    def git(self) -> list[str]:
        """Each Git call since the last ask, as its arguments."""
        calls = [line.split("\t", 2)[2] for line in _calls(self.git_log)]
        self.git_log.unlink(missing_ok=True)
        return calls

    def stamp(self, number: int) -> bytes:
        slug = self.state().pulls.slug
        row = pull_catalog.read_pull_op(self.home, slug, RECORD_REFRESH_OP_KIND, number)
        assert row is not None
        return row.body.encode("utf-8")

    def state(self) -> Any:
        from metabrowser.builtin_plugins.github import checkout as checkout_module

        (held,) = checkout_module._PULLS.values()  # pyright: ignore[reportPrivateUsage]
        return held

    def store_refs(self) -> list[str]:
        git_dir = self.state().pulls.git_dir
        assert git_dir is not None
        return subprocess.run(
            ["git", "--git-dir", str(git_dir), "for-each-ref", "--format=%(refname)"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.split()

    def attach_store(self) -> dict[str, Any]:
        """Records for 9 and 10 without a store, then the reader's Changes on 10 attaches one."""
        first = self.after({"number": 9, "retry": True})
        assert first["record"]["unavailable"]["comparison"] == "no_store"
        assert self.after({"number": 10, "retry": True})["last_refresh"]["outcome"] == "succeeded"
        assert self.gh()
        changes = self.after({"number": 10, "retry": True, "comparison": True})
        assert changes["comparison_route"] is not None, changes
        # The record is current, so the comparison is prepared from it without reading
        # GitHub a second time.
        assert self.gh() == []
        self.git()
        return first


def _subcommand(argv: str) -> str:
    words = argv.split()
    while words and (words[0].startswith("-") or words[0] in {"--git-dir"}):
        words = words[2:] if words[0] in {"-c", "-C", "--git-dir"} else words[1:]
    return words[0] if words else ""


def _push_unfetched_branches(origin: Origin, count: int) -> None:
    """Branches pushed after the checkout and its store fetched: one 64 KiB blob each."""
    from tests.github_pull_fixture import DEFAULT_BRANCH, git_env

    env = git_env(origin.path.parent)
    tip = subprocess.run(
        ["git", "--git-dir", str(origin.path), "rev-parse", f"refs/heads/{DEFAULT_BRANCH}"],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    ).stdout.strip()
    chunks: list[bytes] = []
    for index in range(count):
        data = os.urandom(64 * 1024)
        chunks.append(
            f"commit refs/heads/later-{index:04d}\n"
            f"committer Dev <dev@example.com> {1758110400 + index} +0000\n"
            f"data 6\nlater\nfrom {tip}\n"
            f"M 100644 inline later/{index:04d}.bin\ndata {len(data)}\n".encode()
            + data
            + b"\n"
        )
    subprocess.run(
        ["git", "--git-dir", str(origin.path), "fast-import", "--quiet"],
        input=b"".join(chunks),
        check=True,
        capture_output=True,
        env=env,
    )


def _checkout_repository() -> Any:
    from metabrowser.builtin_plugins.github import checkout as checkout_module

    (repository,) = [r for r in checkout_module._RESOLVED.values() if r is not None]  # pyright: ignore[reportPrivateUsage]
    return repository


def _slow_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, match: str, sleep_s: float) -> Path:
    """A git that sleeps before a fetch naming *match*, recording each such call."""
    real = subprocess.run(
        ["sh", "-c", "command -v git"], check=True, capture_output=True, text=True
    ).stdout.strip()
    calls = tmp_path / "slow-calls"
    script = tmp_path / "slow-bin" / "git"
    script.parent.mkdir()
    script.write_text(
        "#!/bin/sh\n"
        f'case "$*" in *fetch*{match}*) echo $$ >> "{calls}"; sleep {sleep_s};; esac\n'
        f'exec "{real}" "$@"\n'
    )
    script.chmod(0o755)
    monkeypatch.setattr("metabrowser.git.process.git_executable", lambda: str(script))
    return calls


def _origin_only_commit(origin: Origin, parent: str) -> str:
    """A commit only the origin has, at the tip of a new branch there."""
    from tests.github_pull_fixture import git_env

    # The fixture's origin is written by fast-import, so no identity is configured; a
    # runner without one to detect refuses `commit-tree` without these.
    env = {
        **git_env(origin.path.parent),
        "GIT_AUTHOR_NAME": "Origin",
        "GIT_AUTHOR_EMAIL": "origin@example.invalid",
        "GIT_COMMITTER_NAME": "Origin",
        "GIT_COMMITTER_EMAIL": "origin@example.invalid",
    }

    def run(*args: str) -> str:
        return subprocess.run(
            ["git", "--git-dir", str(origin.path), *args],
            check=True,
            capture_output=True,
            text=True,
            env=env,
        ).stdout.strip()

    oid = run("commit-tree", run("rev-parse", f"{parent}^{{tree}}"), "-p", parent, "-m", "moved")
    run("update-ref", "refs/heads/moved-base", oid)
    return oid


# Public re-exports for sibling split test modules (avoiding private-usage lint).
pub_queued_at = _queued_at
pub_logging_tool = _logging_tool
pub_calls = _calls
pub_UNOPENED = _UNOPENED
pub_REPORT = _REPORT
pub_api = _api
pub_hostile_scenario = _hostile_scenario
pub_PARTS = _PARTS
pub_rendered = _rendered
pub_unhardened = _unhardened
pub_idle_job_stand = _idle_job_stand
pub_REFRESH = _REFRESH
pub_Session = _Session
pub_subcommand = _subcommand
pub_push_unfetched_branches = _push_unfetched_branches
pub_checkout_repository = _checkout_repository
pub_slow_git = _slow_git
pub_origin_only_commit = _origin_only_commit
