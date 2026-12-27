"""Bounded pull-request commit lists: local Git reader, Model 3 blob store, and admission.

Two sources feed one :class:`PullCommitList` model:

- **The local repository store**, when attached (mirror or checkout overlay): one read-only
  ``git log -z --topo-order --diff-merges=first-parent --numstat`` over
  ``comparison.base..comparison.head`` yields ordered commits with full messages, trailers,
  parent OIDs, timestamps, and exact per-commit ``+add −del`` / file counts without network
  or disk writes.
- **GitHub's REST commits endpoint** (``repos/<o>/<r>/pulls/<n>/commits``), stored in
  Model 3 :class:`ProviderBlobStore` under ``pull_commits`` when no local store holds the
  PR's commits.

Single-commit PR diffs (``GET /api/plugin/github/pull-commit-comparison``) and rendered
Markdown diffs admit only commits inside PR ``#n``'s cached ``comparison.base..comparison.head``
range via :func:`commit_in_pull_comparison` and :func:`commit_first_parent_in_pull_comparison`.
"""

from __future__ import annotations

import json
import logging
import re
import secrets
import sqlite3
import threading
import uuid
from collections import OrderedDict
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from metabrowser.builtin_plugins.github import provider_format
from metabrowser.builtin_plugins.github.avatars import AvatarUrl
from metabrowser.builtin_plugins.github.pull_list import (
    MAX_ROW_TITLE_BYTES,
    PullNumber,
    rate_limit_holds,
)
from metabrowser.builtin_plugins.github.pull_record import (
    Login,
    PullRefreshStamp,
    Reader,
    RecordAbsence,
    RecordTooLargeError,
    Sha,
    Timestamp,
    Url,
    cut_escaped,
    note_refresh_outcome,
)
from metabrowser.cache.provider_blobs import BlobStamp
from metabrowser.git.process import (
    GitError,
    GitLocation,
    empty_tree_oid,
    repository_store_target,
    run_git_at,
)
from metabrowser.git.shallow import recorded_parents
from metabrowser.home import PrivateStorageError, SharedEntryPolicy

log = logging.getLogger(__name__)

# GitHub's REST API `GET /repos/{owner}/{repo}/pulls/{number}/commits` lists at most 250
# commits per pull request. Both the local reader and the REST refresh share this cap.
MAX_PULL_COMMITS_LISTED: Final = 250
MAX_PULL_COMMITS_PAGES: Final = 3
MAX_PULL_COMMITS_BYTES: Final = 2 * 1024 * 1024
MAX_COMMIT_BODY_BYTES: Final = 16 * 1024
MAX_COMMIT_TRAILERS: Final = 32
# How long Git may take to list a pull request's commits with their line counts. The page
# waits longer than this for the answer (`COMMITS_RESPONSE_TIMEOUT_MS`,
# pull-commits-view.js).
LOCAL_COMMITS_TIMEOUT_S: Final = 15.0
PULL_COMMITS_SCHEMA: Final = provider_format.PULL_COMMITS_SCHEMA
PULL_COMMITS_BLOB_KIND: Final = "pull_commits"
COMMITS_REFRESH_OP_KIND: Final = "commits_refresh"

_TRAILER_RE: Final = re.compile(r"^([A-Za-z][A-Za-z0-9-]{1,63}):\s+(.+)$")
SHA_RE: Final = re.compile(r"^[0-9a-f]{40}(?:[0-9a-f]{24})?$")
_MAX_UNWRITTEN_STAMPS: Final = 64
_UNWRITTEN_STAMPS: OrderedDict[str, PullRefreshStamp] = OrderedDict()

# Bounded in-memory LRU caches for immutable local Git commit ranges. Keyed by full OIDs
# so repeated offline GET requests and per-asset rendered-diff/image admissions do not
# spawn redundant Git subprocesses for the exact same immutable ``base..head`` range.
_CACHE_LOCK: Final = threading.Lock()
_MAX_LOCAL_COMMITS_CACHE: Final = 32
_LOCAL_COMMITS_CACHE: OrderedDict[
    tuple[str, str, int, str, str], tuple[tuple[PullCommitRow, ...], bool]
] = OrderedDict()
_MAX_ADMITTED_COMMITS_CACHE: Final = 64
_ADMITTED_COMMITS_CACHE: OrderedDict[tuple[str, str, str], dict[str, str | None]] = OrderedDict()

