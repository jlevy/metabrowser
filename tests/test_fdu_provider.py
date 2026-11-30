"""The experimental fdu provider's own rules: what the conformance registry leaves to it.

The conformance registry (``tests/test_inventory_provider_contract.py``) and the product
suites run against fdu in the fdu lane (``make test-fdu``); these cover what is fdu's
alone. The registry it reads is a classification profile written from Metabrowser's
own, which must open, classify the File Rollup corpus as Metabrowser does, and account
for every registry field. The bounds the adapter restates from fdu's source are probed
against the installed wheel, the pin against the extra, and the adapter's own
mechanisms by their invariants: a directory it cannot read, panics and poisoned roots,
composed reads bounded and kept off the native workers, and a file-less directory's
``empty`` decided as the Python provider decides it.

The module skips where fdu is not installed (``tests/fdu_lane.py``).
"""

from __future__ import annotations

import asyncio
import dataclasses
import importlib.metadata
import json
import os
import re
import shutil
import subprocess
import sys
import time
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any, Final, Literal

import pytest

from tests.fdu_lane import require_fdu

require_fdu()

import fdu as fdu_package
from fdu import opened as fdu

from metabrowser.file_type_registry import (
    FileTypeFamily,
    FileTypeGroup,
    FileTypeKind,
    load_file_type_registry_document,
    load_file_type_registry_from_text,
)
from metabrowser.inventory_engine.contract import (
    DirectoryProjection,
    DirectoryQuery,
    EntryType,
    FilteredTreeProjection,
    FilteredTreeQuery,
    Freshness,
    IndexState,
    InventoryClosedError,
    InventoryConfig,
    InventoryContractError,
    InventoryEntry,
    InventoryHandle,
    LifecyclePhase,
    ProviderDiagnostics,
    ProviderFailureError,
    QueryLimitProjection,
    ReadRequest,
    ReadResult,
    RollupProjection,
    RollupQuery,
    VersionUnavailableError,
    WatchMode,
    WatchState,
)
from metabrowser.inventory_engine.factory import create_inventory_backend
from metabrowser.inventory_engine.providers import fdu_inventory
from metabrowser.inventory_engine.providers.fdu_inventory import (
    FDU_VERSION,
    NATIVE_MAX_CONTINUATIONS,
    NATIVE_MAX_PAGE_ROWS,
    NATIVE_MAX_PAGE_WORK,
    NATIVE_MAX_PRIORITY_PATHS,
    NATIVE_MAX_PROJECTIONS,
    NATIVE_MAX_REFRESH_PATHS,
    NATIVE_MIN_JOURNAL_BYTES,
    PROFILE_FIELDS,
    FduInventoryBackend,
    FduInventoryHandle,
    classification_profile,
)
from metabrowser.inventory_engine.selection import InventoryProvider
from tests import test_inventory_provider_contract as contract_cases

REPO: Final = Path(__file__).resolve().parents[1]
CORPUS: Final = REPO / "src/metabrowser/data/file-rollup-format/file-rollup-conformance.json"
_CONFIG: Final = InventoryConfig(watch_mode="off")
_SETTLED: Final = {LifecyclePhase.READY, LifecyclePhase.WATCHING, LifecyclePhase.STOPPED}


def _settle(index: fdu.OpenedIndex) -> fdu.EngineVersion:
    for _attempt in range(2_000):
        response = index.state()
        if response.state.phase is not fdu.LifecyclePhase.DISCOVERING:
            return response.version
        time.sleep(0.005)
    raise AssertionError("fdu did not settle")


async def _open(provider: InventoryProvider, root: Path) -> InventoryHandle:
    handle = await create_inventory_backend(provider).open(root, _CONFIG)
    for _attempt in range(1_000):
        if (await handle.read(ReadRequest())).state.phase in _SETTLED:
            return handle
        await asyncio.sleep(0.005)
    await handle.close()
    raise AssertionError(f"the {provider.value} provider did not settle")


# ── The pin ──────────────────────────────────────────────────────────────────────────────


