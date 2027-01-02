"""Read GitHub's lists through ``gh``: typed failures, the paging loop, and item helpers.

The REST components of a pull request and its fallback changed-file list share this
paging loop. :func:`read_list` reduces the page size when an answer exceeds the output
cap, and :class:`PullDataError` names a typed failure. The repository catalog instead
uses bounded GraphQL pages in :mod:`pull_list_refresh`. Nothing here reads or writes
the cache or requires a Git store.

The caller passes the clock, which :func:`gh_api` reads a ``Retry-After`` against, so each
caller's own clock seam reaches it.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final

from pydantic import BaseModel, ValidationError

from metabrowser.builtin_plugins.github.catalog_wait import CatalogBusyError
from metabrowser.builtin_plugins.github.gh import (
    GhError,
    GhOutputTooLargeError,
    GhResponse,
    GhServerError,
    gh_account,
    gh_api,
)
from metabrowser.builtin_plugins.github.provider_seed import CarryWaitsError
from metabrowser.builtin_plugins.github.pull_record import (
    API_PAGE_SIZE,
    MAX_REFRESH_MESSAGE_CHARS,
    REFRESH_FAILURE_OUTCOMES,
    REFRESH_OUTCOMES,
    PullDataState,
    RefreshFailureOutcome,
    RefreshOutcome,
)
from metabrowser.cache.local_sqlite import (
    DirLockTimeoutError,
    PoolCloseTimeoutError,
    ReadRaceError,
    WriteTurnError,
)

log = logging.getLogger(__name__)

# Page sizes a list steps down through when a page is larger than gh's output cap, each
# a divisor of the one before, so every page starts on a page boundary of its size.
_PAGE_SIZES: Final[tuple[int, ...]] = (API_PAGE_SIZE, 50, 25, 5, 1)
# Requests one list may make: the full pages its cap needs, plus ten asked again smaller
# after an oversized page. Past it the list is marked incomplete.
EXTRA_PAGE_REQUESTS: Final = 10
_LOGIN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\[\]-]{0,99}$")


class PullDataError(Exception):
    """Pull-request data could not be read or fetched; ``state`` says why.

    The message is for the user: it names what was asked for and never a local path, a
    token, or gh's or Git's own text. ``connectivity_recorded`` is true when the
    underlying transport layer already recorded this failure on
    :class:`~metabrowser.connectivity.ConnectivityCoordinator`.
    """

    def __init__(
        self,
        state: PullDataState,
        message: str,
        *,
        reset_at: str | None = None,
        connectivity_recorded: bool = False,
    ) -> None:
        super().__init__(message)
        self.state: PullDataState = state
        self.reset_at = reset_at
        self.connectivity_recorded: bool = connectivity_recorded


def refresh_outcome_for_error(exc: GhError | PullDataError) -> PullDataState:
    """Canonical refresh outcome for a GitHub or pull failure, unifying ``GhServerError``."""

    if isinstance(exc, GhServerError) or isinstance(exc.__cause__, GhServerError):
        return "github_unavailable"
    return exc.state


# The route that discards everything this plugin caches for one repository.
CACHE_CLEAR_ROUTE: Final = "/api/plugin/github/cache-clear"


def cache_clear_command(source: str, *, checkout: bool) -> str:
    """The command a reader pastes to clear *source*'s GitHub cache.

    *source* is the repository's ``https://github.com/<owner>/<repo>``. Beside a checkout
    the command serves the checkout, ``.``, rather than the address, which would clone the
    repository when no store is attached; the message says to run it there.
    """

    served = "." if checkout else source
    return f"echo '{{}}' | metab api {CACHE_CLEAR_ROUTE} -C {served} --data -"


def _name(source: str) -> str:
    return source.removeprefix("https://github.com/")


def _run_clear(source: str, *, checkout: bool) -> str:
    where = f" in a checkout of {_name(source)}" if checkout else ""
    return f"run `{cache_clear_command(source, checkout=checkout)}`{where}"


# What the pool raises for a use of the saved data that a read, a write, a close, or a
# maintenance lock waited out: another process's or this one's own. The use ends by
# itself.
_IN_USE: Final = (
    DirLockTimeoutError,
    PoolCloseTimeoutError,
    ReadRaceError,
    WriteTurnError,
)


def cache_failure_reason(exc: BaseException) -> str:
    """Why the cache refused, in words that name no path.

    A home refusal's own sentence already names no path and says what to do, as SQLite's
    and a cache record's do. An ``OSError`` gives only the system's ``strerror``: its other
    text can carry a file name, which below the home can be a private repository's slug.
    One that gave up on data in use (:data:`_IN_USE`) says it in the pool's own terms, as
    which connection was open or why a read's last try failed, which tell a reader
    nothing, so it is said in a sentence of its own.
    """

    if isinstance(exc, _IN_USE):
        return "the saved data stayed in use"
    if isinstance(exc, OSError):
        return exc.strerror or "the file system refused it"
    return str(exc).rstrip(".") or type(exc).__name__


# The longest a diagnostic stands in a message, before what to do; a stamp keeps a message
# to MAX_REFRESH_MESSAGE_CHARS, and an error can quote text the cache holds. The longest
# path-free refusal the home gives is 352 characters (2026-11-12, every violation,
# location, and detail of metabrowser.home), which a cache_unwritable message keeps whole
# with room to spare beside even the longest repository name GitHub admits.
_DIAGNOSTIC_CHARS: Final = 400


def _with_instructions(head: str, diagnostic: str, tail: str) -> str:
    """*head*, then *diagnostic* cut to fit, then *tail*, within a stamp's message bound.

    Only the diagnostic is ever cut, so *tail*, which says what to do and names the
    command, is whole in every message a stamp keeps.
    """

    room = min(_DIAGNOSTIC_CHARS, MAX_REFRESH_MESSAGE_CHARS - len(head) - len(tail))
    told = " ".join(diagnostic.split())
    if len(told) > room:
        told = told[: max(room - 1, 0)] + "…"
    return head + told + tail


# What a write, or a read it goes on from, raises that waited its time for a use of the
# cache which ends by itself: one of what an earlier version saved, or one of this
# build's own catalog, by this process or by another that kept writing it.
_WAITED: Final = (CarryWaitsError, CatalogBusyError, *_IN_USE)


def cache_unwritable(
    what: str, exc: BaseException, *, source: str, checkout: bool
) -> PullDataError:
    """``cache_unwritable`` for *what*, saying why and the command that clears the cache.

    A write that waited for a use of the cache (:data:`_WAITED`) names no command: the
    wait ends by itself, and clearing would throw away what is saved for nothing. A
    cache cleared meanwhile is never carried into either, so a list the write was
    waiting to carry would be fetched from GitHub instead.
    """

    if isinstance(exc, _WAITED):
        tail = ". Retry in a moment"
    else:
        tail = (
            f". To clear the GitHub cache of {_name(source)}, "
            f"{_run_clear(source, checkout=checkout)}, then retry"
        )
    return PullDataError(
        "cache_unwritable",
        _with_instructions(
            f"{what} could not be written to the cache: ", cache_failure_reason(exc), tail
        ),
    )


def newer_cache(what: str, declared: str, *, source: str, checkout: bool) -> PullDataError:
    """``newer_cache``: a newer Metabrowser wrote *what*, and this one leaves it as it is.

    *declared* is what it says it is, against what this release reads.
    """

    return PullDataError(
        "newer_cache",
        _with_instructions(
            f"{what} in the cache was written by a newer Metabrowser (",
            declared,
            "), and this one leaves it as it is. Upgrade metab to read it, or "
            f"{_run_clear(source, checkout=checkout)} to clear the GitHub cache of "
            f"{_name(source)} and fetch it again with this one",
        ),
    )


def unknown_cache(what: str, why: str, *, source: str, checkout: bool) -> PullDataError:
    """``unknown_cache``: *what*'s versions cannot be read, so this one leaves it as it is."""

    return PullDataError(
        "unknown_cache",
        _with_instructions(
            f"{what} in the cache cannot be checked for the Metabrowser that wrote it (",
            why,
            "), so this one leaves it as it is. Upgrade metab if a newer one wrote it, or "
            f"{_run_clear(source, checkout=checkout)} to clear the GitHub cache of "
            f"{_name(source)} and fetch it again with this one",
        ),
    )


