"""AST gate and invariants for the fail-closed versioned store registry."""

from __future__ import annotations

import ast
import importlib
import re
import subprocess
import sys
from pathlib import Path

import pytest

from metabrowser.cache.compatibility import VERSIONED_STORES, stores_at, versioned_store
from metabrowser.cache.paths import source_directory, source_pulls_catalog

SRC_ROOT = Path(__file__).resolve().parent.parent / "src" / "metabrowser"

_PRAGMA_USER_VERSION_RE = re.compile(r"(?i)\bPRAGMA\b[^;]*\buser_version\b")

# Modules that match the AST heuristic for schema/version markers but are NOT
# standalone fail-closed persisted stores. Each entry must name why it is exempt,
# and test_ast_gate_has_no_stale_allowlist_entries fails when a module stops matching
# or is deleted.
_NON_FAIL_CLOSED_MODULES: dict[str, str] = {
    "metabrowser.builtin_plugins.github.issue_catalog": (
        "ISSUE_CHECKPOINT_SCHEMA versions the issue_checkpoint row stored inside pull_catalog.sqlite3 (CATALOG_SCHEMA)"
    ),
    "metabrowser.builtin_plugins.github.issue_record": (
        "ISSUE_RECORD_SCHEMA versions disposable per-issue record cache payloads replaced on mismatch"
    ),
    "metabrowser.builtin_plugins.github.provider_format": (
        "holds payload schema version constants for lazy format_id() computation; the catalog store itself is registered in VERSIONED_STORES"
    ),
    "metabrowser.builtin_plugins.github.pull_commits": (
        "PULL_COMMITS_SCHEMA versions disposable per-PR commit-list cache payloads replaced on mismatch"
    ),
    "metabrowser.builtin_plugins.github.pull_list": (
        "PULL_FILES_SCHEMA versions disposable per-PR file-list cache payloads replaced on mismatch"
    ),
    "metabrowser.builtin_plugins.github.pull_record": (
        "PULL_RECORD_SCHEMA versions disposable per-PR record cache payloads replaced on mismatch"
    ),
    "metabrowser.builtin_plugins.softschema.indexer": (
        "_SNAPSHOT_SCHEMA is disposable per-collection SQLite DDL rebuilt when missing or mismatched"
    ),
    "metabrowser.cache.provider_blobs": (
        "BLOB_META_SCHEMA is a DDL fragment embedded inside pull_catalog.sqlite3 (CATALOG_SCHEMA)"
    ),
    "metabrowser.diff.format": (
        "FILE_DIFF_SCHEMA is an HTTP API response wire-format identifier, not a persisted store"
    ),
    "metabrowser.file_type_legend": (
        "LEGEND_SCHEMA is an HTTP API response wire-format identifier, not a persisted store"
    ),
    "metabrowser.file_type_registry": (
        "FILE_TYPE_REGISTRY_SCHEMA is an HTTP API response wire-format identifier, not a persisted store"
    ),
    "metabrowser.inventory_engine.contract": (
        "INVENTORY_SCOPE_IDENTITY_SCHEMA is a scope-hash identity string, not a persisted store"
    ),
    "metabrowser.plugin_sqlite": (
        "shared plugin SQLite helper (`scan_plugin_sqlite_versions`) that reads PRAGMA user_version for registered plugin stores such as agents.ledger"
    ),
}


def _module_name(path: Path) -> str:
    rel = path.relative_to(SRC_ROOT.parent).with_suffix("")
    parts = rel.parts[:-1] if rel.name == "__init__" else rel.parts
    return ".".join(parts)


def _versioned_store_markers(source: str) -> set[str]:
    """Return AST marker names indicating a schema, format history, or future-format error."""
    tree = ast.parse(source)
    hits: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and (
                    target.id.endswith("_SCHEMA") or target.id == "FORMAT_HISTORY"
                ):
                    hits.add(f"assign:{target.id}")
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            name = node.target.id
            if name.endswith("_SCHEMA") or name == "FORMAT_HISTORY":
                hits.add(f"ann:{name}")
        elif isinstance(node, ast.ClassDef):
            if (node.name.startswith("Future") and node.name.endswith("FormatError")) or (
                node.name.startswith("Newer") and node.name.endswith("Error")
            ):
                hits.add(f"class:{node.name}")
        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and _PRAGMA_USER_VERSION_RE.search(node.value)
        ):
            hits.add("pragma:user_version")
    return hits


