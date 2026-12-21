"""Bounded read-only GitHub identity for the currently served repository."""

from __future__ import annotations

import asyncio
import configparser
import os
import re
import stat
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple, TypedDict
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from metabrowser.directory_content import DirectoryRef

# Keep first-paint repository discovery bounded even for corrupt metadata.
MAX_GIT_POINTER_BYTES = 4 * 1024
MAX_GIT_CONFIG_BYTES = 1024 * 1024
MAX_PACKED_REFS_BYTES = 8 * 1024 * 1024
_FULL_REVISION_RE = re.compile(r"^[0-9a-fA-F]{40}$")
_REPOSITORY_PART_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


REMOTE_SECTION = re.compile(r'^remote\s+"(.*)"$', re.IGNORECASE | re.DOTALL)

_REMOTE_NAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._/-]{0,254}$")


class RepositoryContext(TypedDict):
    """Public-safe GitHub identity used to verify localizable repository URLs."""

    branch: str | None
    # Whether the checked-out branch corresponds to the same-named branch at origin.
    # Matching tips or explicit tracking establish it; a mirror's branch is origin's.
    branch_on_origin: bool
    host: str
    name: str
    owner: str
    revision: str
    served_prefix: str


def discover_repository_context(served_root: Path) -> RepositoryContext | None:
    """Return verified GitHub identity without invoking Git or exposing local paths."""

    root = served_root.resolve()
    git_root = find_git_root(root)
    if git_root is None:
        return None
    git_dir = resolve_git_dir(git_root)
    if git_dir is None:
        return None
    common_dir = resolve_common_dir(git_dir)
    config = _read_git_config(common_dir / "config")
    if config is None:
        return None
    remote = _parse_github_remote(config.get('remote "origin"', "url", fallback="").strip())
    if remote is None:
        return None
    owner, name = remote
    head = _read_head(git_dir, common_dir)
    if head is None:
        return None
    branch, revision = head
    on_origin = False
    if branch is not None:
        remote_tip = _read_reference(git_dir, common_dir, f"refs/remotes/origin/{branch}")
        tracking = f'branch "{branch}"'
        on_origin = remote_tip is not None and (
            remote_tip.lower() == revision.lower()
            or (
                config.get(tracking, "remote", fallback="") == "origin"
                and config.get(tracking, "merge", fallback="") == f"refs/heads/{branch}"
            )
        )
    try:
        served_prefix = root.relative_to(git_root).as_posix()
    except ValueError:
        return None
    return RepositoryContext(
        branch=branch,
        branch_on_origin=on_origin,
        host="github.com",
        name=name,
        owner=owner,
        revision=revision.lower(),
        served_prefix="" if served_prefix == "." else served_prefix,
    )


class CheckedOutHead(NamedTuple):
    """Where a checkout's ``HEAD`` is: its branch, ``None`` when detached, and its commit."""

    branch: str | None
    revision: str


def checked_out_head(root: Path) -> CheckedOutHead | None:
    """Read the checkout's ``HEAD`` without running Git, or ``None`` when it names no commit.

    The working tree's revision row names it: the branch the files on disk are on, or the
    commit a detached ``HEAD`` is at (``static/source-ref-selector.js``).
    """
    git_dir = resolve_git_dir(root)
    if git_dir is None:
        return None
    head = _read_head(git_dir, resolve_common_dir(git_dir))
    if head is None:
        return None
    branch, revision = head
    return CheckedOutHead(branch=branch, revision=revision.lower())


def is_checkout_root(root: Path) -> bool:
    """Whether *root* holds a ``.git`` entry: the cheap test that it is a checkout's root.

    Git's own answer is not asked, so a ``.git`` that Git refuses, a repository another user
    owns for one, still counts: this is what the folder is on disk, the test the Commits tab
    is drawn by and the kind ``GET /api/identity`` gives a folder (``git`` or ``folder``).
    A checkout's subfolder is not one, and neither is a folder with no ``.git`` of its own,
    however deep in a repository.
    """

    try:
        return (root / ".git").exists()
    except OSError:
        return False


