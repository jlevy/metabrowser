"""Tests for GitHub repository standing & releases snapshot (``repo_metadata.py``, schema v7)."""

from __future__ import annotations

import asyncio
import contextlib
import json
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

from metabrowser import paths_safe
from metabrowser.builtin_plugins.github import gh, gh_budget, pull_catalog, pull_list, repo_metadata
from metabrowser.builtin_plugins.github.gh_lists import utc_stamp
from metabrowser.builtin_plugins.github.pull_catalog import (
    CATALOG_SCHEMA,
    catalog_blob_store,
    catalog_heads,
    catalog_search,
    catalog_window,
    read_pull_op,
    read_pull_status,
    read_repo_op,
    upgrade_catalog,
    write_pull_op,
    write_pull_status,
    write_repo_op,
)
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_record import PullRefreshStamp, clear_pulls
from metabrowser.builtin_plugins.github.pull_status import BUCKETS, ChecksSummary, PullStatus
from metabrowser.builtin_plugins.github.repo_metadata import (
    RELEASE_NOTES_BLOB_KIND,
    REPO_METADATA_EXCERPT_BYTES,
    REPO_METADATA_FRESH_FOR_S,
    REPO_METADATA_INLINE_RELEASE_NOTES_BYTES,
    REPO_METADATA_ROUTE,
    REPO_PULSE_META_QUERY,
    parse_repo_pulse_meta,
    publish_repo_metadata,
    read_release_notes,
    read_repo_metadata,
    refresh_repo_metadata,
    refresh_wanted,
    safe_http_url,
)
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
    ANOTHER_READER,
    CANONICAL,
    FETCHED_AT,
    READER,
    Origin,
    account,
    blob_path,
    clone_checkout,
    head_item,
    install_fake_gh,
    logged_gh_calls,
    make_released_catalog,
    make_v3_catalog,
    make_v4_catalog,
    make_v5_catalog,
    make_v6_catalog,
    ok,
    repo_metadata_data,
    repo_metadata_entries,
    seed_catalog,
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


def _later(monkeypatch: pytest.MonkeyPatch, seconds: float) -> None:
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT + timedelta(seconds=seconds))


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
    api_failure: dict[str, Any] | None = None,
) -> None:
    answers = {"auth": account(login), "api": api, "api_failure": api_failure}
    for key, value in install_fake_gh(tmp_path, answers).items():
        monkeypatch.setenv(key, value)


@pytest.fixture
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ListedRepository:
    home = tmp_path / "home"
    build_empty_home(home)
    _stage_and_publish_source(home, SOURCE, opened=False)
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    return ListedRepository(home, SOURCE.slug, "octo", "demo")


# ── Query admissibility & URL/timestamp sanitization ──────────────────────────


def test_repo_pulse_meta_query_is_one_read_only_query() -> None:
    assert gh._is_one_read_only_query(REPO_PULSE_META_QUERY) is True  # pyright: ignore[reportPrivateUsage]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://example.com/demo", "https://example.com/demo"),
        ("http://example.com/path?x=1#top", "http://example.com/path?x=1#top"),
        ("HTTPS://Example.COM/Demo", "https://Example.COM/Demo"),
        ("javascript:alert(1)", None),
        ("data:text/html,<script>alert(1)</script>", None),
        ("vbscript:msgbox(1)", None),
        ("file:///etc/passwd", None),
        ("ftp://example.com/file", None),
        ("//evil.example/path", None),
        ("https://user:secret@example.com/", None),
        ("https://example.com/has space", None),
        ("https://example.com/back\\slash", None),
        ("", None),
        (None, None),
        (123, None),
    ],
)
def test_safe_http_url_accepts_only_clean_http_and_https(raw: object, expected: str | None) -> None:
    assert safe_http_url(raw) == expected