type CommitListSource = Literal["local", "github"]


def _unwritten_key(home: Path, slug: str, number: int) -> str:
    return f"{home}\0{slug}\0{COMMITS_REFRESH_OP_KIND}:{number}"


def _clear_unwritten_for_source(home: str, slug: str) -> None:
    prefix = f"{home}\0{slug}\0"
    for key in [k for k in _UNWRITTEN_STAMPS if k.startswith(prefix)]:
        _UNWRITTEN_STAMPS.pop(key, None)
    with _CACHE_LOCK:
        for key in [k for k in _LOCAL_COMMITS_CACHE if k[0].startswith(home)]:
            _LOCAL_COMMITS_CACHE.pop(key, None)
        for key in [k for k in _ADMITTED_COMMITS_CACHE if k[0].startswith(home)]:
            _ADMITTED_COMMITS_CACHE.pop(key, None)


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class CommitTrailer(_Model):
    """One RFC-style trailer line from the trailing paragraph of a commit message."""

    key: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    value: Annotated[str, StringConstraints(min_length=1, max_length=512)]


class PullCommitRow(_Model):
    """One commit belonging to a pull request, from local Git or GitHub REST."""

    sha: Sha
    subject: str
    body: str = ""
    body_truncated: bool = False
    trailers: tuple[CommitTrailer, ...] = ()
    author_name: str = ""
    author_login: Login | None = None
    author_avatar_url: AvatarUrl | None = None
    author_is_bot: bool = False
    committer_name: str = ""
    committer_login: Login | None = None
    authored_at: Timestamp | None = None
    committed_at: Timestamp | None = None
    parents: tuple[Sha, ...] = ()
    additions: int | None = Field(default=None, ge=0)
    deletions: int | None = Field(default=None, ge=0)
    changed_files: int | None = Field(default=None, ge=0)
    verified: bool | None = None
    html_url: Url | None = None


class PullCommitList(_Model):
    """The ordered commit list of one pull request."""

    schema_version: Literal[1] = PULL_COMMITS_SCHEMA
    source: Url
    number: PullNumber
    head: Sha | None = None
    base: Sha | None = None
    base_ref: str | None = None
    commit_source: CommitListSource
    fetched_at: Timestamp
    reader: Reader | None = None
    complete: bool = True
    capped: bool = False
    truncated: bool = False
    etags: dict[str, str] = Field(default_factory=dict)
    commits: tuple[PullCommitRow, ...] = ()


def split_commit_message(message: str) -> tuple[str, str, bool, tuple[CommitTrailer, ...]]:
    """Split *message* into ``(subject, body, body_truncated, trailers)``.

    Extracts standard Git trailer lines (``Signed-off-by:``, ``Co-authored-by:``,
    ``Reviewed-by:``, etc.) from the final non-empty paragraph when every line in that
    paragraph is a valid trailer.
    """

    normalized = message.replace("\r\n", "\n").replace("\r", "\n").strip("\n")
    if not normalized:
        return "", "", False, ()
    lines = normalized.split("\n")
    raw_subject = lines[0].strip()
    subject, _ = cut_escaped(raw_subject, MAX_ROW_TITLE_BYTES)
    rest_lines = lines[1:]
    while rest_lines and not rest_lines[0].strip():
        rest_lines.pop(0)
    while rest_lines and not rest_lines[-1].strip():
        rest_lines.pop()
    if not rest_lines:
        return subject, "", False, ()

    # Split trailing paragraph to detect Git trailers.
    last_blank = -1
    for idx, line in enumerate(rest_lines):
        if not line.strip():
            last_blank = idx
    tail = rest_lines[last_blank + 1 :]
    trailers: list[CommitTrailer] = []
    if tail:
        all_trailers = True
        for line in tail:
            match = _TRAILER_RE.match(line)
            if match is None:
                all_trailers = False
                break
            key = match.group(1).strip()
            value = match.group(2).strip()[:512]
            if key and value:
                trailers.append(CommitTrailer(key=key, value=value))
            else:
                all_trailers = False
                break
        if all_trailers and trailers:
            rest_lines = rest_lines[: max(0, last_blank)]
            while rest_lines and not rest_lines[-1].strip():
                rest_lines.pop()
        else:
            trailers = []

    raw_body = "\n".join(rest_lines)
    body, body_truncated = cut_escaped(raw_body, MAX_COMMIT_BODY_BYTES)
    return subject, body, body_truncated, tuple(trailers[:MAX_COMMIT_TRAILERS])


