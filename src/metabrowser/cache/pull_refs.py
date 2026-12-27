"""Fetch a pull request's head into a published store and compute its comparison.

A pull request's commits, a fork's included, arrive through the origin's own
``refs/pull/<n>/head``, fetched into the same ref in the store: the one ref a store
holds beyond the origin's branches and tags. An open pull request's base branch is
fetched in the same command, into the ``refs/remotes/origin/<base>`` the mirror update
writes, so its merge base is computed against the base branch as it is now, as GitHub
computes Files changed. A closed or merged pull request's comparison starts from the
API's ``base.sha`` instead, fetched by ID when the mirror does not have it.

Every fetch is a network command on an acquisition-grade Git, all in
:func:`fetch_into_store`: :func:`~metabrowser.cache.origin.origin_git_args`, the
isolated acquisition policy, its own process group, and the Git floor, under the store's
fetch side lock with the leftovers of a killed fetch removed first, as the mirror update
does. Nothing here writes a record or takes a hierarchy lock.

A merge base on a store with a shallow boundary is believed only when it is certain
(:mod:`metabrowser.git.shallow`). :func:`comparison_endpoints` raises
:class:`BaseUncertainError` otherwise, and :func:`deepen_until_certain` is what the
pull request's refresh job does about it: it fetches more history from the origin into
the store's own objects, in rounds, until the answer can be believed or the bounds are
reached. The checkout an overlay borrows from is never written: the store takes over its
own boundary first (:func:`~metabrowser.cache.lender.own_boundary`).
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Literal

from metabrowser import event_log
from metabrowser.cache import acquire
from metabrowser.cache.atomic import RecordError
from metabrowser.cache.lender import (
    LenderGoneError,
    apply_overlay_fetch_plan,
    inspect_overlay_fetch,
    own_boundary,
)
from metabrowser.cache.locks import (
    CacheLock,
    LockBusyError,
    LockOrder,
    lock_order,
    require_no_hierarchy_locks,
    run_lock_section,
    store_fetch_lock,
)
from metabrowser.cache.origin import (
    BRANCH_MIRROR_PREFIX,
    REMOTE_PROBE_TIMEOUT_S,
    RemoteFailureState,
    classify_remote_failure,
    fetched_refs,
    ls_remote_head_args,
    origin_git_args,
)
from metabrowser.cache.paths import MAX_PULL_REQUEST_NUMBER
from metabrowser.cache.repository_store import require_store_lease
from metabrowser.cache.resolve import (
    folded_refs,
    is_valid_ref_name,
    mirror_refs,
    store_ignores_case,
)
from metabrowser.cache.update import (
    finish_despite_cancel,
    remove_interrupted_fetch_leftovers,
    restore_mirror_refs,
)
from metabrowser.connectivity import (
    current_connectivity,
    host_port_from_url,
    is_manual_offline,
)
from metabrowser.git.process import (
    ACQUISITION_POLICY,
    GIT_ACQUISITION_TIMEOUT_S,
    STORE_READ_POLICY,
    GitCommandError,
    GitError,
    GitOutputTooLargeError,
    GitTimeoutError,
    RepositoryStoreTarget,
    repository_store_target,
    run_git,
)
from metabrowser.git.shallow import merge_base_answer
from metabrowser.git.wire import is_full_revision
from metabrowser.home import PrivateStorageError
from metabrowser.network_cause import NetworkCause, classify

if TYPE_CHECKING:
    from metabrowser.cache.acquire import PublishedSource

log = logging.getLogger(__name__)

# How often a pull request's fetch tries the store's fetch lock again while another
# refresh holds it, and for how long. The mirror update that usually holds it moves
# nothing new in 135-170 ms over file:// and a few seconds over https (measured for
# step 4 of the thin-mirror plan); a minute covers a slow one, after which the pull
# request reports that the store is being refreshed elsewhere rather than wait on.
FETCH_LOCK_RETRY_S: Final = 0.25
FETCH_LOCK_WAIT_S: Final = 60.0

# How many more commits each round of deepening asks for, and so how many rounds there
# are. Measured 2026-11-02: a replica's depth-3 clone needed one round of two and its
# depth-1 clone two rounds, and fetching the 8.8 MB that ends the shallow history of a
# 1.2 GB repository took 7.5 s. A merge base further back than the first rounds reach is
# an old pull request on a depth-limited clone, the case this is for, so the rounds grow
# by a factor of eight and reach 9,362 commits. An answer still uncertain after them
# reads ``base_uncertain``, and the next refresh goes on from there.
DEEPEN_ROUNDS: Final[tuple[int, ...]] = (2, 16, 128, 1024, 8192)

type PullFetchFailure = Literal[
    "not_found_or_private",
    "network_error",
    "fetch_failed",
    "refreshing_elsewhere",
    "lender_missing",
    # A commit the comparison needs is not readable here: on an overlay, the checkout
    # has collected an ancestor the store never held. Healing is a later step.
    "commits_unavailable",
    "comparison_timeout",
    "comparison_too_large",
    "object_corrupt",
]


class RefCaseCollisionError(Exception):
    """The fetch folded a branch into one whose name differs only in case.

    Every branch and tag was put back but ``unrestored``, which the next refresh restores.
    """

    def __init__(self, unrestored: tuple[str, ...] = ()) -> None:
        super().__init__("a fetch folded refs that differ only in letter case")
        self.unrestored = unrestored


type SlotFactory = Callable[[], contextlib.AbstractAsyncContextManager[object]]


class PullRefError(Exception):
    """Git could not fetch or read a pull request's commits; ``state`` says why.

    The message names no path and carries none of Git's own text. ``remote_state`` and
    ``cause`` preserve the specific remote classification (``tls_failed``,
    ``proxy_auth_required``, ``rate_limited``, ``server_error``, ``timed_out``, etc.)
    rather than collapsing them into generic ``network_error`` (R31).
    """

    def __init__(
        self,
        state: PullFetchFailure | Literal["no_merge_base", "base_uncertain"],
        message: str,
        *,
        remote_state: RemoteFailureState | None = None,
        cause: NetworkCause | None = None,
    ) -> None:
        super().__init__(message)
        self.state = state
        self.remote_state: RemoteFailureState | None = remote_state
        self.cause: NetworkCause | None = cause


class BaseUncertainError(PullRefError):
    """The store's history is too shallow to know the merge base, and no guess is made.

    ``base_commit`` and ``base_from`` are what the comparison started from, which is what
    deepening asks the origin for.
    """

    def __init__(self, *, base_commit: str, base_from: Literal["base_branch", "base_sha"]) -> None:
        super().__init__(
            "base_uncertain",
            "the history here is too shallow to know what this pull request changed",
        )
        self.base_commit = base_commit
        self.base_from: Literal["base_branch", "base_sha"] = base_from


@dataclass(frozen=True, slots=True)
class PullEndpoints:
    """The merge base, the head, and the commit the merge base was computed from."""

    base: str
    head: str
    base_commit: str
    base_from: Literal["base_branch", "base_sha"]


def pull_head_ref(number: int) -> str:
    """``refs/pull/<n>/head`` for a validated pull-request number."""

    if isinstance(number, bool) or not 1 <= number <= MAX_PULL_REQUEST_NUMBER:
        raise ValueError("invalid pull-request number")
    return f"refs/pull/{number}/head"


def _target(published: PublishedSource) -> RepositoryStoreTarget:
    require_store_lease(published.home)
    return repository_store_target(git_dir=published.git_dir)


async def _read(published: PublishedSource, args: list[str]) -> bytes:
    return await run_git(args, target=_target(published), policy=STORE_READ_POLICY)


def _claim_fetch_lock(published: PublishedSource, owner: LockOrder) -> CacheLock:
    require_store_lease(published.home)
    return store_fetch_lock(published.home, published.store_key, order=owner)


def _release(lock: CacheLock) -> None:
    lock.release()


def _remote_state_for_cause(cause: NetworkCause | None) -> RemoteFailureState:
    if cause in {"connect_timeout", "stalled", "no_answer"}:
        return "timed_out"
    if cause == "connection_reset":
        return "connection_interrupted"
    if cause == "tls_failed":
        return "tls_failed"
    if cause == "proxy_auth_required":
        return "proxy_auth_required"
    if cause == "server_error":
        return "server_error"
    if cause == "rate_limited":
        return "rate_limited"
    return "network_unreachable"


async def try_claim_fetch_lock(published: PublishedSource) -> CacheLock:
    """Single non-blocking attempt to claim the store's fetch side lock (Tier 4).

    Raises :class:`LockBusyError` immediately if another process holds the lock.
    """

    return await run_lock_section(
        functools.partial(_claim_fetch_lock, published, lock_order()), release=_release
    )


def _probe_fetch_lock(published: PublishedSource, owner: LockOrder) -> CacheLock:
    require_store_lease(published.home)
    return store_fetch_lock(published.home, published.store_key, order=owner)


async def wait_for_fetch_lock_idle(published: PublishedSource, deadline: float) -> None:
    """Wait, holding no network slot or fetch lock, until the store's fetch lock is free (R10).

    Polls non-blockingly every :data:`FETCH_LOCK_RETRY_S` until the lock is free or
    *deadline* (monotonic) expires, in which case :class:`LockBusyError` is raised.
    """

    while True:
        try:
            lock = await run_lock_section(
                functools.partial(_probe_fetch_lock, published, lock_order()), release=_release
            )
        except LockBusyError:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise
            await asyncio.sleep(min(FETCH_LOCK_RETRY_S, remaining))
            continue
        lock.release()
        return


@dataclass(frozen=True, slots=True)
class _ExactFetch:
    oid: str
    ref: str | None = None


async def fetch_into_store(
    published: PublishedSource,
    specs: list[str],
    *,
    deepen: int | None = None,
    timeout_s: float | None = None,
    exact: _ExactFetch | None = None,
    slot_factory: SlotFactory | None = None,
) -> str | None:
    """``git fetch --atomic`` *specs* from the source's origin into its published store.

    Every fetch this module makes is this one command: the pull-request ref and the base
    branch with it, or one commit by ID. It holds the store's fetch side lock, as the
    mirror update does, and Git inherits the lock's descriptor so the lock stays held for
    as long as any Git it started runs. Under it, what a killed fetch left in the store
    is removed first. The origin is named by the URL its source was acquired from, with
    that URL's arguments: the protocol allowlist, the stall bound, and for github.com the
    ``gh`` credential helper. ``--atomic`` writes every ref or none, after the objects.

    *slot_factory*, when provided, supplies the Tier 3 ``NetworkSlots`` context manager.
    Cross-process flock waits (:func:`wait_for_fetch_lock_idle`) run OUTSIDE
    *slot_factory*, and Tier 4 :func:`try_claim_fetch_lock` runs non-blockingly INSIDE
    *slot_factory*, preserving strict Tier 3 -> Tier 4 lock order without holding a
    network slot while sleeping on a busy external flock (D3, R10).

    For ``https://`` origins, consults :class:`~metabrowser.connectivity.ConnectivityCoordinator`
    (when bound) or manual offline mode before spawning Git so dead/blackholed hosts fail
    within <= 3 s instead of libcurl's 300 s connect timeout (A3).

    Into an overlay store, the store's dangling refs are swept and the fetch negotiates
    from the checkout's remote-tracking tips (:func:`prepare_overlay_fetch`), so it brings
    only what the checkout lacks. *deepen* asks for that many more commits below the
    store's boundary, which the store first takes over as its own file, since Git would
    write it through a link into the checkout. *timeout_s* lowers the acquisition deadline.
    An *exact* cache load rechecks for its commit under the fetch lock. If it
    needed to fetch a ref, its result is read before another fetch can move it.
    A mutable refresh or repair does not take this shortcut.
    Raises :class:`~metabrowser.cache.lender.LenderGoneError` when the checkout has gone.
    """

    require_no_hierarchy_locks("a pull request's fetch")
    if exact is not None and await has_commit(published, exact.oid):
        return exact.oid
    # Through the acquisition module, so the Git floor and the origin URL have one seam
    # each for every command that fetches into a store.
    await asyncio.to_thread(acquire.require_acquisition_git)
    remote_url = acquire.remote_url_for(published.source)
    make_slot = slot_factory if slot_factory is not None else contextlib.nullcontext
    deadline = time.monotonic() + FETCH_LOCK_WAIT_S
    # Isolate Git fetch slot waits in a child span so ``NetworkSlots`` ``queued_ms`` for
    # Git fetches never accumulates on a parent pull-request job span and shifts later
    # ``gh`` calls' inferred ``asked`` timestamps backwards (``gh_requests._waits``).
    with event_log.span("job", "git.fetch_into_store", attrs={"network": True}):
        while True:
            if slot_factory is not None:
                await wait_for_fetch_lock_idle(published, deadline)
            async with make_slot():
                try:
                    lock = await try_claim_fetch_lock(published)
                except LockBusyError:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise
                    if slot_factory is None:
                        await asyncio.sleep(min(FETCH_LOCK_RETRY_S, remaining))
                    # Release NetworkSlots before sleeping and retrying.
                    continue
                try:
                    return await _fetch_under_lock(
                        published,
                        specs,
                        remote_url=remote_url,
                        lock=lock,
                        deepen=deepen,
                        timeout_s=timeout_s,
                        exact=exact,
                    )
                finally:
                    lock.release()


async def _fetch_under_lock(
    published: PublishedSource,
    specs: list[str],
    *,
    remote_url: str,
    lock: CacheLock,
    deepen: int | None,
    timeout_s: float | None,
    exact: _ExactFetch | None,
) -> str | None:
    if exact is not None and await has_commit(published, exact.oid):
        return exact.oid
    target = _target(published)
    # Inspect the lender and overlay read-only first so lender errors surface before any
    # network work, online fetches with no pending mutation pay zero extra ls-remote
    # round-trips, and offline fetches never mutate the overlay before failing.
    default = published.default_remote_ref.removeprefix(BRANCH_MIRROR_PREFIX)
    plan = await inspect_overlay_fetch(
        published.home, published.store_key, target, preferred=default
    )
    # Pre-connect reachability gate for https:// origins: fail fast in <= 3 s instead of
    # hanging on libcurl's 300 s connect timeout (A3), and honor explicit manual offline.
    coord = current_connectivity()
    host_port = host_port_from_url(remote_url) if remote_url.startswith("https://") else None
    if remote_url.startswith("https://"):
        if is_manual_offline():
            raise PullRefError(
                "network_error",
                "offline mode is active; network fetch was skipped",
                remote_state="network_unreachable",
                cause="network_unreachable",
            )
        if coord is not None and host_port is not None:
            status = await coord.ensure_reachable(host_port[0], host_port[1], honor_all_proxy=True)
            if status.state in {"offline", "manual_offline"}:
                raise PullRefError(
                    "network_error",
                    "Git could not reach the origin",
                    remote_state=_remote_state_for_cause(status.cause),
                    cause=status.cause,
                )
    # To the end even when cancelled: the lock is released on the way out.
    removed = await finish_despite_cancel(
        asyncio.to_thread(remove_interrupted_fetch_leftovers, published.git_dir)
    )
    if removed:
        log.debug("removed files an interrupted fetch left in a store: %s", removed)
    will_own_boundary = deepen is not None and await asyncio.to_thread(
        (published.git_dir / "shallow").is_symlink
    )
    if plan.needs_mutation or will_own_boundary:
        if remote_url.startswith("https://"):
            probe_timeout_s = (
                min(timeout_s, REMOTE_PROBE_TIMEOUT_S)
                if timeout_s is not None
                else REMOTE_PROBE_TIMEOUT_S
            )
        else:
            probe_timeout_s = timeout_s
        await run_git(
            ls_remote_head_args(remote_url),
            target=target,
            policy=ACQUISITION_POLICY,
            timeout_s=probe_timeout_s,
        )
        if coord is not None and host_port is not None:
            coord.record_success(host_port[0])
    overlay = await finish_despite_cancel(apply_overlay_fetch_plan(plan, target, lock.descriptor))
    if will_own_boundary:
        await finish_despite_cancel(asyncio.to_thread(own_boundary, published.git_dir))
    # On a case-insensitive filesystem the base branch can fold into a branch whose
    # name differs only in case; the mirror update's check and restore apply.
    before = await mirror_refs(target) if await store_ignores_case(target) else None
    written = await run_git(
        [
            *origin_git_args(remote_url),
            *overlay.config,
            "fetch",
            "--atomic",
            "--porcelain",
            "--no-tags",
            "--no-write-fetch-head",
            *overlay.tips,
            *([f"--deepen={deepen}"] if deepen is not None else []),
            remote_url,
            *specs,
        ],
        target=target,
        policy=ACQUISITION_POLICY,
        pass_fds=(lock.descriptor,),
        timeout_s=timeout_s,
    )
    if coord is not None and host_port is not None:
        coord.record_success(host_port[0])
    if before is not None:
        # Checked and undone to the end even when cancelled: the lock is released
        # on the way out, and a fold must not stay in the store.
        await finish_despite_cancel(_undo_a_fold(target, before, written, lock.descriptor))
    return await ref_commit(published, exact.ref) if exact is not None and exact.ref else None


async def _undo_a_fold(
    target: RepositoryStoreTarget, before: dict[str, str], written: bytes, lock_fd: int
) -> None:
    """Put every branch and tag back if the fetch folded a branch into another.

    Raises :class:`RefCaseCollisionError` naming any ref that could not be put back, and
    re-raises a failure to list the store after restoring, since unchecked refs could be
    folded ones.
    """

    branches = {
        name: oid
        for name, oid in fetched_refs(written).items()
        if name.startswith(BRANCH_MIRROR_PREFIX)
    }
    try:
        held = await mirror_refs(target)
    except GitError:
        await restore_mirror_refs(target, before, lock_fd)
        raise
    if folded_refs(before=before, written=branches, pruned=(), held=held):
        unrestored = await restore_mirror_refs(target, before, lock_fd)
        if unrestored:
            log.warning(
                "a pull request's fetch folded refs, and these could not be put back: %s",
                ", ".join(unrestored[:8]),
            )
        raise RefCaseCollisionError(unrestored)


async def _fetch(
    published: PublishedSource,
    specs: list[str],
    *,
    deepen: int | None = None,
    timeout_s: float | None = None,
    exact: _ExactFetch | None = None,
    slot_factory: SlotFactory | None = None,
) -> str | None:
    """:func:`fetch_into_store`, with Git's failure as a typed :class:`PullRefError`."""

    remote_url = acquire.remote_url_for(published.source)
    coord = current_connectivity()
    host_port = host_port_from_url(remote_url) if remote_url.startswith("https://") else None
    try:
        if slot_factory is not None:
            return await fetch_into_store(
                published,
                specs,
                deepen=deepen,
                timeout_s=timeout_s,
                exact=exact,
                slot_factory=slot_factory,
            )
        return await fetch_into_store(
            published,
            specs,
            deepen=deepen,
            timeout_s=timeout_s,
            exact=exact,
        )
    except PullRefError:
        raise
    except LenderGoneError as exc:
        raise PullRefError("lender_missing", str(exc)) from exc
    except RecordError as exc:
        raise PullRefError("fetch_failed", "the store's record could not be read") from exc
    except LockBusyError as exc:
        raise PullRefError(
            "refreshing_elsewhere", "another refresh of the mirror kept its fetch lock"
        ) from exc
    except RefCaseCollisionError as exc:
        raise PullRefError(
            "fetch_failed",
            "the base branch differs only in letter case from another branch, which this "
            "filesystem cannot hold apart",
        ) from exc
    except (PrivateStorageError, OSError) as exc:
        # The lock file could not be opened: the cache is not the owner-only directory
        # it must be, or the disk refused. The mirror update reports the same.
        raise PullRefError("fetch_failed", "the store's fetch lock could not be taken") from exc
    except GitTimeoutError as exc:
        if coord is not None and host_port is not None:
            coord.record_failure(host_port[0], "stalled")
        raise PullRefError(
            "network_error",
            "Git did not finish the fetch in time",
            remote_state="timed_out",
            cause="stalled",
        ) from exc
    except GitCommandError as exc:
        # Only https: a file:// failure's text names local paths, which could match.
        state: RemoteFailureState | None = None
        cause: NetworkCause | None = None
        if published.source.transport == "https":
            cause = classify(exc.stderr_summary)
            state = classify_remote_failure(exc.stderr_summary)
            if coord is not None and host_port is not None and cause is not None:
                coord.record_failure(host_port[0], cause)
        if state == "not_found_or_private":
            raise PullRefError(
                "not_found_or_private",
                "the origin has no such pull request, or the repository is private and "
                "could not be read",
                remote_state=state,
                cause=cause,
            ) from exc
        if state is not None:
            raise PullRefError(
                "network_error",
                "Git could not reach the origin",
                remote_state=state,
                cause=cause,
            ) from exc
        raise PullRefError("fetch_failed", "Git could not fetch the pull request") from exc


