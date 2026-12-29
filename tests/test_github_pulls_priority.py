"""Split part 6 of ``tests/test_github_pulls.py`` for balanced CI sharding."""

from __future__ import annotations

import asyncio
import copy
import itertools
import os
import threading
import time
from datetime import datetime, timedelta
from typing import Any

import pytest
from starlette.testclient import TestClient

from metabrowser.builtin_plugins.github import pulls
from metabrowser.builtin_plugins.github.pull_catalog import read_pull_status
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_record import (
    read_pull_refresh,
    read_pull_refresh_timing,
    write_pull_record,
    write_pull_refresh,
)
from metabrowser.builtin_plugins.github.pull_status import PullStatus
from metabrowser.builtin_plugins.github.pull_status_store import (
    read_pull_checks,
    read_status_outcome,
)
from metabrowser.builtin_plugins.github.pulls import PullDataError
from metabrowser.builtin_plugins.github.served_pull import (
    ServedPulls,
)
from metabrowser.mirror_refresh import (
    FRESHNESS_WINDOW_S,
)
from tests.diff_fixture_repo import git
from tests.github_pull_fixture import (
    FETCHED_AT,
    READER,
    graph_core_data,
    graph_status_entry,
    ok,
    page,
    pull_bodies,
    scenario,
)
from tests.github_pulls_support import ISSUE_PATH
from tests.github_pulls_support import pinned_pull as pinned_pull
from tests.github_pulls_support import pub_api as _api
from tests.github_pulls_support import pub_api_paths as _api_paths
from tests.github_pulls_support import pub_computing as _computing
from tests.github_pulls_support import pub_drain_visible_cores as _drain_visible_cores
from tests.github_pulls_support import pub_JSON as _JSON
from tests.github_pulls_support import pub_PREFETCH_ROUTE as _PREFETCH_ROUTE
from tests.github_pulls_support import pub_PREPARE_CORES as _PREPARE_CORES
from tests.github_pulls_support import pub_probe as _probe
from tests.github_pulls_support import pub_read as _read
from tests.github_pulls_support import pub_REFRESH_ROUTE as _REFRESH_ROUTE
from tests.github_pulls_support import pub_sent_etags as _sent_etags
from tests.github_pulls_support import pub_SLOW_S as _SLOW_S
from tests.github_pulls_support import pub_Stand as _Stand
from tests.github_pulls_support import pub_STATUS_QUERY as _STATUS_QUERY
from tests.github_pulls_support import pub_until as _until
from tests.github_pulls_support import pub_visible_core_fixture as _visible_core_fixture
from tests.github_pulls_support import stand as stand
from tests.golden_harness import settle
from tests.loop_gate import held_until
from tests.required_tools import needs_git

pytestmark = [
    needs_git,
    pytest.mark.skipif(os.name != "posix", reason="the fake gh is a POSIX script"),
]


