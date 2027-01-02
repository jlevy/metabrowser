"""Tests for the structured (JSON/YAML) plugin's parser + handler.

Covers:
- Parse + YAML re-serialization round-trip for small JSON / YAML
  fixtures.
- Cache key correctness: invalidates when mtime_hash changes.
- Parse-error reporting: malformed input gets a parse_error string,
  parsed=None, no 5xx.
- Size-limit truncation: files past STRUCTURED_PARSE_MAX_BYTES report
  truncated=True with parsed=None.
- node_count / max_depth shape.
"""

from __future__ import annotations

import gzip
import json
import subprocess
from pathlib import Path

import pytest

import metabrowser.builtin_plugins.structured.parser as parser_mod
from metabrowser.builtin_plugins.structured.parser import (
    _count_nodes_and_depth,
    parse_structured_bytes,
)
from metabrowser.gz_io import ArtifactPath
from metabrowser.source import read_artifact_window
from tests.required_tools import require_node

REPO_ROOT = Path(__file__).resolve().parent.parent
PARSED_WARMUP_JS = Path(__file__).resolve().parent / "dom" / "structured-parsed-warmup-behavior.js"


def test_parse_small_json(tmp_path: Path) -> None:
    f = tmp_path / "a.json"
    f.write_text('{"a": 1, "b": [true, false, null]}')
    payload = parse_structured_bytes(f.read_bytes(), ".json")
    assert payload.parse_error is None
    assert payload.truncated is False
    assert payload.parsed == {"a": 1, "b": [True, False, None]}
    assert payload.serialized is False
    assert payload.pretty_yaml == ""
    assert payload.node_count > 0
    # Root + 2 children + 3 list items = 6 nodes.
    assert payload.node_count == 6
    serialized = parser_mod.serialize_structured_payload(payload)
    assert serialized.serialized is True
    assert serialized.pretty_yaml.strip() != ""
    # YAML output preserves insertion order and uses key: value form.
    assert "a:" in serialized.pretty_yaml


def test_parse_root_json_null_as_valid_data(tmp_path: Path) -> None:
    f = tmp_path / "null.json"
    f.write_text("null")

    payload = parse_structured_bytes(f.read_bytes(), ".json")

    assert payload.parsed is None
    assert payload.parse_error is None
    assert payload.truncated is False
    assert payload.serialized is False
    assert payload.pretty_yaml == ""
    assert payload.node_count == 1
    assert parser_mod.serialize_structured_payload(payload).pretty_yaml.strip().startswith("null")


def test_parse_jsonc_with_comments_and_trailing_commas(tmp_path: Path) -> None:
    # tsconfig.json et al. are JSONC: // + /* */ comments and trailing
    # commas. Strict json.loads rejects these; the parser falls back to
    # json5 so the tree view still renders.
    f = tmp_path / "tsconfig.json"
    f.write_text(
        """{
          // line comment
          "compilerOptions": {
            "strict": true, /* block comment */
            "paths": {
              "@/*": ["./src/*"],
            },
          },
        }"""
    )
    payload = parse_structured_bytes(f.read_bytes(), ".json")
    assert payload.parse_error is None
    assert payload.parsed == {"compilerOptions": {"strict": True, "paths": {"@/*": ["./src/*"]}}}


def test_parse_small_yaml(tmp_path: Path) -> None:
    f = tmp_path / "a.yaml"
    f.write_text("a: 1\nb:\n  - true\n  - false\n  - null\n")
    payload = parse_structured_bytes(f.read_bytes(), ".yaml")
    assert payload.parse_error is None
    assert payload.parsed == {"a": 1, "b": [True, False, None]}


def test_parse_multi_document_yaml_with_trailing_empty_doc(tmp_path: Path) -> None:
    # Generated KB files concatenate YAML documents with `---` and often end
    # with a trailing `---` + comment (an empty document). The single-doc
    # loader raised ComposerError on these, dropping the tree view to plain
    # text. A real document followed by an empty one renders as the document.
    f = tmp_path / "kb.yaml"
    f.write_text("---\nretrieval_kb:\n  count: 3\n---\n# trailing comment only\n")
    payload = parse_structured_bytes(f.read_bytes(), ".yaml")
    assert payload.parse_error is None
    assert payload.parsed == {"retrieval_kb": {"count": 3}}


def test_parse_multi_document_yaml_multiple_real_docs(tmp_path: Path) -> None:
    # A genuine multi-document stream (e.g. k8s manifests) renders as a list.
    f = tmp_path / "multi.yaml"
    f.write_text("a: 1\n---\nb: 2\n---\nc: 3\n")
    payload = parse_structured_bytes(f.read_bytes(), ".yaml")
    assert payload.parse_error is None
    assert payload.parsed == [{"a": 1}, {"b": 2}, {"c": 3}]


def test_parse_error_malformed_yaml(tmp_path: Path) -> None:
    f = tmp_path / "bad.yaml"
    f.write_text("a: 1\n  b: 2\nfoo: [unclosed\n")
    payload = parse_structured_bytes(f.read_bytes(), ".yaml")
    assert payload.parse_error is not None
    assert payload.parsed is None
    assert payload.truncated is False


def test_parse_error_malformed_json(tmp_path: Path) -> None:
    f = tmp_path / "bad.json"
    f.write_text('{"a": 1, "b":}')
    payload = parse_structured_bytes(f.read_bytes(), ".json")
    assert payload.parse_error is not None
    assert payload.parsed is None


def test_parse_structured_bytes_json_malformed_and_truncated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = parse_structured_bytes(b'{"name": "pin", "count": 2}', ".json")
    assert payload.parse_error is None
    assert payload.truncated is False
    assert payload.parsed == {"name": "pin", "count": 2}

    bad = parse_structured_bytes(b'{"a": 1, "b":}', ".json")
    assert bad.parse_error is not None
    assert bad.parsed is None
    assert bad.truncated is False

    monkeypatch.setattr(parser_mod, "STRUCTURED_PARSE_MAX_BYTES", 8)
    huge = parse_structured_bytes(b'{"x": "' + b"y" * 32 + b'"}', ".json")
    assert huge.truncated is True
    assert huge.parsed is None
    assert huge.parse_error is None


