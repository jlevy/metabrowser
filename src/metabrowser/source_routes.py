"""What this server serves, how fresh it is, and switching what it serves.

``GET /api/source/status`` names the active subject and, for a pinned Git revision, the
commit it is pinned to and the ref that commit was resolved from, plus freshness: the
commit that ref names in the mirror now, the last fetch, and whether a refresh is
running. It is answered from memory, so polling it runs no Git and reads no store, and
it carries an ETag so an unchanged answer is a ``304``. The browser's revision label is
rendered from the same :func:`source_status`, so the label and
``metab --api /api/source/status`` cannot disagree.

``GET /api/source/refs`` lists every one of the mirror's branches or tags for the ref
selector, filtered by name, with notable branches first and each group ordered newest
first. The served ref is marked. It reads the mirror alone, never the network. An answer the Git
routes' memo can keep is kept under the refs' state, so asking again while no ref moved
runs no Git; past about 9,000 branches, fewer where branches list pull requests
(:data:`REF_PULLS_PER_ROW`), or past ``MAX_REF_ENTRIES`` loose refs, every listing runs Git.

A branch that is the head of a pull request lists that pull request on its row, and the
filter finds a branch by its pull request's number or title too. The pull requests are
what the repository's provider has cached (:func:`~metabrowser.cache.providers.ref_pulls_for`):
the route never waits for the provider's own service, and says whether the cache is
filled, so the page asks again while it is.

A folder that is a repository's root answers the same two routes for its own checkout
(:mod:`metabrowser.checkout_revisions`): the refs route lists its branches, tags, and
remote-tracking branches from its own Git directory, and the pin route serves one of them
as a pinned revision, or the working tree again, without writing the checkout. When
Metabrowser keeps a store of the checkout's origin (:mod:`metabrowser.checkout_store`),
the refs route says so in ``origin``, lists the origin's branches and tags from that
store, as last fetched, and the pin route serves one from it; the refresh route then
fetches the store, where a folder with none is refused as before.

``POST /api/source/refresh`` starts a background refresh of the served mirror, or joins
the one running, and returns at once. With ``{"for": "commit"}`` it is the fetch a
commit the mirror lacks waits for, which a page asks for by itself only when the mirror
is older than the freshness window. With ``{"for": "page"}`` it is a visible page's own
ask, every few seconds on a branch: the server asks the origin where that branch is and
fetches at once when it moved. ``POST /api/source/pin`` switches the served pin
to a branch, tag, or commit in the mirror. Both change state or start work, so both are
POST routes with a JSON body behind the application's same-origin guard: content inside
an untrusted page cannot reach them with a link, an image, or a form.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
from collections.abc import Sequence
from typing import (
    TYPE_CHECKING,
    Any,
    Final,
    Literal,
    NamedTuple,
    NotRequired,
    Protocol,
    TypedDict,
    cast,
    runtime_checkable,
)

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from metabrowser.checkout_revisions import (
    CheckoutGitUnsupportedError,
    CheckoutRevisions,
    checkout_ref_name,
    checkout_revisions,
)
from metabrowser.checkout_store import CheckoutStore, OriginStore, checkout_store
from metabrowser.connectivity import (
    ConnectivityCoordinator,
    ConnectivityHint,
    connectivity_coordinator,
    current_connectivity,
    is_manual_offline,
)
from metabrowser.content_errors import ContentReadError, content_error_wire
from metabrowser.git.process import GitError, GitLocation
from metabrowser.git.ref_state import owned_ref_state, ref_state
from metabrowser.git.repo import repo_info, repo_info_for_refs
from metabrowser.git.route_memo import GIT_ANSWERS, observed_answer
from metabrowser.home import PrivateStorageError
from metabrowser.http_caching import build_scoped_etag, etag_headers, matches_if_none_match
from metabrowser.mirror_refresh import (
    UNSERVED_FRESHNESS,
    FreshnessFields,
    LastOutcome,
    MirrorRef,
    MirrorSession,
    RecordedFreshness,
    RefKind,
    SelectionError,
    SelectionPendingError,
    SelectionState,
    StoreSession,
    mirror_session,
)
from metabrowser.paths_safe import _safe_path  # pyright: ignore[reportPrivateUsage]
from metabrowser.repository_context import CheckedOutHead, checked_out_head
from metabrowser.source import (
    MAX_CONTAINER_INNER_DEPTH,
    SubjectNotOpenError,
    UnsupportedSourceCapabilityError,
    as_git_revision_subject,
    get_source_session,
    unsupported_source_payload,
)
from metabrowser.tree_sources import qualified_source
from metabrowser.view_routes import (
    VIEW_ROUTE_PREFIX,
    decode_safe_view_path,
    decode_view_logical_path,
    format_view_href,
)

if TYPE_CHECKING:
    # Annotations only. The server registers this table for a folder too, so what a
    # function needs from the revision tree source, or from a link, it imports where a
    # pin is served.
    from metabrowser.cache.providers import RefPull, RefPulls
    from metabrowser.cache.resolve import ResolvedSelection, UnresolvedSelection
    from metabrowser.cache.urls import RepositorySelection
    from metabrowser.git.tree_source import GitRevisionSubject
    from metabrowser.git.wire import GitHead

log = logging.getLogger(__name__)

# A pin request is one short ref name or commit ID, and the page's own address. Git
# bounds a ref name at the file system's name length; four KiB holds any real one with
# room for the JSON around it and an address a few levels deep.
MAX_SOURCE_REQUEST_BYTES: Final = 4 * 1024
# A listing answers every matching ref; nothing pages or caps it. Its cost is one
# ``for-each-ref`` of the kind's whole namespace, which the earlier page of 100 rows never
# bounded, so a listing of every ref costs the server what a page did, plus encoding the
# rows. Measured 2026-11-19 in process on macOS, Git 2.50.1, at a load average of 13, on
# synthetic checkouts (``for-each-ref`` and parsing, then the rows encoded as JSON):
#
#   branches                1,301 loose  1,301 packed  10,001 loose  10,001 packed
#   for-each-ref, ms                 77            29           478            120
#   JSON, bytes, encode ms     291 KB, 1.7   291 KB, 1.7   2.2 MB, 12    2.2 MB, 12
#
# What bounds a listing is the store-read policy's output cap and deadline
# (``GIT_SUBPROCESS_MAX_BYTES``, ``GIT_SUBPROCESS_TIMEOUT_S``): about 105 bytes of Git's
# output a ref there, so the cap is reached past about 300,000 refs, and the deadline
# sooner in a repository of loose refs. Past either the listing is refused, as it was
# with a page, rather than cut short. The browser draws only the rows in view, so its
# cost does not grow with the rows (static/source-ref-selector.js, ``ROWS_OVERSCAN``).
# An answer is kept under the refs' state (:func:`_refs_answer_key`), so asking again
# while no ref moved runs no Git, but only an answer the memo can keep: one under its
# ``MAX_ENTRY_BYTES``, about 9,000 branches, from a repository with no more loose refs than
# ``MAX_REF_ENTRIES``. Neither 10,001-branch case above is kept, so each listing there
# costs what the table says.
#
# A branch that is a pull request's head makes its row larger. Measured 2026-11-20 on a
# branch name of 36 characters: 245 bytes with none, 403 with one pull request titled with
# 90 characters, 1,063 with six, so the memo keeps about 8,500 branches with none, 5,200
# with one apiece, and 2,000 with six. A row lists at most this many pull requests, and
# says how many there are (``pulls_total``): a branch with dozens is no larger a row.
REF_PULLS_PER_ROW: Final = 6
# The filter is a name fragment; a ref name longer than this is not one a reader types.
REFS_MAX_QUERY_CHARS: Final = 256
# The lists a mirror has, and the ones a checkout has, in the order the chooser's tabs
# keep (static/source-ref-selector.js): its working tree, which is no ref and lists none,
# and its remote-tracking branches too.
type ListKind = RefKind | Literal["working_tree"]
WORKING_TREE_KIND: Final = "working_tree"
_MIRROR_REF_KINDS: Final[tuple[ListKind, ...]] = ("branch", "tag")
_CHECKOUT_REF_KINDS: Final[tuple[ListKind, ...]] = (WORKING_TREE_KIND, "branch", "remote", "tag")
# The remote a checkout's pull requests are of: its repository is the one ``origin`` names.
_ORIGIN_REMOTE: Final = "origin/"
# What a listing of a kind the subject has no list of is told, by whether a checkout answers.
_KIND_REFUSAL: Final = {
    False: '"kind" is "branch" or "tag"',
    True: '"kind" is "working_tree", "branch", "remote", or "tag"',
}


class SourceStatus(TypedDict):
    """The active subject, its pin when it is a Git revision, and its freshness.

    ``pin`` is the full commit ID every read uses. ``ref`` is the store ref the pin
    was resolved from, as recorded when it opened, and ``ref_name`` the name the
    origin knows it by; both are ``None`` when no ref is known. A filesystem subject
    has no pin, so all three are ``None``. The freshness fields are described by
    :class:`~metabrowser.mirror_refresh.FreshnessFields`; they are empty and
    ``refreshable`` is false unless the subject is a served mirror, or a folder that
    keeps a store of its checkout's origin, once that store is open.

    ``name``, ``origin``, and ``location`` are what a served mirror's page shows where
    a folder's shows its name and path, from
    :class:`~metabrowser.mirror_refresh.MirrorDisplay`: the repository's name as a
    checkout would have it, the address it mirrors, and where the mirror is kept. All
    three are ``None`` for a folder and for a pin with no mirror. ``location`` is the
    one field of any route's answer that names a path in the cache, and ``origin`` is
    the source's address as given, which for a ``file://`` source is a path of the
    reader's. Both are display text, with the home directory as ``~`` when they are
    under it: no route takes either back as an input.

    ``borrows`` is the checkout a served mirror borrows objects from, beside ``location``
    under the same exception, and ``None`` for one that holds its own objects. ``shallow``
    is whether the mirror's history stops at a shallow boundary, as the checkout's does.

    A revision a folder's server shows of its own checkout is a pin with no origin:
    ``name`` is the folder's name, ``location`` the checkout's path, shown as a folder's
    is, and ``origin`` is ``None``. Metabrowser fetches nothing into a checkout. What is
    refreshable in a folder is the store Metabrowser keeps of the checkout's origin
    (:mod:`metabrowser.checkout_store`): once it is open, the working tree's status and
    that of a revision read from the checkout say when that store was fetched, and one of
    the origin's branches or tags, read from the store, has its freshness fields as a
    mirror's pin has. A revision read from the checkout under one of its own branches,
    remote-tracking branches, or tags ``follows`` that ref as the checkout has it, with or
    without a store: ``latest`` is the ref's commit as last read there, and
    ``probe_every_s`` how often a visible page asks where it is, which reads the
    checkout's refs and fetches nothing
    (:meth:`~metabrowser.checkout_revisions.CheckoutRevisions.observe`). The working tree
    and a commit opened by its ID follow nothing. ``GET /api/identity`` says such a
    subject's ``kind`` is still ``folder``.
    """

    subject: str
    generation: int
    pin: str | None
    ref: str | None
    ref_name: str | None
    name: str | None
    origin: str | None
    location: str | None
    borrows: str | None
    shallow: bool
    refreshable: bool
    follows: bool
    latest: str | None
    # False when the origin deleted the ref. None for a pin by commit ID, a ref not yet
    # observed, or one the store swept (``cache/lender.py``) until a fetch names it again.
    ref_on_origin: bool | None
    last_fetch_at: str | None
    last_outcome: LastOutcome | None
    refreshing: bool
    # True when all that is refreshing is a fetch of the mirror no reader asked for: the
    # idle one, or a visible page's once a window. A page shows nothing for it.
    refresh_quiet: bool
    stale: bool
    # How often a visible page of this pin asks with ``{"for": "page"}``, in seconds; null
    # when the pin is not one of the origin's branches, which alone are probed.
    probe_every_s: float | None
    pull_request: int | None
    selection_state: SelectionState | None
    selection_href: str | None


def source_status(
    mirror: MirrorSession | None = None, checkout: CheckoutRevisions | None = None
) -> SourceStatus:
    """The envelope for the active session. Reads no store and runs no Git.

    *checkout* is the served checkout's revisions, which name a revision of it.
    """

    session = get_source_session()
    pin = as_git_revision_subject(session.subject)
    if pin is not None and checkout is not None and checkout.serves(pin):
        # One of the origin's branches or tags, read from the store Metabrowser keeps of
        # it, is fetched and followed as a mirror's pin is; the checkout's own is not.
        store = checkout.origin
        of_store = store is not None and store.owns(pin)
        # One of the checkout's own follows its ref as the checkout has it, read and not
        # fetched; all that is refreshable is the store of the origin.
        freshness: FreshnessFields = (
            store.freshness_fields(pin)
            if store is not None and of_store
            else checkout.freshness_fields(
                pin, UNSERVED_FRESHNESS if store is None else store.unpinned_fields()
            )
        )
        return SourceStatus(
            subject=pin.kind,
            generation=session.generation,
            pin=pin.commit_oid,
            ref=pin.ref,
            ref_name=checkout_ref_name(pin.ref),
            name=checkout.display.name,
            origin=None,
            location=checkout.display.location,
            borrows=None,
            shallow=store.shallow() if store is not None and of_store else checkout.shallow,
            **freshness,
        )
    if pin is not None:
        from metabrowser.git.tree_source import ref_short_name

        freshness = mirror.freshness_fields(pin) if mirror is not None else UNSERVED_FRESHNESS
        display = mirror.mirror.display if mirror is not None else None
        return SourceStatus(
            subject=pin.kind,
            generation=session.generation,
            pin=pin.commit_oid,
            ref=pin.ref,
            ref_name=ref_short_name(pin.ref),
            name=display.name if display is not None else None,
            origin=display.origin if display is not None else None,
            location=display.location if display is not None else None,
            borrows=display.borrows if display is not None else None,
            shallow=mirror.shallow() if mirror is not None else False,
            **freshness,
        )
    return SourceStatus(
        subject=session.subject.kind,
        generation=session.generation,
        pin=None,
        ref=None,
        ref_name=None,
        name=None,
        origin=None,
        location=None,
        borrows=None,
        shallow=False,
        # A folder that keeps a store of its checkout's origin says how fresh that is.
        **(
            checkout.origin.unpinned_fields()
            if checkout is not None and checkout.origin is not None
            else UNSERVED_FRESHNESS
        ),
    )


def _status_etag(status: SourceStatus) -> str:
    """A validator for exactly this envelope: any field that changes changes it."""

    body = json.dumps(status, sort_keys=True, separators=(",", ":")).encode()
    return build_scoped_etag(hashlib.sha256(body).hexdigest()[:32])


async def api_source_status(request: Request) -> Response:
    """``GET /api/source/status`` — the active subject, its pin, and its freshness."""

    mirror = mirror_session(request.app)
    checkout = checkout_revisions()
    status = source_status(mirror, checkout)
    source = qualified_source(request.scope)
    if source is not None:
        follows = source.kind in ("branch", "remote", "tag", "pull")
        status["follows"] = follows
        status["latest"] = status["pin"] if follows else None
        status["probe_every_s"] = None
        status["selection_state"] = None
        status["selection_href"] = None
        status["pull_request"] = int(source.selector) if source.kind == "pull" else None
    etag = _status_etag(status)
    headers = etag_headers(etag)
    if matches_if_none_match(request, etag):
        return Response(status_code=304, headers=headers)
    return JSONResponse(dict(status), headers=headers)


class SourceRef(TypedDict):
    """One row of ``/api/source/refs``: a :class:`MirrorRef` and whether it is served.

    ``default`` marks a mirror's default branch and ``checked_out`` the branch a
    checkout's ``HEAD`` is on; the other is false.
    ``committed_at`` is the commit's committer date in epoch seconds, from which a row
    shows its age; ``None`` when Git printed none. The page shows ``commit`` as every line
    names a commit (``shortCommit`` in static/formatters.js). ``pulls`` are the pull
    requests the branch is the head of, open first and then newest first, and a filter's
    matches before the rest, the first :data:`REF_PULLS_PER_ROW` of them, and ``pulls_total``
    how many there are; a row with none has neither, so a list of thousands of branches
    pays nothing for them. ``checkout`` is on a row of a checkout's origin's branches
    read from Metabrowser's store of that origin, and only where the checkout's own
    ``origin/<branch>`` is not at the row's ``commit``
    (:class:`CheckoutOwnRef`): the reader has not fetched what the origin has, or has
    pushed what Metabrowser has not fetched yet.
    """

    name: str
    ref: str
    commit: str
    committed_at: float | None
    default: bool
    checked_out: bool
    current: bool
    pulls: NotRequired[list[RefPull]]
    pulls_total: NotRequired[int]
    checkout: NotRequired[CheckoutOwnRef]


class CheckoutOwnRef(TypedDict):
    """Where the checkout's own remote-tracking branch is, on a row whose commit it is not at.

    ``commit`` is the commit the checkout's ``refs/remotes/origin/<branch>`` names and
    ``committed_at`` that commit's committer date in epoch seconds; both are ``None``
    when the checkout has no such ref, a branch the reader never fetched. The row says
    that the two differ and no more: which is ahead, and by how many commits, would take
    a walk of the history between them for every branch that differs
    (``_own_difference`` in ``checkout_revisions.py``). It is the wire form of the
    dataclass of the same name in ``mirror_refresh.py``, which a listing carries.
    """

    commit: str | None
    committed_at: float | None


class RefPullsStatus(TypedDict):
    """What a listing says of its rows' pull requests: whether the cache has them.

    ``state`` is ``ready`` once the repository's catalog of pull requests is cached, and
    ``absent`` before. ``complete`` says it holds every pull request, so a branch with no
    ``pulls`` has none, and ``refreshing`` that a job is filling it, so the listing is
    worth asking for again.
    """

    state: Literal["absent", "ready"]
    complete: bool
    refreshing: bool


class WorkingTree(TypedDict):
    """A checkout's working tree, the choice a ref list has beside its refs.

    ``current`` is whether the server serves it now. ``head`` is the full ref ``HEAD`` is
    on and ``head_name`` the branch's name, both ``None`` when ``HEAD`` is detached, and
    ``head_commit`` the commit it is at, ``None`` before a repository's first commit. All
    three are read from the checkout when the listing is made (:func:`_working_tree`),
    never from an identity kept for a while, so the page names the branch a terminal or an
    agent has just checked out.
    ``name`` is the folder's name and ``location`` its path with the home directory as
    ``~``, as the page names the folder: display text, with any control or invisible
    character already replaced. The page keeps the name whole where the path ends with
    it, in the platform's separator; at the home directory the path is ``~`` alone.
    """

    current: bool
    head: str | None
    head_name: str | None
    head_commit: str | None
    name: str
    location: str


class SourceRefs(TypedDict):
    """The envelope of ``GET /api/source/refs``.

    ``refs`` are every matching ref, in listing order: notable branches first, newest
    first within each group by the date each row shows (``_newest_first`` in
    ``cache/resolve.py``). ``pin`` and ``ref`` are what the server serves now, so the
    selector marks the served ref even when the page was rendered for another; both are
    ``None`` while a checkout's working tree is served. ``kinds`` are the lists the subject
    has, in the order the chooser's tabs keep: a checkout's begin with ``working_tree``,
    which lists no ref and answers ``working_tree`` alone, and its remote-tracking
    branches are another. ``working_tree`` is ``None`` for a mirror, which has none. ``pull_requests`` is ``None`` where no provider has pull
    requests for the subject, and for a list of tags, which no pull request has as its
    head. ``origin`` is the store Metabrowser keeps of a checkout's origin
    (:class:`~metabrowser.checkout_store.OriginStore`): once it is ``ready``, the
    checkout's list of remote-tracking branches has the origin's branches from that
    store, as last fetched, in place of the checkout's own ``origin/*``, and its list of
    tags has the origin's tags from it with the tags only the checkout has. ``None`` for
    a checkout that keeps no store: one with no ``origin``, or whose origin is on this
    machine. A mirror lists its origin's refs in both lists and carries the same store
    envelope, so opening either can follow a refresh through this route alone.
    """

    kind: ListKind
    query: str
    pin: str | None
    ref: str | None
    kinds: list[ListKind]
    working_tree: WorkingTree | None
    origin: OriginStore | None
    pull_requests: RefPullsStatus | None
    refs: list[SourceRef]


def _head_name(kind: ListKind, name: str) -> str | None:
    """The name a pull request knows the branch listed as *name* by, or ``None`` for none.

    A mirror's branches and a checkout's own are named as the repository names them. A
    checkout's remote-tracking branch is under its remote, and only ``origin``'s are the
    repository's, as the checkout's repository is the one its ``origin`` names. A tag is
    nothing's head.
    """

    if kind == "branch":
        return name
    if kind == "remote" and name.startswith(_ORIGIN_REMOTE):
        return name[len(_ORIGIN_REMOTE) :]
    return None


def source_refs(
    listed: tuple[MirrorRef, ...],
    subject: GitRevisionSubject | None,
    *,
    kind: ListKind,
    query: str,
    working_tree: WorkingTree | None = None,
    pulls: RefPulls | None = None,
    origin: OriginStore | None = None,
) -> SourceRefs:
    """Every ref of *listed* that matches *query*, a case-insensitive name fragment.

    *subject* is the served revision, ``None`` on a checkout's working tree, and
    *working_tree* is given for a checkout, whose marked local branch is the one checked
    out where a mirror's is its default. *pulls* are the pull requests the provider has
    cached by head branch: a row lists the ones of its branch, and a branch whose pull
    request matches *query* is listed whether or not its name does.
    """

    needle = query.casefold()
    of_checkout = working_tree is not None
    # A checkout's checked-out badge belongs only to its local branch list.
    checked_out = of_checkout and kind == "branch"
    served_ref = subject.ref if subject is not None else None
    found = pulls.matching(query) if pulls is not None and needle else frozenset[str]()
    rows: list[SourceRef] = []
    for entry in listed:
        head = _head_name(kind, entry.name) if pulls is not None else None
        if needle not in entry.name.casefold() and (head is None or head not in found):
            continue
        row = SourceRef(
            name=entry.name,
            ref=entry.ref,
            commit=entry.commit,
            committed_at=entry.committed_at,
            default=entry.default and not checked_out,
            checked_out=entry.default and checked_out,
            current=served_ref is not None and entry.ref == served_ref,
        )
        if pulls is not None and head is not None and (shown := pulls.pulls(head, query)):
            row["pulls"] = list(shown[:REF_PULLS_PER_ROW])
            row["pulls_total"] = len(shown)
        if entry.checkout is not None:
            row["checkout"] = CheckoutOwnRef(
                commit=entry.checkout.commit, committed_at=entry.checkout.committed_at
            )
        rows.append(row)
    return SourceRefs(
        kind=kind,
        query=query,
        pin=subject.commit_oid if subject is not None else None,
        ref=served_ref,
        kinds=list(_CHECKOUT_REF_KINDS if of_checkout else _MIRROR_REF_KINDS),
        working_tree=working_tree,
        origin=origin,
        pull_requests=RefPullsStatus(
            state="ready" if pulls.ready else "absent",
            complete=pulls.complete,
            refreshing=pulls.refreshing,
        )
        if pulls is not None
        else None,
        refs=rows,
    )


def _refs_answer_key(
    location: GitLocation,
    *,
    state: str | None,
    kind: RefKind,
    query: str,
    subject: GitRevisionSubject | None,
    marked_ref: str | None,
    pulls: RefPulls | None,
) -> tuple[str, ...] | None:
    """What a listing is kept under in the Git routes' memo, or ``None`` to keep nothing.

    Everything the answer reads: the repository's refs, whose state
    :func:`~metabrowser.git.ref_state.ref_state` names; the list and the filter; what is
    served, which marks a row and says whether the working tree is; the pull requests'
    ``token``, which names what the provider has cached and whether it is filling it; and
    *marked_ref*, the branch marked. That is a mirror's default branch, which its store
    records outside its refs, or the branch a checkout's ``HEAD`` is on as
    :func:`~metabrowser.git.repo.repo_info` names it, which ``working_tree`` reports too.
    ``repo_info`` keeps ``HEAD`` for ``GIT_REPO_INFO_TTL_S``, so the state alone, which
    reads ``HEAD`` afresh, could key a listing made from the ``HEAD`` it kept before a
    switch, and serve it until a ref moved; ``/api/git/refs`` keys its answer on
    ``HEAD``'s ref for the same reason. The served root's name and path cannot change
    while it is served, and a new root empties the memo. ``None`` when the state cannot
    be named, as for a repository with more loose refs than one state may stat
    (``MAX_REF_ENTRIES``).
    """

    if state is None:
        return None
    return (
        "source-refs",
        location.identity,
        kind,
        query,
        subject.commit_oid if subject is not None else "",
        (subject.ref or "") if subject is not None else "",
        marked_ref or "",
        pulls.token if pulls is not None else "",
        state,
    )


def _encoded_refs(
    listed: tuple[MirrorRef, ...],
    subject: GitRevisionSubject | None,
    *,
    kind: ListKind,
    query: str,
    working_tree: WorkingTree | None,
    pulls: RefPulls | None,
    origin: OriginStore | None = None,
) -> bytes:
    """The listing's filtered and encoded body for the Git memo.

    Run off the event loop: its cost grows with every ref the namespace holds, which only
    Git's output cap bounds. Measured 2026-11-19 at a load average of about 20, filtering
    10,001 refs took 7 ms and encoding them 13 ms.
    """

    page = source_refs(
        listed,
        subject,
        kind=kind,
        query=query,
        working_tree=working_tree,
        pulls=pulls,
        origin=origin,
    )
    return bytes(JSONResponse(dict(page)).body)


def _mirror_origin_state(source: MirrorSession, record: RecordedFreshness | None) -> OriginStore:
    """The mirror's fetch state, in the same envelope as a checkout's origin store."""

    fields = source.store_fields(record=record)
    return OriginStore(
        state="ready",
        reason=None,
        detail=None,
        # The status surface owns the mirror's display address, which can be a local
        # path. A refs listing needs only its operation and last-success timestamp.
        address=None,
        last_fetch_at=fields["last_fetch_at"],
        last_outcome=fields["last_outcome"],
        refreshing=fields["refreshing"],
    )


async def _ref_origin_record(session: StoreSession) -> RecordedFreshness | None:
    from metabrowser.cache.atomic import RecordError

    try:
        return await session.mirror.recorded_freshness()
    except (GitError, RecordError, PrivateStorageError, OSError):
        # A missing store record cannot qualify a memo entry. The Git rows can
        # still be read, just as when no default branch is recorded.
        return None


_FETCHED_RECORD_OUTCOMES: Final[frozenset[str]] = frozenset({"succeeded", "default_branch_unknown"})


def _record_fetch_stamp(record: RecordedFreshness | None) -> tuple[int, int] | None:
    """Only track ``state.yml``'s file stamp on outcomes that actually fetched refs (R26)."""

    if record is None or record.last_outcome not in _FETCHED_RECORD_OUTCOMES:
        return None
    return record.record_stamp


