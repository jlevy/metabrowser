"""Canonical browser-route validation and formatting.

The server validates the raw ASGI path exactly once before returning the application
shell. The CLI uses the matching formatter for startup URLs. Filesystem lookup remains
in the existing API routes; this module only protects and serializes route identity.
"""

from __future__ import annotations

import os
import re
from typing import Literal, NamedTuple, cast
from urllib.parse import parse_qs, quote, quote_from_bytes, unquote_to_bytes

from metabrowser.inventory_engine.contract import native_inventory_path
from metabrowser.paths_safe import _safe_path

VIEW_ROUTE_PREFIX = "/view/"
TREE_ROUTE_PREFIX = "/tree/"
COMMIT_ROUTE_PREFIX = "/commit/"
PULL_ROUTE_PREFIX = "/pull/"
# The list of a repository's pull requests, with `?state=` for a filter, as on GitHub.
PULLS_ROUTE = "/pulls"
ISSUE_ROUTE_PREFIX = "/issue/"
# The list of a repository's issues, with `?state=` for a filter, as on GitHub.
ISSUES_ROUTE = "/issues"
# `/pull/<n>` is the PR's front page: Guided Review when its description carries a guide,
# Conversation otherwise. Every tab also has its own address, Conversation's among them,
# so a link to a guided review's Conversation names it (pull-page.js, `shownTab`).
PULL_ROUTE_TABS = ("", "conversation", "commits", "docs", "files", "guided", "checks")
# A native stack's page: `/stack/<n>` is its front page, Guided Review when a member's
# description carries the stack's guide and Changes otherwise; Changes names one file as
# `/stack/<n>/changes/<path>` (stack-page.js, `shownTab`). Its files are the header's Diff
# summary, as on a pull request's page, so it has no Files tab.
STACK_ROUTE_PREFIX = "/stack/"
STACK_ROUTE_TABS = ("", "guided", "docs", "changes")
# A pull-request number as the GitHub URL reducer admits one.
_PULL_NUMBER = re.compile(r"^[1-9][0-9]{0,9}$")
_PULL_COMMIT_SHA = re.compile(r"^[0-9a-f]{7,64}$")
_VIEW_ROUTE_PREFIX_BYTES = VIEW_ROUTE_PREFIX.encode()
_MALFORMED_ESCAPE = re.compile(rb"%(?![0-9A-Fa-f]{2})")
# A revision as it may appear in a route: an oid, or a ref name git
# itself would accept. Deliberately narrow — the shell only needs to
# recognize the route; the API resolves the revision for real.
_ROUTE_REVISION = re.compile(r"^[0-9A-Za-z][0-9A-Za-z._/@^~-]{0,255}$")

TreeSourceKind = Literal["worktree", "branch", "remote", "tag", "rev", "pull"]
_TREE_SOURCE_KINDS = (b"worktree", b"branch", b"remote", b"tag", b"rev", b"pull")


class TreeSource(NamedTuple):
    """The source named by a tree URL, before the serving authority resolves it."""

    kind: TreeSourceKind
    selector: str = ""


class TreeRoute(NamedTuple):
    """A source and a code path, preserving the exact bytes of each filename."""

    source: TreeSource
    path: tuple[bytes, ...] = ()


def format_view_href(logical_path: str) -> str:
    """Return the canonical route for a normalized native filesystem path.

    POSIX filenames are byte strings at the kernel boundary. Python preserves an
    undecodable byte with ``surrogateescape``; encoding that native spelling with
    :func:`os.fsencode` restores the byte so every filename has a URL. Windows names
    are UTF-16 and may contain an unpaired code unit, for which WTF-8 is the route
    spelling already used by the browser codec.
    """

    _validate_logical_segments(logical_path.split("/"), native=True)
    return VIEW_ROUTE_PREFIX + "/".join(
        quote_from_bytes(_route_segment_bytes(segment), safe="")
        for segment in logical_path.split("/")
    )


def format_inventory_view_href(identity_path: str) -> str:
    """Format one canonical inventory identity as its human-facing view route.

    The inverse is also the validity check: strings outside the image of the
    platform escaper are not inventory identities and must not be guessed into a
    different path.
    """

    native = native_inventory_path(identity_path)
    if native is None:
        raise ValueError("view identity is not canonical for this platform")
    return format_view_href(native)


