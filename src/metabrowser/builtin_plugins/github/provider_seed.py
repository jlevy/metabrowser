"""How a provider store is born: carried, once, from what an earlier version kept.

Each provider format keeps a repository's data in a store of its own
(:func:`~metabrowser.cache.paths.source_pulls_directory`), so the first build of a new
format finds its store missing where an earlier version's stands full. Left at that, an
upgrade would show an empty repository until GitHub answered, and nothing at all with no
network. So a store that has never held anything is **born** from the best store beside
it: a private copy of that store's catalog, brought to this build's schema by the
catalog's own upgrade, with a private copy of the payloads of each kind that it
observed most recently, and published only while this store still has none.

**Born** is a catalog in the store, or the record of a Reset (:class:`StoreBirth`,
``format.json`` in the store). A born store is never carried into again, so a Reset is
kept: the reader who cleared a repository does not get the earlier version's rows back.
Nor does a later version's store: a list fetched before the latest Reset any store of
the source records is not carried anywhere (:func:`cleared_at`).

**Where it runs.** :mod:`.pull_catalog` calls :func:`ensure_born` from the two places
every use of a catalog passes: a read that found no catalog, and the initialization
before any write. So the first read of any page carries the rows, with or without a
network, and a read with nothing to carry writes nothing. It never runs on a thread
whose event loop is running. A read there answers from the store as it stands, and the
next one off the loop carries; a write there that would create the store beside
something to carry is refused (:class:`BirthOnEventLoopError`), because creating it
empty would leave the earlier version's rows behind for good. Route handlers read and
write through worker threads. A check of the cache (``metab doctor`` and cache
maintenance, which look at every source the cache holds) reads each store as it stands
and carries nothing.

**The candidates** are the store of the versions before provider stores
(:func:`~metabrowser.cache.paths.legacy_pulls_catalog`) and the stores of the other
formats in the source. Every store's name is read, and of the other formats' stores the
:data:`SEED_STORES_MAX` written most recently are looked at (:func:`candidates`): a list
is no older than the last write of the catalog that holds it, so which stores are left
out is never the directory's order. The catalog module says which it can use and when
each one's list was fetched. The one fetched most recently is carried, and a catalog
with no list comes after any with one. Two with one fetch time are a store and a copy of
it, so the legacy store goes first, and then the catalog file written last. A candidate
this build cannot use, one a newer version wrote or one SQLite cannot read among them,
is skipped and never opened for writing. One that was skipped is not looked at again in
this process until its files change.

**A candidate is only read.** Nothing is written, renamed, or removed in its directory,
and no lock is taken there. One whose owner closed it, or has it open, is read where it
stands through the pool's read connection
(:meth:`~metabrowser.cache.local_sqlite.LocalSqlitePool.read_connection`), which
validates a lock-free read against the file's identity, size, and times before and
after, so a copy that an owner's write crossed is discarded and made again. One whose
write-ahead log nobody owns cannot be read that way, and that is how a stopped server
leaves every store it wrote: its catalog and its log are copied as files into this
build's store, and SQLite recovers the copy there
(:meth:`~metabrowser.cache.local_sqlite.LocalSqlitePool.copy_database`). So is one whose
writer died inside a transaction and left a rollback journal, which is how the
releases before write-ahead logs kept the catalog: the journal is rolled back in the
copy, as that version's next start would roll it back where it lies. One thread of
this process at a time is at a candidate, as at any database the process has not
written (:meth:`~metabrowser.cache.local_sqlite.LocalSqlitePool.read_connection`).

SQLite itself makes two exceptions for any reader of a database that a live process has
open with a write-ahead log, as this build's reads of its own catalog always met them.
The reader leaves a mark in that log's ``-shm`` index, which holds no data. And if the
owner closes, removing its log and index, between this build's look at the files and
its opening them, the read-only open creates an empty ``-wal`` and a ``-shm`` beside
the catalog, as the catalog's next opener would: no saved data changes, and the
catalog file is untouched (measured 2026-12-25 on SQLite 3.55.0: a read-only open of a
catalog in WAL mode with no log leaves a 0-byte ``-wal`` and a 32,768-byte ``-shm``; one
that may not write the index, as a read where the store stands is opened, leaves the
empty ``-wal`` alone). A third is root's alone: run as root, SQLite sets the owner of
every ``-wal`` and ``-shm`` it opens to the catalog's, a connection that only reads
among them, which changes no byte and moves their status times (seen 2026-12-26 on
SQLite 3.55.0 with ``strace``: ``fchown`` on both).

**What a failure leaves.** The copy is built under a name of its own beside the catalog
and renamed into place without replacing
(:meth:`~metabrowser.cache.local_sqlite.LocalSqlitePool.initialize_from`), under the
store's maintenance lock. Before the rename the store has no catalog and is still
unborn: the next call removes the abandoned copy, a log copied beside it included, and
carries again. After it the catalog is whole. Reset records the birth before it removes
anything, under the same lock, so a crash in the middle of a Reset leaves a born store.

**When the carry cannot be made now.** A store is created empty only by a Reset or when
nothing beside it can be carried, which is a judgment about the candidates and never
about this moment. Whatever else stops a carry leaves the store unborn, to be carried
into when the reason has passed, and the write that asked fails with that reason:

- This build's own side: its store cannot be written, its disk has no room for the copy
  (:class:`CarryDeferredError`), or another process holds the store's lock. This is
  looked into first, before any candidate is judged, so a cache that cannot be written
  and a directory this build has to put right are never held against what an earlier
  version saved. No candidate is ever given up on for it. Nor for another thread of
  this process being at the candidate longer than the call waits its turn there
  (:class:`~metabrowser.cache.local_sqlite.ReadTurnError`), as one copying it is: that
  ends by itself (:class:`CarryWaitsError`).
- A candidate that cannot be read as its files stand (:class:`CandidateBusyError`): its
  owner is writing it or holds it locked, or reading it fails. An owner that gets on
  with its write changes its files. A candidate that is the same files after
  :data:`SEED_ATTEMPTS` such failures has no owner, or one that is stalled, as a
  process stopped inside a transaction is: the two look the same from outside. Either
  way it is given up on as it stands and the next best is carried: waiting longer
  would fail every write to this build's store, after the refresh that made it had
  already asked GitHub, for as long as those files lay there. A failure that came
  only as the wait it was in ended, as a look late in an answer meets, is not one of
  them: that wait, and not the owner, ended it.

Until the store is born, **a read answers from the best earlier store where it stands**
(:func:`stand_in`): the version before showed what it had saved from that same catalog,
and this one would otherwise show a repository never fetched. Only the catalog stands
in, read-only and as this build reads its own. One left with its log, as a stopped
server leaves it, is read in place too, through an index of the log that SQLite builds
in its own memory, so the read needs no room for a copy and writes nothing
(:meth:`~metabrowser.cache.local_sqlite.LocalSqlitePool.read_connection`). A payload
is read from this build's store alone, so one that was not carried reads as one never
fetched. Nothing is written for it, and it settles nothing: a list is committed
against the state its writer read, so a write planned from an earlier store's catalog
lands only in a store born from that same catalog (``pull_catalog._commit``). When
none stands in because the best could not be read while it is in use, the read says
so (:class:`~metabrowser.cache.local_sqlite.ReadRaceError`): that is not a repository
never fetched.

**Bounds.** One catalog is carried, of at most :data:`SEED_CATALOG_MAX_BYTES`, with at
most :data:`SEED_BLOBS_MAX` payloads of :data:`SEED_BLOB_BYTES_MAX` together; at most
:data:`SEED_STORES_MAX` stores of other formats are looked at; a read copies at most
:data:`SEED_ATTEMPTS` candidates. For another process or thread that is carrying, a read
made alone waits at most :data:`SEED_READ_WAIT_S` at each step, the reads that make up
one answer wait for one time together (:mod:`.catalog_wait`), and a write waits at each
step as long as for any lock on a store. The measurements that set them are beside each,
and ``devtools/bench_provider_seed.py`` makes them again.
"""

