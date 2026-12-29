"""The ``/api/git/`` route table.

A separate collection from the tree, recent, and file endpoints: it has
its own wire model, its own failure modes, and its own resource bounds,
and keeping it out of :mod:`metabrowser.server` means none of that leaks
into the endpoints that serve files.

Every route is read-only. Four shared rules hold across all of them:

* **``/api/git/repo`` is the gate.** When it reports ``is_repo: false``
  the browser never renders the Git tab, and every other route returns
  the same negative envelope with HTTP 200. "Not a repository" and "git
  is not installed" are ordinary states of the world, not errors, and a
  4xx would put them in the browser's error path.
* **Revisions are validated before they reach an argument vector.**
  :func:`~metabrowser.git.wire.is_full_revision` accepts only full SHA-1
  or SHA-256 object ids, so a caller-supplied value can never be read as
  an option or a revision expression.
* **Numeric parameters are clamped, not rejected.** An out-of-range
  ``limit`` is a client bug that should still render a panel.
* **Git failures become 5xx with a generic body.** Git's error text
  contains absolute local paths, so it is logged and dropped.

The refs, summary, and log routes answer from the repository's refs, which
:func:`~metabrowser.git.ref_state.ref_state` names without running Git. The
refs and summary bodies are kept under that state (:mod:`~metabrowser.git.route_memo`),
a log page is a live session's page (:mod:`~metabrowser.git.history`), and each
carries an entity tag, so a repeat answers from memory or with a 304.
"""

from __future__ import annotations

import asyncio
import logging

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from metabrowser import event_log, server_timing
from metabrowser.content_errors import ContentUnavailableError, content_error_wire
from metabrowser.git.change_size import commit_size
from metabrowser.git.detail import read_commit_detail
from metabrowser.git.history import (
    HISTORY_SESSIONS,
    ExpiredHistorySessionError,
    HistoryStorageError,
    InvalidHistoryCursorError,
    StaleHistorySessionError,
    current_history_scope,
    current_history_sessions,
)
from metabrowser.git.log import read_history_summary, read_refs
from metabrowser.git.message import read_commit_message, render_commit_body
from metabrowser.git.process import GitError, GitLocation, GitTimeoutError, failure_detail
from metabrowser.git.ref_state import ref_state
from metabrowser.git.repo import RepoContext, repo_info
from metabrowser.git.route_memo import (
    GIT_ANSWERS,
    GitAnswerMemo,
    answer_tag,
    keep_answer,
    kept_answer,
)
from metabrowser.git.wire import GitRepoInfo, is_full_revision
from metabrowser.http_caching import etag_headers, immutable_headers, matches_if_none_match
from metabrowser.paths_safe import register_root_callback
from metabrowser.repository_context import is_checkout_root
from metabrowser.settings import GIT_LOG_DEFAULT_LIMIT, GIT_LOG_MAX_LIMIT
from metabrowser.source import (
    UnsupportedSourceCapabilityError,
    as_git_revision_subject,
    get_source_session,
    session_filesystem_root,
)

log = logging.getLogger(__name__)

# Bounded server-side LRU memos for commit detail and commit Markdown responses.
# Kept apart from GIT_ANSWERS so browsing commits never evicts refs/summary entries.
COMMIT_DETAIL_ANSWERS = GitAnswerMemo(max_entries=200)
COMMIT_MARKDOWN_ANSWERS = GitAnswerMemo(max_entries=200)
register_root_callback(COMMIT_DETAIL_ANSWERS.clear)
register_root_callback(COMMIT_MARKDOWN_ANSWERS.clear)


def _memo_headers(key: tuple[str, ...], *, immutable: bool) -> dict[str, str]:
    tag = answer_tag(key)
    return immutable_headers(tag) if immutable else etag_headers(tag)


def _served_from_memo(
    request: Request,
    memo: GitAnswerMemo,
    key: tuple[str, ...] | None,
    *,
    immutable: bool = False,
) -> Response | None:
    if key is None:
        return None
    body = memo.get(key)
    if body is None:
        return None
    headers = _memo_headers(key, immutable=immutable)
    if matches_if_none_match(request, headers["ETag"]):
        return Response(status_code=304, headers=headers)
    return Response(body, media_type="application/json", headers=headers)


