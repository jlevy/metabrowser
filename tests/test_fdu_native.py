"""The kinds fdu answers itself, through its own projections rather than an image the
Python engine reads: what holds each to the Python provider's answer, and what proves the
answer was fdu's.

Recent and the filtered tree are answered from fdu's ``ReportProjection``
(``_native_recent`` and ``_native_filtered`` in ``providers/fdu_inventory.py``) wherever a
report selection states the query exactly, a filtered tree only where its filter drops
every symlink, and composed otherwise or where fdu's work ceiling refuses. So each case here
compares fdu with the Python provider while the adapter's image projector cannot answer,
and reads the adapter's own counts; the conformance registry's Recent cases are run again
the same way, so each of their verdicts on fdu is about fdu.

The module skips where fdu is not installed (``tests/fdu_lane.py``).
"""

from __future__ import annotations

import asyncio
import inspect
import itertools
import os
import subprocess
from collections.abc import Callable, Iterator, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any, Final

import pytest

from tests.fdu_lane import require_fdu

require_fdu()

from fdu import opened as fdu

from metabrowser.inventory_engine.contract import (
    EntryType,
    FilteredTreeProjection,
    FilteredTreeQuery,
    InventoryConfig,
    InventoryFilter,
    InventoryHandle,
    LifecyclePhase,
    ObservationKind,
    ProjectionResult,
    QueryLimitProjection,
    ReadQuery,
    ReadRequest,
    RecentProjection,
    RecentQuery,
    RefreshObservation,
    RefreshRequest,
    canonical_inventory_path,
)
from metabrowser.inventory_engine.factory import create_inventory_backend
from metabrowser.inventory_engine.providers import fdu_inventory
from metabrowser.inventory_engine.providers.fdu_inventory import FduInventoryHandle
from metabrowser.inventory_engine.selection import InventoryProvider
from tests import test_inventory_provider_contract as contract_cases

_CONFIG: Final = InventoryConfig(watch_mode="off")
_SETTLED: Final = {LifecyclePhase.READY, LifecyclePhase.WATCHING, LifecyclePhase.STOPPED}
_SECOND: Final = 1_000_000_000
_HOUR: Final = 3_600
_DAY: Final = 86_400
# The instant every case reads at, deliberately not a whole microsecond: a window edge
# fdu rounded to its `datetime` precision would keep the files a few nanoseconds outside.
_AS_OF: Final = 1_800_000_000 * _SECOND + 123_456_789
_IGNORE: Final = "build/\n*.log\n!keep.log\n"


def _corpus(root: Path) -> Path:
    """Files whose Recent answers part where a mapping could go wrong: an ignored folder
    and an ignored pattern with a negation, compound and suffix extensions, extensionless
    names, glob syntax, `%`, a backslash, and non-ASCII in names and folders, equal
    mtimes across a page boundary, files a nanosecond either side of each window edge,
    and symlinks, which Recent never lists."""

    files: dict[str, int] = {}
    for position in range(40):
        files[f"src/pkg{position % 3}/m{position:02d}.py"] = (
            _AS_OF - (position + 1) * _HOUR * _SECOND
        )
    for position in range(12):
        # One mtime for twelve files in three folders: ties straddle any small page.
        files[f"ties/t{position % 3}/f{position:02d}.txt"] = _AS_OF - 5 * _HOUR * _SECOND
    for label, seconds in (("hour", _HOUR), ("day", _DAY), ("week", 7 * _DAY)):
        for name, offset in (("in", -1), ("edge", 0), ("out", 1)):
            files[f"edges/{label}-{name}.txt"] = _AS_OF - seconds * _SECOND - offset
    for rel in (
        "build/out.o",
        "build/sub/deep.o",
        "build/sub/keep.log",
        "src/debug.log",
        "src/pkg1/trace.log",
        "keep.log",
        "data/archive.tar.gz",
        "data/release.v2.zip",
        "data/bundle.min.js",
        "data/model.v3.qqq",
        "data/plain.qqq",
        "data/file.c++",
        "data/Makefile",
        "data/notes",
        "data/a.py",
        "data/a.pyx",
        "data/a.p",
        "data/UPPER.PY",
        "data/{br}.md",
        "data/w[e]ird.py",
        "data/st*ar.txt",
        "data/back\\slash.txt",
        "d%r/x.py",
        "d%r/sub/y.txt",
        "café/naïve.py",
        "sp ace/a.p/z.py",
        "x.py/inner.txt",
    ):
        files[rel] = _AS_OF - 3 * _DAY * _SECOND - len(rel)
    for rel, mtime in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * (len(rel) * 37 % 900))
        os.utime(path, ns=(mtime, mtime))
    (root / ".gitignore").write_text(_IGNORE, encoding="utf-8")
    (root / "links").mkdir()
    (root / "links" / "to-file.py").symlink_to("../data/a.py")
    (root / "links" / "to-dir").symlink_to("../src")
    (root / "build" / "link.o").symlink_to("out.o")
    # Two days old, inside the week and the age band, so a filter that keeps a link by
    # its own mtime has links to keep.
    for link in ("links/to-file.py", "links/to-dir", "build/link.o"):
        os.utime(
            root / link,
            ns=(_AS_OF - 2 * _DAY * _SECOND, _AS_OF - 2 * _DAY * _SECOND),
            follow_symlinks=False,
        )
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    return root


