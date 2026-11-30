"""Tests for provider-neutral filesystem observation and watch selection."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import threading
from collections.abc import AsyncIterator, Callable, Sequence
from pathlib import Path

import pytest
from watchfiles import Change

from metabrowser.events import EventEnvelope, FsChange, FsUpsert
from metabrowser.inventory_engine.contract import (
    MAX_COMMAND_PATHS,
    DiagnosticsProjection,
    DiagnosticsQuery,
    DirectoryProjection,
    DirectoryQuery,
    EngineVersion,
    EntryPresence,
    EntryProjection,
    EntryQuery,
    ReadRequest,
    RefreshReceipt,
    RefreshRequest,
    RollupProjection,
    RollupQuery,
)
from metabrowser.settings import INVENTORY_MAX_DEPTH
from metabrowser.watch_backends import (
    _NATIVE_FS_TYPES,
    _POLLING_FS_TYPES,
    WatcherStatus,
    _emit_batch,
    _emit_for_path,
    _observations_for_batch,
    detect_fs_type,
    run_watcher,
    select_watch_mode,
)
from tests.inventory_harness import inventory_harness
from tests.loop_gate import held_until
from tests.mode_denials import make_unreadable

_WATCH_VERSION = EngineVersion(
    session="watch-test",
    sequence=0,
    scope_fingerprint="scope",
    semantic_fingerprint="semantics",
)


def test_native_set_includes_ext4_apfs() -> None:
    assert {"ext4", "apfs", "btrfs", "tmpfs"} <= _NATIVE_FS_TYPES


def test_polling_set_includes_nfs_and_fuse() -> None:
    assert {"nfs", "nfs4", "fuse.gcsfuse"} <= _POLLING_FS_TYPES


def test_select_watch_mode_native_or_explained_fallback(tmp_path: Path) -> None:
    mode, reason = select_watch_mode(tmp_path)
    assert mode in ("native", "polling")
    assert reason


def test_select_watch_mode_polling_for_nfs_synthetic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("WATCHFILES_FORCE_POLLING", raising=False)
    monkeypatch.setattr("metabrowser.watch_backends.detect_fs_type", lambda _path: "nfs")
    assert select_watch_mode(Path("/anywhere")) == ("polling", "fs=nfs")


def test_select_watch_mode_polling_for_unknown_fs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("WATCHFILES_FORCE_POLLING", raising=False)
    monkeypatch.setattr("metabrowser.watch_backends.detect_fs_type", lambda _path: "weirdfs")
    mode, reason = select_watch_mode(Path("/anywhere"))
    assert mode == "polling"
    assert "weirdfs" in reason


def test_select_watch_mode_polling_when_detect_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("WATCHFILES_FORCE_POLLING", raising=False)
    monkeypatch.setattr("metabrowser.watch_backends.detect_fs_type", lambda _path: "")
    assert select_watch_mode(Path("/anywhere")) == (
        "polling",
        "fs-type-unknown",
    )


def test_detect_fs_type_returns_string_on_real_path(tmp_path: Path) -> None:
    assert isinstance(detect_fs_type(tmp_path), str)


def test_backend_batch_is_deduplicated_and_submitted_once(tmp_path: Path) -> None:
    requests: list[RefreshRequest] = []

    async def refresh(request: RefreshRequest) -> RefreshReceipt:
        requests.append(request)
        return RefreshReceipt(version=_WATCH_VERSION, accepted_paths=request.paths)

    asyncio.run(
        _emit_batch(
            refresh,
            tmp_path,
            {
                (Change.added, str(tmp_path / "a.txt")),
                (Change.modified, str(tmp_path / "a.txt")),
                (Change.added, str(tmp_path / "b.txt")),
            },
        )
    )

    assert len(requests) == 1
    assert requests[0].paths == ("a.txt", "b.txt")


def test_backend_batch_uses_the_opened_scope_hidden_allowlist(tmp_path: Path) -> None:
    requests: list[RefreshRequest] = []

    async def refresh(request: RefreshRequest) -> RefreshReceipt:
        requests.append(request)
        return RefreshReceipt(version=_WATCH_VERSION, accepted_paths=request.paths)

    asyncio.run(
        _emit_batch(
            refresh,
            tmp_path,
            {
                (Change.added, str(tmp_path / ".included" / "kept.txt")),
                (Change.added, str(tmp_path / ".excluded" / "dropped.txt")),
            },
            hidden_allowlist=(".included",),
        )
    )

    assert [request.paths for request in requests] == [(".included/kept.txt",)]


def _build_fixture(root: Path) -> Path:
    (root / "runs" / "x").mkdir(parents=True)
    return root / "runs" / "x" / "new.jsonl"


def test_run_watcher_emits_fs_change_on_new_file(tmp_path: Path) -> None:
    new_file = _build_fixture(tmp_path)

    async def run() -> set[str]:
        async with inventory_harness(tmp_path) as harness:
            queue = harness.bus.attach_connection()
            envelopes: list[EventEnvelope] = []
            try:
                new_file.write_text('{"event":"start"}\n')
                deadline = asyncio.get_running_loop().time() + 4.0
                while asyncio.get_running_loop().time() < deadline:
                    try:
                        envelopes.append(await asyncio.wait_for(queue.get(), timeout=0.1))
                    except TimeoutError:
                        continue
                    if any(
                        isinstance(envelope.event, FsChange)
                        and any(
                            isinstance(operation, FsUpsert)
                            and operation.entry.path == "runs/x/new.jsonl"
                            for operation in envelope.event.ops
                        )
                        for envelope in envelopes
                    ):
                        break
            finally:
                harness.bus.detach_connection(queue)
            seen = {
                operation.entry.path
                for envelope in envelopes
                if isinstance(envelope.event, FsChange)
                for operation in envelope.event.ops
                if isinstance(operation, FsUpsert)
            }
            return seen

    assert "runs/x/new.jsonl" in asyncio.run(run())


def test_run_watcher_stops_backend_cooperatively_before_cancellation_returns(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import metabrowser.watch_backends as watch_backends

    async def run() -> tuple[bool, bool]:
        backend_started = asyncio.Event()
        backend_saw_stop = asyncio.Event()
        backend_finalized = asyncio.Event()

        async def blocked_awatch(
            *_args: object,
            stop_event: asyncio.Event | None = None,
            **_kwargs: object,
        ) -> AsyncIterator[set[tuple[Change, str]]]:
            backend_started.set()
            try:
                if stop_event is None:
                    await asyncio.Event().wait()
                else:
                    await stop_event.wait()
                    backend_saw_stop.set()
                    yield set()
            finally:
                backend_finalized.set()

        monkeypatch.setattr(watch_backends, "awatch", blocked_awatch)

        async def refresh(request: RefreshRequest) -> RefreshReceipt:
            return RefreshReceipt(version=_WATCH_VERSION, accepted_paths=request.paths)

        watcher = asyncio.create_task(run_watcher(root=tmp_path, refresh=refresh, mode="native"))
        await asyncio.wait_for(backend_started.wait(), timeout=1.0)
        watcher.cancel()
        with pytest.raises(asyncio.CancelledError):
            await watcher
        return backend_saw_stop.is_set(), backend_finalized.is_set()

    assert asyncio.run(run()) == (True, True)


def test_run_watcher_finishes_cooperative_stop_after_repeated_cancellation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Concurrent shutdown requests cannot strand the Rust-backed consumer."""

    import metabrowser.watch_backends as watch_backends

    async def run() -> tuple[bool, bool]:
        backend_started = asyncio.Event()
        backend_saw_stop = asyncio.Event()
        release_backend = asyncio.Event()
        backend_finalized = asyncio.Event()

        async def blocked_awatch(
            *_args: object,
            stop_event: asyncio.Event | None = None,
            **_kwargs: object,
        ) -> AsyncIterator[set[tuple[Change, str]]]:
            backend_started.set()
            try:
                assert stop_event is not None
                await stop_event.wait()
                backend_saw_stop.set()
                await release_backend.wait()
                yield set()
            finally:
                backend_finalized.set()

        monkeypatch.setattr(watch_backends, "awatch", blocked_awatch)

        async def refresh(request: RefreshRequest) -> RefreshReceipt:
            return RefreshReceipt(version=_WATCH_VERSION, accepted_paths=request.paths)

        watcher = asyncio.create_task(run_watcher(root=tmp_path, refresh=refresh, mode="native"))
        await asyncio.wait_for(backend_started.wait(), timeout=1.0)
        watcher.cancel()
        await asyncio.wait_for(backend_saw_stop.wait(), timeout=1.0)

        # A second owner asks the same task to stop while its first cancellation
        # is already cooperatively joining the backend.
        watcher.cancel()
        await asyncio.sleep(0)
        still_joining = not watcher.done()

        release_backend.set()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(watcher, timeout=1.0)
        return still_joining, backend_finalized.is_set()

    assert asyncio.run(run()) == (True, True)


