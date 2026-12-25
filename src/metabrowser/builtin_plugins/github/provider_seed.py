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
(:func:`~metabrowser.cache.paths.legacy_pulls_catalog`) and the store of every other
format in the source. The catalog module says which it can use and when each one's list
was fetched. The one fetched most recently is carried, and a catalog with no list comes
after any with one. Two with one fetch time are a store and a copy of it, so the legacy
store goes first, and then the catalog file written last. A candidate this build cannot
use, one a newer version wrote or one SQLite cannot read among them, is skipped and
never opened for writing. One that was skipped or failed is not looked at again in this
process until its files change.

**A candidate is only read.** Nothing is created, written, renamed, or removed in its
directory, and no lock is taken there: it is read through the pool's read connection,
which validates a lock-free read against the file's identity, size, and times before
and after, so a copy that an owner's write crossed is discarded and made again. The
exception is the one SQLite itself makes for any reader of a database that a live
process has open with a write-ahead log: a reader mark in that log's ``-shm`` index,
which holds no data.

**What a failure leaves.** The copy is built under a name of its own beside the catalog
and renamed into place without replacing
(:meth:`~metabrowser.cache.local_sqlite.LocalSqlitePool.initialize_from`), under the
store's maintenance lock. Before the rename the store has no catalog and is still
unborn: the next call removes the abandoned copy and carries again. After it the
catalog is whole. Reset records the birth before it removes anything, under the same
lock, so a crash in the middle of a Reset leaves a born store.

