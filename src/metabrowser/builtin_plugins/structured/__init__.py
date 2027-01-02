"""Python sidekick for the structured (JSON/YAML) plugin.

Mounts ``/api/plugin/structured/parsed``: parses a JSON / YAML file
once per ``(identity, fingerprint)`` and ships a JSON envelope with the
parsed structure and tree-shape metadata (node count, max depth, and
whether on-demand Copy-as-YAML is within budget) the client uses for
budget decisions.

Canonical YAML re-serialization is served lazily via
``/api/plugin/structured/parsed?path=<identity>&projection=yaml`` from
the same cached parse so opening Tree view never pays eager YAML dump
cost.

Failure modes are surfaced explicitly:
- ``parse_error`` is set on malformed input, and on a compressed file whose
  stream cannot be decoded; the client falls back to the Source view and
  renders the error in a banner.
- ``truncated`` is set when the content exceeds STRUCTURED_PARSE_MAX_BYTES;
  same fallback behavior.
- ``yaml_truncated`` is set on ``?projection=yaml`` when the parsed tree
  exceeds ``STRUCTURED_PRETTY_YAML_MAX_NODES``.

One handler serves every source kind. The content reader answers an attached
folder and a pinned revision through the same bounded calls, runs the blocking
part off the event loop, and reports the fingerprint the cache is keyed on, so
nothing here branches on which subject is active.

``size`` is the size of the file as it is stored, whatever was read or parsed:
its size on disk under a folder, which for ``data.json.gz`` is the compressed
size, as ``/api/file`` reports it; and the blob's length on a pinned revision.
It is not capped at the parse limit.
"""

from __future__ import annotations

import asyncio
import functools
from typing import Final

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from metabrowser.builtin_plugins.structured import parser as _parser
from metabrowser.builtin_plugins.structured.nodes_route import (
    read_projection,
    structured_ref_scope,
)
from metabrowser.builtin_plugins.structured.parser import (
    STRUCTURED_PARSE_MAX_BYTES,
    StructuredPayload,
    error_payload,
    json_safe_tree,
    lookup_structured_payload,
    parse_structured_bytes,
    remember_structured_payload,
    serialize_structured_payload,
    truncated_payload,
)
from metabrowser.content_errors import SourceChangedError, content_error_wire
from metabrowser.frontmatter_yaml import json_safe_scalar, yaml_parser_mode
from metabrowser.http_caching import build_scoped_etag, etag_headers, matches_if_none_match
from metabrowser.plugin_api import (
    ArtifactCompressionError,
    ArtifactDecompressionLimitError,
    ContentReadError,
    ContentRef,
    read_content_window,
    resolve_content,
)

STRUCTURED_EXTS = (".json", ".yaml", ".yml")

_INITIAL_PARSE_MAX_BYTES: Final = STRUCTURED_PARSE_MAX_BYTES


def _parse_max_bytes() -> int:
    if STRUCTURED_PARSE_MAX_BYTES != _INITIAL_PARSE_MAX_BYTES:
        return STRUCTURED_PARSE_MAX_BYTES
    return _parser.STRUCTURED_PARSE_MAX_BYTES


class _ContentChangedError(SourceChangedError):
    """Filesystem content changed while reading its bytes on a cache miss."""

    def __init__(self, current_ref: ContentRef | None) -> None:
        super().__init__("The file changed while it was being read.")
        self.current_ref = current_ref


def _envelope(
    *,
    path: str,
    ext: str,
    fingerprint: str,
    size: int | None,
    payload: StructuredPayload,
    headers: dict[str, str],
) -> JSONResponse:
    safe_parsed = json_safe_tree(payload.parsed)
    safe_error = (
        str(json_safe_scalar(payload.parse_error)) if payload.parse_error is not None else None
    )
    return JSONResponse(
        {
            "type": "structured",
            "path": path,
            "ext": ext,
            "mtime_hash": fingerprint,
            "size": size,
            "parsed": safe_parsed,
            "node_count": payload.node_count,
            "max_depth": payload.max_depth,
            "comments_supported": False,
            "parse_error": safe_error,
            "truncated": payload.truncated,
            "yaml_available": _parser.yaml_copy_available(payload),
        },
        headers=headers,
    )


def _yaml_envelope(
    *,
    path: str,
    ext: str,
    fingerprint: str,
    size: int | None,
    payload: StructuredPayload,
    headers: dict[str, str],
) -> JSONResponse:
    safe_error = (
        str(json_safe_scalar(payload.parse_error)) if payload.parse_error is not None else None
    )
    yaml_truncated = (
        not payload.truncated
        and payload.parse_error is None
        and payload.node_count > _parser.STRUCTURED_PRETTY_YAML_MAX_NODES
    )
    safe_yaml = (
        ""
        if yaml_truncated or not payload.pretty_yaml
        else str(json_safe_scalar(payload.pretty_yaml))
    )
    return JSONResponse(
        {
            "type": "structured_yaml",
            "path": path,
            "ext": ext,
            "mtime_hash": fingerprint,
            "size": size,
            "pretty_yaml": safe_yaml,
            "node_count": payload.node_count,
            "max_depth": payload.max_depth,
            "comments_supported": False,
            "parse_error": safe_error,
            "truncated": payload.truncated,
            "yaml_truncated": yaml_truncated,
        },
        headers=headers,
    )


