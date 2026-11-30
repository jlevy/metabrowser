"""``ImageProjector`` answers the five whole-index kinds as the Python provider does.

A provider whose engine has no native projection for a filtered tree, a grouped tree, a
rollup, navigation tallies, or Recent loads one version's entries into the projector and
asks it, as the experimental fdu adapter does. That is only honest if the projector's
answer is the reference provider's: fed the Python provider's own entries, read back
through the contract, every kind must answer exactly as the provider that holds them, and
a filtered tree's continuation must page the same rows. The corpus covers what each
kind reads: nested folders, gitignored files and folders, a symlink, an empty folder,
compound extensions, and mtimes on both sides of each recency edge.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Final

import pytest

from metabrowser.inventory_engine.contract import (
    CatalogProjection,
    CatalogQuery,
    CatalogRecord,
    DiagnosticsProjection,
    DiagnosticsQuery,
    DirectoryProjection,
    DirectoryQuery,
    EngineVersion,
    EntryProjection,
    EntryQuery,
    FilteredTreeProjection,
    FilteredTreeQuery,
    GroupedTreeProjection,
    GroupedTreeQuery,
    InventoryConfig,
    InventoryEntry,
    InventoryFilter,
    InventoryHandle,
    LifecyclePhase,
    NavigationQuery,
    ProjectionResult,
    QueryLimitProjection,
    ReadRequest,
    ReadResult,
    RecentQuery,
    RollupQuery,
    TreeGroupFilter,
)
from metabrowser.inventory_engine.factory import create_inventory_backend
from metabrowser.inventory_engine.providers.python_inventory import (
    ComposedQuery,
    ImageProjector,
    ProjectorImage,
    _semantic_entry,
)
from metabrowser.inventory_engine.selection import InventoryProvider

_NS: Final = 1_000_000_000
_AS_OF_NS: Final = 1_800_000_000 * _NS
_DAY_S: Final = 86_400


def _write(root: Path, rel: str, size: int, age_s: int) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    when = _AS_OF_NS - age_s * _NS
    os.utime(path, ns=(when, when))


def _corpus(root: Path) -> None:
    (root / ".gitignore").write_text("build/\n*.log\n", encoding="utf-8")
    _write(root, "README.md", 120, 60)
    _write(root, "notes.txt", 7, 3 * _DAY_S)
    _write(root, "debug.log", 900, 30)
    _write(root, "src/app.py", 4_000, 2 * 3_600)
    _write(root, "src/util.py", 1_500, 40 * _DAY_S)
    _write(root, "src/pkg/core.py", 9_000, 6 * _DAY_S)
    _write(root, "src/pkg/data.json", 300, 400 * _DAY_S)
    _write(root, "docs/guide.md", 2_048, 10)
    _write(root, "docs/archive/old.tar.gz", 50_000, 900 * _DAY_S)
    _write(root, "build/out.bin", 70_000, 5)
    _write(root, "build/nested/cache.txt", 10, 5)
    (root / "empty").mkdir()
    (root / "links").mkdir()
    (root / "links" / "to-readme").symlink_to("../README.md")


async def _settled(root: Path) -> InventoryHandle:
    backend = create_inventory_backend(InventoryProvider.PYTHON)
    handle = await backend.open(root, InventoryConfig(watch_mode="off"))
    for _attempt in range(500):
        result = await handle.read(ReadRequest())
        if result.state.phase in {LifecyclePhase.READY, LifecyclePhase.WATCHING}:
            return handle
        await asyncio.sleep(0.005)
    await handle.close()
    raise AssertionError("the Python provider did not settle")


async def _image(handle: InventoryHandle) -> tuple[ProjectorImage, EngineVersion, ReadRequest]:
    """Every entry the provider retains, read through the contract at one version."""

    first = await handle.read(
        ReadRequest(
            queries=(
                EntryQuery(query_id="root", path=""),
                DiagnosticsQuery(query_id="diagnostics"),
                DirectoryQuery(query_id="all", max_depth=64, max_rows=4),
            )
        )
    )
    root, diagnostics, page = first.projections
    assert isinstance(root, EntryProjection) and root.entry is not None
    assert isinstance(diagnostics, DiagnosticsProjection)
    assert isinstance(page, DirectoryProjection)
    entries: list[InventoryEntry] = [root.entry, *page.entries]
    while page.next_page is not None:
        following = await handle.read(
            ReadRequest(
                queries=(
                    DirectoryQuery(query_id="all", max_depth=64, max_rows=4, after=page.next_page),
                ),
                at_version=first.version,
            )
        )
        (page,) = following.projections
        assert isinstance(page, DirectoryProjection)
        entries.extend(page.entries)
    image = ProjectorImage(
        sequence=first.version.sequence,
        entries=tuple(entries),
        files=diagnostics.payload.files_indexed,
        directories=diagnostics.payload.directories_indexed,
    )
    return image, first.version, ReadRequest(at_version=first.version)


def _queries() -> Sequence[ComposedQuery | CatalogQuery]:
    unfiltered = InventoryFilter(as_of_ns=_AS_OF_NS)
    return (
        FilteredTreeQuery(query_id="tree", max_depth=4, filter=unfiltered),
        FilteredTreeQuery(
            query_id="python-recent",
            max_depth=3,
            filter=InventoryFilter(
                extensions=(".py",),
                recency_seconds=7 * _DAY_S,
                include_ignored=False,
                as_of_ns=_AS_OF_NS,
            ),
        ),
        FilteredTreeQuery(
            query_id="large",
            path="src",
            max_depth=2,
            filter=InventoryFilter(minimum_size=1_000, as_of_ns=_AS_OF_NS),
        ),
        FilteredTreeQuery(
            query_id="families",
            max_depth=4,
            filter=InventoryFilter(type_families=("markdown",), as_of_ns=_AS_OF_NS),
        ),
        GroupedTreeQuery(
            query_id="by-age",
            max_depth=4,
            filter=unfiltered,
            groups=(
                TreeGroupFilter(key="today", band_within_seconds=_DAY_S),
                TreeGroupFilter(
                    key="older", band_within_seconds=30 * _DAY_S, older_than_seconds=_DAY_S
                ),
                TreeGroupFilter(key="ancient", older_than_seconds=30 * _DAY_S),
            ),
        ),
        GroupedTreeQuery(
            query_id="by-type",
            max_depth=4,
            filter=InventoryFilter(include_ignored=False, as_of_ns=_AS_OF_NS),
            groups=(
                TreeGroupFilter(key="code", type_group="code"),
                TreeGroupFilter(key="docs", type_group="docs"),
                TreeGroupFilter(key="other", type_group="other"),
            ),
        ),
        RollupQuery(query_id="rollup", max_depth=4),
        RollupQuery(query_id="rollup-src", path="src", rank="dual", ignored="exclude"),
        RollupQuery(query_id="rollup-compact", max_depth=2, encoding="compact", top=2),
        NavigationQuery(
            query_id="navigation",
            presets=(("code", (".py",)), ("docs", (".md", ".txt"))),
            recency_windows=(("day", float(_DAY_S)), ("month", float(30 * _DAY_S))),
            as_of_ns=_AS_OF_NS,
        ),
        RecentQuery(query_id="recent", max_rows=5, as_of_ns=_AS_OF_NS, count_cap=3),
        RecentQuery(
            query_id="recent-all",
            max_rows=50,
            as_of_ns=_AS_OF_NS,
            prefix="src",
            filter=InventoryFilter(include_ignored=True, as_of_ns=_AS_OF_NS),
        ),
        FilteredTreeQuery(query_id="limited", max_depth=4, max_work=3, filter=unfiltered),
        # The catalog, which a provider whose native catalog cannot hold a version asks
        # of the image instead.
        CatalogQuery(query_id="catalog", max_rows=100),
        CatalogQuery(query_id="catalog-paged", max_rows=2, count_cap=3),
        CatalogQuery(
            query_id="catalog-selected",
            max_rows=100,
            include_ignored=True,
            terminal_extensions=(".py", ".md", ".gz"),
            ancestor_names=("src", "docs"),
            size_less_than=5_000,
        ),
    )


def _without_tokens(projection: ProjectionResult) -> ProjectionResult:
    """A projection with its continuation tokens blanked, which each store mints."""

    if isinstance(projection, FilteredTreeProjection):
        return replace(projection, next_page=None if projection.next_page is None else "next")
    if isinstance(projection, GroupedTreeProjection):
        return replace(
            projection,
            groups=tuple(
                replace(group, next_page=None if group.next_page is None else "next")
                for group in projection.groups
            ),
        )
    if isinstance(projection, CatalogProjection):
        return replace(projection, next_page=None if projection.next_page is None else "next")
    return projection


@pytest.mark.parametrize("query", _queries(), ids=lambda query: query.query_id)
def test_the_projector_answers_as_the_python_provider_over_its_own_entries(
    tmp_path: Path, query: ComposedQuery | CatalogQuery
) -> None:
    _corpus(tmp_path)

    async def run() -> None:
        handle = await _settled(tmp_path)
        try:
            image, version, _pinned = await _image(handle)
            state = (await handle.read(ReadRequest(at_version=version))).state
            diagnostics = (
                await handle.read(
                    ReadRequest(queries=(DiagnosticsQuery(query_id="d"),), at_version=version)
                )
            ).projections[0]
            assert isinstance(diagnostics, DiagnosticsProjection)
            projector = ImageProjector(
                config=InventoryConfig(watch_mode="off"),
                version_for=lambda sequence: EngineVersion(
                    session=version.session,
                    sequence=sequence,
                    scope_fingerprint=version.scope_fingerprint,
                    semantic_fingerprint=version.semantic_fingerprint,
                ),
            )
            projector.load(image, state=state, diagnostics=diagnostics.payload)
            projected, work = projector.project(query)
            expected = (
                await handle.read(ReadRequest(queries=(query,), at_version=version))
            ).projections[0]
            assert _without_tokens(projected) == _without_tokens(expected)
            if isinstance(expected, QueryLimitProjection):
                assert work.rows_returned == 0
            else:
                assert work.rows_visited == len(image.entries)
        finally:
            await handle.close()

    asyncio.run(run())


def test_a_filtered_tree_continuation_pages_the_rows_the_provider_pages(tmp_path: Path) -> None:
    _corpus(tmp_path)
    query = FilteredTreeQuery(
        query_id="paged", max_depth=4, max_rows=3, filter=InventoryFilter(as_of_ns=_AS_OF_NS)
    )

    async def pages(
        first: ProjectionResult,
        follow: Callable[[ReadRequest], Awaitable[ReadResult | None]],
        version: EngineVersion,
    ) -> list[InventoryEntry]:
        assert isinstance(first, FilteredTreeProjection)
        rows = list(first.entries)
        page = first
        while page.next_page is not None:
            request = ReadRequest(
                queries=(
                    FilteredTreeQuery(
                        query_id="paged",
                        max_depth=4,
                        max_rows=3,
                        filter=InventoryFilter(as_of_ns=_AS_OF_NS),
                        after=page.next_page,
                    ),
                ),
                at_version=version,
            )
            result = await follow(request)
            assert result is not None
            (page,) = result.projections
            assert isinstance(page, FilteredTreeProjection)
            rows.extend(page.entries)
        return rows

    async def run() -> None:
        handle = await _settled(tmp_path)
        try:
            image, version, _pinned = await _image(handle)
            state = (await handle.read(ReadRequest(at_version=version))).state
            diagnostics = (
                await handle.read(ReadRequest(queries=(DiagnosticsQuery(query_id="d"),)))
            ).projections[0]
            assert isinstance(diagnostics, DiagnosticsProjection)
            projector = ImageProjector(
                config=InventoryConfig(watch_mode="off"), version_for=lambda _sequence: version
            )
            projector.load(image, state=state, diagnostics=diagnostics.payload)
            projected, _work = projector.project(query)
            expected = (
                await handle.read(ReadRequest(queries=(query,), at_version=version))
            ).projections[0]

            async def projector_continued(request: ReadRequest) -> ReadResult | None:
                return projector.continued(request)

            projected_rows = await pages(projected, projector_continued, version)
            expected_rows = await pages(expected, handle.read, version)
            assert projected_rows == expected_rows
            assert len(projected_rows) > 3
            # The image can go while its continuations stay: they own their rows.
            projector.release()
            assert projector.loaded_sequence is None
        finally:
            await handle.close()

    asyncio.run(run())


def test_the_projector_reports_the_supplying_providers_version_and_state(tmp_path: Path) -> None:
    """A retained continuation names the version *version_for* gives, so a pinned request
    of the supplying provider's version finds it, and another version does not."""

    _corpus(tmp_path)

    async def run() -> None:
        handle = await _settled(tmp_path)
        try:
            image, version, _pinned = await _image(handle)
            state = (await handle.read(ReadRequest(at_version=version))).state
            diagnostics = (
                await handle.read(ReadRequest(queries=(DiagnosticsQuery(query_id="d"),)))
            ).projections[0]
            assert isinstance(diagnostics, DiagnosticsProjection)
            foreign = EngineVersion(
                session="another-provider",
                sequence=image.sequence,
                scope_fingerprint="scope",
                semantic_fingerprint="semantics",
            )
            projector = ImageProjector(
                config=InventoryConfig(watch_mode="off"), version_for=lambda _sequence: foreign
            )
            projector.load(image, state=state, diagnostics=diagnostics.payload)
            assert projector.loaded_sequence == image.sequence
            query = FilteredTreeQuery(
                query_id="paged",
                max_depth=4,
                max_rows=2,
                filter=InventoryFilter(as_of_ns=_AS_OF_NS),
            )
            first, _work = projector.project(query)
            assert isinstance(first, FilteredTreeProjection) and first.next_page is not None
            follow = FilteredTreeQuery(
                query_id="paged",
                max_depth=4,
                max_rows=2,
                filter=InventoryFilter(as_of_ns=_AS_OF_NS),
                after=first.next_page,
            )
            continued = projector.continued(ReadRequest(queries=(follow,), at_version=foreign))
            assert continued is not None
            assert continued.version == foreign and continued.state == state
            # Not a continuation it answers: a first page, or a directory page.
            assert projector.continued(ReadRequest(queries=(query,), at_version=foreign)) is None
            assert (
                projector.continued(
                    ReadRequest(
                        queries=(DirectoryQuery(query_id="d", after="token"),), at_version=foreign
                    )
                )
                is None
            )
        finally:
            await handle.close()

    asyncio.run(run())


