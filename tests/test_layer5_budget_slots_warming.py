"""Tests for Layer 5A: split GitHub budgets, priority/isolated NetworkSlots, R11, R26, and warming."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import threading
import time
from collections.abc import AsyncGenerator, Callable, Iterator, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from metabrowser import mirror_refresh, source_routes
from metabrowser.builtin_plugins.github import (
    gh,
    gh_budget,
    gh_lanes,
    gh_lists,
    pull_files_refresh,
    pull_labels,
    pull_list,
    pull_prefetch,
    pull_route,
    pull_stacks,
    pull_status_read,
    pulls,
)
from metabrowser.builtin_plugins.github.gh import GhResponse
from metabrowser.builtin_plugins.github.gh_lists import PullDataError
from metabrowser.builtin_plugins.github.pull_freshness import RecordFreshness
from metabrowser.builtin_plugins.github.pull_list import (
    ListedRepository,
    PullFileList,
    read_pull_files,
)
from metabrowser.builtin_plugins.github.pull_prefetch import (
    PrefetchRequest,
    WarmSummary,
    lane_of,
    prefetch_envelope,
    request_prefetch,
    warm_offline_caches,
)
from metabrowser.builtin_plugins.github.pull_record import (
    PULL_RECORD_SCHEMA,
    PullRecord,
    PullRefreshStamp,
    PullRequest,
    PullSide,
    Truncation,
    write_pull_record,
)
from metabrowser.builtin_plugins.github.pull_stacks import (
    NativeStack,
    StackCache,
    StackPage,
    StackSnapshot,
)
from metabrowser.builtin_plugins.github.served_pull import PullRefreshOutcome, ServedPull
from metabrowser.cache.atomic import read_record, write_record_atomic
from metabrowser.cache.paths import store_record
from metabrowser.cache.records import (
    REPOSITORY_STORE_STATE_CONTRACT_ID,
    RepositoryStoreState,
    StoreOperation,
)
from metabrowser.cache.update import RefreshOutcome, StoreUpdate
from metabrowser.cache.update import _record as record_store_update
from metabrowser.connectivity import ConnectivityCoordinator, bind_connectivity
from metabrowser.mirror_refresh import (
    MAX_CONCURRENT_GIT_TRANSFERS,
    MAX_FIRST_IN_A_ROW,
    MirrorDisplay,
    MirrorRef,
    NetworkSlots,
    RecordedFreshness,
    RefKind,
    RefreshCoordinator,
    RefreshResult,
    lifespan_refresh,
    serve_mirror,
)
from metabrowser.network_cause import GITHUB_API_HOST
from tests.cache_home_fixture import FixtureSource, _stage_and_publish_source, build_empty_home
from tests.github_pull_fixture import CANONICAL, FETCHED_AT, TREE_PULL, files_page

NOW = datetime(2026, 9, 17, 12, 0, tzinfo=UTC)
SOURCE_URL = "https://github.com/octo/demo"


def _stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture(autouse=True)
def _clean_budget() -> Iterator[None]:  # pyright: ignore[reportUnusedFunction]
    gh_budget.forget()
    gh.forget_account()
    pull_prefetch.forget_lanes()
    try:
        yield
    finally:
        gh_budget.forget()
        gh.forget_account()
        pull_prefetch.forget_lanes()


# ── 1. Split GitHub budgets (core vs. graphql) and _SPENT_LOCK ───────────────


def test_core_and_graphql_ceilings_and_speculative_shares_are_isolated(tmp_path: Path) -> None:
    """Exhausting REST core ceilings still admits GraphQL, and vice versa; rate holds persist."""

    gh_budget.spent(gh_budget.AUTOMATIC_CORE_PER_HOUR, now=NOW, resource="core")
    assert gh_budget.over_ceiling(NOW, resource="core")
    assert not gh_budget.over_ceiling(NOW, resource="graphql")
    assert gh_budget.admission(("core",), now=NOW) == gh_budget.Admission(False, "self_ceiling")
    assert gh_budget.admission(("graphql",), now=NOW).admitted
    assert gh_budget.full_read_interval(90.0, now=NOW, resource="core") > 90.0
    assert gh_budget.full_read_interval(90.0, now=NOW, resource="graphql") == 90.0

    gh_budget.forget()
    gh_budget.spent(gh_budget.AUTOMATIC_GRAPHQL_PER_HOUR, now=NOW, resource="graphql")
    assert gh_budget.over_ceiling(NOW, resource="graphql")
    assert not gh_budget.over_ceiling(NOW, resource="core")
    assert gh_budget.admission(("graphql",), now=NOW) == gh_budget.Admission(False, "self_ceiling")
    assert gh_budget.admission(("core",), now=NOW).admitted

    # Speculative shares are isolated by resource as well.
    gh_budget.forget()
    with gh_budget.speculative():
        gh_budget.spent(gh_budget.SPECULATIVE_CORE_PER_HOUR, now=NOW, resource="core")
    assert not gh_budget.admission(("core",), now=NOW, speculative=True).admitted
    assert gh_budget.admission(("graphql",), now=NOW, speculative=True).admitted

    gh_budget.forget()
    with gh_budget.speculative():
        gh_budget.spent(gh_budget.SPECULATIVE_GRAPHQL_PER_HOUR, now=NOW, resource="graphql")
    assert not gh_budget.admission(("graphql",), now=NOW, speculative=True).admitted
    assert gh_budget.admission(("core",), now=NOW, speculative=True).admitted

    # Admission(..., until=...) and persisted rate-hold.json remain intact.
    gh_budget.forget()
    reset_at = _stamp(NOW + timedelta(minutes=10))
    gh_budget.hold(reset_at, now=NOW)
    held = gh_budget.admission(("core",), now=NOW)
    assert held == gh_budget.Admission(False, "rate_hold", until=reset_at)
    assert gh_budget.admission(("graphql",), now=NOW) == held

    home = tmp_path / "home"
    build_empty_home(home)
    source = FixtureSource("https", CANONICAL)
    _stage_and_publish_source(home, source, opened=False)
    gh_budget.write_persisted_rate_hold(
        home, source.slug, resource="core", reset_at=reset_at, observed_at=NOW
    )
    persisted = gh_budget.read_persisted_rate_hold(home, source.slug, now=NOW)
    assert persisted is not None and persisted.reset_at == reset_at


def test_gh_budget_spent_lock_is_thread_safe_across_both_resources() -> None:
    """Concurrent threads updating core and graphql buckets under _SPENT_LOCK lose no points."""

    errors: list[BaseException] = []
    barrier = threading.Barrier(8)

    def worker(resource: gh_budget.BudgetResource) -> None:
        try:
            barrier.wait(timeout=5)
            for _ in range(50):
                gh_budget.spent(1, now=NOW, resource=resource)
                gh_budget.admission((resource,), now=NOW, speculative=True)
                gh_budget.automatic_spent(NOW, resource=resource)
        except BaseException as exc:  # pragma: no cover - surfaced by assertion below
            errors.append(exc)

    threads = [
        threading.Thread(target=worker, args=("core" if i % 2 == 0 else "graphql",))
        for i in range(8)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert errors == []
    assert gh_budget.automatic_spent(NOW, resource="core") == 200
    assert gh_budget.automatic_spent(NOW, resource="graphql") == 200
    assert gh_budget.automatic_spent(NOW) == 400


def test_gh_api_charges_core_and_gh_graphql_charges_graphql(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """gh_api bills core and gh_graphql bills graphql without cross-contaminating buckets."""

    rest_raw = b"HTTP/2.0 200 OK\r\nContent-Type: application/json\r\n\r\n[]"
    gql_payload = json.dumps({"data": {"rateLimit": {"cost": 3, "remaining": 4997}}}).encode()
    gql_raw = b"HTTP/2.0 200 OK\r\nContent-Type: application/json\r\n\r\n" + gql_payload

    async def fake_run_in(_exe: str, args: Sequence[str], **_kwargs: Any) -> gh._Completed:  # pyright: ignore[reportPrivateUsage]
        raw = gql_raw if "graphql" in args else rest_raw
        return gh._Completed(0, raw, b"")  # pyright: ignore[reportPrivateUsage]

    monkeypatch.setattr(gh, "gh_executable", lambda: "/usr/bin/gh")
    monkeypatch.setattr(gh, "_run_in", fake_run_in)

    async def scenario() -> None:
        await gh.gh_api("repos/octo/demo/issues", now=NOW)
        await gh.gh_graphql(
            "query CostCheck { rateLimit { cost remaining } }",
            {},
            now=NOW,
        )

    asyncio.run(scenario())
    assert gh_budget.automatic_spent(NOW, resource="core") == 1
    assert gh_budget.automatic_spent(NOW, resource="graphql") == 3


# ── 2. Prefetch _refund() on zero-point / 304 / offline runs ─────────────────


class _MiniPulls:
    def __init__(self, home: Path) -> None:
        self.home, self.slug, self.source = home, "demo", SOURCE_URL
        self.published = ListedRepository(home, "demo", "octo", "demo")
        self.held: dict[int, ServedPull] = {}

    async def companion(self, number: int) -> ServedPull:
        return self.held.setdefault(
            number,
            ServedPull(
                published=self.published,
                number=number,
                fetched_at=_stamp(NOW - timedelta(hours=3)),
            ),
        )


class _MiniHost:
    def __init__(self, home: Path, *, record_cost: dict[int, int]) -> None:
        self.pulls = _MiniPulls(home)
        self.coordinator = RefreshCoordinator()
        self.store_turn = None
        self.record_cost = record_cost
        self.started_records: list[int] = []

    def job_key(self, number: int) -> str:
        return f"store:pull/{number}"

    def running(self, number: int) -> bool:
        return self.coordinator.running(self.job_key(number))

    def start_background(self, number: int) -> str:
        async def work() -> None:
            self.started_records.append(number)
            cost = self.record_cost.get(number, 0)
            if cost:
                gh_budget.spent(cost, now=pulls.utc_now(), resource="core")
            held = await self.pulls.companion(number)
            held.last = PullRefreshOutcome(
                outcome="succeeded", message=None, reset_at=None, at=_stamp(pulls.utc_now())
            )

        return self.coordinator.start(self.job_key(number), work, network=False)


def test_zero_point_304_and_offline_prefetch_refunds_record_and_file_caps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """304/cached-only/offline runs spend zero GitHub points and refund prefetch cap slots."""

    host = _MiniHost(tmp_path, record_cost={1: 0, 2: 1})
    monkeypatch.setattr(pulls, "utc_now", lambda: NOW)
    monkeypatch.setattr(pull_prefetch, "_repository_hold", lambda *_: False)
    monkeypatch.setattr(
        pull_prefetch,
        "read_catalog",
        lambda *_: SimpleNamespace(epoch="e", revision=1, fetched_at=_stamp(NOW)),
    )
    monkeypatch.setattr(
        pull_route,
        "record_and_freshness",
        lambda _served, _n: (
            SimpleNamespace(fetched_at=_stamp(NOW - timedelta(hours=1)), unavailable={}),
            RecordFreshness(
                "changed",
                _stamp(NOW - timedelta(hours=1)),
                "fetch",
                False,
                False,
                _stamp(NOW),
            ),
        ),
    )

    from metabrowser.builtin_plugins.github import pull_files_route

    file_cost = {10: 0, 11: 1}
    started_files: list[int] = []

    def files_view(_app: object, number: int) -> Any:
        return SimpleNamespace(
            number=number,
            repository=host.pulls.published,
            coordinator=host.coordinator,
            refreshing=host.coordinator.running(f"files/{number}"),
        )

    def start_files_refresh(
        _view: Any, ask: Any, *, wanted: bool, local: Any, background: bool, fallback: Any
    ) -> str:
        async def work() -> None:
            started_files.append(ask.number)
            cost = file_cost.get(ask.number, 0)
            if cost:
                gh_budget.spent(cost, now=pulls.utc_now(), resource="core")

        return host.coordinator.start(f"files/{ask.number}", work, network=False)

    monkeypatch.setattr(pull_files_route, "files_view", files_view)
    monkeypatch.setattr(pull_files_route, "start_files_refresh", start_files_refresh)
    monkeypatch.setattr(pull_files_route, "files_job_key", lambda _repo, n: f"files/{n}")
    monkeypatch.setattr(pull_files_route, "files_refresh_wanted", lambda _v, _a, _p: (True, None))
    monkeypatch.setattr(
        pull_list,
        "read_files_refresh",
        lambda _h, _s, _n: SimpleNamespace(outcome="succeeded", at=_stamp(NOW)),
    )

    async def run_online() -> dict[str, Any]:
        # Number 1 and file 10 spend 0 points (simulating 304 Not Modified) -> refunded.
        await request_prefetch(None, host, PrefetchRequest(records=(1,), files=(10,)))  # pyright: ignore[reportArgumentType]
        await host.coordinator.drain(timeout_s=10)
        after_free: dict[str, Any] = dict(await prefetch_envelope(host))  # pyright: ignore[reportArgumentType]
        assert after_free["records"]["scan_used"] == 0
        assert after_free["records"]["hour_used"] == 0
        assert after_free["files"]["hour_used"] == 0

        # Number 2 and file 11 spend 1 point each -> counted.
        await request_prefetch(None, host, PrefetchRequest(records=(2,), files=(11,)))  # pyright: ignore[reportArgumentType]
        await host.coordinator.drain(timeout_s=10)
        return dict(await prefetch_envelope(host))  # pyright: ignore[reportArgumentType]

    after_paid = asyncio.run(run_online())
    assert host.started_records == [1, 2]
    assert started_files == [10, 11]
    assert after_paid["records"]["scan_used"] == 1
    assert after_paid["records"]["hour_used"] == 1
    assert after_paid["files"]["hour_used"] == 1

    # Offline connectivity defers before touching GitHub and never burns caps.
    coord = ConnectivityCoordinator()
    coord.record_failure(GITHUB_API_HOST, "network_unreachable")
    coord.record_failure(GITHUB_API_HOST, "network_unreachable")
    with bind_connectivity(coord):

        async def run_offline() -> dict[str, Any]:
            await request_prefetch(None, host, PrefetchRequest(records=(3,), files=(12,)))  # pyright: ignore[reportArgumentType]
            await host.coordinator.drain(timeout_s=10)
            return dict(await prefetch_envelope(host))  # pyright: ignore[reportArgumentType]

        after_offline = asyncio.run(run_offline())
    assert host.started_records == [1, 2]
    assert started_files == [10, 11]
    assert after_offline["records"]["scan_used"] == 1
    assert after_offline["records"]["hour_used"] == 1
    assert after_offline["files"]["hour_used"] == 1


# ── 3. Priority NetworkSlots & Git vs. API slot isolation ────────────────────


def test_network_slots_orders_interactive_ahead_of_prefetch_and_background() -> None:
    """Interactive visible clicks overtake queued prefetch and background jobs cleanly."""

    async def scenario() -> tuple[list[str], list[str], list[str]]:
        slots = NetworkSlots(1)

        async def run_batch(
            items: Sequence[tuple[str, gh_lanes.Lane | None, bool]],
        ) -> list[str]:
            order: list[str] = []
            await slots.acquire()

            async def waiter(
                label: str, *, lane: gh_lanes.Lane | None = None, selected: bool = False
            ) -> None:
                if lane is not None:
                    with gh_lanes.serving(lane):
                        await slots.acquire(selected=selected)
                else:
                    await slots.acquire(selected=selected)
                try:
                    order.append(label)
                finally:
                    slots.release()

            tasks = [
                asyncio.create_task(waiter(label, lane=lane, selected=selected))
                for label, lane, selected in items
            ]
            await asyncio.sleep(0)
            await asyncio.sleep(0)
            slots.release()
            await asyncio.gather(*tasks)
            return order

        lane_order = await run_batch(
            [
                ("background", "background", False),
                ("prefetch", "prefetch", False),
                ("visible", "visible", False),
            ]
        )
        top_order = await run_batch(
            [
                ("attended", "attended", False),
                ("visible", "visible", False),
                ("selected", None, True),
            ]
        )
        # Anti-starvation: after MAX_FIRST_IN_A_ROW consecutive high-priority grants,
        # a queued lower-priority waiter is promoted so it cannot starve indefinitely.
        starvation_items: list[tuple[str, gh_lanes.Lane | None, bool]] = [
            ("low", "background", False),
            *((f"high-{i}", "visible", False) for i in range(MAX_FIRST_IN_A_ROW + 2)),
        ]
        starvation_order = await run_batch(starvation_items)
        return lane_order, top_order, starvation_order

    lane_order, top_order, starvation_order = asyncio.run(scenario())
    assert lane_order == ["visible", "prefetch", "background"]
    assert top_order == ["selected", "visible", "attended"]
    assert starvation_order.index("low") == MAX_FIRST_IN_A_ROW


def test_saturated_git_transfer_slots_never_block_interactive_api_slots_or_pull_cores() -> None:
    """Holding every Git transfer slot leaves interactive API slots and pull_cores unblocked."""

    async def scenario() -> None:
        coordinator = RefreshCoordinator()
        release_git = asyncio.Event()
        entered = [asyncio.Event() for _ in range(MAX_CONCURRENT_GIT_TRANSFERS)]

        async def hold_git(index: int) -> None:
            async with coordinator.git_slot():
                entered[index].set()
                await release_git.wait()

        holders = [asyncio.create_task(hold_git(i)) for i in range(MAX_CONCURRENT_GIT_TRANSFERS)]
        for event in entered:
            await asyncio.wait_for(event.wait(), timeout=5)

        assert coordinator.slot().locked(kind="git")
        assert not coordinator.slot().locked(kind="api")

        # Interactive API slot acquires immediately while Git slots are saturated.
        acquired_api = False
        with gh_lanes.serving("visible"):
            async with asyncio.timeout(1.0):
                async with coordinator.slot():
                    acquired_api = True
        assert acquired_api

        # Conversely, saturating API slots locks the API pool (what pull_cores.busy checks).
        api_release = asyncio.Event()
        api_entered = [asyncio.Event() for _ in range(mirror_refresh.MAX_CONCURRENT_REFRESHES)]

        async def hold_api(index: int) -> None:
            async with coordinator.slot():
                api_entered[index].set()
                await api_release.wait()

        api_holders = [
            asyncio.create_task(hold_api(i)) for i in range(mirror_refresh.MAX_CONCURRENT_REFRESHES)
        ]
        for event in api_entered:
            await asyncio.wait_for(event.wait(), timeout=5)
        assert coordinator.slot().locked(kind="api")

        api_release.set()
        release_git.set()
        await asyncio.gather(*api_holders, *holders)
        await coordinator.aclose()

    asyncio.run(scenario())


# ── 4. R11: Single active_account() across multi-page pull_files_refresh ─────


@contextlib.asynccontextmanager
async def _free_slot() -> AsyncGenerator[object]:
    yield None


def test_r11_multipage_pull_files_refresh_checks_account_once_and_aborts_on_switch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Multi-page pull_files_refresh calls active_account() once across 4 pages, yet aborts on switch."""

    home = tmp_path / "home"
    build_empty_home(home)
    source = FixtureSource("https", CANONICAL)
    _stage_and_publish_source(home, source, opened=False)
    repository = ListedRepository(home, source.slug, "octo", "demo")
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)

    account_calls: list[str] = []
    login = "reader-one"

    async def fake_active() -> str:
        account_calls.append(login)
        return login

    def make_responder(*, switch_at: int | None = None) -> Callable[..., Any]:
        seen_pages: list[int] = []

        async def fake_api(path: str, *, etag: str | None = None, now: object = None) -> GhResponse:
            nonlocal login
            page = len(seen_pages) + 1
            seen_pages.append(page)
            assert path == files_page(TREE_PULL, page)
            if switch_at is not None and page == switch_at:
                login = "reader-two"
                monkeypatch.setenv("GH_TOKEN", "switched-token-value")
            headers: dict[str, str] = {"etag": f'"{login}-p{page}"'}
            if page < 4:
                headers["link"] = (
                    f"<https://api.github.com/repos/octo/demo/pulls/{TREE_PULL}/files"
                    f'?page={page + 1}>; rel="next"'
                )
            rows = [
                {
                    "filename": f"{login}/p{page}/{i}.py",
                    "status": "modified",
                    "additions": 1,
                    "deletions": 0,
                }
                for i in range(50 if page == 4 else 100)
            ]
            return GhResponse(200, headers, json.dumps(rows).encode())

        return fake_api

    monkeypatch.setattr(pull_files_refresh, "active_account", fake_active)
    monkeypatch.setattr(gh_lists, "gh_api", make_responder())

    listed = asyncio.run(
        pull_files_refresh.refresh_pull_files(repository, TREE_PULL, local=None, slot=_free_slot)
    )
    assert len(listed.rows) == 350 and listed.complete and listed.pages == 4
    assert account_calls == ["reader-one"], "expected single active_account() across 4 pages"

    # Now switch account mid-pagination on a fresh pull number: must detect and abort cleanly.
    account_calls.clear()
    login = "reader-one"
    monkeypatch.delenv("GH_TOKEN", raising=False)
    fresh_number = TREE_PULL + 1
    monkeypatch.setattr(
        gh_lists,
        "gh_api",
        _responder_for_number(
            fresh_number,
            monkeypatch,
            switch_at=2,
            set_login=lambda v: _set_login_box(box, v),
            get_login=lambda: box[0],
        ),
    )
    box = ["reader-one"]

    async def fake_active_box() -> str:
        account_calls.append(box[0])
        return box[0]

    monkeypatch.setattr(pull_files_refresh, "active_account", fake_active_box)
    with pytest.raises(PullDataError) as exc_info:
        asyncio.run(
            pull_files_refresh.refresh_pull_files(
                repository, fresh_number, local=None, slot=_free_slot
            )
        )
    assert exc_info.value.state == "account_changed"
    assert account_calls == ["reader-one", "reader-two"]
    saved = read_pull_files(home, source.slug, fresh_number)
    assert isinstance(saved, PullFileList)
    assert len(saved.rows) == 100
    assert {row.path.split("/")[0] for row in saved.rows} == {"reader-one"}


