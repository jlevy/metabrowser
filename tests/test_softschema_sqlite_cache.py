"""Tests for SoftSchema's normalized SQLite cache, LOCAL_SQLITE_POOL parity, progress, and teardown."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import sqlite3
import stat
import threading
import time
import warnings
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from softschema import collection
from softschema.models import SchemaMetadata, SchemaProfile
from starlette.applications import Starlette
from starlette.testclient import TestClient

from metabrowser import server
from metabrowser.builtin_plugins.softschema import indexer, pinned_index, pinned_reader
from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL
from metabrowser.home import PrivateStorageError, ensure_private_directory
from metabrowser.plugin_loader.static_assets import build_plugin_routes
from metabrowser.storage_lease import cache_use_scope
from tests.loop_gate import held_until


def _write_schema(
    directory: Path,
    name: str,
    props: dict[str, Any],
    *,
    required: list[str] | None = None,
    contract: str | None = None,
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.schema.json"
    doc = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": {"id": {"type": "string"}, **props},
        "required": required if required is not None else ["id", *props],
        "x-softschema": {"contract": contract or f"test.cache:{name}/v1"},
    }
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def _write_record(
    root: Path,
    folder: str,
    name: str,
    key: str,
    values: dict[str, Any],
    *,
    schema_ref: str | None = None,
    contract: str | None = None,
) -> Path:
    directory = root / folder if folder else root
    directory.mkdir(parents=True, exist_ok=True)
    meta: dict[str, Any] = {
        "contract": contract or f"test.cache:{name}/v1",
        "envelope": "data",
        "status": "enforced",
    }
    if schema_ref is None:
        depth = len(Path(folder).parts) if folder else 0
        meta["schema"] = f"{'../' * depth}_schemas/{name}.schema.json"
    elif schema_ref:
        meta["schema"] = schema_ref
    path = directory / f"{key}.json"
    path.write_text(
        json.dumps({"softschema": meta, "data": {"id": f"{name}:{key}", **values}}),
        encoding="utf-8",
    )
    return path


def _make_synthetic_scan(
    count: int,
    *,
    payload_chars: int = 3600,
    reader_identity: str = "local-v3:/synthetic:default",
) -> collection.CollectionScan:
    schema_doc: dict[str, Any] = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": {"id": {"type": "string"}, "blob": {"type": "string"}},
        "required": ["id", "blob"],
        "x-softschema": {"contract": "test.scale:Item/v1"},
    }
    schema_path = "_schemas/Item.schema.json"
    schema_digest = "deadbeef" * 8
    schema_obj = collection.CollectionSchema(
        schema_path, schema_digest, "test.scale:Item/v1", schema_doc
    )
    schema_text = json.dumps(schema_doc)
    meta = SchemaMetadata.model_validate(
        {"contract": "test.scale:Item/v1", "schema": "../_schemas/Item.schema.json"}
    )
    filler = "a" * payload_chars
    records: list[collection.CollectionRecord] = []
    scanned_files: dict[str, Any] = {
        schema_path: collection._ScannedFile(
            stamp="1:1:200:1:1", schema=schema_obj, schema_text=schema_text
        )
    }
    known_stamps: dict[str, str] = {schema_path: "1:1:200:1:1"}
    for i in range(count):
        rel = f"items/r{i:05d}.json"
        stamp = f"1:{i + 10}:{payload_chars + 128}:100:100"
        rec = collection.CollectionRecord(
            path=rel,
            profile=SchemaProfile.pure_yaml,
            state="valid",
            metadata=meta,
            values={"id": f"item-{i:05d}", "blob": f"{i:05d}-{filler}"},
            host={},
            body="",
            schema=schema_path,
            errors=(),
            repairs=(),
            envelope=None,
            execution="completed",
        )
        records.append(rec)
        scanned_files[rel] = collection._ScannedFile(stamp=stamp, record=rec)
        known_stamps[rel] = stamp

    rec_tuple = tuple(records)
    return collection.CollectionScan(
        records=rec_tuple,
        schemas=(schema_obj,),
        problems=(),
        complete=True,
        added=(),
        changed=(),
        removed=(),
        _version=4,
        _scope=(reader_identity, False, None, 50_000, 1024 * 1024, 64 * 1024 * 1024),
        _files=scanned_files,
        _known_stamps=known_stamps,
        _bound_records=rec_tuple,
    )


def _private_db(tmp_path: Path, name: str = "cache.sqlite") -> tuple[Path, Path]:
    home = tmp_path / "cache-home"
    ensure_private_directory(home, "plugins/softschema")
    return home, home / "plugins" / "softschema" / name


# ── 1. Normalized persistence past the former 16 MiB single-cell cliff ────────


def test_large_collection_persists_past_former_16mib_single_cell_cap(tmp_path: Path) -> None:
    """A 5,000-record collection (>18 MiB serialized) persists and reloads cleanly in v4 tables."""
    _, db_path = _private_db(tmp_path, "large.sqlite")
    scan = _make_synthetic_scan(5_000, payload_chars=3_600)
    # Verify this collection genuinely exceeds the retired 16 MiB single-cell limit.
    approx_bytes = 5_000 * 3_600
    assert approx_bytes > 16 * 1024 * 1024

    with cache_use_scope():
        gen = indexer._compute_generation(scan)
        indexer.CollectionIndex._save(
            db_path,
            scan,
            gen,
            reader_identity="local-v3:/synthetic:default",
            ignore_id="default",
        )
        loaded = indexer.CollectionIndex._load(
            db_path,
            expected_reader_identity="local-v3:/synthetic:default",
            expected_ignore_id="default",
        )
        assert loaded is not None
        assert loaded.generation == gen
        assert loaded.snapshot.complete is True
        assert len(loaded.snapshot.records) == 5_000
        assert len(loaded.snapshot.schemas) == 1
        assert len(loaded.snapshot._known_stamps) == 5_001
        assert loaded.snapshot.records[0].values == scan.records[0].values
        assert loaded.snapshot.records[-1].values == scan.records[-1].values

    # Inspect raw SQLite schema and ensure no `snapshot` table exists and user_version == 1.
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        assert conn.execute("PRAGMA main.user_version").fetchone() == (
            indexer.SOFTSCHEMA_CACHE_SCHEMA_VERSION,
        )
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM main.sqlite_schema WHERE type = 'table'")
        }
        assert "snapshot" not in tables
        assert {"meta", "files", "schemas", "records", "problems"} <= tables
        assert conn.execute("SELECT COUNT(*) FROM records").fetchone() == (5_000,)
        # Initial bulk build flushes WAL via passive_checkpoint rather than an unnecessary VACUUM.
        assert conn.execute("SELECT vacuumed_gen FROM meta WHERE id = 1").fetchone() == (None,)
        # No SQL triggers exist anywhere in the schema.
        assert conn.execute(
            "SELECT COUNT(*) FROM main.sqlite_schema WHERE type = 'trigger'"
        ).fetchone() == (0,)


# ── 2. Per-file incremental edit & warm no-op after restart ───────────────────


def test_single_file_edit_updates_only_changed_row_and_skips_untouched_parses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Warm startup re-reads zero untouched files, and a 1-file edit writes only that file's row."""
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_dir))
    col = tmp_path / "col"
    _write_schema(col / "_schemas", "Item", {"name": {"type": "string"}})
    for i in range(15):
        _write_record(col, "items", "Item", f"item_{i:02d}", {"name": f"Item {i}"})

    server._set_root_dir(col)
    with cache_use_scope():
        idx1 = indexer.index_for(col, col)
        v1 = idx1.request(wait=10.0)
        assert v1.snapshot is not None
        assert v1.cache_available is True
        assert len(v1.snapshot.records) == 15
        db_path = idx1._database("default")
        assert db_path is not None and db_path.exists()

    # Simulate process restart by resetting all in-memory indexes.
    indexer._reset()

    read_paths: list[str] = []
    orig_read = indexer._LocalReader.read_file

    def spy_read(
        self: indexer._LocalReader, file: collection.CollectionFile, *, max_bytes: int
    ) -> bytes | None:
        read_paths.append(file.path)
        return orig_read(self, file, max_bytes=max_bytes)

    monkeypatch.setattr(indexer._LocalReader, "read_file", spy_read)

    # Warm restart with zero changes: zero files read from disk!
    with cache_use_scope():
        idx2 = indexer.index_for(col, col)
        v2 = idx2.request(wait=10.0)
        assert v2.snapshot is not None
        assert v2.generation == v1.generation
        assert read_paths == []

    # Now edit ONLY item_03.json and simulate another restart!
    indexer._reset()
    _write_record(col, "items", "Item", "item_03", {"name": "Item 3 Updated"})

    save_stats: list[indexer._SaveStats] = []
    orig_save = indexer.CollectionIndex._save

    def spy_save(*args: Any, **kwargs: Any) -> indexer._SaveStats:
        stats = orig_save(*args, **kwargs)
        save_stats.append(stats)
        return stats

    monkeypatch.setattr(indexer.CollectionIndex, "_save", staticmethod(spy_save))

    with cache_use_scope():
        idx3 = indexer.index_for(col, col)
        v3 = idx3.request(wait=10.0)
        assert v3.snapshot is not None
        assert v3.generation != v1.generation
        # ONLY the single edited file was read from disk!
        assert read_paths == ["items/item_03.json"]
        # ONLY 1 row in `files` + 1 row in `records` were written!
        assert len(save_stats) == 1
        assert save_stats[0].rows_written == 2
        assert save_stats[0].rows_deleted == 0
        updated = v3.records_by_path["items/item_03.json"]
        assert updated.values is not None and updated.values["name"] == "Item 3 Updated"


# ── 3. Schema edit revalidates ONLY bound + fallback-unbound records ──────────


def test_schema_edit_revalidates_only_bound_and_fallback_records(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Editing one schema re-reads only that schema and revalidates only its contract's records."""
    import softschema.validate as ss_validate

    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_dir))
    col = tmp_path / "col"
    _write_schema(col / "_schemas", "Person", {"name": {"type": "string"}})
    _write_schema(col / "_schemas", "Order", {"total": {"type": "integer"}})
    for i in range(4):
        _write_record(col, "people", "Person", f"p{i}", {"name": f"Person {i}"})
    # One fallback-unbound Person record (no explicit `schema` ref -> binds by unique contract).
    _write_record(col, "people", "Person", "p_fallback", {"name": "Fallback Person"}, schema_ref="")
    for i in range(4):
        _write_record(col, "orders", "Order", f"o{i}", {"total": i * 10})

    server._set_root_dir(col)
    with cache_use_scope():
        v1 = indexer.index_for(col, col).request(wait=10.0)
        assert v1.snapshot is not None
        assert all(rec.state == "valid" for rec in v1.snapshot.records)

    indexer._reset()

    # Edit Person.schema.json to require a new `age: integer` field; leave Order untouched.
    _write_schema(
        col / "_schemas",
        "Person",
        {"name": {"type": "string"}, "age": {"type": "integer"}},
        required=["id", "name", "age"],
    )

    read_paths: list[str] = []
    orig_read = indexer._LocalReader.read_file

    def spy_read(
        self: indexer._LocalReader, file: collection.CollectionFile, *, max_bytes: int
    ) -> bytes | None:
        read_paths.append(file.path)
        return orig_read(self, file, max_bytes=max_bytes)

    validated_schemas: list[str] = []
    orig_validate = ss_validate.validate_structural_text

    def spy_validate(values: Any, text: str, source: Path, **kwargs: Any) -> Any:
        validated_schemas.append(source.as_posix())
        return orig_validate(values, text, source, **kwargs)

    save_stats: list[indexer._SaveStats] = []
    orig_save = indexer.CollectionIndex._save

    def spy_save(*args: Any, **kwargs: Any) -> indexer._SaveStats:
        stats = orig_save(*args, **kwargs)
        save_stats.append(stats)
        return stats

    monkeypatch.setattr(indexer._LocalReader, "read_file", spy_read)
    monkeypatch.setattr(collection, "validate_structural_text", spy_validate)
    monkeypatch.setattr(indexer.CollectionIndex, "_save", staticmethod(spy_save))

    with cache_use_scope():
        v2 = indexer.index_for(col, col).request(wait=10.0)
        assert v2.snapshot is not None
        assert v2.generation != v1.generation

    # ONLY the edited schema file was read from disk!
    assert read_paths == ["_schemas/Person.schema.json"]
    # ONLY the 5 Person records (4 explicit + 1 fallback) were revalidated; ZERO Order records!
    assert validated_schemas == ["_schemas/Person.schema.json"] * 5
    for i in range(4):
        assert v2.records_by_path[f"people/p{i}.json"].state == "invalid"
        assert v2.records_by_path[f"orders/o{i}.json"].state == "valid"
    assert v2.records_by_path["people/p_fallback.json"].state == "invalid"
    # SQLite diff updated only Person schema (1) + Person files (1 schema + 5 records) + Person records (5) = 12 rows!
    assert len(save_stats) == 1
    assert save_stats[0].rows_written == 12
    assert save_stats[0].rows_deleted == 0


# ── 4. Externalized Markdown bodies (`body_external = 1`) ────────────────────


