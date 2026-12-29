"""The published store a server serves, as the refresh jobs and the pin route use it.

:class:`StoreMirror` is the cache's side of :class:`metabrowser.mirror_refresh.ServedMirror`.
The CLI builds one from the source it acquired or reused and hands it to the server, so
the server reaches the store, its record, and its origin only through these methods.

The server learns one cache path from it, as text to show and never to open:
:attr:`StoreMirror.display` says where the mirror is kept, beside the repository's name
and its origin, so a mirror's page, like a folder's, says what it is called and where its
files are kept.
"""

from __future__ import annotations

import asyncio
import os
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final
from urllib.parse import unquote_to_bytes

from metabrowser.cache import acquire
from metabrowser.cache.acquire import PublishedSource
from metabrowser.cache.atomic import RecordError, read_record
from metabrowser.cache.locks import LockBusyError, store_fetch_lock
from metabrowser.cache.origin import (
    REMOTE_PROBE_TIMEOUT_S,
    ls_remote_branch_args,
    parse_branch_tip,
)
from metabrowser.cache.paths import store_git_directory, store_record
from metabrowser.cache.providers import repository_context_for
from metabrowser.cache.records import (
    REPOSITORY_STORE_STATE_CONTRACT_ID,
    RepositoryStoreState,
    StoreLender,
)
from metabrowser.cache.repository_store import open_revision, require_store_lease
from metabrowser.cache.resolve import (
    ResolvedSelection,
    UnresolvedSelection,
    list_mirror_refs,
    ref_tip,
    ref_tips,
    resolve_exact_commit,
    resolve_pin,
    resolve_selection,
)
from metabrowser.cache.update import update_store
from metabrowser.cache.urls import GitSource, RepositorySelection
from metabrowser.connectivity import (
    current_connectivity,
    host_port_from_url,
    is_manual_offline,
)
from metabrowser.git.process import (
    ACQUISITION_POLICY,
    GitCommandError,
    GitError,
    GitTimeoutError,
    RepositoryStoreTarget,
    repository_store_target,
    run_git,
)
from metabrowser.git.tree_source import GitRevisionSubject
from metabrowser.home import PrivateStorageError
from metabrowser.invisible_chars import display_segment
from metabrowser.mirror_refresh import (
    PROBED_REF_PREFIX,
    MirrorDisplay,
    MirrorRef,
    OriginProbeError,
    RecordedFreshness,
    RefKind,
    RefreshResult,
    probes_origin,
)
from metabrowser.network_cause import NetworkCause, classify
from metabrowser.paths_safe import tilde_path
from metabrowser.repository_context import RepositoryContext

# The longest repository name shown. A checkout is a directory, and a file system holds
# a name of at most 255 bytes, so no checkout is called anything longer; an origin's
# last path segment can run to the 2048 bytes an address may. The heading and the
# tooltip are the only readers, and a longer name ends in an ellipsis.
REPOSITORY_NAME_MAX_CHARS: Final = 255
# What a repository is called when its address names nothing: ``file:///.git``.
UNNAMED_REPOSITORY: Final = "repository"
_PORT: Final = re.compile(r":[0-9]+$")
# What is left of a segment that is no name once ``.git`` is taken off.
_NO_NAME: Final = frozenset({"", ".", ".."})


