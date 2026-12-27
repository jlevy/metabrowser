"""Golden CLI transcript: a repository's lists of pull requests fetched, extended, and refused.

Each command runs the production CLI in-process, as ``tests/test_cli_github_pull_golden.py``
does, with these substitutions and nothing else:

- ``metabrowser.cache.acquire.remote_url_for`` clones ``https://github.com/octo/demo`` from
  the local origin in ``tests/github_pull_fixture.py``;
- a fake ``gh`` first on ``PATH`` replays list pages built on a scrubbed real item, and logs
  every call, which the transcript lists after each command;
- the clock is fixed, and a block says where it moves, so ``fetched_at``, the window, and a
  list's state are the same every run.

Reading a list from a prebuilt home, with no ``gh`` at all, runs as a subprocess in
``tests/golden/cli-github-pulls.tryscript.md``. This transcript is what that one cannot
show: a refresh that completes, the requests it made, and a list that is ``current``.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import os
import sqlite3
import stat
import sys
import threading
from collections.abc import Callable, Generator
from dataclasses import replace
from datetime import timedelta
from itertools import count
from pathlib import Path
from typing import Any

import pytest

from metabrowser import storage_lease
from metabrowser.builtin_plugins.github import (
    catalog_wait,
    gh,
    gh_budget,
    pull_catalog,
    pull_list,
    pull_list_route,
    pulls,
    sidekick,
)
from metabrowser.builtin_plugins.github.pull_catalog import CATALOG_PROJECTION, read_catalog
from metabrowser.builtin_plugins.github.pull_record import (
    MAX_REFRESH_MESSAGE_CHARS,
    PullRefreshStamp,
)
from metabrowser.cache import local_sqlite
from metabrowser.cache.local_sqlite import MAINTENANCE_LOCK_NAME
from metabrowser.cache.paths import (
    legacy_pulls_directory,
    source_directory,
    source_pulls_birth,
    source_pulls_catalog,
    source_pulls_directory,
)
from metabrowser.cache.urls import GitSource
from tests.github_pull_fixture import (
    ANOTHER_READER,
    CANONICAL,
    FETCHED_AT,
    LIST_PROBE_PATH,
    Origin,
    account,
    catalog_entries,
    generated_item,
    graph_core_data,
    install_fake_gh,
    list_item,
    logged_gh_calls,
    make_projection_2_catalog,
    ok,
    pull_bodies,
    scenario,
)
from tests.golden_harness import (
    Invocation,
    Labels,
    check_golden,
    isolate_cli,
    label_home,
    origin_identity,
    quoted,
    run_metab,
)
from tests.mode_denials import require_mode_denials
from tests.provider_store_support import (
    ANOTHER_FORMAT,
    Snapshot,
    hand_store_to,
    snapshot,
    store_of_format,
)
from tests.required_tools import needs_git

pytestmark = [
    needs_git,
    pytest.mark.skipif(os.name != "posix", reason="owner-only cache is POSIX-only"),
]

PULLS = "/api/plugin/github/pulls"
REFRESH = "/api/plugin/github/pulls-refresh"
PREPARE = "/api/plugin/github/pull-cores-prepare"
CLEAR = "/api/plugin/github/cache-clear"
ISSUES = "/api/plugin/github/issues"
ISSUES_REFRESH = "/api/plugin/github/issues-refresh"
PROBE = LIST_PROBE_PATH


class _Session:
    """The stand-in origin, the fake gh, the clock, and a transcript of each command."""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, origin: Origin) -> None:
        self.tmp_path = tmp_path
        self.monkeypatch = monkeypatch
        self.home = isolate_cli(tmp_path, monkeypatch).home
        self.origin = origin
        self.now = FETCHED_AT
        local = origin.url

        def remote_url_for(source: GitSource) -> str:
            return local if source.normalized == CANONICAL else source.normalized

        monkeypatch.setattr("metabrowser.cache.acquire.remote_url_for", remote_url_for)
        monkeypatch.setattr(pull_list, "utc_now", lambda: self.now)
        elapsed = count(step=300_000_000)
        monkeypatch.setattr(
            "metabrowser.builtin_plugins.github.pull_list_refresh.monotonic_ns", elapsed.__next__
        )
        self.blocks: list[str] = []
        self.labels = Labels()
        self.epochs: set[str] = set()
        self.answer(scenario(origin))

    def answer(self, answers: dict[str, Any]) -> None:
        for name, value in install_fake_gh(self.tmp_path, answers).items():
            self.monkeypatch.setenv(name, value)

    def say(self, text: str) -> None:
        self.blocks.append(f"## {text}\n")

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)
        self.say(f"The clock moves on {seconds:g} s, to {self.now:%Y-%m-%dT%H:%M:%SZ}.")

    def _run(
        self, *args: str, project: Callable[[Invocation], str] | None = None, **sections: list[str]
    ) -> Invocation:
        result = run_metab(args)
        catalog = read_catalog(self.home, origin_identity(CANONICAL).slug)
        if catalog is not None and catalog.epoch not in self.epochs:
            self.epochs.add(catalog.epoch)
            self.labels.add(catalog.epoch, f"<CATALOG_EPOCH_{len(self.epochs)}>")
        shown = [arg.removeprefix(f"{self.tmp_path}/") for arg in args]
        shown_result = replace(result, stdout=project(result)) if project is not None else result
        self.blocks.append(
            shown_result.block(
                " ".join(quoted(arg) for arg in shown),
                **sections,
                gh=logged_gh_calls(self.tmp_path),
            )
        )
        return result

    def get(
        self, query: str = "", *, project: Callable[[Invocation], str] | None = None
    ) -> Invocation:
        return self._run("api", f"{PULLS}{query}", "-C", CANONICAL, project=project)

    def post(
        self, body: dict[str, Any], *, route: str = REFRESH, summarize: bool = False
    ) -> Invocation:
        path = self.tmp_path / "request.json"
        text = json.dumps(body)
        path.write_text(text + "\n", encoding="utf-8")
        return self._run(
            "api",
            route,
            "-C",
            CANONICAL,
            "--data",
            str(path),
            project=_watch_summary if summarize else None,
            body=[text],
        )

    def clear(self) -> Invocation:
        """The command a cache failure names, its ``{}`` on standard input as pasted."""

        with self.monkeypatch.context() as patched:
            patched.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"{}\n")))
            return self._run("api", CLEAR, "-C", CANONICAL, "--data", "-", body=["{}"])

    def local(self, route: str) -> Invocation:
        """A route read from a local root, which opens no source and asks gh nothing."""

        root = self.tmp_path / "root"
        root.mkdir(exist_ok=True)
        return self._run("api", route, "-C", str(root))


def _after(result: Invocation) -> dict[str, Any]:
    """The envelope a one-shot refresh printed after the job ended."""

    return json.loads(
        result.stdout[result.stdout.rindex("status: 200\n{") + len("status: 200\n") :]
    )


def _watch_summary(result: Invocation) -> str:
    """Project a watch transition without repeating the catalog envelope."""
    _, status, rest = result.stdout.partition("status: 202\n")
    assert status
    ack, _ = json.JSONDecoder().raw_decode(rest)
    envelope = _after(result)
    return (
        f"status: 202 {ack['refresh']}\n"
        f"status: 200 {envelope['last_refresh']['outcome']}, "
        f"{envelope['fetched']} cached PRs\n"
    )


def _request(tmp_path: Path, body: dict[str, Any]) -> str:
    path = tmp_path / "request.json"
    path.write_text(json.dumps(body) + "\n", encoding="utf-8")
    return str(path)


def _acknowledged(result: Invocation) -> str:
    """A preparation's acknowledgement, without the envelope it ends with."""

    _, status, rest = result.stdout.partition("status: 202\n")
    assert status, result.stdout
    ack, _ = json.JSONDecoder().raw_decode(rest)
    return f"status: 202\n{json.dumps(ack)}\n"


def _without_assets(result: Invocation) -> str:
    """A Markdown answer without KPress's stylesheet manifest, which is KPress's to pin."""
    envelope = result.payload()
    envelope.pop("assets", None)
    header = result.stdout[: result.stdout.index("{")]
    return header + json.dumps(envelope, indent=2) + "\n"


def _search_summary(result: Invocation) -> str:
    """Keep the ordered result numbers, states, and catalog flags in the transcript."""
    envelope = result.payload()
    envelope["rows"] = [[row["number"], row["state"]] for row in envelope["rows"]]
    header = result.stdout[: result.stdout.index("{")]
    assert header.endswith("status: 200\n")
    return header + json.dumps(envelope) + "\n"


