"""Pure, clock-parameterized UTC-span clumping, subsumption wiring, and ``v2`` cursor codec.

Nothing in this module reads wall-clock time, spawns subprocesses, or touches storage.
Three invariants follow directly from fixed UTC-aligned spans (``epoch // span_s * span_s``):

* **Local:** Clumping never crosses a ``k * span_s`` UTC boundary, so pagination and
  multi-span Git history continuation resume cleanly at span edges with zero server sessions.
* **Append-only:** While an update remains ``open`` within ``gap_s`` and the same UTC
  span, arriving changes keep the run's oldest timestamp ``since`` and therefore its
  stable ``id = "<subject.type>/<subject.id>@<since>"``.
* **Capped:** Every clumped update satisfies ``until - since < span_s`` strictly.

All composed rows sort by ``(updated_at, type, id)`` descending — a strict total order —
so opaque generation-pinned ``v2`` keyset cursors guarantee exact page-cut invariance at
every row and across multi-span boundaries.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal

from metabrowser.objects.common import (
    Actor,
    ChangeTotals,
    ObjectHeader,
    Reference,
    format_utc_timestamp,
    parse_utc_timestamp,
)
from metabrowser.settings import (
    UPDATES_INLINE_ASSOCIATED_MAX,
    UPDATES_MAX_MEMBERS,
    UPDATES_SPAN_S,
)
from metabrowser.updates.models import EventRow, UpdateRow
from metabrowser.updates.registry import PullContext, UpdateChange
from metabrowser.updates.subsumption import (
    SQUASH_PAIR_WINDOW_S,
    apply_subsumption,
)

# Maximum encoded characters for a generation-pinned keyset cursor.
CURSOR_MAX_CHARS: Final[int] = 512

# Upper bound on retained per-update member summaries for /api/updates/item.
_MAX_RETAINED_SUMMARIES: Final[int] = 1_000
_MAX_UTC_EPOCH: Final[int] = 253_402_300_799

_GENERATION_RE: Final = re.compile(r"\A[0-9a-f]{16}\Z")
_ID_HASH_RE: Final = re.compile(r"\A[0-9a-f]{32}\Z")
_CURSOR_RE: Final = re.compile(r"\Av2:([0-9a-f]{16}):([A-Za-z0-9_-]{4,492})\Z")


def _cursor_id_hash(row_id: str) -> str:
    """Fixed-width 128-bit digest of *row_id* so cursors stay bounded for any ID length."""
    return hashlib.sha256(row_id.encode("utf-8")).hexdigest()[:32]


class InvalidUpdatesCursorError(ValueError):
    """Raised when an ``after`` cursor on ``GET /api/updates`` is malformed."""


class StaleUpdatesCursorError(ValueError):
    """Raised when an ``after`` cursor names a superseded feed generation."""


@dataclass(frozen=True, slots=True)
class UpdatesCursor:
    """Decoded generation-pinned ``v2`` keyset cursor for ``GET /api/updates``."""

    generation: str
    updated_at: str
    type: Literal["event", "update"]
    id_hash: str
    span_before_s: int | None = None


@dataclass(frozen=True, slots=True)
class ComposedUpdates:
    """Result of :func:`compose_rows` with grouped and ungrouped metadata for filtering and item lookup."""

    rows: tuple[EventRow | UpdateRow, ...]
    row_kinds: dict[tuple[str, str], frozenset[str]]
    row_actors: dict[tuple[str, str], tuple[Actor, ...]]
    member_summaries: dict[str, tuple[ObjectHeader, ...]]
    associated_events: dict[str, tuple[EventRow, ...]]
    raw_rows: tuple[EventRow | UpdateRow, ...]
    raw_row_kinds: dict[tuple[str, str], frozenset[str]]
    raw_row_actors: dict[tuple[str, str], tuple[Actor, ...]]
    raw_member_summaries: dict[str, tuple[ObjectHeader, ...]]


def encode_updates_cursor(
    generation: str,
    row: EventRow | UpdateRow,
    *,
    span_before_s: int | None = None,
) -> str:
    """Encode an opaque generation-pinned ``v2`` keyset cursor for *row*.

    Format: ``v2:<16-hex-generation>:<base64url(json([updated_at, type, id_hash, span_before_s]))>``
    without ``=`` padding, where ``id_hash`` is the 32-hex SHA-256 prefix of ``row.id``
    and ``span_before_s`` is ``None`` or the half-open UTC epoch boundary for multi-span
    Git continuation past ``UPDATES_COMMITS_CAP``.
    """
    if _GENERATION_RE.fullmatch(generation) is None:
        raise ValueError(f"generation must be 16 lowercase hex chars, got {generation!r}")
    if span_before_s is not None and (
        isinstance(span_before_s, bool) or span_before_s < 0 or span_before_s > _MAX_UTC_EPOCH
    ):
        raise ValueError(f"invalid span_before_s: {span_before_s!r}")
    raw = json.dumps(
        [row.updated_at, row.type, _cursor_id_hash(row.id), span_before_s],
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("ascii")
    encoded = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    token = f"v2:{generation}:{encoded}"
    if len(token) > CURSOR_MAX_CHARS:
        raise ValueError("updates cursor exceeds maximum encoded length")
    return token


def encode_span_boundary_cursor(generation: str, span_before_s: int) -> str:
    """Encode a generation-pinned ``v2`` boundary cursor advancing to ``span_before_s``."""
    if _GENERATION_RE.fullmatch(generation) is None:
        raise ValueError(f"generation must be 16 lowercase hex chars, got {generation!r}")
    if isinstance(span_before_s, bool) or span_before_s < 0 or span_before_s > _MAX_UTC_EPOCH:
        raise ValueError(f"invalid span_before_s: {span_before_s!r}")
    raw = json.dumps(
        [format_utc_timestamp(span_before_s), "event", "0" * 32, span_before_s],
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("ascii")
    encoded = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    token = f"v2:{generation}:{encoded}"
    if len(token) > CURSOR_MAX_CHARS:
        raise ValueError("updates cursor exceeds maximum encoded length")
    return token


def decode_updates_cursor(raw: str) -> UpdatesCursor:
    """Decode and strictly validate a ``v2`` ``after`` cursor, or raise on malformed input."""
    if not raw or len(raw) > CURSOR_MAX_CHARS:
        raise InvalidUpdatesCursorError("invalid updates cursor")
    match = _CURSOR_RE.fullmatch(raw)
    if match is None:
        raise InvalidUpdatesCursorError("invalid updates cursor")
    generation, payload_b64 = match.group(1), match.group(2)
    # Require canonical unpadded base64url (reject non-canonical trailing bits).
    pad_len = (-len(payload_b64)) % 4
    if pad_len == 3:
        raise InvalidUpdatesCursorError("invalid updates cursor")
    try:
        decoded = base64.b64decode(
            (payload_b64 + ("=" * pad_len)).encode("ascii"),
            altchars=b"-_",
            validate=True,
        )
    except (binascii.Error, ValueError) as exc:
        raise InvalidUpdatesCursorError("invalid updates cursor") from exc
    if base64.urlsafe_b64encode(decoded).decode("ascii").rstrip("=") != payload_b64:
        raise InvalidUpdatesCursorError("invalid updates cursor")
    try:
        parsed = json.loads(decoded.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise InvalidUpdatesCursorError("invalid updates cursor") from exc
    if not isinstance(parsed, list) or len(parsed) != 4:
        raise InvalidUpdatesCursorError("invalid updates cursor")
    updated_at, row_type, id_hash, span_before_s = parsed
    if not isinstance(updated_at, str):
        raise InvalidUpdatesCursorError("invalid updates cursor")
    try:
        parse_utc_timestamp(updated_at)
    except ValueError as exc:
        raise InvalidUpdatesCursorError("invalid updates cursor") from exc
    if row_type not in ("event", "update"):
        raise InvalidUpdatesCursorError("invalid updates cursor")
    if not isinstance(id_hash, str) or _ID_HASH_RE.fullmatch(id_hash) is None:
        raise InvalidUpdatesCursorError("invalid updates cursor")
    if span_before_s is not None and (
        type(span_before_s) is not int or span_before_s < 0 or span_before_s > _MAX_UTC_EPOCH
    ):
        raise InvalidUpdatesCursorError("invalid updates cursor")
    return UpdatesCursor(
        generation=generation,
        updated_at=updated_at,
        type=row_type,
        id_hash=id_hash,
        span_before_s=span_before_s,
    )


def slice_updates_page(
    rows: Sequence[EventRow | UpdateRow],
    generation: str,
    *,
    after: str | None = None,
    limit: int,
    current_span_before_s: int | None = None,
    next_span_before_s: int | None = None,
) -> tuple[tuple[EventRow | UpdateRow, ...], str | None]:
    """Slice one strictly ordered page from *rows* using a generation-pinned ``v2`` cursor.

    When *after* carries a ``span_before_s`` boundary cursor whose ``updated_at`` is at
    or newer than ``span_before_s`` (the last row emitted by the preceding span), slicing
    begins at index ``0`` of the new span's rows (which all satisfy ``ts < span_before_s``).
    Intra-span cursors match their exact ``(updated_at, type, id_hash)`` row strictly.
    When the current page reaches the final row of *rows* and *next_span_before_s* is set,
    the emitted ``next_after`` cursor advances ``span_before_s`` to *next_span_before_s*.
    """
    if limit < 1:
        raise ValueError("limit must be positive")
    active_span_before = current_span_before_s
    if after is not None:
        cursor = decode_updates_cursor(after)
        if cursor.generation != generation:
            raise StaleUpdatesCursorError("updates changed; refresh required")
        active_span_before = cursor.span_before_s
        cursor_ts = int(parse_utc_timestamp(cursor.updated_at).timestamp())
        is_span_boundary = cursor.span_before_s is not None and cursor_ts >= cursor.span_before_s
        if is_span_boundary:
            remaining = list(rows)
        else:
            match_idx: int | None = None
            for idx, row in enumerate(rows):
                if (
                    row.updated_at == cursor.updated_at
                    and row.type == cursor.type
                    and _cursor_id_hash(row.id) == cursor.id_hash
                ):
                    match_idx = idx
                    break
            if match_idx is None:
                raise InvalidUpdatesCursorError("invalid updates cursor")
            remaining = list(rows[match_idx + 1 :])
    else:
        remaining = list(rows)
    page = tuple(remaining[:limit])
    has_more_in_span = len(remaining) > limit
    if has_more_in_span and page:
        next_after: str | None = encode_updates_cursor(
            generation, page[-1], span_before_s=active_span_before
        )
    elif next_span_before_s is not None and page:
        next_after = encode_updates_cursor(generation, page[-1], span_before_s=next_span_before_s)
    else:
        next_after = None
    return page, next_after


def _ref_key(ref: Reference) -> tuple[Any, ...]:
    parent_key = None if ref.parent is None else _ref_key(ref.parent)
    return (ref.type, ref.id, parent_key)


def _sum_changes(run: Sequence[UpdateChange]) -> ChangeTotals | None:
    totals = [change.changes for change in run if change.changes is not None]
    if not totals:
        return None
    if any(item.short or item.files is None for item in totals):
        return ChangeTotals(
            files=None,
            additions=None,
            deletions=None,
            exact=False,
            statuses=None,
            short=any(item.short for item in totals),
        )
    files = sum(item.files or 0 for item in totals)
    have_lines = all(item.additions is not None and item.deletions is not None for item in totals)
    additions = sum(item.additions or 0 for item in totals) if have_lines else None
    deletions = sum(item.deletions or 0 for item in totals) if have_lines else None
    exact = all(item.exact for item in totals) and have_lines
    return ChangeTotals(
        files=files,
        additions=additions,
        deletions=deletions,
        exact=exact,
        statuses=None,
        short=False,
    )


def _merge_update_detail(run: Sequence[UpdateChange]) -> dict[str, Any]:
    """Propagate R5 PR context and ``grouped=0`` provenance onto clumped ``UpdateRow.detail``."""
    detail: dict[str, Any] = {}
    for change in reversed(run):
        if "pull_number" in change.detail and "pull_number" not in detail:
            detail["pull_number"] = change.detail["pull_number"]
            if "pull_title" in change.detail:
                detail["pull_title"] = change.detail["pull_title"]
            break
    parent_refs = [
        change.detail["parent_event"]
        for change in run
        if isinstance(change.detail.get("parent_event"), dict)
    ]
    if parent_refs:
        detail["parent_event"] = dict(parent_refs[0])
    return detail


def _build_update_row(
    run: Sequence[UpdateChange],
    *,
    span_bucket: int,
    span_s: int,
    now_s: int,
    max_members: int,
) -> tuple[UpdateRow, frozenset[str], tuple[Actor, ...], tuple[ObjectHeader, ...]]:
    first = run[0]
    last = run[-1]
    since_ts = format_utc_timestamp(first.at)
    until_ts = format_utc_timestamp(last.at)
    subject = last.subject
    row_id = f"{subject.type}/{subject.id}@{since_ts}"

    last_gap = max(0, last.gap_s)
    is_open = (
        now_s >= last.at
        and (now_s - last.at) <= last_gap
        and ((now_s // span_s) * span_s == span_bucket)
    )

    counts_map: dict[str, int] = {}
    kinds: set[str] = set()
    for change in run:
        kinds.add(change.kind)
        bucket_key = change.count_key or change.kind
        counts_map[bucket_key] = counts_map.get(bucket_key, 0) + 1
    sorted_counts = dict(sorted(counts_map.items()))

    # Collect unique members and parallel summaries newest-first.
    seen_members: set[tuple[Any, ...]] = set()
    unique_members: list[Reference] = []
    seen_summary_keys: set[tuple[str, str]] = set()
    summaries: list[ObjectHeader] = []
    actors: list[Actor] = []
    seen_actor_keys: set[tuple[str | None, str | None, str]] = set()

    for change in reversed(run):
        if change.actor is not None:
            actor_key = (change.actor.contributor_id, change.actor.login, change.actor.name)
            if actor_key not in seen_actor_keys:
                seen_actor_keys.add(actor_key)
                actors.append(change.actor)
        if change.member is not None:
            mkey = _ref_key(change.member)
            if mkey not in seen_members:
                seen_members.add(mkey)
                unique_members.append(change.member)
        if change.member_summary is not None:
            skey = (change.member_summary.type, change.member_summary.id)
            if skey not in seen_summary_keys and len(summaries) < _MAX_RETAINED_SUMMARIES:
                seen_summary_keys.add(skey)
                summaries.append(change.member_summary)

    title = next((c.update_title for c in reversed(run) if c.update_title), last.title)
    href = next((c.update_href for c in reversed(run) if c.update_href), last.href)
    primary_actor = actors[0] if actors else None

    row = UpdateRow(
        type="update",
        id=row_id,
        href=href,
        title=title,
        updated_at=until_ts,
        actor=primary_actor,
        subject=subject,
        since=since_ts,
        until=until_ts,
        open=is_open,
        counts=sorted_counts,
        members=tuple(unique_members[:max_members]),
        members_truncated=len(unique_members) > max_members,
        detail=_merge_update_detail(run),
        changes=_sum_changes(run),
    )
    return row, frozenset(kinds), tuple(actors), tuple(summaries)


def _clump_stream(
    clumping_changes: Sequence[UpdateChange],
    events: Sequence[EventRow],
    event_actors: dict[str, tuple[Actor, ...]] | None,
    *,
    now_s: int,
    span_s: int,
    max_members: int,
) -> tuple[
    tuple[EventRow | UpdateRow, ...],
    dict[tuple[str, str], frozenset[str]],
    dict[tuple[str, str], tuple[Actor, ...]],
    dict[str, tuple[ObjectHeader, ...]],
]:
    rows: list[EventRow | UpdateRow] = []
    row_kinds: dict[tuple[str, str], frozenset[str]] = {}
    row_actors: dict[tuple[str, str], tuple[Actor, ...]] = {}
    member_summaries: dict[str, tuple[ObjectHeader, ...]] = {}

    clump_groups: dict[tuple[str, str, int], list[UpdateChange]] = {}
    for change in clumping_changes:
        span_bucket = (change.at // span_s) * span_s
        key = (change.subject.type, change.subject.id, span_bucket)
        clump_groups.setdefault(key, []).append(change)

    for (_subj_type, _subj_id, span_bucket), group in sorted(clump_groups.items()):
        group.sort(
            key=lambda c: (
                c.at,
                c.member.id if c.member is not None else "",
                c.kind,
                c.tie_key,
                c.source_id,
            )
        )
        runs: list[list[UpdateChange]] = []
        current_run: list[UpdateChange] = [group[0]]
        for change in group[1:]:
            prev = current_run[-1]
            allowed_gap = min(max(0, prev.gap_s), max(0, change.gap_s))
            if (change.at - prev.at) > allowed_gap:
                runs.append(current_run)
                current_run = [change]
            else:
                current_run.append(change)
        runs.append(current_run)

        for run in runs:
            row, kinds, actors, summaries = _build_update_row(
                run,
                span_bucket=span_bucket,
                span_s=span_s,
                now_s=now_s,
                max_members=max_members,
            )
            rows.append(row)
            row_key = (row.type, row.id)
            row_kinds[row_key] = kinds
            row_actors[row_key] = actors
            if summaries:
                member_summaries[row.id] = summaries

    for event_row in events:
        rows.append(event_row)
        row_key = (event_row.type, event_row.id)
        row_kinds[row_key] = frozenset({event_row.kind})
        if event_actors is not None and event_row.id in event_actors:
            row_actors[row_key] = event_actors[event_row.id]
        else:
            row_actors[row_key] = () if event_row.actor is None else (event_row.actor,)

    # Strict total order: (updated_at, type, id) descending.
    rows.sort(key=lambda r: (r.updated_at, r.type, r.id), reverse=True)
    return tuple(rows), row_kinds, row_actors, member_summaries


def compose_rows(
    changes: Sequence[UpdateChange],
    *,
    now_s: int,
    span_s: int = UPDATES_SPAN_S,
    max_members: int = UPDATES_MAX_MEMBERS,
    max_inline_associated: int = UPDATES_INLINE_ASSOCIATED_MAX,
    default_branch: str | None = None,
    pull_contexts: Sequence[PullContext] = (),
) -> ComposedUpdates:
    """Deduplicate, subsume (R1–R6), clump, and strictly order *changes* into ``EventRow | UpdateRow``.

    Pure and clock-parameterized: equal inputs always yield identical grouped and raw rows.
    """
    if span_s < 1:
        raise ValueError("span_s must be at least 1 second")
    if max_members < 1:
        raise ValueError("max_members must be at least 1")
    if max_inline_associated < 1:
        raise ValueError("max_inline_associated must be at least 1")

    subsumed = apply_subsumption(
        changes,
        now_s=now_s,
        default_branch=default_branch,
        pull_contexts=pull_contexts,
        max_inline_associated=max_inline_associated,
    )
    grouped_rows, row_kinds, row_actors, member_summaries = _clump_stream(
        subsumed.grouped_clumping,
        subsumed.grouped_events,
        subsumed.grouped_event_actors,
        now_s=now_s,
        span_s=span_s,
        max_members=max_members,
    )
    raw_rows, raw_row_kinds, raw_row_actors, raw_member_summaries = _clump_stream(
        subsumed.raw_clumping,
        subsumed.raw_events,
        None,
        now_s=now_s,
        span_s=span_s,
        max_members=max_members,
    )
    return ComposedUpdates(
        rows=grouped_rows,
        row_kinds=row_kinds,
        row_actors=row_actors,
        member_summaries=member_summaries,
        associated_events=subsumed.associated_events,
        raw_rows=raw_rows,
        raw_row_kinds=raw_row_kinds,
        raw_row_actors=raw_row_actors,
        raw_member_summaries=raw_member_summaries,
    )


__all__ = [
    "CURSOR_MAX_CHARS",
    "SQUASH_PAIR_WINDOW_S",
    "ComposedUpdates",
    "InvalidUpdatesCursorError",
    "StaleUpdatesCursorError",
    "UpdatesCursor",
    "compose_rows",
    "decode_updates_cursor",
    "encode_updates_cursor",
    "slice_updates_page",
]
