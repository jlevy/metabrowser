"""Unit and offline smoke tests for explorations/performance-loop/pulse_activity_bench.py."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from itertools import pairwise
from pathlib import Path
from types import ModuleType
from typing import Any

import jsonschema
import pytest
import yaml

from tests.required_tools import needs_git, require_node

ROOT = Path(__file__).resolve().parents[1]
LOOP = ROOT / "explorations" / "performance-loop"
BENCH_SCRIPT = LOOP / "pulse_activity_bench.py"
SCHEMA_PATH = LOOP / "experiments" / "experiment.schema.yaml"


def _load_bench_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("pulse_activity_bench", BENCH_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


BENCH = _load_bench_module()
EXPERIMENT_SCHEMA: dict[str, Any] = yaml.safe_load(SCHEMA_PATH.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# CLI argument parsing tests
# ---------------------------------------------------------------------------


def test_cli_defaults_and_flags(tmp_path: Path) -> None:
    seed = tmp_path / "seed"
    seed.mkdir()
    out_dir = tmp_path / "out"
    args = BENCH.parse_args(
        [
            "--mode",
            "backend",
            "--target",
            str(tmp_path),
            "--runs",
            "5",
            "--cache-seed",
            str(seed),
            "--live-github",
            "--viewport",
            "1600x1000",
            "--dwell-ms",
            "4500",
            "--out",
            str(out_dir),
        ]
    )
    assert args.mode == "backend"
    assert args.runs == 5
    assert args.live_github is True
    assert args.cache_seed == str(seed)
    assert args.viewport == "1600x1000"
    assert args.dwell_ms == 4500
    assert args.out == str(out_dir)


def test_cli_offline_default_and_paired_flag_validation() -> None:
    default_args = BENCH.parse_args([])
    assert default_args.mode == "all"
    assert default_args.runs == 3
    assert default_args.live_github is False
    assert default_args.viewport == "1440x900"
    assert default_args.dwell_ms == 3000

    paired_args = BENCH.parse_args(
        ["--baseline-metab", "/bin/control", "--candidate-metab", "/bin/candidate"]
    )
    assert paired_args.baseline_metab == "/bin/control"
    assert paired_args.candidate_metab == "/bin/candidate"

    with pytest.raises(SystemExit):
        BENCH.parse_args(["--baseline-metab", "/bin/control"])
    with pytest.raises(SystemExit):
        BENCH.parse_args(
            [
                "--metab",
                "/bin/single",
                "--baseline-metab",
                "/bin/control",
                "--candidate-metab",
                "/bin/candidate",
            ]
        )
    with pytest.raises(SystemExit):
        BENCH.parse_args(["--viewport", "not-a-viewport"])
    with pytest.raises(SystemExit):
        BENCH.parse_args(["--runs", "0"])


# ---------------------------------------------------------------------------
# Multi-component weighted composite score rubric tests
# ---------------------------------------------------------------------------


def test_every_rubric_metric_curve_is_smooth_and_strictly_monotonic() -> None:
    for comp_name, specs in BENCH.COMPONENT_METRICS.items():
        assert abs(sum(spec.weight for spec in specs) - 1.0) < 1e-9, comp_name
        for spec in specs:
            assert BENCH.score_metric(spec.good, spec) == 100.0, spec.name
            assert BENCH.score_metric(spec.poor, spec) == 0.0, spec.name
            if spec.curve == "higher_better":
                # Increasing value from poor -> good strictly raises score
                points = [spec.poor + (spec.good - spec.poor) * i / 5.0 for i in range(6)]
                scores = [BENCH.score_metric(v, spec) for v in points]
                for earlier, later in pairwise(scores):
                    assert earlier < later, (spec.name, scores)
            else:
                # Increasing value from good -> poor strictly lowers score
                points = [spec.good + (spec.poor - spec.good) * i / 5.0 for i in range(6)]
                scores = [BENCH.score_metric(v, spec) for v in points]
                for earlier, later in pairwise(scores):
                    assert earlier > later, (spec.name, scores)


def test_recreated_loading_has_steep_zero_tolerance_strobe_penalty() -> None:
    spec = next(
        s
        for s in BENCH.COMPONENT_METRICS["visual_stability"]
        if s.name == "recreated_loading_total"
    )
    s0 = BENCH.score_metric(0.0, spec)
    s1 = BENCH.score_metric(1.0, spec)
    s2 = BENCH.score_metric(2.0, spec)
    s7 = BENCH.score_metric(7.0, spec)
    s12 = BENCH.score_metric(12.0, spec)
    assert s0 == 100.0
    assert s0 - s1 >= 40.0  # Single strobe recreation drops score sharply
    assert s1 > s2 > s7 > s12 == 0.0


def test_weight_renormalization_with_and_without_live_github(tmp_path: Path) -> None:
    offline_metrics = {
        "recreated_loading_total": 0.0,
        "overview_git_pulse_ms": 500.0,
        "activity_dwell_first_rows_ms": 60.0,
        "warm_updates_ms": 15.0,
    }
    offline_score = BENCH.compute_weighted_score(offline_metrics)
    assert offline_score["rubric_version"] == BENCH.SCORE_RUBRIC_VERSION
    assert "provider_refresh" not in offline_score["active_weights"]
    assert abs(sum(offline_score["active_weights"].values()) - 1.0) < 1e-5
    # With provider_refresh (0.10) omitted, visual_stability (0.25 / 0.90) ~ 0.277778
    assert abs(offline_score["active_weights"]["visual_stability"] - (0.25 / 0.90)) < 1e-5

    live_metrics = {**offline_metrics, "activity_refresh_ms": 3000.0}
    live_score = BENCH.compute_weighted_score(live_metrics)
    assert "provider_refresh" in live_score["active_weights"]
    assert abs(live_score["active_weights"]["provider_refresh"] - 0.10) < 1e-5
    assert abs(sum(live_score["active_weights"].values()) - 1.0) < 1e-5

    # Custom TOML and JSON weight overrides
    toml_file = tmp_path / "weights.toml"
    toml_file.write_text("[weights]\nvisual_stability = 0.5\nbackend_serving = 0.5\n", "utf-8")
    loaded_toml = BENCH.load_weights(toml_file)
    assert loaded_toml["visual_stability"] == 0.5
    assert loaded_toml["backend_serving"] == 0.5

    json_file = tmp_path / "weights.json"
    json_file.write_text(json.dumps({"visual_stability": 0.4, "tab_responsiveness": 0.4}), "utf-8")
    loaded_json = BENCH.load_weights(json_file)
    assert loaded_json["visual_stability"] == 0.4


def test_anti_tradeoff_guard_flags_component_regression_even_when_composite_improves() -> None:
    control = BENCH.compute_weighted_score(
        {
            "recreated_loading_total": 0.0,
            "strobe_transitions_total": 0.0,
            "overview_git_pulse_ms": 5000.0,
            "activity_dwell_first_rows_ms": 900.0,
            "warm_updates_ms": 350.0,
        }
    )
    # Candidate speeds up every latency dramatically, raising overall composite score,
    # but introduces 1 RECREATED_LOADING strobe, dropping visual_stability well past > 2.0 pts.
    candidate = BENCH.compute_weighted_score(
        {
            "recreated_loading_total": 1.0,
            "strobe_transitions_total": 1.0,
            "overview_git_pulse_ms": 300.0,
            "activity_dwell_first_rows_ms": 50.0,
            "warm_updates_ms": 10.0,
        }
    )
    diff = BENCH.compare_weighted_scores(control, candidate)
    assert diff["delta"] > 0.0
    assert diff["anti_tradeoff_ok"] is False
    flagged = [reg["component"] for reg in diff["component_regressions"]]
    assert flagged == ["visual_stability"]
    assert candidate["min_component_score"] < control["components"]["visual_stability"]["score"]


def test_load_weights_rejects_unknown_negative_zero_and_non_finite_values(tmp_path: Path) -> None:
    bad_toml_cases = [
        ("unknown.toml", "[weights]\nnot_a_component = 0.5\n"),
        ("negative.toml", "[weights]\nvisual_stability = -0.1\n"),
        (
            "all_zero.toml",
            "[weights]\nvisual_stability = 0.0\noverview_landing = 0.0\n"
            "tab_responsiveness = 0.0\nbackend_serving = 0.0\nprovider_refresh = 0.0\n",
        ),
        ("nan.toml", "[weights]\nvisual_stability = nan\n"),
        ("pos_inf.toml", "[weights]\nvisual_stability = inf\n"),
        ("neg_inf.toml", "[weights]\nvisual_stability = -inf\n"),
        ("bool.toml", "[weights]\nvisual_stability = true\n"),
    ]
    for filename, content in bad_toml_cases:
        path = tmp_path / filename
        path.write_text(content, encoding="utf-8")
        with pytest.raises(ValueError):
            BENCH.load_weights(path)

    bad_json_cases = [
        ("nan.json", '{"visual_stability": NaN}'),
        ("pos_inf.json", '{"visual_stability": Infinity}'),
        ("neg_inf.json", '{"visual_stability": -Infinity}'),
        ("negative.json", '{"visual_stability": -1}'),
    ]
    for filename, content in bad_json_cases:
        path = tmp_path / filename
        path.write_text(content, encoding="utf-8")
        with pytest.raises(ValueError):
            BENCH.load_weights(path)


def test_anti_tradeoff_guard_flags_dropped_component_and_renders_cleanly() -> None:
    control = BENCH.compute_weighted_score(
        {
            "recreated_loading_total": 0.0,
            "strobe_transitions_total": 0.0,
            "warm_updates_ms": 350.0,
        }
    )
    # Candidate drops visual_stability completely while improving backend_serving.
    candidate = BENCH.compute_weighted_score({"warm_updates_ms": 10.0})
    diff = BENCH.compare_weighted_scores(control, candidate)
    assert diff["anti_tradeoff_ok"] is False
    assert diff["missing_components"] == ["visual_stability"]
    assert diff["component_deltas"]["visual_stability"] == {
        "control": control["components"]["visual_stability"]["score"],
        "candidate": None,
        "delta": None,
    }
    assert len(diff["component_regressions"]) == 1
    reg = diff["component_regressions"][0]
    assert reg["component"] == "visual_stability"
    assert reg["candidate_score"] is None
    assert reg["delta"] is None
    assert reg["reason"] == "missing_in_candidate"

    paired_result = BENCH.summarize_paired_metric("warm_updates_ms", [350.0], [10.0])
    snippet = BENCH.build_experiment_snippet(
        mode="all",
        runs=1,
        viewport="1440x900",
        browser_label="Headless Chrome",
        target_files=100,
        live_github=False,
        score_report=candidate,
        paired_results=[paired_result],
        paired_score_diff=diff,
    )
    jsonschema.validate(snippet["experiment"], EXPERIMENT_SCHEMA)
    md = BENCH.render_summary_markdown(
        {
            "paired": True,
            "mode": "all",
            "runs": 1,
            "live_github": False,
            "viewport": "1440x900",
            "dwell_ms": 3000,
            "score_comparison": diff,
            "paired_results": [paired_result],
        }
    )
    assert "visual_stability" in md
    assert "missing_in_candidate" in md


def test_etag_missing_scores_zero_and_strictly_below_304() -> None:
    def _backend_with_etag(entry: dict[str, Any]) -> dict[str, Any]:
        return {
            "post_startup_prewarm": {
                "routes": {"overview_git_pulse": {"total_to_ready_ms_median": 50.0}},
                "etag_304": {"github_activity_30d": entry},
            }
        }

    missing_etag = _backend_with_etag(
        {
            "first_status": 200,
            "etag": None,
            "bytes_200": 200_000,
            "warm_304_statuses": [],
            "warm_304_bytes": [],
        }
    )
    etag_200 = _backend_with_etag(
        {
            "first_status": 200,
            "etag": '"v1"',
            "bytes_200": 200_000,
            "warm_304_statuses": [200, 200],
            "warm_304_bytes": [200_000, 200_000],
        }
    )
    etag_304 = _backend_with_etag(
        {
            "first_status": 200,
            "etag": '"v1"',
            "bytes_200": 200_000,
            "warm_304_statuses": [304, 304],
            "warm_304_bytes": [0, 0],
        }
    )
    non_200_route = _backend_with_etag(
        {
            "first_status": 409,
            "etag": None,
            "bytes_200": 80,
            "warm_304_statuses": [],
            "warm_304_bytes": [],
        }
    )

    m_missing = BENCH.extract_rubric_metrics(missing_etag, None)
    m_200 = BENCH.extract_rubric_metrics(etag_200, None)
    m_304 = BENCH.extract_rubric_metrics(etag_304, None)
    m_409 = BENCH.extract_rubric_metrics(non_200_route, None)

    assert m_missing["etag_304_wire_savings_ratio"] == 0.0
    assert m_200["etag_304_wire_savings_ratio"] == 0.0
    assert m_304["etag_304_wire_savings_ratio"] == 1.0
    assert "etag_304_wire_savings_ratio" not in m_409

    s_missing = BENCH.compute_weighted_score(m_missing)["components"]["backend_serving"]["score"]
    s_200 = BENCH.compute_weighted_score(m_200)["components"]["backend_serving"]["score"]
    s_304 = BENCH.compute_weighted_score(m_304)["components"]["backend_serving"]["score"]
    assert s_missing <= s_200
    assert s_missing < s_304


def test_etag_304_after_gh_warm_is_incorporated_for_live_github_runs() -> None:
    backend = {
        "post_startup_prewarm": {
            "routes": {"overview_git_pulse": {"total_to_ready_ms_median": 50.0}},
            "etag_304": {
                "github_activity_30d": {
                    "first_status": 200,
                    "etag": None,
                    "bytes_200": 500,
                    "warm_304_statuses": [],
                    "warm_304_bytes": [],
                }
            },
        },
        "live_github_refreshes": {
            "etag_304_after_gh_warm": {
                "github_activity_30d": {
                    "first_status": 200,
                    "etag": '"gh-warm-1"',
                    "bytes_200": 200_000,
                    "warm_304_statuses": [304, 304, 304],
                    "warm_304_bytes": [0, 0, 0],
                },
                "github_releases": {
                    "first_status": 200,
                    "etag": '"gh-warm-2"',
                    "bytes_200": 40_000,
                    "warm_304_statuses": [304, 304, 304],
                    "warm_304_bytes": [0, 0, 0],
                },
            }
        },
    }
    metrics = BENCH.extract_rubric_metrics(backend, None)
    assert metrics["etag_304_wire_savings_ratio"] == 1.0


def test_gh_repeats_count_includes_in_flight_and_repeated_without_double_counting() -> None:
    def _live_backend(gh_report: dict[str, Any]) -> dict[str, Any]:
        return {
            "live_github_refreshes": {
                "activity_refresh": {"total_to_settled_ms": 2500.0},
                "releases_refresh": {"total_to_settled_ms": 1500.0},
                "gh_requests_report": gh_report,
            }
        }

    clean = _live_backend(
        {
            "requests": {"duplicates": {"in_flight": 0, "repeated": 0}, "peak_in_flight": 2},
            "repeats": [],
        }
    )
    in_flight_only = _live_backend(
        {
            "requests": {"duplicates": {"in_flight": 3, "repeated": 0}, "peak_in_flight": 2},
            "repeats": [
                {"asks": "gh api user", "fingerprint": "fp1", "in_flight": 3, "repeated": 0}
            ],
        }
    )
    both_uncapped = _live_backend(
        {
            "requests": {"duplicates": {"in_flight": 2, "repeated": 3}, "peak_in_flight": 2},
            "repeats": [
                {"asks": "gh api user", "fingerprint": "fp1", "in_flight": 1, "repeated": 1}
            ],
        }
    )
    repeats_fallback = _live_backend(
        {
            "requests": {"peak_in_flight": 2},
            "repeats": [
                {"asks": "gh api a", "fingerprint": "fp1", "in_flight": 2, "repeated": 1},
                {"asks": "gh api b", "fingerprint": "fp2", "in_flight": 1, "repeated": 0},
            ],
        }
    )

    m_clean = BENCH.extract_rubric_metrics(clean, None)
    m_inf = BENCH.extract_rubric_metrics(in_flight_only, None)
    m_both = BENCH.extract_rubric_metrics(both_uncapped, None)
    m_fallback = BENCH.extract_rubric_metrics(repeats_fallback, None)

    assert m_clean["gh_repeats_count"] == 0.0
    assert m_inf["gh_repeats_count"] == 3.0
    assert m_both["gh_repeats_count"] == 5.0
    assert m_fallback["gh_repeats_count"] == 4.0

    s_clean = BENCH.compute_weighted_score(m_clean)["components"]["provider_refresh"]["score"]
    s_inf = BENCH.compute_weighted_score(m_inf)["components"]["provider_refresh"]["score"]
    assert s_inf < s_clean


def test_format_paired_labels_disambiguates_colliding_metab_basenames() -> None:
    ctrl, cand = BENCH.format_paired_labels(
        "/path/to/control/bin/metab",
        "/path/to/candidate/bin/metab",
    )
    assert ctrl != cand
    assert "control/bin/metab" in ctrl
    assert "candidate/bin/metab" in cand
    assert "/path/to" not in ctrl
    assert "/path/to" not in cand

    aa_ctrl, aa_cand = BENCH.format_paired_labels(
        "/env/venv/bin/metab",
        "/env/venv/bin/metab",
    )
    assert aa_ctrl != aa_cand
    assert aa_ctrl.startswith("control")
    assert aa_cand.startswith("candidate")

    diff_ctrl, diff_cand = BENCH.format_paired_labels("/bin/metab-old", "/bin/metab-new")
    assert (diff_ctrl, diff_cand) == ("metab-old", "metab-new")


def test_wait_for_http_ready_sleeps_on_non_200_and_fails_on_timeout_or_exit() -> None:
    class _StubProc:
        def __init__(self, rc: int | None = None) -> None:
            self._rc = rc

        def poll(self) -> int | None:
            return self._rc

    # Non-200 responses must sleep between retries before succeeding on 200.
    statuses = iter([503, 500, 200])
    sleeps: list[float] = []
    clock = [0.0]

    def _sleep(dt: float) -> None:
        sleeps.append(dt)
        clock[0] += dt

    BENCH._wait_for_http_ready(
        "http://127.0.0.1:9999",
        _StubProc(None),
        timeout_s=1.0,
        poll_interval_s=0.05,
        req_fn=lambda *_a, **_kw: (next(statuses), 1.0, 0, None, {}),
        sleep_fn=_sleep,
        monotonic_fn=lambda: clock[0],
    )
    assert sleeps == [0.05, 0.05]

    # Persistent non-200 must raise RuntimeError at deadline instead of returning unhealthy server.
    sleeps_timeout: list[float] = []
    clock_timeout = [0.0]

    def _sleep_timeout(dt: float) -> None:
        sleeps_timeout.append(dt)
        clock_timeout[0] += dt

    with pytest.raises(RuntimeError, match="last_status=503"):
        BENCH._wait_for_http_ready(
            "http://127.0.0.1:9999",
            _StubProc(None),
            timeout_s=0.15,
            poll_interval_s=0.05,
            req_fn=lambda *_a, **_kw: (503, 1.0, 0, None, {}),
            sleep_fn=_sleep_timeout,
            monotonic_fn=lambda: clock_timeout[0],
        )
    assert len(sleeps_timeout) >= 2

    # Dead process fails immediately without probing HTTP.
    with pytest.raises(RuntimeError, match="exited during readiness probe"):
        BENCH._wait_for_http_ready(
            "http://127.0.0.1:9999",
            _StubProc(1),
            req_fn=lambda *_a, **_kw: pytest.fail("should not issue HTTP request to dead proc"),
        )


@pytest.mark.skipif(os.name != "posix", reason="POSIX process groups required")
def test_terminate_process_group_reaps_child_and_grandchild() -> None:
    proc = subprocess.Popen(
        ["/bin/sh", "-c", "sleep 30 & echo $!; wait"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        assert proc.stdout is not None
        grandchild_line = proc.stdout.readline().strip()
        assert grandchild_line.isdigit()
        grandchild_pid = int(grandchild_line)

        BENCH._terminate_process_group(proc, started_new_session=True, grace_s=1.0, kill_wait_s=1.0)
        assert proc.poll() is not None
        with pytest.raises(ProcessLookupError):
            os.kill(grandchild_pid, 0)
    finally:
        if proc.poll() is None:
            BENCH._terminate_process_group(
                proc, started_new_session=True, grace_s=1.0, kill_wait_s=1.0
            )
        if proc.stdout is not None:
            proc.stdout.close()
        if proc.stderr is not None:
            proc.stderr.close()


@pytest.mark.skipif(os.name != "posix", reason="POSIX startup script required")
def test_start_ephemeral_server_cleans_up_on_readiness_interrupt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_metab = tmp_path / "fake-metab"
    pid_file = tmp_path / "child.pid"
    fake_metab.write_text(
        f'#!/bin/sh\necho $$ > "{pid_file}"\n'
        "echo 'Serving repo at http://127.0.0.1:65432/view/'\n"
        "sleep 30\n",
        encoding="utf-8",
    )
    os.chmod(fake_metab, 0o700)
    work_root = tmp_path / "work"

    def _boom(*_args: Any, **_kwargs: Any) -> None:
        raise KeyboardInterrupt("simulated startup interrupt")

    monkeypatch.setattr(BENCH, "_wait_for_http_ready", _boom)
    with pytest.raises(KeyboardInterrupt):
        BENCH._start_ephemeral_server([str(fake_metab)], tmp_path, work_root)

    # Temp directory must be removed and spawned server process must be dead.
    assert list(work_root.iterdir()) == []
    child_pid = int(pid_file.read_text(encoding="utf-8").strip())
    with pytest.raises(ProcessLookupError):
        os.kill(child_pid, 0)


def test_probe_script_nonblocking_fetch_parse_and_drain() -> None:
    node = require_node()
    probe_path = LOOP / "pulse-activity-probe.mjs"
    syntax = subprocess.run([node, "--check", str(probe_path)], capture_output=True, text=True)
    assert syntax.returncode == 0, syntax.stderr

    # Extract PROBE_SCRIPT and verify patchedFetch returns resp before cloned.json() resolves,
    # while drainAndSnapshot() waits for rec.summary to populate.
    driver = """
