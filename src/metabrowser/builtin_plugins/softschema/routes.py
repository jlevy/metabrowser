"""Collection discovery, index progress, and describe routes for SoftSchema."""

from __future__ import annotations

import asyncio
import json
import os
import stat
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final
from urllib.parse import urlencode

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse

from metabrowser.builtin_plugins.structured.parser import (
    StructuredBudgetError,
    StructuredDepthError,
    _count_nodes_and_depth,
    json_safe_tree,
)
from metabrowser.content_errors import ContentReadError, content_error_wire
from metabrowser.frontmatter_yaml import (
    YAML_MAX_DEPTH,
    BoundedYamlError,
    load_bounded_yaml,
)
from metabrowser.gz_io import (
    ArtifactCompressionError,
    ArtifactPath,
    codec_for_name,
    strip_compression_suffix,
)
from metabrowser.inventory_engine.contract import canonical_inventory_path, native_inventory_path
from metabrowser.plugin_api import (
    TABLE_TOKEN_MAX_CHARS,
    ContentRef,
    RecordNotFoundError,
    TableNotFoundError,
    read_content_window,
    resolve_content,
    resolve_content_directory,
)
from metabrowser.source import get_source_session

from .indexer import _stamp_text, peek_index
from .offer import (
    collection_scope,
    is_schema_filename,
    may_describe_record_bytes,
    offers_schema_file,
    pointer_enters_denied_dir,
    relative_schema_pointer,
)
from .pinned_index import peek_pinned_scope
from .schema_meta import resolve_top_level_fields, schema_defs_names, schema_root_metadata
from .source import CollectionSource, offers_directory, open_directory, record_key_for_path

if TYPE_CHECKING:
    from softschema.collection import CollectionFile, CollectionListing, CollectionRecord

_SCHEMA_READ_MAX_BYTES: Final = 512 * 1024
# Bounded single-record read cap for `/api/plugin/softschema/describe`, matching
# `indexer._DEFAULT_MAX_FILE_BYTES` (1 MiB) and `source._EXTERNAL_BODY_READ_MAX_BYTES`.
# Applies in full to strict JSON records (measured 0.42 s at 1 MiB via `softschema`'s
# C-backed JSON fast path), frontmatter Markdown records (whose prose body is not
# YAML-parsed), and all YAML records when `softschema` runs C-accelerated `ruamel.yaml.clib`.
_RECORD_READ_MAX_BYTES: Final = 1024 * 1024
# Cap on YAML text fed to pure-Python `ruamel.yaml` on `/api/plugin/softschema/describe`
# when `softschema.yaml_parser_mode() == "pure"` (`ruamel.yaml.clib` absent).
# `softschema._portable._parse_with` runs two full pure-Python `ruamel.yaml` passes
# (event preflight + load) and `repair_yaml_text` runs up to 3 parses on repairable files.
# Measured 2027-01-02 on macOS arm64, Python 3.14.7, softschema==0.11.0 (pure mode):
#   - dense flat flow-mapping YAML (`{softschema:{...},k0:1,...}`):
#     64 KiB = 1.16–1.94 s, 128 KiB = 3.45 s, 256 KiB = 5.59–11.31 s, 1 MiB = 33.7–34.4 s
#   - block-mapping + inline flow-list YAML (`k{i}: [1,2,3,4,5,6,7,8,9,0]`):
#     64 KiB valid = 7.97–10.91 s, 64 KiB repairable = 14.33–20.89 s;
#     96 KiB repairable = 17.67 s; 128 KiB repairable = 48.79 s (> 30 s CLI deadline)
#   - prose YAML (64 KiB): 0.16 s; strict JSON (1 MiB): 0.42 s;
#     JSON `-0` fallback to pure `ruamel.yaml` (64 KiB): 3.87 s
# Capping pure-Python YAML payloads at 64 KiB keeps even worst-case 3x-parse repairable
# adversarial YAML inside the 30 s CLI deadline while retaining 1 MiB for strict JSON
# records and 1 MiB Markdown records with <= 64 KiB YAML frontmatter.
_PURE_YAML_RECORD_MAX_BYTES: Final = 64 * 1024
_SCHEMA_JSON_MAX_NODES: Final = 65_536


