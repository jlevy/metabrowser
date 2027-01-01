"""Path-aware pre-push gate invoked by Lefthook.

Runs the right verification gate for what is actually changing, failing closed to
the full ``make lint-check test`` whenever the pushed refs or diff cannot be read
cleanly or when pushing to ``refs/heads/main``.

Classes:
- ``docs-only``: every changed path (pushed commits plus working tree) is a
  documentation or tracker path. Runs Flowmark, codespell, public hygiene,
  conditional architecture/demo/supply-chain checks, and the documentation-validating
  pytest modules.
- ``code-non-browser`` / ``code-browser``: any non-doc path on a non-``main``
  branch. Browser-path detection is single-sourced from ``BROWSER_PATHS`` in
  ``devtools/ci_gate.py``. Runs ``make lint-check`` plus any directly changed
  non-Chrome/non-serial pytest modules (in parallel via xdist when multiple
  modules changed) and changed tryscript goldens, letting CI's sharded parallel
  matrix run the full suite instead of every local agent repeating a
  multi-minute full-suite run before CI. Explicit full local runs remain
  available through ``make test`` and ``make verify``.
- ``full`` (fail-closed): pushes to ``refs/heads/main``, non-branch refs (such
  as release tags), ref deletions, malformed hook input, or git diff failures.
  Runs ``make lint-check test``.
"""

from __future__ import annotations

import argparse
import fnmatch
import os
import re
import subprocess
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Final, Literal

from devtools.ci_gate import (
    BROWSER_PATHS,
    DOCS_ONLY_EXACT,
    DOCS_ONLY_EXCLUDED_EXACT,
    DOCS_ONLY_EXCLUDED_PREFIXES,
    DOCS_ONLY_PREFIXES,
    browser_reason,
    is_docs_only_path,
    is_macos_only_path,
)
from devtools.lint import DOC_SKIP_PARTS, repository_markdown

ROOT: Final = Path(__file__).resolve().parent.parent
# Kept in sync with metabrowser.git.process._REPO_PINNING_GIT_VARS (pinned by tests/test_pre_push.py).
GIT_PINNING_VARS: Final[frozenset[str]] = frozenset(
    {
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_COMMON_DIR",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_PREFIX",
        "GIT_NAMESPACE",
        "GIT_CEILING_DIRECTORIES",
    }
)
MAKEFILE_RELATIVE: Final = "Makefile"
GIT_TIMEOUT_S: Final = 30

# Re-exported from devtools.ci_gate so local pre-push and CI share one source of truth.
_SHARED_DOC_RULES: Final = (
    DOCS_ONLY_EXACT,
    DOCS_ONLY_PREFIXES,
    DOCS_ONLY_EXCLUDED_EXACT,
    DOCS_ONLY_EXCLUDED_PREFIXES,
    BROWSER_PATHS,
)

# Documentation-validating pytest modules run under the docs-only gate.
DOC_PYTEST_MODULES: Final[tuple[str, ...]] = (
    "tests/test_docs_discipline.py",
    "tests/test_user_guide_values.py",
    "tests/test_keymap.py",
    "tests/test_modified_keys.py",
    "tests/test_views_models_routes.py",
    "tests/test_design_vocabulary.py",
    "tests/test_skill_commands.py",
    "tests/test_installation_requirements.py",
    "tests/test_cli_help_topics.py",
    "tests/test_experiment_storage.py",
    "tests/test_public_hygiene.py",
)

_FLOWMARK_VERSION: Final = re.compile(r"^FLOWMARK_VERSION := (\S+)$", re.MULTILINE)
_FLOWMARK_EXCEPTION: Final = re.compile(r"^FLOWMARK_EXCEPTION := (\S+)$", re.MULTILINE)

GateClass = Literal["docs-only", "macos-only", "code-non-browser", "code-browser", "full"]


@dataclass(frozen=True, slots=True)
class PushRef:
    local_ref: str
    local_sha: str
    remote_ref: str
    remote_sha: str


