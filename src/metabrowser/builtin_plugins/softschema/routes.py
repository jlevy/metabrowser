"""Collection discovery and index progress for a folder's Table tab."""

from __future__ import annotations

from typing import Any

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse

from metabrowser.content_errors import ContentReadError, content_error_wire
from metabrowser.plugin_api import resolve_content_directory
from metabrowser.source import get_source_session

from .source import CollectionSource, offers_directory, open_directory


def _answer(path: str, source: CollectionSource) -> dict[str, Any]:
    version = source.version
    snapshot = version.snapshot
    return {
        "type": "softschema_collection",
        "path": path,
        "root": source.root_wire,
        "generation": version.generation,
        "state": "failed" if version.failed else "indexing" if version.indexing else "ready",
        "paths_checked": version.paths_checked,
        "cache_available": version.cache_available,
        "complete": snapshot.complete if snapshot is not None else False,
        "tables": [
            {"id": item.id, "label": item.label, "count": item.estimate} for item in source.tables()
        ],
        "summary": snapshot.summary() if snapshot is not None else None,
    }


async def collection_handler(request: Request) -> JSONResponse:
    path = request.query_params.get("path", "")
    try:
        session = get_source_session()
        directory = await resolve_content_directory(path, session=session)
        output = None
        if directory is not None and await session.lease.read(offers_directory(directory)):
            source = await session.lease.read(
                open_directory(directory, request.query_params.get("wait") == "1")
            )
            output = await session.lease.read(run_in_threadpool(_answer, path, source))
        session.lease.require_held()
    except ContentReadError as error:
        return JSONResponse(content_error_wire(error), status_code=error.http_status)
    if output is None:
        return JSONResponse({"code": "collection_not_found"}, status_code=404)
    return JSONResponse(output)
