"""The rules a checkout served as a folder keeps, as tests a transcript cannot be.

``tests/test_cli_github_checkout_golden.py`` pins what the routes answer on a checkout. These
add the evidence no transcript gives, each with what breaks it:

- a page whose Pulls tab is never opened runs no ``gh`` and loads nothing of the cache or
  the GitHub plugin past their route tables;
- the whole flow leaves the checkout's ``.git`` byte for byte as it was, runs no Git at
  all, and works with the checkout read-only;
- nothing is written under a slug no source holds;
- a pull request's text is inert under both trust profiles, the trusted one with no
  Content-Security-Policy behind it, with the hardener removed as the mutation check.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import stat
import subprocess
import sys
import textwrap
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from metabrowser.builtin_plugins.github import pull_catalog, pull_list, pull_markdown, pulls
from metabrowser.builtin_plugins.github.pull_record import (
    PULL_RECORD_BLOB_KIND,
    RECORD_REFRESH_OP_KIND,
    write_pull_refresh,
)
from metabrowser.cache.identity import name_suffixes
from metabrowser.capabilities import Capabilities, set_capabilities
from metabrowser.mirror_refresh import StoreTurn
from tests.checkout_replica import fingerprint
from tests.github_pull_fixture import (
    ANOTHER_READER,
    CANONICAL,
    FETCHED_AT,
    HOSTILE_COMMENT,
    READER,
    Origin,
    allowlist_violations,
    blob_path,
    clone_checkout,
    files_scenario,
    install_fake_gh,
    ok,
    page,
)
from tests.golden_harness import Invocation, origin_identity, run_metab
from tests.loop_gate import HELD_POLL_S, held_until
from tests.required_tools import needs_git
from tests.test_plugin_public_api import (
    _CHILD_TIMEOUT_S,  # pyright: ignore[reportPrivateUsage]
    _git_source_modules_in,  # pyright: ignore[reportPrivateUsage]
)

pytestmark = [
    needs_git,
    pytest.mark.skipif(os.name != "posix", reason="owner-only cache is POSIX-only"),
]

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


# ── An unopened tab ─────────────────────────────────────────────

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


def test_an_unopened_tab_runs_no_gh_and_loads_nothing_past_the_route_tables(
    tmp_path: Path, pull_origin: Origin
) -> None:
    """The page has the tab, and nothing behind it ran: the network rule's evidence.

    A fresh interpreter, so what is loaded is what serving the page loaded. Mutation check:
    a shell that reads the cached list ahead of the tab on a checkout, or a route table that
    resolves the checkout at import, loads ``checkout`` and fails here; one that asks ``gh``
    fills its log.
    """

    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    gh_log = _logging_tool(tmp_path / "bin", "gh", then=None)
    environment = {
        **os.environ,
        "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}",
        "METABROWSER_CACHE_DIR": str(tmp_path / "home"),
    }
    result = subprocess.run(
        [sys.executable, "-c", _REPORT, str(checkout), *_UNOPENED],
        check=False,
        capture_output=True,
        text=True,
        timeout=_CHILD_TIMEOUT_S,
        env=environment,
    )
    assert result.returncode == 0, result.stderr
    answer = json.loads(result.stdout)

    assert answer["status"] == [200] * len(_UNOPENED)
    assert answer["tab"] is True
    assert _git_source_modules_in(set(answer["loaded"])) == []
    assert "metabrowser.builtin_plugins.github.checkout" not in answer["loaded"]
    assert _calls(gh_log) == []
    assert not (tmp_path / "home").exists()


# ── The whole flow, read-only ───────────────────────────────────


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
        return run_metab([str(root), "--api", route])
    request.write_text(json.dumps(body) + "\n", encoding="utf-8")
    return run_metab([str(root), "--api", route, "--data", str(request)])


def test_the_whole_flow_writes_nothing_to_the_checkout_and_runs_no_git(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, read_only_checkout: Path, pull_origin: Origin
) -> None:
    """Every pull route a reader's page reaches, on a checkout nobody may write.

    ``.git`` is compared byte for byte, inode and time included, so a rewrite to the same
    bytes shows. A ``git`` that logs every call, and then runs the real one, is first on
    ``PATH``: the routes run none, so nothing can have read the checkout's configuration
    either. Mutation check: a record job that fetches the head into the checkout, or reads
    a comparison from it, fails on the read-only tree and fills the log.
    """

    checkout = read_only_checkout
    before = fingerprint(checkout)
    real_git = subprocess.run(
        ["sh", "-c", "command -v git"], check=True, capture_output=True, text=True
    ).stdout.strip()
    git_log = _logging_tool(tmp_path / "git-bin", "git", then=real_git)
    for name, value in install_fake_gh(tmp_path, files_scenario(pull_origin)).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("PATH", f"{tmp_path / 'git-bin'}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "home"))
    monkeypatch.setenv("METABROWSER_LOG_LEVEL", "ERROR")
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    monkeypatch.setattr(pulls, "utc_now", lambda: FETCHED_AT)
    request = tmp_path / "request.json"

    flow: list[tuple[str, str, dict[str, Any] | None]] = [
        ("list", "/api/plugin/github/pulls?limit=1", None),
        ("refresh the list", "/api/plugin/github/pulls-refresh", {}),
        ("a larger display window", "/api/plugin/github/pulls-refresh", {"target": 1000}),
        ("a record", "/api/plugin/github/pull-refresh", {"number": 10, "retry": True}),
        ("one it lacks", "/api/plugin/github/pull-refresh", {"number": 7, "retry": True}),
        ("its text", "/api/plugin/github/pull-markdown?number=7&part=body", None),
        ("its files", "/api/plugin/github/pull-files-refresh", {"number": 7}),
        ("read back", "/api/plugin/github/pull?number=7", None),
    ]
    for step, route, body in flow:
        answered = _api(checkout, route, body, request)
        assert answered.exit_code == 0, (step, answered.stdout, answered.stderr)
    for shown in ("/pull/10", "/pulls", "/pull/7"):
        assert run_metab([str(checkout), "--show", shown]).exit_code == 0, shown

    assert _calls(git_log) == []
    assert fingerprint(checkout) == before
    slug = origin_identity(CANONICAL).slug
    written = blob_path(tmp_path / "home", slug, PULL_RECORD_BLOB_KIND, "7")
    assert written is not None
    record = json.loads(written.read_text(encoding="utf-8"))
    assert record["comparison"] is None
    assert record["unavailable"]["comparison"] == "no_store"


def test_comparison_on_a_recognized_checkout_without_a_store_is_no_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    from metabrowser.builtin_plugins.github import checkout as provider_checkout
    from metabrowser.cache.layout import open_cache
    from metabrowser.storage_lease import cache_use_scope

    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    home = tmp_path / "home"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    before = fingerprint(checkout)
    resolve = provider_checkout._resolve  # pyright: ignore[reportPrivateUsage]
    resolutions: list[Path] = []

    def counted(root: Path, cache: Path) -> provider_checkout.CheckoutRepository | None:
        resolutions.append(cache)
        return resolve(root, cache)

    monkeypatch.setattr(provider_checkout, "_resolve", counted)
    route = (
        "/api/plugin/github/pull-comparison?number=7"
        f"&left={'a' * 40}&right={'b' * 40}&base_policy=merge_base"
    )
    request = tmp_path / "request.json"
    with cache_use_scope():
        response = _api(checkout, route, None, request)
        assert _api(checkout, route, None, request).payload() == response.payload()
        assert resolutions == [home]
        assert not home.exists(), "a comparison GET acquired a store"
        with cache_use_scope():
            open_cache(home)
        # A separate runtime initialized the cache, so the old observation must reload.
        assert _api(checkout, route, None, request).payload() == response.payload()
        assert resolutions == [home, home]
    assert response.exit_code == 1, response.stderr
    assert "status: 409\n" in response.stdout
    assert response.payload() == {
        "error": "this comparison has no available repository store",
        "code": "no_store",
    }
    assert fingerprint(checkout) == before


def test_legacy_checkout_records_are_leased_during_a_server_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    from metabrowser.cache.layout import open_cache, read_layout
    from metabrowser.cache.locks import CACHE_USE_LOCK_PATH
    from metabrowser.cli.cache_maintenance import CacheMaintenanceError, cache_cleanup
    from metabrowser.storage_lease import cache_use_scope
    from tests.golden_harness import isolate_cli

    home = isolate_cli(tmp_path, monkeypatch).home
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    with cache_use_scope():
        open_cache(home)
    layout = home / "layout.yml"
    layout.write_text(layout.read_text().replace("format: f04", "format: f03", 1))
    (home / CACHE_USE_LOCK_PATH).unlink()

    with cache_use_scope():
        response = _api(
            checkout, "/api/plugin/github/pull?number=7", None, tmp_path / "request.json"
        )
        assert response.exit_code == 0, response.stderr
        assert response.payload()["reason"] == "not_cached"
        observed = read_layout(home, shared="keep")
        assert observed is not None and observed.format == "f03"
        with pytest.raises(CacheMaintenanceError, match="the cache is in use"):
            cache_cleanup(home, all_entries=True, apply=True, admit_legacy=True)

    assert (
        cache_cleanup(home, all_entries=True, apply=True, admit_legacy=True)["status"] == "applied"
    )


def test_nothing_is_written_under_a_slug_no_source_holds(tmp_path: Path) -> None:
    """A write ahead of the claim creates nothing: no home and no orphaned source directory.

    Mutation check: create the ``pulls`` directory with ``ensure_private_directory`` alone,
    as the writes did before a checkout could reach them, and the home appears.
    """

    from metabrowser.builtin_plugins.github.pull_record import PullRefreshStamp

    home = tmp_path / "home"
    stamp = PullRefreshStamp(outcome="gh_missing", at="2026-09-17T12:00:00Z")
    with pytest.raises(FileNotFoundError):
        write_pull_refresh(
            home,
            "github-com-octo-demo-01234567890",
            7,
            stamp,
            expected=None,
        )
    assert not home.exists()


# ── Untrusted text on a trusted page ────────────────────────────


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


def test_pull_request_text_is_inert_under_both_profiles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """The same inert markup under the profile a checkout has and the one a mirror has.

    A checkout is served trusted, and its page has no Content-Security-Policy, which is
    asserted here; so the server's allowlist is its only line, and the page's rebuild is
    ``tests/test_inert_html.py``'s. Every text renders through it, every link left is
    http(s), and no other text reaches markup: the record is JSON, which the page paints as
    text. Neither layer reads the profile, so both servers answer the same markup. Mutation
    check: the same texts rendered by KPress alone, without the ``harden`` the server's
    Markdown child applies, each have violations.
    """

    from starlette.testclient import TestClient

    from metabrowser import server

    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    for name, value in install_fake_gh(tmp_path, _hostile_scenario(pull_origin)).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "home"))
    monkeypatch.setenv("METABROWSER_LOG_LEVEL", "ERROR")
    monkeypatch.setattr(pulls, "utc_now", lambda: FETCHED_AT)
    body = {"number": 10, "retry": True}
    fetched = _api(checkout, "/api/plugin/github/pull-refresh", body, tmp_path / "request.json")
    assert fetched.exit_code == 0, fetched.stderr

    by_profile: dict[str, dict[str, str]] = {}
    for profile, active in (("trusted", True), ("untrusted", False)):
        set_capabilities(Capabilities(active_content=active, mutations=False))
        server._set_root_dir(checkout)  # pyright: ignore[reportPrivateUsage]
        with TestClient(server.app) as client:
            shell = client.get("/pull/10")
            assert ("content-security-policy" in shell.headers) is not active, profile
            record = client.get("/api/plugin/github/pull?number=10").json()["record"]
            # What the page paints as text comes as it was written, as JSON strings.
            assert record["pull"]["title"].startswith("<img src=x")
            assert record["pull"]["labels"] == [
                {
                    "name": "<b onmouseover=alert(4)>label</b>",
                    "color": "ff0000",
                    "description": None,
                }
            ]
            assert record["pull"]["head"]["ref"] == '"><svg onload=alert(3)>'
            rendered = by_profile[profile] = _rendered(client)
            unhardened = _unhardened(record)
        for part, html in rendered.items():
            assert allowlist_violations(html, pr_text=True) == [], (profile, part)
            # Raw markup survives only as text: the corpus's script is escaped, never a tag.
            assert "<script" not in html and "onerror=" not in html, (profile, part)
            for name in HOSTILE_LINKS["refused"]:
                assert f"<a>{name}</a>" in html, (profile, part, name)
        for part, html in unhardened.items():
            assert allowlist_violations(html) != [], (profile, part)
    assert by_profile["trusted"] == by_profile["untrusted"]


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


@pytest.mark.parametrize("read_only_checkout", ["main", "linked"], indirect=True)
@pytest.mark.parametrize("serve_subdirectory", [False, True])
def test_checkout_comparison_fetch_uses_only_the_overlay(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    read_only_checkout: Path,
    pull_origin: Origin,
    serve_subdirectory: bool,
) -> None:
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.cache.urls import GitSource
    from tests.golden_harness import isolate_cli
    from tests.test_cli_github_checkout_golden import _after  # pyright: ignore[reportPrivateUsage]

    home = isolate_cli(tmp_path, monkeypatch).home
    checkout_module._RESOLVED.clear()  # pyright: ignore[reportPrivateUsage]
    checkout_module._PULLS.clear()  # pyright: ignore[reportPrivateUsage]
    for name, value in install_fake_gh(tmp_path, files_scenario(pull_origin)).items():
        monkeypatch.setenv(name, value)

    def remote_url_for(source: GitSource) -> str:
        return pull_origin.url if source.normalized == CANONICAL else source.normalized

    monkeypatch.setattr("metabrowser.cache.acquire.remote_url_for", remote_url_for)
    monkeypatch.setattr(pulls, "utc_now", lambda: FETCHED_AT)
    before = fingerprint(read_only_checkout)
    common_before = fingerprint(tmp_path / "checkout")
    root = read_only_checkout / "src" if serve_subdirectory else read_only_checkout
    real_git = subprocess.run(
        ["sh", "-c", "command -v git"], check=True, capture_output=True, text=True
    ).stdout.strip()
    git_log = _logging_tool(tmp_path / "git-bin", "git", then=real_git)
    monkeypatch.setattr(
        "metabrowser.git.process.git_executable", lambda: str(git_log.parent / "git")
    )
    request = tmp_path / "request.json"
    route = "/api/plugin/github/pull-refresh"
    record = _api(root, route, {"number": 10, "retry": True}, request)
    assert record.exit_code == 0, record.stderr
    assert _after(record)["record"]["unavailable"]["comparison"] == "no_store"
    assert not list((home / "repos").iterdir())

    fetched = _api(
        root,
        route,
        {"number": 10, "retry": True, "comparison": True},
        request,
    )
    assert fetched.exit_code == 0, fetched.stderr
    after = _after(fetched)
    assert after["record"]["comparison"] is not None, after
    assert after["pin"] is None
    assert after["comparison_route"].startswith("/api/plugin/github/pull-comparison?")
    compared = _api(root, after["comparison_route"], None, request)
    assert compared.exit_code == 0, compared.stderr
    assert compared.payload()["manifest"]["files"]
    assert fingerprint(read_only_checkout) == before
    # The head's tree is read from the store beside the checkout, which stays as it was: the
    # image route admits the pair and finds the file, which is no image.
    from metabrowser.git.tree_source import GitPath

    revision = _api(
        root,
        after["image_route"] + "&side=new&path=" + GitPath.from_display("docs/draft.md").to_wire(),
        None,
        request,
    )
    assert revision.exit_code != 0
    assert '"code": "unsupported_image"' in revision.stdout, revision.stdout
    assert fingerprint(read_only_checkout) == before

    # A fresh server adopts the persisted store without acquisition or a timestamp write.
    checkout_module._RESOLVED.clear()  # pyright: ignore[reportPrivateUsage]
    checkout_module._PULLS.clear()  # pyright: ignore[reportPrivateUsage]
    calls: list[str] = []

    async def forbidden(*args: Any, **kwargs: Any) -> Any:
        calls.append("acquire")
        raise AssertionError("a cached comparison must not acquire")

    monkeypatch.setattr("metabrowser.cache.acquire.acquire_source", forbidden)
    record_files = {
        path: (path.stat().st_mtime_ns, path.read_bytes()) for path in home.rglob("*.yml")
    }
    git_before_read = _calls(git_log)
    cached = _api(root, "/api/plugin/github/pull?number=10", None, request)
    assert cached.payload()["record"]["comparison"] == after["record"]["comparison"]
    assert cached.payload()["comparison_route"] == after["comparison_route"]
    assert calls == []
    assert _calls(git_log) == git_before_read
    assert {
        path: (path.stat().st_mtime_ns, path.read_bytes()) for path in home.rglob("*.yml")
    } == record_files
    assert fingerprint(read_only_checkout) == before

    assert fingerprint(tmp_path / "checkout") == common_before
    assert _calls(git_log), "the comparison exercises real Git"
    assert all(str(read_only_checkout) not in call for call in _calls(git_log))
    assert all(str(tmp_path / "checkout") not in call for call in _calls(git_log))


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


@pytest.mark.usefixtures("fresh_checkout_state")
@pytest.mark.parametrize("reader", ["another_pull", "refresh", "changes"])
def test_a_readers_request_never_waits_for_idle_comparison_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin, reader: str
) -> None:
    """Review B1: idle work holds no slot, and any reader's request ends it.

    Before, the idle job held the store turn and one of two network slots through a whole
    acquisition, and the reader's job waited for it: 2.1 to 4.3 s in review D's runs.
    """
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.mirror_refresh import MAX_CONCURRENT_REFRESHES, RefreshCoordinator

    events: list[str] = []
    repository, started, release = _idle_job_stand(tmp_path, monkeypatch, pull_origin, events)

    def start(number: int, **kwargs: Any) -> str:
        ask = "due" if kwargs.get("background") else "record"
        return checkout_module.start_pull_refresh(coordinator, repository, number, ask, **kwargs)

    async def run() -> None:
        try:
            assert start(10, comparison=True, eager_revision="a" * 64) == "started"
            await asyncio.wait_for(started.wait(), 5)
            assert checkout_module.comparison_preparing(coordinator, repository, 10)
            free = coordinator.slot()._value  # pyright: ignore[reportPrivateUsage]
            assert free == MAX_CONCURRENT_REFRESHES, "an idle job holds no network slot"
            if reader == "another_pull":
                assert start(12) == "started"
            elif reader == "refresh":
                held = checkout_module.checkout_pulls(repository)
                assert (await held.companion(10)).request_recovery(None)
                assert start(10) == "joined"
            else:
                assert start(10, comparison=True) == "joined"
                assert not checkout_module.comparison_preparing(coordinator, repository, 10)
                release.set()
            await coordinator.drain(timeout_s=5)
        finally:
            release.set()
            await coordinator.aclose()

    coordinator = RefreshCoordinator()
    asyncio.run(run())
    assert (
        events
        == {
            "another_pull": ["idle 10 starts", "idle 10 cancelled", "refresh 12"],
            "refresh": ["idle 10 starts", "idle 10 cancelled", "refresh 10"],
            # Changes asks for the very work the idle job is doing, which goes on as the reader's.
            "changes": ["idle 10 starts", "idle 10 ends", "comparison 10"],
        }[reader]
    )


@pytest.mark.usefixtures("fresh_checkout_state")
@pytest.mark.parametrize("prefetched", [12, 10])
def test_a_running_prefetch_does_not_cost_the_open_pull_request_its_idle_comparison(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin, prefetched: int
) -> None:
    """Review A4: a background job is no reader's, so it does not make the checkout busy.

    Before, the open pull request's idle comparison was ``not_due`` while the Pulls panel's
    prefetch ran, and its page, which asks once a record revision, never asked again. Now
    another pull request's prefetch gives way to it at the store, and the open one's own
    prefetch, which fetches and compares, is promoted to the reader's.
    """
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github.served_pull import ServedPull
    from metabrowser.mirror_refresh import RefreshCoordinator

    events: list[str] = []
    repository, started, release = _idle_job_stand(tmp_path, monkeypatch, pull_origin, events)
    prefetching = asyncio.Event()

    async def refresh(companion: ServedPull, _asks: object) -> None:
        events.append(f"refresh {companion.number}")
        prefetching.set()
        try:
            await asyncio.sleep(3600)
        except asyncio.CancelledError:
            events.append(f"refresh {companion.number} cancelled")
            raise

    monkeypatch.setattr(ServedPull, "refresh", refresh)

    def start(number: int, **kwargs: Any) -> str:
        ask = "due" if kwargs.get("background") else "record"
        return checkout_module.start_pull_refresh(coordinator, repository, number, ask, **kwargs)

    async def run() -> None:
        state = checkout_module._checkout_state(repository)  # pyright: ignore[reportPrivateUsage]
        key = checkout_module.checkout_job_key(repository, prefetched)
        try:
            assert start(prefetched, background=True) == "started"
            await asyncio.wait_for(prefetching.wait(), 5)
            if prefetched == 10:
                assert start(10, comparison=True, eager_revision="a" * 64) == "joined"
                assert key not in state.background, "the open pull request's prefetch counts"
                coordinator.cancel(key)
            else:
                assert start(10, comparison=True, eager_revision="a" * 64) == "started"
                await asyncio.wait_for(started.wait(), 5)
                assert checkout_module.comparison_preparing(coordinator, repository, 10)
                release.set()
            await coordinator.drain(timeout_s=5)
        finally:
            release.set()
            await coordinator.aclose()

    coordinator = RefreshCoordinator()
    asyncio.run(run())
    assert (
        events
        == {
            # The idle job's wait at the store preempts the other pull request's prefetch.
            12: ["refresh 12", "refresh 12 cancelled", "idle 10 starts", "idle 10 ends"],
            10: ["refresh 10", "refresh 10 cancelled"],
        }[prefetched]
    )


@pytest.mark.usefixtures("fresh_checkout_state")
@pytest.mark.parametrize("joining", ["metadata", "comparison", "eager_revision", "optional"])
def test_a_readers_start_that_joins_a_job_being_stopped_gets_its_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin, joining: str
) -> None:
    """Bead mb-ql28 (review C1 of #721): a reader's job for pull request 11 arrived at the
    checkout's store, so the job for 12 was told to stop: a prefetch's that held the turn,
    or the optional comparison, which a reader's start for another pull request ends.
    Before 12's job had unwound the reader opened 12. The start was answered ``joined``,
    the job ended cancelled, and nothing refreshed 12 after the join."""
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github.served_pull import ServedPull
    from metabrowser.mirror_refresh import RefreshCoordinator

    events: list[str] = []
    repository, started, release = _idle_job_stand(tmp_path, monkeypatch, pull_origin, events)
    prefetching = asyncio.Event()
    # The first refresh of a prefetched 12 runs until it is told to stop.
    stops = [] if joining == "optional" else [True]

    async def refresh(companion: ServedPull, _asks: object) -> None:
        events.append(f"refresh {companion.number}")
        if companion.number == 12 and stops:
            stops.pop()
            prefetching.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                events.append(f"refresh {companion.number} cancelled")
                raise
        await asyncio.sleep(0.01)
        events.append(f"refresh {companion.number} ends")

    monkeypatch.setattr(ServedPull, "refresh", refresh)

    def start(number: int, **kwargs: Any) -> str:
        ask = "due" if kwargs.get("background") else "record"
        return checkout_module.start_pull_refresh(coordinator, repository, number, ask, **kwargs)

    joins: dict[str, dict[str, Any]] = {
        "metadata": {},
        "comparison": {"comparison": True},
        "eager_revision": {"comparison": True, "eager_revision": "a" * 64},
        "optional": {},
    }
    answers: list[str] = []
    counted: list[bool] = []

    async def run() -> None:
        key = checkout_module.checkout_job_key(repository, 12)
        try:
            if joining == "optional":
                assert start(12, comparison=True, eager_revision="a" * 64) == "started"
                await asyncio.wait_for(started.wait(), 5)
            else:
                assert start(12, background=True) == "started"
                await asyncio.wait_for(prefetching.wait(), 5)
            # A reader's job for another pull request: 12's job is told to stop.
            answers.append(start(11))
            await asyncio.sleep(0)
            # The reader opens 12 before its job has unwound.
            assert coordinator.job(key) is not None
            answers.append(start(12, **joins[joining]))
            # The reader's job counts from the join, in the place it takes now.
            counted.append(key in checkout_module._PULL_JOBS)  # pyright: ignore[reportPrivateUsage]
            # Asked again before the stopped job has unwound: still one job after it.
            answers.append(start(12, **joins[joining]))
            await coordinator.drain(timeout_s=5)
        finally:
            release.set()
            await coordinator.aclose()

    coordinator = RefreshCoordinator()
    asyncio.run(run())
    # An optional start asked again finds the reader's jobs, and is not due.
    again = "not_due" if joining == "eager_revision" else "joined"
    assert answers == ["started", "joined", again]
    assert counted == [True]
    stopped = (
        ["idle 12 starts", "idle 12 cancelled"]
        if joining == "optional"
        else ["refresh 12", "refresh 12 cancelled"]
    )
    # The reader's job for 12 waits its turn behind 11's, and runs once.
    after = ["comparison 12"] if joining == "comparison" else ["refresh 12", "refresh 12 ends"]
    assert events == [*stopped, "refresh 11", "refresh 11 ends", *after]


@pytest.mark.usefixtures("fresh_checkout_state")
def test_the_restart_of_a_job_a_reader_joined_runs_however_many_reader_jobs_run_then(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """Review A5 of #762: the reader's job for 12 took its place among the reader's jobs
    when the reader joined it as it stopped. By the time it has unwound,
    :data:`MAX_PULL_JOBS` other reader jobs run, one of them a prefetch a reader promoted,
    which no bound refuses. The restart is no new start, so it is not refused either."""
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github.served_pull import ServedPull
    from metabrowser.mirror_refresh import MAX_PULL_JOBS, RefreshCoordinator

    events: list[str] = []
    repository, _started, release = _idle_job_stand(tmp_path, monkeypatch, pull_origin, events)
    prefetching = asyncio.Event()
    stops = [True]

    async def refresh(companion: ServedPull, _asks: object) -> None:
        events.append(f"refresh {companion.number}")
        if companion.number == 12 and stops:
            stops.pop()
            prefetching.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                events.append("refresh 12 cancelled")
                raise
        await asyncio.sleep(0)
        events.append(f"refresh {companion.number} ends")

    monkeypatch.setattr(ServedPull, "refresh", refresh)

    def start(number: int, **kwargs: Any) -> str:
        ask = "due" if kwargs.get("background") else "record"
        return checkout_module.start_pull_refresh(coordinator, repository, number, ask, **kwargs)

    others = [11, *range(1, MAX_PULL_JOBS - 1)]
    seen: dict[str, Any] = {}

    async def run() -> None:
        key = checkout_module.checkout_job_key(repository, 12)
        jobs = checkout_module._PULL_JOBS  # pyright: ignore[reportPrivateUsage]
        try:
            assert start(12, background=True) == "started"
            await asyncio.wait_for(prefetching.wait(), 5)
            assert start(11) == "started"
            await asyncio.sleep(0)
            stopped = coordinator.job(key)
            assert stopped is not None and stopped.cancelling()
            assert start(12) == "joined"
            # The reader's other jobs fill the bound with 12's...
            seen["starts"] = [start(number) for number in others[1:]]
            assert start(99) == "too_many"
            # ...and one more joins it, a prefetch a reader opened.
            assert start(100, background=True) == "started"
            assert start(100) == "joined"
            seen["others at the restart"] = len(jobs - {key})
            # Its done callbacks, the restart among them, run before this wait's.
            await asyncio.wait({stopped}, timeout=5)
            assert stopped.done()
            for _ in range(5):
                await asyncio.sleep(0)
            restarted = coordinator.job(key)
            seen["restarted"] = restarted is not None and restarted is not stopped
            await coordinator.drain(timeout_s=5)
        finally:
            release.set()
            await coordinator.aclose()

    coordinator = RefreshCoordinator()
    asyncio.run(run())
    assert seen["starts"] == ["started"] * (MAX_PULL_JOBS - 2)
    assert seen["others at the restart"] == MAX_PULL_JOBS
    assert seen["restarted"] is True
    assert events.count("refresh 12 ends") == 1, events


@pytest.mark.usefixtures("fresh_checkout_state")
@pytest.mark.parametrize("joining", ["metadata", "comparison", "eager_revision"])
def test_a_readers_join_of_a_prefetch_waiting_at_the_turn_stops_a_background_holder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin, joining: str
) -> None:
    """Bead mb-3egb (review A1 of #762): 13's prefetch held the checkout's turn and 12's
    waited behind it. A reader opened 12 and was answered ``joined``, but the promotion
    did not tell the turn, so 12's job, which as a background one had stopped nothing when
    it arrived, waited for 13's to finish rather than to unwind. A mirror's promotion has
    told the turn since review A3 of #721 (``test_mirror_companion.py``)."""
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github.served_pull import ServedPull
    from metabrowser.mirror_refresh import RefreshCoordinator

    events: list[str] = []
    repository, _started, release = _idle_job_stand(tmp_path, monkeypatch, pull_origin, events)
    holding = asyncio.Event()
    finish = asyncio.Event()
    twelve_done = asyncio.Event()

    async def refresh(companion: ServedPull, _asks: object) -> None:
        events.append(f"refresh {companion.number}")
        if companion.number == 13:
            holding.set()
            try:
                await finish.wait()
            except asyncio.CancelledError:
                events.append("refresh 13 cancelled")
                raise
        await asyncio.sleep(0.01)
        events.append(f"refresh {companion.number} ends")
        if companion.number == 12:
            twelve_done.set()

    async def prepare_foreground(
        _coordinator: Any, _state: Any, _repository: Any, companion: ServedPull
    ) -> str:
        events.append(f"comparison {companion.number}")
        if companion.number == 12:
            twelve_done.set()
        return "done"

    monkeypatch.setattr(ServedPull, "refresh", refresh)
    monkeypatch.setattr(checkout_module, "_prepare_foreground", prepare_foreground)

    def start(number: int, **kwargs: Any) -> str:
        ask = "due" if kwargs.get("background") else "record"
        return checkout_module.start_pull_refresh(coordinator, repository, number, ask, **kwargs)

    joins: dict[str, dict[str, Any]] = {
        "metadata": {},
        "comparison": {"comparison": True},
        "eager_revision": {"comparison": True, "eager_revision": "a" * 64},
    }
    seen: dict[str, Any] = {}

    async def run() -> None:
        try:
            assert start(13, background=True) == "started"
            await asyncio.wait_for(holding.wait(), 5)
            assert start(12, background=True) == "started"
            for _ in range(5):
                await asyncio.sleep(0)
            seen["join"] = start(12, **joins[joining])
            # 13's prefetch holds the turn until the test lets it end, which it does only
            # after 12's work, or after waiting for it in vain.
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(twelve_done.wait(), 5)
            seen["before 13 could end"] = list(events)
            finish.set()
            await coordinator.drain(timeout_s=5)
        finally:
            finish.set()
            release.set()
            await coordinator.aclose()

    coordinator = RefreshCoordinator()
    asyncio.run(run())
    assert seen["join"] == "joined"
    after = ["comparison 12"] if joining == "comparison" else ["refresh 12", "refresh 12 ends"]
    # The reader's job waits for the background holder to unwind, not to end.
    assert seen["before 13 could end"] == ["refresh 13", "refresh 13 cancelled", *after], events


@pytest.mark.usefixtures("fresh_checkout_state")
@pytest.mark.parametrize("asked", ["metadata", "comparison"])
def test_an_optional_job_a_reader_promoted_is_not_ended_by_another_readers_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin, asked: str
) -> None:
    """Bead mb-qi6a (review A2 of #762): a reader's start for 12 promoted the optional
    comparison job of 12 and was answered ``joined``. A reader's start for 11 then
    cancelled that job as if it were still optional, and nothing started it again, so
    12 had no refresh, or no comparison, until its page next asked.

    Review B5 of #762: a prefetch was still ``not_due`` beside the promoted job, until
    some other reader's start forgot it as the optional one."""
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github.served_pull import ServedPull
    from metabrowser.mirror_refresh import RefreshCoordinator

    events: list[str] = []
    repository, started, release = _idle_job_stand(tmp_path, monkeypatch, pull_origin, events)
    working = asyncio.Event()

    async def refresh(companion: ServedPull, _asks: object) -> None:
        events.append(f"refresh {companion.number}")
        if companion.number == 12:
            working.set()
            try:
                await asyncio.sleep(0.3)
            except asyncio.CancelledError:
                events.append("refresh 12 cancelled")
                raise
        await asyncio.sleep(0.01)
        events.append(f"refresh {companion.number} ends")

    async def prepare_foreground(
        _coordinator: Any, _state: Any, _repository: Any, companion: ServedPull
    ) -> str:
        events.append(f"comparison {companion.number}")
        if companion.number == 12:
            working.set()
            try:
                await asyncio.sleep(0.3)
            except asyncio.CancelledError:
                events.append("comparison 12 cancelled")
                raise
        events.append(f"comparison {companion.number} ends")
        return "done"

    monkeypatch.setattr(ServedPull, "refresh", refresh)
    monkeypatch.setattr(checkout_module, "_prepare_foreground", prepare_foreground)

    def start(number: int, **kwargs: Any) -> str:
        ask = "due" if kwargs.get("background") else "record"
        return checkout_module.start_pull_refresh(coordinator, repository, number, ask, **kwargs)

    answers: list[str] = []

    async def run() -> None:
        try:
            assert start(12, comparison=True, eager_revision="a" * 64) == "started"
            await asyncio.wait_for(started.wait(), 5)
            # Beside the optional job a prefetch is not due...
            answers.append(start(13, background=True))
            if asked == "metadata":
                answers.append(start(12))
            else:
                answers.append(start(12, comparison=True))
            # ...but 12's job is a reader's now, not the checkout's optional one, so a
            # prefetch starts beside it, as beside any reader's job (review B5 of #762),
            # before any other reader's start and after one.
            answers.append(start(13, background=True))
            release.set()
            await asyncio.wait_for(working.wait(), 5)
            answers.append(start(11))
            answers.append(start(14, background=True))
            await coordinator.drain(timeout_s=5)
        finally:
            release.set()
            await coordinator.aclose()

    coordinator = RefreshCoordinator()
    asyncio.run(run())
    assert answers == ["not_due", "joined", "started", "started", "started"]
    work = "refresh" if asked == "metadata" else "comparison"
    assert f"{work} 12 cancelled" not in events, events
    assert f"{work} 12 ends" in events, events


@pytest.mark.usefixtures("fresh_checkout_state")
def test_idle_comparison_is_never_queued_with_or_ahead_of_a_readers_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """Review D2: optional work starts only on a quiet checkout.

    Before, an idle job queued behind a running job took the turn ahead of the third
    waiting reader's job, through the turn's rule that keeps a mirror refresh from
    starving: ``foreground 12, foreground 13, idle 10, foreground 14, foreground 15``.
    """
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.mirror_refresh import RefreshCoordinator

    events: list[str] = []
    repository, _started, release = _idle_job_stand(tmp_path, monkeypatch, pull_origin, events)

    def start(number: int, **kwargs: Any) -> str:
        ask = "due" if kwargs.get("background") else "record"
        return checkout_module.start_pull_refresh(coordinator, repository, number, ask, **kwargs)

    async def run() -> None:
        turn = checkout_module._checkout_state(repository).turn  # pyright: ignore[reportPrivateUsage]
        try:
            assert start(12) == "started"
            assert start(10, comparison=True, eager_revision="a" * 64) == "not_due"
            await coordinator.drain(timeout_s=5)
            # Even an idle job that is waiting when the readers come is ended by them.
            async with turn(lambda: True):
                assert start(10, comparison=True, eager_revision="a" * 64) == "started"
                await asyncio.sleep(0)
                assert start(11, comparison=True, eager_revision="b" * 64) == "not_due"
                for number in (12, 13, 14, 15):
                    assert start(number) == "started"
                    await asyncio.sleep(0)
            await coordinator.drain(timeout_s=5)
        finally:
            release.set()
            await coordinator.aclose()

    coordinator = RefreshCoordinator(limit=8)
    asyncio.run(run())
    assert events == ["refresh 12", "refresh 12", "refresh 13", "refresh 14", "refresh 15"]


@pytest.mark.usefixtures("fresh_checkout_state")
def test_idle_comparison_never_starts_without_a_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.mirror_refresh import RefreshCoordinator

    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    repository = checkout_module._resolve(checkout, tmp_path / "home")  # pyright: ignore[reportPrivateUsage]
    assert repository is not None

    async def run() -> str:
        coordinator = RefreshCoordinator()
        try:
            return checkout_module.start_pull_refresh(
                coordinator, repository, 10, "record", comparison=True, eager_revision="a" * 64
            )
        finally:
            await coordinator.aclose()

    assert asyncio.run(run()) == "not_due"


@pytest.mark.usefixtures("fresh_checkout_state")
@pytest.mark.parametrize("queued_prefetch", [False, True])
@pytest.mark.parametrize("contended", [False, True], ids=["free", "provider-contended"])
def test_selected_conversation_can_publish_while_checkout_acquisition_holds_its_turn(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    pull_origin: Origin,
    queued_prefetch: bool,
    contended: bool,
) -> None:
    from functools import partial

    from metabrowser import server
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github.gh import GhResponse
    from metabrowser.checkout_store import store_turn
    from metabrowser.cli.asgi_client import ApiResponse, InProcessClient
    from metabrowser.mirror_refresh import RefreshCoordinator, refresh_coordinator
    from tests.github_pull_fixture import logged_gh_calls, pull_bodies
    from tests.golden_harness import isolate_cli

    home = isolate_cli(tmp_path, monkeypatch).home
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    repository = checkout_module._resolve(checkout, home)  # pyright: ignore[reportPrivateUsage]
    assert repository is not None and repository.cached is None
    for name, value in install_fake_gh(tmp_path, files_scenario(pull_origin)).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("METABROWSER_ORIGIN_STORE", "off")
    monkeypatch.setattr("metabrowser.cache.acquire.remote_url_for", lambda _source: pull_origin.url)
    monkeypatch.setattr("metabrowser.builtin_plugins.github.served_pull.CORE_WAIT_TIMEOUT_S", 12)
    server._set_root_dir(checkout)  # pyright: ignore[reportPrivateUsage]
    expected = pull_bodies(pull_origin)[7]["pull"]

    async def run() -> None:
        release_parts = asyncio.Event()
        read = pulls._get  # pyright: ignore[reportPrivateUsage]

        async def read_while_held(path: str, *, etag: str | None) -> GhResponse:
            if path.startswith("repos/octo/demo/issues/7/comments?"):
                await release_parts.wait()
            return await read(path, etag=etag)

        monkeypatch.setattr(pulls, "_get", read_while_held)

        attempted = asyncio.Event()
        optional_order: list[int] = []
        read_selection = checkout_module._read_selection_during_acquisition  # pyright: ignore[reportPrivateUsage]

        async def selected_was_queued(
            coordinator: RefreshCoordinator,
            state: checkout_module._CheckoutPulls,  # pyright: ignore[reportPrivateUsage]
            number: int,
            key: str,
        ) -> bool:
            attempted.set()
            return await read_selection(coordinator, state, number, key)

        async def optional(number: int) -> None:
            optional_order.append(number)

        monkeypatch.setattr(
            checkout_module, "_read_selection_during_acquisition", selected_was_queued
        )
        async with InProcessClient(server.app) as client:
            coordinator = refresh_coordinator(server.app)
            assert coordinator is not None
            # The checkout's acquisition owns this same turn. Keep it until both readers
            # have made their requests, so metadata and Git ownership cannot be confused.
            try:
                turn = store_turn(home, repository.git_source)
                async with turn(lambda: False, acquisition=True):
                    if queued_prefetch:
                        assert (
                            checkout_module.start_pull_refresh(
                                coordinator, repository, 7, "due", background=True
                            )
                            == "started"
                        )
                        await _queued_at(turn)
                        pending = await client.get("/api/plugin/github/pull?number=7")
                        assert pending.status_code == 200
                        assert pending.json()["state"] == "pending"
                        assert pending.json()["promotable_prefetch"] is True

                    async def select() -> ApiResponse:
                        return await client.post(
                            "/api/plugin/github/pull-refresh",
                            body=b'{"number":7,"retry":true,"wait_core":true}',
                        )

                    if contended:
                        slot = coordinator.slot()
                        async with slot:
                            await slot.acquire()
                            try:
                                for number in (1, 2):
                                    coordinator.start(
                                        f"optional-{number}", partial(optional, number)
                                    )
                                await asyncio.sleep(0)
                                choosing = asyncio.create_task(select())
                                await asyncio.wait_for(attempted.wait(), timeout=5)
                            finally:
                                slot.release()
                            selected = await choosing
                            assert optional_order == [], "optional work took the selected slot"
                    else:
                        selected = await select()
                    assert selected.status_code == 202
                    assert selected.json()["refresh"] == (
                        "joined" if queued_prefetch else "started"
                    )
                    preview = selected.json()["pull"]["core_preview"]
                    assert preview is not None, "selected metadata waited for the Git store"
                    assert preview["reader"] == f"gh:{READER}"
                    assert preview["pull"]["body"] == expected["body"]
                    assert selected.json()["pull"]["record"] is None
                    assert "promotable_prefetch" not in selected.json()["pull"]

                    changes = await client.post(
                        "/api/plugin/github/pull-refresh",
                        body=b'{"number":7,"retry":true,"comparison":true}',
                    )
                    assert changes.json()["refresh"] == "joined"
                    assert checkout_module.checkout_pulls(repository).git_dir is None
                # A different PR cannot attach the store while the selected core is live.
                later = await client.post(
                    "/api/plugin/github/pull-refresh",
                    body=b'{"number":10,"retry":true,"comparison":true}',
                )
                assert later.json()["refresh"] == "started"
                await _queued_at(turn)
                still_visible = (await client.get("/api/plugin/github/pull?number=7")).json()
                assert still_visible["core_preview"]["pull"]["body"] == expected["body"]
                assert checkout_module.checkout_pulls(repository).git_dir is None
                release_parts.set()
                await coordinator.drain(timeout_s=40)
                if contended:
                    assert optional_order == [1, 2]
                answer = (await client.get("/api/plugin/github/pull?number=7")).json()
                assert answer["record"]["reader"] == f"gh:{READER}"
                assert answer["record"]["pull"]["body"] == expected["body"]
                assert answer["record"]["comparison"]["head"] == expected["head"]["sha"]
            finally:
                release_parts.set()

    asyncio.run(run())
    assert logged_gh_calls(tmp_path).count("gh api graphql core number=7") == 1


def test_comparison_fetch_joining_metadata_refresh_is_not_lost(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github.gh_lists import PullDataError
    from metabrowser.builtin_plugins.github.served_pull import ServedPull
    from metabrowser.mirror_refresh import RefreshCoordinator

    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    repository = checkout_module._resolve(checkout, tmp_path / "home")  # pyright: ignore[reportPrivateUsage]
    assert repository is not None
    acquisitions: list[Path] = []

    async def run() -> None:
        coordinator = RefreshCoordinator(limit=1)
        entered, release = asyncio.Event(), asyncio.Event()

        async def held_refresh(self: ServedPull, _asks: object) -> None:
            entered.set()
            await release.wait()

        async def refused(repository: checkout_module.CheckoutRepository) -> Any:
            acquisitions.append(repository.checkout_root)
            raise PullDataError("network_error", "the repository could not be read from its origin")

        monkeypatch.setattr(ServedPull, "refresh", held_refresh)
        monkeypatch.setattr(checkout_module, "_acquire_comparison", refused)
        try:
            assert (
                checkout_module.start_pull_refresh(coordinator, repository, 10, "record")
                == "started"
            )
            await asyncio.wait_for(entered.wait(), timeout=5)
            assert (
                checkout_module.start_pull_refresh(
                    coordinator, repository, 10, "record", comparison=True
                )
                == "joined"
            )
            release.set()
            await coordinator.drain(timeout_s=5)
            assert not coordinator.running(checkout_module.checkout_job_key(repository, 10))
            held = checkout_module.checkout_pulls(repository).held(10)
            assert held is not None and held.last is not None
            assert held.last["outcome"] == "network_error"
        finally:
            await coordinator.aclose()

    asyncio.run(run())
    assert acquisitions == [checkout]


def test_failed_comparison_fetch_preserves_cached_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    from metabrowser.cache.acquire import RemoteAccessError
    from tests.golden_harness import isolate_cli
    from tests.test_cli_github_checkout_golden import _after  # pyright: ignore[reportPrivateUsage]

    isolate_cli(tmp_path, monkeypatch)
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    for name, value in install_fake_gh(tmp_path, files_scenario(pull_origin)).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(pulls, "utc_now", lambda: FETCHED_AT)
    request = tmp_path / "request.json"
    route = "/api/plugin/github/pull-refresh"
    before = _after(_api(checkout, route, {"number": 10, "retry": True}, request))

    async def unavailable(*args: Any, **kwargs: Any) -> Any:
        raise RemoteAccessError(
            "network_unreachable", "private filesystem detail must stay internal"
        )

    monkeypatch.setattr("metabrowser.cache.acquire.acquire_source", unavailable)
    fetched = _api(checkout, route, {"number": 10, "retry": True, "comparison": True}, request)
    assert fetched.exit_code == 1
    after = _after(fetched)
    assert after["record"] == before["record"]
    assert after["last_refresh"]["outcome"] == "network_error"
    assert "private filesystem detail" not in fetched.stdout
    assert after["pin"] is None and after["comparison_route"] is None


@pytest.mark.parametrize("damage", ["partial", "alternates"])
def test_checkout_comparison_fetch_refuses_to_clone_when_borrowing_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin, damage: str
) -> None:
    from metabrowser.cache import acquire
    from tests.golden_harness import isolate_cli, pinned_git
    from tests.test_cli_github_checkout_golden import _after  # pyright: ignore[reportPrivateUsage]

    home = isolate_cli(tmp_path, monkeypatch).home
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    if damage == "partial":
        pinned_git(checkout, "config", "remote.origin.promisor", "true")
    else:
        (checkout / ".git/objects/info/alternates").write_text("/unavailable\n")
    before = fingerprint(checkout)
    for name, value in install_fake_gh(tmp_path, files_scenario(pull_origin)).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(pulls, "utc_now", lambda: FETCHED_AT)
    monkeypatch.setattr(acquire, "remote_url_for", lambda _source: pull_origin.url)
    request = tmp_path / "request.json"
    route = "/api/plugin/github/pull-refresh"
    initial = _after(_api(checkout, route, {"number": 10, "retry": True}, request))
    fetched = _api(checkout, route, {"number": 10, "retry": True, "comparison": True}, request)
    assert fetched.exit_code == 1, fetched.stdout
    after = _after(fetched)
    assert after["last_refresh"]["outcome"] == "lender_missing"
    assert after["record"] == initial["record"]
    assert str(checkout) not in fetched.stdout
    assert not list((home / "repos").iterdir())
    assert fingerprint(checkout) == before


@pytest.mark.parametrize(
    "damage", ["future", "missing", "corrupt", "unknown", "config_future", "config_corrupt"]
)
@pytest.mark.parametrize("rate_hold", [False, True])
def test_existing_checkout_source_refuses_unknown_cache_before_writing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    pull_origin: Origin,
    damage: str,
    rate_hold: bool,
) -> None:
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github.gh_lists import PullDataError
    from tests.golden_harness import isolate_cli

    isolated = isolate_cli(tmp_path, monkeypatch)
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    repository = checkout_module._resolve(checkout, isolated.home)  # pyright: ignore[reportPrivateUsage]
    assert repository is not None
    asyncio.run(checkout_module.claim_source(repository))
    from datetime import timedelta

    from metabrowser.builtin_plugins.github.pull_record import PullRefreshStamp

    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    reset_at = "2026-09-17T12:05:00Z" if rate_hold else None
    if rate_hold:
        pull_list.write_files_refresh(
            isolated.home,
            repository.slug,
            7,
            PullRefreshStamp(outcome="rate_limited", at="2026-09-17T12:00:00Z", reset_at=reset_at),
        )
    layout = isolated.home / "layout.yml"
    config = Path(os.environ["METABROWSER_CONFIG_DIR"]) / "config.yml"
    if damage == "missing":
        layout.unlink()
    elif damage == "corrupt":
        layout.write_text("not: [valid\n")
    elif damage == "config_corrupt":
        config.write_text("not: [valid\n")
    else:
        # The layout is at f04 and the configuration, which has its own history, at f01.
        path = config if damage == "config_future" else layout
        current, future = ("f01", "f02") if damage == "config_future" else ("f04", "f05")
        replacement = "f00" if damage == "unknown" else future
        path.write_text(path.read_text().replace(f"format: {current}", f"format: {replacement}", 1))

    def snapshot(root: Path) -> dict[str, tuple[int, int, int, bytes | str | None]]:
        entries = {}
        for path in root.rglob("*"):
            status = path.lstat()
            payload = (
                path.readlink().as_posix()
                if path.is_symlink()
                else path.read_bytes()
                if path.is_file()
                else None
            )
            entries[path.relative_to(root).as_posix()] = (
                status.st_ino,
                status.st_mtime_ns,
                status.st_mode,
                payload,
            )
        return entries

    before = snapshot(isolated.home)
    config_before = snapshot(config.parent)
    assert before and config_before
    with pytest.raises(PullDataError) as refused:
        asyncio.run(checkout_module.claim_source(repository))
    assert refused.value.state == "cache_unwritable"
    assert str(refused.value) == "the repository could not be recorded in the cache"

    from metabrowser.builtin_plugins.github import pull_list_refresh, pull_list_route

    async def no_account() -> str:
        raise AssertionError("a refused source must not contact gh")

    monkeypatch.setattr(pull_list_refresh, "active_account", no_account)
    with pytest.raises(PullDataError) as list_refused:
        asyncio.run(pull_list_refresh.refresh_pull_list(repository, "all"))
    assert list_refused.value.state == "cache_unwritable"
    view = pull_list_route.ListView(repository, None, False)
    envelope = pull_list_route.pull_list_envelope(view, pull_list_route.ListWindow("all"))
    assert envelope["last_refresh"] is not None
    assert envelope["last_refresh"]["outcome"] == "cache_unwritable"
    assert not pull_list_route.refresh_wanted(view, pull_list_route.RefreshRequest("all"))
    assert snapshot(isolated.home) == before
    assert snapshot(config.parent) == config_before

    # The real file-list worker reports failed admission in memory without touching
    # the refused cache, so a visible tree does not retry on every automatic poll.
    from metabrowser.builtin_plugins.github import pull_files_refresh, pull_files_route
    from metabrowser.mirror_refresh import RefreshCoordinator

    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)

    async def no_provider() -> str:
        raise AssertionError("a refused cache must not contact gh")

    monkeypatch.setattr(pull_files_refresh, "active_account", no_provider)

    async def attempt() -> None:
        coordinator = RefreshCoordinator()
        try:
            await pull_files_route._run_files_refresh(  # pyright: ignore[reportPrivateUsage]
                repository, 7, None, coordinator.slot
            )
        finally:
            await coordinator.aclose()

    asyncio.run(attempt())
    view = pull_files_route.FilesView(7, repository, None, False, None)
    envelope = pull_files_route.pull_files_envelope(view, pull_files_route.FilesWindow(7))
    assert envelope["last_refresh"] is not None
    assert envelope["last_refresh"]["outcome"] == "cache_unwritable"
    assert envelope["last_refresh"]["message"] == str(refused.value)
    assert envelope["last_refresh"]["reset_at"] == reset_at
    assert (
        pull_files_route.files_refresh_wanted(view, pull_files_route.FilesRefreshRequest(7, False))[
            0
        ]
        is False
    )
    assert snapshot(isolated.home) == before
    assert snapshot(config.parent) == config_before
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT + timedelta(seconds=61))
    due, _ = pull_files_route.files_refresh_wanted(
        view, pull_files_route.FilesRefreshRequest(7, False)
    )
    assert due is (not rate_hold)
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT + timedelta(seconds=301))
    due, _ = pull_files_route.files_refresh_wanted(
        view, pull_files_route.FilesRefreshRequest(7, False)
    )
    assert due is True


