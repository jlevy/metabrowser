"""Tests for ``devtools/ci_gate.py``: path classification, shard plans, stack conflict check, and verdict."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from devtools import ci_gate
from devtools.ci_gate import (
    ADMITTED_GIT_SHARDS,
    CHROME_SHARDS_MAIN,
    CHROME_SHARDS_PR,
    GOLDENS_SHARDS_MAIN,
    GOLDENS_SHARDS_PR,
    UNIT_SHARDS_MAIN,
    UNIT_SHARDS_PR,
    admitted_git_reason,
    browser_reason,
    compute_macos_plan,
    compute_plan,
    evaluate_verdict,
    is_docs_only_path,
    is_macos_only_path,
    is_macos_release_script_only_path,
    wheel_bundled_docs,
)
from tests.required_tools import require_git

ROOT = Path(__file__).resolve().parents[1]
PYTHONS = ["3.12", "3.13", "3.14", "3.14t"]
PR_CHROME_PYTHON = "3.13"
ADMITTED_GITS = ["2.43.7", "2.50.1"]
PR_ADMITTED_GIT = "2.43.7"


def _git(repo: Path, *args: str) -> str:
    require_git()
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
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


def _write(repo: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def _make_repo(tmp_path: Path) -> tuple[Path, str]:
    """Create a bare origin + clone with minimal pyproject.toml and Makefile."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "--bare", "-q", str(origin))
    repo = tmp_path / "repo"
    _git(tmp_path, "clone", "-q", str(origin), str(repo))
    _git(repo, "checkout", "-qb", "main")
    _write(
        repo,
        {
            "pyproject.toml": (
                "[tool.hatch.build.targets.wheel.force-include]\n"
                '"docs/reference-cli.md" = "metabrowser/docs/reference-cli.md"\n'
            ),
            "Makefile": "ADMITTED_GIT_TESTS := tests/test_git_acquire.py \\\n\ttests/test_github_pulls.py\n",
            "README.md": "# Metabrowser\n",
            "docs/guide.md": "# Guide\n",
            "docs/reference-cli.md": "# CLI\n",
            "src/metabrowser/cli/main.py": "def main() -> None:\n    pass\n",
            "src/metabrowser/static/app.js": "console.log('v1');\n",
            "apps/macos/App.swift": "// swift\n",
        },
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "initial")
    _git(repo, "push", "-q", "-u", "origin", "main")
    return repo, _git(repo, "rev-parse", "HEAD")


def _make_pr_merge(repo: Path, changes: dict[str, str], *, branch: str = "feat") -> tuple[str, str]:
    """Commit *changes* on *branch* and create a merge commit matching GitHub's pull_request ref."""
    base_sha = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "-qb", branch)
    _write(repo, changes)
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", f"change on {branch}")
    head_sha = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "-q", "--detach", base_sha)
    _git(repo, "merge", "--no-ff", "--no-edit", head_sha)
    return base_sha, head_sha


# ── Path classifiers ───────────────────────────────────────────────────────────────


def test_real_wheel_bundled_docs_reads_pyproject() -> None:
    bundled = wheel_bundled_docs(ROOT)
    assert "docs/reference-cli.md" in bundled
    assert "docs/guide-installation.md" in bundled
    assert len(bundled) >= 15


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("docs/dev-workflow.md", True),
        ("README.md", True),
        ("CHANGELOG.md", True),
        ("explorations/perf/README.md", True),
        ("apps/macos/README.md", True),
        ("apps/macos/release-notes/0.3.1.md", True),
        ("apps/macos/Sources/App.swift", False),
        ("apps/macos/scripts/notarize.sh", False),
        ("pyproject.toml", False),
        ("tests/golden/cli-doctor.tryscript.md", False),
        ("src/metabrowser/cli/main.py", False),
    ],
)
def test_docs_only_classifier(path: str, expected: bool) -> None:
    assert is_docs_only_path(path) is expected