async def ref_commit(published: PublishedSource, ref: str) -> str | None:
    """The commit an exact ref names in the store, or ``None``."""

    try:
        out = await _read(published, ["show-ref", "--verify", "--", ref])
    except GitCommandError:
        return None
    oid = out.split(b" ", 1)[0].decode("ascii", errors="replace")
    return oid if is_full_revision(oid) else None


async def has_commit(published: PublishedSource, oid: str) -> bool:
    """Whether the store has the full commit ID *oid*."""

    if not is_full_revision(oid):
        return False
    try:
        kind = await _read(published, ["cat-file", "-t", oid])
    except GitCommandError:
        return False
    return kind.strip() == b"commit"


async def commits_present(published: PublishedSource, oids: Sequence[str]) -> set[str]:
    """Which of the full commit IDs *oids* the store has, in one Git process.

    :func:`has_commit` asked of each is a process each: 16 heads took 1.1 s one at a time
    and 85 ms in one ``--batch-check``, measured 2026-11-30 on this repository at a load
    average of 130.
    """

    asked = sorted({oid for oid in oids if is_full_revision(oid)})
    if not asked:
        return set()
    try:
        out = await run_git(
            ["cat-file", "--batch-check=%(objectname) %(objecttype)"],
            target=_target(published),
            policy=STORE_READ_POLICY,
            stdin_bytes="".join(f"{oid}\n" for oid in asked).encode("ascii"),
        )
    except GitCommandError:
        return set()
    present: set[str] = set()
    for line in out.decode("ascii", errors="replace").splitlines():
        oid, _, kind = line.partition(" ")
        if kind == "commit":
            present.add(oid)
    return present


