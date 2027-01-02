"""Chart data extraction for coding-agent logs.

Memoization
-----------

Chart extraction re-parses the entire JSONL log on every call and runs at
~150–220 ms warm on a 38 MB log. The browser hits this every time the user
clicks the Charts tab, including repeats on the same unchanged file. We cache
the result keyed on ``(kind, path, mtime_ns, size)``: the key changes the
moment a single byte is appended. Bounded LRU because chart payloads are
small but a long session could accumulate hundreds.
"""

from __future__ import annotations

import contextlib
import io
import re
import threading
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from cachetools import LRUCache

from metabrowser.plugin_api import (
    ArtifactPath,
    JsonlParseLimitError,
    LogEvent,
    create_parser,
    detect_adapter,
    jsonl_parse_max_bytes,
    register_root_callback,
)

# ── Memoization ──────────────────────────────────────────────────

# Bigger than ``_IGNORE_CACHE`` (64) because a long session can touch
# many distinct chart files; smaller than the file content cache (30
# entries × MB-each) because chart payloads are KB-each.
_CHARTS_CACHE_MAX = 128

_CHARTS_CACHE: LRUCache[tuple[object, ...], dict[str, Any]] = LRUCache(maxsize=_CHARTS_CACHE_MAX)
_CHARTS_LOCK = threading.Lock()


def lookup_agent_charts(identity: str, fingerprint: str) -> dict[str, Any] | None:
    """A memoized payload for content that has not changed since it was stored.

    Source-agnostic: *fingerprint* is whatever the content reader reports -- an
    mtime hash under an attached folder, a blob object id on a pinned revision
    -- and it changes exactly when the bytes can have. This is the same
    memoization the module header measures, keyed so a caller that has not read
    the content yet can consult it first.
    """

    with _CHARTS_LOCK:
        return _CHARTS_CACHE.get(("agent-content", identity, fingerprint))


def remember_agent_charts(identity: str, fingerprint: str, payload: dict[str, Any]) -> None:
    with _CHARTS_LOCK:
        _CHARTS_CACHE[("agent-content", identity, fingerprint)] = payload


def _cache_key(kind: str, artifact: ArtifactPath) -> tuple[str, str, int, int] | None:
    """Return a (kind, path, mtime_ns, disk_size) tuple, or None if the file vanished.

    Stating once per call is cheap; the key changes on any append so the
    memo invalidates automatically as a live JSONL grows.
    """
    try:
        st = artifact.disk_path.stat()
    except OSError:
        return None
    return (kind, str(artifact.disk_path), st.st_mtime_ns, st.st_size)


def clear_charts_cache() -> None:
    """Drop every memoized chart payload. Wired into the browser's
    ``_clear_browser_caches`` reset for the offline bench harness."""
    with _CHARTS_LOCK:
        _CHARTS_CACHE.clear()


register_root_callback(clear_charts_cache)


# ── Agent log chart extraction ────────────────────────────────────


def extract_agent_charts(filepath: Path) -> dict[str, Any]:
    """Extract chart data from a coding-agent JSONL log file.

    Transparently handles compressed JSONL via :class:`ArtifactPath`.
    Returns ``{summary: {counts, metadata}, charts: [...]}``.
    """
    artifact = ArtifactPath(filepath)
    parse_max_bytes = jsonl_parse_max_bytes()
    if not artifact.is_compressed and artifact.logical_size > parse_max_bytes:
        raise JsonlParseLimitError(f"JSONL content exceeds {parse_max_bytes} decompressed bytes")
    key = _cache_key("agent", artifact)
    if key is not None:
        with _CHARTS_LOCK:
            hit = _CHARTS_CACHE.get(key)
        if hit is not None:
            return hit

    with artifact.open_text(errors="replace", max_output_bytes=parse_max_bytes) as fh:
        result = _charts_from_lines(fh)
    if key is not None:
        with _CHARTS_LOCK:
            _CHARTS_CACHE[key] = result
    return result