def _set_login_box(box: list[str], value: str) -> None:
    box[0] = value


def _responder_for_number(
    number: int,
    monkeypatch: pytest.MonkeyPatch,
    *,
    switch_at: int,
    set_login: Callable[[str], None],
    get_login: Callable[[], str],
) -> Callable[..., Any]:
    page_counter = [0]

    async def fake_api(path: str, *, etag: str | None = None, now: object = None) -> GhResponse:
        page_counter[0] += 1
        page = page_counter[0]
        assert path == files_page(number, page)
        if page == switch_at:
            set_login("reader-two")
            monkeypatch.setenv("GH_TOKEN", "switched-token-value")
        who = get_login()
        headers: dict[str, str] = {"etag": f'"{who}-p{page}"'}
        if page < 4:
            headers["link"] = (
                f"<https://api.github.com/repos/octo/demo/pulls/{number}/files"
                f'?page={page + 1}>; rel="next"'
            )
        rows = [
            {
                "filename": f"{who}/p{page}/{i}.py",
                "status": "modified",
                "additions": 1,
                "deletions": 0,
            }
            for i in range(100)
        ]
        return GhResponse(200, headers, json.dumps(rows).encode())

    return fake_api


# ── 5. R26: No state.yml churn on identical offline failures & quiet startup ──