def test_oversized_markdown_body_externalized_in_sqlite_and_read_on_demand(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Bodies > SOFTSCHEMA_BODY_INLINE_MAX_BYTES store empty in SQLite and read from disk on record()."""
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_dir))
    col = tmp_path / "col"
    _write_schema(col / "_schemas", "Essay", {"title": {"type": "string"}})
    docs = col / "docs"
    docs.mkdir(parents=True)

    large_marker = "UNIQUE-EXTERNAL-PROSE-END-MARKER"
    large_body = "# Large Essay\n\n" + ("Paragraph of authoritative Markdown prose.\n" * 2000)
    large_body += f"\n{large_marker}\n"
    assert len(large_body.encode("utf-8")) > indexer.SOFTSCHEMA_BODY_INLINE_MAX_BYTES

    small_body = "# Small Note\n\nInline body under 64 KiB.\n"
    assert len(small_body.encode("utf-8")) < indexer.SOFTSCHEMA_BODY_INLINE_MAX_BYTES

    large_md = docs / "large.md"
    large_md.write_text(
        "---\n"
        "softschema:\n"
        "  contract: test.cache:Essay/v1\n"
        "  schema: ../_schemas/Essay.schema.json\n"
        "  envelope: essay\n"
        "essay:\n"
        "  id: essay-large\n"
        "  title: Large Essay\n"
        "---\n" + large_body,
        encoding="utf-8",
    )
    small_md = docs / "small.md"
    small_md.write_text(
        "---\n"
        "softschema:\n"
        "  contract: test.cache:Essay/v1\n"
        "  schema: ../_schemas/Essay.schema.json\n"
        "  envelope: essay\n"
        "essay:\n"
        "  id: essay-small\n"
        "  title: Small Note\n"
        "---\n" + small_body,
        encoding="utf-8",
    )

    server._set_root_dir(col)
    plugins = [p for p in server._LOADED_PLUGINS if p.name in ("table", "softschema")]
    with cache_use_scope():
        idx = indexer.index_for(col, col)
        v1 = idx.request(wait=10.0)
        assert v1.snapshot is not None
        assert "docs/large.md" in v1.external_body_paths
        assert "docs/small.md" not in v1.external_body_paths
        db_path = idx._database("default")
        assert db_path is not None

    # Verify SQLite stores empty body_text + body_external = 1 for large.md, inline for small.md.
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        large_row = conn.execute(
            "SELECT body_text, body_external FROM records WHERE path = 'docs/large.md'"
        ).fetchone()
        small_row = conn.execute(
            "SELECT body_text, body_external FROM records WHERE path = 'docs/small.md'"
        ).fetchone()
        assert large_row == ("", 1)
        assert small_row is not None and small_row[1] == 0 and "Inline body" in small_row[0]

    # Restart (`indexer._reset()`) so the snapshot reloads from SQLite, then inspect via HTTP API.
    indexer._reset()
    with TestClient(Starlette(routes=build_plugin_routes(plugins))) as client:
        base = {"path": "docs", "table": "test.cache:Essay/v1", "wait": "1"}
        rows = client.get("/api/plugin/table/rows", params=base).json()["rows"]
        large_key = next(r["key"] for r in rows if r["cells"]["id"] == "essay-large")
        small_key = next(r["key"] for r in rows if r["cells"]["id"] == "essay-small")

        large_rec = client.get("/api/plugin/table/record", params={**base, "key": large_key}).json()
        assert large_rec["body_markdown"] is not None
        assert "# Large Essay" in large_rec["body_markdown"]
        assert large_marker in large_rec["body_markdown"]
        assert "softschema:" not in large_rec["body_markdown"]

        small_rec = client.get("/api/plugin/table/record", params={**base, "key": small_key}).json()
        assert small_rec["body_markdown"] is not None
        assert "Inline body" in small_rec["body_markdown"]

        # `/describe` reports `has_body: True` for externalized records too.
        desc = client.get(
            "/api/plugin/softschema/describe",
            params={"path": "docs", "table": "test.cache:Essay/v1", "record": large_key},
        ).json()
        assert desc["record"]["has_body"] is True
        single_desc = client.get(
            "/api/plugin/softschema/describe", params={"path": "docs/large.md"}
        ).json()
        assert single_desc["has_body"] is True

        # Editing an unrelated file preserves `body_external = 1` on untouched large.md.
        small_md.write_text(
            small_md.read_text(encoding="utf-8").replace("Small Note", "Small Note v2"),
            encoding="utf-8",
        )
        monkeypatch.setattr(indexer, "_REFRESH_SECONDS", 0)
        assert (
            client.get(
                "/api/plugin/softschema/collection", params={"path": "docs", "wait": "1"}
            ).status_code
            == 200
        )
        with contextlib.closing(sqlite3.connect(db_path)) as conn:
            assert conn.execute(
                "SELECT body_text, body_external FROM records WHERE path = 'docs/large.md'"
            ).fetchone() == ("", 1)

        # Graceful fallback if the source file disappears on disk before record() reads it.
        large_md.unlink()
        missing_rec = client.get(
            "/api/plugin/table/record", params={**base, "key": large_key}
        ).json()
        assert missing_rec.get("body_markdown") is None


# ── 5. Schema admission, trigger refusal, & atomic DirLock recovery ───────────


@pytest.mark.parametrize(
    "tamper_kind",
    ["trigger", "user_version_future", "user_version_zero", "extra_table", "legacy_snapshot"],
)
def test_tampered_schema_or_trigger_refused_and_replaced_under_dirlock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    tamper_kind: str,
) -> None:
    """Tampered sqlite_schema, triggers, or user_version mismatch are refused and atomically replaced."""
    _, db_path = _private_db(tmp_path, f"tamper-{tamper_kind}.sqlite")
    scan = _make_synthetic_scan(5, payload_chars=64)
    gen1 = indexer._compute_generation(scan)

    with cache_use_scope():
        indexer.CollectionIndex._save(db_path, scan, gen1)

    # Tamper the database offline before the next load/save.
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        if tamper_kind == "trigger":
            conn.execute("CREATE TABLE pwned(n INTEGER)")
            conn.execute(
                "CREATE TRIGGER evil AFTER INSERT ON meta BEGIN INSERT INTO pwned VALUES (1); END"
            )
            conn.commit()
        elif tamper_kind == "user_version_future":
            conn.execute("PRAGMA user_version = 99")
            conn.commit()
        elif tamper_kind == "user_version_zero":
            conn.execute("PRAGMA user_version = 0")
            conn.commit()
        elif tamper_kind == "extra_table":
            conn.execute("CREATE TABLE sneaky(x TEXT)")
            conn.commit()
        elif tamper_kind == "legacy_snapshot":
            for tbl in ("meta", "files", "schemas", "records", "problems"):
                conn.execute(f"DROP TABLE {tbl}")
            conn.execute(
                "CREATE TABLE snapshot (id INTEGER PRIMARY KEY, contents TEXT, generation TEXT)"
            )
            conn.execute("INSERT INTO snapshot VALUES (1, '{}', 'legacy')")
            conn.commit()

    replace_calls: list[str] = []
    orig_replace = LOCAL_SQLITE_POOL.replace_database

    def spy_replace(h: Path, rel: str, build_bytes: Any, **kwargs: Any) -> None:
        replace_calls.append(rel)
        orig_replace(h, rel, build_bytes, **kwargs)

    monkeypatch.setattr(LOCAL_SQLITE_POOL, "replace_database", spy_replace)

    with cache_use_scope():
        # Read-only `_load()` MUST refuse the tampered DB without executing triggers or writing.
        assert indexer.CollectionIndex._load(db_path) is None
        assert replace_calls == []

        # `_save()` MUST detect the tampered DB, replace it atomically via `replace_database`, and succeed!
        indexer.CollectionIndex._save(db_path, scan, "gen-recovered")
        assert replace_calls == [f"plugins/softschema/tamper-{tamper_kind}.sqlite"]

        loaded = indexer.CollectionIndex._load(db_path)
        assert loaded is not None
        assert loaded.generation == "gen-recovered"
        assert len(loaded.snapshot.records) == 5

    # Verify the recovered DB has zero triggers and exact expected schema.
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        assert conn.execute("PRAGMA main.user_version").fetchone() == (
            indexer.SOFTSCHEMA_CACHE_SCHEMA_VERSION,
        )
        assert conn.execute(
            "SELECT COUNT(*) FROM main.sqlite_schema WHERE type = 'trigger'"
        ).fetchone() == (0,)
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM main.sqlite_schema WHERE type = 'table'")
        }
        assert "pwned" not in tables
        assert "sneaky" not in tables
        assert "snapshot" not in tables


# ── 6. Corrupt DB bytes recovery (without disabling cache for the session) ────


@pytest.mark.parametrize("damage_kind", ["garbage", "empty", "corrupt_btree"])
def test_corrupt_db_recovers_atomically_and_keeps_cache_available(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    damage_kind: str,
) -> None:
    """Corrupt/empty/non-SQLite files recover via replace_database and keep cache_available=True."""
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_dir))
    col = tmp_path / "col"
    _write_schema(col / "_schemas", "Item", {"name": {"type": "string"}})
    for i in range(6):
        _write_record(col, "items", "Item", f"i{i}", {"name": f"Item {i}"})

    server._set_root_dir(col)
    with cache_use_scope():
        idx = indexer.index_for(col, col)
        v1 = idx.request(wait=10.0)
        assert v1.cache_available is True
        db_path = idx._database("default")
        assert db_path is not None and db_path.exists()

    indexer._reset()

    if damage_kind == "garbage":
        db_path.write_bytes(b"NOT A SQLITE FILE AT ALL " * 20)
        db_path.chmod(0o600)
    elif damage_kind == "empty":
        db_path.write_bytes(b"")
        db_path.chmod(0o600)
    else:
        # Keep the 100-byte SQLite header intact and corrupt data pages past page 1.
        raw = bytearray(db_path.read_bytes())
        assert len(raw) >= 8192
        for pos in range(4096, len(raw)):
            raw[pos] = 0xFF
        db_path.write_bytes(bytes(raw))
        db_path.chmod(0o600)

    with cache_use_scope():
        idx2 = indexer.index_for(col, col)
        v2 = idx2.request(wait=10.0)
        assert v2.snapshot is not None
        assert len(v2.snapshot.records) == 6
        # Disk cache MUST remain enabled after recovery!
        assert v2.cache_available is True

        loaded = indexer.CollectionIndex._load(db_path)
        assert loaded is not None
        assert len(loaded.snapshot.records) == 6


def test_private_storage_violation_never_calls_replace_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Shared/symlinked cache files raise PrivateStorageError without calling replace_database."""
    _, db_path = _private_db(tmp_path, "shared.sqlite")
    scan = _make_synthetic_scan(2, payload_chars=32)

    with cache_use_scope():
        indexer.CollectionIndex._save(db_path, scan, "gen-1")

    db_path.chmod(0o644)
    replaced = False
    orig_replace = LOCAL_SQLITE_POOL.replace_database

    def spy_replace(*args: Any, **kwargs: Any) -> None:
        nonlocal replaced
        replaced = True
        orig_replace(*args, **kwargs)

    monkeypatch.setattr(LOCAL_SQLITE_POOL, "replace_database", spy_replace)
    try:
        with cache_use_scope(), pytest.raises(PrivateStorageError):
            indexer.CollectionIndex._save(db_path, scan, "gen-2")
        assert replaced is False
        assert stat.S_IMODE(db_path.stat().st_mode) == 0o644
    finally:
        db_path.chmod(0o600)


# ── 7. `passive_checkpoint`, bounded `VACUUM`, and `sqlite_stat1` acceptance ──


def test_vacuum_and_passive_checkpoint_hygiene_and_stat1_tolerance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Initial bulk builds checkpoint without VACUUM; deletion churn triggers bounded VACUUM once."""
    _, db_path = _private_db(tmp_path, "hygiene.sqlite")
    monkeypatch.setattr(indexer, "SOFTSCHEMA_VACUUM_DELETE_MIN_ROWS", 5)
    monkeypatch.setattr(indexer, "SOFTSCHEMA_PASSIVE_CHECKPOINT_MIN_WRITES", 4)

    vacuum_calls: list[str] = []
    checkpoint_calls: list[str] = []
    orig_vacuum = LOCAL_SQLITE_POOL.vacuum
    orig_ckpt = LOCAL_SQLITE_POOL.passive_checkpoint

    def spy_vacuum(*args: Any, **kwargs: Any) -> bool:
        ran = orig_vacuum(*args, **kwargs)
        if ran:
            vacuum_calls.append("vacuum")
        return ran

    def spy_ckpt(*args: Any, **kwargs: Any) -> tuple[int, int, int]:
        checkpoint_calls.append("ckpt")
        return orig_ckpt(*args, **kwargs)

    monkeypatch.setattr(LOCAL_SQLITE_POOL, "vacuum", spy_vacuum)
    monkeypatch.setattr(LOCAL_SQLITE_POOL, "passive_checkpoint", spy_ckpt)

    scan12 = _make_synthetic_scan(12, payload_chars=64)
    scan13 = _make_synthetic_scan(13, payload_chars=64)
    scan4 = _make_synthetic_scan(4, payload_chars=64)

    with cache_use_scope():
        # 1. Initial bulk build (0 freelist pages) -> runs passive_checkpoint, skips VACUUM.
        indexer.CollectionIndex._save(db_path, scan12, "gen-bulk")
        assert vacuum_calls == []
        assert len(checkpoint_calls) == 1

        # 2. Routine 1-row save -> skips VACUUM and skips checkpoint.
        indexer.CollectionIndex._save(db_path, scan13, "gen-plus1")
        assert vacuum_calls == []
        assert len(checkpoint_calls) == 1

        # 3. Medium write (4+ rows added, below delete-vacuum threshold) -> passive_checkpoint runs!
        scan17 = _make_synthetic_scan(17, payload_chars=64)
        indexer.CollectionIndex._save(db_path, scan17, "gen-plus4")
        assert vacuum_calls == []
        assert len(checkpoint_calls) == 2

        # 4. Significant deletion churn (13 rows deleted >= 5) -> runs VACUUM once!
        indexer.CollectionIndex._save(db_path, scan4, "gen-shrink")
        assert len(vacuum_calls) == 1

    # 5. Simulate `PRAGMA optimize` creating `sqlite_stat1`; reload & save MUST accept it!
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        conn.execute("ANALYZE")
        conn.commit()
        assert (
            conn.execute("SELECT 1 FROM main.sqlite_schema WHERE name = 'sqlite_stat1'").fetchone()
            is not None
        )

    with cache_use_scope():
        loaded = indexer.CollectionIndex._load(db_path)
        assert loaded is not None
        assert loaded.generation == "gen-shrink"
        indexer.CollectionIndex._save(db_path, scan4, "gen-after-stat1")


def test_schema_deletion_problems_roundtrip_and_oversized_cell_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Deleting a cached schema transitions records to unbound, problems round-trip, and >256 KiB cells stay bounded."""
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_dir))
    col = tmp_path / "col"
    schema_path = _write_schema(col / "_schemas", "Note", {"title": {"type": "string"}})
    _write_record(col, "notes", "Note", "n1", {"title": "First"})
    _write_record(col, "notes", "Note", "n2", {"title": "Second"})

    server._set_root_dir(col)
    with cache_use_scope():
        v1 = indexer.index_for(col, col).request(wait=10.0)
        assert v1.snapshot is not None
        assert all(rec.state == "valid" for rec in v1.snapshot.records)

    # Restart and delete the schema file: cached records must re-bind to `unbound` with `schema=None`!
    indexer._reset()
    schema_path.unlink()
    with cache_use_scope():
        v2 = indexer.index_for(col, col).request(wait=10.0)
        assert v2.snapshot is not None
        assert all(rec.state == "unbound" and rec.schema is None for rec in v2.snapshot.records)

    # Oversized non-body cell (> SOFTSCHEMA_CELL_MAX_BYTES) + problems round-trip cleanly.
    _, db_path = _private_db(tmp_path, "oversized-cell.sqlite")
    base_scan = _make_synthetic_scan(3, payload_chars=64)
    huge_meta = SchemaMetadata.model_validate({"contract": "test.scale:Item/v1"})
    huge_rec = collection.CollectionRecord(
        path="items/huge.json",
        profile=SchemaProfile.pure_yaml,
        state="unbound",
        metadata=huge_meta,
        values={"id": "huge", "giant": "z" * (indexer.SOFTSCHEMA_CELL_MAX_BYTES + 4096)},
        host={},
        body="",
        schema=None,
        errors=(),
        repairs=(),
        envelope=None,
        execution="not_run",
    )
    with_huge = collection.CollectionScan(
        records=(*base_scan.records, huge_rec),
        schemas=base_scan.schemas,
        problems=({"path": "broken.yaml", "code": "file_unreadable"},),
        complete=True,
        added=(),
        changed=(),
        removed=(),
        _version=4,
        _scope=base_scan._scope,
        _files={
            **base_scan._files,
            "items/huge.json": collection._ScannedFile(stamp="1:99:300000:1:1", record=huge_rec),
        },
        _known_stamps={**base_scan._known_stamps, "items/huge.json": "1:99:300000:1:1"},
        _bound_records=(*base_scan.records, huge_rec),
    )
    with cache_use_scope():
        indexer.CollectionIndex._save(db_path, with_huge, "gen-huge")
        loaded = indexer.CollectionIndex._load(db_path)
        assert loaded is not None
        # The 3 normal records persist; the >256 KiB cell is skipped, `complete` becomes False,
        # and the partial snapshot gets a distinct persisted generation.
        assert len(loaded.snapshot.records) == 3
        assert loaded.snapshot.complete is False
        assert loaded.generation != "gen-huge"
        assert loaded.snapshot.problems == ({"path": "broken.yaml", "code": "file_unreadable"},)


# ── 8. Cold scan progress (`mb-odgs`), lock hygiene (`mb-33l2`), & pinned (`mb-sysg`)