@dataclass(frozen=True, slots=True)
class GatePlan:
    gate_class: GateClass
    reason: str
    changed_files: tuple[str, ...]
    browser_matches: tuple[tuple[str, str], ...]
    commands: tuple[tuple[str, ...], ...]


def _is_zero_sha(sha: str) -> bool:
    return len(sha) >= 40 and set(sha) == {"0"}


def _normalize_path(path: str) -> str:
    normalized = path.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized.lstrip("/")


def _clean_git_env() -> dict[str, str]:
    return {key: value for key, value in os.environ.items() if key not in GIT_PINNING_VARS}


def _run_git(root: Path, *args: str) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            check=False,
            timeout=GIT_TIMEOUT_S,
            env=_clean_git_env(),
        )
    except (OSError, subprocess.SubprocessError):
        return None


def parse_push_refs(stdin_text: str) -> tuple[list[PushRef], str | None]:
    """Parse git's ``pre-push`` stdin lines into ``PushRef`` records."""
    refs: list[PushRef] = []
    for raw_line in stdin_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) != 4:
            return [], f"malformed pre-push ref line: {raw_line!r}"
        refs.append(PushRef(parts[0], parts[1], parts[2], parts[3]))
    return refs, None


def load_browser_paths(_root: Path = ROOT) -> tuple[tuple[str, str], ...]:
    """Return the single-sourced ``BROWSER_PATHS`` table from ``devtools.ci_gate``."""
    return BROWSER_PATHS


def parse_porcelain_z(output: str) -> set[str]:
    """Parse ``git status --porcelain -z`` into repository-relative changed paths."""
    paths: set[str] = set()
    tokens = output.split("\0")
    index = 0
    while index < len(tokens):
        entry = tokens[index]
        index += 1
        if not entry:
            continue
        if len(entry) < 4 or entry[2] != " ":
            continue
        status = entry[:2]
        first_path = _normalize_path(entry[3:])
        if first_path:
            paths.add(first_path)
        # Renames and copies emit a second NUL-terminated path (the source path).
        if ("R" in status or "C" in status) and index < len(tokens):
            second_path = _normalize_path(tokens[index])
            if second_path:
                paths.add(second_path)
            index += 1
    return paths


def _merge_base_with_main(root: Path, target_sha: str) -> str | None:
    for candidate in ("origin/main", "main"):
        result = _run_git(root, "merge-base", candidate, target_sha)
        if result is not None and result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    return None


def _diff_name_only(root: Path, base_rev: str, head_rev: str) -> tuple[set[str] | None, str | None]:
    result = _run_git(root, "diff", "--name-only", "-z", base_rev, head_rev)
    if result is None or result.returncode != 0:
        detail = result.stderr.strip() if result is not None else "git could not be executed"
        return None, f"git diff {base_rev}..{head_rev} failed: {detail}"
    return {_normalize_path(name) for name in result.stdout.split("\0") if name}, None


def collect_changed_files(
    root: Path,
    refs: Sequence[PushRef],
) -> tuple[set[str] | None, str | None]:
    """Collect the union of pushed-commit changes and working-tree changes.

    Returns ``(paths, None)`` on success, or ``(None, fail_closed_reason)`` when
    the push must fail closed to the full gate.
    """
    changed: set[str] = set()
    if refs:
        for ref in refs:
            if ref.remote_ref == "refs/heads/main":
                return None, "push targets refs/heads/main"
            if not ref.remote_ref.startswith("refs/heads/"):
                return None, f"push targets non-branch ref {ref.remote_ref}"
            if _is_zero_sha(ref.local_sha):
                return None, f"deleting ref {ref.remote_ref} has no local commit to diff"
        for ref in refs:
            if _is_zero_sha(ref.remote_sha):
                base = _merge_base_with_main(root, ref.local_sha)
                if base is None:
                    return (
                        None,
                        f"could not determine merge-base with main for new branch {ref.remote_ref}",
                    )
            else:
                base = ref.remote_sha
            diff_paths, error = _diff_name_only(root, base, ref.local_sha)
            if error is not None or diff_paths is None:
                return None, error or "git diff failed"
            changed.update(diff_paths)
    else:
        symbolic = _run_git(root, "symbolic-ref", "-q", "HEAD")
        if symbolic is None:
            return None, "could not inspect current branch"
        if symbolic.returncode == 0 and symbolic.stdout.strip() == "refs/heads/main":
            return None, "current branch is refs/heads/main"
        base = _merge_base_with_main(root, "HEAD")
        if base is None:
            return None, "could not determine merge-base with main for HEAD"
        diff_paths, error = _diff_name_only(root, base, "HEAD")
        if error is not None or diff_paths is None:
            return None, error or "git diff failed"
        changed.update(diff_paths)

    status = _run_git(root, "status", "--porcelain", "-z", "-uall")
    if status is None or status.returncode != 0:
        detail = status.stderr.strip() if status is not None else "git could not be executed"
        return None, f"git status --porcelain failed: {detail}"
    changed.update(parse_porcelain_z(status.stdout))
    return changed, None


