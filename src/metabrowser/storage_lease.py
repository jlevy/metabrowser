"""Lifetime ownership of shared leases, without loading storage for plain browsing."""

from __future__ import annotations

import os
import threading
from collections.abc import Callable, Generator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(eq=False, slots=True)
class CacheUseScope:
    """All the cache roots used by one application or CLI invocation."""

    roots: set[tuple[int, int]] = field(default_factory=set[tuple[int, int]])
    closed: bool = False
    workers: dict[object, Callable[[], None]] = field(default_factory=dict)
    parent: CacheUseScope | None = None


@dataclass(slots=True)
class _Lease:
    fd: int
    spellings: set[Path]
    scopes: set[CacheUseScope]
    epoch: object = field(default_factory=object)


_PROCESS = CacheUseScope()
_CURRENT: ContextVar[CacheUseScope] = ContextVar("metabrowser_cache_use", default=_PROCESS)
_LEASES: dict[tuple[int, int], _Lease] = {}
_lease_lock = threading.Lock()


@contextmanager
def bind_cache_use(scope: CacheUseScope) -> Generator[None]:
    """Bind a runtime's scope in a request task that did not inherit its context."""

    token = _CURRENT.set(scope)
    try:
        yield
    finally:
        _CURRENT.reset(token)


@contextmanager
def cache_use_scope(*, inherit: bool = False, reuse: bool = False) -> Generator[CacheUseScope]:
    """Own cache leases for this runtime, including leases first used by its workers."""

    parent = _CURRENT.get()
    if reuse and parent is not _PROCESS:
        yield parent
        return
    scope = CacheUseScope()
    if inherit:
        # A detached task can take over ownership before its viewer's scope closes.
        with _lease_lock:
            scope.closed = parent.closed
            for root in parent.roots:
                _add_owner(_LEASES[root], root, scope)
    with bind_cache_use(scope):
        try:
            yield scope
        finally:
            _close_scope(scope)


def _close_scope(scope: CacheUseScope) -> None:
    with _lease_lock:
        scope.closed = True
        cancel_workers = tuple(scope.workers.values())
        for root in scope.roots:
            lease = _LEASES[root]
            lease.scopes.remove(scope)
            if not lease.scopes:
                del _LEASES[root]
                # Closing this copy leaves the lock with any surviving child.
                os.close(lease.fd)
        scope.roots.clear()
    for cancel in cancel_workers:
        cancel()


def bound_cache_worker[ResultT](
    work: Callable[[], ResultT], *, cancel: Callable[[], None] | None = None
) -> Callable[[], ResultT | None]:
    """Carry lease lifetime into a synchronous plugin worker on a separate thread."""

    parent = _CURRENT.get()

    def run() -> ResultT | None:
        scope = CacheUseScope(parent=parent)
        with _lease_lock:
            closed = parent.closed
            if not closed:
                for root in parent.roots:
                    _add_owner(_LEASES[root], root, scope)
                if cancel is not None:
                    parent.workers[scope] = cancel
        if closed:
            if cancel is not None:
                cancel()
            return None
        try:
            with bind_cache_use(scope):
                return work()
        finally:
            _close_scope(scope)
            if cancel is not None:
                with _lease_lock:
                    del parent.workers[scope]

    return run


def _add_owner(lease: _Lease, root: tuple[int, int], scope: CacheUseScope) -> None:
    lease.scopes.add(scope)
    scope.roots.add(root)


def cache_use_retained(home: Path) -> bool:
    """Whether this runtime already holds the lease for this name of the root."""

    return cache_use_epoch(home) is not None


def cache_use_epoch(home: Path) -> object | None:
    """Identity of the current continuous lease, for memory derived from its payloads."""

    scope = _CURRENT.get()
    with _lease_lock:
        for root in scope.roots:
            lease = _LEASES[root]
            if home in lease.spellings:
                return lease.epoch
        return None


def retain_cache_use(home: Path, *, create: bool = False) -> None:
    """Acquire the root's shared lease on the first payload access in this scope."""

    from metabrowser.cache.locks import (
        CACHE_USE_LOCK_PATH,
        open_cache_use_lease,
        require_same_cache_root,
    )
    from metabrowser.home import (
        PrivateStorageError,
        PrivateStorageLocation,
        PrivateStorageViolation,
        _verified_directory,
    )

    scope = _CURRENT.get()
    with _lease_lock:
        if scope.closed:
            raise PrivateStorageError(
                PrivateStorageViolation.UNVERIFIABLE,
                PrivateStorageLocation.HOME,
                home,
                detail="the Metabrowser runtime has closed",
            )
        with _verified_directory(home, "", shared="refuse", create=False) as (root_fd, _):
            root = os.fstat(root_fd)
            identity = (root.st_dev, root.st_ino)
            lease = _LEASES.get(identity)
            if lease is None:
                canonical = home.resolve()
                fd = open_cache_use_lease(home, create=create, exclusive=False, root_fd=root_fd)
                lease = _LEASES[identity] = _Lease(fd, {home, canonical}, set())
            else:
                require_same_cache_root(home, root_fd)
                held = os.fstat(lease.fd)
                current = os.lstat(home / CACHE_USE_LOCK_PATH)
                if held.st_nlink != 1 or (held.st_dev, held.st_ino) != (
                    current.st_dev,
                    current.st_ino,
                ):
                    raise PrivateStorageError(
                        PrivateStorageViolation.UNVERIFIABLE,
                        PrivateStorageLocation.ENTRY,
                        home / CACHE_USE_LOCK_PATH,
                        detail="the cache use lock changed while it was held",
                    )
                lease.spellings.add(home)
            _add_owner(lease, identity, scope)
            if scope.parent is not None and not scope.parent.closed:
                _add_owner(lease, identity, scope.parent)


@contextmanager
def inherited_cache_use(path: Path) -> Generator[tuple[int, ...]]:
    """Keep the shared description through spawn when a Git child uses cached Git data."""

    descriptors: list[int] = []
    try:
        with _lease_lock:
            if _LEASES:
                from metabrowser.cache.paths import REPOSITORY_STORES, STAGING

                descriptors.extend(
                    os.dup(lease.fd)
                    for lease in _LEASES.values()
                    if any(
                        path.is_relative_to(home / area)
                        for home in lease.spellings
                        for area in (REPOSITORY_STORES, STAGING)
                    )
                )
        yield tuple(descriptors)
    finally:
        for fd in descriptors:
            os.close(fd)


def _fork_child() -> None:
    global _lease_lock
    # Only subprocesses explicitly passed a descriptor may retain it after a fork.
    for lease in _LEASES.values():
        os.close(lease.fd)
        for scope in lease.scopes:
            scope.roots.clear()
            scope.workers.clear()
    _LEASES.clear()
    _CURRENT.set(_PROCESS)
    _lease_lock = threading.Lock()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_fork_child)