def test_local_cold_scan_reports_discovering_indexing_and_ready_phases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Local cold scans expose phase, paths_checked, records_processed, and files_total."""
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_dir))
    col = tmp_path / "col"
    _write_schema(col / "_schemas", "Item", {"name": {"type": "string"}})
    for i in range(4):
        _write_record(col, "items", "Item", f"i{i}", {"name": f"Item {i}"})

    in_discovery = threading.Event()
    resume_discovery = threading.Event()
    in_indexing = threading.Event()
    resume_indexing = threading.Event()

    orig_list = indexer._LocalReader.list_files
    orig_read = indexer._LocalReader.read_file
    read_hits = 0

    def staged_list(
        self: indexer._LocalReader, *, max_entries: int
    ) -> collection.CollectionListing:
        if self.focus_prefix:
            return orig_list(self, max_entries=max_entries)
        # Walk a bit so `paths_checked > 0`, then pause BEFORE `on_listed` transitions phase.
        self.on_check()
        in_discovery.set()
        assert resume_discovery.wait(10), "test did not release discovery"
        return orig_list(self, max_entries=max_entries)

    def staged_read(
        self: indexer._LocalReader, file: collection.CollectionFile, *, max_bytes: int
    ) -> bytes | None:
        nonlocal read_hits
        data = orig_read(self, file, max_bytes=max_bytes)
        if not self.focus_prefix:
            read_hits += 1
            if read_hits == 2:
                in_indexing.set()
                assert resume_indexing.wait(10), "test did not release indexing"
        return data

    monkeypatch.setattr(indexer._LocalReader, "list_files", staged_list)
    monkeypatch.setattr(indexer._LocalReader, "read_file", staged_read)

    server._set_root_dir(col)
    plugins = [p for p in server._LOADED_PLUGINS if p.name == "softschema"]
    route = "/api/plugin/softschema/collection"
    with TestClient(Starlette(routes=build_plugin_routes(plugins))) as client:
        try:
            client.get(route, params={"path": ""})
            assert in_discovery.wait(10), "did not reach discovery pause"
            disc = client.get(route, params={"path": ""}).json()
            assert disc["state"] == "indexing"
            assert disc["phase"] == "discovering"
            assert disc["paths_checked"] > 0
            assert disc["files_total"] == 0
            assert disc["records_processed"] == 0

            resume_discovery.set()
            assert in_indexing.wait(10), "did not reach indexing pause"
            idx_prog = client.get(route, params={"path": ""}).json()
            assert idx_prog["state"] == "indexing"
            assert idx_prog["phase"] == "indexing"
            assert idx_prog["files_total"] == 5  # 1 schema + 4 records
            assert 2 <= idx_prog["records_processed"] <= 5
        finally:
            resume_discovery.set()
            resume_indexing.set()

        ready = client.get(route, params={"path": "", "wait": "1"}).json()
        assert ready["state"] == "ready"
        assert ready["phase"] == "ready"
        assert ready["files_total"] == 5
        assert ready["records_processed"] == 5


def test_collection_index_stop_is_never_called_under_module_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`index_for` eviction and `_reset` always invoke `CollectionIndex.stop()` outside `_LOCK`."""
    lock_states: list[bool] = []
    orig_stop = indexer.CollectionIndex.stop

    def spy_stop(self: indexer.CollectionIndex) -> None:
        lock_states.append(indexer._LOCK.locked())
        orig_stop(self)

    monkeypatch.setattr(indexer.CollectionIndex, "stop", spy_stop)
    monkeypatch.setattr(indexer, "INDEX_LIMIT", 2)

    roots = [tmp_path / f"r{i}" for i in range(4)]
    for root in roots:
        root.mkdir()

    indexer._reset()
    lock_states.clear()

    for root in roots:
        indexer.index_for(root, tmp_path)
    # 2 evictions happened while inserting 4 roots with INDEX_LIMIT = 2.
    assert len(lock_states) == 2
    assert all(held is False for held in lock_states)

    indexer._reset()
    # 2 remaining indexes stopped on `_reset()`.
    assert len(lock_states) == 4
    assert all(held is False for held in lock_states)


def test_pinned_scan_progress_and_closed_scope_teardown_hardening(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Pinned scans report live progress, cancel cleanly on scope close, and skip closed-scope retries."""
    from tests.git_pin_harness import fast_import_store, pinned_client

    schema = (
        b'{"type":"object","properties":{"id":{"type":"string"}},"required":["id"],'
        b'"x-softschema":{"contract":"example:Item/v1"}}'
    )
    files: dict[bytes, bytes] = {b"_schemas/item.schema.json": schema}
    for i in range(4):
        files[f"items/i{i}.yaml".encode()] = (
            f"softschema:\n  contract: example:Item/v1\n  schema: ../_schemas/item.schema.json\nid: i{i}\n".encode()
        )
    store, commit = fast_import_store(tmp_path, files)

    in_read = threading.Event()
    resume_read = threading.Event()
    orig_read = pinned_reader._PinnedReader.read_file
    hits = 0

    def slow_read(
        self: pinned_reader._PinnedReader, file: collection.CollectionFile, *, max_bytes: int
    ) -> bytes | None:
        nonlocal hits
        data = orig_read(self, file, max_bytes=max_bytes)
        hits += 1
        if hits == 2:
            in_read.set()
            resume_read.wait(10)
        return data

    monkeypatch.setattr(pinned_reader._PinnedReader, "read_file", slow_read)

    async def run() -> None:
        async with pinned_client(store, commit) as (client, _subject):
            url = "/api/plugin/softschema/collection"
            try:
                started = await client.get(url, params={"path": ""})
                assert started.status_code == 200
                await held_until(in_read, 10)
                prog = (await client.get(url, params={"path": ""})).json()
                assert prog["state"] == "indexing"
                assert prog["phase"] == "indexing"
                assert prog["paths_checked"] > 0
                assert prog["files_total"] == 5
                assert prog["records_processed"] >= 2
            finally:
                resume_read.set()

            done = (await client.get(url, params={"path": "", "wait": "1"})).json()
            assert done["state"] == "ready"
            assert done["phase"] == "ready"
            assert done["files_total"] == 5
            assert done["records_processed"] == 5

    asyncio.run(run())


def test_pinned_teardown_suppresses_closed_loop_and_prevents_unawaited_coroutine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`_cancel_state_tasks`, closed-scope `open_pinned`, and `_PinnedReader._wait` stay clean on teardown."""
    from metabrowser.git.process import repository_store_target
    from metabrowser.git.tree_source import git_revision_subject
    from metabrowser.source import SourceLease, SourceSession
    from tests.git_pin_harness import fast_import_store

    # 1. Cross-thread `_cancel_state_tasks` suppresses RuntimeError when loop rejects call_soon_threadsafe.
    loop = asyncio.new_event_loop()
    try:

        class _ClosingLoopProxy:
            def is_closed(self) -> bool:
                return False

            def is_running(self) -> bool:
                return True

            def call_soon_threadsafe(self, *_args: object) -> None:
                raise RuntimeError("Event loop is closed")

        fake_state = pinned_index._State(loop=_ClosingLoopProxy())  # type: ignore[arg-type]
        pinned_index._cancel_state_tasks(fake_state)
    finally:
        loop.close()

    # 2. `_PinnedReader._wait` exits promptly when stopped and produces zero unawaited coroutine warnings.
    store, commit = fast_import_store(
        tmp_path,
        {
            b"_schemas/item.schema.json": b'{"x-softschema":{"contract":"example:Item/v1"}}',
            b"items/i0.yaml": b"softschema: example:Item/v1\nid: i0\n",
        },
    )

    async def check_wait_and_scope() -> None:
        subject = await git_revision_subject(
            target=repository_store_target(git_dir=store),
            commit_oid=commit,
            store_identity="fixture",
        )
        session = SourceSession(subject, 1, SourceLease(1))
        try:
            from metabrowser.directory_content import resolve_content_directory

            root = await resolve_content_directory("", session=session)
            assert root is not None
            reader = pinned_reader._PinnedReader(root)
            reader.stopped.set()

            async def never_run() -> int:
                return 42

            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always", RuntimeWarning)
                t0 = time.monotonic()
                with pytest.raises(asyncio.CancelledError):
                    reader._wait(never_run())
                assert time.monotonic() - t0 < 0.5
            unawaited = [w for w in caught if "was never awaited" in str(w.message)]
            assert unawaited == []

            # 3. `open_pinned` does NOT retry or respawn a task when its scope has closed!
            scan_starts = 0

            async def cancelling_scan(
                _f: Any, _r: Any, **_kwargs: Any
            ) -> indexer.CollectionVersion:
                nonlocal scan_starts
                scan_starts += 1
                await asyncio.sleep(0)
                raise asyncio.CancelledError

            monkeypatch.setattr(pinned_index, "_scan", cancelling_scan)
            with cache_use_scope() as scope:
                # Close the scope before `open_pinned` handles the cancelled task.
                scope.closed = True
                result = await pinned_index.open_pinned(root, wait=True)
                assert result.version.indexing is True
                assert scan_starts == 1
                # Scope cleanup removes scopes/refresh/progress entries cleanly.
                pinned_index._on_scope_close(scope, ())
                assert pinned_index._state is not None
                assert not any(sc is scope for sc in pinned_index._state.scope_scopes.values())
        finally:
            session.close()
            await subject.aclose()

    asyncio.run(check_wait_and_scope())


# ── 9. Round-1 review regressions (warm repair, resilience, security, perf) ──


def test_warm_reload_schema_edit_preserves_scalar_conform_repair(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Warm SQLite reload followed by schema edit runs `_conform_text` identically to cold scan."""
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_dir))
    col = tmp_path / "col"
    _write_schema(col / "_schemas", "Ticket", {"code": {"type": "integer"}})
    (col / "tickets").mkdir(parents=True)
    (col / "tickets" / "t1.md").write_text(
        "---\n"
        "softschema:\n"
        "  contract: test.cache:Ticket/v1\n"
        "  schema: ../_schemas/Ticket.schema.json\n"
        "  envelope: ticket\n"
        "ticket:\n"
        "  id: t1\n"
        "  code: 1234\n"
        "---\nBody prose.\n",
        encoding="utf-8",
    )

    server._set_root_dir(col)
    with cache_use_scope():
        v1 = indexer.index_for(col, col).request(wait=10.0)
        assert v1.records_by_path["tickets/t1.md"].state == "valid"

    # Restart from SQLite cache, then edit schema so `code` changes from integer -> string.
    indexer._reset()
    _write_schema(col / "_schemas", "Ticket", {"code": {"type": "string"}})
    with cache_use_scope():
        v_warm = indexer.index_for(col, col).request(wait=10.0)
        warm_rec = v_warm.records_by_path["tickets/t1.md"]

    # Compare against a fresh cold scan with no cache.
    indexer._reset()
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "cache-cold"))
    with cache_use_scope():
        v_cold = indexer.index_for(col, col).request(wait=10.0)
        cold_rec = v_cold.records_by_path["tickets/t1.md"]

    assert cold_rec.state == "repaired"
    assert warm_rec.state == cold_rec.state
    assert warm_rec.errors == cold_rec.errors == ()
    assert warm_rec.repairs == cold_rec.repairs
    assert warm_rec.values == cold_rec.values


def test_refresh_falls_back_to_ram_on_persistent_value_error_and_maintenance_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Persistent post-replace ValueError in `_save()` and maintenance ValueError stay ready."""
    from metabrowser.cache.local_sqlite import NotSqliteDatabaseError

    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_dir))
    col = tmp_path / "col"
    _write_schema(col / "_schemas", "Item", {"name": {"type": "string"}})
    _write_record(col, "items", "Item", "i1", {"name": "One"})

    server._set_root_dir(col)

    # 1. Persistent NotSqliteDatabaseError across both write_transaction attempts degrades to RAM.
    def always_not_sqlite(*_args: Any, **_kwargs: Any) -> Any:
        raise NotSqliteDatabaseError("external overwrite during retry")

    monkeypatch.setattr(LOCAL_SQLITE_POOL, "write_transaction", always_not_sqlite)
    with cache_use_scope():
        v1 = indexer.index_for(col, col).request(wait=10.0)
        assert v1.failed is False
        assert v1.phase == "ready"
        assert v1.cache_available is False
        assert v1.snapshot is not None and len(v1.snapshot.records) == 1

    # 2. NotSqliteDatabaseError during post-commit passive_checkpoint is suppressed cleanly.
    indexer._reset()
    monkeypatch.undo()
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "cache2"))
    monkeypatch.setattr(indexer, "SOFTSCHEMA_PASSIVE_CHECKPOINT_MIN_WRITES", 1)

    def broken_checkpoint(*_args: Any, **_kwargs: Any) -> Any:
        raise NotSqliteDatabaseError("clobbered before checkpoint")

    monkeypatch.setattr(LOCAL_SQLITE_POOL, "passive_checkpoint", broken_checkpoint)
    with cache_use_scope():
        v2 = indexer.index_for(col, col).request(wait=10.0)
        assert v2.failed is False
        assert v2.phase == "ready"
        assert v2.cache_available is True
        assert v2.snapshot is not None and len(v2.snapshot.records) == 1


def test_warm_idle_noop_skips_save_and_single_edit_encodes_only_dirty_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Idle warm polls run zero `_save()` calls; 1-file edit encodes only the changed record."""
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_dir))
    monkeypatch.setattr(indexer, "_REFRESH_SECONDS", 0.0)
    col = tmp_path / "col"
    _write_schema(col / "_schemas", "Item", {"name": {"type": "string"}})
    for i in range(12):
        _write_record(col, "items", "Item", f"i{i:02d}", {"name": f"Item {i}"})

    save_calls = 0
    orig_save = indexer.CollectionIndex._save

    def spy_save(*args: Any, **kwargs: Any) -> indexer._SaveStats:
        nonlocal save_calls
        save_calls += 1
        return orig_save(*args, **kwargs)

    encoded_paths: list[str] = []
    orig_encode = indexer._encode_record

    def spy_encode(
        rec: collection.CollectionRecord, *, is_external: bool
    ) -> indexer._EncodedRecord:
        encoded_paths.append(rec.path)
        return orig_encode(rec, is_external=is_external)

    monkeypatch.setattr(indexer.CollectionIndex, "_save", staticmethod(spy_save))
    monkeypatch.setattr(indexer, "_encode_record", spy_encode)

    server._set_root_dir(col)
    with cache_use_scope():
        idx = indexer.index_for(col, col)
        v1 = idx.request(wait=10.0)
        assert v1.cache_available is True
        assert save_calls == 1
        # Cold build encodes each of the 12 records ONCE (not twice across gen + save).
        assert len(encoded_paths) == 12

        # Three consecutive idle polls with no disk changes run ZERO saves and ZERO encodes.
        encoded_paths.clear()
        for _ in range(3):
            v_idle = idx.request(wait=10.0)
            assert v_idle.generation == v1.generation
        assert save_calls == 1
        assert encoded_paths == []

        # Editing ONE record runs 1 save and encodes ONLY that 1 changed record!
        _write_record(col, "items", "Item", "i05", {"name": "Item 5 Edited"})
        v2 = idx.request(wait=10.0)
        assert v2.generation != v1.generation
        assert save_calls == 2
        assert encoded_paths == ["items/i05.json"]


def test_stop_racing_refresh_neither_leaks_pool_connection_nor_publishes_ready(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Calling `stop()` while `_refresh()` is about to save leaks no connection and stays stopped."""
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_dir))
    col = tmp_path / "col"
    _write_schema(col / "_schemas", "Item", {"name": {"type": "string"}})
    _write_record(col, "items", "Item", "i1", {"name": "One"})

    before_save = threading.Event()
    release_save = threading.Event()
    orig_compute = indexer._compute_generation_and_encoded

    def gated_compute(*args: Any, **kwargs: Any) -> Any:
        result = orig_compute(*args, **kwargs)
        before_save.set()
        assert release_save.wait(10), "test did not release gated compute"
        return result

    monkeypatch.setattr(indexer, "_compute_generation_and_encoded", gated_compute)

    server._set_root_dir(col)
    with cache_use_scope():
        idx = indexer.index_for(col, col)
        db_path = idx._database("default")
        assert db_path is not None
        idx.request(wait=None)
        try:
            assert before_save.wait(10), "refresh did not reach pre-save gate"
            idx.stop()
        finally:
            release_save.set()
        # Wait for the worker thread to finish exiting its gated call.
        indexer.COLLECTION_WORKER.submit(lambda: None).result(timeout=10)
        home, relative = indexer._database_location(db_path)
        slot = LOCAL_SQLITE_POOL._lookup_slot(home, relative)
        assert slot is None or not slot.has_pooled_connection()
        assert idx._database_path is None
        assert idx._view.snapshot is None
        assert idx._view.generation == "indexing"


