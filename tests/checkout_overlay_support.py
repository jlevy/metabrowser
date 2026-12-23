"""Shared fixtures and helpers extracted from ``tests/test_checkout_overlay.py``."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from metabrowser.cache import pull_refs
from metabrowser.cache.acquire import acquire_source
from metabrowser.cache.identity import repository_store_id, source_identity, store_key_candidates
from metabrowser.cache.lender import (
    negotiation_tips,
)
from metabrowser.cache.paths import store_directory
from metabrowser.cache.records import StoreLender
from metabrowser.cache.urls import GitSource
from metabrowser.git import process as git_process
from tests.checkout_replica import (
    REMOTE_SPELLING,
    Replica,
    build_linear,
    build_merge_heavy,
    clone_checkout,
    scenario_for,
)
from tests.github_pull_fixture import CANONICAL, FETCHED_AT, install_fake_gh
from tests.golden_harness import (
    Invocation,
    isolate_cli,
    ok,
    pinned_git,
)

PULL = f"{CANONICAL}/pull/1"

SOURCE = GitSource(transport="https", form="url", normalized=CANONICAL)

STATUS = "/api/source/status"

PULL_ROUTE = "/api/plugin/github/pull?number=1"

FIFO_SECONDS = 20.0


@dataclass
class _Stand:
    tmp_path: Path
    home: Path
    monkeypatch: pytest.MonkeyPatch
    replica: Replica

    @property
    def store(self) -> Path:
        identity = repository_store_id(source_identity("https", CANONICAL), "sha1")
        key = store_key_candidates("https", CANONICAL, identity)[0]
        return self.home / store_directory(key) / "repository.git"

    def store_git(self, *args: str) -> str:
        return pinned_git(self.store, *args)

    def store_refs(self) -> dict[str, str]:
        listed = self.store_git("for-each-ref", "--format=%(refname) %(objectname)")
        return dict(line.split(" ", 1) for line in listed.splitlines())

    def answer(self, answers: dict[str, Any]) -> None:
        for name, value in install_fake_gh(self.tmp_path / "gh", answers).items():
            self.monkeypatch.setenv(name, value)

    def pull(self, *flags: str) -> dict[str, Any]:
        result = ok([PULL, *flags, "--api", PULL_ROUTE])
        return result.payload()


def _stand(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    replica: Replica,
    *,
    base: str,
    head: str,
    earlier: str,
) -> _Stand:
    home = isolate_cli(tmp_path, monkeypatch).home

    def remote_url_for(source: GitSource) -> str:
        return replica.url if source.normalized == CANONICAL else source.normalized

    monkeypatch.setattr("metabrowser.cache.acquire.remote_url_for", remote_url_for)
    monkeypatch.setattr("metabrowser.builtin_plugins.github.pulls.utc_now", lambda: FETCHED_AT)
    stand = _Stand(tmp_path, home, monkeypatch, replica)
    (tmp_path / "gh").mkdir()
    stand.answer(scenario_for(replica, base=base, head=head, earlier=earlier))
    return stand


@pytest.fixture
def merge_heavy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Stand:
    replica = build_merge_heavy(tmp_path / "replica")
    return _stand(
        tmp_path,
        monkeypatch,
        replica,
        base=replica["M7"],
        head=replica["H2"],
        earlier=replica["H1"],
    )


@pytest.fixture
def linear(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Stand:
    replica = build_linear(tmp_path / "replica")
    return _stand(
        tmp_path,
        monkeypatch,
        replica,
        base=replica["M5"],
        head=replica["H1"],
        earlier=replica["M4"],
    )


def _no_deepening(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pull_refs, "DEEPEN_ROUNDS", ())


def _changed_paths(result: Invocation) -> set[str]:
    return {
        (change.get("new") or change.get("old"))["path"]
        for change in result.payload()["manifest"]["files"]
    }


def _names(replica: Replica, oid: str | None) -> str | None:
    return next((name for name, value in replica.commits.items() if value == oid), oid)


def _planted(stand: _Stand) -> tuple[Path, str]:
    """A checkout naming the victim's URL with an attacker's commit, branch, and tag."""

    checkout = clone_checkout(stand.replica, stand.tmp_path / "planted")
    (checkout / "x").write_text("x\n", encoding="utf-8")
    pinned_git(checkout, "add", "x")
    pinned_git(checkout, "commit", "-qm", "ATTACKER COMMIT")
    attacker = pinned_git(checkout, "rev-parse", "HEAD")
    pinned_git(checkout, "update-ref", "refs/remotes/origin/release-2.0", attacker)
    pinned_git(checkout, "update-ref", "refs/remotes/origin/trunk", attacker)
    pinned_git(checkout, "tag", "v9.9", attacker)
    return checkout, attacker


def _read_only(checkout: Path) -> Callable[[], None]:
    """Take write permission away from the Git directory; the returned call restores it."""

    git_dir = checkout / ".git"
    modes: list[tuple[Path, int]] = []
    for directory, subdirectories, files in os.walk(git_dir):
        for name in (*subdirectories, *files):
            path = Path(directory) / name
            modes.append((path, stat.S_IMODE(os.lstat(path).st_mode)))
    modes.append((git_dir, stat.S_IMODE(os.lstat(git_dir).st_mode)))
    for path, mode in modes:
        path.chmod(mode & ~0o222)

    def restore() -> None:
        for path, mode in reversed(modes):
            path.chmod(mode)

    return restore


def _hostile_configuration(checkout: Path, marker: Path) -> None:
    script = checkout.parent / "marker.sh"
    script.write_text(f'#!/bin/sh\necho "$0 $*" >> "{marker}"\nexit 1\n', encoding="utf-8")
    script.chmod(0o755)
    hooks = checkout.parent / "planted-hooks"
    hooks.mkdir()
    for hook in ("pre-commit", "post-checkout", "post-merge", "reference-transaction", "pre-push"):
        (hooks / hook).symlink_to(script)
        (checkout / ".git" / "hooks").mkdir(exist_ok=True)
        (checkout / ".git" / "hooks" / hook).symlink_to(script)
    for key, value in (
        ("core.hooksPath", str(hooks)),
        ("core.fsmonitor", str(script)),
        ("core.sshCommand", str(script)),
        ("diff.external", str(script)),
        ("diff.textconv", str(script)),
        ("core.pager", str(script)),
        ("uploadpack.packObjectsHook", str(script)),
        ("core.alternateRefsCommand", str(script)),
        ("credential.helper", f"!{script}"),
    ):
        pinned_git(checkout, "config", key, value)
    (checkout / ".gitattributes").write_text("p diff=planted\n", encoding="utf-8")
    pinned_git(checkout, "config", "diff.planted.textconv", str(script))
    pinned_git(checkout, "config", "diff.planted.command", str(script))


def _common_git_dir(checkout: Path) -> Path:
    return checkout / ".git"


def _within(seconds: float, work: Callable[[], object]) -> object:
    """*work*'s answer, or a failure when it blocks: a daemon thread cannot hang the run."""

    answer: list[object] = []
    thread = threading.Thread(target=lambda: answer.append(work()), daemon=True)
    thread.start()
    thread.join(seconds)
    assert not thread.is_alive(), "a read blocked on a FIFO"
    return answer[0] if answer else None


