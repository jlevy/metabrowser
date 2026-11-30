"""Lossless, coherent assembly for bounded directory-style and catalog query pages.

A provider bounds each page by its own rule as well as by the query's `max_rows`, so a
page holding fewer rows than the query allowed is not the last one: only a page without
a continuation is. A consumer that needs the whole answer assembles it here, at one
engine version, rather than reading one page and taking it for all of them.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType

from metabrowser.inventory_engine.contract import (
    MAX_ASSEMBLED_PAGES,
    MAX_ASSEMBLED_ROWS,
    CatalogProjection,
    CatalogQuery,
    CatalogRecord,
    DirectoryProjection,
    DirectoryQuery,
    EngineVersion,
    FilteredTreeProjection,
    FilteredTreeQuery,
    GroupedTreeProjection,
    GroupedTreeQuery,
    InventoryEntry,
    ReadQuery,
    ReadRequest,
    TreeGroupProjection,
    VersionUnavailableError,
)
from metabrowser.inventory_engine.coordinator import (
    CoordinatedRead,
    DecoratedInventoryEntry,
    InventoryConsistencyError,
    InventoryCoordinator,
)
from metabrowser.inventory_engine.overlay import InventoryDecoration

type TreePageQuery = DirectoryQuery | FilteredTreeQuery
type TreePageProjection = DirectoryProjection | FilteredTreeProjection

# Bound retries so a continuously moving provider cannot monopolize a request. Only a
# version that moved between the first page and a later one, pinned to it, is retried:
# an unpinned first read that raises `VersionUnavailableError` has spent the provider's
# own bounded retries already (the contract's `VersionUnavailableError`), so trying it
# again would multiply that budget, and the request answers at once instead.
_MAX_ASSEMBLY_ATTEMPTS = 3


@dataclass(frozen=True, slots=True)
class TreePageAssembly:
    """One complete tree projection plus its companion read boundary."""

    first_read: CoordinatedRead
    final_read: CoordinatedRead
    projection: TreePageProjection
    decorated_entries: Mapping[str, DecoratedInventoryEntry]


async def assemble_tree_pages(
    coordinator: InventoryCoordinator,
    *,
    page_query: TreePageQuery,
    companion_queries: tuple[ReadQuery, ...] = (),
    max_pages: int = MAX_ASSEMBLED_PAGES,
    max_assembled_rows: int = MAX_ASSEMBLED_ROWS,
) -> TreePageAssembly:
    """Read every bounded page from one engine version and host boundary."""

    if any(query.query_id == page_query.query_id for query in companion_queries):
        raise ValueError("the page query_id must be unique among companion queries")
    if page_query.after is not None:
        raise ValueError("tree page assembly starts from the first page")
    if max_pages <= 0 or max_assembled_rows <= 0:
        raise ValueError("tree page assembly bounds must be positive")
    expected_projection = (
        FilteredTreeProjection if isinstance(page_query, FilteredTreeQuery) else DirectoryProjection
    )
    last_version_error: VersionUnavailableError | None = None
    for _attempt in range(_MAX_ASSEMBLY_ATTEMPTS):
        after: str | None = None
        pinned: EngineVersion | None = None
        seen_cursors: set[str] = set()
        seen_paths: set[str] = set()
        page_entries: list[InventoryEntry] = []
        decorated: dict[str, DecoratedInventoryEntry] = {}
        first_read: CoordinatedRead | None = None
        filtered_totals: tuple[int, int, int] | None = None
        pages_read = 0
        try:
            async with coordinator.read_session() as session:
                while True:
                    if pages_read == max_pages:
                        raise InventoryConsistencyError(
                            "tree page assembly exceeded its page bound"
                        )
                    current_query = replace(page_query, after=after)
                    queries = (
                        (*companion_queries, current_query)
                        if first_read is None
                        else (current_query,)
                    )
                    read = await session.read(ReadRequest(queries=queries, at_version=pinned))
                    projection = read.result.completed_projection(page_query.query_id)
                    pages_read += 1
                    if not isinstance(projection, expected_projection):
                        raise TypeError("a tree page query returned the wrong projection")
                    if len(projection.entries) > current_query.max_rows:
                        raise InventoryConsistencyError("a tree page exceeded its row bound")
                    if isinstance(projection, FilteredTreeProjection):
                        current_totals = (
                            projection.matching_leaves,
                            projection.matching_files,
                            projection.matching_bytes,
                        )
                        if filtered_totals is None:
                            filtered_totals = current_totals
                        elif current_totals != filtered_totals:
                            raise InventoryConsistencyError(
                                "filtered tree totals changed within one version"
                            )
                    if first_read is None:
                        first_read = read
                        pinned = read.version.engine
                        decorated.update(read.entries)
                    elif read.version.engine != pinned:
                        raise InventoryConsistencyError(
                            "a version-pinned tree page changed engine version"
                        )
                    for entry in projection.entries:
                        if entry.path in seen_paths:
                            raise InventoryConsistencyError(
                                f"tree page assembly returned duplicate path {entry.path!r}"
                            )
                        decorated_entry = read.entries.get(entry.path)
                        if decorated_entry is None:
                            raise InventoryConsistencyError(
                                f"tree page omitted decoration join for {entry.path!r}"
                            )
                        seen_paths.add(entry.path)
                        page_entries.append(entry)
                        decorated.setdefault(entry.path, decorated_entry)
                    if len(page_entries) > max_assembled_rows:
                        raise InventoryConsistencyError("tree page assembly exceeded its row bound")
                    next_page = projection.next_page
                    if next_page is None:
                        complete_projection = replace(
                            projection,
                            entries=tuple(page_entries),
                            next_page=None,
                        )
                        return TreePageAssembly(
                            first_read=first_read,
                            final_read=read,
                            projection=complete_projection,
                            decorated_entries=MappingProxyType(decorated),
                        )
                    if next_page in seen_cursors:
                        raise InventoryConsistencyError("tree page cursor did not advance")
                    seen_cursors.add(next_page)
                    after = next_page
        except VersionUnavailableError as error:
            if pinned is None:
                raise
            last_version_error = error
            continue
    if last_version_error is None:
        raise InventoryConsistencyError("tree page assembly exhausted without a version failure")
    raise VersionUnavailableError(
        f"inventory changed during {_MAX_ASSEMBLY_ATTEMPTS} bounded tree page assembly attempts"
    ) from last_version_error


@dataclass(frozen=True, slots=True)
class GroupedTreeAssembly:
    """Every group's complete filtered tree, read at one engine version."""

    first_read: CoordinatedRead
    final_read: CoordinatedRead
    groups: tuple[TreeGroupProjection, ...]


