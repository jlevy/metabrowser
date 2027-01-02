"""Bounded ``fdu.report/14–15`` and ``fdu.graph/1–2`` runners and 64-bit JSON normalization.

All invocations run with fixed argv (no shell), ``stdin=DEVNULL``, ``NO_COLOR=1``, private
cache directories (degrading cleanly to ``--cache=off`` when unavailable), process-group
isolation, and hard time/output bounds via :mod:`metabrowser.plugin_subprocess`.

Nanosecond integer timestamps (``*_ns``) and 64-bit fingerprints (``*_fingerprint``) from
``fdu`` exceed JavaScript's ``Number.MAX_SAFE_INTEGER`` (``2**53 - 1``) and are normalized
before leaving the server so no browser client ever loses precision in ``JSON.parse``.
"""

from __future__ import annotations

import asyncio
import json
import os
import posixpath
import queue
import threading
import weakref
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final, Literal

from metabrowser.builtin_plugins.code_analysis.cache import (
    graph_cache,
    report_cache,
    resolve_fdu_cache_dir,
)
from metabrowser.builtin_plugins.code_analysis.fdu_status import FduStatus, fdu_status
from metabrowser.builtin_plugins.code_analysis.graph_model import (
    DEFAULT_MAX_GRAPH_FILES,
    DEFAULT_MAX_SYMBOLS_PER_FILE,
    FileMetricsHint,
    GraphAccumulator,
    GraphLanguage,
    UnsupportedGraphSchemaError,
    language_for_path,
)
from metabrowser.plugin_api import (
    MAX_SAFE_INTEGER,
    ProgressReporter,
    ProgressSnapshot,
    Remedy,
    ToolExecutionError,
    run_plugin_cli,
    stream_plugin_cli_lines,
)

type IgnoredMode = Literal["exclude", "include", "only"]
type SizeMode = Literal["allocated", "apparent"]
type TimeMode = Literal["changed", "modified"]
type CodeAnalysisErrorCode = Literal[
    "fdu_unavailable",
    "fdu_timeout",
    "fdu_output_limit",
    "fdu_failed",
    "unsupported_schema",
]

SUPPORTED_REPORT_SCHEMAS: Final[tuple[str, ...]] = ("fdu.report/14", "fdu.report/15")

IGNORED_MODES: Final[tuple[IgnoredMode, ...]] = ("exclude", "include", "only")
SIZE_MODES: Final[tuple[SizeMode, ...]] = ("allocated", "apparent")
TIME_MODES: Final[tuple[TimeMode, ...]] = ("changed", "modified")

DEFAULT_IGNORED_MODE: Final[IgnoredMode] = "exclude"
DEFAULT_SIZE_MODE: Final[SizeMode] = "allocated"
DEFAULT_TIME_MODE: Final[TimeMode] = "changed"
DEFAULT_DEPTH: Final[int] = 3
MAX_DEPTH: Final[int] = 8
DEFAULT_LIMIT: Final[int] = 50
MAX_LIMIT: Final[int] = 500
DEFAULT_TYPE_MIX: Final[int] = 6
MAX_TYPE_MIX: Final[int] = 12
DEFAULT_WORDS_PER_PAGE: Final[int] = 250
MIN_WORDS_PER_PAGE: Final[int] = 50
MAX_WORDS_PER_PAGE: Final[int] = 2000
DEFAULT_VIZ_FILES_LIMIT: Final[int] = 1500
MAX_VIZ_FILES_LIMIT: Final[int] = 3000

REPORT_VIEWS: Final[tuple[str, ...]] = (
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
)

# Measured 2026-12-30 with fdu 0.8.1 on the Metabrowser repository:
#   - 11-view report (--analyze=metrics --type-mix=6 --depth=3 --limit=50 --ignored=exclude):
#     367 ms, 528 KiB JSON (8,501 lines).
#   - files slice (--view=files --kind=file --analyze=metrics --sort=code_lines --limit=2000):
#     230 ms, 4.46 MiB JSON (78,067 lines).
#   - src/metabrowser --extract=graph --format=jsonl:
#     167 ms, 22.97 MiB JSONL (49,074 lines).
# Ceilings give >5–10x headroom for large monorepos while keeping request memory bounded.
FDU_REPORT_TIMEOUT_S: Final[float] = 30.0
FDU_REPORT_MAX_BYTES: Final[int] = 24 * 1024 * 1024
FDU_GRAPH_TIMEOUT_S: Final[float] = 45.0
FDU_GRAPH_MAX_LINES: Final[int] = 500_000
FDU_GRAPH_MAX_TOTAL_BYTES: Final[int] = 256 * 1024 * 1024
FDU_GRAPH_MAX_LINE_BYTES: Final[int] = 2 * 1024 * 1024

# Fallback batching bounds when `fdu --extract=graph` lacks native `--ignored` support (0.8.1).
# Measured 2026-12-31 on the Metabrowser repository: 36 sequential depth-1 fallback spawns
# accounted for ~3.5 s (66%) of cold `/graph` wall time; bounding concurrency to 4 cuts cold
# latency without overloading CPU or file descriptors.
FDU_GRAPH_SUBTREE_BATCH_SIZE: Final[int] = 32
FDU_GRAPH_MAX_MIXED_DIRS: Final[int] = 200
FDU_GRAPH_DEPTH1_CONCURRENCY: Final[int] = 4

# Cap simultaneous top-level `fdu` flights across folders so rapid folder navigation never
# spawns unbounded parallel CPU storms.
FDU_MAX_CONCURRENT_FLIGHTS: Final[int] = 2
_FDU_FLIGHT_SEMAPHORES: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = (
    weakref.WeakKeyDictionary()
)

# Batch size for offloading `fdu --extract=graph` JSONL parsing onto a background worker
# thread so 45 MiB+ streams never stall the asyncio event loop or delay NDJSON progress flushes.
_JSONL_PARSE_BATCH_SIZE: Final[int] = 128