def format_commit_href(revision: str, inner_path: str = "") -> str:
    """Return the canonical commit route with the ref in one encoded segment."""

    if _ROUTE_REVISION.fullmatch(revision) is None:
        raise ValueError("commit route requires a valid revision")
    head = COMMIT_ROUTE_PREFIX + quote_from_bytes(revision.encode("utf-8"), safe="")
    if not inner_path:
        return head
    segments = inner_path.split("/")
    _validate_logical_segments(segments)
    return (
        head
        + "/"
        + "/".join(quote_from_bytes(segment.encode("utf-8"), safe="") for segment in segments)
    )


def decode_view_logical_path(raw_path: bytes, *, native: bool = False) -> str | None:
    """Decode one raw ``/view/`` path without filesystem containment.

    The result is the slash-joined logical identity. A filesystem session still
    has to pass :func:`decode_safe_view_path`. A Git revision session uses
    that identity as a ``GitPath`` wire, optionally plus a container inner.

    ``native`` is the served-folder reading, whose POSIX filenames may hold an
    encoded backslash (see :func:`_validate_logical_segments`). A Git wire and its
    container inner never do, so they keep refusing it.
    """

    if not raw_path.startswith(_VIEW_ROUTE_PREFIX_BYTES):
        return None
    raw_segments = raw_path[len(_VIEW_ROUTE_PREFIX_BYTES) :].split(b"/")
    decoded_segments: list[str] = []
    try:
        for raw_segment in raw_segments:
            # A literal backslash is never the canonical spelling (the formatter
            # writes `%5C`), and a browser would have read it as a separator.
            decoded = _decode_route_segment(raw_segment)
            if decoded is None:
                return None
            decoded_segments.append(_native_route_segment(decoded))
        _validate_logical_segments(decoded_segments, native=native)
    except (UnicodeDecodeError, ValueError):
        return None
    return "/".join(decoded_segments)


def decode_safe_view_path(raw_path: bytes) -> str | None:
    """Decode one raw ``/view/`` path and require served-root containment.

    ``None`` covers malformed encodings, non-canonical segments, bytes the platform
    cannot name, and paths whose resolution (including symlinks) escapes the configured
    served root. POSIX undecodable bytes and Windows unpaired UTF-16 units retain their
    native spelling so the route codec is total over the inventory contract. Missing
    paths beneath the root are safe and remain valid shell destinations.
    """

    logical_path = decode_view_logical_path(raw_path, native=True)
    if logical_path is None:
        return None
    return logical_path if _safe_path(logical_path) is not None else None


def _route_segment_bytes(segment: str) -> bytes:
    """Encode one native segment exactly as the browser route codec does."""

    if os.name == "nt":
        return segment.encode("utf-8", errors="surrogatepass")
    return os.fsencode(segment)


def _native_route_segment(encoded: bytes) -> str:
    """Recover one platform spelling from its route bytes."""

    if os.name == "nt":
        return encoded.decode("utf-8", errors="surrogatepass")
    return os.fsdecode(encoded)


def _decode_route_segment(raw: bytes, *, allow_slash: bool = False) -> bytes | None:
    """Decode a segment once, keeping escaped slashes exclusive to ref names."""

    if _MALFORMED_ESCAPE.search(raw) or b"\\" in raw:
        return None
    decoded = unquote_to_bytes(raw)
    if b"\0" in decoded or (not allow_slash and b"/" in decoded):
        return None
    return decoded


def is_valid_tree_source(source: TreeSource) -> bool:
    """Check a structured source before it reaches a resolver or a URL."""

    if source.kind == "worktree":
        return not source.selector
    if source.kind in ("branch", "tag", "remote"):
        # Lazy import: local `metab open --dry-run` loads `view_routes` for `/view/`
        # and must not pull `metabrowser.git` into local dry-run startup.
        from metabrowser.git.ref_names import is_valid_ref_name

        if source.kind == "remote" and "/" not in source.selector:
            return False
        return is_valid_ref_name(source.selector)
    if source.kind == "rev":
        from metabrowser.git.wire import is_full_revision

        return is_full_revision(source.selector)
    return source.kind == "pull" and parse_pull_number(source.selector) is not None


def _valid_tree_path(path: tuple[bytes, ...]) -> bool:
    return all(
        segment not in (b"", b".", b"..") and b"/" not in segment and b"\0" not in segment
        for segment in path
    )


