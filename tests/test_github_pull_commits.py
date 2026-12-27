"""Unit and integration tests for dual-source PR commits and single-commit PR diffs.

They also hold the Commits tab's deadline above what the server's own waits can take,
since the two are written in two languages and nothing else compares them.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import stat
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from metabrowser.builtin_plugins.github import pull_commits
from metabrowser.builtin_plugins.github.gh_lists import utc_stamp
from metabrowser.builtin_plugins.github.provider_seed import SEED_READ_WAIT_S
from metabrowser.builtin_plugins.github.pull_commits import (
    CommitTrailer,
    commit_first_parent_in_pull_comparison,
    commit_in_pull_comparison,
    read_local_pull_commits,
    read_pull_commits,
    split_commit_message,
    write_commits_refresh,
)
from metabrowser.builtin_plugins.github.pull_record import (
    PullRecord,
    PullRefreshStamp,
    read_pull_record,
)
from metabrowser.cache.local_sqlite import BUSY_TIMEOUT_MS
from metabrowser.cache.paths import source_pulls_directory
from metabrowser.git.process import GitError
from tests.github_pull_fixture import (
    CANONICAL,
    Origin,
    build_origin,
    install_fake_gh,
    ok,
    scenario,
)
from tests.golden_harness import origin_identity, run_metab
from tests.required_tools import needs_git
from tests.test_cache_acquire import _allow_installed_git  # pyright: ignore[reportPrivateUsage]

pytestmark = [
    needs_git,
    pytest.mark.skipif(os.name != "posix", reason="owner-only cache is POSIX-only"),
]


def _setup_online(
    monkeypatch: pytest.MonkeyPatch, root: Path, origin: Origin, answers: dict[str, Any]
) -> None:
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(root / "home"))
    monkeypatch.setenv("METABROWSER_CONFIG_DIR", str(root / "config"))
    local = f"file://{origin.path.resolve()}"
    monkeypatch.setattr(
        "metabrowser.cache.acquire.remote_url_for",
        lambda source: local if source.normalized == CANONICAL else source.normalized,  # pyright: ignore[reportUnknownLambdaType]
    )
    _allow_installed_git(monkeypatch)
    for key, value in install_fake_gh(root, answers).items():
        monkeypatch.setenv(key, value)


def test_split_commit_message_extracts_subject_body_and_trailers() -> None:
    msg = (
        "feat(github): add pull commits tab\n\n"
        "First paragraph explains the design.\n\n"
        "Second paragraph covers edge cases.\n\n"
        "Signed-off-by: Ada Lovelace <ada@example.test>\n"
        "Co-authored-by: Grace Hopper <grace@example.test>\n"
    )
    subject, body, truncated, trailers = split_commit_message(msg)
    assert subject == "feat(github): add pull commits tab"
    assert body == "First paragraph explains the design.\n\nSecond paragraph covers edge cases."
    assert truncated is False
    assert trailers == (
        CommitTrailer(key="Signed-off-by", value="Ada Lovelace <ada@example.test>"),
        CommitTrailer(key="Co-authored-by", value="Grace Hopper <grace@example.test>"),
    )


def test_split_commit_message_keeps_non_trailer_paragraph_as_body() -> None:
    subject, body, truncated, trailers = split_commit_message(
        "fix: handle empty body\n\nNote: this is prose\nNot a trailer line."
    )
    assert subject == "fix: handle empty body"
    assert body == "Note: this is prose\nNot a trailer line."
    assert truncated is False
    assert trailers == ()


def test_local_pull_commits_admission_and_routes_end_to_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    origin = build_origin(tmp_path / "origin")
    answers = scenario(origin)
    _setup_online(monkeypatch, tmp_path, origin, answers)

    # Acquire mirror and fetch pull request 7 so comparison.base..comparison.head are local.
    fetched = run_metab(["fetch", f"{CANONICAL}/pull/7"])
    assert fetched.exit_code == 0, fetched.stderr
    slug = origin_identity(CANONICAL).slug
    home = tmp_path / "home"
    record = read_pull_record(home, slug, 7)
    assert isinstance(record, PullRecord) and record.comparison is not None
    base_sha = record.comparison.base
    head_sha = record.comparison.head

    # Offline GET pull-commits computes directly from the local store with zero writes.
    commits_env = run_metab(
        ["api", "/api/plugin/github/pull-commits?number=7", "-C", CANONICAL]
    ).payload()
    assert commits_env["state"] == "current"
    assert commits_env["commit_source"] == "local"
    assert commits_env["comparison_available"] is True
    assert commits_env["total"] >= 1
    shas = [c["sha"] for c in commits_env["commits"]]
    assert head_sha in shas
    assert base_sha not in shas
    assert all(c["href"] == f"/pull/7/commits/{c['sha']}" for c in commits_env["commits"])
    assert all(
        c["additions"] is not None and c["deletions"] is not None for c in commits_env["commits"]
    )

    # Verify admission helper directly: head_sha admitted, base_sha refused.
    git_dir = next((home / "repos").glob("*/repository.git"))
    assert asyncio.run(
        commit_in_pull_comparison(git_dir, base=base_sha, head=head_sha, revision=head_sha)
    )
    assert not asyncio.run(
        commit_in_pull_comparison(git_dir, base=base_sha, head=head_sha, revision=base_sha)
    )
    local_list = asyncio.run(
        read_local_pull_commits(
            git_dir,
            source=CANONICAL,
            number=7,
            base=base_sha,
            head=head_sha,
            base_ref="topic",
            reader=None,
            fetched_at="2026-09-17T12:00:00Z",
        )
    )
    assert local_list is not None and len(local_list.commits) == len(shas)
    head_parent = local_list.commits[-1].parents[0]
    assert asyncio.run(
        commit_first_parent_in_pull_comparison(
            git_dir, base=base_sha, head=head_sha, left=head_parent, right=head_sha
        )
    )

    # POST pull-commits-refresh persists the local list to Model 3 ProviderBlobStore.
    req = tmp_path / "req.json"
    req.write_text(json.dumps({"number": 7}) + "\n", encoding="utf-8")
    ref = run_metab(
        ["api", "/api/plugin/github/pull-commits-refresh", "-C", CANONICAL, "--data", str(req)]
    )
    assert ref.exit_code == 0, ref.stderr
    stored = read_pull_commits(home, slug, 7)
    assert isinstance(stored, pull_commits.PullCommitList)
    assert stored.commit_source == "local" and len(stored.commits) == len(shas)

    # GET pull-commit-comparison admits head_sha and refuses base_sha (out of PR).
    comp = run_metab(
        [
            "api",
            f"/api/plugin/github/pull-commit-comparison?number=7&revision={head_sha}",
            "-C",
            CANONICAL,
        ]
    ).payload()
    assert comp["manifest"]["files"]
    out_of_pr = run_metab(
        [
            "api",
            f"/api/plugin/github/pull-commit-comparison?number=7&revision={base_sha}",
            "-C",
            CANONICAL,
        ]
    )
    assert out_of_pr.exit_code != 0
    assert out_of_pr.payload()["code"] == "commit_not_in_pull"

    # CLI show supports /pull/7/commits and /pull/7/commits/<sha>.
    show_tab = run_metab(["show", "/pull/7/commits", "-C", CANONICAL])
    assert show_tab.exit_code == 0, show_tab.stderr
    assert "tab=commits" in show_tab.stdout and "commits_state=current" in show_tab.stdout
    show_one = run_metab(["show", f"/pull/7/commits/{head_sha}", "-C", CANONICAL])
    assert show_one.exit_code == 0, show_one.stderr
    assert f"commit={head_sha}" in show_one.stdout

    # Counterpart maps /pull/7/commits and /pull/7/commits/<sha> to GitHub.
    cp_tab = run_metab(["api", "/api/counterpart?page=/pull/7/commits", "-C", CANONICAL]).payload()
    assert cp_tab["counterpart"]["url"] == f"{CANONICAL}/pull/7/commits"
    cp_one = run_metab(
        ["api", f"/api/counterpart?page=/pull/7/commits/{head_sha}", "-C", CANONICAL]
    ).payload()
    assert cp_one["counterpart"]["url"] == f"{CANONICAL}/pull/7/commits/{head_sha}"

    # Read-only cache directory (chmod 500) still serves GET pull-commits cleanly.
    pulls_dir = home / source_pulls_directory(slug)
    orig_mode = pulls_dir.stat().st_mode
    try:
        os.chmod(pulls_dir, stat.S_IRUSR | stat.S_IXUSR)
        ro_env = run_metab(
            ["api", "/api/plugin/github/pull-commits?number=7", "-C", CANONICAL]
        ).payload()
        assert ro_env["state"] == "current" and ro_env["total"] == len(shas)
    finally:
        os.chmod(pulls_dir, orig_mode)


def test_rest_fallback_refreshes_commits_when_no_local_comparison(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    origin = build_origin(tmp_path / "origin")
    answers = scenario(origin)
    sha_a = "a" * 40
    sha_b = "b" * 40
    commits_path = "repos/octo/demo/pulls/42/commits?per_page=100&page=1"
    answers["api"][commits_path] = ok(
        commits_path,
        [
            {
                "sha": sha_a,
                "html_url": f"{CANONICAL}/pull/42/commits/{sha_a}",
                "commit": {
                    "message": "feat: first rest commit\n\nBody text\n\nSigned-off-by: Dev <d@e.test>",
                    "author": {"name": "Dev", "date": "2026-09-16T10:00:00Z"},
                    "committer": {"name": "Dev", "date": "2026-09-16T10:00:00Z"},
                    "verification": {"verified": True},
                },
                "author": {
                    "login": "octocat",
                    "type": "User",
                    "avatar_url": "https://avatars.githubusercontent.com/u/1?v=4",
                },
                "committer": {"login": "octocat", "type": "User"},
                "parents": [],
            },
            {
                "sha": sha_b,
                "html_url": f"{CANONICAL}/pull/42/commits/{sha_b}",
                "commit": {
                    "message": "fix: second rest commit",
                    "author": {"name": "Bot", "date": "2026-09-16T11:00:00Z"},
                    "committer": {"name": "Bot", "date": "2026-09-16T11:00:00Z"},
                    "verification": {"verified": False},
                },
                "author": {"login": "ci-bot[bot]", "type": "Bot"},
                "committer": {"login": "ci-bot[bot]", "type": "Bot"},
                "parents": [{"sha": sha_a}],
            },
        ],
    )
    _setup_online(monkeypatch, tmp_path, origin, answers)

    # Fetch repository only (no local comparison for pull request 42).
    assert run_metab(["fetch", CANONICAL]).exit_code == 0

    absent = run_metab(
        ["api", "/api/plugin/github/pull-commits?number=42", "-C", CANONICAL]
    ).payload()
    assert absent["state"] == "absent" and absent["reason"] == "not_cached"

    req = tmp_path / "req.json"
    req.write_text(json.dumps({"number": 42, "retry": True}) + "\n", encoding="utf-8")
    ref = run_metab(
        ["api", "/api/plugin/github/pull-commits-refresh", "-C", CANONICAL, "--data", str(req)]
    )
    assert ref.exit_code == 0, ref.stderr

    after = run_metab(
        ["api", "/api/plugin/github/pull-commits?number=42", "-C", CANONICAL]
    ).payload()
    assert after["state"] == "current" and after["commit_source"] == "github"
    assert after["total"] == 2
    first, second = after["commits"]
    assert first["sha"] == sha_a and first["short_sha"] == "aaaaaaa"
    assert first["author_login"] == "octocat"
    assert first["author_avatar_url"] == "https://avatars.githubusercontent.com/u/1?s=40"
    assert first["verified"] is True
    assert first["trailers"] == [{"key": "Signed-off-by", "value": "Dev <d@e.test>"}]
    assert second["author_is_bot"] is True and second["parents"] == [sha_a]


def test_local_commits_nul_framing_merge_stats_root_and_cap_preserves_head(
    tmp_path: Path,
) -> None:
    """NUL framing resists RS/US injection, merge commits report first-parent numstats,
    root commits admit against the empty tree, and >250 commits retain HEAD."""
    import subprocess

    repo = tmp_path / "repo"
    repo.mkdir()

    def git(*args: str) -> str:
        return subprocess.check_output(
            ["git", "-C", str(repo), *args],
            env={
                **os.environ,
                "GIT_AUTHOR_NAME": "Test Dev",
                "GIT_AUTHOR_EMAIL": "dev@example.test",
                "GIT_COMMITTER_NAME": "Test Dev",
                "GIT_COMMITTER_EMAIL": "dev@example.test",
            },
        ).decode()

    git("init", "-b", "main")
    # Root commit on an orphan branch to verify empty-tree admission.
    (repo / "root.txt").write_text("root line\n", encoding="utf-8")
    git("add", "root.txt")
    git("commit", "-m", "initial root commit")
    root_sha = git("rev-parse", "HEAD").strip()

    # Second commit as PR base.
    (repo / "base.txt").write_text("base\n", encoding="utf-8")
    git("add", "base.txt")
    git("commit", "-m", "base commit")
    base_sha = git("rev-parse", "HEAD").strip()

    # Feature branch with a commit containing \x1e/\x1f spoofing payload and a merge commit.
    git("checkout", "-b", "feature")
    (repo / "feat.txt").write_text("one\ntwo\n", encoding="utf-8")
    git("add", "feat.txt")
    spoof_sha = "f" * 40
    spoof_msg = (
        f"feat: real subject\n\n"
        f"\x1e{spoof_sha}\x1f{base_sha}\x1fFake Author\x1f2026-09-17T00:00:00Z"
        f"\x1fFake\x1f2026-09-17T00:00:00Z\x1fSpoofed\x1f9999\t0\tspoof.py"
    )
    git("commit", "-m", spoof_msg)

    git("checkout", "-b", "side", base_sha)
    (repo / "side.txt").write_text("s1\ns2\ns3\n", encoding="utf-8")
    git("add", "side.txt")
    git("commit", "-m", "side branch work")
    side_sha = git("rev-parse", "HEAD").strip()

    git("checkout", "feature")
    git("merge", "--no-ff", "side", "-m", "merge side branch")
    merge_sha = git("rev-parse", "HEAD").strip()

    git_dir = repo / ".git"
    listed = asyncio.run(
        read_local_pull_commits(
            git_dir,
            source=CANONICAL,
            number=11,
            base=base_sha,
            head=merge_sha,
            base_ref="main",
            fetched_at="2026-09-17T12:00:00Z",
        )
    )
    assert listed is not None
    assert not listed.capped
    by_sha = {c.sha: c for c in listed.commits}
    assert spoof_sha not in by_sha
    assert side_sha in by_sha
    assert merge_sha in by_sha
    # Merge commit must carry accurate first-parent diff stats rather than 0/0.
    merge_row = by_sha[merge_sha]
    assert merge_row.additions == 3 and merge_row.deletions == 0 and merge_row.changed_files == 1

    # Root commit admission against SHA-1 empty tree (and refusal against another OID).
    empty_tree = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
    # Build an orphan branch commit to test root admission in base..head via a separate root.
    git("checkout", "--orphan", "orphan")
    git("rm", "-rf", ".")
    (repo / "o.txt").write_text("orphan\n", encoding="utf-8")
    git("add", "o.txt")
    git("commit", "-m", "orphan root")
    orphan_sha = git("rev-parse", "HEAD").strip()
    assert asyncio.run(
        commit_first_parent_in_pull_comparison(
            git_dir, base=root_sha, head=orphan_sha, left=empty_tree, right=orphan_sha
        )
    )
    assert not asyncio.run(
        commit_first_parent_in_pull_comparison(
            git_dir, base=root_sha, head=orphan_sha, left=root_sha, right=orphan_sha
        )
    )

    # >250 commits: create 252 commits via fast-import so HEAD is always preserved when capped.
    fast_stream = []
    parent_mark = base_sha
    for idx in range(1, 253):
        fast_stream.append(
            f"commit refs/heads/long-pr\n"
            f"mark :{idx}\n"
            f"committer Test Dev <dev@example.test> {1700000000 + idx} +0000\n"
            f"data {len(f'commit {idx}')}\n"
            f"commit {idx}\n"
            f"from {parent_mark}\n"
            f"M 100644 inline counter.txt\n"
            f"data {len(str(idx))}\n"
            f"{idx}\n"
        )
        parent_mark = f":{idx}"
    subprocess.run(
        ["git", "-C", str(repo), "fast-import", "--quiet"],
        input="".join(fast_stream).encode("utf-8"),
        check=True,
    )
    long_head = git("rev-parse", "refs/heads/long-pr").strip()
    capped_list = asyncio.run(
        read_local_pull_commits(
            git_dir,
            source=CANONICAL,
            number=12,
            base=base_sha,
            head=long_head,
            base_ref="main",
            fetched_at="2026-09-17T12:00:00Z",
        )
    )
    assert capped_list is not None
    assert capped_list.capped is True
    assert len(capped_list.commits) == 250
    assert capped_list.commits[-1].sha == long_head
    assert capped_list.commits[-1].subject == "commit 252"
    assert capped_list.commits[0].subject == "commit 3"


def test_rest_refresh_handles_gh_errors_rate_limit_holds_and_cooldown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """GhError rate limits record reset_at and block retry; 5xx backs off via refresh_is_due."""
    import contextlib
    from collections.abc import AsyncGenerator
    from datetime import UTC, datetime, timedelta

    from metabrowser.builtin_plugins.github import gh, pull_commits_refresh
    from metabrowser.builtin_plugins.github.pull_commits import read_commits_refresh
    from metabrowser.builtin_plugins.github.pull_commits_route import (
        CommitsRefreshRequest,
        PullCommitsView,
        commits_refresh_wanted,
    )
    from metabrowser.builtin_plugins.github.pull_list import ListedRepository
    from tests.cache_home_fixture import (  # pyright: ignore[reportPrivateUsage]
        FixtureSource,
        _stage_and_publish_source,
        build_empty_home,
    )

    home = tmp_path / "home"
    build_empty_home(home)
    source_fixture = FixtureSource("https", CANONICAL)
    _stage_and_publish_source(home, source_fixture, opened=False)
    repo = ListedRepository(home=home, slug=source_fixture.slug, owner="octo", repo="demo")

    @contextlib.asynccontextmanager
    async def noop_slot() -> AsyncGenerator[None]:
        yield

    async def fake_claim(r: ListedRepository) -> ListedRepository:
        return r

    async def fake_account() -> str:
        return "octo-reader"

    reset_future = (datetime.now(UTC) + timedelta(minutes=15)).strftime("%Y-%m-%dT%H:%M:%SZ")

    async def raise_rate_limit(_path: str, *, etag: str | None = None) -> gh.GhResponse:
        raise gh.GhError("rate limited", state="rate_limited", reset_at=reset_future)

    monkeypatch.setattr(pull_commits_refresh, "claim_source", fake_claim)
    monkeypatch.setattr(pull_commits_refresh, "active_account", fake_account)
    monkeypatch.setattr(gh, "gh_api", raise_rate_limit)

    stamp = asyncio.run(
        pull_commits_refresh.refresh_pull_commits(
            repo, 55, git_dir=None, comparison=None, known_head=None, retry=False, slot=noop_slot
        )
    )
    assert stamp.outcome == "rate_limited"
    assert stamp.reset_at == reset_future
    persisted = read_commits_refresh(home, repo.slug, 55)
    assert persisted is not None and persisted.outcome == "rate_limited"
    assert persisted.reset_at == reset_future

    view = PullCommitsView(
        number=55, repository=repo, coordinator=None, refreshing=False, git_dir=None
    )
    # Active rate-limit hold refuses both automatic refreshes and explicit retries.
    wanted_auto, _, _ = commits_refresh_wanted(view, CommitsRefreshRequest(number=55, retry=False))
    wanted_retry, _, _ = commits_refresh_wanted(view, CommitsRefreshRequest(number=55, retry=True))
    assert wanted_auto is False
    assert wanted_retry is False

    # Shared rate-hold.json was also persisted across sibling GitHub surfaces; remove it
    # before exercising the independent HTTP 503 failure case on pull request 56.
    from metabrowser.builtin_plugins.github import gh_budget
    from metabrowser.cache.paths import source_pulls_directory

    assert gh_budget.read_persisted_rate_hold(home, repo.slug, now=datetime.now(UTC)) is not None
    (home / source_pulls_directory(repo.slug) / gh_budget.RATE_HOLD_FILENAME).unlink()

    # Server 503 error records github_unavailable and backs off automatic refreshes even when absent.
    async def raise_503(_path: str, *, etag: str | None = None) -> gh.GhResponse:
        raise gh.GhServerError(503)

    monkeypatch.setattr(gh, "gh_api", raise_503)
    stamp_503 = asyncio.run(
        pull_commits_refresh.refresh_pull_commits(
            repo, 56, git_dir=None, comparison=None, known_head=None, retry=False, slot=noop_slot
        )
    )
    assert stamp_503.outcome == "github_unavailable"
    view_56 = PullCommitsView(
        number=56, repository=repo, coordinator=None, refreshing=False, git_dir=None
    )
    wanted_56_auto, _, _ = commits_refresh_wanted(
        view_56, CommitsRefreshRequest(number=56, retry=False)
    )
    wanted_56_retry, _, _ = commits_refresh_wanted(
        view_56, CommitsRefreshRequest(number=56, retry=True)
    )
    assert wanted_56_auto is False
    assert wanted_56_retry is True


def test_rest_etag_304_boundary_and_account_isolation_and_parser_resilience(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """304 on a full 100-commit page still probes page 2; mid-read account switch aborts;
    non-Z ISO offsets normalize and malformed items degrade cleanly."""
    import contextlib
    from collections.abc import AsyncGenerator

    from metabrowser.builtin_plugins.github import gh, pull_commits_refresh
    from metabrowser.builtin_plugins.github.pull_list import ListedRepository

    # Parser resilience: non-Z offset normalizes, malformed row returns None, reset guard is safe.
    valid_sha = "1" * 40
    parsed_tz = pull_commits_refresh._parse_github_commit_item(  # pyright: ignore[reportPrivateUsage]
        {
            "sha": valid_sha,
            "commit": {
                "message": "tz commit",
                "author": {"name": "Dev", "date": "2026-09-16T12:30:00+02:00"},
                "committer": {"name": "Dev", "date": "2026-09-16T10:30:00.123Z"},
            },
            "author": {"login": "octocat", "type": "User"},
            "parents": [],
        },
        source=CANONICAL,
        number=77,
    )
    assert parsed_tz is not None
    assert parsed_tz.authored_at == "2026-09-16T10:30:00Z"
    assert parsed_tz.committed_at == "2026-09-16T10:30:00Z"
    assert (
        pull_commits_refresh._parse_github_commit_item(  # pyright: ignore[reportPrivateUsage]
            {"sha": "z" * 40, "commit": {"message": "bad hex"}}, source=CANONICAL, number=77
        )
        is None
    )
    assert pull_commits_refresh._parse_reset_header("99999999999999999999") is None  # pyright: ignore[reportPrivateUsage]
    assert pull_commits_refresh._parse_reset_header("²³") is None  # pyright: ignore[reportPrivateUsage]

    from tests.cache_home_fixture import (  # pyright: ignore[reportPrivateUsage]
        FixtureSource,
        _stage_and_publish_source,
        build_empty_home,
    )

    home = tmp_path / "home"
    build_empty_home(home)
    source_fixture = FixtureSource("https", CANONICAL)
    _stage_and_publish_source(home, source_fixture, opened=False)
    repo = ListedRepository(home=home, slug=source_fixture.slug, owner="octo", repo="demo")

    @contextlib.asynccontextmanager
    async def noop_slot() -> AsyncGenerator[None]:
        yield

    async def fake_claim(r: ListedRepository) -> ListedRepository:
        return r

    account_box = ["alice"]

    async def fake_account() -> str:
        return account_box[0]

    def _item(i: int) -> dict[str, Any]:
        sha = f"{i:040x}"
        return {
            "sha": sha,
            "commit": {
                "message": f"commit {i}",
                "author": {"name": "Dev", "date": "2026-09-16T10:00:00Z"},
                "committer": {"name": "Dev", "date": "2026-09-16T10:00:00Z"},
            },
            "parents": [],
        }

    page1_items = [_item(i) for i in range(1, 101)]
    page2_items: list[dict[str, Any]] = []
    calls: list[tuple[str, str | None]] = []

    async def fake_gh_api(path: str, *, etag: str | None = None) -> gh.GhResponse:
        calls.append((path, etag))
        if path.endswith("&page=1"):
            if etag == 'W/"p1"':
                return gh.GhResponse(status=304, headers={}, body=b"")
            return gh.GhResponse(
                status=200,
                headers={"etag": 'W/"p1"'},
                body=json.dumps(page1_items).encode("utf-8"),
            )
        if path.endswith("&page=2"):
            return gh.GhResponse(
                status=200,
                headers={"etag": 'W/"p2"'},
                body=json.dumps(page2_items).encode("utf-8"),
            )
        raise AssertionError(f"unexpected path {path}")

    monkeypatch.setattr(pull_commits_refresh, "claim_source", fake_claim)
    monkeypatch.setattr(pull_commits_refresh, "active_account", fake_account)
    monkeypatch.setattr(gh, "gh_api", fake_gh_api)

    # First fetch: exactly 100 commits on page 1, empty page 2.
    stamp1 = asyncio.run(
        pull_commits_refresh.refresh_pull_commits(
            repo, 88, git_dir=None, comparison=None, known_head=None, retry=False, slot=noop_slot
        )
    )
    assert stamp1.outcome == "succeeded"
    stored1 = read_pull_commits(home, repo.slug, 88)
    assert isinstance(stored1, pull_commits.PullCommitList) and len(stored1.commits) == 100

    # Push commit #101: page 1 returns 304, but loop must still probe page 2 and pick up #101.
    page2_items.append(_item(101))
    # Clear page 2's ETag on disk to exercise the exact 1-ETag full-page 304 boundary.
    pull_commits.write_pull_commits(
        home,
        repo.slug,
        stored1.model_copy(
            update={"etags": {"repos/octo/demo/pulls/88/commits?per_page=100&page=1": 'W/"p1"'}}
        ),
    )
    calls.clear()
    stamp2 = asyncio.run(
        pull_commits_refresh.refresh_pull_commits(
            repo, 88, git_dir=None, comparison=None, known_head=None, retry=False, slot=noop_slot
        )
    )
    assert stamp2.outcome == "succeeded"
    assert any("page=2" in p for p, _ in calls)
    stored2 = read_pull_commits(home, repo.slug, 88)
    assert isinstance(stored2, pull_commits.PullCommitList) and len(stored2.commits) == 101

    # Account switch mid-read aborts with account_changed and refuses to overwrite alice's blob.
    seen_calls = 0

    async def switching_gh_api(path: str, *, etag: str | None = None) -> gh.GhResponse:
        nonlocal seen_calls
        seen_calls += 1
        # Must NOT reuse alice's ETag when bob is reading.
        assert etag is None
        account_box[0] = "charlie"
        return gh.GhResponse(status=200, headers={}, body=json.dumps([_item(999)]).encode("utf-8"))

    account_box[0] = "bob"
    monkeypatch.setattr(gh, "gh_api", switching_gh_api)
    stamp3 = asyncio.run(
        pull_commits_refresh.refresh_pull_commits(
            repo, 88, git_dir=None, comparison=None, known_head=None, retry=False, slot=noop_slot
        )
    )
    assert seen_calls == 1
    assert stamp3.outcome == "account_changed"
    still = read_pull_commits(home, repo.slug, 88)
    assert isinstance(still, pull_commits.PullCommitList) and still.reader == "gh:alice"


def test_commit_rendered_diff_preserves_pull_manifest_and_etag_tracks_enrichment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Single-commit rendered diffs never overwrite pull-<n>.json, uppercase revision is
    rejected, and pull_commits_etag reflects enriched actor fields and metadata."""
    from typing import cast

    from metabrowser.builtin_plugins.github.pull_commits_route import (
        PullCommitsEnvelope,
        pull_commits_etag,
    )

    origin = build_origin(tmp_path / "origin")
    answers = scenario(origin)
    _setup_online(monkeypatch, tmp_path, origin, answers)
    assert run_metab(["fetch", f"{CANONICAL}/pull/7"]).exit_code == 0

    home = tmp_path / "home"
    slug = origin_identity(CANONICAL).slug
    record = read_pull_record(home, slug, 7)
    assert isinstance(record, PullRecord) and record.comparison is not None
    head_sha = record.comparison.head

    # Reject uppercase revision on pull-commit-comparison.
    upper = run_metab(
        [
            "api",
            f"/api/plugin/github/pull-commit-comparison?number=7&revision={head_sha.upper()}",
            "-C",
            CANONICAL,
        ]
    )
    assert upper.exit_code != 0
    assert upper.payload()["code"] == "invalid_request"

    # Prime pull-7.json with pull request 7's full comparison, then fetch a single-commit rendered diff.
    pull_env = run_metab(["api", "/api/plugin/github/pull?number=7", "-C", CANONICAL]).payload()
    assert run_metab(["api", pull_env["comparison_route"], "-C", CANONICAL]).exit_code == 0
    manifest_path = next((home / "repos").glob("*/github-pull-manifests/pull-7.json"))
    before_bytes = manifest_path.read_bytes()

    commits_env = run_metab(
        ["api", "/api/plugin/github/pull-commits?number=7", "-C", CANONICAL]
    ).payload()
    head_commit = commits_env["commits"][-1]
    parent_sha = head_commit["parents"][0]
    comp = run_metab(
        [
            "api",
            f"/api/plugin/github/pull-commit-comparison?number=7&revision={head_sha}",
            "-C",
            CANONICAL,
        ]
    ).payload()
    md_file = next(
        f
        for f in comp["manifest"]["files"]
        if (f.get("new") or f.get("old"))["path"].endswith(".md")
    )
    rendered_route = pull_env["rendered_route"]
    store_param = rendered_route.split("store=", 1)[1].split("&", 1)[0]
    commit_rendered = run_metab(
        [
            "api",
            f"/api/plugin/github/pull-rendered-diff?number=7&left={parent_sha}&right={head_sha}"
            f"&store={store_param}&file={md_file['id']}",
            "-C",
            CANONICAL,
        ]
    )
    assert commit_rendered.exit_code == 0, commit_rendered.stderr
    assert commit_rendered.payload()["status"] == "ready"
    # Pull request 7's on-disk manifest must remain untouched.
    assert manifest_path.read_bytes() == before_bytes

    # ETag changes when enriched author fields or metadata change.
    env_a = cast(
        PullCommitsEnvelope,
        {
            **commits_env,
            "commits": [
                {**commits_env["commits"][0], "author_login": None, "author_avatar_url": None}
            ],
        },
    )
    env_b = cast(
        PullCommitsEnvelope,
        {
            **commits_env,
            "commits": [
                {
                    **commits_env["commits"][0],
                    "author_login": "octocat",
                    "author_avatar_url": "https://avatars.githubusercontent.com/u/1?s=40",
                }
            ],
        },
    )
    env_capped = cast(PullCommitsEnvelope, {**env_a, "capped": True})
    assert pull_commits_etag(env_a, None) != pull_commits_etag(env_b, None)
    assert pull_commits_etag(env_a, None) != pull_commits_etag(env_capped, None)


