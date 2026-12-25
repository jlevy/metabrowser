"""Invariants for Model 3 :mod:`metabrowser.cache.provider_blobs` and WAL operational tables.

Covers:
- Model 3 CAS winner preservation against a superseded writer (no overwrite, no orphan);
- interrupted Step 1 orphan safety and bounded grace-period GC sweep via ``blobs/.trash/``;
- ABA ``utimensat`` dedup guard protecting resurrected hashes from concurrent GC and
  Step 2 ``blob_still_staged`` automatic Step 1 retry;
- zero-side-effect ``GET`` (``_fingerprint(home) == before``) and ``chmod 0500`` read-only
  reads of ``ProviderBlobStore``, ``pull_ops``, and ``repo_ops``, plus non-mutating
  missing/corrupt downgrade;
- decoupling of ``pull_ops``, ``repo_ops``, ``blob_meta``, and ``pull_status`` writes from
  ``checkpoint`` / ``checkpoint.revision``, plus monotonic ``version`` increments;
- ``v4 -> v5`` in-place upgrade preserving ``checkpoint``, ``pulls``, and ``pull_status``
  while sweeping superseded legacy flat/sidecar JSON files safely; and
- complete elimination of ``source_alias_lock`` from ``src/metabrowser/builtin_plugins/github/``.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import sqlite3
import stat
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from metabrowser.builtin_plugins.github.pull_catalog import (
    CATALOG_SCHEMA,
    catalog_blob_store,
    read_catalog,
    read_pull_op,
    read_pull_op_stamp,
    read_pull_status,
    read_repo_op,
    update_pull_op,
    update_repo_op,
    upgrade_catalog,
    write_pull_op,
    write_pull_status,
    write_repo_op,
)
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_status import PullStatus
from metabrowser.cache import provider_blobs
from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL
from metabrowser.cache.paths import (
    source_pulls_blobs,
    source_pulls_catalog,
    source_pulls_directory,
)
from metabrowser.cache.provider_blobs import (
    ORPHAN_GRACE_S,
    TMP_SUBDIR,
    TRASH_SUBDIR,
    BlobMeta,
    BlobTxResult,
    StagedBlob,
    blob_relative_path,
    carry_blobs,
    stat_blob_mtime_ns,
    unlink_unreferenced_blob_best_effort,
    upsert_blob_meta,
)
from metabrowser.home import ensure_private_directory
from tests.cache_home_fixture import (
    FixtureSource,
    _stage_and_publish_source,  # pyright: ignore[reportPrivateUsage]
    build_empty_home,
)
from tests.github_pull_fixture import (
    CANONICAL,
    generated_item,
    make_v4_catalog,
    seed_catalog,
)
from tests.provider_store_support import (
    leases_released,  # noqa: F401  # pyright: ignore[reportUnusedImport]
    snapshot,
)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="owner-only cache is POSIX-only")

SOURCE = FixtureSource("https", CANONICAL)


@pytest.fixture
def repository(tmp_path: Path) -> ListedRepository:
    home = tmp_path / "home"
    build_empty_home(home)
    _stage_and_publish_source(home, SOURCE, opened=False)
    return ListedRepository(home, SOURCE.slug, "octo", "demo")


def _fingerprint(root: Path) -> dict[str, tuple[int, int, int, bytes]]:
    """Capture every entry under *root*: mode, size, mtime_ns, and regular-file digest."""
    snapshot: dict[str, tuple[int, int, int, bytes]] = {}
    for entry in sorted(root.rglob("*")):
        rel = entry.relative_to(root).as_posix()
        info = os.lstat(entry)
        digest = hashlib.sha256(entry.read_bytes()).digest() if entry.is_file() else b""
        snapshot[rel] = (info.st_mode, info.st_size, info.st_mtime_ns, digest)
    return snapshot


def _blob_file(repository: ListedRepository, sha: str) -> Path:
    return repository.home / blob_relative_path(source_pulls_blobs(repository.slug), sha)


# ── Model 3 CAS winner preservation ────────────────────────────────────────────


def test_cas_winner_is_preserved_against_superseded_writer_without_orphans(
    repository: ListedRepository,
) -> None:
    """A superseded writer's failed CAS preserves the winner and unlinks its unused blob."""
    store = catalog_blob_store(repository.home, repository.slug, source_label=repository.source)
    v1_bytes = b'{"v": 1, "note": "initial"}'
    committed, meta1 = store.put(
        "test_kind",
        "7",
        v1_bytes,
        revision="rev-1",
        reader="gh:alice",
        observed_at="2026-09-17T12:00:00Z",
    )
    assert committed and meta1 is not None

    # Winner commits rev-2 first.
    v2_bytes = b'{"v": 2, "note": "winner"}'
    committed2, meta2 = store.put(
        "test_kind",
        "7",
        v2_bytes,
        revision="rev-2",
        reader="gh:alice",
        observed_at="2026-09-17T12:00:01Z",
        precondition=lambda _db, cur: cur is not None and cur.revision == "rev-1",
    )
    assert committed2 and meta2 is not None
    # Step 3 unlinked replaced v1 blob immediately.
    assert not _blob_file(repository, meta1.blob_sha256).exists()
    assert _blob_file(repository, meta2.blob_sha256).is_file()

    # Superseded writer expects rev-1 and must lose CAS, leaving rev-2 intact and no orphan.
    stale_bytes = b'{"v": 99, "note": "superseded"}'
    stale_sha = hashlib.sha256(stale_bytes).hexdigest()
    committed_stale, returned = store.put(
        "test_kind",
        "7",
        stale_bytes,
        revision="rev-stale",
        reader="gh:alice",
        observed_at="2026-09-17T12:00:02Z",
        precondition=lambda _db, cur: cur is not None and cur.revision == "rev-1",
    )
    assert not committed_stale
    assert returned == meta2
    assert not _blob_file(repository, stale_sha).exists()
    found = store.read_bytes("test_kind", "7", max_bytes=4096)
    assert found.status == "ok" and found.data == v2_bytes and found.meta == meta2


