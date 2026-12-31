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
import hashlib
import logging
import os
import stat
import time
from pathlib import Path
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from metabrowser import event_log, kpress_adapter, server_timing
from metabrowser.content_errors import ContentUnavailableError, content_error_wire
from metabrowser.diff.adapters import textconv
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
from metabrowser.git.pulse import (
    MAX_CONTRIBUTOR_DETAIL_IDS,
    MAX_CONTRIBUTOR_QUERY_LEN,
    ContributorSort,
    ContributorWindow,
    InvalidContributorsCursorError,
    PulseChurnReason,
    PulseCommitBarsReason,
    PulseProgressState,
    PulseScope,
    PulseWindow,
    StaleContributorsCursorError,
    build_unborn_contributors,
    build_unborn_pulse,
    build_unborn_pulse_commits,
    current_pulse_service,
    is_local_contributor_id,
    parse_contributors_cursor,
    short_ref_name,
)
from metabrowser.git.ref_state import owned_ref_state, ref_state
from metabrowser.git.repo import RepoContext, repo_info, repo_info_for_refs
from metabrowser.git.route_memo import (
    GIT_ANSWERS,
    GitAnswerMemo,
    answer_tag,
    keep_answer,
    kept_answer,
)
from metabrowser.git.wire import GitRepoInfo, is_full_revision
from metabrowser.http_caching import etag_headers, matches_if_none_match
from metabrowser.paths_safe import register_root_callback
from metabrowser.repository_context import is_checkout_root
from metabrowser.settings import (
    CONTRIBUTOR_RECENT_COMMITS_DEFAULT_LIMIT,
    CONTRIBUTOR_RECENT_COMMITS_MAX_LIMIT,
    GIT_LOG_DEFAULT_LIMIT,
    GIT_LOG_MAX_LIMIT,
    PULSE_CONTRIBUTORS_DEFAULT_LIMIT,
    PULSE_CONTRIBUTORS_MAX_LIMIT,
)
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


def _memo_headers(key: tuple[str, ...], *, private: bool = False) -> dict[str, str]:
    tag = answer_tag(key)
    if private:
        return {"ETag": tag, "Cache-Control": "private, no-cache"}
    return etag_headers(tag)


def _served_from_memo(
    request: Request,
    memo: GitAnswerMemo,
    key: tuple[str, ...] | None,
    *,
    private: bool = False,
) -> Response | None:
    if key is None:
        return None
    body = memo.get(key)
    if body is None:
        return None
    headers = _memo_headers(key, private=private)
    if matches_if_none_match(request, headers["ETag"]):
        return Response(status_code=304, headers=headers)
    return Response(body, media_type="application/json", headers=headers)


def _keep_in_memo(
    request: Request,
    memo: GitAnswerMemo,
    key: tuple[str, ...] | None,
    payload: dict[str, object],
    *,
    private: bool = False,
) -> Response:
    if key is None:
        return JSONResponse(payload)
    body = bytes(JSONResponse(payload).body)
    memo.put(key, body)
    headers = _memo_headers(key, private=private)
    if matches_if_none_match(request, headers["ETag"]):
        return Response(status_code=304, headers=headers)
    return Response(body, media_type="application/json", headers=headers)


_MAX_REPLACE_REFS_FOR_MEMO = 64


def _local_replace_refs_token(location: GitLocation) -> str | None:
    """Stat fingerprint of ``refs/replace`` and ``packed-refs`` on a local folder.

    Returns ``""`` for store targets, a short digest for local folders whose
    replace-ref state can be boundedly statted, or ``None`` (uncacheable) when
    ``refs/replace`` cannot be resolved or exceeds ``_MAX_REPLACE_REFS_FOR_MEMO``.
    """
    if location.target is not None:
        return ""
    dirs = textconv.git_dirs_for(location)
    if dirs is None:
        return None
    common, _worktree = dirs
    replace_dir = common / "refs" / "replace"
    paths: list[Path] = [common / "packed-refs", replace_dir]
    if replace_dir.exists():
        if not replace_dir.is_dir():
            return None
        try:
            children = sorted(replace_dir.iterdir())
        except OSError:
            return None
        if len(children) > _MAX_REPLACE_REFS_FOR_MEMO:
            return None
        for child in children:
            try:
                st = os.stat(child)
            except OSError:
                return None
            if not stat.S_ISREG(st.st_mode):
                return None
            paths.append(child)
    digest = hashlib.blake2b(digest_size=8)
    for path in paths:
        digest.update(os.fsencode(path))
        try:
            st = os.stat(path)
        except (FileNotFoundError, NotADirectoryError):
            digest.update(b"=!\0")
        except OSError:
            return None
        else:
            digest.update(
                f"={st.st_mode}:{st.st_mtime_ns}:{st.st_ctime_ns}:{st.st_size}:{st.st_ino}\0".encode()
            )
    return digest.hexdigest()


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


