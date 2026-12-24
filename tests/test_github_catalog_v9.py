"""Focused invariant tests for ``CATALOG_SCHEMA = 9`` (issues catalog and pulls parity columns)."""

from __future__ import annotations

import contextlib
import json
import os
import sqlite3
import stat
from pathlib import Path

import pytest

from metabrowser import sqlite_access
from metabrowser.builtin_plugins.github import pull_catalog, pull_list
from metabrowser.builtin_plugins.github.pull_catalog import (
    CATALOG_SCHEMA,
    catalog_blob_store,
    catalog_heads,
    catalog_read_v9,
    catalog_search,
    catalog_window,
    catalog_write_tx,
    encode_sentinel_terms,
    read_catalog,
    read_issue_op,
    read_issue_op_stamp,
    read_pull_op,
    read_pull_status,
    read_repo_op,
    select_issue_op,
    update_issue_op,
    upgrade_catalog,
    upsert_issue_op,
    write_issue_op,
    write_pull_op,
    write_pull_status,
    write_repo_op,
)
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_record import PullRefreshStamp
from metabrowser.builtin_plugins.github.pull_status import BUCKETS, ChecksSummary, PullStatus
from metabrowser.builtin_plugins.github.repo_metadata import (
    parse_repo_pulse_meta,
    publish_repo_metadata,
    read_repo_metadata,
)
from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL
from metabrowser.cache.paths import source_pulls_directory
from tests.cache_home_fixture import (  # pyright: ignore[reportPrivateUsage]
    FixtureSource,
    _stage_and_publish_source,
    build_empty_home,
)
from tests.github_pull_fixture import (
    CANONICAL,
    FETCHED_AT,
    READER,
    head_item,
    make_released_catalog,
    make_v3_catalog,
    make_v4_catalog,
    make_v5_catalog,
    make_v6_catalog,
    make_v7_catalog,
    make_v8_catalog,
    repo_metadata_data,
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


@pytest.fixture
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ListedRepository:
    home = tmp_path / "home"
    build_empty_home(home)
    _stage_and_publish_source(home, SOURCE, opened=False)
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    return ListedRepository(home, SOURCE.slug, "octo", "demo")


def test_encode_sentinel_terms_dedupes_sorts_and_isolates_substrings() -> None:
    assert encode_sentinel_terms([]) == ""
    assert encode_sentinel_terms(["", "   "]) == ""
    encoded = encode_sentinel_terms(
        ["Bug", " priority ", "bug", "API", "line1\nline2", "Übersetzung"]
    )
    assert encoded == "\napi\nbug\nline1 line2\npriority\nübersetzung\n"
    assert "\nbug\n" in encoded
    assert "\ndebug\n" not in encoded
    assert "\nug\n" not in encoded
    assert "\nline1\n" not in encoded
    assert "\nübersetzung\n" in encoded


def test_v8_to_v9_upgrade_unicode_folds_labels_and_rejects_bad_open_state_reason(
    repository: ListedRepository,
) -> None:
    from metabrowser.builtin_plugins.github import repo_metadata
    from metabrowser.objects.common import derive_issue_display_state

    item = head_item(9, "feat/i18n", "Unicode labels")
    item["labels"] = [{"name": "Übersetzung"}, {"name": "Équipe"}]
    seed_catalog(repository, [item], fetched_at=STAMP)
    make_v8_catalog(repository)
    LOCAL_SQLITE_POOL.close_all()
    assert upgrade_catalog(repository) is True

    def read_labels(db: sqlite3.Connection) -> str:
        row = db.execute("SELECT labels_text FROM pulls WHERE number = 9").fetchone()
        return str(row[0]) if row else ""

    labels_text = catalog_read_v9(repository.home, repository.slug, read_labels, default="")
    assert labels_text == "\néquipe\nübersetzung\n"

    # cached_has_issues_enabled respects in-memory reader mismatch after an account switch.
    meta_payload, meta_rev, _ = parse_repo_pulse_meta(
        repo_metadata_data(has_issues_enabled=True),
        expected_login=READER,
        fetched_at=STAMP,
    )
    assert publish_repo_metadata(
        repository,
        reader=f"gh:{READER}",
        payload=meta_payload,
        revision=meta_rev,
        stamp=PullRefreshStamp(outcome="succeeded", at=STAMP, reader=f"gh:{READER}"),
    )
    assert (
        repo_metadata.cached_has_issues_enabled(repository.home, repository.slug, repository.source)
        is True
    )
    repo_metadata._UNWRITTEN.remember(  # pyright: ignore[reportPrivateUsage]
        repository,
        PullRefreshStamp(outcome="network_error", at=STAMP, reader="gh:bob"),
    )
    try:
        assert (
            repo_metadata.cached_has_issues_enabled(
                repository.home, repository.slug, repository.source
            )
            is None
        )
    finally:
        repo_metadata.forget()

    assert derive_issue_display_state(state="open", state_reason="reopened") == "open"
    with pytest.raises(ValueError, match="unknown issue state reason"):
        derive_issue_display_state(state="open", state_reason="bogus")


@pytest.mark.parametrize("legacy_version", [1, 3, 4, 5, 6, 7, 8])
def test_in_place_upgrade_from_all_prior_versions_to_v9_preserves_state_and_backfills_pulls(
    repository: ListedRepository, legacy_version: int
) -> None:
    """Every prior schema (1, 3, 4, 5, 6, 7, 8) upgrades in place to v9 with exact schema match."""
    items = [
        head_item(
            1,
            "feat/auth",
            "Auth token update",
            draft=True,
            head_repository="octo/demo",
        )
        | {
            "created_at": "2026-09-10T08:00:00Z",
            "labels": [{"name": "Priority"}, {"name": "bug"}, {"name": "BUG"}],
        },
        head_item(
            2,
            "fix/merge",
            "Merged release prep",
            state="closed",
            merged=True,
        )
        | {
            "created_at": "2026-09-12T09:30:00Z",
            "labels": [],
        },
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
    meta_payload, meta_rev, _ = parse_repo_pulse_meta(
        repo_metadata_data(), expected_login=READER, fetched_at=STAMP
    )
    assert publish_repo_metadata(
        repository,
        reader=f"gh:{READER}",
        payload=meta_payload,
        revision=meta_rev,
        stamp=PullRefreshStamp(outcome="succeeded", at=STAMP, reader=f"gh:{READER}"),
    )

    if legacy_version == 1:
        make_released_catalog(repository)
    elif legacy_version == 3:
        make_v3_catalog(repository)
    elif legacy_version == 4:
        make_v4_catalog(repository)
    elif legacy_version == 5:
        make_v5_catalog(repository)
    elif legacy_version == 6:
        make_v6_catalog(repository)
    elif legacy_version == 7:
        make_v7_catalog(repository)
    else:
        make_v8_catalog(repository)

    path = _catalog_path(repository)
    with contextlib.closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (legacy_version,)

    # Read-only reads on un-upgraded v1..v8 must make ZERO disk mutations!
    before_disk = _fingerprint(repository.home)
    assert read_issue_op(repository.home, repository.slug, "record_refresh", 1) is None
    assert (
        catalog_read_v9(
            repository.home,
            repository.slug,
            lambda db: db.execute("SELECT COUNT(*) FROM issues").fetchone()[0],
            default=-1,
        )
        == -1
    )
    if legacy_version >= 3:
        state_ro, rows_ro, _ = catalog_window(repository.home, repository.slug, "all", limit=10)
        assert state_ro == before_state and len(rows_ro) == 2
        assert read_pull_status(repository.home, repository.slug, 1) == status
    if legacy_version >= 5:
        assert read_pull_op(repository.home, repository.slug, "record_refresh", 1) is not None
        assert read_repo_op(repository.home, repository.slug, "cores_refresh") is not None
    if legacy_version >= 6:
        heads_ro = catalog_heads(repository)
        assert heads_ro.pulls is not None and [p.number for p in heads_ro.pulls] == [2, 1]
        assert [r["number"] for r in catalog_search(repository, "token")["rows"]] == [1]
    if legacy_version >= 7:
        meta_ro = read_repo_metadata(repository.home, repository.slug, repository.source)
        assert meta_ro is not None and meta_ro.payload is not None
    assert _fingerprint(repository.home) == before_disk

    # In-place upgrade to v9 produces byte-identical sqlite_schema to a fresh v9 database.
    assert upgrade_catalog(repository) is True
    LOCAL_SQLITE_POOL.close_all()

    with contextlib.closing(sqlite3.connect(path, isolation_level=None, cached_statements=0)) as db:
        sqlite_access.apply_settings(db)
        assert db.execute("PRAGMA journal_mode").fetchone() == ("wal",)
        assert db.execute("PRAGMA user_version").fetchone() == (CATALOG_SCHEMA,)
        schema = (
            frozenset(
                db.execute("SELECT type, name, tbl_name, sql FROM main.sqlite_schema").fetchall()
            )
            - pull_catalog._SQLITE_INTERNAL_SCHEMA
        )  # pyright: ignore[reportPrivateUsage]
        assert schema == frozenset(pull_catalog._SCHEMA)  # pyright: ignore[reportPrivateUsage]
        scalars = {
            row[0]: row[1:]
            for row in db.execute(
                "SELECT number, created_at, comments_count, reactions_count, milestone, "
                "review_decision, labels_text, assignees_text FROM pulls ORDER BY number"
            ).fetchall()
        }
        assert scalars == {
            1: ("2026-09-10T08:00:00Z", 0, 0, "", "", "\nbug\npriority\n", ""),
            2: ("2026-09-12T09:30:00Z", 0, 0, "", "", "", ""),
        }
        db.execute("INSERT INTO pulls_fts(pulls_fts) VALUES('integrity-check')")
        db.execute("INSERT INTO issues_fts(issues_fts) VALUES('integrity-check')")
        if legacy_version >= 3:
            assert db.execute("SELECT COUNT(*) FROM pull_status").fetchone() == (1,)
        if legacy_version >= 5:
            assert db.execute("SELECT COUNT(*) FROM pull_ops").fetchone() == (1,)
            assert db.execute("SELECT COUNT(*) FROM repo_ops").fetchone() == (1,)
            assert db.execute("SELECT COUNT(*) FROM blob_meta").fetchone() == (1,)
        if legacy_version >= 7:
            assert db.execute("SELECT COUNT(*) FROM repo_metadata").fetchone() == (1,)

    # Header user_version is 9 so earlier builds (<= v8) refuse as newer_cache.
    header = path.read_bytes()[:100]
    assert int.from_bytes(header[60:64]) == CATALOG_SCHEMA
    with pytest.raises(
        pull_catalog.NewerCatalogError,
        match=f"catalog schema {CATALOG_SCHEMA}, where this release reads up to 8",
    ):
        pull_catalog._refuse_newer("catalog schema", int.from_bytes(header[60:64]), 8)  # pyright: ignore[reportPrivateUsage]


def test_issue_ops_crud_is_decoupled_from_pr_checkpoint_revision(
    repository: ListedRepository,
) -> None:
    seed_catalog(repository, [head_item(1, "feat/a", "Keep revision")], fetched_at=STAMP)
    before = read_catalog(repository.home, repository.slug)
    assert before is not None

    assert read_issue_op(repository.home, repository.slug, "record_refresh", 1008) is None
    assert read_issue_op_stamp(repository.home, repository.slug, "record_refresh", 1008) is None

    first = write_issue_op(
        repository.home, repository.slug, "record_refresh", 1008, '{"outcome":"succeeded"}'
    )
    assert first.version == 1
    assert read_issue_op(repository.home, repository.slug, "record_refresh", 1008) == first
    assert (
        read_issue_op_stamp(repository.home, repository.slug, "record_refresh", 1008) == first.stamp
    )

    updated, kept_flag = update_issue_op(
        repository.home,
        repository.slug,
        "record_refresh",
        1008,
        lambda db, held: (
            '{"outcome":"network_error"}'
            if held is not None and select_issue_op(db, "record_refresh", 1008) == held
            else None,
            True,
        ),
    )
    assert kept_flag is True
    assert updated is not None and updated.version == 2
    assert updated.body == '{"outcome":"network_error"}'

    # No-op update returning None keeps version unchanged.
    noop, skipped = update_issue_op(
        repository.home,
        repository.slug,
        "record_refresh",
        1008,
        lambda _db, _held: (None, "skipped"),
    )
    assert skipped == "skipped" and noop == updated

    # Explicit upsert helper inside catalog_write_tx also increments cleanly.
    third = catalog_write_tx(
        repository.home,
        repository.slug,
        lambda db: upsert_issue_op(db, "timeline_refresh", 1008, '{"pages":1}'),
    )
    assert third.version == 1

    # PR checkpoint revision and epoch never moved.
    after = read_catalog(repository.home, repository.slug)
    assert after is not None
    assert (after.epoch, after.revision) == (before.epoch, before.revision)


def test_issues_table_indexes_and_fts5_round_trip(repository: ListedRepository) -> None:
    seed_catalog(repository, [head_item(1, "feat/a", "PR")], fetched_at=STAMP)

    def insert_issues(db: sqlite3.Connection) -> None:
        db.execute(
            "INSERT INTO issues("
            "number, state, state_reason, updated_at, created_at, closed_at, "
            "comments_count, reactions_count, author, milestone, issue_type, "
            "labels_text, assignees_text, locked, pinned, title, body"
            ") VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                1008,
                "open",
                None,
                "2026-10-01T12:00:00Z",
                "2026-09-20T10:00:00Z",
                None,
                7,
                14,
                "jlevy",
                "v1.3",
                "Feature",
                "\nenhancement\nui\n",
                "\njlevy\n",
                0,
                1,
                "Add GitHub Issues browsing tab",
                '{"number":1008}',
            ),
        )
        db.execute(
            "INSERT INTO issues_fts(rowid, title, author, labels_text, milestone, issue_type) "
            "VALUES(?, ?, ?, ?, ?, ?)",
            (
                1008,
                "Add GitHub Issues browsing tab",
                "jlevy",
                "\nenhancement\nui\n",
                "v1.3",
                "Feature",
            ),
        )

    catalog_write_tx(repository.home, repository.slug, insert_issues)

    def verify(db: sqlite3.Connection) -> tuple[list[int], dict[str, str]]:
        fts_hits = [
            row[0]
            for row in db.execute(
                "SELECT rowid FROM issues_fts WHERE issues_fts MATCH '\"browsing\"*' ORDER BY rowid DESC"
            ).fetchall()
        ]
        plans: dict[str, str] = {}
        for name, sql in (
            (
                "issues_updated_number",
                "SELECT number FROM issues ORDER BY updated_at DESC, number DESC LIMIT 10",
            ),
            (
                "issues_state_updated_number",
                "SELECT number FROM issues WHERE state='open' ORDER BY updated_at DESC, number DESC LIMIT 10",
            ),
            (
                "issues_created_number",
                "SELECT number FROM issues ORDER BY created_at DESC, number DESC LIMIT 10",
            ),
            (
                "issues_state_created_number",
                "SELECT number FROM issues WHERE state='open' ORDER BY created_at DESC, number DESC LIMIT 10",
            ),
            (
                "issues_comments_number",
                "SELECT number FROM issues ORDER BY comments_count DESC, number DESC LIMIT 10",
            ),
            (
                "issues_reactions_number",
                "SELECT number FROM issues ORDER BY reactions_count DESC, number DESC LIMIT 10",
            ),
            (
                "issues_author_number",
                "SELECT number FROM issues WHERE author='jlevy' COLLATE NOCASE ORDER BY number DESC LIMIT 10",
            ),
            (
                "pulls_created_number",
                "SELECT number FROM pulls ORDER BY created_at DESC, number DESC LIMIT 10",
            ),
            (
                "pulls_state_created_number",
                "SELECT number FROM pulls WHERE state='open' ORDER BY created_at DESC, number DESC LIMIT 10",
            ),
            (
                "pulls_comments_number",
                "SELECT number FROM pulls ORDER BY comments_count DESC, number DESC LIMIT 10",
            ),
            (
                "pulls_reactions_number",
                "SELECT number FROM pulls ORDER BY reactions_count DESC, number DESC LIMIT 10",
            ),
        ):
            plans[name] = " ".join(
                str(r[3]) for r in db.execute(f"EXPLAIN QUERY PLAN {sql}").fetchall()
            )
        return fts_hits, plans

    hits, plans = catalog_read_v9(repository.home, repository.slug, verify, default=([], {}))
    assert hits == [1008]
    for index_name, plan in plans.items():
        assert index_name in plan, f"expected {index_name} in plan: {plan}"


@pytest.mark.skipif(os.name != "posix", reason="POSIX directory permissions")
@pytest.mark.parametrize("catalog_version", [8, 9])
def test_readonly_chmod_500_v8_and_v9_leave_zero_wal_or_shm_side_effects(
    repository: ListedRepository, catalog_version: int
) -> None:
    seed_catalog(repository, [head_item(7, "feat/ro", "RO check")], fetched_at=STAMP)
    write_issue_op(repository.home, repository.slug, "record_refresh", 7, '{"outcome":"succeeded"}')
    if catalog_version == 8:
        make_v8_catalog(repository)
    LOCAL_SQLITE_POOL.close_all()

    pulls_dir = repository.home / source_pulls_directory(repository.slug)
    for sidecar in ("catalog.sqlite3-wal", "catalog.sqlite3-shm"):
        assert not (pulls_dir / sidecar).exists()
    before_disk = _fingerprint(repository.home)
    pulls_dir.chmod(0o500)
    try:
        op = read_issue_op(repository.home, repository.slug, "record_refresh", 7)
        if catalog_version == 9:
            assert op is not None and op.body == '{"outcome":"succeeded"}'
        else:
            assert op is None
        for sidecar in ("catalog.sqlite3-wal", "catalog.sqlite3-shm"):
            assert not (pulls_dir / sidecar).exists()
    finally:
        pulls_dir.chmod(0o700)
    assert _fingerprint(repository.home) == before_disk
