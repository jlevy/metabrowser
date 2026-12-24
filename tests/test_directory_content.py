"""Shared directory operations for provider-independent plugin views."""

from __future__ import annotations

import asyncio
import gzip
import os
from pathlib import Path

import pytest

from metabrowser import server
from metabrowser.content_errors import ContentUnavailableError, SourceChangedError
from metabrowser.directory_content import DirectoryRef, resolve_content_directory
from metabrowser.git.tree_source import GitPath
from metabrowser.plugin_api import read_content_window, stat_content
from metabrowser.source import (
    AttachedFilesystemSubject,
    SourceLease,
    SourceSession,
    get_source_session,
)
from tests.git_pin_harness import fast_import_store, pinned_client


def test_filesystem_directory_references_are_bounded_and_verify_opened_files(
    tmp_path: Path,
) -> None:
    root = tmp_path / "root"
    records = root / "records"
    records.mkdir(parents=True)
    sibling = root / "schemas"
    sibling.mkdir()
    (records / "one.json.gz").write_bytes(gzip.compress(b"{}"))
    (records / "two.json").write_bytes(b"{}")
    (sibling / "item.json").write_bytes(b"{}")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "two.json").write_bytes(b"outside")

    async def check() -> None:
        session = SourceSession(AttachedFilesystemSubject(root), 1, SourceLease(1))
        folder = await resolve_content_directory("records", session=session)
        assert folder is not None
        limited = await folder.list_entries(max_entries=1)
        assert len(limited.entries) == 1 and not limited.complete
        assert await folder.resolve(b"../../outside/two.json") is None
        assert await folder.resolve(b"/schemas/item.json") is None
        schema = await folder.resolve(b"../schemas/item.json")
        assert schema is not None and schema.file is not None
        assert schema.identity == "schemas/item.json"
        compressed = await folder.resolve(b"one.json.gz")
        assert compressed is not None and compressed.file is not None
        assert (await stat_content(compressed.file)).size == 2
        assert (await read_content_window(compressed.file, max_bytes=2)).data == b"{}"
        one = await folder.resolve(b"two.json")
        assert one is not None and one.file is not None
        records.rename(root / "old")
        records.symlink_to(outside, target_is_directory=True)
        with pytest.raises(ContentUnavailableError):
            await read_content_window(one.file, max_bytes=32)

    asyncio.run(check())


def test_filesystem_directory_fingerprints_undecodable_names(tmp_path: Path) -> None:
    from metabrowser.filesystem_directory import FilesystemDirectoryReader

    ordinary = tmp_path / "ordinary"
    ordinary.write_bytes(b"data")
    status = tmp_path.stat()
    backend = FilesystemDirectoryReader(os.fsencode(tmp_path), (status.st_dev, status.st_ino))
    name = b"raw-\xff"
    native = os.fsencode(tmp_path) + b"/" + name
    try:
        with open(native, "wb") as stream:
            stream.write(b"data")
    except OSError:
        # APFS can reject these names. Exercise the conversion with a real stat.
        item = backend._record((name,), ordinary.stat())
        assert item.file is not None and item.file.identity == "raw-%FF"
        return

    async def check() -> None:
        session = SourceSession(AttachedFilesystemSubject(tmp_path), 1, SourceLease(1))
        directory = await resolve_content_directory("", session=session)
        assert directory is not None
        listing = await directory.list_entries(max_entries=2)
        entry = next(entry for entry in listing.entries if entry.name == name)
        assert entry.file is not None and entry.identity == "raw-%FF"
        assert (await read_content_window(entry.file, max_bytes=4)).data == b"data"

    asyncio.run(check())


def test_pinned_directory_canonical_names_and_sibling_paths(tmp_path: Path) -> None:
    store, commit = fast_import_store(
        tmp_path,
        {b"tree-\xff/records/x\\z.json": b"{}", b"tree-\xff/schemas/item.json": b"{}"},
        symlinks={b"tree-\xff/records/link": b"../schemas"},
    )
    parts = (b"tree-\xff", b"records")

    async def check() -> None:
        async with pinned_client(store, commit):
            folder = await resolve_content_directory(GitPath(parts).to_wire())
            assert folder is not None
            listing = await folder.list_entries(max_entries=2)
            assert listing.complete and {item.name for item in listing.entries} == {
                b"link",
                b"x\\z.json",
            }
            schema = await folder.resolve(b"../schemas/item.json")
            assert schema is not None and schema.file is not None
            assert (await read_content_window(schema.file, max_bytes=2)).data == b"{}"
            ancestor = await folder.ancestor(1)
            assert (
                ancestor.relative_identity(b"records/x\\z.json")
                == GitPath((*parts, b"x\\z.json")).to_wire()
            )
            assert await folder.resolve(b"link/item.json") is None

    asyncio.run(check())


def test_released_directory_lease_wins_over_provider_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.filesystem_directory import FilesystemDirectoryReader

    async def check() -> None:
        session = SourceSession(AttachedFilesystemSubject(tmp_path), 1, SourceLease(1))
        folder = await resolve_content_directory("", session=session)
        assert folder is not None

        async def fail(
            reader: FilesystemDirectoryReader, parts: tuple[bytes, ...], max_entries: int
        ) -> tuple[tuple[object, ...], bool]:
            session.close()
            raise ContentUnavailableError("old folder closed")

        monkeypatch.setattr(FilesystemDirectoryReader, "list_entries", fail)
        with pytest.raises(SourceChangedError):
            await folder.list_entries(max_entries=1)

    asyncio.run(check())


def test_directory_plugin_views_use_same_selection_on_both_sources(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "working"
    root.mkdir()
    (root / "marker").touch()
    store, commit = fast_import_store(tmp_path, {b"marker": b"present"})

    async def offer(folder: DirectoryRef) -> bool:
        entry = await folder.resolve(b"marker")
        return entry is not None and entry.file is not None

    async def broken(folder: DirectoryRef) -> bool:
        raise RuntimeError("failed view discovery")

    manifest_views = [
        *server._PLUGIN_VIEWS_BY_KIND["folder"],
        {"id": "example", "label": "Example", "default": True, "key": "z"},
        {"id": "broken", "label": "Broken", "default": False},
    ]
    monkeypatch.setitem(server._PLUGIN_VIEWS_BY_KIND, "folder", manifest_views)
    monkeypatch.setattr(
        server,
        "_DIRECTORY_OFFERS",
        {**server._DIRECTORY_OFFERS, "example": offer, "broken": broken},
    )

    async def check() -> None:
        local = SourceSession(AttachedFilesystemSubject(root), 1, SourceLease(1))
        views = await server._views_for_directory(local, "", target=root)
        assert [view["id"] for view in views] == ["overview", "treemap", "example"]
        assert [view["id"] for view in views if view.get("default")] == ["example"]
        async with pinned_client(store, commit) as (client, _subject):
            response = await client.get("/api/file", params={"path": ""})
            assert response.status_code == 200, response.text
            assert [view["id"] for view in response.json()["views"]] == [
                "overview",
                "pulse",
                "activity",
                "contributors",
                "treemap",
                "example",
            ]
            only = await server._views_for_directory(
                get_source_session(),
                "",
                unavailable=frozenset({"overview", "pulse", "activity", "contributors", "treemap"}),
            )
            assert only[0]["id"] == "example" and "key" not in only[0]

    asyncio.run(check())
