"""Repeatable visual, frontend, and backend benchmark suite for Pulse, Activity, and Contributors.

Measures three dimensions on any local Git repository checkout served via ephemeral ``metab``
processes with isolated ``0o700`` cache directories:

1. **Backend caching and serving** (``navigation_api`` and ``provider``): cold server
   (immediate and post-startup-prewarm) vs warm in-process latencies, payload sizes,
   ``If-None-Match`` ``304 Not Modified`` wire savings, and opt-in ``--live-github``
   ``POST /api/plugin/github/*-refresh`` plus ``gh-requests`` diagnostics.
2. **Visual performance and flicker** (``browser_rendering`` via ``pulse-activity-probe.mjs``):
   ``RECREATED_LOADING`` count, ``rAF`` ``visible -> hidden -> visible`` strobe transitions,
   visible breathing-box span, Overview README vertical jump, per-tab CLS, and CSS late-load
   loading-box height shifts.
3. **Frontend navigation and upfront preloading** (``browser_navigation``): Overview landing
   timings, dwell-then-click ``Activity (Y)`` / ``Pulse (L)`` / ``Contributors (C)`` and direct
   ``/view/#activity`` latencies, duplicate ``/api/updates`` detection, idle-prefetch hit rate,
   and ``304`` wire bytes saved.

Rolls all active dimensions into a transparent, versioned multi-component weighted composite
score (``SCORE_RUBRIC_VERSION = 1``, ``0-100``, higher is better) with smooth monotonic curves,
automatic weight re-normalization when optional regimes (such as ``--live-github``) are omitted,
and an anti-tradeoff component regression guard in paired ``--baseline-metab`` vs
``--candidate-metab`` mode.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import math
import os
import platform
import re
import shutil
import signal
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from typing import Any, Literal, cast

import yaml

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
PROBE_SCRIPT = HERE / "pulse-activity-probe.mjs"
SERVING_RE = re.compile(r"^Serving .* at http://127\.0\.0\.1:(\d+)/view/", re.MULTILINE)

# Bump whenever metric curves, thresholds, or default component weights change so historical
# composite scores never mix incomparable rubrics.
SCORE_RUBRIC_VERSION = 1

# Component regression threshold (points on the 0-100 scale) for the paired anti-tradeoff guard:
# a candidate that drops any component by more than this margin is flagged even if its overall
# composite score improves.
COMPONENT_REGRESSION_THRESHOLD = 2.0

DEFAULT_COMPONENT_WEIGHTS: dict[str, float] = {
    "visual_stability": 0.25,
    "overview_landing": 0.20,
    "tab_responsiveness": 0.25,
    "backend_serving": 0.20,
    "provider_refresh": 0.10,
}

CurveKind = Literal["log_range", "log_zero", "higher_better"]


@dataclass(frozen=True, slots=True)
class MetricSpec:
    """One scored metric inside a rubric component."""

    name: str
    weight: float
    unit: str
    curve: CurveKind
    good: float
    poor: float
    steepness: float = 0.0
    description: str = ""


# Version 1 rubric specifications. Within each component, sub-weights sum to 1.0.
# Every curve is smooth and strictly monotonic between `good` (100.0) and `poor` (0.0).
COMPONENT_METRICS: dict[str, tuple[MetricSpec, ...]] = {
    "visual_stability": (
        MetricSpec(
            name="recreated_loading_total",
            weight=0.30,
            unit="count",
            curve="log_zero",
            good=0.0,
            poor=12.0,
            steepness=6.0,
            description="Total loading-node destructions/recreations (RECREATED_LOADING) across scenarios.",
        ),
        MetricSpec(
            name="strobe_transitions_total",
            weight=0.20,
            unit="count",
            curve="log_zero",
            good=0.0,
            poor=20.0,
            steepness=2.0,
            description="Total rAF visible->hidden->visible loading-box strobe flashes across scenarios.",
        ),
        MetricSpec(
            name="breathing_span_ms",
            weight=0.15,
            unit="ms",
            curve="log_zero",
            good=0.0,
            poor=6000.0,
            steepness=0.004,
            description="Median visible loading breathing-box span across cold/stale scenarios.",
        ),
        MetricSpec(
            name="readme_jump_px",
            weight=0.15,
            unit="px",
            curve="log_zero",
            good=0.0,
            poor=300.0,
            steepness=0.05,
            description="Maximum Overview README vertical displacement during load.",
        ),
        MetricSpec(
            name="max_tab_cls",
            weight=0.15,
            unit="ratio",
            curve="log_zero",
            good=0.0,
            poor=0.15,
            steepness=40.0,
            description="Worst per-tab Cumulative Layout Shift across Overview, Activity, Pulse, and Contributors.",
        ),
        MetricSpec(
            name="css_height_shift_px",
            weight=0.05,
            unit="px",
            curve="log_zero",
            good=0.0,
            poor=48.0,
            steepness=0.25,
            description="Maximum late-load CSS height shift on loading placeholders.",
        ),
    ),
    "overview_landing": (
        MetricSpec(
            name="overview_git_pulse_ms",
            weight=0.45,
            unit="ms",
            curve="log_range",
            good=300.0,
            poor=6000.0,
            description="Cold/stale Overview git-pulse ready latency.",
        ),
        MetricSpec(
            name="overview_recent_activity_ms",
            weight=0.35,
            unit="ms",
            curve="log_range",
            good=400.0,
            poor=6000.0,
            description="Cold/stale Overview Recent Activity first rows painted.",
        ),
        MetricSpec(
            name="overview_repo_metadata_ms",
            weight=0.20,
            unit="ms",
            curve="log_range",
            good=400.0,
            poor=8000.0,
            description="Cold/stale Overview GitHub repo-metadata standing ready latency.",
        ),
    ),
    "tab_responsiveness": (
        MetricSpec(
            name="activity_dwell_first_rows_ms",
            weight=0.20,
            unit="ms",
            curve="log_range",
            good=50.0,
            poor=1000.0,
            description="Activity (Y) first 50 rows painted after Overview dwell (Scenario D1).",
        ),
        MetricSpec(
            name="activity_dwell_settled_ms",
            weight=0.20,
            unit="ms",
            curve="log_range",
            good=250.0,
            poor=15000.0,
            description="Activity (Y) settled latency after Overview dwell (Scenario D1).",
        ),
        MetricSpec(
            name="activity_direct_settled_ms",
            weight=0.15,
            unit="ms",
            curve="log_range",
            good=1000.0,
            poor=15000.0,
            description="Direct /view/#activity settled latency (median of D2/D3).",
        ),
        MetricSpec(
            name="pulse_churn_ms",
            weight=0.15,
            unit="ms",
            curve="log_range",
            good=50.0,
            poor=2000.0,
            description="Pulse (L) git/pulse 30d churn latency on cold/stale scenarios.",
        ),
        MetricSpec(
            name="pulse_refs_and_releases_ms",
            weight=0.15,
            unit="ms",
            curve="log_range",
            good=150.0,
            poor=10000.0,
            description="Pulse (L) refs and releases ready latency relative to click.",
        ),
        MetricSpec(
            name="contributors_detail_ms",
            weight=0.15,
            unit="ms",
            curve="log_range",
            good=30.0,
            poor=1500.0,
            description="Contributors (C) top-1 contributor detail latency.",
        ),
    ),
    "backend_serving": (
        MetricSpec(
            name="post_prewarm_pulse_all_ms",
            weight=0.15,
            unit="ms",
            curve="log_range",
            good=15.0,
            poor=2000.0,
            description="Cold server post-startup-prewarm GET /api/git/pulse?window=all latency.",
        ),
        MetricSpec(
            name="post_prewarm_pulse_churn_ms",
            weight=0.15,
            unit="ms",
            curve="log_range",
            good=15.0,
            poor=1000.0,
            description="Cold server post-startup-prewarm GET /api/git/pulse 30d churn latency.",
        ),
        MetricSpec(
            name="warm_updates_ms",
            weight=0.25,
            unit="ms",
            curve="log_range",
            good=10.0,
            poor=400.0,
            description="Warm GET /api/updates?window=30d&limit=50 latency.",
        ),
        MetricSpec(
            name="duplicate_updates_count",
            weight=0.10,
            unit="count",
            curve="log_zero",
            good=0.0,
            poor=4.0,
            steepness=3.0,
            description="Duplicate back-to-back /api/updates requests in Chrome Activity flows.",
        ),
        MetricSpec(
            name="warm_refs_and_contributor_ms",
            weight=0.10,
            unit="ms",
            curve="log_range",
            good=10.0,
            poor=200.0,
            description="Mean of warm GET /api/source/refs?kind=branch and GET /api/git/contributor.",
        ),
        MetricSpec(
            name="warm_gh_activity_releases_ms",
            weight=0.15,
            unit="ms",
            curve="log_range",
            good=10.0,
            poor=100.0,
            description="Mean of warm GET /api/plugin/github/activity and /releases.",
        ),
        MetricSpec(
            name="etag_304_wire_savings_ratio",
            weight=0.10,
            unit="ratio",
            curve="higher_better",
            good=1.0,
            poor=0.0,
            description="Wire-byte savings ratio on If-None-Match 304 polls (1.0 = 0 B body).",
        ),
    ),
    "provider_refresh": (
        MetricSpec(
            name="activity_refresh_ms",
            weight=0.35,
            unit="ms",
            curve="log_range",
            good=2000.0,
            poor=12000.0,
            description="Cold POST /api/plugin/github/activity-refresh settled wall time.",
        ),
        MetricSpec(
            name="releases_refresh_ms",
            weight=0.25,
            unit="ms",
            curve="log_range",
            good=1200.0,
            poor=8000.0,
            description="Cold POST /api/plugin/github/releases-refresh settled wall time.",
        ),
        MetricSpec(
            name="gh_repeats_count",
            weight=0.20,
            unit="count",
            curve="log_zero",
            good=0.0,
            poor=6.0,
            steepness=2.0,
            description="Redundant repeated gh calls reported by /api/plugin/github/gh-requests.",
        ),
        MetricSpec(
            name="gh_peak_in_flight",
            weight=0.10,
            unit="processes",
            curve="higher_better",
            good=2.0,
            poor=1.0,
            description="Peak concurrent gh processes inside activity refresh (target >= 2).",
        ),
        MetricSpec(
            name="gh_rate_limit_points",
            weight=0.10,
            unit="points",
            curve="log_range",
            good=6.0,
            poor=24.0,
            description="Combined REST core + GraphQL points spent across the 4 refresh jobs.",
        ),
    ),
}

_PULSE_LOADING_CLASSES = (
    "folder-activity-loading",
    "folder-pulse-loading",
    "folder-contributors-loading",
    "repo-pulse-loading",
    "repo-recent-activity-loading",
)


# ---------------------------------------------------------------------------
# Scoring rubric and paired comparison helpers
# ---------------------------------------------------------------------------


def score_metric(value: float, spec: MetricSpec) -> float:
    """Map one raw metric reading to a smooth, monotonic score in ``[0.0, 100.0]``."""
    numeric = float(value)
    if math.isnan(numeric) or math.isinf(numeric):
        return 0.0
    if spec.curve == "higher_better":
        if numeric >= spec.good:
            return 100.0
        if numeric <= spec.poor:
            return 0.0
        span = spec.good - spec.poor
        if span <= 0.0:
            return 100.0 if numeric >= spec.good else 0.0
        return round(100.0 * (numeric - spec.poor) / span, 2)
    if spec.curve == "log_zero":
        if numeric <= spec.good:
            return 100.0
        if numeric >= spec.poor:
            return 0.0
        delta = numeric - spec.good
        max_delta = spec.poor - spec.good
        k = spec.steepness if spec.steepness > 0.0 else 1.0
        denom = math.log(1.0 + k * max_delta)
        if denom <= 0.0:
            return 0.0
        score = 100.0 * (1.0 - math.log(1.0 + k * delta) / denom)
        return round(max(0.0, min(100.0, score)), 2)
    # log_range: good > 0, lower is better
    if numeric <= spec.good:
        return 100.0
    if numeric >= spec.poor:
        return 0.0
    if spec.good <= 0.0 or spec.poor <= spec.good:
        return 0.0
    score = 100.0 * (1.0 - math.log(numeric / spec.good) / math.log(spec.poor / spec.good))
    return round(max(0.0, min(100.0, score)), 2)


def load_weights(path: Path | None) -> dict[str, float]:
    """Load optional component weights from TOML or JSON, defaulting to built-in weights."""
    if path is None:
        return dict(DEFAULT_COMPONENT_WEIGHTS)
    raw_bytes = path.read_bytes()
    suffix = path.suffix.lower()
    if suffix == ".toml":
        parsed_any: Any = tomllib.loads(raw_bytes.decode("utf-8"))
    elif suffix == ".json":
        parsed_any = json.loads(raw_bytes.decode("utf-8"))
    else:
        raise ValueError(f"unsupported weights file format {path.suffix!r}; use .toml or .json")
    if not isinstance(parsed_any, dict):
        raise ValueError("weights file must contain a mapping of component names to floats")
    parsed = cast("dict[str, Any]", parsed_any)
    source = parsed.get("weights", parsed)
    if not isinstance(source, dict):
        raise ValueError("weights section must be a mapping of component names to floats")
    source_map = cast("dict[str, Any]", source)
    unknown = sorted(set(source_map.keys()) - set(DEFAULT_COMPONENT_WEIGHTS.keys()))
    if unknown:
        raise ValueError(f"unknown weight component(s): {', '.join(unknown)}")
    merged = dict(DEFAULT_COMPONENT_WEIGHTS)
    for key, val in source_map.items():
        if isinstance(val, bool) or not isinstance(val, int | float):
            raise ValueError(f"weight for {key!r} must be a finite non-negative number")
        fval = float(val)
        if not math.isfinite(fval) or fval < 0.0:
            raise ValueError(f"weight for {key!r} must be a finite non-negative number")
        merged[key] = fval
    total = sum(merged.values())
    if not math.isfinite(total) or total <= 0.0:
        raise ValueError("component weights must sum to a finite positive number")
    return merged


def normalize_component_weights(
    weights: Mapping[str, float],
    active_components: Sequence[str],
) -> dict[str, float]:
    """Re-normalize component weights over ``active_components`` so they sum to ``1.0``."""
    active = [
        name
        for name in active_components
        if name in weights and math.isfinite(weights[name]) and weights[name] > 0.0
    ]
    total = sum(weights[name] for name in active)
    if not math.isfinite(total) or total <= 0.0:
        return {}
    return {name: round(weights[name] / total, 6) for name in active}


def compute_weighted_score(
    metric_values: Mapping[str, float | None],
    *,
    weights: Mapping[str, float] | None = None,
) -> dict[str, Any]:
    """Compute the versioned multi-component composite score (``0.0-100.0``).

    Any component with no measured metrics (for example ``provider_refresh`` when
    ``--live-github`` is omitted, or browser components under ``--mode backend``) is excluded
    and the remaining active component weights are automatically re-normalized to ``1.0``.
    Within each active component, sub-weights are likewise re-normalized across available
    metrics so missing optional metrics never silently award ``0`` or ``100``.
    """
    base_weights = dict(DEFAULT_COMPONENT_WEIGHTS if weights is None else weights)
    component_raw: dict[str, dict[str, Any]] = {}
    missing_metrics: list[str] = []

    for comp_name, specs in COMPONENT_METRICS.items():
        present: list[tuple[MetricSpec, float, float]] = []
        for spec in specs:
            raw = metric_values.get(spec.name)
            if raw is None or isinstance(raw, bool):
                missing_metrics.append(spec.name)
                continue
            numeric = float(raw)
            if math.isnan(numeric) or math.isinf(numeric):
                missing_metrics.append(spec.name)
                continue
            present.append((spec, numeric, score_metric(numeric, spec)))
        if not present:
            continue
        sub_total = sum(spec.weight for spec, _, _ in present)
        if sub_total <= 0.0:
            continue
        comp_score = 0.0
        metrics_detail: dict[str, dict[str, Any]] = {}
        for spec, raw_val, sub_score in present:
            eff_w = spec.weight / sub_total
            comp_score += eff_w * sub_score
            metrics_detail[spec.name] = {
                "raw": round(raw_val, 5),
                "unit": spec.unit,
                "sub_score": round(sub_score, 2),
                "effective_weight": round(eff_w, 4),
                "good": spec.good,
                "poor": spec.poor,
            }
        component_raw[comp_name] = {
            "score": round(comp_score, 2),
            "metrics": metrics_detail,
        }

    active_weights = normalize_component_weights(base_weights, list(component_raw.keys()))
    weighted_total = 0.0
    components_out: dict[str, dict[str, Any]] = {}
    for comp_name, details in component_raw.items():
        eff_weight = active_weights.get(comp_name, 0.0)
        weighted_pts = round(eff_weight * float(details["score"]), 2)
        weighted_total += eff_weight * float(details["score"])
        components_out[comp_name] = {
            "score": details["score"],
            "weight": eff_weight,
            "weighted_points": weighted_pts,
            "metrics": details["metrics"],
        }

    min_comp = min(float(c["score"]) for c in components_out.values()) if components_out else 0.0
    return {
        "rubric_version": SCORE_RUBRIC_VERSION,
        "weighted_score": round(weighted_total, 2),
        "min_component_score": round(min_comp, 2),
        "active_weights": active_weights,
        "components": components_out,
        "missing_metrics": sorted(missing_metrics),
    }


def compare_weighted_scores(
    control_score: Mapping[str, Any],
    candidate_score: Mapping[str, Any],
    *,
    regression_threshold: float = COMPONENT_REGRESSION_THRESHOLD,
) -> dict[str, Any]:
    """Compare control vs candidate composite scores and flag component regressions."""
    ctrl_total = float(control_score.get("weighted_score", 0.0))
    cand_total = float(candidate_score.get("weighted_score", 0.0))
    ctrl_comps = cast("dict[str, dict[str, Any]]", control_score.get("components") or {})
    cand_comps = cast("dict[str, dict[str, Any]]", candidate_score.get("components") or {})

    component_deltas: dict[str, dict[str, float | None]] = {}
    regressions: list[dict[str, Any]] = []
    missing_components: list[str] = []
    for name in sorted(set(ctrl_comps.keys()) | set(cand_comps.keys())):
        in_ctrl = name in ctrl_comps
        in_cand = name in cand_comps
        if in_ctrl and not in_cand:
            c_val = float(ctrl_comps[name]["score"])
            missing_components.append(name)
            component_deltas[name] = {
                "control": c_val,
                "candidate": None,
                "delta": None,
            }
            regressions.append(
                {
                    "component": name,
                    "control_score": c_val,
                    "candidate_score": None,
                    "delta": None,
                    "threshold": -abs(regression_threshold),
                    "reason": "missing_in_candidate",
                }
            )
            continue
        if in_ctrl and in_cand:
            c_val = float(ctrl_comps[name]["score"])
            n_val = float(cand_comps[name]["score"])
            delta = round(n_val - c_val, 2)
            component_deltas[name] = {
                "control": c_val,
                "candidate": n_val,
                "delta": delta,
            }
            if delta < -abs(regression_threshold):
                regressions.append(
                    {
                        "component": name,
                        "control_score": c_val,
                        "candidate_score": n_val,
                        "delta": delta,
                        "threshold": -abs(regression_threshold),
                        "reason": "score_regression",
                    }
                )
        else:
            n_val = float(cand_comps[name]["score"])
            component_deltas[name] = {
                "control": None,
                "candidate": n_val,
                "delta": None,
            }
    return {
        "rubric_version": SCORE_RUBRIC_VERSION,
        "control_weighted_score": round(ctrl_total, 2),
        "candidate_weighted_score": round(cand_total, 2),
        "delta": round(cand_total - ctrl_total, 2),
        "control_min_component_score": float(control_score.get("min_component_score", 0.0)),
        "candidate_min_component_score": float(candidate_score.get("min_component_score", 0.0)),
        "component_deltas": component_deltas,
        "missing_components": missing_components,
        "component_regressions": regressions,
        "anti_tradeoff_ok": len(regressions) == 0 and len(missing_components) == 0,
    }


def summarize_paired_metric(
    metric: str,
    control_samples: Sequence[float],
    candidate_samples: Sequence[float],
) -> dict[str, Any]:
    """Produce one ``experiment.schema.yaml``-compliant paired ``results`` entry."""
    if not control_samples or not candidate_samples:
        raise ValueError(f"paired metric {metric!r} requires at least one sample per side")
    ctrl = [float(x) for x in control_samples]
    cand = [float(x) for x in candidate_samples]
    ctrl_med = round(statistics.median(ctrl), 3)
    cand_med = round(statistics.median(cand), 3)
    ctrl_min, ctrl_max = round(min(ctrl), 3), round(max(ctrl), 3)
    cand_min, cand_max = round(min(cand), 3), round(max(cand), 3)
    overlapping = not (cand_max < ctrl_min or ctrl_max < cand_min)
    entry: dict[str, Any] = {
        "metric": metric,
        "control_median": ctrl_med,
        "candidate_median": cand_med,
        "control_range": [ctrl_min, ctrl_max],
        "candidate_range": [cand_min, cand_max],
        "overlapping": overlapping,
    }
    if ctrl_med != 0.0:
        entry["change_pct"] = round(((cand_med - ctrl_med) / abs(ctrl_med)) * 100.0, 2)
    return entry


# ---------------------------------------------------------------------------
# Chrome trace analysis helpers (pure, unit-testable)
# ---------------------------------------------------------------------------


def _short_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    return parsed.path + (f"?{parsed.query}" if parsed.query else "")


def count_strobe_transitions(visible_loading_frames: Sequence[Mapping[str, Any]]) -> int:
    """Count ``visible -> hidden/gone -> visible`` loading-box strobe flashes.

    A single legitimate loading box transitions ``hidden (50 ms) -> visible -> removed``
    (zero strobes). A strobe is counted whenever a Pulse/Activity/Contributors/Overview
    loading placeholder class becomes ``visible`` again inside the same tab phase after
    having disappeared or returned to ``visibility: hidden`` (covering both DOM node
    recreation and staged-DOM reparenting resets where ``tab`` moves ``None -> <tab>``).
    """
    strobes = 0
    seen_visible: set[str] = set()
    currently_visible: set[str] = set()
    active_tab: str | None = None
    for frame in visible_loading_frames:
        raw_tab = frame.get("tab")
        tab = raw_tab if isinstance(raw_tab, str) else None
        if tab is not None and active_tab is not None and tab != active_tab:
            seen_visible.clear()
            currently_visible.clear()
        if tab is not None:
            active_tab = tab
        cur: set[str] = set()
        items = frame.get("items")
        if isinstance(items, list):
            for item in cast("list[Any]", items):
                if not isinstance(item, Mapping):
                    continue
                item_map = cast("Mapping[str, Any]", item)
                cls = str(item_map.get("cls") or "")
                if not any(token in cls for token in _PULSE_LOADING_CLASSES):
                    continue
                if item_map.get("vis") == "visible":
                    cur.add(cls)
        for cls in cur:
            if cls in seen_visible and cls not in currently_visible:
                strobes += 1
            seen_visible.add(cls)
        currently_visible = cur
    return strobes


def count_css_height_shifts(visible_loading_frames: Sequence[Mapping[str, Any]]) -> float:
    """Return max late-load CSS height change (px) observed on any single loading node ID."""
    last_height: dict[int, float] = {}
    max_shift = 0.0
    for frame in visible_loading_frames:
        items = frame.get("items")
        if not isinstance(items, list):
            continue
        for item in cast("list[Any]", items):
            if not isinstance(item, Mapping):
                continue
            item_map = cast("Mapping[str, Any]", item)
            cls = str(item_map.get("cls") or "")
            if not any(token in cls for token in _PULSE_LOADING_CLASSES):
                continue
            node_id = item_map.get("id")
            height = item_map.get("h")
            if isinstance(node_id, int) and isinstance(height, int | float):
                h_val = float(height)
                prev = last_height.get(node_id)
                if prev is not None:
                    max_shift = max(max_shift, abs(h_val - prev))
                last_height[node_id] = h_val
    return round(max_shift, 1)


def count_duplicate_updates(
    fetches: Sequence[Mapping[str, Any]],
    *,
    t_start: float = 0.0,
    window_ms: float = 2000.0,
) -> int:
    """Count redundant back-to-back ``GET /api/updates`` calls before GitHub settles.

    Two ``/api/updates`` GETs started within ``window_ms`` of each other while neither
    reports ``github-activity:ready`` (and with identical ``sources``) indicate a race
    that triggers duplicate uncached work.
    """
    updates: list[Mapping[str, Any]] = []
    for fetch in fetches:
        url = str(fetch.get("url") or "")
        start_ms = fetch.get("startMs")
        if (
            "/api/updates" in url
            and str(fetch.get("method") or "GET").upper() == "GET"
            and isinstance(start_ms, int | float)
            and float(start_ms) >= t_start
        ):
            updates.append(fetch)
    duplicates = 0
    for prev, curr in pairwise(updates):
        prev_start = float(prev.get("startMs", 0.0))
        curr_start = float(curr.get("startMs", 0.0))
        if curr_start - prev_start > window_ms:
            continue
        prev_sum = cast("Mapping[str, Any]", prev.get("summary") or {})
        curr_sum = cast("Mapping[str, Any]", curr.get("summary") or {})
        prev_sources = prev_sum.get("sources")
        curr_sources = curr_sum.get("sources")
        if (
            isinstance(prev_sources, list)
            and isinstance(curr_sources, list)
            and prev_sources == curr_sources
            and "github-activity:ready" not in curr_sources
        ):
            duplicates += 1
    return duplicates


def _breathing_span_in_window(
    visible_loading_frames: Sequence[Mapping[str, Any]],
    t0: float,
    t1: float,
) -> float:
    timestamps: list[float] = []
    for frame in visible_loading_frames:
        t = frame.get("t")
        if not isinstance(t, int | float):
            continue
        t_val = float(t)
        if not (t0 <= t_val < t1):
            continue
        items = frame.get("items")
        if not isinstance(items, list):
            continue
        has_visible = any(
            isinstance(it, Mapping)
            and cast("Mapping[str, Any]", it).get("vis") == "visible"
            and any(
                token in str(cast("Mapping[str, Any]", it).get("cls") or "")
                for token in _PULSE_LOADING_CLASSES
            )
            for it in cast("list[Any]", items)
        )
        if has_visible:
            timestamps.append(t_val)
    if len(timestamps) >= 2:
        return round(timestamps[-1] - timestamps[0], 1)
    if len(timestamps) == 1:
        return 16.7
    return 0.0


def analyze_chrome_scenario(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Extract visual-stability, flicker, navigation, and preload metrics from one Chrome trace."""
    probe = cast("Mapping[str, Any]", raw.get("probe") or {})
    marks_list = cast("list[Mapping[str, Any]]", probe.get("marks") or [])
    marks: dict[str, float] = {
        str(m["name"]): float(m["t"])
        for m in marks_list
        if isinstance(m.get("name"), str) and isinstance(m.get("t"), int | float)
    }
    dom_clicks = cast("list[Mapping[str, Any]]", probe.get("domClicks") or [])
    fetches = cast("list[Mapping[str, Any]]", probe.get("fetches") or [])
    replaces = cast("list[Mapping[str, Any]]", probe.get("replaceEvents") or [])
    shifts = cast("list[Mapping[str, Any]]", probe.get("layoutShifts") or [])
    vis_frames = cast("list[Mapping[str, Any]]", probe.get("visibleLoadingFrames") or [])
    ht = cast("list[Mapping[str, Any]]", probe.get("heightTimeline") or [])
    network = cast("list[Mapping[str, Any]]", raw.get("network") or [])

    mode = str(raw.get("mode") or "full_tour")
    recreated_loading = sum(1 for r in replaces if r.get("recreatedLoading") is True)
    strobe_transitions = count_strobe_transitions(vis_frames)
    css_height_shift_px = count_css_height_shifts(vis_frames)

    # Overview README vertical displacement (px)
    readme_tops = [
        float(snap["readmeTop"])
        for snap in ht
        if snap.get("tab") == "overview" and isinstance(snap.get("readmeTop"), int | float)
    ]
    readme_jump_px = round(max(readme_tops) - min(readme_tops), 1) if len(readme_tops) >= 2 else 0.0

    # Resolve tab phase boundaries using DOM clicks when available, falling back to marks
    click_by_tab: dict[str, float] = {}
    for click in dom_clicks:
        tab_name = click.get("tab")
        click_t = click.get("t")
        if (
            isinstance(tab_name, str)
            and isinstance(click_t, int | float)
            and tab_name not in click_by_tab
        ):
            click_by_tab[tab_name] = float(click_t)

    t_act = click_by_tab.get("activity", marks.get("click_activity"))
    t_pulse = click_by_tab.get("pulse", marks.get("click_pulse"))
    t_contrib = click_by_tab.get("contributors", marks.get("click_contributors"))
    t_warm = marks.get("warm_switch_overview")

    cls_by_tab: dict[str, float] = {}
    if mode == "direct_activity":
        cls_by_tab["activity"] = round(
            sum(float(s.get("value", 0.0)) for s in shifts),
            5,
        )
    elif mode == "dwell_click_activity":
        split_t = t_act if t_act is not None else 0.0
        cls_by_tab["overview"] = round(
            sum(float(s.get("value", 0.0)) for s in shifts if float(s.get("t", 0.0)) < split_t),
            5,
        )
        cls_by_tab["activity"] = round(
            sum(float(s.get("value", 0.0)) for s in shifts if float(s.get("t", 0.0)) >= split_t),
            5,
        )
    else:
        ov_end = t_act if t_act is not None else 1e12
        act_end = t_pulse if t_pulse is not None else 1e12
        pulse_end = t_contrib if t_contrib is not None else 1e12
        contrib_end = t_warm if t_warm is not None else 1e12
        phase_ranges = [
            ("overview", 0.0, ov_end),
            ("activity", ov_end, act_end),
            ("pulse", act_end, pulse_end),
            ("contributors", pulse_end, contrib_end),
        ]
        for pname, t0, t1 in phase_ranges:
            cls_by_tab[pname] = round(
                sum(
                    float(s.get("value", 0.0)) for s in shifts if t0 <= float(s.get("t", 0.0)) < t1
                ),
                5,
            )

    cls_total = round(sum(float(s.get("value", 0.0)) for s in shifts), 5)
    max_tab_cls = max(cls_by_tab.values()) if cls_by_tab else 0.0

    # Breathing-box span: Overview span in full_tour/dwell, or Activity span in direct_activity
    if mode == "direct_activity":
        breathing_span_ms = _breathing_span_in_window(vis_frames, 0.0, 1e12)
    else:
        ov_end_t = t_act if t_act is not None else 1e12
        breathing_span_ms = _breathing_span_in_window(vis_frames, 0.0, ov_end_t)

    # Overview landing timings
    ov_git_pulse_ms = next(
        (
            float(f["endMs"])
            for f in fetches
            if "/api/git/pulse" in str(f.get("url") or "")
            and "window=all" in str(f.get("url") or "")
            and isinstance(f.get("endMs"), int | float)
            and cast("Mapping[str, Any]", f.get("summary") or {}).get("progress") == "ready"
        ),
        None,
    )
    ov_recent_rows_ms = next(
        (
            float(snap["t"])
            for snap in ht
            if isinstance(snap.get("ovRecentRows"), int)
            and int(snap["ovRecentRows"]) > 0
            and isinstance(snap.get("t"), int | float)
        ),
        None,
    )
    ov_repo_metadata_ms = next(
        (
            float(f["endMs"])
            for f in fetches
            if "/api/plugin/github/repo-metadata" in str(f.get("url") or "")
            and str(f.get("method") or "GET").upper() == "GET"
            and isinstance(f.get("endMs"), int | float)
            and cast("Mapping[str, Any]", f.get("summary") or {}).get("state") == "current"
            and cast("Mapping[str, Any]", f.get("summary") or {}).get("refreshing") is False
        ),
        None,
    )

    # Activity timings
    act_ref_t = 0.0 if mode == "direct_activity" else (t_act if t_act is not None else 0.0)
    act_first_rows_ms = next(
        (
            round(float(snap["t"]) - act_ref_t, 1)
            for snap in ht
            if isinstance(snap.get("t"), int | float)
            and float(snap["t"]) >= act_ref_t
            and isinstance(snap.get("actRows"), int)
            and int(snap["actRows"]) > 0
        ),
        None,
    )
    act_gh_settled_ms = next(
        (
            round(float(f["endMs"]) - act_ref_t, 1)
            for f in fetches
            if "/api/plugin/github/activity" in str(f.get("url") or "")
            and "branch=" not in str(f.get("url") or "")
            and str(f.get("method") or "GET").upper() == "GET"
            and isinstance(f.get("endMs"), int | float)
            and cast("Mapping[str, Any]", f.get("summary") or {}).get("state") == "current"
            and cast("Mapping[str, Any]", f.get("summary") or {}).get("refreshing") is False
        ),
        None,
    )
    duplicate_updates = count_duplicate_updates(fetches, t_start=act_ref_t)

    # Pulse timings
    pulse_churn_ms = next(
        (
            float(f["durationMs"])
            for f in fetches
            if "/api/git/pulse" in str(f.get("url") or "")
            and "include_churn=1" in str(f.get("url") or "")
            and isinstance(f.get("durationMs"), int | float)
            and cast("Mapping[str, Any]", f.get("summary") or {}).get("churn") == "ready"
        ),
        None,
    )
    pulse_refs_branch_ms = next(
        (
            float(f["durationMs"])
            for f in fetches
            if "/api/source/refs?kind=branch" in str(f.get("url") or "")
            and isinstance(f.get("durationMs"), int | float)
        ),
        None,
    )
    pulse_releases_rel_ms = (
        next(
            (
                round(float(f["endMs"]) - t_pulse, 1)
                for f in fetches
                if "/api/plugin/github/releases" in str(f.get("url") or "")
                and str(f.get("method") or "GET").upper() == "GET"
                and isinstance(f.get("endMs"), int | float)
                and cast("Mapping[str, Any]", f.get("summary") or {}).get("state") == "current"
                and cast("Mapping[str, Any]", f.get("summary") or {}).get("refreshing") is False
            ),
            None,
        )
        if t_pulse is not None
        else None
    )

    # Contributors timings
    contrib_list_ms = next(
        (
            float(f["durationMs"])
            for f in fetches
            if "/api/git/contributors" in str(f.get("url") or "")
            and isinstance(f.get("durationMs"), int | float)
        ),
        None,
    )
    contrib_detail_ms = next(
        (
            float(f["durationMs"])
            for f in fetches
            if "/api/git/contributor?" in str(f.get("url") or "")
            and isinstance(f.get("durationMs"), int | float)
        ),
        None,
    )

    # Idle-prefetch hit rate on Overview (how many sibling-tab resources started before t_act)
    idle_prefetch_hit_rate: float | None = None
    if mode in ("full_tour", "dwell_click_activity") and t_act is not None:
        prefetch_targets = (
            "/api/updates",
            "include_churn=1",
            "/api/plugin/github/activity",
            "/api/plugin/github/releases",
        )
        hits = sum(
            1
            for needle in prefetch_targets
            if any(
                needle in str(f.get("url") or "")
                and isinstance(f.get("startMs"), int | float)
                and float(f["startMs"]) < t_act
                for f in fetches
            )
        )
        idle_prefetch_hit_rate = round(hits / len(prefetch_targets), 3)

    # 304 Not Modified count & estimated wire bytes saved
    bytes_by_url: dict[str, int] = {}
    net_304_count = 0
    wire_bytes_saved = 0
    for net_entry in network:
        url = _short_url(str(net_entry.get("url") or ""))
        status = net_entry.get("status")
        encoded = net_entry.get("encodedDataLength")
        if status == 200 and isinstance(encoded, int | float) and int(encoded) > 0:
            bytes_by_url[url] = max(bytes_by_url.get(url, 0), int(encoded))
        elif status == 304:
            net_304_count += 1
            wire_bytes_saved += bytes_by_url.get(url, 0)
    fetch_304_count = sum(1 for f in fetches if f.get("status") == 304)
    not_modified_304_count = max(net_304_count, fetch_304_count)

    return {
        "mode": mode,
        "recreated_loading": recreated_loading,
        "strobe_transitions": strobe_transitions,
        "breathing_span_ms": breathing_span_ms,
        "readme_jump_px": readme_jump_px,
        "css_height_shift_px": css_height_shift_px,
        "cls_total": cls_total,
        "max_tab_cls": max_tab_cls,
        "cls_by_tab": cls_by_tab,
        "overview_git_pulse_ms": ov_git_pulse_ms,
        "overview_recent_activity_ms": ov_recent_rows_ms,
        "overview_repo_metadata_ms": ov_repo_metadata_ms,
        "activity_first_rows_ms": act_first_rows_ms,
        "activity_settled_ms": act_gh_settled_ms,
        "duplicate_updates_count": duplicate_updates,
        "pulse_churn_ms": pulse_churn_ms,
        "pulse_refs_branch_ms": pulse_refs_branch_ms,
        "pulse_releases_rel_ms": pulse_releases_rel_ms,
        "contributors_list_ms": contrib_list_ms,
        "contributors_detail_ms": contrib_detail_ms,
        "idle_prefetch_hit_rate": idle_prefetch_hit_rate,
        "not_modified_304_count": not_modified_304_count,
        "wire_bytes_saved": wire_bytes_saved,
        "exceptions_count": len(cast("list[Any]", raw.get("exceptions") or [])),
        "console_errors_count": len(cast("list[Any]", raw.get("consoleErrors") or [])),
    }


