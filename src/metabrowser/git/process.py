"""Bounded ``git`` subprocess execution.

The one place that starts a ``git`` process for serving, reading a store,
and acquisition. The only other is ``build_version.py``, which asks a
source checkout for its version once per process and never reads a
served repository; ``tests/test_git_arch_doc.py`` holds that list.
Every ``/api/git/`` handler runs on a request path, so each invocation is
bounded on both axes that can hurt the server: wall clock, and how much
output we are willing to buffer.

Three properties are deliberate:

* **Fixed argument vectors, never a shell.** Callers pass a list; nothing
  is interpolated into a command string. Combined with the revision
  validation in :mod:`metabrowser.git.wire`, a caller-supplied value can
  never become an option or a second command.
* **Incremental capped reads.** ``communicate()`` would buffer the whole
  stream before any size check could run, so a pathological repository
  would already have cost the memory by the time we noticed. Reading in
  chunks lets the cap fire while the output is still small.
* **stderr never reaches the client.** Git writes absolute local paths
  into its error text. It is logged and dropped; the caller gets a typed
  error instead. Where it is logged, it is logged through :func:`loggable`:
  part of it is whatever an origin sent, and a log goes to a terminal.

Acquisition reuses this runner. Named policies add ``stdin=DEVNULL``,
umask ``077``, isolated Git configuration, and ``GIT_NO_LAZY_FETCH``;
``GitCommandTarget`` becomes ``--git-dir`` / ``--work-tree`` arguments
rather than environment overrides. Version detection lives here so the
acquisition floor has one parser.
"""

from __future__ import annotations

import asyncio
import contextlib
import errno
import hashlib
import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, Literal

from metabrowser import event_log, network_cause, server_timing
from metabrowser.content_errors import ContentReadError
from metabrowser.git import darwin_group
from metabrowser.git.children import child_pids, executable, prepare_child_listing
from metabrowser.settings import GIT_SUBPROCESS_MAX_BYTES, GIT_SUBPROCESS_TIMEOUT_S

if TYPE_CHECKING:
    from metabrowser.git.progress import GitProgress
    from metabrowser.tool_install import Remedy

log = logging.getLogger(__name__)

# Read granularity for the capped stdout drain. Large enough that a big
# log page is a handful of reads, small enough that the cap check fires
# well before the process can hand us an unbounded buffer.
_READ_CHUNK_BYTES = 64 * 1024


def read_chunk_bytes() -> int:
    """The most one read of a Git process's stdout holds, so how far past a cap the read
    that crosses it can reach."""
    return _READ_CHUNK_BYTES


# stderr is only ever logged, so it needs far less headroom than stdout.
# Git diagnostics are a few lines; anything beyond this is truncated.
_STDERR_MAX_BYTES = 64 * 1024

# Options applied to every invocation, before the subcommand:
#
# ``--no-optional-locks`` keeps a read from taking the index lock, so
# browsing history cannot contend with a git command the user is running
# in a terminal on the same repository.
#
# ``core.quotepath=false`` makes git emit UTF-8 paths directly instead of
# octal-escaping every non-ASCII byte, which would otherwise have to be
# unescaped in each parser.
GIT_COMMON_ARGS: tuple[str, ...] = ("--no-optional-locks", "-c", "core.quotepath=false")

# Store reads must not apply the operator's mailmap to acquired objects. Measured
# 2026-09-16 (explorations/repository-cache/README.md): with Git's defaults, history reads
# loaded ``HEAD:.mailmap``, and with lazy fetch off they printed an error and exited 0.
GIT_DISABLE_MAILMAP_ARGS: Final[tuple[str, ...]] = (
    "-c",
    "mailmap.blob=",
    "-c",
    "mailmap.file=",
)

# No read verifies a signature: ``log.showSignature`` makes ``log`` and ``show`` run the
# program ``gpg.program``, ``gpg.ssh.program``, or ``gpg.x509.program`` names for every
# signed commit, and print its lines into the output the parsers read, where a signed
# commit then vanished from the history and its commit view answered not found. The key is
# read from a repository's local configuration, which no policy isolates, so it is turned
# off on the command line for every location: a served folder's Commits tab, which runs
# under the reader's own configuration, and a store target, which can be a checkout's own
# Git directory. Reproduced 2026-11-18 with Git 2.50.1 (review A1 on #559): the program
# ran for ``/api/git/log`` and ``/api/git/commit/<oid>`` at both, and not with this.
GIT_NO_SIGNATURE_ARGS: Final[tuple[str, ...]] = ("-c", "log.showSignature=false")
# No read diffs a submodule's own files. ``diff.submodule=diff`` makes ``git diff -p`` diff
# each changed submodule in a child ``git diff`` in the submodule's Git directory, which
# honors that directory's configuration and ``info/attributes`` whatever the parent run
# passes, and caches a textconv driver's output there. Set on the command line, the value
# reaches that child too (``GIT_CONFIG_PARAMETERS``); ``short`` is Git's default, so a
# store Metabrowser made reads the same. Reproduced 2026-11-18 with Git 2.50.1 through a
# revision's comparison of a superproject, which ran the submodule's driver and wrote 19
# entries under ``.git/modules/sub`` (review B1 on #559).
GIT_NO_SUBMODULE_DIFF_ARGS: Final[tuple[str, ...]] = ("-c", "diff.submodule=short")
# No ``show`` or ``log`` reads its format from configuration. ``format.pretty`` names the
# format a ``show`` or ``log`` without one prints, and it can hold ``%G?``, which verifies
# a signature whatever ``log.showSignature`` says. ``medium`` is Git's default. Every such
# read passes a format of its own, so this changes nothing it prints. Reproduced
# 2026-11-18 with Git 2.50.1 (review C1 on #559): ``show -s`` ran ``gpg.program`` at a
# checkout's Git directory whose ``format.pretty`` was ``%G?``, and not with this.
GIT_NO_CONFIGURED_FORMAT_ARGS: Final[tuple[str, ...]] = ("-c", "format.pretty=medium")
# No read starts a program a checkout's configuration names for its index or its refs:
# ``core.fsmonitor`` runs when a read names an index path (``cat-file -p :<path>``), and a
# hook in ``core.hooksPath`` runs for a ref written. A store Metabrowser made sets
# neither. Reproduced with Git 2.50.1 in review C1 on #559, where each ran from a
# checkout's Git directory.
GIT_NO_HOOK_ARGS: Final[tuple[str, ...]] = (
    "-c",
    "core.fsmonitor=false",
    "-c",
    f"core.hooksPath={os.devnull}",
)
# What every ``diff``, ``show``, and ``log`` takes at a store target; see
# :attr:`GitLocation.diff_driver_args`.
GIT_NO_DRIVER_ARGS: Final[tuple[str, ...]] = ("--no-textconv", "--no-ext-diff")

# The wall-clock deadline of every Git process under ACQUISITION_POLICY: a first clone,
# and the fetches that update a store. A transfer that stalls once its connection is up
# is ended sooner, by the measured low-speed bound in cache/origin.py
# (HTTP_LOW_SPEED_TIME_S). This deadline ends what that bound cannot: an origin that
# holds a connection open by sending a little every half minute, and a child that would
# otherwise live forever. It also stops a first clone that is still making progress,
# and nothing refuses a clone for being too large to finish inside it: the free-space
# check (cache/free_space.py) refuses only what would not fit on the cache's volume.
# The 900 s value is the measurement-harness timeout in
# explorations/repository-cache/measure.py.
#
# First-clone throughput, full fetches of every branch and tag, in GitHub-reported
# kilobytes per second of wall clock. Measured 2026-09-23 on one macOS machine (Git
# 2.50.1, load average 36 to 103): flask 4,010, requests 5,160, mypy 3,500, and django
# 4,120 and 14,200 on two runs; the first 290 MB of torvalds/linux arrived at 1,820 KB/s
# of pack data. Measured 2026-11-02 on a home network (Git 2.50.1, load average 3 to 4):
# a 1.2 GB private repository, 1,222,854 KB reported, cloned in 185 s, which is
# 6,610 KB/s. With a pack 1.1 times its reported size (PACK_PER_REPORTED, beside those
# packs' measurements in cache/free_space.py), a first clone at the slowest rate reaches
# this deadline at about 1,489,000 KB reported; at the rate of 2026-11-02, whose pack
# was 1.0 times its size, at about 5,950,000 KB.
GIT_ACQUISITION_TIMEOUT_S: Final[float] = 900.0

# Acquisition security floor, frozen in git-version-gates.json. A version on a
# listed track must meet that track's patched release; a newer track must be at
# least newest_patched. Unparseable output is below every floor.
ACQUISITION_MINIMUM: Final[tuple[int, int, int]] = (2, 43, 7)
ACQUISITION_PATCHED_TRACKS: Final[dict[str, tuple[int, int, int]]] = {
    "2.43": (2, 43, 7),
    "2.44": (2, 44, 4),
    "2.45": (2, 45, 4),
    "2.46": (2, 46, 4),
    "2.47": (2, 47, 3),
    "2.48": (2, 48, 2),
    "2.49": (2, 49, 1),
    "2.50": (2, 50, 1),
}
ACQUISITION_NEWEST_PATCHED: Final[tuple[int, int, int]] = (2, 50, 1)
_GIT_VERSION = re.compile(r"^git version (\d+)\.(\d+)(?:\.(\d+))?")


@dataclass(frozen=True, slots=True)
class GitProcessPolicy:
    """Named bounds and isolation for one family of Git spawns."""

    name: str
    timeout_s: float
    max_bytes: int
    stdin: Literal["inherit", "devnull", "pipe"]
    # ``0o077`` for every spawn that writes a store: under umask ``022``, measured
    # 2026-09-16, Git wrote store files other users could read.
    child_umask: int | None
    isolate_user_config: bool
    no_lazy_fetch: bool
    ssh_batch: bool = False
    extra_env: Mapping[str, str] | None = None
    # Read a store's attributes from its empty tree, so no commit's ``.gitattributes``
    # reaches a read of it: Git 2.43 reads a bare repository's attributes from ``HEAD``,
    # which a fetch moves, and 2.50 reads no commit's; ``GIT_ATTR_SOURCE`` names the tree
    # on both. Applied to a spawn on a ``RepositoryStoreTarget``; a worktree keeps its own.
    attributes_from_empty_tree: bool = False
    # Start Git as the leader of its own process group so a timeout or a
    # cancellation kills the helpers it forks (``upload-pack``, ``index-pack``,
    # ``remote-https``), not only the ``git`` process itself. The terminal's
    # Ctrl-C then reaches Git through cancellation, which kills the group, rather
    # than directly, so this is only for families whose spawns fork helpers and
    # are always awaited by a caller that handles cancellation (mb-lp89).
    own_process_group: bool = False


