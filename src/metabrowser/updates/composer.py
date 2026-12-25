"""Concurrent multi-source activity composer for ``GET /api/updates`` and ``/api/updates/item``.

Runs core and lazily discovered plugin :class:`~metabrowser.updates.registry.UpdateSource`
instances concurrently inside :class:`asyncio.TaskGroup`, degrading individual source
failures into honest ``SourceCoverage(state="failed")`` entries while preserving clean
cancellation propagation, applying contributor enrichment and two-tier squash-merge
pairing, computing pre-kind ``counts_by_kind``, and slicing generation-pinned pages.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final

from metabrowser.git.process import GitError, GitTimeoutError, failure_detail
from metabrowser.objects.common import (
    Actor,
    ChangeTotals,
    ObjectHeader,
    Reference,
    format_utc_timestamp,
    parse_utc_timestamp,
)
from metabrowser.settings import UPDATES_DEFAULT_LIMIT, UPDATES_MAX_MEMBERS, UPDATES_SPAN_S
from metabrowser.updates.clump import (
    ComposedUpdates,
    compose_rows,
    slice_updates_page,
)
from metabrowser.updates.models import (
    CANONICAL_UPDATE_KINDS,
    WINDOW_SECONDS,
    EventRow,
    SourceCoverage,
    UpdateItemResponse,
    UpdateRow,
    UpdatesBucket,
    UpdatesResponse,
    UpdatesScope,
    UpdatesWindow,
)
from metabrowser.updates.registry import (
    UpdateChange,
    UpdateSource,
    UpdateSourceRequest,
    UpdateSourceResult,
)

log = logging.getLogger(__name__)
_KIND_TOKEN_RE: Final = re.compile(r"\A[a-z][a-z0-9]*(?:-[a-z0-9]+)*\Z")


class InvalidUpdatesParamError(ValueError):
    """Raised when a query filter parameter fails validation."""

    def __init__(self, param: str, message: str) -> None:
        super().__init__(message)
        self.param = param


@dataclass(frozen=True, slots=True)
class UpdatesComposeOutcome:
    """Full result of one composer run, including source tokens for cache keying."""

    response: UpdatesResponse
    source_tokens: tuple[str, ...]
    source_results: tuple[UpdateSourceResult, ...] = ()


def window_bounds(
    *,
    window: UpdatesWindow,
    now_s: int,
    bucket_start: int | None = None,
    bucket_end: int | None = None,
) -> tuple[int | None, int | None, UpdatesBucket | None]:
    """Compute ``(since_s, until_s, bucket_model)`` for a window or explicit bucket pair."""
    if bucket_start is not None or bucket_end is not None:
        if bucket_start is None or bucket_end is None or bucket_start >= bucket_end:
            raise InvalidUpdatesParamError(
                "bucket_start",
                "bucket_start and bucket_end must both be supplied with bucket_start < bucket_end",
            )
        bucket = UpdatesBucket(
            start=format_utc_timestamp(bucket_start),
            end=format_utc_timestamp(bucket_end),
        )
        return bucket_start, bucket_end, bucket
    duration = WINDOW_SECONDS[window]
    if duration is None:
        return None, None, None
    return max(0, now_s - duration), None, None


def _failure_reason(exc: Exception) -> str:
    """Map an exception from one source to a path-free typed coverage reason."""
    if isinstance(exc, GitTimeoutError):
        return "git_timeout"
    if isinstance(exc, GitError):
        return exc.code
    return "source_failed"


def _require_type[T](value: object, expected: type[T], label: str) -> T:
    if not isinstance(value, expected):
        raise TypeError(f"{label} must be {expected.__name__}")
    return value


def _require_int(value: object, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{label} must be int")
    return value


def _validate_source_result(raw_result: object) -> UpdateSourceResult:
    """Verify plugin-returned results/changes before composition so one bad source degrades alone."""
    result = _require_type(raw_result, UpdateSourceResult, "source.read result")
    _require_type(result.coverage, SourceCoverage, "UpdateSourceResult.coverage")
    _require_type(result.token, str, "UpdateSourceResult.token")
    _require_type(result.memoizable, bool, "UpdateSourceResult.memoizable")
    for raw_pair in result.supersedes_kinds:
        pair = _require_type(raw_pair, tuple, "supersedes_kinds entry")
        if len(pair) != 2:
            raise ValueError("supersedes_kinds entries must be (source_id, kind) tuples")
        _require_type(pair[0], str, "supersedes_kinds source_id")
        _require_type(pair[1], str, "supersedes_kinds kind")
    for raw_local_id, raw_enriched in result.actor_map.items():
        _require_type(raw_local_id, str, "actor_map key")
        _require_type(raw_enriched, Actor, "actor_map value")
    for raw_gh_id, raw_local_ids in result.actor_aliases.items():
        _require_type(raw_gh_id, str, "actor_aliases key")
        for raw_lid in raw_local_ids:
            _require_type(raw_lid, str, "actor_aliases value")
    for raw_change in result.changes:
        change = _require_type(raw_change, UpdateChange, "UpdateSourceResult.changes item")
        source_id = _require_type(change.source_id, str, "UpdateChange.source_id")
        if not source_id:
            raise ValueError("UpdateChange.source_id must be a non-empty string")
        _require_type(change.subject, Reference, "UpdateChange.subject")
        at = _require_int(change.at, "UpdateChange.at")
        parse_utc_timestamp(format_utc_timestamp(at))
        kind = _require_type(change.kind, str, "UpdateChange.kind")
        if not kind or len(kind) > 64 or _KIND_TOKEN_RE.fullmatch(kind) is None:
            raise ValueError(f"invalid UpdateChange.kind: {kind!r}")
        _require_type(change.title, str, "UpdateChange.title")
        href = _require_type(change.href, str, "UpdateChange.href")
        if not href:
            raise ValueError("UpdateChange.href must be non-empty str")
        if change.update_title is not None:
            _require_type(change.update_title, str, "UpdateChange.update_title")
        if change.update_href is not None:
            update_href = _require_type(change.update_href, str, "UpdateChange.update_href")
            if not update_href:
                raise ValueError("UpdateChange.update_href must be non-empty str or None")
        if change.actor is not None:
            _require_type(change.actor, Actor, "UpdateChange.actor")
        _require_int(change.gap_s, "UpdateChange.gap_s")
        if change.count_key is not None:
            _require_type(change.count_key, str, "UpdateChange.count_key")
        if change.member is not None:
            _require_type(change.member, Reference, "UpdateChange.member")
        if change.member_summary is not None:
            _require_type(change.member_summary, ObjectHeader, "UpdateChange.member_summary")
        detail = _require_type(change.detail, Mapping, "UpdateChange.detail")
        for key in detail:
            _require_type(key, str, "UpdateChange.detail key")
        if change.changes is not None:
            _require_type(change.changes, ChangeTotals, "UpdateChange.changes")
        _require_type(change.tie_key, str, "UpdateChange.tie_key")
    return result


async def _run_single_source(
    source: UpdateSource,
    query: UpdateSourceRequest,
) -> UpdateSourceResult:
    try:
        result = _validate_source_result(await source.read(query))
    except asyncio.CancelledError:
        raise
    except GitError as exc:
        log.warning("updates source %s git failed: %s", source.id, failure_detail(exc))
        return UpdateSourceResult(
            coverage=SourceCoverage(id=source.id, state="failed", reason=_failure_reason(exc)),
            token=f"failed:{_failure_reason(exc)}",
            memoizable=False,
        )
    except Exception as exc:
        log.warning("updates source %s failed: %s", source.id, type(exc).__name__)
        return UpdateSourceResult(
            coverage=SourceCoverage(id=source.id, state="failed", reason="source_failed"),
            token="failed:source_failed",
            memoizable=False,
        )
    if result.coverage.id in ("commits", "refs") and result.coverage.state == "failed":
        return replace(result, memoizable=False)
    return result


def _dedupe_sources(sources: Sequence[UpdateSource]) -> tuple[UpdateSource, ...]:
    ordered: dict[str, UpdateSource] = {}
    for source in sources:
        if source.id not in ordered:
            ordered[source.id] = source
    return tuple(ordered.values())


def _build_actor_lookup(
    results: Sequence[UpdateSourceResult],
) -> tuple[dict[str, Actor], dict[str, set[str]], dict[str, set[str]]]:
    """Merge per-source contributor maps into forward and bidirectional alias tables."""
    actor_map: dict[str, Actor] = {}
    gh_to_git: dict[str, set[str]] = {}
    git_to_gh: dict[str, set[str]] = {}

    for result in results:
        for local_id, enriched in result.actor_map.items():
            key = local_id.lower()
            actor_map[key] = enriched
            gh_keys: set[str] = set()
            if enriched.contributor_id and enriched.contributor_id.lower().startswith("gh:"):
                gh_keys.add(enriched.contributor_id.lower())
            if enriched.login:
                gh_keys.add(f"gh:{enriched.login.lower()}")
            for gh_key in gh_keys:
                gh_to_git.setdefault(gh_key, set()).add(key)
                git_to_gh.setdefault(key, set()).add(gh_key)

        for gh_id, local_ids in result.actor_aliases.items():
            gh_key = gh_id.lower()
            if not gh_key.startswith("gh:"):
                gh_key = f"gh:{gh_key}"
            for local_id in local_ids:
                local_key = local_id.lower()
                gh_to_git.setdefault(gh_key, set()).add(local_key)
                git_to_gh.setdefault(local_key, set()).add(gh_key)

    return actor_map, gh_to_git, git_to_gh


def _enrich_actor(actor: Actor | None, actor_map: Mapping[str, Actor]) -> Actor | None:
    if actor is None or not actor.contributor_id:
        return actor
    replacement = actor_map.get(actor.contributor_id.lower())
    return replacement if replacement is not None else actor


def _enrich_change(change: UpdateChange, actor_map: Mapping[str, Actor]) -> UpdateChange:
    if not actor_map:
        return change
    new_actor = _enrich_actor(change.actor, actor_map)
    new_summary: ObjectHeader | None = change.member_summary
    if new_summary is not None and new_summary.actor is not None:
        enriched_summary_actor = _enrich_actor(new_summary.actor, actor_map)
        if enriched_summary_actor is not new_summary.actor:
            new_summary = new_summary.model_copy(update={"actor": enriched_summary_actor})
    if new_actor is change.actor and new_summary is change.member_summary:
        return change
    return replace(change, actor=new_actor, member_summary=new_summary)


def _actor_matches_filter(
    actors: Sequence[Actor],
    *,
    actor_filter: str,
    gh_to_git: Mapping[str, set[str]],
    git_to_gh: Mapping[str, set[str]],
) -> bool:
    needle = actor_filter.strip().lower()
    if not needle:
        return True
    if needle.startswith("git:"):
        mapped_gh = git_to_gh.get(needle, set())
        for actor in actors:
            cid = (actor.contributor_id or "").lower()
            login_gh = f"gh:{actor.login.lower()}" if actor.login else ""
            if cid == needle or (cid and cid in mapped_gh) or (login_gh and login_gh in mapped_gh):
                return True
        return False

    target_login = needle.removeprefix("gh:")
    target_gh = f"gh:{target_login}"
    mapped_git = gh_to_git.get(target_gh, set())
    for actor in actors:
        cid = (actor.contributor_id or "").lower()
        login = (actor.login or "").lower()
        if cid == target_gh or login == target_login or (cid and cid in mapped_git):
            return True
    return False


def _compute_generation(
    *,
    is_repo: bool,
    scope: UpdatesScope,
    window: UpdatesWindow,
    bucket: UpdatesBucket | None,
    actor: str | None,
    selected_sources: Sequence[str],
    selected_kinds: Sequence[str],
    results: Sequence[UpdateSourceResult],
    rows: Sequence[EventRow | UpdateRow],
    counts_by_kind: Mapping[str, int] | None = None,
) -> str:
    digest = hashlib.sha256()
    digest.update(b"updates-v1")
    parts: list[str] = [
        "1" if is_repo else "0",
        scope.value,
        window.value,
        "" if bucket is None else f"{bucket.start}..{bucket.end}",
        (actor or "").strip().lower(),
        ",".join(sorted(selected_sources)),
        ",".join(sorted(selected_kinds)),
        ""
        if counts_by_kind is None
        else ",".join(f"{k}={v}" for k, v in sorted(counts_by_kind.items())),
    ]
    for result in results:
        parts.append(
            f"{result.coverage.id}:{result.coverage.state}:{result.token}:"
            f"{result.coverage.covers_since or ''}:{result.coverage.reason or ''}:"
            f"{'1' if result.truncated else '0'}"
        )
    # Intentionally omit UpdateRow.open from generation so a live burst closing across a
    # minute boundary refreshes HTTP ETag without causing spurious 409 updates_stale errors
    # during keyset pagination.
    for row in rows:
        if isinstance(row, UpdateRow):
            counts_sig = ",".join(f"{k}={v}" for k, v in sorted(row.counts.items()))
            parts.append(
                f"{row.type}:{row.id}:{row.updated_at}:{counts_sig}:"
                f"{len(row.members)}:{'1' if row.members_truncated else '0'}"
            )
        else:
            parts.append(f"{row.type}:{row.id}:{row.updated_at}")
    for part in parts:
        digest.update(b"\0")
        digest.update(part.encode("utf-8"))
    return digest.hexdigest()[:16]


async def _collect_composed(
    *,
    sources: Sequence[UpdateSource],
    query: UpdateSourceRequest,
    requested_sources: Iterable[str] | None,
    requested_kinds: Iterable[str] | None,
    span_s: int,
    max_members: int,
) -> tuple[
    tuple[UpdateSourceResult, ...],
    ComposedUpdates,
    dict[str, set[str]],
    dict[str, set[str]],
    frozenset[str],
    tuple[str, ...],
]:
    available = _dedupe_sources(sources)
    available_by_id = {source.id: source for source in available}

    allowed_kinds: set[str] = set(CANONICAL_UPDATE_KINDS)
    for source in available:
        allowed_kinds.update(source.kinds)

    selected_kinds_set: set[str] = set()
    if requested_kinds is not None:
        for token in requested_kinds:
            if token not in allowed_kinds:
                raise InvalidUpdatesParamError("kinds", f"unknown kind: {token}")
            selected_kinds_set.add(token)

    if requested_sources is not None:
        selected_list: list[UpdateSource] = []
        seen_ids: set[str] = set()
        for source_id in requested_sources:
            source = available_by_id.get(source_id)
            if source is None:
                raise InvalidUpdatesParamError("sources", f"unknown source: {source_id}")
            if source_id not in seen_ids:
                seen_ids.add(source_id)
                selected_list.append(source)
        selected_sources = tuple(selected_list)
    else:
        selected_sources = available

    tasks: list[asyncio.Task[UpdateSourceResult]] = []
    async with asyncio.TaskGroup() as tg:
        for source in selected_sources:
            tasks.append(tg.create_task(_run_single_source(source, query)))
    results = tuple(task.result() for task in tasks)

    suppressed_pairs: set[tuple[str, str]] = set()
    for result in results:
        if result.coverage.state == "ready":
            suppressed_pairs.update(result.supersedes_kinds)

    actor_map, gh_to_git, git_to_gh = _build_actor_lookup(results)
    all_changes: list[UpdateChange] = []
    for result in results:
        for change in result.changes:
            if (change.source_id, change.kind) in suppressed_pairs:
                continue
            all_changes.append(_enrich_change(change, actor_map))

    composed = compose_rows(
        all_changes,
        now_s=query.now_s,
        span_s=span_s,
        max_members=max_members,
        default_branch=query.default_branch,
    )
    selected_ids = tuple(source.id for source in selected_sources)
    return results, composed, gh_to_git, git_to_gh, frozenset(selected_kinds_set), selected_ids


async def compose_updates(
    *,
    sources: Sequence[UpdateSource],
    query: UpdateSourceRequest,
    is_repo: bool,
    bucket: UpdatesBucket | None = None,
    requested_sources: Iterable[str] | None = None,
    requested_kinds: Iterable[str] | None = None,
    actor: str | None = None,
    after: str | None = None,
    limit: int = UPDATES_DEFAULT_LIMIT,
    span_s: int = UPDATES_SPAN_S,
    max_members: int = UPDATES_MAX_MEMBERS,
) -> UpdatesComposeOutcome:
    """Compose one paginated ``GET /api/updates`` response across all active sources."""
    (
        results,
        composed,
        gh_to_git,
        git_to_gh,
        selected_kinds,
        selected_source_ids,
    ) = await _collect_composed(
        sources=sources,
        query=query,
        requested_sources=requested_sources,
        requested_kinds=requested_kinds,
        span_s=span_s,
        max_members=max_members,
    )

    # 1. Apply actor filter (if present).
    if actor:
        post_actor_rows = [
            row
            for row in composed.rows
            if _actor_matches_filter(
                composed.row_actors.get((row.type, row.id), ()),
                actor_filter=actor,
                gh_to_git=gh_to_git,
                git_to_gh=git_to_gh,
            )
        ]
    else:
        post_actor_rows = list(composed.rows)

    # 2. Compute counts_by_kind across window/scope/bucket/actor BEFORE kinds filtering.
    counts_raw: dict[str, int] = {}
    for row in post_actor_rows:
        for kind in composed.row_kinds.get((row.type, row.id), ()):
            counts_raw[kind] = counts_raw.get(kind, 0) + 1
    counts_by_kind = dict(sorted(counts_raw.items()))

    # 3. Apply kinds filter (if present).
    if selected_kinds:
        filtered_rows = [
            row
            for row in post_actor_rows
            if bool(composed.row_kinds.get((row.type, row.id), frozenset()) & selected_kinds)
        ]
    else:
        filtered_rows = post_actor_rows

    # 4. Compute deterministic generation and slice page by keyset cursor.
    generation = _compute_generation(
        is_repo=is_repo,
        scope=query.scope,
        window=query.window,
        bucket=bucket,
        actor=actor,
        selected_sources=selected_source_ids,
        selected_kinds=tuple(sorted(selected_kinds)),
        results=results,
        rows=filtered_rows,
        counts_by_kind=counts_by_kind,
    )
    page_rows, next_after = slice_updates_page(
        filtered_rows,
        generation,
        after=after,
        limit=limit,
    )

    complete = all(result.coverage.state in ("ready", "unsupported") for result in results)
    truncated = any(result.truncated for result in results)
    response = UpdatesResponse(
        rows=page_rows,
        next_after=next_after,
        complete=complete,
        truncated=truncated,
        generation=generation,
        is_repo=is_repo,
        window=query.window,
        scope=query.scope,
        sources=tuple(result.coverage for result in results),
        counts_by_kind=counts_by_kind,
        bucket=bucket,
    )
    source_tokens = tuple(f"{r.coverage.id}={r.coverage.state}:{r.token}" for r in results)
    return UpdatesComposeOutcome(
        response=response,
        source_tokens=source_tokens,
        source_results=results,
    )


async def resolve_update_item(
    *,
    sources: Sequence[UpdateSource],
    query: UpdateSourceRequest,
    is_repo: bool,
    item_type: str,
    item_id: str,
    bucket: UpdatesBucket | None = None,
    requested_sources: Iterable[str] | None = None,
    span_s: int = UPDATES_SPAN_S,
    max_members: int = UPDATES_MAX_MEMBERS,
) -> UpdateItemResponse | None:
    """Resolve one ``EventRow`` or ``UpdateRow`` (plus member summaries) for ``/api/updates/item``."""
    (
        results,
        composed,
        _gh_to_git,
        _git_to_gh,
        _kinds,
        selected_source_ids,
    ) = await _collect_composed(
        sources=sources,
        query=query,
        requested_sources=requested_sources,
        requested_kinds=None,
        span_s=span_s,
        max_members=max_members,
    )

    target_row: EventRow | UpdateRow | None = None
    for row in composed.rows:
        if row.type == item_type and row.id == item_id:
            target_row = row
            break
    if target_row is None:
        return None

    generation = _compute_generation(
        is_repo=is_repo,
        scope=query.scope,
        window=query.window,
        bucket=bucket,
        actor=None,
        selected_sources=selected_source_ids,
        selected_kinds=(),
        results=results,
        rows=composed.rows,
    )
    summaries = (
        composed.member_summaries.get(target_row.id, ()) if target_row.type == "update" else ()
    )
    return UpdateItemResponse(
        is_repo=is_repo,
        generation=generation,
        item=target_row,
        member_summaries=summaries,
    )


__all__ = [
    "InvalidUpdatesParamError",
    "UpdatesComposeOutcome",
    "compose_updates",
    "resolve_update_item",
    "window_bounds",
]
