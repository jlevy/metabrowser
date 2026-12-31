"""AST boundary gate ensuring Metabrowser-owned SQLite caches open through LOCAL_SQLITE_POOL.

Every file-backed ``sqlite3.connect`` (or ``sqlite3.Connection``) open, higher-order
``connect`` reference, or ``Connection`` subclass under ``src/metabrowser/`` (across
``sqlite3``, ``sqlite3.dbapi2``, and ``_sqlite3``) must live in
:mod:`metabrowser.cache.local_sqlite` or in an explicit, stale-checked function
allowlist (isolated read-only external readers and unpublished private seed staging
inside ``LOCAL_SQLITE_POOL.initialize_from``). Direct calls whose database argument is
the literal string ``":memory:"`` are permitted anywhere.
"""

from __future__ import annotations

import ast
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import pytest

SRC_ROOT = Path(__file__).resolve().parent.parent / "src" / "metabrowser"
_POOL_MODULE = "metabrowser.cache.local_sqlite"
_SQLITE_MODULES: Final = frozenset({"sqlite3", "sqlite3.dbapi2", "_sqlite3"})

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


@dataclass(slots=True)
class _ScopeBindings:
    """SQLite module/symbol bindings visible in one Python scope."""

    module_aliases: set[str]
    connect_names: set[str]
    connection_names: set[str]

    def copy(self) -> _ScopeBindings:
        return _ScopeBindings(
            module_aliases=set(self.module_aliases),
            connect_names=set(self.connect_names),
            connection_names=set(self.connection_names),
        )

    def discard_names(self, names: Iterable[str]) -> None:
        for name in names:
            self.module_aliases.discard(name)
            self.connect_names.discard(name)
            self.connection_names.discard(name)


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


def _parameter_names(args: ast.arguments) -> list[str]:
    names = [arg.arg for arg in (*args.posonlyargs, *args.args, *args.kwonlyargs)]
    if args.vararg is not None:
        names.append(args.vararg.arg)
    if args.kwarg is not None:
        names.append(args.kwarg.arg)
    return names


def _collect_direct_imports(statements: Sequence[ast.stmt], bindings: _ScopeBindings) -> None:
    """Collect SQLite imports bound directly in *statements* without entering nested scopes."""
    for stmt in statements:
        if isinstance(stmt, ast.Import):
            for alias in stmt.names:
                if alias.name == "sqlite3.dbapi2":
                    bindings.module_aliases.add(alias.asname or "sqlite3")
                elif alias.name in ("sqlite3", "_sqlite3"):
                    bindings.module_aliases.add(alias.asname or alias.name)
        elif isinstance(stmt, ast.ImportFrom):
            if stmt.level == 0 and stmt.module in _SQLITE_MODULES:
                for alias in stmt.names:
                    if alias.name == "*":
                        bindings.connect_names.add("connect")
                        bindings.connection_names.add("Connection")
                    elif alias.name == "connect":
                        bindings.connect_names.add(alias.asname or alias.name)
                    elif alias.name == "Connection":
                        bindings.connection_names.add(alias.asname or alias.name)
                    elif stmt.module == "sqlite3" and alias.name == "dbapi2":
                        bindings.module_aliases.add(alias.asname or alias.name)
        elif isinstance(stmt, (ast.If, ast.For, ast.AsyncFor, ast.While)):
            _collect_direct_imports(stmt.body, bindings)
            _collect_direct_imports(stmt.orelse, bindings)
        elif isinstance(stmt, (ast.With, ast.AsyncWith)):
            _collect_direct_imports(stmt.body, bindings)
        elif isinstance(stmt, (ast.Try, ast.TryStar)):
            _collect_direct_imports(stmt.body, bindings)
            for handler in stmt.handlers:
                _collect_direct_imports(handler.body, bindings)
            _collect_direct_imports(stmt.orelse, bindings)
            _collect_direct_imports(stmt.finalbody, bindings)
        elif isinstance(stmt, ast.Match):
            for case in stmt.cases:
                _collect_direct_imports(case.body, bindings)


def _sqlite_module_expr_name(node: ast.expr, bindings: _ScopeBindings) -> str | None:
    if isinstance(node, ast.Name) and node.id in bindings.module_aliases:
        return node.id
    if isinstance(node, ast.Attribute) and node.attr == "dbapi2":
        parent = _sqlite_module_expr_name(node.value, bindings)
        if parent is not None:
            return f"{parent}.dbapi2"
    return None


def _match_connect_ref(node: ast.expr, bindings: _ScopeBindings) -> str | None:
    if isinstance(node, ast.Attribute) and node.attr == "connect":
        mod = _sqlite_module_expr_name(node.value, bindings)
        if mod is not None:
            return f"{mod}.connect"
    elif isinstance(node, ast.Name) and node.id in bindings.connect_names:
        return node.id
    return None


def _match_connection_ref(node: ast.expr, bindings: _ScopeBindings) -> str | None:
    if isinstance(node, ast.Attribute) and node.attr == "Connection":
        mod = _sqlite_module_expr_name(node.value, bindings)
        if mod is not None:
            return f"{mod}.Connection"
    elif isinstance(node, ast.Name) and node.id in bindings.connection_names:
        return node.id
    return None