# ── Interrupted Step 1 orphan safety & grace-period GC ─────────────────────────


def test_interrupted_step1_orphan_safety_and_grace_period_gc(
    repository: ListedRepository,
) -> None:
    """Orphaned Step 1 blobs and stale .tmp files never break reads and sweep past grace."""
    store = catalog_blob_store(repository.home, repository.slug, source_label=repository.source)
    live_bytes = b'{"live": true}'
    committed, live_meta = store.put(
        "test_kind",
        "10",
        live_bytes,
        revision="rev-live",
        reader="gh:alice",
        observed_at="2026-09-17T12:00:00Z",
    )
    assert committed and live_meta is not None

    # Simulate an interrupted Step 1 (staged blob with no blob_meta row), a crashed .tmp file,
    # and a leftover entry already sitting in .trash/.
    orphan = store.stage(b'{"orphan": true}')
    orphan_path = _blob_file(repository, orphan.blob_sha256)
    assert orphan_path.is_file()

    blobs_dir = repository.home / source_pulls_blobs(repository.slug)
    tmp_file = blobs_dir / TMP_SUBDIR / "crashed.tmp"
    tmp_file.write_bytes(b"partial")
    tmp_file.chmod(0o600)

    trash_dir = blobs_dir / TRASH_SUBDIR
    trash_dir.mkdir(mode=0o700, exist_ok=True)
    leftover_trash = trash_dir / "earlier.json"
    leftover_trash.write_bytes(b"already-trashed")
    leftover_trash.chmod(0o600)

    # Reads are unaffected and missing pointer rows read as missing.
    assert store.read_bytes("test_kind", "10", max_bytes=4096).data == live_bytes
    assert store.read_bytes("test_kind", "999", max_bytes=4096).status == "missing"

    # Inside ORPHAN_GRACE_S, fresh orphans and .tmp files are spared, while .trash/ is cleared.
    now = time.time()
    swept_early = store.sweep_orphans(grace_s=ORPHAN_GRACE_S, now_s=now)
    assert swept_early == 1
    assert not leftover_trash.exists()
    assert orphan_path.is_file()
    assert tmp_file.is_file()
    assert _blob_file(repository, live_meta.blob_sha256).is_file()

    # Past ORPHAN_GRACE_S, both the orphan blob and stale .tmp file are swept, while live stays.
    swept_late = store.sweep_orphans(grace_s=ORPHAN_GRACE_S, now_s=now + ORPHAN_GRACE_S + 10.0)
    assert swept_late == 2
    assert not orphan_path.exists()
    assert not tmp_file.exists()
    assert _blob_file(repository, live_meta.blob_sha256).is_file()
    assert store.read_bytes("test_kind", "10", max_bytes=4096).data == live_bytes