def _is_pure_yaml_mode() -> bool:
    """True when ``softschema`` parses YAML with pure-Python ``ruamel.yaml``."""
    from softschema import yaml_parser_mode

    return yaml_parser_mode() == "pure"


def _json_stays_on_fast_path(raw: bytes) -> bool:
    """True when *raw* parses through ``softschema``'s C-backed JSON fast path."""
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return False
    from softschema import _portable

    if text and not text.endswith("\n"):
        text += "\n"
    try:
        _portable.check_portable_text(text)
    except _portable.PortableInputError:
        return False
    parsed = _portable._parse_json_subset(text)
    return parsed is not _portable._NOT_JSON and isinstance(parsed, dict) and "softschema" in parsed


def _can_describe_record(ext: str, raw: bytes) -> bool:
    """Threadpool pre-filter for single-record ``/api/plugin/softschema/describe``."""
    lower = ext.lower()
    if lower not in (".md", ".json", ".yaml", ".yml"):
        return False
    pure_yaml_max = _PURE_YAML_RECORD_MAX_BYTES if _is_pure_yaml_mode() else None
    if not may_describe_record_bytes(lower, raw, pure_yaml_max_bytes=pure_yaml_max):
        return False
    if pure_yaml_max is not None and lower == ".json" and len(raw) > pure_yaml_max:
        return _json_stays_on_fast_path(raw)
    return True