from __future__ import annotations

import asyncio
import contextlib
import errno
import logging
import os
import sqlite3
import stat
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict

from metabrowser.cache.local_sqlite import (
    LOCAL_SQLITE_POOL,
    DirLockTimeoutError,
    ReadRaceError,
)
from metabrowser.cache.locks import is_entry_name
from metabrowser.cache.paths import (
    legacy_pulls_blobs,
    legacy_pulls_catalog,
    provider_store_birth,
    provider_store_blobs,
    provider_store_catalog,
    source_directory,
    source_provider_stores,
    source_pulls_birth,
    source_pulls_catalog,
    source_pulls_directory,
)
from metabrowser.cache.providers import provider_store_format
from metabrowser.home import (
    PrivateFileTooLargeError,
    PrivateStorageError,
    private_directory_is_writable,
    read_private_file_bounded,
    write_private_file_atomic,
)

log = logging.getLogger(__name__)

# The largest catalog carried, its write-ahead log included: a list of some 300,000 pull
# requests, at about 1.6 KiB for each with its status. A larger one is left where it is
# and this build's list comes from GitHub, as for a repository first visited.
#
# Measured 2026-12-25 with devtools/bench_provider_seed.py on Linux (4 CPUs, ext4, a load
# under 1.6): the first read of an unborn store, from finding no catalog to its answer,
# with no payload to carry, as the median of 5 with the slowest. Beside a catalog of
# this schema that its owner closed: 28 ms (29) for 3.1 MiB, 200 ms (204) for 29.3 MiB,
# 923 ms (950) for 145.3 MiB, and 2,757 ms (2,767) for 474.7 MiB, so about 6 ms a MiB.
# Beside one of schema 5, whose upgrade builds the title index and is the costliest:
# 44 ms (65) for 3.5 MiB, 335 ms (341) for 33.8 MiB, 1,610 ms (1,701) for 167.1 MiB, and
# 4,479 ms (4,576) for 500.4 MiB, so about 9 ms a MiB. The bound is therefore a carry of
# three to five seconds, once for a repository, where the same list from GitHub is
# thousands of requests.
#
# How the owner left the store changes little. With the owner at work and a page of
# rows in its log, the same four sizes took 28 ms (28), 198 ms (202), 914 ms (950), and
# 2,768 ms (2,830), and of schema 5 45 ms (48), 334 ms (337), 1,670 ms (1,790), and
# 4,464 ms (4,507). Left with that log by an owner that was killed, which is copied as
# files: 26 ms (27), 183 ms (192), 858 ms (862), and 2,579 ms (2,662), and of schema 5
# 41 ms (41), 320 ms (418), 1,557 ms (1,591), and 4,297 ms (4,390).
SEED_CATALOG_MAX_BYTES: Final = 512 * 1024 * 1024
# How many stores of other formats are looked at. A source holds one for each provider
# format that ever opened it and was not yet collected. Every store's name is read
# whatever their number, and so is the record of a Reset in each, since the bound is on
# what is opened and not on what is known of. Measured as above (--stores) in a source
# of that many stores, each with a catalog and a Reset record: naming the candidates
# took 0.1 ms (0.6) among 3, 0.8 ms (1.0) among 32, 5.9 ms (7.1) among 256, and 23.4 ms
# (27.8) among 1,024; finding the last Reset 0.4 ms (2.5), 3.8 ms (4.0), 29.7 ms (30.4),
# and 118.9 ms (119.3). A read pays both until the store is born or a stand-in is
# remembered.
SEED_STORES_MAX: Final = 32
# How long a read made alone waits for another process or thread that is carrying into
# the same store, after which it answers from the store as it stands and the next read
# finds the rows. It waits so at each of three steps (ensure_born): for its turn at a
# candidate that a thread of this process is copying, for the store's lock, and for its
# turn at a candidate it copies itself. Above the slowest carry measured at the bounds,
# 4.6 s for the catalog, 0.8 s to choose the payloads, and 0.8 s to copy them, so that a
# read arriving second still sees the rows; on a slower disk the wait can end first, and
# that read answers from the earlier store where it stands, or says that store is in use.
SEED_READ_WAIT_S: Final = 10.0
# How many payloads are carried with a catalog, and how many bytes of them. Kinds of
# payload take turns, each giving the one it observed most recently
# (pull_catalog._pointers_in_turn), so what a repository has one of is carried however
# many payloads of pull requests were observed after it, and of what a pull request has
# (its record, changed files, timeline, core, and checks) the some hundreds observed
# last. The rest are fetched when next wanted.
#
# Measured as above, with the payloads in equal numbers of five kinds. A payload costs
# its file, not its size: 2,048 of 8 KiB added 517 ms to a carry (717 against 200,
# 252 us each), and 2,048 of 64 KiB, which is the byte bound, 701 ms (730 against 29,
# 342 us each); 500 added 209 ms, and 4,096 of one kind, before the count was set,
# 1,056 ms. So the two bounds hold the copying under a second. Choosing them reads
# every pointer the catalog holds (--pointers in the same tool): 21 ms (24) among
# 20,000, 64 ms (66) among 100,000, 226 ms (258) among 500,000, and 795 ms (814) among
# 2,000,000, which is a catalog at its bound that holds pointers and nothing else.
SEED_BLOBS_MAX: Final = 2048
SEED_BLOB_BYTES_MAX: Final = 128 * 1024 * 1024
# How many candidates a read copies before it defers, and how many times running a
# candidate may fail to be read with its files unchanged before it is given up on. A
# read copies the best, and the next if the best turned out not to be usable once it was
# copied, or two it has to copy to rank and then the better of them once more. A write
# settles the birth and has no such bound.
SEED_ATTEMPTS: Final = 2
# How long reads leave a store alone after a carry into it was deferred. A deferred
# carry has already waited out SQLite's busy timeout, filled the disk, or found that
# this store cannot be written, and every read of an unborn store would otherwise look
# at the candidates and do that again.
SEED_RETRY_AFTER_S: Final = 10.0
# Refused candidates and deferred stores remembered in a process, oldest first out.
_REMEMBERED_MAX: Final = 256
# How far a file's time may fall behind the clock that stamps a fetch: the coarsest
# clock a filesystem keeps times by, FAT's two seconds.
_FILE_TIME_SLACK_NS: Final = 2_000_000_000
# How long before its wait ends a try that the wait cut short can fail: Python gives
# SQLite its wait for a lock in whole milliseconds and drops the rest.
_WAIT_ROUNDING_S: Final = 0.001
# The most a birth record is read as; one is a line.
_BIRTH_MAX_BYTES: Final = 4096
_STAMP: Final = "%Y-%m-%dT%H:%M:%SZ"

