"""Starlette data-hook routes for the built-in Code Analysis plugin."""

from __future__ import annotations

from pathlib import Path

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from metabrowser.builtin_plugins.code_analysis.fdu_runner import (
    DEFAULT_DEPTH,
    DEFAULT_IGNORED_MODE,
    DEFAULT_LIMIT,
    DEFAULT_SIZE_MODE,
    DEFAULT_TIME_MODE,
    DEFAULT_TYPE_MIX,
    DEFAULT_VIZ_FILES_LIMIT,
    DEFAULT_WORDS_PER_PAGE,
    IGNORED_MODES,
    MAX_DEPTH,
    MAX_LIMIT,
    MAX_TYPE_MIX,
    MAX_VIZ_FILES_LIMIT,
    MAX_WORDS_PER_PAGE,
    MIN_WORDS_PER_PAGE,
    REPORT_VIEWS,
    SIZE_MODES,
    TIME_MODES,
    CodeAnalysisError,
    IgnoredMode,
    SizeMode,
    TimeMode,
    stream_fdu_graph,
    stream_fdu_report,
)
from metabrowser.builtin_plugins.code_analysis.fdu_status import fdu_status
from metabrowser.builtin_plugins.code_analysis.git_history import stream_git_history
from metabrowser.builtin_plugins.code_analysis.graph_model import (
    DEFAULT_MAX_GRAPH_FILES,
    DEFAULT_MAX_SYMBOLS_PER_FILE,
    GRAPH_LANGUAGE_ALIASES,
    MAX_GRAPH_FILES,
    MAX_SYMBOLS_PER_FILE,
    GraphLanguage,
)
from metabrowser.plugin_api import (
    UnsupportedSourceCapabilityError,
    progressive_response,
    relativize_path,
    resolve_directory,
)


def _error_response(
    status_code: int,
    message: str,
    *,
    code: str,
    param: str | None = None,
) -> JSONResponse:
    body: dict[str, object] = {"error": message, "code": code}
    if param is not None:
        body["param"] = param
    return JSONResponse(body, status_code=status_code)


def _map_code_analysis_error(exc: Exception) -> tuple[int, dict[str, object]] | None:
    if isinstance(exc, CodeAnalysisError):
        return 503, exc.to_json()
    return None


def _parse_bool(request: Request, name: str, *, default: bool = False) -> tuple[bool, str | None]:
    raw = request.query_params.get(name)
    if raw is None or raw == "":
        return default, None
    lowered = raw.strip().lower()
    if lowered in {"1", "true", "yes"}:
        return True, None
    if lowered in {"0", "false", "no"}:
        return False, None
    return default, f"{name} must be 0 or 1"


def _parse_choice(
    request: Request,
    name: str,
    allowed: tuple[str, ...],
    default: str,
) -> tuple[str, str | None]:
    raw = request.query_params.get(name)
    if raw is None or raw == "":
        return default, None
    value = raw.strip().lower()
    if value in allowed:
        return value, None
    opts = ", ".join(allowed)
    return default, f"{name} must be one of: {opts}"


def _parse_ignored(request: Request) -> tuple[IgnoredMode, str | None]:
    val, err = _parse_choice(request, "ignored", IGNORED_MODES, DEFAULT_IGNORED_MODE)
    if val == "exclude":
        return "exclude", err
    if val == "include":
        return "include", err
    if val == "only":
        return "only", err
    return DEFAULT_IGNORED_MODE, err


def _parse_size(request: Request) -> tuple[SizeMode, str | None]:
    val, err = _parse_choice(request, "size", SIZE_MODES, DEFAULT_SIZE_MODE)
    if val == "allocated":
        return "allocated", err
    if val == "apparent":
        return "apparent", err
    return DEFAULT_SIZE_MODE, err


def _parse_time(request: Request) -> tuple[TimeMode, str | None]:
    val, err = _parse_choice(request, "time", TIME_MODES, DEFAULT_TIME_MODE)
    if val == "changed":
        return "changed", err
    if val == "modified":
        return "modified", err
    return DEFAULT_TIME_MODE, err