_MAX_PULSE_NOW_EPOCH = 253_402_300_799


def _parse_bool_param(request: Request, name: str, *, default: bool = False) -> bool | JSONResponse:
    raw = request.query_params.get(name)
    if raw is None or raw == "":
        return default
    lowered = raw.strip().lower()
    if lowered in ("1", "true"):
        return True
    if lowered in ("0", "false"):
        return False
    return JSONResponse(
        {"error": f"{name} must be 0 or 1", "code": "invalid_param", "param": name},
        status_code=400,
    )


def _parse_scope_param(request: Request) -> PulseScope | JSONResponse:
    raw_scope = request.query_params.get("scope")
    if not raw_scope:
        return PulseScope.default
    try:
        return PulseScope(raw_scope)
    except ValueError:
        allowed = ", ".join(member.value for member in PulseScope)
        return JSONResponse(
            {
                "error": f"scope must be one of: {allowed}",
                "code": "invalid_param",
                "param": "scope",
            },
            status_code=400,
        )


def _parse_now_param(request: Request) -> int | None | JSONResponse:
    raw_now = request.query_params.get("now")
    if raw_now is None or raw_now == "":
        return None
    try:
        parsed_now = int(raw_now)
    except ValueError:
        return JSONResponse(
            {
                "error": "now must be an integer Unix timestamp in seconds",
                "code": "invalid_param",
                "param": "now",
            },
            status_code=400,
        )
    if parsed_now < 0 or parsed_now > _MAX_PULSE_NOW_EPOCH:
        return JSONResponse(
            {
                "error": "now is outside the supported UTC timestamp range",
                "code": "invalid_param",
                "param": "now",
            },
            status_code=400,
        )
    return parsed_now


def _parse_pulse_params(
    request: Request,
) -> tuple[PulseWindow, PulseScope, bool, bool, int | None] | JSONResponse:
    raw_window = request.query_params.get("window")
    if not raw_window:
        window = PulseWindow.all
    else:
        try:
            window = PulseWindow(raw_window)
        except ValueError:
            allowed = ", ".join(member.value for member in PulseWindow)
            return JSONResponse(
                {
                    "error": f"window must be one of: {allowed}",
                    "code": "invalid_param",
                    "param": "window",
                },
                status_code=400,
            )

    scope = _parse_scope_param(request)
    if isinstance(scope, JSONResponse):
        return scope

    include_churn = _parse_bool_param(request, "include_churn", default=False)
    if isinstance(include_churn, JSONResponse):
        return include_churn

    sync = _parse_bool_param(request, "sync", default=False)
    if isinstance(sync, JSONResponse):
        return sync

    explicit_now = _parse_now_param(request)
    if isinstance(explicit_now, JSONResponse):
        return explicit_now

    return window, scope, include_churn, sync, explicit_now


def _parse_pulse_commits_params(
    request: Request,
) -> tuple[PulseWindow, PulseScope, bool, int | None] | JSONResponse:
    raw_window = request.query_params.get("window")
    if not raw_window:
        window = PulseWindow.all
    else:
        try:
            window = PulseWindow(raw_window)
        except ValueError:
            allowed = ", ".join(member.value for member in PulseWindow)
            return JSONResponse(
                {
                    "error": f"window must be one of: {allowed}",
                    "code": "invalid_param",
                    "param": "window",
                },
                status_code=400,
            )

    scope = _parse_scope_param(request)
    if isinstance(scope, JSONResponse):
        return scope

    sync = _parse_bool_param(request, "sync", default=False)
    if isinstance(sync, JSONResponse):
        return sync

    explicit_now = _parse_now_param(request)
    if isinstance(explicit_now, JSONResponse):
        return explicit_now

    return window, scope, sync, explicit_now


