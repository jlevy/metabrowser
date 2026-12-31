"""Collection discovery, index progress, and describe routes for SoftSchema."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final
from urllib.parse import urlencode

import yaml
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse

from metabrowser.content_errors import ContentReadError, content_error_wire
from metabrowser.plugin_api import (
    ContentRef,
    RecordNotFoundError,
    TableNotFoundError,
    read_content_window,
    relativize_path,
    resolve_content,
    resolve_content_directory,
    resolve_path,
    served_root,
)
from metabrowser.source import get_source_session

from .indexer import peek_index
from .offer import (
    POINTER_BYTES,
    collection_root,
    has_schema_marker,
    is_schema_filename,
    offers_schema_file,
    relative_schema_pointer,
)
from .schema_meta import resolve_top_level_fields, schema_defs_names, schema_root_metadata
from .source import CollectionSource, offers_directory, open_directory, record_key_for_path

_SCHEMA_READ_MAX_BYTES: Final = 512 * 1024
_RECORD_READ_MAX_BYTES: Final = 512 * 1024
_YAML_LOADER: Any = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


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
        "tables": source.table_summaries(),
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


def _describe_schema_bytes(path: str, ext: str, raw: bytes) -> dict[str, Any] | None:
    try:
        text = raw.decode("utf-8-sig")
        parsed = json.loads(text) if ext == ".json" else yaml.load(text, Loader=_YAML_LOADER)
    except (UnicodeDecodeError, ValueError, yaml.YAMLError):
        return None
    if not isinstance(parsed, Mapping):
        return None
    doc: Mapping[str, Any] = parsed
    root_meta = schema_root_metadata(doc)
    resolved = resolve_top_level_fields(doc)
    fields: list[dict[str, Any]] = []
    required_count = 0
    for meta in resolved.values():
        field_type, is_list = meta.table_field_type()
        if meta.required:
            required_count += 1
        fields.append(
            {
                "name": meta.name,
                "type": field_type or "unknown",
                "json_type": meta.json_type,
                "list": is_list,
                "required": meta.required,
                "nullable": meta.nullable,
                "title": meta.title,
                "description": meta.description,
                "enum": list(meta.enum) if meta.enum is not None else None,
                "format": meta.format,
                "pattern": meta.pattern,
                "item_type": meta.item_type,
                "item_format": meta.item_format,
                "item_enum": list(meta.item_enum) if meta.item_enum is not None else None,
                "definition": meta.definition,
                "softmeta": dict(meta.softmeta),
            }
        )
    return {
        "type": "softschema_describe",
        "scope": "schema",
        "path": path,
        "contract": root_meta["contract"],
        "schema_id": root_meta["schema_id"],
        "title": root_meta["title"],
        "description": root_meta["description"],
        "softmeta": root_meta["softmeta"],
        "fields": fields,
        "defs": schema_defs_names(doc),
        "required_count": required_count,
        "field_count": len(fields),
    }


def _parent_wire_path(path: str, *, is_filesystem: bool) -> str:
    if is_filesystem:
        parent, sep, _ = path.rpartition("/")
        return parent if sep else ""
    from metabrowser.git.tree_source import GitPath, GitPathError

    try:
        git_path = GitPath.from_wire(path)
        if len(git_path.segments) <= 1:
            return ""
        return GitPath.from_segments(*git_path.segments[:-1]).to_wire()
    except GitPathError:
        return ""


def _short_label(contract: str | None) -> str | None:
    if not contract:
        return None
    return contract.partition(":")[2] or contract


def _describe_record_single(
    path: str,
    name: str,
    raw: bytes,
    *,
    local_file: Path | None,
    root_dir: Path | None,
) -> dict[str, Any] | None:
    from softschema.collection import _bind, _read_record, _scan_file

    folder_path = _parent_wire_path(path, is_filesystem=local_file is not None)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None

    # Fast path: if a warm CollectionIndex already holds this local record, read exact
    # state, schema_path, key, and table_label without re-validating.
    rel_to_collection = name
    collection_dir: Path | None = None
    if local_file is not None and root_dir is not None:
        resolved_file = local_file.resolve()
        resolved_root = root_dir.resolve()
        collection_dir = collection_root(resolved_file.parent, resolved_root)
        if resolved_file.is_relative_to(collection_dir):
            rel_to_collection = resolved_file.relative_to(collection_dir).as_posix()
        existing = peek_index(collection_dir, resolved_root)
        if existing is not None:
            with existing._lock:
                snapshot = existing._view.snapshot
            if snapshot is not None:
                found = next(
                    (rec for rec in snapshot.records if rec.path == rel_to_collection),
                    None,
                )
                if found is not None and found.metadata is not None:
                    contract = found.metadata.contract_id
                    row_key = record_key_for_path(found.path)
                    schema_wire: str | None = None
                    table_label = _short_label(contract)
                    if found.schema:
                        schema_abs = collection_dir / found.schema
                        schema_wire = relativize_path(str(schema_abs))
                        for definition in snapshot.schemas:
                            if definition.path == found.schema:
                                title = definition.document.get("title")
                                if (
                                    isinstance(title, str)
                                    and title.strip()
                                    and "\n" not in title
                                    and len(title.strip()) <= 40
                                ):
                                    table_label = title.strip()
                                break
                    return {
                        "type": "softschema_describe",
                        "scope": "record",
                        "path": path,
                        "folder_path": folder_path,
                        "contract": contract,
                        "table_id": contract,
                        "table_label": table_label,
                        "record_key": row_key,
                        "state": found.state,
                        "schema_path": schema_wire,
                        "errors": [dict(e) for e in found.errors],
                        "repairs": [dict(r) for r in found.repairs],
                        "envelope": found.envelope,
                        "has_body": bool(found.body and found.body.strip()),
                        "table_query": urlencode({"table": contract, "record": row_key}),
                    }

    # Cold single-file parse + bounded explicit schema validation (no full folder scan).
    record, record_yaml = _read_record(rel_to_collection, text)
    if record is None:
        return None

    schema_wire = None
    table_label = _short_label(record.metadata.contract_id) if record.metadata is not None else None
    if (
        local_file is not None
        and root_dir is not None
        and record.metadata is not None
        and record.values is not None
    ):
        resolved_file = local_file.resolve()
        resolved_root = root_dir.resolve()
        ref = relative_schema_pointer(name, raw[:POINTER_BYTES])
        if ref is not None:
            try:
                target = Path(os.path.normpath(resolved_file.parent / ref))
                if (
                    target.is_relative_to(resolved_root)
                    and target.resolve(strict=True) == target
                    and target.is_file()
                    and target.stat().st_size <= _SCHEMA_READ_MAX_BYTES
                ):
                    schema_text = target.read_text(encoding="utf-8-sig")
                    base_dir = collection_dir or resolved_root
                    schema_rel = (
                        target.relative_to(base_dir).as_posix()
                        if target.is_relative_to(base_dir)
                        else target.name
                    )
                    scanned = _scan_file(schema_rel, "single", schema_text)
                    if scanned.schema is not None and scanned.schema_text is not None:
                        record = _bind(
                            record,
                            record_yaml,
                            {schema_rel: (scanned.schema, scanned.schema_text)},
                            {},
                            True,
                            None,
                        )
                        schema_wire = relativize_path(str(target))
                        title = scanned.schema.document.get("title")
                        if (
                            isinstance(title, str)
                            and title.strip()
                            and "\n" not in title
                            and len(title.strip()) <= 40
                        ):
                            table_label = title.strip()
            except (OSError, ValueError):
                pass

    contract = record.metadata.contract_id if record.metadata is not None else None
    row_key = record_key_for_path(rel_to_collection)
    table_query = urlencode({"table": contract, "record": row_key}) if contract else None
    return {
        "type": "softschema_describe",
        "scope": "record",
        "path": path,
        "folder_path": folder_path,
        "contract": contract,
        "table_id": contract,
        "table_label": table_label,
        "record_key": row_key,
        "state": record.state,
        "schema_path": schema_wire,
        "errors": [dict(e) for e in record.errors],
        "repairs": [dict(r) for r in record.repairs],
        "envelope": record.envelope,
        "has_body": bool(record.body and record.body.strip()),
        "table_query": table_query,
    }


def _file_name(ref: ContentRef, path: str, *, is_filesystem: bool) -> str:
    if is_filesystem:
        return path.rsplit("/", 1)[-1]
    from metabrowser.git.tree_source import GitPath, GitPathError

    try:
        return GitPath.from_wire(ref.identity).display().rsplit("/", 1)[-1]
    except GitPathError:
        return path.rsplit("/", 1)[-1]


async def describe_handler(request: Request) -> JSONResponse:
    """Read-only SoftSchema metadata route for folders, single records, and schemas."""
    path = request.query_params.get("path", "")
    wait = request.query_params.get("wait") == "1"
    table_id = request.query_params.get("table") or None
    record_key = request.query_params.get("record") or None

    try:
        session = get_source_session()
        directory = await resolve_content_directory(path, session=session)
        if directory is not None:
            if not await session.lease.read(offers_directory(directory)):
                session.lease.require_held()
                return JSONResponse({"code": "collection_not_found"}, status_code=404)
            source = await session.lease.read(open_directory(directory, wait))
            try:
                output = await session.lease.read(
                    run_in_threadpool(
                        source.describe_folder,
                        path,
                        table_id=table_id,
                        record_key=record_key,
                    )
                )
            except (TableNotFoundError, RecordNotFoundError) as exc:
                session.lease.require_held()
                return JSONResponse(
                    {"code": exc.code, "error": str(exc)}, status_code=exc.http_status
                )
            session.lease.require_held()
            return JSONResponse(output)

        ref = await resolve_content(path)
        if ref is None:
            session.lease.require_held()
            return JSONResponse({"code": "softschema_not_found"}, status_code=404)

        is_fs = session.subject.filesystem_root is not None
        name = _file_name(ref, path, is_filesystem=is_fs)
        ext = ref.logical_ext.lower()
        read_limit = _SCHEMA_READ_MAX_BYTES if is_schema_filename(name) else _RECORD_READ_MAX_BYTES
        window = await read_content_window(ref, max_bytes=read_limit)
        session.lease.require_held()

        if is_schema_filename(name) or offers_schema_file(window.data, ext):
            described = await run_in_threadpool(_describe_schema_bytes, path, ext, window.data)
            if described is not None:
                return JSONResponse(described)

        if has_schema_marker(ext, window.data):
            local_file = resolve_path(path) if is_fs else None
            root_dir = served_root() if is_fs else None
            described = await run_in_threadpool(
                _describe_record_single,
                path,
                name,
                window.data,
                local_file=local_file,
                root_dir=root_dir,
            )
            if described is not None:
                return JSONResponse(described)
    except ContentReadError as error:
        return JSONResponse(content_error_wire(error), status_code=error.http_status)

    return JSONResponse({"code": "softschema_not_found"}, status_code=404)
