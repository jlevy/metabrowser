"""Exercise SoftSchema discovery, projection, routes, and invariants."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest
from softschema import collection
from starlette.applications import Starlette
from starlette.testclient import TestClient

from metabrowser import server
from metabrowser.builtin_plugins.softschema import indexer, offer, source
from metabrowser.plugin_loader.static_assets import build_plugin_routes
from metabrowser.source import resolve_session_identity
from metabrowser.table_source import Budget, TableQuery


def _schema(
    root: Path,
    name: str,
    props: dict[str, Any],
    *,
    title: str | None = None,
    defs: dict[str, Any] | None = None,
    required: list[str] | None = None,
    contract: str | None = None,
    extra_softmeta: dict[str, Any] | None = None,
) -> None:
    marker: dict[str, Any] = {"contract": contract or f"test.collection:{name}/v1"}
    if extra_softmeta:
        marker.update(extra_softmeta)
    doc: dict[str, Any] = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": {"id": {"type": "string"}, **props}
        if "id" not in props and required is None
        else props,
        "required": required if required is not None else ["id", *props],
        "x-softschema": marker,
    }
    if title is not None:
        doc["title"] = title
    if defs:
        doc["$defs"] = defs
    (root / f"{name}.schema.json").write_text(json.dumps(doc))


def _record(
    root: Path,
    folder: str,
    name: str,
    key: str,
    values: dict[str, Any],
    *,
    schema_ref: str | None = None,
    contract: str | None = None,
    include_id: bool = True,
) -> None:
    directory = root / folder if folder else root
    directory.mkdir(parents=True, exist_ok=True)
    payload = {"id": f"{name}:{key}", **values} if include_id else dict(values)
    meta: dict[str, Any] = {
        "contract": contract or f"test.collection:{name}/v1",
        "envelope": "data",
        "status": "enforced",
    }
    if schema_ref is None:
        depth = len(Path(folder).parts) if folder else 0
        prefix = "../" * depth
        meta["schema"] = f"{prefix}contracts/{name}.schema.json"
    elif schema_ref:
        meta["schema"] = schema_ref
    (directory / f"{key}.json").write_text(json.dumps({"softschema": meta, "data": payload}))


def _api_file(path: str) -> dict[str, Any]:
    request = Mock(spec=["query_params", "headers"])
    request.query_params = {"path": path}
    request.headers = {}
    response = asyncio.run(server.api_file(request))
    return json.loads(bytes(response.body))


def test_collection_reports_discovery_before_the_index_is_ready(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    server._set_root_dir(tmp_path)
    contracts = tmp_path / "contracts"
    contracts.mkdir()
    _schema(contracts, "Person", {"name": {"type": "string"}})
    _record(tmp_path, "people", "Person", "ada", {"name": "Ada Lovelace"})
    reached_record = threading.Event()
    resume = threading.Event()
    scan_reader = collection.scan_collection_reader

    def isolated_database(_index: indexer.CollectionIndex, _ignore_id: str = "default") -> Path:
        return tmp_path / ".snapshot.sqlite"

    monkeypatch.setattr(indexer.CollectionIndex, "_database", isolated_database)

    def paused_scan(reader: Any, **kwargs: Any) -> collection.CollectionScan:
        if getattr(reader, "focus_prefix", ""):
            # Skip focused provisional publication here so we observe pure discovery progress.
            return scan_reader(reader, **kwargs)
        original_list = reader.list_files

        def pausing_list(*, max_entries: int) -> Any:
            listing = original_list(max_entries=max_entries)
            reached_record.set()
            assert resume.wait(10), "test did not release the scanner"
            return listing

        reader.list_files = pausing_list
        return scan_reader(reader, **kwargs)

    monkeypatch.setattr(collection, "scan_collection_reader", paused_scan)
    plugins = [p for p in server._LOADED_PLUGINS if p.name == "softschema"]
    route = "/api/plugin/softschema/collection"
    with TestClient(Starlette(routes=build_plugin_routes(plugins))) as client:
        try:
            started = client.get(route, params={"path": "people"})
            assert started.json()["state"] == "indexing"
            assert reached_record.wait(10), "scanner did not reach the record"
            progress = client.get(route, params={"path": "people"}).json()
            assert progress["state"] == "indexing"
            assert progress["paths_checked"] > 0
        finally:
            resume.set()
        ready = client.get(route, params={"path": "people", "wait": "1"}).json()
        assert ready["state"] == "ready"
        assert ready["paths_checked"] >= progress["paths_checked"]
        assert ready["tables"][0]["count"] == 1


def test_working_tree_collection_links_encode_filename_identity(tmp_path: Path) -> None:
    server._set_root_dir(tmp_path)
    contracts = tmp_path / "contracts"
    contracts.mkdir()
    _schema(contracts, "Person", {"name": {"type": "string"}})
    _record(tmp_path, "people", "Person", "percent%0a", {"name": "Ada"})
    plugins = [p for p in server._LOADED_PLUGINS if p.name in ("table", "softschema")]
    params = {"path": "people", "table": "test.collection:Person/v1", "wait": "1"}
    with TestClient(Starlette(routes=build_plugin_routes(plugins))) as client:
        page = client.get("/api/plugin/table/rows", params=params)
        assert page.status_code == 200, page.json()
        row = page.json()["rows"][0]
        reply = client.get("/api/plugin/table/record", params={**params, "key": row["key"]})
        assert reply.status_code == 200, reply.json()
        identity = reply.json()["source_path"]
        assert identity != "people/percent%0a.json"
        assert resolve_session_identity(identity) == tmp_path / "people/percent%0a.json"


def test_folder_tables_link_across_scopes_and_keep_current_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    server._set_root_dir(tmp_path)
    contracts = tmp_path / "contracts"
    contracts.mkdir()
    _schema(contracts, "Person", {"name": {"type": "string"}})
    _schema(contracts, "Order", {"buyer": {"type": "string"}, "seller": {"type": "string"}})
    _record(tmp_path, "people", "Person", "ada", {"name": "Ada Lovelace"})
    _record(tmp_path, "people", "Person", "grace", {"name": "Grace Hopper"})
    _record(tmp_path, "orders", "Order", "one", {"buyer": "Person:ada", "seller": "Person:grace"})
    _record(tmp_path, "orders", "Order", "two", {"buyer": "Person:grace", "seller": "Person:ada"})

    plugins = [p for p in server._LOADED_PLUGINS if p.name in ("table", "softschema")]
    with TestClient(Starlette(routes=build_plugin_routes(plugins))) as client:
        overview = client.get(
            "/api/plugin/softschema/collection", params={"path": "people", "wait": "1"}
        )
        assert overview.status_code == 200, overview.json()
        assert overview.json()["root"] == ""
        assert overview.json()["state"] == "ready"
        assert overview.json()["tables"] == [
            {
                "count": 2,
                "id": "test.collection:Person/v1",
                "label": "Person/v1",
                "schema_path": "contracts/Person.schema.json",
                "state_counts": {"valid": 2},
            }
        ]

        person = {"path": "people", "table": "test.collection:Person/v1"}
        rows = client.get("/api/plugin/table/rows", params=person).json()
        ada = rows["rows"][0]
        detail = client.get("/api/plugin/table/record", params={**person, "key": ada["key"]}).json()
        assert detail["label"] == "Ada Lovelace"
        assert detail["source_path"] == "people/ada.json"
        assert [
            (ref["fields"], ref["count"], ref["table_label"]) for ref in detail["referenced_by"]
        ] == [
            (["buyer"], 1, "Order/v1"),
            (["seller"], 1, "Order/v1"),
        ]
        incoming = client.get(
            "/api/plugin/table/rows",
            params={
                "path": "",
                "table": "test.collection:Order/v1",
                "via": json.dumps([["seller"], ["id"]]),
                "ref": f"test.collection:Person/v1:{ada['key']}",
            },
        )
        assert incoming.status_code == 200, incoming.json()
        assert incoming.json()["count"] == 1
        assert incoming.json()["rows"][0]["cells"]["seller"]["ref"]["label"] == "Ada Lovelace"
        assert (
            incoming.json()["generation"] == detail["generation"] == overview.json()["generation"]
        )

        monkeypatch.setattr(indexer, "_REFRESH_SECONDS", 0)
        unchanged = client.get(
            "/api/plugin/softschema/collection", params={"path": "people", "wait": "1"}
        ).json()
        assert unchanged["generation"] == overview.json()["generation"]

        _record(tmp_path, "people", "Person", "ada", {"name": "Ada Byron"})
        refresh = client.get(
            "/api/plugin/softschema/collection", params={"path": "people", "wait": "1"}
        ).json()
        assert refresh["generation"] != unchanged["generation"]
        updated = client.get("/api/plugin/table/record", params={**person, "key": ada["key"]})
        assert updated.json()["label"] == "Ada Byron"


@pytest.mark.parametrize("bound", [True, False])
def test_table_fields_use_only_schemas_bound_to_its_records(tmp_path: Path, bound: bool) -> None:
    server._set_root_dir(tmp_path)
    contracts = tmp_path / "contracts"
    contracts.mkdir()
    contract = "test.collection:Person/v1"
    definitions = {
        "00-unused": {
            "name": {"type": "integer", "title": "Unused name"},
            "ghost": {"type": "string"},
        },
        "Person": {"name": {"type": "string", "title": "Bound name"}},
        "Zebra": {"note": {"type": "string", "title": "Bound note"}},
    }
    for name, props in definitions.items():
        (contracts / f"{name}.schema.json").write_text(
            json.dumps(
                {
                    "type": "object",
                    "properties": {"id": {"type": "string"}, **props},
                    "x-softschema": {"contract": contract},
                }
            )
        )
    people = tmp_path / "people"
    people.mkdir()
    for name, values in [("Person", {"name": "Ada"}), ("Zebra", {"note": "Extra field"})]:
        pointer = name if bound else "missing"
        (people / f"{name}.json").write_text(
            json.dumps(
                {
                    "softschema": {
                        "contract": contract,
                        "schema": f"../contracts/{pointer}.schema.json",
                        "envelope": "data",
                    },
                    "data": {"id": f"person:{name}", **values},
                }
            )
        )
    plugins = [p for p in server._LOADED_PLUGINS if p.name in ("table", "softschema")]
    with TestClient(Starlette(routes=build_plugin_routes(plugins))) as client:
        answer = client.get(
            "/api/plugin/table/schema",
            params={"path": "", "table": contract, "wait": "1"},
        )
        assert answer.status_code == 200, answer.text
        fields = {field["name"]: field for field in answer.json()["fields"]}
        assert "ghost" not in fields
        assert fields["name"]["type"] == "text"
        assert fields["name"]["title"] == ("Bound name" if bound else None)
        assert fields["note"]["title"] == ("Bound note" if bound else None)


def test_quick_search_matches_numeric_boolean_and_date_fields(tmp_path: Path) -> None:
    server._set_root_dir(tmp_path)
    contracts = tmp_path / "contracts"
    contracts.mkdir()
    _schema(
        contracts,
        "Metric",
        {
            "name": {"type": "string"},
            "score": {"type": "integer"},
            "ratio": {"type": "number"},
            "active": {"type": "boolean"},
        },
    )
    _record(
        tmp_path,
        "metrics",
        "Metric",
        "ada",
        {"name": "Ada", "score": 42, "ratio": 3.5, "active": True},
    )
    _record(
        tmp_path,
        "metrics",
        "Metric",
        "bob",
        {"name": "Bob", "score": 7, "ratio": 1.25, "active": False},
    )
    plugins = [p for p in server._LOADED_PLUGINS if p.name in ("table", "softschema")]
    base = {"path": "metrics", "table": "test.collection:Metric/v1", "wait": "1"}
    with TestClient(Starlette(routes=build_plugin_routes(plugins))) as client:
        for query, expected_names in (
            ("42", ["Ada"]),
            ("1.25", ["Bob"]),
            ("true", ["Ada"]),
            ("false", ["Bob"]),
            ("Ada", ["Ada"]),
        ):
            answer = client.get("/api/plugin/table/rows", params={**base, "q": query})
            assert answer.status_code == 200, answer.text
            body = answer.json()
            assert {"name", "score", "ratio", "active"} <= set(body["searched"])
            assert [row["cells"]["name"] for row in body["rows"]] == expected_names


# ── Honest Zero-Interference Discovery & Offer Invariants ──────────────


def test_offer_excludes_schema_files_prose_and_bare_schema_folders(tmp_path: Path) -> None:
    # 1. Bare `schemas/` directory with compiled x-softschema and zero records.
    bare = tmp_path / "bare"
    (bare / "schemas").mkdir(parents=True)
    (bare / "schemas" / "item.schema.yaml").write_text(
        "$schema: https://json-schema.org/draft/2020-12/schema\n"
        "x-softschema:\n  contract: ex:Item/v1\n"
        "properties:\n  name:\n    type: string\n"
    )
    (bare / "schemas" / "plain.schema.json").write_text(
        '{"$schema":"https://json-schema.org/draft/2020-12/schema","type":"object"}'
    )
    assert offer.offers_collection(bare, tmp_path) is False

    # 2. Direct schema files and false-positive YAML/JSON/Markdown prose.
    noisy = tmp_path / "noisy"
    noisy.mkdir()
    (noisy / "widget.schema.YAML").write_text("x-softschema:\n  contract: ex:Widget/v1\n")
    (noisy / "package.json").write_text('{"dependencies":{"softschema":"0.1.0"}}')
    (noisy / "notes.json").write_text(r'{"desc":"talks about \"softschema\": keys"}')
    (noisy / "config.yaml").write_text(
        "x-softschema:\n  contract: ex:A/v1\nnested:\n  softschema: 1\n"
    )
    (noisy / "doc.md").write_text("# No frontmatter\nsoftschema: ex:Doc/v1\n")
    (noisy / "closed.md").write_text("---\ntitle: Plain\n---\nsoftschema: ex:Doc/v1\n")
    assert offer.offers_collection(noisy, tmp_path) is False

    # 3. Strict top-level key boundary checks.
    assert offer.has_schema_marker(".json", b'{"data":{"a":1},"softschema":{"contract":"a:B/v1"}}')
    assert not offer.has_schema_marker(".json", b'{"nested":{"softschema":{"contract":"a:B/v1"}}}')
    assert not offer.has_schema_marker(".json", b'{"x-softschema":{"contract":"a:B/v1"}}')
    assert offer.has_schema_marker(".yaml", b"---\n# comment\nsoftschema:\n  contract: a:B/v1\n")
    assert not offer.has_schema_marker(".yaml", b"  softschema: a:B/v1\n")
    assert not offer.has_schema_marker(".yaml", b"softschema_version: 1\n")
    assert offer.has_schema_marker(".md", b"\xef\xbb\xbf---\nsoftschema: a:B/v1\n---\n# Hi\n")
    assert not offer.has_schema_marker(".md", b"---\ntitle: Hi\n...\nsoftschema: a:B/v1\n")


def test_offer_discovers_sharded_directories_without_importing_schema_libs(tmp_path: Path) -> None:
    sharded = tmp_path / "sharded"
    sharded.mkdir()
    for idx in range(120):
        sub = sharded / f"E{idx:03d}"
        sub.mkdir()
        (sub / "2026-01.yaml").write_text(
            "softschema:\n  contract: ex:Month/v1\n  schema: ../../_schemas/month.schema.yaml\nentity_id: E1\n"
        )
    (tmp_path / "_schemas").mkdir()
    (tmp_path / "_schemas" / "month.schema.yaml").write_text(
        "type: object\nx-softschema:\n  contract: ex:Month/v1\n"
    )
    assert offer.offers_collection(sharded, tmp_path) is True
    assert offer.collection_root(sharded, tmp_path) == tmp_path.resolve()

    # Subprocess invariant: offers + root resolution never import softschema/jsonschema/ruamel.
    script = (
        "import sys; from pathlib import Path; "
        "from metabrowser.builtin_plugins.softschema import offer; "
        "root = Path(sys.argv[1]); sharded = root / 'sharded'; "
        "assert offer.offers_collection(sharded, root) is True; "
        "assert offer.collection_root(sharded, root) == root.resolve(); "
        "assert offer.offers_record_file(b'softschema: ex:A/v1\\n', '.yaml') is True; "
        "assert offer.offers_schema_file(b'$schema: https://json-schema.org/draft/2020-12/schema\\nproperties: {}\\n', '.yaml') is True; "
        "assert 'softschema' not in sys.modules; "
        "assert 'jsonschema' not in sys.modules; "
        "assert 'ruamel' not in sys.modules"
    )
    proc = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr


def test_has_collection_is_scope_honest_for_empty_sibling_folders(tmp_path: Path) -> None:
    server._set_root_dir(tmp_path)
    contracts = tmp_path / "contracts"
    contracts.mkdir()
    _schema(contracts, "Person", {"name": {"type": "string"}})
    _record(tmp_path, "people", "Person", "ada", {"name": "Ada"})
    sibling = tmp_path / "docs"
    sibling.mkdir()
    (sibling / "notes.md").write_text("# Plain docs\n")

    idx = indexer.index_for(tmp_path, tmp_path)
    version = idx.request(wait=10.0)
    assert version.snapshot is not None

    assert indexer.has_collection(tmp_path) is True
    assert indexer.has_collection(tmp_path / "people") is True
    assert indexer.has_collection(sibling) is False
    assert offer.offers_collection(sibling, tmp_path) is False


def test_gitignored_subtree_scans_honestly_when_opened_directly(tmp_path: Path) -> None:
    server._set_root_dir(tmp_path)
    (tmp_path / ".gitignore").write_text("runs/\n")
    store = tmp_path / "runs" / "local" / "store"
    (store / "_schemas").mkdir(parents=True)
    (store / ".gitignore").write_text("ignored_sub/\n")
    _schema(store / "_schemas", "Item", {"name": {"type": "string"}})
    _record(
        store,
        "items",
        "Item",
        "one",
        {"name": "Visible"},
        schema_ref="../_schemas/Item.schema.json",
    )
    _record(
        store,
        "ignored_sub",
        "Item",
        "two",
        {"name": "Nested Ignored"},
        schema_ref="../_schemas/Item.schema.json",
    )

    # Root must NOT falsely offer because `runs/` is gitignored from root.
    assert offer.offers_collection(tmp_path, tmp_path) is False
    # Explicitly opened gitignored subtree and its child subfolder MUST offer & scan!
    assert offer.offers_collection(store, tmp_path) is True
    assert offer.offers_collection(store / "items", tmp_path) is True
    assert offer.collection_root(store / "items", tmp_path) == store.resolve()

    _, root_id = offer.make_collection_ignore_filter(tmp_path, tmp_path)
    _, store_id = offer.make_collection_ignore_filter(store, tmp_path)
    assert root_id == "default"
    assert store_id == "scoped-default"

    idx = indexer.index_for(store, tmp_path)
    assert idx._database("default") != idx._database("scoped-default")

    plugins = [p for p in server._LOADED_PLUGINS if p.name in ("table", "softschema")]
    with TestClient(Starlette(routes=build_plugin_routes(plugins))) as client:
        res = client.get(
            "/api/plugin/softschema/describe",
            params={"path": "runs/local/store/items", "wait": "1"},
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["ignore_scope"] == "scoped-default"
        assert body["root"] == "runs/local/store"
        assert body["summary"]["total_records"] == 1
        assert body["tables"][0]["state_counts"] == {"valid": 1}


def test_explicit_hidden_schema_pointer_binds_without_opening_dot_traversal(
    tmp_path: Path,
) -> None:
    server._set_root_dir(tmp_path)
    hidden_schemas = tmp_path / ".state" / "schemas"
    hidden_schemas.mkdir(parents=True)
    _schema(hidden_schemas, "Widget", {"name": {"type": "string"}})
    _record(
        tmp_path,
        "widgets",
        "Widget",
        "w1",
        {"name": "Sprocket"},
        schema_ref="../.state/schemas/Widget.schema.json",
    )
    # An unrelated dot-directory record must NEVER be walked.
    _record(
        tmp_path,
        ".secret",
        "Widget",
        "s1",
        {"name": "Secret"},
        schema_ref="../.state/schemas/Widget.schema.json",
    )

    assert offer.collection_root(tmp_path / "widgets", tmp_path) == tmp_path.resolve()
    plugins = [p for p in server._LOADED_PLUGINS if p.name in ("table", "softschema")]
    with TestClient(Starlette(routes=build_plugin_routes(plugins))) as client:
        desc = client.get(
            "/api/plugin/softschema/describe", params={"path": "widgets", "wait": "1"}
        )
        assert desc.status_code == 200, desc.text
        body = desc.json()
        assert body["summary"]["total_records"] == 1
        assert body["tables"][0]["state_counts"] == {"valid": 1}
        assert body["tables"][0]["schema_path"] == ".state/schemas/Widget.schema.json"


def test_focused_folder_first_cold_publication_publishes_provisional_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    server._set_root_dir(tmp_path)
    contracts = tmp_path / "contracts"
    contracts.mkdir()
    _schema(contracts, "Item", {"name": {"type": "string"}})
    _record(tmp_path, "fast", "Item", "f1", {"name": "Fast One"})
    _record(tmp_path, "slow", "Item", "s1", {"name": "Slow One"})

    focused_published = threading.Event()
    release_full = threading.Event()
    real_scan = collection.scan_collection_reader

    def isolated_db(_index: indexer.CollectionIndex, _ignore_id: str = "default") -> Path:
        return tmp_path / ".focused-test.sqlite"

    monkeypatch.setattr(indexer.CollectionIndex, "_database", isolated_db)

    def staged_scan(reader: Any, **kwargs: Any) -> collection.CollectionScan:
        if getattr(reader, "focus_prefix", ""):
            result = real_scan(reader, **kwargs)
            return result
        focused_published.set()
        assert release_full.wait(10), "test did not release full scan"
        return real_scan(reader, **kwargs)

    monkeypatch.setattr(collection, "scan_collection_reader", staged_scan)

    idx = indexer.index_for(tmp_path, tmp_path)
    try:
        idx.request(wait=None, focus_prefix="fast")
        assert focused_published.wait(10), "focused scan did not finish before full scan"
        provisional = idx.request(wait=None, focus_prefix="fast")
        assert provisional.indexing is True
        assert provisional.provisional is True
        assert provisional.generation.startswith("p-")
        assert provisional.snapshot is not None
        assert [rec.path for rec in provisional.snapshot.records] == ["fast/f1.json"]
        assert provisional.snapshot.records[0].state == "valid"
    finally:
        release_full.set()

    final = idx.request(wait=10.0)
    assert final.indexing is False
    assert final.provisional is False
    assert final.snapshot is not None
    assert sorted(rec.path for rec in final.snapshot.records) == ["fast/f1.json", "slow/s1.json"]


# ── Schema Projection, Ordering, Refs, and Edge Cases ──────────────────


def test_schema_resolves_defs_refs_nullable_unions_and_scalar_lists(tmp_path: Path) -> None:
    server._set_root_dir(tmp_path)
    contracts = tmp_path / "contracts"
    contracts.mkdir()
    _schema(
        contracts,
        "Entry",
        {
            "entry_id": {"type": "string", "title": "Entry ID"},
            "confidence_level": {"$ref": "#/$defs/ConfidenceLevel"},
            "optional_status": {
                "anyOf": [{"$ref": "#/$defs/ConfidenceLevel"}, {"type": "null"}],
                "title": "Optional Confidence",
            },
            "score": {"anyOf": [{"type": "number"}, {"type": "null"}]},
            "tags": {
                "type": "array",
                "items": {"type": "string", "enum": ["alpha", "beta", "gamma"]},
            },
            "ranks": {"type": "array", "items": {"type": "integer"}},
            "nested": {"$ref": "#/$defs/NestedNode"},
        },
        defs={
            "ConfidenceLevel": {
                "type": "string",
                "title": "ConfidenceLevel",
                "description": "Three-tier confidence scale.",
                "enum": ["HIGH", "MEDIUM", "LOW"],
            },
            "NestedNode": {
                "type": "object",
                "properties": {
                    "inner_only": {"type": "string"},
                    "self_cycle": {"$ref": "#/$defs/NestedNode"},
                },
            },
        },
        required=["entry_id", "confidence_level"],
        title="Entry Record",
    )
    _record(
        tmp_path,
        "entries",
        "Entry",
        "e1",
        {
            "entry_id": "E1",
            "confidence_level": "HIGH",
            "optional_status": "MEDIUM",
            "score": 12.5,
            "tags": ["alpha", "beta"],
            "ranks": [1, 3],
            "nested": {"inner_only": "kept-nested"},
        },
        include_id=False,
    )
    _record(
        tmp_path,
        "entries",
        "Entry",
        "e2",
        {
            "entry_id": "E2",
            "confidence_level": "LOW",
            "optional_status": None,
            "score": None,
            "tags": ["gamma"],
            "ranks": [2],
            "nested": {"inner_only": "other"},
        },
        include_id=False,
    )

    plugins = [p for p in server._LOADED_PLUGINS if p.name in ("table", "softschema")]
    base = {"path": "entries", "table": "test.collection:Entry/v1", "wait": "1"}
    with TestClient(Starlette(routes=build_plugin_routes(plugins))) as client:
        sc = client.get("/api/plugin/table/schema", params=base).json()
        assert sc["key"] == ["entry_id"]
        fields = {f["name"]: f for f in sc["fields"]}
        assert "inner_only" not in fields
        assert fields["nested"]["type"] == "json"
        assert fields["nested"]["list"] is False
        assert fields["confidence_level"]["enum"] == ["HIGH", "MEDIUM", "LOW"]
        assert fields["confidence_level"]["description"] == "Three-tier confidence scale."
        assert fields["optional_status"]["enum"] == ["HIGH", "MEDIUM", "LOW"]
        assert fields["optional_status"]["nullable"] is True
        assert fields["optional_status"]["title"] == "Optional Confidence"
        assert fields["score"]["type"] == "real"
        assert fields["score"]["nullable"] is True
        assert fields["tags"]["type"] == "text"
        assert fields["tags"]["list"] is True
        assert fields["tags"]["filterable"] is True
        assert fields["tags"]["sortable"] is False
        assert fields["tags"]["enum"] == ["alpha", "beta", "gamma"]
        assert fields["ranks"]["type"] == "integer"
        assert fields["ranks"]["list"] is True

        # Filter and search on scalar list columns.
        filtered = client.get("/api/plugin/table/rows", params={**base, "f.tags": "contains:beta"})
        assert filtered.status_code == 200, filtered.text
        assert filtered.json()["count"] == 1
        assert filtered.json()["rows"][0]["cells"]["entry_id"] == "E1"
        assert filtered.json()["rows"][0]["cells"]["tags"] == ["alpha", "beta"]

        searched = client.get("/api/plugin/table/rows", params={**base, "q": "gamma"})
        assert searched.status_code == 200, searched.text
        assert searched.json()["count"] == 1
        assert searched.json()["rows"][0]["cells"]["entry_id"] == "E2"


def test_column_ordering_authored_order_and_all_valid_state_hidden(tmp_path: Path) -> None:
    server._set_root_dir(tmp_path)
    contracts = tmp_path / "contracts"
    contracts.mkdir()
    # Compiled schema properties are alphabetical (a_null, b_null, ..., z_headline).
    _schema(
        contracts,
        "Profile",
        {
            "a_null": {"anyOf": [{"type": "string"}, {"type": "null"}]},
            "b_null": {"anyOf": [{"type": "string"}, {"type": "null"}]},
            "c_sparse": {"anyOf": [{"type": "string"}, {"type": "null"}]},
            "entity_id": {"type": "string"},
            "label": {"type": "string"},
            "z_headline": {"type": "string"},
            "m_metric": {"type": "integer"},
        },
        required=["entity_id", "label", "z_headline", "m_metric"],
    )
    # Authored order puts entity_id, label, z_headline, m_metric FIRST.
    for idx in range(4):
        _record(
            tmp_path,
            "profiles",
            "Profile",
            f"p{idx}",
            {
                "entity_id": f"E{idx}",
                "label": f"Entity {idx}",
                "z_headline": f"Headline {idx}",
                "m_metric": idx * 10,
                "a_null": None,
                "b_null": None,
                "c_sparse": "only-one" if idx == 0 else None,
            },
            include_id=False,
        )

    plugins = [p for p in server._LOADED_PLUGINS if p.name in ("table", "softschema")]
    base = {"path": "profiles", "table": "test.collection:Profile/v1", "wait": "1"}
    with TestClient(Starlette(routes=build_plugin_routes(plugins))) as client:
        sc = client.get("/api/plugin/table/schema", params=base).json()
        defaults = sc["default_columns"]
        field_names = [f["name"] for f in sc["fields"]]
        assert "$state" in field_names
        assert "$state" not in defaults
        assert "$path" not in defaults
        assert defaults[:4] == ["entity_id", "label", "z_headline", "m_metric"]
        assert defaults.index("c_sparse") < defaults.index("a_null")

        # Add one invalid row -> `$state` MUST appear near the front of default_columns!
        _record(
            tmp_path,
            "profiles",
            "Profile",
            "p_bad",
            {
                "entity_id": "EBAD",
                "label": "Broken",
                "z_headline": "Missing metric",
            },
            include_id=False,
        )
        # Force refresh.
        indexer._reset()
        sc2 = client.get("/api/plugin/table/schema", params=base).json()
        assert "$state" in sc2["default_columns"][:4]


def test_generalized_keys_list_refs_nested_refs_and_o1_backlinks(tmp_path: Path) -> None:
    server._set_root_dir(tmp_path)
    contracts = tmp_path / "contracts"
    contracts.mkdir()
    _schema(
        contracts,
        "Entity",
        {
            "entity_id": {"type": "string"},
            "name": {"type": "string"},
            "ticker": {"type": "string"},
        },
        required=["entity_id", "name", "ticker"],
        title="Entity",
    )
    _schema(
        contracts,
        "Term",
        {
            "term_id": {"type": "string"},
            "label": {"type": "string"},
            "related_term_ids": {"type": "array", "items": {"type": "string"}},
        },
        required=["term_id", "label"],
        title="Glossary Term",
    )
    _schema(
        contracts,
        "Observation",
        {
            "record_id": {"type": "string"},
            "entity_id": {"type": "string"},
            "citations": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"term_id": {"type": "string"}},
                },
            },
        },
        required=["record_id", "entity_id"],
        title="Observation",
    )

    _record(
        tmp_path,
        "entities",
        "Entity",
        "acme",
        {"entity_id": "ACME", "name": "Acme Corp", "ticker": "ACME"},
        include_id=False,
    )
    _record(
        tmp_path,
        "entities",
        "Entity",
        "globex",
        {"entity_id": "GLBX", "name": "Globex", "ticker": "GLBX"},
        include_id=False,
    )
    _record(
        tmp_path,
        "terms",
        "Term",
        "t1",
        {"term_id": "term_alpha", "label": "Term Alpha", "related_term_ids": ["term_beta"]},
        include_id=False,
    )
    _record(
        tmp_path,
        "terms",
        "Term",
        "t2",
        {
            "term_id": "term_beta",
            "label": "Term Beta",
            "related_term_ids": ["term_alpha", "missing_term"],
        },
        include_id=False,
    )
    _record(
        tmp_path,
        "obs",
        "Observation",
        "o1",
        {"record_id": "ACME-2026-01", "entity_id": "ACME", "citations": [{"term_id": "term_beta"}]},
        include_id=False,
    )

    plugins = [p for p in server._LOADED_PLUGINS if p.name in ("table", "softschema")]
    with TestClient(Starlette(routes=build_plugin_routes(plugins))) as client:
        ent_schema = client.get(
            "/api/plugin/table/schema",
            params={"path": "", "table": "test.collection:Entity/v1", "wait": "1"},
        ).json()
        assert ent_schema["key"] == ["entity_id"]
        # `ticker == entity_id` on every row must NOT become a spurious self-reference!
        assert ent_schema["references"] == []
        assert [r["table"] for r in ent_schema["referenced_by"]] == [
            "test.collection:Observation/v1"
        ]

        term_rows = client.get(
            "/api/plugin/table/rows",
            params={"path": "", "table": "test.collection:Term/v1", "wait": "1"},
        ).json()
        beta_row = next(r for r in term_rows["rows"] if r["cells"]["term_id"] == "term_beta")
        assert beta_row["cells"]["related_term_ids"] == [
            {
                "ref": {
                    "table": "test.collection:Term/v1",
                    "key": next(
                        r["key"] for r in term_rows["rows"] if r["cells"]["term_id"] == "term_alpha"
                    ),
                    "label": "Term Alpha",
                }
            },
            {
                "ref": {
                    "table": "test.collection:Term/v1",
                    "key": None,
                    "label": "missing_term",
                    "missing": True,
                }
            },
        ]

        beta_rec = client.get(
            "/api/plugin/table/record",
            params={"path": "", "table": "test.collection:Term/v1", "key": beta_row["key"]},
        ).json()
        backrefs = {
            (b["table_label"], tuple(b["fields"])): b["count"] for b in beta_rec["referenced_by"]
        }
        assert backrefs == {
            ("Glossary Term", ("related_term_ids",)): 1,
            ("Observation", ("citations",)): 1,
        }

        # O(1) ref query works for BOTH list refs and nested object refs!
        via_list = client.get(
            "/api/plugin/table/rows",
            params={
                "path": "",
                "table": "test.collection:Term/v1",
                "ref": f"test.collection:Term/v1:{beta_row['key']}",
            },
        ).json()
        assert via_list["count"] == 1
        assert via_list["rows"][0]["cells"]["term_id"] == "term_alpha"

        via_nested = client.get(
            "/api/plugin/table/rows",
            params={
                "path": "",
                "table": "test.collection:Observation/v1",
                "ref": f"test.collection:Term/v1:{beta_row['key']}",
            },
        ).json()
        assert via_nested["count"] == 1
        assert via_nested["rows"][0]["cells"]["record_id"] == "ACME-2026-01"


def test_problems_sorted_last_and_unbound_records_are_informational(tmp_path: Path) -> None:
    server._set_root_dir(tmp_path)
    # Unbound-only collection: no `$problems` table should be created!
    _record(
        tmp_path,
        "unbound_only",
        "Loose",
        "l1",
        {"name": "No Schema Here"},
        schema_ref="",
    )
    plugins = [p for p in server._LOADED_PLUGINS if p.name in ("table", "softschema")]
    with TestClient(Starlette(routes=build_plugin_routes(plugins))) as client:
        coll = client.get(
            "/api/plugin/softschema/collection", params={"path": "unbound_only", "wait": "1"}
        ).json()
        assert [t["id"] for t in coll["tables"]] == ["test.collection:Loose/v1"]
        assert coll["tables"][0]["state_counts"] == {"unbound": 1}

    # Collection with genuine invalid record: `$problems` appears STRICTLY LAST.
    mixed = tmp_path / "mixed"
    (mixed / "contracts").mkdir(parents=True)
    _schema(mixed / "contracts", "Alpha", {"name": {"type": "string"}})
    _record(mixed, "items", "Alpha", "ok", {"name": "Good"})
    _record(mixed, "items", "Alpha", "bad", {"name": {"nested": "invalid"}})
    with TestClient(Starlette(routes=build_plugin_routes(plugins))) as client:
        coll2 = client.get(
            "/api/plugin/softschema/collection", params={"path": "mixed", "wait": "1"}
        ).json()
        assert [t["id"] for t in coll2["tables"]] == [
            "test.collection:Alpha/v1",
            "$problems",
        ]


def test_numeric_edge_cases_body_markdown_field_diagnostics_and_memory(tmp_path: Path) -> None:
    server._set_root_dir(tmp_path)
    contracts = tmp_path / "contracts"
    contracts.mkdir()
    _schema(
        contracts,
        "Note",
        {
            "term_id": {"type": "string"},
            "label": {"type": "string"},
            "weight": {"type": "number"},
        },
        required=["term_id", "label", "weight"],
    )
    # Root-level markdown files with prose body and unbound all-null / mixed-scalar fields.
    (tmp_path / "alpha.md").write_text(
        "---\n"
        "softschema:\n"
        "  contract: test.collection:Note/v1\n"
        "  schema: contracts/Note.schema.json\n"
        "  envelope: note\n"
        "note:\n"
        "  term_id: t_alpha\n"
        "  label: Alpha Term\n"
        "  weight: 2.5\n"
        "  all_null_extra: null\n"
        "  mixed_extra: 42\n"
        "---\n\n"
        "# Alpha Prose\n\nBody paragraph here.\n"
    )
    (tmp_path / "beta.md").write_text(
        "---\n"
        "softschema:\n"
        "  contract: test.collection:Note/v1\n"
        "  schema: contracts/Note.schema.json\n"
        "  envelope: note\n"
        "note:\n"
        "  term_id: t_beta\n"
        "  label: Beta Term\n"
        "  weight: 1.5\n"
        "  all_null_extra: null\n"
        "  mixed_extra: text-value\n"
        "---\n"
    )
    # Invalid record for field_diagnostics.
    (tmp_path / "broken.md").write_text(
        "---\n"
        "softschema:\n"
        "  contract: test.collection:Note/v1\n"
        "  schema: contracts/Note.schema.json\n"
        "  envelope: note\n"
        "note:\n"
        "  term_id: t_broken\n"
        "  label: {bad: true}\n"
        "  weight: {bad: true}\n"
        "---\n"
    )

    plugins = [p for p in server._LOADED_PLUGINS if p.name in ("table", "softschema")]
    base = {"path": "", "table": "test.collection:Note/v1", "wait": "1"}
    with TestClient(Starlette(routes=build_plugin_routes(plugins))) as client:
        sc = client.get("/api/plugin/table/schema", params=base).json()
        fields = {f["name"]: f for f in sc["fields"]}
        # All-null and mixed-scalar unbound fields MUST infer as "unknown", never "json".
        assert fields["all_null_extra"]["type"] == "unknown"
        assert fields["mixed_extra"]["type"] == "unknown"

        rows = client.get("/api/plugin/table/rows", params=base).json()["rows"]
        alpha_key = next(r["key"] for r in rows if r["cells"]["term_id"] == "t_alpha")
        alpha_rec = client.get("/api/plugin/table/record", params={**base, "key": alpha_key}).json()
        # Root-level source_wire must NEVER emit "./..." and body_markdown must be populated!
        assert alpha_rec["source_path"] == "alpha.md"
        assert "# Alpha Prose" in alpha_rec["body_markdown"]

        broken_key = next(r["key"] for r in rows if r["cells"]["term_id"] == "t_broken")
        broken_rec = client.get(
            "/api/plugin/table/record", params={**base, "key": broken_key}
        ).json()
        assert "field_diagnostics" in broken_rec
        assert (
            "label" in broken_rec["field_diagnostics"]
            or "weight" in broken_rec["field_diagnostics"]
        )

    # NaN sorts as NULL and ±Infinity cursors paginate cleanly via memory.cursor_number.
    from softschema.models import SchemaMetadata, SchemaProfile

    meta = SchemaMetadata(contract="test.collection:Float/v1")
    float_records = tuple(
        collection.CollectionRecord(
            path=f"{name}.yaml",
            profile=SchemaProfile.pure_yaml,
            state="valid",
            metadata=meta,
            values={"id": name, "weight": val},
        )
        for name, val in (
            ("pos_inf", float("inf")),
            ("neg_inf", float("-inf")),
            ("not_num", float("nan")),
            ("finite", 1.5),
        )
    )
    snap = collection.CollectionScan(
        records=float_records,
        schemas=(),
        problems=(),
        complete=True,
        added=(),
        changed=(),
        removed=(),
        _version=4,
        _scope=("mem", False, None, 100, 1024, 4096),
        _files={},
        _known_stamps={},
        _bound_records=float_records,
    )
    mem_src = source.CollectionSource(
        indexer.CollectionVersion(snap, "float-gen", indexing=False),
        identity=("mem-float",),
        root_wire="",
        folder_prefix="",
        source_wire=lambda p: p,
    )
    budget = Budget.start(5)
    p1 = mem_src.rows(
        "test.collection:Float/v1", TableQuery(sort="weight", order="asc", limit=2), budget
    )
    assert p1.next_after is not None
    p2 = mem_src.rows(
        "test.collection:Float/v1",
        TableQuery(sort="weight", order="asc", limit=2, after=p1.next_after),
        budget,
    )
    ordered_ids = [r.cells["id"] for r in (*p1.rows, *p2.rows)]
    assert ordered_ids == ["not_num", "neg_inf", "finite", "pos_inf"]

    # Sort index bytes are accounted for in held_bytes and clear on root callback.
    proj = mem_src._projection()
    assert proj.held_bytes > 0
    assert source._PROJECTIONS.keys()
    server._set_root_dir(tmp_path)
    assert source._PROJECTIONS.keys() == []


# ── `/api/plugin/softschema/describe` & Single-File Offers ─────────────


def test_describe_route_for_folder_record_and_schema(tmp_path: Path) -> None:
    server._set_root_dir(tmp_path)
    schemas_dir = tmp_path / "_schemas"
    schemas_dir.mkdir()
    _schema(
        schemas_dir,
        "GlossaryTerm",
        {
            "term_id": {"type": "string", "title": "Term ID"},
            "label": {"type": "string", "title": "Label"},
            "tier": {"$ref": "#/$defs/Tier"},
        },
        defs={"Tier": {"type": "string", "enum": ["core", "supporting"]}},
        required=["term_id", "label", "tier"],
        title="Glossary Term",
    )
    (tmp_path / "glossary").mkdir()
    (tmp_path / "glossary" / "latency.md").write_text(
        "---\n"
        "softschema:\n"
        "  contract: test.collection:GlossaryTerm/v1\n"
        "  schema: ../_schemas/GlossaryTerm.schema.json\n"
        "  envelope: term\n"
        "term:\n"
        "  term_id: latency\n"
        "  label: Latency\n"
        "  tier: core\n"
        "---\n\n"
        "# Latency\n\nElapsed response time.\n"
    )
    (tmp_path / "plain.txt").write_text("plain text\n")

    plugins = [p for p in server._LOADED_PLUGINS if p.name in ("table", "softschema")]
    with TestClient(Starlette(routes=build_plugin_routes(plugins))) as client:
        # 1. Folder overview
        folder_res = client.get(
            "/api/plugin/softschema/describe", params={"path": "glossary", "wait": "1"}
        )
        assert folder_res.status_code == 200, folder_res.text
        folder = folder_res.json()
        assert folder["type"] == "softschema_describe"
        assert folder["scope"] == "folder"
        assert folder["state"] == "ready"
        assert folder["summary"]["total_records"] == 1
        assert folder["tables"][0]["label"] == "Glossary Term"
        assert folder["tables"][0]["key_fields"] == ["term_id"]
        tier_field = next(f for f in folder["tables"][0]["fields"] if f["name"] == "tier")
        assert tier_field["enum"] == ["core", "supporting"]

        # 2. Folder + table + record (by primary key AND by opaque row key)
        rec_detail = client.get(
            "/api/plugin/softschema/describe",
            params={
                "path": "glossary",
                "table": "test.collection:GlossaryTerm/v1",
                "record": "latency",
                "wait": "1",
            },
        )
        assert rec_detail.status_code == 200, rec_detail.text
        detail = rec_detail.json()["record"]
        assert detail["state"] == "valid"
        assert detail["has_body"] is True
        assert detail["envelope"] == "term"
        assert detail["schema_path"] == "_schemas/GlossaryTerm.schema.json"
        assert "tier" in detail["field_meta"]

        # 3. Single SoftSchema record file
        single_rec = client.get(
            "/api/plugin/softschema/describe", params={"path": "glossary/latency.md"}
        )
        assert single_rec.status_code == 200, single_rec.text
        sr = single_rec.json()
        assert sr["scope"] == "record"
        assert sr["folder_path"] == "glossary"
        assert sr["contract"] == "test.collection:GlossaryTerm/v1"
        assert sr["table_label"] == "Glossary Term"
        assert sr["state"] == "valid"
        assert sr["has_body"] is True
        assert "table=" in sr["table_query"] and "record=" in sr["table_query"]

        # 4. Schema file
        schema_res = client.get(
            "/api/plugin/softschema/describe",
            params={"path": "_schemas/GlossaryTerm.schema.json"},
        )
        assert schema_res.status_code == 200, schema_res.text
        sd = schema_res.json()
        assert sd["scope"] == "schema"
        assert sd["contract"] == "test.collection:GlossaryTerm/v1"
        assert sd["defs"] == ["Tier"]
        assert sd["required_count"] == 3
        assert sd["field_count"] == 3
        sd_tier = next(f for f in sd["fields"] if f["name"] == "tier")
        assert sd_tier["enum"] == ["core", "supporting"]

        # 5. Non-SoftSchema file -> 404
        plain_res = client.get("/api/plugin/softschema/describe", params={"path": "plain.txt"})
        assert plain_res.status_code == 404


def test_single_file_views_offer_record_and_schema_tabs(tmp_path: Path) -> None:
    server._set_root_dir(tmp_path)
    (tmp_path / "record.md").write_text("---\nsoftschema: ex:Doc/v1\ntitle: Hi\n---\nBody\n")
    (tmp_path / "plain.md").write_text("# Just Markdown\n")
    (tmp_path / "record.yaml").write_text("softschema: ex:Item/v1\nname: Ada\n")
    (tmp_path / "plain.yaml").write_text("name: Ada\n")
    (tmp_path / "item.schema.yaml").write_text(
        "$schema: https://json-schema.org/draft/2020-12/schema\n"
        "x-softschema:\n  contract: ex:Item/v1\n"
        "properties:\n  name:\n    type: string\n"
    )
    (tmp_path / "tsconfig.json").write_text(
        '{"$schema":"https://json.schemastore.org/tsconfig","compilerOptions":{"strict":true}}'
    )

    assert "record" in [v["id"] for v in _api_file("record.md")["views"]]
    assert "record" not in [v["id"] for v in _api_file("plain.md")["views"]]
    assert "record" in [v["id"] for v in _api_file("record.yaml")["views"]]
    assert "schema" not in [v["id"] for v in _api_file("record.yaml")["views"]]
    assert "record" not in [v["id"] for v in _api_file("plain.yaml")["views"]]
    assert "schema" not in [v["id"] for v in _api_file("plain.yaml")["views"]]
    assert "schema" in [v["id"] for v in _api_file("item.schema.yaml")["views"]]
    assert "record" not in [v["id"] for v in _api_file("item.schema.yaml")["views"]]
    assert "schema" not in [v["id"] for v in _api_file("tsconfig.json")["views"]]