def test_meta_complete_flip_refreshes_unbound_errors_and_oversized_schema_updates_digest(
    tmp_path: Path,
) -> None:
    """Flipping `meta.complete` updates unbound errors; oversized schema digest updates bound records."""
    _, db_path = _private_db(tmp_path, "diff-edge.sqlite")
    meta = SchemaMetadata.model_validate({"contract": "test.edge:Item/v1"})
    unbound_incomplete = collection.CollectionRecord(
        path="items/u1.json",
        profile=SchemaProfile.pure_yaml,
        state="unbound",
        metadata=meta,
        values={"id": "u1"},
        host={},
        body="",
        schema=None,
        errors=({"kind": "schema_discovery_incomplete"},),
        repairs=(),
        envelope=None,
        execution="not_run",
    )
    unbound_complete = collection.CollectionRecord(
        path="items/u1.json",
        profile=SchemaProfile.pure_yaml,
        state="unbound",
        metadata=meta,
        values={"id": "u1"},
        host={},
        body="",
        schema=None,
        errors=({"kind": "schema_unbound"},),
        repairs=(),
        envelope=None,
        execution="not_run",
    )
    scope = ("local-v3:/edge:default", False, None, 50_000, 1024 * 1024, 64 * 1024 * 1024)
    scan_inc = collection.CollectionScan(
        records=(unbound_incomplete,),
        schemas=(),
        problems=(),
        complete=False,
        added=(),
        changed=(),
        removed=(),
        _version=4,
        _scope=scope,
        _files={"items/u1.json": collection._ScannedFile("1:1:10:1:1", record=unbound_incomplete)},
        _known_stamps={"items/u1.json": "1:1:10:1:1"},
        _bound_records=(unbound_incomplete,),
    )
    scan_done = collection.CollectionScan(
        records=(unbound_complete,),
        schemas=(),
        problems=(),
        complete=True,
        added=(),
        changed=(),
        removed=(),
        _version=4,
        _scope=scope,
        _files={"items/u1.json": collection._ScannedFile("1:1:10:1:1", record=unbound_complete)},
        _known_stamps={"items/u1.json": "1:1:10:1:1"},
        _bound_records=(unbound_complete,),
    )

    with cache_use_scope():
        indexer.CollectionIndex._save(db_path, scan_inc, "gen-inc")
        indexer.CollectionIndex._save(db_path, scan_done, "gen-done")
        loaded = indexer.CollectionIndex._load(db_path)
        assert loaded is not None
        assert loaded.snapshot.complete is True
        assert loaded.snapshot.records[0].errors == ({"kind": "schema_unbound"},)

    # Oversized >256 KiB schema edit updates bound record errors_json via schema_digests.
    _, db_big = _private_db(tmp_path, "big-schema.sqlite")
    huge_desc = "x" * (indexer.SOFTSCHEMA_CELL_MAX_BYTES + 2048)
    s_v1 = collection.CollectionSchema(
        "_schemas/Big.schema.json",
        "digest-v1",
        "test.edge:Big/v1",
        {"type": "object", "description": huge_desc, "required": ["id", "foo"]},
    )
    s_v2 = collection.CollectionSchema(
        "_schemas/Big.schema.json",
        "digest-v2",
        "test.edge:Big/v1",
        {"type": "object", "description": huge_desc, "required": ["id", "bar"]},
    )
    big_meta = SchemaMetadata.model_validate(
        {"contract": "test.edge:Big/v1", "schema": "../_schemas/Big.schema.json"}
    )
    rec_v1 = collection.CollectionRecord(
        path="items/b1.json",
        profile=SchemaProfile.pure_yaml,
        state="invalid",
        metadata=big_meta,
        values={"id": "b1"},
        host={},
        body="",
        schema="_schemas/Big.schema.json",
        errors=({"message": "required property 'foo' is missing"},),
        repairs=(),
        envelope=None,
        execution="completed",
    )
    rec_v2 = collection.CollectionRecord(
        path="items/b1.json",
        profile=SchemaProfile.pure_yaml,
        state="invalid",
        metadata=big_meta,
        values={"id": "b1"},
        host={},
        body="",
        schema="_schemas/Big.schema.json",
        errors=({"message": "required property 'bar' is missing"},),
        repairs=(),
        envelope=None,
        execution="completed",
    )
    scan_big_v1 = collection.CollectionScan(
        records=(rec_v1,),
        schemas=(s_v1,),
        problems=(),
        complete=True,
        added=(),
        changed=(),
        removed=(),
        _version=4,
        _scope=scope,
        _files={
            "_schemas/Big.schema.json": collection._ScannedFile("1:1:300000:1:1", schema=s_v1),
            "items/b1.json": collection._ScannedFile("1:2:20:1:1", record=rec_v1),
        },
        _known_stamps={"_schemas/Big.schema.json": "1:1:300000:1:1", "items/b1.json": "1:2:20:1:1"},
        _bound_records=(rec_v1,),
    )
    scan_big_v2 = collection.CollectionScan(
        records=(rec_v2,),
        schemas=(s_v2,),
        problems=(),
        complete=True,
        added=(),
        changed=(),
        removed=(),
        _version=4,
        _scope=scope,
        _files={
            "_schemas/Big.schema.json": collection._ScannedFile("1:1:300000:2:2", schema=s_v2),
            "items/b1.json": collection._ScannedFile("1:2:20:1:1", record=rec_v2),
        },
        _known_stamps={"_schemas/Big.schema.json": "1:1:300000:2:2", "items/b1.json": "1:2:20:1:1"},
        _bound_records=(rec_v2,),
    )
    with cache_use_scope():
        indexer.CollectionIndex._save(db_big, scan_big_v1, "gen-big-v1")
        indexer.CollectionIndex._save(db_big, scan_big_v2, "gen-big-v2")
        loaded_big = indexer.CollectionIndex._load(db_big)
        assert loaded_big is not None
        assert loaded_big.generation != "gen-big-v2"
        assert loaded_big.snapshot.records[0].errors == (
            {"message": "required property 'bar' is missing"},
        )


def test_oversized_envelope_skipped_cleanly_without_disabling_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An oversized inferred YAML explicit-key envelope skips only that record, not the DB cache."""
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_dir))
    col = tmp_path / "col"
    _write_schema(col / "_schemas", "Item", {"name": {"type": "string"}})
    _write_record(col, "items", "Item", "ok1", {"name": "Good"})
    huge_key = "k" * (indexer.SOFTSCHEMA_CELL_MAX_BYTES + 1024)
    (col / "items" / "bigenv.md").write_text(
        f'---\nsoftschema:\n  contract: test.cache:Item/v1\n? "{huge_key}"\n: {{id: x1}}\n---\nHi\n',
        encoding="utf-8",
    )

    server._set_root_dir(col)
    with cache_use_scope():
        idx = indexer.index_for(col, col)
        v1 = idx.request(wait=10.0)
        assert v1.failed is False
        assert v1.cache_available is True
        db_path = idx._database("default")
        assert db_path is not None
        loaded = indexer.CollectionIndex._load(db_path)
        assert loaded is not None
        paths = {rec.path for rec in loaded.snapshot.records}
        assert "items/ok1.json" in paths
        assert "items/bigenv.md" not in paths


def test_external_body_dir_fd_hardening_and_load_path_and_whitespace_guards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """External body reader blocks dir symlinks, hidden/non-.md files; whitespace >64KiB isn't external."""
    from metabrowser.builtin_plugins.softschema import source as ss_source

    col = tmp_path / "col"
    (col / "docs").mkdir(parents=True)
    (col / ".git").mkdir(parents=True)
    (col / ".git" / "config").write_text("---\na: 1\n---\nSECRET_GIT\n", encoding="utf-8")
    (col / "docs" / "secrets.yaml").write_text("---\na: 1\n---\nSECRET_YAML\n", encoding="utf-8")
    (col / "docs" / "ok.md").write_text("---\na: 1\n---\nLegitimate body\n", encoding="utf-8")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "leak.md").write_text("---\na: 1\n---\nOUTSIDE_SECRET\n", encoding="utf-8")
    (col / "linked_dir").symlink_to(outside)

    assert (
        ss_source._read_external_markdown_body(col, col, "docs/ok.md", 65536) == "Legitimate body\n"
    )
    assert ss_source._read_external_markdown_body(col, col, ".git/config", 65536) is None
    assert ss_source._read_external_markdown_body(col, col, "docs/secrets.yaml", 65536) is None
    assert ss_source._read_external_markdown_body(col, col, "linked_dir/leak.md", 65536) is None
    assert ss_source._read_external_markdown_body(col, col, "../outside/leak.md", 65536) is None

    # Tampered SQLite rows with non-.md or hidden external paths are rejected by `_load()`.
    _, db_path = _private_db(tmp_path, "tampered-ext.sqlite")
    scan = _make_synthetic_scan(1, payload_chars=32)
    with cache_use_scope():
        indexer.CollectionIndex._save(db_path, scan, "gen-1")
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        conn.execute(
            "UPDATE records SET path = '.git/config', body_external = 1 WHERE path = 'items/r00000.json'"
        )
        conn.execute("UPDATE files SET path = '.git/config' WHERE path = 'items/r00000.json'")
        conn.commit()
    with cache_use_scope():
        assert indexer.CollectionIndex._load(db_path) is None

    # >64 KiB whitespace-only Markdown body is NOT externalized and reports has_body=False.
    cache_dir = tmp_path / "cache-ws"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_dir))
    ws_col = tmp_path / "ws-col"
    _write_schema(ws_col / "_schemas", "Note", {"title": {"type": "string"}})
    (ws_col / "notes").mkdir(parents=True)
    (ws_col / "notes" / "blank.md").write_text(
        "---\n"
        "softschema:\n"
        "  contract: test.cache:Note/v1\n"
        "  schema: ../_schemas/Note.schema.json\n"
        "  envelope: note\n"
        "note:\n"
        "  id: n1\n"
        "  title: Blank\n"
        "---\n" + ("   \n" * 20_000),
        encoding="utf-8",
    )
    server._set_root_dir(ws_col)
    with cache_use_scope():
        idx = indexer.index_for(ws_col, ws_col)
        v = idx.request(wait=10.0)
        assert "notes/blank.md" not in v.external_body_paths
        db_ws = idx._database("default")
        assert db_ws is not None
    with contextlib.closing(sqlite3.connect(db_ws)) as conn:
        assert conn.execute(
            "SELECT body_text, body_external FROM records WHERE path = 'notes/blank.md'"
        ).fetchone() == ("", 0)


@pytest.mark.parametrize("attack", ["recursion_array", "deep_object", "oversized_total_bytes"])
def test_load_rejects_deep_json_and_oversized_total_bytes_and_recovers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, attack: str
) -> None:
    """Tampered caches with deep JSON nesting or excessive aggregate bytes return None and recover."""
    _, db_path = _private_db(tmp_path, f"dos-{attack}.sqlite")
    scan = _make_synthetic_scan(2, payload_chars=32)
    with cache_use_scope():
        indexer.CollectionIndex._save(db_path, scan, "gen-ok")

    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        if attack == "recursion_array":
            payload = "[" * 120_000 + "]" * 120_000
            conn.execute(
                "UPDATE records SET errors_json = ? WHERE path = 'items/r00000.json'", (payload,)
            )
        elif attack == "deep_object":
            payload = '{"a":' * 1500 + "1" + "}" * 1500
            conn.execute(
                "UPDATE records SET values_json = ? WHERE path = 'items/r00000.json'", (payload,)
            )
        else:
            # Lower the aggregate budget for a fast test that verifies enforcement.
            monkeypatch.setattr(indexer, "_DEFAULT_MAX_TOTAL_BYTES", 8192)
            big_detail = json.dumps({"path": "p", "code": "c", "blob": "x" * 10_000})
            conn.execute(
                "INSERT INTO problems(seq, path, code, detail_json) VALUES (1, 'p', 'c', ?)",
                (big_detail,),
            )
        conn.commit()

    with cache_use_scope():
        assert indexer.CollectionIndex._load(db_path) is None


def test_schema_invalid_does_not_reread_repaired_and_progress_never_exceeds_total(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A `schema_invalid` file does not re-read repaired records; schema edits keep processed <= total."""
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_dir))
    monkeypatch.setattr(indexer, "_REFRESH_SECONDS", 0.0)
    col = tmp_path / "col"
    _write_schema(col / "_schemas", "Ticket", {"code": {"type": "string"}})
    (col / "_schemas" / "broken.schema.json").write_text("{not valid json", encoding="utf-8")
    (col / "tickets").mkdir(parents=True)
    (col / "tickets" / "t1.md").write_text(
        "---\n"
        "softschema:\n"
        "  contract: test.cache:Ticket/v1\n"
        "  schema: ../_schemas/Ticket.schema.json\n"
        "  envelope: ticket\n"
        "ticket:\n"
        "  id: t1\n"
        "  code: 1234\n"
        "---\nBody.\n",
        encoding="utf-8",
    )

    server._set_root_dir(col)
    with cache_use_scope():
        idx = indexer.index_for(col, col)
        v1 = idx.request(wait=10.0)
        assert v1.records_by_path["tickets/t1.md"].state == "repaired"
        assert v1.records_processed <= v1.files_total

        read_paths: list[str] = []
        orig_read = indexer._LocalReader.read_file

        def spy_read(
            self: indexer._LocalReader, file: collection.CollectionFile, *, max_bytes: int
        ) -> bytes | None:
            read_paths.append(file.path)
            return orig_read(self, file, max_bytes=max_bytes)

        monkeypatch.setattr(indexer._LocalReader, "read_file", spy_read)

        # Idle refresh with an existing `schema_invalid` file must NOT re-read `tickets/t1.md`.
        v2 = idx.request(wait=10.0)
        assert "tickets/t1.md" not in read_paths
        assert v2.records_processed <= v2.files_total

        # Editing the valid schema invalidates repaired record yet keeps records_processed <= files_total.
        read_paths.clear()
        _write_schema(
            col / "_schemas",
            "Ticket",
            {"code": {"type": "string"}, "note": {"type": "string"}},
            required=["id", "code"],
        )
        v3 = idx.request(wait=10.0)
        assert "tickets/t1.md" in read_paths
        assert v3.records_processed <= v3.files_total


# ── 10. Honest prefix-sniff pre-filter, schemas-first, .tmp ignore, & warm cache


def test_prefix_sniff_excludes_non_softschema_json_and_persists_kind_other_across_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Non-SoftSchema JSONs classify as `files.kind='other'`, never reach scan_collection_reader, and persist across restarts."""
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_dir))
    monkeypatch.setattr(indexer, "_REFRESH_SECONDS", 0.0)
    # Keep max_total_bytes far below the ~960 KiB of plain JSON files so any pre-filter leak
    # immediately triggers `total_byte_limit`.
    monkeypatch.setattr(indexer, "_DEFAULT_MAX_TOTAL_BYTES", 128 * 1024)

    col = tmp_path / "col"
    # `data/` sorts before `schemas/` alphabetically.
    data_dir = col / "data"
    data_dir.mkdir(parents=True)
    _write_schema(col / "schemas", "Entity", {"name": {"type": "string"}})

    # 120 plain JSON files (~8 KiB each = ~960 KiB total) containing quotes, newlines,
    # "-0" strings, unicode escapes in string values, and integers > 2**53 - 1.
    filler = 'Line 1 with \\"quoted\\" text and \\u2014 em-dash\\nLine 2 with \\"-0\\" value. ' * 90
    for i in range(120):
        raw_json = (
            '{"record_index": '
            + str(i)
            + ', "big_int": 9007199254740993, "neg_zero_str": "-0", '
            + '"nested": {"note": "'
            + filler
            + '"}}'
        )
        (data_dir / f"plain_{i:03d}.json").write_text(raw_json, encoding="utf-8")

    # 6 genuine SoftSchema records across JSON (plain + escaped key), YAML (block + escaped + flow), and Markdown.
    _write_record(
        col,
        "data",
        "Entity",
        "e_json",
        {"name": "Json Record"},
        schema_ref="../schemas/Entity.schema.json",
    )
    (data_dir / "e_escaped_json.json").write_text(
        '{"\\u0073oftschema":{"contract":"test.cache:Entity/v1","envelope":"data","schema":"../schemas/Entity.schema.json"},'
        '"data":{"id":"Entity:escaped_json","name":"Escaped Json"}}',
        encoding="utf-8",
    )
    (data_dir / "e_yaml.yaml").write_text(
        "softschema:\n"
        "  contract: test.cache:Entity/v1\n"
        "  schema: ../schemas/Entity.schema.json\n"
        "  envelope: data\n"
        "data:\n"
        "  id: Entity:yaml\n"
        "  name: Yaml Record\n",
        encoding="utf-8",
    )
    (data_dir / "e_escaped_yaml.yaml").write_text(
        '"\\x73oftschema":\n'
        "  contract: test.cache:Entity/v1\n"
        "  schema: ../schemas/Entity.schema.json\n"
        "  envelope: data\n"
        "data:\n"
        "  id: Entity:escaped_yaml\n"
        "  name: Escaped Yaml\n",
        encoding="utf-8",
    )
    (data_dir / "e_flow_yaml.yaml").write_text(
        '{softschema: {contract: "test.cache:Entity/v1", schema: "../schemas/Entity.schema.json", envelope: "data"}, '
        'data: {id: "Entity:flow", name: "Flow Yaml"}}\n',
        encoding="utf-8",
    )
    (data_dir / "e_md.md").write_text(
        "---\n"
        "softschema:\n"
        "  contract: test.cache:Entity/v1\n"
        "  schema: ../schemas/Entity.schema.json\n"
        "  envelope: data\n"
        "data:\n"
        "  id: Entity:md\n"
        "  name: Md Record\n"
        "---\nProse body.\n",
        encoding="utf-8",
    )

    server._set_root_dir(col)
    with cache_use_scope():
        idx = indexer.index_for(col, col)
        v1 = idx.request(wait=10.0)
        assert v1.snapshot is not None
        assert v1.snapshot.complete is True
        assert v1.snapshot.problems == ()
        assert len(v1.snapshot.schemas) == 1
        assert len(v1.snapshot.records) == 6
        assert all(rec.state == "valid" for rec in v1.snapshot.records)
        assert len(v1.other_stamps) == 120
        db_path = idx._database("default")
        assert db_path is not None and db_path.exists()

    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        assert conn.execute("PRAGMA main.user_version").fetchone() == (
            indexer.SOFTSCHEMA_CACHE_SCHEMA_VERSION,
        )
        assert conn.execute("SELECT COUNT(*) FROM files WHERE kind = 'other'").fetchone() == (120,)
        assert conn.execute("SELECT COUNT(*) FROM files WHERE kind = 'record'").fetchone() == (6,)
        assert conn.execute("SELECT COUNT(*) FROM files WHERE kind = 'schema'").fetchone() == (1,)

    # Warm restart: zero sniff opens, zero read_file calls, zero scan_collection_reader calls.
    indexer._reset()
    sniff_calls: list[str] = []
    read_calls: list[str] = []
    scan_calls = 0
    orig_sniff = indexer._LocalReader._sniff_data_candidate
    orig_read = indexer._LocalReader.read_file
    orig_scan = collection.scan_collection_reader

    def spy_sniff(
        self: indexer._LocalReader, path: Path, relative: str, status: Any
    ) -> tuple[bool | None, bytes | None]:
        sniff_calls.append(relative)
        return orig_sniff(self, path, relative, status)

    def spy_read(
        self: indexer._LocalReader, file: collection.CollectionFile, *, max_bytes: int
    ) -> bytes | None:
        read_calls.append(file.path)
        return orig_read(self, file, max_bytes=max_bytes)

    def spy_scan(*args: Any, **kwargs: Any) -> collection.CollectionScan:
        nonlocal scan_calls
        scan_calls += 1
        return orig_scan(*args, **kwargs)

    monkeypatch.setattr(indexer._LocalReader, "_sniff_data_candidate", spy_sniff)
    monkeypatch.setattr(indexer._LocalReader, "read_file", spy_read)
    monkeypatch.setattr(collection, "scan_collection_reader", spy_scan)

    with cache_use_scope():
        idx2 = indexer.index_for(col, col)
        v2 = idx2.request(wait=10.0)
        assert v2.snapshot is not None
        assert v2.generation == v1.generation
        assert len(v2.snapshot.records) == 6
        assert len(v2.other_stamps) == 120
        assert sniff_calls == []
        assert read_calls == []
        assert scan_calls == 0

    # Tampered unknown `files.kind` in SQLite is rejected cleanly by `_load()`.
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        conn.execute("UPDATE files SET kind = 'bogus' WHERE path = 'data/plain_000.json'")
        conn.commit()
    with cache_use_scope():
        assert indexer.CollectionIndex._load(db_path) is None