class _SqliteConnectVisitor(ast.NodeVisitor):
    """Collect SQLite connect/Connection calls, higher-order connect refs, and subclasses."""

    def __init__(self) -> None:
        self._scope_stack: list[str] = []
        empty = _ScopeBindings(set(), set(), set())
        self._lexical_bindings: _ScopeBindings = empty
        self._current_bindings: _ScopeBindings = empty
        self.calls: list[_SqliteConnectCall] = []

    def _current_qualname(self) -> str:
        return ".".join(self._scope_stack) if self._scope_stack else "<module>"

    def visit_Module(self, node: ast.Module) -> None:
        module_bindings = _ScopeBindings(set(), set(), set())
        _collect_direct_imports(node.body, module_bindings)
        self._lexical_bindings = module_bindings
        self._current_bindings = module_bindings
        for stmt in node.body:
            self.visit(stmt)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        # Decorators, bases, and metaclass keywords evaluate in the enclosing scope.
        for decorator in node.decorator_list:
            self.visit(decorator)
        for base in node.bases:
            matched = _match_connection_ref(base, self._current_bindings)
            if matched is not None:
                self.calls.append(
                    _SqliteConnectCall(
                        lineno=base.lineno,
                        qualname=self._current_qualname(),
                        call_name=matched,
                        is_memory=False,
                    )
                )
            self.visit(base)
        for keyword in node.keywords:
            self.visit(keyword)

        # Class-body imports are visible inside the class body (including method
        # decorators/defaults) but do not enter the lexical scope of nested functions.
        prev_current = self._current_bindings
        class_bindings = self._lexical_bindings.copy()
        _collect_direct_imports(node.body, class_bindings)
        self._current_bindings = class_bindings
        self._scope_stack.append(node.name)
        try:
            for stmt in node.body:
                self.visit(stmt)
        finally:
            self._scope_stack.pop()
            self._current_bindings = prev_current

    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        # Decorators, default values, and annotations evaluate in the enclosing scope
        # before the function body is entered.
        for decorator in node.decorator_list:
            self.visit(decorator)
        for default in node.args.defaults:
            self.visit(default)
        for kw_default in node.args.kw_defaults:
            if kw_default is not None:
                self.visit(kw_default)
        for arg in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs):
            if arg.annotation is not None:
                self.visit(arg.annotation)
        if node.args.vararg is not None and node.args.vararg.annotation is not None:
            self.visit(node.args.vararg.annotation)
        if node.args.kwarg is not None and node.args.kwarg.annotation is not None:
            self.visit(node.args.kwarg.annotation)
        if node.returns is not None:
            self.visit(node.returns)

        prev_lexical = self._lexical_bindings
        prev_current = self._current_bindings
        fn_bindings = self._lexical_bindings.copy()
        fn_bindings.discard_names(_parameter_names(node.args))
        _collect_direct_imports(node.body, fn_bindings)
        self._lexical_bindings = fn_bindings
        self._current_bindings = fn_bindings
        self._scope_stack.append(node.name)
        try:
            for stmt in node.body:
                self.visit(stmt)
        finally:
            self._scope_stack.pop()
            self._lexical_bindings = prev_lexical
            self._current_bindings = prev_current

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function(node)

    def visit_Lambda(self, node: ast.Lambda) -> None:
        for default in node.args.defaults:
            self.visit(default)
        for kw_default in node.args.kw_defaults:
            if kw_default is not None:
                self.visit(kw_default)
        prev_lexical = self._lexical_bindings
        prev_current = self._current_bindings
        lam_bindings = self._lexical_bindings.copy()
        lam_bindings.discard_names(_parameter_names(node.args))
        self._lexical_bindings = lam_bindings
        self._current_bindings = lam_bindings
        try:
            self.visit(node.body)
        finally:
            self._lexical_bindings = prev_lexical
            self._current_bindings = prev_current

    def visit_Call(self, node: ast.Call) -> None:
        matched = _match_connect_ref(node.func, self._current_bindings) or _match_connection_ref(
            node.func, self._current_bindings
        )
        if matched is not None:
            self.calls.append(
                _SqliteConnectCall(
                    lineno=node.lineno,
                    qualname=self._current_qualname(),
                    call_name=matched,
                    is_memory=_is_literal_memory_call(node),
                )
            )
            # Do not re-visit the matched callee as a bare reference, but still scan
            # call arguments for nested connect calls or higher-order references.
            for arg in node.args:
                self.visit(arg)
            for keyword in node.keywords:
                self.visit(keyword)
            return
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if isinstance(node.ctx, ast.Load):
            matched = _match_connect_ref(node, self._current_bindings)
            if matched is not None:
                self.calls.append(
                    _SqliteConnectCall(
                        lineno=node.lineno,
                        qualname=self._current_qualname(),
                        call_name=matched,
                        is_memory=False,
                    )
                )
                return
        self.generic_visit(node)

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, ast.Load):
            matched = _match_connect_ref(node, self._current_bindings)
            if matched is not None:
                self.calls.append(
                    _SqliteConnectCall(
                        lineno=node.lineno,
                        qualname=self._current_qualname(),
                        call_name=matched,
                        is_memory=False,
                    )
                )