def decode_tree_route(raw_path: bytes) -> TreeRoute | None:
    """Decode a source-qualified tree URL without resolving its source or file."""

    prefix = TREE_ROUTE_PREFIX.encode()
    if not raw_path.startswith(prefix):
        return None
    raw_kind, *tail = raw_path[len(prefix) :].split(b"/")
    if raw_kind not in _TREE_SOURCE_KINDS:
        return None
    kind = cast(TreeSourceKind, raw_kind.decode("ascii"))
    selector = ""
    if kind != "worktree":
        if not tail:
            return None
        raw_selector = _decode_route_segment(
            tail.pop(0), allow_slash=kind in ("branch", "remote", "tag")
        )
        if raw_selector is None:
            return None
        try:
            selector = raw_selector.decode("utf-8")
        except UnicodeDecodeError:
            return None
    source = TreeSource(kind, selector)
    decoded_path: list[bytes] = []
    if tail and tail[-1] == b"":
        tail.pop()
    for part in tail:
        segment = _decode_route_segment(part)
        if segment is None:
            return None
        decoded_path.append(segment)
    path = tuple(decoded_path)
    if not is_valid_tree_source(source) or not _valid_tree_path(path):
        return None
    return TreeRoute(source, path)


def format_tree_href(route: TreeRoute) -> str:
    """Format one canonical address without converting a named source to an object ID."""

    if not is_valid_tree_source(route.source) or not _valid_tree_path(route.path):
        raise ValueError("tree route requires a valid source and a normalized path")
    head = TREE_ROUTE_PREFIX + route.source.kind
    if route.source.selector:
        head += "/" + quote(route.source.selector, safe="")
    return head + "/" + "/".join(quote_from_bytes(part, safe="") for part in route.path)


def decode_safe_commit_route(raw_path: bytes) -> tuple[str, str] | None:
    """Decode ``/commit/<rev>[/<inner path>]`` into (revision, inner path).

    The revision is matched, not resolved: this gate only decides whether
    the shell should be served, and the comparison API owns resolution.
    The inner path is a path *within a comparison*, so it is validated for
    shape and never touched by the served-root check — the files a commit
    changed need not exist in the working tree at all.
    """

    if not raw_path.startswith(COMMIT_ROUTE_PREFIX.encode()):
        return None
    remainder = raw_path[len(COMMIT_ROUTE_PREFIX) :]
    raw_segments = remainder.split(b"/")
    decoded_segments: list[str] = []
    try:
        for index, raw_segment in enumerate(raw_segments):
            if _MALFORMED_ESCAPE.search(raw_segment):
                return None
            decoded = unquote_to_bytes(raw_segment)
            forbidden_bytes = (b"\\", b"\0") if index == 0 else (b"/", b"\\", b"\0")
            if any(forbidden in decoded for forbidden in forbidden_bytes):
                return None
            decoded_segments.append(decoded.decode("utf-8", errors="strict"))
    except (UnicodeDecodeError, ValueError):
        return None
    if decoded_segments and decoded_segments[-1] == "":
        # A trailing slash names the comparison itself.
        decoded_segments.pop()
    if not decoded_segments:
        return None
    revision, *inner_segments = decoded_segments
    if not _ROUTE_REVISION.match(revision):
        return None
    if any(segment in ("", ".", "..") for segment in inner_segments):
        return None
    return revision, "/".join(inner_segments)


def parse_pull_number(text: str) -> int | None:
    """The pull-request number *text* spells, or ``None``: the one grammar for all of them."""

    return int(text) if _PULL_NUMBER.fullmatch(text) is not None else None


class PullRoute(NamedTuple):
    """A PR page, its selected tab, and an optional path within its changes."""

    number: int
    tab: str
    file: str


def _pull_file_segments(file: str) -> list[str]:
    """The segments of a changed file's path, which the route spells one per segment.

    The path is a path *within the pull request's comparison*, as a commit route's inner
    path is, so it is checked for shape and never for the served root: no segment empty,
    ``.``, or ``..``, and none holding a backslash or NUL.
    """

    segments = file.split("/")
    if any(
        segment in ("", ".", "..") or "\\" in segment or "\0" in segment for segment in segments
    ):
        raise ValueError("pull route names a file by a normalized path")
    return segments


