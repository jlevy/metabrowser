"""The changed-files tree session runs production browser code on what a server answers.

``tests/dom/github-pull-files-tree-session.js`` drives ``builtin_plugins/github/pull-files-tree.js``
-- a tree from a list, folder chains drawn as one row, expansion, renames, a deleted file, a
name the display rule changes, the current file, a cut list, each ``gh`` state, and a list
that fills page by page -- and ``tests/golden/cli-ui-github-pull-files-tree.tryscript.md``
pins its transcript. Its input is ``tests/fixtures/github-pull-files-responses.json``: what
the production CLI and route answered while a fake ``gh`` replayed full-size pages of changed
files, with the clock fixed, each row as one line of JSON. A list filling is caught between its pages: the job runs here
with a network slot that, each time it is taken, reads the route's envelope from the rows
held on, as a tree polling while it fills would. The first test replays that story and fails
when the recording no longer matches; ``make golden-update`` rewrites it.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
from collections.abc import AsyncGenerator, Callable
from pathlib import Path
from typing import Any

import pytest

from metabrowser.builtin_plugins.github import gh_budget
from metabrowser.builtin_plugins.github.pull_files_refresh import refresh_pull_files
from metabrowser.builtin_plugins.github.pull_files_route import (
    FilesView,
    FilesWindow,
    pull_files_envelope,
)
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.cache.paths import source_pulls_directory
from tests.github_pull_fixture import (
    ANOTHER_READER,
    CANONICAL,
    CAPPED_PULL,
    TREE_PULL,
    Origin,
    account,
    file_item,
    file_pages,
    files_page,
    files_scenario,
    tree_files,
)
from tests.golden_harness import check_recording, origin_identity, read_recording, run_session
from tests.mode_denials import require_mode_denials
from tests.required_tools import needs_git
from tests.test_cli_github_pull_files_golden import _after, _api, _first, _Session, _with

RECORDING = "github-pull-files-responses.json"
TRANSCRIPT = "cli-ui-github-pull-files-tree.tryscript.md"
pytestmark = [
    needs_git,
    pytest.mark.skipif(os.name != "posix", reason="the fake gh is a POSIX script"),
]

_FAILURES = (
    "not_logged_in",
    "gh_too_old",
    "not_found_or_private",
    "network_error",
    "gh_failed",
    "account_changed",
    "gh_missing",
    "rate_limited",
    "cache_unwritable",
)


def _filling(
    repository: ListedRepository, number: int, captured: list[dict[str, Any]]
) -> Callable[[], contextlib.AbstractAsyncContextManager[object]]:
    """A network slot that reads the route each time it is taken, from the rows held on."""

    @contextlib.asynccontextmanager
    async def slot() -> AsyncGenerator[object]:
        held = sum(len(envelope["rows"]) for envelope in captured)
        view = FilesView(number, repository, None, True, None)
        envelope = pull_files_envelope(view, FilesWindow(number, offset=held))
        if envelope["fetched"] > held or not captured:
            captured.append(dict(envelope))
        yield None

    return slot


def _record(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, origin: Origin) -> dict[str, Any]:
    session = _Session(tmp_path, monkeypatch, origin)
    online = files_scenario(origin)
    recorded: dict[str, Any] = {}
    recorded["absent"] = session.get(f"?number={TREE_PULL}&limit=0").payload()
    repository = ListedRepository(session.home, origin_identity(CANONICAL).slug, "octo", "demo")

    # A first fill, caught between its pages, and the read after the job.
    captured: list[dict[str, Any]] = []
    asyncio.run(
        refresh_pull_files(
            repository, TREE_PULL, local=None, slot=_filling(repository, TREE_PULL, captured)
        )
    )
    for index, envelope in enumerate(captured):
        recorded[f"filling {index}"] = envelope
    held = sum(len(envelope["rows"]) for envelope in captured)
    recorded["filled"] = session.get(f"?number={TREE_PULL}&offset={held}").payload()

    started = session.post({"number": CAPPED_PULL})
    recorded["pending"] = _first(started)["files"]
    recorded["capped"] = _after(started)
    cached = session.run("api", "/api/plugin/github/pull?number=7", "-C", f"{CANONICAL}/pull/7")
    assert cached.exit_code == 0, cached.stderr
    assert session.post({"number": 7}).exit_code == 0
    recorded["comparison"] = session.get("?number=7").payload()

    # A list stopped by GitHub's limit at its third page, as the route then answers it.
    halted = CAPPED_PULL - 1
    limited = {
        "status": 403,
        "headers": {"X-Ratelimit-Remaining": "0", "X-Ratelimit-Reset": "1790181960"},
        "body": {"message": "API rate limit exceeded"},
    }
    session.answer(
        {
            **online,
            "api": {
                **online["api"],
                **file_pages(halted, tree_files()),
                files_page(halted, 3): limited,
            },
        }
    )
    session.post({"number": halted, "retry": True})
    recorded["stopped"] = session.get(f"?number={halted}").payload()
    # Clear the 6-day repository-wide rate-hold file written by `halted` so the independent
    # typed-failure recordings below can run without waiting six days.
    (session.home / source_pulls_directory(repository.slug) / gh_budget.RATE_HOLD_FILENAME).unlink(
        missing_ok=True
    )

    # Each typed failure, after the list is held.
    failing: dict[str, dict[str, Any]] = {
        "not_logged_in": _with(online, auth={"stdout": '{"hosts":{}}\n', "exit": 0}),
        "gh_too_old": _with(
            online, auth={"stderr": "unknown flag: --json\n\nUsage: gh auth status\n", "exit": 1}
        ),
        "not_found_or_private": _api(
            online, files_page(TREE_PULL, 1), {"status": 404, "body": {"message": "Not Found"}}
        ),
        "network_error": _with(
            online, api_failure={"stderr": "error connecting to api.github.com\n", "exit": 1}
        ),
        "gh_failed": _api(online, files_page(TREE_PULL, 1), {"status": 200, "raw": "not JSON"}),
        "account_changed": _with(online, auth=[account(), account(ANOTHER_READER)]),
        "rate_limited": _api(
            online,
            files_page(TREE_PULL, 1),
            {"status": 429, "headers": {"Retry-After": "120"}, "body": {"message": "slow down"}},
        ),
    }
    for state, answers in failing.items():
        session.answer(answers)
        if state == "account_changed":
            from metabrowser.builtin_plugins.github import pull_files_refresh

            real_read_page = pull_files_refresh._read_page  # pyright: ignore[reportPrivateUsage]
            with monkeypatch.context() as patched:

                async def _read_page_then_switch(
                    *args: Any,
                    _orig: Any = real_read_page,
                    _patch: pytest.MonkeyPatch = patched,
                    **kwargs: Any,
                ) -> Any:
                    result = await _orig(*args, **kwargs)
                    _patch.setenv("GH_TOKEN", "switched-token")
                    return result

                patched.setattr(pull_files_refresh, "_read_page", _read_page_then_switch)
                recorded[f"failed {state}"] = _after(
                    session.post({"number": TREE_PULL, "retry": True})
                )
        else:
            recorded[f"failed {state}"] = _after(session.post({"number": TREE_PULL, "retry": True}))
        session.advance(121)
    session.answer(online)
    with monkeypatch.context() as patched:
        from metabrowser.builtin_plugins.github import gh

        patched.setattr(gh, "gh_executable", lambda: None)
        recorded["failed gh_missing"] = _after(session.post({"number": TREE_PULL, "retry": True}))
    pulls_directory = session.home / source_pulls_directory(repository.slug)
    pulls_directory.chmod(0o500)
    try:
        refused = session.post({"number": TREE_PULL, "retry": True})
    finally:
        pulls_directory.chmod(0o700)
    recorded["failed cache_unwritable"] = _after(refused)
    recorded["stale"] = session.get(f"?number={TREE_PULL}&limit=0").payload()
    # Two successful, equally sized refreshes in one clock second must be distinct.
    # Polling at the old end first sees no rows; its identity must force a read from zero.
    for name in ("before", "after"):
        session.answer(
            {
                **online,
                "api": {**online["api"], **file_pages(TREE_PULL, [file_item(f"{name}.js")])},
            }
        )
        assert session.post({"number": TREE_PULL, "retry": True}).exit_code == 0
        recorded[f"same second {name}"] = session.get(f"?number={TREE_PULL}").payload()
    recorded["same second continuation"] = session.get(f"?number={TREE_PULL}&offset=1").payload()
    root = tmp_path / "root"
    root.mkdir(exist_ok=True)
    recorded["not_github"] = session.run(
        "api", f"/api/plugin/github/pull-files?number={TREE_PULL}&limit=0", "-C", str(root)
    ).payload()
    return recorded


def test_recording_is_what_the_routes_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    require_mode_denials()
    recorded = _record(tmp_path, monkeypatch, pull_origin)
    assert (recorded["absent"]["state"], recorded["absent"]["reason"]) == ("absent", "not_cached")
    # Full-size pages: each published as it arrived, the count honest at each.
    fills = [recorded[name] for name in sorted(recorded) if name.startswith("filling ")]
    assert [(f["fetched"], f["pages"], f["last_page"], f["complete"]) for f in fills[1:]] == [
        (100, 1, 3, False),
        (200, 2, 3, False),
    ]
    assert [len(f["rows"]) for f in fills[1:]] == [100, 100]
    assert {f["generation"] for f in fills[1:]} == {recorded["filled"]["generation"]}
    filled = recorded["filled"]
    assert (filled["fetched"], filled["complete"], len(filled["rows"])) == (249, True, 49)
    assert recorded["pending"]["state"] == "pending"
    capped = recorded["capped"]
    assert (capped["fetched"], capped["capped"], capped["complete"]) == (3000, True, True)
    assert recorded["comparison"]["listed_from"] == "comparison"
    stopped = recorded["stopped"]
    assert (stopped["fetched"], stopped["complete"], stopped["refreshing"]) == (200, False, False)
    for name in _FAILURES:
        envelope = recorded[f"failed {name}"]
        assert envelope["last_refresh"]["outcome"] == name, name
        assert envelope["fetched"] == 249, name
    assert recorded["stale"]["state"] == "stale"
    assert recorded["not_github"]["reason"] == "not_github"
    before, after = recorded["same second before"], recorded["same second after"]
    assert before["generation"] != after["generation"]
    assert after["generation"] == recorded["same second continuation"]["generation"]
    assert before["fetched_at"] == after["fetched_at"]
    assert before["fetched"] == after["fetched"] == 1
    assert before["rows"][0]["path"] == "before.js"
    assert after["rows"][0]["path"] == "after.js"
    assert recorded["same second continuation"]["rows"] == []
    check_recording(RECORDING, _rows_as_lines(recorded), transcript=TRANSCRIPT, indent=1)


def _rows_as_lines(recorded: dict[str, Any]) -> dict[str, Any]:
    """Each row as one line of JSON, so a page of rows is a hundred lines to review."""

    return {
        name: {**envelope, "rows": [json.dumps(row) for row in envelope["rows"]]}
        for name, envelope in recorded.items()
    }


def test_operational_waits_release_their_owners() -> None:
    """Production controllers assert timeout, cancellation, retained rows, and Retry invariants."""
    run_session("github-operational-requests-session.js")


def test_the_tree_holds_its_invariants() -> None:
    """What the golden shows, held as relations a reviewer can break the model against.

    Each is independent of the transcript's wording: the rows a list fills to are its rows,
    in one order; no folder whose only child is a folder is a row of its own; a file is
    counted once in each folder above it; and a name is only ever the server's display.
    """

    out = run_session("github-pull-files-tree-session.js")
    checks = out["invariants"]
    assert checks["filled rows are the list's rows"] is True
    assert checks["no single-child folder is its own row"] is True
    assert checks["each folder counts the files under it"] is True
    assert checks["every name is the server's display"] is True
    assert checks["a list for another read starts again at 0"] is True


def test_a_tree_opens_once_and_updates_automatically() -> None:
    """A row's tree opens at its height and applies every arriving page or refresh automatically.

    Opening waits ``FILES_OPEN_HOLD_MS`` for the cached list it reads at once, so a list the
    cache holds goes from closed to its rows in one step. Once open, every later page,
    refreshed file list, emptied list, or unavailable state applies automatically in place
    without withholding rows behind a manual offer button.
    """

    assert run_session("github-pull-files-opening-behavior.js") == {
        "cached": ["closed", "4 rows"],
        "lateRows": ["closed", "loading line", "4 rows"],
        "slowCachedRead": ["closed", "loading line", "4 rows"],
        "afterFailedRead": ["closed", "notice: The server did not answer.", "4 rows"],
        "reopened": ["closed", "loading line", "closed", "loading line", "4 rows"],
        "shownAgain": ["closed", "loading line", "4 rows"],
        "reopenedFilled": ["closed", "loading line", "closed", "4 rows"],
        "refreshNotDue": {
            "painted": ["closed", "loading line", "4 rows"],
            "betweenReplies": {"loading": True, "line": None, "rows": 0},
            "drawnAt": 0,
        },
        "refreshNotDueFailing": {
            "readsAt": [0, 0, 60_000, 120_000, 121_000],
            "readsBy10s": 2,
            "readsByTwoWindows": 4,
            "notice": {"text": "The server did not answer.", "action": "retry"},
            "painted": [
                "closed",
                "loading line",
                "notice: The server did not answer.",
                "4 rows",
            ],
            "drawnAt": 121_000,
        },
        "fill": {
            "painted": [
                "closed",
                "loading line",
                "103 rows",
                "203 rows",
                "256 rows",
            ],
            "drawnFirst": 103,
            "drawnAfterFill": 256,
        },
        "refreshed": ["closed", "4 rows", "5 rows"],
        "refreshListsNone": {
            "painted": ["closed", "4 rows", "empty"],
            "shown": {"rows": 0, "line": "No changed files."},
            "reads": [
                "/api/plugin/github/pull-files?number=7&offset=0",
                "/api/plugin/github/pull-files?number=7&offset=2",
            ],
        },
        "refreshNotDueListsNone": {
            "painted": ["closed", "4 rows", "empty"],
            "shown": {"rows": 0, "line": "No changed files."},
        },
        "listGone": ["closed", "4 rows", "loading line", "4 rows"],
        "listGoneUnavailable": [
            "closed",
            "4 rows",
            "notice: The list of changed files is unavailable.",
        ],
        "unchangedRefresh": {"painted": ["closed", "4 rows"], "reads": 3},
        "slowRead": ["closed", "loading line"],
        "spans": {
            "cached": ["opening met 0 ms"],
            "lateRows": ["opening met 0 ms"],
            "slowCachedRead": ["opening bound 150 ms"],
            "reopened": ["opening met 0 ms", "opening met 0 ms"],
            "fill": ["opening met 0 ms"],
            "failedRead": ["opening failed 0 ms"],
            "slowRead": ["opening bound 150 ms"],
        },
        "invariants": {
            "no model ever carries a manual offer": True,
            "an open tree with no rows drawn shows progress, a notice, or its line": True,
            "rows drawn never stand under the line of a list with no files": True,
            "rows drawn never sit under progress": True,
        },
    }


def test_the_recording_holds_every_failure_the_plan_names() -> None:
    """Each typed state of the plan's table has a recorded answer the session plays."""

    recording = read_recording(RECORDING)
    for name in _FAILURES:
        assert recording[f"failed {name}"]["last_refresh"]["outcome"] == name
    assert json.dumps(recording).count('"capped": true') >= 1


