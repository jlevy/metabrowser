"""Open a pinned commit in a published worktree-free store.

One store serves every subject of its repository: measured 2026-09-16, readers of
different commits of one store ran concurrently with identical output, across ``repack``
and ``gc`` runs (``explorations/repository-cache/README.md``).

A store is a read-only mirror: nothing runs ``gc``, ``prune``, or ``repack`` on it, and
Metabrowser writes no ref of its own into it. A full store's acquisition fetches every
object, so a commit that is in a full store stays readable, and opening one only proves it
is there and builds the :class:`~metabrowser.git.tree_source.GitRevisionSubject`. An
overlay store fetches only what a named checkout cannot lend, and a borrowed object can go
when that checkout changes (:mod:`metabrowser.cache.lender`). A shared use lease keeps
cleanup out for the runtime's lifetime. Opening the lease and store needs no write.
This module does not serve content or check out a worktree.

What to pin -- a branch, a tag, a commit ID, or a URL's ref-and-path -- is resolved by
:mod:`metabrowser.cache.resolve`.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from metabrowser.cache.layout import FutureLayoutFormatError, LayoutError, retain_cache_for_read
from metabrowser.cache.paths import store_git_directory
from metabrowser.git.process import (
    GIT_DISABLE_MAILMAP_ARGS,
    STORE_READ_POLICY,
    GitCommandError,
    GitUnavailableError,
    RepositoryStoreTarget,
    repository_store_target,
    run_git,
)
from metabrowser.home import PrivateStorageError
from metabrowser.storage_lease import cache_use_retained


def require_store_lease(home: Path) -> None:
    """Refuse a direct store open unless this runtime can keep cleanup out."""

    if cache_use_retained(home):
        return
    try:
        if retain_cache_for_read(home):
            return
    except (FutureLayoutFormatError, LayoutError, PrivateStorageError) as error:
        raise GitUnavailableError(str(error)) from error
    except OSError as error:
        raise GitUnavailableError("could not verify the cache use lock") from error
    raise GitUnavailableError("the repository cache has no use lock; reopen its cached source")


from metabrowser.git.tree_source import (
    GitObjectUnavailableError,
    GitRevisionSubject,
    git_revision_subject,
    require_full_oid,
)


def _store_target(home: Path, store_key: str) -> RepositoryStoreTarget:
    require_store_lease(home)
    return repository_store_target(git_dir=home / store_git_directory(store_key))


async def open_revision(
    *,
    home: Path,
    store_key: str,
    commit_oid: str,
    store_identity: str,
    ref: str | None = None,
) -> GitRevisionSubject:
    """Pin *commit_oid* in the published store *store_key* under *home*.

    *ref* is the store ref the commit was resolved from, recorded on the subject as
    its label; the pin itself is the commit.

    Raises :class:`~metabrowser.git.tree_source.GitPathError` for an abbreviated
    object ID, :class:`~metabrowser.git.process.GitUnavailableError` when the store
    directory is absent, and :class:`GitObjectUnavailableError` when the store has no
    such commit.
    """

    oid = require_full_oid(commit_oid)
    target = await asyncio.to_thread(_store_target, home, store_key)
    if await object_type(target, oid) != "commit":
        raise GitObjectUnavailableError(oid)
    return await git_revision_subject(
        target=target, commit_oid=oid, store_identity=store_identity, ref=ref
    )


async def object_type(target: RepositoryStoreTarget, oid: str) -> str | None:
    """The type of the object *oid* names, or ``None`` when the store has none.

    *oid* is validated hexadecimal, so ``cat-file`` sees an object name, never syntax.
    """

    try:
        kind = await run_git(
            [*GIT_DISABLE_MAILMAP_ARGS, "cat-file", "-t", oid],
            target=target,
            policy=STORE_READ_POLICY,
        )
    except GitCommandError:
        return None
    return kind.decode("ascii", errors="replace").strip()


__all__ = ["object_type", "open_revision", "require_store_lease"]
