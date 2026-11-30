"""Gitignore verdicts come from each path's ancestor chain, read on demand.

The first directory rows must not wait for anything but the root. The former
design walked the whole repository for nested ``.gitignore`` files before the
indexing walk could start; on a real repository that visited 40,832
directories to find 25 files and held back the first rows for 9-34 s. These
tests pin the replacement: verdicts match git, building the matcher traverses
nothing, a verdict reads only its ancestors' files, and the root's rows land
while a deeper directory has not been read.

Git is the oracle, asked through ``git status --ignored=matching``, which tells a
directory apart from what is inside it. ``git check-ignore`` on ``dir/`` cannot:
it matches ``gen/`` against ``gen/**``, a rule for what is inside ``gen``, so it
agreed with a matcher that wrongly ignored ``gen`` itself.
"""

from __future__ import annotations

import asyncio
import os
import random
import subprocess
import threading
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from metabrowser import ignore_filter, tree
from metabrowser.git.process import _REPO_PINNING_GIT_VARS
from metabrowser.ignore_filter import HierarchicalGitIgnore
from metabrowser.inventory_engine.contract import (
    DirectoryProjection,
    DirectoryQuery,
    ReadRequest,
    RefreshObservation,
    RefreshRequest,
)
from metabrowser.inventory_engine.runtime import default_inventory_config
from metabrowser.tree import build_gitignore_check
from tests.inventory_harness import inventory_harness
from tests.required_tools import needs_git


def _write(path: Path, content: str = "x\n") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)


def _repo(root: Path) -> Path:
    (root / ".git").mkdir(parents=True)
    return root