async def assemble_grouped_tree(
    coordinator: InventoryCoordinator,
    *,
    query: GroupedTreeQuery,
    companion_queries: tuple[ReadQuery, ...] = (),
    max_pages: int = MAX_ASSEMBLED_PAGES,
    max_assembled_rows: int = MAX_ASSEMBLED_ROWS,
) -> GroupedTreeAssembly:
    """Read a grouped tree and each group's continuation pages from one engine version.

    The first read answers every group from one pass with the companion queries beside
    it; a group whose rows outran the page bound continues as its own filtered tree,
    pinned to that read's version, so every group is cut from one index version.
    """

    if any(companion.query_id == query.query_id for companion in companion_queries):
        raise ValueError("the grouped query_id must be unique among companion queries")
    if max_pages <= 0 or max_assembled_rows <= 0:
        raise ValueError("grouped tree assembly bounds must be positive")
    last_version_error: VersionUnavailableError | None = None
    for _attempt in range(_MAX_ASSEMBLY_ATTEMPTS):
        pinned: EngineVersion | None = None
        try:
            async with coordinator.read_session() as session:
                first_read = await session.read(ReadRequest(queries=(*companion_queries, query)))
                projection = first_read.result.completed_projection(query.query_id)
                if not isinstance(projection, GroupedTreeProjection):
                    raise TypeError("a grouped tree query returned the wrong projection")
                if [group.key for group in projection.groups] != [
                    group.key for group in query.groups
                ]:
                    raise InventoryConsistencyError(
                        "a grouped tree answered other groups than it was asked for"
                    )
                pinned = first_read.version.engine
                final_read = first_read
                pages_read = 1
                assembled_rows = 0
                complete: list[TreeGroupProjection] = []
                for group, answer in zip(query.groups, projection.groups, strict=True):
                    if len(answer.entries) > query.max_rows:
                        raise InventoryConsistencyError("a tree page exceeded its row bound")
                    entries: list[InventoryEntry] = list(answer.entries)
                    seen_paths = {entry.path for entry in entries}
                    if len(seen_paths) != len(entries):
                        raise InventoryConsistencyError(
                            f"grouped tree group {group.key!r} returned a duplicate path"
                        )
                    # Counted on every page, as `assemble_tree_pages` counts, so a group
                    # whose cursors keep advancing stops at the bound, not past it.
                    assembled_rows += len(entries)
                    if assembled_rows > max_assembled_rows:
                        raise InventoryConsistencyError(
                            "grouped tree assembly exceeded its row bound"
                        )
                    seen_cursors: set[str] = set()
                    after = answer.next_page
                    while after is not None:
                        if pages_read == max_pages:
                            raise InventoryConsistencyError(
                                "grouped tree assembly exceeded its page bound"
                            )
                        if after in seen_cursors:
                            raise InventoryConsistencyError("tree page cursor did not advance")
                        seen_cursors.add(after)
                        page_query = query.group_query(group, after=after)
                        read = await session.read(
                            ReadRequest(queries=(page_query,), at_version=pinned)
                        )
                        pages_read += 1
                        page = read.result.completed_projection(page_query.query_id)
                        if not isinstance(page, FilteredTreeProjection):
                            raise TypeError("a tree page query returned the wrong projection")
                        if read.version.engine != pinned:
                            raise InventoryConsistencyError(
                                "a version-pinned tree page changed engine version"
                            )
                        if len(page.entries) > query.max_rows:
                            raise InventoryConsistencyError("a tree page exceeded its row bound")
                        if (
                            page.matching_leaves,
                            page.matching_files,
                            page.matching_bytes,
                        ) != (answer.matching_leaves, answer.matching_files, answer.matching_bytes):
                            raise InventoryConsistencyError(
                                "filtered tree totals changed within one version"
                            )
                        for entry in page.entries:
                            if entry.path in seen_paths:
                                raise InventoryConsistencyError(
                                    f"tree page assembly returned duplicate path {entry.path!r}"
                                )
                            seen_paths.add(entry.path)
                            entries.append(entry)
                        assembled_rows += len(page.entries)
                        if assembled_rows > max_assembled_rows:
                            raise InventoryConsistencyError(
                                "grouped tree assembly exceeded its row bound"
                            )
                        final_read = read
                        after = page.next_page
                    complete.append(replace(answer, entries=tuple(entries), next_page=None))
                return GroupedTreeAssembly(
                    first_read=first_read,
                    final_read=final_read,
                    groups=tuple(complete),
                )
        except VersionUnavailableError as error:
            if pinned is None:
                raise
            last_version_error = error
            continue
    if last_version_error is None:
        raise InventoryConsistencyError("grouped tree assembly exhausted without a version failure")
    # The last failure says why: the files changed, or a continuation's page was evicted.
    raise VersionUnavailableError(
        f"grouped tree assembly failed {_MAX_ASSEMBLY_ATTEMPTS} attempts; "
        f"the last: {last_version_error}"
    ) from last_version_error


