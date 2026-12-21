"""Starlette HTTP routes for ``GET /api/updates`` and ``GET /api/updates/item``.

Follows four shared server invariants:

* **Plain folders never touch the application cache or provider modules.** Provider
  sources (:func:`~metabrowser.cache.providers.update_sources_for`) are imported lazily
  strictly *after* :func:`~metabrowser.git.repo.repo_info` confirms ``is_repo: true``.
* **Every HTTP validator comes from :func:`~metabrowser.http_caching.build_scoped_etag`**
  (directly or through :mod:`~metabrowser.git.route_memo`), and conditional requests
  compare via :func:`~metabrowser.http_caching.matches_if_none_match`.
* **Crisp typed errors:** invalid query parameters return ``400 invalid_param``, stale
  cursors return ``409 updates_stale``, and absent single items return
  ``404 update_item_not_found``.
* **Protected by ``SourcePinGuard``:** mounted under ``/api/updates*`` in
  :mod:`metabrowser.server`.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import Final

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from metabrowser.git.process import GitError, GitLocation, failure_detail
from metabrowser.git.pulse import short_ref_name
from metabrowser.git.ref_state import owned_ref_state, ref_state
from metabrowser.git.repo import RepoContext, repo_info, repo_info_for_refs
from metabrowser.git.route_memo import keep_answer, kept_answer
from metabrowser.git.routes import session_git_location
from metabrowser.git.wire import GitRepoInfo
from metabrowser.http_caching import build_scoped_etag, etag_headers, matches_if_none_match
from metabrowser.objects.common import parse_utc_timestamp
from metabrowser.settings import (
    UPDATES_DEFAULT_LIMIT,
    UPDATES_MAX_LIMIT,
)
from metabrowser.source import as_git_revision_subject, get_source_session
from metabrowser.updates.clump import (
    InvalidUpdatesCursorError,
    StaleUpdatesCursorError,
    decode_updates_cursor,
)
from metabrowser.updates.composer import (
    InvalidUpdatesParamError,
    compose_updates,
    resolve_update_item,
    window_bounds,
)
from metabrowser.updates.models import (
    SourceCoverage,
    UpdatesScope,
    UpdatesWindow,
)
from metabrowser.updates.registry import (
    UpdateSource,
    UpdateSourceRequest,
    UpdateSourceResult,
    registered_update_source_providers,
    registered_update_sources,
)
from metabrowser.updates.sources import core_update_sources, resolve_default_branch

log = logging.getLogger(__name__)

_MAX_NOW_EPOCH: Final[int] = 253_402_300_799
_MAX_ACTOR_LEN: Final[int] = 128
_MAX_ITEM_ID_LEN: Final[int] = 512
_TOKEN_RE: Final = re.compile(r"\A[a-z][a-z0-9]*(?:-[a-z0-9]+)*\Z")


def _invalid_param(param: str, message: str) -> JSONResponse:
    return JSONResponse(
        {"error": message, "code": "invalid_param", "param": param},
        status_code=400,
    )


def _parse_bool(request: Request, name: str, *, default: bool = False) -> bool | JSONResponse:
    raw = request.query_params.get(name)
    if raw is None or raw == "":
        return default
    lowered = raw.strip().lower()
    if lowered in ("1", "true"):
        return True
    if lowered in ("0", "false"):
        return False
    return _invalid_param(name, f"{name} must be 0 or 1")


def _parse_window(request: Request, *, default: UpdatesWindow) -> UpdatesWindow | JSONResponse:
    raw = request.query_params.get("window")
    if not raw:
        return default
    try:
        return UpdatesWindow(raw)
    except ValueError:
        allowed = ", ".join(member.value for member in UpdatesWindow)
        return _invalid_param("window", f"window must be one of: {allowed}")


def _parse_scope(request: Request, *, default: UpdatesScope) -> UpdatesScope | JSONResponse:
    raw = request.query_params.get("scope")
    if not raw:
        return default
    try:
        return UpdatesScope(raw)
    except ValueError:
        allowed = ", ".join(member.value for member in UpdatesScope)
        return _invalid_param("scope", f"scope must be one of: {allowed}")


def _parse_now(request: Request) -> int | None | JSONResponse:
    raw = request.query_params.get("now")
    if raw is None or raw == "":
        return None
    try:
        parsed = int(raw)
    except ValueError:
        return _invalid_param("now", "now must be an integer Unix timestamp in seconds")
    if parsed < 0 or parsed > _MAX_NOW_EPOCH:
        return _invalid_param("now", "now is outside the supported UTC timestamp range")
    return parsed


def _parse_timestamp_param(raw: str, param: str) -> int | JSONResponse:
    stripped = raw.strip()
    if not stripped:
        return _invalid_param(param, f"{param} must be a Unix timestamp or UTC ISO-8601 string")
    if stripped.isdigit() or (stripped.startswith("-") and stripped[1:].isdigit()):
        parsed = int(stripped)
        if parsed < 0 or parsed > _MAX_NOW_EPOCH:
            return _invalid_param(param, f"{param} is outside the supported UTC timestamp range")
        return parsed
    try:
        dt = parse_utc_timestamp(stripped)
    except ValueError:
        return _invalid_param(
            param, f"{param} must be Unix seconds or UTC ISO-8601 YYYY-MM-DDTHH:MM:SSZ"
        )
    epoch = int(dt.timestamp())
    if epoch < 0 or epoch > _MAX_NOW_EPOCH:
        return _invalid_param(param, f"{param} is outside the supported UTC timestamp range")
    return epoch


def _parse_bucket(request: Request) -> tuple[int | None, int | None] | JSONResponse:
    raw_start = request.query_params.get("bucket_start")
    raw_end = request.query_params.get("bucket_end")
    has_start = raw_start is not None and raw_start != ""
    has_end = raw_end is not None and raw_end != ""
    if not has_start and not has_end:
        return None, None
    if not has_start:
        return _invalid_param("bucket_start", "bucket_start is required when bucket_end is set")
    if not has_end:
        return _invalid_param("bucket_end", "bucket_end is required when bucket_start is set")
    assert raw_start is not None and raw_end is not None
    start = _parse_timestamp_param(raw_start, "bucket_start")
    if isinstance(start, JSONResponse):
        return start
    end = _parse_timestamp_param(raw_end, "bucket_end")
    if isinstance(end, JSONResponse):
        return end
    if start >= end:
        return _invalid_param("bucket_start", "bucket_start must be earlier than bucket_end")
    return start, end


def _parse_token_list(request: Request, name: str) -> tuple[str, ...] | None | JSONResponse:
    values = request.query_params.getlist(name)
    if not values:
        return None
    tokens: list[str] = []
    for raw in values:
        if raw == "":
            return _invalid_param(name, f"{name} must not be empty")
        for segment in raw.split(","):
            item = segment.strip()
            if not item or len(item) > 64 or _TOKEN_RE.fullmatch(item) is None:
                return _invalid_param(name, f"invalid token in {name}")
            if item not in tokens:
                tokens.append(item)
    return tuple(tokens)


def _parse_actor(request: Request) -> str | None | JSONResponse:
    raw = request.query_params.get("actor")
    if raw is None or raw == "":
        return None
    stripped = raw.strip()
    if not stripped or len(stripped) > _MAX_ACTOR_LEN or any(ord(ch) < 32 for ch in stripped):
        return _invalid_param("actor", f"actor must be 1 to {_MAX_ACTOR_LEN} printable characters")
    return stripped


def _clamped_limit(raw: str) -> int:
    try:
        value = int(raw)
    except ValueError:
        return UPDATES_DEFAULT_LIMIT
    return max(1, min(value, UPDATES_MAX_LIMIT))


def _resolve_now_and_clock(
    *,
    window: UpdatesWindow,
    explicit_now: int | None,
    has_bucket: bool,
) -> tuple[int, str]:
    if explicit_now is not None:
        return explicit_now, f"now:{explicit_now}"
    # Ceiling-quantize to the end of the current UTC minute so ETag identity and body match
    # while commits/events made earlier in the same minute remain included.
    now_s = min(_MAX_NOW_EPOCH, ((int(time.time()) // 60) + 1) * 60)
    if has_bucket:
        return now_s, "bucket"
    if window is UpdatesWindow.all:
        return now_s, f"all:{now_s // 60}"
    return now_s, f"min:{now_s // 60}"


async def _resolve_repo(
    location: GitLocation,
) -> tuple[RepoContext | None, GitRepoInfo, str | None, str | None]:
    """Resolve repository presence, ref_state, and served_ref without touching provider cache."""
    try:
        context, info = await repo_info(location)
    except GitError as exc:
        log.warning("updates repository resolution failed: %s", failure_detail(exc))
        return (
            None,
            GitRepoInfo(is_repo=False, root=None, head=None, reason="git_failed"),
            None,
            None,
        )
    if context is None:
        return None, info, None, None

    if location.pinned_revision is None:
        owned = await owned_ref_state(location)
        state = owned if owned is not None else await ref_state(location)
        try:
            context, info = await repo_info_for_refs(location, owned)
        except GitError as exc:
            log.warning("updates repository ref resolution failed: %s", failure_detail(exc))
            return (
                None,
                GitRepoInfo(is_repo=False, root=None, head=None, reason="git_failed"),
                None,
                None,
            )
        if context is None:
            return None, info, None, None
    else:
        state = await ref_state(location)

    pin = as_git_revision_subject(get_source_session().subject)
    served_ref = short_ref_name(pin.ref) if pin is not None else short_ref_name(context.head["ref"])
    return context, info, state, served_ref


class _UnsupportedCoreSource:
    """Reports ``state='unsupported'`` for a core Git source on a non-repository root."""

    def __init__(self, source_id: str, kinds: frozenset[str], reason: str) -> None:
        self._id = source_id
        self._kinds = kinds
        self._reason = reason

    @property
    def id(self) -> str:
        return self._id

    @property
    def kinds(self) -> frozenset[str]:
        return self._kinds

    async def read(self, query: UpdateSourceRequest) -> UpdateSourceResult:
        del query
        return UpdateSourceResult(
            coverage=SourceCoverage(id=self._id, state="unsupported", reason=self._reason),
            token=f"unsupported:{self._reason}",
        )


async def _gather_extra_sources(request: Request, *, is_repo: bool) -> tuple[UpdateSource, ...]:
    """Collect runtime-registered sources and (strictly when ``is_repo``) provider sources."""
    collected: list[UpdateSource] = list(registered_update_sources())
    if is_repo:
        for provider in registered_update_source_providers():
            try:
                collected.extend(await provider.provide(request.app))
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("update source provider failed: %s", type(exc).__name__)
        # Lazily imported ONLY after confirming is_repo so plain folders never load
        # metabrowser.cache.providers or builtin_plugins.github.* (test_plugin_public_api.py).
        from metabrowser.cache.providers import update_sources_for

        collected.extend(await update_sources_for(request.app))
    return tuple(collected)


def _etag_json_response(request: Request, identity: str, payload: dict[str, object]) -> Response:
    headers = etag_headers(build_scoped_etag(identity))
    if matches_if_none_match(request, headers["ETag"]):
        return Response(status_code=304, headers=headers)
    return JSONResponse(payload, headers=headers)


async def api_updates(request: Request) -> Response:
    """``GET /api/updates`` — unified repository activity feed with deterministic clumping."""
    window = _parse_window(request, default=UpdatesWindow.d30)
    if isinstance(window, JSONResponse):
        return window
    scope = _parse_scope(request, default=UpdatesScope.default)
    if isinstance(scope, JSONResponse):
        return scope
    kinds = _parse_token_list(request, "kinds")
    if isinstance(kinds, JSONResponse):
        return kinds
    actor = _parse_actor(request)
    if isinstance(actor, JSONResponse):
        return actor
    requested_sources = _parse_token_list(request, "sources")
    if isinstance(requested_sources, JSONResponse):
        return requested_sources
    sync = _parse_bool(request, "sync", default=False)
    if isinstance(sync, JSONResponse):
        return sync
    explicit_now = _parse_now(request)
    if isinstance(explicit_now, JSONResponse):
        return explicit_now
    bucket_pair = _parse_bucket(request)
    if isinstance(bucket_pair, JSONResponse):
        return bucket_pair
    bucket_start, bucket_end = bucket_pair

    raw_after = request.query_params.get("after")
    after: str | None = None
    if raw_after is not None and raw_after != "":
        try:
            decode_updates_cursor(raw_after)
        except InvalidUpdatesCursorError:
            return _invalid_param("after", "invalid cursor")
        after = raw_after

    limit = _clamped_limit(request.query_params.get("limit", ""))
    now_s, clock_key = _resolve_now_and_clock(
        window=window,
        explicit_now=explicit_now,
        has_bucket=(bucket_start is not None),
    )
    since_s, until_s, bucket_model = window_bounds(
        window=window,
        now_s=now_s,
        bucket_start=bucket_start,
        bucket_end=bucket_end,
    )

    location = session_git_location()
    context, info, state, served_ref = await _resolve_repo(location)
    is_repo = context is not None

    if not is_repo:
        reason = str(info.get("reason") or "not_a_repo")
        base_sources: tuple[UpdateSource, ...] = tuple(
            _UnsupportedCoreSource(source.id, source.kinds, reason)
            for source in core_update_sources()
        )
        extra_sources = await _gather_extra_sources(request, is_repo=False)
        query = UpdateSourceRequest(
            location=None,
            repo_context=None,
            window=window,
            scope=scope,
            since_s=since_s,
            until_s=until_s,
            now_s=now_s,
            default_branch=None,
            served_ref=None,
            sync=sync,
            ref_state=None,
        )
        try:
            outcome = await compose_updates(
                sources=(*base_sources, *extra_sources),
                query=query,
                is_repo=False,
                bucket=bucket_model,
                requested_sources=requested_sources,
                requested_kinds=kinds,
                actor=actor,
                after=after,
                limit=limit,
            )
        except InvalidUpdatesParamError as exc:
            return _invalid_param(exc.param, str(exc))
        except StaleUpdatesCursorError:
            return JSONResponse(
                {"error": "updates changed; refresh required", "code": "updates_stale"},
                status_code=409,
            )
        payload = outcome.response.to_wire()
        etag_id = f"updates\0plain\0{outcome.response.generation}\0{after or ''}\0{limit}"
        return _etag_json_response(request, etag_id, payload)

    extra_sources = await _gather_extra_sources(request, is_repo=True)
    # Pure local-Git fast path memoizes settled responses under ref_state in route_memo.
    bucket_key = "" if bucket_model is None else f"{bucket_model.start}..{bucket_model.end}"
    memo_key: tuple[str, ...] | None = None
    if not extra_sources and state is not None:
        memo_key = (
            "updates",
            location.identity,
            scope.value,
            window.value,
            bucket_key,
            (actor or "").lower(),
            ",".join(sorted(kinds or ())),
            ",".join(sorted(requested_sources or ())),
            after or "",
            str(limit),
            served_ref or "",
            clock_key,
            state,
        )
        kept = kept_answer(request, memo_key)
        if kept is not None:
            return kept

    default_branch, _default_tip = await resolve_default_branch(location, served_ref=served_ref)
    query = UpdateSourceRequest(
        location=location,
        repo_context=context,
        window=window,
        scope=scope,
        since_s=since_s,
        until_s=until_s,
        now_s=now_s,
        default_branch=default_branch,
        served_ref=served_ref,
        sync=sync,
        ref_state=state,
    )
    try:
        outcome = await compose_updates(
            sources=(*core_update_sources(), *extra_sources),
            query=query,
            is_repo=True,
            bucket=bucket_model,
            requested_sources=requested_sources,
            requested_kinds=kinds,
            actor=actor,
            after=after,
            limit=limit,
        )
    except InvalidUpdatesParamError as exc:
        return _invalid_param(exc.param, str(exc))
    except StaleUpdatesCursorError:
        return JSONResponse(
            {"error": "updates changed; refresh required", "code": "updates_stale"},
            status_code=409,
        )

    payload = outcome.response.to_wire()
    if memo_key is not None and outcome.response.complete and await ref_state(location) == state:
        return keep_answer(request, memo_key, payload)

    etag_id = (
        f"updates\0{location.identity}\0{outcome.response.generation}\0"
        f"{after or ''}\0{limit}\0{'|'.join(outcome.source_tokens)}"
    )
    return _etag_json_response(request, etag_id, payload)


async def api_updates_item(request: Request) -> Response:
    """``GET /api/updates/item`` — resolve one ``EventRow`` or ``UpdateRow`` with member summaries."""
    item_type = (request.query_params.get("type") or "").strip()
    if item_type not in ("event", "update"):
        return _invalid_param("type", "type must be 'event' or 'update'")

    item_id = request.query_params.get("id") or ""
    if not item_id or len(item_id) > _MAX_ITEM_ID_LEN or any(ord(ch) < 32 for ch in item_id):
        return _invalid_param("id", f"id must be 1 to {_MAX_ITEM_ID_LEN} printable characters")

    window = _parse_window(request, default=UpdatesWindow.all)
    if isinstance(window, JSONResponse):
        return window
    scope = _parse_scope(request, default=UpdatesScope.all)
    if isinstance(scope, JSONResponse):
        return scope
    requested_sources = _parse_token_list(request, "sources")
    if isinstance(requested_sources, JSONResponse):
        return requested_sources
    sync = _parse_bool(request, "sync", default=False)
    if isinstance(sync, JSONResponse):
        return sync
    explicit_now = _parse_now(request)
    if isinstance(explicit_now, JSONResponse):
        return explicit_now
    bucket_pair = _parse_bucket(request)
    if isinstance(bucket_pair, JSONResponse):
        return bucket_pair
    bucket_start, bucket_end = bucket_pair

    now_s, _clock_key = _resolve_now_and_clock(
        window=window,
        explicit_now=explicit_now,
        has_bucket=(bucket_start is not None),
    )
    since_s, until_s, bucket_model = window_bounds(
        window=window,
        now_s=now_s,
        bucket_start=bucket_start,
        bucket_end=bucket_end,
    )

    location = session_git_location()
    context, info, state, served_ref = await _resolve_repo(location)
    is_repo = context is not None

    if not is_repo:
        reason = str(info.get("reason") or "not_a_repo")
        base_sources: tuple[UpdateSource, ...] = tuple(
            _UnsupportedCoreSource(source.id, source.kinds, reason)
            for source in core_update_sources()
        )
        extra_sources = await _gather_extra_sources(request, is_repo=False)
        query = UpdateSourceRequest(
            location=None,
            repo_context=None,
            window=window,
            scope=scope,
            since_s=since_s,
            until_s=until_s,
            now_s=now_s,
            default_branch=None,
            served_ref=None,
            sync=sync,
            ref_state=None,
        )
        try:
            item_response = await resolve_update_item(
                sources=(*base_sources, *extra_sources),
                query=query,
                is_repo=False,
                item_type=item_type,
                item_id=item_id,
                bucket=bucket_model,
                requested_sources=requested_sources,
            )
        except InvalidUpdatesParamError as exc:
            return _invalid_param(exc.param, str(exc))
    else:
        extra_sources = await _gather_extra_sources(request, is_repo=True)
        default_branch, _default_tip = await resolve_default_branch(location, served_ref=served_ref)
        query = UpdateSourceRequest(
            location=location,
            repo_context=context,
            window=window,
            scope=scope,
            since_s=since_s,
            until_s=until_s,
            now_s=now_s,
            default_branch=default_branch,
            served_ref=served_ref,
            sync=sync,
            ref_state=state,
        )
        try:
            item_response = await resolve_update_item(
                sources=(*core_update_sources(), *extra_sources),
                query=query,
                is_repo=True,
                item_type=item_type,
                item_id=item_id,
                bucket=bucket_model,
                requested_sources=requested_sources,
            )
        except InvalidUpdatesParamError as exc:
            return _invalid_param(exc.param, str(exc))

    if item_response is None:
        return JSONResponse(
            {"error": "update item not found", "code": "update_item_not_found"},
            status_code=404,
        )

    payload = item_response.model_dump(mode="json")
    etag_id = f"updates-item\0{item_response.generation}\0{item_type}\0{item_id}"
    return _etag_json_response(request, etag_id, payload)


UPDATES_ROUTES: Final[list[Route]] = [
    Route("/api/updates", api_updates),
    Route("/api/updates/item", api_updates_item),
]

__all__ = [
    "UPDATES_ROUTES",
    "api_updates",
    "api_updates_item",
]