def _parse_int(
    request: Request,
    name: str,
    *,
    default: int,
    minimum: int,
    maximum: int,
) -> tuple[int, str | None]:
    raw = request.query_params.get(name)
    if raw is None or raw == "":
        return default, None
    stripped = raw.strip()
    if stripped.startswith(("+", "-")):
        digits = stripped[1:]
        is_int = digits.isdigit()
    else:
        is_int = stripped.isdigit()
    if not is_int:
        return default, f"{name} must be an integer"
    value = int(stripped)
    if value < minimum or value > maximum:
        return default, f"{name} must be between {minimum} and {maximum}"
    return value, None


def _parse_report_views(request: Request) -> tuple[tuple[str, ...] | None, str | None]:
    raw = request.query_params.get("views")
    if raw is None or not raw.strip():
        return None, None
    allowed = set(REPORT_VIEWS)
    seen: list[str] = []
    for part in raw.split(","):
        token = part.strip().lower()
        if not token:
            continue
        if token not in allowed:
            return None, f"unknown report view {part.strip()!r}"
        if token not in seen:
            seen.append(token)
    if not seen:
        return None, "views must name at least one supported report view"
    return tuple(seen), None


def _parse_languages(request: Request) -> tuple[tuple[GraphLanguage, ...] | None, str | None]:
    raw = request.query_params.get("lang")
    if raw is None or not raw.strip():
        return None, None
    seen: list[GraphLanguage] = []
    for part in raw.split(","):
        token = part.strip().lower()
        if not token:
            continue
        mapped = GRAPH_LANGUAGE_ALIASES.get(token)
        if mapped is None:
            return None, f"unknown graph language {part.strip()!r}"
        if mapped not in seen:
            seen.append(mapped)
    if not seen:
        return None, "lang must name at least one supported graph language"
    return tuple(seen), None


def _resolve_target_directory(request: Request) -> tuple[Path, str] | JSONResponse:
    raw_path = request.query_params.get("path", "")
    try:
        target = resolve_directory(raw_path)
    except UnsupportedSourceCapabilityError:
        return _error_response(
            409,
            "Code analysis requires a local filesystem directory.",
            code="unsupported_for_subject",
        )
    if target is None:
        return _error_response(
            404,
            "Directory was not found under the served root.",
            code="not_found",
            param="path",
        )
    served_rel = relativize_path(str(target)) or ""
    if served_rel == ".":
        served_rel = ""
    return target, served_rel


async def status_handler(request: Request) -> JSONResponse:
    """GET ``/api/plugin/code-analysis/status``: report ``fdu`` version and capabilities."""
    fresh, err = _parse_bool(request, "fresh", default=False)
    if err is not None:
        return _error_response(400, err, code="invalid_parameter", param="fresh")
    status = await fdu_status(fresh=fresh)
    return JSONResponse(status.to_json())