@pytest.mark.skipif(os.name != "posix", reason="owner-only cache is POSIX-only")
def test_r26_repeated_identical_offline_failures_do_not_rewrite_state_yml_or_bust_refs_memo(
    tmp_path: Path,
) -> None:
    """Identical consecutive transport failures preserve state.yml mtime/inode and refs memo."""

    home = tmp_path / "home"
    build_empty_home(home)
    store_key = FixtureSource("https", CANONICAL).slug
    (home / "repos" / store_key).mkdir(mode=0o700, parents=True, exist_ok=True)
    state_rel = store_record(store_key, "state.yml")
    initial = RepositoryStoreState(
        default_remote_ref="refs/remotes/origin/topic",
        default_revision="a" * 40,
        last_fetch_at="2026-09-17T12:00:00Z",
        last_operation=StoreOperation(
            kind="refresh", outcome="succeeded", at="2026-09-17T12:00:00Z"
        ),
    )
    write_record_atomic(home, state_rel, initial, REPOSITORY_STORE_STATE_CONTRACT_ID)
    state_path = home / state_rel

    first_fail_at = "2026-09-17T12:01:00Z"
    record_store_update(home, store_key, StoreUpdate(RefreshOutcome.fetch_failed, first_fail_at))
    stat_after_first = state_path.stat()
    state_after_first = read_record(home, state_rel, REPOSITORY_STORE_STATE_CONTRACT_ID)
    assert isinstance(state_after_first, RepositoryStoreState)
    assert state_after_first.last_operation.outcome == "fetch_failed"
    assert state_after_first.last_operation.at == first_fail_at

    # Repeated identical consecutive transport failures do not rewrite state.yml.
    time.sleep(0.02)
    record_store_update(
        home, store_key, StoreUpdate(RefreshOutcome.fetch_failed, "2026-09-17T12:02:00Z")
    )
    record_store_update(
        home, store_key, StoreUpdate(RefreshOutcome.fetch_failed, "2026-09-17T12:03:00Z")
    )
    stat_after_repeat = state_path.stat()
    assert stat_after_repeat.st_ino == stat_after_first.st_ino
    assert stat_after_repeat.st_mtime_ns == stat_after_first.st_mtime_ns

    # source_routes._record_fetch_stamp ignores non-fetching failure stamps so GIT_ANSWERS stays hit.
    fail_record = RecordedFreshness(
        state_after_first.last_fetch_at,
        "refresh",
        "fetch_failed",
        first_fail_at,
        record_stamp=(100, 1),
    )
    ok_record = RecordedFreshness(
        "2026-09-17T12:05:00Z",
        "refresh",
        "succeeded",
        "2026-09-17T12:05:00Z",
        record_stamp=(200, 2),
    )
    assert source_routes._record_fetch_stamp(fail_record) is None  # pyright: ignore[reportPrivateUsage]
    assert source_routes._record_fetch_stamp(ok_record) == (200, 2)  # pyright: ignore[reportPrivateUsage]

    # A different outcome or recovery DOES rewrite state.yml.
    record_store_update(
        home,
        store_key,
        StoreUpdate(
            RefreshOutcome.succeeded,
            "2026-09-17T12:05:00Z",
            default_remote_ref=state_after_first.default_remote_ref,
            default_revision=state_after_first.default_revision,
        ),
    )
    state_after_ok = read_record(home, state_rel, REPOSITORY_STORE_STATE_CONTRACT_ID)
    assert isinstance(state_after_ok, RepositoryStoreState)
    assert state_after_ok.last_operation.outcome == "succeeded"
    assert state_after_ok.last_operation.at == "2026-09-17T12:05:00Z"