# Ephemeral Python bytecode/test tool caches that never hold authored source trees.
# Measured 2027-01-01 on Metabrowser: ignoring `__pycache__` in `partition_clean_subtrees()`
# collapses 35 depth-1 fallback `fdu` spawns + 23 recursive splits down to 6 clean recursive
# roots in ONE single `fdu` invocation, while `.venv`, `node_modules`, `target`, `dist`, and
# `vendor` remain strictly isolated (and `allowed_files` still filters every emitted path).
_HARMLESS_EXCLUDED_DIRS: Final[frozenset[str]] = frozenset(
    {
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".hypothesis",
    }
)


def _fdu_flight_semaphore() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    sem = _FDU_FLIGHT_SEMAPHORES.get(loop)
    if sem is None:
        sem = asyncio.Semaphore(FDU_MAX_CONCURRENT_FLIGHTS)
        _FDU_FLIGHT_SEMAPHORES[loop] = sem
    return sem


REPORT_INITIAL_PROGRESS: Final[ProgressSnapshot] = ProgressSnapshot(
    label="Analyzing code metrics",
    unit="file",
    plural_unit="files",
    verb="analyzed",
    show_unit=True,
)
GRAPH_INITIAL_PROGRESS: Final[ProgressSnapshot] = ProgressSnapshot(
    label="Graphing code structure",
    unit="file",
    plural_unit="files",
    verb="graphed",
    show_unit=True,
)


class CodeAnalysisError(Exception):
    """Typed failure from running or decoding ``fdu``."""

    def __init__(
        self,
        message: str,
        *,
        code: CodeAnalysisErrorCode,
        state: str | None = None,
        remedy: Remedy | None = None,
    ) -> None:
        super().__init__(message)
        self.code: CodeAnalysisErrorCode = code
        self.state: str | None = state
        self.remedy: Remedy | None = remedy

    def to_json(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "error": str(self),
            "code": self.code,
        }
        if self.state is not None:
            payload["state"] = self.state
        if self.remedy is not None:
            payload["remedy"] = self.remedy.to_json()
        return payload


def redact_host_paths(text: str, *paths: Path | str | None) -> str:
    """Replace absolute host paths in *text* with neutral labels before sending to clients."""
    redacted = text
    candidates = sorted(
        {str(p) for p in paths if p},
        key=len,
        reverse=True,
    )
    for raw in candidates:
        if raw and raw in redacted:
            redacted = redacted.replace(raw, "<root>")
    return redacted.strip()


def _ns_to_seconds(value: int) -> float:
    return round(value / 1_000_000_000, 6)


def _ns_to_rfc3339(value: int) -> str:
    dt = datetime.fromtimestamp(value / 1_000_000_000, tz=UTC)
    return dt.isoformat().replace("+00:00", "Z")


def normalize_fdu_value(value: Any) -> Any:
    """Recursively normalize 64-bit ``*_ns`` timestamps and fingerprints for safe JSON."""
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                continue
            if key.endswith("_ns"):
                sec_key = f"{key[:-3]}_s"
                if isinstance(item, int) and not isinstance(item, bool):
                    out[sec_key] = _ns_to_seconds(item)
                    if key == "newest_file_time_ns" and "newest_file_time_at" not in value:
                        out["newest_file_time_at"] = _ns_to_rfc3339(item)
                else:
                    out[sec_key] = None
                continue
            if (
                key.endswith("_fingerprint")
                and isinstance(item, int)
                and not isinstance(item, bool)
            ):
                out[key] = str(item)
                continue
            out[key] = normalize_fdu_value(item)
        return out
    if isinstance(value, list):
        return [normalize_fdu_value(elem) for elem in value]
    if isinstance(value, int) and not isinstance(value, bool) and abs(value) > MAX_SAFE_INTEGER:
        return str(value)
    return value


def _cache_flags(cache_dir: Path | None) -> list[str]:
    if cache_dir is None:
        return ["--cache=off"]
    return ["--cache=auto", f"--cache-dir={cache_dir}"]


def _selection_flags(ignored: IgnoredMode) -> tuple[str, str]:
    # FDU treats .git as unignored by default, including Git's sample hooks.
    # A basename glob also covers nested repositories without hiding .github.
    # Graph extraction takes its allowed files from this same report selection.
    return f"--ignored={ignored}", "--exclude=.git"


def _map_tool_error(
    exc: ToolExecutionError,
    *,
    target_dir: Path,
    fdu_path: str,
) -> CodeAnalysisError:
    if exc.code == "tool_missing":
        return CodeAnalysisError(
            "fdu executable is no longer available on PATH.",
            code="fdu_unavailable",
            state="fdu_missing",
        )
    if exc.code == "tool_timeout":
        return CodeAnalysisError(
            "fdu did not finish before the request time limit.",
            code="fdu_timeout",
        )
    if exc.code == "tool_output_limit":
        return CodeAnalysisError(
            "fdu output exceeded the configured size limit for this folder.",
            code="fdu_output_limit",
        )
    detail = redact_host_paths(exc.stderr_tail or str(exc), target_dir, fdu_path)
    msg = f"fdu failed: {detail}" if detail else "fdu failed to analyze this folder."
    return CodeAnalysisError(msg, code="fdu_failed")


async def _require_ready_fdu(*, fresh: bool = False) -> tuple[FduStatus, str]:
    status = await fdu_status(fresh=fresh)
    if not status.enabled or not status.fdu_path:
        raise CodeAnalysisError(
            status.message,
            code="fdu_unavailable",
            state=status.state,
            remedy=status.remedy,
        )
    return status, status.fdu_path


def _parse_fdu_report_json(
    stdout: bytes,
    stderr: bytes,
    returncode: int,
    *,
    target_dir: Path,
    fdu_path: str,
) -> dict[str, Any]:
    if returncode not in (0, 2) or not stdout.strip():
        detail = redact_host_paths(
            stderr.decode("utf-8", errors="replace"),
            target_dir,
            fdu_path,
        )
        msg = f"fdu exited {returncode}: {detail}" if detail else f"fdu exited {returncode}"
        raise CodeAnalysisError(msg, code="fdu_failed")
    try:
        raw = json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise CodeAnalysisError(
            "fdu emitted unreadable JSON.",
            code="fdu_failed",
        ) from exc
    if not isinstance(raw, dict):
        raise CodeAnalysisError("fdu report root must be a JSON object", code="unsupported_schema")
    schema = raw.get("schema")
    if not isinstance(schema, str) or schema not in SUPPORTED_REPORT_SCHEMAS:
        raise CodeAnalysisError(
            f"unsupported fdu report schema: {schema!r}",
            code="unsupported_schema",
        )
    return raw


