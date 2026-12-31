"""Serve bounded recent, appended, or preceding text/JSONL records for the Tail view and CLI."""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.responses import JSONResponse

from metabrowser.content_errors import SourceChangedError, content_error_wire
from metabrowser.plugin_api import (
    FollowChangedError,
    UnsupportedSourceCapabilityError,
    read_live_file,
)
from metabrowser.source import unsupported_source_payload

if TYPE_CHECKING:
    from starlette.requests import Request


async def records(request: Request) -> JSONResponse:
    identity = request.query_params.get("path", "")
    after = request.query_params.get("after")
    before = request.query_params.get("before")
    try:
        page = await read_live_file(identity, after=after, before=before)
    except ValueError as error:
        return JSONResponse(
            {"error": "Could not resume file follow.", "detail": str(error)}, status_code=400
        )
    except FollowChangedError:
        return JSONResponse({"error": "The file changed during the read."}, status_code=409)
    except UnsupportedSourceCapabilityError as exc:
        return JSONResponse(unsupported_source_payload(exc), status_code=409)
    except SourceChangedError as exc:
        return JSONResponse(content_error_wire(exc), status_code=exc.http_status)
    except OSError:
        return JSONResponse({"error": "This file is unavailable for following."}, status_code=404)
    return JSONResponse(
        {"type": "follow_page", **page.wire()}, headers={"Cache-Control": "no-store"}
    )