async def report_handler(request: Request) -> Response:
    """GET ``/api/plugin/code-analysis/report``: normalized ``fdu.report/14`` metrics."""
    resolved = _resolve_target_directory(request)
    if isinstance(resolved, JSONResponse):
        return resolved
    target_dir, served_rel = resolved

    ignored, err = _parse_ignored(request)
    if err is not None:
        return _error_response(400, err, code="invalid_parameter", param="ignored")

    size, err = _parse_size(request)
    if err is not None:
        return _error_response(400, err, code="invalid_parameter", param="size")

    time_mode, err = _parse_time(request)
    if err is not None:
        return _error_response(400, err, code="invalid_parameter", param="time")

    depth, err = _parse_int(request, "depth", default=DEFAULT_DEPTH, minimum=1, maximum=MAX_DEPTH)
    if err is not None:
        return _error_response(400, err, code="invalid_parameter", param="depth")

    limit, err = _parse_int(request, "limit", default=DEFAULT_LIMIT, minimum=1, maximum=MAX_LIMIT)
    if err is not None:
        return _error_response(400, err, code="invalid_parameter", param="limit")

    type_mix, err = _parse_int(
        request, "type_mix", default=DEFAULT_TYPE_MIX, minimum=0, maximum=MAX_TYPE_MIX
    )
    if err is not None:
        return _error_response(400, err, code="invalid_parameter", param="type_mix")

    words_per_page, err = _parse_int(
        request,
        "words_per_page",
        default=DEFAULT_WORDS_PER_PAGE,
        minimum=MIN_WORDS_PER_PAGE,
        maximum=MAX_WORDS_PER_PAGE,
    )
    if err is not None:
        return _error_response(400, err, code="invalid_parameter", param="words_per_page")

    include_files, err = _parse_bool(request, "include_files", default=False)
    if err is not None:
        return _error_response(400, err, code="invalid_parameter", param="include_files")

    viz_limit, err = _parse_int(
        request,
        "viz_limit",
        default=DEFAULT_VIZ_FILES_LIMIT,
        minimum=1,
        maximum=MAX_VIZ_FILES_LIMIT,
    )
    if err is not None:
        return _error_response(400, err, code="invalid_parameter", param="viz_limit")

    views, err = _parse_report_views(request)
    if err is not None:
        return _error_response(400, err, code="invalid_parameter", param="views")

    fresh, err = _parse_bool(request, "fresh", default=False)
    if err is not None:
        return _error_response(400, err, code="invalid_parameter", param="fresh")

    return await progressive_response(
        request,
        lambda: stream_fdu_report(
            target_dir,
            served_base_path=served_rel,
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
            fresh=fresh,
        ),
        error_mapper=_map_code_analysis_error,
    )


async def graph_handler(request: Request) -> Response:
    """GET ``/api/plugin/code-analysis/graph``: aggregated ``fdu.graph/1`` structure."""
    resolved = _resolve_target_directory(request)
    if isinstance(resolved, JSONResponse):
        return resolved
    target_dir, served_rel = resolved

    ignored, err = _parse_ignored(request)
    if err is not None:
        return _error_response(400, err, code="invalid_parameter", param="ignored")

    requested_languages, err = _parse_languages(request)
    if err is not None:
        return _error_response(400, err, code="invalid_parameter", param="lang")

    max_files, err = _parse_int(
        request,
        "max_files",
        default=DEFAULT_MAX_GRAPH_FILES,
        minimum=1,
        maximum=MAX_GRAPH_FILES,
    )
    if err is not None:
        return _error_response(400, err, code="invalid_parameter", param="max_files")

    max_symbols_per_file, err = _parse_int(
        request,
        "max_symbols_per_file",
        default=DEFAULT_MAX_SYMBOLS_PER_FILE,
        minimum=0,
        maximum=MAX_SYMBOLS_PER_FILE,
    )
    if err is not None:
        return _error_response(400, err, code="invalid_parameter", param="max_symbols_per_file")

    fresh, err = _parse_bool(request, "fresh", default=False)
    if err is not None:
        return _error_response(400, err, code="invalid_parameter", param="fresh")

    return await progressive_response(
        request,
        lambda: stream_fdu_graph(
            target_dir,
            served_base_path=served_rel,
            ignored=ignored,
            requested_languages=requested_languages,
            max_files=max_files,
            max_symbols_per_file=max_symbols_per_file,
            fresh=fresh,
        ),
        error_mapper=_map_code_analysis_error,
    )


async def history_handler(request: Request) -> Response:
    """GET ``/api/plugin/code-analysis/history``: bounded Git Code River and file churn."""
    resolved = _resolve_target_directory(request)
    if isinstance(resolved, JSONResponse):
        return resolved
    target_dir, served_rel = resolved

    fresh, err = _parse_bool(request, "fresh", default=False)
    if err is not None:
        return _error_response(400, err, code="invalid_parameter", param="fresh")

    return await progressive_response(
        request,
        lambda: stream_git_history(target_dir, served_base_path=served_rel, fresh=fresh),
    )


__all__ = ["graph_handler", "history_handler", "report_handler", "status_handler"]
