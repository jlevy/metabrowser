"""AST boundary gate ensuring Metabrowser-owned SQLite caches open through LOCAL_SQLITE_POOL.

Every file-backed ``sqlite3.connect`` (or ``sqlite3.Connection``) call under
``src/metabrowser/`` must live in :mod:`metabrowser.cache.local_sqlite` or in an explicit,
stale-checked function allowlist (isolated read-only external readers and unpublished
private seed staging inside ``LOCAL_SQLITE_POOL.initialize_from``). Literal
``":memory:"`` template builders are permitted anywhere.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path

import pytest

SRC_ROOT = Path(__file__).resolve().parent.parent / "src" / "metabrowser"
_POOL_MODULE = "metabrowser.cache.local_sqlite"

# File-backed sqlite3.connect / sqlite3.Connection callers explicitly permitted outside
# LOCAL_SQLITE_POOL, scoped to (module_name, function_qualname). Each entry must explain
# why it is outside local_sqlite.py, and test_sqlite_connect_allowlist_has_no_stale_entries
# fails as soon as a caller is removed or migrated into the pool.
_APPROVED_FILE_CONNECT_CALLERS: dict[tuple[str, str], str] = {
    (
        "metabrowser.sqlite_access",
        "_connection",
    ): "isolated read-only worker subprocess connection for external user databases (sqlite_readers.py)",
    (
        "metabrowser.builtin_plugins.agents.readers",
        "open_readonly",
    ): "read-only opener (?mode=ro or ?mode=ro&immutable=1, query_only=1) for external ~/.codex SQLite stores",
    (
        "metabrowser.builtin_plugins.github.pull_catalog",
        "_stage_candidate",
    ): "unpublished private .staged seed copy created inside LOCAL_SQLITE_POOL.initialize_from under DirLock",
    (
        "metabrowser.builtin_plugins.github.pull_catalog",
        "_prepare_candidate",
    ): "unpublished private .staged seed copy upgraded inside LOCAL_SQLITE_POOL.initialize_from under DirLock",
}


@dataclass(frozen=True, slots=True)
class _SqliteConnectCall:
    lineno: int
    qualname: str
    call_name: str
    is_memory: bool


def _module_name(path: Path) -> str:
    rel = path.relative_to(SRC_ROOT.parent).with_suffix("")
    parts = rel.parts[:-1] if rel.name == "__init__" else rel.parts
    return ".".join(parts)


def _is_literal_memory_call(node: ast.Call) -> bool:
    """Return True only when the database argument is the literal string ``":memory:"``."""
    target: ast.expr | None = None
    if node.args:
        target = node.args[0]
    else:
        for keyword in node.keywords:
            if keyword.arg == "database":
                target = keyword.value
                break
    return isinstance(target, ast.Constant) and target.value == ":memory:"


class _SqliteConnectVisitor(ast.NodeVisitor):
    """Collect sqlite3.connect and sqlite3.Connection calls with enclosing function scope."""

    def __init__(self) -> None:
        self._scope_stack: list[str] = []
        self._module_aliases: set[str] = set()
        self._direct_callables: set[str] = set()
        self.calls: list[_SqliteConnectCall] = []

    def _current_qualname(self) -> str:
        return ".".join(self._scope_stack) if self._scope_stack else "<module>"

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.name == "sqlite3":
                self._module_aliases.add(alias.asname or alias.name)
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module == "sqlite3":
            for alias in node.names:
                if alias.name in ("connect", "Connection"):
                    self._direct_callables.add(alias.asname or alias.name)
        self.generic_visit(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._scope_stack.append(node.name)
        self.generic_visit(node)
        self._scope_stack.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._scope_stack.append(node.name)
        self.generic_visit(node)
        self._scope_stack.pop()

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._scope_stack.append(node.name)
        self.generic_visit(node)
        self._scope_stack.pop()

    def visit_Call(self, node: ast.Call) -> None:
        call_name: str | None = None
        func = node.func
        if (
            isinstance(func, ast.Attribute)
            and isinstance(func.value, ast.Name)
            and func.value.id in self._module_aliases
            and func.attr in ("connect", "Connection")
        ):
            call_name = f"{func.value.id}.{func.attr}"
        elif isinstance(func, ast.Name) and func.id in self._direct_callables:
            call_name = func.id

        if call_name is not None:
            self.calls.append(
                _SqliteConnectCall(
                    lineno=node.lineno,
                    qualname=self._current_qualname(),
                    call_name=call_name,
                    is_memory=_is_literal_memory_call(node),
                )
            )
        self.generic_visit(node)


def _find_sqlite_connect_calls(source: str) -> list[_SqliteConnectCall]:
    tree = ast.parse(source)
    visitor = _SqliteConnectVisitor()
    visitor.visit(tree)
    return visitor.calls


def _unapproved_file_backed_calls(module: str, source: str) -> list[_SqliteConnectCall]:
    """Return any file-backed sqlite3.connect/Connection calls outside the approved boundary."""
    if module == _POOL_MODULE:
        return []
    return [
        call
        for call in _find_sqlite_connect_calls(source)
        if not call.is_memory and (module, call.qualname) not in _APPROVED_FILE_CONNECT_CALLERS
    ]


def _scan_file_backed_callers() -> dict[tuple[str, str], list[int]]:
    found: dict[tuple[str, str], list[int]] = {}
    for path in sorted(SRC_ROOT.rglob("*.py")):
        module = _module_name(path)
        for call in _find_sqlite_connect_calls(path.read_text(encoding="utf-8")):
            if not call.is_memory:
                found.setdefault((module, call.qualname), []).append(call.lineno)
    return found


def test_no_unapproved_file_backed_sqlite_connect_outside_local_sqlite_pool() -> None:
    violations: list[str] = []
    for path in sorted(SRC_ROOT.rglob("*.py")):
        module = _module_name(path)
        for call in _unapproved_file_backed_calls(module, path.read_text(encoding="utf-8")):
            rel = path.relative_to(SRC_ROOT.parent.parent).as_posix()
            violations.append(f"{rel}:{call.lineno} ({call.qualname}): {call.call_name}(...)")
    assert violations == [], (
        "File-backed sqlite3.connect / sqlite3.Connection calls outside "
        "metabrowser.cache.local_sqlite are forbidden (open Metabrowser-owned databases "
        "through LOCAL_SQLITE_POOL; see docs/project/architecture/arch-sqlite.md):\n"
        + "\n".join(f"- {v}" for v in violations)
    )


def test_sqlite_connect_allowlist_has_no_stale_entries() -> None:
    found = _scan_file_backed_callers()
    pool_hits = {key for key in found if key[0] == _POOL_MODULE}
    assert pool_hits, f"Expected {_POOL_MODULE} to own file-backed sqlite3.connect calls"

    non_pool_found = {key for key in found if key[0] != _POOL_MODULE}
    overlap = sorted(key for key in _APPROVED_FILE_CONNECT_CALLERS if key[0] == _POOL_MODULE)
    assert overlap == [], f"{_POOL_MODULE} does not belong in the external allowlist: {overlap}"

    stale = sorted(set(_APPROVED_FILE_CONNECT_CALLERS) - non_pool_found)
    assert stale == [], f"Stale sqlite3.connect allowlist entries with no AST hits: {stale}"

    empty_reasons = sorted(
        key for key, reason in _APPROVED_FILE_CONNECT_CALLERS.items() if not reason.strip()
    )
    assert empty_reasons == [], f"Allowlist entries missing reasons: {empty_reasons}"


@pytest.mark.parametrize(
    ("module", "snippet", "expected_qualname"),
    [
        (
            "metabrowser.builtin_plugins.example.cache",
            "import sqlite3\ndef open_cache(p):\n    return sqlite3.connect(p)\n",
            "open_cache",
        ),
        (
            "metabrowser.builtin_plugins.example.cache",
            'import sqlite3\nconn = sqlite3.connect("local.sqlite3")\n',
            "<module>",
        ),
        (
            "metabrowser.builtin_plugins.example.cache",
            "import sqlite3 as sq\ndef load(p):\n    return sq.connect(p)\n",
            "load",
        ),
        (
            "metabrowser.builtin_plugins.example.cache",
            "from sqlite3 import connect\ndef load(p):\n    return connect(p)\n",
            "load",
        ),
        (
            "metabrowser.builtin_plugins.example.cache",
            "from sqlite3 import connect as open_db\ndef load(p):\n    return open_db(database=p)\n",
            "load",
        ),
        (
            "metabrowser.builtin_plugins.example.cache",
            "import sqlite3\ndef load(p):\n    return sqlite3.Connection(p)\n",
            "load",
        ),
        (
            "metabrowser.builtin_plugins.example.cache",
            "def sneaky(p):\n    import sqlite3\n    return sqlite3.connect(p)\n",
            "sneaky",
        ),
        (
            "metabrowser.builtin_plugins.github.pull_catalog",
            "import sqlite3\ndef unapproved_helper(p):\n    return sqlite3.connect(p)\n",
            "unapproved_helper",
        ),
        (
            "metabrowser.builtin_plugins.example.cache",
            'import sqlite3\ndef uri_file():\n    return sqlite3.connect("file:cache.db?mode=rw", uri=True)\n',
            "uri_file",
        ),
    ],
)
def test_ast_boundary_rejects_unapproved_file_backed_connect(
    module: str, snippet: str, expected_qualname: str
) -> None:
    violations = _unapproved_file_backed_calls(module, snippet)
    assert len(violations) == 1
    assert violations[0].qualname == expected_qualname


@pytest.mark.parametrize(
    "snippet",
    [
        'import sqlite3\ndef build():\n    return sqlite3.connect(":memory:")\n',
        'import sqlite3\ndef build():\n    return sqlite3.connect(database=":memory:")\n',
        'from sqlite3 import connect\ndef build():\n    return connect(":memory:", isolation_level=None)\n',
    ],
)
def test_ast_boundary_allows_memory_template_builders(snippet: str) -> None:
    assert _unapproved_file_backed_calls("metabrowser.builtin_plugins.example.cache", snippet) == []
