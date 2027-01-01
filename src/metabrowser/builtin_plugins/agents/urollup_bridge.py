"""Optional background ``urollup`` acceleration and offline list-price cost estimates.

Never invoked on synchronous HTTP request paths: callers probe availability once and run
bounded subprocess invocations inside ``bound_cache_worker`` threads (or explicit
``sync=1`` CLI queries). Only authorized served homes are passed via
``--no-default-sources --source <home>``, and only ``schema_version == 2`` JSON outputs
are accepted.
"""

from __future__ import annotations

import asyncio
import json
import math
import shutil
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final

from metabrowser.plugin_api import (
    BoundedToolResult,
    PluginAvailability,
    Remedy,
    ToolExecutionError,
    run_bounded_tool,
)

from .model import Agent, Home
from .readers import as_dict, as_int, as_str

# Supported urollup report JSON schema version.
SUPPORTED_SCHEMA_VERSION: Final = 2
# Agents that urollup reconciles directly (Gemini CLI uses the built-in ledger).
UROLLUP_AGENTS: Final[frozenset[Agent]] = frozenset({"claude", "codex", "antigravity"})
# Bounded subprocess budgets for optional background acceleration.
PROBE_TIMEOUT_SECONDS: Final = 3.0
REPORT_TIMEOUT_SECONDS: Final = 25.0
REPORT_MAX_STDOUT_BYTES: Final = 16 * 1024 * 1024
REPORT_MAX_STDERR_BYTES: Final = 64 * 1024
AVAILABILITY_CACHE_SECONDS: Final = 60.0

_INSTALL_REMEDY: Final = Remedy(
    text="Install urollup to enable optional offline list-price cost estimates.",
    command="uv tool install --no-build urollup==0.1.0",
)


@dataclass(frozen=True, slots=True)
class UrollupPricing:
    catalog_version: str | None
    cost_usd: float | None
    priced_requests: int
    default_assumed_requests: int
    partially_priced_requests: int
    unpriced_requests: int
    priced_tokens: int
    unpriced_tokens: int

    def to_json(self) -> dict[str, object]:
        return {
            "catalog_version": self.catalog_version,
            "cost_usd": self.cost_usd,
            "priced_requests": self.priced_requests,
            "default_assumed_requests": self.default_assumed_requests,
            "partially_priced_requests": self.partially_priced_requests,
            "unpriced_requests": self.unpriced_requests,
            "priced_tokens": self.priced_tokens,
            "unpriced_tokens": self.unpriced_tokens,
        }


@dataclass(frozen=True, slots=True)
class UrollupSummary:
    """Validated ``schema_version == 2`` summary extracted from one ``urollup report`` call."""

    version: str | None
    inclusive_input_tokens: int
    output_tokens: int
    cache_read_tokens: int | None
    cache_write_tokens: int | None
    reasoning_tokens: int | None
    requests: int
    complete: bool
    pricing: UrollupPricing | None
    diagnostics_count: int

    def to_json(self) -> dict[str, object]:
        return {
            "engine": "urollup",
            "version": self.version,
            "schema_version": SUPPORTED_SCHEMA_VERSION,
            "inclusive_input_tokens": self.inclusive_input_tokens,
            "output_tokens": self.output_tokens,
            "cache_read_tokens": self.cache_read_tokens,
            "cache_write_tokens": self.cache_write_tokens,
            "reasoning_tokens": self.reasoning_tokens,
            "requests": self.requests,
            "complete": self.complete,
            "pricing": self.pricing.to_json() if self.pricing is not None else None,
            "diagnostics_count": self.diagnostics_count,
        }


_avail_lock = threading.Lock()
_cached_avail: tuple[float, PluginAvailability, str | None] | None = None


def reset_availability_cache() -> None:
    """Clear the cached binary probe (for tests)."""
    global _cached_avail
    with _avail_lock:
        _cached_avail = None


def _run_tool_sync(
    argv: Sequence[str],
    *,
    timeout_s: float,
    max_stdout_bytes: int,
    max_stderr_bytes: int,
) -> BoundedToolResult:
    """Invoke async :func:`run_bounded_tool` from a synchronous worker thread."""

    return asyncio.run(
        run_bounded_tool(
            argv,
            timeout_s=timeout_s,
            max_stdout_bytes=max_stdout_bytes,
            max_stderr_bytes=max_stderr_bytes,
        )
    )


def probe_urollup() -> tuple[PluginAvailability, str | None]:
    """Check whether ``urollup`` is on ``PATH`` and return ``(availability, version)``."""

    global _cached_avail
    now = time.monotonic()
    with _avail_lock:
        if _cached_avail is not None and now - _cached_avail[0] < AVAILABILITY_CACHE_SECONDS:
            return _cached_avail[1], _cached_avail[2]

    binary = shutil.which("urollup")
    if binary is None:
        avail = PluginAvailability(
            enabled=False,
            doctor_state="info",
            summary="urollup is not on PATH; using the built-in WAL ledger engine.",
            remedy=_INSTALL_REMEDY,
        )
        ver: str | None = None
    else:
        try:
            res = _run_tool_sync(
                [binary, "--version"],
                timeout_s=PROBE_TIMEOUT_SECONDS,
                max_stdout_bytes=1024,
                max_stderr_bytes=1024,
            )
        except ToolExecutionError:
            avail = PluginAvailability(
                enabled=False,
                doctor_state="info",
                summary="urollup could not be checked; using the built-in WAL ledger engine.",
                remedy=_INSTALL_REMEDY,
            )
            ver = None
        else:
            if res.returncode == 0:
                line = res.stdout.decode("utf-8", "replace").strip().splitlines()
                ver = line[0].strip() if line else "urollup"
                avail = PluginAvailability(
                    enabled=True,
                    doctor_state="ok",
                    summary=f"{ver} available for optional offline list-price cost estimates.",
                )
            else:
                avail = PluginAvailability(
                    enabled=False,
                    doctor_state="info",
                    summary="urollup did not report a version; using the built-in WAL ledger engine.",
                    remedy=_INSTALL_REMEDY,
                )
                ver = None
    with _avail_lock:
        _cached_avail = (now, avail, ver)
    return avail, ver