def flowmark_command(root: Path = ROOT) -> tuple[str, ...]:
    """Build the pinned ``flowmark-rs`` check command single-sourced from ``Makefile``."""
    makefile = (root / MAKEFILE_RELATIVE).read_text(encoding="utf-8")
    version = _FLOWMARK_VERSION.search(makefile)
    exception = _FLOWMARK_EXCEPTION.search(makefile)
    if version is None or exception is None:
        raise ValueError("FLOWMARK_VERSION or FLOWMARK_EXCEPTION missing from Makefile")
    return (
        "uvx",
        "--config-file",
        str(root / "uv.toml"),
        "--exclude-newer-package",
        f"flowmark-rs={exception.group(1)}",
        f"flowmark-rs@{version.group(1)}",
        "--auto",
        "--check",
        ".",
    )


def _codespell_targets(root: Path, changed_files: Sequence[str]) -> list[str]:
    targets = [
        path
        for path in changed_files
        if not DOC_SKIP_PARTS.intersection(PurePosixPath(path).parts) and (root / path).is_file()
    ]
    if targets:
        return targets
    if root.resolve() == ROOT.resolve():
        return repository_markdown()
    return sorted(
        path.relative_to(root).as_posix()
        for path in root.rglob("*.md")
        if path.is_file() and not DOC_SKIP_PARTS.intersection(path.relative_to(root).parts)
    )


def _docs_only_commands(
    root: Path,
    changed_files: Sequence[str],
) -> tuple[tuple[str, ...], ...]:
    python = sys.executable
    commands: list[tuple[str, ...]] = [flowmark_command(root)]

    spell_targets = _codespell_targets(root, changed_files)
    if spell_targets:
        commands.append(("codespell", *spell_targets))

    commands.append((python, "-m", "devtools.public_hygiene"))

    if any(PurePosixPath(path).name == "arch-parity-registry.md" for path in changed_files):
        commands.append((python, "-m", "devtools.check_parity"))

    if any(PurePosixPath(path).name == "arch-app-contract.md" for path in changed_files):
        commands.append((python, "-m", "devtools.check_app_contract", "check"))

    if "SUPPLY-CHAIN-SECURITY.md" in changed_files:
        commands.append((python, "-m", "devtools.check_supply_chain"))

    if "apps/macos/README.md" in changed_files or "SUPPLY-CHAIN-SECURITY.md" in changed_files:
        commands.append(
            (
                python,
                "-m",
                "pytest",
                "-q",
                "-k",
                "not test_release_logic",
                "tests/test_macos_release_scripts.py",
            )
        )

    if "README.md" in changed_files or any(
        path.startswith("docs/demos/") for path in changed_files
    ):
        commands.append(("make", "demo-check"))

    commands.append(
        (
            python,
            "-m",
            "pytest",
            "-q",
            "-n",
            "4",
            "--dist",
            "loadfile",
            "--max-worker-restart=0",
            *DOC_PYTEST_MODULES,
        )
    )
    return tuple(commands)