class _FakeMirror:
    key = "store:https://github.com/octo/demo"

    def __init__(self, *, stale_at: datetime) -> None:
        self.fetched_at = stale_at
        self.refresh_calls = 0
        self.refreshed = asyncio.Event()

    async def open_selection(
        self, *, ref: str | None, oid: str | None, keep_refs: tuple[str, ...] = ()
    ) -> Any:
        raise AssertionError("not used")

    async def open_exact_revision(self, oid: str, *, ref: str | None = None) -> Any:
        raise AssertionError("not used")

    async def refresh(self) -> RefreshResult:
        self.refresh_calls += 1
        self.fetched_at = datetime.now(UTC)
        self.refreshed.set()
        return RefreshResult("succeeded", _stamp(self.fetched_at))

    async def recorded_freshness(self) -> RecordedFreshness:
        return RecordedFreshness(
            _stamp(self.fetched_at), "refresh", "succeeded", _stamp(self.fetched_at)
        )

    async def origin_tip(self, ref: str) -> str | None:
        return None

    async def ref_tip(self, ref: str) -> str | None:
        return None

    async def ref_tips(self, refs: Sequence[str]) -> dict[str, str]:
        return {}

    async def default_ref(self) -> str | None:
        return "main"

    async def list_refs(self, kind: RefKind, *, default_ref: str | None) -> tuple[MirrorRef, ...]:
        return ()

    async def refresh_running_elsewhere(self) -> bool:
        return False

    def repository_context(self, *, revision: str, branch: str | None) -> None:
        return None

    @property
    def display(self) -> MirrorDisplay:
        return MirrorDisplay(name="demo", origin="https://github.com/octo/demo", location="/store")