class _RefObservation(NamedTuple):
    """The inputs a body depicts, captured alongside the version of its Git refs."""

    key: tuple[str, ...] | None
    marked_ref: str | None
    working_tree: WorkingTree | None
    origin: OriginStore | None
    record_stamp: tuple[int, int] | None
    store_key: str | None
    ref_versions: tuple[str | None, ...]

    def memo_key(self) -> tuple[str, ...] | None:
        if self.key is None:
            return None
        return (
            *self.key,
            json.dumps(self.working_tree, sort_keys=True, separators=(",", ":")),
            json.dumps(self.origin, sort_keys=True, separators=(",", ":")),
            repr(self.record_stamp),
            self.store_key or "",
        )


async def _observe_checkout_refs(
    source: CheckoutRevisions,
    store: CheckoutStore | None,
    *,
    kind: RefKind,
    query: str,
    subject: GitRevisionSubject | None,
    pulls: RefPulls | None,
) -> _RefObservation:
    location = GitLocation.filesystem(source.root)
    local_version = await owned_ref_state(location)
    session = source.origin
    store_location = store.refs_location() if store is not None and kind != "branch" else None
    origin_version = await ref_state(store_location) if store_location is not None else None
    record = await _ref_origin_record(session) if session is not None else None
    origin = (
        store.state(record=record if store.session is session else None)
        if store is not None
        else None
    )
    marked_ref = record.default_ref if kind == "branch" and record is not None else None
    context, _info = await repo_info_for_refs(location, local_version)
    head_ref = context.head["ref"] if context is not None else None
    key = _refs_answer_key(
        location,
        state=local_version,
        kind=kind,
        query=query,
        subject=subject,
        marked_ref=head_ref,
        pulls=pulls,
    )
    if key is not None:
        if session is not None and (
            record is None or (kind != "branch" and origin_version is None)
        ):
            key = None
        else:
            key = (*key, marked_ref or "", origin_version or "")
    tree = _working_tree(source, subject, context.head, None) if context is not None else None
    return _RefObservation(
        key,
        marked_ref,
        tree,
        origin,
        _record_fetch_stamp(record),
        session.mirror.key if session is not None else None,
        (local_version, origin_version),
    )