def extract_agent_charts_bytes(data: bytes) -> dict[str, Any]:
    """Extract chart data from JSONL bytes. No host path or mtime cache."""

    parse_max_bytes = jsonl_parse_max_bytes()
    if len(data) > parse_max_bytes:
        raise JsonlParseLimitError(f"JSONL content exceeds {parse_max_bytes} decompressed bytes")
    # The same reader `jsonl_view.parse_jsonl_bytes` uses, so a blob and a file
    # of the same log produce the same records.
    return _charts_from_lines(io.StringIO(data.decode("utf-8", errors="replace")))


def _safe_parse(parser: Any, line: str) -> list[LogEvent]:
    try:
        return list(parser.parse_line(line))
    except (TypeError, ValueError, KeyError, AttributeError, OverflowError):
        return []


def _charts_from_lines(lines: Iterable[str]) -> dict[str, Any]:
    """Build the chart payload from an iterable of JSONL records.

    One pass over the reader, which is what makes a live 38 MB log cost its
    line rather than its length. Only a newline ends a record: the reader
    yields them, where `str.splitlines()` would also break on U+2028, U+2029,
    and U+0085 — all of which `JSON.stringify` writes raw inside a string, so
    one quoted paragraph break would become two unparseable fragments and the
    Charts tab would report a different event count than the JSONL view of the
    same file.

    The adapter is detected from the first 20 records, which are buffered and
    then replayed through the parser, exactly as `jsonl_view` does.
    """

    detection_buffer: list[str] = []
    adapter = ""
    parser = None
    events: list[LogEvent] = []

    for raw_line in lines:
        stripped = raw_line.strip()
        if not stripped or len(stripped) > 256 * 1024:
            continue
        if parser is None:
            detection_buffer.append(stripped)
            if len(detection_buffer) < 20:
                continue
            adapter = detect_adapter(detection_buffer)
            parser = create_parser(adapter)
            for buffered in detection_buffer:
                events.extend(_safe_parse(parser, buffered))
            detection_buffer = []
            continue
        events.extend(_safe_parse(parser, stripped))

    if parser is None:
        # The log held fewer than 20 usable records.
        adapter = detect_adapter(detection_buffer)
        parser = create_parser(adapter)
        for buffered in detection_buffer:
            events.extend(_safe_parse(parser, buffered))

    with contextlib.suppress(TypeError, ValueError, KeyError, AttributeError, OverflowError):
        events.extend(parser.flush())

    if not events:
        return {"summary": None, "charts": []}

    return {
        "summary": {
            "counts": _agent_taxonomy_counts(events),
            "metadata": _agent_metadata(events, adapter),
        },
        "charts": _agent_chart_specs(events),
    }


def _agent_taxonomy_counts(events: list[LogEvent]) -> dict[str, int]:
    """Map each agent log event to a taxonomy path and return aggregated counts."""
    counts: dict[str, int] = {}
    for ev in events:
        path = _agent_taxonomy_path(ev)
        if path:
            counts[path] = counts.get(path, 0) + 1
    return counts


def _agent_taxonomy_path(ev: LogEvent) -> str | None:
    """Map a single agent LogEvent to its taxonomy path."""
    kind = ev.kind
    if kind == "init":
        return "init"
    if kind == "tool_call":
        # Extract tool name from raw event data or summary text
        raw = ev.raw if isinstance(ev.raw, dict) else {}
        tool_name = (
            raw.get("tool_name")
            or raw.get("toolName")
            or raw.get("name")
            or _extract_tool_name(ev.summary)
        )
        return f"tool_call/{tool_name}" if tool_name else "tool_call/unknown"
    if kind == "tool_result":
        return "tool_result/error" if ev.is_error else "tool_result/success"
    if kind == "text":
        return "text"
    if kind == "thinking":
        return "thinking"
    if kind == "result":
        return "result/failed" if ev.is_error else "result/done"
    if kind == "usage":
        return "usage"
    if kind == "rate_limit":
        return "rate_limit"
    if kind == "system":
        return "system"
    if kind == "raw":
        return "raw"
    return None


def _extract_tool_name(summary: str) -> str:
    """Extract tool name from a summary string.

    Handles patterns like:
    - ``[tool_call] Read /path``  (Claude)
    - ``[call:Read] path=...``  (Pi)
    - ``-> Read file``  (Gemini)
    """
    # Pi format: [call:ToolName]
    m = re.match(r"\[call:([^\]]+)\]", summary)
    if m:
        return m.group(1)
    # Claude format: [tool_call] ToolName ...
    for prefix in ("[tool_call] ", "\u2192 "):
        if prefix in summary:
            rest = summary.split(prefix, 1)[1]
            parts = rest.split(None, 1)
            if parts:
                return parts[0]
    return "unknown"