async def offers_git_repo_root(directory: DirectoryRef) -> bool:
    """Offer a root-only Git folder view when *directory* is a Git repository's root.

    Returns ``False`` for any subfolder (``directory.parts`` non-empty), ``True`` for a
    pinned Git revision root (mirror or checkout ``--ref``, where ``filesystem_root`` is
    ``None``), and checks :func:`is_checkout_root` off the event loop for filesystem roots.
    """

    if directory.parts:
        return False
    root = directory.filesystem_root
    if root is None:
        return True
    return await asyncio.to_thread(is_checkout_root, root)


def find_git_root(start: Path) -> Path | None:
    for candidate in (start, *start.parents):
        if (candidate / ".git").exists():
            return candidate
    return None


def resolve_git_dir(git_root: Path) -> Path | None:
    marker = git_root / ".git"
    if marker.is_dir():
        return marker.resolve()
    if not marker.is_file():
        return None
    pointer = read_bounded_text(marker, MAX_GIT_POINTER_BYTES)
    if pointer is None or not pointer.startswith("gitdir:"):
        return None
    raw_path = pointer.removeprefix("gitdir:").strip()
    if not raw_path or "\0" in raw_path:
        return None
    return (git_root / raw_path).resolve()


def resolve_common_dir(git_dir: Path) -> Path:
    pointer = read_bounded_text(git_dir / "commondir", MAX_GIT_POINTER_BYTES)
    if pointer is None:
        return git_dir
    raw_path = pointer.strip()
    return (git_dir / raw_path).resolve() if raw_path and "\0" not in raw_path else git_dir


def checkout_common_dir(root: Path) -> Path | None:
    """The directory holding the objects of the checkout at *root*, or ``None``.

    A checkout has ``.git``, a directory or for a linked worktree a file naming one, and
    that directory's ``commondir`` file names where its objects are. A path that is itself
    a Git directory, such as a bare clone, is taken as it is.
    """

    try:
        if os.path.lexists(root / ".git"):
            git_dir = resolve_git_dir(root)
        elif read_bounded_text(root / "HEAD", MAX_GIT_POINTER_BYTES) is not None:
            git_dir = root
        else:
            return None
        return None if git_dir is None else resolve_common_dir(git_dir)
    except (OSError, RuntimeError):
        # A symbolic link that loops, as a planted ``.git`` can be.
        return None


def read_checkout_config(common_dir: Path) -> configparser.ConfigParser | None:
    """The checkout's own configuration file, as data; never Git's reading of it.

    Lines are stripped first, because the parser reads a more indented line as a
    continuation of the key above it, which would hide a setting. ``[include]`` is not
    followed: what decides anything here is also on disk, as a ``.promisor`` pack.
    """

    source = read_bounded_text(common_dir / "config", MAX_GIT_CONFIG_BYTES)
    if source is None:
        return None
    parser = configparser.ConfigParser(
        interpolation=None, strict=False, allow_no_value=True, delimiters=("=",)
    )
    try:
        parser.read_string("\n".join(line.strip() for line in source.splitlines()))
    except (configparser.Error, ValueError):
        return None
    return parser


def checkout_remote_urls(parser: configparser.ConfigParser) -> list[tuple[str, str]]:
    """Each ``remote.<name>.url`` with a name usable as a ref path, ``origin`` first."""

    found: list[tuple[str, str]] = []
    for section in parser.sections():
        matched = REMOTE_SECTION.match(section)
        if matched is None:
            continue
        url = parser.get(section, "url", fallback=None)
        name = matched.group(1)
        if url and _REMOTE_NAME.fullmatch(name) and ".." not in name:
            found.append((name, url.strip().strip('"')))
    return sorted(found, key=lambda pair: (pair[0] != "origin", pair[0]))


def checkout_root_for_common_dir(common_dir: Path) -> Path:
    """What every worktree of the repository shares, and where a relative remote resolves.

    A linked worktree can be removed while the objects stay, so the name shown should
    outlast it; a bare clone's root is its Git directory.
    """

    return common_dir.parent if common_dir.name == ".git" else common_dir


