"""The pull-request record: one validated JSON file per pull request, and its bounds.

A record holds what ``gh api`` said about one pull request, as the reader it names saw
it at ``fetched_at``: the pull request, its issue comments, reviews, and review comments,
plus the comparison endpoints Git computed from it. Whether it conflicts and how its
checks stand are its operational status, which changes without anyone touching the pull
request and is kept apart from the record (:mod:`.pull_status`), so a check that
finishes gives the record no new revision.
It lives at ``sources/<slug>/pulls/<n>.json``, written by the home's private
atomic file write under the source-alias lock and read lock-free with a size bound.
Pydantic validates it on write and parses it on read; a record whose ``schema_version``
is not :data:`PULL_RECORD_SCHEMA` is refetched, never migrated.

Every list and every free-text field is bounded, and a bound that cut something says so
in ``truncated`` or in the item's own ``*_truncated`` flag. The bounds are measured
below, on public pull requests read with ``gh api`` on 2026-09-23.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import stat
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Final, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
)

from metabrowser import event_log
from metabrowser.builtin_plugins.github.avatars import AvatarUrl
from metabrowser.builtin_plugins.github.refresh_metrics import GitHubAnswers, RefreshTiming
from metabrowser.cache.atomic import RecordError, read_bytes_bounded
from metabrowser.cache.locks import source_alias_lock
from metabrowser.cache.paths import (
    source_pull_record,
    source_pull_refresh,
    source_pull_timing,
    source_pulls_directory,
    source_record,
)
from metabrowser.home import (
    PrivateStorageError,
    SharedEntryPolicy,
    ensure_private_directory,
    write_private_file_atomic,
)

log = logging.getLogger(__name__)

# 2 added the pull request's commit count and who merged it; 3 took out ``mergeable``,
# the check runs, and the combined status, which are the operational status's
# (:mod:`.pull_status`).
PULL_RECORD_SCHEMA: Final = 3
# 1 added each actor's avatar; 2 each label's color and description (:class:`PullLabel`).
# A record of an earlier projection is still shown, but the catalog never vouches for it
# (:func:`.pull_freshness.record_freshness`), so once its window has passed it is stale,
# and the next page that shows it refreshes it, closed or open, asking GitHub for every
# part again, without the ETags that would let a 304 keep what it lacks.
PULL_RECORD_PROJECTION: Final = 2

# Measured on ten public pull requests (octocat/Hello-World#1, cli/cli#14462,
# kubernetes/kubernetes#18085 and #102884, rust-lang/rust#69864, #137944, and #162519,
# microsoft/vscode#52707, python/cpython#118450, pytorch/pytorch#196374):
#
# - issue comments: Hello-World#1 has 2,498 and kubernetes#18085 908; the rest 262 or
#   fewer. 1,000 (ten pages) keeps every real discussion and cuts the spam magnet.
# - reviews: Hello-World#1 has 1,437 and kubernetes#102884 408; 500 (five pages).
# - review comments: kubernetes#102884 has 593, cpython#118450 275; 1,000 (ten pages).
MAX_ISSUE_COMMENTS: Final = 1000
MAX_REVIEWS: Final = 500
MAX_REVIEW_COMMENTS: Final = 1000
MAX_LABELS: Final = 100
# A commit count past this is not a real pull request's: GitHub lists at most 250 of a
# pull request's commits but counts them all, and no cap on that count is documented.
# A larger or negative count from the API is left out rather than refused.
MAX_PULL_COMMITS: Final = 1_000_000
API_PAGE_SIZE: Final = 100

# Text, in UTF-8 bytes. The largest body measured was a 60,830-byte bot comment
# (rust#69864) and the largest description 13,082 bytes (kubernetes#102884); GitHub
# itself refuses bodies over 65,536 characters, so 64 KiB cuts nothing a person wrote.
# Diff hunks reach 61,562 bytes (kubernetes#102884, 95th percentile 12,475); a review
# comment's line is at the hunk's end, so 16 KiB of its tail is kept.
MAX_BODY_BYTES: Final = 64 * 1024
MAX_DIFF_HUNK_BYTES: Final = 16 * 1024
MAX_TITLE_BYTES: Final = 1024
# All bodies and hunks of one record together, as written: JSON escaping counts, so a
# body of control characters costs six bytes a character. The most measured was about
# 2.0 MB (kubernetes#102884: 1.72 MB of hunks before the hunk cap, 0.23 MB of bodies);
# 4 MiB leaves about twice that. Past it, later text is cut, in record order.
MAX_TEXT_BYTES: Final = 4 * 1024 * 1024
# The read bound. The text budget shrinks when the other fields leave less than it of
# this, so every record written can be read back.
MAX_PULL_RECORD_BYTES: Final = 16 * 1024 * 1024
# A cut flag written as ``false`` is one byte longer than ``true``, and a record carries
# about 3,500 of them.
_FLAG_SLACK_BYTES: Final = 16 * 1024

type Sha = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}(?:[0-9a-f]{24})?$")]
type Timestamp = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")]
type Login = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_\[\]-]{0,99}$")]
type Short = Annotated[str, StringConstraints(max_length=1024)]
type Url = Annotated[str, StringConstraints(pattern=r"^https://", max_length=4096)]
type Reader = Annotated[str, StringConstraints(pattern=r"^gh:[A-Za-z0-9][A-Za-z0-9_-]{0,99}$")]
type UnavailablePart = Literal["comparison"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# GitHub's color for a label: six hex digits and no ``#``, which the API gives in either
# case. Of the 2,846 labels of cli/cli, kubernetes/kubernetes, rust-lang/rust,
# microsoft/vscode, python/cpython, and pytorch/pytorch (``gh api repos/<r>/labels``,
# 2026-11-15), every color was six hex digits and 556 were upper case; a record keeps it
# lower case.
type LabelColor = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{6}$")]
_LABEL_COLOR: Final = re.compile(r"[0-9A-Fa-f]{6}")


def label_color(value: object) -> str | None:
    """GitHub's color for a label, lower case, or ``None`` for anything but six hex digits.

    A label without one is drawn neutral, never guessed at.
    """

    return value.lower() if isinstance(value, str) and _LABEL_COLOR.fullmatch(value) else None


def label_description(value: object) -> str | None:
    """A label's description, or ``None`` for none: GitHub answers ``null`` or ``""``."""

    return value if isinstance(value, str) and value.strip() else None


