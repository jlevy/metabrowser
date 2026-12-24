"""Root `.view-header-standing` and Overview `Pulse Overview` + `Recent Activity` panels in headless Chrome.

Serves three live ``metab`` roots:
1. A GitHub checkout backed by a deterministic fake ``gh`` answering ``RepoPulseMeta``
   (12,400 stars, 342 forks, 1,050 watchers, MIT, v1.2.0, CI SUCCESS).
2. A local-only Git repository with no GitHub remote.
3. A plain folder with no Git history.

``tests/dom/repo-pulse-chrome.mjs`` holds the real browser layout and behavior across
both light and dark themes:
- zero layout shift of ``.view-header-standing``, ``.tab-bar``, and ``README`` when
  asynchronous GitHub standing arrives;
- ``Pulse Overview`` (``data-section="pulse-overview"``, ``Full pulse`` -> ``#pulse``) and
  ``Recent Activity`` (``data-section="recent-activity"``, ``All activity`` -> ``#activity``)
  expanded as sibling collapsible sections above ``File Overview`` and ``README`` (amended
  ``RP-1``), independently collapsible with persisted collapsed state across reloads, and
  aligned to ``--file-tab-padding-x`` and ``--folder-overview-card-width``;
- wide-band (``>= 70rem``) 15 rem right rail aligned with File Overview's legend rail and
  clear of ``Recent Activity`` and KPress's README TOC, stacking cleanly inline at narrow
  widths without overflow;
- root standing kept visible across root tabs (Overview -> Treemap -> Overview);
- avatar ``<img>`` DOM identity preserved across async projection refresh repaints;
- local-only Git repo degrading cleanly offline with zero GitHub metadata requests;
- plain folder hiding ``repo.pulse`` and ``repo.recent-activity`` with zero pulse, updates,
  or metadata requests.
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
from pathlib import Path

import pytest

from metabrowser.cli.http_readiness import wait_for_http_ok_then
from tests.github_pull_fixture import account, install_fake_gh, ok, repo_metadata_data
from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_node

DOM = Path(__file__).parent / "dom"
_METAB = Path(sys.executable).with_name("metab")
_SERVING_LINE = re.compile(r"^Serving .* at http://127\.0\.0\.1:(\d+)/view/", re.MULTILINE)

_BANNER_BUDGET_S = 30.0
_SERVING_BUDGET_S = 15.0
_PHASE_BUDGETS_S: dict[str, float] = {
    "chrome": 90.0,
    "nav": 15.0,
    "github_before_standing": 20.0,
    "github_after_standing": 20.0,
    "interact": 15.0,
    "local_git_ready": 20.0,
    "plain_folder_ready": 20.0,
    "closed": 15.0,
}
_NODE_START_EXIT_S = 10.0
# Three navigations, three interactive phases, one chrome launch, three waits, one close.
_MEASUREMENT_BUDGET_S = (
    _PHASE_BUDGETS_S["chrome"]
    + _PHASE_BUDGETS_S["nav"] * 3
    + _PHASE_BUDGETS_S["github_before_standing"]
    + _PHASE_BUDGETS_S["github_after_standing"]
    + _PHASE_BUDGETS_S["interact"] * 3
    + _PHASE_BUDGETS_S["local_git_ready"]
    + _PHASE_BUDGETS_S["plain_folder_ready"]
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

_SECTION = (
    "A paragraph long enough that the document scrolls past the viewport and KPress emits a "
    "table of contents rail in the wide band, matching the standalone document layout. "
) * 6
README_TEXT = "# Demo Project\n\n" + "".join(
    f"## Section {n}\n\n{_SECTION}\n\n{_SECTION}\n\n" for n in range(1, 10)
)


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
    (root / "README.md").write_text(README_TEXT, encoding="utf-8")
    (root / "LICENSE").write_text("MIT License\n", encoding="utf-8")
    (root / "CONTRIBUTING.md").write_text("# Contributing\n", encoding="utf-8")
    (root / "SECURITY.md").write_text("# Security\n", encoding="utf-8")
    (root / "CODE_OF_CONDUCT.md").write_text("# Code of Conduct\n", encoding="utf-8")
    (root / "app.py").write_text("def main() -> int:\n    return 0\n", encoding="utf-8")
    (root / "index.js").write_text("export const version = 1;\n", encoding="utf-8")
    (root / "config.json").write_text('{"name": "demo"}\n', encoding="utf-8")


def _build_git_repo(root: Path, *, github_remote: str | None) -> None:
    _populate_common_files(root)
    _git(root, "init", "-q", "--initial-branch=trunk", ".")
    if github_remote:
        _git(root, "remote", "add", "origin", github_remote)

    authors = [
        ("Alice", "alice@example.com", "2026-08-03T12:00:00Z", "Initial commit"),
        ("Bob", "bob@example.com", "2026-08-10T12:00:00Z", "Add module"),
        ("Cara", "cara@example.com", "2026-08-17T12:00:00Z", "Refine styles"),
        ("Dan", "dan@example.com", "2026-08-24T12:00:00Z", "Improve docs"),
        ("Eve", "eve@example.com", "2026-08-31T12:00:00Z", "Polish overview"),
    ]
    for idx, (name, email, date, subject) in enumerate(authors):
        (root / f"note_{idx}.txt").write_text(f"note {idx}\n", encoding="utf-8")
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
    _git(root, "tag", "v1.0.0")
    if github_remote:
        _git(root, "update-ref", "refs/remotes/origin/trunk", "HEAD")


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


def test_root_standing_and_repository_pulse_in_chrome(tmp_path: Path, chrome_profile: Path) -> None:
    node = require_node()
    require_chrome()

    github_root = tmp_path / "github-repo"
    local_root = tmp_path / "local-repo"
    plain_root = tmp_path / "plain-folder"

    _build_git_repo(github_root, github_remote="https://github.com/octo/demo.git")
    _build_git_repo(local_root, github_remote=None)
    _populate_common_files(plain_root)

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
    meta_payload["repository"]["repositoryTopics"] = {
        "nodes": [
            {"topic": {"name": name}}
            for name in (
                "git",
                "python",
                "javascript",
                "performance",
                "sqlite",
                "browser",
                "cli",
                "developer-tools",
                "markdown",
                "diff",
            )
        ]
    }
    fake_env = install_fake_gh(
        fake_dir,
        {
            "auth": account(),
            "api": {"graphql:repo-metadata": ok("graphql:repo-metadata", {"data": meta_payload})},
            "api_failure": None,
        },
    )

    def _server_env(tag: str, extra: dict[str, str] | None = None) -> dict[str, str]:
        home = tmp_path / f"home-{tag}"
        home.mkdir(mode=0o700, parents=True, exist_ok=True)
        cache = home / "cache"
        config = home / "config"
        state = home / "state"
        return {
            **os.environ,
            **(extra or {}),
            "METABROWSER_CACHE_DIR": str(cache),
            "METABROWSER_CONFIG_DIR": str(config),
            "METABROWSER_STATE_DIR": str(state),
        }

    with ExitStack() as stack:
        github_base = _start_server(
            github_root, tmp_path / "gh.log", env=_server_env("gh", fake_env), stack=stack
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
            [node, str(DOM / "repo-pulse-chrome.mjs"), str(chrome_profile), json.dumps(plan)],
            timeout_s=_MEASUREMENT_BUDGET_S,
            env=os.environ,
        )

    assert not run.timed_out, f"Chrome measurement timed out:\n{run.stderr}"
    assert run.returncode == 0, f"Chrome measurement failed:\n{run.stderr}\n{run.stdout}"
    payload = json.loads(run.stdout)
    assert payload["githubShift"]["standingHeightDelta"] <= 0.5
    assert payload["githubShift"]["tabBarTopDelta"] <= 0.5
    assert payload["githubShift"]["readmeTopDelta"] <= 0.5
    assert payload["persistedCollapse"]["ok"] is True
    assert payload["avatarPreserved"]["preserved"] is True
    assert payload["avatarPreserved"]["complete"] is True
    assert payload["themes"]["light"]["bg"] != payload["themes"]["dark"]["bg"]
    assert payload["localCheck"]["hasStanding"] is False
    assert payload["plainCheck"]["hasStanding"] is False
