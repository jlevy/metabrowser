"""Where a pull request's operational status is kept, and how its last read ended.

A status (:class:`~.pull_status.PullStatus`) is a row of the repository's catalog
database, in a table of its own (:func:`~.pull_catalog.write_pull_status`), so a status
that changes with every check moves no catalog row, fingerprint, core, or window
generation. The checks of the same head (:class:`~.pull_status.PullChecks`) are stored
as a Tier 2 blob through :class:`~metabrowser.cache.provider_blobs.ProviderBlobStore`
(``blob_meta.kind = 'pull_checks'``), atomically verified against ``pull_status`` inside
one SQLite WAL ``BEGIN IMMEDIATE`` transaction. How the latest read ended lives in
``pull_ops`` (``kind = 'status_refresh'``, :class:`StatusOutcome`), and what the probes
of the head's checks last saw lives in ``pull_ops`` (``kind = 'check_probes'``,
:class:`CheckProbes`). All four live in the source's provider store
(:func:`~metabrowser.cache.paths.source_pulls_directory`), so clearing the cache clears
them (:func:`~.pull_record.clear_pulls`), and none of them touches
``checkpoint.revision`` or acquires any source-alias lock.
"""

from __future__ import annotations

import sqlite3
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Annotated, Final

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from metabrowser.builtin_plugins.github.pull_catalog import (
    NewerCatalogError,
    OpRow,
    UnknownCatalogError,
    catalog_blob_store,
    read_pull_op,
    read_pull_status,
    select_pull_status,
    update_pull_op,
)
from metabrowser.builtin_plugins.github.pull_record import (
    MAX_PULL_REFRESH_BYTES,
    PullRefreshStamp,
    Reader,
    Sha,
    Timestamp,
)
from metabrowser.builtin_plugins.github.pull_status import PullChecks, PullStatus, counted_list
from metabrowser.cache.provider_blobs import BlobMeta

# The most a checks blob may be, written or read. Measured 2026-11-26 on this repository's
# pull requests #380, #498, #508, and #872, 15 to 35 checks each as GitHub Actions names
# them: a written check took 261 to 270 bytes, so the most a list holds,
# ``MAX_CHECK_ITEMS`` (400) checks, is about 110 KB. A mebibyte is nine times that, for
# checks with longer names, links, and descriptions; a list that would pass it is cut
# from the end until it fits, and marked ``truncated``, so every blob written reads back.
MAX_PULL_CHECKS_BYTES: Final = 1024 * 1024
PULL_CHECKS_BLOB_KIND: Final = "pull_checks"
STATUS_REFRESH_OP_KIND: Final = "status_refresh"
CHECK_PROBES_OP_KIND: Final = "check_probes"

# Outcomes whose catalog refused writes (e.g. a newer/unknown catalog that must remain
# byte-for-byte untouched), remembered boundedly in-process so ``kept_status`` still
# reports why the read failed until cache-clear or restart.
_UNWRITTEN_OUTCOMES: OrderedDict[tuple[str, str, int], StatusOutcome] = OrderedDict()
_MAX_UNWRITTEN_OUTCOMES: Final = 64


def _clear_unwritten_for_source(home: str, slug: str) -> None:
    for key in [k for k in _UNWRITTEN_OUTCOMES if k[0] == home and k[1] == slug]:
        _UNWRITTEN_OUTCOMES.pop(key, None)


def _remember_unwritten_outcome(home: Path, slug: str, number: int, outcome: StatusOutcome) -> bool:
    key = (str(home), slug, number)
    held = _UNWRITTEN_OUTCOMES.get(key)
    if held is not None and held.started_at > outcome.started_at:
        return False
    _UNWRITTEN_OUTCOMES[key] = outcome
    _UNWRITTEN_OUTCOMES.move_to_end(key)
    while len(_UNWRITTEN_OUTCOMES) > _MAX_UNWRITTEN_OUTCOMES:
        _UNWRITTEN_OUTCOMES.popitem(last=False)
    return True


def _fitted(checks: PullChecks) -> bytes:
    """*checks* serialized within :data:`MAX_PULL_CHECKS_BYTES`, cut from the end to fit."""

    data = checks.model_dump_json().encode("utf-8")
    if len(data) <= MAX_PULL_CHECKS_BYTES:
        return data
    # The longest prefix of the items that fits, by bisection: at most nine serializations.
    low, high = 0, len(checks.items)
    while low < high:
        middle = (low + high + 1) // 2
        trial = checks.model_copy(update={"items": checks.items[:middle], "truncated": True})
        if len(trial.model_dump_json().encode("utf-8")) <= MAX_PULL_CHECKS_BYTES:
            low = middle
        else:
            high = middle - 1
    cut = checks.model_copy(update={"items": checks.items[:low], "truncated": True})
    return cut.model_dump_json().encode("utf-8")