def test_commit_jobs_are_scoped_per_coordinator(tmp_path: Path) -> None:
    """Running commit refresh jobs on coordinator A cannot be cleared by coordinator B."""
    from metabrowser.builtin_plugins.github.pull_commits_route import (
        _COMMIT_JOBS,  # pyright: ignore[reportPrivateUsage]
        CommitsRefreshRequest,
        PullCommitsView,
        start_commits_refresh,
    )
    from metabrowser.builtin_plugins.github.pull_list import ListedRepository
    from metabrowser.mirror_refresh import RefreshCoordinator

    async def _run() -> None:
        repo = ListedRepository(
            home=tmp_path / "home", slug=origin_identity(CANONICAL).slug, owner="octo", repo="demo"
        )
        coord_a = RefreshCoordinator()
        coord_b = RefreshCoordinator()
        gate = asyncio.Event()

        async def hold() -> None:
            await gate.wait()

        coord_a.start(f"github-pull-commits:{CANONICAL}:1", hold, network=False)
        _COMMIT_JOBS.setdefault(coord_a, set()).add(f"github-pull-commits:{CANONICAL}:1")

        # Start a job on coordinator B to exercise its pruning path and verify coordinator A
        # retains its own running job entry untouched.
        view_b = PullCommitsView(
            number=2, repository=repo, coordinator=coord_b, refreshing=False, git_dir=None
        )
        started = start_commits_refresh(
            view_b, CommitsRefreshRequest(number=2), wanted=True, record=None, known=None
        )
        assert started == "started"
        assert f"github-pull-commits:{CANONICAL}:1" in _COMMIT_JOBS[coord_a]

        gate.set()
        await coord_a.aclose()
        await coord_b.aclose()

    asyncio.run(_run())


