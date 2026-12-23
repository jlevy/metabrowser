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
import hashlib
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
_ID_HASH_RE: Final = re.compile(r"\A[0-9a-f]{32}\Z")
_CURSOR_RE: Final = re.compile(r"\Av1:([0-9a-f]{16}):([A-Za-z0-9_-]{4,492})\Z")
_PR_SUFFIX_RE: Final = re.compile(r" \(#([1-9][0-9]*)\)\Z")


def _cursor_id_hash(row_id: str) -> str:
    """Fixed-width 128-bit digest of *row_id* so cursors stay bounded for any ID length."""
    return hashlib.sha256(row_id.encode("utf-8")).hexdigest()[:32]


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
    id_hash: str


@dataclass(frozen=True, slots=True)
class ComposedUpdates:
    """Result of :func:`compose_rows` with parallel metadata for filtering and item lookup."""

    rows: tuple[EventRow | UpdateRow, ...]
    row_kinds: dict[tuple[str, str], frozenset[str]]
    row_actors: dict[tuple[str, str], tuple[Actor, ...]]
    member_summaries: dict[str, tuple[ObjectHeader, ...]]


def encode_updates_cursor(generation: str, row: EventRow | UpdateRow) -> str:
    """Encode an opaque generation-pinned keyset cursor for *row*.

    Format: ``v1:<16-hex-generation>:<base64url(json([updated_at, type, id_hash]))>``
    without ``=`` padding, where ``id_hash`` is the 32-hex SHA-256 prefix of ``row.id``.
    Fixed-width encoding guarantees cursors stay ~110 chars regardless of ref/ID length.
    """
    if _GENERATION_RE.fullmatch(generation) is None:
        raise ValueError(f"generation must be 16 lowercase hex chars, got {generation!r}")
    raw = json.dumps(
        [row.updated_at, row.type, _cursor_id_hash(row.id)],
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("ascii")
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
    updated_at, row_type, id_hash = parsed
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
    return UpdatesCursor(
        generation=generation,
        updated_at=updated_at,
        type=row_type,
        id_hash=id_hash,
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
    if (
        change.subject.type == "pull-request"
        and change.subject.id.isascii()
        and change.subject.id.isdigit()
    ):
        return int(change.subject.id)
    return None


def _normalized_actor_key(actor: Actor | None) -> tuple[str, str, str]:
    if actor is None:
        return ("", "", "")
    return (
        (actor.contributor_id or "").lower(),
        (actor.login or "").lower(),
        actor.name.strip().lower(),
    )


def _actor_match_rank(first: Actor | None, second: Actor | None) -> int:
    """Rank actor agreement for heuristic pairing: 0 = match, 1 = unknown, 2 = mismatch."""
    if first is None or second is None:
        return 1
    if (
        first.contributor_id
        and second.contributor_id
        and first.contributor_id.lower() == second.contributor_id.lower()
    ):
        return 0
    if first.login and second.login and first.login.lower() == second.login.lower():
        return 0
    return 2


def _subject_pr_number(title: str) -> int | None:
    match = _PR_SUFFIX_RE.search(title.rstrip())
    return int(match.group(1)) if match is not None else None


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
    """Apply strongest-to-weakest squash-merge pairing and cross-source tag deduplication.

    Pairing precedence:
    1. Tier 1: explicit ``merge_commit_oid`` on a pull-request merge event.
    2. Tier 2a: cryptographic 2-parent merge commit (``parent_ids[1] == pull_head_oid``).
    3. Tier 2b: exact default-branch squash-merge subject `` (#<N>)`` within ``+/-120 s``.
    4. Tier 3: global minimum-delta matching against remaining unclaimed ``/activity``
       merge rows (preferring matching actor and refusing commits ending in another PR's
       `` (#<other_N>)`` suffix).
    5. Surviving unmatched ``/activity`` merges still collapse their commit row when no
       pull-request catalog entry claimed them.
    """
    items = list(changes)
    suppressed: set[int] = set()

    # Collect standalone commits, pull-request merged events, and GitHub /activity merge rows.
    commit_by_oid: dict[str, int] = {}
    commit_indices: list[int] = []
    pr_merged_indices: list[int] = []
    activity_merge_indices: list[int] = []
    for idx, change in enumerate(items):
        if change.clumping:
            continue
        if change.kind == "commit":
            oid = _effective_commit_oid(change)
            if oid is not None and oid not in commit_by_oid:
                commit_by_oid[oid] = idx
                commit_indices.append(idx)
        elif change.is_activity_merge and change.kind == "merged":
            activity_merge_indices.append(idx)
        elif change.subject.type == "pull-request" and change.kind == "merged":
            pr_merged_indices.append(idx)

    pr_merged_indices.sort(
        key=lambda idx: (
            items[idx].at,
            _effective_pull_number(items[idx]) or 0,
            items[idx].subject.id,
            items[idx].tie_key,
        )
    )
    activity_by_oid: dict[str, list[int]] = {}
    for act_idx in activity_merge_indices:
        act_oid = items[act_idx].merge_commit_oid
        if act_oid:
            activity_by_oid.setdefault(act_oid, []).append(act_idx)

    claimed_commit_oids: set[str] = set()
    claimed_activity_indices: set[int] = set()
    paired_pr_indices: set[int] = set()

    def _claim_oid_for_pr(pr_idx: int, target_oid: str) -> None:
        commit_idx = commit_by_oid.get(target_oid)
        if commit_idx is not None and target_oid not in claimed_commit_oids:
            claimed_commit_oids.add(target_oid)
            suppressed.add(commit_idx)
        else:
            claimed_commit_oids.add(target_oid)
        for act_idx in activity_by_oid.get(target_oid, ()):
            claimed_activity_indices.add(act_idx)
            suppressed.add(act_idx)
        items[pr_idx] = _attach_merge_commit(items[pr_idx], target_oid)
        paired_pr_indices.add(pr_idx)

    # Tier 1: Explicit merge_commit_oid on pull-request merged events.
    for pr_idx in pr_merged_indices:
        target_oid = items[pr_idx].merge_commit_oid
        if target_oid:
            _claim_oid_for_pr(pr_idx, target_oid)

    # Tier 2a: Cryptographic 2-parent merge match (parent_ids[1] == pull_head_oid).
    for pr_idx in pr_merged_indices:
        if pr_idx in paired_pr_indices:
            continue
        pr = items[pr_idx]
        if not pr.pull_head_oid:
            continue
        parent_candidates: list[tuple[int, str, int]] = []
        for c_idx in commit_indices:
            commit_change = items[c_idx]
            oid = _effective_commit_oid(commit_change)
            if oid is None or oid in claimed_commit_oids:
                continue
            if (
                len(commit_change.parent_ids) >= 2
                and commit_change.parent_ids[1] == pr.pull_head_oid
            ):
                parent_candidates.append((abs(commit_change.at - pr.at), oid, c_idx))
        if parent_candidates:
            parent_candidates.sort()
            _delta, matched_oid, _c_idx = parent_candidates[0]
            _claim_oid_for_pr(pr_idx, matched_oid)

    # Tier 2b: Exact default-branch squash-merge subject ` (#<N>)` within +/-120 s.
    for pr_idx in pr_merged_indices:
        if pr_idx in paired_pr_indices:
            continue
        pr = items[pr_idx]
        pull_num = _effective_pull_number(pr)
        base_matches_default = (
            default_branch is None or pr.pull_base_ref is None or pr.pull_base_ref == default_branch
        )
        if pull_num is None or not base_matches_default:
            continue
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
            delta = abs(commit_change.at - pr.at)
            if delta <= SQUASH_PAIR_WINDOW_S:
                squash_candidates.append((delta, oid, c_idx))
        if squash_candidates:
            squash_candidates.sort()
            _delta, matched_oid, _c_idx = squash_candidates[0]
            _claim_oid_for_pr(pr_idx, matched_oid)

    # Tier 3: Global minimum-delta matching for remaining unpaired PRs against unclaimed
    # /activity merge rows (preferring matching actor, refusing conflicting ` (#<other_N>)`).
    activity_pairs: list[tuple[int, int, str, int, str, str, int, int]] = []
    for pr_idx in pr_merged_indices:
        if pr_idx in paired_pr_indices:
            continue
        pr = items[pr_idx]
        pr_num = _effective_pull_number(pr)
        for act_idx in activity_merge_indices:
            if act_idx in claimed_activity_indices:
                continue
            act = items[act_idx]
            act_oid = act.merge_commit_oid
            if not act_oid or act_oid in claimed_commit_oids:
                continue
            if (
                pr.pull_base_ref is not None
                and act.pull_base_ref is not None
                and pr.pull_base_ref != act.pull_base_ref
            ):
                continue
            delta = abs(act.at - pr.at)
            if delta > SQUASH_PAIR_WINDOW_S:
                continue
            commit_idx = commit_by_oid.get(act_oid)
            if commit_idx is not None and pr_num is not None:
                subject_num = _subject_pr_number(items[commit_idx].title)
                if subject_num is not None and subject_num != pr_num:
                    continue
            actor_rank = _actor_match_rank(pr.actor, act.actor)
            activity_pairs.append(
                (
                    actor_rank,
                    delta,
                    act_oid,
                    pr_num or 0,
                    pr.subject.id,
                    pr.tie_key,
                    pr_idx,
                    act_idx,
                )
            )
    activity_pairs.sort()
    for _rank, _delta, act_oid, _pnum, _sid, _tkey, pr_idx, act_idx in activity_pairs:
        if (
            pr_idx in paired_pr_indices
            or act_idx in claimed_activity_indices
            or act_oid in claimed_commit_oids
        ):
            continue
        claimed_activity_indices.add(act_idx)
        suppressed.add(act_idx)
        _claim_oid_for_pr(pr_idx, act_oid)

    # Surviving unmatched fallback /activity merges still pair with and collapse their commit row.
    for act_idx in activity_merge_indices:
        if act_idx in suppressed or act_idx in claimed_activity_indices:
            continue
        act = items[act_idx]
        target_oid = act.merge_commit_oid
        if not target_oid:
            continue
        commit_idx = commit_by_oid.get(target_oid)
        if commit_idx is not None and target_oid not in claimed_commit_oids:
            claimed_commit_oids.add(target_oid)
            suppressed.add(commit_idx)
        items[act_idx] = _attach_merge_commit(act, target_oid)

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
            _normalized_actor_key(c.actor),
            c.title,
            c.href,
        )
    )
    seen_same_source: set[tuple[Any, ...]] = set()
    seen_cross_source: dict[tuple[Any, ...], str] = {}
    used_event_ids: dict[str, int] = {}
    for change in standalone:
        base_sig = (
            change.subject.type,
            change.subject.id,
            change.kind,
            change.at,
            change.title,
            change.href,
            _normalized_actor_key(change.actor),
        )
        same_source_sig = (*base_sig, change.source_id, change.tie_key)
        if same_source_sig in seen_same_source:
            continue
        first_source = seen_cross_source.get(base_sig)
        if first_source is not None and first_source != change.source_id:
            continue
        seen_same_source.add(same_source_sig)
        seen_cross_source.setdefault(base_sig, change.source_id)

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