def read_pull_checks(home: Path, slug: str, number: int) -> PullChecks | None:
    """The kept checks of pull request *number*, or ``None``. Blocking and bounded.

    A blob that is missing, too large, malformed, fails SHA-256 verification, is outside
    the model, or belongs to another number is no checks; the next status read replaces it.
    """

    found = catalog_blob_store(home, slug).read_bytes(
        PULL_CHECKS_BLOB_KIND,
        str(number),
        max_bytes=MAX_PULL_CHECKS_BYTES,
        shared="refuse",
    )
    if found.status != "ok" or found.data is None:
        return None
    try:
        checks = PullChecks.model_validate_json(found.data)
    except ValueError:
        return None
    return checks if checks.number == number else None


def write_pull_checks(home: Path, slug: str, checks: PullChecks) -> bool:
    """Keep *checks* when the status kept in ``pull_status`` names them; whether it did.

    Write the status first (:func:`~.pull_catalog.write_pull_status`). The Model 3 commit
    verifies ``pull_status`` inside the same SQLite WAL ``BEGIN IMMEDIATE`` transaction as
    ``blob_meta('pull_checks', number)``, so the blob pointer and ``pull_status.listed_at``
    always agree whatever order reads finish in.
    """

    data = _fitted(checks)

    def matches_kept_status(db: sqlite3.Connection, _current: BlobMeta | None) -> bool:
        status = select_pull_status(db, checks.number)
        return status is not None and (status.head, status.checks.listed_at) == (
            checks.head,
            checks.observed_at,
        )

    committed, _ = catalog_blob_store(home, slug).put(
        PULL_CHECKS_BLOB_KIND,
        str(checks.number),
        data,
        revision=checks.observed_at,
        reader="",
        observed_at=checks.observed_at,
        precondition=matches_kept_status,
    )
    return committed


class StatusOutcome(PullRefreshStamp):
    """How one read of a pull request's status ended, and ``started_at``, when it began.

    ``at`` is when GitHub answered a read that succeeded, its status's ``observed_at``, and
    when one that failed gave up.
    """

    started_at: Timestamp

    @field_validator("started_at")
    @classmethod
    def _a_real_start(cls, value: str) -> str:
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
        return value


def _parse_outcome(body: str) -> StatusOutcome | None:
    if len(body.encode("utf-8")) > MAX_PULL_REFRESH_BYTES:
        return None
    import json

    from metabrowser.builtin_plugins.github.pull_record import normalize_persisted_stamp_outcome

    try:
        return StatusOutcome.model_validate(normalize_persisted_stamp_outcome(json.loads(body)))
    except ValueError:
        return None


def write_status_outcome(home: Path, slug: str, number: int, outcome: StatusOutcome) -> bool:
    """Keep how a read of pull request *number*'s status ended in ``pull_ops``.

    Serializes via SQLite WAL ``BEGIN IMMEDIATE``: an attempt that began earlier and failed
    later never replaces the outcome of one that began after it (by ``started_at``). When
    the catalog belongs to a newer or unknown Metabrowser release and cannot be touched,
    remembers the outcome boundedly in-process so ``kept_status`` still reports why.
    """

    body = outcome.model_dump_json()

    def update(_db: sqlite3.Connection, held_row: OpRow | None) -> tuple[str | None, bool]:
        kept = _parse_outcome(held_row.body) if held_row is not None else None
        if kept is not None and kept.started_at > outcome.started_at:
            return None, False
        return body, True

    try:
        _, wrote = update_pull_op(home, slug, STATUS_REFRESH_OP_KIND, number, update)
    except (NewerCatalogError, UnknownCatalogError):
        return _remember_unwritten_outcome(home, slug, number, outcome)
    if wrote:
        _UNWRITTEN_OUTCOMES.pop((str(home), slug, number), None)
    return wrote


def read_status_outcome(home: Path, slug: str, number: int) -> StatusOutcome | None:
    """How the latest read of the status ended, or ``None`` when no usable stamp is kept."""

    row = read_pull_op(home, slug, STATUS_REFRESH_OP_KIND, number)
    durable = _parse_outcome(row.body) if row is not None else None
    memory = _UNWRITTEN_OUTCOMES.get((str(home), slug, number))
    if memory is None:
        return durable
    if durable is None or memory.started_at >= durable.started_at:
        return memory
    return durable