def bare_labels(value: object) -> object:
    """Labels an earlier projection wrote as bare names, each read as one without a color.

    A record of projection 1 or earlier, and a core (:mod:`.pull_core_cache`), which has no
    projection, written by Metabrowser 0.12.0 or a build since, hold a label as its name.
    Each reads as a label whose color and description are ``None``, so it is drawn neutral
    until a refresh rewrites it. Anything else is left for the model to validate.
    """

    if not isinstance(value, list | tuple):
        return value
    items: list[object] = list(value)  # pyright: ignore[reportUnknownArgumentType]
    return [
        {"name": item, "color": None, "description": None} if isinstance(item, str) else item
        for item in items
    ]


class PullLabel(_Model):
    """A label on the pull request: its name, GitHub's color for it, and its description.

    ``color`` is ``None`` when GitHub gave no six hex digits, and the chip is drawn
    neutral; ``description`` is ``None`` when the label has none, and the chip has no
    tooltip.
    """

    name: Short
    color: LabelColor | None
    description: Short | None


class PullSide(_Model):
    """One end of a pull request: the branch name, its commit, and its repository.

    ``repository`` is ``owner/name``, or ``None`` when a fork was deleted.
    """

    ref: Short
    sha: Sha
    repository: Short | None


class PullRequest(_Model):
    """The pull request itself: its core, which changes when a person changes it.

    ``commits`` is how many commits GitHub counts in it and ``merged_by`` who merged it,
    which the page's header names as github.com's does; either is ``None`` when the
    API's answer lacks it. Whether it conflicts is its operational status's
    (:class:`~.pull_status.PullStatus`), never the core's.
    """

    number: int = Field(ge=1)
    title: str
    body: str
    body_truncated: bool
    state: Literal["open", "closed"]
    draft: bool
    merged: bool
    merged_by: Login | None
    merged_by_avatar_url: AvatarUrl = None
    commits: Annotated[int, Field(ge=0, le=MAX_PULL_COMMITS)] | None
    merge_commit_sha: Sha | None
    labels: Annotated[tuple[PullLabel, ...], BeforeValidator(bare_labels)] = Field(
        max_length=MAX_LABELS
    )
    author: Login | None
    author_avatar_url: AvatarUrl = None
    created_at: Timestamp
    updated_at: Timestamp
    merged_at: Timestamp | None
    closed_at: Timestamp | None
    base: PullSide
    head: PullSide
    html_url: Url