def _answer(path: str, source: CollectionSource) -> dict[str, Any]:
    version = source.version
    snapshot = version.snapshot
    complete = (snapshot.complete and not version.provisional) if snapshot is not None else False
    return {
        "type": "softschema_collection",
        "path": path,
        "root": source.root_wire,
        "generation": version.generation,
        "state": "failed" if version.failed else "indexing" if version.indexing else "ready",
        "phase": version.phase,
        "paths_checked": version.paths_checked,
        "records_processed": version.records_processed,
        "files_total": version.files_total,
        "cache_available": version.cache_available,
        "complete": complete,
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
        if ext == ".json":
            parsed_raw = json.loads(text)
            _count_nodes_and_depth(
                parsed_raw, max_depth=YAML_MAX_DEPTH, max_nodes=_SCHEMA_JSON_MAX_NODES
            )
            parsed = json_safe_tree(parsed_raw)
        else:
            parsed = load_bounded_yaml(
                text,
                max_expanded_size=4 * _SCHEMA_READ_MAX_BYTES,
                keep_last_duplicate=True,
            )
    except (
        UnicodeDecodeError,
        ValueError,
        RecursionError,
        BoundedYamlError,
        StructuredDepthError,
        StructuredBudgetError,
    ):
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
                "item_pattern": meta.item_pattern,
                "item_enum": list(meta.item_enum) if meta.item_enum is not None else None,
                "definition": meta.definition,
                "softmeta": json_safe_tree(dict(meta.softmeta)),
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
        "softmeta": json_safe_tree(root_meta["softmeta"]),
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


def _title_label(document: Mapping[str, Any], fallback: str | None) -> str | None:
    title = document.get("title")
    if isinstance(title, str) and title.strip() and "\n" not in title and len(title.strip()) <= 40:
        return title.strip()
    return fallback


def _resolve_under_root(requested: str, root: Path) -> Path | None:
    """Resolve a canonical wire path exclusively under a session-captured *root*."""
    native = native_inventory_path(requested)
    if native is None:
        return None
    resolved_root = root.resolve()
    if not native:
        return resolved_root
    try:
        resolved = (resolved_root / native).resolve()
    except ValueError:
        return None
    return resolved if resolved.is_relative_to(resolved_root) else None


def _wire_under_root(target: Path, resolved_root: Path) -> str | None:
    """Relativize *target* strictly against *resolved_root* (never leaks absolute host paths)."""
    try:
        rel = target.relative_to(resolved_root).as_posix()
    except ValueError:
        return None
    return canonical_inventory_path(rel)


def _read_schema_bounded(target: Path, max_bytes: int) -> bytes | None:
    """Open *target* with ``O_NOFOLLOW | O_NONBLOCK`` and read at most *max_bytes* logical bytes."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(target, flags)
    except OSError:
        return None
    artifact = ArtifactPath(target)
    try:
        with os.fdopen(fd, "rb") as raw_stream:
            st = os.fstat(raw_stream.fileno())
            if not stat.S_ISREG(st.st_mode):
                return None
            if artifact.is_compressed:
                with artifact.open_binary(
                    source=raw_stream, max_output_bytes=max_bytes + 1
                ) as decoded:
                    data = decoded.read(max_bytes + 1)
            else:
                if st.st_size > max_bytes:
                    return None
                data = raw_stream.read(max_bytes + 1)
            if len(data) > max_bytes:
                return None
            return data
    except (ArtifactCompressionError, OSError):
        return None


class _SingleRecordReader:
    """In-memory 1-2 file ``CollectionReader`` for cold single-record validation via public APIs."""

    def __init__(
        self,
        record_rel: str,
        record_bytes: bytes,
        schema_rel: str | None = None,
        schema_bytes: bytes | None = None,
    ) -> None:
        self._record_rel = record_rel
        self._files: dict[str, bytes] = {record_rel: record_bytes}
        if schema_rel is not None and schema_bytes is not None:
            self._files[schema_rel] = schema_bytes

    @property
    def identity(self) -> str:
        return f"single-v1:{self._record_rel}"

    def list_files(self, *, max_entries: int) -> CollectionListing:
        from softschema.collection import CollectionFile, CollectionListing

        entries = tuple(
            CollectionFile(rel, "single", len(data)) for rel, data in sorted(self._files.items())
        )
        return CollectionListing(entries, True, ())

    def read_file(self, file: CollectionFile, *, max_bytes: int) -> bytes | None:
        data = self._files.get(file.path)
        if data is None or len(data) > max_bytes:
            return None
        return data


def _record_payload(
    *,
    path: str,
    folder_path: str,
    record: CollectionRecord,
    rel_to_collection: str,
    schema_wire: str | None,
    table_label: str | None,
    external_body: bool = False,
    table_addressable: bool = True,
) -> dict[str, Any]:
    contract = record.metadata.contract_id if record.metadata is not None else None
    row_key = record_key_for_path(rel_to_collection)
    table_query = (
        urlencode({"table": contract, "record": row_key})
        if (contract and table_addressable)
        else None
    )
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
        "errors": json_safe_tree([dict(e) for e in record.errors]),
        "repairs": json_safe_tree([dict(r) for r in record.repairs]),
        "envelope": record.envelope,
        "has_body": external_body or bool(record.body and record.body.strip()),
        "table_query": table_query,
    }


def _describe_record_with_reader(
    *,
    path: str,
    folder_path: str,
    rel_to_collection: str,
    record_rel: str,
    record_bytes: bytes,
    schema_rel: str | None = None,
    schema_bytes: bytes | None = None,
    schema_wire: str | None = None,
    table_addressable: bool = True,
) -> dict[str, Any] | None:
    from softschema.collection import scan_collection_reader

    logical_record_rel = strip_compression_suffix(record_rel)
    reader = _SingleRecordReader(
        logical_record_rel,
        record_bytes,
        schema_rel=schema_rel,
        schema_bytes=schema_bytes,
    )
    scan = scan_collection_reader(
        reader,
        max_entries=4,
        max_file_bytes=max(_RECORD_READ_MAX_BYTES, _SCHEMA_READ_MAX_BYTES),
        max_total_bytes=_RECORD_READ_MAX_BYTES + _SCHEMA_READ_MAX_BYTES,
    )
    record = next((rec for rec in scan.records if rec.path == logical_record_rel), None)
    if record is None or record.metadata is None:
        return None
    fallback_label = _short_label(record.metadata.contract_id)
    table_label = fallback_label
    bound_schema_wire = schema_wire if record.schema else None
    if record.schema:
        for definition in scan.schemas:
            if definition.path == record.schema:
                table_label = _title_label(definition.document, fallback_label)
                break
    return _record_payload(
        path=path,
        folder_path=folder_path,
        record=record,
        rel_to_collection=rel_to_collection,
        schema_wire=bound_schema_wire,
        table_label=table_label,
        table_addressable=table_addressable,
    )


def _describe_record_single(
    path: str,
    name: str,
    raw: bytes,
    *,
    local_file: Path | None,
    root_dir: Path | None,
) -> dict[str, Any] | None:
    folder_path = _parent_wire_path(path, is_filesystem=local_file is not None)
    rel_to_collection = name
    collection_dir: Path | None = None
    resolved_file: Path | None = None
    resolved_root: Path | None = None

    if local_file is not None and root_dir is not None:
        resolved_file = local_file.resolve()
        resolved_root = root_dir.resolve()
        collection_dir, scoped_subdir = collection_scope(resolved_file.parent, resolved_root)
        if resolved_file.is_relative_to(collection_dir):
            rel_to_collection = resolved_file.relative_to(collection_dir).as_posix()
        # Fast path: reuse warm CollectionIndex ONLY when both the record file's and its
        # bound schema's live stat stamps still match the cached snapshot.
        existing = peek_index(collection_dir, resolved_root, scoped_subdir=scoped_subdir)
        if existing is not None:
            with existing._lock:
                version = existing._view
            snapshot = version.snapshot
            if snapshot is not None:
                found = version.records_by_path.get(rel_to_collection)
                known_stamps = getattr(snapshot, "_known_stamps", None)
                if (
                    found is not None
                    and found.metadata is not None
                    and isinstance(known_stamps, dict)
                ):
                    try:
                        live_rec_stamp = _stamp_text(resolved_file.stat())
                    except OSError:
                        live_rec_stamp = ""
                    stamps_fresh = bool(live_rec_stamp) and (
                        known_stamps.get(rel_to_collection) == live_rec_stamp
                    )
                    schema_wire: str | None = None
                    if stamps_fresh and found.schema:
                        try:
                            schema_abs = Path(os.path.normpath(collection_dir / found.schema))
                            if (
                                schema_abs.is_relative_to(resolved_root)
                                and schema_abs.resolve(strict=True) == schema_abs
                                and known_stamps.get(found.schema) == _stamp_text(schema_abs.stat())
                            ):
                                schema_wire = _wire_under_root(schema_abs, resolved_root)
                            else:
                                stamps_fresh = False
                        except OSError:
                            stamps_fresh = False
                    if stamps_fresh:
                        fallback_label = _short_label(found.metadata.contract_id)
                        table_label = fallback_label
                        if found.schema:
                            for definition in snapshot.schemas:
                                if definition.path == found.schema:
                                    table_label = _title_label(definition.document, fallback_label)
                                    break
                        return _record_payload(
                            path=path,
                            folder_path=folder_path,
                            record=found,
                            rel_to_collection=rel_to_collection,
                            schema_wire=schema_wire,
                            table_label=table_label,
                            external_body=rel_to_collection in version.external_body_paths,
                        )

    # Cold single-file parse + bounded explicit schema validation via public APIs.
    record_rel = rel_to_collection
    schema_rel: str | None = None
    schema_bytes: bytes | None = None
    schema_wire = None

    logical_name = strip_compression_suffix(name)
    is_compressed = codec_for_name(name) is not None
    if resolved_file is not None and resolved_root is not None:
        ref = relative_schema_pointer(logical_name, raw)
        if ref is not None and not pointer_enters_denied_dir(ref.split("/")):
            try:
                target = Path(os.path.normpath(resolved_file.parent / ref))
                target_logical_name = strip_compression_suffix(target.name)
                if (
                    is_schema_filename(target_logical_name)
                    and target.is_relative_to(resolved_root)
                    and not pointer_enters_denied_dir(target.relative_to(resolved_root).parts)
                    and target.resolve(strict=True) == target
                    and target.is_file()
                ):
                    loaded = _read_schema_bounded(target, _SCHEMA_READ_MAX_BYTES)
                    if loaded is not None:
                        base_dir = Path(os.path.commonpath([resolved_file.parent, target.parent]))
                        record_rel = resolved_file.relative_to(base_dir).as_posix()
                        schema_rel = strip_compression_suffix(
                            target.relative_to(base_dir).as_posix()
                        )
                        schema_bytes = loaded
                        schema_wire = _wire_under_root(target, resolved_root)
            except (OSError, ValueError):
                pass

    return _describe_record_with_reader(
        path=path,
        folder_path=folder_path,
        rel_to_collection=rel_to_collection,
        record_rel=record_rel,
        record_bytes=raw,
        schema_rel=schema_rel,
        schema_bytes=schema_bytes,
        schema_wire=schema_wire,
        # Folder collections index plain records only; omit `table_query` for
        # compressed records so "Open in table" never links to a 404.
        table_addressable=not is_compressed,
    )


def _file_name(ref: ContentRef, path: str, *, is_filesystem: bool) -> str:
    if is_filesystem:
        return path.rsplit("/", 1)[-1]
    from metabrowser.git.tree_source import GitPath, GitPathError

    try:
        return GitPath.from_wire(ref.identity).display().rsplit("/", 1)[-1]
    except GitPathError:
        return path.rsplit("/", 1)[-1]


def _common_prefix_len(a: tuple[bytes, ...], b: tuple[bytes, ...]) -> int:
    idx = 0
    limit = min(len(a), len(b))
    while idx < limit and a[idx] == b[idx]:
        idx += 1
    return idx


async def describe_handler(request: Request) -> JSONResponse:
    """Read-only SoftSchema metadata route for folders, single records, and schemas."""
    path = request.query_params.get("path", "")
    wait = request.query_params.get("wait") == "1"
    table_id = request.query_params.get("table") or None
    record_key = request.query_params.get("record") or None

    if (table_id is not None and len(table_id) > TABLE_TOKEN_MAX_CHARS) or (
        record_key is not None and len(record_key) > TABLE_TOKEN_MAX_CHARS
    ):
        return JSONResponse(
            {
                "code": "bad_query",
                "error": "Query parameter exceeds the maximum token length.",
            },
            status_code=400,
        )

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

        ref = await session.lease.read(resolve_content(path))
        if ref is None:
            session.lease.require_held()
            return JSONResponse({"code": "softschema_not_found"}, status_code=404)

        fs_root = session.subject.filesystem_root
        is_fs = fs_root is not None
        name = _file_name(ref, path, is_filesystem=is_fs)
        logical_name = strip_compression_suffix(name)
        ext = ref.logical_ext.lower()
        read_limit = (
            _SCHEMA_READ_MAX_BYTES if is_schema_filename(logical_name) else _RECORD_READ_MAX_BYTES
        )
        window = await session.lease.read(read_content_window(ref, max_bytes=read_limit))
        session.lease.require_held()

        # Reject truncated schema/record reads so partial YAML/JSON never silently parses
        # as an incomplete valid schema or record.
        if window.has_more:
            return JSONResponse({"code": "softschema_not_found"}, status_code=404)

        if is_schema_filename(logical_name) or (
            len(window.data) <= _SCHEMA_READ_MAX_BYTES and offers_schema_file(window.data, ext)
        ):
            described = await session.lease.read(
                run_in_threadpool(_describe_schema_bytes, path, ext, window.data)
            )
            session.lease.require_held()
            if described is not None:
                return JSONResponse(described)

        can_describe = await session.lease.read(
            run_in_threadpool(_can_describe_record, ext, window.data)
        )
        session.lease.require_held()
        if can_describe:
            if fs_root is not None:
                local_file = _resolve_under_root(path, fs_root)
                described = await session.lease.read(
                    run_in_threadpool(
                        _describe_record_single,
                        path,
                        name,
                        window.data,
                        local_file=local_file,
                        root_dir=fs_root,
                    )
                )
                session.lease.require_held()
                if described is not None:
                    return JSONResponse(described)
            else:
                # Pinned Git single-record `/describe`: resolve collection root + warm cache
                # or explicit relative schema pointer in the same commit so `record_key`,
                # `state`, `schema_path`, and `table_query` match `CollectionSource`.
                folder_path = _parent_wire_path(path, is_filesystem=False)
                parent_dir = await session.lease.read(
                    resolve_content_directory(folder_path, session=session)
                )
                pinned_root = None
                cached_version = None
                if parent_dir is not None:
                    pinned_root, cached_version = await session.lease.read(
                        peek_pinned_scope(parent_dir)
                    )
                from metabrowser.git.tree_source import GitPath, GitPathError

                try:
                    ref_parts = GitPath.from_wire(ref.identity).segments
                except GitPathError:
                    ref_parts = ()
                rel_to_collection = name
                if (
                    pinned_root is not None
                    and ref_parts
                    and ref_parts[: len(pinned_root.parts)] == pinned_root.parts
                ):
                    try:
                        rel_to_collection = b"/".join(ref_parts[len(pinned_root.parts) :]).decode(
                            "utf-8"
                        )
                    except UnicodeDecodeError:
                        rel_to_collection = name

                if (
                    cached_version is not None
                    and cached_version.snapshot is not None
                    and (found := cached_version.records_by_path.get(rel_to_collection)) is not None
                    and found.metadata is not None
                ):
                    fallback_label = _short_label(found.metadata.contract_id)
                    table_label = fallback_label
                    schema_wire = None
                    if found.schema and pinned_root is not None:
                        schema_wire = pinned_root.relative_identity(found.schema.encode("utf-8"))
                        for definition in cached_version.snapshot.schemas:
                            if definition.path == found.schema:
                                table_label = _title_label(definition.document, fallback_label)
                                break
                    session.lease.require_held()
                    return JSONResponse(
                        _record_payload(
                            path=path,
                            folder_path=folder_path,
                            record=found,
                            rel_to_collection=rel_to_collection,
                            schema_wire=schema_wire,
                            table_label=table_label,
                        )
                    )

                record_rel = rel_to_collection
                schema_rel: str | None = None
                schema_bytes: bytes | None = None
                schema_wire = None
                pointer = await session.lease.read(
                    asyncio.to_thread(relative_schema_pointer, logical_name, window.data)
                )
                if (
                    pointer
                    and not pointer_enters_denied_dir(pointer.split("/"))
                    and parent_dir is not None
                ):
                    try:
                        target_entry = await session.lease.read(
                            parent_dir.resolve(pointer.encode("utf-8"))
                        )
                    except (ContentReadError, UnicodeEncodeError):
                        target_entry = None
                    if (
                        target_entry is not None
                        and target_entry.file is not None
                        and target_entry.parts
                    ):
                        target_parts = [
                            part.decode("utf-8", errors="ignore") for part in target_entry.parts
                        ]
                        if is_schema_filename(
                            strip_compression_suffix(target_parts[-1])
                        ) and not pointer_enters_denied_dir(target_parts):
                            schema_window = await session.lease.read(
                                read_content_window(
                                    target_entry.file, max_bytes=_SCHEMA_READ_MAX_BYTES
                                )
                            )
                            if not schema_window.has_more and ref_parts:
                                common_len = _common_prefix_len(
                                    ref_parts[:-1], target_entry.parts[:-1]
                                )
                                try:
                                    record_rel = b"/".join(ref_parts[common_len:]).decode("utf-8")
                                    schema_rel = strip_compression_suffix(
                                        b"/".join(target_entry.parts[common_len:]).decode("utf-8")
                                    )
                                    schema_bytes = schema_window.data
                                    schema_wire = target_entry.identity
                                except UnicodeDecodeError:
                                    pass

                described = await session.lease.read(
                    run_in_threadpool(
                        _describe_record_with_reader,
                        path=path,
                        folder_path=folder_path,
                        rel_to_collection=rel_to_collection,
                        record_rel=record_rel,
                        record_bytes=window.data,
                        schema_rel=schema_rel,
                        schema_bytes=schema_bytes,
                        schema_wire=schema_wire,
                        table_addressable=codec_for_name(name) is None,
                    )
                )
                session.lease.require_held()
                if described is not None:
                    return JSONResponse(described)
    except ContentReadError as error:
        return JSONResponse(content_error_wire(error), status_code=error.http_status)

    session.lease.require_held()
    return JSONResponse({"code": "softschema_not_found"}, status_code=404)
