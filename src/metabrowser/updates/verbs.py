"""Single-source event taxonomy, elevation tiers, and verb/badge descriptors.

Every canonical activity kind maps through :func:`describe_event_verb` to:

* a past-tense inline verb phrase (e.g. ``"landed stack"``, ``"merged"``, ``"tagged"``),
* a compact semantic verb badge label (e.g. ``"Stack landed"``, ``"Merged"``, ``"Tagged"``),
* a semantic tone token mapped to host design tokens, and
* an elevation tier (``1`` high-level workflow milestone, ``2`` standalone Git change,
  ``3`` low-level ref or file lifecycle event).

Titles always name the clean subject; verbs live solely here.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final, Literal

type EventTier = Literal[1, 2, 3]
type EventTone = Literal["neutral", "success", "warning", "danger", "info", "merged"]


@dataclass(frozen=True, slots=True)
class EventVerbDescriptor:
    """Resolved inline verb, compact badge, semantic tone, and tier for one event kind."""

    verb: str
    badge: str
    tone: EventTone
    tier: EventTier


# Base descriptors for every token in ``CANONICAL_UPDATE_KINDS`` (refinements from
# structured ``detail`` attributes are applied inside ``describe_event_verb``).
CANONICAL_EVENT_VERBS: Final[dict[str, EventVerbDescriptor]] = {
    # Tier 1: High-level workflow milestones
    "stack-merged": EventVerbDescriptor(
        verb="landed stack", badge="Stack landed", tone="merged", tier=1
    ),
    "stack-opened": EventVerbDescriptor(
        verb="opened stack", badge="Stack opened", tone="success", tier=1
    ),
    "release": EventVerbDescriptor(
        verb="published release", badge="Released", tone="success", tier=1
    ),
    "merged": EventVerbDescriptor(verb="merged", badge="Merged", tone="merged", tier=1),
    "opened": EventVerbDescriptor(verb="opened", badge="Opened", tone="success", tier=1),
    "ready-for-review": EventVerbDescriptor(
        verb="marked ready for review", badge="Ready", tone="success", tier=1
    ),
    "closed": EventVerbDescriptor(verb="closed", badge="Closed", tone="danger", tier=1),
    "approved": EventVerbDescriptor(verb="approved", badge="Approved", tone="success", tier=1),
    "changes-requested": EventVerbDescriptor(
        verb="requested changes on", badge="Changes requested", tone="danger", tier=1
    ),
    "comment": EventVerbDescriptor(verb="commented on", badge="Commented", tone="neutral", tier=1),
    "issue-opened": EventVerbDescriptor(
        verb="opened issue", badge="Issue opened", tone="success", tier=1
    ),
    "issue-closed": EventVerbDescriptor(
        verb="closed issue", badge="Issue closed", tone="merged", tier=1
    ),
    "issue-comment": EventVerbDescriptor(
        verb="commented on issue", badge="Commented", tone="neutral", tier=1
    ),
    # Tier 2: Standalone Git changes
    "commit": EventVerbDescriptor(verb="committed", badge="Committed", tone="neutral", tier=2),
    "push": EventVerbDescriptor(verb="pushed to", badge="Pushed", tone="info", tier=2),
    "tag-created": EventVerbDescriptor(verb="tagged", badge="Tagged", tone="info", tier=2),
    # Tier 3: Low-level ref and file lifecycle events
    "branch-created": EventVerbDescriptor(
        verb="created branch", badge="Branch created", tone="info", tier=3
    ),
    "branch-deleted": EventVerbDescriptor(
        verb="deleted branch", badge="Branch deleted", tone="warning", tier=3
    ),
    "force-push": EventVerbDescriptor(
        verb="force-pushed", badge="Force-pushed", tone="warning", tier=3
    ),
    "ref-moved": EventVerbDescriptor(
        verb="updated branch", badge="Branch updated", tone="neutral", tier=3
    ),
    "file-modified": EventVerbDescriptor(verb="modified", badge="Modified", tone="neutral", tier=3),
}


def describe_event_verb(kind: str, detail: Mapping[str, Any] | None = None) -> EventVerbDescriptor:
    """Return the canonical :class:`EventVerbDescriptor` for *kind* refined by *detail*."""
    info = detail if detail is not None else {}

    if kind == "release":
        if info.get("is_prerelease") is True:
            return EventVerbDescriptor(
                verb="published pre-release", badge="Pre-release", tone="success", tier=1
            )
        return CANONICAL_EVENT_VERBS["release"]

    if kind == "opened":
        if info.get("action") == "reopened":
            return EventVerbDescriptor(verb="reopened", badge="Reopened", tone="success", tier=1)
        if info.get("draft") is True:
            return EventVerbDescriptor(verb="opened draft", badge="Draft", tone="neutral", tier=1)
        return CANONICAL_EVENT_VERBS["opened"]

    if kind == "issue-opened":
        if info.get("action") == "reopened":
            return EventVerbDescriptor(
                verb="reopened issue", badge="Reopened", tone="success", tier=1
            )
        return CANONICAL_EVENT_VERBS["issue-opened"]

    if kind == "issue-closed":
        reason = info.get("state_reason")
        if isinstance(reason, str):
            normalized = reason.strip().lower()
            if normalized == "completed":
                return EventVerbDescriptor(
                    verb="completed issue", badge="Completed", tone="merged", tier=1
                )
            if normalized in ("not_planned", "duplicate"):
                return EventVerbDescriptor(
                    verb="closed issue (not planned)",
                    badge="Not planned",
                    tone="neutral",
                    tier=1,
                )
        return CANONICAL_EVENT_VERBS["issue-closed"]

    if kind == "commit":
        if info.get("is_merge") is True:
            return EventVerbDescriptor(
                verb="merged commit", badge="Committed", tone="neutral", tier=2
            )
        return CANONICAL_EVENT_VERBS["commit"]

    base = CANONICAL_EVENT_VERBS.get(kind)
    if base is not None:
        return base

    # Fallback for custom plugin-declared kind tokens.
    words = kind.replace("-", " ").strip() or "updated"
    return EventVerbDescriptor(
        verb=words,
        badge=words[0].upper() + words[1:],
        tone="neutral",
        tier=2,
    )


def kind_tier(kind: str) -> EventTier:
    """Return the elevation tier (``1``, ``2``, or ``3``) for *kind*."""
    return describe_event_verb(kind).tier


__all__ = [
    "CANONICAL_EVENT_VERBS",
    "EventTier",
    "EventTone",
    "EventVerbDescriptor",
    "describe_event_verb",
    "kind_tier",
]
