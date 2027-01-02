"""Unit, route, caching, and live-fdu tests for the Code Analysis backend."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest
from starlette.applications import Starlette
from starlette.testclient import TestClient

from metabrowser.builtin_plugins.code_analysis import fdu_status as fdu_status_mod
from metabrowser.builtin_plugins.code_analysis.cache import (
    ProjectionCache,
    forget_code_analysis_caches,
)
from metabrowser.builtin_plugins.code_analysis.fdu_runner import (
    normalize_fdu_value,
    partition_clean_subtrees,
    redact_host_paths,
    run_fdu_graph,
    run_fdu_report,
)
from metabrowser.builtin_plugins.code_analysis.fdu_status import (
    FDU_MINIMUM,
    fdu_executable,
    forget_fdu_status,
    parse_fdu_version,
)
from metabrowser.builtin_plugins.code_analysis.graph_model import (
    BARCODE_BUCKETS,
    FileMetricsHint,
    GraphAccumulator,
    UnsupportedGraphSchemaError,
    parse_graph_languages,
)
from metabrowser.paths_safe import _set_root_dir
from metabrowser.plugin_api import (
    MAX_SAFE_INTEGER,
    PluginCacheUnavailableError,
    UnsupportedSourceCapabilityError,
)
from metabrowser.plugin_loader.discovery import discover_plugins
from metabrowser.plugin_loader.static_assets import build_plugin_routes
from metabrowser.tool_install import version_below_minimum

_FIXTURE_FDU_DIR = Path(__file__).parent / "fixtures" / "fdu-status"
_NO_REAL_FDU = str((Path(__file__).parent / "no-real-fdu").resolve())


def _prepend_fixture_fdu(monkeypatch: pytest.MonkeyPatch, variant: str = "ok") -> None:
    monkeypatch.setattr(fdu_status_mod, "CODE_ANALYSIS_ENABLED", True)
    current = os.environ.get("PATH", "")
    monkeypatch.setenv("PATH", f"{_FIXTURE_FDU_DIR}{os.pathsep}{current}")
    monkeypatch.setenv("FAKE_FDU_STATUS", variant)
    monkeypatch.delenv("FAKE_FDU_RUN_ERROR", raising=False)
    forget_fdu_status()
    forget_code_analysis_caches()


def _assert_js_safe_ints(value: Any, path: str = "$") -> None:
    """Assert no integer anywhere in a JSON payload exceeds JS Number.MAX_SAFE_INTEGER."""
    if isinstance(value, dict):
        for k, v in value.items():
            assert not str(k).endswith("_ns"), f"raw *_ns key leaked at {path}.{k}"
            _assert_js_safe_ints(v, f"{path}.{k}")
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            _assert_js_safe_ints(item, f"{path}[{idx}]")
    elif isinstance(value, int) and not isinstance(value, bool):
        assert abs(value) <= MAX_SAFE_INTEGER, f"unsafe 64-bit int {value} at {path}"


def _build_client(root: Path) -> TestClient:
    _set_root_dir(root)
    result = discover_plugins()
    assert result.errors == []
    routes = build_plugin_routes(result.plugins)
    app = Starlette(routes=routes)
    return TestClient(app)


# ---------------------------------------------------------------------------
# 64-bit normalization & host path redaction
# ---------------------------------------------------------------------------


def test_normalize_fdu_value_converts_ns_and_stringifies_fingerprints() -> None:
    raw = {
        "age_reference_ns": 1798603600123456789,
        "newest_file_time_ns": 1798600000000000000,
        "nullable_ns": None,
        "analysis": {
            "type_rules_fingerprint": 13905742316352078227,
            "options_fingerprint": 12638149817160282822,
            "huge_plain_int": 2**60,
            "small_int": 42,
            "flag": True,
        },
    }
    normalized = normalize_fdu_value(raw)
    _assert_js_safe_ints(normalized)
    assert normalized["age_reference_s"] == pytest.approx(1798603600.123457)
    assert normalized["newest_file_time_s"] == 1798600000.0
    assert normalized["newest_file_time_at"] == "2026-12-30T03:06:40Z"
    assert normalized["nullable_s"] is None
    assert normalized["analysis"]["type_rules_fingerprint"] == "13905742316352078227"
    assert normalized["analysis"]["options_fingerprint"] == "12638149817160282822"
    assert normalized["analysis"]["huge_plain_int"] == str(2**60)
    assert normalized["analysis"]["small_int"] == 42
    assert normalized["analysis"]["flag"] is True


def test_redact_host_paths_replaces_longest_first() -> None:
    text = "fdu failed reading /srv/work/repo/sub/file.py using /srv/work/repo"
    out = redact_host_paths(text, Path("/srv/work/repo"), Path("/srv/work/repo/sub"))
    assert "/srv/work/repo" not in out
    assert "<root>/file.py" in out


# ---------------------------------------------------------------------------
# Multi-language edge resolution, Tarjan SCC, blast radius, barcodes
# ---------------------------------------------------------------------------


def _jsonl_bytes(records: list[dict[str, Any]]) -> list[bytes]:
    return [json.dumps(r).encode("utf-8") for r in records]


def test_graph_accumulator_resolves_all_five_languages_sccs_and_barcodes() -> None:
    records: list[dict[str, Any]] = [
        {"record": "header", "schema": "fdu.graph/1", "inventory": {"roots": [], "scope": {}}},
        # Python: pkg/entry.py -> pkg/mid.py -> pkg/base.py; pkg/cyc_a.py <-> pkg/cyc_b.py
        {
            "record": "node",
            "node": {
                "key": "f:py_entry",
                "kind": "file",
                "root": "r0",
                "path": "src/pkg/entry.py",
                "attrs": {"size": 100, "allocated": 4096},
            },
        },
        {
            "record": "node",
            "node": {
                "key": "f:py_mid",
                "kind": "file",
                "root": "r0",
                "path": "src/pkg/mid.py",
                "attrs": {"size": 200, "allocated": 4096},
            },
        },
        {
            "record": "node",
            "node": {
                "key": "e:mid_cls",
                "kind": "class",
                "name": "MidService",
                "file": "f:py_mid",
                "language": "python",
                "line_span": [1, 30],
                "modifiers": [],
            },
        },
        {
            "record": "node",
            "node": {
                "key": "f:py_base",
                "kind": "file",
                "root": "r0",
                "path": "src/pkg/base.py",
                "attrs": {"size": 150, "allocated": 4096},
            },
        },
        {
            "record": "node",
            "node": {
                "key": "e:base_fn",
                "kind": "function",
                "name": "leaf",
                "file": "f:py_base",
                "language": "python",
                "line_span": [2, 10],
                "modifiers": [],
            },
        },
        {
            "record": "node",
            "node": {
                "key": "f:cyc_a",
                "kind": "file",
                "root": "r0",
                "path": "src/pkg/cyc_a.py",
                "attrs": {"size": 80, "allocated": 4096},
            },
        },
        {
            "record": "node",
            "node": {
                "key": "f:cyc_b",
                "kind": "file",
                "root": "r0",
                "path": "src/pkg/cyc_b.py",
                "attrs": {"size": 80, "allocated": 4096},
            },
        },
        # TypeScript ESM swap (./helper.js -> helper.ts) & index fallback
        {
            "record": "node",
            "node": {
                "key": "f:ts_app",
                "kind": "file",
                "root": "r0",
                "path": "web/app.ts",
                "attrs": {"size": 120, "allocated": 4096},
            },
        },
        {
            "record": "node",
            "node": {
                "key": "f:ts_helper",
                "kind": "file",
                "root": "r0",
                "path": "web/helper.ts",
                "attrs": {"size": 90, "allocated": 4096},
            },
        },
        {
            "record": "node",
            "node": {
                "key": "f:ts_ui",
                "kind": "file",
                "root": "r0",
                "path": "web/ui/index.tsx",
                "attrs": {"size": 140, "allocated": 4096},
            },
        },
        # Rust crate::, super::, mod
        {
            "record": "node",
            "node": {
                "key": "f:rs_lib",
                "kind": "file",
                "root": "r0",
                "path": "crate_a/src/lib.rs",
                "attrs": {"size": 100, "allocated": 4096},
            },
        },
        {
            "record": "node",
            "node": {
                "key": "f:rs_sub",
                "kind": "file",
                "root": "r0",
                "path": "crate_a/src/engine/mod.rs",
                "attrs": {"size": 100, "allocated": 4096},
            },
        },
        {
            "record": "node",
            "node": {
                "key": "f:rs_util",
                "kind": "file",
                "root": "r0",
                "path": "crate_a/src/util.rs",
                "attrs": {"size": 100, "allocated": 4096},
            },
        },
        # Lean 4 dotted import + halo file
        {
            "record": "node",
            "node": {
                "key": "f:lean_main",
                "kind": "file",
                "root": "r0",
                "path": "Math/Main.lean",
                "attrs": {"size": 90, "allocated": 4096},
            },
        },
        {
            "record": "node",
            "node": {
                "key": "f:lean_basic",
                "kind": "file",
                "root": "r0",
                "path": "Math/Basic.lean",
                "attrs": {"size": 90, "allocated": 4096},
            },
        },
        {
            "record": "node",
            "node": {
                "key": "f:halo",
                "kind": "file",
                "root": "r0",
                "path": "scripts/standalone.py",
                "attrs": {"size": 50, "allocated": 4096},
            },
        },
        # Edges
        {
            "record": "edge",
            "edge": {
                "kind": "imports",
                "source": "f:py_entry",
                "target": "pkg.mid.MidService",
                "language": "python",
            },
        },
        {
            "record": "edge",
            "edge": {
                "kind": "imports",
                "source": "f:py_entry",
                "target": "httpx.Client",
                "language": "python",
            },
        },
        {
            "record": "edge",
            "edge": {
                "kind": "imports",
                "source": "f:py_mid",
                "target": ".base.leaf",
                "language": "python",
            },
        },
        {
            "record": "edge",
            "edge": {
                "kind": "imports",
                "source": "f:cyc_a",
                "target": ".cyc_b",
                "language": "python",
            },
        },
        {
            "record": "edge",
            "edge": {
                "kind": "imports",
                "source": "f:cyc_b",
                "target": ".cyc_a",
                "language": "python",
            },
        },
        {
            "record": "edge",
            "edge": {
                "kind": "imports",
                "source": "f:ts_app",
                "target": "./helper.js",
                "language": "typescript",
            },
        },
        {
            "record": "edge",
            "edge": {
                "kind": "imports",
                "source": "f:ts_app",
                "target": "./ui",
                "language": "typescript",
            },
        },
        {
            "record": "edge",
            "edge": {
                "kind": "imports",
                "source": "f:ts_app",
                "target": "@scope/pkg/sub",
                "language": "typescript",
            },
        },
        {
            "record": "edge",
            "edge": {
                "kind": "imports",
                "source": "f:rs_lib",
                "target": "engine",
                "language": "rust",
            },
        },
        {
            "record": "edge",
            "edge": {
                "kind": "imports",
                "source": "f:rs_sub",
                "target": "crate::util::helper",
                "language": "rust",
            },
        },
        {
            "record": "edge",
            "edge": {
                "kind": "imports",
                "source": "f:rs_sub",
                "target": "serde::Serialize",
                "language": "rust",
            },
        },
        {
            "record": "edge",
            "edge": {
                "kind": "imports",
                "source": "f:lean_main",
                "target": "Math.Basic.Theorem",
                "language": "lean",
            },
        },
        {
            "record": "summary",
            "summary": {
                "complete": True,
                "coverage": {
                    "admitted_files": 12,
                    "units": [{"unit": "code-structure", "complete": True, "entities": 2}],
                },
            },
        },
    ]

    acc = GraphAccumulator()
    consumer = acc.make_stream_consumer(root_prefixes={"r0": ""})
    for line in _jsonl_bytes(records):
        consumer.on_line(line)

    result = acc.finalize(
        served_base_path="sub",
        ignored_mode="exclude",
        requested_languages=None,
        metrics_by_path={
            "src/pkg/mid.py": FileMetricsHint(code_lines=25, physical_lines=30),
            "src/pkg/base.py": FileMetricsHint(code_lines=10, physical_lines=12),
        },
    )

    edges = {(e["source"], e["target"]) for e in result["edges"]}  # type: ignore[index]
    assert ("src/pkg/entry.py", "src/pkg/mid.py") in edges
    assert ("src/pkg/mid.py", "src/pkg/base.py") in edges
    assert ("src/pkg/cyc_a.py", "src/pkg/cyc_b.py") in edges
    assert ("src/pkg/cyc_b.py", "src/pkg/cyc_a.py") in edges
    assert ("web/app.ts", "web/helper.ts") in edges
    assert ("web/app.ts", "web/ui/index.tsx") in edges
    assert ("crate_a/src/lib.rs", "crate_a/src/engine/mod.rs") in edges
    assert ("crate_a/src/engine/mod.rs", "crate_a/src/util.rs") in edges
    assert ("Math/Main.lean", "Math/Basic.lean") in edges

    by_path = {f["path"]: f for f in result["files"]}  # type: ignore[index]
    assert by_path["src/pkg/entry.py"]["region"] == "entry"
    assert by_path["src/pkg/entry.py"]["downstream_reach"] == 2
    assert by_path["src/pkg/entry.py"]["served_path"] == "sub/src/pkg/entry.py"
    assert by_path["src/pkg/mid.py"]["region"] == "nucleus"
    assert by_path["src/pkg/mid.py"]["blast_radius"] == 1
    assert by_path["src/pkg/base.py"]["region"] == "bedrock"
    assert by_path["src/pkg/base.py"]["blast_radius"] == 2
    assert by_path["src/pkg/cyc_a.py"]["region"] == "cycle"
    assert by_path["src/pkg/cyc_a.py"]["scc_id"] == by_path["src/pkg/cyc_b.py"]["scc_id"] == 0
    assert by_path["scripts/standalone.py"]["region"] == "halo"
    assert len(by_path["src/pkg/mid.py"]["barcode"]) == BARCODE_BUCKETS
    assert all(b == 1 for b in by_path["src/pkg/mid.py"]["barcode"])

    # Only the two files with measured code counts can contribute SLOC, even
    # when a different file has a symbol whose span reaches far down the page.
    folders: Any = result["subdirectories"]
    assert sum(folder["total_sloc"] for folder in folders) == sum(
        file["code_lines"] or 0 for file in by_path.values()
    )

    ext_pkgs = {(e["language"], e["package"]) for e in result["external_deps"]}  # type: ignore[index]
    assert ("python", "httpx") in ext_pkgs
    assert ("typescript", "@scope/pkg") in ext_pkgs
    assert ("rust", "serde") in ext_pkgs


def test_graph_accumulator_rejects_unknown_schema() -> None:
    acc = GraphAccumulator()
    consumer = acc.make_stream_consumer(root_prefixes={"r0": ""})
    with pytest.raises(UnsupportedGraphSchemaError, match="fdu.graph/99"):
        consumer.on_line(b'{"record":"header","schema":"fdu.graph/99"}')


def test_parse_graph_languages_normalizes_aliases_and_rejects_unknown() -> None:
    assert parse_graph_languages("py, ts, rs, lean4, py") == (
        "python",
        "typescript",
        "rust",
        "lean",
    )
    assert parse_graph_languages(None) is None
    with pytest.raises(ValueError, match="unknown graph language"):
        parse_graph_languages("cobol")


def test_partition_clean_subtrees_isolates_ignored_dirs(tmp_path: Path) -> None:
    (tmp_path / "src" / "pkg").mkdir(parents=True)
    (tmp_path / "tests").mkdir()
    (tmp_path / ".venv" / "lib").mkdir(parents=True)
    (tmp_path / "src" / "__pycache__").mkdir()
    (tmp_path / "main.py").write_text("pass\n")
    (tmp_path / "src" / "root_mod.py").write_text("pass\n")
    (tmp_path / "src" / "pkg" / "leaf.py").write_text("pass\n")
    (tmp_path / "tests" / "test_one.py").write_text("pass\n")

    recursive_roots, depth1_roots = partition_clean_subtrees(
        tmp_path,
        allowed_files={"main.py", "src/root_mod.py", "src/pkg/leaf.py", "tests/test_one.py"},
        retained_dirs={"", "src", "src/pkg", "tests"},
    )
    # `src/pkg` and `tests` have no excluded child dirs -> recursive roots.
    # `""` (has `.venv`) and `src` (has `__pycache__`) have direct allowed files -> depth-1.
    assert sorted(recursive_roots) == ["src/pkg", "tests"]
    assert sorted(depth1_roots) == ["", "src"]


# ---------------------------------------------------------------------------
# Cache single-flight deduplication and graceful --cache=off fallback
# ---------------------------------------------------------------------------


def test_projection_cache_single_flight_and_eviction() -> None:
    cache: ProjectionCache[int] = ProjectionCache(max_entries=2, ttl_s=60.0)
    calls = 0

    async def _run() -> None:
        nonlocal calls

        async def _compute(val: int) -> int:
            nonlocal calls
            calls += 1
            await asyncio.sleep(0.02)
            return val

        a, b = await asyncio.gather(
            cache.get_or_compute(("k1",), lambda: _compute(10)),
            cache.get_or_compute(("k1",), lambda: _compute(10)),
        )
        assert a == b == 10
        assert calls == 1

        # Second call hits cache without recomputing; fresh=True bypasses.
        assert await cache.get_or_compute(("k1",), lambda: _compute(99)) == 10
        assert calls == 1
        assert await cache.get_or_compute(("k1",), lambda: _compute(20), fresh=True) == 20
        assert calls == 2

        # LRU eviction past max_entries=2.
        await cache.get_or_compute(("k2",), lambda: _compute(30))
        await cache.get_or_compute(("k3",), lambda: _compute(40))
        assert cache.get(("k1",)) is None
        assert cache.get(("k2",)) == 30
        assert cache.get(("k3",)) == 40

    asyncio.run(_run())


@pytest.mark.parametrize("first_refresh", [False, True])
def test_refresh_rescans_after_an_edit_during_a_scan(tmp_path: Path, first_refresh: bool) -> None:
    async def run() -> None:
        cache = ProjectionCache[str]()
        source = tmp_path / "example.py"
        source.write_text("import old")
        key = ("graph",)
        entered, release = asyncio.Event(), asyncio.Event()
        scans: list[str] = []

        async def scan() -> str:
            snapshot = source.read_text()
            scans.append(snapshot)
            entered.set()
            await release.wait()
            return snapshot

        first = asyncio.create_task(cache.get_or_compute(key, scan, fresh=first_refresh))
        await entered.wait()
        source.write_text("import edited")
        # Queue both refreshes and an ordinary reader before releasing the old scan.
        readers = [
            asyncio.create_task(cache.get_or_compute(key, scan, fresh=fresh))
            for fresh in (True, True, False)
        ]
        asyncio.get_running_loop().call_soon(release.set)
        assert await first == "import old"
        assert await asyncio.gather(*readers) == ["import edited"] * len(readers)
        assert scans == ["import old", "import edited"]
        assert cache.get(key) == "import edited"

    asyncio.run(run())


@pytest.mark.parametrize("fails", [False, True])
def test_projection_cache_reaps_work_after_last_waiter_leaves(fails: bool) -> None:
    async def run() -> None:
        cache = ProjectionCache[int]()
        entered, release = asyncio.Event(), asyncio.Event()
        errors: list[dict[str, Any]] = []
        asyncio.get_running_loop().set_exception_handler(lambda _loop, ctx: errors.append(ctx))

        async def compute() -> int:
            entered.set()
            await release.wait()
            if fails:
                raise RuntimeError("projection failed")
            return 42

        key = ("report",)
        waiter = asyncio.create_task(cache.get_or_compute(key, compute))
        await entered.wait()
        shared = cache._in_flight[key].task
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter
        release.set()
        await asyncio.wait((shared,))
        assert not shared.cancelled()
        del shared
        assert not cache._in_flight
        assert cache.get(key) == (None if fails else 42)
        assert not errors

    asyncio.run(run())


def test_clear_retires_a_projection_before_reusing_its_key() -> None:
    async def run() -> None:
        cache = ProjectionCache[int]()
        entered, release = asyncio.Event(), asyncio.Event()
        key = ("graph",)

        async def old() -> int:
            entered.set()
            await release.wait()
            return 1

        first = asyncio.create_task(cache.get_or_compute(key, old))
        await entered.wait()
        cache.clear()
        assert await cache.get_or_compute(key, lambda: asyncio.sleep(0, result=2)) == 2
        release.set()
        assert await first == 1
        assert cache.get(key) == 2

    asyncio.run(run())


@pytest.mark.parametrize("kind", ["report", "graph"])
def test_projection_paths_follow_the_served_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    _prepend_fixture_fdu(monkeypatch, "ok-graph-ignored")
    target = tmp_path / "project"
    target.mkdir()

    async def project(base: str) -> dict[str, Any]:
        if kind == "graph":
            return await run_fdu_graph(target, served_base_path=base)
        return await run_fdu_report(target, served_base_path=base, include_files=True)

    async def run() -> None:
        # Both route contexts can coexist on the same server, sharing a physical target.
        for base in ("", target.name, ""):
            projected = await project(base)
            assert projected["path"] == base
            assert projected["files"]
            for row in projected["files"]:
                assert row["served_path"] == str(Path(base) / row["path"])

    asyncio.run(run())


def test_resolve_fdu_cache_dir_degrades_gracefully(monkeypatch: pytest.MonkeyPatch) -> None:
    from metabrowser.builtin_plugins.code_analysis import cache as cache_mod

    forget_code_analysis_caches()
    monkeypatch.setattr(
        cache_mod,
        "plugin_cache_directory",
        lambda _name: (_ for _ in ()).throw(PluginCacheUnavailableError("no cache")),
    )
    assert cache_mod.resolve_fdu_cache_dir() is None
    forget_code_analysis_caches()


# ---------------------------------------------------------------------------
# Starlette route handlers (deterministic stand-in)
# ---------------------------------------------------------------------------


def test_routes_report_and_graph_happy_paths_and_refusals(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "vendor").mkdir()
    (tmp_path / "src" / "app.py").write_text("def main(): pass\n")
    (tmp_path / "vendor" / "dep.py").write_text("def v(): pass\n")
    _prepend_fixture_fdu(monkeypatch, "ok")

    client = _build_client(tmp_path)

    # Default report excludes ignored and normalizes 64-bit ints.
    r_rep = client.get("/api/plugin/code-analysis/report?include_files=1")
    assert r_rep.status_code == 200
    rep = r_rep.json()
    _assert_js_safe_ints(rep)
    assert rep["schema"] == "metabrowser.code_analysis.report/1"
    assert rep["request"]["ignored"] == "exclude"
    assert rep["path"] == ""
    assert len(rep["views"]) == 11
    assert len(rep["files"]) == 7

    # Graph route on 0.8.1 uses subtree fallback and returns cycles + regions.
    r_graph = client.get("/api/plugin/code-analysis/graph")
    assert r_graph.status_code == 200
    graph = r_graph.json()
    _assert_js_safe_ints(graph)
    assert graph["strategy"] == "subtree_fallback"
    assert graph["totals"]["cycles"] == 1
    assert graph["totals"]["regions"] == {
        "entry": 1,
        "nucleus": 1,
        "cycle": 2,
        "bedrock": 1,
        "halo": 1,
    }

    # Limiting the displayed files must not change totals for the selected graph.
    limited = client.get("/api/plugin/code-analysis/graph?max_files=1").json()
    assert limited["totals"]["files_truncated"]
    assert len(limited["files"]) == limited["totals"]["shown_files"] == 1
    for metric in ("files", "symbols", "regions", "edges", "cycles", "cycle_files"):
        assert limited["totals"][metric] == graph["totals"][metric]
    assert limited["languages"] == graph["languages"]

    # Parameter validation (400) and missing path (404).
    r_bad = client.get("/api/plugin/code-analysis/report?depth=99")
    assert r_bad.status_code == 400
    assert r_bad.json()["code"] == "invalid_parameter"
    assert r_bad.json()["param"] == "depth"

    r_missing = client.get("/api/plugin/code-analysis/graph?path=nope")
    assert r_missing.status_code == 404
    assert r_missing.json()["code"] == "not_found"

    # Direct handler returns typed 503 `{error, code}` and redacts host paths;
    # through `build_plugin_routes`, core degrades >=500 to `plugin_error` preserving detail.
    from metabrowser.builtin_plugins.code_analysis.routes import report_handler

    direct_app = Starlette()
    direct_app.add_route("/report", report_handler, methods=["GET"])
    direct_client = TestClient(direct_app)

    monkeypatch.setenv("FAKE_FDU_RUN_ERROR", "bad-schema")
    r_schema_direct = direct_client.get("/report?fresh=1")
    assert r_schema_direct.status_code == 503
    assert r_schema_direct.json()["code"] == "unsupported_schema"

    r_schema = client.get("/api/plugin/code-analysis/report?fresh=1")
    assert r_schema.status_code == 200
    assert r_schema.json()["type"] == "plugin_error"
    assert "fdu.report/99" in r_schema.json()["detail"]

    monkeypatch.setenv("FAKE_FDU_RUN_ERROR", "exit-fail")
    r_fail_direct = direct_client.get("/report?fresh=1")
    assert r_fail_direct.status_code == 503
    assert r_fail_direct.json()["code"] == "fdu_failed"
    assert str(tmp_path) not in r_fail_direct.json()["error"]

    r_fail = client.get("/api/plugin/code-analysis/report?fresh=1")
    assert r_fail.status_code == 200
    assert r_fail.json()["type"] == "plugin_error"
    assert str(tmp_path) not in r_fail.json()["detail"]


def test_routes_return_409_on_non_filesystem_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _prepend_fixture_fdu(monkeypatch, "ok")
    client = _build_client(tmp_path)

    def _refuse_fs() -> None:
        raise UnsupportedSourceCapabilityError("filesystem_hooks")

    monkeypatch.setattr("metabrowser.plugin_api.require_filesystem_hooks", _refuse_fs)
    for url in (
        "/api/plugin/code-analysis/report",
        "/api/plugin/code-analysis/graph",
        "/api/plugin/code-analysis/history",
    ):
        resp = client.get(url)
        assert resp.status_code == 409
        assert resp.json()["code"] == "unsupported_for_subject"


def test_graph_enrichment_layers_depth_profile_audit_and_truncation_invariance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("def main(): pass\n")
    _prepend_fixture_fdu(monkeypatch, "ok")
    client = _build_client(tmp_path)

    full = client.get("/api/plugin/code-analysis/graph").json()
    limited = client.get("/api/plugin/code-analysis/graph?max_files=1").json()

    by_path = {f["path"]: f for f in full["files"]}
    assert by_path["src/util.py"]["layer"] == 0
    assert by_path["src/core.py"]["layer"] == 1
    assert by_path["src/app.py"]["layer"] == 2
    assert by_path["src/core.py"]["family"] == "python"
    assert by_path["src/core.py"]["distribution_key"] == "family:python"
    assert by_path["src/core.py"]["tangle_index"] == 1
    assert by_path["src/core.py"]["role"] == "authored-source"

    # Full-population aggregates stay invariant when displayed files are truncated.
    assert limited["depth_profile"] == full["depth_profile"]
    assert limited["audit"] == full["audit"]
    assert limited["annotations"] == full["annotations"]
    assert any(ann["id"] == "h-code-cycles" for ann in full["annotations"])
    assert full["depth_profile"]["labels"] == ["L0", "L1", "L2"]
    assert sum(full["depth_profile"]["total_files"]) == full["totals"]["files"]


def test_graph_family_merges_tsx_and_jsx_and_preserves_unmeasured_sloc() -> None:
    records: list[dict[str, Any]] = [
        {"record": "header", "schema": "fdu.graph/1", "inventory": {"roots": [], "scope": {}}},
        {
            "record": "node",
            "node": {
                "key": "f:tsx",
                "kind": "file",
                "root": "r0",
                "path": "web/App.tsx",
                "attrs": {"size": 200, "allocated": 4096},
            },
        },
        {
            "record": "node",
            "node": {
                "key": "f:jsx",
                "kind": "file",
                "root": "r0",
                "path": "web/Card.jsx",
                "attrs": {"size": 150, "allocated": 4096},
            },
        },
        {"record": "summary", "summary": {"complete": True, "coverage": {}}},
    ]
    acc = GraphAccumulator()
    consumer = acc.make_stream_consumer(root_prefixes={"r0": ""})
    for line in _jsonl_bytes(records):
        consumer.on_line(line)

    result = acc.finalize(
        served_base_path="",
        ignored_mode="exclude",
        requested_languages=None,
        metrics_by_path={
            "web/App.tsx": FileMetricsHint(code_lines=40, physical_lines=52, bytes=200),
            # Card.jsx intentionally lacks measured code_lines -> stays None and counted unmeasured.
            "web/Card.jsx": FileMetricsHint(code_lines=None, physical_lines=30, bytes=150),
        },
    )
    files: Any = result["files"]
    by_path = {f["path"]: f for f in files}
    assert by_path["web/App.tsx"]["language"] == "tsx"
    assert by_path["web/App.tsx"]["family"] == "typescript"
    assert by_path["web/App.tsx"]["distribution_key"] == "family:typescript"
    assert by_path["web/Card.jsx"]["language"] == "jsx"
    assert by_path["web/Card.jsx"]["family"] == "javascript"
    assert by_path["web/Card.jsx"]["code_lines"] is None
    dp: Any = result["depth_profile"]
    assert dp["total_code_lines"] == [40]
    assert dp["unmeasured_files"] == [1]


def test_history_route_handles_non_git_and_real_git_repo_with_pr_lineage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plain_dir = tmp_path / "plain"
    plain_dir.mkdir()
    (plain_dir / "main.py").write_text("x = 1\n")
    _prepend_fixture_fdu(monkeypatch, "ok")

    plain_client = _build_client(plain_dir)
    r_plain = plain_client.get("/api/plugin/code-analysis/history")
    assert r_plain.status_code == 200
    plain = r_plain.json()
    assert plain["schema"] == "metabrowser.code_analysis.history/1"
    assert plain["git_available"] is False
    assert plain["total_commits"] == 0
    assert plain["river"]["labels"] == []

    # Build a deterministic local Git repository with conventional commits + PR squash commit.
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)
    git_env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Test User",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test User",
        "GIT_COMMITTER_EMAIL": "test@example.com",
    }

    def _git(*args: str, ts: str | None = None) -> None:
        env = {**git_env}
        if ts is not None:
            env["GIT_AUTHOR_DATE"] = ts
            env["GIT_COMMITTER_DATE"] = ts
        subprocess.run(["git", *args], cwd=repo, env=env, check=True, capture_output=True)

    _git("init", "-b", "main")
    (repo / "src" / "engine.py").write_text("def run():\n    return 1\n")
    (repo / "README.md").write_text("# Demo\n")
    _git("add", ".")
    _git("commit", "-m", "feat: initial engine", ts="2026-01-10T10:00:00Z")

    (repo / "src" / "engine.py").write_text("def run():\n    return 2\n\ndef stop():\n    pass\n")
    (repo / "tests" / "test_engine.py").write_text("def test_run():\n    assert True\n")
    _git("add", ".")
    _git("commit", "-m", "fix: expand engine and add tests (#42)", ts="2026-02-15T10:00:00Z")

    forget_code_analysis_caches()
    git_client = _build_client(repo)
    r_git = git_client.get("/api/plugin/code-analysis/history")
    assert r_git.status_code == 200
    hist = r_git.json()
    _assert_js_safe_ints(hist)
    assert hist["git_available"] is True
    assert hist["total_commits"] == 2
    assert len(hist["river"]["labels"]) >= 1
    lang_ids = {s["id"]: s for s in hist["river"]["language_series"]}
    assert "python" in lang_ids
    assert lang_ids["python"]["distribution_key"] == "family:python"
    cat_ids = {s["id"] for s in hist["river"]["category_series"]}
    assert {"code", "test", "doc"} <= cat_ids
    kind_ids = {s["id"] for s in hist["river"]["pr_kind_series"]}
    assert {"feat", "fix"} <= kind_ids
    assert hist["file_churn"]["src/engine.py"]["commits"] == 2
    assert len(hist["pr_lineage"]["prs"]) == 1
    assert hist["pr_lineage"]["prs"][0]["num"] == 42
    assert "src/engine.py" in hist["pr_lineage"]["paths"]

    # Subfolder scoping narrows paths strictly under src/.
    r_sub = git_client.get("/api/plugin/code-analysis/history?path=src")
    assert r_sub.status_code == 200
    sub_hist = r_sub.json()
    assert sub_hist["path"] == "src"
    assert "engine.py" in sub_hist["file_churn"]
    assert "tests/test_engine.py" not in sub_hist["file_churn"]


def test_graph_truncation_pins_cycles_and_annotations_over_vendor_harness() -> None:
    """Generated vendor bundles must not evict cycle members, review targets, or real code."""
    from metabrowser.builtin_plugins.code_analysis.graph_model import (
        FileMetricsHint,
        GraphAccumulator,
        is_wrapper_file,
    )

    assert not is_wrapper_file(
        "src/static/vendor/mermaid/chunk-1.mjs",
        1,
        role="generated-harness",
        size_bytes=85_000,
    )
    assert not is_wrapper_file("src/static/types.d.ts", 7760, role="authored-source")
    assert is_wrapper_file("src/static/shim.d.ts", 42, role="authored-source")
    assert is_wrapper_file("src/pkg/__init__.py", 3, role="authored-source")

    records: list[dict[str, Any]] = [
        {"record": "header", "schema": "fdu.graph/1", "inventory": {"roots": [], "scope": {}}},
    ]
    vendor_paths = [f"src/static/vendor/lib/chunk_{i}.mjs" for i in range(6)]
    for i, vp in enumerate(vendor_paths):
        records.append(
            {
                "record": "node",
                "node": {
                    "key": f"f:v{i}",
                    "kind": "file",
                    "root": "r0",
                    "path": vp,
                    "attrs": {"size": 90000, "allocated": 90112},
                },
            }
        )
    for i in range(len(vendor_paths)):
        for j in range(len(vendor_paths)):
            if i != j:
                records.append(
                    {
                        "record": "relation",
                        "relation": {
                            "kind": "imports",
                            "from": f"f:v{i}",
                            "to": f"f:v{j}",
                            "attrs": {},
                        },
                    }
                )
    authored_specs = [
        ("f:ca", "src/cycle_a.py", 120),
        ("f:cb", "src/cycle_b.py", 110),
        ("f:mo", "src/monolith.py", 1400),
        ("f:tm", "tests/test_monolith.py", 90),
    ]
    for key, path, lines in authored_specs:
        records.append(
            {
                "record": "node",
                "node": {
                    "key": key,
                    "kind": "file",
                    "root": "r0",
                    "path": path,
                    "attrs": {"size": lines * 30, "allocated": lines * 32},
                },
            }
        )
    records.extend(
        [
            {
                "record": "relation",
                "relation": {"kind": "imports", "from": "f:ca", "to": "f:cb", "attrs": {}},
            },
            {
                "record": "relation",
                "relation": {"kind": "imports", "from": "f:cb", "to": "f:ca", "attrs": {}},
            },
            {
                "record": "relation",
                "relation": {"kind": "imports", "from": "f:tm", "to": "f:mo", "attrs": {}},
            },
            {"record": "summary", "summary": {"complete": True, "coverage": {}}},
        ]
    )

    acc = GraphAccumulator()
    consumer = acc.make_stream_consumer(root_prefixes={"r0": ""})
    for line in _jsonl_bytes(records):
        consumer.on_line(line)

    hints = {
        vp: FileMetricsHint(code_lines=1, physical_lines=1, bytes=90000) for vp in vendor_paths
    }
    hints["src/cycle_a.py"] = FileMetricsHint(code_lines=100, physical_lines=120, bytes=3600)
    hints["src/cycle_b.py"] = FileMetricsHint(code_lines=95, physical_lines=110, bytes=3300)
    hints["src/monolith.py"] = FileMetricsHint(code_lines=1200, physical_lines=1400, bytes=42000)
    hints["tests/test_monolith.py"] = FileMetricsHint(code_lines=80, physical_lines=90, bytes=2700)

    payload = acc.finalize(
        served_base_path="",
        ignored_mode="exclude",
        requested_languages=None,
        max_files=4,
        max_symbols_per_file=20,
        strategy="native",
        metrics_by_path=hints,
    )
    shown_files: Any = payload["files"]
    shown_paths = {str(f["path"]) for f in shown_files}
    assert shown_paths == {
        "src/cycle_a.py",
        "src/cycle_b.py",
        "src/monolith.py",
        "tests/test_monolith.py",
    }
    assert all(not f["is_wrapper"] for f in shown_files)


# ---------------------------------------------------------------------------
# Live fdu integration test (auto-runs whenever host PATH has fdu >= 0.8.0)
# ---------------------------------------------------------------------------


def _host_path_without_no_real_fdu() -> str:
    parts = os.environ.get("PATH", "").split(os.pathsep)
    return os.pathsep.join(p for p in parts if p and os.path.abspath(p) != _NO_REAL_FDU)


@pytest.mark.live_fdu
def test_live_fdu_report_and_graph_exclude_gitignored_trees(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_path = _host_path_without_no_real_fdu()
    monkeypatch.setenv("PATH", real_path)
    monkeypatch.delenv("FAKE_FDU_STATUS", raising=False)
    found = fdu_executable()
    if found is None:
        return
    probe = subprocess.run(
        [found, "--version"],
        capture_output=True,
        text=True,
        check=False,
        timeout=5,
    )
    ver = parse_fdu_version(probe.stdout) if probe.returncode == 0 else None
    if ver is None or version_below_minimum(ver, FDU_MINIMUM):
        return

    monkeypatch.setattr(fdu_status_mod, "CODE_ANALYSIS_ENABLED", True)
    forget_fdu_status()
    forget_code_analysis_caches()

    # Build a small real project with .gitignore, ignored .venv/, internal edges, and a cycle.
    (tmp_path / ".gitignore").write_text(".venv/\n")
    (tmp_path / "README.md").write_text("# Live Test\n\nSome prose words for documents view.\n")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "__init__.py").write_text("")
    (tmp_path / "src" / "app.py").write_text(
        "from .core import Engine\n\ndef main() -> None:\n    Engine().run()\n"
    )
    (tmp_path / "src" / "core.py").write_text(
        "from .util import add\n\nclass Engine:\n    def run(self) -> int:\n        return add(1, 2)\n"
    )
    (tmp_path / "src" / "util.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n")
    (tmp_path / "src" / "cyc_a.py").write_text("from .cyc_b import b\ndef a(): return b()\n")
    (tmp_path / "src" / "cyc_b.py").write_text("from .cyc_a import a\ndef b(): return a()\n")
    (tmp_path / ".venv" / "lib").mkdir(parents=True)
    (tmp_path / ".venv" / "lib" / "vendored.py").write_text("def secret_vendor(): return 1\n")
    # Git's sample hooks are source files and are not normally covered by .gitignore.
    for root in (tmp_path, tmp_path / "nested"):
        hooks = root / ".git" / "hooks"
        hooks.mkdir(parents=True)
        (hooks / "hook.py").write_text("def hook(): return 1\n")
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "task.py").write_text("def task(): return 1\n")

    client = _build_client(tmp_path)

    r_rep = client.get("/api/plugin/code-analysis/report?include_files=1")
    assert r_rep.status_code == 200
    rep = r_rep.json()
    _assert_js_safe_ints(rep)
    assert set(rep["views"]) >= {
        "summary",
        "tree",
        "code",
        "documents",
        "languages",
        "families",
        "types",
        "extensions",
        "ages",
        "largest",
        "recent",
    }
    file_paths = {f["path"] for f in rep["files"]}
    assert "src/core.py" in file_paths
    assert ".venv/lib/vendored.py" not in file_paths
    assert ".github/task.py" in file_paths
    assert not any(".git" in Path(path).parts for path in file_paths)
    assert rep["views"]["code"]["code"]["selected"]["code_lines"] == sum(
        row["code_lines"] or 0 for row in rep["files"]
    )
    included = client.get("/api/plugin/code-analysis/report?ignored=include&include_files=1").json()
    included_paths = {row["path"] for row in included["files"]}
    assert included_paths == file_paths | {".venv/lib/vendored.py"}
    assert included["views"]["code"]["code"]["selected"]["code_lines"] == (
        rep["views"]["code"]["code"]["selected"]["code_lines"] + 1
    )

    r_graph = client.get("/api/plugin/code-analysis/graph")
    assert r_graph.status_code == 200
    graph = r_graph.json()
    _assert_js_safe_ints(graph)
    assert graph["complete"] is True
    g_paths = {f["path"] for f in graph["files"]}
    assert {"src/app.py", "src/core.py", "src/util.py", "src/cyc_a.py", "src/cyc_b.py"} <= g_paths
    assert ".venv/lib/vendored.py" not in g_paths
    assert not any(".git" in Path(path).parts for path in g_paths)
    edges = {(e["source"], e["target"]) for e in graph["edges"]}
    assert ("src/app.py", "src/core.py") in edges
    assert ("src/core.py", "src/util.py") in edges
    assert graph["totals"]["cycles"] == 1