READ_POLICY: Final[GitProcessPolicy] = GitProcessPolicy(
    name="read",
    timeout_s=GIT_SUBPROCESS_TIMEOUT_S,
    max_bytes=GIT_SUBPROCESS_MAX_BYTES,
    stdin="inherit",
    child_umask=None,
    isolate_user_config=False,
    no_lazy_fetch=False,
)
# Acquisition Git runs with HOME=/dev/null. User and XDG Git configuration are already
# isolated; what HOME still reached was curl's optional ``$HOME/.netrc``, which Git
# enables and cannot turn off, so a netrc entry would answer an origin's challenge
# before any credential helper Metabrowser chose. Measured 2026-09-23 against a local
# server answering 401: with a netrc in HOME, curl retried with its credentials; with
# HOME=/dev/null it sent none. A credential helper that needs the real home (``gh``)
# is given it in its own command.
ACQUISITION_POLICY: Final[GitProcessPolicy] = GitProcessPolicy(
    name="acquisition",
    timeout_s=GIT_ACQUISITION_TIMEOUT_S,
    max_bytes=GIT_SUBPROCESS_MAX_BYTES,
    stdin="devnull",
    child_umask=0o077,
    isolate_user_config=True,
    no_lazy_fetch=True,
    ssh_batch=True,
    extra_env={"GCM_INTERACTIVE": "never", "LC_ALL": "C", "HOME": os.devnull},
    own_process_group=True,
)
# Request-path reads of a published store: ``ls-tree``, ``rev-parse``, ``log``,
# ``rev-list``, ``show``, ``diff``. The store holds untrusted content, so the
# isolation is acquisition-grade and lazy fetch is off. The deadline is the
# request-path one, because a request is waiting on the answer.
#
# A store's answer must be the same for every reader, so its reads see no attributes of the
# reader's either: Git reads ``$XDG_CONFIG_HOME/git/attributes``, else
# ``$HOME/.config/git/attributes``, and the system file, whatever ``GIT_CONFIG_*`` say,
# and ``*.lock -diff`` there turned a comparison's text files binary (review of #284).
# ``HOME`` and ``XDG_CONFIG_HOME`` hold nothing, as acquisition's ``HOME`` does; nothing a
# store read runs needs either, and Git is quiet about a path under ``/dev/null``.
#
# Nor a commit's: the same answer on every Git the floor admits means the attributes come
# from the store's empty tree (``attributes_from_empty_tree``), since Git 2.43 reads a bare
# repository's from ``HEAD``, which a fetch moves, and 2.50 reads none. What a store read
# honors is the store's own ``info/attributes``, which Git reads whatever else is set.
_NO_USER_ATTRIBUTES: Final[dict[str, str]] = {"HOME": os.devnull, "XDG_CONFIG_HOME": os.devnull}
STORE_READ_POLICY: Final[GitProcessPolicy] = GitProcessPolicy(
    name="store-read",
    timeout_s=GIT_SUBPROCESS_TIMEOUT_S,
    max_bytes=GIT_SUBPROCESS_MAX_BYTES,
    stdin="devnull",
    child_umask=0o077,
    isolate_user_config=True,
    no_lazy_fetch=True,
    ssh_batch=True,
    extra_env={"GCM_INTERACTIVE": "never", "LC_ALL": "C", **_NO_USER_ATTRIBUTES},
    attributes_from_empty_tree=True,
)
BATCH_OBJECT_POLICY: Final[GitProcessPolicy] = GitProcessPolicy(
    name="batch-object",
    timeout_s=GIT_SUBPROCESS_TIMEOUT_S,
    max_bytes=GIT_SUBPROCESS_MAX_BYTES,
    stdin="pipe",
    child_umask=0o077,
    isolate_user_config=True,
    no_lazy_fetch=True,
    extra_env=_NO_USER_ATTRIBUTES,
    attributes_from_empty_tree=True,
)

from metabrowser.git.wire import OBJECT_FORMATS, ObjectFormat

# How much of a store's ``config`` is read for its object format. Git writes a store's in a
# few lines, and ``extensions.objectFormat`` is in the store's own file, never an include.
_STORE_CONFIG_MAX_BYTES: Final[int] = 64 * 1024
_CONFIG_SECTION = re.compile(rb"^\s*\[\s*([^\s\]\"]+)")
_OBJECT_FORMAT_KEY = re.compile(rb"^\s*objectformat\s*=\s*\"?(sha1|sha256)\"?\s*$", re.IGNORECASE)


def empty_tree_oid(object_format: ObjectFormat) -> str:
    """The id of the empty tree under *object_format*: the hash of ``tree 0\\0``, which is
    what ``git hash-object -t tree /dev/null`` answers, with no Git run."""
    digest = hashlib.sha256 if object_format == "sha256" else hashlib.sha1
    return digest(b"tree 0\0").hexdigest()


def _store_object_format(git_dir: Path) -> ObjectFormat:
    """What ``extensions.objectFormat`` in the store's ``config`` says, else SHA-1.

    Git's own rule: the extension names the format, and a repository without it is SHA-1.
    Read here rather than asked of Git because a target is made on request paths, and a
    bounded read of a file of a few lines costs nothing a spawn does.
    """
    try:
        with (git_dir / "config").open("rb") as handle:
            text = handle.read(_STORE_CONFIG_MAX_BYTES)
    except OSError:
        return "sha1"
    in_extensions = False
    for line in text.splitlines():
        section = _CONFIG_SECTION.match(line)
        if section is not None:
            in_extensions = section.group(1).lower() == b"extensions"
            continue
        if in_extensions:
            found = _OBJECT_FORMAT_KEY.match(line)
            if found is not None:
                return "sha256" if found.group(1).lower() == b"sha256" else "sha1"
    return "sha1"


@dataclass(frozen=True, slots=True)
class AttachedWorktreeTarget:
    """A trusted worktree plus Git directory. Construct with the factory."""

    worktree: Path
    git_dir: Path


@dataclass(frozen=True, slots=True)
class RepositoryStoreTarget:
    """A trusted worktree-free Git directory. Construct with the factory.

    ``object_format`` is the store's, read from its ``config`` once when the target is made,
    so a spawn can name the store's empty tree without asking Git.
    """

    git_dir: Path
    object_format: ObjectFormat


type GitCommandTarget = AttachedWorktreeTarget | RepositoryStoreTarget


@dataclass(frozen=True, slots=True)
class GitLocation:
    """Where Git commands run: a worktree path or a trusted target, never both.

    ``identity`` is the discovery-cache and history-session key. It is never
    placed on the wire. A revision location always carries the pinned full
    object id so two pins over one store do not share HEAD or history.
    """

    cwd: Path | None
    target: GitCommandTarget | None
    identity: str
    pinned_revision: str | None

    def __post_init__(self) -> None:
        if (self.cwd is None) == (self.target is None):
            raise TypeError("GitLocation requires cwd XOR target")
        if self.target is not None and self.pinned_revision is None:
            raise TypeError("a command-target location requires a pinned revision")
        if self.cwd is not None and self.pinned_revision is not None:
            raise TypeError("a filesystem location cannot pin a revision")

    @classmethod
    def filesystem(cls, root: Path) -> GitLocation:
        resolved = root.expanduser().resolve()
        return cls(cwd=resolved, target=None, identity=str(resolved), pinned_revision=None)

    @classmethod
    def revision(cls, target: RepositoryStoreTarget, commit_oid: str) -> GitLocation:
        return cls(
            cwd=None,
            target=target,
            identity=f"git-revision:{target.git_dir}:{commit_oid}",
            pinned_revision=commit_oid,
        )

    @property
    def read_policy(self) -> GitProcessPolicy:
        return STORE_READ_POLICY if self.target is not None else READ_POLICY

    @property
    def config_args(self) -> tuple[str, ...]:
        """What precedes every command here: no signature program, and at a store no
        mailmap, no submodule diffed in a Git of its own, no format from configuration,
        and no fsmonitor or hook."""

        if self.target is not None:
            return (
                *GIT_DISABLE_MAILMAP_ARGS,
                *GIT_NO_SIGNATURE_ARGS,
                *GIT_NO_SUBMODULE_DIFF_ARGS,
                *GIT_NO_CONFIGURED_FORMAT_ARGS,
                *GIT_NO_HOOK_ARGS,
            )
        return GIT_NO_SIGNATURE_ARGS

    @property
    def diff_driver_args(self) -> tuple[str, ...]:
        """What every ``diff``, ``show``, and ``log`` takes at a store target, so it runs no
        driver.

        A pinned revision's diff is Git's own, for every reader. A store Metabrowser made
        names no textconv or external diff driver, so for a mirror these change nothing.
        They matter where the target is a checkout's own Git directory, which a folder's
        server reads to show one of its revisions: the store policies isolate the reader's
        user and system configuration, not that repository's local one, and a driver its
        configuration names, selected by its ``info/attributes`` or a local
        ``core.attributesFile``, would run a program, and with ``cachetextconv`` write a
        ``refs/notes/textconv/`` ref into the reader's ``.git``. Measured 2026-11-18 with
        Git 2.50.1: both ran and wrote before these options, and neither after. A served
        folder's own Commits tab keeps honoring its drivers, as before.
        """

        return GIT_NO_DRIVER_ARGS if self.target is not None else ()


def as_location(value: Path | GitLocation) -> GitLocation:
    """Accept the historical ``Path`` overload or an explicit location."""

    if isinstance(value, GitLocation):
        return value
    return GitLocation.filesystem(value)


class GitError(ContentReadError):
    """Base for every failure this package reports.

    Route handlers catch this one type and convert it to a response.
    Subclasses exist so callers that can act on a specific failure
    (``GitUnavailableError`` in particular, which decides whether the Git
    tab appears at all) do not have to inspect messages.

    It is also part of the shared content-read vocabulary, so a plugin data
    hook reading a pinned blob catches one family for both source kinds.
    """

    code = "git_failed"
    http_status = 500
    reader_message = "Could not read this from Git."


class GitUnavailableError(GitError):
    """No usable ``git`` executable on ``PATH``.

    Not an error condition for the user: the Git tab is simply hidden,
    exactly as it is outside a repository.
    """

    reader_message = "Git is not available on this machine."


class GitCommandError(GitError):
    """``git`` exited non-zero.

    ``stderr_summary`` is retained for logging only. It is never placed in
    a response body: git error text routinely contains absolute local
    paths.

    ``stdout`` is what the command printed before it exited, within its output cap:
    a command can fail after a listing its caller still reads, as ``fetch
    --porcelain`` lists a ref it refused (``_refuse_case_collisions`` in
    ``cache/acquire.py``).
    """

    def __init__(
        self, args: Sequence[str], returncode: int, stderr_summary: str, stdout: bytes = b""
    ) -> None:
        super().__init__(f"git {' '.join(args)} exited {returncode}")
        self.args_used: tuple[str, ...] = tuple(args)
        self.returncode: int = returncode
        self.stderr_summary: str = stderr_summary
        self.stdout: bytes = stdout


class GitTimeoutError(GitError):
    """``git`` exceeded its policy deadline and was killed.

    The default message names no command and no path, so a caller that prints
    ``str(exc)`` for a batch-actor timeout still says what happened.
    """

    code = "git_timeout"
    http_status = 504
    reader_message = "Git took too long to answer. Try again."

    def __init__(self, message: str = "git command timed out") -> None:
        super().__init__(message)


class GitOutputTooLargeError(GitError):
    """``git`` produced more than :data:`GIT_SUBPROCESS_MAX_BYTES` on stdout."""

    reader_message = "This is too large to read from Git."


