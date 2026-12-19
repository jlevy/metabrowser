"""Reusable validity and budget checks for browser performance loops.

The browser runtime and an application adapter produce one flat JSON record.
This module decides whether that record is admissible and whether an absolute
budget passed. It deliberately knows no Metabrowser DOM selectors or routes;
another web application can use it with its own TOML budget file.
"""

from __future__ import annotations

import math
import tomllib
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from typing import Any, Literal, cast

BudgetPolicy = Literal["gate", "target"]
BudgetAggregation = Literal["every_run", "series_tail"]
IssueKind = Literal["invalid", "budget"]
CONFIG_SCHEMA = "web-performance-budgets/v1"


@dataclass(frozen=True)
class MetricBudget:
    """One upper bound and whether it blocks acceptance."""

    metric: str
    category: str
    maximum: float
    policy: BudgetPolicy
    required: bool
    description: str
    aggregation: BudgetAggregation = "every_run"
    p95_maximum: float | None = None
    paired_ratio_maximum: float | None = None


@dataclass(frozen=True)
class PerformanceRequirements:
    """Facts a browser record must establish before its numbers are usable."""

    profile_schema: str
    responsiveness_source: str
    vitals_source: str
    require_visible: bool
    require_interactions: bool
    minimum_interaction_inputs: int
    minimum_interaction_coverage_pct: float
    require_no_label_overflow: bool
    require_no_fetch_concurrency_overflow: bool
    require_no_resource_overflow: bool
    required_observers: tuple[str, ...]
    required_fields: tuple[str, ...]
    minimum_runs_per_condition: int
    completion_field: str | None
    completion_values: tuple[str, ...]


@dataclass(frozen=True)
class PerformanceConfig:
    """Portable browser-run requirements plus application-selected budgets."""

    requirements: PerformanceRequirements
    budgets: tuple[MetricBudget, ...]


@dataclass(frozen=True)
class PerformanceIssue:
    """One reason a run or series is invalid or exceeds a budget."""

    kind: IssueKind
    code: str
    message: str
    metric: str | None = None
    actual: float | None = None
    maximum: float | None = None
    policy: BudgetPolicy | None = None
    aggregation: BudgetAggregation = "every_run"


def _table(raw: object, name: str) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError(f"{name} must be a TOML table")
    return cast("dict[str, Any]", raw)


