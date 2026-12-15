"""A stack's earlier comparisons, kept admitted after the stack moves, across restarts.

A stack's page keeps the comparison it drew when a member moves, and offers the new one
(docs/project/architecture/arch-plugin-github.md, "The Stack Page"). The parts it
loads later, a deferred file, its Docs, a rendered document, an image, name the drawn
pair, so the server must keep answering it, as a pull request's earlier pairs keep
answering (:mod:`.pull_snapshot_cache`).

``pull_ops`` rows with ``kind = 'stack_snapshots'`` inside ``catalog.sqlite3`` keep each
pair the ``stack`` route answered for stack *n*, most recent last: its two commits, its
members' digest, and the members themselves, from which ``stack-comparison`` lists that
comparison again once the process no longer holds it in memory. Each pair names the store
that computed it and the reader whose records named it, and is admitted only for that
store and, once a reader is observed, that reader.

Admission reads it with :func:`retained_stack_pair`, and the ``stack`` route's ``since``,
which says what moved since a drawn pair, with :func:`retained_stack_digest`. Both fail
closed: a catalog they cannot read now admits nothing and says so (``"unknown"``), and a
malformed row retains nothing. The ``stack`` route writes it via SQLite WAL
``BEGIN IMMEDIATE`` without holding any source-alias lock or bumping
``checkpoint.revision``; each row carries a monotonic ``version`` integer so repeated
polls validate without rewriting or touching tiny files on disk.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from collections import OrderedDict
from collections.abc import Callable
from typing import TYPE_CHECKING, Annotated, Final, Literal

from pydantic import StringConstraints, TypeAdapter, ValidationError

from metabrowser.builtin_plugins.github.pull_catalog import (
    NewerCatalogError,
    OpRow,
    OpStamp,
    UnknownCatalogError,
    read_pull_op,
    read_pull_op_stamp,
    update_pull_op,
)
from metabrowser.builtin_plugins.github.pull_record import Reader, Sha, _Model
from metabrowser.home import PrivateStorageError

if TYPE_CHECKING:
    from metabrowser.builtin_plugins.github.pull_stack import StackPair
    from metabrowser.cache.acquire import PublishedSource

log = logging.getLogger(__name__)

# How many earlier comparisons of one stack stay admitted: one per move, a member's push or
# a change to the member list. A page holds the one it drew, and names it in each poll
# (`since`), which moves it just before the newest, so it stays while the page polls unless
# seven moves come between two of its polls, as they can for a page out of sight, which
# does not poll; the page then draws the stack's own comparison again (`answerAction` in
# stack-page.js). A stack whose members' records arrive one by one moves once for each that
# lagged: on 2026-11-25 a 22-member stack's row held eight pairs, all with the same two
# commits. Two pages open on one stack write the row again at each poll, each moving its
# own pair, since each names another.
MAX_RETAINED_STACK_PAIRS: Final = 8
# The row's read bound. Eight pairs of a 64-member stack with the longest fields the model
# accepts (64-hex IDs, a 103-character reader, a `sha256:` store ID, five-digit numbers)
# serialize to 79,089 bytes, and validating them took 0.5 ms (measured 2026-11-25,
# `timeit` over 200 runs, load average 229); the largest stack cached on 2026-11-24 had 46
# members (`MAX_KEPT_ANCESTRIES` in pull_stack.py). A stack too large for the bound keeps
# fewer pairs, and one whose single pair exceeds it, none.
_MAX_BYTES: Final = 128 * 1024
STACK_SNAPSHOTS_OP_KIND: Final = "stack_snapshots"

type _Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]


class RetainedStackPair(_Model):
    # The earlier format could save an unreadable ancestry check as false.
    version: Literal[2]
    store: str
    reader: Reader
    base: Sha
    head: Sha
    digest: _Digest
    # (number, merge base, head), bottom first, and whether the top head contains each.
    members: tuple[tuple[int, Sha, Sha], ...]
    in_top: tuple[bool, ...]


_PAIRS = TypeAdapter(tuple[RetainedStackPair, ...])

# The last ``pull_ops('stack_snapshots', n)`` row stamp ``(version, updated_at)`` seen for
# each stack, together with the pair it ends with and the pair kept just before it: a
# page's poll that answers the same pair and names the same ``held`` checks one SQLite
# row version and writes nothing, while a cache clear or another writer's update advances
# or removes the stamp and triggers a write.
_LAST: OrderedDict[tuple[str, str, int], tuple[str, str, str, str | None, OpStamp]] = OrderedDict()
_LAST_LOCK: Final = threading.Lock()
_MAX_LAST: Final = 64


def _clear_last_for_source(home: str, slug: str) -> None:
    with _LAST_LOCK:
        for key in [k for k in _LAST if k[0] == home and k[1] == slug]:
            _LAST.pop(key, None)


def _parse_pairs(
    body: str, *, number: int, log_discard: bool = False
) -> tuple[RetainedStackPair, ...]:
    raw = body.encode("utf-8")
    if len(raw) > _MAX_BYTES:
        if log_discard:
            log.debug("discarding stack %s's retained comparisons: exceeds size bound", number)
        return ()
    try:
        return _PAIRS.validate_json(raw)[-MAX_RETAINED_STACK_PAIRS:]
    except ValidationError as exc:
        if log_discard:
            log.debug("discarding stack %s's retained comparisons: %s", number, exc)
        return ()


def retain_stack_pair(
    published: PublishedSource, pair: StackPair, reader: str, held: str | None = None
) -> None:
    """Keep *pair*, which the ``stack`` route answers now, as stack's most recent, and the
    pair whose digest is *held*, the one the asking page draws, just before it. Blocking:
    run it with :func:`~metabrowser.cache.locks.run_lock_section`.

    Writes to ``pull_ops('stack_snapshots', number)`` inside SQLite WAL ``BEGIN IMMEDIATE``
    without touching ``checkpoint.revision``. A catalog that cannot be read now is left as
    it was; a malformed row starts over. A write that fails is logged and leaves admission
    as it was.
    """

    from metabrowser.builtin_plugins.github.pull_stack import StackPair as _Pair

    assert isinstance(pair, _Pair)
    home, slug, number = published.home, published.slug, pair.number
    seen = (str(home), slug, number)
    last = (published.store_id, reader, pair.digest, held)
    with _LAST_LOCK:
        known = _LAST.get(seen)
    if (
        known is not None
        and known[:4] == last
        and known[4] == read_pull_op_stamp(home, slug, STACK_SNAPSHOTS_OP_KIND, number)
    ):
        with _LAST_LOCK:
            if seen in _LAST:
                _LAST.move_to_end(seen)
        return
    try:
        entry = RetainedStackPair(
            version=2,
            store=published.store_id,
            reader=reader,
            base=pair.base,
            head=pair.head,
            digest=pair.digest,
            members=pair.members,
            in_top=pair.in_top,
        )
    except ValidationError as exc:
        log.debug("not retaining stack %s's comparison: %s", number, exc)
        return

    def apply(_db: sqlite3.Connection, held_row: OpRow | None) -> tuple[str | None, None]:
        previous = (
            _parse_pairs(held_row.body, number=number, log_discard=True)
            if held_row is not None
            else ()
        )
        kept = [
            old for old in previous if old.reader == entry.reader and old.digest != entry.digest
        ]
        kept.sort(key=lambda old: old.digest == held)
        kept.append(entry)
        kept = kept[-MAX_RETAINED_STACK_PAIRS:]
        body = ""
        while kept:
            body = json.dumps([old.model_dump(mode="json") for old in kept], separators=(",", ":"))
            if len(body.encode("utf-8")) <= _MAX_BYTES:
                break
            kept = kept[1:]
        if kept and tuple(kept) != previous:
            return body, None
        return None, None

    try:
        row, _ = update_pull_op(home, slug, STACK_SNAPSHOTS_OP_KIND, number, apply)
    except (
        OSError,
        PrivateStorageError,
        sqlite3.Error,
        NewerCatalogError,
        UnknownCatalogError,
    ) as exc:
        log.debug("not retaining stack %s's comparison: %s", number, exc)
        return
    if row is None:
        return
    with _LAST_LOCK:
        _LAST[seen] = (*last, row.stamp)
        _LAST.move_to_end(seen)
        while len(_LAST) > _MAX_LAST:
            _LAST.popitem(last=False)


def retained_stack_pair(
    published: PublishedSource,
    number: int,
    reader: str | None,
    base: str,
    head: str,
    digest: str | None,
) -> StackPair | Literal["unknown"] | None:
    """The retained pair of stack *number* with these commits, and *digest* when given, for
    this store and, when *reader* is given, that reader; ``unknown`` when the catalog is
    there but cannot be read now. Blocking and bounded."""

    return _retained(
        published,
        number,
        reader,
        lambda entry: (
            (entry.base, entry.head) == (base, head) and (digest is None or entry.digest == digest)
        ),
    )


def retained_stack_digest(
    published: PublishedSource, number: int, reader: str, digest: str
) -> StackPair | Literal["unknown"] | None:
    """The retained pair of stack *number* whose members' digest is *digest*, for this store
    and reader: the comparison a page drew, which the ``stack`` route's ``since`` names to
    say what moved since. ``unknown`` when the catalog is there but cannot be read now.
    Blocking and bounded."""

    return _retained(published, number, reader, lambda entry: entry.digest == digest)


def _retained(
    published: PublishedSource,
    number: int,
    reader: str | None,
    matches: Callable[[RetainedStackPair], bool],
) -> StackPair | Literal["unknown"] | None:
    from metabrowser.builtin_plugins.github.pull_stack import StackPair

    try:
        row = read_pull_op(
            published.home, published.slug, STACK_SNAPSHOTS_OP_KIND, number, strict=True
        )
    except (OSError, PrivateStorageError, sqlite3.Error, ValueError):
        return "unknown"
    if row is None:
        return None
    found = _parse_pairs(row.body, number=number)
    for entry in reversed(found[-MAX_RETAINED_STACK_PAIRS:]):
        if (
            entry.store == published.store_id
            and (reader is None or entry.reader == reader)
            and matches(entry)
            and len(entry.members) == len(entry.in_top)
            and entry.members
        ):
            return StackPair(
                number, entry.base, entry.head, entry.digest, entry.members, entry.in_top
            )
    return None


__all__ = [
    "MAX_RETAINED_STACK_PAIRS",
    "STACK_SNAPSHOTS_OP_KIND",
    "RetainedStackPair",
    "retain_stack_pair",
    "retained_stack_digest",
    "retained_stack_pair",
]
