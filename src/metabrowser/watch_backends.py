"""Filesystem observation backends owned by an opened inventory provider.

Single entry point :func:`run_watcher` spawns a long-running task that submits
typed, bounded ``RefreshRequest`` values whenever the filesystem under the
served root reports an mtime, create, or delete event. The selected provider
verifies each hint and owns all retained-state mutation.

Debugging a "no live updates" report? See ``docs/realtime-debugging.md``, which walks
the producer/consumer chain layer by layer and names the DEBUG log line that proves each
layer is healthy. ``docs/project/architecture/arch-inventory-engine-python.md`` describes
this watcher.

Backend selection is by **filesystem type** at startup:

* ``_NATIVE_FS_TYPES`` → ``watchfiles.awatch`` with the platform's native inotify,
  FSEvents, or kqueue driver.
* ``_POLLING_FS_TYPES`` → ``watchfiles.awatch(force_polling=True)``, at the poll delay
  :func:`run_watcher` sets. Slower, but it works on remote mounts where native watchers
  do not see remote writes, so polling is the correctness fallback.
* An unknown or unrecognized type → polling, with a warning naming an unrecognized type
  so such mounts surface in logs.

We do not branch by OS; ``watchfiles`` handles the per-platform
native-driver choice. Only the local-vs-polling distinction
lives here.

``awatch`` runs with the library's default batching (``debounce`` and ``step``) and its
default filter, ``watchfiles.DefaultFilter``, which drops changes under directories such
as ``node_modules`` and ``__pycache__`` that the walker does index; those paths are not
observed live.

A directory this process cannot read cannot be watched natively, and one such directory
anywhere below the root refuses the whole recursive watch. :func:`run_watcher` then
watches around it (:func:`_plan_around_unreadable`), so every directory it can read as the
watch installs stays observed, and its status names the unreadable ones as
``unobserved``, a snapshot taken then. A root with more directories than
``_PLAN_DIRECTORY_LIMIT`` is not planned: the watch fails, announced, as it did before. A
tree created or moved in later that holds an unreadable directory is watched by
``notify``'s own walk, which drops the refusal, and every directory after it in that walk
goes unwatched without notice, as in a root that held none when its watch installed
(``mb-vw0s``).

Output: each detected batch resolves to bounded, deduplicated relative paths and
observation labels. Watch labels are hints, not truth: the owning provider must stat and
reconcile each path before publishing a change.

The watcher is additive to (not a replacement for) the
inventory walker: the walker does the initial scan; the watcher
keeps it live thereafter.
"""

from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import sys
import threading
from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from watchfiles import Change, awatch, watch

from metabrowser.fs_paths import is_visible_segment as _is_visible_segment
from metabrowser.inventory_engine.contract import (
    MAX_COMMAND_PATHS,
    ObservationKind,
    RefreshObservation,
    RefreshReceipt,
    RefreshRequest,
    canonical_inventory_path,
)

LOG = logging.getLogger(__name__)


# ── Capability detection by fs type ──────────────────────────


# fs types that work fine with native filesystem watchers.
_NATIVE_FS_TYPES: frozenset[str] = frozenset(
    {
        "apfs",
        "hfs",
        "hfsplus",
        "ext2",
        "ext3",
        "ext4",
        "btrfs",
        "xfs",
        "zfs",
        "tmpfs",
    }
)

# Known-bad fs types (remote mounts where native watchers either
# don't fire or only see local-process writes). We force polling
# on these AND log a warning so the operator knows the watcher is
# in fallback mode.
_POLLING_FS_TYPES: frozenset[str] = frozenset(
    {
        "nfs",
        "nfs4",
        "cifs",
        "smbfs",
        "smb3",
        "fuse",
        "fuse.gcsfuse",
        "fuse.sshfs",
        "fuse.mutagen-agent",
        "afpfs",
    }
)


WatchMode = Literal["native", "polling"]


@dataclass(frozen=True, slots=True)
class WatcherStatus:
    """Provider-facing observation health without application wire types.

    ``unobserved`` names the visible directories a running watch leaves out because this
    process cannot read them, as canonical paths below the root in sorted order: changes
    below them are not seen. It is a snapshot taken as the watch installed, which no later
    change to the tree updates (``mb-vw0s``).
    """

    mode: WatchMode
    state: Literal["running", "failed"]
    reason: str
    detail: str = ""
    unobserved: tuple[str, ...] = ()