def format_pull_href(number: int, tab: str = "", file: str = "") -> str:
    """Return the address of a PR's Conversation, Commits, Changes, Guided Review or Checks tab.

    A changed file has an address under ``/pull/<n>/files/`` with each segment
    percent-encoded, and a single commit has an address under ``/pull/<n>/commits/<sha>``.
    """

    if _PULL_NUMBER.fullmatch(str(number)) is None or tab not in PULL_ROUTE_TABS:
        raise ValueError("pull route requires a pull-request number and a known tab")
    head = f"{PULL_ROUTE_PREFIX}{number}" + (f"/{tab}" if tab else "")
    if not file:
        return head
    if tab == "commits":
        if _PULL_COMMIT_SHA.fullmatch(file) is None:
            raise ValueError("pull route names a commit by a 7 to 64 hex commit ID")
        return f"{head}/{file}"
    if tab != "files":
        raise ValueError("pull route names a file only in Files changed")
    try:
        encoded = [
            quote_from_bytes(segment.encode("utf-8"), safe="")
            for segment in _pull_file_segments(file)
        ]
    except UnicodeEncodeError as exc:
        raise ValueError("pull route names a file by a normalized path") from exc
    return head + "/" + "/".join(encoded)


def _decode_tabbed(
    raw_path: bytes, prefix: str, tabs: tuple[str, ...], file_tab: str
) -> tuple[int, str, str] | None:
    """A number, a tab of *tabs*, and a path under *file_tab*, as a page address spells them.

    A trailing slash names the same page, but not a file, which has no trailing slash. The
    number and the tab are spelled literally; each path segment is percent-decoded once.
    """

    if not raw_path.startswith(prefix.encode()):
        return None
    segments = raw_path[len(prefix) :].split(b"/")
    if len(segments) in (2, 3) and segments[-1] == b"":
        segments.pop()
    try:
        number = segments[0].decode("ascii")
        tab = segments[1].decode("ascii") if len(segments) >= 2 else ""
    except UnicodeDecodeError:
        return None
    if (
        _PULL_NUMBER.fullmatch(number) is None
        or tab not in tabs
        or (len(segments) >= 2 and not tab)
        or (len(segments) > 2 and tab != file_tab)
    ):
        return None
    inner: list[str] = []
    try:
        for raw_segment in segments[2:]:
            if _MALFORMED_ESCAPE.search(raw_segment):
                return None
            decoded = unquote_to_bytes(raw_segment)
            if b"/" in decoded:
                return None
            inner.append(decoded.decode("utf-8", errors="strict"))
        file = "/".join(_pull_file_segments("/".join(inner))) if inner else ""
    except (UnicodeDecodeError, ValueError):
        return None
    return int(number), tab, file


def decode_safe_pull_route(raw_path: bytes) -> PullRoute | None:
    """Decode a pull-request page address into a :class:`PullRoute`, or ``None``.

    Whether the pull request is cached, or the server has any, is the pull route's
    answer, not this gate's, and whether its files include *path* is the file list's: a
    path is never looked up on disk. A trailing slash names the same page, but not a
    file or commit, which has no trailing slash. The number, tab, and commit SHA are
    spelled literally.
    """

    if not raw_path.startswith(PULL_ROUTE_PREFIX.encode()):
        return None
    segments = raw_path[len(PULL_ROUTE_PREFIX) :].split(b"/")
    if len(segments) in (2, 3) and segments[-1] == b"":
        segments.pop()
    if len(segments) == 3:
        try:
            number = segments[0].decode("ascii")
            tab = segments[1].decode("ascii")
            sha = segments[2].decode("ascii")
        except UnicodeDecodeError:
            return None
        if tab == "commits":
            if _PULL_NUMBER.fullmatch(number) is None or _PULL_COMMIT_SHA.fullmatch(sha) is None:
                return None
            return PullRoute(int(number), "commits", sha)
    decoded = _decode_tabbed(raw_path, PULL_ROUTE_PREFIX, PULL_ROUTE_TABS, "files")
    return None if decoded is None else PullRoute(*decoded)


class StackRoute(NamedTuple):
    """A native stack's page, its selected tab, and an optional path within its changes."""

    number: int
    tab: str
    file: str