def test_macos_only_classifier() -> None:
    assert is_macos_only_path("apps/macos/Sources/App.swift") is True
    assert is_macos_only_path("apps/macos/PUBLISHED_RELEASE.json") is False
    assert is_macos_only_path("src/metabrowser/server.py") is False


def test_browser_and_admitted_git_reasons() -> None:
    assert browser_reason("src/metabrowser/static/app.js", root=ROOT) is not None
    assert browser_reason("src/metabrowser/cli/entrypoint.py", root=ROOT) is None
    assert browser_reason("tests/golden/cli-doctor.tryscript.md", root=ROOT) is None
    assert browser_reason("tests/test_view_header_chrome.py", root=ROOT) is not None
    assert browser_reason("tests/test_docs_discipline.py", root=ROOT) is None
    assert browser_reason('"quoted/path.py"', root=ROOT) is not None

    assert admitted_git_reason("src/metabrowser/git/process.py", root=ROOT) is not None
    assert admitted_git_reason("src/metabrowser/cache/layout.py", root=ROOT) is not None
    assert admitted_git_reason("tests/test_github_pulls_cores.py", root=ROOT) is not None
    assert admitted_git_reason("src/metabrowser/cli/entrypoint.py", root=ROOT) is None
    assert admitted_git_reason("docs/dev-workflow.md", root=ROOT) is None


# ── PR and main plans ──────────────────────────────────────────────────────────────


def test_docs_only_pr_skips_heavy_tiers_and_runs_distribution_for_wheel_docs(
    tmp_path: Path,
) -> None:
    repo, _ = _make_repo(tmp_path / "plain")
    _, head = _make_pr_merge(repo, {"docs/guide.md": "# Updated\n"})
    plan = compute_plan(
        root=repo,
        event="pull_request",
        base="main",
        head_sha=head,
        before_sha="",
        pythons=PYTHONS,
        pr_chrome_python=PR_CHROME_PYTHON,
        admitted_gits=ADMITTED_GITS,
        pr_admitted_git=PR_ADMITTED_GIT,
    )
    assert plan.path == "docs-only"
    assert not plan.run_distribution
    assert not plan.run_demo
    assert not plan.run_unit
    assert not plan.run_goldens
    assert not plan.run_serial
    assert not plan.run_chrome
    assert not plan.run_admitted_git

    # Wheel-bundled doc + README triggers distribution and demo while keeping test tiers off.
    repo2, _ = _make_repo(tmp_path / "wheel-doc")
    _, head2 = _make_pr_merge(
        repo2,
        {"docs/reference-cli.md": "# Updated CLI\n", "README.md": "# Updated\n"},
    )
    plan2 = compute_plan(
        root=repo2,
        event="pull_request",
        base="main",
        head_sha=head2,
        before_sha="",
        pythons=PYTHONS,
        pr_chrome_python=PR_CHROME_PYTHON,
        admitted_gits=ADMITTED_GITS,
        pr_admitted_git=PR_ADMITTED_GIT,
    )
    assert plan2.path == "docs-only"
    assert plan2.run_distribution is True
    assert plan2.run_demo is True
    assert plan2.run_unit is False


def test_macos_only_pr_runs_only_lint_in_ci_yml(tmp_path: Path) -> None:
    repo, _ = _make_repo(tmp_path)
    _, head = _make_pr_merge(repo, {"apps/macos/App.swift": "// updated\n"})
    plan = compute_plan(
        root=repo,
        event="pull_request",
        base="main",
        head_sha=head,
        before_sha="",
        pythons=PYTHONS,
        pr_chrome_python=PR_CHROME_PYTHON,
        admitted_gits=ADMITTED_GITS,
        pr_admitted_git=PR_ADMITTED_GIT,
    )
    assert plan.path == "macos-only"
    assert not any(
        (
            plan.run_distribution,
            plan.run_demo,
            plan.run_unit,
            plan.run_goldens,
            plan.run_serial,
            plan.run_chrome,
            plan.run_admitted_git,
        )
    )


