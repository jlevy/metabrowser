"""The generic JSONL / NDJSON table source through ``/api/plugin/table/*`` and ``/api/file``.

Covers ``.jsonl``, ``.ndjson``, compressed ``.jsonl.gz`` / ``.ndjson.gz``, Git pins,
type inference (including homogeneous scalar lists), sorting, filtering, search,
malformed and non-object lines, bounds, cache invalidation, and non-hijacking of
``agent-log`` and ``event-log`` files.
"""

from __future__ import annotations

import asyncio
import gzip
import json
import os
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest
from starlette.applications import Starlette
from starlette.testclient import TestClient

from metabrowser import server
from metabrowser.builtin_plugins.unknown_jsonl import source as jsonl_source
from metabrowser.git.tree_source import GitPath
from metabrowser.plugin_loader.manifest import PLUGIN_SDK_VERSION, PluginManifest
from metabrowser.plugin_loader.static_assets import build_plugin_routes
from metabrowser.table_source import (
    TABLE_CARD_MAX_FIELDS,
    TABLE_CELL_PREVIEW_CHARS,
    TABLE_TOKEN_MAX_CHARS,
    Budget,
)
from tests.git_pin_harness import fast_import_store, pinned_client

REPO_ROOT = Path(__file__).resolve().parents[1]
AGENT_FIXTURES = Path(__file__).parent / "fixtures" / "agent-logs"


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    server._set_root_dir(tmp_path)
    jsonl_source.JSONL_CACHE.clear()
    table = [plugin for plugin in server._LOADED_PLUGINS if plugin.name == "table"]
    with TestClient(Starlette(routes=build_plugin_routes(table))) as test_client:
        yield test_client
    jsonl_source.JSONL_CACHE.clear()


Param = str | list[str]


def _get(client: TestClient, route: str, path: str, **params: Param) -> tuple[int, dict[str, Any]]:
    response = client.get(f"/api/plugin/table/{route}", params={"path": path, **params})
    return response.status_code, response.json()


def _ok(client: TestClient, route: str, path: str, **params: Param) -> dict[str, Any]:
    status, body = _get(client, route, path, **params)
    assert status == 200, body
    return body


def _rows(client: TestClient, path: str, **params: Param) -> dict[str, Any]:
    return _ok(client, "rows", path, **params)


def _cells(body: dict[str, Any]) -> list[dict[str, Any]]:
    return [row["cells"] for row in body["rows"]]


def _keys(body: dict[str, Any]) -> list[str]:
    return [row["key"] for row in body["rows"]]


def _api_file(path: str) -> dict[str, Any]:
    class _Query:
        def __init__(self, params: dict[str, str]) -> None:
            self._params = params

        def get(self, key: str, default: str = "") -> str:
            return self._params.get(key, default)

    request = Mock(spec=["query_params", "headers"])
    request.query_params = _Query({"path": path})
    request.headers = {}
    response = asyncio.run(server.api_file(request))
    return json.loads(bytes(response.body))


# ── Manifest & classification parity (.jsonl / .ndjson / .gz) ──


def test_manifest_allows_core_unknown_jsonl_table_source_without_offer() -> None:
    manifest = PluginManifest.model_validate(
        {
            "plugin": {
                "name": "custom-jsonl",
                "sdk_version": PLUGIN_SDK_VERSION,
                "requires": ["table"],
            },
            "table_source": [{"kind": "unknown-jsonl", "adapter": "m:a"}],
        }
    )
    assert manifest.validate_consistency() == []

    with_offer = PluginManifest.model_validate(
        {
            "plugin": {
                "name": "custom-jsonl",
                "sdk_version": PLUGIN_SDK_VERSION,
                "requires": ["table"],
            },
            "table_source": [{"kind": "unknown-jsonl", "adapter": "m:a", "offer": "m:o"}],
        }
    )
    assert any("only a folder table source" in p for p in with_offer.validate_consistency())


@pytest.mark.parametrize("name", ["sample.jsonl", "sample.ndjson"])
def test_jsonl_and_ndjson_expose_log_table_and_raw_views(tmp_path: Path, name: str) -> None:
    server._set_root_dir(tmp_path)
    (tmp_path / name).write_text('{"id": 1, "msg": "ok"}\n', encoding="utf-8")
    result = _api_file(name)
    assert result["type"] == "jsonl"
    assert result["kind"] == "unknown-jsonl"
    assert [(v["id"], v.get("key"), bool(v.get("default"))) for v in result["views"]] == [
        ("log", "v", True),
        ("table", "a", False),
        ("raw", "s", False),
    ]
    table_view = next(v for v in result["views"] if v["id"] == "table")
    assert table_view["container_class"] == "content-body table-view-host"
    assert table_view["printable"] is True
    assert table_view["print_profile"] == "table"
    assert table_view["render_runtime"] == "client"


@pytest.mark.parametrize("name", ["data.jsonl", "data.ndjson", "data.jsonl.gz", "data.ndjson.gz"])
def test_jsonl_ndjson_and_gzipped_streams_open_as_single_keyless_table(
    client: TestClient, tmp_path: Path, name: str
) -> None:
    payload = b'{"name":"Ada","score":10}\n{"name":"Bob","score":20}\n'
    target = tmp_path / name
    target.write_bytes(gzip.compress(payload) if name.endswith(".gz") else payload)

    tables = _ok(client, "tables", name)
    assert tables["tables"] == [
        {
            "id": "",
            "label": name,
            "group": "tables",
            "keyed": False,
            "estimate": None,
            "path": name,
        }
    ]
    rows = _rows(client, name)
    assert _keys(rows) == ["@1", "@2"]
    assert _cells(rows) == [{"name": "Ada", "score": 10}, {"name": "Bob", "score": 20}]


