"""Select and shard pytest test files before pytest imports the whole suite.

Collecting all 600+ modules in ``tests/`` takes ~24 to 37 s per CI job (and per xdist
worker) before ``-m`` and ``--shard`` discard most of them. This module inspects
``tests/test_*.py`` with ``ast`` in tens of milliseconds so each tier target hands pytest
only the modules that can contain its tests, and for file-sharded tiers (``parallel`` and
``admitted-git``) deals whole files with ``devtools.shard_weights.parts`` before pytest
ever starts.

Partition completeness is conservative by construction:

- ``chrome`` includes every ``tests/test_*.py`` module that mentions ``chrome_profile`` or
  ``require_chrome`` (the only ways a test can enter the Chrome tier;
  ``tests/suite_tiers.py`` and ``tests/suite_gates.py`` enforce this).
- ``serial`` includes every ``tests/test_*.py`` module that mentions ``mark.serial``.
- ``parallel`` includes every ``tests/test_*.py`` module except those provably composed
  exclusively of ``chrome`` tests (every top-level ``test_*`` function takes
  ``chrome_profile`` and there are no ``Test*`` classes) or exclusively of ``serial`` /
  ``chrome`` tests (module-level ``pytestmark`` carries ``mark.serial``). Any mixed module
  stays in both tiers so pytest's ``-m`` filter selects each test in its exact tier.
- ``admitted-git`` reads ``ADMITTED_GIT_TESTS`` from ``Makefile``.

Usage::

    python -m devtools.shard_files --tier parallel [--shard 1/4]
    python -m devtools.shard_files --tier parallel --shard 1/4 -- uv run --frozen pytest ...
"""

from __future__ import annotations

import argparse
import ast
import re
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Final, Literal

from devtools import shard_weights

Tier = Literal["parallel", "serial", "chrome", "admitted-git"]
TIERS: Final[tuple[Tier, ...]] = ("parallel", "serial", "chrome", "admitted-git")

_CHROME_HINT: Final = re.compile(r"\b(?:chrome_profile|require_chrome)\b")
_SERIAL_HINT: Final = re.compile(r"\bmark\.serial\b")
_SHARD_RE: Final = re.compile(r"^(\d+)/(\d+)$")


def parse_shard(value: str) -> tuple[int, int]:
    """Parse ``I/N`` with ``1 <= I <= N``."""

    match = _SHARD_RE.fullmatch(value.strip())
    if match is None:
        raise argparse.ArgumentTypeError(f"--shard takes I/N, such as 2/4, not {value!r}")
    index, count = int(match[1]), int(match[2])
    if not 1 <= index <= count:
        raise argparse.ArgumentTypeError(
            f"--shard={value} names part {index} of {count}; the parts are 1 through {count}"
        )
    return index, count


def _expr_mentions_serial_mark(node: ast.AST) -> bool:
    for child in ast.walk(node):
        if (
            isinstance(child, ast.Attribute)
            and child.attr == "serial"
            and isinstance(child.value, ast.Attribute)
            and child.value.attr == "mark"
        ):
            return True
    return False


def _has_module_serial_mark(tree: ast.Module) -> bool:
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if (
                    isinstance(target, ast.Name)
                    and target.id == "pytestmark"
                    and _expr_mentions_serial_mark(stmt.value)
                ):
                    return True
        elif (
            isinstance(stmt, ast.AnnAssign)
            and isinstance(stmt.target, ast.Name)
            and stmt.target.id == "pytestmark"
            and stmt.value is not None
            and _expr_mentions_serial_mark(stmt.value)
        ):
            return True
    return False


