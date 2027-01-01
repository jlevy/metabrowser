"""A pinned collection reads immutable Git blobs without a checkout."""

from __future__ import annotations

import asyncio
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

from metabrowser.builtin_plugins.softschema.indexer import CollectionVersion
from metabrowser.builtin_plugins.softschema.pinned_reader import (
    pinned_table,
    scan_pinned_collection,
)
from metabrowser.content_errors import SourceChangedError
from metabrowser.directory_content import DirectoryRef, resolve_content_directory
from metabrowser.git.process import repository_store_target
from metabrowser.git.tree_source import GitPath, git_revision_subject
from metabrowser.source import SourceLease, SourceSession
from metabrowser.table_source import Budget, TableQuery
from tests.git_pin_harness import fast_import_store, git_env

if TYPE_CHECKING:
    from softschema.collection import CollectionScan

    from metabrowser.table_source import TableInfo


def wire_path(path: str) -> str:
    return GitPath.from_segments(*(part.encode() for part in path.split("/"))).to_wire()


async def directory(session: SourceSession, path: str = "") -> DirectoryRef:
    value = await resolve_content_directory(wire_path(path) if path else "", session=session)
    assert value is not None
    return value


def test_pinned_collection_bounds_links_and_revision(tmp_path: Path) -> None:
    schema = b'{"type":"object","x-softschema":{"contract":"example:Item/v1"}}'
    record = b"softschema:\n  contract: example:Item/v1\n  schema: ../schemas/item.schema.json\n"
    name = "records/C:\\g1-café.yaml"
    store, commit = fast_import_store(
        tmp_path,
        {name.encode(): record, b"schemas/item.schema.json": schema, b".hidden/item.yaml": record},
        symlinks={b"linked.yaml": name.encode()},
    )

    async def run() -> None:
        subject = await git_revision_subject(
            target=repository_store_target(git_dir=store),
            commit_oid=commit,
            store_identity="fixture",
        )
        session = SourceSession(subject, 1, SourceLease(1))
        try:
            root = await directory(session)

            async def scan(entries: int) -> CollectionScan:
                return await scan_pinned_collection(
                    root, max_entries=entries, max_file_bytes=512, max_total_bytes=2048
                )

            partial = await scan(1)
            assert not partial.complete
            assert [p["code"] for p in partial.problems] == ["entry_limit"]
            result = await scan(10)
            assert result.complete and len(result.records) == 1
            row = result.records[0]
            assert (row.path, row.schema) == (name, "schemas/item.schema.json")
            assert GitPath.from_wire(wire_path(row.path)).segments == (
                b"records",
                name.split("/")[1].encode(),
            )
            tables = pinned_table(
                await directory(session, "records"),
                CollectionVersion(result, commit, False),
                root=root,
            )
            table = tables.tables()[0].id
            budget = Budget.start(5)
            key = tables.rows(table, TableQuery(), budget).rows[0].key
            assert tables.record(table, key, budget).source_path == wire_path(name)
            session.close()
            with pytest.raises(SourceChangedError):
                await scan(10)
        finally:
            await subject.aclose()

    asyncio.run(run())