def test_agent_log_and_event_log_files_are_not_hijacked(client: TestClient, tmp_path: Path) -> None:
    claude = tmp_path / "claude-session.jsonl"
    claude.write_text((AGENT_FIXTURES / "claude-transcript.jsonl").read_text(encoding="utf-8"))
    codex = tmp_path / "codex-rollout.jsonl"
    codex.write_text((AGENT_FIXTURES / "codex-rollout.jsonl").read_text(encoding="utf-8"))
    event_log = tmp_path / "events-20260101T000000Z-p123-001.jsonl"
    event_log.write_text(
        '{"ts":"2026-01-01T00:00:00Z","kind":"http.request","duration_ms":12}\n',
        encoding="utf-8",
    )

    assert _api_file("claude-session.jsonl")["kind"] == "agent-log"
    assert _api_file("codex-rollout.jsonl")["kind"] == "agent-log"
    assert _api_file("events-20260101T000000Z-p123-001.jsonl")["kind"] == "event-log"

    for filename, expected_kind in (
        ("claude-session.jsonl", "agent-log"),
        ("codex-rollout.jsonl", "agent-log"),
        ("events-20260101T000000Z-p123-001.jsonl", "event-log"),
    ):
        status, body = _get(client, "schema", filename)
        assert (status, body["code"], body["kind"]) == (404, "not_a_table_source", expected_kind)


# ── Type inference, scalar lists, special values ──────────────


def test_type_inference_covers_scalars_dates_lists_json_and_unknown(
    client: TestClient, tmp_path: Path
) -> None:
    lines = [
        {
            "i": 1,
            "r": 1,
            "b": True,
            "d": "2024-01-02",
            "dt": "2024-01-02T09:00:00Z",
            "s": "hello",
            "tags": ["math", "engines"],
            "nums": [1, 2, 3],
            "mixed_list": ["a", 1],
            "nested_list": [{"k": 1}],
            "empty_list": [],
            "meta": {"born": 1815},
            "mixed": 42,
            "only_null": None,
        },
        {
            "i": 2,
            "r": 2.5,
            "b": False,
            "d": "2024-02-03",
            "dt": "2024-02-03 10:30:00",
            "s": "world",
            "tags": ["code"],
            "nums": [4, None],
            "mixed_list": [2],
            "nested_list": [],
            "empty_list": [],
            "meta": None,
            "mixed": "forty-two",
            "only_null": None,
        },
    ]
    (tmp_path / "types.jsonl").write_text(
        "\n".join(json.dumps(item) for item in lines) + "\n", encoding="utf-8"
    )
    schema = _ok(client, "schema", "types.jsonl")
    by_name = {f["name"]: f for f in schema["fields"]}

    assert (by_name["i"]["type"], by_name["i"]["numeric"], by_name["i"]["sortable"]) == (
        "integer",
        True,
        True,
    )
    assert (by_name["r"]["type"], by_name["r"]["numeric"], by_name["r"]["sortable"]) == (
        "real",
        True,
        True,
    )
    assert (by_name["b"]["type"], by_name["b"]["numeric"], by_name["b"]["sortable"]) == (
        "boolean",
        False,
        True,
    )
    assert by_name["d"]["type"] == "date" and by_name["d"]["sort_note"] is not None
    assert by_name["dt"]["type"] == "datetime" and by_name["dt"]["sort_note"] is not None
    assert by_name["s"]["type"] == "text"
    # Homogeneous scalar lists infer list=True with element type, filterable, unsortable, non-numeric.
    assert (
        by_name["tags"]["type"],
        by_name["tags"]["list"],
        by_name["tags"]["sortable"],
        by_name["tags"]["filterable"],
        by_name["tags"]["numeric"],
    ) == ("text", True, False, True, False)
    assert (
        by_name["nums"]["type"],
        by_name["nums"]["list"],
        by_name["nums"]["sortable"],
        by_name["nums"]["filterable"],
        by_name["nums"]["numeric"],
    ) == ("integer", True, False, True, False)
    # Heterogeneous, nested-object, and empty-only lists remain json.
    assert (by_name["mixed_list"]["type"], by_name["mixed_list"]["list"]) == ("json", False)
    assert (by_name["nested_list"]["type"], by_name["nested_list"]["list"]) == ("json", False)
    assert (by_name["empty_list"]["type"], by_name["empty_list"]["list"]) == ("json", False)
    assert (by_name["meta"]["type"], by_name["meta"]["sortable"]) == ("json", False)
    assert (by_name["mixed"]["type"], by_name["mixed"]["sortable"]) == ("unknown", True)
    assert by_name["only_null"]["type"] == "text"

    rows = _rows(client, "types.jsonl")
    first = rows["rows"][0]["cells"]
    assert first["tags"] == ["math", "engines"]
    assert first["nums"] == [1, 2, 3]
    assert first["meta"] == {"json": {"born": 1815}}
    assert first["mixed_list"] == {"json": ["a", 1]}


def test_bom_blank_lines_empty_file_and_duplicate_or_empty_keys(
    client: TestClient, tmp_path: Path
) -> None:
    (tmp_path / "empty.jsonl").write_text("   \n\n", encoding="utf-8")
    empty = _rows(client, "empty.jsonl")
    assert (empty["columns"], empty["rows"], empty["count"], empty["complete"]) == (
        [],
        [],
        0,
        True,
    )

    (tmp_path / "bom.ndjson").write_bytes(
        b'\xef\xbb\xbf\n{"": "first", "field_1": "clash"}\n\n{"": "second"}\n'
    )
    body = _rows(client, "bom.ndjson")
    assert body["columns"] == ["field_1", "field_1_2"]
    assert _cells(body) == [
        {"field_1": "first", "field_1_2": "clash"},
        {"field_1": "second"},
    ]


