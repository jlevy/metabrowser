"""Pure, clock-parameterized UTC-span clumping, squash-merge pairing, and cursor codec.

Nothing in this module reads wall-clock time, spawns subprocesses, or touches storage.
Three invariants follow directly from fixed UTC-aligned spans (``epoch // span_s * span_s``):

* **Local:** Clumping never crosses a ``k * span_s`` UTC boundary, so pagination and
  future multi-span streaming resume cleanly at span edges with zero server sessions.
* **Append-only:** While an update remains ``open`` within ``gap_s`` and the same UTC
  span, arriving changes keep the run's oldest timestamp ``since`` and therefore its
  stable ``id = "<subject.type>/<subject.id>@<since>"``.
* **Capped:** Every clumped update satisfies ``until - since < span_s`` strictly.

All composed rows sort by ``(updated_at, type, id)`` descending — a strict total order —
so opaque generation-pinned keyset cursors guarantee exact page-cut invariance at every
row.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any, Final, Literal

from metabrowser.commit_ids import short_commit
from metabrowser.objects.common import (
    Actor,
    ChangeTotals,
    ObjectHeader,
    Reference,
    format_utc_timestamp,
    parse_utc_timestamp,
)
from metabrowser.settings import UPDATES_MAX_MEMBERS, UPDATES_SPAN_S
from metabrowser.updates.models import EventRow, UpdateRow
from metabrowser.updates.registry import UpdateChange

# Maximum absolute timestamp skew (seconds) for Tier 1 /activity pr_merge matching
# and Tier 2 default-branch squash-merge subject matching.
SQUASH_PAIR_WINDOW_S: Final[int] = 120

# Maximum encoded characters for a generation-pinned keyset cursor.
CURSOR_MAX_CHARS: Final[int] = 512

# Upper bound on retained per-update member summaries for /api/updates/item.
_MAX_RETAINED_SUMMARIES: Final[int] = 1_000

_GENERATION_RE: Final = re.compile(r"\A[0-9a-f]{16}\Z")
_CURSOR_RE: Final = re.compile(r"\Av1:([0-9a-f]{16}):([A-Za-z0-9_-]{4,492})\Z")


class InvalidUpdatesCursorError(ValueError):
    """Raised when an ``after`` cursor on ``GET /api/updates`` is malformed."""


class StaleUpdatesCursorError(ValueError):
    """Raised when an ``after`` cursor names a superseded feed generation."""


@dataclass(frozen=True, slots=True)
class UpdatesCursor:
    """Decoded generation-pinned keyset cursor for ``GET /api/updates``."""

    generation: str
    updated_at: str
    type: Literal["event", "update"]
    id: str


@dataclass(frozen=True, slots=True)
class ComposedUpdates:
    """Result of :func:`compose_rows` with parallel metadata for filtering and item lookup."""

    rows: tuple[EventRow | UpdateRow, ...]
    row_kinds: dict[tuple[str, str], frozenset[str]]
    row_actors: dict[tuple[str, str], tuple[Actor, ...]]
    member_summaries: dict[str, tuple[ObjectHeader, ...]]


def encode_updates_cursor(generation: str, row: EventRow | UpdateRow) -> str:
    """Encode an opaque generation-pinned keyset cursor for *row*.

    Format: ``v1:<16-hex-generation>:<base64url(json([updated_at, type, id]))>`` without
    ``=`` padding.
    """
    if _GENERATION_RE.fullmatch(generation) is None:
        raise ValueError(f"generation must be 16 lowercase hex chars, got {generation!r}")
    raw = json.dumps(
        [row.updated_at, row.type, row.id],
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    encoded = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    token = f"v1:{generation}:{encoded}"
    if len(token) > CURSOR_MAX_CHARS:
        raise ValueError("updates cursor exceeds maximum encoded length")
    return token


def decode_updates_cursor(raw: str) -> UpdatesCursor:
    """Decode and strictly validate an ``after`` cursor, or raise on malformed input."""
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
    if not isinstance(parsed, list) or len(parsed) != 3:
        raise InvalidUpdatesCursorError("invalid updates cursor")
    updated_at, row_type, row_id = parsed
    if not isinstance(updated_at, str):
        raise InvalidUpdatesCursorError("invalid updates cursor")
    try:
        parse_utc_timestamp(updated_at)
    except ValueError as exc:
        raise InvalidUpdatesCursorError("invalid updates cursor") from exc
    if row_type not in ("event", "update"):
        raise InvalidUpdatesCursorError("invalid updates cursor")
    if not isinstance(row_id, str) or not row_id:
        raise InvalidUpdatesCursorError("invalid updates cursor")
    return UpdatesCursor(
        generation=generation,
        updated_at=updated_at,
        type=row_type,
        id=row_id,
    )


def slice_updates_page(
    rows: Sequence[EventRow | UpdateRow],
    generation: str,
    *,
    after: str | None = None,
    limit: int,
) -> tuple[tuple[EventRow | UpdateRow, ...], str | None]:
    """Slice one strictly ordered page from *rows* using a generation-pinned keyset cursor."""
    if limit < 1:
        raise ValueError("limit must be positive")
    if after is not None:
        cursor = decode_updates_cursor(after)
        if cursor.generation != generation:
            raise StaleUpdatesCursorError("updates changed; refresh required")
        boundary = (cursor.updated_at, cursor.type, cursor.id)
        remaining = [row for row in rows if (row.updated_at, row.type, row.id) < boundary]
    else:
        remaining = list(rows)
    page = tuple(remaining[:limit])
    has_more = len(remaining) > limit
    next_after = encode_updates_cursor(generation, page[-1]) if (has_more and page) else None
    return page, next_after


def _effective_commit_oid(change: UpdateChange) -> str | None:
    if change.commit_oid:
        return change.commit_oid
    if change.subject.type == "commit" and change.subject.id:
        return change.subject.id
    return None


def _effective_pull_number(change: UpdateChange) -> int | None:
    if change.pull_number is not None:
        return change.pull_number
    if change.subject.type == "pull-request" and change.subject.id.isdigit():
        return int(change.subject.id)
    return None


def _attach_merge_commit(change: UpdateChange, commit_oid: str) -> UpdateChange:
    merged_detail: dict[str, Any] = dict(change.detail)
    merged_detail["merge_commit"] = {"type": "commit", "id": commit_oid}
    merged_detail["merge_commit_short"] = short_commit(commit_oid)
    return replace(change, detail=merged_detail, merge_commit_oid=commit_oid)


def _pair_and_deduplicate(
    changes: Sequence[UpdateChange],
    *,
    default_branch: str | None,
) -> list[UpdateChange]:
    """Apply two-tier squash-merge pairing and cross-source tag deduplication."""
    items = list(changes)
    suppressed: set[int] = set()

    # Step 1: Collect pull-request merged events and GitHub /activity merge rows.
    pr_merged_indices: list[int] = []
    activity_merge_indices: list[int] = []
    for idx, change in enumerate(items):
        if change.clumping:
            continue
        if change.is_activity_merge and change.kind == "merged":
            activity_merge_indices.append(idx)
        elif change.subject.type == "pull-request" and change.kind == "merged":
            pr_merged_indices.append(idx)

    # First suppress /activity merge rows whose OID is already explicitly on a pull-request merge.
    explicit_pr_oids = {
        items[idx].merge_commit_oid
        for idx in pr_merged_indices
        if items[idx].merge_commit_oid is not None
    }
    claimed_activity_indices: set[int] = set()
    for act_idx in activity_merge_indices:
        act = items[act_idx]
        if act.merge_commit_oid is not None and act.merge_commit_oid in explicit_pr_oids:
            suppressed.add(act_idx)
            claimed_activity_indices.add(act_idx)

    # Match pull-request merged rows lacking merge_commit_oid to /activity merge rows within +/-120 s.
    pr_without_oid = sorted(
        (idx for idx in pr_merged_indices if items[idx].merge_commit_oid is None),
        key=lambda idx: (
            items[idx].at,
            _effective_pull_number(items[idx]) or 0,
            items[idx].subject.id,
            items[idx].tie_key,
        ),
    )
    for pr_idx in pr_without_oid:
        pr = items[pr_idx]
        candidates: list[tuple[int, str, int]] = []
        for act_idx in activity_merge_indices:
            if act_idx in claimed_activity_indices:
                continue
            act = items[act_idx]
            if not act.merge_commit_oid:
                continue
            if (
                pr.pull_base_ref is not None
                and act.pull_base_ref is not None
                and pr.pull_base_ref != act.pull_base_ref
            ):
                continue
            delta = abs(act.at - pr.at)
            if delta <= SQUASH_PAIR_WINDOW_S:
                candidates.append((delta, act.merge_commit_oid, act_idx))
        if candidates:
            candidates.sort()
            _delta, matched_oid, act_idx = candidates[0]
            items[pr_idx] = replace(pr, merge_commit_oid=matched_oid)
            claimed_activity_indices.add(act_idx)
            suppressed.add(act_idx)

    # Step 2: Index standalone commits by full OID.
    commit_by_oid: dict[str, int] = {}
    commit_indices: list[int] = []
    for idx, change in enumerate(items):
        if change.clumping or change.kind != "commit":
            continue
        oid = _effective_commit_oid(change)
        if oid is None:
            continue
        if oid not in commit_by_oid:
            commit_by_oid[oid] = idx
            commit_indices.append(idx)

    # All surviving primary merge events (pull-request merges + unmatched fallback /activity merges).
    primary_merge_indices = [
        idx for idx in (*pr_merged_indices, *activity_merge_indices) if idx not in suppressed
    ]
    primary_merge_indices.sort(
        key=lambda idx: (
            0 if items[idx].merge_commit_oid else 1,
            items[idx].at,
            _effective_pull_number(items[idx]) or 0,
            items[idx].subject.id,
            items[idx].tie_key,
        )
    )

    claimed_commit_oids: set[str] = set()
    paired_merge_indices: set[int] = set()

    # Tier 1: Exact merge_commit_oid match.
    for m_idx in primary_merge_indices:
        merge_change = items[m_idx]
        target_oid = merge_change.merge_commit_oid
        if not target_oid:
            continue
        commit_idx = commit_by_oid.get(target_oid)
        if commit_idx is not None and target_oid not in claimed_commit_oids:
            claimed_commit_oids.add(target_oid)
            suppressed.add(commit_idx)
        items[m_idx] = _attach_merge_commit(merge_change, target_oid)
        paired_merge_indices.add(m_idx)

    # Tier 2: Deterministic fallback for pull-request merges without an explicit OID.
    for m_idx in primary_merge_indices:
        if m_idx in paired_merge_indices:
            continue
        merge_change = items[m_idx]
        if merge_change.subject.type != "pull-request":
            continue

        # Tier 2a: Cryptographic 2-parent merge match (parent_ids[1] == pull_head_oid).
        matched_oid: str | None = None
        if merge_change.pull_head_oid:
            parent_candidates: list[tuple[int, str, int]] = []
            for c_idx in commit_indices:
                commit_change = items[c_idx]
                oid = _effective_commit_oid(commit_change)
                if oid is None or oid in claimed_commit_oids:
                    continue
                if (
                    len(commit_change.parent_ids) >= 2
                    and commit_change.parent_ids[1] == merge_change.pull_head_oid
                ):
                    parent_candidates.append((abs(commit_change.at - merge_change.at), oid, c_idx))
            if parent_candidates:
                parent_candidates.sort()
                _delta, matched_oid, c_idx = parent_candidates[0]
                claimed_commit_oids.add(matched_oid)
                suppressed.add(c_idx)

        # Tier 2b: Default-branch squash-merge subject ` (#<N>)` within +/-120 s of merged_at.
        if matched_oid is None:
            pull_num = _effective_pull_number(merge_change)
            base_matches_default = (
                default_branch is None
                or merge_change.pull_base_ref is None
                or merge_change.pull_base_ref == default_branch
            )
            if pull_num is not None and base_matches_default:
                suffix = f" (#{pull_num})"
                squash_candidates: list[tuple[int, str, int]] = []
                for c_idx in commit_indices:
                    commit_change = items[c_idx]
                    oid = _effective_commit_oid(commit_change)
                    if oid is None or oid in claimed_commit_oids:
                        continue
                    if not commit_change.on_default_branch:
                        continue
                    if not commit_change.title.rstrip().endswith(suffix):
                        continue
                    delta = abs(commit_change.at - merge_change.at)
                    if delta <= SQUASH_PAIR_WINDOW_S:
                        squash_candidates.append((delta, oid, c_idx))
                if squash_candidates:
                    squash_candidates.sort()
                    _delta, matched_oid, c_idx = squash_candidates[0]
                    claimed_commit_oids.add(matched_oid)
                    suppressed.add(c_idx)

        if matched_oid is not None:
            items[m_idx] = _attach_merge_commit(merge_change, matched_oid)
            paired_merge_indices.add(m_idx)

    # Step 3: Deduplicate cross-source tag-created events by subject.id.
    tag_groups: dict[str, list[int]] = {}
    for idx, change in enumerate(items):
        if idx in suppressed or change.clumping or change.kind != "tag-created":
            continue
        tag_groups.setdefault(change.subject.id, []).append(idx)
    for indices in tag_groups.values():
        if len(indices) <= 1:
            continue
        # Prefer a change carrying an actor, then non-"refs" authoritative source, then newest.
        winner = min(
            indices,
            key=lambda idx: (
                0 if items[idx].actor is not None else 1,
                0 if items[idx].source_id != "refs" else 1,
                -items[idx].at,
                items[idx].source_id,
                items[idx].tie_key,
            ),
        )
        for idx in indices:
            if idx != winner:
                suppressed.add(idx)

    return [change for idx, change in enumerate(items) if idx not in suppressed]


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
        changes=_sum_changes(run),
    )
    return row, frozenset(kinds), tuple(actors), tuple(summaries)


def compose_rows(
    changes: Sequence[UpdateChange],
    *,
    now_s: int,
    span_s: int = UPDATES_SPAN_S,
    max_members: int = UPDATES_MAX_MEMBERS,
    default_branch: str | None = None,
) -> ComposedUpdates:
    """Pair, deduplicate, clump, and strictly order *changes* into ``EventRow | UpdateRow``.

    Pure and clock-parameterized: equal inputs always yield identical rows and ordering.
    """
    if span_s < 1:
        raise ValueError("span_s must be at least 1 second")
    if max_members < 1:
        raise ValueError("max_members must be at least 1")

    prepared = _pair_and_deduplicate(changes, default_branch=default_branch)

    rows: list[EventRow | UpdateRow] = []
    row_kinds: dict[tuple[str, str], frozenset[str]] = {}
    row_actors: dict[tuple[str, str], tuple[Actor, ...]] = {}
    member_summaries: dict[str, tuple[ObjectHeader, ...]] = {}

    # 1. Group clumping changes by (subject.type, subject.id, span_bucket).
    clump_groups: dict[tuple[str, str, int], list[UpdateChange]] = {}
    standalone: list[UpdateChange] = []
    for change in prepared:
        if change.clumping:
            span_bucket = (change.at // span_s) * span_s
            key = (change.subject.type, change.subject.id, span_bucket)
            clump_groups.setdefault(key, []).append(change)
        else:
            standalone.append(change)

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

    # 2. Emit standalone EventRows with deterministic deduplication and collision disambiguation.
    standalone.sort(
        key=lambda c: (
            c.at,
            c.subject.type,
            c.subject.id,
            c.kind,
            c.source_id,
            c.tie_key,
            c.title,
            c.href,
        )
    )
    seen_exact_events: set[tuple[str, str, str, int, str, str]] = set()
    used_event_ids: dict[str, int] = {}
    for change in standalone:
        exact_sig = (
            change.subject.type,
            change.subject.id,
            change.kind,
            change.at,
            change.title,
            change.href,
        )
        if exact_sig in seen_exact_events:
            continue
        seen_exact_events.add(exact_sig)

        updated_ts = format_utc_timestamp(change.at)
        base_id = f"{change.subject.type}/{change.subject.id}/{change.kind}@{updated_ts}"
        count = used_event_ids.get(base_id, 0) + 1
        used_event_ids[base_id] = count
        row_id = base_id if count == 1 else f"{base_id}~{count}"

        event_row = EventRow(
            type="event",
            id=row_id,
            href=change.href,
            title=change.title,
            updated_at=updated_ts,
            actor=change.actor,
            kind=change.kind,
            subject=change.subject,
            detail=dict(change.detail),
            changes=change.changes,
        )
        rows.append(event_row)
        row_key = (event_row.type, event_row.id)
        row_kinds[row_key] = frozenset({event_row.kind})
        row_actors[row_key] = () if event_row.actor is None else (event_row.actor,)

    # 3. Strict total order: (updated_at, type, id) descending.
    rows.sort(key=lambda r: (r.updated_at, r.type, r.id), reverse=True)
    return ComposedUpdates(
        rows=tuple(rows),
        row_kinds=row_kinds,
        row_actors=row_actors,
        member_summaries=member_summaries,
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