def _longest_prefix_fs(target: str, entries: list[tuple[str, str]]) -> str:
    best: tuple[int, str] = (-1, "")
    for mp, fs_type in entries:
        if (target == mp or target.startswith(mp.rstrip("/") + "/")) and len(mp) > best[0]:
            best = (len(mp), fs_type)
    return best[1]


def _read_linux_mountinfo() -> list[tuple[str, str]]:
    entries: list[tuple[str, str]] = []
    with open("/proc/self/mountinfo", encoding="utf-8") as fh:
        for line in fh:
            # Format (per Linux man procfs):
            #   ...mount_point - fs_type source super_options
            if " - " not in line:
                continue
            left, _, right = line.partition(" - ")
            left_parts = left.split()
            right_parts = right.split()
            if len(left_parts) < 5 or not right_parts:
                continue
            entries.append((left_parts[4], right_parts[0]))
    return entries


def _read_darwin_mounts() -> list[tuple[str, str]]:
    # `mount` output: "/dev/disk3s1s1 on / (apfs, sealed, ...)".
    # Parse the mount point (between " on " and " (") and the fs
    # type (first token inside the parens).
    out = subprocess.run(
        ["/sbin/mount"],
        capture_output=True,
        text=True,
        check=True,
        timeout=5,
    ).stdout
    entries: list[tuple[str, str]] = []
    for line in out.splitlines():
        if " on " not in line or "(" not in line:
            continue
        _, _, rest = line.partition(" on ")
        mp, _, opts = rest.partition(" (")
        fs_type = opts.split(",", 1)[0].strip().rstrip(")").strip().lower()
        if mp and fs_type:
            entries.append((mp, fs_type))
    return entries


def detect_fs_type(path: Path) -> str:
    """Return the filesystem type underlying *path*, or empty
    string when undetermined.

    Linux: parse ``/proc/self/mountinfo``.
    macOS: parse ``mount(8)`` output (``stat -f`` doesn't expose
    the fs name; ``statfs(2)`` requires fragile ctypes against a
    versioned struct, and a one-shot subprocess at startup is
    cheap).
    """

    try:
        if sys.platform == "darwin":
            entries = _read_darwin_mounts()
        else:
            entries = _read_linux_mountinfo()
    except (OSError, subprocess.SubprocessError):
        return ""
    return _longest_prefix_fs(str(path.resolve()), entries)


def select_watch_mode(path: Path) -> tuple[WatchMode, str]:
    """Choose ``native`` vs ``polling`` for a watcher rooted at
    *path*. Returns ``(mode, reason)`` so the capabilities
    surface (``/api/capabilities``) can show the operator why
    the badge says what it does."""

    # Match watchfiles' documented opt-in while reporting the backend we actually start.
    # Its false spellings leave filesystem selection (including remote polling) intact.
    force_polling = os.environ.get("WATCHFILES_FORCE_POLLING", "").lower()
    if force_polling and force_polling not in {"false", "disable", "disabled"}:
        return "polling", "env=WATCHFILES_FORCE_POLLING"

    fs_type = detect_fs_type(path)
    if not fs_type:
        return "polling", "fs-type-unknown"
    if fs_type in _NATIVE_FS_TYPES:
        return "native", f"fs={fs_type}"
    if fs_type in _POLLING_FS_TYPES:
        return "polling", f"fs={fs_type}"
    LOG.warning(
        "watch_backends: unrecognized fs type %r at %s; defaulting to polling. "
        "If native watch should work here, add the type to _NATIVE_FS_TYPES.",
        fs_type,
        path,
    )
    return "polling", f"fs={fs_type}-unrecognized"


