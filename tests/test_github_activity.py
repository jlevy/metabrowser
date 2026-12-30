"""Tests for GitHub repository activity, release Markdown, repo_ops storage, and /api/updates integration."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import sqlite3
import stat
import subprocess
import time
from collections.abc import Generator
from datetime import timedelta
from pathlib import Path
from typing import Any, cast

import pytest
from starlette.testclient import TestClient

from metabrowser import paths_safe
from metabrowser.builtin_plugins.github import (
    activity,
    gh,
    gh_budget,
    gh_lists,
    pull_catalog,
    pull_list,
    pull_stacks,
)
from metabrowser.builtin_plugins.github.activity import (
    ACTIVITY_ROUTE,
    REPO_ACTIVITY_MAX_PAYLOAD_BYTES,
    ActivityItem,
    ActivityView,
    EventItem,
    PullRequestsUpdateSource,
    _SharedUpdatesSnapshot,
    activity_envelope,
    activity_refresh_request,
    compute_activity_revision,
    effective_freshness_s,
    envelope_etag,
    merge_activity_items,
    merge_event_items,
    parse_activity_items,
    parse_activity_query,
    parse_event_items,
    parse_release_markdown_query,
    publish_repo_activity,
    read_activity_snapshot,
    read_repo_activity,
    refresh_repo_activity,
    refresh_wanted,
    render_release_markdown,
)
from metabrowser.builtin_plugins.github.contributors import (
    CommitAttributionWrite,
    ContributorProfile,
    compute_profile_revision,
    hash_email,
    publish_contributors,
)
from metabrowser.builtin_plugins.github.gh_lists import PageTooLargeError, utc_stamp
from metabrowser.builtin_plugins.github.pull_catalog import (
    CATALOG_SCHEMA,
    read_catalog,
    write_pull_status,
    write_repo_op,
)
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_record import PullRefreshStamp, clear_pulls
from metabrowser.builtin_plugins.github.pull_status import BUCKETS, ChecksSummary, PullStatus
from metabrowser.builtin_plugins.github.pull_status_scan import ScanStamp, write_scan_stamp
from metabrowser.builtin_plugins.github.repo_metadata import (
    REPO_METADATA_INLINE_RELEASE_NOTES_BYTES,
    parse_repo_pulse_meta,
    publish_repo_metadata,
    read_repo_metadata,
)
from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL
from metabrowser.cache.paths import source_pulls_catalog, source_pulls_directory
from metabrowser.diff.markdown_projection_worker import InertRenderRefused
from metabrowser.git.pulse import contributor_id_for
from metabrowser.objects.common import Actor
from metabrowser.server import app
from metabrowser.settings import (
    REPO_ACTIVITY_EVENTS_MAX_ITEMS,
    REPO_ACTIVITY_MAX_ITEMS,
    REPO_ACTIVITY_TTL_S,
)
from metabrowser.source import reset_source_session
from metabrowser.updates.models import UpdatesScope, UpdatesWindow
from metabrowser.updates.registry import UpdateSourceRequest
from tests.cache_home_fixture import (  # pyright: ignore[reportPrivateUsage]
    FixtureSource,
    _stage_and_publish_source,
    build_empty_home,
)
from tests.github_pull_fixture import (
    ACTIVITY_PATH,
    ANOTHER_READER,
    CANONICAL,
    EVENTS_PATH,
    FETCHED_AT,
    HOSTILE_COMMENT,
    READER,
    account,
    activity_entries,
    allowlist_violations,
    contributor_profiles_entries,
    contributor_user_node,
    git_env,
    head_item,
    install_fake_gh,
    logged_gh_calls,
    make_v5_catalog,
    make_v6_catalog,
    make_v7_catalog,
    make_v8_catalog,
    ok,
    repo_metadata_data,
    repo_metadata_entries,
    seed_catalog,
)
from tests.required_tools import needs_git

SOURCE = FixtureSource("https", CANONICAL)
STAMP = FETCHED_AT.isoformat().replace("+00:00", "Z")
NOW_S = int(FETCHED_AT.timestamp()) + 3600
OID_1 = "1" * 40
OID_2 = "2" * 40
OID_3 = "3" * 40


@pytest.fixture
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ListedRepository:
    home = tmp_path / "home"
    build_empty_home(home)
    _stage_and_publish_source(home, SOURCE, opened=False)
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    return ListedRepository(home, SOURCE.slug, "octo", "demo")


@pytest.fixture
def fixed_clock(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    clock = [FETCHED_AT]
    monkeypatch.setattr(pull_list, "utc_now", lambda: clock[0])
    return clock


def _install_gh(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    api: dict[str, Any],
    *,
    login: str = READER,
    api_failure: dict[str, Any] | None = None,
) -> Path:
    env = install_fake_gh(
        tmp_path,
        {"auth": account(login), "api": api, "api_failure": api_failure},
    )
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    gh.forget_account()
    return tmp_path


def _catalog_db_path(repo: ListedRepository) -> Path:
    return repo.home / source_pulls_directory(repo.slug) / "catalog.sqlite3"


def _seed_sample_activity(
    repo: ListedRepository,
    *,
    reader: str = f"gh:{READER}",
    fetched_at: str = STAMP,
    activity_etag: str | None = 'W/"act-1"',
    events_etag: str | None = 'W/"ev-1"',
) -> str:
    act_items = parse_activity_items(activity_entries()[ACTIVITY_PATH]["body"])
    ev_items = parse_event_items(activity_entries()[EVENTS_PATH]["body"])
    payload = activity.RepoActivityPayload(
        fetched_at=fetched_at,
        activity_checked_at=fetched_at,
        events_checked_at=fetched_at,
        activity_covers_since=min(item.timestamp for item in act_items),
        events_covers_since=min(item.timestamp for item in ev_items),
        events_poll_interval_s=60,
        activity_items=act_items,
        event_items=ev_items,
    )
    rev = compute_activity_revision(payload.activity_items, payload.event_items)
    stamp = PullRefreshStamp(outcome="succeeded", at=fetched_at, reader=reader)
    assert publish_repo_activity(
        repo,
        reader=reader,
        payload=payload,
        revision=rev,
        activity_etag=activity_etag,
        events_etag=events_etag,
        stamp=stamp,
    )
    return rev


def _seed_sample_metadata(
    repo: ListedRepository,
    *,
    reader: str = f"gh:{READER}",
    release_notes: str = "Bug fixes and polish.",
) -> None:
    payload, revision, spilled_notes = parse_repo_pulse_meta(
        repo_metadata_data(release_notes=release_notes),
        expected_login=reader.removeprefix("gh:"),
        fetched_at=STAMP,
    )
    stamp = PullRefreshStamp(outcome="succeeded", at=STAMP, reader=reader)
    assert publish_repo_metadata(
        repo,
        reader=reader,
        payload=payload,
        revision=revision,
        stamp=stamp,
        spilled_notes=spilled_notes,
    )


@contextlib.contextmanager
def _serve(root: Path, home: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient]:
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    previous = paths_safe.ROOT_DIR
    reset_source_session()
    paths_safe._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]
    try:
        with TestClient(app) as client:
            yield client
    finally:
        reset_source_session()
        paths_safe._set_root_dir(previous)  # pyright: ignore[reportPrivateUsage]


def _wait_idle(client: TestClient, route: str, *, timeout_s: float = 5.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        response = client.get(route)
        assert response.status_code == 200, response.text
        body = response.json()
        if not body.get("refreshing"):
            return body
        time.sleep(0.02)
    raise AssertionError(f"{route} stayed refreshing past {timeout_s}s")


def _init_git_repo(
    path: Path,
    *,
    remote_url: str | None = CANONICAL + ".git",
) -> dict[str, str]:
    """Create a deterministic local checkout with two commits and a feature branch."""
    path.mkdir(parents=True, exist_ok=True)
    env = git_env(path)

    def git(*args: str, extra: dict[str, str] | None = None) -> str:
        run_env = {**env, **(extra or {})}
        out = subprocess.run(
            ["git", "-C", str(path), *args],
            check=True,
            capture_output=True,
            text=True,
            env=run_env,
        )
        return out.stdout.strip()

    git("init", "-q", "--initial-branch=main", ".")
    if remote_url is not None:
        git("remote", "add", "origin", remote_url)

    (path / "README.md").write_text("# Demo\n", encoding="utf-8")
    git("add", "README.md")
    alice_env = {
        "GIT_AUTHOR_NAME": "Alice",
        "GIT_AUTHOR_EMAIL": "alice@example.com",
        "GIT_COMMITTER_NAME": "Alice",
        "GIT_COMMITTER_EMAIL": "alice@example.com",
        "GIT_AUTHOR_DATE": "2026-09-14T10:00:00Z",
        "GIT_COMMITTER_DATE": "2026-09-14T10:00:00Z",
    }
    git("commit", "-q", "-m", "Initial import", extra=alice_env)
    c1 = git("rev-parse", "HEAD")

    (path / "search.py").write_text("def search(): return []\n", encoding="utf-8")
    git("add", "search.py")
    git(
        "commit",
        "-q",
        "-m",
        "Add search index (#41)",
        extra={
            **alice_env,
            "GIT_AUTHOR_DATE": "2026-09-16T12:00:00Z",
            "GIT_COMMITTER_DATE": "2026-09-16T12:00:00Z",
        },
    )
    c2 = git("rev-parse", "HEAD")

    (path / "docs.md").write_text("Fixed typo.\n", encoding="utf-8")
    git("add", "docs.md")
    bob_env = {
        "GIT_AUTHOR_NAME": "Bob",
        "GIT_AUTHOR_EMAIL": "bob@example.com",
        "GIT_COMMITTER_NAME": "Bob",
        "GIT_COMMITTER_EMAIL": "bob@example.com",
        "GIT_AUTHOR_DATE": "2026-09-16T13:00:00Z",
        "GIT_COMMITTER_DATE": "2026-09-16T13:00:00Z",
    }
    git("commit", "-q", "-m", "Fix docs typo (#40)", extra=bob_env)
    c3 = git("rev-parse", "HEAD")

    git("branch", "feat/activity", c3)
    return {"c1": c1, "c2": c2, "c3": c3}


# ── 1. repo_ops persistence, newer_cache refusal, and chmod 500 RO safety ────


def test_repo_ops_storage_stays_decoupled_from_checkpoint_and_uses_pk_index(
    repository: ListedRepository,
    fixed_clock: list[Any],
) -> None:
    items = [
        head_item(7, "feat/one", "Feature one", state="open"),
        head_item(8, "feat/two", "Feature two", state="closed", merged=True),
    ]
    seed_catalog(repository, items)
    before_state = read_catalog(repository.home, repository.slug)
    assert before_state is not None

    rev = _seed_sample_activity(repository)
    after_state = read_catalog(repository.home, repository.slug)
    assert after_state is not None
    assert after_state.revision == before_state.revision

    rec = read_repo_activity(repository.home, repository.slug, repository.source)
    assert rec is not None and rec.revision == rev

    db_path = _catalog_db_path(repository)
    with contextlib.closing(sqlite3.connect(db_path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (CATALOG_SCHEMA,)
        assert (
            db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='repo_activity'"
            ).fetchone()
            is None
        )
        plan = " ".join(
            str(row[3])
            for row in db.execute(
                "EXPLAIN QUERY PLAN SELECT key, body, rowid FROM repo_ops "
                "WHERE key >= ? AND key < ?",
                ("repo_activity:", "repo_activity;"),
            ).fetchall()
        )
    assert "sqlite_autoindex_repo_ops_1" in plan


def test_future_catalog_schema_is_refused_as_newer_cache_without_replacement(
    repository: ListedRepository,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    seed_catalog(repository, [head_item(7, "feat/one", "Feature one", state="open")])
    db_path = _catalog_db_path(repository)
    LOCAL_SQLITE_POOL.close_database(repository.home, source_pulls_catalog(repository.slug))
    pull_catalog.clear_warm_overlay()
    with contextlib.closing(sqlite3.connect(db_path)) as db, db:
        db.execute(f"PRAGMA user_version={CATALOG_SCHEMA + 1}")

    before_bytes = db_path.read_bytes()
    log_path = _install_gh(tmp_path, monkeypatch, activity_entries())
    asyncio.run(refresh_repo_activity(repository, retry=True))

    assert db_path.read_bytes() == before_bytes
    assert logged_gh_calls(log_path) == []
    stamp = activity.last_refresh(repository.home, repository.source)
    assert stamp is not None and stamp.outcome == "newer_cache"


@pytest.mark.skipif(os.name != "posix", reason="chmod 500 is POSIX-only")
@pytest.mark.parametrize(
    ("version", "downgrade"),
    [
        (5, make_v5_catalog),
        (6, make_v6_catalog),
        (7, make_v7_catalog),
        (8, make_v8_catalog),
        (9, None),
    ],
)
def test_readonly_chmod_500_v5_through_v9_caches_leave_zero_wal_or_shm_side_effects(
    repository: ListedRepository,
    version: int,
    downgrade: Any,
    fixed_clock: list[Any],
) -> None:
    seed_catalog(repository, [head_item(7, "feat/one", "Feature one", state="open")])
    _seed_sample_metadata(repository)
    _seed_sample_activity(repository)

    if downgrade is not None:
        downgrade(repository)

    pulls_dir = repository.home / source_pulls_directory(repository.slug)
    relative = source_pulls_catalog(repository.slug)
    LOCAL_SQLITE_POOL.close_database(repository.home, relative)
    pull_catalog.clear_warm_overlay()

    # Checkpoint & close so the directory is quiescent with zero -wal/-shm files.
    db_path = _catalog_db_path(repository)
    with contextlib.closing(sqlite3.connect(db_path)) as db:
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    for sidecar in (
        pulls_dir / "catalog.sqlite3-wal",
        pulls_dir / "catalog.sqlite3-shm",
    ):
        sidecar.unlink(missing_ok=True)
    before_names = sorted(p.name for p in pulls_dir.iterdir())
    assert "catalog.sqlite3-wal" not in before_names
    assert "catalog.sqlite3-shm" not in before_names

    db_path.chmod(0o400)
    pulls_dir.chmod(0o500)
    try:
        view = ActivityView(repository, None, False, False)
        env = activity_envelope(view, window=UpdatesWindow.all, now_s=NOW_S)
        assert env["source"] == repository.source
        assert env["state"] == "current"
        assert len(env["activity_items"]) == 3
        if version >= 6:
            assert env["pull_velocity"]["available"] is True
        else:
            assert env["pull_velocity"]["available"] is False

        status_code, md_body, md_etag = asyncio.run(
            render_release_markdown(repository, "RE_kwDOdemo0002")
        )
        if version >= 7:
            assert status_code == 200 and md_etag is not None
            assert "Bug fixes and polish." in md_body["html"]
        else:
            assert status_code == 404

        after_names = sorted(p.name for p in pulls_dir.iterdir())
        assert after_names == before_names
    finally:
        pulls_dir.chmod(stat.S_IRWXU)
        db_path.chmod(0o600)


# ── 2. Conditional-ETag 304, rolling merge, caps, and X-Poll-Interval ─────────


def test_conditional_etag_304_spends_zero_points_and_keeps_revision_and_etag_unchanged(
    repository: ListedRepository,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    log_path = _install_gh(tmp_path, monkeypatch, activity_entries())

    asyncio.run(refresh_repo_activity(repository))
    first = read_repo_activity(repository.home, repository.slug, repository.source)
    assert first is not None and first.payload is not None
    assert first.activity_etag is not None and first.events_etag is not None
    view = ActivityView(repository, None, False, False)
    env1 = activity_envelope(view, window=UpdatesWindow.all, now_s=NOW_S)
    etag1 = envelope_etag(env1)
    assert env1["state"] == "current"
    assert len(env1["activity_items"]) == 3
    assert len(env1["event_items"]) == 4

    calls_after_first = len(logged_gh_calls(log_path))
    assert calls_after_first >= 2
    spent_after_first = gh_budget.automatic_spent(fixed_clock[0])
    assert spent_after_first >= 2

    # While fresh, refresh_wanted is False and makes zero gh calls (logged_gh_calls drains the log).
    assert not refresh_wanted(repository)
    asyncio.run(refresh_repo_activity(repository))
    assert logged_gh_calls(log_path) == []

    # Advance past REPO_ACTIVITY_TTL_S: conditional refresh hits 304 on both endpoints!
    fixed_clock[0] = FETCHED_AT + timedelta(seconds=REPO_ACTIVITY_TTL_S + 10)
    assert refresh_wanted(repository)
    asyncio.run(refresh_repo_activity(repository))

    second = read_repo_activity(repository.home, repository.slug, repository.source)
    assert second is not None and second.payload is not None
    assert second.revision == first.revision
    assert second.activity_etag == first.activity_etag
    assert second.events_etag == first.events_etag
    assert second.payload.activity_items == first.payload.activity_items
    assert second.payload.event_items == first.payload.event_items

    # Zero core rate-limit points spent on 304 responses!
    assert gh_budget.automatic_spent(fixed_clock[0]) == spent_after_first

    # Content-derived revision is unchanged; ETag changes only when fetched_at/last_refresh move,
    # while env2.revision stays identical.
    env2 = activity_envelope(view, window=UpdatesWindow.all, now_s=NOW_S)
    assert env2["revision"] == env1["revision"]
    assert env2["state"] == "current"
    assert etag1.startswith('"') and etag1.endswith('"')


def test_unconditional_304_refuses_and_preserves_last_known_good(
    repository: ListedRepository,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    # 1. Cold cache receiving an unexpected 304 records gh_failed with empty payload.
    api = {
        ACTIVITY_PATH: {"status": 304, "headers": {}, "body": None},
        EVENTS_PATH: activity_entries()[EVENTS_PATH],
    }
    _install_gh(tmp_path, monkeypatch, api)
    asyncio.run(refresh_repo_activity(repository))
    rec = read_repo_activity(repository.home, repository.slug, repository.source)
    assert rec is not None and rec.payload is None
    assert rec.last_refresh.outcome == "gh_failed"

    # 2. Seed a prior valid snapshot without ETags (e.g. after stepped-down or damaged-ETag
    # fetch), then inject an unconditional 304: refusal MUST preserve last-known-good!
    fixed_clock[0] = FETCHED_AT + timedelta(seconds=10)
    prior_rev = _seed_sample_activity(
        repository,
        fetched_at=utc_stamp(fixed_clock[0]),
        activity_etag=None,
        events_etag=None,
    )
    fixed_clock[0] = FETCHED_AT + timedelta(seconds=REPO_ACTIVITY_TTL_S + 20)
    asyncio.run(refresh_repo_activity(repository, retry=True))
    after = read_repo_activity(repository.home, repository.slug, repository.source)
    assert after is not None and after.payload is not None
    assert after.revision == prior_rev
    assert len(after.payload.activity_items) == 3
    assert after.last_refresh.outcome == "gh_failed"


def test_page_too_large_steps_down_and_records_backoff_on_overflow(
    repository: ListedRepository,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    _install_gh(tmp_path, monkeypatch, activity_entries())
    seen_calls: list[tuple[str, str | None]] = []
    real_get_response = gh_lists.get_response

    async def stepdown_get_response(path: str, *, etag: str | None, now: Any) -> Any:
        seen_calls.append((path, etag))
        if "/events?per_page=100" in path:
            raise PageTooLargeError("events page exceeded GH_API_MAX_BYTES")
        if "/events?per_page=50" in path:
            body = json.dumps(activity_entries()[EVENTS_PATH]["body"]).encode("utf-8")
            return gh.GhResponse(
                status=200,
                headers={"etag": 'W/"ev-50"', "x-poll-interval": "60"},
                body=body,
            )
        return await real_get_response(path, etag=etag, now=now)

    monkeypatch.setattr(activity, "get_response", stepdown_get_response)
    asyncio.run(refresh_repo_activity(repository))

    first = read_repo_activity(repository.home, repository.slug, repository.source)
    assert first is not None and first.payload is not None
    assert first.last_refresh.outcome == "succeeded"
    assert first.activity_etag is not None
    # Stepped-down per_page=50 must NOT save its partial-page ETag for future per_page=100 probes.
    assert first.events_etag is None
    assert len(first.payload.event_items) == 4
    events_calls = [(p, e) for p, e in seen_calls if "/events?" in p]
    assert events_calls == [
        ("repos/octo/demo/events?per_page=100", None),
        ("repos/octo/demo/events?per_page=50", None),
    ]

    # When even per_page=1 raises GhOutputTooLargeError -> PageTooLargeError, refresh records
    # record_too_large with backoff and preserves last-known-good instead of crashing uncaught.
    fixed_clock[0] = FETCHED_AT + timedelta(seconds=REPO_ACTIVITY_TTL_S + 30)
    prior_rev = first.revision
    prior_act_etag = first.activity_etag
    real_gh_api = gh.gh_api
    overflow_paths: list[str] = []

    async def overflowing_gh_api(path: str, *, etag: str | None = None, now: Any = None) -> Any:
        if "/events?" in path:
            overflow_paths.append(path)
            raise gh.GhOutputTooLargeError("exceeded GH_API_MAX_BYTES", state="gh_failed")
        return await real_gh_api(path, etag=etag, now=now)

    monkeypatch.setattr(activity, "get_response", real_get_response)
    monkeypatch.setattr(gh_lists, "gh_api", overflowing_gh_api)
    asyncio.run(refresh_repo_activity(repository, retry=True))

    assert overflow_paths == [
        f"repos/octo/demo/events?per_page={size}" for size in (100, 50, 25, 10, 1)
    ]
    after = read_repo_activity(repository.home, repository.slug, repository.source)
    assert after is not None and after.payload is not None
    assert after.revision == prior_rev
    assert after.activity_etag == prior_act_etag
    assert after.last_refresh.outcome == "record_too_large"
    # Backoff holds so subsequent non-retry polls do not immediately retry the oversized page.
    assert not refresh_wanted(repository)


def test_rolling_merge_caps_and_byte_budget_trimming(
    repository: ListedRepository,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    prior_act = [
        ActivityItem(
            id=i,
            activity_type="push",
            ref="refs/heads/main",
            after=OID_1,
            timestamp=f"2026-09-01T00:{i // 60:02d}:{i % 60:02d}Z",
        )
        for i in range(1, REPO_ACTIVITY_MAX_ITEMS + 20)
    ]
    incoming_act = [
        ActivityItem(
            id=10_000,
            activity_type="force_push",
            ref="refs/heads/main",
            before=OID_1,
            after=OID_2,
            timestamp="2026-09-16T18:00:00Z",
        )
    ]
    merged_act = merge_activity_items(prior_act, incoming_act)
    assert len(merged_act) == REPO_ACTIVITY_MAX_ITEMS
    assert merged_act[0].id == 10_000

    prior_ev = [
        EventItem(
            id=f"ev-{i:04d}",
            event_type="IssuesEvent",
            action="opened",
            number=i,
            title=f"Issue {i}",
            timestamp=f"2026-09-01T00:{i // 60:02d}:{i % 60:02d}Z",
        )
        for i in range(1, REPO_ACTIVITY_EVENTS_MAX_ITEMS + 25)
    ]
    incoming_ev = [
        EventItem(
            id="ev-newest",
            event_type="IssuesEvent",
            action="closed",
            number=999,
            title="Newest issue",
            timestamp="2026-09-16T18:00:00Z",
        )
    ]
    merged_ev = merge_event_items(prior_ev, incoming_ev)
    assert len(merged_ev) == REPO_ACTIVITY_EVENTS_MAX_ITEMS
    assert merged_ev[0].id == "ev-newest"

    # Byte-budget trimming stays strictly <= REPO_ACTIVITY_MAX_PAYLOAD_BYTES.
    huge_events = [
        EventItem(
            id=f"big-{i:04d}",
            event_type="IssuesEvent",
            action="opened",
            number=i,
            title="X" * 500,
            url=f"https://github.com/octo/demo/issues/{i}",
            timestamp=f"2026-09-02T00:{i // 60:02d}:{i % 60:02d}Z",
            actor=Actor(name="octocat", login="octocat", contributor_id="gh:octocat"),
        )
        for i in range(1, REPO_ACTIVITY_EVENTS_MAX_ITEMS + 1)
    ]
    huge_act = [
        ActivityItem(
            id=i,
            activity_type="push",
            ref="refs/heads/" + ("branch-" * 60),
            before=OID_1,
            after=OID_2,
            timestamp=f"2026-09-02T01:{i // 60:02d}:{i % 60:02d}Z",
            actor=Actor(name="octocat", login="octocat", contributor_id="gh:octocat"),
        )
        for i in range(1, REPO_ACTIVITY_MAX_ITEMS + 1)
    ]
    fitted, encoded = activity._fit_payload(  # pyright: ignore[reportPrivateUsage]
        fetched_at=STAMP,
        activity_checked_at=STAMP,
        events_checked_at=STAMP,
        events_poll_interval_s=60,
        activity_items=huge_act,
        event_items=huge_events,
    )
    assert len(encoded.encode("utf-8")) <= REPO_ACTIVITY_MAX_PAYLOAD_BYTES
    assert fitted.activity_items and fitted.event_items

    # End-to-end rolling merge across two live refreshes preserves prior items when new ones arrive.
    _install_gh(tmp_path, monkeypatch, activity_entries())
    asyncio.run(refresh_repo_activity(repository))
    first = read_repo_activity(repository.home, repository.slug, repository.source)
    assert first is not None and first.payload is not None
    assert {item.id for item in first.payload.activity_items} == {9001, 9002, 9003}

    fixed_clock[0] = FETCHED_AT + timedelta(seconds=REPO_ACTIVITY_TTL_S + 5)
    newer_api = activity_entries(
        activity_items=[
            {
                "id": 9004,
                "activity_type": "branch_deletion",
                "ref": "refs/heads/old-branch",
                "before": OID_2,
                "after": "0" * 40,
                "timestamp": "2026-09-16T18:05:00Z",
                "actor": {"login": "octocat", "type": "User"},
            }
        ],
        event_items=[],
    )
    _install_gh(tmp_path, monkeypatch, newer_api)
    asyncio.run(refresh_repo_activity(repository))
    second = read_repo_activity(repository.home, repository.slug, repository.source)
    assert second is not None and second.payload is not None
    assert {item.id for item in second.payload.activity_items} == {9001, 9002, 9003, 9004}
    assert second.payload.activity_items[0].id == 9004
    assert second.revision != first.revision


def test_non_ascii_near_cap_payload_persists_and_decodes_in_repo_ops(
    repository: ListedRepository,
    fixed_clock: list[Any],
) -> None:
    """UTF-8 payloads fitted near REPO_ACTIVITY_MAX_PAYLOAD_BYTES persist without ASCII-escape blowup."""
    non_ascii_events = [
        EventItem(
            id=f"utf8-{i:04d}",
            event_type="IssuesEvent",
            action="opened",
            number=i,
            title="Кириллица 日本語 🚀 " * 14,
            url=f"https://github.com/octo/demo/issues/{i}",
            timestamp=f"2026-09-02T00:{i // 60:02d}:{i % 60:02d}Z",
            actor=Actor(name="Октокат", login="octocat", contributor_id="gh:octocat"),
        )
        for i in range(1, REPO_ACTIVITY_EVENTS_MAX_ITEMS + 1)
    ]
    non_ascii_act = [
        ActivityItem(
            id=i,
            activity_type="push",
            ref="refs/heads/релиз-日本語-" + ("é" * 80),
            before=OID_1,
            after=OID_2,
            timestamp=f"2026-09-02T01:{i // 60:02d}:{i % 60:02d}Z",
            actor=Actor(name="Октокат", login="octocat", contributor_id="gh:octocat"),
        )
        for i in range(1, REPO_ACTIVITY_MAX_ITEMS + 1)
    ]
    fitted, encoded = activity._fit_payload(  # pyright: ignore[reportPrivateUsage]
        fetched_at=STAMP,
        activity_checked_at=STAMP,
        events_checked_at=STAMP,
        events_poll_interval_s=60,
        activity_items=non_ascii_act,
        event_items=non_ascii_events,
    )
    utf8_bytes = len(encoded.encode("utf-8"))
    assert 100_000 < utf8_bytes <= REPO_ACTIVITY_MAX_PAYLOAD_BYTES
    # Prove ensure_ascii=True WOULD have blown past the 152 KiB row cap on this payload.
    assert len(json.dumps(fitted.model_dump(mode="json"), separators=(",", ":"))) > 152 * 1024

    rev = compute_activity_revision(fitted.activity_items, fitted.event_items)
    assert publish_repo_activity(
        repository,
        reader=f"gh:{READER}",
        payload=fitted,
        revision=rev,
        activity_etag='W/"utf8-a"',
        events_etag='W/"utf8-e"',
        stamp=PullRefreshStamp(outcome="succeeded", at=STAMP, reader=f"gh:{READER}"),
    )
    rec = read_repo_activity(
        repository.home, repository.slug, repository.source, reader=f"gh:{READER}"
    )
    assert rec is not None and rec.payload is not None
    assert rec.revision == rev
    assert rec.payload.event_items[0].title == non_ascii_events[0].title
    assert rec.payload.activity_items[0].ref == non_ascii_act[0].ref


def test_x_poll_interval_clamped_and_honored_for_freshness(
    repository: ListedRepository,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    _install_gh(tmp_path, monkeypatch, activity_entries(poll_interval=300))
    asyncio.run(refresh_repo_activity(repository))
    rec = read_repo_activity(repository.home, repository.slug, repository.source)
    assert rec is not None and rec.payload is not None
    assert rec.payload.events_poll_interval_s == 300
    assert effective_freshness_s(rec.payload) == 300.0

    # At +200s (> REPO_ACTIVITY_TTL_S = 180s, < 300s), still fresh!
    fixed_clock[0] = FETCHED_AT + timedelta(seconds=200)
    assert not refresh_wanted(repository)

    # At +305s, due again; huge poll interval clamps at 3600s.
    fixed_clock[0] = FETCHED_AT + timedelta(seconds=305)
    assert refresh_wanted(repository)
    _install_gh(tmp_path, monkeypatch, activity_entries(poll_interval=99_999))
    asyncio.run(refresh_repo_activity(repository))
    rec2 = read_repo_activity(repository.home, repository.slug, repository.source)
    assert rec2 is not None and rec2.payload is not None
    assert rec2.payload.events_poll_interval_s == 3_600


# ── 3. Rate-hold safety, monotonic observed_at, account switch, URL security ─


def test_cross_key_active_rate_hold_blocks_concurrent_writes_and_never_shortens_reset(
    repository: ListedRepository,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    reset_later = utc_stamp(FETCHED_AT + timedelta(minutes=30))
    reset_sooner = utc_stamp(FETCHED_AT + timedelta(minutes=5))
    bare_hold = PullRefreshStamp(
        outcome="rate_limited",
        message="rate limited",
        reset_at=reset_later,
        at=STAMP,
        reader=None,
    )
    assert publish_repo_activity(
        repository,
        reader=None,
        payload=None,
        revision="",
        activity_etag=None,
        events_etag=None,
        stamp=bare_hold,
    )

    # An authenticated writer cannot shadow the bare "" rate-limit hold!
    act_items = parse_activity_items(activity_entries()[ACTIVITY_PATH]["body"])
    payload = activity.RepoActivityPayload(fetched_at=STAMP, activity_items=act_items)
    later_at = utc_stamp(FETCHED_AT + timedelta(seconds=10))
    assert not publish_repo_activity(
        repository,
        reader=f"gh:{READER}",
        payload=payload,
        revision=compute_activity_revision(act_items, ()),
        activity_etag='W/"a"',
        events_etag='W/"e"',
        stamp=PullRefreshStamp(outcome="succeeded", at=later_at, reader=f"gh:{READER}"),
    )

    # Same-key shorter reset_at never shortens an active rate-limit hold!
    shorter_hold = PullRefreshStamp(
        outcome="rate_limited",
        message="shorter",
        reset_at=reset_sooner,
        at=later_at,
        reader=None,
    )
    assert not publish_repo_activity(
        repository,
        reader=None,
        payload=None,
        revision="",
        activity_etag=None,
        events_etag=None,
        stamp=shorter_hold,
    )

    # refresh_wanted respects the active bare rate hold even with retry=True!
    assert not refresh_wanted(repository, retry=True)

    # Also test shared catalog list_refresh:all rate hold stops activity refresh with zero gh calls.
    clear_pulls(repository.home, repository.slug)
    catalog_hold = PullRefreshStamp(
        outcome="rate_limited",
        message="catalog rate limited",
        reset_at=reset_later,
        at=STAMP,
        reader=f"gh:{READER}",
    )
    write_repo_op(
        repository.home, repository.slug, "list_refresh:all", catalog_hold.model_dump_json()
    )
    log_path = _install_gh(tmp_path, monkeypatch, activity_entries())
    assert not refresh_wanted(repository, retry=True)
    asyncio.run(refresh_repo_activity(repository, retry=True))
    assert logged_gh_calls(log_path) == []


def test_authenticated_rate_limit_failure_preserves_longer_bare_row_rate_hold(
    repository: ListedRepository,
    fixed_clock: list[Any],
) -> None:
    """An authenticated failure write preserving a cached payload must never delete a bare rate hold."""
    cached_rev = _seed_sample_activity(repository)
    reset_later = utc_stamp(FETCHED_AT + timedelta(minutes=30))
    reset_sooner = utc_stamp(FETCHED_AT + timedelta(minutes=5))
    later_at = utc_stamp(FETCHED_AT + timedelta(seconds=10))

    assert publish_repo_activity(
        repository,
        reader=None,
        payload=None,
        revision="",
        activity_etag=None,
        events_etag=None,
        stamp=PullRefreshStamp(
            outcome="rate_limited",
            message="primary rate limit during active_account",
            reset_at=reset_later,
            at=STAMP,
            reader=None,
        ),
    )

    # Cached reader writes a shorter authenticated rate_limited failure (preserving its payload).
    assert publish_repo_activity(
        repository,
        reader=f"gh:{READER}",
        payload=None,
        revision="",
        activity_etag=None,
        events_etag=None,
        stamp=PullRefreshStamp(
            outcome="rate_limited",
            message="shorter reader rate limit",
            reset_at=reset_sooner,
            at=later_at,
            reader=f"gh:{READER}",
        ),
    )

    # Bare "" row MUST remain in repo_ops and keep the longer reset_at active!
    db_path = repository.home / source_pulls_directory(repository.slug) / "catalog.sqlite3"
    with sqlite3.connect(db_path) as conn:
        keys = {row[0] for row in conn.execute("SELECT key FROM repo_ops")}
    assert "repo_activity:" in keys
    assert f"repo_activity:gh:{READER}" in keys

    snap = read_activity_snapshot(repository, reader=f"gh:{READER}")
    assert snap.active_hold is not None
    assert snap.active_hold.reset_at == reset_later
    assert snap.activity_row is not None and snap.activity_row.payload is not None
    assert snap.activity_row.revision == cached_rev

    # Even after reset_sooner elapses, the longer bare hold still blocks refresh_wanted(retry=True).
    fixed_clock[0] = FETCHED_AT + timedelta(minutes=10)
    assert not refresh_wanted(repository, retry=True)


def test_monotonic_observed_at_rejects_older_write_and_failure_preserves_last_known_good(
    repository: ListedRepository,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    later_stamp = utc_stamp(FETCHED_AT + timedelta(seconds=60))
    rev = _seed_sample_activity(repository, fetched_at=later_stamp)

    # Older write (stamp.at < existing observed_at) is rejected.
    older_payload = activity.RepoActivityPayload(
        fetched_at=STAMP, activity_items=(), event_items=()
    )
    assert not publish_repo_activity(
        repository,
        reader=f"gh:{READER}",
        payload=older_payload,
        revision="older",
        activity_etag='W/"old"',
        events_etag='W/"old"',
        stamp=PullRefreshStamp(outcome="succeeded", at=STAMP, reader=f"gh:{READER}"),
    )
    kept = read_repo_activity(repository.home, repository.slug, repository.source)
    assert kept is not None and kept.revision == rev

    # Subsequent offline network failure preserves last-known-good payload, revision, and ETags!
    fixed_clock[0] = FETCHED_AT + timedelta(seconds=REPO_ACTIVITY_TTL_S + 120)
    _install_gh(
        tmp_path,
        monkeypatch,
        activity_entries(),
        api_failure={"stderr": "error connecting to api.github.com\n", "exit": 1},
    )
    asyncio.run(refresh_repo_activity(repository, retry=True))
    snap_after_fail = read_activity_snapshot(repository)
    assert snap_after_fail.durable_stamp is not None
    assert snap_after_fail.durable_stamp.outcome == "network_error"
    after_fail = snap_after_fail.activity_row
    assert after_fail is not None and after_fail.payload is not None
    assert after_fail.revision == rev
    assert after_fail.activity_etag == 'W/"act-1"'
    assert after_fail.events_etag == 'W/"ev-1"'

    # Reader-scoped upstream failure also preserves payload, revision, and ETags in place.
    fixed_clock[0] = FETCHED_AT + timedelta(seconds=REPO_ACTIVITY_TTL_S + 240)
    _install_gh(
        tmp_path,
        monkeypatch,
        {
            **activity_entries(),
            "repos/octo/demo/activity?per_page=100": {
                "status": 503,
                "body": {"message": "Service Unavailable"},
            },
        },
    )
    asyncio.run(refresh_repo_activity(repository, retry=True))
    after_503 = read_repo_activity(
        repository.home, repository.slug, repository.source, reader=f"gh:{READER}"
    )
    assert after_503 is not None and after_503.payload is not None
    assert after_503.revision == rev
    assert after_503.activity_etag == 'W/"act-1"'
    assert after_503.events_etag == 'W/"ev-1"'
    assert after_503.last_refresh.outcome == "github_unavailable"


def test_account_switch_during_refresh_discards_payload_and_records_account_changed(
    repository: ListedRepository,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    _install_gh(tmp_path, monkeypatch, activity_entries())
    accounts = iter([READER, ANOTHER_READER])

    async def switching_account() -> str:
        return next(accounts)

    monkeypatch.setattr(activity, "active_account", switching_account)
    asyncio.run(refresh_repo_activity(repository))
    rec = read_repo_activity(repository.home, repository.slug, repository.source)
    assert rec is not None and rec.payload is None
    assert rec.last_refresh.outcome == "account_changed"


def test_reader_isolation_separates_accounts_and_clear_pulls_wipes_activity_and_unwritten(
    repository: ListedRepository,
    fixed_clock: list[Any],
) -> None:
    rev_a = _seed_sample_activity(repository, reader=f"gh:{READER}")
    later = utc_stamp(FETCHED_AT + timedelta(seconds=5))
    rev_b = _seed_sample_activity(repository, reader=f"gh:{ANOTHER_READER}", fetched_at=later)

    row_a = read_repo_activity(
        repository.home, repository.slug, repository.source, reader=f"gh:{READER}"
    )
    row_b = read_repo_activity(
        repository.home, repository.slug, repository.source, reader=f"gh:{ANOTHER_READER}"
    )
    assert row_a is not None and row_a.revision == rev_a
    assert row_b is not None and row_b.revision == rev_b

    # clear_pulls removes catalog.sqlite3 (including repo_activity) and clears _UNWRITTEN.
    activity._UNWRITTEN.remember(  # pyright: ignore[reportPrivateUsage]
        repository, PullRefreshStamp(outcome="network_error", at=later, reader=f"gh:{READER}")
    )
    cleared = clear_pulls(repository.home, repository.slug)
    assert cleared >= 1
    assert read_repo_activity(repository.home, repository.slug, repository.source) is None
    assert activity.last_refresh(repository.home, repository.source) is None


def test_same_second_bare_failure_never_shadows_newer_authenticated_success(
    repository: ListedRepository,
    fixed_clock: list[Any],
) -> None:
    # 1. Bare "" failure written first in UTC second T, then authenticated success in SAME second T.
    bare_fail = PullRefreshStamp(
        outcome="not_logged_in",
        message="sign in",
        at=STAMP,
        reader=None,
    )
    assert publish_repo_activity(
        repository,
        reader=None,
        payload=None,
        revision="",
        activity_etag=None,
        events_etag=None,
        stamp=bare_fail,
    )
    rev = _seed_sample_activity(repository, reader=f"gh:{READER}", fetched_at=STAMP)

    rec = read_repo_activity(repository.home, repository.slug, repository.source)
    assert rec is not None
    assert rec.reader == f"gh:{READER}"
    assert rec.revision == rev
    assert rec.last_refresh.outcome == "succeeded"

    view = ActivityView(repository, None, False, False)
    env = activity_envelope(view, window=UpdatesWindow.all, now_s=NOW_S)
    assert env["state"] == "current"
    assert env["reader"] == f"gh:{READER}"

    # 2. Even when an older authenticated row has a smaller SQLite rowid than a bare "" row
    # (in-place upsert), monotonic seq ensures the newer same-second authenticated write wins.
    t2 = utc_stamp(FETCHED_AT + timedelta(seconds=20))
    assert publish_repo_activity(
        repository,
        reader=None,
        payload=None,
        revision="",
        activity_etag=None,
        events_etag=None,
        stamp=PullRefreshStamp(outcome="network_error", message="offline", at=t2, reader=None),
    )
    assert publish_repo_activity(
        repository,
        reader=f"gh:{READER}",
        payload=None,
        revision="",
        activity_etag=None,
        events_etag=None,
        stamp=PullRefreshStamp(
            outcome="gh_failed", message="upstream", at=t2, reader=f"gh:{READER}"
        ),
    )
    latest = read_repo_activity(repository.home, repository.slug, repository.source)
    assert latest is not None
    assert latest.reader == f"gh:{READER}"
    assert latest.last_refresh.outcome == "gh_failed"
    assert latest.payload is not None and latest.revision == rev


def test_corrupted_stored_etags_are_discarded_on_read_and_self_heal_on_refresh(
    repository: ListedRepository,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    _seed_sample_activity(repository)
    db_path = _catalog_db_path(repository)
    LOCAL_SQLITE_POOL.close_database(repository.home, source_pulls_catalog(repository.slug))
    pull_catalog.clear_warm_overlay()
    with contextlib.closing(sqlite3.connect(db_path)) as db, db:
        (raw_body,) = db.execute(
            "SELECT body FROM repo_ops WHERE key = ?", (f"repo_activity:gh:{READER}",)
        ).fetchone()
        tampered = json.loads(raw_body)
        tampered["activity_etag"] = "bad-etag\r\nX-Injected: 1"
        tampered["events_etag"] = "unquoted-bad-etag"
        db.execute(
            "UPDATE repo_ops SET body = ? WHERE key = ?",
            (json.dumps(tampered), f"repo_activity:gh:{READER}"),
        )

    decoded = read_repo_activity(repository.home, repository.slug, repository.source)
    assert decoded is not None and decoded.payload is not None
    assert decoded.activity_etag is None
    assert decoded.events_etag is None

    # Next refresh falls back to an unconditional fetch and self-heals with valid ETags.
    fixed_clock[0] = FETCHED_AT + timedelta(seconds=REPO_ACTIVITY_TTL_S + 15)
    _install_gh(tmp_path, monkeypatch, activity_entries())
    asyncio.run(refresh_repo_activity(repository, retry=True))
    healed = read_repo_activity(repository.home, repository.slug, repository.source)
    assert healed is not None and healed.payload is not None
    assert healed.last_refresh.outcome == "succeeded"
    assert healed.activity_etag is not None and healed.events_etag is not None


def test_safe_http_url_and_avatar_url_strip_poisoned_sqlite_rows_on_read(
    repository: ListedRepository,
    fixed_clock: list[Any],
) -> None:
    _seed_sample_activity(repository)
    _seed_sample_metadata(repository)

    # Directly poison persisted JSON in SQLite with javascript:, data:, and off-origin URLs.
    db_path = _catalog_db_path(repository)
    LOCAL_SQLITE_POOL.close_database(repository.home, source_pulls_catalog(repository.slug))
    pull_catalog.clear_warm_overlay()
    with contextlib.closing(sqlite3.connect(db_path)) as db, db:
        (raw_op,) = db.execute(
            "SELECT body FROM repo_ops WHERE key = ?", (f"repo_activity:gh:{READER}",)
        ).fetchone()
        poisoned_op = json.loads(raw_op)
        poisoned_op["payload"]["activity_items"][0]["actor"]["avatar_url"] = "javascript:alert(1)"
        poisoned_op["payload"]["event_items"][1]["url"] = "javascript:alert(2)"
        poisoned_op["payload"]["event_items"][1]["actor"]["avatar_url"] = "data:text/html,<script>"
        db.execute(
            "UPDATE repo_ops SET body = ? WHERE key = ?",
            (json.dumps(poisoned_op), f"repo_activity:gh:{READER}"),
        )
        (raw_meta,) = db.execute("SELECT payload_json FROM repo_metadata").fetchone()
        poisoned_meta = json.loads(raw_meta)
        poisoned_meta["releases"][0]["url"] = "javascript:alert(3)"
        poisoned_meta["releases"][0]["href"] = "data:text/html,evil"
        poisoned_meta["releases"][0]["actor"]["avatar_url"] = "javascript:alert(4)"
        poisoned_meta["releases"][1]["actor"]["avatar_url"] = "https://evil.example/tracker.png"
        db.execute(
            "UPDATE repo_metadata SET payload_json = ?",
            (json.dumps(poisoned_meta),),
        )

    view = ActivityView(repository, None, False, False)
    env = activity_envelope(view, window=UpdatesWindow.all, now_s=NOW_S)
    wire = json.dumps(env)
    assert "javascript:" not in wire
    assert "data:text/html" not in wire
    assert "evil.example" not in wire
    assert env["activity_items"][0]["actor"]["avatar_url"] is None
    assert env["event_items"][1]["url"] is None
    assert env["event_items"][1]["actor"]["avatar_url"] is None
    assert env["releases"][0]["url"] is None
    assert env["releases"][0]["href"] == "/view/"
    assert env["releases"][0]["actor"]["avatar_url"] is None
    assert env["releases"][1]["actor"]["avatar_url"] is None


def test_post_activity_refresh_not_due_reads_strictly_one_sqlite_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    checkout = tmp_path / "checkout"
    _init_git_repo(checkout)
    home = tmp_path / "home"
    build_empty_home(home)
    _install_gh(tmp_path, monkeypatch, activity_entries())

    with _serve(checkout, home, monkeypatch) as client:
        # Warm activity cache first.
        res = client.post("/api/plugin/github/activity-refresh", json={})
        assert res.status_code == 202 and res.json()["refresh"] == "started"
        settled = _wait_idle(client, ACTIVITY_ROUTE)
        assert settled["state"] == "current"

        # Count read_activity_snapshot calls on a 200 not_due POST.
        calls = 0
        real_read = activity.read_activity_snapshot

        def counted(*args: Any, **kwargs: Any) -> Any:
            nonlocal calls
            calls += 1
            return real_read(*args, **kwargs)

        monkeypatch.setattr(activity, "read_activity_snapshot", counted)
        res2 = client.post("/api/plugin/github/activity-refresh", json={})
        assert res2.status_code == 200
        assert res2.json()["refresh"] == "not_due"
        assert calls == 1


# ── 4. SQLite query plan, pull velocity, OperationalError, and ?branch= ──────


def test_pulls_velocity_uses_pulls_updated_number_index_attaches_open_health_and_degrades_on_interrupt(
    repository: ListedRepository,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    _seed_sample_activity(repository)
    _seed_sample_metadata(repository)

    open_ready: dict[str, Any] = {
        **head_item(21, "feat/ready", "Ready pull request", state="open"),
        "created_at": "2026-09-15T10:00:00Z",
        "updated_at": "2026-09-16T15:00:00Z",
    }
    open_ready["head"]["sha"] = OID_1
    open_ready["base"] = {**open_ready["base"], "ref": "main"}
    open_failing: dict[str, Any] = {
        **head_item(22, "feat/failing", "Failing pull request", state="open"),
        "created_at": "2026-09-15T11:00:00Z",
        "updated_at": "2026-09-16T16:00:00Z",
    }
    open_failing["head"]["sha"] = OID_2
    open_failing["base"] = {**open_failing["base"], "ref": "main"}
    merged_pr = {
        **head_item(23, "feat/merged", "Merged PR", state="closed", merged=True),
        "created_at": "2026-09-10T10:00:00Z",
        "updated_at": "2026-09-16T12:00:00Z",
        "merged_at": "2026-09-16T12:00:00Z",
        "closed_at": "2026-09-16T12:00:00Z",
    }
    closed_pr = {
        **head_item(24, "feat/closed", "Closed PR", state="closed", merged=False),
        "created_at": "2026-09-11T10:00:00Z",
        "updated_at": "2026-09-16T11:00:00Z",
        "closed_at": "2026-09-16T11:00:00Z",
    }
    seed_catalog(repository, [open_ready, open_failing, merged_pr, closed_pr])

    write_scan_stamp(
        repository.home,
        repository.slug,
        ScanStamp(
            outcome="succeeded",
            at=STAMP,
            started_at=STAMP,
            next_at=STAMP,
            reader=f"gh:{READER}",
            trigger="changed",
            pages=1,
            rows=2,
            cost=1,
            unknown=0,
            walked_at=STAMP,
            walked_numbers=(22, 21),
        ),
    )
    write_pull_status(
        repository,
        PullStatus(
            number=21,
            head=OID_1,
            base_ref="main",
            observed_at=STAMP,
            observed_by="scan",
            conflicts="mergeable",
            merge_state="clean",
            review_decision="approved",
            checks=ChecksSummary(
                state="success", counts={bucket: int(bucket == "pass") for bucket in BUCKETS}
            ),
        ),
    )
    write_pull_status(
        repository,
        PullStatus(
            number=22,
            head=OID_2,
            base_ref="main",
            observed_at=STAMP,
            observed_by="scan",
            conflicts="mergeable",
            merge_state="blocked",
            review_decision="approved",
            checks=ChecksSummary(
                state="failure", counts={bucket: int(bucket == "fail") for bucket in BUCKETS}
            ),
        ),
    )

    # Verify EXPLAIN QUERY PLAN uses pulls_updated_number for both windowed and unbounded queries.
    db_path = _catalog_db_path(repository)
    with contextlib.closing(sqlite3.connect(db_path)) as db:
        windowed_plan = " ".join(
            str(row[3])
            for row in db.execute(
                "EXPLAIN QUERY PLAN SELECT number, state, updated_at, body, merged_at "
                "FROM pulls WHERE updated_at >= ? ORDER BY updated_at DESC, number DESC LIMIT ?",
                ("2026-09-01T00:00:00Z", 2001),
            ).fetchall()
        )
        unbounded_plan = " ".join(
            str(row[3])
            for row in db.execute(
                "EXPLAIN QUERY PLAN SELECT number, state, updated_at, body, merged_at "
                "FROM pulls ORDER BY updated_at DESC, number DESC LIMIT ?",
                (2001,),
            ).fetchall()
        )
    assert "pulls_updated_number" in windowed_plan
    assert "pulls_updated_number" in unbounded_plan

    view = ActivityView(repository, None, False, False)
    env = activity_envelope(view, window=UpdatesWindow.d30, now_s=NOW_S)
    pv = env["pull_velocity"]
    assert pv == {
        "available": True,
        "opened": 4,
        "merged": 1,
        "closed": 1,
        "open_total": 2,
        "open_ready": 1,
        "open_failing": 1,
        "limited": False,
    }
    iv = env["issue_velocity"]
    assert iv["open_total"] == 5
    assert iv["opened"] == 1
    assert iv["closed"] == 1
    assert iv["bounded"] is True

    # Graceful sqlite3.OperationalError("interrupted") degradation preserves repo_activity & metadata!
    class _InterruptingPullsDb:
        def __init__(self, inner: sqlite3.Connection) -> None:
            self._inner = inner

        def execute(self, sql: str, params: Any = ()) -> Any:
            if "FROM pulls" in sql:
                raise sqlite3.OperationalError("interrupted")
            return self._inner.execute(sql, params)

    real_read_in_tx = activity._read_snapshot_in_tx  # pyright: ignore[reportPrivateUsage]

    def interrupting_tx(db: sqlite3.Connection, version: int, state: Any, **kwargs: Any) -> Any:
        return real_read_in_tx(
            cast(sqlite3.Connection, _InterruptingPullsDb(db)), version, state, **kwargs
        )

    monkeypatch.setattr(activity, "_read_snapshot_in_tx", interrupting_tx)
    degraded_snap = read_activity_snapshot(repository, since_s=NOW_S - 30 * 86_400)
    assert degraded_snap.pulls_available is False
    assert degraded_snap.pulls_degraded is True
    assert degraded_snap.pulls_limited is True
    assert degraded_snap.activity_row is not None and degraded_snap.activity_row.payload is not None
    assert len(degraded_snap.releases) == 2

    # When pulls_degraded is True, build_activity_envelope MUST NOT invoke ref_pulls_of.
    ref_pulls_calls = 0

    def forbid_ref_pulls(*_args: Any, **_kwargs: Any) -> Any:
        nonlocal ref_pulls_calls
        ref_pulls_calls += 1
        raise AssertionError("ref_pulls_of must not be called when pulls_available is False")

    monkeypatch.setattr(activity, "ref_pulls_of", forbid_ref_pulls)
    degraded_env = activity.build_activity_envelope(
        view, degraded_snap, window=UpdatesWindow.d30, now_s=NOW_S, branches=("feat/ready", "main")
    )
    assert ref_pulls_calls == 0
    assert degraded_env["branch_pulls"] == {"feat/ready": [], "main": []}


def test_branch_pulls_gated_on_pulls_available_prevents_cross_reader_leak(
    repository: ListedRepository,
    fixed_clock: list[Any],
) -> None:
    # Account A seeds a private PR on branch feat/secret.
    seed_catalog(
        repository,
        [head_item(99, "feat/secret", "Confidential feature", state="open")],
        reader=READER,
    )
    # Account B becomes the active reader and gets not_found_or_private on activity refresh.
    later = utc_stamp(FETCHED_AT + timedelta(seconds=30))
    assert publish_repo_activity(
        repository,
        reader=f"gh:{ANOTHER_READER}",
        payload=None,
        revision="",
        activity_etag=None,
        events_etag=None,
        stamp=PullRefreshStamp(
            outcome="not_found_or_private",
            message="not found or private",
            at=later,
            reader=f"gh:{ANOTHER_READER}",
        ),
    )

    view = ActivityView(repository, None, False, False)
    env = activity_envelope(
        view, window=UpdatesWindow.d30, now_s=NOW_S, branches=("feat/secret", "main")
    )
    assert env["state"] == "absent"
    assert env["reason"] == "not_found_or_private"
    assert env["reader"] is None
    assert env["pull_velocity"]["available"] is False
    assert env["branch_pulls"] == {"feat/secret": [], "main": []}
    assert "Confidential feature" not in json.dumps(env)


def test_partial_pull_catalog_reports_limited_velocity_and_truncated_updates_coverage(
    repository: ListedRepository,
    fixed_clock: list[Any],
) -> None:
    old_open = {
        **head_item(55, "feat/long-running", "Long-running open PR", state="open"),
        "created_at": "2025-01-01T00:00:00Z",
        "updated_at": "2026-09-16T10:00:00Z",
    }
    seed_catalog(repository, [old_open], complete=False)

    view = ActivityView(repository, None, False, False)
    env = activity_envelope(view, window=UpdatesWindow.d30, now_s=NOW_S)
    assert env["pull_velocity"]["available"] is True
    assert env["pull_velocity"]["limited"] is True

    shared = _SharedUpdatesSnapshot(repository)
    pr_source = PullRequestsUpdateSource(shared)

    # 1. Partial catalog with matching rows: truncated=True and covers_since from updated_at
    # (NOT created_at from 2025!).
    res_30d = asyncio.run(
        pr_source.read(
            UpdateSourceRequest(
                location=None,
                repo_context=None,
                window=UpdatesWindow.d30,
                scope=UpdatesScope.default,
                since_s=NOW_S - 30 * 86_400,
                until_s=None,
                now_s=NOW_S,
            )
        )
    )
    assert res_30d.coverage.state == "ready"
    assert res_30d.truncated is True
    assert res_30d.coverage.covers_since == "2026-09-16T10:00:00Z"

    # 2. Partial catalog with empty window slice (no rows updated inside the short window):
    # still truncated=True and covers_since falls back to checkpoint.watermark.
    after_update_s = int(pull_list.parse_stamp("2026-09-16T10:00:00Z").timestamp()) + 3600
    res_empty = asyncio.run(
        pr_source.read(
            UpdateSourceRequest(
                location=None,
                repo_context=None,
                window=UpdatesWindow.h24,
                scope=UpdatesScope.default,
                since_s=after_update_s,
                until_s=None,
                now_s=after_update_s + 3600,
            )
        )
    )
    assert res_empty.coverage.state == "ready"
    assert res_empty.truncated is True
    assert res_empty.coverage.covers_since == "2026-09-16T10:00:00Z"


def test_activity_route_branches_linked_pr_chips_and_strict_query_validation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    home = tmp_path / "home"
    build_empty_home(home)
    with _serve(plain, home, monkeypatch) as client:
        res = client.get(ACTIVITY_ROUTE)
        assert res.status_code == 200 and res.json()["state"] == "not_github"
        post = client.post("/api/plugin/github/activity-refresh", json={})
        assert post.status_code == 409 and post.json()["code"] == "not_github"

    checkout = tmp_path / "checkout"
    _init_git_repo(checkout)
    items = [
        head_item(42, "feat/activity", "Add activity dashboard", state="open"),
        head_item(43, "release/1,2", "Comma release branch PR", state="open"),
        head_item(41, "feat/merged", "Already merged", state="closed", merged=True),
    ]
    _install_gh(
        tmp_path,
        monkeypatch,
        {
            **activity_entries(),
            **repo_metadata_entries(),
            "graphql:open:start": ok(
                "graphql:open:start",
                {
                    "data": {
                        "viewer": {"login": READER},
                        "repository": {
                            "id": "R_demo",
                            "all": {"totalCount": 2},
                            "open": {"totalCount": 1},
                            "closed": {"totalCount": 1},
                            "latest": {"nodes": [{"updatedAt": STAMP}]},
                            "prefixHead": {"nodes": [{"number": 42, "updatedAt": STAMP}]},
                            "page": {
                                "nodes": [],
                                "pageInfo": {"hasNextPage": False, "endCursor": None},
                            },
                        },
                    }
                },
            ),
        },
    )

    with _serve(checkout, home, monkeypatch) as client:
        # First warm activity & metadata, and seed catalog for ref_pulls.
        res = client.post("/api/plugin/github/activity-refresh", json={})
        assert res.status_code == 202
        _wait_idle(client, ACTIVITY_ROUTE)

        from metabrowser.builtin_plugins.github.pull_list_route import served_repository

        served_repo = served_repository(app)
        assert served_repo is not None
        seed_catalog(served_repo, items)

        r = client.get(
            f"{ACTIVITY_ROUTE}?window=30d&now={NOW_S}"
            "&branch=main&branch=feat/activity&branch=release/1,2&branch=missing"
        )
        assert r.status_code == 200
        body = r.json()
        assert body["branch_pulls"]["main"] == []
        assert body["branch_pulls"]["missing"] == []
        assert [p["number"] for p in body["branch_pulls"]["feat/activity"]] == [42]
        assert [p["number"] for p in body["branch_pulls"]["release/1,2"]] == [43]

        # ETag 304 support.
        etag = r.headers["etag"]
        r304 = client.get(
            f"{ACTIVITY_ROUTE}?window=30d&now={NOW_S}"
            "&branch=main&branch=feat/activity&branch=release/1,2&branch=missing",
            headers={"if-none-match": etag},
        )
        assert r304.status_code == 304

        # Strict 400 validation: >20 repeated branch params, old ?branches=, empty/control branch,
        # unknown param, bad window, bad now, bad POST.
        too_many = "&".join(f"branch=b{i}" for i in range(21))
        assert client.get(f"{ACTIVITY_ROUTE}?{too_many}").status_code == 400
        assert client.get(f"{ACTIVITY_ROUTE}?branches=main,feat/activity").status_code == 400
        assert client.get(f"{ACTIVITY_ROUTE}?branch=").status_code == 400
        assert client.get(f"{ACTIVITY_ROUTE}?branch=%20main").status_code == 400
        assert client.get(f"{ACTIVITY_ROUTE}?branch=bad%0aname").status_code == 400
        assert client.get(f"{ACTIVITY_ROUTE}?bogus=1").status_code == 400
        assert client.get(f"{ACTIVITY_ROUTE}?window=5m").status_code == 400
        assert client.get(f"{ACTIVITY_ROUTE}?now=not-an-int").status_code == 400
        assert (
            client.post("/api/plugin/github/activity-refresh", json={"unknown": True}).status_code
            == 400
        )
        assert (
            client.post("/api/plugin/github/activity-refresh", json={"retry": "yes"}).status_code
            == 400
        )


# ── 5. Offline GET /api/plugin/github/release-markdown ────────────────────────


def test_release_markdown_inline_spilled_xss_sanitization_and_errors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    home = tmp_path / "home"
    build_empty_home(home)
    with _serve(plain, home, monkeypatch) as client:
        res = client.get("/api/plugin/github/release-markdown?id=RE_kwDOdemo0002")
        assert res.status_code == 409 and res.json()["code"] == "not_github"

    checkout = tmp_path / "checkout"
    _init_git_repo(checkout)
    _stage_and_publish_source(home, SOURCE, opened=False)
    # Install a fake gh that fails if called — GET release-markdown must stay strictly offline!
    log_path = _install_gh(
        tmp_path,
        monkeypatch,
        {},
        api_failure={"stderr": "must never invoke gh\n", "exit": 1},
    )

    with _serve(checkout, home, monkeypatch) as client:
        # Resolve checkout repository and seed inline + hostile + spilled release notes on disk.
        assert client.get("/api/plugin/github/activity").status_code == 200
        from metabrowser.builtin_plugins.github.pull_list_route import served_repository

        served_repo = served_repository(app)
        assert served_repo is not None

        # 1. Inline hostile release notes -> inert HTML with zero allowlist violations.
        _seed_sample_metadata(served_repo, release_notes=f"## Release\n\n{HOSTILE_COMMENT}")
        r_inline = client.get("/api/plugin/github/release-markdown?id=RE_kwDOdemo0002")
        assert r_inline.status_code == 200
        body = r_inline.json()
        assert body["release_id"] == "RE_kwDOdemo0002"
        assert body["tag_name"] == "v1.2.0"
        assert body["truncated"] is False
        assert isinstance(body["assets"], dict)
        assert body["assets"]["schema_version"] == "kpress-asset-manifest-v2"
        assert allowlist_violations(body["html"], pr_text=True) == []
        assert "<script" not in body["html"].lower()

        # Conditional 304 on ETag.
        etag = r_inline.headers["etag"]
        assert etag.startswith('"') and etag.endswith('"')
        r304 = client.get(
            "/api/plugin/github/release-markdown?id=RE_kwDOdemo0002",
            headers={"if-none-match": etag},
        )
        assert r304.status_code == 304

        # 2. Spilled Tier 2 ProviderBlobStore release notes.
        big_notes = "## Big Release\n\n" + ("- Improved performance across modules.\n" * 160)
        assert len(big_notes.encode("utf-8")) > REPO_METADATA_INLINE_RELEASE_NOTES_BYTES
        _seed_sample_metadata(served_repo, release_notes=big_notes)
        meta_rec = read_repo_metadata(served_repo.home, served_repo.slug, served_repo.source)
        assert meta_rec is not None and meta_rec.payload is not None
        assert meta_rec.payload.releases[0].notes_blob_key is not None

        r_spilled = client.get("/api/plugin/github/release-markdown?id=RE_kwDOdemo0002")
        assert r_spilled.status_code == 200
        spilled_body = r_spilled.json()
        assert spilled_body["truncated"] is False
        assert "Improved performance across modules." in spilled_body["html"]
        assert spilled_body["html"].count("Improved performance across modules.") == 160

        # 3. Unknown release ID -> 404; invalid query -> 400.
        r404 = client.get("/api/plugin/github/release-markdown?id=RE_unknown_999")
        assert r404.status_code == 404 and r404.json()["code"] == "release_not_found"
        assert client.get("/api/plugin/github/release-markdown").status_code == 400
        assert client.get("/api/plugin/github/release-markdown?id=../etc/passwd").status_code == 400
        assert client.get("/api/plugin/github/release-markdown?id=RE_1&extra=1").status_code == 400

        # 4. Fallback link_base percent-encodes release.tag_name when release.url is absent.
        db_path = _catalog_db_path(served_repo)
        LOCAL_SQLITE_POOL.close_database(served_repo.home, source_pulls_catalog(served_repo.slug))
        pull_catalog.clear_warm_overlay()
        with contextlib.closing(sqlite3.connect(db_path)) as db, db:
            (raw_meta,) = db.execute("SELECT payload_json FROM repo_metadata").fetchone()
            edited = json.loads(raw_meta)
            edited["releases"][0]["url"] = None
            edited["releases"][0]["tag_name"] = "pkg/v1.2 beta#rc?1"
            db.execute("UPDATE repo_metadata SET payload_json = ?", (json.dumps(edited),))

        captured_link_bases: list[str] = []
        real_render = activity.render_inert_markdown

        async def capture_render(text: str, **kwargs: Any) -> str:
            captured_link_bases.append(str(kwargs.get("link_base", "")))
            return await real_render(text, **kwargs)

        monkeypatch.setattr(activity, "render_inert_markdown", capture_render)
        r_encoded = client.get("/api/plugin/github/release-markdown?id=RE_kwDOdemo0002")
        assert r_encoded.status_code == 200
        assert captured_link_bases == [f"{CANONICAL}/releases/tag/pkg/v1.2%20beta%23rc%3F1"]

        # 5. Render deadline refusal -> 422 render_deadline.
        async def refuse(*_args: Any, **_kwargs: Any) -> str:
            raise InertRenderRefused("render_deadline")

        monkeypatch.setattr(activity, "render_inert_markdown", refuse)
        r422 = client.get("/api/plugin/github/release-markdown?id=RE_kwDOdemo0002")
        assert r422.status_code == 422 and r422.json()["code"] == "render_deadline"

    assert logged_gh_calls(log_path) == []


# ── 6. Full /api/updates & /api/updates/item GitHub integration ───────────────


@needs_git
def test_updates_integration_tier1_and_tier2_squash_pairing_actor_enrichment_ref_suppression_and_item(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    checkout = tmp_path / "checkout"
    oids = _init_git_repo(checkout)
    home = tmp_path / "home"
    build_empty_home(home)

    alice = contributor_user_node(
        "octocat",
        user_id="U_octocat",
        name="The Octocat",
        avatar_url="https://avatars.githubusercontent.com/u/583231?v=4",
    )
    octocat_actor = {
        "login": "octocat",
        "type": "User",
        "avatar_url": "https://avatars.githubusercontent.com/u/583231?v=4",
    }
    maintainer_actor = {
        "login": "maintainer",
        "type": "User",
        "avatar_url": "https://avatars.githubusercontent.com/u/9919?v=4",
    }
    custom_activity = [
        # Tier 1 /activity pr_merge matching C2 (pull request #41)
        {
            "id": 7001,
            "activity_type": "pr_merge",
            "ref": "refs/heads/main",
            "before": oids["c1"],
            "after": oids["c2"],
            "timestamp": "2026-09-16T12:00:05Z",
            "actor": octocat_actor,
        },
        # Two pushes within gap -> clumped UpdateRow
        {
            "id": 7002,
            "activity_type": "push",
            "ref": "refs/heads/feat/activity",
            "before": oids["c1"],
            "after": oids["c2"],
            "timestamp": "2026-09-16T15:00:00Z",
            "actor": maintainer_actor,
        },
        {
            "id": 7003,
            "activity_type": "push",
            "ref": "refs/heads/feat/activity",
            "before": oids["c2"],
            "after": oids["c3"],
            "timestamp": "2026-09-16T15:10:00Z",
            "actor": maintainer_actor,
        },
    ]
    custom_events = [
        # Tier 1 PullRequestEvent.merge_commit_sha for pull request #41
        {
            "id": "ev-7101",
            "type": "PullRequestEvent",
            "created_at": "2026-09-16T12:00:00Z",
            "actor": octocat_actor,
            "payload": {
                "action": "closed",
                "number": 41,
                "pull_request": {
                    "number": 41,
                    "title": "Add search index",
                    "html_url": f"{CANONICAL}/pull/41",
                    "merged": True,
                    "merge_commit_sha": oids["c2"],
                },
            },
        },
        # Two rapid comments on pull request #42 -> clumped comment UpdateRow
        {
            "id": "ev-7102",
            "type": "IssueCommentEvent",
            "created_at": "2026-09-16T16:00:00Z",
            "actor": maintainer_actor,
            "payload": {
                "action": "created",
                "issue": {
                    "number": 42,
                    "title": "Add activity dashboard",
                    "html_url": f"{CANONICAL}/pull/42",
                    "pull_request": {"url": "https://api.github.com/repos/octo/demo/pulls/42"},
                },
                "comment": {"id": 8001, "html_url": f"{CANONICAL}/pull/42#issuecomment-8001"},
            },
        },
        {
            "id": "ev-7103",
            "type": "IssueCommentEvent",
            "created_at": "2026-09-16T16:05:00Z",
            "actor": octocat_actor,
            "payload": {
                "action": "created",
                "issue": {
                    "number": 42,
                    "title": "Add activity dashboard",
                    "html_url": f"{CANONICAL}/pull/42",
                    "pull_request": {"url": "https://api.github.com/repos/octo/demo/pulls/42"},
                },
                "comment": {"id": 8002, "html_url": f"{CANONICAL}/pull/42#issuecomment-8002"},
            },
        },
    ]
    _install_gh(
        tmp_path,
        monkeypatch,
        {
            **activity_entries(activity_items=custom_activity, event_items=custom_events),
            **repo_metadata_entries(),
            **contributor_profiles_entries(
                commits={
                    oids["c1"]: {
                        "oid": oids["c1"],
                        "author": {"email": "alice@example.com", "name": "Alice", "user": alice},
                    }
                }
            ),
        },
    )

    with _serve(checkout, home, monkeypatch) as client:
        # Step A: Before activity-refresh, github-activity is pending and does NOT suppress refs ref-moved.
        r_before = client.get(f"/api/updates?window=30d&scope=all&sync=1&now={NOW_S}")
        assert r_before.status_code == 200
        before_body = r_before.json()
        sources_before = {s["id"]: s for s in before_body["sources"]}
        assert sources_before["github-activity"]["state"] == "pending"
        assert sources_before["pull-requests"]["state"] == "pending"
        assert any(
            row["type"] == "event" and row["kind"] == "ref-moved" for row in before_body["rows"]
        )

        # Step B: Run activity-refresh first (claims checkout source in home), then seed catalog, metadata & contributors.
        res_act = client.post("/api/plugin/github/activity-refresh", json={})
        assert res_act.status_code == 202
        _wait_idle(client, ACTIVITY_ROUTE)

        from metabrowser.builtin_plugins.github.pull_list_route import served_repository

        served_repo = served_repository(app)
        assert served_repo is not None
        pull_42: dict[str, Any] = {
            **head_item(42, "feat/activity", "Add activity dashboard", state="open"),
            "user": octocat_actor,
            "created_at": "2026-09-15T10:00:00Z",
            "updated_at": "2026-09-16T16:05:00Z",
        }
        pull_42["base"] = {**pull_42["base"], "ref": "main"}
        pull_41: dict[str, Any] = {
            **head_item(41, "feat/search", "Add search index", state="closed", merged=True),
            "user": octocat_actor,
            "created_at": "2026-09-15T08:00:00Z",
            "updated_at": "2026-09-16T12:00:00Z",
            "merged_at": "2026-09-16T12:00:00Z",
            "closed_at": "2026-09-16T12:00:00Z",
        }
        pull_41["base"] = {**pull_41["base"], "ref": "main"}
        pull_40: dict[str, Any] = {
            **head_item(40, "fix/docs", "Fix docs typo", state="closed", merged=True),
            "user": maintainer_actor,
            "created_at": "2026-09-15T07:00:00Z",
            "updated_at": "2026-09-16T13:00:10Z",
            "merged_at": "2026-09-16T13:00:10Z",
            "closed_at": "2026-09-16T13:00:10Z",
        }
        pull_40["base"] = {**pull_40["base"], "ref": "main"}
        seed_catalog(served_repo, [pull_42, pull_41, pull_40])
        _seed_sample_metadata(served_repo)
        octocat_profile = ContributorProfile(
            login="octocat",
            name="The Octocat",
            avatar_url="https://avatars.githubusercontent.com/u/583231?s=40",
            avatar_url_large="https://avatars.githubusercontent.com/u/583231?s=80",
            html_url="https://github.com/octocat",
        )
        publish_contributors(
            served_repo,
            reader=f"gh:{READER}",
            attributions=[
                CommitAttributionWrite(
                    oid=oids["c1"],
                    email_hash=hash_email("alice@example.com"),
                    status="resolved",
                    login="octocat",
                    resolved_at=STAMP,
                )
            ],
            profiles=[(octocat_profile, compute_profile_revision(octocat_profile), STAMP)],
            stamp=PullRefreshStamp(outcome="succeeded", at=STAMP, reader=f"gh:{READER}"),
        )

        # Step C: Query /api/updates on default scope and verify pairing, enrichment, suppression, and coverage!
        r_after = client.get(f"/api/updates?window=30d&scope=all&sync=1&now={NOW_S}")
        assert r_after.status_code == 200
        after_body = r_after.json()
        raw_wire = json.dumps(after_body)
        assert "alice@example.com" not in raw_wire
        assert "bob@example.com" not in raw_wire

        sources_after = {s["id"]: s for s in after_body["sources"]}
        assert sources_after["pull-requests"]["state"] == "ready"
        assert sources_after["github-activity"]["state"] == "ready"
        assert sources_after["github-activity"]["covers_since"] is not None

        # Fallback refs ref-moved rows are suppressed while github-activity is ready!
        assert not any(
            row["type"] == "event" and row["kind"] == "ref-moved" for row in after_body["rows"]
        )

        # Tier 1 pairing: pull request #41 merged carries detail.merge_commit == C2; standalone C2 & /activity pr_merge suppressed!
        merged_rows = [
            row
            for row in after_body["rows"]
            if row["type"] == "event"
            and row["kind"] == "merged"
            and row["subject"]["type"] == "pull-request"
        ]
        by_pr = {row["subject"]["id"]: row for row in merged_rows}
        assert by_pr["41"]["detail"]["merge_commit"]["id"] == oids["c2"]
        assert by_pr["41"]["associated_count"] == 1
        assert by_pr["41"]["associated"][0]["subject"]["id"] == oids["c2"]
        assert by_pr["41"]["tier"] == 1
        assert by_pr["41"]["verb"] == "merged"
        # Tier 2b pairing: pull request #40 merged carries detail.merge_commit == C3!
        assert by_pr["40"]["detail"]["merge_commit"]["id"] == oids["c3"]
        assert by_pr["40"]["associated_count"] == 1
        assert by_pr["40"]["associated"][0]["subject"]["id"] == oids["c3"]

        # Duplicate commit rows for C2 and C3 and the redundant /activity pr_merge row are gone!
        standalone_commits = [
            row for row in after_body["rows"] if row["type"] == "event" and row["kind"] == "commit"
        ]
        assert [row["subject"]["id"] for row in standalone_commits] == [oids["c1"]]

        # Actor enrichment: local Git commit C1 is enriched with gh:octocat!
        c1_row = standalone_commits[0]
        assert c1_row["actor"]["login"] == "octocat"
        assert c1_row["actor"]["contributor_id"] == "gh:octocat"
        assert c1_row["actor"]["name"] == "The Octocat"

        # Bidirectional ?actor= filter: gh:octocat matches local commit C1 AND pull request #41/#42!
        r_gh_actor = client.get(
            f"/api/updates?window=30d&scope=all&actor=gh:octocat&sync=1&now={NOW_S}"
        )
        assert r_gh_actor.status_code == 200
        gh_actor_subjects = {
            (row["subject"]["type"], row["subject"]["id"]) for row in r_gh_actor.json()["rows"]
        }
        assert ("commit", oids["c1"]) in gh_actor_subjects
        assert ("pull-request", "41") in gh_actor_subjects

        # Bidirectional ?actor=git:<12-hex> matches GitHub pull request #41/#42 too!
        alice_git_id = contributor_id_for("Alice", "alice@example.com")
        r_git_actor = client.get(
            f"/api/updates?window=30d&scope=all&actor={alice_git_id}&sync=1&now={NOW_S}"
        )
        assert r_git_actor.status_code == 200
        git_actor_subjects = {
            (row["subject"]["type"], row["subject"]["id"]) for row in r_git_actor.json()["rows"]
        }
        assert ("commit", oids["c1"]) in git_actor_subjects
        assert ("pull-request", "41") in git_actor_subjects

        # GithubActivityUpdateSource forwards actor_map/actor_aliases even without pull-requests!
        r_act_only = client.get(
            f"/api/updates?sources=commits,github-activity&window=30d&scope=all&actor=gh:octocat&sync=1&now={NOW_S}"
        )
        assert r_act_only.status_code == 200
        act_only_commits = [
            row
            for row in r_act_only.json()["rows"]
            if row["type"] == "event" and row["kind"] == "commit"
        ]
        assert any(
            row["subject"]["id"] == oids["c1"] and row["actor"]["login"] == "octocat"
            for row in act_only_commits
        )

        # Clumped push UpdateRow & comment UpdateRow resolve cleanly via /api/updates/item!
        update_rows = [row for row in after_body["rows"] if row["type"] == "update"]
        push_update = next(row for row in update_rows if "pushes" in row["counts"])
        comment_update = next(row for row in update_rows if "comments" in row["counts"])
        assert push_update["counts"]["pushes"] == 2
        assert push_update["title"] == "feat/activity"
        assert push_update["detail"] == {
            "pull_number": 42,
            "pull_title": "Add activity dashboard",
        }
        assert comment_update["counts"]["comments"] == 2
        assert comment_update["title"] == "Add activity dashboard"

        for upd in (push_update, comment_update):
            r_item = client.get(
                "/api/updates/item",
                params={
                    "type": "update",
                    "id": upd["id"],
                    "window": "30d",
                    "scope": "all",
                    "now": str(NOW_S),
                },
            )
            assert r_item.status_code == 200, r_item.text
            item_body = r_item.json()
            assert item_body["item"]["id"] == upd["id"]
            assert len(item_body["member_summaries"]) == 2

        # Deterministic generation across repeated requests.
        r_repeat = client.get(f"/api/updates?window=30d&scope=all&sync=1&now={NOW_S}")
        assert r_repeat.status_code == 200
        assert r_repeat.json()["generation"] == after_body["generation"]

        # When github-activity ages to stale, supersedes_kinds is empty and refs/ref-moved returns!
        fixed_clock[0] = FETCHED_AT + timedelta(seconds=REPO_ACTIVITY_TTL_S + 30)
        r_stale = client.get(f"/api/updates?window=30d&scope=all&sync=1&now={NOW_S}")
        assert r_stale.status_code == 200
        stale_body = r_stale.json()
        stale_sources = {s["id"]: s for s in stale_body["sources"]}
        assert stale_sources["github-activity"]["state"] == "stale"
        assert any(
            row["type"] == "event" and row["kind"] == "ref-moved" for row in stale_body["rows"]
        )


def test_parse_helpers_edge_cases() -> None:
    assert parse_activity_query({}).window is UpdatesWindow.d30
    assert parse_activity_query(
        {"window": "7d", "now": "1700000000", "branch": ["main", "release/1,2", "main"]}
    ).branches == (
        "main",
        "release/1,2",
    )
    assert parse_activity_query({"branch": "release/1,2"}).branches == ("release/1,2",)
    assert parse_release_markdown_query({"id": "RE_kwDOdemo0002"}) == "RE_kwDOdemo0002"
    assert activity_refresh_request({"retry": True, "speculative": False}).retry is True

    # Unknown activity/event types and malformed rows are skipped safely.
    assert parse_activity_items(["bad", {"id": -1}, {"id": 1, "activity_type": "unknown"}]) == ()
    assert (
        parse_event_items(
            ["bad", {"id": "", "type": "WatchEvent", "created_at": STAMP, "payload": {}}]
        )
        == ()
    )


def _write_aliases_config(cfg_dir: Path, aliases_yaml: str) -> None:
    cfg_dir.mkdir(parents=True, exist_ok=True)
    if os.name == "posix":
        cfg_dir.chmod(0o700)
    path = cfg_dir / "config.yml"
    path.write_text(
        "softschema:\n"
        "  contract: metabrowser.config:ApplicationConfig/v1\n"
        "  envelope: config\n"
        "  status: permissive\n"
        "config:\n"
        "  format: f01\n"
        "  written_by: 0.19.0\n"
        "  upgrades: []\n" + aliases_yaml,
        encoding="utf-8",
    )
    if os.name == "posix":
        path.chmod(0o600)


@needs_git
def test_contributor_aliases_propagate_through_updates_precedence_and_etag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fixed_clock: list[Any]
) -> None:
    del fixed_clock
    home = tmp_path / "home"
    cfg_dir = tmp_path / "config"
    build_empty_home(home)
    _stage_and_publish_source(home, SOURCE, opened=False)
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    monkeypatch.setenv("METABROWSER_CONFIG_DIR", str(cfg_dir))

    # Build a local Git checkout with GitHub origin octo/demo and two distinct author emails.
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    secret_repo_email = "alice-work@private-corp.example"
    secret_global_email = "bob-legacy@private-corp.example"

    base_env = git_env(checkout)

    def _run_git(*args: str, author_name: str, author_email: str, when: str) -> str:
        env = {
            **base_env,
            "GIT_AUTHOR_NAME": author_name,
            "GIT_AUTHOR_EMAIL": author_email,
            "GIT_COMMITTER_NAME": author_name,
            "GIT_COMMITTER_EMAIL": author_email,
            "GIT_AUTHOR_DATE": when,
            "GIT_COMMITTER_DATE": when,
        }
        res = subprocess.run(
            ["git", "-C", str(checkout), *args],
            check=True,
            capture_output=True,
            text=True,
            env=env,
        )
        return res.stdout.strip()

    _run_git(
        "init", "-q", "-b", "main", author_name="Alice", author_email=secret_repo_email, when=STAMP
    )
    _run_git(
        "remote",
        "add",
        "origin",
        "https://github.com/octo/demo.git",
        author_name="Alice",
        author_email=secret_repo_email,
        when=STAMP,
    )
    (checkout / "a.txt").write_text("one\n", encoding="utf-8")
    _run_git("add", "a.txt", author_name="Alice", author_email=secret_repo_email, when=STAMP)
    _run_git(
        "commit",
        "-qm",
        "commit from alice",
        author_name="Alice",
        author_email=secret_repo_email,
        when="2026-09-16T10:00:00Z",
    )
    c_alice = _run_git(
        "rev-parse", "HEAD", author_name="Alice", author_email=secret_repo_email, when=STAMP
    )

    (checkout / "b.txt").write_text("two\n", encoding="utf-8")
    _run_git("add", "b.txt", author_name="Bob", author_email=secret_global_email, when=STAMP)
    _run_git(
        "commit",
        "-qm",
        "commit from bob",
        author_name="Bob",
        author_email=secret_global_email,
        when="2026-09-16T11:00:00Z",
    )
    c_bob = _run_git(
        "rev-parse", "HEAD", author_name="Bob", author_email=secret_global_email, when=STAMP
    )

    repo = ListedRepository(home, SOURCE.slug, "octo", "demo")

    # Configure global + repo aliases BEFORE catalog.sqlite3 even exists!
    _write_aliases_config(
        cfg_dir,
        "  contributor_aliases:\n"
        "    global:\n"
        f"      {secret_repo_email}: alice-global\n"
        f"      {secret_global_email}: bob-gh\n"
        "    repos:\n"
        "      Octo/Demo:\n"
        f"        {secret_repo_email}: alice-repo\n",
    )

    with _serve(checkout, home, monkeypatch) as client:
        # 1. Offline without any SQLite catalog: aliases STILL normalize commits on /api/updates!
        r_cold = client.get(f"/api/updates?window=30d&scope=all&sync=1&now={NOW_S}")
        assert r_cold.status_code == 200
        assert secret_repo_email not in r_cold.text
        assert secret_global_email not in r_cold.text
        cold_rows = {
            row["subject"]["id"]: row
            for row in r_cold.json()["rows"]
            if row["type"] == "event" and row["kind"] == "commit"
        }
        assert cold_rows[c_alice]["actor"]["contributor_id"] == "gh:alice-repo"
        assert cold_rows[c_alice]["actor"]["login"] == "alice-repo"
        assert cold_rows[c_bob]["actor"]["contributor_id"] == "gh:bob-gh"
        assert cold_rows[c_bob]["actor"]["login"] == "bob-gh"

        # 2. Seed SQLite commit_attributions mapping secret_repo_email -> "old-verified"
        #    and contributor_profiles for "alice-repo" (with display name + avatar).
        alice_profile = ContributorProfile(
            login="alice-repo",
            name="Alice Canonical",
            avatar_url="https://avatars.githubusercontent.com/u/101?s=40",
            avatar_url_large="https://avatars.githubusercontent.com/u/101?s=80",
        )
        publish_contributors(
            repo,
            reader=f"gh:{READER}",
            attributions=[
                CommitAttributionWrite(
                    oid=c_alice,
                    login="old-verified",
                    email_hash=hash_email(secret_repo_email),
                    status="resolved",
                    resolved_at=STAMP,
                ),
            ],
            profiles=[(alice_profile, compute_profile_revision(alice_profile), STAMP)],
            stamp=PullRefreshStamp(outcome="succeeded", at=STAMP, reader=f"gh:{READER}"),
        )

        # Repo alias beats verified commit_attributions AND pulls cached profile name/avatar!
        r_enriched = client.get(f"/api/updates?window=30d&scope=all&sync=1&now={NOW_S}")
        assert r_enriched.status_code == 200
        etag_v1 = r_enriched.headers["etag"]
        gen_v1 = r_enriched.json()["generation"]
        enriched_rows = {
            row["subject"]["id"]: row
            for row in r_enriched.json()["rows"]
            if row["type"] == "event" and row["kind"] == "commit"
        }
        assert enriched_rows[c_alice]["actor"]["contributor_id"] == "gh:alice-repo"
        assert enriched_rows[c_alice]["actor"]["name"] == "Alice Canonical"
        assert (
            enriched_rows[c_alice]["actor"]["avatar_url"]
            == "https://avatars.githubusercontent.com/u/101?s=40"
        )

        # ?actor=gh:old-verified must NOT match overridden commit; ?actor=gh:alice-repo MUST match!
        r_old_filter = client.get(
            f"/api/updates?window=30d&scope=all&actor=gh:old-verified&sync=1&now={NOW_S}"
        )
        assert r_old_filter.json()["rows"] == []
        r_new_filter = client.get(
            f"/api/updates?window=30d&scope=all&actor=gh:alice-repo&sync=1&now={NOW_S}"
        )
        assert [row["subject"]["id"] for row in r_new_filter.json()["rows"]] == [c_alice]

        # Conditional 304 matches before editing config.yml.
        assert (
            client.get(
                f"/api/updates?window=30d&scope=all&sync=1&now={NOW_S}",
                headers={"if-none-match": etag_v1},
            ).status_code
            == 304
        )

        # 3. Editing config.yml immediately invalidates ETag (304 -> 200) and generation!
        _write_aliases_config(
            cfg_dir,
            "  contributor_aliases:\n"
            "    global:\n"
            f"      {secret_repo_email}: alice-global\n"
            f"      {secret_global_email}: bob-gh\n",
        )
        r_v2 = client.get(
            f"/api/updates?window=30d&scope=all&sync=1&now={NOW_S}",
            headers={"if-none-match": etag_v1},
        )
        assert r_v2.status_code == 200
        assert r_v2.headers["etag"] != etag_v1
        assert r_v2.json()["generation"] != gen_v1
        v2_rows = {
            row["subject"]["id"]: row
            for row in r_v2.json()["rows"]
            if row["type"] == "event" and row["kind"] == "commit"
        }
        assert v2_rows[c_alice]["actor"]["contributor_id"] == "gh:alice-global"
        assert secret_repo_email not in r_v2.text
        assert secret_global_email not in r_v2.text


# ── Offline PR & PR-Stack Commit Grouping Overlay (commit_groups) ────────────


def test_activity_commit_groups_pairs_pulls_merge_oids_and_repo_stacks_offline(
    repository: ListedRepository,
    fixed_clock: list[Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ = fixed_clock
    reader = f"gh:{READER}"
    head_41 = "a" * 40
    head_42 = "b" * 40
    head_43 = "c" * 40
    merge_41 = "d" * 40
    merge_43 = "e" * 40

    pull_41 = head_item(41, "feat/search", "Add search index", state="closed", merged=True)
    pull_41["head"]["sha"] = head_41
    pull_41["base"] = {"ref": "main"}
    pull_41["created_at"] = "2026-09-14T10:00:00Z"
    pull_41["updated_at"] = "2026-09-16T12:00:00Z"
    pull_41["closed_at"] = "2026-09-16T12:00:00Z"
    pull_41["merged_at"] = "2026-09-16T12:00:00Z"

    pull_42 = head_item(42, "feat/activity", "Add activity dashboard", state="open")
    pull_42["head"]["sha"] = head_42
    pull_42["base"] = {"ref": "feat/search"}
    pull_42["created_at"] = "2026-09-15T10:00:00Z"
    pull_42["updated_at"] = "2026-09-16T16:30:00Z"

    pull_43 = head_item(
        43,
        "feat/queue",
        "Queue merge without PullRequestEvent",
        state="closed",
        merged=True,
    )
    pull_43["head"]["sha"] = head_43
    pull_43["base"] = {"ref": "main"}
    pull_43["created_at"] = "2026-09-15T12:00:00Z"
    pull_43["updated_at"] = "2026-09-16T14:00:00Z"
    pull_43["closed_at"] = "2026-09-16T14:00:00Z"
    pull_43["merged_at"] = "2026-09-16T14:00:00Z"

    seed_catalog(repository, [pull_41, pull_42, pull_43], reader=READER)

    # Seed activity with PullRequestEvent merge OID for #41 AND activity pr_merge for #43.
    act_payload = activity.RepoActivityPayload(
        fetched_at=STAMP,
        activity_checked_at=STAMP,
        events_checked_at=STAMP,
        activity_covers_since="2026-09-16T14:00:20Z",
        events_covers_since="2026-09-16T12:00:00Z",
        events_poll_interval_s=60,
        activity_items=(
            ActivityItem(
                id=901,
                activity_type="pr_merge",
                ref="refs/heads/main",
                before=None,
                after=merge_43,
                timestamp="2026-09-16T14:00:20Z",
                actor=None,
            ),
        ),
        event_items=(
            EventItem(
                id="ev-41",
                event_type="PullRequestEvent",
                action="merged",
                number=41,
                title="Add search index",
                merge_commit_sha=merge_41,
                is_pull_request=True,
                timestamp="2026-09-16T12:00:00Z",
                actor=None,
            ),
        ),
    )
    assert publish_repo_activity(
        repository,
        reader=reader,
        payload=act_payload,
        revision=compute_activity_revision(act_payload.activity_items, act_payload.event_items),
        activity_etag='W/"act-cg"',
        events_etag='W/"ev-cg"',
        stamp=PullRefreshStamp(outcome="succeeded", at=STAMP, reader=reader),
    )

    view = ActivityView(repository, None, refreshing=False, catalog_refreshing=False)
    env_no_stacks = activity_envelope(view, window=UpdatesWindow.d30, now_s=NOW_S)
    cg0 = env_no_stacks["commit_groups"]
    assert cg0["available"] is True
    assert cg0["stacks_available"] is False
    assert cg0["stacks"] == []
    assert cg0["truncated"] is False
    by_num0 = {p["number"]: p for p in cg0["pulls"]}
    assert set(by_num0) == {41, 42, 43}
    assert by_num0[41]["merge_commit_oid"] == merge_41
    assert by_num0[41]["head_oid"] == head_41
    assert by_num0[41]["state"] == "merged"
    assert by_num0[41]["href"] == "/pull/41"
    assert by_num0[41]["stack_number"] is None
    assert by_num0[42]["state"] == "open"
    assert by_num0[42]["merge_commit_oid"] is None
    # Unambiguous 1-to-1 pr_merge activity pairing resolves #43's merge OID offline!
    assert by_num0[43]["merge_commit_oid"] == merge_43

    # Publish cached repo_stacks in ProviderBlobStore with one matching stack (#7 -> [41, 42])
    # and one unrelated stack (#9 -> [999]) that must NOT bloat the window's stacks list.
    snap = pull_stacks.StackSnapshot(
        source=repository.source,
        reader=reader,
        fetched_at=STAMP,
        complete=True,
        pages=(
            pull_stacks.StackPage(
                etag='W/"stacks-1"',
                has_next=False,
                stacks=(
                    pull_stacks.NativeStack(number=7, base_ref="main", open=True, pulls=(41, 42)),
                    pull_stacks.NativeStack(number=9, base_ref="main", open=False, pulls=(999,)),
                ),
            ),
        ),
    )
    assert pull_stacks.publish_stacks(
        repository,
        None,
        snap,
        PullRefreshStamp(outcome="succeeded", at=STAMP, reader=reader),
    )

    # Verify strictly offline (no gh calls) and ETag/revision update when repo_stacks arrives.
    monkeypatch.setattr(
        gh,
        "gh_api",
        lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError("GET must not call gh")),
    )
    env_with_stacks = activity_envelope(view, window=UpdatesWindow.d30, now_s=NOW_S)
    assert env_with_stacks["revision"] != env_no_stacks["revision"]
    assert envelope_etag(env_with_stacks) != envelope_etag(env_no_stacks)

    cg1 = env_with_stacks["commit_groups"]
    assert cg1["available"] is True
    assert cg1["stacks_available"] is True
    assert cg1["stacks"] == [
        {
            "number": 7,
            "title": "Stack #7",
            "href": "/stack/7",
            "base_ref": "main",
            "open": True,
            "pull_numbers": [41, 42],
        }
    ]
    by_num1 = {p["number"]: p for p in cg1["pulls"]}
    assert by_num1[41]["stack_number"] == 7
    assert by_num1[42]["stack_number"] == 7
    assert by_num1[43]["stack_number"] is None


def test_activity_commit_groups_enforces_reader_isolation_on_repo_stacks(
    repository: ListedRepository,
    fixed_clock: list[Any],
) -> None:
    _ = fixed_clock
    reader_b = f"gh:{ANOTHER_READER}"
    pull_41 = head_item(41, "feat/a", "Reader A PR", state="open")
    pull_41["head"]["sha"] = "a" * 40
    pull_41["created_at"] = "2026-09-15T10:00:00Z"
    pull_41["updated_at"] = "2026-09-16T12:00:00Z"
    seed_catalog(repository, [pull_41], reader=READER)

    # Stacks cached by ANOTHER_READER must NEVER leak into READER's commit_groups!
    other_snap = pull_stacks.StackSnapshot(
        source=repository.source,
        reader=reader_b,
        fetched_at=STAMP,
        complete=True,
        pages=(
            pull_stacks.StackPage(
                etag='W/"stacks-other"',
                has_next=False,
                stacks=(
                    pull_stacks.NativeStack(number=7, base_ref="main", open=True, pulls=(41,)),
                ),
            ),
        ),
    )
    assert pull_stacks.publish_stacks(
        repository,
        None,
        other_snap,
        PullRefreshStamp(outcome="succeeded", at=STAMP, reader=reader_b),
    )

    view = ActivityView(repository, None, refreshing=False, catalog_refreshing=False)
    env = activity_envelope(view, window=UpdatesWindow.d30, now_s=NOW_S)
    cg = env["commit_groups"]
    assert cg["available"] is True
    assert cg["stacks_available"] is False
    assert cg["stacks"] == []
    assert cg["pulls"][0]["stack_number"] is None


def test_activity_commit_groups_not_github_and_absent_states(
    repository: ListedRepository,
) -> None:
    env_not_gh = activity_envelope(
        ActivityView(None, None, refreshing=False, catalog_refreshing=False),
        window=UpdatesWindow.d30,
        now_s=NOW_S,
    )
    assert env_not_gh["commit_groups"] == {
        "available": False,
        "pulls": [],
        "stacks": [],
        "stacks_available": False,
        "truncated": False,
    }

    env_absent = activity_envelope(
        ActivityView(repository, None, refreshing=False, catalog_refreshing=False),
        window=UpdatesWindow.d30,
        now_s=NOW_S,
    )
    assert env_absent["commit_groups"] == {
        "available": False,
        "pulls": [],
        "stacks": [],
        "stacks_available": False,
        "truncated": False,
    }


def test_activity_commit_groups_excludes_claimed_merge_oids_and_checks_pre_slice_burst_collisions(
    repository: ListedRepository,
    fixed_clock: list[Any],
) -> None:
    """Burst merges (`gh stack merge`) must never steal claimed OIDs or miss collisions past 250."""
    _ = fixed_clock
    reader = f"gh:{READER}"
    oid_pr1 = "1" * 40
    oid_pr2 = "2" * 40
    oid_burst_a = "a" * 40
    oid_burst_b = "b" * 40

    # 1. Claimed-OID exclusion: pulls 501 and 502 merged 5s apart (`gh stack merge`).
    #    Pull 501 already has its exact PullRequestEvent merge OID `oid_pr1`.
    #    Pull 502 has no PullRequestEvent, and `/activity` holds BOTH `oid_pr1` and `oid_pr2`.
    #    Excluding `oid_pr1` (already claimed by 501) lets 502 pair unambiguously with `oid_pr2`,
    #    and when a sibling's own activity item is absent (503 below), 503 MUST NOT steal 501's OID.
    pull_501 = head_item(501, "stack/layer-1", "Stack layer 1", state="closed", merged=True)
    pull_501["head"]["sha"] = "10" * 20
    pull_501["base"] = {"ref": "main"}
    pull_501["created_at"] = "2026-09-16T10:00:00Z"
    pull_501["updated_at"] = "2026-09-16T16:00:00Z"
    pull_501["closed_at"] = "2026-09-16T16:00:00Z"
    pull_501["merged_at"] = "2026-09-16T16:00:00Z"

    pull_502 = head_item(502, "stack/layer-2", "Stack layer 2", state="closed", merged=True)
    pull_502["head"]["sha"] = "20" * 20
    pull_502["base"] = {"ref": "main"}
    pull_502["created_at"] = "2026-09-16T10:01:00Z"
    pull_502["updated_at"] = "2026-09-16T16:00:05Z"
    pull_502["closed_at"] = "2026-09-16T16:00:05Z"
    pull_502["merged_at"] = "2026-09-16T16:00:05Z"

    # 2. Claimed-only burst: pull 503 merged 4s after pull 504 (which has PullRequestEvent
    #    `oid_burst_a`), and `/activity` only carries `oid_burst_a` -> 503 must NEVER steal it!
    pull_504 = head_item(504, "stack/claimed", "Claimed layer", state="closed", merged=True)
    pull_504["head"]["sha"] = "40" * 20
    pull_504["base"] = {"ref": "main"}
    pull_504["created_at"] = "2026-09-16T11:00:00Z"
    pull_504["updated_at"] = "2026-09-16T15:00:00Z"
    pull_504["closed_at"] = "2026-09-16T15:00:00Z"
    pull_504["merged_at"] = "2026-09-16T15:00:00Z"

    pull_503 = head_item(503, "stack/unclaimed", "Unclaimed sibling", state="closed", merged=True)
    pull_503["head"]["sha"] = "30" * 20
    pull_503["base"] = {"ref": "main"}
    pull_503["created_at"] = "2026-09-16T11:01:00Z"
    pull_503["updated_at"] = "2026-09-16T15:00:04Z"
    pull_503["closed_at"] = "2026-09-16T15:00:04Z"
    pull_503["merged_at"] = "2026-09-16T15:00:04Z"

    # 3. Pre-slice burst collision across REPO_ACTIVITY_COMMIT_GROUPS_MAX_PULLS (250):
    #    Seed 249 newer PRs (#601..#849) PLUS burst pair #10 (inside selected[:250]) and #9
    #    (at index 250, sliced out of selected[:250]) merged 2s apart on main, with one
    #    `/activity` pr_merge `oid_burst_b` matching both timestamps. Checking collisions across
    #    ALL `snapshot.pull_rows` BEFORE slicing ensures #10 does NOT falsely claim `oid_burst_b`!
    all_items: list[dict[str, Any]] = [pull_501, pull_502, pull_503, pull_504]
    for offset in range(245):
        pr_num = 601 + offset
        day = 15 - (offset // 24)
        hour = offset % 24
        stamp = f"2026-09-{day:02d}T{hour:02d}:00:00Z"
        item = head_item(pr_num, f"feat/pad-{pr_num}", f"Pad PR {pr_num}", state="open")
        item["head"]["sha"] = f"{pr_num:040x}"
        item["base"] = {"ref": "main"}
        item["created_at"] = stamp
        item["updated_at"] = stamp
        all_items.append(item)

    # Place #10 right at index 249 (inside selected[:250]) and #9 right at index 250 (past slice!).
    burst_ts_10 = "2026-09-01T12:00:02Z"
    burst_ts_9 = "2026-09-01T12:00:00Z"
    pull_10 = head_item(10, "stack/boundary-top", "Boundary burst A", state="closed", merged=True)
    pull_10["head"]["sha"] = "0a" * 20
    pull_10["base"] = {"ref": "main"}
    pull_10["created_at"] = "2026-09-01T10:00:00Z"
    pull_10["updated_at"] = burst_ts_10
    pull_10["closed_at"] = burst_ts_10
    pull_10["merged_at"] = burst_ts_10

    pull_9 = head_item(9, "stack/boundary-bot", "Boundary burst B", state="closed", merged=True)
    pull_9["head"]["sha"] = "09" * 20
    pull_9["base"] = {"ref": "main"}
    pull_9["created_at"] = "2026-09-01T10:00:00Z"
    pull_9["updated_at"] = burst_ts_9
    pull_9["closed_at"] = burst_ts_9
    pull_9["merged_at"] = burst_ts_9
    all_items.extend([pull_10, pull_9])

    seed_catalog(repository, all_items, reader=READER)

    act_payload = activity.RepoActivityPayload(
        fetched_at=STAMP,
        activity_checked_at=STAMP,
        events_checked_at=STAMP,
        activity_covers_since="2026-09-01T12:00:01Z",
        events_covers_since="2026-09-16T15:00:00Z",
        events_poll_interval_s=60,
        activity_items=(
            ActivityItem(
                id=1001,
                activity_type="pr_merge",
                ref="refs/heads/main",
                before=None,
                after=oid_pr1,
                timestamp="2026-09-16T16:00:01Z",
                actor=None,
            ),
            ActivityItem(
                id=1002,
                activity_type="pr_merge",
                ref="refs/heads/main",
                before=None,
                after=oid_pr2,
                timestamp="2026-09-16T16:00:06Z",
                actor=None,
            ),
            ActivityItem(
                id=1003,
                activity_type="pr_merge",
                ref="refs/heads/main",
                before=None,
                after=oid_burst_a,
                timestamp="2026-09-16T15:00:01Z",
                actor=None,
            ),
            ActivityItem(
                id=1004,
                activity_type="pr_merge",
                ref="refs/heads/main",
                before=None,
                after=oid_burst_b,
                timestamp="2026-09-01T12:00:01Z",
                actor=None,
            ),
        ),
        event_items=(
            EventItem(
                id="ev-501",
                event_type="PullRequestEvent",
                action="merged",
                number=501,
                title="Stack layer 1",
                merge_commit_sha=oid_pr1,
                is_pull_request=True,
                timestamp="2026-09-16T16:00:00Z",
                actor=None,
            ),
            EventItem(
                id="ev-504",
                event_type="PullRequestEvent",
                action="merged",
                number=504,
                title="Claimed layer",
                merge_commit_sha=oid_burst_a,
                is_pull_request=True,
                timestamp="2026-09-16T15:00:00Z",
                actor=None,
            ),
        ),
    )
    assert publish_repo_activity(
        repository,
        reader=reader,
        payload=act_payload,
        revision=compute_activity_revision(act_payload.activity_items, act_payload.event_items),
        activity_etag='W/"act-burst"',
        events_etag='W/"ev-burst"',
        stamp=PullRefreshStamp(outcome="succeeded", at=STAMP, reader=reader),
    )

    view = ActivityView(repository, None, refreshing=False, catalog_refreshing=False)
    env = activity_envelope(view, window=UpdatesWindow.d30, now_s=NOW_S)
    cg = env["commit_groups"]
    assert cg["available"] is True
    assert cg["truncated"] is True
    assert len(cg["pulls"]) == activity.REPO_ACTIVITY_COMMIT_GROUPS_MAX_PULLS
    by_num = {p["number"]: p for p in cg["pulls"]}
    # #10 is inside the 250-row slice while its burst sibling #9 was sliced out.
    assert 10 in by_num
    assert 9 not in by_num
    # #501 kept its PullRequestEvent OID; excluding `oid_pr1` let #502 pair cleanly with `oid_pr2`.
    assert by_num[501]["merge_commit_oid"] == oid_pr1
    assert by_num[502]["merge_commit_oid"] == oid_pr2
    # #504 kept `oid_burst_a`; excluding `oid_burst_a` stopped #503 from stealing #504's merge OID.
    assert by_num[504]["merge_commit_oid"] == oid_burst_a
    assert by_num[503]["merge_commit_oid"] is None
    # Pre-slice collision check saw #9 alongside #10, so #10 refused the ambiguous `oid_burst_b`!
    assert by_num[10]["merge_commit_oid"] is None


def test_refresh_repo_activity_runs_activity_and_events_concurrently_with_single_account_check(
    repository: ListedRepository,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    log_path = _install_gh(tmp_path, monkeypatch, activity_entries())
    real_gh_api = gh_lists.gh_api
    in_flight = 0
    peak_in_flight = 0
    both_entered = asyncio.Event()

    async def barrier_gh_api(path: str, *args: Any, **kwargs: Any) -> gh.GhResponse:
        nonlocal in_flight, peak_in_flight
        if path in (ACTIVITY_PATH, EVENTS_PATH):
            in_flight += 1
            peak_in_flight = max(peak_in_flight, in_flight)
            if in_flight >= 2:
                both_entered.set()
            try:
                await asyncio.wait_for(both_entered.wait(), timeout=5.0)
                return await real_gh_api(path, *args, **kwargs)
            finally:
                in_flight -= 1
        return await real_gh_api(path, *args, **kwargs)

    monkeypatch.setattr(gh_lists, "gh_api", barrier_gh_api)
    asyncio.run(refresh_repo_activity(repository))

    assert peak_in_flight == 2
    # Pre-fetch + post-fetch share one verified `gh api user` call within ACCOUNT_VERIFY_TTL_S.
    user_calls = [call for call in logged_gh_calls(log_path) if call.startswith("gh api user")]
    assert len(user_calls) == 1

    rec = read_repo_activity(repository.home, repository.slug, repository.source)
    assert rec is not None and rec.payload is not None
    assert rec.last_refresh.outcome == "succeeded"

    # Error precedence: rate_limited on /events takes priority over generic failure on /activity.
    reset_at = utc_stamp(FETCHED_AT + timedelta(seconds=900))
    fixed_clock[0] = FETCHED_AT + timedelta(seconds=REPO_ACTIVITY_TTL_S + 10)

    async def rate_limited_events(path: str, *_args: Any, **_kwargs: Any) -> gh.GhResponse:
        if path == ACTIVITY_PATH:
            raise gh.GhError("upstream 500", state="gh_failed")
        raise gh.GhError("rate limited", state="rate_limited", reset_at=reset_at)

    monkeypatch.setattr(gh_lists, "gh_api", rate_limited_events)
    asyncio.run(refresh_repo_activity(repository, retry=True))
    held = read_repo_activity(repository.home, repository.slug, repository.source)
    assert held is not None
    assert held.last_refresh.outcome == "rate_limited"
    assert held.last_refresh.reset_at == reset_at


@needs_git
def test_post_activity_refresh_speculative_budget_and_dedicated_pulse_slot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    checkout = tmp_path / "checkout"
    _init_git_repo(checkout)
    home = tmp_path / "home"
    build_empty_home(home)
    _install_gh(tmp_path, monkeypatch, activity_entries())

    with _serve(checkout, home, monkeypatch) as client:
        # 1. Exhaust speculative core budget -> speculative POST returns 200 not_due,
        # while interactive POST still returns 202 started.
        gh_budget.note_account(READER)
        with gh_budget.speculative():
            gh_budget.spent(gh_budget.SPECULATIVE_CORE_PER_HOUR, now=fixed_clock[0])

        spec = client.post("/api/plugin/github/activity-refresh", json={"speculative": True})
        assert spec.status_code == 200
        assert spec.json()["refresh"] == "not_due"

        # 2. Saturate ALL primary catalog/mirror slots -> activity-refresh still runs via pulse_slot!
        from metabrowser.mirror_refresh import MAX_CONCURRENT_REFRESHES, refresh_coordinator

        async def run_with_saturated_primary_slots() -> None:
            coord = refresh_coordinator(app)
            assert coord is not None
            entered_holders = [asyncio.Event() for _ in range(MAX_CONCURRENT_REFRESHES)]
            release_holders = asyncio.Event()

            async def hold_primary_slot(ev: asyncio.Event) -> None:
                async with coord.slot():
                    ev.set()
                    await release_holders.wait()

            holders = [asyncio.create_task(hold_primary_slot(ev)) for ev in entered_holders]
            for ev in entered_holders:
                await asyncio.wait_for(ev.wait(), timeout=5.0)
            try:
                view = activity.activity_view(app)
                assert view.repository is not None
                started = activity.start_refresh(
                    view, activity.ActivityRefreshRequest(retry=False), wanted=True
                )
                assert started == "started"
                deadline = time.monotonic() + 5.0
                while coord.running(activity.activity_job_key(view.repository.source)):
                    assert time.monotonic() < deadline, "activity refresh starved by primary slots"
                    await asyncio.sleep(0.01)
                rec = read_repo_activity(
                    view.repository.home, view.repository.slug, view.repository.source
                )
                assert rec is not None and rec.last_refresh.outcome == "succeeded"
            finally:
                release_holders.set()
                await asyncio.gather(*holders)

        # Warm the served repository binding first, then test slot isolation on the app loop.
        assert client.get(ACTIVITY_ROUTE).status_code == 200
        assert client.portal is not None
        client.portal.call(run_with_saturated_primary_slots)


@needs_git
def test_activity_route_memo_304_and_updates_github_route_memo_invalidation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    from metabrowser.updates import routes as updates_routes

    checkout = tmp_path / "checkout"
    _init_git_repo(checkout)
    home = tmp_path / "home"
    build_empty_home(home)
    _stage_and_publish_source(home, SOURCE, opened=False)
    _install_gh(tmp_path, monkeypatch, activity_entries())

    with _serve(checkout, home, monkeypatch) as client:
        # 1. Cold/pending GitHub repo: GET /api/updates STILL hits route_memo (even with complete=False)
        # and invalidates immediately once activity data lands on disk.
        compose_calls = 0
        real_compose = updates_routes.compose_updates

        async def counted_compose(*args: Any, **kwargs: Any) -> Any:
            nonlocal compose_calls
            compose_calls += 1
            return await real_compose(*args, **kwargs)

        monkeypatch.setattr(updates_routes, "compose_updates", counted_compose)

        u_cold1 = client.get(f"/api/updates?window=30d&now={NOW_S}")
        assert u_cold1.status_code == 200
        assert compose_calls == 1
        etag_cold = u_cold1.headers["etag"]

        u_cold2 = client.get(f"/api/updates?window=30d&now={NOW_S}")
        assert u_cold2.status_code == 200
        assert u_cold2.headers["etag"] == etag_cold
        assert compose_calls == 1

        u_cold_304 = client.get(
            f"/api/updates?window=30d&now={NOW_S}", headers={"If-None-Match": etag_cold}
        )
        assert u_cold_304.status_code == 304
        assert compose_calls == 1

        # Seed activity on disk -> both /api/updates and /api/plugin/github/activity see the new data.
        from metabrowser.builtin_plugins.github.pull_list_route import served_repository

        served_repo = served_repository(app)
        assert served_repo is not None
        _seed_sample_activity(served_repo)
        _seed_sample_metadata(served_repo)

        u_warm1 = client.get(f"/api/updates?window=30d&now={NOW_S}")
        assert u_warm1.status_code == 200
        assert u_warm1.headers["etag"] != etag_cold
        assert compose_calls == 2

        u_warm2 = client.get(f"/api/updates?window=30d&now={NOW_S}")
        assert u_warm2.status_code == 200
        assert compose_calls == 2

        u_warm_304 = client.get(
            f"/api/updates?window=30d&now={NOW_S}",
            headers={"If-None-Match": u_warm1.headers["etag"]},
        )
        assert u_warm_304.status_code == 304
        assert compose_calls == 2

        # 2. GET /api/plugin/github/activity memoizes both 200 and 304 without re-reading SQLite.
        snap_calls = 0
        real_read = activity.read_activity_snapshot

        def counted_read(*args: Any, **kwargs: Any) -> Any:
            nonlocal snap_calls
            snap_calls += 1
            return real_read(*args, **kwargs)

        monkeypatch.setattr(activity, "read_activity_snapshot", counted_read)

        a1 = client.get(f"{ACTIVITY_ROUTE}?window=30d&now={NOW_S}")
        assert a1.status_code == 200
        assert a1.json()["state"] == "current"
        etag_a1 = a1.headers["etag"]
        assert snap_calls == 1

        a_304 = client.get(
            f"{ACTIVITY_ROUTE}?window=30d&now={NOW_S}", headers={"If-None-Match": etag_a1}
        )
        assert a_304.status_code == 304
        assert snap_calls == 1

        a2 = client.get(f"{ACTIVITY_ROUTE}?window=30d&now={NOW_S}")
        assert a2.status_code == 200
        assert a2.headers["etag"] == etag_a1
        assert snap_calls == 1

        # 3. Advancing past REPO_ACTIVITY_TTL_S invalidates BOTH activity memo and /api/updates memo!
        fixed_clock[0] = FETCHED_AT + timedelta(seconds=REPO_ACTIVITY_TTL_S + 10)
        a_stale = client.get(
            f"{ACTIVITY_ROUTE}?window=30d&now={NOW_S}", headers={"If-None-Match": etag_a1}
        )
        assert a_stale.status_code == 200
        assert a_stale.json()["state"] == "stale"
        assert a_stale.headers["etag"] != etag_a1
        assert snap_calls == 2

        u_stale = client.get(
            f"/api/updates?window=30d&now={NOW_S}",
            headers={"If-None-Match": u_warm1.headers["etag"]},
        )
        assert u_stale.status_code == 200
        assert compose_calls == 3
        assert snap_calls == 3

        # 4. Publishing a newer activity revision invalidates immediately.
        later_stamp = utc_stamp(fixed_clock[0])
        _seed_sample_activity(served_repo, fetched_at=later_stamp)
        a_fresh = client.get(
            f"{ACTIVITY_ROUTE}?window=30d&now={NOW_S}",
            headers={"If-None-Match": a_stale.headers["etag"]},
        )
        assert a_fresh.status_code == 200
        assert a_fresh.json()["state"] == "current"
        assert snap_calls == 4

        u_fresh = client.get(
            f"/api/updates?window=30d&now={NOW_S}",
            headers={"If-None-Match": u_stale.headers["etag"]},
        )
        assert u_fresh.status_code == 200
        assert compose_calls == 4


def test_activity_absent_catalog_unwritten_rate_hold_expiry_invalidates_token(
    repository: ListedRepository,
    fixed_clock: list[Any],
) -> None:
    """A3: Unwritten rate-limit holds on an absent catalog invalidate immediately on expiry."""
    activity.forget()
    reset_at = utc_stamp(FETCHED_AT + timedelta(seconds=120))
    hold_stamp = PullRefreshStamp(
        outcome="rate_limited",
        at=utc_stamp(FETCHED_AT),
        reader=f"gh:{READER}",
        reset_at=reset_at,
        message="rate limited",
    )
    activity._UNWRITTEN.remember(repository, hold_stamp)

    tok_before = activity._read_catalog_cache_token(
        repository,
        include_open_health=True,
        include_contributors=False,
        include_stacks=True,
    )
    assert tok_before is not None

    # Advance past both REPO_ACTIVITY_TTL_S and reset_at.
    fixed_clock[0] = FETCHED_AT + timedelta(seconds=180)
    tok_after = activity._read_catalog_cache_token(
        repository,
        include_open_health=True,
        include_contributors=False,
        include_stacks=True,
    )
    assert tok_after is not None
    assert tok_after != tok_before


def test_activity_cache_token_invalidates_on_stack_blob_publish_and_disk_removal(
    repository: ListedRepository,
    fixed_clock: list[Any],
) -> None:
    """A4: Publishing or removing the Tier 2 repo_stacks blob invalidates activity memoization."""
    from metabrowser.builtin_plugins.github import pull_catalog, pull_stacks
    from metabrowser.cache.paths import source_pulls_blobs
    from metabrowser.cache.provider_blobs import blob_relative_path

    activity.forget()
    _seed_sample_activity(repository)

    def seed_pulls(db: Any) -> None:
        cp = pull_catalog.CatalogState(
            source=repository.source,
            repository_id="R_demo",
            reader=f"gh:{READER}",
            epoch="ep-stacks",
            revision=1,
            fetched_at=utc_stamp(FETCHED_AT),
            count_at=utc_stamp(FETCHED_AT),
            totals={"all": 1, "open": 1, "closed": 0},
            cached={"all": 1, "open": 1, "closed": 0},
            done={"all": True, "open": True, "closed": True},
        )
        db.execute(
            "INSERT OR REPLACE INTO checkpoint(id, value) VALUES (1, ?)",
            (cp.model_dump_json(),),
        )
        pr_row = pull_list.PullListRow(
            number=101,
            state="open",
            title="Base PR",
            author="octocat",
            created_at=utc_stamp(FETCHED_AT - timedelta(days=1)),
            updated_at=utc_stamp(FETCHED_AT),
            merged_at=None,
            closed_at=None,
            labels=(),
            head_oid="a" * 40,
            base_ref="main",
            head_ref="feat/stack-1",
            head_repository="octo/demo",
            draft=False,
        )
        db.execute(
            "INSERT OR REPLACE INTO pulls(number, state, updated_at, body) VALUES (?, ?, ?, ?)",
            (101, "open", pr_row.updated_at, pr_row.model_dump_json()),
        )

    pull_catalog.catalog_write_tx(repository.home, repository.slug, seed_pulls)
    view = ActivityView(repository, None, refreshing=False, catalog_refreshing=False)

    ans1 = activity.cached_activity_response(view, window=UpdatesWindow.d30, now_s=NOW_S)
    assert ans1.envelope["commit_groups"]["stacks_available"] is False

    stack_snap = pull_stacks.StackSnapshot(
        source=repository.source,
        reader=f"gh:{READER}",
        fetched_at=utc_stamp(FETCHED_AT),
        complete=True,
        pages=(
            pull_stacks.StackPage(
                etag=None,
                stacks=(
                    pull_stacks.NativeStack(
                        number=1,
                        base_ref="main",
                        open=True,
                        pulls=(101,),
                    ),
                ),
                has_next=False,
            ),
        ),
    )
    assert pull_stacks.publish_stacks(
        repository,
        None,
        stack_snap,
        PullRefreshStamp(outcome="succeeded", at=utc_stamp(FETCHED_AT), reader=f"gh:{READER}"),
    )

    ans2 = activity.cached_activity_response(view, window=UpdatesWindow.d30, now_s=NOW_S)
    assert ans2.envelope["commit_groups"]["stacks_available"] is True
    assert ans2.etag != ans1.etag

    # Removing the Tier 2 blob file on disk (without touching SQLite) must also invalidate!
    stamp = pull_stacks.read_stacks_stamp(repository)
    assert stamp is not None
    _rev, blob_sha256, _byte_size = stamp
    blob_path = repository.home / blob_relative_path(
        source_pulls_blobs(repository.slug), blob_sha256
    )
    blob_path.unlink()

    ans3 = activity.cached_activity_response(view, window=UpdatesWindow.d30, now_s=NOW_S)
    assert ans3.envelope["commit_groups"]["stacks_available"] is False
    assert ans3.etag != ans2.etag


def test_catalog_cache_token_stays_under_opcode_budget_at_10k_prs_and_fast_on_warm_hit(
    repository: ListedRepository,
    fixed_clock: list[Any],
) -> None:
    """A5: O(1) indexed probes stay well under _TOKEN_READ_OPCODES at 10k PRs with fast warm hits."""
    from metabrowser.builtin_plugins.github import pull_catalog

    activity.forget()
    _seed_sample_activity(repository)

    def seed_10k_pulls(db: Any) -> None:
        cp = pull_catalog.CatalogState(
            source=repository.source,
            repository_id="R_demo",
            reader=f"gh:{READER}",
            epoch="ep-10k",
            revision=1,
            fetched_at=utc_stamp(FETCHED_AT),
            count_at=utc_stamp(FETCHED_AT),
            totals={"all": 10_000, "open": 500, "closed": 9_500},
            cached={"all": 10_000, "open": 500, "closed": 9_500},
            done={"all": True, "open": True, "closed": True},
        )
        db.execute(
            "INSERT OR REPLACE INTO checkpoint(id, value) VALUES (1, ?)",
            (cp.model_dump_json(),),
        )
        rows = [
            (
                i,
                "open" if i <= 500 else "closed",
                f"2026-09-{(i % 15) + 1:02d}T12:00:00Z",
                "{}",
            )
            for i in range(1, 10_001)
        ]
        db.executemany(
            "INSERT OR REPLACE INTO pulls(number, state, updated_at, body) VALUES (?, ?, ?, ?)",
            rows,
        )

    pull_catalog.catalog_write_tx(repository.home, repository.slug, seed_10k_pulls)

    # Cold probe on 10,000 PRs must succeed well under _TOKEN_READ_OPCODES.
    tok1 = activity._read_catalog_cache_token(
        repository,
        include_open_health=True,
        include_contributors=True,
        include_stacks=True,
    )
    assert tok1 is not None

    # Warm stat + PRAGMA data_version hit returns the identical token quickly.
    t0 = time.perf_counter()
    tok2 = activity._read_catalog_cache_token(
        repository,
        include_open_health=True,
        include_contributors=True,
        include_stacks=True,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert tok2 == tok1
    assert elapsed_ms < 50.0  # generous CI ceiling; locally ~0.3 ms

    # An in-place SQLite update invalidates the probe cache via PRAGMA data_version.
    pull_catalog.catalog_write_tx(
        repository.home,
        repository.slug,
        lambda db: db.execute(
            "UPDATE pulls SET updated_at = '2026-09-16T11:59:59Z' WHERE number = 10000"
        ),
    )
    tok3 = activity._read_catalog_cache_token(
        repository,
        include_open_health=True,
        include_contributors=True,
        include_stacks=True,
    )
    assert tok3 is not None
    assert tok3 != tok1


def test_activity_freshness_reader_isolation_expiry_toctou_and_pulls_limited_bounds(
    repository: ListedRepository,
    fixed_clock: list[Any],
) -> None:
    """A7: Reader-scoped poll interval, no current+0.0s TOCTOU, and pulls_limited bounds."""
    activity.forget()
    # 1. Reader A has events_poll_interval_s=600 (> REPO_ACTIVITY_TTL_S=180); Reader B has an
    # unwritten failure without a payload row. Reader B must expire at REPO_ACTIVITY_TTL_S (180s),
    # NOT inherit Reader A's 600s!
    payload_a = activity.RepoActivityPayload(
        fetched_at=utc_stamp(FETCHED_AT),
        events_poll_interval_s=600,
        activity_items=(),
        event_items=(),
    )
    publish_repo_activity(
        repository,
        reader="gh:alice",
        payload=payload_a,
        revision=compute_activity_revision((), ()),
        activity_etag=None,
        events_etag=None,
        stamp=PullRefreshStamp(outcome="succeeded", at=utc_stamp(FETCHED_AT), reader="gh:alice"),
    )
    # Record a later unwritten failure for reader B (who has no payload row).
    later_b = FETCHED_AT + timedelta(seconds=10)
    activity._UNWRITTEN.remember(
        repository,
        PullRefreshStamp(
            outcome="gh_failed",
            at=utc_stamp(later_b),
            reader="gh:bob",
            message="failed",
        ),
    )
    # At later_b + 30s (within 180s), Reader B is still within default freshness window.
    fixed_clock[0] = later_b + timedelta(seconds=30)
    tok_within_ttl = activity._read_catalog_cache_token(
        repository, include_open_health=False, include_contributors=False, include_stacks=False
    )
    # At later_b + 200s (past 180s, still well inside Reader A's 600s!), Reader B MUST flip stale.
    fixed_clock[0] = later_b + timedelta(seconds=200)
    tok_past_ttl = activity._read_catalog_cache_token(
        repository, include_open_health=False, include_contributors=False, include_stacks=False
    )
    assert tok_within_ttl is not None and tok_past_ttl is not None
    assert tok_past_ttl != tok_within_ttl

    # 2. cached_activity_response never serves state="current" with fresh_for_s <= 0.0.
    activity.forget()
    fixed_clock[0] = FETCHED_AT
    _seed_sample_activity(repository)
    view = ActivityView(repository, None, refreshing=False, catalog_refreshing=False)
    fresh_ans = activity.cached_activity_response(view, window=UpdatesWindow.d30, now_s=NOW_S)
    assert fresh_ans.envelope["state"] == "current"
    assert fresh_ans.fresh_s > 0.0

    # Move clock to exact TTL expiry boundary (fresh_for_s == 0.0).
    fixed_clock[0] = FETCHED_AT + timedelta(seconds=REPO_ACTIVITY_TTL_S)
    boundary_ans = activity.cached_activity_response(view, window=UpdatesWindow.d30, now_s=NOW_S)
    assert boundary_ans.envelope["state"] == "stale"
    assert boundary_ans.fresh_s == 0.0

    # 3. _window_validity_bounds bounds pulls_limited by pulls_overflow_updated_at (or effective_now).
    from dataclasses import replace
    from datetime import UTC, datetime

    duration_30d = activity.WINDOW_SECONDS[UpdatesWindow.d30]
    assert duration_30d is not None
    overflow_epoch = NOW_S - 10 * 86_400
    overflow_iso = utc_stamp(datetime.fromtimestamp(overflow_epoch, tz=UTC))
    limited_snap = replace(
        activity._empty_snapshot(),
        pulls_available=True,
        pulls_limited=True,
        pulls_overflow_updated_at=overflow_iso,
    )
    vmin, vmax = activity._window_validity_bounds(limited_snap, UpdatesWindow.d30, NOW_S)
    assert vmin == NOW_S
    assert vmax == overflow_epoch + duration_30d

    limited_no_ts = replace(limited_snap, pulls_overflow_updated_at=None)
    vmin2, vmax2 = activity._window_validity_bounds(limited_no_ts, UpdatesWindow.d30, NOW_S)
    assert vmin2 == NOW_S and vmax2 == NOW_S