def test_parse_sanitizes_unsafe_urls_normalizes_timestamps_and_preserves_fork_parent() -> None:
    data = repo_metadata_data()
    repo = data["repository"]
    repo["homepageUrl"] = "javascript:alert(1)"
    repo["isFork"] = True
    repo["isArchived"] = True
    repo["isTemplate"] = True
    repo["parent"] = {"nameWithOwner": "upstream/demo", "url": "data:text/html,evil"}
    repo["defaultBranchRef"]["target"]["committedDate"] = "2026-09-16T20:00:00.999+02:00"
    repo["releases"]["nodes"][0]["url"] = "javascript:void(0)"
    repo["releases"]["nodes"][0]["publishedAt"] = "2026-09-16T15:00:00.500Z"

    payload, revision, spilled = parse_repo_pulse_meta(
        data, expected_login=READER, fetched_at=STAMP
    )
    assert spilled == []
    assert len(revision) == 64
    standing = payload.repository.standing
    assert standing.homepage_url is None
    assert (
        standing.is_fork is True and standing.is_archived is True and standing.is_template is True
    )
    assert standing.parent is not None
    assert standing.parent.name == "upstream/demo"
    assert standing.parent.url is None
    assert payload.repository.updated_at == "2026-09-16T18:00:00Z"
    assert payload.releases[0].url is None
    assert payload.releases[0].href == "/view/"
    assert payload.releases[0].published_at == "2026-09-16T15:00:00Z"


# ── CATALOG_SCHEMA = 6 -> 7 migration and RO zero-side-effect guarantees ──────


@pytest.mark.parametrize("legacy_version", [1, 3, 4, 5, 6])
def test_in_place_upgrade_to_v7_preserves_all_existing_tables_and_fts(
    repository: ListedRepository, legacy_version: int
) -> None:
    items = [
        head_item(1, "feat/auth", "Auth token update", draft=True, head_repository="octo/demo"),
        head_item(2, "fix/merge", "Merged release prep", state="closed", merged=True),
    ]
    before_state = seed_catalog(repository, items, fetched_at=STAMP)
    status = PullStatus(
        number=1,
        head="a" * 40,
        base_ref="topic",
        observed_at=STAMP,
        observed_by="read",
        conflicts="mergeable",
        merge_state="clean",
        review_decision="approved",
        checks=ChecksSummary(
            state="success", counts={bucket: int(bucket == "pass") for bucket in BUCKETS}
        ),
    )
    assert write_pull_status(repository, status)
    write_pull_op(repository.home, repository.slug, "record_refresh", 1, '{"outcome":"succeeded"}')
    write_repo_op(repository.home, repository.slug, "cores_refresh", '{"outcome":"succeeded"}')
    blob_payload = json.dumps({"schema_version": 1, "kept": True}).encode("utf-8")
    catalog_blob_store(repository.home, repository.slug).put(
        "pull_record", "1", blob_payload, revision="rev-1", reader=f"gh:{READER}", observed_at=STAMP
    )

    if legacy_version == 1:
        make_released_catalog(repository)
    elif legacy_version == 3:
        make_v3_catalog(repository)
    elif legacy_version == 4:
        make_v4_catalog(repository)
    elif legacy_version == 5:
        make_v5_catalog(repository)
    else:
        make_v6_catalog(repository)

    path = _catalog_path(repository)
    with contextlib.closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (legacy_version,)

    # Read-only GET on un-upgraded v6 (and earlier) must make ZERO disk mutations!
    before_disk = _fingerprint(repository.home)
    assert read_repo_metadata(repository.home, repository.slug, repository.source) is None
    if legacy_version >= 3:
        state_ro, rows_ro, _ = catalog_window(repository.home, repository.slug, "all", limit=10)
        assert state_ro == before_state and len(rows_ro) == 2
        assert read_pull_status(repository.home, repository.slug, 1) == status
    if legacy_version >= 5:
        assert read_pull_op(repository.home, repository.slug, "record_refresh", 1) is not None
        assert read_repo_op(repository.home, repository.slug, "cores_refresh") is not None
        assert (
            catalog_blob_store(repository.home, repository.slug)
            .read_bytes("pull_record", "1", max_bytes=4096)
            .data
            == blob_payload
        )
    if legacy_version == 6:
        # Un-upgraded v6 stays fully searchable and head-indexed with zero writes!
        heads_ro = catalog_heads(repository)
        assert heads_ro.pulls is not None and [p.number for p in heads_ro.pulls] == [2, 1]
        assert [r["number"] for r in catalog_search(repository, "token")["rows"]] == [1]
    assert _fingerprint(repository.home) == before_disk

    # In-place upgrade to v7 keeps every table intact and creates repo_metadata.
    assert upgrade_catalog(repository) is True
    LOCAL_SQLITE_POOL.close_all()

    with contextlib.closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA journal_mode").fetchone() == ("wal",)
        assert db.execute("PRAGMA user_version").fetchone() == (CATALOG_SCHEMA,)
        assert db.execute("SELECT COUNT(*) FROM pulls").fetchone() == (2,)
        assert db.execute("SELECT COUNT(*) FROM repo_metadata").fetchone() == (0,)
        db.execute("INSERT INTO pulls_fts(pulls_fts) VALUES('integrity-check')")
        if legacy_version >= 3:
            assert db.execute("SELECT COUNT(*) FROM pull_status").fetchone() == (1,)
        if legacy_version >= 5:
            assert db.execute("SELECT COUNT(*) FROM pull_ops").fetchone() == (1,)
            assert db.execute("SELECT COUNT(*) FROM repo_ops").fetchone() == (1,)
            assert db.execute("SELECT COUNT(*) FROM blob_meta").fetchone() == (1,)