def test_truncated_for_oversize(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(parser_mod, "STRUCTURED_PARSE_MAX_BYTES", 16)
    f = tmp_path / "big.json"
    f.write_text(json.dumps({"x": "y" * 1024}))
    payload = parse_structured_bytes(f.read_bytes(), ".json")
    assert payload.truncated is True
    assert payload.parsed is None
    assert payload.parse_error is None


def test_truncated_gzip_does_not_trust_forged_isize(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A forged gzip trailer cannot widen the bounded read the handler makes.

    The handler asks the content reader for at most the parse cap, and the read
    stops there whatever the trailer claims. ``has_more`` is what tells it the
    content did not fit, so the Tree view falls back to Source.
    """

    monkeypatch.setattr(parser_mod, "STRUCTURED_PARSE_MAX_BYTES", 64)
    encoded = bytearray(gzip.compress(json.dumps({"value": "x" * 256}).encode()))
    encoded[-4:] = (1).to_bytes(4, "little")
    source = tmp_path / "forged.json.gz"
    source.write_bytes(encoded)

    window = read_artifact_window(ArtifactPath(source), 0, 64)

    assert len(window.data) == 64
    assert window.has_more is True
    assert parser_mod.truncated_payload().truncated is True


def test_payload_cache_is_keyed_on_the_content_fingerprint(tmp_path: Path) -> None:
    """A new fingerprint misses; the old one still answers with what it stored.

    Deciding when a fingerprint changes is the source's job -- an mtime hash
    under an attached folder, a blob object id on a pin -- so this cache only
    has to honor the key it is given.
    """

    f = tmp_path / "a.json"
    f.write_text('{"v": 1}')
    parser_mod.remember_structured_payload(
        "a.json", ".json", "h1", parse_structured_bytes(f.read_bytes(), ".json")
    )
    assert parser_mod.lookup_structured_payload("a.json", ".json", "h2") is None

    f.write_text('{"v": 2}')
    parser_mod.remember_structured_payload(
        "a.json", ".json", "h2", parse_structured_bytes(f.read_bytes(), ".json")
    )

    stale = parser_mod.lookup_structured_payload("a.json", ".json", "h1")
    fresh = parser_mod.lookup_structured_payload("a.json", ".json", "h2")
    assert stale is not None and stale.parsed == {"v": 1}
    assert fresh is not None and fresh.parsed == {"v": 2}


def test_node_count_and_depth_primitive() -> None:
    n, d = _count_nodes_and_depth("hello")
    assert n == 1
    assert d == 0


def test_node_count_and_depth_nested() -> None:
    # {a: [{b: 1}]} = 1 (root dict) + 1 (list) + 1 (inner dict) + 1 (leaf) = 4
    n, d = _count_nodes_and_depth({"a": [{"b": 1}]})
    assert n == 4
    # depths: root=0, list=1, inner dict=2, leaf=3
    assert d == 3


def test_empty_containers() -> None:
    n, d = _count_nodes_and_depth({})
    assert n == 1
    assert d == 0
    n2, d2 = _count_nodes_and_depth([])
    assert n2 == 1
    assert d2 == 0


def test_yaml_serialization_collapses_blank_lines(tmp_path: Path) -> None:
    """Multi-blank-line YAML output collapses to a single blank between
    blocks (matches the YamlViewer reference post-processing)."""
    f = tmp_path / "a.json"
    # Crafted to potentially produce blank padding in the YAML output.
    f.write_text(json.dumps({"a": {"sub": 1}, "b": {"sub2": 2}, "c": {"sub3": 3}}))
    payload = parse_structured_bytes(f.read_bytes(), ".json", serialize=True)
    assert payload.pretty_yaml.strip() != ""
    assert "\n\n\n" not in payload.pretty_yaml


@pytest.mark.parametrize("serialize", [False, True])
def test_yaml_stream_shares_expansion_budget_before_count_or_serialization(
    monkeypatch: pytest.MonkeyPatch, serialize: bool
) -> None:
    from metabrowser import frontmatter_yaml

    # Each small document fits with both rows expanded. Together they exceed the
    # configured budget even though their two sets of anchors are independent.
    monkeypatch.setattr(frontmatter_yaml, "FRONTMATTER_MAX_EXPANDED_SIZE", 80)
    document = b"- &person {name: Alexandria, role: editor}\n- *person\n"
    data = document + b"---\n" + document
    single = parse_structured_bytes(document, ".yml", serialize=serialize)
    assert single.parse_error is None
    assert single.parsed == [{"name": "Alexandria", "role": "editor"}] * 2
    refused = parse_structured_bytes(data, ".yml", serialize=serialize)
    assert refused.parse_error and "larger than 80" in refused.parse_error
    assert refused.node_count == 0
    assert refused.parsed is None and refused.pretty_yaml == ""


def test_yaml_stream_shares_the_composition_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    from metabrowser.builtin_plugins.structured import parser

    monkeypatch.setattr(parser, "STRUCTURED_NATIVE_YAML_MAX_NODES", 4)
    data = b"[one, two]\n---\nthree\n"
    assert parse_structured_bytes(data, ".yaml").parsed == [["one", "two"], "three"]
    refused = parse_structured_bytes(data + b"---\nfour\n", ".yaml")
    assert refused.parse_error and "more than 4 values" in refused.parse_error


def test_count_nodes_and_depth_handles_deep_tree_iteratively() -> None:
    deep: object = 0
    for _ in range(3_000):
        deep = [deep]
    node_count, max_depth = _count_nodes_and_depth(deep)
    assert node_count == 3_001
    assert max_depth == 3_000


def test_parse_rejects_deeply_nested_json_and_jsonc_without_recursion_error() -> None:
    for depth in (parser_mod.STRUCTURED_MAX_DEPTH + 2, 3_000):
        strict = ("[" * depth + "]" * depth).encode("utf-8")
        payload = parse_structured_bytes(strict, ".json")
        assert payload.parsed is None
        assert payload.parse_error is not None
        assert payload.depth_exceeded is True
        assert payload.node_count == 0

    jsonc = ("// comment\n" + "[" * 100 + "]" * 100).encode("utf-8")
    payload = parse_structured_bytes(jsonc, ".json")
    assert payload.parsed is None
    assert payload.parse_error is not None
    assert payload.depth_exceeded is True


def test_parse_bounds_jsonc_fallback_to_jsonc_max_bytes() -> None:
    from metabrowser.diff.structured_projection import JSONC_MAX_BYTES

    oversized_jsonc = b"// comment\n" + json.dumps({"pad": "x" * JSONC_MAX_BYTES}).encode("utf-8")
    assert len(oversized_jsonc) > JSONC_MAX_BYTES
    refused = parse_structured_bytes(oversized_jsonc, ".json")
    assert refused.parsed is None
    assert refused.parse_error is not None
    assert "JSONC input exceeds" in refused.parse_error

    # Strict JSON larger than JSONC_MAX_BYTES remains unaffected.
    large_strict = json.dumps({"pad": "x" * (JSONC_MAX_BYTES + 256)}).encode("utf-8")
    ok = parse_structured_bytes(large_strict, ".json")
    assert ok.parse_error is None
    assert ok.parsed == {"pad": "x" * (JSONC_MAX_BYTES + 256)}


def test_parse_enforces_json_node_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(parser_mod, "STRUCTURED_JSON_MAX_NODES", 5)
    ok = parse_structured_bytes(b"[1, 2, 3, 4]", ".json")
    assert ok.parse_error is None
    assert ok.node_count == 5

    refused = parse_structured_bytes(b"[1, 2, 3, 4, 5]", ".json")
    assert refused.parsed is None
    assert refused.parse_error is not None
    assert "more than 5 values" in refused.parse_error


def test_yaml_alias_bomb_is_refused_within_bounds() -> None:
    # Seven levels of nine aliases (~4.78 million expanded scalars in ~300 bytes).
    bomb = (
        b"a: &a [x, x, x, x, x, x, x, x, x]\n"
        b"b: &b [*a, *a, *a, *a, *a, *a, *a, *a, *a]\n"
        b"c: &c [*b, *b, *b, *b, *b, *b, *b, *b, *b]\n"
        b"d: &d [*c, *c, *c, *c, *c, *c, *c, *c, *c]\n"
        b"e: &e [*d, *d, *d, *d, *d, *d, *d, *d, *d]\n"
        b"f: &f [*e, *e, *e, *e, *e, *e, *e, *e, *e]\n"
        b"g: [*f, *f, *f, *f, *f, *f, *f, *f, *f]\n"
    )
    payload = parse_structured_bytes(bomb, ".yaml")
    assert payload.parsed is None
    assert payload.pretty_yaml == ""
    assert payload.node_count == 0
    assert payload.parse_error is not None
    assert "without its aliases" in payload.parse_error


def test_parsed_endpoint_serializes_yaml_dates_binary_sets_and_non_finite_floats(
    tmp_path: Path,
) -> None:
    from datetime import date, datetime

    from starlette.applications import Starlette
    from starlette.testclient import TestClient

    from metabrowser import paths_safe
    from metabrowser.plugin_loader.discovery import _try_load_plugin
    from metabrowser.plugin_loader.static_assets import build_plugin_routes

    structured_dir = (
        Path(__file__).resolve().parents[1]
        / "src"
        / "metabrowser"
        / "builtin_plugins"
        / "structured"
    )
    paths_safe._set_root_dir(tmp_path)
    parser_mod._PAYLOAD_CACHE.clear()
    (tmp_path / "exotic.yaml").write_text(
        "day: 2024-01-02\n"
        "at: 2024-01-02T03:04:05Z\n"
        "bin: !!binary aGVsbG8=\n"
        "tags: !!set\n"
        "  ? beta\n"
        "  ? alpha\n"
        "pos_inf: .inf\n"
        "neg_inf: -.inf\n"
        "not_num: .nan\n"
        "1: intkey\n"
        "2024-01-02: datekey\n"
        "[1, 2]: seqkey\n",
        encoding="utf-8",
    )
    plugin = _try_load_plugin(structured_dir, source="builtin:test")
    assert plugin is not None and not isinstance(plugin, str), plugin
    with TestClient(Starlette(routes=build_plugin_routes([plugin]))) as client:
        resp = client.get("/api/plugin/structured/parsed", params={"path": "exotic.yaml"})
        yaml_resp = client.get(
            "/api/plugin/structured/parsed",
            params={"path": "exotic.yaml", "projection": "yaml"},
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["parse_error"] is None
    assert body["truncated"] is False
    assert "pretty_yaml" not in body
    assert body["yaml_available"] is True
    assert yaml_resp.status_code == 200, yaml_resp.text
    yaml_body = yaml_resp.json()
    assert yaml_body["type"] == "structured_yaml"
    assert yaml_body["yaml_truncated"] is False
    assert yaml_body["pretty_yaml"].strip() != ""
    assert body["parsed"] == {
        "day": "2024-01-02",
        "at": "2024-01-02T03:04:05+00:00",
        "bin": "aGVsbG8=",
        "tags": ["alpha", "beta"],
        "pos_inf": ".inf",
        "neg_inf": "-.inf",
        "not_num": ".nan",
        "1": "intkey",
        "2024-01-02": "datekey",
        "[1, 2]": "seqkey",
    }
    # The cached payload keeps native Python types for RecordListSource.
    import asyncio

    from metabrowser.builtin_plugins.structured.nodes_route import structured_ref_scope
    from metabrowser.plugin_api import resolve_content

    ref = asyncio.run(resolve_content("exotic.yaml"))
    assert ref is not None
    cached = parser_mod.lookup_structured_payload(
        "exotic.yaml", ".yaml", body["mtime_hash"], scope=structured_ref_scope(ref)
    )
    assert cached is not None
    assert isinstance(cached.parsed["day"], date)
    assert isinstance(cached.parsed["at"], datetime)
    assert cached.parsed["bin"] == b"hello"
    assert cached.parsed["tags"] == {"alpha", "beta"}


def test_structured_table_mount_t2_parsed_prefetch_and_invalidation() -> None:
    """Mounting `table` warms `/parsed` into the bounded LRU cache consumed by `tree`."""
    require_node()
    result = subprocess.run(
        ["node", str(PARSED_WARMUP_JS), str(REPO_ROOT)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, (
        f"structured parsed warmup failed:\nstdout: {result.stdout!r}\nstderr: {result.stderr!r}"
    )
    assert "structured parsed warmup OK" in result.stdout


def test_structured_table_lifecycle_and_prototype_safe_table_model() -> None:
    """Verify async mount race safety, navigation-fragment sync, and prototype-safe columns."""
    require_node()
    script = Path(__file__).resolve().parent / "dom" / "structured-table-lifecycle-behavior.js"
    result = subprocess.run(
        ["node", str(script), str(REPO_ROOT)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, (
        f"structured table lifecycle failed:\nstdout: {result.stdout!r}\nstderr: {result.stderr!r}"
    )
    assert "structured table lifecycle OK" in result.stdout


def test_structured_excerpt_root_array_subtable_and_open_record_table_forwarding() -> None:
    """Root record-table arrays render .structured-subtable and forward Open as table options."""
    require_node()
    script = Path(__file__).resolve().parent / "dom" / "structured-excerpt-root-array-behavior.js"
    result = subprocess.run(
        ["node", str(script), str(REPO_ROOT)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, (
        f"structured excerpt root array failed:\nstdout: {result.stdout!r}\nstderr: {result.stderr!r}"
    )
    assert "structured excerpt root array OK" in result.stdout


def test_jsonc_limit_error_utf8_bom_and_strict_json_syntax_errors() -> None:
    from metabrowser.diff.structured_projection import JSONC_MAX_BYTES

    # Valid UTF-8 BOM strict JSON > JSONC_MAX_BYTES parses on the fast path.
    bom_large = b"\xef\xbb\xbf" + json.dumps({"pad": "x" * (JSONC_MAX_BYTES + 512)}).encode("utf-8")
    ok = parse_structured_bytes(bom_large, ".json")
    assert ok.parse_error is None
    assert ok.parsed == {"pad": "x" * (JSONC_MAX_BYTES + 512)}

    # Oversized JSONC reports the clean budget message without raw parser exception text.
    oversized_jsonc = b"// comment\n" + json.dumps({"pad": "x" * JSONC_MAX_BYTES}).encode("utf-8")
    refused = parse_structured_bytes(oversized_jsonc, ".json")
    assert refused.parsed is None
    assert refused.parse_error == (
        f"StructuredBudgetError: JSONC input exceeds {JSONC_MAX_BYTES:,} byte limit"
    )

    # Oversized strict JSON with a plain syntax error reports JSONDecodeError, not JSONC limit.
    bad_strict = b'{"a": 1, "b":' + b" " * (JSONC_MAX_BYTES + 64) + b"}"
    bad = parse_structured_bytes(bad_strict, ".json")
    assert bad.parsed is None
    assert bad.parse_error is not None
    assert bad.parse_error.startswith("JSONDecodeError:")


def test_json_safe_tree_key_collision_last_entry_wins() -> None:
    from metabrowser.builtin_plugins.structured.parser import json_safe_tree

    assert json_safe_tree({1: {"nested": "first"}, "1": "second"}) == {"1": "second"}
    assert json_safe_tree({1: "first", "1": {"nested": "second"}}) == {"1": {"nested": "second"}}


def test_yaml_alias_dag_with_huge_hex_int_and_pretty_yaml_node_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Oversized hex integer paired with an alias DAG is refused before constructor/serialization.
    huge_hex = "0x" + "f" * 4_000
    doc = (
        f"huge: {huge_hex}\n"
        "a: &a [x, x, x, x, x]\n"
        "b: &b [*a, *a, *a, *a, *a]\n"
        "c: [*b, *b, *b, *b, *b]\n"
    ).encode()
    refused = parse_structured_bytes(doc, ".yaml", serialize=True)
    assert refused.parsed is None
    assert refused.pretty_yaml == ""
    assert refused.parse_error is not None
    assert "decimal digit limit" in refused.parse_error

    # Trees above STRUCTURED_PRETTY_YAML_MAX_NODES skip canonical YAML while keeping parsed data.
    monkeypatch.setattr(parser_mod, "STRUCTURED_PRETTY_YAML_MAX_NODES", 4)
    large = parse_structured_bytes(b"[1, 2, 3, 4, 5]", ".json", serialize=True)
    assert large.parse_error is None
    assert large.parsed == [1, 2, 3, 4, 5]
    assert large.node_count == 6
    assert large.pretty_yaml == ""


def test_parsed_endpoint_runs_envelope_off_event_loop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import threading

    from starlette.applications import Starlette
    from starlette.testclient import TestClient

    from metabrowser import paths_safe
    from metabrowser.builtin_plugins import structured as structured_pkg
    from metabrowser.plugin_loader.discovery import _try_load_plugin
    from metabrowser.plugin_loader.static_assets import build_plugin_routes

    structured_dir = (
        Path(__file__).resolve().parents[1]
        / "src"
        / "metabrowser"
        / "builtin_plugins"
        / "structured"
    )
    paths_safe._set_root_dir(tmp_path)
    parser_mod._PAYLOAD_CACHE.clear()
    (tmp_path / "sample.json").write_text('{"k": [1, 2, 3]}', encoding="utf-8")

    seen_threads: list[int] = []
    handler_threads: list[int] = []
    orig_envelope = structured_pkg._envelope
    orig_handler = structured_pkg.parsed_handler

    def wrapped_envelope(**kwargs: object) -> object:
        seen_threads.append(threading.get_ident())
        return orig_envelope(**kwargs)  # type: ignore[arg-type]

    async def wrapped_handler(request: object) -> object:
        handler_threads.append(threading.get_ident())
        return await orig_handler(request)  # type: ignore[arg-type]

    monkeypatch.setattr(structured_pkg, "_envelope", wrapped_envelope)
    monkeypatch.setattr(structured_pkg, "parsed_handler", wrapped_handler)

    plugin = _try_load_plugin(structured_dir, source="builtin:test")
    assert plugin is not None and not isinstance(plugin, str), plugin
    with TestClient(Starlette(routes=build_plugin_routes([plugin]))) as client:
        resp = client.get("/api/plugin/structured/parsed", params={"path": "sample.json"})
    assert resp.status_code == 200
    assert resp.json()["parsed"] == {"k": [1, 2, 3]}
    assert seen_threads and handler_threads
    assert seen_threads[0] != handler_threads[0]


def test_count_nodes_and_depth_handles_subclasses_and_containers() -> None:
    from collections import OrderedDict

    od = OrderedDict([("a", (1, 2)), ("b", frozenset({3, 4}))])
    assert _count_nodes_and_depth(od) == (7, 2)


def test_default_parsed_endpoint_never_serializes_yaml(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Default ``GET /api/plugin/structured/parsed`` must never invoke YAML emission."""
    from starlette.applications import Starlette
    from starlette.testclient import TestClient

    from metabrowser import paths_safe
    from metabrowser.plugin_loader.discovery import _try_load_plugin
    from metabrowser.plugin_loader.static_assets import build_plugin_routes

    structured_dir = (
        Path(__file__).resolve().parents[1]
        / "src"
        / "metabrowser"
        / "builtin_plugins"
        / "structured"
    )
    paths_safe._set_root_dir(tmp_path)
    parser_mod._PAYLOAD_CACHE.clear()
    (tmp_path / "sample.json").write_text('{"a": 1, "items": [1, 2, 3]}', encoding="utf-8")

    def _forbid(*_args: object, **_kwargs: object) -> str:
        raise AssertionError("default /api/plugin/structured/parsed must not serialize YAML")

    monkeypatch.setattr(parser_mod, "_serialize_to_yaml", _forbid)
    monkeypatch.setattr(parser_mod, "_pretty_yaml", _forbid)

    plugin = _try_load_plugin(structured_dir, source="builtin:test")
    assert plugin is not None and not isinstance(plugin, str), plugin
    with TestClient(Starlette(routes=build_plugin_routes([plugin]))) as client:
        resp = client.get("/api/plugin/structured/parsed", params={"path": "sample.json"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "pretty_yaml" not in body
    assert body["yaml_available"] is True
    assert body["parsed"] == {"a": 1, "items": [1, 2, 3]}


def test_yaml_projection_reuses_cached_parse_supports_304_mtime_hash_and_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``?projection=yaml`` reuses the cached parse, keeps ETags deterministic, and enforces budget."""
    from starlette.applications import Starlette
    from starlette.testclient import TestClient

    from metabrowser import paths_safe
    from metabrowser.builtin_plugins import structured as structured_pkg
    from metabrowser.plugin_loader.discovery import _try_load_plugin
    from metabrowser.plugin_loader.static_assets import build_plugin_routes

    structured_dir = (
        Path(__file__).resolve().parents[1]
        / "src"
        / "metabrowser"
        / "builtin_plugins"
        / "structured"
    )
    paths_safe._set_root_dir(tmp_path)
    parser_mod._PAYLOAD_CACHE.clear()
    (tmp_path / "sample.json").write_text('{"a": 1, "b": [2, 3]}\n', encoding="utf-8")
    (tmp_path / "bad.json").write_text("{not valid", encoding="utf-8")
    (tmp_path / "note.md").write_text("# doc\n", encoding="utf-8")

    parse_calls = 0
    yaml_calls = 0
    real_parse = structured_pkg._parse
    real_serialize = parser_mod._serialize_to_yaml

    async def counted_parse(*args: object, **kwargs: object) -> object:
        nonlocal parse_calls
        parse_calls += 1
        return await real_parse(*args, **kwargs)  # type: ignore[arg-type]

    def counted_serialize(value: object) -> str:
        nonlocal yaml_calls
        yaml_calls += 1
        return real_serialize(value)

    monkeypatch.setattr(structured_pkg, "_parse", counted_parse)
    monkeypatch.setattr(parser_mod, "_serialize_to_yaml", counted_serialize)

    plugin = _try_load_plugin(structured_dir, source="builtin:test")
    assert plugin is not None and not isinstance(plugin, str), plugin
    with TestClient(Starlette(routes=build_plugin_routes([plugin]))) as client:
        # 1. Default /parsed parses once and performs 0 YAML serializations.
        parsed_resp = client.get("/api/plugin/structured/parsed", params={"path": "sample.json"})
        assert parsed_resp.status_code == 200
        parsed_body = parsed_resp.json()
        parsed_etag = parsed_resp.headers["etag"]
        assert "pretty_yaml" not in parsed_body
        assert parsed_body["yaml_available"] is True
        assert (parse_calls, yaml_calls) == (1, 0)

        # 2. First ?projection=yaml reuses the cached parse (no second read/parse) and dumps once.
        yaml_resp = client.get(
            "/api/plugin/structured/parsed",
            params={
                "path": "sample.json",
                "projection": "yaml",
                "mtime_hash": parsed_body["mtime_hash"],
            },
        )
        assert yaml_resp.status_code == 200
        yaml_body = yaml_resp.json()
        yaml_etag = yaml_resp.headers["etag"]
        assert yaml_etag != parsed_etag
        assert "parsed" not in yaml_body
        assert yaml_body["type"] == "structured_yaml"
        assert yaml_body["pretty_yaml"] == "a: 1\nb:\n  - 2\n  - 3\n"
        assert yaml_body["yaml_truncated"] is False
        assert (parse_calls, yaml_calls) == (1, 1)

        # 3. Repeat ?projection=yaml hits the serialized cache (0 parses, 0 extra dumps).
        yaml_repeat = client.get(
            "/api/plugin/structured/parsed",
            params={"path": "sample.json", "projection": "yaml"},
        )
        assert yaml_repeat.status_code == 200
        assert yaml_repeat.json() == yaml_body
        assert yaml_repeat.headers["etag"] == yaml_etag
        assert (parse_calls, yaml_calls) == (1, 1)

        # 4. 304 Not Modified on ?projection=yaml.
        yaml_304 = client.get(
            "/api/plugin/structured/parsed",
            params={"path": "sample.json", "projection": "yaml"},
            headers={"if-none-match": yaml_etag},
        )
        assert yaml_304.status_code == 304 and yaml_304.content == b""

        # 5. Default /parsed body and ETag remain identical after cached YAML is populated.
        parsed_after = client.get("/api/plugin/structured/parsed", params={"path": "sample.json"})
        assert parsed_after.status_code == 200
        assert parsed_after.json() == parsed_body
        assert parsed_after.headers["etag"] == parsed_etag
        parsed_304 = client.get(
            "/api/plugin/structured/parsed",
            params={"path": "sample.json"},
            headers={"if-none-match": parsed_etag},
        )
        assert parsed_304.status_code == 304

        # 6. Stale mtime_hash on ?projection=yaml returns 409 even with matching If-None-Match.
        stale = client.get(
            "/api/plugin/structured/parsed",
            params={
                "path": "sample.json",
                "projection": "yaml",
                "mtime_hash": "stale-fingerprint",
            },
            headers={"if-none-match": yaml_etag},
        )
        assert stale.status_code == 409
        assert stale.json()["status"] == "changed"

        # 7. Error / invalid projection / unsupported ext / 404 handling.
        assert (
            client.get(
                "/api/plugin/structured/parsed",
                params={"path": "sample.json", "projection": "bogus"},
            ).status_code
            == 400
        )
        assert (
            client.get(
                "/api/plugin/structured/parsed",
                params={"path": "note.md", "projection": "yaml"},
            ).status_code
            == 400
        )
        assert (
            client.get(
                "/api/plugin/structured/parsed",
                params={"path": "absent.json", "projection": "yaml"},
            ).status_code
            == 404
        )
        bad_yaml = client.get(
            "/api/plugin/structured/parsed",
            params={"path": "bad.json", "projection": "yaml"},
        )
        assert bad_yaml.status_code == 200
        assert bad_yaml.json()["parse_error"] is not None
        assert bad_yaml.json()["pretty_yaml"] == ""
        assert bad_yaml.json()["yaml_truncated"] is False

        # 8. Node budget enforcement: node_count > STRUCTURED_PRETTY_YAML_MAX_NODES.
        monkeypatch.setattr(parser_mod, "STRUCTURED_PRETTY_YAML_MAX_NODES", 3)
        parser_mod._PAYLOAD_CACHE.clear()
        over_parsed = client.get("/api/plugin/structured/parsed", params={"path": "sample.json"})
        assert over_parsed.status_code == 200
        assert over_parsed.json()["yaml_available"] is False
        assert over_parsed.headers["etag"] != parsed_etag

        over_yaml = client.get(
            "/api/plugin/structured/parsed",
            params={"path": "sample.json", "projection": "yaml"},
        )
        assert over_yaml.status_code == 200
        assert over_yaml.json()["pretty_yaml"] == ""
        assert over_yaml.json()["yaml_truncated"] is True
        assert yaml_calls == 1, "over-budget ?projection=yaml must not invoke YAML emitter"


def test_yaml_projection_works_on_pinned_git_revision_and_enforces_lease(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``?projection=yaml`` works identically on pinned Git revisions and honors lease checks."""
    import asyncio

    from metabrowser.builtin_plugins import structured as structured_pkg
    from metabrowser.git.tree_source import GitPath
    from metabrowser.source import ContentRef, SourceLease
    from tests.git_pin_harness import fast_import_store, pinned_client

    store, commit = fast_import_store(
        tmp_path,
        files={b"dir/payload.json": b'{"k": 1, "list": [1, 2]}\n'},
    )
    wire = GitPath.from_segments(b"dir", b"payload.json").to_wire()

    parse_calls = 0
    real_parse = structured_pkg._parse

    async def counted_parse(*args: object, **kwargs: object) -> object:
        nonlocal parse_calls
        parse_calls += 1
        return await real_parse(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(structured_pkg, "_parse", counted_parse)

    async def run() -> None:
        parser_mod._PAYLOAD_CACHE.clear()
        async with pinned_client(store, commit) as (client, _subject):
            parsed = await client.get("/api/plugin/structured/parsed", params={"path": wire})
            assert parsed.status_code == 200
            parsed_body = parsed.json()
            assert "pretty_yaml" not in parsed_body
            assert parsed_body["yaml_available"] is True
            assert parse_calls == 1

            yaml_resp = await client.get(
                "/api/plugin/structured/parsed",
                params={
                    "path": wire,
                    "projection": "yaml",
                    "mtime_hash": parsed_body["mtime_hash"],
                },
            )
            assert yaml_resp.status_code == 200
            yaml_body = yaml_resp.json()
            assert yaml_body["type"] == "structured_yaml"
            assert yaml_body["pretty_yaml"] == "k: 1\nlist:\n  - 1\n  - 2\n"
            assert yaml_body["yaml_truncated"] is False
            assert parse_calls == 1, "pinned ?projection=yaml must reuse cached parse"

            hit = await client.get(
                "/api/plugin/structured/parsed",
                params={"path": wire, "projection": "yaml"},
                headers={"if-none-match": yaml_resp.headers["etag"]},
            )
            assert hit.status_code == 304

            stale = await client.get(
                "/api/plugin/structured/parsed",
                params={"path": wire, "projection": "yaml", "mtime_hash": "0" * 40},
            )
            assert stale.status_code == 409

            # Lease release before 304 check must answer 409.
            lease = SourceLease(generation=1)
            real_resolve = structured_pkg.resolve_content

            async def leased_resolve(raw_path: str) -> ContentRef | None:
                ref = await real_resolve(raw_path)
                if ref is None:
                    return None
                return ContentRef(
                    identity=ref.identity,
                    logical_ext=ref.logical_ext,
                    fingerprint=ref.fingerprint,
                    stored_size=ref.stored_size,
                    reader=ref.reader,
                    lease=lease,
                    storage_tag=ref.storage_tag,
                )

            monkeypatch.setattr(structured_pkg, "resolve_content", leased_resolve)
            first_leased = await client.get(
                "/api/plugin/structured/parsed",
                params={"path": wire, "projection": "yaml"},
            )
            assert first_leased.status_code == 200
            lease.release()
            released_304 = await client.get(
                "/api/plugin/structured/parsed",
                params={"path": wire, "projection": "yaml"},
                headers={"if-none-match": first_leased.headers["etag"]},
            )
            assert released_304.status_code == 409

            # A2: Released lease must also return 409 on 200 cache hits (default /parsed
            # and warm ?projection=yaml) as well as warm-parse / cold-yaml serialization.
            released_parsed_200 = await client.get(
                "/api/plugin/structured/parsed",
                params={"path": wire},
            )
            assert released_parsed_200.status_code == 409

            released_yaml_200 = await client.get(
                "/api/plugin/structured/parsed",
                params={"path": wire, "projection": "yaml"},
            )
            assert released_yaml_200.status_code == 409

            # Warm unserialized cache under a fresh lease, then release before ?projection=yaml.
            parser_mod._PAYLOAD_CACHE.clear()
            lease2 = SourceLease(generation=2)
            lease = lease2
            warm_parsed = await client.get(
                "/api/plugin/structured/parsed",
                params={"path": wire},
            )
            assert warm_parsed.status_code == 200
            lease2.release()
            released_cold_yaml = await client.get(
                "/api/plugin/structured/parsed",
                params={"path": wire, "projection": "yaml"},
            )
            assert released_cold_yaml.status_code == 409

            # Lease released mid-serialization must return 409 and NOT cache serialized YAML.
            parser_mod._PAYLOAD_CACHE.clear()
            lease3 = SourceLease(generation=3)
            lease = lease3
            warm_parsed3 = await client.get(
                "/api/plugin/structured/parsed",
                params={"path": wire},
            )
            assert warm_parsed3.status_code == 200
            real_serialize_payload = structured_pkg.serialize_structured_payload

            def releasing_serialize(
                payload: parser_mod.StructuredPayload,
            ) -> parser_mod.StructuredPayload:
                result = real_serialize_payload(payload)
                lease3.release()
                return result

            monkeypatch.setattr(structured_pkg, "serialize_structured_payload", releasing_serialize)
            mid_release = await client.get(
                "/api/plugin/structured/parsed",
                params={"path": wire, "projection": "yaml"},
            )
            assert mid_release.status_code == 409
            ref_now = await real_resolve(wire)
            assert ref_now is not None
            from metabrowser.builtin_plugins.structured.nodes_route import structured_ref_scope

            cached_after = parser_mod.lookup_structured_payload(
                ref_now.identity,
                ref_now.logical_ext,
                ref_now.fingerprint,
                scope=structured_ref_scope(ref_now),
            )
            assert cached_after is not None and cached_after.serialized is False
        parser_mod._PAYLOAD_CACHE.clear()

    asyncio.run(run())


def test_payload_cache_preserves_serialized_and_over_budget_yaml_skips_thread(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A3: Late serialize=False never downgrades serialized=True; over-budget skips thread."""
    from starlette.applications import Starlette
    from starlette.testclient import TestClient

    from metabrowser import paths_safe
    from metabrowser.builtin_plugins import structured as structured_pkg
    from metabrowser.plugin_loader.discovery import _try_load_plugin
    from metabrowser.plugin_loader.static_assets import build_plugin_routes

    parser_mod._PAYLOAD_CACHE.clear()
    raw = b'{"a": 1, "b": [2, 3]}'
    unserialized = parse_structured_bytes(raw, ".json", serialize=False)
    serialized = parser_mod.serialize_structured_payload(unserialized)
    assert serialized.serialized is True and serialized.pretty_yaml != ""

    parser_mod.remember_structured_payload("a.json", ".json", "fp1", serialized, scope="s")
    parser_mod.remember_structured_payload("a.json", ".json", "fp1", unserialized, scope="s")
    kept = parser_mod.lookup_structured_payload("a.json", ".json", "fp1", scope="s")
    assert kept is not None
    assert kept.serialized is True
    assert kept.pretty_yaml == serialized.pretty_yaml

    # Over-budget ?projection=yaml must not invoke serialize_structured_payload or _serialize_to_yaml.
    structured_dir = (
        Path(__file__).resolve().parents[1]
        / "src"
        / "metabrowser"
        / "builtin_plugins"
        / "structured"
    )
    paths_safe._set_root_dir(tmp_path)
    parser_mod._PAYLOAD_CACHE.clear()
    (tmp_path / "big.json").write_text('{"a": [1, 2, 3, 4, 5]}', encoding="utf-8")
    monkeypatch.setattr(parser_mod, "STRUCTURED_PRETTY_YAML_MAX_NODES", 3)

    plugin = _try_load_plugin(structured_dir, source="builtin:test")
    assert plugin is not None and not isinstance(plugin, str), plugin
    with TestClient(Starlette(routes=build_plugin_routes([plugin]))) as client:
        warm = client.get("/api/plugin/structured/parsed", params={"path": "big.json"})
        assert warm.status_code == 200
        assert warm.json()["yaml_available"] is False

        def _forbid(*_args: object, **_kwargs: object) -> object:
            raise AssertionError("over-budget ?projection=yaml must not serialize or spawn thread")

        monkeypatch.setattr(structured_pkg, "serialize_structured_payload", _forbid)
        monkeypatch.setattr(parser_mod, "_serialize_to_yaml", _forbid)

        over = client.get(
            "/api/plugin/structured/parsed",
            params={"path": "big.json", "projection": "yaml"},
        )
        assert over.status_code == 200
        assert over.json()["yaml_truncated"] is True
        assert over.json()["pretty_yaml"] == ""


def test_runtime_parse_max_bytes_change_invalidates_etags_and_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A4: Monkeypatching parser.STRUCTURED_PARSE_MAX_BYTES invalidates ETags and cached parses."""
    from starlette.applications import Starlette
    from starlette.testclient import TestClient

    from metabrowser import paths_safe
    from metabrowser.plugin_loader.discovery import _try_load_plugin
    from metabrowser.plugin_loader.static_assets import build_plugin_routes

    structured_dir = (
        Path(__file__).resolve().parents[1]
        / "src"
        / "metabrowser"
        / "builtin_plugins"
        / "structured"
    )
    paths_safe._set_root_dir(tmp_path)
    parser_mod._PAYLOAD_CACHE.clear()
    (tmp_path / "sample.json").write_text('{"alpha": 123, "beta": "value"}\n', encoding="utf-8")

    plugin = _try_load_plugin(structured_dir, source="builtin:test")
    assert plugin is not None and not isinstance(plugin, str), plugin
    with TestClient(Starlette(routes=build_plugin_routes([plugin]))) as client:
        parsed_ok = client.get("/api/plugin/structured/parsed", params={"path": "sample.json"})
        yaml_ok = client.get(
            "/api/plugin/structured/parsed",
            params={"path": "sample.json", "projection": "yaml"},
        )
        assert parsed_ok.status_code == 200 and parsed_ok.json()["truncated"] is False
        assert yaml_ok.status_code == 200 and yaml_ok.json()["truncated"] is False
        parsed_etag = parsed_ok.headers["etag"]
        yaml_etag = yaml_ok.headers["etag"]

        # Lower parser.STRUCTURED_PARSE_MAX_BYTES without clearing _PAYLOAD_CACHE.
        monkeypatch.setattr(parser_mod, "STRUCTURED_PARSE_MAX_BYTES", 10)
        parsed_trunc = client.get(
            "/api/plugin/structured/parsed",
            params={"path": "sample.json"},
            headers={"if-none-match": parsed_etag},
        )
        assert parsed_trunc.status_code == 200
        assert parsed_trunc.headers["etag"] != parsed_etag
        assert parsed_trunc.json()["truncated"] is True
        assert parsed_trunc.json()["parsed"] is None
        assert parsed_trunc.json()["yaml_available"] is False

        yaml_trunc = client.get(
            "/api/plugin/structured/parsed",
            params={"path": "sample.json", "projection": "yaml"},
            headers={"if-none-match": yaml_etag},
        )
        assert yaml_trunc.status_code == 200
        assert yaml_trunc.headers["etag"] != yaml_etag
        assert yaml_trunc.json()["truncated"] is True
        assert yaml_trunc.json()["pretty_yaml"] == ""
        assert yaml_trunc.json()["yaml_truncated"] is False

        # Raising the cap back must invalidate the cached truncated entry too.
        monkeypatch.setattr(parser_mod, "STRUCTURED_PARSE_MAX_BYTES", 1024)
        parsed_restored = client.get(
            "/api/plugin/structured/parsed",
            params={"path": "sample.json"},
            headers={"if-none-match": parsed_trunc.headers["etag"]},
        )
        assert parsed_restored.status_code == 200
        assert parsed_restored.json()["truncated"] is False
        assert parsed_restored.json()["parsed"] == {"alpha": 123, "beta": "value"}


def test_mid_read_filesystem_replacement_returns_409_without_caching(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A6: Replacing a filesystem file mid-read returns 409 without caching stale fingerprint."""
    import asyncio

    from starlette.applications import Starlette
    from starlette.testclient import TestClient

    from metabrowser import paths_safe
    from metabrowser.builtin_plugins import structured as structured_pkg
    from metabrowser.builtin_plugins.structured.nodes_route import structured_ref_scope
    from metabrowser.plugin_loader.discovery import _try_load_plugin
    from metabrowser.plugin_loader.static_assets import build_plugin_routes

    structured_dir = (
        Path(__file__).resolve().parents[1]
        / "src"
        / "metabrowser"
        / "builtin_plugins"
        / "structured"
    )
    paths_safe._set_root_dir(tmp_path)
    parser_mod._PAYLOAD_CACHE.clear()
    target = tmp_path / "raced.json"
    target.write_text('{"v": 1}\n', encoding="utf-8")
    initial_ref = asyncio.run(structured_pkg.resolve_content("raced.json"))
    assert initial_ref is not None
    old_fp = initial_ref.fingerprint
    old_scope = structured_ref_scope(initial_ref)

    real_read = structured_pkg.read_content_window
    replaced = False

    async def racing_read(*args: object, **kwargs: object) -> object:
        nonlocal replaced
        if not replaced:
            replaced = True
            target.write_text('{"v": 2, "replaced": true}\n', encoding="utf-8")
        return await real_read(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(structured_pkg, "read_content_window", racing_read)

    plugin = _try_load_plugin(structured_dir, source="builtin:test")
    assert plugin is not None and not isinstance(plugin, str), plugin
    with TestClient(Starlette(routes=build_plugin_routes([plugin]))) as client:
        raced_resp = client.get(
            "/api/plugin/structured/parsed",
            params={"path": "raced.json", "projection": "yaml", "mtime_hash": old_fp},
        )
        assert raced_resp.status_code == 409
        assert raced_resp.json()["status"] == "changed"
        assert (
            parser_mod.lookup_structured_payload("raced.json", ".json", old_fp, scope=old_scope)
            is None
        )

        # Follow-up read sees the replacement cleanly.
        fresh_resp = client.get(
            "/api/plugin/structured/parsed",
            params={"path": "raced.json", "projection": "yaml"},
        )
        assert fresh_resp.status_code == 200
        assert fresh_resp.json()["pretty_yaml"] == "v: 2\nreplaced: true\n"


def test_structured_tree_copy_yaml_session() -> None:
    """Tree view fetches ?projection=yaml lazily on click, caches it, and aborts on dispose."""
    require_node()
    script = Path(__file__).resolve().parent / "dom" / "structured-tree-copy-yaml-session.js"
    result = subprocess.run(
        ["node", str(script)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, (
        f"structured tree copy YAML session failed:\nstdout: {result.stdout!r}\nstderr: {result.stderr!r}"
    )
    summary = json.loads(result.stdout)
    assert summary["initialYamlFetches"] == 0
    assert summary["cachedRepeatYamlFetches"] == 1
    assert summary["overBudgetButtonOmitted"] is True
    assert summary["abortedOnDispose"] is True
    assert summary["retainedPaneIsolated"] is True
    assert summary["concurrentMountPreservedNewest"] is True


def test_c_first_lifts_yaml_1mib_and_65k_node_ceiling_while_pure_and_fallback_keep_bounds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Under C-first, >1 MiB / >65,536-node YAML parses cleanly; forced pure and pure fallback
    still enforce FRONTMATTER_MAX_EXPANDED_SIZE (1 MiB) and STRUCTURED_NATIVE_YAML_PURE_MAX_NODES."""
    from starlette.applications import Starlette
    from starlette.testclient import TestClient

    from metabrowser import paths_safe
    from metabrowser.frontmatter_yaml import (
        FRONTMATTER_MAX_EXPANDED_SIZE,
        PURE_YAML_ENV,
        yaml_parser_mode,
    )
    from metabrowser.plugin_loader.discovery import _try_load_plugin
    from metabrowser.plugin_loader.static_assets import build_plugin_routes

    # 10,000 rows * 9 keys+values => >1.1 MiB text and ~90k composed nodes (>65,536 and >1 MiB).
    rows_yaml = "items:\n" + "".join(
        f"  - id: {i}\n"
        f"    name: record_{i:05d}\n"
        f"    val: {i * 1.5}\n"
        f"    note: payload text for row {i:05d} exceeding one mebibyte\n"
        for i in range(10_000)
    )
    raw = rows_yaml.encode("utf-8")
    assert len(raw) > FRONTMATTER_MAX_EXPANDED_SIZE

    monkeypatch.delenv(PURE_YAML_ENV, raising=False)
    assert yaml_parser_mode() == "c-first"
    c_payload = parse_structured_bytes(raw, ".yaml", serialize=False)
    assert c_payload.parse_error is None
    assert c_payload.truncated is False
    assert c_payload.over_budget is False
    assert c_payload.yaml_mode == "c-first"
    assert isinstance(c_payload.parsed, dict)
    assert len(c_payload.parsed["items"]) == 10_000

    # Pure fallback triggered by a tab in a comment must STILL enforce pure bounds even in c-first.
    fallback_raw = b"#\tforce pure fallback\n" + raw
    fb_payload = parse_structured_bytes(fallback_raw, ".yaml", serialize=False)
    assert fb_payload.parsed is None
    assert fb_payload.over_budget is True
    assert fb_payload.parse_error is not None
    assert (
        f"{parser_mod.STRUCTURED_NATIVE_YAML_PURE_MAX_NODES:,}" in fb_payload.parse_error
        or f"{FRONTMATTER_MAX_EXPANDED_SIZE:,}" in fb_payload.parse_error
    )

    # Under forced METABROWSER_PURE_YAML=1, the same file hits the pure-mode ceiling and
    # invalidates both _PAYLOAD_CACHE and the HTTP ETag.
    structured_dir = (
        Path(__file__).resolve().parents[1]
        / "src"
        / "metabrowser"
        / "builtin_plugins"
        / "structured"
    )
    paths_safe._set_root_dir(tmp_path)
    parser_mod._PAYLOAD_CACHE.clear()
    (tmp_path / "big.yaml").write_bytes(raw)
    plugin = _try_load_plugin(structured_dir, source="builtin:test")
    assert plugin is not None and not isinstance(plugin, str), plugin
    with TestClient(Starlette(routes=build_plugin_routes([plugin]))) as client:
        ok_resp = client.get("/api/plugin/structured/parsed", params={"path": "big.yaml"})
        assert ok_resp.status_code == 200
        assert ok_resp.json()["parse_error"] is None
        c_etag = ok_resp.headers["etag"]

        monkeypatch.setenv(PURE_YAML_ENV, "1")
        assert yaml_parser_mode() == "pure"
        pure_resp = client.get(
            "/api/plugin/structured/parsed",
            params={"path": "big.yaml"},
            headers={"if-none-match": c_etag},
        )
        assert pure_resp.status_code == 200
        assert pure_resp.headers["etag"] != c_etag
        pure_body = pure_resp.json()
        assert pure_body["parsed"] is None
        assert pure_body["parse_error"] is not None
        assert (
            f"{parser_mod.STRUCTURED_NATIVE_YAML_PURE_MAX_NODES:,}" in pure_body["parse_error"]
            or f"{FRONTMATTER_MAX_EXPANDED_SIZE:,}" in pure_body["parse_error"]
        )
