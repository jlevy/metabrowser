"""Contract-level tests for pluggable inventory providers."""

from __future__ import annotations

import ast
import asyncio
import inspect
import itertools
import os
from collections.abc import AsyncGenerator, AsyncIterator, Callable
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import pytest

from metabrowser.file_type_registry import load_file_type_registry_document
from metabrowser.inventory_engine.contract import (
    ALLOWED_PHASE_TRANSITIONS,
    MAX_ASSEMBLED_ROWS,
    MAX_COMMAND_PATHS,
    MAX_COUNT_CAP,
    MAX_INVENTORY_ISSUES,
    MAX_ISSUE_DETAIL_BYTES,
    MAX_TREE_GROUPS,
    QUERY_TYPE_BY_KIND,
    REGISTERED_QUERY_TYPES,
    AdmittedObjectKind,
    BoundaryMetrics,
    CatalogProjection,
    CatalogQuery,
    CatalogRecord,
    ChangeBatch,
    ChangeCursor,
    ChangeStreamBusyError,
    CountKind,
    CountResult,
    Coverage,
    CoverageReason,
    DiagnosticsProjection,
    DiagnosticsQuery,
    DirectoryProjection,
    DirectoryQuery,
    DiscoveryBudget,
    EngineVersion,
    EntryPresence,
    EntryProjection,
    EntryQuery,
    EntryType,
    FilteredTreeProjection,
    FilteredTreeQuery,
    Freshness,
    GroupedTreeProjection,
    GroupedTreeQuery,
    IndexState,
    InventoryBackend,
    InventoryClosedError,
    InventoryConfig,
    InventoryEntry,
    InventoryFilter,
    InventoryHandle,
    InventoryIssue,
    IssueCode,
    LifecyclePhase,
    NavigationProjection,
    NavigationQuery,
    ObservationKind,
    PriorityRequest,
    QueryKind,
    QueryLimitProjection,
    QueryWorkLimitError,
    ReadRequest,
    ReadResult,
    RecentProjection,
    RecentQuery,
    RecentRecord,
    RefreshObservation,
    RefreshReceipt,
    RefreshRequest,
    RollupProjection,
    RollupQuery,
    SourceKind,
    TreeGroupFilter,
    TreeGroupProjection,
    VersionUnavailableError,
    WorkCounters,
    canonical_inventory_name,
    canonical_inventory_path,
    catalog_terminal_suffix,
    inventory_scope_fingerprint,
    native_inventory_name,
    require_canonical_inventory_path,
)
from metabrowser.inventory_engine.providers.python_inventory import PythonInventoryBackend
from metabrowser.wire_models import validate_rollup_result
from tests.inventory_harness import next_registry_revision

REPO_ROOT = Path(__file__).resolve().parent.parent
ARCHITECTURE_DOC = REPO_ROOT / "docs/project/architecture/arch-inventory-provider.md"
# Bound transient watcher churn so this conformance case cannot hang.
_PROVIDER_PAGE_ATTEMPTS = 3

EXPECTED_QUERIES = {
    "entry": EntryQuery,
    "directory": DirectoryQuery,
    "filtered_tree": FilteredTreeQuery,
    "grouped_tree": GroupedTreeQuery,
    "rollup": RollupQuery,
    "navigation": NavigationQuery,
    "recent": RecentQuery,
    "catalog": CatalogQuery,
    "diagnostics": DiagnosticsQuery,
}

PROVIDER_FACTORIES: tuple[Any, ...] = (pytest.param(PythonInventoryBackend, id="python"),)
# Settled and serving: discovery has ended and nothing stopped or failed. Which of the two
# a provider reports depends on whether its observer is live.
_SERVING_PHASES = frozenset({LifecyclePhase.READY, LifecyclePhase.WATCHING})


def _is_factory_parametrized(test: object) -> bool:
    return any(
        mark.name == "parametrize" and mark.args[:2] == ("provider_factory", PROVIDER_FACTORIES)
        for mark in getattr(test, "pytestmark", ())
    )


def provider_conformance_cases() -> frozenset[str]:
    """The conformance registry: every test here that runs against `PROVIDER_FACTORIES`.

    Running against every provider factory is what registers a case, so a case cannot run
    against every provider without joining the adoption gate, as one once did.
    """

    return frozenset(
        name
        for name, value in globals().items()
        if name.startswith("test_") and _is_factory_parametrized(value)
    )


async def _open_settled_provider(
    factory: Callable[[], InventoryBackend],
    root: Path,
    *,
    config: InventoryConfig | None = None,
) -> InventoryHandle:
    handle = await factory().open(root, config or InventoryConfig())
    for _attempt in range(500):
        result = await handle.read(ReadRequest())
        if result.state.phase in {
            LifecyclePhase.READY,
            LifecyclePhase.WATCHING,
            LifecyclePhase.STOPPED,
            LifecyclePhase.FAILED,
        }:
            return handle
        await asyncio.sleep(0.005)
    await handle.close()
    raise AssertionError("inventory provider did not settle")


def _entry_semantics(entry: Any) -> tuple[object, ...]:
    return (
        entry.path,
        entry.type.value,
        entry.logical_extension,
        entry.size if entry.type is EntryType.FILE else None,
        entry.gitignored,
        entry.total_files,
        entry.total_size,
        entry.unignored_files,
        entry.unignored_size,
        entry.empty,
    )


def test_query_algebra_is_closed_and_registered_once() -> None:
    assert QUERY_TYPE_BY_KIND == EXPECTED_QUERIES
    assert tuple(QUERY_TYPE_BY_KIND.values()) == REGISTERED_QUERY_TYPES
    assert set(QueryKind) == {QueryKind(name) for name in EXPECTED_QUERIES}
    assert "kind" not in inspect.signature(EntryQuery).parameters


def test_architecture_document_lists_every_registered_query() -> None:
    document = ARCHITECTURE_DOC.read_text(encoding="utf-8")
    for kind, query_type in EXPECTED_QUERIES.items():
        assert f"| `{kind}` | `{query_type.__name__}` |" in document


def _documented_conformance_cases(document: str) -> set[str]:
    """The test names the architecture document's conformance table lists."""

    _before, _heading, section = document.partition("\n## Provider Conformance Registry\n")
    table, _next, _rest = section.partition("\n## ")
    return {
        line.removeprefix("| `").removesuffix("` |")
        for line in table.splitlines()
        if line.startswith("| `test_") and line.endswith("` |")
    }


def test_architecture_document_registers_every_provider_conformance_case() -> None:
    """The document's table lists exactly the registry, in both directions.

    A row naming no case would claim a gate nothing runs, and a case missing from the
    table would gate every provider without the document saying so.
    """

    registry = provider_conformance_cases()
    documented = _documented_conformance_cases(ARCHITECTURE_DOC.read_text(encoding="utf-8"))
    assert registry - documented == set(), "conformance cases missing from the document"
    assert documented - registry == set(), "documented rows that are not conformance cases"


def _registering_decorator(node: ast.expr) -> bool:
    """Whether `node` is `@pytest.mark.parametrize("provider_factory", PROVIDER_FACTORIES)`."""

    return (
        isinstance(node, ast.Call)
        and ast.unparse(node.func) == "pytest.mark.parametrize"
        and not node.keywords
        and len(node.args) == 2
        and isinstance(node.args[0], ast.Constant)
        and node.args[0].value == "provider_factory"
        and isinstance(node.args[1], ast.Name)
        and node.args[1].id == "PROVIDER_FACTORIES"
    )


def test_every_use_of_the_provider_factories_registers_a_conformance_case() -> None:
    """Only the registering decorator, on a module-level `test_` function, may name
    `PROVIDER_FACTORIES`, so no case can run against every provider without registering.

    A keyword or unpacked parametrization, a method on a test class, or a fixture over
    the factories would each run against every provider while the registry, which reads
    module-level functions' marks, missed it.
    """

    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    allowed: set[int] = set()
    for node in tree.body:
        if isinstance(node, ast.AnnAssign | ast.Assign):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(t, ast.Name) and t.id == "PROVIDER_FACTORIES" for t in targets):
                allowed.update(id(t) for t in targets)
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
            for decorator in node.decorator_list:
                if _registering_decorator(decorator):
                    assert isinstance(decorator, ast.Call)
                    allowed.add(id(decorator.args[1]))
        if isinstance(node, ast.FunctionDef) and node.name == "_is_factory_parametrized":
            allowed.update(
                id(name)
                for name in ast.walk(node)
                if isinstance(name, ast.Name) and name.id == "PROVIDER_FACTORIES"
            )
    stray = sorted(
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Name)
        and node.id == "PROVIDER_FACTORIES"
        and id(node) not in allowed
    )
    assert stray == [], f"PROVIDER_FACTORIES used outside the registering decorator: {stray}"


def test_lifecycle_transition_graph_is_explicit_and_terminal() -> None:
    assert set(ALLOWED_PHASE_TRANSITIONS) == set(LifecyclePhase)
    assert ALLOWED_PHASE_TRANSITIONS[LifecyclePhase.STOPPED] == frozenset()
    assert ALLOWED_PHASE_TRANSITIONS[LifecyclePhase.FAILED] == frozenset({LifecyclePhase.STOPPED})
    assert LifecyclePhase.READY in ALLOWED_PHASE_TRANSITIONS[LifecyclePhase.DISCOVERING]
    assert LifecyclePhase.READY in ALLOWED_PHASE_TRANSITIONS[LifecyclePhase.RECONCILING]
    assert LifecyclePhase.READY in ALLOWED_PHASE_TRANSITIONS[LifecyclePhase.WATCHING]
    assert LifecyclePhase.WATCHING in ALLOWED_PHASE_TRANSITIONS[LifecyclePhase.READY]
    for phase in set(LifecyclePhase) - {LifecyclePhase.STOPPED, LifecyclePhase.FAILED}:
        assert LifecyclePhase.STOPPED in ALLOWED_PHASE_TRANSITIONS[phase]
        assert LifecyclePhase.FAILED in ALLOWED_PHASE_TRANSITIONS[phase]


@pytest.mark.parametrize(
    ("query_type", "kwargs"),
    [
        (DirectoryQuery, {"max_depth": 0, "max_rows": 1}),
        (DirectoryQuery, {"max_depth": 1, "max_rows": 0}),
        (FilteredTreeQuery, {"max_depth": 1, "max_rows": 0}),
        (RollupQuery, {"max_depth": 1, "max_nodes": 0}),
        (NavigationQuery, {"max_rows": 0}),
        (RecentQuery, {"max_rows": 0, "as_of_ns": 1}),
        (CatalogQuery, {"max_rows": 0}),
    ],
)
def test_bounded_queries_reject_nonpositive_bounds(
    query_type: Callable[..., object], kwargs: dict[str, int]
) -> None:
    with pytest.raises(ValueError, match="positive"):
        query_type(query_id="q", **kwargs)