def _finite_float(value: object) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        f = float(value)
        return f if math.isfinite(f) else None
    return None


def _iso_utc(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, tz=UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def run_urollup_report(
    homes: Sequence[Home],
    *,
    since: float | None = None,
    until: float | None = None,
    timeout_seconds: float = REPORT_TIMEOUT_SECONDS,
) -> UrollupSummary | None:
    """Run ``urollup report`` over *homes* with strict isolation flags and validate v2 JSON."""

    eligible = [home for home in homes if home.agent in UROLLUP_AGENTS]
    if not eligible:
        return None
    avail, ver = probe_urollup()
    if not avail.enabled:
        return None
    binary = shutil.which("urollup")
    if binary is None:
        return None

    cmd: list[str] = [
        binary,
        "report",
        "--all",
        "--view",
        "summary",
        "--max-ram",
        "512M",
        "--format",
        "json",
        "--no-progress",
        "--no-default-sources",
        "--timezone",
        "UTC",
    ]
    for home in eligible:
        cmd.extend(["--source", str(home.path)])
    if since is not None:
        # Align urollup's inclusive `--since` with usage.py's `(start, now]` half-open window.
        cmd.extend(["--since", _iso_utc(since + 1e-6)])
    if until is not None:
        # Align urollup's exclusive `--until` with usage.py's `<= now` upper bound.
        cmd.extend(["--until", _iso_utc(until + 1e-6)])

    try:
        res = _run_tool_sync(
            cmd,
            timeout_s=timeout_seconds,
            max_stdout_bytes=REPORT_MAX_STDOUT_BYTES,
            max_stderr_bytes=REPORT_MAX_STDERR_BYTES,
        )
    except ToolExecutionError:
        return None
    if res.returncode != 0:
        return None
    try:
        payload = as_dict(json.loads(res.stdout))
    except (ValueError, RecursionError):
        return None
    if payload is None or as_int(payload.get("schema_version")) != SUPPORTED_SCHEMA_VERSION:
        return None
    return parse_urollup_json(payload, version=ver)


def parse_urollup_json(
    payload: dict[str, object], *, version: str | None = None
) -> UrollupSummary | None:
    """Parse and validate a ``schema_version == 2`` ``urollup report --format json`` payload."""

    if as_int(payload.get("schema_version")) != SUPPORTED_SCHEMA_VERSION:
        return None
    totals = as_dict(payload.get("totals")) or {}
    tokens = as_dict(totals.get("tokens")) or {}
    uncached = as_int(tokens.get("uncached_input")) or 0
    cache_read = as_int(tokens.get("cache_read"))
    cache_write = as_int(tokens.get("cache_write"))
    output = as_int(tokens.get("output")) or 0
    reasoning = as_int(tokens.get("reasoning"))
    raw_inclusive = as_int(tokens.get("inclusive_input"))
    inclusive_input = (
        raw_inclusive
        if raw_inclusive is not None
        else uncached + (cache_read or 0) + (cache_write or 0)
    )
    requests_obj = as_dict(totals.get("requests"))
    if requests_obj is not None:
        requests_count = (
            (as_int(requests_obj.get("owned")) or 0)
            + (as_int(requests_obj.get("ambiguous")) or 0)
            + (as_int(requests_obj.get("unknown")) or 0)
        )
    else:
        requests_count = as_int(totals.get("requests")) or 0

    coverage = as_dict(payload.get("coverage")) or {}
    complete = bool(coverage.get("complete", False))
    diagnostics = payload.get("diagnostics")
    diagnostics_count = len(diagnostics) if isinstance(diagnostics, list) else 0

    pricing_raw = as_dict(payload.get("pricing"))
    pricing: UrollupPricing | None = None
    if pricing_raw is not None:
        cost_usd = _finite_float(totals.get("cost_usd"))
        if cost_usd is None:
            cost_usd = _finite_float(pricing_raw.get("cost_usd"))
        pricing = UrollupPricing(
            catalog_version=as_str(pricing_raw.get("catalog_version"))
            or as_str(pricing_raw.get("version")),
            cost_usd=cost_usd,
            priced_requests=as_int(pricing_raw.get("priced_requests")) or 0,
            default_assumed_requests=as_int(pricing_raw.get("default_assumed_requests")) or 0,
            partially_priced_requests=as_int(pricing_raw.get("partially_priced_requests")) or 0,
            unpriced_requests=as_int(pricing_raw.get("unpriced_requests")) or 0,
            priced_tokens=as_int(pricing_raw.get("priced_tokens")) or 0,
            unpriced_tokens=as_int(pricing_raw.get("unpriced_tokens")) or 0,
        )

    return UrollupSummary(
        version=version,
        inclusive_input_tokens=inclusive_input,
        output_tokens=output,
        cache_read_tokens=cache_read,
        cache_write_tokens=cache_write,
        reasoning_tokens=reasoning,
        requests=requests_count,
        complete=complete,
        pricing=pricing,
        diagnostics_count=diagnostics_count,
    )
