"""The fdu provider's held image, patched from fdu's journal, is the image read whole.

A composed read asks the Python provider's projections of one image of fdu's entries at
one version. The adapter keeps that image and moves it to the next read's version from
fdu's change journal (``FduInventoryHandle._patch_image``) rather than reading every
entry again, and builds it in pieces no version needs to outlive, which is only honest
if the image a read is answered from is the one a whole read of that version gives: the
same entries, and the same answer to every composed kind, with whatever the projector
kept from before the patch.

:func:`audit_image` holds the two side by side at one fdu version: the held image, read
out of the projector, and every retained entry read whole in ``Flat`` pages pinned to
that version, which is how the adapter read an image before it patched one. The
randomized differential drives it through every kind of change fdu's journal reports:
files made, appended to, touched, renamed, and deleted; folders made, renamed, and
removed with what they hold; symlinks, which alone decide a file-less folder's
``empty``; ``.gitignore`` rules written, changed, and removed at two levels; a path that
changes kind; and a burst past fdu's dirty-path bound. It runs once with fdu observing
the root and once unobserved with every change refreshed, since the two reach the
journal as differently shaped commits. The cases after it hold each way a patch gives
way to a whole read, the invariant that an image answers only at one version and never
moves backward, the work a patch is charged, and that close does not wait for a patch.

The module skips where fdu is not installed (``tests/fdu_lane.py``).
"""

from __future__ import annotations

import asyncio
import os
import random
import shutil
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final, Literal

import pytest

from tests.fdu_lane import require_fdu

require_fdu()

from fdu import opened as fdu_native

from metabrowser.inventory_engine.contract import (
    DEFAULT_QUERY_MAX_WORK,
    CatalogProjection,
    CatalogQuery,
    CatalogRecord,
    CountResult,
    DiagnosticsProjection,
    DiagnosticsQuery,
    FilteredTreeProjection,
    FilteredTreeQuery,
    GroupedTreeProjection,
    GroupedTreeQuery,
    InventoryClosedError,
    InventoryConfig,
    InventoryFilter,
    LifecyclePhase,
    NavigationQuery,
    ProjectionResult,
    ReadRequest,
    ReadResult,
    RecentQuery,
    RefreshObservation,
    RefreshRequest,
    RollupQuery,
    TreeGroupFilter,
    VersionUnavailableError,
)
from metabrowser.inventory_engine.providers import fdu_inventory
from metabrowser.inventory_engine.providers.fdu_inventory import (
    FduInventoryBackend,
    FduInventoryHandle,
)
from metabrowser.inventory_engine.providers.python_inventory import (
    ComposedQuery,
    ImageProjector,
    _semantic_entry,
)

_NS: Final = 1_000_000_000
# Every query is asked as of one instant an hour after the newest file a run can
# write, so no answer moves with the clock between the two images.
_AS_OF_NS: Final = (2_000_000_000 + 3_600) * _NS
_NEWEST_NS: Final = 2_000_000_000 * _NS
_DAY_S: Final = 86_400
_SETTLED: Final = {LifecyclePhase.READY, LifecyclePhase.WATCHING, LifecyclePhase.STOPPED}
_EXTENSIONS: Final = (".py", ".md", ".log", ".txt", ".json", ".tar.gz", "")
_RULES: Final = ("*.log\n", "build/\n", "*.md\n", "d1/\n", "tmp*\n!tmp0*\n", "**/*.json\n")
_AGES_S: Final = (30, 3_600, 3 * _DAY_S, 20 * _DAY_S, 400 * _DAY_S)
# One burst holds more paths than fdu keeps as one commit's dirty paths
# (`MAX_DIRTY_PATHS`, 256), so its commit is all-dirty and names its changes alone.
_BURST_FILES: Final = 300
Mode = Literal["native", "off"]


def composed_queries() -> Sequence[ComposedQuery]:
    """Every composed kind, each in the shapes that read a different part of an image."""

    unfiltered = InventoryFilter(as_of_ns=_AS_OF_NS)
    return (
        FilteredTreeQuery(query_id="tree", max_depth=6, filter=unfiltered),
        FilteredTreeQuery(
            query_id="tree-unignored-recent",
            max_depth=3,
            filter=InventoryFilter(
                extensions=(".py", ".md"),
                recency_seconds=7 * _DAY_S,
                include_ignored=False,
                as_of_ns=_AS_OF_NS,
            ),
        ),
        FilteredTreeQuery(query_id="tree-paged", max_depth=6, max_rows=5, filter=unfiltered),
        GroupedTreeQuery(
            query_id="by-age",
            max_depth=6,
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
            max_depth=6,
            filter=InventoryFilter(include_ignored=False, as_of_ns=_AS_OF_NS),
            groups=(
                TreeGroupFilter(key="code", type_group="code"),
                TreeGroupFilter(key="docs", type_group="docs"),
                TreeGroupFilter(key="other", type_group="other"),
            ),
        ),
        RollupQuery(query_id="rollup", max_depth=6),
        RollupQuery(query_id="rollup-d1", path="d1", rank="dual", ignored="exclude"),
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
            filter=InventoryFilter(include_ignored=True, as_of_ns=_AS_OF_NS),
        ),
    )


def _without_tokens(projection: ProjectionResult) -> ProjectionResult:
    """A projection with its continuation tokens blanked, which each projector mints."""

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
    return projection


# ── The audit: the held image against the same version read whole ──────────────────────


@dataclass(frozen=True, slots=True)
class ImageAudit:
    """The held image against the same fdu version read whole: equal when
    `differing_paths` is empty, the counts agree, and `held` equals `rebuilt`."""

    sequence: int
    entries: int
    counts_agree: bool
    #: Paths whose entry differs or is in one image only.
    differing_paths: tuple[str, ...]
    #: Each query's projection of the held image, and of the one read whole.
    held: tuple[ProjectionResult, ...]
    rebuilt: tuple[ProjectionResult, ...]