def _keep_in_memo(
    request: Request,
    memo: GitAnswerMemo,
    key: tuple[str, ...] | None,
    payload: dict[str, object],
    *,
    immutable: bool = False,
) -> Response:
    if key is None:
        return JSONResponse(payload)
    body = bytes(JSONResponse(payload).body)
    memo.put(key, body)
    headers = _memo_headers(key, immutable=immutable)
    if matches_if_none_match(request, headers["ETag"]):
        return Response(status_code=304, headers=headers)
    return Response(body, media_type="application/json", headers=headers)


async def _warm_refs(location: GitLocation, head_ref: str | None, state: str) -> None:
    key = ("refs", location.identity, head_ref or "", state)
    if GIT_ANSWERS.get(key) is not None:
        return
    refs = await read_refs(location, head_ref=head_ref)
    GIT_ANSWERS.put(key, bytes(JSONResponse({"is_repo": True, "refs": refs}).body))


async def _warm_summary(location: GitLocation, state: str) -> None:
    key = ("summary", location.identity, "default", state)
    if GIT_ANSWERS.get(key) is not None:
        return
    scope = await current_history_scope(location, wants_all=False, state=state)
    commit_count, first_commit_at = await read_history_summary(location, revisions=scope.arguments)
    GIT_ANSWERS.put(
        key,
        bytes(
            JSONResponse(
                {
                    "is_repo": True,
                    "commit_count": commit_count,
                    "first_commit_at": first_commit_at,
                }
            ).body
        ),
    )


async def _warm_textconv(location: GitLocation) -> None:
    from metabrowser.diff.adapters.textconv import textconv_answer

    await textconv_answer(location)


def session_git_location() -> GitLocation:
    """The Git command location for the active repository subject: where every Git route reads.

    The subject is the one choice the Files tab and the Commits tab both show, which the
    ref selector switches (``POST /api/source/pin``). A folder's working tree is read
    from the folder, so its history walks ``HEAD``, its upstream, and the trunk refs. A
    revision, a mirror's pin or one of a checkout's branches, tags, or commits, is read
    at its store target, so its history walks that commit's ancestry and every ``scope=all``
    ref of its Git directory. Its commit views and comparisons are read there too, under
    the store policies, which run no program a checkout's configuration names
    (:attr:`GitLocation.diff_driver_args`). One location for the history, the commit, and
    the files means the Commits tab cannot show another revision than the Files tab.
    """

    pin = as_git_revision_subject(get_source_session().subject)
    if pin is not None:
        return GitLocation.revision(pin.command_target, pin.commit_oid)
    return GitLocation.filesystem(session_filesystem_root())


def _negative_payload(info: GitRepoInfo) -> dict[str, object]:
    """The body every route returns when there is no readable repository."""
    return {"is_repo": False, "reason": info.get("reason", "not_a_repo")}


async def _resolve(location: GitLocation) -> tuple[RepoContext | None, GitRepoInfo]:
    """Resolve the repository, translating discovery failures to a negative.

    Discovery already converts the ordinary failures into a negative
    envelope; this catches the residual ones (a timeout mid-discovery) so
    no route has to repeat the handling.
    """
    try:
        return await repo_info(location)
    except GitError as exc:
        log.warning("git repository resolution failed: %s", failure_detail(exc))
        return None, GitRepoInfo(is_repo=False, root=None, head=None, reason="git_failed")


def _git_failure_response(exc: GitError) -> JSONResponse:
    """Convert a git failure to a response with no local paths in it.

    A timeout is 504 rather than 500 because it is the one failure a
    retry can plausibly fix — a very large repository under load — and
    the browser can present it as such.
    """
    if isinstance(exc, GitTimeoutError):
        return JSONResponse(
            {"error": exc.reader_message, "detail": "git command timed out"}, status_code=504
        )
    if isinstance(exc, ContentUnavailableError):
        # An object the store names and does not hold, as a pinned file's read answers
        # it: the ID is Git's own and names no path.
        oid = getattr(exc, "oid", None)
        return JSONResponse(
            {**content_error_wire(exc), **({"oid": oid} if oid else {})},
            status_code=exc.http_status,
        )
    return JSONResponse(
        {"error": exc.reader_message, "detail": "git command failed"}, status_code=500
    )


async def api_git_repo(_request: Request) -> JSONResponse:
    """``GET /api/git/repo`` — repository presence, root, and HEAD.

    The cheapest endpoint and the one the browser calls first: its
    ``is_repo`` decides whether the Git tab exists at all. TTL-cached in
    :mod:`metabrowser.git.repo`, so polling it is inexpensive.
    """
    _context, info = await _resolve(session_git_location())
    return JSONResponse(dict(info))