class IssueComment(_Model):
    """A comment in the pull request's conversation."""

    id: int
    author: Login | None
    author_avatar_url: AvatarUrl = None
    body: str
    body_truncated: bool
    created_at: Timestamp
    updated_at: Timestamp


class Review(_Model):
    """A review. ``submitted_at`` is ``None`` for one still pending."""

    id: int
    state: Short
    author: Login | None
    author_avatar_url: AvatarUrl = None
    body: str
    body_truncated: bool
    submitted_at: Timestamp | None
    commit_id: Sha | None


class ReviewComment(_Model):
    """A review comment. ``line`` is ``None`` when the comment is outdated."""

    id: int
    review_id: int | None
    in_reply_to: int | None
    path: Annotated[str, StringConstraints(max_length=4096)]
    line: int | None
    original_line: int | None
    start_line: int | None
    original_start_line: int | None
    side: Literal["LEFT", "RIGHT"] | None
    commit_id: Sha
    original_commit_id: Sha
    diff_hunk: str
    diff_hunk_truncated: bool
    author: Login | None
    author_avatar_url: AvatarUrl = None
    body: str
    body_truncated: bool
    created_at: Timestamp
    updated_at: Timestamp


class Comparison(_Model):
    """The pinned endpoints of the pull request's Files changed.

    ``base`` is the merge base of ``base_commit`` and ``head``; ``base_commit`` is the
    mirror's base branch for an open pull request and the API's ``base.sha`` otherwise.
    """

    base: Sha
    head: Sha
    base_commit: Sha
    base_from: Literal["base_branch", "base_sha"]


class Truncation(_Model):
    """Which lists are incomplete, and whether the text budget cut anything.

    A list is incomplete when it reached its cap or its page cap, or when GitHub sent an
    item too large to read or one Metabrowser could not read, which is left out.
    """

    issue_comments: bool
    reviews: bool
    review_comments: bool
    text: bool


class PullRecord(_Model):
    """Everything cached about one pull request."""

    schema_version: int
    projection_version: int = Field(default=0, ge=0, le=PULL_RECORD_PROJECTION)
    source: Url
    number: int = Field(ge=1)
    fetched_at: Timestamp
    reader: Reader
    etags: dict[
        Annotated[str, StringConstraints(max_length=512)],
        Annotated[str, StringConstraints(max_length=300)],
    ] = Field(max_length=64)
    pull: PullRequest
    issue_comments: tuple[IssueComment, ...] = Field(max_length=MAX_ISSUE_COMMENTS)
    reviews: tuple[Review, ...] = Field(max_length=MAX_REVIEWS)
    review_comments: tuple[ReviewComment, ...] = Field(max_length=MAX_REVIEW_COMMENTS)
    comparison: Comparison | None
    truncated: Truncation
    unavailable: dict[UnavailablePart, Short]
    """Parts that could not be read, each with the typed state that said why.

    ``comparison`` when the base could not be fetched
    (``not_found_or_private``, ``network_error``, ``fetch_failed``), shares no history
    with the head (``no_merge_base``, Git's own answer and nothing else), cannot be known
    because the store's history is shallow (``base_uncertain``), or needs a commit the
    store cannot read, an ancestor the checkout it borrows from has collected
    (``commits_unavailable``). A history check that exceeds its deadline or output bound
    records ``comparison_timeout`` or ``comparison_too_large``. The rest of the record stands.
    """


type RecordAbsence = Literal["not_cached", "schema_mismatch", "unreadable"]


class PullObservationSuperseded(Exception):
    """A different process published the record first."""

    def __init__(self, current: PullRecord) -> None:
        super().__init__("a newer pull-request observation is already cached")
        self.current = current


class RecordTooLargeError(Exception):
    """A record would be larger than :data:`MAX_PULL_RECORD_BYTES`; nothing was written."""


