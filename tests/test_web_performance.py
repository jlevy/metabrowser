"""Contract tests for the reusable browser-performance gate."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from devtools.web_performance import (
    blocking_issues,
    budget_issues,
    load_performance_config,
    nearest_rank_percentile,
    series_budget_issues,
    validity_issues,
)

ROOT = Path(__file__).resolve().parents[1]
BUDGETS = ROOT / "explorations" / "performance-loop" / "performance-budgets.toml"


def _valid_run(**overrides: object) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "animation_frame_max_ms": 80,
        "animation_frame_blocking_ms_max": 30,
        "animation_frames_over_200ms": 0,
        "animation_frames_blocking_over_200ms": 0,
        "cls": 0.01,
        "collapsed_diff_rows_materialized": 0,
        "commit": "abc1234",
        "corpus": "test-corpus",
        "dom_nodes": 5000,
        "dirty": False,
        "ever_hidden": False,
        "fcp_ms": 150,
        "fetch_aborts": 0,
        "fetch_http_4xx": 0,
        "fetch_http_5xx": 0,
        "fetch_network_errors": 0,
        "fetches_in_flight": 0,
        "fetches_in_flight_max": 2,
        "fetches_in_flight_max_by_key": {"/api/tree": 2},
        "fetch_concurrency_keys_overflowed": 0,
        "file_catalog_incomplete": 0,
        "first_row_ms": 300,
        "files": 100,
        "frame_missing_px": 0,
        "interaction_max_ms": 90,
        "interaction_input_coverage_pct": 90,
        "interaction_inputs": 6,
        "interactions": 3,
        "inventory_delivery_max_ms": 8,
        "inventory_delivery_attribution_missing": 0,
        "inventory_delivery_work_pct": 0.2,
        "index_status_at_probe": "done",
        "harness_version": 12,
        "labels_overflowed": 0,
        "lcp_ms": 900,
        "long_task_max_ms": 80,
        "long_task_max_ms_first_5s": 70,
        "long_tasks_over_200ms": 0,
        "main_thread_blocked_pct": 1.2,
        "measurement_valid": True,
        "performance_profile_schema": "web-performance-profile/v1",
        "page_exceptions": 0,
        "rendered_preview_errors": 0,
        "reserved_region_shift_px": 0,
        "recorded_at": "2026-08-23T12:00:00+00:00",
        "resource_timing_buffer_full": 0,
        "responsiveness_source": "navigation-profiler",
        "shell_tools_missing": 0,
        "startup_script_requests": 22,
        "startup_script_transfer_kb": 154,
        "startup_style_server_ms_max": 24,
        "tree_region_repaints": 1,
        "unsupported": None,
        "visibility_state": "visible",
        "vitals_source": "navigation-profiler",
        "viewport_h": 900,
        "viewport_w": 1280,
    }
    payload.update(overrides)
    return payload


def test_visible_navigation_profile_with_interactions_is_admissible() -> None:
    config = load_performance_config(BUDGETS)

    assert validity_issues(_valid_run(), config) == []
    assert budget_issues(_valid_run(), config) == []


def test_hidden_late_or_interaction_free_records_are_invalid() -> None:
    config = load_performance_config(BUDGETS)
    payload = _valid_run(
        ever_hidden=True,
        interaction_input_coverage_pct=0,
        interaction_inputs=0,
        measurement_valid=False,
        performance_profile_schema=None,
        responsiveness_source="late-buffer",
        vitals_source="late-buffer",
        visibility_state="hidden",
    )

    codes = {issue.code for issue in validity_issues(payload, config)}

    assert {
        "profile-schema",
        "late-profiler",
        "late-vitals",
        "not-visible-throughout",
        "insufficient-interactions",
        "interaction-coverage",
    } <= codes


def test_one_early_click_cannot_claim_whole_load_responsiveness() -> None:
    config = load_performance_config(BUDGETS)

    codes = {
        issue.code
        for issue in validity_issues(
            _valid_run(interaction_input_coverage_pct=0, interaction_inputs=1), config
        )
    }

    assert {"insufficient-interactions", "interaction-coverage"} <= codes


def test_multisecond_freeze_is_a_blocking_budget_failure() -> None:
    config = load_performance_config(BUDGETS)
    issues = budget_issues(
        _valid_run(
            animation_frame_max_ms=6393,
            animation_frame_blocking_ms_max=6200,
            animation_frames_over_200ms=3,
            animation_frames_blocking_over_200ms=3,
            long_task_max_ms=6393,
            long_tasks_over_200ms=3,
            main_thread_blocked_pct=55.3,
        ),
        config,
    )

    blocking_metrics = {issue.metric for issue in blocking_issues(issues)}

    assert {
        "animation_frame_blocking_ms_max",
        "animation_frames_blocking_over_200ms",
        "long_task_max_ms",
        "long_tasks_over_200ms",
        "main_thread_blocked_pct",
    } <= blocking_metrics


def test_event_storm_is_blocking_even_when_no_single_task_crosses_200_ms() -> None:
    config = load_performance_config(BUDGETS)
    issues = budget_issues(
        _valid_run(
            inventory_delivery_max_ms=48,
            inventory_delivery_work_pct=18,
            long_task_max_ms=48,
            long_tasks_over_200ms=0,
            main_thread_blocked_pct=0,
        ),
        config,
    )

    assert {issue.metric for issue in blocking_issues(issues)} == {"inventory_delivery_work_pct"}


def test_missing_inventory_attribution_cannot_report_a_good_zero() -> None:
    config = load_performance_config(BUDGETS)
    issues = budget_issues(_valid_run(inventory_delivery_attribution_missing=1), config)

    assert {issue.metric for issue in blocking_issues(issues)} == {
        "inventory_delivery_attribution_missing"
    }


def test_known_roadmap_debt_is_reported_without_blocking_unrelated_work() -> None:
    config = load_performance_config(BUDGETS)
    issues = budget_issues(
        _valid_run(frame_missing_px=532, reserved_region_shift_px=23, tree_region_repaints=2),
        config,
    )

    assert {issue.metric for issue in issues} >= {
        "frame_missing_px",
        "reserved_region_shift_px",
        "tree_region_repaints",
    }
    assert blocking_issues(issues) == []


def test_missing_required_metric_invalidates_the_record() -> None:
    config = load_performance_config(BUDGETS)
    payload = _valid_run()
    del payload["long_task_max_ms"]

    issues = budget_issues(payload, config)

    assert any(issue.code == "metric-missing" for issue in blocking_issues(issues))


def test_missing_retention_provenance_invalidates_the_record() -> None:
    config = load_performance_config(BUDGETS)
    payload = _valid_run()
    del payload["labels_overflowed"]

    codes = {issue.code for issue in validity_issues(payload, config)}

    assert "attribution-retention-missing" in codes


def test_fetch_concurrency_attribution_must_be_complete() -> None:
    config = load_performance_config(BUDGETS)
    missing = _valid_run()
    del missing["fetch_concurrency_keys_overflowed"]

    missing_codes = {issue.code for issue in validity_issues(missing, config)}
    overflow_codes = {
        issue.code
        for issue in validity_issues(
            _valid_run(fetch_concurrency_keys_overflowed=1),
            config,
        )
    }

    assert "fetch-concurrency-retention-missing" in missing_codes
    assert "fetch-concurrency-retention-overflow" in overflow_codes


def test_missing_run_provenance_invalidates_the_record() -> None:
    config = load_performance_config(BUDGETS)
    payload = _valid_run(commit="")

    issues = validity_issues(payload, config)

    assert any(issue.code == "provenance-missing" and "commit" in issue.message for issue in issues)


def test_resource_timing_overflow_invalidates_network_totals() -> None:
    config = load_performance_config(BUDGETS)

    codes = {
        issue.code for issue in validity_issues(_valid_run(resource_timing_buffer_full=1), config)
    }

    assert "resource-retention-overflow" in codes


def test_fetch_failures_gate_while_abort_semantics_stay_visible() -> None:
    config = load_performance_config(BUDGETS)

    failure_issues = budget_issues(_valid_run(fetch_network_errors=1), config)
    abort_issues = budget_issues(_valid_run(fetch_aborts=1), config)

    assert {issue.metric for issue in blocking_issues(failure_issues)} == {"fetch_network_errors"}
    assert {issue.metric for issue in abort_issues} == {"fetch_aborts"}
    assert blocking_issues(abort_issues) == []


def test_rendered_errors_and_page_exceptions_are_blocking_failures() -> None:
    config = load_performance_config(BUDGETS)
    issues = budget_issues(
        _valid_run(page_exceptions=8, rendered_preview_errors=1),
        config,
    )

    assert {issue.metric for issue in blocking_issues(issues)} == {
        "page_exceptions",
        "rendered_preview_errors",
    }


def test_eager_plugin_waterfall_is_a_blocking_budget_failure() -> None:
    config = load_performance_config(BUDGETS)
    issues = budget_issues(
        _valid_run(startup_script_requests=74, startup_script_transfer_kb=337), config
    )

    assert {issue.metric for issue in blocking_issues(issues)} == {
        "startup_script_requests",
    }
    assert "startup_script_transfer_kb" in {issue.metric for issue in issues}


def test_eager_shell_tools_or_missing_deferred_tools_fail() -> None:
    # The folder shell's 20 startup scripts with the 13 shell-tools scripts made eager
    # again, measured with devtools/check_startup_scripts.py on 2026-11-12: 178,592 and
    # 98,967 bytes, 271 KB together.
    config = load_performance_config(BUDGETS)
    issues = budget_issues(
        _valid_run(
            shell_tools_missing=1,
            startup_script_requests=33,
            startup_script_transfer_kb=271,
        ),
        config,
    )

    assert {issue.metric for issue in blocking_issues(issues)} == {
        "shell_tools_missing",
        "startup_script_requests",
    }
    assert "startup_script_transfer_kb" in {issue.metric for issue in issues}


def test_slow_render_blocking_stylesheet_server_work_fails() -> None:
    config = load_performance_config(BUDGETS)
    issues = budget_issues(_valid_run(startup_style_server_ms_max=76), config)

    assert {issue.metric for issue in blocking_issues(issues)} == {"startup_style_server_ms_max"}


def test_incomplete_deferred_file_catalog_fails() -> None:
    config = load_performance_config(BUDGETS)

    issues = budget_issues(_valid_run(file_catalog_incomplete=1), config)

    assert {issue.metric for issue in blocking_issues(issues)} == {"file_catalog_incomplete"}


def test_first_row_series_tail_gate_passes_isolated_vm_outlier_and_fails_real_regressions() -> None:
    config = load_performance_config(BUDGETS)

    # Single-run budget_issues emits a non-blocking series-tail-exceedance for first_row_ms.
    single = budget_issues(_valid_run(first_row_ms=598), config)
    assert [issue.code for issue in single] == ["series-tail-exceedance"]
    assert blocking_issues(single) == []

    # Shared-VM campaign shape matching exp-153: median 158 vs 165 ms, p95 271 vs 285 ms,
    # and 1 isolated 598 ms host-stall outlier out of 20 runs passes the prospective gate.
    control_runs = [_valid_run(first_row_ms=165) for _ in range(18)] + [
        _valid_run(first_row_ms=285),
        _valid_run(first_row_ms=310),
    ]
    candidate_runs = [_valid_run(first_row_ms=158) for _ in range(18)] + [
        _valid_run(first_row_ms=271),
        _valid_run(first_row_ms=598),
    ]
    issues = series_budget_issues(candidate_runs, config, control_runs=control_runs)
    assert blocking_issues(issues) == []
    assert nearest_rank_percentile([float(r["first_row_ms"]) for r in candidate_runs], 95.0) == 271

    # Multiple arms breaching 350 ms (2/20 = 10% -> p95 > 350 ms) still fails.
    two_breaches = [
        *candidate_runs[:-2],
        _valid_run(first_row_ms=410),
        _valid_run(first_row_ms=598),
    ]
    p95_issues = series_budget_issues(two_breaches, config, control_runs=control_runs)
    assert {issue.code for issue in blocking_issues(p95_issues)} == {"series-p95-exceeded"}

    # Median regression above 350 ms fails both median and p95.
    slow_median = [_valid_run(first_row_ms=360) for _ in range(20)]
    med_issues = series_budget_issues(slow_median, config, control_runs=control_runs)
    assert {"series-median-exceeded", "series-p95-exceeded", "series-paired-ratio-exceeded"} <= {
        issue.code for issue in blocking_issues(med_issues)
    }

    # Paired regression above 1.3x fails even while staying below 350 ms absolute.
    regressed_paired = [_valid_run(first_row_ms=240) for _ in range(20)]
    paired_issues = series_budget_issues(regressed_paired, config, control_runs=control_runs)
    assert {issue.code for issue in blocking_issues(paired_issues)} == {
        "series-paired-ratio-exceeded"
    }

    # On small local runs (n = 3), nearest-rank p95 equals max, so 1/3 at 598 ms fails.
    small_control = [_valid_run(first_row_ms=165) for _ in range(3)]
    small_candidate = [
        _valid_run(first_row_ms=158),
        _valid_run(first_row_ms=160),
        _valid_run(first_row_ms=598),
    ]
    small_issues = series_budget_issues(small_candidate, config, control_runs=small_control)
    assert {issue.code for issue in blocking_issues(small_issues)} == {"series-p95-exceeded"}


def test_series_tail_edge_cases_and_config_validation(tmp_path: Path) -> None:
    config = load_performance_config(BUDGETS)

    # Empty candidate list produces no crash and no issues; nearest_rank_percentile rejects empty.
    assert series_budget_issues([], config, control_runs=[_valid_run(first_row_ms=160)]) == []
    with pytest.raises(ValueError, match="at least one value"):
        nearest_rank_percentile([], 95.0)

    # n=1 works cleanly.
    assert (
        blocking_issues(
            series_budget_issues(
                [_valid_run(first_row_ms=180)],
                config,
                control_runs=[_valid_run(first_row_ms=160)],
            )
        )
        == []
    )
    assert {
        issue.code
        for issue in blocking_issues(
            series_budget_issues(
                [_valid_run(first_row_ms=400)],
                config,
                control_runs=[_valid_run(first_row_ms=160)],
            )
        )
    } == {"series-median-exceeded", "series-p95-exceeded", "series-paired-ratio-exceeded"}

    # Zero control values and zero control median never divide by zero.
    zero_controls = [_valid_run(first_row_ms=0) for _ in range(3)]
    assert (
        blocking_issues(
            series_budget_issues(
                [_valid_run(first_row_ms=200) for _ in range(3)],
                config,
                control_runs=zero_controls,
            )
        )
        == []
    )
    mixed_zero_controls = [
        _valid_run(first_row_ms=0),
        _valid_run(first_row_ms=100),
        _valid_run(first_row_ms=100),
    ]
    mixed_issues = series_budget_issues(
        [_valid_run(first_row_ms=200) for _ in range(3)],
        config,
        control_runs=mixed_zero_controls,
    )
    assert {issue.code for issue in blocking_issues(mixed_issues)} == {
        "series-paired-ratio-exceeded"
    }
    assert any("condition median ratio" in issue.message for issue in mixed_issues)

    # Unequal condition lengths use condition median ratio cleanly.
    unequal_issues = series_budget_issues(
        [_valid_run(first_row_ms=220) for _ in range(4)],
        config,
        control_runs=[_valid_run(first_row_ms=150) for _ in range(3)],
    )
    assert {issue.code for issue in blocking_issues(unequal_issues)} == {
        "series-paired-ratio-exceeded"
    }
    assert any("condition median ratio" in issue.message for issue in unequal_issues)

    # Differing missing indices in same-length lists must NOT misalign elementwise pairs.
    cand_missing = [
        _valid_run(first_row_ms=None),
        _valid_run(first_row_ms=100),
        _valid_run(first_row_ms=200),
    ]
    ctrl_missing = [
        _valid_run(first_row_ms=200),
        _valid_run(first_row_ms=100),
        _valid_run(first_row_ms=None),
    ]
    # Elementwise zip of non-nulls would pair (100/200=0.5, 200/100=2.0) -> median 1.25;
    # condition median ratio is 150/150 = 1.0 (never silently misaligned).
    misaligned = series_budget_issues(cand_missing, config, control_runs=ctrl_missing)
    assert [issue.code for issue in misaligned] == ["metric-missing"]

    # Reject p95_maximum and paired_ratio_maximum when aggregation is every_run.
    base_toml = BUDGETS.read_text(encoding="utf-8")
    bad_p95 = tmp_path / "bad-p95.toml"
    bad_p95.write_text(
        base_toml.replace(
            "[metrics.long_task_max_ms]\n",
            "[metrics.long_task_max_ms]\np95_maximum = 200\n",
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="p95_maximum is only valid when aggregation"):
        load_performance_config(bad_p95)

    bad_ratio = tmp_path / "bad-ratio.toml"
    bad_ratio.write_text(
        base_toml.replace(
            "[metrics.long_task_max_ms]\n",
            "[metrics.long_task_max_ms]\npaired_ratio_maximum = 1.3\n",
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="paired_ratio_maximum is only valid when aggregation"):
        load_performance_config(bad_ratio)
