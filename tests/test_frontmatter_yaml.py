"""Parity and pure-emitter tests for guarded C-first YAML parsing in ``frontmatter_yaml``.

Every test below verifies exact parity between the default ``c-first`` libyaml
``yaml._yaml.CParser`` fast path and forced pure-Python ``ruamel.yaml``
(``METABROWSER_PURE_YAML=1``) across all four public loaders:
``load_frontmatter_yaml``, ``load_bounded_yaml``, ``load_bounded_yaml_documents``,
and ``load_bounded_native_yaml_documents``.
"""

from __future__ import annotations

import datetime as dt
import math
import re
from typing import Any

import pytest
from ruamel.yaml import YAML
from ruamel.yaml import resolver as ruamel_resolver

from metabrowser import frontmatter_yaml
from metabrowser.builtin_plugins.structured import parser as structured_parser
from metabrowser.frontmatter_yaml import (
    FRONTMATTER_MAX_EXPANDED_SIZE,
    PURE_YAML_ENV,
    YAML_MAX_DEPTH,
    BoundedYamlError,
    FrontmatterError,
    TypedList,
    TypedText,
    load_bounded_native_yaml_documents,
    load_bounded_yaml,
    load_bounded_yaml_documents,
    load_frontmatter_yaml,
    yaml_parser_mode,
)


def _deep_equal_with_nan_and_types(left: object, right: object) -> bool:
    """Compare nested Python values strictly, including NaN, -0.0 sign, and exact types."""

    if type(left) is not type(right):
        return False
    if isinstance(left, float) and isinstance(right, float):
        if math.isnan(left) and math.isnan(right):
            return True
        if left == 0.0 and right == 0.0:
            return math.copysign(1.0, left) == math.copysign(1.0, right)
        return left == right
    if isinstance(left, dt.datetime) and isinstance(right, dt.datetime):
        return left == right and left.tzname() == right.tzname()
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(
            _deep_equal_with_nan_and_types(a, b) for a, b in zip(left, right, strict=True)
        )
    if isinstance(left, dict) and isinstance(right, dict):
        if len(left) != len(right):
            return False
        left_items = list(left.items())
        right_items = list(right.items())
        return all(
            _deep_equal_with_nan_and_types(lk, rk) and _deep_equal_with_nan_and_types(lv, rv)
            for (lk, lv), (rk, rv) in zip(left_items, right_items, strict=True)
        )
    return left == right


def _run_both_modes(
    monkeypatch: pytest.MonkeyPatch,
    fn: Any,
) -> tuple[tuple[bool, object], tuple[bool, object]]:
    """Run *fn* under default ``c-first`` and forced ``METABROWSER_PURE_YAML=1``."""

    def _capture() -> tuple[bool, object]:
        try:
            return True, fn()
        except BoundedYamlError as exc:
            return False, (type(exc), exc.over_budget, str(exc))

    monkeypatch.delenv(PURE_YAML_ENV, raising=False)
    assert yaml_parser_mode() == "c-first"
    c_result = _capture()

    monkeypatch.setenv(PURE_YAML_ENV, "1")
    assert yaml_parser_mode() == "pure"
    pure_result = _capture()

    return c_result, pure_result


def _assert_parity(monkeypatch: pytest.MonkeyPatch, fn: Any) -> object:
    c_res, p_res = _run_both_modes(monkeypatch, fn)
    assert c_res[0] == p_res[0], f"outcome mismatch: c-first={c_res!r} pure={p_res!r}"
    if c_res[0]:
        assert _deep_equal_with_nan_and_types(c_res[1], p_res[1]), (
            f"value mismatch:\n  c-first: {c_res[1]!r}\n  pure:    {p_res[1]!r}"
        )
    else:
        assert c_res[1] == p_res[1], (
            f"error mismatch:\n  c-first: {c_res[1]!r}\n  pure:    {p_res[1]!r}"
        )
    return c_res[1]


def test_yaml_parser_mode_tracks_env_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(PURE_YAML_ENV, raising=False)
    assert yaml_parser_mode() == "c-first"

    monkeypatch.setenv(PURE_YAML_ENV, "0")
    assert yaml_parser_mode() == "c-first"

    monkeypatch.setenv(PURE_YAML_ENV, "")
    assert yaml_parser_mode() == "c-first"

    monkeypatch.setenv(PURE_YAML_ENV, "1")
    assert yaml_parser_mode() == "pure"


