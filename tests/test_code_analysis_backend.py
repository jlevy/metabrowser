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
    HISTORY_CACHE_TTL_S,
    PROJECTION_CACHE_MAX_ENTRIES,
    PROJECTION_CACHE_TTL_S,
    RAW_HISTORY_CACHE_MAX_ENTRIES,
    ProjectionCache,
    forget_code_analysis_caches,
    graph_cache,
    history_cache,
    raw_history_cache,
    report_cache,
)
from metabrowser.builtin_plugins.code_analysis.fdu_runner import (
    FDU_GRAPH_DEPTH1_CONCURRENCY,
    CodeAnalysisError,
    normalize_fdu_value,
    partition_clean_subtrees,
    redact_host_paths,
    run_fdu_graph,
    run_fdu_report,
)
from metabrowser.builtin_plugins.code_analysis.fdu_status import (
    FDU_MINIMUM,
    describe_fdu_command,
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
    ProgressiveCache,
    ToolExecutionError,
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
    (tmp_path / "src" / "vendor").mkdir()
    (tmp_path / "src" / "pkg" / "__pycache__").mkdir()
    (tmp_path / "tests" / ".pytest_cache").mkdir()
    (tmp_path / "main.py").write_text("pass\n")
    (tmp_path / "src" / "root_mod.py").write_text("pass\n")
    (tmp_path / "src" / "pkg" / "leaf.py").write_text("pass\n")
    (tmp_path / "tests" / "test_one.py").write_text("pass\n")

    recursive_roots, depth1_roots = partition_clean_subtrees(
        tmp_path,
        allowed_files={"main.py", "src/root_mod.py", "src/pkg/leaf.py", "tests/test_one.py"},
        retained_dirs={"", "src", "src/pkg", "tests"},
    )
    # `src/pkg` (only `__pycache__`) and `tests` (only `.pytest_cache`) stay clean recursive roots.
    # `""` (has `.venv`) and `src` (has `vendor`) have direct allowed files -> depth-1.
    assert sorted(recursive_roots) == ["src/pkg", "tests"]
    assert sorted(depth1_roots) == ["", "src"]


def test_code_analysis_caches_cancel_orphaned_flights_and_narrow_views(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for cache in (report_cache, graph_cache, history_cache, raw_history_cache):
        assert cache._default_cancel_when_orphaned is True

    _prepend_fixture_fdu(monkeypatch, "ok")
    client = _build_client(tmp_path)
    bad = client.get("/api/plugin/code-analysis/report?views=summary,not_a_view")
    assert bad.status_code == 400
    assert bad.json()["param"] == "views"

    narrow = client.get(
        "/api/plugin/code-analysis/report?depth=1&type_mix=0&views=summary,tree,code"
    )
    assert narrow.status_code == 200
    assert narrow.json()["request"]["depth"] == 1
    assert narrow.json()["request"]["type_mix"] == 0


def test_raw_history_disk_cache_roundtrips_across_memory_clears(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.code_analysis import cache as cache_mod
    from metabrowser.builtin_plugins.code_analysis.git_history import (
        RawCommit,
        RawRepoHistory,
        _load_raw_history_from_disk,
        _save_raw_history_to_disk,
    )

    hist_dir = tmp_path / "hist-cache"
    hist_dir.mkdir(mode=0o700)
    monkeypatch.setattr(cache_mod, "_history_cache_dir", hist_dir)

    repo_root = tmp_path / "repo"
    head_sha = "0123456789abcdef0123456789abcdef01234567"
    sample = RawRepoHistory(
        commits=(
            RawCommit(
                full_sha=head_sha,
                short_sha="0123456",
                ts=1700000000,
                author="Ada",
                parents=(),
                subject="feat: init",
                files=(("src/app.py", 42, 0),),
            ),
        ),
        used_first_parent=True,
        truncated=False,
        parent_map={head_sha: ((), 1700000000)},
        mainline_shas=frozenset({head_sha}),
    )
    _save_raw_history_to_disk(repo_root, head_sha, sample)
    loaded = _load_raw_history_from_disk(repo_root, head_sha)
    assert loaded == sample
    # Truncated histories are never persisted.
    bad_sha = "abcdef0123456789abcdef0123456789abcdef01"
    _save_raw_history_to_disk(
        repo_root,
        bad_sha,
        RawRepoHistory(
            commits=sample.commits,
            used_first_parent=True,
            truncated=True,
            parent_map={},
            mainline_shas=frozenset(),
        ),
    )
    assert _load_raw_history_from_disk(repo_root, bad_sha) is None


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


# ---------------------------------------------------------------------------
# Streaming tallies, cache tuning, repo-wide history slicing, & concurrency
# ---------------------------------------------------------------------------


def _parse_ndjson(text: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def _make_git_repo_with_merges(repo: Path) -> None:
    (repo / "src").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)
    (repo / "docs").mkdir(parents=True)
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

    (repo / "src" / "engine.py").write_text("def run():\n    return 2\n")
    (repo / "tests" / "test_engine.py").write_text("def test_run():\n    assert True\n")
    _git("add", ".")
    _git("commit", "-m", "fix: expand engine and add tests (#42)", ts="2026-01-20T10:00:00Z")

    # Feature branch touching src/ merged with --no-ff (pull request 43).
    _git("checkout", "-b", "feat-src")
    (repo / "src" / "helper.py").write_text("def assist():\n    return 3\n")
    _git("add", ".")
    _git("commit", "-m", "feat: add src helper", ts="2026-02-01T10:00:00Z")
    _git("checkout", "main")
    _git(
        "merge",
        "--no-ff",
        "feat-src",
        "-m",
        "Merge pull request #43 from demo/feat-src add src helper",
        ts="2026-02-02T10:00:00Z",
    )

    # Docs-only branch merged with --no-ff (pull request 44).
    _git("checkout", "-b", "feat-docs")
    (repo / "docs" / "guide.md").write_text("# Guide\n\nDocs content.\n")
    _git("add", ".")
    _git("commit", "-m", "docs: add guide", ts="2026-02-10T10:00:00Z")
    _git("checkout", "main")
    _git(
        "merge",
        "--no-ff",
        "feat-docs",
        "-m",
        "Merge pull request #44 from demo/feat-docs add guide",
        ts="2026-02-11T10:00:00Z",
    )


def test_cache_bounds_and_raw_history_cache_invalidation() -> None:
    assert ProjectionCache is ProgressiveCache
    assert PROJECTION_CACHE_MAX_ENTRIES == 32
    assert PROJECTION_CACHE_TTL_S == 300.0
    assert HISTORY_CACHE_TTL_S == 3600.0
    assert RAW_HISTORY_CACHE_MAX_ENTRIES == 8
    for cache_obj, expected_max, expected_ttl in (
        (report_cache, 32, 300.0),
        (graph_cache, 32, 300.0),
        (history_cache, 32, 3600.0),
        (raw_history_cache, 8, 3600.0),
    ):
        assert isinstance(cache_obj, ProgressiveCache)
        assert cache_obj._max_entries == expected_max
        assert cache_obj._ttl_s == expected_ttl

    from metabrowser.builtin_plugins.code_analysis.git_history import RawRepoHistory

    raw_history_cache.put(
        ("raw_history", "/dummy", "abc"),
        RawRepoHistory(
            commits=(),
            used_first_parent=False,
            truncated=False,
            parent_map={},
            mainline_shas=frozenset(),
        ),
    )
    assert raw_history_cache.get(("raw_history", "/dummy", "abc")) is not None
    forget_code_analysis_caches()
    assert raw_history_cache.get(("raw_history", "/dummy", "abc")) is None


def test_graph_and_report_streaming_ndjson_progress_and_exact_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "vendor").mkdir()
    (tmp_path / "src" / "app.py").write_text("def main(): pass\n")
    (tmp_path / "vendor" / "dep.py").write_text("def v(): pass\n")
    _prepend_fixture_fdu(monkeypatch, "ok")
    client = _build_client(tmp_path)

    # Plain JSON baseline.
    plain_graph_resp = client.get("/api/plugin/code-analysis/graph")
    assert plain_graph_resp.status_code == 200
    assert plain_graph_resp.headers["content-type"].startswith("application/json")
    plain_graph = plain_graph_resp.json()

    # 1. ?stream=1 with fresh=1 streams denominator + file tallies + byte-identical result.
    stream_resp = client.get("/api/plugin/code-analysis/graph?stream=1&fresh=1")
    assert stream_resp.status_code == 200
    assert stream_resp.headers["content-type"].startswith("application/x-ndjson")
    assert stream_resp.headers["cache-control"] == "no-cache"
    assert stream_resp.headers["x-accel-buffering"] == "no"
    frames = _parse_ndjson(stream_resp.text)
    progress_frames = [f["progress"] for f in frames if f["type"] == "progress"]
    assert progress_frames, f"expected progress frames, got {frames}"
    for prog in progress_frames:
        assert prog["label"] == "Graphing code structure"
        assert prog["unit"] == "file"
        assert prog["pluralUnit"] == "files"
        assert prog["verb"] == "graphed"
        assert prog["showUnit"] is True
        assert prog["total"] == 6
    counts = [int(p["count"]) for p in progress_frames]
    assert counts == sorted(counts)
    assert counts[-1] == 6
    assert frames[-1]["type"] == "result"
    assert json.dumps(frames[-1]["data"], sort_keys=True) == json.dumps(plain_graph, sort_keys=True)

    # 2. Accept: application/x-ndjson negotiates the same NDJSON stream.
    accept_resp = client.get(
        "/api/plugin/code-analysis/graph?fresh=1",
        headers={"accept": "application/x-ndjson, application/json;q=0.9"},
    )
    assert accept_resp.status_code == 200
    assert accept_resp.headers["content-type"].startswith("application/x-ndjson")
    accept_frames = _parse_ndjson(accept_resp.text)
    assert any(f["type"] == "progress" for f in accept_frames)
    assert accept_frames[-1]["type"] == "result"
    assert json.dumps(accept_frames[-1]["data"], sort_keys=True) == json.dumps(
        plain_graph, sort_keys=True
    )

    # 3. /report?stream=1 returns terminating NDJSON with byte-identical result.
    plain_report = client.get("/api/plugin/code-analysis/report?include_files=1").json()
    report_stream = client.get("/api/plugin/code-analysis/report?include_files=1&stream=1&fresh=1")
    assert report_stream.status_code == 200
    assert report_stream.headers["content-type"].startswith("application/x-ndjson")
    report_frames = _parse_ndjson(report_stream.text)
    assert report_frames[-1]["type"] == "result"
    assert json.dumps(report_frames[-1]["data"], sort_keys=True) == json.dumps(
        plain_report, sort_keys=True
    )


def test_history_streaming_and_subfolder_slicing_reuses_raw_cache_with_zero_git_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.code_analysis import git_history as gh_mod

    repo = tmp_path / "repo"
    _make_git_repo_with_merges(repo)
    _prepend_fixture_fdu(monkeypatch, "ok")
    client = _build_client(repo)

    # 1. Cold /history?stream=1 emits commit progress with exact rev-list --count denominator.
    stream_resp = client.get("/api/plugin/code-analysis/history?stream=1")
    assert stream_resp.status_code == 200
    assert stream_resp.headers["content-type"].startswith("application/x-ndjson")
    frames = _parse_ndjson(stream_resp.text)
    progress_frames = [f["progress"] for f in frames if f["type"] == "progress"]
    assert progress_frames, f"expected commit progress frames, got {frames}"
    for prog in progress_frames:
        assert prog["label"] == "Scanning Git commit history"
        assert prog["unit"] == "commit"
        assert prog["pluralUnit"] == "commits"
        assert prog["verb"] == "scanned"
        assert prog["showUnit"] is True
        assert prog["total"] == 6
    counts = [int(p["count"]) for p in progress_frames]
    assert counts == sorted(counts)
    assert counts[-1] == 6
    assert frames[-1]["type"] == "result"
    stream_hist = frames[-1]["data"]
    assert stream_hist["git_available"] is True
    assert stream_hist["truncated"] is False
    assert stream_hist["total_commits"] == 6

    plain_hist = client.get("/api/plugin/code-analysis/history").json()
    assert json.dumps(stream_hist, sort_keys=True) == json.dumps(plain_hist, sort_keys=True)

    # 2. Subfolder navigation slices cached repo-wide commits with ZERO extra git log spawns.
    log_spawns: list[tuple[str, ...]] = []
    orig_stream_tokens = gh_mod.stream_git_nul_tokens
    orig_run_git_at = gh_mod.run_git_at

    async def _spy_stream_tokens(location: Any, args: Any, **kwargs: Any) -> tuple[int, bytes]:
        if args and args[0] == "log":
            log_spawns.append(tuple(args))
        return await orig_stream_tokens(location, args, **kwargs)

    async def _spy_run_git_at(args: Any, location: Any, **kwargs: Any) -> bytes:
        if args and args[0] == "log":
            log_spawns.append(tuple(args))
        return await orig_run_git_at(args, location, **kwargs)

    monkeypatch.setattr(gh_mod, "stream_git_nul_tokens", _spy_stream_tokens)
    monkeypatch.setattr(gh_mod, "run_git_at", _spy_run_git_at)

    sub_src = client.get("/api/plugin/code-analysis/history?path=src").json()
    sub_tests = client.get("/api/plugin/code-analysis/history?path=tests").json()
    sub_docs = client.get("/api/plugin/code-analysis/history?path=docs").json()
    assert log_spawns == [], f"subfolder slicing must spawn zero git log processes: {log_spawns}"

    assert sub_src["git_available"] is True
    assert sub_src["path"] == "src"
    assert set(sub_src["file_churn"]) == {"engine.py", "helper.py"}
    assert sub_src["file_churn"]["engine.py"]["commits"] == 2
    assert sub_src["file_churn"]["helper.py"]["commits"] == 1
    src_pr_nums = {pr["num"] for pr in sub_src["pr_lineage"]["prs"]}
    assert src_pr_nums == {42, 43}
    assert set(sub_src["pr_lineage"]["paths"]) <= {"engine.py", "helper.py"}

    assert set(sub_tests["file_churn"]) == {"test_engine.py"}
    assert {pr["num"] for pr in sub_tests["pr_lineage"]["prs"]} == {42}

    assert set(sub_docs["file_churn"]) == {"guide.md"}
    assert {pr["num"] for pr in sub_docs["pr_lineage"]["prs"]} == {44}

    # 3. Advancing HEAD invalidates automatically without requiring fresh=1.
    (repo / "src" / "extra.py").write_text("x = 9\n")
    git_env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Test User",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test User",
        "GIT_COMMITTER_EMAIL": "test@example.com",
        "GIT_AUTHOR_DATE": "2026-02-20T10:00:00Z",
        "GIT_COMMITTER_DATE": "2026-02-20T10:00:00Z",
    }
    subprocess.run(["git", "add", "."], cwd=repo, env=git_env, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "feat: extra file"],
        cwd=repo,
        env=git_env,
        check=True,
        capture_output=True,
    )
    updated_src = client.get("/api/plugin/code-analysis/history?path=src").json()
    assert "extra.py" in updated_src["file_churn"]
    assert len(log_spawns) >= 1