class GitOutputCutError(GitOutputTooLargeError):
    """A run was stopped once it had printed what its caller can use.

    *prefix* is what it printed until then, the read that ended it included.
    """

    def __init__(self, message: str, prefix: bytes) -> None:
        super().__init__(message)
        self.prefix = prefix


class UnsupportedGitVersionError(GitError):
    """The acquisition security floor refuses this host's Git.

    *detected* is the first line ``git version`` printed, empty when it printed nothing
    usable, and ``None`` when no ``git`` is on ``PATH``: that has no version to blame,
    so it says what is missing and which release to install.
    """

    reader_message = "Git on this machine is too old for this."

    def __init__(self, detected: str | None, required: str) -> None:
        super().__init__(
            f"git was not found on PATH; acquisition requires Git {required}"
            if detected is None
            else f"unsupported Git version ({detected or 'unparseable'}); "
            f"acquisition requires {required}"
        )
        self.detected = detected
        self.required = required


def loggable(text: str) -> str:
    """*text* as a log may print it: nothing in it acts on a terminal.

    Git's stderr holds whatever the origin sent, and a log's handler writes to a
    terminal. Every character that is not printable becomes its visible escape
    (``\\x1b``, ``\\r``, ``\\u202e``), so an escape sequence, a carriage return, a
    backspace, or a bidirectional override is read and not obeyed. A line break stays,
    since the text is several lines.
    """

    if text.isascii() and text.isprintable():
        return text
    return "".join(
        ch if ch == "\n" or ch.isprintable() else ch.encode("unicode_escape").decode("ascii")
        for ch in text
    )


def failure_detail(exc: GitError) -> str:
    """Log text for a git failure, including git's own stderr.

    Separate from ``str(exc)`` so the stderr text — which routinely
    carries absolute local paths — reaches a log line and only a log
    line. A caller that puts an exception message into a response body
    still gets the path-free form. The stderr text is :func:`loggable`.
    """
    summary = getattr(exc, "stderr_summary", "")
    return f"{exc}: {loggable(summary)}" if summary else str(exc)


@cache
def git_executable() -> str | None:
    """Absolute path to ``git``, or ``None`` when it is not installed.

    Cached for the process lifetime. A ``git`` that appears on ``PATH``
    after startup will not be picked up until restart, which is the right
    trade for a lookup on every history request.
    """
    return shutil.which("git")


# Environment variables that pin git to a specific repository, index, or
# object store. Git exports several of these to hook processes (GIT_DIR
# in particular), and they take precedence over ``cwd``. Inherited into
# our children they would silently redirect every command at whatever
# repository the parent hook was running in — observed concretely as a
# fixture ``git init`` re-initializing the *served* repository as bare
# from inside a pre-push hook. Every spawn scrubs them so the repository
# is always the one resolved from ``cwd``.
_REPO_PINNING_GIT_VARS: tuple[str, ...] = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_PREFIX",
    "GIT_NAMESPACE",
    "GIT_CEILING_DIRECTORIES",
)


def _default_policy(target: GitCommandTarget | None) -> GitProcessPolicy:
    """The policy for a caller that named none.

    A worktree-free store is never read under the ambient-configuration policy:
    no-lazy-fetch and isolation must not depend on every caller remembering.
    """

    return STORE_READ_POLICY if isinstance(target, RepositoryStoreTarget) else READ_POLICY


# Git's options before the command that take their value as the next word. The
# ``--name=value`` spelling of each is one word, which starts with ``-``.
_VALUED_GLOBAL_OPTIONS: Final = frozenset(
    {
        "-c",
        "-C",
        "--git-dir",
        "--work-tree",
        "--namespace",
        "--config-env",
        "--attr-source",
        "--shallow-file",
    }
)
# The commands a read of a store starts, under ``STORE_READ_POLICY`` or
# ``BATCH_OBJECT_POLICY`` at a ``RepositoryStoreTarget``: surveyed 2026-11-18 by logging
# every such spawn across the Git, cache, mirror, checkout, diff, source, and pull-request
# tests, and by reading the source. A store read can be a checkout's own Git directory,
# whose configuration names programs for commands such as ``blame`` and ``grep``, so any
# other command is refused there until it is added on purpose (review B4 on #559).
_STORE_READ_COMMANDS: Final = frozenset(
    {
        "cat-file",
        "config",
        "diff",
        "for-each-ref",
        "hash-object",
        "last-modified",
        "log",
        "ls-tree",
        "merge-base",
        # Only as ``--stdout``, which writes the pack to the reader and nothing to the
        # store: a change's pushed size (metabrowser.git.change_size). It runs no program
        # its configuration names, and lazy fetch is off at every store spawn.
        "pack-objects",
        "rev-list",
        "rev-parse",
        "show",
        "show-ref",
        "symbolic-ref",
        "var",
    }
)
# The commands that can print a diff or verify a signature. Each passes the driver
# options after the command, which is where Git reads them, and the signature, submodule,
# and format settings before it, whatever else it asks for.
_DIFF_COMMANDS: Final = frozenset({"diff", "show", "log"})
# The settings a store read may give only the value ``GitLocation.config_args`` gives:
# another value, a later ``-c``, or a ``--config-env`` would turn a program back on.
_HELD_SETTINGS: Final = {
    "log.showsignature": "false",
    "diff.submodule": "short",
    "format.pretty": "medium",
    "core.fsmonitor": "false",
    "core.hookspath": os.devnull,
}
# What a ``config`` that only reads says, and what one that writes says.
_CONFIG_READS: Final = frozenset(
    {"--get", "--get-all", "--get-regexp", "--get-urlmatch", "--list", "-l"}
)
_CONFIG_WRITES: Final = frozenset(
    {"--add", "--unset", "--unset-all", "--replace-all", "--rename-section", "--remove-section"}
)


def _command_index(args: Sequence[str]) -> int | None:
    """Where in *args* the Git command is: the first word that is no option or its value."""

    skip = False
    for index, arg in enumerate(args):
        if skip:
            skip = False
        elif arg in _VALUED_GLOBAL_OPTIONS:
            skip = True
        elif not arg.startswith("-"):
            return index
    return None


def _subcommand(args: Sequence[str]) -> str | None:
    """The Git command *args* run, or ``None``."""

    index = _command_index(args)
    return None if index is None else args[index]


def _sets(options: Sequence[str], pair: tuple[str, ...]) -> bool:
    """Whether *options* hold the ``-c`` *pair* as two adjacent words."""

    return any(tuple(options[at : at + len(pair)]) == pair for at in range(len(options)))


def _configured_program_refusal(args: Sequence[str], policy: GitProcessPolicy) -> str | None:
    """Why a store read of *args* could run a program its configuration names, or ``None``."""

    index = _command_index(args)
    if index is None:
        return None
    command = args[index]
    before = args[:index]
    after = list(args[index + 1 :])
    if "--" in after:
        after = after[: after.index("--")]
    if policy.name != ACQUISITION_POLICY.name and command not in _STORE_READ_COMMANDS:
        return f"git {command} is not a read of a repository store"
    if command == "pack-objects" and "--stdout" not in after:
        # Without it, pack-objects writes a pack file into the store.
        return "git pack-objects at a repository store must pass --stdout"
    if command in _DIFF_COMMANDS:
        if not all(option in after for option in GIT_NO_DRIVER_ARGS):
            return f"git {command} at a repository store must pass {' '.join(GIT_NO_DRIVER_ARGS)}"
        for pair in (
            GIT_NO_SIGNATURE_ARGS,
            GIT_NO_SUBMODULE_DIFF_ARGS,
            GIT_NO_CONFIGURED_FORMAT_ARGS,
        ):
            if not _sets(before, pair):
                return f"git {command} at a repository store must set {' '.join(pair)} first"
    # Nothing later turns a held setting back. A bare ``-c log.showSignature`` sets it true.
    for setting in before:
        lowered = setting.lower().removeprefix("--config-env=")
        name = lowered.partition("=")[0]
        if name in _HELD_SETTINGS and lowered != f"{name}={_HELD_SETTINGS[name]}":
            return f"git {command} at a repository store must not set {setting}"
    for at, option in enumerate(after):
        # The refs an alternate's ``core.alternateRefsCommand`` lists.
        if option == "--alternate-refs":
            return f"git {command} at a repository store must not pass --alternate-refs"
        # Sorting refs by signature verifies each.
        if option.startswith("--sort"):
            key = option if "=" in option else (after[at + 1] if at + 1 < len(after) else "")
            if "signature" in key:
                return f"git {command} at a repository store must not sort by signature"
        # A format with no ``%`` is a format's name, which ``pretty.<name>`` can define.
        if option.startswith(("--format=", "--pretty=")) and "%" not in option:
            return f"git {command} at a repository store must not name a format: {option}"
        if option == "--show-signature":
            return f"git {command} at a repository store must not pass --show-signature"
        if option.startswith("--submodule") and option != "--submodule=short":
            return f"git {command} at a repository store must not pass {option}"
        # A signature's atoms verify it, whatever log.showSignature says: %G in a log
        # format, %(signature...) in a ref's.
        if option.startswith(("--format", "--pretty")):
            shown = option if "=" in option else (after[at + 1] if at + 1 < len(after) else "")
            if "%G" in shown or "%(signature" in shown:
                return f"git {command} at a repository store must not verify a signature"
        # Git takes the last of ``--no-textconv`` and ``--textconv``.
        if command in _DIFF_COMMANDS and option in {"--textconv", "--ext-diff"}:
            return f"git {command} at a repository store must not pass {option}"
    if command == "cat-file" and any(option in {"--textconv", "--filters"} for option in after):
        return "git cat-file at a repository store must not run a configured filter"
    # A file hashed as a blob goes through the clean filter its attributes name.
    if command == "hash-object" and "--no-filters" not in after:
        return "git hash-object at a repository store must pass --no-filters"
    if command == "config" and any(option in {"-e", "--edit"} for option in after):
        return "git config at a repository store must not start an editor"
    if policy.name != ACQUISITION_POLICY.name:
        # A read writes no ref: a ref written runs the ``reference-transaction`` hook.
        operands = [option for option in after if not option.startswith("-")]
        if command == "symbolic-ref" and (
            len(operands) > 1 or any(option in {"-d", "--delete", "-m"} for option in after)
        ):
            return "git symbolic-ref at a repository store must only read"
        # A read writes no configuration.
        if command == "config" and (
            not any(option in _CONFIG_READS for option in after)
            or any(option in _CONFIG_WRITES for option in after)
        ):
            return "git config at a repository store must only read"
    if command == "rev-list" and any(
        option.startswith(("-S", "-G", "--pickaxe", "--find-object")) for option in after
    ):
        return "git rev-list at a repository store must not search content with a driver"
    return None