def test_other_pull_read_crossing_attachment_uses_store_for_every_refresh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    from threading import Event

    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github import served_pull as served_module
    from metabrowser.builtin_plugins.github.pull_record import PullRecord, read_pull_record
    from metabrowser.mirror_refresh import RefreshCoordinator
    from tests.golden_harness import isolate_cli

    home = isolate_cli(tmp_path, monkeypatch).home
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    repository = checkout_module._resolve(checkout, home)  # pyright: ignore[reportPrivateUsage]
    assert repository is not None
    for name, value in install_fake_gh(tmp_path, files_scenario(pull_origin)).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr("metabrowser.cache.acquire.remote_url_for", lambda _source: pull_origin.url)
    monkeypatch.setattr(pulls, "utc_now", lambda: FETCHED_AT)
    entered, release = Event(), Event()
    read = served_module.served_pull

    def delayed_read(published: Any, number: int) -> served_module.ServedPull:
        held = read(published, number)
        if number == 7:
            entered.set()
            assert release.wait(10)
        return held

    monkeypatch.setattr(served_module, "served_pull", delayed_read)

    async def run() -> None:
        coordinator = RefreshCoordinator(limit=2)
        group = checkout_module.checkout_pulls(repository)
        reading = asyncio.create_task(group.companion(7))
        try:
            assert await held_until(entered, 5)
            assert (
                checkout_module.start_pull_refresh(
                    coordinator, repository, 10, "record", comparison=True
                )
                == "started"
            )
            await coordinator.drain(timeout_s=10)
            assert group.git_dir is not None
            release.set()
            held = await reading
            assert held.published is group.published
            assert await group.companion(7) is held
            for comparison in (False, True):
                assert (
                    checkout_module.start_pull_refresh(
                        coordinator, repository, 7, "record", comparison=comparison
                    )
                    == "started"
                )
                await coordinator.drain(timeout_s=10)
                record = read_pull_record(home, repository.slug, 7)
                assert isinstance(record, PullRecord)
                assert record.comparison is not None, record.unavailable
                assert held.published is group.published
        finally:
            release.set()
            await reading
            await coordinator.aclose()

    asyncio.run(run())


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