async def audit_image(
    handle: FduInventoryHandle, queries: Sequence[ComposedQuery]
) -> ImageAudit | None:
    """Read *queries*, at least one, and hold the image that answered them, however it
    was built and patched, to the same fdu version read whole in pinned `Flat` pages.
    `None` when fdu moved before the whole image was read; ask again.

    It runs on the handle's one compose worker, so no other composed read moves the
    image between the read of it and the whole read.
    """

    handle._ensure_open()
    await handle._opened.wait()
    return await asyncio.get_running_loop().run_in_executor(
        handle._compose_executor, _audit_image, handle, tuple(queries)
    )


def _audit_image(
    handle: FduInventoryHandle, queries: tuple[ComposedQuery, ...]
) -> ImageAudit | None:
    index = handle._require_index()
    request = ReadRequest(queries=(*queries, DiagnosticsQuery(query_id="image-audit")))
    try:
        result = handle._read_once(request)
        version = handle._native_expected(result.version)
        assert version is not None
        with handle._projector_lock:
            held = handle._image
            if held is None or not held.exact or held.sequence != version.sequence:
                return None
            root = fdu_inventory._translate(index.read, fdu_native.Lookup(""), expected=version)
            (looked_up,) = root.results
            assert isinstance(looked_up, fdu_native.LookupResult)
            rows, _work = handle._flat_rows(index, version, root_entry=looked_up.value.value)
            rebuilt, _held = handle._image_of(
                rows, since=version.sequence, sequence=version.sequence, final=held.final
            )
            kept = {
                path: _semantic_entry(entry)
                for path, entry in handle._projector._store._entries.items()
            }
            counts = handle._projector.counts()
    except (fdu_inventory._VersionMovedError, VersionUnavailableError):
        return None
    diagnostics = result.projections[-1]
    assert isinstance(diagnostics, DiagnosticsProjection)
    fresh = ImageProjector(config=handle._config, version_for=handle._version)
    fresh.load(rebuilt, state=result.state, diagnostics=diagnostics.payload)
    whole = {entry.path: entry for entry in rebuilt.entries}
    differing = sorted(
        path for path in whole.keys() | kept.keys() if whole.get(path) != kept.get(path)
    )
    return ImageAudit(
        sequence=version.sequence,
        entries=len(whole),
        counts_agree=counts == (len(rebuilt.entries), rebuilt.files, rebuilt.directories),
        differing_paths=tuple(differing),
        held=result.projections[:-1],
        rebuilt=tuple(fresh.project(query)[0] for query in queries),
    )


def assert_patched_is_whole(audit: ImageAudit, label: str) -> None:
    """The held image is the one read whole: entry for entry, and answer for answer."""

    assert audit.differing_paths == (), f"{label}: entries differ at {audit.differing_paths}"
    assert audit.counts_agree, f"{label}: the two images count differently"
    for held, rebuilt in zip(audit.held, audit.rebuilt, strict=True):
        assert _without_tokens(held) == _without_tokens(rebuilt), (
            f"{label}: {held.query_id} answers differently from the patched image"
        )


# ── The filesystem a run changes ────────────────────────────────────────────────────────