async def _observe_mirror_refs(
    source: MirrorSession,
    subject: GitRevisionSubject,
    *,
    kind: RefKind,
    query: str,
    pulls: RefPulls | None,
) -> _RefObservation:
    location = GitLocation.revision(subject.command_target, subject.commit_oid)
    version = await ref_state(location)
    record = await _ref_origin_record(source)
    origin = _mirror_origin_state(source, record)
    marked_ref = record.default_ref if kind == "branch" and record is not None else None
    key = _refs_answer_key(
        location,
        state=version if record is not None else None,
        kind=kind,
        query=query,
        subject=subject,
        marked_ref=marked_ref,
        pulls=pulls,
    )
    return _RefObservation(
        key,
        marked_ref,
        None,
        origin,
        _record_fetch_stamp(record),
        source.mirror.key,
        (version,),
    )


def _working_tree(
    source: CheckoutRevisions,
    subject: GitRevisionSubject | None,
    head: GitHead,
    tip: CheckedOutHead | None,
) -> WorkingTree:
    """A checkout's working tree as a listing reports it, with ``HEAD`` as read now.

    *head* is ``HEAD`` as :func:`~metabrowser.git.repo.repo_info` has it, which it keeps
    for ``GIT_REPO_INFO_TTL_S``: a listing asked for within that of a ``git checkout``
    would name the branch left. So the branch and commit are *tip*'s, read from the
    checkout's own files (:func:`~metabrowser.repository_context.checked_out_head`, which
    runs no Git and is what the page's first paint names), and *head* answers only where
    those files do not: a reftable repository, or one with no commit yet.
    """

    if tip is not None:
        ref = f"refs/heads/{tip.branch}" if tip.branch is not None else None
        commit: str | None = tip.revision
    else:
        ref, commit = head["ref"], head["revision"]
    return WorkingTree(
        current=subject is None,
        head=ref,
        head_name=checkout_ref_name(ref),
        head_commit=commit,
        name=source.display.name,
        location=source.display.location,
    )