def _join_served_path(base: str, rel: str) -> str:
    if not base:
        return rel
    if not rel:
        return base
    return f"{base}/{rel}"


def _extract_compact_file_row(row: Mapping[str, Any], *, served_base_path: str) -> dict[str, Any]:
    path = str(row.get("path") or "")
    classification = row.get("classification")
    file_type: str | None = None
    family: str | None = None
    if isinstance(classification, Mapping):
        ft = classification.get("file_type")
        fam = classification.get("family")
        file_type = ft if isinstance(ft, str) else None
        family = fam if isinstance(fam, str) else None

    metrics_obj = row.get("metrics")
    all_metrics = metrics_obj.get("all") if isinstance(metrics_obj, Mapping) else None
    estimates_obj = row.get("estimates")
    all_estimates = estimates_obj.get("all") if isinstance(estimates_obj, Mapping) else None

    def _int_or_none(src: Any, key: str) -> int | None:
        if isinstance(src, Mapping):
            val = src.get(key)
            if isinstance(val, int) and not isinstance(val, bool):
                return val
        return None

    return {
        "path": path,
        "served_path": _join_served_path(served_base_path, path),
        "bytes": row.get("bytes", 0),
        "allocated": row.get("allocated", 0),
        "ignored": row.get("ignored"),
        "time_at": row.get("time_at"),
        "time_s": row.get("time_s"),
        "age_s": row.get("age_s"),
        "file_type": file_type,
        "family": family,
        "code_lines": _int_or_none(all_metrics, "code_lines"),
        "comment_lines": _int_or_none(all_metrics, "comment_lines"),
        "blank_lines": _int_or_none(all_metrics, "code_blank_lines"),
        "physical_lines": _int_or_none(all_metrics, "physical_lines"),
        "paragraphs": _int_or_none(all_metrics, "paragraphs"),
        "document_words": _int_or_none(all_estimates, "document_words"),
    }


def _normalize_report_payload(
    raw: Mapping[str, Any],
    *,
    status: FduStatus,
    served_base_path: str,
    ignored: IgnoredMode,
    size: SizeMode,
    time_mode: TimeMode,
    depth: int,
    limit: int,
    type_mix: int,
    words_per_page: int,
    include_files: bool,
    files_slice: tuple[list[dict[str, Any]], dict[str, Any] | None] | None,
) -> dict[str, object]:
    normalized = normalize_fdu_value(dict(raw))
    views: dict[str, Any] = {}
    for entry in normalized.get("reports", ()):
        if not isinstance(entry, Mapping):
            continue
        view_name = entry.get("view")
        if isinstance(view_name, str):
            views[view_name] = dict(entry)

    payload: dict[str, object] = {
        "schema": "metabrowser.code_analysis.report/1",
        "fdu_schema": normalized.get("schema", "fdu.report/14"),
        "generator": normalized.get("generator"),
        "path": served_base_path,
        "age_reference_at": normalized.get("age_reference_at"),
        "age_reference_s": normalized.get("age_reference_s"),
        "request": {
            "ignored": ignored,
            "size": size,
            "time": time_mode,
            "depth": depth,
            "limit": limit,
            "type_mix": type_mix,
            "words_per_page": words_per_page,
            "include_files": include_files,
        },
        "selected": normalized.get("selected"),
        "scanned": normalized.get("scanned"),
        "status": normalized.get("status"),
        "provenance": normalized.get("provenance"),
        "ignore_rules": normalized.get("ignore_rules"),
        "analysis": normalized.get("analysis"),
        "fdu": {
            "version": status.fdu_version,
            "capabilities_probed": status.capabilities_probed,
            "supported_graph_languages": list(status.graph_languages),
            "capabilities": {
                "graph_supported": status.graph_supported,
                "graph_ignored_flag_supported": status.graph_ignored_flag_supported,
                "graph_languages": list(status.graph_languages),
                "graph_embeds_metrics": status.graph_embeds_metrics,
                "capabilities_probed": status.capabilities_probed,
            },
        },
        "views": views,
    }
    if files_slice is not None:
        compact_rows, files_bound = files_slice
        payload["files"] = compact_rows
        payload["files_bound"] = files_bound
    return payload