def load_performance_config(path: Path) -> PerformanceConfig:
    """Load a reusable performance contract from TOML."""
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    if raw.get("schema") != CONFIG_SCHEMA:
        raise ValueError(f"schema must be {CONFIG_SCHEMA!r}")
    requirements_raw = _table(raw.get("requirements"), "requirements")
    observers_raw = requirements_raw.get("required_observers", [])
    if not isinstance(observers_raw, list):
        raise ValueError("requirements.required_observers must be an array of strings")
    observer_values = cast("list[object]", observers_raw)
    if not all(isinstance(value, str) for value in observer_values):
        raise ValueError("requirements.required_observers must be an array of strings")
    required_observers = cast("list[str]", observer_values)
    required_fields_raw = requirements_raw.get("required_fields", [])
    if not isinstance(required_fields_raw, list):
        raise ValueError("requirements.required_fields must be an array of strings")
    required_field_objects = cast("list[object]", required_fields_raw)
    if not all(isinstance(value, str) and value for value in required_field_objects):
        raise ValueError("requirements.required_fields must be an array of non-empty strings")
    required_fields = cast("list[str]", required_field_objects)
    completion_values_raw = requirements_raw.get("completion_values", [])
    if not isinstance(completion_values_raw, list):
        raise ValueError("requirements.completion_values must be an array of strings")
    completion_value_objects = cast("list[object]", completion_values_raw)
    if not all(isinstance(value, str) for value in completion_value_objects):
        raise ValueError("requirements.completion_values must be an array of strings")
    completion_values = cast("list[str]", completion_value_objects)
    profile_schema = requirements_raw.get("profile_schema")
    responsiveness_source = requirements_raw.get("responsiveness_source")
    vitals_source = requirements_raw.get("vitals_source")
    if not isinstance(profile_schema, str) or not profile_schema:
        raise ValueError("requirements.profile_schema must be a non-empty string")
    if not isinstance(responsiveness_source, str) or not responsiveness_source:
        raise ValueError("requirements.responsiveness_source must be a non-empty string")
    if not isinstance(vitals_source, str) or not vitals_source:
        raise ValueError("requirements.vitals_source must be a non-empty string")
    minimum_runs = requirements_raw.get("minimum_runs_per_condition", 1)
    if not isinstance(minimum_runs, int) or isinstance(minimum_runs, bool) or minimum_runs < 1:
        raise ValueError("requirements.minimum_runs_per_condition must be a positive integer")
    minimum_interaction_inputs = requirements_raw.get("minimum_interaction_inputs", 1)
    if (
        not isinstance(minimum_interaction_inputs, int)
        or isinstance(minimum_interaction_inputs, bool)
        or minimum_interaction_inputs < 1
    ):
        raise ValueError("requirements.minimum_interaction_inputs must be a positive integer")
    minimum_interaction_coverage_pct = requirements_raw.get("minimum_interaction_coverage_pct", 0)
    if (
        not isinstance(minimum_interaction_coverage_pct, (int, float))
        or isinstance(minimum_interaction_coverage_pct, bool)
        or not math.isfinite(float(minimum_interaction_coverage_pct))
        or not 0 <= float(minimum_interaction_coverage_pct) <= 100
    ):
        raise ValueError("requirements.minimum_interaction_coverage_pct must be between 0 and 100")
    completion_field_raw = requirements_raw.get("completion_field")
    if completion_field_raw is not None and (
        not isinstance(completion_field_raw, str) or not completion_field_raw
    ):
        raise ValueError("requirements.completion_field must be a non-empty string")
    if completion_field_raw is not None and not completion_values:
        raise ValueError(
            "requirements.completion_values must not be empty when completion_field is set"
        )
    requirements = PerformanceRequirements(
        profile_schema=profile_schema,
        responsiveness_source=responsiveness_source,
        vitals_source=vitals_source,
        require_visible=bool(requirements_raw.get("require_visible", True)),
        require_interactions=bool(requirements_raw.get("require_interactions", True)),
        minimum_interaction_inputs=minimum_interaction_inputs,
        minimum_interaction_coverage_pct=float(minimum_interaction_coverage_pct),
        require_no_label_overflow=bool(requirements_raw.get("require_no_label_overflow", True)),
        require_no_fetch_concurrency_overflow=bool(
            requirements_raw.get("require_no_fetch_concurrency_overflow", True)
        ),
        require_no_resource_overflow=bool(
            requirements_raw.get("require_no_resource_overflow", True)
        ),
        required_observers=tuple(required_observers),
        required_fields=tuple(required_fields),
        minimum_runs_per_condition=minimum_runs,
        completion_field=completion_field_raw,
        completion_values=tuple(completion_values),
    )

    budgets_raw = _table(raw.get("metrics"), "metrics")
    budgets: list[MetricBudget] = []
    for metric, value in budgets_raw.items():
        item = _table(value, f"metrics.{metric}")
        policy = item.get("policy", "target")
        if policy not in ("gate", "target"):
            raise ValueError(f"metrics.{metric}.policy must be 'gate' or 'target'")
        maximum = item.get("maximum")
        if (
            not isinstance(maximum, (int, float))
            or isinstance(maximum, bool)
            or not math.isfinite(float(maximum))
        ):
            raise ValueError(f"metrics.{metric}.maximum must be a finite number")
        aggregation_raw = item.get("aggregation", "every_run")
        if aggregation_raw not in ("every_run", "series_tail"):
            raise ValueError(f"metrics.{metric}.aggregation must be 'every_run' or 'series_tail'")
        p95_raw = item.get("p95_maximum")
        p95_maximum: float | None = None
        if p95_raw is not None:
            if aggregation_raw != "series_tail":
                raise ValueError(
                    f"metrics.{metric}.p95_maximum is only valid when aggregation = 'series_tail'"
                )
            if (
                not isinstance(p95_raw, (int, float))
                or isinstance(p95_raw, bool)
                or not math.isfinite(float(p95_raw))
            ):
                raise ValueError(f"metrics.{metric}.p95_maximum must be a finite number")
            p95_maximum = float(p95_raw)
        paired_ratio_raw = item.get("paired_ratio_maximum")
        paired_ratio_maximum: float | None = None
        if paired_ratio_raw is not None:
            if aggregation_raw != "series_tail":
                raise ValueError(
                    f"metrics.{metric}.paired_ratio_maximum is only valid when "
                    "aggregation = 'series_tail'"
                )
            if (
                not isinstance(paired_ratio_raw, (int, float))
                or isinstance(paired_ratio_raw, bool)
                or not math.isfinite(float(paired_ratio_raw))
                or float(paired_ratio_raw) <= 0
            ):
                raise ValueError(
                    f"metrics.{metric}.paired_ratio_maximum must be a positive finite number"
                )
            paired_ratio_maximum = float(paired_ratio_raw)
        budgets.append(
            MetricBudget(
                metric=metric,
                category=str(item.get("category", "application")),
                maximum=float(maximum),
                policy=policy,
                required=bool(item.get("required", False)),
                description=str(item.get("description", "")),
                aggregation=aggregation_raw,
                p95_maximum=p95_maximum,
                paired_ratio_maximum=paired_ratio_maximum,
            )
        )
    return PerformanceConfig(requirements=requirements, budgets=tuple(budgets))


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def validity_issues(payload: dict[str, Any], config: PerformanceConfig) -> list[PerformanceIssue]:
    """Reject measurements whose provenance cannot support a comparison."""
    required = config.requirements
    issues: list[PerformanceIssue] = []
    missing_fields = [
        field
        for field in required.required_fields
        if field not in payload or payload[field] is None or payload[field] == ""
    ]
    if missing_fields:
        issues.append(
            PerformanceIssue(
                kind="invalid",
                code="provenance-missing",
                message=f"required run provenance is missing: {missing_fields}",
            )
        )
    if payload.get("performance_profile_schema") != required.profile_schema:
        issues.append(
            PerformanceIssue(
                kind="invalid",
                code="profile-schema",
                message=(
                    "navigation-time performance profile is missing or has the wrong schema "
                    f"(expected {required.profile_schema!r})"
                ),
            )
        )
    if payload.get("responsiveness_source") != required.responsiveness_source:
        issues.append(
            PerformanceIssue(
                kind="invalid",
                code="late-profiler",
                message="responsiveness was not captured by the navigation-time profiler",
            )
        )
    if payload.get("vitals_source") != required.vitals_source:
        issues.append(
            PerformanceIssue(
                kind="invalid",
                code="late-vitals",
                message="paint and layout stability were not captured by the navigation-time profiler",
            )
        )
    if required.require_visible and (
        payload.get("measurement_valid") is not True
        or payload.get("visibility_state") != "visible"
        or payload.get("ever_hidden") is not False
    ):
        issues.append(
            PerformanceIssue(
                kind="invalid",
                code="not-visible-throughout",
                message="the browser tab was not proven visible for the complete measurement window",
            )
        )
    unsupported_raw = payload.get("unsupported")
    unsupported_values = (
        cast("list[object]", unsupported_raw) if isinstance(unsupported_raw, list) else []
    )
    unsupported = {value for value in unsupported_values if isinstance(value, str)}
    missing_observers = sorted(set(required.required_observers) & unsupported)
    if missing_observers:
        issues.append(
            PerformanceIssue(
                kind="invalid",
                code="observer-unsupported",
                message=f"required PerformanceObserver signals are unavailable: {missing_observers}",
            )
        )
    if required.require_interactions:
        interaction_inputs = _number(payload.get("interaction_inputs"))
        if interaction_inputs is None or interaction_inputs < required.minimum_interaction_inputs:
            issues.append(
                PerformanceIssue(
                    kind="invalid",
                    code="insufficient-interactions",
                    message=(
                        "trusted input did not cover enough of the run: "
                        f"need at least {required.minimum_interaction_inputs} inputs"
                    ),
                )
            )
        interaction_coverage = _number(payload.get("interaction_input_coverage_pct"))
        if (
            interaction_coverage is None
            or interaction_coverage < required.minimum_interaction_coverage_pct
        ):
            issues.append(
                PerformanceIssue(
                    kind="invalid",
                    code="interaction-coverage",
                    message=(
                        "trusted input did not span the measured loading window: "
                        f"need at least {required.minimum_interaction_coverage_pct:g}% coverage"
                    ),
                )
            )
    if required.require_no_label_overflow:
        labels_overflowed = _number(payload.get("labels_overflowed"))
        if labels_overflowed is None:
            issues.append(
                PerformanceIssue(
                    kind="invalid",
                    code="attribution-retention-missing",
                    message="span-label retention provenance is missing",
                )
            )
        elif labels_overflowed != 0:
            issues.append(
                PerformanceIssue(
                    kind="invalid",
                    code="attribution-overflow",
                    message=(
                        "span-label capacity overflowed, so whole-window attribution is incomplete"
                    ),
                )
            )
    if required.require_no_fetch_concurrency_overflow:
        fetch_concurrency_overflow = _number(payload.get("fetch_concurrency_keys_overflowed"))
        if fetch_concurrency_overflow is None:
            issues.append(
                PerformanceIssue(
                    kind="invalid",
                    code="fetch-concurrency-retention-missing",
                    message="request-class concurrency retention provenance is missing",
                )
            )
        elif fetch_concurrency_overflow != 0:
            issues.append(
                PerformanceIssue(
                    kind="invalid",
                    code="fetch-concurrency-retention-overflow",
                    message=(
                        "request-class concurrency capacity overflowed, so fanout "
                        "attribution is incomplete"
                    ),
                )
            )
    if required.require_no_resource_overflow:
        resource_overflow = _number(payload.get("resource_timing_buffer_full"))
        if resource_overflow is None:
            issues.append(
                PerformanceIssue(
                    kind="invalid",
                    code="resource-retention-missing",
                    message="Resource Timing retention provenance is missing",
                )
            )
        elif resource_overflow != 0:
            issues.append(
                PerformanceIssue(
                    kind="invalid",
                    code="resource-retention-overflow",
                    message="the Resource Timing buffer filled, so network totals are incomplete",
                )
            )
    if required.completion_field is not None and payload.get(required.completion_field) not in set(
        required.completion_values
    ):
        issues.append(
            PerformanceIssue(
                kind="invalid",
                code="measurement-incomplete",
                message=(
                    f"{required.completion_field} must be one of "
                    f"{list(required.completion_values)!r}; got "
                    f"{payload.get(required.completion_field)!r}"
                ),
            )
        )
    return issues