async def api_source_refs(request: Request) -> Response:
    """``GET /api/source/refs?kind=branch|tag|remote|working_tree&q=`` — what to choose among.

    A mirror's branches or tags, read from the mirror alone. A checkout's branches, tags,
    or remote-tracking branches (``kind=remote``), read from its own Git directory, with
    ``working_tree`` saying whether its working tree is served and where its ``HEAD`` is.
    A checkout's ``kind=working_tree`` lists no ref and answers that alone: it reads two
    small files and runs no Git, so a page asks it each time the checkout's ``HEAD`` moves
    (``HEAD_WATCH_PATH`` in ``file_watches.py``). A plain folder, a
    subdirectory of a checkout, or a pin with no mirror answers
    ``unsupported_for_subject`` (409); a ``kind`` the subject has no list of, or an
    overlong ``q``, ``invalid_request`` (400).

    The answer is kept in the Git routes' memo (:mod:`metabrowser.git.route_memo`) under
    :func:`_refs_answer_key`, and carries that memo's entity tag, so the same listing
    asked again while no ref moved runs no Git. Measured 2026-11-19 at a load average of
    13: naming the state took 20 ms over 1,301 loose branches and 0.4 ms packed, against
    the 77 and 29 ms a listing takes. The memo keeps only what it can: a body over its
    ``MAX_ENTRY_BYTES``, past about 9,000 branches (about 5,200 where each is the head of a
    pull request), is served and not kept, and a
    repository with more loose refs than ``MAX_REF_ENTRIES`` has no state to key on, so
    every listing of either runs Git. Both 10,001-branch checkouts measured beside
    ``REFS_MAX_QUERY_CHARS`` are such, the packed one by its body and the loose one by
    its 20,001 loose refs.
    """

    params = request.query_params
    kind = params.get("kind", "branch")
    query = params.get("q", "")
    if len(query) > REFS_MAX_QUERY_CHARS:
        return _error("the filter is too long", "invalid_request", 400)
    try:
        source = _switchable(request, "refs")
    except UnsupportedSourceCapabilityError as exc:
        # A kind no subject has is refused as before, whatever is served.
        if kind not in _CHECKOUT_REF_KINDS:
            return _error(_KIND_REFUSAL[False], "invalid_request", 400)
        return JSONResponse(unsupported_source_payload(exc), status_code=409)
    of_checkout = isinstance(source, CheckoutRevisions)
    if kind not in (_CHECKOUT_REF_KINDS if of_checkout else _MIRROR_REF_KINDS):
        return _error(_KIND_REFUSAL[of_checkout], "invalid_request", 400)
    kind = cast(ListKind, kind)
    subject = as_git_revision_subject(get_source_session().subject)
    if kind == WORKING_TREE_KIND:
        checkout = cast(CheckoutRevisions, source)
        context, _info = await repo_info(checkout.root)
        if context is None:
            # Git does not take the served root for a repository's root.
            return JSONResponse(
                unsupported_source_payload(UnsupportedSourceCapabilityError("refs")),
                status_code=409,
            )
        tip = await asyncio.to_thread(checked_out_head, checkout.root)
        tree = _working_tree(checkout, subject, context.head, tip)
        return JSONResponse(
            dict(source_refs((), subject, kind=kind, query=query, working_tree=tree))
        )
    # What the provider has cached: never fetched here. A tag is no pull request's head.
    # Imported here, past the refusal a plain folder gets, so a folder's page never loads
    # the providers (tests/test_plugin_public_api.py).
    from metabrowser.cache.providers import ref_pulls_for

    pulls: RefPulls | None = None
    if kind != "tag":
        try:
            pulls = await ref_pulls_for(request.app)
        except Exception as exc:
            # The pull requests are an addition the listing can do without: a provider
            # that fails to read its cache shows none, and logs why, rather than fail the
            # list of branches the reader came to choose from (mb-tjbm review A10).
            log.warning("the pull requests of the refs could not be read: %s", exc)
    store = checkout_store(request.app) if of_checkout else None

    async def observe() -> _RefObservation:
        if isinstance(source, CheckoutRevisions):
            return await _observe_checkout_refs(
                source, store, kind=kind, query=query, subject=subject, pulls=pulls
            )
        # The switchable mirror serves a pin.
        return await _observe_mirror_refs(
            source, cast("GitRevisionSubject", subject), kind=kind, query=query, pulls=pulls
        )

    async def read(observation: _RefObservation) -> bytes | None:
        if isinstance(source, CheckoutRevisions):
            head, listed = await source.list_refs(kind, origin_default_ref=observation.marked_ref)
            tree = observation.working_tree
            if tree is not None and head != tree["head"]:
                return None
        else:
            listed = await source.mirror.list_refs(kind, default_ref=observation.marked_ref)
        return await asyncio.to_thread(
            _encoded_refs,
            listed,
            subject,
            kind=kind,
            query=query,
            working_tree=observation.working_tree,
            pulls=pulls,
            origin=observation.origin,
        )

    try:
        if store is not None:
            await store.ensure_open()
        answer = await observed_answer(
            request, observe=observe, key_for=_RefObservation.memo_key, read=read
        )
    except UnsupportedSourceCapabilityError as exc:
        # Git does not take the served root for a repository's root.
        return JSONResponse(unsupported_source_payload(exc), status_code=409)
    except CheckoutGitUnsupportedError as exc:
        # The Git needed is the detail; the page says Git is too old.
        return JSONResponse(content_error_wire(exc), status_code=exc.http_status)
    except ContentReadError as exc:
        # Git's text can name the store, so only the code leaves the server.
        log.warning("listing the refs failed: %s", exc)
        where = "checkout" if isinstance(source, CheckoutRevisions) else "mirror"
        return _error(f"the {where}'s refs could not be listed", exc.code, exc.http_status)
    if answer is not None:
        return answer
    # The smallest whole-second Retry-After lets the next read pass the burst
    # that exhausted the server-side attempts.
    retry_after = 1
    return JSONResponse(
        {
            "error": "Git refs changed while they were being read.",
            "code": "source_refs_moved",
            "retry_after_s": retry_after,
        },
        status_code=503,
        headers={"Retry-After": str(retry_after)},
    )


def _served_mirror(request: Request, capability: str) -> MirrorSession:
    mirror = mirror_session(request.app)
    if mirror is None or as_git_revision_subject(get_source_session().subject) is None:
        raise UnsupportedSourceCapabilityError(capability)
    return mirror


def _switchable_for_app(app: Any, capability: str) -> MirrorSession | CheckoutRevisions:
    """What lists refs and switches the pin for *app*: the served mirror, or the served checkout."""

    mirror = mirror_session(app)
    if mirror is not None and as_git_revision_subject(get_source_session().subject) is not None:
        return mirror
    checkout = checkout_revisions()
    if checkout is None:
        raise UnsupportedSourceCapabilityError(capability)
    return checkout


def _switchable(request: Request, capability: str) -> MirrorSession | CheckoutRevisions:
    """What lists refs and switches the pin here: the served mirror, or the served checkout.

    A checkout answers on its working tree and on each of its revisions. Anything else,
    a plain folder or a pin with no mirror, raises
    :class:`UnsupportedSourceCapabilityError`.
    """

    return _switchable_for_app(request.app, capability)


async def warm_source_refs(app: Any, kinds: Sequence[RefKind] = ("branch", "tag")) -> int:
    """Pre-warm ``GET /api/source/refs`` memos for *kinds* in :data:`GIT_ANSWERS`.

    Strictly read-only; called only from startup pre-warming on confirmed repository roots
    so plain folders and subfolders never import provider modules or touch the cache.
    Returns the number of ref lists stored in :data:`GIT_ANSWERS`.
    """
    try:
        source = _switchable_for_app(app, "refs")
    except UnsupportedSourceCapabilityError:
        return 0
    of_checkout = isinstance(source, CheckoutRevisions)
    subject = as_git_revision_subject(get_source_session().subject)
    store = checkout_store(app) if of_checkout else None
    if store is not None:
        try:
            await store.ensure_open()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.debug("source refs warm skipped store open: %s", type(exc).__name__)

    from metabrowser.cache.providers import ref_pulls_for

    warmed = 0
    for kind in kinds:
        if kind not in (_CHECKOUT_REF_KINDS if of_checkout else _MIRROR_REF_KINDS):
            continue
        pulls: RefPulls | None = None
        if kind != "tag":
            try:
                pulls = await ref_pulls_for(app)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.debug("source refs warm skipped ref pulls: %s", type(exc).__name__)

        async def _observe(k: RefKind = kind, p: RefPulls | None = pulls) -> _RefObservation:
            if isinstance(source, CheckoutRevisions):
                return await _observe_checkout_refs(
                    source, store, kind=k, query="", subject=subject, pulls=p
                )
            return await _observe_mirror_refs(
                source, cast("GitRevisionSubject", subject), kind=k, query="", pulls=p
            )

        try:
            before = await _observe()
            key = before.memo_key()
            if key is None:
                continue
            if GIT_ANSWERS.get(key) is not None:
                warmed += 1
                continue
            if isinstance(source, CheckoutRevisions):
                head, listed = await source.list_refs(kind, origin_default_ref=before.marked_ref)
                tree = before.working_tree
                if tree is not None and head != tree["head"]:
                    continue
            else:
                listed = await source.mirror.list_refs(kind, default_ref=before.marked_ref)
            body = await asyncio.to_thread(
                _encoded_refs,
                listed,
                subject,
                kind=kind,
                query="",
                working_tree=before.working_tree,
                pulls=pulls,
                origin=before.origin,
            )
            after = await _observe()
            if before == after:
                GIT_ANSWERS.put(key, body)
                warmed += 1
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.debug("source refs warm failed for kind=%s: %s", kind, type(exc).__name__)
    return warmed