def test_read_request_defaults_to_a_checkpoint_and_rejects_duplicate_projection_ids() -> None:
    assert ReadRequest().queries == ()
    with pytest.raises(ValueError, match="unique"):
        ReadRequest(
            queries=(
                EntryQuery(query_id="same", path="a"),
                DiagnosticsQuery(query_id="same"),
            )
        )
    with pytest.raises(ValueError, match="exact provider version"):
        ReadRequest(queries=(DirectoryQuery(query_id="page", after="opaque-continuation"),))


@pytest.mark.parametrize(
    "factory",
    (
        lambda: DirectoryProjection(query_id="directory", entries=(), next_page="next"),
        lambda: FilteredTreeProjection(
            query_id="filtered",
            entries=(),
            matching_leaves=0,
            matching_files=0,
            matching_bytes=0,
            next_page="next",
        ),
        lambda: CatalogProjection(
            query_id="catalog",
            records=(),
            total_matches=CountResult(CountKind.EXACT, 1),
            next_page="next",
        ),
    ),
)
def test_paged_projection_continuations_require_nonempty_pages(
    factory: Callable[[], object],
) -> None:
    with pytest.raises(ValueError, match="continuation"):
        factory()


def test_catalog_predicates_are_canonical_and_bounded() -> None:
    with pytest.raises(ValueError, match="start with a dot"):
        CatalogQuery(query_id="q", max_rows=1, terminal_extensions=("jsonl",))
    with pytest.raises(ValueError, match="lowercase"):
        CatalogQuery(query_id="q", max_rows=1, terminal_extensions=(".JSONL",))
    with pytest.raises(ValueError, match="canonical terminal suffixes"):
        CatalogQuery(query_id="q", max_rows=1, terminal_extensions=(".run.jsonl",))
    with pytest.raises(ValueError, match="unique"):
        CatalogQuery(query_id="q", max_rows=1, terminal_extensions=(".jsonl", ".jsonl"))
    with pytest.raises(ValueError, match="exact path-component"):
        CatalogQuery(query_id="q", max_rows=1, ancestor_names=("runs/.logs",))
    with pytest.raises(ValueError, match="exact path-component"):
        CatalogQuery(query_id="q", max_rows=1, ancestor_names=("runs\\logs",))
    with pytest.raises(ValueError, match="exact path-component"):
        CatalogQuery(query_id="q", max_rows=1, ancestor_names=(".",))
    with pytest.raises(ValueError, match="exact path-component"):
        CatalogQuery(query_id="q", max_rows=1, ancestor_names=("..",))
    with pytest.raises(ValueError, match="unique"):
        CatalogQuery(query_id="q", max_rows=1, ancestor_names=("runs", "runs"))
    with pytest.raises(ValueError, match="positive"):
        CatalogQuery(query_id="q", max_rows=1, size_less_than=0)


def test_catalog_terminal_suffix_has_one_explicit_cross_provider_rule() -> None:
    assert catalog_terminal_suffix("notes.txt") == ".txt"
    assert catalog_terminal_suffix("archive.tar.gz") == ".gz"
    assert catalog_terminal_suffix("..foo") == ".foo"
    assert catalog_terminal_suffix(".foo") == ""
    assert catalog_terminal_suffix("foo.") == ""


def test_catalog_records_preserve_signed_filesystem_mtimes() -> None:
    record = CatalogRecord(
        path="old.txt",
        logical_extension=".txt",
        size=1,
        mtime_ns=-1,
    )
    assert record.mtime_ns == -1


def test_state_vocabularies_match_the_native_contract_exactly() -> None:
    assert {phase.value for phase in LifecyclePhase} == {
        "opening",
        "discovering",
        "reconciling",
        "ready",
        "watching",
        "stopped",
        "failed",
    }
    assert {reason.value for reason in CoverageReason} == {
        "building",
        "budget",
        "cancelled",
        "inaccessible",
        "failed",
    }
    assert {freshness.value for freshness in Freshness} == {
        "fresh",
        "reconciling",
        "stale",
        "partial",
    }
    assert {source.value for source in SourceKind} == {
        "scanned",
        "revalidated",
        "journal_scoped",
        "cached",
    }
    assert {code.value for code in IssueCode} == {
        "permission",
        "disappeared",
        "invalid_metadata",
        "resource_budget",
        "observation_gap",
        "provider_failure",
    }


def test_state_requires_an_explanation_for_partial_coverage() -> None:
    with pytest.raises(ValueError, match="reason"):
        Coverage(complete=False)
    with pytest.raises(ValueError, match="complete"):
        Coverage(complete=True, reason=CoverageReason.BUILDING)


def test_configuration_and_command_bounds_are_enforced() -> None:
    with pytest.raises(ValueError, match="max_files must be a positive integer"):
        DiscoveryBudget(max_files=0)
    with pytest.raises(ValueError, match="max_files must be a positive integer"):
        DiscoveryBudget(max_files=cast(Any, True))
    with pytest.raises(ValueError, match="budget"):
        InventoryConfig(budget=cast(Any, 10))
    with pytest.raises(ValueError, match="change_queue_size must be positive"):
        InventoryConfig(change_queue_size=0)
    with pytest.raises(ValueError, match="registry"):
        InventoryConfig(registry_document="")
    with pytest.raises(ValueError, match="registry"):
        InventoryConfig(registry_document=cast(Any, None))
    with pytest.raises(ValueError, match="symlink"):
        InventoryConfig(follow_symlinks=True)
    with pytest.raises(ValueError, match="scope flags"):
        InventoryConfig(include_hidden=cast(Any, 0))
    with pytest.raises(ValueError, match="filesystem"):
        InventoryConfig(one_filesystem=True)
    with pytest.raises(ValueError, match="object kinds"):
        InventoryConfig(admitted_object_kinds=(AdmittedObjectKind.FILE,))
    with pytest.raises(ValueError, match="object kinds"):
        InventoryConfig(
            admitted_object_kinds=cast(
                Any,
                ("file", "directory", "symlink"),
            )
        )
    with pytest.raises(ValueError, match="hidden_allowlist"):
        InventoryConfig(hidden_allowlist=cast(Any, [".metabrowser"]))
    with pytest.raises(ValueError, match="watch_mode"):
        InventoryConfig(watch_mode=cast(Any, "sometimes"))
    for invalid_hidden_name in ("visible", ".", "..", ".nested/name", ".bad\\name", ".bad\x00name"):
        with pytest.raises(ValueError, match="exact hidden path-component"):
            InventoryConfig(hidden_allowlist=(invalid_hidden_name,))
    with pytest.raises(ValueError, match="at most 1024"):
        RefreshRequest(
            observations=tuple(RefreshObservation(path=str(index)) for index in range(1_025))
        )
    with pytest.raises(ValueError, match="at most 1024"):
        PriorityRequest(paths=tuple(str(index) for index in range(1_025)))
    with pytest.raises(ValueError, match="at most 1024"):
        ReadRequest(
            queries=tuple(
                EntryQuery(query_id=f"entry-{index}", path=str(index)) for index in range(1_025)
            )
        )
    with pytest.raises(ValueError, match="unique"):
        PriorityRequest(paths=("same", "same"))
    with pytest.raises(ValueError, match="nonnegative"):
        WorkCounters(entries_visited=-1)
    assert BoundaryMetrics().cpu_time_ns is None
    assert BoundaryMetrics(cpu_time_ns=0).cpu_time_ns == 0
    with pytest.raises(ValueError, match="nonnegative"):
        BoundaryMetrics(cpu_time_ns=-1)
    with pytest.raises(ValueError, match="nonnegative"):
        CountResult(CountKind.EXACT, -1)


def test_query_work_and_count_bounds_are_enforced() -> None:
    query_factories: tuple[Callable[[int], object], ...] = (
        lambda value: DirectoryQuery(query_id="directory", max_work=value),
        lambda value: FilteredTreeQuery(query_id="filtered", max_work=value),
        lambda value: RollupQuery(query_id="rollup", max_work=value),
        lambda value: NavigationQuery(query_id="navigation", max_work=value),
        lambda value: RecentQuery(
            query_id="recent",
            max_rows=1,
            as_of_ns=1,
            max_work=value,
        ),
        lambda value: CatalogQuery(query_id="catalog", max_rows=1, max_work=value),
    )
    for factory in query_factories:
        with pytest.raises(ValueError, match="positive"):
            factory(0)
        with pytest.raises(ValueError, match="at most"):
            factory(MAX_ASSEMBLED_ROWS + 1)

    for count_cap in (0, MAX_COUNT_CAP + 1):
        with pytest.raises(ValueError, match="count_cap"):
            RecentQuery(
                query_id="recent",
                max_rows=1,
                as_of_ns=1,
                count_cap=count_cap,
            )
        with pytest.raises(ValueError, match="count_cap"):
            CatalogQuery(query_id="catalog", max_rows=1, count_cap=count_cap)


def test_recent_filter_uses_the_query_observation_time() -> None:
    assert RecentQuery(query_id="default", max_rows=1, as_of_ns=1).filter == InventoryFilter(
        include_ignored=False
    )
    selection = InventoryFilter(recency_seconds=10, as_of_ns=2)
    assert (
        RecentQuery(
            query_id="recent",
            max_rows=1,
            as_of_ns=2,
            filter=selection,
        ).filter
        is selection
    )
    with pytest.raises(ValueError, match="filter as_of_ns must match"):
        RecentQuery(
            query_id="recent",
            max_rows=1,
            as_of_ns=1,
            filter=selection,
        )


def test_inventory_scope_fingerprint_is_portable_and_semantic() -> None:
    first = InventoryConfig(
        budget=DiscoveryBudget(max_files=10),
        hidden_allowlist=(".z", ".a"),
    )
    reordered = InventoryConfig(
        budget=DiscoveryBudget(max_files=20),
        hidden_allowlist=(".a", ".z"),
        admitted_object_kinds=(
            AdmittedObjectKind.SYMLINK,
            AdmittedObjectKind.DIRECTORY,
            AdmittedObjectKind.FILE,
        ),
    )
    changed = InventoryConfig(
        budget=DiscoveryBudget(max_files=10),
        hidden_allowlist=(".a", ".雪"),
    )
    reformatted_registry = InventoryConfig(
        registry_document=f"{load_file_type_registry_document()}\n",
        hidden_allowlist=(".a", ".z"),
    )

    digest = inventory_scope_fingerprint(first)
    assert digest == inventory_scope_fingerprint(reordered)
    assert digest != inventory_scope_fingerprint(changed)
    assert digest == inventory_scope_fingerprint(reformatted_registry)
    assert inventory_scope_fingerprint(changed) == (
        "9e6928332861f2f6a485dcffabfac6a6c8a1f0ecb4e080684f7dcddce28dfdcd"
    )
    assert len(digest) == 64
    assert all(character in "0123456789abcdef" for character in digest)