def _with(answers: dict[str, Any], **changes: Any) -> dict[str, Any]:
    return {**answers, **changes}


def _api(answers: dict[str, Any], path: str, entry: Any) -> dict[str, Any]:
    return {**answers, "api": {**answers["api"], path: entry}}


def _numbers(result: Invocation) -> list[int]:
    return [row["number"] for row in result.payload()["rows"]]


def test_golden_pull_lists_fetch_extend_refresh_and_refuse(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    session = _Session(tmp_path, monkeypatch, pull_origin)
    online = scenario(session.origin)
    known = {
        number: list_item(parts["pull"]) for number, parts in pull_bodies(session.origin).items()
    }
    items = []
    for number in range(606, 10, -1):
        stamp = (FETCHED_AT - timedelta(days=1) + timedelta(seconds=number)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        items.append(dict(generated_item(number), created_at=stamp, updated_at=stamp))
    items.extend(known[number] for number in (10, 9, 8, 7))
    online = {**online, "api": {**online["api"], **catalog_entries(items)}}
    session.answer(online)

    # Cache-only reads neither create a catalog nor ask GitHub for one.
    empty = session.get()
    assert empty.exit_code == 0, empty.stderr
    assert (empty.payload()["list"], empty.payload()["reason"]) == ("open", "not_cached")
    assert not read_catalog(session.home, origin_identity(CANONICAL).slug)

    # The requested prefix goes first, then all metadata is backfilled in the same job.
    # No per-PR detail, Git comparison or patch request appears in its gh call log.
    started = session.post({"target": 500})
    assert started.exit_code == 0, started.stderr
    filled = _after(started)
    assert (filled["list"], filled["fetched"], filled["total"]) == ("open", 598, 598)
    assert (filled["repository_total"], filled["catalog_fetched"], filled["complete"]) == (
        600,
        600,
        True,
    )
    assert "repos/octo/demo/pulls/" not in session.blocks[-1]

    # Windows stay small even though the catalog has more than the first displayed 500.
    newest = session.get("?limit=2")
    assert _numbers(newest) == [10, 7]
    assert newest.payload()["next_after"] == 7
    assert _numbers(session.get("?limit=2&after=605", project=_window_summary)) == [604, 603]
    assert _numbers(session.get("?limit=2&after=10", project=_window_summary)) == [7, 606]
    generation = newest.payload()["generation"]
    no_network = session.post({"target": 1000})
    assert no_network.exit_code == 0
    assert json.loads(no_network.stdout.split("status: 200\n")[1])["refresh"] == "not_due"
    assert session.get("?limit=0").payload()["generation"] == generation

    # Filters project one shared catalog, including merged PRs in Closed.
    assert [
        (row["number"], row["state"]) for row in session.get("?state=closed").payload()["rows"]
    ] == [(9, "closed"), (8, "merged")]
    assert session.get("?state=all&limit=0").payload()["total"] == 600

    # Search reaches the cached PRs beyond the first list window, without calling gh.
    for query, row in (
        ("9", {"number": 9, "title": "spam", "state": "closed"}),
        ("%23++GUIDE+say", {"number": 8, "title": "Say more in the guide", "state": "merged"}),
    ):
        assert session.get(f"?q={query}").payload() == {
            "rows": [row],
            "complete": True,
            "limited": False,
            "truncated": False,
            "refreshing": False,
        }
        assert not session.blocks[-1].rsplit("--- gh ---\n", 1)[1].strip()

    recent = session.get("?q=%23", project=_search_summary)
    assert _numbers(recent) == list(range(606, 594, -1))
    assert recent.payload()["truncated"] and not recent.payload()["limited"]
    assert not session.blocks[-1].rsplit("--- gh ---\n", 1)[1].strip()

    prefix = session.get("?state=open&q=%239", project=_search_summary)
    assert _numbers(prefix) == [9, *range(99, 89, -1)]
    assert prefix.payload()["rows"][0]["state"] == "closed"
    assert prefix.payload()["complete"] and not prefix.payload()["truncated"]
    assert not session.blocks[-1].rsplit("--- gh ---\n", 1)[1].strip()

    broad = session.get("?q=work+item+5", project=_search_summary).payload()
    assert len(broad["rows"]) == 12 and broad["truncated"] and not broad["limited"]
    assert broad["complete"] and not session.blocks[-1].rsplit("--- gh ---\n", 1)[1].strip()

    # A changed PR is merged through UPDATED_AT without rescanning the old creation pages.
    session.advance(61)
    changed = dict(
        known[10],
        title="Retitled after catalog backfill",
        updated_at=f"{session.now:%Y-%m-%dT%H:%M:%SZ}",
    )
    added = dict(
        generated_item(607), updated_at=changed["updated_at"], created_at=changed["updated_at"]
    )
    moved_items = [added, *(changed if item["number"] == 10 else item for item in items)]
    moved = {**online, "api": {**online["api"], **catalog_entries(moved_items)}}
    session.answer(moved)
    refreshed = session.post({})
    assert refreshed.exit_code == 0, refreshed.stdout
    after = _after(refreshed)
    assert (after["total"], after["repository_total"], after["catalog_fetched"]) == (599, 601, 601)
    assert "catalog state=updated" in session.blocks[-1]
    assert "catalog state=all" not in session.blocks[-1]
    assert _numbers(session.get("?limit=2", project=_window_summary)) == [607, 10]
    assert _numbers(session.get("?after=10&limit=2", project=_window_summary)) == [7, 606]
    sought = session.get("?state=all&at=10&limit=2").payload()
    assert sought["position"] == 1
    assert sought["rows"][0]["title"] == changed["title"]

    # A failed account switch preserves the old catalog and its reader label.
    unavailable = {"status": 503, "body": {"message": "Service Unavailable"}}
    session.answer(
        _api(
            _api(_with(moved, auth=account(ANOTHER_READER)), "graphql:open:start", unavailable),
            "graphql:statuses:start",
            unavailable,
        )
    )
    assert session.post({"retry": True}).exit_code == 1
    labelled = session.get("?limit=0").payload()
    assert (labelled["state"], labelled["reader"]) == ("stale", "gh:octo-reader")

    # A successful switch starts with that account's own catalog and cursors.
    replacement = scenario(session.origin)
    base_items = [
        *(generated_item(number) for number in range(106, 10, -1)),
        *(known[number] for number in (10, 9, 8, 7)),
    ]
    replacement = {
        **replacement,
        "auth": account(ANOTHER_READER),
        "api": {**replacement["api"], **catalog_entries(base_items, reader=ANOTHER_READER)},
    }
    session.answer(replacement)
    replaced = _after(session.post({"retry": True}))
    assert (replaced["reader"], replaced["repository_total"], replaced["catalog_fetched"]) == (
        f"gh:{ANOTHER_READER}",
        100,
        100,
    )
    assert replaced["generation"].split(":")[0] != generation.split(":")[0]

    session.say("A visible pull request prepares its description from one GraphQL batch.")
    entry = pull_bodies(session.origin)[7]["pull"]
    data = graph_core_data(entry, reader=ANOTHER_READER)
    data["repository"]["p0"] = data["repository"].pop("pull")
    key = "graphql:visible-cores:7"
    session.answer(_api(replacement, key, ok(key, {"data": data})))
    monkeypatch.setattr(pulls, "utc_now", lambda: session.now)

    prepared = session.post(
        {
            "state": replaced["list"],
            "window": {"id": "visible-7", "generation": replaced["generation"]},
            "numbers": [7],
        },
        route=PREPARE,
    )
    assert prepared.exit_code == 0, prepared.stderr
    _, accepted, body = prepared.stdout.partition("status: 202\n")
    assert accepted
    ack, _ = json.JSONDecoder().raw_decode(body)
    assert ack == {"preparation": "started", "status_route": "/api/plugin/github/pull?number=7"}
    final = _after(prepared)
    preview = final["core_preview"]
    assert final["record"] is None and final["refreshing"] is False
    assert (preview["source"], preview["reader"], preview["number"]) == (
        replaced["source"],
        f"gh:{ANOTHER_READER}",
        7,
    )
    assert preview["observed_at"] == session.now.strftime("%Y-%m-%dT%H:%M:%SZ")
    assert preview["comparison_state"] == "not_started"
    assert preview["pull"]["body"] == entry["body"]
    assert session.blocks[-1].rsplit("--- gh ---\n", 1)[1].splitlines() == [
        "gh api graphql visible-cores numbers=7"
    ]

    session.advance(61)
    session.say("A new command reopens the prepared description from disk without GitHub.")
    reopened = session._run("api", "/api/plugin/github/pull?number=7", "-C", CANONICAL)
    assert reopened.exit_code == 0, reopened.stderr
    assert reopened.payload()["core_preview"] == preview
    assert session.blocks[-1].rsplit("--- gh ---\n", 1)[1].splitlines() == []

    session.say(
        "The prepared description renders as Markdown from the core alone, without GitHub, so "
        "a page shows a preview's description rendered while its record is fetched (mb-d59o)."
    )
    described = session._run(
        "api",
        "/api/plugin/github/pull-markdown?number=7&part=body",
        "-C",
        CANONICAL,
        project=_without_assets,
    )
    assert described.exit_code == 0, described.stderr
    rendered_core = described.payload()
    assert (
        rendered_core["fetched_at"],
        rendered_core["record_revision"],
        rendered_core["core_revision"],
    ) == (None, None, preview["revision"])
    assert "<strong>two</strong>" in rendered_core["html"]
    assert session.blocks[-1].rsplit("--- gh ---\n", 1)[1].splitlines() == []
    session.say("A core holds the description alone, so any other part waits for the record.")
    other = session._run(
        "api", "/api/plugin/github/pull-markdown?number=7&part=review/1", "-C", CANONICAL
    )
    assert other.exit_code == 1
    assert other.payload()["code"] == "not_cached"
    replayed = session.post(
        {
            "state": replaced["list"],
            "window": {"id": "reopened-7", "generation": replaced["generation"]},
            "numbers": [7],
        },
        route=PREPARE,
    )
    assert replayed.exit_code == 0
    assert replayed.payload() == {
        "preparation": "ready",
        "ready_numbers": [7],
        "skipped_numbers": [],
    }
    assert session.blocks[-1].rsplit("--- gh ---\n", 1)[1].splitlines() == []

    session.say("A leased member remains unfinished while cached siblings retain coverage.")
    from metabrowser.builtin_plugins.github import pull_cores

    current_catalog = read_catalog(session.home, origin_identity(CANONICAL).slug)
    assert current_catalog is not None
    with monkeypatch.context() as lease:
        lease.setattr(pull_cores, "_attemptable", lambda *_args: {})
        partial = session.post(
            {
                "state": "all",
                "window": {"id": "leased-8", "generation": current_catalog.generation("all")},
                "numbers": [7, 8],
            },
            route=PREPARE,
        )
    assert partial.exit_code == 0
    assert partial.payload() == {
        "preparation": "partial",
        "ready_numbers": [7],
        "skipped_numbers": [],
        "retry_numbers": [8],
        "retry_at": (session.now + timedelta(seconds=60)).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    assert session.blocks[-1].rsplit("--- gh ---\n", 1)[1].splitlines() == []

    session.say(
        "GitHub reports 1,000 of 5,000 GraphQL points left, under the quarter automatic work "
        "leaves to the reader. A batch that would read GitHub is held, with no request; one "
        "the cache covers is still answered."
    )
    gh_budget.observe(
        {
            "x-ratelimit-limit": "5000",
            "x-ratelimit-remaining": "1000",
            "x-ratelimit-reset": str(int((session.now + timedelta(hours=1)).timestamp())),
        },
        resource="graphql",
    )
    window = {"id": "held-8", "generation": current_catalog.generation("all")}
    held_batch = session.post({"state": "all", "window": window, "numbers": [8]}, route=PREPARE)
    assert held_batch.exit_code == 0, held_batch.stderr
    assert held_batch.payload()["preparation"] == "held"
    assert session.blocks[-1].rsplit("--- gh ---\n", 1)[1].splitlines() == []
    covered = session.post({"state": "all", "window": window, "numbers": [7]}, route=PREPARE)
    assert covered.payload()["preparation"] == "ready"
    session.say(
        "The same batch for rows on screen is not held by the floor, which is a reserve for "
        "the reader: what the reader is looking at is still read."
    )
    eighth = graph_core_data(pull_bodies(session.origin)[8]["pull"], reader=ANOTHER_READER)
    eighth["repository"]["p0"] = eighth["repository"].pop("pull")
    key8 = "graphql:visible-cores:8"
    session.answer(
        _api(_api(replacement, key, ok(key, {"data": data})), key8, ok(key8, {"data": eighth}))
    )
    gh_budget.observe(
        {
            "x-ratelimit-limit": "5000",
            "x-ratelimit-remaining": "1000",
            "x-ratelimit-reset": str(int((session.now + timedelta(hours=1)).timestamp())),
        },
        resource="graphql",
    )
    visible = {"state": "all", "window": window, "numbers": [8], "lane": "visible"}
    on_screen = session._run(  # pyright: ignore[reportPrivateUsage]
        "api",
        PREPARE,
        "-C",
        CANONICAL,
        "--data",
        _request(tmp_path, visible),
        project=_acknowledged,
        body=[json.dumps(visible)],
    )
    assert on_screen.exit_code == 0, on_screen.stderr
    assert session.blocks[-1].rsplit("--- gh ---\n", 1)[1].splitlines() == [
        "gh api graphql visible-cores numbers=8"
    ]
    gh_budget.forget()

    cached = session.local(f"/api/cache/source/{origin_identity(CANONICAL).slug}")
    assert cached.exit_code == 0, cached.stderr

    session.say(
        "Clearing the repository's GitHub cache removes every file the plugin keeps for it "
        "but the record that it was cleared, and nothing of the source or its store; the "
        "list is then not cached until a refresh fetches it again."
    )
    slug = origin_identity(CANONICAL).slug
    source = session.home / source_directory(slug)
    kept = {path.name: path.read_bytes() for path in source.iterdir() if path.is_file()}
    cleared = session.clear()
    assert cleared.exit_code == 0, cleared.stderr
    assert cleared.payload()["cleared"] > 0
    assert _kept_in(session.home / source_pulls_directory(slug)) == "format.json"
    assert {path.name: path.read_bytes() for path in source.iterdir() if path.is_file()} == kept
    emptied = session.get("?limit=0").payload()
    assert (emptied["state"], emptied["reason"]) == ("absent", "not_cached")
    session.answer(online)
    refetched = _after(session.post({}))
    assert refetched["last_refresh"]["outcome"] == "succeeded"
    assert refetched["catalog_fetched"] > 0

    rendered = label_home(session.labels.apply("".join(session.blocks)), session.home)
    assert str(tmp_path) not in rendered and str(session.home) not in rendered
    assert "file://" not in rendered
    check_golden("cli-github-pulls-refresh.txt", rendered)


def test_golden_pull_list_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    require_mode_denials()
    session = _Session(tmp_path, monkeypatch, pull_origin)
    online = scenario(session.origin)
    first_path = "graphql:updated:start"
    assert session.post({}).exit_code == 0
    baseline = session.get("?limit=0").payload()

    # Every typed refusal keeps the last published catalog readable.
    failures: list[tuple[str, dict[str, Any]]] = [
        ("not_logged_in", _with(online, auth={"stdout": '{"hosts":{}}\n', "exit": 0})),
        ("gh_too_old", _with(online, auth={"stderr": "unknown flag: --json\n", "exit": 1})),
        (
            "not_found_or_private",
            _api(online, first_path, {"status": 404, "body": {"message": "Not Found"}}),
        ),
        (
            "network_error",
            _with(
                online, api_failure={"stderr": "error connecting to api.github.com\n", "exit": 1}
            ),
        ),
        ("gh_failed", _api(online, first_path, {"status": 200, "raw": "not JSON"})),
    ]
    session.advance(61)
    for state, answers in failures:
        session.answer(answers)
        refused = session.post({"retry": True})
        assert refused.exit_code == 1, (state, refused.stdout)
        result = _after(refused)
        assert result["last_refresh"]["outcome"] == state
        assert result["fetched"] == baseline["fetched"]

    # The page itself identifies a different account from the one that started the job.
    switched_account = {
        **online,
        "api": {**online["api"], **catalog_entries([], reader=ANOTHER_READER)},
    }
    session.answer(switched_account)
    switched = session.post({"retry": True})
    assert switched.exit_code == 1
    assert _after(switched)["last_refresh"]["outcome"] == "account_changed"
    assert _after(switched)["state"] == "stale"
    with monkeypatch.context() as patched:
        patched.setattr(gh, "gh_executable", lambda: None)
        assert _after(session.post({"retry": True}))["last_refresh"]["outcome"] == "gh_missing"

    session.answer(
        _with(online, api_failure={"stderr": "error connecting to api.github.com\n", "exit": 1})
    )
    offline = session.get("?limit=1")
    assert offline.exit_code == 0 and offline.payload()["fetched"] == baseline["fetched"]

    # Rate holds cover retries and a larger display demand, and expire at their boundary.
    slow_down = {"status": 429, "headers": {"Retry-After": "120"}, "body": {"message": "slow down"}}
    session.answer(_api(online, first_path, slow_down))
    limited = session.post({"retry": True})
    assert limited.exit_code == 1
    assert _after(limited)["last_refresh"]["outcome"] == "rate_limited"
    session.answer(online)
    for body in ({"retry": True}, {"target": 1000}):
        waited = session.post(body)
        assert waited.exit_code == 0
        assert json.loads(waited.stdout.split("status: 200\n")[1])["refresh"] == "not_due"
    session.advance(121)
    assert _after(session.post({"retry": True}))["last_refresh"]["outcome"] == "succeeded"

    slug = origin_identity(CANONICAL).slug
    pulls_directory = session.home / source_pulls_directory(slug)
    catalog = session.home / source_pulls_catalog(slug)
    command = f"`echo '{{}}' | metab api {CLEAR} -C {CANONICAL} --data -`"
    session.say("A cache that refuses a write says why, and the command that clears it.")
    pulls_directory.chmod(0o500)
    try:
        unwritable = session.post({"retry": True})
        session.say("While the directory itself refuses writes, so does that command.")
        refused_clear = session.clear()
    finally:
        pulls_directory.chmod(0o700)
    assert unwritable.exit_code == 1
    last = _after(unwritable)["last_refresh"]
    assert last["outcome"] == "cache_unwritable"
    assert command in last["message"]
    assert refused_clear.exit_code == 1
    assert refused_clear.payload()["code"] == "cache_unwritable"
    session.answer(online)
    assert _after(session.post({"retry": True}))["last_refresh"]["outcome"] == "succeeded"

    session.say(
        "A newer version declared in this build's own store, which no build of its format "
        "writes there, is left as it is and named, before any page is asked for; the "
        "command it names clears it, and the list is fetched again."
    )
    _declare_newer(catalog)
    refused_newer = session.post({"retry": True})
    assert refused_newer.exit_code == 1
    last = _after(refused_newer)["last_refresh"]
    assert last["outcome"] == "newer_cache" and command in last["message"]
    assert "gh api graphql" not in session.blocks[-1].rsplit("--- gh ---\n", 1)[1]
    cleared = session.clear()
    assert cleared.exit_code == 0 and cleared.payload()["cleared"] > 0
    assert not catalog.exists()
    rebuilt = _after(session.post({"retry": True}))
    assert rebuilt["last_refresh"]["outcome"] == "succeeded"
    assert rebuilt["fetched"] == baseline["fetched"]

    session.say(
        "A catalog whose versions cannot be read, here a checkpoint view instead of this "
        "release's table, is left as it is and named the same way; the command clears it."
    )
    with contextlib.closing(sqlite3.connect(catalog)) as db, db:
        db.execute("ALTER TABLE checkpoint RENAME TO kept")
        db.execute("CREATE VIEW checkpoint AS SELECT id, value FROM kept")
    kept = catalog.read_bytes()
    refused_unknown = session.post({"retry": True})
    assert refused_unknown.exit_code == 1
    last = _after(refused_unknown)["last_refresh"]
    assert last["outcome"] == "unknown_cache" and command in last["message"]
    assert session.blocks[-1].rsplit("--- gh ---\n", 1)[1].strip() == ""
    assert catalog.read_bytes() == kept
    cleared = session.clear()
    assert cleared.exit_code == 0 and cleared.payload()["cleared"] > 0
    rebuilt = _after(session.post({"retry": True}))
    assert rebuilt["last_refresh"]["outcome"] == "succeeded"
    assert rebuilt["fetched"] == baseline["fetched"]

    session.say("An environment token cannot resolve its login while offline.")
    offline_account = {
        "active": True,
        "login": "",
        "state": "error",
        "error": "dial tcp: lookup api.github.com: no such host",
    }
    auth = {"stdout": json.dumps({"hosts": {"github.com": [offline_account]}}), "exit": 0}
    session.answer(_with(online, auth=auth))
    refused = session.post({"retry": True}, summarize=True)
    assert refused.exit_code == 1
    refused_catalog = _after(refused)
    assert refused_catalog["last_refresh"]["outcome"] == "network_error"
    assert refused_catalog["fetched"] == baseline["fetched"]
    # The account check fails immediately with network_error when GitHub cannot be reached,
    # without spawning gh auth status. The scan of the open pull requests' statuses the
    # Refresh starts beside it reads as the catalog's reader, with no account check of its own.
    calls = session.blocks[-1].rsplit("--- gh ---\n", 1)[1].splitlines()
    assert [call for call in calls if not call.startswith("gh api graphql statuses")] == [
        "gh api user",
    ]

    session.say("A reconnect can refresh metadata immediately once GitHub is reachable.")
    session.answer(online)
    recovered = session.post({"reconnect": True}, summarize=True)
    assert recovered.exit_code == 0
    assert _after(recovered)["last_refresh"]["outcome"] == "succeeded"
    assert session.blocks[-1].rsplit("--- gh ---\n", 1)[1].splitlines() == [
        "gh api user",
        "gh api graphql catalog state=updated cursor=start",
    ]

    rendered = label_home(session.labels.apply("".join(session.blocks)), session.home)
    assert str(tmp_path) not in rendered and str(session.home) not in rendered
    assert "file://" not in rendered
    check_golden("cli-github-pulls-failures.txt", rendered)


def _budget(answers: dict[str, Any], remaining: int) -> dict[str, Any]:
    """*answers* with every catalog page reporting *remaining* of 5,000 GraphQL points."""

    api = {
        key: {**entry, "headers": {**entry["headers"], "X-Ratelimit-Remaining": str(remaining)}}
        if key.startswith("graphql:")
        else entry
        for key, entry in answers["api"].items()
    }
    return {**answers, "api": api}


def _graphql(session: _Session) -> list[str]:
    """The GraphQL requests the last command made, in order."""

    calls = session.blocks[-1].rsplit("--- gh ---\n", 1)[1].splitlines()
    return [call for call in calls if call.startswith("gh api graphql")]


def _window_summary(result: Invocation) -> str:
    """A window by its size, its ends, and where the next one starts."""

    envelope = result.payload()
    numbers = [row["number"] for row in envelope["rows"]]
    header = result.stdout[: result.stdout.index("{")]
    summary = {
        "list": envelope["list"],
        "total": envelope["total"],
        "fetched": envelope["fetched"],
        "complete": envelope["complete"],
        "rows": len(numbers),
        "first": numbers[0] if numbers else None,
        "last": numbers[-1] if numbers else None,
        "next_after": envelope["next_after"],
    }
    return header + json.dumps(summary) + "\n"


def test_golden_pull_list_backfill_waits_for_the_budget_floor_and_pages_past_every_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    session = _Session(tmp_path, monkeypatch, pull_origin)
    items = [
        item if number % 10 == 0 else {**item, "state": "closed", "closed_at": item["created_at"]}
        for number in range(1, 1206)
        for item in (generated_item(number),)
    ]
    online = scenario(session.origin)
    online = {**online, "api": {**online["api"], **catalog_entries(items)}}

    session.say(
        "GitHub reports 1,000 of 5,000 GraphQL points left, under the quarter that background "
        "work leaves to the reader. The reader's 300 Closed rows are fetched; the backfill "
        "past them waits, and the job ends without a failure."
    )
    session.answer(_budget(online, 1000))
    held = session.post({"state": "closed", "target": 300}, summarize=True)
    assert held.exit_code == 0, held.stderr
    assert _graphql(session) == [
        "gh api graphql catalog state=closed cursor=start",
        "gh api graphql catalog state=closed cursor=closed-100",
        "gh api graphql catalog state=closed cursor=closed-200",
    ]
    status = session.get("?state=closed&limit=0").payload()
    assert (status["fetched"], status["total"], status["complete"]) == (300, 1085, False)
    assert status["last_refresh"]["outcome"] == "succeeded"

    session.say(
        "A background ask the cached prefix answers starts nothing. Scrolling asks for the "
        "reader's next page, which is fetched at any budget."
    )
    idle = session.post({"state": "closed", "target": 300, "background": True})
    assert json.loads(idle.stdout.split("status: 200\n")[1])["refresh"] == "not_due"
    scrolled = session.post({"state": "closed", "target": 400}, summarize=True)
    assert scrolled.exit_code == 0, scrolled.stderr
    assert _graphql(session) == ["gh api graphql catalog state=closed cursor=closed-300"]

    session.advance(61)
    session.say(
        "The scan that keeps the list current is automatic work too, and waits below the "
        "floor: an ask a window later starts nothing."
    )
    session.answer(_budget(online, 4000))
    waiting = session.post({"state": "closed", "target": 400, "background": True})
    assert json.loads(waiting.stdout.split("status: 200\n")[1])["refresh"] == "not_due"
    session.say(
        "A reader's Refresh is never held. Its scan observes 4,000 points left, and the "
        "backfill resumes from the top to the oldest pull request in the same job."
    )
    resumed = session.post({"state": "closed", "target": 400, "retry": True}, summarize=True)
    assert resumed.exit_code == 0, resumed.stderr
    # The scan of the open pull requests' statuses the Refresh starts beside it is its own.
    calls = [call for call in _graphql(session) if "graphql catalog" in call]
    assert calls[0] == "gh api graphql catalog state=updated cursor=start"
    assert calls[1:] == [
        f"gh api graphql catalog state=all cursor={'start' if not n else f'all-{n}'}"
        for n in range(0, 1300, 100)
    ]

    session.say(
        "Closed pages through every row in bounded windows, past 500, 600, and the "
        "1,000-row window alike."
    )
    first = session.get("?state=closed&limit=1000", project=_window_summary).payload()
    assert (len(first["rows"]), first["complete"], first["fetched"]) == (1000, True, 1085)
    rest = session.get(
        f"?state=closed&limit=1000&after={first['next_after']}", project=_window_summary
    ).payload()
    assert len(rest["rows"]) == 85 and rest["next_after"] is None
    assert rest["rows"][-1]["number"] == 1

    rendered = label_home(session.labels.apply("".join(session.blocks)), session.home)
    assert str(tmp_path) not in rendered and str(session.home) not in rendered
    check_golden("cli-github-pulls-backfill.txt", rendered)


def test_golden_pull_list_probe_answers_an_automatic_ask(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """An automatic ask inside the window probes the list, and scans only for a change.

    Each command is its own process, so each probe here is a first one, sent with no ETag;
    ``tests/test_github_pull_list_probe.py`` holds the ``304``, the ETag-only ``200``, and
    the cadence one server keeps across asks.
    """

    session = _Session(tmp_path, monkeypatch, pull_origin)
    known = {
        number: list_item(parts["pull"]) for number, parts in pull_bodies(session.origin).items()
    }
    items = [known[number] for number in (10, 9, 8, 7)]
    online = scenario(session.origin)
    online = {**online, "api": {**online["api"], **catalog_entries(items)}}
    session.answer(online)
    assert _after(session.post({}, summarize=True))["complete"]

    session.advance(20)
    session.say(
        "An automatic ask finds nothing due and probes: one conditional read of the issue or "
        "pull request updated last, with no account check. The catalog holds that row, so "
        "the list starts nothing, and `checked_at` says when GitHub confirmed the list. The "
        "first scan of the open pull requests' statuses starts beside it."
    )
    unchanged = session.post({"background": True})
    assert unchanged.exit_code == 0, unchanged.stderr
    answer = json.loads(unchanged.stdout.split("status: 200\n")[1])
    assert (answer["refresh"], answer["pulls"]["state"]) == ("not_due", "current")
    assert answer["pulls"]["checked_at"] == f"{session.now:%Y-%m-%dT%H:%M:%SZ}"
    assert session.blocks[-1].rsplit("--- gh ---\n", 1)[1].splitlines() == [
        f"gh api {PROBE}",
        "gh api graphql statuses cursor=start",
    ]

    session.advance(10)
    session.say(
        "GitHub retitles #10. The next ask's probe finds a row the catalog lacks and starts "
        "the delta scan at once, 30 s into a 60 s window."
    )
    changed = dict(
        known[10], title="Retitled between scans", updated_at=f"{session.now:%Y-%m-%dT%H:%M:%SZ}"
    )
    moved_items = [changed if item["number"] == 10 else item for item in items]
    session.answer({**online, "api": {**online["api"], **catalog_entries(moved_items)}})
    scanned = session.post({"background": True}, summarize=True)
    assert scanned.exit_code == 0, scanned.stderr
    assert session.blocks[-1].rsplit("--- gh ---\n", 1)[1].splitlines() == [
        f"gh api {PROBE}",
        "gh api user",
        "gh api graphql catalog state=updated cursor=start",
    ]
    assert session.get("?state=all&limit=1").payload()["rows"][0]["title"] == changed["title"]

    session.say("A reader's Refresh never probes: it scans.")
    reloaded = session.post({"retry": True}, summarize=True)
    assert reloaded.exit_code == 0, reloaded.stderr
    assert PROBE not in session.blocks[-1]

    rendered = label_home(session.labels.apply("".join(session.blocks)), session.home)
    assert str(tmp_path) not in rendered and str(session.home) not in rendered
    check_golden("cli-github-pulls-probe.txt", rendered)


def _declare_newer(catalog: Path) -> None:
    """Rewrite *catalog*'s checkpoint as a build with a later row projection would."""

    with contextlib.closing(sqlite3.connect(catalog)) as db, db:
        (value,) = db.execute("SELECT value FROM checkpoint").fetchone()
        newer = json.loads(value) | {"projection_version": CATALOG_PROJECTION + 1}
        db.execute("UPDATE checkpoint SET value=?", (json.dumps(newer | {"added": None}),))


def _changed(before: Snapshot, after: Snapshot) -> str:
    """The entries of a store that differ between two snapshots, one to a line, or none."""

    names = sorted(
        name for name in before.keys() | after.keys() if before.get(name) != after.get(name)
    )
    return "\n".join(names) if names else "(none)"


def _kept_in(store: Path) -> str:
    """What a provider store holds, by name: its lock and SQLite's own files apart."""

    if not store.exists():
        return "(no store)"
    names = sorted(
        entry.name
        for entry in store.iterdir()
        if entry.name != MAINTENANCE_LOCK_NAME and not entry.name.endswith(("-wal", "-shm"))
    )
    return ", ".join(names) if names else "(nothing)"


def test_golden_pull_list_carried_from_an_earlier_versions_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """The first read after an upgrade shows what the earlier version kept, offline.

    A build keeps a repository's GitHub data in a store of its own, so after an upgrade
    its store is one it has never opened. The list the earlier version fetched is carried
    into it by the first read, with no request to GitHub: the rows are there at the age
    they were fetched, a refresh that cannot reach GitHub leaves them, and one that can
    brings them up to date as it does any list. Resetting clears them for good, and the
    earlier version's store is compared entry by entry, by inode, modification time, and
    bytes.
    """

    session = _Session(tmp_path, monkeypatch, pull_origin)
    slug = origin_identity(CANONICAL).slug
    own = session.home / source_pulls_directory(slug)
    online = scenario(session.origin)
    items = [generated_item(number) for number in range(40, 0, -1)]
    fetched_once = {**online, "api": {**online["api"], **catalog_entries(items)}}
    session.answer(fetched_once)
    fetched = _after(session.post({}, summarize=True))
    assert (fetched["last_refresh"]["outcome"], fetched["fetched"]) == ("succeeded", 40)

    earlier = hand_store_to(session.home, slug, legacy_pulls_directory(slug))
    theirs = snapshot(earlier)
    session.say(
        "The list above now stands where a release before provider stores kept it, and "
        "this build has never opened the repository. GitHub cannot be reached."
    )
    session.advance(3600)
    offline = _with(
        fetched_once, api_failure={"stderr": "error connecting to api.github.com\n", "exit": 1}
    )
    session.answer(offline)
    session.say(f"This build's store holds: {_kept_in(own)}")

    session.say("The first read answers the earlier version's rows, as old as they are.")
    first = session.get("?limit=2")
    assert first.exit_code == 0, first.stderr
    shown = first.payload()
    assert (shown["state"], shown["fetched"]) == ("stale", 40)
    assert shown["fetched_at"] == fetched["fetched_at"]
    assert _numbers(first) == [40, 39]
    assert logged_gh_calls(tmp_path) == []
    session.say(f"This build's store holds: {_kept_in(own)}")

    session.say("A refresh cannot reach GitHub. It says so, and the rows stay.")
    refused = session.post({"retry": True}, summarize=True)
    assert refused.exit_code == 1
    assert _after(refused)["last_refresh"]["outcome"] == "network_error"
    kept = session.get("?limit=0").payload()
    assert (kept["state"], kept["fetched"], kept["fetched_at"]) == (
        "stale",
        40,
        fetched["fetched_at"],
    )

    session.say(
        "GitHub answers again, with two more pull requests. The carried list is brought "
        "up to date from where the earlier version left it."
    )
    stamp = session.now.strftime("%Y-%m-%dT%H:%M:%SZ")
    newer = [
        dict(generated_item(number), created_at=stamp, updated_at=stamp) for number in (42, 41)
    ]
    session.answer({**online, "api": {**online["api"], **catalog_entries([*newer, *items])}})
    session.advance(61)
    refreshed = _after(session.post({"retry": True}, summarize=True))
    assert (refreshed["last_refresh"]["outcome"], refreshed["fetched"]) == ("succeeded", 42)

    session.say("Resetting clears this build's store. The earlier version's rows stay out.")
    cleared = session.clear()
    assert cleared.exit_code == 0 and cleared.payload()["cleared"] > 0
    session.say(f"This build's store holds: {_kept_in(own)}")
    after = session.get("?limit=0").payload()
    assert (after["state"], after["reason"], after["fetched"]) == ("absent", "not_cached", 0)
    assert _kept_in(own) == Path(source_pulls_birth(slug)).name

    session.say(
        "The entries of the earlier version's store that all of the above wrote, replaced, "
        "created, or removed:"
    )
    session.blocks.append(f"{_changed(theirs, snapshot(earlier))}\n")
    assert snapshot(earlier) == theirs

    rendered = label_home(session.labels.apply("".join(session.blocks)), session.home)
    assert str(tmp_path) not in rendered and str(session.home) not in rendered
    check_golden("cli-github-pulls-carried.txt", rendered)


def _query_summary(result: Invocation) -> str:
    """What a list answered a query with: how many match, which, and what it cannot say."""

    envelope = result.payload()
    header = result.stdout[: result.stdout.index("{")]
    named = ("state", "complete", "total", "fetched", "matched", "unknown", "next_after")
    summary = {name: envelope[name] for name in named if name in envelope}
    summary["rows"] = [row["number"] for row in envelope["rows"]]
    if "facets" in envelope:
        facets = envelope["facets"]
        summary["facets"] = facets | {"labels": [label["name"] for label in facets["labels"]]}
    return header + json.dumps(summary) + "\n"


def _facet_nulls(envelope: dict[str, Any]) -> list[str]:
    """The facets an answer says are not known."""

    return sorted(name for name, listed in envelope["facets"].items() if listed is None)


def test_golden_pull_list_filters_over_the_rows_an_earlier_version_saved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """A filter on what the saved rows do not hold is not known, which is not a count of none.

    The version that saved this list kept no milestone, assignee, review decision, or
    comment and reaction count of a pull request. The list it left is whole, and so says
    ``complete`` and answers every query of what it holds. A query of what it does not
    names those parameters in ``unknown`` and gives no count, until the next refresh that
    reaches GitHub has read the list again, two pages here, which it does once.
    """

    session = _Session(tmp_path, monkeypatch, pull_origin)
    identity = origin_identity(CANONICAL)
    online = scenario(session.origin)
    bug = {"name": "bug", "color": "d73a4a", "description": None}
    planned = {"number": 3, "title": "v1.3", "state": "open"}
    maintainer = {"login": "maintainer", "avatar_url": None}
    items = [
        generated_item(number)
        | {"comments": number % 7}
        | ({"labels": [bug]} if number % 30 == 0 else {})
        | ({"milestone": planned} if number % 40 == 0 else {})
        | ({"assignees": [maintainer]} if number % 50 == 0 else {})
        for number in range(1, 121)
    ]
    connected = {**online, "api": {**online["api"], **catalog_entries(items)}}
    session.answer(connected)
    fetched = _after(session.post({}, summarize=True))
    assert (fetched["last_refresh"]["outcome"], fetched["fetched"]) == ("succeeded", 120)

    make_projection_2_catalog(
        pull_list.ListedRepository(home=session.home, slug=identity.slug, owner="octo", repo="demo")
    )
    hand_store_to(session.home, identity.slug, legacy_pulls_directory(identity.slug))
    session.say(
        "The list above now stands where an earlier version kept it, in that version's "
        "rows: they hold no milestone, assignee, review decision, or count of comments or "
        "reactions. This build has never opened the repository. GitHub cannot be reached."
    )
    session.advance(3600)
    session.answer(
        _with(connected, api_failure={"stderr": "error connecting to api.github.com\n", "exit": 1})
    )

    session.say(
        "The list is whole, and answers every query of what its rows hold. Its assignee "
        "and milestone facets are null: not known, where an empty list would say none."
    )
    whole = session.get("?limit=2", project=_query_summary).payload()
    assert (whole["complete"], whole["matched"], _facet_nulls(whole)) == (
        True,
        120,
        ["assignees", "milestones"],
    )
    labelled = session.get("?label=bug&limit=2", project=_query_summary).payload()
    assert (labelled["matched"], "unknown" in labelled) == (4, False)

    session.say(
        "A filter on a milestone has no answer from these rows, for a title or for none, and "
        "says so. The list is no less whole for it."
    )
    titled = session.get("?milestone=v1.3&limit=2").payload()
    assert (titled["matched"], titled["unknown"], titled["rows"]) == (None, ["milestone"], [])
    assert titled["complete"] is True
    untitled = session.get("?milestone=none&limit=2", project=_query_summary).payload()
    assert (untitled["matched"], untitled["unknown"]) == (None, ["milestone"])
    session.say("Each parameter the rows cannot answer is named, an order among them.")
    several = session.get(
        "?assignee=maintainer&label=bug&review=approved&sort=comments&limit=2",
        project=_query_summary,
    ).payload()
    assert several["unknown"] == ["assignee", "review", "sort"]

    session.say("A refresh cannot reach GitHub, so those filters stay unknown.")
    refused = session.post({"retry": True}, summarize=True)
    assert refused.exit_code == 1
    still = session.get("?milestone=v1.3&limit=2", project=_query_summary).payload()
    assert (still["matched"], still["unknown"]) == (None, ["milestone"])

    session.say(
        "GitHub answers again. The refresh reads what changed, and then the whole list "
        "again, and every filter is answered."
    )
    session.answer(connected)
    session.advance(61)
    assert _after(session.post({"retry": True}, summarize=True))["complete"] is True
    known = session.get("?milestone=v1.3&limit=2", project=_query_summary).payload()
    assert (known["matched"], "unknown" in known, _facet_nulls(known)) == (3, False, [])
    assert (
        session.get("?milestone=none&limit=0", project=_query_summary).payload()["matched"] == 117
    )

    session.say("It is read again once: the next refresh reads only what changed.")
    session.advance(61)
    again = session.post({"retry": True}, summarize=True)
    assert again.exit_code == 0 and "state=all" not in session.blocks[-1]

    rendered = label_home(session.labels.apply("".join(session.blocks)), session.home)
    assert str(tmp_path) not in rendered and str(session.home) not in rendered
    check_golden("cli-github-pulls-earlier-rows.txt", rendered)


@contextlib.contextmanager
def _refusing_writes(directory: Path) -> Generator[None]:
    """*directory* and all below it without a write bit, as on a volume mounted read-only."""

    modes = {
        entry: stat.S_IMODE(entry.lstat().st_mode)
        for entry in (directory, *directory.rglob("*"))
        if not entry.is_symlink()
    }
    for entry, mode in modes.items():
        entry.chmod(mode & ~0o222)
    try:
        yield
    finally:
        for entry, mode in modes.items():
            entry.chmod(mode)


def test_golden_pull_list_read_where_an_earlier_version_keeps_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """A cache that refuses writes shows the list an earlier version saved in it.

    This build's store is one it has never opened, and in a cache it may not write it
    cannot make one. The version before read its list from the store it wrote, so this
    one answers from that store's catalog where it stands, and writes nothing. A refresh
    could keep no page of the list, so it asks GitHub for none of it and says why. Once
    the cache can be written the next read carries the list, and the earlier version's
    store is compared entry by entry, by inode, modification time, and bytes.
    """

    require_mode_denials()
    session = _Session(tmp_path, monkeypatch, pull_origin)
    slug = origin_identity(CANONICAL).slug
    own = session.home / source_pulls_directory(slug)
    online = scenario(session.origin)
    items = [generated_item(number) for number in range(40, 0, -1)]
    session.answer({**online, "api": {**online["api"], **catalog_entries(items)}})
    fetched = _after(session.post({}, summarize=True))
    assert (fetched["last_refresh"]["outcome"], fetched["fetched"]) == ("succeeded", 40)

    earlier = hand_store_to(session.home, slug, legacy_pulls_directory(slug))
    session.say(
        "The list above now stands where a release before provider stores kept it, this "
        "build has never opened the repository, and the repository's cache refuses every "
        "write, as on a volume mounted read-only."
    )
    session.advance(3600)
    with _refusing_writes(session.home / source_directory(slug)):
        theirs = snapshot(earlier)
        session.say("A read answers the earlier version's rows from where that version keeps them.")
        first = session.get("?limit=2")
        assert first.exit_code == 0, first.stderr
        shown = first.payload()
        assert (shown["state"], shown["fetched"]) == ("stale", 40)
        assert shown["fetched_at"] == fetched["fetched_at"]
        assert _numbers(first) == [40, 39]
        assert logged_gh_calls(tmp_path) == []

        session.say(
            "A refresh could keep no page of the list, so it asks GitHub for none of it, "
            "and says why. The scan of statuses it starts asks for its first page, as in "
            "any cache that refuses writes, and keeps none. The rows stay."
        )
        refused = session.post({"retry": True}, summarize=True)
        assert refused.exit_code == 1
        assert "catalog" not in session.blocks[-1].rsplit("--- gh ---\n", 1)[1]
        kept = session.get("?limit=0").payload()
        assert kept["last_refresh"]["outcome"] == "cache_unwritable"
        assert (kept["state"], kept["fetched"], kept["fetched_at"]) == (
            "stale",
            40,
            fetched["fetched_at"],
        )
        session.say(f"This build's store holds: {_kept_in(own)}")
        assert _kept_in(own) == "(no store)"
        session.say(
            "The entries of the earlier version's store that all of the above wrote, "
            "replaced, created, or removed:"
        )
        session.blocks.append(f"{_changed(theirs, snapshot(earlier))}\n")
        assert snapshot(earlier) == theirs

    theirs = snapshot(earlier)
    session.say(
        "The cache can be written again. The next read carries the list, and the last "
        "refresh is still the one that was refused."
    )
    carried = session.get("?limit=0").payload()
    assert (carried["state"], carried["fetched"]) == ("stale", 40)
    session.say(f"This build's store holds: {_kept_in(own)}")
    assert _kept_in(own) == Path(source_pulls_catalog(slug)).name
    session.say("And of the earlier version's store, since the cache could be written:")
    session.blocks.append(f"{_changed(theirs, snapshot(earlier))}\n")
    assert snapshot(earlier) == theirs

    rendered = label_home(session.labels.apply("".join(session.blocks)), session.home)
    assert str(tmp_path) not in rendered and str(session.home) not in rendered
    check_golden("cli-github-pulls-read-where-kept.txt", rendered)


@contextlib.contextmanager
def _another_thread_reading(home: Path, slug: str) -> Generator[None]:
    """Another thread of the process with a read of the repository's catalog open.

    The scope it is called in has the cache in use until the read is done.
    """

    storage_lease.retain_cache_use(home)
    reading, done = threading.Event(), threading.Event()
    failed: list[BaseException] = []

    def held(_db: sqlite3.Connection) -> None:
        reading.set()
        done.wait(50)

    def read() -> None:
        try:
            pull_catalog._read_at(home, source_pulls_catalog(slug), held)  # pyright: ignore[reportPrivateUsage]
        except BaseException as exc:
            failed.append(exc)

    thread = threading.Thread(target=read, name="another")
    thread.start()
    try:
        assert reading.wait(20), failed
        yield
    finally:
        done.set()
        thread.join(20)
    assert failed == [] and not thread.is_alive()


def test_golden_pull_list_in_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """A catalog in use past a read's wait is one to ask again, and not one never fetched.

    A process that has yet to write a catalog reads it one thread at a time, and a read
    waits a bounded time for its turn. One that gave up used to answer as for a
    repository with nothing saved, and its page then asked GitHub for a list the cache
    holds. The routes of the lists of pull requests and of issues, which one catalog
    keeps, answer ``503 cache_busy`` instead, and so do their refreshes, which start no
    job and ask GitHub nothing. Core shows a plugin's ``503`` as that plugin's data
    not loaded, which is what ``metab`` prints here and what a page reads: no
    envelope, so no list of a repository never fetched. When the other thread is done
    the list is as it was fetched.

    A clear waits for such a use too, and for the store's lock. One that waited its time
    is ``409 cache_busy``, which core passes on as it is, so that no page takes it for a
    clear that was made: it says nothing was cleared, and the list is there afterwards.
    """

    session = _Session(tmp_path, monkeypatch, pull_origin)
    slug = origin_identity(CANONICAL).slug
    online = scenario(session.origin)
    items = [generated_item(number) for number in range(40, 0, -1)]
    session.answer({**online, "api": {**online["api"], **catalog_entries(items)}})
    fetched = _after(session.post({}, summarize=True))
    assert (fetched["last_refresh"]["outcome"], fetched["fetched"]) == ("succeeded", 40)
    session.advance(3600)
    # The time an answer waits for a catalog in use, and the session's own look at the
    # catalog after each command, shortened: the test is not about how long.
    monkeypatch.setattr(catalog_wait, "ANSWER_WAIT_S", 0.05)
    monkeypatch.setattr(local_sqlite, "COLD_READ_TURN_WAIT_S", 0.05)

    def refused(result: Invocation) -> None:
        answer = result.payload()
        assert answer["type"] == "plugin_error", result.stdout
        assert answer["detail"] == sidekick.CATALOG_BUSY_TEXT
        assert not {"state", "rows", "pulls", "issues", "refresh"} & set(answer)
        assert logged_gh_calls(tmp_path) == []

    def not_cleared(result: Invocation) -> None:
        assert result.exit_code == 1, result.stdout
        assert result.payload() == {"error": sidekick.CLEAR_BUSY_TEXT, "code": "cache_busy"}
        assert logged_gh_calls(tmp_path) == []

    session.say(
        "Another thread of the process has a read of the catalog open, and is not done "
        "within the time a read waits for its turn. The list is not that of a repository "
        "never fetched: its answer is no list, and says to ask again."
    )
    # Each command here is a process of its own that ends, and a process closes its
    # databases as it ends, which waits for every read of them. The other thread is one
    # of a process that goes on, as a server's is, so the cache is in use from before
    # it reads until it is done.
    with storage_lease.cache_use_scope(), _another_thread_reading(session.home, slug):
        refused(session.get("?limit=2"))
        session.say("A refresh its reader asks for starts no job and asks GitHub nothing.")
        refused(session.post({"retry": True}))
        session.say("Nor does the ask a page sends by itself.")
        refused(session.post({}))
        session.say("The list of issues is kept in the same catalog, and answers the same.")
        refused(session._run("api", f"{ISSUES}?limit=2", "-C", CANONICAL))
        refused(session.post({}, route=ISSUES_REFRESH))
        session.say(
            "Nor is what is saved cleared: a clear waits for the read as well, and at the "
            "end of its time says that nothing went."
        )
        monkeypatch.setattr(local_sqlite, "DIR_LOCK_TIMEOUT_S", 0.3)
        not_cleared(session.clear())

    session.say("The same where something else holds the store's lock all that time.")
    with local_sqlite.DirLock(session.home / source_pulls_directory(slug)):
        not_cleared(session.clear())

    session.say(
        "The other thread is done, and so is the lock's holder. The rows are those "
        "fetched, and the last refresh is the one that fetched them."
    )
    after = session.get("?limit=2")
    assert after.exit_code == 0, after.stderr
    shown = after.payload()
    assert _numbers(after) == [40, 39]
    assert (shown["state"], shown["fetched"]) == ("stale", 40)
    assert shown["fetched_at"] == fetched["fetched_at"]
    assert shown["last_refresh"] == fetched["last_refresh"]

    rendered = label_home(session.labels.apply("".join(session.blocks)), session.home)
    assert str(tmp_path) not in rendered and str(session.home) not in rendered
    check_golden("cli-github-pulls-in-use.txt", rendered)


def test_golden_pull_list_beside_another_versions_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """What another version keeps for a repository is never this build's to change.

    Each build keeps a repository's GitHub data in the store its provider format names, so
    a catalog another version wrote, newer here than this build reads, is in another
    directory, and is not one this build can carry into its own. This build answers from
    its own store, fetches into it, and clears it; the other store is compared entry by
    entry, by inode, modification time, and bytes.
    """

    session = _Session(tmp_path, monkeypatch, pull_origin)
    slug = origin_identity(CANONICAL).slug
    own = session.home / source_pulls_directory(slug)
    catalog = session.home / source_pulls_catalog(slug)
    for owner, directory in (
        ("a release before provider stores", legacy_pulls_directory(slug)),
        ("a build with another provider format", store_of_format(slug, ANOTHER_FORMAT)),
    ):
        fetched = _after(session.post({}, summarize=True))
        assert fetched["last_refresh"]["outcome"] == "succeeded"
        _declare_newer(catalog)
        other = hand_store_to(session.home, slug, directory)
        theirs = snapshot(other)
        session.say(
            f"The list above now stands where {owner} keeps it, with a catalog newer than "
            "this build reads. This build has a store of its own and cannot carry that "
            "catalog into it, so the repository reads as one first visited."
        )
        first_visit = session.get("?limit=0").payload()
        assert (first_visit["state"], first_visit["reason"]) == ("absent", "not_cached")
        assert first_visit["last_refresh"] is None
        session.say("Its list is fetched into this build's store, and nothing is refused.")
        again = _after(session.post({"retry": True}, summarize=True))
        assert again["last_refresh"]["outcome"] == "succeeded"
        assert again["fetched"] == fetched["fetched"]
        session.say("Clearing the repository's GitHub cache clears this build's store.")
        cleared = session.clear()
        assert cleared.exit_code == 0 and cleared.payload()["cleared"] > 0
        assert _kept_in(own) == "format.json"
        session.say(
            "The entries of the other store that all of the above wrote, replaced, "
            "created, or removed:"
        )
        session.blocks.append(f"{_changed(theirs, snapshot(other))}\n")
        assert snapshot(other) == theirs

    rendered = label_home(session.labels.apply("".join(session.blocks)), session.home)
    assert str(tmp_path) not in rendered and str(session.home) not in rendered
    check_golden("cli-github-pulls-other-stores.txt", rendered)


def test_a_long_invalid_version_keeps_the_clear_command_in_the_persisted_refusal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """A stamp keeps 1,000 characters of a message, and what to do is always among them.

    The checkpoint's projection is 1,200 characters of text: the refusal names its kind,
    not the value, so the command that clears the cache survives what the route persists.
    No transcript: the routes' answers are what is checked, and the value would bury it.
    """

    session = _Session(tmp_path, monkeypatch, pull_origin)
    assert session.post({}).exit_code == 0
    catalog = session.home / source_pulls_catalog(origin_identity(CANONICAL).slug)
    with contextlib.closing(sqlite3.connect(catalog)) as db, db:
        (value,) = db.execute("SELECT value FROM checkpoint").fetchone()
        invalid = json.loads(value) | {"projection_version": "x" * 1200}
        db.execute("UPDATE checkpoint SET value=?", (json.dumps(invalid),))
    kept = catalog.read_bytes()
    session.advance(61)
    refused = session.post({"retry": True})
    assert refused.exit_code == 1
    assert session.blocks[-1].rsplit("--- gh ---\n", 1)[1].strip() == ""
    assert catalog.read_bytes() == kept
    command = f"`echo '{{}}' | metab api {CLEAR} -C {CANONICAL} --data -`"
    for answer in (_after(refused), session.get("?limit=0").payload()):
        last = answer["last_refresh"]
        assert last["outcome"] == "unknown_cache"
        assert command in last["message"], last["message"]
        assert "gives its row projection as text" in last["message"]
        assert "x" * 20 not in last["message"]
        assert len(last["message"]) <= MAX_REFRESH_MESSAGE_CHARS


def test_a_started_refresh_answers_with_the_list_as_its_job_found_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """``pulls`` in the answer that starts a job is read before that job can write.

    Here the job's stamp lands as it starts, the earliest it can. Without a ``gh`` the job
    writes its ``gh_missing`` almost at once, as in ``test_golden_pull_list_failures``,
    where a loop of that step under load showed it in 5 of 400 answers (mb-7pu0). Mutation
    check: read ``pulls`` after the start, as the route did, and the job that is still
    ``refreshing`` reports its own outcome as the last refresh.
    """

    session = _Session(tmp_path, monkeypatch, pull_origin)
    assert session.post({}).exit_code == 0
    session.advance(1)
    before = session.get("?limit=0").payload()["last_refresh"]
    real_start = pull_list_route.start_refresh
    written: list[pull_list_route.ListRefreshStart] = []

    def start_then_write(
        view: pull_list_route.ListView, ask: pull_list_route.RefreshRequest, **kw: Any
    ) -> pull_list_route.ListRefreshStart:
        started = real_start(view, ask, **kw)
        repository = view.repository
        assert repository is not None
        ended = PullRefreshStamp(outcome="gh_missing", at=f"{session.now:%Y-%m-%dT%H:%M:%SZ}")
        # The stamp as the job's write leaves it in WAL: its transaction is a worker thread's.
        pull_catalog.write_repo_op(
            repository.home,
            repository.slug,
            "list_refresh:all",
            ended.model_dump_json(),
        )
        written.append(started)
        return started

    monkeypatch.setattr(pull_list_route, "start_refresh", start_then_write)
    monkeypatch.setattr(gh, "gh_executable", lambda: None)
    missing = session.post({"retry": True})

    # The route reaches the start through the module, so the write ran, once.
    assert written == ["started"]
    _, status, rest = missing.stdout.partition("status: 202\n")
    assert status, missing.stdout
    answer, _ = json.JSONDecoder().raw_decode(rest)
    assert (answer["refresh"], answer["pulls"]["refreshing"]) == ("started", True)
    assert before is not None and before["outcome"] != "gh_missing"
    assert answer["pulls"]["last_refresh"] == before
    assert _after(missing)["last_refresh"]["outcome"] == "gh_missing"


def test_an_answer_that_starts_no_job_is_read_after_the_one_that_ended(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """``pulls`` in an answer that says nothing is refreshing is read after nothing was.

    A job another request started ends while this request reads ``pulls`` before its
    start, and this request then starts none: ``not_due``, nothing refreshing. Read only
    before the start, the answer showed the list as it was before that job ended,
    ``current`` and ``succeeded``, which the panel holds as the list's state (review A1 on
    #513). Mutation check: drop the read after the start, and it does.
    """

    session = _Session(tmp_path, monkeypatch, pull_origin)
    assert session.post({}).exit_code == 0
    session.advance(1)
    real_view, real_read = pull_list_route.list_view, pull_list_route.read_catalog_window
    ended = threading.Event()
    releases: list[tuple[asyncio.AbstractEventLoop, asyncio.Event]] = []
    reads: list[pull_list_route.ListFound | None] = []

    def view_beside_a_job(app: Any, name: Any) -> pull_list_route.ListView:
        view = real_view(app, name)
        repository, coordinator = view.repository, view.coordinator
        if releases or repository is None or coordinator is None:
            return view
        release = asyncio.Event()
        changed = PullRefreshStamp(
            outcome="account_changed", at=f"{session.now:%Y-%m-%dT%H:%M:%SZ}"
        )
        op_key = "list_refresh:all"

        async def another_requests_job() -> None:
            await release.wait()
            await asyncio.to_thread(
                pull_catalog.write_repo_op,
                repository.home,
                repository.slug,
                op_key,
                changed.model_dump_json(),
            )

        key = pull_list_route.catalog_job_key(repository.source)
        assert coordinator.start(key, another_requests_job, network=False) == "started"
        job = coordinator.job(key)
        assert job is not None
        job.add_done_callback(lambda _job: ended.set())
        releases.append((asyncio.get_running_loop(), release))
        return real_view(app, name)

    def read_as_that_job_ends(
        view: pull_list_route.ListView, window: pull_list_route.ListWindow
    ) -> pull_list_route.ListFound | None:
        found = real_read(view, window)
        if not reads:
            loop, release = releases[0]
            loop.call_soon_threadsafe(release.set)
            assert ended.wait(timeout=30)
        reads.append(found)
        return found

    monkeypatch.setattr(pull_list_route, "list_view", view_beside_a_job)
    monkeypatch.setattr(pull_list_route, "read_catalog_window", read_as_that_job_ends)
    answered = session.post({})

    # The job ran beside the request, and the first read was made before it ended.
    assert len(releases) == 1 and ended.is_set()
    first = reads[0]
    assert first is not None and first.stamp is not None and first.stamp.outcome == "succeeded"
    _, status, rest = answered.stdout.partition("status: 200\n")
    assert status, answered.stdout
    answer, _ = json.JSONDecoder().raw_decode(rest)
    assert (answer["refresh"], answer["pulls"]["refreshing"]) == ("not_due", False)
    assert answer["pulls"]["last_refresh"]["outcome"] == "account_changed"
    assert answer["pulls"]["state"] == "stale"
    listed = session.get("?limit=0").payload()
    assert (listed["state"], listed["last_refresh"]["outcome"]) == ("stale", "account_changed")