class _BadRequestError(Exception):
    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


async def _json_object(request: Request) -> dict[str, Any]:
    """The request's JSON object body, read to at most :data:`MAX_SOURCE_REQUEST_BYTES`."""

    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_SOURCE_REQUEST_BYTES:
        raise _BadRequestError("the request body is too large", status_code=413)
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_SOURCE_REQUEST_BYTES:
            raise _BadRequestError("the request body is too large", status_code=413)
        chunks.append(chunk)
    try:
        decoded = json.loads(b"".join(chunks) or b"{}")
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise _BadRequestError("the request body is not JSON") from exc
    if not isinstance(decoded, dict):
        raise _BadRequestError("the request body must be a JSON object")
    return cast(dict[str, Any], decoded)


def _error(message: str, code: str, status_code: int) -> JSONResponse:
    return JSONResponse({"error": message, "code": code}, status_code=status_code)


def _refresh_request(body: dict[str, Any]) -> tuple[Literal["commit", "page", "refs"] | None, bool]:
    """The refresh intent, and whether a missing-commit request is an explicit retry."""

    unknown = sorted(set(body) - {"for", "retry"})
    if unknown:
        raise _BadRequestError('a refresh request names only "for" and "retry"')
    purpose = body.get("for")
    retry = body.get("retry", False)
    if purpose is not None and purpose not in ("commit", "page", "refs"):
        raise _BadRequestError('"for" may only be "commit", "page", or "refs"')
    if not isinstance(retry, bool) or (retry and purpose != "commit"):
        raise _BadRequestError('"retry" is true or false, and goes with "for": "commit"')
    return purpose, retry


async def api_source_refresh(request: Request) -> JSONResponse:
    """``POST /api/source/refresh`` — start or join a refresh of the served mirror.

    A folder that keeps a store of its checkout's origin answers for that store,
    whatever it serves (:meth:`~metabrowser.checkout_store.CheckoutStore.refresh`):
    the store is fetched, or made when there is none yet, and the answer adds
    ``origin``, the store's state, beside the folder's ``status``. Any other folder
    answers ``unsupported_for_subject`` (409).

    Returns ``202`` as soon as the job is scheduled; the response never waits on the
    network. ``refresh`` says whether this request started the job or joined one that
    was running, and ``status`` is the envelope as of that moment. When only the attended
    pull request is stale and the queue of pull requests has no room for its job, nothing
    starts and the answer is ``429`` with ``too_many``, as the pull-request route says.

    ``{"for": "commit"}`` asks for the fetch a commit the mirror lacks waits for
    (:meth:`~metabrowser.mirror_refresh.MirrorSession.request_commit_fetch`): the
    mirror's branches and tags, and the data served beside it. A page sends it by
    itself for a commit's address, so it fetches the mirror only when the last fetch is
    older than the freshness window; inside the window ``refresh`` is ``"fresh"`` and
    no mirror fetch starts, and the answer is ``200`` unless a refresh of the data
    beside the mirror is running. ``"retry": true`` is a reader's own click and always
    fetches. That answer also carries ``pull_refresh``: how the attended pull request's
    refresh was answered (``started``, ``joined``, or ``too_many`` when the queue had no
    room for it), or null when none was asked for, so a page can tell a fetch that ran
    from one a full queue refused.

    ``{"for": "refs"}`` is a chooser entry or its Retry: always start or join a fetch
    of the origin's branches and tags alone, even when the mirror is fresh and only
    its attended companion is stale. It does not refresh that companion. The default
    navigation Refresh retains its existing choice of work.

    ``{"for": "page"}`` is the ask a visible page makes by itself
    (:meth:`~metabrowser.mirror_refresh.MirrorSession.page_ask`). It fetches a mirror
    older than the freshness window, and otherwise asks the origin where the served
    branch is and fetches at once if it moved: ``refresh`` is then ``"probed"`` for a
    branch found where the mirror has it, ``"not_due"`` when nothing was asked of the
    origin, and both answer ``200``. It waits for the probe at most ``STORE_PROBE_WAIT_S``
    and never for a fetch. The status's ``probe_every_s`` says how often a page sends
    it: a number for one of the origin's branches, and null for any other pin, whose page
    sends none.

    A folder's page on one of its checkout's own branches, remote-tracking branches, or
    tags sends the same ask (:meth:`~metabrowser.checkout_revisions.CheckoutRevisions.observe`):
    the server reads where that ref is in the checkout, fetching nothing, and serves its
    new commit when the reader's commit or fetch moved it. ``refresh`` is ``"probed"``
    unless the store of the origin, when the folder keeps one, had a fetch to start or
    join, and a folder with no store answers it ``200`` where every other refresh of
    it is ``409``.
    """

    mirror: MirrorSession | None = None
    store: CheckoutStore | None = None
    checkout: CheckoutRevisions | None = None
    # Whether a page's ask read the checkout's own refs for the branch it shows.
    observed: bool | None = None
    try:
        purpose, retry = _refresh_request(await _json_object(request))
        for_commit = purpose == "commit"
        try:
            mirror = _served_mirror(request, "refresh")
        except UnsupportedSourceCapabilityError:
            # A folder that keeps a store of its checkout's origin refreshes that.
            store = checkout_store(request.app)
            if store is not None:
                await store.ensure_open()
            checkout = checkout_revisions()
            if purpose == "page" and checkout is not None:
                observed = await checkout.observe()
            if store is None or not store.fetchable:
                if observed is None:
                    raise
                store = None
    except _BadRequestError as exc:
        return _error(str(exc), "invalid_request", exc.status_code)
    except UnsupportedSourceCapabilityError as exc:
        return JSONResponse(unsupported_source_payload(exc), status_code=409)
    pulled: dict[str, Any] = {}
    if mirror is None and store is None:
        # A folder with no store to fetch, on one of its checkout's own branches: the
        # ask read where the branch is, which is all there is to ask.
        return JSONResponse(
            {"refresh": "probed", "status": dict(source_status(None, checkout))}, status_code=200
        )
    if mirror is None:
        assert store is not None
        started, pull_refresh = await store.refresh(purpose, retry=retry)
        if observed is not None and started == "not_due":
            # Nothing was due at the origin, and the checkout's own refs were read.
            started = "probed"
        if for_commit:
            pulled["pull_refresh"] = pull_refresh
        status = source_status(None, checkout_revisions())
        origin = store.state()
        pulled["origin"] = origin
        # The store's fetch is work accepted whatever the folder serves.
        accepted = started not in ("fresh", "probed", "not_due") or (
            origin is not None and origin["refreshing"]
        )
        return JSONResponse(
            {"refresh": started, **pulled, "status": dict(status)},
            status_code=202 if accepted else 200,
        )
    coord = connectivity_coordinator(request.app) or current_connectivity()
    manual_offline = coord.manual_offline if coord is not None else is_manual_offline()
    if manual_offline:
        if for_commit:
            pulled["pull_refresh"] = None
            return JSONResponse(
                {"refresh": "fresh", **pulled, "status": dict(source_status(mirror))},
                status_code=200,
            )
        return JSONResponse(
            {"refresh": "not_due", "status": dict(source_status(mirror))},
            status_code=200,
        )
    if for_commit:
        fetch = mirror.request_commit_fetch(retry=retry)
        started: str = fetch.refresh
        pulled["pull_refresh"] = fetch.pull_refresh
    elif purpose == "page":
        started = await mirror.page_ask()
    elif purpose == "refs":
        started = mirror.request_refresh(for_selection=True)
    else:
        started = mirror.request_refresh()
    status = source_status(mirror)
    if started == "too_many":
        # Only the attended pull request was stale, and the queue of pull requests is full.
        return JSONResponse(
            {
                "refresh": started,
                "status": dict(status),
                "error": "too many pull requests are being fetched; try again when one has finished",
                "code": "too_many",
            },
            status_code=429,
        )
    # Nothing scheduled and nothing running is an answer, not accepted work.
    accepted = started not in ("fresh", "probed", "not_due") or status["refreshing"]
    return JSONResponse(
        {"refresh": started, **pulled, "status": dict(status)},
        status_code=202 if accepted else 200,
    )


@runtime_checkable
class _LinkResolver(Protocol):
    """A served mirror that reads what a link selects in it (``StoreMirror.resolve_link``)."""

    @property
    def canonical_origin(self) -> str: ...

    async def resolve_link(
        self, selection: RepositorySelection
    ) -> ResolvedSelection | UnresolvedSelection: ...


# What a link into the repository the mirror lacks is called, by why: the codes are
# ``resolve.py``'s reasons, and none of these names a path or echoes the link.
_UNRESOLVED_LINK: Final[dict[str, str]] = {
    "ref_not_found": "the mirror has no branch, tag, or commit that this link names",
    "commit_not_found": "the mirror has no commit that this link names",
    "commit_ambiguous": "the link's commit ID names more than one commit; use more digits",
    "not_a_commit": "the link names an object that is not a commit",
    "invalid_ref": "the link does not name a valid ref or commit",
}


def _link_request(body: dict[str, Any]) -> tuple[str, bool]:
    """The link a link request names, and whether it may fetch."""

    unknown = sorted(set(body) - {"link", "fetch"})
    if unknown:
        raise _BadRequestError('a link request names only "link" and "fetch"')
    link = body.get("link")
    fetch = body.get("fetch", True)
    if not isinstance(link, str) or not link:
        raise _BadRequestError('"link" is a URL into the served repository')
    if not isinstance(fetch, bool):
        raise _BadRequestError('"fetch" is true or false')
    return link, fetch