import fs from "node:fs";
import vm from "node:vm";

const src = fs.readFileSync(process.argv[1], "utf8");
const m = src.match(/const PROBE_SCRIPT = `([\\s\\S]*?)`;\\n/);
if (!m) throw new Error("PROBE_SCRIPT not found");
const probeCode = m[1].replace(/\\\\`/g, "`").replace(/\\\\\\\\s\\+/g, "\\\\s+");

let resolveJson;
const slowJson = new Promise((r) => { resolveJson = r; });
const fakeResp = {
  status: 200,
  headers: { get: (k) => (k.toLowerCase() === "content-type" ? "application/json" : null) },
  clone: () => ({ json: () => slowJson }),
};

const sandbox = {
  window: {},
  document: {
    documentElement: null,
    addEventListener: () => {},
    getElementById: () => null,
    querySelector: () => null,
    querySelectorAll: () => [],
  },
  Element: { prototype: { replaceChildren: () => {} } },
  MutationObserver: class { observe() {} },
  PerformanceObserver: class { observe() {} },
  performance: { now: () => 10.0 },
  requestAnimationFrame: () => 1,
  setTimeout,
  clearTimeout,
};
sandbox.window = sandbox;
sandbox.fetch = async () => fakeResp;

vm.runInNewContext(probeCode, sandbox);
const returned = await sandbox.window.fetch("http://127.0.0.1:9999/api/updates?window=30d");
if (returned !== fakeResp) throw new Error("patchedFetch did not return original response");
const beforeDrain = sandbox.window.__pulseBenchProbe.snapshot().fetches[0].summary;
if (beforeDrain !== null) throw new Error("summary populated before async JSON resolved");

setTimeout(() => resolveJson({ state: "current", refreshing: false, rows: [1, 2, 3] }), 25);
const drained = await sandbox.window.__pulseBenchProbe.drainAndSnapshot(2000);
const summary = drained.fetches[0].summary;
if (!summary || summary.state !== "current" || summary.rows !== 3) {
  throw new Error("drainAndSnapshot did not capture async summary: " + JSON.stringify(summary));
}
process.stdout.write("OK");
"""
    res = subprocess.run(
        [node, "--input-type=module", "-e", driver, str(probe_path)],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert res.returncode == 0, f"stdout={res.stdout}\nstderr={res.stderr}"
    assert res.stdout == "OK"


# ---------------------------------------------------------------------------
# Chrome trace analysis & paired statistical rollup tests
# ---------------------------------------------------------------------------


def test_chrome_analyzer_detects_strobes_reparenting_cls_duplicates_and_304_savings() -> None:
    raw_scenario = {
        "mode": "dwell_click_activity",
        "probe": {
            "marks": [
                {"name": "overview_tabs_present", "t": 120.0},
                {"name": "click_activity", "t": 3120.0},
            ],
            "domClicks": [{"t": 3125.0, "tab": "activity"}],
            "replaceEvents": [
                {
                    "t": 3300.0,
                    "target": "folder-activity-state-slot",
                    "oldLoadingIds": [10],
                    "newLoadingIds": [11],
                    "recreatedLoading": True,
                },
                {
                    "t": 3350.0,
                    "target": "folder-activity-state-slot",
                    "oldLoadingIds": [11],
                    "newLoadingIds": [11],
                    "recreatedLoading": False,
                },
            ],
            "layoutShifts": [
                {"t": 800.0, "value": 0.012, "sources": ["section.folder-overview-panel"]},
                {"t": 4500.0, "value": 0.045, "sources": ["div.folder-activity-feed-list-host"]},
            ],
            "heightTimeline": [
                {
                    "t": 200.0,
                    "tab": "overview",
                    "readmeTop": 600.0,
                    "ovRecentRows": 0,
                    "actRows": 0,
                },
                {
                    "t": 810.0,
                    "tab": "overview",
                    "readmeTop": 725.0,
                    "ovRecentRows": 5,
                    "actRows": 0,
                },
                {
                    "t": 3210.0,
                    "tab": "activity",
                    "readmeTop": None,
                    "ovRecentRows": 5,
                    "actRows": 50,
                },
            ],
            "visibleLoadingFrames": [
                # Legitimate initial Overview hidden -> visible reveal (0 strobes)
                {
                    "t": 150.0,
                    "tab": None,
                    "items": [{"id": 1, "cls": "repo-pulse-loading", "vis": "hidden", "h": 168}],
                },
                {
                    "t": 210.0,
                    "tab": "overview",
                    "items": [{"id": 1, "cls": "repo-pulse-loading", "vis": "visible", "h": 168}],
                },
                {
                    "t": 410.0,
                    "tab": "overview",
                    "items": [{"id": 1, "cls": "repo-pulse-loading", "vis": "visible", "h": 168}],
                },
                # Activity loading box: visible at 144px, CSS shrinks to 120px, reparent/replace hides then flashes back -> 1 strobe + 24px shift!
                {
                    "t": 3180.0,
                    "tab": "activity",
                    "items": [
                        {"id": 10, "cls": "folder-activity-loading", "vis": "visible", "h": 144}
                    ],
                },
                {
                    "t": 3200.0,
                    "tab": "activity",
                    "items": [
                        {"id": 10, "cls": "folder-activity-loading", "vis": "visible", "h": 120}
                    ],
                },
                {
                    "t": 3250.0,
                    "tab": "activity",
                    "items": [
                        {"id": 11, "cls": "folder-activity-loading", "vis": "hidden", "h": 120}
                    ],
                },
                {
                    "t": 3305.0,
                    "tab": "activity",
                    "items": [
                        {"id": 11, "cls": "folder-activity-loading", "vis": "visible", "h": 120}
                    ],
                },
            ],
            "fetches": [
                {
                    "url": "http://127.0.0.1:9999/api/git/pulse?window=all&scope=default&include_churn=0",
                    "method": "GET",
                    "startMs": 130.0,
                    "endMs": 780.0,
                    "durationMs": 650.0,
                    "status": 200,
                    "summary": {"progress": "ready"},
                },
                {
                    "url": "http://127.0.0.1:9999/api/updates?window=30d&scope=default",
                    "method": "GET",
                    "startMs": 900.0,
                    "endMs": 950.0,
                    "durationMs": 50.0,
                    "status": 200,
                    "summary": {"sources": ["commits:ready", "github-activity:stale"]},
                },
                {
                    "url": "http://127.0.0.1:9999/api/plugin/github/activity?window=30d",
                    "method": "GET",
                    "startMs": 1400.0,
                    "endMs": 1420.0,
                    "durationMs": 20.0,
                    "status": 200,
                    "summary": {"state": "stale", "refreshing": False},
                },
                # Duplicate back-to-back /api/updates after click while github-activity still stale
                {
                    "url": "http://127.0.0.1:9999/api/updates?window=30d&scope=default",
                    "method": "GET",
                    "startMs": 3140.0,
                    "endMs": 3200.0,
                    "durationMs": 60.0,
                    "status": 200,
                    "summary": {"sources": ["commits:ready", "github-activity:stale"]},
                },
                {
                    "url": "http://127.0.0.1:9999/api/updates?window=30d&scope=default",
                    "method": "GET",
                    "startMs": 3210.0,
                    "endMs": 3270.0,
                    "durationMs": 60.0,
                    "status": 200,
                    "summary": {"sources": ["commits:ready", "github-activity:stale"]},
                },
                {
                    "url": "http://127.0.0.1:9999/api/plugin/github/activity?window=30d",
                    "method": "GET",
                    "startMs": 3500.0,
                    "endMs": 3504.0,
                    "durationMs": 4.0,
                    "status": 304,
                    "summary": None,
                },
                {
                    "url": "http://127.0.0.1:9999/api/plugin/github/activity?window=30d",
                    "method": "GET",
                    "startMs": 4400.0,
                    "endMs": 4415.0,
                    "durationMs": 15.0,
                    "status": 200,
                    "summary": {"state": "current", "refreshing": False},
                },
            ],
        },
        "network": [
            {
                "url": "http://127.0.0.1:9999/api/plugin/github/activity?window=30d",
                "status": 200,
                "encodedDataLength": 200_000,
            },
            {
                "url": "http://127.0.0.1:9999/api/plugin/github/activity?window=30d",
                "status": 304,
                "encodedDataLength": 0,
            },
        ],
        "exceptions": [],
        "consoleErrors": [],
    }

    summary = BENCH.analyze_chrome_scenario(raw_scenario)
    assert summary["recreated_loading"] == 1
    assert summary["strobe_transitions"] == 1
    assert summary["css_height_shift_px"] == 24.0
    assert summary["readme_jump_px"] == 125.0
    assert summary["cls_by_tab"] == {"overview": 0.012, "activity": 0.045}
    assert summary["max_tab_cls"] == 0.045
    assert summary["breathing_span_ms"] == 200.0
    assert summary["overview_git_pulse_ms"] == 780.0
    assert summary["overview_recent_activity_ms"] == 810.0
    assert summary["activity_first_rows_ms"] == 85.0
    assert summary["activity_settled_ms"] == 1290.0
    assert summary["duplicate_updates_count"] == 1
    assert summary["idle_prefetch_hit_rate"] == 0.5  # updates + github/activity hit before click
    assert summary["not_modified_304_count"] == 1
    assert summary["wire_bytes_saved"] == 200_000


def test_paired_metric_rollup_and_experiment_schema_validation() -> None:
    non_overlapping = BENCH.summarize_paired_metric(
        "warm_updates_ms", [230.0, 235.5, 240.0], [18.0, 20.5, 22.0]
    )
    assert non_overlapping["control_median"] == 235.5
    assert non_overlapping["candidate_median"] == 20.5
    assert non_overlapping["control_range"] == [230.0, 240.0]
    assert non_overlapping["candidate_range"] == [18.0, 22.0]
    assert non_overlapping["overlapping"] is False
    assert non_overlapping["change_pct"] < -90.0

    overlapping = BENCH.summarize_paired_metric("noisy_ms", [10.0, 20.0, 30.0], [15.0, 18.0, 25.0])
    assert overlapping["overlapping"] is True

    score = BENCH.compute_weighted_score(
        {"warm_updates_ms": 20.5, "post_prewarm_pulse_all_ms": 14.6}
    )
    diag_obs = BENCH.build_diagnostic_observations(None, None, score, condition="candidate", runs=3)
    diag_snippet = BENCH.build_experiment_snippet(
        mode="backend",
        runs=3,
        viewport="1440x900",
        browser_label="None, loopback HTTP only",
        target_files=100,
        live_github=False,
        score_report=score,
        observations=diag_obs,
    )
    jsonschema.validate(diag_snippet["experiment"], EXPERIMENT_SCHEMA)

    paired_snippet = BENCH.build_experiment_snippet(
        mode="backend",
        runs=3,
        viewport="1440x900",
        browser_label="None, loopback HTTP only",
        target_files=100,
        live_github=False,
        score_report=score,
        paired_results=[non_overlapping],
        paired_score_diff=BENCH.compare_weighted_scores(score, score),
    )
    jsonschema.validate(paired_snippet["experiment"], EXPERIMENT_SCHEMA)


# ---------------------------------------------------------------------------
# Offline synthetic Git repository backend smoke test
# ---------------------------------------------------------------------------


def _git(repo: Path, *args: str) -> None:
    env = {
        **{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "Bench Tester",
        "GIT_AUTHOR_EMAIL": "bench@example.com",
        "GIT_COMMITTER_NAME": "Bench Tester",
        "GIT_COMMITTER_EMAIL": "bench@example.com",
    }
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, env=env)


@needs_git
def test_offline_backend_smoke_against_synthetic_git_repo(tmp_path: Path) -> None:
    repo = tmp_path / "demo-repo"
    repo.mkdir()
    (repo / "README.md").write_text("# Demo\n\nSynthetic benchmark fixture.\n", encoding="utf-8")
    (repo / "app.py").write_text("def run() -> int:\n    return 1\n", encoding="utf-8")
    _git(repo, "init", "-q", "--initial-branch=main", ".")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "Initial commit")
    (repo / "app.py").write_text("def run() -> int:\n    return 2\n", encoding="utf-8")
    _git(repo, "add", "app.py")
    _git(repo, "commit", "-q", "-m", "Update app")
    _git(repo, "tag", "v0.1.0")

    # Seed cache directory must remain strictly untouched (read-only copy semantics)
    cache_seed = tmp_path / "cache-seed"
    cache_seed.mkdir()
    sentinel = cache_seed / "sentinel.txt"
    sentinel.write_text("immutable-seed\n", encoding="utf-8")
    before_entries = sorted(p.name for p in cache_seed.iterdir())

    out_dir = tmp_path / "bench-out"
    rc = BENCH.main(
        [
            "--mode",
            "backend",
            "--target",
            str(repo),
            "--runs",
            "1",
            "--prewarm-wait-s",
            "0.1",
            "--cache-seed",
            str(cache_seed),
            "--out",
            str(out_dir),
        ]
    )
    assert rc == 0

    # Verify read-only seed preservation and ephemeral cleanup
    assert sorted(p.name for p in cache_seed.iterdir()) == before_entries
    assert sentinel.read_text(encoding="utf-8") == "immutable-seed\n"
    assert not (out_dir / "_ephemeral").exists()

    summary_json = out_dir / "summary.json"
    summary_md = out_dir / "summary.md"
    snippet_yaml = out_dir / "experiment-snippet.yaml"
    assert summary_json.is_file()
    assert summary_md.is_file()
    assert snippet_yaml.is_file()

    summary = json.loads(summary_json.read_text(encoding="utf-8"))
    assert summary["mode"] == "backend"
    assert summary["live_github"] is False
    assert summary["rubric_version"] == BENCH.SCORE_RUBRIC_VERSION
    assert 0.0 <= summary["score"]["weighted_score"] <= 100.0
    assert "backend_serving" in summary["score"]["components"]
    assert "provider_refresh" not in summary["score"]["components"]
    assert summary["backend"]["cold_empty_cache"]["overview_git_pulse"]["final_status"] == 200
    assert summary["backend"]["warm_in_process"]["overview_updates_limit50"]["final_status"] == 200

    snippet = yaml.safe_load(snippet_yaml.read_text(encoding="utf-8"))
    jsonschema.validate(snippet["experiment"], EXPERIMENT_SCHEMA)
