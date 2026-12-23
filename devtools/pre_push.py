"""Path-aware pre-push gate invoked by Lefthook.

Runs the right verification gate for what is actually changing, failing closed to
the full ``make lint-check test`` whenever the pushed refs or diff cannot be read
cleanly or when pushing to ``refs/heads/main``.

Classes:
- ``docs-only``: every changed path (pushed commits plus working tree) is a
  documentation or tracker path. Runs Flowmark, codespell, public hygiene,
  changelog validation, conditional architecture/demo/supply-chain checks, and
  the documentation-validating pytest modules.
- ``code-non-browser`` / ``code-browser``: any non-doc path on a non-``main``
  branch. Browser-path detection is single-sourced from ``BROWSER_PATHS`` in
  ``devtools/ci_plan.sh``. Runs ``make lint-check`` plus any directly changed
  non-Chrome/non-serial pytest modules and changed tryscript goldens, letting
  CI's sharded parallel matrix run the full suite instead of every local agent
  repeating a multi-minute full-suite run before CI. Explicit full local runs
  remain available through ``make test`` and ``make verify``.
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
CI_PLAN_RELATIVE: Final = "devtools/ci_plan.sh"
MAKEFILE_RELATIVE: Final = "Makefile"
GIT_TIMEOUT_S: Final = 30
DEFAULT_CHANGELOG_BASE: Final = "origin/main"

DOCS_ONLY_EXACT: Final[frozenset[str]] = frozenset(
    {
        "README.md",
        "AGENTS.md",
        "CLAUDE.md",
        "TODO.md",
        "CHANGELOG.md",
        "SUPPLY-CHAIN-SECURITY.md",
    }
)
DOCS_ONLY_PREFIXES: Final[tuple[str, ...]] = (
    "docs/",
    "changelog.d/",
    "apps/macos/changelog.d/",
    ".tbd/",
)
# Explicit exclusions checked even before the positive allowlist.
DOCS_ONLY_EXCLUDED_EXACT: Final[frozenset[str]] = frozenset({"pyproject.toml"})
DOCS_ONLY_EXCLUDED_PREFIXES: Final[tuple[str, ...]] = ("tests/golden/",)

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
    "tests/test_changelog.py",
)

_BROWSER_PATHS_BLOCK: Final = re.compile(
    r"^BROWSER_PATHS=\(\n(?P<body>.*?)^\)",
    re.MULTILINE | re.DOTALL,
)
_BROWSER_PATH_ENTRY: Final = re.compile(
    r"^\s*\$'(?P<pattern>(?:\\.|[^'\\])*?)\\t(?P<reason>(?:\\.|[^'\\])*?)'\s*$"
)
_CHROME_TEST_MARKER: Final = re.compile(r"chrome_profile|require_chrome")
_FLOWMARK_VERSION: Final = re.compile(r"^FLOWMARK_VERSION := (\S+)$", re.MULTILINE)
_FLOWMARK_EXCEPTION: Final = re.compile(r"^FLOWMARK_EXCEPTION := (\S+)$", re.MULTILINE)

GateClass = Literal["docs-only", "code-non-browser", "code-browser", "full"]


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


def parse_browser_paths(ci_plan_text: str) -> tuple[tuple[str, str], ...]:
    """Extract ``(pattern, reason)`` entries from ``BROWSER_PATHS`` in ``devtools/ci_plan.sh``."""
    block = _BROWSER_PATHS_BLOCK.search(ci_plan_text)
    if block is None:
        raise ValueError("BROWSER_PATHS array not found in devtools/ci_plan.sh")
    entries: list[tuple[str, str]] = []
    for line in block.group("body").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = _BROWSER_PATH_ENTRY.match(line)
        if match is None:
            raise ValueError(f"unrecognized BROWSER_PATHS entry: {line!r}")
        pattern = match.group("pattern").replace("\\'", "'")
        reason = match.group("reason").replace("\\'", "'")
        entries.append((pattern, reason))
    if not entries:
        raise ValueError("BROWSER_PATHS array in devtools/ci_plan.sh is empty")
    return tuple(entries)


def load_browser_paths(root: Path = ROOT) -> tuple[tuple[str, str], ...]:
    ci_plan_path = root / CI_PLAN_RELATIVE
    return parse_browser_paths(ci_plan_path.read_text(encoding="utf-8"))


def browser_reason(
    path: str,
    *,
    root: Path = ROOT,
    patterns: Sequence[tuple[str, str]] | None = None,
) -> str | None:
    """Mirror ``browser_reason`` in ``devtools/ci_plan.sh`` for one repository-relative path."""
    normalized = _normalize_path(path)
    if normalized.startswith("tests/golden/"):
        return None
    if fnmatch.fnmatchcase(normalized, "tests/test_*.py"):
        candidate = root / normalized
        text: str | None = None
        if candidate.is_file():
            try:
                text = candidate.read_text(encoding="utf-8", errors="replace")
            except OSError:
                return "a test module that could not be read"
        else:
            shown = _run_git(root, "show", f"HEAD:{normalized}")
            if shown is not None and shown.returncode == 0:
                text = shown.stdout
        if text is not None and _CHROME_TEST_MARKER.search(text) is not None:
            return "a test module that asks for Chrome"
        return None
    browser_patterns = load_browser_paths(root) if patterns is None else patterns
    for pattern, reason in browser_patterns:
        if fnmatch.fnmatchcase(normalized, pattern):
            return reason
    return None


def is_docs_only_path(path: str) -> bool:
    """Whether *path* belongs to the ``docs-only`` pre-push class."""
    normalized = _normalize_path(path)
    if not normalized:
        return True
    if normalized in DOCS_ONLY_EXCLUDED_EXACT or normalized.startswith(DOCS_ONLY_EXCLUDED_PREFIXES):
        return False
    if normalized in DOCS_ONLY_EXACT:
        return True
    if normalized.startswith(DOCS_ONLY_PREFIXES):
        return True
    posix = PurePosixPath(normalized)
    return len(posix.parts) >= 2 and posix.parts[0] == "explorations" and posix.name == "README.md"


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
    *,
    changelog_base: str,
) -> tuple[tuple[str, ...], ...]:
    python = sys.executable
    commands: list[tuple[str, ...]] = [flowmark_command(root)]

    spell_targets = _codespell_targets(root, changed_files)
    if spell_targets:
        commands.append(("codespell", *spell_targets))

    commands.append((python, "-m", "devtools.public_hygiene"))
    commands.append((python, "-m", "devtools.changelog", "check", "--against", changelog_base))

    if any(PurePosixPath(path).name == "arch-parity-registry.md" for path in changed_files):
        commands.append((python, "-m", "devtools.check_parity"))

    if any(
        PurePosixPath(path).name == "arch-app-contract.md"
        or path.startswith("apps/macos/changelog.d/")
        for path in changed_files
    ):
        commands.append(
            (python, "-m", "devtools.check_app_contract", "check", "--against", changelog_base)
        )

    if "SUPPLY-CHAIN-SECURITY.md" in changed_files:
        commands.append((python, "-m", "devtools.check_supply_chain"))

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
        commands.append(
            (
                python,
                "-m",
                "pytest",
                "-q",
                "-m",
                "not serial and not chrome",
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
    changelog_base: str = DEFAULT_CHANGELOG_BASE,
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
            commands = _docs_only_commands(root, sorted_changed, changelog_base=changelog_base)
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
    parser.add_argument(
        "--changelog-base",
        default=os.environ.get("CHANGELOG_BASE", DEFAULT_CHANGELOG_BASE),
        help="Base ref for changelog and app-contract checks.",
    )
    args = parser.parse_args(argv)

    stdin_text = "" if sys.stdin.isatty() else sys.stdin.read()
    refs, parse_error = parse_push_refs(stdin_text)
    plan = plan_gate(
        ROOT,
        refs,
        changelog_base=args.changelog_base,
        parse_error=parse_error,
    )
    return execute_plan(plan, root=ROOT, dry_run=args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
