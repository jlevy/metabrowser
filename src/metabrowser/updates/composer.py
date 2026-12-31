"""Concurrent multi-source activity composer for ``GET /api/updates`` and ``/api/updates/item``.

Runs core and lazily discovered plugin :class:`~metabrowser.updates.registry.UpdateSource`
instances concurrently inside :class:`asyncio.TaskGroup`, degrading individual source
failures into honest ``SourceCoverage(state="failed")`` entries while preserving clean
cancellation propagation, applying contributor enrichment and deterministic R1–R6
subsumption, computing both ``counts_by_kind`` and ``raw_counts_by_kind``, and slicing
generation-pinned ``v2`` pages with multi-span Git continuation past ``UPDATES_COMMITS_CAP``.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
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
from metabrowser.settings import (
    UPDATES_DEFAULT_LIMIT,
    UPDATES_INLINE_ASSOCIATED_MAX,
    UPDATES_MAX_MEMBERS,
    UPDATES_SPAN_S,
)
from metabrowser.updates.clump import (
    SQUASH_PAIR_WINDOW_S,
    ComposedUpdates,
    compose_rows,
    decode_updates_cursor,
    encode_span_boundary_cursor,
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
    PullContext,
    UpdateChange,
    UpdateSource,
    UpdateSourceRequest,
    UpdateSourceResult,
)
from metabrowser.updates.verbs import kind_tier

log = logging.getLogger(__name__)
_KIND_TOKEN_RE: Final = re.compile(r"\A[a-z][a-z0-9]*(?:-[a-z0-9]+)*\Z")

# Maximum consecutive empty continuation spans skipped inside one request when a strict
# actor/kind filter yields zero rows in the current truncated commits span.
_MAX_EMPTY_SPAN_HOPS: Final[int] = 4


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
    remaining_rows: tuple[EventRow | UpdateRow, ...] = ()
    current_span_before_s: int | None = None
    next_span_before_s: int | None = None

    def following_pages(self, limit: int) -> Iterator[tuple[str, UpdatesResponse]]:
        """Slice already composed rows without reading any more history."""
        after = self.response.next_after
        for start in range(0, len(self.remaining_rows), limit):
            assert after is not None
            # One lookahead row distinguishes an intra-span cursor from a boundary.
            rows, next_after = slice_updates_page(
                self.remaining_rows[start : start + limit + 1],
                self.response.generation,
                limit=limit,
                current_span_before_s=self.current_span_before_s,
                next_span_before_s=self.next_span_before_s,
            )
            yield after, self.response.model_copy(update={"rows": rows, "next_after": next_after})
            after = next_after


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
    if result.oldest_kept_ts is not None:
        _require_int(result.oldest_kept_ts, "UpdateSourceResult.oldest_kept_ts")
    for raw_ctx in result.pull_contexts:
        ctx = _require_type(raw_ctx, PullContext, "UpdateSourceResult.pull_contexts item")
        _require_int(ctx.number, "PullContext.number")
        _require_type(ctx.title, str, "PullContext.title")
        _require_type(ctx.head_ref, str, "PullContext.head_ref")
        _require_int(ctx.created_at, "PullContext.created_at")
        if ctx.ended_at is not None:
            _require_int(ctx.ended_at, "PullContext.ended_at")
        if ctx.head_oid is not None:
            _require_type(ctx.head_oid, str, "PullContext.head_oid")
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
        result = await asyncio.to_thread(_validate_source_result, await source.read(query))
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


def _compute_slice_bounds(
    results: Sequence[UpdateSourceResult],
    *,
    current_span_before_s: int | None,
    span_s: int,
) -> tuple[int | None, int | None, bool]:
    """Compute ``(slice_floor_s, next_span_before_s, commits_truncated)`` for multi-span paging."""
    commits_result = next((r for r in results if r.coverage.id == "commits"), None)
    if (
        commits_result is None
        or not commits_result.truncated
        or commits_result.oldest_kept_ts is None
    ):
        return None, None, False

    oldest_ts = commits_result.oldest_kept_ts
    in_span_ts = [
        c.at
        for c in commits_result.changes
        if current_span_before_s is None or c.at < current_span_before_s
    ]
    newest_ts = max(in_span_ts) if in_span_ts else oldest_ts
    # Reserve at least SQUASH_PAIR_WINDOW_S below slice_floor_s so a merged PR near the
    # lower span boundary still sees its merge/squash commit inside the same span.
    safe_floor = oldest_ts + SQUASH_PAIR_WINDOW_S + 1
    aligned_safe = ((safe_floor + span_s - 1) // span_s) * span_s
    if any(ts >= aligned_safe for ts in in_span_ts) and (
        current_span_before_s is None or aligned_safe < current_span_before_s
    ):
        return aligned_safe, aligned_safe, True

    if any(ts >= safe_floor for ts in in_span_ts) and (
        current_span_before_s is None or safe_floor < current_span_before_s
    ):
        return safe_floor, safe_floor, True

    oldest_span_end = ((oldest_ts // span_s) + 1) * span_s

    if any(ts >= oldest_span_end for ts in in_span_ts) and (
        current_span_before_s is None or oldest_span_end < current_span_before_s
    ):
        return oldest_span_end, oldest_span_end, True

    if oldest_ts < newest_ts and (
        current_span_before_s is None or (oldest_ts + 1) < current_span_before_s
    ):
        return oldest_ts + 1, oldest_ts + 1, True

    next_before = oldest_ts if oldest_ts > 0 else None
    return oldest_ts, next_before, True


def _row_in_slice(
    row: EventRow | UpdateRow,
    *,
    floor_s: int | None,
    ceil_s: int | None,
) -> bool:
    if floor_s is None and ceil_s is None:
        return True
    ts = int(parse_utc_timestamp(row.updated_at).timestamp())
    if ceil_s is not None and ts >= ceil_s:
        return False
    return not (floor_s is not None and ts < floor_s)


def _count_rows_by_kind(
    rows: Sequence[EventRow | UpdateRow],
    row_kinds: Mapping[tuple[str, str], frozenset[str]],
) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        for kind in row_kinds.get((row.type, row.id), ()):
            counts[kind] = counts.get(kind, 0) + 1
    return dict(sorted(counts.items()))


def _compute_generation(
    *,
    is_repo: bool,
    scope: UpdatesScope,
    window: UpdatesWindow,
    bucket: UpdatesBucket | None,
    actor: str | None,
    grouped: bool,
    selected_sources: Sequence[str],
    selected_kinds: Sequence[str],
    results: Sequence[UpdateSourceResult],
    rows: Sequence[EventRow | UpdateRow],
    counts_by_kind: Mapping[str, int] | None = None,
    multi_span: bool = False,
    since_s: int | None = None,
) -> str:
    digest = hashlib.sha256()
    digest.update(b"updates-v2")
    parts: list[str] = [
        "1" if is_repo else "0",
        scope.value,
        window.value,
        "" if bucket is None else f"{bucket.start}..{bucket.end}",
        (actor or "").strip().lower(),
        "1" if grouped else "0",
        ",".join(sorted(selected_sources)),
        ",".join(sorted(selected_kinds)),
    ]
    if multi_span:
        # Multi-span continuation pins query bounds and source state tokens so moving
        # from span 1 to span 2+ keeps generation stable while any new commit, moved ref,
        # catalog refresh, or un-anchored window shift invalidates with 409 updates_stale.
        parts.append("ms:1")
        parts.append("" if since_s is None else str(since_s))
        for result in results:
            if result.coverage.id == "commits":
                # Omit truncation-dependent coverage.reason (e.g. None -> "shallow" on the
                # final span of a shallow clone) so multi-span generation stays invariant.
                parts.append(f"{result.coverage.id}:{result.coverage.state}:{result.token}")
            else:
                parts.append(
                    f"{result.coverage.id}:{result.coverage.state}:{result.token}:"
                    f"{result.coverage.covers_since or ''}:{result.coverage.reason or ''}:"
                    f"{'1' if result.truncated else '0'}"
                )
    else:
        parts.append("ms:0")
        parts.append(
            ""
            if counts_by_kind is None
            else ",".join(f"{k}={v}" for k, v in sorted(counts_by_kind.items()))
        )
        for result in results:
            parts.append(
                f"{result.coverage.id}:{result.coverage.state}:{result.token}:"
                f"{result.coverage.covers_since or ''}:{result.coverage.reason or ''}:"
                f"{'1' if result.truncated else '0'}"
            )
        # Intentionally omit UpdateRow.open from generation so a live burst closing across
        # a minute boundary refreshes HTTP ETag without causing spurious 409 updates_stale
        # errors during keyset pagination.
        for row in rows:
            if isinstance(row, UpdateRow):
                counts_sig = ",".join(f"{k}={v}" for k, v in sorted(row.counts.items()))
                parts.append(
                    f"{row.type}:{row.id}:{row.updated_at}:{counts_sig}:"
                    f"{len(row.members)}:{'1' if row.members_truncated else '0'}"
                )
            else:
                parts.append(f"{row.type}:{row.id}:{row.updated_at}:{row.associated_count}")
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
    max_inline_associated: int = UPDATES_INLINE_ASSOCIATED_MAX,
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
    all_pull_contexts: list[PullContext] = []
    for result in results:
        all_pull_contexts.extend(result.pull_contexts)
        for change in result.changes:
            if (change.source_id, change.kind) in suppressed_pairs:
                continue
            all_changes.append(_enrich_change(change, actor_map))

    # Validation and the pure matching passes can visit thousands of cached events.
    # Keep the server loop available to unrelated requests during composition.
    composed = await asyncio.to_thread(
        compose_rows,
        all_changes,
        now_s=query.now_s,
        span_s=span_s,
        max_members=max_members,
        max_inline_associated=max_inline_associated,
        default_branch=query.default_branch,
        pull_contexts=all_pull_contexts,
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
    grouped: bool = True,
    after: str | None = None,
    limit: int = UPDATES_DEFAULT_LIMIT,
    span_s: int = UPDATES_SPAN_S,
    max_members: int = UPDATES_MAX_MEMBERS,
    max_inline_associated: int = UPDATES_INLINE_ASSOCIATED_MAX,
) -> UpdatesComposeOutcome:
    """Compose one paginated ``GET /api/updates`` response across all active sources."""
    decoded_cursor = decode_updates_cursor(after) if after is not None else None
    active_span_before_s: int | None = (
        decoded_cursor.span_before_s if decoded_cursor is not None else query.commits_until_s
    )
    active_after = after

    results: tuple[UpdateSourceResult, ...] = ()
    page_rows: tuple[EventRow | UpdateRow, ...] = ()
    filtered_rows: list[EventRow | UpdateRow] = []
    next_span_before_s: int | None = None
    next_after: str | None = None
    generation = ""
    counts_by_kind: dict[str, int] = {}
    raw_counts_by_kind: dict[str, int] = {}
    effective_grouped = grouped

    for _hop in range(_MAX_EMPTY_SPAN_HOPS + 1):
        # On continuation spans, read commits with a +SQUASH_PAIR_WINDOW_S + 1 upper overlap
        # so PRs just below active_span_before_s still pair with slightly clock-skewed merge
        # commits while _row_in_slice keeps emitted rows strictly disjoint (< active_span_before_s).
        if active_span_before_s is not None:
            padded_until = active_span_before_s + SQUASH_PAIR_WINDOW_S + 1
            if query.until_s is not None:
                padded_until = min(query.until_s, padded_until)
            span_query = replace(query, commits_until_s=padded_until)
        else:
            span_query = (
                replace(query, commits_until_s=None) if query.commits_until_s is not None else query
            )
        (
            results,
            composed,
            gh_to_git,
            git_to_gh,
            selected_kinds,
            selected_source_ids,
        ) = await _collect_composed(
            sources=sources,
            query=span_query,
            requested_sources=requested_sources,
            requested_kinds=requested_kinds,
            span_s=span_s,
            max_members=max_members,
            max_inline_associated=max_inline_associated,
        )
        if active_span_before_s is not None:
            commits_res = next((r for r in results if r.coverage.id == "commits"), None)
            if (
                commits_res is not None
                and commits_res.truncated
                and not any(c.at < active_span_before_s for c in commits_res.changes)
            ):
                # Dense commits inside the overlap margin alone saturated commits_cap;
                # retry strictly below active_span_before_s to guarantee forward progress.
                span_query = replace(query, commits_until_s=active_span_before_s)
                (
                    results,
                    composed,
                    gh_to_git,
                    git_to_gh,
                    selected_kinds,
                    selected_source_ids,
                ) = await _collect_composed(
                    sources=sources,
                    query=span_query,
                    requested_sources=requested_sources,
                    requested_kinds=requested_kinds,
                    span_s=span_s,
                    max_members=max_members,
                    max_inline_associated=max_inline_associated,
                )

        slice_floor_s, next_span_before_s, commits_truncated = _compute_slice_bounds(
            results,
            current_span_before_s=active_span_before_s,
            span_s=span_s,
        )
        multi_span = commits_truncated or (active_span_before_s is not None)

        # Lift subsumption when grouped=0 OR when kinds explicitly selects only lower-level
        # kinds (Tier 2 or Tier 3), exposing matching events with detail.parent_event links.
        lower_level_only = bool(selected_kinds) and all(kind_tier(k) >= 2 for k in selected_kinds)
        effective_grouped = grouped and not lower_level_only

        # 1. Restrict to this span slice and apply actor filter on both grouped & raw streams.
        grouped_slice = [
            row
            for row in composed.rows
            if _row_in_slice(row, floor_s=slice_floor_s, ceil_s=active_span_before_s)
        ]
        raw_slice = [
            row
            for row in composed.raw_rows
            if _row_in_slice(row, floor_s=slice_floor_s, ceil_s=active_span_before_s)
        ]
        if actor:
            post_actor_grouped = [
                row
                for row in grouped_slice
                if _actor_matches_filter(
                    composed.row_actors.get((row.type, row.id), ()),
                    actor_filter=actor,
                    gh_to_git=gh_to_git,
                    git_to_gh=git_to_gh,
                )
            ]
            post_actor_raw = [
                row
                for row in raw_slice
                if _actor_matches_filter(
                    composed.raw_row_actors.get((row.type, row.id), ()),
                    actor_filter=actor,
                    gh_to_git=gh_to_git,
                    git_to_gh=git_to_gh,
                )
            ]
        else:
            post_actor_grouped = grouped_slice
            post_actor_raw = raw_slice

        # 2. Compute pre-kind counts_by_kind and raw_counts_by_kind.
        grouped_counts = _count_rows_by_kind(post_actor_grouped, composed.row_kinds)
        raw_counts_by_kind = _count_rows_by_kind(post_actor_raw, composed.raw_row_kinds)
        counts_by_kind = grouped_counts if grouped else raw_counts_by_kind

        # 3. Choose stream and apply kinds filter (if present).
        if effective_grouped:
            stream_rows = post_actor_grouped
            stream_kinds = composed.row_kinds
        else:
            stream_rows = post_actor_raw
            stream_kinds = composed.raw_row_kinds

        if selected_kinds:
            filtered_rows = [
                row
                for row in stream_rows
                if bool(stream_kinds.get((row.type, row.id), frozenset()) & selected_kinds)
            ]
        else:
            filtered_rows = stream_rows

        # 4. Compute deterministic generation and slice page by v2 keyset cursor.
        generation = _compute_generation(
            is_repo=is_repo,
            scope=query.scope,
            window=query.window,
            bucket=bucket,
            actor=actor,
            grouped=effective_grouped,
            selected_sources=selected_source_ids,
            selected_kinds=tuple(sorted(selected_kinds)),
            results=results,
            rows=filtered_rows,
            counts_by_kind=counts_by_kind,
            multi_span=multi_span,
            since_s=query.since_s,
        )
        page_rows, next_after = slice_updates_page(
            filtered_rows,
            generation,
            after=active_after,
            limit=limit,
            current_span_before_s=active_span_before_s,
            next_span_before_s=next_span_before_s,
        )

        # If strict filtering left this span empty while older commit spans exist, advance
        # up to _MAX_EMPTY_SPAN_HOPS so the reader still receives matching rows; if all hops
        # are empty while older spans still remain, emit a span-boundary continuation cursor
        # instead of silently truncating history.
        if page_rows or next_span_before_s is None:
            break
        if _hop == _MAX_EMPTY_SPAN_HOPS:
            next_after = encode_span_boundary_cursor(generation, next_span_before_s)
            break
        active_span_before_s = next_span_before_s
        active_after = None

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
        grouped=effective_grouped,
        anchored_now=query.now_s,
        sources=tuple(result.coverage for result in results),
        counts_by_kind=counts_by_kind,
        raw_counts_by_kind=raw_counts_by_kind,
        bucket=bucket,
    )
    source_tokens = tuple(f"{r.coverage.id}={r.coverage.state}:{r.token}" for r in results)
    return UpdatesComposeOutcome(
        response=response,
        source_tokens=source_tokens,
        source_results=results,
        remaining_rows=(
            tuple(filtered_rows[filtered_rows.index(page_rows[-1]) + 1 :])
            if page_rows and next_after
            else ()
        ),
        current_span_before_s=active_span_before_s,
        next_span_before_s=next_span_before_s,
    )


async def resolve_update_item(
    *,
    sources: Sequence[UpdateSource],
    query: UpdateSourceRequest,
    is_repo: bool,
    item_type: str,
    item_id: str,
    grouped: bool = True,
    bucket: UpdatesBucket | None = None,
    requested_sources: Iterable[str] | None = None,
    span_s: int = UPDATES_SPAN_S,
    max_members: int = UPDATES_MAX_MEMBERS,
    max_inline_associated: int = UPDATES_INLINE_ASSOCIATED_MAX,
) -> UpdateItemResponse | None:
    """Resolve one ``EventRow`` (with full ``associated_events``) or ``UpdateRow`` (with ``member_summaries``)."""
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
        max_inline_associated=max_inline_associated,
    )

    search_rows = composed.rows if grouped else composed.raw_rows
    summaries_map = composed.member_summaries if grouped else composed.raw_member_summaries
    target_row: EventRow | UpdateRow | None = None
    matched_grouped = grouped
    for row in search_rows:
        if row.type == item_type and row.id == item_id:
            target_row = row
            break
    if target_row is None and grouped:
        # Also resolve subsumed/lower-level event IDs surfaced via lower-level kind filters.
        for row in composed.raw_rows:
            if row.type == item_type and row.id == item_id:
                target_row = row
                summaries_map = composed.raw_member_summaries
                matched_grouped = False
                break
    if target_row is None:
        return None

    generation = _compute_generation(
        is_repo=is_repo,
        scope=query.scope,
        window=query.window,
        bucket=bucket,
        actor=None,
        grouped=matched_grouped,
        selected_sources=selected_source_ids,
        selected_kinds=(),
        results=results,
        rows=composed.rows if matched_grouped else composed.raw_rows,
    )
    summaries = summaries_map.get(target_row.id, ()) if target_row.type == "update" else ()
    associated = (
        composed.associated_events.get(target_row.id, ())
        if (target_row.type == "event" and matched_grouped)
        else ()
    )
    return UpdateItemResponse(
        is_repo=is_repo,
        generation=generation,
        item=target_row,
        member_summaries=summaries,
        associated_events=associated,
    )


__all__ = [
    "InvalidUpdatesParamError",
    "UpdatesComposeOutcome",
    "compose_updates",
    "resolve_update_item",
    "window_bounds",
]
