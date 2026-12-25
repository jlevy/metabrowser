"""Closed Pydantic v2 wire models for the unified ``/api/updates`` activity composer.

Reuses the shared object-model primitives from :mod:`metabrowser.objects.common`
(``ObjectHeader``, ``Reference``, ``Actor``, ``ChangeTotals``, fixed-width UTC-second
timestamps, and the five-key collection envelope convention) without loading schema
libraries.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from metabrowser.objects.common import (
    Actor,
    ChangeTotals,
    ObjectHeader,
    ObjectTypeToken,
    Reference,
    UtcTimestamp,
    collection_envelope,
    parse_utc_timestamp,
)

# Canonical kind vocabulary for unified activity events and clumped updates.
# Plugin sources may declare additional lowercase hyphenated tokens through
# ``UpdateSource.kinds``.
CANONICAL_UPDATE_KINDS: Final[frozenset[str]] = frozenset(
    {
        # Commits and branch pushes
        "commit",
        "push",
        # Pull requests
        "opened",
        "merged",
        "closed",
        "approved",
        "changes-requested",
        "comment",
        # Branches and tags
        "branch-created",
        "branch-deleted",
        "force-push",
        "ref-moved",
        "tag-created",
        # Releases
        "release",
        # Issues
        "issue-opened",
        "issue-closed",
        "issue-comment",
        # Working-tree / filesystem updates
        "file-modified",
    }
)

# A source's coverage: ``pending`` while its data is on its way, and ``held`` when an ask
# for it would be refused now (a GitHub refresh hold, whose reason is the coverage's).
type SourceState = Literal["ready", "pending", "held", "stale", "failed", "unsupported"]


class UpdatesWindow(StrEnum):
    """Time window accepted by ``GET /api/updates``."""

    h24 = "24h"
    d7 = "7d"
    d30 = "30d"
    d90 = "90d"
    y1 = "1y"
    all = "all"


class UpdatesScope(StrEnum):
    """Branch scope accepted by ``GET /api/updates``."""

    default = "default"
    all = "all"


# Duration in seconds for each bounded window (matches ``git/pulse.py`` window geometry).
WINDOW_SECONDS: Final[dict[UpdatesWindow, int | None]] = {
    UpdatesWindow.h24: 24 * 3_600,
    UpdatesWindow.d7: 7 * 86_400,
    UpdatesWindow.d30: 30 * 86_400,
    UpdatesWindow.d90: 90 * 86_400,
    UpdatesWindow.y1: 52 * 7 * 86_400,
    UpdatesWindow.all: None,
}


class _UpdatesModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SourceCoverage(_UpdatesModel):
    """Per-source readiness and coverage bound reported beside every feed response."""

    id: ObjectTypeToken
    state: SourceState
    covers_since: UtcTimestamp | None = None
    reason: str | None = None


class UpdatesBucket(_UpdatesModel):
    """Half-open UTC time bucket ``[start, end)`` for histogram drill-down filtering."""

    start: UtcTimestamp
    end: UtcTimestamp

    @model_validator(mode="after")
    def _validate_order(self) -> UpdatesBucket:
        if parse_utc_timestamp(self.start) >= parse_utc_timestamp(self.end):
            raise ValueError("bucket start must be strictly earlier than bucket end")
        return self


def _is_none(value: object) -> bool:
    return value is None


class EventRow(_UpdatesModel):
    """One standalone ``Event/v1`` activity row carrying the six canonical object header fields."""

    type: Literal["event"] = "event"
    id: str
    href: str = Field(min_length=1)
    title: str
    updated_at: UtcTimestamp
    actor: Actor | None = None
    kind: ObjectTypeToken
    subject: Reference
    detail: dict[str, Any] = Field(default_factory=dict)
    changes: ChangeTotals | None = Field(default=None, exclude_if=_is_none)

    def reference(self, *, parent: Reference | None = None) -> Reference:
        """Return the minimal :class:`Reference` addressing this event."""
        return Reference(type=self.type, id=self.id, parent=parent)


class UpdateRow(_UpdatesModel):
    """One UTC-span-bounded clumped ``Update/v1`` activity row."""

    type: Literal["update"] = "update"
    id: str
    href: str = Field(min_length=1)
    title: str
    updated_at: UtcTimestamp
    actor: Actor | None = None
    subject: Reference
    since: UtcTimestamp
    until: UtcTimestamp
    open: bool
    counts: dict[str, int]
    members: tuple[Reference, ...] = ()
    members_truncated: bool = False
    changes: ChangeTotals | None = Field(default=None, exclude_if=_is_none)

    def reference(self, *, parent: Reference | None = None) -> Reference:
        """Return the minimal :class:`Reference` addressing this update."""
        return Reference(type=self.type, id=self.id, parent=parent)

    @model_validator(mode="after")
    def _validate_invariants(self) -> UpdateRow:
        since_dt = parse_utc_timestamp(self.since)
        until_dt = parse_utc_timestamp(self.until)
        if since_dt > until_dt:
            raise ValueError("update since must not be after until")
        if self.updated_at != self.until:
            raise ValueError("update updated_at must equal until")
        if not self.counts:
            raise ValueError("update counts must be non-empty")
        for key, count in self.counts.items():
            if not key or count <= 0:
                raise ValueError(f"update count for {key!r} must be positive")
        return self


type UpdatesRow = Annotated[EventRow | UpdateRow, Field(discriminator="type")]


class UpdatesResponse(_UpdatesModel):
    """Response envelope for ``GET /api/updates`` following the five-key collection convention."""

    rows: tuple[UpdatesRow, ...] = ()
    next_after: str | None = None
    complete: bool
    truncated: bool
    generation: str = Field(min_length=1)
    is_repo: bool
    window: UpdatesWindow
    scope: UpdatesScope
    sources: tuple[SourceCoverage, ...] = ()
    counts_by_kind: dict[str, int] = Field(default_factory=dict)
    bucket: UpdatesBucket | None = None

    def to_wire(self) -> dict[str, Any]:
        """Serialize through :func:`~metabrowser.objects.common.collection_envelope`."""
        return collection_envelope(
            rows=[row.model_dump(mode="json") for row in self.rows],
            next_after=self.next_after,
            complete=self.complete,
            truncated=self.truncated,
            generation=self.generation,
            extra={
                "is_repo": self.is_repo,
                "window": self.window.value,
                "scope": self.scope.value,
                "sources": [source.model_dump(mode="json") for source in self.sources],
                "counts_by_kind": dict(self.counts_by_kind),
                "bucket": None if self.bucket is None else self.bucket.model_dump(mode="json"),
            },
        )


class UpdateItemResponse(_UpdatesModel):
    """Response envelope for ``GET /api/updates/item`` resolving one event or update."""

    is_repo: bool
    generation: str = Field(min_length=1)
    item: UpdatesRow
    member_summaries: tuple[ObjectHeader, ...] = ()


__all__ = [
    "CANONICAL_UPDATE_KINDS",
    "WINDOW_SECONDS",
    "Actor",
    "ChangeTotals",
    "EventRow",
    "ObjectHeader",
    "Reference",
    "SourceCoverage",
    "SourceState",
    "UpdateItemResponse",
    "UpdateRow",
    "UpdatesBucket",
    "UpdatesResponse",
    "UpdatesRow",
    "UpdatesScope",
    "UpdatesWindow",
]