def normalize_iso_timestamp(raw: str) -> str | None:
    """Parse an ISO-8601 timestamp string and normalize to ``YYYY-MM-DDTHH:MM:SSZ``."""
    text = raw.strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_local_log_output(
    raw: bytes, *, sentinel: bytes, source: str, number: int
) -> tuple[list[PullCommitRow], bool]:
    """Parse NUL-framed ``git log -z --numstat`` bytes into newest-to-oldest rows.

    Because Git commit objects and tree entry names cannot contain raw NUL bytes, framing
    every field with ``%x00`` and a per-invocation random *sentinel* eliminates commit
    message delimiter injection by construction. Callers pass commits emitted newest-first
    so capping at :data:`MAX_PULL_COMMITS_LISTED` keeps ``HEAD`` and reverses the kept
    slice back to chronological oldest-to-newest order.
    """

    tokens = raw.split(b"\x00")
    total = len(tokens)
    if total and tokens[-1] == b"":
        total -= 1
    rows: list[PullCommitRow] = []
    capped = False
    idx = 0
    while idx < total:
        if tokens[idx] != sentinel:
            idx += 1
            continue
        if idx + 7 >= total:
            break
        if len(rows) >= MAX_PULL_COMMITS_LISTED:
            capped = True
            break
        sha = tokens[idx + 1].decode("ascii", errors="ignore").strip().lower()
        parents_raw = tokens[idx + 2].decode("ascii", errors="ignore")
        author_name = tokens[idx + 3].decode("utf-8", errors="replace").strip()[:256]
        authored_at = normalize_iso_timestamp(tokens[idx + 4].decode("ascii", errors="ignore"))
        committer_name = tokens[idx + 5].decode("utf-8", errors="replace").strip()[:256]
        committed_at = normalize_iso_timestamp(tokens[idx + 6].decode("ascii", errors="ignore"))
        raw_message = tokens[idx + 7].decode("utf-8", errors="replace")
        idx += 8

        additions = 0
        deletions = 0
        changed_files = 0
        first_numstat = True
        while idx < total and tokens[idx] != sentinel:
            entry = tokens[idx]
            if first_numstat and entry.startswith(b"\n"):
                entry = entry[1:]
            first_numstat = False
            cols = entry.split(b"\t", 2)
            if len(cols) < 3:
                idx += 1
                continue
            changed_files += 1
            add_b, del_b, rest = cols
            if add_b.isascii() and add_b.isdigit():
                additions += int(add_b)
            if del_b.isascii() and del_b.isdigit():
                deletions += int(del_b)
            # In `-z --numstat`, renames/copies emit `<add>\t<del>\t\0<old>\0<new>\0`.
            if rest == b"":
                idx += 3
            else:
                idx += 1

        if not SHA_RE.fullmatch(sha):
            continue
        parent_tokens = [
            p.lower() for p in parents_raw.strip().split() if SHA_RE.fullmatch(p.lower())
        ]
        subject, body, body_truncated, trailers = split_commit_message(raw_message)
        rows.append(
            PullCommitRow(
                sha=sha,
                subject=subject,
                body=body,
                body_truncated=body_truncated,
                trailers=trailers,
                author_name=author_name,
                committer_name=committer_name,
                authored_at=authored_at,
                committed_at=committed_at,
                parents=tuple(parent_tokens),
                additions=additions,
                deletions=deletions,
                changed_files=changed_files,
                html_url=f"{source}/pull/{number}/commits/{sha}",
            )
        )
    # Reverse back to chronological oldest-to-newest order so HEAD stays last even when capped.
    rows.reverse()
    return rows, capped