@dataclass(frozen=True, slots=True)
class CatalogPageAssembly:
    """Every page of one catalog query, read at one engine version.

    *decorations* joins the host overlay to every record, when the assembly asked for it.
    """

    pages: tuple[tuple[CatalogRecord, ...], ...]
    final_read: CoordinatedRead
    decorations: Mapping[str, InventoryDecoration]

    @property
    def records(self) -> tuple[CatalogRecord, ...]:
        return tuple(record for page in self.pages for record in page)


async def assemble_catalog_pages(
    coordinator: InventoryCoordinator,
    *,
    query: CatalogQuery,
    include_decorations: bool = False,
    max_pages: int = MAX_ASSEMBLED_PAGES,
    max_assembled_rows: int = MAX_ASSEMBLED_ROWS,
) -> CatalogPageAssembly:
    """Read every bounded page of *query* from one engine version, restarting a bounded
    number of times when the version moves before the last page."""

    if query.after is not None:
        raise ValueError("catalog page assembly starts from the first page")
    if max_pages <= 0 or max_assembled_rows <= 0:
        raise ValueError("catalog page assembly bounds must be positive")
    last_version_error: VersionUnavailableError | None = None
    for _attempt in range(_MAX_ASSEMBLY_ATTEMPTS):
        pages: list[tuple[CatalogRecord, ...]] = []
        decorations: dict[str, InventoryDecoration] = {}
        after: str | None = None
        pinned: EngineVersion | None = None
        seen_cursors: set[str] = set()
        returned_rows = 0
        try:
            async with coordinator.read_session() as session:
                while True:
                    if len(pages) == max_pages:
                        raise InventoryConsistencyError("catalog assembly exceeded its page bound")
                    read = await session.read(
                        ReadRequest(queries=(replace(query, after=after),), at_version=pinned),
                        include_catalog_decorations=include_decorations,
                    )
                    projection = read.result.completed_projection(query.query_id)
                    if not isinstance(projection, CatalogProjection):
                        raise TypeError("the catalog read returned the wrong projection")
                    if len(projection.records) > query.max_rows:
                        raise InventoryConsistencyError("a catalog page exceeded its row bound")
                    if pinned is None:
                        pinned = read.version.engine
                    elif read.version.engine != pinned:
                        raise InventoryConsistencyError(
                            "a version-pinned catalog page changed engine version"
                        )
                    pages.append(projection.records)
                    decorations.update(read.decorations)
                    returned_rows += len(projection.records)
                    if returned_rows > max_assembled_rows:
                        raise InventoryConsistencyError("catalog assembly exceeded its row bound")
                    after = projection.next_page
                    if after is None:
                        return CatalogPageAssembly(
                            pages=tuple(pages),
                            final_read=read,
                            decorations=MappingProxyType(decorations),
                        )
                    if after in seen_cursors:
                        raise InventoryConsistencyError("catalog page cursor did not advance")
                    seen_cursors.add(after)
        except VersionUnavailableError as error:
            if pinned is None:
                raise
            last_version_error = error
            continue
    if last_version_error is None:
        raise InventoryConsistencyError("catalog assembly exhausted without a version failure")
    raise VersionUnavailableError(
        f"inventory changed during {_MAX_ASSEMBLY_ATTEMPTS} bounded catalog attempts"
    ) from last_version_error


__all__ = [
    "CatalogPageAssembly",
    "GroupedTreeAssembly",
    "TreePageAssembly",
    "TreePageProjection",
    "TreePageQuery",
    "assemble_catalog_pages",
    "assemble_grouped_tree",
    "assemble_tree_pages",
]