async def base_branch_usable(published: PublishedSource, base_branch: str) -> bool:
    """Whether the base branch may be fetched into, and compared from, the mirror's ref.

    On a case-insensitive filesystem only when the store lists it under exactly that
    name. One it lists under another spelling (``Feature/x`` kept as ``feature/x``
    beside ``feature/y``) shares that ref's file, so writing it would pass for a fold;
    the comparison then starts from the API's ``base.sha`` instead.
    """

    if not is_valid_ref_name(base_branch):
        return False
    target = _target(published)
    if not await store_ignores_case(target):
        return True
    return BRANCH_MIRROR_PREFIX + base_branch in await mirror_refs(target)


async def fetch_pull_head(
    published: PublishedSource,
    number: int,
    *,
    base_branch: str | None = None,
    expected_head: str | None = None,
    slot_factory: SlotFactory | None = None,
) -> str | None:
    """Fetch ``refs/pull/<n>/head`` (and *base_branch*, if valid) and return the head.

    Pass *expected_head* only when loading an already observed snapshot. A commit
    present under the fetch lock suffices for that load. A foreground metadata
    refresh leaves it unset to fetch the moving base branch and head.
    ``None`` means the fetch succeeded but the ref is not in the store.
    """

    if expected_head is not None and not is_full_revision(expected_head):
        raise ValueError("not a full commit ID")
    ref = pull_head_ref(number)
    specs = [f"+{ref}:{ref}"]
    if base_branch is not None and await base_branch_usable(published, base_branch):
        specs.append(f"+refs/heads/{base_branch}:{BRANCH_MIRROR_PREFIX}{base_branch}")
    if expected_head is not None:
        return await _fetch(
            published, specs, exact=_ExactFetch(expected_head, ref), slot_factory=slot_factory
        )
    await _fetch(published, specs, slot_factory=slot_factory)
    return await ref_commit(published, ref)


