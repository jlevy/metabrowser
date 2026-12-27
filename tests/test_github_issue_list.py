"""Unit, SQLite, probe, and HTTP route tests for GitHub Issues catalog and shared ``catalog_query``."""

from __future__ import annotations

import asyncio
import contextlib
import os
import sqlite3
import stat
import time
from collections.abc import Generator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from metabrowser import paths_safe, sqlite_access
from metabrowser.builtin_plugins.github import (
    catalog_query,
    issue_catalog,
    issue_list_refresh,
    pull_catalog,
    pull_list,
    pull_list_probe,
)
from metabrowser.builtin_plugins.github.catalog_query import (
    CatalogFilterQuery,
    CatalogQueryError,
    CatalogQueryResult,
    StaleCursorError,
    decode_cursor,
    parse_catalog_query,
    query_issues_catalog,
    query_pulls_catalog,
)
from metabrowser.builtin_plugins.github.gh import GhResponse
from metabrowser.builtin_plugins.github.gh_lists import PullDataError
from metabrowser.builtin_plugins.github.issue_catalog import (
    IssueCatalogState,
    issue_catalog_row,
    issue_catalog_search,
    publish_issue_page,
    read_issue_catalog,
)
from metabrowser.builtin_plugins.github.issue_list import (
    IssueSummary,
    project_issue_list_row,
    read_issue_list_refresh,
)
from metabrowser.builtin_plugins.github.issue_list_refresh import refresh_issue_list
from metabrowser.builtin_plugins.github.issue_list_route import ISSUES_ROUTE
from metabrowser.builtin_plugins.github.pull_catalog import read_catalog
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_list_probe import ListProbe
from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL
from metabrowser.cache.paths import source_pulls_directory
from metabrowser.server import app
from metabrowser.source import reset_source_session
from tests.cache_home_fixture import (  # pyright: ignore[reportPrivateUsage]
    FixtureSource,
    _stage_and_publish_source,
    build_empty_home,
)
from tests.github_pull_fixture import (
    CANONICAL,
    FETCHED_AT,
    READER,
    Origin,
    account,
    clone_checkout,
    default_issue_items,
    head_item,
    install_fake_gh,
    issue_catalog_entries,
    issue_item,
    logged_gh_calls,
    make_v8_catalog,
    repo_metadata_entries,
    seed_catalog,
    seed_issue_catalog,
)

SOURCE = FixtureSource("https", CANONICAL)
STAMP = FETCHED_AT.isoformat().replace("+00:00", "Z")


def _fingerprint(directory: Path) -> set[tuple[str, int, bytes, int]]:
    return {
        (
            path.relative_to(directory).as_posix(),
            stat.S_IMODE(path.stat().st_mode),
            path.read_bytes(),
            path.stat().st_mtime_ns,
        )
        for path in directory.rglob("*")
        if path.is_file()
    }


def _catalog_path(repository: ListedRepository) -> Path:
    return repository.home / pull_catalog._relative(repository.slug)  # pyright: ignore[reportPrivateUsage]


@contextlib.contextmanager
def _serving(root: Path) -> Generator[TestClient]:
    previous = paths_safe.ROOT_DIR
    reset_source_session()
    paths_safe._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]
    try:
        with TestClient(app) as client:
            yield client
    finally:
        reset_source_session()
        paths_safe._set_root_dir(previous)  # pyright: ignore[reportPrivateUsage]


def _gh(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    api: dict[str, Any],
    *,
    login: str = READER,
) -> None:
    answers = {"auth": account(login), "api": api, "api_failure": None}
    for key, value in install_fake_gh(tmp_path, answers).items():
        monkeypatch.setenv(key, value)