def utc_stamp(moment: datetime) -> str:
    """*moment* as every cached record and stamp spells a time."""

    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# ── Reading one item ────────────────────────────────────────────


class UnreadableItemError(Exception):
    """A required field is missing or not what GitHub documents."""


READ_FAILURES: Final = (UnreadableItemError, KeyError, TypeError, ValidationError)


def as_dict(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise UnreadableItemError
    return value  # pyright: ignore[reportUnknownVariableType]


def login_of(user: object) -> str | None:
    login = user.get("login") if isinstance(user, dict) else None  # pyright: ignore[reportUnknownMemberType]
    return login if isinstance(login, str) and _LOGIN.match(login) else None


def asked_repository(repository: Mapping[str, Any], repository_id: str | None) -> bool:
    """Whether a GraphQL answer's ``repository(owner:, name:)`` is the repository asked for.

    GitHub answers the name asked with the repository it names now, following a rename or
    a transfer as REST follows its redirect, so ``nameWithOwner`` is that repository's
    current name, not necessarily the one asked: ``tiangolo/fastapi`` answered
    ``fastapi/fastapi`` on 2026-11-26. What says which repository it is is its ``id``.
    When the one asked about is known, *repository_id* (the catalog's), the answer is it
    exactly when the ids are equal, so a new repository that took a renamed one's old name
    is another; with none known, GitHub's answer for the name is the repository the name
    means, as it is for every REST read. Either way the answer must name a repository.
    """

    name = repository.get("nameWithOwner")
    if not isinstance(name, str) or not name:
        return False
    return repository_id is None or repository.get("id") == repository_id


def readable_items[M: BaseModel](
    values: Sequence[object], build: Callable[[object], M]
) -> tuple[tuple[M, ...], bool]:
    """The items that could be read, and whether any was left out."""

    kept: list[M] = []
    for value in values:
        try:
            kept.append(build(value))
        except READ_FAILURES as exc:
            log.debug("left out an item GitHub sent that could not be read: %r", exc)
    return tuple(kept), len(kept) < len(values)


# ── Reading the API ─────────────────────────────────────────────


class PageTooLargeError(Exception):
    """One page was larger than gh's output cap."""


async def active_account() -> str:
    """The active github.com login, or the :class:`PullDataError` that says why not.

    Every job's account check: a conditional read that spends no rate limit while the
    login is the same (:func:`~.gh.gh_account`).
    """

    try:
        return await gh_account()
    except GhError as exc:
        raise PullDataError(
            refresh_outcome_for_error(exc),
            str(exc),
            reset_at=exc.reset_at,
            connectivity_recorded=exc.connectivity_recorded,
        ) from exc


async def get_response(path: str, *, etag: str | None, now: datetime) -> GhResponse:
    try:
        return await gh_api(path, etag=etag, now=now)
    except GhOutputTooLargeError as exc:
        raise PageTooLargeError from exc
    except GhError as exc:
        raise PullDataError(
            refresh_outcome_for_error(exc),
            str(exc),
            reset_at=exc.reset_at,
            connectivity_recorded=exc.connectivity_recorded,
        ) from exc


def response_json(response: GhResponse) -> object:
    try:
        return response.json()
    except GhError as exc:
        raise PullDataError("gh_failed", str(exc)) from exc


def _page_items(response: GhResponse, key: str | None) -> list[object]:
    payload = response_json(response)
    if key is not None:
        payload = payload.get(key) if isinstance(payload, dict) else None  # pyright: ignore[reportUnknownMemberType]
    if not isinstance(payload, list):
        raise PullDataError("gh_failed", "GitHub answered with a list Metabrowser cannot read")
    return payload  # pyright: ignore[reportUnknownVariableType]


def unconditional_304() -> PullDataError:
    return PullDataError("gh_failed", "GitHub answered 304 to a request that was not conditional")


@dataclass(frozen=True, slots=True)
class ListRead:
    """A list read from the API: new items, or ``None`` when the previous one stands.

    ``left_out`` says an item too large to read, or the request cap, cost it items.
    ``more`` says GitHub has more past what was read; it says nothing about a ``304``,
    whose caller knows from the read that ETag came from. ``last_page`` is the full-size
    page the first page's ``Link`` named last, when it was read whole and was not the last.
    """

    items: list[object] | None
    left_out: bool
    more: bool
    etag: str | None
    last_page: int | None = None

    @property
    def incomplete(self) -> bool:
        return self.left_out or self.more


async def read_list(
    path: str,
    *,
    key: str | None,
    cap: int,
    etag: str | None,
    now: Callable[[], datetime],
    query: str = "",
    first_page: int = 1,
) -> ListRead:
    """The items of *path* from full-size page *first_page*, up to *cap* places in the list.

    *query* is what the path's own query says, ahead of the page size and number. *etag*
    makes the first page conditional, and the answer's ``etag`` is that page's, when it
    was read whole.

    A page larger than gh's output cap is asked for again in smaller pages, down to one
    item; an item that alone is too large is left out and ``left_out`` set. *cap* counts
    places and not items kept, an item left out among them, so reading one page never runs
    into the next.
    """

    prefix = f"{path}?{query}&" if query else f"{path}?"
    items: list[object] = []
    first_etag: str | None = None
    last_page: int | None = None
    left_out = False
    start = (first_page - 1) * API_PAGE_SIZE
    end = start + cap
    offset = start
    size = API_PAGE_SIZE
    for _request in range(cap // API_PAGE_SIZE + EXTRA_PAGE_REQUESTS):
        whole_first_page = offset == start and size == API_PAGE_SIZE
        conditional = etag if whole_first_page else None
        try:
            response = await get_response(
                f"{prefix}per_page={size}&page={offset // size + 1}",
                etag=conditional,
                now=now(),
            )
        except PageTooLargeError:
            if size > 1:
                size = next(smaller for smaller in _PAGE_SIZES if smaller < size)
            else:
                log.debug("left out item %s of %s: larger than one page may be", offset, path)
                offset += 1
                left_out = True
                if offset >= end:
                    # No answer said whether anything follows, so it may.
                    return ListRead(items[:cap], True, True, first_etag, last_page)
            continue
        if response.status == 304:
            if conditional is not None:
                return ListRead(None, False, False, etag)
            raise unconditional_304()
        if whole_first_page:
            first_etag = response.etag
            last_page = response.last_page
        batch = _page_items(response, key)
        items.extend(batch)
        offset += len(batch)
        if not batch or not response.has_next_page:
            return ListRead(items[:cap], left_out, len(items) > cap, first_etag, last_page)
        if offset >= end:
            return ListRead(items[:cap], left_out, True, first_etag, last_page)
        size = max(candidate for candidate in _PAGE_SIZES if offset % candidate == 0)
    return ListRead(items[:cap], True, True, first_etag, last_page)


__all__ = [
    "CACHE_CLEAR_ROUTE",
    "EXTRA_PAGE_REQUESTS",
    "READ_FAILURES",
    "REFRESH_FAILURE_OUTCOMES",
    "REFRESH_OUTCOMES",
    "ListRead",
    "PageTooLargeError",
    "PullDataError",
    "PullDataState",
    "RefreshFailureOutcome",
    "RefreshOutcome",
    "UnreadableItemError",
    "active_account",
    "as_dict",
    "asked_repository",
    "cache_clear_command",
    "cache_failure_reason",
    "cache_unwritable",
    "get_response",
    "login_of",
    "newer_cache",
    "read_list",
    "readable_items",
    "refresh_outcome_for_error",
    "response_json",
    "unconditional_304",
    "unknown_cache",
    "utc_stamp",
]