def _build_report_request(
    target_dir: Path,
    *,
    status: FduStatus,
    fdu_path: str,
    served_base_path: str,
    ignored: IgnoredMode,
    size: SizeMode,
    time_mode: TimeMode,
    depth: int,
    limit: int,
    type_mix: int,
    words_per_page: int,
    include_files: bool,
    viz_limit: int,
    views: Sequence[str] | None = None,
) -> tuple[tuple[object, ...], Callable[[ProgressReporter], Awaitable[dict[str, object]]]]:
    resolved_views = tuple(views) if views else REPORT_VIEWS
    views_arg = ",".join(resolved_views)
    cache_key: tuple[object, ...] = (
        "report",
        str(target_dir),
        served_base_path,
        ignored,
        size,
        time_mode,
        depth,
        limit,
        type_mix,
        words_per_page,
        include_files,
        viz_limit if include_files else 0,
        resolved_views,
        status.fdu_version,
        status.graph_languages,
    )

    async def _compute(_reporter: ProgressReporter) -> dict[str, object]:
        async with _fdu_flight_semaphore():
            cache_dir = await asyncio.to_thread(resolve_fdu_cache_dir)
            report_args = [
                str(target_dir),
                f"--view={views_arg}",
                "--analyze=metrics",
                f"--type-mix={type_mix}",
                f"--depth={depth}",
                f"--limit={limit}",
                *_selection_flags(ignored),
                f"--size={size}",
                f"--time={time_mode}",
                f"--words-per-page={words_per_page}",
                *_cache_flags(cache_dir),
                "--allow-partial",
                "--format=json",
                "--quiet",
            ]
            try:
                res = await run_plugin_cli(
                    "fdu",
                    report_args,
                    plugin_name="code-analysis",
                    executable=fdu_path,
                    timeout_s=FDU_REPORT_TIMEOUT_S,
                    max_stdout_bytes=FDU_REPORT_MAX_BYTES,
                    span_name="fdu report",
                    log_args=report_args[1:],
                    redact_paths=(target_dir, cache_dir, fdu_path),
                )
            except ToolExecutionError as exc:
                raise _map_tool_error(exc, target_dir=target_dir, fdu_path=fdu_path) from exc

            files_res = None
            if include_files:
                files_args = [
                    str(target_dir),
                    "--view=files",
                    "--kind=file",
                    "--analyze=metrics",
                    "--sort=code_lines",
                    f"--limit={viz_limit}",
                    *_selection_flags(ignored),
                    f"--size={size}",
                    f"--time={time_mode}",
                    f"--words-per-page={words_per_page}",
                    *_cache_flags(cache_dir),
                    "--allow-partial",
                    "--format=json",
                    "--quiet",
                ]
                try:
                    files_res = await run_plugin_cli(
                        "fdu",
                        files_args,
                        plugin_name="code-analysis",
                        executable=fdu_path,
                        timeout_s=FDU_REPORT_TIMEOUT_S,
                        max_stdout_bytes=FDU_REPORT_MAX_BYTES,
                        span_name="fdu files",
                        log_args=files_args[1:],
                        redact_paths=(target_dir, cache_dir, fdu_path),
                    )
                except ToolExecutionError as exc:
                    raise _map_tool_error(exc, target_dir=target_dir, fdu_path=fdu_path) from exc

        def _decode_and_normalize() -> dict[str, object]:
            raw = _parse_fdu_report_json(
                res.stdout,
                res.stderr,
                res.returncode,
                target_dir=target_dir,
                fdu_path=fdu_path,
            )
            files_slice: tuple[list[dict[str, Any]], dict[str, Any] | None] | None = None
            if files_res is not None:
                files_raw = normalize_fdu_value(
                    _parse_fdu_report_json(
                        files_res.stdout,
                        files_res.stderr,
                        files_res.returncode,
                        target_dir=target_dir,
                        fdu_path=fdu_path,
                    )
                )
                compact_rows: list[dict[str, Any]] = []
                files_bound: dict[str, Any] | None = None
                for entry in files_raw.get("reports", ()):
                    if isinstance(entry, Mapping) and entry.get("view") == "files":
                        bound = entry.get("bound")
                        files_bound = dict(bound) if isinstance(bound, Mapping) else None
                        for row in entry.get("files", ()):
                            if isinstance(row, Mapping):
                                compact_rows.append(
                                    _extract_compact_file_row(
                                        row, served_base_path=served_base_path
                                    )
                                )
                files_slice = (compact_rows, files_bound)
            return _normalize_report_payload(
                raw,
                status=status,
                served_base_path=served_base_path,
                ignored=ignored,
                size=size,
                time_mode=time_mode,
                depth=depth,
                limit=limit,
                type_mix=type_mix,
                words_per_page=words_per_page,
                include_files=include_files,
                files_slice=files_slice,
            )

        return await asyncio.to_thread(_decode_and_normalize)

    return cache_key, _compute


async def stream_fdu_report(
    target_dir: Path,
    *,
    served_base_path: str,
    ignored: IgnoredMode = DEFAULT_IGNORED_MODE,
    size: SizeMode = DEFAULT_SIZE_MODE,
    time_mode: TimeMode = DEFAULT_TIME_MODE,
    depth: int = DEFAULT_DEPTH,
    limit: int = DEFAULT_LIMIT,
    type_mix: int = DEFAULT_TYPE_MIX,
    words_per_page: int = DEFAULT_WORDS_PER_PAGE,
    include_files: bool = False,
    viz_limit: int = DEFAULT_VIZ_FILES_LIMIT,
    views: Sequence[str] | None = None,
    fresh: bool = False,
) -> AsyncIterator[dict[str, object]]:
    """Stream progress frames and final normalized ``fdu.report/14–15`` metrics."""
    status, fdu_path = await _require_ready_fdu(fresh=fresh)
    cache_key, compute = _build_report_request(
        target_dir,
        status=status,
        fdu_path=fdu_path,
        served_base_path=served_base_path,
        ignored=ignored,
        size=size,
        time_mode=time_mode,
        depth=depth,
        limit=limit,
        type_mix=type_mix,
        words_per_page=words_per_page,
        include_files=include_files,
        viz_limit=viz_limit,
        views=views,
    )
    return report_cache.stream(
        cache_key,
        compute,
        fresh=fresh,
        initial_progress=REPORT_INITIAL_PROGRESS,
    )


async def run_fdu_report(
    target_dir: Path,
    *,
    served_base_path: str,
    ignored: IgnoredMode = DEFAULT_IGNORED_MODE,
    size: SizeMode = DEFAULT_SIZE_MODE,
    time_mode: TimeMode = DEFAULT_TIME_MODE,
    depth: int = DEFAULT_DEPTH,
    limit: int = DEFAULT_LIMIT,
    type_mix: int = DEFAULT_TYPE_MIX,
    words_per_page: int = DEFAULT_WORDS_PER_PAGE,
    include_files: bool = False,
    viz_limit: int = DEFAULT_VIZ_FILES_LIMIT,
    views: Sequence[str] | None = None,
    fresh: bool = False,
) -> dict[str, object]:
    """Run ``fdu.report/14–15`` across requested views with caching and single-flight dedup."""
    status, fdu_path = await _require_ready_fdu(fresh=fresh)
    cache_key, compute = _build_report_request(
        target_dir,
        status=status,
        fdu_path=fdu_path,
        served_base_path=served_base_path,
        ignored=ignored,
        size=size,
        time_mode=time_mode,
        depth=depth,
        limit=limit,
        type_mix=type_mix,
        words_per_page=words_per_page,
        include_files=include_files,
        viz_limit=viz_limit,
        views=views,
    )
    return await report_cache.get_or_compute(
        cache_key,
        compute,
        fresh=fresh,
        initial_progress=REPORT_INITIAL_PROGRESS,
    )