def test_the_adapter_runs_the_release_the_extra_pins() -> None:
    """Decision D19: one release, named in the extra and the adapter alike, installed."""

    extras = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "optional-dependencies"
    ]
    (requirement,) = extras["fdu"]
    assert re.fullmatch(rf"fdu=={re.escape(FDU_VERSION)}; .+", requirement)
    assert importlib.metadata.version("fdu") == FDU_VERSION


def test_open_refuses_another_fdu_release(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    real_version = importlib.metadata.version

    def version(name: str) -> str:
        return "99.0.0" if name == "fdu" else real_version(name)

    monkeypatch.setattr(importlib.metadata, "version", version)
    with pytest.raises(InventoryContractError, match=r"runs fdu 0\.6\.0, and fdu 99\.0\.0"):
        asyncio.run(FduInventoryBackend().open(tmp_path, _CONFIG))


# ── The bounds the adapter restates ──────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def opened(tmp_path_factory: pytest.TempPathFactory) -> Any:
    root = tmp_path_factory.mktemp("bounds")
    for name in ("one", "two"):
        (root / name).mkdir()
        for leaf in ("a.txt", "b.txt"):
            (root / name / leaf).write_text(leaf, encoding="utf-8")
    index = fdu.OpenedIndex.open(root, fdu.OpenedOptions())
    _settle(index)
    yield index
    index.close()


@pytest.mark.parametrize(
    ("bound", "call"),
    [
        (NATIVE_MAX_PAGE_ROWS, lambda index, n: index.read(fdu.Tree(page=fdu.Page(limit=n)))),
        (
            NATIVE_MAX_PAGE_WORK,
            lambda index, n: index.read(fdu.Tree(page=fdu.Page(limit=1, max_work=n))),
        ),
        (NATIVE_MAX_PROJECTIONS, lambda index, n: index.read(*[fdu.Lookup("")] * n)),
        (NATIVE_MAX_PRIORITY_PATHS, lambda index, n: index.prioritize(["one"] * n)),
        (NATIVE_MAX_REFRESH_PATHS, lambda index, n: index.refresh(["one/a.txt"] * n)),
    ],
    ids=["page-rows", "page-work", "projections", "priority-paths", "refresh-paths"],
)
def test_each_restated_bound_is_the_wheels(
    opened: fdu.OpenedIndex, bound: int, call: Callable[[fdu.OpenedIndex, int], object]
) -> None:
    call(opened, bound)
    with pytest.raises(fdu.OpenedIndexLimitError):
        call(opened, bound + 1)


def test_the_journal_floor_is_the_wheels(tmp_path: Path) -> None:
    fdu.OpenedIndex.open(
        tmp_path, fdu.OpenedOptions(journal_capacity_bytes=NATIVE_MIN_JOURNAL_BYTES)
    ).close()
    with pytest.raises(fdu_package.InvalidArgumentError):
        fdu.OpenedIndex.open(
            tmp_path, fdu.OpenedOptions(journal_capacity_bytes=NATIVE_MIN_JOURNAL_BYTES - 1)
        )


def test_the_continuation_table_is_the_wheels(opened: fdu.OpenedIndex) -> None:
    """fdu keeps the last `NATIVE_MAX_CONTINUATIONS` page positions it issued, so the
    adapter's ledger, which holds as many, never names one fdu has dropped."""

    page = fdu.Page(limit=1, max_work=10)

    def issued() -> fdu.Continuation:
        result = opened.read(fdu.Tree(path="one", page=page)).results[0]
        assert isinstance(result, fdu.TreeResult) and result.value.value is not None
        continuation = result.value.value.next
        assert continuation is not None
        return continuation

    def resumes(continuation: fdu.Continuation) -> bool:
        result = opened.read(fdu.Continue(continuation=continuation, page=page)).results[0]
        return isinstance(result, fdu.TreeResult)

    kept = [issued() for _ in range(NATIVE_MAX_CONTINUATIONS)]
    assert resumes(kept[0])
    over = [issued() for _ in range(NATIVE_MAX_CONTINUATIONS + 1)]
    assert not resumes(over[0])
    assert resumes(over[1])


# ── The classification profile ───────────────────────────────────────────────────────────


def test_every_registry_field_is_written_or_presentation() -> None:
    """A field added to the registry fails here until someone decides whether fdu reads
    it (D9), so it cannot reach fdu's strict parser or silently go missing from it."""

    for label, record in (
        ("group", FileTypeGroup),
        ("family", FileTypeFamily),
        ("kind", FileTypeKind),
    ):
        fields = {field.name for field in dataclasses.fields(record)}
        accounted = PROFILE_FIELDS[label]["written"] | PROFILE_FIELDS[label]["presentation"]
        assert fields == accounted, label
        assert not PROFILE_FIELDS[label]["written"] & PROFILE_FIELDS[label]["presentation"]


def _fingerprint(profile: str, root: Path) -> int:
    index = fdu.OpenedIndex.open(root, fdu.OpenedOptions(type_rules=profile))
    try:
        return index.state().version.semantics.type_rules_fingerprint
    finally:
        index.close()


def test_the_profile_opens_and_names_classification_not_presentation(tmp_path: Path) -> None:
    document = load_file_type_registry_document()
    profile = classification_profile(load_file_type_registry_from_text(document))
    base = _fingerprint(profile, tmp_path)
    recoloured = re.sub(r"(?m)^hue = [0-9.]+$", "hue = 123.4", document, count=1)
    assert recoloured != document
    assert classification_profile(load_file_type_registry_from_text(recoloured)) == profile
    revised = re.sub(
        r"(?m)^registry_revision = (\d+)$",
        lambda match: f"registry_revision = {int(match[1]) + 1}",
        document,
        count=1,
    )
    changed = classification_profile(load_file_type_registry_from_text(revised))
    assert _fingerprint(changed, tmp_path) != base


def test_fdu_classifies_the_file_rollup_corpus_as_metabrowser_does(tmp_path: Path) -> None:
    """Every metadata case of the File Rollup conformance corpus, as fdu reads it under
    the profile, against the corpus's expected classification."""

    cases = json.loads(CORPUS.read_text(encoding="utf-8"))["metadata_cases"]
    assert cases
    for position, case in enumerate(cases):
        folder = tmp_path / f"c{position:04d}"
        folder.mkdir()
        (folder / case["name"]).write_bytes(b"")
    profile = classification_profile(
        load_file_type_registry_from_text(load_file_type_registry_document())
    )
    index = fdu.OpenedIndex.open(tmp_path, fdu.OpenedOptions(type_rules=profile))
    try:
        version = _settle(index)
        rows: dict[str, fdu.Entry] = {}
        page = fdu.Page(limit=NATIVE_MAX_PAGE_ROWS, max_work=NATIVE_MAX_PAGE_WORK)
        projection: fdu.Projection = fdu.Flat(shape=fdu.RowShape.FULL, page=page)
        while True:
            result = index.read(projection, expected=version).results[0]
            assert isinstance(result, fdu.FlatResult)
            rows.update((row.portable_path, row) for row in result.value.rows)
            if result.value.next is None:
                break
            projection = fdu.Continue(continuation=result.value.next, page=page)
    finally:
        index.close()
    keys = (
        "logical_extension",
        "canonical_extension",
        "kind_id",
        "family_id",
        "group_id",
        "content_family",
    )
    disagreements: list[tuple[str, dict[str, object], dict[str, object]]] = []
    for position, case in enumerate(cases):
        classification = rows[f"c{position:04d}/{case['name']}"].classification
        assert classification is not None
        # The corpus spells "no extension" as an empty string, and fdu as `None`.
        got: dict[str, object] = {key: getattr(classification, key) or None for key in keys}
        want: dict[str, object] = {key: case["expected"][key] or None for key in keys}
        if got != want:
            disagreements.append((case["name"], got, want))
    assert disagreements == []


# ── Failures ─────────────────────────────────────────────────────────────────────────────


class _Panic(BaseException):
    """Stands in for `pyo3_runtime.PanicException`, a `BaseException` and no `Exception`."""


def _raises(error: BaseException) -> Callable[[], object]:
    def call() -> object:
        raise error

    return call


@pytest.mark.parametrize(
    ("raised", "expected"),
    [
        (_Panic("native panic"), ProviderFailureError),
        (fdu.OpenedIndexError("the root is poisoned"), ProviderFailureError),
        (fdu.OpenedIndexClosedError("closed"), InventoryClosedError),
        (fdu.VersionUnavailableError("gone"), VersionUnavailableError),
        (fdu.ContinuationUnavailableError("gone"), VersionUnavailableError),
        (fdu.OpenedIndexLimitError("too many"), InventoryContractError),
    ],
    ids=["panic", "poisoned", "closed", "version", "continuation", "limit"],
)
def test_fdu_failures_become_the_contracts(
    raised: BaseException, expected: type[Exception]
) -> None:
    """A panic or a poisoned root is a provider failure the coordinator recovers from
    (D14), with the native error kept as its cause."""

    with pytest.raises(expected) as caught:
        fdu_inventory._translate(_raises(raised))
    assert caught.value.__cause__ is raised


@pytest.mark.parametrize("stop", [KeyboardInterrupt(), SystemExit(1), asyncio.CancelledError()])
def test_cancellation_and_exit_pass_through(stop: BaseException) -> None:
    with pytest.raises(type(stop)):
        fdu_inventory._translate(_raises(stop))


def _unprivileged(command: list[str]) -> list[str]:
    """*command* as a process file permissions bind. As root, which they do not bind, it
    runs under `setpriv` without the two capabilities that bypass them; a CI runner is no
    root, so needs neither."""

    if os.geteuid() != 0:
        return command
    caps = "-dac_override,-dac_read_search"
    return ["setpriv", f"--inh-caps={caps}", f"--bounding-set={caps}", *command]


def test_a_directory_fdu_cannot_read_is_a_reported_hole_and_observation_degrades(
    tmp_path: Path,
) -> None:
    """D1 and D5 together. The unreadable directory is partial coverage with a
    `permission` issue rather than an empty folder, its `empty` is unknown, and
    discovery has still ended. fdu's observer cannot watch below it, so an observed open
    falls back to an unobserved one: `ready`, `stale`, and an `observation_gap`, with a
    refresh still verifying a change."""

    command = _unprivileged(
        [sys.executable, "-m", "tests.fdu_unreadable_scenario", str(tmp_path / "work")]
    )
    try:
        completed = subprocess.run(
            command, cwd=REPO, capture_output=True, text=True, check=False, timeout=45
        )
    except FileNotFoundError:
        pytest.skip("as root, a directory is readable to this test without setpriv")
    assert completed.returncode == 0, completed.stderr[-2000:]
    report = json.loads(completed.stdout.strip().splitlines()[-1])
    assert report["permissions_bind"], "the child could still read the locked directory"
    for mode in ("auto", "off"):
        case = report[mode]
        assert case["phase"] == "ready", mode
        assert case["coverage"] == [False, "inaccessible"], mode
        assert ["permission", "locked"] in case["issues"], mode
        assert case["discovery_ended"], mode
        assert case["locked_empty"] is None, mode
        assert case["listing"] == {"locked": None, "ok": False}, mode
        assert case["below"] == "unknown", mode
        assert case["rollup"] == RollupProjection.__name__, mode
        assert case["refreshed"] == ["ok/new.txt"], mode
    observed = report["auto"]
    assert observed["freshness"] == "stale"
    assert ["observation_gap", None] in observed["issues"]
    assert observed["watch"] == ["none", "failed", "observer_unavailable"]
    assert observed["compositions"].get("observer_fallback") == 1
    assert not any(code == "observation_gap" for code, _path in report["off"]["issues"])


# ── Composed reads ───────────────────────────────────────────────────────────────────────


def _tree(root: Path, files: int) -> Path:
    for position in range(files):
        folder = root / f"d{position % 7}"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"f{position}.txt").write_text("x" * position, encoding="utf-8")
    return root