@pytest.mark.parametrize("provider_factory", PROVIDER_FACTORIES)
def test_provider_derives_registry_identity_from_supplied_content(
    provider_factory: Callable[[], InventoryBackend],
    tmp_path: Path,
) -> None:
    registry_document = load_file_type_registry_document()
    changed_registry = next_registry_revision(registry_document)

    async def identity(config: InventoryConfig) -> EngineVersion:
        handle = await _open_settled_provider(provider_factory, tmp_path, config=config)
        try:
            return (await handle.read(ReadRequest())).version
        finally:
            await handle.close()

    baseline = asyncio.run(identity(InventoryConfig(watch_mode="off")))
    reformatted = asyncio.run(
        identity(
            InventoryConfig(
                registry_document=f"{registry_document}\n",
                watch_mode="off",
            )
        )
    )
    changed = asyncio.run(
        identity(
            InventoryConfig(
                registry_document=changed_registry,
                watch_mode="off",
            )
        )
    )

    assert baseline.scope_fingerprint == reformatted.scope_fingerprint
    assert baseline.semantic_fingerprint == reformatted.semantic_fingerprint
    assert baseline.scope_fingerprint == changed.scope_fingerprint
    assert baseline.semantic_fingerprint != changed.semantic_fingerprint


@pytest.mark.parametrize("provider_factory", PROVIDER_FACTORIES)
def test_provider_uses_supplied_registry_content_for_classification(
    provider_factory: Callable[[], InventoryBackend],
    tmp_path: Path,
) -> None:
    (tmp_path / "note.md").write_text("# Note\n", encoding="utf-8")
    registry_document = load_file_type_registry_document()
    changed_registry = registry_document.replace(
        'id = "python"\nfamily = "python"\ncontent_family = "code"',
        'id = "python"\nfamily = "markdown"\ncontent_family = "code"',
        1,
    ).replace(
        'id = "markdown"\nfamily = "markdown"\ncontent_family = "markup"',
        'id = "markdown"\nfamily = "python"\ncontent_family = "markup"',
        1,
    )
    assert changed_registry != registry_document

    async def markdown_group(config: InventoryConfig) -> str:
        handle = await _open_settled_provider(provider_factory, tmp_path, config=config)
        try:
            read = await handle.read(
                ReadRequest(
                    queries=(
                        RollupQuery(
                            query_id="rollup",
                            max_depth=2,
                            max_nodes=20,
                            top=20,
                            extension_top=20,
                        ),
                    )
                )
            )
            projection = cast("RollupProjection", read.projection("rollup"))
            assert projection.payload is not None
            breakdown = cast("dict[str, object]", projection.payload["file_type_breakdown"])
            groups = cast("list[dict[str, object]]", breakdown["groups"])
            for group in groups:
                families = cast("list[dict[str, object]]", group["families"])
                for family in families:
                    extensions = cast("list[dict[str, object]]", family["extensions"])
                    if any(extension["extension"] == ".md" for extension in extensions):
                        return cast(str, group["id"])
            raise AssertionError("the Markdown extension is absent from the rollup")
        finally:
            await handle.close()

    baseline = asyncio.run(markdown_group(InventoryConfig(watch_mode="off")))
    changed = asyncio.run(
        markdown_group(
            InventoryConfig(
                registry_document=changed_registry,
                watch_mode="off",
            )
        )
    )

    assert baseline == "docs"
    assert changed == "code"


@pytest.mark.parametrize("path", ("/absolute", "a//b", "a/./b", "a/../b", "a\\b", "a\x00b"))
def test_path_bearing_contract_records_reject_noncanonical_paths(path: str) -> None:
    with pytest.raises(ValueError, match="canonical POSIX-relative"):
        EntryQuery(query_id="entry", path=path)
    with pytest.raises(ValueError, match="canonical POSIX-relative"):
        DirectoryQuery(query_id="directory", path=path)
    with pytest.raises(ValueError, match="canonical POSIX-relative"):
        FilteredTreeQuery(query_id="filtered", path=path)
    with pytest.raises(ValueError, match="canonical POSIX-relative"):
        RollupQuery(query_id="rollup", path=path)
    with pytest.raises(ValueError, match="canonical POSIX-relative"):
        RefreshObservation(path=path)
    with pytest.raises(ValueError, match="canonical POSIX-relative"):
        PriorityRequest(paths=(path,))
    with pytest.raises(ValueError, match="canonical POSIX-relative"):
        CatalogRecord(path=path, logical_extension="", size=0, mtime_ns=0)
    with pytest.raises(ValueError, match="canonical POSIX-relative"):
        RecentRecord(path=path, ext="", size=0, mtime_ns=0)
    with pytest.raises(ValueError, match="canonical POSIX-relative"):
        InventoryEntry(
            path=path,
            parent="",
            name="entry",
            type=EntryType.FILE,
            ext="",
            size=0,
            mtime_ns=0,
        )
    with pytest.raises(ValueError, match="canonical POSIX-relative"):
        InventoryIssue(code=IssueCode.PROVIDER_FAILURE, detail="failed", path=path)
    with pytest.raises(ValueError, match="canonical POSIX-relative"):
        RecentProjection(
            query_id="recent",
            entries=(),
            total_matches=CountResult(CountKind.EXACT, 0),
            gitignored_directories=(path,),
        )


def test_entry_identity_and_refresh_receipts_are_self_consistent() -> None:
    version = EngineVersion(
        session="session-a",
        sequence=1,
        scope_fingerprint="scope",
        semantic_fingerprint="semantics",
    )
    with pytest.raises(ValueError, match="one identity"):
        InventoryEntry(
            path="directory/file.txt",
            parent="wrong",
            name="file.txt",
            type=EntryType.FILE,
            ext=".txt",
            size=0,
            mtime_ns=0,
        )
    with pytest.raises(ValueError, match="both accepted and rejected"):
        RefreshReceipt(
            version=version,
            accepted_paths=("same",),
            rejected_paths=("same",),
        )
    with pytest.raises(ValueError, match="at most"):
        RefreshReceipt(
            version=version,
            accepted_paths=tuple(f"path-{index}" for index in range(MAX_COMMAND_PATHS + 1)),
        )


def test_lifecycle_diagnostics_are_bounded_before_crossing_provider_boundaries() -> None:
    with pytest.raises(ValueError, match="UTF-8 bytes"):
        InventoryIssue(
            code=IssueCode.PROVIDER_FAILURE,
            detail="x" * (MAX_ISSUE_DETAIL_BYTES + 1),
        )


def test_the_canonical_path_is_total_and_injective() -> None:
    """Every name has a canonical form, and two names never collide on one.

    This replaced a contract in which a provider could report that some entries had no
    canonical form, with an omission count and bounded escaped examples, leaving the
    consumer to treat a directory as two populations. Totality removes the second
    population rather than describing it.
    """

    undecodable = b"x\xff.txt".decode("utf-8", "surrogateescape")
    assert canonical_inventory_name(undecodable) == "x%FF.txt"
    assert canonical_inventory_name("README.md") == "README.md"

    # `%` escapes too, or `x%FF.txt` on disk and the escape of `x\xff.txt` would be one
    # string, and the page could not say which file a row came from.
    assert canonical_inventory_name("x%FF.txt") == "x%25FF.txt"
    assert canonical_inventory_name(undecodable) != canonical_inventory_name("x%FF.txt")

    assert canonical_inventory_path(f"a/{undecodable}/b") == "a/x%FF.txt/b"

    # The point of escaping: the result is orderable. The raw name is not, because
    # encoding a surrogate as UTF-8 raises, so one such file made a whole directory
    # unlistable.
    assert canonical_inventory_name(undecodable).encode("utf-8") == b"x%FF.txt"
    with pytest.raises(UnicodeEncodeError):
        undecodable.encode("utf-8")

    # A canonical path is the escaped form, so the boundary rejects a raw platform name
    # rather than accepting one and ordering it inconsistently later.
    with pytest.raises(ValueError, match="escaped"):
        require_canonical_inventory_path(undecodable, "path", allow_root=False)
    require_canonical_inventory_path(
        canonical_inventory_name(undecodable), "path", allow_root=False
    )


def test_the_walker_escapes_on_the_way_in_and_the_boundary_passes_through() -> None:
    """The store keys the canonical identity; the read boundary has no encoding left.

    This is the reverse of the arrangement it replaced, where the store held raw platform
    names and the boundary escaped three fields of every row of every read. Escaping once
    per entry, in the walker, costs strictly less -- and, the reason it changed, it makes
    the store's keys the same strings the contract's queries carry, so an inbound lookup
    cannot silently miss the entry it names.

    Synthesised rather than written to disk, because APFS rejects a filename that is not
    valid UTF-8, so the case this covers cannot be created on the machine that most often
    runs these tests. It is reachable on Linux, which is where it would otherwise be found
    the hard way.
    """

    from metabrowser.fs_record import FsEntry
    from metabrowser.inventory_engine.providers.python_inventory import _semantic_entry

    undecodable = b"x\xff.txt".decode("utf-8", "surrogateescape")
    canonical = canonical_inventory_name(undecodable)
    assert canonical == "x%FF.txt"

    # What the walker stores, having escaped the name it got from `scandir`.
    stored = FsEntry(
        path=f"src/{canonical}",
        parent="src",
        name=canonical,
        type="file",
        ext=".txt",
        kind="file",
        size=1,
        mtime_ns=1,
        mtime_hash="",
        active=False,
    )

    row = _semantic_entry(stored)
    assert row.path == "src/x%FF.txt"
    assert row.name == "x%FF.txt"
    assert row.parent == "src"

    # Pass-through, not a second escape: escaping an already-canonical name again would
    # publish `x%25FF.txt`, an identity that names nothing.
    assert row.path is stored.path
    assert row.name is stored.name

    # And the identity inverts back to the platform name the filesystem answers to.
    assert native_inventory_name(row.name) == undecodable


def test_a_percent_in_a_filename_round_trips_through_the_identity() -> None:
    """A literal `%` is the plain-ASCII case that made the escape need an inverse.

    `report%20final.txt` is what a URL-derived download is called. It escapes to
    `report%2520final.txt`, and without an inverse that identity resolved to nothing:
    the folder listed, the entry expanded empty, and a refresh receipt reported
    `accepted` for a path it could not verify.
    """

    native = "report%20final.txt"
    canonical = canonical_inventory_name(native)
    assert canonical == "report%2520final.txt"
    assert native_inventory_name(canonical) == native

    # A tree may genuinely hold a file *named* `%41`. Its identity is `%2541`, so the
    # bare `%41` is not in the image of the escaper and must resolve to nothing rather
    # than to that file.
    assert canonical_inventory_name("%41") == "%2541"
    assert native_inventory_name("%41") is None


def test_lifecycle_issue_lists_are_bounded() -> None:
    issue = InventoryIssue(code=IssueCode.PROVIDER_FAILURE, detail="failed")
    with pytest.raises(ValueError, match="at most"):
        IndexState(
            phase=LifecyclePhase.FAILED,
            coverage=Coverage(complete=False, reason=CoverageReason.FAILED),
            freshness=Freshness.PARTIAL,
            source=SourceKind.SCANNED,
            issues=(issue,) * (MAX_INVENTORY_ISSUES + 1),
        )


