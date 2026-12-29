"""Core read-only Git activity sources (``commits`` and ``refs``) for ``GET /api/updates``.

Every subprocess runs strictly through :func:`~metabrowser.git.process.spawn_git_at` or
:func:`~metabrowser.git.process.run_git_at` using only commands permitted by
``_STORE_READ_COMMANDS`` (``log``, ``for-each-ref``, ``rev-list``, ``rev-parse``), so
both local checkouts (including linked worktrees) and bare
:class:`~metabrowser.git.process.RepositoryStoreTarget` mirrors work identically under
``LC_ALL=C`` with mailmap disabled and zero reflog dependency.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import logging
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Final

from metabrowser.commit_ids import short_commit
from metabrowser.git import shallow
from metabrowser.git.history import current_history_scope
from metabrowser.git.log import PUBLIC_REF_NAMESPACES
from metabrowser.git.process import (
    GIT_DISABLE_MAILMAP_ARGS,
    GIT_NO_DRIVER_ARGS,
    GitCommandError,
    GitError,
    GitLocation,
    GitOutputTooLargeError,
    GitTimeoutError,
    RepositoryStoreTarget,
    failure_detail,
    run_git_at,
    spawn_git_at,
    terminate_git_process,
)
from metabrowser.git.pulse import contributor_id_for, is_bot_author
from metabrowser.git.wire import is_full_revision
from metabrowser.objects.common import Actor, Reference, format_utc_timestamp
from metabrowser.settings import (
    GIT_SUBPROCESS_TIMEOUT_S,
    UPDATES_COMMITS_CAP,
    UPDATES_REFS_CAP,
)
from metabrowser.updates.models import SourceCoverage, UpdatesScope, UpdatesWindow
from metabrowser.updates.registry import (
    UpdateChange,
    UpdateSource,
    UpdateSourceRequest,
    UpdateSourceResult,
)

log = logging.getLogger(__name__)

_FIELD_SEP: Final = "\x1f"
_STREAM_CHUNK_BYTES: Final = 64 * 1024
_MAX_RECORD_BYTES: Final = 1024 * 1024
_STDERR_MAX_BYTES: Final = 64 * 1024
_MAX_UTC_EPOCH: Final[int] = 253_402_300_799
_DEFAULT_TRUNK_NAMES: Final[tuple[str, ...]] = ("main", "master")

# Single-pass streaming commit format: %H (oid), %P (parents), %at (author unix),
# %ct (committer unix), %an (author name), %ae (author email), %s (subject last so any
# literal \x1f inside subjects stays intact). Uses zero signature atoms.
_UPDATES_LOG_FORMAT: Final = _FIELD_SEP.join(("%H", "%P", "%at", "%ct", "%an", "%ae", "%s"))
_UPDATES_LOG_FIELD_COUNT: Final = 7

# Single-pass ref snapshot format (works identically on annotated tags, lightweight tags,
# local heads, and mirror remote-tracking refs; uses zero signature atoms).
_REFS_FORMAT: Final = _FIELD_SEP.join(
    (
        "%(refname)",
        "%(objecttype)",
        "%(*objecttype)",
        "%(objectname)",
        "%(*objectname)",
        "%(creatordate:unix)",
        "%(taggername)",
        "%(taggeremail)",
        "%(authorname)",
        "%(authoremail)",
        "%(committername)",
        "%(committeremail)",
        "%(symref)",
    )
)
_REFS_FIELD_COUNT: Final = 13


def _mailmap_args(location: GitLocation) -> tuple[str, ...]:
    """Disable mailmap on local checkouts; store policies already carry it."""
    return () if location.target is not None else GIT_DISABLE_MAILMAP_ARGS


def _parse_git_timestamp(raw: str) -> int | None:
    stripped = raw.strip()
    if not stripped:
        return None
    try:
        value = int(stripped)
    except ValueError:
        return None
    if value < 0:
        return 0
    if value > _MAX_UTC_EPOCH:
        return _MAX_UTC_EPOCH
    return value


def _clean_email(raw: str) -> str:
    return raw.strip().removeprefix("<").removesuffix(">").strip()


def _make_git_actor(name: str, email: str) -> Actor | None:
    clean_name = name.strip()
    clean_email = _clean_email(email)
    if not clean_name and not clean_email:
        return None
    display_name = clean_name or "Unknown"
    return Actor(
        name=display_name,
        login=None,
        avatar_url=None,
        is_bot=is_bot_author(display_name, clean_email),
        contributor_id=contributor_id_for(display_name, clean_email),
    )


def _in_time_bounds(ts: int, query: UpdateSourceRequest) -> bool:
    if query.since_s is not None and ts < query.since_s:
        return False
    if query.until_s is not None:
        return ts < query.until_s
    return not (query.window is not UpdatesWindow.all and ts > query.now_s)


def _effective_commits_until_s(query: UpdateSourceRequest) -> int | None:
    if query.commits_until_s is None:
        return query.until_s
    if query.until_s is None:
        return query.commits_until_s
    return min(query.until_s, query.commits_until_s)


def _in_commits_bounds(ts: int, query: UpdateSourceRequest) -> bool:
    if query.since_s is not None and ts < query.since_s:
        return False
    effective_until = _effective_commits_until_s(query)
    if effective_until is not None:
        return ts < effective_until
    return not (query.window is not UpdatesWindow.all and ts > query.now_s)


def _time_range_args(query: UpdateSourceRequest, *, for_commits: bool = False) -> list[str]:
    args: list[str] = []
    if query.since_s is not None:
        args.append(f"--since=@{max(0, query.since_s)}")
    effective_until = _effective_commits_until_s(query) if for_commits else query.until_s
    if effective_until is not None:
        # Half-open [start, end) -> Git's inclusive --until takes end - 1.
        args.append(f"--until=@{max(0, effective_until - 1)}")
    elif query.window is not UpdatesWindow.all:
        args.append(f"--until=@{max(0, query.now_s)}")
    return args


async def _read_stderr(stream: asyncio.StreamReader | None) -> bytes:
    if stream is None:
        return b""
    kept = bytearray()
    while chunk := await stream.read(_STREAM_CHUNK_BYTES):
        if len(kept) < _STDERR_MAX_BYTES:
            kept += chunk[: _STDERR_MAX_BYTES - len(kept)]
    return bytes(kept)


async def _write_stdin(stream: asyncio.StreamWriter | None, payload: bytes) -> None:
    if stream is None:
        return
    try:
        stream.write(payload)
        with contextlib.suppress(BrokenPipeError, ConnectionResetError):
            await stream.drain()
    finally:
        stream.close()
        with contextlib.suppress(BrokenPipeError, ConnectionResetError):
            await stream.wait_closed()


async def _resolve_common_git_dir(location: GitLocation) -> Path | None:
    if isinstance(location.target, RepositoryStoreTarget):
        return location.target.git_dir
    if location.cwd is None:
        return None
    raw = await run_git_at(["rev-parse", "--git-common-dir"], location)
    rel = os.fsdecode(raw).strip()
    if not rel:
        return None
    return (location.cwd / rel).resolve()


async def _probe_shallow_since(location: GitLocation, boundary: frozenset[str]) -> int | None:
    if not boundary or len(boundary) > 256:
        return None
    stdin_payload = ("\n".join(sorted(boundary)) + "\n").encode("ascii")
    try:
        raw = await run_git_at(
            [
                *_mailmap_args(location),
                "log",
                *GIT_NO_DRIVER_ARGS,
                "--no-walk",
                "--ignore-missing",
                "--format=%ct",
                "--stdin",
            ],
            location,
            stdin_bytes=stdin_payload,
        )
    except GitError:
        return None
    timestamps = [
        ts
        for line in raw.decode("ascii", errors="replace").splitlines()
        if (ts := _parse_git_timestamp(line)) is not None
    ]
    return min(timestamps) if timestamps else None


async def resolve_default_branch(
    location: GitLocation, *, served_ref: str | None = None
) -> tuple[str | None, str | None]:
    """Resolve ``(default_branch_name, tip_oid)`` with one bounded ``for-each-ref`` call."""
    candidates = [
        "refs/remotes/origin/HEAD",
        *(f"refs/heads/{name}" for name in _DEFAULT_TRUNK_NAMES),
        *(f"refs/remotes/origin/{name}" for name in _DEFAULT_TRUNK_NAMES),
    ]
    if served_ref:
        candidates.append(f"refs/heads/{served_ref}")
        candidates.append(f"refs/remotes/origin/{served_ref}")

    try:
        raw = await run_git_at(
            [
                *_mailmap_args(location),
                "for-each-ref",
                "--format=%(refname)\x1f%(objectname)\x1f%(*objectname)\x1f%(symref)",
                *candidates,
            ],
            location,
        )
    except GitError as exc:
        log.debug("default branch probe failed: %s", failure_detail(exc))
        return served_ref, None

    by_ref: dict[str, tuple[str, str]] = {}
    origin_head_target: str | None = None
    for line in raw.decode("utf-8", errors="replace").splitlines():
        parts = line.split(_FIELD_SEP)
        if len(parts) != 4:
            continue
        full_name, obj_name, peeled, symref = parts
        if symref:
            if full_name == "refs/remotes/origin/HEAD" and symref.startswith(
                "refs/remotes/origin/"
            ):
                origin_head_target = symref.removeprefix("refs/remotes/origin/")
            continue
        oid = peeled or obj_name
        if is_full_revision(oid):
            by_ref[full_name] = (oid, full_name)

    # If origin/HEAD points to a non-main/master branch (e.g. trunk), resolve its tip too.
    if origin_head_target and (
        f"refs/heads/{origin_head_target}" not in by_ref
        and f"refs/remotes/origin/{origin_head_target}" not in by_ref
    ):
        try:
            extra_raw = await run_git_at(
                [
                    *_mailmap_args(location),
                    "for-each-ref",
                    "--format=%(refname)\x1f%(objectname)\x1f%(*objectname)",
                    f"refs/heads/{origin_head_target}",
                    f"refs/remotes/origin/{origin_head_target}",
                ],
                location,
            )
            for line in extra_raw.decode("utf-8", errors="replace").splitlines():
                parts = line.split(_FIELD_SEP)
                if len(parts) == 3:
                    oid = parts[2] or parts[1]
                    if is_full_revision(oid):
                        by_ref[parts[0]] = (oid, parts[0])
        except GitError:
            pass

    ordered_names: list[str] = []
    if origin_head_target:
        ordered_names.append(origin_head_target)
    ordered_names.extend(_DEFAULT_TRUNK_NAMES)
    if served_ref and served_ref not in ordered_names:
        ordered_names.append(served_ref)

    for name in ordered_names:
        for prefix in ("refs/heads/", "refs/remotes/origin/"):
            found = by_ref.get(f"{prefix}{name}")
            if found is not None:
                return name, found[0]
    return served_ref, None


async def _default_branch_first_parent_oids(
    location: GitLocation,
    *,
    tip_oid: str,
    query: UpdateSourceRequest,
    cap: int,
) -> frozenset[str]:
    """Bounded first-parent OIDs on the default branch for ``scope=all`` squash-merge pairing."""
    args = [
        *_mailmap_args(location),
        "rev-list",
        "--first-parent",
        f"-n{cap + 1}",
        *_time_range_args(query, for_commits=True),
        tip_oid,
    ]
    try:
        raw = await run_git_at(args, location)
    except GitError as exc:
        log.debug("default branch rev-list failed: %s", failure_detail(exc))
        return frozenset()
    return frozenset(
        line
        for line in raw.decode("ascii", errors="replace").splitlines()
        if is_full_revision(line)
    )


def _trace_first_parent_oids(
    tip_oid: str,
    commits: Sequence[tuple[str, tuple[str, ...], int, int, str, str, str]],
) -> tuple[frozenset[str], bool]:
    """Trace the first-parent spine from *tip_oid* through *commits* in memory.

    Returns ``(oids, tip_found)``. When *tip_oid* is absent from *commits* (for example
    because ``--until`` excluded the tip on a historical bucket or item lookup),
    ``tip_found`` is ``False`` so the caller falls back to ``git rev-list --first-parent``.
    """
    first_parent_by_oid: dict[str, str | None] = {
        oid: (parents[0] if parents else None) for oid, parents, *_rest in commits
    }
    if tip_oid not in first_parent_by_oid:
        return frozenset(), False
    spine: set[str] = set()
    cursor: str | None = tip_oid
    while cursor is not None and cursor not in spine and cursor in first_parent_by_oid:
        spine.add(cursor)
        cursor = first_parent_by_oid[cursor]
    return frozenset(spine), True


class CommitsUpdateSource:
    """Core Git commit source backed by streaming ``git log -z``."""

    def __init__(self, *, commits_cap: int = UPDATES_COMMITS_CAP) -> None:
        self._commits_cap = max(1, commits_cap)

    @property
    def id(self) -> str:
        return "commits"

    @property
    def kinds(self) -> frozenset[str]:
        return frozenset({"commit"})

    async def read(self, query: UpdateSourceRequest) -> UpdateSourceResult:
        location = query.location
        context = query.repo_context
        if location is None or context is None:
            return UpdateSourceResult(
                coverage=SourceCoverage(id=self.id, state="unsupported", reason="not_a_repo")
            )

        wants_all = query.scope is UpdatesScope.all
        if context.head.get("unborn") and not wants_all:
            return UpdateSourceResult(
                coverage=SourceCoverage(id=self.id, state="ready"),
                token="unborn",
            )

        default_tip = query.default_branch_tip
        if default_tip is None and query.default_branch is None:
            _branch_name, default_tip = await resolve_default_branch(
                location, served_ref=query.served_ref
            )

        walk_tip: str | None = None
        if wants_all:
            scope = await current_history_scope(location, wants_all=True, state=query.ref_state)
            if not scope.arguments:
                return UpdateSourceResult(
                    coverage=SourceCoverage(id=self.id, state="ready"),
                    token="empty",
                )
            stdin_revisions: Sequence[str] = scope.arguments
            source_token = scope.fingerprint
        else:
            head_rev = context.head.get("revision")
            walk_tip = (
                default_tip
                if default_tip is not None
                else (
                    head_rev if isinstance(head_rev, str) and is_full_revision(head_rev) else None
                )
            )
            if walk_tip is None:
                return UpdateSourceResult(
                    coverage=SourceCoverage(id=self.id, state="ready"),
                    token="empty",
                )
            stdin_revisions = (walk_tip,)
            source_token = f"default:{walk_tip}"

        effective_until = _effective_commits_until_s(query)
        if effective_until is not None and (
            effective_until <= 0 or (query.since_s is not None and query.since_s >= effective_until)
        ):
            return UpdateSourceResult(
                coverage=SourceCoverage(id=self.id, state="ready"),
                token=source_token,
            )

        common_dir = await _resolve_common_git_dir(location)
        boundary = (
            await asyncio.to_thread(shallow.read_boundary, common_dir)
            if common_dir
            else frozenset()
        )
        is_shallow = boundary is None or bool(boundary)

        default_oids_task: asyncio.Task[frozenset[str]] | None = None
        if wants_all and default_tip is not None:
            default_oids_task = asyncio.create_task(
                _default_branch_first_parent_oids(
                    location,
                    tip_oid=default_tip,
                    query=query,
                    cap=self._commits_cap,
                )
            )

        try:
            commits, truncated, oldest_kept_ts, min_boundary_ts = await self._stream_commits(
                location,
                stdin_revisions=stdin_revisions,
                query=query,
                boundary=boundary,
            )
            if wants_all:
                default_oids: frozenset[str] = (
                    await default_oids_task if default_oids_task is not None else frozenset()
                )
            elif default_tip is not None and walk_tip == default_tip:
                spine_oids, tip_found = _trace_first_parent_oids(default_tip, commits)
                if tip_found or not commits:
                    default_oids = spine_oids
                else:
                    default_oids = await _default_branch_first_parent_oids(
                        location,
                        tip_oid=default_tip,
                        query=query,
                        cap=self._commits_cap,
                    )
            elif default_tip is not None and commits:
                default_oids = await _default_branch_first_parent_oids(
                    location,
                    tip_oid=default_tip,
                    query=query,
                    cap=self._commits_cap,
                )
            else:
                default_oids = frozenset()
        except BaseException:
            if default_oids_task is not None and not default_oids_task.done():
                default_oids_task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await default_oids_task
            raise

        shallow_since: int | None = min_boundary_ts
        if is_shallow and shallow_since is None and boundary:
            shallow_since = await _probe_shallow_since(location, boundary)

        covers_since_ts: int | None = None
        if truncated and oldest_kept_ts is not None:
            covers_since_ts = (
                max(shallow_since, oldest_kept_ts) if shallow_since is not None else oldest_kept_ts
            )
        elif is_shallow and shallow_since is not None:
            covers_since_ts = shallow_since

        changes: list[UpdateChange] = []
        for oid, parents, authored_at, committed_at, author_name, author_email, subject in commits:
            on_default = oid in default_oids
            actor = _make_git_actor(author_name, author_email)
            changes.append(
                UpdateChange(
                    source_id=self.id,
                    subject=Reference(type="commit", id=oid),
                    at=committed_at,
                    kind="commit",
                    title=subject,
                    href=f"/commit/{oid}",
                    actor=actor,
                    clumping=False,
                    detail={
                        "short_id": short_commit(oid),
                        "authored_at": format_utc_timestamp(authored_at),
                        "is_merge": len(parents) > 1,
                    },
                    tie_key=oid,
                    commit_oid=oid,
                    parent_ids=parents,
                    on_default_branch=on_default,
                )
            )

        return UpdateSourceResult(
            coverage=SourceCoverage(
                id=self.id,
                state="ready",
                covers_since=None
                if covers_since_ts is None
                else format_utc_timestamp(covers_since_ts),
                reason="shallow" if (is_shallow and not truncated) else None,
            ),
            changes=tuple(changes),
            truncated=truncated,
            token=source_token,
            oldest_kept_ts=oldest_kept_ts,
        )

    async def _stream_commits(
        self,
        location: GitLocation,
        *,
        stdin_revisions: Sequence[str],
        query: UpdateSourceRequest,
        boundary: frozenset[str] | None,
    ) -> tuple[
        list[tuple[str, tuple[str, ...], int, int, str, str, str]],
        bool,
        int | None,
        int | None,
    ]:
        cap = self._commits_cap
        args = [
            *_mailmap_args(location),
            "log",
            *GIT_NO_DRIVER_ARGS,
            "-z",
            f"-n{cap + 1}",
            *_time_range_args(query, for_commits=True),
            f"--format={_UPDATES_LOG_FORMAT}",
            "--stdin",
        ]
        stdin_payload = ("\n".join(stdin_revisions) + "\n").encode("ascii")

        kept: list[tuple[str, tuple[str, ...], int, int, str, str, str]] = []
        truncated = False
        oldest_kept_ts: int | None = None
        min_boundary_ts: int | None = None
        stopped_early = False

        def on_record(raw_record: bytes) -> bool:
            nonlocal truncated, oldest_kept_ts, min_boundary_ts
            text = raw_record.decode("utf-8", errors="replace")
            fields = text.split(_FIELD_SEP, _UPDATES_LOG_FIELD_COUNT - 1)
            if len(fields) != _UPDATES_LOG_FIELD_COUNT:
                return False
            oid, parents_raw, authored_raw, committed_raw, author_name, author_email, subject = (
                fields
            )
            if not is_full_revision(oid):
                return False
            committed_at = _parse_git_timestamp(committed_raw)
            if committed_at is None:
                return False
            authored_at = _parse_git_timestamp(authored_raw)
            if authored_at is None:
                authored_at = committed_at

            if (
                boundary
                and oid in boundary
                and (min_boundary_ts is None or committed_at < min_boundary_ts)
            ):
                min_boundary_ts = committed_at

            if not _in_commits_bounds(committed_at, query):
                return False

            if len(kept) >= cap:
                truncated = True
                return True

            parents = tuple(p for p in parents_raw.split(" ") if is_full_revision(p))
            kept.append(
                (oid, parents, authored_at, committed_at, author_name, author_email, subject)
            )
            if oldest_kept_ts is None or committed_at < oldest_kept_ts:
                oldest_kept_ts = committed_at
            return False

        proc = await spawn_git_at(args, location, pipe_stdin=True)
        returncode = 0
        stderr = b""
        stderr_task = asyncio.create_task(_read_stderr(proc.stderr))
        stdin_task = asyncio.create_task(_write_stdin(proc.stdin, stdin_payload))
        try:
            async with asyncio.timeout(GIT_SUBPROCESS_TIMEOUT_S):
                assert proc.stdout is not None
                pending = bytearray()
                while chunk := await proc.stdout.read(_STREAM_CHUNK_BYTES):
                    start = 0
                    while True:
                        nul = chunk.find(b"\x00", start)
                        if nul == -1:
                            tail = chunk[start:]
                            if len(pending) + len(tail) > _MAX_RECORD_BYTES:
                                raise GitOutputTooLargeError(
                                    "git log commit record exceeded safety limit"
                                )
                            pending.extend(tail)
                            break
                        if pending:
                            if len(pending) + (nul - start) > _MAX_RECORD_BYTES:
                                raise GitOutputTooLargeError(
                                    "git log commit record exceeded safety limit"
                                )
                            pending.extend(chunk[start:nul])
                            token = bytes(pending)
                            pending.clear()
                        else:
                            token = chunk[start:nul]
                        start = nul + 1
                        if token and on_record(token):
                            stopped_early = True
                            break
                    if stopped_early:
                        break
                if not stopped_early and pending:
                    if on_record(bytes(pending)):
                        stopped_early = True
                    pending.clear()
                if not stopped_early:
                    await stdin_task
                    returncode = await proc.wait()
                    stderr = await stderr_task
        except TimeoutError:
            raise GitTimeoutError("git log timed out and was terminated") from None
        finally:
            await terminate_git_process(proc, preserve_error=True)
            for task in (stdin_task, stderr_task):
                if not task.done():
                    task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task

        if not stopped_early and returncode != 0:
            raise GitCommandError(args, returncode, stderr.decode("utf-8", errors="replace"))
        return kept, truncated, oldest_kept_ts, min_boundary_ts


class RefsUpdateSource:
    """Core Git tags and fallback non-default branch source backed by ``git for-each-ref``."""

    def __init__(self, *, refs_cap: int = UPDATES_REFS_CAP) -> None:
        self._refs_cap = max(1, refs_cap)

    @property
    def id(self) -> str:
        return "refs"

    @property
    def kinds(self) -> frozenset[str]:
        return frozenset({"tag-created", "ref-moved"})

    async def read(self, query: UpdateSourceRequest) -> UpdateSourceResult:
        location = query.location
        context = query.repo_context
        if location is None or context is None:
            return UpdateSourceResult(
                coverage=SourceCoverage(id=self.id, state="unsupported", reason="not_a_repo")
            )

        raw = await run_git_at(
            [
                *_mailmap_args(location),
                "for-each-ref",
                "--sort=-creatordate",
                f"--format={_REFS_FORMAT}",
                *PUBLIC_REF_NAMESPACES,
            ],
            location,
        )

        tags: list[tuple[str, str, bool, int, Actor | None]] = []
        local_branches: list[tuple[str, str, str, int, Actor | None]] = []
        origin_branches: list[tuple[str, str, str, int, Actor | None]] = []
        other_remote_branches: list[tuple[str, str, str, int, Actor | None]] = []
        origin_head_target: str | None = None
        ref_fingerprints: list[tuple[str, str, int]] = []

        for line in raw.decode("utf-8", errors="replace").splitlines():
            parts = line.split(_FIELD_SEP)
            if len(parts) != _REFS_FIELD_COUNT:
                continue
            (
                full_name,
                obj_type,
                peeled_type,
                obj_name,
                peeled_oid,
                creator_raw,
                tagger_name,
                tagger_email,
                author_name,
                author_email,
                committer_name,
                committer_email,
                symref,
            ) = parts
            if symref:
                if full_name == "refs/remotes/origin/HEAD" and symref.startswith(
                    "refs/remotes/origin/"
                ):
                    origin_head_target = symref.removeprefix("refs/remotes/origin/")
                continue

            revision = peeled_oid or obj_name
            if not is_full_revision(revision):
                continue
            creator_ts = _parse_git_timestamp(creator_raw)
            if creator_ts is None:
                continue
            ref_fingerprints.append((full_name, revision, creator_ts))

            is_commit_target = (peeled_type == "commit") if peeled_oid else (obj_type == "commit")

            if tagger_name.strip() or tagger_email.strip():
                actor = _make_git_actor(tagger_name, tagger_email)
            elif author_name.strip() or author_email.strip():
                actor = _make_git_actor(author_name, author_email)
            else:
                actor = _make_git_actor(committer_name, committer_email)

            if full_name.startswith("refs/tags/"):
                tag_name = full_name.removeprefix("refs/tags/")
                if tag_name:
                    tags.append((tag_name, revision, is_commit_target, creator_ts, actor))
            elif full_name.startswith("refs/heads/"):
                branch_name = full_name.removeprefix("refs/heads/")
                if branch_name:
                    local_branches.append((branch_name, full_name, revision, creator_ts, actor))
            elif full_name.startswith("refs/remotes/origin/"):
                branch_name = full_name.removeprefix("refs/remotes/origin/")
                if branch_name:
                    origin_branches.append(
                        (branch_name, f"refs/heads/{branch_name}", revision, creator_ts, actor)
                    )
            elif full_name.startswith("refs/remotes/"):
                branch_name = full_name.removeprefix("refs/remotes/")
                if branch_name:
                    other_remote_branches.append(
                        (branch_name, full_name, revision, creator_ts, actor)
                    )

        chosen_branches = (
            local_branches
            if local_branches
            else origin_branches
            if origin_branches
            else other_remote_branches
        )
        branch_names = {name for name, _ref_id, _oid, _ts, _actor in chosen_branches}

        default_branch = query.default_branch
        if default_branch is None:
            if origin_head_target and origin_head_target in branch_names:
                default_branch = origin_head_target
            else:
                for trunk in _DEFAULT_TRUNK_NAMES:
                    if trunk in branch_names:
                        default_branch = trunk
                        break
            if default_branch is None and query.served_ref and query.served_ref in branch_names:
                default_branch = query.served_ref
            if default_branch is None and chosen_branches:
                default_branch = chosen_branches[0][0]

        candidates: list[UpdateChange] = []
        for tag_name, revision, is_commit_target, creator_ts, actor in tags:
            if not _in_time_bounds(creator_ts, query):
                continue
            ref_id = f"refs/tags/{tag_name}"
            candidates.append(
                UpdateChange(
                    source_id=self.id,
                    subject=Reference(type="ref", id=ref_id),
                    at=creator_ts,
                    kind="tag-created",
                    title=tag_name,
                    href=f"/commit/{revision}" if is_commit_target else "/view/",
                    actor=actor,
                    clumping=False,
                    detail={
                        "ref": ref_id,
                        "tag_name": tag_name,
                        "oid": revision,
                        "short_id": short_commit(revision),
                    },
                    tie_key=f"tag:{tag_name}:{revision}",
                    tag_name=tag_name,
                )
            )

        for branch_name, ref_id, revision, creator_ts, actor in chosen_branches:
            if branch_name == default_branch:
                continue
            if not _in_time_bounds(creator_ts, query):
                continue
            candidates.append(
                UpdateChange(
                    source_id=self.id,
                    subject=Reference(type="ref", id=ref_id),
                    at=creator_ts,
                    kind="ref-moved",
                    title=branch_name,
                    href=f"/commit/{revision}",
                    actor=actor,
                    clumping=False,
                    detail={
                        "ref": ref_id,
                        "branch": branch_name,
                        "oid": revision,
                        "short_id": short_commit(revision),
                    },
                    tie_key=f"branch:{branch_name}:{revision}",
                    head_ref=branch_name,
                )
            )

        # Deterministic newest-first ordering before capping.
        candidates.sort(key=lambda c: (-c.at, c.kind, c.subject.id, c.tie_key))
        truncated = len(candidates) > self._refs_cap
        kept = tuple(candidates[: self._refs_cap])
        covers_since: str | None = None
        if truncated and kept:
            covers_since = format_utc_timestamp(min(c.at for c in kept))

        ref_digest = hashlib.sha256()
        ref_digest.update(b"refs-v1")
        for ref_name, ref_oid, ref_ts in sorted(ref_fingerprints):
            ref_digest.update(f"\0{ref_name}\x1f{ref_oid}\x1f{ref_ts}".encode())

        return UpdateSourceResult(
            coverage=SourceCoverage(id=self.id, state="ready", covers_since=covers_since),
            changes=kept,
            truncated=truncated,
            token=ref_digest.hexdigest()[:16],
        )


def core_update_sources() -> tuple[UpdateSource, ...]:
    """Return the built-in core Git activity sources in canonical order."""
    return (CommitsUpdateSource(), RefsUpdateSource())


__all__ = [
    "CommitsUpdateSource",
    "RefsUpdateSource",
    "core_update_sources",
    "resolve_default_branch",
]