# ── Watching around unreadable directories ──────────────────
#
# A native recursive watch is ``notify``'s (8.0.0, the version ``watchfiles`` 1.2.0
# builds on). On inotify it walks the tree depth first in directory order, following
# symbolic links to directories, and adds a watch to each directory it meets; a
# directory this process cannot read refuses its watch, and that refusal ends the walk.
# ``watchfiles`` then raises PermissionError and nothing is watched. Its
# ``ignore_permission_denied`` swallows the refusal but not the ended walk: measured on
# 2026-11-30 with eight readable directories beside one unreadable one, the watch saw
# changes only in the directories its walk met first, before the unreadable one, so how
# many depends on directory order. And it swallows every other refusal while the watch is
# installed, an exhausted watch limit among them.
#
# So the plan lists the directories to watch explicitly, from one walk of the root that
# follows no link (`_survey`). Two kinds of entry can end a walk that meets them: a
# directory this process cannot read, and a symbolic link to a directory, below which the
# walk may meet one anywhere, outside the root too (a link to ``/`` took a walk that
# followed it through ``/proc`` and ``/sys``). Every directory that holds either kind,
# and every directory above one, is watched recursively, which watches it itself before
# its walk can end, and makes ``notify`` add a watch to each directory later created in
# it; that walk may end, so the plan has to ignore refusals. Every child directory of
# those that is neither one of them, nor unreadable, nor a link is watched recursively
# too, and its walk meets neither kind, so it watches everything below it. A refusal the
# plan ignores is caught afterwards by a probe (`_watch_refusal`).
#
# No link is a path of the plan's own. inotify gives a link to a directory and the
# directory one watch, which ``notify`` names by whichever path added it last and removes
# when any path that added it is removed: given as a path, a link made changes in its
# target arrive named through the link, misnamed once the link was retargeted, and
# removing the link unwatched the target. The recursive walks of the directories above
# still follow links, as a healthy root's one walk does (``watchfiles`` does not expose
# ``notify``'s ``follow_symlinks``; `mb-oeiz`), so they are given first, and each readable
# child's own walk last, which names its watches by their own paths.
#
# The server's start waits for the plan, so `_PLAN_DIRECTORY_LIMIT` bounds it.


# How many directories the plan's walk lists before it gives up, so that a watch refused
# for permission in a larger root ends as it would without a plan: failed, and announced.
# The provider's walk, and so the server's start, waits for the planned watch, whose cost
# is linear in the directories below the root: the plan lists each, and the planned watch
# then adds a watch to each, some twice. Measured on 2026-11-30 on a 4-core Linux VM
# (ext4, warm cache) as how much later the Python provider's ``open`` returned than it did
# before plans existed, on trees with one unreadable directory: 0.1-0.3 s at 5,400
# directories, 0.3-0.6 s at 9,700, 0.4-0.9 s at 20,500, and 1.2-1.8 s at 43,200, of which
# the plan's walk was 0.03-0.08, 0.09, 0.13-0.21, and 0.34-0.52 s. This bound keeps that
# under a second there; a root past it pays only the walk to the bound, 0.1-0.3 s.
_PLAN_DIRECTORY_LIMIT = 20_000

# How many unreadable directories the log line names before it elides the rest; the
# provider's state names them all, up to its own bound.
_LOGGED_UNOBSERVED = 3


@dataclass(frozen=True, slots=True)
class _WatchPlan:
    """The paths one native watch is given, and what it leaves out."""

    paths: tuple[str, ...]
    # Whether some paths' walks may end before they reach every directory below them,
    # so the watch must ignore refused watches while it installs.
    walks_may_end: bool = False
    # `WatcherStatus.unobserved`.
    unobserved: tuple[str, ...] = ()


class _TooManyDirectories(Exception):
    """The plan's walk has listed `_PLAN_DIRECTORY_LIMIT` directories, with more to list."""


@dataclass(frozen=True, slots=True)
class _Survey:
    """What a walk of the root that follows no link finds that can end a watch's walk."""

    # Each directory this process cannot list.
    unreadable: tuple[str, ...]
    # Each directory that holds a symbolic link to a directory.
    link_holders: tuple[str, ...]


_ChildKind = Literal["directory", "link"]


def _child_kind(entry: os.DirEntry[str]) -> _ChildKind | None:
    """``"directory"`` for a directory, ``"link"`` for a symbolic link to one, and
    ``None`` for anything else, or for an entry that cannot be stat'ed, which ``notify``'s
    walk skips too."""

    try:
        if entry.is_symlink():
            return "link" if entry.is_dir() else None
        return "directory" if entry.is_dir(follow_symlinks=False) else None
    except OSError:
        return None


def _child_directories(path: str) -> list[tuple[str, _ChildKind]]:
    """The directories and links to directories in directory *path*, as `_child_kind`
    names them."""

    with os.scandir(path) as listing:
        return [(entry.path, kind) for entry in listing if (kind := _child_kind(entry))]