def test_c_fast_path_runs_without_invoking_ruamel_on_standard_yaml(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Confirm the CParser path actually handles ordinary YAML rather than falling back."""

    monkeypatch.delenv(PURE_YAML_ENV, raising=False)

    def _forbid(*_args: object, **_kwargs: object) -> Any:
        raise AssertionError("pure ruamel fallback ran unexpectedly on C-eligible YAML")

    monkeypatch.setattr(frontmatter_yaml, "_new_yaml", _forbid)
    monkeypatch.setattr(frontmatter_yaml, "YAML", _forbid)

    sample = (
        "title: Quarterly Report\n"
        "enabled: true\n"
        "flag_word: yes\n"
        "off_word: off\n"
        "count: 010\n"
        "ratio: 1.5\n"
        "date: 2026-11-17\n"
        "items:\n"
        "  - name: alpha\n"
        "    empty: null\n"
        "  - name: beta\n"
        '    quoted: "123"\n'
    )
    fm = load_frontmatter_yaml(sample)
    assert isinstance(fm, dict)
    assert fm["flag_word"] == "yes"
    assert fm["off_word"] == "off"
    assert fm["count"] == 10
    assert fm["date"] == "2026-11-17"

    bounded = load_bounded_yaml(sample, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE)
    assert bounded == fm

    docs = load_bounded_yaml_documents(
        sample + "---\nsecond: 2\n", max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE
    )
    assert len(docs) == 2 and docs[1] == {"second": 2}

    native = load_bounded_native_yaml_documents(
        sample, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE, max_nodes=1_000
    )
    assert len(native) == 1
    assert isinstance(native[0], dict)
    assert native[0]["date"] == dt.date(2026, 11, 17)


YAML_12_SCALAR_CASES = [
    # YAML 1.1 booleans stay strings in YAML 1.2
    "a: yes\nb: no\nc: on\nd: off\ne: y\nf: n\ng: Y\nh: N\ni: YES\nj: OFF\n",
    # YAML 1.2 booleans and case sensitivity
    "a: true\nb: True\nc: TRUE\nd: false\ne: False\nf: FALSE\ng: tRuE\nh: fAlSe\n",
    # Null forms and empty scalars
    "a: null\nb: Null\nc: NULL\nd: ~\ne:\nf: ''\ng: \"\"\nh: nUlL\n",
    # Integers: decimal, leading-zero decimal (not octal), underscores, 0o/0x/0b, signs
    (
        "d0: 0\nd00: 00\nd08: 08\nd09: 09\nd10: 010\ndneg: -010\ndpos: +010\n"
        "neg0: -0\npos0: +0\nunder: 1_000\nunder0: 0_1\n"
        "oct: 0o10\nnoct: -0o10\npoct: +0o10\n"
        "hex: 0x10\nnhex: -0x10\nphex: +0x10\nhexe: 0x1e5\nhexstr: 0x1e+5\n"
        "bin: 0b10\nnbin: -0b10\nupper: 0X10\nuppero: 0O10\nupperb: 0B10\n"
        "badu: _1\n"
    ),
    # Floats, special values, and ruamel's exact (1, 2) regex boundaries
    (
        "f1: .1\nf2: 1.\nf3: 1.0\nf4: 1e5\nf5: 1E+5\nf6: 1e-5\n"
        "f7: .1e2\nf8: .1e+2\nf9: .1e-2\nf10: 1.e2\nf11: 1_000.5\n"
        "f12: 1._2\nf13: 1_.2\nf14: -0.0\nf15: +0.0\n"
        "f16: 1e500\nf17: -1e500\nf18: 1e-500\n"
        "inf1: .inf\ninf2: .Inf\ninf3: .INF\ninf4: +.inf\ninf5: -.inf\n"
        "nan1: .nan\nnan2: .NaN\nnan3: .NAN\nnan4: +.nan\nnan5: -.nan\n"
        "sexag: 1:20\nsexagf: 1:20.5\n"
    ),
    # Dates and timestamps (ISO strings in JSON-safe mode, date/datetime in native mode)
    (
        "d: 2026-11-17\n"
        "short_date: 2026-1-7\n"
        "dt_z: 2026-11-17T10:00:00Z\n"
        "dt_space: 2026-11-17 10:00:00\n"
        "dt_frac_tz: 2026-11-17 10:00:00.1234567 -05:30\n"
        "dt_short: 2026-1-7 1:02:03\n"
        "dt_tz_hr: 2026-11-17 01:02:03.5 -5\n"
        "quoted_date: '2026-11-17'\n"
    ),
    # Quoted & block scalars
    (
        'q1: "true"\nq2: \'null\'\nq3: "010"\nq4: "hello\\nworld"\n'
        "b1: |\n  line one\n  line two\n"
        "b2: |-\n  trimmed\n"
        "b3: >-\n  folded\n  line\n"
    ),
]


@pytest.mark.parametrize("text", YAML_12_SCALAR_CASES)
def test_yaml_12_scalar_parity_across_all_loaders(
    monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    _assert_parity(monkeypatch, lambda: load_frontmatter_yaml(text))
    _assert_parity(
        monkeypatch,
        lambda: load_bounded_yaml(text, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE),
    )
    _assert_parity(
        monkeypatch,
        lambda: load_bounded_yaml_documents(text, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE),
    )
    _assert_parity(
        monkeypatch,
        lambda: load_bounded_native_yaml_documents(
            text, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE, max_nodes=10_000
        ),
    )


def test_native_vs_json_safe_date_and_float_mode_distinction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    text = "day: 2026-11-17\nstamp: 2026-11-17T10:00:00Z\ninf: .inf\nnan: .nan\n"
    json_safe = _assert_parity(
        monkeypatch,
        lambda: load_bounded_yaml(text, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE),
    )
    assert json_safe == {
        "day": "2026-11-17",
        "stamp": "2026-11-17T10:00:00+00:00",
        "inf": ".inf",
        "nan": ".nan",
    }

    native = _assert_parity(
        monkeypatch,
        lambda: load_bounded_native_yaml_documents(
            text, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE, max_nodes=100
        ),
    )
    assert isinstance(native, list) and len(native) == 1
    doc = native[0]
    assert isinstance(doc, dict)
    assert doc["day"] == dt.date(2026, 11, 17)
    assert isinstance(doc["stamp"], dt.datetime)
    assert doc["stamp"].tzname() == "Z"
    assert math.isinf(doc["inf"]) and doc["inf"] > 0
    assert math.isnan(doc["nan"])


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   \n# comment only\n",
        "---\n",
        "---\n---\n",
        "a: 1\n---\nb: 2\n",
        "---\na: 1\n---\n# trailing empty doc\n",
        "a: 1\n...\n",
        "---\na: 1\n...\n---\nb: 2\n...\n",
    ],
)
def test_multi_document_stream_parity(monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    _assert_parity(monkeypatch, lambda: load_frontmatter_yaml(text))
    _assert_parity(
        monkeypatch,
        lambda: load_bounded_yaml(text, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE),
    )
    _assert_parity(
        monkeypatch,
        lambda: load_bounded_yaml_documents(text, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE),
    )
    _assert_parity(
        monkeypatch,
        lambda: load_bounded_native_yaml_documents(
            text, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE, max_nodes=1_000
        ),
    )


@pytest.mark.parametrize(
    "text",
    [
        "a: 1\na: 2\n",
        "1: int\n'1': str\n",
        "1: int\ntrue: bool\n",
        "1: int\n1.0: float\n",
        "2026-11-17: date\n'2026-11-17': str\n",
        "null: n\n'null': s\n",
        ".inf: a\n'.inf': b\n",
        ".nan: a\n'.nan': b\n",
    ],
)
def test_duplicate_and_non_string_key_parity(monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    _assert_parity(monkeypatch, lambda: load_frontmatter_yaml(text))
    _assert_parity(
        monkeypatch,
        lambda: load_bounded_yaml(
            text, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE, keep_last_duplicate=False
        ),
    )
    _assert_parity(
        monkeypatch,
        lambda: load_bounded_yaml(
            text, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE, keep_last_duplicate=True
        ),
    )
    _assert_parity(
        monkeypatch,
        lambda: load_bounded_native_yaml_documents(
            text, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE, max_nodes=1_000
        ),
    )


GUARDED_FALLBACK_CASES = [
    # Anchors, aliases, and merge keys
    "base: &b {x: 1, y: 2}\nderived: {<<: *b, y: 3}\ncopy: *b\n",
    # Explicit tags
    "s: !!str 123\nb: !!binary aGVsbG8=\nst: !!set {b, a}\nom: !!omap [k: 1]\npr: !!pairs [a: 1]\n",
    # Directives
    "%YAML 1.2\n---\non: 1\nmode: 0755\n",
    "%YAML 1.1\n---\non: 1\n",
    "%YAML 1.31\n---\na: 1\n",
    # Tabs, BOM, non-ASCII line separators
    "a: 1\n\tb: 2\n",
    "\ufeffa: 1\n",
    "a: 1\x85b: 2\n",
    "a: 1\u2028b: 2\n",
    "a: 1\u2029b: 2\n",
    # Lone surrogates and surrogate pairs
    'x: "\\ud800"\npair: "\\ud83d\\ude00"\n',
    # Block header comment, space-only line after block header, root block scalar
    "a: |#\n  hi\n",
    "a: |\n  \n    hi\n",
    "|\n  # root block\n",
    # Flow value colons (JSON-style and flow sequence colon divergence)
    '{"a":1, "b":2}\n',
    '["a":1]\n',
    # Complex mapping keys
    "? [a, b]\n: tuple key\n",
    # Plain = and <<
    "eq: =\nm: <<\n",
    # Oversized hex / decimal integers
    "huge_hex: 0x" + "f" * 4_000 + "\n",
    "huge_dec: " + "9" * 4_301 + "\n",
]


@pytest.mark.parametrize("text", GUARDED_FALLBACK_CASES)
def test_guarded_fallback_parity(monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    _assert_parity(monkeypatch, lambda: load_frontmatter_yaml(text))
    _assert_parity(
        monkeypatch,
        lambda: load_bounded_yaml(text, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE),
    )
    _assert_parity(
        monkeypatch,
        lambda: load_bounded_yaml_documents(text, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE),
    )
    _assert_parity(
        monkeypatch,
        lambda: load_bounded_native_yaml_documents(
            text, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE, max_nodes=10_000
        ),
    )


def test_typed_mode_parity(monkeypatch: pytest.MonkeyPatch) -> None:
    text = "1: 2026-11-17\nset: !!set {b, a}\ninf: .inf\n"
    res = _assert_parity(monkeypatch, lambda: load_frontmatter_yaml(text, typed=True))
    assert isinstance(res, dict)
    keys = list(res.keys())
    assert isinstance(keys[0], TypedText) and keys[0].origin == "int"
    assert isinstance(res["1"], TypedText) and res["1"].origin == "date"
    assert isinstance(res["set"], TypedList) and res["set"].origin == "set"

    docs = _assert_parity(
        monkeypatch,
        lambda: load_bounded_yaml_documents(
            text, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE, typed=True
        ),
    )
    assert docs == [res]


@pytest.mark.parametrize(
    "text",
    [
        "a: [1, 2\nb: 3\n",
        "a:\n  b: 1\n c: 2\n",
        "a: b: c\n",
        "a: !custom 1\n",
        "a: *undefined\n",
        'a: "\\q"\n',
        'a: "unclosed\nb: 1\n',
        "when: 2026-02-29\n",
        "when: 9999-12-31T23:59:59.9999999999Z\n",
        "x: 0x_\n",
        "x: -_\n",
        "x: ._\n",
        "x: \x07bell\n",
        "x: \x00nul\n",
    ],
)
def test_malformed_yaml_error_parity(monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    for loader in (
        lambda: load_frontmatter_yaml(text),
        lambda: load_bounded_yaml(text, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE),
        lambda: load_bounded_yaml_documents(text, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE),
        lambda: load_bounded_native_yaml_documents(
            text, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE, max_nodes=1_000
        ),
    ):
        c_res, p_res = _run_both_modes(monkeypatch, loader)
        assert c_res == p_res and c_res[0] is False


def test_dos_bounds_depth_nodes_and_expansion_parity(monkeypatch: pytest.MonkeyPatch) -> None:
    # Exact YAML_MAX_DEPTH boundaries (both empty inner container and inner scalar)
    for depth in (YAML_MAX_DEPTH - 2, YAML_MAX_DEPTH - 1, YAML_MAX_DEPTH):
        for inner in ("", "a"):
            text = "x: " + "[" * depth + inner + "]" * depth + "\n"
            _assert_parity(monkeypatch, lambda t=text: load_frontmatter_yaml(t))
            _assert_parity(
                monkeypatch,
                lambda t=text: load_bounded_native_yaml_documents(
                    t, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE, max_nodes=1_000
                ),
            )

    # Exact max_nodes boundary across single and multi-document streams
    stream_text = "[one, two]\n---\nthree\n"
    for limit in (0, 3, 4, 5):
        _assert_parity(
            monkeypatch,
            lambda lim=limit: load_bounded_yaml_documents(
                stream_text, max_expanded_size=10_000, max_nodes=lim
            ),
        )
        _assert_parity(
            monkeypatch,
            lambda lim=limit: load_bounded_native_yaml_documents(
                stream_text, max_expanded_size=10_000, max_nodes=lim
            ),
        )

    # Exact max_expanded_size boundary where built size > graph size (`1e15`) and
    # graph size > built size (`000000000000000000001`).
    for text in ("x: 1e15\n", "x: 000000000000000000001\n", "a: 1\n---\nb: 2\n"):
        for budget in (1, 5, 8, 12, 21, 22, 24, 25, 30):
            _assert_parity(
                monkeypatch,
                lambda t=text, b=budget: load_bounded_yaml_documents(t, max_expanded_size=b),
            )
            _assert_parity(
                monkeypatch,
                lambda t=text, b=budget: load_bounded_native_yaml_documents(
                    t, max_expanded_size=b, max_nodes=100
                ),
            )


def test_structured_pretty_yaml_pins_pure_emitter_determinism(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``structured/parser.py:_serialize_to_yaml`` must always construct ``YAML(pure=True)``."""

    seen_pure: list[bool] = []
    real_yaml = YAML

    def _recording_yaml(*args: Any, **kwargs: Any) -> Any:
        seen_pure.append(bool(kwargs.get("pure", False)))
        return real_yaml(*args, **kwargs)

    monkeypatch.setattr("ruamel.yaml.YAML", _recording_yaml)

    sample = {
        "title": "Deterministic YAML",
        "nested": [{"a": 1, "b": "line1\nline2", "c": None, "flag": True}],
        "unicode": "café",
    }
    rendered = structured_parser._serialize_to_yaml(sample)
    assert seen_pure == [True]
    assert "title: Deterministic YAML" in rendered
    assert "unicode: café" in rendered

    # Confirm emitted YAML parses back identically via pure ruamel.
    assert real_yaml(typ="safe", pure=True).load(rendered) == sample


def test_frontmatter_error_type_preserved_on_over_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    too_deep = "x: " + "[" * YAML_MAX_DEPTH + "a" + "]" * YAML_MAX_DEPTH + "\n"
    c_res, p_res = _run_both_modes(monkeypatch, lambda: load_frontmatter_yaml(too_deep))
    assert c_res == p_res
    assert c_res[0] is False
    exc_type, over_budget, message = c_res[1]  # type: ignore[misc]
    assert exc_type is FrontmatterError
    assert over_budget is True
    assert f"more than {YAML_MAX_DEPTH} levels" in message


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("|\n#x\n", ["#x\n"]),
        (">\n#x\n", ["#x\n"]),
        ("a: 1\n---\n|\n#x\n", [{"a": 1}, "#x\n"]),
        ("a: 1\n---\n>\n#x\n", [{"a": 1}, "#x\n"]),
        ("a: 1\n--- |\n#x\n", [{"a": 1}, "#x\n"]),
        ("a: 1\n---\n# c\n|\n#x\n", [{"a": 1}, "#x\n"]),
        ("a: 1\r---\r|\r#x\r", [{"a": 1}, "#x\n"]),
        ("a: 1\r---\r>\r#x\r", [{"a": 1}, "#x\n"]),
        ("a: 1\n---\n|-\n#x\n", [{"a": 1}, "#x"]),
        ("a: 1\n---\n>+\n#x\n\n", [{"a": 1}, "#x\n\n"]),
    ],
)
def test_multi_document_root_block_scalar_parity(
    monkeypatch: pytest.MonkeyPatch, text: str, expected: list[object]
) -> None:
    """Root block scalars starting with `#` must preserve content in doc 1 and doc 2+."""

    docs = _assert_parity(
        monkeypatch, lambda: load_bounded_yaml_documents(text, max_expanded_size=100_000)
    )
    assert docs == expected

    native = _assert_parity(
        monkeypatch,
        lambda: load_bounded_native_yaml_documents(
            text, max_expanded_size=100_000, max_nodes=10_000
        ),
    )
    assert native == expected

    if len(expected) == 1:
        assert _assert_parity(monkeypatch, lambda: load_frontmatter_yaml(text)) == expected[0]
        assert (
            _assert_parity(monkeypatch, lambda: load_bounded_yaml(text, max_expanded_size=100_000))
            == expected[0]
        )


