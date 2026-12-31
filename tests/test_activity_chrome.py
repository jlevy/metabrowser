"""Streamlined `Activity` (`Y`) chronological feed folder tab, Overview handoff,
Contributors handoff, and GitHub `/activity` counterpart routing in headless Chrome.

Serves three live ``metab`` roots:
1. A GitHub checkout (with a ``src/`` subfolder, recent commits including a same-day clumped
   burst + 55 spread commits for live ``Load more`` pagination, active branch ``feat/activity``
   linked to open pull request #42, and fake ``gh`` returning repo metadata with Markdown
   release notes plus repository activity/events).
2. A local-only Git repository with tag ``v1.0.0`` and no GitHub remote.
3. A plain folder with no Git history.

``tests/dom/activity-chrome.mjs`` holds the real browser layout and behavior across
light and dark themes.
"""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import time
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL
from metabrowser.cli.http_readiness import wait_for_http_ok_then
from tests.cache_home_fixture import (  # pyright: ignore[reportPrivateUsage]
    FixtureSource,
    _stage_and_publish_source,
    build_empty_home,
)
from tests.github_pull_fixture import (
    CANONICAL,
    account,
    activity_entries,
    contributor_profiles_entries,
    contributor_user_node,
    head_item,
    install_fake_gh,
    ok,
    releases_entries,
    repo_metadata_data,
    rest_release_item,
    seed_catalog,
)
from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_node

DOM = Path(__file__).parent / "dom"
_METAB = Path(sys.executable).with_name("metab")
_SERVING_LINE = re.compile(r"^Serving .* at http://127\.0\.0\.1:(\d+)/view/", re.MULTILINE)
_SOURCE = FixtureSource("https", CANONICAL)

_BANNER_BUDGET_S = 30.0
_SERVING_BUDGET_S = 15.0
_PHASE_BUDGETS_S: dict[str, float] = {
    "chrome": 90.0,
    "nav": 15.0,
    "github_overview_ready": 25.0,
    "github_activity_ready": 25.0,
    "github_direct_hash_ready": 25.0,
    "interact": 15.0,
    "subfolder_ready": 20.0,
    "local_activity_ready": 25.0,
    "plain_ready": 20.0,
    "closed": 15.0,
}
_NODE_START_EXIT_S = 10.0
_MEASUREMENT_BUDGET_S = (
    _PHASE_BUDGETS_S["chrome"]
    + _PHASE_BUDGETS_S["nav"] * 9
    + _PHASE_BUDGETS_S["github_overview_ready"]
    + _PHASE_BUDGETS_S["github_activity_ready"]
    + _PHASE_BUDGETS_S["github_direct_hash_ready"]
    + _PHASE_BUDGETS_S["interact"] * 10
    + _PHASE_BUDGETS_S["subfolder_ready"]
    + _PHASE_BUDGETS_S["local_activity_ready"]
    + _PHASE_BUDGETS_S["plain_ready"]
    + _PHASE_BUDGETS_S["closed"]
    + _NODE_START_EXIT_S
)
_SERVER_STOP_S = 5.0
LIFECYCLE_S = (
    3 * (_BANNER_BUDGET_S + _SERVING_BUDGET_S)
    + _MEASUREMENT_BUDGET_S
    + GROUP_STOP_S
    + 6 * _SERVER_STOP_S
    + PROFILE_TEARDOWN_S
)
pytestmark = pytest.mark.timeout(LIFECYCLE_S + 10)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _git(root: Path, *args: str, env_extra: dict[str, str] | None = None) -> str:
    base_env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env = {
        **base_env,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "HOME": str(root.parent),
        **(env_extra or {}),
    }
    return subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    ).stdout.strip()