def cut_text(text: str, limit: int, *, keep: Literal["head", "tail"] = "head") -> tuple[str, bool]:
    """*text* cut to at most *limit* UTF-8 bytes on a character boundary; whether it was.

    ``tail`` keeps the end and starts it at a line boundary, for a diff hunk whose
    commented line is last.
    """

    data = text.encode("utf-8")
    if len(data) <= limit:
        return text, False
    if keep == "head":
        return data[:limit].decode("utf-8", errors="ignore"), True
    tail = data[len(data) - limit :].decode("utf-8", errors="ignore")
    newline = tail.find("\n")
    return (tail[newline + 1 :] if newline >= 0 else tail), True


_JSON_SHORT_ESCAPES: Final = frozenset('"\\\b\f\n\r\t')


def _escaped_char_size(char: str) -> int:
    if char in _JSON_SHORT_ESCAPES:
        return 2
    if ord(char) < 0x20:
        return 6
    return len(char.encode("utf-8", errors="surrogatepass"))


def escaped_size(text: str) -> int:
    """The bytes *text* takes inside a JSON string of the written record.

    Control characters escape to six bytes and quotes and backslashes to two, so a
    budget on raw bytes could be exceeded several times over.
    """

    return len(json.dumps(text, ensure_ascii=False).encode("utf-8", errors="surrogatepass")) - 2


def cut_escaped(
    text: str, limit: int, *, keep: Literal["head", "tail"] = "head"
) -> tuple[str, bool]:
    """*text* cut so its :func:`escaped_size` is at most *limit*; whether it was.

    ``tail`` keeps the end and starts it at a line boundary, as :func:`cut_text` does.
    """

    if escaped_size(text) <= limit:
        return text, False
    chars = reversed(text) if keep == "tail" else iter(text)
    kept: list[str] = []
    used = 0
    for char in chars:
        size = _escaped_char_size(char)
        if used + size > limit:
            break
        kept.append(char)
        used += size
    if keep == "head":
        return "".join(kept), True
    tail = "".join(reversed(kept))
    newline = tail.find("\n")
    return (tail[newline + 1 :] if newline >= 0 else tail), True


def apply_text_budget(record: PullRecord, budget: int = MAX_TEXT_BYTES) -> PullRecord:
    """Cut bodies and hunks, in record order, once they pass *budget* written bytes."""

    remaining = budget
    cut_any = False

    def take(
        text: str, truncated: bool, *, keep: Literal["head", "tail"] = "head"
    ) -> tuple[str, bool]:
        nonlocal remaining, cut_any
        kept, cut = cut_escaped(text, max(remaining, 0), keep=keep)
        remaining -= escaped_size(kept)
        cut_any = cut_any or cut
        return kept, truncated or cut

    body, body_cut = take(record.pull.body, record.pull.body_truncated)
    pull = record.pull.model_copy(update={"body": body, "body_truncated": body_cut})
    comments: list[IssueComment] = []
    for comment in record.issue_comments:
        text, cut = take(comment.body, comment.body_truncated)
        comments.append(comment.model_copy(update={"body": text, "body_truncated": cut}))
    reviews: list[Review] = []
    for review in record.reviews:
        text, cut = take(review.body, review.body_truncated)
        reviews.append(review.model_copy(update={"body": text, "body_truncated": cut}))
    review_comments: list[ReviewComment] = []
    for comment in record.review_comments:
        text, cut = take(comment.body, comment.body_truncated)
        hunk, hunk_cut = take(comment.diff_hunk, comment.diff_hunk_truncated, keep="tail")
        review_comments.append(
            comment.model_copy(
                update={
                    "body": text,
                    "body_truncated": cut,
                    "diff_hunk": hunk,
                    "diff_hunk_truncated": hunk_cut,
                }
            )
        )
    truncated = record.truncated.model_copy(update={"text": record.truncated.text or cut_any})
    return record.model_copy(
        update={
            "pull": pull,
            "issue_comments": tuple(comments),
            "reviews": tuple(reviews),
            "review_comments": tuple(review_comments),
            "truncated": truncated,
        }
    )


def fit_record(record: PullRecord) -> PullRecord:
    """*record* with its text budgeted so the written record fits the read bound.

    The budget is :data:`MAX_TEXT_BYTES`, or what the record's other fields leave of
    :data:`MAX_PULL_RECORD_BYTES` when that is less.
    """

    fixed = len(apply_text_budget(record, 0).model_dump_json().encode("utf-8"))
    budget = min(MAX_TEXT_BYTES, MAX_PULL_RECORD_BYTES - fixed - _FLAG_SLACK_BYTES)
    if budget < 0:
        raise RecordTooLargeError(
            f"the pull-request record would be {fixed:,} bytes without any text, more than "
            f"{MAX_PULL_RECORD_BYTES:,}"
        )
    return apply_text_budget(record, budget)