async def fetch_pull_heads(
    published: PublishedSource,
    numbers: Sequence[int],
    *,
    base_branches: Sequence[str] = (),
    slot_factory: SlotFactory | None = None,
) -> None:
    """Fetch every ``refs/pull/<n>/head`` of *numbers*, and each usable base branch, at once.

    One network command for a page of pull requests where :func:`fetch_pull_head` is one
    each, so the prefetch lane lists their changed files from the store
    (:mod:`metabrowser.builtin_plugins.github.pull_prefetch`) rather than from GitHub's API.
    The base branches are fetched even when every head is already in the store, so a
    comparison starts from the base branch as the origin has it now. ``--atomic`` writes
    every ref or none: a number the origin has no head for fails the whole fetch, as
    :class:`PullRefError`, and nothing moves.
    """

    specs = [f"+{ref}:{ref}" for ref in map(pull_head_ref, dict.fromkeys(numbers))]
    for branch in dict.fromkeys(base_branches):
        if await base_branch_usable(published, branch):
            specs.append(f"+refs/heads/{branch}:{BRANCH_MIRROR_PREFIX}{branch}")
    if specs:
        await _fetch(published, specs, slot_factory=slot_factory)


async def branch_endpoints(
    published: PublishedSource, *, head: str, base_branch: str
) -> PullEndpoints | None:
    """An open pull request's comparison from the mirror's base branch as the store has it.

    :func:`comparison_endpoints` for a caller that knows the head and the base branch's name
    but not ``base.sha``, as a row of the list of pull requests: ``None`` when the mirror has
    no usable ref for the branch, where that function would start from ``base.sha``. Raises
    :class:`BaseUncertainError` or :class:`PullRefError` as it does.
    """

    if not await base_branch_usable(published, base_branch):
        return None
    base_commit = await ref_commit(published, BRANCH_MIRROR_PREFIX + base_branch)
    if base_commit is None:
        return None
    return await _endpoints_from(published, head, base_commit, "base_branch")


