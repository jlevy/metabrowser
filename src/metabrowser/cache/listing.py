"""Bounded, verified, lock-free listing of one directory in the application home.

The read routes enumerate sources, stores, and reclamation areas without a lock and
without changing anything, so they cannot use :func:`metabrowser.home.ensure_private_directory`,
which creates a missing directory and repairs a shared one. This walks the same
descriptor-relative, no-follow path that a record read does: the home's ancestors and the
home are verified, each directory below it is reached without following a link and held to
the owner-only rules, and the names are read through the verified directory itself, so a
directory swapped for a link after verification is never listed. A shared directory is
refused rather than tightened, because answering a request is no reason to change the
user's entries, and a missing one raises :class:`FileNotFoundError`.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from metabrowser.home import (
    _require_home_argument,
    _verified_directory,
    _without_file_names,
)
from metabrowser.inventory_engine.contract import require_canonical_inventory_path

type UnchangingEntryPolicy = Literal["keep", "refuse"]
"""The :data:`~metabrowser.home.SharedEntryPolicy` values that change nothing.

``repair`` is not among them: this module lists without a lock, so it must not tighten
an entry a concurrent writer is publishing.
"""


class ListingLimitError(Exception):
    """A directory holds more entries than one listing reads."""

    def __init__(self, max_entries: int) -> None:
        super().__init__(f"the directory holds more than {max_entries} entries")
        self.max_entries: int = max_entries


@_without_file_names
def list_private_directory(
    home: Path, relative_path: str, *, max_entries: int, shared: UnchangingEntryPolicy = "refuse"
) -> tuple[str, ...]:
    """Return the sorted entry names of an owner-only directory below *home*.

    *relative_path* is a POSIX-relative path such as ``"sources"``, or empty for the home. Raises
    :class:`FileNotFoundError` when the home or the directory is missing,
    :class:`~metabrowser.home.PrivateStorageError` when any part of the path is not
    private, and :class:`ListingLimitError` rather than reading past *max_entries*.

    *shared* defaults to ``refuse``, which is what a read route wants: an over-shared
    directory is reported rather than tightened while a request is answered. A caller
    that only reads to decide whether it may write at all, and repairs through that
    write, passes ``keep``.
    """

    _require_home_argument(home)
    require_canonical_inventory_path(relative_path, "application-home path", allow_root=True)
    names: list[str] = []
    with _verified_directory(home, relative_path, shared=shared, create=False) as (held, _path):
        # The verified descriptor may be held for later calls and used by other threads,
        # and reading a directory moves an offset every duplicate shares, so the names are
        # read through a descriptor of its own on the same directory.
        fd = os.open(".", os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC, dir_fd=held)
        try:
            with os.scandir(fd) as entries:
                for entry in entries:
                    if len(names) == max_entries:
                        raise ListingLimitError(max_entries)
                    names.append(entry.name)
        finally:
            os.close(fd)
    return tuple(sorted(names))


@_without_file_names
def verify_private_directory(
    home: Path, relative_path: str, *, shared: UnchangingEntryPolicy = "refuse"
) -> bool:
    """Verify an owner-only directory below *home* without enumerating its entries.

    Returns ``True`` when the directory exists and satisfies *shared*, ``False`` when it
    is missing, and raises :class:`~metabrowser.home.PrivateStorageError` when any
    component violates ownership, permissions, or no-symlink rules.
    """

    _require_home_argument(home)
    require_canonical_inventory_path(relative_path, "application-home path", allow_root=True)
    try:
        with _verified_directory(home, relative_path, shared=shared, create=False):
            return True
    except FileNotFoundError:
        return False


__all__ = [
    "ListingLimitError",
    "UnchangingEntryPolicy",
    "list_private_directory",
    "verify_private_directory",
]