def _parse_contributors_params(
    request: Request,
) -> (
    tuple[
        ContributorWindow,
        PulseScope,
        ContributorSort,
        str,
        bool,
        bool,
        str | None,
        int,
        bool,
        int | None,
    ]
    | JSONResponse
):
    raw_window = request.query_params.get("window")
    if not raw_window:
        window = ContributorWindow.all
    else:
        try:
            window = ContributorWindow(raw_window)
        except ValueError:
            allowed = ", ".join(member.value for member in ContributorWindow)
            return JSONResponse(
                {
                    "error": f"window must be one of: {allowed}",
                    "code": "invalid_param",
                    "param": "window",
                },
                status_code=400,
            )

    scope = _parse_scope_param(request)
    if isinstance(scope, JSONResponse):
        return scope

    raw_sort = request.query_params.get("sort")
    if not raw_sort:
        sort = ContributorSort.commits
    else:
        try:
            sort = ContributorSort(raw_sort)
        except ValueError:
            allowed = ", ".join(member.value for member in ContributorSort)
            return JSONResponse(
                {
                    "error": f"sort must be one of: {allowed}",
                    "code": "invalid_param",
                    "param": "sort",
                },
                status_code=400,
            )

    q = (request.query_params.get("q") or "").strip()
    if len(q) > MAX_CONTRIBUTOR_QUERY_LEN:
        return JSONResponse(
            {
                "error": f"q must be at most {MAX_CONTRIBUTOR_QUERY_LEN} characters",
                "code": "invalid_param",
                "param": "q",
            },
            status_code=400,
        )

    include_bots = _parse_bool_param(request, "include_bots", default=True)
    if isinstance(include_bots, JSONResponse):
        return include_bots

    include_coauthors = _parse_bool_param(request, "include_coauthors", default=False)
    if isinstance(include_coauthors, JSONResponse):
        return include_coauthors

    raw_after = request.query_params.get("after")
    after: str | None = None
    if raw_after is not None and raw_after != "":
        try:
            parse_contributors_cursor(raw_after)
        except InvalidContributorsCursorError:
            return JSONResponse(
                {"error": "invalid cursor", "code": "invalid_param", "param": "after"},
                status_code=400,
            )
        after = raw_after

    limit = _clamped_int_param(
        request.query_params.get("limit", ""),
        default=PULSE_CONTRIBUTORS_DEFAULT_LIMIT,
        maximum=PULSE_CONTRIBUTORS_MAX_LIMIT,
    )

    sync = _parse_bool_param(request, "sync", default=False)
    if isinstance(sync, JSONResponse):
        return sync

    explicit_now = _parse_now_param(request)
    if isinstance(explicit_now, JSONResponse):
        return explicit_now

    return window, scope, sort, q, include_bots, include_coauthors, after, limit, sync, explicit_now


def _parse_contributor_detail_params(
    request: Request,
) -> tuple[tuple[str, ...], PulseScope, int, bool, bool] | JSONResponse:
    raw_values = request.query_params.getlist("id")
    tokens: list[str] = []
    for raw_value in raw_values:
        if not raw_value:
            return JSONResponse(
                {
                    "error": f"id must be 1 to {MAX_CONTRIBUTOR_DETAIL_IDS} local contributor IDs",
                    "code": "invalid_param",
                    "param": "id",
                },
                status_code=400,
            )
        for segment in raw_value.split(","):
            item = segment.strip()
            if not item or not is_local_contributor_id(item):
                return JSONResponse(
                    {
                        "error": (
                            f"id must be 1 to {MAX_CONTRIBUTOR_DETAIL_IDS} local contributor IDs"
                        ),
                        "code": "invalid_param",
                        "param": "id",
                    },
                    status_code=400,
                )
            tokens.append(item)
            if len(tokens) > MAX_CONTRIBUTOR_DETAIL_IDS:
                return JSONResponse(
                    {
                        "error": f"at most {MAX_CONTRIBUTOR_DETAIL_IDS} contributor IDs are allowed",
                        "code": "invalid_param",
                        "param": "id",
                    },
                    status_code=400,
                )
    if not tokens:
        return JSONResponse(
            {
                "error": f"id must be 1 to {MAX_CONTRIBUTOR_DETAIL_IDS} local contributor IDs",
                "code": "invalid_param",
                "param": "id",
            },
            status_code=400,
        )

    scope = _parse_scope_param(request)
    if isinstance(scope, JSONResponse):
        return scope

    commits_limit = _clamped_int_param(
        request.query_params.get("commits_limit", ""),
        default=CONTRIBUTOR_RECENT_COMMITS_DEFAULT_LIMIT,
        maximum=CONTRIBUTOR_RECENT_COMMITS_MAX_LIMIT,
    )

    include_identities = _parse_bool_param(request, "include_identities", default=False)
    if isinstance(include_identities, JSONResponse):
        return include_identities

    sync = _parse_bool_param(request, "sync", default=False)
    if isinstance(sync, JSONResponse):
        return sync

    return tuple(sorted(set(tokens))), scope, commits_limit, include_identities, sync