async def fetch_commit(
    published: PublishedSource, oid: str, *, slot_factory: SlotFactory | None = None
) -> None:
    """Fetch one commit by ID, which the origin may still serve without any ref naming it.

    A commit the store has, checked again under the fetch lock, is not fetched.
    """

    if not is_full_revision(oid):
        raise ValueError("not a full commit ID")
    await _fetch(published, [oid], exact=_ExactFetch(oid), slot_factory=slot_factory)


async def fetch_objects(
    published: PublishedSource,
    oids: tuple[str, ...],
    *,
    timeout_s: float,
    slot_factory: SlotFactory | None = None,
) -> None:
    """Fetch explicitly observed full object IDs, without changing a branch or PR ref."""
    if not oids or not all(is_full_revision(oid) for oid in oids):
        raise ValueError("not full object IDs")
    await _fetch(
        published,
        list(dict.fromkeys(oids)),
        timeout_s=timeout_s,
        slot_factory=slot_factory,
    )


async def comparison_endpoints(
    published: PublishedSource,
    *,
    head: str,
    base_sha: str,
    base_branch: str | None,
    open_pull: bool,
    slot_factory: SlotFactory | None = None,
) -> PullEndpoints:
    """Files changed as GitHub shows it: ``merge-base(base, head)..head``.

    An open pull request starts from the mirror's base branch when it has one; a closed
    or merged one, or an open one whose base branch is not mirrored, from ``base.sha``,
    fetched first if the store lacks it.
    """

    base_commit: str | None = None
    base_from: Literal["base_branch", "base_sha"] = "base_sha"
    if open_pull and base_branch is not None and await base_branch_usable(published, base_branch):
        base_commit = await ref_commit(published, BRANCH_MIRROR_PREFIX + base_branch)
        if base_commit is not None:
            base_from = "base_branch"
    if base_commit is None:
        if not await has_commit(published, base_sha):
            await fetch_commit(published, base_sha, slot_factory=slot_factory)
        base_commit = base_sha
    return await _endpoints_from(published, head, base_commit, base_from)