@pytest.mark.usefixtures("fresh_checkout_state")
def test_visible_core_preparation_leaves_checkout_git_and_full_records_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    from tests.github_pull_fixture import catalog_entries, graph_core_data, pull_bodies, scenario
    from tests.golden_harness import isolate_cli
    from tests.test_cli_github_checkout_golden import _after  # pyright: ignore[reportPrivateUsage]

    home = isolate_cli(tmp_path, monkeypatch).home
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    entry = pull_bodies(pull_origin)[7]["pull"]
    data = graph_core_data(entry)
    data["repository"]["p0"] = data["repository"].pop("pull")
    key = "graphql:visible-cores:7"
    answers = scenario(pull_origin)
    answers["api"].update(catalog_entries([entry]))
    answers["api"][key] = ok(key, {"data": data})
    for name, value in install_fake_gh(tmp_path, answers).items():
        monkeypatch.setenv(name, value)
    request = tmp_path / "request.json"
    listing = _api(checkout, "/api/plugin/github/pulls-refresh", {"retry": True}, request)
    assert listing.exit_code == 0, listing.stdout
    catalog = _after(listing)
    before = fingerprint(checkout)
    git_log = _logging_tool(tmp_path / "no-git", "git", then=None)
    monkeypatch.setenv("PATH", f"{git_log.parent}{os.pathsep}{os.environ['PATH']}")

    result = _api(
        checkout,
        "/api/plugin/github/pull-cores-prepare",
        {
            "state": catalog["list"],
            "window": {"id": "checkout-7", "generation": catalog["generation"]},
            "numbers": [7],
        },
        request,
    )
    assert result.exit_code == 0, result.stdout
    answer = _after(result)
    assert answer["record"] is None and answer["refreshing"] is False
    assert answer["core_preview"]["comparison_state"] == "not_started"
    assert answer["core_preview"]["pull"]["body"] == entry["body"]
    assert _calls(git_log) == [] and fingerprint(checkout) == before
    assert not list(home.glob("sources/*/pulls/7.json"))
    for source_dir in (home / "sources").iterdir():
        assert blob_path(home, source_dir.name, PULL_RECORD_BLOB_KIND, "7") is None