def format_stack_href(number: int, tab: str = "", file: str = "") -> str:
    """Return the address of a stack's front page, Guided Review, Docs, or Changes tab.

    A file of its comparison has an address under ``/stack/<n>/changes/`` with each segment
    percent-encoded, as a pull request's has under ``/pull/<n>/files/``.
    """

    if _PULL_NUMBER.fullmatch(str(number)) is None or tab not in STACK_ROUTE_TABS:
        raise ValueError("stack route requires a stack number and a known tab")
    head = f"{STACK_ROUTE_PREFIX}{number}" + (f"/{tab}" if tab else "")
    if not file:
        return head
    if tab != "changes":
        raise ValueError("stack route names a file only in Changes")
    try:
        encoded = [
            quote_from_bytes(segment.encode("utf-8"), safe="")
            for segment in _pull_file_segments(file)
        ]
    except UnicodeEncodeError as exc:
        raise ValueError("stack route names a file by a normalized path") from exc
    return head + "/" + "/".join(encoded)


def decode_safe_stack_route(raw_path: bytes) -> StackRoute | None:
    """Decode a stack page address into a :class:`StackRoute`, or ``None``.

    The grammar is the pull-request page's (:func:`decode_safe_pull_route`) with the stack's
    tabs, a file named only in Changes. Whether the stack exists is the stack route's answer.
    """

    decoded = _decode_tabbed(raw_path, STACK_ROUTE_PREFIX, STACK_ROUTE_TABS, "changes")
    return None if decoded is None else StackRoute(*decoded)


def parse_pulls_selection(selection: str) -> str | None | Literal[False]:
    """The list a ``/pulls[?state=<list>]`` selection names.

    ``None`` is the route with no filter, and ``False`` is not this route at all. Which
    lists exist is the list route's to say, so a name it does not have is refused there.
    """

    path, _, query = selection.partition("?")
    if path != PULLS_ROUTE:
        return False
    names = parse_qs(query).get("state", [])
    return names[0] if names else None


def format_pulls_href(state: str | None = None) -> str:
    """Return the list's address, ``/pulls`` or ``/pulls?state=<list>``."""

    return PULLS_ROUTE if state is None else f"{PULLS_ROUTE}?state={quote(state, safe='')}"


def parse_issues_selection(selection: str) -> str | None | Literal[False]:
    """The list an ``/issues[?state=<list>]`` selection names.

    ``None`` is the route with no filter, and ``False`` is not this route at all. Which
    lists exist is the list route's to say, so a name it does not have is refused there.
    """

    path, _, query = selection.partition("?")
    if path != ISSUES_ROUTE:
        return False
    names = parse_qs(query).get("state", [])
    return names[0] if names else None


def format_issues_href(state: str | None = None) -> str:
    """Return the issues list address, ``/issues`` or ``/issues?state=<list>``."""

    return ISSUES_ROUTE if state is None else f"{ISSUES_ROUTE}?state={quote(state, safe='')}"


def format_issue_href(number: int) -> str:
    """Return the canonical address of an issue detail page, ``/issue/<n>``."""

    if _PULL_NUMBER.fullmatch(str(number)) is None:
        raise ValueError("issue route requires a positive issue number")
    return f"{ISSUE_ROUTE_PREFIX}{number}"


def decode_safe_issue_route(raw_path: bytes) -> int | None:
    """Decode an issue page address ``/issue/<n>[/]`` into its issue number, or ``None``."""

    prefix = ISSUE_ROUTE_PREFIX.encode()
    if not raw_path.startswith(prefix):
        return None
    segments = raw_path[len(prefix) :].split(b"/")
    if len(segments) == 2 and segments[-1] == b"":
        segments.pop()
    if len(segments) != 1:
        return None
    try:
        number = segments[0].decode("ascii")
    except UnicodeDecodeError:
        return None
    return parse_pull_number(number)


def _validate_logical_segments(segments: list[str], *, native: bool = False) -> None:
    """Require the root, a normalized path, or a single trailing folder slash.

    ``native`` segments are served-tree filenames. POSIX allows a backslash in one and
    the inventory escapes it as ``%5C``, so the route codec carries it (as ``%5C``) to
    stay total over the inventory; Windows reads it as a separator, so there it stays
    refused, as it does in a commit route's Git path and a Git pin's view wire.
    """

    final_index = len(segments) - 1
    for index, segment in enumerate(segments):
        trailing_folder_slash = index == final_index and not segment
        if (
            (not segment and not trailing_folder_slash)
            or segment in {".", ".."}
            or ("\\" in segment and (not native or os.name == "nt"))
            or "\0" in segment
        ):
            raise ValueError("view path must be normalized and served-root-relative")
