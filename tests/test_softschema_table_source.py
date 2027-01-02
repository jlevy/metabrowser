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


# ── Security, correctness, and count-level performance regressions ─────────────


def test_schema_meta_unwrap_bounds_exponential_dag_and_deep_chains() -> None:
    """Bounded iterative unwrapping prevents O(2^N) hangs and RecursionError."""
    import time

    from metabrowser.builtin_plugins.softschema.schema_meta import resolve_top_level_fields

    # 1. Exponential $ref + nullable anyOf diamond DAG (N=25).
    defs_dag: dict[str, Any] = {
        f"D{i}": {
            "$ref": f"#/$defs/D{i + 1}",
            "anyOf": [{"type": "null"}, {"$ref": f"#/$defs/D{i + 1}"}],
        }
        for i in range(25)
    }
    defs_dag["D25"] = {"type": "string"}
    t0 = time.monotonic()
    resolved = resolve_top_level_fields(
        {"properties": {"x": {"$ref": "#/$defs/D0"}}, "$defs": defs_dag}
    )
    elapsed = time.monotonic() - t0
    assert elapsed < 0.5, f"exponential unwrap took {elapsed:.3f}s"
    assert resolved["x"].nullable is True

    # 2. 1,000-node linear $ref chain at JSON depth 3 (no RecursionError).
    defs_chain: dict[str, Any] = {f"C{i}": {"$ref": f"#/$defs/C{i + 1}"} for i in range(1000)}
    defs_chain["C1000"] = {"type": "integer"}
    resolved_chain = resolve_top_level_fields(
        {"properties": {"n": {"$ref": "#/$defs/C0"}}, "$defs": defs_chain}
    )
    assert "n" in resolved_chain

    # 3. 450 nested nullable anyOf unions (no RecursionError).
    nested: dict[str, Any] = {"type": "string"}
    for _ in range(450):
        nested = {"anyOf": [{"type": "null"}, nested]}
    resolved_nested = resolve_top_level_fields({"properties": {"u": nested}})
    assert resolved_nested["u"].nullable is True


def test_bounded_yaml_rejects_alias_and_merge_bombs_and_sanitizes_describe(
    tmp_path: Path,
) -> None:
    """Bounded YAML parsing rejects alias/merge bombs, and /describe handles non-JSON values."""
    import time

    from starlette.testclient import TestClient

    from metabrowser.builtin_plugins.softschema import offer

    # 1. Alias bomb & merge-key bomb in relative_schema_pointer finish instantaneously.
    alias_bomb = (
        b"a: &a [1, 1, 1, 1, 1, 1, 1, 1, 1]\n"
        b"b: &b [*a, *a, *a, *a, *a, *a, *a, *a, *a]\n"
        b"c: &c [*b, *b, *b, *b, *b, *b, *b, *b, *b]\n"
        b"d: &d [*c, *c, *c, *c, *c, *c, *c, *c, *c]\n"
        b"softschema:\n  schema: ../s.schema.yaml\n"
    )
    merge_bomb = (
        b"base: &b {"
        + b", ".join(f"k{i}: {i}".encode() for i in range(300))
        + b"}\n"
        + b"\n".join(f"m{i}: {{<<: *b}}".encode() for i in range(500))
        + b"\n"
    )
    t0 = time.monotonic()
    assert offer.relative_schema_pointer("bomb.yaml", alias_bomb) is None
    assert offer.relative_schema_pointer("merge.yaml", merge_bomb) is None
    assert time.monotonic() - t0 < 0.5

    # 2. /describe on schema YAML alias bomb, cyclic alias, YAML dates, .nan, surrogates, >512KiB.
    server._set_root_dir(tmp_path)
    (tmp_path / "bomb.schema.yaml").write_text(
        "x-softschema:\n"
        "  a: &a [x, x, x, x, x, x, x, x, x]\n"
        "  b: &b [*a, *a, *a, *a, *a, *a, *a, *a, *a]\n"
        "  c: &c [*b, *b, *b, *b, *b, *b, *b, *b, *b]\n"
        "  d: &d [*c, *c, *c, *c, *c, *c, *c, *c, *c]\n"
        "  e: &e [*d, *d, *d, *d, *d, *d, *d, *d, *d]\n"
        "  f: &f [*e, *e, *e, *e, *e, *e, *e, *e, *e]\n"
        "  g: [*f, *f, *f, *f, *f, *f, *f, *f, *f]\n"
        "properties: {}\n",
        encoding="utf-8",
    )
    (tmp_path / "cycle.schema.yaml").write_text(
        "x-softschema: &x\n  contract: ex:A/v1\n  self: *x\nproperties: {}\n",
        encoding="utf-8",
    )
    (tmp_path / "scalars.schema.yaml").write_text(
        "$schema: https://json-schema.org/draft/2020-12/schema\n"
        "x-softschema:\n  contract: ex:S/v1\n  created: 2026-01-01\n  bad: .nan\n"
        "properties:\n  tags:\n    type: array\n    items:\n      type: string\n      pattern: '^[a-z]+$'\n",
        encoding="utf-8",
    )
    (tmp_path / "surrogate.schema.json").write_text(
        '{"$schema":"https://json-schema.org/draft/2020-12/schema","title":"\\ud800","properties":{}}',
        encoding="utf-8",
    )
    (tmp_path / "huge.schema.yaml").write_text(
        "x-softschema:\n  contract: ex:H/v1\nproperties:\n" + ("  a: {type: string}\n" * 35_000),
        encoding="utf-8",
    )

    with TestClient(server.app) as client:
        assert (
            client.get(
                "/api/plugin/softschema/describe", params={"path": "bomb.schema.yaml"}
            ).status_code
            == 404
        )
        assert (
            client.get(
                "/api/plugin/softschema/describe", params={"path": "cycle.schema.yaml"}
            ).status_code
            == 404
        )
        scalars_res = client.get(
            "/api/plugin/softschema/describe", params={"path": "scalars.schema.yaml"}
        )
        assert scalars_res.status_code == 200, scalars_res.text
        sd = scalars_res.json()
        assert sd["softmeta"]["created"] == "2026-01-01"
        assert sd["fields"][0]["item_pattern"] == "^[a-z]+$"

        surr_res = client.get(
            "/api/plugin/softschema/describe", params={"path": "surrogate.schema.json"}
        )
        assert surr_res.status_code == 200, surr_res.text
        assert "\ufffd" in surr_res.json()["title"]

        assert (
            client.get(
                "/api/plugin/softschema/describe", params={"path": "huge.schema.yaml"}
            ).status_code
            == 404
        )

        # Oversized query tokens rejected with 400 bad_query.
        long_tok = client.get(
            "/api/plugin/softschema/describe", params={"path": "", "table": "x" * 2048}
        )
        assert long_tok.status_code == 400
        assert long_tok.json()["code"] == "bad_query"


