"""Tests for provider-neutral filesystem observation and watch selection."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from watchfiles import Change

from metabrowser import server
from metabrowser.cli.asgi_client import InProcessClient, wait_for_index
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
    Freshness,
    IssueCode,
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
    _refused_directory,
    detect_fs_type,
    run_watcher,
    select_watch_mode,
)
from tests.inventory_harness import inventory_harness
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


@pytest.mark.parametrize("unreadable", ["locked", "a/locked", ""], ids=["child", "deeper", "root"])
def test_an_unreadable_directory_ends_the_watch_announced_and_names_it(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, unreadable: str
) -> None:
    """One directory this process cannot read refuses the whole recursive native watch, so
    nothing below the root is watched: the watch ends with a failed status that says it
    was refused and names that directory, and the log says so on one line, without a
    traceback, since the refusal is the filesystem's condition rather than a fault in
    the watcher."""

    root = tmp_path / "root"
    (root / "a" / "locked").mkdir(parents=True)
    (root / "locked").mkdir()
    (root / "z").mkdir()
    target = root / unreadable if unreadable else root
    make_unreadable(target)
    try:
        with caplog.at_level(logging.WARNING, logger="metabrowser.watch_backends"):
            statuses = asyncio.run(_run_to_status(root))
    finally:
        target.chmod(0o755)
    assert [(status.state, status.refused, status.unreadable) for status in statuses] == [
        ("failed", True, unreadable)
    ]
    assert statuses[0].detail.startswith("PermissionError")
    stopped = [record for record in caplog.records if "watcher stopped" in record.getMessage()]
    assert [record.exc_info for record in stopped] == [None]


def test_a_refused_watch_reads_as_a_permission_issue_and_the_stream_off(tmp_path: Path) -> None:
    """Through the served application: the observer reports failed, so the event stream is
    off, and the provider's state names the unreadable directory in a `permission` issue
    beside the observation gap that makes its answers stale."""

    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "guide.md").write_text("guide\n")
    (tmp_path / "locked").mkdir()
    make_unreadable(tmp_path / "locked")

    async def run() -> tuple[dict[str, Any], Any]:
        async with InProcessClient(server.app, label="refused") as client:
            settled = await wait_for_index(client)
            assert settled.completed, settled.detail
            capabilities = (await client.get("/api/capabilities")).json()
            runtime = server.app.state.inventory_runtime
            read = await runtime.coordinator.read(ReadRequest())
            return capabilities, read.result.state

    server._set_root_dir(tmp_path)
    try:
        capabilities, state = asyncio.run(run())
    finally:
        (tmp_path / "locked").chmod(0o755)
    assert capabilities["backends"][0]["state"] == "failed"
    assert capabilities["events"]["stream"] == "off"
    assert state.freshness is Freshness.STALE
    issues = {(issue.code, issue.path) for issue in state.issues}
    assert (IssueCode.PERMISSION, "locked") in issues
    assert IssueCode.OBSERVATION_GAP in {code for code, _path in issues}


def _refusal(path: Path | str) -> PermissionError:
    """A refusal as ``watchfiles`` raises it from ``notify``'s error for *path*."""

    return PermissionError(f'Permission denied (os error 13) about ["{path}"]')


def test_a_refusal_names_only_a_directory_the_inventory_can_show(tmp_path: Path) -> None:
    """The refused directory is named where the inventory shows it, and left unnamed
    rather than guessed where it is outside the root, reached through a link, in a hidden
    segment, or spelled with an escape."""

    root = tmp_path / "root"
    (root / "plain" / "deeper").mkdir(parents=True)
    (root / ".hidden").mkdir()
    (tmp_path / "elsewhere").mkdir()
    (root / "link").symlink_to(tmp_path / "elsewhere", target_is_directory=True)

    assert _refused_directory(root, _refusal(root / "plain" / "deeper"), None) == "plain/deeper"
    assert _refused_directory(root, _refusal(root), None) == ""
    assert _refused_directory(root, _refusal(tmp_path / "elsewhere"), None) is None
    assert _refused_directory(root, _refusal(root / "link"), None) is None
    assert _refused_directory(root, _refusal(root / ".hidden"), None) is None
    assert _refused_directory(root, _refusal(root / ".hidden"), (".hidden",)) == ".hidden"
    assert _refused_directory(root, _refusal(f'{root}/say \\"hi\\"'), None) is None
    assert (
        _refused_directory(root, PermissionError("Permission denied (os error 13)"), None) is None
    )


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
        raise ExceptionGroup("unhandled errors in a TaskGroup", [OSError("watch limit reached")])

    monkeypatch.setattr(watch_backends, "awatch", grouped_awatch)

    async def run() -> list[WatcherStatus]:
        statuses: list[WatcherStatus] = []

        async def refresh(request: RefreshRequest) -> RefreshReceipt:
            return RefreshReceipt(version=_WATCH_VERSION, accepted_paths=request.paths)

        await run_watcher(root=tmp_path, refresh=refresh, on_status=statuses.append, mode="polling")
        return statuses

    assert [(status.state, status.refused, status.detail) for status in asyncio.run(run())] == [
        ("failed", False, "OSError: watch limit reached")
    ]


def test_a_stop_just_after_a_refusal_logs_no_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A stop that reaches the watcher once its watch was already refused finds the
    refusal while it joins the consumer; the refusal is the filesystem's condition, which
    the stop makes moot, so it is no error with a traceback.

    The stop is ordered deterministically: the case yields once after starting the
    watcher, so the watcher has made its consumer and yielded, then cancels it; the
    consumer runs and is refused before the watcher resumes into the cancellation."""

    import metabrowser.watch_backends as watch_backends

    def refusing_awatch(*_args: object, **_kwargs: object) -> object:
        raise _refusal(tmp_path / "locked")

    monkeypatch.setattr(watch_backends, "awatch", refusing_awatch)

    async def run() -> list[WatcherStatus]:
        statuses: list[WatcherStatus] = []

        async def refresh(request: RefreshRequest) -> RefreshReceipt:
            return RefreshReceipt(version=_WATCH_VERSION, accepted_paths=request.paths)

        watcher = asyncio.create_task(
            run_watcher(root=tmp_path, refresh=refresh, on_status=statuses.append, mode="native")
        )
        await asyncio.sleep(0)
        watcher.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(watcher, timeout=1.0)
        return statuses

    with caplog.at_level(logging.DEBUG, logger="metabrowser.watch_backends"):
        statuses = asyncio.run(run())
    assert statuses == []
    assert [record for record in caplog.records if record.levelno >= logging.WARNING] == []
    assert any("refused before it stopped" in record.getMessage() for record in caplog.records)