def test_code_pr_selects_chrome_and_admitted_git_conditionally(tmp_path: Path) -> None:
    # Non-browser, non-git code change skips both Chrome and admitted-git.
    repo1, _ = _make_repo(tmp_path / "plain-code")
    _, head1 = _make_pr_merge(
        repo1, {"src/metabrowser/cli/main.py": "def main() -> int:\n    return 0\n"}
    )
    plan1 = compute_plan(
        root=repo1,
        event="pull_request",
        base="main",
        head_sha=head1,
        before_sha="",
        pythons=PYTHONS,
        pr_chrome_python=PR_CHROME_PYTHON,
        admitted_gits=ADMITTED_GITS,
        pr_admitted_git=PR_ADMITTED_GIT,
    )
    assert plan1.path == "pull-request"
    assert plan1.pythons == (PR_CHROME_PYTHON,)
    assert len(plan1.unit_shards) == UNIT_SHARDS_PR
    assert len(plan1.goldens_shards) == GOLDENS_SHARDS_PR
    assert plan1.run_unit and plan1.run_goldens and plan1.run_serial
    assert plan1.run_chrome is False
    assert plan1.run_admitted_git is False

    # Browser + git change enables both on PR shards.
    repo2, _ = _make_repo(tmp_path / "browser-git")
    _, head2 = _make_pr_merge(
        repo2,
        {
            "src/metabrowser/static/app.js": "console.log('v2');\n",
            "tests/test_git_acquire.py": "def test_ok() -> None:\n    pass\n",
        },
    )
    plan2 = compute_plan(
        root=repo2,
        event="pull_request",
        base="main",
        head_sha=head2,
        before_sha="",
        pythons=PYTHONS,
        pr_chrome_python=PR_CHROME_PYTHON,
        admitted_gits=ADMITTED_GITS,
        pr_admitted_git=PR_ADMITTED_GIT,
    )
    assert plan2.run_chrome is True
    assert len(plan2.chrome_shards) == CHROME_SHARDS_PR
    assert plan2.run_admitted_git is True
    assert plan2.admitted_gits == (PR_ADMITTED_GIT,)
    assert len(plan2.admitted_git_shards) == ADMITTED_GIT_SHARDS


def test_main_push_runs_d1_matrix_and_docs_fast_path(tmp_path: Path) -> None:
    repo, initial = _make_repo(tmp_path)

    # Pure docs commit on main takes docs-only fast path.
    _write(repo, {"docs/guide.md": "# Main doc update\n"})
    _git(repo, "commit", "-qam", "docs update")
    doc_sha = _git(repo, "rev-parse", "HEAD")
    doc_plan = compute_plan(
        root=repo,
        event="push",
        base="",
        head_sha="",
        before_sha=initial,
        pythons=PYTHONS,
        pr_chrome_python=PR_CHROME_PYTHON,
        admitted_gits=ADMITTED_GITS,
        pr_admitted_git=PR_ADMITTED_GIT,
    )
    assert doc_plan.path == "docs-only"
    assert doc_plan.run_unit is False

    # Code commit on main runs full D1 main matrix (4-Python core, 3.13 Chrome, both Gits).
    _write(repo, {"src/metabrowser/cli/main.py": "def main() -> int:\n    return 1\n"})
    _git(repo, "commit", "-qam", "code update")
    code_plan = compute_plan(
        root=repo,
        event="push",
        base="",
        head_sha="",
        before_sha=doc_sha,
        pythons=PYTHONS,
        pr_chrome_python=PR_CHROME_PYTHON,
        admitted_gits=ADMITTED_GITS,
        pr_admitted_git=PR_ADMITTED_GIT,
    )
    assert code_plan.path == "main"
    assert code_plan.pythons == tuple(PYTHONS)
    assert code_plan.chrome_pythons == (PR_CHROME_PYTHON,)
    assert code_plan.admitted_gits == tuple(ADMITTED_GITS)
    assert len(code_plan.unit_shards) == UNIT_SHARDS_MAIN
    assert len(code_plan.goldens_shards) == GOLDENS_SHARDS_MAIN
    assert len(code_plan.chrome_shards) == CHROME_SHARDS_MAIN
    assert all(
        (
            code_plan.run_distribution,
            code_plan.run_demo,
            code_plan.run_unit,
            code_plan.run_goldens,
            code_plan.run_serial,
            code_plan.run_chrome,
            code_plan.run_admitted_git,
        )
    )

    # Missing/unreadable BEFORE_SHA fails closed to full main matrix even after a doc commit.
    _write(repo, {"docs/guide.md": "# Another doc\n"})
    _git(repo, "commit", "-qam", "another doc")
    fallback = compute_plan(
        root=repo,
        event="push",
        base="",
        head_sha="",
        before_sha="0" * 40,
        pythons=PYTHONS,
        pr_chrome_python=PR_CHROME_PYTHON,
        admitted_gits=ADMITTED_GITS,
        pr_admitted_git=PR_ADMITTED_GIT,
    )
    assert fallback.path == "main"
    assert fallback.run_chrome is True


