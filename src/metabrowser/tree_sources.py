"""Open and bind a repository subject for one source-qualified read."""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncGenerator, Callable, Mapping
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any, Final
from urllib.parse import urlencode

from starlette.datastructures import QueryParams
from starlette.responses import JSONResponse, Response

from metabrowser.checkout_revisions import checkout_revisions
from metabrowser.content_errors import ContentReadError
from metabrowser.inventory_engine.contract import canonical_inventory_path
from metabrowser.mirror_refresh import (
    InvalidSelectionError,
    SelectionError,
    SelectionNotFoundError,
    mirror_session,
)
from metabrowser.source import (
    RepositorySubject,
    UnsupportedSourceCapabilityError,
    as_git_revision_subject,
    source_for_read,
)
from metabrowser.view_routes import TreeRoute, TreeSource, decode_tree_route, is_valid_tree_source

if TYPE_CHECKING:
    from starlette.applications import Starlette
    from starlette.types import ASGIApp, Message, Receive, Scope, Send


_SOURCE_PARAM: Final = "_mb_source"
_REVISION_PARAM: Final = "_mb_revision"
_FILE_VIEW_PARAM: Final = "tree_view"
_BOUND_SOURCE: Final = "metabrowser.qualified_source"
WORKTREE_RAW_PREFIX: Final = "/raw-worktree/"
# These POST bodies carry document render options. They read the qualified file.
_RENDER_READS: Final = frozenset({"/api/kpress/render", "/api/kpress/export"})


def qualified_source(scope: Mapping[str, Any]) -> TreeSource | None:
    """Return the selector whose subject was bound to this request."""

    source = scope.get(_BOUND_SOURCE)
    return source if isinstance(source, TreeSource) else None


def requested_worktree(scope: Mapping[str, Any]) -> bool | None:
    """Classify raw trust before routing. Invalid qualified requests stay scriptless."""

    params = _query(scope)
    if _SOURCE_PARAM not in params and _REVISION_PARAM not in params:
        return None
    try:
        selection = _read_source(params)
    except InvalidSelectionError:
        return False
    return selection == (TreeSource("worktree"), None)


def _query(scope: Mapping[str, Any]) -> QueryParams:
    return QueryParams(scope.get("query_string", b""))


def _read_source(params: QueryParams) -> tuple[TreeSource, str | None] | None:
    addresses = params.getlist(_SOURCE_PARAM)
    revisions = params.getlist(_REVISION_PARAM)
    if not addresses and not revisions:
        return None
    if len(addresses) != 1 or len(revisions) > 1:
        raise InvalidSelectionError("give one qualified source and at most one revision")
    route = decode_tree_route(addresses[0].encode("utf-8"))
    if route is None or route.path:
        raise InvalidSelectionError("the source must name a tree root")
    return route.source, revisions[0] if revisions else None


def _filesystem_identity(view: TreeRoute) -> str:
    try:
        return canonical_inventory_path(os.fsdecode(b"/".join(view.path)))
    except (UnicodeError, ValueError) as exc:
        raise InvalidSelectionError("invalid file path") from exc


def _file_query(params: QueryParams, view: TreeRoute, subject: RepositorySubject) -> bytes:
    if subject.filesystem_root is None:
        from metabrowser.git.tree_source import GitPath

        path = GitPath.from_segments(*view.path).to_wire()
    else:
        path = _filesystem_identity(view)
    ordinary = [
        (key, value) for key, value in params.multi_items() if key not in {_FILE_VIEW_PARAM, "path"}
    ]
    ordinary.append(("path", path))
    return urlencode(ordinary).encode("ascii")


async def _file_view_exists(view: TreeRoute, subject: RepositorySubject) -> bool:
    pin = as_git_revision_subject(subject)
    if pin is not None:
        from metabrowser.git.tree_source import GitPath, follow_git_symlinks

        tree = pin.tree_source
        entry = await tree.resolve_path(GitPath.from_segments(*view.path))
        if entry is not None and entry.is_symlink:
            entry = await follow_git_symlinks(tree, entry)
        return entry is not None and (not entry.is_blob or entry.size is not None)
    handle = await asyncio.to_thread(subject.content.resolve, _filesystem_identity(view))
    return handle is not None and (handle.is_file or handle.is_dir)


def _reuse_root_index(app: Starlette, subject: RepositorySubject) -> None:
    pin = as_git_revision_subject(subject)
    if pin is None:
        return
    from metabrowser.git.tree_source import GitRootIndexMemo

    memo = getattr(app.state, "qualified_root_indexes", None)
    if not isinstance(memo, GitRootIndexMemo):
        memo = app.state.qualified_root_indexes = GitRootIndexMemo()
    pin.tree_source.share_root_index(memo)