async def _resolve_pulse_context(
    location: GitLocation,
) -> tuple[RepoContext, str | None, str | None] | JSONResponse:
    """Resolve repository context, ref_state token (single walk), and served_ref name."""
    context, info = await _resolve(location)
    if context is None:
        return JSONResponse(_negative_payload(info))

    if location.pinned_revision is None:
        # One ref-tree walk validates owned-repo identity (avoiding the 5 s repo_info TTL
        # once refs move) and keys route_memo, falling back to ref_state only when unowned.
        owned = await owned_ref_state(location)
        state = owned if owned is not None else await ref_state(location)
        try:
            context, info = await repo_info_for_refs(location, owned)
        except GitError as exc:
            log.warning("git repository resolution failed: %s", failure_detail(exc))
            return _git_failure_response(exc)
        if context is None:
            return JSONResponse(_negative_payload(info))
    else:
        state = await ref_state(location)

    pin = as_git_revision_subject(get_source_session().subject)
    served_ref = short_ref_name(pin.ref) if pin is not None else short_ref_name(context.head["ref"])
    return context, state, served_ref


async def _use_unborn_shortcut(
    location: GitLocation, context: RepoContext, scope: PulseScope, state: str | None
) -> bool:
    """Return True when HEAD is unborn and no reachable refs exist for *scope*."""
    if not context.head.get("unborn"):
        return False
    if scope is PulseScope.all:
        all_scope = await current_history_scope(location, wants_all=True, state=state)
        if all_scope.arguments:
            return False
    return True