def test_stacked_pr_detects_merge_conflict_with_main(tmp_path: Path) -> None:
    repo, _ = _make_repo(tmp_path)
    # Create base branch below stack.
    _git(repo, "checkout", "-qb", "stack-base")
    _write(repo, {"docs/guide.md": "# Base branch version\n"})
    _git(repo, "commit", "-qam", "stack base")
    base_sha = _git(repo, "rev-parse", "HEAD")

    # Create conflicting edit on the remote main branch.
    _git(repo, "checkout", "-q", "main")
    _write(repo, {"docs/guide.md": "# Main conflicting version\n"})
    _git(repo, "commit", "-qam", "main conflict")
    _git(repo, "push", "-q", "origin", "main")

    # Create top of stack on top of stack-base (without main).
    _git(repo, "checkout", "-q", base_sha)
    _, head_sha = _make_pr_merge(
        repo,
        {"docs/guide.md": "# Top conflicting version\n"},
        branch="stack-top",
    )
    plan = compute_plan(
        root=repo,
        event="pull_request",
        base="stack-base",
        head_sha=head_sha,
        before_sha="",
        pythons=PYTHONS,
        pr_chrome_python=PR_CHROME_PYTHON,
        admitted_gits=ADMITTED_GITS,
        pr_admitted_git=PR_ADMITTED_GIT,
    )
    assert plan.conflict == "conflict"
    assert "docs/guide.md" in plan.summary


def test_invalid_python_or_git_selection_fails_closed(tmp_path: Path) -> None:
    repo, _ = _make_repo(tmp_path)
    with pytest.raises(ValueError, match="PR_CHROME_PYTHON"):
        compute_plan(
            root=repo,
            event="push",
            base="",
            head_sha="",
            before_sha="",
            pythons=PYTHONS,
            pr_chrome_python="3.11",
            admitted_gits=ADMITTED_GITS,
            pr_admitted_git=PR_ADMITTED_GIT,
        )
    with pytest.raises(ValueError, match="PR_ADMITTED_GIT"):
        compute_plan(
            root=repo,
            event="push",
            base="",
            head_sha="",
            before_sha="",
            pythons=PYTHONS,
            pr_chrome_python=PR_CHROME_PYTHON,
            admitted_gits=ADMITTED_GITS,
            pr_admitted_git="2.40.0",
        )


# ── Verdict (ci-ok) ────────────────────────────────────────────────────────────────


def _all_jobs(overrides: dict[str, str] | None = None) -> str:
    results = {
        name: {"result": "success"}
        for name in (*ci_gate.ALWAYS_REQUIRED_JOBS, *ci_gate.CONDITIONAL_JOBS)
    }
    for name, value in (overrides or {}).items():
        results[name] = {"result": value}
    return json.dumps(results)


def _all_flags(overrides: dict[str, str] | None = None) -> dict[str, str]:
    flags = dict.fromkeys(ci_gate.CONDITIONAL_JOBS, "true")
    flags.update(overrides or {})
    return flags