def test_describe_file_branch_enforces_lease_and_never_leaks_host_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Swapping served root mid-request returns 409 source_changed, never an absolute host path."""
    from starlette.testclient import TestClient

    from metabrowser.builtin_plugins.softschema import routes

    root_a = tmp_path / "root_a"
    root_b = tmp_path / "root_b"
    (root_a / "_schemas").mkdir(parents=True)
    (root_a / "items").mkdir(parents=True)
    root_b.mkdir()
    (root_a / "_schemas" / "Item.schema.json").write_text(
        json.dumps(
            {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "x-softschema": {"contract": "ex:Item/v1"},
                "type": "object",
                "properties": {"id": {"type": "string"}},
            }
        ),
        encoding="utf-8",
    )
    (root_a / "items" / "a.json").write_text(
        json.dumps(
            {
                "softschema": {"contract": "ex:Item/v1", "schema": "../_schemas/Item.schema.json"},
                "id": "a1",
            }
        ),
        encoding="utf-8",
    )
    server._set_root_dir(root_a)

    original = routes._describe_record_single

    def swap_during_describe(*args: Any, **kwargs: Any) -> dict[str, Any] | None:
        result = original(*args, **kwargs)
        server._set_root_dir(root_b)
        return result

    monkeypatch.setattr(routes, "_describe_record_single", swap_during_describe)
    with TestClient(server.app) as client:
        res = client.get("/api/plugin/softschema/describe", params={"path": "items/a.json"})
        assert res.status_code == 409, res.text
        assert res.json()["code"] == "source_changed"
        assert str(root_a) not in res.text


def test_denied_dot_dirs_and_non_schema_pointers_rejected(tmp_path: Path) -> None:
    """Explicit schema pointers never enter `.git`/denied dot-dirs or read non-schema files."""
    from starlette.testclient import TestClient

    from metabrowser.builtin_plugins.softschema import offer

    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text("[core]\n\trepositoryformatversion = 0\n")
    (tmp_path / ".git" / "evil.schema.json").write_text(
        json.dumps({"x-softschema": {"contract": "ex:Evil/v1"}, "type": "object", "properties": {}})
    )
    (tmp_path / "sub").mkdir()
    rec_git = tmp_path / "sub" / "evil.json"
    rec_git.write_text(
        json.dumps(
            {
                "softschema": {"contract": "ex:Evil/v1", "schema": "../.git/evil.schema.json"},
                "id": "e1",
            }
        )
    )
    rec_cfg = tmp_path / "sub" / "cfg.json"
    rec_cfg.write_text(
        json.dumps(
            {"softschema": {"contract": "ex:Cfg/v1", "schema": "../.git/config"}, "id": "c1"}
        )
    )

    assert offer._schema_pointer(rec_git, tmp_path) is None
    assert offer._schema_pointer(rec_cfg, tmp_path) is None
    assert offer.collection_root(tmp_path / "sub", tmp_path) == (tmp_path / "sub").resolve()

    server._set_root_dir(tmp_path)
    with TestClient(server.app) as client:
        col = client.get("/api/plugin/softschema/collection", params={"path": "sub", "wait": "1"})
        assert col.status_code == 200
        desc = client.get("/api/plugin/softschema/describe", params={"path": "sub/evil.json"})
        assert desc.status_code == 200
        assert desc.json()["state"] == "unbound"
        assert desc.json()["schema_path"] is None


def test_gitignored_subtree_referencing_tracked_ancestor_schema_scans_records(
    tmp_path: Path,
) -> None:
    """Gitignored subtree pointing to a tracked ancestor schema scans and binds its records."""
    from starlette.testclient import TestClient

    from metabrowser.builtin_plugins.softschema import offer

    (tmp_path / ".gitignore").write_text("runs/\n", encoding="utf-8")
    (tmp_path / "_schemas").mkdir()
    (tmp_path / "_schemas" / "Item.schema.json").write_text(
        json.dumps(
            {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "title": "Item",
                "x-softschema": {"contract": "ex:Item/v1"},
                "type": "object",
                "properties": {"id": {"type": "string"}, "score": {"type": "integer"}},
                "required": ["id"],
            }
        ),
        encoding="utf-8",
    )
    items_dir = tmp_path / "runs" / "local" / "items"
    items_dir.mkdir(parents=True)
    (items_dir / "a.json").write_text(
        json.dumps(
            {
                "softschema": {
                    "contract": "ex:Item/v1",
                    "schema": "../../../_schemas/Item.schema.json",
                },
                "id": "i1",
                "score": 42,
            }
        ),
        encoding="utf-8",
    )

    assert offer.offers_collection(items_dir, tmp_path) is True
    assert offer.collection_root(items_dir, tmp_path) == items_dir.resolve()

    server._set_root_dir(tmp_path)
    with TestClient(server.app) as client:
        res = client.get(
            "/api/plugin/softschema/collection",
            params={"path": "runs/local/items", "wait": "1"},
        )
        assert res.status_code == 200, res.text
        data = res.json()
        assert len(data["tables"]) == 1
        assert data["tables"][0]["id"] == "ex:Item/v1"
        assert data["tables"][0]["count"] == 1
        assert data["tables"][0]["state_counts"] == {"valid": 1}
        assert data["tables"][0]["schema_path"] == "_schemas/Item.schema.json"


def test_key_detection_resilient_for_id_and_guards_single_row_child_fk(tmp_path: Path) -> None:
    """Single broken `id` row keeps valid refs alive, and 1-row child FK is not promoted to PK."""
    from starlette.testclient import TestClient

    (tmp_path / "people").mkdir()
    (tmp_path / "orders").mkdir()
    (tmp_path / "metrics").mkdir()
    (tmp_path / "people" / "p1.json").write_text(
        json.dumps({"softschema": "ex:Person/v1", "id": "ada", "name": "Ada"})
    )
    (tmp_path / "people" / "p2.json").write_text(
        json.dumps({"softschema": "ex:Person/v1", "name": "BrokenMissingId"})
    )
    (tmp_path / "orders" / "o1.json").write_text(
        json.dumps({"softschema": "ex:Order/v1", "order_id": "ord1", "buyer": "ada"})
    )
    (tmp_path / "metrics" / "m1.json").write_text(
        json.dumps({"softschema": "ex:Metric/v1", "person_id": "ada", "score": 99})
    )

    server._set_root_dir(tmp_path)
    with TestClient(server.app) as client:
        assert (
            client.get(
                "/api/plugin/softschema/collection", params={"path": "", "wait": "1"}
            ).status_code
            == 200
        )
        order_schema = client.get(
            "/api/plugin/table/schema", params={"path": "", "table": "ex:Order/v1"}
        ).json()
        assert any(ref["table"] == "ex:Person/v1" for ref in order_schema["references"])

        metric_schema = client.get(
            "/api/plugin/table/schema", params={"path": "", "table": "ex:Metric/v1"}
        ).json()
        assert metric_schema["key"] == []
        assert any(
            ref["table"] == "ex:Person/v1" and ref["fields"] == ["person_id"]
            for ref in metric_schema["references"]
        )


def test_long_markdown_frontmatter_pointer_over_64kib(tmp_path: Path) -> None:
    """Markdown records >64 KiB still extract frontmatter schema pointers cleanly."""
    from starlette.testclient import TestClient

    from metabrowser.builtin_plugins.softschema import offer

    (tmp_path / "_schemas").mkdir()
    (tmp_path / "docs").mkdir()
    (tmp_path / "_schemas" / "Essay.schema.json").write_text(
        json.dumps(
            {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "title": "Essay",
                "x-softschema": {"contract": "ex:Essay/v1"},
                "type": "object",
                "properties": {"id": {"type": "string"}},
                "required": ["id"],
            }
        )
    )
    essay = tmp_path / "docs" / "long.md"
    essay.write_text(
        "---\n"
        "softschema:\n"
        "  contract: ex:Essay/v1\n"
        "  schema: ../_schemas/Essay.schema.json\n"
        "  envelope: essay\n"
        "essay:\n"
        "  id: essay-1\n"
        "---\n" + ("Long essay body text.\n" * 4000),
        encoding="utf-8",
    )
    assert essay.stat().st_size > offer.POINTER_BYTES
    assert (
        offer._schema_pointer(essay, tmp_path)
        == (tmp_path / "_schemas" / "Essay.schema.json").resolve()
    )
    assert offer.collection_root(tmp_path / "docs", tmp_path) == tmp_path.resolve()

    server._set_root_dir(tmp_path)
    with TestClient(server.app) as client:
        desc = client.get("/api/plugin/softschema/describe", params={"path": "docs/long.md"})
        assert desc.status_code == 200, desc.text
        assert desc.json()["state"] == "valid"
        assert desc.json()["schema_path"] == "_schemas/Essay.schema.json"


def test_scalar_list_filters_bounds_untyped_array_and_node_budgets(tmp_path: Path) -> None:
    """Scalar-list eq/ne filters, cumulative byte cap, untyped array refs, unclosed ---, and B5 bounds."""
    from starlette.testclient import TestClient

    from metabrowser.builtin_plugins.softschema import offer, source

    # 1. Node budgets in _json_safe and _iter_nested_ref_candidates.
    safe_tree, truncated = source._json_safe([[] for _ in range(10_000)], max_nodes=100)
    assert truncated is True
    assert len(safe_tree) <= 101

    candidates = list(
        source._iter_nested_ref_candidates({"items": ["id_val"] * 10_000}, max_nodes=256)
    )
    assert len(candidates) <= 256

    # 2. Unclosed Markdown horizontal rule `---` does not offer Record.
    assert offer.has_schema_marker(".md", b"---\n\nSome prose\nsoftschema: example\n") is False
    assert offer.offers_record_file(b"---\n\nSome prose\nsoftschema: example\n", ".md") is False

    # 3. Scalar-list eq/ne filters, cumulative TABLE_RECORD_VALUE_BYTES cap, untyped array refs,
    # missing_property field_diagnostics, and NaN/Inf filter/cursor rules.
    (tmp_path / "_schemas").mkdir()
    (tmp_path / "terms").mkdir()
    (tmp_path / "items").mkdir()
    (tmp_path / "_schemas" / "Item.schema.json").write_text(
        json.dumps(
            {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "x-softschema": {"contract": "ex:Item/v1"},
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "weight": {"type": "number"},
                    "tags": {"type": "array", "items": {"type": "string"}},
                    "ranks": {"type": "array", "items": {"type": "integer"}},
                    "related_term_ids": {"type": "array"},
                    "big_list": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["id", "weight"],
            }
        )
    )
    (tmp_path / "terms" / "t1.json").write_text(
        json.dumps({"softschema": "ex:Term/v1", "id": "term_a", "name": "Term A"})
    )
    (tmp_path / "items" / "e1.json").write_text(
        json.dumps(
            {
                "softschema": {"contract": "ex:Item/v1", "schema": "../_schemas/Item.schema.json"},
                "id": "e1",
                "weight": 1.5,
                "tags": ["alpha", "beta"],
                "ranks": [1, 2],
                "related_term_ids": ["term_a"],
                "big_list": ["x" * 2000 for _ in range(300)],
            }
        )
    )
    (tmp_path / "items" / "e2.json").write_text(
        json.dumps(
            {
                "softschema": {"contract": "ex:Item/v1", "schema": "../_schemas/Item.schema.json"},
                "id": "e2",
                "weight": 2.5,
                "tags": ["beta", "gamma"],
                "ranks": [2, 3],
            }
        )
    )
    (tmp_path / "items" / "e3.json").write_text(
        json.dumps(
            {
                "softschema": {"contract": "ex:Item/v1", "schema": "../_schemas/Item.schema.json"},
                "id": "e3",
                "tags": ["gamma"],
                "ranks": [3],
            }
        )
    )

    server._set_root_dir(tmp_path)
    with TestClient(server.app) as client:
        assert (
            client.get(
                "/api/plugin/softschema/collection", params={"path": "", "wait": "1"}
            ).status_code
            == 200
        )
        # C1: scalar-list eq/ne on string and integer list columns.
        eq_tags = client.get(
            "/api/plugin/table/rows",
            params={"path": "", "table": "ex:Item/v1", "f.tags": "eq:alpha"},
        )
        assert eq_tags.status_code == 200
        assert [r["cells"]["id"] for r in eq_tags.json()["rows"]] == ["e1"]

        ne_tags = client.get(
            "/api/plugin/table/rows",
            params={"path": "", "table": "ex:Item/v1", "f.tags": "ne:alpha"},
        )
        assert sorted(r["cells"]["id"] for r in ne_tags.json()["rows"]) == ["e2", "e3"]

        eq_ranks = client.get(
            "/api/plugin/table/rows", params={"path": "", "table": "ex:Item/v1", "f.ranks": "eq:1"}
        )
        assert [r["cells"]["id"] for r in eq_ranks.json()["rows"]] == ["e1"]

        ne_ranks = client.get(
            "/api/plugin/table/rows", params={"path": "", "table": "ex:Item/v1", "f.ranks": "ne:1"}
        )
        assert sorted(r["cells"]["id"] for r in ne_ranks.json()["rows"]) == ["e2", "e3"]

        # C7: NaN filter refused with 400 bad_query.
        nan_filter = client.get(
            "/api/plugin/table/rows",
            params={"path": "", "table": "ex:Item/v1", "f.weight": "gt:nan"},
        )
        assert nan_filter.status_code == 400

        # C7: rank-1 NaN cursor refused with 400 bad_query.
        from metabrowser.table_source import encode_cursor

        bad_cursor = encode_cursor(["weight", "asc", 1, {"real": "nan"}, 1])
        assert bad_cursor is not None
        nan_cursor_res = client.get(
            "/api/plugin/table/rows",
            params={"path": "", "table": "ex:Item/v1", "sort": "weight", "after": bad_cursor},
        )
        assert nan_cursor_res.status_code == 400

        # C10(2): untyped {"type": "array"} infers scalar list with ref chips.
        item_schema = client.get(
            "/api/plugin/table/schema", params={"path": "", "table": "ex:Item/v1"}
        ).json()
        rel_field = next(f for f in item_schema["fields"] if f["name"] == "related_term_ids")
        assert rel_field["list"] is True
        assert rel_field["ref"]["table"] == "ex:Term/v1"

        # A8 + C10(3): scalar-list record cell respects cumulative TABLE_RECORD_VALUE_BYTES.
        e1_key = source.record_key_for_path("items/e1.json")
        e1_rec = client.get(
            "/api/plugin/table/record", params={"path": "", "table": "ex:Item/v1", "key": e1_key}
        )
        assert e1_rec.status_code == 200
        assert len(e1_rec.content) < 80_000
        big_cell = e1_rec.json()["cells"]["big_list"]
        assert isinstance(big_cell, dict) and "text" in big_cell and "length" in big_cell

        # C8: missing_property populates field_diagnostics on `weight`.
        e3_key = source.record_key_for_path("items/e3.json")
        e3_rec = client.get(
            "/api/plugin/table/record", params={"path": "", "table": "ex:Item/v1", "key": e3_key}
        )
        assert e3_rec.status_code == 200
        assert "weight" in e3_rec.json()["field_diagnostics"]


def test_describe_record_single_detects_edits_while_index_warm_and_uses_public_api(
    tmp_path: Path,
) -> None:
    """Warm-index fast path validates live file & schema stat stamps and uses no private imports."""
    from starlette.testclient import TestClient

    from metabrowser.builtin_plugins.softschema import routes

    # A9: No private softschema.collection imports in routes.py; A13: _table_label removed.
    routes_src = Path(routes.__file__).read_text(encoding="utf-8")
    assert (
        "_bind" not in routes_src
        and "_read_record" not in routes_src
        and "_scan_file" not in routes_src
    )
    from metabrowser.builtin_plugins.softschema import source

    assert not hasattr(source, "_table_label")

    (tmp_path / "_schemas").mkdir()
    (tmp_path / "items").mkdir()
    schema_path = tmp_path / "_schemas" / "Item.schema.json"
    schema_path.write_text(
        json.dumps(
            {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "x-softschema": {"contract": "ex:Item/v1"},
                "type": "object",
                "properties": {"id": {"type": "string"}, "score": {"type": "integer"}},
                "required": ["id", "score"],
            }
        )
    )
    rec_path = tmp_path / "items" / "a.json"
    rec_path.write_text(
        json.dumps(
            {
                "softschema": {"contract": "ex:Item/v1", "schema": "../_schemas/Item.schema.json"},
                "id": "a1",
                "score": 10,
            }
        )
    )

    server._set_root_dir(tmp_path)
    with TestClient(server.app) as client:
        # Warm the folder CollectionIndex.
        assert (
            client.get(
                "/api/plugin/softschema/collection", params={"path": "items", "wait": "1"}
            ).status_code
            == 200
        )
        before = client.get(
            "/api/plugin/softschema/describe", params={"path": "items/a.json"}
        ).json()
        assert before["state"] == "valid"

        # Mutate the record on disk without revisiting the folder's Table view.
        rec_path.write_text(
            json.dumps(
                {
                    "softschema": {
                        "contract": "ex:Item/v1",
                        "schema": "../_schemas/Item.schema.json",
                    },
                    "id": "a1",
                    "score": "NOT-AN-INT",
                }
            )
        )
        after = client.get(
            "/api/plugin/softschema/describe", params={"path": "items/a.json"}
        ).json()
        assert after["state"] == "invalid"
        assert after["errors"]


def test_collection_index_stop_unblocks_wait_immediately(tmp_path: Path) -> None:
    """Stopping a CollectionIndex wakes request(wait=...) immediately instead of hanging."""
    import threading
    import time

    from metabrowser.builtin_plugins.softschema import indexer

    idx = indexer.CollectionIndex(tmp_path, tmp_path)
    # Simulate a queued refresh whose scope closed before running (`_ready` still unset).
    idx._started = time.monotonic()
    idx._ready.clear()

    def stop_soon() -> None:
        time.sleep(0.05)
        idx.stop()

    t = threading.Thread(target=stop_soon)
    t.start()
    t0 = time.monotonic()
    view = idx.request(wait=5.0)
    elapsed = time.monotonic() - t0
    t.join()
    assert elapsed < 1.0, f"request(wait=5.0) hung for {elapsed:.2f}s after stop()"
    assert view.indexing is False


def test_count_level_performance_invariants(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Count-level regressions for D1, D2, D3, D4, D5, D6, and D9."""
    from metabrowser.builtin_plugins.softschema import indexer, offer, source

    # D1: `/api/file` on an ordinary large JSON file never re-opens via `_file_prefix`.
    server._set_root_dir(tmp_path)
    big_json = tmp_path / "package-lock.json"
    big_json.write_text(
        json.dumps({"name": "demo", "packages": {f"p{i}": {"v": i} for i in range(400)}})
    )
    prefix_calls = 0
    orig_prefix = server._file_prefix

    def spy_prefix(target: Path | None) -> tuple[bytes, str] | None:
        nonlocal prefix_calls
        prefix_calls += 1
        return orig_prefix(target)

    monkeypatch.setattr(server, "_file_prefix", spy_prefix)
    body = _api_file("package-lock.json")
    assert body["kind"] == "structured"
    assert prefix_calls == 0, (
        "_api_file must pass in-memory leading bytes without calling _file_prefix"
    )

    # D2: `_samples()` filters non-data files before calling `ignore(...)`, and
    # `collection_root()` reuses cached HierarchicalGitIgnore without redundant builds.
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".gitignore").write_text("*.log\nbuild/\n", encoding="utf-8")
    code_dir = repo / "src"
    code_dir.mkdir(parents=True)
    for i in range(30):
        (code_dir / f"mod_{i}.py").write_text("x = 1\n")
    ignore_calls = 0

    def spy_ignore(path: str | Path, *, is_dir: bool = False) -> bool:
        nonlocal ignore_calls
        ignore_calls += 1
        return False

    assert list(offer._samples(code_dir, ignore=spy_ignore)) == []
    assert ignore_calls == 0, "non-data .py files must be filtered before calling ignore()"

    # D3 + D4 + D5 + D6 + D9: collection indexing, warm no-op refresh, single projection,
    # query.ref sort index reuse, and O(1) has_collection.
    col = tmp_path / "col"
    (col / "_schemas").mkdir(parents=True)
    (col / "_schemas" / "Doc.schema.json").write_text(
        json.dumps(
            {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "x-softschema": {"contract": "ex:Doc/v1"},
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "parent": {"type": ["string", "null"]},
                },
            }
        )
    )
    for sub in range(4):
        d = col / f"sub_{sub}"
        d.mkdir()
        for j in range(5):
            (d / f"d{j}.json").write_text(
                json.dumps(
                    {
                        "softschema": {
                            "contract": "ex:Doc/v1",
                            "schema": "../_schemas/Doc.schema.json",
                        },
                        "id": f"s{sub}_{j}",
                        "parent": "s0_0" if not (sub == 0 and j == 0) else None,
                    }
                )
            )

    import softschema.collection as ss_col

    scan_calls = 0
    orig_scan = ss_col.scan_collection_reader

    def spy_scan(*args: Any, **kwargs: Any) -> Any:
        nonlocal scan_calls
        scan_calls += 1
        return orig_scan(*args, **kwargs)

    monkeypatch.setattr(ss_col, "scan_collection_reader", spy_scan)

    # D3: wait=True skips focused-folder double scan (exactly 1 scan_collection_reader call).
    idx = indexer.index_for(col, tmp_path)
    v1 = idx.request(wait=10.0, focus_prefix="sub_0")
    assert v1.snapshot is not None and v1.indexing is False
    assert scan_calls == 1, f"expected 1 scan_collection_reader with wait=10.0, got {scan_calls}"

    # D4: warm no-op refresh with unchanged stat stamps skips scan_collection_reader completely!
    idx._started = 0.0
    v2 = idx.request(wait=10.0)
    assert v2.generation == v1.generation
    assert scan_calls == 1, f"warm no-op refresh must skip scan_collection_reader, got {scan_calls}"

    # D9: has_collection uses precomputed O(1) record_folders.
    assert "sub_0" in v2.record_folders
    assert indexer.has_collection(col / "sub_0") is True
    assert indexer.has_collection(col / "_schemas") is False

    # D5 + D6: single collection-wide _Projection across subfolders + query.ref reuses sort_indexes.
    source._PROJECTIONS.clear()
    root_src = source.CollectionSource(
        v2,
        identity=("test", str(col)),
        root_wire="col",
        folder_prefix="",
        source_wire=lambda p: f"col/{p}",
    )
    sub_src = source.CollectionSource(
        v2,
        identity=("test", str(col)),
        root_wire="col",
        folder_prefix="sub_1",
        source_wire=lambda p: f"col/{p}",
    )
    assert len(root_src.tables()) == 1
    assert len(sub_src.tables()) == 1
    assert len(source._PROJECTIONS.keys()) == 1, (
        "subfolders must share one collection-wide _Projection"
    )

    from metabrowser.table_source import Budget, RefFilter, TableQuery

    target_key = source.record_key_for_path("sub_0/d0.json")
    page = root_src.rows(
        "ex:Doc/v1",
        TableQuery(
            sort="id",
            order="asc",
            ref=RefFilter(table="ex:Doc/v1", key=target_key),
        ),
        Budget.start(),
    )
    assert page.count == 19
    assert "id" in root_src._table("ex:Doc/v1").sort_indexes, (
        "query.ref must reuse model sort_indexes"
    )


