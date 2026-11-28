"""Canonical browser-route validation.

The route names the address space; the path after it is written in that
space's own terms (see the Browser URL Grammar in
docs/project/architecture/arch-views-models-routes.md).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from metabrowser.git.content_routes import decode_git_view_path
from metabrowser.git.tree_source import GitPath
from metabrowser.server import _set_root_dir
from metabrowser.view_routes import (
    TreeRoute,
    TreeSource,
    decode_safe_commit_route,
    decode_tree_route,
    format_commit_href,
    format_tree_href,
)


@pytest.mark.parametrize(
    ("route", "href"),
    [
        (TreeRoute(TreeSource("worktree")), "/tree/worktree/"),
        (
            TreeRoute(TreeSource("branch", "feature/nav"), (b"docs", b"start.md")),
            "/tree/branch/feature%2Fnav/docs/start.md",
        ),
        (TreeRoute(TreeSource("branch", "révision")), "/tree/branch/r%C3%A9vision/"),
        (TreeRoute(TreeSource("tag", "v1")), "/tree/tag/v1/"),
        (TreeRoute(TreeSource("rev", "a" * 40)), f"/tree/rev/{'a' * 40}/"),
        (TreeRoute(TreeSource("rev", "b" * 64)), f"/tree/rev/{'b' * 64}/"),
        (TreeRoute(TreeSource("pull", "927"), (b"src", b"app.py")), "/tree/pull/927/src/app.py"),
        (
            TreeRoute(TreeSource("branch", "main"), (b"odd\xff", b"file #?%\\name")),
            "/tree/branch/main/odd%FF/file%20%23%3F%25%5Cname",
        ),
    ],
)
def test_tree_routes_round_trip_source_and_exact_file_bytes(route: TreeRoute, href: str) -> None:
    assert format_tree_href(route) == href
    assert decode_tree_route(href.encode("ascii")) == route


def test_tree_routes_distinguish_ref_segments_and_file_segments() -> None:
    assert decode_tree_route(b"/tree/branch/feature/src/app.py") == TreeRoute(
        TreeSource("branch", "feature"), (b"src", b"app.py")
    )
    assert decode_tree_route(b"/tree/worktree/docs/") == TreeRoute(
        TreeSource("worktree"), (b"docs",)
    )
    assert decode_tree_route(b"/tree/branch/main") == TreeRoute(TreeSource("branch", "main"))
    assert decode_tree_route(b"/tree/remote/upstream%2Fmain/a") == TreeRoute(
        TreeSource("remote", "upstream/main"), (b"a",)
    )
    assert decode_tree_route(b"/tree/worktree/%252E%252E") == TreeRoute(
        TreeSource("worktree"), (b"%2E%2E",)
    )


@pytest.mark.parametrize(
    "probe",
    [
        b"/view/main/README.md",
        b"/tree/",
        b"/tree/%62ranch/main/",
        b"/tree/branch/",
        b"/tree/branch/%2Fmain/",
        b"/tree/branch/main%2F..%2Fother/",
        b"/tree/branch/main%7E2/",
        b"/tree/branch/%FF/",
        b"/tree/remote/missing-branch/",
        b"/tree/tag/v1.lock/",
        b"/tree/tag/v1%2F/",
        b"/tree/rev/abc123/",
        b"/tree/rev/" + b"A" * 40,
        b"/tree/pull/0/",
        b"/tree/pull/01/",
        b"/tree/pull/1%2F2/",
        b"/tree/worktree//",
        b"/tree/worktree/%2E%2E/etc/passwd",
        b"/tree/worktree/foo%2Fbar",
        b"/tree/worktree/foo%00bar",
        b"/tree/worktree/a\\b",
        b"/tree/worktree/invalid%escape",
    ],
)
def test_tree_routes_refuse_invalid_source_selectors_and_paths(probe: bytes) -> None:
    assert decode_tree_route(probe) is None


@pytest.mark.parametrize(
    "route",
    [
        TreeRoute(TreeSource("worktree", "main")),
        TreeRoute(TreeSource("branch", "main..other")),
        TreeRoute(TreeSource("rev", "main")),
        TreeRoute(TreeSource("pull", "01")),
        TreeRoute(TreeSource("worktree"), (b"..",)),
        TreeRoute(TreeSource("branch", "main"), (b"src/app.py",)),
        TreeRoute(TreeSource("branch", "main"), (b"src", b"")),
    ],
)
def test_tree_formatter_refuses_invalid_structured_routes(route: TreeRoute) -> None:
    with pytest.raises(ValueError, match="valid source and a normalized path"):
        format_tree_href(route)


# ── The comparison address space (Browser URL Grammar) ─────────────


def test_commit_route_decodes_revision_and_inner_path() -> None:
    assert decode_safe_commit_route(b"/commit/abc123") == ("abc123", "")
    assert decode_safe_commit_route(b"/commit/abc123/") == ("abc123", "")
    assert decode_safe_commit_route(b"/commit/abc123/src/app.py") == ("abc123", "src/app.py")
    # Ref names git accepts, percent-encoded segments, and spaces.
    assert decode_safe_commit_route(b"/commit/HEAD~2/a%20b/c.md") == ("HEAD~2", "a b/c.md")
    assert decode_safe_commit_route(b"/commit/refs%2Fheads%2Fmain") == (
        "refs/heads/main",
        "",
    )


def test_commit_route_formats_a_slash_bearing_ref_as_one_segment() -> None:
    assert format_commit_href("refs/heads/main") == "/commit/refs%2Fheads%2Fmain"
    assert (
        format_commit_href("refs/heads/feature", "src/a b.py")
        == "/commit/refs%2Fheads%2Ffeature/src/a%20b.py"
    )
    assert decode_safe_commit_route(b"/commit/refs%2Fheads%2Ffeature/src/app.py") == (
        "refs/heads/feature",
        "src/app.py",
    )


def test_commit_route_refuses_malformed_and_traversing_routes() -> None:
    for probe in (
        b"/commit/",
        b"/commit//x",
        b"/commit/../etc/passwd",
        b"/commit/abc/./x",
        b"/commit/abc/../../x",
        b"/commit/%zz",
        b"/commit/refs%5Cheads%5Cmain",
        b"/commit/refs%00heads%00main",
        b"/commit/%2Frefs%2Fheads%2Fmain",
        b"/commit/main/src%2Fapp.py",
        b"/commit/main/src%5Capp.py",
        b"/commit/main/src%00app.py",
        b"/view/abc",
    ):
        assert decode_safe_commit_route(probe) is None, probe


def test_commit_inner_paths_need_not_exist_in_the_served_tree(tmp_path: Path) -> None:
    """A commit's files are addressed within the comparison, not the
    working tree: a deleted file still has a diff to show."""
    _set_root_dir(tmp_path)
    assert decode_safe_commit_route(b"/commit/abc123/deleted/long/ago.txt") == (
        "abc123",
        "deleted/long/ago.txt",
    )


def test_git_view_path_accepts_gitpath_wire_and_refuses_filesystem_spelling() -> None:
    readme = GitPath.from_segments(b"README.md").to_wire()
    nested = GitPath.from_segments(b"docs", b"note.txt").to_wire()
    patch = GitPath.from_segments(b"change.patch").to_wire()
    assert decode_git_view_path(b"/view/") == ""
    assert decode_git_view_path(f"/view/{readme}".encode()) == readme
    assert decode_git_view_path(f"/view/{nested}".encode()) == nested
    assert decode_git_view_path(f"/view/{patch}/src/app.py".encode()) == f"{patch}/src/app.py"
    assert decode_git_view_path(b"/view/README.md") is None
    assert decode_git_view_path(b"/view/docs/note.txt") is None
    assert decode_git_view_path(b"/view/../etc/passwd") is None
    assert decode_git_view_path(b"/view/g1-@@@@") is None


def test_git_view_path_refuses_an_encoded_backslash() -> None:
    """Only a served folder's inventory escapes a backslash; a pin's paths never hold one.

    The served-folder route carries `%5C` on POSIX (see test_browser_navigation.py), and
    that allowance must not reach a GitPath wire or a container inner beneath it.
    """

    patch = GitPath.from_segments(b"change.patch").to_wire()
    assert decode_git_view_path(f"/view/{patch}/src%5Capp.py".encode()) is None
    assert decode_git_view_path(f"/view/{patch}%5C".encode()) is None
    assert decode_git_view_path(b"/view/g1-YQ/x%5Cy") is None