def serialize_pull_record(record: PullRecord) -> bytes:
    """Validate *record* again and serialize it, refusing one past the read bound."""

    data = PullRecord.model_validate(record.model_dump()).model_dump_json().encode("utf-8")
    if len(data) > MAX_PULL_RECORD_BYTES:
        raise RecordTooLargeError(
            f"the pull-request record would be {len(data):,} bytes, more than "
            f"{MAX_PULL_RECORD_BYTES:,}"
        )
    return data


def ensure_pulls_directory(home: Path, slug: str) -> None:
    """Create or verify the source's ``pulls`` directory, inside a published source only.

    A source directory is published whole, with its ``source.yml``, by a mirror's
    acquisition or a checkout's first write (:mod:`.checkout`). So a write under a slug no
    source holds raises ``FileNotFoundError`` and creates nothing: not the home, and not a
    directory the cache would report as a damaged source. Blocking.
    """

    _require_published_source(home, slug)
    ensure_private_directory(home, source_pulls_directory(slug))


def _require_published_source(home: Path, slug: str) -> None:
    try:
        status = os.lstat(home / source_record(slug, "source.yml"))
    except FileNotFoundError:
        raise FileNotFoundError("no source is published under this slug") from None
    if not stat.S_ISREG(status.st_mode):
        raise FileNotFoundError("no source is published under this slug")


def clear_pulls(home: Path, slug: str) -> int:
    """Remove every entry of the source's ``pulls`` directory; how many. Blocking.

    That directory is this plugin's whole cache of the repository: records, changed-file
    lists, timelines, previews, the catalog and its sidecars, the stack snapshot, and every
    refresh outcome, each fetched again when it is next wanted. The source's own records
    and its store are the cache's and stay. A slug no source holds has nothing to clear,
    and nothing is created for it.

    It runs under the source's alias lock, which every writer of the directory takes, so a
    writer finds each of its files whole or gone, never half removed, and a job still
    running publishes into an empty directory as it would into a new one. Entries are
    removed through the directory's descriptor, so a link is removed, never followed.
    The work is one unlink for each cached file, as many as the cache holds.
    """

    try:
        _require_published_source(home, slug)
    except FileNotFoundError:
        return 0
    relative = source_pulls_directory(slug)
    from metabrowser.cache.local_sqlite import (
        LOCAL_SQLITE_POOL,
        MAINTENANCE_LOCK_NAME,
        DirLock,
    )

    with source_alias_lock(home, slug):
        LOCAL_SQLITE_POOL.close_prefix(home, relative)
        try:
            os.lstat(home / relative)
        except FileNotFoundError:
            return 0
        directory = ensure_private_directory(home, relative)
        with DirLock(directory, MAINTENANCE_LOCK_NAME):
            LOCAL_SQLITE_POOL.close_prefix(home, relative)
            fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                with os.scandir(fd) as listed:
                    entries = [
                        (entry.name, entry.is_dir(follow_symlinks=False))
                        for entry in listed
                        if entry.name != MAINTENANCE_LOCK_NAME
                    ]
                for name, is_directory in entries:
                    if is_directory:
                        shutil.rmtree(name, dir_fd=fd)
                    else:
                        os.unlink(name, dir_fd=fd)
                return len(entries)
            finally:
                os.close(fd)


def _metadata_record(record: PullRecord, current: PullRecord | RecordAbsence) -> PullRecord:
    """Retain only the latest shared comparison whose reader and inputs still match."""
    comparison = None
    if (
        isinstance(current, PullRecord)
        and current.comparison is not None
        and current.source == record.source
        and current.reader == record.reader
        and current.pull.head.sha == record.pull.head.sha
        and current.comparison.head == record.pull.head.sha
        and current.pull.base.sha == record.pull.base.sha
        and current.pull.base.ref == record.pull.base.ref
        and current.pull.state == record.pull.state
    ):
        comparison = current.comparison
    unavailable = dict(record.unavailable)
    if comparison is None:
        unavailable["comparison"] = "no_store"
    else:
        unavailable.pop("comparison", None)
    return record.model_copy(update={"comparison": comparison, "unavailable": unavailable})


