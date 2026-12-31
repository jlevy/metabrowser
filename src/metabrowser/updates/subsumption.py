"""Pure, clock-parameterized event deduplication and R1–R6 subsumption engine.

Nothing in this module reads wall-clock time, spawns subprocesses, or touches storage.
All six elevation rules execute in strict precedence order, claiming each lower-level
event at most once and attaching every claimed event inside its parent's ``associated``
list (never silently discarding merge commits or ref transitions):

* **R1:** Non-draft ``release`` (``tag_name == T``) -> deduplicated ``tag-created``.
* **R2:** PR ``merged`` -> 4-tier paired merge ``commit`` (folding redundant
  ``/activity pr_merge`` duplicates) + post-merge ``branch-deleted`` on ``head_ref``.
* **R3:** PR ``opened`` -> pre-open ``branch-created`` on ``head_ref`` + initial ``push``.
* **R4:** PR ``closed`` (unmerged) -> post-close ``branch-deleted`` on ``head_ref``.
* **R5:** Open-PR ``push`` / ``force-push`` annotated with ``detail.pull_number`` and
  ``detail.pull_title`` (with immediate open/merge ``force-push`` attached to the PR).
* **R6:** Multi-PR ``NativeStack`` clusters -> synthesized ``stack-merged`` and
  ``stack-opened`` subsuming member PRs in bottom-to-top order plus their transitive
  associated events; single-PR stack activity keeps the PR row annotated with
  ``detail.stack_number``, ``detail.stack_position``, and ``detail.stack_size``.
"""

from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any, Final

from metabrowser.commit_ids import short_commit
from metabrowser.objects.common import (
    Actor,
    ChangeTotals,
    Reference,
    format_utc_timestamp,
)
from metabrowser.settings import UPDATES_INLINE_ASSOCIATED_MAX
from metabrowser.updates.models import EventRow
from metabrowser.updates.registry import PullContext, UpdateChange
from metabrowser.updates.verbs import describe_event_verb

# Maximum absolute timestamp skew (seconds) for Tier 2b default-branch squash-merge
# subject matching, Tier 3 /activity pr_merge matching, R3 initial-push matching,
# and R5 immediate force-push attachment.
SQUASH_PAIR_WINDOW_S: Final[int] = 120

# Post-merge / post-close time window (seconds) for pairing ``branch-deleted`` with a PR
# when exact ``before == head_oid`` is unavailable (covers GitHub automatic head-branch
# deletion and ``gh stack sync --prune`` latencies).
BRANCH_DELETE_PAIR_WINDOW_S: Final[int] = 600

# Extended pairing window (seconds) when ``branch-deleted`` carries a cryptographic
# ``before == pull_head_oid`` match against a merged or closed PR.
BRANCH_DELETE_EXACT_OID_WINDOW_S: Final[int] = 24 * 3_600

# Allowed clock-skew window (seconds) when a PR ``opened`` timestamp appears slightly
# before its ``branch-created`` timestamp.
BRANCH_CREATE_SKEW_S: Final[int] = 120

# Pre-open window (seconds) for pairing ``branch-created`` with the earliest PR ``opened``
# on ``head_ref`` with no intervening closed/merged PR on that branch name.
BRANCH_CREATE_PAIR_WINDOW_S: Final[int] = 24 * 3_600

# Consecutive-merge clustering window (seconds) for synthesizing a ``stack-merged`` event
# from two or more member PRs of a cached ``NativeStack``.
STACK_LAND_WINDOW_S: Final[int] = 1_800

# Consecutive-open clustering window (seconds) for synthesizing a ``stack-opened`` event
# from two or more member PRs of a cached ``NativeStack`` (e.g. ``gh stack submit``).
STACK_OPEN_WINDOW_S: Final[int] = 600

_PR_SUFFIX_RE: Final = re.compile(r" \(#([1-9][0-9]*)\)\Z")

# Stable display priority for non-PR associated events under a parent PR or release.
_CHILD_KIND_ORDER: Final[dict[str, int]] = {
    "tag-created": 0,
    "commit": 1,
    "branch-created": 2,
    "push": 3,
    "branch-deleted": 4,
    "force-push": 5,
}


@dataclass(frozen=True, slots=True)
class SubsumedStream:
    """Outputs of :func:`apply_subsumption` for both grouped and ungrouped composition."""

    grouped_clumping: tuple[UpdateChange, ...]
    grouped_events: tuple[EventRow, ...]
    grouped_event_actors: dict[str, tuple[Actor, ...]]
    associated_events: dict[str, tuple[EventRow, ...]]
    raw_clumping: tuple[UpdateChange, ...]
    raw_events: tuple[EventRow, ...]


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


def _effective_head_ref(change: UpdateChange) -> str | None:
    if change.head_ref:
        return change.head_ref
    raw_head = change.detail.get("head_ref")
    if isinstance(raw_head, str) and raw_head:
        return raw_head
    raw_branch = change.detail.get("branch")
    if isinstance(raw_branch, str) and raw_branch:
        return raw_branch
    if change.subject.type == "ref" and change.subject.id.startswith("refs/heads/"):
        branch = change.subject.id.removeprefix("refs/heads/")
        if branch:
            return branch
    return None


def _effective_tag_name(change: UpdateChange) -> str | None:
    if change.tag_name:
        return change.tag_name
    raw_tag = change.detail.get("tag_name")
    if isinstance(raw_tag, str) and raw_tag:
        return raw_tag
    if change.subject.type == "ref" and change.subject.id.startswith("refs/tags/"):
        tag = change.subject.id.removeprefix("refs/tags/")
        if tag:
            return tag
    return None


def _effective_before_oid(change: UpdateChange) -> str | None:
    if change.before_oid:
        return change.before_oid
    raw = change.detail.get("before")
    return raw if isinstance(raw, str) and raw else None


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


def squash_pull_number(title: str) -> str | None:
    """Extract a canonical pull suffix without converting untrusted digits to int."""
    match = _PR_SUFFIX_RE.search(title.rstrip())
    return match.group(1) if match else None


