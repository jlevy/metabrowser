"""Collection discovery and index progress for a folder's Table tab."""

from __future__ import annotations

from typing import Any

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse

from metabrowser.content_errors import ContentReadError, content_error_wire
from metabrowser.plugin_api import (
    FolderTableHandle,
    resolve_directory,
    served_root,
)

from .offer import offers_collection
from .source import CollectionSource, adapter


def _collection(path: str, *, wait: bool) -> dict[str, Any] | None:
    folder = resolve_directory(path)
    if folder is None or not offers_collection(folder):
        return None
    source = adapter(FolderTableHandle(path, folder, served_root(), wait))
    return _answer(path, source)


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
        from metabrowser.source import get_source_session

        session = get_source_session()
        wait = request.query_params.get("wait") == "1"
        if session.subject.filesystem_root is None:
            from metabrowser.table_source import resolve_pinned_folder

            from .pinned_index import offers_pinned, open_pinned

            handle = await resolve_pinned_folder(session, path)
            if handle is None or not await offers_pinned(handle):
                output = None
            else:
                source = await open_pinned(handle, wait)
                output = await run_in_threadpool(_answer, path, source)
            session.lease.require_held()
        else:
            output = await run_in_threadpool(_collection, path, wait=wait)
    except ContentReadError as error:
        return JSONResponse(content_error_wire(error), status_code=error.http_status)
    if output is None:
        return JSONResponse({"code": "collection_not_found"}, status_code=404)
    return JSONResponse(output)