def _wait_for_issues_settle(client: TestClient, *, timeout_s: float = 15.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while True:
        response = client.get(f"{ISSUES_ROUTE}?state=all&limit=0")
        assert response.status_code == 200
        body = response.json()
        if not body["refreshing"]:
            return body
        assert time.monotonic() < deadline, "issues-refresh job did not settle in time"
        time.sleep(0.02)


@pytest.fixture
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ListedRepository:
    home = tmp_path / "home"
    build_empty_home(home)
    _stage_and_publish_source(home, SOURCE, opened=False)
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    return ListedRepository(home, SOURCE.slug, "octo", "demo")


# ── Row projection, decoupled checkpoint, FTS5 integrity, Quick Search ────────


def test_issue_row_projection_matches_issue_summary_and_detects_graphql_bots() -> None:
    raw = default_issue_items()[1]  # github-actions with __typename="Bot" and no [bot] suffix
    row, cut = issue_list_refresh._row(raw)  # pyright: ignore[reportPrivateUsage]
    assert cut is False
    assert row.author == "github-actions"
    assert row.author_is_bot is True
    projected = project_issue_list_row(row)
    validated = IssueSummary.model_validate(projected)
    assert validated.type == "issue"
    assert validated.id == "102"
    assert validated.href == "/issue/102"
    assert validated.actor is not None and validated.actor.is_bot is True
    assert validated.actor.contributor_id == "gh:github-actions"
    assert validated.issue_type is not None and validated.issue_type.color == "red"
    assert validated.model_dump(mode="json") == projected


def test_publish_issue_page_is_decoupled_from_pr_checkpoint_and_keeps_fts5_valid(
    repository: ListedRepository,
) -> None:
    pr_before = seed_catalog(repository, [head_item(7, "feat/pr", "Keep PR rev")], fetched_at=STAMP)
    state = seed_issue_catalog(repository, default_issue_items(), fetched_at=STAMP)

    # PR checkpoint revision and epoch never moved when issues were published.
    pr_after = read_catalog(repository.home, repository.slug)
    assert pr_after is not None
    assert (pr_after.epoch, pr_after.revision) == (pr_before.epoch, pr_before.revision)

    # FTS5 passes integrity check and supports prefix + #N + substring search.
    path = _catalog_path(repository)
    with contextlib.closing(sqlite3.connect(path, isolation_level=None, cached_statements=0)) as db:
        sqlite_access.apply_settings(db)
        db.execute("INSERT INTO issues_fts(issues_fts) VALUES('integrity-check')")

    assert [r["number"] for r in issue_catalog_search(repository, "browsing")["rows"]] == [101]
    assert [r["number"] for r in issue_catalog_search(repository, "#102")["rows"]] == [102]
    assert [r["number"] for r in issue_catalog_search(repository, "rectory")["rows"]] == [102]
    assert issue_catalog_row(repository.home, repository.slug, 101) is not None

    # Update title -> old term leaves FTS5, new term appears cleanly.
    updated = issue_item(
        101,
        "feat: rename to Issue Explorer",
        updated_at="2026-09-17T12:00:00Z",
        created_at="2026-09-16T10:00:00Z",
    )
    row, _ = issue_list_refresh._row(updated)  # pyright: ignore[reportPrivateUsage]
    assert publish_issue_page(repository, state, state, (row,)) is True
    assert issue_catalog_search(repository, "browsing")["rows"] == []
    assert [r["number"] for r in issue_catalog_search(repository, "explorer")["rows"]] == [101]

    # Account reset wipes issues and issues_fts via delete-all cleanly.
    current = read_issue_catalog(repository.home, repository.slug)
    assert current is not None
    reset_state = IssueCatalogState(
        source=repository.source,
        repository_id=current.repository_id,
        reader="gh:other-reader",
        fetched_at="2026-09-18T00:00:00Z",
        count_at="2026-09-18T00:00:00Z",
        totals={"all": 1, "open": 1, "closed": 0},
        done={"all": True, "open": True, "closed": True},
    )
    new_row, _ = issue_list_refresh._row(issue_item(500, "Brand new issue"))  # pyright: ignore[reportPrivateUsage]
    assert publish_issue_page(repository, current, reset_state, (new_row,)) is True
    assert issue_catalog_search(repository, "explorer")["rows"] == []
    assert [r["number"] for r in issue_catalog_search(repository, "brand")["rows"]] == [500]
    with contextlib.closing(sqlite3.connect(path, isolation_level=None, cached_statements=0)) as db:
        sqlite_access.apply_settings(db)
        db.execute("INSERT INTO issues_fts(issues_fts) VALUES('integrity-check')")


# ── Bounded closed backfill, hasIssuesEnabled=false, shared probe ─────────────


def test_refresh_syncs_all_open_issues_and_caps_closed_backfill(
    repository: ListedRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(issue_list_refresh, "MAX_BACKFILL_ISSUES", 100)
    open_items = [
        issue_item(
            200 + i,
            f"Open issue {i}",
            state="open",
            created_at=f"2026-09-16T{i // 60:02d}:{i % 60:02d}:00Z",
        )
        for i in range(1, 106)  # 105 open issues (> 1 page, NEVER capped)
    ]
    closed_items = [
        issue_item(
            i,
            f"Closed issue {i}",
            state="closed",
            state_reason="COMPLETED",
            created_at=f"2026-09-10T{i // 60:02d}:{i % 60:02d}:00Z",
        )
        for i in range(1, 151)  # 150 closed issues (> cap of 100)
    ]
    _gh(tmp_path, monkeypatch, issue_catalog_entries([*open_items, *closed_items]))
    final = asyncio.run(refresh_issue_list(repository, "open"))
    assert final.cached["open"] == 105
    assert final.cached["closed"] == 100
    assert final.done == {"all": True, "open": True, "closed": True}
    assert final.backfill_capped is True
    assert final.totals == {"all": 255, "open": 105, "closed": 150}


def test_refresh_handles_disabled_issues_cleanly(
    repository: ListedRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _gh(
        tmp_path,
        monkeypatch,
        issue_catalog_entries([], has_issues_enabled=False),
    )
    final = asyncio.run(refresh_issue_list(repository, "open"))
    assert final.has_issues_enabled is False
    assert final.done == {"all": True, "open": True, "closed": True}
    assert final.cached == {"all": 0, "open": 0, "closed": 0}
    assert read_issue_list_refresh(repository.home, repository.slug, "all") is not None


def test_refresh_open_backfill_exceeding_target_keeps_updated_at_cursors_consistent(
    repository: ListedRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Repos with more open issues than target must continue open backfill cleanly."""
    open_items = [
        issue_item(
            300 + i,
            f"Open issue {i}",
            state="open",
            created_at=f"2026-09-14T{i // 60:02d}:{i % 60:02d}:00Z",
            updated_at=f"2026-09-16T{i // 60:02d}:{i % 60:02d}:00Z",
        )
        for i in range(1, 251)  # 250 open issues > target=100 (forces ("open", True) continuation)
    ]
    _gh(tmp_path, monkeypatch, issue_catalog_entries(open_items))
    final = asyncio.run(refresh_issue_list(repository, "open", target=100))
    assert final.cached["open"] == 250
    assert final.done == {"all": True, "open": True, "closed": True}
    assert final.totals == {"all": 250, "open": 250, "closed": 0}


def test_refresh_purges_cached_rows_when_has_issues_enabled_flips_false(
    repository: ListedRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Disabling Issues clears cached rows, FTS5 entries, and counts atomically."""
    seed_issue_catalog(repository, default_issue_items(), fetched_at=STAMP)
    assert issue_catalog_search(repository, "browsing")["rows"]

    _gh(tmp_path, monkeypatch, issue_catalog_entries([], has_issues_enabled=False))
    final = asyncio.run(refresh_issue_list(repository, "open", retry=True))
    assert final.has_issues_enabled is False
    assert final.watermark is None
    assert final.cached == {"all": 0, "open": 0, "closed": 0}
    assert final.totals == {"all": 0, "open": 0, "closed": 0}
    assert issue_catalog_search(repository, "browsing")["rows"] == []
    state, res = query_issues_catalog(
        repository.home,
        repository.slug,
        repository.source,
        CatalogFilterQuery(entity="issue", state="all", sort="created"),
    )
    assert state is not None and res is not None and res.rows == []


def test_refresh_re_enabling_issues_restarts_bounded_backfill(
    repository: ListedRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Flipping hasIssuesEnabled False -> True backfills all open issues and caps closed."""
    monkeypatch.setattr(issue_list_refresh, "MAX_BACKFILL_ISSUES", 100)
    seed_issue_catalog(repository, default_issue_items(), fetched_at=STAMP)
    _gh(tmp_path, monkeypatch, issue_catalog_entries([], has_issues_enabled=False))
    disabled = asyncio.run(refresh_issue_list(repository, "open", retry=True))
    assert disabled.has_issues_enabled is False and disabled.watermark is None

    # Re-enable with >100 open issues (all older than the previous watermark) and >100 closed.
    open_items = [
        issue_item(
            500 + i,
            f"Re-enabled open {i}",
            state="open",
            created_at=f"2026-09-01T{i // 60:02d}:{i % 60:02d}:00Z",
            updated_at=f"2026-09-02T{i // 60:02d}:{i % 60:02d}:00Z",
        )
        for i in range(1, 116)
    ]
    closed_items = [
        issue_item(
            i,
            f"Re-enabled closed {i}",
            state="closed",
            state_reason="COMPLETED",
            created_at=f"2026-08-01T{i // 60:02d}:{i % 60:02d}:00Z",
            updated_at=f"2026-08-02T{i // 60:02d}:{i % 60:02d}:00Z",
        )
        for i in range(1, 126)
    ]
    _gh(
        tmp_path,
        monkeypatch,
        issue_catalog_entries([*open_items, *closed_items], has_issues_enabled=True),
    )
    later = FETCHED_AT + timedelta(seconds=issue_list_refresh.FRESHNESS_WINDOW_S + 30)
    monkeypatch.setattr(pull_list, "utc_now", lambda: later)
    re_enabled = asyncio.run(refresh_issue_list(repository, "open", retry=True))
    assert re_enabled.has_issues_enabled is True
    assert re_enabled.cached["open"] == 115
    assert re_enabled.cached["closed"] == 100
    assert re_enabled.backfill_capped is True
    assert re_enabled.done == {"all": True, "open": True, "closed": True}


def test_catalog_query_rejects_control_chars_and_uses_revision_cursor_on_non_default_sorts(
    repository: ListedRepository,
) -> None:
    """Control chars are rejected in labels; non-updated-DESC cursors pin catalog revision."""
    with pytest.raises(CatalogQueryError):
        parse_catalog_query("issue", {"label": "bug\nui"})

    seed_issue_catalog(repository, default_issue_items(), fetched_at=STAMP)
    q1 = CatalogFilterQuery(entity="issue", state="all", sort="created", order="desc", limit=1)
    state1, res1 = query_issues_catalog(repository.home, repository.slug, repository.source, q1)
    assert state1 is not None and res1 is not None and isinstance(res1.next_after, str)

    # Publish an older closed issue (backfill style) — updated_at generation stays 0,
    # but revision increments, so created-order cursors MUST fail with StaleCursorError.
    older_row, _ = issue_list_refresh._row(  # pyright: ignore[reportPrivateUsage]
        issue_item(
            50,
            "Older backfilled issue",
            state="closed",
            created_at="2026-09-01T00:00:00Z",
            updated_at="2026-09-01T00:00:00Z",
        )
    )
    assert publish_issue_page(repository, state1, state1, (older_row,)) is True
    q2 = CatalogFilterQuery(
        entity="issue",
        state="all",
        sort="created",
        order="desc",
        limit=1,
        after=res1.next_after,
    )
    with pytest.raises(StaleCursorError):
        query_issues_catalog(repository.home, repository.slug, repository.source, q2)


def test_shared_probe_checks_both_pulls_and_issues_in_one_conditional_request(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_catalog(
        repository,
        [head_item(7, "feat/a", "Pull 7") | {"updated_at": "2026-09-16T10:00:00Z"}],
        fetched_at=STAMP,
    )
    seed_issue_catalog(
        repository,
        [issue_item(101, "Issue 101", updated_at="2026-09-16T18:00:00Z")],
        fetched_at=STAMP,
    )
    asked_paths: list[str] = []

    async def fake_get_response(path: str, *, etag: str | None, now: Any) -> GhResponse:
        asked_paths.append(path)
        if "/pulls?" in path:
            body = '[{"number":7,"updated_at":"2026-09-16T10:00:00Z"}]'
            return GhResponse(status=200, body=body.encode("utf-8"), headers={"etag": '"p1"'})
        # Newest item in /issues is issue #101 with an updated timestamp ahead of cache!
        body = '[{"number":101,"updated_at":"2026-09-16T19:00:00Z"}]'
        return GhResponse(status=200, body=body.encode("utf-8"), headers={"etag": '"i1"'})

    monkeypatch.setattr(pull_list_probe, "get_response", fake_get_response)
    probe = ListProbe()
    asyncio.run(probe.run(repository))

    # One single /issues?per_page=1 probe detected the issue update AND settled PR check.
    assert sum("/issues?" in p for p in asked_paths) == 1
    assert probe.issue_saw == ((101, "2026-09-16T19:00:00Z"),)
    # Because the probe just ran, an Issues ask right afterward does not probe again!
    assert probe.issue_due(FETCHED_AT) is False
    probe.issue_scan_started()
    assert probe.issue_saw is None


# ── Shared catalog_query: filters, sorts, keyset pagination, facets ───────────


@pytest.mark.parametrize("sort_field", ["updated", "created", "comments", "reactions"])
@pytest.mark.parametrize("order", ["desc", "asc"])
def test_keyset_pagination_cut_at_every_row_equals_unpaged_order_on_issues_and_pulls(
    repository: ListedRepository, sort_field: Any, order: Any
) -> None:
    # Include ties in timestamps and counts to stress deterministic (primary, number) tie-breaking.
    issues = [
        issue_item(
            n,
            f"Issue {n}",
            created_at=f"2026-09-1{(n // 3) % 5}T12:00:00Z",
            updated_at=f"2026-09-1{(n // 2) % 5}T12:00:00Z",
            comments_count=n % 3,
            reactions_count=(n * 2) % 4,
        )
        for n in range(1, 10)
    ]
    seed_issue_catalog(repository, issues, fetched_at=STAMP)

    full_q = CatalogFilterQuery(entity="issue", state="all", sort=sort_field, order=order, limit=50)
    _, full_res = query_issues_catalog(repository.home, repository.slug, repository.source, full_q)
    assert full_res is not None
    expected_numbers = [row["number"] for row in full_res.rows]
    assert len(expected_numbers) == 9

    # Walk 1 row at a time with v1 keyset cursors; must reproduce exact unpaged order!
    paged_numbers: list[int] = []
    cursor: str | None = None
    for _ in range(12):
        step_q = CatalogFilterQuery(
            entity="issue", state="all", sort=sort_field, order=order, limit=2, after=cursor
        )
        _, step_res = query_issues_catalog(
            repository.home, repository.slug, repository.source, step_q
        )
        assert step_res is not None
        paged_numbers.extend(row["number"] for row in step_res.rows)
        if step_res.next_after is None:
            break
        cursor = str(step_res.next_after)
    assert paged_numbers == expected_numbers

    # Same invariant on Pull Requests!
    pulls_items = [
        head_item(n, f"feat/{n}", f"PR {n}")
        | {
            "created_at": f"2026-09-1{(n // 3) % 5}T12:00:00Z",
            "updated_at": f"2026-09-1{(n // 2) % 5}T12:00:00Z",
            "comments": n % 3,
            "reactions_count": (n * 2) % 4,
        }
        for n in range(1, 10)
    ]
    seed_catalog(repository, pulls_items, fetched_at=STAMP)
    full_pq = CatalogFilterQuery(entity="pull", state="all", sort=sort_field, order=order, limit=50)
    _, full_pres = query_pulls_catalog(repository.home, repository.slug, repository.source, full_pq)
    assert isinstance(full_pres, CatalogQueryResult)
    expected_pr_numbers = [row["number"] for row in full_pres.rows]
    assert len(expected_pr_numbers) == 9

    paged_pr_numbers: list[int] = []
    pr_cursor: str | None = None
    for _ in range(12):
        step_pq = CatalogFilterQuery(
            entity="pull", state="all", sort=sort_field, order=order, limit=2, after=pr_cursor
        )
        _, step_pres = query_pulls_catalog(
            repository.home, repository.slug, repository.source, step_pq
        )
        assert isinstance(step_pres, CatalogQueryResult)
        paged_pr_numbers.extend(row["number"] for row in step_pres.rows)
        if step_pres.next_after is None:
            break
        pr_cursor = str(step_pres.next_after)
    assert paged_pr_numbers == expected_pr_numbers


def test_catalog_query_filters_sentinel_labels_substates_and_facets(
    repository: ListedRepository,
) -> None:
    items = [
        *default_issue_items(),
        issue_item(
            103,
            "feat: debug tracing helper",
            state="open",
            author="maintainer",
            labels=[
                {"name": "debug", "color": "cccccc", "description": "Debug only"},
                {"name": "ui", "color": "0e8a16", "description": "User interface"},
            ],
        ),
    ]
    seed_issue_catalog(repository, items, fetched_at=STAMP)

    def run_issue(**kwargs: Any) -> tuple[list[int], int, dict[str, Any]]:
        q = CatalogFilterQuery(entity="issue", sort="created", **kwargs)
        _, res = query_issues_catalog(repository.home, repository.slug, repository.source, q)
        assert res is not None and res.facets is not None
        return [r["number"] for r in res.rows], res.matched, dict(res.facets)

    # Label "bug" must NEVER false-match "debug"!
    nums, matched, facets = run_issue(state="all", labels=("bug",))
    assert nums == [102] and matched == 1
    assert "maintainer" in facets["authors"]
    assert any(
        lbl["name"] == "enhancement" and lbl["color"] == "2700af" for lbl in facets["labels"]
    )
    assert any(t["name"] == "Feature" for t in facets["types"])

    # Multi-label AND intersection.
    nums, matched, _ = run_issue(state="all", labels=("enhancement", "ui"))
    assert nums == [101] and matched == 1

    # Substate completed vs not_planned.
    assert run_issue(state="closed", substate="completed")[0] == [99]
    assert run_issue(state="closed", substate="not_planned")[0] == [98]

    # Assignee / milestone / type / none filters.
    assert run_issue(state="open", assignee="maintainer")[0] == [101]
    assert sorted(run_issue(state="open", assignee="none")[0]) == [102, 103]
    assert sorted(run_issue(state="all", milestone="v1.3")[0]) == [99, 101]
    assert run_issue(state="open", milestone="none")[0] == [102, 103] or sorted(
        run_issue(state="open", milestone="none")[0]
    ) == [102, 103]
    assert run_issue(state="all", issue_type="Feature")[0] == [101]
    assert sorted(run_issue(state="all", issue_type="none")[0]) == [98, 103]

    # Pulls substates and review_decision filter.
    pr_items = [
        head_item(1, "feat/draft", "Draft PR", draft=True)
        | {"review_decision": "REVIEW_REQUIRED", "labels": [{"name": "bug", "color": "d73a4a"}]},
        head_item(2, "feat/ready", "Ready PR", draft=False)
        | {"review_decision": "APPROVED", "labels": [{"name": "debug", "color": "cccccc"}]},
        head_item(3, "feat/merged", "Merged PR", state="closed", merged=True),
        head_item(4, "feat/closed", "Closed unmerged PR", state="closed", merged=False),
    ]
    seed_catalog(repository, pr_items, fetched_at=STAMP)

    def run_pull(**kwargs: Any) -> list[int]:
        q = CatalogFilterQuery(entity="pull", sort="updated", **kwargs)
        _, res = query_pulls_catalog(repository.home, repository.slug, repository.source, q)
        assert isinstance(res, CatalogQueryResult)
        return [r["number"] for r in res.rows]

    assert run_pull(state="open", substate="draft") == [1]
    assert run_pull(state="open", substate="ready") == [2]
    assert run_pull(state="closed", substate="merged") == [3]
    assert run_pull(state="closed", substate="unmerged") == [4]
    assert run_pull(state="open", review="approved") == [2]
    assert run_pull(state="all", labels=("bug",)) == [1]


def test_parse_catalog_query_validation_and_stale_cursor_detection(
    repository: ListedRepository,
) -> None:
    seed_issue_catalog(repository, default_issue_items(), fetched_at=STAMP)

    with pytest.raises(CatalogQueryError):
        parse_catalog_query("issue", {"review": "approved"})
    with pytest.raises(CatalogQueryError):
        parse_catalog_query("pull", {"type": "Bug"})
    with pytest.raises(CatalogQueryError):
        parse_catalog_query("issue", {"unknown": "1"})
    with pytest.raises(CatalogQueryError):
        parse_catalog_query("issue", {"after": "42"})
    with pytest.raises(CatalogQueryError):
        decode_cursor(
            "v1:deadbeef:0:updated:desc:2026-09-16T00:00:00Z:1",
            expected_sort="created",
            expected_order="desc",
        )

    stale_cursor = "v1:ffffffffffffffffffffffffffffffff:99:created:desc:2026-09-16T10:00:00Z:101"
    with pytest.raises(StaleCursorError):
        query_issues_catalog(
            repository.home,
            repository.slug,
            repository.source,
            CatalogFilterQuery(entity="issue", state="open", sort="created", after=stale_cursor),
        )


# ── Read-only chmod 500 matrix and HTTP routes ────────────────────────────────


@pytest.mark.skipif(os.name != "posix", reason="POSIX directory permissions")
@pytest.mark.parametrize("catalog_version", [8, 9])
def test_readonly_chmod_500_issues_reads_leave_zero_wal_or_shm_side_effects(
    repository: ListedRepository, catalog_version: int
) -> None:
    seed_catalog(repository, [head_item(7, "feat/ro", "PR")], fetched_at=STAMP)
    seed_issue_catalog(repository, default_issue_items(), fetched_at=STAMP)
    if catalog_version == 8:
        make_v8_catalog(repository)
    LOCAL_SQLITE_POOL.close_all()
    issue_catalog.clear_issue_warm_overlay()
    catalog_query.clear_facet_cache()

    pulls_dir = repository.home / source_pulls_directory(repository.slug)
    for sidecar in ("catalog.sqlite3-wal", "catalog.sqlite3-shm"):
        assert not (pulls_dir / sidecar).exists()
    before_disk = _fingerprint(repository.home)
    pulls_dir.chmod(0o500)
    try:
        state, res = query_issues_catalog(
            repository.home,
            repository.slug,
            repository.source,
            CatalogFilterQuery(entity="issue", state="open", sort="created"),
        )
        if catalog_version == 9:
            assert state is not None and res is not None and len(res.rows) == 2
        else:
            assert state is None and res is None
        for sidecar in ("catalog.sqlite3-wal", "catalog.sqlite3-shm"):
            assert not (pulls_dir / sidecar).exists()
    finally:
        pulls_dir.chmod(0o700)
    assert _fingerprint(repository.home) == before_disk


def test_http_routes_etag_304_quick_search_stale_cursor_and_cache_clear(
    pull_origin: Origin, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    api = {
        **issue_catalog_entries(default_issue_items()),
        **repo_metadata_entries(pull_origin),
    }
    _gh(tmp_path, monkeypatch, api)

    with _serving(checkout) as client:
        # Offline GET before refresh answers absent without calling gh.
        absent = client.get(ISSUES_ROUTE)
        assert absent.status_code == 200
        assert absent.json()["state"] == "absent"
        assert absent.json()["reason"] == "not_cached"
        assert logged_gh_calls(tmp_path) == []

        # POST issues-refresh starts job -> 202.
        started = client.post(
            "/api/plugin/github/issues-refresh",
            json={},
            headers={"origin": "http://testserver"},
        )
        assert started.status_code == 202
        assert started.json()["refresh"] == "started"
        _wait_for_issues_settle(client)

        # GET issues returns open issues sorted by created_at DESC with ETag/304 support.
        first = client.get(f"{ISSUES_ROUTE}?state=open&limit=1")
        assert first.status_code == 200
        etag = first.headers["etag"]
        body = first.json()
        assert body["state"] == "current"
        assert body["total"] == 2 and body["repository_total"] == 4
        assert [r["number"] for r in body["rows"]] == [101]
        assert isinstance(body["next_after"], str) and body["next_after"].startswith("v1:")

        not_mod = client.get(f"{ISSUES_ROUTE}?state=open&limit=1", headers={"If-None-Match": etag})
        assert not_mod.status_code == 304

        # Follow keyset cursor to page 2.
        page2 = client.get(f"{ISSUES_ROUTE}?state=open&limit=1&after={body['next_after']}")
        assert page2.status_code == 200
        assert [r["number"] for r in page2.json()["rows"]] == [102]
        assert page2.json()["next_after"] is None

        # Quick Search mode=quick returns top-12 lightweight completions.
        quick = client.get(f"{ISSUES_ROUTE}?mode=quick&q=browsing")
        assert quick.status_code == 200
        assert quick.json()["rows"] == [
            {
                "number": 101,
                "title": "feat: add GitHub Issues browsing tab",
                "state": "open",
                "state_reason": None,
            }
        ]

        # Stale cursor answers 409 catalog_stale; invalid param answers 400.
        stale = client.get(
            f"{ISSUES_ROUTE}?state=open&after=v1:deadbeef:99:created:desc:2026-09-16T10:00:00Z:101"
        )
        assert stale.status_code == 409 and stale.json()["code"] == "catalog_stale"
        bad = client.get(f"{ISSUES_ROUTE}?review=approved")
        assert bad.status_code == 400 and bad.json()["code"] == "invalid_request"

        # clear_pulls wipes Issues catalog, warm overlay, and unwritten stamps completely.
        cleared = client.post(
            "/api/plugin/github/cache-clear",
            json={},
            headers={"origin": "http://testserver"},
        )
        assert cleared.status_code == 200
        after_clear = client.get(ISSUES_ROUTE)
        assert after_clear.status_code == 200
        assert after_clear.json()["state"] == "absent"
        assert after_clear.json()["rows"] == []


def test_non_github_folder_issues_returns_not_github_and_409_on_refresh(tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "README.md").write_text("# Plain\n", encoding="utf-8")

    with _serving(plain) as client:
        got = client.get(ISSUES_ROUTE)
        assert got.status_code == 200
        assert got.json()["state"] == "absent"
        assert got.json()["reason"] == "not_github"

        post = client.post(
            "/api/plugin/github/issues-refresh",
            json={},
            headers={"origin": "http://testserver"},
        )
        assert post.status_code == 409
        assert post.json()["code"] == "not_github"


def test_activity_issue_velocity_and_updates_issues_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """Cached Issues catalog backs exact issue_velocity and IssuesUpdateSource in /api/updates."""
    home = tmp_path / "cache"
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    api = {
        **issue_catalog_entries(default_issue_items()),
        **repo_metadata_entries(pull_origin),
    }
    _gh(tmp_path, monkeypatch, api)

    with _serving(checkout) as client:
        started = client.post(
            "/api/plugin/github/issues-refresh",
            json={},
            headers={"origin": "http://testserver"},
        )
        assert started.status_code == 202
        _wait_for_issues_settle(client)

        act = client.get("/api/plugin/github/activity?window=all")
        assert act.status_code == 200
        act_body = act.json()
        assert act_body["reader"] == "gh:octo-reader"
        iv = act_body["issue_velocity"]
        assert iv["available"] is True
        assert iv["has_issues_enabled"] is True
        assert iv["open_total"] == 2
        assert iv["opened"] == 4
        assert iv["closed"] == 2

        updates = client.get("/api/updates?window=all")
        assert updates.status_code == 200
        body = updates.json()
        issues_cov = next(s for s in body["sources"] if s["id"] == "issues")
        assert issues_cov["state"] == "ready"
        issue_items = [row for row in body["rows"] if row["subject"]["type"] == "issue"]
        assert len(issue_items) > 0
        assert all(row["href"].startswith("/issue/") for row in issue_items)
        assert any(row["kind"] == "issue-opened" for row in issue_items)
        closed_items = [row for row in issue_items if row["kind"] == "issue-closed"]
        assert len(closed_items) > 0
        assert all(row.get("actor") is None for row in closed_items)


def test_updates_issues_source_is_failed_once_a_refresh_failed_with_none_saved(
    repository: ListedRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As the Pull requests source is: with no issue saved, Issues are pending only until a
    refresh of the catalog fails, and then failed with its outcome, signed out included."""
    from metabrowser.builtin_plugins.github import activity
    from metabrowser.updates.models import UpdatesScope, UpdatesWindow
    from metabrowser.updates.registry import UpdateSourceRequest

    now_s = int(FETCHED_AT.timestamp())
    query = UpdateSourceRequest(
        location=None,
        repo_context=None,
        window=UpdatesWindow.d30,
        scope=UpdatesScope.all,
        since_s=now_s - 86400,
        until_s=None,
        now_s=now_s,
    )

    def coverage() -> tuple[str, str | None]:
        shared = activity._SharedUpdatesSnapshot(repository)  # pyright: ignore[reportPrivateUsage]
        said = asyncio.run(activity.IssuesUpdateSource(shared).read(query)).coverage
        return said.state, said.reason

    assert coverage() == ("pending", "not_cached")
    offline = {"stderr": "error connecting to api.github.com\n", "exit": 1}
    signed_out = {"stdout": '{"hosts": {}}\n', "exit": 0}
    for outcome, auth, api_failure in (
        ("network_error", account(READER), offline),
        ("not_logged_in", signed_out, None),
    ):
        answers = {"auth": auth, "api": {}, "api_failure": api_failure}
        for key, value in install_fake_gh(tmp_path / outcome, answers).items():
            monkeypatch.setenv(key, value)
        with pytest.raises(PullDataError):
            asyncio.run(refresh_issue_list(repository, "open"))
        stamp = read_issue_list_refresh(repository.home, repository.slug, "all")
        assert stamp is not None and stamp.outcome == outcome
        assert read_issue_catalog(repository.home, repository.slug) is None
        assert coverage() == ("failed", outcome)


def test_quick_search_returns_has_issues_enabled_false_when_disabled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """GET /api/plugin/github/issues?mode=quick surfaces has_issues_enabled=false cleanly."""
    home = tmp_path / "cache"
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    _gh(tmp_path, monkeypatch, issue_catalog_entries([], has_issues_enabled=False))

    with _serving(checkout) as client:
        started = client.post(
            "/api/plugin/github/issues-refresh",
            json={},
            headers={"origin": "http://testserver"},
        )
        assert started.status_code == 202
        _wait_for_issues_settle(client)

        quick = client.get("/api/plugin/github/issues?mode=quick&q=bug")
        assert quick.status_code == 200
        payload = quick.json()
        assert payload["has_issues_enabled"] is False
        assert payload["rows"] == []
        assert payload["complete"] is True


def test_activity_cache_token_invalidates_on_issues_sync_and_window_expiry(
    repository: ListedRepository,
) -> None:
    """Issues catalog commits bump activity cache token and bound 7d window validity."""
    from metabrowser.builtin_plugins.github.activity import (
        ActivityView,
        _read_catalog_cache_token,  # pyright: ignore[reportPrivateUsage]
        cached_activity_response,
    )
    from metabrowser.updates.models import UpdatesWindow

    view = ActivityView(repository, None, False, False)

    # Read pre-sync cached activity response and cache token.
    now_s = int(FETCHED_AT.timestamp())
    before_token = _read_catalog_cache_token(
        repository,
        include_open_health=False,
        include_contributors=False,
        include_stacks=False,
        now=FETCHED_AT,
    )
    before_resp = cached_activity_response(view, window=UpdatesWindow.d7, now_s=now_s)
    assert before_resp.envelope["issue_velocity"]["available"] is False

    # Commit Issues catalog directly -> cache token must change immediately.
    seed_issue_catalog(repository, default_issue_items(), fetched_at=STAMP)
    after_token = _read_catalog_cache_token(
        repository,
        include_open_health=False,
        include_contributors=False,
        include_stacks=False,
        now=FETCHED_AT,
    )
    assert after_token != before_token

    during_resp = cached_activity_response(view, window=UpdatesWindow.d7, now_s=now_s)
    during_iv = during_resp.envelope["issue_velocity"]
    assert during_iv["available"] is True
    assert during_iv["opened"] > 0

    # Advancing now_s past the newest issue's created_at + 7d invalidates cached_activity_response.
    far_future = now_s + 30 * 86_400
    expired_resp = cached_activity_response(view, window=UpdatesWindow.d7, now_s=far_future)
    expired_iv = expired_resp.envelope["issue_velocity"]
    assert expired_iv["opened"] == 0
    assert expired_iv["closed"] == 0
