"""Tests for the path-aware pre-push gate (``devtools/pre_push.py``)."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from devtools import pre_push
from devtools.ci_gate import BROWSER_PATHS
from devtools.pre_push import (
    DOC_PYTEST_MODULES,
    GIT_PINNING_VARS,
    PushRef,
    browser_reason,
    flowmark_command,
    is_docs_only_path,
    load_browser_paths,
    parse_porcelain_z,
    parse_push_refs,
    plan_gate,
)
from metabrowser.git.process import _REPO_PINNING_GIT_VARS
from tests.required_tools import require_git
from tests.suite_tiers import CHROME_FIXTURE

ROOT = Path(__file__).resolve().parents[1]
ZERO_SHA = "0" * 40


def _git(repo: Path, *args: str) -> str:
    require_git()
    env = {key: value for key, value in os.environ.items() if key not in _REPO_PINNING_GIT_VARS}
    env.update(
        {
            "GIT_AUTHOR_NAME": "Fixture Author",
            "GIT_AUTHOR_EMAIL": "author@example.invalid",
            "GIT_COMMITTER_NAME": "Fixture Author",
            "GIT_COMMITTER_EMAIL": "author@example.invalid",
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


def _init_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    # Copy real Makefile so single-sourced Flowmark version parsing runs on the real file.
    shutil.copyfile(ROOT / "Makefile", repo / "Makefile")
    _write(
        repo,
        {
            "README.md": "# Repo\n",
            "docs/guide.md": "# Guide\n",
            "src/metabrowser/cli/main.py": "def main() -> None:\n    pass\n",
            "src/metabrowser/static/app.js": "console.log('hi');\n",
        },
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "initial")
    return repo


def _command_strings(plan: pre_push.GatePlan) -> list[str]:
    return [" ".join(cmd) for cmd in plan.commands]


# ── Single-source invariants ─────────────────────────────────────────


def test_git_pinning_vars_match_production_list() -> None:
    assert frozenset(_REPO_PINNING_GIT_VARS) == GIT_PINNING_VARS


def test_all_doc_pytest_modules_exist() -> None:
    missing = [module for module in DOC_PYTEST_MODULES if not (ROOT / module).is_file()]
    assert missing == []


def test_flowmark_command_parses_makefile() -> None:
    cmd = flowmark_command(ROOT)
    assert cmd[0] == "uvx"
    assert any(part.startswith("flowmark-rs@") for part in cmd)
    assert cmd[-3:] == ("--auto", "--check", ".")


def test_browser_paths_are_single_sourced_from_ci_gate() -> None:
    patterns = load_browser_paths(ROOT)
    assert patterns == BROWSER_PATHS
    pattern_names = [pattern for pattern, _reason in patterns]
    assert "src/metabrowser/static/*" in pattern_names
    assert "src/metabrowser/builtin_plugins/*" in pattern_names
    assert "Makefile" in pattern_names
    assert "pyproject.toml" in pattern_names
    assert "tests/*" in pattern_names

    assert browser_reason("src/metabrowser/static/app.js", root=ROOT) is not None
    assert browser_reason("src/metabrowser/cli/entrypoint.py", root=ROOT) is None
    assert browser_reason("tests/golden/cli-doctor.tryscript.md", root=ROOT) is None
    assert browser_reason("tests/test_view_header_chrome.py", root=ROOT) is not None
    assert browser_reason("tests/test_docs_discipline.py", root=ROOT) is None


# ── Pure parsers and classifiers ─────────────────────────────────────


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("docs/dev-workflow.md", True),
        ("docs/project/architecture/arch-parity-registry.md", True),
        ("README.md", True),
        ("AGENTS.md", True),
        ("CLAUDE.md", True),
        ("CHANGELOG.md", True),
        ("SUPPLY-CHAIN-SECURITY.md", True),
        ("explorations/performance-loop/README.md", True),
        ("explorations/README.md", True),
        ("apps/macos/README.md", True),
        ("apps/macos/release-notes/0.3.1.md", True),
        (".tbd/data-sync/issues/is-1.md", True),
        ("explorations/performance-loop/run.py", False),
        ("tests/golden/cli-doctor.tryscript.md", False),
        ("pyproject.toml", False),
        ("Makefile", False),
        ("src/metabrowser/server.py", False),
        ("devtools/pre_push.py", False),
        ("apps/macos/Sources/App.swift", False),
        ("apps/macos/scripts/notarize.sh", False),
    ],
)
def test_is_docs_only_path(path: str, expected: bool) -> None:
    assert is_docs_only_path(path) is expected


def test_parse_push_refs_handles_valid_and_malformed_lines() -> None:
    sha_a = "a" * 40
    sha_b = "b" * 40
    refs, err = parse_push_refs(f"\nrefs/heads/feat {sha_a} refs/heads/feat {sha_b}\n")
    assert err is None
    assert refs == [PushRef("refs/heads/feat", sha_a, "refs/heads/feat", sha_b)]

    refs, err = parse_push_refs("refs/heads/feat only_two_cols\n")
    assert refs == []
    assert err is not None and "malformed" in err


def test_parse_porcelain_z_handles_renames_and_untracked() -> None:
    raw = " M docs/a.md\0?? docs/new file.md\0R  docs/new.md\0src/old.py\0"
    assert parse_porcelain_z(raw) == {"docs/a.md", "docs/new file.md", "docs/new.md", "src/old.py"}


# ── End-to-end gate classification on real git repos ─────────────────


def test_docs_only_new_branch_runs_fast_doc_gate(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    _git(repo, "checkout", "-qb", "docs/tweak")
    _write(repo, {"docs/guide.md": "# Guide\n\nUpdated.\n"})
    _git(repo, "commit", "-qam", "update guide")
    head = _git(repo, "rev-parse", "HEAD")

    plan = plan_gate(
        repo,
        [PushRef("refs/heads/docs/tweak", head, "refs/heads/docs/tweak", ZERO_SHA)],
    )

    assert plan.gate_class == "docs-only"
    assert plan.changed_files == ("docs/guide.md",)
    rendered = _command_strings(plan)
    assert any("flowmark-rs@" in cmd for cmd in rendered)
    assert any(cmd == "codespell docs/guide.md" for cmd in rendered)
    assert any("devtools.public_hygiene" in cmd for cmd in rendered)
    assert any("pytest" in cmd and "tests/test_docs_discipline.py" in cmd for cmd in rendered)
    # Conditional checks should NOT run for an ordinary guide edit.
    assert not any("devtools.check_parity" in cmd for cmd in rendered)
    assert not any("devtools.check_app_contract" in cmd for cmd in rendered)
    assert not any("devtools.check_supply_chain" in cmd for cmd in rendered)
    assert not any("make demo-check" in cmd for cmd in rendered)


@pytest.mark.parametrize(
    ("doc_path", "expected_marker"),
    [
        ("docs/project/architecture/arch-parity-registry.md", "devtools.check_parity"),
        ("docs/project/architecture/arch-app-contract.md", "devtools.check_app_contract"),
        ("SUPPLY-CHAIN-SECURITY.md", "devtools.check_supply_chain"),
        ("README.md", "make demo-check"),
        ("docs/demos/quick.md", "make demo-check"),
    ],
)
def test_docs_only_conditional_checks(tmp_path: Path, doc_path: str, expected_marker: str) -> None:
    repo = _init_repo(tmp_path)
    _git(repo, "checkout", "-qb", "docs/cond")
    _write(repo, {doc_path: "# Updated\n"})
    _git(repo, "add", doc_path)
    _git(repo, "commit", "-qm", "update doc")
    head = _git(repo, "rev-parse", "HEAD")

    plan = plan_gate(
        repo,
        [PushRef("refs/heads/docs/cond", head, "refs/heads/docs/cond", ZERO_SHA)],
    )

    assert plan.gate_class == "docs-only"
    assert any(expected_marker in cmd for cmd in _command_strings(plan))


def test_empty_change_set_still_runs_docs_only_sanity_gate(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    _git(repo, "checkout", "-qb", "feat/noop")
    head = _git(repo, "rev-parse", "HEAD")

    plan = plan_gate(
        repo,
        [PushRef("refs/heads/feat/noop", head, "refs/heads/feat/noop", head)],
    )

    assert plan.gate_class == "docs-only"
    assert plan.changed_files == ()
    assert any("devtools.public_hygiene" in cmd for cmd in _command_strings(plan))


def test_dirty_working_tree_escalates_docs_commit_to_code(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    _git(repo, "checkout", "-qb", "docs/plus-dirty")
    _write(repo, {"docs/guide.md": "# Guide\n\nCommitted.\n"})
    _git(repo, "commit", "-qam", "commit doc")
    head = _git(repo, "rev-parse", "HEAD")

    # Dirty non-browser Python file escalates to code-non-browser (lint-check; full suite runs in CI).
    _write(repo, {"src/metabrowser/cli/main.py": "def main() -> None:\n    return None\n"})
    plan = plan_gate(
        repo,
        [PushRef("refs/heads/docs/plus-dirty", head, "refs/heads/docs/plus-dirty", ZERO_SHA)],
    )
    assert plan.gate_class == "code-non-browser"
    assert plan.commands == (("make", "lint-check"),)

    # Dirty browser asset escalates further to code-browser.
    _write(repo, {"src/metabrowser/static/app.js": "console.log('changed');\n"})
    plan = plan_gate(
        repo,
        [PushRef("refs/heads/docs/plus-dirty", head, "refs/heads/docs/plus-dirty", ZERO_SHA)],
    )
    assert plan.gate_class == "code-browser"
    assert any(path == "src/metabrowser/static/app.js" for path, _ in plan.browser_matches)
    assert plan.commands == (("make", "lint-check"),)


def test_code_non_browser_and_code_browser_test_modules(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    _git(repo, "checkout", "-qb", "feat/tests")
    base = _git(repo, "rev-parse", "HEAD")
    _write(repo, {"tests/test_plain_unit.py": "def test_ok() -> None:\n    assert True\n"})
    _git(repo, "add", "tests/test_plain_unit.py")
    _git(repo, "commit", "-qm", "add plain test")
    head1 = _git(repo, "rev-parse", "HEAD")

    plan1 = plan_gate(
        repo,
        [PushRef("refs/heads/feat/tests", head1, "refs/heads/feat/tests", base)],
    )
    assert plan1.gate_class == "code-non-browser"
    rendered1 = _command_strings(plan1)
    assert rendered1[0] == "make lint-check"
    assert any(
        "pytest -q -m not serial and not chrome tests/test_plain_unit.py" in cmd
        for cmd in rendered1
    )

    _write(
        repo,
        {
            "tests/test_nav_chrome.py": f"def test_ui({CHROME_FIXTURE}) -> None:\n    pass\n",
            "tests/golden/cli-demo.tryscript.md": "```console\n$ true\n```\n",
        },
    )
    _git(repo, "add", "tests/test_nav_chrome.py", "tests/golden/cli-demo.tryscript.md")
    _git(repo, "commit", "-qm", "add chrome test and golden")
    head2 = _git(repo, "rev-parse", "HEAD")

    plan2 = plan_gate(
        repo,
        [PushRef("refs/heads/feat/tests", head2, "refs/heads/feat/tests", head1)],
    )
    assert plan2.gate_class == "code-browser"
    assert plan2.browser_matches == (
        ("tests/test_nav_chrome.py", "a test module that asks for Chrome"),
    )
    rendered2 = _command_strings(plan2)
    assert rendered2[0] == "make lint-check"
    assert any("tests/test_nav_chrome.py" in cmd for cmd in rendered2)
    # Multiple changed unit test modules run under xdist to avoid long serial pushes.
    _write(
        repo,
        {
            "tests/test_plain_unit_a.py": "def test_a() -> None:\n    assert True\n",
            "tests/test_plain_unit_b.py": "def test_b() -> None:\n    assert True\n",
        },
    )
    _git(repo, "add", "tests/test_plain_unit_a.py", "tests/test_plain_unit_b.py")
    _git(repo, "commit", "-qm", "add two plain tests")
    head3 = _git(repo, "rev-parse", "HEAD")

    plan3 = plan_gate(
        repo,
        [PushRef("refs/heads/feat/tests", head3, "refs/heads/feat/tests", head2)],
    )
    assert plan3.gate_class == "code-non-browser"
    rendered3 = _command_strings(plan3)
    assert any("-n 4 --dist loadfile --max-worker-restart=0" in cmd for cmd in rendered3)


def test_fail_closed_cases_run_full_gate(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    main_head = _git(repo, "rev-parse", "HEAD")

    # 1. Direct CLI run while checked out on main -> full.
    on_main = plan_gate(repo, [])
    assert on_main.gate_class == "full"
    assert on_main.commands == (("make", "lint-check", "test"),)

    # Create a feature branch with only a doc edit.
    _git(repo, "checkout", "-qb", "docs/only")
    _write(repo, {"docs/guide.md": "# Changed\n"})
    _git(repo, "commit", "-qam", "doc change")
    feat_head = _git(repo, "rev-parse", "HEAD")

    # 2. Pushing to refs/heads/main -> full even for docs-only change.
    push_main = plan_gate(
        repo,
        [PushRef("refs/heads/docs/only", feat_head, "refs/heads/main", main_head)],
    )
    assert push_main.gate_class == "full"
    assert "refs/heads/main" in push_main.reason

    # 3. Pushing a tag -> full.
    push_tag = plan_gate(
        repo,
        [PushRef("refs/tags/v0.18.0", feat_head, "refs/tags/v0.18.0", ZERO_SHA)],
    )
    assert push_tag.gate_class == "full"

    # 4. Ref deletion -> full.
    delete_ref = plan_gate(
        repo,
        [PushRef("(delete)", ZERO_SHA, "refs/heads/docs/only", feat_head)],
    )
    assert delete_ref.gate_class == "full"

    # 5. Malformed stdin parse error -> full.
    bad_stdin = plan_gate(repo, [], parse_error="malformed pre-push ref line")
    assert bad_stdin.gate_class == "full"

    # 6. Unknown remote SHA causing git diff failure -> full.
    missing_sha = plan_gate(
        repo,
        [PushRef("refs/heads/docs/only", feat_head, "refs/heads/docs/only", "f" * 40)],
    )
    assert missing_sha.gate_class == "full"

    # 7. Missing Flowmark version on a docs-only change -> full.
    repo_broken = _init_repo(tmp_path / "broken-makefile")
    _write(repo_broken, {"Makefile": "# empty\n"})
    _git(repo_broken, "commit", "-qam", "break makefile")
    _git(repo_broken, "checkout", "-qb", "docs/broken")
    _write(repo_broken, {"docs/guide.md": "# Changed\n"})
    _git(repo_broken, "commit", "-qam", "doc change")
    broken_head = _git(repo_broken, "rev-parse", "HEAD")
    broken_plan = plan_gate(
        repo_broken,
        [PushRef("refs/heads/docs/broken", broken_head, "refs/heads/docs/broken", ZERO_SHA)],
    )
    assert broken_plan.gate_class == "full"
    assert "docs-only gate" in broken_plan.reason


def test_macos_docs_only_branch_runs_fast_doc_gate_with_runbook_pins(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    _git(repo, "checkout", "-qb", "docs/macos-notes")
    _write(
        repo,
        {
            "apps/macos/README.md": "# macOS App\n",
            "apps/macos/release-notes/0.3.1.md": "# Notes\n",
        },
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "update macOS docs")
    head = _git(repo, "rev-parse", "HEAD")

    plan = plan_gate(
        repo,
        [PushRef("refs/heads/docs/macos-notes", head, "refs/heads/docs/macos-notes", ZERO_SHA)],
    )
    assert plan.gate_class == "docs-only"
    cmds = _command_strings(plan)
    assert not any("make lint-check" in cmd for cmd in cmds)
    assert any(
        "tests/test_macos_release_scripts.py" in cmd and "-k not test_release_logic" in cmd
        for cmd in cmds
    )


def test_macos_only_branch_skips_python_basedpyright_and_runs_targeted_checks(
    tmp_path: Path,
) -> None:
    # 1. macOS release script + README -> macos-only with release-script tests and demo-check.
    repo_script = _init_repo(tmp_path / "script")
    _git(repo_script, "checkout", "-qb", "fix/macos-script")
    _write(
        repo_script,
        {
            "apps/macos/scripts/ci-release-draft.sh": "#!/usr/bin/env bash\n",
            "README.md": "# Updated\n",
        },
    )
    _git(repo_script, "add", ".")
    _git(repo_script, "commit", "-qm", "tweak macOS script and README")
    head_script = _git(repo_script, "rev-parse", "HEAD")
    plan_script = plan_gate(
        repo_script,
        [
            PushRef(
                "refs/heads/fix/macos-script", head_script, "refs/heads/fix/macos-script", ZERO_SHA
            )
        ],
    )
    assert plan_script.gate_class == "macos-only"
    cmds_script = _command_strings(plan_script)
    assert not any("make lint-check" in cmd for cmd in cmds_script)
    assert any("devtools.check_app_contract check" in cmd for cmd in cmds_script)
    assert any("tests/test_macos_app_pins.py" in cmd for cmd in cmds_script)
    assert any("tests/test_macos_release_scripts.py" in cmd for cmd in cmds_script)
    assert any("make demo-check" in cmd for cmd in cmds_script)

    # 2. Pure Swift + webkit-gate change -> macos-only with webkit-gate tsc/biome, no docs/script tests.
    repo_swift = _init_repo(tmp_path / "swift")
    _git(repo_swift, "checkout", "-qb", "feat/macos-swift")
    _write(
        repo_swift,
        {
            "apps/macos/Sources/App.swift": "// swift\n",
            "apps/macos/webkit-gate/run.mjs": "console.log('ok');\n",
        },
    )
    _git(repo_swift, "add", ".")
    _git(repo_swift, "commit", "-qm", "update Swift and webkit-gate")
    head_swift = _git(repo_swift, "rev-parse", "HEAD")
    plan_swift = plan_gate(
        repo_swift,
        [
            PushRef(
                "refs/heads/feat/macos-swift", head_swift, "refs/heads/feat/macos-swift", ZERO_SHA
            )
        ],
    )
    assert plan_swift.gate_class == "macos-only"
    cmds_swift = _command_strings(plan_swift)
    assert any("apps/macos/webkit-gate/tsconfig.json" in cmd for cmd in cmds_swift)
    assert any("biome ci" in cmd for cmd in cmds_swift)
    assert not any("tests/test_macos_release_scripts.py" in cmd for cmd in cmds_swift)
    assert not any("flowmark-rs" in cmd for cmd in cmds_swift)

    # 3. Mixed Swift + Python change -> falls back to code-non-browser (make lint-check).
    repo_mixed = _init_repo(tmp_path / "mixed")
    _git(repo_mixed, "checkout", "-qb", "feat/mixed")
    _write(
        repo_mixed,
        {
            "apps/macos/Sources/App.swift": "// swift\n",
            "src/metabrowser/cli/main.py": "def main() -> None:\n    return\n",
        },
    )
    _git(repo_mixed, "add", ".")
    _git(repo_mixed, "commit", "-qm", "mixed Swift and Python")
    head_mixed = _git(repo_mixed, "rev-parse", "HEAD")
    plan_mixed = plan_gate(
        repo_mixed,
        [PushRef("refs/heads/feat/mixed", head_mixed, "refs/heads/feat/mixed", ZERO_SHA)],
    )
    assert plan_mixed.gate_class == "code-non-browser"
    assert "make lint-check" in _command_strings(plan_mixed)