def _agent_metadata(events: list[LogEvent], adapter: str) -> dict[str, Any]:
    """Extract metadata from agent log events."""
    metadata: dict[str, Any] = {"adapter": adapter}

    for ev in events:
        if ev.kind == "init":
            raw = ev.raw if isinstance(ev.raw, dict) else {}
            model = raw.get("model")
            if model:
                metadata["model"] = model
        if ev.kind == "result":
            if ev.cost_usd is not None:
                metadata["cost"] = f"${ev.cost_usd:.2f}"
            if ev.duration_s is not None:
                total_s = int(ev.duration_s)
                mins = total_s // 60
                secs = total_s % 60
                metadata["duration"] = f"{mins}m {secs}s" if mins > 0 else f"{secs}s"

    return metadata


def _parse_iso_utc(raw: object) -> datetime | None:
    if not isinstance(raw, str) or not raw:
        return None
    text = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def _agent_chart_specs(events: list[LogEvent]) -> list[dict[str, Any]]:
    """Build event activity chart for agent logs as stacked bars."""
    timestamped: list[tuple[LogEvent, datetime]] = []
    for ev in events:
        parsed = _parse_iso_utc(ev.timestamp)
        if parsed is not None:
            timestamped.append((ev, parsed))
    if len(timestamped) < 2:
        return []

    t0 = min(t for _, t in timestamped)
    t1 = max(t for _, t in timestamped)
    duration_s = max(1, int((t1 - t0).total_seconds()))
    bin_s = max(10, min(300, duration_s // 40))

    # Group events into bins by kind. Colors are CSS-var sentinels —
    # app.js resolveColor() substitutes computed values before Chart.js
    # consumes the spec (canvas can't resolve var() itself).
    # A parsed log's kinds are the adapters' (tool_call, init, ...). Each is drawn in the fill
    # of the event kind it is, so a kind is one colour in the Log's badge, its filter, and this
    # chart: the plugin's `--agent-kind-<kind>-fill` tokens (agents/agent-log.css). The same
    # table is in agents/agent-log.js, and tests/test_agent_kind_palette.py pins the two together.
    kind_colors = {
        "tool_call": "var(--agent-kind-tool-call-fill)",
        "tool_result": "var(--agent-kind-tool-result-fill)",
        "text": "var(--agent-kind-text-fill)",
        "thinking": "var(--agent-kind-thinking-fill)",
        "result": "var(--agent-kind-metering-fill)",
        "usage": "var(--agent-kind-metering-fill)",
        "rate_limit": "var(--agent-kind-control-fill)",
        "init": "var(--agent-kind-context-fill)",
        "system": "var(--agent-kind-control-fill)",
    }
    # Collect event kinds present
    kinds_present: list[str] = []
    for ev, _ in timestamped:
        if ev.kind not in kinds_present:
            kinds_present.append(ev.kind)

    # Build bins
    num_bins = max(1, duration_s // bin_s + 1)
    bins_by_kind: dict[str, list[int]] = {k: [0] * num_bins for k in kinds_present}

    for ev, t in timestamped:
        bin_idx = min(int((t - t0).total_seconds()) // bin_s, num_bins - 1)
        if ev.kind in bins_by_kind:
            bins_by_kind[ev.kind][bin_idx] += 1

    # Build bin timestamps
    bin_times = [(t0 + timedelta(seconds=i * bin_s)).isoformat() for i in range(num_bins)]

    # Build series
    series = []
    for kind in kinds_present:
        if kind == "raw":
            continue
        color = kind_colors.get(kind, "var(--agent-kind-unknown-fill)")
        data = [{"x": bin_times[j], "y": bins_by_kind[kind][j]} for j in range(num_bins)]
        series.append({"label": kind, "color": color, "data": data})

    if not series:
        return []

    return [
        {
            "id": "event-activity",
            "title": "Event Activity",
            "type": "stacked-bar",
            "x_type": "time",
            "y_label": "events",
            "bin_seconds": bin_s,
            "series": series,
        }
    ]