@pytest.mark.parametrize(
    ("text", "budget", "expected"),
    [
        ("a: 1e15\na: 1\n", 15, {"a": 1}),
        ("a: [1e15, 1e15, 1e15]\na: 1\n", 30, {"a": 1}),
        ("a: 1e15\nb: {}\na: 1\n", 24, {"a": 1, "b": {}}),
        ("a: 1e15\nb: []\na: 1\n", 24, {"a": 1, "b": []}),
    ],
)
def test_keep_last_duplicate_overwritten_value_exceeding_built_budget_parity(
    monkeypatch: pytest.MonkeyPatch, text: str, budget: int, expected: dict[str, object]
) -> None:
    """``keep_last_duplicate=True`` must accept documents whose overwritten value overflows
    built budget while the raw graph fits *max_expanded_size*."""

    result = _assert_parity(
        monkeypatch,
        lambda: load_bounded_yaml(text, max_expanded_size=budget, keep_last_duplicate=True),
    )
    assert result == expected


@pytest.mark.parametrize(
    ("text", "budget"),
    [
        # Raw graph size is 12 (> 11): both modes refuse with over_budget=True.
        ("a: 1e15\na: 1\n", 11),
        # Raw graph size already exceeds budget before any duplicate key.
        ("a: 123456789012345\na: 1\n", 10),
        # No overriding duplicate key: built size overflows budget in both modes.
        ("a: 1e15\n", 15),
    ],
)
def test_keep_last_duplicate_still_refuses_true_budget_overflows(
    monkeypatch: pytest.MonkeyPatch, text: str, budget: int
) -> None:
    c_res, p_res = _run_both_modes(
        monkeypatch,
        lambda: load_bounded_yaml(text, max_expanded_size=budget, keep_last_duplicate=True),
    )
    assert c_res == p_res
    assert c_res[0] is False
    exc_type, over_budget, _message = c_res[1]  # type: ignore[misc]
    assert exc_type is BoundedYamlError
    assert over_budget is True