def _survey(top: str, stopped: threading.Event) -> _Survey | None:
    """Each directory at or below *top* that this process cannot read, and each that
    holds a symbolic link to a directory, from a walk that follows no link; ``None`` once
    *stopped* is set.

    It enters hidden directories, which the native watch watches too. It raises
    `_TooManyDirectories` rather than list more than `_PLAN_DIRECTORY_LIMIT` directories.
    """

    unreadable: list[str] = []
    link_holders: list[str] = []
    pending = [top]
    listed = 0
    while pending:
        if stopped.is_set():
            return None
        if listed == _PLAN_DIRECTORY_LIMIT:
            raise _TooManyDirectories(
                f"the root holds more than {_PLAN_DIRECTORY_LIMIT} directories, more than "
                "the watcher lists to watch around a directory it cannot read"
            )
        listed += 1
        path = pending.pop()
        try:
            children = _child_directories(path)
        except PermissionError:
            unreadable.append(path)
            continue
        except OSError:
            # Gone, or no longer a directory, since its parent was listed.
            continue
        if any(kind == "link" for _child, kind in children):
            link_holders.append(path)
        pending.extend(child for child, kind in children if kind == "directory")
    return _Survey(unreadable=tuple(unreadable), link_holders=tuple(link_holders))


def _nameable(path: str) -> bool:
    """Whether ``watchfiles`` can be given *path*: it takes paths as UTF-8 strings, so a
    name the filesystem gave as undecodable bytes cannot reach it."""

    try:
        path.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _plan_around_unreadable(
    root: Path,
    hidden_allowlist: Collection[str] | None,
    stopped: threading.Event,
) -> _WatchPlan | None:
    """A watch of every directory below *root* this process can read; ``None`` once
    *stopped* is set, or when the root itself cannot be read, so nothing can be watched.

    It runs where a recursive watch of the root was refused for permission, so it lists
    the tree once more, directories only (see the section comment), and raises
    `_TooManyDirectories` where that would list more than `_PLAN_DIRECTORY_LIMIT`.
    """

    top = str(root)
    survey = _survey(top, stopped)
    if survey is None:
        return None
    unreadable = frozenset(survey.unreadable)
    if top in unreadable:
        return None
    if not unreadable and not survey.link_holders:
        # Read since the refusal: watch the root again, refusals and all.
        return _WatchPlan(paths=(top,))
    # The directories whose walks may end: each that holds an unreadable directory or a
    # link to a directory, and each above one.
    ancestors: set[str] = set()
    for start in (*(os.path.dirname(path) for path in unreadable), *survey.link_holders):
        directory = start
        while directory not in ancestors and len(directory) >= len(top):
            ancestors.add(directory)
            directory = os.path.dirname(directory)
    beside: set[str] = set()
    for directory in ancestors:
        if stopped.is_set():
            return None
        try:
            children = _child_directories(directory)
        except OSError:
            continue
        beside.update(
            child
            for child, kind in children
            if kind == "directory" and child not in ancestors and child not in unreadable
        )
    # An undecodable name cannot be given to `watchfiles`; it also cannot report a change
    # below one (it fails the watch on such a path), so leaving it out loses nothing more.
    paths = tuple(path for path in (*sorted(ancestors), *sorted(beside)) if _nameable(path))
    unobserved = sorted(
        canonical_inventory_path(rel)
        for path in unreadable
        if _is_visible_segment(rel := Path(path).relative_to(root).as_posix(), hidden_allowlist)
    )
    return _WatchPlan(paths=paths, walks_may_end=True, unobserved=tuple(unobserved))


def _watch_refusal(root: Path) -> OSError | None:
    """Whether a new native watch of *root* is refused now: the refusal, or ``None``.

    A watch planned around unreadable directories ignores refusals while it installs, an
    exhausted inotify watch limit among them, so it cannot report that it watched only
    part of the tree. A limit the install exhausted still refuses one more watch right
    after, so this asks for one, with ``watchfiles``' own watch of *root* alone, already
    told to stop.
    """

    stop = threading.Event()
    stop.set()
    try:
        for _changes in watch(
            str(root),
            stop_event=stop,
            step=1,
            force_polling=False,
            recursive=False,
            ignore_permission_denied=False,
            raise_interrupt=False,
        ):
            pass
    except OSError as refusal:
        return refusal
    except RuntimeError as error:
        # `watchfiles` could not start a watcher at all, as when the inotify instance
        # limit is reached; that says nothing about the watch it probes.
        LOG.debug("watcher: watch probe at %s could not start: %s", root, error)
    return None


