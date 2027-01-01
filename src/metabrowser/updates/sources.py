"""Core read-only Git activity sources (``commits`` and ``refs``) for ``GET /api/updates``.

Every subprocess runs through :func:`~metabrowser.git.process.run_git_at` using only commands permitted by
``_STORE_READ_COMMANDS`` (``log``, ``for-each-ref``, ``rev-list``, ``rev-parse``), so
both local checkouts (including linked worktrees) and bare
:class:`~metabrowser.git.process.RepositoryStoreTarget` mirrors work identically under
``LC_ALL=C`` with mailmap disabled and zero reflog dependency.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from metabrowser.commit_ids import short_commit
from metabrowser.git import shallow
from metabrowser.git.history import current_history_scope
from metabrowser.git.log import PUBLIC_REF_NAMESPACES
from metabrowser.git.process import (
    GIT_DISABLE_MAILMAP_ARGS,
    GIT_NO_DRIVER_ARGS,
    GitError,
    GitLocation,
    GitOutputCutError,
    GitOutputTooLargeError,
    RepositoryStoreTarget,
    failure_detail,
    read_chunk_bytes,
    run_git_at,
)
from metabrowser.git.pulse import contributor_id_for, is_bot_author
from metabrowser.git.wire import is_full_revision
from metabrowser.objects.common import Actor, Reference, format_utc_timestamp
from metabrowser.settings import (
    PULSE_MAX_COMMITS,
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
from metabrowser.updates.subsumption import squash_pull_number

log = logging.getLogger(__name__)

_FIELD_SEP: Final = "\x1f"
_MAX_RECORD_BYTES: Final = 1024 * 1024
_MAX_UTC_EPOCH: Final[int] = 253_402_300_799
_DEFAULT_TRUNK_NAMES: Final[tuple[str, ...]] = ("main", "master")

# Names and subjects can both contain \x1f. Separate each field with NUL and let
# Git's -z terminate the final field, including an empty subject.
_UPDATES_LOG_FIELDS: Final = ("%H", "%P", "%at", "%ct", "%an", "%ae", "%s")
_UPDATES_LOG_FORMAT: Final = "%x00".join(_UPDATES_LOG_FIELDS)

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


def _time_range_args(query: UpdateSourceRequest) -> list[str]:
    args: list[str] = []
    if query.since_s is not None:
        # --since prunes an old commit's ancestors, which may have newer clocks.
        args.append(f"--since-as-filter=@{query.since_s}")
    if query.until_s is not None:
        args.append(f"--until=@{query.until_s - 1}")
    elif query.window is not UpdatesWindow.all:
        args.append(f"--until=@{query.now_s}")
    return args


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
) -> frozenset[str] | None:
    """Return the default branch's first-parent OIDs, or None if the probe failed."""
    args = [
        *_mailmap_args(location),
        "rev-list",
        "--first-parent",
        f"-n{cap + 1}",
        *_time_range_args(query),
        tip_oid,
    ]
    try:
        raw = await run_git_at(args, location)
    except GitError as exc:
        log.debug("default branch rev-list failed: %s", failure_detail(exc))
        return None
    return frozenset(
        line
        for line in raw.decode("ascii", errors="replace").splitlines()
        if is_full_revision(line)
    )


@dataclass(frozen=True, slots=True)
class _Commit:
    oid: str
    parents: tuple[str, ...]
    authored_at: int
    at: int
    name: str
    email: str
    title: str

    def change(self, default_oids: frozenset[str]) -> UpdateChange:
        return UpdateChange(
            source_id="commits",
            subject=Reference(type="commit", id=self.oid),
            at=self.at,
            kind="commit",
            title=self.title,
            href=f"/commit/{self.oid}",
            actor=_make_git_actor(self.name, self.email),
            detail={
                "short_id": short_commit(self.oid),
                "authored_at": format_utc_timestamp(self.authored_at),
                "is_merge": len(self.parents) > 1,
            },
            tie_key=self.oid,
            commit_oid=self.oid,
            parent_ids=self.parents,
            on_default_branch=self.oid in default_oids,
        )

    def row_key(self) -> tuple[str, str, str]:
        stamp = format_utc_timestamp(self.at)
        return stamp, "event", f"commit/{self.oid}/commit@{stamp}"