async def read_local_pull_commits(
    git_dir: Path,
    *,
    source: str,
    number: int,
    base: str,
    head: str,
    base_ref: str | None,
    reader: str | None = None,
    fetched_at: str,
) -> PullCommitList | None:
    """List ordered PR commits strictly from *git_dir* over ``base..head`` (read-only).

    Returns ``None`` when either endpoint is absent from *git_dir* or Git fails.
    """

    base_l = base.lower()
    head_l = head.lower()
    if not SHA_RE.fullmatch(base_l) or not SHA_RE.fullmatch(head_l):
        return None
    cache_key = (str(git_dir), source, number, base_l, head_l)
    with _CACHE_LOCK:
        cached_entry = _LOCAL_COMMITS_CACHE.get(cache_key)
        if cached_entry is not None:
            _LOCAL_COMMITS_CACHE.move_to_end(cache_key)
    if cached_entry is not None:
        cached_rows, cached_capped = cached_entry
        return PullCommitList(
            schema_version=PULL_COMMITS_SCHEMA,
            source=source,
            number=number,
            head=head_l,
            base=base_l,
            base_ref=base_ref,
            commit_source="local",
            fetched_at=fetched_at,
            reader=reader,
            complete=True,
            capped=cached_capped,
            truncated=False,
            etags={},
            commits=cached_rows,
        )

    target = repository_store_target(git_dir=git_dir)
    location = GitLocation.revision(target, head_l)
    sentinel = secrets.token_hex(16)
    fmt = f"tformat:{sentinel}%x00%H%x00%P%x00%aN%x00%aI%x00%cN%x00%cI%x00%B"
    try:
        raw = await run_git_at(
            [
                "log",
                "-z",
                "--no-textconv",
                "--no-ext-diff",
                "--topo-order",
                "--diff-merges=first-parent",
                f"--max-count={MAX_PULL_COMMITS_LISTED + 1}",
                "--numstat",
                f"--format={fmt}",
                f"{base_l}..{head_l}",
                "--",
            ],
            location,
            timeout_s=LOCAL_COMMITS_TIMEOUT_S,
            max_bytes=8 * 1024 * 1024,
        )
    except GitError:
        return None
    rows, capped = _parse_local_log_output(
        raw, sentinel=sentinel.encode("ascii"), source=source, number=number
    )
    rows_tuple = tuple(rows)
    with _CACHE_LOCK:
        _LOCAL_COMMITS_CACHE[cache_key] = (rows_tuple, capped)
        _LOCAL_COMMITS_CACHE.move_to_end(cache_key)
        while len(_LOCAL_COMMITS_CACHE) > _MAX_LOCAL_COMMITS_CACHE:
            _LOCAL_COMMITS_CACHE.popitem(last=False)
    return PullCommitList(
        schema_version=PULL_COMMITS_SCHEMA,
        source=source,
        number=number,
        head=head_l,
        base=base_l,
        base_ref=base_ref,
        commit_source="local",
        fetched_at=fetched_at,
        reader=reader,
        complete=True,
        capped=capped,
        truncated=False,
        etags={},
        commits=rows_tuple,
    )


async def _admitted_commits_map(
    git_dir: Path, *, base: str, head: str
) -> dict[str, str | None] | None:
    """Return ``{commit_oid: first_parent_oid_or_None}`` for ``base..head`` (bounded LRU)."""

    base_l = base.lower()
    head_l = head.lower()
    if not SHA_RE.fullmatch(base_l) or not SHA_RE.fullmatch(head_l):
        return None
    cache_key = (str(git_dir), base_l, head_l)
    with _CACHE_LOCK:
        cached = _ADMITTED_COMMITS_CACHE.get(cache_key)
        if cached is not None:
            _ADMITTED_COMMITS_CACHE.move_to_end(cache_key)
            return cached
    target = repository_store_target(git_dir=git_dir)
    location = GitLocation.revision(target, head_l)
    try:
        raw = await run_git_at(
            [
                "rev-list",
                "--parents",
                "--topo-order",
                f"--max-count={MAX_PULL_COMMITS_LISTED + 1}",
                f"{base_l}..{head_l}",
            ],
            location,
            timeout_s=10.0,
            max_bytes=128 * 1024,
        )
    except GitError:
        return None
    mapping: dict[str, str | None] = {}
    for line in raw.decode("ascii", errors="ignore").splitlines():
        parts = line.strip().lower().split()
        if not parts or not SHA_RE.fullmatch(parts[0]):
            continue
        first_parent = parts[1] if len(parts) >= 2 and SHA_RE.fullmatch(parts[1]) else None
        mapping[parts[0]] = first_parent
    with _CACHE_LOCK:
        _ADMITTED_COMMITS_CACHE[cache_key] = mapping
        _ADMITTED_COMMITS_CACHE.move_to_end(cache_key)
        while len(_ADMITTED_COMMITS_CACHE) > _MAX_ADMITTED_COMMITS_CACHE:
            _ADMITTED_COMMITS_CACHE.popitem(last=False)
    return mapping


