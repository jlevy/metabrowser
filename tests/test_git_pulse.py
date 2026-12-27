"""Unit and route tests for ``src/metabrowser/git/pulse.py`` and ``GET /api/git/pulse``."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import subprocess
import threading
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest import mock

import pytest
from pydantic import ValidationError
from starlette.testclient import TestClient

from metabrowser import event_log, paths_safe
from metabrowser import home as home_module
from metabrowser.git import process as git_process
from metabrowser.git import pulse as pulse_module
from metabrowser.git import ref_state as ref_state_module
from metabrowser.git import repo as git_repo
from metabrowser.git import shallow as git_shallow
from metabrowser.git.history import clear_kept_scopes
from metabrowser.git.process import (
    GitCommandError,
    GitLocation,
    GitTimeoutError,
    repository_store_target,
)
from metabrowser.git.pulse import (
    GitPulseCommitsResponse,
    GitPulseResponse,
    PulseChurn,
    PulseChurnReason,
    PulseChurnState,
    PulseCommitBarsReason,
    PulseIndex,
    PulseIndexService,
    PulseProgress,
    PulseProgressState,
    PulseScope,
    PulseTotals,
    PulseWindow,
    cancel_pulse_location,
    clear_pulse_cache,
    contributor_id_for,
    is_bot_author,
    lifespan_pulse_service,
)
from metabrowser.git.ref_state import clear_ref_state_cache
from metabrowser.git.route_memo import GIT_ANSWERS
from metabrowser.git.tree_source import git_revision_subject
from metabrowser.home import METABROWSER_CACHE_DIR_ENV
from metabrowser.server import app
from metabrowser.source import attach_subject, reset_source_session
from tests.loop_gate import held_until
from tests.required_tools import needs_git

pytestmark = needs_git

_PINNING = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
)


def _git_version() -> tuple[int, int]:
    raw = subprocess.run(["git", "--version"], capture_output=True, text=True, check=True).stdout
    match = re.search(r"(\d+)\.(\d+)", raw)
    return (int(match.group(1)), int(match.group(2))) if match else (0, 0)


REF_FORMATS = (
    pytest.param("files", id="files"),
    pytest.param(
        "reftable",
        id="reftable",
        marks=pytest.mark.skipif(
            _git_version() < (2, 45), reason="reftable repositories need Git 2.45 or later"
        ),
    ),
)


def _git(
    cwd: Path,
    *args: str,
    author_name: str = "Alice",
    author_email: str = "alice@example.com",
    when: str = "2024-12-15T12:00:00Z",
    committer_when: str | None = None,
) -> str:
    env = {name: value for name, value in os.environ.items() if name not in _PINNING}
    env.update(
        {
            "GIT_AUTHOR_NAME": author_name,
            "GIT_AUTHOR_EMAIL": author_email,
            "GIT_COMMITTER_NAME": author_name,
            "GIT_COMMITTER_EMAIL": author_email,
            "GIT_AUTHOR_DATE": when,
            "GIT_COMMITTER_DATE": when if committer_when is None else committer_when,
            "GIT_CONFIG_GLOBAL": str(cwd / ".gitconfig-absent"),
            "GIT_CONFIG_SYSTEM": str(cwd / ".gitconfig-absent"),
        }
    )
    result = subprocess.run(
        ["git", "-C", str(cwd), *args], check=True, capture_output=True, env=env
    )
    return result.stdout.decode().strip()


def _commit(
    root: Path,
    filename: str,
    content: str,
    message: str,
    *,
    author_name: str = "Alice",
    author_email: str = "alice@example.com",
    when: str = "2024-12-15T12:00:00Z",
    committer_when: str | None = None,
) -> str:
    path = root / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    _git(root, "add", filename)
    _git(
        root,
        "commit",
        "-qm",
        message,
        author_name=author_name,
        author_email=author_email,
        when=when,
        committer_when=committer_when,
    )
    return _git(root, "rev-parse", "HEAD")


def _init_repo(root: Path, *, ref_format: str = "files") -> Path:
    root.mkdir(parents=True, exist_ok=True)
    extra = ["--ref-format=reftable"] if ref_format == "reftable" else []
    _git(root, "init", "-q", *extra, "-b", "main")
    return root


def _forget_everything() -> None:
    GIT_ANSWERS.clear()
    clear_kept_scopes()
    clear_ref_state_cache()
    git_repo.clear_repo_cache()
    clear_pulse_cache()


@contextmanager
def _serving(root: Path) -> Generator[TestClient]:
    previous = paths_safe.ROOT_DIR
    reset_source_session()
    paths_safe._set_root_dir(root)
    _forget_everything()
    try:
        with TestClient(app) as client:
            yield client
    finally:
        reset_source_session()
        paths_safe._set_root_dir(previous)
        _forget_everything()


# ── Non-repo, Subdirectory, Unborn, and Query Param Validation ───────────────


def test_non_repo_and_subdirectory_return_http_200_negative_envelope(tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "hello.txt").write_text("hi\n")

    with _serving(plain) as client:
        resp = client.get("/api/git/pulse?sync=1")
        assert resp.status_code == 200
        assert resp.json() == {"is_repo": False, "reason": "not_a_repo"}

    repo = _init_repo(tmp_path / "repo")
    _commit(repo, "sub/file.txt", "data\n", "init")
    with _serving(repo / "sub") as client:
        resp = client.get("/api/git/pulse?sync=1")
        assert resp.status_code == 200
        assert resp.json() == {"is_repo": False, "reason": "not_repo_root"}


def test_unborn_head_returns_ready_empty_pulse(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "unborn")
    with _serving(repo) as client:
        resp = client.get("/api/git/pulse?sync=1&now=1735689600")
        assert resp.status_code == 200
        assert "etag" not in {k.lower() for k in resp.headers}
        body = GitPulseResponse.model_validate(resp.json())
        assert body.progress.state is PulseProgressState.ready
        assert body.progress.commits_scanned == 0
        assert body.totals.commits_default == 0
        assert body.totals.commits_all == 0
        assert body.totals.commits_window == 0
        assert body.totals.branches == 0
        assert body.totals.tags == 0
        assert body.by_weekday == (0, 0, 0, 0, 0, 0, 0)
        assert body.latest_commit is None
        assert body.churn.state is PulseChurnState.skipped
        assert body.churn.reason is PulseChurnReason.not_requested

        # Bounded window with include_churn=1 on unborn repo reports 0/0/0 ready churn.
        resp2 = client.get("/api/git/pulse?window=30d&include_churn=1&sync=1&now=1735689600")
        assert resp2.status_code == 200
        body2 = GitPulseResponse.model_validate(resp2.json())
        assert body2.churn.state is PulseChurnState.ready
        assert body2.churn.files == 0
        assert body2.churn.additions == 0
        assert body2.churn.deletions == 0


@pytest.mark.parametrize(
    ("query", "param"),
    [
        ("window=2w", "window"),
        ("scope=everything", "scope"),
        ("include_churn=2", "include_churn"),
        ("sync=maybe", "sync"),
        ("now=not-an-int", "now"),
        ("now=-1", "now"),
        ("now=999999999999999", "now"),
    ],
)
def test_invalid_query_params_return_http_400(tmp_path: Path, query: str, param: str) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit(repo, "a.txt", "a\n", "init")
    with _serving(repo) as client:
        resp = client.get(f"/api/git/pulse?{query}")
        assert resp.status_code == 400
        data = resp.json()
        assert data["code"] == "invalid_param"
        assert data["param"] == param


# ── Scope Alignment, Worktrees, and Bare Pinned Revisions ────────────────────


def test_scope_default_vs_all_excludes_other_worktree_detached_head(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "main-wt")
    c1 = _commit(repo, "a.txt", "a\n", "c1", when="2024-12-01T10:00:00Z")
    _commit(repo, "b.txt", "b\n", "c2", when="2024-12-02T10:00:00Z")

    # Side branch commit visible in scope=all.
    _git(repo, "checkout", "-q", "-b", "side")
    _commit(repo, "side.txt", "s\n", "side commit", when="2024-12-03T10:00:00Z")
    _git(repo, "checkout", "-q", "main")

    # Second worktree with a detached HEAD commit NOT pointed to by any ref under refs/.
    wt2 = tmp_path / "other-wt"
    _git(repo, "worktree", "add", "-q", "--detach", str(wt2), c1)
    _commit(wt2, "detached.txt", "d\n", "detached worktree commit", when="2024-12-04T10:00:00Z")

    with _serving(repo) as client:
        r_def = client.get("/api/git/pulse?scope=default&sync=1&now=1735689600")
        assert r_def.status_code == 200
        p_def = GitPulseResponse.model_validate(r_def.json())
        assert p_def.totals.commits_default == 2
        assert p_def.totals.commits_all == 3  # excludes other worktree's detached HEAD!

        r_all = client.get("/api/git/pulse?scope=all&sync=1&now=1735689600")
        assert r_all.status_code == 200
        p_all = GitPulseResponse.model_validate(r_all.json())
        assert p_all.totals.commits_default == 2
        assert p_all.totals.commits_all == 3
        assert p_all.totals.commits_window == 3


@pytest.mark.parametrize("ref_format", REF_FORMATS)
def test_linked_worktree_and_ref_backends(tmp_path: Path, ref_format: str) -> None:
    main_repo = _init_repo(tmp_path / "main-repo", ref_format=ref_format)
    _commit(main_repo, "a.txt", "a\n", "root", when="2024-12-05T10:00:00Z")
    _git(main_repo, "branch", "feature")
    wt = tmp_path / "linked-wt"
    _git(main_repo, "worktree", "add", "-q", str(wt), "feature")
    _commit(wt, "f.txt", "f\n", "feature commit", when="2024-12-10T10:00:00Z")

    with _serving(wt) as client:
        resp = client.get("/api/git/pulse?window=30d&include_churn=1&sync=1&now=1735689600")
        assert resp.status_code == 200
        body = GitPulseResponse.model_validate(resp.json())
        assert body.served_ref == "feature"
        assert body.default_branch == "main"
        assert body.totals.commits_default == 2
        assert body.totals.branches == 2
        assert body.shallow is False
        assert body.churn.state is PulseChurnState.ready
        # Both commits fall inside the 30d window (cutoff 2024-12-02), diffing against empty tree.
        assert body.churn.files == 2
        assert body.churn.additions == 2


def test_pinned_revision_store_target_and_no_path_leakage(tmp_path: Path) -> None:
    origin = tmp_path / "origin"
    origin.mkdir(parents=True, exist_ok=True)
    _git(origin, "init", "-q", "-b", "trunk")
    _commit(origin, "a.txt", "a\n", "first", when="2024-12-05T10:00:00Z")
    head_oid = _commit(origin, "b.txt", "line1\nline2\n", "second", when="2024-12-20T10:00:00Z")
    _git(origin, "tag", "v1.0")

    # Bare mirror with refs/remotes/origin/* (matching Metabrowser's mirror layout).
    mirror = tmp_path / "secret-store-dir" / "mirror.git"
    mirror.parent.mkdir(parents=True)
    _git(tmp_path, "init", "--bare", "-q", str(mirror))
    _git(
        mirror,
        "fetch",
        "-q",
        str(origin),
        "+refs/heads/*:refs/remotes/origin/*",
        "+refs/tags/*:refs/tags/*",
    )
    _git(mirror, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/trunk")

    target = repository_store_target(git_dir=mirror)

    async def pin() -> Any:
        pinned = await git_revision_subject(
            target=target,
            commit_oid=head_oid,
            store_identity="test-mirror",
            ref="refs/remotes/origin/trunk",
        )
        await pinned.aclose()
        return pinned

    subject = asyncio.run(pin())

    previous = paths_safe.ROOT_DIR
    reset_source_session()
    _forget_everything()
    try:
        attach_subject(subject)
        with TestClient(app) as client:
            resp = client.get("/api/git/pulse?window=30d&include_churn=1&sync=1&now=1735689600")
            assert resp.status_code == 200
            raw_text = resp.text
            # Must never leak filesystem or store directory paths.
            assert "secret-store-dir" not in raw_text
            assert str(tmp_path) not in raw_text

            body = GitPulseResponse.model_validate(resp.json())
            assert body.default_branch == "trunk"
            assert body.served_ref == "trunk"
            assert body.totals.commits_default == 2
            assert body.totals.commits_all == 2
            assert body.totals.branches == 1
            assert body.totals.tags == 1
            assert body.active_branches[0].name == "trunk"
            assert body.active_branches[0].is_default is True
            assert body.churn.state is PulseChurnState.ready
            assert body.churn.files == 2
            assert body.churn.additions == 3
    finally:
        reset_source_session()
        paths_safe._set_root_dir(previous)
        _forget_everything()


# ── Fast-Forward Incremental Derivation & Force-Push Fallback ────────────────


def test_fast_forward_incremental_matches_cold_walk_exactly(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit(
        repo,
        "a.txt",
        "1\n",
        "c1",
        author_name="Alice Old",
        author_email="alice@example.com",
        when="2024-11-10T10:00:00Z",
    )
    _commit(
        repo,
        "b.txt",
        "2\n",
        "c2",
        author_name="Bob",
        author_email="bob@example.com",
        when="2024-12-05T10:00:00Z",
    )

    with _serving(repo) as client:
        # Warm initial index at old_tip.
        r1 = client.get("/api/git/pulse?window=30d&include_churn=1&sync=1&now=1735689600")
        assert r1.status_code == 200
        assert r1.json()["totals"]["commits_default"] == 2

        # Fast-forward main with a renamed author display name and a merge commit.
        _git(repo, "checkout", "-q", "-b", "topic")
        _commit(
            repo,
            "topic.txt",
            "t1\nt2\n",
            "topic work",
            author_name="Alice New",
            author_email="alice@example.com",
            when="2024-12-18T10:00:00Z",
        )
        _git(repo, "checkout", "-q", "main")
        _commit(
            repo,
            "main.txt",
            "m1\n",
            "main work",
            author_name="Carol",
            author_email="carol@example.com",
            when="2024-12-19T10:00:00Z",
        )
        _git(
            repo,
            "merge",
            "-q",
            "--no-ff",
            "-m",
            "merge topic",
            "topic",
            author_name="Alice New",
            author_email="alice@example.com",
            when="2024-12-20T10:00:00Z",
        )

        # Served via incremental fast-forward update (old_tip..new_tip).
        r_inc_all = client.get("/api/git/pulse?window=all&sync=1&now=1735689600")
        r_inc_30d = client.get("/api/git/pulse?window=30d&include_churn=1&sync=1&now=1735689600")
        assert r_inc_all.status_code == 200
        assert r_inc_30d.status_code == 200
        inc_all = r_inc_all.json()
        inc_30d = r_inc_30d.json()

        # Clear every cache to force a cold walk of new_tip and compare bit-for-bit!
        _forget_everything()
        r_cold_all = client.get("/api/git/pulse?window=all&sync=1&now=1735689600")
        r_cold_30d = client.get("/api/git/pulse?window=30d&include_churn=1&sync=1&now=1735689600")
        assert r_cold_all.status_code == 200
        assert r_cold_30d.status_code == 200

        assert inc_all == r_cold_all.json()
        assert inc_30d == r_cold_30d.json()
        # Verify merge vs non-merge accounting and updated display name.
        assert inc_all["totals"]["commits_default"] == 5
        assert inc_all["totals"]["non_merge_window"] == 4
        alice = next(
            c
            for c in inc_all["top_contributors"]
            if c["id"] == contributor_id_for("", "alice@example.com")
        )
        assert alice["title"] == "Alice New"
        assert alice["commits"] == 3


def test_force_push_non_ancestor_falls_back_to_cold_walk(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    base = _commit(repo, "a.txt", "1\n", "base", when="2024-12-01T10:00:00Z")
    _commit(repo, "b.txt", "2\n", "old tip", when="2024-12-10T10:00:00Z")

    with _serving(repo) as client:
        r1 = client.get("/api/git/pulse?sync=1&now=1735689600")
        assert r1.status_code == 200
        assert r1.json()["latest_commit"]["title"] == "old tip"

        # Rewrite history (force-push): reset to base and make a diverged commit.
        _git(repo, "reset", "--hard", "-q", base)
        _commit(repo, "c.txt", "3\n", "rewritten tip", when="2024-12-20T10:00:00Z")

        r_after = client.get("/api/git/pulse?window=30d&include_churn=1&sync=1&now=1735689600")
        assert r_after.status_code == 200
        after_data = r_after.json()
        assert after_data["latest_commit"]["title"] == "rewritten tip"
        assert after_data["totals"]["commits_default"] == 2

        _forget_everything()
        r_cold = client.get("/api/git/pulse?window=30d&include_churn=1&sync=1&now=1735689600")
        assert after_data == r_cold.json()


def test_second_parent_reparenting_merge_matches_cold_walk(tmp_path: Path) -> None:
    """When old_tip is merged as a second parent onto a side branch, fallback stays exact."""
    repo = _init_repo(tmp_path / "repo")
    c0 = _commit(repo, "a.txt", "a\n", "root", when="2024-12-01T10:00:00Z")
    _git(repo, "checkout", "-q", "-b", "side")
    s1 = _commit(repo, "s1.txt", "s1\n", "side1", when="2024-12-02T10:00:00Z")
    _git(repo, "checkout", "-q", "main")
    _commit(repo, "m1.txt", "m1\n", "main1", when="2024-12-03T10:00:00Z")
    _git(
        repo,
        "merge",
        "-q",
        "--no-ff",
        "-m",
        "merge side into main",
        "side",
        when="2024-12-04T10:00:00Z",
    )
    old_tip = _git(repo, "rev-parse", "HEAD")

    with _serving(repo) as client:
        r1 = client.get("/api/git/pulse?sync=1&now=1735689600")
        assert r1.status_code == 200

        # Create a commit from s1 (which is in Reach(old_tip) but NOT on old_tip's first-parent
        # chain!) and merge old_tip into it as the second parent, then fast-forward main to it.
        _git(repo, "checkout", "-q", "-b", "reparent", s1)
        _commit(repo, "r1.txt", "r1\n", "reparent work", when="2024-12-10T10:00:00Z")
        _git(
            repo,
            "merge",
            "-q",
            "--no-ff",
            "-m",
            "merge main as second parent",
            old_tip,
            when="2024-12-11T10:00:00Z",
        )
        new_tip = _git(repo, "rev-parse", "HEAD")
        _git(repo, "checkout", "-q", "main")
        _git(repo, "merge", "-q", "--ff-only", new_tip)
        assert c0 != new_tip

        r_inc = client.get("/api/git/pulse?window=7d&include_churn=1&sync=1&now=1734134400")
        assert r_inc.status_code == 200
        inc_body = r_inc.json()

        _forget_everything()
        r_cold = client.get("/api/git/pulse?window=7d&include_churn=1&sync=1&now=1734134400")
        assert inc_body == r_cold.json()


# ── Shallow Boundary Honesty ─────────────────────────────────────────────────


def test_shallow_clone_reports_boundary_and_refuses_churn_diff(tmp_path: Path) -> None:
    origin = _init_repo(tmp_path / "origin")
    _commit(origin, "a.txt", "1\n", "c1", when="2024-11-01T10:00:00Z")
    _commit(origin, "b.txt", "2\n", "c2", when="2024-12-01T10:00:00Z")
    _commit(origin, "c.txt", "3\n", "c3", when="2024-12-20T10:00:00Z")

    shallow = tmp_path / "shallow"
    _git(tmp_path, "clone", "-q", "--depth=2", f"file://{origin}", str(shallow))

    with _serving(shallow) as client:
        resp = client.get("/api/git/pulse?window=30d&include_churn=1&sync=1&now=1735689600")
        assert resp.status_code == 200
        body = GitPulseResponse.model_validate(resp.json())
        assert body.shallow is True
        assert body.shallow_since == "2024-12-01T10:00:00Z"
        assert body.totals.commits_default == 2
        assert body.churn.state is PulseChurnState.unknown
        assert body.churn.reason is PulseChurnReason.history_unavailable
        assert body.churn.files is None
        assert body.churn.additions is None
        assert body.churn.deletions is None
        assert body.churn.exact is False

    # Linked worktree of a shallow repository also detects the common shallow file.
    wt = tmp_path / "shallow-wt"
    _git(shallow, "worktree", "add", "-q", "--detach", str(wt), "HEAD")
    with _serving(wt) as client:
        resp = client.get("/api/git/pulse?window=30d&include_churn=1&sync=1&now=1735689600")
        assert resp.status_code == 200
        body = GitPulseResponse.model_validate(resp.json())
        assert body.shallow is True
        assert body.shallow_since == "2024-12-01T10:00:00Z"
        assert body.churn.state is PulseChurnState.unknown
        assert body.churn.reason is PulseChurnReason.history_unavailable


def test_unreadable_and_corrupt_shallow_file_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit(repo, "a.txt", "1\n", "c1", when="2024-12-10T10:00:00Z")

    # Unreadable shallow boundary (read_boundary returns None): fails closed as shallow.
    with monkeypatch.context() as mp:
        mp.setattr(git_shallow, "read_boundary", lambda _p: None)
        with _serving(repo) as client:
            resp = client.get("/api/git/pulse?window=30d&include_churn=1&sync=1&now=1735689600")
            assert resp.status_code == 200
            body = GitPulseResponse.model_validate(resp.json())
            assert body.shallow is True
            assert body.shallow_since is None
            assert body.churn.state is PulseChurnState.unknown
            assert body.churn.reason is PulseChurnReason.history_unavailable

    # Corrupt .git/shallow rejected by Git itself: surfaces failed state with no path leaks.
    (repo / ".git" / "shallow").write_text("not-a-sha\n", encoding="utf-8")
    with _serving(repo) as client:
        resp = client.get("/api/git/pulse?window=30d&include_churn=1&sync=1&now=1735689600")
        assert resp.status_code == 200
        assert str(tmp_path) not in resp.text
        body = GitPulseResponse.model_validate(resp.json())
        assert body.progress.state is PulseProgressState.failed
        assert body.totals == PulseTotals()
        assert body.churn.state is PulseChurnState.unknown


# ── Background Indexing Progress, Single-Flight, Truncation, and Cooldown ────


def test_sync0_indexing_progress_honesty_and_single_flight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_repo(tmp_path / "repo")
    for idx in range(5):
        _commit(
            repo,
            f"f{idx}.txt",
            f"line {idx}\n",
            f"commit {idx}",
            when=f"2024-12-{10 + idx:02d}T10:00:00Z",
        )

    async def scenario() -> None:
        location = GitLocation.filesystem(repo)
        context, _info = await git_repo.repo_info(location)
        assert context is not None
        state = await ref_state_module.ref_state(location)

        started = asyncio.Event()
        release = asyncio.Event()
        walk_calls = 0
        real_stream = pulse_module._stream_log_walk

        async def gated_stream(*args: Any, **kwargs: Any) -> Any:
            nonlocal walk_calls
            walk_calls += 1
            on_first = kwargs.get("on_first_commit")
            on_checkpoint = kwargs.get("on_checkpoint")
            # Run real walk first to get genuine first commit, then pause mid-stream.
            result = await real_stream(*args, **kwargs)
            if on_first is not None and result.head_commit is not None:
                on_first(
                    pulse_module._make_commit_summary(
                        result.head_commit, result.authors[result.head_commit.author_idx]
                    )
                )
            if on_checkpoint is not None:
                on_checkpoint(2)
            started.set()
            await release.wait()
            return result

        monkeypatch.setattr(pulse_module, "_stream_log_walk", gated_stream)
        service = PulseIndexService(prefix_commits=2)

        # Call 1 (sync=0) starts background walk and returns indexing immediately.
        p1 = await service.get_pulse(
            location=location,
            context=context,
            scope=PulseScope.default,
            window=PulseWindow.all,
            include_churn=False,
            sync=False,
            now=1735689600,
            state=state,
            served_ref="main",
        )
        assert p1.progress.state is PulseProgressState.indexing
        assert p1.totals == PulseTotals()  # All None, zero fabricated zeros!
        assert p1.by_weekday is None

        await asyncio.wait_for(started.wait(), timeout=5.0)

        # Call 2 (sync=0) joins the in-flight job and observes the in-stream checkpoint.
        p2 = await service.get_pulse(
            location=location,
            context=context,
            scope=PulseScope.default,
            window=PulseWindow.all,
            include_churn=False,
            sync=False,
            now=1735689600,
            state=state,
            served_ref="main",
        )
        assert p2.progress.state is PulseProgressState.indexing
        assert p2.progress.commits_scanned == 2
        assert p2.latest_commit is not None
        assert p2.latest_commit.title == "commit 4"
        assert p2.totals == PulseTotals()
        assert p2.by_weekday is None

        # Call 3 (sync=1) awaits the SAME single-flight job (never spawning a second walk).
        waiter = asyncio.create_task(
            service.get_pulse(
                location=location,
                context=context,
                scope=PulseScope.default,
                window=PulseWindow.all,
                include_churn=False,
                sync=True,
                now=1735689600,
                state=state,
                served_ref="main",
            )
        )
        release.set()
        p3 = await asyncio.wait_for(waiter, timeout=5.0)
        assert p3.progress.state is PulseProgressState.ready
        assert p3.totals.commits_default == 5
        assert p3.progress.commits_scanned == 5
        assert walk_calls == 1
        await service.close_all()

    asyncio.run(scenario())


def test_truncation_cap_reports_covers_since_and_refuses_empty_tree_churn(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    for idx in range(6):
        _commit(
            repo,
            f"f{idx}.txt",
            f"line {idx}\n",
            f"commit {idx}",
            when=f"2024-12-{10 + idx:02d}T10:00:00Z",
        )

    async def scenario() -> None:
        location = GitLocation.filesystem(repo)
        context, _info = await git_repo.repo_info(location)
        assert context is not None
        state = await ref_state_module.ref_state(location)
        service = PulseIndexService(max_commits=3)

        resp = await service.get_pulse(
            location=location,
            context=context,
            scope=PulseScope.default,
            window=PulseWindow.d30,
            include_churn=True,
            sync=True,
            now=1735689600,
            state=state,
            served_ref="main",
        )
        assert resp.progress.state is PulseProgressState.ready
        assert resp.progress.truncated is True
        assert resp.progress.commits_scanned == 3
        assert resp.progress.covers_since == "2024-12-13T10:00:00Z"
        # Exact total recovered via rev-list --count when truncated.
        assert resp.totals.commits_default == 6
        assert resp.totals.commits_window == 3
        # Window extends past the truncated walk: must refuse rather than diff empty tree.
        assert resp.churn.state is PulseChurnState.unknown
        assert resp.churn.reason is PulseChurnReason.history_unavailable
        await service.close_all()

    asyncio.run(scenario())


def test_failure_cooldown_suppresses_spin_loop_and_recovers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit(repo, "a.txt", "a\n", "init", when="2024-12-10T10:00:00Z")

    async def scenario() -> None:
        location = GitLocation.filesystem(repo)
        context, _info = await git_repo.repo_info(location)
        assert context is not None
        state = await ref_state_module.ref_state(location)

        fake_clock = [100.0]
        attempts = 0
        real_stream = pulse_module._stream_log_walk

        async def flaky_stream(*args: Any, **kwargs: Any) -> Any:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise GitTimeoutError("timed out")
            return await real_stream(*args, **kwargs)

        monkeypatch.setattr(pulse_module, "_stream_log_walk", flaky_stream)
        service = PulseIndexService(retry_after_s=30.0, clock=lambda: fake_clock[0])

        # First call fails and records cooldown.
        r1 = await service.get_pulse(
            location=location,
            context=context,
            scope=PulseScope.default,
            window=PulseWindow.all,
            include_churn=False,
            sync=True,
            now=1735689600,
            state=state,
            served_ref="main",
        )
        assert r1.progress.state is PulseProgressState.failed
        assert r1.progress.reason == "timeout"
        assert r1.totals == PulseTotals()
        assert attempts == 1

        # Second call inside cooldown returns cached failure without respawning Git.
        fake_clock[0] = 115.0
        r2 = await service.get_pulse(
            location=location,
            context=context,
            scope=PulseScope.default,
            window=PulseWindow.all,
            include_churn=False,
            sync=True,
            now=1735689600,
            state=state,
            served_ref="main",
        )
        assert r2.progress.state is PulseProgressState.failed
        assert r2.progress.reason == "timeout"
        assert attempts == 1

        # Once past retry_after_s, service retries and recovers cleanly.
        fake_clock[0] = 131.0
        r3 = await service.get_pulse(
            location=location,
            context=context,
            scope=PulseScope.default,
            window=PulseWindow.all,
            include_churn=False,
            sync=True,
            now=1735689600,
            state=state,
            served_ref="main",
        )
        assert r3.progress.state is PulseProgressState.ready
        assert r3.totals.commits_default == 1
        assert attempts == 2
        await service.close_all()

    asyncio.run(scenario())


# ── HTTP Caching (ref_state Memoization, 304, MAX_REF_ENTRIES Fallback) ──────


def test_ref_state_memoization_304_and_invalidation(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit(repo, "a.txt", "a\n", "c1", when="2024-12-10T10:00:00Z")

    with _serving(repo) as client:
        r1 = client.get("/api/git/pulse?sync=1&now=1735689600")
        assert r1.status_code == 200
        etag = r1.headers.get("etag")
        assert etag is not None
        assert r1.headers.get("cache-control") == "no-cache"

        # Repeat with If-None-Match hits GIT_ANSWERS with zero Git spawns.
        with (
            mock.patch.object(
                git_process, "run_git_at", side_effect=AssertionError("unexpected run_git_at")
            ),
            mock.patch.object(
                git_process, "spawn_git_at", side_effect=AssertionError("unexpected spawn_git_at")
            ),
        ):
            r2 = client.get("/api/git/pulse?sync=1&now=1735689600", headers={"If-None-Match": etag})
            assert r2.status_code == 304
            assert r2.headers.get("etag") == etag

        # Relative window at two distinct explicit `now` values produces distinct ETags.
        r3 = client.get("/api/git/pulse?window=30d&sync=1&now=1735689600")
        r4 = client.get("/api/git/pulse?window=30d&sync=1&now=1735689660")
        assert r3.headers["etag"] != r4.headers["etag"]

        # New commit moves ref_state and invalidates the cached answer.
        _commit(repo, "b.txt", "b\n", "c2", when="2024-12-20T10:00:00Z")
        r5 = client.get("/api/git/pulse?sync=1&now=1735689600", headers={"If-None-Match": etag})
        assert r5.status_code == 200
        assert r5.headers["etag"] != etag
        assert r5.json()["totals"]["commits_default"] == 2


def test_max_ref_entries_uncached_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit(repo, "a.txt", "a\n", "c1", when="2024-12-10T10:00:00Z")

    monkeypatch.setattr(ref_state_module, "MAX_REF_ENTRIES", 0)

    with _serving(repo) as client:
        r1 = client.get("/api/git/pulse?sync=1&now=1735689600")
        assert r1.status_code == 200
        assert "etag" not in {k.lower() for k in r1.headers}
        assert len(GIT_ANSWERS) == 0
        assert r1.json()["totals"]["commits_default"] == 1

        _commit(repo, "b.txt", "b\n", "c2", when="2024-12-20T10:00:00Z")
        r2 = client.get("/api/git/pulse?sync=1&now=1735689600")
        assert r2.status_code == 200
        assert "etag" not in {k.lower() for k in r2.headers}
        assert r2.json()["totals"]["commits_default"] == 2


# ── Churn Caps, All 6 Windows, Bot Classification, Mailmap, No Email Leak ────


def test_churn_cap_refuses_without_spawning_diff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_repo(tmp_path / "repo")
    for idx in range(4):
        _commit(
            repo,
            f"f{idx}.txt",
            f"x{idx}\n",
            f"c{idx}",
            when=f"2024-12-{10 + idx:02d}T10:00:00Z",
        )

    async def scenario() -> None:
        location = GitLocation.filesystem(repo)
        context, _info = await git_repo.repo_info(location)
        assert context is not None
        state = await ref_state_module.ref_state(location)
        service = PulseIndexService(churn_max_commits=2)

        with mock.patch.object(
            pulse_module,
            "_measure_window_churn",
            side_effect=AssertionError("should not spawn git diff over PULSE_CHURN_MAX_COMMITS"),
        ):
            resp = await service.get_pulse(
                location=location,
                context=context,
                scope=PulseScope.default,
                window=PulseWindow.d30,
                include_churn=True,
                sync=True,
                now=1735689600,
                state=state,
                served_ref="main",
            )
            assert resp.churn.state is PulseChurnState.skipped
            assert resp.churn.reason is PulseChurnReason.too_many_commits

            # window=all always skips churn.
            resp_all = await service.get_pulse(
                location=location,
                context=context,
                scope=PulseScope.default,
                window=PulseWindow.all,
                include_churn=True,
                sync=True,
                now=1735689600,
                state=state,
                served_ref="main",
            )
            assert resp_all.churn.state is PulseChurnState.skipped
            assert resp_all.churn.reason is PulseChurnReason.unbounded_window
        await service.close_all()

    asyncio.run(scenario())


def test_all_six_windows_and_long_history_adaptive_month_buckets(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    # Span 10 years so window=all switches to adaptive month buckets capped at <= 52.
    _commit(repo, "y2015.txt", "1\n", "2015", when="2015-01-15T10:00:00Z")
    _commit(repo, "y2020.txt", "2\n", "2020", when="2020-06-15T10:00:00Z")
    _commit(repo, "y2024.txt", "3\n", "2024", when="2024-12-31T20:00:00Z")
    now = int(datetime(2025, 1, 1, 0, 0, 0, tzinfo=UTC).timestamp())

    expected_shapes = {
        "24h": ("hour", 24, 1),
        "7d": ("day", 7, 1),
        "30d": ("day", 30, 1),
        "90d": ("day", 90, 1),
        "1y": ("week", 52, 1),
    }

    with _serving(repo) as client:
        for window, (unit, count, expected_commits) in expected_shapes.items():
            resp = client.get(f"/api/git/pulse?window={window}&sync=1&now={now}")
            assert resp.status_code == 200
            body = GitPulseResponse.model_validate(resp.json())
            assert body.cadence.unit.value == unit
            assert body.cadence.bucket_step == 1
            assert len(body.cadence.buckets) == count
            assert sum(b.commits for b in body.cadence.buckets) == expected_commits
            assert body.totals.commits_window == expected_commits
            assert body.by_weekday is not None
            assert sum(body.by_weekday) == expected_commits

        r_all = client.get(f"/api/git/pulse?window=all&sync=1&now={now}")
        assert r_all.status_code == 200
        p_all = GitPulseResponse.model_validate(r_all.json())
        assert p_all.cadence.unit.value == "month"
        assert p_all.cadence.bucket_step == 3
        assert 1 <= len(p_all.cadence.buckets) <= 52
        assert sum(b.commits for b in p_all.cadence.buckets) == 3


@pytest.mark.parametrize(
    ("first_when", "last_when", "expected_unit", "expected_step"),
    [
        ("2024-06-01T10:00:00Z", "2024-12-15T10:00:00Z", "week", 1),
        ("2022-01-15T10:00:00Z", "2024-12-15T10:00:00Z", "month", 1),
        ("2020-01-15T10:00:00Z", "2024-12-15T10:00:00Z", "month", 2),
        ("2015-01-15T10:00:00Z", "2024-12-15T10:00:00Z", "month", 3),
        ("2000-01-15T10:00:00Z", "2024-12-15T10:00:00Z", "month", 6),
        ("1975-01-15T10:00:00Z", "2024-12-15T10:00:00Z", "month", 12),
    ],
)
def test_all_window_bucket_step_reports_exact_month_folding(
    tmp_path: Path,
    first_when: str,
    last_when: str,
    expected_unit: str,
    expected_step: int,
) -> None:
    repo = _init_repo(tmp_path / f"span-{expected_unit}-{expected_step}")
    _commit(repo, "first.txt", "1\n", "first", when=first_when)
    _commit(repo, "last.txt", "2\n", "last", when=last_when)
    now = int(datetime(2025, 1, 1, 0, 0, 0, tzinfo=UTC).timestamp())

    with _serving(repo) as client:
        pulse_resp = client.get(f"/api/git/pulse?window=all&sync=1&now={now}")
        assert pulse_resp.status_code == 200
        pulse = GitPulseResponse.model_validate(pulse_resp.json())
        assert pulse.cadence.unit.value == expected_unit
        assert pulse.cadence.bucket_step == expected_step
        assert 1 <= len(pulse.cadence.buckets) <= 52
        assert sum(b.commits for b in pulse.cadence.buckets) == 2

        contrib_resp = client.get(f"/api/git/contributors?window=all&sync=1&now={now}")
        assert contrib_resp.status_code == 200
        axis = contrib_resp.json()["axis"]
        assert axis["unit"] == expected_unit
        assert axis["bucket_step"] == expected_step
        assert axis["bucket_count"] == len(pulse.cadence.buckets)


def test_bot_classification_mailmap_disabled_and_zero_raw_email_leakage(tmp_path: Path) -> None:
    assert is_bot_author("dependabot[bot]", "49699333+dependabot[bot]@users.noreply.github.com")
    assert is_bot_author("renovate[bot]", "29139614+renovate[bot]@users.noreply.github.com")
    assert is_bot_author("github-actions", "action@github.com")
    assert not is_bot_author("Sarah Talbot", "talbot@example.com")
    assert not is_bot_author("Chris Abbott", "abbott@example.com")

    repo = _init_repo(tmp_path / "repo")
    # Add a .mailmap that would rewrite alice@example.com if mailmap were NOT disabled!
    (repo / ".mailmap").write_text(
        "Mapped Name <mapped@example.com> <alice@example.com>\n", encoding="utf-8"
    )
    _git(repo, "add", ".mailmap")
    _git(
        repo,
        "commit",
        "-qm",
        "add mailmap",
        author_name="Alice Real",
        author_email="alice@example.com",
        when="2024-12-10T10:00:00Z",
    )
    # Create a real Git commit with an empty author name and a sensitive email via plumbing.
    parent_oid = _git(repo, "rev-parse", "HEAD")
    tree_oid = _git(repo, "rev-parse", "HEAD^{tree}")
    raw_commit = (
        f"tree {tree_oid}\n"
        f"parent {parent_oid}\n"
        f"author  <private-secret-email@corp.invalid> 1733911200 +0000\n"
        f"committer Alice Real <alice@example.com> 1733911200 +0000\n\n"
        f"blank name commit\n"
    ).encode()
    env = {name: value for name, value in os.environ.items() if name not in _PINNING}
    new_oid = (
        subprocess.run(
            ["git", "-C", str(repo), "hash-object", "-t", "commit", "-w", "--stdin"],
            input=raw_commit,
            check=True,
            capture_output=True,
            env=env,
        )
        .stdout.decode()
        .strip()
    )
    _git(repo, "update-ref", "refs/heads/main", new_oid)

    with _serving(repo) as client:
        resp = client.get("/api/git/pulse?sync=1&now=1735689600")
        assert resp.status_code == 200
        raw_text = resp.text
        # Zero raw email addresses anywhere in /api/git/pulse.
        assert "alice@example.com" not in raw_text
        assert "private-secret-email@corp.invalid" not in raw_text
        # Mailmap must NOT remap Alice Real -> Mapped Name.
        assert "Mapped Name" not in raw_text

        body = GitPulseResponse.model_validate(resp.json())
        by_id = {c.id: c for c in body.top_contributors}
        alice_id = f"git:{hashlib.sha256(b'alice@example.com').hexdigest()[:12]}"
        anon_id = f"git:{hashlib.sha256(b'private-secret-email@corp.invalid').hexdigest()[:12]}"
        assert by_id[alice_id].title == "Alice Real"
        assert by_id[anon_id].title == "Unknown"


# ── Lifespan Shutdown Cancellation, JSON Round-Trip, and Wire Model Guards ───


def test_lifespan_shutdown_cancels_and_reaps_in_flight_walk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit(repo, "a.txt", "a\n", "init", when="2024-12-10T10:00:00Z")

    async def scenario() -> None:
        location = GitLocation.filesystem(repo)
        context, _info = await git_repo.repo_info(location)
        assert context is not None
        state = await ref_state_module.ref_state(location)

        started = asyncio.Event()
        cancelled = False

        async def hanging_walk(*_args: Any, **_kwargs: Any) -> Any:
            nonlocal cancelled
            started.set()
            try:
                await asyncio.sleep(60.0)
            except asyncio.CancelledError:
                cancelled = True
                raise

        monkeypatch.setattr(pulse_module, "_stream_log_walk", hanging_walk)

        async with lifespan_pulse_service():
            service = pulse_module.current_pulse_service()
            resp = await service.get_pulse(
                location=location,
                context=context,
                scope=PulseScope.default,
                window=PulseWindow.all,
                include_churn=False,
                sync=False,
                now=1735689600,
                state=state,
                served_ref="main",
            )
            assert resp.progress.state is PulseProgressState.indexing
            await asyncio.wait_for(started.wait(), timeout=5.0)

        assert cancelled is True

    asyncio.run(scenario())


def test_pulse_index_json_round_trip(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit(repo, "a.txt", "a\n", "c1", when="2024-12-01T10:00:00Z")
    _commit(repo, "b.txt", "b\n", "c2", when="2024-12-15T10:00:00Z")

    async def scenario() -> None:
        location = GitLocation.filesystem(repo)
        context, _info = await git_repo.repo_info(location)
        assert context is not None
        state = await ref_state_module.ref_state(location)
        service = PulseIndexService()
        await service.get_pulse(
            location=location,
            context=context,
            scope=PulseScope.default,
            window=PulseWindow.all,
            include_churn=False,
            sync=True,
            now=1735689600,
            state=state,
            served_ref="main",
        )
        index = service._ready[(location.identity, PulseScope.default)]
        encoded = json.dumps(index.to_json_dict())
        restored = PulseIndex.from_json_dict(json.loads(encoded))
        assert restored == index
        await service.close_all()

    asyncio.run(scenario())


def test_wire_model_rejects_fabricated_zeros_and_extra_fields() -> None:
    with pytest.raises(ValidationError):
        GitPulseResponse(
            generation="abc",
            scope=PulseScope.default,
            window=PulseWindow.all,
            progress=PulseProgress(state=PulseProgressState.indexing, commits_scanned=0),
            totals=PulseTotals(commits_default=0),  # forbidden while indexing!
            timeframe=pulse_module.PulseTimeframe(),
            cadence=pulse_module.PulseCadence(unit=pulse_module.PulseCadenceUnit.week),
            by_weekday=None,
            churn=PulseChurn(state=PulseChurnState.skipped, reason=PulseChurnReason.not_requested),
        )

    with pytest.raises(ValidationError):
        PulseChurn(
            state=PulseChurnState.unknown,
            files=0,
            additions=0,
            deletions=0,
            exact=False,
            reason=PulseChurnReason.history_unavailable,
        )

    with pytest.raises(ValidationError):
        PulseTotals.model_validate({"commits_default": 1, "unexpected": 2})


def test_git_error_from_build_unborn_becomes_http_500_without_local_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_repo(tmp_path / "unborn")

    async def fail_unborn(*_args: Any, **_kwargs: Any) -> Any:
        raise GitCommandError(["for-each-ref"], 128, f"fatal: bad {tmp_path}/secret")

    monkeypatch.setattr("metabrowser.git.routes.build_unborn_pulse", fail_unborn)
    with _serving(repo) as client:
        resp = client.get("/api/git/pulse?sync=1")
        assert resp.status_code == 500
        assert str(tmp_path) not in resp.text


# ── Review A Regression Tests (A1–A11) ───────────────────────────────────────


def test_single_flight_shield_supersession_and_state_none_concurrency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit(repo, "a.txt", "a\n", "c1", when="2024-12-10T10:00:00Z")

    async def scenario() -> None:
        location = GitLocation.filesystem(repo)
        context1, _ = await git_repo.repo_info(location)
        assert context1 is not None
        state1 = await ref_state_module.ref_state(location)
        assert state1 is not None

        real_stream = pulse_module._stream_log_walk

        # Case 1: cancelling one sync=1 waiter must NOT cancel the shared walk for sibling waiters.
        started = asyncio.Event()
        release = asyncio.Event()
        walk_calls = 0

        async def gated_walk(*args: Any, **kwargs: Any) -> Any:
            nonlocal walk_calls
            walk_calls += 1
            started.set()
            await release.wait()
            return await real_stream(*args, **kwargs)

        monkeypatch.setattr(pulse_module, "_stream_log_walk", gated_walk)
        service = PulseIndexService()

        w1 = asyncio.create_task(
            service.get_pulse(
                location=location,
                context=context1,
                scope=PulseScope.default,
                window=PulseWindow.all,
                include_churn=False,
                sync=True,
                now=1735689600,
                state=state1,
                served_ref="main",
            )
        )
        await asyncio.wait_for(started.wait(), timeout=5.0)

        w2 = asyncio.create_task(
            service.get_pulse(
                location=location,
                context=context1,
                scope=PulseScope.default,
                window=PulseWindow.all,
                include_churn=False,
                sync=True,
                now=1735689600,
                state=state1,
                served_ref="main",
            )
        )
        p_async = await service.get_pulse(
            location=location,
            context=context1,
            scope=PulseScope.default,
            window=PulseWindow.all,
            include_churn=False,
            sync=False,
            now=1735689600,
            state=state1,
            served_ref="main",
        )
        assert p_async.progress.state is PulseProgressState.indexing

        w1.cancel()
        with pytest.raises(asyncio.CancelledError):
            await w1

        release.set()
        res2 = await asyncio.wait_for(w2, timeout=5.0)
        assert res2.progress.state is PulseProgressState.ready
        assert res2.totals.commits_default == 1
        assert walk_calls == 1
        await service.close_all()

        # Case 2: ref_state supersession must NOT crash an active sync=1 waiter with CancelledError.
        started2 = asyncio.Event()
        gate_first = asyncio.Event()
        cancelled_first = False
        call_num = 0

        async def superseding_walk(*args: Any, **kwargs: Any) -> Any:
            nonlocal call_num, cancelled_first
            call_num += 1
            if call_num == 1:
                started2.set()
                try:
                    await gate_first.wait()
                except asyncio.CancelledError:
                    cancelled_first = True
                    raise
            return await real_stream(*args, **kwargs)

        monkeypatch.setattr(pulse_module, "_stream_log_walk", superseding_walk)
        service2 = PulseIndexService()

        first_waiter = asyncio.create_task(
            service2.get_pulse(
                location=location,
                context=context1,
                scope=PulseScope.default,
                window=PulseWindow.all,
                include_churn=False,
                sync=True,
                now=1735689600,
                state=state1,
                served_ref="main",
            )
        )
        await asyncio.wait_for(started2.wait(), timeout=5.0)

        # Advance HEAD and ref_state, then arrive with a newer sync=1 request.
        _commit(repo, "b.txt", "b\n", "c2", when="2024-12-12T10:00:00Z")
        git_repo.clear_repo_cache()
        context2, _ = await git_repo.repo_info(location)
        assert context2 is not None
        state2 = await ref_state_module.ref_state(location)
        assert state2 is not None and state2 != state1

        second_res = await service2.get_pulse(
            location=location,
            context=context2,
            scope=PulseScope.default,
            window=PulseWindow.all,
            include_churn=False,
            sync=True,
            now=1735689600,
            state=state2,
            served_ref="main",
        )
        first_res = await asyncio.wait_for(first_waiter, timeout=5.0)
        assert cancelled_first is True
        assert second_res.progress.state is PulseProgressState.ready
        assert second_res.totals.commits_default == 2
        assert first_res.progress.state is PulseProgressState.ready
        assert first_res.totals.commits_default == 2
        await service2.close_all()

        # Case 3a: concurrent state=None, sync=1 requests for the same head_oid share ONE walk.
        started3 = asyncio.Event()
        release3 = asyncio.Event()
        none_walks = 0

        async def none_state_walk(*args: Any, **kwargs: Any) -> Any:
            nonlocal none_walks
            none_walks += 1
            started3.set()
            await release3.wait()
            return await real_stream(*args, **kwargs)

        monkeypatch.setattr(pulse_module, "_stream_log_walk", none_state_walk)
        service3 = PulseIndexService()
        t1 = asyncio.create_task(
            service3.get_pulse(
                location=location,
                context=context2,
                scope=PulseScope.default,
                window=PulseWindow.all,
                include_churn=False,
                sync=True,
                now=1735689600,
                state=None,
                served_ref="main",
            )
        )
        await asyncio.wait_for(started3.wait(), timeout=5.0)
        t2 = asyncio.create_task(
            service3.get_pulse(
                location=location,
                context=context2,
                scope=PulseScope.default,
                window=PulseWindow.all,
                include_churn=False,
                sync=True,
                now=1735689600,
                state=None,
                served_ref="main",
            )
        )
        await asyncio.sleep(0)
        release3.set()
        r_t1, r_t2 = await asyncio.wait_for(asyncio.gather(t1, t2), timeout=5.0)
        assert none_walks == 1
        assert r_t1.progress.state is PulseProgressState.ready
        assert r_t2.progress.state is PulseProgressState.ready
        assert r_t1.totals.commits_default == 2
        assert r_t2.totals.commits_default == 2

        # Case 3b: state=None, sync=0 cancels stale walk when head_oid moves.
        stale_started = asyncio.Event()
        stale_cancelled = False
        release_new = asyncio.Event()
        walk_seq = 0

        async def stale_none_walk(*args: Any, **kwargs: Any) -> Any:
            nonlocal walk_seq, stale_cancelled
            walk_seq += 1
            if walk_seq == 1:
                stale_started.set()
                try:
                    await asyncio.sleep(60.0)
                except asyncio.CancelledError:
                    stale_cancelled = True
                    raise
            await release_new.wait()
            return await real_stream(*args, **kwargs)

        monkeypatch.setattr(pulse_module, "_stream_log_walk", stale_none_walk)
        p_old = await service3.get_pulse(
            location=location,
            context=context1,
            scope=PulseScope.default,
            window=PulseWindow.all,
            include_churn=False,
            sync=False,
            now=1735689600,
            state=None,
            served_ref="main",
        )
        assert p_old.progress.state is PulseProgressState.indexing
        await asyncio.wait_for(stale_started.wait(), timeout=5.0)

        p_new = await service3.get_pulse(
            location=location,
            context=context2,
            scope=PulseScope.default,
            window=PulseWindow.all,
            include_churn=False,
            sync=False,
            now=1735689600,
            state=None,
            served_ref="main",
        )
        assert p_new.progress.state is PulseProgressState.indexing
        await asyncio.sleep(0)
        assert stale_cancelled is True
        release_new.set()
        await service3.close_all()

    asyncio.run(scenario())


def test_relative_window_quantizes_now_for_etag_and_skips_memoizing_transient_churn_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit(repo, "a.txt", "a\n", "c1", when="2024-12-20T10:00:00Z")

    # Part 1: omitted `now` on a relative window ceiling-quantizes both clock_key and buckets
    # so ETag/body match inside the minute and fresh commits earlier in the minute stay included.
    fake_now = [1735689605.0]  # 2025-01-01T00:00:05Z -> ceiling 2025-01-01T00:01:00Z
    monkeypatch.setattr("metabrowser.git.routes.time.time", lambda: fake_now[0])

    with _serving(repo) as client:
        r1 = client.get("/api/git/pulse?window=30d&sync=1")
        assert r1.status_code == 200
        etag1 = r1.headers["etag"]
        body1 = r1.json()
        assert body1["cadence"]["buckets"][-1]["end"] == "2025-01-01T00:01:00Z"

        # Evict GIT_ANSWERS and advance 50s inside the same minute (:55Z): body & ETag match!
        GIT_ANSWERS.clear()
        fake_now[0] = 1735689655.0
        r2 = client.get("/api/git/pulse?window=30d&sync=1")
        assert r2.status_code == 200
        assert r2.headers["etag"] == etag1
        assert r2.json() == body1

        r3 = client.get("/api/git/pulse?window=30d&sync=1", headers={"If-None-Match": etag1})
        assert r3.status_code == 304

        # Crossing into the next minute rotates ETag and bucket boundaries together.
        fake_now[0] = 1735689660.0
        r4 = client.get("/api/git/pulse?window=30d&sync=1")
        assert r4.status_code == 200
        assert r4.headers["etag"] != etag1
        assert r4.json()["cadence"]["buckets"][-1]["end"] == "2025-01-01T00:02:00Z"

    # Part 1b: a fresh commit made earlier in the current minute (:20Z queried at :45Z)
    # is included in every relative window and net window churn without passing explicit `now=`.
    fresh_repo = _init_repo(tmp_path / "fresh-minute-repo")
    _commit(fresh_repo, "fresh.txt", "hello\n", "fresh commit", when="2025-01-01T00:00:20Z")
    fake_now[0] = 1735689645.0  # 2025-01-01T00:00:45Z -> ceiling 2025-01-01T00:01:00Z
    with _serving(fresh_repo) as client:
        for win in ("24h", "7d", "30d", "90d", "1y"):
            resp = client.get(f"/api/git/pulse?window={win}&include_churn=1&sync=1")
            assert resp.status_code == 200, win
            data = resp.json()
            assert data["totals"]["commits_default"] == 1, win
            assert data["totals"]["commits_window"] == 1, win
            assert len(data["top_contributors"]) == 1, win
            assert data["churn"]["state"] == "ready", win
            assert data["churn"]["files"] == 1, win
            assert data["churn"]["additions"] == 1, win

    # Part 2: transient churn failures (too_costly / git_failed) are NEVER memoized in GIT_ANSWERS.
    real_run_git_at = pulse_module.run_git_at
    diff_calls = 0

    async def flaky_diff(args: Any, location: Any, **kwargs: Any) -> bytes:
        nonlocal diff_calls
        if "diff" in args:
            diff_calls += 1
            if diff_calls == 1:
                raise GitTimeoutError("diff timed out")
            if diff_calls == 2:
                raise GitCommandError(list(args), 128, "fatal: transient diff failure")
        return await real_run_git_at(args, location, **kwargs)

    monkeypatch.setattr(pulse_module, "run_git_at", flaky_diff)
    with _serving(repo) as client:
        r_timeout = client.get("/api/git/pulse?window=30d&include_churn=1&sync=1&now=1735689600")
        assert r_timeout.status_code == 200
        assert r_timeout.json()["churn"]["reason"] == "too_costly"
        assert "etag" not in {k.lower() for k in r_timeout.headers}
        assert len(GIT_ANSWERS) == 0

        r_failed = client.get("/api/git/pulse?window=30d&include_churn=1&sync=1&now=1735689600")
        assert r_failed.status_code == 200
        assert r_failed.json()["churn"]["reason"] == "git_failed"
        assert "etag" not in {k.lower() for k in r_failed.headers}
        assert len(GIT_ANSWERS) == 0

        r_ok = client.get("/api/git/pulse?window=30d&include_churn=1&sync=1&now=1735689600")
        assert r_ok.status_code == 200
        assert r_ok.json()["churn"]["state"] == "ready"
        assert r_ok.json()["churn"]["files"] == 1
        assert "etag" in {k.lower() for k in r_ok.headers}
        assert diff_calls == 3


def test_prior_default_invalidated_by_replace_grafts_and_unreadable_shallow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit(repo, "a.txt", "1\n", "c1", when="2024-12-01T10:00:00Z")
    c2 = _commit(repo, "b.txt", "2\n", "c2", when="2024-12-10T10:00:00Z")
    _commit(repo, "c.txt", "3\n", "c3", when="2024-12-20T10:00:00Z")

    # Part 1: git replace --graft changes commit-graph edges without moving HEAD.
    with _serving(repo) as client:
        r1 = client.get("/api/git/pulse?sync=1&now=1735689600")
        assert r1.status_code == 200
        assert r1.json()["totals"]["commits_default"] == 3

        _git(repo, "replace", "--graft", c2)
        r_graft = client.get("/api/git/pulse?sync=1&now=1735689600")
        assert r_graft.status_code == 200
        graft_warm = r_graft.json()
        assert graft_warm["totals"]["commits_default"] == 2

        r_graft_all = client.get("/api/git/pulse?scope=all&sync=1&now=1735689600")
        assert r_graft_all.status_code == 200
        graft_all_warm = r_graft_all.json()
        assert graft_all_warm["totals"]["commits_default"] == 2

        # Warm results under git replace --graft must match a cold walk bit-for-bit.
        _forget_everything()
        assert client.get("/api/git/pulse?sync=1&now=1735689600").json() == graft_warm
        assert client.get("/api/git/pulse?scope=all&sync=1&now=1735689600").json() == graft_all_warm

        # Deleting the replace ref must immediately restore full 3-commit history.
        _git(repo, "replace", "-d", c2)
        r_restored = client.get("/api/git/pulse?sync=1&now=1735689600")
        assert r_restored.status_code == 200
        assert r_restored.json()["totals"]["commits_default"] == 3

        # Part 2: .git/info/grafts invalidates _prior_default on add and removal.
        grafts = repo / ".git" / "info" / "grafts"
        grafts.parent.mkdir(parents=True, exist_ok=True)
        grafts.write_text(f"{c2}\n", encoding="utf-8")
        r_info_graft = client.get("/api/git/pulse?sync=1&now=1735689600")
        assert r_info_graft.status_code == 200
        assert r_info_graft.json()["totals"]["commits_default"] == 2

        grafts.unlink()
        r_info_clean = client.get("/api/git/pulse?sync=1&now=1735689600")
        assert r_info_clean.status_code == 200
        assert r_info_clean.json()["totals"]["commits_default"] == 3

    # Part 3: failed-closed shallow_boundary=None must NEVER match None == None on prior reuse.
    async def check_unreadable_shallow_no_reuse() -> None:
        location = GitLocation.filesystem(repo)
        context, _ = await git_repo.repo_info(location)
        assert context is not None
        walk_calls = 0
        real_stream = pulse_module._stream_log_walk

        async def counting_walk(*args: Any, **kwargs: Any) -> Any:
            nonlocal walk_calls
            walk_calls += 1
            return await real_stream(*args, **kwargs)

        with monkeypatch.context() as mp:
            mp.setattr(git_shallow, "read_boundary", lambda _p: None)
            mp.setattr(pulse_module, "_stream_log_walk", counting_walk)
            service = PulseIndexService()
            r_a = await service.get_pulse(
                location=location,
                context=context,
                scope=PulseScope.default,
                window=PulseWindow.all,
                include_churn=False,
                sync=True,
                now=1735689600,
                state="state-a",
                served_ref="main",
            )
            r_b = await service.get_pulse(
                location=location,
                context=context,
                scope=PulseScope.default,
                window=PulseWindow.all,
                include_churn=False,
                sync=True,
                now=1735689600,
                state="state-b",
                served_ref="main",
            )
            assert r_a.shallow is True and r_b.shallow is True
            assert walk_calls == 2
            await service.close_all()

    asyncio.run(check_unreadable_shallow_no_reuse())


def test_window_all_clamps_epoch_zero_and_far_future_timestamps(tmp_path: Path) -> None:
    # Weekly mode at _MAX_UTC_EPOCH (9999-12-31T23:59:59Z) must not roll into year 10000.
    repo_single = _init_repo(tmp_path / "single-far-future")
    _commit(repo_single, "f.txt", "1\n", "far future", when="@253402300799 +0000")
    with _serving(repo_single) as client:
        resp = client.get("/api/git/pulse?window=all&sync=1")
        assert resp.status_code == 200
        body = GitPulseResponse.model_validate(resp.json())
        assert body.cadence.unit.value == "week"
        assert sum(b.commits for b in body.cadence.buckets) == 1
        assert body.cadence.buckets[-1].end == "9999-12-31T23:59:59Z"

    # Monthly mode spanning 2020..9999 must clamp final bucket end to 9999-12-31T23:59:59Z.
    repo_span = _init_repo(tmp_path / "span-far-future")
    _commit(repo_span, "a.txt", "1\n", "y2020", when="2020-01-01T00:00:00Z")
    _commit(repo_span, "b.txt", "2\n", "y9999", when="@253402300799 +0000")
    with _serving(repo_span) as client:
        resp = client.get("/api/git/pulse?window=all&sync=1")
        assert resp.status_code == 200
        body = GitPulseResponse.model_validate(resp.json())
        assert body.cadence.unit.value == "month"
        assert 1 <= len(body.cadence.buckets) <= 52
        assert sum(b.commits for b in body.cadence.buckets) == 2
        assert body.cadence.buckets[-1].end == "9999-12-31T23:59:59Z"

    # Weekly mode near epoch 0 (Thursday 1970-01-01) must clamp week_start >= 0.
    repo_epoch = _init_repo(tmp_path / "epoch-zero")
    _commit(repo_epoch, "a.txt", "1\n", "epoch0", when="@0 +0000")
    _commit(repo_epoch, "b.txt", "2\n", "epoch1", when="@86400 +0000")
    with _serving(repo_epoch) as client:
        resp = client.get("/api/git/pulse?window=all&sync=1")
        assert resp.status_code == 200
        body = GitPulseResponse.model_validate(resp.json())
        assert body.cadence.unit.value == "week"
        assert body.cadence.buckets[0].start == "1970-01-01T00:00:00Z"
        assert sum(b.commits for b in body.cadence.buckets) == 2


def test_bounded_windows_exclude_future_commits_and_cap_small_now(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit(repo, "old.txt", "0\n", "old", when="2024-11-01T00:00:00Z")
    _commit(repo, "recent.txt", "1\n", "recent", when="2024-12-31T20:00:00Z")
    _commit(repo, "exact.txt", "2\n", "exact now", when="2025-01-01T00:00:00Z")
    _commit(repo, "future.txt", "3\n4\n5\n", "clock skew 2030", when="2030-06-01T00:00:00Z")

    now = int(datetime(2025, 1, 1, 0, 0, 0, tzinfo=UTC).timestamp())
    with _serving(repo) as client:
        resp = client.get(f"/api/git/pulse?window=24h&include_churn=1&sync=1&now={now}")
        assert resp.status_code == 200
        body = GitPulseResponse.model_validate(resp.json())
        # Includes recent + exact-now commits, excludes future 2030 commit.
        assert body.totals.commits_window == 2
        assert sum(b.commits for b in body.cadence.buckets) == 2
        assert body.by_weekday is not None
        assert sum(body.by_weekday) == 2
        assert body.churn.state is PulseChurnState.ready
        assert body.churn.files == 2
        assert body.churn.additions == 2

        # Small now (< duration_s) caps buckets at now and excludes modern commits.
        r_small = client.get("/api/git/pulse?window=30d&sync=1&now=1000")
        assert r_small.status_code == 200
        b_small = GitPulseResponse.model_validate(r_small.json())
        assert b_small.totals.commits_window == 0
        assert len(b_small.cadence.buckets) == 1
        assert b_small.cadence.buckets[0].start == "1970-01-01T00:00:00Z"
        assert b_small.cadence.buckets[0].end == "1970-01-01T00:16:40Z"

        # now=0 emits a single 1970-01-01T00:00:00Z bucket without extending past now.
        r_zero = client.get("/api/git/pulse?window=30d&sync=1&now=0")
        assert r_zero.status_code == 200
        b_zero = GitPulseResponse.model_validate(r_zero.json())
        assert b_zero.totals.commits_window == 0
        assert len(b_zero.cadence.buckets) == 1
        assert b_zero.cadence.buckets[0].end == "1970-01-01T00:00:00Z"


def test_churn_window_base_handles_rebased_and_cherry_picked_author_dates(tmp_path: Path) -> None:
    # c3 authored before cutoff (Nov 15) but committed inside 30d window (Dec 28).
    repo = _init_repo(tmp_path / "repo")
    _commit(repo, "a.txt", "1\n", "c1", when="2024-11-01T10:00:00Z")
    _commit(repo, "b.txt", "1\n2\n", "c2", when="2024-12-20T10:00:00Z")
    _commit(
        repo,
        "c.txt",
        "1\n2\n3\n",
        "c3 cherry-pick",
        when="2024-11-15T10:00:00Z",
        committer_when="2024-12-28T10:00:00Z",
    )

    with _serving(repo) as client:
        resp = client.get("/api/git/pulse?window=30d&include_churn=1&sync=1&now=1735689600")
        assert resp.status_code == 200
        body = GitPulseResponse.model_validate(resp.json())
        assert body.churn.state is PulseChurnState.ready
        assert body.churn.files == 2
        assert body.churn.additions == 5
        assert body.churn.deletions == 0
        assert body.churn.exact is True

    # Even when the ONLY landed commit in the window was cherry-picked with an older author date.
    repo2 = _init_repo(tmp_path / "repo-only-cherry-pick")
    _commit(repo2, "a.txt", "1\n", "c1", when="2024-11-01T10:00:00Z")
    _commit(
        repo2,
        "c.txt",
        "1\n2\n3\n",
        "c2 cherry-pick",
        when="2024-11-15T10:00:00Z",
        committer_when="2024-12-28T10:00:00Z",
    )
    with _serving(repo2) as client:
        resp2 = client.get("/api/git/pulse?window=30d&include_churn=1&sync=1&now=1735689600")
        assert resp2.status_code == 200
        body2 = GitPulseResponse.model_validate(resp2.json())
        assert body2.churn.state is PulseChurnState.ready
        assert body2.churn.files == 1
        assert body2.churn.additions == 3
        assert body2.churn.deletions == 0


def test_unborn_orphan_branch_scope_all_and_default_reflect_existing_branches(
    tmp_path: Path,
) -> None:
    repo = _init_repo(tmp_path / "orphan-repo")
    _commit(repo, "a.txt", "1\n", "c1", when="2024-12-01T10:00:00Z")
    _commit(repo, "b.txt", "2\n", "c2", when="2024-12-20T10:00:00Z")
    _git(repo, "checkout", "-q", "--orphan", "empty-orphan")

    with _serving(repo) as client:
        r_all = client.get(
            "/api/git/pulse?scope=all&window=30d&include_churn=1&sync=1&now=1735689600"
        )
        assert r_all.status_code == 200
        assert "etag" in {k.lower() for k in r_all.headers}
        p_all = GitPulseResponse.model_validate(r_all.json())
        assert p_all.totals.commits_default == 0
        assert p_all.totals.commits_all == 2
        assert p_all.totals.commits_window == 1
        assert p_all.totals.branches == 1
        assert [b.name for b in p_all.active_branches] == ["main"]
        assert p_all.totals.contributors_total == 1
        assert p_all.latest_commit is not None
        assert p_all.churn.state is PulseChurnState.ready
        assert p_all.churn.files == 0

        r_def = client.get("/api/git/pulse?scope=default&sync=1&now=1735689600")
        assert r_def.status_code == 200
        p_def = GitPulseResponse.model_validate(r_def.json())
        assert p_def.totals.commits_default == 0
        assert p_def.totals.commits_all == 2
        assert p_def.totals.commits_window == 0
        assert p_def.totals.branches == 1
        assert [b.name for b in p_def.active_branches] == ["main"]
        assert p_def.latest_commit is None


def test_failed_walk_event_log_span_redacts_and_bounds_stderr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit(repo, "a.txt", "1\n", "c1", when="2024-12-10T10:00:00Z")

    state_dir = tmp_path / "event-state"
    home_module.ensure_storage_root(state_dir)
    home_module.ensure_private_directory(state_dir, event_log.EVENTS_DIRECTORY)
    sink = event_log.EventLog(state_dir / event_log.EVENTS_DIRECTORY, state_dir)

    raw_stderr = (
        ("z" * 2000)
        + " \x1b[31mfatal: https://alice:top-secret-pw@example.com/repo.git "
        + "ghp_1234567890abcdef1234567890abcdef1234"
    )

    async def failing_walk(*_args: Any, **_kwargs: Any) -> Any:
        raise GitCommandError(["log"], 128, raw_stderr)

    monkeypatch.setattr(pulse_module, "_stream_log_walk", failing_walk)

    async def scenario() -> None:
        location = GitLocation.filesystem(repo)
        context, _ = await git_repo.repo_info(location)
        assert context is not None
        state = await ref_state_module.ref_state(location)
        service = PulseIndexService()
        with event_log.installed(sink):
            resp = await service.get_pulse(
                location=location,
                context=context,
                scope=PulseScope.default,
                window=PulseWindow.all,
                include_churn=False,
                sync=True,
                now=1735689600,
                state=state,
                served_ref="main",
            )
            assert resp.progress.state is PulseProgressState.failed
        await service.close_all()

    try:
        asyncio.run(scenario())
        assert sink.path is not None
        records = [json.loads(line) for line in sink.path.read_text(encoding="utf-8").splitlines()]
        failed = [
            r for r in records if r.get("name") == "git_pulse.read" and r.get("outcome") == "failed"
        ]
        assert len(failed) == 1
        attrs = failed[0].get("attrs", {})
        assert "stderr" not in attrs
        stderr_tail = attrs["stderr_tail"]
        assert "example.com/repo.git" in stderr_tail
        assert "[credentials]@" in stderr_tail
        assert "[token]" in stderr_tail
        assert "top-secret-pw" not in stderr_tail
        assert "ghp_1234567890" not in stderr_tail
        assert "\x1b" not in stderr_tail
        assert stderr_tail.startswith("…")
        assert len(stderr_tail) <= event_log.MAX_TEXT_CHARS
    finally:
        sink.close()


def test_api_git_pulse_single_ref_walk_and_repo_info_for_refs_error_not_masked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit(repo, "a.txt", "1\n", "c1", when="2024-12-10T10:00:00Z")

    with _serving(repo) as client:
        r1 = client.get("/api/git/pulse?sync=1&now=1735689600")
        assert r1.status_code == 200
        etag = r1.headers["etag"]

        # Warm 304 must walk the ref tree exactly ONCE (not both ref_state and owned_ref_state).
        walk_count = 0
        real_read_state = ref_state_module._read_state

        def counting_read_state(*args: Any, **kwargs: Any) -> str | None:
            nonlocal walk_count
            walk_count += 1
            return real_read_state(*args, **kwargs)

        with monkeypatch.context() as mp:
            mp.setattr(ref_state_module, "_read_state", counting_read_state)
            r2 = client.get("/api/git/pulse?sync=1&now=1735689600", headers={"If-None-Match": etag})
            assert r2.status_code == 304
            assert walk_count == 1

        # repo_info_for_refs GitError must return 500/504, never HTTP 200 not_a_repo.
        async def fail_cmd(*_args: Any, **_kwargs: Any) -> Any:
            raise GitCommandError(["rev-parse"], 128, f"fatal: broken {tmp_path}/secret")

        with monkeypatch.context() as mp:
            mp.setattr("metabrowser.git.routes.repo_info_for_refs", fail_cmd)
            r_err = client.get("/api/git/pulse?sync=1&now=1735689600")
            assert r_err.status_code == 500
            assert str(tmp_path) not in r_err.text

        async def fail_timeout(*_args: Any, **_kwargs: Any) -> Any:
            raise GitTimeoutError("rev-parse timed out")

        with monkeypatch.context() as mp:
            mp.setattr("metabrowser.git.routes.repo_info_for_refs", fail_timeout)
            r_to = client.get("/api/git/pulse?sync=1&now=1735689600")
            assert r_to.status_code == 504


def test_ephemeral_ready_bounded_and_cancel_pulse_location_cross_thread(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit(repo, "a.txt", "1\n", "c1", when="2024-12-10T10:00:00Z")

    # Part 1: _ephemeral_ready stays bounded at _MAX_READY_ENTRIES with LRU eviction.
    async def check_ephemeral_bound() -> None:
        location = GitLocation.filesystem(repo)
        context, _ = await git_repo.repo_info(location)
        assert context is not None
        state = await ref_state_module.ref_state(location)
        service = PulseIndexService()
        await service.get_pulse(
            location=location,
            context=context,
            scope=PulseScope.default,
            window=PulseWindow.all,
            include_churn=False,
            sync=True,
            now=1735689600,
            state=state,
            served_ref="main",
        )
        sample_index = service._ready[(location.identity, PulseScope.default)]
        limit = pulse_module._MAX_READY_ENTRIES
        for i in range(limit + 5):
            service._store_ephemeral_ready((f"loc-{i}", PulseScope.default), sample_index)
        assert len(service._ephemeral_ready) == limit
        assert ("loc-0", PulseScope.default) not in service._ephemeral_ready
        assert (f"loc-{limit + 4}", PulseScope.default) in service._ephemeral_ready
        await service.close_all()

    asyncio.run(check_ephemeral_bound())

    # Part 2: cancel_pulse_location cancels a task running on another thread's event loop safely.
    started = threading.Event()
    cancelled = threading.Event()
    errors: list[BaseException] = []
    location = GitLocation.filesystem(repo)

    async def hanging_walk(*_args: Any, **_kwargs: Any) -> Any:
        started.set()
        try:
            await asyncio.sleep(60.0)
        except asyncio.CancelledError:
            cancelled.set()
            raise

    monkeypatch.setattr(pulse_module, "_stream_log_walk", hanging_walk)

    def worker() -> None:
        async def run_loop() -> None:
            context, _ = await git_repo.repo_info(location)
            assert context is not None
            state = await ref_state_module.ref_state(location)
            async with lifespan_pulse_service():
                service = pulse_module.current_pulse_service()
                resp = await service.get_pulse(
                    location=location,
                    context=context,
                    scope=PulseScope.default,
                    window=PulseWindow.all,
                    include_churn=False,
                    sync=False,
                    now=1735689600,
                    state=state,
                    served_ref="main",
                )
                assert resp.progress.state is PulseProgressState.indexing
                await held_until(cancelled, 5.0)

        try:
            asyncio.run(run_loop())
        except BaseException as exc:
            errors.append(exc)

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    try:
        assert started.wait(timeout=5.0)
        cancel_pulse_location(location.identity)
        assert cancelled.wait(timeout=5.0)
    finally:
        thread.join(timeout=5.0)
    assert not errors


def test_local_folder_pulse_never_touches_application_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit(repo, "a.txt", "1\n", "c1", when="2024-12-10T10:00:00Z")
    _commit(repo, "b.txt", "2\n", "c2", when="2024-12-20T10:00:00Z")

    cache_dir = tmp_path / "untouched-cache"
    monkeypatch.setenv(METABROWSER_CACHE_DIR_ENV, str(cache_dir))

    for name in ("application_cache", "ensure_home", "validate_private_home"):
        monkeypatch.setattr(
            home_module,
            name,
            mock.Mock(side_effect=AssertionError(f"pulse called metabrowser.home.{name}")),
        )
    for name in ("ensure_private_directory", "open_private_file", "write_private_file_atomic"):
        real = getattr(home_module, name)

        def _guard(
            home: Path, *args: Any, _real: Any = real, _name: str = name, **kwargs: Any
        ) -> Any:
            if home == cache_dir or cache_dir in home.parents:
                raise AssertionError(f"pulse called metabrowser.home.{_name} on cache dir")
            return _real(home, *args, **kwargs)

        monkeypatch.setattr(home_module, name, _guard)

    with _serving(repo) as client:
        for query in (
            "sync=1&now=1735689600",
            "window=30d&include_churn=1&sync=1&now=1735689600",
            "scope=all&window=30d&include_churn=1&sync=1&now=1735689600",
        ):
            resp = client.get(f"/api/git/pulse?{query}")
            assert resp.status_code == 200
            GitPulseResponse.model_validate(resp.json())

        resp_commits = client.get("/api/git/pulse/commits?window=30d&sync=1&now=1735689600")
        assert resp_commits.status_code == 200
        GitPulseCommitsResponse.model_validate(resp_commits.json())

    assert not cache_dir.exists()


# ── Per-Commit --numstat Bars (/api/git/pulse/commits) ───────────────────────


def test_pulse_commits_non_repo_unborn_and_invalid_params(tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "note.txt").write_text("hi\n")
    with _serving(plain) as client:
        resp = client.get("/api/git/pulse/commits?sync=1")
        assert resp.status_code == 200
        assert resp.json() == {"is_repo": False, "reason": "not_a_repo"}

    unborn = _init_repo(tmp_path / "unborn")
    with _serving(unborn) as client:
        resp = client.get("/api/git/pulse/commits?window=30d&sync=1&now=1735689600")
        assert resp.status_code == 200
        body = GitPulseCommitsResponse.model_validate(resp.json())
        assert body.available is True
        assert body.reason is None
        assert body.total_commits == 0
        assert body.commits == ()

    repo = _init_repo(tmp_path / "repo")
    _commit(repo, "a.txt", "a\n", "init")
    with _serving(repo) as client:
        for query, param in (
            ("window=2w", "window"),
            ("scope=everything", "scope"),
            ("sync=maybe", "sync"),
            ("now=bad", "now"),
            ("now=-1", "now"),
        ):
            r = client.get(f"/api/git/pulse/commits?{query}")
            assert r.status_code == 400
            assert r.json()["code"] == "invalid_param"
            assert r.json()["param"] == param


def test_pulse_commits_stats_merges_binary_pr_extraction_and_zero_email_leak(
    tmp_path: Path,
) -> None:
    repo = _init_repo(tmp_path / "repo")
    secret_email = "private-author@secret.invalid"
    bot_email = "49699333+dependabot[bot]@users.noreply.github.com"

    # Root commit (parent_count=0, additions=3, files_changed=1)
    c1 = _commit(
        repo,
        "app.py",
        "a = 1\nb = 2\nc = 3\n",
        "Initial commit",
        author_name="Alice",
        author_email=secret_email,
        when="2024-12-05T10:00:00Z",
    )
    # Modification + binary file + squash PR suffix (#41)
    (repo / "app.py").write_text("a = 1\nb = 20\nc = 3\nd = 4\n", encoding="utf-8")
    (repo / "logo.bin").write_bytes(b"\x00\x01\x02\xff\x00binary")
    _git(repo, "add", "app.py", "logo.bin")
    _git(
        repo,
        "commit",
        "-qm",
        "Update app and add binary (#41)",
        author_name="Alice",
        author_email=secret_email,
        when="2024-12-10T12:00:00Z",
    )
    c2 = _git(repo, "rev-parse", "HEAD")

    # Side branch commit + 2-parent merge commit with GitHub merge subject
    _git(repo, "checkout", "-q", "-b", "feat", c1)
    c_feat = _commit(
        repo,
        "feat.py",
        "x = 1\ny = 2\n",
        "Implement feature",
        author_name="dependabot[bot]",
        author_email=bot_email,
        when="2024-12-12T08:00:00Z",
    )
    _git(repo, "checkout", "-q", "main")
    _git(
        repo,
        "merge",
        "--no-ff",
        "-qm",
        "Merge pull request #77 from octo/feat",
        "feat",
        author_name="Alice",
        author_email=secret_email,
        when="2024-12-15T14:00:00Z",
    )
    c_merge = _git(repo, "rev-parse", "HEAD")

    # Side-only branch (visible only in scope=all)
    _git(repo, "checkout", "-q", "-b", "unmerged", c1)
    c_side = _commit(
        repo,
        "side.txt",
        "side line\n",
        "Unmerged side work (#88)",
        author_name="Bob",
        author_email="bob@example.com",
        when="2024-12-20T09:00:00Z",
    )
    _git(repo, "checkout", "-q", "main")

    now = int(datetime(2025, 1, 1, tzinfo=UTC).timestamp())
    with _serving(repo) as client:
        resp = client.get(f"/api/git/pulse/commits?window=30d&sync=1&now={now}")
        assert resp.status_code == 200
        raw_text = resp.text
        assert secret_email not in raw_text
        assert bot_email not in raw_text
        assert "@" not in raw_text

        body = GitPulseCommitsResponse.model_validate(resp.json())
        assert body.available is True
        assert body.reason is None
        assert body.total_commits == 4
        assert [c.oid for c in body.commits] == [c1, c2, c_feat, c_merge]

        by_oid = {c.oid: c for c in body.commits}
        # Root commit
        assert by_oid[c1].parent_count == 0
        assert by_oid[c1].is_merge is False
        assert by_oid[c1].merge_parent_oid is None
        assert by_oid[c1].additions == 3
        assert by_oid[c1].deletions == 0
        assert by_oid[c1].files_changed == 1
        assert by_oid[c1].pr_number is None
        assert by_oid[c1].contributor_id == contributor_id_for("Alice", secret_email)

        # Binary + text edit + squash (#41)
        assert by_oid[c2].additions == 2
        assert by_oid[c2].deletions == 1
        assert by_oid[c2].files_changed == 2  # app.py + binary logo.bin (-\t-\tlogo.bin)
        assert by_oid[c2].pr_number == 41
        assert by_oid[c2].short_oid == c2[:7]

        # Bot feature commit
        assert by_oid[c_feat].is_bot is True
        assert by_oid[c_feat].additions == 2
        assert by_oid[c_feat].deletions == 0
        assert by_oid[c_feat].files_changed == 1

        # 2-parent merge commit: carries merge_parent_oid == c_feat and pull request 77, zero duplicate diffstat
        assert by_oid[c_merge].is_merge is True
        assert by_oid[c_merge].parent_count == 2
        assert by_oid[c_merge].merge_parent_oid == c_feat
        assert by_oid[c_merge].pr_number == 77
        assert by_oid[c_merge].additions == 0
        assert by_oid[c_merge].deletions == 0
        assert by_oid[c_merge].files_changed == 0

        # scope=all includes unmerged side commit (#88)
        resp_all = client.get(f"/api/git/pulse/commits?scope=all&window=30d&sync=1&now={now}")
        assert resp_all.status_code == 200
        body_all = GitPulseCommitsResponse.model_validate(resp_all.json())
        assert body_all.total_commits == 5
        assert body_all.commits[-1].oid == c_side
        assert body_all.commits[-1].pr_number == 88


def test_pulse_commits_over_cap_skips_numstat_subprocess(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_repo(tmp_path / "repo")
    for idx in range(5):
        _commit(
            repo,
            f"f{idx}.txt",
            f"line {idx}\n",
            f"commit {idx}",
            when=f"2024-12-{10 + idx:02d}T10:00:00Z",
        )

    service = PulseIndexService(commit_bars_max_commits=3)
    now = int(datetime(2025, 1, 1, tzinfo=UTC).timestamp())
    numstat_calls: list[list[str]] = []
    real_spawn = pulse_module.spawn_git_at

    async def spy_spawn(args: list[str], *a: Any, **kw: Any) -> Any:
        if "--numstat" in args:
            numstat_calls.append(list(args))
        return await real_spawn(args, *a, **kw)

    monkeypatch.setattr(pulse_module, "spawn_git_at", spy_spawn)

    async def run() -> None:
        location = GitLocation.filesystem(repo)
        context, _ = await git_repo.repo_info(location)
        assert context is not None
        state = await ref_state_module.ref_state(location)

        # 30d window has 5 commits > cap=3 -> degrades cleanly with ZERO --numstat spawn.
        over = await service.get_pulse_commits(
            location=location,
            context=context,
            scope=PulseScope.default,
            window=PulseWindow.d30,
            sync=True,
            now=now,
            state=state,
            served_ref="main",
        )
        assert over.available is False
        assert over.reason is PulseCommitBarsReason.over_cap
        assert over.total_commits == 5
        assert over.cap == 3
        assert over.commits == ()
        assert numstat_calls == []

        # Narrow 24h window with 2 commits <= cap=3 (on 5-commit repo > cap=3) uses 2-step
        # header collect + --no-walk=unsorted --numstat and returns exact bars!
        narrow_now = int(datetime(2024, 12, 15, 0, 0, tzinfo=UTC).timestamp())
        within = await service.get_pulse_commits(
            location=location,
            context=context,
            scope=PulseScope.default,
            window=PulseWindow.h24,
            sync=True,
            now=narrow_now,
            state=state,
            served_ref="main",
        )
        assert within.available is True
        assert within.reason is None
        assert within.total_commits == 1
        assert len(within.commits) == 1
        assert within.commits[0].subject == "commit 4"
        assert len(numstat_calls) == 1
        assert "--no-walk=unsorted" in numstat_calls[0]

        # Repeated call hits in-service LRU cache with zero additional --numstat spawns.
        again = await service.get_pulse_commits(
            location=location,
            context=context,
            scope=PulseScope.default,
            window=PulseWindow.h24,
            sync=True,
            now=narrow_now,
            state=state,
            served_ref="main",
        )
        assert again == within
        assert len(numstat_calls) == 1

    asyncio.run(run())


def test_pulse_commits_shallow_degrades_on_truncated_window_and_allows_inner_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    origin = _init_repo(tmp_path / "origin")
    _commit(origin, "a.txt", "1\n2\n", "oldest", when="2024-11-01T10:00:00Z")
    _commit(origin, "b.txt", "3\n4\n", "middle", when="2024-12-01T10:00:00Z")
    newest = _commit(origin, "c.txt", "5\n6\n7\n", "newest (#12)", when="2024-12-31T18:00:00Z")

    shallow_clone = tmp_path / "shallow"
    _git(tmp_path, "clone", "--quiet", "--depth=2", origin.as_uri(), str(shallow_clone))

    numstat_calls: list[list[str]] = []
    real_spawn = pulse_module.spawn_git_at

    async def spy_spawn(args: list[str], *a: Any, **kw: Any) -> Any:
        if "--numstat" in args:
            numstat_calls.append(list(args))
        return await real_spawn(args, *a, **kw)

    monkeypatch.setattr(pulse_module, "spawn_git_at", spy_spawn)

    now = int(datetime(2025, 1, 1, tzinfo=UTC).timestamp())
    with _serving(shallow_clone) as client:
        # 90d and all cross the shallow boundary (2024-12-01) -> available=False, reason=shallow, 0 numstat spawns!
        for win in ("90d", "all"):
            resp = client.get(f"/api/git/pulse/commits?window={win}&sync=1&now={now}")
            assert resp.status_code == 200
            body = GitPulseCommitsResponse.model_validate(resp.json())
            assert body.shallow is True
            assert body.available is False
            assert body.reason is PulseCommitBarsReason.shallow
            assert body.commits == ()
        assert numstat_calls == []

        # 24h window (2024-12-31..2025-01-01) is strictly newer than shallow boundary -> exact bars!
        r24 = client.get(f"/api/git/pulse/commits?window=24h&sync=1&now={now}")
        assert r24.status_code == 200
        b24 = GitPulseCommitsResponse.model_validate(r24.json())
        assert b24.shallow is True
        assert b24.available is True
        assert b24.total_commits == 1
        assert b24.commits[0].oid == newest
        assert b24.commits[0].additions == 3
        assert b24.commits[0].pr_number == 12


def test_pulse_commits_etag_304_invalidation_and_transient_failure_not_memoized(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit(repo, "a.txt", "line1\n", "first", when="2024-12-10T10:00:00Z")
    now = int(datetime(2025, 1, 1, tzinfo=UTC).timestamp())

    with _serving(repo) as client:
        r1 = client.get(f"/api/git/pulse/commits?window=30d&sync=1&now={now}")
        assert r1.status_code == 200
        etag1 = r1.headers["etag"]
        assert GitPulseCommitsResponse.model_validate(r1.json()).total_commits == 1

        # Conditional 304 on repeat
        r2 = client.get(
            f"/api/git/pulse/commits?window=30d&sync=1&now={now}",
            headers={"If-None-Match": etag1},
        )
        assert r2.status_code == 304

        # New commit moves ref_state -> ETag invalidates and returns 2 commits
        _commit(repo, "b.txt", "line2\n", "second", when="2024-12-20T10:00:00Z")
        r3 = client.get(
            f"/api/git/pulse/commits?window=30d&sync=1&now={now}",
            headers={"If-None-Match": etag1},
        )
        assert r3.status_code == 200
        assert r3.headers["etag"] != etag1
        assert GitPulseCommitsResponse.model_validate(r3.json()).total_commits == 2

        # Transient timeout must NOT be cached in route_memo
        _forget_everything()

        async def boom_timeout(*_args: Any, **_kwargs: Any) -> Any:
            raise GitTimeoutError("timed out")

        with monkeypatch.context() as mp:
            mp.setattr(pulse_module, "_stream_git_nul_tokens", boom_timeout)
            r_to = client.get(f"/api/git/pulse/commits?window=30d&sync=1&now={now}")
            assert r_to.status_code == 200
            assert "etag" not in {k.lower() for k in r_to.headers}
            b_to = GitPulseCommitsResponse.model_validate(r_to.json())
            assert b_to.available is False
            assert b_to.reason is PulseCommitBarsReason.too_costly

        # Next request succeeds and gets memoized with an ETag
        r_ok = client.get(f"/api/git/pulse/commits?window=30d&sync=1&now={now}")
        assert r_ok.status_code == 200
        assert "etag" in {k.lower() for k in r_ok.headers}
        assert GitPulseCommitsResponse.model_validate(r_ok.json()).available is True


def test_pulse_commits_async_indexing_returns_indexing_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit(repo, "a.txt", "1\n", "init", when="2024-12-10T10:00:00Z")
    release = threading.Event()
    entered = threading.Event()
    real_walk = pulse_module._stream_log_walk

    async def gated_walk(*args: Any, **kwargs: Any) -> Any:
        entered.set()
        await held_until(release, 5.0)
        return await real_walk(*args, **kwargs)

    monkeypatch.setattr(pulse_module, "_stream_log_walk", gated_walk)
    with _serving(repo) as client:
        r = client.get("/api/git/pulse/commits?window=30d&sync=0&now=1735689600")
        assert r.status_code == 200
        assert "etag" not in {k.lower() for k in r.headers}
        body = GitPulseCommitsResponse.model_validate(r.json())
        assert body.progress.state is PulseProgressState.indexing
        assert body.available is False
        assert body.reason is PulseCommitBarsReason.indexing
        assert body.commits == ()
        release.set()


def test_compute_default_index_overlaps_log_walk_and_rev_list_count(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit(repo, "a.txt", "1\n", "c1", when="2024-12-10T10:00:00Z")
    _commit(repo, "b.txt", "2\n", "c2", when="2024-12-15T10:00:00Z")
    _git(repo, "checkout", "-qb", "feature")
    _commit(repo, "f.txt", "3\n", "c-feat", when="2024-12-16T10:00:00Z")
    _git(repo, "checkout", "-q", "main")

    async def scenario() -> None:
        location = GitLocation.filesystem(repo)
        context, _info = await git_repo.repo_info(location)
        assert context is not None
        state = await ref_state_module.ref_state(location)

        real_walk = pulse_module._stream_log_walk
        real_count = pulse_module._rev_list_count
        in_flight = 0
        peak_in_flight = 0
        both_entered = asyncio.Event()

        async def barrier_walk(*args: Any, **kwargs: Any) -> Any:
            nonlocal in_flight, peak_in_flight
            in_flight += 1
            peak_in_flight = max(peak_in_flight, in_flight)
            if in_flight >= 2:
                both_entered.set()
            try:
                await asyncio.wait_for(both_entered.wait(), timeout=5.0)
                return await real_walk(*args, **kwargs)
            finally:
                in_flight -= 1

        async def barrier_count(*args: Any, **kwargs: Any) -> Any:
            nonlocal in_flight, peak_in_flight
            in_flight += 1
            peak_in_flight = max(peak_in_flight, in_flight)
            if in_flight >= 2:
                both_entered.set()
            try:
                await asyncio.wait_for(both_entered.wait(), timeout=5.0)
                return await real_count(*args, **kwargs)
            finally:
                in_flight -= 1

        monkeypatch.setattr(pulse_module, "_stream_log_walk", barrier_walk)
        monkeypatch.setattr(pulse_module, "_rev_list_count", barrier_count)

        service = PulseIndexService()
        try:
            resp = await service.get_pulse(
                location=location,
                context=context,
                scope=PulseScope.default,
                window=PulseWindow.all,
                include_churn=False,
                sync=True,
                now=1735689600,
                state=state,
                served_ref="main",
            )
            assert peak_in_flight == 2
            assert resp.progress.state is PulseProgressState.ready
            assert resp.totals.commits_default == 2
            assert resp.totals.commits_all == 3
        finally:
            await service.close_all()

    asyncio.run(scenario())


def test_prepare_initial_pulse_warms_root_checkout_and_skips_plain_folders_and_subfolders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.git.routes import prepare_initial_pulse

    # 1. Root Git checkout: pre-warms Pulse index, 30d churn, source/refs, and #1 contributor.
    repo = _init_repo(tmp_path / "repo")
    _commit(repo, "src/app.py", "print(1)\n", "first", when="2024-12-20T10:00:00Z")
    _commit(repo, "src/app.py", "print(2)\n", "second", when="2024-12-28T10:00:00Z")
    _git(repo, "tag", "v1.0.0")
    sub = repo / "src"
    assert sub.is_dir()

    fixed_now = 1735689610.0  # 2025-01-01T00:00:10Z -> ceiling 2025-01-01T00:01:00Z
    monkeypatch.setattr("metabrowser.git.routes.time.time", lambda: fixed_now)

    with _serving(repo) as client:
        assert client.portal is not None
        client.portal.call(prepare_initial_pulse, app)
        service = client.portal.call(pulse_module.current_pulse_service)
        location = GitLocation.filesystem(repo)
        assert (location.identity, PulseScope.default) in service._ready
        assert len(service._churn_cache) == 1

        # All warmed routes answer straight from GIT_ANSWERS with zero Git subprocess spawns!
        async def forbid_git(*_args: Any, **_kwargs: Any) -> Any:
            raise AssertionError("warmed route unexpectedly invoked Git")

        monkeypatch.setattr(git_process, "run_git_at", forbid_git)
        monkeypatch.setattr(pulse_module, "run_git_at", forbid_git)
        monkeypatch.setattr(pulse_module, "spawn_git_at", forbid_git)

        r_all = client.get("/api/git/pulse?window=all&sync=1")
        assert r_all.status_code == 200
        assert r_all.json()["totals"]["commits_default"] == 2
        top_id = r_all.json()["top_contributors"][0]["id"]

        r_30d = client.get("/api/git/pulse?window=30d&include_churn=1&sync=1")
        assert r_30d.status_code == 200
        assert r_30d.json()["churn"]["state"] == "ready"

        r_branches = client.get("/api/source/refs?kind=branch")
        assert r_branches.status_code == 200
        assert any(row["name"] == "main" for row in r_branches.json()["refs"])

        r_tags = client.get("/api/source/refs?kind=tag")
        assert r_tags.status_code == 200
        assert any(row["name"] == "v1.0.0" for row in r_tags.json()["refs"])

        r_contrib = client.get(f"/api/git/contributor?id={top_id}")
        assert r_contrib.status_code == 200
        assert r_contrib.json()["contributor"]["id"] == top_id

    # 2. Plain folder and subdirectory of a Git checkout: complete no-op with 0 Git spawns!
    plain = tmp_path / "plain"
    plain.mkdir()

    def _make_git_guard(target_dir: Path, spawned: list[object]) -> Any:
        async def record_git(*args: Any, **kwargs: Any) -> Any:
            spawned.append((args, kwargs))
            raise AssertionError(f"prepare_initial_pulse must not invoke Git on {target_dir}")

        return record_git

    for target_dir in (plain, sub):
        _forget_everything()
        spawned: list[object] = []
        record_git = _make_git_guard(target_dir, spawned)

        with monkeypatch.context() as mp:
            mp.setattr(git_process, "run_git_at", record_git)
            mp.setattr(pulse_module, "run_git_at", record_git)
            mp.setattr(pulse_module, "spawn_git_at", record_git)
            with _serving(target_dir) as target_client:
                assert target_client.portal is not None
                target_client.portal.call(prepare_initial_pulse, app)
                assert spawned == []
                assert len(GIT_ANSWERS) == 0
                assert target_client.portal.call(pulse_module.current_pulse_service)._ready == {}


def test_delta_walk_cancellation_at_commits_all_cancels_and_reaps_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A6: Cancelling _compute_default_index while awaiting delta_commits_all_task cancels it."""
    import contextlib

    repo = _init_repo(tmp_path / "repo")
    _commit(repo, "a.txt", "1\n", "c1", when="2024-12-10T10:00:00Z")
    _commit(repo, "b.txt", "2\n", "c2", when="2024-12-15T10:00:00Z")

    async def scenario() -> None:
        location = GitLocation.filesystem(repo)
        service = PulseIndexService()
        try:
            ctx1, _ = await git_repo.repo_info(location)
            assert ctx1 is not None
            state1 = await ref_state_module.ref_state(location)
            await service.get_pulse(
                location=location,
                context=ctx1,
                scope=PulseScope.default,
                window=PulseWindow.all,
                include_churn=False,
                sync=True,
                now=1735689600,
                state=state1,
                served_ref="main",
            )

            # Advance HEAD by one fast-forward commit so the next build enters the delta walk.
            _commit(repo, "c.txt", "3\n", "c3", when="2024-12-16T10:00:00Z")
            state2 = await ref_state_module.ref_state(location)
            ctx2, _ = await git_repo.repo_info_for_refs(location, state2)
            assert ctx2 is not None
            assert ctx2.head["revision"] != ctx1.head["revision"]

            walk_finished = asyncio.Event()
            count_started = asyncio.Event()
            count_cancelled = False
            real_walk = pulse_module._stream_log_walk

            async def tracking_walk(*args: Any, **kwargs: Any) -> Any:
                res = await real_walk(*args, **kwargs)
                walk_finished.set()
                return res

            async def hanging_commits_all(*_args: Any, **_kwargs: Any) -> Any:
                nonlocal count_cancelled
                count_started.set()
                try:
                    await asyncio.sleep(60)
                except asyncio.CancelledError:
                    count_cancelled = True
                    raise
                raise AssertionError("unreachable")

            monkeypatch.setattr(pulse_module, "_stream_log_walk", tracking_walk)
            monkeypatch.setattr(service, "_resolve_commits_all_concurrent", hanging_commits_all)

            build_task = asyncio.create_task(
                service.get_pulse(
                    location=location,
                    context=ctx2,
                    scope=PulseScope.default,
                    window=PulseWindow.all,
                    include_churn=False,
                    sync=True,
                    now=1735689600,
                    state=state2,
                    served_ref="main",
                )
            )
            await asyncio.wait_for(walk_finished.wait(), timeout=5.0)
            await asyncio.wait_for(count_started.wait(), timeout=5.0)
            # Yield once so the delta walk reaches `await delta_commits_all_task`.
            await asyncio.sleep(0)
            await service.close_all()
            with contextlib.suppress(BaseException):
                await build_task
            assert count_cancelled is True
        finally:
            await service.close_all()

    asyncio.run(scenario())
