"""The page waits for a clear longer than the clear waits for anything.

``Reset saved data`` posts one clear, which every surface's button joins, and the page
stops waiting for it at ``SAVED_DATA_CLEAR_TIMEOUT_MS``. The server's clear waits for
this process's own uses of the store's databases to end, and for the store's
maintenance lock, and all of that ends by one time: as long after the clear began as
:class:`~metabrowser.cache.local_sqlite.DirLock` waits when it is not told otherwise.
It answers when it has what it waited for or at that time. Were the page's deadline the
shorter, a clear that waited its turn behind a slow holder would be reported as failed
and then happen all the same.

The two numbers are written in two languages, so nothing but this holds them together.

The last tests are of what a clear leaves when others do not wait for it: a writer that
comes while it removes the store, and a payload that stops it halfway.
"""

from __future__ import annotations

import contextlib
import errno
import inspect
import os
import re
import shutil
import sqlite3
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

import metabrowser
from metabrowser.builtin_plugins.github import (
    activity,
    pull_catalog,
    pull_list,
    pull_record,
    pull_timeline,
)
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_record import PullRefreshStamp, clear_pulls
from metabrowser.cache import local_sqlite
from metabrowser.cache.local_sqlite import (
    DIR_LOCK_TIMEOUT_S,
    LOCAL_SQLITE_POOL,
    SLOT_WAIT_S,
    DirLock,
    PoolCloseTimeoutError,
)
from metabrowser.cache.paths import source_pulls_birth
from metabrowser.storage_lease import bound_cache_worker
from tests.cache_home_fixture import (
    FixtureSource,
    _stage_and_publish_source,  # pyright: ignore[reportPrivateUsage]
    build_empty_home,
)
from tests.github_pull_fixture import CANONICAL, FETCHED_AT, generated_item, seed_catalog
from tests.provider_store_support import (
    leases_released,  # noqa: F401  # pyright: ignore[reportUnusedImport]
)

_SHELL = Path(metabrowser.__file__).parent / "static" / "plugin-sdk-views.js"
_DEADLINE = re.compile(r"^ *const SAVED_DATA_CLEAR_TIMEOUT_MS = ([0-9][0-9_]*);$", re.MULTILINE)


def _page_deadline_ms() -> int:
    """How long the page waits for a clear, as its source says it."""

    found: list[str] = _DEADLINE.findall(_SHELL.read_text(encoding="utf-8"))
    assert len(found) == 1, (
        "SAVED_DATA_CLEAR_TIMEOUT_MS is no longer one whole number of milliseconds in "
        f"{_SHELL.name}, so nothing compares it with the wait for the cache's lock"
    )
    return int(found[0].replace("_", ""))


@pytest.fixture
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ListedRepository:
    """A repository whose store holds a catalog of one pull request."""

    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    home = tmp_path / "home"
    source = FixtureSource("https", CANONICAL)
    build_empty_home(home)
    _stage_and_publish_source(home, source, opened=False)
    listed = ListedRepository(home, source.slug, "octo", "demo")
    seed_catalog(listed, [generated_item(1)])
    return listed


class _Clock:
    """A clock for a clear alone, which moves on whenever it is read or waited by."""

    def __init__(self) -> None:
        self.now = 1000.0

    def monotonic(self) -> float:
        self.now += 2.0
        return self.now