async def api_git_refs(request: Request) -> Response:
    """``GET /api/git/refs`` — every branch, remote branch, and tag.

    Kept under the ref state and the checked-out branch, which marks one ref as HEAD.
    """
    location = session_git_location()
    context, info = await _resolve(location)
    if context is None:
        return JSONResponse(_negative_payload(info))

    head_ref = context.head["ref"]
    state = await ref_state(location)
    key = None if state is None else ("refs", location.identity, head_ref or "", state)
    kept = kept_answer(request, key)
    if kept is not None:
        return kept
    try:
        refs = await read_refs(location, head_ref=head_ref)
    except GitError as exc:
        log.warning("git refs failed: %s", failure_detail(exc))
        return _git_failure_response(exc)

    return keep_answer(request, key, {"is_repo": True, "refs": refs})


async def api_git_summary(request: Request) -> Response:
    """``GET /api/git/summary`` — history depth for the panel header.

    Total commits reachable from the requested scope and the committer
    date of the oldest root commit. Loaded lazily by the panel after the
    first page paints — the same pattern as the file tree's tally row —
    so its one graph traversal never blocks history rendering.

    ``scope`` follows ``/api/git/log``, and the count is of the commits that
    scope's log walks: ``all`` counts every ref and HEAD, the default the same
    refs the panel walks. Another worktree's HEAD is not in either.

    Kept under the ref state: the commits the refs reach cannot change while the refs
    do not, and ``shallow`` and ``info/grafts``, which bound the walk, are in the state.
    """
    location = session_git_location()
    context, info = await _resolve(location)
    if context is None:
        return JSONResponse(_negative_payload(info))
    if context.head.get("unborn"):
        return JSONResponse({"is_repo": True, "commit_count": 0, "first_commit_at": None})

    wants_all = request.query_params.get("scope") == "all"
    state = await ref_state(location)
    key = (
        None
        if state is None
        else ("summary", location.identity, "all" if wants_all else "default", state)
    )
    kept = kept_answer(request, key)
    if kept is not None:
        return kept
    try:
        scope = await current_history_scope(location, wants_all=wants_all, state=state)
        commit_count, first_commit_at = await read_history_summary(
            location, revisions=scope.arguments
        )
    except GitError as exc:
        log.warning("git summary failed: %s", failure_detail(exc))
        return _git_failure_response(exc)

    return keep_answer(
        request,
        key,
        {"is_repo": True, "commit_count": commit_count, "first_commit_at": first_commit_at},
    )


async def prepare_initial_history() -> None:
    """Start the default Commits page on a serving process's opening subject."""

    try:
        location = session_git_location()
    except UnsupportedSourceCapabilityError:
        return
    if location.cwd is not None and not await asyncio.to_thread(is_checkout_root, location.cwd):
        return
    with event_log.span("job", "git.history_prepare", announce=True) as span:
        context, _info = await _resolve(location)
        if context is None or context.head.get("unborn"):
            span.set(prepared=False, reason="no_history")
            return
        try:
            # The registry reuses this walk for the same subject, refs, scope, and page size.
            prepared = await current_history_sessions(HISTORY_SESSIONS).prepare_default_page(
                location
            )
        except (GitError, HistoryStorageError) as exc:
            span.note_failure(type(exc).__name__)
        else:
            span.set(prepared=prepared)
            if prepared:
                state = await ref_state(location)
                warm_tasks = [_warm_textconv(location)]
                if state is not None:
                    warm_tasks.append(_warm_refs(location, context.head["ref"], state))
                    warm_tasks.append(_warm_summary(location, state))
                await asyncio.gather(*warm_tasks, return_exceptions=True)


