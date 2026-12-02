"""Process and runtime boundaries of the cache-wide use lease."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import threading
import time
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from textwrap import dedent

import pytest

from metabrowser.cache.layout import migrate_layout, retain_cache_for_read
from metabrowser.cache.locks import CacheUseBusyError, exclusive_cache_lease
from metabrowser.home import ensure_home
from metabrowser.storage_lease import bound_cache_worker, cache_use_epoch, cache_use_scope
from tests.child_io import read_line

pytestmark = pytest.mark.skipif(os.name != "posix", reason="cache leases require POSIX storage")

_SPAWN_READER = dedent("""\
    import asyncio
    import sys
    from pathlib import Path
    from metabrowser.cache.layout import retain_cache_for_read
    from metabrowser.git import process

    home, git, cwd, gate = sys.argv[1:]
    process.git_executable = lambda: git

    async def reader():
        assert retain_cache_for_read(Path(home))
        child = await process.spawn_git_process(["cat-file", gate], cwd=Path(cwd),
                                                pass_fds=(int(gate),))
        print(child.pid, flush=True)
        await child.wait()

    asyncio.run(reader())
    """)


@pytest.fixture
def lease_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = ensure_home(tmp_path / "cache")
    monkeypatch.setenv("METABROWSER_CONFIG_DIR", str(tmp_path / "config"))
    with cache_use_scope():
        migrate_layout(home)
    return home


@contextmanager
def _exclusive(home: Path) -> Generator[None]:
    fd = os.open(home, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        with exclusive_cache_lease(home, root_fd=fd):
            yield
    finally:
        os.close(fd)


def _wait_for_release(home: Path) -> None:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        try:
            with _exclusive(home):
                return
        except CacheUseBusyError:
            time.sleep(0.01)
    pytest.fail("cache child exited without releasing its lease before the deadline")


@pytest.mark.parametrize("cache_dependent", [True, False])
def test_git_child_uses_the_lease_only_for_cached_git_data(
    lease_home: Path, tmp_path: Path, cache_dependent: bool
) -> None:
    # Replace the executable at the production spawn boundary with a child whose
    # lifetime the observing process controls, including after the owner is killed.
    git = tmp_path / "git-reader"
    git.write_text(f"#!{sys.executable}\nimport os, sys\nos.read(int(sys.argv[-1]), 1)\n")
    git.chmod(0o700)
    cwd = lease_home / "staging" if cache_dependent else tmp_path
    read_fd, write_fd = os.pipe()
    with (
        os.fdopen(read_fd, "rb") as gate_in,
        os.fdopen(write_fd, "wb"),
        subprocess.Popen(
            [
                sys.executable,
                "-c",
                _SPAWN_READER,
                str(lease_home),
                str(git),
                str(cwd),
                str(read_fd),
            ],
            pass_fds=(read_fd,),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        ) as owner,
    ):
        gate_in.close()
        try:
            pid = int(read_line(owner))
            owner.kill()
            owner.wait(timeout=5)
            os.kill(pid, 0)
            if cache_dependent:
                with pytest.raises(CacheUseBusyError), _exclusive(lease_home):
                    pass
            else:
                with _exclusive(lease_home):
                    pass
        finally:
            if owner.poll() is None:
                owner.kill()
    _wait_for_release(lease_home)


@pytest.mark.parametrize("opened_by_worker", [False, True], ids=["inherited", "opened-by-worker"])
def test_closing_a_runtime_leaves_a_slow_worker_lease_until_it_exits(
    lease_home: Path, opened_by_worker: bool
) -> None:
    working = threading.Event()
    close_scope = threading.Event()
    closed = threading.Event()
    cancelled = threading.Event()
    finish = threading.Event()
    workers: list[threading.Thread] = []

    def use_cache() -> None:
        if opened_by_worker:
            assert retain_cache_for_read(lease_home)
        working.set()
        finish.wait(timeout=10)
        assert (lease_home / "layout.yml").is_file()

    def runtime() -> None:
        with cache_use_scope():
            if not opened_by_worker:
                assert retain_cache_for_read(lease_home)
            worker = threading.Thread(
                target=bound_cache_worker(use_cache, cancel=cancelled.set), daemon=True
            )
            workers.append(worker)
            worker.start()
            close_scope.wait(timeout=10)
        closed.set()

    owner = threading.Thread(target=runtime, daemon=True)
    owner.start()
    try:
        assert working.wait(timeout=5)
        close_scope.set()
        assert closed.wait(timeout=5)
        assert cancelled.is_set()
        with pytest.raises(CacheUseBusyError), _exclusive(lease_home):
            pass
    finally:
        close_scope.set()
        finish.set()
        owner.join(timeout=5)
        for worker in workers:
            worker.join(timeout=5)
    with _exclusive(lease_home):
        pass


def test_detached_pdf_render_keeps_its_lease_through_cancellation_of_the_write(
    lease_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.pdf import preview, render_child
    from metabrowser.builtin_plugins.pdf.preview_isolation import Isolation
    from metabrowser.builtin_plugins.pdf.preview_store import AREA, PreviewStore

    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(lease_home))
    monkeypatch.setattr(preview, "renderer_version", lambda: "test-renderer")
    preview.reset_for_tests()
    png = render_child.PNG_SIGNATURE + b"test preview"
    finish_write = threading.Event()
    original_write = PreviewStore.write

    async def no_sandbox() -> None:
        return None

    async def content_id() -> str:
        return "test-pdf"

    async def source_bytes() -> bytes:
        return b"%PDF- test"

    async def run() -> None:
        loop = asyncio.get_running_loop()
        render_started = asyncio.Event()
        finish_render = asyncio.Event()
        write_started = asyncio.Event()

        async def render(_data: bytes, _isolation: Isolation) -> tuple[preview.PngFacts, bytes]:
            render_started.set()
            await finish_render.wait()
            return preview.PngFacts(1, 1, 1), png

        def write(store: PreviewStore, key: str, payload: bytes) -> bool:
            loop.call_soon_threadsafe(write_started.set)
            finish_write.wait(timeout=10)
            return original_write(store, key, payload)

        monkeypatch.setattr(preview.preview_isolation, "sandbox", no_sandbox)
        monkeypatch.setattr(preview, "render", render)
        monkeypatch.setattr(PreviewStore, "write", write)
        try:
            with cache_use_scope():
                source = preview.PreviewSource(True, content_id, source_bytes)
                viewer = asyncio.create_task(preview.preview_for(source))
                await asyncio.wait_for(render_started.wait(), timeout=5)
                viewer.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await viewer
            (render_task,) = preview._inflight.values()
            with pytest.raises(CacheUseBusyError), _exclusive(lease_home):
                pass
            finish_render.set()
            await asyncio.wait_for(write_started.wait(), timeout=5)
            render_task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await render_task
            with pytest.raises(CacheUseBusyError), _exclusive(lease_home):
                pass
        finally:
            finish_render.set()
            finish_write.set()

    try:
        asyncio.run(run())
        with _exclusive(lease_home):
            (kept,) = (lease_home / AREA).iterdir()
            assert kept.read_bytes() == png
    finally:
        preview.reset_for_tests()


def test_checkout_refreshes_memoized_paths_after_a_new_lease_epoch(
    lease_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.github import checkout
    from metabrowser.cache.urls import GitSource

    root = tmp_path / "checkout"
    record = lease_home / "sources" / "record"
    source = GitSource("https", "url", "https://github.com/test/project.git")

    def resolve(folder: Path, home: Path) -> checkout.CheckoutRepository:
        assert retain_cache_for_read(home)
        return checkout.CheckoutRepository(
            home,
            record.read_text(),
            "test",
            "project",
            source,
            folder,
            cache_epoch=cache_use_epoch(home),
        )

    monkeypatch.setattr(checkout, "_RESOLVED", {})
    monkeypatch.setattr(checkout, "_PULLS", {})
    monkeypatch.setattr(checkout, "_served_key", lambda _: (str(root), str(lease_home)))
    monkeypatch.setattr(checkout, "_resolve", resolve)
    record.write_text("original-source")
    with cache_use_scope():
        original = checkout.served_checkout(None)
        assert original is not None
        pulls = checkout.checkout_pulls(original)
        assert pulls.published.slug == "original-source"
    with _exclusive(lease_home):
        record.write_text("replacement-source")
    with cache_use_scope():
        # Another checkout in this runtime could already have opened the same cache.
        assert retain_cache_for_read(lease_home)
        current = checkout.served_checkout(None)
        assert current is not None
        assert checkout.checkout_pulls(current).published.slug == "replacement-source"
