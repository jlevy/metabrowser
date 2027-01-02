"""Server half of the Quick File catalog feed.

* ``GET /api/catalog`` returns every non-gitignored file at
  ``all-known`` scope in the minimal ``{p, e}`` shape, with honest
  ``complete``/``truncated`` flags and a revision-backed ETag.
* Every ``fs.change`` emits a minimal ``catalog.change`` companion:
  file upserts shrink to ``{p, e}``, a gitignored upsert becomes an
  exact-file removal, known file-to-non-file transitions become exact-path
  invalidations, filesystem removals retain subtree semantics, and ordinary
  directory-only batches emit nothing.
* ``catalog.change`` passes the ``root-depth-2`` scope filter
  unchanged, so the depth-scoped tree stream carries complete
  catalog deltas.
* Walker completion emits ``capability.update`` with
  ``index.complete`` so stream clients can flip completeness
  without polling.
"""

from __future__ import annotations

import asyncio
import gzip
import hashlib
import inspect
import json
from pathlib import Path
from typing import Any, cast

import pytest

from metabrowser import events_route
from metabrowser.events import (
    CapabilityUpdate,
    CatalogChange,
    CatalogUpsert,
    FsChange,
    FsEntry,
    FsUpsert,
)
from metabrowser.events_route import _filter_event_for_scope, api_catalog
from metabrowser.inventory_engine.contract import (
    CatalogQuery,
    CatalogRecord,
    ObservationKind,
    ReadRequest,
    RefreshObservation,
    RefreshRequest,
)
from tests.inventory_harness import inventory_harness, wait_until_settled


def _build_fixture(root: Path) -> None:
    (root / ".git").mkdir()
    (root / ".gitignore").write_text("ignored/\n*.tmp\n")
    (root / "README.md").write_text("readme")
    (root / "docs" / "deep" / "nested").mkdir(parents=True)
    (root / "docs" / "notes.md").write_text("notes")
    (root / "docs" / "deep" / "nested" / "leaf.txt").write_text("leaf")
    (root / "ignored").mkdir()
    (root / "ignored" / "secret.txt").write_text("secret")
    (root / "scratch.tmp").write_text("scratch")


class _FakeHeaders:
    def __init__(self, values: dict[str, str] | None = None) -> None:
        self._values = {key.lower(): value for key, value in (values or {}).items()}

    def get(self, key: str, default: str = "") -> str:
        return self._values.get(key.lower(), default)


class _FakeRequest:
    def __init__(self, app: object, headers: dict[str, str] | None = None) -> None:
        self.app = app
        self.headers = _FakeHeaders(headers)


def _body(response: Any) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(bytes(response.body)))


async def _catalog_event(queue: asyncio.Queue[Any]) -> CatalogChange:
    while True:
        envelope = await asyncio.wait_for(queue.get(), timeout=2.0)
        if isinstance(envelope.event, CatalogChange):
            return envelope.event


async def _catalog_event_naming(
    queue: asyncio.Queue[Any],
    *,
    field: str,
    path: str,
) -> CatalogChange:
    while True:
        event = await _catalog_event(queue)
        if path in getattr(event, field):
            return event


def test_api_catalog_lists_the_complete_nonignored_file_universe(tmp_path: Path) -> None:
    _build_fixture(tmp_path)

    async def run() -> dict[str, Any]:
        async with inventory_harness(tmp_path) as harness:
            response = await api_catalog(cast(Any, _FakeRequest(harness.app)))
            assert response.status_code == 200
            return _body(response)

    body = asyncio.run(run())
    paths = {file["p"] for file in body["files"]}
    assert {"README.md", "docs/notes.md", "docs/deep/nested/leaf.txt"} <= paths
    assert "ignored/secret.txt" not in paths
    assert "scratch.tmp" not in paths
    assert set(body["files"][0]) == {"p", "e"}
    assert body["complete"] is True
    assert body["truncated"] is False