async def _open(provider: InventoryProvider, root: Path) -> InventoryHandle:
    handle = await create_inventory_backend(provider).open(root, _CONFIG)
    for _attempt in range(1_000):
        if (await handle.read(ReadRequest())).state.phase in _SETTLED:
            return handle
        await asyncio.sleep(0.005)
    await handle.close()
    raise AssertionError(f"the {provider.value} provider did not settle")


def _recent(query_id: str, **fields: Any) -> RecentQuery:
    return RecentQuery(query_id=query_id, as_of_ns=_AS_OF, **fields)


def _window(**fields: Any) -> InventoryFilter:
    return InventoryFilter(as_of_ns=_AS_OF, **fields)


# Recent queries a report selection states exactly, each part of the contract a mapping
# could get wrong: both ignored partitions and the order between them, ties at the page
# boundary, the count cap, `max_work` on both sides of the root's entry count, nanosecond
# window edges, the age band, size, suffix and compound extensions, filenames, and raw
# string prefixes, alone and with a name filter.
_NATIVE_CASES: Final = (
    _recent("default", max_rows=10),
    _recent("every-row", max_rows=10_000, count_cap=1_000_000),
    _recent("ties", max_rows=13, filter=InventoryFilter(include_ignored=False)),
    _recent("ignored-last", max_rows=200, filter=InventoryFilter(include_ignored=True)),
    _recent("ignored-cut", max_rows=60, filter=InventoryFilter(include_ignored=True)),
    _recent("capped", max_rows=3, count_cap=5, filter=InventoryFilter(include_ignored=True)),
    _recent("work-limit", max_rows=10, max_work=20),
    _recent("work-enough", max_rows=10, max_work=1_000),
    _recent("hour", max_rows=500, filter=_window(recency_seconds=_HOUR, include_ignored=True)),
    _recent("week", max_rows=500, filter=_window(recency_seconds=7 * _DAY)),
    _recent(
        "band",
        max_rows=500,
        filter=_window(band_within_seconds=7 * _DAY, older_than_seconds=_DAY, include_ignored=True),
    ),
    _recent("size", max_rows=500, filter=InventoryFilter(minimum_size=400, include_ignored=True)),
    _recent(
        "extensions",
        max_rows=500,
        filter=InventoryFilter(extensions=(".py", ".gz", ".zip", ".min.js"), include_ignored=True),
    ),
    _recent("filenames", max_rows=500, filter=InventoryFilter(filenames=("makefile", "notes"))),
    _recent(
        "prefix-folder", max_rows=500, prefix="src/", filter=InventoryFilter(include_ignored=True)
    ),
    _recent("prefix-raw", max_rows=500, prefix="s", filter=InventoryFilter(include_ignored=True)),
    _recent(
        "prefix-file", max_rows=500, prefix="keep.log", filter=InventoryFilter(include_ignored=True)
    ),
    _recent(
        "prefix-ignored",
        max_rows=500,
        prefix="build/s",
        filter=InventoryFilter(include_ignored=True),
    ),
    _recent("prefix-glob-syntax", max_rows=500, prefix="data/w[e]"),
    _recent("prefix-escape", max_rows=500, prefix="d%25r/"),
    _recent("prefix-partial-escape", max_rows=500, prefix="d%"),
    _recent("prefix-backslash", max_rows=500, prefix="data/back%5"),
    _recent("prefix-none", max_rows=500, prefix="data//x"),
    _recent(
        "prefix-and-suffix",
        max_rows=500,
        prefix="data/a.p",
        filter=InventoryFilter(extensions=(".py",), include_ignored=True),
    ),
    _recent(
        "prefix-and-name",
        max_rows=500,
        prefix="data/Make",
        filter=InventoryFilter(filenames=("makefile",)),
    ),
)
# Recent queries no fdu 0.6.0 report selection states exactly, which are composed: a
# one-component extension the registry matches only whole, one no logical extension can
# have, and a type group (U2).
_COMPOSED_CASES: Final = (
    _recent("whole-extension", max_rows=500, filter=InventoryFilter(extensions=(".qqq",))),
    _recent("no-extension", max_rows=500, filter=InventoryFilter(extensions=(".c++",))),
    _recent("type-group", max_rows=500, filter=InventoryFilter(type_group="code")),
)


