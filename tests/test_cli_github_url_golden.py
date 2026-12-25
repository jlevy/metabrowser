"""Golden CLI transcript: every GitHub URL shape opened end to end, with no network.

Each command runs the production CLI in-process, as ``tests/test_cli_git_pin_golden.py``
does, with two substitutions and nothing else:

- ``metabrowser.cache.acquire.remote_url_for`` fetches ``https://github.com/octo/demo``
  from the local origin in ``tests/github_origin.py``, so the store, the source alias,
  and every line of output carry the canonical GitHub identity while no request leaves
  the machine; and
- the GitHub provider sees no ``gh``, so there is no size check and no credential
  helper (both are covered in ``tests/test_github_provider.py`` and
  ``tests/test_github_credentials.py``).

Pull-request URLs run against a ``gh`` that fails every command, so they show the
fallback to what the mirror answers without pull-request data. Reading that data is
``tests/test_cli_github_pull_golden.py``, with a fake ``gh`` that answers.

The Git floor and the clock are replaced as in the other acquisition goldens
(``tests/golden_harness.py``). Real HTTPS is the opt-in live smoke test,
``tests/test_github_live_smoke.py``. Refusals that stop at classification need no Git
and run as a subprocess in ``tests/golden/cli-github-urls.tryscript.md``.

What an origin answers for a repository it does not show cannot be asked for without the
network, so ``cli-github-not-found.txt`` answers ``ls-remote`` with the text Git printed
for one; its test says what is substituted.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from metabrowser.cache import acquire
from metabrowser.cache.urls import GitSource
from metabrowser.git.process import GitCommandError
from metabrowser.git.tree_source import GitPath
from tests.git_pin_harness import git_env
from tests.github_origin import FIRST_COMMIT, SECOND_COMMIT, _commit, github_origin
from tests.golden_harness import (
    Invocation,
    check_golden,
    isolate_cli,
    label_home,
    quoted,
    run_metab,
)
from tests.required_tools import needs_git

pytestmark = [
    needs_git,
    pytest.mark.skipif(os.name != "posix", reason="owner-only cache is POSIX-only"),
]

CANONICAL = "https://github.com/octo/demo"
REPO = "https://github.com/octo/demo"
RAW = "https://raw.githubusercontent.com/octo/demo"


def _stand_in(monkeypatch: pytest.MonkeyPatch, origin: Path) -> None:
    local = f"file://{origin.resolve()}"

    def remote_url_for(source: GitSource) -> str:
        return local if source.normalized == CANONICAL else source.normalized

    monkeypatch.setattr("metabrowser.cache.acquire.remote_url_for", remote_url_for)
    monkeypatch.setattr("metabrowser.builtin_plugins.github.provider.gh_executable", lambda: None)
    # Every other gh run finds one that fails first on PATH, so nothing here can reach
    # the gh a developer has signed in.
    failing = origin.parent / "failing-gh"
    failing.mkdir(exist_ok=True)
    gh = failing / "gh"
    gh.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    gh.chmod(0o755)
    monkeypatch.setenv("PATH", f"{failing}{os.pathsep}{os.environ.get('PATH', '')}")


def _add_unicode_branch(origin: Path) -> None:
    """``unicode``: the first commit plus ``docs/雪.md``, a path a person pastes raw,
    ``docs/a<U+202E>b.md``, whose name holds a right-to-left override, and
    ``docs/❤️.md``, an emoji whose variation selector U+FE0F is part of its name.

    The shared origin's commit IDs are pinned by every GitHub golden, so the name lives
    on a branch of its own, written with a fixed committer and date.
    """

    stream = _commit(
        "refs/heads/unicode",
        "a name outside ASCII",
        {
            "docs/雪.md".encode(): b"# Snow\n",
            f"docs/a{chr(0x202E)}b.md".encode(): b"# Override\n",
            f"docs/{chr(0x2764)}{chr(0xFE0F)}.md".encode(): b"# Heart\n",
        },
        parent=FIRST_COMMIT,
        when=1767236400,
    )
    subprocess.run(
        ["git", "--git-dir", str(origin), "fast-import", "--quiet"],
        check=True,
        capture_output=True,
        input=stream + b"done\n",
        env=git_env(origin.parent),
    )


def _block(args: list[str], result: Invocation) -> str:
    return result.block(" ".join(quoted(arg) for arg in args))


# U+2764 HEAVY BLACK HEART and U+FE0F VARIATION SELECTOR-16: the emoji ❤️.
HEART = f"{chr(0x2764)}{chr(0xFE0F)}"
OPENED: list[list[str]] = [
    ["fetch", f"{REPO.replace('octo/demo', 'Octo/Demo')}.git"],
    ["fetch", "https://www.github.com/octo/demo/"],
    ["fetch", "git@github.com:octo/demo.git"],
    # The default port, a tab parameter, and a fragment, as copied from a repository page.
    ["fetch", "https://github.com:443/octo/demo?tab=readme-ov-file#readme"],
    ["fetch", f"{REPO}/tree/release/v1/docs"],
    ["fetch", f"{REPO}/blob/topic/README.md?plain=1&utm_source=chat#L3-L4"],
    ["fetch", f"{REPO}/blob/v1.0/docs/v1.md#L1C3-L1C9"],
    ["fetch", f"{REPO}/tree/refs/tags/same"],
    ["fetch", f"{REPO}/tree/523f/docs"],
    ["fetch", f"{REPO}/commit/523F476"],
    ["fetch", f"{REPO}/pull/7/files"],
    ["fetch", f"{REPO}/pull/7/commits/89e0fad"],
    ["fetch", f"{REPO}/pulls"],
    ["fetch", f"{REPO}/issues"],
    ["fetch", f"{REPO}/issues/42#issuecomment-99"],
    ["fetch", f"{RAW}/refs/heads/release/v1/docs/v1.md"],
    ["fetch", f"{RAW}/topic/docs/My%20Notes.md"],
    ["show", "docs/v1.md", "-C", f"{REPO}/blob/release/v1/docs/v1.md#L1"],
    ["api", "/api/git/repo", "-C", f"{REPO}/tree/release/v1"],
    ["api", "/api/tree?depth=1", "-C", f"{REPO}/tree/v1.0"],
    ["api", "/api/git/repo", "-C", f"{REPO}/pull/7"],
    ["fetch", f"{REPO}/blob/HEAD/docs/guide.md"],
    # Pasted as an address bar shows it, and as a browser sends it: each raw spelling
    # opens what its encoded one opens (RAW_AND_ENCODED).
    ["fetch", f"{REPO}/blob/topic/docs/My Notes.md"],
    ["fetch", f"{REPO}/blob/topic/docs/My%20Notes.md"],
    ["fetch", f"{RAW}/topic/docs/My Notes.md"],
    ["fetch", f"{REPO}/blob/unicode/docs/雪.md#L1"],
    ["fetch", f"{REPO}/blob/unicode/docs/%E9%9B%AA.md#L1"],
    # A name holding a right-to-left override prints it as U+FFFD.
    ["fetch", f"{REPO}/blob/unicode/docs/a%E2%80%AEb.md"],
    # An emoji name keeps its variation selector, pasted raw or encoded.
    ["fetch", f"{REPO}/blob/unicode/docs/{HEART}.md"],
    ["fetch", f"{REPO}/blob/unicode/docs/%E2%9D%A4%EF%B8%8F.md"],
]
# The raw spellings above, each with the encoded one it must equal.
RAW_AND_ENCODED: list[tuple[str, str]] = [
    (f"{REPO}/blob/topic/docs/My Notes.md", f"{REPO}/blob/topic/docs/My%20Notes.md"),
    (f"{RAW}/topic/docs/My Notes.md", f"{RAW}/topic/docs/My%20Notes.md"),
    (f"{REPO}/blob/unicode/docs/雪.md#L1", f"{REPO}/blob/unicode/docs/%E9%9B%AA.md#L1"),
    (f"{REPO}/blob/unicode/docs/{HEART}.md", f"{REPO}/blob/unicode/docs/%E2%9D%A4%EF%B8%8F.md"),
]
REFUSED: list[list[str]] = [
    ["fetch", f"{REPO}/tree/nope/docs"],
    ["show", "README.md", "-C", f"{REPO}/blob/topic/docs/missing.md"],
    ["fetch", f"{REPO}/commit/0000000"],
    ["fetch", f"{REPO}/tree/tree-tag"],
    ["api", "/api/git/repo", "-C", f"{REPO}/pull/7/commits/abcdef0"],
    # GitHub refs are case-sensitive, whatever this filesystem is.
    ["fetch", f"{REPO}/tree/TOPIC"],
    # U+009B, a one-character CSI, and U+202E, which reverses the text after it, reach
    # the message as U+FFFD.
    ["fetch", f"{REPO}/blob/topic/docs/%E2%80%AE2J.md"],
    ["fetch", f"{REPO}/blob/topic/docs/%C2%9B2J.md"],
    # The reducer's hint for a raw U+3164 HANGUL FILLER, which most fonts draw as
    # nothing: its encoded spelling reaches the message as U+FFFD, as does U+2800, the
    # blank braille pattern, rather than reading as README.md or README .md.
    ["fetch", f"{REPO}/blob/topic/README%E3%85%A4.md"],
    ["fetch", f"{REPO}/blob/topic/README%E2%A0%80.md"],
    # A variation selector with no base to attach to is drawn as nothing, so it does
    # too; the one after an emoji above is kept.
    ["fetch", f"{REPO}/blob/topic/README%EF%B8%8F.md"],
    # The reducer's hint for a raw space other than the ASCII one: U+00A0 NO-BREAK SPACE
    # and U+200A HAIR SPACE would read as README .md or README.md, and U+2028 LINE
    # SEPARATOR would split the error line. Each reaches the message as U+FFFD.
    ["fetch", f"{REPO}/blob/topic/README%C2%A0.md"],
    ["fetch", f"{REPO}/blob/topic/README%E2%80%8A.md"],
    ["fetch", f"{REPO}/blob/topic/README%E2%80%A8.md"],
]


def test_golden_github_urls_open_through_a_local_stand_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = isolate_cli(tmp_path, monkeypatch).home
    origin = github_origin(tmp_path)
    _add_unicode_branch(origin)
    _stand_in(monkeypatch, origin)

    opened = [(args, run_metab(args)) for args in OPENED]
    refused = [(args, run_metab(args)) for args in REFUSED]
    for args, result in opened:
        assert result.exit_code == 0, (args, result.stdout, result.stderr)
    for args, result in refused:
        assert result.exit_code == 1, (args, result.stdout, result.stderr)
        assert "Error: " in result.stderr

    by_command = {" ".join(args): result for args, result in opened}
    first = opened[0][1].stdout
    # Every spelling of the repository is one source, one alias, and one store.
    for args, result in opened[:3]:
        assert result.stdout == first, args
    assert f"acquired: {CANONICAL}\n" in first
    assert f"revision: {FIRST_COMMIT}\n" in first
    slash = by_command[f"fetch {REPO}/tree/release/v1/docs"].stdout
    assert f"pin: {SECOND_COMMIT} (branch release/v1)\npath: docs\n" in slash
    anchored = by_command[f"fetch {REPO}/blob/topic/README.md?plain=1&utm_source=chat#L3-L4"]
    assert "lines: L3-L4\nplain: true\n" in anchored.stdout
    assert "utm_source" not in anchored.stdout
    assert "(branch 523f)" in by_command[f"fetch {REPO}/tree/523f/docs"].stdout
    pull = by_command[f"api /api/git/repo -C {REPO}/pull/7"]
    assert "pull_request: 7 (not opened: " in pull.stderr and FIRST_COMMIT in pull.stdout
    assert "(gh_failed); the pin is the default branch)" in pull.stderr
    # The Commits tab's routes walk the revision the address names, as the files are.
    pinned = by_command[f"api /api/git/repo -C {REPO}/tree/release/v1"]
    assert f"pin: {SECOND_COMMIT} (branch release/v1)\n" in pinned.stderr
    assert f'"revision": "{SECOND_COMMIT}"' in pinned.stdout

    head = by_command[f"fetch {REPO}/blob/HEAD/docs/guide.md"].stdout
    assert f"pin: {FIRST_COMMIT} (default branch topic)\npath: docs/guide.md\n" in head
    for raw, encoded in RAW_AND_ENCODED:
        pasted = by_command[f"fetch {raw}"]
        assert (pasted.stdout, pasted.stderr) == (
            by_command[f"fetch {encoded}"].stdout,
            by_command[f"fetch {encoded}"].stderr,
        ), raw
    snow = by_command[f"fetch {REPO}/blob/unicode/docs/雪.md#L1"].stdout
    assert "(branch unicode)\npath: docs/雪.md\nlines: L1\n" in snow
    assert (
        "path: docs/My Notes.md\n" in by_command[f"fetch {REPO}/blob/topic/docs/My Notes.md"].stdout
    )
    assert "\u009b" not in refused[-7][1].stderr and "\ufffd2J.md" in refused[-7][1].stderr
    override = by_command[f"fetch {REPO}/blob/unicode/docs/a%E2%80%AEb.md"].stdout
    assert "path: docs/a\ufffdb.md\n" in override
    assert "\ufffd2J.md is not in" in refused[-8][1].stderr
    for _args, result in refused[-6:]:
        assert "Error: README\ufffd.md is not in " in result.stderr
        assert "(path_not_found)" in result.stderr
        # One line, whatever a consumer takes for a line break, after the line that
        # says the clone was reused.
        assert len(result.error.splitlines()) == 1
        assert len(result.stderr.splitlines()) == 2

    rendered = label_home(
        "".join(_block(args, result) for args, result in [*opened, *refused]), home
    )
    assert chr(0x202E) not in rendered and chr(0x9B) not in rendered
    assert chr(0x3164) not in rendered and chr(0x2800) not in rendered
    assert not {chr(0xA0), chr(0x200A), chr(0x2028)} & set(rendered)
    heart = by_command[f"fetch {REPO}/blob/unicode/docs/{HEART}.md"].stdout
    assert f"(branch unicode)\npath: docs/{HEART}.md\n" in heart
    assert str(tmp_path) not in rendered and str(home) not in rendered
    assert "file://" not in rendered
    check_golden("cli-github-url-open.txt", rendered)


def _add_branch(origin: Path, name: str, commit: str) -> None:
    subprocess.run(
        ["git", "--git-dir", str(origin), "update-ref", f"refs/heads/{name}", commit],
        check=True,
        env=git_env(origin.parent),
    )


def test_golden_a_selection_waits_for_the_refresh_it_asked_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A URL selection the mirror lacks, reached through the one route that fetches.

    ``--api /api/source/refresh`` with a body is the request that fetches, so the
    selection waits for it as it would in a server: the answer is ``202`` with
    ``selection_state`` ``pending`` while the default branch is served, and the status
    after the refresh is ``found`` with the selection served and its address, or
    ``not_found``, or ``fetch_failed`` when the fetch could not run.
    """

    sandbox = isolate_cli(tmp_path, monkeypatch)
    home = sandbox.home
    origin = github_origin(tmp_path)
    _stand_in(monkeypatch, origin)
    assert run_metab(["fetch", REPO]).exit_code == 0
    _add_branch(origin, "later", SECOND_COMMIT)
    body = tmp_path / "refresh.json"
    body.write_text("{}\n", encoding="utf-8")

    def refresh(url: str) -> tuple[list[str], Invocation]:
        # Each fetch has its own time, so the transcript shows which one set last_fetch_at.
        sandbox.clock.advance(10)
        return ["api", "/api/source/refresh", "-C", url, "--data", body.name], run_metab(
            ["api", "/api/source/refresh", "-C", url, "--data", str(body)]
        )

    found = refresh(f"{REPO}/blob/later/docs/v1.md?plain=1#L1-L2")
    missing = refresh(f"{REPO}/tree/never/docs")
    origin.rename(tmp_path / "origin-away.git")
    failed = refresh(f"{REPO}/tree/gone/docs")

    assert found[1].exit_code == 0, found[1].stderr
    assert '"selection_state": "pending"' in found[1].stdout
    assert '"selection_state": "found"' in found[1].stdout
    assert f'"pin": "{SECOND_COMMIT}"' in found[1].stdout
    wire = GitPath.from_display("docs/v1.md").to_wire()
    assert f'"selection_href": "/view/{wire}?plain=1#L1-L2"' in found[1].stdout
    assert missing[1].exit_code == 0 and '"selection_state": "not_found"' in missing[1].stdout
    assert failed[1].exit_code == 1 and '"selection_state": "fetch_failed"' in failed[1].stdout

    # The status says where the mirror is kept, and names the home nowhere else. A
    # GitHub mirror's store key is derived from its canonical address, so it is the
    # same on every machine and stays literal.
    rendered = label_home(
        "".join(_block(args, result) for args, result in (found, missing, failed)), home
    )
    assert str(tmp_path) not in rendered and str(home) not in rendered
    check_golden("cli-github-url-waits.txt", rendered)