def _extract_metrics_hints_and_dirs(
    raw_files_report: Mapping[str, Any],
    *,
    requested_languages: Sequence[GraphLanguage] | None,
) -> tuple[dict[str, FileMetricsHint], set[str], set[str]]:
    """Extract per-file SLOC hints, graph-eligible file paths, and retained dir paths."""
    allowed_langs = set(requested_languages) if requested_languages else None
    metrics_by_path: dict[str, FileMetricsHint] = {}
    graph_files: set[str] = set()
    retained_dirs: set[str] = {""}

    for entry in raw_files_report.get("reports", ()):
        if not isinstance(entry, Mapping) or entry.get("view") != "files":
            continue
        for row in entry.get("files", ()):
            if not isinstance(row, Mapping):
                continue
            kind = row.get("kind")
            path = row.get("path")
            if not isinstance(path, str):
                continue
            clean = path.replace("\\", "/").lstrip("/")
            if kind == "dir":
                retained_dirs.add(clean)
                continue
            if kind != "file":
                continue
            lang = language_for_path(clean)
            if lang is None:
                continue
            if (
                allowed_langs is not None
                and lang not in allowed_langs
                # `.h` defaults to "c" by extension, but fdu may disambiguate it as C++
                # from file contents. Always admit `.h` whenever C or C++ is requested.
                and not (
                    clean.lower().endswith(".h")
                    and ("c" in allowed_langs or "cpp" in allowed_langs)
                )
            ):
                continue
            graph_files.add(clean)

            metrics_obj = row.get("metrics")
            all_metrics = metrics_obj.get("all") if isinstance(metrics_obj, Mapping) else None
            cls = row.get("classification")
            ft = cls.get("file_type") if isinstance(cls, Mapping) else None

            def _int_val(src: Any, k: str) -> int | None:
                if isinstance(src, Mapping):
                    v = src.get(k)
                    if isinstance(v, int) and not isinstance(v, bool):
                        return v
                return None

            raw_bytes = row.get("bytes")
            raw_alloc = row.get("allocated")
            raw_time_ns = row.get("time_ns")
            raw_age_ns = row.get("age_ns")
            raw_time_s = row.get("time_s")
            raw_age_s = row.get("age_s")
            time_s = (
                float(raw_time_s)
                if isinstance(raw_time_s, (int, float)) and not isinstance(raw_time_s, bool)
                else (
                    _ns_to_seconds(raw_time_ns)
                    if isinstance(raw_time_ns, int) and not isinstance(raw_time_ns, bool)
                    else None
                )
            )
            age_s = (
                float(raw_age_s)
                if isinstance(raw_age_s, (int, float)) and not isinstance(raw_age_s, bool)
                else (
                    _ns_to_seconds(raw_age_ns)
                    if isinstance(raw_age_ns, int) and not isinstance(raw_age_ns, bool)
                    else None
                )
            )
            metrics_by_path[clean] = FileMetricsHint(
                code_lines=_int_val(all_metrics, "code_lines"),
                comment_lines=_int_val(all_metrics, "comment_lines"),
                blank_lines=_int_val(all_metrics, "code_blank_lines"),
                physical_lines=_int_val(all_metrics, "physical_lines"),
                bytes=raw_bytes if isinstance(raw_bytes, int) else 0,
                allocated=raw_alloc if isinstance(raw_alloc, int) else 0,
                file_type=ft if isinstance(ft, str) else None,
                time_s=time_s,
                age_s=age_s,
            )

    return metrics_by_path, graph_files, retained_dirs


def partition_clean_subtrees(
    target_dir: Path,
    *,
    allowed_files: set[str],
    retained_dirs: set[str],
) -> tuple[list[str], list[str]]:
    """Partition *allowed_files* into disjoint clean recursive subtrees and mixed depth-1 dirs.

    A directory ``d`` in *retained_dirs* is subtree-clean iff every real child directory of
    ``d`` on disk is also in *retained_dirs* and subtree-clean. Passing only clean subtrees
    to recursive ``fdu --extract=graph`` avoids ever walking ignored trees such as ``.venv``
    or ``node_modules`` on ``fdu 0.8.1`` before native ``--ignored`` support arrives.
    """
    if not allowed_files:
        return [], []

    # Collect directories directly holding an allowed file and all their ancestors.
    direct_source_dirs: set[str] = set()
    ancestor_dirs: set[str] = set()
    for rel in allowed_files:
        d = posixpath.dirname(rel)
        if d == ".":
            d = ""
        direct_source_dirs.add(d)
        cur = d
        while True:
            ancestor_dirs.add(cur)
            if not cur:
                break
            nxt = posixpath.dirname(cur)
            cur = "" if nxt == "." else nxt

    # Determine which retained directories are subtree-clean via single-level scandir
    # (never descending into directories outside retained_dirs).
    real_children: dict[str, list[str]] = {}
    has_excluded_child_dir: dict[str, bool] = {}

    for d in sorted(retained_dirs, key=lambda p: (-p.count("/") if p else 1, p)):
        fs_dir = target_dir / d if d else target_dir
        children: list[str] = []
        excluded = False
        try:
            with os.scandir(fs_dir) as it:
                for entry in it:
                    try:
                        if not entry.is_dir(follow_symlinks=False):
                            continue
                    except OSError:
                        excluded = True
                        continue
                    child_rel = f"{d}/{entry.name}" if d else entry.name
                    if child_rel in retained_dirs:
                        children.append(child_rel)
                    elif entry.name not in _HARMLESS_EXCLUDED_DIRS:
                        excluded = True
        except OSError:
            excluded = True
        real_children[d] = sorted(children)
        has_excluded_child_dir[d] = excluded

    clean: dict[str, bool] = {}
    for d in sorted(retained_dirs, key=lambda p: (-len(p.split("/")) if p else 0, p)):
        if has_excluded_child_dir.get(d, True):
            clean[d] = False
        else:
            clean[d] = all(clean.get(child, False) for child in real_children.get(d, ()))

    recursive_roots: list[str] = []
    depth1_roots: list[str] = []

    def _visit(d: str) -> None:
        if d not in ancestor_dirs:
            return
        if clean.get(d, False):
            recursive_roots.append(d)
            return
        if d in direct_source_dirs:
            depth1_roots.append(d)
        for child in real_children.get(d, ()):
            if child in ancestor_dirs:
                _visit(child)

    _visit("")
    return recursive_roots, depth1_roots


