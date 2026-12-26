"""Whether a cached GitHub issue record still describes the issue on GitHub.

Parallel to :mod:`.pull_freshness`: checks an :class:`~.issue_record.IssueRecord`
against the Issues catalog checkpoint and row read together in one read-only SQLite
transaction (:func:`~.issue_catalog.issue_catalog_member`):

- **changed**: the catalog row's ``updated_at`` is newer than ``record.issue.updated_at``.
- **current**: the row is not changed, the Issues catalog scan (or shared list probe)
  ran within ``window_s`` (or within ``SCAN_GRACE_S`` while a scan runs), and the record
  is of this build's :data:`ISSUE_RECORD_PROJECTION`.
- **unverified**: anything else, decided by the record's own ``fetched_at`` window.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Literal

from metabrowser.builtin_plugins.github.issue_record import ISSUE_RECORD_PROJECTION
from metabrowser.builtin_plugins.github.pull_freshness import SCAN_GRACE_S, VerifiedBy
from metabrowser.mirror_refresh import FRESHNESS_WINDOW_S

if TYPE_CHECKING:
    from metabrowser.builtin_plugins.github.issue_catalog import IssueCatalogState
    from metabrowser.builtin_plugins.github.issue_list import IssueListRow
    from metabrowser.builtin_plugins.github.issue_record import IssueRecord

type IssueVerdict = Literal["current", "changed", "unverified"]


def _parse(stamp: str) -> datetime:
    return datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class IssueRecordFreshness:
    """Catalog freshness verdict for one cached issue record."""

    verdict: IssueVerdict
    verified_at: str
    verified_by: VerifiedBy
    changed_row: str | None = None


def issue_record_freshness(
    record: IssueRecord,
    catalog: IssueCatalogState | None,
    row: IssueListRow | None,
    *,
    now: datetime,
    window_s: float = FRESHNESS_WINDOW_S,
    scanning: bool = False,
    checked_at: str | None = None,
) -> IssueRecordFreshness:
    """Compute the catalog freshness verdict for *record*."""

    usable = (
        catalog is not None
        and row is not None
        and row.number == record.number
        and catalog.source == record.source
        and catalog.reader == record.reader
    )
    if usable and row is not None and catalog is not None:
        if row.updated_at > record.issue.updated_at:
            return IssueRecordFreshness(
                verdict="changed",
                verified_at=record.fetched_at,
                verified_by="fetch",
                changed_row=row.updated_at,
            )
        checked = max(catalog.fetched_at, checked_at or catalog.fetched_at)
        age = now - _parse(checked)
        window = timedelta(seconds=window_s)
        recent = age <= window or (scanning and age <= window + timedelta(seconds=SCAN_GRACE_S))
        if recent and record.projection_version >= ISSUE_RECORD_PROJECTION and record.enriched:
            return IssueRecordFreshness(
                verdict="current",
                verified_at=max(record.fetched_at, checked),
                verified_by="catalog",
            )
    return IssueRecordFreshness(
        verdict="unverified",
        verified_at=record.fetched_at,
        verified_by="fetch",
    )


__all__ = [
    "IssueRecordFreshness",
    "IssueVerdict",
    "issue_record_freshness",
]