def _take_nearest(
    candidates: list[tuple[int, str]], at: int, *, window_s: int | None = None
) -> str | None:
    """Consume the closest unclaimed revision, breaking ties by the smallest OID."""
    if not candidates:
        return None
    right = bisect_left(candidates, (at, ""))
    # The previous timestamp can have several commits. Use its first OID too.
    if right:
        left = bisect_left(candidates, (candidates[right - 1][0], ""))
        before, before_oid = candidates[left]
        if right == len(candidates) or (at - before, before_oid) < (
            candidates[right][0] - at,
            candidates[right][1],
        ):
            right = left
    if window_s is not None and abs(candidates[right][0] - at) > window_s:
        return None
    return candidates.pop(right)[1]


def _attach_merge_commit(change: UpdateChange, commit_oid: str) -> UpdateChange:
    merged_detail: dict[str, Any] = dict(change.detail)
    merged_detail["merge_commit"] = {"type": "commit", "id": commit_oid}
    merged_detail["merge_commit_short"] = short_commit(commit_oid)
    return replace(change, detail=merged_detail, merge_commit_oid=commit_oid)


def _with_detail(change: UpdateChange, updates: dict[str, Any]) -> UpdateChange:
    if not updates:
        return change
    merged = dict(change.detail)
    merged.update(updates)
    return replace(change, detail=merged)


def _parent_event_ref(row: EventRow) -> dict[str, str]:
    return {
        "type": row.type,
        "id": row.id,
        "kind": row.kind,
        "title": row.title,
        "href": row.href,
    }


def _sum_change_totals(changes: Sequence[UpdateChange]) -> ChangeTotals | None:
    totals = [c.changes for c in changes if c.changes is not None]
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