def _populate_common_files(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / "src").mkdir(exist_ok=True)
    (root / "docs").mkdir(exist_ok=True)
    (root / "README.md").write_text("# Demo Project\n\nOverview text.\n", encoding="utf-8")
    (root / "LICENSE").write_text("MIT License\n", encoding="utf-8")
    (root / "src" / "app.py").write_text("def main() -> int:\n    return 0\n", encoding="utf-8")
    (root / "docs" / "guide.md").write_text("# Guide\n\nHello.\n", encoding="utf-8")


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _build_activity_repo(
    root: Path,
    *,
    now: datetime,
    github_remote: str | None,
    spread_commits: int = 0,
    create_feature_branch: bool = False,
) -> dict[str, str]:
    """Create a recent Git repository inside the default 30d window with a clumped burst."""
    _populate_common_files(root)
    _git(root, "init", "-q", "--initial-branch=trunk", ".")
    if github_remote:
        _git(root, "remote", "add", "origin", github_remote)

    # Seed initial file commit ~24 days ago so fast-import commits stack cleanly on trunk.
    first_dt = now - timedelta(days=24)
    _git(root, "add", "-A")
    _git(
        root,
        "commit",
        "-q",
        "-m",
        "Initial repository layout",
        env_extra={
            "GIT_AUTHOR_NAME": "Alice Work",
            "GIT_AUTHOR_EMAIL": "alice@work.example",
            "GIT_COMMITTER_NAME": "Alice Work",
            "GIT_COMMITTER_EMAIL": "alice@work.example",
            "GIT_AUTHOR_DATE": _iso(first_dt),
            "GIT_COMMITTER_DATE": _iso(first_dt),
        },
    )

    if spread_commits > 0:
        # Spread commits across days -22..-3 (alternating authors & >8h gaps) so each
        # produces its own standalone feed row -> >50 total rows for live Load more paging.
        base_epoch = int((now - timedelta(days=22)).timestamp())
        stream_lines: list[str] = []
        for idx in range(1, spread_commits + 1):
            ts = base_epoch + idx * 9 * 3600
            author_name = "Alice Work" if idx % 2 == 1 else "Bob Local"
            author_email = "alice@work.example" if idx % 2 == 1 else "bob@local.example"
            ident = f"{author_name} <{author_email}> {ts} +0000"
            msg = f"Update module batch {idx:02d}"
            body = f"batch {idx:02d}\n"
            stream_lines.append("commit refs/heads/trunk")
            stream_lines.append(f"author {ident}")
            stream_lines.append(f"committer {ident}")
            stream_lines.append(f"data {len(msg.encode('utf-8'))}")
            stream_lines.append(msg)
            if idx == 1:
                stream_lines.append("from refs/heads/trunk^0")
            stream_lines.append("M 100644 inline docs/changelog.txt")
            stream_lines.append(f"data {len(body.encode('utf-8'))}")
            stream_lines.append(body)
        base_env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        subprocess.run(
            ["git", "-C", str(root), "fast-import", "--quiet"],
            input="\n".join(stream_lines) + "\n",
            check=True,
            capture_output=True,
            text=True,
            env={
                **base_env,
                "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_CONFIG_NOSYSTEM": "1",
                "HOME": str(root.parent),
            },
        )
        _git(root, "reset", "--hard", "-q", "HEAD")

    oids: dict[str, str] = {}
    # Yesterday commit + a 3-commit same-day burst by Alice within 15 minutes (clumps into UpdateRow!).
    recent_commits = [
        (
            "yesterday_bob",
            "Bob Local",
            "bob@local.example",
            now - timedelta(days=1, hours=2),
            "Refine indexing worker",
            "src/app.py",
            "def main() -> int:\n    return 1\n",
        ),
        (
            "burst_1",
            "Alice Work",
            "alice@work.example",
            now - timedelta(hours=2, minutes=30),
            "Add activity pulse KPIs",
            "src/app.py",
            "def main() -> int:\n    return 2\n",
        ),
        (
            "burst_2",
            "Alice Work",
            "alice@work.example",
            now - timedelta(hours=2, minutes=20),
            "Wire cadence bucket filter",
            "src/app.py",
            "def main() -> int:\n    return 3\n",
        ),
        (
            "burst_3",
            "Alice Work",
            "alice@work.example",
            now - timedelta(hours=2, minutes=10),
            "Polish activity feed rows (#41)",
            "src/app.py",
            "def main() -> int:\n    return 4\n",
        ),
    ]
    for key, name, email, dt, subject, rel_path, content in recent_commits:
        target = root / rel_path
        target.write_text(content, encoding="utf-8")
        _git(root, "add", "-A")
        _git(
            root,
            "commit",
            "-q",
            "-m",
            subject,
            env_extra={
                "GIT_AUTHOR_NAME": name,
                "GIT_AUTHOR_EMAIL": email,
                "GIT_COMMITTER_NAME": name,
                "GIT_COMMITTER_EMAIL": email,
                "GIT_AUTHOR_DATE": _iso(dt),
                "GIT_COMMITTER_DATE": _iso(dt),
            },
        )
        oids[key] = _git(root, "rev-parse", "HEAD")

    _git(root, "tag", "v1.0.0")

    if create_feature_branch:
        _git(root, "checkout", "-q", "-b", "feat/activity")
        (root / "docs" / "activity.md").write_text("# Activity\n\nNotes.\n", encoding="utf-8")
        _git(root, "add", "-A")
        feat_dt = now - timedelta(hours=1, minutes=30)
        _git(
            root,
            "commit",
            "-q",
            "-m",
            "Document activity tab",
            env_extra={
                "GIT_AUTHOR_NAME": "Alice Work",
                "GIT_AUTHOR_EMAIL": "alice@work.example",
                "GIT_COMMITTER_NAME": "Alice Work",
                "GIT_COMMITTER_EMAIL": "alice@work.example",
                "GIT_AUTHOR_DATE": _iso(feat_dt),
                "GIT_COMMITTER_DATE": _iso(feat_dt),
            },
        )
        oids["feat_head"] = _git(root, "rev-parse", "HEAD")
        _git(root, "checkout", "-q", "trunk")

    if github_remote:
        _git(root, "update-ref", "refs/remotes/origin/trunk", "refs/heads/trunk")
    return oids