@pytest.mark.parametrize(
    ("text", "loader_name"),
    [
        ("a: 1234567890\nb: [1, 2\n", "bounded"),
        ("a: 1234567890\nb: [1, 2\n", "documents"),
        ("a: 1234567890\nb: [1, 2\n", "native"),
        ("a: 1234567890\n---\nb: 2\n", "bounded"),
        ("a: 1234567890\nb: *undef\n", "bounded"),
        ("a: 1234567890\nb: *undef\n", "documents"),
        ("a: 1234567890\nb: *undef\n", "native"),
        ("a: 1234567890\nb: !custom 1\n", "native"),
    ],
)
def test_c_first_streaming_budget_short_circuits_before_trailing_errors(
    monkeypatch: pytest.MonkeyPatch, text: str, loader_name: str
) -> None:
    """``c-first`` enforces expansion budgets incrementally while streaming, refusing
    already over-budget inputs with ``over_budget=True`` before scanning trailing parse
    errors, extra documents, undefined aliases, or unsupported tags."""

    def _run() -> object:
        if loader_name == "bounded":
            return load_bounded_yaml(text, max_expanded_size=5)
        if loader_name == "documents":
            return load_bounded_yaml_documents(text, max_expanded_size=5)
        return load_bounded_native_yaml_documents(text, max_expanded_size=5, max_nodes=100)

    c_res, p_res = _run_both_modes(monkeypatch, _run)
    assert c_res[0] is False and p_res[0] is False
    c_type, c_over_budget, _ = c_res[1]  # type: ignore[misc]
    p_type, p_over_budget, _ = p_res[1]  # type: ignore[misc]
    assert c_type is BoundedYamlError and c_over_budget is True
    assert p_type is BoundedYamlError and p_over_budget is False