def test_r26_lifespan_refresh_is_quiet_when_offline_and_wakes_on_recovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Startup skips doomed fetches when offline or manual_offline, then wakes on recovery."""

    stale_at = datetime.now(UTC) - timedelta(hours=2)
    monkeypatch.setattr(
        mirror_refresh,
        "_served_revision",
        lambda: SimpleNamespace(ref="refs/remotes/origin/topic", commit_oid="a" * 40),
    )

    async def scenario() -> None:
        # 1. Offline start: zero startup fetches, then wakes cleanly once connectivity recovers.
        coord = ConnectivityCoordinator()
        coord.record_failure("github.com", "network_unreachable")
        coord.record_failure("github.com", "network_unreachable")
        mirror = _FakeMirror(stale_at=stale_at)
        app = SimpleNamespace(state=SimpleNamespace(connectivity=coord))
        serve_mirror(mirror, serving=True)  # pyright: ignore[reportArgumentType]
        async with lifespan_refresh(app):
            await asyncio.sleep(0.05)
            assert mirror.refresh_calls == 0
            # Transition back to online: idle loop wakes and refreshes cleanly.
            coord.record_success("github.com")
            await asyncio.wait_for(mirror.refreshed.wait(), timeout=5.0)
            assert mirror.refresh_calls == 1

        # 2. manual_offline start: zero startup fetches.
        manual_coord = ConnectivityCoordinator(manual_offline=True)
        mirror2 = _FakeMirror(stale_at=stale_at)
        app2 = SimpleNamespace(state=SimpleNamespace(connectivity=manual_coord))
        serve_mirror(mirror2, serving=True)  # pyright: ignore[reportArgumentType]
        async with lifespan_refresh(app2):
            await asyncio.sleep(0.05)
            assert mirror2.refresh_calls == 0

        # 3. Online start with stale mirror runs quietly (refresh_quiet=True).
        online_coord = ConnectivityCoordinator()
        gate = asyncio.Event()
        entered = asyncio.Event()

        class _GatedMirror(_FakeMirror):
            async def refresh(self) -> RefreshResult:
                entered.set()
                await gate.wait()
                return await super().refresh()

        mirror3 = _GatedMirror(stale_at=stale_at)
        app3 = SimpleNamespace(state=SimpleNamespace(connectivity=online_coord))
        serve_mirror(mirror3, serving=True)  # pyright: ignore[reportArgumentType]
        async with lifespan_refresh(app3):
            await asyncio.wait_for(entered.wait(), timeout=5.0)
            session = mirror_refresh.mirror_session(app3)
            assert session is not None
            assert session.unpinned_fields()["refresh_quiet"] is True
            gate.set()

    try:
        asyncio.run(scenario())
    finally:
        serve_mirror(None)


# ── 6. Online-to-offline warming (statuses, stacks, stack members, labels) ───


def _make_record(number: int, *, state: str = "open") -> PullRecord:
    return PullRecord(
        schema_version=PULL_RECORD_SCHEMA,
        source=CANONICAL,
        number=number,
        fetched_at=_stamp(NOW),
        reader="gh:octo-reader",
        etags={},
        pull=PullRequest(
            number=number,
            title=f"Sample change {number}",
            body="",
            body_truncated=False,
            state=state,  # pyright: ignore[reportArgumentType]
            draft=False,
            merged=False,
            merged_by=None,
            commits=1,
            merge_commit_sha=None,
            labels=(),
            author="octocat",
            created_at=_stamp(NOW - timedelta(hours=2)),
            updated_at=_stamp(NOW - timedelta(minutes=5)),
            merged_at=None,
            closed_at=None,
            base=PullSide(ref="main", sha="a" * 40, repository="octo/demo"),
            head=PullSide(ref=f"feat-{number}", sha=f"{number:040x}", repository="octo/demo"),
            html_url=f"{CANONICAL}/pull/{number}",
        ),
        issue_comments=(),
        reviews=(),
        review_comments=(),
        comparison=None,
        truncated=Truncation(
            issue_comments=False,
            reviews=False,
            review_comments=False,
            text=False,
        ),
        unavailable={},
    )


def test_online_warming_populates_statuses_stacks_members_and_labels_and_skips_when_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Online warming populates PullStatus/Checks, stacks + members, and labels; zero work offline."""

    home = tmp_path / "home"
    build_empty_home(home)
    source = FixtureSource("https", CANONICAL)
    _stage_and_publish_source(home, source, opened=False)
    repository = ListedRepository(home, source.slug, "octo", "demo")

    # Seed two open cached records (10, 11); member 12 belongs to a visible stack and is missing.
    write_pull_record(home, source.slug, _make_record(10))
    write_pull_record(home, source.slug, _make_record(11))

    host = _MiniHost(home, record_cost={12: 1})
    host.pulls.slug = source.slug
    host.pulls.published = repository
    monkeypatch.setattr(pulls, "utc_now", lambda: NOW)
    monkeypatch.setattr(pull_prefetch, "_repository_hold", lambda *_: False)
    monkeypatch.setattr(
        pull_prefetch,
        "read_catalog",
        lambda *_: SimpleNamespace(epoch="e", revision=1, fetched_at=_stamp(NOW)),
    )
    monkeypatch.setattr(
        pull_route,
        "record_and_freshness",
        lambda _served, n: (
            (None, None)
            if n == 12
            else (
                SimpleNamespace(fetched_at=_stamp(NOW), unavailable={}),
                RecordFreshness("current", _stamp(NOW), "catalog", False, False),
            )
        ),
    )

    warmed_statuses: list[int] = []
    stacks_calls: list[int] = []
    labels_calls: list[int] = []

    async def fake_keep_pull_status(
        _published: Any,
        _owner: str,
        _repo: str,
        number: int,
        *,
        reader: str | None = None,
        now: Callable[[], datetime] = pulls.utc_now,
        slot: Any = None,
    ) -> object:
        assert slot is host.coordinator.slot()
        warmed_statuses.append(number)
        gh_budget.spent(1, now=now(), resource="graphql")
        return SimpleNamespace(number=number)

    async def fake_refresh_stacks(repo: Any, *, slot: Any = None, retry: bool = False) -> None:
        stacks_calls.append(1)
        gh_budget.spent(1, now=pulls.utc_now(), resource="core")

    async def fake_refresh_labels(repo: Any, *, slot: Any = None, retry: bool = False) -> None:
        labels_calls.append(1)
        gh_budget.spent(1, now=pulls.utc_now(), resource="core")

    stack_cache = StackCache(
        source=CANONICAL,
        snapshot=StackSnapshot(
            source=CANONICAL,
            reader="gh:octo-reader",
            fetched_at=_stamp(NOW),
            complete=True,
            pages=(
                StackPage(
                    etag=None,
                    has_next=False,
                    stacks=(
                        NativeStack(
                            number=10,
                            base_ref="main",
                            open=True,
                            pulls=(10, 12),
                        ),
                    ),
                ),
            ),
        ),
        last_refresh=PullRefreshStamp(outcome="succeeded", at=_stamp(NOW), reader="gh:octo-reader"),
    )
    monkeypatch.setattr(pull_status_read, "keep_pull_status", fake_keep_pull_status)
    monkeypatch.setattr(pull_stacks, "refresh_wanted", lambda _r, retry=False: True)
    monkeypatch.setattr(pull_stacks, "refresh_stacks", fake_refresh_stacks)
    monkeypatch.setattr(pull_stacks, "read_stacks", lambda _repo: stack_cache)
    monkeypatch.setattr(pull_labels, "refresh_wanted", lambda _r, retry=False: True)
    monkeypatch.setattr(pull_labels, "refresh_labels", fake_refresh_labels)

    lane = lane_of(host.pulls)  # pyright: ignore[reportArgumentType]

    host_any: Any = host

    # 1. Offline, manual_offline, and constrained states skip warming completely.
    offline_coord = ConnectivityCoordinator()
    offline_coord.record_failure(GITHUB_API_HOST, "network_unreachable")
    offline_coord.record_failure(GITHUB_API_HOST, "network_unreachable")
    with bind_connectivity(offline_coord):
        assert (
            asyncio.run(warm_offline_caches(None, host_any, lane, record_numbers=(10, 11)))
            == WarmSummary()
        )

    manual_coord = ConnectivityCoordinator(manual_offline=True)
    with bind_connectivity(manual_coord):
        assert (
            asyncio.run(warm_offline_caches(None, host_any, lane, record_numbers=(10, 11)))
            == WarmSummary()
        )

    constrained_coord = ConnectivityCoordinator()
    constrained_coord.apply_hint(constrained=True)
    with bind_connectivity(constrained_coord):
        assert (
            asyncio.run(warm_offline_caches(None, host_any, lane, record_numbers=(10, 11)))
            == WarmSummary()
        )

    assert warmed_statuses == [] and stacks_calls == [] and labels_calls == []
    assert host.started_records == []

    # 2. Online with budget headroom warms statuses (GraphQL), stacks + missing member 12, and labels (REST core).
    online_coord = ConnectivityCoordinator()
    with bind_connectivity(online_coord):
        summary = asyncio.run(warm_offline_caches(None, host_any, lane, record_numbers=(10, 11)))

    assert summary == WarmSummary(
        statuses=(10, 11),
        stack_members=(12,),
        stacks_refreshed=True,
        labels_refreshed=True,
    )
    assert warmed_statuses == [10, 11]
    assert stacks_calls == [1]
    assert labels_calls == [1]
    assert host.started_records == [12]
    # GraphQL status warming billed graphql; stacks + member record + labels billed core.
    assert gh_budget.speculative_spent(NOW, resource="graphql") == 2
    assert gh_budget.speculative_spent(NOW, resource="core") == 3

    # 3. Cooperative yield when foreground prefetch work is queued and clean cancellation.
    lane.queue.append(pull_prefetch.Item("record", 99))
    with bind_connectivity(online_coord):
        assert (
            asyncio.run(warm_offline_caches(None, host_any, lane, record_numbers=(10,)))
            == WarmSummary()
        )
    lane.queue.clear()

    entered_status = asyncio.Event()
    block_status = asyncio.Event()

    async def slow_status(*_args: Any, **_kwargs: Any) -> object:
        entered_status.set()
        await block_status.wait()
        return None

    monkeypatch.setattr(pull_status_read, "keep_pull_status", slow_status)

    async def cancel_warming() -> None:
        with bind_connectivity(online_coord):
            task = asyncio.create_task(
                warm_offline_caches(None, host_any, lane, record_numbers=(10,))
            )
            await asyncio.wait_for(entered_status.wait(), timeout=5.0)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

    asyncio.run(cancel_warming())