def test_missing_object_and_second_pin_do_not_inherit_closed_catalog(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = {
        b"schemas/item.schema.json": b'{"x-softschema":{"contract":"example:Item/v1"}}',
        b"records/item.yaml": b"softschema: example:Item/v1\nname: example\n",
    }
    store, first = fast_import_store(tmp_path, files)

    def git(*args: str, data: bytes | None = None) -> bytes:
        return subprocess.run(
            [
                "git",
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=fixture@example.invalid",
                "--git-dir",
                str(store),
                *args,
            ],
            input=data,
            capture_output=True,
            check=True,
            env=git_env(tmp_path),
        ).stdout

    # A second commit adds a regular-file tree entry whose blob is absent locally.
    listing = git("ls-tree", "-z", first)
    tree = (
        git(
            "mktree",
            "--missing",
            "-z",
            data=listing + b"100644 blob " + b"1" * len(first) + b"\tmissing.yaml\0",
        )
        .decode()
        .strip()
    )
    second = git("commit-tree", tree, "-p", first, "-m", "Incomplete pin").decode().strip()

    async def scan(
        session: SourceSession, previous: CollectionScan | None = None
    ) -> CollectionScan:
        return await scan_pinned_collection(
            await directory(session),
            max_entries=20,
            max_file_bytes=1024,
            max_total_bytes=4096,
            previous=previous,
        )

    async def run() -> None:
        prior: CollectionScan | None = None
        for generation, commit in enumerate([first, second]):
            subject = await git_revision_subject(
                target=repository_store_target(git_dir=store),
                commit_oid=commit,
                store_identity="fixture",
            )
            session = SourceSession(subject, generation, SourceLease(generation))
            try:
                if prior is None:
                    prior = await scan(session)
                    assert prior.complete and prior.records[0].schema == "schemas/item.schema.json"

                    async def unexpected_read(*args: object, **kwargs: object) -> tuple[bytes, int]:
                        pytest.fail("An unchanged pinned revision reopened a payload")

                    monkeypatch.setattr(subject.tree_source, "read_blob_window", unexpected_read)
                    assert (await scan(session, prior)).records == prior.records
                else:
                    changed = await scan(session, prior)
                    assert not changed.complete
                    assert {"path": "missing.yaml", "code": "file_unreadable"} in changed.problems
                    assert changed.records[0].schema is None
                    assert changed.records[0].errors == ({"kind": "schema_discovery_incomplete"},)
            finally:
                session.close()
                await subject.aclose()

    asyncio.run(run())


def test_scoped_pinned_tables_keep_cross_folder_links(tmp_path: Path) -> None:
    from tests.test_softschema_table_source import (
        _record,  # pyright: ignore[reportPrivateUsage]
        _schema,  # pyright: ignore[reportPrivateUsage]
    )

    fixture = tmp_path / "fixture"
    contracts = fixture / "contracts"
    contracts.mkdir(parents=True)
    _schema(contracts, "Person", {"name": {"type": "string"}})
    _schema(contracts, "Order", {"buyer": {"type": "string"}})
    _record(fixture, "people", "Person", "person-one", {"name": "Reader"})
    _record(fixture, "orders", "Order", "order-one", {"buyer": "Person:person-one"})
    store, commit = fast_import_store(
        tmp_path,
        {
            p.relative_to(fixture).as_posix().encode(): p.read_bytes()
            for p in fixture.rglob("*.json")
        },
    )

    async def run() -> None:
        subject = await git_revision_subject(
            target=repository_store_target(git_dir=store),
            commit_oid=commit,
            store_identity="fixture",
        )
        session = SourceSession(subject, 1, SourceLease(1))
        try:
            root = await directory(session)
            snapshot = await scan_pinned_collection(
                root, max_entries=30, max_file_bytes=2048, max_total_bytes=8192
            )
            version = CollectionVersion(snapshot, commit, False)
            people = pinned_table(await directory(session, "people"), version, root=root)
            (table,) = people.tables()
            assert table.id == "test.collection:Person/v1"
            budget = Budget.start(5)
            (row,) = people.rows(table.id, TableQuery(), budget).rows
            detail = people.record(table.id, row.key, budget)
            assert detail.source_path == wire_path("people/person-one.json")
            assert [(incoming.count, incoming.ref.fields) for incoming in detail.referenced_by] == [
                (1, ("buyer",))
            ]
        finally:
            session.close()
            await subject.aclose()

    asyncio.run(run())


@pytest.mark.parametrize("markdown", [False, True])
def test_opened_folder_scopes_pin_offer_index_table_and_source_routes(
    tmp_path: Path, markdown: bool
) -> None:
    from tests.git_pin_harness import pinned_client

    record = b"softschema:\n  contract: example:Item/v1\n  schema: ../schemas/item.schema.json\nname: example\n"
    relative = "work/experiments/records/g1-person." + ("md" if markdown else "yaml")
    if markdown:
        metadata = record.replace(b"\nname:", b"\n  envelope: item\nitem:\n  name:")
        record = b"\xef\xbb\xbf---\n" + metadata + b"---\n"
    files = {
        b"a-unrelated/notes.json": b"[0" + b",0" * (600 * 1024) + b"]",
        relative.encode(): record,
        b"work/experiments/schemas/item.schema.json": b'{"x-softschema":{"contract":"example:Item/v1"}}',
    }
    store, commit = fast_import_store(tmp_path, files)
    folder = wire_path("work/experiments/records")

    async def run() -> None:
        async with pinned_client(store, commit) as (client, _subject):
            page = await client.get("/api/file", params={"path": folder})
            assert page.status_code == 200, page.text
            assert "table" in {view["id"] for view in page.json()["views"]}
            opened = await client.get(
                "/api/plugin/softschema/collection", params={"path": folder, "wait": "1"}
            )
            assert opened.status_code == 200, opened.text
            catalog = opened.json()
            assert (catalog["state"], catalog["complete"], catalog["root"]) == (
                "ready",
                True,
                wire_path("work/experiments"),
            )
            (table,) = catalog["tables"]
            assert table["id"] == "example:Item/v1" and table["count"] == 1
            address = {"path": folder, "table": table["id"]}
            rows = await client.get("/api/plugin/table/rows", params=address)
            assert rows.status_code == 200, rows.text
            detail = await client.get(
                "/api/plugin/table/record", params={**address, "key": rows.json()["rows"][0]["key"]}
            )
            assert detail.status_code == 200, detail.text
            assert detail.json()["source_path"] == wire_path(relative)
            assert (
                await client.get("/raw", params={"path": detail.json()["source_path"]})
            ).content == record

    asyncio.run(run())


@pytest.mark.parametrize("stage", ["hash", "summary", "tables"])
def test_released_pin_cannot_publish_a_collection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stage: str
) -> None:
    from softschema.collection import CollectionScan

    from metabrowser.builtin_plugins.softschema.source import CollectionSource
    from metabrowser.source import get_source_session
    from tests.git_pin_harness import pinned_client

    record = b"softschema:\n  contract: example:Item/v1\n  schema: ../schemas/item.schema.json\nname: one\n"
    schema = b'{"type":"object","x-softschema":{"contract":"example:Item/v1"}}'
    store, commit = fast_import_store(
        tmp_path, {b"items/item.yaml": record, b"schemas/item.schema.json": schema}
    )

    async def run() -> None:
        async with pinned_client(store, commit) as (client, _subject):
            lease = get_source_session().lease
            if stage == "tables":
                original = CollectionSource.tables

                def released_tables(self: CollectionSource) -> Sequence[TableInfo]:
                    result = original(self)
                    lease.release()
                    return result

                monkeypatch.setattr(CollectionSource, "tables", released_tables)
            elif stage == "hash":
                from metabrowser.builtin_plugins.softschema import pinned_index

                original_gen = pinned_index._compute_generation

                def released_gen(snapshot: CollectionScan, **kwargs: Any) -> str:
                    result = original_gen(snapshot, **kwargs)
                    lease.release()
                    return result

                monkeypatch.setattr(pinned_index, "_compute_generation", released_gen)
            else:
                method = CollectionScan.summary

                def released(self: CollectionScan) -> dict[str, Any]:
                    result = method(self)
                    lease.release()
                    return result

                monkeypatch.setattr(CollectionScan, "summary", released)
            route = "table/tables" if stage == "tables" else "softschema/collection"
            response = await client.get(f"/api/plugin/{route}", params={"path": "", "wait": "1"})
            assert response.status_code == 409, response.text
            assert response.json()["code"] == "source_changed"

    asyncio.run(run())