def write_pull_record(
    home: Path,
    slug: str,
    record: PullRecord,
    *,
    metadata_only: bool = False,
    store_id: str | None = None,
    expected: PullRecord | RecordAbsence | None = None,
) -> PullRecord:
    """Publish *record* under its source's alias lock and return what was written. Blocking.

    Every writer takes the same lock. A metadata-only writer merges a compatible
    comparison from the latest shared record inside that publication boundary, and
    returns that merged record. Readers remain lock-free and see the old or the complete
    new record. Async callers use ``run_lock_section`` so cancellation abandons a queued
    lock wait.

    *expected* is what the caller read of the record before the work that produced
    *record*: a record, or ``"not_cached"`` for no file. When the file under the lock is
    a different record, another writer published first, and nothing is written; this
    raises :class:`PullObservationSuperseded` with that record. A read that failed
    (``"unreadable"``, ``"schema_mismatch"``) observed nothing of the disk, so it is no
    expectation, and neither is ``None``.

    *store_id* names the store a mirror computed *record*'s comparison in. The pair it
    replaces and its own pair are kept in the bounded history the rendered diff and its
    images admit (:mod:`.pull_snapshot_cache`). Any write keeps only its own reader's pairs there, with
    a store or without. A history that cannot be read or saved is left as it was and
    logged, and the record is still published.

    Raises :class:`RecordTooLargeError`, or the home's ``PrivateStorageError`` or an
    ``OSError`` when the cache cannot take it, a slug no source holds among them.
    """
    from metabrowser.builtin_plugins.github.pull_snapshot_cache import (
        retain_reader,
        retain_replaced_pair,
        retain_snapshot_binding,
    )

    data = serialize_pull_record(record)
    # Do not create a lock or any source path for an unclaimed source. Check again
    # under the lock before creating the pulls directory or publishing the record.
    _require_published_source(home, slug)
    observed = expected if isinstance(expected, PullRecord) or expected == "not_cached" else None
    with source_alias_lock(home, slug):
        ensure_pulls_directory(home, slug)
        if observed is not None or metadata_only or store_id is not None:
            current = read_pull_record(home, slug, record.number)
            if (
                observed is not None
                and isinstance(current, PullRecord)
                and current != observed
                and (
                    not same_observation(current, observed)
                    # A writer that changes only the comparison of the same read loses
                    # to one that computed it: it adopts that comparison rather than
                    # replacing it with its own failure or pending base.
                    or (current.comparison is not None and same_observation(record, observed))
                )
            ):
                raise PullObservationSuperseded(current)
        else:
            current = "not_cached"
        if metadata_only:
            record = fit_record(_metadata_record(record, current))
            data = serialize_pull_record(record)
        try:
            if store_id is not None:
                # The current record still authorizes its exact pair if history cannot be
                # saved.
                retain_replaced_pair(home, slug, store_id, current, record)
            else:
                # No store, so no pair to keep; another reader's pairs still go.
                retain_reader(home, slug, record.number, record.reader)
        except (PrivateStorageError, OSError) as exc:
            _history_not_kept(record.number, exc)
        write_private_file_atomic(home, source_pull_record(slug, record.number), data)
        if store_id is not None and record.comparison is not None:
            try:
                retain_snapshot_binding(home, slug, store_id, record)
            except (PrivateStorageError, OSError) as exc:
                _history_not_kept(record.number, exc)
    return record


def _history_not_kept(number: int, exc: Exception) -> None:
    # The record is published either way; only older revision links can expire early.
    log.debug("could not keep pull request %s's revision history: %s", number, exc)


def read_pull_record(
    home: Path, slug: str, number: int, *, shared: SharedEntryPolicy = "keep"
) -> PullRecord | RecordAbsence:
    """The cached record, or why there is none. Blocking and bounded; run it off the loop.

    A record another schema wrote is ``schema_mismatch``. One that is too large,
    malformed, outside the model, or not a private regular file (a symbolic link, one
    shared with other users) is ``unreadable``; either way the caller refetches.
    """

    try:
        data = read_bytes_bounded(
            home, source_pull_record(slug, number), max_bytes=MAX_PULL_RECORD_BYTES, shared=shared
        )
    except FileNotFoundError:
        return "not_cached"
    except (RecordError, PrivateStorageError, OSError):
        return "unreadable"
    try:
        payload = json.loads(data)
    except ValueError:
        return "unreadable"
    if not isinstance(payload, dict) or payload.get("schema_version") != PULL_RECORD_SCHEMA:
        return "schema_mismatch"
    try:
        record = PullRecord.model_validate(payload)
    except ValidationError:
        return "unreadable"
    if record.number != number:
        return "unreadable"
    return record