async def api_git_pulse(request: Request) -> Response:
    """``GET /api/git/pulse`` — repository commit totals, cadence, branches, contributors, churn.

    Runs history aggregation in :class:`~metabrowser.git.pulse.PulseIndexService` off the
    request path by default (``sync=0``), returning honest ``indexing`` progress until
    ready, and supports ``sync=1`` for ``metab --api``, tests, and goldens. Settled
    ``ready`` answers are memoized under :func:`~metabrowser.git.ref_state.ref_state`
    through :mod:`~metabrowser.git.route_memo`.
    """
    parsed = _parse_pulse_params(request)
    if isinstance(parsed, JSONResponse):
        return parsed
    window, scope, include_churn, sync, explicit_now = parsed

    location = session_git_location()
    resolved = await _resolve_pulse_context(location)
    if isinstance(resolved, JSONResponse):
        return resolved
    context, state, served_ref = resolved

    try:
        is_unborn = await _use_unborn_shortcut(location, context, scope, state)
    except GitError as exc:
        log.warning("git pulse unborn scope resolution failed: %s", failure_detail(exc))
        return _git_failure_response(exc)
    if is_unborn:
        try:
            unborn = await build_unborn_pulse(
                location,
                scope=scope,
                window=window,
                include_churn=include_churn,
                served_ref=served_ref,
                state=state,
            )
        except GitError as exc:
            log.warning("git pulse unborn failed: %s", failure_detail(exc))
            return _git_failure_response(exc)
        return JSONResponse(unborn.model_dump(mode="json"))

    if explicit_now is not None:
        now_s = explicit_now
    elif window is PulseWindow.all:
        now_s = int(time.time())
    else:
        # Ceiling-quantize relative windows to the end of the current minute so ETag
        # identity and body match while commits made earlier in the same minute stay included.
        now_s = min(_MAX_PULSE_NOW_EPOCH, ((int(time.time()) // 60) + 1) * 60)

    if state is None:
        key: tuple[str, ...] | None = None
    else:
        if window is PulseWindow.all:
            clock_key = "all"
        elif explicit_now is not None:
            clock_key = f"now:{now_s}"
        else:
            clock_key = f"min:{now_s // 60}"
        key = (
            "pulse",
            location.identity,
            scope.value,
            window.value,
            "1" if include_churn else "0",
            served_ref or "",
            clock_key,
            state,
        )

    kept = kept_answer(request, key)
    if kept is not None:
        return kept

    try:
        payload = await current_pulse_service().get_pulse(
            location=location,
            context=context,
            scope=scope,
            window=window,
            include_churn=include_churn,
            sync=sync,
            now=now_s,
            state=state,
            served_ref=served_ref,
        )
    except GitError as exc:
        log.warning("git pulse failed: %s", failure_detail(exc))
        return _git_failure_response(exc)

    body = payload.model_dump(mode="json")
    transient_churn_failure = payload.churn.reason in (
        PulseChurnReason.too_costly,
        PulseChurnReason.git_failed,
    )
    if (
        payload.progress.state is PulseProgressState.ready
        and not transient_churn_failure
        and key is not None
        and await ref_state(location) == state
    ):
        return keep_answer(request, key, body)
    return JSONResponse(body)


async def api_git_pulse_commits(request: Request) -> Response:
    """``GET /api/git/pulse/commits`` — measurement-gated per-commit ``--numstat`` bars.

    Shares :class:`~metabrowser.git.pulse.PulseIndexService` with ``/api/git/pulse``.
    When the requested window exceeds ``PULSE_COMMIT_BARS_MAX_COMMITS`` or is truncated
    by a shallow boundary, returns ``available: false`` with an explicit ``reason`` and
    zero ``--numstat`` subprocess spawns. Settled answers (other than transient failures)
    are memoized under :func:`~metabrowser.git.ref_state.ref_state` via
    :mod:`~metabrowser.git.route_memo`.
    """
    parsed = _parse_pulse_commits_params(request)
    if isinstance(parsed, JSONResponse):
        return parsed
    window, scope, sync, explicit_now = parsed

    location = session_git_location()
    resolved = await _resolve_pulse_context(location)
    if isinstance(resolved, JSONResponse):
        return resolved
    context, state, served_ref = resolved

    try:
        is_unborn = await _use_unborn_shortcut(location, context, scope, state)
    except GitError as exc:
        log.warning("git pulse commits unborn scope resolution failed: %s", failure_detail(exc))
        return _git_failure_response(exc)
    if is_unborn:
        try:
            unborn = await build_unborn_pulse_commits(
                location,
                scope=scope,
                window=window,
                served_ref=served_ref,
                state=state,
            )
        except GitError as exc:
            log.warning("git pulse commits unborn failed: %s", failure_detail(exc))
            return _git_failure_response(exc)
        return JSONResponse(unborn.model_dump(mode="json"))

    if explicit_now is not None:
        now_s = explicit_now
    elif window is PulseWindow.all:
        now_s = int(time.time())
    else:
        now_s = min(_MAX_PULSE_NOW_EPOCH, ((int(time.time()) // 60) + 1) * 60)

    if state is None:
        key: tuple[str, ...] | None = None
    else:
        if window is PulseWindow.all:
            clock_key = "all"
        elif explicit_now is not None:
            clock_key = f"now:{now_s}"
        else:
            clock_key = f"min:{now_s // 60}"
        key = (
            "pulse_commits",
            location.identity,
            scope.value,
            window.value,
            served_ref or "",
            clock_key,
            state,
        )

    kept = kept_answer(request, key)
    if kept is not None:
        return kept

    try:
        payload = await current_pulse_service().get_pulse_commits(
            location=location,
            context=context,
            scope=scope,
            window=window,
            sync=sync,
            now=now_s,
            state=state,
            served_ref=served_ref,
        )
    except GitError as exc:
        log.warning("git pulse commits failed: %s", failure_detail(exc))
        return _git_failure_response(exc)

    body = payload.model_dump(mode="json")
    transient_failure = payload.reason in (
        PulseCommitBarsReason.too_costly,
        PulseCommitBarsReason.git_failed,
    )
    if (
        payload.progress.state is PulseProgressState.ready
        and not transient_failure
        and key is not None
        and await ref_state(location) == state
    ):
        return keep_answer(request, key, body)
    return JSONResponse(body)


async def api_git_contributors(request: Request) -> Response:
    """``GET /api/git/contributors`` — paginated, searchable local-Git contributor directory.

    Shares :class:`~metabrowser.git.pulse.PulseIndexService` and the exact window bucket grid
    with ``/api/git/pulse``. Returns a canonical collection envelope with per-row shared-axis
    sparklines and zero raw author emails.
    """
    parsed = _parse_contributors_params(request)
    if isinstance(parsed, JSONResponse):
        return parsed
    (
        window,
        scope,
        sort,
        q,
        include_bots,
        include_coauthors,
        after,
        limit,
        sync,
        explicit_now,
    ) = parsed

    location = session_git_location()
    resolved = await _resolve_pulse_context(location)
    if isinstance(resolved, JSONResponse):
        return resolved
    context, state, served_ref = resolved

    try:
        is_unborn = await _use_unborn_shortcut(location, context, scope, state)
    except GitError as exc:
        log.warning("git contributors unborn scope resolution failed: %s", failure_detail(exc))
        return _git_failure_response(exc)
    if is_unborn:
        try:
            unborn = await build_unborn_contributors(
                location,
                scope=scope,
                window=window,
                after=after,
                served_ref=served_ref,
                state=state,
            )
        except StaleContributorsCursorError:
            return JSONResponse(
                {
                    "error": "contributor index changed; refresh required",
                    "code": "contributors_stale",
                },
                status_code=409,
            )
        except GitError as exc:
            log.warning("git contributors unborn failed: %s", failure_detail(exc))
            return _git_failure_response(exc)
        return JSONResponse(unborn.model_dump(mode="json"))

    if explicit_now is not None:
        now_s = explicit_now
        clock_key = f"now:{now_s}"
    else:
        # Ceiling-quantize to the end of the current minute so ETag identity and body
        # (including contributors_active_30d) match across every window.
        now_s = min(_MAX_PULSE_NOW_EPOCH, ((int(time.time()) // 60) + 1) * 60)
        clock_key = f"min:{now_s // 60}"

    key: tuple[str, ...] | None = (
        None
        if state is None
        else (
            "contributors",
            location.identity,
            scope.value,
            window.value,
            sort.value,
            q,
            "1" if include_bots else "0",
            "1" if include_coauthors else "0",
            after or "",
            str(limit),
            served_ref or "",
            clock_key,
            state,
        )
    )

    kept = kept_answer(request, key)
    if kept is not None:
        return kept

    try:
        payload = await current_pulse_service().get_contributors(
            location=location,
            context=context,
            scope=scope,
            window=window,
            sort=sort,
            q=q,
            include_bots=include_bots,
            include_coauthors=include_coauthors,
            after=after,
            limit=limit,
            sync=sync,
            now=now_s,
            state=state,
            served_ref=served_ref,
        )
    except StaleContributorsCursorError:
        return JSONResponse(
            {
                "error": "contributor index changed; refresh required",
                "code": "contributors_stale",
            },
            status_code=409,
        )
    except GitError as exc:
        log.warning("git contributors failed: %s", failure_detail(exc))
        return _git_failure_response(exc)

    body = payload.model_dump(mode="json")
    if (
        payload.progress.state is PulseProgressState.ready
        and key is not None
        and await ref_state(location) == state
    ):
        return keep_answer(request, key, body)
    return JSONResponse(body)


async def api_git_contributor(request: Request) -> Response:
    """``GET /api/git/contributor`` — one (or multi-ID merged) contributor profile detail.

    Returns recent commits and bounded top touched top-level directories for 1..16 local
    ``git:<12-hex>`` IDs, disclosing raw Git author emails only when ``include_identities=1``.
    Unknown contributor IDs short-circuit to HTTP 404 ``contributor_not_found`` with zero
    Git spawns.
    """
    parsed = _parse_contributor_detail_params(request)
    if isinstance(parsed, JSONResponse):
        return parsed
    canonical_ids, scope, commits_limit, include_identities, sync = parsed

    location = session_git_location()
    resolved = await _resolve_pulse_context(location)
    if isinstance(resolved, JSONResponse):
        return resolved
    context, state, served_ref = resolved

    try:
        is_unborn = await _use_unborn_shortcut(location, context, scope, state)
    except GitError as exc:
        log.warning("git contributor unborn scope resolution failed: %s", failure_detail(exc))
        return _git_failure_response(exc)
    if is_unborn:
        return JSONResponse(
            {"error": "unknown contributor", "code": "contributor_not_found"},
            status_code=404,
        )

    service = current_pulse_service()

    def _memo_key(other_gen: str) -> tuple[str, ...] | None:
        if state is None:
            return None
        return (
            "contributor",
            location.identity,
            scope.value,
            ",".join(canonical_ids),
            str(commits_limit),
            "1" if include_identities else "0",
            served_ref or "",
            other_gen,
            state,
        )

    probe_other_gen = service.cross_scope_generation(location.identity, scope, state)
    kept = kept_answer(request, _memo_key(probe_other_gen))
    if kept is not None:
        return kept

    try:
        result = await service.get_contributor_detail(
            location=location,
            context=context,
            contributor_ids=canonical_ids,
            scope=scope,
            commits_limit=commits_limit,
            include_identities=include_identities,
            sync=sync,
            state=state,
            served_ref=served_ref,
        )
    except GitError as exc:
        log.warning("git contributor detail failed: %s", failure_detail(exc))
        return _git_failure_response(exc)

    if result is None:
        return JSONResponse(
            {"error": "unknown contributor", "code": "contributor_not_found"},
            status_code=404,
        )

    payload, used_other_gen = result
    body = payload.model_dump(mode="json")
    transient_areas_failure = payload.areas_unavailable_reason in ("too_costly", "git_failed")
    final_key = _memo_key(used_other_gen)
    if (
        payload.progress.state is PulseProgressState.ready
        and not transient_areas_failure
        and final_key is not None
        and await ref_state(location) == state
    ):
        return keep_answer(request, final_key, body)
    return JSONResponse(body)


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
                fast_tasks = [_warm_textconv(location)]
                if state is not None:
                    fast_tasks.append(_warm_refs(location, context.head["ref"], state))
                await asyncio.gather(*fast_tasks, return_exceptions=True)
                # Run full-graph summary warming after fast refs/textconv warming so it
                # does not compete for disk I/O and Git subprocess slots on startup.
                if state is not None:
                    await asyncio.gather(_warm_summary(location, state), return_exceptions=True)


async def prepare_initial_pulse(app: Any = None) -> None:
    """Pre-warm repository Pulse index, 30d churn, refs, and #1 contributor on server startup.

    Strictly gated on checkout roots (or pinned mirrors), mirroring
    :func:`prepare_initial_history`: plain folders, subdirectories of checkouts, and
    one-shot CLI invocations never run this task or touch any repository cache.
    """

    try:
        location = session_git_location()
    except UnsupportedSourceCapabilityError:
        return
    if location.cwd is not None and not await asyncio.to_thread(is_checkout_root, location.cwd):
        return

    with event_log.span("job", "git.pulse_prepare", announce=True) as span:
        resolved = await _resolve_pulse_context(location)
        if isinstance(resolved, JSONResponse):
            span.set(prepared=False, reason="not_repo")
            return
        context, state, served_ref = resolved
        if state is None or context.head.get("unborn"):
            span.set(prepared=False, reason="no_history")
            return
        try:
            if await _use_unborn_shortcut(location, context, PulseScope.default, state):
                span.set(prepared=False, reason="unborn")
                return
        except GitError as exc:
            span.note_failure(type(exc).__name__)
            return

        service = current_pulse_service()

        # Step 1: Warm default-scope all-time Pulse index + Overview route memo.
        try:
            now_all = int(time.time())
            all_payload = await service.get_pulse(
                location=location,
                context=context,
                scope=PulseScope.default,
                window=PulseWindow.all,
                include_churn=False,
                sync=True,
                now=now_all,
                state=state,
                served_ref=served_ref,
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.debug("startup pulse index warm failed: %s", type(exc).__name__)
            span.note_failure(type(exc).__name__)
            return

        if all_payload.progress.state is not PulseProgressState.ready:
            span.set(prepared=False, reason="index_not_ready")
            return

        if await ref_state(location) == state:
            all_key = (
                "pulse",
                location.identity,
                PulseScope.default.value,
                PulseWindow.all.value,
                "0",
                served_ref or "",
                "all",
                state,
            )
            GIT_ANSWERS.put(all_key, bytes(JSONResponse(all_payload.model_dump(mode="json")).body))

        # Step 2: Pre-warm 30d net churn into PulseIndexService._churn_cache + route memo.
        churn_warmed = False
        try:
            now_30d = min(_MAX_PULSE_NOW_EPOCH, ((int(time.time()) // 60) + 1) * 60)
            churn_payload = await service.get_pulse(
                location=location,
                context=context,
                scope=PulseScope.default,
                window=PulseWindow.d30,
                include_churn=True,
                sync=True,
                now=now_30d,
                state=state,
                served_ref=served_ref,
            )
            transient_churn = churn_payload.churn.reason in (
                PulseChurnReason.too_costly,
                PulseChurnReason.git_failed,
            )
            if (
                churn_payload.progress.state is PulseProgressState.ready
                and not transient_churn
                and await ref_state(location) == state
            ):
                churn_key = (
                    "pulse",
                    location.identity,
                    PulseScope.default.value,
                    PulseWindow.d30.value,
                    "1",
                    served_ref or "",
                    f"min:{now_30d // 60}",
                    state,
                )
                GIT_ANSWERS.put(
                    churn_key,
                    bytes(JSONResponse(churn_payload.model_dump(mode="json")).body),
                )
                churn_warmed = True
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.debug("startup 30d churn warm failed: %s", type(exc).__name__)

        # Step 3a: Warm /api/source/refs (branch and tag memos) when serving an app.
        refs_warmed = 0
        if app is not None:
            try:
                from metabrowser.source_routes import warm_source_refs

                refs_warmed = await warm_source_refs(app, ("branch", "tag"))
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.debug("startup source refs warm failed: %s", type(exc).__name__)

        # Step 3b: Warm the #1 contributor's detail memo (recent commits + top areas).
        contributor_warmed = False
        if all_payload.top_contributors:
            top_id = all_payload.top_contributors[0].id
            try:
                detail_result = await service.get_contributor_detail(
                    location=location,
                    context=context,
                    contributor_ids=(top_id,),
                    scope=PulseScope.default,
                    commits_limit=CONTRIBUTOR_RECENT_COMMITS_DEFAULT_LIMIT,
                    include_identities=False,
                    sync=True,
                    state=state,
                    served_ref=served_ref,
                )
                if detail_result is not None:
                    detail_payload, used_other_gen = detail_result
                    transient_areas = detail_payload.areas_unavailable_reason in (
                        "too_costly",
                        "git_failed",
                    )
                    if (
                        detail_payload.progress.state is PulseProgressState.ready
                        and not transient_areas
                        and await ref_state(location) == state
                    ):
                        detail_key = (
                            "contributor",
                            location.identity,
                            PulseScope.default.value,
                            top_id,
                            str(CONTRIBUTOR_RECENT_COMMITS_DEFAULT_LIMIT),
                            "0",
                            served_ref or "",
                            used_other_gen,
                            state,
                        )
                        GIT_ANSWERS.put(
                            detail_key,
                            bytes(JSONResponse(detail_payload.model_dump(mode="json")).body),
                        )
                        contributor_warmed = True
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.debug("startup top contributor warm failed: %s", type(exc).__name__)

        span.set(
            prepared=True,
            churn_warmed=churn_warmed,
            refs_warmed=refs_warmed,
            contributor_warmed=contributor_warmed,
        )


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

    A full commit OID's message is immutable in Git (modulo local ``refs/replace``), so
    successful renders are kept in a bounded LRU keyed by repository identity, revision,
    KPress asset prefix, and local replace-ref state, and answered with a build-scoped
    ETag and ``Cache-Control: private, no-cache`` so upgrades and root switches revalidate.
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
    replace_token = await asyncio.to_thread(_local_replace_refs_token, location)
    key = (
        None
        if replace_token is None
        else (
            "commit-markdown",
            repo_key,
            revision,
            kpress_adapter.kpress_asset_url_prefix(),
            replace_token,
        )
    )
    kept = _served_from_memo(request, COMMIT_MARKDOWN_ANSWERS, key, private=True)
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
    return _keep_in_memo(request, COMMIT_MARKDOWN_ANSWERS, key, payload, private=True)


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


def _clamped_int_param(raw: str, *, default: int, maximum: int) -> int:
    """Parse and clamp a positive integer query parameter."""
    try:
        value = int(raw)
    except ValueError:
        return default
    return max(1, min(value, maximum))


def _clamped_limit(raw: str) -> int:
    """Parse and clamp a ``limit`` query parameter."""
    return _clamped_int_param(raw, default=GIT_LOG_DEFAULT_LIMIT, maximum=GIT_LOG_MAX_LIMIT)


# Composed into ``metabrowser.server.ROUTES``. Kept as a list here so the
# collection stays legible as a unit and can be mounted or omitted
# wholesale.
GIT_ROUTES: list[Route] = [
    Route("/api/git/repo", api_git_repo),
    Route("/api/git/refs", api_git_refs),
    Route("/api/git/summary", api_git_summary),
    Route("/api/git/pulse", api_git_pulse),
    Route("/api/git/pulse/commits", api_git_pulse_commits),
    Route("/api/git/contributors", api_git_contributors),
    Route("/api/git/contributor", api_git_contributor),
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
    "api_git_contributor",
    "api_git_contributors",
    "api_git_log",
    "api_git_pulse",
    "api_git_pulse_commits",
    "api_git_refs",
    "api_git_repo",
    "api_git_summary",
    "session_git_location",
]
