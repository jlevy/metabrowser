import argparse
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from funlog import log_calls
from rich import get_console, reconfigure
from rich import print as rprint

from devtools.source_naming import find_source_naming_findings

# Update as needed. explorations/performance-loop/ holds the load-time loop's runner: not shipped,
# but it is Python this project maintains, so it is held to the same standard.
SRC_PATHS = ["src", "tests", "devtools", "explorations", "website"]
# Parallel workers for read-only check mode; keeps basedpyright overlapped with fast checks
# without oversubscribing 4-core CI runners.
CHECK_WORKERS = 4

# Tracked agent scaffolding: real files in the repository, but not prose this
# project authors or spell-checks. Everything else that should stay out of the
# doc lint (build output, caches, .venv, node_modules, read-only third-party
# checkouts under attic/) is already in .gitignore, and git enumerates the
# doc set below, so those trees never have to be named twice.
DOC_SKIP_PARTS = frozenset({".agents", ".claude", ".tbd"})

# Only consulted when git cannot enumerate the tree; git applies .gitignore
# itself, so these names are duplicated nowhere in the normal path.
FALLBACK_SKIP_PARTS = DOC_SKIP_PARTS | {
    ".git",
    ".pytest_cache",
    ".venv",
    "attic",
    "dist",
    "node_modules",
    "vendor",
}


