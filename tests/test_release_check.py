"""Tests for ``devtools/release_check.py``."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from devtools.release_check import evaluate_readiness, render_report
from tests.required_tools import require_git


def _git(repo: Path, *args: str) -> str:
    require_git()
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        {
            "GIT_AUTHOR_NAME": "Fixture",
            "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
            "GIT_COMMITTER_NAME": "Fixture",
            "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
        }
    )
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    ).stdout.strip()


def _init_repo(tmp_path: Path) -> tuple[Path, str]:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "pyproject.toml").write_text('[project]\nname = "metabrowser"\n', encoding="utf-8")
    (repo / "changelog.d").mkdir()
    (repo / "changelog.d" / "README.md").write_text("# Queue\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "release candidate")
    return repo, _git(repo, "rev-parse", "HEAD")


def test_release_check_passes_when_ci_and_release_invariants_are_green(tmp_path: Path) -> None:
    repo, sha = _init_repo(tmp_path)

    def fake_ask(endpoint: str) -> dict[str, object]:
        return {
            "workflow_runs": [
                {"id": 1001, "status": "completed", "conclusion": "success"},
            ]
        }

    resolved, items = evaluate_readiness(
        root=repo,
        product="python",
        commit=sha,
        main_ref="main",
        require_rehearsal=True,
        ask=fake_ask,
    )
    assert resolved == sha
    assert all(item.status == "PASS" for item in items)
    rendered = render_report("python", sha, items)
    assert "release-rehearsal.yml" in rendered
    assert "gh release create" in rendered or "--verify-tag" in rendered


def test_release_check_flags_leftover_fragments_and_failed_ci(tmp_path: Path) -> None:
    repo, _ = _init_repo(tmp_path)
    (repo / "changelog.d" / "mb-1111.md").write_text("- unreleased\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "add pending fragment")
    sha = _git(repo, "rev-parse", "HEAD")

    def fake_ask(endpoint: str) -> dict[str, object]:
        if "ci.yml" in endpoint:
            return {"workflow_runs": [{"id": 2002, "status": "completed", "conclusion": "failure"}]}
        return {"workflow_runs": []}

    _, items = evaluate_readiness(
        root=repo,
        product="python",
        commit=sha,
        main_ref="main",
        require_rehearsal=True,
        ask=fake_ask,
    )
    by_name = {item.name: item.status for item in items}
    assert by_name["Changelog queue"] == "FAIL"
    assert by_name["CI (ci.yml)"] == "FAIL"
    assert by_name["Rehearsal (release-rehearsal.yml)"] == "FAIL"