@pytest.mark.skipif(os.name != "posix", reason="POSIX directory permissions")
def test_read_only_chmod_500_cache_reads_without_side_effects(
    repository: ListedRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _gh(tmp_path, monkeypatch, repo_metadata_entries())
    asyncio.run(refresh_repo_metadata(repository))
    LOCAL_SQLITE_POOL.close_all()

    pulls_dir = repository.home / source_pulls_directory(repository.slug)
    # Remove any idle WAL sidecars so the catalog is quiescent before locking down perms.
    for sidecar in ("catalog.sqlite3-wal", "catalog.sqlite3-shm"):
        assert not (pulls_dir / sidecar).exists()
    before_disk = _fingerprint(repository.home)
    pulls_dir.chmod(0o500)
    try:
        record = read_repo_metadata(repository.home, repository.slug, repository.source)
        assert record is not None and record.payload is not None
        assert record.payload.repository.standing.stars == 42
        for sidecar in ("catalog.sqlite3-wal", "catalog.sqlite3-shm"):
            assert not (pulls_dir / sidecar).exists()
    finally:
        pulls_dir.chmod(0o700)
    assert _fingerprint(repository.home) == before_disk


def test_newer_cache_is_refused_without_touching_on_disk_catalog(
    repository: ListedRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_catalog(repository, [head_item(1, "feat/a", "Keep me")], fetched_at=STAMP)
    LOCAL_SQLITE_POOL.close_all()
    path = _catalog_path(repository)
    with contextlib.closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA user_version = 999")
    before_bytes = path.read_bytes()

    _gh(tmp_path, monkeypatch, repo_metadata_entries())
    asyncio.run(refresh_repo_metadata(repository))

    # Disk bytes untouched; unwritten outcome reports newer_cache cleanly.
    assert path.read_bytes() == before_bytes
    stamp = repo_metadata.last_refresh(repository.home, repository.source, None)
    assert stamp is not None and stamp.outcome == "newer_cache"


# ── GraphQL 1-point cost, idempotent revision, blob spillover, failures ───────


def _wait_for_refresh_settle(client: TestClient, *, timeout_s: float = 5.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while True:
        response = client.get(REPO_METADATA_ROUTE)
        assert response.status_code == 200
        body = response.json()
        if not body["refreshing"]:
            return body
        assert time.monotonic() < deadline, "repo-metadata refresh job did not settle in time"
        time.sleep(0.02)


def test_refresh_observes_1_point_graphql_cost_and_preserves_revision_when_unchanged(
    repository: ListedRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _gh(tmp_path, monkeypatch, repo_metadata_entries())
    before_spent = gh_budget.automatic_spent(FETCHED_AT)
    asyncio.run(refresh_repo_metadata(repository))
    after_spent = gh_budget.automatic_spent(FETCHED_AT)

    # 1 point for RepoPulseMeta GraphQL (+ 1 point for initial unconditional `gh api user`).
    # Re-refresh after TTL with cached ETag on `gh api user` (304 = 0 points) spends exactly 1 point!
    assert after_spent - before_spent >= 1
    first = read_repo_metadata(repository.home, repository.slug, repository.source)
    assert first is not None and first.payload is not None
    assert first.payload.repository.standing.stars == 42
    assert first.payload.releases_total == 2
    assert logged_gh_calls(tmp_path) == ["gh api user", "gh api graphql repo-metadata"]

    # Advance past TTL and re-refresh with identical GitHub response: revision is unchanged
    # and exactly 1 GraphQL point is charged (account check is 304 = 0).
    later_now = FETCHED_AT + timedelta(seconds=REPO_METADATA_FRESH_FOR_S + 10)
    _later(monkeypatch, REPO_METADATA_FRESH_FOR_S + 10)
    spent_before_second = gh_budget.automatic_spent(later_now)
    asyncio.run(refresh_repo_metadata(repository))
    spent_after_second = gh_budget.automatic_spent(later_now)

    assert spent_after_second - spent_before_second == 1
    second = read_repo_metadata(repository.home, repository.slug, repository.source)
    assert second is not None and second.payload is not None
    assert second.revision == first.revision
    assert second.payload.fetched_at != first.payload.fetched_at
    assert logged_gh_calls(tmp_path) == [
        "gh api user (If-None-Match)",
        "gh api graphql repo-metadata",
    ]


def test_oversized_release_notes_spill_to_provider_blob_store_atomically(
    repository: ListedRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    exact_threshold = "A" * REPO_METADATA_INLINE_RELEASE_NOTES_BYTES
    small_notes = "B" * (REPO_METADATA_INLINE_RELEASE_NOTES_BYTES - 1)
    data = repo_metadata_data(release_notes=exact_threshold)
    data["repository"]["releases"]["nodes"][1]["description"] = small_notes
    _gh(
        tmp_path,
        monkeypatch,
        {"graphql:repo-metadata": ok("graphql:repo-metadata", {"data": data})},
    )

    asyncio.run(refresh_repo_metadata(repository))
    record = read_repo_metadata(repository.home, repository.slug, repository.source)
    assert record is not None and record.payload is not None

    spilled_release = record.payload.releases[0]
    inline_release = record.payload.releases[1]

    # >= 4096 B release spills to ProviderBlobStore with compact excerpt inline.
    assert spilled_release.notes_blob_key == "release-RE_kwDOdemo0002"
    assert spilled_release.notes_excerpt is not None
    assert len(spilled_release.notes_excerpt.encode("utf-8")) <= REPO_METADATA_EXCERPT_BYTES
    assert record.payload.repository.standing.latest_release == spilled_release

    # < 4096 B release stays inline with no blob.
    assert inline_release.notes_blob_key is None
    assert inline_release.notes_excerpt == small_notes

    # Reading the spilled blob back is exact and zero-side-effect.
    LOCAL_SQLITE_POOL.close_all()
    before_disk = _fingerprint(repository.home)
    blob = read_release_notes(repository.home, repository.slug, spilled_release.notes_blob_key)
    assert blob is not None
    assert blob.release_id == "RE_kwDOdemo0002"
    assert blob.tag_name == "v1.2.0"
    assert blob.description == exact_threshold
    assert blob.truncated is False
    assert _fingerprint(repository.home) == before_disk

    first_blob_file = blob_path(
        repository.home, repository.slug, RELEASE_NOTES_BLOB_KIND, spilled_release.notes_blob_key
    )
    assert first_blob_file is not None and first_blob_file.is_file()

    # Updating the release notes replaces the blob and unlinks the old unreferenced file.
    updated_notes = "C" * (REPO_METADATA_INLINE_RELEASE_NOTES_BYTES + 1024)
    data2 = repo_metadata_data(release_notes=updated_notes)
    _gh(
        tmp_path,
        monkeypatch,
        {"graphql:repo-metadata": ok("graphql:repo-metadata", {"data": data2})},
    )
    asyncio.run(refresh_repo_metadata(repository, retry=True))
    updated_blob = read_release_notes(
        repository.home, repository.slug, spilled_release.notes_blob_key
    )
    assert updated_blob is not None and updated_blob.description == updated_notes
    assert not first_blob_file.exists()


def test_failure_preserves_last_known_good_snapshot_and_backs_off(
    repository: ListedRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _gh(tmp_path, monkeypatch, repo_metadata_entries())
    asyncio.run(refresh_repo_metadata(repository))
    good = read_repo_metadata(repository.home, repository.slug, repository.source)
    assert good is not None and good.payload is not None

    _later(monkeypatch, REPO_METADATA_FRESH_FOR_S)
    _gh(
        tmp_path,
        monkeypatch,
        {},
        api_failure={"stderr": "error connecting to api.github.com\n", "exit": 1},
    )
    asyncio.run(refresh_repo_metadata(repository))

    after_fail = read_repo_metadata(repository.home, repository.slug, repository.source)
    assert after_fail is not None and after_fail.payload == good.payload
    assert after_fail.revision == good.revision
    assert after_fail.last_refresh.outcome == "network_error"
    assert not refresh_wanted(repository)
    assert refresh_wanted(repository, retry=True)


def test_rate_hold_inheritance_and_budget_floor(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Core catalog rate limit holds repo-metadata even on explicit retry.
    held = PullRefreshStamp(
        outcome="rate_limited",
        at=utc_stamp(FETCHED_AT),
        reset_at=utc_stamp(FETCHED_AT + timedelta(hours=1)),
    )
    pull_list.write_list_refresh(repository.home, repository.slug, "all", held)
    assert not refresh_wanted(repository)
    assert not refresh_wanted(repository, retry=True)

    # Once the hold expires, automatic refresh still respects GraphQL background floor,
    # while explicit retry bypasses the floor.
    _later(monkeypatch, 3601)
    gh_budget.observe(
        {
            "x-ratelimit-limit": "5000",
            "x-ratelimit-remaining": "100",
            "x-ratelimit-reset": str(int((FETCHED_AT + timedelta(hours=2)).timestamp())),
            "x-ratelimit-resource": "graphql",
        },
        resource="graphql",
    )
    assert not refresh_wanted(repository)
    assert refresh_wanted(repository, retry=True)


def test_reader_isolation_across_accounts_and_private_failure(
    repository: ListedRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Reader A caches repository metadata.
    _gh(tmp_path, monkeypatch, repo_metadata_entries(reader=READER), login=READER)
    asyncio.run(refresh_repo_metadata(repository))
    row_a = read_repo_metadata(
        repository.home, repository.slug, repository.source, reader=f"gh:{READER}"
    )
    assert row_a is not None and row_a.payload is not None
    assert row_a.payload.repository.standing.stars == 42

    # Reader B lacks access (not_found_or_private): B must NOT inherit A's private data!
    gh.forget_account()
    _gh(
        tmp_path,
        monkeypatch,
        {
            "graphql:repo-metadata": ok(
                "graphql:repo-metadata",
                {"data": {"viewer": {"login": ANOTHER_READER}, "repository": None}},
            )
        },
        login=ANOTHER_READER,
    )
    asyncio.run(refresh_repo_metadata(repository, retry=True))

    latest = read_repo_metadata(repository.home, repository.slug, repository.source)
    assert latest is not None
    assert latest.reader == f"gh:{ANOTHER_READER}"
    assert latest.payload is None
    assert latest.last_refresh.outcome == "not_found_or_private"
    # Reader A's isolated row remains intact under reader=gh:octo-reader.
    kept_a = read_repo_metadata(
        repository.home, repository.slug, repository.source, reader=f"gh:{READER}"
    )
    assert kept_a == row_a

    # Reader B succeeds with distinct data -> B becomes latest; switching back to A updates A
    # and makes A latest even under the exact same pinned clock!
    gh.forget_account()
    _gh(
        tmp_path,
        monkeypatch,
        {
            "graphql:repo-metadata": ok(
                "graphql:repo-metadata",
                {"data": repo_metadata_data(reader=ANOTHER_READER, stars=99)},
            )
        },
        login=ANOTHER_READER,
    )
    asyncio.run(refresh_repo_metadata(repository, retry=True))
    latest_b = read_repo_metadata(repository.home, repository.slug, repository.source)
    assert latest_b is not None and latest_b.payload is not None
    assert latest_b.reader == f"gh:{ANOTHER_READER}"
    assert latest_b.payload.repository.standing.stars == 99

    gh.forget_account()
    _gh(tmp_path, monkeypatch, repo_metadata_entries(reader=READER), login=READER)
    asyncio.run(refresh_repo_metadata(repository, retry=True))
    latest_a_again = read_repo_metadata(repository.home, repository.slug, repository.source)
    assert latest_a_again is not None and latest_a_again.payload is not None
    assert latest_a_again.reader == f"gh:{READER}"
    assert latest_a_again.payload.repository.standing.stars == 42


def test_account_changed_mid_query_discards_payload(
    repository: ListedRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # active_account reports READER, but GraphQL viewer reports ANOTHER_READER.
    _gh(tmp_path, monkeypatch, repo_metadata_entries(reader=ANOTHER_READER), login=READER)
    asyncio.run(refresh_repo_metadata(repository))
    row = read_repo_metadata(repository.home, repository.slug, repository.source)
    assert row is not None and row.payload is None
    assert row.last_refresh.outcome == "account_changed"


def test_clear_pulls_wipes_disk_rows_blobs_and_unwritten_cache(
    repository: ListedRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    big_notes = "Z" * REPO_METADATA_INLINE_RELEASE_NOTES_BYTES
    data = repo_metadata_data(release_notes=big_notes)
    _gh(
        tmp_path,
        monkeypatch,
        {"graphql:repo-metadata": ok("graphql:repo-metadata", {"data": data})},
    )
    asyncio.run(refresh_repo_metadata(repository))
    assert read_repo_metadata(repository.home, repository.slug, repository.source) is not None
    assert (
        read_release_notes(repository.home, repository.slug, "release-RE_kwDOdemo0002") is not None
    )

    # Also seed an unwritten failure stamp to verify clear_pulls drops process memory too.
    repo_metadata._UNWRITTEN.remember(  # pyright: ignore[reportPrivateUsage]
        repository,
        PullRefreshStamp(outcome="cache_unwritable", message="blocked", at=STAMP),
    )

    cleared = clear_pulls(repository.home, repository.slug)
    assert cleared >= 1
    assert read_repo_metadata(repository.home, repository.slug, repository.source) is None
    assert read_release_notes(repository.home, repository.slug, "release-RE_kwDOdemo0002") is None
    assert repo_metadata.last_refresh(repository.home, repository.source, None) is None


# ── HTTP routes: ETag/304, non-GitHub 409, query validation, single-flight ────


def test_non_github_folder_returns_not_github_and_409_on_refresh(tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "README.md").write_text("# Plain\n", encoding="utf-8")

    with _serving(plain) as client:
        got = client.get(REPO_METADATA_ROUTE)
        assert got.status_code == 200
        assert got.headers.get("cache-control") == "no-store"
        body = got.json()
        assert body["state"] == "not_github"
        assert body["reason"] == "not_github"
        assert body["freshness"] == "absent"
        assert body["repository"] is None
        assert body["releases"] == []
        assert body["releases_total"] is None

        # Unknown query params are rejected.
        bad_query = client.get(f"{REPO_METADATA_ROUTE}?extra=1")
        assert bad_query.status_code == 400
        assert bad_query.json()["code"] == "invalid_request"

        # POST refresh returns 409 not_github.
        post = client.post(
            "/api/plugin/github/repo-metadata-refresh",
            json={},
            headers={"origin": "http://testserver"},
        )
        assert post.status_code == 409
        assert post.json()["code"] == "not_github"


def test_routes_serve_etag_304_countdown_stability_and_post_validation(
    pull_origin: Origin, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    _gh(tmp_path, monkeypatch, repo_metadata_entries(pull_origin))

    with _serving(checkout) as client:
        # Invalid POST bodies refused.
        bad_body = client.post(
            "/api/plugin/github/repo-metadata-refresh",
            json={"retry": "yes"},
            headers={"origin": "http://testserver"},
        )
        assert bad_body.status_code == 400
        bad_field = client.post(
            "/api/plugin/github/repo-metadata-refresh",
            json={"unknown": True},
            headers={"origin": "http://testserver"},
        )
        assert bad_field.status_code == 400

        # Offline GET before any refresh never calls gh and returns absent.
        absent = client.get(REPO_METADATA_ROUTE)
        assert absent.status_code == 200
        assert absent.json()["state"] == "absent"
        assert absent.json()["reason"] == "not_cached"
        assert logged_gh_calls(tmp_path) == []

        # POST refresh starts single-flight job -> 202.
        started = client.post(
            "/api/plugin/github/repo-metadata-refresh",
            json={},
            headers={"origin": "http://testserver"},
        )
        assert started.status_code == 202
        assert started.json()["refresh"] == "started"
        assert started.json()["status_route"] == REPO_METADATA_ROUTE

        # Wait for background job to settle inside the live lifespan, then verify GET + ETag.
        _wait_for_refresh_settle(client)
        first = client.get(REPO_METADATA_ROUTE)
        assert first.status_code == 200
        etag = first.headers["etag"]
        body = first.json()
        assert body["state"] == "current"
        assert body["freshness"] == "current"
        assert body["repository"]["type"] == "repository"
        assert body["repository"]["id"] == "root"
        assert body["repository"]["standing"]["stars"] == 42
        assert body["releases_total"] == 2

        # Matching If-None-Match returns 304, even as fresh_for_s counts down.
        _later(monkeypatch, 120)
        not_mod = client.get(REPO_METADATA_ROUTE, headers={"If-None-Match": etag})
        assert not_mod.status_code == 304
        assert not_mod.headers["etag"] == etag

        # POST while fresh returns 200 not_due.
        not_due = client.post(
            "/api/plugin/github/repo-metadata-refresh",
            json={},
            headers={"origin": "http://testserver"},
        )
        assert not_due.status_code == 200
        assert not_due.json()["refresh"] == "not_due"

        # Once TTL expires, state moves to stale so the ETag changes and GET returns 200.
        _later(monkeypatch, REPO_METADATA_FRESH_FOR_S + 1)
        stale = client.get(REPO_METADATA_ROUTE, headers={"If-None-Match": etag})
        assert stale.status_code == 200
        assert stale.headers["etag"] != etag
        assert stale.json()["state"] == "stale"
        assert stale.json()["freshness"] == "stale"
        assert stale.json()["revision"] == body["revision"]


def test_concurrent_refresh_joins_in_flight_single_flight_job(
    pull_origin: Origin, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    answers = {
        "auth": account(),
        "api": repo_metadata_entries(pull_origin),
        "api_failure": None,
        "latency_ms": [["graphql:repo-metadata", 150]],
    }
    for key, value in install_fake_gh(tmp_path, answers).items():
        monkeypatch.setenv(key, value)

    with _serving(checkout) as client:
        first = client.post(
            "/api/plugin/github/repo-metadata-refresh",
            json={},
            headers={"origin": "http://testserver"},
        )
        second = client.post(
            "/api/plugin/github/repo-metadata-refresh",
            json={},
            headers={"origin": "http://testserver"},
        )
        assert first.status_code == 202 and first.json()["refresh"] == "started"
        assert second.status_code == 202 and second.json()["refresh"] == "joined"
        settled = _wait_for_refresh_settle(client)
        assert settled["state"] == "current"

    calls = logged_gh_calls(tmp_path)
    assert calls.count("gh api graphql repo-metadata") == 1


def test_publish_repo_metadata_rejects_oversized_payload(repository: ListedRepository) -> None:
    data = repo_metadata_data()
    payload, revision, _ = parse_repo_pulse_meta(data, expected_login=READER, fetched_at=STAMP)
    stamp = PullRefreshStamp(outcome="succeeded", at=STAMP, reader=f"gh:{READER}")
    # Monkeypatch a tiny bound to exercise the guard cleanly.
    orig = repo_metadata.REPO_METADATA_MAX_PAYLOAD_BYTES
    try:
        repo_metadata.__dict__["REPO_METADATA_MAX_PAYLOAD_BYTES"] = 32
        with pytest.raises(ValueError, match="cache bound"):
            publish_repo_metadata(
                repository,
                reader=f"gh:{READER}",
                payload=payload,
                revision=revision,
                stamp=stamp,
            )
    finally:
        repo_metadata.__dict__["REPO_METADATA_MAX_PAYLOAD_BYTES"] = orig
