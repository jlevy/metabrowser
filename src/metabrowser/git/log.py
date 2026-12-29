"""``git log`` record format, output parsing, refs, and the history summary.

Output format
-------------

Records are NUL-separated (``-z``) and fields within a record are
separated by ``US`` (0x1f). Two properties make this parseable without
ambiguity:

* ``-z`` terminates each commit record with NUL, and NUL cannot occur in
  any field git emits here, so record framing is exact.
* ``%s`` (the subject) is last in the record and is single-line by
  construction. Splitting a record on ``US`` with a bounded ``maxsplit``
  therefore leaves any stray separator byte harmlessly inside the
  subject rather than shifting every subsequent field.

VS Code's git extension uses ``%n`` between fields and takes "everything
after field seven" as the message. That works because the message is
last, but it cannot carry a single-line field after a multi-line one.
Using an explicit separator keeps the record extensible.

Ordering
--------

The history walk in :mod:`metabrowser.git.history` runs ``--date-order``:
no parent before all of its children, otherwise newest first. That is what
makes paging sound — lane state at the end of one page is exactly the lane
state at the start of the next — and every measured history shape matched
one ``git rev-list --date-order`` walk (``explorations/git-history/README.md``).
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from metabrowser.git.process import GitLocation, as_location, run_git_at
from metabrowser.git.wire import (
    GitAuthor,
    GitCommit,
    GitRef,
    contributor_id_for,
    is_full_revision,
)

# Field separator inside one commit record. Chosen from the C0 separator
# block, which git never emits itself in these fields.
_FIELD_SEP = "\x1f"

# The namespaces history shows: branches, remote-tracking branches, and tags.
PUBLIC_REF_NAMESPACES = ("refs/heads", "refs/remotes", "refs/tags")

# Field order in LOG_FORMAT. The subject is last on purpose; see the
# module docstring.
LOG_FORMAT = _FIELD_SEP.join(
    ["%H", "%h", "%an", "%ae", "%at", "%ct", "%P", "%D", "%s"],
)
_LOG_FIELD_COUNT = 9


# The names a repository gives its trunk, and the remotes whose copies of
# it count as trunk too. Whichever of these exist are always in scope: a
# graph that cannot show the branch you merge into is not showing you the
# repository. Remote forms are derived rather than spelled out, so adding
# a remote is a one-word change.
TRUNK_BRANCH_NAMES = ("main", "master")
TRUNK_REMOTES = ("origin",)


def trunk_refs() -> tuple[str, ...]:
    """Local trunk names followed by their remote-tracking forms."""
    remote_forms = tuple(
        f"{remote}/{name}" for remote in TRUNK_REMOTES for name in TRUNK_BRANCH_NAMES
    )
    return (*TRUNK_BRANCH_NAMES, *remote_forms)


def is_trunk_ref(name: str, kind: str) -> bool:
    """Whether a short ref name is the branch the repository merges into.

    Tags are never trunk however they are named; a tag called ``main``
    is still a tag. Remote-tracking forms count too, so a clone whose
    local branch is something else still shows its remote trunk as
    trunk.
    """
    if kind == "tag":
        return False
    return name in trunk_refs()


def parse_decoration(decoration: str, revision: str) -> list[GitRef]:
    """Parse a ``%D`` decoration string into refs.

    The raw form is comma-separated, e.g.::

        HEAD -> refs/heads/feature, tag: refs/tags/v1.0, refs/heads/main

    ``HEAD`` appears three ways and each means something different: as
    ``HEAD -> <ref>`` when on a branch, as a bare ``HEAD`` when detached,
    and absent otherwise. Only the arrow form marks a real ref as
    current; a bare ``HEAD`` is not a ref the panel can badge, so it is
    dropped and the detached state is carried by
    :class:`~metabrowser.git.wire.GitHead` instead.
    """
    refs: list[GitRef] = []
    for raw_part in decoration.split(","):
        part = raw_part.strip()
        if not part:
            continue

        is_head = False
        if part.startswith("HEAD -> "):
            part = part[len("HEAD -> ") :].strip()
            is_head = True
        elif part == "HEAD":
            # Detached HEAD marker, not a ref. GitHead carries this.
            continue

        ref = _ref_from_full_name(part, revision)
        if ref is None:
            continue
        if is_head:
            ref["is_head"] = True
        if is_trunk_ref(ref["name"], ref["kind"]):
            ref["is_trunk"] = True
        refs.append(ref)

    refs.sort(key=_ref_sort_key)
    return refs


def _ref_from_full_name(full_name: str, revision: str) -> GitRef | None:
    """Build a :class:`GitRef` from a full refname, or ``None`` if unknown.

    Unrecognized namespaces — ``refs/stash``, ``refs/notes/*``,
    ``refs/pull/*`` from a fetch refspec, and anything a tool invented —
    are dropped rather than guessed at. They are not branches, and
    badging them as such would be wrong.
    """
    if full_name.startswith("tag: "):
        full_name = full_name[len("tag: ") :].strip()

    if full_name.startswith("refs/heads/"):
        return GitRef(
            id=full_name,
            name=full_name[len("refs/heads/") :],
            kind="branch",
            revision=revision,
        )
    if full_name.startswith("refs/tags/"):
        return GitRef(
            id=full_name,
            name=full_name[len("refs/tags/") :],
            kind="tag",
            revision=revision,
        )
    if full_name.startswith("refs/remotes/"):
        short = full_name[len("refs/remotes/") :]
        remote, _, _rest = short.partition("/")
        return GitRef(
            id=full_name,
            name=short,
            kind="remote",
            revision=revision,
            remote=remote,
        )
    return None


def _ref_sort_key(ref: GitRef) -> tuple[int, str]:
    """Display order: current branch, other branches, remotes, tags.

    This is VS Code's precedence (``compareHistoryItemRefs`` in
    ``scmHistory.ts``) reduced to the ref kinds this feature has. The name
    is the tiebreak so a row's badges do not reorder between requests.
    """
    if ref.get("is_head"):
        order = 0
    elif ref["kind"] == "branch":
        order = 1
    elif ref["kind"] == "remote":
        order = 2
    else:
        order = 3
    return (order, ref.get("name", ""))


def _parse_commit_record(record: str) -> GitCommit | None:
    """Parse one NUL-delimited record, or ``None`` if it is not one.

    A record that does not carry the expected field count is skipped
    rather than raising: the alternative is that one malformed commit
    (or a git version emitting an unexpected extra field) blanks the
    whole panel.
    """
    fields = record.split(_FIELD_SEP, _LOG_FIELD_COUNT - 1)
    if len(fields) != _LOG_FIELD_COUNT:
        return None

    (
        revision,
        short_id,
        author_name,
        author_email,
        authored,
        committed,
        parents,
        decoration,
        subj,
    ) = fields
    if not is_full_revision(revision):
        return None

    parent_ids = [p for p in parents.split(" ") if is_full_revision(p)]

    commit = GitCommit(
        id=revision,
        short_id=short_id,
        parent_ids=parent_ids,
        author=GitAuthor(
            name=author_name,
            email=author_email,
            contributor_id=contributor_id_for(author_name, author_email),
        ),
        authored_at=parse_epoch(authored),
        committed_at=parse_epoch(committed),
        subject=subj,
    )
    refs = parse_decoration(decoration, revision)
    if refs:
        commit["refs"] = refs
    return commit


def parse_epoch(raw: str) -> float:
    """Parse a ``%at``/``%ct`` epoch field, tolerating a malformed value.

    A commit with an unparseable date still belongs in the graph — its
    topology is what the layout runs on — so this degrades to 0.0 rather
    than dropping the row.
    """
    try:
        return float(raw)
    except ValueError:
        return 0.0


def parse_log_output(raw: bytes) -> list[GitCommit]:
    """Parse the full ``git log -z`` byte stream into commits.

    Decoding is ``utf-8`` with replacement. Author names and subjects are
    whatever bytes the committer's terminal produced and are not
    guaranteed to be valid UTF-8; a mojibake author name is a far better
    outcome than a 500 on one bad commit in the history.
    """
    text = raw.decode("utf-8", errors="replace")
    commits: list[GitCommit] = []
    for record in text.split("\0"):
        if not record:
            continue
        commit = _parse_commit_record(record)
        if commit is not None:
            commits.append(commit)
    return commits


async def read_refs(
    served_root: Path | GitLocation, *, head_ref: str | None = None
) -> list[GitRef]:
    """List every branch, remote branch, and tag with its target commit.

    ``for-each-ref`` rather than ``branch``/``tag``: it emits full
    refnames and dereferenced targets in one pass, and ``%(objectname)``
    on a ``refs/tags/*`` entry with ``^{}`` appended resolves an annotated
    tag through to the commit it tags — a badge must point at a commit in
    the graph, not at the tag object.

    ``head_ref`` is the symbolic ref discovered with the repository
    context. Passing it into this single ref walk avoids another process
    while still marking the checked-out branch for client lane colors.
    A pinned revision is detached, so callers pass ``None`` and no ref
    is marked current.
    """
    location = as_location(served_root)
    raw = await run_git_at(
        [
            "for-each-ref",
            "--format=%(refname)\x1f%(objectname)\x1f%(*objectname)",
            *PUBLIC_REF_NAMESPACES,
        ],
        location,
    )

    refs: list[GitRef] = []
    for line in raw.decode("utf-8", errors="replace").splitlines():
        parts = line.split(_FIELD_SEP)
        if len(parts) != 3:
            continue
        full_name, object_name, peeled = parts
        # `*objectname` is populated only for annotated tags; for
        # everything else it is empty and the object name is already the
        # commit.
        revision = peeled or object_name
        if not is_full_revision(revision):
            continue
        ref = _ref_from_full_name(full_name, revision)
        if ref is not None:
            if full_name == head_ref:
                ref["is_head"] = True
            # The same definition the history's badges carry, so a ref is trunk in
            # every answer that names it or in none.
            if is_trunk_ref(ref["name"], ref["kind"]):
                ref["is_trunk"] = True
            refs.append(ref)

    refs.sort(key=_ref_sort_key)
    return refs


async def read_history_summary(
    served_root: Path | GitLocation,
    *,
    revisions: Sequence[str],
) -> tuple[int, float | None]:
    """Total commits in scope, and the oldest root commit's committer date.

    Backs the panel's header tally. *revisions* are the scope's resolved commit IDs, the
    same ones the log walks, so the tally counts what the list shows. They go on standard
    input, as the log's do: a repository with thousands of refs must not become thousands
    of argv entries. ``--all`` would stand in for them, but it also adds the ``HEAD`` of
    every other worktree, which the log does not walk and the ref state does not cover
    (review C of #368, C2).

    Both commands walk the graph without touching trees or diffs, so the
    cost is one traversal, bounded by the shared subprocess timeout. An
    empty scope is an unborn branch: zero commits, no first date.
    """
    location = as_location(served_root)
    if not revisions:
        return 0, None
    selector = ("\n".join(revisions) + "\n").encode("ascii")
    raw_count = await run_git_at(["rev-list", "--count", "--stdin"], location, stdin_bytes=selector)
    commit_count = int(raw_count.decode("ascii", errors="replace").strip() or "0")

    # One "commit <sha>" line and one "%ct" line per root commit. A scope
    # can have several roots (orphan branches, grafted history); the
    # repository's age is the oldest of them.
    raw_roots = await run_git_at(
        ["rev-list", "--max-parents=0", "--format=%ct", "--stdin"],
        location,
        stdin_bytes=selector,
    )
    timestamps = [
        float(line)
        for line in raw_roots.decode("ascii", errors="replace").splitlines()
        if line.isdigit()
    ]
    return commit_count, (min(timestamps) if timestamps else None)


__all__ = [
    "PUBLIC_REF_NAMESPACES",
    "parse_decoration",
    "parse_epoch",
    "TRUNK_BRANCH_NAMES",
    "TRUNK_REMOTES",
    "parse_log_output",
    "is_trunk_ref",
    "read_history_summary",
    "trunk_refs",
    "read_refs",
]