def _deduplicate_exact(changes: Sequence[UpdateChange]) -> list[UpdateChange]:
    """Apply cross-source ``tag-created`` deduplication and exact standalone dedup."""
    clumping: list[UpdateChange] = []
    standalone: list[UpdateChange] = []
    for change in changes:
        if change.clumping:
            clumping.append(change)
        else:
            standalone.append(change)

    # 1. Cross-source tag-created dedup by subject.id (preserving oid/short_id/commit href
    #    from losing local ``refs`` rows when an actor-bearing provider row wins).
    suppressed_standalone: set[int] = set()
    tag_groups: dict[str, list[int]] = {}
    for idx, change in enumerate(standalone):
        if change.kind == "tag-created":
            tag_groups.setdefault(change.subject.id, []).append(idx)
    for indices in tag_groups.values():
        if len(indices) <= 1:
            continue
        winner_idx = min(
            indices,
            key=lambda idx: (
                0 if standalone[idx].actor is not None else 1,
                0 if standalone[idx].source_id != "refs" else 1,
                -standalone[idx].at,
                standalone[idx].source_id,
                standalone[idx].tie_key,
            ),
        )
        winner = standalone[winner_idx]
        merged_detail = dict(winner.detail)
        merged_href = winner.href
        merged_tag = winner.tag_name
        for idx in indices:
            if idx == winner_idx:
                continue
            suppressed_standalone.add(idx)
            loser = standalone[idx]
            for key in ("oid", "short_id", "tag_name", "ref"):
                if key not in merged_detail and key in loser.detail:
                    merged_detail[key] = loser.detail[key]
            if merged_href == "/view/" and loser.href.startswith("/commit/"):
                merged_href = loser.href
            if merged_tag is None and loser.tag_name is not None:
                merged_tag = loser.tag_name
        standalone[winner_idx] = replace(
            winner, detail=merged_detail, href=merged_href, tag_name=merged_tag
        )

    kept_standalone = [
        change for idx, change in enumerate(standalone) if idx not in suppressed_standalone
    ]

    # 2. Deterministic ordering and exact duplicate elimination for standalone events.
    kept_standalone.sort(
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
    deduped_standalone: list[UpdateChange] = []
    seen_same_source: set[tuple[Any, ...]] = set()
    seen_cross_source: dict[tuple[Any, ...], str] = {}
    for change in kept_standalone:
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
        deduped_standalone.append(change)

    return [*deduped_standalone, *clumping]


def _pick_stack_actor(cluster: Sequence[UpdateChange]) -> Actor | None:
    """Pick the primary actor for a synthesized stack event (mode, breaking ties by latest)."""
    non_null = [c for c in cluster if c.actor is not None]
    if not non_null:
        return None
    counts: Counter[tuple[str, str, str]] = Counter()
    latest_by_key: dict[tuple[str, str, str], tuple[int, Actor]] = {}
    for c in non_null:
        assert c.actor is not None
        key = _normalized_actor_key(c.actor)
        counts[key] += 1
        prev = latest_by_key.get(key)
        if prev is None or c.at >= prev[0]:
            latest_by_key[key] = (c.at, c.actor)
    best_key = max(
        counts,
        key=lambda k: (counts[k], latest_by_key[k][0], k),
    )
    return latest_by_key[best_key][1]


def _unique_actors(changes: Sequence[UpdateChange]) -> tuple[Actor, ...]:
    actors: list[Actor] = []
    seen: set[tuple[str, str, str]] = set()
    for c in reversed(changes):
        if c.actor is None:
            continue
        key = _normalized_actor_key(c.actor)
        if key not in seen:
            seen.add(key)
            actors.append(c.actor)
    return tuple(actors)


def _make_event_row(
    change: UpdateChange,
    row_id: str,
    *,
    extra_detail: dict[str, Any] | None = None,
    full_associated: tuple[EventRow, ...] = (),
    max_inline_associated: int = UPDATES_INLINE_ASSOCIATED_MAX,
) -> EventRow:
    detail = dict(change.detail)
    if extra_detail:
        detail.update(extra_detail)
    desc = describe_event_verb(change.kind, detail)
    inline = full_associated[:max_inline_associated]
    return EventRow(
        type="event",
        id=row_id,
        href=change.href,
        title=change.title,
        updated_at=format_utc_timestamp(change.at),
        actor=change.actor,
        kind=change.kind,
        subject=change.subject,
        tier=desc.tier,
        verb=desc.verb,
        detail=detail,
        changes=change.changes,
        associated_count=len(full_associated),
        associated=inline,
        associated_truncated=len(full_associated) > len(inline),
    )


def apply_subsumption(
    changes: Sequence[UpdateChange],
    *,
    now_s: int,
    default_branch: str | None = None,
    pull_contexts: Sequence[PullContext] = (),
    max_inline_associated: int = UPDATES_INLINE_ASSOCIATED_MAX,
) -> SubsumedStream:
    """Run exact deduplication and deterministic R1–R6 subsumption on *changes*.

    Returns both the grouped stream (with associated events attached up to
    *max_inline_associated* and full untruncated lists keyed by parent ``EventRow.id``)
    and the flat ungrouped stream (with ``detail.parent_event`` provenance links on every
    subsumed event).
    """
    if max_inline_associated < 1:
        raise ValueError("max_inline_associated must be at least 1")

    items = _deduplicate_exact(changes)

    # Track folded cross-source /activity pr_merge duplicates (dropped from BOTH streams).
    folded_indices: set[int] = set()
    # Claimed lower-level item index -> claiming parent item index (at most once).
    claimed_by: dict[int, int] = {}
    # Parent item index -> ordered list of direct lower-level child item indices.
    direct_children: dict[int, list[int]] = {}

    def _claim(child_idx: int, parent_idx: int) -> None:
        if child_idx in claimed_by or child_idx in folded_indices:
            return
        claimed_by[child_idx] = parent_idx
        direct_children.setdefault(parent_idx, []).append(child_idx)

    # Classify items once for deterministic rule passes.
    commit_by_oid: dict[str, int] = {}
    release_indices: list[int] = []
    tag_indices: list[int] = []
    pr_merged_indices: list[int] = []
    pr_opened_indices: list[int] = []
    pr_closed_indices: list[int] = []
    activity_merge_indices: list[int] = []
    branch_created_indices: list[int] = []
    branch_deleted_indices: list[int] = []
    push_indices: list[int] = []
    force_push_indices: list[int] = []

    for idx, change in enumerate(items):
        if change.clumping:
            if change.kind == "push":
                push_indices.append(idx)
            continue
        if change.kind == "commit":
            oid = _effective_commit_oid(change)
            if oid is not None and oid not in commit_by_oid:
                commit_by_oid[oid] = idx
        elif change.kind == "release":
            release_indices.append(idx)
        elif change.kind == "tag-created":
            tag_indices.append(idx)
        elif change.is_activity_merge and change.kind == "merged":
            activity_merge_indices.append(idx)
        elif change.subject.type == "pull-request" and change.kind == "merged":
            pr_merged_indices.append(idx)
        elif change.subject.type == "pull-request" and change.kind == "opened":
            pr_opened_indices.append(idx)
        elif change.subject.type == "pull-request" and change.kind == "closed":
            pr_closed_indices.append(idx)
        elif change.kind == "branch-created":
            branch_created_indices.append(idx)
        elif change.kind == "branch-deleted":
            branch_deleted_indices.append(idx)
        elif change.kind == "push":
            push_indices.append(idx)
        elif change.kind == "force-push":
            force_push_indices.append(idx)

    # ── Build per-branch PR lifecycle timelines (for reused-branch guards & R5) ─
    pr_opens_by_branch: dict[str, list[tuple[int, int | None]]] = {}
    pr_ends_by_branch: dict[str, list[tuple[int, int | None]]] = {}
    # Map pull_number -> best PullContext for R5 open-PR interval lookups.
    pr_ctx_by_number: dict[int, PullContext] = {}

    for ctx in pull_contexts:
        if not ctx.head_ref or (default_branch is not None and ctx.head_ref == default_branch):
            continue
        pr_ctx_by_number[ctx.number] = ctx
        pr_opens_by_branch.setdefault(ctx.head_ref, []).append((ctx.created_at, ctx.number))
        if ctx.ended_at is not None:
            pr_ends_by_branch.setdefault(ctx.head_ref, []).append((ctx.ended_at, ctx.number))

    # Supplement timelines and R5 intervals from emitted PR changes so pure unit tests
    # work identically with or without explicit pull_contexts.
    emitted_pr_meta: dict[int, dict[str, Any]] = {}
    for idx in (*pr_opened_indices, *pr_merged_indices, *pr_closed_indices):
        pr = items[idx]
        if pr.is_fork_head:
            continue
        branch = _effective_head_ref(pr)
        if not branch or (default_branch is not None and branch == default_branch):
            continue
        pnum = _effective_pull_number(pr)
        if pr.kind == "opened" and pr.detail.get("action") != "reopened":
            pr_opens_by_branch.setdefault(branch, []).append((pr.at, pnum))
        elif pr.kind in ("merged", "closed"):
            pr_ends_by_branch.setdefault(branch, []).append((pr.at, pnum))
        if pnum is not None:
            entry = emitted_pr_meta.setdefault(
                pnum,
                {
                    "number": pnum,
                    "title": pr.title,
                    "head_ref": branch,
                    "created_at": pr.pull_created_at,
                    "ended_at": pr.pull_closed_at,
                    "head_oid": pr.pull_head_oid,
                },
            )
            if pr.title:
                entry["title"] = pr.title
            if pr.kind == "opened" and pr.detail.get("action") != "reopened":
                prev_c = entry["created_at"]
                entry["created_at"] = pr.at if prev_c is None else min(prev_c, pr.at)
            elif pr.pull_created_at is not None and entry["created_at"] is None:
                entry["created_at"] = pr.pull_created_at
            if pr.kind in ("merged", "closed"):
                prev_e = entry["ended_at"]
                entry["ended_at"] = pr.at if prev_e is None else max(prev_e, pr.at)
            elif pr.pull_closed_at is not None and entry["ended_at"] is None:
                entry["ended_at"] = pr.pull_closed_at
            if pr.pull_head_oid is not None and entry["head_oid"] is None:
                entry["head_oid"] = pr.pull_head_oid

    for pnum, meta in emitted_pr_meta.items():
        if pnum in pr_ctx_by_number:
            continue
        created = meta["created_at"]
        if isinstance(created, int):
            pr_ctx_by_number[pnum] = PullContext(
                number=pnum,
                title=meta["title"],
                head_ref=meta["head_ref"],
                created_at=created,
                ended_at=meta["ended_at"],
                head_oid=meta["head_oid"],
            )

    # Deduplicate timeline tuples and sort chronologically.
    for branch, entries in pr_opens_by_branch.items():
        pr_opens_by_branch[branch] = sorted(set(entries), key=lambda pair: (pair[0], pair[1] or 0))
    for branch, entries in pr_ends_by_branch.items():
        pr_ends_by_branch[branch] = sorted(set(entries), key=lambda pair: (pair[0], pair[1] or 0))

    intervals_by_branch: dict[str, list[PullContext]] = {}
    for ctx in pr_ctx_by_number.values():
        intervals_by_branch.setdefault(ctx.head_ref, []).append(ctx)

    def _has_intervening_open(
        branch: str, start_ts: int, end_ts: int, *, exclude_pr: int | None, inclusive_end: bool
    ) -> bool:
        for open_ts, other_num in pr_opens_by_branch.get(branch, ()):
            if exclude_pr is not None and other_num == exclude_pr:
                continue
            if start_ts < open_ts and (open_ts <= end_ts if inclusive_end else open_ts < end_ts):
                return True
        return False

    def _has_intervening_end(
        branch: str, start_ts: int, end_ts: int, *, exclude_pr: int | None, inclusive_end: bool
    ) -> bool:
        for end_t, other_num in pr_ends_by_branch.get(branch, ()):
            if exclude_pr is not None and other_num == exclude_pr:
                continue
            if start_ts < end_t and (end_t <= end_ts if inclusive_end else end_t < end_ts):
                return True
        return False

    # ── Rule R1: Non-draft release -> deduplicated tag-created ────────────────
    release_indices.sort(key=lambda idx: (items[idx].at, items[idx].subject.id, items[idx].tie_key))
    tag_by_name: dict[str, list[int]] = {}
    for t_idx in tag_indices:
        t_name = _effective_tag_name(items[t_idx])
        if t_name:
            tag_by_name.setdefault(t_name, []).append(t_idx)

    for rel_idx in release_indices:
        rel = items[rel_idx]
        if rel.is_draft or rel.detail.get("is_draft") is True:
            continue
        t_name = _effective_tag_name(rel)
        if not t_name:
            continue
        for t_idx in tag_by_name.get(t_name, ()):
            if t_idx not in claimed_by:
                _claim(t_idx, rel_idx)
                break

    # ── Rule R2 Part A: PR merged -> 4-tier merge commit pairing ──────────────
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
            _claim(commit_idx, pr_idx)
        else:
            claimed_commit_oids.add(target_oid)
        for act_idx in activity_by_oid.get(target_oid, ()):
            claimed_activity_indices.add(act_idx)
            folded_indices.add(act_idx)
        items[pr_idx] = _attach_merge_commit(items[pr_idx], target_oid)
        paired_pr_indices.add(pr_idx)

    # Tier 1: Explicit merge_commit_oid on pull-request merged events.
    for pr_idx in pr_merged_indices:
        target_oid = items[pr_idx].merge_commit_oid
        if target_oid:
            _claim_oid_for_pr(pr_idx, target_oid)

    # Index only unclaimed commits after each higher-priority pass. The same head
    # can be merged more than once, so each key retains all candidates in rank order.
    by_parent: dict[str, list[tuple[int, str]]] = {}
    for oid, idx in commit_by_oid.items():
        commit = items[idx]
        if oid not in claimed_commit_oids and len(commit.parent_ids) >= 2:
            by_parent.setdefault(commit.parent_ids[1], []).append((commit.at, oid))
    for candidates in by_parent.values():
        candidates.sort()

    # Tier 2a: Exact second-parent match, even outside the clock-skew window.
    for pr_idx in pr_merged_indices:
        pr = items[pr_idx]
        if pr_idx in paired_pr_indices or not pr.pull_head_oid:
            continue
        candidates = by_parent.get(pr.pull_head_oid)
        if candidates and (matched_oid := _take_nearest(candidates, pr.at)):
            _claim_oid_for_pr(pr_idx, matched_oid)

    # Tier 2b: Index the exact squash suffix once. Keep untrusted digits as text
    # even for the activity fallback, which also checks off-branch subjects.
    by_pull: dict[str, list[tuple[int, str]]] = {}
    subject_numbers: dict[str, str] = {}
    for oid, idx in commit_by_oid.items():
        if oid in claimed_commit_oids:
            continue
        commit = items[idx]
        number = squash_pull_number(commit.title)
        if number:
            subject_numbers[oid] = number
            if commit.on_default_branch:
                by_pull.setdefault(number, []).append((commit.at, oid))
    for candidates in by_pull.values():
        candidates.sort()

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
        candidates = by_pull.get(str(pull_num))
        if candidates and (
            matched_oid := _take_nearest(candidates, pr.at, window_s=SQUASH_PAIR_WINDOW_S)
        ):
            _claim_oid_for_pr(pr_idx, matched_oid)

    # Tier 3: Global minimum-delta matching against remaining unclaimed /activity merge rows.
    # _deduplicate_exact orders standalone changes by timestamp.
    activity_times = [items[idx].at for idx in activity_merge_indices]
    activity_pairs: list[tuple[int, int, str, int, str, str, int, int]] = []
    for pr_idx in pr_merged_indices:
        if pr_idx in paired_pr_indices:
            continue
        pr = items[pr_idx]
        pr_num = _effective_pull_number(pr)
        start = bisect_left(activity_times, pr.at - SQUASH_PAIR_WINDOW_S)
        stop = bisect_right(activity_times, pr.at + SQUASH_PAIR_WINDOW_S)
        for act_idx in activity_merge_indices[start:stop]:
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
            subject_num = subject_numbers.get(act_oid)
            if pr_num is not None and subject_num is not None and subject_num != str(pr_num):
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
        folded_indices.add(act_idx)
        _claim_oid_for_pr(pr_idx, act_oid)

    # Surviving unmatched fallback /activity merges still pair with and subsume their commit.
    for act_idx in activity_merge_indices:
        if act_idx in folded_indices or act_idx in claimed_activity_indices:
            continue
        act = items[act_idx]
        target_oid = act.merge_commit_oid
        if not target_oid:
            continue
        commit_idx = commit_by_oid.get(target_oid)
        if commit_idx is not None and target_oid not in claimed_commit_oids:
            claimed_commit_oids.add(target_oid)
            _claim(commit_idx, act_idx)
        items[act_idx] = _attach_merge_commit(act, target_oid)

    # ── Shared helper for R2 Part B & R4: PR merged/closed -> branch-deleted ──
    def _pair_branch_deletions(target_pr_indices: Sequence[int]) -> None:
        pr_has_delete: set[int] = set()

        # Pass 1: Exact OID match (`before == pull_head_oid` within 24h, small skew allowed).
        exact_pairs: list[tuple[int, int, int, int, int, int]] = []
        for pr_idx in target_pr_indices:
            pr = items[pr_idx]
            if pr.is_fork_head or not pr.pull_head_oid:
                continue
            branch = _effective_head_ref(pr)
            if not branch or (default_branch is not None and branch == default_branch):
                continue
            pnum = _effective_pull_number(pr)
            for bd_idx in branch_deleted_indices:
                if bd_idx in claimed_by:
                    continue
                bd = items[bd_idx]
                if _effective_head_ref(bd) != branch:
                    continue
                if _effective_before_oid(bd) != pr.pull_head_oid:
                    continue
                delta = bd.at - pr.at
                if delta < -SQUASH_PAIR_WINDOW_S or delta > BRANCH_DELETE_EXACT_OID_WINDOW_S:
                    continue
                if delta > 0 and _has_intervening_open(
                    branch, pr.at, bd.at, exclude_pr=pnum, inclusive_end=True
                ):
                    continue
                actor_rank = _actor_match_rank(pr.actor, bd.actor)
                exact_pairs.append((abs(delta), actor_rank, pr.at, pnum or 0, pr_idx, bd_idx))
        exact_pairs.sort()
        for _abs_d, _arank, _pat, _pnum, pr_idx, bd_idx in exact_pairs:
            if pr_idx in pr_has_delete or bd_idx in claimed_by:
                continue
            pr_has_delete.add(pr_idx)
            _claim(bd_idx, pr_idx)

        # Pass 2: Time-window match (`0 <= deleted.at - pr.at <= BRANCH_DELETE_PAIR_WINDOW_S`).
        window_pairs: list[tuple[int, int, int, int, int, int]] = []
        for pr_idx in target_pr_indices:
            if pr_idx in pr_has_delete:
                continue
            pr = items[pr_idx]
            if pr.is_fork_head:
                continue
            branch = _effective_head_ref(pr)
            if not branch or (default_branch is not None and branch == default_branch):
                continue
            pnum = _effective_pull_number(pr)
            for bd_idx in branch_deleted_indices:
                if bd_idx in claimed_by:
                    continue
                bd = items[bd_idx]
                if _effective_head_ref(bd) != branch:
                    continue
                delta = bd.at - pr.at
                if delta < 0 or delta > BRANCH_DELETE_PAIR_WINDOW_S:
                    continue
                if _has_intervening_open(branch, pr.at, bd.at, exclude_pr=pnum, inclusive_end=True):
                    continue
                if _has_intervening_end(branch, pr.at, bd.at, exclude_pr=pnum, inclusive_end=True):
                    continue
                actor_rank = _actor_match_rank(pr.actor, bd.actor)
                window_pairs.append((delta, actor_rank, pr.at, pnum or 0, pr_idx, bd_idx))
        window_pairs.sort()
        for _d, _arank, _pat, _pnum, pr_idx, bd_idx in window_pairs:
            if pr_idx in pr_has_delete or bd_idx in claimed_by:
                continue
            pr_has_delete.add(pr_idx)
            _claim(bd_idx, pr_idx)

    # Rule R2 Part B: PR merged -> post-merge branch-deleted.
    _pair_branch_deletions(pr_merged_indices)

    # ── Rule R3: PR opened -> pre-open branch-created & initial push ──────────
    pr_opened_fresh = [
        idx
        for idx in pr_opened_indices
        if not items[idx].is_fork_head and items[idx].detail.get("action") != "reopened"
    ]
    pr_has_create: set[int] = set()
    create_pairs: list[tuple[int, int, int, int, int, int, int, int]] = []
    for pr_idx in pr_opened_fresh:
        pr = items[pr_idx]
        branch = _effective_head_ref(pr)
        if not branch or (default_branch is not None and branch == default_branch):
            continue
        pnum = _effective_pull_number(pr)
        for bc_idx in branch_created_indices:
            if bc_idx in claimed_by:
                continue
            bc = items[bc_idx]
            if _effective_head_ref(bc) != branch:
                continue
            if pr.pull_closed_at is not None and bc.at > pr.pull_closed_at:
                continue
            delta = pr.at - bc.at
            if delta < -BRANCH_CREATE_SKEW_S or delta > BRANCH_CREATE_PAIR_WINDOW_S:
                continue
            if delta != 0:
                lo, hi = (bc.at, pr.at) if delta > 0 else (pr.at, bc.at)
                if _has_intervening_end(branch, lo, hi, exclude_pr=pnum, inclusive_end=True):
                    continue
                if _has_intervening_open(
                    branch, lo, hi, exclude_pr=pnum, inclusive_end=(delta < 0)
                ):
                    continue
            actor_rank = _actor_match_rank(pr.actor, bc.actor)
            skew_rank = 1 if delta < 0 else 0
            create_pairs.append(
                (skew_rank, actor_rank, abs(delta), pr.at, bc.at, pnum or 0, pr_idx, bc_idx)
            )
    create_pairs.sort()
    for _srank, _arank, _abs_d, _pat, _bcat, _pnum, pr_idx, bc_idx in create_pairs:
        if pr_idx in pr_has_create or bc_idx in claimed_by:
            continue
        pr_has_create.add(pr_idx)
        _claim(bc_idx, pr_idx)

    # Rule R3 Part B: Initial push within +/-SQUASH_PAIR_WINDOW_S of PR opened.
    def _has_earlier_active_open(branch: str, pr_at: int, pr_num: int | None) -> bool:
        for other_open_ts, other_num in pr_opens_by_branch.get(branch, ()):
            if other_num == pr_num:
                continue
            if other_open_ts >= pr_at:
                continue
            # Only blocks if that earlier PR did not already close/merge before pr_at.
            other_closed = any(
                other_open_ts <= end_t <= pr_at and end_num == other_num
                for end_t, end_num in pr_ends_by_branch.get(branch, ())
            )
            if not other_closed:
                return True
        return False

    init_push_pairs: list[tuple[int, int, int, int, int, int]] = []
    for pr_idx in pr_opened_fresh:
        pr = items[pr_idx]
        branch = _effective_head_ref(pr)
        if not branch or (default_branch is not None and branch == default_branch):
            continue
        pnum = _effective_pull_number(pr)
        if _has_earlier_active_open(branch, pr.at, pnum):
            continue
        for push_idx in push_indices:
            if push_idx in claimed_by:
                continue
            push = items[push_idx]
            if _effective_head_ref(push) != branch:
                continue
            if pr.pull_closed_at is not None and push.at > pr.pull_closed_at:
                continue
            delta = abs(push.at - pr.at)
            if delta > SQUASH_PAIR_WINDOW_S:
                continue
            if push.at != pr.at:
                lo, hi = (push.at, pr.at) if push.at < pr.at else (pr.at, push.at)
                if _has_intervening_end(branch, lo, hi, exclude_pr=pnum, inclusive_end=True):
                    continue
                if _has_intervening_open(
                    branch, lo, hi, exclude_pr=pnum, inclusive_end=(push.at > pr.at)
                ):
                    continue
            actor_rank = _actor_match_rank(pr.actor, push.actor)
            init_push_pairs.append((delta, actor_rank, pr.at, pnum or 0, pr_idx, push_idx))
    init_push_pairs.sort()
    for _d, _arank, _pat, _pnum, pr_idx, push_idx in init_push_pairs:
        if push_idx in claimed_by:
            continue
        pr = items[pr_idx]
        pnum = _effective_pull_number(pr)
        if pnum is not None:
            items[push_idx] = _with_detail(
                items[push_idx], {"pull_number": pnum, "pull_title": pr.title}
            )
        _claim(push_idx, pr_idx)

    # ── Rule R4: PR closed (unmerged) -> post-close branch-deleted ────────────
    pr_closed_indices.sort(
        key=lambda idx: (
            items[idx].at,
            _effective_pull_number(items[idx]) or 0,
            items[idx].subject.id,
            items[idx].tie_key,
        )
    )
    _pair_branch_deletions(pr_closed_indices)

    # ── Rule R5: Immediate force-push attachment & open-PR push annotation ────
    fp_pairs: list[tuple[int, int, int, int, int, int]] = []
    for pr_idx in (*pr_opened_fresh, *pr_merged_indices):
        pr = items[pr_idx]
        if pr.is_fork_head:
            continue
        branch = _effective_head_ref(pr)
        if not branch or (default_branch is not None and branch == default_branch):
            continue
        pnum = _effective_pull_number(pr)
        for fp_idx in force_push_indices:
            if fp_idx in claimed_by:
                continue
            fp = items[fp_idx]
            if _effective_head_ref(fp) != branch:
                continue
            delta = abs(fp.at - pr.at)
            if delta > SQUASH_PAIR_WINDOW_S:
                continue
            lo, hi = (pr.at, fp.at) if pr.at <= fp.at else (fp.at, pr.at)
            if _has_intervening_open(branch, lo, hi, exclude_pr=pnum, inclusive_end=False):
                continue
            if _has_intervening_end(branch, lo, hi, exclude_pr=pnum, inclusive_end=False):
                continue
            actor_rank = _actor_match_rank(pr.actor, fp.actor)
            fp_pairs.append((delta, actor_rank, pr.at, pnum or 0, pr_idx, fp_idx))
    fp_pairs.sort()
    for _d, _arank, _pat, _pnum, pr_idx, fp_idx in fp_pairs:
        if fp_idx in claimed_by:
            continue
        pr = items[pr_idx]
        pnum = _effective_pull_number(pr)
        if pnum is not None:
            items[fp_idx] = _with_detail(
                items[fp_idx], {"pull_number": pnum, "pull_title": pr.title}
            )
        _claim(fp_idx, pr_idx)

    # Annotate all remaining unclaimed pushes and force-pushes on active open PRs.
    for ev_idx in (*push_indices, *force_push_indices):
        if ev_idx in claimed_by:
            continue
        ev = items[ev_idx]
        branch = _effective_head_ref(ev)
        if not branch or (default_branch is not None and branch == default_branch):
            continue
        matching_ctxs = [
            ctx
            for ctx in intervals_by_branch.get(branch, ())
            if ctx.created_at <= ev.at <= (ctx.ended_at if ctx.ended_at is not None else now_s)
        ]
        if not matching_ctxs:
            continue
        best = max(matching_ctxs, key=lambda c: (c.created_at, c.number))
        items[ev_idx] = _with_detail(ev, {"pull_number": best.number, "pull_title": best.title})

    # ── Annotate stack metadata on all stack-member PR changes ────────────────
    stack_meta: dict[int, tuple[tuple[int, ...], bool | None, str | None]] = {}
    stack_merges: dict[int, list[int]] = {}
    stack_opens: dict[int, list[int]] = {}

    for idx, change in enumerate(items):
        if change.clumping or change.subject.type != "pull-request":
            continue
        if change.stack_number is None:
            continue
        snum = change.stack_number
        prev_meta = stack_meta.get(snum)
        if prev_meta is None or len(change.stack_pulls) > len(prev_meta[0]):
            stack_meta[snum] = (
                change.stack_pulls,
                change.stack_open,
                change.stack_base_ref or (prev_meta[2] if prev_meta else None),
            )
        pnum = _effective_pull_number(change)
        pulls = stack_meta[snum][0]
        stack_detail: dict[str, Any] = {"stack_number": snum}
        if pulls:
            stack_detail["stack_size"] = len(pulls)
            if pnum is not None and pnum in pulls:
                stack_detail["stack_position"] = pulls.index(pnum) + 1
        items[idx] = _with_detail(change, stack_detail)

        if change.kind == "merged":
            stack_merges.setdefault(snum, []).append(idx)
        elif change.kind == "opened" and change.detail.get("action") != "reopened":
            stack_opens.setdefault(snum, []).append(idx)

    # ── Assign stable deterministic EventRow IDs for all non-folded standalone items ──
    # IDs are computed before grouping so grouped, associated, and raw views share exact IDs.
    event_id_by_idx: dict[int, str] = {}
    used_event_ids: dict[str, int] = {}
    for idx, change in enumerate(items):
        if idx in folded_indices:
            continue
        if change.clumping and idx not in claimed_by:
            continue
        updated_ts = format_utc_timestamp(change.at)
        base_id = f"{change.subject.type}/{change.subject.id}/{change.kind}@{updated_ts}"
        count = used_event_ids.get(base_id, 0) + 1
        used_event_ids[base_id] = count
        event_id_by_idx[idx] = base_id if count == 1 else f"{base_id}~{count}"

    # Helper to build a leaf EventRow for any claimed child index.
    def _build_leaf_event(idx: int) -> EventRow:
        return _make_event_row(items[idx], event_id_by_idx[idx])

    def _ordered_direct_children(parent_idx: int) -> list[int]:
        raw_children = direct_children.get(parent_idx, ())
        return sorted(
            raw_children,
            key=lambda c_idx: (
                _CHILD_KIND_ORDER.get(items[c_idx].kind, 99),
                items[c_idx].at,
                event_id_by_idx[c_idx],
            ),
        )

    # ── Rule R6: Synthesize stack-merged & stack-opened events ────────────────
    stack_claimed_pr_parent: dict[int, EventRow] = {}
    synthesized_stack_rows: list[EventRow] = []
    synthesized_stack_actors: dict[str, tuple[Actor, ...]] = {}
    associated_events: dict[str, tuple[EventRow, ...]] = {}

    def _cluster_indices(
        indices: Sequence[int],
        *,
        window_s: int,
        same_utc_day_all: bool,
        expected_pulls: tuple[int, ...],
    ) -> list[list[int]]:
        # Deduplicate by pull_number keeping the latest timestamp if multiple exist.
        by_pr: dict[int, int] = {}
        extras: list[int] = []
        for i in indices:
            pnum = _effective_pull_number(items[i])
            if pnum is None:
                extras.append(i)
                continue
            prev = by_pr.get(pnum)
            if prev is None or items[i].at > items[prev].at:
                by_pr[pnum] = i
        ordered = sorted(
            [*by_pr.values(), *extras],
            key=lambda i: (items[i].at, _effective_pull_number(items[i]) or 0, i),
        )
        if len(ordered) < 2:
            return []
        if same_utc_day_all and len(expected_pulls) >= 2:
            present_nums = {_effective_pull_number(items[i]) for i in ordered}
            utc_days = {items[i].at // 86_400 for i in ordered}
            if set(expected_pulls).issubset(present_nums) and len(utc_days) == 1:
                return [ordered]
        clusters: list[list[int]] = []
        current: list[int] = [ordered[0]]
        for i in ordered[1:]:
            if items[i].at - items[current[-1]].at <= window_s:
                current.append(i)
            else:
                if len(current) >= 2:
                    clusters.append(current)
                current = [i]
        if len(current) >= 2:
            clusters.append(current)
        return clusters

    def _synthesize_stack_events(
        grouped_by_stack: dict[int, list[int]],
        *,
        stack_kind: str,
        window_s: int,
        allow_same_day_closed: bool,
    ) -> None:
        for snum in sorted(grouped_by_stack):
            pulls, is_open, meta_base = stack_meta.get(snum, ((), None, None))
            same_day_all = allow_same_day_closed and is_open is False and len(pulls) >= 2
            clusters = _cluster_indices(
                grouped_by_stack[snum],
                window_s=window_s,
                same_utc_day_all=same_day_all,
                expected_pulls=pulls,
            )
            pull_order = {pnum: pos for pos, pnum in enumerate(pulls)}
            for cluster in clusters:
                ordered_cluster = sorted(
                    cluster,
                    key=lambda i: (
                        pull_order.get(_effective_pull_number(items[i]) or -1, len(pulls)),
                        items[i].at,
                        _effective_pull_number(items[i]) or 0,
                    ),
                )
                cluster_changes = [items[i] for i in ordered_cluster]
                stack_at = max(c.at for c in cluster_changes)
                updated_ts = format_utc_timestamp(stack_at)
                base_id = f"pull-stack/{snum}/{stack_kind}@{updated_ts}"
                count = used_event_ids.get(base_id, 0) + 1
                used_event_ids[base_id] = count
                stack_id = base_id if count == 1 else f"{base_id}~{count}"

                top_pr = cluster_changes[-1]
                stack_title = f"Stack #{snum}: {top_pr.title}" if top_pr.title else f"Stack #{snum}"
                pr_numbers = [
                    pnum for c in cluster_changes if (pnum := _effective_pull_number(c)) is not None
                ]
                base_ref = meta_base or next(
                    (c.pull_base_ref for c in cluster_changes if c.pull_base_ref), None
                )
                complete_stack = len(pulls) >= 2 and set(pulls).issubset(set(pr_numbers))
                stack_detail: dict[str, Any] = {
                    "stack_number": snum,
                    "pr_count": len(ordered_cluster),
                    "pr_numbers": pr_numbers,
                    "complete_stack": complete_stack,
                }
                if base_ref is not None:
                    stack_detail["base_ref"] = base_ref
                if pulls:
                    stack_detail["stack_size"] = len(pulls)
                comment_counts = [
                    c.comments_count for c in cluster_changes if c.comments_count is not None
                ]
                if comment_counts:
                    stack_detail["comments_count"] = sum(comment_counts)

                # Flatten member PRs first (bottom-to-top), followed by transitive children
                # grouped by kind priority (merge commits / branch creations before deletions).
                member_rows = [_build_leaf_event(i) for i in ordered_cluster]
                transitive_children: list[tuple[int, int, int, EventRow]] = []
                for pr_pos, pr_idx in enumerate(ordered_cluster):
                    for child_pos, child_idx in enumerate(_ordered_direct_children(pr_idx)):
                        c_kind_ord = _CHILD_KIND_ORDER.get(items[child_idx].kind, 99)
                        transitive_children.append(
                            (c_kind_ord, pr_pos, child_pos, _build_leaf_event(child_idx))
                        )
                transitive_children.sort(key=lambda tup: (tup[0], tup[1], tup[2]))
                full_assoc = (
                    *member_rows,
                    *(child_row for *_k, child_row in transitive_children),
                )

                desc = describe_event_verb(stack_kind, stack_detail)
                inline_assoc = full_assoc[:max_inline_associated]
                stack_actor = _pick_stack_actor(cluster_changes)
                stack_row = EventRow(
                    type="event",
                    id=stack_id,
                    href=f"/stack/{snum}",
                    title=stack_title,
                    updated_at=updated_ts,
                    actor=stack_actor,
                    kind=stack_kind,
                    subject=Reference(type="pull-stack", id=str(snum)),
                    tier=desc.tier,
                    verb=desc.verb,
                    detail=stack_detail,
                    changes=_sum_change_totals(cluster_changes),
                    associated_count=len(full_assoc),
                    associated=inline_assoc,
                    associated_truncated=len(full_assoc) > len(inline_assoc),
                )
                synthesized_stack_rows.append(stack_row)
                associated_events[stack_row.id] = full_assoc
                synthesized_stack_actors[stack_row.id] = _unique_actors(cluster_changes)
                for pr_idx in ordered_cluster:
                    stack_claimed_pr_parent[pr_idx] = stack_row

    _synthesize_stack_events(
        stack_merges,
        stack_kind="stack-merged",
        window_s=STACK_LAND_WINDOW_S,
        allow_same_day_closed=True,
    )
    _synthesize_stack_events(
        stack_opens,
        stack_kind="stack-opened",
        window_s=STACK_OPEN_WINDOW_S,
        allow_same_day_closed=False,
    )

    # ── Assemble grouped events, grouped clumping, raw events, and raw clumping ─
    # Build top-level parent EventRow lookup first so raw provenance links point to exact parents.
    parent_event_by_idx: dict[int, EventRow] = {}
    grouped_events: list[EventRow] = list(synthesized_stack_rows)
    grouped_event_actors: dict[str, tuple[Actor, ...]] = dict(synthesized_stack_actors)

    for idx, change in enumerate(items):
        if idx in folded_indices or change.clumping:
            continue
        # Still record standalone parent EventRow metadata for PRs claimed by a stack so
        # their direct children (commits, branch deletions) point to `via #<N>`.
        if idx in stack_claimed_pr_parent:
            parent_event_by_idx[idx] = _build_leaf_event(idx)
            continue
        if idx in claimed_by:
            continue
        child_indices = _ordered_direct_children(idx)
        full_assoc = tuple(_build_leaf_event(c_idx) for c_idx in child_indices)
        row = _make_event_row(
            change,
            event_id_by_idx[idx],
            full_associated=full_assoc,
            max_inline_associated=max_inline_associated,
        )
        parent_event_by_idx[idx] = row
        grouped_events.append(row)
        grouped_event_actors[row.id] = () if row.actor is None else (row.actor,)
        if full_assoc:
            associated_events[row.id] = full_assoc

    grouped_clumping = tuple(
        change
        for idx, change in enumerate(items)
        if change.clumping and idx not in folded_indices and idx not in claimed_by
    )

    raw_events: list[EventRow] = []
    raw_clumping_list: list[UpdateChange] = []
    for idx, change in enumerate(items):
        if idx in folded_indices:
            continue
        parent_row: EventRow | None = None
        if idx in claimed_by:
            parent_row = parent_event_by_idx.get(claimed_by[idx])
        elif idx in stack_claimed_pr_parent:
            parent_row = stack_claimed_pr_parent[idx]

        if change.clumping:
            if parent_row is not None:
                raw_clumping_list.append(
                    _with_detail(change, {"parent_event": _parent_event_ref(parent_row)})
                )
            else:
                raw_clumping_list.append(change)
            continue

        extra = {"parent_event": _parent_event_ref(parent_row)} if parent_row is not None else None
        raw_events.append(_make_event_row(change, event_id_by_idx[idx], extra_detail=extra))

    return SubsumedStream(
        grouped_clumping=grouped_clumping,
        grouped_events=tuple(grouped_events),
        grouped_event_actors=grouped_event_actors,
        associated_events=associated_events,
        raw_clumping=tuple(raw_clumping_list),
        raw_events=tuple(raw_events),
    )


__all__ = [
    "BRANCH_CREATE_PAIR_WINDOW_S",
    "BRANCH_CREATE_SKEW_S",
    "BRANCH_DELETE_EXACT_OID_WINDOW_S",
    "BRANCH_DELETE_PAIR_WINDOW_S",
    "SQUASH_PAIR_WINDOW_S",
    "STACK_LAND_WINDOW_S",
    "STACK_OPEN_WINDOW_S",
    "SubsumedStream",
    "apply_subsumption",
    "squash_pull_number",
]