# ── 7. Review A regressions (A1, A2, A5, A6, A8, A14) ────────────────────────


def test_a1_prefetch_items_queued_during_warming_are_drained_not_dropped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Items arriving via request_prefetch while warm_offline_caches runs must execute."""

    home = tmp_path / "home"
    build_empty_home(home)
    source = FixtureSource("https", CANONICAL)
    _stage_and_publish_source(home, source, opened=False)
    repository = ListedRepository(home, source.slug, "octo", "demo")
    write_pull_record(home, source.slug, _make_record(10))

    host = _MiniHost(home, record_cost={10: 0, 42: 1})
    host.pulls.slug = source.slug
    host.pulls.published = repository
    monkeypatch.setattr(pulls, "utc_now", lambda: NOW)
    monkeypatch.setattr(pull_prefetch, "_repository_hold", lambda *_: False)
    monkeypatch.setattr(pull_prefetch, "_should_auto_warm", lambda _app, _ask: True)
    monkeypatch.setattr(
        pull_prefetch,
        "read_catalog",
        lambda *_: SimpleNamespace(epoch="e", revision=1, fetched_at=_stamp(NOW)),
    )
    monkeypatch.setattr(
        pull_route,
        "record_and_freshness",
        lambda _served, n: (
            (None, None)
            if n == 42
            else (
                SimpleNamespace(fetched_at=_stamp(NOW), unavailable={}),
                RecordFreshness("current", _stamp(NOW), "catalog", False, False),
            )
        ),
    )

    in_warming = asyncio.Event()
    release_warming = asyncio.Event()

    async def gated_keep_pull_status(*_args: Any, **_kwargs: Any) -> object:
        in_warming.set()
        await release_warming.wait()
        return SimpleNamespace(number=10)

    monkeypatch.setattr(pull_status_read, "keep_pull_status", gated_keep_pull_status)
    monkeypatch.setattr(pull_stacks, "refresh_wanted", lambda _r, retry=False: False)
    monkeypatch.setattr(pull_stacks, "read_stacks", lambda _repo: None)
    monkeypatch.setattr(pull_labels, "refresh_wanted", lambda _r, retry=False: False)

    host_any: Any = host
    app_stub = object()

    async def scenario() -> str:
        with bind_connectivity(ConnectivityCoordinator()):
            started, _reason, _queued = await request_prefetch(
                app_stub, host_any, PrefetchRequest(records=(10,))
            )
            assert started == "started"
            await asyncio.wait_for(in_warming.wait(), timeout=5.0)

            # New ask arrives while warm_offline_caches is actively running and joins the lane.
            joined, _reason2, queued2 = await request_prefetch(
                app_stub, host_any, PrefetchRequest(records=(42,))
            )
            assert joined == "joined"
            assert queued2 == 1

            release_warming.set()
            await host.coordinator.drain(timeout_s=5.0)
            return joined

    assert asyncio.run(scenario()) == "joined"
    assert 42 in host.started_records
    assert lane_of(host.pulls).queue == [] or len(lane_of(host.pulls).queue) == 0  # pyright: ignore[reportArgumentType]


def test_a2_network_slots_multi_tier_anti_starvation_never_inverts_or_starves_middle_tiers() -> (
    None
):
    """3-tier and 5-tier bursts preserve priority order across middle tiers without starvation."""

    async def run_batch(
        items: Sequence[tuple[str, gh_lanes.Lane | None, bool]],
    ) -> list[str]:
        slots = NetworkSlots(1)
        order: list[str] = []
        await slots.acquire()

        async def waiter(
            label: str, *, lane: gh_lanes.Lane | None = None, selected: bool = False
        ) -> None:
            if lane is not None:
                with gh_lanes.serving(lane):
                    await slots.acquire(selected=selected)
            else:
                await slots.acquire(selected=selected)
            try:
                order.append(label)
            finally:
                slots.release()

        tasks = [
            asyncio.create_task(waiter(label, lane=lane, selected=selected))
            for label, lane, selected in items
        ]
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        slots.release()
        await asyncio.gather(*tasks)
        return order

    # 3-tier burst: attended MUST run before background (no priority inversion via active[-1]).
    three_tier = asyncio.run(
        run_batch(
            [
                *((f"sel-{i}", None, True) for i in range(6)),
                *((f"att-{i}", "attended", False) for i in range(2)),
                *((f"bg-{i}", "background", False) for i in range(2)),
            ]
        )
    )
    assert three_tier == [
        "sel-0",
        "sel-1",
        "att-0",
        "sel-2",
        "sel-3",
        "bg-0",
        "sel-4",
        "sel-5",
        "att-1",
        "bg-1",
    ]

    # 5-tier single waiter per tier: strict priority order with no middle-tier inversion.
    five_single = asyncio.run(
        run_batch(
            [
                ("bg", "background", False),
                ("pref", "prefetch", False),
                ("att", "attended", False),
                ("int", "visible", False),
                ("sel", None, True),
            ]
        )
    )
    assert five_single == ["sel", "int", "att", "pref", "bg"]

    # 5-tier burst: anti-starvation advances through all lower tiers in priority order
    # (interactive -> attended -> prefetch -> background) without starving any tier.
    five_burst = asyncio.run(
        run_batch(
            [
                *((f"sel-{i}", None, True) for i in range(10)),
                ("int-0", "visible", False),
                ("int-1", "visible", False),
                ("att-0", "attended", False),
                ("pref-0", "prefetch", False),
                ("bg-0", "background", False),
            ]
        )
    )
    lower_only = [name for name in five_burst if not name.startswith("sel-")]
    assert lower_only == ["int-0", "att-0", "pref-0", "bg-0", "int-1"]
    assert five_burst.index("int-0") == MAX_FIRST_IN_A_ROW


def test_a5_graphql_periodic_scan_schedulers_use_graphql_ceiling() -> None:
    """pull_status_scan, pull_list_route, and issue_list_route throttle on graphql, not core."""

    from metabrowser.builtin_plugins.github import (
        issue_list_route,
        pull_list_route,
        pull_status_scan,
    )
    from metabrowser.builtin_plugins.github.pull_status_scan import ScanStamp

    past_window = _stamp(NOW - timedelta(seconds=120))
    status_stamp = ScanStamp(
        outcome="succeeded",
        at=past_window,
        started_at=past_window,
        trigger="periodic",
        pages=1,
        rows=1,
        cost=1,
        unknown=0,
        walked_at=past_window,
        next_at=past_window,
    )
    list_stamp = PullRefreshStamp(outcome="succeeded", at=past_window)

    # Exhausting REST core MUST NOT throttle GraphQL periodic scans.
    gh_budget.spent(gh_budget.AUTOMATIC_CORE_PER_HOUR, now=NOW, resource="core")
    assert pull_status_scan.scan_due(status_stamp, now=NOW) == "periodic"
    assert pull_list_route.scan_is_due(list_stamp, None, now=NOW) is True
    assert issue_list_route.scan_is_due(list_stamp, None, now=NOW) is True

    # Exhausting GraphQL MUST throttle all three periodic scans.
    gh_budget.forget()
    gh_budget.spent(gh_budget.AUTOMATIC_GRAPHQL_PER_HOUR, now=NOW, resource="graphql")
    assert pull_status_scan.scan_due(status_stamp, now=NOW) is None
    assert pull_list_route.scan_is_due(list_stamp, None, now=NOW) is False
    assert issue_list_route.scan_is_due(list_stamp, None, now=NOW) is False


def test_a6_checkout_git_transfers_use_git_slots_and_wire_max_concurrent_git_transfers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RefreshCoordinator defaults git_limit to MAX_CONCURRENT_GIT_TRANSFERS, and checkout
    Git transfers hold git slots without locking API slots."""

    from metabrowser import checkout_store
    from metabrowser.builtin_plugins.github import checkout as gh_checkout

    # RefreshCoordinator wires MAX_CONCURRENT_GIT_TRANSFERS independently of API limit.
    coord_asym = RefreshCoordinator(limit=1)
    assert coord_asym.slot().available(kind="api") == 1
    assert coord_asym.slot().available(kind="git") == MAX_CONCURRENT_GIT_TRANSFERS

    # CheckoutStore._acquire uses git_slot() so API slots remain completely free.
    async def scenario() -> None:
        coordinator = RefreshCoordinator(limit=1, git_limit=1)
        entered = asyncio.Event()
        release = asyncio.Event()
        observed_api_locked: list[bool] = []
        observed_git_locked: list[bool] = []

        async def fake_acquire(*_args: Any, **_kwargs: Any) -> Any:
            observed_api_locked.append(coordinator.slot().locked(kind="api"))
            observed_git_locked.append(coordinator.slot().locked(kind="git"))
            entered.set()
            await release.wait()
            raise checkout_store.CheckoutStoreError("fetch_failed", "stopped")

        monkeypatch.setattr(checkout_store, "acquire_checkout_store", fake_acquire)
        store = checkout_store.CheckoutStore(
            tmp_path, coordinator, serving=True, connectivity=ConnectivityCoordinator()
        )
        source = SimpleNamespace(normalized="https://github.com/octo/demo")
        task = asyncio.create_task(store._acquire(source, tmp_path / "home"))  # pyright: ignore[reportPrivateUsage, reportArgumentType]
        await asyncio.wait_for(entered.wait(), timeout=5.0)
        assert not coordinator.slot().locked(kind="api")
        assert coordinator.slot().locked(kind="git")
        release.set()
        await task
        assert observed_api_locked == [False]
        assert observed_git_locked == [True]

        # Checkout _prepare_foreground passes selected_git_slot as slot_factory so local
        # comparison work stays slot-free and network fetches acquire git slots without API slots.
        prep_entered = asyncio.Event()
        prep_release = asyncio.Event()
        prep_pre_git_locked: list[bool] = []
        prep_api_locked: list[bool] = []
        prep_git_locked: list[bool] = []

        async def fake_prepare(*_args: Any, slot_factory: Any = None, **_kwargs: Any) -> Any:
            assert slot_factory is not None
            prep_pre_git_locked.append(coordinator.slot().locked(kind="git"))
            async with slot_factory():
                prep_api_locked.append(coordinator.slot().locked(kind="api"))
                prep_git_locked.append(coordinator.slot().locked(kind="git"))
                prep_entered.set()
                await prep_release.wait()
            return None

        monkeypatch.setattr(pulls, "prepare_pull_comparison", fake_prepare)
        from metabrowser.builtin_plugins.github import served_pull

        fake_record = SimpleNamespace(comparison=None)
        monkeypatch.setattr(served_pull, "cached_comparison_record", lambda *_a: fake_record)
        fake_published = SimpleNamespace(home=tmp_path, slug="demo")
        fake_state = SimpleNamespace(
            pulls=SimpleNamespace(published=fake_published, observed_reader="gh:octo")
        )
        fake_companion = SimpleNamespace(number=7)
        prep_task = asyncio.create_task(
            gh_checkout._prepare_foreground(  # pyright: ignore[reportPrivateUsage]
                coordinator,
                fake_state,  # pyright: ignore[reportArgumentType]
                SimpleNamespace(),  # pyright: ignore[reportArgumentType]
                fake_companion,  # pyright: ignore[reportArgumentType]
            )
        )
        await asyncio.wait_for(prep_entered.wait(), timeout=5.0)
        assert not coordinator.slot().locked(kind="api")
        assert coordinator.slot().locked(kind="git")
        prep_release.set()
        await prep_task
        assert prep_pre_git_locked == [False]
        assert prep_api_locked == [False]
        assert prep_git_locked == [True]
        await coordinator.aclose()

    asyncio.run(scenario())


