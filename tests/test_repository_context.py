from __future__ import annotations

import asyncio
import json
import re
import sys
from pathlib import Path

import pytest

from metabrowser import checkout_store, server
from metabrowser.repository_context import (
    CheckedOutHead,
    checked_out_head,
    discover_repository_context,
    read_checkout_origin_url,
)
from tests.shell_request import shell_request

_OVERSIZED_GIT_CONFIG_BYTES = 1024 * 1024 + 1


def test_originless_checkout_needs_no_mirror_or_lender(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for module in ("metabrowser.cache.lender", "metabrowser.cache.served_mirror"):
        monkeypatch.setitem(sys.modules, module, None)
    marker = tmp_path / ".git"
    marker.write_text("ordinary fixture marker\n")
    assert checkout_store._read_origin(tmp_path) is None
    marker.unlink()
    marker.mkdir()
    assert checkout_store._read_origin(tmp_path) is None
    (marker / "config").write_text('[remote "upstream"]\nurl = https://example.org/other\n')
    assert checkout_store._read_origin(tmp_path) is None


def test_linked_worktree_origin_uses_shared_config_and_relative_base(tmp_path: Path) -> None:
    checkout = tmp_path / "primary"
    shared = checkout / ".git"
    pointer = shared / "worktrees" / "linked"
    pointer.mkdir(parents=True)
    (pointer / "commondir").write_text("../..\n")
    (shared / "config").write_text('[REMOTE "origin"]\n  url = "../other.git"\n')
    linked = tmp_path / "linked"
    linked.mkdir()
    (linked / ".git").write_text("gitdir: ../primary/.git/worktrees/linked\n")
    assert read_checkout_origin_url(linked) == ("../other.git", checkout.resolve())


def _write_repository(root: Path, *, remote: str, head: str, revision: str) -> None:
    git_dir = root / ".git"
    (git_dir / "refs" / "heads").mkdir(parents=True)
    (git_dir / "config").write_text(
        f'[remote "origin"]\n\turl = {remote}\n',
    )
    (git_dir / "HEAD").write_text(f"ref: refs/heads/{head}\n")
    ref = git_dir / "refs" / "heads" / head
    ref.parent.mkdir(parents=True, exist_ok=True)
    ref.write_text(f"{revision}\n")


def test_discovers_bounded_github_identity_for_served_subdirectory(tmp_path: Path) -> None:
    revision = "a" * 40
    _write_repository(
        tmp_path,
        remote="git@github.com:example/docs.git",
        head="feature/navigation",
        revision=revision,
    )
    served = tmp_path / "packages" / "handbook"
    served.mkdir(parents=True)

    assert discover_repository_context(served) == {
        "branch": "feature/navigation",
        "branch_on_origin": False,
        "host": "github.com",
        "name": "docs",
        "owner": "example",
        "revision": revision,
        "served_prefix": "packages/handbook",
    }


def test_rejects_non_github_remote_and_invalid_revision(tmp_path: Path) -> None:
    _write_repository(
        tmp_path,
        remote="https://example.com/example/docs.git",
        head="main",
        revision="not-a-commit",
    )

    assert discover_repository_context(tmp_path) is None


def test_checked_out_head_names_a_committed_branch_or_a_detached_commit(tmp_path: Path) -> None:
    _write_repository(
        tmp_path,
        remote="https://example.com/example/docs.git",
        head="feature/navigation",
        revision="a" * 40,
    )
    assert checked_out_head(tmp_path) == CheckedOutHead("feature/navigation", "a" * 40)
    head = tmp_path / ".git" / "HEAD"
    # A detached HEAD names its commit and no branch, in lowercase as every ID is shown.
    head.write_text("B" * 40 + "\n")
    assert checked_out_head(tmp_path) == CheckedOutHead(None, "b" * 40)
    head.write_text("ref: refs/heads/unborn\n")
    assert checked_out_head(tmp_path) is None
    head.write_text("ref: refs/heads/feature//navigation\n")
    assert checked_out_head(tmp_path) is None


def test_rejects_oversized_git_configuration(tmp_path: Path) -> None:
    revision = "d" * 40
    _write_repository(
        tmp_path,
        remote="https://github.com/example/docs.git",
        head="main",
        revision=revision,
    )
    (tmp_path / ".git" / "config").write_bytes(b"x" * _OVERSIZED_GIT_CONFIG_BYTES)

    assert discover_repository_context(tmp_path) is None


def test_reads_packed_branch_revision(tmp_path: Path) -> None:
    revision = "b" * 40
    git_dir = tmp_path / ".git"
    git_dir.mkdir()
    (git_dir / "config").write_text(
        '[remote "origin"]\n\turl = https://github.com/example/docs.git\n'
    )
    (git_dir / "HEAD").write_text("ref: refs/heads/trunk\n")
    (git_dir / "packed-refs").write_text(
        f"{revision} refs/heads/trunk\n{revision} refs/remotes/origin/trunk\n"
    )

    # A packed `refs/remotes/origin/trunk` says origin has the branch.
    assert discover_repository_context(tmp_path) == {
        "branch": "trunk",
        "branch_on_origin": True,
        "host": "github.com",
        "name": "docs",
        "owner": "example",
        "revision": revision,
        "served_prefix": "",
    }


def test_index_exposes_only_public_repository_identity(tmp_path: Path) -> None:
    revision = "c" * 40
    _write_repository(
        tmp_path,
        remote="https://github.com/example/docs.git",
        head="main",
        revision=revision,
    )
    served = tmp_path / "docs"
    served.mkdir()
    server._set_root_dir(served)
    response = asyncio.run(server.index(shell_request()))

    html = bytes(response.body).decode("utf-8")
    match = re.search(r"window\.METABROWSER_REPOSITORY_CONTEXT=([^;]+);", html)
    assert match is not None
    assert json.loads(match.group(1)) == {
        "branch": "main",
        "branch_on_origin": False,
        "host": "github.com",
        "name": "docs",
        "owner": "example",
        "revision": revision,
        "served_prefix": "docs",
    }
    assert str(tmp_path) not in match.group(1)


def test_recognizes_the_current_branch_on_origin(tmp_path: Path) -> None:
    """Origin needs a matching tip or an explicit tracking relationship."""

    revision = "e" * 40
    _write_repository(
        tmp_path, remote="https://github.com/example/docs.git", head="topic", revision=revision
    )
    context = discover_repository_context(tmp_path)
    assert context is not None and context["branch_on_origin"] is False
    remote = tmp_path / ".git" / "refs" / "remotes" / "origin"
    remote.mkdir(parents=True)
    (remote / "topic").write_text(f"{revision}\n")
    context = discover_repository_context(tmp_path)
    assert context is not None and context["branch_on_origin"] is True

    (remote / "topic").write_text(f"{'a' * 40}\n")
    context = discover_repository_context(tmp_path)
    assert context is not None and context["branch_on_origin"] is False

    config = tmp_path / ".git" / "config"
    with config.open("a") as file:
        file.write('[branch "topic"]\n\tremote = origin\n\tmerge = refs/heads/topic\n')
    context = discover_repository_context(tmp_path)
    assert context is not None and context["branch_on_origin"] is True