def test_run_watcher_reports_a_failure_while_stopping_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A consumer failing during a stop is logged by the watcher, not also by asyncio."""

    import metabrowser.watch_backends as watch_backends

    async def run() -> list[dict[str, object]]:
        loop_errors: list[dict[str, object]] = []
        asyncio.get_running_loop().set_exception_handler(
            lambda _loop, context: loop_errors.append(context)
        )
        backend_started = asyncio.Event()

        async def late_batch_awatch(
            *_args: object,
            stop_event: asyncio.Event | None = None,
            **_kwargs: object,
        ) -> AsyncIterator[set[tuple[Change, str]]]:
            assert stop_event is not None
            backend_started.set()
            await stop_event.wait()
            yield {(Change.added, str(tmp_path / "late.txt"))}

        monkeypatch.setattr(watch_backends, "awatch", late_batch_awatch)

        async def refresh(_request: RefreshRequest) -> RefreshReceipt:
            raise RuntimeError("provider failed")

        watcher = asyncio.create_task(run_watcher(root=tmp_path, refresh=refresh, mode="native"))
        await asyncio.wait_for(backend_started.wait(), timeout=1.0)
        watcher.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(watcher, timeout=1.0)
        return loop_errors

    with caplog.at_level(logging.DEBUG):
        loop_errors = asyncio.run(run())
    assert [str(context.get("message")) for context in loop_errors] == []
    failures = [record for record in caplog.records if record.levelno >= logging.WARNING]
    assert [record.getMessage().split(" at ")[0] for record in failures] == [
        "watcher failed while stopping"
    ]
    assert failures[0].exc_info is not None
    assert isinstance(failures[0].exc_info[1], RuntimeError)


def test_stale_delete_event_reconciles_recreated_directory(tmp_path: Path) -> None:
    async def run() -> tuple[set[str], int]:
        artifacts = tmp_path / "dist"
        artifacts.mkdir()
        (artifacts / "old.whl").write_bytes(b"old")
        async with inventory_harness(tmp_path) as harness:
            (artifacts / "old.whl").unlink()
            artifacts.rmdir()
            artifacts.mkdir()
            (artifacts / "new.whl").write_bytes(b"new artifact")
            await _emit_for_path(
                harness.runtime.coordinator.refresh,
                tmp_path,
                str(artifacts),
                Change.deleted,
            )
            read = await harness.runtime.coordinator.read(
                ReadRequest(
                    queries=(
                        DirectoryQuery(
                            query_id="tree",
                            max_depth=INVENTORY_MAX_DEPTH,
                            max_rows=harness.runtime.config.budget.max_files,
                        ),
                        RollupQuery(
                            query_id="rollup",
                            path="dist",
                            max_depth=0,
                            top=0,
                            extension_top=10,
                        ),
                    )
                )
            )
            tree = read.result.projection("tree")
            rollup = read.result.projection("rollup")
            assert isinstance(tree, DirectoryProjection)
            assert isinstance(rollup, RollupProjection)
            assert rollup.payload is not None
            node = rollup.payload["node"]
            assert isinstance(node, dict)
            return {entry.path for entry in tree.entries}, int(node["total_files"])

    indexed_paths, total_files = asyncio.run(run())
    assert "dist/new.whl" in indexed_paths
    assert "dist/old.whl" not in indexed_paths
    assert total_files == 1


def test_stale_add_event_removes_now_absent_file(tmp_path: Path) -> None:
    async def run() -> tuple[bool, int]:
        target = tmp_path / "gone.txt"
        target.write_text("gone")
        async with inventory_harness(tmp_path) as harness:
            target.unlink()
            await _emit_for_path(
                harness.runtime.coordinator.refresh,
                tmp_path,
                str(target),
                Change.added,
            )
            read = await harness.runtime.coordinator.read(
                ReadRequest(
                    queries=(
                        EntryQuery(query_id="entry", path="gone.txt"),
                        RollupQuery(
                            query_id="rollup",
                            path="",
                            max_depth=0,
                            top=0,
                            extension_top=10,
                        ),
                    )
                )
            )
            entry = read.result.projection("entry")
            rollup = read.result.projection("rollup")
            assert isinstance(entry, EntryProjection)
            assert isinstance(rollup, RollupProjection)
            assert rollup.payload is not None
            node = rollup.payload["node"]
            assert isinstance(node, dict)
            return entry.presence is EntryPresence.ABSENT, int(node["total_files"])

    assert asyncio.run(run()) == (True, 0)


def test_watcher_announces_a_failed_watch_instead_of_dying_silently(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import metabrowser.watch_backends as watch_backends

    def exploding_awatch(*_args: object, **_kwargs: object) -> object:
        raise OSError("inotify watch limit reached")

    monkeypatch.setattr(watch_backends, "awatch", exploding_awatch)

    async def run() -> list[WatcherStatus]:
        statuses: list[WatcherStatus] = []
        async with inventory_harness(tmp_path) as harness:
            await run_watcher(
                root=tmp_path,
                refresh=harness.runtime.coordinator.refresh,
                on_status=statuses.append,
                mode="native",
            )
        return statuses

    statuses = asyncio.run(run())
    assert any(status.state == "failed" for status in statuses)


def test_watcher_announces_a_failed_refresh_batch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import metabrowser.watch_backends as watch_backends

    async def yielding_awatch(*_args: object, **_kwargs: object):
        yield {(Change.added, str(tmp_path / "changed.txt"))}

    async def failing_refresh(_request: RefreshRequest) -> RefreshReceipt:
        raise OSError("refresh failed")

    monkeypatch.setattr(watch_backends, "awatch", yielding_awatch)

    async def run() -> list[WatcherStatus]:
        statuses: list[WatcherStatus] = []
        await run_watcher(
            root=tmp_path,
            refresh=failing_refresh,
            on_status=statuses.append,
            mode="native",
        )
        return statuses

    statuses = asyncio.run(run())
    assert statuses[-1].state == "failed"
    assert "refresh failed" in statuses[-1].detail


def test_watcher_announces_a_rejected_observation_batch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import metabrowser.watch_backends as watch_backends

    async def yielding_awatch(*_args: object, **_kwargs: object):
        yield {(Change.added, str(tmp_path / "changed.txt"))}

    async def rejecting_refresh(request: RefreshRequest) -> RefreshReceipt:
        return RefreshReceipt(
            version=_WATCH_VERSION,
            accepted_paths=(),
            rejected_paths=request.paths,
        )

    monkeypatch.setattr(watch_backends, "awatch", yielding_awatch)

    async def run() -> list[WatcherStatus]:
        statuses: list[WatcherStatus] = []
        await run_watcher(
            root=tmp_path,
            refresh=rejecting_refresh,
            on_status=statuses.append,
            mode="native",
        )
        return statuses

    statuses = asyncio.run(run())
    assert statuses[-1].state == "failed"
    assert "rejected 1 watcher observation" in statuses[-1].detail


def test_watcher_stops_after_a_middle_chunk_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import metabrowser.watch_backends as watch_backends

    changes = {
        (Change.added, str(tmp_path / f"changed-{index}.txt"))
        for index in range(MAX_COMMAND_PATHS * 2 + 1)
    }

    async def yielding_awatch(*_args: object, **_kwargs: object):
        yield changes

    requests: list[RefreshRequest] = []

    async def failing_middle_refresh(request: RefreshRequest) -> RefreshReceipt:
        requests.append(request)
        if len(requests) == 2:
            raise OSError("middle chunk failed")
        return RefreshReceipt(version=_WATCH_VERSION, accepted_paths=request.paths)

    monkeypatch.setattr(watch_backends, "awatch", yielding_awatch)

    async def run() -> list[WatcherStatus]:
        statuses: list[WatcherStatus] = []
        await run_watcher(
            root=tmp_path,
            refresh=failing_middle_refresh,
            on_status=statuses.append,
            mode="native",
        )
        return statuses

    statuses = asyncio.run(run())
    assert [len(request.observations) for request in requests] == [
        MAX_COMMAND_PATHS,
        MAX_COMMAND_PATHS,
    ]
    assert statuses[-1].state == "failed"
    assert "middle chunk failed" in statuses[-1].detail


@pytest.mark.parametrize("setting", ["", "FALSE", "disable", "Disabled"])
@pytest.mark.parametrize(("filesystem", "expected"), [("apfs", "native"), ("nfs", "polling")])
def test_polling_opt_out_keeps_filesystem_selection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, setting: str, filesystem: str, expected: str
) -> None:
    monkeypatch.setenv("WATCHFILES_FORCE_POLLING", setting)
    monkeypatch.setattr("metabrowser.watch_backends.detect_fs_type", lambda _: filesystem)
    assert select_watch_mode(tmp_path) == (expected, f"fs={filesystem}")


@pytest.mark.python_provider("the Python watcher's WATCHFILES_FORCE_POLLING opt-in and words")
def test_polling_opt_in_reaches_serving_inventory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("WATCHFILES_FORCE_POLLING", "1")
    monkeypatch.setattr("metabrowser.watch_backends.detect_fs_type", lambda _: "apfs")

    async def run() -> None:
        async with inventory_harness(tmp_path) as harness:
            read = await harness.runtime.coordinator.read(
                ReadRequest(queries=(DiagnosticsQuery(query_id="watch"),))
            )
            diagnostics = read.result.projection("watch")
            assert isinstance(diagnostics, DiagnosticsProjection)
            assert diagnostics.payload.watch_state == "running"
            assert diagnostics.payload.watch_mode == "polling"
            assert diagnostics.payload.watch_reason == "env=WATCHFILES_FORCE_POLLING"

    asyncio.run(run())


async def _watch_until(
    root: Path,
    steps: Sequence[tuple[Callable[[], object], set[str]]],
    *,
    statuses: list[WatcherStatus],
) -> set[str]:
    """Run a native watcher on *root*; once it reports a status, make each step's change
    and wait until the paths it submits include that step's paths, all within a bound;
    return every path it submitted."""

    submitted: set[str] = set()
    reported = asyncio.Event()
    progressed = asyncio.Event()

    def on_status(status: WatcherStatus) -> None:
        statuses.append(status)
        reported.set()

    async def refresh(request: RefreshRequest) -> RefreshReceipt:
        submitted.update(request.paths)
        progressed.set()
        return RefreshReceipt(version=_WATCH_VERSION, accepted_paths=request.paths)

    watcher = asyncio.create_task(
        run_watcher(root=root, refresh=refresh, on_status=on_status, mode="native")
    )
    try:
        async with asyncio.timeout(10.0):
            await reported.wait()
            for change, expected in steps:
                change()
                while not expected <= submitted:
                    progressed.clear()
                    await progressed.wait()
    except TimeoutError:
        pass
    finally:
        watcher.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await watcher
    return submitted


async def _run_to_status(root: Path) -> list[WatcherStatus]:
    """Run a native watcher on *root* until it ends on its own, within a bound, and
    return the statuses it reported."""

    statuses: list[WatcherStatus] = []

    async def refresh(request: RefreshRequest) -> RefreshReceipt:
        return RefreshReceipt(version=_WATCH_VERSION, accepted_paths=request.paths)

    await asyncio.wait_for(
        run_watcher(root=root, refresh=refresh, on_status=statuses.append, mode="native"),
        timeout=10.0,
    )
    return statuses


def test_a_watch_refused_for_an_unreadable_directory_observes_every_readable_one(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One unreadable directory refuses a recursive native watch of the root; the watcher
    plans a watch around it, so a change below every readable directory arrives, in one
    made after the watch began too, and its status names the unreadable directory alone.

    A directory made after the watch began is watched once the backend has seen it made,
    so the case writes in it only after the directory itself is submitted. (A file written
    before that is reached by the directory's own refresh, which rewalks it.)

    A hidden unreadable directory is watched around as well but not named, since nothing
    hidden is in the inventory. The environment's ``WATCHFILES_IGNORE_PERMISSION_DENIED``
    would leave the directories after the first unreadable one unwatched, so it is set
    here and the watcher must not read it.
    """

    monkeypatch.setenv("WATCHFILES_IGNORE_PERMISSION_DENIED", "1")
    readable = tuple(f"d{index:02}" for index in range(12))
    for name in readable:
        (tmp_path / name / "deep").mkdir(parents=True)
    (tmp_path / ".cache" / "secret").mkdir(parents=True)
    (tmp_path / "locked").mkdir()
    make_unreadable(tmp_path / "locked")
    make_unreadable(tmp_path / ".cache" / "secret")
    changed = {*(f"{name}/deep/new.txt" for name in readable), "top.txt"}

    def change() -> None:
        for path in sorted(changed):
            (tmp_path / path).write_text(path)

    steps: tuple[tuple[Callable[[], object], set[str]], ...] = (
        (change, changed),
        (lambda: (tmp_path / "later").mkdir(), {"later"}),
        (lambda: (tmp_path / "later" / "new.txt").write_text("later"), {"later/new.txt"}),
    )
    statuses: list[WatcherStatus] = []
    try:
        submitted = asyncio.run(_watch_until(tmp_path, steps, statuses=statuses))
    finally:
        (tmp_path / "locked").chmod(0o755)
        (tmp_path / ".cache" / "secret").chmod(0o755)
    assert {*changed, "later", "later/new.txt"} <= submitted
    assert [(status.state, status.unobserved) for status in statuses] == [("running", ("locked",))]


