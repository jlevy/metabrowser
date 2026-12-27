"""How long reads of a repository's catalog wait while it is in use, and what is said then.

A catalog is in use while another thread of this process is at it, or while its owner
writes it on every try a read makes
(:class:`~metabrowser.cache.local_sqlite.ReadRaceError`). That ends by itself. A read made
alone waits for it as long as the pool lets one, and most readers then answer as they do
where nothing is saved. Two cannot, since "nothing is saved" has GitHub asked for what
this cache may hold:

- The answer about a list, which the page gives one deadline, whatever it is made of
  (:func:`one_wait`).
- A job, before it asks GitHub for what the catalog says is due. Nobody waits for its
  answer, so it can wait as long as the write that would keep what GitHub says
  (:func:`as_a_write`, :func:`decide_again`).

The reads of each are made in one wait: they end at one time however many there are, and
the first that could not be made raises :class:`CatalogBusyError`, which no reader takes
for a catalog that is not there. The write that has to upgrade or recover the catalog
before it can be read is one of them (:func:`.pull_catalog.upgrade_catalog`).
"""

from __future__ import annotations

import contextlib
import time
from collections.abc import Callable, Generator
from contextvars import ContextVar
from typing import Final

from metabrowser.cache.local_sqlite import DIR_LOCK_TIMEOUT_S
from metabrowser.cache.locks import run_lock_section

# How long the answer about a list waits for a catalog in use, all its reads together.
#
# A page gives such an answer ten seconds from when it asks (VISIBLE_METADATA_TIMEOUT_MS
# in operational-requests.js) and learns nothing from one that comes later. This leaves
# three of them for the rest of the request, as long as a refresh waits for its probe of
# the list (PROBE_WAIT_S in served_pull.py). It is above the slowest carry of an earlier
# version's catalog measured at that carry's bounds, 6.2 s (SEED_READ_WAIT_S in
# provider_seed.py names the parts), so an answer that comes while one is made still
# shows the rows.
ANSWER_WAIT_S: Final = 7.0

# When the wait that this thread or task is in ends, on the monotonic clock.
_ends: ContextVar[float | None] = ContextVar("github_catalog_wait_ends", default=None)


class CatalogBusyError(Exception):
    """The catalog is in use and was not read in the time its reader waits.

    It says nothing of what is saved, so it is none of the errors a reader takes for no
    catalog (:class:`sqlite3.Error`, :class:`OSError`, :class:`ValueError`). It passes
    every such reader and ends the whole answer or decision it was read for. The use ends
    by itself, so what asked is to ask again. The message names no path.
    """

    def __init__(self) -> None:
        super().__init__("what this repository has saved is in use and was not read")


def answer_by() -> float:
    """When an answer that is asked for now stops waiting for a catalog in use."""

    return time.monotonic() + ANSWER_WAIT_S


@contextlib.contextmanager
def one_wait(until: float | None = None) -> Generator[None]:
    """Make the catalog reads of the block one wait, which ends at *until*.

    *until* is a time of the monotonic clock, :func:`answer_by` when none is given. A
    read that could not be made by then raises :class:`CatalogBusyError`. One that need
    not wait is made whatever the time, so an *until* that has passed asks only for what
    can be read at once. In a block inside another the outer one's time holds: an answer
    made of others is one answer. As a decorator it is entered at each call.

    A worker thread and a task begun in the block are in it too, since both copy its
    context. So a job is never started in one: it would end with its asker's answer.
    """

    if _ends.get() is not None:
        yield
        return
    with _ending(answer_by() if until is None else until):
        yield


@contextlib.contextmanager
def _ending(at: float) -> Generator[None]:
    token = _ends.set(at)
    try:
        yield
    finally:
        _ends.reset(token)


async def as_a_write[T](work: Callable[[], T]) -> T:
    """Run a job's *work* in a worker thread, with its reads in one wait as long as a write's.

    A write waits for the store's lock that long
    (:data:`~metabrowser.cache.local_sqlite.DIR_LOCK_TIMEOUT_S`), so a job is not given up
    on a read of what its write would have waited for. The wait is the job's own, whatever
    wait it was started in, and a cancelled job leaves it
    (:func:`~metabrowser.cache.locks.run_lock_section`).
    """

    def waiting() -> T:
        with _ending(time.monotonic() + DIR_LOCK_TIMEOUT_S):
            return work()

    return await run_lock_section(waiting)


async def decide_again[T](decide: Callable[[], T]) -> T | None:
    """*decide*, what a job that has begun is to ask GitHub for, on what the catalog holds.

    The ask that started the job made the same decision, but it may have met the catalog
    in use and read it as one with nothing saved. The job waits for the catalog as a write
    does. ``None`` for one in use even then, which decides nothing: the job ends with
    nothing asked of GitHub and nothing recorded, and the next ask decides anew.
    """

    try:
        return await as_a_write(decide)
    except CatalogBusyError:
        return None


def ends_at() -> float | None:
    """When the wait a read is in ends, or ``None`` for a read made alone."""

    return _ends.get()


def left_s(alone_s: float) -> float:
    """How long a step that begins now may wait: what the read's wait has left.

    *alone_s* for a read made alone.
    """

    at = _ends.get()
    return alone_s if at is None else max(0.0, at - time.monotonic())


__all__ = [
    "ANSWER_WAIT_S",
    "CatalogBusyError",
    "answer_by",
    "as_a_write",
    "decide_again",
    "ends_at",
    "left_s",
    "one_wait",
]