def test_removed_focused_file_transfers_focus_after_replacement_paint() -> None:
    """A refreshed list retains keyboard ownership and never steals unrelated focus."""

    assert run_session("github-pull-files-focus-behavior.js") == [
        {"scenario": "survivor", "focus": "a.py"},
        {"scenario": "empty", "focus": "owner"},
        {"scenario": "other focus", "focus": "elsewhere"},
        {"scenario": "windowed survivor", "focus": "a000.py"},
        {"scenario": "windowed other focus", "focus": "elsewhere"},
        # A stale list's rows are never covered by progress: while its refresh is asked for
        # and runs, the names breathe in one group, nothing spins, and no line says the list
        # is stale ("Refreshing Content" in docs/design-system.md). The rows stay usable, so
        # the group is never marked busy.
        {
            "scenario": "refreshing",
            "paints": {
                phase: {
                    "breathing": phase != "settled",
                    "busy": None,
                    "spinner": False,
                    "line": None,
                    "names": ["src", "a.py", "b.py"],
                    "namesBreathe": True,
                }
                for phase in ("asked", "running", "settled")
            },
        },
        # A late second page draws automatically in place without an offer button, keeping
        # focus on the reader's row, calling preserveScrollAnchor, and flashing new rows.
        {
            "scenario": "late page auto-updates",
            "first": ["a.py", "b.py"],
            "drawn": ["a.py", "b.py", "c.py"],
            "focus": "a.py",
            "highlighted": ["c.py"],
            "scrollAnchored": True,
        },
    ]


def test_closed_file_tree_replies_cannot_own_a_reopened_visit() -> None:
    assert run_session("github-pull-files-lifecycle-behavior.js") == {
        "ownedReads": 9,
        "ownedRefreshReplies": 6,
    }