@pytest.mark.usefixtures("fresh_checkout_state")
def test_publication_rebinds_checkout_records_to_the_claimed_slug(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    from metabrowser.cache import acquire
    from tests.golden_harness import isolate_cli
    from tests.test_cli_github_checkout_golden import _after  # pyright: ignore[reportPrivateUsage]

    home = isolate_cli(tmp_path, monkeypatch).home
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    for name, value in install_fake_gh(tmp_path, files_scenario(pull_origin)).items():
        monkeypatch.setenv(name, value)
    request = tmp_path / "request.json"
    route = "/api/plugin/github/pull?number=10"
    assert _api(checkout, route, None, request).payload()["state"] == "absent"
    other = clone_checkout(pull_origin, tmp_path / "other-checkout")
    assert _api(other, route, None, request).payload()["state"] == "absent"
    choose = acquire.cache_slug

    def longer_slug(transport: Any, address: str, source_id: str, **kwargs: Any) -> str:
        # Inject the admitted collision chooser; publication and route reads remain real.
        short = choose(transport, address, source_id, **kwargs)
        return short.rpartition("-")[0] + "-" + name_suffixes(source_id)[1]

    monkeypatch.setattr(acquire, "cache_slug", longer_slug)
    refreshed = _api(
        checkout, "/api/plugin/github/pull-refresh", {"number": 10, "retry": True}, request
    )
    assert refreshed.exit_code == 0, refreshed.stdout
    after = _after(refreshed)
    assert after["record"] is not None, after
    assert after["record"]["pull"]["number"] == 10
    assert _api(checkout, route, None, request).payload()["record"] == after["record"]
    assert _api(other, route, None, request).payload()["record"] == after["record"]
    catalogs = list(home.glob("sources/*/pulls/catalog.sqlite3"))
    assert len(catalogs) == 1 and len(catalogs[0].parents[1].name.rpartition("-")[2]) == 19
    claimed_slug = catalogs[0].parents[1].name
    assert blob_path(home, claimed_slug, PULL_RECORD_BLOB_KIND, "10") is not None


@pytest.mark.usefixtures("fresh_checkout_state")
def test_metadata_refresh_preserves_only_the_same_readers_comparison(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github.pull_record import (
        PullRecord,
        read_pull_record,
        write_pull_record,
    )
    from tests.golden_harness import isolate_cli

    home = isolate_cli(tmp_path, monkeypatch).home
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    repository = checkout_module._resolve(checkout, home)  # pyright: ignore[reportPrivateUsage]
    assert repository is not None and repository.cached is None
    for name, value in install_fake_gh(tmp_path, files_scenario(pull_origin)).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr("metabrowser.cache.acquire.remote_url_for", lambda _source: pull_origin.url)

    async def run() -> None:
        published = await checkout_module._acquire_comparison(repository)  # pyright: ignore[reportPrivateUsage]
        original = await pulls.refresh_pull_request(published, 10)
        assert original.comparison is not None
        for change in ("none", "head", "base", "branch", "state", "reader", "comparison_head"):
            cached = original
            if change == "comparison_head":
                cached = original.model_copy(
                    update={"comparison": original.comparison.model_copy(update={"head": "f" * 40})}
                )
            await asyncio.to_thread(write_pull_record, home, published.slug, cached)
            pull = original.pull
            if change in ("head", "base"):
                side = getattr(pull, change).model_copy(update={"sha": "f" * 40})
                pull = pull.model_copy(update={change: side})
            elif change == "branch":
                pull = pull.model_copy(
                    update={"base": pull.base.model_copy(update={"ref": "other"})}
                )
            elif change == "state":
                pull = pull.model_copy(
                    update={"state": "closed" if pull.state == "open" else "open"}
                )
            reader = "gh:other" if change == "reader" else original.reader
            incoming = original.model_copy(
                update={"pull": pull, "reader": reader, "comparison": None}
            )

            async def account(reader: str = reader) -> str:
                return reader.removeprefix("gh:")

            async def api(
                *args: Any, change: str = change, incoming: PullRecord = incoming, **kwargs: Any
            ) -> PullRecord:
                assert (kwargs["previous"] is None) == (change == "reader")
                return incoming

            monkeypatch.setattr(pulls, "active_account", account)
            monkeypatch.setattr(pulls, "_read_api", api)
            refreshed = await pulls.refresh_pull_request(repository, 10)
            assert read_pull_record(home, published.slug, 10) == refreshed
            assert refreshed.comparison == (original.comparison if change == "none" else None), (
                change
            )
            assert refreshed.unavailable.get("comparison") == (
                None if change == "none" else "no_store"
            ), change

    asyncio.run(run())


@pytest.mark.usefixtures("fresh_checkout_state")
@pytest.mark.parametrize("outcome", ["success", "cancel", "failure"])
def test_acquisition_keeps_its_active_companion_bound_after_eviction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin, outcome: str
) -> None:
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github.pull_record import PullRecord, read_pull_record
    from metabrowser.builtin_plugins.github.served_pull import MAX_KEPT_PULLS
    from metabrowser.mirror_refresh import RefreshCoordinator
    from tests.golden_harness import isolate_cli

    home = isolate_cli(tmp_path, monkeypatch).home
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    repository = checkout_module._resolve(checkout, home)  # pyright: ignore[reportPrivateUsage]
    assert repository is not None
    for name, value in install_fake_gh(tmp_path, files_scenario(pull_origin)).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr("metabrowser.cache.acquire.remote_url_for", lambda _source: pull_origin.url)
    acquire = checkout_module._acquire_comparison  # pyright: ignore[reportPrivateUsage]

    async def run() -> None:
        coordinator = RefreshCoordinator(limit=1)
        entered, release = asyncio.Event(), asyncio.Event()
        state = checkout_module._checkout_state(repository)  # pyright: ignore[reportPrivateUsage]

        async def delayed(repository: checkout_module.CheckoutRepository) -> Any:
            entered.set()
            await release.wait()
            if outcome == "failure":
                raise pulls.PullDataError("network_error", "the origin is unavailable")
            return await acquire(repository)

        monkeypatch.setattr(checkout_module, "_acquire_comparison", delayed)
        try:
            assert (
                checkout_module.start_pull_refresh(
                    coordinator, repository, 10, "record", comparison=True
                )
                == "started"
            )
            await asyncio.wait_for(entered.wait(), 5)
            active = state.pulls.held(10)
            assert active is not None
            for number in range(100, 100 + MAX_KEPT_PULLS):
                await state.pulls.companion(number)
            assert state.pulls.held(10) is active
            if outcome == "cancel":
                await coordinator.aclose()
            elif outcome == "failure":
                release.set()
                await coordinator.drain(timeout_s=10)
                assert active.last is not None and active.last["outcome"] == "network_error"
                assert state.pulls.git_dir is None
            else:
                release.set()
                await coordinator.drain(timeout_s=10)
                record = read_pull_record(home, repository.slug, 10)
                assert isinstance(record, PullRecord)
                assert record.comparison is not None, record.unavailable
                assert active.published is state.pulls.published
                assert (await state.pulls.companion(10)).published is state.pulls.published
            assert state.pulls.active is None
        finally:
            release.set()
            await coordinator.aclose()

    asyncio.run(run())


@pytest.mark.usefixtures("fresh_checkout_state")
def test_metadata_refresh_keeps_comparison_published_during_its_api_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github.pull_record import read_pull_record
    from tests.golden_harness import isolate_cli

    home = isolate_cli(tmp_path, monkeypatch).home
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    repository = checkout_module._resolve(checkout, home)  # pyright: ignore[reportPrivateUsage]
    assert repository is not None and repository.cached is None
    for name, value in install_fake_gh(tmp_path, files_scenario(pull_origin)).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr("metabrowser.cache.acquire.remote_url_for", lambda _source: pull_origin.url)
    api = pulls._read_api  # pyright: ignore[reportPrivateUsage]

    async def run() -> None:
        published = await checkout_module._acquire_comparison(repository)  # pyright: ignore[reportPrivateUsage]
        entered, release = asyncio.Event(), asyncio.Event()
        first = True

        async def delayed(*args: Any, **kwargs: Any) -> Any:
            nonlocal first
            if first:
                first = False
                assert kwargs["previous"] is None
                entered.set()
                await release.wait()
            return await api(*args, **kwargs)

        monkeypatch.setattr(pulls, "_read_api", delayed)
        metadata = asyncio.create_task(pulls.refresh_pull_request(repository, 10))
        try:
            await asyncio.wait_for(entered.wait(), 5)
            shared = await pulls.refresh_pull_request(published, 10)
            assert shared.comparison is not None
            release.set()
            refreshed = await metadata
            assert refreshed.comparison == shared.comparison
            assert "comparison" not in refreshed.unavailable
            assert read_pull_record(home, published.slug, 10) == refreshed
        finally:
            release.set()
            await metadata

    asyncio.run(run())


# ── Comparison preparation ─────────────────────────────────────────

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


@pytest.mark.usefixtures("fresh_checkout_state")
def test_conversation_alone_never_creates_a_store_or_runs_git(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """Idle preparation needs a store a reader's Changes attached (Review D1).

    Before, an idle request acquired an overlay store, fetching every branch and tag the
    checkout lacked, and every later Conversation refresh then fetched into it: 21 Git
    calls for the idle request and 22 and 18 with 2 and 1 origin fetches for the two
    refreshes below, in review D's measurement. Mutation check: drop the store condition
    from ``start_pull_refresh`` and the route, and the idle request starts that acquisition.
    """

    session = _Session(tmp_path, monkeypatch, pull_origin)
    record = session.after({"number": 10, "retry": True})
    assert record["record"]["unavailable"]["comparison"] == "no_store"
    idle = session.post({"number": 10, "prepare_comparison": record["record_revision"]})
    assert idle.payload()["refresh"] == "not_due"
    for number in (9, 10):
        assert session.after({"number": number, "retry": True})["comparison_route"] is None
    assert session.git() == []
    assert not list((session.home / "repos").iterdir())
    assert fingerprint(session.checkout) == session.before


@pytest.mark.usefixtures("fresh_checkout_state")
def test_idle_comparison_fetches_only_its_pull_request_into_the_attached_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """Optional work costs what its comparison needs, not what the origin has since gained."""

    session = _Session(tmp_path, monkeypatch, pull_origin)
    record = session.attach_store()
    stamp = session.stamp(9)
    _push_unfetched_branches(pull_origin, 25)
    refs = session.store_refs()

    stale = session.post({"number": 9, "prepare_comparison": "a" * 64})
    assert stale.payload()["refresh"] == "not_due"
    after = session.after({"number": 9, "prepare_comparison": record["record_revision"]})
    assert after["comparison_route"] is not None, after
    assert after["fetched_at"] == record["fetched_at"]
    assert after["last_refresh"] == record["last_refresh"]
    assert session.stamp(9) == stamp
    calls = session.git()
    # The head by its pull-request ref and the observed base by its commit: nothing else.
    fetches = [call.split() for call in calls if _subcommand(call) == "fetch"]
    base = record["record"]["pull"]["base"]["sha"]
    wanted = [words[-1].split(":")[0].removeprefix("+") for words in fetches]
    assert wanted == ["refs/pull/9/head", base], fetches
    assert not any(_subcommand(call) == "ls-remote" for call in calls), calls
    assert not any("later-" in ref for ref in session.store_refs())
    assert len(session.store_refs()) <= len(refs) + 1
    assert session.gh() == []

    again = session.post({"number": 9, "prepare_comparison": record["record_revision"]})
    assert again.payload()["refresh"] == "not_due"
    clicked = session.after({"number": 9, "retry": True, "comparison": True})
    assert clicked["comparison_route"] == after["comparison_route"]
    assert session.gh() == []
    assert fingerprint(session.checkout) == session.before


@pytest.mark.usefixtures("fresh_checkout_state")
def test_a_failed_idle_comparison_reports_nothing_and_is_not_repeated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """Idle work never writes the refresh stamp (Review A1).

    Before, the failure became ``last_refresh``, and Conversation said the last refresh
    failed for work the reader never asked for.
    """

    session = _Session(tmp_path, monkeypatch, pull_origin)
    record = session.attach_store()
    stamp = session.stamp(9)
    moved = pull_origin.path.with_name("moved-origin.git")
    pull_origin.path.rename(moved)
    try:
        idle = session.after({"number": 9, "prepare_comparison": record["record_revision"]})
        assert idle["last_refresh"] == record["last_refresh"]
        assert idle["record_revision"] == record["record_revision"]
        assert session.stamp(9) == stamp
        assert [_subcommand(call) for call in session.git()].count("fetch") == 1
        again = session.post({"number": 9, "prepare_comparison": record["record_revision"]})
        assert again.payload()["refresh"] == "not_due"
        assert session.git() == []
    finally:
        moved.rename(pull_origin.path)
    assert session.gh() == []


@pytest.mark.usefixtures("fresh_checkout_state")
def test_a_comparison_from_the_cached_record_keeps_the_metadata_stamp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """Only a metadata read writes a success stamp (Review A1).

    Before, a comparison prepared from the cached record stamped success at the time of
    the click, though nothing was read from GitHub.
    """

    session = _Session(tmp_path, monkeypatch, pull_origin)
    session.after({"number": 10, "retry": True})
    stamp = session.stamp(10)
    session.gh()
    session.now(FETCHED_AT + timedelta(seconds=30))
    changes = session.after({"number": 10, "retry": True, "comparison": True})
    assert changes["comparison_route"] is not None
    assert session.gh() == []
    assert session.stamp(10) == stamp
    assert changes["last_refresh"]["at"] == "2026-09-17T12:00:00Z"


@pytest.mark.usefixtures("fresh_checkout_state")
@pytest.mark.parametrize("why", ["stale", "rate_limited", "another_reader"])
def test_changes_reads_github_first_unless_the_cached_record_is_current(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin, why: str
) -> None:
    """A stale record, a failure since it, or another reader's record is refreshed first.

    Review A2: before, Changes prepared any cached record of the same source with
    no GitHub read, and a rate limit's stamp was replaced by a success nothing read.
    """
    from metabrowser.builtin_plugins.github.pull_record import (
        PullRefreshStamp,
        read_pull_record,
        write_pull_record,
    )

    session = _Session(tmp_path, monkeypatch, pull_origin)
    session.after({"number": 10, "retry": True})
    session.gh()
    clicked_at = FETCHED_AT + timedelta(seconds=40)
    held = session.state().pulls
    if why == "stale":
        clicked_at = FETCHED_AT + timedelta(days=2)
    elif why == "rate_limited":
        write_pull_refresh(
            held.home,
            held.slug,
            10,
            PullRefreshStamp(
                outcome="rate_limited",
                message="GitHub's API rate limit was reached",
                reset_at="2026-09-17T13:00:00Z",
                at="2026-09-17T12:00:30Z",
            ),
            expected=None,
        )
    else:
        cached = read_pull_record(held.home, held.slug, 10)
        assert not isinstance(cached, str)
        write_pull_record(
            held.home, held.slug, cached.model_copy(update={"reader": f"gh:{ANOTHER_READER}"})
        )
    session.now(clicked_at)
    changes = session.after({"number": 10, "retry": True, "comparison": True})
    assert changes["comparison_route"] is not None, changes
    assert session.gh(), "the comparison request read GitHub"
    assert changes["fetched_at"] == clicked_at.strftime("%Y-%m-%dT%H:%M:%SZ")
    assert changes["last_refresh"] == {
        "outcome": "succeeded",
        "message": None,
        "reset_at": None,
        "at": changes["fetched_at"],
    }
    assert changes["record"]["reader"] == f"gh:{READER}"


@pytest.mark.usefixtures("fresh_checkout_state")
def test_attaching_a_store_keeps_the_observed_reader_for_reader_scoped_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """Review B2: the bind no longer forgets the reader, and no refresh follows it.

    Each check below admits data of any reader when the observed reader is ``None``, as it
    was after the bind before; the last assertions show that for the two that read cores.
    """
    from metabrowser.builtin_plugins.github.pull_catalog import catalog_members
    from metabrowser.builtin_plugins.github.pull_core_cache import (
        read_cached_core,
        write_cached_cores,
    )
    from metabrowser.builtin_plugins.github.pull_cores import CoreRequest, cached_batch
    from metabrowser.builtin_plugins.github.pull_list import ListedRepository
    from metabrowser.builtin_plugins.github.pull_record import read_pull_record, write_pull_record
    from metabrowser.builtin_plugins.github.served_pull import cached_comparison_record
    from tests.github_pull_fixture import list_entries, list_page, seed_catalog

    session = _Session(tmp_path, monkeypatch, pull_origin)
    session.attach_store()
    held = session.state().pulls
    assert held.git_dir is not None
    assert held.observed_reader == f"gh:{READER}"
    published = held.published

    # The comparison and the idle job admit only the observed reader's record.
    mine = read_pull_record(held.home, held.slug, 10)
    assert not isinstance(mine, str)
    theirs = mine.model_copy(update={"reader": f"gh:{ANOTHER_READER}"})
    write_pull_record(held.home, held.slug, theirs, store_id=published.store_id)
    assert cached_comparison_record(published, held.observed_reader, 10) is None
    # An image of that record's comparison is refused: the pair is not admitted.
    from metabrowser.git.tree_source import GitPath

    envelope = session.get("/api/plugin/github/pull?number=10").payload()
    query = envelope["comparison_route"].split("?", 1)[1]
    readme = GitPath.from_display("README.md").to_wire()
    snapshot = session.get(f"/api/plugin/github/pull-image?{query}&side=new&path={readme}")
    assert snapshot.exit_code != 0, snapshot.stdout
    assert '"code": "snapshot_expired"' in snapshot.stdout, snapshot.stdout

    # Core admission and cached cores refuse another reader's catalog.
    lists = list_entries(pull_origin)
    items = [*lists[list_page("all")]["body"], *lists[list_page("all", 2)]["body"]]
    repository = ListedRepository(held.home, held.slug, "octo", "demo")
    catalog = seed_catalog(repository, items, reader=ANOTHER_READER)
    ask = CoreRequest("all", "octo", catalog.generation("all"), (10,))
    _, members = catalog_members(held.home, held.slug, "all", (10,))
    write_cached_cores(held.home, held.slug, catalog, members, {10: mine.pull}, FETCHED_AT)
    held.observe_catalog(catalog)
    assert held.observed_reader == f"gh:{READER}"
    assert cached_batch(held, ask) is None
    assert read_cached_core(held.home, held.slug, 10, reader=held.observed_reader) is None
    # The mutation: the reader the bind used to forget.
    held.observed_reader = None
    assert cached_batch(held, ask) is not None
    assert read_cached_core(held.home, held.slug, 10, reader=held.observed_reader) is not None


def test_a_catalog_from_another_account_changes_the_reader_after_a_bind() -> None:
    """Review E5: a store bind keeps the catalog the reader was observed with.

    So after ``gh auth switch`` a catalog the other account writes changes the observed
    reader whether or not a store was attached meanwhile. A bind to another source forgets
    both.
    """
    from types import SimpleNamespace

    from metabrowser.builtin_plugins.github.pull_list import ListedRepository
    from metabrowser.builtin_plugins.github.served_pull import ServedPulls

    listed = ListedRepository(home=Path("/nonexistent"), slug="s", owner="octo", repo="demo")

    def store(source: str) -> Any:
        normalized = SimpleNamespace(normalized=source)
        return SimpleNamespace(source=normalized, home=listed.home, slug="s", git_dir=None)

    def catalog(reader: str, epoch: str) -> Any:
        return SimpleNamespace(source=listed.source, repository_id="R", reader=reader, epoch=epoch)

    readers: dict[bool, str | None] = {}
    for bind in (False, True):
        served = ServedPulls(listed)
        served.observe_catalog(catalog("gh:alice", "e1"))
        served.observe_reader(listed, "gh:alice")
        if bind:
            served.bind(store(listed.source))
        served.observe_catalog(catalog("gh:bob", "e2"))
        readers[bind] = served.observed_reader
    assert readers == {False: "gh:bob", True: "gh:bob"}
    served.bind(store("https://github.com/octo/other"))
    assert served.observed_reader is None and served.core_catalog_identity is None


@pytest.mark.usefixtures("fresh_checkout_state")
@pytest.mark.parametrize("winner_compared", [True, False])
def test_a_comparison_that_loses_publication_adopts_the_winner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin, winner_compared: bool
) -> None:
    """Review A6: the checkout job adopts a record another writer published first.

    A winner with a comparison ends the request; one without it is read from GitHub again.
    """
    from metabrowser.builtin_plugins.github.pull_record import PullRecord

    session = _Session(tmp_path, monkeypatch, pull_origin)
    session.attach_store()
    stamp = session.stamp(9)
    real = pulls.write_pull_record
    winners: list[PullRecord] = []

    def first_writer_wins(home: Any, slug: str, record: PullRecord, **kwargs: Any) -> Any:
        if record.number == 9 and not winners:
            update: dict[str, Any] = {"fetched_at": "2026-09-17T12:00:05Z"}
            if not winner_compared:
                update["comparison"] = None
            winners.append(record.model_copy(update=update))
            real(home, slug, winners[0], store_id=kwargs.get("store_id"))
        return real(home, slug, record, **kwargs)

    monkeypatch.setattr(pulls, "write_pull_record", first_writer_wins)
    changes = session.after({"number": 9, "retry": True, "comparison": True})
    assert winners
    if winner_compared:
        assert changes["fetched_at"] == "2026-09-17T12:00:05Z"
        assert changes["comparison_route"] is not None
        assert session.gh() == []
        assert session.stamp(9) == stamp
    else:
        assert session.gh(), "a winner without a comparison is read again"
        assert changes["comparison_route"] is not None


# ── Follow-up review E ──────────────────────────────────────────────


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


@pytest.mark.usefixtures("fresh_checkout_state")
def test_a_failed_idle_comparison_leaves_the_shared_record_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """Review E1 on #348: idle work publishes only a computed comparison.

    The record names a base only the origin has, and the origin is gone. Before, the idle
    request wrote `fetch_failed` into the record every server reads, so Conversation said
    Changes could not be read and Changes stopped asking for the comparison by itself.
    """
    from metabrowser.builtin_plugins.github.pull_record import read_pull_record, write_pull_record
    from metabrowser.builtin_plugins.github.served_pull import record_revision

    session = _Session(tmp_path, monkeypatch, pull_origin)
    session.attach_store()
    held = session.state().pulls
    current = read_pull_record(held.home, held.slug, 10)
    assert not isinstance(current, str) and current.comparison is not None
    base = _origin_only_commit(pull_origin, current.pull.base.sha)
    observed = current.model_copy(
        update={
            "comparison": None,
            "unavailable": {**current.unavailable, "comparison": "no_store"},
            "pull": current.pull.model_copy(
                update={"base": current.pull.base.model_copy(update={"sha": base})}
            ),
        }
    )
    write_pull_record(held.home, held.slug, observed)
    revision = record_revision(observed.model_dump(mode="json"))
    stamp = session.stamp(10)
    moved = pull_origin.path.with_name("moved-origin.git")
    pull_origin.path.rename(moved)
    try:
        idle = session.after({"number": 10, "prepare_comparison": revision})
        assert [_subcommand(call) for call in session.git()].count("fetch") == 1
        again = session.post({"number": 10, "prepare_comparison": revision})
        assert again.payload()["refresh"] == "not_due", "the failed revision is not tried again"
    finally:
        moved.rename(pull_origin.path)
    assert read_pull_record(held.home, held.slug, 10) == observed
    assert idle["record"]["unavailable"]["comparison"] == "no_store"
    assert idle["state"] == "stale", "Changes still finds the record to ask about"
    assert session.stamp(10) == stamp and session.gh() == []


@pytest.mark.usefixtures("fresh_checkout_state")
def test_idle_work_never_deepens_an_uncertain_base(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """Review E1: deepening fetches more than the head and base, so only a reader's runs it."""
    from metabrowser.builtin_plugins.github.pull_record import read_pull_record
    from metabrowser.cache.pull_refs import BaseUncertainError

    session = _Session(tmp_path, monkeypatch, pull_origin)
    record = session.attach_store()
    deepened: list[int] = []

    async def uncertain(_published: Any, **kwargs: Any) -> Any:
        raise BaseUncertainError(base_commit=kwargs["base_sha"], base_from="base_sha")

    async def deepen(_published: Any, number: int, **_kwargs: Any) -> Any:
        deepened.append(number)
        raise AssertionError("idle work must not deepen")

    monkeypatch.setattr(pulls, "comparison_endpoints", uncertain)
    monkeypatch.setattr(pulls, "deepen_until_certain", deepen)
    held = session.state().pulls
    before = read_pull_record(held.home, held.slug, 9)
    session.after({"number": 9, "prepare_comparison": record["record_revision"]})
    assert deepened == []
    assert read_pull_record(held.home, held.slug, 9) == before


@pytest.mark.usefixtures("fresh_checkout_state")
@pytest.mark.parametrize("failure", ["git_unavailable", "disk_full"])
def test_a_failed_changes_is_reported_after_its_own_pending_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin, failure: str
) -> None:
    """Review E3: the failure stamp describes the pending record this request wrote.

    Before, the stamp expected the record from before the request and was refused, and
    the failure was not kept in memory either, so the envelope still said `succeeded`.
    """
    from metabrowser.builtin_plugins.github.pull_record import read_pull_record
    from metabrowser.cache.pull_refs import BaseUncertainError
    from metabrowser.git.process import GitUnavailableError

    session = _Session(tmp_path, monkeypatch, pull_origin)
    session.attach_store()
    real_endpoints = pulls.comparison_endpoints

    async def uncertain(_published: Any, **kwargs: Any) -> Any:
        raise BaseUncertainError(base_commit=kwargs["base_sha"], base_from="base_sha")

    async def deepen(published: Any, _number: int, **kwargs: Any) -> Any:
        if failure == "git_unavailable":
            raise GitUnavailableError("could not run git: resource temporarily unavailable")
        return await real_endpoints(
            published,
            head=kwargs["head"],
            base_sha=kwargs["uncertain"].base_commit,
            base_branch=None,
            open_pull=False,
        )

    writes: list[str | None] = []
    real_write = pulls.write_pull_record

    def write(home: Any, slug: str, record: Any, **kwargs: Any) -> Any:
        if record.number == 9:
            writes.append(record.unavailable.get("comparison"))
            if failure == "disk_full" and len(writes) == 2:
                raise OSError(28, "No space left on device")
        return real_write(home, slug, record, **kwargs)

    monkeypatch.setattr(pulls, "comparison_endpoints", uncertain)
    monkeypatch.setattr(pulls, "deepen_until_certain", deepen)
    monkeypatch.setattr(pulls, "write_pull_record", write)
    from tests.test_cli_github_checkout_golden import _after  # pyright: ignore[reportPrivateUsage]

    asked = _api(
        session.checkout,
        _REFRESH,
        {"number": 9, "retry": True, "comparison": True},
        session.request,
    )
    assert asked.exit_code == 1, "a one-shot request reports the failure"
    changes = _after(asked)
    held = session.state().pulls
    on_disk = read_pull_record(held.home, held.slug, 9)
    assert not isinstance(on_disk, str)
    assert on_disk.unavailable["comparison"] == "base_uncertain"
    expected = "git_failed" if failure == "git_unavailable" else "cache_unwritable"
    assert changes["last_refresh"]["outcome"] == expected
    stamp = json.loads(session.stamp(9))
    assert stamp["outcome"] == expected


@pytest.mark.usefixtures("fresh_checkout_state")
def test_changes_that_promoted_a_failing_idle_fetch_does_not_repeat_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """Review E4: the idle failure a reader promoted becomes the reader's, fetched once.

    Before, the reader waited for the idle fetch to fail and then for its own second
    fetch: 4.21 s over two attempts in review E's run.
    """
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.mirror_refresh import RefreshCoordinator

    session = _Session(tmp_path, monkeypatch, pull_origin)
    record = session.attach_store()
    calls = _slow_git(tmp_path, monkeypatch, "refs/pull/9/head", 1)
    moved = pull_origin.path.with_name("moved-origin.git")
    repository = _checkout_repository()

    async def run() -> None:
        coordinator = RefreshCoordinator()
        try:
            assert (
                checkout_module.start_pull_refresh(
                    coordinator,
                    repository,
                    9,
                    "record",
                    comparison=True,
                    eager_revision=record["record_revision"],
                )
                == "started"
            )
            for _ in range(400):
                if calls.exists():
                    break
                await asyncio.sleep(0.025)
            assert calls.exists(), "the idle fetch never started"
            assert (
                checkout_module.start_pull_refresh(
                    coordinator, repository, 9, "record", comparison=True
                )
                == "joined"
            )
            await coordinator.drain(timeout_s=30)
        finally:
            await coordinator.aclose()

    pull_origin.path.rename(moved)
    try:
        asyncio.run(run())
    finally:
        moved.rename(pull_origin.path)
    assert len(calls.read_text().split()) == 1
    companion = session.state().pulls.held(9)
    assert companion is not None and companion.last is not None
    assert companion.last["outcome"] == "fetch_failed"


@pytest.mark.usefixtures("fresh_checkout_state")
def test_changes_waits_for_another_process_cold_open_without_a_network_slot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """Review E6: a reader's acquisition waits out another process's holding nothing.

    Before, the job held one of the two network slots for the whole wait, up to
    `RESERVATION_WAIT_S`, and reported a generic message without the lock's name.
    """
    import threading

    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.cache import acquire as acquire_module
    from metabrowser.cache.identity import source_identity
    from metabrowser.cache.layout import open_cache
    from metabrowser.cache.locks import source_acquisition_lock, source_acquisition_lock_name
    from metabrowser.mirror_refresh import MAX_CONCURRENT_REFRESHES, RefreshCoordinator

    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    home = tmp_path / "home"
    repository = checkout_module._resolve(checkout, home)  # pyright: ignore[reportPrivateUsage]
    assert repository is not None
    monkeypatch.setattr("metabrowser.cache.acquire.remote_url_for", lambda _s: pull_origin.url)
    monkeypatch.setattr(acquire_module, "RESERVATION_WAIT_S", 1.0)
    source = repository.git_source
    source_id = source_identity(source.transport, source.normalized)
    opened = open_cache(home).home
    ready, done = threading.Event(), threading.Event()
    held: list[Any] = []

    def other_process() -> None:
        held.append(source_acquisition_lock(opened, source_id))
        ready.set()
        done.wait(10)
        held[0].release()

    thread = threading.Thread(target=other_process)
    thread.start()
    assert ready.wait(5)
    free: list[int] = []

    async def run() -> None:
        coordinator = RefreshCoordinator()
        try:
            assert (
                checkout_module.start_pull_refresh(
                    coordinator, repository, 10, "record", comparison=True
                )
                == "started"
            )
            key = checkout_module.checkout_job_key(repository, 10)
            while coordinator.running(key):
                free.append(coordinator.slot()._value)  # pyright: ignore[reportPrivateUsage]
                await asyncio.sleep(0.05)
        finally:
            await coordinator.aclose()

    try:
        asyncio.run(run())
    finally:
        done.set()
        thread.join(5)
    assert free and min(free) == MAX_CONCURRENT_REFRESHES
    companion = checkout_module.checkout_pulls(repository).held(10)
    assert companion is not None and companion.last is not None
    assert companion.last["outcome"] == "refreshing_elsewhere"
    assert source_acquisition_lock_name(source_id) in (companion.last["message"] or "")


@pytest.mark.usefixtures("fresh_checkout_state")
def test_a_due_automatic_refresh_promotes_idle_work_to_a_metadata_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """Review E8: an automatic refresh no longer joins idle work that reads nothing."""
    from functools import partial

    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github import pull_route
    from metabrowser.mirror_refresh import RefreshCoordinator

    session = _Session(tmp_path, monkeypatch, pull_origin)
    record = session.attach_store()
    calls = _slow_git(tmp_path, monkeypatch, "refs/pull/9/head", 2)
    repository = _checkout_repository()
    outcome: dict[str, Any] = {}

    async def run() -> None:
        coordinator = RefreshCoordinator()
        host = pull_route.PullHost(
            checkout_module.checkout_pulls(repository),
            lambda n: coordinator.running(checkout_module.checkout_job_key(repository, n)),
            partial(checkout_module.start_pull_refresh, coordinator, repository),
            partial(
                checkout_module.start_pull_refresh,
                coordinator,
                repository,
                ask="record",
                comparison=True,
            ),
            coordinator,
            lambda n, rev: checkout_module.start_pull_refresh(
                coordinator, repository, n, "record", comparison=True, eager_revision=rev
            ),
            partial(checkout_module.comparison_preparing, coordinator, repository),
        )
        try:
            idle = pull_route.RefreshRequest(9, False, prepare_comparison=record["record_revision"])
            assert await pull_route.start_refresh(host, idle) == "started"
            for _ in range(400):
                if calls.exists():
                    break
                await asyncio.sleep(0.025)
            automatic = pull_route.RefreshRequest(9, False)
            outcome["automatic"] = await pull_route.start_refresh(host, automatic)
            outcome["preparing"] = host.preparing is not None and host.preparing(9)
            await coordinator.drain(timeout_s=30)
        finally:
            await coordinator.aclose()

    asyncio.run(run())
    assert outcome == {"automatic": "joined", "preparing": False}
    assert any("pulls/9" in call for call in session.gh()), "the promoted job read GitHub"


@pytest.mark.usefixtures("fresh_checkout_state")
def test_a_reader_s_failure_is_reported_even_when_its_stamp_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """Review E3: this server reports a failed Changes whatever the disk now holds.

    Another writer's newer observation refuses the stamp, as it should; before, the
    in-memory outcome was dropped with it, and the reader saw `succeeded`.
    """
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.builtin_plugins.github.gh_lists import PullDataError
    from metabrowser.builtin_plugins.github.pull_record import read_pull_record, write_pull_record

    session = _Session(tmp_path, monkeypatch, pull_origin)
    session.attach_store()
    held = session.state().pulls
    observed = read_pull_record(held.home, held.slug, 9)
    assert not isinstance(observed, str)
    newer = observed.model_copy(update={"fetched_at": "2026-09-17T12:00:05Z"})
    write_pull_record(held.home, held.slug, newer)
    stamp = session.stamp(9)

    async def run() -> Any:
        companion = await held.companion(9)
        await checkout_module._keep_comparison_failure(  # pyright: ignore[reportPrivateUsage]
            companion,
            _checkout_repository(),
            PullDataError("network_error", "the origin is unavailable"),
            expected=observed,
        )
        return companion

    companion = asyncio.run(run())
    assert session.stamp(9) == stamp, "the stamp describes no newer observation"
    assert companion.last is not None and companion.last["outcome"] == "network_error"


@pytest.mark.usefixtures("fresh_checkout_state")
@pytest.mark.parametrize("kept", [True, False], ids=["kept", "off"])
def test_the_prefetchs_attach_keeps_no_store_where_none_of_the_origin_is_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin, kept: bool
) -> None:
    """Review B1 of #762: with ``METABROWSER_ORIGIN_STORE=0`` the Pulls tab's prefetch still
    attached the checkout's store for its lists of changed files, which fetched the origin,
    though no reader asked for a comparison. Now it attaches none and each list goes to
    GitHub; kept, it attaches the store as before."""
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.checkout_store import ORIGIN_STORE_ENV
    from tests.golden_harness import isolate_cli

    if kept:
        monkeypatch.delenv(ORIGIN_STORE_ENV, raising=False)
    else:
        monkeypatch.setenv(ORIGIN_STORE_ENV, "0")
    home = isolate_cli(tmp_path, monkeypatch).home
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    repository = checkout_module._resolve(checkout, home)  # pyright: ignore[reportPrivateUsage]
    assert repository is not None
    for name, value in install_fake_gh(tmp_path, files_scenario(pull_origin)).items():
        monkeypatch.setenv(name, value)
    fetched: list[str] = []

    def origin_url(_source: object) -> str:
        fetched.append("origin")
        return pull_origin.url

    monkeypatch.setattr("metabrowser.cache.acquire.remote_url_for", origin_url)

    async def run() -> object:
        async with checkout_module.checkout_store_turn(repository, lambda: None):
            return await checkout_module.attach_store_for_lists(repository)

    attached = asyncio.run(run())
    state = checkout_module._checkout_state(repository)  # pyright: ignore[reportPrivateUsage]
    assert (attached is not None, state.pulls.git_dir is not None, bool(fetched)) == (
        kept,
        kept,
        kept,
    )