def _link_selection(link: str, origin: str) -> RepositorySelection:
    """What *link* selects, read as ``metab LINK`` reads it, if it is into *origin*."""

    from metabrowser.cache.providers import url_reducers
    from metabrowser.cache.urls import GitSource, RepositorySelection, classify_root_argument

    classified = classify_root_argument(link, reducers=url_reducers())
    if not isinstance(classified, GitSource):
        raise _BadRequestError("the link is not a URL of a repository this server can read")
    if classified.normalized != origin:
        raise _BadRequestError(
            "the link is into another repository than the one this server serves",
            status_code=409,
        )
    return classified.selection or RepositorySelection()


def _link_error(
    message: str, code: str, status_code: int, *, outcome: str | None = None
) -> JSONResponse:
    """A link request's refusal: nowhere to go, and why."""

    return JSONResponse(
        {"error": message, "href": None, "code": code, "outcome": outcome},
        status_code=status_code,
    )


async def api_source_link(request: Request) -> JSONResponse:
    """``POST /api/source/link`` — open a link into the served repository in this server.

    The body is ``{"link": "<URL>"}``: a provider web URL into the repository the mirror
    serves, a pull request, a commit, a branch, a folder, or a file, read as ``metab
    LINK`` reads it, so a ref that holds a ``/`` ends where the mirror says. It is what
    the macOS app sends for every link into a repository: one mirror per repository,
    started on the repository itself, opens each link where it is
    (``arch-open-modes.md``, The File Menu).

    It resolves what the link selects against the mirror, switches the pin when needed,
    and starts or joins a refresh of the mirror, as ``POST /api/source/refresh`` does,
    so a link always brings the mirror up to date without racing its own lookup or pin
    switch; ``"fetch": false`` starts none. By what the link selects:

    - a pull request opens at ``/pull/<n>``, on the tab the link names, and switches
      nothing: a pull request is its own address space and reads its own head;
    - a commit opens at ``/commit/<id>`` with its full ID, and switches nothing;
    - the repository serves its default branch, as on GitHub, at ``/view/``;
    - a branch, tag, folder, or file serves the commit the link names, under the ref it
      names, at its ``/view/`` address, as ``POST /api/source/pin`` would. So a window
      never shows a link's page at another revision than the link's.

    Every answer has ``href``, ``code``, and ``outcome`` (null when unused). ``href`` is
    where the page goes, ``kind`` what the link selects, ``changed`` whether
    the served pin moved, ``refresh`` how the refresh was answered (``null`` without
    one), and ``status`` the envelope after the switch. A ref or commit the mirror lacks
    answers ``202`` with ``selection_pending`` while a fetch could bring it, and the
    client asks again with ``"fetch": false`` once ``refreshing`` in
    ``/api/source/status`` is false; when that refresh failed to fetch from the origin it
    answers ``502`` with ``selection_fetch_failed`` and ``outcome`` naming the failure,
    and otherwise, or with nothing to fetch, it is ``404`` with the reason's code. A link
    into another repository is ``409 other_repository``; a folder, a checkout among them,
    answers ``409`` as the refresh route does.
    """

    # Imported here: a folder's server, which registers these routes too, never reads a link.
    from metabrowser.cache.resolve import UnresolvedSelection
    from metabrowser.cli.selection_href import selection_view_href

    try:
        link, fetch = _link_request(await _json_object(request))
        mirror = _served_mirror(request, "link")
    except _BadRequestError as exc:
        return _link_error(str(exc), "invalid_link", exc.status_code)
    except UnsupportedSourceCapabilityError as exc:
        return JSONResponse(unsupported_source_payload(exc), status_code=409)
    resolver = mirror.mirror
    if not isinstance(resolver, _LinkResolver):
        return JSONResponse(
            unsupported_source_payload(UnsupportedSourceCapabilityError("link")), status_code=409
        )
    try:
        selection = _link_selection(link, resolver.canonical_origin)
    except _BadRequestError as exc:
        code = "other_repository" if exc.status_code == 409 else "invalid_link"
        return _link_error(str(exc), code, exc.status_code)
    link_key = (selection.kind, selection.ref_and_path, selection.commit, selection.pull_request)
    try:
        resolution = await resolver.resolve_link(selection)
    except GitError as exc:
        # Git's text can name the store, so only the code leaves the server.
        log.warning("resolving a link in the mirror failed: %s", exc)
        return _link_error("the link could not be read in the mirror", "git_failed", 500)
    if isinstance(resolution, UnresolvedSelection):
        if fetch and resolution.needs_fetch:
            # Start the refresh synchronously with recording the miss, after
            # ``resolve_link``, so the request's own refresh cannot race its lookup or
            # finish before the miss counter is recorded.
            refresh: str | None = mirror.request_refresh()
            # The mirror's own fetch, which the refresh above can leave out when only the
            # data served beside the mirror was stale; it joins the one already running.
            fetched = mirror.request_refresh(for_selection=True)
            refresh = "started" if "started" in (refresh, fetched) else fetched
            pull_job: str | None = None
            pull_job_refused = False
            if selection.pull_request is not None and mirror.pull_requests is not None:
                # A commit inside a pull request may come only with the pull request's own.
                asked = mirror.request_pull_refresh(selection.pull_request, "record")
                if asked == "too_many":
                    pull_job_refused = True
                else:
                    pull_job = mirror.pull_requests.key(selection.pull_request)
            mirror.record_link_miss(link_key, pull_job=pull_job, pull_job_refused=pull_job_refused)
            return JSONResponse(
                {
                    "error": "the mirror is fetching from its origin; ask again when it finishes",
                    "href": None,
                    "code": "selection_pending",
                    "outcome": None,
                    "kind": selection.kind,
                    "refresh": refresh,
                    "status": dict(source_status(mirror)),
                },
                status_code=202,
            )
        if resolution.needs_fetch:
            if mirror.link_miss_pending(link_key):
                return JSONResponse(
                    {
                        "error": "the mirror is fetching from its origin; ask again when it finishes",
                        "href": None,
                        "code": "selection_pending",
                        "outcome": None,
                        "kind": selection.kind,
                        "refresh": None,
                        "status": dict(source_status(mirror)),
                    },
                    status_code=202,
                )
            failed_outcome = mirror.link_miss_fetch_failed(link_key)
            if failed_outcome is not None:
                return _link_error(
                    "the mirror could not fetch from its origin; ask again when the origin is reachable",
                    "selection_fetch_failed",
                    502,
                    outcome=failed_outcome,
                )
        reason = resolution.reason
        return _link_error(
            _UNRESOLVED_LINK.get(reason, _UNRESOLVED_LINK["ref_not_found"]), reason, 404
        )
    mirror.clear_link_miss(link_key)
    changed = False
    href = selection_view_href(selection, resolution.path, commit=resolution.commit)
    if selection.kind == "file" or (
        selection.kind == "folder" and selection.view not in {"issues", "pulls"}
    ):
        try:
            changed, _session = await mirror.switch_pin(
                ref=None, oid=resolution.commit, under=resolution.ref
            )
        except SelectionError as exc:
            return _link_error(str(exc), exc.code, exc.http_status)
        except ContentReadError as exc:
            log.warning("serving a link's revision failed: %s", exc)
            return _link_error("the selection could not be opened", exc.code, exc.http_status)
    # Start the refresh after ``resolve_link`` and ``switch_pin`` so the link's own
    # refresh cannot move ``resolution.ref`` under ``switch_pin``.
    refresh = mirror.request_refresh() if fetch else None
    return JSONResponse(
        {
            "href": href,
            "code": None,
            "outcome": None,
            "kind": selection.kind,
            "changed": changed,
            "refresh": refresh,
            "status": dict(source_status(mirror)),
        }
    )


class _Selection(NamedTuple):
    ref: str | None
    oid: str | None
    under: str | None
    view: str | None
    working_tree: bool


def _selection(body: dict[str, Any], *, checkout: bool = False) -> _Selection:
    """What a pin request selects. *checkout* is whether a checkout answers it.

    Only a checkout has a working tree to return to, and its own refs for ``under``.
    ``view`` is the page's ``/view/`` address as sent, less its query and fragment.
    """

    unknown = sorted(set(body) - {"ref", "oid", "under", "view", "working_tree"})
    if unknown:
        raise _BadRequestError(
            'a pin request names only "ref", "oid", or "working_tree", with "under" and "view"'
            if checkout
            else 'a pin request names only "ref" or "oid", "under", and "view"'
        )
    ref = body.get("ref")
    oid = body.get("oid")
    under = body.get("under")
    view = _view_address(body.get("view"))
    working_tree = body.get("working_tree")
    if working_tree is not None:
        if not checkout:
            raise _BadRequestError('"working_tree" is for a checkout; a mirror has none')
        if working_tree is not True or ref is not None or oid is not None or under is not None:
            raise _BadRequestError('"working_tree" is true, alone or with "view"')
        return _Selection(None, None, None, view, True)
    if (ref is None) == (oid is None):
        raise _BadRequestError('give exactly one of "ref" and "oid"')
    if not isinstance(ref if ref is not None else oid, str):
        raise _BadRequestError("the selection must be a string")
    if under is not None:
        if oid is None or not isinstance(under, str):
            raise _BadRequestError('"under" names the ref a commit given by "oid" is served under')
        # Only a request that names one reads the mirror's ref rules, which a folder's
        # server, registering this table too, never loads (tests/test_plugin_public_api.py).
        from metabrowser.cache.resolve import CHECKOUT_REFS, MIRROR_REFS, is_pinnable_ref

        if not is_pinnable_ref(under, CHECKOUT_REFS if checkout else MIRROR_REFS):
            raise _BadRequestError(
                '"under" is a branch, a tag, or a remote-tracking branch of the checkout'
                if checkout
                else '"under" is an origin branch, a tag, or a pull request\'s refs/pull/<n>/head'
            )
    return _Selection(cast(str | None, ref), cast(str | None, oid), under, view, False)