def extract_rubric_metrics(
    backend: Mapping[str, Any] | None,
    chrome: Mapping[str, Any] | None,
) -> dict[str, float | None]:
    """Derive the flat metric dictionary consumed by :func:`compute_weighted_score`."""
    metrics: dict[str, float | None] = {}

    if chrome:
        scenarios = cast("Mapping[str, Mapping[str, Any]]", chrome.get("scenarios") or {})
        all_sc = list(scenarios.values())
        if all_sc:
            metrics["recreated_loading_total"] = float(
                sum(int(s.get("recreated_loading", 0)) for s in all_sc)
            )
            metrics["strobe_transitions_total"] = float(
                sum(int(s.get("strobe_transitions", 0)) for s in all_sc)
            )
            metrics["readme_jump_px"] = max(float(s.get("readme_jump_px", 0.0)) for s in all_sc)
            metrics["max_tab_cls"] = max(float(s.get("max_tab_cls", 0.0)) for s in all_sc)
            metrics["css_height_shift_px"] = max(
                float(s.get("css_height_shift_px", 0.0)) for s in all_sc
            )
            metrics["duplicate_updates_count"] = float(
                sum(int(s.get("duplicate_updates_count", 0)) for s in all_sc)
            )

            cold_tour_names = [
                name
                for name in (
                    "scenario_a_cold_server_cold_cache",
                    "scenario_b1_cold_server_copied_disk_cache",
                    "scenario_b2_cold_server_fresh_disk_cache",
                )
                if name in scenarios
            ]
            cold_tours = [scenarios[n] for n in cold_tour_names] or all_sc

            spans = [float(s["breathing_span_ms"]) for s in cold_tours if "breathing_span_ms" in s]
            if spans:
                metrics["breathing_span_ms"] = round(statistics.median(spans), 1)

            def _med_key(items: Sequence[Mapping[str, Any]], key: str) -> float | None:
                vals = [float(s[key]) for s in items if isinstance(s.get(key), int | float)]
                return round(statistics.median(vals), 2) if vals else None

            metrics["overview_git_pulse_ms"] = _med_key(cold_tours, "overview_git_pulse_ms")
            metrics["overview_recent_activity_ms"] = _med_key(
                cold_tours, "overview_recent_activity_ms"
            )
            metrics["overview_repo_metadata_ms"] = _med_key(cold_tours, "overview_repo_metadata_ms")

            d1 = scenarios.get("d1_dwell_click_activity")
            if d1:
                if isinstance(d1.get("activity_first_rows_ms"), int | float):
                    metrics["activity_dwell_first_rows_ms"] = float(d1["activity_first_rows_ms"])
                if isinstance(d1.get("activity_settled_ms"), int | float):
                    metrics["activity_dwell_settled_ms"] = max(
                        0.0, float(d1["activity_settled_ms"])
                    )

            direct_scs = [
                scenarios[n]
                for n in ("d2_direct_activity_cold", "d3_direct_activity_seeded")
                if n in scenarios
            ]
            direct_settled = [
                float(s["activity_settled_ms"])
                for s in direct_scs
                if isinstance(s.get("activity_settled_ms"), int | float)
            ]
            if direct_settled:
                metrics["activity_direct_settled_ms"] = round(statistics.median(direct_settled), 2)
            elif direct_scs:
                direct_first = [
                    float(s["activity_first_rows_ms"])
                    for s in direct_scs
                    if isinstance(s.get("activity_first_rows_ms"), int | float)
                ]
                if direct_first:
                    metrics["activity_direct_settled_ms"] = round(
                        statistics.median(direct_first), 2
                    )

            metrics["pulse_churn_ms"] = _med_key(cold_tours, "pulse_churn_ms")
            refs_and_rel: list[float] = []
            for sc in cold_tours:
                rb = sc.get("pulse_refs_branch_ms")
                rel = sc.get("pulse_releases_rel_ms")
                parts = [
                    float(rb) if isinstance(rb, int | float) else 0.0,
                    max(0.0, float(rel)) if isinstance(rel, int | float) else 0.0,
                ]
                if isinstance(rb, int | float) or isinstance(rel, int | float):
                    refs_and_rel.append(max(parts))
            if refs_and_rel:
                metrics["pulse_refs_and_releases_ms"] = round(statistics.median(refs_and_rel), 2)

            metrics["contributors_detail_ms"] = _med_key(cold_tours, "contributors_detail_ms")

    if backend:
        post_prewarm = cast(
            "Mapping[str, Any]",
            cast("Mapping[str, Any]", backend.get("post_startup_prewarm") or {}).get("routes")
            or {},
        )
        warm_routes = cast(
            "Mapping[str, Any]",
            backend.get("warm_disk_warm_server") or backend.get("warm_in_process") or {},
        )
        cold_routes = cast(
            "Mapping[str, Any]",
            backend.get("warm_disk_cold_server") or backend.get("cold_empty_cache") or {},
        )

        def _route_med(table: Mapping[str, Any], key: str) -> float | None:
            rec = table.get(key)
            if isinstance(rec, Mapping):
                val = cast("Mapping[str, Any]", rec).get("total_to_ready_ms_median")
                if isinstance(val, int | float):
                    return float(val)
            return None

        metrics["post_prewarm_pulse_all_ms"] = _route_med(
            post_prewarm, "overview_git_pulse"
        ) or _route_med(cold_routes, "overview_git_pulse")
        metrics["post_prewarm_pulse_churn_ms"] = _route_med(
            post_prewarm, "pulse_git_pulse_30d_churn"
        ) or _route_med(cold_routes, "pulse_git_pulse_30d_churn")
        metrics["warm_updates_ms"] = _route_med(warm_routes, "overview_updates_limit50")

        warm_refs = _route_med(warm_routes, "pulse_source_refs_branch")
        warm_contrib = _route_med(warm_routes, "contributors_git_detail_top1")
        ref_parts = [v for v in (warm_refs, warm_contrib) if v is not None]
        if ref_parts:
            metrics["warm_refs_and_contributor_ms"] = round(sum(ref_parts) / len(ref_parts), 2)

        warm_gh_act = _route_med(warm_routes, "gh_activity_get")
        warm_gh_rel = _route_med(warm_routes, "gh_releases_get")
        gh_parts = [v for v in (warm_gh_act, warm_gh_rel) if v is not None]
        if gh_parts:
            metrics["warm_gh_activity_releases_ms"] = round(sum(gh_parts) / len(gh_parts), 2)

        live_gh = cast("Mapping[str, Any]", backend.get("live_github_refreshes") or {})
        prewarm_etag = cast(
            "Mapping[str, Any]",
            cast("Mapping[str, Any]", backend.get("post_startup_prewarm") or {}).get("etag_304")
            or {},
        )
        live_etag = cast("Mapping[str, Any]", live_gh.get("etag_304_after_gh_warm") or {})
        etag_map: dict[str, Mapping[str, Any]] = {}
        for source_etag in (prewarm_etag, live_etag):
            for key, entry in source_etag.items():
                if isinstance(entry, Mapping):
                    etag_map[key] = cast("Mapping[str, Any]", entry)
        savings: list[float] = []
        for entry in etag_map.values():
            first_status = entry.get("first_status")
            if first_status is not None and first_status != 200:
                continue
            b200 = entry.get("bytes_200")
            st304 = cast("list[Any]", entry.get("warm_304_statuses") or [])
            b304 = cast("list[Any]", entry.get("warm_304_bytes") or [])
            if isinstance(b200, int) and not isinstance(b200, bool) and b200 > 0:
                if st304 and all(s == 304 for s in st304) and b304:
                    avg_304 = sum(int(x) for x in b304) / len(b304)
                    savings.append(max(0.0, min(1.0, 1.0 - avg_304 / b200)))
                else:
                    # Missing ETag header or non-304 response earns 0.0 wire savings rather than
                    # being skipped and re-normalized away.
                    savings.append(0.0)
        if savings:
            metrics["etag_304_wire_savings_ratio"] = round(sum(savings) / len(savings), 4)

        if live_gh:
            act_ref = cast("Mapping[str, Any]", live_gh.get("activity_refresh") or {})
            rel_ref = cast("Mapping[str, Any]", live_gh.get("releases_refresh") or {})
            if isinstance(act_ref.get("total_to_settled_ms"), int | float):
                metrics["activity_refresh_ms"] = float(act_ref["total_to_settled_ms"])
            if isinstance(rel_ref.get("total_to_settled_ms"), int | float):
                metrics["releases_refresh_ms"] = float(rel_ref["total_to_settled_ms"])
            gh_rep = cast("Mapping[str, Any]", live_gh.get("gh_requests_report") or {})
            total_blk = cast(
                "Mapping[str, Any]",
                gh_rep.get("total") or gh_rep.get("requests") or {},
            )
            if gh_rep:
                duplicates_blk = total_blk.get("duplicates")
                if isinstance(duplicates_blk, Mapping):
                    dup_map = cast("Mapping[str, Any]", duplicates_blk)
                    inf_raw = dup_map.get("in_flight", 0)
                    rep_raw = dup_map.get("repeated", 0)
                    inf_count = (
                        int(inf_raw)
                        if isinstance(inf_raw, int | float) and not isinstance(inf_raw, bool)
                        else 0
                    )
                    rep_count = (
                        int(rep_raw)
                        if isinstance(rep_raw, int | float) and not isinstance(rep_raw, bool)
                        else 0
                    )
                    metrics["gh_repeats_count"] = float(max(0, inf_count) + max(0, rep_count))
                else:
                    repeats_list = cast("list[Any]", gh_rep.get("repeats") or [])
                    total_repeats = 0
                    for item in repeats_list:
                        if not isinstance(item, Mapping):
                            continue
                        item_map = cast("Mapping[str, Any]", item)
                        if "in_flight" not in item_map and "repeated" not in item_map:
                            total_repeats += 1
                            continue
                        inf_raw = item_map.get("in_flight", 0)
                        rep_raw = item_map.get("repeated", 0)
                        if isinstance(inf_raw, int | float) and not isinstance(inf_raw, bool):
                            total_repeats += max(0, int(inf_raw))
                        if isinstance(rep_raw, int | float) and not isinstance(rep_raw, bool):
                            total_repeats += max(0, int(rep_raw))
                    metrics["gh_repeats_count"] = float(total_repeats)
            peak = total_blk.get("peak_in_flight")
            if not isinstance(peak, int | float):
                peak = cast("Mapping[str, Any]", gh_rep.get("in_flight") or {}).get("peak")
            if isinstance(peak, int | float):
                metrics["gh_peak_in_flight"] = float(peak)
            core = total_blk.get("core")
            gql = total_blk.get("graphql_points")
            if isinstance(core, int | float) or isinstance(gql, int | float):
                metrics["gh_rate_limit_points"] = float(
                    (core if isinstance(core, int | float) else 0)
                    + (gql if isinstance(gql, int | float) else 0)
                )

    return metrics