@pytest.mark.usefixtures("fresh_checkout_state", "keeps_origin_store")
def test_the_prefetchs_attach_gives_way_to_a_readers_and_binds_one_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """The prefetch attaches a checkout's store at the store turn as background work: a
    reader's comparison that starts waiting cancels it and attaches its own, and a later
    attach finds that store and binds nothing again (:mod:`.pull_prefetch`)."""
    from metabrowser.builtin_plugins.github import checkout as checkout_module
    from metabrowser.mirror_refresh import RefreshCoordinator
    from tests.golden_harness import isolate_cli

    home = isolate_cli(tmp_path, monkeypatch).home
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    repository = checkout_module._resolve(checkout, home)  # pyright: ignore[reportPrivateUsage]
    assert repository is not None
    for name, value in install_fake_gh(tmp_path, files_scenario(pull_origin)).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr("metabrowser.cache.acquire.remote_url_for", lambda _source: pull_origin.url)
    acquire = checkout_module._acquire_comparison  # pyright: ignore[reportPrivateUsage]

    async def run() -> None:
        coordinator = RefreshCoordinator(limit=1)
        state = checkout_module._checkout_state(repository)  # pyright: ignore[reportPrivateUsage]
        entered = asyncio.Event()
        calls = 0

        async def delayed(repository: checkout_module.CheckoutRepository) -> Any:
            nonlocal calls
            calls += 1
            if calls == 1:
                # The prefetch's attach waits here until a reader preempts it.
                entered.set()
                await asyncio.Event().wait()
            return await acquire(repository)

        monkeypatch.setattr(checkout_module, "_acquire_comparison", delayed)

        async def prefetch_attach() -> object:
            me = asyncio.current_task()
            assert me is not None
            async with checkout_module.checkout_store_turn(repository, me.cancel):
                return await checkout_module.attach_store_for_lists(repository)

        background = asyncio.create_task(prefetch_attach())
        try:
            await asyncio.wait_for(entered.wait(), 5)
            assert (
                checkout_module.start_pull_refresh(
                    coordinator, repository, 10, "record", comparison=True
                )
                == "started"
            )
            await asyncio.wait((background,), timeout=5)
            assert background.cancelled()
            await coordinator.drain(timeout_s=10)
            bound = state.pulls.published
            assert state.pulls.git_dir is not None
            again = asyncio.create_task(prefetch_attach())
            assert await asyncio.wait_for(again, 5) is bound
            assert state.pulls.published is bound
            assert calls == 2
        finally:
            background.cancel()
            await coordinator.aclose()

    asyncio.run(run())