# How a refresh last ended, kept beside what it refreshes (a pull request's record, or a
# list of pull requests) so a later command can report it and not ask gh again within
# the freshness window. One small object; the message is the user-facing one, which names
# no path, token, or gh output.
MAX_PULL_REFRESH_BYTES: Final = 4096


# The most a refresh outcome's message keeps; every message a stamp records fits it.
MAX_REFRESH_MESSAGE_CHARS: Final = 1000


class PullRefreshStamp(_Model):
    """``succeeded`` or a failure state, why, when GitHub's limit lifts, and when.

    ``reader`` is the account it ran as, when it got as far as asking; a list says by it
    that the account has changed since the list was fetched. ``reset_at`` is the network
    hold, independent of the latest outcome: a local-only file refresh can succeed
    without lifting GitHub's limit.
    """

    outcome: Annotated[str, StringConstraints(pattern=r"^[a-z_]{1,40}$")]
    message: Annotated[str, StringConstraints(max_length=MAX_REFRESH_MESSAGE_CHARS)] | None = None
    reset_at: Timestamp | None = None
    at: Timestamp
    reader: Reader | None = None

    @field_validator("reset_at", "at")
    @classmethod
    def _a_real_moment(cls, value: str | None) -> str | None:
        # The pattern admits a month 13 or a minute 61; only a real moment is kept.
        if value is not None:
            datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
        return value


def note_refresh_outcome(stamp: PullRefreshStamp) -> None:
    """Make a failure *stamp* records the failure of the job that keeps it, in the event
    log (:mod:`metabrowser.event_log`), whether or not the stamp is written: a cache that
    refuses it, or a hold kept in its place, does not make the refresh succeed."""

    if stamp.outcome != "succeeded":
        event_log.current().note_failure(stamp.outcome, stamp.message)


def write_refresh_stamp(home: Path, slug: str, relative: str, stamp: PullRefreshStamp) -> None:
    """Publish *stamp* atomically at *relative*, under the source's ``pulls`` directory.

    Blocking; run it off the event loop. A failure it records is noted first
    (:func:`note_refresh_outcome`), so a write that fails leaves it noted.
    """

    note_refresh_outcome(stamp)
    ensure_pulls_directory(home, slug)
    write_private_file_atomic(home, relative, stamp.model_dump_json().encode("utf-8"))


def read_refresh_stamp(home: Path, relative: str) -> PullRefreshStamp | None:
    """The stamp at *relative*, or ``None`` when there is no usable one. Blocking."""

    try:
        data = read_bytes_bounded(home, relative, max_bytes=MAX_PULL_REFRESH_BYTES)
        return PullRefreshStamp.model_validate_json(data)
    except (FileNotFoundError, RecordError, PrivateStorageError, OSError, ValueError):
        # ValueError covers pydantic's ValidationError: anything unusable is no stamp.
        return None


def same_observation(current: PullRecord, observed: PullRecord | RecordAbsence | None) -> bool:
    """Whether *current* is the *observed* read, only with its comparison changed since.

    A comparison prepared from a cached record, or refused, adds no newer observation, so
    a refresh that read GitHub after it is not superseded by it, and the refresh's newer
    read is kept.
    """
    if not isinstance(observed, PullRecord):
        return False
    if current == observed:
        return True

    def bare(record: PullRecord) -> PullRecord:
        unavailable = {
            part: state for part, state in record.unavailable.items() if part != "comparison"
        }
        return record.model_copy(update={"comparison": None, "unavailable": unavailable})

    return bare(current) == bare(observed)


class PullRefreshTiming(_Model):
    """The successful metadata read for a particular cached full observation."""

    observation: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
    finished_at: AwareDatetime
    duration_ms: int = Field(ge=0)
    github: GitHubAnswers

    def wire(self) -> RefreshTiming:
        timing: RefreshTiming = {
            "finished_at": self.finished_at.astimezone(UTC).isoformat().replace("+00:00", "Z"),
            "duration_ms": self.duration_ms,
        }
        self.github.add_to(timing)
        return timing