def test_resilient_warm_cache_fast_path_with_invalid_records_and_state_transitions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Warm fast path runs even with invalid records & schema_invalid, and handles other<->record transitions."""
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_dir))
    monkeypatch.setattr(indexer, "_REFRESH_SECONDS", 0.0)

    col = tmp_path / "col"
    _write_schema(col / "_schemas", "Item", {"count": {"type": "integer"}})
    (col / "_schemas" / "broken.schema.json").write_text("{not valid json", encoding="utf-8")
    _write_record(col, "items", "Item", "ok", {"count": 10})
    _write_record(col, "items", "Item", "bad", {"count": "not-an-integer"})
    plain_path = col / "items" / "plain.json"
    plain_path.write_text('{"note": "plain json without marker"}', encoding="utf-8")

    server._set_root_dir(col)
    with cache_use_scope():
        idx = indexer.index_for(col, col)
        v1 = idx.request(wait=10.0)
        assert v1.snapshot is not None
        assert v1.records_by_path["items/ok.json"].state == "valid"
        assert v1.records_by_path["items/bad.json"].state == "invalid"
        assert any(p["code"] == "schema_invalid" for p in v1.snapshot.problems)
        assert "items/plain.json" in v1.other_stamps

        scan_calls = 0
        sniff_calls: list[str] = []
        read_calls: list[str] = []
        orig_scan = collection.scan_collection_reader
        orig_sniff = indexer._LocalReader._sniff_data_candidate
        orig_read = indexer._LocalReader.read_file

        def spy_scan(*args: Any, **kwargs: Any) -> collection.CollectionScan:
            nonlocal scan_calls
            scan_calls += 1
            return orig_scan(*args, **kwargs)

        def spy_sniff(
            self: indexer._LocalReader, path: Path, relative: str, status: Any
        ) -> tuple[bool | None, bytes | None]:
            sniff_calls.append(relative)
            return orig_sniff(self, path, relative, status)

        def spy_read(
            self: indexer._LocalReader, file: collection.CollectionFile, *, max_bytes: int
        ) -> bytes | None:
            read_calls.append(file.path)
            return orig_read(self, file, max_bytes=max_bytes)

        monkeypatch.setattr(collection, "scan_collection_reader", spy_scan)
        monkeypatch.setattr(indexer._LocalReader, "_sniff_data_candidate", spy_sniff)
        monkeypatch.setattr(indexer._LocalReader, "read_file", spy_read)

        # 1. Warm in-memory refresh with invalid record + schema_invalid hits fast path with 0 opens!
        v2 = idx.request(wait=10.0)
        assert v2.snapshot is v1.snapshot
        assert v2.generation == v1.generation
        assert scan_calls == 0
        assert sniff_calls == []
        assert read_calls == []

        # 2. Editing an `other` file (keeping it `other`) skips scan_collection_reader and keeps generation!
        encoded_paths: list[str] = []
        orig_encode = indexer._encode_record

        def spy_encode(
            rec: collection.CollectionRecord, *, is_external: bool
        ) -> indexer._EncodedRecord:
            encoded_paths.append(rec.path)
            return orig_encode(rec, is_external=is_external)

        monkeypatch.setattr(indexer, "_encode_record", spy_encode)
        plain_path.write_text('{"note": "still plain json, updated"}', encoding="utf-8")
        v_other_edit = idx.request(wait=10.0)
        assert v_other_edit.generation == v1.generation
        assert v_other_edit.snapshot is v1.snapshot
        assert scan_calls == 0
        assert sniff_calls == ["items/plain.json"]
        assert encoded_paths == []

        # 3. Transition `other -> record`: adding a softschema header admits and binds the file!
        sniff_calls.clear()
        read_calls.clear()
        plain_path.write_text(
            json.dumps(
                {
                    "softschema": {
                        "contract": "test.cache:Item/v1",
                        "envelope": "data",
                        "schema": "../_schemas/Item.schema.json",
                    },
                    "data": {"id": "Item:plain", "count": 42},
                }
            ),
            encoding="utf-8",
        )
        v3 = idx.request(wait=10.0)
        assert v3.snapshot is not None
        assert v3.generation != v1.generation
        assert "items/plain.json" in v3.records_by_path
        assert v3.records_by_path["items/plain.json"].state == "valid"
        assert "items/plain.json" not in v3.other_stamps

        # 4. Transition `record -> other`: removing the softschema header removes it from records!
        plain_path.write_text('{"note": "back to plain json"}', encoding="utf-8")
        v4 = idx.request(wait=10.0)
        assert v4.snapshot is not None
        assert v4.generation != v3.generation
        assert "items/plain.json" not in v4.records_by_path
        assert "items/plain.json" in v4.other_stamps

        db_path = idx._database("default")
        assert db_path is not None

    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        assert conn.execute(
            "SELECT kind FROM files WHERE path = 'items/plain.json'"
        ).fetchone() == ("other",)
        assert (
            conn.execute("SELECT 1 FROM records WHERE path = 'items/plain.json'").fetchone() is None
        )

    # 5. Restart from SQLite with invalid record + schema_invalid STILL hits fast path with 0 opens!
    indexer._reset()
    scan_calls = 0
    sniff_calls.clear()
    read_calls.clear()
    with cache_use_scope():
        idx_restart = indexer.index_for(col, col)
        v5 = idx_restart.request(wait=10.0)
        assert v5.generation == v4.generation
        assert scan_calls == 0
        assert sniff_calls == []
        assert read_calls == []


def test_schemas_first_binds_records_when_genuine_records_exceed_max_total_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When genuine SoftSchema records hit total_byte_limit before `schemas/`, schemas still load and bind."""
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_dir))
    monkeypatch.setattr(indexer, "_REFRESH_SECONDS", 0.0)
    monkeypatch.setattr(indexer, "_DEFAULT_MAX_TOTAL_BYTES", 4096)

    col = tmp_path / "col"
    # `companies/` sorts alphabetically before `schemas/`.
    _write_schema(
        col / "schemas", "Company", {"name": {"type": "string"}, "bio": {"type": "string"}}
    )
    bio = "A" * 1400
    # 4 records (~1.6 KiB each = ~6.4 KiB > 4096 B): 2 explicit pointers + 2 unique-contract fallback.
    _write_record(
        col,
        "companies",
        "Company",
        "c01",
        {"name": "Alpha", "bio": bio},
        schema_ref="../schemas/Company.schema.json",
    )
    _write_record(
        col,
        "companies",
        "Company",
        "c02",
        {"name": "Beta", "bio": bio},
        schema_ref="",
    )
    _write_record(
        col,
        "companies",
        "Company",
        "c03",
        {"name": "Gamma", "bio": bio},
        schema_ref="../schemas/Company.schema.json",
    )
    _write_record(
        col,
        "companies",
        "Company",
        "c04",
        {"name": "Delta", "bio": bio},
        schema_ref="",
    )

    server._set_root_dir(col)
    with cache_use_scope():
        idx = indexer.index_for(col, col)
        v1 = idx.request(wait=10.0)
        assert v1.snapshot is not None
        assert v1.snapshot.complete is False
        assert any(p["code"] == "total_byte_limit" for p in v1.snapshot.problems)
        assert len(v1.snapshot.schemas) == 1
        assert v1.snapshot.schemas[0].path == "schemas/Company.schema.json"
        # First 2 records (~3.2 KiB) were scanned before hitting 4096 B; BOTH must be bound!
        assert len(v1.snapshot.records) == 2
        assert all(
            rec.state == "valid" and rec.schema == "schemas/Company.schema.json"
            for rec in v1.snapshot.records
        )

        # Warm refresh with zero changes hits fast path without re-running scan_collection_reader!
        scan_calls = 0
        orig_scan = collection.scan_collection_reader

        def spy_scan(*args: Any, **kwargs: Any) -> collection.CollectionScan:
            nonlocal scan_calls
            scan_calls += 1
            return orig_scan(*args, **kwargs)

        monkeypatch.setattr(collection, "scan_collection_reader", spy_scan)
        v2 = idx.request(wait=10.0)
        assert v2.snapshot is v1.snapshot
        assert v2.generation == v1.generation
        assert scan_calls == 0


def test_transient_temp_files_and_vanishing_entries_produce_zero_problems(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Transient `*.tmp` / `*~` / `.#*` files and entries disappearing mid-scandir emit zero problems."""
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_dir))

    col = tmp_path / "col"
    _write_schema(col / "_schemas", "Item", {"name": {"type": "string"}})
    _write_record(col, "items", "Item", "real", {"name": "Real Item"})
    items_dir = col / "items"
    (items_dir / "real.json.tmp").write_text("partial", encoding="utf-8")
    (items_dir / ".atomic.tmp").write_text("partial", encoding="utf-8")
    (items_dir / "backup.yaml~").write_text("backup", encoding="utf-8")
    (items_dir / ".#real.json").write_text("lock", encoding="utf-8")

    # Simulate an entry that appears in os.scandir() and vanishes before stat()/is_dir().
    class _VanishedEntry:
        def __init__(self, name: str, path: str) -> None:
            self.name = name
            self.path = path

        def is_symlink(self) -> bool:
            return False

        def is_dir(self, *, follow_symlinks: bool = True) -> bool:
            raise FileNotFoundError(self.path)

        def is_file(self, *, follow_symlinks: bool = True) -> bool:
            raise FileNotFoundError(self.path)

        def stat(self, *, follow_symlinks: bool = True) -> Any:
            raise FileNotFoundError(self.path)

    import os

    orig_scandir = os.scandir

    class _InjectedScandir:
        def __init__(self, target: Any) -> None:
            self._inner = orig_scandir(target)
            self._target = None if isinstance(target, int) else Path(target)

        def __enter__(self) -> list[Any]:
            entries: list[Any] = list(self._inner.__enter__())
            if self._target == items_dir.resolve():
                entries.append(_VanishedEntry("race.json.tmp", str(items_dir / "race.json.tmp")))
                entries.append(_VanishedEntry("vanished.json", str(items_dir / "vanished.json")))
            return entries

        def __exit__(self, *exc: Any) -> Any:
            return self._inner.__exit__(*exc)

    monkeypatch.setattr(os, "scandir", _InjectedScandir)

    server._set_root_dir(col)
    with cache_use_scope():
        v = indexer.index_for(col, col).request(wait=10.0)
        assert v.snapshot is not None
        assert v.snapshot.complete is True
        assert v.snapshot.problems == ()
        assert len(v.snapshot.records) == 1
        assert v.records_by_path["items/real.json"].state == "valid"
        assert v.other_stamps == {}


def test_restart_after_incomplete_scan_recovers_deleted_oversized_schema_record_and_large_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A1: Restarting from meta.complete=0 never takes the warm no-op fast path and recovers deletions."""
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_dir))
    monkeypatch.setattr(indexer, "_REFRESH_SECONDS", 0.0)

    # 1. Deleted oversized schema (>256 KiB cell limit -> omitted from SQLite, meta.complete=0).
    col_schema = tmp_path / "col-schema"
    big_schema = col_schema / "_schemas" / "Big.schema.json"
    big_schema.parent.mkdir(parents=True)
    big_schema.write_text(
        json.dumps(
            {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "type": "object",
                "description": "D" * (indexer.SOFTSCHEMA_CELL_MAX_BYTES + 2048),
                "properties": {"id": {"type": "string"}, "name": {"type": "string"}},
                "required": ["id", "name"],
                "x-softschema": {"contract": "test.a1:Big/v1"},
            }
        ),
        encoding="utf-8",
    )
    _write_record(
        col_schema,
        "items",
        "Big",
        "b1",
        {"name": "Alpha"},
        schema_ref="../_schemas/Big.schema.json",
        contract="test.a1:Big/v1",
    )

    server._set_root_dir(col_schema)
    with cache_use_scope():
        v1 = indexer.index_for(col_schema, col_schema).request(wait=10.0)
        assert v1.snapshot is not None and v1.snapshot.complete is True
        assert v1.records_by_path["items/b1.json"].state == "valid"

    indexer._reset()
    big_schema.unlink()
    with cache_use_scope():
        v2 = indexer.index_for(col_schema, col_schema).request(wait=10.0)
        assert v2.snapshot is not None
        assert v2.snapshot.complete is True
        assert v2.snapshot.schemas == ()
        assert v2.snapshot.problems == ()
        assert v2.records_by_path["items/b1.json"].state == "unbound"

    # 2. Deleted `file_too_large` file while stopped.
    col_large = tmp_path / "col-large"
    _write_schema(col_large / "_schemas", "Item", {"name": {"type": "string"}})
    _write_record(col_large, "items", "Item", "ok", {"name": "Small"})
    too_large = col_large / "items" / "too_large.json"
    too_large.write_text('{"blob": "' + ("Z" * (1024 * 1024 + 128)) + '"}', encoding="utf-8")

    server._set_root_dir(col_large)
    with cache_use_scope():
        vl1 = indexer.index_for(col_large, col_large).request(wait=10.0)
        assert vl1.snapshot is not None and vl1.snapshot.complete is False
        assert any(
            p["path"] == "items/too_large.json" and p["code"] == "file_too_large"
            for p in vl1.snapshot.problems
        )

    indexer._reset()
    too_large.unlink()
    with cache_use_scope():
        vl2 = indexer.index_for(col_large, col_large).request(wait=10.0)
        assert vl2.snapshot is not None
        assert vl2.snapshot.complete is True
        assert vl2.snapshot.problems == ()
        assert list(vl2.records_by_path) == ["items/ok.json"]

    # 3. Deleted oversized record (>256 KiB values_json -> omitted from SQLite, meta.complete=0).
    col_rec = tmp_path / "col-rec"
    _write_schema(col_rec / "_schemas", "Item", {"name": {"type": "string"}})
    _write_record(col_rec, "items", "Item", "small", {"name": "Small"})
    big_rec = _write_record(
        col_rec,
        "items",
        "Item",
        "huge",
        {"name": "X" * (indexer.SOFTSCHEMA_CELL_MAX_BYTES + 2048)},
    )

    server._set_root_dir(col_rec)
    with cache_use_scope():
        vr1 = indexer.index_for(col_rec, col_rec).request(wait=10.0)
        assert vr1.snapshot is not None and vr1.snapshot.complete is True
        assert len(vr1.records_by_path) == 2

    indexer._reset()
    big_rec.unlink()
    with cache_use_scope():
        vr2 = indexer.index_for(col_rec, col_rec).request(wait=10.0)
        assert vr2.snapshot is not None
        assert vr2.snapshot.complete is True
        assert vr2.snapshot.problems == ()
        assert list(vr2.records_by_path) == ["items/small.json"]
        assert vr2.generation == indexer._compute_generation(vr2.snapshot)