def _start_server(
    root: Path,
    log_path: Path,
    *,
    env: dict[str, str],
    stack: ExitStack,
) -> str:
    port = _free_port()
    log_file = stack.enter_context(log_path.open("w", encoding="utf-8"))
    proc = subprocess.Popen(
        [str(_METAB), "serve", str(root), "--no-open", "--port", str(port)],
        stdin=subprocess.PIPE,
        stdout=log_file,
        stderr=subprocess.STDOUT,
        text=True,
        env=env,
    )

    def _stop() -> None:
        if proc.stdin is not None:
            proc.stdin.close()
        try:
            proc.wait(timeout=_SERVER_STOP_S)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=_SERVER_STOP_S)

    stack.callback(_stop)

    deadline = time.monotonic() + _BANNER_BUDGET_S
    bound_port: int | None = None
    while time.monotonic() < deadline:
        text = log_path.read_text(encoding="utf-8", errors="replace")
        if match := _SERVING_LINE.search(text):
            bound_port = int(match.group(1))
            break
        if proc.poll() is not None:
            raise AssertionError(
                f"metab exited with status {proc.returncode} before banner ({root}):\n{text[-2000:]}"
            )
        time.sleep(0.05)
    if bound_port is None:
        tail = log_path.read_text(encoding="utf-8", errors="replace")[-2000:]
        raise AssertionError(
            f"metab printed no banner within {_BANNER_BUDGET_S:g}s ({root}):\n{tail}"
        )

    base = f"http://127.0.0.1:{bound_port}"
    url = f"{base}/view/"
    outcome: list[str] = []
    wait_for_http_ok_then(
        "127.0.0.1",
        bound_port,
        url,
        on_ready=lambda: outcome.append("ready"),
        on_error=outcome.append,
        is_cancelled=lambda: proc.poll() is not None,
        timeout_s=_SERVING_BUDGET_S,
    )
    if outcome != ["ready"]:
        tail = log_path.read_text(encoding="utf-8", errors="replace")[-2000:]
        raise AssertionError(f"metab did not serve {url}: {outcome!r}\n{tail}")
    return base