def test_contradictions_past_sample_big_ints_infinities_nan_and_surrogates(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(jsonl_source, "JSONL_TYPE_SAMPLE_ROWS", 2)
    raw = "\n".join(
        [
            '{"n": 1, "r": 1.5, "tags": ["a"], "s": "ok"}',
            '{"n": 2, "r": 2.5, "tags": ["b"], "s": "ok2"}',
            '{"n": "oops", "r": NaN, "tags": [1, 2], "s": "\\uD800bad"}',
            '{"n": 99999999999999999999, "r": Infinity, "tags": "notalist", "s": "fin"}',
            '{"n": 3, "r": -Infinity, "tags": [], "s": "neg"}',
        ]
    )
    (tmp_path / "edge.jsonl").write_text(raw + "\n", encoding="utf-8")

    rows = _rows(client, "edge.jsonl")
    assert _cells(rows)[2] == {
        "n": {"value": "oops", "stored": "text"},
        "r": {"real": "nan"},
        "tags": {"value": {"json": [1, 2]}, "stored": "json"},
        "s": {"text": "\ufffdbad", "invalid_utf8": True},
    }
    assert _cells(rows)[3] == {
        "n": {"int": "99999999999999999999"},
        "r": {"real": "inf"},
        "tags": {"value": "notalist", "stored": "text"},
        "s": "fin",
    }
    # NaN is treated as null for null/contains/search/sort, while +/-Infinity sort at extremes.
    assert _keys(_rows(client, "edge.jsonl", **{"f.r": "null"})) == ["@3"]
    assert _keys(_rows(client, "edge.jsonl", **{"f.r": "contains:"})) == ["@1", "@2", "@4", "@5"]
    assert _keys(_rows(client, "edge.jsonl", q="NaN")) == []
    assert _keys(_rows(client, "edge.jsonl", sort="r")) == ["@3", "@5", "@1", "@2", "@4"]


# ── Sorting, cursor paging, filtering, search, records, cards ─


def test_sort_cursor_paging_filters_and_search(client: TestClient, tmp_path: Path) -> None:
    records = [
        {"name": "Ada", "age": 36, "score": 1.5, "tags": ["math", "engines"], "meta": {"k": "m1"}},
        {"name": "Bob", "age": None, "score": 2.25, "tags": [], "meta": {"k": "m2"}},
        {"name": "Cy", "age": 29, "score": 3.0, "tags": ["ops"], "meta": {"k": "m3"}},
        {"name": "Dee", "age": 36, "score": 0.5},
    ]
    (tmp_path / "people.ndjson").write_text(
        "\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8"
    )

    # Nulls first ascending, last descending, positional tie-breaking.
    assert _keys(_rows(client, "people.ndjson", sort="age")) == ["@2", "@3", "@1", "@4"]
    assert _keys(_rows(client, "people.ndjson", sort="age", order="desc")) == [
        "@4",
        "@1",
        "@3",
        "@2",
    ]

    # Cursor paging across every row without gaps or duplicates.
    for sort in (None, "age", "name"):
        for order in ("asc", "desc"):
            params: dict[str, Param] = {"order": order, **({"sort": sort} if sort else {})}
            expected = _keys(_rows(client, "people.ndjson", **params))
            seen: list[str] = []
            after: str | None = None
            while True:
                page = _rows(
                    client,
                    "people.ndjson",
                    limit="2",
                    **params,
                    **({"after": after} if after else {}),
                )
                seen.extend(_keys(page))
                after = page["next_after"]
                if after is None:
                    break
            assert seen == expected

    # Filters: typed comparisons, NULL exclusion on contains:, scalar list contains:, bad sort.
    assert _keys(_rows(client, "people.ndjson", **{"f.age": "ge:36"})) == ["@1", "@4"]
    assert _keys(_rows(client, "people.ndjson", **{"f.age": "null"})) == ["@2"]
    assert _keys(_rows(client, "people.ndjson", **{"f.age": "contains:"})) == ["@1", "@3", "@4"]
    assert _keys(_rows(client, "people.ndjson", **{"f.tags": "contains:engines"})) == ["@1"]
    # Empty contains on list includes present [] and excludes absent row @4.
    assert _keys(_rows(client, "people.ndjson", **{"f.tags": "contains:"})) == ["@1", "@2", "@3"]
    assert _keys(_rows(client, "people.ndjson", **{"f.meta": "contains:m2"})) == ["@2"]

    status, bad_sort = _get(client, "rows", "people.ndjson", sort="tags")
    assert (status, bad_sort["code"]) == (400, "bad_query")
    status, bad_filter = _get(client, "rows", "people.ndjson", **{"f.age": "gt:notanint"})
    assert (status, bad_filter["code"]) == (400, "bad_query")

    # Multi-type q search includes scalar list fields and excludes json fields.
    found = _rows(client, "people.ndjson", q="ENGINES")
    assert _keys(found) == ["@1"]
    assert found["searched"] == ["name", "age", "score", "tags"]
    assert _keys(_rows(client, "people.ndjson", q="2.25")) == ["@2"]
    assert _keys(_rows(client, "people.ndjson", q="m2")) == []


def test_long_preview_record_card_and_positional_cursor(client: TestClient, tmp_path: Path) -> None:
    long_text = "x" * (TABLE_CELL_PREVIEW_CHARS + 25)
    long_sort = "z" * TABLE_TOKEN_MAX_CHARS
    fields = {f"c{n}": f"v{n}" for n in range(TABLE_CARD_MAX_FIELDS + 4)}
    fields["c0"] = long_sort + "a"
    fields["big"] = long_text
    row2 = {**fields, "c0": long_sort + "b", "big": "short"}
    (tmp_path / "wide.jsonl").write_text(
        json.dumps(fields) + "\n" + json.dumps(row2) + "\n", encoding="utf-8"
    )

    page = _rows(client, "wide.jsonl", sort="c0", limit="1")
    assert page["rows"][0]["cells"]["big"] == {
        "text": "x" * TABLE_CELL_PREVIEW_CHARS,
        "length": len(long_text),
    }
    assert page["next_after"] == f"@1.{page['generation']}"
    page2 = _rows(client, "wide.jsonl", sort="c0", limit="1", after=page["next_after"])
    assert _keys(page2) == ["@2"]

    record = _ok(client, "record", "wide.jsonl", key="@1", generation=page["generation"])
    assert record["positional"] is True
    assert record["generation_moved"] is False
    assert record["cells"]["big"] == long_text
    assert "diagnostics" not in record

    card = _ok(client, "card", "wide.jsonl", key="@2")
    assert len(card["cells"]) == TABLE_CARD_MAX_FIELDS


# ── Malformed and non-object lines ────────────────────────────


@pytest.mark.parametrize(
    ("content", "detail_hint"),
    [
        ("not json at all\nstill broken\n", "invalid JSON"),
        ("1\n2\n3\n", "a number"),
        ('["a", "b"]\n[1, 2]\n', "a list"),
        ('"just a string"\nnull\ntrue\n', "text"),
    ],
)
def test_file_with_no_json_objects_is_refused_and_cached(
    client: TestClient, tmp_path: Path, content: str, detail_hint: str
) -> None:
    (tmp_path / "bad.jsonl").write_text(content, encoding="utf-8")
    status, body = _get(client, "schema", "bad.jsonl")
    assert status == 422
    assert body["code"] == "source_unreadable"
    assert body["error"] == "This JSONL file does not hold JSON objects to show as a table."
    assert detail_hint in body["detail"]
    # Refusal is cached per generation.
    cached_keys = jsonl_source.JSONL_CACHE.keys()
    assert "bad.jsonl" in cached_keys
    status2, body2 = _get(client, "rows", "bad.jsonl")
    assert (status2, body2["code"], body2["error"]) == (status, body["code"], body["error"])


def test_mixed_valid_and_bad_lines_are_preserved_honestly(
    client: TestClient, tmp_path: Path
) -> None:
    # Clean file has zero synthetic diagnostic columns.
    (tmp_path / "clean.jsonl").write_text('{"a": 1}\n{"a": 2}\n', encoding="utf-8")
    assert _rows(client, "clean.jsonl")["columns"] == ["a"]

    # Mixed file preserves every non-blank line at its exact position with diagnostics.
    mixed_bytes = (
        b'{"name": "Ada", "n": 1}\n'
        b"{broken json\n"
        b"[1, 2, 3]\n"
        b'{"name": "Bob", "n": 2}\n'
        b'{"name": "\xff"}\n'
    )
    (tmp_path / "mixed.jsonl").write_bytes(mixed_bytes)
    body = _rows(client, "mixed.jsonl")
    assert body["columns"] == ["name", "n", "$parse_error", "$raw"]
    assert _keys(body) == ["@1", "@2", "@3", "@4", "@5"]
    cells = _cells(body)
    assert cells[0] == {"name": "Ada", "n": 1}
    assert cells[3] == {"name": "Bob", "n": 2}
    assert set(cells[1]) == {"$parse_error", "$raw"}
    assert "invalid JSON" in cells[1]["$parse_error"]
    assert cells[1]["$raw"] == "{broken json"
    assert set(cells[2]) == {"$parse_error", "$raw"}
    assert "got a list" in cells[2]["$parse_error"]
    assert cells[2]["$raw"] == "[1, 2, 3]"
    assert set(cells[4]) == {"$parse_error", "$raw"}
    assert "invalid UTF-8" in cells[4]["$parse_error"]

    # Users can filter straight to broken lines.
    broken = _rows(client, "mixed.jsonl", **{"f.$parse_error": "notnull"})
    assert _keys(broken) == ["@2", "@3", "@5"]

    # Record view attaches row diagnostics for bad lines and omits them for clean lines.
    rec_ok = _ok(client, "record", "mixed.jsonl", key="@1")
    assert "diagnostics" not in rec_ok
    rec_bad = _ok(client, "record", "mixed.jsonl", key="@2")
    assert len(rec_bad["diagnostics"]) == 1
    assert rec_bad["diagnostics"][0].startswith("Line 2: invalid JSON")
    assert rec_bad["cells"]["$raw"] == "{broken json"

    # Card on a bad line carries a readable diagnostic label instead of None.
    card_bad = _ok(client, "card", "mixed.jsonl", key="@3")
    assert isinstance(card_bad["label"], str) and "Line 3:" in card_bad["label"]


def test_synthetic_diagnostic_columns_avoid_name_collisions(
    client: TestClient, tmp_path: Path
) -> None:
    (tmp_path / "collide.jsonl").write_text(
        '{"$parse_error": "user-val", "$raw": "user-raw"}\nnot-json\n',
        encoding="utf-8",
    )
    body = _rows(client, "collide.jsonl")
    assert body["columns"] == ["$parse_error", "$raw", "$parse_error_2", "$raw_2"]
    assert _cells(body)[0] == {"$parse_error": "user-val", "$raw": "user-raw"}
    assert set(_cells(body)[1]) == {"$parse_error_2", "$raw_2"}


# ── Truncation caps, cache invalidation, budgets ──────────────


def test_byte_cap_drops_incomplete_trailing_line_and_marks_truncated(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    content = '{"n":1}\n{"n":2}\n{"n":3}\n{"n":4}\n'
    # Cut mid-way through the 3rd line.
    monkeypatch.setattr(jsonl_source, "JSONL_PARSE_MAX_BYTES", 20)
    (tmp_path / "cut.jsonl").write_text(content, encoding="utf-8")
    body = _rows(client, "cut.jsonl")
    assert _cells(body) == [{"n": 1}, {"n": 2}]
    assert (body["complete"], body["truncated"], body["reason"]) == (
        False,
        True,
        "source_truncated",
    )
    assert (body["count"], body["count_complete"]) == (2, False)

    # Cut cleanly right on a newline boundary after line 2: keeps line 2, still marks truncated.
    monkeypatch.setattr(jsonl_source, "JSONL_PARSE_MAX_BYTES", 16)
    (tmp_path / "exact.jsonl").write_text(content, encoding="utf-8")
    exact = _rows(client, "exact.jsonl")
    assert _cells(exact) == [{"n": 1}, {"n": 2}]
    assert (exact["complete"], exact["truncated"], exact["count_complete"]) == (False, True, False)

    # First line alone exceeds the byte cap: refuses honestly.
    monkeypatch.setattr(jsonl_source, "JSONL_PARSE_MAX_BYTES", 10)
    (tmp_path / "huge_line.jsonl").write_text('{"long":"' + "a" * 50 + '"}\n', encoding="utf-8")
    status, err = _get(client, "schema", "huge_line.jsonl")
    assert status == 422 and err["code"] == "source_unreadable"


@pytest.mark.parametrize(
    ("bound", "value", "expected_rows"),
    [
        ("JSONL_MAX_ROWS", 3, 3),
        ("JSONL_MAX_CELLS", 6, 3),
    ],
)
def test_row_and_cell_caps_truncate_cleanly(
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    bound: str,
    value: int,
    expected_rows: int,
) -> None:
    monkeypatch.setattr(jsonl_source, bound, value)
    (tmp_path / "caps.jsonl").write_text(
        "\n".join(json.dumps({"a": n, "b": n * 10}) for n in range(1, 7)) + "\n",
        encoding="utf-8",
    )
    body = _rows(client, "caps.jsonl")
    assert len(body["rows"]) == expected_rows
    assert (body["complete"], body["truncated"], body["reason"], body["count_complete"]) == (
        False,
        True,
        "source_truncated",
        False,
    )


def test_field_cap_truncates_schema_while_keeping_exact_row_count(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(jsonl_source, "JSONL_MAX_FIELDS", 3)
    (tmp_path / "wide.jsonl").write_text(
        '{"a":1,"b":2,"c":3,"d":4}\n{"a":5,"b":6,"e":7}\n', encoding="utf-8"
    )
    body = _rows(client, "wide.jsonl")
    assert body["columns"] == ["a", "b", "c"]
    assert (body["complete"], body["truncated"], body["reason"]) == (
        False,
        True,
        "source_truncated",
    )
    assert (body["count"], body["count_complete"]) == (2, True)


def test_cache_eviction_generation_refresh_and_root_switch_clearing(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(jsonl_source, "JSONL_CACHE_MAX_ENTRIES", 2)
    for i in range(4):
        (tmp_path / f"f{i}.jsonl").write_text(f'{{"n": {i}}}\n', encoding="utf-8")
        _rows(client, f"f{i}.jsonl")
    cached_keys = jsonl_source.JSONL_CACHE.keys()
    assert len(cached_keys) == 2
    assert "f0.jsonl" not in cached_keys

    # Modifying a file advances its generation and re-parses.
    target = tmp_path / "f3.jsonl"
    before = _ok(client, "record", "f3.jsonl", key="@1")
    target.write_text('{"n": 999}\n', encoding="utf-8")
    stamp = time.time() + 5
    os.utime(target, (stamp, stamp))
    after = _ok(client, "record", "f3.jsonl", key="@1", generation=before["generation"])
    assert (after["generation_moved"], after["cells"]) == (True, {"n": 999})

    # Root switch clears the cache.
    other = tmp_path / "other"
    other.mkdir()
    server._set_root_dir(other)
    assert jsonl_source.JSONL_CACHE.keys() == []


def test_exhausted_budget_returns_partial_scan_and_refuses_unbuilt_sort(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = 3 * jsonl_source.JSONL_BUDGET_CHECK_ROWS
    (tmp_path / "nums.jsonl").write_text(
        "\n".join(json.dumps({"n": i}) for i in range(rows)) + "\n", encoding="utf-8"
    )
    _rows(client, "nums.jsonl")  # prime cache before spending budget

    def spent(cls: type[Budget], seconds: float = 0.0) -> Budget:
        return Budget(0)

    monkeypatch.setattr(Budget, "start", classmethod(spent))
    partial = _rows(client, "nums.jsonl", **{"f.n": "ge:0"}, limit="3")
    assert (partial["complete"], partial["reason"], partial["examined"]) == (
        False,
        "budget",
        jsonl_source.JSONL_BUDGET_CHECK_ROWS,
    )
    sort_refused = _rows(client, "nums.jsonl", sort="n", limit="3")
    assert (sort_refused["rows"], sort_refused["reason"], sort_refused["sort_refused"]) == (
        [],
        "sort_budget",
        "n",
    )


# ── Git pin support ───────────────────────────────────────────


def test_git_pin_serves_jsonl_and_ndjson_without_hijacking_agent_logs(tmp_path: Path) -> None:
    claude_bytes = (AGENT_FIXTURES / "claude-transcript.jsonl").read_bytes()
    store, commit = fast_import_store(
        tmp_path,
        {
            b"events.jsonl": b'{"id":2,"name":"Bob"}\n{"id":1,"name":"Ada"}\n',
            b"metrics.ndjson": b'{"host":"a","ms":12.5}\n{"host":"b","ms":4.0}\n',
            b"claude.jsonl": claude_bytes,
        },
        symlinks={b"alias.ndjson": b"metrics.ndjson", b"escape.jsonl": b"../outside.jsonl"},
    )

    def wire(name: str) -> str:
        return GitPath.from_segments(name.encode()).to_wire()

    async def run() -> dict[str, tuple[int, dict[str, Any]]]:
        jsonl_source.JSONL_CACHE.clear()
        out: dict[str, tuple[int, dict[str, Any]]] = {}
        async with pinned_client(store, commit) as (pin_client, _subject):
            for key, url, params in (
                (
                    "jsonl_rows",
                    "/api/plugin/table/rows",
                    {"path": wire("events.jsonl"), "sort": "id"},
                ),
                (
                    "ndjson_rows",
                    "/api/plugin/table/rows",
                    {"path": wire("metrics.ndjson"), "sort": "ms"},
                ),
                ("ndjson_file", "/api/file", {"path": wire("metrics.ndjson")}),
                ("alias_rows", "/api/plugin/table/rows", {"path": wire("alias.ndjson")}),
                ("escape", "/api/plugin/table/schema", {"path": wire("escape.jsonl")}),
                ("claude_table", "/api/plugin/table/schema", {"path": wire("claude.jsonl")}),
                ("claude_file", "/api/file", {"path": wire("claude.jsonl")}),
            ):
                resp = await pin_client.get(url, params=params)
                out[key] = (resp.status_code, resp.json())
        jsonl_source.JSONL_CACHE.clear()
        return out

    answers = asyncio.run(run())
    assert answers["jsonl_rows"][0] == 200
    assert _keys(answers["jsonl_rows"][1]) == ["@2", "@1"]
    assert len(answers["jsonl_rows"][1]["generation"]) == 40

    assert answers["ndjson_rows"][0] == 200
    assert _cells(answers["ndjson_rows"][1]) == [
        {"host": "b", "ms": 4.0},
        {"host": "a", "ms": 12.5},
    ]

    assert answers["ndjson_file"][0] == 200
    assert answers["ndjson_file"][1]["type"] == "jsonl"
    assert answers["ndjson_file"][1]["kind"] == "unknown-jsonl"
    assert [v["id"] for v in answers["ndjson_file"][1]["views"]] == ["log", "table", "raw"]

    assert answers["alias_rows"][0] == 200
    assert len(answers["alias_rows"][1]["rows"]) == 2
    assert (answers["escape"][0], answers["escape"][1]["code"]) == (404, "not_found")

    # Agent logs on a pin keep kind=agent-log and are refused by the table routes.
    assert answers["claude_file"][1]["kind"] == "agent-log"
    assert (
        answers["claude_table"][0],
        answers["claude_table"][1]["code"],
        answers["claude_table"][1]["kind"],
    ) == (
        404,
        "not_a_table_source",
        "agent-log",
    )


# ── Browser plugin lazy table view lifecycle ──────────────────


def test_unknown_jsonl_browser_table_view_loads_lazily_and_handles_lifecycle() -> None:
    script = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

(async () => {
  const registry = new Map();
  const events = [];
  let resolveTable;
  const tableReady = new Promise((resolve) => { resolveTable = resolve; });
  let treeLoads = 0;

  const mb = {
    registerView(kind, view, spec) {
      registry.set(`${kind}/${view}`, spec);
    },
    plugins: {
      load(name) {
        events.push(["load", name]);
        assert.equal(name, "table");
        return tableReady;
      },
    },
    loadStructuredTree() {
      treeLoads += 1;
      return Promise.resolve({
        renderInlineTree(mount, value) {
          events.push(["inlineTree", value]);
          return { dispose() { events.push(["disposeTree"]); } };
        },
      });
    },
  };

  const source = fs.readFileSync(
    path.join(process.argv[1], "src/metabrowser/builtin_plugins/unknown_jsonl/index.js"),
    "utf8",
  );
  vm.runInNewContext(source, { window: { metabrowser: mb }, console });

  // Zero eager loading on plugin registration.
  assert.deepEqual(events, []);
  const table = registry.get("unknown-jsonl/table");
  assert.ok(table, "table view must register");

  // Disposed while plugins.load("table") is in flight: must not mount late.
  const cancelledContainer = {};
  const cancelled = table.render(cancelledContainer, { path: "a.jsonl" });
  table.dispose(cancelledContainer);

  let capturedOpts = null;
  resolveTable({
    mountTable(container, opts) {
      events.push(["mountTable", container, opts.path]);
      capturedOpts = opts;
      return {
        ready: Promise.resolve(),
        suspend() { events.push(["suspend"]); },
        resume() { events.push(["resume"]); },
        dispose() { events.push(["disposeHandle"]); },
      };
    },
  });
  await cancelled;
  assert.deepEqual(events, [["load", "table"]]);

  // Normal mount returns handle with suspend/resume/dispose and lazy renderJson.
  const liveContainer = {};
  const handle = await table.render(liveContainer, { path: "metrics.ndjson" });
  assert.ok(handle && typeof handle.suspend === "function" && typeof handle.resume === "function");
  assert.equal(treeLoads, 0, "structured tree must not load until a JSON cell renders");

  const host = {
    isConnected: true,
    ownerDocument: { createElement: () => ({ className: "" }) },
    replaceChildren() {},
  };
  const jsonHandle = capturedOpts.renderJson(host, { nested: true });
  await Promise.resolve();
  await Promise.resolve();
  assert.equal(treeLoads, 1);
  jsonHandle.dispose();

  // Detached host (Tier-2 retained surface) still populates when loadStructuredTree resolves,
  // while an explicitly disposed handle skips rendering.
  let detachedChildren = null;
  const detachedHost = {
    isConnected: false,
    ownerDocument: { createElement: () => ({ className: "" }) },
    replaceChildren(...nodes) { detachedChildren = nodes; },
  };
  const detachedHandle = capturedOpts.renderJson(detachedHost, { detached: true });
  await Promise.resolve();
  await Promise.resolve();
  assert.equal(detachedChildren?.length, 1, "renderJson must populate detached host unless disposed");
  detachedHandle.dispose();

  let cancelledChildren = null;
  const disposedHost = {
    isConnected: false,
    ownerDocument: { createElement: () => ({ className: "" }) },
    replaceChildren(...nodes) { cancelledChildren = nodes; },
  };
  const disposedHandle = capturedOpts.renderJson(disposedHost, { skipped: true });
  disposedHandle.dispose();
  await Promise.resolve();
  await Promise.resolve();
  assert.equal(cancelledChildren, null, "disposed renderJson handle must not mutate host");

  handle.suspend();
  handle.resume();
  handle.dispose();
  table.dispose(liveContainer);

  assert.deepEqual(events, [
    ["load", "table"],
    ["mountTable", liveContainer, "metrics.ndjson"],
    ["inlineTree", { nested: true }],
    ["disposeTree"],
    ["inlineTree", { detached: true }],
    ["disposeTree"],
    ["suspend"],
    ["resume"],
    ["disposeHandle"],
  ]);
})().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
"""
    proc = subprocess.run(
        ["node", "-e", script, str(REPO_ROOT)],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout


def test_deeply_nested_jsonl_line_becomes_bad_line_and_iterative_json_safe(
    client: TestClient, tmp_path: Path
) -> None:
    deep = "[" * 1_500 + "]" * 1_500
    (tmp_path / "deep.jsonl").write_text(f'{{"ok": 1}}\n{{"a": {deep}}}\n', encoding="utf-8")
    rec = _ok(client, "record", "deep.jsonl", key="@2")
    assert rec["diagnostics"] == ["Line 2: JSON nesting exceeds maximum depth"]

    # Direct iterative _json_safe handles >1,500 nesting without RecursionError.
    nested: Any = "leaf"
    for _ in range(1_500):
        nested = [nested]
    safe = jsonl_source._json_safe(nested)
    assert isinstance(safe, list)


def test_jsonl_bounds_wide_dicts_oversized_scalar_lists_nested_nodes_and_blank_refusal(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Wide object prunes stored row dicts to JSONL_MAX_FIELDS keys.
    monkeypatch.setattr(jsonl_source, "JSONL_MAX_FIELDS", 3)
    wide_line = json.dumps({f"k{i}": i for i in range(50)}) + "\n"
    parsed_wide = jsonl_source.parse_jsonl_table(
        wide_line.encode("utf-8"), has_more=False, generation="g"
    )
    assert parsed_wide.fields_cut is True
    assert isinstance(parsed_wide.rows[0], dict)
    assert len(parsed_wide.rows[0]) == 3

    # Oversized scalar lists infer as json (not list=True) and demote non-conforming huge lists.
    monkeypatch.setattr(jsonl_source, "JSONL_LIST_MAX_ITEMS", 5)
    monkeypatch.setattr(jsonl_source, "JSONL_TYPE_SAMPLE_ROWS", 1)
    (tmp_path / "big_list.jsonl").write_text(
        json.dumps({"nums": list(range(10)), "tags": ["a", "b"]})
        + "\n"
        + json.dumps({"nums": [1], "tags": [f"t{i}" for i in range(10)]})
        + "\n",
        encoding="utf-8",
    )
    schema = _ok(client, "schema", "big_list.jsonl")
    by_name = {f["name"]: f for f in schema["fields"]}
    assert (by_name["nums"]["type"], by_name["nums"]["list"]) == ("json", False)
    assert (by_name["tags"]["type"], by_name["tags"]["list"]) == ("text", True)
    rows = _rows(client, "big_list.jsonl")
    assert rows["rows"][1]["cells"]["tags"]["stored"] == "json"

    # Nested nodes are bounded and accounted in parsed_bytes.
    monkeypatch.setattr(jsonl_source, "JSONL_MAX_NESTED_NODES", 20)
    dense = (json.dumps({"a": [[] for _ in range(50)]}) + "\n").encode("utf-8")
    with pytest.raises(jsonl_source.SourceUnreadableError) as exc_info:
        jsonl_source.parse_jsonl_table(dense, has_more=False, generation="g")
    assert "nested value limit" in str(exc_info.value.details.get("detail", ""))

    # Blank-only truncated stream refines its refusal message when >1 line was read.
    with pytest.raises(jsonl_source.SourceUnreadableError) as blank_exc:
        jsonl_source.parse_jsonl_table(b"\n\n\n", has_more=True, generation="g")
    assert "No JSON objects appeared" in str(blank_exc.value.details.get("detail", ""))


def test_jsonl_list_columns_refuse_ordering_filters(client: TestClient, tmp_path: Path) -> None:
    (tmp_path / "lists.jsonl").write_text(
        '{"nums": [10, 2], "tags": ["alpha", "beta"]}\n{"nums": [6], "tags": ["gamma"]}\n',
        encoding="utf-8",
    )
    for op in ("lt", "le", "gt", "ge"):
        status, body = _get(client, "rows", "lists.jsonl", **{"f.nums": f"{op}:5"})
        assert (status, body["code"]) == (400, "bad_query"), (op, body)
    ok = _rows(client, "lists.jsonl", **{"f.tags": "contains:beta"})
    assert len(ok["rows"]) == 1


def test_jsonl_cr_only_line_splitting(client: TestClient, tmp_path: Path) -> None:
    (tmp_path / "cr.jsonl").write_bytes(b'{"a": 1}\r{"a": 2}\r')
    body = _rows(client, "cr.jsonl")
    assert _cells(body) == [{"a": 1}, {"a": 2}]

    # Trailing bare CR under has_more=True drops the potentially cut line.
    cut = jsonl_source.parse_jsonl_table(b'{"a": 1}\r\n{"a": 2}\r', has_more=True, generation="g")
    assert cut.rows == [{"a": 1}]
    assert cut.rows_cut is True


def test_jsonl_bool_int_equality_filters_do_not_alias(client: TestClient, tmp_path: Path) -> None:
    lines = [json.dumps({"flag": True, "num": 1, "u": True})]
    lines.extend(json.dumps({"flag": False, "num": 0, "u": 1}) for _ in range(1_000))
    lines.append(json.dumps({"flag": 1, "num": True, "u": False}))
    lines.append(json.dumps({"flag": 0, "num": False, "u": 0}))
    (tmp_path / "bools.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # On boolean column, eq:true must not match contradiction int 1.
    flag_true = _rows(client, "bools.jsonl", **{"f.flag": "eq:true"})
    assert [r["key"] for r in flag_true["rows"]] == ["@1"]
    # On integer column, eq:1 must not match contradiction bool True.
    num_one = _rows(client, "bools.jsonl", **{"f.num": "eq:1"})
    assert [r["key"] for r in num_one["rows"]] == ["@1"]
    # On unknown column, eq:1 matches int 1 only and eq:0 matches int 0 only.
    u_zero = _rows(client, "bools.jsonl", **{"f.u": "eq:0"})
    assert [r["key"] for r in u_zero["rows"]] == ["@1003"]


def test_jsonl_adapter_sniffing_bounds_u2028_recursion_and_cache(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Uncompressed file with >256 KiB leading padding before a Claude line must NOT read past 256 KiB.
    padded = tmp_path / "padded.jsonl"
    claude_line = (
        '{"type":"queue-operation","operation":"enqueue","timestamp":"2026-11-19T10:00:00.000Z",'
        '"sessionId":"5e551011-0000-4000-8000-000000000001","content":"Count the files"}\n'
    )
    padded.write_text((" " * 300_000) + "\n" + claude_line, encoding="utf-8")
    assert server._sniff_jsonl_adapter(padded) is None

    # Literal U+2028 inside a JSON string must not split the record mid-line during sniffing.
    u2028_line = (
        '{"type":"queue-operation","operation":"enqueue","timestamp":"2026-11-19T10:00:00.000Z",'
        '"sessionId":"5e551011-0000-4000-8000-000000000001","content":"hello\u2028world"}\n'
    ).encode("utf-8")
    assert server._sniff_jsonl_adapter_bytes(u2028_line) == "claude"

    # Deeply nested 100k-bracket line (<256 KiB) must not crash sniffing, /table/*, or /api/file.
    deep_line = ("[" * 100_000) + ("]" * 100_000) + "\n"
    with TestClient(server.app) as full_client:
        for ext in (".jsonl", ".ndjson"):
            name = f"deep100k{ext}"
            (tmp_path / name).write_text('{"ok": 1}\n' + deep_line, encoding="utf-8")
            assert _ok(client, "tables", name)["tables"][0]["id"] == ""
            rows = _rows(client, name)
            assert len(rows["rows"]) == 2
            file_resp = full_client.get("/api/file", params={"path": name})
            assert file_resp.status_code == 200, file_resp.text

    # Warm folder table requests hit _JSONL_ADAPTER_CACHE with 0 extra prefix reads.
    (tmp_path / "cached.jsonl").write_text('{"x": 1}\n', encoding="utf-8")
    server._clear_jsonl_adapter_cache()
    reads = 0
    orig_read = server._read_jsonl_sniff_prefix

    def counting_read(target: Path) -> bytes:
        nonlocal reads
        reads += 1
        return orig_read(target)

    monkeypatch.setattr(server, "_read_jsonl_sniff_prefix", counting_read)
    _ok(client, "tables", "cached.jsonl")
    _ok(client, "schema", "cached.jsonl")
    _ok(client, "card", "cached.jsonl", key="@1")
    assert reads == 1


def test_git_pin_jsonl_table_sniff_reads_once_and_caches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    from metabrowser import source as source_mod

    # Verify _table_content_kind on a non-filesystem (Git pin) subject executes only 1
    # read_content_window on cold miss and 0 on warm cache hit.
    claude_u2028 = (
        '{"type":"queue-operation","operation":"enqueue","timestamp":"2026-11-19T10:00:00.000Z",'
        '"sessionId":"5e551011-0000-4000-8000-000000000001","content":"line\u2028break"}\n'
    ).encode("utf-8")
    generic_jsonl = b'{"a": 1}\n{"a": 2}\n'

    window_calls: list[int] = []

    class _FakeReader:
        def __init__(self, payload: bytes) -> None:
            self._payload = payload

        async def stat(self) -> source_mod.ContentStat:
            return source_mod.ContentStat(size=len(self._payload))

        async def read_window(self, *, offset: int, max_bytes: int) -> source_mod.ContentWindow:
            window_calls.append(max_bytes)
            chunk = self._payload[offset : offset + max_bytes]
            return source_mod.ContentWindow(
                data=chunk, offset=offset, has_more=offset + len(chunk) < len(self._payload)
            )

    class _FakePinSubject:
        kind = "git_pin"
        identity = "pin:test"
        filesystem_root = None

    class _FakeSession:
        subject = _FakePinSubject()

    monkeypatch.setattr(server, "get_source_session", lambda: _FakeSession())
    server._clear_jsonl_adapter_cache()

    ref_generic = source_mod.ContentRef(
        identity=GitPath.from_segments(b"events.ndjson").to_wire(),
        logical_ext=".ndjson",
        fingerprint="oid-generic-1",
        stored_size=len(generic_jsonl),
        reader=_FakeReader(generic_jsonl),
        storage_tag="git",
    )
    kind1 = asyncio.run(server._table_content_kind(ref_generic))
    kind2 = asyncio.run(server._table_content_kind(ref_generic))
    assert kind1 == "unknown-jsonl"
    assert kind2 == "unknown-jsonl"
    assert window_calls == [server._JSONL_ADAPTER_SNIFF_BYTES]

    ref_claude = source_mod.ContentRef(
        identity=GitPath.from_segments(b"session.jsonl").to_wire(),
        logical_ext=".jsonl",
        fingerprint="oid-claude-u2028",
        stored_size=len(claude_u2028),
        reader=_FakeReader(claude_u2028),
        storage_tag="git",
    )
    assert asyncio.run(server._table_content_kind(ref_claude)) == "agent-log"


def test_jsonl_object_array_emits_inline_subtable_without_target(
    client: TestClient, tmp_path: Path
) -> None:
    lines = [
        {
            "id": "r1",
            "tags": ["a", "b"],
            "events": [
                {"kind": "open", "ms": 12},
                {"kind": "close", "ms": 44},
            ],
        },
        {
            "id": "r2",
            "tags": ["c"],
            "events": [
                {"nested": {"i": i}, "kind": f"step-{i}", "ms": i * 5} for i in range(1, 14)
            ],
        },
        {"id": "r3", "tags": [], "events": []},
        {"id": "r4", "tags": [], "events": None},
    ]
    (tmp_path / "runs.jsonl").write_text(
        "\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8"
    )

    page = _rows(client, "runs.jsonl")
    cells = _cells(page)
    # Scalar list stays list=True plain array; object-array column emits subtable without target.
    assert cells[0]["tags"] == ["a", "b"]
    assert cells[0]["events"] == {"subtable": {"count": 2, "columns": ["kind", "ms"]}}
    assert cells[1]["events"] == {"subtable": {"count": 13, "columns": ["kind", "ms", "nested"]}}
    assert cells[2]["events"] == {"subtable": {"count": 0, "columns": ["kind", "ms", "nested"]}}
    assert cells[3]["events"] is None

    # Record Detail populates inline rows for <=10 and 5-row scalar-first preview for >10.
    rec1 = _ok(client, "record", "runs.jsonl", key="@1")
    assert "target" not in rec1["cells"]["events"]["subtable"]
    assert rec1["cells"]["events"]["subtable"]["preview_rows"] == [
        {"kind": "open", "ms": 12},
        {"kind": "close", "ms": 44},
    ]

    rec2 = _ok(client, "record", "runs.jsonl", key="@2")
    sub2 = rec2["cells"]["events"]["subtable"]
    assert sub2["count"] == 13
    assert "target" not in sub2
    assert sub2["columns"] == ["kind", "ms", "nested"]
    assert len(sub2["preview_rows"]) == 5

    rec3 = _ok(client, "record", "runs.jsonl", key="@3")
    assert rec3["cells"]["events"] == {
        "subtable": {"count": 0, "columns": ["kind", "ms", "nested"]}
    }