def _changed(root: Path) -> None:
    """Every way an image differs from the next: entries made, grown, aged, removed, and
    re-ignored, a folder gone with what it held, and a path that changed kind."""

    _write(root, "src/app.py", 4_500, 5)
    _write(root, "src/pkg/new.py", 70, 90)
    _write(root, "added/deep/note.md", 11, 2 * _DAY_S)
    (root / "src/util.py").unlink()
    (root / "src/pkg/data.json").unlink()
    (root / "src/pkg/data.json").mkdir()
    _write(root, "src/pkg/data.json/part.json", 5, 60)
    (root / ".gitignore").write_text("build/\n*.md\n", encoding="utf-8")
    for path in sorted((root / "docs").rglob("*"), reverse=True):
        path.unlink() if path.is_file() or path.is_symlink() else path.rmdir()
    (root / "docs").rmdir()


def _held_entries(projector: ImageProjector) -> dict[str, InventoryEntry]:
    return {path: _semantic_entry(entry) for path, entry in projector._store._entries.items()}


def test_a_patched_image_answers_as_the_same_image_loaded_whole(tmp_path: Path) -> None:
    """`patch` given every difference between two images leaves the projector answering
    the second as a projector that loaded it whole does, with what it kept from the
    first: the cached aggregates and tallies of the subtrees no difference is in, which
    a patch that did not evict the changed chains would answer stale."""

    _corpus(tmp_path)

    async def snapshot() -> tuple[ProjectorImage, EngineVersion, ReadResult, DiagnosticsProjection]:
        handle = await _settled(tmp_path)
        try:
            image, version, _pinned = await _image(handle)
            state = await handle.read(ReadRequest(at_version=version))
            diagnostics = (
                await handle.read(
                    ReadRequest(queries=(DiagnosticsQuery(query_id="d"),), at_version=version)
                )
            ).projections[0]
            assert isinstance(diagnostics, DiagnosticsProjection)
            return image, version, state, diagnostics
        finally:
            await handle.close()

    before, version, state_before, diagnostics_before = asyncio.run(snapshot())
    _changed(tmp_path)
    after, _version, state_after, diagnostics_after = asyncio.run(snapshot())
    after = replace(after, sequence=before.sequence + 1)

    def projector() -> ImageProjector:
        return ImageProjector(
            config=InventoryConfig(watch_mode="off"),
            version_for=lambda sequence: replace(version, sequence=sequence),
        )

    patched = projector()
    patched.load(before, state=state_before.state, diagnostics=diagnostics_before.payload)
    for query in _queries():
        patched.project(query)  # Whatever a projection retains is retained before the patch.
    old = {entry.path: entry for entry in before.entries}
    new = {entry.path: entry for entry in after.entries}
    upserts = [entry for path, entry in new.items() if old.get(path) != entry]
    removals = [path for path in old if path not in new]
    assert removals and len(upserts) < len(new)
    patched.patch(sequence=after.sequence, upserts=upserts, removals=removals)
    patched.restate(state=state_after.state, diagnostics=diagnostics_after.payload)

    whole = projector()
    whole.load(after, state=state_after.state, diagnostics=diagnostics_after.payload)
    assert patched.loaded_sequence == after.sequence
    assert patched.counts() == whole.counts() == (len(new), after.files, after.directories)
    assert _held_entries(patched) == new
    for query in _queries():
        assert _without_tokens(patched.project(query)[0]) == _without_tokens(
            whole.project(query)[0]
        ), query.query_id


