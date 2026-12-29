"""Refresh one pull request's commit list from local Git or GitHub REST.

Prefers the attached local repository store (``comparison.base..comparison.head``) with
zero network calls when available. Falls back to conditional-ETag REST pagination over
``repos/<owner>/<repo>/pulls/<number>/commits?per_page=100`` (up to GitHub's 250-commit
cap), guarded by ``gh_api`` rate-limit and concurrency lanes.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from pydantic import ValidationError

from metabrowser.builtin_plugins.github import gh, gh_budget, pull_list
from metabrowser.builtin_plugins.github.avatars import avatar_of
from metabrowser.builtin_plugins.github.checkout import claim_source
from metabrowser.builtin_plugins.github.gh_lists import (
    PullDataError,
    active_account,
    cache_unwritable,
    login_of,
    newer_cache,
    refresh_outcome_for_error,
    unknown_cache,
    utc_stamp,
)
from metabrowser.builtin_plugins.github.pull_catalog import (
    NewerCatalogError,
    UnknownCatalogError,
)
from metabrowser.builtin_plugins.github.pull_commits import (
    MAX_PULL_COMMITS_LISTED,
    MAX_PULL_COMMITS_PAGES,
    PULL_COMMITS_SCHEMA,
    SHA_RE,
    PullCommitList,
    PullCommitRow,
    normalize_iso_timestamp,
    read_commits_refresh,
    read_local_pull_commits,
    read_pull_commits,
    split_commit_message,
    write_commits_refresh,
    write_pull_commits,
)
from metabrowser.builtin_plugins.github.pull_list import (
    ListedRepository,
    rate_limit_holds,
)
from metabrowser.builtin_plugins.github.pull_record import (
    API_PAGE_SIZE,
    Comparison,
    PullRefreshStamp,
    RecordTooLargeError,
)
from metabrowser.connectivity import is_manual_offline
from metabrowser.home import PrivateStorageError

log = logging.getLogger(__name__)

_MESSAGE_CHARS: Final = 1000
_NO_PULL_REQUEST: Final = (
    "GitHub has no such pull request, or the repository is private and the gh account "
    "cannot read it"
)

type _Slot = Callable[[], AbstractAsyncContextManager[object]]


@dataclass(frozen=True, slots=True)
class KnownCommitHead:
    """Newest known head commit, base ref, and timestamp for a pull request."""

    head: str | None = None
    base_ref: str | None = None
    updated_at: str | None = None


def _now_iso() -> str:
    return utc_stamp(pull_list.utc_now())


def _commit_page_path(repository: ListedRepository, number: int, page: int) -> str:
    return (
        f"repos/{repository.owner}/{repository.repo}/pulls/{number}/commits"
        f"?per_page={API_PAGE_SIZE}&page={page}"
    )


def _mapping(value: Any) -> dict[str, Any] | None:
    return value if isinstance(value, dict) else None


def _safe_commit_html_url(raw: object, *, fallback: str) -> str:
    if (
        isinstance(raw, str)
        and raw.startswith("https://github.com/")
        and len(raw) <= 4096
        and not any(ord(ch) < 32 or ord(ch) == 127 for ch in raw)
    ):
        return raw
    return fallback


def _parse_reset_header(raw: object) -> str | None:
    if not isinstance(raw, str) or not raw or not (raw.isascii() and raw.isdigit()):
        return None
    try:
        return utc_stamp(datetime.fromtimestamp(int(raw), tz=UTC))
    except (ValueError, OverflowError, OSError):
        return None


def _parse_github_commit_item(item: Any, *, source: str, number: int) -> PullCommitRow | None:
    obj = _mapping(item)
    if obj is None:
        return None
    sha_raw = obj.get("sha")
    if not isinstance(sha_raw, str):
        return None
    sha = sha_raw.lower()
    if not SHA_RE.fullmatch(sha):
        return None
    commit_obj = _mapping(obj.get("commit")) or {}
    message = commit_obj.get("message")
    message_text = message if isinstance(message, str) else ""
    subject, body, body_truncated, trailers = split_commit_message(message_text)

    git_author = _mapping(commit_obj.get("author")) or {}
    git_committer = _mapping(commit_obj.get("committer")) or {}
    gh_author = _mapping(obj.get("author"))
    gh_committer = _mapping(obj.get("committer"))

    author_login = login_of(gh_author)
    author_avatar = avatar_of(gh_author) if gh_author is not None else None
    author_is_bot = bool(gh_author is not None and gh_author.get("type") == "Bot")
    author_name = (
        git_author["name"].strip()[:256]
        if isinstance(git_author.get("name"), str) and git_author["name"].strip()
        else (author_login or "")
    )
    committer_login = login_of(gh_committer)
    committer_name = (
        git_committer["name"].strip()[:256]
        if isinstance(git_committer.get("name"), str) and git_committer["name"].strip()
        else (committer_login or "")
    )
    raw_authored = git_author.get("date")
    authored_at = normalize_iso_timestamp(raw_authored) if isinstance(raw_authored, str) else None
    raw_committed = git_committer.get("date")
    committed_at = (
        normalize_iso_timestamp(raw_committed) if isinstance(raw_committed, str) else None
    )

    raw_parents = obj.get("parents")
    parents: list[str] = []
    if isinstance(raw_parents, list):
        for entry in raw_parents:
            p_obj = _mapping(entry)
            if p_obj is not None and isinstance(p_obj.get("sha"), str):
                p_sha = p_obj["sha"].lower()
                if SHA_RE.fullmatch(p_sha):
                    parents.append(p_sha)

    verification = _mapping(commit_obj.get("verification"))
    verified = verification.get("verified") if verification is not None else None
    verified_flag = verified if isinstance(verified, bool) else None

    safe_html = _safe_commit_html_url(
        obj.get("html_url"), fallback=f"{source}/pull/{number}/commits/{sha}"
    )
    try:
        return PullCommitRow(
            sha=sha,
            subject=subject,
            body=body,
            body_truncated=body_truncated,
            trailers=trailers,
            author_name=author_name,
            author_login=author_login,
            author_avatar_url=author_avatar,
            author_is_bot=author_is_bot,
            committer_name=committer_name,
            committer_login=committer_login,
            authored_at=authored_at,
            committed_at=committed_at,
            parents=tuple(parents),
            verified=verified_flag,
            html_url=safe_html,
        )
    except ValidationError:
        return None


def _persist_commit_list(
    repository: ListedRepository,
    listed: PullCommitList,
    *,
    number: int,
    persist_stamp: bool,
    preserved_reset_at: str | None = None,
) -> PullRefreshStamp:
    try:
        write_pull_commits(repository.home, repository.slug, listed)
    except NewerCatalogError as exc:
        err = newer_cache(
            "the pull-request commits",
            str(exc),
            source=repository.source,
            checkout=repository.checkout,
        )
        stamp = PullRefreshStamp(
            at=_now_iso(),
            outcome="newer_cache",
            message=str(err)[:_MESSAGE_CHARS],
            reset_at=preserved_reset_at,
        )
        write_commits_refresh(repository.home, repository.slug, number, stamp, persist=False)
        return stamp
    except UnknownCatalogError as exc:
        err = unknown_cache(
            "the pull-request commits",
            str(exc),
            source=repository.source,
            checkout=repository.checkout,
        )
        stamp = PullRefreshStamp(
            at=_now_iso(),
            outcome="unknown_cache",
            message=str(err)[:_MESSAGE_CHARS],
            reset_at=preserved_reset_at,
        )
        write_commits_refresh(repository.home, repository.slug, number, stamp, persist=False)
        return stamp
    except (PrivateStorageError, OSError, sqlite3.Error, RecordTooLargeError) as exc:
        err = cache_unwritable(
            "the pull-request commits",
            exc,
            source=repository.source,
            checkout=repository.checkout,
        )
        stamp = PullRefreshStamp(
            at=_now_iso(),
            outcome="cache_unwritable",
            message=str(err)[:_MESSAGE_CHARS],
            reset_at=preserved_reset_at,
        )
        write_commits_refresh(repository.home, repository.slug, number, stamp, persist=False)
        return stamp
    stamp = PullRefreshStamp(
        at=_now_iso(),
        outcome="succeeded",
        reader=listed.reader,
        reset_at=preserved_reset_at,
    )
    if persist_stamp:
        write_commits_refresh(repository.home, repository.slug, number, stamp, persist=True)
    return stamp


async def refresh_pull_commits(
    repository: ListedRepository,
    number: int,
    *,
    git_dir: Path | None,
    comparison: Comparison | None,
    known_head: KnownCommitHead | None,
    retry: bool,
    slot: _Slot,
) -> PullRefreshStamp:
    """Refresh *number*'s commit list from local Git first, or GitHub REST fallback."""

    now = pull_list.utc_now()
    now_iso = utc_stamp(now)
    try:
        repository = await claim_source(repository)
    except PullDataError as exc:
        stamp = PullRefreshStamp(
            at=now_iso,
            outcome=refresh_outcome_for_error(exc),
            message=str(exc)[:_MESSAGE_CHARS],
            reset_at=exc.reset_at,
        )
        await asyncio.to_thread(
            write_commits_refresh, repository.home, repository.slug, number, stamp, persist=False
        )
        return stamp

    last_stamp = await asyncio.to_thread(
        read_commits_refresh, repository.home, repository.slug, number
    )
    active_hold_reset = (
        last_stamp.reset_at
        if last_stamp is not None and rate_limit_holds(last_stamp, now=now)
        else None
    )

    if git_dir is not None and comparison is not None:
        local = await read_local_pull_commits(
            git_dir,
            source=repository.source,
            number=number,
            base=comparison.base,
            head=comparison.head,
            base_ref=known_head.base_ref if known_head is not None else None,
            reader=None,
            fetched_at=now_iso,
        )
        if local is not None:
            return await asyncio.to_thread(
                _persist_commit_list,
                repository,
                local,
                number=number,
                persist_stamp=True,
                preserved_reset_at=active_hold_reset,
            )

    # An active provider rate-limit hold applies to every REST attempt, including retry=True.
    if active_hold_reset is not None and last_stamp is not None:
        return last_stamp
    persisted_hold = await asyncio.to_thread(
        gh_budget.read_persisted_rate_hold, repository.home, repository.slug, now=now
    )
    if persisted_hold is not None:
        return PullRefreshStamp(
            at=now_iso,
            outcome="rate_limited",
            message="GitHub's API rate limit is exhausted",
            reset_at=persisted_hold.reset_at,
        )
    if gh_budget.connectivity_defer(retry=retry):
        if last_stamp is not None:
            return last_stamp
        return PullRefreshStamp(
            at=now_iso,
            outcome="network_error",
            message="offline mode is active"
            if is_manual_offline()
            else "GitHub is currently unreachable",
        )

    try:
        async with slot():
            login = await active_account()
    except PullDataError as exc:
        outcome = refresh_outcome_for_error(exc)
        stamp = PullRefreshStamp(
            at=_now_iso(),
            outcome=outcome,
            message=str(exc)[:_MESSAGE_CHARS],
            reset_at=exc.reset_at,
        )
        if outcome == "rate_limited":
            await asyncio.to_thread(
                gh_budget.write_persisted_rate_hold,
                repository.home,
                repository.slug,
                resource="core",
                reset_at=stamp.reset_at,
                observed_at=stamp.at,
                unknown_reset=exc.reset_at is None,
            )
        await asyncio.to_thread(
            write_commits_refresh, repository.home, repository.slug, number, stamp, persist=True
        )
        return stamp

    reader = f"gh:{login}"
    existing = await asyncio.to_thread(read_pull_commits, repository.home, repository.slug, number)
    held = (
        existing
        if isinstance(existing, PullCommitList)
        and existing.commit_source == "github"
        and existing.reader == reader
        and existing.source.casefold() == repository.source.casefold()
        and not existing.truncated
        else None
    )
    prior_etags = held.etags if held is not None else {}

    rows: list[PullCommitRow] = []
    seen_shas: set[str] = set()
    etags: dict[str, str] = {}
    all_not_modified = bool(prior_etags) and not retry
    truncated = False
    capped = False

    try:
        for page in range(1, MAX_PULL_COMMITS_PAGES + 1):
            path = _commit_page_path(repository, number, page)
            page_etag = prior_etags.get(path) if not retry else None
            async with slot():
                response = await gh.gh_api(path, etag=page_etag)

            if response.status == 304:
                if page_etag is None or held is None:
                    raise PullDataError(
                        "gh_failed", "GitHub answered 304 to a request that was not conditional"
                    )
                etags[path] = page_etag
                start = (page - 1) * API_PAGE_SIZE
                end = page * API_PAGE_SIZE
                reused_slice = held.commits[start:end]
                for reused in reused_slice:
                    if len(rows) >= MAX_PULL_COMMITS_LISTED:
                        capped = True
                        break
                    if reused.sha not in seen_shas:
                        seen_shas.add(reused.sha)
                        rows.append(reused)
                # Only a strictly partial page proves there is no page+1; a full 100-commit
                # page stays 304 when commit #101 or #201 is pushed, so we still probe page+1.
                if capped or len(reused_slice) < API_PAGE_SIZE:
                    break
                continue

            all_not_modified = False
            if response.status == 404:
                raise PullDataError("not_found_or_private", _NO_PULL_REQUEST)
            if response.status == 429 or (
                response.status == 403 and response.headers.get("x-ratelimit-remaining") == "0"
            ):
                raise PullDataError(
                    "rate_limited",
                    "GitHub rate-limited the commit list request",
                    reset_at=_parse_reset_header(response.headers.get("x-ratelimit-reset")),
                )
            if response.status < 200 or response.status >= 300:
                raise PullDataError(
                    "gh_failed", f"GitHub returned HTTP {response.status} for pull commits"
                )
            if response.etag:
                etags[path] = response.etag
            payload = response.json()
            if not isinstance(payload, list):
                raise PullDataError("gh_failed", "GitHub returned a non-list pull commits payload")

            page_items = payload
            for item in page_items:
                if len(rows) >= MAX_PULL_COMMITS_LISTED:
                    capped = True
                    break
                parsed = _parse_github_commit_item(item, source=repository.source, number=number)
                if parsed is None:
                    truncated = True
                    continue
                if parsed.sha in seen_shas:
                    continue
                seen_shas.add(parsed.sha)
                rows.append(parsed)

            if capped or len(page_items) < API_PAGE_SIZE:
                break

        async with slot():
            if await active_account() != login:
                raise PullDataError(
                    "account_changed",
                    "the active gh account changed during the read, so it is not taken as "
                    "complete; open the commits again",
                )
    except PullDataError as exc:
        outcome = refresh_outcome_for_error(exc)
        stamp = PullRefreshStamp(
            at=_now_iso(),
            outcome=outcome,
            message=str(exc)[:_MESSAGE_CHARS],
            reset_at=exc.reset_at,
            reader=reader,
        )
        if outcome == "rate_limited":
            await asyncio.to_thread(
                gh_budget.write_persisted_rate_hold,
                repository.home,
                repository.slug,
                resource="core",
                reset_at=stamp.reset_at,
                observed_at=stamp.at,
                unknown_reset=exc.reset_at is None,
            )
        await asyncio.to_thread(
            write_commits_refresh, repository.home, repository.slug, number, stamp, persist=True
        )
        return stamp
    except gh.GhError as exc:
        outcome = refresh_outcome_for_error(exc)
        message = _NO_PULL_REQUEST if exc.state == "not_found_or_private" else str(exc)
        stamp = PullRefreshStamp(
            at=_now_iso(),
            outcome=outcome,
            message=message[:_MESSAGE_CHARS],
            reset_at=exc.reset_at,
            reader=reader,
        )
        if outcome == "rate_limited":
            await asyncio.to_thread(
                gh_budget.write_persisted_rate_hold,
                repository.home,
                repository.slug,
                resource="core",
                reset_at=stamp.reset_at,
                observed_at=stamp.at,
                unknown_reset=exc.reset_at is None,
            )
        await asyncio.to_thread(
            write_commits_refresh, repository.home, repository.slug, number, stamp, persist=True
        )
        return stamp

    if all_not_modified and held is not None:
        refreshed = held.model_copy(
            update={
                "fetched_at": _now_iso(),
                "reader": reader,
                "head": (
                    known_head.head
                    if known_head is not None and known_head.head is not None
                    else held.head
                ),
                "base_ref": (
                    known_head.base_ref
                    if known_head is not None and known_head.base_ref is not None
                    else held.base_ref
                ),
                "etags": etags or held.etags,
            }
        )
    else:
        head_sha = (
            known_head.head
            if known_head is not None and known_head.head is not None
            else (rows[-1].sha if rows else None)
        )
        refreshed = PullCommitList(
            schema_version=PULL_COMMITS_SCHEMA,
            source=repository.source,
            number=number,
            head=head_sha,
            base=comparison.base if comparison is not None else None,
            base_ref=known_head.base_ref if known_head is not None else None,
            commit_source="github",
            fetched_at=_now_iso(),
            reader=reader,
            complete=True,
            capped=capped,
            truncated=truncated,
            etags=etags,
            commits=tuple(rows),
        )
    return await asyncio.to_thread(
        _persist_commit_list, repository, refreshed, number=number, persist_stamp=True
    )


__all__ = ["KnownCommitHead", "refresh_pull_commits"]
