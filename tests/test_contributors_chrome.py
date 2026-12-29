"""`Contributors` (`C`) folder tab, Contributor Profile panel, Overview Top Contributors
drill-down, and GitHub counterpart routing in headless Chrome.

Serves three live ``metab`` roots:
1. A GitHub checkout (with a ``src/`` subfolder) whose multi-email author ("Alice Work" +
   "Alice Personal") maps through a deterministic fake ``gh`` to one canonical GitHub user
   (``OctoAlice`` / "Alice Octocat") alongside an unlinked local author ("Bob Local") and a
   bot, with cached pull requests seeded into the SQLite catalog.
2. A local-only Git repository with no GitHub remote.
3. A plain folder with no Git history.

``tests/dom/contributors-chrome.mjs`` holds the real browser layout and behavior across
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
from datetime import UTC, datetime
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
    FETCHED_AT,
    account,
    contributor_profiles_entries,
    contributor_user_node,
    head_item,
    install_fake_gh,
    ok,
    repo_metadata_data,
    seed_catalog,
)
from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_node

DOM = Path(__file__).parent / "dom"
_METAB = Path(sys.executable).with_name("metab")
_SERVING_LINE = re.compile(r"^Serving .* at http://127\.0\.0\.1:(\d+)/view/", re.MULTILINE)
_SOURCE = FixtureSource("https", CANONICAL)
_STAMP = FETCHED_AT.isoformat().replace("+00:00", "Z")

_BANNER_BUDGET_S = 30.0
_SERVING_BUDGET_S = 15.0
_PHASE_BUDGETS_S: dict[str, float] = {
    "chrome": 90.0,
    "nav": 15.0,
    "github_overview_enriched": 25.0,
    "github_contributors_ready": 25.0,
    "github_direct_hash_ready": 25.0,
    "interact": 15.0,
    "subfolder_ready": 20.0,
    "local_ready": 20.0,
    "local_contributors_ready": 20.0,
    "plain_ready": 20.0,
    "closed": 15.0,
}
_NODE_START_EXIT_S = 10.0
_MEASUREMENT_BUDGET_S = (
    _PHASE_BUDGETS_S["chrome"]
    + _PHASE_BUDGETS_S["nav"] * 5
    + _PHASE_BUDGETS_S["github_overview_enriched"]
    + _PHASE_BUDGETS_S["github_contributors_ready"]
    + _PHASE_BUDGETS_S["github_direct_hash_ready"]
    + _PHASE_BUDGETS_S["interact"] * 4
    + _PHASE_BUDGETS_S["subfolder_ready"]
    + _PHASE_BUDGETS_S["local_ready"]
    + _PHASE_BUDGETS_S["local_contributors_ready"]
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
    (root / "src" / "util.py").write_text("VALUE = 1\n", encoding="utf-8")
    (root / "docs" / "guide.md").write_text("# Guide\n\nHello.\n", encoding="utf-8")


def _build_git_repo(
    root: Path, *, github_remote: str | None, extra_authors: int = 0
) -> dict[str, str]:
    """Create a multi-week Git repo with two Alice emails, Bob (unlinked), and a bot."""
    _populate_common_files(root)
    _git(root, "init", "-q", "--initial-branch=trunk", ".")
    if github_remote:
        _git(root, "remote", "add", "origin", github_remote)

    commits = [
        (
            "alice_home_1",
            "Alice Personal",
            "alice@home.example",
            "2026-08-03T12:00:00Z",
            "Bootstrap docs",
            "docs/guide.md",
            "# Guide\n\nStep 1.\n",
        ),
        (
            "alice_home_2",
            "Alice Personal",
            "alice@home.example",
            "2026-08-10T12:00:00Z",
            "Expand docs",
            "docs/guide.md",
            "# Guide\n\nStep 2.\n",
        ),
        (
            "bob_1",
            "Bob Local",
            "bob@local.example",
            "2026-08-10T15:00:00Z",
            "Add worker",
            "src/worker.py",
            "WORK = 1\n",
        ),
        (
            "alice_work_1",
            "Alice Work",
            "alice@work.example",
            "2026-08-17T12:00:00Z",
            "Add core app",
            "src/app.py",
            "def main() -> int:\n    return 1\n",
        ),
        (
            "bot_1",
            "dependabot[bot]",
            "49699333+dependabot[bot]@users.noreply.github.com",
            "2026-08-18T12:00:00Z",
            "Bump deps",
            "README.md",
            "# Demo Project\n\nUpdated deps.\n",
        ),
        (
            "alice_work_2",
            "Alice Work",
            "alice@work.example",
            "2026-08-24T12:00:00Z",
            "Refine util",
            "src/util.py",
            "VALUE = 2\n",
        ),
        (
            "bob_2",
            "Bob Local",
            "bob@local.example",
            "2026-08-25T12:00:00Z",
            "Tune worker",
            "src/worker.py",
            "WORK = 2\n",
        ),
        (
            "alice_work_3",
            "Alice Work",
            "alice@work.example",
            "2026-08-31T12:00:00Z",
            "Ship contributors view",
            "src/app.py",
            "def main() -> int:\n    return 2\n",
        ),
    ]
    oids: dict[str, str] = {}
    for key, name, email, date, subject, rel_path, content in commits:
        target = root / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        # Also touch `src/util.py` in `alice_home_2` so Alice's 5 commits touch `src/` 5/5 (100%),
        # `docs/` 2/5 (40%), and `(root)` 1/5 (20%) — exercising distinct percentage character widths
        # (4 chars vs 3 chars) under `.folder-contributors-areas-list` subgrid alignment (`mb-rq3c`).
        if key == "alice_home_2":
            (root / "src" / "util.py").write_text(
                "VALUE = 1\n# synced with docs\n", encoding="utf-8"
            )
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
                "GIT_AUTHOR_DATE": date,
                "GIT_COMMITTER_DATE": date,
            },
        )
        oids[key] = _git(root, "rev-parse", "HEAD")

    if extra_authors > 0:
        base_epoch = int(datetime(2026, 8, 5, 12, 0, tzinfo=UTC).timestamp())
        stream_lines: list[str] = []
        for idx in range(1, extra_authors + 1):
            ts = base_epoch + idx * 3600
            ident = f"Extra Author {idx:02d} <extra{idx:02d}@local.example> {ts} +0000"
            msg = f"Add extra note {idx:02d}"
            body = f"extra {idx:02d}"
            stream_lines.append("commit refs/heads/trunk")
            stream_lines.append(f"author {ident}")
            stream_lines.append(f"committer {ident}")
            stream_lines.append(f"data {len(msg.encode('utf-8'))}")
            stream_lines.append(msg)
            if idx == 1:
                stream_lines.append("from refs/heads/trunk^0")
            stream_lines.append("M 100644 inline docs/extra.txt")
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

    _git(root, "tag", "v1.0.0")
    if github_remote:
        _git(root, "update-ref", "refs/remotes/origin/trunk", "HEAD")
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


def test_contributors_tab_profile_alignment_and_isolation_in_chrome(
    tmp_path: Path, chrome_profile: Path
) -> None:
    node = require_node()
    require_chrome()

    github_root = tmp_path / "github-repo"
    local_root = tmp_path / "local-repo"
    plain_root = tmp_path / "plain-folder"

    gh_oids = _build_git_repo(github_root, github_remote="https://github.com/octo/demo.git")
    # 4 base authors + 50 extra authors = 54 > PULSE_CONTRIBUTORS_DEFAULT_LIMIT (50) for live pagination.
    _build_git_repo(local_root, github_remote=None, extra_authors=50)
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
        gh_oids["alice_work_3"]: {
            "oid": gh_oids["alice_work_3"],
            "author": {"email": "alice@work.example", "name": "Alice Work", "user": alice_node},
        },
        gh_oids["alice_home_2"]: {
            "oid": gh_oids["alice_home_2"],
            "author": {
                "email": "alice@home.example",
                "name": "Alice Personal",
                "user": alice_node,
            },
        },
        gh_oids["bob_2"]: {
            "oid": gh_oids["bob_2"],
            "author": {"email": "bob@local.example", "name": "Bob Local", "user": None},
        },
        gh_oids["bot_1"]: {
            "oid": gh_oids["bot_1"],
            "author": {
                "email": "49699333+dependabot[bot]@users.noreply.github.com",
                "name": "dependabot[bot]",
                "user": None,
            },
        },
    }
    user_map = {"octoalice": alice_node}

    fake_dir = tmp_path / "fake-gh"
    fake_dir.mkdir()
    meta_payload = repo_metadata_data(
        stars=12400,
        forks=342,
        watchers=1050,
        open_issues=5,
        open_pull_requests=2,
        ci_state="SUCCESS",
    )
    fake_env = install_fake_gh(
        fake_dir,
        {
            "auth": account(),
            "api": {
                "graphql:repo-metadata": ok("graphql:repo-metadata", {"data": meta_payload}),
                **contributor_profiles_entries(commits=commit_map, users=user_map),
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
                    **head_item(42, "feat/contributors", "Add Contributors tab"),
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
                    "user": {
                        "login": "OctoAlice",
                        "avatar_url": "https://avatars.githubusercontent.com/u/583231?v=4",
                    },
                },
            ]
            seed_catalog(repo, items, fetched_at=_STAMP)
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
            tmp_path / "gh.log",
            env=_server_env("gh", fake_env, seed_pulls=True),
            stack=stack,
        )
        local_base = _start_server(
            local_root, tmp_path / "local.log", env=_server_env("local"), stack=stack
        )
        plain_base = _start_server(
            plain_root, tmp_path / "plain.log", env=_server_env("plain"), stack=stack
        )

        plan = {
            "githubBase": github_base,
            "localGitBase": local_base,
            "plainFolderBase": plain_base,
            "budgets": _PHASE_BUDGETS_S,
        }
        run = run_in_own_group(
            [node, str(DOM / "contributors-chrome.mjs"), str(chrome_profile), json.dumps(plan)],
            timeout_s=_MEASUREMENT_BUDGET_S,
            env=os.environ,
        )

    assert not run.timed_out, f"Chrome measurement timed out:\n{run.stderr}"
    assert run.returncode == 0, f"Chrome measurement failed:\n{run.stderr}\n{run.stdout}"
    payload = json.loads(run.stdout)
    assert payload["lightAlignment"]["maxLeftDelta"] <= 0.5
    assert payload["lightAlignment"]["maxWidthDelta"] <= 0.5
    assert payload["darkAlignment"]["maxLeftDelta"] <= 0.5
    assert payload["darkAlignment"]["maxWidthDelta"] <= 0.5
    assert payload["avatarPreserved"] == {
        "dirPreserved": True,
        "profPreserved": True,
        "dirComplete": True,
        "profComplete": True,
    }
    assert "contributors" not in payload["subfolderTabs"]
    assert "contributors" not in payload["plainTabs"]
    assert payload["directHashTab"] == "contributors"
    assert payload["localPagination"] == {
        "page1Count": 50,
        "page2Count": 54,
        "paginationTextBefore": "Showing 50 of 54 contributors",
        "paginationHiddenAfter": True,
        "afterCursorFetched": True,
    }
    assert payload["localRowCount"] == 54