async def api_git_log(request: Request) -> Response:
    """``GET /api/git/log`` — one page of history.

    Query parameters:

    ``limit``
        Commits to return, clamped to ``GIT_LOG_MAX_LIMIT``. A
        non-numeric value falls back to the default rather than failing:
        the panel should render.
    ``cursor``
        Opaque, from a previous page. A malformed cursor is rejected;
        restarting from the first page would make the append-only client
        duplicate rows and corrupt lane continuity.
    ``scope``
        ``all`` walks every ref. The default walks HEAD, its upstream,
        and whichever trunk refs exist, because ``--all`` in a
        many-ref repository shows whichever branch commits most often
        and buries the rest. A revision's default walk is its commit's ancestry,
        not the store's ambient HEAD (:func:`session_git_location`).

    A page's body is a function of its session and page number, which its
    ``page_cursor`` names, so that is its entity tag. A first page asked for
    again under the same ref state is the same session's, and a client that
    holds it is answered 304.
    """
    location = session_git_location()
    context, info = await _resolve(location)
    if context is None:
        return JSONResponse(_negative_payload(info))

    limit = _clamped_limit(request.query_params.get("limit", ""))
    cursor = request.query_params.get("cursor") or None

    # An unborn HEAD is a repository with no commits. `git log` exits
    # non-zero there, which would read as a failure; short-circuit to the
    # empty page that actually describes the state.
    if context.head.get("unborn"):
        return JSONResponse({"is_repo": True, "commits": [], "cursor": None, "has_more": False})

    raw_scope = request.query_params.get("scope")
    wants_all = raw_scope == "all" if raw_scope is not None else None
    try:
        # Mostly waiting on the session's long-lived `git log`, which run_git's phase
        # does not see; the one-shot commands under it are not counted twice.
        with server_timing.phase("git"):
            page = await current_history_sessions(HISTORY_SESSIONS).read_page(
                location,
                wants_all=wants_all,
                limit=limit,
                cursor=cursor,
            )
    except InvalidHistoryCursorError:
        return JSONResponse(
            {"error": "invalid cursor", "code": "history_cursor_invalid"},
            status_code=400,
        )
    except StaleHistorySessionError:
        return JSONResponse(
            {
                "error": "git history changed; refresh required",
                "code": "history_stale",
            },
            status_code=409,
        )
    except ExpiredHistorySessionError:
        return JSONResponse(
            {
                "error": "git history session expired; refresh required",
                "code": "history_expired",
            },
            status_code=410,
        )
    except HistoryStorageError:
        return JSONResponse(
            {
                "error": "git history session storage exhausted",
                "code": "history_storage_exhausted",
            },
            status_code=507,
        )
    except GitError as exc:
        log.warning("git log failed: %s", failure_detail(exc))
        return _git_failure_response(exc)

    page_cursor = page.get("page_cursor")
    if page_cursor is None:
        return JSONResponse(dict(page))
    headers = etag_headers(answer_tag(("log", location.identity, page_cursor)))
    if matches_if_none_match(request, headers["ETag"]):
        return Response(status_code=304, headers=headers)
    return JSONResponse(dict(page), headers=headers)


async def api_git_commit(request: Request) -> Response:
    """``GET /api/git/commit/{revision}`` — one commit's message and files.

    Backs both the hover card and the detail view, so it is called far
    more often than the other routes; the browser caches its responses.

    Kept under the repository's ref state: ``git show --decorate=full``
    includes branch and tag decorations, and shallow/graft boundaries can
    change a commit's stats, so the cached answer moves whenever refs do.
    """
    revision = request.path_params.get("revision", "")
    if not isinstance(revision, str) or not is_full_revision(revision):
        # Deliberately not echoed back into the message: the value is
        # caller-controlled and this response is rendered in the browser.
        # Typed, so the browser can say so of a /commit/ address with a short ID or a ref
        # name rather than that the commit could not be loaded.
        return JSONResponse(
            {
                "error": "revision must be a full 40- or 64-character object id",
                "code": "revision_not_full",
            },
            status_code=400,
        )

    location = session_git_location()
    context, info = await _resolve(location)
    if context is None:
        return JSONResponse(_negative_payload(info))

    state = await ref_state(location)
    key = None if state is None else ("commit", location.identity, state, revision)
    kept = _served_from_memo(request, COMMIT_DETAIL_ANSWERS, key)
    if kept is not None:
        return kept

    try:
        detail = await read_commit_detail(context, revision)
    except GitError as exc:
        log.warning("git commit detail failed for %s: %s", revision, failure_detail(exc))
        return _git_failure_response(exc)

    if detail is None:
        # Typed, so the browser can tell a commit the repository does not have, which a
        # mirror's next fetch may bring, from a request that failed. This route never
        # fetches: a GET starts no network work.
        return JSONResponse(
            {"error": "unknown revision", "code": "commit_not_found"}, status_code=404
        )

    return _keep_in_memo(request, COMMIT_DETAIL_ANSWERS, key, dict(detail))


