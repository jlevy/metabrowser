"""Unified CI planner, path classifier, and ``ci-ok`` verdict.

Single-sources the path rules shared between ``.github/workflows/ci.yml`` (``plan`` and
``ci-ok``) and local ``devtools/pre_push.py``. Uses only the Python standard library so
the ``plan`` and ``ci-ok`` jobs run in seconds without installing project dependencies.

Design decisions (``docs/project/specs/done/plan-2026-12-23-fast-ci-and-release-engineering.md``):
- **D1:** A ``push`` to ``main`` runs ``unit``, ``goldens``, and ``serial`` on all four
  Python interpreters, ``chrome`` on ``PR_CHROME_PYTHON`` alone, and ``admitted-git`` on
  the two acquisition floors (``2.43.7`` and ``2.50.1``). Deeper matrices run in
  ``nightly.yml`` and ``_release-gate.yml``. Pure documentation or macOS-only merges
  take the fast path while still running ``distribution`` whenever a wheel-bundled help
  doc in ``pyproject.toml`` changes.
- **D2:** No GitHub Actions API polling for ``main``'s state and no ``main-red`` log
  scraping.
- **D3:** No ``stack-integration`` matrix; stacked PRs whose tested commit does not yet
  contain ``main`` run a fast ``git merge-tree`` conflict check in ``plan`` so conflicts
  fail ``ci-ok`` immediately.

    python3 -m devtools.ci_gate plan
    python3 -m devtools.ci_gate verdict
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Final, Literal, cast

ROOT: Final = Path(__file__).resolve().parents[1]
GIT_TIMEOUT_S: Final = 30
HEX_SHA: Final = re.compile(r"^[0-9a-f]{40}$")
ZERO_SHA: Final = "0" * 40
CHROME_TEST_MARKER: Final = re.compile(r"chrome_profile|require_chrome")
NAMED_PATHS: Final = 8

# Shard counts per tier, chosen from measured Phase 1 CI runs (pull request #1157, run 51436383297):
# - unit: 4 shards took 2m38s-3m19s on PR before splitting weights refreshed; 5 brings
#   routine PRs near ~2m.
# - goldens: decoupled from serial (~55s), 3 shards on PR finish ~1m35s.
# - main: across 18 pushes from 002cbb8ef through 2575a82ce, the slowest of two
#   shards per interpreter reached p90 9.8 min for unit and 4.9 min for goldens.
#   Both exceeded the 80% warning threshold, so split each tier three ways.
# - chrome: with shared warm Chrome per shard (1 launch/shard), 6 shards took 3m59s-4m53s;
#   8 shards on PR bring browser PRs near ~2m30s; 5 on main (1 Python) keep main lean.
# - admitted-git: 2 shards per release took 2m24s-3m49s on 2.43.7.
UNIT_SHARDS_MAIN: Final = 3
UNIT_SHARDS_PR: Final = 5
GOLDENS_SHARDS_MAIN: Final = 3
GOLDENS_SHARDS_PR: Final = 3
CHROME_SHARDS_MAIN: Final = 5
CHROME_SHARDS_PR: Final = 8
ADMITTED_GIT_SHARDS: Final = 2

DOCS_ONLY_EXACT: Final[frozenset[str]] = frozenset(
    {
        "README.md",
        "AGENTS.md",
        "CLAUDE.md",
        "CHANGELOG.md",
        "CONTRIBUTING.md",
        "NOTICE.md",
        "SECURITY.md",
        "SUPPLY-CHAIN-SECURITY.md",
    }
)
DOCS_ONLY_PREFIXES: Final[tuple[str, ...]] = (
    "docs/",
    ".tbd/",
)
DOCS_ONLY_EXCLUDED_EXACT: Final[frozenset[str]] = frozenset({"pyproject.toml"})
DOCS_ONLY_EXCLUDED_PREFIXES: Final[tuple[str, ...]] = ("tests/golden/",)

# Paths a change must touch for a pull request to run the Chrome tier: what a Chrome test
# can see in the browser, and what decides or runs the tier.
BROWSER_PATHS: Final[tuple[tuple[str, str], ...]] = (
    (
        "src/metabrowser/static/*",
        "the shell: the scripts, styles, and vendored libraries the browser loads",
    ),
    (
        "src/metabrowser/builtin_plugins/*",
        "built-in plugins: their manifests, renderers, and styles",
    ),
    (
        "src/metabrowser/server.py",
        "builds the shell page and writes METABROWSER_SETTINGS and the plugin manifest into it",
    ),
    ("src/metabrowser/settings.py", "what METABROWSER_SETTINGS carries"),
    ("src/metabrowser/keymap.py", "the reserved key table METABROWSER_SETTINGS carries"),
    (
        "src/metabrowser/capabilities.py",
        "the content-trust capabilities the client settings carry",
    ),
    (
        "src/metabrowser/source_kind_marks.py",
        "the glyphs the shell writes into its first paint",
    ),
    ("src/metabrowser/asset_stamps.py", "the addresses the shell loads its assets from"),
    ("src/metabrowser/encoded_assets.py", "how the shell's assets are served"),
    (
        "src/metabrowser/plugin_loader/*",
        "the plugin manifest the shell is configured from",
    ),
    ("src/metabrowser/plugin_paths.py", "which plugin directories are loaded"),
    ("package.json", "the Node packages the Chrome and DOM harnesses run on"),
    ("package-lock.json", "the Node packages the Chrome and DOM harnesses run on"),
    (
        "pyproject.toml",
        "the Python packages the server under Chrome runs on, and pytest's settings",
    ),
    ("uv.lock", "the Python packages the server under Chrome runs on"),
    (".github/workflows/ci.yml", "the workflow that runs the tier"),
    (".github/workflows/nightly.yml", "the soak that repeats the tier"),
    (".github/actions/setup-env/*", "the CI environment setup action"),
    ("Makefile", "the targets that run the tier"),
    ("devtools/ci_gate.py", "the CI planner and verdict"),
    ("devtools/shard_*", "the shard file selector and measured weights"),
    (
        "tests/*",
        "test support the Chrome tests share: fixtures, helpers, the DOM harness, and conftest",
    ),
)

# Paths a change must touch for a pull request to run admitted-git (minimum Git floor).
# Every code push to main runs admitted-git on both acquisition floors regardless.
ADMITTED_GIT_PATHS: Final[tuple[tuple[str, str], ...]] = (
    ("src/metabrowser/git/*", "Git subprocess execution and version floors"),
    ("src/metabrowser/cache/*", "repository cache layout, acquisition, and storage"),
    ("src/metabrowser/checkout*", "checkout overlay, store, and ref switching"),
    ("src/metabrowser/mirror*", "repository mirror acquisition and refresh"),
    ("src/metabrowser/github*", "GitHub repository and pull-request acquisition"),
    ("src/metabrowser/acquire*", "repository acquisition"),
    ("src/metabrowser/repo*", "repository session and mirror handling"),
    ("tests/fixtures/repository-cache/*", "Git version-gate and cache fixtures"),
    ("tests/admitted_git.py", "admitted-Git test helper"),
    ("tests/file_ages_git.py", "file-ages Git floor helper"),
    ("tests/suite_gates.py", "admitted-Git skip and floor enforcement"),
    ("tests/suite_tiers.py", "test tier classification"),
    ("tests/conftest.py", "shared pytest fixtures and Git hooks"),
    ("tests/*github*", "GitHub test support and fixtures"),
    ("tests/*checkout*", "checkout test support and fixtures"),
    ("tests/*cache*", "cache test support and fixtures"),
    ("tests/*git*", "Git test support and fixtures"),
    ("devtools/build_admitted_git.sh", "checksum-pinned Git source build"),
    ("devtools/ci_gate.py", "the CI planner and verdict"),
    ("devtools/shard_*", "the shard file selector and measured weights"),
    ("Makefile", "ADMITTED_GIT_TESTS and test-admitted-git target"),
    ("pyproject.toml", "Python dependencies and pytest settings"),
    ("uv.lock", "locked Python dependencies"),
    (".github/workflows/ci.yml", "the workflow that runs admitted-git"),
    (".github/actions/setup-env/*", "the CI environment setup action"),
)

CONDITIONAL_JOBS: Final[tuple[str, ...]] = (
    "distribution",
    "demo",
    "unit",
    "goldens",
    "serial",
    "chrome",
    "admitted-git",
)
ALWAYS_REQUIRED_JOBS: Final[tuple[str, ...]] = ("plan", "lint")

# Release/signing/CI scripts and fixtures under apps/macos/scripts/ that do not compile
# Swift sources or build app/DMG bundles and are tested directly by scripts/test-scripts.sh
# (and Linux tests/test_macos_release_scripts.py). Any script not listed here (such as
# build-app.sh, build-icon.sh, make-dmg.sh, release.sh, common.sh, swift-test.sh, or
# check-setup-flows.sh) fails closed to the full native macOS CI job.
MACOS_RELEASE_SCRIPT_ONLY_PATHS: Final[frozenset[str]] = frozenset(
    {
        "apps/macos/scripts/check-dmg.sh",
        "apps/macos/scripts/check-release.sh",
        "apps/macos/scripts/check-release-lib.sh",
        "apps/macos/scripts/check-signing.sh",
        "apps/macos/scripts/ci-keychain.sh",
        "apps/macos/scripts/ci-release-build.sh",
        "apps/macos/scripts/ci-release-check.sh",
        "apps/macos/scripts/ci-release-draft.sh",
        "apps/macos/scripts/ci-select-xcode.sh",
        "apps/macos/scripts/gatekeeper-lib.sh",
        "apps/macos/scripts/keychain-status.swift",
        "apps/macos/scripts/launch-release.sh",
        "apps/macos/scripts/notarize.sh",
        "apps/macos/scripts/notary-lib.sh",
        "apps/macos/scripts/quarantine.swift",
        "apps/macos/scripts/signing-lib.sh",
        "apps/macos/scripts/test-release-logic.sh",
        "apps/macos/scripts/test-scripts.sh",
    }
)
MACOS_RELEASE_SCRIPT_FIXTURES_PREFIX: Final = "apps/macos/scripts/fixtures/"

MacosPlanMode = Literal["scripts-only", "full"]


@dataclass(frozen=True, slots=True)
class MacosPlanResult:
    mode: MacosPlanMode
    summary: str

    def outputs(self) -> dict[str, str]:
        return {"mode": self.mode}


PlanPath = Literal["docs-only", "macos-only", "pull-request", "main"]
ConflictState = Literal["none", "contained", "clean", "conflict"]


@dataclass(frozen=True, slots=True)
class PlanResult:
    path: PlanPath
    pythons: tuple[str, ...]
    chrome_pythons: tuple[str, ...]
    admitted_gits: tuple[str, ...]
    unit_shards: tuple[str, ...]
    goldens_shards: tuple[str, ...]
    chrome_shards: tuple[str, ...]
    admitted_git_shards: tuple[str, ...]
    run_distribution: bool
    run_demo: bool
    run_unit: bool
    run_goldens: bool
    run_serial: bool
    run_chrome: bool
    run_admitted_git: bool
    conflict: ConflictState
    summary: str

    def outputs(self) -> dict[str, str]:
        return {
            "path": self.path,
            "pythons": json.dumps(list(self.pythons)),
            "chrome-pythons": json.dumps(list(self.chrome_pythons)),
            "admitted-gits": json.dumps(list(self.admitted_gits)),
            "unit-shards": json.dumps(list(self.unit_shards)),
            "goldens-shards": json.dumps(list(self.goldens_shards)),
            "chrome-shards": json.dumps(list(self.chrome_shards)),
            "admitted-git-shards": json.dumps(list(self.admitted_git_shards)),
            "run-distribution": _bool_str(self.run_distribution),
            "run-demo": _bool_str(self.run_demo),
            "run-unit": _bool_str(self.run_unit),
            "run-goldens": _bool_str(self.run_goldens),
            "run-serial": _bool_str(self.run_serial),
            "run-chrome": _bool_str(self.run_chrome),
            "run-admitted-git": _bool_str(self.run_admitted_git),
            "conflict": self.conflict,
        }


def _bool_str(value: bool) -> str:
    return "true" if value else "false"


def shards(count: int) -> tuple[str, ...]:
    """Return ``('1/N', ..., 'N/N')``."""
    return tuple(f"{index}/{count}" for index in range(1, count + 1))


def normalize_path(path: str) -> str:
    normalized = path.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized.lstrip("/")


def is_docs_only_path(path: str) -> bool:
    """Whether *path* belongs to the ``docs-only`` gate class."""
    normalized = normalize_path(path)
    if not normalized:
        return True
    if normalized in DOCS_ONLY_EXCLUDED_EXACT or normalized.startswith(DOCS_ONLY_EXCLUDED_PREFIXES):
        return False
    if normalized in DOCS_ONLY_EXACT:
        return True
    if normalized.startswith(DOCS_ONLY_PREFIXES):
        return True
    posix = PurePosixPath(normalized)
    if posix.parts[:2] == ("apps", "macos") and posix.suffix == ".md":
        return True
    return len(posix.parts) >= 2 and posix.parts[0] == "explorations" and posix.name == "README.md"


def is_macos_only_path(path: str) -> bool:
    """Whether *path* lives strictly under the native macOS app subtree.

    ``apps/macos/PUBLISHED_RELEASE.json`` is excluded: it is read by the website builder and
    verified by Python unit tests (``test_macos_app_pins.py``, ``test_website.py``), not
    by Xcode/Swift builds.
    """
    normalized = normalize_path(path)
    return (
        normalized.startswith("apps/macos/") and normalized != "apps/macos/PUBLISHED_RELEASE.json"
    )


def is_macos_release_script_only_path(path: str) -> bool:
    """Whether *path* is a macOS release/signing/CI script covered directly by test-scripts.sh."""
    normalized = normalize_path(path)
    return normalized in MACOS_RELEASE_SCRIPT_ONLY_PATHS or normalized.startswith(
        MACOS_RELEASE_SCRIPT_FIXTURES_PREFIX
    )


def compute_macos_plan(*, root: Path = ROOT, event: str) -> MacosPlanResult:
    """Choose ``scripts-only`` or ``full`` for ``.github/workflows/macos-app.yml``.

    Pushes to ``main``, ``workflow_dispatch`` (including release-check native CI evidence),
    and any PR touching Swift sources, resources, packaging scripts, stylesheets, or the
    app contract fail closed to ``full``. Pull requests touching only release/signing
    scripts (plus optional docs) run ``scripts-only`` (``apps/macos/scripts/test-scripts.sh``).
    """
    if event != "pull_request":
        summary = (
            "### macOS CI plan\n\n"
            f"- **Event:** `{event}`\n"
            "- **Mode:** `full` (non-PR events always run the complete native build, tests, and DMG checks)\n"
        )
        return MacosPlanResult(mode="full", summary=summary)

    changed, diff_note = _diff_paths_for_pr(root)
    if changed is None or not changed:
        reason = diff_note or "the pull request diff is empty"
        summary = (
            "### macOS CI plan\n\n"
            "- **Event:** `pull_request`\n"
            f"- **Mode:** `full` (fail-closed: {reason})\n"
        )
        return MacosPlanResult(mode="full", summary=summary)

    normalized = [normalize_path(path) for path in changed]
    script_paths = [path for path in normalized if is_macos_release_script_only_path(path)]
    if script_paths and all(
        is_macos_release_script_only_path(path) or is_docs_only_path(path) for path in normalized
    ):
        listed = ", ".join(f"`{path}`" for path in script_paths[:NAMED_PATHS])
        if len(script_paths) > NAMED_PATHS:
            listed += f", and {len(script_paths) - NAMED_PATHS} more"
        summary = (
            "### macOS CI plan\n\n"
            "- **Event:** `pull_request`\n"
            f"- **Mode:** `scripts-only` ({len(script_paths)} release/signing script path(s): {listed}; "
            "running `apps/macos/scripts/test-scripts.sh` without full Swift/WebKit/DMG build)\n"
        )
        return MacosPlanResult(mode="scripts-only", summary=summary)

    full_paths = [
        path
        for path in normalized
        if not is_macos_release_script_only_path(path) and not is_docs_only_path(path)
    ]
    listed = ", ".join(f"`{path}`" for path in full_paths[:NAMED_PATHS])
    if len(full_paths) > NAMED_PATHS:
        listed += f", and {len(full_paths) - NAMED_PATHS} more"
    summary = (
        "### macOS CI plan\n\n"
        "- **Event:** `pull_request`\n"
        f"- **Mode:** `full` ({len(full_paths)} native/app path(s): {listed})\n"
    )
    return MacosPlanResult(mode="full", summary=summary)


def wheel_bundled_docs(root: Path = ROOT) -> frozenset[str]:
    """Markdown files copied into the Python wheel by ``pyproject.toml``."""
    pyproject = root / "pyproject.toml"
    if not pyproject.is_file():
        return frozenset()
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    tool = _dict(data.get("tool"))
    hatch = _dict(tool.get("hatch"))
    build = _dict(hatch.get("build"))
    targets = _dict(build.get("targets"))
    wheel = _dict(targets.get("wheel"))
    force_include = _dict(wheel.get("force-include"))
    return frozenset(normalize_path(str(key)) for key in force_include)


def makefile_admitted_git_tests(root: Path = ROOT) -> frozenset[str]:
    """Test module paths listed in ``ADMITTED_GIT_TESTS`` in ``Makefile``."""
    makefile = root / "Makefile"
    if not makefile.is_file():
        return frozenset()
    lines = makefile.read_text(encoding="utf-8").splitlines()
    collecting = False
    modules: set[str] = set()
    for line in lines:
        if not collecting:
            if line.startswith("ADMITTED_GIT_TESTS"):
                _, _, rhs = line.partition(":=")
                if not rhs:
                    _, _, rhs = line.partition("=")
                collecting = line.rstrip().endswith("\\")
                modules.update(_extract_test_paths(rhs))
        else:
            modules.update(_extract_test_paths(line))
            if not line.rstrip().endswith("\\"):
                break
    return frozenset(modules)


def _extract_test_paths(text: str) -> list[str]:
    return [
        normalize_path(token)
        for token in text.replace("\\", " ").split()
        if token.startswith("tests/") and token.endswith(".py")
    ]


def _dict(value: object) -> dict[str, object]:
    return cast("dict[str, object]", value) if isinstance(value, dict) else {}


def _run_git(root: Path, *args: str) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            check=False,
            timeout=GIT_TIMEOUT_S,
        )
    except (OSError, subprocess.SubprocessError):
        return None


def browser_reason(
    path: str,
    *,
    root: Path = ROOT,
    patterns: Sequence[tuple[str, str]] | None = None,
    git_rev: str | None = "HEAD",
) -> str | None:
    """Return why *path* can affect a Chrome test, or ``None`` if it cannot."""
    if path.startswith('"'):
        return "a path git quotes, which is not matched against the patterns"
    normalized = normalize_path(path)
    if normalized.startswith("tests/golden/"):
        return None
    if fnmatch.fnmatchcase(normalized, "tests/test_*.py"):
        text: str | None = None
        candidate = root / normalized
        if candidate.is_file():
            try:
                text = candidate.read_text(encoding="utf-8", errors="replace")
            except OSError:
                return "a test module that could not be read"
        elif git_rev is not None:
            shown = _run_git(root, "show", f"{git_rev}:{normalized}")
            if shown is not None and shown.returncode == 0:
                text = shown.stdout
        if text is not None and CHROME_TEST_MARKER.search(text) is not None:
            return "a test module that asks for Chrome"
        return None
    for pattern, reason in BROWSER_PATHS if patterns is None else patterns:
        if fnmatch.fnmatchcase(normalized, pattern):
            return reason
    return None


def admitted_git_reason(
    path: str,
    *,
    root: Path = ROOT,
    admitted_tests: frozenset[str] | None = None,
) -> str | None:
    """Return why *path* can affect the admitted-Git tier, or ``None`` if it cannot."""
    if path.startswith('"'):
        return "a path git quotes, which is not matched against the patterns"
    normalized = normalize_path(path)
    tests = makefile_admitted_git_tests(root) if admitted_tests is None else admitted_tests
    if normalized in tests:
        return "a module in ADMITTED_GIT_TESTS"
    for pattern, reason in ADMITTED_GIT_PATHS:
        if fnmatch.fnmatchcase(normalized, pattern):
            return reason
    return None


def demo_needed_for_docs(changed: Sequence[str]) -> bool:
    """Whether a docs-only change can affect ``make demo-check``."""
    return any(
        normalize_path(path) == "README.md" or normalize_path(path).startswith("docs/demos/")
        for path in changed
    )


def _format_matches(matches: Sequence[tuple[str, str]]) -> str:
    named = "; ".join(f"`{path}` ({reason})" for path, reason in matches[:NAMED_PATHS])
    if len(matches) > NAMED_PATHS:
        named += f"; and {len(matches) - NAMED_PATHS} more"
    return f"for {len(matches)} changed path(s): {named}"


def _diff_paths_for_pr(root: Path) -> tuple[list[str] | None, str | None]:
    has_parent2 = _run_git(root, "rev-parse", "--quiet", "--verify", "HEAD^2")
    if has_parent2 is None or has_parent2.returncode != 0:
        return None, "the commit this run tests is not a merge commit, so its change is not read"
    diff = _run_git(root, "-c", "core.quotePath=true", "diff", "--name-only", "HEAD^1", "HEAD")
    if diff is None or diff.returncode != 0:
        return None, "the pull request diff could not be read"
    return [line for line in diff.stdout.splitlines() if line], None


def _diff_paths_for_push(root: Path, before_sha: str) -> tuple[list[str] | None, str | None]:
    if not HEX_SHA.fullmatch(before_sha) or before_sha == ZERO_SHA:
        return None, "no prior main commit (BEFORE_SHA) was supplied"
    ancestor = _run_git(root, "merge-base", "--is-ancestor", before_sha, "HEAD")
    if ancestor is None or ancestor.returncode != 0:
        return None, f"BEFORE_SHA ({before_sha[:7]}) is not an ancestor of HEAD"
    diff = _run_git(root, "-c", "core.quotePath=true", "diff", "--name-only", before_sha, "HEAD")
    if diff is None or diff.returncode != 0:
        return None, "the push diff could not be read"
    paths = [line for line in diff.stdout.splitlines() if line]
    if not paths:
        return None, "the push diff is empty"
    return paths, None


def _check_stack_conflict(
    root: Path,
    *,
    event: str,
    base: str,
    head_sha: str,
) -> tuple[ConflictState, str]:
    """Run a fast ``git merge-tree`` conflict check for stacked PRs (D3)."""
    if event != "pull_request" or not base or base == "main":
        return "none", "not a stacked pull request"
    if not HEX_SHA.fullmatch(head_sha):
        raise ValueError(f"HEAD_SHA ({head_sha}) is not a 40-character commit SHA")
    fetched = _run_git(root, "fetch", "--quiet", "--no-tags", "origin", "main")
    if fetched is None or fetched.returncode != 0:
        raise RuntimeError("git fetch origin main failed")
    rev = _run_git(root, "rev-parse", "FETCH_HEAD")
    if rev is None or rev.returncode != 0:
        raise RuntimeError("git rev-parse FETCH_HEAD failed")
    main_sha = rev.stdout.strip()
    ancestor = _run_git(root, "merge-base", "--is-ancestor", main_sha, "HEAD")
    if ancestor is None or ancestor.returncode not in (0, 1):
        code = ancestor.returncode if ancestor is not None else "error"
        raise RuntimeError(f"git merge-base exited {code} checking whether HEAD contains main")
    if ancestor.returncode == 0:
        return "contained", f"tested commit already contains main ({main_sha[:7]})"
    merged = _run_git(
        root,
        "merge-tree",
        "--write-tree",
        "--name-only",
        "--no-messages",
        head_sha,
        main_sha,
    )
    if merged is None or merged.returncode not in (0, 1):
        code = merged.returncode if merged is not None else "error"
        raise RuntimeError(
            f"git merge-tree exited {code} merging main ({main_sha}) into {head_sha}"
        )
    if merged.returncode == 0:
        return "clean", f"head merges cleanly with main ({main_sha[:7]})"
    conflicts = [line for line in merged.stdout.splitlines()[1:] if line]
    conflict_list = ", ".join(f"`{path}`" for path in conflicts) or "(unknown files)"
    return "conflict", f"merging main ({main_sha[:7]}) conflicts in: {conflict_list}"


def compute_plan(
    *,
    root: Path = ROOT,
    event: str,
    base: str,
    head_sha: str,
    before_sha: str,
    pythons: Sequence[str],
    pr_chrome_python: str,
    admitted_gits: Sequence[str],
    pr_admitted_git: str,
) -> PlanResult:
    """Compute the CI job plan and Markdown summary for an event."""
    if not pythons or pr_chrome_python not in pythons:
        raise ValueError(
            f"PR_CHROME_PYTHON ({pr_chrome_python}) must be one of PYTHONS ({list(pythons)})"
        )
    if not admitted_gits or pr_admitted_git not in admitted_gits:
        raise ValueError(
            f"PR_ADMITTED_GIT ({pr_admitted_git}) must be one of ADMITTED_GITS ({list(admitted_gits)})"
        )

    conflict, conflict_note = _check_stack_conflict(root, event=event, base=base, head_sha=head_sha)

    if event == "pull_request":
        changed, diff_note = _diff_paths_for_pr(root)
    else:
        changed, diff_note = _diff_paths_for_push(root, before_sha)

    bundled_docs = wheel_bundled_docs(root)

    # Pure docs-only fast path (PR and push to main).
    if changed is not None and changed and all(is_docs_only_path(p) for p in changed):
        touched_wheel_docs = [
            normalize_path(p) for p in changed if normalize_path(p) in bundled_docs
        ]
        run_distribution = bool(touched_wheel_docs)
        run_demo = demo_needed_for_docs(changed)
        dist_note = (
            f"yes ({len(touched_wheel_docs)} wheel-bundled doc(s): "
            + ", ".join(f"`{p}`" for p in touched_wheel_docs[:NAMED_PATHS])
            + ")"
            if run_distribution
            else "skipped (no wheel-bundled doc changed)"
        )
        demo_note = "yes" if run_demo else "skipped (README.md and docs/demos/ unchanged)"
        summary = _render_plan_summary(
            event=event,
            base=base,
            path="docs-only",
            pythons=(pr_chrome_python,),
            chrome_pythons=(pr_chrome_python,),
            admitted_gits=(pr_admitted_git,),
            distribution_note=dist_note,
            demo_note=demo_note,
            tiers_note=f"skipped ({len(changed)} docs-only path(s); lint runs all doc and hygiene checks)",
            chrome_note="skipped (docs-only)",
            admitted_git_note="skipped (docs-only)",
            conflict_note=f"{conflict}: {conflict_note}",
        )
        return PlanResult(
            path="docs-only",
            pythons=(pr_chrome_python,),
            chrome_pythons=(pr_chrome_python,),
            admitted_gits=(pr_admitted_git,),
            unit_shards=shards(1),
            goldens_shards=shards(1),
            chrome_shards=shards(1),
            admitted_git_shards=shards(1),
            run_distribution=run_distribution,
            run_demo=run_demo,
            run_unit=False,
            run_goldens=False,
            run_serial=False,
            run_chrome=False,
            run_admitted_git=False,
            conflict=conflict,
            summary=summary,
        )

    # Pure macOS-only fast path (native Swift app tests run in macos-app.yml).
    if changed is not None and changed and all(is_macos_only_path(p) for p in changed):
        summary = _render_plan_summary(
            event=event,
            base=base,
            path="macos-only",
            pythons=(pr_chrome_python,),
            chrome_pythons=(pr_chrome_python,),
            admitted_gits=(pr_admitted_git,),
            distribution_note="skipped (apps/macos/ is excluded from Python distributions)",
            demo_note="skipped (apps/macos/ only)",
            tiers_note=f"skipped ({len(changed)} apps/macos/ path(s); lint and macos-app.yml cover native changes)",
            chrome_note="skipped (apps/macos/ only)",
            admitted_git_note="skipped (apps/macos/ only)",
            conflict_note=f"{conflict}: {conflict_note}",
        )
        return PlanResult(
            path="macos-only",
            pythons=(pr_chrome_python,),
            chrome_pythons=(pr_chrome_python,),
            admitted_gits=(pr_admitted_git,),
            unit_shards=shards(1),
            goldens_shards=shards(1),
            chrome_shards=shards(1),
            admitted_git_shards=shards(1),
            run_distribution=False,
            run_demo=False,
            run_unit=False,
            run_goldens=False,
            run_serial=False,
            run_chrome=False,
            run_admitted_git=False,
            conflict=conflict,
            summary=summary,
        )

    if event == "pull_request":
        unit_parts = shards(UNIT_SHARDS_PR)
        golden_parts = shards(GOLDENS_SHARDS_PR)
        chrome_parts = shards(CHROME_SHARDS_PR)
        git_parts = shards(ADMITTED_GIT_SHARDS)
        if changed is None:
            run_chrome = True
            chrome_note = f"whole: {diff_note}"
            run_admitted_git = True
            admitted_git_note = f"{pr_admitted_git}: {diff_note}"
        else:
            browser_matches = [
                (p, why)
                for p in changed
                if (why := browser_reason(p, root=root, git_rev="HEAD")) is not None
            ]
            if browser_matches:
                run_chrome = True
                chrome_note = f"whole on {pr_chrome_python} in {len(chrome_parts)} shards ({_format_matches(browser_matches)})"
            else:
                run_chrome = False
                chrome_note = "skipped (no changed path matches BROWSER_PATHS; every code push to main runs Chrome)"

            admitted_tests = makefile_admitted_git_tests(root)
            git_matches = [
                (p, why)
                for p in changed
                if (why := admitted_git_reason(p, root=root, admitted_tests=admitted_tests))
                is not None
            ]
            if git_matches:
                run_admitted_git = True
                admitted_git_note = (
                    f"{pr_admitted_git} in {len(git_parts)} shards ({_format_matches(git_matches)})"
                )
            else:
                run_admitted_git = False
                admitted_git_note = "skipped (no changed path touches Git acquisition, cache, or admitted-git tests; every code push to main runs both floors)"

        summary = _render_plan_summary(
            event=event,
            base=base,
            path="pull-request",
            pythons=(pr_chrome_python,),
            chrome_pythons=(pr_chrome_python,),
            admitted_gits=(pr_admitted_git,),
            distribution_note="yes",
            demo_note="yes",
            tiers_note=(
                f"unit ({len(unit_parts)} shards), goldens ({len(golden_parts)} shards), "
                f"serial (1 job) on {pr_chrome_python}"
            ),
            chrome_note=chrome_note,
            admitted_git_note=admitted_git_note,
            conflict_note=f"{conflict}: {conflict_note}",
        )
        return PlanResult(
            path="pull-request",
            pythons=(pr_chrome_python,),
            chrome_pythons=(pr_chrome_python,),
            admitted_gits=(pr_admitted_git,),
            unit_shards=unit_parts,
            goldens_shards=golden_parts,
            chrome_shards=chrome_parts,
            admitted_git_shards=git_parts,
            run_distribution=True,
            run_demo=True,
            run_unit=True,
            run_goldens=True,
            run_serial=True,
            run_chrome=run_chrome,
            run_admitted_git=run_admitted_git,
            conflict=conflict,
            summary=summary,
        )

    # Full main push path (D1): 4-Python unit/goldens/serial, 3.13 Chrome, both acquisition Gits.
    unit_parts = shards(UNIT_SHARDS_MAIN)
    golden_parts = shards(GOLDENS_SHARDS_MAIN)
    chrome_parts = shards(CHROME_SHARDS_MAIN)
    git_parts = shards(ADMITTED_GIT_SHARDS)
    fallback_note = f" ({diff_note})" if diff_note else ""
    summary = _render_plan_summary(
        event=event,
        base=base,
        path="main",
        pythons=tuple(pythons),
        chrome_pythons=(pr_chrome_python,),
        admitted_gits=tuple(admitted_gits),
        distribution_note="yes",
        demo_note="yes",
        tiers_note=(
            f"unit ({len(unit_parts)} shards), goldens ({len(golden_parts)} shards), "
            f"serial (1 job) on {list(pythons)}{fallback_note}"
        ),
        chrome_note=(
            f"whole on {pr_chrome_python} in {len(chrome_parts)} shards "
            "(4-Python Chrome runs in nightly.yml and _release-gate.yml)"
        ),
        admitted_git_note=(
            f"{list(admitted_gits)} in {len(git_parts)} shards each "
            "(2.56.1 runs in nightly.yml and _release-gate.yml)"
        ),
        conflict_note=f"{conflict}: {conflict_note}",
    )
    return PlanResult(
        path="main",
        pythons=tuple(pythons),
        chrome_pythons=(pr_chrome_python,),
        admitted_gits=tuple(admitted_gits),
        unit_shards=unit_parts,
        goldens_shards=golden_parts,
        chrome_shards=chrome_parts,
        admitted_git_shards=git_parts,
        run_distribution=True,
        run_demo=True,
        run_unit=True,
        run_goldens=True,
        run_serial=True,
        run_chrome=True,
        run_admitted_git=True,
        conflict=conflict,
        summary=summary,
    )


def _render_plan_summary(
    *,
    event: str,
    base: str,
    path: PlanPath,
    pythons: Sequence[str],
    chrome_pythons: Sequence[str],
    admitted_gits: Sequence[str],
    distribution_note: str,
    demo_note: str,
    tiers_note: str,
    chrome_note: str,
    admitted_git_note: str,
    conflict_note: str,
) -> str:
    rows = [
        ("Event", event),
        ("Base", base or "none"),
        ("Path", path),
        ("Interpreters", json.dumps(list(pythons))),
        ("Chrome interpreters", json.dumps(list(chrome_pythons))),
        ("Admitted Gits", json.dumps(list(admitted_gits))),
        ("Distribution", distribution_note),
        ("Demo", demo_note),
        ("Core tiers", tiers_note),
        ("Chrome tier", chrome_note),
        ("Admitted-Git tier", admitted_git_note),
        ("Stack conflict", conflict_note),
    ]
    lines = ["### What this run checks", "", "| | |", "| --- | --- |"]
    lines.extend(f"| {label} | {value} |" for label, value in rows)
    return "\n".join(lines) + "\n"


def evaluate_verdict(
    results_json: str,
    *,
    run_flags: Mapping[str, str],
    conflict: str,
) -> tuple[int, list[str], str]:
    """Compute ``ci-ok`` exit status, log lines, and Markdown summary."""
    try:
        raw: object = json.loads(results_json)
    except json.JSONDecodeError as exc:
        return (
            1,
            [f"::error::Invalid RESULTS JSON: {exc}"],
            "### ci-ok\n\nInvalid RESULTS JSON.\n",
        )
    if not isinstance(raw, dict) or not raw:
        return (
            1,
            ["::error::Not every job succeeded: no job results"],
            "### ci-ok\n\nNo job results reported.\n",
        )
    needs = cast("dict[str, object]", raw)

    summary_lines = ["### ci-ok", "", "| Job | Result |", "| --- | --- |"]
    log_lines: list[str] = []
    failed: list[str] = []
    accepted: list[str] = []

    expected_jobs = set(ALWAYS_REQUIRED_JOBS) | set(CONDITIONAL_JOBS)
    missing = sorted(expected_jobs - set(needs))
    for job_name in missing:
        failed.append(f"{job_name} (missing)")

    for job_name, entry in needs.items():
        result = str(_dict(entry).get("result") or "unknown")
        summary_lines.append(f"| {job_name} | {result} |")
        if result == "success":
            continue
        if (
            job_name in CONDITIONAL_JOBS
            and result == "skipped"
            and run_flags.get(job_name) == "false"
        ):
            accepted.append(
                f"{job_name} skipped: plan set run-{job_name}=false (the plan job's summary says why)"
            )
            continue
        failed.append(f"{job_name} ({result})")

    for note in accepted:
        log_lines.append(note)
        summary_lines.extend(["", note])

    status = 0
    if conflict == "conflict":
        log_lines.append(
            "::error::This branch conflicts with main, so the stack cannot merge as it stands."
        )
        log_lines.append("The plan job's summary names the conflicting files.")
        summary_lines.extend(["", "**Conflict:** branch conflicts with `main`."])
        status = 1

    if failed:
        log_lines.append(f"::error::Not every job succeeded: {', '.join(failed)}")
        status = 1

    if status == 0:
        log_lines.append("Every job this run needs succeeded.")

    return status, log_lines, "\n".join(summary_lines) + "\n"


def _cmd_plan(env: Mapping[str, str], root: Path) -> int:
    try:
        event = env["EVENT"]
        pythons = _parse_json_str_list(env["PYTHONS"], "PYTHONS")
        pr_chrome_python = env["PR_CHROME_PYTHON"]
        admitted_gits = _parse_json_str_list(env["ADMITTED_GITS"], "ADMITTED_GITS")
        pr_admitted_git = env["PR_ADMITTED_GIT"]
        output_path = Path(env["GITHUB_OUTPUT"])
        summary_path = Path(env["GITHUB_STEP_SUMMARY"])
    except (KeyError, ValueError) as exc:
        print(f"::error::{exc}", file=sys.stderr)
        return 1

    try:
        plan = compute_plan(
            root=root,
            event=event,
            base=env.get("BASE", ""),
            head_sha=env.get("HEAD_SHA", ""),
            before_sha=env.get("BEFORE_SHA", ""),
            pythons=pythons,
            pr_chrome_python=pr_chrome_python,
            admitted_gits=admitted_gits,
            pr_admitted_git=pr_admitted_git,
        )
    except (RuntimeError, ValueError) as exc:
        print(f"::error::{exc}", file=sys.stderr)
        return 1

    rendered_outputs = "".join(f"{key}={value}\n" for key, value in plan.outputs().items())
    with output_path.open("a", encoding="utf-8") as handle:
        handle.write(rendered_outputs)
    print(rendered_outputs, end="")
    with summary_path.open("a", encoding="utf-8") as handle:
        handle.write(plan.summary)
    return 0


def _cmd_verdict(env: Mapping[str, str]) -> int:
    try:
        results_json = env["RESULTS"]
        summary_path = Path(env["GITHUB_STEP_SUMMARY"])
    except KeyError as exc:
        print(f"::error::Missing required environment variable: {exc}", file=sys.stderr)
        return 1

    run_flags = {
        "distribution": env.get("RUN_DISTRIBUTION", ""),
        "demo": env.get("RUN_DEMO", ""),
        "unit": env.get("RUN_UNIT", ""),
        "goldens": env.get("RUN_GOLDENS", ""),
        "serial": env.get("RUN_SERIAL", ""),
        "chrome": env.get("RUN_CHROME", ""),
        "admitted-git": env.get("RUN_ADMITTED_GIT", ""),
    }
    status, log_lines, summary = evaluate_verdict(
        results_json,
        run_flags=run_flags,
        conflict=env.get("CONFLICT", ""),
    )
    for line in log_lines:
        print(line)
    with summary_path.open("a", encoding="utf-8") as handle:
        handle.write(summary)
    return status


def _parse_json_str_list(raw: str, name: str) -> list[str]:
    try:
        parsed: object = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{name} is not valid JSON: {exc}") from exc
    if not isinstance(parsed, list):
        raise ValueError(f"{name} must be a JSON list of strings")
    items = cast("list[object]", parsed)
    if not all(isinstance(item, str) for item in items):
        raise ValueError(f"{name} must be a JSON list of strings")
    return [str(item) for item in items]


def _cmd_macos_plan(env: Mapping[str, str], root: Path) -> int:
    try:
        event = env["EVENT"]
        output_path = Path(env["GITHUB_OUTPUT"])
        summary_path = Path(env["GITHUB_STEP_SUMMARY"])
    except KeyError as exc:
        print(f"::error::Missing required environment variable: {exc}", file=sys.stderr)
        return 1

    plan = compute_macos_plan(root=root, event=event)
    rendered_outputs = "".join(f"{key}={value}\n" for key, value in plan.outputs().items())
    with output_path.open("a", encoding="utf-8") as handle:
        handle.write(rendered_outputs)
    print(rendered_outputs, end="")
    with summary_path.open("a", encoding="utf-8") as handle:
        handle.write(plan.summary)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Metabrowser CI planner and verdict.")
    parser.add_argument("command", choices=("plan", "verdict", "macos-plan"))
    parser.add_argument("--root", type=Path, default=ROOT, help="Repository root.")
    args = parser.parse_args(argv)
    if args.command == "plan":
        return _cmd_plan(os.environ, args.root)
    if args.command == "macos-plan":
        return _cmd_macos_plan(os.environ, args.root)
    return _cmd_verdict(os.environ)


if __name__ == "__main__":
    raise SystemExit(main())