def _is_exclusively_chrome(tree: ast.Module) -> bool:
    test_funcs: list[ast.FunctionDef | ast.AsyncFunctionDef] = []
    for stmt in tree.body:
        if isinstance(stmt, ast.ClassDef) and stmt.name.startswith("Test"):
            return False
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)) and stmt.name.startswith(
            "test_"
        ):
            test_funcs.append(stmt)
    if not test_funcs:
        return False
    for func in test_funcs:
        arg_names = {
            *(arg.arg for arg in func.args.posonlyargs),
            *(arg.arg for arg in func.args.args),
            *(arg.arg for arg in func.args.kwonlyargs),
        }
        if "chrome_profile" not in arg_names:
            return False
    return True


def admitted_git_files(root: Path = shard_weights.ROOT) -> list[str]:
    """The ordered ``ADMITTED_GIT_TESTS`` modules declared in ``Makefile``."""

    makefile = (root / "Makefile").read_text(encoding="utf-8")
    listing = makefile.split("ADMITTED_GIT_TESTS :=", 1)[1].split("\n\n", 1)[0]
    seen: set[str] = set()
    ordered: list[str] = []
    for match in re.findall(r"tests/test_\w+\.py", listing):
        if match not in seen:
            seen.add(match)
            ordered.append(match)
    return ordered


def discover_test_files(root: Path = shard_weights.ROOT) -> list[str]:
    """All ``tests/test_*.py`` files as sorted repository-relative POSIX paths."""

    tests_dir = root / "tests"
    return sorted(
        path.relative_to(root).as_posix() for path in tests_dir.glob("test_*.py") if path.is_file()
    )


def files_for_tier(tier: Tier, *, root: Path = shard_weights.ROOT) -> list[str]:
    """Repository-relative test module paths that may hold tests for *tier*."""

    if tier == "admitted-git":
        return admitted_git_files(root)

    selected: list[str] = []
    for rel in discover_test_files(root):
        text = (root / rel).read_text(encoding="utf-8")
        if tier == "chrome":
            if _CHROME_HINT.search(text) is not None:
                selected.append(rel)
            continue
        if tier == "serial":
            if _SERIAL_HINT.search(text) is not None:
                selected.append(rel)
            continue
        # Parallel tier: exclude only modules provably holding zero parallel tests.
        if _CHROME_HINT.search(text) is None and _SERIAL_HINT.search(text) is None:
            selected.append(rel)
            continue
        try:
            tree = ast.parse(text, filename=rel)
        except SyntaxError:
            selected.append(rel)
            continue
        if _has_module_serial_mark(tree) or _is_exclusively_chrome(tree):
            continue
        selected.append(rel)
    return selected


def deal_files(
    paths: Sequence[str],
    index: int,
    count: int,
    *,
    seconds: Mapping[str, float] | None = None,
) -> list[str]:
    """Deal *paths* into part *index* of *count* using ``shard_weights.FILES``."""

    measured = shard_weights.load(shard_weights.FILES) if seconds is None else seconds
    part_of = shard_weights.parts(paths, count, measured)
    return [path for path in paths if part_of[path] == index - 1]


def main(argv: Sequence[str] | None = None) -> int:
    given = list(sys.argv[1:] if argv is None else argv)
    command: list[str] | None = None
    if "--" in given:
        split = given.index("--")
        command = given[split + 1 :]
        given = given[:split]
        if not command:
            print("shard-files: expected command after '--'", file=sys.stderr)
            return 2

    parser = argparse.ArgumentParser(description="Select and shard pytest test files.")
    parser.add_argument("--tier", choices=TIERS, required=True)
    parser.add_argument("--shard", type=parse_shard, default=None, metavar="I/N")
    args = parser.parse_args(given)

    paths = files_for_tier(args.tier)
    if args.shard is not None and args.tier in ("parallel", "admitted-git"):
        paths = deal_files(paths, *args.shard)

    if command is None:
        for path in paths:
            print(path)
        return 0

    if not paths:
        shard_label = f" shard {args.shard[0]}/{args.shard[1]}" if args.shard is not None else ""
        print(f"shard-files: tier {args.tier}{shard_label} selects no file here")
        return 0

    completed = subprocess.run([*command, *paths], check=False)
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
