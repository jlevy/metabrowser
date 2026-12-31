"""Tests for SoftSchema's normalized SQLite cache, LOCAL_SQLITE_POOL parity, progress, and teardown."""

from __future__ import annotations

import asyncio
import contextlib
import json
import sqlite3
import stat
import threading
import time
import warnings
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
        assert conn.execute("SELECT vacuumed_gen FROM meta WHERE id = 1").fetchone() == (gen,)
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
    """Bulk builds and deletion churn trigger bounded VACUUM once; routine saves skip VACUUM."""
    _, db_path = _private_db(tmp_path, "hygiene.sqlite")
    monkeypatch.setattr(indexer, "SOFTSCHEMA_VACUUM_MIN_ROWS", 10)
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
        # 1. Initial bulk build (>= 10 rows) -> runs VACUUM once and records `vacuumed_gen`.
        indexer.CollectionIndex._save(db_path, scan12, "gen-bulk")
        assert len(vacuum_calls) == 1
        assert checkpoint_calls == []

        # 2. Routine 1-row save -> skips VACUUM and skips checkpoint.
        indexer.CollectionIndex._save(db_path, scan13, "gen-plus1")
        assert len(vacuum_calls) == 1
        assert checkpoint_calls == []

        # 3. Medium write (4+ rows added, below delete-vacuum threshold) -> passive_checkpoint runs!
        scan17 = _make_synthetic_scan(17, payload_chars=64)
        indexer.CollectionIndex._save(db_path, scan17, "gen-plus4")
        assert len(vacuum_calls) == 1
        assert len(checkpoint_calls) == 1

        # 4. Significant deletion churn (13 rows deleted >= 5) -> runs VACUUM once!
        indexer.CollectionIndex._save(db_path, scan4, "gen-shrink")
        assert len(vacuum_calls) == 2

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
        # The 3 normal records persist; the >256 KiB cell is skipped and `complete` becomes False.
        assert len(loaded.snapshot.records) == 3
        assert loaded.snapshot.complete is False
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
                assert await asyncio.to_thread(in_read.wait, 10)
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

            async def cancelling_scan(_f: Any, _r: Any) -> indexer.CollectionVersion:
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