def _strip_verbose_whitespace(pattern: str) -> str:
    """Strip unescaped ``re.VERBOSE`` whitespace outside ``[...]`` character classes."""

    out: list[str] = []
    in_class = False
    escaped = False
    for ch in pattern:
        if escaped:
            out.append(ch)
            escaped = False
        elif ch == "\\":
            out.append(ch)
            escaped = True
        elif in_class:
            if ch == "]":
                in_class = False
            out.append(ch)
        elif ch == "[":
            in_class = True
            out.append(ch)
        elif ch in " \t\r\n":
            continue
        else:
            out.append(ch)
    return "".join(out)


def _literal_alternatives(pattern: str) -> set[str]:
    """Extract literal ``^(?:a|b|c)$`` alternatives from a normalized ruamel resolver regex."""

    assert pattern.startswith("^(?:") and pattern.endswith(")$"), pattern
    inner = pattern[4:-2]
    return {re.sub(r"\\(.)", r"\1", part) for part in inner.split("|")}


def test_yaml_12_resolver_patterns_match_ruamel_implicit_resolvers() -> None:
    """Pin ``frontmatter_yaml``'s YAML 1.2 scalar tables and regexes against
    ``ruamel.yaml.resolver.implicit_resolvers`` for ``(1, 2)`` so any future ``ruamel.yaml``
    upgrade that changes implicit resolution fails loudly."""

    resolvers_12: dict[str, tuple[re.Pattern[str], list[str]]] = {}
    for versions, tag, regexp, first in ruamel_resolver.implicit_resolvers:
        if (1, 2) in versions:
            assert isinstance(regexp, re.Pattern), f"expected compiled Pattern for {tag}"
            assert tag not in resolvers_12, f"duplicate (1, 2) implicit resolver for {tag}"
            assert regexp.flags & ~(re.UNICODE | re.VERBOSE) == 0, (
                f"unexpected regex flags {regexp.flags!r} on {tag}"
            )
            resolvers_12[tag] = (regexp, list(first))

    tag_prefix = "tag:yaml.org,2002:"
    assert set(resolvers_12) == {
        tag_prefix + name
        for name in ("bool", "float", "int", "merge", "null", "timestamp", "value", "yaml")
    }

    def _anchored_pattern(tag_name: str) -> str:
        raw = _strip_verbose_whitespace(resolvers_12[tag_prefix + tag_name][0].pattern)
        assert raw.startswith("^") and raw.endswith("$"), raw
        return r"\A" + raw[1:-1] + r"\Z"

    assert frontmatter_yaml._RUAMEL_INT_12.pattern == _anchored_pattern("int")
    assert frontmatter_yaml._RUAMEL_FLOAT_12.pattern == _anchored_pattern("float")
    assert frontmatter_yaml._RUAMEL_TIMESTAMP_12.pattern == _anchored_pattern("timestamp")

    numeric_first = frozenset().union(
        *(resolvers_12[tag_prefix + name][1] for name in ("int", "float", "timestamp"))
    )
    assert numeric_first == frontmatter_yaml._NUMERIC_FIRST

    bool_literals = _literal_alternatives(
        _strip_verbose_whitespace(resolvers_12[tag_prefix + "bool"][0].pattern)
    )
    null_literals = _literal_alternatives(
        _strip_verbose_whitespace(resolvers_12[tag_prefix + "null"][0].pattern)
    )
    expected_plain: dict[str, object] = {
        **{lit: (lit.lower() == "true") for lit in bool_literals},
        **dict.fromkeys(null_literals, None),
    }
    assert expected_plain == frontmatter_yaml._PLAIN_LITERALS

    fallback_literals = frozenset().union(
        *(
            _literal_alternatives(
                _strip_verbose_whitespace(resolvers_12[tag_prefix + name][0].pattern)
            )
            for name in ("merge", "value", "yaml")
        )
    )
    assert fallback_literals == frontmatter_yaml._FALLBACK_PLAIN_SCALARS


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("[?:]", [{":": None}]),
        ("[?::a]", [{"::a": None}]),
        ("[?,:x]", [{"null": None}, ":x"]),
        ("[?:,a]", [{":": None}, "a"]),
        ("a: [?,:x]\n", {"a": [{"null": None}, ":x"]}),
    ],
)
def test_flow_sequence_empty_plain_mapping_key_value_parity(
    monkeypatch: pytest.MonkeyPatch, text: str, expected: object
) -> None:
    """LibYAML's flow-sequence ``?`` bug emits an empty plain key while swallowing ``]``,
    ``,``, or ``:``; falling back on empty plain mapping keys preserves exact parity."""

    assert _assert_parity(monkeypatch, lambda: load_frontmatter_yaml(text)) == expected
    assert (
        _assert_parity(
            monkeypatch,
            lambda: load_bounded_yaml(
                text, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE, keep_last_duplicate=False
            ),
        )
        == expected
    )
    assert (
        _assert_parity(
            monkeypatch,
            lambda: load_bounded_yaml(
                text, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE, keep_last_duplicate=True
            ),
        )
        == expected
    )
    assert _assert_parity(
        monkeypatch,
        lambda: load_bounded_yaml_documents(text, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE),
    ) == [expected]
    _assert_parity(
        monkeypatch,
        lambda: load_bounded_native_yaml_documents(
            text, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE, max_nodes=1_000
        ),
    )


