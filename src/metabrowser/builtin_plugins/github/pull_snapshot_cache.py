"""Bounded, owner-local admission of PR snapshot pairs across process restarts.

``pull_ops`` rows with ``kind = 'pull_snapshots'`` inside ``catalog.sqlite3`` keep the
comparison pairs a mirror's records named before the current one, so a rendered diff,
and the images it shows, opened at an earlier base and head keep opening after a refresh
moves the record on. Record writes update the row atomically in the same SQLite WAL
``BEGIN IMMEDIATE`` transaction as ``blob_meta``, and only a store-backed write adds
pairs. It holds one reader's pairs: any write by another reader starts it over, a
checkout's metadata write without a store included, whether or not that write has a
comparison of its own, and admission also requires the record's reader. Each pair names
the store that computed it, and is admitted only for that store.

Admission reads it with :func:`read_snapshot_bindings`, which fails closed: a catalog it
cannot read now admits nothing and says so (``None``), and a malformed row retains
nothing (``()``).
"""

from __future__ import annotations

import json
import logging
import sqlite3
from pathlib import Path
from typing import Final

from pydantic import TypeAdapter, ValidationError

from metabrowser.builtin_plugins.github.pull_record import (
    PullRecord,
    Reader,
    RecordAbsence,
    Sha,
    _Model,
)
from metabrowser.home import PrivateStorageError

log = logging.getLogger(__name__)

# How many earlier comparisons a revision link outlives: one per head change of a pull
# request. Admission validates the whole row on each request it cannot answer from the
# current record, so the cost is the row's size. Sixteen pairs of the longest fields
# this model accepts (64-hex SHA-256 IDs, a 103-character reader, a `sha256:` store ID)
# serialize to 5,553 bytes, and validating that body took 0.021 ms (measured 2026-11-11,
# `timeit` over 2,000 runs, three adjacent runs, load average 2.3). The read bound is
# about three times the largest valid row.
_MAX_PAIRS: Final = 16
_MAX_BYTES: Final = 16 * 1024
PULL_SNAPSHOTS_OP_KIND: Final = "pull_snapshots"


class SnapshotBinding(_Model):
    store: str
    reader: Reader
    base: Sha
    head: Sha


_BINDINGS = TypeAdapter(tuple[SnapshotBinding, ...])


def _parse_bindings(
    body: str, *, number: int, log_discard: bool = False
) -> tuple[SnapshotBinding, ...]:
    raw = body.encode("utf-8")
    if len(raw) > _MAX_BYTES:
        if log_discard:
            log.debug("discarding pull request %s's revision history: exceeds size bound", number)
        return ()
    try:
        return _BINDINGS.validate_json(raw)[-_MAX_PAIRS:]
    except ValidationError as exc:
        if log_discard:
            log.debug("discarding pull request %s's revision history: %s", number, exc)
        return ()


def read_snapshot_bindings(
    home: Path, slug: str, number: int
) -> tuple[SnapshotBinding, ...] | None:
    """The retained pairs; ``None`` when the catalog is there but cannot be read now. Read-only.

    A missing row, and one no writer of this format could have written, retain nothing.
    """
    from metabrowser.builtin_plugins.github.pull_catalog import read_pull_op

    try:
        row = read_pull_op(home, slug, PULL_SNAPSHOTS_OP_KIND, number, strict=True)
    except (OSError, PrivateStorageError, sqlite3.Error, ValueError):
        return None
    if row is None:
        return ()
    return _parse_bindings(row.body, number=number)


def read_snapshot_bindings_stamp(home: Path, slug: str, number: int) -> tuple[int, str] | None:
    """Return ``(version, updated_at)`` of ``pull_snapshots`` for *number*, or ``None``."""
    from metabrowser.builtin_plugins.github.pull_catalog import read_pull_op_stamp

    return read_pull_op_stamp(home, slug, PULL_SNAPSHOTS_OP_KIND, number)


def _history_in_tx(db: sqlite3.Connection, number: int) -> tuple[SnapshotBinding, ...]:
    from metabrowser.builtin_plugins.github.pull_catalog import select_pull_op

    row = select_pull_op(db, PULL_SNAPSHOTS_OP_KIND, number)
    if row is None:
        return ()
    return _parse_bindings(row.body, number=number, log_discard=True)


def _save_in_tx(
    db: sqlite3.Connection,
    number: int,
    previous: tuple[SnapshotBinding, ...],
    current: tuple[SnapshotBinding, ...],
) -> None:
    from metabrowser.builtin_plugins.github.pull_catalog import upsert_pull_op

    current = current[-_MAX_PAIRS:]
    if current != previous:
        body = json.dumps([pair.model_dump() for pair in current], separators=(",", ":"))
        upsert_pull_op(db, PULL_SNAPSHOTS_OP_KIND, number, body)


def retain_replaced_pair_in_tx(
    db: sqlite3.Connection, store: str, current: PullRecord | RecordAbsence, record: PullRecord
) -> None:
    """Before *record* replaces *current*, keep *current*'s pair admitted for its reader."""
    previous = _history_in_tx(db, record.number)
    kept = tuple(pair for pair in previous if pair.reader == record.reader)
    comparison = current.comparison if isinstance(current, PullRecord) else None
    if (
        comparison is not None
        and isinstance(current, PullRecord)
        and current.reader == record.reader
        and not any((pair.base, pair.head) == (comparison.base, comparison.head) for pair in kept)
    ):
        kept = (
            *kept,
            SnapshotBinding(
                store=store, reader=current.reader, base=comparison.base, head=comparison.head
            ),
        )
    _save_in_tx(db, record.number, previous, kept)


def retain_reader_in_tx(db: sqlite3.Connection, number: int, reader: str) -> None:
    """Keep only *reader*'s pairs, for a record write that has no store to add one."""
    previous = _history_in_tx(db, number)
    _save_in_tx(db, number, previous, tuple(pair for pair in previous if pair.reader == reader))


def retain_snapshot_binding_in_tx(db: sqlite3.Connection, store: str, record: PullRecord) -> None:
    """Retain *record*'s pair, computed in *store*, as the most recent."""
    comparison = record.comparison
    if comparison is None:
        return
    binding = SnapshotBinding(
        store=store, reader=record.reader, base=comparison.base, head=comparison.head
    )
    previous = _history_in_tx(db, record.number)
    current = (
        *(pair for pair in previous if pair.reader == binding.reader and pair != binding),
        binding,
    )
    _save_in_tx(db, record.number, previous, current)


def retain_replaced_pair(
    home: Path, slug: str, store: str, current: PullRecord | RecordAbsence, record: PullRecord
) -> None:
    """Standalone transactional wrapper for :func:`retain_replaced_pair_in_tx`."""
    from metabrowser.builtin_plugins.github.pull_catalog import catalog_write_tx

    catalog_write_tx(home, slug, lambda db: retain_replaced_pair_in_tx(db, store, current, record))


def retain_reader(home: Path, slug: str, number: int, reader: str) -> None:
    """Standalone transactional wrapper for :func:`retain_reader_in_tx`."""
    from metabrowser.builtin_plugins.github.pull_catalog import catalog_write_tx

    catalog_write_tx(home, slug, lambda db: retain_reader_in_tx(db, number, reader))


def retain_snapshot_binding(home: Path, slug: str, store: str, record: PullRecord) -> None:
    """Standalone transactional wrapper for :func:`retain_snapshot_binding_in_tx`."""
    from metabrowser.builtin_plugins.github.pull_catalog import catalog_write_tx

    catalog_write_tx(home, slug, lambda db: retain_snapshot_binding_in_tx(db, store, record))