def _macos_only_commands(
    root: Path,
    changed_files: Sequence[str],
) -> tuple[tuple[str, ...], ...]:
    """Fast local pre-push gate for native macOS app changes (plus optional docs)."""
    python = sys.executable
    commands: list[tuple[str, ...]] = []
    changed_docs = [path for path in changed_files if path.endswith(".md")]
    if changed_docs:
        commands.append(flowmark_command(root))
        spell_targets = _codespell_targets(root, changed_docs)
        if spell_targets:
            commands.append(("codespell", *spell_targets))

    commands.append((python, "-m", "devtools.public_hygiene"))
    commands.append((python, "-m", "devtools.check_app_contract", "check"))
    commands.append((python, "-m", "pytest", "-q", "tests/test_macos_app_pins.py"))

    if (
        any(path.startswith("apps/macos/scripts/") for path in changed_files)
        or "apps/macos/README.md" in changed_files
        or "SUPPLY-CHAIN-SECURITY.md" in changed_files
    ):
        commands.append((python, "-m", "pytest", "-q", "tests/test_macos_release_scripts.py"))

    if any(path.startswith("apps/macos/webkit-gate/") for path in changed_files):
        commands.append(
            ("npx", "--no-install", "tsc", "--noEmit", "-p", "apps/macos/webkit-gate/tsconfig.json")
        )
        commands.append(
            (
                "npx",
                "--no-install",
                "biome",
                "ci",
                "--error-on-warnings",
                "apps/macos/webkit-gate",
            )
        )

    if "README.md" in changed_files or any(
        path.startswith("docs/demos/") for path in changed_files
    ):
        commands.append(("make", "demo-check"))

    if changed_docs:
        commands.append(
            (
                python,
                "-m",
                "pytest",
                "-q",
                "-n",
                "4",
                "--dist",
                "loadfile",
                "--max-worker-restart=0",
                *DOC_PYTEST_MODULES,
            )
        )
    return tuple(commands)


def _code_branch_commands(
    root: Path,
    changed_files: Sequence[str],
) -> tuple[tuple[str, ...], ...]:
    """Fast feature-branch gate: lint-check plus any directly changed unit tests and goldens."""
    python = sys.executable
    commands: list[tuple[str, ...]] = [("make", "lint-check")]

    changed_tests = [
        path
        for path in changed_files
        if fnmatch.fnmatchcase(path, "tests/test_*.py") and (root / path).is_file()
    ]
    if changed_tests:
        xdist = (
            ("-n", "4", "--dist", "loadfile", "--max-worker-restart=0")
            if len(changed_tests) >= 2
            else ()
        )
        commands.append(
            (
                python,
                "-m",
                "pytest",
                "-q",
                "-m",
                "not serial and not chrome",
                *xdist,
                *changed_tests,
            )
        )

    changed_goldens = [
        path
        for path in changed_files
        if fnmatch.fnmatchcase(path, "tests/golden/*.tryscript.md") and (root / path).is_file()
    ]
    if changed_goldens:
        commands.append(
            (
                python,
                "-m",
                "devtools.run_goldens",
                "--jobs",
                "4",
                *changed_goldens,
                "--",
                str(root / "devtools" / "tryscript.sh"),
                "run",
            )
        )

    return tuple(commands)


def _full_plan(reason: str) -> GatePlan:
    return GatePlan(
        gate_class="full",
        reason=reason,
        changed_files=(),
        browser_matches=(),
        commands=(("make", "lint-check", "test"),),
    )