def test_activity_tab_bands_handoffs_themes_and_isolation_in_chrome(
    tmp_path: Path, chrome_profile: Path
) -> None:
    node = require_node()
    require_chrome()

    now = datetime.now(UTC).replace(microsecond=0)
    stamp = _iso(now - timedelta(minutes=10))

    github_root = tmp_path / "github-repo"
    local_root = tmp_path / "local-repo"
    plain_root = tmp_path / "plain-folder"

    gh_oids = _build_activity_repo(
        github_root,
        now=now,
        github_remote="https://github.com/octo/demo.git",
        spread_commits=54,
        create_feature_branch=True,
    )
    _build_activity_repo(local_root, now=now, github_remote=None, spread_commits=4)
    _populate_common_files(plain_root)

    alice_node = contributor_user_node(
        "OctoAlice",
        user_id="U_OctoAlice",
        name="Alice Octocat",
        avatar_url="https://avatars.githubusercontent.com/u/583231?v=4",
        bio="Maintains octo/demo.",
        company="@octo",
        location="San Francisco",
        website_url="https://example.com/alice",
        followers=42,
        public_repos=18,
        created_at="2018-03-10T00:00:00Z",
    )
    commit_map = {
        gh_oids["burst_3"]: {
            "oid": gh_oids["burst_3"],
            "author": {"email": "alice@work.example", "name": "Alice Work", "user": alice_node},
        },
        gh_oids["yesterday_bob"]: {
            "oid": gh_oids["yesterday_bob"],
            "author": {"email": "bob@local.example", "name": "Bob Local", "user": None},
        },
    }
    user_map = {"octoalice": alice_node}

    meta_payload = repo_metadata_data(
        stars=12400,
        forks=342,
        watchers=1050,
        open_issues=5,
        open_pull_requests=2,
        ci_state="SUCCESS",
        release_notes="## Highlights\n\n- **Activity tab** ships with unified feed and velocity KPIs.",
    )
    # Keep release publishedAt inside the 30d window so Band 2 & Band 4 both see it cleanly.
    meta_payload["repository"]["latestRelease"]["publishedAt"] = _iso(now - timedelta(days=2))
    meta_payload["repository"]["releases"]["totalCount"] = 7
    meta_payload["repository"]["releases"]["nodes"][0]["publishedAt"] = _iso(
        now - timedelta(days=2)
    )
    meta_payload["repository"]["releases"]["nodes"][1]["publishedAt"] = _iso(
        now - timedelta(days=10)
    )
    rest_releases = [
        rest_release_item(
            7,
            tag_name="v1.2.0",
            node_id="RE_1",
            name="Demo 1.2.0",
            body="## Highlights\n\n- **Activity tab** ships with unified feed and velocity KPIs.",
            published_at=_iso(now - timedelta(days=2)),
            author_login="OctoAlice",
            avatar_url="https://avatars.githubusercontent.com/u/583231?v=4",
        ),
        rest_release_item(
            6,
            tag_name="v1.1.0",
            node_id="RE_2",
            name="Demo 1.1.0",
            body="Previous release notes.",
            published_at=_iso(now - timedelta(days=10)),
            author_login="OctoAlice",
            avatar_url="https://avatars.githubusercontent.com/u/583231?v=4",
        ),
        *(
            rest_release_item(
                idx,
                tag_name=f"v1.0.{idx}",
                node_id=f"RE_OLD_{idx}",
                name=f"Demo 1.0.{idx}",
                body=f"Patch release v1.0.{idx}.",
                published_at=_iso(now - timedelta(days=12 + (5 - idx))),
                author_login="OctoAlice",
                avatar_url="https://avatars.githubusercontent.com/u/583231?v=4",
            )
            for idx in range(5, 0, -1)
        ),
    ]

    # Place two pushes strictly inside one UTC hour so updates/clump.py produces a live
    # expandable UpdateRow (`Pushes to trunk`) regardless of wall-clock minute.
    hour_anchor = (now - timedelta(hours=2)).replace(minute=0, second=0, microsecond=0)
    act_items = [
        {
            "id": 9103,
            "activity_type": "push",
            "ref": "refs/heads/trunk",
            "before": gh_oids["burst_2"],
            "after": gh_oids["burst_3"],
            "timestamp": _iso(hour_anchor + timedelta(minutes=10)),
            "actor": {
                "login": "OctoAlice",
                "type": "User",
                "avatar_url": "https://avatars.githubusercontent.com/u/583231?v=4",
            },
        },
        {
            "id": 9102,
            "activity_type": "push",
            "ref": "refs/heads/trunk",
            "before": gh_oids["burst_1"],
            "after": gh_oids["burst_2"],
            "timestamp": _iso(hour_anchor + timedelta(minutes=5)),
            "actor": {
                "login": "OctoAlice",
                "type": "User",
                "avatar_url": "https://avatars.githubusercontent.com/u/583231?v=4",
            },
        },
        {
            "id": 9101,
            "activity_type": "branch_creation",
            "ref": "refs/heads/feat/activity",
            "before": "0" * 40,
            "after": gh_oids["feat_head"],
            "timestamp": _iso(now - timedelta(hours=1, minutes=20)),
            "actor": {
                "login": "OctoAlice",
                "type": "User",
                "avatar_url": "https://avatars.githubusercontent.com/u/583231?v=4",
            },
        },
    ]
    evt_items = [
        {
            "id": "ev-act-1",
            "type": "IssuesEvent",
            "created_at": _iso(now - timedelta(hours=3)),
            "actor": {
                "login": "OctoAlice",
                "type": "User",
                "avatar_url": "https://avatars.githubusercontent.com/u/583231?v=4",
            },
            "payload": {
                "action": "opened",
                "issue": {
                    "number": 101,
                    "title": "Verify Activity tab cadence chart",
                    "html_url": f"{CANONICAL}/issues/101",
                },
            },
        },
        {
            "id": "ev-act-comment-1",
            "type": "IssueCommentEvent",
            "created_at": _iso(now - timedelta(hours=2, minutes=45)),
            "actor": {
                "login": "OctoAlice",
                "type": "User",
                "avatar_url": "https://avatars.githubusercontent.com/u/583231?v=4",
            },
            "payload": {
                "action": "created",
                "issue": {
                    "number": 101,
                    "title": "Verify Activity tab cadence chart",
                    "html_url": f"{CANONICAL}/issues/101",
                },
                "comment": {
                    "id": 7701,
                    "body": "Verified the virtualized timeline in Chrome.",
                    "html_url": f"{CANONICAL}/issues/101#issuecomment-7701",
                },
            },
        },
    ]

    fake_dir = tmp_path / "fake-gh"
    fake_dir.mkdir()
    fake_env = install_fake_gh(
        fake_dir,
        {
            "auth": account(),
            "api": {
                "graphql:repo-metadata": ok("graphql:repo-metadata", {"data": meta_payload}),
                **contributor_profiles_entries(commits=commit_map, users=user_map),
                **activity_entries(activity_items=act_items, event_items=evt_items),
                **releases_entries(rest_releases),
            },
            "api_failure": None,
        },
    )

    def _server_env(
        tag: str, extra: dict[str, str] | None = None, *, seed_pulls: bool = False
    ) -> dict[str, str]:
        home = tmp_path / f"home-{tag}"
        home.mkdir(mode=0o700, parents=True, exist_ok=True)
        cache = home / "cache"
        config = home / "config"
        state = home / "state"
        if seed_pulls:
            build_empty_home(cache)
            _stage_and_publish_source(cache, _SOURCE, opened=False)
            repo = ListedRepository(cache, _SOURCE.slug, "octo", "demo")
            items = [
                {
                    **head_item(42, "feat/activity", "Add Activity tab"),
                    "comments_count": 2,
                    "updated_at": _iso(now - timedelta(hours=1)),
                    "created_at": _iso(now - timedelta(days=1)),
                    "user": {
                        "login": "OctoAlice",
                        "avatar_url": "https://avatars.githubusercontent.com/u/583231?v=4",
                    },
                },
                {
                    **head_item(
                        41,
                        "feat/pulse",
                        "Ship Repository Pulse",
                        state="closed",
                        merged=True,
                    ),
                    "comments_count": 3,
                    "updated_at": _iso(now - timedelta(hours=1, minutes=10)),
                    "created_at": _iso(now - timedelta(days=4)),
                    "merged_at": _iso(now - timedelta(hours=1, minutes=10)),
                    "user": {
                        "login": "OctoAlice",
                        "avatar_url": "https://avatars.githubusercontent.com/u/583231?v=4",
                    },
                },
            ]
            seed_catalog(repo, items, fetched_at=stamp)
            LOCAL_SQLITE_POOL.close_all()
        return {
            **os.environ,
            **(extra or {}),
            "METABROWSER_CACHE_DIR": str(cache),
            "METABROWSER_CONFIG_DIR": str(config),
            "METABROWSER_STATE_DIR": str(state),
        }

    with ExitStack() as stack:
        github_base = _start_server(
            github_root,
            tmp_path / "server-github.log",
            env=_server_env("github", fake_env, seed_pulls=True),
            stack=stack,
        )
        local_base = _start_server(
            local_root,
            tmp_path / "server-local.log",
            env=_server_env("local"),
            stack=stack,
        )
        plain_base = _start_server(
            plain_root,
            tmp_path / "server-plain.log",
            env=_server_env("plain"),
            stack=stack,
        )

        plan = json.dumps(
            {
                "githubBase": github_base,
                "localGitBase": local_base,
                "plainFolderBase": plain_base,
                "budgets": _PHASE_BUDGETS_S,
            }
        )
        result = run_in_own_group(
            [node, str(DOM / "activity-chrome.mjs"), str(chrome_profile), plan],
            timeout_s=_MEASUREMENT_BUDGET_S,
            env=os.environ.copy(),
        )
        assert result.returncode == 0, (
            f"activity-chrome.mjs failed (rc={result.returncode}):\n"
            f"--- stderr ---\n{result.stderr}\n"
            f"--- stdout ---\n{result.stdout}\n"
            f"--- github server log ---\n{(tmp_path / 'server-github.log').read_text(errors='replace')[-2000:]}"
        )
        report = json.loads(result.stdout)
        assert report["githubLight"]["counterpartHref"] == "https://github.com/octo/demo/activity"
        assert report["githubLight"]["activeWindow"] == "all"
        assert report["githubLight"]["telemetryBandsAboveFeed"] == 0
        assert report["githubLight"]["nestedScrollboxes"] == 0
        assert report["githubLight"]["verbBadgesCount"] >= 1
        assert report["githubLight"]["mergedCheckGlyphCount"] >= 1
        assert report["githubLight"]["commentTallyCount"] >= 1
        assert report["interactions"]["avatarPreserved"] is True
        assert report["interactions"]["scrollJumpOnDisclosurePx"] <= 2
        assert report["interactions"]["page2PinnedNow"] is True
        assert (
            report["interactions"]["scrollHeightAfterPage2"]
            > report["interactions"]["scrollHeightBeforePage2"]
        )
        assert report["interactions"]["virtualizedMountedBounded"] is True
        assert report["interactions"]["commentsFilteredCount"] >= 1
        assert report["interactions"]["commitsAutoUngrouped"] is True
        assert report["interactions"]["rawToggleRequestedUngrouped"] is True
        assert report["interactions"]["endOfWindow30dShown"] is True
        assert report["contributorsHandoff"]["actorChip"]
        assert report["directHash"]["ok"] is True
        assert report["subfolder"]["activityRequests"] == 0
        assert report["localOnly"]["githubCalls"] == 0
        assert report["plainFolder"]["activityRequests"] == 0