def test_verdict_passes_when_all_required_jobs_succeed_and_planned_skips_match() -> None:
    status, lines, _ = evaluate_verdict(
        _all_jobs({"chrome": "skipped", "admitted-git": "skipped"}),
        run_flags=_all_flags({"chrome": "false", "admitted-git": "false"}),
        conflict="none",
    )
    assert status == 0
    assert any("chrome skipped" in line for line in lines)
    assert any("admitted-git skipped" in line for line in lines)
    assert lines[-1] == "Every job this run needs succeeded."


def test_verdict_rejects_unplanned_skip_missing_job_failure_and_conflict() -> None:
    # Unplanned skip of chrome fails.
    status1, lines1, _ = evaluate_verdict(
        _all_jobs({"chrome": "skipped"}),
        run_flags=_all_flags(),
        conflict="none",
    )
    assert status1 == 1
    assert any("chrome (skipped)" in line for line in lines1)

    # Lint can never be skipped even if someone tries to pass a flag.
    status2, lines2, _ = evaluate_verdict(
        _all_jobs({"lint": "skipped"}),
        run_flags=_all_flags({"lint": "false"}),
        conflict="none",
    )
    assert status2 == 1
    assert any("lint (skipped)" in line for line in lines2)

    # Conflict fails even if every job succeeded.
    status3, lines3, _ = evaluate_verdict(
        _all_jobs(),
        run_flags=_all_flags(),
        conflict="conflict",
    )
    assert status3 == 1
    assert any("conflicts with main" in line for line in lines3)

    # Missing job from RESULTS fails.
    partial = json.loads(_all_jobs())
    del partial["serial"]
    status4, lines4, _ = evaluate_verdict(
        json.dumps(partial),
        run_flags=_all_flags(),
        conflict="none",
    )
    assert status4 == 1
    assert any("serial (missing)" in line for line in lines4)


# ── macOS app workflow planner ────────────────────────────────────────────────────


def test_macos_plan_selects_scripts_only_for_release_script_prs_and_fails_closed(
    tmp_path: Path,
) -> None:
    assert is_macos_release_script_only_path("apps/macos/scripts/notarize.sh") is True
    assert is_macos_release_script_only_path("apps/macos/scripts/fixtures/x.json") is True
    assert is_macos_release_script_only_path("apps/macos/scripts/build-app.sh") is False
    assert is_macos_release_script_only_path("apps/macos/Sources/App.swift") is False

    # Pure release-script + doc PR -> fast scripts-only mode.
    repo_scripts, _ = _make_repo(tmp_path / "scripts-pr")
    _make_pr_merge(
        repo_scripts,
        {
            "apps/macos/scripts/ci-release-draft.sh": "#!/usr/bin/env bash\n",
            "apps/macos/README.md": "# macOS\n",
        },
        branch="fix-script",
    )
    assert compute_macos_plan(root=repo_scripts, event="pull_request").mode == "scripts-only"
    # Non-PR events always run full verification even when only a script changed.
    assert compute_macos_plan(root=repo_scripts, event="push").mode == "full"
    assert compute_macos_plan(root=repo_scripts, event="workflow_dispatch").mode == "full"

    # Packaging script not in allowlist -> fails closed to full.
    repo_build, _ = _make_repo(tmp_path / "build-script-pr")
    _make_pr_merge(
        repo_build,
        {"apps/macos/scripts/build-app.sh": "#!/usr/bin/env bash\n"},
        branch="fix-build",
    )
    assert compute_macos_plan(root=repo_build, event="pull_request").mode == "full"

    # Swift source change -> full.
    repo_swift, _ = _make_repo(tmp_path / "swift-pr")
    _make_pr_merge(
        repo_swift,
        {"apps/macos/Sources/App.swift": "// updated\n"},
        branch="fix-swift",
    )
    assert compute_macos_plan(root=repo_swift, event="pull_request").mode == "full"

    # Unreadable non-merge PR commit -> fails closed to full.
    repo_nonmerge, _ = _make_repo(tmp_path / "nonmerge")
    assert compute_macos_plan(root=repo_nonmerge, event="pull_request").mode == "full"