@pytest.mark.usefixtures("leases_released")
def test_the_page_outwaits_everything_a_clear_waits_for(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every wait of a clear ends by one time, which comes before the page gives up.

    The clear reads the clock when it begins, and each wait it then makes is given what
    is left until the lock's wait after that: the lock as the seconds until it, and the
    closes of the store's databases as the time itself, or ``SLOT_WAIT_S`` after they
    are asked where that comes first. So a clear that waited for one has that much less
    for the next, they never add up past the page's deadline, and a close behind a stuck
    use answers well before the page does.
    """

    clock = _Clock()
    monkeypatch.setattr(pull_record, "time", clock)
    ends: list[float] = []
    locks: list[float] = []
    asked = inspect.signature(DirLock.__init__)

    class Watched(DirLock):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            bound = asked.bind(self, *args, **kwargs)
            bound.apply_defaults()
            locks.append(clock.now + bound.arguments["timeout_s"])
            super().__init__(*args, **kwargs)

        def acquire(self) -> DirLock:
            clock.now = locks[-1] - 1.0  # as if it had waited for the lock almost that long
            return super().acquire()

    close_prefix = LOCAL_SQLITE_POOL.close_prefix

    def watched_close(home: Path, prefix: str, *, until: float | None = None) -> None:
        assert until is not None, "a close of a clear waits the pool's own bound"
        assert until <= clock.now + SLOT_WAIT_S, "a close waits longer than a stuck use"
        ends.append(until)
        clock.now += 5.0  # as if it had waited that long for a use to end
        # The time is this test's clock's and means nothing by the real one: nothing is
        # in use here, and a close that has nothing to wait for is made whatever the time.
        close_prefix(home, prefix, until=until)

    monkeypatch.setattr(local_sqlite, "DirLock", Watched)
    monkeypatch.setattr(LOCAL_SQLITE_POOL, "close_prefix", watched_close)
    began = clock.now + 2.0
    assert clear_pulls(repository.home, repository.slug) > 0

    assert locks == [began + DIR_LOCK_TIMEOUT_S], "a clear takes one lock, by its one time"
    assert len(ends) == 2, "a clear closes the store's databases, before the lock and under it"
    assert ends[0] < began + DIR_LOCK_TIMEOUT_S
    assert ends[1] == began + DIR_LOCK_TIMEOUT_S, "the close under the lock has what is left"
    assert _page_deadline_ms() > DIR_LOCK_TIMEOUT_S * 1000


@pytest.mark.parametrize("bound", ["DIR_LOCK_TIMEOUT_S", "SLOT_WAIT_S"])
@pytest.mark.usefixtures("leases_released")
def test_a_clear_that_this_process_keeps_from_its_databases_removes_nothing(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, bound: str
) -> None:
    """A clear gives up on a catalog still in use, by its one time or sooner, and says so.

    It waits for the use no longer than its one time, nor than the pool's bound for a
    use, since every other use of the store waits for the clear meanwhile; here each in
    turn is the shorter. The use it waited for goes on as it was and the catalog is
    whole. Once the use is done the same clear removes it. Before 2026-12-26 the clear
    waited for the use without end, past the page's deadline, and then cleared all the
    same.
    """

    home, slug = repository.home, repository.slug
    relative = pull_catalog._relative(slug)  # pyright: ignore[reportPrivateUsage]
    reading, done = threading.Event(), threading.Event()
    counted: list[int] = []

    def held(db: Any) -> None:
        reading.set()
        assert done.wait(40)
        counted.extend(db.execute("SELECT count(*) FROM pulls").fetchone())

    reader = threading.Thread(
        target=bound_cache_worker(lambda: LOCAL_SQLITE_POOL.read(home, relative, held)),
        daemon=True,
    )
    original = getattr(local_sqlite, bound)
    reader.start()
    try:
        assert reading.wait(10)
        monkeypatch.setattr(local_sqlite, bound, 0.3)
        began = time.monotonic()
        with pytest.raises(PoolCloseTimeoutError):
            clear_pulls(home, slug)
        assert time.monotonic() - began < 5
    finally:
        done.set()
        reader.join(10)
    assert not reader.is_alive() and counted == [1]
    monkeypatch.setattr(local_sqlite, bound, original)
    assert clear_pulls(home, slug) > 0
    assert not (home / relative).exists()


@pytest.mark.usefixtures("leases_released")
def test_a_clear_takes_with_it_the_log_of_a_writer_that_came_while_it_removed(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nothing a writer makes of the store while a clear removes it is left behind.

    A writer takes no lock the clear holds. This one comes when the clear has closed the
    catalog and is about to remove the first of the store's files: it opens the catalog
    again, SQLite makes a log beside it, and three rows are committed to that log. The
    catalog goes, and so does the log. Before 2026-12-26 the clear removed what it had
    listed before the writer came, and the log stayed: saved data the reader had just
    cleared, which SQLite then applied to the catalog the next fetch made ("database disk
    image is malformed").
    """

    home, slug = repository.home, repository.slug
    catalog = home / pull_catalog._relative(slug)  # pyright: ignore[reportPrivateUsage]
    store = catalog.parent
    (store / "blobs").mkdir(mode=0o700)
    came: list[object] = []

    def write() -> None:
        for number in range(3):
            pull_catalog.catalog_write_tx(
                home,
                slug,
                lambda db, number=number: pull_catalog.upsert_pull_op(
                    db, "timeline", number, '"' + "x" * 3000 + '"'
                ),
            )
        came.append((catalog.exists(), Path(f"{catalog}-wal").stat().st_size > 0))

    def after_a_writer(remove: Callable[..., None]) -> Callable[..., None]:
        def removes(name: str, *args: Any, dir_fd: int | None = None, **kwargs: Any) -> None:
            if dir_fd is not None and not came:
                writer = threading.Thread(target=bound_cache_worker(write), daemon=True)
                writer.start()
                writer.join(20)
                assert came == [(True, True)], "the writer did not open the catalog again"
            remove(name, *args, dir_fd=dir_fd, **kwargs)

        return removes

    with monkeypatch.context() as watched:
        # Whichever entry the clear removes first, a file or a folder.
        watched.setattr(os, "unlink", after_a_writer(os.unlink))
        watched.setattr(shutil, "rmtree", after_a_writer(shutil.rmtree))
        assert clear_pulls(home, slug) > 0
    assert came
    assert [entry.name for entry in store.iterdir()] == [Path(source_pulls_birth(slug)).name]

    seed_catalog(repository, [generated_item(2)])
    LOCAL_SQLITE_POOL.close_all()
    with contextlib.closing(sqlite3.connect(catalog)) as db:
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert db.execute("SELECT number FROM pulls").fetchall() == [(2,)]
        assert db.execute("SELECT count(*) FROM pull_ops").fetchone() == (0,)


@pytest.mark.usefixtures("leases_released")
def test_a_clear_that_stops_halfway_leaves_no_catalog_whose_log_is_gone(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A clear can stop once it has begun to remove, and must leave nothing to be damaged.

    Here a payload is written into the folder of payloads as it is removed, so that the
    folder is not empty when its turn comes, while another owner has the catalog open. The
    file system lists the store's log and index first, then the payloads, then the
    catalog, as tmpfs does and as ext4 does on some disks. Before 2026-12-26 the clear
    removed them in that order, and stopped with the catalog in place and its log gone.
    Its owner wrote on into the log that no longer had a name, everyone else into a new
    one, and what the two then wrote back into the catalog damaged it.
    """

    home, slug = repository.home, repository.slug
    catalog = home / pull_catalog._relative(slug)  # pyright: ignore[reportPrivateUsage]
    store = catalog.parent
    (store / "blobs").mkdir(mode=0o700, exist_ok=True)
    beside = {f"{catalog.name}-wal", f"{catalog.name}-shm"}
    order = [*sorted(beside), "blobs", Path(source_pulls_birth(slug)).name, catalog.name]
    activity._UNWRITTEN.remember(  # pyright: ignore[reportPrivateUsage]
        repository, PullRefreshStamp(outcome="network_error", at="2026-10-01T12:00:00Z")
    )
    pull_timeline._set_state(  # pyright: ignore[reportPrivateUsage]
        home,
        slug,
        1,
        pull_timeline._RefreshState(  # pyright: ignore[reportPrivateUsage]
            discussion_revision="rev-1",
            outcome="network_error",
            at="2026-10-01T12:00:00Z",
            retryable=True,
            consecutive_failures=1,
            backoff_until="2099-01-01T00:00:00Z",
        ),
    )
    pull_timeline._ACTIVE_REVISIONS[(str(home), slug, repository.source, 1)] = "rev-1"  # pyright: ignore[reportPrivateUsage]
    real_scandir, real_rmtree = os.scandir, shutil.rmtree

    @contextlib.contextmanager
    def listed(at: Any = ".") -> Any:
        with real_scandir(at) as entries:
            known = {name: place for place, name in enumerate(order)}
            yield iter(sorted(entries, key=lambda entry: known.get(entry.name, -1)))

    def a_payload_comes(name: str, *, dir_fd: int) -> None:
        if name == "blobs":
            raise OSError(errno.ENOTEMPTY, os.strerror(errno.ENOTEMPTY))
        real_rmtree(name, dir_fd=dir_fd)

    with contextlib.closing(sqlite3.connect(catalog, isolation_level=None)) as owner:
        owner.execute("UPDATE pulls SET title = 'the owner wrote it'")
        with monkeypatch.context() as stopped:
            stopped.setattr(os, "scandir", listed)
            stopped.setattr(shutil, "rmtree", a_payload_comes)
            with pytest.raises(OSError, match=os.strerror(errno.ENOTEMPTY)):
                clear_pulls(home, slug)
        left = {entry.name for entry in store.iterdir()}
        assert "blobs" in left, "the clear did not stop where this test stops it"
        assert catalog.name not in left or beside <= left
        assert activity.last_refresh(home, repository.source) is None
        assert pull_timeline._get_state(home, slug, 1, "rev-1") is None  # pyright: ignore[reportPrivateUsage]
        assert (str(home), slug, repository.source, 1) not in pull_timeline._ACTIVE_REVISIONS  # pyright: ignore[reportPrivateUsage]

        # The owner and this process write on, and what is fetched next is whole.
        seed_catalog(repository, [generated_item(2)])
        owner.execute("UPDATE pulls SET title = 'the owner wrote on'")
    LOCAL_SQLITE_POOL.close_all()
    with contextlib.closing(sqlite3.connect(catalog)) as db:
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert db.execute("SELECT number, title FROM pulls").fetchall() == [(2, "Work item 2")]
    pull_timeline._set_state(  # pyright: ignore[reportPrivateUsage]
        home,
        slug,
        2,
        pull_timeline._RefreshState(  # pyright: ignore[reportPrivateUsage]
            discussion_revision="rev-2",
            outcome="network_error",
            at="2026-10-01T12:00:00Z",
            retryable=True,
            consecutive_failures=1,
            backoff_until="2099-01-01T00:00:00Z",
        ),
    )
    active_key = (str(home), slug, repository.source, 2)
    other_key = (str(home), "other-slug", repository.source, 2)
    pull_timeline._ACTIVE_REVISIONS[active_key] = "rev-2"  # pyright: ignore[reportPrivateUsage]
    pull_timeline._ACTIVE_REVISIONS[other_key] = "rev-other"  # pyright: ignore[reportPrivateUsage]
    try:
        assert clear_pulls(home, slug) > 0, "a clear that stopped halfway can be made again"
        assert pull_timeline._get_state(home, slug, 2, "rev-2") is None  # pyright: ignore[reportPrivateUsage]
        assert active_key not in pull_timeline._ACTIVE_REVISIONS  # pyright: ignore[reportPrivateUsage]
        assert pull_timeline._ACTIVE_REVISIONS.get(other_key) == "rev-other"  # pyright: ignore[reportPrivateUsage]
    finally:
        pull_timeline.forget()