class _NativeIndex:
    """The native index of the fdu handle a case opened, for a case that commits through
    it from inside the adapter's own call."""

    def __init__(self) -> None:
        self._index: fdu.OpenedIndex | None = None

    def hold(self, handle: FduInventoryHandle) -> None:
        self._index = handle._require_index()

    def __call__(self) -> fdu.OpenedIndex:
        assert self._index is not None
        return self._index


def _projector_cannot_answer(handle: FduInventoryHandle, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("the image projector answered a query fdu answers itself")

    monkeypatch.setattr(handle, "_compose", refuse)


async def _answers(handle: InventoryHandle, queries: Sequence[ReadQuery]) -> list[ProjectionResult]:
    return [(await handle.read(ReadRequest(queries=(query,)))).projections[0] for query in queries]


def _composition(counts: dict[str, int]) -> dict[str, int]:
    return {
        name: count for name, count in counts.items() if name.startswith(("image", "composed_"))
    }


def test_recent_is_fdus_own_answer_and_builds_no_image(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _corpus(tmp_path / "root")

    async def run() -> tuple[list[ProjectionResult], list[ProjectionResult], dict[str, int]]:
        python = await _open(InventoryProvider.PYTHON, root)
        native = await _open(InventoryProvider.FDU, root)
        try:
            assert isinstance(native, FduInventoryHandle)
            _projector_cannot_answer(native, monkeypatch)
            expected = await _answers(python, _NATIVE_CASES)
            answered = await _answers(native, _NATIVE_CASES)
            return expected, answered, native.compositions()
        finally:
            await python.close()
            await native.close()

    expected, answered, counts = asyncio.run(run())
    assert answered == expected
    assert _composition(counts) == {}
    limited = sum(isinstance(projection, QueryLimitProjection) for projection in expected)
    assert counts["native_recent"] == len(_NATIVE_CASES) - limited
    # The cases reach every part of the mapping they are meant to.
    recents = [projection for projection in expected if isinstance(projection, RecentProjection)]
    assert limited == 1
    assert any(projection.gitignored_directories for projection in recents)
    assert any(projection.truncated for projection in recents)
    assert any(not projection.entries for projection in recents)


def test_recent_filters_fdu_cannot_state_are_composed_and_still_agree(tmp_path: Path) -> None:
    root = _corpus(tmp_path / "root")

    async def run() -> tuple[list[ProjectionResult], list[ProjectionResult], dict[str, int]]:
        python = await _open(InventoryProvider.PYTHON, root)
        native = await _open(InventoryProvider.FDU, root)
        try:
            assert isinstance(native, FduInventoryHandle)
            expected = await _answers(python, _COMPOSED_CASES)
            answered = await _answers(native, _COMPOSED_CASES)
            return expected, answered, native.compositions()
        finally:
            await python.close()
            await native.close()

    expected, answered, counts = asyncio.run(run())
    assert answered == expected
    assert counts["composed_recent"] == len(_COMPOSED_CASES)
    assert "native_recent" not in counts


def _every_prefix(root: Path) -> Iterator[str]:
    """Every raw prefix of every canonical path in *root*, and strings no path starts
    with, from the Python provider's own catalog of names."""

    seen: set[str] = set()
    for path in sorted(root.rglob("*")):
        if ".git" in path.parts:
            continue
        canonical = canonical_inventory_path(path.relative_to(root).as_posix())
        for end in range(1, len(canonical) + 1):
            prefix = canonical[:end]
            if prefix not in seen:
                seen.add(prefix)
                yield prefix
    yield from ("/", "//", "src//", "%", "%0", "%5c", "d%2", "zzz")


def test_recent_prefix_is_a_raw_string_prefix_of_the_canonical_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Over the prefix space: every prefix of every path, with and without a name rule,
    and strings that start no path, answer as the Python provider's
    `entry.path.startswith(prefix)` does, natively every time."""

    root = _corpus(tmp_path / "root")
    prefixes = list(_every_prefix(root))
    rules = (
        InventoryFilter(include_ignored=True),
        InventoryFilter(extensions=(".py", ".tar.gz"), filenames=("notes",), include_ignored=True),
    )
    queries = [
        _recent(f"p{position}-{number}", max_rows=10_000, prefix=prefix, filter=rule)
        for position, prefix in enumerate(prefixes)
        for number, rule in enumerate(rules)
    ]

    async def run() -> tuple[tuple[ProjectionResult, ...], tuple[ProjectionResult, ...], int]:
        python = await _open(InventoryProvider.PYTHON, root)
        native = await _open(InventoryProvider.FDU, root)
        try:
            assert isinstance(native, FduInventoryHandle)
            _projector_cannot_answer(native, monkeypatch)
            expected: list[ProjectionResult] = []
            answered: list[ProjectionResult] = []
            for start in range(0, len(queries), 40):
                batch = tuple(queries[start : start + 40])
                expected.extend((await python.read(ReadRequest(queries=batch))).projections)
                answered.extend((await native.read(ReadRequest(queries=batch))).projections)
            return tuple(expected), tuple(answered), native.compositions()["native_recent"]
        finally:
            await python.close()
            await native.close()

    expected, answered, native_count = asyncio.run(run())
    assert answered == expected
    assert native_count == len(queries)
    assert (
        sum(bool(getattr(projection, "entries", ())) for projection in expected) > len(queries) / 2
    )


def test_ignored_folders_stand_when_the_version_moves_between_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An ignored row's folders are read after its report, unpinned, because a writer
    waiting for the walk commits as soon as it ends. A commit that cannot change them
    leaves them standing, as fdu's journal shows; the answer is the report's version's."""

    root = _corpus(tmp_path / "root")
    query = _recent(
        "r", max_rows=500, prefix="build/", filter=InventoryFilter(include_ignored=True)
    )
    translate = fdu_inventory._translate
    native_index = _NativeIndex()
    committed: list[int] = []

    def commit_before_the_folders(
        function: Callable[..., object], /, *args: object, **kwargs: object
    ):
        if not committed and args and all(isinstance(argument, fdu.Lookup) for argument in args):
            index = native_index()
            (root / "src" / "pkg0" / "m00.py").write_bytes(b"changed")
            receipt = index.refresh(["src/pkg0/m00.py"])
            committed.append(receipt.version.sequence)
        return translate(function, *args, **kwargs)

    async def run() -> tuple[ProjectionResult, ProjectionResult, dict[str, int]]:
        python = await _open(InventoryProvider.PYTHON, root)
        native = await _open(InventoryProvider.FDU, root)
        try:
            assert isinstance(native, FduInventoryHandle)
            native_index.hold(native)
            expected = (await python.read(ReadRequest(queries=(query,)))).projections[0]
            monkeypatch.setattr(fdu_inventory, "_translate", commit_before_the_folders)
            answered = (await native.read(ReadRequest(queries=(query,)))).projections[0]
            return expected, answered, native.compositions()
        finally:
            monkeypatch.setattr(fdu_inventory, "_translate", translate)
            await python.close()
            await native.close()

    expected, answered, counts = asyncio.run(run())
    assert committed
    assert answered == expected
    assert isinstance(answered, RecentProjection)
    assert answered.gitignored_directories == ("build", "build/sub")
    assert counts["recent_ancestor_checks"] == 1
    assert "read_retries" not in counts


def test_ignored_folders_are_read_again_when_a_rule_changes_between_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A `.gitignore` change between the report and its folders' reads can change what
    is ignored, so the read starts over and answers the new rules whole."""

    root = _corpus(tmp_path / "root")
    query = _recent("r", max_rows=500, prefix="src/", filter=InventoryFilter(include_ignored=True))
    translate = fdu_inventory._translate
    native_index = _NativeIndex()
    changed: list[bool] = []

    def change_a_rule_before_the_folders(
        function: Callable[..., object], /, *args: object, **kwargs: object
    ):
        if not changed and args and all(isinstance(argument, fdu.Lookup) for argument in args):
            index = native_index()
            (root / ".gitignore").write_text(_IGNORE + "src/pkg1/\n", encoding="utf-8")
            index.refresh([".gitignore"])
            changed.append(True)
        return translate(function, *args, **kwargs)

    async def run() -> tuple[ProjectionResult, dict[str, int]]:
        native = await _open(InventoryProvider.FDU, root)
        try:
            assert isinstance(native, FduInventoryHandle)
            native_index.hold(native)
            monkeypatch.setattr(fdu_inventory, "_translate", change_a_rule_before_the_folders)
            answered = (await native.read(ReadRequest(queries=(query,)))).projections[0]
            return answered, native.compositions()
        finally:
            monkeypatch.setattr(fdu_inventory, "_translate", translate)
            await native.close()

    answered, counts = asyncio.run(run())
    assert changed
    assert isinstance(answered, RecentProjection)
    assert answered.gitignored_directories == ("src/pkg1",)
    assert counts["recent_ancestor_checks"] >= 1
    assert counts["read_retries"] >= 1

    async def reference() -> ProjectionResult:
        python = await _open(InventoryProvider.PYTHON, root)
        try:
            return (await python.read(ReadRequest(queries=(query,)))).projections[0]
        finally:
            await python.close()

    assert answered == asyncio.run(reference())


def test_a_recent_fdus_work_ceiling_refuses_is_composed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """fdu refuses a report whose charge passes its ceiling, two or three times the
    root's entries against `NATIVE_MAX_PAGE_WORK`, where the contract still answers: that
    Recent is composed at the same version, and counted."""

    root = _corpus(tmp_path / "root")
    query = _recent("r", max_rows=50, filter=InventoryFilter(include_ignored=True))
    reports = FduInventoryHandle._recent_reports

    def under_a_tiny_ceiling(
        self: FduInventoryHandle, recent: RecentQuery
    ) -> list[fdu.Projection] | None:
        projections = reports(self, recent)
        if projections is None:
            return None
        return [
            replace(projection, max_work=1)
            if isinstance(projection, fdu.ReportProjection)
            else projection
            for projection in projections
        ]

    async def run() -> tuple[ProjectionResult, ProjectionResult, dict[str, int]]:
        python = await _open(InventoryProvider.PYTHON, root)
        native = await _open(InventoryProvider.FDU, root)
        try:
            assert isinstance(native, FduInventoryHandle)
            monkeypatch.setattr(FduInventoryHandle, "_recent_reports", under_a_tiny_ceiling)
            expected = (await python.read(ReadRequest(queries=(query,)))).projections[0]
            answered = (await native.read(ReadRequest(queries=(query,)))).projections[0]
            return expected, answered, native.compositions()
        finally:
            await python.close()
            await native.close()

    expected, answered, counts = asyncio.run(run())
    assert answered == expected
    assert (counts["recent_ceiling_fallbacks"], counts["composed_recent"]) == (1, 1)


def _reads_recent(function: Callable[..., object]) -> bool:
    return "RecentQuery(" in inspect.getsource(function)


_CONFORMANCE_RECENT_CASES: Final = tuple(
    function
    for name, function in sorted(vars(contract_cases).items())
    if name.startswith("test_")
    and callable(function)
    and "provider_factory" in inspect.signature(function).parameters
    and _reads_recent(function)
)


def _conformance_case_id(function: Callable[..., object]) -> str:
    return getattr(function, "__name__", repr(function))


@pytest.mark.parametrize("case", _CONFORMANCE_RECENT_CASES, ids=_conformance_case_id)
def test_the_conformance_registrys_recent_cases_judge_fdus_own_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: Callable[..., None]
) -> None:
    """Each registry case that reads Recent, against fdu with Recent unable to reach the
    image projector: its verdict in the fdu lane is about fdu's answer, not the Python
    engine's over fdu's entries."""

    compose = FduInventoryHandle._compose

    def recent_never_composed(
        self: FduInventoryHandle, index: object, queries: Sequence[object], **kwargs: object
    ) -> object:
        assert not any(isinstance(query, RecentQuery) for query in queries), (
            "the image projector answered a Recent fdu answers itself"
        )
        return compose(self, index, queries, **kwargs)  # pyright: ignore[reportArgumentType]

    monkeypatch.setattr(FduInventoryHandle, "_compose", recent_never_composed)

    def fdu_backend(**kwargs: Any) -> object:
        return create_inventory_backend(InventoryProvider.FDU, **kwargs)

    assert _CONFORMANCE_RECENT_CASES
    case(provider_factory=fdu_backend, tmp_path=tmp_path)


def test_refresh_reaches_a_recent_read_through_fdus_journal(tmp_path: Path) -> None:
    """A file a refresh changes is the newest in the next Recent, answered natively."""

    root = _corpus(tmp_path / "root")

    async def run() -> RecentProjection:
        native = await _open(InventoryProvider.FDU, root)
        try:
            notes = root / "data" / "notes"
            notes.write_bytes(b"newest")
            os.utime(notes, ns=(_AS_OF - 1, _AS_OF - 1))
            await native.refresh(
                RefreshRequest(
                    observations=(RefreshObservation("data/notes", ObservationKind.MODIFIED),)
                )
            )
            projection = (
                await native.read(
                    ReadRequest(queries=(RecentQuery("r", max_rows=1, as_of_ns=_AS_OF),))
                )
            ).projections[0]
            assert isinstance(projection, RecentProjection)
            return projection
        finally:
            await native.close()

    assert [record.path for record in asyncio.run(run()).entries] == ["data/notes"]


# ── Filtered trees ───────────────────────────────────────────────────────────────────────


def _tree(query_id: str, **fields: Any) -> FilteredTreeQuery:
    return FilteredTreeQuery(query_id=query_id, **fields)


# Filtered trees whose filter drops every symlink, which fdu's tree report answers: every
# filter field that drops links, alone and together, under the root and under folders
# whose names need escaping or are glob syntax, a folder that is not there and one that
# is a file, a depth of one and of many, an ignored folder pruned, and the work bound on
# both sides of the root's entry count.
_FILTERED_NATIVE_CASES: Final = (
    _tree("extension", max_depth=3, filter=InventoryFilter(extensions=(".py",))),
    _tree(
        "compound",
        max_depth=6,
        filter=InventoryFilter(extensions=(".tar.gz", ".min.js", ".zip", ".gz")),
    ),
    _tree("filenames", max_depth=6, filter=InventoryFilter(filenames=("makefile", "notes"))),
    _tree("hour", max_depth=6, filter=_window(recency_seconds=_HOUR)),
    _tree("week", max_depth=6, filter=_window(recency_seconds=7 * _DAY, include_ignored=False)),
    _tree(
        "band-and-extension",
        max_depth=6,
        filter=_window(
            band_within_seconds=7 * _DAY, older_than_seconds=_DAY, extensions=(".txt", ".py")
        ),
    ),
    _tree("size", max_depth=6, filter=InventoryFilter(minimum_size=400)),
    _tree(
        "hide-ignored",
        max_depth=6,
        filter=InventoryFilter(
            extensions=(".log", ".txt"), filenames=("out.o",), include_ignored=False
        ),
    ),
    _tree(
        "ignored-shown",
        max_depth=6,
        filter=InventoryFilter(extensions=(".log",), filenames=("out.o", "deep.o")),
    ),
    _tree("depth-one", max_depth=1, filter=InventoryFilter(extensions=(".py", ".txt"))),
    _tree("under-src", path="src", max_depth=2, filter=InventoryFilter(extensions=(".py",))),
    _tree(
        "under-escape",
        path="d%25r",
        max_depth=3,
        filter=InventoryFilter(extensions=(".py", ".txt")),
    ),
    _tree("under-unicode", path="café", max_depth=2, filter=InventoryFilter(extensions=(".py",))),
    _tree("under-glob-syntax", path="data", max_depth=1, filter=InventoryFilter(minimum_size=1)),
    _tree(
        "under-ignored",
        path="build",
        max_depth=3,
        filter=InventoryFilter(extensions=(".log",), filenames=("deep.o",)),
    ),
    _tree(
        "under-nothing", path="no/such", max_depth=2, filter=InventoryFilter(extensions=(".py",))
    ),
    _tree(
        "under-a-file", path="keep.log", max_depth=2, filter=InventoryFilter(extensions=(".log",))
    ),
    _tree("work-limit", max_depth=2, max_work=20, filter=InventoryFilter(extensions=(".py",))),
    _tree("work-enough", max_depth=2, max_work=1_000, filter=InventoryFilter(extensions=(".py",))),
)


def test_a_filtered_tree_that_drops_symlinks_is_fdus_own_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every field of every row, `ext` and the folders' totals and newest mtimes
    included, and the matching totals, `matching_leaves` among them, are the Python
    provider's, at window edges a nanosecond apart, with no image built."""

    root = _corpus(tmp_path / "root")

    async def run() -> tuple[list[ProjectionResult], list[ProjectionResult], dict[str, int]]:
        python = await _open(InventoryProvider.PYTHON, root)
        native = await _open(InventoryProvider.FDU, root)
        try:
            assert isinstance(native, FduInventoryHandle)
            _projector_cannot_answer(native, monkeypatch)
            expected = await _answers(python, _FILTERED_NATIVE_CASES)
            answered = await _answers(native, _FILTERED_NATIVE_CASES)
            return expected, answered, native.compositions()
        finally:
            await python.close()
            await native.close()

    expected, answered, counts = asyncio.run(run())
    assert answered == expected
    assert _composition(counts) == {}
    limited = sum(isinstance(projection, QueryLimitProjection) for projection in expected)
    assert counts["native_filtered_tree"] == len(_FILTERED_NATIVE_CASES) - limited
    trees = [
        projection for projection in expected if isinstance(projection, FilteredTreeProjection)
    ]
    rows = [row for tree in trees for row in tree.entries]
    # The cases reach what the comparison must cover.
    assert limited == 1
    assert {row.ext for row in rows if row.type is EntryType.FILE} >= {".py", ".tar.gz", ".min.js"}
    assert any(row.gitignored for row in rows)
    assert any(not tree.entries for tree in trees)
    hour = next(
        tree
        for tree, query in zip(expected, _FILTERED_NATIVE_CASES, strict=True)
        if query.query_id == "hour"
    )
    assert isinstance(hour, FilteredTreeProjection)
    edges = {row.name for row in hour.entries if row.path.startswith("edges/")}
    assert edges == {"hour-in.txt", "hour-edge.txt"}


def test_a_native_filtered_tree_pages_as_the_python_provider_does(tmp_path: Path) -> None:
    """A tree larger than its page answers its first rows and a continuation, and the
    pages after it, at the first page's version, assemble the same rows and totals."""

    root = _corpus(tmp_path / "root")
    query = _tree("t", max_depth=6, max_rows=7, filter=InventoryFilter(extensions=(".py", ".txt")))

    async def pages(
        provider: InventoryProvider,
    ) -> tuple[list[FilteredTreeProjection], dict[str, int]]:
        handle = await _open(provider, root)
        try:
            first = await handle.read(ReadRequest(queries=(query,)))
            assembled: list[FilteredTreeProjection] = []
            page = first.projections[0]
            while True:
                assert isinstance(page, FilteredTreeProjection)
                assembled.append(page)
                if page.next_page is None:
                    break
                page = (
                    await handle.read(
                        ReadRequest(
                            queries=(replace(query, after=page.next_page),),
                            at_version=first.version,
                        )
                    )
                ).projections[0]
            counts = handle.compositions() if isinstance(handle, FduInventoryHandle) else {}
            return assembled, counts
        finally:
            await handle.close()

    expected, _counts = asyncio.run(pages(InventoryProvider.PYTHON))
    answered, counts = asyncio.run(pages(InventoryProvider.FDU))
    assert len(expected) > 2

    def unpaged(assembled: list[FilteredTreeProjection]) -> tuple[object, ...]:
        return (
            tuple(row for page in assembled for row in page.entries),
            {
                (page.matching_leaves, page.matching_files, page.matching_bytes)
                for page in assembled
            },
        )

    assert unpaged(answered) == unpaged(expected)
    assert [len(page.entries) for page in answered] == [len(page.entries) for page in expected]
    assert (counts["native_filtered_tree"], _composition(counts)) == (1, {})


def _filter_space() -> Iterator[InventoryFilter]:
    """Every combination of the filter's fields, each set or not: the extension and
    filename rules, the recency window, the age band, the size floor, ignored files
    hidden, and a type group."""

    for extensions, filenames, recency, band, size, hide, group in itertools.product(
        ((), (".py", ".txt")),
        ((), ("notes",)),
        (None, 7 * _DAY),
        (False, True),
        (None, 100),
        (False, True),
        (None, "code"),
    ):
        yield InventoryFilter(
            extensions=extensions,
            filenames=filenames,
            recency_seconds=recency,
            band_within_seconds=7 * _DAY if band else None,
            older_than_seconds=_DAY if band else None,
            minimum_size=size,
            include_ignored=not hide,
            type_group=group,
            as_of_ns=_AS_OF if recency is not None or band else None,
        )


def test_no_filter_that_keeps_a_symlink_reaches_fdus_tree(tmp_path: Path) -> None:
    """Over the filter space: fdu's tree view lists no symlink, so a filter that keeps
    one must never be answered from it. The dispatch reads `rejects_symlinks`, the rule
    the Python provider's filter reads, so the two cannot disagree; this holds the
    outcome, every filter's tree equal to the Python provider's, natively exactly where
    the filter drops every link and has no type group, and composed wherever the Python
    provider kept a link."""

    root = _corpus(tmp_path / "root")
    filters = list(_filter_space())
    queries = [
        _tree(f"f{position}", max_depth=6, filter=selection)
        for position, selection in enumerate(filters)
    ]

    async def run() -> tuple[list[ProjectionResult], list[ProjectionResult], list[bool]]:
        python = await _open(InventoryProvider.PYTHON, root)
        native = await _open(InventoryProvider.FDU, root)
        try:
            assert isinstance(native, FduInventoryHandle)
            expected = await _answers(python, queries)
            answered: list[ProjectionResult] = []
            went_native: list[bool] = []
            for query in queries:
                before = native.compositions().get("native_filtered_tree", 0)
                answered.append((await native.read(ReadRequest(queries=(query,)))).projections[0])
                went_native.append(native.compositions().get("native_filtered_tree", 0) > before)
            return expected, answered, went_native
        finally:
            await python.close()
            await native.close()

    expected, answered, went_native = asyncio.run(run())
    assert answered == expected
    for selection, projection, native in zip(filters, expected, went_native, strict=True):
        assert native == (selection.rejects_symlinks and selection.type_group is None), selection
        assert isinstance(projection, FilteredTreeProjection)
        if any(row.type is EntryType.SYMLINK for row in projection.entries):
            assert not native, selection
    # The space reaches both outcomes, and filters that keep a link.
    assert any(went_native) and not all(went_native)
    assert any(
        any(row.type is EntryType.SYMLINK for row in projection.entries)
        for projection in expected
        if isinstance(projection, FilteredTreeProjection)
    )