def test_sweep_orphans_respects_max_unlinks_bound(repository: ListedRepository) -> None:
    """Each maintenance sweep unlinks at most *max_unlinks* entries."""
    store = catalog_blob_store(repository.home, repository.slug, source_label=repository.source)
    # Ensure catalog exists so referenced_blobs() succeeds.
    store.put(
        "test_kind",
        "1",
        b'{"keep": 1}',
        revision="r1",
        reader="gh:alice",
        observed_at="2026-09-17T12:00:00Z",
    )
    orphans = [store.stage(f'{{"orphan": {i}}}'.encode()) for i in range(5)]
    future = time.time() + ORPHAN_GRACE_S + 60.0
    assert store.sweep_orphans(grace_s=ORPHAN_GRACE_S, now_s=future, max_unlinks=2) == 2
    remaining = [o for o in orphans if _blob_file(repository, o.blob_sha256).exists()]
    assert len(remaining) == 3
    assert store.sweep_orphans(grace_s=ORPHAN_GRACE_S, now_s=future, max_unlinks=10) == 3
    assert not any(_blob_file(repository, o.blob_sha256).exists() for o in orphans)


# ── ABA utimensat dedup guard & concurrent GC retry ────────────────────────────


def test_aba_utimensat_dedup_guard_protects_resurrected_hash_from_gc_and_step3(
    repository: ListedRepository,
) -> None:
    """Resurrecting an aged unreferenced blob refreshes mtime so GC and Step 3 spare it."""
    store = catalog_blob_store(repository.home, repository.slug, source_label=repository.source)
    store.put(
        "test_kind",
        "1",
        b'{"seed": 1}',
        revision="r1",
        reader="gh:alice",
        observed_at="2026-09-17T12:00:00Z",
    )
    payload = b'{"resurrected": "same-digest"}'
    first = store.stage(payload)
    target = _blob_file(repository, first.blob_sha256)
    old_epoch = time.time() - ORPHAN_GRACE_S - 120.0
    os.utime(target, (old_epoch, old_epoch))
    aged_mtime_ns = stat_blob_mtime_ns(
        repository.home, source_pulls_blobs(repository.slug), first.blob_sha256
    )
    assert aged_mtime_ns is not None

    # Step 1 hits EEXIST, verifies SHA-256, and advances mtime via os.utime (utimensat).
    resurrected = store.stage(payload)
    assert not resurrected.created_new
    assert resurrected.blob_sha256 == first.blob_sha256
    assert resurrected.mtime_ns > aged_mtime_ns

    # A concurrent GC sweep sees the refreshed mtime and spares the resurrected blob.
    assert store.sweep_orphans(grace_s=ORPHAN_GRACE_S, now_s=time.time()) == 0
    assert target.is_file()

    # A concurrent Step 3 unlink holding the pre-resurrection mtime also spares it.
    unlinked = unlink_unreferenced_blob_best_effort(
        repository.home,
        source_pulls_blobs(repository.slug),
        first.blob_sha256,
        expected_mtime_ns=aged_mtime_ns,
        is_referenced=lambda _sha: False,
    )
    assert not unlinked
    assert target.is_file()