def test_golden_a_link_opens_in_the_mirror_that_serves_its_repository(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``POST /api/source/link``: a link into the served repository, opened where it is.

    The macOS app starts one server per repository, on the repository itself, and sends
    each link into it to this route (``arch-macos-app.md``, GitHub Links). The server is
    the repository's, started on its bare URL, so every answer below is what a window of
    the repository's mirror does with the link: a pull request or a commit is a page of
    its own and switches nothing; a branch, a folder, a file, and the repository itself
    serve the revision the link names, at its address. ``"fetch": false`` leaves out the
    refresh every link starts, so the answers here are the mirror's as it is, except the
    one that waits for that refresh: ``later``, pushed after the clone, is pending while
    the refresh runs and is served when it is asked for again. A link into another
    repository, and text that is no link, are refused.
    """

    sandbox = isolate_cli(tmp_path, monkeypatch)
    home = sandbox.home
    origin = github_origin(tmp_path)
    _stand_in(monkeypatch, origin)
    assert run_metab(["fetch", REPO]).exit_code == 0
    _add_branch(origin, "later", SECOND_COMMIT)

    def ask(name: str, body: dict[str, Any]) -> tuple[list[str], Invocation]:
        data = tmp_path / f"{name}.json"
        data.write_text(json.dumps(body) + "\n", encoding="utf-8")
        sandbox.clock.advance(10)
        return ["api", "/api/source/link", "-C", REPO, "--data", data.name], run_metab(
            ["api", "/api/source/link", "-C", REPO, "--data", str(data)]
        )

    asked = [
        ask("link-pull", {"link": f"{REPO}/pull/7", "fetch": False}),
        ask("link-pull-files", {"link": f"{REPO}/pull/7/files", "fetch": False}),
        ask("link-commit", {"link": f"{REPO}/commit/523F476", "fetch": False}),
        ask("link-tree", {"link": f"{REPO}/tree/release/v1/docs", "fetch": False}),
        ask("link-blob", {"link": f"{REPO}/blob/topic/README.md#L3-L4", "fetch": False}),
        ask("link-repository", {"link": REPO, "fetch": False}),
        ask("link-missing", {"link": f"{REPO}/tree/never/docs", "fetch": False}),
        ask("link-later", {"link": f"{REPO}/tree/later/docs"}),
        ask("link-later-again", {"link": f"{REPO}/tree/later/docs", "fetch": False}),
        ask("link-elsewhere", {"link": "https://github.com/octo/other/pull/1", "fetch": False}),
        ask("link-not-a-link", {"link": "docs/v1.md", "fetch": False}),
    ]
    origin.rename(tmp_path / "origin-away.git")
    asked.extend(
        [
            ask("link-offline", {"link": f"{REPO}/tree/offline/docs"}),
            ask("link-offline-again", {"link": f"{REPO}/tree/offline/docs", "fetch": False}),
        ]
    )
    by_name = {args[-1]: result for args, result in asked}
    answers = {
        name: json.loads(result.stdout[result.stdout.index("{") :])
        for name, result in by_name.items()
    }

    def wire(path: str) -> str:
        return GitPath.from_display(path).to_wire()

    pull = answers["link-pull.json"]
    assert (pull["href"], pull["kind"], pull["changed"]) == ("/pull/7", "pull-request", False)
    assert pull["refresh"] is None and pull["status"]["pin"] == FIRST_COMMIT
    assert answers["link-pull-files.json"]["href"] == "/pull/7/files"
    commit = answers["link-commit.json"]
    assert (commit["href"], commit["changed"]) == (f"/commit/{FIRST_COMMIT}", False)
    tree = answers["link-tree.json"]
    assert (tree["href"], tree["changed"]) == (f"/view/{wire('docs')}/", True)
    assert tree["status"]["pin"] == SECOND_COMMIT and tree["status"]["ref_name"] == "release/v1"
    blob = answers["link-blob.json"]
    assert blob["href"] == f"/view/{wire('README.md')}#L3-L4" and blob["changed"] is False
    assert answers["link-repository.json"]["href"] == "/view/"
    assert answers["link-missing.json"]["code"] == "ref_not_found"
    assert by_name["link-missing.json"].exit_code == 1
    later = answers["link-later.json"]
    assert (later["code"], later["refresh"]) == ("selection_pending", "started")
    again = answers["link-later-again.json"]
    assert again["href"] == f"/view/{wire('docs')}/" and again["status"]["ref_name"] == "later"
    assert answers["link-elsewhere.json"]["code"] == "other_repository"
    assert answers["link-not-a-link.json"]["code"] == "invalid_link"
    offline = answers["link-offline.json"]
    assert (offline["code"], offline["refresh"]) == ("selection_pending", "started")
    offline_again = answers["link-offline-again.json"]
    assert by_name["link-offline-again.json"].exit_code == 1
    assert (offline_again["href"], offline_again["code"], offline_again["outcome"]) == (
        None,
        "selection_fetch_failed",
        "origin_unavailable",
    )

    rendered = label_home("".join(_block(args, result) for args, result in asked), home)
    assert str(tmp_path) not in rendered and str(home) not in rendered
    check_golden("cli-api-source-link.txt", rendered)


def test_source_link_issues_and_pulls_preserve_non_default_pin_and_fetch_json_anchor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Repository-wide /issues and /pulls links preserve the served pin, and anchored issue
    URLs emit clean banner formatting and comment_anchor in ``metab fetch --json``."""
    from metabrowser.cache.resolve import ResolvedSelection
    from metabrowser.cache.urls import RepositorySelection
    from metabrowser.cli.selection import selection_banner

    isolate_cli(tmp_path, monkeypatch)
    origin = github_origin(tmp_path)
    _stand_in(monkeypatch, origin)
    assert run_metab(["fetch", REPO]).exit_code == 0

    # Verify fetch --json carries comment_anchor on anchored issue URLs.
    fetched = run_metab(["fetch", f"{REPO}/issues/42#issuecomment-99", "--json"])
    assert fetched.exit_code == 0, fetched.stderr
    fetch_payload = json.loads(fetched.stdout)
    assert fetch_payload["selection"]["issue"] == 42
    assert fetch_payload["selection"]["comment_anchor"] == "issuecomment-99"

    # Verify selection_banner avoids double-hash formatting for anchored issues.
    banner = selection_banner(
        RepositorySelection(kind="issue", issue=42, comment_anchor="issuecomment-99"),
        ResolvedSelection(
            via="default", name="topic", ref="refs/heads/topic", commit=FIRST_COMMIT, path=()
        ),
    )
    assert banner == ["Selection: issue #42 (#issuecomment-99)"]

    # Serve non-default branch release/v1 and verify /issues and /pulls preserve the pin.
    for suffix, expected_href in (("/issues", "/issues"), ("/pulls", "/pulls")):
        data = tmp_path / f"link-{suffix.strip('/')}.json"
        data.write_text(
            json.dumps({"link": f"{REPO}{suffix}", "fetch": False}) + "\n", encoding="utf-8"
        )
        res = run_metab(
            ["api", "/api/source/link", "-C", f"{REPO}/tree/release/v1", "--data", str(data)]
        )
        assert res.exit_code == 0, res.stderr
        body = json.loads(res.stdout[res.stdout.index("{") :])
        assert body["href"] == expected_href
        assert body["changed"] is False
        assert body["status"]["pin"] == SECOND_COMMIT
        assert body["status"]["ref_name"] == "release/v1"


# What Git 2.50.1 printed with LC_ALL=C when an origin did not show a repository;
# ``tests/test_cache_origin.py`` holds the captured set. With a credential that the
# origin refuses, and for a repository that does not exist, GitHub answers "not found";
# with no credential to offer, Git stops at the challenge. Another host's 404 is Git's
# own message with no ``remote:`` line.
_NOT_FOUND = (
    "remote: Repository not found.\nfatal: repository 'https://github.com/octo/absent/' not found"
)
_NO_CREDENTIAL = (
    "fatal: could not read Username for 'https://github.com': terminal prompts disabled"
)
_NOT_FOUND_ELSEWHERE = "fatal: repository 'https://example.com/owner/absent.git/' not found"
ABSENT = "https://github.com/octo/absent"
ELSEWHERE = "https://example.com/owner/absent.git"


def test_golden_a_repository_the_origin_does_not_show(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What ``metab`` says when an https origin answers that a repository is not there.

    An origin answers alike for a repository that does not exist, one read with no
    credentials, and one the account a credential helper answered with cannot see, so
    the message claims nothing about credentials; the provider's hint says what to do.

    No request leaves the machine, and one thing is substituted: ``ls-remote``, the
    first command that would reach the origin, raises with the text Git printed in that
    situation. So Git, ``gh``, and the origin are not exercised here, and the
    transcript's first line says so. Classifying the text, the message, the hint, and
    the exit status are production code. The ``gh`` on ``PATH`` in the first two
    commands fails every command, so the size check steps aside.
    """

    home = isolate_cli(tmp_path, monkeypatch).home
    real_run = acquire._run  # pyright: ignore[reportPrivateUsage]
    printed = {"stderr": _NOT_FOUND}

    async def not_shown(args: list[str], **kwargs: Any) -> bytes:
        if "ls-remote" in args:
            raise GitCommandError(args, 128, printed["stderr"])
        return await real_run(args, **kwargs)

    monkeypatch.setattr(acquire, "_run", not_shown)
    failing = tmp_path / "failing-gh"
    failing.mkdir()
    gh = failing / "gh"
    gh.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    gh.chmod(0o755)
    monkeypatch.setenv("PATH", f"{failing}{os.pathsep}{os.environ.get('PATH', '')}")

    with_gh = [
        (["fetch", ABSENT], run_metab(["fetch", ABSENT])),
        (["show", "README.md", "-C", ABSENT], run_metab(["show", "README.md", "-C", ABSENT])),
    ]
    monkeypatch.setattr("metabrowser.builtin_plugins.github.provider.gh_executable", lambda: None)
    printed["stderr"] = _NO_CREDENTIAL
    without_gh = (["fetch", ABSENT], run_metab(["fetch", ABSENT]))
    printed["stderr"] = _NOT_FOUND_ELSEWHERE
    elsewhere = (["fetch", ELSEWHERE], run_metab(["fetch", ELSEWHERE]))

    for _args, result in (*with_gh, without_gh, elsewhere):
        assert result.exit_code == 1 and result.stdout == ""
    sources = home / "sources"
    assert not sources.is_dir() or list(sources.iterdir()) == []

    rendered = (
        "## Git's ls-remote is answered here with text Git printed when an origin did not "
        "show a repository; Git, gh, and the origin are not run.\n"
        "## gh is installed, so Git would ask it for credentials; the origin answers "
        '"Repository not found" for a refused credential and for no repository alike.\n'
        + "".join(_block(args, result) for args, result in with_gh)
        + "## Without gh Git has no credential to offer and stops at the challenge "
        '("could not read Username"); the hint is to install gh.\n'
        + _block(*without_gh)
        + "## Another host answers 404, and there is no hint.\n"
        + _block(*elsewhere)
    )
    rendered = label_home(rendered, home)
    assert str(tmp_path) not in rendered and str(home) not in rendered
    check_golden("cli-github-not-found.txt", rendered)