async def _endpoints_from(
    published: PublishedSource,
    head: str,
    base_commit: str,
    base_from: Literal["base_branch", "base_sha"],
) -> PullEndpoints:
    """The merge base of *base_commit* and *head*, when it can be believed.

    ``no_merge_base`` is Git's own answer that the two share no history, and nothing
    else: a ``merge-base`` that failed could not read a commit on the walk, which on an
    overlay is an ancestor the checkout has collected, and that is ``commits_unavailable``.
    """

    try:
        answer = await merge_base_answer(_target(published), base_commit, head)
    except GitTimeoutError as exc:
        raise PullRefError(
            "comparison_timeout", "Git did not finish checking this comparison in time"
        ) from exc
    except GitOutputTooLargeError as exc:
        raise PullRefError(
            "comparison_too_large", "the comparison history exceeded the read limit"
        ) from exc
    except GitCommandError as exc:
        from metabrowser.git.object_failures import observed_object_failures

        observed_object_failures.remember(_target(published), (base_commit, head), exc)
        log.debug("merge-base of %s and %s failed: %s", base_commit, head, exc.stderr_summary)
        raise PullRefError(
            "commits_unavailable",
            "a commit of this pull request's history is not readable here",
        ) from exc
    if not answer.certain:
        raise BaseUncertainError(base_commit=base_commit, base_from=base_from)
    if answer.merge_base is None:
        raise PullRefError("no_merge_base", "the base and head share no history")
    return PullEndpoints(
        base=answer.merge_base, head=head, base_commit=base_commit, base_from=base_from
    )


