"""The record-list table source: a JSON or YAML list of mappings through the table routes.

``builtin_plugins/structured/records.py`` builds one table from the structured plugin's
own parse; these tests drive it through ``/api/plugin/table/*`` as the Table view does,
and through the structured plugin's ``parsed`` route where the two share a parse.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import os
import time
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from starlette.applications import Starlette
from starlette.testclient import TestClient

from metabrowser import server
from metabrowser.builtin_plugins import structured
from metabrowser.builtin_plugins.structured import parser, records
from metabrowser.builtin_plugins.table import memory
from metabrowser.git.tree_source import GitPath
from metabrowser.plugin_loader.static_assets import build_plugin_routes
from metabrowser.table_source import (
    TABLE_CELL_PREVIEW_CHARS,
    TABLE_REQUEST_DEADLINE_SECONDS,
    Budget,
    Filter,
    FilterOp,
    TableQuery,
)
from tests.git_pin_harness import fast_import_store, pinned_client


def _clear() -> None:
    records.RECORDS_CACHE.clear()
    parser._PAYLOAD_CACHE.clear()  # pyright: ignore[reportPrivateUsage]


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    server._set_root_dir(tmp_path)
    _clear()
    plugins = [p for p in server._LOADED_PLUGINS if p.name in ("table", "structured")]
    with TestClient(Starlette(routes=build_plugin_routes(plugins))) as test_client:
        yield test_client
    _clear()


Param = str | list[str]


def _get(client: TestClient, route: str, path: str, **params: Param) -> tuple[int, dict[str, Any]]:
    response = client.get(f"/api/plugin/table/{route}", params={"path": path, **params})
    return response.status_code, response.json()


def _ok(client: TestClient, route: str, path: str, **params: Param) -> dict[str, Any]:
    status, body = _get(client, route, path, **params)
    assert status == 200, body
    return body


def _cells(body: dict[str, Any]) -> list[dict[str, Any]]:
    return [row["cells"] for row in body["rows"]]


def _keys(body: dict[str, Any]) -> list[str]:
    return [row["key"] for row in body["rows"]]


def _write(tmp_path: Path, name: str, value: Any) -> str:
    (tmp_path / name).write_text(json.dumps(value))
    return name


def _types(client: TestClient, path: str) -> dict[str, str]:
    return {field["name"]: field["type"] for field in _ok(client, "schema", path)["fields"]}


def _payload(parsed: Any) -> parser.StructuredPayload:
    """A parse made in memory, for a document no file needs to hold."""

    return parser.StructuredPayload(
        parsed=parsed,
        pretty_yaml="",
        node_count=1,
        max_depth=1,
        parse_error=None,
        truncated=False,
        source_bytes=1,
    )


def records_query(**params: Any) -> TableQuery:
    return TableQuery(**params)


def _compact(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


# ── The table ────────────────────────────────────────────────


def test_a_list_of_mappings_is_one_keyless_table(client: TestClient, tmp_path: Path) -> None:
    path = _write(tmp_path, "a.json", [{"x": 1}, {"x": 2, "y": "b"}])
    assert _ok(client, "tables", path)["tables"] == [
        {
            "id": "",
            "label": "a.json",
            "group": "tables",
            "keyed": False,
            "estimate": None,
            "path": "a.json",
        }
    ]
    schema = _ok(client, "schema", path)
    assert (schema["key"], schema["default_columns"]) == ([], ["x", "y"])
    body = _ok(client, "rows", path)
    assert _keys(body) == ["@1", "@2"]
    # A key a mapping lacks is absent, which the wire shows apart from null.
    assert _cells(body) == [{"x": 1}, {"x": 2, "y": "b"}]
    assert (body["count"], body["count_complete"], body["complete"]) == (2, True, True)
    status, missing = _get(client, "record", "a.json/t", key="@1")
    assert (status, missing["code"]) == (404, "not_found")


def test_fields_are_named_in_the_order_keys_first_appear(
    client: TestClient, tmp_path: Path
) -> None:
    (tmp_path / "a.yaml").write_text(
        "- {b: 1, 1: one}\n- {a: 2, '1': text, '': empty, 2.5: half, null: nothing}\n"
    )
    columns = _ok(client, "rows", "a.yaml")["columns"]
    assert columns == ["b", "1", "a", "1_2", "field_5", "2.5", "null"]
    assert _cells(_ok(client, "rows", "a.yaml", cols=["1", "1_2", "field_5"])) == [
        {"1": "one"},
        {"1_2": "text", "field_5": "empty"},
    ]


def test_types_are_inferred_from_the_values(client: TestClient, tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "a.json",
        [
            {"t": "a", "i": 1, "r": 1, "b": True, "d": "2024-01-02", "dt": "2024-01-02T03:04"},
            {
                "t": "b",
                "i": 2,
                "r": 2.5,
                "b": False,
                "d": "2024-02-03",
                "dt": "2024-01-02 03:04:05Z",
            },
            {"j": [1], "m": {"k": 1}, "u": 1, "n": None},
            {"j": {"x": 1}, "u": "one"},
        ],
    )
    assert _types(client, path) == {
        "t": "text",
        "i": "integer",
        "r": "real",
        "b": "boolean",
        "d": "date",
        "dt": "datetime",
        "j": "json",
        "m": "json",
        "u": "unknown",
        "n": "text",
    }
    fields = {field["name"]: field for field in _ok(client, "schema", path)["fields"]}
    assert fields["i"]["numeric"] and fields["r"]["numeric"] and not fields["u"]["numeric"]
    assert (fields["j"]["sortable"], fields["j"]["filterable"]) == (False, True)
    assert fields["u"]["sort_note"] is not None


def test_a_yaml_date_is_a_date_and_a_value_json_cannot_carry_is_its_text(
    client: TestClient, tmp_path: Path
) -> None:
    (tmp_path / "a.yaml").write_text(
        "- {when: 2024-01-02, at: 2024-01-02T03:04:05Z, x: .nan, big: 123456789012345678901,"
        " nested: {inf: .inf, day: 2024-01-02, bin: !!binary aGk=}}\n"
    )
    assert _types(client, "a.yaml")["when"] == "date"
    (cells,) = _cells(_ok(client, "rows", "a.yaml"))
    assert cells == {
        "when": "2024-01-02",
        "at": "2024-01-02T03:04:05+00:00",
        "x": {"real": "nan"},
        "big": {"int": "123456789012345678901"},
        "nested": {"json": {"inf": "Infinity", "day": "2024-01-02", "bin": "6869"}},
    }
    # A field whose values are all binary, or all sets, is text: none of its values is a
    # date, and no type is inferred from an empty sample of text.
    (tmp_path / "b.yaml").write_text("- {b: !!binary aGVsbG8=, s: !!set {a}}\n")
    assert _types(client, "b.yaml") == {"b": "text", "s": "text"}
    (cells,) = _cells(_ok(client, "rows", "b.yaml"))
    assert cells == {"b": "68656c6c6f", "s": "{'a'}"}


def test_a_later_value_that_contradicts_its_field_is_shown_as_stored(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(records, "RECORDS_TYPE_SAMPLE_ROWS", 2)
    path = _write(tmp_path, "a.json", [{"n": 1}, {"n": 2}, {"n": "three"}, {"n": [4]}])
    assert _types(client, path)["n"] == "integer"
    assert [cells["n"] for cells in _cells(_ok(client, "rows", path))] == [
        1,
        2,
        {"value": "three", "stored": "text"},
        {"value": {"json": [4]}, "stored": "json"},
    ]


def test_a_nested_value_is_its_json_whole_or_its_text_cut(
    client: TestClient, tmp_path: Path
) -> None:
    long = ["x" * 50 for _ in range(20)]
    path = _write(tmp_path, "a.json", [{"j": {"a": 1}}, {"j": long}])
    small, big = (cells["j"] for cells in _cells(_ok(client, "rows", path)))
    assert small == {"json": {"a": 1}}
    text = json.dumps(long, separators=(",", ":"))
    assert big == {"text": text[:TABLE_CELL_PREVIEW_CHARS], "length": len(text)}
    # The record carries it whole, up to its own bound.
    assert _ok(client, "record", path, key="@2")["cells"] == {"j": {"json": long}}


def test_a_nested_value_past_the_record_bound_is_cut_in_the_record(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(records, "TABLE_RECORD_VALUE_BYTES", 10)
    path = _write(tmp_path, "a.json", [{"j": ["é" * 20]}])
    cell = _ok(client, "record", path, key="@1")["cells"]["j"]
    assert cell == {"text": '["éééé', "length": 24}


def test_a_card_is_a_label_and_a_few_fields(client: TestClient, tmp_path: Path) -> None:
    path = _write(tmp_path, "a.json", [{f"f{n}": n for n in range(10)}])
    card = _ok(client, "card", path, key="@1")
    assert card["label"] == 0
    assert list(card["cells"]) == ["f1", "f2", "f3", "f4", "f5", "f6"]


# ── Queries ──────────────────────────────────────────────────


@pytest.fixture
def mixed(tmp_path: Path) -> str:
    return _write(
        tmp_path,
        "m.json",
        [
            {"name": "Ada", "age": 36, "tags": ["x"]},
            {"name": "Bob", "age": "old"},
            {"name": "Cy", "age": None},
            {"name": "Dee", "age": 2.5, "tags": ["y", "z"]},
            {"name": "Eve"},
            {"name": "Fay", "age": True},
        ],
    )


def test_a_sort_orders_by_storage_class_then_value(client: TestClient, mixed: str) -> None:
    ascending = _ok(client, "rows", mixed, sort="age")
    # Nulls and absent values first, then numbers (a boolean among them), then text;
    # ties by position.
    assert _keys(ascending) == ["@3", "@5", "@6", "@4", "@1", "@2"]
    descending = _ok(client, "rows", mixed, sort="age", order="desc")
    assert _keys(descending) == ["@2", "@1", "@4", "@6", "@5", "@3"]
    status, refused = _get(client, "rows", mixed, sort="tags")
    assert (status, refused["code"]) == (400, "bad_query")


def test_a_cursor_pages_through_a_sort(client: TestClient, mixed: str) -> None:
    whole = _keys(_ok(client, "rows", mixed, sort="age", order="desc"))
    seen: list[str] = []
    after: str | None = None
    while True:
        params: dict[str, Param] = {"sort": "age", "order": "desc", "limit": "2"}
        if after:
            params["after"] = after
        body = _ok(client, "rows", mixed, **params)
        seen += _keys(body)
        after = body["next_after"]
        if after is None:
            break
    assert seen == whole


def test_filters_compare_by_type(client: TestClient, mixed: str) -> None:
    def keys(**params: Param) -> list[str]:
        return _keys(_ok(client, "rows", mixed, **params))

    assert keys(**{"f.age": "null"}) == ["@3", "@5"]
    assert keys(**{"f.age": "notnull"}) == ["@1", "@2", "@4", "@6"]
    # An unknown field takes a number as a number and anything else as text.
    assert keys(**{"f.age": "gt:2"}) == ["@1", "@2", "@4"]
    assert keys(**{"f.age": "eq:old"}) == ["@2"]
    assert keys(**{"f.age": "contains:OL"}) == ["@2"]
    assert keys(**{"f.tags": 'contains:"z"'}) == ["@4"]
    assert keys(**{"f.tags": 'eq:["x"]'}) == ["@1"]
    assert keys(**{"f.name": "lt:Bz"}) == ["@1", "@2"]


def test_a_typed_filter_refuses_a_value_of_another_type(client: TestClient, tmp_path: Path) -> None:
    path = _write(tmp_path, "a.json", [{"n": 1}, {"n": 2}])
    status, body = _get(client, "rows", path, **{"f.n": "gt:two"})
    assert (status, body["code"]) == (400, "bad_query")
    assert _keys(_ok(client, "rows", path, **{"f.n": "ge:2"})) == ["@2"]


def test_a_search_reads_searchable_scalar_and_unknown_fields_and_skips_json(
    client: TestClient, mixed: str
) -> None:
    body = _ok(client, "rows", mixed, q="d")
    assert (body["searched"], _keys(body)) == (["name", "age"], ["@1", "@2", "@4"])
    assert _keys(_ok(client, "rows", mixed, q="36")) == ["@1"]
    assert _keys(_ok(client, "rows", mixed, q="true")) == ["@6"]
    # `tags` is a json column and is excluded from quick search.
    assert _keys(_ok(client, "rows", mixed, q="z")) == []


def test_empty_contains_excludes_null_and_absent_fields(client: TestClient, mixed: str) -> None:
    assert _keys(_ok(client, "rows", mixed, **{"f.age": "contains:"})) == ["@1", "@2", "@4", "@6"]


def test_a_cursor_with_a_key_the_field_cannot_hold_is_refused(
    client: TestClient, mixed: str
) -> None:
    from metabrowser.table_source import encode_cursor

    bad = encode_cursor(["age", "asc", 2, 5, 1])
    status, body = _get(client, "rows", mixed, sort="age", after=bad or "")
    assert (status, body["code"]) == (400, "bad_query")


def test_an_exhausted_budget_returns_what_it_found(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    total = 3 * memory.BUDGET_CHECK_ROWS
    path = _write(tmp_path, "a.json", [{"n": n} for n in range(total)])
    _ok(client, "rows", path)  # parse first, outside any spent budget

    def spent(cls: type[Budget], seconds: float = 0.0) -> Budget:
        return cls(deadline=0.0)

    monkeypatch.setattr(Budget, "start", classmethod(spent))
    body = _ok(client, "rows", path, limit="2", **{"f.n": "ge:0"})
    # A record's values cost more than a delimited cell's and not by a bound, so a scan
    # of records reads its budget every few rows.
    assert (body["complete"], body["reason"], body["examined"]) == (
        False,
        "budget",
        records.RECORDS_BUDGET_CHECK_ROWS,
    )
    refused = _ok(client, "rows", path, sort="n")
    assert (refused["rows"], refused["reason"], refused["sort_refused"]) == ([], "sort_budget", "n")


def test_a_sort_index_whose_build_outlasts_the_budget_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    built = records.build_records(_payload([{"n": n} for n in range(100)]), "g")
    checks = iter([False, True])  # spent once the build has begun
    budget = Budget(deadline=float("inf"))
    monkeypatch.setattr(Budget, "expired", lambda self: next(checks, True))
    body = memory.page(built, records_query(sort="n"), budget)
    assert (body.reason, body.sort_refused, body.rows) == ("sort_budget", "n", ())
    assert built.sort_indexes == {}


# ── Hostile documents ────────────────────────────────────────


def test_an_aliased_value_costs_its_bounds_not_its_expansion() -> None:
    # Every row refers to one long list, as YAML aliases make it: the file holds the
    # list once, and a query that wrote it out for each row would cost thousands of
    # times the file's bytes.
    shared = list(range(50_000))
    built = records.build_records(_payload([{"v": shared, "n": n} for n in range(2_000)]), "g")
    whole = _compact(shared)

    def timed(query: TableQuery) -> tuple[Any, float]:
        started = time.perf_counter()
        page = memory.page(built, query, Budget.start())
        return page, time.perf_counter() - started

    # Null tests read no text, and a page writes each value only to its preview.
    nulls: tuple[tuple[FilterOp, int], ...] = (("notnull", 2_000), ("null", 0))
    for op, count in nulls:
        page, took = timed(records_query(filters=(Filter("v", op, None),), cols=("v",)))
        assert (page.count, page.complete) == (count, True)
        assert took < 1.0, (op, took)
    page, took = timed(records_query(cols=("v",), limit=500))
    assert len(page.rows) == 500 and took < 1.0, took
    assert page.rows[0].cells["v"] == {
        "text": whole[:TABLE_CELL_PREVIEW_CHARS],
        "length": len(whole),
    }
    # A filter reads a nested value up to the bound a record shows, and a scan that runs
    # past its budget says so instead of answering late.
    reads: tuple[tuple[FilterOp, str], ...] = (("contains", "zzz"), ("eq", "[1]"))
    for op, value in reads:
        page, took = timed(records_query(filters=(Filter("v", op, value),)))
        assert took < TABLE_REQUEST_DEADLINE_SECONDS + 1.0, (op, took)
        assert page.complete or (page.reason, page.examined) == ("budget", page.examined)
        assert page.complete or 0 < (page.examined or 0) < 2_000
    record = built.cells(0, ("v",), max_bytes=records.TABLE_RECORD_VALUE_BYTES)
    assert record["v"] == {
        "text": whole[: records.TABLE_RECORD_VALUE_BYTES],
        "length": len(whole),
    }


@pytest.mark.parametrize(
    "value",
    [
        [],
        {},
        [1, -2.5, True, None, 'a"b\\c\n\u00e9\u2028', {"k": [{}, []]}],
        {"x": {"y": [1, 2, {"z": "w" * 100}]}, 1: "one", None: [float("inf")]},
        [date(2024, 1, 2), b"hi", 10**40, float("nan")],
    ],
)
def test_a_nested_value_is_written_and_counted_as_its_json(value: Any) -> None:
    whole = _compact(records._json_safe(value))  # pyright: ignore[reportPrivateUsage]
    assert records._json_length(value, {}) == len(whole)  # pyright: ignore[reportPrivateUsage]
    for limit in range(len(whole) + 2):
        written = records._json_text(value, limit)  # pyright: ignore[reportPrivateUsage]
        assert written == whole[: limit + 1], limit


def test_a_yaml_alias_reads_as_the_value_it_names(client: TestClient, tmp_path: Path) -> None:
    items = ", ".join(str(n) for n in range(200))
    (tmp_path / "a.yaml").write_text(
        f"- {{v: &a [{items}], n: 1}}\n- {{v: *a, n: 2}}\n- {{v: *a, n: 3}}\n- {{n: 4}}\n"
    )
    whole = _compact(list(range(200)))
    body = _ok(client, "rows", "a.yaml", cols="v")
    assert _cells(body) == [
        {"v": {"text": whole[:TABLE_CELL_PREVIEW_CHARS], "length": len(whole)}}
    ] * 3 + [{}]
    assert _keys(_ok(client, "rows", "a.yaml", **{"f.v": "notnull"})) == ["@1", "@2", "@3"]
    assert _keys(_ok(client, "rows", "a.yaml", **{"f.v": "contains:,199]"})) == ["@1", "@2", "@3"]
    assert _ok(client, "record", "a.yaml", key="@3")["cells"]["v"] == {"json": list(range(200))}


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("self.yaml", "- a: &x [*x]\n"),
        ("deep.json", '[{"a": ' + "[" * 3_000 + "]" * 3_000 + "}]"),
    ],
    ids=["refers-to-itself", "nested-3000-deep"],
)
def test_a_document_nested_past_the_parse_or_referring_to_itself_is_refused(
    client: TestClient, tmp_path: Path, name: str, text: str
) -> None:
    (tmp_path / name).write_text(text)
    for route in ("schema", "rows"):
        status, body = _get(client, route, name)
        assert (status, body["code"]) == (422, "source_unreadable"), body
        if name.endswith(".yaml"):
            assert "alias refers to a value that contains it" in body["detail"]
        else:
            assert "nested too deeply or refers to itself" in body["error"]


def test_a_lone_surrogate_is_shown_replaced(client: TestClient, tmp_path: Path) -> None:
    (tmp_path / "a.json").write_text(
        '[{"t": "a\\ud800b", "\\udc00k": 1, "j": ["\\ud800"]}, {"t": "c"}]'
    )
    assert _ok(client, "rows", "a.json")["columns"] == ["t", "\ufffdk", "j"]
    cells = _cells(_ok(client, "rows", "a.json"))
    assert cells[0] == {
        "t": {"text": "a\ufffdb", "invalid_utf8": True},
        "\ufffdk": 1,
        "j": {"json": ["\ufffd"]},
    }
    # A sort cursor that cannot carry the value names its position instead.
    page = _ok(client, "rows", "a.json", sort="t", order="asc", limit="1")
    assert page["next_after"] is not None
    assert _keys(_ok(client, "rows", "a.json", sort="t", limit="1", after=page["next_after"])) == [
        "@2"
    ]


def test_an_aliased_parse_is_estimated_by_its_bytes() -> None:
    payload = _payload([{"v": 1}])
    built = records.build_records(
        dataclasses.replace(payload, node_count=10**9, source_bytes=100), "g"
    )
    assert built.parsed_bytes == 100 * (
        records._HELD_BYTES_PER_SOURCE_BYTE + records._HELD_BYTES_PER_NODE  # pyright: ignore[reportPrivateUsage]
    )


# ── What is not a list of records ────────────────────────────


@pytest.mark.parametrize(
    ("name", "text", "said"),
    [
        ("a.json", '{"a": 1}', "its top level is a mapping, not a list"),
        ("a.json", '"text"', "its top level is text, not a list"),
        ("a.json", "3", "its top level is a number, not a list"),
        ("a.json", "null", "its top level is null, not a list"),
        ("a.yaml", "- {a: 1}\n- [1]\n", "item 2 of its list is a list, not a mapping"),
        ("a.json", '[{"a": 1}, 2]', "item 2 of its list is a number, not a mapping"),
    ],
)
def test_any_other_document_is_not_a_list_of_records(
    client: TestClient, tmp_path: Path, name: str, text: str, said: str
) -> None:
    (tmp_path / name).write_text(text)
    for route in ("schema", "rows"):
        status, body = _get(client, route, name)
        assert (status, body["code"]) == (422, "source_unreadable")
        assert body["error"] == f"This document is not a list of records: {said}."


def test_an_empty_list_is_an_empty_table(client: TestClient, tmp_path: Path) -> None:
    path = _write(tmp_path, "a.json", [])
    assert _ok(client, "schema", path)["fields"] == []
    body = _ok(client, "rows", path)
    assert (body["rows"], body["count"], body["complete"]) == ([], 0, True)


def test_a_file_that_does_not_parse_or_is_too_large_says_so(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "bad.json").write_text('[{"a": ')
    status, body = _get(client, "schema", "bad.json")
    assert (status, body["code"]) == (422, "source_unreadable")
    assert body["error"] == "This file could not be parsed."
    assert body["detail"].startswith("ValueError: ")
    monkeypatch.setattr(structured, "STRUCTURED_PARSE_MAX_BYTES", 4)
    _write(tmp_path, "big.json", [{"a": 1}])
    status, body = _get(client, "schema", "big.json")
    assert (status, body["code"]) == (422, "source_unreadable")
    assert body["error"] == "This file is too large to show as a table."
    assert "larger than the" in body["detail"]


def test_a_yaml_stream_of_mappings_is_a_list_of_records(client: TestClient, tmp_path: Path) -> None:
    (tmp_path / "a.yaml").write_text("a: 1\n---\na: 2\nb: x\n")
    assert _cells(_ok(client, "rows", "a.yaml")) == [{"a": 1}, {"a": 2, "b": "x"}]


# ── Bounds ───────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("bound", "value", "rows", "columns"),
    [
        ("RECORDS_MAX_ROWS", 2, 2, ["a", "b"]),
        ("RECORDS_MAX_CELLS", 3, 2, ["a", "b"]),
        ("RECORDS_MAX_FIELDS", 2, 3, ["a", "b"]),
    ],
)
def test_past_a_bound_the_rest_is_not_read_and_the_page_says_so(
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    bound: str,
    value: int,
    rows: int,
    columns: list[str],
) -> None:
    monkeypatch.setattr(records, bound, value)
    path = _write(tmp_path, "a.json", [{"a": 1}, {"a": 2, "b": 2}, {"c": 3}])
    body = _ok(client, "rows", path)
    assert (len(body["rows"]), body["columns"]) == (rows, columns)
    assert (body["truncated"], body["complete"], body["reason"]) == (
        True,
        False,
        "source_truncated",
    )
    assert body["count_complete"] == (bound == "RECORDS_MAX_FIELDS")


def test_a_bound_never_hides_a_refusal(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(records, "RECORDS_MAX_ROWS", 1)
    path = _write(tmp_path, "a.json", [{"a": 1}, {"a": 2}, 3])
    assert _get(client, "schema", path)[0] == 422


# ── Generations and the shared parse ─────────────────────────


def test_a_change_moves_the_generation_and_is_read(client: TestClient, tmp_path: Path) -> None:
    path = _write(tmp_path, "a.json", [{"a": 1}])
    first = _ok(client, "rows", path)
    _write(tmp_path, path, [{"a": 1}, {"a": 2}])
    os.utime(tmp_path / path, ns=(1, 1))
    second = _ok(client, "rows", path)
    assert second["generation"] != first["generation"]
    assert second["count"] == 2
    record = _ok(client, "record", path, key="@1", generation=first["generation"])
    assert record["generation_moved"] is True


def test_the_table_and_the_tree_share_one_parse_in_either_order(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, bool]] = []
    real = structured.parse_structured_bytes

    def counted(data: bytes, ext: str, *, serialize: bool = False) -> parser.StructuredPayload:
        calls.append((ext, serialize))
        return real(data, ext, serialize=serialize)

    monkeypatch.setattr(structured, "parse_structured_bytes", counted)
    path = _write(tmp_path, "a.json", [{"a": 1}])
    tree = client.get("/api/plugin/structured/parsed", params={"path": path})
    assert tree.status_code == 200
    assert "pretty_yaml" not in tree.json() and tree.json()["yaml_available"] is True
    for route in ("schema", "rows", "record", "card"):
        _ok(client, route, path, **({"key": "@1"} if route in ("record", "card") else {}))
    yaml_copy = client.get(
        "/api/plugin/structured/parsed", params={"path": path, "projection": "yaml"}
    )
    assert (yaml_copy.status_code, yaml_copy.json()["pretty_yaml"]) == (200, "  - a: 1\n")
    assert calls == [(".json", False)]
    # A table read first parses without canonical YAML, which Tree view and on-demand
    # Copy-as-YAML both reuse without re-parsing.
    other = _write(tmp_path, "b.json", [{"a": 1}])
    _ok(client, "rows", other)
    _ok(client, "schema", other)
    for _ in range(2):
        tree = client.get("/api/plugin/structured/parsed", params={"path": other})
        assert tree.status_code == 200 and tree.json()["yaml_available"] is True
    for _ in range(2):
        yaml_copy = client.get(
            "/api/plugin/structured/parsed", params={"path": other, "projection": "yaml"}
        )
        assert (yaml_copy.status_code, yaml_copy.json()["pretty_yaml"]) == (200, "  - a: 1\n")
    assert calls == [(".json", False), (".json", False)]
    # A document that is not a list of records is parsed once, however often the Table
    # tab asks, and its refusal is remembered for the file's generation.
    mapping = _write(tmp_path, "c.json", {"a": 1})
    for route in ("schema", "rows", "rows", "schema"):
        assert _get(client, route, mapping)[0] == 422
    assert calls == [(".json", False), (".json", False), (".json", False)]
    parser._PAYLOAD_CACHE.clear()  # pyright: ignore[reportPrivateUsage]
    assert _get(client, "rows", mapping)[0] == 422
    assert calls == [(".json", False), (".json", False), (".json", False)]
    tree = client.get("/api/plugin/structured/parsed", params={"path": mapping})
    assert tree.status_code == 200 and tree.json()["yaml_available"] is True
    yaml_copy = client.get(
        "/api/plugin/structured/parsed", params={"path": mapping, "projection": "yaml"}
    )
    assert (yaml_copy.status_code, yaml_copy.json()["pretty_yaml"]) == (200, "a: 1\n")


def test_a_git_pin_reads_a_record_list(tmp_path: Path) -> None:
    store, commit = fast_import_store(
        tmp_path,
        files={
            b"people.json": b'[{"name": "ada", "n": 3}, {"name": "bob", "n": 1}]',
            b"conf.yaml": b"a: 1\n",
        },
    )

    def wire(name: str) -> str:
        return GitPath.from_segments(name.encode()).to_wire()

    async def run() -> dict[str, Any]:
        _clear()
        answers: dict[str, Any] = {}
        async with pinned_client(store, commit) as (pinned, _subject):
            for name, route, params in (
                ("rows", "rows", {"path": wire("people.json"), "sort": "n"}),
                ("record", "record", {"path": wire("people.json"), "key": "@1"}),
                ("mapping", "schema", {"path": wire("conf.yaml")}),
            ):
                response = await pinned.get(f"/api/plugin/table/{route}", params=params)
                answers[name] = (response.status_code, response.json())
        _clear()
        return answers

    answers = asyncio.run(run())
    status, rows = answers["rows"]
    assert status == 200
    assert _cells(rows) == [{"name": "bob", "n": 1}, {"name": "ada", "n": 3}]
    assert answers["record"][1]["cells"] == {"name": "ada", "n": 3}
    assert answers["mapping"][0] == 422


def test_payload_cache_enforces_byte_bound_and_clears_on_root_switch(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = _write(tmp_path, "first.json", [{"t": "a" * 200}])
    second = _write(tmp_path, "second.json", [{"t": "b" * 200}])
    sample = parser.parse_structured_bytes(
        (tmp_path / first).read_bytes(), ".json", serialize=False
    )
    one_size = parser._estimated_bytes(sample)  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(parser, "STRUCTURED_CACHE_MAX_BYTES", one_size + one_size // 2)

    _ok(client, "rows", first)
    assert len(parser._PAYLOAD_CACHE) == 1  # pyright: ignore[reportPrivateUsage]
    _ok(client, "rows", second)
    # Adding the second entry exceeds the byte budget, evicting the LRU first entry.
    assert len(parser._PAYLOAD_CACHE) == 1  # pyright: ignore[reportPrivateUsage]
    assert parser._PAYLOAD_CACHE.currbytes <= one_size + one_size // 2  # pyright: ignore[reportPrivateUsage]
    assert records.RECORDS_CACHE.keys()

    other = tmp_path / "other"
    other.mkdir()
    server._set_root_dir(other)
    assert len(parser._PAYLOAD_CACHE) == 0  # pyright: ignore[reportPrivateUsage]
    assert parser._PAYLOAD_CACHE.currbytes == 0  # pyright: ignore[reportPrivateUsage]
    assert records.RECORDS_CACHE.keys() == []


def test_nan_is_null_not_text_and_finite_floats_search_cleanly(
    client: TestClient, tmp_path: Path
) -> None:
    (tmp_path / "nums.yaml").write_text(
        "- name: missing\n  score: .nan\n- name: finite\n  score: 3.125\n",
        encoding="utf-8",
    )
    null_rows = _ok(client, "rows", "nums.yaml", **{"f.score": "null"})
    assert [row["cells"]["name"] for row in null_rows["rows"]] == ["missing"]
    empty_contains = _ok(client, "rows", "nums.yaml", **{"f.score": "contains:"})
    assert [row["cells"]["name"] for row in empty_contains["rows"]] == ["finite"]
    nan_search = _ok(client, "rows", "nums.yaml", q="NaN")
    assert nan_search["rows"] == []
    float_search = _ok(client, "rows", "nums.yaml", q="3.125")
    assert [row["cells"]["name"] for row in float_search["rows"]] == ["finite"]


def test_inflight_parse_across_root_switch_cannot_poison_new_root_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root_a = tmp_path / "root_a"
    root_b = tmp_path / "root_b"
    root_a.mkdir()
    root_b.mkdir()
    file_a = root_a / "data.json"
    file_b = root_b / "data.json"
    file_a.write_text('[{"secret": "A"}]', encoding="utf-8")
    file_b.write_text('[{"secret": "B"}]', encoding="utf-8")
    # Matching size and mtime_ns produce identical filesystem fingerprints across roots.
    os.utime(file_a, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))
    os.utime(file_b, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))

    _clear()
    server._set_root_dir(root_a)
    real_parse = structured._parse  # pyright: ignore[reportPrivateUsage]
    entered = asyncio.Event()
    release = asyncio.Event()

    async def slow_parse(ref: Any, ext: str, *, serialize: bool = True) -> parser.StructuredPayload:
        result = await real_parse(ref, ext, serialize=serialize)
        entered.set()
        await release.wait()
        return result

    monkeypatch.setattr(structured, "_parse", slow_parse)

    async def run() -> Any:
        ref_a = await structured.resolve_content("data.json")
        assert ref_a is not None
        task_a = asyncio.create_task(structured.load_structured_payload(ref_a, serialize=False))
        await entered.wait()
        server._set_root_dir(root_b)
        release.set()
        payload_a = await task_a
        assert payload_a.parsed == [{"secret": "A"}]
        monkeypatch.setattr(structured, "_parse", real_parse)
        ref_b = await structured.resolve_content("data.json")
        assert ref_b is not None
        return await structured.load_structured_payload(ref_b, serialize=False)

    payload_b = asyncio.run(run())
    assert payload_b.parsed == [{"secret": "B"}]


def test_estimated_bytes_caps_yaml_alias_node_inflation() -> None:
    keys = "".join(f"  k{i}: {i}\n" for i in range(16))
    doc = f"base: &b\n{keys}items:\n" + "  - *b\n" * 500
    raw = doc.encode("utf-8")
    parsed = parser.parse_structured_bytes(raw, ".yaml", serialize=False)
    assert parsed.node_count > parsed.source_bytes
    estimated = parser._estimated_bytes(parsed)  # pyright: ignore[reportPrivateUsage]
    unbounded_nodes = parsed.node_count * parser._HELD_BYTES_PER_NODE  # pyright: ignore[reportPrivateUsage]
    assert estimated < unbounded_nodes


# ── Envelope-wrapped record tables (?table=<json-pointer>) ───


def test_json_pointer_encoding_and_decoding() -> None:
    for segments, pointer in (
        (("items",), "/items"),
        (("roster", "companies"), "/roster/companies"),
        (("a/b", "c~d"), "/a~1b/c~0d"),
        (("a~1b",), "/a~01b"),
        (("",), "/"),
    ):
        assert records.encode_json_pointer(segments) == pointer
        assert records.decode_json_pointer(pointer) == segments
    for invalid in ("", "items", "/bad~2", "/trailing~"):
        assert records.decode_json_pointer(invalid) is None


def test_envelope_wrapped_json_and_yaml_record_tables_end_to_end(
    client: TestClient, tmp_path: Path
) -> None:
    envelope = {
        "meta": {"version": 2},
        "items": [
            {"name": "Ada", "age": 36, "joined": "2020-01-02"},
            {"name": "Bob", "age": 41, "joined": "2021-03-04"},
        ],
        "roster": {
            "companies": [
                {"company": "Acme", "seats": 10},
                {"company": "Beta", "seats": 25},
            ],
            "deep": {
                "level3": [{"found": True, "score": 9}],
                "deeper": {"level4": [{"ignored": True}]},
            },
        },
        "a/b": {
            "c~d": [{"tag": "escaped", "n": 7}],
        },
        "empty": [],
        "blanks": [{}],
        "mixed": [{"a": 1}, "two"],
    }
    json_path = _write(tmp_path, "envelope.json", envelope)
    (tmp_path / "envelope.yaml").write_text(
        "meta:\n  version: 2\n"
        "items:\n"
        "  - name: Ada\n    age: 36\n    joined: 2020-01-02\n"
        "  - name: Bob\n    age: 41\n    joined: 2021-03-04\n"
        "roster:\n  companies:\n"
        "    - company: Acme\n      seats: 10\n"
        "    - company: Beta\n      seats: 25\n"
        "  deep:\n"
        "    level3:\n"
        "      - found: true\n"
        "        score: 9\n"
        "    deeper:\n"
        "      level4:\n"
        "        - ignored: true\n"
        '"a/b":\n  "c~d":\n    - tag: escaped\n      n: 7\n',
        encoding="utf-8",
    )

    for path in (json_path, "envelope.yaml"):
        listed = _ok(client, "tables", path)["tables"]
        assert listed == [
            {
                "id": "/items",
                "label": "items",
                "group": "tables",
                "keyed": False,
                "estimate": 2,
                "path": path,
            },
            {
                "id": "/roster/companies",
                "label": "roster / companies",
                "group": "tables",
                "keyed": False,
                "estimate": 2,
                "path": path,
            },
            {
                "id": "/roster/deep/level3",
                "label": "roster / deep / level3",
                "group": "tables",
                "keyed": False,
                "estimate": 1,
                "path": path,
            },
            {
                "id": "/a~1b/c~0d",
                "label": "a/b / c~d",
                "group": "tables",
                "keyed": False,
                "estimate": 1,
                "path": path,
            },
        ]

        # Empty table param on a mapping still refuses with source_unreadable.
        status, err = _get(client, "schema", path)
        assert (status, err["code"]) == (422, "source_unreadable")

        schema = _ok(client, "schema", path, table="/items")
        assert schema["table"] == "/items"
        assert {f["name"]: f["type"] for f in schema["fields"]} == {
            "name": "text",
            "age": "integer",
            "joined": "date",
        }

        rows = _ok(client, "rows", path, table="/items", sort="age", order="desc")
        assert rows["table"] == "/items"
        assert _cells(rows) == [
            {"name": "Bob", "age": 41, "joined": "2021-03-04"},
            {"name": "Ada", "age": 36, "joined": "2020-01-02"},
        ]

        nested = _ok(
            client,
            "rows",
            path,
            table="/roster/companies",
            **{"f.company": "contains:Be"},
        )
        assert nested["table"] == "/roster/companies"
        assert _cells(nested) == [{"company": "Beta", "seats": 25}]

        depth3 = _ok(client, "rows", path, table="/roster/deep/level3")
        assert depth3["table"] == "/roster/deep/level3"
        assert _cells(depth3) == [{"found": True, "score": 9}]

        escaped = _ok(client, "rows", path, table="/a~1b/c~0d")
        assert _cells(escaped) == [{"tag": "escaped", "n": 7}]

        rec = _ok(client, "record", path, table="/items", key="@1")
        assert rec["table"] == "/items"
        assert rec["cells"] == {"name": "Ada", "age": 36, "joined": "2020-01-02"}

        card = _ok(client, "card", path, table="/items", key="@2")
        assert card["table"] == "/items"
        assert card["label"] == "Bob"

    # Unknown, non-qualifying, deeper (depth 4), or malformed pointers return 404 table_not_found
    # and do not pollute RECORDS_CACHE.
    cached_before = set(records.RECORDS_CACHE.keys())
    for bad_table in (
        "/missing",
        "/meta",
        "/empty",
        "/blanks",
        "/mixed",
        "/roster/deep/deeper/level4",
        "items",
        "/bad~2",
    ):
        status, body = _get(client, "schema", json_path, table=bad_table)
        assert (status, body["code"]) == (404, "table_not_found"), (bad_table, body)
    assert set(records.RECORDS_CACHE.keys()) == cached_before

    # A top-level list refuses any non-empty table pointer with 404 table_not_found.
    top = _write(tmp_path, "top.json", [{"x": 1}])
    status, body = _get(client, "schema", top, table="/items")
    assert (status, body["code"]) == (404, "table_not_found")


def test_parsed_endpoint_wire_coercion_preserves_native_yaml_dates_for_table(
    client: TestClient, tmp_path: Path
) -> None:
    (tmp_path / "events.yaml").write_text(
        "- name: launch\n  day: 2024-01-02\n  score: .nan\n",
        encoding="utf-8",
    )
    parsed_resp = client.get("/api/plugin/structured/parsed", params={"path": "events.yaml"})
    assert parsed_resp.status_code == 200, parsed_resp.text
    assert parsed_resp.json()["parsed"] == [
        {"name": "launch", "day": "2024-01-02", "score": ".nan"}
    ]

    assert _types(client, "events.yaml") == {"name": "text", "day": "date", "score": "real"}
    (row,) = _cells(_ok(client, "rows", "events.yaml"))
    assert row == {"name": "launch", "day": "2024-01-02", "score": {"real": "nan"}}


def test_wrapped_table_resolves_past_64_tables_and_skips_surrogate_keys(
    client: TestClient, tmp_path: Path
) -> None:
    envelope = {f"t{i}": [{"n": i}] for i in range(70)}
    path = _write(tmp_path, "many_tables.json", envelope)
    # Direct pointer resolution opens tables past WRAPPED_TABLE_MAX_TABLES cleanly.
    rows = _ok(client, "rows", path, table="/t65")
    assert _cells(rows) == [{"n": 65}]

    # Unpaired UTF-16 surrogates in mapping keys must not crash /tables wire encoding.
    (tmp_path / "surrogate.json").write_text(
        '{"bad\\ud800key": [{"a": 1}], "good": [{"b": 2}]}',
        encoding="utf-8",
    )
    tables = _ok(client, "tables", "surrogate.json")
    assert [entry["id"] for entry in tables["tables"]] == ["/good"]

    (tmp_path / "surrogate.yaml").write_text(
        '"bad\\uD800k":\n  - a: 1\ngood:\n  - b: 2\n',
        encoding="utf-8",
    )
    yaml_tables = _ok(client, "tables", "surrogate.yaml")
    assert [entry["id"] for entry in yaml_tables["tables"]] == ["/good"]


def test_huge_hex_integers_in_yaml_and_jsonc_tables_and_grid_value(
    client: TestClient, tmp_path: Path
) -> None:
    from metabrowser.builtin_plugins.structured.nodes_route import _grid_value

    huge_hex = "0x" + "f" * 4_000
    assert _grid_value(int(huge_hex, 16)) is False

    # YAML huge hex int is rejected cleanly as source_unreadable (not 500 plugin_error).
    (tmp_path / "hex_wrapped.yaml").write_text(
        f"items:\n  - a: {huge_hex}\n",
        encoding="utf-8",
    )
    status, body = _get(client, "rows", "hex_wrapped.yaml", table="/items")
    assert (status, body["code"]) == (422, "source_unreadable")

    # JSONC <= 8 KiB with huge hex int renders cleanly across schema, rows, record, and card.
    (tmp_path / "hex_wrapped.json").write_text(
        f'// jsonc\n{{"items": [{{"a": {huge_hex}, "nested": {{"h": {huge_hex}}}}}]}}\n',
        encoding="utf-8",
    )
    schema = _ok(client, "schema", "hex_wrapped.json", table="/items")
    assert {f["name"]: f["type"] for f in schema["fields"]} == {"a": "integer", "nested": "json"}
    rows = _ok(client, "rows", "hex_wrapped.json", table="/items")
    assert rows["rows"][0]["cells"]["a"] == {"int": huge_hex}
    rec = _ok(client, "record", "hex_wrapped.json", table="/items", key="@1")
    assert rec["cells"]["a"] == {"int": huge_hex}
    assert rec["cells"]["nested"] == {"json": {"h": huge_hex}}
    card = _ok(client, "card", "hex_wrapped.json", table="/items", key="@1")
    assert card["label"] == {"int": huge_hex}


def test_utf8_bom_json_past_jsonc_limit_opens_as_record_table(
    client: TestClient, tmp_path: Path
) -> None:
    from metabrowser.diff.structured_projection import JSONC_MAX_BYTES

    big_list = [{"id": i, "pad": "x" * 64} for i in range(150)]
    raw_list = b"\xef\xbb\xbf" + json.dumps(big_list).encode("utf-8")
    assert len(raw_list) > JSONC_MAX_BYTES
    (tmp_path / "bom_big.json").write_bytes(raw_list)
    body = _ok(client, "rows", "bom_big.json", limit="2")
    assert len(body["rows"]) == 2

    raw_env = b"\xef\xbb\xbf" + json.dumps({"items": big_list}).encode("utf-8")
    (tmp_path / "bom_env.json").write_bytes(raw_env)
    env_body = _ok(client, "rows", "bom_env.json", table="/items", limit="2")
    assert len(env_body["rows"]) == 2


def test_wrapped_tables_billed_by_slice_footprint_and_json_length_bounded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A small wrapped table inside a large envelope is billed proportionally, not 100% of envelope.
    envelope = {
        "blob": {"data": [{"x": i} for i in range(5_000)]},
        "small_a": [{"k": 1}, {"k": 2}],
        "small_b": [{"k": 3}, {"k": 4}],
    }
    raw = json.dumps(envelope).encode("utf-8")
    payload = parser.parse_structured_bytes(raw, ".json", serialize=False)
    full_est = (
        payload.source_bytes * records._HELD_BYTES_PER_SOURCE_BYTE
        + min(payload.node_count, payload.source_bytes) * records._HELD_BYTES_PER_NODE
    )
    small = records.build_records(payload, "g", table="/small_a")
    assert small.parsed_bytes < full_est // 10

    # _json_length stops early once visited nodes exceed _JSON_LENGTH_MAX_NODES and value > bound.
    monkeypatch.setattr(records, "_JSON_LENGTH_MAX_NODES", 20)
    huge_nested = [[] for _ in range(500)]
    built = records.build_records(_payload([{"v": huge_nested}]), "g")
    cell = built.cells(0, ("v",), max_chars=40)["v"]
    assert isinstance(cell, dict) and "text" in cell and "length" not in cell


def test_nested_object_array_subtable_cells_and_pointer_drilldown(
    client: TestClient, tmp_path: Path
) -> None:
    # 1. Multi-array wrapped JSON file with nested object arrays two hops deep.
    wrapped = {
        "orgs": [
            {
                "name": "Northwind",
                "tags": ["core"],
                "teams": [
                    {
                        "team": "Platform",
                        "members": [{"id": 1, "handle": "ada"}, {"id": 2, "handle": "bob"}],
                    }
                ],
            },
            {
                "name": "Solstice",
                "tags": [],
                "teams": [],
            },
        ],
        "footnotes": [{"code": "F1", "text": "Audited"}],
    }
    wpath = _write(tmp_path, "bundle.json", wrapped)

    orgs_rows = _ok(client, "rows", wpath, table="/orgs")
    org_cells = _cells(orgs_rows)
    # Scalar list column stays plain json (not subtable).
    assert org_cells[0]["tags"] == {"json": ["core"]}
    assert org_cells[1]["tags"] == {"json": []}
    # Nested object-array column emits lightweight subtable with addressable target.
    assert org_cells[0]["teams"] == {
        "subtable": {
            "count": 1,
            "columns": ["team", "members"],
            "target": {"path": "bundle.json", "table": "/orgs/0/teams"},
        }
    }
    assert org_cells[1]["teams"] == {"subtable": {"count": 0, "columns": ["team", "members"]}}

    # Record detail includes inline preview_rows.
    org_rec = _ok(client, "record", wpath, table="/orgs", key="@1")
    assert org_rec["cells"]["teams"]["subtable"]["preview_rows"] == [
        {"team": "Platform", "members": '[{"id":1,"handle":"ada"},{"id":2,"handle":"bob"}]'}
    ]

    # Drill down hop 1 (`/orgs/0/teams`) and hop 2 (`/orgs/0/teams/0/members`).
    teams_rows = _ok(client, "rows", wpath, table="/orgs/0/teams")
    assert _cells(teams_rows) == [
        {
            "team": "Platform",
            "members": {
                "subtable": {
                    "count": 2,
                    "columns": ["id", "handle"],
                    "target": {"path": "bundle.json", "table": "/orgs/0/teams/0/members"},
                }
            },
        }
    ]
    members_rows = _ok(client, "rows", wpath, table="/orgs/0/teams/0/members")
    assert _cells(members_rows) == [{"id": 1, "handle": "ada"}, {"id": 2, "handle": "bob"}]

    # 2. Top-level record list with >10 nested orders and a row containing an empty-dict item.
    root_list = [
        {
            "customer": "Ada",
            "orders": [
                {"meta": {"v": i}, "sku": f"S{i}", "qty": i, "price": i * 2.5} for i in range(1, 13)
            ],
        },
        {"customer": "Mixed", "orders": [{"sku": "S0"}, {}]},
    ]
    rpath = _write(tmp_path, "customers.json", root_list)
    root_rows = _cells(_ok(client, "rows", rpath))
    assert root_rows[0]["orders"] == {
        "subtable": {
            "count": 12,
            "columns": ["sku", "qty", "price", "meta"],
            "target": {"path": "customers.json", "table": "/0/orders"},
        }
    }
    # Row with an empty mapping inside the array renders inline (no broken 404 target).
    assert root_rows[1]["orders"] == {"subtable": {"count": 2, "columns": ["sku"]}}
    # Record detail slices >10 items to 5 rows x scalar-first columns.
    cust_rec = _ok(client, "record", rpath, key="@1")
    orders_sub = cust_rec["cells"]["orders"]["subtable"]
    assert orders_sub["count"] == 12
    assert len(orders_sub["preview_rows"]) == 5
    assert orders_sub["columns"] == ["sku", "qty", "price", "meta"]

    # Drilling into `/0/orders` on the top-level list resolves all 12 rows.
    drilled = _ok(client, "rows", rpath, table="/0/orders")
    assert drilled["count"] == 12

    # 3. Invalid nested pointers return 404 table_not_found.
    for bad in ("/orgs/01/teams", "/orgs/99/teams", "/orgs/0", "/orgs/1/teams", "/orgs/0/tags"):
        status, body = _get(client, "rows", wpath, table=bad)
        assert (status, body["code"]) == (404, "table_not_found"), (bad, body)
    for bad_root in ("/items", "/0", "/1/orders", "/0/customer"):
        status, body = _get(client, "rows", rpath, table=bad_root)
        assert (status, body["code"]) == (404, "table_not_found"), (bad_root, body)

    # 4. Hop depth past _NESTED_TABLE_MAX_HOPS stops emitting targets and returns 404.
    deep_leaf: Any = [{"leaf": 1}]
    for level in range(5, 0, -1):
        deep_leaf = [{"name": f"L{level}", f"c{level}": deep_leaf}]
    dpath = _write(tmp_path, "deep_hops.json", {"root": deep_leaf})
    hop4_rows = _cells(_ok(client, "rows", dpath, table="/root/0/c1/0/c2/0/c3/0/c4"))
    assert hop4_rows[0]["c5"] == {"subtable": {"count": 1, "columns": ["leaf"]}}
    status, body = _get(client, "rows", dpath, table="/root/0/c1/0/c2/0/c3/0/c4/0/c5")
    assert (status, body["code"]) == (404, "table_not_found")