# What a failed carry raises that the caller of a read does not hear about.
_CARRY_FAILURES: Final = (OSError, PrivateStorageError, sqlite3.Error, ValueError)
# Why this build's store cannot be created at all, which is said elsewhere.
_NOT_WRITABLE: Final = frozenset({errno.EACCES, errno.EPERM, errno.EROFS})


class CarryDeferredError(OSError):
    """What an earlier version kept cannot be carried just now, for a reason that passes.

    Raised by the catalog module's ``look``, ``stage``, and ``prepare`` when the failure
    says nothing about what the candidate holds. As this class it is a condition of
    this build's own store, as no room on its disk: the candidate is as good as it was,
    and the store stays unborn, to be carried into when the reason is gone.
    """


class CarryWaitsError(CarryDeferredError):
    """The carry waits for a use of a candidate that ends with nobody doing anything.

    As this class, another thread of this process was at the candidate for as long as
    the call waits its turn there, as one copying it is: the candidate is as good as it
    was and nothing counts against it. What asked is to ask again, and has nothing to
    put right, so a write that fails on it names no command that clears the cache.
    """


class CandidateBusyError(CarryWaitsError):
    """A candidate cannot be read as its files stand, in a failure that touched no other file.

    Its owner is writing it or holds it locked, or reading it fails. An owner that gets
    on with its write changes its files, so a candidate whose files are the same after
    :data:`SEED_ATTEMPTS` such failures has no owner or a stalled one, and is given up
    on as it stands either way (:func:`_of_candidate`): waiting longer would keep every
    write from this build's store for as long as those files stay. A failure that came
    only as the wait it was in ended counts for nothing.
    """