def repository_name(address: str) -> str:
    """The name a checkout of the repository at *address* would have, safe to show.

    The rule ``git clone`` names its directory by, for every address the cache holds:
    the last path segment, without a trailing ``/.git`` and without a ``.git`` suffix,
    so ``https://github.com/jlevy/squares``, ``file:///srv/squares.git``, and
    ``file:///srv/squares/.git`` are all ``squares``. An address whose path names
    nothing else is called by its host, and by :data:`UNNAMED_REPOSITORY` when it has
    none. A segment that is nothing but dots before ``.git``, such as ``..git``, keeps
    its suffix, since ``.`` and ``..`` are no names.

    *address* is a source's normalized address, which the origin's owner chose. A
    percent-escape is decoded, so a name reads as it is written, and the result goes
    through :func:`~metabrowser.invisible_chars.display_segment`: bytes that are not
    UTF-8, controls, and characters drawn as nothing become U+FFFD. It is cut at
    :data:`REPOSITORY_NAME_MAX_CHARS`. Text to show, never a path to open.
    """

    scheme, separator, rest = address.partition("://")
    if separator:
        authority, _, path = rest.partition("/")
    else:
        # The scp-like form, ``[user@]host:path``.
        authority, _, path = scheme.partition(":")
    segments = [segment for segment in path.split("/") if segment]
    if segments and segments[-1] == ".git":
        segments.pop()
    raw = segments[-1] if segments else _PORT.sub("", authority.rpartition("@")[2])
    # The suffix comes off only when a name is left: ``..git`` is not called ``.``,
    # which is no name and reads as the directory itself.
    if raw.removesuffix(".git") not in _NO_NAME:
        raw = raw.removesuffix(".git")
    name = display_segment(unquote_to_bytes(raw)) or UNNAMED_REPOSITORY
    if len(name) > REPOSITORY_NAME_MAX_CHARS:
        name = name[: REPOSITORY_NAME_MAX_CHARS - 1] + "\u2026"
    return name


def display_origin(address: str) -> str:
    """*address* as a page shows it: a ``file://`` address under the home directory with it as ``~``.

    The address of ``git/squares.git`` in the home directory is shown as
    ``file://~/git/squares.git``, by the rule :func:`display_directory` shows the
    mirror's own location by, so that no
    answer spells out the home directory when it can be abbreviated. The home directory
    is compared as spelled, segment by segment, each decoded as the address encodes it;
    what follows it is left as the address has it, escapes and all. Any other address
    is shown as it is. A control or invisible character is replaced, as in every name
    shown.
    """

    shown = address
    prefix = "file:///"
    if address.startswith(prefix):
        try:
            home = Path.home()
        except (OSError, RuntimeError):
            home = None
        segments = address.removeprefix(prefix).split("/")
        depth = len(home.parts) - 1 if home is not None else 0
        if home is not None and depth and len(segments) >= depth:
            leading = Path("/", *(os.fsdecode(unquote_to_bytes(part)) for part in segments[:depth]))
            if tilde_path(leading, home) == "~":
                shown = "file://" + "/".join(["~", *segments[depth:]])
    return display_segment(shown.encode("utf-8", "surrogateescape"))


def display_directory(directory: Path) -> str:
    """*directory* as a person would type it: the home directory as ``~``.

    Abbreviated only when it is under the home directory, and absolute otherwise, as a
    served folder's own path is. A control or invisible character in it is replaced, as
    in every name shown.
    """

    try:
        shown = tilde_path(directory, Path.home())
    except (OSError, RuntimeError):
        shown = str(directory)
    return display_segment(shown.encode("utf-8", "surrogateescape"))