# ---------------------------------------------------------------------------
# Ephemeral server & HTTP helpers
# ---------------------------------------------------------------------------


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def resolve_metab_command(metab_arg: str | None) -> list[str]:
    """Resolve the ``metab`` CLI invocation without assuming an activated virtualenv."""
    if metab_arg:
        resolved = Path(metab_arg).expanduser().resolve()
        if not resolved.is_file():
            raise SystemExit(f"--metab executable not found: {resolved}")
        return [str(resolved)]
    sibling = Path(sys.executable).with_name("metab")
    if sibling.is_file():
        return [str(sibling)]
    venv_metab = REPO / ".venv" / "bin" / "metab"
    if venv_metab.is_file():
        return [str(venv_metab)]
    return [sys.executable, "-m", "metabrowser"]


def _http_req(
    base: str,
    path: str,
    *,
    method: str = "GET",
    body: Mapping[str, Any] | None = None,
    extra_headers: Mapping[str, str] | None = None,
    timeout: float = 30.0,
) -> tuple[int, float, int, Any, dict[str, str]]:
    url = f"{base}{path}"
    data: bytes | None = None
    headers: dict[str, str] = {"Accept": "application/json"}
    if extra_headers:
        headers.update(extra_headers)
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            ms = (time.perf_counter() - t0) * 1000.0
            status = int(resp.status)
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        ms = (time.perf_counter() - t0) * 1000.0
        status = int(exc.code)
        resp_headers = {k.lower(): v for k, v in exc.headers.items()}
    parsed: Any = None
    if raw:
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except ValueError:
            parsed = None
    return status, ms, len(raw), parsed, resp_headers