class ProbedPage(BaseModel):
    """What the last conditional read of one checks page found.

    ``etag`` is GitHub's for that answer, sent with the next read, or ``None`` when it sent
    none; ``digest`` is a SHA-256 of what a status keeps of the page, each check's name,
    state, and links (:func:`.pulls.probe_pull_request`), so a ``200`` that changed none of
    it is no change.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    etag: Annotated[str, StringConstraints(max_length=300)] | None
    digest: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class CheckProbes(BaseModel):
    """What the probes of one head's checks last saw, as *reader*, at ``seen_at``.

    The status is read with GraphQL, which has no ETag, so the conditional reads that find
    a change for free, the first pages of the head's check runs and of its combined status,
    keep their own: the first probe of a head asks each page once unconditionally, a
    ``200`` that seeds the baseline and is counted as a change, and every later probe is
    conditional on it. ``refused`` says GitHub would not answer one of the pages for this
    head and reader, as a token without checks access is refused, so its checks are not
    probed and the status is read on the window's clock instead.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    number: int = Field(ge=1)
    head: Sha
    reader: Reader
    seen_at: Timestamp
    pages: dict[Annotated[str, StringConstraints(max_length=512)], ProbedPage] = Field(max_length=2)
    refused: bool = False


# The most a probes row may be: two pages, each a path of at most 512 characters, an ETag
# of at most 300, and a 64-digit digest, with a head, a reader, and their keys, comes to
# under 2.5 KB; 4 KiB is the bound, written and read.
MAX_CHECK_PROBES_BYTES: Final = 4096


def _parse_probes(body: str, number: int) -> CheckProbes | None:
    if len(body.encode("utf-8")) > MAX_CHECK_PROBES_BYTES:
        return None
    try:
        probes = CheckProbes.model_validate_json(body)
    except ValueError:
        return None
    return probes if probes.number == number else None


def read_check_probes(home: Path, slug: str, number: int) -> CheckProbes | None:
    """What the probes of pull request *number*'s checks last saw, or ``None``. Blocking.

    A row that is missing, too large, malformed, or of another number is none, and the
    next probe seeds a baseline again.
    """

    row = read_pull_op(home, slug, CHECK_PROBES_OP_KIND, number)
    return None if row is None else _parse_probes(row.body, number)


def write_check_probes(home: Path, slug: str, probes: CheckProbes) -> bool:
    """Keep *probes* in ``pull_ops`` unless what a later probe saw is kept; whether it did."""

    body = probes.model_dump_json()
    if len(body.encode("utf-8")) > MAX_CHECK_PROBES_BYTES:
        raise ValueError("what a probe saw is larger than its file may be")

    def update(_db: sqlite3.Connection, held_row: OpRow | None) -> tuple[str | None, bool]:
        kept = _parse_probes(held_row.body, probes.number) if held_row is not None else None
        if kept is not None and kept.seen_at > probes.seen_at:
            return None, False
        return body, True

    _, wrote = update_pull_op(home, slug, CHECK_PROBES_OP_KIND, probes.number, update)
    return wrote


@dataclass(frozen=True, slots=True)
class KeptStatus:
    """What is kept of a pull request's operational status.

    ``unavailable`` is why the latest read failed, when it did: the status and checks are
    then the ones an earlier read kept, or ``None``.
    """

    status: PullStatus | None
    checks: PullChecks | None
    unavailable: str | None

    @property
    def listed_checks(self) -> PullChecks | None:
        """The kept checks when they are the list the kept status counts, else ``None``.

        That is a list of the status's head kept by the read the status's summary names
        (:func:`~.pull_status.counted_list`). A status the Pulls tab's scan read for a new
        head, or with checks that moved since the page's read, names none, so the page's
        list of another head or of other counts is never shown beside it, and the page
        reads its own (:func:`.pull_freshness.record_freshness`).
        """

        return counted_list(self.status, self.checks)


def kept_status(home: Path, slug: str, number: int) -> KeptStatus:
    """The kept status, checks, and last outcome of pull request *number*. Blocking, bounded.

    Reads from ``catalog.sqlite3`` and the checks blob, asking nothing of GitHub.
    """

    outcome = read_status_outcome(home, slug, number)
    return KeptStatus(
        status=read_pull_status(home, slug, number),
        checks=read_pull_checks(home, slug, number),
        unavailable=None if outcome is None or outcome.outcome == "succeeded" else outcome.outcome,
    )


__all__ = [
    "CHECK_PROBES_OP_KIND",
    "MAX_CHECK_PROBES_BYTES",
    "MAX_PULL_CHECKS_BYTES",
    "PULL_CHECKS_BLOB_KIND",
    "STATUS_REFRESH_OP_KIND",
    "CheckProbes",
    "KeptStatus",
    "ProbedPage",
    "StatusOutcome",
    "kept_status",
    "read_check_probes",
    "read_pull_checks",
    "read_status_outcome",
    "write_check_probes",
    "write_pull_checks",
    "write_status_outcome",
]