@dataclass(frozen=True, slots=True)
class StoreMirror:
    """One published store: the home it lives in, its key, its identity, and its source.

    *source* is the source the store was acquired for; a refresh fetches from its URL.
    *slug* names that source's directory, where a provider keeps what it reads about it.
    *lender* is what an overlay store borrows from, for the page to say so.
    """

    home: Path
    store_key: str
    store_id: str
    source: GitSource
    slug: str
    lender: StoreLender | None = None

    @classmethod
    def from_published(cls, published: PublishedSource) -> StoreMirror:
        return cls(
            home=published.home,
            store_key=published.store_key,
            store_id=published.store_id,
            source=published.source,
            slug=published.slug,
            lender=published.lender,
        )

    @property
    def key(self) -> str:
        return self.store_key

    @property
    def canonical_origin(self) -> str:
        """The source's normalized origin address, without ``~`` display abbreviation."""

        return self.source.normalized

    @property
    def _repository(self) -> Path:
        return self.home / store_git_directory(self.store_key)

    def _target(self) -> RepositoryStoreTarget:
        require_store_lease(self.home)
        return repository_store_target(git_dir=self._repository)

    @property
    def display(self) -> MirrorDisplay:
        """The repository's name, its origin, and where this mirror is kept.

        The location is the store's bare repository, not the source's directory under
        ``sources``. That directory carries the repository's name, but it holds
        three small records and no Git object: ``du`` there measures a few kilobytes,
        and ``git -C`` there fails. The bare repository is what every page is read
        from, what a clone's size is, and where ``git -C <location> log --all`` works.
        The name it lacks is shown beside it.
        """

        origin = self.source.normalized
        return MirrorDisplay(
            name=repository_name(origin),
            origin=display_origin(origin),
            location=display_directory(self._repository),
            borrows=(
                display_directory(Path(self.lender.checkout)) if self.lender is not None else None
            ),
        )

    async def open_selection(
        self, *, ref: str | None, oid: str | None, keep_refs: tuple[str, ...] = ()
    ) -> GitRevisionSubject:
        default_ref = await asyncio.to_thread(self._default_ref) if ref == "HEAD" else None
        resolved = await resolve_pin(
            self._target(), ref=ref, oid=oid, default_ref=default_ref, keep_refs=keep_refs
        )
        return await open_revision(
            home=self.home,
            store_key=self.store_key,
            commit_oid=resolved.commit_oid,
            store_identity=self.store_id,
            ref=resolved.ref,
        )

    async def open_exact_revision(self, oid: str, *, ref: str | None = None) -> GitRevisionSubject:
        """Read a snapshot and preserve its explicitly supplied label, if any."""

        commit = await resolve_exact_commit(self._target(), oid)
        return await open_revision(
            home=self.home,
            store_key=self.store_key,
            commit_oid=commit,
            store_identity=self.store_id,
            ref=ref,
        )

    async def refresh(self) -> RefreshResult:
        update = await update_store(
            self.home,
            self.store_key,
            remote_url=acquire.remote_url_for(self.source),
        )
        return RefreshResult(
            outcome=update.outcome.value,
            at=update.at,
            swept=update.swept,
            connectivity_recorded=update.connectivity_recorded,
        )

    async def origin_tip(self, ref: str) -> str | None:
        """The commit the origin's branch behind *ref* names now, asked of the origin.

        One ``ls-remote`` of that branch, which takes no lock and writes nothing, so it
        runs beside a fetch. The first-request deadline bounds it, on every transport:
        nothing waits for a probe longer than that.
        """

        if not probes_origin(ref):
            raise OriginProbeError(f"{ref} is not a branch of the origin")
        branch = ref.removeprefix(PROBED_REF_PREFIX)
        remote_url = acquire.remote_url_for(self.source)
        coord = current_connectivity()
        host_port = host_port_from_url(remote_url) if remote_url.startswith("https://") else None
        if remote_url.startswith("https://"):
            if is_manual_offline():
                raise OriginProbeError("offline mode is active", connectivity_recorded=True)
            if coord is not None and host_port is not None:
                status = await coord.ensure_reachable(
                    host_port[0], host_port[1], honor_all_proxy=True
                )
                if status.state in {"offline", "manual_offline"}:
                    raise OriginProbeError("the origin is unreachable", connectivity_recorded=True)
        try:
            printed = await run_git(
                ls_remote_branch_args(remote_url, branch),
                target=self._target(),
                policy=ACQUISITION_POLICY,
                timeout_s=REMOTE_PROBE_TIMEOUT_S,
            )
        except GitTimeoutError as exc:
            raise OriginProbeError(
                "the origin did not answer the probe", cause="connect_timeout"
            ) from exc
        except GitCommandError as exc:
            cause: NetworkCause | None = classify(exc.stderr_summary)
            raise OriginProbeError("the origin did not answer the probe", cause=cause) from exc
        except GitError as exc:
            raise OriginProbeError("the origin did not answer the probe") from exc
        if coord is not None and host_port is not None:
            coord.record_success(host_port[0])
        return parse_branch_tip(printed, branch)

    def _default_ref(self) -> str | None:
        try:
            require_store_lease(self.home)
            state = read_record(
                self.home,
                store_record(self.store_key, "state.yml"),
                REPOSITORY_STORE_STATE_CONTRACT_ID,
                shared="keep",
            )
        except (GitError, RecordError, PrivateStorageError, OSError):
            return None
        return state.default_remote_ref if isinstance(state, RepositoryStoreState) else None

    async def recorded_freshness(self) -> RecordedFreshness:
        return await asyncio.to_thread(self._read_state)

    def _has_boundary(self) -> bool:
        try:
            return (self._repository / "shallow").stat().st_size > 0
        except OSError:
            return False

    def _read_state(self) -> RecordedFreshness:
        require_store_lease(self.home)
        # Stamped before the read: a rewrite between the two only makes the stamp older
        # than the content, which a later comparison still sees as a change.
        relative = store_record(self.store_key, "state.yml")
        try:
            status = (self.home / relative).stat()
            stamp: tuple[int, int] | None = (status.st_ino, status.st_mtime_ns)
        except OSError:
            stamp = None
        # "keep": a served store may live in a home this process cannot repair, and a
        # status read must never change it.
        state = read_record(
            self.home,
            store_record(self.store_key, "state.yml"),
            REPOSITORY_STORE_STATE_CONTRACT_ID,
            shared="keep",
        )
        if not isinstance(state, RepositoryStoreState):
            return RecordedFreshness(None, None, None, None, shallow=self._has_boundary())
        operation = state.last_operation
        return RecordedFreshness(
            last_fetch_at=state.last_fetch_at,
            last_operation=operation.kind,
            last_outcome=operation.outcome,
            last_outcome_at=operation.at,
            record_stamp=stamp,
            shallow=self._has_boundary(),
            default_ref=state.default_remote_ref,
        )

    async def ref_tip(self, ref: str) -> str | None:
        return await ref_tip(self._target(), ref)

    async def ref_tips(self, refs: Sequence[str]) -> dict[str, str]:
        return await ref_tips(self._target(), refs)

    async def default_ref(self) -> str | None:
        return await asyncio.to_thread(self._default_ref)

    async def resolve_link(
        self, selection: RepositorySelection
    ) -> ResolvedSelection | UnresolvedSelection:
        """What a link's *selection* names in the mirror as it is, as ``metab URL`` reads it.

        ``POST /api/source/link`` asks it for a link into the repository this server
        already serves (``source_routes.api_source_link``). Reading only: a ref or commit
        the mirror lacks is :class:`UnresolvedSelection`, whose ``needs_fetch`` says one
        fetch could change the answer. A selection that reads the default branch and a
        mirror with no record of one is ``ref_not_found``.
        """

        default_ref = await asyncio.to_thread(self._default_ref)
        default_revision = (
            None if default_ref is None else await ref_tip(self._target(), default_ref)
        )
        if default_ref is None or default_revision is None:
            reads_default = (
                selection.is_root
                or selection.kind in {"pull-request", "issue"}
                or (
                    selection.kind in {"folder", "file"}
                    and selection.ref_and_path[:1] == (b"HEAD",)
                )
            )
            if reads_default:
                return UnresolvedSelection("ref_not_found")
        return await resolve_selection(
            self._target(),
            selection,
            default_ref=default_ref or "",
            default_revision=default_revision or "",
        )

    async def list_refs(self, kind: RefKind, *, default_ref: str | None) -> tuple[MirrorRef, ...]:
        return await list_mirror_refs(self._target(), kind, default_ref=default_ref)

    def repository_context(self, *, revision: str, branch: str | None) -> RepositoryContext | None:
        return repository_context_for(self.source.normalized, revision=revision, branch=branch)

    async def refresh_running_elsewhere(self) -> bool:
        return await asyncio.to_thread(self._fetch_lock_busy)

    def _fetch_lock_busy(self) -> bool:
        # Taken and dropped at once: a refresh that starts in that instant elsewhere
        # reports this process as refreshing, which is harmless and rare.
        try:
            require_store_lease(self.home)
            with store_fetch_lock(self.home, self.store_key):
                return False
        except LockBusyError:
            return True


__all__ = [
    "REPOSITORY_NAME_MAX_CHARS",
    "UNNAMED_REPOSITORY",
    "StoreMirror",
    "display_directory",
    "display_origin",
    "repository_name",
]