async def parsed_handler(request: Request) -> Response:
    """``GET /api/plugin/structured/parsed?path=<identity>[&projection=nodes|yaml]``.

    Without ``projection``, returns the parsed structure without eager YAML
    serialization; the client mounts the Tree view from this, and the Source
    view goes through ``/api/file`` like every other text kind.
    With ``projection=yaml``, materializes bounded canonical YAML on demand
    from the shared parse cache for Copy as YAML without re-shipping ``parsed``.
    With ``projection=nodes``, delegates to the ordered node-table projection.
    """

    raw_path = request.query_params.get("path", "")
    projection = request.query_params.get("projection")
    ref: ContentRef | None = None
    ext = ""
    try:
        ref = await resolve_content(raw_path)
        if ref is None:
            return JSONResponse({"error": "Not found", "path": raw_path}, status_code=404)
        ext = ref.logical_ext
        if projection == "nodes" and (
            ext in STRUCTURED_EXTS
            or (
                ext == ".md"
                and (
                    request.query_params.get("frontmatter") == "1"
                    or "fence_line" in request.query_params
                )
            )
        ):
            return await read_projection(ref, request.query_params, request=request)
        if ext not in STRUCTURED_EXTS:
            return JSONResponse(
                {"error": "Unsupported extension", "path": raw_path, "ext": ext},
                status_code=400,
            )
        parse_limit = _parse_max_bytes()
        yaml_mode = yaml_parser_mode() if ext in (".yaml", ".yml") else ""
        if projection == "yaml":
            expected_revision = request.query_params.get("mtime_hash")
            if expected_revision is not None and expected_revision != ref.fingerprint:
                return JSONResponse(
                    {
                        "type": "structured_yaml",
                        "path": ref.identity,
                        "ext": ext,
                        "mtime_hash": ref.fingerprint,
                        "size": ref.stored_size,
                        "status": "changed",
                    },
                    status_code=409,
                )
            yaml_etag = build_scoped_etag(
                f"structured-yaml\0{structured_ref_scope(ref)}\0{ref.identity}\0{ext}\0"
                f"{ref.fingerprint}\0{parse_limit}\0{yaml_mode}\0"
                f"{_parser.STRUCTURED_PRETTY_YAML_MAX_NODES}"
            )
            yaml_headers = etag_headers(yaml_etag)
            if matches_if_none_match(request, yaml_etag, wildcard=False):
                if ref.lease is not None:
                    ref.lease.require_held()
                return Response(status_code=304, headers=yaml_headers)
            payload = await load_structured_payload(ref, serialize=True)
            response = await asyncio.to_thread(
                functools.partial(
                    _yaml_envelope,
                    path=ref.identity,
                    ext=ext,
                    fingerprint=ref.fingerprint,
                    size=ref.stored_size,
                    payload=payload,
                    headers=yaml_headers,
                )
            )
            if ref.lease is not None:
                ref.lease.require_held()
            return response
        if projection is not None:
            return JSONResponse(
                {
                    "error": "Unsupported projection",
                    "path": raw_path,
                    "projection": projection,
                },
                status_code=400,
            )
        etag = build_scoped_etag(
            f"structured-parsed\0{structured_ref_scope(ref)}\0{ref.identity}\0{ext}\0"
            f"{ref.fingerprint}\0{parse_limit}\0{yaml_mode}\0"
            f"{_parser.STRUCTURED_PRETTY_YAML_MAX_NODES}"
        )
        headers = etag_headers(etag)
        if matches_if_none_match(request, etag, wildcard=False):
            if ref.lease is not None:
                ref.lease.require_held()
            return Response(status_code=304, headers=headers)
        payload = await load_structured_payload(ref, serialize=False)
        response = await asyncio.to_thread(
            functools.partial(
                _envelope,
                path=ref.identity,
                ext=ext,
                fingerprint=ref.fingerprint,
                size=ref.stored_size,
                payload=payload,
                headers=headers,
            )
        )
        if ref.lease is not None:
            ref.lease.require_held()
        return response
    except _ContentChangedError as exc:
        changed_ref = exc.current_ref if exc.current_ref is not None else ref
        return JSONResponse(
            {
                "type": "structured_yaml" if projection == "yaml" else "structured",
                "path": changed_ref.identity if changed_ref is not None else raw_path,
                "ext": ext,
                "mtime_hash": changed_ref.fingerprint if changed_ref is not None else "",
                "size": changed_ref.stored_size if changed_ref is not None else None,
                "status": "changed",
            },
            status_code=409,
        )
    except ContentReadError as exc:
        return JSONResponse(
            {**content_error_wire(exc), "path": raw_path}, status_code=exc.http_status
        )