def test_a_patch_needs_a_loaded_image() -> None:
    """A patch names the differences from a loaded image, so one with no image loaded is
    refused rather than applied to the empty store, which would answer as an index
    holding only what changed."""

    projector = ImageProjector(
        config=InventoryConfig(watch_mode="off"),
        version_for=lambda sequence: EngineVersion(
            session="s", sequence=sequence, scope_fingerprint="x", semantic_fingerprint="y"
        ),
    )
    with pytest.raises(RuntimeError):
        projector.patch(sequence=1, removals=("a",))
    assert projector.loaded_sequence is None


def test_a_catalog_continuation_pages_the_records_the_provider_pages(tmp_path: Path) -> None:
    """A catalog the projector answered pages through its retained continuations, at
    the supplying provider's version, exactly as the provider that holds the entries
    pages its own."""

    _corpus(tmp_path)
    query = CatalogQuery(query_id="paged", max_rows=2, include_ignored=True)

    async def run() -> None:
        handle = await _settled(tmp_path)
        try:
            image, version, _pinned = await _image(handle)
            state = (await handle.read(ReadRequest(at_version=version))).state
            diagnostics = (
                await handle.read(ReadRequest(queries=(DiagnosticsQuery(query_id="d"),)))
            ).projections[0]
            assert isinstance(diagnostics, DiagnosticsProjection)
            projector = ImageProjector(
                config=InventoryConfig(watch_mode="off"), version_for=lambda _sequence: version
            )
            projector.load(image, state=state, diagnostics=diagnostics.payload)

            async def records(
                first: ProjectionResult,
                follow: Callable[[ReadRequest], Awaitable[ReadResult | None]],
            ) -> list[CatalogRecord]:
                assert isinstance(first, CatalogProjection)
                page, rows = first, list(first.records)
                while page.next_page is not None:
                    result = await follow(
                        ReadRequest(
                            queries=(replace(query, after=page.next_page),), at_version=version
                        )
                    )
                    assert result is not None
                    (page,) = result.projections
                    assert isinstance(page, CatalogProjection)
                    rows.extend(page.records)
                return rows

            async def projector_continued(request: ReadRequest) -> ReadResult | None:
                return projector.continued(request)

            projected = await records(projector.project(query)[0], projector_continued)
            expected = await records(
                (await handle.read(ReadRequest(queries=(query,), at_version=version))).projections[
                    0
                ],
                handle.read,
            )
            assert projected == expected
            assert len(projected) > 2
        finally:
            await handle.close()

    asyncio.run(run())
