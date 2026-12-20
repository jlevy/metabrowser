"""Unit and route tests for ``src/metabrowser/git/pulse.py`` and ``GET /api/git/pulse``."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import subprocess
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest import mock

import pytest
from pydantic import ValidationError
from starlette.testclient import TestClient

from metabrowser import paths_safe
from metabrowser.git import process as git_process
from metabrowser.git import pulse as pulse_module
from metabrowser.git import ref_state as ref_state_module
from metabrowser.git import repo as git_repo
from metabrowser.git.history import clear_kept_scopes
from metabrowser.git.process import (
    GitCommandError,
    GitLocation,
    GitTimeoutError,
    repository_store_target,
)
from metabrowser.git.pulse import (
    GitPulseResponse,
    PulseChurn,
    PulseChurnReason,
    PulseChurnState,
    PulseIndex,
    PulseIndexService,
    PulseProgress,
    PulseProgressState,
    PulseScope,
    PulseTotals,
    PulseWindow,
    clear_pulse_cache,
    contributor_id_for,
    is_bot_author,
    lifespan_pulse_service,
)
from metabrowser.git.ref_state import clear_ref_state_cache
from metabrowser.git.route_memo import GIT_ANSWERS
from metabrowser.git.tree_source import git_revision_subject
from metabrowser.server import app
from metabrowser.source import attach_subject, reset_source_session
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
) -> str:
    env = {name: value for name, value in os.environ.items() if name not in _PINNING}
    env.update(
        {
            "GIT_AUTHOR_NAME": author_name,
            "GIT_AUTHOR_EMAIL": author_email,
            "GIT_COMMITTER_NAME": author_name,
            "GIT_COMMITTER_EMAIL": author_email,
            "GIT_AUTHOR_DATE": when,
            "GIT_COMMITTER_DATE": when,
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
        mp.setattr(pulse_module, "read_boundary", lambda _p: None)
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

    async def no_ref_state(_location: GitLocation) -> str | None:
        return None

    monkeypatch.setattr("metabrowser.git.routes.ref_state", no_ref_state)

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
            assert len(body.cadence.buckets) == count
            assert sum(b.commits for b in body.cadence.buckets) == expected_commits
            assert body.totals.commits_window == expected_commits
            assert body.by_weekday is not None
            assert sum(body.by_weekday) == expected_commits

        r_all = client.get(f"/api/git/pulse?window=all&sync=1&now={now}")
        assert r_all.status_code == 200
        p_all = GitPulseResponse.model_validate(r_all.json())
        assert p_all.cadence.unit.value == "month"
        assert 1 <= len(p_all.cadence.buckets) <= 52
        assert sum(b.commits for b in p_all.cadence.buckets) == 3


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