def nearest_rank_percentile(values: list[float], percentile: float) -> float:
    """Return the exact nearest-rank percentile of a non-empty list of numbers.

    For ``percentile = 95``, at least 95% of observed values are at or below the
    returned rank. On small samples (``n < 20``), ``ceil(0.95 * n) == n``, so
    p95 naturally equals the maximum; on multi-run campaigns (``n >= 20``), an
    isolated shared-VM outlier no longer trips the gate while any >5% tail
    regression still fails.
    """
    if not values:
        raise ValueError("nearest_rank_percentile requires at least one value")
    if not 0 < percentile <= 100:
        raise ValueError("percentile must be in (0, 100]")
    ordered = sorted(values)
    rank = max(1, min(len(ordered), math.ceil((percentile / 100.0) * len(ordered))))
    return ordered[rank - 1]


def budget_issues(payload: dict[str, Any], config: PerformanceConfig) -> list[PerformanceIssue]:
    """Report every absent required metric and every exceeded upper bound on one run."""
    issues: list[PerformanceIssue] = []
    for budget in config.budgets:
        actual = _number(payload.get(budget.metric))
        if actual is None:
            if budget.required:
                issues.append(
                    PerformanceIssue(
                        kind="invalid",
                        code="metric-missing",
                        message=f"required performance metric {budget.metric!r} is missing",
                        metric=budget.metric,
                        maximum=budget.maximum,
                        policy=budget.policy,
                        aggregation=budget.aggregation,
                    )
                )
            continue
        if actual > budget.maximum:
            if budget.aggregation == "series_tail":
                issues.append(
                    PerformanceIssue(
                        kind="budget",
                        code="series-tail-exceedance",
                        message=(
                            f"{budget.metric} is {actual:g}; "
                            f"series median/p95 budget is <= {budget.maximum:g} "
                            "(judged across runs by compare)"
                        ),
                        metric=budget.metric,
                        actual=actual,
                        maximum=budget.maximum,
                        policy=budget.policy,
                        aggregation=budget.aggregation,
                    )
                )
            else:
                issues.append(
                    PerformanceIssue(
                        kind="budget",
                        code="budget-exceeded",
                        message=f"{budget.metric} is {actual:g}; budget is <= {budget.maximum:g}",
                        metric=budget.metric,
                        actual=actual,
                        maximum=budget.maximum,
                        policy=budget.policy,
                        aggregation=budget.aggregation,
                    )
                )
    return issues