def repository_markdown() -> list[str]:
    """Markdown git considers part of the repository, ignored trees excluded.

    `--cached --others --exclude-standard` is tracked files plus untracked ones
    git would offer to add, so a brand-new document is linted immediately while
    an ignored tree is never walked at all. Outside a work tree (an unpacked
    sdist, say) this falls back to a filesystem walk that has to name the
    ignored directories itself.
    """
    try:
        result = subprocess.run(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z", "*.md"],
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        paths = sorted(Path(".").rglob("*.md"))
        skip = FALLBACK_SKIP_PARTS
    else:
        paths = sorted({Path(name) for name in result.stdout.split("\0") if name})
        skip = DOC_SKIP_PARTS
    return [str(path) for path in paths if not skip.intersection(path.parts) and path.is_file()]


DOC_PATHS = repository_markdown()
BIOME_PATHS = [
    "apps/macos/webkit-gate",
    "src/metabrowser/static",
    "src/metabrowser/builtin_plugins",
    "tests/dom",
    "explorations",
    "website",
    "biome.json",
    "package.json",
    "tsconfig.json",
    "tsconfig.legacy.json",
]
# apps/macos/webkit-gate/tsconfig.json is the WebKit gate's Node modules, strict, with
# Node's types; its in-page probe.js is a browser module under tsconfig.json.
TSC_CONFIGS = ["tsconfig.json", "tsconfig.legacy.json", "apps/macos/webkit-gate/tsconfig.json"]


reconfigure(emoji=not get_console().options.legacy_windows)  # No emojis on legacy windows.


@dataclass(frozen=True, slots=True)
class _CommandResult:
    cmd: list[str]
    returncode: int
    stdout: str
    stderr: str
    elapsed_s: float


def _repo_check_commands() -> list[list[str]]:
    """Repository invariant checks shared by both ``make lint`` and ``make lint-check``.

    Ordered heaviest-first so long poles start immediately when run concurrently.
    """
    python = sys.executable
    return [
        [python, "-m", "devtools.check_parity"],
        [python, "-m", "pytest", "-q", "tests/test_docs_discipline.py"],
        [
            python,
            "-m",
            "pytest",
            "-q",
            "-k",
            "not test_release_logic",
            "tests/test_macos_release_scripts.py",
        ],
        [python, "-m", "devtools.public_hygiene"],
        [python, "-m", "devtools.check_startup_scripts"],
        [python, "-m", "devtools.check_plugin_deps"],
        [python, "-m", "devtools.check_tooltips"],
        [python, "-m", "devtools.check_goldens"],
        [python, "-m", "devtools.check_artifact_contracts"],
        [python, "-m", "devtools.render_icon_catalog", "--check"],
        [python, "-m", "devtools.check_app_contract", "check"],
        [python, "-m", "devtools.check_file_type_colors", "--quiet"],
        [python, "-m", "devtools.check_ci"],
        [python, "-m", "devtools.check_supply_chain"],
    ]


def _check_commands(*, repo_checks: bool) -> list[list[str]]:
    """Read-only lint commands ordered heaviest-first so long poles start immediately."""
    repo = _repo_check_commands() if repo_checks else []
    commands: list[list[str]] = [
        ["basedpyright", "--stats", *SRC_PATHS],
    ]
    if repo:
        commands.append(repo[0])
    commands.extend(
        [
            ["npx", "--no-install", "tsc", "--noEmit", "-p", TSC_CONFIGS[0]],
            ["codespell", *SRC_PATHS, *DOC_PATHS],
            ["npx", "--no-install", "biome", "ci", "--error-on-warnings", *BIOME_PATHS],
            *(
                ["npx", "--no-install", "tsc", "--noEmit", "-p", config]
                for config in TSC_CONFIGS[1:]
            ),
            ["ruff", "check", *SRC_PATHS],
            ["ruff", "format", "--check", *SRC_PATHS],
        ]
    )
    if len(repo) > 1:
        commands.extend(repo[1:])
    return commands


def _run_captured(cmd: list[str]) -> _CommandResult:
    started = time.monotonic()
    completed = subprocess.run(cmd, capture_output=True, text=True, check=False)
    return _CommandResult(
        cmd=cmd,
        returncode=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr,
        elapsed_s=time.monotonic() - started,
    )


def _format_cmd(cmd: list[str]) -> str:
    if cmd and cmd[0] == sys.executable:
        return " ".join(["python", *cmd[1:]])
    return " ".join(cmd)


def _run_checks_parallel(commands: list[list[str]]) -> int:
    errcount = 0
    print_lock = threading.Lock()
    failures: list[_CommandResult] = []
    try:
        with ThreadPoolExecutor(max_workers=min(CHECK_WORKERS, len(commands))) as pool:
            futures = {pool.submit(_run_captured, cmd): cmd for cmd in commands}
            for future in as_completed(futures):
                result = future.result()
                label = _format_cmd(result.cmd)
                with print_lock:
                    if result.returncode == 0:
                        rprint(f"[bold green]>> {label}[/bold green] ({result.elapsed_s:.2f}s)")
                        if result.stdout.strip():
                            sys.stdout.write(result.stdout)
                            if not result.stdout.endswith("\n"):
                                sys.stdout.write("\n")
                        if result.stderr.strip():
                            sys.stderr.write(result.stderr)
                            if not result.stderr.endswith("\n"):
                                sys.stderr.write("\n")
                    else:
                        errcount += 1
                        failures.append(result)
                        rprint(
                            f"[bold red]>> FAILED ({result.returncode}) {label}[/bold red] "
                            f"({result.elapsed_s:.2f}s)"
                        )
                        if result.stdout.strip():
                            sys.stdout.write(result.stdout)
                            if not result.stdout.endswith("\n"):
                                sys.stdout.write("\n")
                        if result.stderr.strip():
                            sys.stderr.write(result.stderr)
                            if not result.stderr.endswith("\n"):
                                sys.stderr.write("\n")
    except KeyboardInterrupt:
        rprint("[yellow]Keyboard interrupt - Cancelled[/yellow]")
        return 1

    if failures:
        rprint()
        rprint("[bold red]Failed checks:[/bold red]")
        for failure in failures:
            rprint(f"  - {_format_cmd(failure.cmd)} (exit {failure.returncode})")
    return errcount


def main() -> int:
    parser = argparse.ArgumentParser(description="Run linting and formatting.")
    # CI should not modify files: check-only mode fails on any issue instead of
    # silently fixing it, so unformatted code can't slip through.
    parser.add_argument("--check", action="store_true", help="Check only, without modifying files.")
    parser.add_argument(
        "--repo-checks",
        action="store_true",
        help="Also run the repository invariant checks concurrently.",
    )
    args = parser.parse_args()

    rprint()

    errcount = 0
    source_naming_findings = find_source_naming_findings()
    if source_naming_findings:
        for finding in source_naming_findings:
            rprint(f"[bold red]Error: {finding}[/bold red]")
        errcount += 1
    if args.check:
        commands = _check_commands(repo_checks=args.repo_checks)
        errcount += _run_checks_parallel(commands)
    else:
        errcount += run(["codespell", "--write-changes", *SRC_PATHS, *DOC_PATHS])
        errcount += run(["ruff", "check", "--fix", *SRC_PATHS])
        errcount += run(["ruff", "format", *SRC_PATHS])
        errcount += run(["basedpyright", "--stats", *SRC_PATHS])
        errcount += run(
            [
                "npx",
                "--no-install",
                "biome",
                "check",
                "--write",
                "--unsafe",
                "--error-on-warnings",
                *BIOME_PATHS,
            ]
        )
        for config in TSC_CONFIGS:
            errcount += run(["npx", "--no-install", "tsc", "--noEmit", "-p", config])
        if args.repo_checks:
            errcount += _run_checks_parallel(_repo_check_commands())

    rprint()

    if errcount != 0:
        rprint(f"[bold red]:x: Lint failed with {errcount} errors.[/bold red]")
    else:
        rprint("[bold green]:white_check_mark: Lint passed![/bold green]")
    rprint()

    return errcount


@log_calls(level="warning", show_timing_only=True)
def run(cmd: list[str]) -> int:
    rprint()
    rprint(f"[bold green]>> {' '.join(cmd)}[/bold green]")
    errcount = 0
    try:
        subprocess.run(cmd, text=True, check=True)
    except KeyboardInterrupt:
        rprint("[yellow]Keyboard interrupt - Cancelled[/yellow]")
        errcount = 1
    except subprocess.CalledProcessError as e:
        rprint(f"[bold red]Error: {e}[/bold red]")
        errcount = 1

    return errcount


if __name__ == "__main__":
    raise SystemExit(main())