@dataclass(frozen=True, slots=True)
class CommitIndex:
    """One sorted, pinned walk shared only by slices of this composition."""

    commits: tuple[_Commit, ...]
    default_oids: frozenset[str]
    memoizable: bool
    cap: int
    token: str
    reason: str | None
    shallow_since: int | None

    def page(self, start: int) -> CommitPage:
        stop = start + self.cap
        selected = self.commits[start:stop]
        more = stop < len(self.commits)
        limited = self.reason == "history_limit"
        covers = None if limited else self.shallow_since
        if more and not limited:
            # A split second cannot promise coverage for the whole second.
            oldest = selected[-1].at
            if self.commits[stop].at == oldest:
                oldest += 1
            covers = max(covers or 0, oldest) if oldest <= _MAX_UTC_EPOCH else None
        return CommitPage(
            coverage=SourceCoverage(
                id="commits",
                state="ready",
                covers_since=None if covers is None else format_utc_timestamp(covers),
                reason=self.reason,
            ),
            changes=tuple(c.change(self.default_oids) for c in selected),
            token=self.token,
            memoizable=self.memoizable,
            truncated=more or self.reason is not None,
            upper=self.commits[start - 1].row_key() if 0 < start <= len(self.commits) else None,
            lower=selected[-1].row_key() if more else None,
            next_offset=stop if more else None,
            index=self,
            start=start,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class CommitPage(UpdateSourceResult):
    """A disjoint slice of the ordered walk and evidence for cross-slice merges."""

    upper: tuple[str, str, str] | None
    lower: tuple[str, str, str] | None
    next_offset: int | None
    index: CommitIndex
    start: int

    @property
    def has_outside(self) -> bool:
        return len(self.changes) < len(self.index.commits)

    def pairing_context(self, changes: Sequence[UpdateChange]) -> list[UpdateChange]:
        """Include only commits that could pair with a merge elsewhere in this feed."""
        merges = [c for c in changes if c.kind == "merged"]
        if not merges:
            return []
        explicit = {c.merge_commit_oid for c in merges if c.merge_commit_oid}
        heads = {c.pull_head_oid for c in merges if c.pull_head_oid}
        pulls = {
            str(c.pull_number) if c.pull_number is not None else c.subject.id
            for c in merges
            if c.subject.type == "pull-request"
        }
        stop = self.start + len(self.changes)
        return [
            c.change(self.index.default_oids)
            for i, c in enumerate(self.index.commits)
            if not self.start <= i < stop
            if c.oid in explicit
            or (len(c.parents) >= 2 and c.parents[1] in heads)
            or (c.oid in self.index.default_oids and squash_pull_number(c.title) in pulls)
        ]


def _parse_commits(raw: bytes, query: UpdateSourceRequest, byte_limit: int) -> list[_Commit]:
    """Keep whole records in the budget regardless of where Git's pipe reads split."""
    commits: list[_Commit] = []
    start = 0
    end = min(len(raw), byte_limit)
    while start < end:
        pos = start
        for _ in _UPDATES_LOG_FIELDS:
            nul = raw.find(b"\0", pos, end)
            if nul == -1:
                if len(raw) > byte_limit:
                    return commits
                raise GitError("incomplete commit record")
            pos = nul + 1
        if pos - start - 1 > _MAX_RECORD_BYTES:
            raise GitOutputTooLargeError("git log commit record exceeded safety limit")
        fields = raw[start : pos - 1].decode("utf-8", errors="replace").split("\0")
        start = pos
        oid, parents, authored, committed, name, email, title = fields
        at = _parse_git_timestamp(committed)
        if at is None or not is_full_revision(oid):
            raise GitError("invalid commit record")
        if _in_time_bounds(at, query):
            authored_at = _parse_git_timestamp(authored)
            commits.append(
                _Commit(
                    oid,
                    tuple(parents.split()),
                    at if authored_at is None else authored_at,
                    at,
                    name,
                    email,
                    title,
                )
            )
    return commits


def _trace_first_parent_oids(
    tip_oid: str, commits: Sequence[_Commit], *, require_complete: bool
) -> frozenset[str] | None:
    parents = {c.oid: c.parents for c in commits}
    spine: set[str] = set()
    cursor = tip_oid
    while cursor not in spine:
        if cursor not in parents:
            # Only squash pairing needs Git to look beyond a gap. An excluded
            # parent can still have an in-window ancestor with a newer clock.
            if require_complete:
                return None
            break
        spine.add(cursor)
        if not parents[cursor]:
            break
        cursor = parents[cursor][0]
    return frozenset(spine)


class CommitsUpdateSource:
    """Index a bounded, pinned Git walk and materialize one ordered slice."""

    def __init__(
        self, *, commits_cap: int = UPDATES_COMMITS_CAP, index_cap: int = PULSE_MAX_COMMITS
    ) -> None:
        self._commits_cap = max(1, commits_cap)
        self._index_cap = min(PULSE_MAX_COMMITS, max(1, index_cap))

    @property
    def id(self) -> str:
        return "commits"

    @property
    def kinds(self) -> frozenset[str]:
        return frozenset({"commit"})

    async def read(
        self, query: UpdateSourceRequest, *, needs_squash_pairing: bool = True
    ) -> UpdateSourceResult:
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

        default_branch = query.default_branch
        default_tip = query.default_branch_tip
        if default_tip is None and default_branch is None:
            default_branch, default_tip = await resolve_default_branch(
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

        common_dir = await _resolve_common_git_dir(location)
        boundary = (
            await asyncio.to_thread(shallow.read_boundary, common_dir)
            if common_dir
            else frozenset()
        )
        # The runner checks its hard cap before calling stop_when. Reserve the
        # crossing read so a long walk returns a usable prefix within that cap.
        byte_limit = location.read_policy.max_bytes - read_chunk_bytes()
        seen = 0

        def past_budget(chunk: bytes) -> bool:
            nonlocal seen
            seen += len(chunk)
            return seen > byte_limit

        try:
            raw = await run_git_at(
                [
                    *_mailmap_args(location),
                    "log",
                    *GIT_NO_DRIVER_ARGS,
                    "-z",
                    f"-n{self._index_cap + 1}",
                    *_time_range_args(query),
                    f"--format={_UPDATES_LOG_FORMAT}",
                    "--stdin",
                ],
                location,
                stdin_bytes=("\n".join(stdin_revisions) + "\n").encode("ascii"),
                stop_when=past_budget,
            )
        except GitOutputCutError as cut:
            raw = cut.prefix
        commits = await asyncio.to_thread(_parse_commits, raw, query, byte_limit)
        limited = len(raw) > byte_limit
        del raw
        if len(commits) > self._index_cap:
            limited = True
            commits.pop()
        is_shallow = boundary is None or bool(boundary)
        shallow_since = await _probe_shallow_since(location, boundary) if boundary else None

        default_oids: frozenset[str] | None = frozenset()
        if default_tip is not None and commits:
            spine = await asyncio.to_thread(
                _trace_first_parent_oids,
                default_tip,
                commits,
                require_complete=needs_squash_pairing,
            )
            default_oids = (
                spine
                if spine is not None
                else await _default_branch_first_parent_oids(
                    location,
                    tip_oid=default_tip,
                    query=query,
                    cap=self._index_cap,
                )
            )
        reason = "history_limit" if limited else "shallow" if is_shallow else None
        return await asyncio.to_thread(
            self._first_page,
            commits,
            query,
            default_branch,
            default_oids,
            source_token,
            reason,
            shallow_since,
        )

    def _first_page(
        self,
        commits: list[_Commit],
        query: UpdateSourceRequest,
        default_branch: str | None,
        default_oids: frozenset[str] | None,
        token: str,
        reason: str | None,
        shallow_since: int | None,
    ) -> CommitPage:
        # Git traversal and clock order can disagree arbitrarily. Sort before
        # applying the display cap or any continuation.
        commits.sort(key=lambda c: (c.at, c.oid), reverse=True)
        start = query.commit_offset
        if query.item_commit_oid is not None:
            start = next((i for i, c in enumerate(commits) if c.oid == query.item_commit_oid), 0)
        # A failed probe leaves commits usable without squash pairing. Allow
        # the next request to retry instead of caching that fallback.
        spine = default_oids or frozenset()
        if len(commits) > self._commits_cap or start or reason:
            # A branch retarget, graft, or recovered first-parent probe can
            # change which commits a PR absorbs without changing the walk's IDs.
            digest = hashlib.sha256((default_branch or "").encode("utf-8"))
            for commit in commits:
                digest.update(b"\0+" if commit.oid in spine else b"\0-")
                digest.update(" ".join((commit.oid, *commit.parents)).encode("ascii"))
            token = f"{token}:{self._commits_cap}:{reason}:{digest.hexdigest()}"
        return CommitIndex(
            commits=tuple(commits),
            default_oids=spine,
            memoizable=default_oids is not None,
            cap=self._commits_cap,
            token=token,
            reason=reason,
            shallow_since=shallow_since,
        ).page(start)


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