async def deepen_until_certain(
    published: PublishedSource,
    number: int,
    *,
    head: str,
    base_branch: str | None,
    uncertain: BaseUncertainError,
    slot_factory: SlotFactory | None = None,
) -> PullEndpoints:
    """Fetch more history into the store until the merge base can be believed.

    The base and the head are fetched with ``--deepen``, a round at a time
    (:data:`DEEPEN_ROUNDS`), all of it within the acquisition deadline. The base is the
    branch when that is what the comparison started from and otherwise the commit by ID.
    Raises *uncertain* when the rounds run out, and the fetch's own typed
    :class:`PullRefError` when the origin cannot be reached, as when offline. The objects
    go into the store's own directory, and the checkout is not touched.
    """

    ref = pull_head_ref(number)
    base_spec = (
        f"+refs/heads/{base_branch}:{BRANCH_MIRROR_PREFIX}{base_branch}"
        if uncertain.base_from == "base_branch" and base_branch is not None
        else uncertain.base_commit
    )
    deadline = time.monotonic() + GIT_ACQUISITION_TIMEOUT_S
    for depth in DEEPEN_ROUNDS:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        await _fetch(
            published,
            [f"+{ref}:{ref}", base_spec],
            deepen=depth,
            timeout_s=remaining,
            slot_factory=slot_factory,
        )
        try:
            return await _endpoints_from(
                published, head, uncertain.base_commit, uncertain.base_from
            )
        except BaseUncertainError:
            log.debug(
                "the merge base of pull request %s is uncertain after --deepen=%s", number, depth
            )
    raise uncertain


__all__ = [
    "DEEPEN_ROUNDS",
    "BaseUncertainError",
    "PullEndpoints",
    "PullFetchFailure",
    "PullRefError",
    "RefCaseCollisionError",
    "SlotFactory",
    "base_branch_usable",
    "branch_endpoints",
    "comparison_endpoints",
    "deepen_until_certain",
    "fetch_commit",
    "fetch_objects",
    "fetch_into_store",
    "fetch_pull_head",
    "fetch_pull_heads",
    "commits_present",
    "has_commit",
    "pull_head_ref",
    "ref_commit",
    "try_claim_fetch_lock",
    "wait_for_fetch_lock_idle",
]
