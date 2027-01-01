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
import hashlib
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
from metabrowser.git.route_memo import GIT_ANSWERS, keep_answer, kept_answer
from metabrowser.git.routes import session_git_location
from metabrowser.git.wire import GitRepoInfo
from metabrowser.http_caching import build_scoped_etag, etag_headers, matches_if_none_match
from metabrowser.objects.common import parse_utc_timestamp
from metabrowser.settings import (
    UPDATES_DEFAULT_LIMIT,
    UPDATES_MAX_LIMIT,
    UPDATES_SPAN_S,
)
from metabrowser.source import as_git_revision_subject, get_source_session
from metabrowser.updates.clump import (
    InvalidUpdatesCursorError,
    StaleUpdatesCursorError,
    decode_updates_cursor,
)
from metabrowser.updates.composer import (
    InvalidUpdatesParamError,
    UpdatesComposeOutcome,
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
    source_cache_token,
)
from metabrowser.updates.sources import core_update_sources, resolve_default_branch
from metabrowser.updates.subsumption import BRANCH_CREATE_PAIR_WINDOW_S

log = logging.getLogger(__name__)

_MAX_NOW_EPOCH: Final[int] = 253_402_300_799
_MAX_ACTOR_LEN: Final[int] = 128
_MAX_ITEM_ID_LEN: Final[int] = 512
# Half-width (seconds) used when narrowing unbounded ``/api/updates/item?type=event``
# queries around non-commit events so R1-R6 associated events and same-day stack clusters
# stay within the read window.
_ITEM_EVENT_CONTEXT_WINDOW_S: Final[int] = 86_400
_TOKEN_RE: Final = re.compile(r"\A[a-z][a-z0-9]*(?:-[a-z0-9]+)*\Z")
_ITEM_ID_TS_RE: Final = re.compile(
    r"@([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z)(?:~[1-9][0-9]*)?\Z"
)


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


def _is_ascii_int(value: str) -> bool:
    if not value or not value.isascii():
        return False
    return value.isdigit() or (value.startswith("-") and len(value) > 1 and value[1:].isdigit())


def _parse_now(request: Request) -> int | None | JSONResponse:
    raw = request.query_params.get("now")
    if raw is None or raw == "":
        return None
    stripped = raw.strip()
    if not _is_ascii_int(stripped):
        return _invalid_param("now", "now must be an integer Unix timestamp in seconds")
    try:
        parsed = int(stripped)
    except ValueError:
        return _invalid_param("now", "now must be an integer Unix timestamp in seconds")
    if parsed < 0 or parsed > _MAX_NOW_EPOCH:
        return _invalid_param("now", "now is outside the supported UTC timestamp range")
    return parsed


def _parse_timestamp_param(raw: str, param: str) -> int | JSONResponse:
    stripped = raw.strip()
    if not stripped:
        return _invalid_param(param, f"{param} must be a Unix timestamp or UTC ISO-8601 string")
    if _is_ascii_int(stripped):
        try:
            parsed = int(stripped)
        except ValueError:
            return _invalid_param(
                param, f"{param} must be Unix seconds or UTC ISO-8601 YYYY-MM-DDTHH:MM:SSZ"
            )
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
    stripped = raw.strip()
    if not _is_ascii_int(stripped):
        return UPDATES_DEFAULT_LIMIT
    try:
        value = int(stripped)
    except ValueError:
        return UPDATES_DEFAULT_LIMIT
    return max(1, min(value, UPDATES_MAX_LIMIT))


def _extract_item_timestamp(item_id: str) -> int | None:
    """Extract the trailing UTC-second epoch from an event/update item ID, if present."""
    match = _ITEM_ID_TS_RE.search(item_id)
    if match is None:
        return None
    try:
        dt = parse_utc_timestamp(match.group(1))
    except ValueError:
        return None
    epoch = int(dt.timestamp())
    if epoch < 0 or epoch > _MAX_NOW_EPOCH:
        return None
    return epoch