def test_sound_kind_other_classifier_matches_softschema_on_all_edge_cases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A2: Sound `kind='other'` classifier drops zero valid/unreadable softschema==0.11.0 records."""
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_dir))

    col = tmp_path / "col"
    _write_schema(col / "_schemas", "Doc", {"title": {"type": "string"}})
    docs = col / "docs"
    docs.mkdir(parents=True)
    schema_ref = "../_schemas/Doc.schema.json"

    # 1. sort_keys=True JSON where `"softschema"` sits past byte 8,000 (> SNIFF_BYTES).
    sorted_json = json.dumps(
        {
            "a_payload": "P" * 8192,
            "data": {"id": "Doc:sorted", "title": "Sorted JSON"},
            "softschema": {
                "contract": "test.cache:Doc/v1",
                "envelope": "data",
                "schema": schema_ref,
                "status": "enforced",
            },
        },
        sort_keys=True,
    )
    assert sorted_json.index('"softschema"') > 8000
    (docs / "sorted.json").write_text(sorted_json, encoding="utf-8")

    # 2. YAML document start with comment and inline flow mapping.
    (docs / "doc_comment.yaml").write_text(
        "--- # generated header\n"
        f"softschema:\n  contract: test.cache:Doc/v1\n  schema: {schema_ref}\n  envelope: data\n"
        "data:\n  id: Doc:comment\n  title: Doc Comment\n",
        encoding="utf-8",
    )
    (docs / "doc_inline_flow.yaml").write_text(
        f'--- {{softschema: {{contract: "test.cache:Doc/v1", schema: "{schema_ref}", envelope: "data"}}, '
        'data: {id: "Doc:inline", title: "Inline Flow"}}\n',
        encoding="utf-8",
    )

    # 3. YAML block scalar containing indented `---` and `...` before `softschema:`.
    (docs / "block_fences.yaml").write_text(
        "note: |\n  ---\n  ...\n"
        f"softschema:\n  contract: test.cache:Doc/v1\n  schema: {schema_ref}\n  envelope: data\n"
        "data:\n  id: Doc:block\n  title: Block Fences\n",
        encoding="utf-8",
    )

    # 4. YAML flow mapping with `# comment`.
    (docs / "flow_comment.yaml").write_text(
        "{\n"
        "  # leading comment inside flow mapping\n"
        f'  softschema: {{contract: "test.cache:Doc/v1", schema: "{schema_ref}", envelope: "data"}},\n'
        '  data: {id: "Doc:flowcomment", title: "Flow Comment"}\n'
        "}\n",
        encoding="utf-8",
    )

    # 5. Explicit YAML keys with comment and multiline form, uniformly indented root, and line-continuation escape.
    (docs / "explicit_comment.yaml").write_text(
        "? softschema # explicit key comment\n"
        f": {{contract: test.cache:Doc/v1, schema: {schema_ref}, envelope: data}}\n"
        "data:\n  id: Doc:exp1\n  title: Explicit Comment\n",
        encoding="utf-8",
    )
    (docs / "explicit_multiline.yaml").write_text(
        "?\n  softschema\n:\n"
        f"  contract: test.cache:Doc/v1\n  schema: {schema_ref}\n  envelope: data\n"
        "data:\n  id: Doc:exp2\n  title: Explicit Multiline\n",
        encoding="utf-8",
    )
    (docs / "indented_root.yaml").write_text(
        "  softschema:\n"
        f"    contract: test.cache:Doc/v1\n    schema: {schema_ref}\n    envelope: data\n"
        "  data:\n    id: Doc:indent\n    title: Indented Root\n",
        encoding="utf-8",
    )
    (docs / "line_continuation.yaml").write_text(
        '? "soft\\\n  schema"\n:\n'
        f"  contract: test.cache:Doc/v1\n  schema: {schema_ref}\n  envelope: data\n"
        "data:\n  id: Doc:cont\n  title: Continuation\n",
        encoding="utf-8",
    )

    # 6. Markdown flow-mapping frontmatter and BOM-prefixed >4093 B frontmatter.
    (docs / "md_flow.md").write_text(
        "---\n"
        f'{{softschema: {{contract: "test.cache:Doc/v1", schema: "{schema_ref}", envelope: "data"}}, '
        'data: {id: "Doc:mdflow", title: "MD Flow"}}\n'
        "---\nBody.\n",
        encoding="utf-8",
    )
    bom_md = (
        "\ufeff---\n"
        f"softschema:\n  contract: test.cache:Doc/v1\n  schema: {schema_ref}\n  envelope: data\n"
        f"padding: {'A' * 4200}\n"
        "data:\n  id: Doc:bom\n  title: BOM Long FM\n"
        "---\nBody.\n"
    )
    (docs / "bom_long.md").write_bytes(bom_md.encode("utf-8"))

    # 7. Unterminated <4 KiB Markdown frontmatter -> must surface as `unreadable` (NOT `other`).
    (docs / "unterminated.md").write_text(
        "---\nsoftschema:\n  contract: test.cache:Doc/v1\n",
        encoding="utf-8",
    )

    # 8. Invalid UTF-8 file -> must surface `file_unreadable` (NOT `other`).
    (docs / "bad_utf8.json").write_bytes(b'{"a": "\xff\xfe"}')

    # 9. Genuine non-SoftSchema files -> classified as `kind='other'` with zero problems.
    (docs / "plain_complex.json").write_text(
        '{"big_int": 9007199254740993, "neg_zero": "-0", '
        '"nested": {"softschema": "mentions \\"softschema\\"\\n\\u2014 dash"}}',
        encoding="utf-8",
    )
    (docs / "plain_post.md").write_text(
        "---\ntitle: Plain Blog Post\n---\nThis prose mentions softschema and \\u2014.\n",
        encoding="utf-8",
    )
    (docs / "plain_notes.md").write_text("# Plain Readme\nNothing to see.\n", encoding="utf-8")

    server._set_root_dir(col)
    with cache_use_scope():
        v = indexer.index_for(col, col).request(wait=10.0)
        assert v.snapshot is not None
        expected_valid = {
            "docs/sorted.json",
            "docs/doc_comment.yaml",
            "docs/doc_inline_flow.yaml",
            "docs/block_fences.yaml",
            "docs/flow_comment.yaml",
            "docs/explicit_comment.yaml",
            "docs/explicit_multiline.yaml",
            "docs/indented_root.yaml",
            "docs/line_continuation.yaml",
            "docs/md_flow.md",
            "docs/bom_long.md",
        }
        for rel in expected_valid:
            assert rel in v.records_by_path, f"missing valid record {rel}"
            assert v.records_by_path[rel].state == "valid", (
                f"{rel} not valid: {v.records_by_path[rel]}"
            )
        assert v.records_by_path["docs/unterminated.md"].state == "unreadable"
        assert any(
            p["path"] == "docs/bad_utf8.json" and p["code"] == "file_unreadable"
            for p in v.snapshot.problems
        )
        assert set(v.other_stamps) == {
            "docs/plain_complex.json",
            "docs/plain_post.md",
            "docs/plain_notes.md",
        }


def test_schemas_first_recovers_when_total_byte_limit_triggers_directly_on_schema(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A3: Schema hit directly by total_byte_limit still loads and binds; budget error moves to unread record."""
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_dir))

    col = tmp_path / "col"
    schema_path = _write_schema(
        col / "schemas",
        "Company",
        {"name": {"type": "string"}, "bio": {"type": "string"}},
    )
    c1 = _write_record(
        col,
        "companies",
        "Company",
        "c1",
        {"name": "Alpha", "bio": "A" * 1500},
        schema_ref="../schemas/Company.schema.json",
    )
    z1 = _write_record(
        col,
        "z_records",
        "Company",
        "z1",
        {"name": "Omega", "bio": "Z" * 1500},
        schema_ref="../schemas/Company.schema.json",
    )
    # Set budget so `companies/c1.json` fits, and `remaining` is smaller than `schemas/Company.schema.json`.
    c1_size = c1.stat().st_size
    schema_size = schema_path.stat().st_size
    assert schema_size > 10
    monkeypatch.setattr(indexer, "_DEFAULT_MAX_TOTAL_BYTES", c1_size + schema_size - 10)

    server._set_root_dir(col)
    with cache_use_scope():
        v1 = indexer.index_for(col, col).request(wait=10.0)
        assert v1.snapshot is not None
        assert v1.snapshot.complete is False
        assert [s.path for s in v1.snapshot.schemas] == ["schemas/Company.schema.json"]
        assert v1.records_by_path["companies/c1.json"].state == "valid"
        assert v1.records_by_path["companies/c1.json"].schema == "schemas/Company.schema.json"
        # Stale total_byte_limit on the recovered schema is replaced by the first unread record.
        budget_paths = [p["path"] for p in v1.snapshot.problems if p["code"] == "total_byte_limit"]
        assert budget_paths == ["z_records/z1.json"]

    # Also verify when NO unread record follows the schema: schema still recovers & binds, complete stays False.
    indexer._reset()
    z1.unlink()
    with cache_use_scope():
        v2 = indexer.index_for(col, col).request(wait=10.0)
        assert v2.snapshot is not None
        assert v2.snapshot.complete is False
        assert [s.path for s in v2.snapshot.schemas] == ["schemas/Company.schema.json"]
        assert v2.records_by_path["companies/c1.json"].state == "valid"
        assert any(p["code"] == "total_byte_limit" for p in v2.snapshot.problems)


def test_schemas_first_keeps_fallback_unbound_when_earlier_schema_failed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A4: Pass-1 schema file_too_large keeps all_schemas_complete=False so fallback records stay unbound."""
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_dir))

    col = tmp_path / "col"
    # `_schemas/Big.schema.json` sorts first and exceeds max_file_bytes (`file_too_large`).
    big_schema = col / "_schemas" / "Big.schema.json"
    big_schema.parent.mkdir(parents=True)
    big_schema.write_text(
        json.dumps(
            {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "type": "object",
                "description": "X" * (1024 * 1024 + 128),
                "properties": {"id": {"type": "string"}, "strict_only": {"type": "string"}},
                "required": ["id", "strict_only"],
                "x-softschema": {"contract": "test.cache:Company/v1"},
            }
        ),
        encoding="utf-8",
    )
    # `schemas/Other.schema.json` sorts after `companies/` and declares the same contract.
    _write_schema(
        col / "schemas",
        "Other",
        {"name": {"type": "string"}},
        contract="test.cache:Company/v1",
    )
    c0 = _write_record(
        col,
        "companies",
        "Company",
        "c0_explicit",
        {"name": "Explicit"},
        schema_ref="../schemas/Other.schema.json",
        contract="test.cache:Company/v1",
    )
    c1 = _write_record(
        col,
        "companies",
        "Company",
        "c1_fallback",
        {"name": "Fallback"},
        schema_ref="",
        contract="test.cache:Company/v1",
    )
    _write_record(
        col,
        "companies",
        "Company",
        "c2_overflow",
        {"name": "Overflow" + ("O" * 3000)},
        schema_ref="",
        contract="test.cache:Company/v1",
    )
    # Budget admits c0 and c1, then hits `total_byte_limit` on c2 before `schemas/Other.schema.json`.
    monkeypatch.setattr(
        indexer,
        "_DEFAULT_MAX_TOTAL_BYTES",
        c0.stat().st_size + c1.stat().st_size + 50,
    )

    server._set_root_dir(col)
    with cache_use_scope():
        v = indexer.index_for(col, col).request(wait=10.0)
        assert v.snapshot is not None
        assert v.snapshot.complete is False
        assert any(
            p["path"] == "_schemas/Big.schema.json" and p["code"] == "file_too_large"
            for p in v.snapshot.problems
        )
        # Explicit pointer still binds cleanly to `schemas/Other.schema.json`.
        assert v.records_by_path["companies/c0_explicit.json"].state == "valid"
        assert v.records_by_path["companies/c0_explicit.json"].schema == "schemas/Other.schema.json"
        # Fallback record MUST stay unbound (`schema_discovery_incomplete`), NEVER falsely valid!
        fb = v.records_by_path["companies/c1_fallback.json"]
        assert fb.state == "unbound"
        assert fb.schema is None
        assert fb.errors == ({"kind": "schema_discovery_incomplete"},)


def test_previously_unscanned_record_discovers_hidden_schema_and_exact_reused_count(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A5: Unscanned listing_stamps stay separate from _prior_stamps so hidden schemas are discovered."""
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_dir))
    monkeypatch.setattr(indexer, "_REFRESH_SECONDS", 0.0)

    col = tmp_path / "col"
    _write_schema(
        col / ".hidden" / "schemas",
        "Secret",
        {"name": {"type": "string"}},
        contract="test.a5:Secret/v1",
    )
    a_big = _write_record(
        col,
        "data",
        "Secret",
        "a_big",
        {"name": "B" * 3000},
        schema_ref="../.hidden/schemas/Secret.schema.json",
        contract="test.a5:Secret/v1",
    )
    _write_record(
        col,
        "data",
        "Secret",
        "z_hidden",
        {"name": "Hidden Target"},
        schema_ref="../.hidden/schemas/Secret.schema.json",
        contract="test.a5:Secret/v1",
    )
    # Budget admits `.hidden/schemas/Secret.schema.json` + `data/a_big.json`, leaving `data/z_hidden.json` unscanned.
    schema_size = (col / ".hidden" / "schemas" / "Secret.schema.json").stat().st_size
    monkeypatch.setattr(
        indexer,
        "_DEFAULT_MAX_TOTAL_BYTES",
        schema_size + a_big.stat().st_size + 10,
    )

    server._set_root_dir(col)
    with cache_use_scope():
        idx = indexer.index_for(col, col)
        v1 = idx.request(wait=10.0)
        assert v1.snapshot is not None
        assert v1.snapshot.complete is False
        assert "data/a_big.json" in v1.records_by_path
        assert "data/z_hidden.json" not in v1.records_by_path
        assert [s.path for s in v1.snapshot.schemas] == [".hidden/schemas/Secret.schema.json"]

        # Idle refresh: `on_listed` reused count must NOT over-count unscanned `data/z_hidden.json`.
        listed_events: list[tuple[int, int]] = []
        orig_on_listed = idx._on_listed

        def spy_on_listed(total: int, reused: int = 0) -> None:
            listed_events.append((total, reused))
            orig_on_listed(total, reused)

        monkeypatch.setattr(idx, "_on_listed", spy_on_listed)
        v_idle = idx.request(wait=10.0)
        assert v_idle.snapshot is v1.snapshot
        # 3 files listed (schema + a_big + z_hidden), only 2 actually scanned & reusable!
        assert listed_events[-1] == (3, 2)

        # Delete `data/a_big.json`: `data/z_hidden.json` must still discover `.hidden/schemas/Secret.schema.json`!
        a_big.unlink()
        v2 = idx.request(wait=10.0)
        assert v2.snapshot is not None
        assert v2.snapshot.complete is True
        assert [s.path for s in v2.snapshot.schemas] == [".hidden/schemas/Secret.schema.json"]
        assert v2.records_by_path["data/z_hidden.json"].state == "valid"
        assert (
            v2.records_by_path["data/z_hidden.json"].schema == ".hidden/schemas/Secret.schema.json"
        )