class BirthOnEventLoopError(RuntimeError):
    """A write would create this build's store on a thread whose event loop is running.

    Carrying is blocking work and never runs there, and creating the store empty beside
    a catalog that could be carried would leave that catalog's rows behind for good.
    Run the write in a worker thread.
    """


class StoreBirth(BaseModel):
    """What ``format.json`` in a provider store records: that a Reset emptied it, and when.

    Its presence is what counts, whatever it holds: the store is born, and stays empty
    until this build fetches into it.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)
    born: Literal["reset"]
    at: str


@dataclass(frozen=True, slots=True)
class Candidate:
    """What another version keeps for the source: its catalog and the blobs it points at.

    Both are paths below the home.
    """

    catalog: str
    blobs: str
    legacy: bool


@dataclass(frozen=True, slots=True)
class Carriable:
    """What the catalog module found in a candidate it can use.

    ``fetched_at`` is when its list was fetched, ``None`` for a catalog with no list.
    """

    fetched_at: datetime | None


class Unread:
    """What a look answers for a candidate that reads only from a copy of it.

    Its log holds what no connection can read where the candidate stands, which is how
    a stopped server leaves every store it wrote, or its writer died inside a
    transaction and left a journal that only a connection that may write rolls back.
    The copy is made once, into this build's store, and is then both the look and the
    carry (:func:`ensure_born`).
    """


UNREAD: Final = Unread()

type _Stat = tuple[int, int, int, int]
# A candidate's catalog, its log, and its journal, as they were seen.
type _Signature = tuple[_Stat | None, _Stat | None, _Stat | None]
# Whether it has a list, when that was fetched, whether it is the legacy store, and
# when its catalog was written: the greater is carried.
type _Rank = tuple[bool, float, bool, int]

_remembered_lock = threading.Lock()
_refused: OrderedDict[tuple[str, str], _Signature] = OrderedDict()
_deferred: OrderedDict[tuple[str, str], float] = OrderedDict()
# How many times running a candidate could not be read, and as which files.
_struck: OrderedDict[tuple[str, str], tuple[_Signature, int]] = OrderedDict()
# Which candidate stands in for an unborn store, and what the source looked like then.
_standing: OrderedDict[tuple[str, str], tuple[object, Candidate | None]] = OrderedDict()


def forget_candidates() -> None:
    """Drop what this process remembers of candidates, as one started now knows none.

    A refusal, a wait, and a stand-in are remembered for the life of a process. A test
    that runs several commands in one process, each of which is a process of its own
    to a user, calls this between them.
    """

    with _remembered_lock:
        _refused.clear()
        _deferred.clear()
        _struck.clear()
        _standing.clear()


def _on_event_loop() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


def _exists(path: Path) -> bool:
    try:
        os.lstat(path)
    except FileNotFoundError:
        return False
    return True


def record_reset(home: Path, slug: str) -> None:
    """Record in the store that a Reset emptied it, so it is born. Blocking.

    For :func:`~.pull_record.clear_pulls`, which holds the store's maintenance lock and
    calls this before it removes anything.
    """

    from metabrowser.builtin_plugins.github import pull_list

    at = pull_list.utc_now().strftime(_STAMP)
    record = StoreBirth(born="reset", at=at).model_dump_json() + "\n"
    write_private_file_atomic(home, source_pulls_birth(slug), record.encode())


def _store_names(home: Path, slug: str) -> list[str]:
    """Every store the source holds, one for a provider format, by name.

    Only names are read, and all of them: a directory lists its entries in no order, so
    a bound on the names would leave out a store, and with it the record of a Reset or
    the list fetched last, by chance. A source holds one store for each provider format
    that ever opened it. What is bounded is how many are opened (:func:`candidates`).
    """

    names: list[str] = []
    with contextlib.suppress(OSError), os.scandir(home / source_provider_stores(slug)) as entries:
        names = [entry.name for entry in entries if is_entry_name(entry.name)]
    return sorted(names)


def cleared_at(home: Path, slug: str) -> datetime | None:
    """When a Reset last emptied a store of the source, any version's; ``None`` for never.

    What a reader cleared stays cleared in every later version: a list fetched no later
    than this is not carried (:func:`ensure_born`). The store of the versions before
    provider stores records none, since a Reset there removed what it held. A record
    that cannot be read as one counts from when its file was written.
    """

    latest: datetime | None = None
    for name in _store_names(home, slug):
        relative = provider_store_birth(slug, name)
        try:
            status = os.lstat(home / relative)
        except OSError:
            continue
        try:
            data = read_private_file_bounded(
                home, relative, max_bytes=_BIRTH_MAX_BYTES, shared="refuse"
            )
            at = datetime.strptime(StoreBirth.model_validate_json(data).at, _STAMP).replace(
                tzinfo=UTC
            )
        except (OSError, PrivateStorageError, PrivateFileTooLargeError, ValueError):
            at = datetime.fromtimestamp(status.st_mtime, UTC)
        latest = at if latest is None else max(latest, at)
    return latest


def _stat_signature(path: Path) -> _Stat | None:
    try:
        status = os.lstat(path)
    except OSError:
        return None
    return status.st_dev, status.st_ino, status.st_size, status.st_mtime_ns


def _signature(home: Path, candidate: Candidate) -> _Signature:
    catalog = home / candidate.catalog
    return (
        _stat_signature(catalog),
        _stat_signature(catalog.with_name(catalog.name + "-wal")),
        _stat_signature(catalog.with_name(catalog.name + "-journal")),
    )


def _written_ns(signature: _Signature) -> int:
    """When the catalog *signature* saw was last written: its main file or its log."""

    main, log_, _journal = signature
    return max(main[3] if main is not None else 0, log_[3] if log_ is not None else 0)


def _size(signature: _Signature) -> int:
    main, log_, _journal = signature
    return (main[2] if main is not None else 0) + (log_[2] if log_ is not None else 0)


def _refuse(home: Path, candidate: Candidate, signature: _Signature) -> None:
    key = (str(home), candidate.catalog)
    with _remembered_lock:
        _refused[key] = signature
        _refused.move_to_end(key)
        while len(_refused) > _REMEMBERED_MAX:
            _refused.popitem(last=False)


def _is_refused(home: Path, candidate: Candidate, signature: _Signature) -> bool:
    with _remembered_lock:
        return _refused.get((str(home), candidate.catalog)) == signature


def _strike(home: Path, candidate: Candidate, signature: _Signature) -> int:
    """Count one more failure to read *candidate* as *signature*, and return the count.

    A failure that finds other files begins the count again: someone is writing them.
    """

    key = (str(home), candidate.catalog)
    with _remembered_lock:
        held = _struck.get(key)
        count = held[1] + 1 if held is not None and held[0] == signature else 1
        _struck[key] = (signature, count)
        _struck.move_to_end(key)
        while len(_struck) > _REMEMBERED_MAX:
            _struck.popitem(last=False)
        return count


def _of_candidate[T](
    home: Path,
    candidate: Candidate,
    act: Callable[[float], T],
    *,
    until: float,
    settle: bool,
) -> T | None:
    """What *act* finds of *candidate*, or ``None`` once the candidate is given up on.

    *act* is given *until*, the time of the monotonic clock its waits end at. A
    candidate that cannot be read as its files stand (:class:`CandidateBusyError`) is
    tried again: at once by a write, which settles the birth (*settle*), and by the next
    call for a read. A try that fails with time left before *until* waited out SQLite's
    whole busy timeout or the read's retries, or failed at once. When its files are the
    same after :data:`SEED_ATTEMPTS` such failures, nobody is getting on with a write of
    them: it has no owner, or one that is stalled, and a server frozen inside a
    transaction was given up on so in review. This build cannot tell the two apart and
    waits for neither, so the candidate is refused as it stands, to be looked at again
    only when its files change. Until then the failure is raised, for the caller to
    defer on.

    A try that fails only as *until* comes was cut short by the wait it is in, as a look
    late in an answer or behind another thread's is, and the owner may have let go a
    moment later. It says nothing of the candidate, so it counts for nothing and is
    raised as it is.
    """

    busy: CandidateBusyError | None = None
    for _ in range(SEED_ATTEMPTS if settle else 1):
        try:
            return act(until)
        except CandidateBusyError as exc:
            if time.monotonic() > until - _WAIT_ROUNDING_S:
                raise
            busy = exc
            signature = _signature(home, candidate)
            if _strike(home, candidate, signature) >= SEED_ATTEMPTS:
                _refuse(home, candidate, signature)
                log.warning(
                    "a catalog an earlier version kept cannot be read and its files do "
                    "not change, so it is left where it is (%s)",
                    exc,
                )
                return None
    assert busy is not None
    raise busy


def _defer(home: Path, slug: str) -> None:
    key = (str(home), slug)
    with _remembered_lock:
        _deferred[key] = time.monotonic() + SEED_RETRY_AFTER_S
        _deferred.move_to_end(key)
        while len(_deferred) > _REMEMBERED_MAX:
            _deferred.popitem(last=False)


def _is_deferred(home: Path, slug: str) -> bool:
    with _remembered_lock:
        until = _deferred.get((str(home), slug))
        return until is not None and time.monotonic() < until


def candidates(home: Path, slug: str) -> list[Candidate]:
    """The catalogs other versions keep for *slug* that this build looks at.

    The legacy store's first, then those of the :data:`SEED_STORES_MAX` other stores
    written most recently. A list is no older than the last write of the catalog that
    holds it, so the stores left out are the ones least likely to hold the list fetched
    last. Only names and file times are read: a store is a directory with a format id's
    name, and its catalog a regular file.
    """

    def written(candidate: Candidate) -> int | None:
        try:
            status = os.lstat(home / candidate.catalog)
        except OSError:
            return None
        if not stat.S_ISREG(status.st_mode):
            return None
        return _written_ns(_signature(home, candidate))

    own = provider_store_format()
    stores: list[tuple[int, str, Candidate]] = []
    for name in _store_names(home, slug):
        if name == own:
            continue
        candidate = Candidate(
            provider_store_catalog(slug, name), provider_store_blobs(slug, name), False
        )
        at = written(candidate)
        if at is not None:
            stores.append((at, name, candidate))
    stores.sort(key=lambda entry: (entry[0], entry[1]), reverse=True)
    legacy = Candidate(legacy_pulls_catalog(slug), legacy_pulls_blobs(slug), True)
    found = [legacy] if written(legacy) is not None else []
    return found + [candidate for _at, _name, candidate in stores[:SEED_STORES_MAX]]


def _rank(candidate: Candidate, fetched: datetime | None, signature: _Signature) -> _Rank:
    main = signature[0]
    return (
        fetched is not None,
        fetched.timestamp() if fetched is not None else 0.0,
        candidate.legacy,
        main[3] if main is not None else 0,
    )


def _is_cleared(fetched: datetime | None, cleared: datetime | None) -> bool:
    """Whether a list fetched at *fetched* is one a reader cleared.

    Fetched before a reader cleared the repository, it stays cleared, and a later Reset
    only moves that time on.
    """

    return cleared is not None and (fetched is None or fetched <= cleared)


def _could_be_written(home: Path, slug: str) -> bool:
    """Whether this build's store could be created or written now. Nothing is created.

    Asked of the store's directory, or of the nearest one above it that exists, each
    verified on the way as for a private read. Raises what that verification raises for
    a directory that is not private, and :class:`FileNotFoundError` when the source has
    no directory.
    """

    for relative in (
        source_pulls_directory(slug),
        source_provider_stores(slug),
        source_directory(slug),
    ):
        try:
            return private_directory_is_writable(home, relative)
        except FileNotFoundError:
            continue
    raise FileNotFoundError(errno.ENOENT, "no source is published under this slug")


def _looked(
    home: Path,
    found: list[Candidate],
    look: Callable[[Path, str, float], Carriable | Unread | None],
    *,
    cleared: datetime | None,
    settle: bool,
    until: float,
) -> tuple[list[tuple[_Rank, Candidate, _Signature]], list[tuple[Candidate, _Signature]]]:
    """Of the candidates *found*, those *look* read, ranked, and those it could not.

    The second are the ones that read only from a copy (:class:`Unread`), most recently
    written first. Raises what *look* raises when a candidate cannot be looked at now:
    carrying a lesser one in its place would leave the better behind for good. *until*
    is the one time every look waits for its turn until.
    """

    ranked: list[tuple[_Rank, Candidate, _Signature]] = []
    unread: list[tuple[Candidate, _Signature]] = []
    for candidate in found:
        signature = _signature(home, candidate)
        if signature[0] is None or _is_refused(home, candidate, signature):
            continue
        if _size(signature) > SEED_CATALOG_MAX_BYTES:
            _refuse(home, candidate, signature)
            continue
        seen = _of_candidate(
            home,
            candidate,
            lambda by, candidate=candidate: look(home, candidate.catalog, by),
            until=until,
            settle=settle,
        )
        if isinstance(seen, Unread):
            unread.append((candidate, signature))
        elif seen is None or _is_cleared(seen.fetched_at, cleared):
            _refuse(home, candidate, signature)
        else:
            ranked.append((_rank(candidate, seen.fetched_at, signature), candidate, signature))
    ranked.sort(key=lambda entry: entry[0], reverse=True)
    unread.sort(key=lambda entry: _written_ns(entry[1]), reverse=True)
    return ranked, unread


def stand_in(
    home: Path, slug: str, *, look: Callable[[Path, str], Carriable | None]
) -> Candidate | None:
    """The earlier store a read answers from while this build's store is unborn. Blocking.

    A store that cannot be born now, because its directory cannot be written, its disk
    has no room, or another process holds it, would otherwise show a repository as never
    fetched where the version before showed what it had saved. So a read that found no
    catalog and could let none be born answers from the best candidate where that one
    stands: only its catalog, read as the catalog module reads any (*look* admits what a
    read admits, which is narrower than what a carry upgrades), and nothing of its
    payloads. Nothing is written anywhere, and nothing is settled: the store is still
    unborn, and is carried into when it can be.

    ``None`` when this build's store is born, a Reset included, on a thread whose event
    loop is running, and when no candidate stands in. A candidate this build would not
    carry does not stand in: one it refused, one past the carry's bound, and one whose
    list a reader cleared. The choice is remembered until a file of any candidate
    changes, a Reset is recorded, or a carry refuses one, so a read looks once, not
    every time.

    Raises :class:`~metabrowser.cache.local_sqlite.ReadRaceError` when none stands in
    and one could not be read because it is in use, by its owner or by another thread
    of this process, as one copying it is. The caller then knows nothing of what is
    saved, which is not that nothing is.

    Measured 2026-12-25 with ``devtools/bench_provider_seed.py --standing``, on the
    machine of the bounds above: a read answered from a store its owner closed, has
    open, or left with its log takes 1.2 to 1.4 ms, and the next 0.7 to 0.8 ms, for
    catalogs from 3.0 to 166.6 MiB. A store left with a log and no index file beside
    it is read through the pool's private copy for one request, which costs its size
    and room in the temporary folder, and past ``COPY_MAX_BYTES`` in
    :mod:`metabrowser.sqlite_access` it does not stand in. Nor does one left with a
    journal, which no read rolls back.
    """

    if _exists(home / source_pulls_catalog(slug)) or _exists(home / source_pulls_birth(slug)):
        return None
    if _on_event_loop():
        return None
    found = [(candidate, _signature(home, candidate)) for candidate in candidates(home, slug)]
    if not found:
        return None
    cleared = cleared_at(home, slug)
    # Everything the choice depends on: a carry that refuses a candidate changes no file.
    seen = (
        cleared,
        tuple(
            (candidate.catalog, signature, _is_refused(home, candidate, signature))
            for candidate, signature in found
        ),
    )
    key = (str(home), slug)
    with _remembered_lock:
        held = _standing.get(key)
        if held is not None and held[0] == seen:
            return held[1]
    best: tuple[_Rank, Candidate] | None = None
    settled = True
    in_use: ReadRaceError | None = None
    for candidate, signature in found:
        if signature[0] is None or _is_refused(home, candidate, signature):
            continue
        if _size(signature) > SEED_CATALOG_MAX_BYTES:
            continue
        try:
            carriable = look(home, candidate.catalog)
        except _CARRY_FAILURES as exc:
            settled = False  # it cannot be read now, which says nothing of the next read
            if in_use is None and isinstance(exc, ReadRaceError):
                in_use = exc
            continue
        if carriable is None or _is_cleared(carriable.fetched_at, cleared):
            continue
        rank = _rank(candidate, carriable.fetched_at, signature)
        if best is None or rank > best[0]:
            best = (rank, candidate)
    chosen = best[1] if best is not None else None
    if chosen is None and in_use is not None:
        raise in_use
    if settled:
        with _remembered_lock:
            _standing[key] = (seen, chosen)
            _standing.move_to_end(key)
            while len(_standing) > _REMEMBERED_MAX:
                _standing.popitem(last=False)
    return chosen


def ensure_born(
    home: Path,
    slug: str,
    *,
    look: Callable[[Path, str, float], Carriable | Unread | None],
    stage: Callable[[Path, Candidate, str, float], Carriable | None],
    prepare: Callable[[Path, str, Candidate, str], bool],
    wait_s: Callable[[], float],
    creating: bool,
) -> bool:
    """Carry an earlier version's catalog into this build's unborn store. Blocking.

    Returns whether the store has a catalog now, whoever published it, so a caller that
    found none looks again. The catalog module says what a catalog is:

    - *look* reads the candidate at a path below *home* where it stands and says whether
      this build can use it (``None`` when it cannot), or that it reads only from a copy
      (:data:`UNREAD`).
    - *stage* writes a whole copy of a candidate, as it stands and with nothing left
      open, to the staged file it is given, and says of the copy what *look* would.
    - *prepare* makes that copy this build's own, upgraded and with its payloads beside
      it, and returns whether it did.

    Each raises :class:`CarryDeferredError` for a failure that says nothing about what
    the candidate holds, as :class:`CandidateBusyError` when the candidate itself could
    not be read.

    *wait_s* says how long the call waits for others at a step that begins now, and so as
    long for another thread of this process as for another process. It is asked at each of
    three, so a caller gives every step a time of its own or all of them one. *look* and
    *stage* are given the time, of the monotonic clock, until which they wait for their
    turn at a candidate that another thread is reading or copying: one time for every
    look, and one for every copy, counted from when the call has the store's lock, which
    it waits *wait_s* for in between.

    The candidates *look* read are ranked by what it found. One it could not read is
    staged to be known, the most recently written first, until the best so far was
    fetched after every one left was last written: a list is no older than the catalog
    that holds it, so none of those can hold a later one. The best is then prepared from
    the copy if the staged file still holds it, and staged again if not.

    *creating* is whether the caller creates the store empty when this returns false,
    which decides what a carry that cannot be made now does. For a read it is not: the
    store stays as it is, the reason is logged, and the read answers from an earlier
    store where it stands (:func:`stand_in`), says that store is in use, or answers as
    for a repository never visited, to carry on a later call. A read also stages at
    most :data:`SEED_ATTEMPTS` candidates, and defers when settling the birth would take
    more. For a write it is, and the reason is raised, so the write fails and the store
    is still unborn: :class:`CarryDeferredError`,
    :class:`~metabrowser.cache.local_sqlite.DirLockTimeoutError` when the store's lock
    was not had in time, :class:`BirthOnEventLoopError`, or what writing the copy raised.

    Nothing is created when the store is born, when there is no candidate to carry or to
    stage, when no source is published under *slug*, or on a thread whose event loop is
    running.
    """

    catalog = source_pulls_catalog(slug)
    if _exists(home / catalog):
        return True
    if _exists(home / source_pulls_birth(slug)):
        return False
    if _on_event_loop():
        if creating and candidates(home, slug):
            raise BirthOnEventLoopError(
                "a write would create a provider store on the event loop, beside a "
                "catalog to carry into it; run the write in a worker thread"
            )
        return False
    if not creating and _is_deferred(home, slug):
        return False
    found = candidates(home, slug)
    if not found:
        return False
    carried: list[Candidate] = []
    try:
        from metabrowser.builtin_plugins.github.pull_record import ensure_pulls_directory

        # This build's side first. A candidate is looked at only while the store it would
        # be carried into can be written, with every directory the two share verified, so
        # a cache that cannot be written and a directory that is not private are never
        # held against a candidate. A write creates the store's directory here, as it
        # is about to in any case; a read creates nothing before there is a copy to make.
        try:
            if creating:
                ensure_pulls_directory(home, slug)
                if not private_directory_is_writable(home, source_pulls_directory(slug)):
                    raise PermissionError(errno.EACCES, os.strerror(errno.EACCES))
            elif not _could_be_written(home, slug):
                _defer(home, slug)
                return False
        except FileNotFoundError:
            return False
        cleared = cleared_at(home, slug)
        ranked, unread = _looked(
            home,
            found,
            look,
            cleared=cleared,
            settle=creating,
            until=time.monotonic() + wait_s(),
        )
        if not ranked and not unread:
            return False

        def build(staged: str) -> bool:
            if _exists(home / source_pulls_birth(slug)):
                return False
            staging_until = time.monotonic() + wait_s()
            copied: set[str] = set()
            # The candidate the staged file holds a whole copy of, when it holds one.
            holds: list[Candidate] = []

            def staged_as(candidate: Candidate, signature: _Signature) -> Carriable | None:
                """Stage *candidate* and say what it is, or ``None`` once it is refused."""
                first = candidate.catalog not in copied
                if first and not creating and len(copied) >= SEED_ATTEMPTS:
                    raise CarryDeferredError(
                        errno.EAGAIN, "more of what earlier versions saved than a read copies"
                    )
                copied.add(candidate.catalog)
                holds.clear()
                seen = _of_candidate(
                    home,
                    candidate,
                    lambda by: stage(home, candidate, staged, by),
                    until=staging_until,
                    settle=creating,
                )
                if seen is None or _is_cleared(seen.fetched_at, cleared):
                    _refuse(home, candidate, signature)
                    return None
                holds.append(candidate)
                return seen

            known = list(ranked)
            for candidate, signature in unread:
                best = max(known, key=lambda entry: entry[0], default=None)
                if (
                    best is not None
                    and best[0][0]
                    and best[0][1] * 1e9 > _written_ns(signature) + _FILE_TIME_SLACK_NS
                ):
                    # The best was fetched after this one was last written, and so after
                    # every one that follows it: none of them holds a later list.
                    break
                seen = staged_as(candidate, signature)
                if seen is not None:
                    known.append(
                        (_rank(candidate, seen.fetched_at, signature), candidate, signature)
                    )
            known.sort(key=lambda entry: entry[0], reverse=True)
            # A write settles the birth now, so it goes on to the last candidate.
            for _ranked_as, candidate, signature in known:
                if holds != [candidate] and staged_as(candidate, signature) is None:
                    continue
                holds.clear()
                if prepare(home, slug, candidate, staged):
                    carried.append(candidate)
                    return True
                _refuse(home, candidate, signature)
            return False

        if not creating:
            try:
                ensure_pulls_directory(home, slug)
            except FileNotFoundError:
                return False
            except OSError as exc:
                if exc.errno not in _NOT_WRITABLE:
                    raise
                _defer(home, slug)
                return False
            if not private_directory_is_writable(home, source_pulls_directory(slug)):
                _defer(home, slug)
                return False
        LOCAL_SQLITE_POOL.initialize_from(home, catalog, build, timeout_s=wait_s())
    except (DirLockTimeoutError, CarryDeferredError) as exc:
        if creating:
            raise
        _defer(home, slug)
        log.debug("nothing is carried into the store of %s just now: %s", slug, exc)
    except _CARRY_FAILURES as exc:
        if creating:
            raise
        _defer(home, slug)
        log.warning(
            "could not carry what an earlier version kept for %s into this build's "
            "store (%s); a later read tries again",
            slug,
            exc,
        )
    published = _exists(home / catalog)
    if carried and published:
        log.info(
            "carried the catalog of %s from %s into this build's store",
            slug,
            "the store of the versions before provider stores"
            if carried[0].legacy
            else "another provider format's store",
        )
    return published


__all__ = [
    "SEED_ATTEMPTS",
    "SEED_BLOBS_MAX",
    "SEED_BLOB_BYTES_MAX",
    "SEED_CATALOG_MAX_BYTES",
    "SEED_READ_WAIT_S",
    "SEED_RETRY_AFTER_S",
    "SEED_STORES_MAX",
    "UNREAD",
    "BirthOnEventLoopError",
    "Candidate",
    "CandidateBusyError",
    "Carriable",
    "CarryDeferredError",
    "CarryWaitsError",
    "StoreBirth",
    "Unread",
    "candidates",
    "cleared_at",
    "ensure_born",
    "forget_candidates",
    "record_reset",
    "stand_in",
]