def page_deadline_ms() -> int:
    """How long the Commits tab waits for one answer of its routes, as its source says it."""

    view = Path(pull_commits.__file__).with_name("pull-commits-view.js")
    found: list[str] = re.findall(
        r"^const COMMITS_RESPONSE_TIMEOUT_MS = ([0-9][0-9_]*);$",
        view.read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    assert len(found) == 1, (
        "COMMITS_RESPONSE_TIMEOUT_MS is no longer one whole number of milliseconds in "
        f"{view.name}, so nothing compares it with how long the server's Git may take"
    )
    return int(found[0].replace("_", ""))


@pytest.mark.parametrize(("asks", "runs"), [(False, 1), (True, 2)], ids=["read", "ask"])
def test_the_page_outwaits_the_git_that_lists_a_pull_request(
    asks: bool, runs: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The page waits past every run of Git behind one answer, and past the store's waits.

    Each run here takes all the time it may and lists nothing. The ask is one the server
    starts no job for, just after an attempt that failed, and it answers with the list as
    it stands, which it reads both before it decides and after.
    """

    origin = build_origin(tmp_path / "origin")
    _setup_online(monkeypatch, tmp_path, origin, scenario(origin))
    fetched = run_metab(["fetch", f"{CANONICAL}/pull/7"])
    assert fetched.exit_code == 0, fetched.stderr
    write_commits_refresh(
        tmp_path / "home",
        origin_identity(CANONICAL).slug,
        7,
        PullRefreshStamp(at=utc_stamp(datetime.now(UTC)), outcome="network_error"),
        persist=True,
    )
    taken: list[float] = []

    async def times_out(_args: object, _location: object, *, timeout_s: float, **_: Any) -> bytes:
        taken.append(timeout_s)
        raise GitError("git did not finish in time")

    monkeypatch.setattr(pull_commits, "run_git_at", times_out)
    if asks:
        body = tmp_path / "ask.json"
        body.write_text(json.dumps({"number": 7}), encoding="utf-8")
        route = ["/api/plugin/github/pull-commits-refresh", "--data", str(body)]
    else:
        route = ["/api/plugin/github/pull-commits?number=7"]
    answer = run_metab(["api", *route, "-C", CANONICAL]).payload()

    assert (answer["refresh"] if asks else answer["state"]) == ("not_due" if asks else "absent")
    assert len(taken) == runs
    waits_ms = (sum(taken) + SEED_READ_WAIT_S) * 1000 + BUSY_TIMEOUT_MS
    assert page_deadline_ms() > waits_ms
