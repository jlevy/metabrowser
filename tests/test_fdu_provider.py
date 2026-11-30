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
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Final, Literal, cast

import pytest

from tests.fdu_lane import require_fdu

require_fdu()

import fdu as fdu_package
from fdu import opened as fdu

from metabrowser.events_route import api_capabilities
from metabrowser.file_type_registry import (
    FileTypeFamily,
    FileTypeGroup,
    FileTypeKind,
    load_file_type_registry_document,
    load_file_type_registry_from_text,
)
from metabrowser.inventory_engine.contract import (
    CatalogQuery,
    DiagnosticsQuery,
    DirectoryProjection,
    DirectoryQuery,
    EntryProjection,
    EntryQuery,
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
    ReadQuery,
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
from metabrowser.inventory_engine.runtime import default_inventory_config
from metabrowser.inventory_engine.seams import ProviderSeams
from metabrowser.inventory_engine.selection import INVENTORY_PROVIDER_ENV, InventoryProvider
from tests import test_inventory_provider_contract as contract_cases
from tests.inventory_harness import inventory_harness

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
    assert observed["watch"] == ["native", "failed", "watch-failed"]
    assert observed["compositions"].get("observer_fallback") == 1
    assert not any(code == "observation_gap" for code, _path in report["off"]["issues"])


def test_a_root_fdu_cannot_observe_turns_the_event_stream_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """fdu has no polling observer (F20), so a root asked to be polled is served
    unobserved, and `/api/capabilities` reports its watcher failed and the event stream
    `off` with `inventory-watch-failed`, never `polling`, because nothing polls.
    `cli-api-provider-fdu.tryscript.md` shows the same answer with the reason elided, as
    every transcript elides it."""

    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    monkeypatch.setenv(INVENTORY_PROVIDER_ENV, InventoryProvider.FDU.value)

    async def run() -> dict[str, Any]:
        config = replace(default_inventory_config(), watch_mode="poll")
        async with inventory_harness(tmp_path, config=config) as harness:
            response = await api_capabilities(cast("Any", SimpleNamespace(app=harness.app)))
        return json.loads(bytes(response.body))

    body = asyncio.run(run())
    (backend,) = body["backends"]
    assert (backend["mode"], backend["state"], backend["reason"]) == (
        "none",
        "failed",
        "polling-unavailable",
    )
    assert body["index"]["provider"] == InventoryProvider.FDU.value
    assert body["events"] == {"stream": "off", "reason": "inventory-watch-failed"}


# ── Issues fdu retains ───────────────────────────────────────────────────────────────────


def _settled_native(root: Path) -> tuple[fdu.OpenedState, fdu.ReadDiagnostics]:
    index = fdu.OpenedIndex.open(root, fdu.OpenedOptions())
    try:
        _settle(index)
        response = index.read(fdu.Diagnostics())
    finally:
        index.close()
    (found,) = response.results
    assert isinstance(found, fdu.DiagnosticsResult)
    return response.state, found.value


def test_reconciled_observation_gaps_are_history_not_issues(tmp_path: Path) -> None:
    """fdu retains an `observation_gap` at every directory it could not watch in time for
    the root's life, after it has read the directory and after the directory is gone.
    Once fdu is watching and fresh with complete coverage those gaps are reconciled, so
    they are not reported; until then they are, and every other issue stands with the
    count fdu omitted beside it."""

    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    state, diagnostics = _settled_native(tmp_path)
    handle = FduInventoryHandle(root=tmp_path, config=_CONFIG, seams=ProviderSeams())
    gap = fdu.Issue(
        kind=fdu.IssueKind.OBSERVATION_GAP,
        path=Path("gone"),
        message="filesystem observation lost precision at gone: WatchSetupRace",
        os_error=None,
    )
    rooted = replace(gap, path=None, message="filesystem observation failed")
    odd = fdu.Issue(
        kind=fdu.IssueKind.INVALID_METADATA, path=Path("a.txt"), message="odd", os_error=None
    )
    freshness = type(state.freshness)
    watching = replace(
        state,
        phase=fdu.LifecyclePhase.WATCHING,
        freshness=freshness.FRESH,
        issues=fdu.IssueSummary(retained=3, omitted=5),
    )
    reconciling = replace(watching, freshness=freshness.RECONCILING)

    def reported(native: fdu.OpenedState, *issues: fdu.Issue) -> list[tuple[str, str | None]]:
        held = replace(diagnostics, issues=issues)
        return [(issue.code.value, issue.path) for issue in handle._state(native, held).issues]

    assert reported(watching, gap) == []
    assert reported(watching, gap, rooted, odd) == [
        ("observation_gap", None),
        ("invalid_metadata", "a.txt"),
    ]
    omitted = handle._state(watching, replace(diagnostics, issues=(gap, odd))).issues
    assert omitted[-1].detail.endswith("(+5 further issues omitted by fdu)")
    assert reported(reconciling, gap) == [("observation_gap", "gone")]


def test_a_directory_made_and_removed_while_observed_leaves_no_issue(tmp_path: Path) -> None:
    """End to end: directories created while fdu observes the root leave it gaps it keeps
    for the root's life, and once fdu has read them, and after they are removed, the
    state the provider reports has no issue."""

    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    made = (tmp_path / "single", tmp_path / "nested" / "deeper")

    async def run() -> tuple[IndexState, int]:
        handle = await create_inventory_backend(InventoryProvider.FDU).open(
            tmp_path, InventoryConfig(watch_mode="auto")
        )
        assert isinstance(handle, FduInventoryHandle)
        try:
            await _until(handle, lambda result: result.state.phase is LifecyclePhase.WATCHING)
            for folder in made:
                folder.mkdir(parents=True)
                (folder / "f.txt").write_text("f", encoding="utf-8")
            await _until(handle, _deepest_present)
            shutil.rmtree(tmp_path / "single")
            shutil.rmtree(tmp_path / "nested")
            result = await _until(
                handle,
                lambda result: (
                    not _deepest_present(result) and result.state.freshness is Freshness.FRESH
                ),
            )
            index = handle._require_index()
            (native,) = (await asyncio.to_thread(index.read, fdu.Diagnostics())).results
            assert isinstance(native, fdu.DiagnosticsResult)
            gaps = sum(
                issue.kind is fdu.IssueKind.OBSERVATION_GAP and issue.path is not None
                for issue in native.value.issues
            )
            return result.state, gaps
        finally:
            await handle.close()

    state, retained = asyncio.run(run())
    if not retained:
        pytest.skip("fdu watched every new directory in time, so it kept no gap to clear")
    assert (state.phase, state.issues) == (LifecyclePhase.WATCHING, ())


_DEEPEST: Final = "nested/deeper/f.txt"


def _deepest_present(result: ReadResult) -> bool:
    (projection,) = result.projections
    return isinstance(projection, EntryProjection) and projection.entry is not None


async def _until(handle: InventoryHandle, done: Callable[[ReadResult], bool]) -> ReadResult:
    """Read the deepest file the test makes until *done*, or fail."""

    query = EntryQuery(query_id="e", path=_DEEPEST)
    for _attempt in range(400):
        result = await handle.read(ReadRequest(queries=(query,)))
        if done(result):
            return result
        await asyncio.sleep(0.025)
    raise AssertionError("fdu did not reach the state in time")


# ── `.gitignore`, which fdu bounds and the Python provider does not ──────────────────────


def _repository_with_a_long_ignore_line(root: Path) -> None:
    (root / ".git").mkdir(parents=True)
    (root / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (root / "sub").mkdir()
    (root / "sub" / "keep.txt").write_text("k", encoding="utf-8")
    (root / "sub" / "other.txt").write_text("o", encoding="utf-8")
    # One line past fdu's default 16 KiB line limit.
    (root / "sub" / ".gitignore").write_text("# " + "x" * 20_000 + "\nkeep.txt\n", encoding="utf-8")


def test_fdu_applies_a_gitignore_past_its_own_default_limits(tmp_path: Path) -> None:
    """fdu refuses, by default, a `.gitignore` with a line over 16 KiB or past 4 MiB of
    rules in all; the Python provider applies every one whole. The adapter lifts both
    bounds, so a root's ignored files are the same whichever provider serves it."""

    _repository_with_a_long_ignore_line(tmp_path)

    async def ignored(provider: InventoryProvider) -> dict[str, bool | None]:
        handle = await _open(provider, tmp_path)
        try:
            paths = ("sub/keep.txt", "sub/other.txt")
            result = await handle.read(
                ReadRequest(queries=tuple(EntryQuery(query_id=path, path=path) for path in paths))
            )
            assert not result.state.issues
            answers: dict[str, bool | None] = {}
            for path, projection in zip(paths, result.projections, strict=True):
                assert isinstance(projection, EntryProjection)
                answers[path] = None if projection.entry is None else projection.entry.gitignored
            return answers
        finally:
            await handle.close()

    python = asyncio.run(ignored(InventoryProvider.PYTHON))
    assert python == {"sub/keep.txt": True, "sub/other.txt": False}
    assert asyncio.run(ignored(InventoryProvider.FDU)) == python


def test_a_gitignore_fdu_refuses_is_an_issue(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A `.gitignore` fdu still refuses is never dropped silently: the state names it."""

    _repository_with_a_long_ignore_line(tmp_path)
    monkeypatch.setattr(fdu_inventory, "CONTROL_LINE_LIMIT", 1024)

    async def run() -> IndexState:
        handle = await _open(InventoryProvider.FDU, tmp_path)
        try:
            return (await handle.read(ReadRequest())).state
        finally:
            await handle.close()

    (issue,) = asyncio.run(run()).issues
    assert (issue.code.value, issue.path) == ("invalid_metadata", "sub/.gitignore")
    assert "line limit" in issue.detail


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


def test_reads_that_keep_retrying_hold_no_worker_and_leave_plain_reads_free(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A composed or catalog read can spend the whole retry budget while fdu's version
    moves. It waits between attempts on the event loop, holding no worker, and each takes
    a pool of its own kind, so a plain read is answered at once however many retry; and
    `close()` ends one still retrying instead of waiting out its budget."""

    root = _tree(tmp_path, 10)

    def always_moved(*_args: object, **_kwargs: object) -> object:
        raise fdu_inventory._VersionMovedError()

    async def run() -> None:
        handle = await _open(InventoryProvider.FDU, root)
        assert isinstance(handle, FduInventoryHandle)
        monkeypatch.setattr(handle, "_compose", always_moved)
        monkeypatch.setattr(handle, "_catalog_read", always_moved)
        busy = fdu_inventory.READ_WORKERS + fdu_inventory.CHAIN_WORKERS
        retrying = [
            asyncio.create_task(handle.read(ReadRequest(queries=(query,))))
            for n in range(busy + fdu_inventory.COMPOSE_WORKERS)
            for query in (RollupQuery(query_id=f"r{n}"), CatalogQuery(query_id=f"c{n}", max_rows=5))
        ]
        await asyncio.sleep(0.2)
        assert handle.compositions()["read_retries"] > len(retrying)
        started = time.monotonic()
        listing = await handle.read(ReadRequest(queries=(DirectoryQuery(query_id="d"),)))
        assert time.monotonic() - started < 0.5
        assert isinstance(listing.projections[0], DirectoryProjection)
        started = time.monotonic()
        await handle.close()
        assert time.monotonic() - started < fdu_inventory.RETRY_BUDGET_S / 2
        outcomes = await asyncio.gather(*retrying, return_exceptions=True)
        assert all(isinstance(outcome, InventoryClosedError) for outcome in outcomes)

    asyncio.run(run())


def test_the_retry_deadline_counts_the_wait_for_a_worker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One deadline per read, from when it was asked: a read queued behind others has
    spent its wait, so many reads retrying on a moving version all answer
    `VersionUnavailableError` soon after the budget, rather than one budget after
    another as each finally gets a worker."""

    root = _tree(tmp_path, 10)
    budget, attempt_s = 1.0, 0.1
    monkeypatch.setattr(fdu_inventory, "RETRY_BUDGET_S", budget)

    def slow_and_moved(*_args: object, **_kwargs: object) -> object:
        time.sleep(attempt_s)
        raise fdu_inventory._VersionMovedError()

    async def timed(handle: InventoryHandle, query_id: str) -> tuple[float, BaseException | None]:
        started = time.monotonic()
        try:
            await handle.read(ReadRequest(queries=(RollupQuery(query_id=query_id),)))
        except VersionUnavailableError as error:
            return time.monotonic() - started, error
        return time.monotonic() - started, None

    async def run() -> list[tuple[float, BaseException | None]]:
        handle = await _open(InventoryProvider.FDU, root)
        assert isinstance(handle, FduInventoryHandle)
        monkeypatch.setattr(handle, "_compose", slow_and_moved)
        try:
            reads = 4 * fdu_inventory.COMPOSE_WORKERS
            return await asyncio.gather(*(timed(handle, f"r{n}") for n in range(reads)))
        finally:
            await handle.close()

    outcomes = asyncio.run(run())
    assert all(isinstance(error, VersionUnavailableError) for _elapsed, error in outcomes)
    # Past the budget, each read ends with the attempt it was in or waiting for: with one
    # budget each from its worker instead, the last would end near four budgets in.
    assert max(elapsed for elapsed, _error in outcomes) < budget + 6 * attempt_s


def test_close_ends_an_image_build_at_its_next_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`close()` waits for no whole image: a build checks before every native read, each
    about a page of rows, whether the handle is closing, so close takes at most one,
    and the read is closed."""

    root = _tree(tmp_path, 3 * NATIVE_MAX_PAGE_ROWS)
    page_s = 0.4
    translate = fdu_inventory._translate

    def slow_pages(function: Callable[..., object], /, *args: object, **kwargs: object):
        if any(isinstance(argument, fdu.Tree) for argument in args):
            time.sleep(page_s)
        return translate(function, *args, **kwargs)

    async def run() -> tuple[float, BaseException | None]:
        handle = await _open(InventoryProvider.FDU, root)
        monkeypatch.setattr(fdu_inventory, "_translate", slow_pages)
        building = asyncio.create_task(
            handle.read(ReadRequest(queries=(RollupQuery(query_id="r"),)))
        )
        await asyncio.sleep(page_s / 4)
        started = time.monotonic()
        await handle.close()
        closed_in = time.monotonic() - started
        outcome = (await asyncio.gather(building, return_exceptions=True))[0]
        return closed_in, outcome if isinstance(outcome, BaseException) else None

    closed_in, outcome = asyncio.run(run())
    assert isinstance(outcome, InventoryClosedError)
    assert closed_in < 2 * page_s


@pytest.mark.parametrize(
    "queries",
    [
        (),
        (DiagnosticsQuery(query_id="d"),),
        (EntryQuery(query_id="e", path="d0/f0.txt"), DiagnosticsQuery(query_id="d")),
        (DirectoryQuery(query_id="t", max_depth=1), DiagnosticsQuery(query_id="d")),
        (CatalogQuery(query_id="c", max_rows=100),),
    ],
    ids=[
        "checkpoint",
        "diagnostics",
        "entry-and-diagnostics",
        "listing-and-diagnostics",
        "catalog",
    ],
)
def test_one_native_call_answers_a_read_that_fits_in_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, queries: tuple[ReadQuery, ...]
) -> None:
    """While fdu discovers or the files change, its version moves between any two native
    calls, and a follow-up pinned to the first fails the read; so a read whose answers
    fit one call makes exactly one: the state's issues and the root's rollup ride in it,
    and a catalog whose page ends it counts its own rows."""

    root = _tree(tmp_path, 30)
    calls: list[str] = []
    translate = fdu_inventory._translate

    def counted(function: Callable[..., object], /, *args: object, **kwargs: object):
        calls.append(getattr(function, "__name__", repr(function)))
        return translate(function, *args, **kwargs)

    async def run() -> ReadResult:
        handle = await _open(InventoryProvider.FDU, root)
        try:
            monkeypatch.setattr(fdu_inventory, "_translate", counted)
            return await handle.read(ReadRequest(queries=queries))
        finally:
            monkeypatch.setattr(fdu_inventory, "_translate", translate)
            await handle.close()

    result = asyncio.run(run())
    assert calls == ["read"]
    assert len(result.projections) == len(queries)


def _smallest_answering_max_work(
    provider: InventoryProvider, root: Path, query: CatalogQuery
) -> int:
    async def answers(handle: InventoryHandle, max_work: int) -> bool:
        result = await handle.read(ReadRequest(queries=(replace(query, max_work=max_work),)))
        (projection,) = result.projections
        if isinstance(projection, QueryLimitProjection):
            return False
        assert result.work.rows_visited <= max_work
        return True

    async def run() -> int:
        handle = await _open(provider, root)
        try:
            low, high = 1, 100_000
            while low < high:
                middle = (low + high) // 2
                if await answers(handle, middle):
                    high = middle
                else:
                    low = middle + 1
            return low
        finally:
            await handle.close()

    return asyncio.run(run())


@pytest.mark.parametrize(
    "query",
    [
        CatalogQuery(query_id="c", max_rows=10, terminal_extensions=(".zzz",)),
        CatalogQuery(query_id="c", max_rows=10),
    ],
    ids=["page-ends-the-catalog", "page-needs-a-count"],
)
def test_a_catalog_is_charged_as_one_pass(tmp_path: Path, query: CatalogQuery) -> None:
    """A catalog's page and its count visit the same entries from the start, so it is
    charged, and bounded, as one pass: the smallest `max_work` that answers it is at most
    one more than the entries, as for the Python provider, never their sum."""

    root = _tree(tmp_path, 300)
    (root / "one.zzz").write_text("z", encoding="utf-8")
    entries = sum(1 for _path in root.rglob("*")) + 1
    native = _smallest_answering_max_work(InventoryProvider.FDU, root, query)
    python = _smallest_answering_max_work(InventoryProvider.PYTHON, root, query)
    assert native <= entries
    assert python <= entries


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