def test_unavailable_member_does_not_block_later_cohorts_or_lose_ready_siblings(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from metabrowser.builtin_plugins.github import pull_cores
    from tests.github_pull_fixture import seed_catalog

    stand, client = pinned_pull
    first, rest, _calls = _visible_core_fixture(
        pinned_pull, monkeypatch, sibling=True, visible=(8, 7)
    )
    rest[10] = scenario(stand.origin)["api"]["repos/octo/demo/pulls/10"]["body"]
    repository = ListedRepository(stand.published.home, stand.published.slug, "octo", "demo")
    catalog = seed_catalog(repository, list(rest.values()), reader=READER)
    absent = True
    calls: list[tuple[int, ...]] = []

    async def graph(_query: str, variables: dict[str, str | int], **_kwargs: Any) -> dict[str, Any]:
        numbers = tuple(int(v) for k, v in variables.items() if k.startswith("n") and k != "name")
        calls.append(numbers)
        result = graph_core_data(rest[8])
        repo = result["repository"]
        repo.pop("pull")
        for i, number in enumerate(numbers):
            repo[f"p{i}"] = (
                None
                if absent and number == 9
                else graph_core_data(rest[number])["repository"]["pull"]
            )
        return result

    monkeypatch.setattr(pull_cores, "gh_graphql", graph)
    ask: dict[str, Any] = {
        **first,
        "window": {"id": "partial", "generation": catalog.generation("all")},
        "numbers": [9, 8],
    }
    assert client.post(_PREPARE_CORES, json=ask).status_code == 202
    _drain_visible_cores(client)
    partial = client.post(_PREPARE_CORES, json=ask).json()
    assert partial["preparation"] == "partial" and partial["ready_numbers"] == [8]
    assert partial["retry_numbers"] == [9] and partial["skipped_numbers"] == []
    assert datetime.fromisoformat(partial["retry_at"].replace("Z", "+00:00")) > pulls.utc_now()
    assert client.post(_PREPARE_CORES, json=ask).json()["preparation"] == "partial"
    assert calls == [(9,)], "lease-held retries must not repeat the provider batch"

    later = {**ask, "window": {**ask["window"], "id": "later"}, "numbers": [10]}
    assert client.post(_PREPARE_CORES, json=later).status_code == 202
    _drain_visible_cores(client)
    assert client.post(_PREPARE_CORES, json=later).json()["ready_numbers"] == [10]
    assert _read(client, 8).json()["core_preview"] is not None
    now = pull_cores.time.monotonic()
    monkeypatch.setattr(
        pull_cores, "time", SimpleNamespace(monotonic=lambda: now + FRESHNESS_WINDOW_S + 1)
    )
    absent = False
    assert client.post(_PREPARE_CORES, json=ask).status_code == 202
    _drain_visible_cores(client)
    assert client.post(_PREPARE_CORES, json=ask).json() == {
        "preparation": "ready",
        "ready_numbers": [9, 8],
        "skipped_numbers": [],
    }
    assert calls == [(9,), (10,), (9,)], "only the missing member needs provider recovery"


def test_partial_receipt_becomes_ready_when_its_last_member_appears_during_recheck(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.github import pull_cores

    _stand, client = pinned_pull
    ask, _rest, calls = _visible_core_fixture(pinned_pull, monkeypatch)

    async def settled_partial(*_args: Any, **_kwargs: Any) -> str:
        return "partial"

    monkeypatch.setattr(pull_cores, "request_preparation", settled_partial)
    assert client.post(_PREPARE_CORES, json=ask).json() == {
        "preparation": "ready",
        "ready_numbers": [8],
        "skipped_numbers": [7],
    }
    assert calls == [(8,)]


def test_same_window_admitted_during_preflight_is_joined_without_revocation(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.github import pull_cores

    _stand, client = pinned_pull
    first, rest, _calls = _visible_core_fixture(
        pinned_pull, monkeypatch, sibling=True, visible=(8, 7)
    )
    ask = {**first, "window": {**first["window"], "id": "concurrent"}, "numbers": [9]}
    blocked, release_check = threading.Event(), threading.Event()
    provider, release_provider = threading.Event(), threading.Event()
    cached = pull_cores.cached_batch
    checks = 0

    def preflight(served: ServedPulls, request: pull_cores.CoreRequest) -> Any:
        nonlocal checks
        checks += 1
        if checks == 1:
            blocked.set()
            assert release_check.wait(5)
        return cached(served, request)

    async def graph(_query: str, _variables: Any, **_kwargs: Any) -> Any:
        provider.set()
        assert await held_until(release_provider, 5)
        data = graph_core_data(rest[9])
        data["repository"]["p0"] = data["repository"].pop("pull")
        return data

    monkeypatch.setattr(pull_cores, "cached_batch", preflight)
    monkeypatch.setattr(pull_cores, "gh_graphql", graph)
    replies: list[Any] = []
    waiting = threading.Thread(target=lambda: replies.append(client.post(_PREPARE_CORES, json=ask)))
    waiting.start()
    try:
        assert blocked.wait(5)
        assert client.post(_PREPARE_CORES, json=ask).json()["preparation"] == "started"
        assert provider.wait(5)
        release_check.set()
        waiting.join(5)
        assert not waiting.is_alive()
        assert replies[0].json()["preparation"] == "joined"
    finally:
        release_check.set()
        release_provider.set()
        waiting.join(5)
    _drain_visible_cores(client)
    assert client.post(_PREPARE_CORES, json=ask).json()["preparation"] == "ready"


def test_full_pull_refresh_timing_stays_with_the_observation_on_failure(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    times = iter((100_000_000, 525_000_000, 600_000_000, 800_000_000))
    monkeypatch.setattr(pulls, "monotonic_ns", times.__next__)
    record = stand.refresh(7)
    home, slug = stand.published.home, stand.published.slug
    timing = read_pull_refresh_timing(home, slug, record)
    assert timing is not None and timing.duration_ms == 425
    assert timing.github.request_count == 6
    assert timing.github.response_body_bytes > 0

    last = read_pull_refresh(home, slug, 7)
    assert last is not None
    write_pull_refresh(
        home, slug, 7, last.model_copy(update={"outcome": "network_error"}), expected=record
    )
    assert read_pull_refresh_timing(home, slug, record) == timing
    earlier = timing.model_copy(update={"finished_at": timing.finished_at - timedelta(seconds=1)})
    assert write_pull_refresh(home, slug, 7, last, expected=record, timing=earlier)
    assert read_pull_refresh_timing(home, slug, record) == timing

    # Preparing or removing its comparison changes no GitHub observation.
    without_comparison = record.model_copy(update={"comparison": None})
    assert read_pull_refresh_timing(home, slug, without_comparison) == timing

    edited = record.model_copy(update={"pull": record.pull.model_copy(update={"title": "Edited"})})
    # Even a same-second replacement must never inherit another record's metrics.
    write_pull_record(home, slug, edited)
    assert read_pull_refresh_timing(home, slug, edited) is None
    assert not write_pull_refresh(home, slug, 7, last, expected=record, timing=timing)
    assert read_pull_refresh_timing(home, slug, edited) is None


def test_obsolete_observation_cannot_replace_the_current_record_or_stamp(stand: _Stand) -> None:
    record = stand.refresh(7)
    published = stand.published
    newer = record.model_copy(update={"fetched_at": "2026-09-17T12:00:01Z"})
    write_pull_record(published.home, published.slug, newer, expected=record)
    with pytest.raises(pulls.PullObservationSuperseded) as rejected:
        write_pull_record(published.home, published.slug, record, expected=record)
    assert rejected.value.current == newer == stand.record(7)
    original = read_pull_refresh(published.home, published.slug, 7)
    assert original is not None
    failed = original.model_copy(update={"outcome": "network_error"})
    write_pull_refresh(published.home, published.slug, 7, failed, expected=record)
    assert read_pull_refresh(published.home, published.slug, 7) == original


def test_cached_comparison_uses_observed_base_instead_of_a_stale_mirror(stand: _Stand) -> None:
    record = stand.refresh(7)
    published = stand.published
    base = git(published.git_dir, "rev-parse", record.pull.head.sha + "^").decode().strip()
    assert record.comparison is not None and record.comparison.base != base
    observed = record.model_copy(
        update={
            "pull": record.pull.model_copy(
                update={"base": record.pull.base.model_copy(update={"sha": base})}
            ),
            "comparison": None,
        }
    )
    write_pull_record(published.home, published.slug, observed)
    stand.calls()
    prepared = asyncio.run(pulls.prepare_pull_comparison(published, observed))
    assert prepared is not None and prepared.comparison is not None
    assert prepared.comparison.base == prepared.comparison.base_commit == base
    assert stand.calls() == []


def test_a_readers_refresh_is_never_queued_behind_a_prefetch(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The prefetch holding the store's turn is cancelled, so the reader waits for it to
    unwind, not to end. The bound is relative to a refresh measured in the same test with
    nothing in the background, so it is not a machine's speed.

    That baseline is pull request 10's first refresh, and the one behind the prefetch is 9's,
    after it, so they differ in more than the prefetch. Like for like, the same sequence with
    no prefetch (review B3), on 2026-11-11 at a load average of 16 to 17 in back-to-back
    pairs: 9 took 0.51 to 0.53 s alone and 0.49 to 0.56 s behind the prefetch, about the
    same, and 4.61 to 4.71 s in three earlier runs with the store turn's preemption switched
    off, which is the wait this test exists to forbid.
    """

    stand, client = pinned_pull
    fake = stand.tmp_path / "fake-gh-bin" / "gh"
    assert fake.is_file()
    slow = stand.tmp_path / "slow-gh"
    slow.mkdir()
    (slow / "gh").write_text(
        "#!/bin/sh\n"
        f'case "$*" in *pulls/8*|*issues/8*) sleep {_SLOW_S};; esac\n'
        f'exec "{fake}" "$@"\n',
        encoding="utf-8",
    )
    (slow / "gh").chmod(0o755)
    monkeypatch.setenv("PATH", f"{slow}:{os.environ['PATH']}")

    started = time.monotonic()
    assert (
        client.post(_REFRESH_ROUTE, json={"number": 10, "retry": True}, headers=_JSON).status_code
        == 202
    )
    baseline = _until(client, 10) - started
    settle(client)

    ask = client.post(_PREFETCH_ROUTE, json={"records": [8]}, headers=_JSON)
    assert (ask.status_code, ask.json()["prefetch"]) == (202, "started")
    deadline = time.monotonic() + 10
    while (client.get(_PREFETCH_ROUTE).json()["running"] or {}).get("number") != 8:
        assert time.monotonic() < deadline, client.get(_PREFETCH_ROUTE).json()["recent"]
        time.sleep(0.01)
    time.sleep(0.2)  # well inside its first slow request
    started = time.monotonic()
    assert (
        client.post(_REFRESH_ROUTE, json={"number": 9, "retry": True}, headers=_JSON).status_code
        == 202
    )
    behind = _until(client, 9) - started
    print(f"foreground refresh: {baseline:.2f} s alone, {behind:.2f} s behind a prefetch")
    settle(client)
    report = client.get(_PREFETCH_ROUTE).json()
    assert [(entry["number"], entry["outcome"]) for entry in report["recent"]] == [(8, "preempted")]
    assert _read(client, 8).json()["record"] is None
    # Unpreempted, 9 would wait for 8's refresh: at least two slow requests in sequence.
    assert behind < baseline + _SLOW_S, (behind, baseline)


def test_a_catalog_scan_does_not_send_a_polled_record_again(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A scan moves ``verified_at`` once a window; a polled page gets it in a header on 304.

    A page polls every ``SLOW_POLL_MS`` (30 s) and the catalog is scanned once a window, so
    with the verdict's time in the entity tag every other poll sent the whole record again.
    Measured 2026-11-11 on pull request 8's 3,834-byte envelope: 3,836 bytes a minute
    polled with the time in the tag, and none, two 304s a minute, with it in the header.
    """

    from tests.github_pull_fixture import seed_catalog

    stand, client = pinned_pull
    # Merged, so no check of it is still settling, and the catalog can vouch for it.
    stand.refresh(8)
    repository = ListedRepository(stand.published.home, stand.published.slug, "octo", "demo")
    rest = scenario(stand.origin)["api"]["repos/octo/demo/pulls/8"]["body"]
    stamp = "%Y-%m-%dT%H:%M:%SZ"
    first = _read(client, 8)
    etag, sent = first.headers["etag"], len(first.content)
    record_bytes = sent
    for minute in range(1, 4):
        scanned = FETCHED_AT + timedelta(minutes=minute)
        seed_catalog(repository, [rest], reader=READER, fetched_at=scanned.strftime(stamp))
        for offset in (0, 30):
            moment = scanned + timedelta(seconds=offset)
            monkeypatch.setattr(pulls, "utc_now", lambda moment=moment: moment)
            polled = _read(client, 8, etag=etag)
            sent += len(polled.content)
            if polled.status_code == 200:
                etag = polled.headers["etag"]
            assert polled.headers["x-metabrowser-verified"] == f"catalog {scanned.strftime(stamp)}"
            assert polled.headers["x-content-type-options"] == "nosniff"
    print(f"record {record_bytes} bytes; {(sent - record_bytes) / 3:.0f} bytes a minute polled")
    assert sent == record_bytes, "a scan sent the record again"


def test_a_status_read_asks_the_status_alone_and_leaves_the_record(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review A1: ``updated_at`` covers the conversation, not checks or mergeability.

    The three cases a record the catalog vouched for went on showing wrong: no CI
    registered yet when it was read, a re-run of completed checks, and a conflict a moved
    base made. Each leaves ``updated_at`` and the head alone, and each is the status's: a
    status read sees each with its account check and one GraphQL query, and nothing else,
    no REST read of the record, no fetch into the store, and no new record, so the
    record's revision, its comparison, and how its last refresh ended stand.
    """

    answers = scenario(stand.origin)
    parts = pull_bodies(stand.origin)[7]
    status_entry = "graphql:status:7:start"
    none_yet = {
        **parts,
        "check_runs": {"total_count": 0, "check_runs": []},
        "status": {"state": "pending", "total_count": 0, "statuses": []},
    }
    stand.answer(_api(answers, status_entry, graph_status_entry(none_yet)))
    first = stand.refresh(7)
    assert first.comparison is not None
    home, slug = stand.published.home, stand.published.slug
    kept = read_pull_status(home, slug, 7)
    assert kept is not None and kept.checks.state == "none"
    stamp = read_pull_refresh(home, slug, 7)
    stand.calls()

    async def no_fetch(*_args: object, **_kwargs: object) -> str:
        raise AssertionError("a status read fetched into the store")

    monkeypatch.setattr(pulls, "fetch_pull_head", no_fetch)
    moments = itertools.count(1)

    def status_read() -> PullStatus | None:
        # Each read observes a moment after the last: two of one moment are kept by what
        # they observed, not by which was written last (:func:`.pull_status.observation_key`).
        later = FETCHED_AT + timedelta(seconds=next(moments))
        monkeypatch.setattr(pulls, "utc_now", lambda: later)
        return asyncio.run(pulls.refresh_pull_status(stand.published, 7))

    # No CI registered when it was read; now it has.
    stand.answer(answers)
    registered = status_read()
    assert registered is not None and registered.checks.total > 0
    assert _api_paths(stand) == [_STATUS_QUERY]
    assert stand.record(7) == first and read_pull_refresh(home, slug, 7) == stamp

    # Completed checks re-run.
    rerun = copy.deepcopy(parts)
    for run in rerun["check_runs"]["check_runs"]:
        run.update(status="in_progress", conclusion=None, completed_at=None)
    stand.answer(_api(answers, status_entry, graph_status_entry(rerun)))
    rerunning = status_read()
    assert rerunning is not None and rerunning.checks.state == "pending"
    checks = read_pull_checks(home, slug, 7)
    assert checks is not None
    assert {item.bucket for item in checks.items if item.kind == "run"} == {"pending"}
    assert _api_paths(stand) == [_STATUS_QUERY]

    # The base moved and the pull request now conflicts: GitHub says so in the status.
    shape = {"mergeable": "CONFLICTING", "mergeStateStatus": "DIRTY", "reviewDecision": None}
    stand.answer(_api(answers, status_entry, graph_status_entry(parts, shape=shape)))
    conflict = status_read()
    assert conflict is not None and conflict.conflicts == "conflicting"
    assert _api_paths(stand) == [_STATUS_QUERY]
    assert stand.record(7) == first
    held = read_pull_status(home, slug, 7)
    assert held is not None and held.observed_at == conflict.observed_at
    # An account check that fails fails the status alone, and is kept as how it ended.
    stand.answer({**answers, "auth": {"stdout": '{"hosts":{}}\n', "exit": 0}})
    assert status_read() is None
    outcome = read_status_outcome(home, slug, 7)
    assert outcome is not None and outcome.outcome != "succeeded"
    assert read_pull_status(home, slug, 7) == held


def test_a_probe_asks_only_the_issue_and_never_the_account(stand: _Stand) -> None:
    """The first probe of a number reads its issue once; after that an unchanged pull
    request is one conditional read that GitHub answers ``304``."""

    record = stand.refresh(7)
    assert pulls.probe_path(stand.published, 7) == ISSUE_PATH
    stand.calls()
    first = _probe(stand, record, checks=False)
    assert first.outcome == "unchanged" and first.etags == {}
    assert first.seen is not None and first.seen.updated_at == record.pull.updated_at
    assert _sent_etags(stand) == [(ISSUE_PATH, None)]
    again = _probe(stand, record, checks=False, seen=first.seen)
    assert again == pulls.PullProbe("unchanged", {}, first.seen, record.pull.updated_at)
    assert _sent_etags(stand) == [(ISSUE_PATH, first.seen.etag)]


def test_a_push_to_the_repository_moves_the_pulls_etag_and_not_the_probes(
    stand: _Stand,
) -> None:
    """mb-2ppr: the pull embeds its repositories, whose ``pushed_at`` and counts move with
    every push and every issue opened; the issue a probe reads embeds neither, so its
    ETag holds (measured 2026-11-23, beside ``pulls.PROBE_RESOURCE``)."""

    answers = scenario(stand.origin)
    pull_path = "repos/octo/demo/pulls/7"
    record = stand.refresh(7)
    seen = _probe(stand, record, checks=False).seen
    body = answers["api"][pull_path]["body"]
    base = {**body["base"], "repo": {"pushed_at": "2026-09-17T11:59:00Z", "open_issues": 12}}
    pushed = ok(pull_path, {**body, "base": base})
    assert pushed["headers"]["Etag"] != record.etags[pull_path]
    stand.answer(_api(answers, pull_path, pushed))
    stand.calls()
    assert _probe(stand, record, checks=False, seen=seen) == pulls.PullProbe(
        "unchanged", {}, seen, record.pull.updated_at
    )
    assert seen is not None and _sent_etags(stand) == [(ISSUE_PATH, seen.etag)]


def test_a_probe_finds_a_change_by_the_issues_updated_at_and_keeps_what_it_saw(
    stand: _Stand,
) -> None:
    answers = scenario(stand.origin)
    pull_path = "repos/octo/demo/pulls/7"
    record = stand.refresh(7)
    seen = _probe(stand, record, checks=False).seen
    body = answers["api"][pull_path]["body"]
    merged = {**body, "state": "closed", "merged": True, "updated_at": "2026-09-17T11:00:00Z"}
    stand.answer(_api(answers, pull_path, ok(pull_path, merged)))
    stand.calls()
    found = _probe(stand, record, checks=True, seen=seen)
    assert found.outcome == "changed" and found.seen is not None and found.seen != seen
    assert found.seen.updated_at == "2026-09-17T11:00:00Z"
    # The checks are not asked once the pull request itself changed.
    assert _api_paths(stand) == [ISSUE_PATH]
    # A 304 for what that probe saw is still a change beside the older record, for free...
    assert _probe(stand, record, checks=False, seen=found.seen) == pulls.PullProbe(
        "changed", {}, found.seen, "2026-09-17T11:00:00Z"
    )
    assert _sent_etags(stand) == [(ISSUE_PATH, found.seen.etag)]
    # ...and no change beside the record the full read brings.
    newer = stand.refresh(7)
    assert newer.pull.updated_at == "2026-09-17T11:00:00Z"
    assert _probe(stand, newer, checks=False, seen=found.seen) == pulls.PullProbe(
        "unchanged", {}, found.seen, "2026-09-17T11:00:00Z"
    )


def test_a_new_issue_etag_with_the_same_updated_at_changes_nothing(stand: _Stand) -> None:
    """A reaction moves the issue's ETag and not its ``updated_at``: one paid read, the new
    ETag kept, and no full read."""

    answers = scenario(stand.origin)
    record = stand.refresh(7)
    seen = _probe(stand, record, checks=False).seen
    reacted = ok(
        ISSUE_PATH,
        {"number": 7, "updated_at": record.pull.updated_at, "reactions": {"+1": 1}},
        {"Etag": 'W/"rotated"'},
    )
    stand.answer(_api(answers, ISSUE_PATH, reacted))
    found = _probe(stand, record, checks=False, seen=seen)
    assert found == pulls.PullProbe(
        "unchanged",
        {},
        pulls.IssueSeen(record.pull.updated_at, 'W/"rotated"'),
        record.pull.updated_at,
    )
    # An issue GitHub answers for another number, or without a time, fails the probe.
    for wrong in (
        {"number": 8, "updated_at": record.pull.updated_at},
        {"number": 7, "updated_at": None},
    ):
        stand.answer(_api(answers, ISSUE_PATH, ok(ISSUE_PATH, wrong)))
        with pytest.raises(PullDataError) as unreadable:
            _probe(stand, record, checks=False, seen=seen)
        assert unreadable.value.state == "gh_failed"


def test_an_app_authored_pull_reads_the_same_through_graphql_and_rest(stand: _Stand) -> None:
    """GraphQL names an app by its slug and REST by its bot account; the core read projects
    REST's, so the first probe after a cold open finds no change (review B2 on #709)."""

    answers = scenario(stand.origin)
    rest = copy.deepcopy(answers["api"]["repos/octo/demo/pulls/7"]["body"])
    rest["user"] = {"login": "dependabot[bot]", "type": "Bot"}
    rest["merged_by"] = {"login": "renovate[bot]", "type": "Bot"}
    graph = graph_core_data(rest)["repository"]["pull"]
    graph["author"] = {"__typename": "Bot", "login": "dependabot"}
    graph["mergedBy"] = {"__typename": "Bot", "login": "renovate"}
    assert pulls._graph_pull(graph, 7) == pulls._pull(rest, 7)  # pyright: ignore[reportPrivateUsage]
    # Review C1 on #709: the Copilot coding agent is not named <slug>[bot] through REST.
    rest["user"] = {"login": "Copilot", "type": "Bot"}
    graph["author"] = {"__typename": "Bot", "login": "copilot-swe-agent"}
    assert pulls._graph_pull(graph, 7) == pulls._pull(rest, 7)  # pyright: ignore[reportPrivateUsage]
    assert pulls._graph_pull(graph, 7).author == "Copilot"  # pyright: ignore[reportPrivateUsage]
    # A person is named the same both ways, whatever their login.
    graph["author"] = {"__typename": "User", "login": "octocat"}
    assert pulls._graph_pull(graph, 7).author == "octocat"  # pyright: ignore[reportPrivateUsage]


def test_a_probe_of_unknown_mergeability_asks_the_pull_and_sees_github_answer(
    stand: _Stand,
) -> None:
    """Review A1 on #726: GitHub computes ``mergeable`` after the read that first asks, and
    nothing the issue carries moves when it does. Before, three probes asked the issue and
    never the pull, and each vouched for "Merge status unknown". The status holds it now,
    so the pull is asked while the status's mergeability is unknown, and an answer starts
    a status read."""

    answers = _computing(stand)
    pull_path = "repos/octo/demo/pulls/7"
    stand.answer(answers)
    record = stand.refresh(7)
    home, slug = stand.published.home, stand.published.slug
    status = read_pull_status(home, slug, 7)
    assert status is not None and status.conflicts == "unknown"
    assert pulls.mergeability_probe_path(stand.published, record, status) == pull_path
    seen = _probe(stand, record, checks=False).seen
    stand.calls()
    # Not asked for: the issue alone.
    assert _probe(stand, record, checks=False, seen=seen).outcome == "unchanged"
    assert _api_paths(stand) == [ISSUE_PATH]
    # Still computing: the pull answers 304 to the record's own ETag.
    waiting = _probe(stand, record, checks=False, seen=seen, mergeability=True)
    assert (waiting.outcome, waiting.etags) == ("unchanged", {})
    assert sorted(_sent_etags(stand)) == sorted(
        [(ISSUE_PATH, seen.etag if seen else None), (pull_path, record.etags[pull_path])]
    )
    # The repository moved and GitHub is still computing: the new ETag is kept.
    computing = answers["api"][pull_path]["body"]
    base = {**computing["base"], "repo": {"pushed_at": "2026-09-17T11:59:00Z"}}
    moved = ok(pull_path, {**computing, "base": base})
    stand.answer(_api(answers, pull_path, moved))
    still = _probe(stand, record, checks=False, seen=seen, mergeability=True)
    assert (still.outcome, still.etags) == ("unchanged", {pull_path: moved["headers"]["Etag"]})
    # A draft's mergeable_state is no news either.
    drafted = ok(pull_path, {**computing, "mergeable_state": "draft"})
    stand.answer(_api(answers, pull_path, drafted))
    assert _probe(stand, record, checks=False, seen=seen, mergeability=True).outcome == (
        "unchanged"
    )
    # GitHub answers, with the same updated_at: the status is read again, alone.
    computed = ok(pull_path, {**computing, "mergeable": True, "mergeable_state": "clean"})
    stand.answer(_api(scenario(stand.origin), pull_path, computed))
    assert _probe(stand, record, checks=False, seen=seen, mergeability=True).outcome == (
        "checks_changed"
    )
    # The read that follows observes a later moment than the one that left it unknown.
    stand.monkeypatch.setattr(pulls, "utc_now", lambda: FETCHED_AT + timedelta(seconds=1))
    resolved = asyncio.run(pulls.refresh_pull_status(stand.published, 7))
    assert resolved is not None and resolved.conflicts == "mergeable"
    # A status that holds an answer, or a closed pull request, never has the pull asked.
    assert pulls.mergeability_probe_path(stand.published, record, resolved) is None
    stand.calls()
    assert _probe(stand, record, checks=False, seen=seen, mergeability=True).outcome == (
        "unchanged"
    )
    assert _api_paths(stand) == [ISSUE_PATH]
    closed = record.model_copy(update={"pull": record.pull.model_copy(update={"state": "closed"})})
    assert pulls.mergeability_probe_path(stand.published, closed, status) is None
    # Nor does a status of another head: a status read comes first.
    other = status.model_copy(update={"head": stand.origin["fork_earlier"]})
    assert pulls.mergeability_probe_path(stand.published, record, other) is None


def test_a_pull_answer_that_cannot_be_read_is_not_taken_for_still_unknown(
    stand: _Stand,
) -> None:
    """Review B3 on #726: read as "the same", a malformed 200 would be vouched for and its
    ETag kept, so the pull would answer 304 from then on."""

    answers = _computing(stand)
    pull_path = "repos/octo/demo/pulls/7"
    stand.answer(answers)
    record = stand.refresh(7)
    seen = _probe(stand, record, checks=False).seen
    issue = ok(ISSUE_PATH, {"number": 7, "updated_at": record.pull.updated_at})
    malformed = ok(pull_path, {"number": 7, "message": "?"})
    stand.answer(_api(_api(answers, ISSUE_PATH, issue), pull_path, malformed))
    found = _probe(stand, record, checks=False, seen=seen, mergeability=True)
    assert (found.outcome, found.etags) == ("checks_changed", {})


def test_an_issue_older_than_the_record_is_behind_and_not_a_change(stand: _Stand) -> None:
    """Review A8 on #726: an answer that lags the pull's would have cost a full read."""

    answers = scenario(stand.origin)
    record = stand.refresh(7)
    older = "2000-01-01T00:00:00Z"
    assert older < record.pull.updated_at
    stand.answer(_api(answers, ISSUE_PATH, ok(ISSUE_PATH, {"number": 7, "updated_at": older})))
    stand.calls()
    found = _probe(stand, record, checks=True)
    assert (found.outcome, found.updated_at) == ("behind", older)
    assert _api_paths(stand) == [ISSUE_PATH]
    # A time in another spelling would not compare as text, so it is not read as one.
    offset = ok(ISSUE_PATH, {"number": 7, "updated_at": "2030-01-01T00:00:00+00:00"})
    stand.answer(_api(answers, ISSUE_PATH, offset))
    with pytest.raises(PullDataError) as unreadable:
        _probe(stand, record, checks=False)
    assert unreadable.value.state == "gh_failed"


def test_a_checks_probe_seeds_its_baseline_and_then_sees_only_a_real_change(
    stand: _Stand,
) -> None:
    """The status is read with GraphQL, which has no ETag, so the probe keeps its own: the
    first probe of a head asks both pages unconditionally, a ``200`` each that seeds the
    baseline and counts as a change, and later probes are conditional on it. A ``200``
    that changes nothing a status keeps, such as a run's output, is no change."""

    answers = scenario(stand.origin)
    head = stand.origin["fork_head"]
    runs_path = page(f"repos/octo/demo/commits/{head}/check-runs")
    status_path = page(f"repos/octo/demo/commits/{head}/status")
    record = stand.refresh(7)
    status = read_pull_status(stand.published.home, stand.published.slug, 7)
    assert status is not None and status.head == head
    assert pulls.checks_probe_paths(stand.published, record, status) == (runs_path, status_path)
    seen = _probe(stand, record, checks=False).seen
    stand.calls()
    first = _probe(stand, record, checks=True, seen=seen)
    assert first.outcome == "checks_changed" and first.checks is not None
    assert sorted(_sent_etags(stand)) == sorted(
        [(ISSUE_PATH, seen.etag if seen else None), (runs_path, None), (status_path, None)]
    )
    baseline = first.checks
    assert (baseline.head, baseline.reader, baseline.refused) == (head, record.reader, False)
    assert set(baseline.pages) == {runs_path, status_path}
    # Unchanged: both pages answer 304 to the baseline's ETags, and nothing is to be kept.
    again = _probe(stand, record, checks=True, seen=seen, probes=baseline)
    assert (again.outcome, again.checks) == ("unchanged", None)
    assert sorted(_sent_etags(stand)) == sorted(
        [
            (ISSUE_PATH, seen.etag if seen else None),
            (runs_path, baseline.pages[runs_path].etag),
            (status_path, baseline.pages[status_path].etag),
        ]
    )
    # A run's output moved, and nothing a status keeps: a paid 200, its ETag kept.
    runs = copy.deepcopy(answers["api"][runs_path]["body"])
    runs["check_runs"][0]["output"] = {"title": "still going"}
    stand.answer(_api(answers, runs_path, ok(runs_path, runs)))
    quiet = _probe(stand, record, checks=True, seen=seen, probes=baseline)
    assert quiet.outcome == "unchanged" and quiet.checks is not None
    assert quiet.checks.pages[runs_path].digest == baseline.pages[runs_path].digest
    assert quiet.checks.pages[runs_path].etag != baseline.pages[runs_path].etag
    # A re-run is a change, and the baseline the next probe compares with.
    rerun = copy.deepcopy(answers["api"][runs_path]["body"])
    for run in rerun["check_runs"]:
        run.update(status="in_progress", conclusion=None)
    stand.answer(_api(answers, runs_path, ok(runs_path, rerun)))
    changed = _probe(stand, record, checks=True, seen=seen, probes=quiet.checks)
    assert changed.outcome == "checks_changed" and changed.checks is not None
    assert _probe(stand, record, checks=True, seen=seen, probes=changed.checks).outcome == (
        "unchanged"
    )
    # A baseline of another head, or another reader, is none: the pages are asked afresh.
    elsewhere = changed.checks.model_copy(update={"head": stand.origin["fork_earlier"]})
    assert _probe(stand, record, checks=True, seen=seen, probes=elsewhere).outcome == (
        "checks_changed"
    )
    # A page GitHub refuses marks the head's pages refused, which are then not probed.
    refusing = _api(answers, status_path, {"status": 403, "body": {"message": "Forbidden"}})
    stand.answer(_api(refusing, runs_path, ok(runs_path, rerun)))
    refused = _probe(stand, record, checks=True, seen=seen, probes=changed.checks)
    assert refused.outcome == "unchanged" and refused.checks is not None
    assert refused.checks.refused
    assert pulls.checks_probe_paths(stand.published, record, status, refused.checks) is None
    # More checks than a page holds cannot be probed by its first page.
    counts = {**status.checks.counts, "pass": 100}
    full = status.model_copy(update={"checks": status.checks.model_copy(update={"counts": counts})})
    assert pulls.checks_probe_paths(stand.published, record, full) is None


def test_a_served_list_readies_the_page_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """The first GitHub list a serving process reads readies what a pull request's page
    needs, once; a one-shot `--api` read readies nothing, since no page follows it."""
    from metabrowser.builtin_plugins.github import sidekick
    from metabrowser.diff import markdown_projection_worker

    started: list[None] = []
    imported: list[None] = []
    monkeypatch.setattr(sidekick, "_page_modules", [])
    monkeypatch.setattr(sidekick, "start_for_pages", lambda: started.append(None))
    monkeypatch.setattr(sidekick, "_import_page_modules", lambda: imported.append(None))

    async def list_twice() -> None:
        sidekick._warm_page_modules()  # pyright: ignore[reportPrivateUsage]
        sidekick._warm_page_modules()  # pyright: ignore[reportPrivateUsage]
        await asyncio.gather(*sidekick._page_modules)  # pyright: ignore[reportPrivateUsage]

    monkeypatch.setattr(markdown_projection_worker._SERVING, "pages", False)  # pyright: ignore[reportPrivateUsage]
    asyncio.run(list_twice())
    assert (started, imported) == ([], [])

    monkeypatch.setattr(markdown_projection_worker._SERVING, "pages", True)  # pyright: ignore[reportPrivateUsage]
    asyncio.run(list_twice())
    assert (started, imported) == ([None], [None])