def test_a8_empty_prefetch_ask_starts_warming_when_due_and_does_not_spin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An empty prefetch ask on a resident server still warms due statuses/stacks/labels once."""

    home = tmp_path / "home"
    build_empty_home(home)
    source = FixtureSource("https", CANONICAL)
    _stage_and_publish_source(home, source, opened=False)
    repository = ListedRepository(home, source.slug, "octo", "demo")
    write_pull_record(home, source.slug, _make_record(10))

    host = _MiniHost(home, record_cost={})
    host.pulls.slug = source.slug
    host.pulls.published = repository
    lane = lane_of(host.pulls)  # pyright: ignore[reportArgumentType]
    lane.warm_candidates = (10,)

    now = NOW
    monkeypatch.setattr(pulls, "utc_now", lambda: now)
    monkeypatch.setattr(pull_prefetch, "_repository_hold", lambda *_: False)
    monkeypatch.setattr(pull_prefetch, "_should_auto_warm", lambda _app, _ask: True)

    warmed_statuses: list[int] = []
    stacks_calls: list[int] = []
    labels_calls: list[int] = []
    stacks_due = True
    labels_due = True

    async def fake_keep_pull_status(*_args: Any, **_kwargs: Any) -> object:
        warmed_statuses.append(_args[3])
        return SimpleNamespace(number=_args[3])

    async def fake_refresh_stacks(*_args: Any, **_kwargs: Any) -> None:
        nonlocal stacks_due
        stacks_calls.append(1)
        stacks_due = False

    async def fake_refresh_labels(*_args: Any, **_kwargs: Any) -> None:
        nonlocal labels_due
        labels_calls.append(1)
        labels_due = False

    monkeypatch.setattr(pull_status_read, "keep_pull_status", fake_keep_pull_status)
    monkeypatch.setattr(pull_stacks, "refresh_wanted", lambda _r, retry=False: stacks_due)
    monkeypatch.setattr(pull_stacks, "refresh_stacks", fake_refresh_stacks)
    monkeypatch.setattr(pull_stacks, "read_stacks", lambda _repo: None)
    monkeypatch.setattr(pull_labels, "refresh_wanted", lambda _r, retry=False: labels_due)
    monkeypatch.setattr(pull_labels, "refresh_labels", fake_refresh_labels)

    host_any: Any = host
    app_stub = object()

    async def scenario() -> tuple[str, str]:
        with bind_connectivity(ConnectivityCoordinator()):
            first, reason1, queued1 = await request_prefetch(app_stub, host_any, PrefetchRequest())
            assert (reason1, queued1) == (None, 0)
            await host.coordinator.drain(timeout_s=5.0)
            # Immediate repeat empty ask within FRESHNESS_WINDOW_S must NOT spin.
            second, reason2, queued2 = await request_prefetch(app_stub, host_any, PrefetchRequest())
            assert (reason2, queued2) == (None, 0)
            return first, second

    first_start, second_start = asyncio.run(scenario())
    assert first_start == "started"
    assert second_start == "not_due"
    assert warmed_statuses == [10]
    assert stacks_calls == [1]
    assert labels_calls == [1]


def test_a14_keep_pull_status_holds_api_slot_only_around_graphql(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """keep_pull_status(..., slot=...) never holds the API slot across SQLite reads/writes."""

    home = tmp_path / "home"
    build_empty_home(home)
    source = FixtureSource("https", CANONICAL)
    _stage_and_publish_source(home, source, opened=False)
    repository = ListedRepository(home, source.slug, "octo", "demo")

    slots = NetworkSlots(1)
    slot_states: dict[str, bool] = {}

    from metabrowser.builtin_plugins.github import pull_status_store

    orig_known = pull_status_read.known_repository_id
    orig_keep = pull_status_read._keep  # pyright: ignore[reportPrivateUsage]
    orig_write_outcome = pull_status_store.write_status_outcome

    def spy_known(repo: ListedRepository) -> str | None:
        slot_states["known_repository_id"] = slots.locked(kind="api")
        return orig_known(repo)

    def spy_keep(repo: ListedRepository, read: Any) -> bool:
        slot_states["keep"] = slots.locked(kind="api")
        return orig_keep(repo, read)

    def spy_outcome(*args: Any, **kwargs: Any) -> Any:
        slot_states["outcome"] = slots.locked(kind="api")
        return orig_write_outcome(*args, **kwargs)

    async def fake_ask(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        slot_states["graphql"] = slots.locked(kind="api")
        return {
            "viewer": {"login": "octo-reader"},
            "repository": {
                "id": "R_1",
                "nameWithOwner": "octo/demo",
                "pull": {
                    "number": 10,
                    "headRefOid": "a" * 40,
                    "baseRefName": "main",
                    "baseRefOid": "b" * 40,
                    "isDraft": False,
                    "mergeable": "MERGEABLE",
                    "mergeStateStatus": "CLEAN",
                    "reviewDecision": None,
                    "isInMergeQueue": False,
                    "mergeQueueEntry": None,
                    "autoMergeRequest": None,
                    "rollupState": None,
                    "statusCheckRollup": None,
                },
            },
        }

    monkeypatch.setattr(pull_status_read, "known_repository_id", spy_known)
    monkeypatch.setattr(pull_status_read, "_keep", spy_keep)
    monkeypatch.setattr(pull_status_read, "write_status_outcome", spy_outcome)
    monkeypatch.setattr(pull_status_read, "_ask", fake_ask)

    result = asyncio.run(
        pull_status_read.keep_pull_status(
            repository,
            "octo",
            "demo",
            10,
            reader="gh:octo-reader",
            now=lambda: NOW,
            slot=slots,
        )
    )
    assert result is not None
    assert slot_states == {
        "known_repository_id": False,
        "graphql": True,
        "keep": False,
        "outcome": False,
    }
    assert not slots.locked(kind="api")