def test_api_catalog_is_incomplete_while_discovery_is_blocked(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    from metabrowser.inventory_engine.providers import python_inventory as python_provider

    started = asyncio.Event()
    release = asyncio.Event()
    original_walk = python_provider.walk_tree

    async def blocked_walk(*args: Any, **kwargs: Any):
        started.set()
        await release.wait()
        async for entry in original_walk(*args, **kwargs):
            yield entry

    monkeypatch.setattr(python_provider, "walk_tree", blocked_walk)

    async def run() -> dict[str, Any]:
        async with inventory_harness(tmp_path, settle=False) as harness:
            await asyncio.wait_for(started.wait(), timeout=1)
            try:
                response = await api_catalog(cast(Any, _FakeRequest(harness.app)))
                return _body(response)
            finally:
                release.set()

    body = asyncio.run(run())
    assert body["complete"] is False
    assert body["files"] == []


def test_catalog_etag_and_live_addition_converge(tmp_path: Path) -> None:
    _build_fixture(tmp_path)

    async def run() -> tuple[Any, Any, Any]:
        async with inventory_harness(tmp_path) as harness:
            first = await api_catalog(cast(Any, _FakeRequest(harness.app)))
            etag = first.headers["ETag"]
            cached = await api_catalog(
                cast(Any, _FakeRequest(harness.app, {"If-None-Match": etag}))
            )
            (tmp_path / "docs" / "new.txt").write_text("new")
            await harness.runtime.coordinator.refresh(
                RefreshRequest(
                    observations=(
                        RefreshObservation(
                            path="docs/new.txt",
                            kind=ObservationKind.CREATED,
                        ),
                    )
                )
            )
            changed = await api_catalog(
                cast(Any, _FakeRequest(harness.app, {"If-None-Match": etag}))
            )
            return first, cached, changed

    first, cached, changed = asyncio.run(run())
    assert cached.status_code == 304
    assert changed.status_code == 200
    assert changed.headers["ETag"] != first.headers["ETag"]
    assert "docs/new.txt" in {file["p"] for file in _body(changed)["files"]}


def test_catalog_identity_ignores_changes_the_catalog_does_not_carry(
    tmp_path: Path,
) -> None:
    """An mtime touch must not re-send the catalog.

    The engine version moves on every indexed change; the catalog carries a
    path and a logical extension per file and moves on far fewer. Keying the
    ETag on the engine version made an ordinary editor save invalidate the
    largest payload the server produces, for a body whose only differing byte
    was the revision claiming it had changed.

    The touched file is already indexed and keeps its name, so the wire content
    is identical and the client must be told so.
    """

    _build_fixture(tmp_path)

    async def run() -> tuple[Any, Any, Any]:
        async with inventory_harness(tmp_path) as harness:
            first = await api_catalog(cast(Any, _FakeRequest(harness.app)))
            etag = first.headers["ETag"]
            target = tmp_path / "docs" / "notes.md"
            target.write_text(target.read_text() + "more\n")
            await harness.runtime.coordinator.refresh(
                RefreshRequest(
                    observations=(
                        RefreshObservation(
                            path="docs/notes.md",
                            kind=ObservationKind.MODIFIED,
                        ),
                    )
                )
            )
            await wait_until_settled(harness.runtime)
            revalidated = await api_catalog(
                cast(Any, _FakeRequest(harness.app, {"If-None-Match": etag}))
            )
            fresh = await api_catalog(cast(Any, _FakeRequest(harness.app)))
            return first, revalidated, fresh

    first, revalidated, fresh = asyncio.run(run())
    assert revalidated.status_code == 304
    assert fresh.headers["ETag"] == first.headers["ETag"]
    # The revision is the count of distinct catalogs served, so it holds too.
    assert _body(fresh)["revision"] == _body(first)["revision"]
    assert _body(fresh)["files"] == _body(first)["files"]


def test_catalog_live_add_ignore_and_remove_deltas(tmp_path: Path) -> None:
    _build_fixture(tmp_path)

    async def run() -> tuple[CatalogChange, CatalogChange, CatalogChange]:
        async with inventory_harness(tmp_path) as harness:
            queue = harness.bus.attach_connection()
            try:
                (tmp_path / "docs" / "live.txt").write_text("live")
                await harness.runtime.coordinator.refresh(
                    RefreshRequest(
                        observations=(
                            RefreshObservation(
                                path="docs/live.txt",
                                kind=ObservationKind.CREATED,
                            ),
                        )
                    )
                )
                added = await _catalog_event(queue)

                (tmp_path / "ignored" / "other.txt").write_text("ignored")
                await harness.runtime.coordinator.refresh(
                    RefreshRequest(
                        observations=(
                            RefreshObservation(
                                path="ignored/other.txt",
                                kind=ObservationKind.CREATED,
                            ),
                        )
                    )
                )
                ignored = await _catalog_event(queue)

                (tmp_path / "docs" / "notes.md").unlink()
                await harness.runtime.coordinator.refresh(
                    RefreshRequest(
                        observations=(
                            RefreshObservation(
                                path="docs/notes.md",
                                kind=ObservationKind.DELETED,
                            ),
                        )
                    )
                )
                removed = await _catalog_event(queue)
                return added, ignored, removed
            finally:
                harness.bus.detach_connection(queue)

    added, ignored, removed = asyncio.run(run())
    assert [(upsert.p, upsert.e) for upsert in added.upserts] == [("docs/live.txt", ".txt")]
    assert added.removes == ()
    assert added.remove_files == ()
    assert added.non_file_paths == ()
    assert ignored.upserts == ()
    assert ignored.removes == ()
    assert ignored.remove_files == ("ignored/other.txt",)
    assert ignored.non_file_paths == ()
    assert removed.removes == ("docs/notes.md",)
    assert removed.remove_files == ()
    assert removed.non_file_paths == ()


def test_file_to_non_file_metadata_becomes_exact_catalog_invalidations() -> None:
    """A deep file replaced by a directory or symlink must leave Quick File."""

    directory = FsEntry.for_observed_dir(
        path="runs/day/job/replaced-dir",
        parent="runs/day/job",
        name="replaced-dir",
    )
    symlink = FsEntry.for_observed_symlink(
        path="runs/day/job/replaced-link",
        parent="runs/day/job",
        name="replaced-link",
        size=7,
        mtime_ns=1,
    )

    change = events_route._catalog_change(
        FsChange(ops=(FsUpsert(entry=directory), FsUpsert(entry=symlink))),
        non_file_paths=(directory.path, symlink.path),
    )

    assert change == CatalogChange(
        upserts=(),
        removes=(),
        remove_files=(),
        non_file_paths=("runs/day/job/replaced-dir", "runs/day/job/replaced-link"),
    )
    assert (
        events_route._catalog_change(
            FsChange(ops=(FsUpsert(entry=directory), FsUpsert(entry=symlink)))
        )
        is None
    )


def test_live_deep_file_to_directory_and_symlink_emit_exact_invalidations(
    tmp_path: Path,
) -> None:
    """Provider transition metadata survives coordinator and event projection."""

    _build_fixture(tmp_path)
    replaced_dir = tmp_path / "docs" / "deep" / "replaced-dir"
    replaced_link = tmp_path / "docs" / "deep" / "replaced-link"
    replaced_dir.write_text("file before directory")
    replaced_link.write_text("file before symlink")

    async def run() -> tuple[CatalogChange, CatalogChange]:
        async with inventory_harness(tmp_path) as harness:
            queue = harness.bus.attach_connection()
            try:
                replaced_dir.unlink()
                replaced_dir.mkdir()
                await harness.runtime.coordinator.refresh(
                    RefreshRequest(
                        observations=(
                            RefreshObservation(
                                path="docs/deep/replaced-dir",
                                kind=ObservationKind.MODIFIED,
                            ),
                        )
                    )
                )
                directory = await _catalog_event_naming(
                    queue,
                    field="non_file_paths",
                    path="docs/deep/replaced-dir",
                )

                replaced_link.unlink()
                replaced_link.symlink_to(tmp_path / "README.md")
                await harness.runtime.coordinator.refresh(
                    RefreshRequest(
                        observations=(
                            RefreshObservation(
                                path="docs/deep/replaced-link",
                                kind=ObservationKind.MODIFIED,
                            ),
                        )
                    )
                )
                symlink = await _catalog_event_naming(
                    queue,
                    field="non_file_paths",
                    path="docs/deep/replaced-link",
                )
                return directory, symlink
            finally:
                harness.bus.detach_connection(queue)

    directory, symlink = asyncio.run(run())
    assert directory.non_file_paths == ("docs/deep/replaced-dir",)
    assert directory.upserts == directory.removes == directory.remove_files == ()
    assert symlink.non_file_paths == ("docs/deep/replaced-link",)
    assert symlink.upserts == symlink.removes == symlink.remove_files == ()


def test_catalog_change_passes_depth_scope_filter() -> None:
    event = CatalogChange(
        upserts=(CatalogUpsert(p="very/deep/nested/path/file.txt", e=".txt"),),
        removes=(),
        remove_files=(),
        non_file_paths=(),
    )
    assert _filter_event_for_scope(event, "root-depth-2") is event


def test_walker_completion_projects_capability_update(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    from metabrowser.inventory_engine.providers import python_inventory as python_provider

    for index in range(30):
        (tmp_path / f"file-{index}.txt").write_text("x")
    original_walk = python_provider.walk_tree

    async def slow_walk(*args: Any, **kwargs: Any):
        async for entry in original_walk(*args, **kwargs):
            yield entry
            await asyncio.sleep(0.001)

    monkeypatch.setattr(python_provider, "walk_tree", slow_walk)

    async def run() -> CapabilityUpdate:
        async with inventory_harness(tmp_path, settle=False) as harness:
            queue = harness.bus.attach_connection()
            try:
                await wait_until_settled(harness.runtime)
                while True:
                    envelope = await asyncio.wait_for(queue.get(), timeout=2.0)
                    if (
                        isinstance(envelope.event, CapabilityUpdate)
                        and envelope.event.index.get("complete") is True
                    ):
                        return envelope.event
            finally:
                harness.bus.detach_connection(queue)

    update = asyncio.run(run())
    assert update.index["complete"] is True
    assert update.index["truncated"] is False


def test_catalog_encoding_is_off_loop_and_reused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _build_fixture(tmp_path)
    calls: list[int] = []
    catalog_reads = 0
    real_encode = events_route._encode_catalog

    def counting_encode(
        pages: tuple[tuple[CatalogRecord, ...], ...],
        status: str,
        revision: int,
    ) -> bytes:
        calls.append(sum(len(page) for page in pages))
        return real_encode(pages, status, revision)

    async def run() -> tuple[Any, Any]:
        async with inventory_harness(tmp_path) as harness:
            events_route._CATALOG_BODY_CACHE.clear()
            events_route._encode_catalog = counting_encode  # type: ignore[assignment]
            real_read = harness.runtime.coordinator.read

            async def counting_read(
                request: ReadRequest,
                *,
                include_catalog_decorations: bool = False,
            ) -> Any:
                nonlocal catalog_reads
                if any(isinstance(query, CatalogQuery) for query in request.queries):
                    catalog_reads += 1
                return await real_read(
                    request,
                    include_catalog_decorations=include_catalog_decorations,
                )

            monkeypatch.setattr(harness.runtime.coordinator, "read", counting_read)
            try:
                first = await api_catalog(cast(Any, _FakeRequest(harness.app)))
                second = await api_catalog(cast(Any, _FakeRequest(harness.app)))
                conditional = await api_catalog(
                    cast(
                        Any,
                        _FakeRequest(harness.app, {"If-None-Match": first.headers["ETag"]}),
                    )
                )
                assert conditional.status_code == 304
                return first, second
            finally:
                events_route._encode_catalog = real_encode  # type: ignore[assignment]

    first, second = asyncio.run(run())
    assert first.body == second.body
    assert first.headers["ETag"] == second.headers["ETag"]
    assert len(calls) == 1
    assert catalog_reads == 1


def test_catalog_bulk_materialization_stays_in_the_worker() -> None:
    route_source = inspect.getsource(events_route.api_catalog)
    read_source = inspect.getsource(events_route._read_catalog)
    encode_source = inspect.getsource(events_route._encode_catalog)
    coordinator_source = inspect.getsource(events_route.InventoryCoordinator._returned_paths)

    assert '{"p": record.path, "e": record.logical_extension}' not in route_source
    assert '{"p": record.path, "e": record.logical_extension}' in encode_source
    assert "for record in projection.records" not in read_source
    assert "pages.append(projection.records)" in read_source
    assert "page_size = runtime.config.budget.max_files" in read_source
    assert "if include_catalog:" in coordinator_source


def test_catalog_content_identity_hashes_the_records_it_documents() -> None:
    """The identity is SHA-256 over status then ``\\x00path\\x01ext`` per record.

    Written against that definition rather than against the implementation, so
    that the per-page join the identity uses to build those bytes cannot drift
    from the bytes it is supposed to be joining. Non-ASCII paths and an empty
    extension are present because both change the encoded width per record.
    """

    records = (
        CatalogRecord(path="a.py", logical_extension=".py", size=1, mtime_ns=1),
        CatalogRecord(path="dir/日本語.md", logical_extension=".md", size=2, mtime_ns=2),
        CatalogRecord(path="LICENSE", logical_extension="", size=3, mtime_ns=3),
    )
    pages = (records[:2], records[2:])

    expected = hashlib.sha256()
    expected.update(b"complete")
    for page in pages:
        for record in page:
            expected.update(b"\x00")
            expected.update(record.path.encode())
            expected.update(b"\x01")
            expected.update(record.logical_extension.encode())

    assert events_route._catalog_content_identity(pages, "complete") == expected.hexdigest()


def test_catalog_content_identity_does_not_depend_on_page_boundaries() -> None:
    """Paging is a transport detail, so it may not move the identity.

    The per-page join makes this worth pinning: a separator folded into the
    join instead of into each record would make the digest depend on where the
    pages were cut, and every caller pages by a size the caller chose.
    """

    records = tuple(
        CatalogRecord(
            path=f"pkg/mod{index}.py", logical_extension=".py", size=index, mtime_ns=index
        )
        for index in range(7)
    )
    one_page = events_route._catalog_content_identity((records,), "complete")
    split = events_route._catalog_content_identity((records[:3], records[3:]), "complete")
    singletons = events_route._catalog_content_identity(
        tuple((record,) for record in records), "complete"
    )

    assert one_page == split == singletons


def test_catalog_content_identity_separates_path_from_extension() -> None:
    """The framing bytes must keep a path/extension split unambiguous."""

    first = (CatalogRecord(path="a", logical_extension="b", size=1, mtime_ns=1),)
    second = (CatalogRecord(path="a\x01b", logical_extension="", size=1, mtime_ns=1),)

    assert events_route._catalog_content_identity((first,), "complete") != (
        events_route._catalog_content_identity((second,), "complete")
    )


def test_api_catalog_coalesces_concurrent_requests_and_caches_pre_gzipped_body(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Concurrent /api/catalog callers share one read, encode, and off-loop gzip pass."""

    for index in range(60):
        (tmp_path / f"item-{index:03d}.txt").write_text("x")

    read_calls = 0
    encode_calls = 0
    gzip_calls = 0
    real_encode = events_route._encode_catalog
    real_gzip = events_route.delivery.gzip_bytes

    def counting_encode(
        pages: tuple[tuple[CatalogRecord, ...], ...],
        status: str,
        revision: int,
    ) -> bytes:
        nonlocal encode_calls
        encode_calls += 1
        return real_encode(pages, status, revision)

    def counting_gzip(data: bytes) -> bytes:
        nonlocal gzip_calls
        gzip_calls += 1
        return real_gzip(data)

    async def run() -> tuple[list[Any], Any]:
        nonlocal read_calls
        async with inventory_harness(tmp_path) as harness:
            events_route._clear_catalog_caches()
            monkeypatch.setattr(events_route, "_encode_catalog", counting_encode)
            monkeypatch.setattr(events_route.delivery, "gzip_bytes", counting_gzip)
            real_read = harness.runtime.coordinator.read
            first_entered = asyncio.Event()
            release = asyncio.Event()

            async def gated_read(
                request: ReadRequest,
                *,
                include_catalog_decorations: bool = False,
            ) -> Any:
                nonlocal read_calls
                if any(isinstance(query, CatalogQuery) for query in request.queries):
                    read_calls += 1
                    first_entered.set()
                    await release.wait()
                return await real_read(
                    request,
                    include_catalog_decorations=include_catalog_decorations,
                )

            monkeypatch.setattr(harness.runtime.coordinator, "read", gated_read)
            tasks = [
                asyncio.create_task(
                    api_catalog(cast(Any, _FakeRequest(harness.app, {"Accept-Encoding": "gzip"})))
                )
                for _ in range(4)
            ]
            tasks.append(asyncio.create_task(api_catalog(cast(Any, _FakeRequest(harness.app)))))
            await asyncio.wait_for(first_entered.wait(), timeout=2.0)
            await asyncio.sleep(0)
            release.set()
            responses = await asyncio.gather(*tasks)
            cached_gzip = await api_catalog(
                cast(Any, _FakeRequest(harness.app, {"Accept-Encoding": "gzip"}))
            )
            return list(responses), cached_gzip

    responses, cached_gzip = asyncio.run(run())
    assert read_calls == 1
    assert encode_calls == 1
    assert gzip_calls == 1
    plain = responses[-1]
    assert "content-encoding" not in {k.lower() for k in plain.headers}
    expected_payload = json.loads(bytes(plain.body))
    for gz_resp in [*responses[:-1], cached_gzip]:
        assert gz_resp.status_code == 200
        assert gz_resp.headers["Content-Encoding"] == "gzip"
        assert "Accept-Encoding" in gz_resp.headers["Vary"]
        assert gz_resp.headers["ETag"] == plain.headers["ETag"]
        assert json.loads(gzip.decompress(bytes(gz_resp.body))) == expected_payload

    events_route._clear_catalog_caches()
    assert not events_route._CATALOG_BODY_CACHE
    assert not events_route._CATALOG_GZIP_CACHE
    assert not events_route._CATALOG_ETAG_BY_CHECKPOINT


def test_api_catalog_coalesces_caller_arriving_during_in_flight_encode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A caller arriving after read completes and while encode is in flight joins the encode."""

    for index in range(60):
        (tmp_path / f"item-{index:03d}.txt").write_text("x")

    read_calls = 0
    checkpoint_calls = 0
    encode_calls = 0
    gzip_calls = 0
    real_encode = events_route._encode_catalog
    real_gzip = events_route.delivery.gzip_bytes
    real_to_thread = asyncio.to_thread

    def counting_encode(
        pages: tuple[tuple[CatalogRecord, ...], ...],
        status: str,
        revision: int,
    ) -> bytes:
        nonlocal encode_calls
        encode_calls += 1
        return real_encode(pages, status, revision)

    def counting_gzip(data: bytes) -> bytes:
        nonlocal gzip_calls
        gzip_calls += 1
        return real_gzip(data)

    async def run() -> list[Any]:
        nonlocal read_calls, checkpoint_calls
        async with inventory_harness(tmp_path) as harness:
            events_route._clear_catalog_caches()
            encode_entered = asyncio.Event()
            release_encode = asyncio.Event()
            late_checkpoints_done = asyncio.Event()

            async def gated_to_thread(func: Any, /, *args: Any, **kwargs: Any) -> Any:
                if func is counting_encode:
                    encode_entered.set()
                    await release_encode.wait()
                return await real_to_thread(func, *args, **kwargs)

            monkeypatch.setattr(events_route, "_encode_catalog", counting_encode)
            monkeypatch.setattr(events_route.delivery, "gzip_bytes", counting_gzip)
            monkeypatch.setattr(asyncio, "to_thread", gated_to_thread)
            real_read = harness.runtime.coordinator.read

            async def counting_read(
                request: ReadRequest,
                *,
                include_catalog_decorations: bool = False,
            ) -> Any:
                nonlocal read_calls, checkpoint_calls
                is_catalog = any(isinstance(query, CatalogQuery) for query in request.queries)
                if is_catalog:
                    read_calls += 1
                result = await real_read(
                    request,
                    include_catalog_decorations=include_catalog_decorations,
                )
                if not request.queries:
                    checkpoint_calls += 1
                    if checkpoint_calls >= 3:
                        late_checkpoints_done.set()
                return result

            monkeypatch.setattr(harness.runtime.coordinator, "read", counting_read)
            first = asyncio.create_task(
                api_catalog(cast(Any, _FakeRequest(harness.app, {"Accept-Encoding": "gzip"})))
            )
            try:
                await asyncio.wait_for(encode_entered.wait(), timeout=2.0)
                assert not events_route._CATALOG_READ_IN_FLIGHT
                assert not events_route._CATALOG_BODY_CACHE
                assert events_route._CATALOG_ENCODE_IN_FLIGHT

                second_gzip = asyncio.create_task(
                    api_catalog(cast(Any, _FakeRequest(harness.app, {"Accept-Encoding": "gzip"})))
                )
                third_plain = asyncio.create_task(api_catalog(cast(Any, _FakeRequest(harness.app))))
                await asyncio.wait_for(late_checkpoints_done.wait(), timeout=2.0)
                await asyncio.sleep(0)
                assert not second_gzip.done()
                assert not third_plain.done()
                assert not events_route._CATALOG_BODY_CACHE
                assert read_calls == 1
            finally:
                release_encode.set()
            return list(await asyncio.gather(first, second_gzip, third_plain))

    responses = asyncio.run(run())
    assert read_calls == 1
    assert encode_calls == 1
    assert gzip_calls == 1
    first_gz, second_gz, plain = responses
    expected_payload = json.loads(bytes(plain.body))
    for gz_resp in (first_gz, second_gz):
        assert gz_resp.status_code == 200
        assert gz_resp.headers["Content-Encoding"] == "gzip"
        assert gz_resp.headers["ETag"] == plain.headers["ETag"]
        assert json.loads(gzip.decompress(bytes(gz_resp.body))) == expected_payload


def test_api_catalog_cancelled_200_waiter_does_not_trigger_orphan_encode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cancelling a 200 waiter mid-read unregisters it so 304-only or empty flights skip encode."""

    for index in range(60):
        (tmp_path / f"item-{index:03d}.txt").write_text("x")

    encode_calls = 0
    gzip_calls = 0
    real_encode = events_route._encode_catalog
    real_gzip = events_route.delivery.gzip_bytes

    def counting_encode(
        pages: tuple[tuple[CatalogRecord, ...], ...], status: str, revision: int
    ) -> bytes:
        nonlocal encode_calls
        encode_calls += 1
        return real_encode(pages, status, revision)

    def counting_gzip(data: bytes) -> bytes:
        nonlocal gzip_calls
        gzip_calls += 1
        return real_gzip(data)

    async def run() -> Any:
        async with inventory_harness(tmp_path) as harness:
            events_route._clear_catalog_caches()
            seed = await api_catalog(cast(Any, _FakeRequest(harness.app)))
            etag = seed.headers["ETag"]
            events_route._clear_catalog_caches()
            monkeypatch.setattr(events_route, "_encode_catalog", counting_encode)
            monkeypatch.setattr(events_route.delivery, "gzip_bytes", counting_gzip)

            real_read = harness.runtime.coordinator.read
            entered = asyncio.Event()
            release = asyncio.Event()
            checkpoints = 0
            both_checkpointed = asyncio.Event()

            async def gated_read(
                request: ReadRequest, *, include_catalog_decorations: bool = False
            ) -> Any:
                if any(isinstance(query, CatalogQuery) for query in request.queries):
                    entered.set()
                    await release.wait()
                result = await real_read(
                    request, include_catalog_decorations=include_catalog_decorations
                )
                if not request.queries:
                    nonlocal checkpoints
                    checkpoints += 1
                    if checkpoints >= 2:
                        both_checkpointed.set()
                return result

            monkeypatch.setattr(harness.runtime.coordinator, "read", gated_read)
            cancelled_200 = asyncio.create_task(
                api_catalog(cast(Any, _FakeRequest(harness.app, {"Accept-Encoding": "gzip"})))
            )
            live_304 = asyncio.create_task(
                api_catalog(
                    cast(
                        Any,
                        _FakeRequest(
                            harness.app, {"If-None-Match": etag, "Accept-Encoding": "gzip"}
                        ),
                    )
                )
            )
            try:
                await asyncio.wait_for(entered.wait(), timeout=2.0)
                await asyncio.wait_for(both_checkpointed.wait(), timeout=2.0)
                await asyncio.sleep(0)
                cancelled_200.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await cancelled_200
            finally:
                release.set()
            return await live_304

    revalidated = asyncio.run(run())
    assert revalidated.status_code == 304
    assert encode_calls == 0
    assert gzip_calls == 0


def test_api_catalog_mixed_304_and_200_read_flight_coalesces_one_read_and_one_encode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A 304 caller and a 200 caller joining one read flight share one read and encode once."""

    for index in range(60):
        (tmp_path / f"item-{index:03d}.txt").write_text("x")

    read_calls = 0
    encode_calls = 0
    real_encode = events_route._encode_catalog

    def counting_encode(
        pages: tuple[tuple[CatalogRecord, ...], ...], status: str, revision: int
    ) -> bytes:
        nonlocal encode_calls
        encode_calls += 1
        return real_encode(pages, status, revision)

    async def run() -> tuple[Any, Any, str]:
        nonlocal read_calls
        async with inventory_harness(tmp_path) as harness:
            events_route._clear_catalog_caches()
            seed = await api_catalog(cast(Any, _FakeRequest(harness.app)))
            etag = seed.headers["ETag"]
            events_route._clear_catalog_caches()
            monkeypatch.setattr(events_route, "_encode_catalog", counting_encode)

            real_read = harness.runtime.coordinator.read
            entered = asyncio.Event()
            release = asyncio.Event()
            checkpoints = 0
            both_checkpointed = asyncio.Event()

            async def gated_read(
                request: ReadRequest, *, include_catalog_decorations: bool = False
            ) -> Any:
                nonlocal read_calls, checkpoints
                is_catalog = any(isinstance(query, CatalogQuery) for query in request.queries)
                if is_catalog:
                    read_calls += 1
                    entered.set()
                    await release.wait()
                result = await real_read(
                    request, include_catalog_decorations=include_catalog_decorations
                )
                if not request.queries:
                    checkpoints += 1
                    if checkpoints >= 2:
                        both_checkpointed.set()
                return result

            monkeypatch.setattr(harness.runtime.coordinator, "read", gated_read)
            first_304 = asyncio.create_task(
                api_catalog(cast(Any, _FakeRequest(harness.app, {"If-None-Match": etag})))
            )
            try:
                await asyncio.wait_for(entered.wait(), timeout=2.0)
                second_200 = asyncio.create_task(api_catalog(cast(Any, _FakeRequest(harness.app))))
                await asyncio.wait_for(both_checkpointed.wait(), timeout=2.0)
                await asyncio.sleep(0)
            finally:
                release.set()
            resp_304, resp_200 = await asyncio.gather(first_304, second_200)
            return resp_304, resp_200, etag

    resp_304, resp_200, etag = asyncio.run(run())
    assert read_calls == 1
    assert encode_calls == 1
    assert resp_304.status_code == 304
    assert resp_304.headers["ETag"] == etag
    assert resp_200.status_code == 200
    assert resp_200.headers["ETag"] == etag


def test_api_catalog_cold_304_skips_json_encoding_and_gzip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cold-cache If-None-Match match returns 304 without encoding or gzipping the body."""

    for index in range(60):
        (tmp_path / f"item-{index:03d}.txt").write_text("x")

    encode_calls = 0
    gzip_calls = 0
    real_encode = events_route._encode_catalog
    real_gzip = events_route.delivery.gzip_bytes

    def counting_encode(
        pages: tuple[tuple[CatalogRecord, ...], ...], status: str, revision: int
    ) -> bytes:
        nonlocal encode_calls
        encode_calls += 1
        return real_encode(pages, status, revision)

    def counting_gzip(data: bytes) -> bytes:
        nonlocal gzip_calls
        gzip_calls += 1
        return real_gzip(data)

    async def run() -> tuple[Any, Any]:
        async with inventory_harness(tmp_path) as harness:
            events_route._clear_catalog_caches()
            first = await api_catalog(cast(Any, _FakeRequest(harness.app)))
            etag = first.headers["ETag"]
            # Simulate cache eviction while the client still holds the valid ETag.
            events_route._clear_catalog_caches()
            monkeypatch.setattr(events_route, "_encode_catalog", counting_encode)
            monkeypatch.setattr(events_route.delivery, "gzip_bytes", counting_gzip)
            revalidated = await api_catalog(
                cast(
                    Any,
                    _FakeRequest(harness.app, {"If-None-Match": etag, "Accept-Encoding": "gzip"}),
                )
            )
            return first, revalidated

    _first, revalidated = asyncio.run(run())
    assert revalidated.status_code == 304
    assert encode_calls == 0
    assert gzip_calls == 0


def test_api_catalog_root_switch_mid_flight_does_not_poison_new_root_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An in-flight catalog build started before a root switch must not overwrite new caches."""

    _build_fixture(tmp_path)

    async def run() -> None:
        async with inventory_harness(tmp_path) as harness:
            events_route._clear_catalog_caches()
            entered = asyncio.Event()
            release = asyncio.Event()
            real_read = harness.runtime.coordinator.read

            async def gated_read(
                request: ReadRequest, *, include_catalog_decorations: bool = False
            ) -> Any:
                if any(isinstance(query, CatalogQuery) for query in request.queries):
                    entered.set()
                    await release.wait()
                return await real_read(
                    request, include_catalog_decorations=include_catalog_decorations
                )

            monkeypatch.setattr(harness.runtime.coordinator, "read", gated_read)
            inflight = asyncio.create_task(
                api_catalog(cast(Any, _FakeRequest(harness.app, {"Accept-Encoding": "gzip"})))
            )
            await asyncio.wait_for(entered.wait(), timeout=2.0)
            # Simulate a root switch while the older read is suspended.
            events_route._clear_catalog_caches()
            events_route._CATALOG_BODY_CACHE["new-root-etag"] = b'{"files":[]}'
            release.set()
            await inflight
            assert set(events_route._CATALOG_BODY_CACHE) == {"new-root-etag"}
            assert not events_route._CATALOG_GZIP_CACHE

    asyncio.run(run())


def test_api_catalog_sole_waiter_cancellation_and_failure_leaves_no_unretrieved_exception(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When a shielded catalog read fails after its waiter cancels, no unretrieved error leaks."""

    _build_fixture(tmp_path)
    unhandled: list[dict[str, object]] = []

    async def run() -> None:
        loop = asyncio.get_running_loop()
        previous = loop.get_exception_handler()
        loop.set_exception_handler(lambda _loop, ctx: unhandled.append(dict(ctx)))
        try:
            async with inventory_harness(tmp_path) as harness:
                events_route._clear_catalog_caches()
                entered = asyncio.Event()
                release = asyncio.Event()
                real_read = harness.runtime.coordinator.read

                async def failing_read(
                    request: ReadRequest, *, include_catalog_decorations: bool = False
                ) -> Any:
                    if any(isinstance(query, CatalogQuery) for query in request.queries):
                        entered.set()
                        await release.wait()
                        raise RuntimeError("transient provider fault")
                    return await real_read(
                        request, include_catalog_decorations=include_catalog_decorations
                    )

                monkeypatch.setattr(harness.runtime.coordinator, "read", failing_read)
                waiter = asyncio.create_task(api_catalog(cast(Any, _FakeRequest(harness.app))))
                await asyncio.wait_for(entered.wait(), timeout=2.0)
                waiter.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await waiter
                release.set()
                await asyncio.sleep(0.05)
                assert not events_route._CATALOG_READ_IN_FLIGHT
        finally:
            loop.set_exception_handler(previous)

    asyncio.run(run())
    assert unhandled == []


def test_api_catalog_through_timed_gzip_middleware_skips_double_compression(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """End-to-end ASGI test: pre-gzipped /api/catalog passes through TimedGZipMiddleware once."""

    from starlette.testclient import TestClient

    from metabrowser import delivery, server, server_timing

    for index in range(60):
        (tmp_path / f"doc-{index:03d}.md").write_text("hello")

    middleware_single_shot_calls = 0
    real_single_shot = server_timing._TimedGZipResponder._compress_single_shot

    async def counting_single_shot(self: server_timing._TimedGZipResponder, body: bytes) -> bytes:
        nonlocal middleware_single_shot_calls
        middleware_single_shot_calls += 1
        return await real_single_shot(self, body)

    monkeypatch.setattr(
        server_timing._TimedGZipResponder, "_compress_single_shot", counting_single_shot
    )
    events_route._clear_catalog_caches()
    server._set_root_dir(tmp_path)
    previous_local = delivery.serving_locally()

    def _wait_settled(client: TestClient) -> None:
        for _ in range(100):
            if client.get("/api/index/progress").json().get("complete") is True:
                return
            import time

            time.sleep(0.02)
        raise AssertionError("inventory did not settle in time")

    try:
        delivery.serve_locally(False)
        with TestClient(server.app) as client:
            _wait_settled(client)
            first = client.get("/api/catalog", headers={"accept-encoding": "gzip"})
            second = client.get("/api/catalog", headers={"accept-encoding": "gzip"})
            assert first.status_code == 200
            assert first.headers["content-encoding"] == "gzip"
            assert "Accept-Encoding" in first.headers["vary"]
            assert first.json() == second.json()
            assert len(first.json()["files"]) == 60
            assert middleware_single_shot_calls == 0

        # When serving locally on loopback, delivery.gzip_wanted is False: /api/catalog
        # must send uncompressed JSON and not set Content-Encoding: gzip.
        delivery.serve_locally(True)
        with TestClient(server.app, client=("127.0.0.1", 50000)) as client:
            _wait_settled(client)
            local = client.get("/api/catalog", headers={"accept-encoding": "gzip"})
            assert local.status_code == 200
            assert "content-encoding" not in {k.lower() for k in local.headers}
            assert len(local.json()["files"]) == 60
    finally:
        delivery.serve_locally(previous_local)