def _view_address(view: object) -> str | None:
    """The ``/view/`` address a request names, without its query or fragment, or ``None``.

    A page sends its ``location.pathname``, which is percent-encoded ASCII, so anything
    else is refused before the pin switches, with nothing changed.
    """

    if view is None:
        return None
    if not (isinstance(view, str) and view.isascii() and view.startswith(VIEW_ROUTE_PREFIX)):
        raise _BadRequestError('"view" is a /view/ address')
    raw = view.split("?", 1)[0].split("#", 1)[0]
    if len(raw) > len(VIEW_ROUTE_PREFIX):
        raw = raw.removesuffix("/")
    return raw


def _view_identity(address: str | None, *, on_folder: bool = False) -> str | None:
    """The identity a page's ``/view/`` *address* names on the subject it was drawn for.

    ``None`` when the request names no address, and ``""`` for the root. On a pin the
    identity is a ``GitPath`` wire, optionally with a container's inner path. On a
    folder (*on_folder*) it is a path under the served root, contained as the view route
    contains it, and returned as the wire of the same names, which is what a revision
    calls that entry. An address that does not decode, as a stale or hand-written one
    may not, reads as the root.
    """

    if address is None:
        return None
    raw = address.encode("ascii")
    if not on_folder:
        return decode_view_logical_path(raw) or ""
    native = decode_safe_view_path(raw)
    if not native:
        return ""
    from metabrowser.git.tree_source import GitPath, GitPathError

    try:
        return GitPath.from_segments(*(os.fsencode(part) for part in native.split("/"))).to_wire()
    except (GitPathError, ValueError):
        return ""


def _folder_view(identity: str) -> str:
    """Where the entry a revision calls *identity* is in the served folder. Blocking.

    The same names as a path under the root, when the folder has that entry; the root
    otherwise. An entry inside a container file keeps its address when the folder has
    the container. Containment is the folder's own (``paths_safe``), so a name that
    would leave the root, or that this platform cannot spell, is the root.
    """

    from metabrowser.git.tree_source import GitPathError, split_git_container_wire

    try:
        git_path, inner = split_git_container_wire(identity)
        native = "/".join(os.fsdecode(segment) for segment in git_path.segments)
    except (GitPathError, ValueError):
        return VIEW_ROUTE_PREFIX
    if not native or any(part in {".", ".."} for part in native.split("/")):
        return VIEW_ROUTE_PREFIX
    target = _safe_path(native)
    try:
        if target is None or not target.exists():
            return VIEW_ROUTE_PREFIX
        if inner:
            if inner.count("/") + 1 > MAX_CONTAINER_INNER_DEPTH or not target.is_file():
                return VIEW_ROUTE_PREFIX
            return format_view_href(f"{native}/{inner}")
        return format_view_href(native) + ("/" if target.is_dir() else "")
    except (OSError, ValueError):
        return VIEW_ROUTE_PREFIX


async def view_on_pin(subject: GitRevisionSubject, identity: str) -> str:
    """Where a page showing the ``/view/`` *identity* goes on *subject*.

    The same entry, in its canonical spelling, when the revision has it; otherwise the
    root, ``/view/``. An entry inside a container file keeps its address when the
    revision has that file and the inner path is within the container depth bound; the
    view then answers for the inner entry as it would for any link. A line anchor or
    query is not kept: the lines may differ on another revision.
    """

    from metabrowser.git.tree_source import (
        GitPathError,
        resolve_git_blob_entry,
        split_git_container_wire,
    )

    if not identity:
        return VIEW_ROUTE_PREFIX
    try:
        git_path, inner = split_git_container_wire(identity)
        if not git_path.segments:
            return VIEW_ROUTE_PREFIX
        if inner:
            if inner.count("/") + 1 > MAX_CONTAINER_INNER_DEPTH:
                return VIEW_ROUTE_PREFIX
            container = await resolve_git_blob_entry(subject.tree_source, git_path)
            return VIEW_ROUTE_PREFIX if container is None else format_view_href(identity)
        entry = await subject.tree_source.resolve_path(git_path)
    except (GitPathError, ContentReadError, ValueError) as exc:
        log.debug("the page's address is not in the new pin: %s", exc)
        return VIEW_ROUTE_PREFIX
    if entry is None:
        return VIEW_ROUTE_PREFIX
    return VIEW_ROUTE_PREFIX + git_path.to_wire() + ("/" if entry.is_tree else "")


# The first characters of a ``GitPath`` wire segment, which a revision's address begins with.
_WIRE_SEGMENT: Final = "g1-"


async def crossed_view_href(raw_path: bytes) -> str | None:
    """Where a ``/view/`` address written for the other side of a checkout goes, or ``None``.

    A checkout's server shows its working tree or one of its revisions, and the two name
    an entry differently: a folder by its path, a revision by a ``GitPath`` wire. An
    address of one, kept by a tab, a history entry, or a bookmark, can arrive while the
    other is served. This answers the address to send it to instead, by the translation
    a switch's ``view_href`` uses:

    - on a revision, a folder's path goes to the same names in the revision when it has
      them, and to the root otherwise, where it would be refused as no address at all;
    - on the working tree, a revision's wire goes to the same names in the folder when
      it has them, and to the root otherwise. The caller asks only for an address the
      folder has no entry by, and one that merely begins as a wire does is the folder's
      own missing path.

    ``None`` for any other server, and for an address that needs no translation.
    """

    checkout = checkout_revisions()
    if checkout is None:
        return None
    try:
        address = _view_address(raw_path.decode("ascii"))
    except (UnicodeDecodeError, _BadRequestError):
        return None
    if address is None:
        return None
    pin = as_git_revision_subject(get_source_session().subject)
    if pin is not None:
        identity = _view_identity(address, on_folder=True)
        return await view_on_pin(pin, identity) if identity else VIEW_ROUTE_PREFIX
    identity = decode_view_logical_path(address.encode("ascii")) or ""
    if not identity.startswith(_WIRE_SEGMENT):
        return None
    from metabrowser.git.tree_source import GitPathError, split_git_container_wire

    try:
        split_git_container_wire(identity)
    except (GitPathError, ValueError):
        # Not a wire, only a name that begins as one: the folder's own missing path.
        return None
    return await asyncio.to_thread(_folder_view, identity)


async def api_source_pin(request: Request) -> JSONResponse:
    """``POST /api/source/pin`` — serve another branch, tag, or commit of the mirror.

    The body is ``{"ref": "<branch or tag>"}`` or ``{"oid": "<commit ID>"}``, and
    optionally ``"view"``, the ``/view/`` address the page shows: the answer's
    ``view_href`` is then where that page goes on the new pin (:func:`view_on_pin`).
    With ``"oid"``, ``"under"`` names the full ref the commit is served under, as View on
    branch names ``refs/pull/<n>/head``; when the mirror's ref is not at the commit, as
    for a page drawn before the pull request moved on, nothing is switched and the answer
    is ``409`` with ``ref_moved``.
    The selection is resolved in the mirror alone: a branch, then a tag, then a commit ID.
    In a server, one the mirror lacks answers ``202`` with ``selection_pending`` and
    starts one background fetch; asking again after it ends answers the switch or
    ``404``.
    On success the old tree source is closed, the new one attached under a new session
    generation, and ``status`` is the new envelope; ``changed`` is false when the
    selection names what is already served.

    A folder that is a repository's root answers for its own checkout. The selection is
    resolved in the checkout's refs alone, a branch, then a tag, then a remote-tracking
    branch, then a commit ID, and nothing is fetched for one it lacks, which is ``404``.
    The revision is served in the folder's place, read from the checkout's Git objects
    and under the untrusted profile, and the checkout is not written.
    ``{"working_tree": true}`` serves the folder again. ``view_href`` crosses between the
    folder's addresses and the revision's: the same names on the other side when the
    entry is there, else the root.
    """

    try:
        body = await _json_object(request)
        source = _switchable(request, "pin")
        if isinstance(source, CheckoutRevisions):
            # The store of its origin, if the cache has one: an origin branch is read
            # from it, and a one-shot command opens it at the request that needs it.
            store = checkout_store(request.app)
            if store is not None:
                await store.ensure_open()
        selection = _selection(body, checkout=isinstance(source, CheckoutRevisions))
        # Where the page is, read on the subject it was drawn for, before any switch.
        identity = _view_identity(
            selection.view,
            on_folder=as_git_revision_subject(get_source_session().subject) is None,
        )
    except _BadRequestError as exc:
        return _error(str(exc), "invalid_selection", exc.status_code)
    except UnsupportedSourceCapabilityError as exc:
        return JSONResponse(unsupported_source_payload(exc), status_code=409)
    mirror = source if isinstance(source, MirrorSession) else None
    checkout = source if isinstance(source, CheckoutRevisions) else None

    def status() -> dict[str, Any]:
        return dict(source_status(mirror, checkout))

    try:
        if selection.working_tree:
            assert checkout is not None
            changed, session = await checkout.serve_working_tree()
        else:
            changed, session = await source.switch_pin(
                ref=selection.ref, oid=selection.oid, under=selection.under
            )
    except SelectionPendingError as exc:
        return JSONResponse(
            {"error": str(exc), "code": exc.code, "refresh": exc.refresh, "status": status()},
            status_code=exc.http_status,
        )
    except SelectionError as exc:
        return _error(str(exc), exc.code, exc.http_status)
    except UnsupportedSourceCapabilityError as exc:
        return JSONResponse(unsupported_source_payload(exc), status_code=409)
    except CheckoutGitUnsupportedError as exc:
        return JSONResponse(content_error_wire(exc), status_code=exc.http_status)
    except ContentReadError as exc:
        # A Git failure while resolving or opening. Its text can name the store, so
        # only the code leaves the server.
        log.warning("switching the pin failed: %s", exc)
        return _error("the selection could not be opened", exc.code, exc.http_status)
    answer: dict[str, Any] = {"changed": changed, "status": status()}
    if checkout is not None:
        # Where the revision is read from: the store Metabrowser keeps of the origin, or
        # the checkout itself; null on the working tree.
        answer["read_from"] = checkout.read_from
    switched = as_git_revision_subject(session.subject)
    if identity is not None:
        if switched is not None:
            answer["view_href"] = await view_on_pin(switched, identity)
        elif checkout is not None:
            answer["view_href"] = await asyncio.to_thread(_folder_view, identity)
    return JSONResponse(answer)