@asynccontextmanager
async def open_tree_source(
    app: Starlette, source: TreeSource, *, revision: str | None = None
) -> AsyncGenerator[RepositorySubject]:
    """Open a checkout or mirror subject without changing the server selection.

    A revision accompanying a named selector keeps one render's reads together.
    Resolve it in the same store as that selector even after the ref moves.
    """

    if not is_valid_tree_source(source):
        raise InvalidSelectionError("invalid tree source")
    if revision is not None and (
        not is_valid_tree_source(TreeSource("rev", revision))
        or source.kind == "worktree"
        or (source.kind == "rev" and source.selector != revision)
    ):
        raise InvalidSelectionError("the revision must agree with the tree source")

    if (checkout := checkout_revisions()) is not None:
        async with checkout.open_tree_source(source, revision=revision) as subject:
            _reuse_root_index(app, subject)
            yield subject
        return

    mirror = mirror_session(app)
    if mirror is None or source.kind == "worktree":
        raise UnsupportedSourceCapabilityError("tree source")

    from metabrowser.cache.pull_refs import pull_head_ref
    from metabrowser.cache.resolve import MIRROR_REFS

    if source.kind == "remote" and not source.selector.startswith("origin/"):
        raise SelectionNotFoundError("the mirror only keeps the origin's branches")
    ref: str | None = None
    oid = revision
    if source.kind == "rev":
        oid = source.selector
    elif source.kind == "pull":
        ref = pull_head_ref(int(source.selector))
    elif source.kind == "branch":
        ref = MIRROR_REFS.branch + source.selector
    elif source.kind == "remote":
        ref = MIRROR_REFS.branch + source.selector.removeprefix("origin/")
    else:
        ref = MIRROR_REFS.tag + source.selector

    pin = (
        await mirror.mirror.open_exact_revision(oid, ref=ref)
        if oid is not None
        else await mirror.mirror.open_selection(ref=ref, oid=None)
    )
    try:
        _reuse_root_index(app, pin)
        yield pin
    finally:
        await pin.tree_source.aclose()


def tree_source_error(exc: SelectionError | ContentReadError) -> JSONResponse:
    """Render a source failure using the existing read-response vocabulary."""

    if isinstance(exc, SelectionNotFoundError):
        message = "This Git source could not be found."
    elif isinstance(exc, InvalidSelectionError):
        message = "This code address is invalid."
    else:
        message = "The requested source could not be read."
    detail = str(exc) if isinstance(exc, SelectionError) else exc.reader_message
    return JSONResponse(
        {"error": message, "code": exc.code, "detail": detail}, status_code=exc.http_status
    )


class TreeSourceReads:
    """Scope an ordinary API or raw read to the same subject for its whole response."""

    def __init__(self, app: ASGIApp, route_path: Callable[[Scope], str]) -> None:
        self.app = app
        self.route_path = route_path

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = self.route_path(scope)
        raw_worktree = path.startswith(WORKTREE_RAW_PREFIX)
        if scope["type"] != "http" or (
            not raw_worktree
            and (
                not (path.startswith(("/api/", "/raw/")) or path == "/raw")
                or not scope.get("query_string")
            )
        ):
            await self.app(scope, receive, send)
            return
        file_view: TreeRoute | None = None
        try:
            params = _query(scope)
            selection = _read_source(params)
            views = params.getlist(_FILE_VIEW_PARAM) if path == "/api/file" else []
            if views:
                if selection is not None or len(views) != 1:
                    raise InvalidSelectionError("give a file view or a source, separately")
                file_view = decode_tree_route(views[0].encode("utf-8"))
                if file_view is None:
                    raise InvalidSelectionError("invalid source-qualified view")
                selection = (file_view.source, None)
            if raw_worktree:
                if selection is not None:
                    raise InvalidSelectionError("this raw address already names the working tree")
                selection = (TreeSource("worktree"), None)
        except InvalidSelectionError as exc:
            await tree_source_error(exc)(scope, receive, send)
            return
        if selection is None:
            await self.app(scope, receive, send)
            return
        started = False

        async def send_response(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            method = scope["method"]
            source, revision = selection
            worktree_watch = path == "/api/events/watch" and source.kind == "worktree"
            if method not in ("GET", "HEAD") and not (
                method == "POST" and (path in _RENDER_READS or worktree_watch)
            ):
                raise InvalidSelectionError("an explicit source is only accepted on reads")
            async with open_tree_source(scope["app"], source, revision=revision) as subject:
                scope[_BOUND_SOURCE] = source
                with source_for_read(subject):
                    if file_view is not None:
                        if method == "HEAD":
                            exists = await _file_view_exists(file_view, subject)
                            response = Response(
                                status_code=200 if exists else 404,
                                headers={"Cache-Control": "no-store"},
                            )
                            # The preview body size is unknown until it is built.
                            del response.headers["Content-Length"]
                            await response(scope, receive, send_response)
                            return
                        scope["query_string"] = _file_query(params, file_view, subject)
                    await self.app(scope, receive, send_response)
        except (SelectionError, ContentReadError) as exc:
            if started:
                raise
            await tree_source_error(exc)(scope, receive, send)