def test_table_view_external_live_recovery_and_lifecycle_invariants() -> None:
    """Verify real table-view.js cold-load recovery, Pause/schema sync, and recordMounts lifecycle."""
    import subprocess

    from tests.required_tools import require_node

    node = require_node()
    script = r"""
import assert from "node:assert/strict";
import { mountTable } from "./src/metabrowser/builtin_plugins/table/table-view.js";

class ClassList {
  constructor() { this.set = new Set(); }
  add(...xs) { for (const x of xs) this.set.add(x); }
  remove(...xs) { for (const x of xs) this.set.delete(x); }
  toggle(x, f) { if (f === undefined) { this.set.has(x) ? this.set.delete(x) : this.set.add(x); } else if (f) { this.set.add(x); } else { this.set.delete(x); } }
  contains(x) { return this.set.has(x); }
}
class Node {
  constructor(tag) {
    this.localName = tag;
    this.tagName = tag.toUpperCase();
    this.childNodes = [];
    this.parentNode = null;
    this.attrs = new Map();
    this.dataset = {};
    this.style = { setProperty() {}, removeProperty() {} };
    this.classList = new ClassList();
    this.listeners = new Map();
    this.hidden = false;
    this.scrollTop = 0;
    this.clientWidth = 800;
    this.clientHeight = 600;
    this.value = "";
  }
  get firstChild() { return this.childNodes[0] ?? null; }
  get nextSibling() {
    if (!this.parentNode) return null;
    const i = this.parentNode.childNodes.indexOf(this);
    return i >= 0 ? (this.parentNode.childNodes[i + 1] ?? null) : null;
  }
  setAttribute(k, v) { this.attrs.set(k, String(v)); if (k === "class") { this.classList = new ClassList(); for (const c of String(v).split(/\s+/).filter(Boolean)) this.classList.add(c); } }
  getAttribute(k) { return this.attrs.get(k) ?? null; }
  removeAttribute(k) { this.attrs.delete(k); }
  addEventListener(t, fn) { if (!this.listeners.has(t)) this.listeners.set(t, new Set()); this.listeners.get(t).add(fn); }
  removeEventListener(t, fn) { this.listeners.get(t)?.delete(fn); }
  append(...kids) {
    for (const k of kids) {
      const n = typeof k === "string" ? { nodeType: 3, textContent: k, parentNode: this } : k;
      n.parentNode = this;
      this.childNodes.push(n);
    }
  }
  insertBefore(n, ref) {
    n.parentNode = this;
    const idx = this.childNodes.indexOf(ref);
    if (idx < 0) this.childNodes.push(n); else this.childNodes.splice(idx, 0, n);
  }
  replaceChildren(...kids) { this.childNodes = []; this.append(...kids); }
  remove() { if (this.parentNode) { const i = this.parentNode.childNodes.indexOf(this); if (i >= 0) this.parentNode.childNodes.splice(i, 1); this.parentNode = null; } }
  contains(t) { let c = t; while (c) { if (c === this) return true; c = c.parentNode; } return false; }
  focus() { doc.activeElement = this; }
  get textContent() { return this.childNodes.map((c) => c.textContent ?? "").join(""); }
  set textContent(v) { this.childNodes = v === "" ? [] : [{ nodeType: 3, textContent: String(v), parentNode: this }]; }
  querySelector(sel) {
    const cls = sel.startsWith(".") ? sel.slice(1) : null;
    const stack = [...this.childNodes];
    while (stack.length) {
      const n = stack.shift();
      if (n.nodeType === 3) continue;
      if (cls ? n.classList.contains(cls) : n.localName === sel) return n;
      stack.unshift(...n.childNodes);
    }
    return null;
  }
  querySelectorAll(sel) {
    const out = [];
    const cls = sel.startsWith(".") ? sel.slice(1) : null;
    const stack = [...this.childNodes];
    while (stack.length) {
      const n = stack.shift();
      if (n.nodeType === 3) continue;
      if (cls ? n.classList.contains(cls) : n.localName === sel) out.push(n);
      stack.unshift(...n.childNodes);
    }
    return out;
  }
}

const doc = {
  activeElement: null,
  visibilityState: "visible",
  createElement: (tag) => { const n = new Node(tag); n.ownerDocument = doc; return n; },
  addEventListener() {},
  removeEventListener() {},
};
const win = {
  addEventListener() {},
  removeEventListener() {},
  requestAnimationFrame: (fn) => setTimeout(fn, 0),
  cancelAnimationFrame: (id) => clearTimeout(id),
  setTimeout,
  clearTimeout,
  getSelection: () => ({ toString: () => "" }),
};
const history = { state: null, back() {}, replaceState() {} };

// 1. Cold-load failure recovery (`!page` on 422 -> recovers on next live generation).
let coldPhase = 0;
let schemaCalls = 0;
let rowsCalls = 0;
const makeSdk = (fetchImpl, currentQuery = "") => ({
  fetchPluginData: fetchImpl,
  navigation: {
    current: () => ({ path: "items", query: currentQuery }),
    href: (t) => `/view/${t.path}${t.query ? `?${t.query}` : ""}${t.fragment ? `#${t.fragment}` : ""}`,
    open: async () => {},
  },
  fileTypeIcon: () => ({ className: "", style: "", svg: "" }),
  escapeHtml: (s) => String(s),
  anchoredScrollTop: () => 0,
  menus: {
    open() {},
    close() {},
    dismissible: () => ({ open() {}, close() {}, dispose() {} }),
  },
});

const host1 = doc.createElement("div");
const h1 = mountTable(
  host1,
  { path: "items", table: "ex:Item/v1", live: "external" },
  {
    sdk: makeSdk(async (_plugin, route) => {
      if (route === "schema") {
        schemaCalls += 1;
        if (coldPhase === 0) {
          throw Object.assign(new Error("building"), { payload: { code: "source_unreadable", error: "The collection index is building." } });
        }
        return {
          table: "ex:Item/v1",
          generation: "G2",
          fields: [{ name: "id", title: "ID", type: "text", sortable: true, filterable: true }],
          default_columns: ["id"],
          key: ["id"],
          references: [],
          referenced_by: [],
        };
      }
      rowsCalls += 1;
      return {
        generation: "G2",
        columns: ["id"],
        rows: [{ key: "r.1", cells: { id: "a1" } }],
        count: 1,
        count_complete: true,
        complete: true,
        truncated: false,
        next_after: null,
        limit: 200,
      };
    }, "table=ex%3AItem%2Fv1"),
    window: win,
    history,
    location: { search: "?table=ex%3AItem%2Fv1" },
    document: doc,
  },
);
await h1.ready;
assert.equal(schemaCalls, 1);
assert.equal(rowsCalls, 0);
coldPhase = 1;
const recovered = await h1.refresh({ generation: "G2", live: true });
assert.equal(recovered, true, "cold-failed table recovers on next live generation");
assert.equal(schemaCalls, 2);
assert.equal(rowsCalls, 1);
h1.dispose();

// 2. recordMounts suspend/resume propagation & multi-chip list ref focus keys.
let mdSuspended = 0;
let mdResumed = 0;
let mdDisposed = 0;
const host2 = doc.createElement("div");
const h2 = mountTable(
  host2,
  {
    path: "items",
    table: "ex:Item/v1",
    live: "external",
    renderMarkdown: () => ({
      suspend() { mdSuspended += 1; },
      resume() { mdResumed += 1; },
      dispose() { mdDisposed += 1; },
    }),
  },
  {
    sdk: makeSdk(async (_plugin, route) => {
      if (route === "schema") {
        return {
          table: "ex:Item/v1",
          generation: "G1",
          fields: [
            { name: "id", title: "ID", type: "text", sortable: true, filterable: true },
            { name: "refs", title: "Refs", type: "text", list: true, sortable: false, filterable: true, ref: { table: "ex:Ref/v1", fields: ["refs"], to: ["id"] } },
          ],
          default_columns: ["id"],
          key: ["id"],
          references: [{ table: "ex:Ref/v1", fields: ["refs"], to: ["id"] }],
          referenced_by: [],
        };
      }
      if (route === "rows") {
        return {
          generation: "G1",
          columns: ["id"],
          rows: [{ key: "r.1", cells: { id: "a1" } }],
          count: 1,
          count_complete: true,
          complete: true,
          truncated: false,
          next_after: null,
          limit: 200,
        };
      }
      return {
        key: "r.1",
        positional: false,
        label: "a1",
        source_path: "items/a1.md",
        body_markdown: "# Hello",
        cells: {
          id: "a1",
          refs: [
            { ref: { table: "ex:Ref/v1", key: "r.ref1", label: "Ref 1" } },
            { ref: { table: "ex:Ref/v1", key: "r.ref2", label: "Ref 2" } },
          ],
        },
        referenced_by: [],
      };
    }, "table=ex%3AItem%2Fv1&record=r.1"),
    window: win,
    history,
    location: { search: "?table=ex%3AItem%2Fv1&record=r.1" },
    document: doc,
  },
);
await h2.ready;
await new Promise((r) => setTimeout(r, 10));
h2.suspend();
assert.equal(mdSuspended, 1, "table suspend() propagates to recordMounts");
h2.resume();
assert.equal(mdResumed, 1, "table resume() propagates to recordMounts");
h2.dispose();
assert.equal(mdDisposed, 1, "table dispose() disposes recordMounts");
"""
    res = subprocess.run(
        [node, "--input-type=module", "-e", script],
        cwd=Path(__file__).resolve().parent.parent,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"table-view lifecycle test failed:\n{res.stderr}\n{res.stdout}"


def test_committed_softschema_diagnostic_fixture_covers_all_shapes() -> None:
    """Committed diagnostic fixture exercises every SoftSchema collection shape end to end."""
    fixture_root = Path(__file__).resolve().parent / "fixtures" / "softschema-collection"
    assert fixture_root.is_dir()
    server._set_root_dir(fixture_root)
    plugins = [p for p in server._LOADED_PLUGINS if p.name in ("table", "softschema")]
    with TestClient(Starlette(routes=build_plugin_routes(plugins))) as client:
        root_col = client.get(
            "/api/plugin/softschema/collection", params={"path": "", "wait": "1"}
        ).json()
        assert root_col["state"] == "ready"
        assert root_col["phase"] == "ready"
        assert root_col["complete"] is True
        assert root_col["files_total"] > 0
        assert root_col["records_processed"] == root_col["files_total"]
        table_ids = [item["id"] for item in root_col["tables"]]
        # `$problems` ranks strictly after all contract tables, and `unbound` stays informational.
        assert table_ids == [
            "fixture.external:Note/v1",
            "fixture.sample:Entity/v1",
            "fixture.sample:Task/v1",
            "$problems",
        ]
        by_id = {item["id"]: item for item in root_col["tables"]}
        assert by_id["fixture.external:Note/v1"]["state_counts"] == {"unbound": 1}
        assert by_id["fixture.sample:Entity/v1"]["state_counts"] == {
            "invalid": 1,
            "repaired": 1,
            "valid": 3,
        }
        assert by_id["$problems"]["count"] == 1

        # Single-contract subfolder with zero `$problems` qualifies for single-table auto-open.
        verified = client.get(
            "/api/plugin/softschema/collection",
            params={"path": "entities/verified", "wait": "1"},
        ).json()
        assert [item["id"] for item in verified["tables"]] == ["fixture.sample:Entity/v1"]
        assert verified["tables"][0]["count"] == 2
        assert verified["tables"][0]["state_counts"] == {"valid": 2}

        # Schema projection: non-`id` PK, `$defs`/`$ref` enum, scalar list, URI format, backrefs.
        ent_schema = client.get(
            "/api/plugin/table/schema",
            params={"path": "", "table": "fixture.sample:Entity/v1", "wait": "1"},
        ).json()
        assert ent_schema["key"] == ["entity_id"]
        ent_fields = {f["name"]: f for f in ent_schema["fields"]}
        assert ent_fields["role"]["enum"] == ["maintainer", "researcher", "partner"]
        assert ent_fields["tags"]["list"] is True
        assert ent_fields["tags"]["enum"] == ["core", "docs", "storage", "ui"]
        assert ent_fields["homepage"]["format"] == "uri"
        backref_pairs = {(r["table"], tuple(r["fields"])) for r in ent_schema["referenced_by"]}
        assert ("fixture.sample:Task/v1", ("owner_id",)) in backref_pairs
        assert ("fixture.sample:Task/v1", ("related_ids",)) in backref_pairs

        # Cross-table scalar and list references resolve on YAML + JSON Task rows.
        task_rows = client.get(
            "/api/plugin/table/rows",
            params={"path": "", "table": "fixture.sample:Task/v1", "wait": "1"},
        ).json()["rows"]
        assert len(task_rows) == 2
        for row in task_rows:
            assert row["cells"]["owner_id"]["ref"]["table"] == "fixture.sample:Entity/v1"
            assert isinstance(row["cells"]["related_ids"], list)
            assert all(
                item["ref"]["table"] == "fixture.sample:Entity/v1"
                for item in row["cells"]["related_ids"]
            )

        # Markdown bodies and per-field diagnostics surface on repaired and invalid records.
        ent_rows = client.get(
            "/api/plugin/table/rows",
            params={"path": "", "table": "fixture.sample:Entity/v1", "wait": "1"},
        ).json()["rows"]
        by_eid = {row["cells"]["entity_id"]: row["key"] for row in ent_rows}

        repaired_rec = client.get(
            "/api/plugin/table/record",
            params={
                "path": "",
                "table": "fixture.sample:Entity/v1",
                "key": by_eid["ent-grace"],
                "wait": "1",
            },
        ).json()
        assert "# Grace Hopper" in repaired_rec["body_markdown"]
        assert "summary" in repaired_rec["field_diagnostics"]

        invalid_rec = client.get(
            "/api/plugin/table/record",
            params={
                "path": "",
                "table": "fixture.sample:Entity/v1",
                "key": by_eid["ent-broken"],
                "wait": "1",
            },
        ).json()
        assert "# Diagnostic Sample" in invalid_rec["body_markdown"]
        assert "role" in invalid_rec["field_diagnostics"]
        assert "tags" in invalid_rec["field_diagnostics"]


def test_bounded_json_grid_preview_escaped_markers_and_large_record_describe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Grid previews stay O(limit) on 10k-node JSON values, escaped markers are sound, and >512 KiB records describe cleanly."""
    # 1. Soundness of `has_schema_marker` on escaped keys vs ordinary JSON with escapes/big ints.
    plain_json = (
        b'{"title": "Quote \\"here\\"\\nLine 2 \\u2014 dash", '
        b'"neg_zero": "-0", "big_int": 9007199254740993}'
    )
    assert offer.has_schema_marker(".json", plain_json) is False
    assert (
        offer.has_schema_marker(".json", b'{"\\u0073oftschema": {"contract": "ex:Item/v1"}}')
        is True
    )
    assert (
        offer.has_schema_marker(".json", b'{"\\x73oftschema": {"contract": "ex:Item/v1"}}') is True
    )
    assert (
        offer.has_schema_marker(".json", b'{"\\U00000073oftschema": {"contract": "ex:Item/v1"}}')
        is True
    )
    assert offer.has_schema_marker(".yaml", b'"\\u0073oftschema": ex:Item/v1\n') is True
    assert offer.has_schema_marker(".yaml", b"{softschema: ex:Item/v1, id: 1}\n") is True
    assert offer.has_schema_marker(".yaml", b'{a: 1, b: "em \\u2014 dash"}\n') is False
    assert (
        offer.has_schema_marker(".md", b'---\n"\\u0073oftschema": ex:Doc/v1\n---\nBody\n') is True
    )

    # 2. Bounded O(limit) grid previews on a 10,000-node nested mapping without walking `_json_safe`.
    huge_nested: dict[str, Any] = {f"k{i}": [i, i + 1, "payload"] for i in range(2_500)}
    small_obj = {"a": 1, "b": [2, 3]}
    expected_prefix = json.dumps(huge_nested, ensure_ascii=False, separators=(",", ":"))[:400]

    preview_huge = source._json_preview_text(huge_nested, 400)
    assert len(preview_huge) == 401
    assert preview_huge[:400] == expected_prefix
    assert source._json_preview_text(small_obj, 400) == '{"a":1,"b":[2,3]}'

    # Exercise `_Memory.cells_for` and `_sort` directly and assert `_json_safe` is skipped for huge previews.
    from metabrowser.table_source import TableField, TableSchema

    schema = TableSchema(
        table="ex:Payload/v1",
        fields=(
            TableField(name="id", type="text"),
            TableField(name="small", type="json"),
            TableField(name="huge", type="json"),
        ),
        key=("id",),
        default_columns=("id", "small", "huge"),
    )
    row = source._Row(
        path="p/r1.json",
        values={"id": "r1", "small": small_obj, "huge": huge_nested},
    )
    mem = source._Memory(
        schema,
        (row,),
        locations={},
        table_keys={},
        key_fields={},
        ref_index={},
        state_column="_state",
        generation="gen-1",
        complete=True,
    )

    json_safe_calls: list[object] = []
    orig_json_safe = source._json_safe

    def spy_json_safe(val: object, *, max_nodes: int = source._JSON_CELL_MAX_NODES) -> Any:
        json_safe_calls.append(val)
        return orig_json_safe(val, max_nodes=max_nodes)

    monkeypatch.setattr(source, "_json_safe", spy_json_safe)

    grid_cells = mem.cells(0, ("id", "small", "huge"), max_chars=400)
    assert grid_cells["small"] == {"json": small_obj, "preview": '{"a":1,"b":[2,3]}'}
    assert grid_cells["huge"] == {"text": expected_prefix, "truncated": True}
    # `_json_safe` ran ONLY for `small_obj`, NEVER for `huge_nested`!
    assert json_safe_calls == [small_obj]

    # Object arrays skip `_json_safe` too and emit lightweight `subtable` cells in grid pages.
    huge_obj_array = [{"idx": i, "vals": [i, i + 1, "payload"]} for i in range(10_000)]
    arr_row = source._Row(path="p/arr.json", values={"id": "a1", "huge": huge_obj_array})
    json_safe_calls.clear()
    arr_cells = mem.cells_for(arr_row, ("huge",), max_chars=400, max_bytes=None)
    assert arr_cells["huge"] == {"subtable": {"count": 10_000, "columns": ["idx", "vals"]}}
    assert json_safe_calls == []

    json_safe_calls.clear()
    sort_rank, sort_val = source._sort(huge_nested)
    assert sort_rank == 3 and sort_val == expected_prefix
    assert json_safe_calls == []

    # Full `record()` (`max_chars=None, max_bytes=64 KiB`) preserves full bounded JSON detail.
    medium_nested = {f"k{i}": "x" * 200 for i in range(400)}
    medium_row = source._Row(
        path="p/r2.json",
        values={"id": "r2", "small": small_obj, "huge": medium_nested},
    )
    rec_cells = mem.cells_for(medium_row, ("small", "huge"), max_chars=None, max_bytes=65_536)
    assert rec_cells["small"] == {"json": small_obj, "preview": '{"a":1,"b":[2,3]}'}
    assert isinstance(rec_cells["huge"], dict) and "text" in rec_cells["huge"]
    assert rec_cells["huge"]["length"] > 65_536
    assert len(rec_cells["huge"]["text"].encode("utf-8")) <= 65_536

    # B6(1): Record drawer (`max_chars=None, max_bytes=64 KiB`) when BOTH node cap and byte cap
    # trigger must emit `{"text": ..., "truncated": True}` without an inaccurate `"length"`.
    both_capped = ["abcdefghij"] * 20_000
    both_row = source._Row(path="p/r3.json", values={"id": "r3", "huge": both_capped})
    both_cells = mem.cells_for(both_row, ("huge",), max_chars=None, max_bytes=65_536)
    assert isinstance(both_cells["huge"], dict)
    assert both_cells["huge"].get("truncated") is True
    assert "length" not in both_cells["huge"]
    assert len(both_cells["huge"]["text"].encode("utf-8")) <= 65_536

    # B6(2): `max_chars >= len(encoded)` on a `>_JSON_CELL_MAX_NODES` value returns complete
    # untruncated JSON text as bare `str`, never `{"text": ..., "truncated": True}`.
    node_only_capped = [0] * 10_005
    expected_complete = json.dumps(node_only_capped, separators=(",", ":"))
    assert len(expected_complete) < 25_000
    node_only_row = source._Row(path="p/r4.json", values={"id": "r4", "huge": node_only_capped})
    node_only_cells = mem.cells_for(node_only_row, ("huge",), max_chars=25_000, max_bytes=None)
    assert node_only_cells["huge"] == expected_complete

    # 3. `/api/plugin/softschema/describe` caps at 1 MiB (matching `_DEFAULT_MAX_FILE_BYTES`),
    # reads 700 KiB records + sort_keys=True JSON past 4 KiB, and rejects >1 MiB YAML before parsing.
    from metabrowser.builtin_plugins.softschema import routes

    assert routes._RECORD_READ_MAX_BYTES == indexer._DEFAULT_MAX_FILE_BYTES == 1024 * 1024

    server._set_root_dir(tmp_path)
    contracts = tmp_path / "contracts"
    contracts.mkdir()
    _schema(contracts, "BigDoc", {"blob": {"type": "string"}})
    large_blob = "X" * (700 * 1024)
    _record(tmp_path, "docs", "BigDoc", "big1", {"blob": large_blob})
    assert (tmp_path / "docs" / "big1.json").stat().st_size > 512 * 1024

    sorted_path = tmp_path / "docs" / "sorted.json"
    sorted_path.write_text(
        json.dumps(
            {
                "a_pad": "P" * 8000,
                "data": {"id": "BigDoc:sorted", "blob": "ok"},
                "softschema": {
                    "contract": "test.collection:BigDoc/v1",
                    "envelope": "data",
                    "schema": "../contracts/BigDoc.schema.json",
                    "status": "enforced",
                },
            },
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    oversized_yaml = tmp_path / "docs" / "too_big.yaml"
    oversized_yaml.write_text(
        "softschema:\n  contract: test.collection:BigDoc/v1\nblob: |\n"
        + ("  " + "Y" * 1022 + "\n") * 1040,
        encoding="utf-8",
    )
    assert oversized_yaml.stat().st_size > routes._RECORD_READ_MAX_BYTES

    plugins = [p for p in server._LOADED_PLUGINS if p.name in ("table", "softschema")]
    with TestClient(Starlette(routes=build_plugin_routes(plugins))) as client:
        res = client.get(
            "/api/plugin/softschema/describe",
            params={"path": "docs/big1.json"},
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["scope"] == "record"
        assert body["contract"] == "test.collection:BigDoc/v1"
        assert body["state"] == "valid"

        res_sorted = client.get(
            "/api/plugin/softschema/describe",
            params={"path": "docs/sorted.json"},
        )
        assert res_sorted.status_code == 200, res_sorted.text
        assert res_sorted.json()["state"] == "valid"

        res_too_big = client.get(
            "/api/plugin/softschema/describe",
            params={"path": "docs/too_big.yaml"},
        )
        assert res_too_big.status_code == 404
        assert res_too_big.json()["code"] == "softschema_not_found"


def test_offer_scanner_edge_cases_utf8_pointer_boundary_and_pinned_alignment(
    tmp_path: Path,
) -> None:
    """A2, A9, A10: offer.py scanner fixes, exact UTF-8 boundary slicing, and pinned_index alignment."""
    # A2: YAML/Markdown scanner edge cases in offer.py.
    assert offer.has_schema_marker(".yaml", b"--- # generated\nsoftschema: ex:A/v1\n") is True
    assert offer.has_schema_marker(".yaml", b"--- {softschema: ex:A/v1}\n") is True
    assert offer.has_schema_marker(".yaml", b"note: |\n  ...\n  ---\nsoftschema: ex:A/v1\n") is True
    assert (
        offer.has_schema_marker(".yaml", b"{\n  # comment with }\n  softschema: ex:A/v1\n}\n")
        is True
    )
    assert offer.has_schema_marker(".yaml", b"? softschema # note\n: ex:A/v1\n") is True
    assert offer.has_schema_marker(".yaml", b"?\n  softschema\n: ex:A/v1\n") is True
    assert offer.has_schema_marker(".md", b"---\n{softschema: ex:Doc/v1}\n---\nBody\n") is True
    assert (
        offer.has_schema_marker(
            ".md", b"---\nnote: |\n  ---\n  ...\nsoftschema: ex:Doc/v1\n---\nBody\n"
        )
        is True
    )
    assert (
        offer._extract_frontmatter_text(
            "---\nnote: |\n  ---\n  ...\nsoftschema: ex:Doc/v1\n---\nBody\n"
        )
        == "note: |\n  ---\n  ...\nsoftschema: ex:Doc/v1\n"
    )

    # BOM-prefixed `.md` with >4093 B frontmatter works via `_read` / `_sniff` without off-by-3 bug.
    bom_md_path = tmp_path / "bom_long.md"
    bom_md_bytes = (
        "\ufeff---\nsoftschema:\n  contract: ex:Doc/v1\n  schema: ../_schemas/Doc.schema.json\n"
        + f"pad: {'X' * 4200}\n---\nBody\n"
    ).encode("utf-8")
    bom_md_path.write_bytes(bom_md_bytes)
    assert offer._sniff(bom_md_path) is True

    # A10: Exact UTF-8 boundary slicing at POINTER_BYTES (65,536) vs invalid UTF-8 earlier in prefix.
    header_yaml = (
        b"softschema:\n  contract: ex:Doc/v1\n  schema: ../_schemas/Doc.schema.json\ntext: "
    )
    # Place 3-byte UTF-8 em-dash (E2 80 94) straddling byte 65,536 (1 byte before, 2 bytes after).
    pad_len = offer.POINTER_BYTES - len(header_yaml) - 1
    split_yaml = header_yaml + (b"a" * pad_len) + "—".encode() + b"tail\n"
    assert len(split_yaml) > offer.POINTER_BYTES
    assert offer.relative_schema_pointer("big.yaml", split_yaml) == "../_schemas/Doc.schema.json"

    header_md = (
        b"---\nsoftschema:\n  contract: ex:Doc/v1\n  schema: ../_schemas/Doc.schema.json\n---\n"
    )
    pad_md = offer.POINTER_BYTES - len(header_md) - 1
    split_md = header_md + (b"b" * pad_md) + "—".encode() + b"body\n"
    assert offer.relative_schema_pointer("big.md", split_md) == "../_schemas/Doc.schema.json"

    # Invalid UTF-8 byte earlier inside the 64 KiB prefix MUST return None (never silently ignored).
    bad_yaml = header_yaml + b"\xff" + (b"a" * (offer.POINTER_BYTES + 16))
    assert offer.relative_schema_pointer("bad.yaml", bad_yaml) is None
    bad_md = header_md + b"\xff" + (b"b" * (offer.POINTER_BYTES + 16))
    assert offer.relative_schema_pointer("bad.md", bad_md) is None

    # B5: BOM-prefixed >64 KiB YAML and Markdown with 1-, 2-, and 3-byte UTF-8 splits at byte 65,536.
    bom = b"\xef\xbb\xbf"
    for split_char, lead_bytes in (("—", 1), ("—", 2), ("😀", 1), ("😀", 2), ("😀", 3)):
        char_bytes = split_char.encode("utf-8")
        pad_y = offer.POINTER_BYTES - len(bom) - len(header_yaml) - lead_bytes
        bom_split_yaml = bom + header_yaml + (b"a" * pad_y) + char_bytes + b"tail\n"
        assert len(bom_split_yaml) > offer.POINTER_BYTES
        assert (
            offer.relative_schema_pointer("big_bom.yaml", bom_split_yaml)
            == "../_schemas/Doc.schema.json"
        )
        pad_m = offer.POINTER_BYTES - len(bom) - len(header_md) - lead_bytes
        bom_split_md = bom + header_md + (b"b" * pad_m) + char_bytes + b"body\n"
        assert len(bom_split_md) > offer.POINTER_BYTES
        assert (
            offer.relative_schema_pointer("big_bom.md", bom_split_md)
            == "../_schemas/Doc.schema.json"
        )
    assert offer.relative_schema_pointer("bad_bom.yaml", bom + bad_yaml) is None
    assert offer.relative_schema_pointer("bad_bom.md", bom + bad_md) is None

    # A9: pinned_index handles BOM-prefixed >4093 B `.md` and >64 KiB JSON/YAML schema pointers.
    from metabrowser.builtin_plugins.softschema import pinned_index
    from metabrowser.directory_content import resolve_content_directory
    from metabrowser.git.process import repository_store_target
    from metabrowser.git.tree_source import GitPath, git_revision_subject
    from metabrowser.source import SourceLease, SourceSession
    from metabrowser.storage_lease import cache_use_scope
    from tests.git_pin_harness import fast_import_store

    schema_bytes = json.dumps(
        {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "type": "object",
            "properties": {"id": {"type": "string"}, "pad": {"type": "string"}},
            "required": ["id", "pad"],
            "x-softschema": {"contract": "test.collection:Doc/v1"},
        }
    ).encode("utf-8")
    big_json_bytes = json.dumps(
        {
            "softschema": {
                "contract": "test.collection:Doc/v1",
                "envelope": "data",
                "schema": "../_schemas/Doc.schema.json",
            },
            "data": {"id": "Doc:big", "pad": "Z" * (offer.POINTER_BYTES + 1024)},
        }
    ).encode("utf-8")
    big_yaml_bytes = (
        "softschema:\n  contract: test.collection:Doc/v1\n  schema: ../_schemas/Doc.schema.json\n"
        f"pad: {'Y' * (offer.POINTER_BYTES + 1024)}\n"
    ).encode()
    store, commit = fast_import_store(
        tmp_path / "pinned-store",
        {
            b"_schemas/Doc.schema.json": schema_bytes,
            b"sub_bom/bom_long.md": bom_md_bytes,
            b"sub_big_json/big.json": big_json_bytes,
            b"sub_big_yaml/big.yaml": big_yaml_bytes,
        },
    )

    async def _check_pinned() -> None:
        subject = await git_revision_subject(
            target=repository_store_target(git_dir=store),
            commit_oid=commit,
            store_identity="fixture-a9",
        )
        session = SourceSession(subject, 1, SourceLease(1))
        try:
            for folder_name in (b"sub_bom", b"sub_big_json", b"sub_big_yaml"):
                wire = GitPath.from_segments(folder_name).to_wire()
                sub_dir = await resolve_content_directory(wire, session=session)
                assert sub_dir is not None
                scope = await pinned_index._scope(sub_dir)
                assert scope is not None
                # Every folder independently resolves `../_schemas/Doc.schema.json` to repo root!
                assert scope.parts == ()
        finally:
            await subject.aclose()

    with cache_use_scope():
        asyncio.run(_check_pinned())


def test_case_insensitive_denied_pointer_dirs_rejected(tmp_path: Path) -> None:
    """C1: `pointer_enters_denied_dir` normalizes case so `.GIT` / `NODE_MODULES` cannot bypass."""
    from starlette.testclient import TestClient

    from metabrowser.builtin_plugins.softschema import offer

    for denied_parts in (
        ("..", ".GIT", "evil.schema.json"),
        ("..", ".Git", "evil.schema.json"),
        ("..", "NODE_MODULES", "pkg", "x.schema.json"),
        ("..", "Node_Modules", "pkg", "x.schema.json"),
        (".VENV", "x.schema.json"),
        (".CACHE", "x.schema.json"),
        ("__PYCACHE__", "x.schema.json"),
    ):
        assert offer.pointer_enters_denied_dir(denied_parts) is True
    assert offer.is_valid_external_markdown_path("NODE_MODULES/secret.md") is False
    assert offer.is_valid_external_markdown_path("Node_Modules/nested/secret.md") is False

    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "evil.schema.json").write_text(
        json.dumps(
            {"x-softschema": {"contract": "ex:Evil/v1"}, "type": "object", "properties": {}}
        ),
        encoding="utf-8",
    )
    (tmp_path / "node_modules" / "pkg").mkdir(parents=True)
    (tmp_path / "node_modules" / "pkg" / "pkg.schema.json").write_text(
        json.dumps({"x-softschema": {"contract": "ex:Pkg/v1"}, "type": "object", "properties": {}}),
        encoding="utf-8",
    )
    (tmp_path / "sub").mkdir()
    rec_git_upper = tmp_path / "sub" / "evil_upper.json"
    rec_git_upper.write_text(
        json.dumps(
            {
                "softschema": {"contract": "ex:Evil/v1", "schema": "../.GIT/evil.schema.json"},
                "id": "e1",
            }
        ),
        encoding="utf-8",
    )
    rec_nm_upper = tmp_path / "sub" / "nm_upper.json"
    rec_nm_upper.write_text(
        json.dumps(
            {
                "softschema": {
                    "contract": "ex:Pkg/v1",
                    "schema": "../NODE_MODULES/pkg/pkg.schema.json",
                },
                "id": "p1",
            }
        ),
        encoding="utf-8",
    )

    assert offer._schema_pointer(rec_git_upper, tmp_path) is None
    assert offer._schema_pointer(rec_nm_upper, tmp_path) is None
    assert offer.collection_root(tmp_path / "sub", tmp_path) == (tmp_path / "sub").resolve()

    server._set_root_dir(tmp_path)
    with TestClient(server.app) as client:
        for rel in ("sub/evil_upper.json", "sub/nm_upper.json"):
            desc = client.get("/api/plugin/softschema/describe", params={"path": rel})
            assert desc.status_code == 200, desc.text
            assert desc.json()["state"] == "unbound"
            assert desc.json()["schema_path"] is None


def test_describe_offloads_prefilter_rejects_escaped_plain_yaml_and_caps_pure_yaml(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C2: `/describe` offloads pre-filter off event loop, rejects non-SoftSchema escaped YAML, and caps pure-Python YAML."""
    import threading

    import softschema.collection as ss_collection

    from metabrowser.builtin_plugins.softschema import routes

    assert routes._PURE_YAML_RECORD_MAX_BYTES == 64 * 1024

    server._set_root_dir(tmp_path)
    contracts = tmp_path / "contracts"
    contracts.mkdir()
    _schema(contracts, "Item", {"note": {"type": "string"}})
    docs = tmp_path / "docs"
    docs.mkdir()

    # 1. Plain non-SoftSchema YAML with escape sequence in value (`note: "\u2014"`):
    #    must be rejected BEFORE `scan_collection_reader` / pure-Python `ruamel.yaml`!
    plain_escaped_48k = docs / "plain_escaped_48k.yaml"
    plain_escaped_48k.write_text(
        '{note: "\\u2014"' + "".join(f",k{i}:1" for i in range(6000)) + "}\n",
        encoding="utf-8",
    )
    assert plain_escaped_48k.stat().st_size < routes._PURE_YAML_RECORD_MAX_BYTES

    plain_escaped_128k = docs / "plain_escaped_128k.yaml"
    plain_escaped_128k.write_text(
        '{note: "\\u2014"' + "".join(f",k{i}:1" for i in range(18000)) + "}\n",
        encoding="utf-8",
    )
    assert plain_escaped_128k.stat().st_size > 128 * 1024

    plain_escaped_md = docs / "plain_escaped.md"
    plain_escaped_md.write_text(
        "Just prose with a unicode escape \\u2014 inside.\n", encoding="utf-8"
    )

    # 2. Valid SoftSchema YAML records with escaped top-level keys (`\u0073`, line continuation)
    #    and a small repairable record MUST still succeed on `/describe`.
    escaped_key_yaml = docs / "escaped_key.yaml"
    escaped_key_yaml.write_text(
        '"\\u0073oftschema":\n'
        "  contract: test.collection:Item/v1\n"
        "  schema: ../contracts/Item.schema.json\n"
        "  envelope: data\n"
        "data:\n"
        "  id: Item:esc\n"
        '  note: "ok"\n',
        encoding="utf-8",
    )
    cont_key_yaml = docs / "cont_key.yaml"
    cont_key_yaml.write_text(
        '? "soft\\\n  schema"\n:\n'
        "  contract: test.collection:Item/v1\n"
        "  schema: ../contracts/Item.schema.json\n"
        "  envelope: data\n"
        "data:\n"
        "  id: Item:cont\n"
        '  note: "ok"\n',
        encoding="utf-8",
    )
    repairable_small_yaml = docs / "repairable_small.yaml"
    repairable_small_yaml.write_text(
        "softschema:\n"
        "  contract: test.collection:Item/v1\n"
        "  schema: ../contracts/Item.schema.json\n"
        "  envelope: data\n"
        "data:\n"
        "  id: Item:rep\n"
        "  note: Note: actually Q1\n",
        encoding="utf-8",
    )

    # 3. Hostile >64 KiB pure-Python YAML shapes: dense flow-mapping, repairable block+flow-list,
    #    oversized Markdown frontmatter, and `.json` payloads that would fall back to `ruamel.yaml`.
    dense_flow_70k = docs / "dense_flow_70k.yaml"
    dense_flow_70k.write_text(
        "{softschema: {contract: test.collection:Item/v1}"
        + "".join(f",k{i}:1" for i in range(10_500))
        + "}\n",
        encoding="utf-8",
    )
    assert dense_flow_70k.stat().st_size > routes._PURE_YAML_RECORD_MAX_BYTES

    repairable_70k = docs / "repairable_70k.yaml"
    repairable_70k.write_text(
        "softschema:\n  contract: test.collection:Item/v1\n"
        + "".join(f"k{i}: [1,2,3,4,5,6,7,8,9,0]\n" for i in range(2600))
        + "summary: Note: actually Q1\n",
        encoding="utf-8",
    )
    assert repairable_70k.stat().st_size > routes._PURE_YAML_RECORD_MAX_BYTES

    big_fm_md = docs / "big_frontmatter.md"
    big_fm_md.write_text(
        "---\nsoftschema:\n  contract: test.collection:Item/v1\n"
        + "".join(f"k{i}: [1,2,3,4,5,6,7,8,9,0]\n" for i in range(2600))
        + "---\nShort body\n",
        encoding="utf-8",
    )
    assert big_fm_md.stat().st_size > routes._PURE_YAML_RECORD_MAX_BYTES

    # 4. Legitimate 700 KiB Markdown record with small frontmatter + large Markdown prose body
    #    MUST still succeed even in pure-Python mode!
    big_body_md = docs / "big_body.md"
    big_body_md.write_text(
        "---\n"
        "softschema:\n"
        "  contract: test.collection:Item/v1\n"
        "  schema: ../contracts/Item.schema.json\n"
        "  envelope: data\n"
        "data:\n"
        "  id: Item:bigmd\n"
        "  note: ok\n"
        "---\n\n" + ("Prose paragraph line.\n" * 32_000),
        encoding="utf-8",
    )
    assert 512 * 1024 < big_body_md.stat().st_size < routes._RECORD_READ_MAX_BYTES

    # 5. Hostile >64 KiB `.json` payloads that bypass `_parse_json_subset` (`-0`, fake YAML)
    #    must be rejected in pure-Python mode before `scan_collection_reader` runs.
    negzero_json = docs / "negzero_70k.json"
    negzero_json.write_text(
        '{"softschema":{"contract":"test.collection:Item/v1"},"z":-0'
        + "".join(f',"k{i}":1' for i in range(9000))
        + "}\n",
        encoding="utf-8",
    )
    assert negzero_json.stat().st_size > routes._PURE_YAML_RECORD_MAX_BYTES

    fake_json_yaml = docs / "fake_yaml_70k.json"
    fake_json_yaml.write_text(repairable_70k.read_text(encoding="utf-8"), encoding="utf-8")

    # 6. Legitimate 70 KiB prose YAML record (rejected in pure mode, accepted in c-first mode).
    prose_70k = docs / "prose_70k.yaml"
    prose_70k.write_text(
        "softschema:\n"
        "  contract: test.collection:Item/v1\n"
        "  schema: ../contracts/Item.schema.json\n"
        "  envelope: data\n"
        "data:\n"
        "  id: Item:prose\n"
        "  note: |\n" + ("    " + "A" * 70 + "\n") * 1000,
        encoding="utf-8",
    )
    assert prose_70k.stat().st_size > routes._PURE_YAML_RECORD_MAX_BYTES

    scan_calls: list[str] = []
    orig_scan = ss_collection.scan_collection_reader

    def spy_scan(reader: Any, **kwargs: Any) -> Any:
        scan_calls.append(getattr(reader, "identity", ""))
        return orig_scan(reader, **kwargs)

    monkeypatch.setattr(ss_collection, "scan_collection_reader", spy_scan)

    # Track event-loop thread ID vs `_can_describe_record` execution thread ID.
    loop_threads: list[int] = []
    prefilter_threads: list[int] = []
    orig_prefilter = routes._can_describe_record

    def spy_prefilter(ext: str, raw: bytes) -> bool:
        prefilter_threads.append(threading.get_ident())
        return orig_prefilter(ext, raw)

    monkeypatch.setattr(routes, "_can_describe_record", spy_prefilter)

    plugins = [p for p in server._LOADED_PLUGINS if p.name in ("table", "softschema")]
    inner_app = Starlette(routes=build_plugin_routes(plugins))

    async def recording_asgi(scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] == "http":
            loop_threads.append(threading.get_ident())
        await inner_app(scope, receive, send)

    with TestClient(recording_asgi) as client:
        # Force pure mode explicitly for deterministic assertions regardless of host clib.
        monkeypatch.setattr(routes, "_is_pure_yaml_mode", lambda: True)

        # Rejected WITHOUT invoking `scan_collection_reader`:
        for rel in (
            "docs/plain_escaped_48k.yaml",
            "docs/plain_escaped_128k.yaml",
            "docs/plain_escaped.md",
            "docs/dense_flow_70k.yaml",
            "docs/repairable_70k.yaml",
            "docs/big_frontmatter.md",
            "docs/negzero_70k.json",
            "docs/fake_yaml_70k.json",
            "docs/prose_70k.yaml",
        ):
            scan_calls.clear()
            res = client.get("/api/plugin/softschema/describe", params={"path": rel})
            assert res.status_code == 404, f"{rel} should 404, got {res.status_code}: {res.text}"
            assert scan_calls == [], f"{rel} must not invoke scan_collection_reader"

        # Event-loop offload verified: every `_can_describe_record` ran off the ASGI loop thread!
        assert prefilter_threads and loop_threads
        assert set(prefilter_threads).isdisjoint(set(loop_threads))

        # Escaped SoftSchema keys, repairable small YAML, and 700 KiB frontmatter `.md` succeed:
        for rel, expected_state in (
            ("docs/escaped_key.yaml", "valid"),
            ("docs/cont_key.yaml", "valid"),
            ("docs/repairable_small.yaml", "repaired"),
            ("docs/big_body.md", "valid"),
        ):
            res = client.get("/api/plugin/softschema/describe", params={"path": rel})
            assert res.status_code == 200, f"{rel} failed: {res.text}"
            assert res.json()["state"] == expected_state

        # In `c-first` mode: plain 128 KiB escaped YAML STILL rejected without `scan_collection_reader`,
        # while legitimate 70 KiB prose YAML is accepted.
        monkeypatch.setattr(routes, "_is_pure_yaml_mode", lambda: False)
        scan_calls.clear()
        res_plain_c = client.get(
            "/api/plugin/softschema/describe", params={"path": "docs/plain_escaped_128k.yaml"}
        )
        assert res_plain_c.status_code == 404
        assert scan_calls == []

        res_prose_c = client.get(
            "/api/plugin/softschema/describe", params={"path": "docs/prose_70k.yaml"}
        )
        assert res_prose_c.status_code == 200, res_prose_c.text
        assert res_prose_c.json()["state"] == "valid"


def test_offer_read_rejects_non_regular_descriptors(tmp_path: Path) -> None:
    """C3: `offer._read` enforces `S_ISREG` and returns `None` for FIFOs and directories."""
    import os

    from metabrowser.builtin_plugins.softschema import offer

    sub = tmp_path / "subdir"
    sub.mkdir()
    assert offer._read(sub, offer.SNIFF_BYTES) is None

    fifo = tmp_path / "pipe.json"
    os.mkfifo(fifo)
    payload = b'{"softschema":{"contract":"ex:A/v1","schema":"../_schemas/A.schema.json"}}'
    keeper_fd = os.open(fifo, os.O_RDWR | os.O_NONBLOCK)
    try:
        os.write(keeper_fd, payload)
        assert offer._read(fifo, offer.SNIFF_BYTES) is None
        assert offer._sniff(fifo) is False
        assert offer._schema_pointer(fifo, tmp_path) is None
    finally:
        os.close(keeper_fd)


def test_softschema_object_array_subtables_column_promotion_and_targets(
    tmp_path: Path,
) -> None:
    """Object-array fields emit generic subtable cells, promote into default columns, and
    only attach standalone drill-down targets for JSON/YAML records (never Markdown)."""
    server._set_root_dir(tmp_path)
    contracts = tmp_path / "contracts"
    contracts.mkdir()
    _schema(
        contracts,
        "FactSet",
        {
            "id": {"type": "string"},
            "name": {"type": "string"},
            "facts": {
                "type": "array",
                "title": "Reported Facts",
                "items": {
                    "type": "object",
                    "properties": {
                        "metric": {"type": "string"},
                        "amount": {"type": "number"},
                    },
                },
            },
            # Items node omits explicit `"type": "object"` and declares `"properties"` only.
            "notes": {
                "type": "array",
                "items": {
                    "properties": {
                        "author": {"type": "string"},
                        "note": {"type": "string"},
                    }
                },
            },
            "meta": {"type": "object"},
            **{f"sparse_{i}": {"type": "string"} for i in range(1, 11)},
        },
        required=["id", "name"],
    )

    # 1. Enveloped JSON record with 14 facts (> SUBTABLE_INLINE_MAX_ROWS).
    facts_14 = [
        {"nested": {"seq": i}, "metric": f"m{i}", "amount": i * 10, "unit": "USD"}
        for i in range(1, 15)
    ]
    _record(
        tmp_path,
        "sets",
        "FactSet",
        "alpha",
        {
            "name": "Alpha",
            "facts": facts_14,
            "notes": [{"author": "Ada", "note": "checked"}],
            "meta": {"source": "filing"},
            "sparse_1": "only-on-alpha",
        },
    )

    # 2. Root (un-enveloped) YAML record with 3 facts (<= SUBTABLE_INLINE_MAX_ROWS) and empty notes.
    yaml_path = tmp_path / "sets" / "beta.yaml"
    yaml_path.write_text(
        "softschema:\n"
        "  contract: test.collection:FactSet/v1\n"
        "  schema: ../contracts/FactSet.schema.json\n"
        "  status: enforced\n"
        "id: FactSet:beta\n"
        "name: Beta\n"
        "facts:\n"
        "  - metric: rev\n"
        "    amount: 50\n"
        "  - metric: ebit\n"
        "    amount: 12\n"
        "  - metric: cash\n"
        "    amount: 30\n"
        "notes: []\n",
        encoding="utf-8",
    )

    # 3. Markdown frontmatter record with 2 facts -> must NEVER emit a standalone target!
    md_path = tmp_path / "sets" / "gamma.md"
    md_path.write_text(
        "---\n"
        "softschema:\n"
        "  contract: test.collection:FactSet/v1\n"
        "  schema: ../contracts/FactSet.schema.json\n"
        "  envelope: data\n"
        "  status: enforced\n"
        "data:\n"
        "  id: FactSet:gamma\n"
        "  name: Gamma\n"
        "  facts:\n"
        "    - metric: users\n"
        "      amount: 420\n"
        "    - metric: churn\n"
        "      amount: 2\n"
        "  notes: []\n"
        "---\n"
        "# Gamma commentary\n",
        encoding="utf-8",
    )

    plugins = [p for p in server._LOADED_PLUGINS if p.name in ("table", "softschema", "structured")]
    with TestClient(Starlette(routes=build_plugin_routes(plugins))) as client:
        table_id = "test.collection:FactSet/v1"
        schema_res = client.get(
            "/api/plugin/table/schema",
            params={"path": "", "table": table_id, "wait": "1"},
        )
        assert schema_res.status_code == 200, schema_res.text
        default_cols = schema_res.json()["default_columns"]
        # Populated object-array columns (`facts`, `notes`) promote into Step 3 ahead of
        # sparse scalars (`sparse_1`) and plain objects (`meta`).
        assert "facts" in default_cols and "notes" in default_cols
        assert default_cols.index("facts") < default_cols.index("sparse_1")
        assert "meta" not in default_cols or default_cols.index("facts") < default_cols.index(
            "meta"
        )

        rows_res = client.get(
            "/api/plugin/table/rows",
            params={"path": "", "table": table_id, "wait": "1"},
        )
        assert rows_res.status_code == 200, rows_res.text
        by_name = {row["cells"]["name"]: row for row in rows_res.json()["rows"]}

        # Enveloped JSON grid cell: lightweight, has `/data/facts` target, NO preview_rows.
        alpha_facts = by_name["Alpha"]["cells"]["facts"]["subtable"]
        assert alpha_facts["count"] == 14
        assert alpha_facts["label"] == "Reported Facts"
        assert alpha_facts["target"] == {"path": "sets/alpha.json", "table": "/data/facts"}
        assert "preview_rows" not in alpha_facts
        assert alpha_facts["columns"][:3] == ["metric", "amount", "unit"]

        # Un-enveloped YAML grid cell: target points at `/facts`; empty `notes` has count 0 & no target.
        beta_facts = by_name["Beta"]["cells"]["facts"]["subtable"]
        assert beta_facts["count"] == 3
        assert beta_facts["target"] == {"path": "sets/beta.yaml", "table": "/facts"}
        assert "preview_rows" not in beta_facts
        beta_notes = by_name["Beta"]["cells"]["notes"]["subtable"]
        assert beta_notes["count"] == 0
        assert "target" not in beta_notes

        # Markdown frontmatter grid cell: NO target so Record Detail renders inline.
        gamma_facts = by_name["Gamma"]["cells"]["facts"]["subtable"]
        assert gamma_facts["count"] == 2
        assert "target" not in gamma_facts
        assert "preview_rows" not in gamma_facts

        # Record Detail payloads carry bounded preview_rows.
        alpha_rec = client.get(
            "/api/plugin/table/record",
            params={"path": "", "table": table_id, "key": by_name["Alpha"]["key"], "wait": "1"},
        ).json()
        alpha_rec_facts = alpha_rec["cells"]["facts"]["subtable"]
        assert alpha_rec_facts["count"] == 14
        assert len(alpha_rec_facts["preview_rows"]) == 5
        assert alpha_rec_facts["target"] == {"path": "sets/alpha.json", "table": "/data/facts"}

        beta_rec = client.get(
            "/api/plugin/table/record",
            params={"path": "", "table": table_id, "key": by_name["Beta"]["key"], "wait": "1"},
        ).json()
        assert len(beta_rec["cells"]["facts"]["subtable"]["preview_rows"]) == 3

        gamma_rec = client.get(
            "/api/plugin/table/record",
            params={"path": "", "table": table_id, "key": by_name["Gamma"]["key"], "wait": "1"},
        ).json()
        gamma_rec_facts = gamma_rec["cells"]["facts"]["subtable"]
        assert "target" not in gamma_rec_facts
        assert gamma_rec_facts["preview_rows"] == [
            {"metric": "users", "amount": 420},
            {"metric": "churn", "amount": 2},
        ]

        # Drilling into both JSON and YAML targets through the shared table routes succeeds.
        drill_json = client.get(
            "/api/plugin/table/rows",
            params={"path": "sets/alpha.json", "table": "/data/facts"},
        )
        assert drill_json.status_code == 200, drill_json.text
        assert drill_json.json()["count"] == 14

        drill_yaml = client.get(
            "/api/plugin/table/rows",
            params={"path": "sets/beta.yaml", "table": "/facts"},
        )
        assert drill_yaml.status_code == 200, drill_yaml.text
        assert drill_yaml.json()["count"] == 3

    # Pinned-style `source_wire` rewrites subtable target paths in both rows() and record()
    # without mutating the cached collection projection.
    idx = indexer.index_for(tmp_path.resolve(), tmp_path.resolve())
    version = idx.request(wait=indexer.INDEX_WAIT_SECONDS)
    pinned_src = source.CollectionSource(
        version,
        identity=("filesystem", str(tmp_path.resolve()), str(tmp_path.resolve()), ""),
        root_wire="",
        folder_prefix="",
        source_wire=lambda rel: f"g1/{rel}",
    )
    pinned_page = pinned_src.rows("test.collection:FactSet/v1", TableQuery(), Budget.start())
    pinned_alpha = next(r for r in pinned_page.rows if r.cells.get("name") == "Alpha")
    assert pinned_alpha.cells["facts"]["subtable"]["target"] == {
        "path": "g1/sets/alpha.json",
        "table": "/data/facts",
    }
    pinned_rec = pinned_src.record("test.collection:FactSet/v1", pinned_alpha.key, Budget.start())
    assert pinned_rec.cells["facts"]["subtable"]["target"] == {
        "path": "g1/sets/alpha.json",
        "table": "/data/facts",
    }