def test_a_composed_read_past_its_bound_answers_the_limit_without_an_image(
    tmp_path: Path,
) -> None:
    root = _tree(tmp_path, 30)

    async def run() -> None:
        handle = await _open(InventoryProvider.FDU, root)
        try:
            assert isinstance(handle, FduInventoryHandle)
            limited = await handle.read(
                ReadRequest(queries=(RollupQuery(query_id="r", max_work=5),))
            )
            (projection,) = limited.projections
            assert isinstance(projection, QueryLimitProjection)
            assert "images" not in handle.compositions()
            first = await handle.read(ReadRequest(queries=(RollupQuery(query_id="r"),)))
            second = await handle.read(ReadRequest(queries=(RollupQuery(query_id="r"),)))
            assert first.version == second.version
            assert first.projections == second.projections
            counts = handle.compositions()
            # One image at one version, reused while that version is fdu's current one.
            assert (counts["images"], counts["image_reuses"], counts["composed_rollup"]) == (
                1,
                1,
                2,
            )
        finally:
            await handle.close()

    asyncio.run(run())


def test_composed_reads_that_keep_retrying_leave_native_reads_free(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A composed read can spend the whole retry budget while fdu's version moves, so it
    runs on a pool of its own; and `close()` ends one still retrying instead of waiting
    out its budget."""

    root = _tree(tmp_path, 10)

    def always_moved(*_args: object, **_kwargs: object) -> object:
        raise fdu_inventory._VersionMovedError()

    async def run() -> None:
        handle = await _open(InventoryProvider.FDU, root)
        assert isinstance(handle, FduInventoryHandle)
        monkeypatch.setattr(handle, "_compose", always_moved)
        composed = [
            asyncio.create_task(handle.read(ReadRequest(queries=(RollupQuery(query_id=f"r{n}"),))))
            for n in range(fdu_inventory.READ_WORKERS + fdu_inventory.COMPOSE_WORKERS)
        ]
        await asyncio.sleep(0.05)
        started = time.monotonic()
        listing = await handle.read(ReadRequest(queries=(DirectoryQuery(query_id="d"),)))
        assert time.monotonic() - started < 1.0
        assert isinstance(listing.projections[0], DirectoryProjection)
        started = time.monotonic()
        await handle.close()
        assert time.monotonic() - started < fdu_inventory.RETRY_BUDGET_S / 2
        outcomes = await asyncio.gather(*composed, return_exceptions=True)
        assert all(isinstance(outcome, InventoryClosedError) for outcome in outcomes)

    asyncio.run(run())


# ── `empty`, which fdu's rollup cannot say ───────────────────────────────────────────────


def test_a_file_less_directory_is_empty_as_the_python_provider_says(tmp_path: Path) -> None:
    """fdu counts files only, so whether a directory without one is empty takes a probe
    of its subtree; the probes of one read are bundled, `NATIVE_MAX_PROJECTIONS` at a
    time. Each directory's totals and `empty` are the Python provider's, in a listing,
    through a page continued past its first, and in a composed tree."""

    root = tmp_path / "root"
    shapes = 20
    for position in range(shapes):
        folder = root / f"dir{position:02d}"
        folder.mkdir(parents=True)
        if position % 4 == 1:
            (folder / "link").symlink_to("../elsewhere")
        elif position % 4 == 2:
            (folder / "inner" / "deeper").mkdir(parents=True)
        elif position % 4 == 3:
            (folder / "inner").mkdir()
            (folder / "inner" / "link").symlink_to("../../elsewhere")
    (root / "files").mkdir()
    (root / "files" / "a.txt").write_text("a", encoding="utf-8")

    def directories(entries: tuple[InventoryEntry, ...]) -> dict[str, tuple[object, ...]]:
        return {
            entry.path: (entry.total_files, entry.empty)
            for entry in entries
            if entry.type is EntryType.DIRECTORY
        }

    async def listing(provider: InventoryProvider) -> tuple[dict[str, tuple[object, ...]], ...]:
        handle = await _open(provider, root)
        try:
            whole = await handle.read(
                ReadRequest(queries=(DirectoryQuery(query_id="d", max_depth=3),))
            )
            (projection,) = whole.projections
            assert isinstance(projection, DirectoryProjection)
            if isinstance(handle, FduInventoryHandle):
                counts = handle.compositions()
                probed, reads = counts["empty_probes"], counts["empty_probe_reads"]
                # The listing's probes were bundled, each subtree here one page.
                assert probed > NATIVE_MAX_PROJECTIONS
                assert reads == -(-probed // NATIVE_MAX_PROJECTIONS)
            paged: list[InventoryEntry] = []
            after: str | None = None
            while True:
                page = (
                    await handle.read(
                        ReadRequest(
                            queries=(
                                DirectoryQuery(query_id="p", max_depth=3, max_rows=7, after=after),
                            ),
                            at_version=whole.version,
                        )
                    )
                ).projections[0]
                assert isinstance(page, DirectoryProjection)
                paged.extend(page.entries)
                if page.next_page is None:
                    break
                after = page.next_page
            composed = (
                await handle.read(
                    ReadRequest(
                        queries=(FilteredTreeQuery(query_id="t", max_depth=3),),
                        at_version=whole.version,
                    )
                )
            ).projections[0]
            assert isinstance(composed, FilteredTreeProjection)
            return (
                directories(projection.entries),
                directories(tuple(paged)),
                directories(composed.entries),
            )
        finally:
            await handle.close()

    python = asyncio.run(listing(InventoryProvider.PYTHON))
    native = asyncio.run(listing(InventoryProvider.FDU))
    assert native == python
    assert {empty for _files, empty in python[0].values()} == {True, False}


# ── Live observation ─────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("watch_mode", ["auto", "native"])
def test_fdu_observes_live_changes_through_its_own_change_stream(
    tmp_path: Path, watch_mode: Literal["auto", "native"]
) -> None:
    """The conformance case of the same name, without its discovery gate below the root,
    which fdu has no seam for (it is an expected difference there): fdu's own observer
    turns each change into its change stream with no refresh hint, and every read
    converges on the filesystem, ending watching, fresh, and running."""

    listed = tmp_path / "listed"
    listed.mkdir()
    (listed / "kept.txt").write_bytes(b"kept")
    made = tmp_path / "made"
    steps: tuple[tuple[str, Callable[[], object], tuple[str, ...]], ...] = (
        (
            "a created file",
            lambda: (listed / "new.txt").write_bytes(b"12345"),
            ("listed/new.txt", "listed", ""),
        ),
        (
            "a modified file",
            lambda: (listed / "new.txt").write_bytes(b"123456789012"),
            ("listed/new.txt", "listed", ""),
        ),
        (
            "a renamed file",
            lambda: (listed / "new.txt").rename(listed / "moved.txt"),
            ("listed/new.txt", "listed/moved.txt", "listed", ""),
        ),
        (
            "a deleted file",
            lambda: (listed / "moved.txt").unlink(),
            ("listed/moved.txt", "listed", ""),
        ),
        (
            "a created directory with files",
            lambda: (
                (made / "inner").mkdir(parents=True),
                (made / "inner" / "x.txt").write_bytes(b"xx"),
                (made / "y.txt").write_bytes(b"yyy"),
            ),
            ("made", "made/inner", "made/inner/x.txt", "made/y.txt", ""),
        ),
        (
            "a removed directory",
            lambda: shutil.rmtree(made),
            ("made", "made/inner", "made/inner/x.txt", "made/y.txt", ""),
        ),
    )

    def converged(*paths: str) -> Callable[[ReadResult], bool]:
        return lambda result: all(
            contract_cases._read_facts(result, path) == contract_cases._disk_facts(tmp_path, path)
            for path in paths
        )

    async def run() -> tuple[IndexState, ProviderDiagnostics]:
        backend = create_inventory_backend(InventoryProvider.FDU)
        handle = await backend.open(tmp_path, InventoryConfig(watch_mode=watch_mode))
        stream = await contract_cases._open_stream(handle)
        try:
            await contract_cases._read_until(
                handle,
                stream,
                ReadRequest(),
                lambda result: result.state.phase is LifecyclePhase.WATCHING,
                waiting_for="the observer",
            )
            for name, change, paths in steps:
                change()
                await contract_cases._read_until(
                    handle,
                    stream,
                    ReadRequest(queries=contract_cases._entry_reads(*paths)),
                    converged(*paths),
                    waiting_for=name,
                )
            return await contract_cases._observer_state(handle)
        finally:
            await stream.aclose()
            await handle.close()

    state, diagnostics = asyncio.run(run())
    assert (state.phase, state.freshness) == (LifecyclePhase.WATCHING, Freshness.FRESH)
    assert (diagnostics.watch_mode, diagnostics.watch_state) == (
        WatchMode.NATIVE,
        WatchState.RUNNING,
    )