async def api_git_commit_markdown(request: Request) -> Response:
    """``GET /api/git/commit-markdown/{revision}`` -- a commit message's body as Markdown.

    The commit page asks for it beside ``/api/git/commit/{revision}``, which keeps the
    message as written; :mod:`metabrowser.git.message` says how a body is rendered.

    A full commit OID's message is immutable in Git, so successful renders are kept in a
    bounded LRU keyed by repository identity and revision and answered with a build-scoped
    ETag and ``private, max-age=31536000, immutable``.
    """
    revision = request.path_params.get("revision", "")
    if not isinstance(revision, str) or not is_full_revision(revision):
        # Not echoed back, as the commit route does not echo it.
        return JSONResponse(
            {
                "error": "revision must be a full 40- or 64-character object id",
                "code": "revision_not_full",
            },
            status_code=400,
        )

    location = session_git_location()
    context, info = await _resolve(location)
    if context is None:
        return JSONResponse(_negative_payload(info))

    repo_key = str(location.target.git_dir) if location.target is not None else location.identity
    key = ("commit-markdown", repo_key, revision)
    kept = _served_from_memo(request, COMMIT_MARKDOWN_ANSWERS, key, immutable=True)
    if kept is not None:
        return kept

    try:
        message = await read_commit_message(context.command_location(), revision)
    except GitError as exc:
        log.warning("git commit message failed for %s: %s", revision, failure_detail(exc))
        return _git_failure_response(exc)
    if message is None:
        return JSONResponse(
            {"error": "unknown revision", "code": "commit_not_found"}, status_code=404
        )
    status, payload = await render_commit_body(message, revision)
    if status != 200:
        return JSONResponse(payload, status_code=status)
    return _keep_in_memo(request, COMMIT_MARKDOWN_ANSWERS, key, payload, immutable=True)


async def api_git_commit_size(request: Request) -> JSONResponse:
    """``GET /api/git/commit-size/{revision}`` -- a commit's size as Git pushes it.

    Apart from ``/api/git/commit/{revision}``, which a hover card asks for on every row,
    because the first measure of a large commit takes a pack's time
    (:mod:`metabrowser.git.change_size`). Once measured it is kept, so a commit is
    measured once; a size that cannot be known answers ``unknown`` with its reason, at
    200, as an ordinary state of the repository.
    """
    revision = request.path_params.get("revision", "")
    if not isinstance(revision, str) or not is_full_revision(revision):
        # Not echoed back, as the commit route does not echo it.
        return JSONResponse(
            {
                "error": "revision must be a full 40- or 64-character object id",
                "code": "revision_not_full",
            },
            status_code=400,
        )

    location = session_git_location()
    context, info = await _resolve(location)
    if context is None:
        return JSONResponse(_negative_payload(info))

    try:
        size = await commit_size(context.command_location(), revision)
    except GitError as exc:
        log.warning("git commit size failed for %s: %s", revision, failure_detail(exc))
        return _git_failure_response(exc)
    if size is None:
        return JSONResponse(
            {"error": "unknown revision", "code": "commit_not_found"}, status_code=404
        )
    return JSONResponse({"is_repo": True, "size": dict(size)})


def _clamped_limit(raw: str) -> int:
    """Parse and clamp a ``limit`` query parameter."""
    try:
        limit = int(raw)
    except ValueError:
        return GIT_LOG_DEFAULT_LIMIT
    return max(1, min(limit, GIT_LOG_MAX_LIMIT))


# Composed into ``metabrowser.server.ROUTES``. Kept as a list here so the
# collection stays legible as a unit and can be mounted or omitted
# wholesale.
GIT_ROUTES: list[Route] = [
    Route("/api/git/repo", api_git_repo),
    Route("/api/git/refs", api_git_refs),
    Route("/api/git/summary", api_git_summary),
    Route("/api/git/log", api_git_log),
    Route("/api/git/commit/{revision}", api_git_commit),
    Route("/api/git/commit-markdown/{revision}", api_git_commit_markdown),
    Route("/api/git/commit-size/{revision}", api_git_commit_size),
]


__all__ = [
    "COMMIT_DETAIL_ANSWERS",
    "COMMIT_MARKDOWN_ANSWERS",
    "GIT_ROUTES",
    "api_git_commit",
    "api_git_commit_markdown",
    "api_git_commit_size",
    "api_git_log",
    "api_git_refs",
    "api_git_repo",
    "session_git_location",
]