async def _stream_graph_invocation(
    acc: GraphAccumulator,
    *,
    fdu_path: str,
    target_dir: Path,
    rel_roots: Sequence[str],
    cache_dir: Path | None,
    ignored: IgnoredMode | None,
    requested_languages: Sequence[GraphLanguage] | None,
    scan_depth: int | None,
    allowed_files: frozenset[str] | None,
    reporter: ProgressReporter | None = None,
    acc_lock: threading.Lock | None = None,
) -> None:
    fs_roots = [str(target_dir / r) if r else str(target_dir) for r in rel_roots]
    root_prefixes = {f"r{idx}": rel for idx, rel in enumerate(rel_roots)}

    graph_args = [
        *fs_roots,
        "--extract=graph",
        "--format=jsonl",
        *_cache_flags(cache_dir),
        "--allow-partial",
        "--quiet",
    ]
    if ignored is not None:
        graph_args.append(f"--ignored={ignored}")
    if requested_languages:
        graph_args.append(f"--graph-lang={','.join(requested_languages)}")
    if scan_depth is not None:
        graph_args.append(f"--scan-depth={scan_depth}")

    consumer = acc.make_stream_consumer(
        root_prefixes=root_prefixes,
        allowed_files=allowed_files,
    )
    batch_queue: queue.SimpleQueue[list[bytes] | None] = queue.SimpleQueue()
    worker_errors: list[BaseException] = []
    pending_batch: list[bytes] = []

    def _drain_batches() -> None:
        try:
            while (batch := batch_queue.get()) is not None:
                if acc_lock is not None:
                    with acc_lock:
                        prev_files = acc.file_count
                        for raw_line in batch:
                            consumer.on_line(raw_line)
                        if reporter is not None:
                            delta = acc.file_count - prev_files
                            if delta > 0:
                                reporter.advance(delta)
                else:
                    prev_files = acc.file_count
                    for raw_line in batch:
                        consumer.on_line(raw_line)
                    if reporter is not None:
                        delta = acc.file_count - prev_files
                        if delta > 0:
                            reporter.advance(delta)
        except BaseException as exc:
            worker_errors.append(exc)

    def _on_line(raw_line: bytes) -> None:
        if worker_errors:
            raise worker_errors[0]
        pending_batch.append(raw_line)
        if len(pending_batch) >= _JSONL_PARSE_BATCH_SIZE:
            batch_queue.put(pending_batch.copy())
            pending_batch.clear()

    worker_task = asyncio.create_task(asyncio.to_thread(_drain_batches))
    stream_cancelled = False
    try:
        returncode, stderr = await stream_plugin_cli_lines(
            "fdu",
            graph_args,
            on_line=_on_line,
            plugin_name="code-analysis",
            executable=fdu_path,
            timeout_s=FDU_GRAPH_TIMEOUT_S,
            max_lines=FDU_GRAPH_MAX_LINES,
            max_line_bytes=FDU_GRAPH_MAX_LINE_BYTES,
            max_total_bytes=FDU_GRAPH_MAX_TOTAL_BYTES,
            span_name="fdu graph",
            log_args=[arg for arg in graph_args if arg not in fs_roots],
            redact_paths=(target_dir, cache_dir, fdu_path),
        )
    except UnsupportedGraphSchemaError as exc:
        raise CodeAnalysisError(str(exc), code="unsupported_schema") from exc
    except ToolExecutionError as exc:
        raise _map_tool_error(exc, target_dir=target_dir, fdu_path=fdu_path) from exc
    except BaseException:
        stream_cancelled = True
        raise
    finally:
        if pending_batch and not stream_cancelled and not worker_errors:
            batch_queue.put(pending_batch.copy())
            pending_batch.clear()
        batch_queue.put(None)
        await asyncio.shield(worker_task)

    if worker_errors:
        err = worker_errors[0]
        if isinstance(err, UnsupportedGraphSchemaError):
            raise CodeAnalysisError(str(err), code="unsupported_schema") from err
        raise err

    if returncode not in (0, 2):
        detail = redact_host_paths(
            stderr.decode("utf-8", errors="replace"),
            target_dir,
            fdu_path,
        )
        msg = (
            f"fdu graph exited {returncode}: {detail}"
            if detail
            else f"fdu graph exited {returncode}"
        )
        raise CodeAnalysisError(msg, code="fdu_failed")


def _can_use_single_pass_graph(status: FduStatus) -> bool:
    """Return True when ``fdu`` can satisfy ``/graph`` in one native pass without ``--view=files``."""
    if not status.graph_ignored_flag_supported:
        return False
    if status.graph_embeds_metrics:
        return True
    if status.capabilities.get("graph_embeds_metrics") is True:
        return True
    units = {u.lower() for u in status.content_units}
    return {"structure", "metrics"} <= units


async def _fetch_graph_population(
    target_dir: Path,
    *,
    fdu_path: str,
    cache_dir: Path | None,
    ignored: IgnoredMode,
    requested_languages: Sequence[GraphLanguage] | None,
) -> tuple[dict[str, FileMetricsHint], set[str], set[str]]:
    pop_args = [
        str(target_dir),
        "--view=files",
        "--full",
        "--analyze=code",
        *_selection_flags(ignored),
        *_cache_flags(cache_dir),
        "--allow-partial",
        "--format=json",
        "--quiet",
    ]
    try:
        pop_res = await run_plugin_cli(
            "fdu",
            pop_args,
            plugin_name="code-analysis",
            executable=fdu_path,
            timeout_s=FDU_REPORT_TIMEOUT_S,
            max_stdout_bytes=FDU_REPORT_MAX_BYTES,
            span_name="fdu graph population",
            log_args=pop_args[1:],
            redact_paths=(target_dir, cache_dir, fdu_path),
        )
    except ToolExecutionError as exc:
        raise _map_tool_error(exc, target_dir=target_dir, fdu_path=fdu_path) from exc

    def _decode_population() -> tuple[dict[str, FileMetricsHint], set[str], set[str]]:
        pop_raw = _parse_fdu_report_json(
            pop_res.stdout,
            pop_res.stderr,
            pop_res.returncode,
            target_dir=target_dir,
            fdu_path=fdu_path,
        )
        return _extract_metrics_hints_and_dirs(
            pop_raw,
            requested_languages=requested_languages,
        )

    return await asyncio.to_thread(_decode_population)