def _require_no_configured_program(
    target: GitCommandTarget | None, args: Sequence[str], policy: GitProcessPolicy
) -> None:
    """Refuse a store read whose arguments would start a program its configuration names.

    A store target's local configuration is in effect under every policy, and it can be a
    checkout's own. The shapes refused here, by :func:`_configured_program_refusal`:
    - a ``diff``, ``show``, or ``log`` without :data:`GIT_NO_DRIVER_ARGS` after the
      command, or without :data:`GIT_NO_SIGNATURE_ARGS`, :data:`GIT_NO_SUBMODULE_DIFF_ARGS`,
      and :data:`GIT_NO_CONFIGURED_FORMAT_ARGS` before it;
    - another value for a setting :data:`_HELD_SETTINGS` holds;
    - ``--show-signature``, ``--textconv``, ``--ext-diff``, ``--alternate-refs``, a
      ``--submodule`` other than ``short``, a signature in a format or a sort, and a format
      given by name;
    - a ``cat-file`` filter, a ``hash-object`` without ``--no-filters``, ``config --edit``,
      and a ``rev-list`` content search;
    - under the read policies, a command outside :data:`_STORE_READ_COMMANDS`, and a
      ``symbolic-ref`` or ``config`` that writes.

    It reads arguments, not what a batch reads from its input, and not an index path, for
    which ``core.fsmonitor`` runs: a read through a :class:`GitLocation` turns that and
    the hooks off (:data:`GIT_NO_HOOK_ARGS`). Checking here, where every store spawn
    passes, holds these for a caller that forgets them, as :func:`_require_no_lazy_fetch`
    does for lazy fetch.
    """

    if not isinstance(target, RepositoryStoreTarget):
        return
    refusal = _configured_program_refusal(args, policy)
    if refusal is not None:
        raise ValueError(refusal)


def _require_no_lazy_fetch(target: GitCommandTarget | None, policy: GitProcessPolicy) -> None:
    """Refuse a store spawn whose policy would let Git fetch a missing object itself.

    Stores are full clones with no promisor remote, so this is defense in depth:
    every Git process on a worktree-free store runs with ``GIT_NO_LAZY_FETCH=1``,
    and objects enter a store only through an explicit fetch, never inside a
    request. Checking here, where every store spawn passes, keeps that true for
    callers that name a policy as well as for those that inherit the default.
    """

    if isinstance(target, RepositoryStoreTarget) and not policy.no_lazy_fetch:
        raise ValueError(f"Git policy {policy.name!r} would allow lazy fetch in a repository store")


# Git processes started as the leaders of their own process groups and not yet reaped.
# They outlive a Python process that exits without unwinding, because they are in
# another group, so a command that must stop at once kills them first; see
# :func:`stop_process_groups`.
# Kept by process ID with the ``Process`` itself, whose ``returncode`` is set once the
# child is reaped, by its owner or by asyncio: from then on its ID may be reused.
_LIVE_PROCESS_GROUPS: dict[int, asyncio.subprocess.Process] = {}


# How long a stop waits for a group's spawn under way on another thread to fork, so that
# the stop's last look finds the child. A Git spawn took 2.9 ms (median) and 3.9 ms (max)
# from its start to its registration over 50 runs on a loaded M-series Mac (2026-11-11),
# so the bound is reached only when that thread's event loop is stuck; the stop then
# kills what it finds and the caller exits anyway.
SPAWN_WAIT_S: Final[float] = 2.0
# How often a stop that waits looks again. It polls rather than waiting on an event,
# whose lock a signal handler on the same thread might already hold.
_SPAWN_POLL_S: Final[float] = 0.005


@dataclass(slots=True)
class _GroupStop:
    """What a stop shares with the spawns of process groups (:func:`_start_listed_process_group`).

    Darwin retains each guardian from admission until cleanup.
    Elsewhere a spawn already under way is counted by the
    thread it runs on, so a stop on another thread can wait, within a bound, for it to
    fork. Nothing here waits for a spawn to *return*: the stop finds its groups from the
    kernel's list of this process's children (:mod:`metabrowser.git.children`), which
    has a child from its fork on, so a group whose spawn never returns, or fails after
    the fork, is found all the same. *programs* holds the files group spawns run, every
    link resolved, which is how a child that leads its own group is known to be one.

    The lock is re-entrant because a stop may run in a signal handler, between two
    bytecodes of the main thread, while that thread holds it for a spawn's bookkeeping.
    """

    lock: threading.RLock = field(default_factory=threading.RLock)
    requested: bool = False
    in_flight: dict[int, int] = field(default_factory=lambda: {})
    programs: set[str] = field(default_factory=lambda: set())
    guardians: set[darwin_group.Guardian] = field(default_factory=set)


_GROUP_STOP = _GroupStop()


class ProcessGroupsStoppedError(OSError):
    """A process group was not started, because this process is stopping.

    An ``OSError``, as a spawn that failed is, so callers that report a failed spawn
    report this one too.
    """

    def __init__(self) -> None:
        super().__init__(errno.ECANCELED, "this process is stopping")


def kill_live_process_groups() -> None:
    """Kill every Git process group this process registered and has not yet reaped.

    Safe to call from a signal handler just before ``os._exit``: it only signals.
    A group killed here leaves what an interrupted Git leaves, which the next fetch
    cleans up under the store's fetch lock. A reaped child is skipped, because its
    group ID may already belong to an unrelated process. A group whose spawn has not
    returned is not in the registry; :func:`stop_process_groups` finds those too.
    """

    if sys.platform == "darwin":
        _close_guardian_lifelines(_GROUP_STOP)
        return
    for pid, proc in tuple(_LIVE_PROCESS_GROUPS.items()):
        if proc.returncode is not None or not _unreaped_child(pid):
            continue
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(pid, signal.SIGKILL)


def _unreaped_child(pid: int) -> bool:
    """Whether *pid* is, at this moment, a child of this process that is not yet reaped.

    Asked just before a signal: a child that has not been reaped keeps its ID, so the
    signal reaches its group and no one else's. ``WNOWAIT`` leaves an exited child for
    its owner to reap, as before. Python before 3.13 has no ``waitid`` on macOS: there
    the kernel's list of children is asked again, which holds a child until it is
    reaped. Where neither answers, the caller's own record (the registry's
    ``returncode``) is all there is.

    What is left is the interval from this check to the signal. Measured 2026-11-12 on
    a loaded M-series Mac, ``waitid``, ``getpgid``, and ``killpg`` in a row took 1.4 us
    (median of 2,000) and 1.6 us (99th percentile); longer only if this thread is
    descheduled between them. For the signal to reach anyone else, another thread
    would have to reap the child in that interval, and the system give its ID to a new
    process that has already made itself a group leader. macOS and Linux hand out IDs
    in rising order and reuse one only after wrapping around, macOS at 99,999 and Linux
    at its ``pid_max``; and a process forked from this one took 0.87 ms at the least
    (median 1.08 ms, of 200) to lead a session of its own.
    """

    if not hasattr(os, "waitid"):
        listed = child_pids()
        return listed is None or pid in listed
    try:
        os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
    except ChildProcessError:
        return False
    return True


def stop_process_groups(*, wait_s: float = SPAWN_WAIT_S) -> None:
    """Refuse new process groups and kill every one this process started, then return.

    For a command that must stop at once and then exits without unwinding. It does not
    need the event loop to make progress:

    * On Darwin each admitted job already has a lifeline. Closing it authorizes its
      guardian to sweep the private group until it is absent, even after this server exits.
    * Other POSIX systems use the child listing below. New group spawns are refused.
    * Every group this process leads is killed: each child the kernel lists that the
      registry holds, or that leads its own group and runs a file a group spawn ran,
      whether or not its spawn ever returned (see :func:`_kill_owned_groups`).
    * A spawn under way on another thread may not have forked yet, or may fork and
      register while the stop first looks. The stop waits for those, up to *wait_s*,
      and always looks once more at the end.

    It returns after waiting at most *wait_s*, plus the two looks at this process's
    children. A look is a few system calls per child, but on a Linux kernel without
    per-thread child lists it reads every process's ``/proc`` entry.

    A spawn on the calling thread gets no such wait: that thread is here, and the caller
    exits next. If a signal handler interrupted that spawn between the fork and the
    child's ``exec``, the child is still a copy of this interpreter, runs no file a
    group spawn ran, and is not killed.

    Where the kernel cannot list children (:func:`metabrowser.git.children.child_pids`),
    the registry is all there is. Safe in a signal handler: it takes only a re-entrant
    lock that no holder keeps for long, signals, and sleeps between looks.
    """

    stop = _GROUP_STOP
    me = threading.get_ident()
    with stop.lock:
        stop.requested = True
    _kill_owned_groups(stop)
    if sys.platform == "darwin":
        return
    deadline = time.monotonic() + wait_s
    while _spawns_elsewhere(stop, me) and time.monotonic() < deadline:
        time.sleep(_SPAWN_POLL_S)
    # Always: a spawn elsewhere may have forked and registered during the first look,
    # so that this check found nothing under way and nothing was waited for.
    _kill_owned_groups(stop)


def _spawns_elsewhere(stop: _GroupStop, me: int) -> bool:
    with stop.lock:
        return any(count for thread, count in stop.in_flight.items() if thread != me)


def _kill_owned_groups(stop: _GroupStop) -> None:
    """Kill each group this process leads, as the kernel lists its children.

    A candidate is a child the registry holds, which leads its own group by how it was
    started, unless its ``returncode`` says it was reaped; or a child that leads its own
    group and runs a file a group spawn ran, which leaves alone a child that is not ours
    to end, such as a browser the standard library starts in a session of its own.

    The listing is only numbers, and another thread may reap a listed child at any time,
    after which its ID is free. So each candidate is confirmed to be this process's
    unreaped child (:func:`_unreaped_child`) immediately before it is signalled. What is
    left is that interval, about a microsecond unless this thread is descheduled in it:
    a child reaped then, and its ID given to a new process that has already made itself
    a group leader, would take the signal; :func:`_unreaped_child` gives the numbers.
    """

    if sys.platform == "darwin":
        _close_guardian_lifelines(stop)
        return
    children = child_pids()
    if children is None:
        kill_live_process_groups()
        return
    with stop.lock:
        programs = frozenset(stop.programs)
    for pid in children:
        registered = _LIVE_PROCESS_GROUPS.get(pid)
        if registered is not None:
            if registered.returncode is not None:
                continue
        else:
            path = executable(pid)
            if path is None or path not in programs or not _leads_its_own_group(pid):
                continue
        if not _unreaped_child(pid):
            continue
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(pid, signal.SIGKILL)


def _close_guardian_lifelines(stop: _GroupStop) -> None:
    with stop.lock:
        guardians = tuple(stop.guardians)
    for guardian in guardians:
        guardian.stop()


async def _start_darwin_process_group(
    guardian: darwin_group.Guardian,
    argv: Sequence[str],
    *,
    cwd: Path | None = None,
    env: Mapping[str, str] | None = None,
    **kwargs: Any,
) -> asyncio.subprocess.Process:
    """Admit a guardian before its first possible fork; no executable/PID inference."""
    stop = _GROUP_STOP
    try:
        with stop.lock:
            if stop.requested:
                raise ProcessGroupsStoppedError
            stop.guardians.add(guardian)
            # A signal handler can reenter this RLock during admission.
            if stop.requested:
                guardian.stop()

        def retire(proc: asyncio.subprocess.Process | None) -> None:
            with stop.lock:
                if proc is not None:
                    _reaped(proc)
                stop.guardians.discard(guardian)

        guardian.retire = retire
        proc = await guardian.start(argv, cwd=cwd, env=env, **kwargs)
        with stop.lock:
            _register_group(proc)
        return proc
    except BaseException:
        guardian.stop()
        with stop.lock:
            stop.guardians.discard(guardian)
        raise


