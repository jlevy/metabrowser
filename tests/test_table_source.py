"""The table source protocol in core: cells, tokens, the query grammar, and the wire.

``metabrowser.table_source`` is SDK surface that every source and the table routes share,
so these pin its rules apart from any source: the delimited source's behavior is in
``tests/test_delimited_source.py`` and the routes' transcripts in
``tests/golden/cli-api-table.tryscript.md``.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any, cast

import pytest

from metabrowser import plugin_api, table_source
from metabrowser.plugin_loader.manifest import PLUGIN_SDK_VERSION, PluginManifest
from metabrowser.source import ContentRef
from metabrowser.table_source import (
    MAX_SAFE_INTEGER,
    TABLE_PAGE_CELLS_MAX,
    TABLE_PAGE_ROWS_DEFAULT,
    TABLE_PAGE_ROWS_MAX,
    TABLE_TOKEN_MAX_CHARS,
    BackrefCount,
    FieldRef,
    Filter,
    RecordNotFoundError,
    RefFilter,
    SourceUnreadableError,
    TableField,
    TableHandle,
    TableQuery,
    TableQueryError,
    TableRecord,
    TableSchema,
    TableSourceError,
    blob_cell,
    check_table_query,
    coerce_filter_value,
    content_generation,
    cut_utf8,
    decode_cursor,
    decode_key,
    encode_cursor,
    encode_key,
    error_wire,
    integer_cell,
    page_row_limit,
    parse_position_key,
    parse_positional_cursor,
    parse_table_query,
    position_key,
    positional_cursor,
    real_cell,
    record_wire,
    stat_generation,
    stored_cell,
    text_cell,
)

# ── Cells ────────────────────────────────────────────────────


def test_integers_past_a_browser_number_keep_their_digits() -> None:
    assert integer_cell(MAX_SAFE_INTEGER) == MAX_SAFE_INTEGER
    assert integer_cell(-MAX_SAFE_INTEGER) == -MAX_SAFE_INTEGER
    assert integer_cell(MAX_SAFE_INTEGER + 1) == {"int": "9007199254740992"}
    assert integer_cell(-(10**30)) == {"int": "-" + "1" + "0" * 30}


def test_reals_json_cannot_carry_are_named() -> None:
    assert real_cell(1.5) == 1.5
    assert real_cell(float("inf")) == {"real": "inf"}
    assert real_cell(float("-inf")) == {"real": "-inf"}
    assert real_cell(float("nan")) == {"real": "nan"}


def test_text_is_plain_until_cut_or_invalid() -> None:
    assert text_cell("short", max_chars=10) == "short"
    assert text_cell("abcdef", max_chars=3) == {"text": "abc", "length": 6}
    assert text_cell("ab�", invalid_utf8=True) == {"text": "ab�", "invalid_utf8": True}
    assert text_cell("", max_chars=0) == ""


def test_a_byte_cut_never_splits_a_character() -> None:
    assert cut_utf8("aé", 2) == "a"
    assert cut_utf8("aé", 3) == "aé"
    assert cut_utf8("€€", 4) == "€"
    assert text_cell("€€", max_bytes=4) == {"text": "€", "length": 2}


def test_a_stored_type_is_shown_rather_than_coerced() -> None:
    assert stored_cell("abc", "text") == {"value": "abc", "stored": "text"}


def test_blob_cell_bounds_hex_and_preserves_total_length() -> None:
    assert blob_cell(b"\x00\xff\x10", max_bytes=8) == {
        "blob": True,
        "length": 3,
        "hex": "00ff10",
    }
    assert blob_cell(b"\xde\xad\xbe\xef", max_bytes=2) == {
        "blob": True,
        "length": 4,
        "hex": "dead",
    }
    assert blob_cell(b"\xaa\xbb", length=1024, max_bytes=2) == {
        "blob": True,
        "length": 1024,
        "hex": "aabb",
    }
    assert blob_cell(b"\xaa\xbb", max_bytes=0) == {"blob": True, "length": 2, "hex": ""}


def test_content_generation_uses_stat_locally_and_sanitizes_pin_fingerprints(
    tmp_path: Path,
) -> None:
    loop = asyncio.new_event_loop()
    try:
        local = tmp_path / "data.csv"
        local.write_text("a\n1\n")
        ref = ContentRef(
            identity="data.csv",
            logical_ext=".csv",
            fingerprint="blob:abc/123",
            stored_size=4,
            reader=cast(Any, object()),
        )
        handle = TableHandle(ref=ref, name="data.csv", local_path=local, loop=loop)
        assert content_generation(handle) == stat_generation(local)

        local.unlink()
        with pytest.raises(SourceUnreadableError):
            content_generation(handle)

        pinned = TableHandle(ref=ref, name="data.csv", local_path=None, loop=loop)
        assert content_generation(pinned) == "blob_abc_123"

        empty_ref = ContentRef(
            identity="data.csv",
            logical_ext=".csv",
            fingerprint="",
            stored_size=0,
            reader=cast(Any, object()),
        )
        assert (
            content_generation(
                TableHandle(ref=empty_ref, name="data.csv", local_path=None, loop=loop)
            )
            == "0"
        )
    finally:
        loop.close()


def test_record_wire_omits_optional_slots_when_unset_and_includes_when_populated() -> None:
    ref = FieldRef(table="orders", fields=("user_id",), to=("id",))
    minimal = TableRecord(
        key="k.WzFd",
        cells={"id": 1},
        generation="g1",
        positional=False,
        referenced_by=(BackrefCount(ref=ref, count=2, count_complete=True),),
        body_markdown="",
        field_diagnostics={"id": ()},
    )
    minimal_wire = record_wire("app.db/users", "users", minimal, requested_generation="g1")
    assert "body_markdown" not in minimal_wire
    assert "field_diagnostics" not in minimal_wire
    assert "table_label" not in minimal_wire["referenced_by"][0]
    assert minimal_wire["generation_moved"] is False

    rich = TableRecord(
        key="k.WzFd",
        cells={"id": 1},
        generation="g2",
        positional=True,
        referenced_by=(BackrefCount(ref=ref, count=2, count_complete=True, table_label="Orders"),),
        body_markdown="# Details\n\nBody text.",
        field_diagnostics={"id": ("repaired",), "empty": ()},
    )
    rich_wire = record_wire("app.db/users", "users", rich, requested_generation="g1")
    assert rich_wire["body_markdown"] == "# Details\n\nBody text."
    assert rich_wire["field_diagnostics"] == {"id": ["repaired"]}
    assert rich_wire["referenced_by"][0]["table_label"] == "Orders"
    assert rich_wire["generation_moved"] is True


# ── Tokens ───────────────────────────────────────────────────


def test_keys_and_cursors_are_deterministic_round_trips() -> None:
    key = encode_key([7, "é"])
    assert key == encode_key([7, "é"])
    assert key is not None and key.startswith("k.")
    assert decode_key(key) == [7, "é"]
    cursor = encode_cursor([1, 2.5, 3])
    assert cursor is not None and cursor.startswith("c.")
    assert decode_cursor(cursor) == [1, 2.5, 3]


def test_a_token_past_the_bound_is_not_minted() -> None:
    assert encode_key(["x" * TABLE_TOKEN_MAX_CHARS]) is None
    assert encode_cursor(["x" * TABLE_TOKEN_MAX_CHARS]) is None


@pytest.mark.parametrize("token", ["k.", "c.!!", "x.e30", "c.e30", "c." + "A" * 2000])
def test_a_forged_cursor_is_a_bad_query(token: str) -> None:
    with pytest.raises(TableQueryError):
        decode_cursor(token)


def test_positions_and_positional_cursors() -> None:
    assert position_key(3) == "@3"
    assert parse_position_key("@3") == 3
    assert parse_position_key("k.abc") is None
    for bad in ("@0", "@03", "@x", "@", "@٣", "@" + "9" * 19, "@" + "1" * 5000):
        with pytest.raises(RecordNotFoundError):
            parse_position_key(bad)
    assert positional_cursor(200, "ab12") == "@200.ab12"
    assert parse_positional_cursor("@200.ab12") == (200, "ab12")
    assert parse_positional_cursor("c.abc") is None
    for bad in ("@200", "@x.ab", "@1.a.b", "@" + "1" * 5000 + ".abc"):
        with pytest.raises(TableQueryError):
            parse_positional_cursor(bad)


def test_stat_generation_follows_identity_size_and_time(tmp_path: Path) -> None:
    target = tmp_path / "a.csv"
    target.write_text("a\n1\n")
    first = stat_generation(target)
    assert first == stat_generation(target)
    target.write_text("a\n12\n")
    assert stat_generation(target) != first


# ── The query grammar ────────────────────────────────────────


def test_an_empty_query_is_the_first_default_page() -> None:
    assert parse_table_query([("path", "a.csv")]) == TableQuery()
    assert TableQuery().limit == TABLE_PAGE_ROWS_DEFAULT


def test_every_parameter_parses() -> None:
    query = parse_table_query(
        [
            ("sort", "n"),
            ("order", "desc"),
            ("q", "ada"),
            ("f.n", "gt:5"),
            ("f.n", "le:9"),
            ("f.x", "null"),
            ("f.y", "eq:"),
            ("ref", "users:k.WzFd"),
            ("cols", "a,b"),
            ("cols", "c"),
            ("after", "c.WzJd"),
            ("limit", "5000"),
        ]
    )
    assert query == TableQuery(
        sort="n",
        order="desc",
        q="ada",
        filters=(
            Filter("n", "gt", "5"),
            Filter("n", "le", "9"),
            Filter("x", "null", None),
            Filter("y", "eq", ""),
        ),
        ref=RefFilter(table="users", key="k.WzFd"),
        cols=("a,b", "c"),
        after="c.WzJd",
        limit=TABLE_PAGE_ROWS_MAX,
    )


def test_cols_names_one_field_per_parameter_in_page_order() -> None:
    # A header cell may hold a comma, so `cols` never splits one.
    query = parse_table_query([("cols", "Last, First"), ("cols", "b")])
    assert query.cols == ("Last, First", "b")


def test_ref_splits_at_its_last_colon() -> None:
    # A key token has no colon, and a table name (a SQLite one) may.
    query = parse_table_query([("ref", "app:users:k.WzFd")])
    assert query.ref == RefFilter(table="app:users", key="k.WzFd")


@pytest.mark.parametrize(
    ("raw", "limit"),
    [
        ("7", 7),
        ("007", 7),
        (str(TABLE_PAGE_ROWS_MAX + 1), TABLE_PAGE_ROWS_MAX),
        ("9" * 19, TABLE_PAGE_ROWS_MAX),
        ("1" * 5000, TABLE_PAGE_ROWS_MAX),
    ],
)
def test_a_limit_is_clamped_without_converting_a_long_digit_string(raw: str, limit: int) -> None:
    assert parse_table_query([("limit", raw)]).limit == limit


def test_a_page_of_wide_rows_carries_fewer_of_them() -> None:
    assert page_row_limit(100, 12) == 100
    assert page_row_limit(TABLE_PAGE_ROWS_MAX, 12) == TABLE_PAGE_CELLS_MAX // 12
    assert page_row_limit(100, TABLE_PAGE_CELLS_MAX) == 1
    assert page_row_limit(100, TABLE_PAGE_CELLS_MAX * 4) == 1
    assert page_row_limit(5, 0) == 5


def test_an_error_detail_cannot_replace_the_envelope_keys() -> None:
    exc = TableSourceError("refused", code="forged", type="x", path="/etc", error="e", param="p")
    wire = error_wire("a.csv", exc)
    assert wire == {
        "type": "table_error",
        "path": "a.csv",
        "code": "table_error",
        "error": "refused",
        "param": "p",
    }


@pytest.mark.parametrize(
    ("items", "param"),
    [
        ([("bogus", "1")], "bogus"),
        ([("sort", "a"), ("sort", "b")], "sort"),
        ([("order", "up")], "order"),
        ([("limit", "0")], "limit"),
        ([("limit", "-3")], "limit"),
        ([("limit", "x")], "limit"),
        ([("f.n", "between:1")], "f.n"),
        ([("f.n", "gt")], "f.n"),
        ([("f.n", "null:x")], "f.n"),
        ([("f.", "eq:1")], "f."),
        ([("ref", "users")], "ref"),
        ([("cols", "")], "cols"),
        ([("cols", "a"), ("cols", "")], "cols"),
        ([("limit", "000")], "limit"),
    ],
)
def test_a_malformed_parameter_is_refused_by_name(items: list[tuple[str, str]], param: str) -> None:
    with pytest.raises(TableQueryError) as caught:
        parse_table_query(items)
    assert caught.value.details["param"] == param


def _schema() -> TableSchema:
    return TableSchema(
        table="",
        fields=(
            TableField(name="n", type="integer", sortable=True, filterable=True),
            TableField(name="blob", type="blob", sort_note="blobs do not sort"),
            TableField(
                name="owner",
                type="integer",
                filterable=True,
                ref=FieldRef(table="users", fields=("owner",), to=("id",)),
            ),
        ),
        key=(),
        default_columns=("n", "owner"),
        references=(FieldRef(table="users", fields=("owner",), to=("id",)),),
    )


@pytest.mark.parametrize(
    ("query", "message"),
    [
        (TableQuery(sort="nope"), "no field named 'nope'"),
        (TableQuery(sort="blob"), "'blob' is not sortable: blobs do not sort"),
        (TableQuery(filters=(Filter("blob", "eq", "x"),)), "'blob' is not filterable"),
        (TableQuery(cols=("n", "gone")), "no field named 'gone'"),
        (TableQuery(ref=RefFilter("teams", "@1")), "no field of this table references 'teams'"),
    ],
)
def test_the_schema_refuses_what_it_cannot_serve(query: TableQuery, message: str) -> None:
    with pytest.raises(TableQueryError, match=message):
        check_table_query(query, _schema())


def test_the_schema_admits_what_it_states() -> None:
    check_table_query(
        TableQuery(
            sort="n",
            filters=(Filter("owner", "eq", "1"),),
            ref=RefFilter("users", "@1", via=(("owner",), ("id",))),
        ),
        _schema(),
    )


def test_via_query_parsing_and_schema_validation() -> None:
    query = parse_table_query([("ref", "users:k.WzFd"), ("via", json.dumps([["owner"], ["id"]]))])
    assert query.ref == RefFilter(table="users", key="k.WzFd", via=(("owner",), ("id",)))
    check_table_query(query, _schema())

    with pytest.raises(TableQueryError, match="via does not name a declared relationship"):
        check_table_query(
            TableQuery(ref=RefFilter("users", "@1", via=(("other",), ("id",)))),
            _schema(),
        )

    for bad_items in (
        [("via", json.dumps([["owner"], ["id"]]))],
        [("ref", "users:@1"), ("via", "{not-json")],
        [("ref", "users:@1"), ("via", json.dumps([["owner"]]))],
        [("ref", "users:@1"), ("via", json.dumps([[], []]))],
        [("ref", "users:@1"), ("via", json.dumps([["owner", "extra"], ["id"]]))],
        [("ref", "users:@1"), ("via", json.dumps([[1], ["id"]]))],
    ):
        with pytest.raises(TableQueryError) as caught:
            parse_table_query(bad_items)
        assert caught.value.details["param"] == "via"


def test_filter_values_are_typed_by_their_field() -> None:
    integer = TableField(name="n", type="integer")
    assert coerce_filter_value(integer, "-4") == -4
    assert coerce_filter_value(TableField(name="r", type="real"), "2.5") == 2.5
    assert coerce_filter_value(TableField(name="b", type="boolean"), "TRUE") is True
    assert coerce_filter_value(TableField(name="t", type="text"), "9") == "9"
    with pytest.raises(TableQueryError, match="not an integer"):
        coerce_filter_value(integer, "nine")


# ── SDK surface ──────────────────────────────────────────────


def test_the_plugin_api_exports_what_a_source_implements_and_no_host_wiring() -> None:
    exported = set(plugin_api.__all__)
    assert {"TableSource", "TableHandle", "text_cell", "encode_cursor"} <= exported
    assert all(hasattr(table_source, name) for name in exported if name.startswith("Table"))
    # The registry and the routes' own wiring are the host's, not a plugin's.
    for host_only in ("install_table_sources", "open_table_source", "page_wire"):
        assert host_only not in exported


def _manifest(**fields: object) -> PluginManifest:
    data: dict[str, object] = {
        "plugin": {"name": "csvish", "sdk_version": PLUGIN_SDK_VERSION, "requires": ["table"]},
        "kind": [{"id": "csvish", "match": {"ext": ".csvish"}}],
        "table_source": [{"kind": "csvish", "adapter": "csvish.source:adapter"}],
    }
    data.update(fields)
    return PluginManifest.model_validate(data)


def test_a_table_source_declaration_validates() -> None:
    assert _manifest().validate_consistency() == []


@pytest.mark.parametrize(
    ("fields", "problem"),
    [
        (
            {"plugin": {"name": "csvish", "sdk_version": PLUGIN_SDK_VERSION}},
            "plugin 'csvish' declares a [[table_source]] but does not require 'table'",
        ),
        (
            {"table_source": [{"kind": "other", "adapter": "m:a"}]},
            "table_source kind 'other' is not a [[kind]] this plugin declares",
        ),
        (
            {"table_source": [{"kind": "csvish", "adapter": "m:a"}] * 2},
            "table_source kind 'csvish' is declared more than once",
        ),
        (
            {"table_source": [{"kind": "csvish", "adapter": "no_colon"}]},
            "table_source 'csvish' has malformed adapter 'no_colon'",
        ),
    ],
)
def test_a_table_source_declaration_is_checked(fields: dict[str, object], problem: str) -> None:
    problems = _manifest(**fields).validate_consistency()
    assert any(found.startswith(problem) for found in problems), problems


@pytest.mark.parametrize(
    ("spec", "problem"),
    [
        ({"kind": "folder", "adapter": "m:a", "offer": "m:o"}, None),
        ({"kind": "folder", "adapter": "m:a", "directory_offer": "m:d"}, None),
        (
            {"kind": "folder", "adapter": "m:a"},
            "a folder table source requires exactly one offer",
        ),
        (
            {"kind": "folder", "adapter": "m:a", "offer": "m:o", "directory_offer": "m:d"},
            "a folder table source requires exactly one offer",
        ),
        (
            {"kind": "csvish", "adapter": "m:a", "offer": "m:o"},
            "only a folder table source can declare an offer",
        ),
        (
            {"kind": "csvish", "adapter": "m:a", "directory_offer": "m:d"},
            "only a folder table source can declare an offer",
        ),
    ],
)
def test_folder_table_source_manifest_rules(spec: dict[str, object], problem: str | None) -> None:
    kind_list = [] if spec["kind"] == "folder" else [{"id": "csvish", "match": {"ext": ".csvish"}}]
    manifest = _manifest(kind=kind_list, table_source=[spec])
    problems = manifest.validate_consistency()
    if problem is None:
        assert problems == []
    else:
        assert any(found.startswith(problem) for found in problems), problems


def test_subtable_cell_bounds_scalar_first_columns_and_json_safety() -> None:
    import json
    from datetime import date, datetime

    from metabrowser.table_source import (
        MAX_SAFE_INTEGER,
        SUBTABLE_INLINE_MAX_ROWS,
        SUBTABLE_PREVIEW_COLS,
        SUBTABLE_PREVIEW_ROWS,
        is_nonempty_object_array,
        is_object_array,
        subtable_cell,
        subtable_columns_from_items,
        subtable_from_items,
    )

    assert (SUBTABLE_INLINE_MAX_ROWS, SUBTABLE_PREVIEW_ROWS, SUBTABLE_PREVIEW_COLS) == (10, 5, 6)

    assert is_object_array([]) is False
    assert is_object_array([{}]) is False
    assert is_object_array([1, 2]) is False
    assert is_object_array([{"a": 1}, {}]) is True
    assert is_nonempty_object_array([{"a": 1}, {}]) is False
    assert is_nonempty_object_array([{"a": 1}, {"b": 2}]) is True

    # Empty subtable omits target and preview_rows.
    empty = subtable_cell(
        0,
        ["metric", "amount"],
        target_path="a.json",
        target_table="/facts",
        preview_rows=[{"metric": "x"}],
    )
    assert empty == {"subtable": {"count": 0, "columns": ["metric", "amount"]}}

    # Grid cell (include_preview=False) stays lightweight without preview_rows.
    small_items = [
        {"metric": "rev", "amount": 100, "extra": {"k": 1}},
        {"metric": "cost", "amount": 60, "extra": {"k": 2}},
    ]
    grid = subtable_from_items(
        small_items,
        include_preview=False,
        target_path="rec.json",
        target_table="/data/facts",
        label="Facts",
    )
    assert grid == {
        "subtable": {
            "count": 2,
            "columns": ["metric", "amount", "extra"],
            "label": "Facts",
            "target": {"path": "rec.json", "table": "/data/facts"},
        }
    }

    # Inline Record Detail (<= 10 rows) keeps all rows and preserves authored column order.
    inline = subtable_from_items(small_items, include_preview=True)
    assert inline is not None
    assert len(inline["subtable"]["preview_rows"]) == 2
    assert inline["subtable"]["columns"] == ["metric", "amount", "extra"]
    assert inline["subtable"]["preview_rows"][0]["extra"] == '{"k":1}'

    # Large Record Detail (> 10 rows) slices to 5 rows x 6 scalar-first columns.
    wide_items = [
        {
            "nested_a": {"deep": i},
            "nested_b": [i, i + 1],
            "s1": f"m{i}",
            "s2": i,
            "s3": True,
            "s4": date(2025, 1, 1),
            "s5": datetime(2025, 1, 1, 12, 0),
            "s6": float(i) + 0.5,
            "s7": "seventh-scalar",
        }
        for i in range(15)
    ]
    cols = subtable_columns_from_items(wide_items, max_columns=SUBTABLE_PREVIEW_COLS)
    assert cols == ("s1", "s2", "s3", "s4", "s5", "s6")
    large = subtable_from_items(
        wide_items,
        include_preview=True,
        target_path="rec.json",
        target_table="/wide",
    )
    assert large is not None
    sub = large["subtable"]
    assert sub["count"] == 15
    assert sub["columns"] == ["s1", "s2", "s3", "s4", "s5", "s6"]
    assert len(sub["preview_rows"]) == SUBTABLE_PREVIEW_ROWS
    assert sub["preview_rows"][0]["s4"] == "2025-01-01"
    assert sub["preview_rows"][0]["s5"] == "2025-01-01T12:00:00"

    # Strict JSON safety: lone surrogates, > MAX_SAFE_INTEGER, NaN/Inf, bytes, long text.
    tricky = [
        {
            "bad\ud800key": "hi\ud800there",
            "big": MAX_SAFE_INTEGER + 99,
            "nan": float("nan"),
            "inf": float("inf"),
            "ninf": float("-inf"),
            "raw": b"\xde\xad\xbe\xef",
            "long": "z" * 400,
        }
    ]
    safe = subtable_from_items(tricky, include_preview=True)
    assert safe is not None
    encoded = json.dumps(safe, allow_nan=False)
    decoded = json.loads(encoded)["subtable"]["preview_rows"][0]
    assert decoded["bad\ufffdkey"] == "hi\ufffdthere"
    assert decoded["big"] == str(MAX_SAFE_INTEGER + 99)
    assert (decoded["nan"], decoded["inf"], decoded["ninf"]) == ("NaN", "Infinity", "-Infinity")
    assert decoded["raw"] == "deadbeef"
    assert len(decoded["long"]) == 160 and decoded["long"].endswith("…")
