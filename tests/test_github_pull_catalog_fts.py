"""Focused invariant tests for catalog v6 indexing, FTS5 search, warm RAM overlay, and VACUUM."""

from __future__ import annotations

import asyncio
import contextlib
import json
import sqlite3
import stat
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

import pytest

from metabrowser import sqlite_access
from metabrowser.builtin_plugins.github import pull_catalog, pull_list, pull_list_refresh
from metabrowser.builtin_plugins.github.pull_catalog import (
    CATALOG_PROJECTION,
    CATALOG_SCHEMA,
    CATALOG_VACUUM_OP_KEY,
    CatalogState,
    catalog_blob_store,
    catalog_heads,
    catalog_search,
    catalog_window,
    clear_warm_overlay,
    publish_page,
    read_catalog,
    read_catalog_vacuum,
    read_pull_op,
    read_pull_status,
    read_repo_op,
    upgrade_catalog,
    vacuum_catalog_after_backfill,
    write_pull_op,
    write_pull_status,
    write_repo_op,
)
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_list_refresh import (  # pyright: ignore[reportPrivateUsage]
    _row,
    refresh_pull_list,
)
from metabrowser.builtin_plugins.github.pull_record import clear_pulls
from metabrowser.builtin_plugins.github.pull_status import BUCKETS, ChecksSummary, PullStatus
from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL
from metabrowser.storage_lease import cache_use_epoch, cache_use_scope, retain_cache_use
from tests.cache_home_fixture import (  # pyright: ignore[reportPrivateUsage]
    FixtureSource,
    _stage_and_publish_source,
    build_empty_home,
)
from tests.github_pull_fixture import (
    CANONICAL,
    FETCHED_AT,
    READER,
    generated_item,
    head_item,
    make_released_catalog,
    make_v3_catalog,
    make_v4_catalog,
    make_v5_catalog,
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


def _fts_integrity_check(path: Path) -> None:
    """Verify ``pulls_fts`` passes SQLite FTS5 integrity-check under hardened settings."""
    with contextlib.closing(sqlite3.connect(path, isolation_level=None, cached_statements=0)) as db:
        sqlite_access.apply_settings(db)
        db.execute("INSERT INTO pulls_fts(pulls_fts) VALUES('integrity-check')")


@pytest.fixture
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ListedRepository:
    home = tmp_path / "home"
    build_empty_home(home)
    _stage_and_publish_source(home, SOURCE, opened=False)
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    return ListedRepository(home, SOURCE.slug, "octo", "demo")


# ── In-place upgrades (v1 / v3 / v4 / v5 -> v6) and older-release refusal ──────


@pytest.mark.parametrize("legacy_version", [1, 3, 4, 5])
def test_in_place_upgrade_to_v6_backfills_scalars_and_fts5_with_zero_lost_rows(
    repository: ListedRepository, legacy_version: int
) -> None:
    """v1, v3, v4, and v5 catalogs upgrade in place to v6, preserving all rows and tables."""
    items = [
        head_item(
            1, "feat/auth", "Straße: 100% _ready auth", draft=True, head_repository="OCTO/Demo"
        ),
        head_item(2, "fix/merge", "Merged token cleanup", state="closed", merged=True),
        head_item(3, "fork-branch", "Fork contribution", head_repository="forker/demo"),
        head_item(4, "deleted-fork", "Deleted fork PR", head_repository=None),
    ]
    items[3]["user"] = None
    before_state = seed_catalog(repository, items, fetched_at=STAMP)

    status = PullStatus(
        number=1,
        head="b" * 40,
        base_ref="main",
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
    else:
        make_v5_catalog(repository)

    path = _catalog_path(repository)
    with contextlib.closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (legacy_version,)

    # Read-only GET before upgrade never mutates disk; v5 operational tables remain readable.
    before_disk = _fingerprint(repository.home)
    if legacy_version >= 3:
        state_ro, rows_ro, _ = catalog_window(repository.home, repository.slug, "all", limit=10)
        assert state_ro == before_state and len(rows_ro) == 4
        assert read_pull_status(repository.home, repository.slug, 1) == status
    if legacy_version == 5:
        assert read_pull_op(repository.home, repository.slug, "record_refresh", 1) is not None
        assert read_repo_op(repository.home, repository.slug, "cores_refresh") is not None
        assert (
            catalog_blob_store(repository.home, repository.slug)
            .read_bytes("pull_record", "1", max_bytes=4096)
            .data
            == blob_payload
        )
    assert _fingerprint(repository.home) == before_disk

    # In-place upgrade to v6.
    assert upgrade_catalog(repository) is True
    LOCAL_SQLITE_POOL.close_all()

    with contextlib.closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA journal_mode").fetchone() == ("wal",)
        assert db.execute("PRAGMA user_version").fetchone() == (CATALOG_SCHEMA,)
        scalars = {
            row[0]: row[1:]
            for row in db.execute(
                "SELECT number, title, author, head_repository, head_ref, draft, merged_at "
                "FROM pulls ORDER BY number"
            ).fetchall()
        }
        assert scalars == {
            1: ("Straße: 100% _ready auth", "contributor", "OCTO/Demo", "feat/auth", 1, None),
            2: (
                "Merged token cleanup",
                "contributor",
                "octo/demo",
                "fix/merge",
                0,
                items[1]["merged_at"],
            ),
            3: ("Fork contribution", "contributor", "forker/demo", "fork-branch", 0, None),
            4: ("Deleted fork PR", "", "", "deleted-fork", 0, None),
        }
        if legacy_version >= 3:
            assert db.execute("SELECT COUNT(*) FROM pull_status").fetchone() == (1,)
        if legacy_version == 5:
            assert db.execute("SELECT COUNT(*) FROM pull_ops").fetchone() == (1,)
            assert db.execute("SELECT COUNT(*) FROM repo_ops").fetchone() == (1,)
            assert db.execute("SELECT COUNT(*) FROM blob_meta").fetchone() == (1,)

    _fts_integrity_check(path)

    # Header user_version is 6 so older releases refuse as newer_cache without touching WAL.
    header = path.read_bytes()[:100]
    assert header[18:20] == b"\x02\x02"
    assert int.from_bytes(header[60:64]) == CATALOG_SCHEMA
    with pytest.raises(
        pull_catalog.NewerCatalogError,
        match=f"catalog schema {CATALOG_SCHEMA}, where this release reads up to 5",
    ):
        pull_catalog._refuse_newer("catalog schema", int.from_bytes(header[60:64]), 5)  # pyright: ignore[reportPrivateUsage]

    # Upgraded indexed queries and FTS5 search work immediately.
    heads = catalog_heads(repository)
    assert heads.pulls is not None
    assert [p.number for p in heads.pulls] == [2, 1]
    assert [r["number"] for r in catalog_search(repository, "token")["rows"]] == [2]
    assert [r["number"] for r in catalog_search(repository, "STRASSE _READY 100%")["rows"]] == [1]

    if legacy_version == 5:
        assert read_pull_op(repository.home, repository.slug, "record_refresh", 1) is not None
        assert read_repo_op(repository.home, repository.slug, "cores_refresh") is not None
        assert (
            catalog_blob_store(repository.home, repository.slug)
            .read_bytes("pull_record", "1", max_bytes=4096)
            .data
            == blob_payload
        )


def test_fts5_sync_stays_consistent_across_updates_metadata_only_deltas_and_account_reset(
    repository: ListedRepository,
) -> None:
    """Explicit transactional FTS5 sync passes integrity-check across all _commit paths."""
    state = seed_catalog(
        repository,
        [
            head_item(1, "feat/alpha", "Alpha parser"),
            head_item(2, "feat/beta", "Beta renderer"),
        ],
        fetched_at=STAMP,
    )
    path = _catalog_path(repository)
    _fts_integrity_check(path)

    # Update title of pull request 1: old term disappears from FTS5, new term appears.
    retitled = head_item(1, "feat/alpha", "Gamma compiler") | {
        "updated_at": "2026-10-02T12:00:00Z",
    }
    assert publish_page(repository, state, state, (_row(retitled)[0],))
    state = read_catalog(repository.home, repository.slug)
    assert state is not None
    assert catalog_search(repository, "alpha")["rows"] == []
    assert [r["number"] for r in catalog_search(repository, "gamma")["rows"]] == [1]
    _fts_integrity_check(path)

    # Metadata-only update (state changed, title/author/head_ref unchanged): FTS5 stays valid.
    closed_only = retitled | {"state": "closed", "updated_at": "2026-10-03T12:00:00Z"}
    assert publish_page(repository, state, state, (_row(closed_only)[0],))
    state = read_catalog(repository.home, repository.slug)
    assert state is not None
    assert catalog_search(repository, "gamma")["rows"] == [
        {"number": 1, "title": "Gamma compiler", "state": "closed"}
    ]
    _fts_integrity_check(path)

    # Account reset wipes pulls and pulls_fts via delete-all, then indexes new rows cleanly.
    reset_state = CatalogState(
        projection_version=CATALOG_PROJECTION,
        source=repository.source,
        repository_id=state.repository_id,
        reader="gh:other-account",
        fetched_at="2026-10-04T12:00:00Z",
        count_at="2026-10-04T12:00:00Z",
        totals={"all": 1, "open": 1, "closed": 0},
        done={"all": True, "open": True, "closed": True},
    )
    assert publish_page(
        repository, state, reset_state, (_row(head_item(9, "feat/delta", "Delta service"))[0],)
    )
    assert catalog_search(repository, "gamma")["rows"] == []
    assert catalog_search(repository, "beta")["rows"] == []
    assert [r["number"] for r in catalog_search(repository, "delta")["rows"]] == [9]
    _fts_integrity_check(path)


# ── Indexed catalog_heads and FTS5 catalog_search invariants ───────────────────


def test_catalog_heads_uses_pulls_head_repo_number_index_without_table_scan(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``catalog_heads`` uses ``pulls_head_repo_number`` (zero ``SCAN pulls``, zero ``json_extract``)."""
    items = [
        head_item(
            n,
            f"branch-{n}",
            f"Pull {n}",
            state="open" if n % 3 else "closed",
            draft=(n % 3 != 0 and n % 5 == 0),
            merged=(n % 3 == 0 and n % 2 == 0),
            head_repository=(
                "OCTO/Demo" if n % 4 == 0 else "forker/demo" if n % 4 in (1, 2) else None
            ),
        )
        for n in range(1, 201)
    ]
    seed_catalog(repository, items, fetched_at=STAMP)
    LOCAL_SQLITE_POOL.close_all()
    clear_warm_overlay()

    traced_sql: list[str] = []
    real_connect = sqlite3.connect

    def tracing_connect(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        conn = real_connect(*args, **kwargs)
        conn.set_trace_callback(traced_sql.append)
        return conn

    monkeypatch.setattr(sqlite3, "connect", tracing_connect)
    found = catalog_heads(repository)
    assert found.pulls is not None
    assert [p.number for p in found.pulls] == list(range(200, 0, -4))
    assert not any("json_extract" in sql.lower() for sql in traced_sql)

    pulls_queries = [sql for sql in traced_sql if "FROM pulls" in sql]
    assert pulls_queries, f"expected pulls query in traced SQL: {traced_sql}"
    with contextlib.closing(real_connect(_catalog_path(repository))) as db:
        plan_lines = [
            row[3]
            for row in db.execute(
                "EXPLAIN QUERY PLAN "
                "SELECT number, state, draft, merged_at IS NOT NULL, title, head_ref "
                "FROM pulls WHERE head_repository = ? COLLATE NOCASE AND number >= ? "
                "ORDER BY number DESC",
                ("octo/demo", 1),
            ).fetchall()
        ]
    assert any("SEARCH pulls USING INDEX pulls_head_repo_number" in line for line in plan_lines), (
        plan_lines
    )
    assert not any("SCAN pulls" in line for line in plan_lines), plan_lines
    assert not any("TEMP B-TREE" in line for line in plan_lines), plan_lines


def test_catalog_search_handles_fts5_operators_punctuation_unicode_and_substring_fallback(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``catalog_search`` uses FTS5 safely on hostile punctuation/operators and falls back cleanly."""
    items = [
        head_item(1, "b1", "Straße: 100% _ready", draft=True),
        head_item(2, "b2", "Fix c++ parser in a-b module"),
        head_item(3, "b3", "Add foo:bar and foo*bar routing"),
        head_item(4, "b4", 'Handle "quoted" NOT OR AND NEAR tokens'),
        head_item(5, "b5", "Support ^start (parens) and +++ operators"),
        head_item(6, "b6", "Refactor auth_token_validator pipeline"),
        head_item(7, "b7", "Fix cache alpha beta foo and bar"),
        head_item(8, "b8", "Support café and 日本語 titles"),
        head_item(12, "b12", "Number twelve", state="closed", merged=True),
        head_item(120, "b120", "Number one twenty"),
    ]
    seed_catalog(repository, items, fetched_at=STAMP)
    LOCAL_SQLITE_POOL.close_all()
    clear_warm_overlay()

    traced_sql: list[str] = []
    real_connect = sqlite3.connect

    def tracing_connect(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        conn = real_connect(*args, **kwargs)
        conn.set_trace_callback(traced_sql.append)
        return conn

    monkeypatch.setattr(sqlite3, "connect", tracing_connect)

    expected_cases: list[tuple[str, list[int]]] = [
        # Word & prefix FTS5 queries
        ("parser", [2]),
        ("rout", [3]),
        ("NOT", [4]),
        ("AND", [8, 7, 5, 4, 3]),
        ("OR", [8, 6, 5, 4]),
        ("NEAR", [4]),
        ("NOT AND OR", [4]),
        # Punctuation & quoted queries (zero FTS5 syntax errors, zero false positives!)
        ("a-b", [2]),
        ("foo:bar", [3]),
        ("foo*bar", [3]),
        ('"quoted"', [4]),
        ("c++", [2]),
        ("^start", [5]),
        ("(parens)", [5]),
        ("+++", [5]),
        ("---", []),
        ('""', []),
        ("***", []),
        ("100%", [1]),
        ("_ready", [1]),
        ("100_", []),
        # Unicode casefold & non-ASCII
        ("Straße", [1]),
        ("STRASSE _READY 100%", [1]),
        ("café", [8]),
        ("日本語", [8]),
        # Mid-word substring fallback ("oken" inside "auth_token_validator")
        ("oken", [6, 4]),
        ("validator", [6]),
        # Primary-key numeric exact & prefix fast paths
        ("12", [12]),
        ("#12", [12, 120]),
        ("#", [120, 12, 8, 7, 6, 5, 4, 3, 2, 1]),
    ]
    for query, expected_numbers in expected_cases:
        clear_warm_overlay()
        res = catalog_search(repository, query)
        assert [row["number"] for row in res["rows"]] == expected_numbers, (
            f"query={query!r} returned {res['rows']}"
        )

    assert not any("json_extract" in sql.lower() for sql in traced_sql)
    assert not any("title_matches" in sql.lower() for sql in traced_sql)
    assert any("pulls_fts MATCH" in sql for sql in traced_sql)

    # Confirm FTS5 query uses native reverse rowid order (zero TEMP B-TREE).
    with contextlib.closing(real_connect(_catalog_path(repository))) as db:
        plan_lines = [
            row[3]
            for row in db.execute(
                "EXPLAIN QUERY PLAN "
                "SELECT p.number, p.state, p.draft, p.merged_at IS NOT NULL, p.title "
                "FROM pulls_fts f JOIN pulls p ON p.number = f.rowid "
                "WHERE pulls_fts MATCH ? AND f.rowid >= ? ORDER BY f.rowid DESC LIMIT ?",
                ('title : ("parser"*)', 1, 13),
            ).fetchall()
        ]
    assert any("VIRTUAL TABLE" in line for line in plan_lines), plan_lines
    assert not any("TEMP B-TREE" in line for line in plan_lines), plan_lines


# ── Bounded process-local (epoch, revision) warm RAM overlay ───────────────────


def test_warm_ram_overlay_serves_repeated_gets_without_querying_pulls_and_stays_ro_safe(
    repository: ListedRepository,
) -> None:
    """Repeated GETs on unchanged ``(epoch, revision)`` skip ``pulls`` queries and leave disk untouched."""
    seed_catalog(
        repository,
        [head_item(n, f"branch-{n}", f"Auth fix {n}") for n in range(1, 21)],
        fetched_at=STAMP,
    )
    clear_warm_overlay()

    # Warm all three GET surfaces while pooled Case 1 reader is active.
    state1, win1, after1 = catalog_window(repository.home, repository.slug, "all", limit=10)
    heads1 = catalog_heads(repository)
    search1 = catalog_search(repository, "auth")
    assert state1 is not None and len(win1) == 10 and after1 == 11
    assert heads1.pulls is not None and len(heads1.pulls) == 20
    assert len(search1["rows"]) == 12

    # Caller mutations must never corrupt the warm overlay.
    win1[0]["title"] = "MUTATED"
    win1[0]["labels"].append("mutated-label")
    win1.clear()
    search1["rows"][0]["title"] = "MUTATED"
    search1["rows"].clear()

    # Attach trace callback directly to the active pooled reader to assert zero pulls/FTS5 SQL.
    slot = LOCAL_SQLITE_POOL._lookup_slot(  # pyright: ignore[reportPrivateUsage]
        repository.home,
        pull_catalog._relative(repository.slug),  # pyright: ignore[reportPrivateUsage]
    )
    assert slot is not None and slot.reader is not None
    traced: list[str] = []
    slot.reader.set_trace_callback(traced.append)
    before = _fingerprint(repository.home)
    try:
        state2, win2, after2 = catalog_window(repository.home, repository.slug, "all", limit=10)
        heads2 = catalog_heads(repository)
        search2 = catalog_search(repository, "auth")
    finally:
        slot.reader.set_trace_callback(None)

    assert _fingerprint(repository.home) == before
    assert state2 == state1 and after2 == 11 and len(win2) == 10
    assert win2[0]["title"] == "Auth fix 20" and "mutated-label" not in win2[0]["labels"]
    assert heads2 == heads1
    assert len(search2["rows"]) == 12 and search2["rows"][0]["title"] == "Auth fix 20"
    assert not any("FROM pulls" in sql for sql in traced), traced
    assert not any("pulls_fts" in sql for sql in traced), traced

    # Read-only chmod 500 directory: cold miss AND warm hit leave zero side effects.
    LOCAL_SQLITE_POOL.close_all()
    clear_warm_overlay()
    pulls_dir = _catalog_path(repository).parent
    pulls_dir.chmod(0o500)
    try:
        before_ro = _fingerprint(repository.home)
        s_miss, w_miss, _ = catalog_window(repository.home, repository.slug, "all", limit=5)
        s_hit, w_hit, _ = catalog_window(repository.home, repository.slug, "all", limit=5)
        assert s_miss == state1 and s_hit == state1 and w_miss == w_hit and len(w_hit) == 5
        assert _fingerprint(repository.home) == before_ro
    finally:
        pulls_dir.chmod(0o700)


_EXTERNAL_PUBLISH_SCRIPT = """
import sys
from pathlib import Path
from metabrowser.builtin_plugins.github import pull_catalog
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_list_refresh import _row
from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL
from tests.github_pull_fixture import head_item

home = Path(sys.argv[1])
slug = sys.argv[2]
repo = ListedRepository(home, slug, "octo", "demo")
try:
    current = pull_catalog.read_catalog(home, slug)
    assert current is not None
    item = head_item(999, "feat/external", "External process update")
    item["updated_at"] = "2026-10-05T12:00:00Z"
    row, _ = _row(item)
    proposed = current.model_copy(
        update={
            "totals": {
                "all": current.totals["all"] + 1,
                "open": current.totals["open"] + 1,
                "closed": current.totals["closed"],
            }
        }
    )
    assert pull_catalog.publish_page(repo, current, proposed, (row,))
finally:
    LOCAL_SQLITE_POOL.close_all()
print("published")
"""


def test_warm_ram_overlay_invalidates_on_external_process_write_scope_exit_and_clear_pulls(
    repository: ListedRepository, tmp_path: Path
) -> None:
    """External revision advance, scope teardown, and ``clear_pulls`` never serve stale rows."""
    seed_catalog(repository, [head_item(1, "feat/one", "Initial entry")], fetched_at=STAMP)
    clear_warm_overlay()

    # Warm all three views at revision 1.
    s1, w1, _ = catalog_window(repository.home, repository.slug, "all", limit=10)
    h1 = catalog_heads(repository)
    q1 = catalog_search(repository, "external")
    assert s1 is not None and [r["number"] for r in w1] == [1]
    assert h1.pulls is not None and [p.number for p in h1.pulls] == [1]
    assert q1["rows"] == []

    # External process publishes pull request 999, advancing checkpoint.revision.
    proc = subprocess.run(
        [sys.executable, "-c", _EXTERNAL_PUBLISH_SCRIPT, str(repository.home), repository.slug],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.stdout.strip() == "published"

    # Reader immediately sees revision 2 across all three GET surfaces.
    s2, w2, _ = catalog_window(repository.home, repository.slug, "all", limit=10)
    h2 = catalog_heads(repository)
    q2 = catalog_search(repository, "external")
    assert s2 is not None and s2.revision > s1.revision
    assert [r["number"] for r in w2] == [999, 1]
    assert h2.pulls is not None and [p.number for p in h2.pulls] == [999, 1]
    assert [r["number"] for r in q2["rows"]] == [999]

    # cache_use_scope teardown on a scope-owned home clears overlay entries and rotates cache_use_epoch.
    scoped_home = tmp_path / "scoped-home"
    scoped_repo = ListedRepository(scoped_home, SOURCE.slug, "octo", "demo")
    clear_warm_overlay()
    with cache_use_scope():
        build_empty_home(scoped_home)
        _stage_and_publish_source(scoped_home, SOURCE, opened=False)
        retain_cache_use(scoped_home)
        seed_catalog(scoped_repo, [head_item(1, "feat/one", "Scoped entry")], fetched_at=STAMP)
        epoch_a = cache_use_epoch(scoped_home)
        assert epoch_a is not None
        catalog_window(scoped_home, scoped_repo.slug, "all", limit=5)
        assert len(pull_catalog._WARM_OVERLAY._items) == 1  # pyright: ignore[reportPrivateUsage]
    assert len(pull_catalog._WARM_OVERLAY._items) == 0  # pyright: ignore[reportPrivateUsage]

    with cache_use_scope():
        retain_cache_use(scoped_home)
        epoch_b = cache_use_epoch(scoped_home)
        assert epoch_b is not None and epoch_b is not epoch_a
        catalog_window(scoped_home, scoped_repo.slug, "all", limit=5)
        assert len(pull_catalog._WARM_OVERLAY._items) == 1  # pyright: ignore[reportPrivateUsage]
        # clear_pulls drops overlay entries for the cleared source.
        assert clear_pulls(scoped_home, scoped_repo.slug) > 0
        assert len(pull_catalog._WARM_OVERLAY._items) == 0  # pyright: ignore[reportPrivateUsage]


def test_warm_ram_overlay_enforces_lru_bound_and_purges_superseded_revisions(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Overlay stays bounded by ``_WARM_OVERLAY_MAX_ENTRIES`` and drops old revisions on advance."""
    monkeypatch.setattr(pull_catalog, "_WARM_OVERLAY_MAX_ENTRIES", 4)
    state = seed_catalog(
        repository, [head_item(n, f"b-{n}", f"Item {n}") for n in range(1, 20)], fetched_at=STAMP
    )
    clear_warm_overlay()
    for limit in range(1, 9):
        catalog_window(repository.home, repository.slug, "all", limit=limit)
    assert len(pull_catalog._WARM_OVERLAY._items) == 4  # pyright: ignore[reportPrivateUsage]

    # Advancing checkpoint.revision purges old revision entries for the same source on next cache fill.
    assert publish_page(repository, state, state, (_row(head_item(25, "b-25", "Item 25"))[0],))
    catalog_window(repository.home, repository.slug, "all", limit=1)
    assert len(pull_catalog._WARM_OVERLAY._items) == 1  # pyright: ignore[reportPrivateUsage]


# ── One-shot post-backfill VACUUM under maintenance DirLock ────────────────────


def test_post_backfill_vacuum_reclaims_bloat_once_per_epoch_without_blocking_readers(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Post-backfill VACUUM skips incomplete/small catalogs, shrinks bloated DB once, and keeps readers healthy."""
    monkeypatch.setattr(pull_catalog, "POST_BACKFILL_VACUUM_MIN_ROWS", 600)

    # Incomplete backfill above threshold does NOT vacuum.
    items_incomplete = [generated_item(n) for n in range(1, 651)]
    seed_catalog(repository, items_incomplete, complete=False, fetched_at=STAMP)
    assert vacuum_catalog_after_backfill(repository) is False
    assert read_catalog_vacuum(repository.home, repository.slug) is None

    # Complete backfill below threshold does NOT vacuum.
    clear_pulls(repository.home, repository.slug)
    seed_catalog(
        repository, [generated_item(n) for n in range(1, 201)], complete=True, fetched_at=STAMP
    )
    assert vacuum_catalog_after_backfill(repository) is False
    assert read_catalog_vacuum(repository.home, repository.slug) is None

    # Descending-insert complete backfill above threshold (1,500 rows) produces real B-tree bloat.
    clear_pulls(repository.home, repository.slug)
    row_count = 1500
    state = seed_catalog(
        repository,
        [
            generated_item(n) | {"title": f"Descending backfill PR {n} " + ("x" * 120)}
            for n in range(1, row_count + 1)
        ],
        complete=True,
        fetched_at=STAMP,
    )
    LOCAL_SQLITE_POOL.close_all()
    path = _catalog_path(repository)
    wal = Path(f"{path}-wal")

    # GET never triggers VACUUM and leaves disk byte-for-byte untouched.
    before_get = _fingerprint(repository.home)
    got_state, got_rows, _ = catalog_window(repository.home, repository.slug, "all", limit=10)
    assert got_state == state and len(got_rows) == 10
    assert read_catalog_vacuum(repository.home, repository.slug) is None
    assert _fingerprint(repository.home) == before_get

    size_before = path.stat().st_size + (wal.stat().st_size if wal.exists() else 0)

    # Run concurrent reader thread during VACUUM to confirm zero errors and zero lock drops.
    stop_readers = threading.Event()
    reader_errors: list[BaseException] = []
    reader_reads = 0

    def reader_loop() -> None:
        nonlocal reader_reads
        while not stop_readers.is_set():
            try:
                clear_warm_overlay()
                st, rows, _ = catalog_window(repository.home, repository.slug, "all", limit=10)
                assert st is not None and len(rows) == 10
                reader_reads += 1
            except BaseException as exc:
                reader_errors.append(exc)
                return

    reader_thread = threading.Thread(target=reader_loop, daemon=True)
    reader_thread.start()
    try:
        assert vacuum_catalog_after_backfill(repository) is True
    finally:
        stop_readers.set()
        reader_thread.join(timeout=15)
    assert reader_errors == []

    # Disk footprint shrank significantly, -wal truncated, repo_ops recorded epoch, revision unchanged!
    size_after = path.stat().st_size + (wal.stat().st_size if wal.exists() else 0)
    assert size_after < size_before * 0.80, f"expected VACUUM shrink: {size_before} -> {size_after}"
    assert not wal.exists() or wal.stat().st_size == 0

    recorded = read_catalog_vacuum(repository.home, repository.slug)
    assert recorded is not None and recorded.epoch == state.epoch and recorded.rows == row_count
    assert read_repo_op(repository.home, repository.slug, CATALOG_VACUUM_OP_KEY) is not None
    after_state = read_catalog(repository.home, repository.slug)
    assert after_state is not None and after_state.revision == state.revision
    _fts_integrity_check(path)

    # Second call for the same epoch is a no-op (never repeats VACUUM).
    assert vacuum_catalog_after_backfill(repository) is False

    # A new backfill epoch (e.g., reader change) vacuums once again for the new epoch.
    new_epoch_state = CatalogState(
        projection_version=CATALOG_PROJECTION,
        source=repository.source,
        repository_id=state.repository_id,
        reader="gh:second-reader",
        fetched_at="2026-10-06T12:00:00Z",
        count_at="2026-10-06T12:00:00Z",
        totals={"all": 650, "open": 650, "closed": 0},
        done={"all": False, "open": False, "closed": False},
    )
    current = after_state
    for page_start in range(650, 0, -100):
        page_rows = tuple(
            _row(generated_item(n))[0] for n in range(page_start, max(0, page_start - 100), -1)
        )
        is_last = page_start <= 100
        proposed = (
            new_epoch_state
            if current.epoch == state.epoch
            else current.model_copy(
                update={"done": {"all": is_last, "open": is_last, "closed": is_last}}
            )
        )
        assert publish_page(repository, current, proposed, page_rows)
        refreshed = read_catalog(repository.home, repository.slug)
        assert refreshed is not None
        current = refreshed
    assert current.epoch != state.epoch and current.done["all"]
    assert vacuum_catalog_after_backfill(repository) is True
    recorded2 = read_catalog_vacuum(repository.home, repository.slug)
    assert recorded2 is not None and recorded2.epoch == current.epoch and recorded2.rows == 650
    assert vacuum_catalog_after_backfill(repository) is False


def test_refresh_pull_list_triggers_post_backfill_vacuum_once_on_completion(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``refresh_pull_list`` runs one-shot VACUUM when backfill finishes and skips subsequent deltas."""
    monkeypatch.setattr(pull_catalog, "POST_BACKFILL_VACUUM_MIN_ROWS", 150)
    items = [generated_item(n) for n in range(1, 201)]
    rows_all = tuple(
        _row(item)[0] for item in sorted(items, key=lambda it: it["number"], reverse=True)
    )

    async def fake_account() -> str:
        return READER

    async def fake_read_page(
        repo: ListedRepository,
        name: str,
        cursor: str | None,
        *,
        login: str,
        updated: bool = False,
        backfill: bool = False,
    ) -> pull_list_refresh.CatalogPage:
        offset = 0 if cursor is None else int(cursor)
        page_rows = rows_all[offset : offset + 100]
        next_offset = offset + len(page_rows)
        done = next_offset >= len(rows_all)
        return pull_list_refresh.CatalogPage(
            repository_id="R_demo",
            rows=page_rows,
            totals={"all": len(rows_all), "open": len(rows_all), "closed": 0},
            cursor=None if done else str(next_offset),
            done=done,
            latest=STAMP,
            prefix_head=(STAMP, rows_all[0].number),
            truncated=False,
        )

    monkeypatch.setattr(pull_list_refresh, "active_account", fake_account)
    monkeypatch.setattr(pull_list_refresh, "_read_page", fake_read_page)

    vacuum_runs: list[bool] = []
    real_vacuum = pull_catalog.vacuum_catalog_after_backfill

    def spy_vacuum(repo: ListedRepository) -> bool:
        ran = real_vacuum(repo)
        vacuum_runs.append(ran)
        return ran

    monkeypatch.setattr(pull_catalog, "vacuum_catalog_after_backfill", spy_vacuum)

    first = asyncio.run(refresh_pull_list(repository, "all", target=200))
    assert first.done["all"] and first.cached["all"] == 200
    assert vacuum_runs == [True]
    recorded = read_catalog_vacuum(repository.home, repository.slug)
    assert recorded is not None and recorded.epoch == first.epoch

    # Subsequent manual delta refresh in the same epoch does NOT re-run VACUUM.
    second = asyncio.run(refresh_pull_list(repository, "all", retry=True))
    assert second.epoch == first.epoch
    assert vacuum_runs == [True, False]
