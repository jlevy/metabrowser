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

A native recursive watch is ``notify``'s (8.0.0, the version ``watchfiles`` 1.2.0 builds
on). On inotify it walks the tree as it installs, following symbolic links to
directories, and adds a watch to each directory it meets. A directory this process cannot
read refuses its watch, and that refusal refuses the whole recursive watch: nothing is
watched. :func:`run_watcher` ends observation then, announced, with a failed status that
names the refused directory when ``notify`` names one the inventory can show
(``WatcherStatus.unreadable``). Two limits of ``notify`` remain:

* A refusal is seen only as the watch installs. A tree created or moved in later that
  holds an unreadable directory is watched by ``notify``'s own walk, which drops the
  refusal, and every directory after it in that walk goes unwatched without notice
  (``mb-vw0s``). An exhausted inotify watch limit likewise ends observation only when
  the watch installs.
* inotify gives a symbolic link to a directory and the directory one watch, named by
  whichever path added it last and removed with either, so a change below a directory
  that a link also leads to can arrive under the link's name, and removing or
  retargeting the link can stop changes in the directory from arriving (``mb-oeiz``).
  ``watchfiles`` does not expose ``notify``'s ``follow_symlinks``.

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
import re
import subprocess
import sys
from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from watchfiles import Change, awatch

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

    ``refused`` says the backend refused the watch for permission, as a directory this
    process cannot read refuses a recursive native one, and ``unreadable`` names that
    directory, as a canonical path below the root (``""`` for the root itself), where
    the backend named one the inventory can show; otherwise it is ``None``.
    """

    mode: WatchMode
    state: Literal["running", "failed"]
    reason: str
    detail: str = ""
    refused: bool = False
    unreadable: str | None = None

    def __post_init__(self) -> None:
        if self.unreadable is not None and not self.refused:
            raise ValueError("only a refused watch names an unreadable directory")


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


# ``notify`` names the paths an error is about after " about ", in Rust's debug form of a
# list (``error.rs``), and a refused recursive watch names the directory that refused it
# (``inotify.rs``, ``add_single_watch``). Only one plain path is read: that form escapes a
# quote or a backslash in a name, so such a name stays unnamed rather than guessed.
_REFUSED_PATH = re.compile(r' about \["([^"\\]+)"\]\Z')


def _refused_directory(
    root: Path, error: PermissionError, hidden_allowlist: Collection[str] | None
) -> str | None:
    """The canonical path below *root* of the directory whose refusal *error* reports,
    where the inventory can show it: inside the root, reached through no link, and in no
    hidden segment; ``None`` when the refusal names no such directory."""

    found = _REFUSED_PATH.search(str(error))
    if found is None:
        return None
    path = Path(found[1])
    try:
        # notify's walk follows links, so it can name a directory through one; the
        # inventory does not, so such a path is no entry of its own.
        if path.resolve() != path:
            return None
        rel = path.relative_to(root).as_posix()
    except (ValueError, OSError, RuntimeError):
        return None
    if rel == ".":
        return ""
    if not _is_visible_segment(rel, hidden_allowlist):
        return None
    return canonical_inventory_path(rel)


def _sole_error(error: BaseException) -> BaseException:
    """The one error inside any group that holds only it, as the group ``watchfiles``'
    worker thread raises around a backend error, or *error* itself."""

    while isinstance(error, BaseExceptionGroup) and len(error.exceptions) == 1:
        error = error.exceptions[0]
    return error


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
    for tests). A watch-backend failure, a watch refused for
    permission, or an incompletely submitted batch ends the watch: the
    backend cannot prove that later changes form a lossless suffix.
    The gap is announced rather than left silent, because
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

    async def consume_watch_stream() -> None:
        async for changes in awatch(
            str(root),
            force_polling=force_polling,
            poll_delay_ms=poll_delay_ms,
            recursive=True,
            stop_event=stop_event,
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

    consumer = asyncio.create_task(
        consume_watch_stream(),
        name="metabrowser-watchfiles-consumer",
    )

    try:
        # Give the consumer one turn to enter ``awatch``. Its RustNotify context is
        # constructed synchronously before its first wait, so ``running`` now means
        # the backend is installed rather than merely scheduled.
        await asyncio.sleep(0)
        if not consumer.done():
            on_status(WatcherStatus(mode=mode, state="running", reason=reason))
        # ``asyncio.wait`` joins without cancelling the consumer, like ``shield``.
        # On Python 3.14 a cancelled ``shield`` also leaves a callback that logs the
        # consumer's later failure as "exception in shielded future", a second
        # report of the error the stop path below already logs.
        await asyncio.wait((consumer,))
        consumer.result()
    except asyncio.CancelledError:
        stop_event.set()
        # Cancellation is a request, not permission to abandon the Rust-backed
        # iterator. More than one owner can request shutdown concurrently (for
        # example the discovery budget and provider close). Each ``cancel()``
        # can inject another CancelledError into this task, including while it
        # is already in the cooperative join. Keep joining until the
        # consumer has actually left ``awatch``; otherwise event-loop teardown
        # can race a still-live RustNotify context on free-threaded Python.
        while not consumer.done():
            try:
                await asyncio.wait((consumer,))
            except asyncio.CancelledError:
                continue
        if not consumer.cancelled():
            try:
                consumer.result()
            except Exception as error:
                if isinstance(_sole_error(error), PermissionError):
                    # A refusal the watch met before the stop: the filesystem's
                    # condition, which the stop makes moot, not a fault in this code.
                    LOG.debug("watcher refused before it stopped at %s: %s", root, error)
                else:
                    LOG.exception("watcher failed while stopping at %s mode=%s", root, mode)
        LOG.debug("watcher cancelled")
        raise
    except Exception as error:
        # The index is only current because this loop keeps it current, and
        # nothing downstream can tell a quiet filesystem from a dead watch:
        # requests keep being answered, and conditional ones keep answering
        # "not modified" — truthfully about the index, which has stopped
        # being about the filesystem. Exhausting the inotify watch limit on
        # a large tree while the watch installs lands here, and so does a
        # directory this process cannot read. Say so loudly and on the event stream.
        cause = _sole_error(error)
        if isinstance(cause, PermissionError):
            # A condition of the filesystem the status reports, not a fault in this code.
            LOG.warning(
                "watcher stopped at %s mode=%s: %s; live updates have ended", root, mode, cause
            )
            status = WatcherStatus(
                mode=mode,
                state="failed",
                reason="watch-refused",
                detail=f"{type(cause).__name__}: {cause}",
                refused=True,
                unreadable=_refused_directory(root, cause, hidden_allowlist),
            )
        else:
            LOG.exception("watcher stopped at %s mode=%s; live updates have ended", root, mode)
            status = WatcherStatus(
                mode=mode,
                state="failed",
                reason="watch-failed",
                detail=f"{type(cause).__name__}: {cause}",
            )
        on_status(status)
        return


__all__ = [
    "WatchMode",
    "WatcherStatus",
    "detect_fs_type",
    "run_watcher",
    "select_watch_mode",
]