# A page on a pin names the commit it was rendered for on every data request
# (static/source-pin-guard.js). A request that names another commit than the one served
# is from a page showing a pin the server no longer serves -- switched since, or served
# by an earlier run of the server -- and is refused rather than answered from the new
# pin, which would mix two revisions on one page. The commit, not the session
# generation, is the token: a generation counts from 1 again in every process.
PIN_HEADER: Final = "x-metabrowser-pin"
PIN_CHANGED_HEADER: Final = "x-metabrowser-pin-changed"
# What the page of a checkout's working tree names where a pin's page names its commit.
# Such a folder's server can come to serve a revision, so its page says what it shows
# too, and is refused rather than answered from the revision. Not a commit ID, which is
# hexadecimal, so it can never name a served pin.
WORKING_TREE_PIN: Final = "working-tree"
_PIN_EXEMPT_PREFIX: Final = "/api/source/"
# The event log's routes (event_log_route.py) answer about the server, whichever revision
# it serves. A page left on an old pin still sends its reports there, the last of them as
# it is left, and its Details read the log, so neither is refused (A4, review A of #629).
_PIN_EXEMPT_EVENT_LOG: Final = "/api/event-log"


def pin_changed_response(claimed: str | None) -> JSONResponse | None:
    """Return the standard refusal when a caller names a different served pin."""
    if claimed is None:
        return None
    current = _served_pin()
    if current is None or claimed.strip() == (current or WORKING_TREE_PIN):
        return None
    return JSONResponse(
        {
            "error": "the server now serves another revision; reload the page",
            "code": "pin_changed",
            "pin": current or None,
        },
        status_code=409,
        headers={PIN_CHANGED_HEADER: current, "cache-control": "no-store"},
    )


class SourcePinGuard:
    """Refuse an ``/api`` request made for a commit the server does not serve.

    Only a request that names a commit is checked, so ``curl``, ``metab --api``, and a
    plain folder's page, which send none, are unaffected. The page of a checkout's
    working tree names :data:`WORKING_TREE_PIN`, since its server can serve a revision
    of the checkout instead, and is refused while one is served. The ``/api/source/``
    routes are exempt: a page learns what is served from the status route and switches
    through the pin route. So are the event log's, which are about the server. The
    ``/api/git/`` routes are not: the Commits tab's history is the served revision's, as
    the Files tab's tree is (``session_git_location`` in ``git/routes.py``), and a page's
    freshness row, at the foot of the pane, offers the reload on every tab. The refusal
    is ``409 pin_changed`` with the served commit, or an empty value when a folder is
    served, in :data:`PIN_CHANGED_HEADER`, which the page reads without consuming the
    body.

    One request that names nothing is refused too, on a server that can show a working
    tree. A working-tree page takes its guard with the selector's bundle, after its first
    requests, so for a moment it names nothing, and a revision served from another tab in
    that moment would answer it. While a checkout's revision is served, a page's own
    ``fetch`` that names no commit cannot be that revision's page, which names its commit
    from before its first script: it is a page of something else, and is refused as the
    working tree's is. A browser says which requests those are (``Sec-Fetch-Site:
    same-origin`` with ``Sec-Fetch-Dest: empty``); ``curl`` and ``metab --api`` send
    neither and are answered. A mirror has no working tree and no such page, so a
    mirror's server is left as it was: a worker's or a frame's request there, which
    cannot carry the commit, is answered.
    """

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") == "http" and qualified_source(scope) is None and _guarded(scope):
            claimed = _header(scope, PIN_HEADER.encode())
            if (
                claimed is None
                and _own_page_fetch(scope)
                and _served_pin()
                and checkout_revisions() is not None
            ):
                # A page that is not the served revision's, on a server that has a
                # working tree to show: what a working-tree page names. A mirror has no
                # such page, and its requests are checked only by what they name.
                claimed = WORKING_TREE_PIN
            response = pin_changed_response(claimed)
            if response is not None:
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


def _route_path(scope: dict[str, Any]) -> str:
    path = str(scope.get("path") or "")
    root_path = str(scope.get("root_path") or "")
    if root_path and path.startswith(root_path):
        path = path[len(root_path) :]
    return path


def _guarded(scope: dict[str, Any]) -> bool:
    path = _route_path(scope)
    return (
        path.startswith("/api/")
        and not path.startswith(_PIN_EXEMPT_PREFIX)
        and path != _PIN_EXEMPT_EVENT_LOG
        and not path.startswith(f"{_PIN_EXEMPT_EVENT_LOG}/")
        and not path.startswith("/api/fonts/")
    )


def _own_page_fetch(scope: dict[str, Any]) -> bool:
    """Whether a browser says this is a ``fetch`` made by one of this server's own pages.

    The fetch metadata the origin check reads: a script's request to its own origin, as
    ``fetch`` and an event stream are, and not a navigation, an image, or a frame. A
    client that is no browser sends neither header.
    """

    return (
        _header(scope, b"sec-fetch-site") == "same-origin"
        and _header(scope, b"sec-fetch-dest") == "empty"
    )


def _header(scope: dict[str, Any], name: bytes) -> str | None:
    for key, value in scope.get("headers") or []:
        if key == name:
            return bytes(value).decode("latin-1")
    return None


def _served_pin() -> str | None:
    """The served commit, ``""`` for a folder, or ``None`` when nothing is open yet."""

    try:
        subject = get_source_session().subject
    except SubjectNotOpenError:
        return None
    pin = as_git_revision_subject(subject)
    return pin.commit_oid if pin is not None else ""


# Bounded reason string length on ``POST /api/source/connectivity``.
_CONNECTIVITY_MAX_REASON_CHARS: Final = 256


class _ConnectivityHintBody(NamedTuple):
    hint: ConnectivityHint | None
    constrained: bool | None
    manual_offline: bool | None
    reason: str | None


def _connectivity_request(body: dict[str, Any]) -> _ConnectivityHintBody:
    """Validate the JSON body for ``POST /api/source/connectivity``."""

    unknown = sorted(set(body) - {"hint", "constrained", "manual_offline", "reason"})
    if unknown:
        raise _BadRequestError(
            'a connectivity request names only "hint", "constrained", "manual_offline", and "reason"'
        )
    raw_hint = body.get("hint")
    if raw_hint is not None and raw_hint not in ("online", "offline"):
        raise _BadRequestError('"hint" must be "online", "offline", or null')
    raw_constrained = body.get("constrained")
    if raw_constrained is not None and not isinstance(raw_constrained, bool):
        raise _BadRequestError('"constrained" must be true, false, or null')
    raw_manual = body.get("manual_offline")
    if raw_manual is not None and not isinstance(raw_manual, bool):
        raise _BadRequestError('"manual_offline" must be true, false, or null')
    raw_reason = body.get("reason")
    if raw_reason is not None and (
        not isinstance(raw_reason, str) or len(raw_reason) > _CONNECTIVITY_MAX_REASON_CHARS
    ):
        raise _BadRequestError(
            f'"reason" must be a string of at most {_CONNECTIVITY_MAX_REASON_CHARS} characters'
        )
    return _ConnectivityHintBody(
        hint=raw_hint,
        constrained=raw_constrained,
        manual_offline=raw_manual,
        reason=raw_reason,
    )


async def api_source_connectivity(request: Request) -> JSONResponse:
    """``POST /api/source/connectivity`` — update or inspect upstream connectivity state.

    Valid on every server mode (plain folder, repository checkout, and cloud mirror).
    Accepts optional ``hint`` (``"online"`` | ``"offline"``), ``constrained`` (bool),
    ``manual_offline`` (bool), and ``reason`` (short string), updates the app-scoped
    :class:`~metabrowser.connectivity.ConnectivityCoordinator`, triggers single-canary
    probes for previously failing hosts on ``"online"``, and returns ``200`` with the
    updated snapshot. Invalid bodies return ``400`` (``invalid_request``).
    """

    try:
        parsed = _connectivity_request(await _json_object(request))
    except _BadRequestError as exc:
        return _error(str(exc), "invalid_request", exc.status_code)
    coord = connectivity_coordinator(request.app) or current_connectivity()
    if coord is None:
        coord = ConnectivityCoordinator()
        request.app.state.connectivity = coord
    previously_manual = coord.manual_offline
    previously_failing = coord.failing_hosts() if parsed.hint == "online" else ()
    snapshot = coord.apply_hint(
        hint=parsed.hint,
        constrained=parsed.constrained,
        manual_offline=parsed.manual_offline,
        reason=parsed.reason,
    )
    leaving_manual = previously_manual and not coord.manual_offline
    if not coord.manual_offline:
        if parsed.hint == "online" and previously_failing:
            coord.schedule_canary_probes(previously_failing)
        elif leaving_manual:
            tracked_hosts = tuple(snapshot.get("hosts", {}).keys())
            if tracked_hosts:
                coord.schedule_canary_probes(tracked_hosts)
    return JSONResponse(snapshot, status_code=200)


SOURCE_ROUTES = [
    Route("/api/source/status", api_source_status),
    Route("/api/source/refs", api_source_refs),
    Route("/api/source/refresh", api_source_refresh, methods=["POST"]),
    Route("/api/source/pin", api_source_pin, methods=["POST"]),
    Route("/api/source/link", api_source_link, methods=["POST"]),
    Route("/api/source/connectivity", api_source_connectivity, methods=["POST"]),
]


__all__ = [
    "MAX_SOURCE_REQUEST_BYTES",
    "PIN_CHANGED_HEADER",
    "PIN_HEADER",
    "REFS_MAX_QUERY_CHARS",
    "SOURCE_ROUTES",
    "WORKING_TREE_KIND",
    "WORKING_TREE_PIN",
    "CheckoutOwnRef",
    "SourcePinGuard",
    "SourceRef",
    "SourceRefs",
    "SourceStatus",
    "WorkingTree",
    "api_source_connectivity",
    "api_source_pin",
    "api_source_refresh",
    "api_source_refs",
    "api_source_status",
    "crossed_view_href",
    "source_refs",
    "source_status",
    "view_on_pin",
    "warm_source_refs",
]