def _resolve_now_and_clock(
    *,
    window: UpdatesWindow,
    explicit_now: int | None,
    has_bucket: bool,
    bucket_end: int | None = None,
) -> tuple[int, str]:
    if explicit_now is not None:
        return explicit_now, f"now:{explicit_now}"
    # Quantize to the inclusive last second of the current UTC minute so same-minute
    # commits/events stay included without crossing into the next UTC hour span at :59:xx.
    now_s = min(_MAX_NOW_EPOCH, ((int(time.time()) // 60) + 1) * 60 - 1)
    minute_bucket = now_s // 60
    if has_bucket:
        live_span_start = (now_s // UPDATES_SPAN_S) * UPDATES_SPAN_S
        if bucket_end is None or bucket_end > live_span_start:
            return now_s, f"bucket:{minute_bucket}"
        return now_s, "bucket"
    if window is UpdatesWindow.all:
        return now_s, f"all:{minute_bucket}"
    return now_s, f"min:{minute_bucket}"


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

        try:
            collected.extend(await update_sources_for(request.app))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("provider update source discovery failed: %s", type(exc).__name__)
    return tuple(collected)


async def _collect_extra_tokens(
    extra_sources: tuple[UpdateSource, ...], query: UpdateSourceRequest
) -> tuple[tuple[str, str], ...] | None:
    """Read lightweight cache tokens for every extra source, or ``None`` if any declines."""
    if not extra_sources:
        return ()
    try:
        raw_tokens = await asyncio.gather(
            *(source_cache_token(source, query) for source in extra_sources)
        )
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        log.warning("update source cache_token failed: %s", type(exc).__name__)
        return None
    pairs: list[tuple[str, str]] = []
    for source, token in zip(extra_sources, raw_tokens, strict=True):
        if token is None:
            return None
        pairs.append((source.id, token))
    return tuple(pairs)


def _etag_json_response(
    request: Request, scope_prefix: str, payload: dict[str, object]
) -> Response:
    """Serialize *payload* once and derive a strong scoped ETag from the exact response bytes."""
    body = bytes(JSONResponse(payload).body)
    body_digest = hashlib.sha256(body).hexdigest()
    headers = etag_headers(build_scoped_etag(f"{scope_prefix}\0{body_digest}"))
    if matches_if_none_match(request, headers["ETag"]):
        return Response(status_code=304, headers=headers)
    return Response(body, media_type="application/json", headers=headers)


def _encode_following_pages(outcome: UpdatesComposeOutcome, limit: int) -> list[tuple[str, bytes]]:
    """Keep one bounded batch of continuations in the existing Git answer memo.

    Leave room for other routes even at limit=1 and charge the whole batch to
    one entry's byte budget. A default commit span fits in this many pages.
    """
    pages: list[tuple[str, bytes]] = []
    remaining_bytes = GIT_ANSWERS.max_entry_bytes
    for after, response in outcome.following_pages(limit):
        body = bytes(JSONResponse(response.to_wire()).body)
        if len(body) > remaining_bytes:
            break
        pages.append((after, body))
        remaining_bytes -= len(body)
        if len(pages) >= GIT_ANSWERS.max_entries // 2:
            break
    return pages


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
    grouped = _parse_bool(request, "grouped", default=True)
    if isinstance(grouped, JSONResponse):
        return grouped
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
        bucket_end=bucket_end,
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
                grouped=grouped,
                after=after,
                limit=limit,
            )
        except InvalidUpdatesParamError as exc:
            return _invalid_param(exc.param, str(exc))
        except InvalidUpdatesCursorError:
            return _invalid_param("after", "invalid cursor")
        except StaleUpdatesCursorError:
            return JSONResponse(
                {"error": "updates changed; refresh required", "code": "updates_stale"},
                status_code=409,
            )
        payload = outcome.response.to_wire()
        return _etag_json_response(request, "updates\0plain", payload)

    extra_sources = await _gather_extra_sources(request, is_repo=True)
    # Memoize under ref_state (+ each extra source's read-only cache_token when all supply one).
    bucket_key = "" if bucket_model is None else f"{bucket_model.start}..{bucket_model.end}"
    token_query = UpdateSourceRequest(
        location=location,
        repo_context=context,
        window=window,
        scope=scope,
        since_s=since_s,
        until_s=until_s,
        now_s=now_s,
        default_branch=None,
        served_ref=served_ref,
        sync=sync,
        ref_state=state,
    )
    probed_extra_sources = (
        tuple(source for source in extra_sources if source.id in requested_sources)
        if requested_sources is not None
        else extra_sources
    )
    extra_tokens: tuple[tuple[str, str], ...] | None = (
        await _collect_extra_tokens(probed_extra_sources, token_query)
        if state is not None
        else None
    )
    memo_key: tuple[str, ...] | None = None
    memo_scope: tuple[str, ...] = ()
    if state is not None and extra_tokens is not None:
        memo_scope = (
            "updates",
            location.identity,
            scope.value,
            window.value,
            bucket_key,
            (actor or "").lower(),
            ",".join(sorted(kinds or ())),
            ",".join(requested_sources or ()),
            "1" if grouped else "0",
            "1" if sync else "0",
            str(limit),
            served_ref or "",
            state,
            *(f"{src_id}={tok}" for src_id, tok in extra_tokens),
        )
        memo_key = (*memo_scope, clock_key, after or "")
        kept = kept_answer(request, memo_key)
        if kept is not None:
            return kept

    default_branch, default_tip = await resolve_default_branch(location, served_ref=served_ref)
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
        default_branch_tip=default_tip,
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
            grouped=grouped,
            after=after,
            limit=limit,
        )
    except InvalidUpdatesParamError as exc:
        return _invalid_param(exc.param, str(exc))
    except InvalidUpdatesCursorError:
        return _invalid_param("after", "invalid cursor")
    except StaleUpdatesCursorError:
        return JSONResponse(
            {"error": "updates changed; refresh required", "code": "updates_stale"},
            status_code=409,
        )

    payload = outcome.response.to_wire()
    # Keep answers when every source opts into memoization and neither Git refs nor
    # extra-source state moved mid-compose. Stamped provider failures (such as an offline
    # GitHub refresh stamp whose cache_token hashes repo_ops and unwritten stamps) stay
    # memoizable, while transient source exceptions and interrupted queries opt out.
    can_keep = memo_key is not None and all(result.memoizable for result in outcome.source_results)
    following = (
        await asyncio.to_thread(_encode_following_pages, outcome, limit)
        if can_keep and outcome.remaining_rows
        else ()
    )
    memoizable = can_keep and await ref_state(location) == state
    if memoizable and probed_extra_sources:
        after_tokens = await _collect_extra_tokens(probed_extra_sources, token_query)
        memoizable = after_tokens == extra_tokens
    if memoizable:
        # The browser pins the initial response's clock explicitly on every continuation.
        for cursor, body in following:
            GIT_ANSWERS.put((*memo_scope, f"now:{now_s}", cursor), body)
        return keep_answer(request, memo_key, payload)

    return _etag_json_response(request, f"updates\0{location.identity}", payload)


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
    grouped = _parse_bool(request, "grouped", default=True)
    if isinstance(grouped, JSONResponse):
        return grouped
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
        bucket_end=bucket_end,
    )
    since_s, until_s, bucket_model = window_bounds(
        window=window,
        now_s=now_s,
        bucket_start=bucket_start,
        bucket_end=bucket_end,
    )
    # Narrow default unbounded item lookups using the UTC timestamp embedded in item_id so
    # older valid items past UPDATES_COMMITS_CAP still resolve without a full all-branch walk.
    if not request.query_params.get("window") and bucket_start is None:
        item_ts = _extract_item_timestamp(item_id)
        if item_ts is not None:
            if item_type == "update":
                span_bucket = (item_ts // UPDATES_SPAN_S) * UPDATES_SPAN_S
                since_s = span_bucket
                until_s = min(_MAX_NOW_EPOCH + 1, span_bucket + UPDATES_SPAN_S)
            elif item_id.startswith("release/"):
                since_s = None
                until_s = min(_MAX_NOW_EPOCH + 1, item_ts + 1)
            elif item_id.startswith("pull-stack/"):
                since_s = max(
                    0, item_ts - (BRANCH_CREATE_PAIR_WINDOW_S + _ITEM_EVENT_CONTEXT_WINDOW_S)
                )
                until_s = min(_MAX_NOW_EPOCH + 1, item_ts + _ITEM_EVENT_CONTEXT_WINDOW_S + 1)
            else:
                since_s = max(0, item_ts - _ITEM_EVENT_CONTEXT_WINDOW_S)
                until_s = min(_MAX_NOW_EPOCH + 1, item_ts + _ITEM_EVENT_CONTEXT_WINDOW_S + 1)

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
                grouped=grouped,
                bucket=bucket_model,
                requested_sources=requested_sources,
            )
        except InvalidUpdatesParamError as exc:
            return _invalid_param(exc.param, str(exc))
    else:
        extra_sources = await _gather_extra_sources(request, is_repo=True)
        default_branch, default_tip = await resolve_default_branch(location, served_ref=served_ref)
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
            default_branch_tip=default_tip,
        )
        try:
            item_response = await resolve_update_item(
                sources=(*core_update_sources(), *extra_sources),
                query=query,
                is_repo=True,
                item_type=item_type,
                item_id=item_id,
                grouped=grouped,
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
    scope_prefix = f"updates-item\0{location.identity if is_repo else 'plain'}"
    return _etag_json_response(request, scope_prefix, payload)


UPDATES_ROUTES: Final[list[Route]] = [
    Route("/api/updates", api_updates),
    Route("/api/updates/item", api_updates_item),
]

__all__ = [
    "UPDATES_ROUTES",
    "api_updates",
    "api_updates_item",
]