def plan_gate(
    root: Path,
    refs: Sequence[PushRef],
    *,
    parse_error: str | None = None,
) -> GatePlan:
    """Decide which pre-push gate class and commands to run."""
    if parse_error is not None:
        return _full_plan(parse_error)

    changed, fail_closed_reason = collect_changed_files(root, refs)
    if fail_closed_reason is not None or changed is None:
        return _full_plan(fail_closed_reason or "could not determine changed files")

    sorted_changed = tuple(sorted(changed))
    if all(is_docs_only_path(path) for path in sorted_changed):
        try:
            commands = _docs_only_commands(root, sorted_changed)
        except (OSError, ValueError) as exc:
            return _full_plan(f"could not build docs-only gate: {exc}")
        reason = (
            "no changed files; running docs-only sanity gate"
            if not sorted_changed
            else f"{len(sorted_changed)} changed doc file(s)"
        )
        return GatePlan(
            gate_class="docs-only",
            reason=reason,
            changed_files=sorted_changed,
            browser_matches=(),
            commands=commands,
        )

    if all(is_macos_only_path(path) or is_docs_only_path(path) for path in sorted_changed):
        try:
            commands = _macos_only_commands(root, sorted_changed)
        except (OSError, ValueError) as exc:
            return _full_plan(f"could not build macos-only gate: {exc}")
        return GatePlan(
            gate_class="macos-only",
            reason=(
                f"{len(sorted_changed)} macOS/doc path(s) changed "
                "(full native build runs in macos-app.yml; use `make macos-test` locally)"
            ),
            changed_files=sorted_changed,
            browser_matches=(),
            commands=commands,
        )

    try:
        patterns = load_browser_paths(root)
    except (OSError, ValueError) as exc:
        return _full_plan(f"could not read BROWSER_PATHS: {exc}")

    matches = tuple(
        (path, reason)
        for path in sorted_changed
        if (reason := browser_reason(path, root=root, patterns=patterns)) is not None
    )
    commands = _code_branch_commands(root, sorted_changed)
    if matches:
        return GatePlan(
            gate_class="code-browser",
            reason=(
                f"{len(matches)} browser path(s) changed "
                "(full test and Chrome tiers run in CI; use `make test` / `make verify` locally)"
            ),
            changed_files=sorted_changed,
            browser_matches=matches,
            commands=commands,
        )
    return GatePlan(
        gate_class="code-non-browser",
        reason=(
            f"{len(sorted_changed)} non-browser code path(s) changed "
            "(full test suite runs in CI; use `make test` / `make verify` locally)"
        ),
        changed_files=sorted_changed,
        browser_matches=(),
        commands=commands,
    )


def _format_command(command: Sequence[str]) -> str:
    if command and command[0] == sys.executable:
        return " ".join(["python", *command[1:]])
    return " ".join(command)


def execute_plan(plan: GatePlan, *, root: Path = ROOT, dry_run: bool = False) -> int:
    print(f"pre-push [{plan.gate_class}]: {plan.reason}", flush=True)
    if plan.browser_matches:
        preview = ", ".join(f"{path} ({why})" for path, why in plan.browser_matches[:5])
        extra = f" (+{len(plan.browser_matches) - 5} more)" if len(plan.browser_matches) > 5 else ""
        print(f"pre-push browser paths: {preview}{extra}", flush=True)

    started = time.monotonic()
    for command in plan.commands:
        print(f">> {_format_command(command)}", flush=True)
        if dry_run:
            continue
        completed = subprocess.run(command, cwd=root, check=False)
        if completed.returncode != 0:
            elapsed = time.monotonic() - started
            print(
                f"pre-push [{plan.gate_class}] failed (exit {completed.returncode}) "
                f"after {elapsed:.1f}s.",
                file=sys.stderr,
                flush=True,
            )
            return completed.returncode

    elapsed = time.monotonic() - started
    mode = "dry-run" if dry_run else "passed"
    print(f"pre-push [{plan.gate_class}] {mode} in {elapsed:.1f}s.", flush=True)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the path-aware Metabrowser pre-push gate.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the classified gate and planned commands without running them.",
    )
    args = parser.parse_args(argv)

    stdin_text = "" if sys.stdin.isatty() else sys.stdin.read()
    refs, parse_error = parse_push_refs(stdin_text)
    plan = plan_gate(
        ROOT,
        refs,
        parse_error=parse_error,
    )
    return execute_plan(plan, root=ROOT, dry_run=args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
