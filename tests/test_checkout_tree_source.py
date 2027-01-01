"""Concurrent code views of one checkout own their revisions independently."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from metabrowser import server
from metabrowser.builtin_plugins.sqlite.database import subject_key
from metabrowser.checkout_revisions import CheckoutRevisions
from metabrowser.git import file_ages_service as ages_service
from metabrowser.git.content_routes import _git_ages_status
from metabrowser.git.tree_source import GitPath, GitRevisionSubject, GitRootIndexMemo, GitTreeSource
from metabrowser.mirror_refresh import InvalidSelectionError, SelectionNotFoundError
from metabrowser.source import (
    AttachedFilesystemSubject,
    attach_subject,
    get_source_session,
    source_for_read,
)
from metabrowser.view_routes import TreeSource
from tests.file_ages_git import kept_answer, settled
from tests.golden_harness import check_golden, run_metab
from tests.required_tools import needs_git
from tests.source_checkout_fixture import EDITED_README, admit_installed_git, build_checkout, git

pytestmark = [
    pytest.mark.skipif(os.name != "posix", reason="the fixture's Git environment is POSIX"),
    needs_git,
]


def test_golden_qualified_checkout_reads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    admit_installed_git(monkeypatch)
    checkout = build_checkout(tmp_path.resolve())
    original = git(checkout, "rev-parse", "refs/heads/feature")
    updated = git(checkout, "rev-parse", "refs/heads/topic")
    branch = "/api/file?tree_view=/tree/branch/feature/FEATURE.md"
    revision = f"/api/file?tree_view=/tree/rev/{original}/FEATURE.md"
    before = run_metab(["api", branch, "--root", str(checkout)])
    show = run_metab(["show", "/tree/branch/feature/FEATURE.md", "--root", str(checkout)])
    git(checkout, "update-ref", "refs/heads/feature", updated)
    after = run_metab(["api", branch, "--root", str(checkout)])
    fixed = run_metab(["api", revision, "--root", str(checkout)])
    check_golden(
        "cli-qualified-checkout-files.txt",
        "\n".join(
            (
                show.block("show /tree/branch/feature/FEATURE.md --root CHECKOUT"),
                *(
                    result.block(f"api '{route}' --root CHECKOUT")
                    for route, result in ((branch, before), (branch, after), (revision, fixed))
                ),
            )
        ),
    )


@pytest.mark.usefixtures("file_ages_git")
def test_qualified_ages_can_start_after_the_view_closes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    admit_installed_git(monkeypatch)
    root = build_checkout(tmp_path.resolve())

    async def read() -> None:
        checkout = CheckoutRevisions(root)
        service = ages_service.FileAgesService(max_reads=1)
        monkeypatch.setattr(ages_service, "_service", service)
        async with service._gate:  # pyright: ignore[reportPrivateUsage]
            async with checkout.open_tree_source(TreeSource("branch", "feature")) as subject:
                assert isinstance(subject, GitRevisionSubject)
                target, commit = subject.command_target, subject.commit_oid
                with source_for_read(subject):
                    status = await _git_ages_status(subject)  # pyright: ignore[reportPrivateUsage]
                    assert status.state == "dating"
            service.cancel(target, commit)
        await settled(service, target, commit)
        assert kept_answer(service, target, commit) is not None

    asyncio.run(read())


def test_each_tree_source_reads_its_own_checkout_revision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    admit_installed_git(monkeypatch)
    root = build_checkout(tmp_path.resolve())
    checkout = CheckoutRevisions(root)
    session = attach_subject(AttachedFilesystemSubject(root))
    starting_oid = git(root, "rev-parse", "feature")
    other_oid = git(root, "rev-parse", "topic")
    git(root, "branch", "team/reader", starting_oid)
    git(root, "tag", "team/reader", other_oid)
    git(root, "update-ref", "refs/pull/12/head", other_oid)

    async def read() -> None:
        named = TreeSource("branch", "team/reader")
        async with checkout.open_tree_source(named) as first:
            assert isinstance(first, GitRevisionSubject)
            assert (first.ref, first.commit_oid) == ("refs/heads/team/reader", starting_oid)
            with source_for_read(first):
                first_reader = subject_key()
            git(root, "update-ref", "refs/heads/team/reader", other_oid)
            for source, ref, oid in (
                (named, "refs/heads/team/reader", other_oid),
                (TreeSource("tag", "team/reader"), "refs/tags/team/reader", other_oid),
                (TreeSource("pull", "12"), "refs/pull/12/head", other_oid),
                (TreeSource("rev", starting_oid), None, starting_oid),
            ):
                async with checkout.open_tree_source(source) as current:
                    assert isinstance(current, GitRevisionSubject)
                    assert (current.ref, current.commit_oid) == (ref, oid)
                    assert get_source_session() is session
                    with source_for_read(current):
                        assert get_source_session().generation == session.generation
                        assert (subject_key() == first_reader) is (oid == starting_oid)
            async with checkout.open_tree_source(TreeSource("worktree")) as working:
                assert working.filesystem_root == root
                handle = working.content.resolve("README.md")
                assert handle is not None and handle.path is not None
                assert handle.path.read_text(encoding="utf-8") == EDITED_README
            # Closing the later views leaves this reader at the original branch tip.
            assert (
                await first.tree_source.read_blob(GitPath((b"FEATURE.md",)))
                == b"Only on feature.\n"
            )
        # Only a tag has this name. A branch URL must not open the tag.
        with pytest.raises(SelectionNotFoundError):
            async with checkout.open_tree_source(TreeSource("branch", "v1")):
                pytest.fail("opened a tag as a branch")
        assert get_source_session() is session and session.lease.held

    asyncio.run(read())


def test_invalid_tree_source_is_refused_before_repository_discovery(tmp_path: Path) -> None:
    async def read() -> None:
        with pytest.raises(InvalidSelectionError):
            async with CheckoutRevisions(tmp_path).open_tree_source(TreeSource("rev", "HEAD")):
                pytest.fail("opened revision syntax as an object ID")

    asyncio.run(read())


def test_root_index_memo_respects_lower_max_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    admit_installed_git(monkeypatch)
    root = build_checkout(tmp_path.resolve())
    checkout = CheckoutRevisions(root)

    async def read() -> None:
        memo = GitRootIndexMemo()
        async with checkout.open_tree_source(TreeSource("branch", "feature")) as subject:
            assert isinstance(subject, GitRevisionSubject)
            target = subject.command_target
            tree_oid = subject.tree_oid
        wide = GitTreeSource(target=target, root_tree_oid=tree_oid, max_files=100)
        wide.share_root_index(memo)
        narrow = GitTreeSource(target=target, root_tree_oid=tree_oid, max_files=1)
        # Register `late` before `wide.blob_index()` populates `memo` so `_blob_index_oid()`
        # exercises its shared-memo lookup path rather than an eager `share_root_index` cache hit.
        late = GitTreeSource(target=target, root_tree_oid=tree_oid, max_files=1)
        late.share_root_index(memo)
        assert late.cached_root_index is None
        try:
            wide_index = await wide.blob_index()
            assert wide_index is not None and len(wide_index.blobs) > 1
            narrow.share_root_index(memo)
            assert await narrow.blob_index() is None
            assert await late.blob_index() is None
        finally:
            await late.aclose()
            await narrow.aclose()
            await wide.aclose()

    asyncio.run(read())


def test_qualified_softschema_reads_do_not_leak_leases_or_cross_branches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    admit_installed_git(monkeypatch)
    root = tmp_path.resolve() / "softschema-checkout"
    root.mkdir()
    git(root, "init", "-q", "--initial-branch=main")
    (root / "README.md").write_text("# Root\n", encoding="utf-8")
    git(root, "add", "README.md")
    git(root, "commit", "-q", "-m", "initial")
    base = git(root, "rev-parse", "HEAD")

    # branch-a: SoftSchema collection with example:Item/v1
    git(root, "checkout", "-q", "-b", "branch-a", base)
    docs = root / "docs"
    docs.mkdir(exist_ok=True)
    (docs / "item.schema.json").write_text(
        '{"type":"object","x-softschema":{"contract":"example:Item/v1"}}\n',
        encoding="utf-8",
    )
    (docs / "items.yaml").write_text(
        "softschema: example:Item/v1\nname: alpha\n",
        encoding="utf-8",
    )
    git(root, "add", "docs")
    git(root, "commit", "-q", "-m", "add branch-a softschema")

    # branch-b: plain docs folder without SoftSchema
    git(root, "checkout", "-q", "-b", "branch-b", base)
    docs.mkdir(exist_ok=True)
    (docs / "plain.md").write_text("# Plain docs\n", encoding="utf-8")
    git(root, "add", "docs")
    git(root, "commit", "-q", "-m", "add branch-b plain docs")

    # branch-c: SoftSchema collection with example:Note/v1
    git(root, "checkout", "-q", "-b", "branch-c", base)
    docs.mkdir(exist_ok=True)
    (docs / "note.schema.json").write_text(
        '{"type":"object","x-softschema":{"contract":"example:Note/v1"}}\n',
        encoding="utf-8",
    )
    (docs / "notes.yaml").write_text(
        "softschema: example:Note/v1\nname: gamma\n",
        encoding="utf-8",
    )
    git(root, "add", "docs")
    git(root, "commit", "-q", "-m", "add branch-c softschema")
    git(root, "checkout", "-q", "main")

    wire = GitPath((b"docs",)).to_wire()
    server._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]
    try:
        with TestClient(server.app) as client:
            # Request 1 caches folder scope for branch-a; Request 2 must not hit 409 source_changed.
            file_a = client.get(
                "/api/file", params={"path": wire, "_mb_source": "/tree/branch/branch-a/"}
            )
            assert file_a.status_code == 200
            views_a = [
                v["id"] if isinstance(v, dict) else v for v in file_a.json().get("views", [])
            ]
            assert "table" in views_a, views_a

            # Branch-b has no SoftSchema collection and must not inherit branch-a's table offer.
            file_b = client.get(
                "/api/file", params={"path": wire, "_mb_source": "/tree/branch/branch-b/"}
            )
            assert file_b.status_code == 200
            views_b = [
                v["id"] if isinstance(v, dict) else v for v in file_b.json().get("views", [])
            ]
            assert "table" not in views_b, views_b

            # wait=0 starts a detached background scan that must survive response teardown.
            col_a0 = client.get(
                "/api/plugin/softschema/collection",
                params={"path": wire, "_mb_source": "/tree/branch/branch-a/"},
            )
            assert col_a0.status_code == 200
            col_a1 = client.get(
                "/api/plugin/softschema/collection",
                params={"path": wire, "wait": "1", "_mb_source": "/tree/branch/branch-a/"},
            )
            assert col_a1.status_code == 200
            assert col_a1.json()["state"] == "ready"

            tables_a = client.get(
                "/api/plugin/table/tables",
                params={"path": wire, "wait": "1", "_mb_source": "/tree/branch/branch-a/"},
            )
            assert tables_a.status_code == 200
            ids_a = [t["id"] for t in tables_a.json()["tables"]]
            assert any("Item" in tid for tid in ids_a), ids_a

            # Branch-c must return its own Note table, never branch-a's Item table.
            tables_c = client.get(
                "/api/plugin/table/tables",
                params={"path": wire, "wait": "1", "_mb_source": "/tree/branch/branch-c/"},
            )
            assert tables_c.status_code == 200
            ids_c = [t["id"] for t in tables_c.json()["tables"]]
            assert any("Note" in tid for tid in ids_c), ids_c
            assert not any("Item" in tid for tid in ids_c), ids_c
    finally:
        server._set_root_dir(Path.cwd())  # pyright: ignore[reportPrivateUsage]


def test_qualified_softschema_scans_survive_pin_switches_and_detached_worktree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.softschema import pinned_index
    from metabrowser.content_errors import SourceChangedError
    from metabrowser.directory_content import resolve_content_directory
    from metabrowser.source import AttachedFilesystemSubject, attach_subject, source_for_read
    from metabrowser.storage_lease import cache_use_scope

    admit_installed_git(monkeypatch)
    root = tmp_path.resolve() / "softschema-concurrent"
    root.mkdir()
    git(root, "init", "-q", "--initial-branch=main")
    (root / "README.md").write_text("# Root\n", encoding="utf-8")
    git(root, "add", "README.md")
    git(root, "commit", "-q", "-m", "initial")
    base = git(root, "rev-parse", "HEAD")

    git(root, "checkout", "-q", "-b", "branch-a", base)
    docs = root / "docs"
    docs.mkdir(exist_ok=True)
    (docs / "item.schema.json").write_text(
        '{"type":"object","x-softschema":{"contract":"example:Item/v1"}}\n',
        encoding="utf-8",
    )
    (docs / "items.yaml").write_text(
        "softschema: example:Item/v1\nname: alpha\n",
        encoding="utf-8",
    )
    git(root, "add", "docs")
    git(root, "commit", "-q", "-m", "add branch-a")

    git(root, "checkout", "-q", "-b", "branch-c", base)
    docs.mkdir(exist_ok=True)
    (docs / "note.schema.json").write_text(
        '{"type":"object","x-softschema":{"contract":"example:Note/v1"}}\n',
        encoding="utf-8",
    )
    (docs / "notes.yaml").write_text(
        "softschema: example:Note/v1\nname: gamma\n",
        encoding="utf-8",
    )
    git(root, "add", "docs")
    git(root, "commit", "-q", "-m", "add branch-c")
    git(root, "checkout", "-q", "main")

    wire = GitPath((b"docs",)).to_wire()
    checkout = CheckoutRevisions(root)

    async def run() -> None:
        # K1a: A default-pin generation change and new-generation request must not cancel
        # an in-flight qualified SoftSchema scan or roll `_state` backwards.
        pinned_index._reset()  # pyright: ignore[reportPrivateUsage]
        entered = asyncio.Event()
        release = asyncio.Event()
        original_scan = pinned_index.scan_pinned_collection

        async def gated_scan(scan_root: object, *args: object, **kwargs: object) -> object:
            entered.set()
            await release.wait()
            return await original_scan(scan_root, *args, **kwargs)  # type: ignore[arg-type]

        monkeypatch.setattr(pinned_index, "scan_pinned_collection", gated_scan)
        attach_subject(AttachedFilesystemSubject(root))
        async with checkout.open_tree_source(TreeSource("branch", "branch-a")) as subj_a:
            with source_for_read(subj_a):
                folder_a = await resolve_content_directory(wire)
                assert folder_a is not None
                qual_task = asyncio.create_task(pinned_index.open_pinned(folder_a, wait=True))
                await asyncio.wait_for(entered.wait(), 5)
                # Switch default process pin to bump generation, and run a new-generation offer.
                attach_subject(AttachedFilesystemSubject(root))
                async with checkout.open_tree_source(TreeSource("branch", "branch-c")) as subj_c:
                    with source_for_read(subj_c):
                        folder_c = await resolve_content_directory(wire)
                        assert folder_c is not None
                        assert await pinned_index.offers_pinned(folder_c) is True
                release.set()
                source_a = await qual_task
                assert any("Item" in t.id for t in source_a.tables())

        # K1b: A qualified read joining an in-flight process-pin scan on the same commit must
        # retry detached rather than returning 409 source_changed when the default pin switches.
        pinned_index._reset()  # pyright: ignore[reportPrivateUsage]
        pin_entered = asyncio.Event()
        pin_release = asyncio.Event()
        first_call = True

        async def pin_gated_scan(scan_root: object, *args: object, **kwargs: object) -> object:
            nonlocal first_call
            if first_call:
                first_call = False
                pin_entered.set()
                await pin_release.wait()
            return await original_scan(scan_root, *args, **kwargs)  # type: ignore[arg-type]

        monkeypatch.setattr(pinned_index, "scan_pinned_collection", pin_gated_scan)
        async with checkout.open_tree_source(TreeSource("branch", "branch-a")) as pin_subj:
            attach_subject(pin_subj)
            pin_folder = await resolve_content_directory(wire)
            assert pin_folder is not None
            pin_task = asyncio.create_task(pinned_index.open_pinned(pin_folder, wait=True))
            await asyncio.wait_for(pin_entered.wait(), 5)
            async with checkout.open_tree_source(TreeSource("branch", "branch-a")) as qual_subj:
                with source_for_read(qual_subj):
                    qual_folder = await resolve_content_directory(wire)
                    assert qual_folder is not None
                    joined = asyncio.create_task(pinned_index.open_pinned(qual_folder, wait=True))
                    await asyncio.sleep(0)
                    # Switch the process pin while both requests await the process-pin scan.
                    attach_subject(AttachedFilesystemSubject(root))
                    pin_release.set()
                    with pytest.raises(SourceChangedError):
                        await pin_task
                    recovered = await joined
                    assert any("Item" in t.id for t in recovered.tables())

        # K2: Closing the owning CacheUseScope cancels in-flight detached scans cleanly.
        pinned_index._reset()  # pyright: ignore[reportPrivateUsage]
        scope_entered = asyncio.Event()
        scope_never = asyncio.Event()

        async def scope_gated_scan(scan_root: object, *args: object, **kwargs: object) -> object:
            scope_entered.set()
            await scope_never.wait()
            return await original_scan(scan_root, *args, **kwargs)  # type: ignore[arg-type]

        monkeypatch.setattr(pinned_index, "scan_pinned_collection", scope_gated_scan)
        with cache_use_scope():
            async with checkout.open_tree_source(TreeSource("branch", "branch-a")) as scope_subj:
                with source_for_read(scope_subj):
                    scope_folder = await resolve_content_directory(wire)
                    assert scope_folder is not None
                    await pinned_index.open_pinned(scope_folder, wait=False)
                    await asyncio.wait_for(scope_entered.wait(), 5)
                    state = pinned_index._state  # pyright: ignore[reportPrivateUsage]
                    assert state is not None and len(state.scans) == 1
                    (bg_task,) = tuple(state.scans.values())
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(bg_task, 5)
        assert bg_task.cancelled()

        # K3: Request-scoped AttachedFilesystemSubject handles detach cleanly across teardown.
        worktree_subject = AttachedFilesystemSubject(root)
        with source_for_read(worktree_subject):
            wt_dir = await resolve_content_directory("")
            assert wt_dir is not None
            ctx = wt_dir.detached()
            detached_dir = await ctx.__aenter__()
        try:
            listing = await detached_dir.list_entries(max_entries=10)
            assert any(entry.name == b"README.md" for entry in listing.entries)
        finally:
            await ctx.__aexit__(None, None, None)
        pinned_index._reset()  # pyright: ignore[reportPrivateUsage]

    asyncio.run(run())