def _write(path: Path, size: int, age_s: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    when = _NEWEST_NS - age_s * _NS
    os.utime(path, ns=(when, when))


def seed_corpus(root: Path, random_: random.Random) -> None:
    # A repository, so that `.gitignore` applies under either provider's rules.
    (root / ".git").mkdir()
    for folder in ("d0", "d1/a", "d1/b/c", "d2", "build/out"):
        for position in range(6):
            extension = random_.choice(_EXTENSIONS)
            _write(
                root / folder / f"f{position}{extension}",
                random_.randrange(1, 5_000),
                random_.choice(_AGES_S),
            )
    (root / "empty/inner").mkdir(parents=True)
    os.symlink("f0", root / "d2/link")


def _walk(root: Path) -> tuple[list[Path], list[Path], list[Path]]:
    """The files, folders, and symlinks below *root*, sorted, without `.git`."""

    files: list[Path] = []
    folders: list[Path] = []
    links: list[Path] = []
    for current, directories, names in os.walk(root):
        directories[:] = sorted(name for name in directories if name != ".git")
        here = Path(current)
        for name in sorted([*directories, *names]):
            path = here / name
            if path.is_symlink():
                links.append(path)
            elif path.is_dir():
                folders.append(path)
            elif name != ".gitignore":
                files.append(path)
    return files, folders, links


class Mutator:
    """Seeded changes to one root, each returning the top-level names it touched."""

    def __init__(self, root: Path, seed: int) -> None:
        self.root = root
        self.random = random.Random(seed)
        self._made = 0

    def _fresh(self, stem: str) -> str:
        self._made += 1
        return f"{stem}{self._made}"

    def _top(self, *paths: Path) -> set[str]:
        return {path.relative_to(self.root).parts[0] for path in paths}

    def _folder(self) -> Path:
        _files, folders, _links = _walk(self.root)
        return self.random.choice([self.root, *folders])

    def create(self) -> set[str]:
        path = self._folder() / (self._fresh("n") + self.random.choice(_EXTENSIONS))
        _write(path, self.random.randrange(0, 9_000), self.random.choice(_AGES_S))
        return self._top(path)

    def append(self) -> set[str]:
        files, _folders, _links = _walk(self.root)
        if not files:
            return self.create()
        path = self.random.choice(files)
        with path.open("ab") as stream:
            stream.write(b"y" * self.random.randrange(1, 400))
        return self._top(path)

    def touch(self) -> set[str]:
        files, _folders, _links = _walk(self.root)
        if not files:
            return self.create()
        path = self.random.choice(files)
        when = _NEWEST_NS - self.random.choice(_AGES_S) * _NS
        os.utime(path, ns=(when, when))
        return self._top(path)

    def delete(self) -> set[str]:
        files, _folders, _links = _walk(self.root)
        if not files:
            return self.create()
        path = self.random.choice(files)
        path.unlink()
        return self._top(path)

    def rename_file(self) -> set[str]:
        files, _folders, _links = _walk(self.root)
        if not files:
            return self.create()
        source = self.random.choice(files)
        target = self._folder() / (self._fresh("r") + self.random.choice(_EXTENSIONS))
        os.rename(source, target)
        return self._top(source, target)

    def make_folders(self) -> set[str]:
        path = self._folder() / self._fresh("m") / self._fresh("m")
        path.mkdir(parents=True)
        return self._top(path)

    def make_tree(self) -> set[str]:
        path = self._folder() / self._fresh("t")
        for position in range(self.random.randrange(1, 8)):
            _write(
                path / self.random.choice(("", "x", "x/y")) / f"t{position}.py",
                self.random.randrange(1, 900),
                self.random.choice(_AGES_S),
            )
        return self._top(path)

    def remove_folder(self) -> set[str]:
        _files, folders, _links = _walk(self.root)
        if not folders:
            return self.make_tree()
        path = self.random.choice(folders)
        shutil.rmtree(path)
        return self._top(path)

    def rename_folder(self) -> set[str]:
        _files, folders, _links = _walk(self.root)
        if not folders:
            return self.make_tree()
        source = self.random.choice(folders)
        candidates = [
            folder
            for folder in [self.root, *folders]
            if folder != source and source not in folder.parents
        ]
        target = self.random.choice(candidates) / self._fresh("v")
        os.rename(source, target)
        return self._top(source, target)

    def link(self) -> set[str]:
        # Half the time into a folder holding no file, the one place a symlink decides
        # `empty`: fdu's rollup counts files, so nothing else says that folder holds one.
        _files, folders, _links = _walk(self.root)
        file_less = [folder for folder in folders if not _walk(folder)[0]]
        if file_less and self.random.random() < 0.5:
            folder = self.random.choice(file_less)
        else:
            folder = self.random.choice([self.root, *folders])
        path = folder / self._fresh("l")
        os.symlink("nowhere", path)
        return self._top(path)

    def unlink(self) -> set[str]:
        _files, _folders, links = _walk(self.root)
        if not links:
            return self.link()
        path = self.random.choice(links)
        path.unlink()
        return self._top(path)

    def ignore(self) -> set[str]:
        _files, folders, _links = _walk(self.root)
        path = self.random.choice([self.root, self.root, *folders[:4]]) / ".gitignore"
        if path.exists() and self.random.random() < 0.4:
            path.unlink()
        else:
            path.write_text(
                "".join(self.random.sample(_RULES, self.random.randrange(1, 4))),
                encoding="utf-8",
            )
        return self._top(path)

    def change_kind(self) -> set[str]:
        files, folders, links = _walk(self.root)
        choice = self.random.randrange(4)
        if choice == 0 and files:  # a file becomes a folder holding a file
            path = self.random.choice(files)
            path.unlink()
            _write(path / "inside.txt", 10, 60)
        elif choice == 1 and folders:  # a folder becomes a file
            path = self.random.choice(folders)
            shutil.rmtree(path)
            _write(path, 77, 60)
        elif choice == 2 and files:  # a file becomes a symlink
            path = self.random.choice(files)
            path.unlink()
            os.symlink("nowhere", path)
        elif links:  # a symlink becomes a file
            path = self.random.choice(links)
            path.unlink()
            _write(path, 5, 60)
        else:
            return self.create()
        return self._top(path)

    def burst(self) -> set[str]:
        path = self.root / self._fresh("burst")
        for position in range(_BURST_FILES):
            _write(path / f"b{position}.txt", 1, 60)
        return self._top(path)

    def step(self) -> set[str]:
        """One to three changes, weighted toward the common ones."""

        weighted: list[tuple[Callable[[], set[str]], int]] = [
            (self.create, 6),
            (self.append, 8),
            (self.touch, 3),
            (self.delete, 4),
            (self.rename_file, 3),
            (self.make_folders, 3),
            (self.make_tree, 3),
            (self.remove_folder, 2),
            (self.rename_folder, 2),
            (self.link, 4),
            (self.unlink, 3),
            (self.ignore, 4),
            (self.change_kind, 3),
        ]
        touched: set[str] = set()
        for change in self.random.choices(
            [change for change, _weight in weighted],
            weights=[weight for _change, weight in weighted],
            k=self.random.randrange(1, 4),
        ):
            touched |= change()
        return touched


# ── The differential ────────────────────────────────────────────────────────────────────


async def open_settled(root: Path, config: InventoryConfig) -> FduInventoryHandle:
    handle = await FduInventoryBackend().open(root, config)
    for _attempt in range(2_000):
        if (await handle.read(ReadRequest())).state.phase in _SETTLED:
            return handle
        await asyncio.sleep(0.005)
    await handle.close()
    raise AssertionError("fdu did not settle")


async def _audit(handle: FduInventoryHandle, queries: Sequence[ComposedQuery]) -> ImageAudit:
    """An audit at whatever version fdu holds long enough to be read whole at."""

    for _attempt in range(400):
        audit = await audit_image(handle, queries)
        if audit is not None:
            return audit
        await asyncio.sleep(0.01)
    raise AssertionError("fdu never held one version long enough to audit")


async def _reaches_fdu(
    handle: FduInventoryHandle, mode: Mode, touched: set[str], before: int
) -> None:
    """Wait until fdu has committed something after sequence *before*: what it observed
    itself, or, unobserved, what a refresh of each touched top-level name verified."""

    if mode == "off":
        await handle.refresh(
            RefreshRequest(
                observations=tuple(RefreshObservation(path=name) for name in sorted(touched))
            )
        )
    for _attempt in range(1_000):
        if (await handle.read(ReadRequest())).version.sequence != before:
            # One more beat lets the commits of one change land together or apart, as
            # they will; the audit is exact at whichever version it reads.
            await asyncio.sleep(0.02)
            return
        await asyncio.sleep(0.005)
    raise AssertionError(f"fdu committed nothing for a change to {sorted(touched)}")


async def run_differential(root: Path, *, seed: int, steps: int, mode: Mode) -> dict[str, int]:
    """Change *root* *steps* times and hold the patched image to the whole one after
    each; returns the handle's composition counts."""

    mutator = Mutator(root, seed)
    seed_corpus(root, mutator.random)
    queries = composed_queries()
    handle = await open_settled(root, InventoryConfig(watch_mode=mode))
    try:
        assert_patched_is_whole(await _audit(handle, queries), f"seed {seed} before any change")
        for step in range(steps):
            before = (await handle.read(ReadRequest())).version.sequence
            touched = mutator.burst() if step == steps // 2 else mutator.step()
            await _reaches_fdu(handle, mode, touched, before)
            audit = await _audit(handle, queries)
            assert_patched_is_whole(audit, f"seed {seed} step {step} ({sorted(touched)})")
        return handle.compositions()
    finally:
        await handle.close()


# Two seeds an arrangement, each 40 steps of one to three changes with a burst in the
# middle: every kind of change above several times over, in about ten seconds a case.
@pytest.mark.parametrize("mode", ["native", "off"])
@pytest.mark.parametrize("seed", [20261130, 5])
def test_a_patched_image_is_the_image_read_whole(tmp_path: Path, seed: int, mode: Mode) -> None:
    counts = asyncio.run(run_differential(tmp_path, seed=seed, steps=40, mode=mode))
    rebuilt = {name: count for name, count in counts.items() if name.startswith("image_rebuild_")}
    # The differential is of patches: every step but those with a stated reason to
    # read whole moved the one image built at the start.
    assert counts["image_patches"] >= 30, counts
    assert counts["images"] == 1 + sum(rebuilt.values()), counts
    assert set(rebuilt) <= {"image_rebuild_too_many_paths"}, counts


# ── When a patch gives way, and what it leaves alone ────────────────────────────────────


def _flat(root: Path, files: int) -> None:
    (root / ".git").mkdir()
    for position in range(files):
        _write(root / f"d{position % 5}" / f"f{position}.txt", position + 1, 60)


async def _changed(handle: FduInventoryHandle, path: str, before: int) -> None:
    await _reaches_fdu(handle, "off", {path.split("/")[0]}, before)


def _counting(max_work: int = DEFAULT_QUERY_MAX_WORK) -> FilteredTreeQuery:
    return FilteredTreeQuery(
        query_id="count",
        max_depth=8,
        max_work=max_work,
        filter=InventoryFilter(as_of_ns=_AS_OF_NS),
    )


def _files(projection: ProjectionResult) -> int:
    """The files a composed tree of the whole root counted."""

    assert isinstance(projection, FilteredTreeProjection), projection
    return projection.matching_files


def test_a_change_patches_only_the_paths_it_names(tmp_path: Path) -> None:
    _flat(tmp_path, 200)
    rollup = ReadRequest(queries=(RollupQuery(query_id="r"),))

    async def run() -> None:
        handle = await open_settled(tmp_path, InventoryConfig(watch_mode="off"))
        try:
            first = await handle.read(rollup)
            with (tmp_path / "d3/f3.txt").open("ab") as stream:
                stream.write(b"more")
            await _changed(handle, "d3/f3.txt", first.version.sequence)
            second = await handle.read(rollup)
            assert second.version.sequence > first.version.sequence
            assert second.projections != first.projections
            counts = handle.compositions()
            assert (counts["images"], counts["image_patches"]) == (1, 1)
            # The file, its folder, and the root: not the two hundred entries beside them.
            assert counts["image_patch_paths"] == 3
            assert_patched_is_whole(await _audit(handle, composed_queries()), "one append")
        finally:
            await handle.close()

    asyncio.run(run())


def test_a_change_past_the_patch_bound_reads_the_image_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _flat(tmp_path, 50)
    monkeypatch.setattr(fdu_inventory, "PATCH_MAX_PATHS", 8)
    rollup = ReadRequest(queries=(RollupQuery(query_id="r"),))

    async def run() -> None:
        handle = await open_settled(tmp_path, InventoryConfig(watch_mode="off"))
        try:
            first = await handle.read(rollup)
            for position in range(20):
                _write(tmp_path / "d0" / f"more{position}.txt", 1, 60)
            await _changed(handle, "d0", first.version.sequence)
            await handle.read(rollup)
            counts = handle.compositions()
            assert counts["images"] == 2
            assert counts["image_rebuild_too_many_paths"] == 1
            assert "image_patches" not in counts
            assert_patched_is_whole(await _audit(handle, composed_queries()), "a whole read")
        finally:
            await handle.close()

    asyncio.run(run())


def test_a_journal_that_no_longer_reaches_the_image_reads_it_whole(tmp_path: Path) -> None:
    _flat(tmp_path, 50)
    rollup = ReadRequest(queries=(RollupQuery(query_id="r"),))
    # The smallest journal fdu opens with, which two bursts of long names overrun.
    config = InventoryConfig(watch_mode="off", change_queue_size=1)

    async def run() -> None:
        handle = await open_settled(tmp_path, config)
        try:
            first = await handle.read(rollup)
            sequence = first.version.sequence
            for burst in range(2):
                for position in range(_BURST_FILES):
                    _write(tmp_path / f"burst{burst}" / f"{'long' * 20}{position}.txt", 1, 60)
                await _changed(handle, f"burst{burst}", sequence)
                sequence = (await handle.read(ReadRequest())).version.sequence
            _rollup, answer = (
                await handle.read(ReadRequest(queries=(*rollup.queries, _counting())))
            ).projections
            counts = handle.compositions()
            assert counts["images"] == 2
            assert counts["image_rebuild_journal_reset"] == 1
            # Built once more, the image answers with both bursts in it.
            assert _files(answer) == 50 + 2 * _BURST_FILES
            assert_patched_is_whole(await _audit(handle, composed_queries()), "after a reset")
        finally:
            await handle.close()

    asyncio.run(run())


def test_a_patch_leaves_a_retained_continuation_at_its_own_version(tmp_path: Path) -> None:
    _flat(tmp_path, 40)
    unfiltered = InventoryFilter(as_of_ns=_AS_OF_NS)

    def paged(after: str | None = None) -> FilteredTreeQuery:
        return FilteredTreeQuery(
            query_id="t", max_depth=3, max_rows=7, filter=unfiltered, after=after
        )

    async def run() -> None:
        handle = await open_settled(tmp_path, InventoryConfig(watch_mode="off"))
        try:
            first = await handle.read(ReadRequest(queries=(paged(),)))
            (page,) = first.projections
            assert isinstance(page, FilteredTreeProjection) and page.next_page is not None
            (tmp_path / "d1/f1.txt").unlink()
            await _changed(handle, "d1/f1.txt", first.version.sequence)
            moved = await handle.read(ReadRequest(queries=(paged(),)))
            assert handle.compositions()["image_patches"] == 1
            # The page retained before the patch still pages the rows of its version,
            # the deleted file among them, and a fresh pinned read of that version,
            # which fdu no longer holds, is refused rather than answered from the
            # image that moved on.
            rows = list(page.entries)
            while page.next_page is not None:
                following = await handle.read(
                    ReadRequest(queries=(paged(page.next_page),), at_version=first.version)
                )
                assert following.version == first.version
                (page,) = following.projections
                assert isinstance(page, FilteredTreeProjection)
                rows.extend(page.entries)
            assert "d1/f1.txt" in {entry.path for entry in rows}
            (now,) = moved.projections
            assert isinstance(now, FilteredTreeProjection)
            assert now.matching_files == 39
            with pytest.raises(VersionUnavailableError):
                await handle.read(ReadRequest(queries=(paged(),), at_version=first.version))
        finally:
            await handle.close()

    asyncio.run(run())


# ── The invariant: one version, never backward, held to fdu's counts ────────────────────


def test_an_image_never_moves_back_to_an_older_version(tmp_path: Path) -> None:
    """An image past a read's version is never answered from: fdu has left that
    version, so the read starts over or, pinned, is refused, and the image stays where
    it is rather than moving back."""

    _flat(tmp_path, 30)
    rollup = RollupQuery(query_id="r")

    async def run() -> None:
        handle = await open_settled(tmp_path, InventoryConfig(watch_mode="off"))
        try:
            first = await handle.read(ReadRequest(queries=(rollup,)))
            (tmp_path / "d2/f2.txt").unlink()
            await _changed(handle, "d2/f2.txt", first.version.sequence)
            await handle.read(ReadRequest(queries=(rollup,)))
            held = handle._image
            assert held is not None and held.exact and held.sequence > first.version.sequence
            older = handle._native_expected(first.version)
            assert older is not None
            index = handle._require_index()
            with handle._projector_lock, pytest.raises(fdu_inventory._VersionMovedError):
                handle._materialize(
                    index,
                    older,
                    final=True,
                    root_entry=None,
                    total_entries=0,
                    max_paths=fdu_inventory.PATCH_MAX_PATHS,
                    state=first.state,
                    diagnostics=handle._diagnostics(None),
                )
            assert handle._image is held and handle._projector.loaded_sequence == held.sequence
            with pytest.raises(VersionUnavailableError):
                await handle.read(ReadRequest(queries=(rollup,), at_version=first.version))
        finally:
            await handle.close()

    asyncio.run(run())


def test_a_patch_that_disagrees_with_fdus_counts_is_built_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """fdu's own counts at the read's version are the check on every patch: one that
    lost a removal, as a journal missing a change would, keeps an entry fdu dropped,
    and is built again rather than served."""

    _flat(tmp_path, 40)
    rollup = ReadRequest(queries=(RollupQuery(query_id="r"), _counting()))
    patch = ImageProjector.patch

    def losing_removals(self: ImageProjector, **arguments: object) -> None:
        arguments["removals"] = ()
        patch(self, **arguments)  # pyright: ignore[reportArgumentType]

    async def run() -> None:
        handle = await open_settled(tmp_path, InventoryConfig(watch_mode="off"))
        try:
            first = await handle.read(rollup)
            monkeypatch.setattr(ImageProjector, "patch", losing_removals)
            (tmp_path / "d4/f4.txt").unlink()
            await _changed(handle, "d4/f4.txt", first.version.sequence)
            _rollup, answer = (await handle.read(rollup)).projections
            counts = handle.compositions()
            assert counts["image_rebuild_count_mismatch"] == 1
            assert counts["images"] == 2
            assert _files(answer) == 39
            monkeypatch.setattr(ImageProjector, "patch", patch)
            assert_patched_is_whole(await _audit(handle, composed_queries()), "a bad patch")
        finally:
            await handle.close()

    asyncio.run(run())


def test_a_build_that_disagrees_with_fdus_counts_is_read_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A build read in pieces is held to fdu's counts too, and one that lost an entry
    is read again whole, in pages pinned to the read's version, which is the
    definition of fdu's image at a version."""

    _flat(tmp_path, 40)
    finish = FduInventoryHandle._finish
    lost: list[str] = []

    def losing_a_file(
        self: FduInventoryHandle,
        entries: dict[str, object],
        held: fdu_inventory._HeldImage,
    ) -> object:
        if not lost:  # The first image made, read in pieces, and no other.
            lost.append("d0/f0.txt")
            entries.pop("d0/f0.txt")
        return finish(self, entries, held)  # pyright: ignore[reportArgumentType]

    async def run() -> None:
        handle = await open_settled(tmp_path, InventoryConfig(watch_mode="off"))
        try:
            monkeypatch.setattr(FduInventoryHandle, "_finish", losing_a_file)
            (answer,) = (await handle.read(ReadRequest(queries=(_counting(),)))).projections
            monkeypatch.setattr(FduInventoryHandle, "_finish", finish)
            counts = handle.compositions()
            assert counts["image_rebuild_build_count_mismatch"] == 1
            assert _files(answer) == 40
            assert_patched_is_whole(await _audit(handle, composed_queries()), "a bad build")
        finally:
            await handle.close()

    asyncio.run(run())


# ── What a patch is charged, and what close waits for ──────────────────────────────────


def test_a_read_is_charged_the_native_work_of_its_image(tmp_path: Path) -> None:
    """A composed read is charged its projection, as the Python provider charges it,
    and the native work of bringing the image to its version: a build's reads of every
    entry, nothing for an image reused as it is, and for a patch the journal's commits
    and one lookup a path it named, each charged the path's depth."""

    _flat(tmp_path, 200)
    rollup = ReadRequest(queries=(RollupQuery(query_id="r"),))
    entries = 1 + 5 + 200

    async def run() -> None:
        handle = await open_settled(tmp_path, InventoryConfig(watch_mode="off"))
        try:
            built = await handle.read(rollup)
            reused = await handle.read(ReadRequest(queries=(RollupQuery(query_id="r"),)))
            assert reused.version == built.version
            # The build read every entry once more than the projection visited them.
            assert built.work.rows_visited - reused.work.rows_visited >= entries
            assert reused.work.commits_visited == 0
            with (tmp_path / "d3/f3.txt").open("ab") as stream:
                stream.write(b"more")
            await _changed(handle, "d3/f3.txt", built.version.sequence)
            patched = await handle.read(rollup)
            counts = handle.compositions()
            assert counts["image_patches"] == 1
            assert patched.work.commits_visited == counts["image_patch_commits"] >= 1
            # `d3` and `d3/f3.txt`, looked up at two and three rows: the root is the
            # read's own first call, which a reused image is charged too.
            charged = patched.work.rows_visited - reused.work.rows_visited
            assert 0 < charged <= (counts["image_patch_paths"] - 1) * 3
        finally:
            await handle.close()

    asyncio.run(run())


def test_a_patch_reads_no_more_paths_than_its_queries_allow(tmp_path: Path) -> None:
    """The smallest `max_work` among the queries a patch answers bounds the paths it
    reads, as the entry count bounds a build: past it the image is built, which reads
    no more than the entries the bound already admits."""

    _flat(tmp_path, 50)
    bound = 25

    def rollup() -> ReadRequest:
        return ReadRequest(queries=(RollupQuery(query_id="r", max_work=bound), _counting(bound)))

    async def run() -> None:
        handle = await open_settled(tmp_path, InventoryConfig(watch_mode="off"))
        try:
            first = await handle.read(ReadRequest(queries=(RollupQuery(query_id="r"),)))
            for position in range(40):
                (tmp_path / f"d{position % 5}" / f"f{position}.txt").unlink()
            await _changed(handle, "d0", first.version.sequence)
            await handle.refresh(
                RefreshRequest(
                    observations=tuple(RefreshObservation(path=f"d{n}") for n in range(5))
                )
            )
            _rollup, answer = (await handle.read(rollup())).projections
            counts = handle.compositions()
            assert counts["image_rebuild_too_many_paths"] == 1
            assert "image_patches" not in counts
            assert _files(answer) == 10
        finally:
            await handle.close()

    asyncio.run(run())


def test_close_ends_a_patch_at_its_next_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`close()` waits for no whole patch: a patch checks before every native read of
    `NATIVE_MAX_PROJECTIONS` lookups whether the handle is closing, so close takes at
    most one, and the read is closed."""

    _flat(tmp_path, 200)
    read_s = 0.3
    translate = fdu_inventory._translate
    patching = threading.Event()

    def slow_lookups(function: Callable[..., object], /, *args: object, **kwargs: object):
        if args and all(isinstance(argument, fdu_native.Lookup) for argument in args):
            patching.set()
            time.sleep(read_s)
        return translate(function, *args, **kwargs)

    async def run() -> tuple[float, BaseException | None]:
        handle = await open_settled(tmp_path, InventoryConfig(watch_mode="off"))
        first = await handle.read(ReadRequest(queries=(RollupQuery(query_id="r"),)))
        for position in range(200):
            with (tmp_path / f"d{position % 5}" / f"f{position}.txt").open("ab") as stream:
                stream.write(b"more")
        await _changed(handle, "d0", first.version.sequence)
        await handle.refresh(
            RefreshRequest(observations=tuple(RefreshObservation(path=f"d{n}") for n in range(5)))
        )
        monkeypatch.setattr(fdu_inventory, "_translate", slow_lookups)
        reading = asyncio.create_task(
            handle.read(ReadRequest(queries=(RollupQuery(query_id="r"),)))
        )
        assert await asyncio.to_thread(patching.wait, 30)
        started = time.monotonic()
        await handle.close()
        closed_s = time.monotonic() - started
        failure: BaseException | None = None
        try:
            await reading
        except BaseException as error:
            failure = error
        return closed_s, failure

    closed_s, failure = asyncio.run(run())
    # The patch reads more than two hundred paths, 16 to a read: well over a dozen
    # reads at `read_s` each, of which close waits for the one in flight.
    assert closed_s < 3 * read_s, closed_s
    assert isinstance(failure, InventoryClosedError)


# ── An image built while fdu moves ──────────────────────────────────────────────────────


def _moving_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, page_rows: int, change_at: int
) -> tuple[dict[str, int], ImageAudit, int]:
    """Build the first image of 200 files in five folders, *page_rows* to a native page,
    with a file deleted from the first folder and one added to the last, and both
    refreshed, just before the build's native read number *change_at*. Returns the
    composition counts, an audit, and the files the first composed read counted."""

    _flat(tmp_path, 200)
    monkeypatch.setattr(fdu_inventory, "NATIVE_MAX_PAGE_ROWS", page_rows)
    translate = fdu_inventory._translate
    tree_reads = 0

    async def run() -> tuple[dict[str, int], ImageAudit, int]:
        handle = await open_settled(tmp_path, InventoryConfig(watch_mode="off"))
        index = handle._require_index()

        def changing(function: Callable[..., object], /, *args: object, **kwargs: object):
            nonlocal tree_reads
            if any(isinstance(argument, fdu_native.Tree) for argument in args):
                tree_reads += 1
                if tree_reads == change_at:
                    (tmp_path / "d0/f0.txt").unlink()
                    _write(tmp_path / "d4/added.txt", 3, 60)
                    index.refresh(["d0", "d4"])
            return translate(function, *args, **kwargs)

        monkeypatch.setattr(fdu_inventory, "_translate", changing)
        try:
            tree = FilteredTreeQuery(
                query_id="t", max_depth=3, filter=InventoryFilter(as_of_ns=_AS_OF_NS)
            )
            (answer,) = (await handle.read(ReadRequest(queries=(tree,)))).projections
            assert isinstance(answer, FilteredTreeProjection)
            counts = handle.compositions()
            monkeypatch.setattr(fdu_inventory, "_translate", translate)
            audit = await _audit(handle, composed_queries())
            return counts, audit, answer.matching_files
        finally:
            await handle.close()

    return asyncio.run(run())


def test_an_image_built_while_fdu_moves_is_patched_to_one_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No read of a build is pinned, so the pieces read after a change are of a later
    version than those before. The image is kept, the journal names what changed
    since the build began, and the next attempt's patch makes it one version's: the
    folder read before the change loses its file, though nothing read it again whole."""

    counts, audit, files = _moving_build(tmp_path, monkeypatch, page_rows=64, change_at=4)
    assert files == 200
    assert (counts["images"], counts["images_across_versions"]) == (1, 1)
    assert (counts["image_patches"], counts["read_retries"]) == (1, 1)
    assert not any(name.startswith("image_rebuild_") for name in counts)
    assert_patched_is_whole(audit, "an image built across versions")


def test_a_folder_wider_than_a_page_is_listed_at_one_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A folder with more children than a native page is the one piece whose pages need
    fdu to hold a version, and it is read again when fdu does not."""

    # Forty files a folder at sixteen rows a page: every folder's listing is three pages.
    counts, audit, files = _moving_build(tmp_path, monkeypatch, page_rows=16, change_at=3)
    assert files == 200
    assert counts["images"] == 1
    assert counts["image_wide_listings"] >= 5
    assert_patched_is_whole(audit, "an image of wide folders")


# ── A directory wider than a native page, at its real width ─────────────────────────────

# More direct children than one native page holds (`NATIVE_MAX_PAGE_ROWS`), so its
# listing takes two pages, which need fdu to hold one version between them.
_WIDE_FILES: Final = 4_200


def _wide(root: Path) -> None:
    (root / ".git").mkdir()
    wide = root / "wide"
    wide.mkdir()
    for position in range(_WIDE_FILES):
        (wide / f"w{position:04d}.txt").write_bytes(b"x")
    for position in range(30):
        _write(root / f"d{position % 3}" / f"f{position}.txt", position + 1, 60)
    (root / ".logs").mkdir()
    (root / ".logs/run.jsonl").write_text("{}\n")


@pytest.mark.parametrize("moves", [1, fdu_inventory.WIDE_LISTING_ATTEMPTS])
def test_a_wide_folder_is_listed_again_when_fdu_moves_between_its_pages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, moves: int
) -> None:
    """fdu moves before the second page of the wide folder's listing *moves* times.
    Within `WIDE_LISTING_ATTEMPTS` the listing is read again; past it the read starts
    over and builds again. Either way the read answers, and its image is the version
    read whole."""

    _wide(tmp_path)
    translate = fdu_inventory._translate
    continued = 0

    async def run() -> tuple[dict[str, int], ImageAudit, int]:
        handle = await open_settled(tmp_path, InventoryConfig(watch_mode="off"))
        index = handle._require_index()

        def moving(function: Callable[..., object], /, *args: object, **kwargs: object):
            nonlocal continued
            if any(isinstance(argument, fdu_native.Continue) for argument in args):
                continued += 1
                if continued <= moves:
                    with (tmp_path / ".logs/run.jsonl").open("ab") as stream:
                        stream.write(b'{"event": "tick"}\n')
                    index.refresh([".logs/run.jsonl"])
            return translate(function, *args, **kwargs)

        monkeypatch.setattr(fdu_inventory, "_translate", moving)
        try:
            (answer,) = (await handle.read(ReadRequest(queries=(_counting(),)))).projections
            counts = handle.compositions()
            monkeypatch.setattr(fdu_inventory, "_translate", translate)
            audit = await _audit(handle, composed_queries())
            return counts, audit, _files(answer)
        finally:
            await handle.close()

    counts, audit, files = asyncio.run(run())
    assert files == _WIDE_FILES + 30 + 1
    assert counts["image_wide_listings"] == moves + 1
    if moves == fdu_inventory.WIDE_LISTING_ATTEMPTS:
        assert counts["read_retries"] >= 1
    assert_patched_is_whole(audit, f"a wide folder after {moves} moves")


def test_composed_reads_answer_while_a_file_is_appended_to(tmp_path: Path) -> None:
    """The case patching exists for: fdu observing a root, one file appended to many
    times a second, and composed reads of every kind answering throughout, each at one
    version, from the one image built at the start. The root holds a folder wider than
    a native page, whose listing needs fdu to hold a version."""

    _wide(tmp_path)
    queries = composed_queries()
    stop = threading.Event()

    def append() -> None:
        with (tmp_path / ".logs/run.jsonl").open("ab", buffering=0) as stream:
            while not stop.is_set():
                stream.write(b'{"event": "tick"}\n')
                stop.wait(0.05)

    async def run() -> tuple[dict[str, int], set[int], int, ImageAudit]:
        handle = await open_settled(tmp_path, InventoryConfig(watch_mode="native"))
        appender = threading.Thread(target=append, daemon=True)
        versions: set[int] = set()
        answered = 0
        try:
            appender.start()
            deadline = time.monotonic() + 2.0
            position = 0
            while time.monotonic() < deadline:
                query = queries[position % len(queries)]
                position += 1
                result = await handle.read(ReadRequest(queries=(query,)))
                versions.add(result.version.sequence)
                answered += 1
            stop.set()
            appender.join()
            return handle.compositions(), versions, answered, await _audit(handle, queries)
        finally:
            stop.set()
            await handle.close()

    counts, versions, answered, audit = asyncio.run(run())
    # Twenty appends a second for two seconds move fdu's version many times; every
    # read answered (a refusal would have raised), at many of those versions.
    assert answered >= len(composed_queries()), counts
    assert len(versions) >= 3, (versions, counts)
    assert counts["images"] == 1, counts
    assert counts["image_patches"] >= 2, counts
    assert_patched_is_whole(audit, "after reads under churn")


# ── A catalog fdu cannot hold a version for ─────────────────────────────────────────────

# More files than one native page holds, so a catalog of them is a chain of native
# pages that needs fdu to hold one version between them.
_CATALOG_FILES: Final = 6_000
# What a catalog of them holds: the three in four that are not ignored `.log` files, and
# the log the runs append to.
_CATALOGED: Final = _CATALOG_FILES * 3 // 4 + 1


def _catalog_corpus(root: Path) -> None:
    (root / ".git").mkdir()
    (root / ".gitignore").write_text("*.log\n", encoding="utf-8")
    for position in range(_CATALOG_FILES):
        extension = (".py", ".md", ".log", ".txt")[position % 4]
        _write(root / f"d{position // 100:02d}" / f"c{position}{extension}", position % 97, 60)
    (root / ".logs").mkdir()
    (root / ".logs/run.jsonl").write_text("{}\n")


def _catalog(max_rows: int = 100_000, after: str | None = None) -> CatalogQuery:
    return CatalogQuery(query_id="catalog", max_rows=max_rows, count_cap=4_000, after=after)


async def _catalog_pages(
    handle: FduInventoryHandle, query: CatalogQuery, first: ReadResult
) -> tuple[list[CatalogRecord], CountResult]:
    """Every record of the catalog whose first page *first* is, its later pages read at
    its version, and the count its first page reported."""

    (page,) = first.projections
    assert isinstance(page, CatalogProjection), page
    records = list(page.records)
    count = page.total_matches
    while page.next_page is not None:
        following = await handle.read(
            ReadRequest(queries=(replace(query, after=page.next_page),), at_version=first.version)
        )
        assert following.version == first.version
        (page,) = following.projections
        assert isinstance(page, CatalogProjection), page
        records.extend(page.records)
    return records, count


@pytest.mark.parametrize("max_rows", [100_000, 1_500])
def test_a_catalog_fdu_cannot_hold_a_version_for_is_answered_from_the_image(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, max_rows: int
) -> None:
    """fdu moves between the native pages of a catalog. The read's next attempt answers
    it from the image at that attempt's version, counted as a fallback, and the answer,
    paged through the projector's continuations, is the native catalog of the same
    version: the same records, in the same order, with the same count."""

    _catalog_corpus(tmp_path)
    translate = fdu_inventory._translate
    moved = 0

    async def run() -> tuple[list[CatalogRecord], CountResult, list[CatalogRecord], CountResult]:
        handle = await open_settled(tmp_path, InventoryConfig(watch_mode="off"))
        index = handle._require_index()

        def moving(function: Callable[..., object], /, *args: object, **kwargs: object):
            nonlocal moved
            # The catalog's first follow-up read: the next native page of a page as
            # large as fdu allows, or the count of a page that stops short of the end.
            if not moved and any(
                isinstance(argument, (fdu_native.Continue, fdu_native.Aggregate))
                for argument in args
            ):
                moved += 1
                with (tmp_path / ".logs/run.jsonl").open("ab") as stream:
                    stream.write(b'{"event": "tick"}\n')
                index.refresh([".logs/run.jsonl"])
            return translate(function, *args, **kwargs)

        try:
            monkeypatch.setattr(fdu_inventory, "_translate", moving)
            query = _catalog(max_rows)
            fallback = await handle.read(ReadRequest(queries=(query,)))
            monkeypatch.setattr(fdu_inventory, "_translate", translate)
            records, count = await _catalog_pages(handle, query, fallback)
            counts = handle.compositions()
            assert counts["fallback_catalog"] == 1, counts
            assert counts.get("fallback_catalog_continuations", 0) == (
                0 if max_rows >= _CATALOGED else -(-_CATALOGED // max_rows) - 1
            )
            # fdu holds the fallback's version now that nothing changes: the native
            # catalog of that version, pinned to it, is the answer's oracle.
            native = await handle.read(ReadRequest(queries=(query,), at_version=fallback.version))
            native_records, native_count = await _catalog_pages(handle, query, native)
            assert handle.compositions()["fallback_catalog"] == 1
            return records, count, native_records, native_count
        finally:
            await handle.close()

    records, count, native_records, native_count = asyncio.run(run())
    assert moved == 1
    assert len(records) == _CATALOGED
    assert records == native_records
    assert count == native_count


def test_a_pinned_catalog_is_never_answered_from_an_image_of_another_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A catalog pinned to a version fdu leaves while its pages are read is refused,
    as before: the image answers only a read that fdu's journal can bring it to, and
    that is never an older version."""

    _catalog_corpus(tmp_path)
    translate = fdu_inventory._translate

    async def run() -> dict[str, int]:
        handle = await open_settled(tmp_path, InventoryConfig(watch_mode="off"))
        index = handle._require_index()
        pinned = await handle.read(ReadRequest())

        def moving(function: Callable[..., object], /, *args: object, **kwargs: object):
            if any(isinstance(argument, fdu_native.Continue) for argument in args):
                with (tmp_path / ".logs/run.jsonl").open("ab") as stream:
                    stream.write(b'{"event": "tick"}\n')
                index.refresh([".logs/run.jsonl"])
            return translate(function, *args, **kwargs)

        try:
            monkeypatch.setattr(fdu_inventory, "_translate", moving)
            with pytest.raises(VersionUnavailableError):
                await handle.read(ReadRequest(queries=(_catalog(),), at_version=pinned.version))
            return handle.compositions()
        finally:
            monkeypatch.setattr(fdu_inventory, "_translate", translate)
            await handle.close()

    counts = asyncio.run(run())
    assert "fallback_catalog" not in counts and "images" not in counts, counts


def test_catalog_reads_answer_while_a_file_is_appended_to(tmp_path: Path) -> None:
    """The catalog the host reads whole, as `/api/catalog` and the activity tracker do,
    answers every time while fdu observes a file appended to many times a second."""

    _catalog_corpus(tmp_path)
    stop = threading.Event()

    def append() -> None:
        with (tmp_path / ".logs/run.jsonl").open("ab", buffering=0) as stream:
            while not stop.is_set():
                stream.write(b'{"event": "tick"}\n')
                stop.wait(0.05)

    async def run() -> tuple[dict[str, int], int]:
        handle = await open_settled(tmp_path, InventoryConfig(watch_mode="native"))
        appender = threading.Thread(target=append, daemon=True)
        answered = 0
        try:
            appender.start()
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline:
                result = await handle.read(ReadRequest(queries=(_catalog(),)))
                records, _count = await _catalog_pages(handle, _catalog(), result)
                assert len(records) == _CATALOGED
                answered += 1
            return handle.compositions(), answered
        finally:
            stop.set()
            await handle.close()

    counts, answered = asyncio.run(run())
    assert answered >= 2, counts