def test_change_batches_are_bounded_and_reset_dominates_dirtiness() -> None:
    version = EngineVersion(
        session="session-a",
        sequence=2,
        scope_fingerprint="scope",
        semantic_fingerprint="semantics",
    )
    state = IndexState(
        phase=LifecyclePhase.DISCOVERING,
        coverage=Coverage(complete=False, reason=CoverageReason.BUILDING),
        freshness=Freshness.PARTIAL,
        source=SourceKind.SCANNED,
    )
    cursor = ChangeCursor(session="session-a", sequence=2)
    with pytest.raises(ValueError, match="at most 1024"):
        ChangeBatch(
            version=version,
            cursor=cursor,
            state=state,
            dirty_paths=tuple(str(index) for index in range(1_025)),
        )
    with pytest.raises(ValueError, match="reset replaces"):
        ChangeBatch(
            version=version,
            cursor=cursor,
            state=state,
            reset=True,
            dirty_paths=("changed",),
        )
    with pytest.raises(ValueError, match="must also be dirty paths"):
        ChangeBatch(
            version=version,
            cursor=cursor,
            state=state,
            non_file_paths=("changed",),
        )


def test_version_and_cursor_share_a_session() -> None:
    version = EngineVersion(
        session="session-a",
        sequence=2,
        scope_fingerprint="scope",
        semantic_fingerprint="semantics",
    )
    state = IndexState(
        phase=LifecyclePhase.WATCHING,
        coverage=Coverage(complete=True),
        freshness=Freshness.FRESH,
        source=SourceKind.SCANNED,
    )
    with pytest.raises(ValueError, match="same session"):
        ReadResult(
            version=version,
            cursor=ChangeCursor(session="session-b", sequence=2),
            state=state,
            projections=(),
            work=WorkCounters(),
        )
    assert version.cursor == ChangeCursor.from_version(version)

    limited = ReadResult(
        version=version,
        cursor=version.cursor,
        state=state,
        projections=(
            QueryLimitProjection(
                query_id="catalog",
                query_kind=QueryKind.CATALOG,
                max_work=10,
                rows_visited=10,
            ),
        ),
        work=WorkCounters(rows_visited=10),
    )
    with pytest.raises(QueryWorkLimitError, match="catalog query"):
        limited.completed_projection("catalog")


def test_recent_truncation_is_derived_from_the_projection_rows() -> None:
    complete = RecentProjection(
        query_id="complete",
        entries=(),
        total_matches=CountResult(CountKind.EXACT, 0),
    )
    truncated = RecentProjection(
        query_id="truncated",
        entries=(),
        total_matches=CountResult(CountKind.EXACT, 1),
    )
    capped = RecentProjection(
        query_id="capped",
        entries=(),
        total_matches=CountResult(CountKind.AT_LEAST, 0),
    )
    assert complete.truncated is False
    assert truncated.truncated is True
    assert capped.truncated is True


class _Handle:
    async def read(self, request: ReadRequest) -> ReadResult:
        raise NotImplementedError

    async def changes(self, *, after: ChangeCursor | None) -> AsyncIterator[ChangeBatch]:
        if False:
            yield

    async def refresh(self, request: RefreshRequest) -> RefreshReceipt:
        return RefreshReceipt(
            version=EngineVersion(
                session="protocol",
                sequence=0,
                scope_fingerprint="scope",
                semantic_fingerprint="semantics",
            ),
            accepted_paths=request.paths,
        )

    async def prioritize(self, request: PriorityRequest) -> None:
        return None

    async def close(self) -> None:
        return None


class _Backend:
    async def open(self, root: Path, config: InventoryConfig) -> InventoryHandle:
        return _Handle()


def test_protocols_are_structural_and_provider_neutral() -> None:
    assert isinstance(_Handle(), InventoryHandle)
    assert isinstance(_Backend(), InventoryBackend)

    source = inspect.getsource(__import__("metabrowser.inventory_engine.contract", fromlist=["*"]))
    imported_modules: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            imported_modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            imported_modules.add(node.module)
    # `metabrowser.inventory` was the pre-refactor singleton and no longer
    # exists, so guarding that name guards nothing. What the rule is actually
    # for is that the contract must not name a concrete provider or the
    # delivery layer.
    assert not imported_modules & {
        "starlette",
        "metabrowser.events",
        "metabrowser.inventory_engine.factory",
        "metabrowser.inventory_engine.providers.python_inventory",
        "metabrowser.sse",
    }


@pytest.mark.parametrize("provider_factory", PROVIDER_FACTORIES)
def test_checkpoint_read_returns_only_a_coherent_constant_work_envelope(
    provider_factory: Callable[[], InventoryBackend],
    tmp_path: Path,
) -> None:
    (tmp_path / "file.txt").write_text("content", encoding="utf-8")

    async def run() -> None:
        handle = await _open_settled_provider(provider_factory, tmp_path)
        try:
            checkpoint = await handle.read(ReadRequest())
            assert checkpoint.projections == ()
            assert checkpoint.version.session == checkpoint.cursor.session
            assert checkpoint.version.sequence == checkpoint.cursor.sequence
            assert checkpoint.state.phase in _SERVING_PHASES
            assert checkpoint.work.entries_visited == 0
            assert checkpoint.work.directories_read == 0
            assert checkpoint.work.rows_returned == 0
        finally:
            await handle.close()

    asyncio.run(run())


@pytest.mark.parametrize("provider_factory", PROVIDER_FACTORIES)
def test_paged_time_dependent_reads_reuse_one_as_of(
    provider_factory: Callable[[], InventoryBackend],
    tmp_path: Path,
) -> None:
    for index, mtime_ns in enumerate((210_000_000_000, 220_000_000_000, 230_000_000_000)):
        path = tmp_path / f"recent-{index}.txt"
        path.write_text(str(index), encoding="utf-8")
        os.utime(path, ns=(mtime_ns, mtime_ns))

    async def run() -> tuple[str, ...]:
        handle = await _open_settled_provider(provider_factory, tmp_path)
        try:
            as_of_ns = 300_000_000_000
            for _attempt in range(_PROVIDER_PAGE_ATTEMPTS):
                after: str | None = None
                version: EngineVersion | None = None
                paths: list[str] = []
                try:
                    while True:
                        result = await handle.read(
                            ReadRequest(
                                queries=(
                                    FilteredTreeQuery(
                                        query_id="recent-page",
                                        max_depth=1,
                                        max_rows=1,
                                        after=after,
                                        filter=InventoryFilter(
                                            recency_seconds=100,
                                            as_of_ns=as_of_ns,
                                        ),
                                    ),
                                ),
                                at_version=version,
                            )
                        )
                        if version is None:
                            version = result.version
                        projection = cast(
                            "FilteredTreeProjection",
                            result.projection("recent-page"),
                        )
                        paths.extend(entry.path for entry in projection.entries)
                        after = projection.next_page
                        if after is None:
                            return tuple(paths)
                except VersionUnavailableError:
                    continue
            raise AssertionError("the provider version moved during all page attempts")
        finally:
            await handle.close()

    assert asyncio.run(run()) == (
        "recent-0.txt",
        "recent-1.txt",
        "recent-2.txt",
    )


@pytest.mark.parametrize("provider_factory", PROVIDER_FACTORIES)
def test_provider_semantic_digest(
    provider_factory: Callable[[], InventoryBackend],
    tmp_path: Path,
) -> None:
    """Every provider must produce the same normalized filesystem semantics.

    The digest holds filesystem facts, not who answered: a provider's name and whether its
    observer is live are its own, and the Python provider's are pinned in
    `tests/test_python_inventory_provider.py`.
    """

    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (tmp_path / ".gitignore").write_text("ignored/\n", encoding="utf-8")
    tracked = tmp_path / "tracked"
    tracked.mkdir()
    bundle = tracked / "bundle.min.js"
    bundle.write_text("code", encoding="utf-8")
    readme = tracked / "README"
    readme.write_text("readme", encoding="utf-8")
    ignored = tmp_path / "ignored"
    ignored.mkdir()
    cache = ignored / "cache.bin"
    cache.write_text("xxx", encoding="utf-8")
    os.utime(bundle, ns=(4_000_000_000, 4_000_000_000))
    os.utime(readme, ns=(3_000_000_000, 3_000_000_000))
    os.utime(cache, ns=(2_000_000_000, 2_000_000_000))
    try:
        (tmp_path / "bundle-link").symlink_to("tracked/bundle.min.js")
    except OSError as error:  # pragma: no cover - unsupported Windows policy
        pytest.skip(f"symlinks are unavailable: {error}")

    async def run() -> dict[str, object]:
        handle = await _open_settled_provider(provider_factory, tmp_path)
        try:
            result = await handle.read(
                ReadRequest(
                    queries=(
                        EntryQuery(query_id="link", path="bundle-link"),
                        DirectoryQuery(
                            query_id="directory",
                            max_depth=3,
                            max_rows=100,
                        ),
                        FilteredTreeQuery(
                            query_id="filtered",
                            max_depth=3,
                            max_rows=100,
                            filter=InventoryFilter(
                                extensions=(".min.js",),
                                include_ignored=False,
                            ),
                        ),
                        RollupQuery(
                            query_id="rollup",
                            max_depth=3,
                            max_nodes=100,
                            top=20,
                            extension_top=20,
                        ),
                        NavigationQuery(query_id="navigation", max_rows=20),
                        RecentQuery(
                            query_id="recent",
                            max_rows=20,
                            as_of_ns=10**30,
                            filter=InventoryFilter(include_ignored=True),
                        ),
                        CatalogQuery(
                            query_id="catalog",
                            max_rows=20,
                            include_ignored=False,
                        ),
                        DiagnosticsQuery(query_id="diagnostics"),
                    )
                )
            )
            link = cast("EntryProjection", result.projection("link"))
            directory = cast("DirectoryProjection", result.projection("directory"))
            filtered = cast("FilteredTreeProjection", result.projection("filtered"))
            rollup = cast("RollupProjection", result.projection("rollup"))
            navigation = cast("NavigationProjection", result.projection("navigation"))
            recent = cast("RecentProjection", result.projection("recent"))
            catalog = cast("CatalogProjection", result.projection("catalog"))
            diagnostics = cast(
                "DiagnosticsProjection",
                result.projection("diagnostics"),
            )

            assert link.presence is EntryPresence.PRESENT
            assert link.entry is not None
            assert rollup.payload is not None
            assert set(rollup.payload) == {
                "node",
                "ext_tallies",
                "file_type_breakdown",
            }
            validate_rollup_result(rollup.payload)
            assert set(navigation.payload) == {
                "summary",
                "file_type_registry",
                "extensions",
                "canonical_extensions",
                "type_families",
                "type_presets",
                "recency_tallies",
                "oldest_mtime_ns",
                "newest_mtime_ns",
            }
            rollup_node = cast("dict[str, object]", rollup.payload["node"])
            rollup_children = cast("list[dict[str, object]]", rollup_node["children"])
            navigation_summary = navigation.payload["summary"]
            assert result.state.phase in _SERVING_PHASES
            return {
                "state": (
                    result.state.coverage.complete,
                    result.state.freshness.value,
                    result.state.source.value,
                ),
                "link": _entry_semantics(link.entry),
                "directory": tuple(_entry_semantics(entry) for entry in directory.entries),
                "filtered": (
                    tuple(entry.path for entry in filtered.entries),
                    filtered.matching_files,
                    filtered.matching_bytes,
                ),
                "rollup": (
                    rollup_node["total_files"],
                    rollup_node["total_size"],
                    rollup_node["unignored_files"],
                    rollup_node["unignored_size"],
                    tuple(
                        (
                            child["name"],
                            child["type"],
                            child.get("total_files"),
                            child.get("total_size"),
                            child.get("unignored_files"),
                            child.get("unignored_size"),
                            child.get("gitignored", False),
                        )
                        for child in rollup_children
                    ),
                ),
                "navigation": navigation_summary,
                "recent": tuple(entry.path for entry in recent.entries),
                "catalog": tuple(
                    (record.path, record.logical_extension, record.size)
                    for record in catalog.records
                ),
                "contract": diagnostics.payload.contract,
            }
        finally:
            await handle.close()

    actual = asyncio.run(run())
    expected = {
        "state": (True, "fresh", "scanned"),
        "link": ("bundle-link", "symlink", "", None, False, None, None, None, None, None),
        "directory": (
            ("ignored", "dir", "", None, True, 1, 3, 0, 0, False),
            ("tracked", "dir", "", None, False, 2, 10, 2, 10, False),
            ("bundle-link", "symlink", "", None, False, None, None, None, None, None),
            ("ignored/cache.bin", "file", ".bin", 3, True, None, None, None, None, None),
            ("tracked/README", "file", "", 6, False, None, None, None, None, None),
            (
                "tracked/bundle.min.js",
                "file",
                ".min.js",
                4,
                False,
                None,
                None,
                None,
                None,
                None,
            ),
        ),
        "filtered": (("tracked", "tracked/bundle.min.js"), 1, 4),
        "rollup": (
            3,
            13,
            2,
            10,
            (
                ("tracked", "dir", 2, 10, 2, 10, False),
                ("ignored", "dir", 1, 3, 0, 0, True),
            ),
        ),
        "navigation": {
            "files": 2,
            "size": 10,
            "ignored_files": 1,
            "ignored_size": 3,
        },
        "recent": ("tracked/bundle.min.js", "tracked/README", "ignored/cache.bin"),
        "catalog": (
            ("tracked/README", "", 6),
            ("tracked/bundle.min.js", ".min.js", 4),
        ),
        "contract": "inventory-provider-v1",
    }
    assert actual == expected, actual