async def commit_in_pull_comparison(git_dir: Path, *, base: str, head: str, revision: str) -> bool:
    """Return True iff *revision* is one of the commits in ``base..head`` in *git_dir*."""

    wanted = revision.lower()
    if not SHA_RE.fullmatch(wanted):
        return False
    admitted = await _admitted_commits_map(git_dir, base=base, head=head)
    return admitted is not None and wanted in admitted


async def commit_first_parent_in_pull_comparison(
    git_dir: Path, *, base: str, head: str, left: str, right: str
) -> bool:
    """Return True iff *right* is in ``base..head`` and *left* is its first parent (or empty tree for a root commit)."""

    left_l = left.lower()
    right_l = right.lower()
    if not SHA_RE.fullmatch(left_l) or not SHA_RE.fullmatch(right_l):
        return False
    admitted = await _admitted_commits_map(git_dir, base=base, head=head)
    if admitted is None or right_l not in admitted:
        return False
    first_parent = admitted[right_l]
    if first_parent is not None:
        return left_l == first_parent
    # Root commit (zero parents): admit only against the repository's empty tree, never a
    # shallow boundary commit whose parent headers are still present in the object.
    target = repository_store_target(git_dir=git_dir)
    if left_l != empty_tree_oid(target.object_format):
        return False
    location = GitLocation.revision(target, right_l)
    try:
        parents = await recorded_parents(location, right_l)
    except GitError:
        return False
    return not parents


def serialize_pull_commits(listed: PullCommitList) -> bytes:
    """Serialize *listed* within :data:`MAX_PULL_COMMITS_BYTES`."""

    data = listed.model_dump_json().encode("utf-8")
    if len(data) > MAX_PULL_COMMITS_BYTES:
        raise RecordTooLargeError(
            f"pull request {listed.number}'s commit list exceeds {MAX_PULL_COMMITS_BYTES} bytes"
        )
    return data


def write_pull_commits(home: Path, slug: str, listed: PullCommitList) -> None:
    """Persist *listed* via Model 3 :class:`ProviderBlobStore`. Blocking; run off loop."""
    from metabrowser.builtin_plugins.github.pull_catalog import catalog_blob_store

    data = serialize_pull_commits(listed)
    revision = f"{listed.commit_source}:{listed.head or 'none'}:{uuid.uuid4().hex[:8]}"
    catalog_blob_store(home, slug, source_label=listed.source).put(
        PULL_COMMITS_BLOB_KIND,
        str(listed.number),
        data,
        revision=revision,
        reader=listed.reader or "",
        observed_at=listed.fetched_at,
    )


def pull_commits_stamp(home: Path, slug: str, number: int) -> BlobStamp | None:
    """Return ``(revision, blob_sha256, byte_size)`` for *number*'s cached commit list."""
    from metabrowser.builtin_plugins.github.pull_catalog import catalog_blob_store

    return catalog_blob_store(home, slug).read_stamp(PULL_COMMITS_BLOB_KIND, str(number))


def read_pull_commits(
    home: Path, slug: str, number: int, *, shared: SharedEntryPolicy = "refuse"
) -> PullCommitList | RecordAbsence:
    """Read *number*'s cached commit list without touching the filesystem. Blocking."""
    from metabrowser.builtin_plugins.github.pull_catalog import catalog_blob_store

    found = catalog_blob_store(home, slug).read_bytes(
        PULL_COMMITS_BLOB_KIND,
        str(number),
        max_bytes=MAX_PULL_COMMITS_BYTES,
        shared=shared,
    )
    if found.status == "missing":
        return "not_cached"
    if found.status != "ok" or found.data is None:
        return "unreadable"
    try:
        payload: Any = json.loads(found.data)
    except ValueError:
        return "unreadable"
    if not isinstance(payload, dict) or payload.get("schema_version") != PULL_COMMITS_SCHEMA:
        return "schema_mismatch"
    try:
        listed = PullCommitList.model_validate_json(found.data)
    except ValidationError:
        return "unreadable"
    return listed if listed.number == number else "unreadable"