def _build_graph_request(
    target_dir: Path,
    *,
    status: FduStatus,
    fdu_path: str,
    served_base_path: str,
    ignored: IgnoredMode,
    requested_languages: Sequence[GraphLanguage] | None,
    max_files: int,
    max_symbols_per_file: int,
) -> tuple[tuple[object, ...], Callable[[ProgressReporter], Awaitable[dict[str, object]]]]:
    lang_key = tuple(requested_languages) if requested_languages else ()
    single_pass = _can_use_single_pass_graph(status)
    cache_key: tuple[object, ...] = (
        "graph",
        str(target_dir),
        served_base_path,
        ignored,
        lang_key,
        max_files,
        max_symbols_per_file,
        status.fdu_version,
        status.graph_ignored_flag_supported,
        single_pass,
        status.graph_languages,
    )

    async def _compute(reporter: ProgressReporter) -> dict[str, object]:
        async with _fdu_flight_semaphore():
            cache_dir = await asyncio.to_thread(resolve_fdu_cache_dir)
            acc = GraphAccumulator(max_symbols_per_file=max_symbols_per_file)
            acc_lock = threading.Lock()

            # Single-pass fdu.graph/2 optimization: skip the duplicate `--view=files` pre-pass
            # when fdu advertises embedded file metrics and native `--ignored` support.
            if single_pass:
                await _stream_graph_invocation(
                    acc,
                    fdu_path=fdu_path,
                    target_dir=target_dir,
                    rel_roots=[""],
                    cache_dir=cache_dir,
                    ignored=ignored,
                    requested_languages=requested_languages,
                    scan_depth=None,
                    allowed_files=None,
                    reporter=reporter,
                    acc_lock=acc_lock,
                )
                metrics_by_path: dict[str, FileMetricsHint] = {}
                if acc.file_count > 0 and (
                    not acc.has_embedded_metrics or acc.fdu_schema == "fdu.graph/1"
                ):
                    metrics_by_path, _, _ = await _fetch_graph_population(
                        target_dir,
                        fdu_path=fdu_path,
                        cache_dir=cache_dir,
                        ignored=ignored,
                        requested_languages=requested_languages,
                    )
                return await asyncio.to_thread(
                    acc.finalize,
                    served_base_path=served_base_path,
                    ignored_mode=ignored,
                    requested_languages=requested_languages,
                    metrics_by_path=metrics_by_path,
                    max_files=max_files,
                    max_symbols_per_file=max_symbols_per_file,
                    strategy="native" if acc.file_count > 0 else "empty",
                    supported_languages=status.graph_languages,
                )

            # Fetch retained population membership and code-line metrics in one fast pass
            # (reusing fdu's content sidecars from `/report`).
            metrics_by_path, allowed_files, retained_dirs = await _fetch_graph_population(
                target_dir,
                fdu_path=fdu_path,
                cache_dir=cache_dir,
                ignored=ignored,
                requested_languages=requested_languages,
            )

            if not allowed_files:
                return await asyncio.to_thread(
                    acc.finalize,
                    served_base_path=served_base_path,
                    ignored_mode=ignored,
                    requested_languages=requested_languages,
                    metrics_by_path=metrics_by_path,
                    max_files=max_files,
                    max_symbols_per_file=max_symbols_per_file,
                    strategy="empty",
                    supported_languages=status.graph_languages,
                )

            reporter.set_total(len(allowed_files))

            if ignored == "include" or status.graph_ignored_flag_supported:
                await _stream_graph_invocation(
                    acc,
                    fdu_path=fdu_path,
                    target_dir=target_dir,
                    rel_roots=[""],
                    cache_dir=cache_dir,
                    ignored=ignored if status.graph_ignored_flag_supported else None,
                    requested_languages=requested_languages,
                    scan_depth=None,
                    allowed_files=frozenset(allowed_files),
                    reporter=reporter,
                    acc_lock=acc_lock,
                )
                return await asyncio.to_thread(
                    acc.finalize,
                    served_base_path=served_base_path,
                    ignored_mode=ignored,
                    requested_languages=requested_languages,
                    metrics_by_path=metrics_by_path,
                    max_files=max_files,
                    max_symbols_per_file=max_symbols_per_file,
                    strategy="native",
                    supported_languages=status.graph_languages,
                )

            # Fallback for fdu 0.8.1 when `--extract=graph` refuses `--ignored`.
            allowed_frozen = frozenset(allowed_files)
            if ignored == "exclude":
                recursive_roots, depth1_roots = await asyncio.to_thread(
                    partition_clean_subtrees,
                    target_dir,
                    allowed_files=allowed_files,
                    retained_dirs=retained_dirs,
                )
            else:
                recursive_roots = []
                depth1_roots = sorted(
                    {
                        "" if posixpath.dirname(rel) == "." else posixpath.dirname(rel)
                        for rel in allowed_files
                    }
                )

            for start in range(0, len(recursive_roots), FDU_GRAPH_SUBTREE_BATCH_SIZE):
                batch = recursive_roots[start : start + FDU_GRAPH_SUBTREE_BATCH_SIZE]
                await _stream_graph_invocation(
                    acc,
                    fdu_path=fdu_path,
                    target_dir=target_dir,
                    rel_roots=batch,
                    cache_dir=cache_dir,
                    ignored=None,
                    requested_languages=requested_languages,
                    scan_depth=None,
                    allowed_files=allowed_frozen,
                    reporter=reporter,
                    acc_lock=acc_lock,
                )

            if len(depth1_roots) > FDU_GRAPH_MAX_MIXED_DIRS:
                acc.mark_incomplete(
                    f"mixed-directory fallback capped at {FDU_GRAPH_MAX_MIXED_DIRS} directories"
                )
                depth1_roots = depth1_roots[:FDU_GRAPH_MAX_MIXED_DIRS]

            # Depth-1 roots can be nested (e.g. "" and "src"), and fdu rejects nested roots in
            # one multi-root invocation, so run mixed directories with --scan-depth=1 under a
            # bounded semaphore. Worker threads serialize mutations to `acc` and `reporter`
            # under `acc_lock` and `acc.finalize()` sorts paths and edges deterministically.
            if depth1_roots:
                sem = asyncio.Semaphore(FDU_GRAPH_DEPTH1_CONCURRENCY)

                async def _run_depth1(mixed_dir: str) -> None:
                    async with sem:
                        await _stream_graph_invocation(
                            acc,
                            fdu_path=fdu_path,
                            target_dir=target_dir,
                            rel_roots=[mixed_dir],
                            cache_dir=cache_dir,
                            ignored=None,
                            requested_languages=requested_languages,
                            scan_depth=1,
                            allowed_files=allowed_frozen,
                            reporter=reporter,
                            acc_lock=acc_lock,
                        )

                tasks = [asyncio.create_task(_run_depth1(mixed_dir)) for mixed_dir in depth1_roots]
                try:
                    await asyncio.gather(*tasks)
                except BaseException:
                    for task in tasks:
                        if not task.done():
                            task.cancel()
                    await asyncio.gather(*tasks, return_exceptions=True)
                    raise

            return await asyncio.to_thread(
                acc.finalize,
                served_base_path=served_base_path,
                ignored_mode=ignored,
                requested_languages=requested_languages,
                metrics_by_path=metrics_by_path,
                max_files=max_files,
                max_symbols_per_file=max_symbols_per_file,
                strategy="subtree_fallback",
                supported_languages=status.graph_languages,
            )

    return cache_key, _compute


