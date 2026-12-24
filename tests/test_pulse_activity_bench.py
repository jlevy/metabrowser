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

from tests.required_tools import needs_git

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