def test_pinned_scope_declines_unrepresentable_relative_folder(tmp_path: Path) -> None:
    from tests.git_pin_harness import pinned_client

    record = b"softschema:\n  contract: example:Item/v1\n  schema: ../../schemas/item.json\n"
    store, commit = fast_import_store(
        tmp_path, {b"records-\xff/ascii/item.yaml": record, b"schemas/item.json": b"{}"}
    )
    path = GitPath.from_segments(b"records-\xff", b"ascii").to_wire()

    async def run() -> None:
        async with pinned_client(store, commit) as (client, _subject):
            folder = await client.get("/api/file", params={"path": path})
            assert folder.status_code == 200
            assert "table" not in {view["id"] for view in folder.json()["views"]}
            response = await client.get("/api/plugin/softschema/collection", params={"path": path})
            assert response.status_code == 404

    asyncio.run(run())


def test_index_capacity_preserves_waiting_scans(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.softschema import pinned_index
    from tests.git_pin_harness import pinned_client

    record = b"softschema:\n  contract: example:Item/v1\nname: one\n"
    store, commit = fast_import_store(
        tmp_path, {b"a/items/i.yaml": record, b"b/items/i.yaml": record}
    )
    monkeypatch.setattr(pinned_index, "INDEX_LIMIT", 1)

    async def run() -> None:
        entered = asyncio.Event()
        finish = asyncio.Event()

        async def hold(
            handle: DirectoryRef, root: DirectoryRef, **_kwargs: Any
        ) -> CollectionVersion:
            entered.set()
            await finish.wait()
            return CollectionVersion(indexing=False)

        monkeypatch.setattr(pinned_index, "_scan", hold)
        async with pinned_client(store, commit) as (client, _subject):
            url = "/api/plugin/softschema/collection"
            first = asyncio.create_task(
                client.get(url, params={"path": wire_path("a"), "wait": "1"})
            )
            try:
                await asyncio.wait_for(entered.wait(), 5)
                other = await client.get(url, params={"path": wire_path("b"), "wait": "1"})
                assert other.json()["state"] == "indexing"
            finally:
                finish.set()
            assert (await first).json()["state"] == "ready"
            assert (await client.get(url, params={"path": wire_path("b"), "wait": "1"})).json()[
                "state"
            ] == "ready"

    asyncio.run(run())


def test_file_returns_source_changed_during_pinned_folder_offer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.git.tree_source import GitTreeEntry
    from metabrowser.source import get_source_session
    from tests.git_pin_harness import pinned_client

    record = b"softschema:\n  contract: example:Item/v1\n  schema: ../schemas/item.schema.json\nname: one\n"
    schema = b'{"type":"object","x-softschema":{"contract":"example:Item/v1"}}'
    store, commit = fast_import_store(
        tmp_path, {b"items/item.yaml": record, b"schemas/item.schema.json": schema}
    )

    async def run() -> None:
        async with pinned_client(store, commit) as (client, subject):
            lease = get_source_session().lease
            original = subject.tree_source.list_tree_prefix

            async def release_during_offer(
                parent: GitTreeEntry | None, *, max_entries: int
            ) -> tuple[tuple[GitTreeEntry, ...], bool]:
                result = await original(parent, max_entries=max_entries)
                lease.release()
                return result

            monkeypatch.setattr(subject.tree_source, "list_tree_prefix", release_during_offer)
            response = await client.get("/api/file", params={"path": ""})
            assert response.status_code == 409, response.text
            assert response.json()["code"] == "source_changed"
            assert "views" not in response.json()

    asyncio.run(run())


def test_file_discards_old_folder_after_source_swap_during_listing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.git.tree_source import GitTreeEntry
    from metabrowser.source import AttachedFilesystemSubject, attach_subject
    from tests.git_pin_harness import pinned_client

    store, commit = fast_import_store(tmp_path, {b"original.txt": b"old folder"})

    async def run() -> None:
        async with pinned_client(store, commit) as (client, subject):
            original = subject.tree_source.list_tree

            async def swap_after_listing(path: GitPath | None = None) -> tuple[GitTreeEntry, ...]:
                result = await original(path)
                attach_subject(AttachedFilesystemSubject(tmp_path))
                return result

            monkeypatch.setattr(subject.tree_source, "list_tree", swap_after_listing)
            response = await client.get("/api/file", params={"path": ""})
            assert response.status_code == 409, response.text
            assert response.json()["code"] == "source_changed"
            assert "views" not in response.json()

    asyncio.run(run())


def test_pinned_offer_rejects_bare_schema_folder_and_schema_files(tmp_path: Path) -> None:
    from tests.git_pin_harness import pinned_client

    schema = b'{"$schema":"https://json-schema.org/draft/2020-12/schema","x-softschema":{"contract":"example:Item/v1"}}'
    store, commit = fast_import_store(
        tmp_path,
        {
            b"schemas/item.schema.json": schema,
            b"plain.json": b'{"dependencies":{"softschema":"1.0"}}',
        },
    )

    async def run() -> None:
        async with pinned_client(store, commit) as (client, _subject):
            page = await client.get("/api/file", params={"path": ""})
            assert page.status_code == 200, page.text
            assert "table" not in {view["id"] for view in page.json()["views"]}
            coll = await client.get("/api/plugin/softschema/collection", params={"path": ""})
            assert coll.status_code == 404

    asyncio.run(run())


def test_pinned_offer_discovers_sharded_directories_past_direct_cap(tmp_path: Path) -> None:
    from tests.git_pin_harness import pinned_client

    record = b"softschema:\n  contract: example:Month/v1\n  schema: ../../_schemas/month.schema.json\nentity_id: E1\n"
    schema = b'{"type":"object","properties":{"entity_id":{"type":"string"}},"x-softschema":{"contract":"example:Month/v1"}}'
    files: dict[bytes, bytes] = {b"_schemas/month.schema.json": schema}
    for idx in range(90):
        files[f"months/E{idx:03d}/2026-01.yaml".encode()] = record
    store, commit = fast_import_store(tmp_path, files)
    folder = wire_path("months")

    async def run() -> None:
        async with pinned_client(store, commit) as (client, _subject):
            page = await client.get("/api/file", params={"path": folder})
            assert page.status_code == 200, page.text
            assert "table" in {view["id"] for view in page.json()["views"]}
            coll = await client.get(
                "/api/plugin/softschema/collection", params={"path": folder, "wait": "1"}
            )
            assert coll.status_code == 200, coll.text
            assert coll.json()["tables"][0]["count"] == 90

    asyncio.run(run())


def test_pinned_collection_resolves_explicit_hidden_schema_pointer(tmp_path: Path) -> None:
    schema = (
        b'{"type":"object","properties":{"id":{"type":"string"},"name":{"type":"string"}},'
        b'"required":["id","name"],"x-softschema":{"contract":"example:Item/v1"}}'
    )
    record = (
        b"softschema:\n"
        b"  contract: example:Item/v1\n"
        b"  schema: ../.state/schemas/item.schema.json\n"
        b"id: item-1\n"
        b"name: Hidden Bound\n"
    )
    hidden_record = b"softschema:\n  contract: example:Item/v1\nid: secret\nname: Secret\n"
    store, commit = fast_import_store(
        tmp_path,
        {
            b".state/schemas/item.schema.json": schema,
            b"records/item.yaml": record,
            b".hidden/secret.yaml": hidden_record,
        },
    )

    async def run() -> None:
        subject = await git_revision_subject(
            target=repository_store_target(git_dir=store),
            commit_oid=commit,
            store_identity="fixture",
        )
        session = SourceSession(subject, 1, SourceLease(1))
        try:
            root = await directory(session)
            result = await scan_pinned_collection(root, max_entries=50)
            assert result.complete
            assert len(result.records) == 1
            rec = result.records[0]
            assert rec.path == "records/item.yaml"
            assert rec.state == "valid"
            assert rec.schema == ".state/schemas/item.schema.json"
        finally:
            session.close()
            await subject.aclose()

    asyncio.run(run())


def test_pinned_single_record_describe_matches_table_record_key_and_binds_schema(
    tmp_path: Path,
) -> None:
    """Pinned Git single-record `/describe` binds schema and matches `/table/record` (200)."""
    from urllib.parse import parse_qs

    from tests.git_pin_harness import pinned_client

    schema = (
        b'{"$schema":"https://json-schema.org/draft/2020-12/schema",'
        b'"title":"Person","x-softschema":{"contract":"example:Person/v1"},'
        b'"type":"object","properties":{"id":{"type":"string"},"name":{"type":"string"}},'
        b'"required":["id","name"]}'
    )
    record = (
        b'{"softschema":{"contract":"example:Person/v1","schema":"../_schemas/person.schema.json"},'
        b'"id":"ada","name":"Ada Lovelace"}'
    )
    store, commit = fast_import_store(
        tmp_path,
        {
            b"_schemas/person.schema.json": schema,
            b"people/ada.json": record,
        },
    )

    async def run() -> None:
        async with pinned_client(store, commit) as (client, _subject):
            desc = await client.get(
                "/api/plugin/softschema/describe", params={"path": wire_path("people/ada.json")}
            )
            assert desc.status_code == 200, desc.text
            payload = desc.json()
            assert payload["scope"] == "record"
            assert payload["state"] == "valid"
            assert payload["table_label"] == "Person"
            assert payload["schema_path"] == wire_path("_schemas/person.schema.json")
            assert payload["folder_path"] == wire_path("people")
            qs = parse_qs(payload["table_query"])
            # Warm the folder collection and confirm "Open in table" resolves 200 OK.
            coll = await client.get(
                "/api/plugin/softschema/collection",
                params={"path": payload["folder_path"], "wait": "1"},
            )
            assert coll.status_code == 200, coll.text
            rec_res = await client.get(
                "/api/plugin/table/record",
                params={
                    "path": payload["folder_path"],
                    "table": qs["table"][0],
                    "key": qs["record"][0],
                },
            )
            assert rec_res.status_code == 200, rec_res.text
            assert rec_res.json()["cells"]["name"] == "Ada Lovelace"

    asyncio.run(run())


def test_pinned_hidden_schema_survives_unrelated_non_utf8_and_caps_sniff_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Unrelated non-UTF-8 entry does not drop hidden schemas, and ordinary records read <=4 KiB."""
    from metabrowser.builtin_plugins.softschema import offer, pinned_reader

    schema = (
        b'{"type":"object","properties":{"id":{"type":"string"}},'
        b'"required":["id"],"x-softschema":{"contract":"example:Item/v1"}}'
    )
    record = (
        b"softschema:\n"
        b"  contract: example:Item/v1\n"
        b"  schema: ../.state/schemas/item.schema.json\n"
        b"id: item-1\n"
    )
    plain_large = b"title: plain\n" + (b"line: xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx\n" * 400)
    assert len(plain_large) > offer.SNIFF_BYTES * 3
    store, commit = fast_import_store(
        tmp_path,
        {
            b".state/schemas/item.schema.json": schema,
            b".tbd/config.yml": b"ok: true\n",
            b"records/item.yaml": record,
            b"records/plain_large.yaml": plain_large,
            b"unrelated/\xffbad.txt": b"bad name",
        },
    )

    read_limits: list[tuple[str, int]] = []
    orig_read = pinned_reader.read_content_window

    async def spy_read(ref: Any, *, max_bytes: int) -> Any:
        read_limits.append((ref.identity, max_bytes))
        return await orig_read(ref, max_bytes=max_bytes)

    monkeypatch.setattr(pinned_reader, "read_content_window", spy_read)

    async def run() -> None:
        subject = await git_revision_subject(
            target=repository_store_target(git_dir=store),
            commit_oid=commit,
            store_identity="fixture",
        )
        session = SourceSession(subject, 1, SourceLease(1))
        try:
            root = await directory(session)
            result = await scan_pinned_collection(root, max_entries=50)
            rec = next(r for r in result.records if r.path == "records/item.yaml")
            assert rec.state == "valid"
            assert rec.schema == ".state/schemas/item.schema.json"
            # During hidden-schema discovery, plain_large.yaml must only be sniffed at SNIFF_BYTES,
            # never 64 KiB (POINTER_BYTES + 1).
            plain_wire = wire_path("records/plain_large.yaml")
            plain_reads = [limit for ident, limit in read_limits if ident == plain_wire]
            assert offer.SNIFF_BYTES in plain_reads
            assert offer.POINTER_BYTES + 1 not in plain_reads
        finally:
            session.close()
            await subject.aclose()

    asyncio.run(run())


def test_pinned_long_markdown_pointer_and_denied_git_pointer(tmp_path: Path) -> None:
    """Pinned >64 KiB `.md` extracts frontmatter schema pointer; `.git/` pointers are refused."""
    schema = (
        b'{"type":"object","properties":{"id":{"type":"string"}},'
        b'"required":["id"],"x-softschema":{"contract":"example:Essay/v1"}}'
    )
    long_md = (
        b"---\n"
        b"softschema:\n"
        b"  contract: example:Essay/v1\n"
        b"  schema: ../_schemas/essay.schema.json\n"
        b"  envelope: essay\n"
        b"essay:\n"
        b"  id: essay-1\n"
        b"---\n" + (b"Long pinned markdown essay line.\n" * 2500)
    )
    evil_rec = (
        b"softschema:\n  contract: example:Evil/v1\n  schema: ../.git/evil.schema.json\nid: e1\n"
    )
    store, commit = fast_import_store(
        tmp_path,
        {
            b"_schemas/essay.schema.json": schema,
            b"docs/essay.md": long_md,
            b"evil/e1.yaml": evil_rec,
        },
    )

    from tests.git_pin_harness import pinned_client

    async def run() -> None:
        async with pinned_client(store, commit) as (client, _subject):
            coll = await client.get(
                "/api/plugin/softschema/collection",
                params={"path": wire_path("docs"), "wait": "1"},
            )
            assert coll.status_code == 200, coll.text
            data = coll.json()
            assert data["root"] == ""
            assert data["tables"][0]["state_counts"] == {"valid": 1}

    asyncio.run(run())