def test_deterministic_extra_problems_no_frozen_scan_mutation_and_load_cross_table_hardening(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A8 & A10: Deterministic extra_problems order, no _known_other_stamps on CollectionScan, strict _load checks."""
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_dir))
    monkeypatch.setattr(indexer, "_REFRESH_SECONDS", 0.0)

    col = tmp_path / "col"
    _write_schema(col / "schemas", "Item", {"name": {"type": "string"}})
    bad_a = col / "schemas" / "a_bad.schema.json"
    bad_z = col / "schemas" / "z_bad.schema.json"
    bad_a.write_text("{broken a", encoding="utf-8")
    bad_z.write_text("{broken z", encoding="utf-8")
    c1 = _write_record(
        col,
        "companies",
        "Item",
        "c1",
        {"name": "A" * 1500},
        schema_ref="../schemas/Item.schema.json",
    )
    _write_record(
        col,
        "companies",
        "Item",
        "c2",
        {"name": "B" * 1500},
        schema_ref="../schemas/Item.schema.json",
    )
    (col / "companies" / "plain.json").write_text('{"note": "plain"}', encoding="utf-8")
    monkeypatch.setattr(indexer, "_DEFAULT_MAX_TOTAL_BYTES", c1.stat().st_size + 100)

    server._set_root_dir(col)
    with cache_use_scope():
        idx = indexer.index_for(col, col)
        v_cold = idx.request(wait=10.0)
        assert v_cold.snapshot is not None
        # A8: never mutate undeclared `_known_other_stamps` onto frozen `CollectionScan`.
        assert not hasattr(v_cold.snapshot, "_known_other_stamps")
        cold_schema_problems = [
            (p["path"], p["code"])
            for p in v_cold.snapshot.problems
            if p["code"] == "schema_invalid"
        ]
        assert cold_schema_problems == [
            ("schemas/a_bad.schema.json", "schema_invalid"),
            ("schemas/z_bad.schema.json", "schema_invalid"),
        ]

        # Edit ONLY `z_bad.schema.json` so incremental scan mixes cached `a_bad` + newly scanned `z_bad`.
        bad_z.write_text("{broken z v2", encoding="utf-8")
        v_inc = idx.request(wait=10.0)
        assert v_inc.snapshot is not None
        assert not hasattr(v_inc.snapshot, "_known_other_stamps")
        inc_schema_problems = [
            (p["path"], p["code"]) for p in v_inc.snapshot.problems if p["code"] == "schema_invalid"
        ]
        assert inc_schema_problems == cold_schema_problems

        db_path = idx._database("default")
        assert db_path is not None
        monkeypatch.setattr(indexer, "_DEFAULT_MAX_TOTAL_BYTES", 64 * 1024 * 1024)
        loaded = indexer.CollectionIndex._load(db_path)
        assert loaded is not None
        assert not hasattr(loaded.snapshot, "_known_other_stamps")

    # A10: Tampered SQLite DB with `files(kind='other')` plus stray `records` or `schemas` row is rejected.
    _, db_tamper_rec = _private_db(tmp_path, "tamper-rec.sqlite")
    scan = _make_synthetic_scan(1, payload_chars=32)
    with cache_use_scope():
        indexer.CollectionIndex._save(
            db_tamper_rec, scan, "gen-1", other_stamps={"docs/plain.json": "1:9:10:1:1"}
        )
    with contextlib.closing(sqlite3.connect(db_tamper_rec)) as conn:
        conn.execute("UPDATE files SET kind = 'other' WHERE path = 'items/r00000.json'")
        conn.commit()
    with cache_use_scope():
        assert indexer.CollectionIndex._load(db_tamper_rec) is None

    _, db_tamper_schema = _private_db(tmp_path, "tamper-schema.sqlite")
    with cache_use_scope():
        indexer.CollectionIndex._save(db_tamper_schema, scan, "gen-1")
    with contextlib.closing(sqlite3.connect(db_tamper_schema)) as conn:
        conn.execute("UPDATE files SET kind = 'other' WHERE path = '_schemas/Item.schema.json'")
        conn.commit()
    with cache_use_scope():
        assert indexer.CollectionIndex._load(db_tamper_schema) is None


def test_incomplete_scan_never_persists_unscanned_records_as_kind_other_across_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B1: Unscanned previously known records after incomplete scans never save as kind='other'."""
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_dir))
    monkeypatch.setattr(indexer, "_REFRESH_SECONDS", 0.0)

    # 1. Temporary `total_byte_limit` overflow pushed out previously known records.
    col_budget = tmp_path / "col-budget"
    schema_p = _write_schema(col_budget / "_schemas", "Item", {"name": {"type": "string"}})
    rec_a = _write_record(col_budget, "items", "Item", "a", {"name": "Alpha"})
    rec_b = _write_record(col_budget, "items", "Item", "b", {"name": "Beta"})
    budget_limit = schema_p.stat().st_size + rec_a.stat().st_size + rec_b.stat().st_size + 512
    monkeypatch.setattr(indexer, "_DEFAULT_MAX_TOTAL_BYTES", budget_limit)

    server._set_root_dir(col_budget)
    with cache_use_scope():
        idx = indexer.index_for(col_budget, col_budget)
        v1 = idx.request(wait=10.0)
        assert v1.snapshot is not None and v1.snapshot.complete is True
        assert sorted(v1.records_by_path) == ["items/a.json", "items/b.json"]

        # Add `items/0_big.json` so `a.json` and `b.json` are skipped by `total_byte_limit`.
        big_p = _write_record(
            col_budget, "items", "Item", "0_big", {"name": "X" * (budget_limit - 100)}
        )
        v2 = idx.request(wait=10.0)
        assert v2.snapshot is not None and v2.snapshot.complete is False
        assert "items/a.json" not in v2.records_by_path
        assert "items/b.json" not in v2.records_by_path

        db_path = idx._database("default")
        assert db_path is not None
        with contextlib.closing(sqlite3.connect(db_path)) as conn:
            other_paths = {
                row[0] for row in conn.execute("SELECT path FROM files WHERE kind = 'other'")
            }
            assert "items/a.json" not in other_paths
            assert "items/b.json" not in other_paths
            assert conn.execute("SELECT complete FROM meta WHERE id = 1").fetchone() == (0,)
        loaded = indexer.CollectionIndex._load(db_path)
        assert loaded is not None
        assert loaded.generation == indexer._compute_generation(loaded.snapshot)

    # Delete `0_big.json` and restart: untouched `a.json` and `b.json` must recover completely.
    indexer._reset()
    big_p.unlink()
    with cache_use_scope():
        idx2 = indexer.index_for(col_budget, col_budget)
        v3 = idx2.request(wait=10.0)
        assert v3.snapshot is not None and v3.snapshot.complete is True
        assert v3.snapshot.problems == ()
        assert sorted(v3.records_by_path) == ["items/a.json", "items/b.json"]
        assert v3.other_stamps == {}
        v4 = idx2.request(wait=10.0)
        assert v4.snapshot is not None and v4.snapshot.complete is True
        assert sorted(v4.records_by_path) == ["items/a.json", "items/b.json"]

    # 2. Transient `directory_unreadable` (walked=False) must never hide records across restart.
    monkeypatch.setattr(indexer, "_DEFAULT_MAX_TOTAL_BYTES", 64 * 1024 * 1024)
    col_dir = tmp_path / "col-dir"
    _write_schema(col_dir / "_schemas", "Item", {"name": {"type": "string"}})
    for i in range(5):
        _write_record(col_dir, "items", "Item", f"r{i}", {"name": f"Item {i}"})

    server._set_root_dir(col_dir)
    with cache_use_scope():
        idx_d = indexer.index_for(col_dir, col_dir)
        vd1 = idx_d.request(wait=10.0)
        assert vd1.snapshot is not None and vd1.snapshot.complete is True
        assert len(vd1.records_by_path) == 5

        orig_scandir = os.scandir
        items_dir = (col_dir / "items").resolve()

        def fail_items_scandir(path: Any = ".") -> Any:
            if Path(path).resolve() == items_dir:
                raise PermissionError("simulated transient permission error")
            return orig_scandir(path)

        monkeypatch.setattr(os, "scandir", fail_items_scandir)
        vd2 = idx_d.request(wait=10.0)
        assert vd2.snapshot is not None and vd2.snapshot.complete is False
        assert any(p["code"] == "directory_unreadable" for p in vd2.snapshot.problems)
        db_dir = idx_d._database("default")
        assert db_dir is not None
        with contextlib.closing(sqlite3.connect(db_dir)) as conn:
            assert conn.execute("SELECT path FROM files WHERE kind = 'other'").fetchall() == []
        monkeypatch.setattr(os, "scandir", orig_scandir)

    indexer._reset()
    with cache_use_scope():
        vd3 = indexer.index_for(col_dir, col_dir).request(wait=10.0)
        assert vd3.snapshot is not None and vd3.snapshot.complete is True
        assert vd3.snapshot.problems == ()
        assert len(vd3.records_by_path) == 5

    # 3. Transient `file_unreadable` must never hide an untouched valid record across restart.
    col_file = tmp_path / "col-file"
    _write_schema(col_file / "_schemas", "Item", {"name": {"type": "string"}})
    _write_record(col_file, "items", "Item", "a", {"name": "Alpha"})
    _write_record(col_file, "items", "Item", "b", {"name": "Beta"})

    server._set_root_dir(col_file)
    with cache_use_scope():
        idx_f = indexer.index_for(col_file, col_file)
        vf1 = idx_f.request(wait=10.0)
        assert vf1.snapshot is not None and vf1.snapshot.complete is True
        assert sorted(vf1.records_by_path) == ["items/a.json", "items/b.json"]

        # Trigger a change on `a.json` while `b.json` fails `read_file` transiently.
        orig_read_file = indexer._LocalReader.read_file

        def fail_b_read(
            self: indexer._LocalReader, file: collection.CollectionFile, *, max_bytes: int
        ) -> bytes | None:
            if file.path == "items/b.json":
                return None
            return orig_read_file(self, file, max_bytes=max_bytes)

        monkeypatch.setattr(indexer._LocalReader, "read_file", fail_b_read)
        # Drop `b.json` from in-memory `_files` to force `read_file` on unchanged `b.json` stat.
        assert idx_f._view.snapshot is not None
        prior_files = dict(getattr(idx_f._view.snapshot, "_files", {}))
        prior_files.pop("items/b.json", None)
        idx_f._view = replace(
            idx_f._view, snapshot=replace(idx_f._view.snapshot, _files=prior_files)
        )
        _write_record(col_file, "items", "Item", "a", {"name": "Alpha v2"})
        vf2 = idx_f.request(wait=10.0)
        assert vf2.snapshot is not None and vf2.snapshot.complete is False
        assert any(
            p["path"] == "items/b.json" and p["code"] == "file_unreadable"
            for p in vf2.snapshot.problems
        )
        db_file = idx_f._database("default")
        assert db_file is not None
        with contextlib.closing(sqlite3.connect(db_file)) as conn:
            assert conn.execute("SELECT path FROM files WHERE kind = 'other'").fetchall() == []
        monkeypatch.setattr(indexer._LocalReader, "read_file", orig_read_file)

    indexer._reset()
    with cache_use_scope():
        vf3 = indexer.index_for(col_file, col_file).request(wait=10.0)
        assert vf3.snapshot is not None and vf3.snapshot.complete is True
        assert vf3.snapshot.problems == ()
        assert sorted(vf3.records_by_path) == ["items/a.json", "items/b.json"]