@pytest.mark.parametrize("provider_factory", PROVIDER_FACTORIES)
def test_provider_budget_stop_is_explicit_and_absence_remains_unknown(
    provider_factory: Callable[[], InventoryBackend],
    tmp_path: Path,
) -> None:
    """At its budget a provider stops, and what it did not reach stays unknown.

    Which files a stop retains is the provider's, so this reads them back rather than
    naming them, and the Python provider's are pinned in
    `tests/test_python_inventory_provider.py`. Refresh still verifies a retained file and
    rejects one discovery never reached.
    """

    names = ("a.txt", "b.txt", "c.txt", "d.txt", "z.txt")
    max_files = 2
    for name in names:
        (tmp_path / name).write_text(name, encoding="utf-8")

    async def run() -> tuple[
        IndexState, set[str], int, dict[str, EntryPresence], RefreshReceipt, RefreshReceipt
    ]:
        handle = await _open_settled_provider(
            provider_factory,
            tmp_path,
            config=InventoryConfig(budget=DiscoveryBudget(max_files=max_files)),
        )
        try:
            result = await handle.read(
                ReadRequest(
                    queries=(
                        CatalogQuery(query_id="catalog", max_rows=len(names)),
                        DiagnosticsQuery(query_id="diagnostics"),
                        *(EntryQuery(query_id=name, path=name) for name in names),
                    )
                )
            )
            catalog = cast("CatalogProjection", result.projection("catalog"))
            diagnostics = cast("DiagnosticsProjection", result.projection("diagnostics"))
            retained = {record.path for record in catalog.records}
            presence = {
                name: cast("EntryProjection", result.projection(name)).presence for name in names
            }
            assert retained, "a budget-stopped catalog retained no file to refresh"
            (tmp_path / min(retained)).write_text("updated", encoding="utf-8")
            retained_receipt = await handle.refresh(
                RefreshRequest(observations=(RefreshObservation(path=min(retained)),))
            )
            unreached_receipt = await handle.refresh(
                RefreshRequest(observations=(RefreshObservation(path=min(set(names) - retained)),))
            )
            return (
                result.state,
                retained,
                diagnostics.payload.files_indexed,
                presence,
                retained_receipt,
                unreached_receipt,
            )
        finally:
            await handle.close()

    state, retained, files_indexed, presence, retained_receipt, unreached_receipt = asyncio.run(
        run()
    )
    assert state.phase is LifecyclePhase.STOPPED
    assert state.coverage == Coverage(complete=False, reason=CoverageReason.BUDGET)
    assert {issue.code for issue in state.issues} == {IssueCode.RESOURCE_BUDGET}
    assert len(retained) == files_indexed == max_files
    assert presence == {
        name: EntryPresence.PRESENT if name in retained else EntryPresence.UNKNOWN for name in names
    }
    assert (retained_receipt.accepted_paths, retained_receipt.rejected_paths) == (
        (min(retained),),
        (),
    )
    assert (unreached_receipt.accepted_paths, unreached_receipt.rejected_paths) == (
        (),
        (min(set(names) - retained),),
    )


@pytest.mark.parametrize("provider_factory", PROVIDER_FACTORIES)
def test_directory_pages_are_lossless_when_directories_outnumber_file_budget(
    provider_factory: Callable[[], InventoryBackend],
    tmp_path: Path,
) -> None:
    expected = {f"directory-{index}" for index in range(7)}
    for path in expected:
        (tmp_path / path).mkdir()

    async def run() -> set[str]:
        handle = await _open_settled_provider(
            provider_factory,
            tmp_path,
            config=InventoryConfig(
                budget=DiscoveryBudget(max_files=1),
                watch_mode="off",
            ),
        )
        try:
            seen: set[str] = set()
            after: str | None = None
            pinned: EngineVersion | None = None
            while True:
                result = await handle.read(
                    ReadRequest(
                        queries=(
                            DirectoryQuery(
                                query_id="tree",
                                max_depth=2,
                                max_rows=2,
                                after=after,
                            ),
                        ),
                        at_version=pinned,
                    )
                )
                projection = result.projection("tree")
                assert isinstance(projection, DirectoryProjection)
                pinned = result.version if pinned is None else pinned
                assert result.version == pinned
                assert not (seen & {entry.path for entry in projection.entries})
                seen.update(entry.path for entry in projection.entries)
                after = projection.next_page
                if after is None:
                    return seen
        finally:
            await handle.close()

    assert asyncio.run(run()) == expected


@pytest.mark.parametrize("provider_factory", PROVIDER_FACTORIES)
def test_filtered_tree_and_recent_share_filter_semantics_before_caps(
    provider_factory: Callable[[], InventoryBackend],
    tmp_path: Path,
) -> None:
    """Both projections apply the shared file predicates to the full population."""

    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (tmp_path / ".gitignore").write_text("scope/ignored/\n", encoding="utf-8")
    scope = tmp_path / "scope"
    scope.mkdir()
    ignored = scope / "ignored"
    ignored.mkdir()

    files = {
        "00-wrong.txt": (b"wrong type", 99_000_000_000),
        "01-too-small.js": (b"tiny", 98_000_000_000),
        "02-too-old.js": (b"old enough", 89_000_000_000),
        "10-current.js": (b"exact", 91_000_000_000),
        "20-bundle.min.js": (b"compound", 92_000_000_000),
        "README": (b"basename", 93_000_000_000),
    }
    for name, (content, mtime_ns) in files.items():
        path = scope / name
        path.write_bytes(content)
        os.utime(path, ns=(mtime_ns, mtime_ns))
    ignored_path = ignored / "newest.js"
    ignored_path.write_bytes(b"ignored")
    os.utime(ignored_path, ns=(100_000_000_000, 100_000_000_000))

    as_of_ns = 100_000_000_000
    expected = {
        "scope/10-current.js",
        "scope/20-bundle.min.js",
        "scope/README",
    }

    async def run() -> tuple[FilteredTreeProjection, RecentProjection]:
        selection = InventoryFilter(
            extensions=(".JS",),
            filenames=("readme",),
            recency_seconds=10,
            minimum_size=5,
            include_ignored=False,
            as_of_ns=as_of_ns,
        )
        handle = await _open_settled_provider(
            provider_factory,
            tmp_path,
            config=InventoryConfig(watch_mode="off"),
        )
        try:
            result = await handle.read(
                ReadRequest(
                    queries=(
                        FilteredTreeQuery(
                            query_id="filtered",
                            path="scope",
                            max_depth=2,
                            max_rows=len(expected),
                            filter=selection,
                        ),
                        RecentQuery(
                            query_id="recent",
                            prefix="scope/",
                            max_rows=len(expected),
                            count_cap=len(expected),
                            as_of_ns=as_of_ns,
                            filter=selection,
                        ),
                    )
                )
            )
            filtered = result.projection("filtered")
            recent = result.projection("recent")
            assert isinstance(filtered, FilteredTreeProjection)
            assert isinstance(recent, RecentProjection)
            return filtered, recent
        finally:
            await handle.close()

    filtered, recent = asyncio.run(run())
    filtered_paths = {entry.path for entry in filtered.entries if entry.type is EntryType.FILE}
    recent_paths = {entry.path for entry in recent.entries}
    assert filtered_paths == recent_paths == expected
    assert (filtered.matching_leaves, filtered.matching_files, filtered.matching_bytes) == (
        3,
        3,
        21,
    )
    assert filtered.next_page is None
    assert recent.total_matches == CountResult(CountKind.EXACT, 3)


@pytest.mark.parametrize("provider_factory", PROVIDER_FACTORIES)
def test_catalog_predicate_semantics_are_runtime_independent_and_exact(
    provider_factory: Callable[[], InventoryBackend],
    tmp_path: Path,
) -> None:
    for name in (".foo", "..foo", "foo.", "plain.foo"):
        (tmp_path / name).write_text(name, encoding="utf-8")

    async def run() -> set[str]:
        handle = await _open_settled_provider(
            provider_factory,
            tmp_path,
            config=InventoryConfig(
                hidden_allowlist=(".foo", "..foo"),
                watch_mode="off",
            ),
        )
        try:
            result = await handle.read(
                ReadRequest(
                    queries=(
                        CatalogQuery(
                            query_id="catalog",
                            max_rows=10,
                            terminal_extensions=(".foo",),
                        ),
                    )
                )
            )
            projection = result.projection("catalog")
            assert isinstance(projection, CatalogProjection)
            return {record.path for record in projection.records}
        finally:
            await handle.close()

    assert asyncio.run(run()) == {"..foo", "plain.foo"}