def read_checkout_origin_url(root: Path) -> tuple[str, Path] | None:
    """The URL the ``origin`` remote of the checkout at *root* names, and what it is relative to."""

    try:
        resolved = root.expanduser().resolve()
    except (OSError, RuntimeError):
        return None
    common_dir = checkout_common_dir(resolved)
    parser = None if common_dir is None else read_checkout_config(common_dir)
    if common_dir is None or parser is None:
        return None
    for name, url in checkout_remote_urls(parser):
        if name == "origin":
            return url, checkout_root_for_common_dir(common_dir)
    return None


def _read_git_config(config_path: Path) -> configparser.ConfigParser | None:
    source = read_bounded_text(config_path, MAX_GIT_CONFIG_BYTES)
    if source is None:
        return None
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read_string(source)
    except (configparser.Error, ValueError):
        return None
    return parser


def _parse_github_remote(remote: str) -> tuple[str, str] | None:
    scp_match = re.fullmatch(r"(?:[^@/:]+@)?github\.com:([^/]+)/(.+)", remote)
    if scp_match:
        owner, name = scp_match.groups()
    else:
        parsed = urlsplit(remote)
        if parsed.hostname is None or parsed.hostname.lower() != "github.com":
            return None
        parts = [part for part in parsed.path.split("/") if part]
        if len(parts) != 2:
            return None
        owner, name = parts
    name = name.removesuffix(".git")
    if not _REPOSITORY_PART_RE.fullmatch(owner) or not _REPOSITORY_PART_RE.fullmatch(name):
        return None
    return owner, name


def _read_head(git_dir: Path, common_dir: Path) -> tuple[str | None, str] | None:
    source = read_bounded_text(git_dir / "HEAD", MAX_GIT_POINTER_BYTES)
    if source is None:
        return None
    value = source.strip()
    if _FULL_REVISION_RE.fullmatch(value):
        return None, value
    if not value.startswith("ref: refs/heads/"):
        return None
    from metabrowser.git.ref_names import is_valid_ref_name

    reference = value.removeprefix("ref: ")
    if not is_valid_ref_name(reference):
        return None
    branch = reference.removeprefix("refs/heads/")
    revision = _read_reference(git_dir, common_dir, reference)
    if revision is None:
        return None
    return branch, revision


def _read_reference(git_dir: Path, common_dir: Path, reference: str) -> str | None:
    for base in (git_dir, common_dir):
        value = read_bounded_text(base / reference, MAX_GIT_POINTER_BYTES)
        if value is not None and _FULL_REVISION_RE.fullmatch(value.strip()):
            return value.strip()
    packed = read_bounded_text(common_dir / "packed-refs", MAX_PACKED_REFS_BYTES)
    if packed is None:
        return None
    for line in packed.splitlines():
        if not line or line.startswith(("#", "^")):
            continue
        revision, separator, packed_reference = line.partition(" ")
        if separator and packed_reference == reference and _FULL_REVISION_RE.fullmatch(revision):
            return revision
    return None


def read_regular_file_head(path: Path, limit: int) -> bytes | None:
    """Up to *limit* bytes of a regular file, or ``None`` for anything else.

    A directory's ``.git`` is whatever was planted there, and a FIFO in the place of one
    of these files would block ``open`` until something wrote to it: a reviewer's replica
    with one as ``commondir`` blocked discovery until it was killed. So the file is opened
    without blocking and read only once it is known to be a regular file.
    """

    try:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
    except (OSError, ValueError):
        return None
    try:
        with os.fdopen(descriptor, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                return None
            return stream.read(limit)
    except OSError:
        return None


def read_bounded_text(path: Path, limit: int) -> str | None:
    """A regular file of at most *limit* bytes as text, or ``None``."""

    source = read_regular_file_head(path, limit + 1)
    if source is None or len(source) > limit:
        return None
    try:
        return source.decode("utf-8")
    except UnicodeError:
        return None