def test_nested_patterns_are_relative_to_their_own_directory(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _write(root / ".gitignore", "node_modules/\n*.pyc\n")
    _write(root / "src" / "generated" / ".gitignore", "*.gen\n/build/\n")
    check = HierarchicalGitIgnore(root)

    assert check("src/generated/out.gen") is True
    # An unanchored nested pattern applies at any depth below its directory.
    assert check("src/generated/deep/more/out.gen") is True
    # An anchored nested pattern applies only directly under its directory.
    assert check("src/generated/build", is_dir=True) is True
    assert check("src/generated/deep/build", is_dir=True) is False
    # Nested patterns never govern paths outside their directory.
    assert check("src/out.gen") is False
    assert check("src/thing.pyc") is True
    assert check("node_modules", is_dir=True) is True


def test_a_deeper_file_overrides_a_shallower_one(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _write(root / ".gitignore", "*.log\n")
    _write(root / "logs" / ".gitignore", "!important.log\n")
    check = HierarchicalGitIgnore(root)

    assert check("logs/important.log") is False
    assert check("logs/debug.log") is True
    assert check("important.log") is True


def test_nothing_inside_an_ignored_directory_is_reincluded(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _write(root / ".gitignore", "node_modules/\n")
    _write(root / "node_modules" / ".gitignore", "!keep-me.py\n")
    check = HierarchicalGitIgnore(root)

    assert check("node_modules/keep-me.py") is True
    assert check("node_modules/pkg/deep/index.js") is True
    # Git never reads a .gitignore inside an ignored directory; neither do we.
    assert "node_modules" not in check._rules


def test_building_the_check_traverses_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _repo(tmp_path)
    _write(root / ".gitignore", "*.log\n")
    _write(root / "runs" / "a" / "b" / ".gitignore", "*.tmp\n")
    tree._IGNORE_CACHE.clear()

    def refuse(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("building the gitignore check must not traverse the tree")

    monkeypatch.setattr(os, "walk", refuse)
    monkeypatch.setattr(os, "scandir", refuse)
    try:
        check, git_root = build_gitignore_check(root)
        assert git_root == root.resolve()
        assert check(root.resolve() / "app.log") is True
    finally:
        tree._IGNORE_CACHE.clear()


def test_a_verdict_reads_only_its_ancestor_chain(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    for directory in ("", "runs", "runs/a", "runs/a/b", "docs", "vendor"):
        _write(root / directory / ".gitignore", "*.tmp\n")
    check = HierarchicalGitIgnore(root)

    check("README.md")
    assert set(check._rules) == {""}

    check("runs/a/b/output.tmp")
    assert set(check._rules) == {"", "runs", "runs/a", "runs/a/b"}


def _fixture_git_environment() -> dict[str, str]:
    """The environment for git run against a fixture repository.

    The repository-pinning variables are scrubbed because the pre-push gate runs
    this file inside a githook, where a linked worktree exports ``GIT_DIR``. It
    outranks ``-C``, and inherited here, ``git init`` wrote ``core.bare = true``
    into the developer's shared repository configuration instead of creating the
    fixture. ``tests/conftest.py`` scrubs the session too; this does not rely on
    it. The developer's global and system configuration are excluded so their
    ignore rules cannot change git's verdicts.
    """

    env = {key: value for key, value in os.environ.items() if key not in _REPO_PINNING_GIT_VARS}
    env.update({"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"})
    return env


def _git_verdicts(root: Path, paths: list[tuple[str, bool]]) -> dict[tuple[str, bool], bool]:
    """Git's verdict on each existing path: ignored when ``git status`` lists it, or a
    directory above it, as ignored.

    ``--ignored=matching`` lists a directory a rule matches, and not what is inside
    it; a directory no rule matches is not listed, even when everything in it is
    ignored, and its contents are listed instead. ``--untracked-files=all`` lists
    every file that is not ignored, so every path is accounted for.
    """

    result = subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "status",
            "--porcelain",
            "-z",
            "--ignored=matching",
            "--untracked-files=all",
        ],
        capture_output=True,
        text=True,
        env=_fixture_git_environment(),
        check=True,
    )
    ignored: set[str] = set()
    listed: set[str] = set()
    for record in filter(None, result.stdout.split("\0")):
        status, path = record[:2], record[3:]
        listed.add(path.rstrip("/"))
        if status == "!!":
            ignored.add(path.rstrip("/"))
    verdicts: dict[tuple[str, bool], bool] = {}
    for path, is_dir in paths:
        parts = path.split("/")
        chain = ["/".join(parts[:depth]) for depth in range(1, len(parts) + 1)]
        verdicts[(path, is_dir)] = any(prefix in ignored for prefix in chain)
        if not is_dir and not verdicts[(path, is_dir)]:
            # A file git neither ignores nor lists would be one it never saw.
            assert path in listed, f"git status did not list {path!r}"
    return verdicts


def _init_fixture_repository(root: Path) -> None:
    subprocess.run(
        ["git", "init", "-q", str(root)],
        check=True,
        capture_output=True,
        env=_fixture_git_environment(),
    )


@needs_git
def test_verdicts_match_git_status(tmp_path: Path) -> None:
    rng = random.Random(0x6A7)
    root = tmp_path / "repo"
    root.mkdir()
    _init_fixture_repository(root)
    names = ["build", "logs", "src", "a", "b", "node_modules", "keep", "data", "gen"]
    patterns = [
        "*.log",
        "!important.log",
        "build/",
        "/build/",
        "logs",
        "*.tmp",
        "!keep/",
        "data/*.csv",
        "**/cache",
        "node_modules/",
        "a/**/b",
        "!*.md",
        "*.md",
        "/a",
        # Rules for a directory's contents, which leave the directory itself alone,
        # and the negations that re-include inside it.
        "**/gen/**",
        "gen/**",
        "gen/",
        "src/**",
        "!**/gen/keep",
        "!gen/keep",
        "!gen/",
        "!*/",
    ]
    leaves = ("x.log", "important.log", "y.tmp", "z.csv", "readme.md", "plain.txt", "cache", "keep")
    directories = [""]
    for _ in range(40):
        parent = rng.choice(directories)
        child = f"{parent}/{rng.choice(names)}" if parent else rng.choice(names)
        if child not in directories:
            directories.append(child)
    paths: list[tuple[str, bool]] = []
    for directory in directories:
        (root / directory).mkdir(parents=True, exist_ok=True)
    for directory in directories:
        if directory:
            paths.append((directory, True))
        for leaf in leaves:
            file_path = f"{directory}/{leaf}" if directory else leaf
            if file_path in directories:
                continue
            _write(root / file_path)
            paths.append((file_path, False))
        if rng.random() < 0.5:
            lines = rng.sample(patterns, rng.randint(1, 4))
            _write(root / directory / ".gitignore", "\n".join(lines) + "\n")

    check = HierarchicalGitIgnore(root)
    expected = _git_verdicts(root, paths)
    actual = {(path, is_dir): check(path, is_dir=is_dir) for path, is_dir in paths}
    mismatches = {
        key: (actual[key], expected[key]) for key in paths if actual[key] != expected[key]
    }
    assert not mismatches, (
        f"{len(mismatches)} verdicts differ from git: {list(mismatches.items())[:5]}"
    )
    # Every kind of verdict is exercised, so the comparison is not vacuous.
    assert {(is_dir, verdict) for (_path, is_dir), verdict in expected.items()} == {
        (False, False),
        (False, True),
        (True, False),
        (True, True),
    }


# Rules that tell a directory apart from its contents, each a map from the directory
# whose `.gitignore` holds them to its lines, over one tree with nested directories.
_DIRECTORY_CASES = {
    "contents at any depth, one re-included": {"": ["**/gen/**", "!**/gen/keep"]},
    "contents of the top folder, one re-included": {"": ["gen/**", "!gen/keep"]},
    "a directory, which nothing inside re-includes": {"": ["gen/", "!gen/keep"]},
    "a directory, re-included by a deeper file": {"": ["gen/"], "src": ["!gen/"]},
    "everything but directories, then a kind of file": {"": ["*", "!*/", "!*.log"]},
    "a file kind, and a deeper rule for a directory": {"": ["*.log"], "src": ["!gen/"]},
    "contents, and a deeper rule re-including a directory": {
        "": ["src/**"],
        "src": ["!gen/", "!gen/keep"],
    },
}
_DIRECTORY_CASE_FILES = (
    "gen/a.log",
    "gen/keep",
    "gen/sub/keep",
    "src/gen/keep",
    "src/gen/b.log",
    "src/gen/sub/c.txt",
    "src/main.py",
    "top.log",
)


def _tree_paths(files: tuple[str, ...]) -> list[tuple[str, bool]]:
    """Every file in *files* and every directory holding one."""

    directories = {
        "/".join(parts[:depth])
        for path in files
        for parts in (path.split("/"),)
        for depth in range(1, len(parts))
    }
    return [(path, True) for path in sorted(directories)] + [(path, False) for path in files]


@needs_git
@pytest.mark.parametrize("rules", list(_DIRECTORY_CASES.values()), ids=list(_DIRECTORY_CASES))
def test_a_rule_for_a_directory_s_contents_leaves_the_directory_to_git(
    tmp_path: Path, rules: dict[str, list[str]]
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    _init_fixture_repository(root)
    for path in _DIRECTORY_CASE_FILES:
        _write(root / path)
    for directory, lines in rules.items():
        _write(root / directory / ".gitignore", "\n".join(lines) + "\n")
    paths = _tree_paths(_DIRECTORY_CASE_FILES)

    check = HierarchicalGitIgnore(root)
    assert {key: check(key[0], is_dir=key[1]) for key in paths} == _git_verdicts(root, paths)


@needs_git
def test_the_walk_and_a_refresh_flag_every_path_as_git_does(tmp_path: Path) -> None:
    """The provider's first walk inherits a directory's flag into what is inside it, and a
    refresh decides each path it observes from the matcher alone; both agree with git,
    for paths the walk found and for paths that appear after it."""

    root = tmp_path / "repo"
    root.mkdir()
    _init_fixture_repository(root)
    _write(root / ".gitignore", "**/gen/**\n!**/gen/keep\n")
    for path in _DIRECTORY_CASE_FILES:
        _write(root / path)
    later = ("lib/gen/keep", "lib/gen/d.txt")
    config = replace(default_inventory_config(), watch_mode="off")

    async def flags(harness: Any) -> dict[tuple[str, bool], bool]:
        result = await harness.runtime.coordinator.read(
            ReadRequest(
                queries=(DirectoryQuery(query_id="all", path="", max_depth=16, max_rows=10_000),)
            )
        )
        projection = result.result.completed_projection("all")
        assert isinstance(projection, DirectoryProjection)
        return {(entry.path, entry.type == "dir"): entry.gitignored for entry in projection.entries}

    async def run() -> tuple[dict[tuple[str, bool], bool], dict[tuple[str, bool], bool]]:
        async with inventory_harness(root, config=config) as harness:
            walked = await flags(harness)
            for path in later:
                _write(root / path)
            observed = sorted({path for path, _is_dir in walked} | {"lib", *later})
            await harness.runtime.coordinator.refresh(
                RefreshRequest(observations=tuple(RefreshObservation(path) for path in observed))
            )
            return walked, await flags(harness)

    tree._IGNORE_CACHE.clear()
    try:
        walked, refreshed = asyncio.run(run())
    finally:
        tree._IGNORE_CACHE.clear()

    expected = _git_verdicts(root, list(refreshed))
    assert set(refreshed) == set(_tree_paths((*_DIRECTORY_CASE_FILES, *later)))
    assert refreshed == expected
    assert walked == {key: expected[key] for key in walked}


def test_root_rows_land_before_a_deeper_directory_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first directory rows depend on the root alone.

    A deep directory's scan is held open. Its nested ``.gitignore`` is exactly
    what an eager prewalk would have had to read first, so under that design no
    root row could appear until the scan was released.
    """

    root = _repo(tmp_path / "repo")
    _write(root / ".gitignore", "*.log\n")
    _write(root / "README.md", "# repo\n")
    _write(root / "docs" / "guide.md", "# guide\n")
    blocked = root / "runs" / "deep" / "deeper"
    _write(blocked / ".gitignore", "*.tmp\n")
    _write(blocked / "out.txt")
    tree._IGNORE_CACHE.clear()

    release = threading.Event()
    real_scandir = os.scandir

    def gated_scandir(path: str | os.PathLike[str] = ".") -> Any:
        if Path(os.fsdecode(path)).resolve() == blocked.resolve():
            release.wait(timeout=30)
        return real_scandir(path)

    monkeypatch.setattr(os, "scandir", gated_scandir)
    monkeypatch.setattr(ignore_filter.os, "scandir", gated_scandir)

    async def read_root_rows_while_blocked() -> tuple[set[str], bool]:
        async with inventory_harness(root, settle=False) as harness:
            names: set[str] = set()
            try:
                for _ in range(1000):
                    read = await harness.runtime.coordinator.read(
                        ReadRequest(
                            queries=(
                                DirectoryQuery(query_id="root", path="", max_depth=1, max_rows=200),
                            )
                        )
                    )
                    projection = read.result.completed_projection("root")
                    assert isinstance(projection, DirectoryProjection)
                    names = {entry.path for entry in projection.entries}
                    if {"README.md", "docs", "runs"} <= names:
                        break
                    await asyncio.sleep(0.01)
                still_blocked = not release.is_set()
            finally:
                release.set()
            return names, still_blocked

    try:
        names, still_blocked = asyncio.run(read_root_rows_while_blocked())
    finally:
        release.set()
        tree._IGNORE_CACHE.clear()

    assert {"README.md", "docs", "runs"} <= names
    assert still_blocked, "root rows appeared only after the deep scan was released"