@pytest.mark.parametrize("provider_factory", PROVIDER_FACTORIES)
def test_catalog_pages_are_lossless_without_suffix_counts(
    provider_factory: Callable[[], InventoryBackend],
    tmp_path: Path,
) -> None:
    expected = {f"file-{index}.txt" for index in range(7)}
    for path in expected:
        (tmp_path / path).write_text(path, encoding="utf-8")

    async def run() -> set[str]:
        handle = await _open_settled_provider(
            provider_factory,
            tmp_path,
            config=InventoryConfig(
                budget=DiscoveryBudget(max_files=10),
                watch_mode="off",
            ),
        )
        try:
            seen: set[str] = set()
            after: str | None = None
            pinned: EngineVersion | None = None
            while True:
                result = await handle.read(
                    ReadRequest(
                        queries=(
                            CatalogQuery(
                                query_id="catalog",
                                max_rows=2,
                                after=after,
                            ),
                        ),
                        at_version=pinned,
                    )
                )
                projection = result.projection("catalog")
                assert isinstance(projection, CatalogProjection)
                pinned = result.version if pinned is None else pinned
                assert result.version == pinned
                assert not (seen & {record.path for record in projection.records})
                seen.update(record.path for record in projection.records)
                after = projection.next_page
                if after is None:
                    return seen
        finally:
            await handle.close()

    assert asyncio.run(run()) == expected


type _PageQuery = DirectoryQuery | FilteredTreeQuery | CatalogQuery
type _Page = DirectoryProjection | FilteredTreeProjection | CatalogProjection


def _page_query(kind: QueryKind, **bounds: Any) -> _PageQuery:
    if kind is QueryKind.DIRECTORY:
        return DirectoryQuery(query_id=kind, max_depth=1, **bounds)
    if kind is QueryKind.FILTERED_TREE:
        return FilteredTreeQuery(query_id=kind, max_depth=1, **bounds)
    return CatalogQuery(query_id=kind, **bounds)


def _page_rows(page: _Page) -> tuple[InventoryEntry | CatalogRecord, ...]:
    return page.records if isinstance(page, CatalogProjection) else page.entries


@pytest.mark.parametrize("provider_factory", PROVIDER_FACTORIES)
def test_provider_applies_work_bounds_to_continuation_pages(
    provider_factory: Callable[[], InventoryBackend],
    tmp_path: Path,
) -> None:
    """A continuation page carries its own work bound, and a refusal does not consume it.

    A small bound permits either a complete short page or a typed refusal with no rows.
    Only a refusal retries the same token under an adequate bound; a successful page
    advances to its own continuation. Either way, the pages assemble the reference
    answer. What each page is charged is the provider's; the Python provider's charges
    are pinned in `tests/test_python_inventory_provider.py`.
    """

    files = 6
    for index in range(files):
        (tmp_path / f"file-{index}.txt").write_text(str(index), encoding="utf-8")

    async def run() -> None:
        handle = await _open_settled_provider(
            provider_factory,
            tmp_path,
            config=InventoryConfig(watch_mode="off"),
        )
        try:
            for kind in (QueryKind.DIRECTORY, QueryKind.FILTERED_TREE, QueryKind.CATALOG):
                first = await handle.read(
                    ReadRequest(
                        queries=(
                            _page_query(kind, max_rows=2),
                            replace(_page_query(kind, max_rows=files + 1), query_id="whole"),
                        )
                    )
                )
                first_page = first.projection(kind)
                whole = first.projection("whole")
                assert isinstance(
                    first_page, (DirectoryProjection, FilteredTreeProjection, CatalogProjection)
                )
                assert isinstance(
                    whole, (DirectoryProjection, FilteredTreeProjection, CatalogProjection)
                )
                whole_rows = list(_page_rows(whole))
                whole_after = whole.next_page
                for _page in range(files):
                    if whole_after is None:
                        break
                    more = await handle.read(
                        ReadRequest(
                            queries=(
                                replace(
                                    _page_query(kind, max_rows=files + 1, after=whole_after),
                                    query_id="whole",
                                ),
                            ),
                            at_version=first.version,
                        )
                    )
                    more_page = more.projection("whole")
                    assert isinstance(
                        more_page,
                        (DirectoryProjection, FilteredTreeProjection, CatalogProjection),
                    )
                    whole_rows.extend(_page_rows(more_page))
                    whole_after = more_page.next_page
                assert whole_after is None, f"the {kind} unpaged answer did not end"
                after = first_page.next_page
                assert after is not None

                rows = list(_page_rows(first_page))
                for _page in range(files):
                    if after is None:
                        break
                    query = (
                        _page_query(kind, max_rows=4, max_work=1, after=after)
                        if _page == 0
                        else _page_query(kind, max_rows=4, after=after)
                    )
                    continued = await handle.read(
                        ReadRequest(
                            queries=(query,),
                            at_version=first.version,
                        )
                    )
                    assert continued.version == first.version
                    page = continued.projection(kind)
                    if isinstance(page, QueryLimitProjection):
                        assert _page == 0, page
                        assert (page.query_kind, page.max_work) == (kind, query.max_work)
                        assert page.rows_visited <= continued.work.rows_visited <= query.max_work
                        assert continued.work.rows_returned == 0
                        query = _page_query(kind, max_rows=4, after=after)
                        continued = await handle.read(
                            ReadRequest(queries=(query,), at_version=first.version)
                        )
                        assert continued.version == first.version
                        page = continued.projection(kind)
                    assert isinstance(
                        page, (DirectoryProjection, FilteredTreeProjection, CatalogProjection)
                    )
                    assert isinstance(page, type(first_page))
                    page_rows = _page_rows(page)
                    assert len(page_rows) <= query.max_rows
                    assert continued.work.rows_returned == len(page_rows)
                    assert (
                        continued.work.rows_returned
                        <= continued.work.rows_visited
                        <= query.max_work
                    )
                    assert page.next_page is None or page.next_page != after
                    rows.extend(page_rows)
                    after = page.next_page
                assert after is None, f"the {kind} pages did not end"
                assert rows == whole_rows, kind
        finally:
            await handle.close()

    asyncio.run(run())


@pytest.mark.parametrize("provider_factory", PROVIDER_FACTORIES)
def test_provider_returns_typed_query_limits_without_partial_answers(
    provider_factory: Callable[[], InventoryBackend],
    tmp_path: Path,
) -> None:
    """A query that cannot finish within `max_work` answers the typed limit, never a
    partial value of its ordinary type, and the read reports what the refusals charged.

    Recent has no continuation, so its answer must return all six files and cannot fit
    within two rows of work. Paged kinds may serve shorter pages within their bounds;
    the continuation case checks those alternatives. How much a refusal is charged is
    the provider's, within its bound; the Python provider's exact refusals and charges
    are pinned in `tests/test_python_inventory_provider.py`.
    """

    for index in range(6):
        (tmp_path / f"file-{index}.txt").write_text(str(index), encoding="utf-8")

    async def run() -> None:
        handle = await _open_settled_provider(
            provider_factory,
            tmp_path,
            config=InventoryConfig(watch_mode="off"),
        )
        query = RecentQuery(query_id="recent", max_rows=6, as_of_ns=1, max_work=2)
        try:
            result = await handle.read(ReadRequest(queries=(query,)))
            refusal = result.projection(query.query_id)
            assert isinstance(refusal, QueryLimitProjection)
            assert (refusal.query_kind, refusal.max_work) == (query.kind, query.max_work)
            assert result.work.rows_returned == 0
            assert refusal.rows_visited <= result.work.rows_visited <= query.max_work
        finally:
            await handle.close()

    asyncio.run(run())


@pytest.mark.parametrize("provider_factory", PROVIDER_FACTORIES)
def test_provider_counts_are_exact_or_proven_lower_bounds(
    provider_factory: Callable[[], InventoryBackend],
    tmp_path: Path,
) -> None:
    """Past `count_cap` a count stops claiming exactness: it is an `at_least` bound no
    lower than the cap and no higher than the true count, on a first page and on a
    continuation. Which bound a provider proves is its own; the Python provider's are
    pinned in `tests/test_python_inventory_provider.py`."""

    files = 8
    count_cap = 3
    for index in range(files):
        (tmp_path / f"file-{index}.txt").write_text(str(index), encoding="utf-8")

    async def run() -> tuple[CountResult, ...]:
        handle = await _open_settled_provider(
            provider_factory,
            tmp_path,
            config=InventoryConfig(watch_mode="off"),
        )
        try:
            result = await handle.read(
                ReadRequest(
                    queries=(
                        RecentQuery(
                            query_id="recent",
                            max_rows=2,
                            as_of_ns=1,
                            count_cap=count_cap,
                        ),
                        CatalogQuery(query_id="catalog", max_rows=2, count_cap=count_cap),
                    )
                )
            )
            recent = result.projection("recent")
            catalog = result.projection("catalog")
            assert isinstance(recent, RecentProjection)
            assert isinstance(catalog, CatalogProjection)
            assert catalog.next_page is not None
            tail = await handle.read(
                ReadRequest(
                    queries=(
                        CatalogQuery(
                            query_id="catalog",
                            max_rows=files,
                            count_cap=count_cap,
                            after=catalog.next_page,
                        ),
                    ),
                    at_version=result.version,
                )
            )
            tail_catalog = tail.projection("catalog")
            assert isinstance(tail_catalog, CatalogProjection)
            return recent.total_matches, catalog.total_matches, tail_catalog.total_matches
        finally:
            await handle.close()

    for count in asyncio.run(run()):
        assert count.kind is CountKind.AT_LEAST, count
        assert count_cap <= count.value <= files, count


@pytest.mark.parametrize("provider_factory", PROVIDER_FACTORIES)
def test_provider_uses_canonical_portable_row_order(
    provider_factory: Callable[[], InventoryBackend],
    tmp_path: Path,
) -> None:
    for name in ("é-dir", "A-dir"):
        (tmp_path / name).mkdir()
    for name in ("中.txt", "z.txt"):
        (tmp_path / name).write_text(name, encoding="utf-8")

    async def run() -> tuple[tuple[str, ...], tuple[str, ...]]:
        handle = await _open_settled_provider(
            provider_factory,
            tmp_path,
            config=InventoryConfig(watch_mode="off"),
        )
        try:
            result = await handle.read(
                ReadRequest(
                    queries=(
                        DirectoryQuery(query_id="directory", max_depth=1),
                        CatalogQuery(query_id="catalog", max_rows=10),
                    )
                )
            )
            directory = result.projection("directory")
            catalog = result.projection("catalog")
            assert isinstance(directory, DirectoryProjection)
            assert isinstance(catalog, CatalogProjection)
            return (
                tuple(entry.path for entry in directory.entries),
                tuple(record.path for record in catalog.records),
            )
        finally:
            await handle.close()

    directory_paths, catalog_paths = asyncio.run(run())
    assert directory_paths == ("A-dir", "é-dir", "z.txt", "中.txt")
    assert catalog_paths == ("z.txt", "中.txt")