def _install_offline_gh_shim(bin_dir: Path) -> None:
    """Install a zero-network failing ``gh`` shim so offline runs spend 0 GitHub quota."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    shim = bin_dir / "gh"
    shim.write_text("#!/bin/sh\necho 'offline benchmark mode: gh disabled' >&2\nexit 1\n", "utf-8")
    os.chmod(shim, 0o700)


def _pgid_alive(pgid: int) -> bool:
    """Return True if at least one owned process is still alive in POSIX process group ``pgid``."""
    if os.name != "posix" or not hasattr(os, "killpg"):
        return False
    try:
        os.killpg(pgid, 0)
    except (ProcessLookupError, PermissionError, OSError):
        return False
    return True


def _terminate_process_group(
    proc: subprocess.Popen[Any],
    *,
    started_new_session: bool = True,
    grace_s: float = 5.0,
    kill_wait_s: float = 3.0,
) -> None:
    """Terminate ``proc`` and (on POSIX) its entire process group: SIGTERM -> grace -> SIGKILL."""
    use_pg = os.name == "posix" and hasattr(os, "killpg")
    pgid: int | None = None
    if use_pg:
        own_pgrp = os.getpgrp()
        if proc.poll() is None:
            try:
                candidate_pgid = os.getpgid(proc.pid)
            except (OSError, ProcessLookupError):
                candidate_pgid = None
            if candidate_pgid is not None and candidate_pgid != own_pgrp:
                pgid = candidate_pgid
        elif started_new_session and proc.pid != own_pgrp and _pgid_alive(proc.pid):
            pgid = proc.pid

    if proc.poll() is None:
        try:
            if pgid is not None:
                os.killpg(pgid, signal.SIGTERM)
            else:
                proc.terminate()
        except (OSError, ProcessLookupError):
            pass
        try:
            proc.wait(timeout=grace_s)
        except (OSError, subprocess.SubprocessError):
            with contextlib.suppress(OSError, ProcessLookupError):
                if pgid is not None:
                    os.killpg(pgid, signal.SIGKILL)
                else:
                    proc.kill()
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                proc.wait(timeout=kill_wait_s)

    # Sweep any surviving descendants in the dedicated process group (e.g., Chrome after node exits)
    if pgid is not None and _pgid_alive(pgid):
        with contextlib.suppress(OSError, ProcessLookupError):
            os.killpg(pgid, signal.SIGTERM)
        deadline = time.monotonic() + min(grace_s, 2.0)
        while time.monotonic() < deadline and _pgid_alive(pgid):
            time.sleep(0.05)
        if _pgid_alive(pgid):
            with contextlib.suppress(OSError, ProcessLookupError):
                os.killpg(pgid, signal.SIGKILL)
            kill_deadline = time.monotonic() + min(kill_wait_s, 1.0)
            while time.monotonic() < kill_deadline and _pgid_alive(pgid):
                time.sleep(0.05)


def _wait_for_http_ready(
    base: str,
    proc: Any,
    *,
    path: str = "/view/",
    timeout_s: float = 10.0,
    poll_interval_s: float = 0.05,
    req_fn: Callable[..., tuple[int, float, int, Any, dict[str, str]]] = _http_req,
    sleep_fn: Callable[[float], None] = time.sleep,
    monotonic_fn: Callable[[], float] = time.monotonic,
) -> None:
    """Poll ``path`` until HTTP 200, sleeping between retries and failing on timeout or exit."""
    deadline = monotonic_fn() + timeout_s
    last_status: int | None = None
    last_error: str | None = None
    while True:
        rc = proc.poll()
        if rc is not None:
            raise RuntimeError(f"metab serve exited during readiness probe ({rc})")
        try:
            st, _, _, _, _ = req_fn(base, path, timeout=5.0)
            last_status = st
            last_error = None
            if st == 200:
                return
        except OSError as exc:
            last_error = str(exc)
        if monotonic_fn() >= deadline:
            detail = (
                f"last_status={last_status}"
                if last_status is not None
                else f"last_error={last_error}"
            )
            raise RuntimeError(
                f"metab serve {path} did not return HTTP 200 within {timeout_s:.1f}s ({detail})"
            )
        sleep_fn(poll_interval_s)


def _start_ephemeral_server(
    metab_cmd: Sequence[str],
    target: Path,
    work_root: Path,
    *,
    cache_seed: Path | None = None,
    cache_dir_override: Path | None = None,
    live_github: bool = False,
) -> tuple[subprocess.Popen[str], str, Path, Path]:
    work_root.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="pulse-bench-srv-", dir=str(work_root)))
    os.chmod(tmp, 0o700)
    proc: subprocess.Popen[str] | None = None
    try:
        cache_dir = cache_dir_override if cache_dir_override is not None else (tmp / "cache")
        config_dir = tmp / "config"
        state_dir = tmp / "state"
        if cache_dir_override is None and cache_seed is not None:
            shutil.copytree(cache_seed, cache_dir, symlinks=True)
            os.chmod(cache_dir, 0o700)

        env = dict(os.environ)
        env["METABROWSER_CACHE_DIR"] = str(cache_dir)
        env["METABROWSER_CONFIG_DIR"] = str(config_dir)
        env["METABROWSER_STATE_DIR"] = str(state_dir)
        if not live_github:
            offline_bin = tmp / "offline-bin"
            _install_offline_gh_shim(offline_bin)
            env["PATH"] = f"{offline_bin}{os.pathsep}{env.get('PATH', '')}"

        port = _free_port()
        log_path = tmp / "server.log"
        with log_path.open("w", encoding="utf-8") as log_file:
            proc = subprocess.Popen(
                [
                    *metab_cmd,
                    "serve",
                    str(target),
                    "--no-open",
                    "--port",
                    str(port),
                    "--cache-dir",
                    str(cache_dir),
                    "--config-dir",
                    str(config_dir),
                ],
                stdin=subprocess.PIPE,
                stdout=log_file,
                stderr=subprocess.STDOUT,
                text=True,
                env=env,
                start_new_session=(os.name == "posix"),
            )

        deadline = time.monotonic() + 30.0
        bound_port: int | None = None
        while time.monotonic() < deadline:
            text = log_path.read_text(encoding="utf-8", errors="replace")
            match = SERVING_RE.search(text)
            if match:
                bound_port = int(match.group(1))
                break
            if proc.poll() is not None:
                raise RuntimeError(f"metab serve exited early ({proc.returncode}):\n{text[-2000:]}")
            time.sleep(0.05)
        if bound_port is None:
            raise RuntimeError("metab serve did not bind within 30 s")

        base = f"http://127.0.0.1:{bound_port}"
        _wait_for_http_ready(base, proc)
        return proc, base, tmp, cache_dir
    except BaseException:
        if proc is not None:
            _stop_ephemeral_server(proc, tmp)
        else:
            shutil.rmtree(tmp, ignore_errors=True)
        raise


def _stop_ephemeral_server(
    proc: subprocess.Popen[str],
    tmp: Path,
    *,
    keep_tmp: bool = False,
) -> None:
    try:
        if proc.stdin is not None:
            proc.stdin.close()
    except OSError:
        pass
    _terminate_process_group(proc, started_new_session=(os.name == "posix"))
    if not keep_tmp:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
# Backend benchmark suite
# ---------------------------------------------------------------------------


def _summarize_payload(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {}
    data = cast("dict[str, Any]", payload)
    out: dict[str, Any] = {}
    progress = data.get("progress")
    if isinstance(progress, dict):
        prog = cast("dict[str, Any]", progress)
        out["progress_state"] = prog.get("state")
        out["commits_scanned"] = prog.get("commits_scanned")
    churn = data.get("churn")
    if isinstance(churn, dict):
        ch = cast("dict[str, Any]", churn)
        out["churn_state"] = ch.get("state")
        out["churn_files"] = ch.get("files")
    if "available" in data:
        out["available"] = data["available"]
        out["total_commits"] = data.get("total_commits")
    sources = data.get("sources")
    if isinstance(sources, list):
        out["sources"] = [
            {
                "id": cast("dict[str, Any]", s).get("id"),
                "state": cast("dict[str, Any]", s).get("state"),
            }
            for s in cast("list[Any]", sources)
            if isinstance(s, dict)
        ]
    rows = data.get("rows")
    if isinstance(rows, list):
        out["rows_count"] = len(cast("list[Any]", rows))
    refs = data.get("refs")
    if isinstance(refs, list):
        out["refs_count"] = len(cast("list[Any]", refs))
    if "state" in data:
        out["state"] = data["state"]
        out["freshness"] = data.get("freshness")
        out["refreshing"] = data.get("refreshing")
    return out


def _is_git_indexing(payload: Any) -> bool:
    if not isinstance(payload, dict):
        return False
    prog = cast("dict[str, Any]", payload).get("progress")
    return isinstance(prog, dict) and cast("dict[str, Any]", prog).get("state") == "indexing"


def _is_updates_core_pending(payload: Any) -> bool:
    if not isinstance(payload, dict):
        return False
    sources = cast("dict[str, Any]", payload).get("sources")
    if not isinstance(sources, list):
        return False
    return any(
        isinstance(s, dict)
        and cast("dict[str, Any]", s).get("id") in ("commits", "refs")
        and cast("dict[str, Any]", s).get("state") == "pending"
        for s in cast("list[Any]", sources)
    )


def _poll_until_ready(
    base: str,
    path: str,
    *,
    is_pending: Callable[[Any], bool],
    poll_interval_s: float = 0.2,
    max_polls: int = 120,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    first_status, first_ms, last_bytes, payload, headers = _http_req(base, path)
    polls = 1
    final_status = first_status
    req_times = [round(first_ms, 2)]
    while is_pending(payload) and polls < max_polls:
        time.sleep(poll_interval_s)
        st, ms, nbytes, payload, headers = _http_req(base, path)
        polls += 1
        final_status = st
        req_times.append(round(ms, 2))
        last_bytes = nbytes
    total_ms = (time.perf_counter() - t0) * 1000.0
    return {
        "path": path,
        "first_status": first_status,
        "final_status": final_status,
        "first_req_ms": round(first_ms, 2),
        "total_to_ready_ms": round(total_ms, 2),
        "polls": polls,
        "req_times_ms": req_times,
        "payload_bytes": last_bytes,
        "etag": headers.get("etag"),
        "summary": _summarize_payload(payload),
        "payload": payload,
    }


def _run_route_suite(base: str, label: str) -> dict[str, Any]:
    """Hit Overview -> Pulse -> Activity -> Contributors routes in realistic order."""
    routes: list[tuple[str, str, Callable[[Any], bool]]] = [
        (
            "overview_git_pulse",
            "/api/git/pulse?window=all&scope=default&include_churn=0&sync=0",
            _is_git_indexing,
        ),
        (
            "overview_git_pulse_commits",
            "/api/git/pulse/commits?window=all&scope=default&sync=0",
            _is_git_indexing,
        ),
        (
            "overview_updates_limit50",
            "/api/updates?window=30d&scope=default&limit=50",
            _is_updates_core_pending,
        ),
        (
            "overview_updates_limit5",
            "/api/updates?window=30d&scope=default&limit=5",
            _is_updates_core_pending,
        ),
        ("gh_repo_metadata_get", "/api/plugin/github/repo-metadata", lambda _: False),
        ("gh_contributors_get", "/api/plugin/github/contributors", lambda _: False),
        (
            "pulse_git_pulse_30d_churn",
            "/api/git/pulse?window=30d&scope=default&include_churn=1&sync=0",
            _is_git_indexing,
        ),
        (
            "pulse_git_pulse_commits_30d",
            "/api/git/pulse/commits?window=30d&scope=default&sync=0",
            _is_git_indexing,
        ),
        ("pulse_source_refs_branch", "/api/source/refs?kind=branch", lambda _: False),
        ("pulse_source_refs_tag", "/api/source/refs?kind=tag", lambda _: False),
        ("git_refs", "/api/git/refs", lambda _: False),
        ("gh_activity_get", "/api/plugin/github/activity?window=30d", lambda _: False),
        ("gh_releases_get", "/api/plugin/github/releases", lambda _: False),
        (
            "activity_updates_limit50",
            "/api/updates?window=30d&scope=default&limit=50",
            _is_updates_core_pending,
        ),
        ("activity_gh_activity_get", "/api/plugin/github/activity?window=30d", lambda _: False),
        (
            "contributors_git_all",
            "/api/git/contributors?window=all&scope=default&sync=0",
            _is_git_indexing,
        ),
    ]
    results: dict[str, Any] = {}
    top_contributor_id: str | None = None
    for name, path, pending_fn in routes:
        res = _poll_until_ready(base, path, is_pending=pending_fn)
        payload = res.pop("payload", None)
        if name == "contributors_git_all" and isinstance(payload, dict):
            rows = cast("dict[str, Any]", payload).get("rows")
            if isinstance(rows, list) and rows and isinstance(rows[0], dict):
                cid = cast("dict[str, Any]", rows[0]).get("id")
                if isinstance(cid, str):
                    top_contributor_id = cid
        results[name] = res

    if top_contributor_id:
        detail_path = (
            f"/api/git/contributor?id={urllib.parse.quote(top_contributor_id)}"
            "&scope=default&commits_limit=10&include_identities=0&sync=0"
        )
        res = _poll_until_ready(base, detail_path, is_pending=_is_git_indexing)
        res.pop("payload", None)
        results["contributors_git_detail_top1"] = res

    return {"label": label, "routes": results}


def _measure_etag_304(base: str, repeats: int) -> dict[str, Any]:
    """Measure warm 200 vs ``If-None-Match`` ``304 Not Modified`` on key cached routes."""
    out: dict[str, Any] = {}
    sample_n = max(1, repeats)
    targets = (
        ("github_activity_30d", "/api/plugin/github/activity?window=30d"),
        ("github_releases", "/api/plugin/github/releases"),
        ("updates_30d_50", "/api/updates?window=30d&scope=default&limit=50"),
    )
    for key, path in targets:
        st0, ms0, nb0, _, hdrs0 = _http_req(base, path)
        etag = hdrs0.get("etag")
        runs_200: list[float] = []
        for _ in range(sample_n):
            _, ms, _, _, _ = _http_req(base, path)
            runs_200.append(round(ms, 2))
        runs_304: list[float] = []
        st_304: list[int] = []
        nb_304: list[int] = []
        if etag:
            for _ in range(sample_n):
                st, ms, nb, _, _ = _http_req(base, path, extra_headers={"If-None-Match": etag})
                st_304.append(st)
                runs_304.append(round(ms, 2))
                nb_304.append(nb)
        out[key] = {
            "path": path,
            "first_status": st0,
            "first_200_ms": round(ms0, 2),
            "etag": etag,
            "bytes_200": nb0,
            "warm_200_runs_ms": runs_200,
            "warm_200_median_ms": round(statistics.median(runs_200), 2),
            "warm_304_statuses": st_304,
            "warm_304_bytes": nb_304,
            "warm_304_runs_ms": runs_304,
            "warm_304_median_ms": round(statistics.median(runs_304), 2) if runs_304 else None,
        }
    return out


def _summarize_route_matrix(runs: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_route: dict[str, list[Mapping[str, Any]]] = {}
    for run in runs:
        routes = cast("Mapping[str, Mapping[str, Any]]", run.get("routes") or {})
        for name, rec in routes.items():
            by_route.setdefault(name, []).append(rec)
    summary: dict[str, Any] = {}
    for name, items in by_route.items():
        first_ms = [float(i["first_req_ms"]) for i in items]
        total_ms = [float(i["total_to_ready_ms"]) for i in items]
        polls = [int(i["polls"]) for i in items]
        summary[name] = {
            "path": items[0]["path"],
            "first_req_ms_runs": first_ms,
            "first_req_ms_median": round(statistics.median(first_ms), 2),
            "total_to_ready_ms_runs": total_ms,
            "total_to_ready_ms_median": round(statistics.median(total_ms), 2),
            "polls_runs": polls,
            "payload_bytes": items[-1]["payload_bytes"],
            "final_status": items[-1]["final_status"],
            "summary": items[-1]["summary"],
        }
    return summary


def _run_git_microbench(target: Path, runs: int) -> dict[str, Any]:
    """Measure underlying Git subprocess timings on ``target``."""
    cmds: dict[str, list[str]] = {
        "for_each_ref_public": [
            "git",
            "-C",
            str(target),
            "for-each-ref",
            "--sort=-creatordate",
            "refs/heads",
            "refs/remotes",
            "refs/tags",
        ],
        "rev_list_count_head": ["git", "-C", str(target), "rev-list", "--count", "HEAD"],
        "rev_list_count_all": ["git", "-C", str(target), "rev-list", "--count", "--all"],
        "pulse_log_default_all": [
            "git",
            "-C",
            str(target),
            "-c",
            "log.mailmap=false",
            "log",
            "--no-textconv",
            "--no-ext-diff",
            "-z",
            "-n100001",
            "--format=%H%x1f%P%x1f%at%x1f%ct%x1f%an%x1f%ae%x1f%(trailers:key=Co-authored-by,valueonly=true,unfold=true,separator=%x1e)%x1f%s",
            "HEAD",
        ],
        "updates_log_30d_1001": [
            "git",
            "-C",
            str(target),
            "-c",
            "log.mailmap=false",
            "log",
            "--no-textconv",
            "--no-ext-diff",
            "-z",
            "-n1001",
            "--since=30 days ago",
            "--format=%H%x1f%P%x1f%at%x1f%ct%x1f%an%x1f%ae%x1f%s",
            "HEAD",
        ],
    }
    out: dict[str, Any] = {}
    sample_n = max(1, runs)
    for name, cmd in cmds.items():
        times: list[float] = []
        stdout_bytes = 0
        for _ in range(sample_n):
            t0 = time.perf_counter()
            res = subprocess.run(cmd, capture_output=True, check=False)
            ms = (time.perf_counter() - t0) * 1000.0
            if res.returncode == 0:
                times.append(round(ms, 2))
                stdout_bytes = len(res.stdout)
        if times:
            out[name] = {
                "runs_ms": times,
                "median_ms": round(statistics.median(times), 2),
                "stdout_bytes": stdout_bytes,
            }
    return out


def _run_live_github_refreshes(
    metab_cmd: Sequence[str],
    target: Path,
    work_root: Path,
) -> dict[str, Any]:
    """Opt-in controlled cold ``POST /api/plugin/github/*-refresh`` + ``gh-requests`` audit."""
    proc, base, tmp, _ = _start_ephemeral_server(
        metab_cmd, target, work_root, cache_seed=None, live_github=True
    )
    out: dict[str, Any] = {}
    try:
        pulse_res = _poll_until_ready(
            base,
            "/api/git/pulse?window=all&scope=default&include_churn=0&sync=0",
            is_pending=_is_git_indexing,
        )
        top_oids: list[str] = []
        payload = pulse_res.get("payload")
        if isinstance(payload, dict):
            top_contribs = cast("dict[str, Any]", payload).get("top_contributors")
            if isinstance(top_contribs, list):
                for item in cast("list[Any]", top_contribs)[:5]:
                    if isinstance(item, dict):
                        oid = cast("dict[str, Any]", item).get("sample_commit_oid")
                        if isinstance(oid, str):
                            top_oids.append(oid)

        refreshes: list[tuple[str, str, str, dict[str, Any], str]] = [
            (
                "repo_metadata_refresh",
                "/api/plugin/github/repo-metadata-refresh",
                "/api/plugin/github/repo-metadata",
                {},
                "repo_metadata",
            ),
            (
                "activity_refresh",
                "/api/plugin/github/activity-refresh",
                "/api/plugin/github/activity?window=30d",
                {},
                "activity",
            ),
            (
                "releases_refresh",
                "/api/plugin/github/releases-refresh",
                "/api/plugin/github/releases",
                {},
                "releases",
            ),
            (
                "contributors_refresh_top5",
                "/api/plugin/github/contributors-refresh",
                "/api/plugin/github/contributors",
                {"sample_oids": top_oids, "speculative": True},
                "contributors",
            ),
        ]

        for name, post_path, get_path, body, env_key in refreshes:
            t0 = time.perf_counter()
            post_st, post_ms, _, post_json, _ = _http_req(base, post_path, method="POST", body=body)
            env: Any = (
                cast("dict[str, Any]", post_json).get(env_key)
                if isinstance(post_json, dict)
                else None
            )
            env_map: dict[str, Any] | None = (
                cast("dict[str, Any]", env) if isinstance(env, dict) else None
            )
            refreshing = env_map is not None and env_map.get("refreshing") is True
            polls = 0
            final_env: dict[str, Any] | None = env_map
            poll_statuses: list[int] = []
            poll_ms: list[float] = []
            last_etag: str | None = None
            while refreshing and polls < 120:
                time.sleep(0.25)
                polls += 1
                hdrs = {"If-None-Match": last_etag} if last_etag else None
                st, ms, _, get_json, resp_hdrs = _http_req(base, get_path, extra_headers=hdrs)
                poll_statuses.append(st)
                poll_ms.append(round(ms, 2))
                if resp_hdrs.get("etag"):
                    last_etag = resp_hdrs["etag"]
                if st == 304:
                    continue
                final_env = cast("dict[str, Any]", get_json) if isinstance(get_json, dict) else None
                refreshing = final_env is not None and final_env.get("refreshing") is True
            total_ms = (time.perf_counter() - t0) * 1000.0
            out[name] = {
                "post_status": post_st,
                "post_ms": round(post_ms, 2),
                "post_refresh_result": (
                    cast("dict[str, Any]", post_json).get("refresh")
                    if isinstance(post_json, dict)
                    else None
                ),
                "polls_after_post": polls,
                "poll_statuses": poll_statuses,
                "poll_ms_median": round(statistics.median(poll_ms), 2) if poll_ms else None,
                "polls_304_count": sum(1 for s in poll_statuses if s == 304),
                "total_to_settled_ms": round(total_ms, 2),
                "final_summary": _summarize_payload(final_env),
            }

        out["etag_304_after_gh_warm"] = _measure_etag_304(base, repeats=3)
        _, _, _, gh_req_report, _ = _http_req(base, "/api/plugin/github/gh-requests")
        out["gh_requests_report"] = gh_req_report
    finally:
        _stop_ephemeral_server(proc, tmp)
    return out


def run_backend_suite(
    metab_cmd: Sequence[str],
    target: Path,
    work_root: Path,
    *,
    runs: int,
    cache_seed: Path | None,
    live_github: bool,
    prewarm_wait_s: float,
) -> dict[str, Any]:
    """Execute the full backend route, startup-prewarm, and ETag 304 benchmark."""
    report: dict[str, Any] = {
        "git_microbench": _run_git_microbench(target, runs=runs),
    }

    cold_runs: list[dict[str, Any]] = []
    warm_runs: list[dict[str, Any]] = []
    for idx in range(runs):
        proc, base, tmp, _ = _start_ephemeral_server(
            metab_cmd, target, work_root, cache_seed=None, live_github=False
        )
        try:
            cold_runs.append(_run_route_suite(base, f"cold_{idx + 1}"))
            if idx == runs - 1:
                for w_idx in range(runs):
                    warm_runs.append(_run_route_suite(base, f"warm_in_process_{w_idx + 1}"))
        finally:
            _stop_ephemeral_server(proc, tmp)
    report["cold_empty_cache"] = _summarize_route_matrix(cold_runs)
    report["warm_in_process"] = _summarize_route_matrix(warm_runs)

    if cache_seed is not None:
        wd_cold: list[dict[str, Any]] = []
        wd_warm: list[dict[str, Any]] = []
        for idx in range(runs):
            proc, base, tmp, _ = _start_ephemeral_server(
                metab_cmd, target, work_root, cache_seed=cache_seed, live_github=False
            )
            try:
                wd_cold.append(_run_route_suite(base, f"warm_disk_cold_srv_{idx + 1}"))
                if idx == runs - 1:
                    for w_idx in range(runs):
                        wd_warm.append(_run_route_suite(base, f"warm_disk_warm_srv_{w_idx + 1}"))
            finally:
                _stop_ephemeral_server(proc, tmp)
        report["warm_disk_cold_server"] = _summarize_route_matrix(wd_cold)
        report["warm_disk_warm_server"] = _summarize_route_matrix(wd_warm)

    prewarm_runs: list[dict[str, Any]] = []
    etag_304: dict[str, Any] = {}
    for idx in range(runs):
        proc, base, tmp, _ = _start_ephemeral_server(
            metab_cmd, target, work_root, cache_seed=cache_seed, live_github=False
        )
        try:
            if prewarm_wait_s > 0.0:
                time.sleep(prewarm_wait_s)
            prewarm_runs.append(_run_route_suite(base, f"post_prewarm_{idx + 1}"))
            if idx == runs - 1:
                etag_304 = _measure_etag_304(base, repeats=max(3, runs))
        finally:
            _stop_ephemeral_server(proc, tmp)
    report["post_startup_prewarm"] = {
        "wait_s": prewarm_wait_s,
        "routes": _summarize_route_matrix(prewarm_runs),
        "etag_304": etag_304,
    }

    if live_github:
        report["live_github_refreshes"] = _run_live_github_refreshes(metab_cmd, target, work_root)

    return report


# ---------------------------------------------------------------------------
# Browser benchmark suite (via pulse-activity-probe.mjs)
# ---------------------------------------------------------------------------


def _run_probe_node(
    scenarios: Sequence[Mapping[str, Any]],
    work_root: Path,
    *,
    viewport: tuple[int, int],
    timeout_s: float = 240.0,
) -> dict[str, Any]:
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("node was not found on PATH; required for --mode chrome/all")
    work_root.mkdir(parents=True, exist_ok=True)
    profile_dir = Path(tempfile.mkdtemp(prefix="pulse-bench-chrome-", dir=str(work_root)))
    plan_file = profile_dir.with_suffix(".plan.json")
    proc: subprocess.Popen[str] | None = None
    use_new_session = os.name == "posix"
    try:
        plan = {
            "viewport": {"width": viewport[0], "height": viewport[1]},
            "scenarios": list(scenarios),
        }
        plan_file.write_text(json.dumps(plan, allow_nan=False), encoding="utf-8")
        proc = subprocess.Popen(
            [node, str(PROBE_SCRIPT), str(profile_dir), f"@{plan_file}"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=use_new_session,
        )
        try:
            stdout, stderr = proc.communicate(timeout=timeout_s)
        except subprocess.TimeoutExpired as exc:
            _terminate_process_group(proc, started_new_session=use_new_session)
            try:
                stdout, stderr = proc.communicate(timeout=5.0)
            except (OSError, subprocess.SubprocessError):
                stdout, stderr = "", ""
            if stderr:
                sys.stderr.write(stderr)
            raise RuntimeError(
                f"pulse-activity-probe.mjs timed out after {timeout_s:.1f}s"
            ) from exc
        except BaseException:
            _terminate_process_group(proc, started_new_session=use_new_session)
            raise
        _terminate_process_group(proc, started_new_session=use_new_session, grace_s=2.0)
        if stderr:
            sys.stderr.write(stderr)
        if proc.returncode != 0:
            raise RuntimeError(
                f"pulse-activity-probe.mjs failed ({proc.returncode}):\n{stderr}\n{stdout[:1000]}"
            )
        loaded: Any = json.loads(stdout)
        return cast("dict[str, Any]", loaded)
    finally:
        if proc is not None and proc.poll() is None:
            _terminate_process_group(proc, started_new_session=use_new_session)
        plan_file.unlink(missing_ok=True)
        shutil.rmtree(profile_dir, ignore_errors=True)


def run_chrome_suite(
    metab_cmd: Sequence[str],
    target: Path,
    work_root: Path,
    *,
    cache_seed: Path | None,
    live_github: bool,
    viewport: tuple[int, int],
    dwell_ms: int,
) -> dict[str, Any]:
    """Run headless Chrome visual, flicker, and navigation scenarios (A, [B1, B2], C, D1, D2, [D3])."""
    raw_scenarios: dict[str, Any] = {}
    browser_version = ""

    # Scenario A: Cold server, empty cache
    proc_a, base_a, tmp_a, _ = _start_ephemeral_server(
        metab_cmd, target, work_root, cache_seed=None, live_github=live_github
    )
    try:
        out_a = _run_probe_node(
            [
                {
                    "name": "scenario_a_cold_server_cold_cache",
                    "mode": "full_tour",
                    "baseUrl": base_a,
                    "opts": {"overviewDwellMs": dwell_ms, "expectLiveGithub": live_github},
                }
            ],
            work_root,
            viewport=viewport,
        )
        browser_version = str(out_a.get("browser_version") or browser_version)
        raw_scenarios.update(cast("dict[str, Any]", out_a.get("scenarios") or {}))
    finally:
        _stop_ephemeral_server(proc_a, tmp_a)

    # Scenario B1 (if cache_seed) + Scenario C (warm server), followed by B2 sharing tmp_bc's cache
    proc_bc, base_bc, tmp_bc, cache_bc = _start_ephemeral_server(
        metab_cmd, target, work_root, cache_seed=cache_seed, live_github=live_github
    )
    try:
        try:
            tour_list: list[dict[str, Any]] = []
            if cache_seed is not None:
                tour_list.append(
                    {
                        "name": "scenario_b1_cold_server_copied_disk_cache",
                        "mode": "full_tour",
                        "baseUrl": base_bc,
                        "opts": {"overviewDwellMs": dwell_ms, "expectLiveGithub": live_github},
                    }
                )
            else:
                # Warm the server before measuring Scenario C when no cache_seed was supplied
                _run_route_suite(base_bc, "prewarm_for_c")
            tour_list.append(
                {
                    "name": "scenario_c_warm_server_warm_cache",
                    "mode": "full_tour",
                    "baseUrl": base_bc,
                    "opts": {
                        "overviewDwellMs": dwell_ms,
                        "doWarmTabRoundTrip": True,
                        "expectLiveGithub": live_github,
                    },
                }
            )
            out_bc = _run_probe_node(tour_list, work_root, viewport=viewport)
            browser_version = str(out_bc.get("browser_version") or browser_version)
            raw_scenarios.update(cast("dict[str, Any]", out_bc.get("scenarios") or {}))
        finally:
            _stop_ephemeral_server(proc_bc, tmp_bc, keep_tmp=cache_seed is not None)

        # Scenario B2: Cold server against the freshly refreshed disk cache from B1
        if cache_seed is not None:
            proc_b2, base_b2, tmp_b2, _ = _start_ephemeral_server(
                metab_cmd,
                target,
                work_root,
                cache_dir_override=cache_bc,
                live_github=live_github,
            )
            try:
                out_b2 = _run_probe_node(
                    [
                        {
                            "name": "scenario_b2_cold_server_fresh_disk_cache",
                            "mode": "full_tour",
                            "baseUrl": base_b2,
                            "opts": {"overviewDwellMs": dwell_ms, "expectLiveGithub": live_github},
                        }
                    ],
                    work_root,
                    viewport=viewport,
                )
                raw_scenarios.update(cast("dict[str, Any]", out_b2.get("scenarios") or {}))
            finally:
                _stop_ephemeral_server(proc_b2, tmp_b2)
    finally:
        shutil.rmtree(tmp_bc, ignore_errors=True)

    # Targeted Scenarios D1 (exact Overview dwell -> click Activity), D2 (direct cold), D3 (direct seeded)
    d_specs: list[tuple[str, str, Path | None]] = [
        ("d1_dwell_click_activity", "dwell_click_activity", cache_seed),
        ("d2_direct_activity_cold", "direct_activity", None),
    ]
    if cache_seed is not None:
        d_specs.append(("d3_direct_activity_seeded", "direct_activity", cache_seed))

    for sc_name, sc_mode, sc_seed in d_specs:
        proc_d, base_d, tmp_d, _ = _start_ephemeral_server(
            metab_cmd, target, work_root, cache_seed=sc_seed, live_github=live_github
        )
        try:
            out_d = _run_probe_node(
                [
                    {
                        "name": sc_name,
                        "mode": sc_mode,
                        "baseUrl": base_d,
                        "opts": {"overviewDwellMs": dwell_ms, "expectLiveGithub": live_github},
                    }
                ],
                work_root,
                viewport=viewport,
            )
            raw_scenarios.update(cast("dict[str, Any]", out_d.get("scenarios") or {}))
        finally:
            _stop_ephemeral_server(proc_d, tmp_d)

    analyzed = {
        name: analyze_chrome_scenario(cast("Mapping[str, Any]", payload))
        for name, payload in raw_scenarios.items()
    }
    return {
        "browser_version": browser_version,
        "viewport": f"{viewport[0]}x{viewport[1]}",
        "dwell_ms": dwell_ms,
        "scenarios": analyzed,
    }


# ---------------------------------------------------------------------------
# Schema-valid experiment snippet & Markdown report generation
# ---------------------------------------------------------------------------


def build_diagnostic_observations(
    backend: Mapping[str, Any] | None,
    chrome: Mapping[str, Any] | None,
    score_report: Mapping[str, Any],
    *,
    condition: str,
    runs: int,
) -> list[dict[str, Any]]:
    """Build ``experiment.schema.yaml``-compliant diagnostic ``observations``."""
    obs: list[dict[str, Any]] = []

    def _add(
        phase: str,
        scenario: str,
        metric: str,
        unit: str,
        statistic: str,
        sample_count: int,
        value: float,
    ) -> None:
        obs.append(
            {
                "phase": phase,
                "scenario": scenario,
                "condition": condition,
                "metric": metric,
                "unit": unit,
                "statistic": statistic,
                "sample_count": max(1, sample_count),
                "value": round(float(value), 5),
            }
        )

    _add(
        "navigation_api",
        "composite_rubric_v1",
        "weighted_score",
        "points",
        "sample",
        1,
        float(score_report["weighted_score"]),
    )
    for cname, cdata in cast(
        "Mapping[str, Mapping[str, Any]]", score_report.get("components") or {}
    ).items():
        phase = (
            "browser_rendering"
            if cname == "visual_stability"
            else "browser_navigation"
            if cname in ("overview_landing", "tab_responsiveness")
            else "provider"
            if cname == "provider_refresh"
            else "navigation_api"
        )
        _add(
            phase,
            "composite_rubric_v1",
            f"component_{cname}",
            "points",
            "sample",
            1,
            float(cdata["score"]),
        )

    if backend:
        post_routes = cast(
            "Mapping[str, Mapping[str, Any]]",
            cast("Mapping[str, Any]", backend.get("post_startup_prewarm") or {}).get("routes")
            or {},
        )
        warm_routes = cast(
            "Mapping[str, Mapping[str, Any]]",
            backend.get("warm_disk_warm_server") or backend.get("warm_in_process") or {},
        )
        for scenario_name, table in (
            ("post_startup_prewarm", post_routes),
            ("warm_server", warm_routes),
        ):
            for rname in (
                "overview_git_pulse",
                "pulse_git_pulse_30d_churn",
                "overview_updates_limit50",
                "pulse_source_refs_branch",
                "contributors_git_detail_top1",
                "gh_activity_get",
                "gh_releases_get",
            ):
                rec = table.get(rname)
                if rec and isinstance(rec.get("total_to_ready_ms_median"), int | float):
                    _add(
                        "navigation_api",
                        scenario_name,
                        rname,
                        "ms",
                        "median",
                        runs,
                        float(rec["total_to_ready_ms_median"]),
                    )
        live_gh = cast("Mapping[str, Any]", backend.get("live_github_refreshes") or {})
        for job_key in ("activity_refresh", "releases_refresh"):
            job = cast("Mapping[str, Any]", live_gh.get(job_key) or {})
            if isinstance(job.get("total_to_settled_ms"), int | float):
                _add(
                    "provider",
                    "cold_github_refresh",
                    job_key,
                    "ms",
                    "sample",
                    1,
                    float(job["total_to_settled_ms"]),
                )

    if chrome:
        for sc_name, sc in cast(
            "Mapping[str, Mapping[str, Any]]", chrome.get("scenarios") or {}
        ).items():
            _add(
                "browser_rendering",
                sc_name,
                "recreated_loading",
                "count",
                "sample",
                1,
                float(sc.get("recreated_loading", 0)),
            )
            _add(
                "browser_rendering",
                sc_name,
                "strobe_transitions",
                "count",
                "sample",
                1,
                float(sc.get("strobe_transitions", 0)),
            )
            _add(
                "browser_rendering",
                sc_name,
                "cls_total",
                "ratio",
                "sample",
                1,
                float(sc.get("cls_total", 0.0)),
            )
            if isinstance(sc.get("activity_first_rows_ms"), int | float):
                _add(
                    "browser_navigation",
                    sc_name,
                    "activity_first_rows",
                    "ms",
                    "sample",
                    1,
                    float(sc["activity_first_rows_ms"]),
                )

    return obs


def build_experiment_snippet(
    *,
    mode: str,
    runs: int,
    viewport: str,
    browser_label: str,
    target_files: int,
    live_github: bool,
    score_report: Mapping[str, Any],
    observations: Sequence[Mapping[str, Any]] | None = None,
    paired_results: Sequence[Mapping[str, Any]] | None = None,
    paired_score_diff: Mapping[str, Any] | None = None,
    control_label: str = "control",
    candidate_label: str = "candidate",
) -> dict[str, Any]:
    """Generate a drop-in ``experiment.schema.yaml``-compliant payload."""
    is_paired = paired_results is not None
    annotations: list[dict[str, str]] = [
        {
            "kind": "finding",
            "text": (
                f"Rubric v{SCORE_RUBRIC_VERSION} weighted composite score: "
                f"{score_report['weighted_score']:.1f}/100 "
                f"(min component {score_report['min_component_score']:.1f})."
            ),
        }
    ]
    if not live_github:
        annotations.append(
            {
                "kind": "limitation",
                "text": "Offline run (--live-github omitted); provider_refresh excluded and weights re-normalized.",
            }
        )
    if paired_score_diff is not None:
        regs = cast("list[Mapping[str, Any]]", paired_score_diff.get("component_regressions") or [])
        if regs:
            reg_parts: list[str] = []
            for r in regs:
                delta = r.get("delta")
                if isinstance(delta, int | float):
                    reg_parts.append(f"{r['component']} ({delta:+.1f})")
                else:
                    reason = str(r.get("reason") or "missing_in_candidate")
                    reg_parts.append(f"{r['component']} ({reason})")
            reg_names = ", ".join(reg_parts)
            annotations.append(
                {
                    "kind": "limitation",
                    "text": f"Anti-tradeoff guard flagged component regression(s): {reg_names}.",
                }
            )

    method: dict[str, Any] = {
        "runs_per_condition": max(1, runs),
        "interleaved": is_paired,
    }
    if is_paired:
        method["control"] = control_label
        method["candidate"] = candidate_label
    else:
        method["candidate"] = candidate_label

    payload: dict[str, Any] = {
        "id": "exp-000",
        "title": f"Pulse, Activity, and Contributors Benchmark ({mode})",
        "date": datetime.now(UTC).strftime("%Y-%m-%d"),
        "hypotheses": ["H122", "H123"],
        "subject": {
            "corpus": "Local Git repository checkout",
            "corpus_files": max(1, target_files),
            "host_system": f"{platform.system()} {platform.machine()}",
            "browser": browser_label or "None, loopback HTTP only",
            "viewport": viewport,
            "cold": True,
        },
        "method": method,
        "annotations": annotations,
        "verdict": {
            "decision": "unresolved" if is_paired else "diagnostic",
            "primary_metric": "pulse_activity_weighted_score",
            "reason": (
                "Generated paired summary; review component regressions and ranges before finalizing verdict."
                if is_paired
                else "Automated diagnostic benchmark capture from pulse_activity_bench.py."
            ),
        },
    }
    if is_paired:
        payload["results"] = list(paired_results or [])
    else:
        payload["observations"] = list(observations or [])
    return {"experiment": payload}


def render_summary_markdown(summary: Mapping[str, Any]) -> str:
    """Render a concise Markdown report for ``summary.md``."""
    lines: list[str] = [
        "# Pulse, Activity, and Contributors Benchmark Summary",
        "",
        f"- **Mode:** `{summary['mode']}`",
        f"- **Runs per regime:** `{summary['runs']}`",
        f"- **Live GitHub refreshes:** `{summary['live_github']}`",
        f"- **Viewport:** `{summary['viewport']}`",
        f"- **Overview dwell:** `{summary['dwell_ms']} ms`",
        f"- **Rubric version:** `v{SCORE_RUBRIC_VERSION}`",
        "",
    ]

    if summary.get("paired"):
        diff = cast("Mapping[str, Any]", summary["score_comparison"])
        lines.extend(
            [
                "## Paired Composite Score (Control vs Candidate)",
                "",
                f"- **Control:** `{diff['control_weighted_score']:.1f} / 100.0` "
                f"(min component `{diff['control_min_component_score']:.1f}`)",
                f"- **Candidate:** `{diff['candidate_weighted_score']:.1f} / 100.0` "
                f"(min component `{diff['candidate_min_component_score']:.1f}`)",
                f"- **Delta:** `{diff['delta']:+.1f}` points",
                f"- **Anti-tradeoff guard:** `{'PASS' if diff['anti_tradeoff_ok'] else 'FLAGGED'}`",
                "",
                "| Component | Control | Candidate | Delta |",
                "| --- | ---: | ---: | ---: |",
            ]
        )
        for cname, cdelta in cast(
            "Mapping[str, Mapping[str, float | None]]", diff.get("component_deltas") or {}
        ).items():
            c_val = cdelta.get("control")
            n_val = cdelta.get("candidate")
            d_val = cdelta.get("delta")
            c_str = f"{c_val:.1f}" if isinstance(c_val, int | float) else "missing"
            n_str = f"{n_val:.1f}" if isinstance(n_val, int | float) else "missing"
            d_str = f"{d_val:+.1f}" if isinstance(d_val, int | float) else "-"
            lines.append(f"| `{cname}` | {c_str} | {n_str} | {d_str} |")
        lines.append("")
        regs = cast("list[Mapping[str, Any]]", diff.get("component_regressions") or [])
        if regs:
            lines.append("### Component Regressions (> 2.0 pts or Missing)")
            lines.append("")
            for reg in regs:
                c_sc = reg.get("control_score")
                n_sc = reg.get("candidate_score")
                d_sc = reg.get("delta")
                c_sc_str = f"{float(c_sc):.1f}" if isinstance(c_sc, int | float) else "missing"
                if isinstance(n_sc, int | float) and isinstance(d_sc, int | float):
                    lines.append(
                        f"- `{reg['component']}`: {c_sc_str} -> "
                        f"{float(n_sc):.1f} ({float(d_sc):+.1f} pts)"
                    )
                else:
                    reason = str(reg.get("reason") or "missing_in_candidate")
                    lines.append(f"- `{reg['component']}`: {c_sc_str} -> missing ({reason})")
            lines.append("")
        results = cast("list[Mapping[str, Any]]", summary.get("paired_results") or [])
        if results:
            lines.extend(
                [
                    "## Paired Metric Results",
                    "",
                    "| Metric | Control Median | Candidate Median | Change | Overlapping |",
                    "| --- | ---: | ---: | ---: | --- |",
                ]
            )
            for row in results:
                chg = f"{row['change_pct']:+.1f}%" if "change_pct" in row else "-"
                lines.append(
                    f"| `{row['metric']}` | {row['control_median']} | {row['candidate_median']} | "
                    f"{chg} | {row['overlapping']} |"
                )
            lines.append("")
    else:
        score = cast("Mapping[str, Any]", summary["score"])
        lines.extend(
            [
                "## Weighted Composite Performance Score",
                "",
                f"- **Overall weighted score:** **`{score['weighted_score']:.1f} / 100.0`**",
                f"- **Minimum component score:** `{score['min_component_score']:.1f} / 100.0`",
                "",
                "| Component | Active Weight | Sub-Score | Weighted Points |",
                "| --- | ---: | ---: | ---: |",
            ]
        )
        for cname, cdata in cast(
            "Mapping[str, Mapping[str, Any]]", score.get("components") or {}
        ).items():
            lines.append(
                f"| `{cname}` | {float(cdata['weight']) * 100:.1f}% | "
                f"{float(cdata['score']):.1f} | {float(cdata['weighted_points']):.2f} |"
            )
        lines.append("")

        backend = cast("Mapping[str, Any] | None", summary.get("backend"))
        if backend:
            warm = cast(
                "Mapping[str, Mapping[str, Any]]",
                backend.get("warm_disk_warm_server") or backend.get("warm_in_process") or {},
            )
            pre = cast(
                "Mapping[str, Mapping[str, Any]]",
                cast("Mapping[str, Any]", backend.get("post_startup_prewarm") or {}).get("routes")
                or {},
            )
            lines.extend(
                [
                    "## Backend Route Latencies (Median ms)",
                    "",
                    "| Route | Post-Prewarm Cold (ms) | Warm Server (ms) | Bytes |",
                    "| --- | ---: | ---: | ---: |",
                ]
            )
            for rname in sorted(set(warm.keys()) | set(pre.keys())):
                p_med = pre.get(rname, {}).get("total_to_ready_ms_median")
                w_med = warm.get(rname, {}).get("total_to_ready_ms_median")
                nbytes = warm.get(rname, pre.get(rname, {})).get("payload_bytes", "-")
                p_str = f"{p_med:.1f}" if isinstance(p_med, int | float) else "-"
                w_str = f"{w_med:.1f}" if isinstance(w_med, int | float) else "-"
                lines.append(f"| `{rname}` | {p_str} | {w_str} | {nbytes} |")
            lines.append("")

        chrome = cast("Mapping[str, Any] | None", summary.get("chrome"))
        if chrome:
            lines.extend(
                [
                    "## Chrome Visual Stability and Navigation",
                    "",
                    "| Scenario | RECREATED_LOADING | Strobes | Breathing (ms) | README Jump (px) | Max Tab CLS | 304s |",
                    "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
                ]
            )
            for sc_name, sc in cast(
                "Mapping[str, Mapping[str, Any]]", chrome.get("scenarios") or {}
            ).items():
                lines.append(
                    f"| `{sc_name}` | {sc['recreated_loading']} | {sc['strobe_transitions']} | "
                    f"{sc['breathing_span_ms']:.1f} | {sc['readme_jump_px']:.1f} | "
                    f"{sc['max_tab_cls']:.5f} | {sc['not_modified_304_count']} |"
                )
            lines.append("")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Interleaved paired A/B runner
# ---------------------------------------------------------------------------


def _run_paired_comparison(
    args: argparse.Namespace,
    weights: Mapping[str, float],
    viewport: tuple[int, int],
    target: Path,
    cache_seed: Path | None,
    out_dir: Path,
) -> dict[str, Any]:
    """Run interleaved control vs candidate rounds on identical cache regimes."""
    control_cmd = resolve_metab_command(args.baseline_metab)
    candidate_cmd = resolve_metab_command(args.candidate_metab)
    work_root = out_dir / "_ephemeral"

    control_series: list[dict[str, Any]] = []
    candidate_series: list[dict[str, Any]] = []

    for pair_idx in range(args.runs):
        order: list[tuple[str, list[str], list[dict[str, Any]]]] = [
            ("control", control_cmd, control_series),
            ("candidate", candidate_cmd, candidate_series),
        ]
        if pair_idx % 2 == 1:
            order.reverse()
        for side, cmd, bucket in order:
            print(f"[pair {pair_idx + 1}/{args.runs}] measuring {side}...", flush=True)
            b_res: dict[str, Any] | None = None
            c_res: dict[str, Any] | None = None
            if args.mode in ("backend", "all"):
                b_res = run_backend_suite(
                    cmd,
                    target,
                    work_root,
                    runs=1,
                    cache_seed=cache_seed,
                    live_github=args.live_github,
                    prewarm_wait_s=args.prewarm_wait_s,
                )
            if args.mode in ("chrome", "all"):
                c_res = run_chrome_suite(
                    cmd,
                    target,
                    work_root,
                    cache_seed=cache_seed,
                    live_github=args.live_github,
                    viewport=viewport,
                    dwell_ms=args.dwell_ms,
                )
            flat = extract_rubric_metrics(b_res, c_res)
            score = compute_weighted_score(flat, weights=weights)
            bucket.append({"backend": b_res, "chrome": c_res, "metrics": flat, "score": score})

    def _median_metrics(series: Sequence[Mapping[str, Any]]) -> dict[str, float | None]:
        keys = sorted({k for item in series for k in cast("Mapping[str, Any]", item["metrics"])})
        agg: dict[str, float | None] = {}
        for key in keys:
            vals = [
                float(cast("Mapping[str, Any]", item["metrics"])[key])
                for item in series
                if isinstance(cast("Mapping[str, Any]", item["metrics"]).get(key), int | float)
            ]
            agg[key] = round(statistics.median(vals), 4) if vals else None
        return agg

    ctrl_agg_metrics = _median_metrics(control_series)
    cand_agg_metrics = _median_metrics(candidate_series)
    ctrl_score = compute_weighted_score(ctrl_agg_metrics, weights=weights)
    cand_score = compute_weighted_score(cand_agg_metrics, weights=weights)
    score_diff = compare_weighted_scores(ctrl_score, cand_score)

    paired_results: list[dict[str, Any]] = [
        summarize_paired_metric(
            "pulse_activity_weighted_score",
            [
                float(cast("Mapping[str, Any]", x["score"])["weighted_score"])
                for x in control_series
            ],
            [
                float(cast("Mapping[str, Any]", x["score"])["weighted_score"])
                for x in candidate_series
            ],
        )
    ]
    shared_metric_keys = sorted(set(ctrl_agg_metrics.keys()) & set(cand_agg_metrics.keys()))
    for mkey in shared_metric_keys:
        c_vals = [
            float(cast("Mapping[str, Any]", item["metrics"])[mkey])
            for item in control_series
            if isinstance(cast("Mapping[str, Any]", item["metrics"]).get(mkey), int | float)
        ]
        n_vals = [
            float(cast("Mapping[str, Any]", item["metrics"])[mkey])
            for item in candidate_series
            if isinstance(cast("Mapping[str, Any]", item["metrics"]).get(mkey), int | float)
        ]
        if c_vals and n_vals:
            paired_results.append(summarize_paired_metric(mkey, c_vals, n_vals))

    return {
        "paired": True,
        "mode": args.mode,
        "runs": args.runs,
        "live_github": args.live_github,
        "viewport": args.viewport,
        "dwell_ms": args.dwell_ms,
        "rubric_version": SCORE_RUBRIC_VERSION,
        "control_score": ctrl_score,
        "candidate_score": cand_score,
        "score_comparison": score_diff,
        "paired_results": paired_results,
        "control_runs": control_series,
        "candidate_runs": candidate_series,
    }


# ---------------------------------------------------------------------------
# CLI argument parsing & entrypoint
# ---------------------------------------------------------------------------


def parse_viewport(raw: str) -> tuple[int, int]:
    """Parse ``WxH`` viewport strings such as ``1440x900``."""
    match = re.fullmatch(r"(\d+)x(\d+)", raw.strip())
    if match is None:
        raise ValueError(f"invalid --viewport {raw!r}; expected WxH such as 1440x900")
    width, height = int(match.group(1)), int(match.group(2))
    if width < 320 or height < 240:
        raise ValueError(f"--viewport {raw!r} is too small (minimum 320x240)")
    return width, height


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Repeatable visual, frontend, and backend benchmark suite for "
            "Repository Pulse, Activity, and Contributors."
        )
    )
    parser.add_argument(
        "--mode",
        choices=("backend", "chrome", "all"),
        default="all",
        help="Benchmark dimensions to run (default: all).",
    )
    parser.add_argument(
        "--target",
        default=str(REPO),
        help="Git repository checkout to serve (default: current repository root).",
    )
    parser.add_argument(
        "--runs",
        type=int,
        default=3,
        help="Cold/warm repeats per regime or interleaved pairs in A/B mode (default: 3).",
    )
    parser.add_argument(
        "--cache-seed",
        default="",
        help=(
            "Optional existing repository cache directory copied read-only into an ephemeral "
            "0o700 directory for warm/stale-disk scenarios; never mutated."
        ),
    )
    parser.add_argument(
        "--live-github",
        action="store_true",
        help=(
            "Opt in to live POST /api/plugin/github/*-refresh and gh-requests auditing. "
            "Omitted by default so offline reruns spend 0 GitHub API quota."
        ),
    )
    parser.add_argument(
        "--baseline-metab",
        default="",
        help="Control metab executable for interleaved paired A/B comparison.",
    )
    parser.add_argument(
        "--candidate-metab",
        default="",
        help="Candidate metab executable for interleaved paired A/B comparison.",
    )
    parser.add_argument(
        "--metab",
        default="",
        help="Single-build metab executable (defaults to .venv/bin/metab or python -m metabrowser).",
    )
    parser.add_argument(
        "--viewport",
        default="1440x900",
        help="Chrome viewport WxH (default: 1440x900).",
    )
    parser.add_argument(
        "--dwell-ms",
        type=int,
        default=3000,
        help="Overview dwell duration in ms before clicking Activity/Pulse/Contributors (default: 3000).",
    )
    parser.add_argument(
        "--prewarm-wait-s",
        type=float,
        default=3.0,
        help="Seconds to let server startup pre-warming run before post-prewarm cold reads (default: 3.0).",
    )
    parser.add_argument(
        "--weights",
        default="",
        help="Optional TOML or JSON file overriding default component weights.",
    )
    parser.add_argument(
        "--out",
        default="",
        help=(
            "Output directory for summary.json, summary.md, and experiment-snippet.yaml "
            "(default: .bench/pulse-activity/<timestamp>)."
        ),
    )
    return parser


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    if args.runs < 1:
        parser.error("--runs must be >= 1")
    if args.dwell_ms < 0:
        parser.error("--dwell-ms must be >= 0")
    if args.prewarm_wait_s < 0.0:
        parser.error("--prewarm-wait-s must be >= 0")
    if bool(args.baseline_metab) != bool(args.candidate_metab):
        parser.error("--baseline-metab and --candidate-metab must be passed together")
    if args.baseline_metab and args.metab:
        parser.error("--metab cannot be combined with --baseline-metab / --candidate-metab")
    try:
        parse_viewport(args.viewport)
    except ValueError as exc:
        parser.error(str(exc))
    return args


def _count_tracked_files(target: Path) -> int:
    try:
        res = subprocess.run(
            ["git", "-C", str(target), "ls-files"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if res.returncode == 0:
            return max(1, sum(1 for line in res.stdout.splitlines() if line.strip()))
    except (OSError, subprocess.SubprocessError):
        pass
    return 1


def format_paired_labels(baseline_path: str, candidate_path: str) -> tuple[str, str]:
    """Build distinct, non-absolute control/candidate labels for ``experiment-snippet.yaml``."""
    p_ctrl = Path(os.path.normpath(os.path.expanduser(baseline_path)))
    p_cand = Path(os.path.normpath(os.path.expanduser(candidate_path)))
    if p_ctrl.name and p_cand.name and p_ctrl.name != p_cand.name:
        return p_ctrl.name, p_cand.name

    ctrl_parts = [p for p in p_ctrl.parts if p not in ("", os.sep, "/")]
    cand_parts = [p for p in p_cand.parts if p not in ("", os.sep, "/")]
    max_depth = min(len(ctrl_parts), len(cand_parts))
    for depth in range(2, max_depth + 1):
        c_tail = "/".join(ctrl_parts[-depth:])
        n_tail = "/".join(cand_parts[-depth:])
        if c_tail != n_tail:
            return f"control ({c_tail})", f"candidate ({n_tail})"

    if ctrl_parts != cand_parts:
        c_tail = "/".join(ctrl_parts[-min(len(ctrl_parts), 3) :]) or "metab"
        n_tail = "/".join(cand_parts[-min(len(cand_parts), 3) :]) or "metab"
        return f"control ({c_tail})", f"candidate ({n_tail})"
    base_name = p_ctrl.name or "metab"
    return f"control ({base_name})", f"candidate ({base_name})"


def _handle_sigterm(signum: int, _frame: Any) -> None:
    raise SystemExit(128 + signum)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    viewport = parse_viewport(args.viewport)
    target = Path(args.target).expanduser().resolve()
    if not target.is_dir():
        raise SystemExit(f"--target directory does not exist: {target}")
    cache_seed = Path(args.cache_seed).expanduser().resolve() if args.cache_seed else None
    if cache_seed is not None and not cache_seed.is_dir():
        raise SystemExit(f"--cache-seed directory does not exist: {cache_seed}")
    weights = load_weights(Path(args.weights).expanduser().resolve() if args.weights else None)

    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%SZ")
    out_dir = (
        Path(args.out).expanduser().resolve()
        if args.out
        else (REPO / ".bench" / "pulse-activity" / stamp)
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    work_root = out_dir / "_ephemeral"
    target_files = _count_tracked_files(target)

    prev_sigterm: Any = None
    sigterm_installed = False
    try:
        prev_sigterm = signal.signal(signal.SIGTERM, _handle_sigterm)
        sigterm_installed = True
    except (ValueError, OSError, AttributeError):
        sigterm_installed = False

    try:
        if args.baseline_metab and args.candidate_metab:
            summary = _run_paired_comparison(args, weights, viewport, target, cache_seed, out_dir)
            browser_label = (
                "Headless Chrome" if args.mode in ("chrome", "all") else "None, loopback HTTP only"
            )
            control_label, candidate_label = format_paired_labels(
                args.baseline_metab, args.candidate_metab
            )
            snippet = build_experiment_snippet(
                mode=args.mode,
                runs=args.runs,
                viewport=args.viewport,
                browser_label=browser_label,
                target_files=target_files,
                live_github=args.live_github,
                score_report=cast("Mapping[str, Any]", summary["candidate_score"]),
                paired_results=cast("list[Mapping[str, Any]]", summary["paired_results"]),
                paired_score_diff=cast("Mapping[str, Any]", summary["score_comparison"]),
                control_label=control_label,
                candidate_label=candidate_label,
            )
        else:
            metab_cmd = resolve_metab_command(args.metab or None)
            backend_res: dict[str, Any] | None = None
            chrome_res: dict[str, Any] | None = None
            if args.mode in ("backend", "all"):
                print("[pulse-bench] running backend suite...", flush=True)
                backend_res = run_backend_suite(
                    metab_cmd,
                    target,
                    work_root,
                    runs=args.runs,
                    cache_seed=cache_seed,
                    live_github=args.live_github,
                    prewarm_wait_s=args.prewarm_wait_s,
                )
            if args.mode in ("chrome", "all"):
                print("[pulse-bench] running Chrome visual & navigation suite...", flush=True)
                chrome_res = run_chrome_suite(
                    metab_cmd,
                    target,
                    work_root,
                    cache_seed=cache_seed,
                    live_github=args.live_github,
                    viewport=viewport,
                    dwell_ms=args.dwell_ms,
                )
            flat_metrics = extract_rubric_metrics(backend_res, chrome_res)
            score_report = compute_weighted_score(flat_metrics, weights=weights)
            observations = build_diagnostic_observations(
                backend_res,
                chrome_res,
                score_report,
                condition="candidate",
                runs=args.runs,
            )
            browser_label = (
                str(chrome_res.get("browser_version") or "Headless Chrome")
                if chrome_res is not None
                else "None, loopback HTTP only"
            )
            summary = {
                "paired": False,
                "mode": args.mode,
                "runs": args.runs,
                "live_github": args.live_github,
                "viewport": args.viewport,
                "dwell_ms": args.dwell_ms,
                "rubric_version": SCORE_RUBRIC_VERSION,
                "metrics": flat_metrics,
                "score": score_report,
                "backend": backend_res,
                "chrome": chrome_res,
                "observations": observations,
            }
            snippet = build_experiment_snippet(
                mode=args.mode,
                runs=args.runs,
                viewport=args.viewport,
                browser_label=browser_label,
                target_files=target_files,
                live_github=args.live_github,
                score_report=score_report,
                observations=observations,
            )

        (out_dir / "summary.json").write_text(
            json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8"
        )
        (out_dir / "summary.md").write_text(render_summary_markdown(summary), encoding="utf-8")
        (out_dir / "experiment-snippet.yaml").write_text(
            yaml.safe_dump(snippet, sort_keys=False),
            encoding="utf-8",
        )
        score_val = (
            cast("Mapping[str, Any]", summary["score_comparison"])["candidate_weighted_score"]
            if summary.get("paired")
            else cast("Mapping[str, Any]", summary["score"])["weighted_score"]
        )
        print(
            f"wrote {out_dir / 'summary.json'} (weighted_score={score_val:.1f}/100.0)", flush=True
        )
        return 0
    finally:
        if sigterm_installed:
            with contextlib.suppress(ValueError, OSError, AttributeError):
                signal.signal(signal.SIGTERM, prev_sigterm)
        shutil.rmtree(work_root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