async def load_structured_payload(
    ref: ContentRef, *, serialize: bool = False, parse_limit: int | None = None
) -> StructuredPayload:
    """The parse of *ref*'s content, from the cache when its fingerprint has not changed.

    The Tree view's route, the Values Tier B projection (nodes_route.py), the
    record-list table source (records.py), and on-demand Copy-as-YAML
    (``?projection=yaml``) all read a file through this, so whichever view opens a
    file first, the others reuse its parse. Default loads ask with ``serialize=False``
    because pure-Python YAML emission dominates mid-sized JSON load CPU;
    ``?projection=yaml`` asks with ``serialize=True`` to materialize canonical YAML
    from the cached parse without re-reading or re-parsing disk.
    """

    if ref.lease is not None:
        ref.lease.require_held()
    ext = ref.logical_ext
    scope = structured_ref_scope(ref)
    effective_limit = _parse_max_bytes() if parse_limit is None else parse_limit
    active_yaml_mode = yaml_parser_mode() if ext in (".yaml", ".yml") else None
    payload = lookup_structured_payload(ref.identity, ext, ref.fingerprint, scope=scope)
    if payload is not None and (
        effective_limit < 0
        or (payload.truncated and payload.parse_limit != effective_limit)
        or (not payload.truncated and payload.source_bytes > effective_limit)
        or (
            active_yaml_mode is not None
            and payload.yaml_mode is not None
            and payload.yaml_mode != active_yaml_mode
        )
    ):
        payload = None
    if payload is None:
        payload = (
            await _parse(ref, ext, serialize=serialize)
            if parse_limit is None
            else await _parse(ref, ext, serialize=serialize, parse_limit=effective_limit)
        )
    elif serialize and not payload.serialized and _parser.yaml_copy_available(payload):
        payload = await asyncio.to_thread(serialize_structured_payload, payload)
    else:
        return payload
    if ref.lease is not None:
        ref.lease.require_held()
    if structured_ref_scope(ref) == scope:
        remember_structured_payload(ref.identity, ext, ref.fingerprint, payload, scope=scope)
    return payload


async def _parse(
    ref: ContentRef, ext: str, *, serialize: bool = False, parse_limit: int | None = None
) -> StructuredPayload:
    """Bounded read plus parse.

    Content past the cap is ``truncated``, not an error: the Tree view falls
    back to Source on that flag, which is a better answer for a reader than a
    failed request, and it is the same answer for content too large to read at
    all. The cap is enforced by the read, not by a declared size, because a
    compressed artifact's declared size is a trailer nothing verifies.

    A compressed file whose stream cannot be decoded is a ``parse_error`` for the
    same reason: the file is there, and the Source view says what is wrong with
    it. Both are what 0.11.0 answered. Content that is gone or cannot be opened
    stays the read's own error.

    Under a negative cap nothing fits, so nothing is read and every file is
    ``truncated``. That is 0.11.0's answer for a file that is not compressed: it
    compared the file's size with the cap before opening it, and every size, an
    empty file's too, is past a negative cap. The read itself refuses a negative
    bound, so the setting is settled here and never reaches it.
    """

    effective_limit = _parse_max_bytes() if parse_limit is None else parse_limit
    if effective_limit < 0:
        if ref.lease is not None:
            ref.lease.require_held()
        return truncated_payload(parse_limit=effective_limit)
    try:
        window = await read_content_window(ref, max_bytes=effective_limit)
    except ContentReadError as exc:
        # A compressed artifact past a resource bound, its time budget included, and a
        # blob a pin will not read for its size.
        if isinstance(exc, ArtifactDecompressionLimitError) or exc.http_status == 413:
            return truncated_payload(parse_limit=effective_limit)
        if isinstance(exc, ArtifactCompressionError):
            return error_payload(exc)
        raise
    if ref.lease is not None:
        ref.lease.require_held()
    else:
        # A filesystem ref captures its fingerprint before its reader opens the path.
        # Refuse a replacement during that read so new bytes are never cached or
        # returned under a stale mtime_hash.
        after = await resolve_content(ref.identity)
        if (
            after is None
            or after.fingerprint != ref.fingerprint
            or after.storage_tag != ref.storage_tag
        ):
            raise _ContentChangedError(after)
    if window.has_more:
        return truncated_payload(parse_limit=effective_limit)
    return await asyncio.to_thread(
        functools.partial(parse_structured_bytes, window.data, ext, serialize=serialize)
    )