async def spawn_tool(
    argv: Sequence[str],
    *,
    own_group: bool,
    cwd: Path | None,
    env: Mapping[str, str],
    stdin: int | None,
    umask: int = -1,
    pass_fds: Sequence[int] = (),
    on_started: Callable[[], None] | None = None,
) -> asyncio.subprocess.Process:
    """Start a tool with pipes, and take ownership before a cancellation or hard stop."""
    guardian = darwin_group.Guardian() if own_group and sys.platform == "darwin" else None

    async def spawn() -> asyncio.subprocess.Process:
        if guardian is not None:
            proc = await _start_darwin_process_group(
                guardian,
                argv,
                cwd=cwd,
                env=env,
                stdin=stdin,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                umask=umask,
                pass_fds=pass_fds,
            )
        else:
            proc = await asyncio.create_subprocess_exec(
                *argv,
                cwd=cwd,
                env=env,
                stdin=stdin,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                umask=umask,
                pass_fds=pass_fds,
                start_new_session=own_group,
            )
        if on_started is not None:
            on_started()
        return proc

    starting = asyncio.create_task(
        _start_listed_process_group(spawn, program=argv[0], cwd=cwd, env=env)
        if own_group and guardian is None
        else spawn()
    )
    try:
        return await asyncio.shield(starting)
    except asyncio.CancelledError:
        if guardian is not None:
            guardian.stop()
        await kill_when_spawned(starting)
        raise


async def complete_process_group(proc: asyncio.subprocess.Process) -> None:
    """Confirm guardian cleanup even when its actual leader was already reaped."""
    guardian = darwin_group.owner(proc)
    if guardian is not None:
        await guardian.finish()
    else:
        _reaped(proc)