def _parse_stamp_body(raw: str) -> PullRefreshStamp | None:
    try:
        return PullRefreshStamp.model_validate_json(raw)
    except ValidationError:
        return None


def write_commits_refresh(
    home: Path, slug: str, number: int, stamp: PullRefreshStamp, *, persist: bool = True
) -> None:
    """Record how *number*'s commits refresh ended in ``pull_ops`` or bounded RAM."""
    from metabrowser.builtin_plugins.github.pull_catalog import (
        NewerCatalogError,
        UnknownCatalogError,
        write_pull_op,
    )

    note_refresh_outcome(stamp)
    mem_key = _unwritten_key(home, slug, number)
    now = datetime.now(UTC)
    if not persist:
        held = read_commits_refresh(home, slug, number)
        if held is not None and rate_limit_holds(held, now=now):
            stamp = stamp.model_copy(
                update={"reset_at": max(held.reset_at or "", stamp.reset_at or "")}
            )
        _remember_unwritten(mem_key, stamp)
        return
    try:
        write_pull_op(home, slug, COMMITS_REFRESH_OP_KIND, number, stamp.model_dump_json())
    except (
        PrivateStorageError,
        OSError,
        sqlite3.Error,
        NewerCatalogError,
        UnknownCatalogError,
    ) as exc:
        log.debug("could not persist commits refresh outcome: %s", exc)
        _remember_unwritten(mem_key, stamp)
    else:
        _UNWRITTEN_STAMPS.pop(mem_key, None)


def read_commits_refresh(home: Path, slug: str, number: int) -> PullRefreshStamp | None:
    """Read the last commits refresh outcome for *number* without writing."""
    from metabrowser.builtin_plugins.github.pull_catalog import read_pull_op

    mem_key = _unwritten_key(home, slug, number)
    row = read_pull_op(home, slug, COMMITS_REFRESH_OP_KIND, number)
    durable = _parse_stamp_body(row.body) if row is not None else None
    candidates = [s for s in (_UNWRITTEN_STAMPS.get(mem_key), durable) if s is not None]
    now = datetime.now(UTC)
    holds = [s for s in candidates if rate_limit_holds(s, now=now)]
    if not holds:
        return max(candidates, key=lambda s: s.at, default=None)
    latest = max(candidates, key=lambda s: (s.at, s.reset_at or ""))
    return latest.model_copy(update={"reset_at": max(s.reset_at or "" for s in holds)})


def _remember_unwritten(key: str, stamp: PullRefreshStamp) -> None:
    _UNWRITTEN_STAMPS[key] = stamp
    _UNWRITTEN_STAMPS.move_to_end(key)
    while len(_UNWRITTEN_STAMPS) > _MAX_UNWRITTEN_STAMPS:
        _UNWRITTEN_STAMPS.popitem(last=False)


__all__ = [
    "COMMITS_REFRESH_OP_KIND",
    "MAX_COMMIT_BODY_BYTES",
    "MAX_COMMIT_TRAILERS",
    "MAX_PULL_COMMITS_BYTES",
    "MAX_PULL_COMMITS_LISTED",
    "MAX_PULL_COMMITS_PAGES",
    "PULL_COMMITS_BLOB_KIND",
    "PULL_COMMITS_SCHEMA",
    "SHA_RE",
    "CommitListSource",
    "CommitTrailer",
    "PullCommitList",
    "PullCommitRow",
    "commit_first_parent_in_pull_comparison",
    "commit_in_pull_comparison",
    "normalize_iso_timestamp",
    "pull_commits_stamp",
    "read_commits_refresh",
    "read_local_pull_commits",
    "read_pull_commits",
    "serialize_pull_commits",
    "split_commit_message",
    "write_commits_refresh",
    "write_pull_commits",
]