@pytest.mark.parametrize(
    "text",
    [
        "[?]]",
        "[? #c\n]]",
        "a: [?]]\n",
        "{a: [?]]}",
        "[?,,]",
        "[?,,a]",
        "[?,: ]",
    ],
)
def test_flow_sequence_empty_plain_mapping_key_invalid_yaml_parity(
    monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    """Malformed flow-sequence ``?`` inputs that libyaml accepts by swallowing a delimiter
    must be rejected identically in ``c-first`` and ``pure`` across all four loaders."""

    for loader in (
        lambda: load_frontmatter_yaml(text),
        lambda: load_bounded_yaml(
            text, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE, keep_last_duplicate=False
        ),
        lambda: load_bounded_yaml(
            text, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE, keep_last_duplicate=True
        ),
        lambda: load_bounded_yaml_documents(text, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE),
        lambda: load_bounded_native_yaml_documents(
            text, max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE, max_nodes=1_000
        ),
    ):
        c_res, p_res = _run_both_modes(monkeypatch, loader)
        assert c_res == p_res and c_res[0] is False


def test_empty_quoted_mapping_keys_stay_on_c_fast_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Quoted empty keys (``""`` / ``''``) are unaffected by the plain-key fallback."""

    monkeypatch.delenv(PURE_YAML_ENV, raising=False)

    def _forbid(*_args: object, **_kwargs: object) -> Any:
        raise AssertionError("pure ruamel fallback ran unexpectedly on empty quoted key")

    monkeypatch.setattr(frontmatter_yaml, "_new_yaml", _forbid)
    monkeypatch.setattr(frontmatter_yaml, "YAML", _forbid)

    assert load_frontmatter_yaml('{"": 1}\n') == {"": 1}
    assert load_frontmatter_yaml("{'': 2}\n") == {"": 2}


@pytest.mark.parametrize(
    "text",
    [
        "a: " + "9" * 1_000 + "\n",
        "a: 1." + "0" * 1_000 + "1\n",
        "a: 0" + "7" * 1_000 + "x\n",
        "9" * 1_000 + ": 1\n",
    ],
)
def test_c_fast_checks_raw_cost_before_resolving_over_budget_plain_scalars(
    monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    """Over-budget plain scalars must refuse on raw-graph budget before running
    ``_resolve_plain_scalar_12`` or falling back to pure ``ruamel.yaml``."""

    monkeypatch.delenv(PURE_YAML_ENV, raising=False)
    real_resolve = frontmatter_yaml._resolve_plain_scalar_12
    resolved_scalars: list[str] = []

    def _recording_resolve(raw: str, *, native: bool) -> tuple[object, int]:
        resolved_scalars.append(raw)
        if len(raw) >= 1_000:
            raise AssertionError("resolve_plain ran on an already over-budget scalar")
        return real_resolve(raw, native=native)

    def _forbid_ruamel(*_args: object, **_kwargs: object) -> Any:
        raise AssertionError("pure ruamel fallback ran on an already over-budget scalar")

    monkeypatch.setattr(frontmatter_yaml, "_resolve_plain_scalar_12", _recording_resolve)
    monkeypatch.setattr(frontmatter_yaml, "_new_yaml", _forbid_ruamel)
    monkeypatch.setattr(frontmatter_yaml, "YAML", _forbid_ruamel)

    for loader in (
        lambda: load_bounded_yaml(text, max_expanded_size=100, keep_last_duplicate=False),
        lambda: load_bounded_yaml(text, max_expanded_size=100, keep_last_duplicate=True),
        lambda: load_bounded_yaml_documents(text, max_expanded_size=100),
        lambda: load_bounded_native_yaml_documents(text, max_expanded_size=100, max_nodes=1_000),
    ):
        with pytest.raises(BoundedYamlError) as refused:
            loader()
        assert refused.value.over_budget is True

    assert all(len(raw) < 1_000 for raw in resolved_scalars)


def test_raw_cost_precheck_preserves_json_safe_built_shrink_after_built_growth(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """In JSON-safe mode, raw-graph budget is compared against ``doc_budget`` rather than
    ``remaining``, so a scalar whose built cost shrinks (``0000000000000001``) still fits
    after an earlier scalar whose built cost grew (``1e15``)."""

    text = "a: 1e15\nb: 0000000000000001\n"
    result = _assert_parity(
        monkeypatch,
        lambda: load_bounded_yaml(text, max_expanded_size=30, keep_last_duplicate=False),
    )
    assert result == {"a": 1e15, "b": 1}


def test_needs_pure_parser_skips_block_scalar_space_scan_without_block_indicators(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Space-only lines without ``|`` or ``>`` must skip ``_block_scalar_before_space_line``."""

    def _forbid_scan(_text: str) -> bool:
        raise AssertionError("_block_scalar_before_space_line ran without | or >")

    with monkeypatch.context() as patched:
        patched.setattr(frontmatter_yaml, "_block_scalar_before_space_line", _forbid_scan)
        assert frontmatter_yaml._needs_pure_parser("a: 1\n \n  \nb: 2\n \r\n") is False
        assert frontmatter_yaml._needs_pure_parser(" \n" * 1_000) is False

    # Actual block scalar headers followed by space-only lines still trigger pure ruamel.
    for sample in (
        "a: |\n \n  x\n",
        "a: >-\n  \r\n   x\r\n",
        "a: |2  # note\n \n  x\n",
        "a: |\r \r  x\r",
    ):
        assert frontmatter_yaml._needs_pure_parser(sample) is True

    # Non-header | or > alongside space-only lines stays eligible for CParser.
    assert frontmatter_yaml._needs_pure_parser("a: '|'\n \n  \n") is False
    assert frontmatter_yaml._needs_pure_parser("a: '>'\n \n  \n") is False