# ── The one watcher loop ────────────────────────────────────


def _abs_to_rel(root: Path, abs_path: str) -> str | None:
    """Convert an absolute path emitted by watchfiles to a
    posix-style relative path under *root*. Returns None when
    the path falls outside the root, as one reached through a
    symbolic link to a directory elsewhere does.

    Only the directories above the changed entry are resolved. The native watch follows
    links to directories and names a change below one through the link, which resolving
    the parent maps to where it is; but an event about a link itself names the link, and
    resolving it too would name its target instead, so a link made or removed was never
    observed. A link loop above the entry cannot be resolved (Python 3.12 raises
    RuntimeError for one), and nothing below a loop exists to change.
    """

    path = Path(abs_path)
    if path == root:
        return ""
    try:
        rel = path.parent.resolve().relative_to(root.resolve()) / path.name
    except (ValueError, OSError, RuntimeError):
        return None
    return rel.as_posix()


async def _emit_for_path(
    refresh: Callable[[RefreshRequest], Awaitable[RefreshReceipt]],
    root: Path,
    abs_path: str,
    change_type: Change,
    *,
    hidden_allowlist: Collection[str] | None = None,
) -> None:
    """Translate one watchfiles event into a verified provider refresh."""

    await _emit_batch(
        refresh,
        root,
        ((change_type, abs_path),),
        hidden_allowlist=hidden_allowlist,
    )


def _observations_for_batch(
    root: Path,
    changes: Collection[tuple[Change, str]],
    *,
    hidden_allowlist: Collection[str] | None = None,
) -> tuple[RefreshObservation, ...]:
    """Normalize and deduplicate one backend batch without reading the filesystem."""

    by_path: dict[str, ObservationKind] = {}
    for change_type, abs_path in sorted(changes, key=lambda item: (item[1], int(item[0]))):
        rel = _abs_to_rel(root, abs_path)
        if rel is None:
            LOG.debug("watcher: drop (outside root) change=%s abs=%s", change_type.name, abs_path)
            continue
        if not rel:
            LOG.debug("watcher: drop root metadata change=%s", change_type.name)
            continue
        if not _is_visible_segment(rel, hidden_allowlist):
            LOG.debug("watcher: drop (hidden segment) change=%s rel=%s", change_type.name, rel)
            continue
        by_path[rel] = {
            Change.added: ObservationKind.CREATED,
            Change.modified: ObservationKind.MODIFIED,
            Change.deleted: ObservationKind.DELETED,
        }[change_type]
    # `_abs_to_rel` returns the platform spelling, and `RefreshObservation` carries the
    # contract's canonical identity -- the same escape the walker applies on the way in.
    # Without it an undecodable name did not merely fail to refresh: `RefreshObservation`
    # rejected it, `run_watcher`'s handler returned, and observation ended for the whole
    # root rather than for the one file.
    return tuple(
        RefreshObservation(path=canonical_inventory_path(path), kind=kind)
        for path, kind in sorted(by_path.items())
    )


async def _emit_batch(
    refresh: Callable[[RefreshRequest], Awaitable[RefreshReceipt]],
    root: Path,
    changes: Collection[tuple[Change, str]],
    *,
    hidden_allowlist: Collection[str] | None = None,
) -> None:
    """Submit one backend batch in contract-sized chunks."""

    observations = _observations_for_batch(
        root,
        changes,
        hidden_allowlist=hidden_allowlist,
    )
    for offset in range(0, len(observations), MAX_COMMAND_PATHS):
        chunk = observations[offset : offset + MAX_COMMAND_PATHS]
        receipt = await refresh(RefreshRequest(observations=chunk))
        accepted = frozenset(receipt.accepted_paths)
        expected = frozenset(observation.path for observation in chunk)
        reported = accepted | frozenset(receipt.rejected_paths)
        if reported != expected:
            raise RuntimeError(
                "provider returned an inconsistent watcher receipt "
                f"(expected={len(expected)}, reported={len(reported)})"
            )
        if accepted != expected:
            raise RuntimeError(
                f"provider rejected {len(expected - accepted)} watcher observation(s)"
            )
        for observation in chunk:
            rel = observation.path
            LOG.debug("watcher: submitted rel=%s kind=%s", rel, observation.kind)