async def stream_fdu_graph(
    target_dir: Path,
    *,
    served_base_path: str,
    ignored: IgnoredMode = DEFAULT_IGNORED_MODE,
    requested_languages: Sequence[GraphLanguage] | None = None,
    max_files: int = DEFAULT_MAX_GRAPH_FILES,
    max_symbols_per_file: int = DEFAULT_MAX_SYMBOLS_PER_FILE,
    fresh: bool = False,
) -> AsyncIterator[dict[str, object]]:
    """Stream progress tallies and final ``fdu.graph/1`` structure for *target_dir*."""
    status, fdu_path = await _require_ready_fdu(fresh=fresh)
    cache_key, compute = _build_graph_request(
        target_dir,
        status=status,
        fdu_path=fdu_path,
        served_base_path=served_base_path,
        ignored=ignored,
        requested_languages=requested_languages,
        max_files=max_files,
        max_symbols_per_file=max_symbols_per_file,
    )
    return graph_cache.stream(
        cache_key,
        compute,
        fresh=fresh,
        initial_progress=GRAPH_INITIAL_PROGRESS,
    )


async def run_fdu_graph(
    target_dir: Path,
    *,
    served_base_path: str,
    ignored: IgnoredMode = DEFAULT_IGNORED_MODE,
    requested_languages: Sequence[GraphLanguage] | None = None,
    max_files: int = DEFAULT_MAX_GRAPH_FILES,
    max_symbols_per_file: int = DEFAULT_MAX_SYMBOLS_PER_FILE,
    fresh: bool = False,
) -> dict[str, object]:
    """Extract and aggregate the ``fdu.graph/1`` code-structure model for *target_dir*."""
    status, fdu_path = await _require_ready_fdu(fresh=fresh)
    cache_key, compute = _build_graph_request(
        target_dir,
        status=status,
        fdu_path=fdu_path,
        served_base_path=served_base_path,
        ignored=ignored,
        requested_languages=requested_languages,
        max_files=max_files,
        max_symbols_per_file=max_symbols_per_file,
    )
    return await graph_cache.get_or_compute(
        cache_key,
        compute,
        fresh=fresh,
        initial_progress=GRAPH_INITIAL_PROGRESS,
    )


__all__ = [
    "DEFAULT_DEPTH",
    "DEFAULT_IGNORED_MODE",
    "DEFAULT_LIMIT",
    "DEFAULT_SIZE_MODE",
    "DEFAULT_TIME_MODE",
    "DEFAULT_TYPE_MIX",
    "DEFAULT_VIZ_FILES_LIMIT",
    "DEFAULT_WORDS_PER_PAGE",
    "FDU_GRAPH_DEPTH1_CONCURRENCY",
    "FDU_GRAPH_MAX_LINE_BYTES",
    "FDU_GRAPH_MAX_LINES",
    "FDU_GRAPH_MAX_MIXED_DIRS",
    "FDU_GRAPH_MAX_TOTAL_BYTES",
    "FDU_GRAPH_SUBTREE_BATCH_SIZE",
    "FDU_GRAPH_TIMEOUT_S",
    "FDU_MAX_CONCURRENT_FLIGHTS",
    "FDU_REPORT_MAX_BYTES",
    "FDU_REPORT_TIMEOUT_S",
    "GRAPH_INITIAL_PROGRESS",
    "IGNORED_MODES",
    "MAX_DEPTH",
    "MAX_LIMIT",
    "MAX_TYPE_MIX",
    "MAX_VIZ_FILES_LIMIT",
    "MAX_WORDS_PER_PAGE",
    "MIN_WORDS_PER_PAGE",
    "REPORT_INITIAL_PROGRESS",
    "REPORT_VIEWS",
    "SIZE_MODES",
    "SUPPORTED_REPORT_SCHEMAS",
    "TIME_MODES",
    "CodeAnalysisError",
    "CodeAnalysisErrorCode",
    "IgnoredMode",
    "SizeMode",
    "TimeMode",
    "normalize_fdu_value",
    "partition_clean_subtrees",
    "redact_host_paths",
    "run_fdu_graph",
    "run_fdu_report",
    "stream_fdu_graph",
    "stream_fdu_report",
]