def _find_sqlite_connect_calls(source: str) -> list[_SqliteConnectCall]:
    tree = ast.parse(source)
    visitor = _SqliteConnectVisitor()
    visitor.visit(tree)
    return visitor.calls


def _unapproved_file_backed_calls(module: str, source: str) -> list[_SqliteConnectCall]:
    """Return any file-backed sqlite3.connect/Connection uses outside the approved boundary."""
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
            violations.append(f"{rel}:{call.lineno} ({call.qualname}): {call.call_name}")
    assert violations == [], (
        "File-backed sqlite3.connect / sqlite3.Connection uses outside "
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
        # Alternative stdlib SQLite import paths and star imports.
        (
            "metabrowser.builtin_plugins.example.cache",
            "import sqlite3.dbapi2 as sq\ndef load(p):\n    return sq.connect(p)\n",
            "load",
        ),
        (
            "metabrowser.builtin_plugins.example.cache",
            "import sqlite3.dbapi2\ndef load(p):\n    return sqlite3.dbapi2.connect(p)\n",
            "load",
        ),
        (
            "metabrowser.builtin_plugins.example.cache",
            "from sqlite3 import dbapi2\ndef load(p):\n    return dbapi2.connect(p)\n",
            "load",
        ),
        (
            "metabrowser.builtin_plugins.example.cache",
            "from sqlite3.dbapi2 import connect\ndef load(p):\n    return connect(p)\n",
            "load",
        ),
        (
            "metabrowser.builtin_plugins.example.cache",
            "import _sqlite3\ndef load(p):\n    return _sqlite3.connect(p)\n",
            "load",
        ),
        (
            "metabrowser.builtin_plugins.example.cache",
            "from _sqlite3 import connect\ndef load(p):\n    return connect(p)\n",
            "load",
        ),
        (
            "metabrowser.builtin_plugins.example.cache",
            "from sqlite3 import *\ndef load(p):\n    return connect(p)\n",
            "load",
        ),
        # Higher-order / aliased connect references and Connection subclasses.
        (
            "metabrowser.builtin_plugins.example.cache",
            "import asyncio, sqlite3\nasync def load(p):\n    return await asyncio.to_thread(sqlite3.connect, p)\n",
            "load",
        ),
        (
            "metabrowser.builtin_plugins.example.cache",
            "import functools, sqlite3\ndef load(p):\n    return functools.partial(sqlite3.connect, timeout=5)(p)\n",
            "load",
        ),
        (
            "metabrowser.builtin_plugins.example.cache",
            "import sqlite3\ndef load(p):\n    opener = sqlite3.connect\n    return opener(p)\n",
            "load",
        ),
        (
            "metabrowser.builtin_plugins.example.cache",
            "from sqlite3 import connect\ndef load(p):\n    opener = connect\n    return opener(p)\n",
            "load",
        ),
        (
            "metabrowser.builtin_plugins.example.cache",
            "import sqlite3\nclass CustomConn(sqlite3.Connection):\n    pass\n",
            "<module>",
        ),
        (
            "metabrowser.builtin_plugins.example.cache",
            "from sqlite3 import Connection as BaseConn\ndef make():\n    class Sub(BaseConn):\n        pass\n    return Sub\n",
            "make",
        ),
        # Late module-level imports and decorator / default-arg scoping on allowlisted names.
        (
            "metabrowser.builtin_plugins.example.cache",
            "def early(p):\n    return connect(p)\nfrom sqlite3 import connect\n",
            "early",
        ),
        (
            "metabrowser.sqlite_access",
            'import sqlite3\n@dec(sqlite3.connect("evil.db"))\ndef _connection(uri):\n    return None\n',
            "<module>",
        ),
        (
            "metabrowser.sqlite_access",
            'import sqlite3\ndef _connection(conn=sqlite3.connect("evil.db")):\n    return conn\n',
            "<module>",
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
        'import sqlite3.dbapi2 as sq\ndef build():\n    return sq.connect(":memory:")\n',
        # Type annotations and isinstance checks on sqlite3.Connection remain allowed.
        "import sqlite3\ndef run(conn: sqlite3.Connection) -> bool:\n    return isinstance(conn, sqlite3.Connection)\n",
        # Function-local sqlite3 imports do not leak into subsequent sibling functions.
        'def build_mem():\n    from sqlite3 import connect\n    return connect(":memory:")\n\n'
        "def other_client(client):\n    return connect(client)\n",
        # Unrelated attribute .connect calls are not confused with direct connect imports.
        "from sqlite3 import connect\ndef call_other(client):\n    return client.connect('remote')\n",
        # Function parameter shadowing an imported name does not produce a false positive.
        "from sqlite3 import connect\ndef run_with(connect, target):\n    return connect(target)\n",
    ],
)
def test_ast_boundary_allows_memory_and_non_sqlite_patterns(snippet: str) -> None:
    assert _unapproved_file_backed_calls("metabrowser.builtin_plugins.example.cache", snippet) == []
