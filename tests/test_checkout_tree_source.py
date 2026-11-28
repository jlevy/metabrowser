"""Concurrent code views of one checkout own their revisions independently."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

import pytest

from metabrowser.checkout_revisions import CheckoutRevisions
from metabrowser.git.tree_source import GitPath, GitRevisionSubject
from metabrowser.mirror_refresh import InvalidSelectionError, SelectionNotFoundError
from metabrowser.source import AttachedFilesystemSubject, attach_subject, get_source_session
from metabrowser.view_routes import TreeSource
from tests.golden_harness import check_golden, run_metab
from tests.required_tools import needs_git
from tests.source_checkout_fixture import EDITED_README, admit_installed_git, build_checkout, git

pytestmark = [
    pytest.mark.skipif(os.name != "posix", reason="the fixture's Git environment is POSIX"),
    needs_git,
]


def test_golden_qualified_checkout_reads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    admit_installed_git(monkeypatch)
    checkout = build_checkout(tmp_path.resolve())
    original = git(checkout, "rev-parse", "refs/heads/feature")
    updated = git(checkout, "rev-parse", "refs/heads/topic")
    branch = "/api/file?view=/tree/branch/feature/FEATURE.md"
    revision = f"/api/file?view=/tree/rev/{original}/FEATURE.md"
    before = run_metab([str(checkout), "--api", branch])
    git(checkout, "update-ref", "refs/heads/feature", updated)
    after = run_metab([str(checkout), "--api", branch])
    fixed = run_metab([str(checkout), "--api", revision])
    check_golden(
        "cli-qualified-checkout-files.txt",
        "\n".join(
            result.block(f"CHECKOUT --api '{route}'")
            for route, result in ((branch, before), (branch, after), (revision, fixed))
        ),
    )


def test_each_tree_source_reads_its_own_checkout_revision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    admit_installed_git(monkeypatch)
    root = build_checkout(tmp_path.resolve())
    checkout = CheckoutRevisions(root)
    session = attach_subject(AttachedFilesystemSubject(root))
    starting_oid = git(root, "rev-parse", "feature")
    other_oid = git(root, "rev-parse", "topic")
    git(root, "branch", "team/reader", starting_oid)
    git(root, "tag", "team/reader", other_oid)
    git(root, "update-ref", "refs/pull/12/head", other_oid)

    async def read() -> None:
        named = TreeSource("branch", "team/reader")
        async with checkout.open_tree_source(named) as first:
            assert isinstance(first, GitRevisionSubject)
            assert (first.ref, first.commit_oid) == ("refs/heads/team/reader", starting_oid)
            git(root, "update-ref", "refs/heads/team/reader", other_oid)
            for source, ref, oid in (
                (named, "refs/heads/team/reader", other_oid),
                (TreeSource("tag", "team/reader"), "refs/tags/team/reader", other_oid),
                (TreeSource("pull", "12"), "refs/pull/12/head", other_oid),
                (TreeSource("rev", starting_oid), None, starting_oid),
            ):
                async with checkout.open_tree_source(source) as current:
                    assert isinstance(current, GitRevisionSubject)
                    assert (current.ref, current.commit_oid) == (ref, oid)
                    assert get_source_session() is session
            async with checkout.open_tree_source(TreeSource("worktree")) as working:
                assert working.filesystem_root == root
                handle = working.content.resolve("README.md")
                assert handle is not None and handle.path is not None
                assert handle.path.read_text(encoding="utf-8") == EDITED_README
            # Closing the later views leaves this reader at the original branch tip.
            assert (
                await first.tree_source.read_blob(GitPath((b"FEATURE.md",)))
                == b"Only on feature.\n"
            )
        # Only a tag has this name. A branch URL must not open the tag.
        with pytest.raises(SelectionNotFoundError):
            async with checkout.open_tree_source(TreeSource("branch", "v1")):
                pytest.fail("opened a tag as a branch")
        assert get_source_session() is session and session.lease.held

    asyncio.run(read())


def test_invalid_tree_source_is_refused_before_repository_discovery(tmp_path: Path) -> None:
    async def read() -> None:
        with pytest.raises(InvalidSelectionError):
            async with CheckoutRevisions(tmp_path).open_tree_source(TreeSource("rev", "HEAD")):
                pytest.fail("opened revision syntax as an object ID")

    asyncio.run(read())