def pull_observation_key(record: PullRecord) -> str:
    """Identify the read without Git-only changes to the comparison it names."""

    data = record.model_dump_json(exclude={"comparison": True, "unavailable": {"comparison"}})
    return hashlib.sha256(data.encode()).hexdigest()


def _read_pull_timing(home: Path, relative: str) -> PullRefreshTiming | None:
    try:
        data = read_bytes_bounded(home, relative, max_bytes=MAX_PULL_REFRESH_BYTES)
        return PullRefreshTiming.model_validate_json(data)
    except (FileNotFoundError, RecordError, PrivateStorageError, OSError, ValueError):
        return None


def read_pull_refresh_timing(
    home: Path, slug: str, record: PullRecord, *, observation: str | None = None
) -> PullRefreshTiming | None:
    """Read the last-success receipt only if it still names the current observation."""

    timing = _read_pull_timing(home, source_pull_timing(slug, record.number))
    if timing is None:
        return None
    identity = observation if observation is not None else pull_observation_key(record)
    return timing if timing.observation == identity else None


def write_pull_refresh(
    home: Path,
    slug: str,
    number: int,
    stamp: PullRefreshStamp,
    *,
    expected: PullRecord | RecordAbsence,
    timing: PullRefreshTiming | None = None,
) -> bool:
    """Keep the outcome only while the observation it describes is current.

    *expected* is the record the outcome describes, or ``"not_cached"`` when there was
    none. As for :func:`write_pull_record`, only those observe the disk; another absence,
    such as an unreadable record, checks nothing. A different record there now refuses
    the stamp, and the answer is ``False``.
    """
    note_refresh_outcome(stamp)
    _require_published_source(home, slug)
    observed = expected if isinstance(expected, PullRecord) or expected == "not_cached" else None
    with source_alias_lock(home, slug):
        current = read_pull_record(home, slug, number) if observed is not None else None
        if isinstance(current, PullRecord) and not same_observation(current, observed):
            return False
        write_refresh_stamp(home, slug, source_pull_refresh(slug, number), stamp)
        if timing is not None and stamp.outcome == "succeeded":
            relative = source_pull_timing(slug, number)
            previous = _read_pull_timing(home, relative)
            if (
                previous is None
                or previous.observation != timing.observation
                or previous.finished_at <= timing.finished_at
            ):
                write_private_file_atomic(home, relative, timing.model_dump_json().encode())
        return True


def read_pull_refresh(home: Path, slug: str, number: int) -> PullRefreshStamp | None:
    """The last refresh's stamp, or ``None`` when there is no usable one. Blocking."""

    return read_refresh_stamp(home, source_pull_refresh(slug, number))


__all__ = [
    "API_PAGE_SIZE",
    "MAX_BODY_BYTES",
    "MAX_DIFF_HUNK_BYTES",
    "MAX_ISSUE_COMMENTS",
    "MAX_LABELS",
    "MAX_PULL_RECORD_BYTES",
    "MAX_PULL_REFRESH_BYTES",
    "MAX_REVIEWS",
    "MAX_REVIEW_COMMENTS",
    "MAX_TEXT_BYTES",
    "MAX_TITLE_BYTES",
    "MAX_REFRESH_MESSAGE_CHARS",
    "PULL_RECORD_SCHEMA",
    "PullObservationSuperseded",
    "PullRefreshStamp",
    "Reader",
    "Comparison",
    "IssueComment",
    "LabelColor",
    "PullLabel",
    "PullRecord",
    "PullRequest",
    "PullSide",
    "RecordAbsence",
    "RecordTooLargeError",
    "Review",
    "ReviewComment",
    "Truncation",
    "UnavailablePart",
    "apply_text_budget",
    "bare_labels",
    "clear_pulls",
    "cut_escaped",
    "cut_text",
    "ensure_pulls_directory",
    "escaped_size",
    "fit_record",
    "label_color",
    "label_description",
    "note_refresh_outcome",
    "read_pull_record",
    "read_pull_refresh",
    "read_refresh_stamp",
    "same_observation",
    "serialize_pull_record",
    "write_pull_record",
    "write_pull_refresh",
    "write_refresh_stamp",
]