def test_a_watch_refused_through_a_link_observes_every_readable_directory(
    tmp_path: Path,
) -> None:
    """A link to a directory outside the root that holds an unreadable one refuses a
    recursive watch of the root, which follows the link, though nothing in the root is
    unreadable. The watcher plans around the link, so a change below every readable
    directory arrives, and its status names nothing unobserved: what a link leads to is
    not in the root, which holds the link as a leaf."""

    root = tmp_path / "root"
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "locked").mkdir(parents=True)
    readable = tuple(f"d{index:02}" for index in range(12))
    for name in readable:
        (root / name / "deep").mkdir(parents=True)
    (root / "link").symlink_to(elsewhere, target_is_directory=True)
    make_unreadable(elsewhere / "locked")
    changed = {*(f"{name}/deep/new.txt" for name in readable), "top.txt"}

    def change() -> None:
        for path in sorted(changed):
            (root / path).write_text(path)

    statuses: list[WatcherStatus] = []
    try:
        submitted = asyncio.run(_watch_until(root, ((change, changed),), statuses=statuses))
    finally:
        (elsewhere / "locked").chmod(0o755)
    assert changed <= submitted
    assert [(status.state, status.unobserved) for status in statuses] == [("running", ())]


def test_a_watch_planned_around_a_link_does_not_list_what_it_leads_to(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The plan's walk follows no link, so a link into a tree with more directories than
    the plan lists, beside an unreadable directory, does not end the watch, and a change
    in each readable directory beside it arrives. (A walk that followed links could leave
    the root altogether: one through a link to ``/`` listed ``/proc`` and ``/sys``.)"""

    import metabrowser.watch_backends as watch_backends

    root = tmp_path / "root"
    elsewhere = tmp_path / "elsewhere"
    for index in range(40):
        (elsewhere / f"e{index:02}" / "deep").mkdir(parents=True)
    readable = ("a", "b", "c")
    for name in readable:
        (root / name).mkdir(parents=True)
    (root / "link").symlink_to(elsewhere, target_is_directory=True)
    (root / "locked").mkdir()
    make_unreadable(root / "locked")
    # The root and every directory in it, and not one more.
    monkeypatch.setattr(watch_backends, "_PLAN_DIRECTORY_LIMIT", 1 + len(readable) + 1)
    changed = {f"{name}/new.txt" for name in readable}

    def change() -> None:
        for path in sorted(changed):
            (root / path).write_text(path)

    statuses: list[WatcherStatus] = []
    try:
        submitted = asyncio.run(_watch_until(root, ((change, changed),), statuses=statuses))
    finally:
        (root / "locked").chmod(0o755)
    assert changed <= submitted
    assert [(status.state, status.unobserved) for status in statuses] == [("running", ("locked",))]


def test_a_root_larger_than_the_plan_lists_ends_the_watch_announced(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The server's start waits for a watch planned around an unreadable directory, so the
    plan lists at most `_PLAN_DIRECTORY_LIMIT` directories: in a larger root the watch
    ends as the refusal alone would end it, failed, with a detail that names the refusal
    and the bound, and a log line without a traceback."""

    import metabrowser.watch_backends as watch_backends

    for index in range(12):
        (tmp_path / f"d{index:02}").mkdir()
    (tmp_path / "locked").mkdir()
    make_unreadable(tmp_path / "locked")
    limit = 6
    monkeypatch.setattr(watch_backends, "_PLAN_DIRECTORY_LIMIT", limit)
    listed: list[str] = []
    listing = watch_backends._child_directories

    def counted(path: str) -> list[tuple[str, watch_backends._ChildKind]]:
        listed.append(path)
        return listing(path)

    monkeypatch.setattr(watch_backends, "_child_directories", counted)
    try:
        with caplog.at_level(logging.WARNING, logger="metabrowser.watch_backends"):
            statuses = asyncio.run(_run_to_status(tmp_path))
    finally:
        (tmp_path / "locked").chmod(0o755)
    assert [(status.state, status.detail.split(":")[0]) for status in statuses] == [
        ("failed", "PermissionError")
    ]
    assert f"more than {limit} directories" in statuses[0].detail
    assert len(listed) <= limit
    stopped = [record for record in caplog.records if "watcher stopped" in record.getMessage()]
    assert [record.exc_info for record in stopped] == [None]


def test_a_stop_while_the_watch_is_planned_joins_the_plan_and_reports_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A stop while the watcher plans around a refused watch tells the planning walk to
    stop and joins it, and reports nothing: the refused watch has already ended, and its
    refusal is not a failure while stopping."""

    import metabrowser.watch_backends as watch_backends

    (tmp_path / "open").mkdir()
    (tmp_path / "locked").mkdir()
    make_unreadable(tmp_path / "locked")
    planning = threading.Event()
    told_to_stop: list[bool] = []

    def held_plan(_root: Path, _hidden_allowlist: object, stopped: threading.Event) -> None:
        planning.set()
        told_to_stop.append(stopped.wait(10.0))

    monkeypatch.setattr(watch_backends, "_plan_around_unreadable", held_plan)

    async def run() -> list[WatcherStatus]:
        statuses: list[WatcherStatus] = []

        async def refresh(request: RefreshRequest) -> RefreshReceipt:
            return RefreshReceipt(version=_WATCH_VERSION, accepted_paths=request.paths)

        watcher = asyncio.create_task(
            run_watcher(root=tmp_path, refresh=refresh, on_status=statuses.append, mode="native")
        )
        assert await held_until(planning, 10.0)
        watcher.cancel()
        with pytest.raises(asyncio.CancelledError):
            await watcher
        return statuses

    try:
        with caplog.at_level(logging.DEBUG, logger="metabrowser.watch_backends"):
            statuses = asyncio.run(run())
    finally:
        (tmp_path / "locked").chmod(0o755)
    assert statuses == []
    assert told_to_stop == [True]
    assert [
        record.getMessage() for record in caplog.records if record.levelno >= logging.WARNING
    ] == []


def test_a_watch_planned_around_unreadable_directories_ends_when_one_more_is_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The planned watch ignores refusals while it installs, so the watcher asks for one
    more watch and ends the watch, announced, when that is refused, as an exhausted
    inotify watch limit refuses it, rather than run on a partial one."""

    import metabrowser.watch_backends as watch_backends

    (tmp_path / "open").mkdir()
    (tmp_path / "locked").mkdir()
    make_unreadable(tmp_path / "locked")
    monkeypatch.setattr(
        watch_backends, "_watch_refusal", lambda _root: OSError("OS file watch limit reached")
    )
    try:
        statuses = asyncio.run(_run_to_status(tmp_path))
    finally:
        (tmp_path / "locked").chmod(0o755)
    assert [(status.state, status.detail) for status in statuses] == [
        ("failed", "OSError: OS file watch limit reached")
    ]


def test_an_unreadable_root_ends_the_watch_announced_and_without_a_traceback(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Nothing below a root this process cannot read can be watched: the watch ends with
    a failed status naming the refusal, and the log says so on one line, since an
    unreadable root is the filesystem's condition rather than a fault in the watcher."""

    root = tmp_path / "root"
    root.mkdir()
    make_unreadable(root)
    try:
        with caplog.at_level(logging.WARNING, logger="metabrowser.watch_backends"):
            statuses = asyncio.run(_run_to_status(root))
    finally:
        root.chmod(0o755)
    assert [(status.state, status.detail.split(":")[0]) for status in statuses] == [
        ("failed", "PermissionError")
    ]
    stopped = [record for record in caplog.records if "watcher stopped" in record.getMessage()]
    assert [record.exc_info for record in stopped] == [None]


def test_a_change_to_a_link_names_the_link_rather_than_its_target(tmp_path: Path) -> None:
    """The watch follows links to directories, so a change below one is named through
    the link and maps to where it is; a change to the link itself names the link. A
    link that loops is named too, where resolving it would fail."""

    (tmp_path / "real").mkdir()
    (tmp_path / "link").symlink_to("real", target_is_directory=True)
    (tmp_path / "loop").symlink_to("loop")

    observations = _observations_for_batch(
        tmp_path,
        {
            (Change.added, str(tmp_path / "link")),
            (Change.added, str(tmp_path / "loop")),
            (Change.added, str(tmp_path / "link" / "inside.txt")),
        },
    )

    assert [observation.path for observation in observations] == [
        "link",
        "loop",
        "real/inside.txt",
    ]


def test_a_failed_watch_names_the_error_inside_the_group_that_carries_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``watchfiles`` raises a backend error from its worker thread inside a task group,
    so the failed status names that error rather than the group around it."""

    import metabrowser.watch_backends as watch_backends

    def grouped_awatch(*_args: object, **_kwargs: object) -> object:
        raise ExceptionGroup("unhandled errors in a TaskGroup", [OSError("permission denied")])

    monkeypatch.setattr(watch_backends, "awatch", grouped_awatch)

    async def run() -> list[WatcherStatus]:
        statuses: list[WatcherStatus] = []

        async def refresh(request: RefreshRequest) -> RefreshReceipt:
            return RefreshReceipt(version=_WATCH_VERSION, accepted_paths=request.paths)

        await run_watcher(root=tmp_path, refresh=refresh, on_status=statuses.append, mode="polling")
        return statuses

    assert [(status.state, status.detail) for status in asyncio.run(run())] == [
        ("failed", "OSError: permission denied")
    ]