def test_history_first_parent_denominator_and_honest_timeout_truncation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.code_analysis import git_history as gh_mod
    from metabrowser.git.process import GitOutputTooLargeError, GitTimeoutError

    repo = tmp_path / "repo"
    _make_git_repo_with_merges(repo)
    _prepend_fixture_fdu(monkeypatch, "ok")
    client = _build_client(repo)

    # Repo has 6 total commits and 4 first-parent commits (2 direct + 2 --no-ff merges).
    monkeypatch.setattr(gh_mod, "FIRST_PARENT_COMMIT_THRESHOLD", 2)

    fp_resp = client.get("/api/plugin/code-analysis/history?stream=1")
    assert fp_resp.status_code == 200
    fp_frames = _parse_ndjson(fp_resp.text)
    fp_progress = [f["progress"] for f in fp_frames if f["type"] == "progress"]
    assert fp_progress
    assert all(p["total"] == 4 for p in fp_progress)
    assert fp_progress[-1]["count"] == 4
    fp_data = fp_frames[-1]["data"]
    assert fp_data["git_available"] is True
    assert fp_data["used_first_parent"] is True
    assert fp_data["truncated"] is False
    assert fp_data["total_commits"] == 4

    # Simulate timeout after streaming 1 partial commit -> git_available=True, truncated=True.
    async def _timeout_after_one(
        _location: Any,
        _args: Any,
        *,
        on_token: Any,
        **_kwargs: Any,
    ) -> tuple[int, bytes]:
        on_token(b"")
        on_token(
            b"COMMIT\x1faaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\x1f1768039200\x1fTest\x1f\x1ffeat: partial"
        )
        on_token(b"\n5\t0\tsrc/engine.py")
        on_token(b"")
        raise GitTimeoutError("simulated cold timeout")

    monkeypatch.setattr(gh_mod, "stream_git_nul_tokens", _timeout_after_one)
    partial = client.get("/api/plugin/code-analysis/history?fresh=1").json()
    assert partial["git_available"] is True
    assert partial["truncated"] is True
    assert partial["total_commits"] == 1
    assert "src/engine.py" in partial["file_churn"]

    # Simulate byte-limit overflow after 1 commit -> git_available=True, truncated=True.
    async def _too_large_after_one(
        _location: Any,
        _args: Any,
        *,
        on_token: Any,
        **_kwargs: Any,
    ) -> tuple[int, bytes]:
        on_token(b"")
        on_token(
            b"COMMIT\x1fbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\x1f1768039200\x1fTest\x1f\x1ffix: capped"
        )
        on_token(b"\n3\t1\tsrc/engine.py")
        raise GitOutputTooLargeError("simulated byte cap")

    monkeypatch.setattr(gh_mod, "stream_git_nul_tokens", _too_large_after_one)
    capped = client.get("/api/plugin/code-analysis/history?fresh=1").json()
    assert capped["git_available"] is True
    assert capped["truncated"] is True
    assert capped["total_commits"] == 1

    # Simulate timeout at 0 commits -> still git_available=True, truncated=True (never False).
    async def _timeout_at_zero(_location: Any, _args: Any, **_kwargs: Any) -> tuple[int, bytes]:
        raise GitTimeoutError("simulated immediate timeout")

    monkeypatch.setattr(gh_mod, "stream_git_nul_tokens", _timeout_at_zero)
    empty_trunc = client.get("/api/plugin/code-analysis/history?fresh=1").json()
    assert empty_trunc["git_available"] is True
    assert empty_trunc["truncated"] is True
    assert empty_trunc["total_commits"] == 0
    assert empty_trunc["river"]["labels"] == []