def test_admitted_non_softschema_files_preserve_cold_warm_restart_parity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B2: Conservatively admitted non-SoftSchema files keep cold == _load == post-restart parity."""
    cache_warm = tmp_path / "cache-warm"
    cache_cold = tmp_path / "cache-cold"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_warm))
    monkeypatch.setattr(indexer, "_REFRESH_SECONDS", 0.0)

    col = tmp_path / "col"
    _write_schema(col / "_schemas", "Item", {"name": {"type": "string"}})
    _write_record(col, "items", "Item", "r1", {"name": "One"})
    readme = col / "README.md"
    readme.write_text("# Overview\nThis repo mentions softschema in prose.\n", encoding="utf-8")
    cfg = col / "config.yaml"
    cfg.write_text("# softschema notes\nport: 8080\n", encoding="utf-8")
    plain_json = col / "plain.json"
    plain_json.write_text('{"hello": "world"}', encoding="utf-8")

    server._set_root_dir(col)
    with cache_use_scope():
        idx1 = indexer.index_for(col, col)
        v1 = idx1.request(wait=10.0)
        assert v1.snapshot is not None and v1.snapshot.complete is True
        assert set(v1.other_stamps) == {"plain.json"}
        known_cold = dict(getattr(v1.snapshot, "_known_stamps", {}))
        assert "README.md" in known_cold and "config.yaml" in known_cold
        assert "plain.json" not in known_cold

        db_path = idx1._database("default")
        assert db_path is not None
        with contextlib.closing(sqlite3.connect(db_path)) as conn:
            kinds = dict(conn.execute("SELECT path, kind FROM files").fetchall())
            assert kinds["plain.json"] == "other"
            assert kinds["README.md"] == "plain"
            assert kinds["config.yaml"] == "plain"

        loaded = indexer.CollectionIndex._load(db_path)
        assert loaded is not None
        assert loaded.generation == v1.generation
        assert loaded.generation == indexer._compute_generation(loaded.snapshot)
        assert loaded.other_stamps == v1.other_stamps
        assert getattr(loaded.snapshot, "_known_stamps", {}) == known_cold

    # Tampering a record or schema row to `kind='plain'` is rejected by `_load()` cross-table checks.
    _, db_tamper_plain = _private_db(tmp_path, "tamper-plain.sqlite")
    scan_plain = _make_synthetic_scan(1, payload_chars=32)
    with cache_use_scope():
        indexer.CollectionIndex._save(db_tamper_plain, scan_plain, "gen-plain")
    with contextlib.closing(sqlite3.connect(db_tamper_plain)) as conn:
        conn.execute("UPDATE files SET kind = 'plain' WHERE path = 'items/r00000.json'")
        conn.commit()
    with cache_use_scope():
        assert indexer.CollectionIndex._load(db_tamper_plain) is None

    # Restart: idle refresh hits warm fast path with 0 file reads, and post-edit matches cold scan.
    indexer._reset()
    read_paths: list[str] = []
    orig_read_file = indexer._LocalReader.read_file

    def spy_read(
        self: indexer._LocalReader, file: collection.CollectionFile, *, max_bytes: int
    ) -> bytes | None:
        read_paths.append(file.path)
        return orig_read_file(self, file, max_bytes=max_bytes)

    monkeypatch.setattr(indexer._LocalReader, "read_file", spy_read)
    with cache_use_scope():
        idx2 = indexer.index_for(col, col)
        v2 = idx2.request(wait=10.0)
        assert v2.generation == v1.generation
        assert read_paths == []

        # Edit `items/r1.json` after restart and compare against a fresh cold scan.
        _write_record(col, "items", "Item", "r1", {"name": "One Edited"})
        v3 = idx2.request(wait=10.0)
        assert v3.snapshot is not None
        assert "README.md" not in read_paths
        assert "config.yaml" not in read_paths

        # Edit `README.md` (still mentioning softschema, still non-SoftSchema): no spurious `added`.
        readme.write_text("# Overview v2\nStill mentions softschema.\n", encoding="utf-8")
        v4 = idx2.request(wait=10.0)
        assert v4.snapshot is not None
        assert v4.snapshot.added == ()
        assert "README.md" in v4.snapshot.changed
        warm_gen_4 = v4.generation
        warm_known_4 = dict(getattr(v4.snapshot, "_known_stamps", {}))
        warm_other_4 = dict(v4.other_stamps)

    monkeypatch.setattr(indexer._LocalReader, "read_file", orig_read_file)
    indexer._reset()
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_cold))
    with cache_use_scope():
        v_cold = indexer.index_for(col, col).request(wait=10.0)
        assert v_cold.snapshot is not None
        assert warm_gen_4 == v_cold.generation
        assert warm_known_4 == getattr(v_cold.snapshot, "_known_stamps", {})
        assert warm_other_4 == v_cold.other_stamps

    # Under `total_byte_limit`, cold scan and post-restart scan produce identical budgets & records.
    col_lim = tmp_path / "col-lim"
    _write_schema(col_lim / "_schemas", "Item", {"name": {"type": "string"}})
    rm_lim = col_lim / "README.md"
    rm_lim.write_text("# Readme\nMentions softschema. " + ("P" * 400) + "\n", encoding="utf-8")
    ra_lim = _write_record(col_lim, "items", "Item", "a", {"name": "A" * 200})
    _write_record(col_lim, "items", "Item", "b", {"name": "B" * 400})
    s_lim = col_lim / "_schemas" / "Item.schema.json"
    monkeypatch.setattr(
        indexer,
        "_DEFAULT_MAX_TOTAL_BYTES",
        rm_lim.stat().st_size + s_lim.stat().st_size + ra_lim.stat().st_size + 50,
    )
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "cache-lim"))
    indexer._reset()
    server._set_root_dir(col_lim)
    with cache_use_scope():
        vl1 = indexer.index_for(col_lim, col_lim).request(wait=10.0)
        assert vl1.snapshot is not None and vl1.snapshot.complete is False
        cold_records = sorted(vl1.records_by_path)
        cold_gen = vl1.generation
    indexer._reset()
    with cache_use_scope():
        vl2 = indexer.index_for(col_lim, col_lim).request(wait=10.0)
        assert vl2.snapshot is not None and vl2.snapshot.complete is False
        assert sorted(vl2.records_by_path) == cold_records
        assert vl2.generation == cold_gen


def test_unbound_errors_and_generation_update_when_all_schemas_complete_flips_under_byte_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B3: Deleting a file_too_large schema under total_byte_limit updates unbound errors, generation, and SQLite."""
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_dir))
    monkeypatch.setattr(indexer, "_REFRESH_SECONDS", 0.0)

    col = tmp_path / "col"
    big_schema = col / "_schemas" / "Big.schema.json"
    big_schema.parent.mkdir(parents=True)
    big_schema.write_text(
        json.dumps(
            {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "type": "object",
                "description": "X" * (1024 * 1024 + 128),
                "properties": {"id": {"type": "string"}},
                "x-softschema": {"contract": "test.probe:Co/v1"},
            }
        ),
        encoding="utf-8",
    )
    unrelated_schema = _write_schema(
        col / "schemas",
        "Unrelated",
        {"label": {"type": "string"}},
        contract="test.probe:Unrelated/v1",
    )
    c1 = _write_record(
        col,
        "companies",
        "Co",
        "c1",
        {"name": "Alpha"},
        schema_ref="",
        contract="test.probe:Co/v1",
    )
    _write_record(
        col,
        "companies",
        "Co",
        "c2_overflow",
        {"name": "O" * 3000},
        schema_ref="",
        contract="test.probe:Co/v1",
    )
    monkeypatch.setattr(
        indexer,
        "_DEFAULT_MAX_TOTAL_BYTES",
        max(c1.stat().st_size, unrelated_schema.stat().st_size) + 50,
    )

    server._set_root_dir(col)
    with cache_use_scope():
        idx = indexer.index_for(col, col)
        v1 = idx.request(wait=10.0)
        assert v1.snapshot is not None and v1.snapshot.complete is False
        assert v1.records_by_path["companies/c1.json"].errors == (
            {"kind": "schema_discovery_incomplete"},
        )

        # Delete failing schema while `complete` stays False and `snapshot.schemas` stays identical.
        big_schema.unlink()
        v2 = idx.request(wait=10.0)
        assert v2.snapshot is not None and v2.snapshot.complete is False
        assert [s.path for s in v2.snapshot.schemas] == ["schemas/Unrelated.schema.json"]
        assert v2.records_by_path["companies/c1.json"].errors == ({"kind": "schema_unbound"},)
        assert v2.generation != v1.generation
        assert v2.generation == indexer._compute_generation(v2.snapshot)

        db_path = idx._database("default")
        assert db_path is not None
        with contextlib.closing(sqlite3.connect(db_path)) as conn:
            row = conn.execute(
                "SELECT errors_json FROM records WHERE path = 'companies/c1.json'"
            ).fetchone()
            assert row is not None
            assert json.loads(row[0]) == [{"kind": "schema_unbound"}]
        monkeypatch.setattr(indexer, "_DEFAULT_MAX_TOTAL_BYTES", 64 * 1024 * 1024)
        loaded = indexer.CollectionIndex._load(db_path)
        assert loaded is not None
        loaded_c1 = next(r for r in loaded.snapshot.records if r.path == "companies/c1.json")
        assert loaded_c1.errors == ({"kind": "schema_unbound"},)
        assert loaded.generation == v2.generation


def test_schemas_first_first_unread_excludes_pass2_schema_problems(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B4: Pass-2 schema failures never receive misattributed or duplicate total_byte_limit problems."""
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_dir))

    # 1. Pass-1 hits total_byte_limit on `schemas/a_ok.schema.json`, Pass-2 sees `b_big.schema.json`
    #    fail with `file_too_large`, and `z_records/z1.json` is unread.
    col1 = tmp_path / "col1"
    a_ok = _write_schema(col1 / "schemas", "a_ok", {"name": {"type": "string"}})
    b_big = col1 / "schemas" / "b_big.schema.json"
    b_big.write_text(
        json.dumps(
            {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "type": "object",
                "description": "B" * (1024 * 1024 + 128),
                "properties": {"id": {"type": "string"}},
                "x-softschema": {"contract": "test.b4:Big/v1"},
            }
        ),
        encoding="utf-8",
    )
    c1 = _write_record(
        col1,
        "companies",
        "a_ok",
        "c1",
        {"name": "A" * 1500},
        schema_ref="../schemas/a_ok.schema.json",
    )
    _write_record(
        col1,
        "z_records",
        "a_ok",
        "z1",
        {"name": "Z" * 1500},
        schema_ref="../schemas/a_ok.schema.json",
    )
    monkeypatch.setattr(
        indexer, "_DEFAULT_MAX_TOTAL_BYTES", c1.stat().st_size + a_ok.stat().st_size - 10
    )

    server._set_root_dir(col1)
    with cache_use_scope():
        v1 = indexer.index_for(col1, col1).request(wait=10.0)
        assert v1.snapshot is not None and v1.snapshot.complete is False
        pairs1 = [(p["path"], p["code"]) for p in v1.snapshot.problems]
        assert ("z_records/z1.json", "total_byte_limit") in pairs1
        assert ("schemas/b_big.schema.json", "file_too_large") in pairs1
        assert ("schemas/b_big.schema.json", "total_byte_limit") not in pairs1

    # 2. Pass-2 itself hits `total_byte_limit` on `schemas/b_second.schema.json`: emit once, no dup.
    indexer._reset()
    col2 = tmp_path / "col2"
    a_ok2 = _write_schema(
        col2 / "schemas",
        "a_ok",
        {"name": {"type": "string"}, "pad": {"type": "string", "description": "A" * 400}},
    )
    b_sec = _write_schema(
        col2 / "schemas",
        "b_second",
        {"name": {"type": "string"}, "pad": {"type": "string", "description": "B" * 900}},
    )
    _write_schema(
        col2 / "schemas",
        "c_third",
        {"name": {"type": "string"}},
    )
    c2 = _write_record(
        col2,
        "companies",
        "a_ok",
        "c1",
        {"name": "A" * 300},
        schema_ref="../schemas/a_ok.schema.json",
    )
    # Pass 1 fits c1 only (stops on `a_ok`); Pass 2 fits `a_ok` only (stops on `b_second`).
    budget2 = max(c2.stat().st_size, a_ok2.stat().st_size) + 50
    assert budget2 < c2.stat().st_size + a_ok2.stat().st_size
    assert budget2 < a_ok2.stat().st_size + b_sec.stat().st_size
    monkeypatch.setattr(indexer, "_DEFAULT_MAX_TOTAL_BYTES", budget2)

    server._set_root_dir(col2)
    with cache_use_scope():
        v2 = indexer.index_for(col2, col2).request(wait=10.0)
        assert v2.snapshot is not None and v2.snapshot.complete is False
        pairs2 = [(p["path"], p["code"]) for p in v2.snapshot.problems]
        assert pairs2 == [("schemas/b_second.schema.json", "total_byte_limit")]


def test_discover_explicit_schemas_reuses_prefetched_large_file_without_double_counting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B7: `_discover_explicit_schemas()` reuses full `>SNIFF_BYTES` prefetched bytes with 0 extra reads."""
    col = tmp_path / "col"
    _write_schema(
        col / ".hidden" / "schemas",
        "Secret",
        {"title": {"type": "string"}},
        contract="test.b7:Secret/v1",
    )
    data_dir = col / "data"
    data_dir.mkdir(parents=True)
    sorted_path = data_dir / "sorted_hidden.json"
    sorted_json = json.dumps(
        {
            "a_padding": "P" * 7800,
            "data": {"id": "Secret:1", "title": "Hidden"},
            "softschema": {
                "contract": "test.b7:Secret/v1",
                "envelope": "data",
                "schema": "../.hidden/schemas/Secret.schema.json",
                "status": "enforced",
            },
        },
        sort_keys=True,
    )
    sorted_path.write_text(sorted_json, encoding="utf-8")
    expected_size = sorted_path.stat().st_size
    assert indexer.SNIFF_BYTES < expected_size <= indexer.POINTER_BYTES

    read_verified_paths: list[str] = []
    read_prefix_paths: list[str] = []
    orig_read_verified = indexer._read_verified
    orig_read_prefix = indexer._read_prefix

    def spy_verified(path: Path, status: os.stat_result, limit: int) -> bytes:
        read_verified_paths.append(path.name)
        return orig_read_verified(path, status, limit)

    def spy_prefix(path: Path, status: os.stat_result, limit: int) -> bytes:
        read_prefix_paths.append(path.name)
        return orig_read_prefix(path, status, limit)

    monkeypatch.setattr(indexer, "_read_verified", spy_verified)
    monkeypatch.setattr(indexer, "_read_prefix", spy_prefix)

    ignore, ignore_id = indexer.make_collection_ignore_filter(col, col)
    reader = indexer._LocalReader(
        col,
        col,
        ignore=ignore,
        ignore_id=ignore_id,
        stop=threading.Event(),
        on_check=lambda: None,
    )
    listing = reader.list_files(max_entries=100)
    listed_paths = {item.path for item in listing.files}
    assert ".hidden/schemas/Secret.schema.json" in listed_paths
    assert "data/sorted_hidden.json" in listed_paths
    assert read_verified_paths == []
    assert read_prefix_paths == []
    assert reader._prefetched_bytes == expected_size
    assert reader._prefetched_bytes == sum(len(raw) for _, raw in reader._prefetched.values())


def test_read_prefix_enforces_regular_file_and_stat_fingerprint(tmp_path: Path) -> None:
    """C3: `indexer._read_prefix` rejects non-regular descriptors and stale stat fingerprints."""
    regular = tmp_path / "item.json"
    regular.write_bytes(b'{"softschema":{"contract":"ex:A/v1"}}')
    st_initial = regular.stat()
    assert indexer._read_prefix(regular, st_initial, 16) == b'{"softschema":{"'

    # Replacing the file changes its inode/size fingerprint; `_read_prefix` must fail closed.
    replacement = tmp_path / "item.json.new"
    replacement.write_bytes(b'{"softschema":{"contract":"ex:B/v1"},"extra":12345}')
    replacement.replace(regular)
    with pytest.raises(OSError, match="file changed during scan"):
        indexer._read_prefix(regular, st_initial, 64)

    # Non-regular descriptors (FIFO with active writer, or directory) must be rejected.
    fifo = tmp_path / "pipe.json"
    os.mkfifo(fifo)
    fifo_status = fifo.stat()
    keeper_fd = os.open(fifo, os.O_RDWR | os.O_NONBLOCK)
    try:
        os.write(keeper_fd, b'{"softschema":{"contract":"ex:A/v1"}}')
        with pytest.raises(OSError, match="file changed during scan"):
            indexer._read_prefix(fifo, fifo_status, 64)
    finally:
        os.close(keeper_fd)

    subdir = tmp_path / "dir_target"
    subdir.mkdir()
    with pytest.raises(OSError, match="file changed during scan"):
        indexer._read_prefix(subdir, subdir.stat(), 64)


@pytest.mark.parametrize(
    "tamper_kind",
    [
        "uppercase_external_md",
        "complete_2",
        "complete_neg1",
        "size_negative",
        "schema_denied_dotgit",
        "schema_denied_upper_dotgit",
        "schema_denied_upper_node_modules",
        "schema_non_schema_name",
        "schema_bare_dot_suffix",
    ],
)
def test_load_rejects_case_bypass_and_tampered_meta_size_schema_paths(
    tmp_path: Path, tamper_kind: str
) -> None:
    """C1 & C4: `_load()` rejects uppercase denied external `.md`, bogus `meta.complete`, negative `files.size`, and bad `schemas.path`."""
    from metabrowser.builtin_plugins.softschema import source as ss_source

    if tamper_kind == "uppercase_external_md":
        col = tmp_path / "col"
        (col / "node_modules").mkdir(parents=True)
        (col / "node_modules" / "secret.md").write_text(
            "---\na: 1\n---\nSECRET\n", encoding="utf-8"
        )
        assert (
            ss_source._read_external_markdown_body(col, col, "NODE_MODULES/secret.md", 65536)
            is None
        )

    _, db_path = _private_db(tmp_path, f"tamper-{tamper_kind}.sqlite")
    scan = _make_synthetic_scan(1, payload_chars=32)
    with cache_use_scope():
        indexer.CollectionIndex._save(db_path, scan, "gen-ok")
        assert indexer.CollectionIndex._load(db_path) is not None

    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        if tamper_kind == "uppercase_external_md":
            conn.execute(
                "UPDATE records SET path = 'NODE_MODULES/secret.md', body_external = 1 "
                "WHERE path = 'items/r00000.json'"
            )
            conn.execute(
                "UPDATE files SET path = 'NODE_MODULES/secret.md' WHERE path = 'items/r00000.json'"
            )
        elif tamper_kind == "complete_2":
            conn.execute("UPDATE meta SET complete = 2")
        elif tamper_kind == "complete_neg1":
            conn.execute("UPDATE meta SET complete = -1")
        elif tamper_kind == "size_negative":
            conn.execute("UPDATE files SET size = -999 WHERE path = 'items/r00000.json'")
        else:
            bad_schema = {
                "schema_denied_dotgit": ".git/evil.schema.json",
                "schema_denied_upper_dotgit": ".GIT/evil.schema.json",
                "schema_denied_upper_node_modules": "NODE_MODULES/pkg/evil.schema.json",
                "schema_non_schema_name": "schemas/not_a_schema.json",
                "schema_bare_dot_suffix": "schemas/.schema.json",
            }[tamper_kind]
            assert (
                conn.execute(
                    "UPDATE schemas SET path = ? WHERE path = '_schemas/Item.schema.json'",
                    (bad_schema,),
                ).rowcount
                == 1
            )
            assert (
                conn.execute(
                    "UPDATE files SET path = ? WHERE path = '_schemas/Item.schema.json'",
                    (bad_schema,),
                ).rowcount
                == 1
            )
            assert (
                conn.execute(
                    "UPDATE records SET schema_path = ? WHERE schema_path = '_schemas/Item.schema.json'",
                    (bad_schema,),
                ).rowcount
                == 1
            )
        conn.commit()

    with cache_use_scope():
        assert indexer.CollectionIndex._load(db_path) is None