def _scan_source_tree() -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for path in sorted(SRC_ROOT.rglob("*.py")):
        hits = _versioned_store_markers(path.read_text(encoding="utf-8"))
        if hits:
            found[_module_name(path)] = hits
    return found


def test_every_versioned_store_module_is_registered_or_allowlisted() -> None:
    registered = {store.owner_module for store in VERSIONED_STORES}
    found = _scan_source_tree()
    unaccounted = {
        module: sorted(hits)
        for module, hits in sorted(found.items())
        if module not in registered and module not in _NON_FAIL_CLOSED_MODULES
    }
    assert unaccounted == {}, (
        "Modules defining schema/format versions or future/newer format errors must be "
        f"registered in metabrowser.cache.compatibility.VERSIONED_STORES or allowlisted "
        f"with a reason: {unaccounted}"
    )


def test_ast_gate_has_no_stale_allowlist_entries() -> None:
    registered = {store.owner_module for store in VERSIONED_STORES}
    found = _scan_source_tree()
    overlap = sorted(registered & set(_NON_FAIL_CLOSED_MODULES))
    assert overlap == [], f"Modules cannot be both registered and allowlisted: {overlap}"
    stale_allowlist = sorted(set(_NON_FAIL_CLOSED_MODULES) - set(found))
    assert stale_allowlist == [], f"Stale allowlist entries with no AST hits: {stale_allowlist}"
    empty_reasons = sorted(
        module for module, reason in _NON_FAIL_CLOSED_MODULES.items() if not reason.strip()
    )
    assert empty_reasons == [], f"Allowlist entries missing reasons: {empty_reasons}"
    stale_owners = sorted(registered - set(found))
    assert stale_owners == [], f"Registered owner modules with no AST hits: {stale_owners}"


@pytest.mark.parametrize(
    ("snippet", "expected_marker"),
    [
        ('db.execute("PRAGMA main.user_version = 1")', "pragma:user_version"),
        ("FOO_SCHEMA = 1", "assign:FOO_SCHEMA"),
        ("BAR_SCHEMA: int = 2", "ann:BAR_SCHEMA"),
        ('FORMAT_HISTORY = ("v1",)', "assign:FORMAT_HISTORY"),
        ("class FutureThingFormatError(Exception): pass", "class:FutureThingFormatError"),
        ("class NewerThingError(ValueError): pass", "class:NewerThingError"),
    ],
)
def test_ast_gate_detects_planted_versioned_store_patterns(
    snippet: str, expected_marker: str
) -> None:
    hits = _versioned_store_markers(snippet)
    assert expected_marker in hits


def test_ast_gate_ignores_unrelated_code() -> None:
    assert _versioned_store_markers("ANSWER = 42\nclass OrdinaryError(Exception): pass\n") == set()


def test_registry_covers_all_fail_closed_persisted_stores() -> None:
    slug = "octo-demo-0123456789a"
    in_a_source = {store.id for store in stores_at("cache_source")}
    assert {
        (store.location, store.relative_path(None))
        for store in VERSIONED_STORES
        if store.id not in in_a_source
    } == {
        ("config", "config.yml"),
        ("config", "recent-targets.yml"),
        ("cache", "layout.yml"),
        ("plugin_cache", "plugins/agents"),
    }
    # The one store in a source is the catalog this build writes, wherever its format puts it.
    (catalog,) = stores_at("cache_source")
    assert f"{source_directory(slug)}/{catalog.relative_path(slug)}" == source_pulls_catalog(slug)
    with pytest.raises(ValueError, match="requires a source slug"):
        catalog.relative_path(None)
    ids = [store.id for store in VERSIONED_STORES]
    assert len(ids) == len(set(ids))
    for store in VERSIONED_STORES:
        assert versioned_store(store.id) is store
        assert store.remedy().strip()
        importlib.import_module(store.owner_module)
    assert [store.id for store in stores_at("config")] == ["config", "recent_targets"]
    assert [store.id for store in stores_at("cache")] == ["layout"]
    assert [store.id for store in stores_at("cache_source")] == ["pull_catalog"]
    assert [store.id for store in stores_at("plugin_cache")] == ["agents_ledger"]


def test_importing_compatibility_registry_is_lazy() -> None:
    script = (
        "import sys\n"
        "import metabrowser.cache.compatibility\n"
        "for mod in ('softschema', 'pydantic', 'sqlite3', "
        "'metabrowser.builtin_plugins.github.pull_catalog'):\n"
        "    assert mod not in sys.modules, mod\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