def _failure_detail(error: BaseException) -> str:
    """*error* as the failed status names it: the one error inside any group that holds
    only it, as the group ``watchfiles``' worker thread raises around a backend error."""

    while isinstance(error, BaseExceptionGroup) and len(error.exceptions) == 1:
        error = error.exceptions[0]
    return f"{type(error).__name__}: {error}"


def _permission_refusal(consumer: asyncio.Task[None]) -> PermissionError | None:
    """The refusal *consumer* has already ended with, if its watch was refused for
    permission, as a directory this process cannot read refuses a recursive one."""

    if not consumer.done() or consumer.cancelled():
        return None
    error = consumer.exception()
    return error if isinstance(error, PermissionError) else None


async def _join(work: asyncio.Future[Any]) -> None:
    """Wait until *work* is done, through any number of cancellations of the caller."""

    while not work.done():
        try:
            await asyncio.wait((work,))
        except asyncio.CancelledError:
            continue


async def run_watcher(
    *,
    root: Path,
    refresh: Callable[[RefreshRequest], Awaitable[RefreshReceipt]],
    on_status: Callable[[WatcherStatus], None] = lambda _status: None,
    mode: WatchMode | None = None,
    hidden_allowlist: Collection[str] | None = None,
) -> None:
    """Long-running watcher coroutine. Spawn from an opened provider
    handle; cancel and join it when the handle closes.

    Selects native vs polling automatically (override via *mode*
    for tests). A native watch refused for permission is planned again
    around the directories this process cannot read, which the status
    then names as ``unobserved``, and reports ``running`` only once that
    watch is installed; a root too large to plan within
    `_PLAN_DIRECTORY_LIMIT` ends the watch as the refusal would. A
    watch-backend failure or an incompletely submitted
    batch ends the watch: the backend cannot prove that later changes
    form a lossless suffix. The gap is announced rather than left silent, because
    everything downstream reads a still-answering index as a
    current one. Terminating cleanly on cancellation is critical
    so the lifespan teardown completes.
    """

    reason = "override"
    if mode is None:
        mode, reason = await asyncio.to_thread(select_watch_mode, root)
        LOG.debug("watcher starting at %s mode=%s reason=%s", root, mode, reason)
    else:
        LOG.debug("watcher starting at %s mode=%s (override)", root, mode)

    force_polling = mode == "polling"
    # How often polling rescans the tree, which is how late a change on a polled mount
    # can arrive. watchfiles reads ``poll_delay_ms`` only when polling, so the native
    # value is inert.
    poll_delay_ms = 2000 if force_polling else 50

    # Keep cancellation out of watchfiles' Rust-backed iterator. On free-threaded
    # Python, cancelling the task while RustNotify was unwinding could race the
    # worker thread and panic with a PyO3 ``Already mutably borrowed`` error. A
    # cooperative stop lets the worker return before the iterator's context exits.
    stop_event = asyncio.Event()
    # The same stop, for the planning walk on its worker thread.
    planning_stopped = threading.Event()

    async def consume_watch_stream(plan: _WatchPlan) -> None:
        async for changes in awatch(
            *plan.paths,
            force_polling=force_polling,
            poll_delay_ms=poll_delay_ms,
            recursive=True,
            stop_event=stop_event,
            # Always given, so `WATCHFILES_IGNORE_PERMISSION_DENIED` in the environment
            # cannot ignore a refusal that ends the walk (the planning section says why).
            ignore_permission_denied=plan.walks_may_end,
        ):
            LOG.debug("watcher: batch n=%d", len(changes))
            await _emit_batch(
                refresh,
                root,
                changes,
                hidden_allowlist=hidden_allowlist,
            )
        if not stop_event.is_set():
            raise RuntimeError("watch stream ended before provider close")

    def install(plan: _WatchPlan) -> asyncio.Task[None]:
        return asyncio.create_task(
            consume_watch_stream(plan),
            name="metabrowser-watchfiles-consumer",
        )

    plan = _WatchPlan(paths=(str(root),))
    # The consumer of the watch installed now, if any: none while a refused watch is
    # planned again, so a stop then has no ended consumer to join and report.
    consumer: asyncio.Task[None] | None = install(plan)
    # Worker-thread work the watcher waits on before it reports a watch running: the
    # planning walk, then the probe. A stop joins each as it joins the consumer.
    planning: asyncio.Task[_WatchPlan | None] | None = None
    probing: asyncio.Task[OSError | None] | None = None

    try:
        # Give the consumer one turn to enter ``awatch``. Its RustNotify context is
        # constructed synchronously before its first wait, so a consumer still running
        # now has its backend installed rather than merely scheduled, and one that has
        # ended was refused.
        await asyncio.sleep(0)
        refusal = _permission_refusal(consumer) if mode == "native" else None
        if refusal is not None:
            consumer = None
            planning = asyncio.create_task(
                asyncio.to_thread(_plan_around_unreadable, root, hidden_allowlist, planning_stopped)
            )
            await asyncio.wait((planning,))
            try:
                around = planning.result()
            except _TooManyDirectories as bound:
                raise PermissionError(f"{refusal}; {bound}") from refusal
            if around is None:
                # The root itself cannot be read.
                raise refusal
            plan = around
            consumer = install(plan)
            await asyncio.sleep(0)
            if plan.walks_may_end and not consumer.done():
                probing = asyncio.create_task(asyncio.to_thread(_watch_refusal, root))
                await asyncio.wait((probing,))
                limit = probing.result()
                if limit is not None:
                    stop_event.set()
                    await asyncio.wait((consumer,))
                    consumer.result()
                    raise limit
        if not consumer.done():
            if plan.unobserved:
                shown = plan.unobserved[:_LOGGED_UNOBSERVED]
                LOG.info(
                    "watcher at %s mode=%s cannot read %d director%s, so changes there are "
                    "not observed: %s%s",
                    root,
                    mode,
                    len(plan.unobserved),
                    "y" if len(plan.unobserved) == 1 else "ies",
                    ", ".join(shown),
                    ", ..." if len(plan.unobserved) > len(shown) else "",
                )
            on_status(
                WatcherStatus(mode=mode, state="running", reason=reason, unobserved=plan.unobserved)
            )
        # ``asyncio.wait`` joins without cancelling the consumer, like ``shield``.
        # On Python 3.14 a cancelled ``shield`` also leaves a callback that logs the
        # consumer's later failure as "exception in shielded future", a second
        # report of the error the stop path below already logs.
        await asyncio.wait((consumer,))
        consumer.result()
    except asyncio.CancelledError:
        stop_event.set()
        planning_stopped.set()
        # Cancellation is a request, not permission to abandon the Rust-backed
        # iterator. More than one owner can request shutdown concurrently (for
        # example the discovery budget and provider close). Each ``cancel()``
        # can inject another CancelledError into this task, including while it
        # is already in the cooperative join. Keep joining until the
        # consumer has actually left ``awatch``; otherwise event-loop teardown
        # can race a still-live RustNotify context on free-threaded Python.
        # Its worker-thread work is joined too, so nothing the watcher started outlives
        # it; what that work answers no longer matters, and reading it keeps asyncio
        # from reporting an exception nobody retrieved.
        for work in (planning, probing):
            if work is not None:
                await _join(work)
                if not work.cancelled():
                    work.exception()
        if consumer is not None:
            await _join(consumer)
            if not consumer.cancelled():
                try:
                    consumer.result()
                except Exception:
                    LOG.exception("watcher failed while stopping at %s mode=%s", root, mode)
        LOG.debug("watcher cancelled")
        raise
    except Exception as error:
        # The index is only current because this loop keeps it current, and
        # nothing downstream can tell a quiet filesystem from a dead watch:
        # requests keep being answered, and conditional ones keep answering
        # "not modified" — truthfully about the index, which has stopped
        # being about the filesystem. Exhausting the inotify watch limit on
        # a large tree while the watch installs lands here; `notify` drops a
        # refused watch of a directory made later (`mb-vw0s`). Say so loudly and
        # on the event stream.
        if isinstance(error, PermissionError):
            # The root itself cannot be read, so nothing below it can be watched, or it
            # holds more directories than a plan around an unreadable one lists: a
            # condition of the filesystem the status reports, not a fault in this code.
            LOG.warning(
                "watcher stopped at %s mode=%s: %s; live updates have ended", root, mode, error
            )
        else:
            LOG.exception("watcher stopped at %s mode=%s; live updates have ended", root, mode)
        on_status(
            WatcherStatus(
                mode=mode,
                state="failed",
                reason="watch-failed",
                detail=_failure_detail(error),
            )
        )
        return


__all__ = [
    "WatchMode",
    "WatcherStatus",
    "detect_fs_type",
    "run_watcher",
    "select_watch_mode",
]
