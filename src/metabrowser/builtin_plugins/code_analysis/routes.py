"""Starlette data-hook routes for the built-in Code Analysis plugin."""

from __future__ import annotations

from starlette.requests import Request
from starlette.responses import JSONResponse

from metabrowser.builtin_plugins.code_analysis.fdu_status import fdu_status


async def status_handler(request: Request) -> JSONResponse:
    """GET ``/api/plugin/code-analysis/status``: report ``fdu`` version and capabilities."""
    fresh = request.query_params.get("fresh", "") in {"1", "true", "yes"}
    status = await fdu_status(fresh=fresh)
    return JSONResponse(status.to_json())


__all__ = ["status_handler"]