@pytest.mark.parametrize("provider_factory", PROVIDER_FACTORIES)
def test_provider_version_pins_fail_instead_of_moving(
    provider_factory: Callable[[], InventoryBackend],
    tmp_path: Path,
) -> None:
    async def run() -> None:
        handle = await _open_settled_provider(
            provider_factory,
            tmp_path,
            config=InventoryConfig(watch_mode="off"),
        )
        try:
            pinned = await handle.read(ReadRequest())
            (tmp_path / "later.txt").write_text("later", encoding="utf-8")
            receipt = await handle.refresh(
                RefreshRequest(observations=(RefreshObservation(path="later.txt"),))
            )
            assert receipt.accepted_paths == ("later.txt",)
            assert receipt.version.session == pinned.version.session
            assert receipt.version.sequence > pinned.version.sequence
            with pytest.raises(VersionUnavailableError):
                await handle.read(ReadRequest(at_version=pinned.version))
        finally:
            await handle.close()

    asyncio.run(run())


async def _refresh_written(handle: InventoryHandle, root: Path, path: str) -> RefreshReceipt:
    """Write *path* under *root* and have *handle* verify it."""

    (root / path).write_text(path, encoding="utf-8")
    receipt = await handle.refresh(RefreshRequest(observations=(RefreshObservation(path=path),)))
    assert receipt.accepted_paths == (path,)
    return receipt


async def _changes_through(
    handle: InventoryHandle, *, after: ChangeCursor, through: EngineVersion
) -> list[ChangeBatch]:
    """The batches a stream resumed *after* delivers until one reaches *through*, or a reset.

    A provider may publish one change as several coherent batches, a state-only one among
    them, so this reads every batch up to the version it waits for rather than one.
    """

    stream = cast("AsyncGenerator[ChangeBatch, None]", handle.changes(after=after))
    batches: list[ChangeBatch] = []
    try:
        async with asyncio.timeout(5):
            async for batch in stream:
                batches.append(batch)
                if batch.reset or batch.cursor.sequence >= through.sequence:
                    return batches
    finally:
        await stream.aclose()
    raise AssertionError(f"the change stream ended before {through}: {batches}")


def _assert_replay_order(batches: list[ChangeBatch], *, after: ChangeCursor) -> None:
    assert all(batch.cursor.session == after.session for batch in batches), batches
    sequences = [batch.cursor.sequence for batch in batches]
    assert sequences == sorted(set(sequences)), sequences
    assert all(sequence > after.sequence for sequence in sequences), sequences


def _assert_exact_replay(
    batches: list[ChangeBatch], *, after: ChangeCursor, paths: set[str]
) -> None:
    """*batches* replay every change after *after* in order, naming each of *paths* dirty."""

    assert batches
    assert not any(batch.reset for batch in batches), batches
    _assert_replay_order(batches, after=after)
    if not any(batch.all_dirty for batch in batches):
        assert paths <= {path for batch in batches for path in batch.dirty_paths}, batches


@pytest.mark.parametrize("provider_factory", PROVIDER_FACTORIES)
def test_provider_changes_resume_and_report_history_gaps_as_reset(
    provider_factory: Callable[[], InventoryBackend],
    tmp_path: Path,
) -> None:
    """A cursor inside the provider's replay history replays every change after it, in
    order; one outside it gets a reset, never a suffix presented as complete.

    A provider may publish one change as several batches, so how many changes a
    `change_queue_size` of one holds is its own, and three changes under it either replay
    exactly or reset. The Python provider's history, one batch per refreshed file, is
    pinned in `tests/test_python_inventory_provider.py`.
    """

    inside_root = tmp_path / "inside"
    outside_root = tmp_path / "outside"
    inside_root.mkdir()
    outside_root.mkdir()

    async def inside() -> None:
        handle = await _open_settled_provider(
            provider_factory, inside_root, config=InventoryConfig(watch_mode="off")
        )
        try:
            initial = (await handle.read(ReadRequest())).cursor
            first = await _refresh_written(handle, inside_root, "first.txt")
            replayed = await _changes_through(handle, after=initial, through=first.version)
            _assert_exact_replay(replayed, after=initial, paths={"first.txt"})

            second = await _refresh_written(handle, inside_root, "second.txt")
            resumed_after = replayed[-1].cursor
            resumed = await _changes_through(handle, after=resumed_after, through=second.version)
            _assert_exact_replay(resumed, after=resumed_after, paths={"second.txt"})

            again = await _changes_through(handle, after=initial, through=second.version)
            _assert_exact_replay(again, after=initial, paths={"first.txt", "second.txt"})
            assert [batch.cursor for batch in again] == [
                batch.cursor for batch in (*replayed, *resumed)
            ]
        finally:
            await handle.close()

    async def outside() -> None:
        handle = await _open_settled_provider(
            provider_factory,
            outside_root,
            config=InventoryConfig(change_queue_size=1, watch_mode="off"),
        )
        try:
            checkpoint = await handle.read(ReadRequest())
            initial = checkpoint.cursor
            names = ("a.txt", "b.txt", "c.txt")
            captured: list[ChangeBatch] = []
            after = initial
            last = checkpoint.version
            for name in names:
                receipt = await _refresh_written(handle, outside_root, name)
                last = receipt.version
                progress = await _changes_through(handle, after=after, through=last)
                _assert_replay_order(progress, after=after)
                captured.extend(batch for batch in progress if not batch.reset)
                after = progress[-1].cursor
            replayed = await _changes_through(handle, after=initial, through=last)
            _assert_replay_order(replayed, after=initial)
            if replayed[-1].reset:
                assert replayed[-1].cursor.sequence >= last.sequence
            else:
                _assert_exact_replay(replayed, after=initial, paths=set(names))
                assert {batch.cursor for batch in captured} <= {batch.cursor for batch in replayed}
        finally:
            await handle.close()

    asyncio.run(inside())
    asyncio.run(outside())


@pytest.mark.parametrize("provider_factory", PROVIDER_FACTORIES)
def test_provider_allows_only_one_active_change_iterator(
    provider_factory: Callable[[], InventoryBackend],
    tmp_path: Path,
) -> None:
    async def run() -> None:
        handle = await _open_settled_provider(
            provider_factory,
            tmp_path,
            config=InventoryConfig(watch_mode="off"),
        )
        first_stream: AsyncGenerator[ChangeBatch, None] | None = None
        try:
            checkpoint = await handle.read(ReadRequest())
            first_stream = cast(
                "AsyncGenerator[ChangeBatch, None]",
                handle.changes(after=checkpoint.cursor),
            )
            first_change = asyncio.ensure_future(anext(first_stream))
            await asyncio.sleep(0)

            second_stream = handle.changes(after=checkpoint.cursor)
            with pytest.raises(ChangeStreamBusyError):
                await anext(second_stream)

            (tmp_path / "changed.txt").write_text("changed", encoding="utf-8")
            await handle.refresh(
                RefreshRequest(observations=(RefreshObservation(path="changed.txt"),))
            )
            assert (await asyncio.wait_for(first_change, timeout=1)).reset is False
        finally:
            if first_stream is not None:
                await first_stream.aclose()
            await handle.close()

    asyncio.run(run())


@pytest.mark.parametrize("provider_factory", PROVIDER_FACTORIES)
def test_provider_refresh_verifies_the_filesystem_instead_of_trusting_the_hint(
    provider_factory: Callable[[], InventoryBackend],
    tmp_path: Path,
) -> None:
    async def run() -> None:
        handle = await _open_settled_provider(
            provider_factory,
            tmp_path,
            config=InventoryConfig(watch_mode="off"),
        )
        try:
            (tmp_path / "observed.txt").write_text("present", encoding="utf-8")
            (tmp_path / "also-observed.txt").write_text("also present", encoding="utf-8")
            receipt = await handle.refresh(
                RefreshRequest(
                    observations=(
                        RefreshObservation(
                            path="observed.txt",
                            kind=ObservationKind.DELETED,
                        ),
                        RefreshObservation(
                            path="also-observed.txt",
                            kind=ObservationKind.DELETED,
                        ),
                    )
                )
            )
            assert receipt.accepted_paths == ("observed.txt", "also-observed.txt")
            result = await handle.read(
                ReadRequest(
                    queries=(
                        EntryQuery(query_id="observed", path="observed.txt"),
                        EntryQuery(query_id="also-observed", path="also-observed.txt"),
                    )
                )
            )
            assert result.version == receipt.version
            for query_id in ("observed", "also-observed"):
                projection = result.projection(query_id)
                assert isinstance(projection, EntryProjection)
                assert projection.presence is EntryPresence.PRESENT
        finally:
            await handle.close()

    asyncio.run(run())


@pytest.mark.parametrize("provider_factory", PROVIDER_FACTORIES)
def test_provider_close_joins_change_delivery_and_is_idempotent(
    provider_factory: Callable[[], InventoryBackend],
    tmp_path: Path,
) -> None:
    async def run() -> None:
        handle = await _open_settled_provider(provider_factory, tmp_path)
        checkpoint = await handle.read(ReadRequest())
        stream = handle.changes(after=checkpoint.cursor)
        waiting = asyncio.ensure_future(anext(stream))
        await asyncio.sleep(0)
        await asyncio.gather(handle.close(), handle.close())

        async def wait_for_stream_end() -> None:
            try:
                await waiting
            except StopAsyncIteration:
                return
            async for _queued_batch in stream:
                pass

        await asyncio.wait_for(wait_for_stream_end(), timeout=1)
        with pytest.raises(InventoryClosedError):
            await handle.read(ReadRequest())

    asyncio.run(run())


@pytest.mark.parametrize("provider_factory", PROVIDER_FACTORIES)
def test_provider_lifecycle_is_monotonic_and_one_handle_keeps_one_session(
    provider_factory: Callable[[], InventoryBackend],
    tmp_path: Path,
) -> None:
    for index in range(50):
        (tmp_path / f"file-{index}.txt").write_text(str(index), encoding="utf-8")

    async def run() -> None:
        handle = await provider_factory().open(
            tmp_path,
            InventoryConfig(watch_mode="off"),
        )
        try:
            phases: list[LifecyclePhase] = []
            sessions: set[str] = set()
            for _attempt in range(500):
                result = await handle.read(ReadRequest())
                sessions.add(result.version.session)
                if not phases or result.state.phase is not phases[-1]:
                    phases.append(result.state.phase)
                if result.state.phase in {LifecyclePhase.READY, LifecyclePhase.FAILED}:
                    break
                await asyncio.sleep(0.005)
            assert phases[-1] is LifecyclePhase.READY
            assert len(sessions) == 1
            for before, after in itertools.pairwise(phases):
                assert after in ALLOWED_PHASE_TRANSITIONS[before]
        finally:
            await handle.close()

    asyncio.run(run())


