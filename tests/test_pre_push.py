"""Tests for the path-aware pre-push gate (``devtools/pre_push.py``)."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from devtools import pre_push
from devtools.pre_push import (
    DOC_PYTEST_MODULES,
    GIT_PINNING_VARS,
    PushRef,
    browser_reason,
    flowmark_command,
    is_docs_only_path,
    load_browser_paths,
    parse_browser_paths,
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
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    # Copy real Makefile and devtools/ci_plan.sh so single-sourced parsers run on real files.
    (repo / "devtools").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / "Makefile", repo / "Makefile")
    shutil.copyfile(ROOT / "devtools" / "ci_plan.sh", repo / "devtools" / "ci_plan.sh")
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


def test_browser_paths_parse_real_ci_plan_and_agree_with_bash() -> None:
    patterns = load_browser_paths(ROOT)
    pattern_names = [pattern for pattern, _reason in patterns]
    assert "src/metabrowser/static/*" in pattern_names
    assert "src/metabrowser/builtin_plugins/*" in pattern_names
    assert "Makefile" in pattern_names
    assert "pyproject.toml" in pattern_names
    assert "tests/*" in pattern_names

    # Cross-check Python's browser_reason() against devtools/ci_plan.sh's bash browser_reason().
    # Source only the array + function definition from ci_plan.sh to avoid running main body.
    ci_plan_text = (ROOT / "devtools" / "ci_plan.sh").read_text(encoding="utf-8")
    start = ci_plan_text.index("BROWSER_PATHS=(")
    end = ci_plan_text.index('# Prints "<green|red>')
    snippet = ci_plan_text[start:end]

    probe_paths = [
        "src/metabrowser/static/app.js",
        "src/metabrowser/builtin_plugins/diff/static/index.js",
        "src/metabrowser/server.py",
        "src/metabrowser/cli/entrypoint.py",
        "Makefile",
        "pyproject.toml",
        "devtools/ci_plan.sh",
        "devtools/check_goldens.py",
        "docs/dev-workflow.md",
        "README.md",
        "tests/golden/cli-doctor.tryscript.md",
        "tests/conftest.py",
        "tests/dom/filter-session.js",
        "tests/test_check_goldens.py",
        "tests/test_view_header_chrome.py",
        "tests/test_docs_discipline.py",
    ]
    bash_script = (
        snippet + '\nfor p in "$@"; do printf "%s\\t%s\\n" "$p" "$(browser_reason "$p")"; done\n'
    )
    completed = subprocess.run(
        ["bash", "-c", bash_script, "_", *probe_paths],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    bash_results: dict[str, str | None] = {}
    for line in completed.stdout.splitlines():
        path, _, reason = line.partition("\t")
        bash_results[path] = reason or None

    for path in probe_paths:
        py_reason = browser_reason(path, root=ROOT, patterns=patterns)
        assert bool(py_reason) == bool(bash_results[path]), (
            f"mismatch for {path}: python={py_reason!r}, bash={bash_results[path]!r}"
        )


def test_parse_browser_paths_rejects_missing_or_empty_block() -> None:
    with pytest.raises(ValueError, match="not found"):
        parse_browser_paths("#!/usr/bin/env bash\necho hi\n")
    with pytest.raises(ValueError, match="empty"):
        parse_browser_paths("BROWSER_PATHS=(\n)\n")


# ── Pure parsers and classifiers ─────────────────────────────────────


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("docs/dev-workflow.md", True),
        ("docs/project/architecture/arch-parity-registry.md", True),
        ("README.md", True),
        ("AGENTS.md", True),
        ("CLAUDE.md", True),
        ("TODO.md", True),
        ("CHANGELOG.md", True),
        ("SUPPLY-CHAIN-SECURITY.md", True),
        ("changelog.d/mb-tyza.md", True),
        ("apps/macos/changelog.d/mb-1234.md", True),
        ("explorations/performance-loop/README.md", True),
        ("explorations/README.md", True),
        (".tbd/data-sync/issues/is-1.md", True),
        ("explorations/performance-loop/run.py", False),
        ("tests/golden/cli-doctor.tryscript.md", False),
        ("pyproject.toml", False),
        ("Makefile", False),
        ("src/metabrowser/server.py", False),
        ("devtools/pre_push.py", False),
        ("apps/macos/Sources/App.swift", False),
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
        changelog_base="main",
    )

    assert plan.gate_class == "docs-only"
    assert plan.changed_files == ("docs/guide.md",)
    rendered = _command_strings(plan)
    assert any("flowmark-rs@" in cmd for cmd in rendered)
    assert any(cmd == "codespell docs/guide.md" for cmd in rendered)
    assert any("devtools.public_hygiene" in cmd for cmd in rendered)
    assert any("devtools.changelog check --against main" in cmd for cmd in rendered)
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
        ("apps/macos/changelog.d/fix-menu.md", "devtools.check_app_contract"),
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
        changelog_base="main",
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
        changelog_base="main",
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
        changelog_base="main",
    )
    assert plan.gate_class == "code-non-browser"
    assert plan.commands == (("make", "lint-check"),)

    # Dirty browser asset escalates further to code-browser.
    _write(repo, {"src/metabrowser/static/app.js": "console.log('changed');\n"})
    plan = plan_gate(
        repo,
        [PushRef("refs/heads/docs/plus-dirty", head, "refs/heads/docs/plus-dirty", ZERO_SHA)],
        changelog_base="main",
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
        changelog_base="main",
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
        changelog_base="main",
    )
    assert plan2.gate_class == "code-browser"
    assert plan2.browser_matches == (
        ("tests/test_nav_chrome.py", "a test module that asks for Chrome"),
    )
    rendered2 = _command_strings(plan2)
    assert rendered2[0] == "make lint-check"
    assert any("tests/test_nav_chrome.py" in cmd for cmd in rendered2)
    assert any(
        "devtools.run_goldens" in cmd and "tests/golden/cli-demo.tryscript.md" in cmd
        for cmd in rendered2
    )


def test_fail_closed_cases_run_full_gate(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    main_head = _git(repo, "rev-parse", "HEAD")

    # 1. Direct CLI run while checked out on main -> full.
    on_main = plan_gate(repo, [], changelog_base="main")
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
        changelog_base="main",
    )
    assert push_main.gate_class == "full"
    assert "refs/heads/main" in push_main.reason

    # 3. Pushing a tag -> full.
    push_tag = plan_gate(
        repo,
        [PushRef("refs/tags/v0.18.0", feat_head, "refs/tags/v0.18.0", ZERO_SHA)],
        changelog_base="main",
    )
    assert push_tag.gate_class == "full"

    # 4. Ref deletion -> full.
    delete_ref = plan_gate(
        repo,
        [PushRef("(delete)", ZERO_SHA, "refs/heads/docs/only", feat_head)],
        changelog_base="main",
    )
    assert delete_ref.gate_class == "full"

    # 5. Malformed stdin parse error -> full.
    bad_stdin = plan_gate(repo, [], parse_error="malformed pre-push ref line")
    assert bad_stdin.gate_class == "full"

    # 6. Unknown remote SHA causing git diff failure -> full.
    missing_sha = plan_gate(
        repo,
        [PushRef("refs/heads/docs/only", feat_head, "refs/heads/docs/only", "f" * 40)],
        changelog_base="main",
    )
    assert missing_sha.gate_class == "full"

    # 7. Unparseable BROWSER_PATHS on a code change -> full.
    _write(repo, {"src/metabrowser/cli/main.py": "def main() -> None:\n    return\n"})
    _write(repo, {"devtools/ci_plan.sh": "#!/usr/bin/env bash\n"})
    broken_plan = plan_gate(
        repo,
        [PushRef("refs/heads/docs/only", feat_head, "refs/heads/docs/only", ZERO_SHA)],
        changelog_base="main",
    )
    assert broken_plan.gate_class == "full"
    assert "BROWSER_PATHS" in broken_plan.reason