def series_budget_issues(
    candidate_runs: list[dict[str, Any]],
    config: PerformanceConfig,
    *,
    control_runs: list[dict[str, Any]] | None = None,
) -> list[PerformanceIssue]:
    """Evaluate budgets across a candidate condition, respecting per-metric aggregation.

    - ``every_run`` metrics (responsiveness freezes, correctness, startup script
      size) fail if any single candidate run exceeds ``maximum``.
    - ``series_tail`` metrics (such as ``first_row_ms`` on shared-VM multi-run
      campaigns) enforce:
        1. ``median(candidate) <= maximum``
        2. ``p95(candidate) <= p95_maximum`` (nearest-rank p95; defaults to
           ``maximum``)
        3. ``paired_ratio <= paired_ratio_maximum`` when ``control_runs`` are
           provided and ``paired_ratio_maximum`` is configured.
    """
    issues: list[PerformanceIssue] = []
    for budget in config.budgets:
        if budget.aggregation == "every_run":
            for run in candidate_runs:
                actual = _number(run.get(budget.metric))
                if actual is None:
                    if budget.required:
                        issues.append(
                            PerformanceIssue(
                                kind="invalid",
                                code="metric-missing",
                                message=f"required performance metric {budget.metric!r} is missing",
                                metric=budget.metric,
                                maximum=budget.maximum,
                                policy=budget.policy,
                                aggregation=budget.aggregation,
                            )
                        )
                    continue
                if actual > budget.maximum:
                    issues.append(
                        PerformanceIssue(
                            kind="budget",
                            code="budget-exceeded",
                            message=(
                                f"{budget.metric} is {actual:g}; budget is <= {budget.maximum:g}"
                            ),
                            metric=budget.metric,
                            actual=actual,
                            maximum=budget.maximum,
                            policy=budget.policy,
                            aggregation=budget.aggregation,
                        )
                    )
            continue

        values: list[float] = []
        for run in candidate_runs:
            actual = _number(run.get(budget.metric))
            if actual is None:
                if budget.required:
                    issues.append(
                        PerformanceIssue(
                            kind="invalid",
                            code="metric-missing",
                            message=f"required performance metric {budget.metric!r} is missing",
                            metric=budget.metric,
                            maximum=budget.maximum,
                            policy=budget.policy,
                            aggregation=budget.aggregation,
                        )
                    )
                continue
            values.append(actual)
        if not values:
            continue

        med = float(median(values))
        p95 = nearest_rank_percentile(values, 95.0)
        p95_limit = budget.p95_maximum if budget.p95_maximum is not None else budget.maximum
        if med > budget.maximum:
            issues.append(
                PerformanceIssue(
                    kind="budget",
                    code="series-median-exceeded",
                    message=(
                        f"{budget.metric} median is {med:g} (n={len(values)}); "
                        f"budget is <= {budget.maximum:g}"
                    ),
                    metric=budget.metric,
                    actual=med,
                    maximum=budget.maximum,
                    policy=budget.policy,
                    aggregation=budget.aggregation,
                )
            )
        if p95 > p95_limit:
            issues.append(
                PerformanceIssue(
                    kind="budget",
                    code="series-p95-exceeded",
                    message=(
                        f"{budget.metric} p95 is {p95:g} (n={len(values)}, max={max(values):g}); "
                        f"tail budget is <= {p95_limit:g}"
                    ),
                    metric=budget.metric,
                    actual=p95,
                    maximum=p95_limit,
                    policy=budget.policy,
                    aggregation=budget.aggregation,
                )
            )
        if budget.paired_ratio_maximum is not None and control_runs:
            control_values = [
                val for run in control_runs if (val := _number(run.get(budget.metric))) is not None
            ]
            ratio: float | None = None
            ratio_kind = "condition median ratio"
            if len(values) == len(candidate_runs) == len(control_runs) == len(
                control_values
            ) and all(val > 0 for val in control_values):
                ratio = float(
                    median(cand / ctrl for cand, ctrl in zip(values, control_values, strict=True))
                )
                ratio_kind = "paired median ratio"
            elif control_values:
                control_med = float(median(control_values))
                if control_med > 0:
                    ratio = med / control_med
            if ratio is not None and ratio > budget.paired_ratio_maximum:
                issues.append(
                    PerformanceIssue(
                        kind="budget",
                        code="series-paired-ratio-exceeded",
                        message=(
                            f"{budget.metric} {ratio_kind} is {ratio:.3f}x; "
                            f"budget is <= {budget.paired_ratio_maximum:g}x"
                        ),
                        metric=budget.metric,
                        actual=round(ratio, 4),
                        maximum=budget.paired_ratio_maximum,
                        policy=budget.policy,
                        aggregation=budget.aggregation,
                    )
                )
    return issues


def blocking_issues(issues: list[PerformanceIssue]) -> list[PerformanceIssue]:
    """Return invalid evidence and exceeded hard gates, not roadmap targets or single-run tail notes."""
    return [
        issue
        for issue in issues
        if issue.kind == "invalid"
        or (
            issue.kind == "budget"
            and issue.policy == "gate"
            and issue.code != "series-tail-exceedance"
        )
    ]


def format_issues(issues: list[PerformanceIssue]) -> str:
    """Render findings for a CLI error without losing their categories."""
    return "\n".join(f"- [{issue.kind}] {issue.message}" for issue in issues)