def test_graph_depth1_fallback_bounds_concurrency_to_semaphore(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.code_analysis import fdu_runner as runner_mod
    from metabrowser.plugin_api import BoundedToolResult

    # Create 9 mixed directories (each contains a .py file AND an excluded .venv child dir)
    # so partition_clean_subtrees schedules all 9 as depth-1 fallback roots.
    dir_names = [f"pkg_{i}" for i in range(9)]
    file_rows: list[dict[str, Any]] = []
    for d in dir_names:
        (tmp_path / d / ".venv").mkdir(parents=True)
        (tmp_path / d / "mod.py").write_text("def f():\n    return 1\n")
        file_rows.append({"path": d, "kind": "dir", "bytes": 100, "allocated": 4096})
        file_rows.append(
            {
                "path": f"{d}/mod.py",
                "kind": "file",
                "bytes": 24,
                "allocated": 4096,
                "classification": {"file_type": "python", "family": "code"},
                "metrics": {"all": {"code_lines": 2, "physical_lines": 2}},
            }
        )

    _prepend_fixture_fdu(monkeypatch, "ok")

    pop_payload = json.dumps(
        {
            "schema": "fdu.report/14",
            "generator": "fdu 0.8.1",
            "reports": [{"view": "files", "files": file_rows}],
        }
    ).encode("utf-8")

    async def _fake_run_plugin_cli(
        tool_id: str,
        args: Any,
        **kwargs: Any,
    ) -> BoundedToolResult:
        assert tool_id == "fdu"
        assert kwargs["plugin_name"] == "code-analysis"
        assert args
        return BoundedToolResult(stdout=pop_payload, stderr=b"", returncode=0)

    active = 0
    peak_active = 0
    seen_depth1: list[str] = []

    async def _fake_stream_lines(
        tool_id: str,
        args: list[str],
        *,
        on_line: Any,
        **kwargs: Any,
    ) -> tuple[int, bytes]:
        nonlocal active, peak_active
        assert tool_id == "fdu"
        assert kwargs["plugin_name"] == "code-analysis"
        assert "--scan-depth=1" in args
        root_arg = args[0]
        seen_depth1.append(Path(root_arg).name)
        active += 1
        peak_active = max(peak_active, active)
        try:
            await asyncio.sleep(0.03)
            on_line(
                json.dumps(
                    {
                        "record": "header",
                        "schema": "fdu.graph/1",
                        "inventory": {"roots": [], "scope": {"languages": ["python"]}},
                    }
                ).encode("utf-8")
            )
            on_line(
                json.dumps(
                    {
                        "record": "node",
                        "node": {
                            "key": "f:r0:mod",
                            "kind": "file",
                            "root": "r0",
                            "path": "mod.py",
                            "attrs": {"size": 24, "allocated": 4096},
                        },
                    }
                ).encode("utf-8")
            )
            on_line(
                json.dumps(
                    {
                        "record": "summary",
                        "summary": {"complete": True, "coverage": {"admitted_files": 1}},
                    }
                ).encode("utf-8")
            )
        finally:
            active -= 1
        return 0, b""

    monkeypatch.setattr(runner_mod, "run_plugin_cli", _fake_run_plugin_cli)
    monkeypatch.setattr(runner_mod, "stream_plugin_cli_lines", _fake_stream_lines)

    async def _run() -> dict[str, object]:
        return await run_fdu_graph(tmp_path, served_base_path="", ignored="exclude", fresh=True)

    result = asyncio.run(_run())
    assert result["strategy"] == "subtree_fallback"
    assert sorted(seen_depth1) == sorted(dir_names)
    assert peak_active == FDU_GRAPH_DEPTH1_CONCURRENCY
    files: Any = result["files"]
    assert {str(f["path"]) for f in files} == {f"{d}/mod.py" for d in dir_names}


def test_streaming_preserves_pre_stream_http_errors_and_mid_stream_ndjson_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.code_analysis.routes import (
        graph_handler,
        history_handler,
        report_handler,
    )

    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("def main(): pass\n")
    _prepend_fixture_fdu(monkeypatch, "ok")
    _set_root_dir(tmp_path)

    direct_app = Starlette()
    direct_app.add_route("/report", report_handler, methods=["GET"])
    direct_app.add_route("/graph", graph_handler, methods=["GET"])
    direct_app.add_route("/history", history_handler, methods=["GET"])
    direct_client = TestClient(direct_app)

    # Pre-stream 400 and 404 return HTTP 400/404 application/json even with ?stream=1 / Accept.
    for url in (
        "/report?depth=99&stream=1",
        "/graph?lang=cobol&stream=1",
        "/history?fresh=bogus&stream=1",
    ):
        resp = direct_client.get(url, headers={"accept": "application/x-ndjson"})
        assert resp.status_code == 400
        assert resp.headers["content-type"].startswith("application/json")
        assert resp.json()["code"] == "invalid_parameter"

    for url in (
        "/report?path=nope&stream=1",
        "/graph?path=nope&stream=1",
        "/history?path=nope&stream=1",
    ):
        resp = direct_client.get(url, headers={"accept": "application/x-ndjson"})
        assert resp.status_code == 404
        assert resp.headers["content-type"].startswith("application/json")
        assert resp.json()["code"] == "not_found"

    # Pre-stream 503 (fdu_unavailable) returns HTTP 503 JSON before streaming headers flush.
    _prepend_fixture_fdu(monkeypatch, "failed")
    for url in ("/report?stream=1&fresh=1", "/graph?stream=1&fresh=1"):
        resp = direct_client.get(url, headers={"accept": "application/x-ndjson"})
        assert resp.status_code == 503
        assert resp.headers["content-type"].startswith("application/json")
        assert resp.json()["code"] == "fdu_unavailable"

    # Mid-stream failure after HTTP 200 NDJSON headers flush emits one terminal error frame.
    _prepend_fixture_fdu(monkeypatch, "ok")
    monkeypatch.setenv("FAKE_FDU_RUN_ERROR", "exit-fail")
    for url in ("/report?stream=1&fresh=1", "/graph?stream=1&fresh=1"):
        resp = direct_client.get(url)
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("application/x-ndjson")
        frames = _parse_ndjson(resp.text)
        assert frames[-1]["type"] == "error"
        assert frames[-1]["status"] == 503
        assert frames[-1]["error"]["code"] == "fdu_failed"
        assert str(tmp_path) not in frames[-1]["error"]["error"]


# ---------------------------------------------------------------------------
# Event Log semantics (`describe_fdu_command`) & plugin-CLI runner routing
# ---------------------------------------------------------------------------


def test_describe_fdu_command_report_graph_files_and_version() -> None:
    from metabrowser.plugin_loader.manifest import load_manifest

    manifest_path = (
        Path(__file__).resolve().parent.parent
        / "src"
        / "metabrowser"
        / "builtin_plugins"
        / "code_analysis"
        / "manifest.toml"
    )
    manifest = load_manifest(manifest_path)
    fdu_spec = next(spec for spec in manifest.external_tools if spec.id == "fdu")
    assert (
        fdu_spec.semantics
        == "metabrowser.builtin_plugins.code_analysis.fdu_status:describe_fdu_command"
    )

    # 1. Multi-view metrics report omits machine/cache boilerplate in `cli` but preserves `command`.
    report_args = [
        "--view=summary,tree,code,documents",
        "--analyze=metrics",
        "--depth=3",
        "--limit=50",
        "--ignored=exclude",
        "--size=allocated",
        "--time=changed",
        "--cache=auto",
        "--cache-dir=/tmp/fdu cache",
        "--allow-partial",
        "--format=json",
        "--quiet",
    ]
    report_sem = describe_fdu_command("fdu", report_args)
    assert report_sem.summary == "Analyze code metrics"
    assert report_sem.cli == (
        "fdu --view=summary,tree,code,documents --analyze=metrics "
        "--depth=3 --limit=50 --ignored=exclude --size=allocated --time=changed"
    )
    assert report_sem.command is not None
    assert "--format=json" in report_sem.command
    assert "'--cache-dir=/tmp/fdu cache'" in report_sem.command
    assert "--allow-partial" in report_sem.command
    assert "--quiet" in report_sem.command
    assert report_sem.params == {
        "views": ["summary", "tree", "code", "documents"],
        "analyze": "metrics",
        "ignored": "exclude",
        "format": "json",
        "depth": 3,
        "limit": 50,
        "size": "allocated",
        "time": "changed",
        "cache": "auto",
        "cache_dir": "/tmp/fdu cache",
        "flags": ["--allow-partial", "--quiet"],
    }

    # 2. Graph extraction with `--graph-lang` produces language-aware summary & drops boilerplate.
    graph_args = [
        "src",
        "--extract=graph",
        "--format=jsonl",
        "--cache=auto",
        "--cache-dir=/tmp/cache",
        "--allow-partial",
        "--quiet",
        "--ignored=exclude",
        "--graph-lang=python,rust",
    ]
    graph_sem = describe_fdu_command("fdu", graph_args)
    assert graph_sem.summary == "Extract Python & Rust code graph"
    assert graph_sem.cli == "fdu src --extract=graph --ignored=exclude --graph-lang=python,rust"
    assert graph_sem.command is not None
    assert "--format=jsonl" in graph_sem.command
    assert "--cache-dir=/tmp/cache" in graph_sem.command
    assert graph_sem.params == {
        "extract": "graph",
        "languages": ["python", "rust"],
        "ignored": "exclude",
        "format": "jsonl",
        "cache": "auto",
        "cache_dir": "/tmp/cache",
        "operands": ["src"],
        "flags": ["--allow-partial", "--quiet"],
    }

    # Without `--graph-lang`, keeps degraded `--cache=off` visible in `cli`.
    plain_graph = describe_fdu_command(
        "fdu",
        ["--extract=graph", "--format=jsonl", "--cache=off", "--allow-partial", "--quiet"],
    )
    assert plain_graph.summary == "Extract code graph"
    assert plain_graph.cli == "fdu --extract=graph --cache=off"

    # Three languages join cleanly with comma and ampersand.
    tri_graph = describe_fdu_command(
        "fdu",
        ["--extract", "graph", "--graph-lang", "py,ts,rs", "--format", "jsonl"],
    )
    assert tri_graph.summary == "Extract Python, TypeScript & Rust code graph"
    assert tri_graph.cli == "fdu --extract graph --graph-lang py,ts,rs"
    assert tri_graph.params is not None
    assert tri_graph.params["languages"] == ["py", "ts", "rs"]

    # 3. Files view sorted by `code_lines` & population listing.
    files_sem = describe_fdu_command(
        "fdu",
        [
            "--view=files",
            "--kind=file",
            "--analyze=metrics",
            "--sort=code_lines",
            "--limit=1500",
            "--ignored=exclude",
            "--format=json",
            "--cache-dir=/tmp/cache",
            "--quiet",
        ],
    )
    assert files_sem.summary == "List files by source lines"
    assert files_sem.cli == (
        "fdu --view=files --kind=file --analyze=metrics "
        "--sort=code_lines --limit=1500 --ignored=exclude"
    )
    assert files_sem.params is not None
    assert files_sem.params["views"] == ["files"]
    assert files_sem.params["limit"] == 1500

    pop_sem = describe_fdu_command(
        "fdu",
        ["--view=files", "--full", "--analyze=code", "--ignored=exclude", "--format=json"],
    )
    assert pop_sem.summary == "List files with code metrics"
    assert pop_sem.cli == "fdu --view=files --full --analyze=code --ignored=exclude"

    # 4. Version & capabilities probes.
    ver_sem = describe_fdu_command("fdu", ["--version"])
    assert ver_sem.summary == "Check fdu version"
    assert ver_sem.cli == "fdu --version"
    assert ver_sem.command == "fdu --version"
    assert ver_sem.params == {"flags": ["--version"]}

    cap_sem = describe_fdu_command("fdu", ["--capabilities"])
    assert cap_sem.summary == "Check fdu capabilities"
    assert cap_sem.cli == "fdu --capabilities"


def test_fdu_runner_routes_through_run_plugin_cli_with_redaction_and_error_mapping(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.code_analysis import fdu_runner as runner_mod
    from metabrowser.plugin_api import BoundedToolResult

    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("def run():\n    return 1\n")
    fake_cache = tmp_path / "fdu-cache"
    fake_cache.mkdir()
    _prepend_fixture_fdu(monkeypatch, "ok-graph-ignored")
    monkeypatch.setattr(runner_mod, "resolve_fdu_cache_dir", lambda: fake_cache)

    expected_exe = fdu_executable()
    assert expected_exe is not None

    run_calls: list[dict[str, Any]] = []
    stream_calls: list[dict[str, Any]] = []

    report_payload = json.dumps(
        {
            "schema": "fdu.report/14",
            "generator": "fdu 0.9.0",
            "reports": [{"view": "summary", "summary": {"files": 1}}],
        }
    ).encode("utf-8")
    files_payload = json.dumps(
        {
            "schema": "fdu.report/14",
            "generator": "fdu 0.9.0",
            "reports": [
                {
                    "view": "files",
                    "bound": {"shown": 1, "total": 1},
                    "files": [
                        {"path": "src", "kind": "dir", "bytes": 24, "allocated": 4096},
                        {
                            "path": "src/app.py",
                            "kind": "file",
                            "bytes": 24,
                            "allocated": 4096,
                            "classification": {"file_type": "python", "family": "code"},
                            "metrics": {"all": {"code_lines": 2, "physical_lines": 2}},
                        },
                    ],
                }
            ],
        }
    ).encode("utf-8")

    async def _spy_run_plugin_cli(
        tool_id: str,
        args: Any,
        **kwargs: Any,
    ) -> BoundedToolResult:
        run_calls.append({"tool_id": tool_id, "args": list(args), "kwargs": dict(kwargs)})
        stdout = files_payload if "--view=files" in args else report_payload
        return BoundedToolResult(returncode=0, stdout=stdout, stderr=b"")

    async def _spy_stream_plugin_cli_lines(
        tool_id: str,
        args: Any,
        *,
        on_line: Any,
        **kwargs: Any,
    ) -> tuple[int, bytes]:
        stream_calls.append({"tool_id": tool_id, "args": list(args), "kwargs": dict(kwargs)})
        on_line(
            json.dumps(
                {
                    "record": "header",
                    "schema": "fdu.graph/1",
                    "inventory": {"roots": [], "scope": {"languages": ["python"]}},
                }
            ).encode("utf-8")
        )
        on_line(
            json.dumps(
                {
                    "record": "node",
                    "node": {
                        "key": "f:r0:app",
                        "kind": "file",
                        "root": "r0",
                        "path": "src/app.py",
                        "attrs": {"size": 24, "allocated": 4096},
                    },
                }
            ).encode("utf-8")
        )
        on_line(
            json.dumps(
                {
                    "record": "summary",
                    "summary": {"complete": True, "coverage": {"admitted_files": 1}},
                }
            ).encode("utf-8")
        )
        return 0, b""

    monkeypatch.setattr(runner_mod, "run_plugin_cli", _spy_run_plugin_cli)
    monkeypatch.setattr(runner_mod, "stream_plugin_cli_lines", _spy_stream_plugin_cli_lines)

    asyncio.run(run_fdu_report(tmp_path, served_base_path="", include_files=True, fresh=True))
    asyncio.run(
        run_fdu_graph(
            tmp_path,
            served_base_path="",
            ignored="exclude",
            requested_languages=("python",),
            fresh=True,
        )
    )

    assert [c["kwargs"]["span_name"] for c in run_calls] == [
        "fdu report",
        "fdu files",
        "fdu graph population",
    ]
    assert [c["kwargs"]["span_name"] for c in stream_calls] == ["fdu graph"]

    for call in (*run_calls, *stream_calls):
        assert call["tool_id"] == "fdu"
        assert call["kwargs"]["plugin_name"] == "code-analysis"
        assert call["kwargs"]["executable"] == expected_exe
        # `args` must not start with the executable path.
        assert call["args"][0] == str(tmp_path)
        assert expected_exe not in call["args"]
        # Host paths must be supplied for redaction and omitted from `log_args`.
        redact = tuple(call["kwargs"]["redact_paths"])
        assert tmp_path in redact
        assert fake_cache in redact
        assert str(tmp_path) not in call["kwargs"]["log_args"]

    # Verify ToolExecutionError mapping is preserved across all error codes.
    async def _fail_with(code: Any, stderr_tail: str = "") -> BoundedToolResult:
        raise ToolExecutionError("boom", code=code, stderr_tail=stderr_tail)

    for tool_code, expected_code in (
        ("tool_missing", "fdu_unavailable"),
        ("tool_timeout", "fdu_timeout"),
        ("tool_output_limit", "fdu_output_limit"),
        ("tool_failed", "fdu_failed"),
    ):
        monkeypatch.setattr(
            runner_mod,
            "run_plugin_cli",
            lambda _tid, _args, _c=tool_code, **_kw: _fail_with(_c, f"failed at {tmp_path}/src"),
        )
        with pytest.raises(CodeAnalysisError) as exc_info:
            asyncio.run(run_fdu_report(tmp_path, served_base_path="", fresh=True))
        assert exc_info.value.code == expected_code
        assert str(tmp_path) not in str(exc_info.value)


# ---------------------------------------------------------------------------
# Layer 11: fdu --capabilities probing, report/15, graph/2 single-pass, & C/C++
# ---------------------------------------------------------------------------


def _write_fake_fdu_script(path: Path, body: str) -> Path:
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def test_probe_fdu_capabilities_json_flat_nested_and_081_fallback(tmp_path: Path) -> None:
    from metabrowser.builtin_plugins.code_analysis.fdu_status import (
        DEFAULT_FDU_081_GRAPH_LANGUAGES,
        probe_fdu_capabilities,
        probe_fdu_capabilities_async,
    )

    # 1. Flat JSON capabilities with dialect aliases.
    flat_fdu = _write_fake_fdu_script(
        tmp_path / "fdu-flat",
        """
if [ "$1" = "--capabilities" ]; then
  printf '{"graph_languages":["py","c","c++","cxx","rs","lean4","unknown_lang"],"graph_ignored":true,"report_schemas":["fdu.report/14","fdu.report/15"],"graph_schemas":["fdu.graph/1","fdu.graph/2"],"content_units":["lines","metrics","structure"]}\\n'
  exit 0
fi
exit 2
""",
    )
    flat_caps = probe_fdu_capabilities(str(flat_fdu))
    assert flat_caps["capabilities_probed"] is True
    assert flat_caps["graph_supported"] is True
    assert flat_caps["graph_ignored_flag_supported"] is True
    assert flat_caps["graph_embeds_metrics"] is True
    assert flat_caps["graph_languages"] == ["python", "c", "cpp", "rust", "lean"]
    assert flat_caps["report_schemas"] == ["fdu.report/14", "fdu.report/15"]
    assert flat_caps["graph_schemas"] == ["fdu.graph/1", "fdu.graph/2"]
    assert flat_caps["content_units"] == ["lines", "metrics", "structure"]

    # Async wrapper returns identical capabilities.
    assert asyncio.run(probe_fdu_capabilities_async(str(flat_fdu))) == flat_caps

    # 2. Nested JSON capabilities (`extract.graph.*`, `schemas.*`, `cache.content_units`).
    nested_fdu = _write_fake_fdu_script(
        tmp_path / "fdu-nested",
        """
if [ "$1" = "--capabilities" ]; then
  printf '{"schemas":{"report":["fdu.report/15"],"graph":["fdu.graph/2"]},"cache":{"content_units":["code","structure"]},"extract":{"graph":{"supported":true,"ignored":{"supported":true},"embeds_metrics":true,"languages":["python","c","cpp"]}}}\\n'
  exit 0
fi
exit 2
""",
    )
    nested_caps = probe_fdu_capabilities(str(nested_fdu))
    assert nested_caps["capabilities_probed"] is True
    assert nested_caps["graph_ignored_flag_supported"] is True
    assert nested_caps["graph_embeds_metrics"] is True
    assert nested_caps["graph_languages"] == ["python", "c", "cpp"]
    assert nested_caps["report_schemas"] == ["fdu.report/15"]
    assert nested_caps["graph_schemas"] == ["fdu.graph/2"]

    # 3. Non-zero `--capabilities` (fdu 0.8.1) falls back cleanly to empty-dir probe + 7 dialects.
    legacy_fdu = _write_fake_fdu_script(
        tmp_path / "fdu-081",
        """
if [ "$1" = "--capabilities" ]; then
  echo "unexpected argument '--capabilities'" >&2
  exit 2
fi
exit 2
""",
    )
    legacy_caps = probe_fdu_capabilities(str(legacy_fdu))
    assert legacy_caps == {
        "graph_supported": True,
        "graph_ignored_flag_supported": False,
        "graph_languages": list(DEFAULT_FDU_081_GRAPH_LANGUAGES),
        "capabilities_probed": False,
    }

    # 4. Non-JSON stdout on `--capabilities` also falls back cleanly.
    garbled_fdu = _write_fake_fdu_script(
        tmp_path / "fdu-garbled",
        """
if [ "$1" = "--capabilities" ]; then
  printf 'not json\\n'
  exit 0
fi
exit 0
""",
    )
    garbled_caps = probe_fdu_capabilities(str(garbled_fdu))
    assert garbled_caps["capabilities_probed"] is False
    assert garbled_caps["graph_ignored_flag_supported"] is True
    assert garbled_caps["graph_languages"] == list(DEFAULT_FDU_081_GRAPH_LANGUAGES)

    # 5. Event Log language labels handle C and C++.
    cpp_sem = describe_fdu_command("fdu", ["--extract=graph", "--graph-lang=c,cpp"])
    assert cpp_sem.summary == "Extract C & C++ code graph"


def test_fdu_report_15_accepted_normalized_and_exposes_fdu_capabilities(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("def main(): pass\n")

    # On fdu 0.8.1, report advertises only the 7 v0.8.1 graph dialects.
    _prepend_fixture_fdu(monkeypatch, "ok")
    client = _build_client(tmp_path)
    rep_081 = client.get("/api/plugin/code-analysis/report").json()
    _assert_js_safe_ints(rep_081)
    assert rep_081["fdu_schema"] == "fdu.report/14"
    assert rep_081["fdu"]["capabilities_probed"] is False
    assert "c" not in rep_081["fdu"]["supported_graph_languages"]
    assert "cpp" not in rep_081["fdu"]["supported_graph_languages"]
    assert (
        rep_081["fdu"]["capabilities"]["graph_languages"]
        == rep_081["fdu"]["supported_graph_languages"]
    )

    # On fdu v2, fdu.report/15 is accepted and C/C++ graph dialects are advertised on /report.
    _prepend_fixture_fdu(monkeypatch, "ok-v2")
    rep_v2 = client.get("/api/plugin/code-analysis/report?fresh=1").json()
    _assert_js_safe_ints(rep_v2)
    assert rep_v2["fdu_schema"] == "fdu.report/15"
    assert rep_v2["fdu"]["version"] == "0.10.0"
    assert rep_v2["fdu"]["capabilities_probed"] is True
    assert "c" in rep_v2["fdu"]["supported_graph_languages"]
    assert "cpp" in rep_v2["fdu"]["supported_graph_languages"]
    assert rep_v2["fdu"]["capabilities"]["graph_embeds_metrics"] is True


def test_fdu_graph_v2_single_pass_embedded_metrics_skips_files_prepass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.code_analysis import fdu_runner as runner_mod
    from metabrowser.plugin_api import BoundedToolResult

    (tmp_path / "include").mkdir()
    (tmp_path / "src").mkdir()
    (tmp_path / "include" / "widget.h").write_text("class Widget {};\n")
    (tmp_path / "src" / "widget.cpp").write_text('#include "widget.h"\n')
    (tmp_path / "src" / "main.c").write_text("#include <stdio.h>\nint main(void) { return 0; }\n")

    _prepend_fixture_fdu(monkeypatch, "ok-v2")
    monkeypatch.setenv("FAKE_FDU_FORBID_FILES_VIEW", "1")
    client = _build_client(tmp_path)

    resp = client.get("/api/plugin/code-analysis/graph?fresh=1")
    assert resp.status_code == 200
    graph = resp.json()
    _assert_js_safe_ints(graph)
    assert graph["fdu_schema"] == "fdu.graph/2"
    assert graph["strategy"] == "native"
    assert "c" in graph["supported_languages"]
    assert "cpp" in graph["supported_languages"]

    by_path = {f["path"]: f for f in graph["files"]}
    # Content-disambiguated `.h` emitted as "cpp" stays "cpp" with embedded metrics!
    assert by_path["include/widget.h"]["language"] == "cpp"
    assert by_path["include/widget.h"]["family"] == "c-cpp"
    assert by_path["include/widget.h"]["distribution_key"] == "family:c-cpp"
    assert by_path["include/widget.h"]["code_lines"] == 32
    assert by_path["include/widget.h"]["comment_lines"] == 5
    assert by_path["include/widget.h"]["blank_lines"] == 4
    assert by_path["include/widget.h"]["physical_lines"] == 41
    assert by_path["include/widget.h"]["time_s"] == 1798600000.0
    assert by_path["src/widget.cpp"]["code_lines"] == 60
    assert by_path["src/main.c"]["language"] == "c"
    assert by_path["src/main.c"]["family"] == "c-cpp"
    assert by_path["src/main.c"]["code_lines"] == 18

    edges = {(e["source"], e["target"]) for e in graph["edges"]}
    assert ("src/widget.cpp", "include/widget.h") in edges
    ext_pkgs = {(d["language"], d["package"]) for d in graph["external_deps"]}
    assert ("cpp", "vector") in ext_pkgs
    assert ("c", "stdio.h") in ext_pkgs

    # If a v2 binary emits fdu.graph/2 WITHOUT embedded metrics, single-pass falls back to --view=files.
    fallback_calls: list[list[str]] = []

    async def _fake_stream_no_metrics(
        _tool_id: str,
        _args: Any,
        *,
        on_line: Any,
        **_kwargs: Any,
    ) -> tuple[int, bytes]:
        on_line(
            json.dumps(
                {"record": "header", "schema": "fdu.graph/2", "inventory": {"roots": []}}
            ).encode("utf-8")
        )
        on_line(
            json.dumps(
                {
                    "record": "node",
                    "node": {
                        "key": "f:0",
                        "kind": "file",
                        "root": "r0",
                        "path": "src/main.c",
                        "language": "c",
                        "attrs": {"size": 420, "allocated": 4096, "mtime_ns": 1798600000000000000},
                    },
                }
            ).encode("utf-8")
        )
        on_line(
            json.dumps({"record": "summary", "summary": {"complete": True, "coverage": {}}}).encode(
                "utf-8"
            )
        )
        return 0, b""

    async def _fake_run_files_fallback(
        _tool_id: str,
        args: Any,
        **_kwargs: Any,
    ) -> BoundedToolResult:
        fallback_calls.append(list(args))
        payload = json.dumps(
            {
                "schema": "fdu.report/15",
                "generator": "fdu 0.10.0",
                "reports": [
                    {
                        "view": "files",
                        "files": [
                            {
                                "path": "src/main.c",
                                "kind": "file",
                                "bytes": 420,
                                "allocated": 4096,
                                "metrics": {"all": {"code_lines": 18, "physical_lines": 23}},
                            }
                        ],
                    }
                ],
            }
        ).encode("utf-8")
        return BoundedToolResult(returncode=0, stdout=payload, stderr=b"")

    monkeypatch.setattr(runner_mod, "stream_plugin_cli_lines", _fake_stream_no_metrics)
    monkeypatch.setattr(runner_mod, "run_plugin_cli", _fake_run_files_fallback)
    fallback_graph = asyncio.run(
        run_fdu_graph(tmp_path, served_base_path="", ignored="exclude", fresh=True)
    )
    assert len(fallback_calls) == 1
    assert "--view=files" in fallback_calls[0]
    fb_files: Any = fallback_graph["files"]
    assert fb_files[0]["code_lines"] == 18


def test_c_cpp_header_disambiguation_extensions_and_lang_cpp_admission() -> None:
    from metabrowser.builtin_plugins.code_analysis.fdu_runner import (
        _extract_metrics_hints_and_dirs,
    )
    from metabrowser.builtin_plugins.code_analysis.graph_model import language_for_path

    # All 14 C/C++ extensions map accurately.
    assert language_for_path("a.c") == "c"
    assert language_for_path("a.h") == "c"
    for ext in (
        ".cc",
        ".cpp",
        ".cxx",
        ".c++",
        ".hh",
        ".hpp",
        ".hxx",
        ".h++",
        ".ipp",
        ".tpp",
        ".ixx",
        ".cppm",
    ):
        assert language_for_path(f"dir/file{ext}") == "cpp"
    assert parse_graph_languages("c, c++, cxx, cc, cpp") == ("c", "cpp")

    # `_extract_metrics_hints_and_dirs` admits `.h` whenever "cpp" (or "c") is requested.
    raw_files_report = {
        "reports": [
            {
                "view": "files",
                "files": [
                    {
                        "path": "include/cpp_widget.h",
                        "kind": "file",
                        "bytes": 100,
                        "allocated": 4096,
                    },
                    {"path": "include/pure_c.h", "kind": "file", "bytes": 100, "allocated": 4096},
                    {"path": "src/widget.cpp", "kind": "file", "bytes": 200, "allocated": 4096},
                    {"path": "src/script.py", "kind": "file", "bytes": 50, "allocated": 4096},
                ],
            }
        ]
    }
    hints, allowed_cpp, _ = _extract_metrics_hints_and_dirs(
        raw_files_report, requested_languages=("cpp",)
    )
    assert allowed_cpp == {"include/cpp_widget.h", "include/pure_c.h", "src/widget.cpp"}
    assert "include/cpp_widget.h" in hints
    _, allowed_py, _ = _extract_metrics_hints_and_dirs(
        raw_files_report, requested_languages=("python",)
    )
    assert allowed_py == {"src/script.py"}

    # Content-disambiguated `.h` overrides work via file node, entity node, and edge node.
    records: list[dict[str, Any]] = [
        {"record": "header", "schema": "fdu.graph/2", "inventory": {"roots": []}},
        {
            "record": "node",
            "node": {
                "key": "f:cpp_h",
                "kind": "file",
                "root": "r0",
                "path": "include/cpp_widget.h",
                "language": "cpp",
                "attrs": {"size": 100, "allocated": 4096},
            },
        },
        {
            "record": "node",
            "node": {
                "key": "f:ent_h",
                "kind": "file",
                "root": "r0",
                "path": "include/entity_cpp.h",
                "attrs": {"size": 100, "allocated": 4096},
            },
        },
        {
            "record": "node",
            "node": {
                "key": "e:ent_h:0",
                "kind": "class",
                "name": "EntityCpp",
                "file": "f:ent_h",
                "language": "c++",
                "line_span": [1, 10],
                "modifiers": [],
            },
        },
        {
            "record": "node",
            "node": {
                "key": "f:edge_h",
                "kind": "file",
                "root": "r0",
                "path": "include/edge_cpp.h",
                "attrs": {"size": 100, "allocated": 4096},
            },
        },
        {
            "record": "edge",
            "edge": {
                "kind": "imports",
                "source": "f:edge_h",
                "target": "<vector>",
                "language": "cpp",
            },
        },
        {
            "record": "node",
            "node": {
                "key": "f:c_h",
                "kind": "file",
                "root": "r0",
                "path": "include/pure_c.h",
                "language": "c",
                "attrs": {"size": 80, "allocated": 4096},
            },
        },
        {"record": "summary", "summary": {"complete": True, "coverage": {}}},
    ]
    acc = GraphAccumulator()
    consumer = acc.make_stream_consumer(root_prefixes={"r0": ""})
    for line in _jsonl_bytes(records):
        consumer.on_line(line)

    # Under requested_languages=("cpp",), all 3 C++-disambiguated `.h` files stay and pure_c.h is filtered out.
    res_cpp = acc.finalize(
        served_base_path="",
        ignored_mode="exclude",
        requested_languages=("cpp",),
    )
    cpp_files: Any = res_cpp["files"]
    by_path = {f["path"]: f for f in cpp_files}
    assert set(by_path) == {"include/cpp_widget.h", "include/entity_cpp.h", "include/edge_cpp.h"}
    for info in by_path.values():
        assert info["language"] == "cpp"
        assert info["family"] == "c-cpp"
        assert info["distribution_key"] == "family:c-cpp"


def test_c_cpp_includes_cpp20_imports_cycles_and_external_deps() -> None:
    records: list[dict[str, Any]] = [
        {"record": "header", "schema": "fdu.graph/2", "inventory": {"roots": []}},
        # Files across quoted, relative, angled include/, unique suffix, C++20 modules, and cycle.
        *(
            {
                "record": "node",
                "node": {
                    "key": key,
                    "kind": "file",
                    "root": "r0",
                    "path": path,
                    "language": lang,
                    "attrs": {
                        "size": 100,
                        "allocated": 4096,
                        "code_lines": 20,
                        "physical_lines": 25,
                    },
                },
            }
            for key, path, lang in (
                ("f:app", "src/app/main.cpp", "cpp"),
                ("f:util", "src/app/util.h", "c"),
                ("f:base", "src/core/base.hpp", "cpp"),
                ("f:api", "include/mylib/api.hpp", "cpp"),
                ("f:nested_hdr", "libs/sub/include/sub/extra.hpp", "cpp"),
                ("f:nested_src", "libs/sub/src/impl.cpp", "cpp"),
                ("f:suffix_hdr", "third/vendor_api/net/sock.hpp", "cpp"),
                ("f:mod_core", "src/mymod/core.ixx", "cpp"),
                ("f:mod_part", "src/mymod/core-part.cppm", "cpp"),
                ("f:cyc_a", "src/cyc/a.hpp", "cpp"),
                ("f:cyc_b", "src/cyc/b.hpp", "cpp"),
            )
        ),
        # Edges
        *(
            {
                "record": "edge",
                "edge": {"kind": "imports", "source": src, "target": tgt, "language": lang},
            }
            for src, tgt, lang in (
                ("f:app", '"util.h"', "cpp"),
                ("f:app", '"../core/base.hpp"', "cpp"),
                ("f:app", '"../../../../etc/passwd"', "cpp"),
                ("f:app", '"./missing_local.h"', "cpp"),
                ("f:app", "<mylib/api.hpp>", "cpp"),
                ("f:app", "<net/sock.hpp>", "cpp"),
                ("f:app", "<vector>", "cpp"),
                ("f:app", "<boost/asio.hpp>", "cpp"),
                ("f:app", "<openssl/ssl.h>", "cpp"),
                ("f:app", "mymod.core", "cpp"),
                ("f:app", "std", "cpp"),
                ("f:nested_src", "<sub/extra.hpp>", "cpp"),
                ("f:nested_src", "<sys/types.h>", "c"),
                ("f:mod_core", ":part", "cpp"),
                ("f:cyc_a", '"b.hpp"', "cpp"),
                ("f:cyc_b", '"a.hpp"', "cpp"),
            )
        ),
        {"record": "summary", "summary": {"complete": True, "coverage": {}}},
    ]

    acc = GraphAccumulator()
    consumer = acc.make_stream_consumer(root_prefixes={"r0": ""})
    for line in _jsonl_bytes(records):
        consumer.on_line(line)

    res = acc.finalize(served_base_path="", ignored_mode="exclude", requested_languages=None)
    assert res["fdu_schema"] == "fdu.graph/2"
    edges = {(e["source"], e["target"]) for e in res["edges"]}  # type: ignore[index]
    assert ("src/app/main.cpp", "src/app/util.h") in edges
    assert ("src/app/main.cpp", "src/core/base.hpp") in edges
    assert ("src/app/main.cpp", "include/mylib/api.hpp") in edges
    assert ("src/app/main.cpp", "third/vendor_api/net/sock.hpp") in edges
    assert ("src/app/main.cpp", "src/mymod/core.ixx") in edges
    assert ("libs/sub/src/impl.cpp", "libs/sub/include/sub/extra.hpp") in edges
    assert ("src/mymod/core.ixx", "src/mymod/core-part.cppm") in edges
    assert ("src/cyc/a.hpp", "src/cyc/b.hpp") in edges
    assert ("src/cyc/b.hpp", "src/cyc/a.hpp") in edges

    totals: Any = res["totals"]
    assert totals["cycles"] == 1
    cycles: Any = res["cycles"]
    assert cycles[0]["files"] == ["src/cyc/a.hpp", "src/cyc/b.hpp"]

    ext = {(d["language"], d["package"]) for d in res["external_deps"]}  # type: ignore[index]
    assert ("cpp", "vector") in ext
    assert ("cpp", "boost") in ext
    assert ("cpp", "openssl") in ext
    assert ("cpp", "std") in ext
    assert ("c", "sys") in ext
    # Relative unresolved includes must not pollute external packages.
    assert not any("missing_local" in pkg or "passwd" in pkg for _, pkg in ext)


def test_c_cpp_namespace_union_macro_independent_type_resolution_and_test_roles() -> None:
    from metabrowser.builtin_plugins.code_analysis.graph_model import classify_file_role

    records: list[dict[str, Any]] = [
        {"record": "header", "schema": "fdu.graph/2", "inventory": {"roots": []}},
        {
            "record": "node",
            "node": {
                "key": "f:base",
                "kind": "file",
                "root": "r0",
                "path": "include/big_macros.hpp",
                "language": "cpp",
                "attrs": {
                    "size": 4000,
                    "allocated": 4096,
                    "code_lines": 120,
                    "physical_lines": 140,
                },
            },
        },
        # 95 macros preceding `class Base`, `union Variant`, and `namespace detail` (past 80-symbol cap!).
        *(
            {
                "record": "node",
                "node": {
                    "key": f"e:m:{i}",
                    "kind": "macro",
                    "name": f"MACRO_{i}",
                    "file": "f:base",
                    "language": "cpp",
                    "line_span": [i + 1, i + 1],
                    "modifiers": [],
                },
            }
            for i in range(95)
        ),
        {
            "record": "node",
            "node": {
                "key": "e:cls",
                "kind": "class",
                "name": "Base",
                "file": "f:base",
                "language": "cpp",
                "line_span": [100, 115],
                "modifiers": [],
            },
        },
        {
            "record": "node",
            "node": {
                "key": "e:uni",
                "kind": "union",
                "name": "Variant",
                "file": "f:base",
                "language": "cpp",
                "line_span": [116, 125],
                "modifiers": [],
            },
        },
        {
            "record": "node",
            "node": {
                "key": "e:ns",
                "kind": "namespace",
                "name": "detail",
                "file": "f:base",
                "language": "cpp",
                "line_span": [126, 138],
                "modifiers": [],
            },
        },
        {
            "record": "node",
            "node": {
                "key": "f:derived",
                "kind": "file",
                "root": "r0",
                "path": "src/derived.cpp",
                "language": "cpp",
                "attrs": {"size": 600, "allocated": 4096, "code_lines": 25, "physical_lines": 30},
            },
        },
        {
            "record": "edge",
            "edge": {
                "kind": "inherits",
                "source": "f:derived",
                "target": "detail::Base",
                "language": "cpp",
            },
        },
        {
            "record": "edge",
            "edge": {
                "kind": "inherits",
                "source": "f:derived",
                "target": "Variant",
                "language": "cpp",
            },
        },
        {"record": "summary", "summary": {"complete": True, "coverage": {}}},
    ]

    acc = GraphAccumulator()
    consumer = acc.make_stream_consumer(root_prefixes={"r0": ""})
    for line in _jsonl_bytes(records):
        consumer.on_line(line)

    res = acc.finalize(served_base_path="", ignored_mode="exclude", requested_languages=None)
    files_by_path = {f["path"]: f for f in res["files"]}  # type: ignore[index]
    base_file = files_by_path["include/big_macros.hpp"]
    # Display symbol cap remains 80, while symbol_count tracks all 98 entities.
    assert len(base_file["symbols"]) == 80
    assert base_file["symbol_count"] == 98
    # Namespace & union near the end of the file encode as barcode code 1.
    assert 1 in base_file["barcode"][-6:]

    # Both inherits edges resolve despite Base (#96) and Variant (#97) sitting past the 80-symbol cap!
    edges = {(e["source"], e["target"]): e for e in res["edges"]}  # type: ignore[index]
    assert ("src/derived.cpp", "include/big_macros.hpp") in edges
    assert edges[("src/derived.cpp", "include/big_macros.hpp")]["weight"] == 2
    assert edges[("src/derived.cpp", "include/big_macros.hpp")]["kinds"] == ["inherits"]

    # C/C++ test file role classification.
    for path in (
        "src/foo_test.c",
        "src/foo_test.cc",
        "src/foo_test.cpp",
        "src/foo_test.cxx",
        "src/foo_test.h",
        "src/foo_test.hpp",
        "src/foo_test.hxx",
        "src/foo_test.hh",
        "src/bar_unittest.c",
        "src/bar_unittest.cc",
        "src/bar_unittest.cpp",
        "src/bar_unittest.cxx",
        "src/test_engine.cpp",
        "src/test_engine.c",
    ):
        assert classify_file_role(path) == "test", path
    assert classify_file_role("src/engine.cpp") == "authored-source"
    assert classify_file_role("include/engine.hpp") == "authored-source"
