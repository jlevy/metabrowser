"""Serve bounded text and JSONL records for the Tail view and CLI."""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.responses import JSONResponse

from metabrowser.plugin_api import FollowChangedError, read_live_file

if TYPE_CHECKING:
    from starlette.requests import Request


def offers_text_tail(_leading: bytes, extension: str) -> bool:
    """Offer Tail beside Source on conventional plain-text log files."""
    return extension.lower() in {".log", ".out", ".err"}


async def records(request: Request) -> JSONResponse:
    identity = request.query_params.get("path", "")
    after = request.query_params.get("after")
    try:
        page = await read_live_file(identity, after=after)
    except ValueError as error:
        return JSONResponse(
            {"error": "Could not resume file follow.", "detail": str(error)}, status_code=400
        )
    except FollowChangedError:
        return JSONResponse({"error": "The file changed during the read."}, status_code=409)
    except OSError:
        return JSONResponse({"error": "This file is unavailable for following."}, status_code=404)
    return JSONResponse(
        {"type": "follow_page", **page.wire()}, headers={"Cache-Control": "no-store"}
    )