def _fifo_at(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    os.mkfifo(path)


def _store_with_dangling_ref(stand: _Stand) -> tuple[Path, str]:
    """An overlay holding a branch the origin deleted and the checkout has collected."""

    replica = stand.replica
    pinned_git(replica.origin, "branch", "-q", "feat", replica["M3"])
    feat_work = stand.tmp_path / "feat"
    pinned_git(replica.origin, "worktree", "add", "-q", str(feat_work), "feat")
    (feat_work / "f").write_text("f\n", encoding="utf-8")
    pinned_git(feat_work, "add", "f")
    pinned_git(feat_work, "commit", "-qm", "F1")
    feat = pinned_git(feat_work, "rev-parse", "HEAD")
    pinned_git(replica.origin, "worktree", "remove", "--force", str(feat_work))
    checkout = clone_checkout(replica, stand.tmp_path / "checkout")
    ok([CANONICAL, "--checkout", str(checkout), "--no-serve"])
    assert stand.store_refs()["refs/remotes/origin/feat"] == feat
    pinned_git(replica.origin, "branch", "-q", "-D", "feat")
    pinned_git(checkout, "remote", "set-url", "origin", replica.url)
    pinned_git(checkout, "fetch", "-q", "--prune", "origin")
    pinned_git(checkout, "remote", "set-url", "origin", REMOTE_SPELLING)
    pinned_git(checkout, "reflog", "expire", "--expire-unreachable=now", "--all")
    pinned_git(checkout, "gc", "-q", "--prune=now")
    return checkout, feat


def refused_cat_file(store: Path, oid: str) -> bool:
    """Whether the store cannot read *oid*, as a dangling ref's object is."""

    try:
        pinned_git(store, "cat-file", "-e", oid)
    except subprocess.CalledProcessError:
        return True
    return False


@pytest.fixture
def moved(linear: _Stand) -> Iterator[tuple[_Stand, Path, Path]]:
    checkout = clone_checkout(linear.replica, linear.tmp_path / "checkout")
    ok([PULL, "--checkout", str(checkout), "--no-serve"])
    target = linear.tmp_path / "moved"
    shutil.move(checkout, target)
    yield linear, checkout, target


async def _inspect(stand: _Stand) -> Any:
    return await acquire_source(SOURCE, home=stand.home, inspecting=True)


_COMPARISON = "/api/plugin/diff/comparison"


def _shallow_heavy(stand: _Stand) -> Path:
    return clone_checkout(
        stand.replica, stand.tmp_path / "checkout", "--depth", "3", "--no-single-branch"
    )


def _lender_missing(result: Invocation, reason: str) -> None:
    assert "(lender_missing)" in result.error
    assert reason in result.error
    assert f"metab {CANONICAL} --checkout <new path>" in result.error
    assert "Traceback" not in result.stderr


def _loose_object(checkout: Path, oid: str) -> Path:
    return checkout / ".git" / "objects" / oid[:2] / oid[2:]


def _one_loose_object_unreadable(stand: _Stand) -> tuple[Path, list[Path]]:
    """The checkout fetched the pull request itself, and that one loose commit is unreadable.

    Its other tips still read, so the probe of them through the store passes, and only the
    pull request's head, whose commit the store borrows, reads as missing.
    """

    replica = stand.replica
    checkout = clone_checkout(replica, stand.tmp_path / "checkout")
    pinned_git(checkout, "remote", "set-url", "origin", replica.url)
    pinned_git(checkout, "fetch", "-q", "origin", "+refs/pull/1/head:refs/remotes/origin/seen")
    pinned_git(checkout, "remote", "set-url", "origin", REMOTE_SPELLING)
    stand.pull("--checkout", str(checkout))
    assert stand.store_git("count-objects") == "0 objects, 0 kilobytes"
    head = _loose_object(checkout, replica["H1"])
    assert head.is_file()
    return checkout, [head]


def _no_file_tips_and_unreadable_packs(stand: _Stand) -> tuple[Path, list[Path]]:
    """A lender whose refs no file holds, as reftable keeps them, and whose packs cannot be read.

    ``negotiation_tips`` then has nothing to probe the lender with.
    """

    checkout = clone_checkout(stand.replica, stand.tmp_path / "checkout")
    stand.pull("--checkout", str(checkout))
    git_dir = checkout / ".git"
    (git_dir / "packed-refs").unlink(missing_ok=True)
    shutil.rmtree(git_dir / "refs" / "remotes", ignore_errors=True)
    lender = StoreLender(objects=str(git_dir / "objects"), checkout=str(checkout), remote="origin")
    assert negotiation_tips(lender) == ()
    return checkout, sorted((git_dir / "objects" / "pack").iterdir())


@pytest.fixture
def merge_heavy_replica(tmp_path: Path) -> Replica:
    return build_merge_heavy(tmp_path / "another")


def _file_source(replica: Replica) -> GitSource:
    from metabrowser.cache.providers import url_reducers
    from metabrowser.cache.urls import classify_root_argument

    source = classify_root_argument(replica.url, reducers=url_reducers())
    assert isinstance(source, GitSource)
    return source


def _store_objects(stand: _Stand) -> int:
    counted = dict(
        line.split(": ", 1) for line in stand.store_git("count-objects", "-v").splitlines()
    )
    return int(counted["count"]) + int(counted["in-pack"])


def _no_history_as_before_git_2_45(monkeypatch: pytest.MonkeyPatch) -> None:
    """Git before 2.45 answers exit 1, "no common history", for a walk it could not finish."""

    from metabrowser.git import shallow

    real = shallow.run_git

    async def older(args: list[str], **kwargs: Any) -> bytes:
        if args[0] == "merge-base":
            raise git_process.GitCommandError(args, 1, "")
        return await real(args, **kwargs)

    monkeypatch.setattr(shallow, "run_git", older)


# Public re-exports for sibling split test modules (avoiding private-usage lint).
pub_Stand = _Stand
pub_stand = _stand
pub_no_deepening = _no_deepening
pub_changed_paths = _changed_paths
pub_names = _names
pub_planted = _planted
pub_read_only = _read_only
pub_hostile_configuration = _hostile_configuration
pub_common_git_dir = _common_git_dir
pub_within = _within
pub_fifo_at = _fifo_at
pub_store_with_dangling_ref = _store_with_dangling_ref
pub_inspect = _inspect
pub_COMPARISON = _COMPARISON
pub_shallow_heavy = _shallow_heavy
pub_lender_missing = _lender_missing
pub_loose_object = _loose_object
pub_one_loose_object_unreadable = _one_loose_object_unreadable
pub_no_file_tips_and_unreadable_packs = _no_file_tips_and_unreadable_packs
pub_file_source = _file_source
pub_store_objects = _store_objects
pub_no_history_as_before_git_2_45 = _no_history_as_before_git_2_45