A store is created empty only by a Reset or when nothing beside it can be carried,
which is a judgment about the candidates and never about this moment. When the carry
cannot be made now (:class:`CarryDeferredError`: no room on this disk, or a candidate's
owner holds it locked; another process holds this store's lock), a read answers from
the store as it stands and the write that asked fails with that reason, so the store is
still unborn when the reason has passed.

**Bounds.** One catalog is carried, of at most :data:`SEED_CATALOG_MAX_BYTES`, with at
most :data:`SEED_BLOBS_MAX` payloads of :data:`SEED_BLOB_BYTES_MAX` together; at most
:data:`SEED_STORES_MAX` stores are looked at; a read copies at most
:data:`SEED_ATTEMPTS` candidates and waits at most :data:`SEED_READ_WAIT_S` for another
process that is carrying. The measurements that set them are beside each, and
``devtools/bench_provider_seed.py`` makes them again.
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

from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL, DirLockTimeoutError
from metabrowser.cache.locks import is_entry_name
from metabrowser.cache.paths import (
    legacy_pulls_blobs,
    legacy_pulls_catalog,
    provider_store_birth,
    provider_store_blobs,
    provider_store_catalog,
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
# under 1.3): the first read of an unborn store, from finding no catalog to its answer,
# as the median of 5 with the slowest. Beside a catalog of this schema: 30 ms (36) for
# 3.1 MiB, 207 ms (209) for 29.4 MiB, 978 ms (1,004) for 145.3 MiB, and 2,928 ms (2,979)
# for 474.2 MiB, so about 6.5 ms a MiB. Beside one of schema 5, whose upgrade builds the
# title index and is the costliest: 45 ms (47) for 3.5 MiB, 396 ms (466) for 33.8 MiB,
# 1,778 ms (2,100) for 167.1 MiB, and 5,459 ms (6,024) for 501.8 MiB, so about 11 ms a
# MiB. The bound is therefore a carry of three to six seconds, once for a repository,
# where the same list from GitHub is thousands of requests.
SEED_CATALOG_MAX_BYTES: Final = 512 * 1024 * 1024
# How many stores of other formats are looked at. A source holds one for each provider
# format that ever opened it and was not yet collected.
SEED_STORES_MAX: Final = 32
# How long a read waits for another process or thread that is carrying into the same
# store, after which it answers from the store as it stands and the next read finds the
# rows. Above the slowest carry measured at the bounds, 6.0 s for the catalog, 0.8 s to
# choose the payloads, and 0.8 s to copy them, so that a read arriving second still sees
# the rows; on a slower disk the wait can end first, and that read answers as for a
# repository not yet fetched.
SEED_READ_WAIT_S: Final = 10.0
# How many payloads are carried with a catalog, and how many bytes of them. Kinds of
# payload take turns, each giving the one it observed most recently
# (pull_catalog._pointers_in_turn), so what a repository has one of is carried however
# many payloads of pull requests were observed after it, and of what a pull request has
# (its record, changed files, timeline, core, and checks) the some hundreds observed
# last. The rest are fetched when next wanted.
#
# Measured as above, with the payloads in equal numbers of five kinds. A payload costs
# its file, not its size: 2,048 of 8 KiB added 554 ms to a carry (761 against 207,
# 270 us each), and 2,048 of 64 KiB, which is the byte bound, 704 ms (736 against 32,
# 344 us each); 500 added 225 ms, and 4,096 of one kind, before the count was set,
# 1,056 ms. So the two bounds hold the copying under a second. Choosing them reads
# every pointer the catalog holds (--pointers in the same tool): 21 ms (24) among
# 20,000, 64 ms (66) among 100,000, 226 ms (258) among 500,000, and 795 ms (814) among
# 2,000,000, which is a catalog at its bound that holds pointers and nothing else.
SEED_BLOBS_MAX: Final = 2048
SEED_BLOB_BYTES_MAX: Final = 128 * 1024 * 1024
# How many candidates one call copies before giving up: the best, and the next if the
# best turned out not to be usable once it was copied.
SEED_ATTEMPTS: Final = 2
# How long reads leave a store alone after a carry into it was deferred. A deferred
# carry has already waited out SQLite's busy timeout, filled the disk, or found that
# this store cannot be written, and every read of an unborn store would otherwise look
# at the candidates and do that again.
SEED_RETRY_AFTER_S: Final = 10.0
# Refused candidates and deferred stores remembered in a process, oldest first out.
_REMEMBERED_MAX: Final = 256
# The most a birth record is read as; one is a line.
_BIRTH_MAX_BYTES: Final = 4096
_STAMP: Final = "%Y-%m-%dT%H:%M:%SZ"

# What a failed carry raises that the caller of a read does not hear about.
_CARRY_FAILURES: Final = (OSError, PrivateStorageError, sqlite3.Error, ValueError)
# Why this build's store cannot be created at all, which is said elsewhere.
_NOT_WRITABLE: Final = frozenset({errno.EACCES, errno.EPERM, errno.EROFS})


class CarryDeferredError(OSError):
    """What an earlier version kept cannot be carried just now, for a reason that passes.

    Raised by the catalog module's ``look`` and ``copy`` when the failure says nothing
    about the candidate: this disk has no room for the copy, or the candidate's owner
    holds it locked. The store stays unborn, to be carried into when the reason is gone.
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


type _Stat = tuple[int, int, int, int]
type _Signature = tuple[_Stat | None, _Stat | None]

_remembered_lock = threading.Lock()
_refused: OrderedDict[tuple[str, str], _Signature] = OrderedDict()
_deferred: OrderedDict[tuple[str, str], float] = OrderedDict()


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
    """The stores the source holds, one for a provider format, by name.

    Only names are read, and at most :data:`SEED_STORES_MAX` directory entries.
    """

    names: list[str] = []
    with contextlib.suppress(OSError), os.scandir(home / source_provider_stores(slug)) as entries:
        for index, entry in enumerate(entries):
            if index >= SEED_STORES_MAX:
                break
            if is_entry_name(entry.name):
                names.append(entry.name)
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
    return _stat_signature(catalog), _stat_signature(catalog.with_name(catalog.name + "-wal"))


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
    """Every catalog another version keeps for *slug*, the legacy store's first.

    Only names are read: a store is a directory with a format id's name, and its catalog
    a regular file. At most :data:`SEED_STORES_MAX` directory entries are looked at.
    """

    found: list[Candidate] = []
    own = provider_store_format()
    stores = [Candidate(legacy_pulls_catalog(slug), legacy_pulls_blobs(slug), True)]
    stores += [
        Candidate(provider_store_catalog(slug, name), provider_store_blobs(slug, name), False)
        for name in _store_names(home, slug)
        if name != own
    ]
    for candidate in stores:
        try:
            status = os.lstat(home / candidate.catalog)
        except OSError:
            continue
        if stat.S_ISREG(status.st_mode):
            found.append(candidate)
    return found


def _ranked(
    home: Path, slug: str, look: Callable[[Path, str], Carriable | None]
) -> list[tuple[Candidate, _Signature]]:
    """The candidates this build can carry, best first, each with the files it was seen as.

    Raises what *look* raises when one cannot be looked at: carrying a lesser one in
    its place would leave the better behind for good.
    """

    ranked: list[tuple[tuple[bool, float, bool, int], Candidate, _Signature]] = []
    cleared = cleared_at(home, slug)
    for candidate in candidates(home, slug):
        signature = _signature(home, candidate)
        main, log_ = signature
        if main is None or _is_refused(home, candidate, signature):
            continue
        if main[2] + (log_[2] if log_ is not None else 0) > SEED_CATALOG_MAX_BYTES:
            _refuse(home, candidate, signature)
            continue
        seen = look(home, candidate.catalog)
        if seen is None:
            _refuse(home, candidate, signature)
            continue
        fetched = seen.fetched_at
        if cleared is not None and (fetched is None or fetched <= cleared):
            # Fetched before a reader cleared the repository: it stays cleared, and a
            # later Reset only moves that time on.
            _refuse(home, candidate, signature)
            continue
        key = (
            fetched is not None,
            fetched.timestamp() if fetched is not None else 0.0,
            candidate.legacy,
            main[3],
        )
        ranked.append((key, candidate, signature))
    ranked.sort(key=lambda entry: entry[0], reverse=True)
    return [(candidate, signature) for _key, candidate, signature in ranked]


def ensure_born(
    home: Path,
    slug: str,
    *,
    look: Callable[[Path, str], Carriable | None],
    copy: Callable[[Path, str, Candidate, str], bool],
    wait_s: float,
    creating: bool,
) -> bool:
    """Carry an earlier version's catalog into this build's unborn store. Blocking.

    Returns whether the store has a catalog now, whoever published it, so a caller that
    found none looks again. *look* reads the candidate at a path below *home* and says
    whether this build can use it (``None`` when it cannot). *copy* writes a candidate,
    upgraded and with nothing left open, to the empty staged file it is given and
    returns whether it did. Either raises :class:`CarryDeferredError` for a failure that
    says nothing about the candidate.

    *creating* is whether the caller creates the store empty when this returns false,
    which decides what a carry that cannot be made now does. For a read it is not: the
    store stays as it is, the reason is logged, and the read answers as for a repository
    never visited, to carry on a later call. For a write it is, and the reason is
    raised, so the write fails and the store is still unborn: :class:`CarryDeferredError`,
    :class:`~metabrowser.cache.local_sqlite.DirLockTimeoutError` after *wait_s* without
    the store's lock, :class:`BirthOnEventLoopError`, or what writing the copy raised.

    Nothing is created when the store is born, when no candidate can be carried, when
    no source is published under *slug*, or on a thread whose event loop is running.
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
    carried: list[Candidate] = []
    try:
        ranked = _ranked(home, slug, look)
        if not ranked:
            return False
        from metabrowser.builtin_plugins.github.pull_record import ensure_pulls_directory

        def build(staged: str) -> bool:
            if _exists(home / source_pulls_birth(slug)):
                return False
            # A write settles the birth now, so it goes on to the last candidate.
            for candidate, signature in ranked if creating else ranked[:SEED_ATTEMPTS]:
                if copy(home, slug, candidate, staged):
                    carried.append(candidate)
                    return True
                _refuse(home, candidate, signature)
            return False

        try:
            ensure_pulls_directory(home, slug)
        except FileNotFoundError:
            return False
        except OSError as exc:
            if creating or exc.errno not in _NOT_WRITABLE:
                raise
            _defer(home, slug)
            return False
        if not private_directory_is_writable(home, source_pulls_directory(slug)):
            _defer(home, slug)
            return False
        LOCAL_SQLITE_POOL.initialize_from(home, catalog, build, timeout_s=wait_s)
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
    "BirthOnEventLoopError",
    "Candidate",
    "Carriable",
    "CarryDeferredError",
    "StoreBirth",
    "candidates",
    "cleared_at",
    "ensure_born",
    "record_reset",
]