def test_commit_retries_step1_when_staged_blob_vanishes_before_step2(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If GC unlinks a staged blob between Step 1 and Step 2, commit re-stages and succeeds."""
    store = catalog_blob_store(repository.home, repository.slug, source_label=repository.source)
    payload = b'{"raced": "retry-stage"}'
    real_stage = provider_blobs.stage_blob
    stage_calls = 0

    def stage_then_vanish_once(home: Path, blobs_rel: str, data: bytes) -> StagedBlob:
        nonlocal stage_calls
        stage_calls += 1
        staged = real_stage(home, blobs_rel, data)
        if stage_calls == 1:
            # Simulate concurrent GC removing the staged file before BEGIN IMMEDIATE starts.
            (home / blob_relative_path(blobs_rel, staged.blob_sha256)).unlink()
        return staged

    monkeypatch.setattr(provider_blobs, "stage_blob", stage_then_vanish_once)

    def tx(db: sqlite3.Connection, staged: StagedBlob) -> BlobTxResult[BlobMeta]:
        meta = BlobMeta(
            kind="test_kind",
            entity_key="42",
            revision="rev-42",
            blob_sha256=staged.blob_sha256,
            byte_size=staged.byte_size,
            reader="gh:alice",
            observed_at="2026-09-17T12:00:00Z",
        )
        upsert_blob_meta(db, meta)
        return BlobTxResult(committed=True, value=meta)

    _, outcome = store.commit(payload, tx)
    assert stage_calls == 2
    assert outcome.committed and outcome.value is not None
    found = store.read_bytes("test_kind", "42", max_bytes=4096)
    assert found.status == "ok" and found.data == payload


# ── Zero-side-effect GET and chmod 0500 read-only reads ────────────────────────


def test_readonly_chmod_500_and_zero_side_effect_get_for_blobs_and_ops(
    repository: ListedRepository,
) -> None:
    """Cold RO reads of ProviderBlobStore, pull_ops, and repo_ops touch zero bytes on disk."""
    home, slug = repository.home, repository.slug
    store = catalog_blob_store(home, slug, source_label=repository.source)
    payload = b'{"hello": "readonly"}'
    committed, meta = store.put(
        "test_kind",
        "7",
        payload,
        revision="rev-ro",
        reader="gh:alice",
        observed_at="2026-09-17T12:00:00Z",
    )
    assert committed and meta is not None
    write_pull_op(home, slug, "record_refresh", 7, '{"outcome":"succeeded"}')
    write_repo_op(home, slug, "statuses_scan", '{"scanned":1}')

    # Close pooled handles to exercise cold RO reader admission.
    LOCAL_SQLITE_POOL.close_all()
    pulls_dir = home / source_pulls_directory(slug)
    blobs_dir = home / source_pulls_blobs(slug)
    blob_file = _blob_file(repository, meta.blob_sha256)
    bucket_dir = blob_file.parent
    catalog_file = home / source_pulls_catalog(slug)

    # Lock permissions down to read-only (0500 dirs, 0400 files).
    blob_file.chmod(0o400)
    catalog_file.chmod(0o400)
    bucket_dir.chmod(0o500)
    blobs_dir.chmod(0o500)
    pulls_dir.chmod(0o500)
    try:
        before = _fingerprint(home)
        found = store.read_bytes("test_kind", "7", max_bytes=4096)
        assert found.status == "ok" and found.data == payload and found.meta == meta
        assert store.read_meta("test_kind", "7") == meta
        assert store.read_metas("test_kind", ("7", "999")) == {"7": meta}
        pull_row = read_pull_op(home, slug, "record_refresh", 7)
        assert pull_row is not None and pull_row.body == '{"outcome":"succeeded"}'
        assert read_pull_op_stamp(home, slug, "record_refresh", 7) == (
            pull_row.version,
            pull_row.updated_at,
        )
        repo_row = read_repo_op(home, slug, "statuses_scan")
        assert repo_row is not None and repo_row.body == '{"scanned":1}'
        assert store.read_bytes("test_kind", "missing", max_bytes=4096).status == "missing"
        assert _fingerprint(home) == before
    finally:
        pulls_dir.chmod(0o700)
        blobs_dir.chmod(0o700)
        bucket_dir.chmod(0o700)
        catalog_file.chmod(0o600)
        blob_file.chmod(0o600)


def test_corrupt_or_missing_blob_downgrades_cleanly_with_zero_disk_mutations(
    repository: ListedRepository,
) -> None:
    """A corrupted digest or missing blob downgrades cleanly without mutating the cache."""
    home, slug = repository.home, repository.slug
    store = catalog_blob_store(home, slug, source_label=repository.source)
    payload = b'{"integrity": "checked"}'
    committed, meta = store.put(
        "test_kind",
        "8",
        payload,
        revision="rev-8",
        reader="gh:alice",
        observed_at="2026-09-17T12:00:00Z",
    )
    assert committed and meta is not None
    blob_file = _blob_file(repository, meta.blob_sha256)

    # Bit-flip one byte keeping the same length -> SHA-256 mismatch -> unreadable, zero writes.
    LOCAL_SQLITE_POOL.close_all()
    blob_file.write_bytes(b'{"integrity": "CHECKED"}')
    blob_file.chmod(0o600)
    before_corrupt = _fingerprint(home)
    corrupt_read = store.read_bytes("test_kind", "8", max_bytes=4096)
    assert corrupt_read.status == "unreadable"
    assert _fingerprint(home) == before_corrupt

    # Missing blob file beside live blob_meta row -> clean missing, zero writes.
    blob_file.unlink()
    before_missing = _fingerprint(home)
    missing_read = store.read_bytes("test_kind", "8", max_bytes=4096)
    assert missing_read.status == "missing"
    assert _fingerprint(home) == before_missing


# ── Operational writes decoupled from checkpoint.revision ──────────────────────


def _sample_status(number: int, head: str) -> PullStatus:
    return PullStatus.model_validate(
        {
            "number": number,
            "head": head,
            "base_ref": "main",
            "observed_at": "2026-09-17T12:00:00Z",
            "observed_by": "read",
            "conflicts": "mergeable",
            "merge_state": "clean",
            "checks": {
                "state": "none",
                "counts": {"pass": 0, "fail": 0, "pending": 0, "skipping": 0, "cancel": 0},
                "listed_at": None,
            },
        }
    )


def test_ops_and_blob_writes_never_touch_checkpoint_revision_and_increment_version(
    repository: ListedRepository,
) -> None:
    """pull_ops, repo_ops, blob_meta, and pull_status writes leave checkpoint untouched."""
    home, slug = repository.home, repository.slug
    seed_catalog(repository, [generated_item(7)])
    catalog_path = home / source_pulls_catalog(slug)
    before_state = read_catalog(home, slug)
    assert before_state is not None
    with contextlib.closing(sqlite3.connect(catalog_path)) as db:
        (before_checkpoint_json,) = db.execute("SELECT value FROM checkpoint WHERE id=1").fetchone()

    # Exercise pull_ops monotonic version.
    r1 = write_pull_op(home, slug, "record_refresh", 7, '{"step":1}')
    r2 = write_pull_op(home, slug, "record_refresh", 7, '{"step":2}')
    r3, _ = update_pull_op(
        home,
        slug,
        "record_refresh",
        7,
        lambda _db, cur: ('{"step":3}', cur.version if cur else 0),
    )
    assert (r1.version, r2.version, r3.version if r3 else 0) == (1, 2, 3)

    # Exercise repo_ops monotonic version.
    o1 = write_repo_op(home, slug, "cores_refresh", '{"step":1}')
    o2, _ = update_repo_op(
        home,
        slug,
        "cores_refresh",
        lambda _db, cur: ('{"step":2}', cur.version if cur else 0),
    )
    assert (o1.version, o2.version if o2 else 0) == (1, 2)

    # Exercise blob_meta write.
    store = catalog_blob_store(home, slug, source_label=repository.source)
    committed, _ = store.put(
        "pull_record",
        "7",
        b'{"dummy": true}',
        revision="rev-x",
        reader="gh:octo-reader",
        observed_at="2026-09-17T12:00:00Z",
    )
    assert committed

    # Exercise pull_status write.
    status = _sample_status(7, "a" * 40)
    assert write_pull_status(repository, status)

    # Checkpoint row and revision must be byte-for-byte unchanged.
    after_state = read_catalog(home, slug)
    assert after_state == before_state
    assert after_state is not None and after_state.revision == before_state.revision
    with contextlib.closing(sqlite3.connect(catalog_path)) as db:
        (after_checkpoint_json,) = db.execute("SELECT value FROM checkpoint WHERE id=1").fetchone()
    assert after_checkpoint_json == before_checkpoint_json


# ── v4 -> v5 in-place upgrade and legacy JSON sweep ────────────────────────────


def test_v4_to_v5_upgrade_preserves_rows_and_sweeps_legacy_flat_json_safely(
    repository: ListedRepository,
) -> None:
    """In-place v4 -> v5 upgrade keeps checkpoint/pulls/pull_status and sweeps old JSONs."""
    home, slug = repository.home, repository.slug
    seed_catalog(repository, [generated_item(n) for n in (7, 8, 9)])
    status = _sample_status(7, "b" * 40)
    assert write_pull_status(repository, status)
    before_state = read_catalog(home, slug)
    assert before_state is not None

    make_v4_catalog(repository)
    catalog_path = home / source_pulls_catalog(slug)
    with contextlib.closing(sqlite3.connect(catalog_path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (4,)

    # Seed superseded legacy flat/sidecar JSON files, plus a symlink and live blobs/ entry.
    pulls_dir = home / source_pulls_directory(slug)
    legacy_names = (
        "7.json",
        "7.refresh.json",
        "7.refresh-timing.json",
        "7.files.json",
        "7.files.refresh.json",
        "7.checks.json",
        "7.status.refresh.json",
        "7.checks.probe.json",
        "7.snapshots.json",
        "7.core.json",
        "7.timeline.json",
        "stack-1.snapshots.json",
        "stacks.json",
        "labels.json",
        "cores.refresh.json",
        "statuses.scan.json",
        "catalog.refresh-timing.json",
        "list-all.refresh.json",
    )
    for name in legacy_names:
        path = pulls_dir / name
        path.write_text('{"legacy": true}', encoding="utf-8")
        path.chmod(0o600)

    unrelated_symlink = pulls_dir / "8.json"
    unrelated_symlink.symlink_to("do-not-follow")
    blobs_dir = home / source_pulls_blobs(slug)
    blobs_dir.mkdir(mode=0o700, exist_ok=True)
    kept_blob = blobs_dir / "keep.marker"
    kept_blob.write_text("keep", encoding="utf-8")
    kept_blob.chmod(0o600)

    assert upgrade_catalog(repository) is True

    with contextlib.closing(sqlite3.connect(catalog_path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (CATALOG_SCHEMA,)
        assert db.execute("SELECT COUNT(*) FROM pulls").fetchone() == (3,)
        tables = {
            row[0]
            for row in db.execute("SELECT name FROM sqlite_schema WHERE type='table'").fetchall()
        }
        assert {"checkpoint", "pulls", "pull_status", "pull_ops", "repo_ops", "blob_meta"} <= tables

    assert read_catalog(home, slug) == before_state
    kept_status = read_pull_status(home, slug, 7)
    assert kept_status is not None and kept_status.head == status.head

    # Every legacy regular JSON file was swept; catalog, blobs/, and symlink stayed intact.
    for name in legacy_names:
        assert not (pulls_dir / name).exists(), f"legacy file was not swept: {name}"
    assert unrelated_symlink.is_symlink()
    assert kept_blob.is_file()
    assert catalog_path.is_file()

    # Schema-5 operational tables work immediately on the upgraded catalog.
    row = write_pull_op(home, slug, "record_refresh", 7, '{"outcome":"succeeded"}')
    assert row.version == 1


# ── Focused invariant: zero source_alias_lock in GitHub plugin ─────────────────


def test_github_plugin_has_zero_source_alias_lock_references() -> None:
    """The GitHub plugin holds no source_alias_lock; writes serialize through SQLite WAL.

    Core Git-cache locks (cache/locks.py, acquire.py, layout.py) remain intact.
    """
    repo_root = Path(__file__).resolve().parents[1]
    github_dir = repo_root / "src" / "metabrowser" / "builtin_plugins" / "github"
    offenders: list[str] = []
    for py_file in sorted(github_dir.rglob("*.py")):
        text = py_file.read_text(encoding="utf-8")
        if "source_alias_lock" in text:
            offenders.append(py_file.relative_to(repo_root).as_posix())
    assert offenders == [], f"Unexpected source_alias_lock references in GitHub plugin: {offenders}"

    # Verify core Git-cache source_alias_lock remains intact.
    for core_rel in (
        "src/metabrowser/cache/locks.py",
        "src/metabrowser/cache/acquire.py",
    ):
        assert "source_alias_lock" in (repo_root / core_rel).read_text(encoding="utf-8")


# ── Blobs carried from another blob directory ──────────────────────────────────

_FROM = "earlier/blobs"
_INTO = "mine/blobs"


@pytest.fixture
def home(tmp_path: Path) -> Path:
    made = tmp_path / "home"
    build_empty_home(made)
    ensure_private_directory(made, _FROM)
    return made


def _keep(home: Path, data: bytes, *, relative: str = _FROM) -> tuple[str, int]:
    """Leave *data* in the blob directory *relative* as its store keeps it. Name and size."""

    digest = hashlib.sha256(data).hexdigest()
    ensure_private_directory(home, f"{relative}/{digest[:2]}")
    fd = os.open(
        home / blob_relative_path(relative, digest), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600
    )
    try:
        os.write(fd, data)
    finally:
        os.close(fd)
    return digest, len(data)


def _in_another_bucket(home: Path, digest: str) -> tuple[bytes, str, int]:
    """A blob kept in a bucket other than *digest*'s, so what befalls one spares the other."""

    for attempt in range(64):
        data = b'{"kept": %d}' % attempt
        if hashlib.sha256(data).hexdigest()[:2] != digest[:2]:
            return data, *_keep(home, data)
    raise AssertionError("no blob in another bucket")


def _temporary(home: Path) -> list[str]:
    staging = home / _INTO / TMP_SUBDIR
    return sorted(entry.name for entry in staging.iterdir()) if staging.exists() else []


@pytest.mark.usefixtures("leases_released")
def test_carried_blobs_are_whole_private_copies_and_their_source_is_only_read(home: Path) -> None:
    """Each blob arrives under its name with its bytes, this directory's own file."""

    kept: dict[str, bytes] = {}
    for n in range(48):
        data = b'{"n": %d}' % n
        kept[_keep(home, data)[0]] = data
    assert len({name[:2] for name in kept}) < len(kept), "two of them share a bucket"
    before = snapshot(home / _FROM)

    arrived = carry_blobs(home, _FROM, _INTO, [(name, len(data)) for name, data in kept.items()])

    assert arrived == set(kept)
    for name, data in kept.items():
        copy = home / blob_relative_path(_INTO, name)
        status = copy.stat()
        assert copy.read_bytes() == data
        assert (stat.S_IMODE(status.st_mode), status.st_nlink) == (0o600, 1)
        assert status.st_ino != (home / blob_relative_path(_FROM, name)).stat().st_ino
    assert snapshot(home / _FROM) == before
    assert _temporary(home) == []


def _missing(home: Path, blob: Path, data: bytes) -> None:
    blob.unlink()


def _cut_short(home: Path, blob: Path, data: bytes) -> None:
    blob.write_bytes(data[:-1])


def _other_bytes(home: Path, blob: Path, data: bytes) -> None:
    blob.write_bytes(bytes(reversed(data)))


def _a_link(home: Path, blob: Path, data: bytes) -> None:
    elsewhere = home / "elsewhere.json"
    os.rename(blob, elsewhere)
    blob.symlink_to(elsewhere)


def _two_names(home: Path, blob: Path, data: bytes) -> None:
    os.link(blob, home / "second-name.json")


def _others_read_it(home: Path, blob: Path, data: bytes) -> None:
    blob.chmod(0o644)


def _others_read_its_directory(home: Path, blob: Path, data: bytes) -> None:
    blob.parent.chmod(0o755)


def _a_directory(home: Path, blob: Path, data: bytes) -> None:
    blob.unlink()
    blob.mkdir(mode=0o700)


_NOT_WHAT_IT_NAMES = [
    _missing,
    _cut_short,
    _other_bytes,
    _a_link,
    _two_names,
    _others_read_it,
    _others_read_its_directory,
    _a_directory,
]


@pytest.mark.parametrize(
    "spoil", _NOT_WHAT_IT_NAMES, ids=lambda spoil: spoil.__name__.strip("_").replace("_", " ")
)
@pytest.mark.usefixtures("leases_released")
def test_a_blob_that_is_not_what_its_name_says_is_left_out_and_left_as_it_is(
    home: Path, spoil: Callable[[Path, Path, bytes], None]
) -> None:
    """Only bytes that are the named digest, in a file nobody else could write, are carried.

    And the directory they are read from is not put right: no mode is tightened there,
    nothing is removed, and nothing is opened for writing.
    """

    data = b'{"wanted": true}'
    name, size = _keep(home, data)
    _, good, good_size = _in_another_bucket(home, name)
    spoil(home, home / blob_relative_path(_FROM, name), data)
    before = snapshot(home / _FROM)

    arrived = carry_blobs(home, _FROM, _INTO, [(name, size), (good, good_size)])

    assert arrived == {good}
    assert not os.path.lexists(home / blob_relative_path(_INTO, name))
    assert snapshot(home / _FROM) == before
    assert _temporary(home) == []


@pytest.mark.usefixtures("leases_released")
def test_a_blob_already_there_counts_only_with_the_bytes_it_names(home: Path) -> None:
    """A copy a crashed carry left is found again; a file of other bytes is not a copy."""

    whole, half = b'{"whole": 1}', b'{"half": 1}'
    whole_name, whole_size = _keep(home, whole)
    half_name, half_size = _keep(home, half)
    for name, data in ((whole_name, whole), (half_name, half[:-3] + b"???")):
        ensure_private_directory(home, f"{_INTO}/{name[:2]}")
        fd = os.open(home / blob_relative_path(_INTO, name), os.O_WRONLY | os.O_CREAT, 0o600)
        try:
            os.write(fd, data)
        finally:
            os.close(fd)
    there = (home / blob_relative_path(_INTO, whole_name)).stat().st_ino

    arrived = carry_blobs(home, _FROM, _INTO, [(whole_name, whole_size), (half_name, half_size)])

    assert arrived == {whole_name}
    assert (home / blob_relative_path(_INTO, whole_name)).stat().st_ino == there
    assert (home / blob_relative_path(_INTO, whole_name)).read_bytes() == whole
    # The file of other bytes is gone, and a second carry brings the blob it stood for.
    assert not (home / blob_relative_path(_INTO, half_name)).exists()
    assert carry_blobs(home, _FROM, _INTO, [(half_name, half_size)]) == {half_name}
    assert (home / blob_relative_path(_INTO, half_name)).read_bytes() == half


@pytest.mark.usefixtures("leases_released")
def test_a_carry_of_nothing_creates_nothing(home: Path) -> None:
    """No blob directory is made for a store with no payload to bring, or none it can name."""

    name, _ = _keep(home, b'{"kept": 1}')
    not_names: list[tuple[str, int]] = [
        (name, -1),
        (name[:-1], 11),
        (name.upper(), 11),
        (f"../{name}", 11),
        ("", 0),
    ]
    assert carry_blobs(home, _FROM, _INTO, []) == set()
    assert carry_blobs(home, _FROM, _INTO, not_names) == set()
    assert not (home / "mine").exists()