async def _start_listed_process_group(
    start: Callable[[], Awaitable[asyncio.subprocess.Process]],
    *,
    program: str,
    cwd: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> asyncio.subprocess.Process:
    """Spawn, with *start*, a process that leads its own group, and track that group.

    Non-Darwin POSIX uses the child list to recognize a pending group. *program*, *cwd*, and *env* are what *start*
    launches with; the file that resolves to is how a stop knows the group from the
    fork on (see :func:`stop_process_groups`). The group is also registered for
    :func:`kill_live_process_groups` once the spawn returns, and its owner calls
    :func:`complete_process_group` once it is reaped. Raises
    :class:`ProcessGroupsStoppedError`, and starts nothing, once a stop has begun.
    """

    prepare_child_listing()
    # Resolve the executable off the event loop, before admission.
    launched = await asyncio.to_thread(_launched_files, program, cwd=cwd, env=env)
    stop = _GROUP_STOP
    me = threading.get_ident()
    with stop.lock:
        if stop.requested:
            raise ProcessGroupsStoppedError
        stop.programs.update(launched)
        stop.in_flight[me] = stop.in_flight.get(me, 0) + 1
    try:
        proc = await start()
    except BaseException:
        # What a failed spawn forked, if anything, is still this process's child, which
        # a stop finds from the kernel; the spawn itself just ends.
        _end_group_spawn(stop, me, None)
        raise
    _end_group_spawn(stop, me, proc)
    return proc


def _launched_files(
    program: str, *, cwd: Path | None, env: Mapping[str, str] | None
) -> frozenset[str]:
    """The files a spawn of *program* runs, every link resolved, as the kernel names them.

    Resolved as ``subprocess`` resolves it: a path with a directory part against *cwd*,
    which the child enters before it executes; a bare name against each directory of
    ``PATH`` in *env* (or this process's) in turn, each of which may itself be relative
    to *cwd*. The first executable file wins. Empty when none is found, and the spawn is
    then known only to the registry. The current directory is asked for only when a
    relative candidate needs it and no *cwd* is given: it may have been removed, which
    stops neither an absolute launch nor this.

    """

    base = os.fspath(cwd) if cwd is not None else None
    if os.path.dirname(program):
        candidates = [program]
    else:
        candidates = [os.path.join(directory, program) for directory in os.get_exec_path(env)]
    for candidate in candidates:
        if not os.path.isabs(candidate) and base is None:
            try:
                base = os.getcwd()
            except OSError:
                continue
        path = candidate if base is None else os.path.join(base, candidate)
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return frozenset({os.path.realpath(path)})
    return frozenset()


def _end_group_spawn(stop: _GroupStop, me: int, proc: asyncio.subprocess.Process | None) -> None:
    """Register what a spawn started, if it is still running, and stop counting it.

    A child already reaped, as one that ended while its spawn was held is, has given up
    its ID, which may by now lead an unrelated group: it is not kept, and nothing here
    signals it. A stop under way kills the groups itself.
    """

    with stop.lock:
        if proc is not None and proc.returncode is None:
            _register_group(proc)
        remaining = stop.in_flight.get(me, 0) - 1
        if remaining > 0:
            stop.in_flight[me] = remaining
        else:
            stop.in_flight.pop(me, None)


def _register_group(proc: asyncio.subprocess.Process) -> None:
    # A streaming owner may reap its child with ``wait()`` alone; forget those here so
    # the registry holds only children that may still be running.
    for pid, known in tuple(_LIVE_PROCESS_GROUPS.items()):
        if known.returncode is not None:
            del _LIVE_PROCESS_GROUPS[pid]
    _LIVE_PROCESS_GROUPS[proc.pid] = proc


def _reaped(proc: asyncio.subprocess.Process) -> None:
    if _LIVE_PROCESS_GROUPS.get(proc.pid) is proc:
        del _LIVE_PROCESS_GROUPS[proc.pid]


def git_environment(
    policy: GitProcessPolicy | None = None, *, target: GitCommandTarget | None = None
) -> dict[str, str]:
    """Environment for a git child process.

    Strips the repository-pinning variables above, then:

    ``GIT_OPTIONAL_LOCKS=0`` is the environment form of
    ``--no-optional-locks`` and covers any git subprocess spawned in turn.
    ``GIT_TERMINAL_PROMPT=0`` and the empty askpass settings guarantee a
    repository needing credentials fails fast instead of blocking the
    request on a prompt that has no terminal to appear on.

    An isolated policy (acquisition, store read, or batch object) also drops every
    inherited ``GIT_*`` variable, isolates user and system Git configuration and
    attributes, disables implicit lazy fetch, and can force SSH batch mode. Those extras
    are not applied to ordinary local reads, which keep honoring the caller's Git
    environment.

    A policy that reads attributes from the empty tree names the tree of *target*'s
    object format in ``GIT_ATTR_SOURCE`` when *target* is a store; a worktree's commands
    read its own attributes, and a spawn with no target has no tree to name.
    """
    env = dict(os.environ)
    for name in _REPO_PINNING_GIT_VARS:
        env.pop(name, None)
    if policy is not None and policy.isolate_user_config:
        # An allowlist, not a denylist. Git reads configuration, protocol policy
        # (GIT_ALLOW_PROTOCOL replaces every protocol.* setting), the default ref
        # format, tracing targets, and helper commands from GIT_* variables, and
        # each release adds more. An isolated spawn inherits none of them and
        # gets exactly the ones set below.
        for name in tuple(env):
            if name.startswith("GIT_"):
                del env[name]
    env["GIT_OPTIONAL_LOCKS"] = "0"
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_ASKPASS"] = ""
    env["SSH_ASKPASS"] = ""
    if policy is not None:
        if policy.isolate_user_config:
            env["GIT_CONFIG_GLOBAL"] = os.devnull
            env["GIT_CONFIG_NOSYSTEM"] = "1"
            # Attributes are not configuration: the system attributes file has its own switch.
            env["GIT_ATTR_NOSYSTEM"] = "1"
        if policy.no_lazy_fetch:
            env["GIT_NO_LAZY_FETCH"] = "1"
        if policy.ssh_batch:
            env["GIT_SSH_COMMAND"] = "ssh -oBatchMode=yes"
        if policy.extra_env:
            env.update(policy.extra_env)
        if policy.attributes_from_empty_tree and isinstance(target, RepositoryStoreTarget):
            env["GIT_ATTR_SOURCE"] = empty_tree_oid(target.object_format)
    return env


async def _read_capped(stream: asyncio.StreamReader | None, max_bytes: int) -> tuple[bytes, bool]:
    """Drain *stream*, stopping once *max_bytes* have been read.

    Returns ``(data, overflowed)``. Draining continues past the cap
    without retaining the excess: a producer blocked on a full pipe would
    never exit, and the caller needs the process to finish so it can be
    reaped.
    """
    if stream is None:
        return b"", False

    chunks: list[bytes] = []
    total = 0
    overflowed = False
    while True:
        chunk = await stream.read(_READ_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            overflowed = True
            continue
        chunks.append(chunk)
    return b"".join(chunks), overflowed


async def _read_until(
    stream: asyncio.StreamReader | None,
    max_bytes: int,
    stop_when: Callable[[bytes], bool],
    stop: Callable[[], None],
) -> tuple[bytes, bool, bool]:
    """Drain *stream* as :func:`_read_capped` does, and end the producer early.

    *stop_when* sees each read in turn and says when enough has been printed; that read is
    kept, *stop* is called once, and the rest is drained without being kept, as it is past
    the cap, which calls *stop* too. Returns ``(data, overflowed, stopped)``.
    """
    if stream is None:
        return b"", False, False

    chunks: list[bytes] = []
    total = 0
    overflowed = stopped = False
    while True:
        chunk = await stream.read(_READ_CHUNK_BYTES)
        if not chunk:
            break
        if overflowed or stopped:
            continue
        total += len(chunk)
        if total > max_bytes:
            overflowed = True
            stop()
            continue
        chunks.append(chunk)
        if stop_when(chunk):
            stopped = True
            stop()
    return b"".join(chunks), overflowed, stopped


async def _read_stderr(
    stream: asyncio.StreamReader | None,
    on_progress: Callable[[GitProgress], None] | None,
) -> tuple[bytes, bool]:
    """Drain stderr for the log, handing progress records to *on_progress* as numbers.

    Without *on_progress* this is the capped drain. With it, a record of the shape
    ``git fetch --progress`` prints is parsed into a :class:`GitProgress` and dropped,
    and only the rest counts toward the cap: a long fetch writes more progress than the
    cap holds, and the error that explains a failure comes after it. No text Git or the
    origin wrote reaches the caller; see :mod:`metabrowser.git.progress`.
    """
    if stream is None or on_progress is None:
        return await _read_capped(stream, _STDERR_MAX_BYTES)
    # Imported where progress is read: every Git read loads this module, a folder's
    # among them, and only a first clone reads progress.
    from metabrowser.git.progress import ProgressSplitter

    splitter = ProgressSplitter(on_progress, _STDERR_MAX_BYTES)
    while chunk := await stream.read(_READ_CHUNK_BYTES):
        splitter.feed(chunk)
    return splitter.finish(), False


async def run_git(
    args: Sequence[str],
    *,
    cwd: Path | None = None,
    target: GitCommandTarget | None = None,
    policy: GitProcessPolicy | None = None,
    timeout_s: float | None = None,
    max_bytes: int | None = None,
    pass_fds: Sequence[int] = (),
    stdin_bytes: bytes | None = None,
    on_progress: Callable[[GitProgress], None] | None = None,
    stop_when: Callable[[bytes], bool] | None = None,
) -> bytes:
    """Run ``git`` with *args* in *cwd* and return raw stdout.

    Bytes, not text: git emits path names as raw bytes in whatever
    encoding the filesystem uses, and the record separators the parsers
    rely on are byte-oriented. Decoding is the parsers' job, where they
    can choose the right granularity and error policy.

    Pass *target* for a core-constructed repository; *cwd* remains the
    path used by local-worktree readers. *timeout_s* and *max_bytes*
    override the selected policy when a caller already named a bound.
    *pass_fds* are descriptors Git inherits, such as a lock it must hold for
    as long as it runs, even if this process dies first. *stdin_bytes* is written
    to Git's stdin, which is then closed, as ``update-ref --stdin`` reads it.
    *on_progress* is called, on the event loop, with each progress record a command
    run with ``--progress`` writes to stderr. It changes nothing else: the deadline,
    the output cap, and what a cancellation kills are the same with or without it.
    *stop_when* is for a caller that can use a prefix and would otherwise wait for Git
    to print what it then throws away: it sees each read of stdout, and once it says
    enough, Git is stopped (:class:`_Stop`) and :class:`GitOutputCutError` carries
    what it printed. A run given it is stopped at the cap too, rather than drained.

    Raises :class:`GitUnavailableError`, :class:`GitTimeoutError`,
    :class:`GitOutputTooLargeError` (:class:`GitOutputCutError` once *stop_when* said
    enough), or :class:`GitCommandError`.

    The time it takes is the request's ``git`` phase in ``Server-Timing``
    (:mod:`metabrowser.server_timing`), and a ``subprocess`` span in the event log
    (:mod:`metabrowser.event_log`): the command without its ``-c`` settings, its
    deadline, and how it ended, with stderr's last lines on a failure and the last
    progress Git reported on a timeout.
    """
    with (
        server_timing.phase("git"),
        event_log.span(
            "subprocess", f"git {_subcommand(args) or ''}".rstrip(), attrs=_loggable(args, policy)
        ) as span,
    ):
        if on_progress is not None and span is not event_log.NULL_SPAN:
            on_progress = _remembering_progress(on_progress, span)
        try:
            return await _run_git(
                args,
                cwd=cwd,
                target=target,
                policy=policy,
                timeout_s=timeout_s,
                max_bytes=max_bytes,
                pass_fds=pass_fds,
                stdin_bytes=stdin_bytes,
                on_progress=on_progress,
                stop_when=stop_when,
            )
        except GitTimeoutError as exc:
            span.end("timeout", error=event_log.describe_error(exc))
            raise
        except GitCommandError as exc:
            # The cause Git's error names, in the vocabulary gh shares
            # (metabrowser.network_cause): a fetch that could not reach its origin says how.
            # An HTTP refusal counts only when Git says it came from the origin, so a local
            # command's "not found" is not taken for GitHub's.
            cause = network_cause.classify(exc.stderr_summary)
            remote = "unable to access" in exc.stderr_summary or "remote:" in exc.stderr_summary
            if cause not in network_cause.TRANSPORT_CAUSES and not remote:
                cause = None
            # The host it failed to reach, so a count of GitHub's failures counts only
            # those (network_cause.is_github_host); only the host, never the URL.
            host = network_cause.named_host(exc.stderr_summary) if cause is not None else None
            span.end(
                "failed",
                exit=exc.returncode,
                stderr_tail=event_log.redact(exc.stderr_summary),
                **({"cause": cause} if cause is not None else {}),
                **({"host": host} if host is not None else {}),
            )
            raise


# Git config keys whose values carry credentials or custom auth headers (such as
# ``http.extraheader`` or ``http.<url>.extraheader``), redacted completely when passed
# via post-subcommand ``-c``/``--config`` or ``git config``.
_SENSITIVE_GIT_CONFIG_KEY: Final = re.compile(
    r"(?i)(?:^|\.)extraheader$|(?:authorization|token|password|passwd|secret|api[-_]?key|credential|private[-_]?key|session|cookie)(?!file\b)"
)
# Options of ``git config`` that consume the following word as their own value rather than
# a config key (so e.g. ``git config -f /tmp/cfg http.extraheader <val>`` still finds the
# key).
_GIT_CONFIG_VALUED_OPTIONS: Final = frozenset(
    {"-f", "--file", "--blob", "-t", "--type", "--default", "--comment", "--value", "--url"}
)
# Git 2.46+ subcommands of ``git config`` that appear before the config key.
_GIT_CONFIG_SUBCOMMANDS: Final = frozenset(
    {"set", "get", "list", "unset", "rename-section", "remove-section", "edit"}
)


def _redact_git_config_setting(raw: str) -> str:
    """Redact a ``key=value`` Git configuration setting when its key is sensitive."""

    key, eq, value = raw.partition("=")
    if eq and _SENSITIVE_GIT_CONFIG_KEY.search(key.strip()):
        return f"{key}=[redacted]"
    if eq:
        return f"{key}={event_log.redact_secrets(value)}"
    return event_log.redact_secrets(raw)


def _drop_global_config_flags(args: Sequence[str]) -> list[str]:
    """Strip pre-command ``-c`` and ``--config-env`` pairs when no subcommand is present."""

    kept: list[str] = []
    rest = iter(args)
    for arg in rest:
        if arg in {"-c", "--config-env"}:
            next(rest, None)
            continue
        if arg.startswith("--config-env=") or (arg.startswith("-c") and len(arg) > 2):
            continue
        kept.append(arg)
    return kept


def _loggable(args: Sequence[str], policy: GitProcessPolicy | None) -> dict[str, object]:
    """A Git command line as the event log records it: from the command on, secret-redacted.

    Pre-subcommand ``-c`` / ``--config-env`` flags are dropped (including when no subcommand
    appears, e.g. ``git -c ... --version``). Post-subcommand ``-c``/``--config`` settings
    and ``git config`` key/value pairs (including ``--file``/``-f``, ``--type``, and Git
    2.46+ ``git config set``) redact sensitive keys such as ``http.extraheader`` in full
    before general secret redaction.
    """

    index = _command_index(args)
    raw_words: Sequence[str] = (
        args[index:] if index is not None else _drop_global_config_flags(args)
    )
    subcommand = raw_words[0] if index is not None and raw_words else ""

    words: list[str] = []
    rest = iter(raw_words)
    after_dashdash = False
    seen_config_subcmd = False
    seen_config_key = False
    redact_next_config_value = False
    for idx, arg in enumerate(rest):
        if not after_dashdash and arg == "--":
            after_dashdash = True
            words.append(arg)
            continue
        if not after_dashdash and arg in {"-c", "--config", "--config-env"}:
            words.append(arg)
            value = next(rest, None)
            if value is not None:
                words.append(_redact_git_config_setting(value))
            continue
        if not after_dashdash and arg.startswith(("--config=", "--config-env=")):
            opt, _, value = arg.partition("=")
            words.append(f"{opt}={_redact_git_config_setting(value)}")
            continue
        if not after_dashdash and arg.startswith("-c") and len(arg) > 2 and "=" in arg[2:]:
            words.append(f"-c{_redact_git_config_setting(arg[2:])}")
            continue
        if subcommand == "config" and idx > 0:
            if not after_dashdash and arg in _GIT_CONFIG_VALUED_OPTIONS:
                words.append(arg)
                opt_val = next(rest, None)
                if opt_val is not None:
                    words.append(event_log.redact_secrets(opt_val))
                continue
            if not after_dashdash and arg.startswith("-"):
                words.append(event_log.redact_secrets(arg))
                continue
            if redact_next_config_value:
                words.append("[redacted]")
                redact_next_config_value = False
                continue
            if not seen_config_key and not seen_config_subcmd and arg in _GIT_CONFIG_SUBCOMMANDS:
                seen_config_subcmd = True
                words.append(event_log.redact_secrets(arg))
                continue
            seen_config_key = True
            words.append(event_log.redact_secrets(arg))
            if _SENSITIVE_GIT_CONFIG_KEY.search(arg.strip()):
                redact_next_config_value = True
            continue
        words.append(event_log.redact_secrets(arg))

    attrs: dict[str, object] = {"args": words}
    if policy is not None:
        attrs["timeout_s"] = policy.timeout_s
    return attrs


def _remembering_progress(
    on_progress: Callable[[GitProgress], None], span: event_log.Span
) -> Callable[[GitProgress], None]:
    """*on_progress*, also keeping the latest record on *span*: where a timeout stalled."""

    def remember(progress: GitProgress) -> None:
        stage = getattr(progress.stage, "value", progress.stage)
        total = "" if progress.total is None else f"/{progress.total}"
        span.set(progress=f"{stage} {progress.done}{total}")
        on_progress(progress)

    return remember


async def _run_git(
    args: Sequence[str],
    *,
    cwd: Path | None,
    target: GitCommandTarget | None,
    policy: GitProcessPolicy | None,
    timeout_s: float | None,
    max_bytes: int | None,
    pass_fds: Sequence[int],
    stdin_bytes: bytes | None,
    on_progress: Callable[[GitProgress], None] | None,
    stop_when: Callable[[bytes], bool] | None,
) -> bytes:
    chosen = policy if policy is not None else _default_policy(target)
    proc = await spawn_git_process(
        args,
        release_on_exit=False,
        cwd=cwd,
        target=target,
        policy=chosen,
        pass_fds=pass_fds,
        pipe_stdin=stdin_bytes is not None,
    )
    timeout = chosen.timeout_s if timeout_s is None else timeout_s
    max_bytes = chosen.max_bytes if max_bytes is None else max_bytes

    stopper = None if stop_when is None else _Stop(proc)

    async def read_stdout() -> tuple[bytes, bool, bool]:
        if stop_when is None or stopper is None:
            data, over = await _read_capped(proc.stdout, max_bytes)
            return data, over, False
        return await _read_until(proc.stdout, max_bytes, stop_when, stopper)

    # stdout and stderr are drained concurrently. Reading them in
    # sequence deadlocks as soon as git fills the pipe we are not
    # reading, which a repository with a lot of output will do.
    stdout_task = asyncio.ensure_future(read_stdout())
    stderr_task = asyncio.ensure_future(_read_stderr(proc.stderr, on_progress))

    async def feed_stdin() -> None:
        if stdin_bytes is None or proc.stdin is None:
            return
        # A Git that exits early closes its end; its exit status says why.
        with contextlib.suppress(BrokenPipeError, ConnectionResetError):
            proc.stdin.write(stdin_bytes)
            await proc.stdin.drain()
        proc.stdin.close()

    try:
        _fed, (stdout, overflowed, stopped), (stderr, _), returncode = await asyncio.wait_for(
            asyncio.gather(feed_stdin(), stdout_task, stderr_task, proc.wait()),
            timeout=timeout,
        )
        try:
            await complete_process_group(proc)
        except OSError as failure:
            raise GitUnavailableError("could not confirm git process cleanup") from failure
    except TimeoutError:
        stdout_task.cancel()
        stderr_task.cancel()
        await terminate_git_process(proc, preserve_error=True)
        raise GitTimeoutError(
            f"git {' '.join(args)} exceeded {timeout:g}s and was terminated"
        ) from None
    except BaseException:
        # A genuine cancellation — the client disconnected, or the server
        # is shutting down — or anything else that stopped the wait. Reap the
        # child so it cannot outlive the request, then let the exception
        # continue to propagate; converting a cancellation to a GitError
        # would swallow the shutdown signal.
        stdout_task.cancel()
        stderr_task.cancel()
        await terminate_git_process(proc, preserve_error=True)
        raise
    finally:
        if stopper is not None:
            stopper.cancel()

    if overflowed:
        raise GitOutputTooLargeError(
            f"git {' '.join(args)} produced more than {max_bytes} bytes on stdout"
        )
    if stopped:
        raise GitOutputCutError(
            f"git {' '.join(args)} was stopped after {len(stdout)} bytes", stdout
        )

    if returncode != 0:
        stderr_summary = stderr.decode("utf-8", errors="replace").strip()
        # DEBUG, because a non-zero exit is a result this layer hands back,
        # not an event it can rank. Most of them are deliberate probes:
        # discovery asks whether the served root is a repository at all,
        # HEAD resolution distinguishes detached from unborn by exit code,
        # and the history scope tries every candidate ref and keeps the ones
        # that resolve. Ranking each of those as INFO put a line in the
        # terminal every few seconds for anyone browsing a directory that is
        # not a repository. Callers that treat a failure as a failure log it
        # themselves, with :func:`failure_detail` for this same text.
        log.debug("git %s exited %s: %s", " ".join(args), returncode, loggable(stderr_summary))
        raise GitCommandError(args, returncode, stderr_summary, stdout)

    return stdout


def _target_prefix_and_cwd(target: GitCommandTarget) -> tuple[tuple[str, ...], Path]:
    match target:
        case AttachedWorktreeTarget(worktree=worktree, git_dir=git_dir):
            return ("--git-dir", str(git_dir), "--work-tree", str(worktree)), worktree
        case RepositoryStoreTarget(git_dir=git_dir):
            return ("--git-dir", str(git_dir)), git_dir


def _stdin_for_policy(policy: GitProcessPolicy, *, pipe_stdin: bool) -> int | None:
    if pipe_stdin or policy.stdin == "pipe":
        return asyncio.subprocess.PIPE
    if policy.stdin == "devnull":
        return subprocess.DEVNULL
    return None


async def spawn_git_process(
    args: Sequence[str],
    *,
    cwd: Path | None = None,
    target: GitCommandTarget | None = None,
    policy: GitProcessPolicy | None = None,
    pipe_stdin: bool = False,
    pass_fds: Sequence[int] = (),
    release_on_exit: bool = True,
) -> asyncio.subprocess.Process:
    """Start a sanitized Git process whose streams the caller owns.

    Long-lived streaming consumers cannot use :func:`run_git`, which
    drains and buffers a complete command. They still use this seam so
    executable lookup, environment isolation, fixed arguments, and
    spawn-failure translation remain identical to ordinary requests.
    ``pipe_stdin`` is reserved for bounded, validated input such as a
    resolved history scope. A streaming caller can wait on the process directly;
    the bounded runner instead owns cleanup until its output readers have finished.
    """
    if target is not None and cwd is not None:
        raise TypeError("pass target or cwd, not both")
    if target is None and cwd is None:
        raise TypeError("run_git requires cwd or target")

    chosen = policy if policy is not None else _default_policy(target)
    _require_no_lazy_fetch(target, chosen)
    _require_no_configured_program(target, args, chosen)
    exe = git_executable()
    if exe is None:
        raise GitUnavailableError("git executable not found on PATH")

    prefix: tuple[str, ...] = ()
    work_cwd = cwd
    if target is not None:
        prefix, work_cwd = _target_prefix_and_cwd(target)
    assert work_cwd is not None

    argv = (exe, *GIT_COMMON_ARGS, *prefix, *args)
    child_umask = chosen.child_umask if chosen.child_umask is not None else -1
    env = git_environment(chosen, target=target)
    if chosen.isolate_user_config:
        # A command with no ``--git-dir`` (``ls-remote``, ``init``) still runs
        # repository discovery from its working directory, and a repository that
        # encloses it would lend its local configuration, ``url.*.insteadOf``
        # included. A ceiling is never the directory discovery starts in, so name
        # the parent: Git looks at the working directory and no higher. Resolved,
        # because Git compares the ceiling against its physical working directory.
        env["GIT_CEILING_DIRECTORIES"] = str(Path(work_cwd).resolve().parent)
    try:
        from metabrowser.storage_lease import inherited_cache_use

        with inherited_cache_use(work_cwd) as cache_fds:
            proc = await spawn_tool(
                argv,
                own_group=chosen.own_process_group and os.name == "posix",
                cwd=work_cwd,
                env=env,
                stdin=_stdin_for_policy(chosen, pipe_stdin=pipe_stdin),
                umask=child_umask,
                pass_fds=(*pass_fds, *cache_fds),
                on_started=server_timing.git_process_started,
            )
        if release_on_exit and (guardian := darwin_group.owner(proc)) is not None:
            guardian.release_on_exit(proc)
        return proc
    except ProcessGroupsStoppedError as exc:
        # Not a failed spawn: none was tried, and the words are this module's own.
        raise GitUnavailableError(f"could not run git: {exc}") from exc
    except OSError as exc:
        # Spawn itself failed — a missing cwd, a permissions problem, or
        # process-table exhaustion. Nothing downstream can distinguish
        # these usefully, so they collapse into one typed failure. The
        # operating system's words can name the working directory, so they
        # reach the log and the cause, never the error's text.
        log.warning("could not run git: %s", exc)
        raise GitUnavailableError("could not run git") from exc


async def kill_when_spawned(spawn: asyncio.Future[asyncio.subprocess.Process]) -> None:
    """Wait out a spawn that a cancellation interrupted, then kill what it started."""

    while not spawn.done():
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.wait({spawn})
    if spawn.cancelled() or spawn.exception() is not None:
        return
    await terminate_git_process(spawn.result(), preserve_error=True)


async def run_git_at(
    args: Sequence[str],
    location: GitLocation,
    *,
    policy: GitProcessPolicy | None = None,
    timeout_s: float | None = None,
    max_bytes: int | None = None,
    stdin_bytes: bytes | None = None,
    stop_when: Callable[[bytes], bool] | None = None,
) -> bytes:
    """Run ``git`` at *location*, applying store isolation when it is a pin.

    *stdin_bytes* and *stop_when* are as :func:`run_git` takes them.
    """

    return await run_git(
        [*location.config_args, *args],
        cwd=location.cwd,
        target=location.target,
        policy=policy if policy is not None else location.read_policy,
        timeout_s=timeout_s,
        max_bytes=max_bytes,
        stdin_bytes=stdin_bytes,
        stop_when=stop_when,
    )


async def spawn_git_at(
    args: Sequence[str],
    location: GitLocation,
    *,
    policy: GitProcessPolicy | None = None,
    pipe_stdin: bool = False,
    release_on_exit: bool = True,
) -> asyncio.subprocess.Process:
    """Start a Git process at *location*, applying store isolation when pinned."""

    return await spawn_git_process(
        [*location.config_args, *args],
        cwd=location.cwd,
        target=location.target,
        policy=policy if policy is not None else location.read_policy,
        pipe_stdin=pipe_stdin,
        release_on_exit=release_on_exit,
    )


async def stream_git_nul_tokens(
    location: GitLocation,
    args: Sequence[str],
    *,
    on_token: Callable[[bytes], None],
    timeout_s: float,
    max_record_bytes: int = 1024 * 1024,
    max_total_bytes: int = 32 * 1024 * 1024,
    policy: GitProcessPolicy | None = None,
    stdin_bytes: bytes | None = None,
    skip_empty: bool = True,
) -> tuple[int, bytes]:
    """Stream NUL-delimited stdout tokens from ``git`` at *location* with hard bounds.

    Reuses :func:`spawn_git_at` (which applies store isolation and calls
    :func:`server_timing.git_process_started`), records the ``git`` timing phase and
    subprocess event-log span, and kills/reaps the process group on timeout, byte-limit
    overflow, callback failure, or cancellation.
    """
    chosen = policy if policy is not None else location.read_policy
    full_args = [*location.config_args, *args]
    attrs = _loggable(full_args, chosen)
    attrs["timeout_s"] = timeout_s
    with (
        server_timing.phase("git"),
        event_log.span(
            "subprocess",
            f"git {_subcommand(full_args) or ''}".rstrip(),
            attrs=attrs,
        ) as span,
    ):
        proc = await spawn_git_at(
            args,
            location,
            policy=chosen,
            pipe_stdin=stdin_bytes is not None,
            release_on_exit=False,
        )
        total_bytes = 0
        token_count = 0

        async def _feed_stdin() -> None:
            if stdin_bytes is None or proc.stdin is None:
                return
            with contextlib.suppress(BrokenPipeError, ConnectionResetError):
                proc.stdin.write(stdin_bytes)
                await proc.stdin.drain()
            proc.stdin.close()

        async def _consume_stdout() -> None:
            nonlocal total_bytes, token_count
            stream = proc.stdout
            if stream is None:
                return
            buf = bytearray()
            while chunk := await stream.read(_READ_CHUNK_BYTES):
                total_bytes += len(chunk)
                if total_bytes > max_total_bytes:
                    raise GitOutputTooLargeError(
                        f"git {' '.join(args)} produced more than {max_total_bytes} bytes on stdout"
                    )
                buf.extend(chunk)
                start = 0
                while True:
                    nul = buf.find(b"\x00", start)
                    if nul < 0:
                        break
                    record_len = nul - start
                    if record_len > max_record_bytes:
                        raise GitOutputTooLargeError(
                            f"git {' '.join(args)} emitted a record exceeding "
                            f"{max_record_bytes} bytes"
                        )
                    token = bytes(buf[start:nul])
                    start = nul + 1
                    if token or not skip_empty:
                        token_count += 1
                        on_token(token)
                if start > 0:
                    del buf[:start]
                if len(buf) > max_record_bytes:
                    raise GitOutputTooLargeError(
                        f"git {' '.join(args)} emitted a record exceeding {max_record_bytes} bytes"
                    )
            if buf:
                if len(buf) > max_record_bytes:
                    raise GitOutputTooLargeError(
                        f"git {' '.join(args)} emitted a record exceeding {max_record_bytes} bytes"
                    )
                token = bytes(buf)
                if token or not skip_empty:
                    token_count += 1
                    on_token(token)

        stdin_task = asyncio.ensure_future(_feed_stdin())
        stdout_task = asyncio.ensure_future(_consume_stdout())
        stderr_task = asyncio.ensure_future(_read_capped(proc.stderr, _STDERR_MAX_BYTES))
        try:
            _fed, _, (stderr, _), returncode = await asyncio.wait_for(
                asyncio.gather(stdin_task, stdout_task, stderr_task, proc.wait()),
                timeout=timeout_s,
            )
            try:
                await complete_process_group(proc)
            except OSError as failure:
                raise GitUnavailableError("could not confirm git process cleanup") from failure
        except TimeoutError:
            stdin_task.cancel()
            stdout_task.cancel()
            stderr_task.cancel()
            await terminate_git_process(proc, preserve_error=True)
            for task in (stdin_task, stdout_task, stderr_task):
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task
            exc = GitTimeoutError(
                f"git {' '.join(args)} exceeded {timeout_s:g}s and was terminated"
            )
            span.end("timeout", error=event_log.describe_error(exc))
            raise exc from None
        except BaseException as exc:
            stdin_task.cancel()
            stdout_task.cancel()
            stderr_task.cancel()
            await terminate_git_process(proc, preserve_error=True)
            for task in (stdin_task, stdout_task, stderr_task):
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task
            if isinstance(exc, GitOutputTooLargeError):
                span.end("failed", error=event_log.describe_error(exc))
            raise

        span.stop()
        span.set(exit=returncode, stdout_bytes=total_bytes, stdout_tokens=token_count)
        if returncode != 0:
            span.note_failure("exit", event_log.stderr_tail(stderr))
        return returncode, stderr


async def terminate_git_process(
    proc: asyncio.subprocess.Process, *, preserve_error: bool = False
) -> None:
    """Kill *proc* and reap it, so a timeout cannot leak a child.

    ``proc.wait()`` after ``kill()`` is what actually reaps; skipping it
    leaves a zombie for the lifetime of the server.
    """
    guardian = darwin_group.owner(proc)
    if guardian is not None:
        try:
            await guardian.finish(preserve_cancellation=False, discard=proc)
        except OSError as failure:
            if not preserve_error:
                raise
            log.error("Darwin cleanup while unwinding was not confirmed: %s", failure)
        return
    if proc.returncode is not None:
        _reaped(proc)
        return
    _kill(proc)
    # The request may be cancelled again while reaping. The child is
    # already signalled by then, and re-raising here would replace the
    # original failure with a cancellation from the cleanup path.
    with contextlib.suppress(asyncio.CancelledError):
        await proc.wait()
    _reaped(proc)


def _kill(proc: asyncio.subprocess.Process) -> None:
    """Send *proc*, or the group it leads, SIGKILL; reaping it is the caller's."""
    _signal(proc, signal.SIGKILL)


def _signal(proc: asyncio.subprocess.Process, signum: int) -> None:
    guardian = darwin_group.owner(proc)
    if guardian is not None:
        guardian.stop()
        return
    if proc.returncode is not None:
        return
    # The process may exit between the returncode check and the signal.
    with contextlib.suppress(ProcessLookupError):
        if _leads_its_own_group(proc.pid):
            os.killpg(proc.pid, signum)
        else:
            proc.send_signal(signum)


# How long a run stopped early has to exit on SIGTERM before it is sent SIGKILL. Git's
# handlers for SIGTERM and SIGPIPE remove the lock files it holds and exit; SIGKILL leaves
# them, as a textconv cache's notes ref lock showed in review (fixed in 1f251b068).
_STOP_GRACE_S: Final[float] = 0.5
_STOP_SIGNAL: Final[int] = signal.SIGTERM


class _Stop:
    """Stop a run that has printed enough: SIGTERM, then SIGKILL if it outlives the grace.

    A process that leads its own group is killed with its group at once, as a timeout kills
    it, because once a leader exits on SIGTERM its group can no longer be named by it.
    """

    __slots__ = ("_later", "_proc", "_sent")

    def __init__(self, proc: asyncio.subprocess.Process) -> None:
        self._proc = proc
        self._sent = False
        self._later: asyncio.TimerHandle | None = None

    def __call__(self) -> None:
        if self._sent:
            return
        self._sent = True
        if darwin_group.owner(self._proc) is not None or _leads_its_own_group(self._proc.pid):
            _kill(self._proc)
            return
        _signal(self._proc, _STOP_SIGNAL)
        self._later = asyncio.get_running_loop().call_later(_STOP_GRACE_S, _kill, self._proc)

    def cancel(self) -> None:
        if self._later is not None:
            self._later.cancel()


def _leads_its_own_group(pid: int) -> bool:
    """Whether *pid* was started with ``own_process_group``.

    Read from the process rather than remembered, so a caller holding only the
    ``Process`` can still kill the whole group. An unreaped child keeps its group
    id, so this is exact until :func:`terminate_git_process` reaps it.
    """
    if os.name != "posix":
        return False
    try:
        return os.getpgid(pid) == pid
    except ProcessLookupError:
        return False


def attached_worktree_target(*, worktree: Path, git_dir: Path) -> AttachedWorktreeTarget:
    """Validate and freeze one attached worktree plus its Git directory."""
    resolved_worktree = worktree.expanduser().resolve()
    resolved_git_dir = git_dir.expanduser().resolve()
    if not resolved_worktree.is_dir():
        raise GitUnavailableError(f"worktree is not a directory: {resolved_worktree}")
    if not resolved_git_dir.exists():
        raise GitUnavailableError(f"git directory does not exist: {resolved_git_dir}")
    return AttachedWorktreeTarget(worktree=resolved_worktree, git_dir=resolved_git_dir)


def repository_store_target(*, git_dir: Path) -> RepositoryStoreTarget:
    """Validate and freeze one worktree-free repository store, with its object format."""
    resolved = git_dir.expanduser().resolve()
    if not resolved.is_dir():
        raise GitUnavailableError(f"repository store is not a directory: {resolved}")
    return RepositoryStoreTarget(git_dir=resolved, object_format=_store_object_format(resolved))


def parse_git_version(text: str) -> tuple[int, int, int] | None:
    """Parse the first line of ``git version`` output.

    A missing patch component is 0. Apple, Windows, and untagged suffixes
    after the matched numbers are ignored. Anything that does not match is
    below every floor.
    """
    first = text.splitlines()[0] if text else ""
    match = _GIT_VERSION.match(first)
    if match is None:
        return None
    return (int(match.group(1)), int(match.group(2)), int(match.group(3) or 0))


def acquisition_allowed(version: tuple[int, int, int] | None) -> bool:
    """Return True when *version* meets the acquisition security floor."""
    if version is None:
        return False
    if version < ACQUISITION_MINIMUM:
        return False
    track = f"{version[0]}.{version[1]}"
    if track in ACQUISITION_PATCHED_TRACKS:
        return version >= ACQUISITION_PATCHED_TRACKS[track]
    return version >= ACQUISITION_NEWEST_PATCHED


def acquisition_gate_as_fixture(version_output: str) -> dict[str, bool]:
    """Project a version string into the git-version-gates fixture expected object."""
    return {"acquisition": acquisition_allowed(parse_git_version(version_output))}


def parsed_git_version_as_fixture(version_output: str) -> list[int] | None:
    """Project a version string into the fixture's ``parsed`` list."""
    version = parse_git_version(version_output)
    return list(version) if version is not None else None


def required_acquisition_version_label() -> str:
    major, minor, patch = ACQUISITION_MINIMUM
    newest = ".".join(str(part) for part in ACQUISITION_NEWEST_PATCHED)
    return f"{major}.{minor}.{patch} or a patched release at least {newest} on a newer track"


# Where to get a Git that meets the floors, for a Git that no package manager this module
# recognizes installed.
GIT_DOWNLOAD_PAGE: Final = "https://git-scm.com/downloads"


def git_upgrade_remedy(executable: str | None) -> Remedy:
    """The step that brings the Git at *executable* up to the floors, or installs one.

    Homebrew and MacPorts upgrade their own. Apple's Git, ``/usr/bin/git`` from the
    Command Line Tools or Xcode, changes only with them and can trail Git's security
    releases (Xcode 26.6 had 2.50.1, Apple Git-155, on 2026-11-18), so the step installs
    Homebrew's, which a login shell with Homebrew's ``bin`` first on ``PATH`` finds first.
    """

    from metabrowser.tool_install import Remedy, install_method

    if executable is None:
        return Remedy("Install Git.", url=GIT_DOWNLOAD_PAGE)
    method = install_method(executable)
    if method == "homebrew":
        return Remedy("Upgrade Homebrew's Git.", command="brew upgrade git")
    if method == "macports":
        return Remedy("Upgrade MacPorts' Git.", command="sudo port upgrade git")
    if method == "apple":
        return Remedy(
            "Apple's Git changes only with the Command Line Tools or Xcode: install Git with "
            "Homebrew, and keep Homebrew's bin before /usr/bin on PATH.",
            command="brew install git",
        )
    return Remedy(
        "Update Git with the package manager that installed it, or from Git's downloads.",
        url=GIT_DOWNLOAD_PAGE,
    )


@cache
def detect_git_version() -> tuple[tuple[int, int, int] | None, str]:
    """Return ``(parsed, first line)`` from the installed ``git version``."""
    exe = git_executable()
    if exe is None:
        return None, ""
    try:
        completed = subprocess.run(
            [exe, "version"],
            check=False,
            capture_output=True,
            text=True,
            env=git_environment(ACQUISITION_POLICY),
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None, ""
    raw = completed.stdout.splitlines()[0] if completed.stdout else ""
    return parse_git_version(raw), raw


def require_acquisition_git() -> tuple[int, int, int]:
    """Return the installed Git version, or raise if it is absent or below the floor."""
    version, raw = detect_git_version()
    if version is None or not acquisition_allowed(version):
        detected = None if git_executable() is None else raw
        raise UnsupportedGitVersionError(detected, required_acquisition_version_label())
    return version


__all__ = [
    "ACQUISITION_MINIMUM",
    "ACQUISITION_NEWEST_PATCHED",
    "ACQUISITION_PATCHED_TRACKS",
    "ACQUISITION_POLICY",
    "BATCH_OBJECT_POLICY",
    "GIT_ACQUISITION_TIMEOUT_S",
    "GIT_DISABLE_MAILMAP_ARGS",
    "GIT_NO_DRIVER_ARGS",
    "GIT_NO_SIGNATURE_ARGS",
    "GIT_NO_SUBMODULE_DIFF_ARGS",
    "GIT_NO_CONFIGURED_FORMAT_ARGS",
    "GIT_NO_HOOK_ARGS",
    "GitCommandError",
    "GitError",
    "GitLocation",
    "GitOutputCutError",
    "GitOutputTooLargeError",
    "GitProcessPolicy",
    "GitTimeoutError",
    "GitUnavailableError",
    "OBJECT_FORMATS",
    "ProcessGroupsStoppedError",
    "ObjectFormat",
    "READ_POLICY",
    "SPAWN_WAIT_S",
    "STORE_READ_POLICY",
    "GIT_DOWNLOAD_PAGE",
    "UnsupportedGitVersionError",
    "acquisition_allowed",
    "acquisition_gate_as_fixture",
    "as_location",
    "attached_worktree_target",
    "detect_git_version",
    "empty_tree_oid",
    "failure_detail",
    "git_environment",
    "git_executable",
    "git_upgrade_remedy",
    "complete_process_group",
    "kill_live_process_groups",
    "kill_when_spawned",
    "loggable",
    "parse_git_version",
    "parsed_git_version_as_fixture",
    "read_chunk_bytes",
    "repository_store_target",
    "require_acquisition_git",
    "run_git",
    "run_git_at",
    "spawn_git_at",
    "spawn_git_process",
    "spawn_tool",
    "stop_process_groups",
    "stream_git_nul_tokens",
    "terminate_git_process",
]
