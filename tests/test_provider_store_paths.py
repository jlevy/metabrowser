"""A provider store's path has one spelling, in ``metabrowser/cache/paths.py``.

A build keeps what it fetched for a source in a store named by its provider format
(``sources/<slug>/provider/<format-id>``), and the versions before provider stores kept
it in ``sources/<slug>/pulls``, which this build never writes. Code that spelled either
directory itself would go on reading and writing the legacy one after the helpers moved,
with nothing failing, and a test that did so would prove something about a directory no
build uses. So every path into either comes from the helpers, and this scan finds one
that does not, in source and in tests.

It reads string literals, not prose: a docstring or a comment may name the layout.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

from metabrowser.cache import paths

REPOSITORY = Path(__file__).resolve().parent.parent
_SCANNED = ("src/metabrowser", "tests", "devtools")
# The helpers' own module, and this one, whose cases plant each spelling.
_SPELLERS = frozenset({"src/metabrowser/cache/paths.py", "tests/test_provider_store_paths.py"})

_DIRECTORIES = "|".join(
    re.escape(name)
    for name in (
        paths.PROVIDER_STORES,
        Path(paths.legacy_pulls_directory("a-0000000000a")).name,
    )
)
# What a string that spells a path into a provider store looks like. A formatted value in
# an f-string reads as ``{}`` here.
_PATTERNS = (
    # Below a source: ``sources/<slug>/pulls`` in any spelling of the slug, a glob included.
    re.compile(rf"(?:^|/){re.escape(paths.SOURCES)}/[^/]+/(?:{_DIRECTORIES})(?:/|$)"),
    # A file or directory of the store, named below the store's directory.
    re.compile(
        rf"(?:^|/)(?:{_DIRECTORIES})/"
        r"(?:catalog\.sqlite3|blobs(?:/|$)|\.maintenance\.lock|[^/]*\.json$|\*)"
    ),
)
# The store's directory as the whole of a path component a ``/`` joins on.
_COMPONENT = re.compile(rf"^(?:{_DIRECTORIES})(?:/|$)")
# After a formatted value: ``f"{source_directory(slug)}/pulls"``.
_AFTER_VALUE = re.compile(rf"\{{\}}/(?:{_DIRECTORIES})(?:/|$)")
# The functions whose value such an f-string would extend into a store.
_SOURCE_HELPERS = frozenset({"source_directory", "source_provider_stores"})


def _docstrings(tree: ast.AST) -> set[int]:
    found: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            body = node.body
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                found.add(id(body[0].value))
    return found


def _called(node: ast.expr) -> str | None:
    if isinstance(node, ast.Call):
        function = node.func
        if isinstance(function, ast.Name):
            return function.id
        if isinstance(function, ast.Attribute):
            return function.attr
    return None


def spellings(source: str) -> Iterator[tuple[int, str]]:
    """Each line of *source* that spells a provider store's path, and what it spells."""

    tree = ast.parse(source)
    prose = _docstrings(tree)
    inside_formatted: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            inside_formatted.update(id(part) for part in node.values)
            text = "".join(
                part.value
                if isinstance(part, ast.Constant) and isinstance(part.value, str)
                else "{}"
                for part in node.values
            )
            if any(pattern.search(text) for pattern in _PATTERNS):
                yield node.lineno, text
                continue
            values = [part for part in node.values if isinstance(part, ast.FormattedValue)]
            if _AFTER_VALUE.search(text) and any(
                _called(part.value) in _SOURCE_HELPERS for part in values
            ):
                yield node.lineno, text
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            right = node.right
            if (
                isinstance(right, ast.Constant)
                and isinstance(right.value, str)
                and _COMPONENT.search(right.value)
            ):
                yield node.lineno, f"/ {right.value!r}"
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in prose
            and id(node) not in inside_formatted
            and any(pattern.search(node.value) for pattern in _PATTERNS)
        ):
            yield node.lineno, node.value


def test_no_module_or_test_spells_a_provider_store_path() -> None:
    found: list[str] = []
    for root in _SCANNED:
        for path in sorted((REPOSITORY / root).rglob("*.py")):
            relative = path.relative_to(REPOSITORY).as_posix()
            if relative in _SPELLERS:
                continue
            found.extend(
                f"{relative}:{line}: {text}"
                for line, text in spellings(path.read_text(encoding="utf-8"))
            )
    assert found == [], (
        "A provider store's path comes from metabrowser.cache.paths "
        "(source_pulls_directory, source_pulls_catalog, source_pulls_blobs, "
        "legacy_pulls_directory, legacy_pulls_catalog), never from a literal:\n" + "\n".join(found)
    )


@pytest.mark.parametrize(
    "spelled",
    [
        'catalog = home / f"sources/{slug}/pulls/catalog.sqlite3"',
        'stores = f"sources/{slug}/provider"',
        'found = home.glob("sources/*/pulls/catalog.sqlite3")',
        'found = sources.glob("*/provider/*/catalog.sqlite3")',
        'directory = home / "sources" / slug / "pulls"',
        'record = source / "pulls/1.json"',
        'directory = f"{source_directory(slug)}/pulls"',
        'blobs = store / "provider" / name / "blobs"',
        'label = "pulls/catalog.sqlite3"',
    ],
)
def test_the_scan_finds_each_way_of_spelling_the_path(spelled: str) -> None:
    assert list(spellings(spelled))


@pytest.mark.parametrize(
    "unrelated",
    [
        'route = "/api/plugin/github/pulls"',
        'api = f"repos/{owner}/{repo}/pulls/{number}/files"',
        'page = f"{clone_url}/pulls"',
        'row = {"pulls": [], "provider": "github"}',
        'db.execute("SELECT number FROM pulls")',
        '"""Rows live in ``sources/<slug>/pulls/catalog.sqlite3``."""',
        "directory = home / source_pulls_directory(slug)",
    ],
)
def test_the_scan_leaves_what_is_not_a_store_path(unrelated: str) -> None:
    assert list(spellings(unrelated)) == []