@pytest.mark.parametrize("provider_factory", PROVIDER_FACTORIES)
def test_group_filters_cut_age_bands_at_their_edges_and_keep_symlinks(
    provider_factory: Callable[[], InventoryBackend],
    tmp_path: Path,
) -> None:
    """Group by's filter fields (metabrowser/tree_groups.py): an age band keeps an mtime
    exactly at its near edge and rejects one exactly at its far edge, so the bands
    partition mtimes; a type group classifies by name before extension; and a group,
    unlike a filter, keeps symlinks, by their own mtime for Age and in Other for type."""

    scope = tmp_path / "scope"
    scope.mkdir()
    as_of_ns = 100_000_000_000
    live_edge_ns = as_of_ns - 90_000_000_000
    files = {
        "at-edge.md": live_edge_ns,
        "just-newer.md": live_edge_ns + 1,
        "just-older.md": live_edge_ns - 1,
        "Makefile": live_edge_ns + 5,
        "notes.xyz": live_edge_ns + 5,
    }
    for name, mtime_ns in files.items():
        path = scope / name
        path.write_bytes(b"x")
        os.utime(path, ns=(mtime_ns, mtime_ns))
    link = scope / "link"
    try:
        link.symlink_to("at-edge.md")
    except OSError as error:
        pytest.skip(f"symlinks are unavailable: {error}")
    os.utime(link, ns=(live_edge_ns + 7, live_edge_ns + 7), follow_symlinks=False)

    live = InventoryFilter(band_within_seconds=90, as_of_ns=as_of_ns)
    past_hour = InventoryFilter(band_within_seconds=3600, older_than_seconds=90, as_of_ns=as_of_ns)
    selections = {
        "live": live,
        "past-hour": past_hour,
        "docs": InventoryFilter(type_group="docs"),
        "code": InventoryFilter(type_group="code"),
        "other": InventoryFilter(type_group="other"),
        # A filter still drops symlinks: the user's window, here, cuts the Live band.
        "live-in-window": InventoryFilter(
            recency_seconds=90, band_within_seconds=90, as_of_ns=as_of_ns
        ),
    }

    async def run() -> dict[str, set[str]]:
        handle = await _open_settled_provider(
            provider_factory, tmp_path, config=InventoryConfig(watch_mode="off")
        )
        try:
            result = await handle.read(
                ReadRequest(
                    queries=tuple(
                        FilteredTreeQuery(
                            query_id=name, path="scope", max_depth=1, filter=selection
                        )
                        for name, selection in selections.items()
                    )
                )
            )
            leaves: dict[str, set[str]] = {}
            for name in selections:
                projection = result.projection(name)
                assert isinstance(projection, FilteredTreeProjection)
                leaves[name] = {
                    entry.path.removeprefix("scope/")
                    for entry in projection.entries
                    if entry.type is not EntryType.DIRECTORY
                }
            return leaves
        finally:
            await handle.close()

    leaves = asyncio.run(run())
    assert leaves["live"] == {"at-edge.md", "just-newer.md", "Makefile", "notes.xyz", "link"}
    assert leaves["past-hour"] == {"just-older.md"}
    assert leaves["docs"] == {"at-edge.md", "just-newer.md", "just-older.md"}
    assert leaves["code"] == {"Makefile"}
    assert leaves["other"] == {"notes.xyz", "link"}
    assert leaves["live-in-window"] == {"at-edge.md", "just-newer.md", "Makefile", "notes.xyz"}


def test_group_filter_fields_are_validated() -> None:
    with pytest.raises(ValueError, match="band_within_seconds must be positive"):
        InventoryFilter(band_within_seconds=0, as_of_ns=1)
    with pytest.raises(ValueError, match="older_than_seconds must be positive"):
        InventoryFilter(older_than_seconds=0, as_of_ns=1)
    with pytest.raises(ValueError, match="requires as_of_ns"):
        InventoryFilter(band_within_seconds=1)
    with pytest.raises(ValueError, match="requires as_of_ns"):
        InventoryFilter(older_than_seconds=1)


_AS_OF_NS = 1_000_000_000_000_000_000
_TYPE_GROUPS = tuple(
    TreeGroupFilter(key=group_id, type_group=group_id)
    for group_id in ("docs", "code", "data", "archives", "media", "other")
)
_AGE_GROUPS = (
    TreeGroupFilter(key="live", band_within_seconds=90),
    TreeGroupFilter(key="1h", band_within_seconds=3_600, older_than_seconds=90),
    TreeGroupFilter(key="24h", band_within_seconds=86_400, older_than_seconds=3_600),
    TreeGroupFilter(key="older", older_than_seconds=86_400),
)


def _grouped_tree_fixture(root: Path) -> None:
    """Nested folders deeper than a listed tree, files of several type groups and ages,
    a file a name classifies, gitignored files, and symlinks."""

    (root / ".git").mkdir()
    (root / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (root / ".gitignore").write_text("scope/build/\n", encoding="utf-8")
    ages = (10, 600, 7_200, 200_000)
    names = ("guide.md", "app.py", "data.json", "pack.zip", "photo.png", "blob.xyz", "Makefile")
    for index, folder in enumerate(
        ("scope", "scope/a", "scope/a/b", "scope/a/b/c/d", "scope/e", "scope/build/out")
    ):
        directory = root / folder
        directory.mkdir(parents=True, exist_ok=True)
        for offset, name in enumerate(names):
            path = directory / name
            path.write_bytes(b"x" * (offset * 7 + index))
            mtime_ns = _AS_OF_NS - ages[(index + offset) % len(ages)] * 1_000_000_000
            os.utime(path, ns=(mtime_ns, mtime_ns))
    link = root / "scope" / "a" / "link"
    try:
        link.symlink_to("app.py")
    except OSError as error:
        pytest.skip(f"symlinks are unavailable: {error}")
    link_mtime_ns = _AS_OF_NS - 30_000_000_000
    os.utime(link, ns=(link_mtime_ns, link_mtime_ns), follow_symlinks=False)


@pytest.mark.parametrize("provider_factory", PROVIDER_FACTORIES)
def test_grouped_tree_answers_each_group_as_its_filtered_tree(
    provider_factory: Callable[[], InventoryBackend],
    tmp_path: Path,
) -> None:
    """A grouped tree's group is exactly its filtered tree (`GroupedTreeQuery.group_query`):
    the same rows, totals, and pages, read from one pass at one version, for each grouping,
    shared filter, depth, and page bound."""

    _grouped_tree_fixture(tmp_path)
    shared_filters = {
        "none": InventoryFilter(as_of_ns=_AS_OF_NS),
        "extensions": InventoryFilter(extensions=(".md", ".PY"), as_of_ns=_AS_OF_NS),
        "size-and-ignored": InventoryFilter(
            minimum_size=10, include_ignored=False, as_of_ns=_AS_OF_NS
        ),
        "recency": InventoryFilter(recency_seconds=7_200, as_of_ns=_AS_OF_NS),
    }
    cases = [
        (grouping, shared_name, path, max_depth, max_rows)
        for grouping in (_TYPE_GROUPS, _AGE_GROUPS)
        for shared_name in shared_filters
        for path, max_depth in (("", 2), ("scope", 1), ("scope", 3), ("scope/a", 2))
        for max_rows in (2, 4_096)
    ]

    async def pages(
        handle: InventoryHandle,
        first: tuple[InventoryEntry, ...],
        next_page: str | None,
        continuation: Callable[[str], FilteredTreeQuery],
        version: EngineVersion,
    ) -> list[InventoryEntry]:
        rows = list(first)
        while next_page is not None:
            query = continuation(next_page)
            result = await handle.read(ReadRequest(queries=(query,), at_version=version))
            page = result.projection(query.query_id)
            assert isinstance(page, FilteredTreeProjection)
            rows.extend(page.entries)
            next_page = page.next_page
        return rows

    async def run() -> int:
        handle = await _open_settled_provider(
            provider_factory, tmp_path, config=InventoryConfig(watch_mode="off")
        )
        compared = 0
        try:
            for grouping, shared_name, path, max_depth, max_rows in cases:
                grouped = GroupedTreeQuery(
                    query_id="grouped",
                    groups=grouping,
                    path=path,
                    max_depth=max_depth,
                    max_rows=max_rows,
                    filter=shared_filters[shared_name],
                )
                singles = [grouped.group_query(group) for group in grouping]
                result = await handle.read(ReadRequest(queries=(grouped, *singles)))
                answer = result.projection("grouped")
                assert isinstance(answer, GroupedTreeProjection)
                assert [group.key for group in answer.groups] == [group.key for group in grouping]
                for group, single, own in zip(grouping, singles, answer.groups, strict=True):
                    expected = result.projection(single.query_id)
                    assert isinstance(expected, FilteredTreeProjection)
                    label = (shared_name, path, max_depth, max_rows, group.key)
                    assert (own.matching_leaves, own.matching_files, own.matching_bytes) == (
                        expected.matching_leaves,
                        expected.matching_files,
                        expected.matching_bytes,
                    ), label
                    assert own.entries == expected.entries, label
                    assert (own.next_page is None) == (expected.next_page is None), label
                    own_rows = await pages(
                        handle,
                        own.entries,
                        own.next_page,
                        lambda after, grouped=grouped, group=group: grouped.group_query(
                            group, after=after
                        ),
                        result.version,
                    )
                    expected_rows = await pages(
                        handle,
                        expected.entries,
                        expected.next_page,
                        lambda after, single=single: replace(single, after=after),
                        result.version,
                    )
                    assert own_rows == expected_rows, label
                    compared += 1
        finally:
            await handle.close()
        return compared

    assert asyncio.run(run()) == sum(len(case[0]) for case in cases)


def test_grouped_tree_queries_are_validated() -> None:
    live = TreeGroupFilter(key="live", band_within_seconds=90)
    with pytest.raises(ValueError, match="selects by type group or by age band"):
        TreeGroupFilter(key="nothing")
    with pytest.raises(ValueError, match="older_than_seconds must be positive"):
        TreeGroupFilter(key="older", older_than_seconds=0)
    with pytest.raises(ValueError, match="at least one group"):
        GroupedTreeQuery(query_id="g", groups=())
    with pytest.raises(ValueError, match="unique"):
        GroupedTreeQuery(query_id="g", groups=(live, live), filter=InventoryFilter(as_of_ns=1))
    with pytest.raises(ValueError, match="at most"):
        GroupedTreeQuery(
            query_id="g",
            groups=tuple(
                TreeGroupFilter(key=str(index), type_group="docs")
                for index in range(MAX_TREE_GROUPS + 1)
            ),
        )
    with pytest.raises(ValueError, match="shared filter names no group"):
        GroupedTreeQuery(
            query_id="g",
            groups=(TreeGroupFilter(key="docs", type_group="docs"),),
            filter=InventoryFilter(type_group="code"),
        )
    with pytest.raises(ValueError, match="requires the shared filter's as_of_ns"):
        GroupedTreeQuery(query_id="g", groups=(live,))
    with pytest.raises(ValueError, match="max_rows must be positive"):
        GroupedTreeQuery(
            query_id="g", groups=(TreeGroupFilter(key="docs", type_group="docs"),), max_rows=0
        )
    with pytest.raises(ValueError, match="continuation requires a nonempty page"):
        TreeGroupProjection(
            key="docs",
            entries=(),
            matching_leaves=0,
            matching_files=0,
            matching_bytes=0,
            next_page="token",
        )
