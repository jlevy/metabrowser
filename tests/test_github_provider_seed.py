"""A provider store is born from what an earlier version kept, once.

Each provider format has a store of its own, so the first build of a new format finds
its store missing beside the one an earlier version filled. The first read of the
repository carries that store's catalog and its most recent payloads into this build's
store, so the rows are there with or without a network, at the age they were fetched.

What these hold a build to: the list fetched last is the one carried, however its owner
left the store, closed or with a log nobody owns; a store this build cannot use is passed
over and never touched; nothing in any other store is written, whatever happens; a carry
that cannot be made now leaves the store unborn and is made later, and until then a read
answers from the earlier store where it stands, so a store begins empty only when
nothing could be carried or a reader cleared it; a store that cannot be read and does
not change is given up on, and one this build's own disk kept it from carrying never
is; a Reset is kept, here and in every later version; no carry runs on the event loop;
and any number of processes and builds opening at once each end with a whole store.
"""

from __future__ import annotations

import asyncio
import contextlib
import errno
import hashlib
import json
import logging
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Coroutine, Generator
from datetime import timedelta
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

from metabrowser import sqlite_access, storage_lease
from metabrowser.builtin_plugins.github import (
    catalog_wait,
    issue_list_refresh,
    issue_list_route,
    provider_format,
    provider_seed,
    pull_catalog,
    pull_list,
    pull_list_refresh,
    pull_list_route,
)
from metabrowser.builtin_plugins.github.activity import read_repo_activity
from metabrowser.builtin_plugins.github.catalog_query import CatalogFilterQuery
from metabrowser.builtin_plugins.github.contributors import (
    CommitAttributionWrite,
    compute_profile_revision,
    hash_email,
    parse_user_profile,
    publish_contributors,
)
from metabrowser.builtin_plugins.github.gh import GhError
from metabrowser.builtin_plugins.github.gh_lists import (
    PullDataError,
    cache_unwritable,
    utc_stamp,
)
from metabrowser.builtin_plugins.github.issue_catalog import issue_catalog_row
from metabrowser.builtin_plugins.github.pull_catalog import (
    catalog_blob_store,
    catalog_window,
    read_catalog,
    read_pull_status,
    write_pull_status,
)
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_list_refresh import (
    _row,  # pyright: ignore[reportPrivateUsage]
    refresh_pull_list,
)
from metabrowser.builtin_plugins.github.pull_list_route import (
    ListView,
    ListWindow,
    pull_list_envelope,
)
from metabrowser.builtin_plugins.github.pull_record import (
    PULL_RECORD_BLOB_KIND,
    PullRefreshStamp,
    clear_pulls,
    ensure_pulls_directory,
)
from metabrowser.builtin_plugins.github.repo_metadata import (
    parse_repo_pulse_meta,
    publish_repo_metadata,
)
from metabrowser.cache import local_sqlite
from metabrowser.cache.compatibility import stores_at
from metabrowser.cache.local_sqlite import (
    LOCAL_SQLITE_POOL,
    MAINTENANCE_LOCK_NAME,
    CopyTargetError,
    DirLock,
    DirLockTimeoutError,
    ReadRaceError,
    ReadTurnError,
)
from metabrowser.cache.paths import (
    PullListName,
    legacy_pulls_catalog,
    legacy_pulls_directory,
    source_provider_stores,
    source_pulls_birth,
    source_pulls_blobs,
    source_pulls_catalog,
    source_pulls_directory,
)
from metabrowser.cache.provider_blobs import blob_relative_path
from metabrowser.home import PrivateStorageError, open_private_file
from tests.cache_home_fixture import (
    FixtureSource,
    _stage_and_publish_source,  # pyright: ignore[reportPrivateUsage]
    build_empty_home,
)
from tests.github_pull_fixture import (
    CANONICAL,
    FETCHED_AT,
    READER,
    contributor_user_node,
    default_issue_items,
    generated_item,
    make_released_catalog,
    make_v5_catalog,
    put_raw_blob,
    repo_metadata_data,
    seed_catalog,
    seed_issue_catalog,
)
from tests.mode_denials import modes_deny, require_mode_denials
from tests.provider_store_support import (
    ANOTHER_FORMAT,
    built_apart,
    changed,
    leases_released,  # noqa: F401  # pyright: ignore[reportUnusedImport]
    left_in_the_middle_of_a_write,
    owned_by_another_process,
    require_no_fchown_by_sqlite,
    snapshot,
    store_of_format,
)
from tests.test_github_activity import _seed_sample_activity  # pyright: ignore[reportPrivateUsage]
from tests.test_github_provider_store import _status  # pyright: ignore[reportPrivateUsage]
from tests.test_github_pull_list import _provider  # pyright: ignore[reportPrivateUsage]
from tests.test_github_refresh_holds import CONDITIONS, SNAPSHOTS
from tests.test_github_releases import (  # pyright: ignore[reportPrivateUsage]
    _sample_rest_releases,
    _seed_releases,
)

# Every test here opens more than one cache home.
pytestmark = pytest.mark.usefixtures("leases_released")

SOURCE = FixtureSource("https", CANONICAL)
SLUG = SOURCE.slug
LEGACY = legacy_pulls_directory(SLUG)
A_FORMAT = "github-c7-aaaaaaaaaaaa"
# The clock stands at FETCHED_AT: one list fetched before it, one after.
EARLIER = "2026-09-01T12:00:00Z"
LATER = "2026-10-01T12:00:00Z"
# Whose store stands beside this build's: the releases before provider stores, or a build
# with another provider format.
OWNERS = {"an earlier release": LEGACY, "another format": store_of_format(SLUG, ANOTHER_FORMAT)}
PAYLOAD_MAX = 1 << 20


@pytest.fixture
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ListedRepository:
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    return _repository(tmp_path / "home")


def _repository(home: Path) -> ListedRepository:
    build_empty_home(home)
    _stage_and_publish_source(home, SOURCE, opened=False)
    return ListedRepository(home, SLUG, "octo", "demo")


def _filled(
    numbers: list[int],
    *,
    fetched_at: str = LATER,
    then: Callable[[ListedRepository], None] | None = None,
) -> Callable[[ListedRepository], None]:
    """A list of *numbers*, a status and a payload, as the build that fetched them keeps them."""

    def fill(repository: ListedRepository) -> None:
        items = [generated_item(number) for number in numbers]
        seed_catalog(repository, items, fetched_at=fetched_at)
        assert write_pull_status(repository, _status(numbers[0]))
        _put(repository, numbers[0], observed_at=fetched_at)
        if then is not None:
            then(repository)

    return fill


def _payload(number: int) -> bytes:
    return b'{"kept": %d}' % number


def _put(repository: ListedRepository, number: int, *, observed_at: str = LATER) -> Path:
    return put_raw_blob(
        repository.home,
        repository.slug,
        PULL_RECORD_BLOB_KIND,
        str(number),
        _payload(number),
        observed_at=observed_at,
    )


def _numbers(repository: ListedRepository) -> list[int] | None:
    """The pull requests in this build's list, or ``None`` for no list."""

    if read_catalog(repository.home, repository.slug) is None:
        return None
    window = catalog_window(repository.home, repository.slug, "all", limit=100)
    return sorted(row["number"] for row in window[1])


def _read_payload(repository: ListedRepository, number: int) -> tuple[str, bytes | None]:
    """How pull request *number*'s payload reads in this build's store, and its bytes.

    One that is not there is one never fetched, with no pointer left to say otherwise: a
    pointer would tell a writer that this store keeps a revision of it.
    """

    store = catalog_blob_store(repository.home, repository.slug)
    read = store.read_bytes(PULL_RECORD_BLOB_KIND, str(number), max_bytes=PAYLOAD_MAX)
    pointer = store.read_meta(PULL_RECORD_BLOB_KIND, str(number))
    assert (pointer is None) == (read.status == "missing")
    return read.status, read.data


def _envelope(repository: ListedRepository) -> dict[str, Any]:
    answered = pull_list_envelope(ListView(repository, None, False), ListWindow("all", limit=50))
    return dict(answered)


def _pulls_wanted(repository: ListedRepository, *, retry: bool = False) -> object:
    """What a page's ask for the list of pull requests is to start."""

    view = ListView(repository, None, False)
    return pull_list_route.refresh_wanted(view, pull_list_route.RefreshRequest("all", retry=retry))


def _issues_wanted(repository: ListedRepository, *, retry: bool = False) -> object:
    """What a page's ask for the list of issues is to start."""

    view = issue_list_route.IssueListView(repository, None, False)
    return issue_list_route.refresh_wanted(view, pull_list_route.RefreshRequest("all", retry=retry))


def _own(repository: ListedRepository) -> Path:
    return repository.home / source_pulls_directory(repository.slug)


def _entries(directory: Path) -> list[str]:
    return sorted(path.relative_to(directory).as_posix() for path in directory.rglob("*"))


def _a_row(number: int) -> tuple[str, list[object]]:
    """The statement that puts pull request *number* in a catalog's list, as a build's row."""

    row, _ = _row(generated_item(number))
    return (
        "INSERT INTO pulls(number, state, updated_at, body) "
        "VALUES (?, 'open', '2026-10-02T00:00:00Z', ?)",
        [number, row.model_dump_json()],
    )


# What an owner commits to its store's log after the store was filled.
_ONE_MORE_ROW = _a_row(99)


def _as_a_new_process() -> None:
    """Forget what this process remembers of candidates, as one started now would."""

    provider_seed.forget_candidates()


def _no_network(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """GitHub does not answer: ``gh`` knows the account and reaches nothing."""

    asked: list[str] = []

    async def account() -> str:
        return READER

    async def unreachable(*_args: object, **_kwargs: object) -> Any:
        asked.append("asked")
        raise GhError("GitHub did not answer", state="network_error", cause="no_answer")

    monkeypatch.setattr(pull_list_refresh, "active_account", account)
    monkeypatch.setattr(pull_list_refresh, "gh_graphql", unreachable)
    return asked


# ── The first read ────────────────────────────────────────────────────────────


def test_offline_upgrade_from_populated_019_preserves_the_rollback_store(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Start with the released schema and rows even when this build's writer changes."""

    monkeypatch.setenv("METABROWSER_OFFLINE", "1")
    earlier = repository.home / store_of_format(SLUG, "github-c9-1057801af4eb")
    earlier.parent.mkdir(mode=0o700, exist_ok=True)
    earlier.mkdir(mode=0o700)
    catalog = earlier / "catalog.sqlite3"
    catalog.touch(mode=0o600)
    fixture = Path(__file__).parent / "fixtures/github-pull/provider-0.19.0.sql"
    with contextlib.closing(sqlite3.connect(catalog)) as db:
        db.executescript(fixture.read_text(encoding="utf-8"))
    blob = earlier / blob_relative_path("blobs", _sha256(_payload(7)))
    blob.parent.parent.mkdir(mode=0o700)
    blob.parent.mkdir(mode=0o700)
    blob.touch(mode=0o600)
    blob.write_bytes(_payload(7))
    before = snapshot(earlier)

    first = _envelope(repository)
    assert [row["number"] for row in first["rows"]] == [7]
    assert first["fetched_at"] == EARLIER
    assert (repository.home / source_pulls_catalog(SLUG)).is_file()
    LOCAL_SQLITE_POOL.close_all()
    _as_a_new_process()

    issue = issue_catalog_row(repository.home, SLUG, 101)
    assert issue and issue.title == "feat: add GitHub Issues browsing tab"
    activity = read_repo_activity(repository.home, SLUG, repository.source)
    assert activity and activity.payload
    assert activity.payload.event_items[0].event_type == "IssueCommentEvent"
    assert _read_payload(repository, 7) == ("ok", _payload(7))
    assert _envelope(repository)["rows"] == first["rows"]
    LOCAL_SQLITE_POOL.close_all()
    assert changed(before, snapshot(earlier)) == []


@pytest.mark.parametrize("owner", OWNERS)
def test_the_first_read_shows_what_an_earlier_version_kept_with_no_network(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, owner: str
) -> None:
    """The rows are there when the page first reads, not after a refresh that may fail.

    Forty pull requests an earlier version fetched, and GitHub unreachable: the first
    read of this build answers them at the time they were fetched, the refresh that
    follows fails as any refresh does offline, and the rows stay. Nothing in the
    earlier version's store is written by any of it.
    """

    numbers = list(range(1, 41))
    earlier = built_apart(repository, OWNERS[owner], _filled(numbers, fetched_at=EARLIER))
    theirs = snapshot(earlier)
    asked = _no_network(monkeypatch)
    assert not _own(repository).exists()

    first = _envelope(repository)
    assert [row["number"] for row in first["rows"]] == sorted(numbers, reverse=True)
    assert first["fetched_at"] == EARLIER and first["state"] == "stale"
    assert asked == []

    with pytest.raises(PullDataError) as failed:
        asyncio.run(refresh_pull_list(repository, "all", retry=True))
    assert failed.value.state == "network_error" and asked
    after = _envelope(repository)
    assert after["rows"] == first["rows"] and after["fetched_at"] == EARLIER
    assert after["last_refresh"]["outcome"] == "network_error"

    LOCAL_SQLITE_POOL.close_all()
    assert changed(theirs, snapshot(earlier)) == []


@pytest.mark.parametrize("owner", OWNERS)
@pytest.mark.parametrize("schema", ["this build's", "schema 5", "the first release's"])
def test_a_carried_store_answers_as_the_store_it_came_from_did(
    repository: ListedRepository, owner: str, schema: str
) -> None:
    """What is carried reads as it read where it was: the same rows, at the same age.

    The answers are taken from the earlier store while it is a build's own, upgraded in
    place as that build would have, and compared with this build's after the carry.
    """

    in_place: dict[str, Any] = {}

    def answers(read: ListedRepository) -> dict[str, Any]:
        return {
            "list": _envelope(read),
            "status": read_pull_status(read.home, read.slug, 3),
            "payload": _read_payload(read, 3),
        }

    def as_that_version_left_it(apart: ListedRepository) -> None:
        if schema == "schema 5":
            make_v5_catalog(apart)
        elif schema == "the first release's":
            make_released_catalog(apart)
        before = snapshot(_own(apart))
        in_place["store"] = before
        # A copy of the store, read in place by the build whose own it is.
        copy = _repository(apart.home.parent / "in-place")
        ensure_pulls_directory(copy.home, copy.slug)
        os.rename(_own(apart), _own(copy))
        in_place.update(answers(copy))
        LOCAL_SQLITE_POOL.close_all()
        os.rename(_own(copy), _own(apart))

    earlier = built_apart(
        repository,
        OWNERS[owner],
        _filled([3, 4, 5], fetched_at=EARLIER, then=as_that_version_left_it),
    )
    theirs = snapshot(earlier)
    carried = answers(repository)

    assert carried["list"] == in_place["list"]
    assert carried["list"]["fetched_at"] == EARLIER
    assert [row["number"] for row in carried["list"]["rows"]] == [5, 4, 3]
    assert carried["status"] == in_place["status"]
    assert carried["payload"] == in_place["payload"]
    if schema != "the first release's":  # which kept no status and no payload
        assert carried["status"] == _status(3)
        assert carried["payload"] == ("ok", _payload(3))
    LOCAL_SQLITE_POOL.close_all()
    assert changed(theirs, snapshot(earlier)) == []


@pytest.mark.parametrize("owner", OWNERS)
@pytest.mark.parametrize("left", ["by an owner that was killed", "open in a live owner"])
def test_a_store_left_with_its_log_is_carried_with_what_the_log_holds(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, owner: str, left: str
) -> None:
    """A server that was stopped leaves its log beside the catalog: that is every store.

    What it committed last is in the log and not yet in the catalog's file, so a carry
    that read the file alone would lose it. A log nobody owns is copied with the file
    and recovered in this build's store, at any size the carry allows: the bound on a
    private copy for one request, set here below the catalog, is not this copy's.
    Nothing of the earlier store is written, its log and index included. A live owner's
    log is read in place, which leaves SQLite's reader mark in the index and no more.
    """

    if left == "open in a live owner":
        require_no_fchown_by_sqlite()  # the carry reads the owner's log through a connection
    earlier = built_apart(repository, OWNERS[owner], _filled([1, 2]))
    monkeypatch.setattr(sqlite_access, "COPY_MAX_BYTES", 100)
    with owned_by_another_process(earlier / "catalog.sqlite3", [_ONE_MORE_ROW]):
        if left == "open in a live owner":
            theirs = snapshot(earlier)
            assert _numbers(repository) == [1, 2, 99]
            LOCAL_SQLITE_POOL.close_all()
            assert set(changed(theirs, snapshot(earlier))) <= {"catalog.sqlite3-shm"}
    theirs = snapshot(earlier)
    assert {"catalog.sqlite3-wal", "catalog.sqlite3-shm"} <= theirs.keys()

    assert _numbers(repository) == [1, 2, 99]
    assert _read_payload(repository, 1) == ("ok", _payload(1))
    LOCAL_SQLITE_POOL.close_all()
    own = _own(repository)
    with contextlib.closing(sqlite3.connect(own / "catalog.sqlite3")) as db:
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    assert not [name for name in _entries(own) if "staged" in name]
    assert changed(theirs, snapshot(earlier)) == []


@pytest.mark.parametrize("owner", OWNERS)
def test_a_store_left_in_the_middle_of_a_write_is_carried_as_it_was_last_committed(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, owner: str
) -> None:
    """A writer that died in a transaction leaves a journal, and pages nobody committed.

    The releases before write-ahead logs kept the catalog so, and rolled the journal
    back at their next start, where it lay. This build never writes there, so it rolls
    back its own copy: the list is the one last committed, and the earlier store keeps
    every byte, its journal among them, for the version that owns it.
    """

    earlier = built_apart(repository, OWNERS[owner], _filled([1, 2]))
    monkeypatch.setattr(sqlite_access, "RACY_MTIME_SECONDS", 0.0)
    with left_in_the_middle_of_a_write(earlier / "catalog.sqlite3", [("DELETE FROM pulls", [])]):
        pass
    theirs = snapshot(earlier)
    assert "catalog.sqlite3-journal" in theirs

    assert _numbers(repository) == [1, 2]
    assert _read_payload(repository, 1) == ("ok", _payload(1))
    LOCAL_SQLITE_POOL.close_all()
    own = _own(repository)
    with contextlib.closing(sqlite3.connect(own / "catalog.sqlite3")) as db:
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    assert not [name for name in _entries(own) if "staged" in name or "journal" in name]
    assert changed(theirs, snapshot(earlier)) == []


@pytest.mark.parametrize("left", ["with its log", "in the middle of a write"])
def test_a_store_whose_files_may_only_be_read_is_carried(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, left: str
) -> None:
    """A carry opens nothing of an earlier store for writing: files it may only read do.

    Every file of the earlier store refuses a write here: its catalog, the log or the
    journal beside it, and its payloads. A store left so is copied as its files, and a
    file opened for writing is refused by its mode even if it is then only read. The
    list and the payload arrive all the same, and the earlier store is as it was, its
    modes among the rest.
    """

    require_mode_denials()
    earlier = built_apart(repository, LEGACY, _filled([1, 2]))
    catalog = earlier / "catalog.sqlite3"
    if left == "with its log":
        with owned_by_another_process(catalog, [_ONE_MORE_ROW]):
            pass
        kept = [1, 2, 99]
    else:
        monkeypatch.setattr(sqlite_access, "RACY_MTIME_SECONDS", 0.0)
        with left_in_the_middle_of_a_write(catalog, [("DELETE FROM pulls", [])]):
            pass
        kept = [1, 2]
    for path in earlier.rglob("*"):
        if path.is_file():
            path.chmod(0o400)
    theirs = snapshot(earlier)

    assert _numbers(repository) == kept
    assert _read_payload(repository, 1) == ("ok", _payload(1))
    LOCAL_SQLITE_POOL.close_all()
    assert changed(theirs, snapshot(earlier)) == []


def test_of_a_store_left_with_its_log_and_one_closed_the_list_fetched_last_is_carried(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A store that reads only from its copy is ranked with the rest, by what the copy holds.

    The legacy store here is the one left with a log, and whichever of the two was
    fetched last is carried. One copy is made to carry the store left open, and none of
    it when the closed store's list was fetched after it was last written: no list is
    older than the catalog that holds it.
    """

    staged: list[str] = []
    stage = pull_catalog._stage_candidate  # pyright: ignore[reportPrivateUsage]

    def counted(
        home: Path, candidate: provider_seed.Candidate, target: str, until: float
    ) -> provider_seed.Carriable | None:
        staged.append("legacy" if candidate.legacy else "a")
        return stage(home, candidate, target, until)

    monkeypatch.setattr(pull_catalog, "_stage_candidate", counted)
    for newest, carried in (("legacy", [1, 2, 99]), ("a", [8, 9])):
        home = repository.home.parent / f"home-{newest}"
        here = _repository(home)
        fetched = {name: LATER if name == newest else EARLIER for name in ("legacy", "a")}
        left = built_apart(here, LEGACY, _filled([1, 2], fetched_at=fetched["legacy"]))
        with owned_by_another_process(left / "catalog.sqlite3", [_ONE_MORE_ROW]):
            pass
        written = (left / "catalog.sqlite3-wal").stat()
        built_apart(here, _STORES["a"], _filled([8, 9], fetched_at=fetched["a"]))
        if newest == "a":
            # The store left open was last written before the other's list was fetched.
            before = int(pull_list.parse_stamp(LATER).timestamp() * 1e9) - 3_600_000_000_000
            for name in ("catalog.sqlite3", "catalog.sqlite3-wal"):
                os.utime(left / name, ns=(written.st_atime_ns, before))
        staged.clear()
        assert _numbers(here) == carried
        assert staged == ([newest])


def test_carried_rows_are_refreshed_as_stale_rows_are(
    tmp_path: Path, repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A carried list is brought up to date by the requests a list found in place gets.

    One store is refreshed where a build keeps it, and its twin after this build carried
    it: the same questions go to GitHub, and the same rows come of them.
    """

    fill = _filled([1, 2, 3], fetched_at=EARLIER)
    changed_items = [generated_item(number) for number in (1, 2, 3, 4)]
    calls = _provider(monkeypatch, changed_items)

    kept = _repository(tmp_path / "kept-in-place")
    fill(kept)
    asyncio.run(refresh_pull_list(kept, "all"))
    in_place, rows_in_place = list(calls), _numbers(kept)
    calls.clear()

    earlier = built_apart(repository, LEGACY, fill)
    theirs = snapshot(earlier)
    asyncio.run(refresh_pull_list(repository, "all"))

    assert calls == in_place and in_place
    assert _numbers(repository) == rows_in_place == [1, 2, 3, 4]
    LOCAL_SQLITE_POOL.close_all()
    assert changed(theirs, snapshot(earlier)) == []


def test_a_carry_leaves_one_whole_catalog_and_the_payloads_it_names(
    repository: ListedRepository,
) -> None:
    """Nothing of the copying stays in this build's store: no journal, no log, no copy."""

    built_apart(repository, LEGACY, _filled([1, 2]))
    assert _numbers(repository) == [1, 2]
    LOCAL_SQLITE_POOL.close_all()
    own = _own(repository)
    blob = blob_relative_path("blobs", _sha256(_payload(1)))
    assert set(_entries(own)) - {"blobs", "blobs/.tmp", blob.rpartition("/")[0]} == {
        "catalog.sqlite3",
        blob,
    }
    with contextlib.closing(sqlite3.connect(own / "catalog.sqlite3")) as db:
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert db.execute("PRAGMA user_version").fetchone() == (pull_catalog.CATALOG_SCHEMA,)


def _sha256(data: bytes) -> str:
    import hashlib

    return hashlib.sha256(data).hexdigest()


def test_a_read_with_nothing_to_carry_creates_nothing(repository: ListedRepository) -> None:
    source = repository.home / "sources" / SLUG
    before = snapshot(source)
    assert _numbers(repository) is None
    assert _envelope(repository)["state"] == "absent"
    assert snapshot(source) == before


@pytest.mark.parametrize("owner", OWNERS)
def test_a_check_of_the_cache_carries_nothing(repository: ListedRepository, owner: str) -> None:
    """``metab doctor`` and cache maintenance look at every source, and write to none.

    They ask of each source what this build's catalog refuses. A store this build has
    not opened refuses nothing, and a check that let it be born would copy a catalog for
    every repository in the cache, inside a scan that is bounded and may hold the whole
    cache. The page's first read still carries it.
    """

    earlier = built_apart(repository, OWNERS[owner], _filled([1, 2], fetched_at=EARLIER))
    theirs = snapshot(earlier)
    source = repository.home / "sources" / SLUG
    before = snapshot(source)

    for store in stores_at("cache_source"):
        assert store.check(repository.home, SLUG) is None
    LOCAL_SQLITE_POOL.close_all()
    assert changed(before, snapshot(source)) == []

    assert _numbers(repository) == [1, 2]
    LOCAL_SQLITE_POOL.close_all()
    assert changed(theirs, snapshot(earlier)) == []


# ── Which store is carried ──────────────────────────────────────────────


_STORES = {"legacy": LEGACY, "a": store_of_format(SLUG, A_FORMAT), "b": OWNERS["another format"]}


@pytest.mark.parametrize("newest", _STORES)
def test_the_list_fetched_last_is_the_one_carried(
    repository: ListedRepository, newest: str
) -> None:
    """Of several stores, the one whose list was fetched most recently, whichever it is."""

    rows = {"legacy": [1, 2], "a": [3, 4], "b": [5, 6]}
    kept: dict[str, tuple[Path, Any]] = {}
    for index, name in enumerate(sorted(_STORES, key=lambda name: name == newest)):
        fetched_at = f"2026-08-0{index + 1}T12:00:00Z"
        store = built_apart(repository, _STORES[name], _filled(rows[name], fetched_at=fetched_at))
        kept[name] = (store, snapshot(store))

    assert _numbers(repository) == rows[newest]
    assert _read_payload(repository, rows[newest][0]) == ("ok", _payload(rows[newest][0]))
    LOCAL_SQLITE_POOL.close_all()
    for store, before in kept.values():
        assert changed(before, snapshot(store)) == []


def test_a_store_with_a_list_goes_before_one_with_none(repository: ListedRepository) -> None:
    """A catalog that was written to later and never held a list is not the better one."""

    built_apart(repository, LEGACY, _filled([1, 2], fetched_at=EARLIER))

    def no_list(apart: ListedRepository) -> None:
        assert write_pull_status(apart, _status(9))

    listless = built_apart(repository, _STORES["a"], no_list)
    later = (listless / "catalog.sqlite3").stat().st_mtime_ns
    assert later >= (repository.home / LEGACY / "catalog.sqlite3").stat().st_mtime_ns
    assert _numbers(repository) == [1, 2]


def test_of_two_stores_with_one_fetch_time_the_legacy_store_is_carried(
    repository: ListedRepository,
) -> None:
    """A store and its copy were fetched at one time: the original is the one carried."""

    for name, numbers in (("a", [3, 4]), ("legacy", [1, 2]), ("b", [5, 6])):
        built_apart(repository, _STORES[name], _filled(numbers, fetched_at=EARLIER))
    assert _numbers(repository) == [1, 2]


def _newer_schema(apart: ListedRepository) -> None:
    LOCAL_SQLITE_POOL.close_all()
    with contextlib.closing(sqlite3.connect(_own(apart) / "catalog.sqlite3")) as db, db:
        db.execute(f"PRAGMA user_version={pull_catalog.CATALOG_SCHEMA + 90}")


def _newer_projection(apart: ListedRepository) -> None:
    LOCAL_SQLITE_POOL.close_all()
    with contextlib.closing(sqlite3.connect(_own(apart) / "catalog.sqlite3")) as db, db:
        (value,) = db.execute("SELECT value FROM checkpoint").fetchone()
        newer = json.loads(value) | {"projection_version": pull_catalog.CATALOG_PROJECTION + 1}
        db.execute("UPDATE checkpoint SET value=?", (json.dumps(newer),))


def _not_a_database(apart: ListedRepository) -> None:
    LOCAL_SQLITE_POOL.close_all()
    (_own(apart) / "catalog.sqlite3").write_bytes(b"not a database" * 10)


def _torn(apart: ListedRepository) -> None:
    LOCAL_SQLITE_POOL.close_all()
    catalog = _own(apart) / "catalog.sqlite3"
    whole = catalog.read_bytes()
    catalog.write_bytes(whole[:8192] + b"\xff" * 4096 + whole[12288:])


def _empty_file(apart: ListedRepository) -> None:
    LOCAL_SQLITE_POOL.close_all()
    (_own(apart) / "catalog.sqlite3").write_bytes(b"")


def _a_row_outside_the_model(apart: ListedRepository) -> None:
    LOCAL_SQLITE_POOL.close_all()
    with contextlib.closing(sqlite3.connect(_own(apart) / "catalog.sqlite3")) as db, db:
        (number, body) = db.execute("SELECT number, body FROM pulls LIMIT 1").fetchone()
        row = json.loads(body) | {"a_field_of_another_build": True}
        db.execute("UPDATE pulls SET body=? WHERE number=?", (json.dumps(row), number))


def _a_status_outside_the_model(apart: ListedRepository) -> None:
    LOCAL_SQLITE_POOL.close_all()
    with contextlib.closing(sqlite3.connect(_own(apart) / "catalog.sqlite3")) as db, db:
        (number, body) = db.execute("SELECT number, body FROM pull_status LIMIT 1").fetchone()
        status = json.loads(body) | {"merge_state": "a state of another build"}
        db.execute("UPDATE pull_status SET body=? WHERE number=?", (json.dumps(status), number))


def _shared_with_others(apart: ListedRepository) -> None:
    LOCAL_SQLITE_POOL.close_all()
    os.chmod(_own(apart) / "catalog.sqlite3", 0o644)


_UNUSABLE: dict[str, Callable[[ListedRepository], None]] = {
    "a newer schema": _newer_schema,
    "a newer row projection": _newer_projection,
    "not a database": _not_a_database,
    "a damaged database": _torn,
    "an empty file": _empty_file,
    "a row outside this build's model": _a_row_outside_the_model,
    "a status outside this build's model": _a_status_outside_the_model,
    "readable by others": _shared_with_others,
}


@pytest.mark.parametrize("owner", OWNERS)
@pytest.mark.parametrize("kind", _UNUSABLE)
def test_a_store_this_build_cannot_use_is_passed_over_and_never_touched(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, owner: str, kind: str
) -> None:
    """The best-looking store is one this build cannot use: the next is carried instead.

    The unusable one was fetched last, so it would be chosen. It is left exactly as it
    is, by the carry and by everything this build then does.
    """

    unusable = built_apart(
        repository, OWNERS[owner], _filled([7, 8], fetched_at=LATER, then=_UNUSABLE[kind])
    )
    theirs = snapshot(unusable)
    usable = built_apart(repository, _STORES["a"], _filled([1, 2], fetched_at=EARLIER))
    kept = snapshot(usable)

    assert _numbers(repository) == [1, 2]
    _provider(monkeypatch, [generated_item(number) for number in (1, 2, 3)])
    asyncio.run(refresh_pull_list(repository, "all", retry=True))
    assert _numbers(repository) == [1, 2, 3]
    assert clear_pulls(repository.home, repository.slug) > 0
    LOCAL_SQLITE_POOL.close_all()
    assert changed(theirs, snapshot(unusable)) == []
    assert changed(kept, snapshot(usable)) == []


@pytest.mark.parametrize("kind", _UNUSABLE)
def test_with_only_a_store_it_cannot_use_this_build_begins_empty(
    repository: ListedRepository, kind: str
) -> None:
    """Nothing can be carried, which is a judgment of the store: a write begins a new one."""

    unusable = built_apart(repository, LEGACY, _filled([7, 8], then=_UNUSABLE[kind]))
    theirs = snapshot(unusable)
    assert _numbers(repository) is None
    assert not (repository.home / source_pulls_catalog(SLUG)).exists()

    assert write_pull_status(repository, _status(1))
    assert _numbers(repository) is None  # a catalog now, and no list in it
    assert read_pull_status(repository.home, SLUG, 1) == _status(1)
    LOCAL_SQLITE_POOL.close_all()
    assert changed(theirs, snapshot(unusable)) == []


def test_a_store_this_build_cannot_use_is_copied_once_until_it_changes(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every read of an unborn store meets the same store beside it, and judges it once.

    The judgment that costs most is of a catalog whose rows these models refuse: it is
    copied whole to find that out.
    """

    unusable = built_apart(repository, LEGACY, _filled([7, 8], then=_a_row_outside_the_model))
    copied: list[str] = []
    stage = pull_catalog._stage_candidate  # pyright: ignore[reportPrivateUsage]

    def counted(
        home: Path, candidate: provider_seed.Candidate, staged: str, until: float
    ) -> provider_seed.Carriable | None:
        copied.append(candidate.catalog)
        return stage(home, candidate, staged, until)

    monkeypatch.setattr(pull_catalog, "_stage_candidate", counted)
    for _ in range(3):
        assert _numbers(repository) is None
    assert len(copied) == 1

    # Its owner writes it again: it is another file now, and is judged afresh.
    catalog = unusable / "catalog.sqlite3"
    written = catalog.stat()
    os.utime(catalog, ns=(written.st_atime_ns, written.st_mtime_ns + 1_000_000_000))
    assert _numbers(repository) is None
    assert len(copied) == 2


def test_every_candidate_is_tried_before_a_write_begins_an_empty_store(
    repository: ListedRepository,
) -> None:
    """A write settles the birth, so it goes on past two that fail to the one that holds."""

    for name, fetched_at in (("legacy", "2026-08-03T12:00:00Z"), ("b", "2026-08-02T12:00:00Z")):
        fill = _filled([7, 8], fetched_at=fetched_at, then=_a_row_outside_the_model)
        built_apart(repository, _STORES[name], fill)
    built_apart(repository, _STORES["a"], _filled([1, 2], fetched_at="2026-08-01T12:00:00Z"))

    assert write_pull_status(repository, _status(1))
    assert _numbers(repository) == [1, 2]


def test_a_catalog_another_source_wrote_is_carried_as_it_would_read_in_place(
    repository: ListedRepository,
) -> None:
    """A catalog naming another repository reads as no list here, as it did in place."""

    def of_another_repository(apart: ListedRepository) -> None:
        other = ListedRepository(apart.home, apart.slug, "octo", "another")
        seed_catalog(other, [generated_item(1), generated_item(2)])

    built_apart(repository, LEGACY, of_another_repository)
    assert _envelope(repository)["state"] == "absent"
    assert _envelope(repository)["rows"] == []


# ── Reset ──────────────────────────────────────────────────────────────


def test_a_reset_is_not_undone_by_a_second_carry(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What a reader cleared stays cleared: the earlier version's rows do not come back."""

    earlier = built_apart(repository, LEGACY, _filled([1, 2]))
    theirs = snapshot(earlier)
    assert _numbers(repository) == [1, 2]

    assert clear_pulls(repository.home, SLUG) > 0
    own = _own(repository)
    assert _entries(own) == [Path(source_pulls_birth(SLUG)).name]
    for _ in range(2):
        assert _numbers(repository) is None
        assert _envelope(repository)["state"] == "absent"
        assert _read_payload(repository, 1) == ("missing", None)
        _as_a_new_process()
    assert _entries(own) == [Path(source_pulls_birth(SLUG)).name]

    _provider(monkeypatch, [generated_item(number) for number in (5, 6)])
    asyncio.run(refresh_pull_list(repository, "all", retry=True))
    assert _numbers(repository) == [5, 6]
    assert clear_pulls(repository.home, SLUG) > 0
    assert _numbers(repository) is None
    LOCAL_SQLITE_POOL.close_all()
    assert changed(theirs, snapshot(earlier)) == []


def test_a_reset_before_the_first_open_keeps_the_earlier_rows_out(
    repository: ListedRepository,
) -> None:
    """Clearing a repository this build never opened is kept too: there is a store to mark."""

    earlier = built_apart(repository, LEGACY, _filled([1, 2]))
    theirs = snapshot(earlier)
    assert clear_pulls(repository.home, SLUG) == 0
    assert _entries(_own(repository)) == [Path(source_pulls_birth(SLUG)).name]
    assert _numbers(repository) is None
    assert changed(theirs, snapshot(earlier)) == []


def test_a_reset_with_nothing_to_keep_out_creates_nothing(repository: ListedRepository) -> None:
    source = repository.home / "sources" / SLUG
    before = snapshot(source)
    assert clear_pulls(repository.home, SLUG) == 0
    assert snapshot(source) == before


@pytest.mark.parametrize("writable", [True, False], ids=["carried", "read where it stands"])
@pytest.mark.parametrize(("fetched_at", "carried"), [(EARLIER, None), (LATER, [1, 2])])
def test_what_a_reader_cleared_is_not_carried_into_a_later_versions_store(
    repository: ListedRepository, fetched_at: str, carried: list[int] | None, writable: bool
) -> None:
    """A Reset made in one version's store holds in the next version's.

    The other format's store here is the one a reader cleared, at the time the clock
    shows. A list fetched before that is what they cleared, wherever a copy of it
    stands; one fetched since is not. That is so whether this build carries the list or,
    where it cannot write its own store, shows it from the earlier one.
    """

    earlier = built_apart(repository, LEGACY, _filled([1, 2], fetched_at=fetched_at))
    theirs = snapshot(earlier)

    def cleared(apart: ListedRepository) -> None:
        seed_catalog(apart, [generated_item(9)], fetched_at=EARLIER)
        assert clear_pulls(apart.home, apart.slug) > 0

    reset = built_apart(repository, _STORES["a"], cleared)
    assert _entries(reset) == ["format.json"]
    stores = repository.home / source_provider_stores(SLUG)
    stores.chmod(0o700 if writable else 0o500)
    try:
        assert _numbers(repository) == carried
        assert _own(repository).exists() is (writable and carried is not None)
    finally:
        stores.chmod(0o700)
    assert changed(theirs, snapshot(earlier)) == []


def test_a_birth_record_that_cannot_be_read_counts_from_when_it_was_written(
    repository: ListedRepository,
) -> None:
    built_apart(repository, LEGACY, _filled([1, 2], fetched_at=EARLIER))

    def cleared(apart: ListedRepository) -> None:
        ensure_pulls_directory(apart.home, apart.slug)
        record = apart.home / source_pulls_birth(apart.slug)
        record.write_bytes(b"not a record")
        os.chmod(record, 0o600)

    built_apart(repository, _STORES["a"], cleared)
    assert provider_seed.cleared_at(repository.home, SLUG) is not None
    assert _numbers(repository) is None


# ── A carry that cannot be made now ─────────────────────────────────────────


def _raising(error: BaseException, *, times: int = 1_000_000) -> Callable[..., Any]:
    left = [times]

    def raise_it(*_args: object, **_kwargs: object) -> Any:
        if left[0] > 0:
            left[0] -= 1
            raise error
        raise AssertionError("called more often than the test allows")

    return raise_it


def _sqlite_error(code: int, message: str) -> sqlite3.OperationalError:
    error = sqlite3.OperationalError(message)
    error.sqlite_errorcode = code  # pyright: ignore[reportAttributeAccessIssue]
    return error


def _written_meanwhile(error: BaseException) -> Callable[..., Any]:
    """A read of a catalog that fails with *error*, the catalog written again each time.

    Its owner is at work: every look finds other files than the look before.
    """

    def read_at(home: Path, relative: str, *_args: object, **_kwargs: object) -> Any:
        catalog = home / relative
        written = catalog.stat()
        os.utime(catalog, ns=(written.st_atime_ns, written.st_mtime_ns + 1_000_000))
        raise error

    return read_at


# What stops a carry for now and says nothing against the store it would carry: where to
# make it fail and how, what a write then hears, and what a read of the list answers
# meanwhile: the earlier store's rows where it stands, that the store is in use, or
# nothing, as for a repository never fetched. A store whose owner holds it locked reads
# as nothing and not as in use: its owner may be stalled for good, and it is a write
# that gives up on such a store, which a page asks for only where it was told nothing
# is saved.
_NOT_NOW: dict[str, tuple[object, str, Callable[..., Any], type[BaseException], str]] = {
    "the earlier store's owner is writing it": (
        pull_catalog,
        "_read_at",
        _written_meanwhile(ReadRaceError("database changed during read")),
        provider_seed.CandidateBusyError,
        "in use",
    ),
    "the earlier store's owner holds it locked between writes": (
        pull_catalog,
        "_read_at",
        _written_meanwhile(_sqlite_error(sqlite3.SQLITE_BUSY, "database is locked")),
        provider_seed.CandidateBusyError,
        "nothing",
    ),
    "another thread of this process is at the earlier store when it is looked at": (
        pull_catalog,
        "_read_at",
        _raising(ReadTurnError("another read of the database is still open in this process")),
        provider_seed.CarryWaitsError,
        "in use",
    ),
    "another thread of this process is at the earlier store when it is copied": (
        local_sqlite.LocalSqlitePool,
        "copy_database",
        _raising(ReadTurnError("another read of the database is still open in this process")),
        provider_seed.CarryWaitsError,
        "its rows",
    ),
    "no room for the copy": (
        local_sqlite.LocalSqlitePool,
        "copy_database",
        _raising(CopyTargetError(errno.ENOSPC, "No space left on device")),
        provider_seed.CarryDeferredError,
        "its rows",
    ),
    "no room for the catalog": (
        pull_catalog,
        "_prepare_carried",
        _raising(_sqlite_error(sqlite3.SQLITE_FULL, "database or disk is full")),
        provider_seed.CarryDeferredError,
        "its rows",
    ),
    "no room for the payloads": (
        pull_catalog,
        "carry_blobs",
        _raising(
            OSError(errno.ENOSPC, "No space left on device", "/a/cache/sources/a-private-slug/blob")
        ),
        provider_seed.CarryDeferredError,
        "its rows",
    ),
    "the copy cannot be written, for no reason this build names": (
        local_sqlite.LocalSqlitePool,
        "copy_database",
        _raising(CopyTargetError(errno.EIO, "the copy could not be written")),
        CopyTargetError,
        "its rows",
    ),
    "a failure nobody expects, from SQLite": (
        pull_catalog,
        "_prepare_carried",
        _raising(sqlite3.OperationalError("near FROM: syntax error")),
        sqlite3.OperationalError,
        "its rows",
    ),
    "a failure nobody expects, from the disk": (
        pull_catalog,
        "carry_blobs",
        _raising(OSError(errno.EIO, "Input/output error")),
        OSError,
        "its rows",
    ),
}


@pytest.mark.parametrize("reason", _NOT_NOW)
def test_a_carry_that_cannot_be_made_now_leaves_the_store_unborn(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, reason: str
) -> None:
    """Neither an empty store nor a lesser one takes the place of the one to carry.

    A read answers from the earlier store where that can be read. Where it cannot
    because the store is in use, the list says so, and so does the ask for a refresh,
    which starts none. It is not the list of a repository never visited, which is what
    a reader with nothing to say it otherwise is given, and which a page has fetched. A
    write fails with the reason, however often it is made: none of these is a fault of
    the store to carry, so it is never given up on. A refresh ends as one whose cache
    cannot be written, before it asks GitHub for a page it could not keep, and no
    catalog stands in this build's store when the reason has passed: the carry is then
    made, of the store that was the best all along.

    What the refresh tells its reader is a sentence about the carry and holds none of
    the failure's own text, which can name a file below the home. It names the command
    that clears the cache only where waiting would not do: a store in use is done
    with by itself.
    """

    best = built_apart(repository, LEGACY, _filled([1, 2], fetched_at=LATER))
    lesser = built_apart(repository, _STORES["a"], _filled([8, 9], fetched_at=EARLIER))
    kept = {store: snapshot(store) for store in (best, lesser)}
    where, function, failing, heard, answered = _NOT_NOW[reason]
    readable = answered == "its rows"
    catalog = repository.home / source_pulls_catalog(SLUG)
    asked = _provider(monkeypatch, [generated_item(number) for number in (1, 2, 3)])

    with monkeypatch.context() as stopped:
        stopped.setattr(where, function, failing)
        assert _numbers(repository) == ([1, 2] if readable else None)
        if answered == "in use":
            for ask in (_envelope, _pulls_wanted, _issues_wanted):
                with pytest.raises(catalog_wait.CatalogBusyError):
                    ask(repository)
        else:
            assert (_envelope(repository)["state"] == "absent") is not readable
            if not readable:
                assert _pulls_wanted(repository) is True and _issues_wanted(repository) is True
        heard_each_time: list[BaseException] = []
        for _ in range(provider_seed.SEED_ATTEMPTS + 1):
            with pytest.raises(heard) as failed:
                write_pull_status(repository, _status(1))
            heard_each_time.append(failed.value)
            assert not catalog.exists()
        with pytest.raises(PullDataError) as refused:
            asyncio.run(refresh_pull_list(repository, "all", retry=True))
        assert refused.value.state == "cache_unwritable"
        assert asked == [], "GitHub was asked for a page that could not be kept"
        why = heard_each_time[-1]
        if isinstance(why, provider_seed.CarryDeferredError):
            told = str(refused.value)
            assert why.strerror and why.strerror in told
            assert str(why.__cause__) not in told and "a-private-slug" not in told
            waits = isinstance(why, provider_seed.CarryWaitsError)
            assert ("cache-clear" in told) is not waits
        assert not catalog.exists()
        assert not [name for name in _entries(_own(repository)) if "staged" in name]
    if readable:  # nothing wrote the earlier stores but the owner the test plays
        for store, before in kept.items():
            assert changed(before, snapshot(store)) == []
    kept = {store: snapshot(store) for store in (best, lesser)}

    assert write_pull_status(repository, _status(1))
    assert _numbers(repository) == [1, 2]
    LOCAL_SQLITE_POOL.close_all()
    for store, before in kept.items():
        assert changed(before, snapshot(store)) == []


def test_reads_leave_a_store_alone_for_a_while_after_a_carry_was_put_off(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A carry that waited out a lock is not tried again by every read that follows.

    Those reads answer from the earlier store meanwhile, and look at it once for that.
    """

    built_apart(repository, LEGACY, _filled([1, 2]))
    now = [1000.0]
    monkeypatch.setattr(provider_seed, "time", SimpleNamespace(monotonic=lambda: now[0]))
    tried: list[str] = []
    look = pull_catalog._look_at_candidate  # pyright: ignore[reportPrivateUsage]

    def busy_once(home: Path, relative: str, until: float) -> Any:
        tried.append(relative)
        if len(tried) == 1:
            raise provider_seed.CandidateBusyError(errno.EAGAIN, "in use")
        return look(home, relative, until)

    stood: list[str] = []
    stands = pull_catalog._look_where_it_stands  # pyright: ignore[reportPrivateUsage]

    def counted(home: Path, relative: str) -> provider_seed.Carriable | None:
        stood.append(relative)
        return stands(home, relative)

    monkeypatch.setattr(pull_catalog, "_look_at_candidate", busy_once)
    monkeypatch.setattr(pull_catalog, "_look_where_it_stands", counted)
    catalog = repository.home / source_pulls_catalog(SLUG)
    assert _numbers(repository) == [1, 2]
    now[0] += provider_seed.SEED_RETRY_AFTER_S - 0.5
    assert _numbers(repository) == [1, 2]
    assert (len(tried), len(stood)) == (1, 1) and not catalog.exists()
    now[0] += 1.0
    assert _numbers(repository) == [1, 2]
    assert (len(tried), len(stood)) == (2, 1) and catalog.exists()


def test_while_another_process_holds_the_store_a_read_answers_and_a_write_waits_its_turn(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The store's lock is its writers' turn: nothing is carried, or begun empty, beside it."""

    built_apart(repository, LEGACY, _filled([1, 2]))
    ensure_pulls_directory(repository.home, SLUG)
    monkeypatch.setattr(provider_seed, "SEED_READ_WAIT_S", 0.2)
    monkeypatch.setattr(pull_catalog, "DIR_LOCK_TIMEOUT_S", 0.2)
    catalog = repository.home / source_pulls_catalog(SLUG)
    with DirLock(_own(repository), MAINTENANCE_LOCK_NAME):
        assert _numbers(repository) == [1, 2]  # from the earlier store, where it stands
        with pytest.raises(DirLockTimeoutError):
            write_pull_status(repository, _status(1))
        assert not catalog.exists()
    _as_a_new_process()
    assert _numbers(repository) == [1, 2]
    assert catalog.exists()


@pytest.mark.parametrize("asked", ["by a write", "by reads"])
def test_a_store_that_cannot_be_read_and_never_changes_is_given_up_on(
    repository: ListedRepository,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    asked: str,
) -> None:
    """A wait for a store's owner ends when nothing comes of it: its files stay as they are.

    An owner that gets on with its write changes the files it works on. A store that
    cannot be read, and is the same files after as many tries as the bound allows, has
    no owner or a stalled one, which look the same from here, and waiting longer would
    keep every write out of this build's store for as long as those files lie there:
    each refresh would ask GitHub and then fail to save. So it is given up on as it
    stands, and the next best is carried, or the store begins empty. A write settles
    that in its one call; reads try once each, a while apart, and answer from the best
    store they can read meanwhile.
    """

    best = built_apart(repository, LEGACY, _filled([1, 2], fetched_at=LATER))
    lesser = built_apart(repository, _STORES["a"], _filled([8, 9], fetched_at=EARLIER))
    kept = {store: snapshot(store) for store in (best, lesser)}
    read_at = pull_catalog._read_at  # pyright: ignore[reportPrivateUsage]
    look = pull_catalog._look_at_candidate  # pyright: ignore[reportPrivateUsage]
    looked: list[str] = []

    def unreadable(home: Path, relative: str, *args: Any, **kwargs: Any) -> Any:
        if relative == legacy_pulls_catalog(SLUG):
            raise _sqlite_error(sqlite3.SQLITE_IOERR, "disk I/O error")
        return read_at(home, relative, *args, **kwargs)

    def counted(home: Path, relative: str, until: float) -> Any:
        looked.append(relative)
        return look(home, relative, until)

    monkeypatch.setattr(pull_catalog, "_read_at", unreadable)
    monkeypatch.setattr(pull_catalog, "_look_at_candidate", counted)
    now = [1000.0]
    monkeypatch.setattr(provider_seed, "time", SimpleNamespace(monotonic=lambda: now[0]))
    catalog = repository.home / source_pulls_catalog(SLUG)

    with caplog.at_level(logging.WARNING, logger=provider_seed.__name__):
        if asked == "by a write":
            assert write_pull_status(repository, _status(8))
        else:
            for _ in range(provider_seed.SEED_ATTEMPTS - 1):
                assert _numbers(repository) == [8, 9]  # from the lesser store, where it stands
                assert not catalog.exists()
                now[0] += provider_seed.SEED_RETRY_AFTER_S + 1
        assert _numbers(repository) == [8, 9] and catalog.exists()
    assert looked.count(legacy_pulls_catalog(SLUG)) == provider_seed.SEED_ATTEMPTS
    said = [record.getMessage() for record in caplog.records]
    assert len(said) == 1 and "its files do not change" in said[0]
    assert "disk I/O error" not in said[0] or "catalog.sqlite3" not in said[0]
    LOCAL_SQLITE_POOL.close_all()
    for store, before in kept.items():
        assert changed(before, snapshot(store)) == []


# How a store's owner that holds reads off is met: with less time left in an answer
# than SQLite waits for its lock, at once or once another thread had the turn at the
# store for most of the answer's wait, or by reads made alone, which have more.
_MET_WITH: dict[str, tuple[float | None, float]] = {
    "late in answers": (0.1, 0.0),
    "behind another thread, in answers": (1.0, 0.8),
    "by reads made alone": (None, 0.0),
}


@pytest.mark.parametrize("at", ["looking at it", "copying it"])
@pytest.mark.parametrize("asked", _MET_WITH)
def test_only_a_try_that_had_its_whole_wait_counts_against_an_earlier_store(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, at: str, asked: str
) -> None:
    """A try that its answer's wait cut short says nothing of the store it was at.

    The earlier store's owner holds off every read another process makes. A try with
    less time left in its answer than SQLite waits for that lock stops waiting when the
    answer's time is over, and the owner may let go a moment later. However often that
    happens, the store is in use and not given up on, and once its owner is gone its
    list is carried. A read made alone waits SQLite's whole time on each try, and a
    store whose files stay the same through as many such tries as the bound allows is
    given up on.
    """

    answer_s, behind_s = _MET_WITH[asked]
    built_apart(repository, LEGACY, _filled([1, 2]))
    if at == "copying it":
        # As for a store left with its log, which is copied and never read in place.
        monkeypatch.setattr(pull_catalog, "_look_at_candidate", lambda *_args: provider_seed.UNREAD)
    # SQLite's wait for the lock, the pool's retries and the time between looks, cut so
    # that the test is short.
    monkeypatch.setattr(local_sqlite, "BUSY_TIMEOUT_MS", 300)
    monkeypatch.setattr(local_sqlite, "_READ_RETRY_BUDGET_S", 0.5)
    monkeypatch.setattr(provider_seed, "SEED_RETRY_AFTER_S", 0.0)
    enter = local_sqlite.LocalSqlitePool._enter_ephemeral_read  # pyright: ignore[reportPrivateUsage]

    def behind_another_thread(
        pool: local_sqlite.LocalSqlitePool, home: Path, relative: str, until: float | None = None
    ) -> Any:
        # The other thread is done with the store that long into the answer's wait.
        if relative == legacy_pulls_catalog(SLUG) and catalog_wait.ends_at() is not None:
            time.sleep(max(0.0, min(behind_s, (until or 0.0) - time.monotonic())))
        return enter(pool, home, relative, until)

    late = answer_s is not None
    if answer_s is not None:
        monkeypatch.setattr(catalog_wait, "ANSWER_WAIT_S", answer_s)
    if behind_s:
        monkeypatch.setattr(
            local_sqlite.LocalSqlitePool, "_enter_ephemeral_read", behind_another_thread
        )
    catalog = repository.home / legacy_pulls_catalog(SLUG)
    with owned_by_another_process(catalog, [_ONE_MORE_ROW], reads_held_off=True):
        for _ in range(provider_seed.SEED_ATTEMPTS + 1):
            if late:
                with pytest.raises(catalog_wait.CatalogBusyError):
                    _envelope(repository)
            else:
                assert _numbers(repository) is None
    assert _numbers(repository) == ([1, 2, 99] if late else None)


def test_a_store_the_carry_gave_up_on_no_longer_answers_reads(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What this build will not carry is not what it shows.

    The store answers reads while the carry waits its turn, and is then found to be one
    this build does not keep, which changes none of its files. A read after that does
    not go on answering from it: the store this build is about to begin empty would
    take those rows away again at its first write.
    """

    built_apart(repository, LEGACY, _filled([1, 2]))
    ensure_pulls_directory(repository.home, SLUG)
    monkeypatch.setattr(provider_seed, "SEED_READ_WAIT_S", 0.2)
    now = [1000.0]
    monkeypatch.setattr(provider_seed, "time", SimpleNamespace(monotonic=lambda: now[0]))
    with DirLock(_own(repository), MAINTENANCE_LOCK_NAME):
        assert _numbers(repository) == [1, 2]

    refusal = pull_catalog.CatalogUnusableError("a table this build does not know")
    monkeypatch.setattr(pull_catalog, "_prepare_carried", _raising(refusal, times=1))
    now[0] += provider_seed.SEED_RETRY_AFTER_S + 1
    assert _numbers(repository) is None
    assert _envelope(repository)["state"] == "absent"
    assert not (repository.home / source_pulls_catalog(SLUG)).exists()


def test_an_earlier_store_that_turned_newer_is_never_this_builds_to_refuse(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A read that answers from another version's store never reports that store.

    ``newer_cache`` tells a reader to upgrade or to clear this build's data, and here
    this build has none: the catalog a newer version wrote is that version's, in its own
    store, and the reader lost nothing. The look that chooses a store to answer from
    passes over such a catalog; this is the store that became one after it was chosen.
    """

    built_apart(repository, LEGACY, _filled([1, 2], then=_newer_schema))
    (candidate,) = provider_seed.candidates(repository.home, SLUG)
    monkeypatch.setattr(provider_seed, "stand_in", lambda *_args, **_kwargs: candidate)
    assert _numbers(repository) is None
    assert _envelope(repository)["state"] == "absent"
    assert pull_catalog.catalog_refusal(repository.home, SLUG) is None
    for store in stores_at("cache_source"):
        assert store.check(repository.home, SLUG) is None
    # Whatever a read asks of the catalog, it hears that this build has none.
    with pytest.raises(FileNotFoundError):
        pull_catalog._read(  # pyright: ignore[reportPrivateUsage]
            repository.home,
            SLUG,
            pull_catalog._state,  # pyright: ignore[reportPrivateUsage]
        )


def _a_file_for_a_copy(repository: ListedRepository) -> str:
    """An empty owner-only file in this build's store, as a carry is given for its copy."""

    ensure_pulls_directory(repository.home, SLUG)
    relative = f"{source_pulls_directory(SLUG)}/.catalog.sqlite3.0123456789abcdef.staged"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    os.close(open_private_file(repository.home, relative, flags))
    return relative


# Every way this build reads a catalog another version keeps.
_READS_OF_AN_EARLIER_STORE: dict[
    str, Callable[[ListedRepository, provider_seed.Candidate], Any]
] = {
    "the look before a carry": lambda repository, candidate: pull_catalog._look_at_candidate(  # pyright: ignore[reportPrivateUsage]
        repository.home, candidate.catalog, time.monotonic() + 20.0
    ),
    "the copy of a carry": lambda repository, candidate: pull_catalog._stage_candidate(  # pyright: ignore[reportPrivateUsage]
        repository.home, candidate, _a_file_for_a_copy(repository), time.monotonic() + 20.0
    ),
    "the look before a read answers from it": lambda repository, candidate: (
        pull_catalog._look_where_it_stands(  # pyright: ignore[reportPrivateUsage]
            repository.home, candidate.catalog
        )
    ),
}


@pytest.mark.parametrize("second", _READS_OF_AN_EARLIER_STORE)
def test_no_thread_looks_at_an_earlier_store_while_another_reads_it(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, second: str
) -> None:
    """One thread of a process at a time is at a catalog another version keeps.

    Looking at a catalog's files opens and closes descriptors on them, and that drops
    the locks SQLite holds for a read another thread of the process has open on the
    same catalog, which is what keeps a live owner's checkpoint from moving pages
    under that read. So a second read of any kind waits until the first is done before
    it touches a file.
    """

    built_apart(repository, LEGACY, _filled([1, 2]))
    (candidate,) = provider_seed.candidates(repository.home, SLUG)
    order: list[str] = []
    observe = local_sqlite._observe_cold_under_private_directory  # pyright: ignore[reportPrivateUsage]

    def observed(home: Path, relative_path: str, *, write: bool) -> Any:
        if relative_path == candidate.catalog:
            order.append(f"{threading.current_thread().name} looks at its files")
        return observe(home, relative_path, write=write)

    monkeypatch.setattr(local_sqlite, "_observe_cold_under_private_directory", observed)
    reading, done = threading.Event(), threading.Event()
    failed: list[BaseException] = []

    def held(_db: sqlite3.Connection) -> None:
        reading.set()
        done.wait(20)
        order.append("the first is done")

    def run(act: Callable[[], object]) -> None:
        try:
            act()
        except BaseException as exc:
            failed.append(exc)

    read_at = pull_catalog._read_at  # pyright: ignore[reportPrivateUsage]
    first = threading.Thread(
        target=run, args=(lambda: read_at(repository.home, candidate.catalog, held),), name="first"
    )
    act = _READS_OF_AN_EARLIER_STORE[second]
    other = threading.Thread(target=run, args=(lambda: act(repository, candidate),), name="second")
    first.start()
    try:
        assert reading.wait(20)
        other.start()
        other.join(0.3)  # long enough to have looked, were it not waiting its turn
        waited = other.is_alive()
    finally:
        done.set()
        first.join(20)
        other.join(20)
    assert failed == [] and not first.is_alive() and not other.is_alive()
    assert waited
    assert order[:2] == ["first looks at its files", "the first is done"]
    assert set(order[2:]) == {"second looks at its files"}


def test_a_wait_for_this_process_own_read_is_not_held_against_an_earlier_store(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An earlier store another thread of this process is reading is as good as it was.

    The wait for a turn at it ends when a write's wait for the store's lock would, and
    not when the pool's own does. A write that met the end fails as one that cannot
    carry yet, for a reason that passes by itself. However often that happens, with the
    store's files the same each time, the store is not given up on: nothing was learnt
    about it or its owner. It is carried once the other thread is done.
    """

    built_apart(repository, LEGACY, _filled([1, 2]))
    (candidate,) = provider_seed.candidates(repository.home, SLUG)
    monkeypatch.setattr(local_sqlite, "COLD_READ_TURN_WAIT_S", 40.0)
    monkeypatch.setattr(pull_catalog, "DIR_LOCK_TIMEOUT_S", 0.2)
    reading, done = threading.Event(), threading.Event()
    failed: list[BaseException] = []

    def held(_db: sqlite3.Connection) -> None:
        reading.set()
        done.wait(30)

    def read() -> None:
        try:
            pull_catalog._read_at(repository.home, candidate.catalog, held)  # pyright: ignore[reportPrivateUsage]
        except BaseException as exc:
            failed.append(exc)

    first = threading.Thread(target=read, name="first")
    catalog = repository.home / source_pulls_catalog(SLUG)
    first.start()
    try:
        assert reading.wait(20)
        for _ in range(provider_seed.SEED_ATTEMPTS + 1):
            with pytest.raises(provider_seed.CarryWaitsError) as deferred:
                write_pull_status(repository, _status(1))
            assert not isinstance(deferred.value, provider_seed.CandidateBusyError)
            assert not catalog.exists()
    finally:
        done.set()
        first.join(20)
    assert failed == [] and not first.is_alive()
    assert write_pull_status(repository, _status(1))
    assert _numbers(repository) == [1, 2]


def test_a_carrys_copy_waits_as_long_as_its_write_does_however_long_the_lock_took(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A write waits for the store's lock and then for its turn at the store it carries.

    Each wait is a whole one. Were the copy's counted from the look before the lock, a
    write that had waited for another process would have no time left for a thread of its
    own, and would fail with nothing wrong but the hour.
    """

    built_apart(repository, LEGACY, _filled([1, 2]))
    now = [1000.0]
    monkeypatch.setattr(provider_seed, "time", SimpleNamespace(monotonic=lambda: now[0]))
    pool = local_sqlite.LocalSqlitePool
    locked = pool.initialize_from
    stage = pull_catalog._stage_candidate  # pyright: ignore[reportPrivateUsage]
    waits: list[float] = []

    def once_another_process_let_go(*args: Any, **kwargs: Any) -> Any:
        now[0] += kwargs["timeout_s"] - 1
        return locked(*args, **kwargs)

    def staged(
        home: Path, candidate: provider_seed.Candidate, to: str, until: float
    ) -> provider_seed.Carriable | None:
        waits.append(until - now[0])
        return stage(home, candidate, to, until)

    monkeypatch.setattr(pool, "initialize_from", once_another_process_let_go)
    monkeypatch.setattr(pull_catalog, "_stage_candidate", staged)
    assert write_pull_status(repository, _status(1))
    assert waits == [local_sqlite.DIR_LOCK_TIMEOUT_S]


class _AnotherThread:
    """Another thread of this process, with a read of one catalog open from come to leave."""

    def __init__(self, repository: ListedRepository, catalog: str) -> None:
        self._reading, self._done = threading.Event(), threading.Event()
        self._failed: list[BaseException] = []
        self._thread = threading.Thread(
            target=self._read, args=(repository.home, catalog), name="another"
        )

    def _read(self, home: Path, catalog: str) -> None:
        def held(_db: sqlite3.Connection) -> None:
            self._reading.set()
            self._done.wait(40)

        try:
            pull_catalog._read_at(home, catalog, held)  # pyright: ignore[reportPrivateUsage]
        except BaseException as exc:
            self._failed.append(exc)

    @property
    def here(self) -> bool:
        return self._reading.is_set()

    def come(self) -> None:
        self._thread.start()
        assert self._reading.wait(20), self._failed

    def leave(self) -> None:
        self._done.set()
        if self._thread.ident is not None:
            self._thread.join(20)
        assert self._failed == [] and not self._thread.is_alive()


@contextlib.contextmanager
def _another_thread_at(repository: ListedRepository, catalog: str) -> Generator[None]:
    """Another thread of this process reading the catalog at *catalog* until the block ends."""

    another = _AnotherThread(repository, catalog)
    try:
        another.come()
        yield
    finally:
        another.leave()


@pytest.mark.parametrize("meets", ["as it looks at the store", "as it copies the store"])
def test_a_write_waits_for_its_turn_at_an_earlier_store_as_for_the_stores_lock(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, meets: str
) -> None:
    """A write that finds another thread at the earlier store waits as it would for a lock.

    The pool's own wait for a turn suits a read with a reader behind it, and is nothing
    here; a write's is the time it waits for the store's lock. So the write is in line
    while the other thread reads, at the look before the carry or at its copy, and
    carries the store when that thread is done. It does not fail, with advice to clear
    a cache that was only in use.
    """

    built_apart(repository, LEGACY, _filled([1, 2]))
    (candidate,) = provider_seed.candidates(repository.home, SLUG)
    monkeypatch.setattr(local_sqlite, "COLD_READ_TURN_WAIT_S", 0.0)
    another = _AnotherThread(repository, candidate.catalog)
    met = threading.Event()
    take_turn = local_sqlite.LocalSqlitePool._take_turn  # pyright: ignore[reportPrivateUsage]
    stage = pull_catalog._stage_candidate  # pyright: ignore[reportPrivateUsage]

    def taken(*args: Any, **kwargs: Any) -> None:
        if threading.current_thread().name == "the write" and another.here:
            met.set()
        take_turn(*args, **kwargs)

    def staged_once_another_came(
        home: Path, candidate: provider_seed.Candidate, staged: str, until: float
    ) -> provider_seed.Carriable | None:
        another.come()
        return stage(home, candidate, staged, until)

    monkeypatch.setattr(local_sqlite.LocalSqlitePool, "_take_turn", staticmethod(taken))
    if meets == "as it copies the store":
        monkeypatch.setattr(pull_catalog, "_stage_candidate", staged_once_another_came)
    else:
        another.come()
    answers: list[object] = []

    def write() -> None:
        try:
            answers.append(write_pull_status(repository, _status(1)))
        except BaseException as exc:
            answers.append(exc)

    writing = threading.Thread(target=storage_lease.bound_cache_worker(write), name="the write")
    writing.start()
    try:
        assert met.wait(20), answers
        writing.join(0.2)  # long enough to have failed, were it not waiting for its turn
        waited = writing.is_alive()
    finally:
        another.leave()
        writing.join(20)
    assert waited and not writing.is_alive()
    assert answers == [True]
    assert _numbers(repository) == [1, 2]


# Where the rows are that a read must not deny: this build's own store, which this
# process has yet to write, or the store of an earlier version. The store's directory
# and its catalog.
_SAVED_IN: dict[str, tuple[str, str]] = {
    "this build's store": (source_pulls_directory(SLUG), source_pulls_catalog(SLUG)),
    "an earlier version's store": (LEGACY, legacy_pulls_catalog(SLUG)),
}


def _issues_window(repository: ListedRepository) -> object:
    window = CatalogFilterQuery(entity="issue", state="all", sort="created", limit=0)
    view = issue_list_route.IssueListView(repository, None, False)
    return issue_list_route.read_issue_catalog_window(view, window)


# What the routes of the two lists read before they answer, or start a job. Each is asked
# as its route asks it.
_READS_OF_A_LIST: dict[str, Callable[[ListedRepository], object]] = {
    "the window of pull requests": lambda repository: _envelope(repository),
    "what a refresh of pull requests is due to start": _pulls_wanted,
    "what a page of one keeps their list current with": lambda repository: (
        pull_list_route._attended_wanted(  # pyright: ignore[reportPrivateUsage]
            ListView(repository, None, False), pull_list_route.RefreshRequest("all")
        )
    ),
    "the window of issues": _issues_window,
    "what a refresh of issues is due to start": _issues_wanted,
}


@pytest.mark.parametrize("kept", _SAVED_IN)
def test_a_read_that_cannot_have_its_turn_says_the_catalog_is_in_use(
    repository: ListedRepository,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    kept: str,
) -> None:
    """A catalog another thread is at past a read's wait is in use, and not one never fetched.

    A read that answered "nothing is saved" would send its page to GitHub for a list
    the cache holds. So each read a list's routes make says the catalog is in use,
    which the route answers as one to ask again, and the ask a visible page sends for
    the list behind it starts nothing and reports no failure. The reads that answer as
    for no catalog still do, and leave a line in the log that says why, with no path in
    it. Once the other thread is done the rows are read.
    """

    directory, catalog = _SAVED_IN[kept]
    built_apart(repository, directory, _filled([1, 2]))
    # How long a read made alone waits, and how long an answer does with all of its reads.
    monkeypatch.setattr(local_sqlite, "COLD_READ_TURN_WAIT_S", 0.05)
    monkeypatch.setattr(provider_seed, "SEED_READ_WAIT_S", 0.05)
    monkeypatch.setattr(catalog_wait, "ANSWER_WAIT_S", 0.05)
    with _another_thread_at(repository, catalog):
        with caplog.at_level(logging.INFO, logger=pull_catalog.__name__):
            assert read_catalog(repository.home, SLUG) is None
        said = [record for record in caplog.records if record.name == pull_catalog.__name__]
        assert [record.levelno for record in said] == [logging.INFO]
        assert str(repository.home) not in said[0].getMessage()
        for read in _READS_OF_A_LIST.values():
            with pytest.raises(catalog_wait.CatalogBusyError):
                read(repository)
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger=pull_list_route.__name__):
            asyncio.run(pull_list_route._attend(ListView(repository, None, False)))  # pyright: ignore[reportPrivateUsage]
        assert [
            record for record in caplog.records if record.name == pull_list_route.__name__
        ] == []
    assert _numbers(repository) == [1, 2]
    assert _envelope(repository)["state"] != "absent"
    for read in _READS_OF_A_LIST.values():
        read(repository)


@pytest.mark.parametrize("kept", _SAVED_IN)
def test_a_list_its_owner_writes_on_every_try_is_in_use_once_the_answers_time_is_over(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, kept: str
) -> None:
    """Another process that keeps writing the catalog has it in use, as another thread here does.

    A read made alone tries again for a time of its own. One of an answer's tries until
    the answer's time is over, for this build's store and for one that stands in.
    """

    directory, _catalog = _SAVED_IN[kept]
    built_apart(repository, directory, _filled([1, 2]))
    if directory == LEGACY:
        monkeypatch.setattr(provider_seed, "private_directory_is_writable", lambda *_args: False)
    assert _numbers(repository) == [1, 2]
    monkeypatch.setattr(local_sqlite, "_READ_RETRY_BUDGET_S", 20.0)
    monkeypatch.setattr(catalog_wait, "ANSWER_WAIT_S", 0.05)
    with monkeypatch.context() as writing:
        # Every look at the files after a read finds them changed under it.
        writing.setattr(local_sqlite, "_reobserve_fast", lambda _path: None)
        asked = time.monotonic()
        for read in _READS_OF_A_LIST.values():
            with pytest.raises(catalog_wait.CatalogBusyError):
                read(repository)
        assert time.monotonic() - asked < 10
    assert _numbers(repository) == [1, 2]


@pytest.mark.parametrize("asked", _READS_OF_A_LIST)
@pytest.mark.parametrize("kept", _SAVED_IN)
def test_every_wait_of_one_answer_ends_when_its_first_does(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, kept: str, asked: str
) -> None:
    """However many reads an answer makes, and steps they take, it waits as long as one.

    An answer reads how the last refresh ended and the list, and where an earlier
    version's store is still to be carried its first read may wait to look at that store,
    for this build's store's lock, and to copy it. The page gives all of it one deadline.
    """

    directory, _catalog = _SAVED_IN[kept]
    built_apart(repository, directory, _filled([1, 2]))
    pool = local_sqlite.LocalSqlitePool
    ends: list[float | None] = []

    def until(wait: str, of: Callable[..., Any]) -> Callable[..., Any]:
        def waits(*args: Any, **kwargs: Any) -> Any:
            given = kwargs[wait]
            ends.append(time.monotonic() + given if wait == "timeout_s" else given)
            return of(*args, **kwargs)

        return waits

    for step, wait in (
        ("read_connection", "turn_until"),
        ("copy_database", "turn_until"),
        ("initialize_from", "timeout_s"),
    ):
        monkeypatch.setattr(pool, step, until(wait, getattr(pool, step)))
    _READS_OF_A_LIST[asked](repository)
    first = ends[0]
    assert first is not None and len(ends) > 1
    # Half a second for a test held up between a time taken and the step it is given to.
    assert all(end is not None and end < first + 0.5 for end in ends), [
        end - first if end is not None else None for end in ends
    ]


# Each list's refresh as its job runs it: its module, how that module keeps the way a
# refresh ended, and the refresh.
_REFRESHES: dict[
    str, tuple[ModuleType, str, Callable[[ListedRepository], Coroutine[Any, Any, object]]]
] = {
    "pull requests": (
        pull_list_refresh,
        "write_list_refresh",
        lambda repository: refresh_pull_list(repository, "all", retry=True),
    ),
    "issues": (
        issue_list_refresh,
        "write_issue_list_refresh",
        lambda repository: issue_list_refresh.refresh_issue_list(repository, "all", retry=True),
    ),
}


@pytest.mark.parametrize("of", _REFRESHES)
def test_a_refresh_that_waited_for_this_builds_own_store_names_no_command(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, of: str
) -> None:
    """A store in use for longer than a write waits is no reason to clear it.

    Another thread of this process is at this build's own store, so the refresh cannot
    tell what is saved there. It ends before it asks GitHub, and tells its reader to try
    again: that read ends by itself, and the command that clears the cache, which other
    refusals name, would throw away what is saved for nothing.
    """

    module, kept, refresh = _REFRESHES[of]
    built_apart(repository, source_pulls_directory(SLUG), _filled([1, 2]))
    monkeypatch.setattr(catalog_wait, "DIR_LOCK_TIMEOUT_S", 0.05)
    asked = AssertionError("GitHub was asked for a page that could not be kept")
    monkeypatch.setattr(module, "active_account", _raising(asked))
    another = _AnotherThread(repository, source_pulls_catalog(SLUG))
    keep = getattr(module, kept)

    def keep_once_it_left(*args: Any, **kwargs: Any) -> None:
        # What is kept of the failure is a write, which waits for every read to end.
        another.leave()
        keep(*args, **kwargs)

    monkeypatch.setattr(module, kept, keep_once_it_left)
    try:
        another.come()
        with pytest.raises(PullDataError) as refused:
            asyncio.run(refresh(repository))
    finally:
        another.leave()
    assert refused.value.state == "cache_unwritable"
    told = str(refused.value)
    assert told.endswith(". Retry in a moment") and "cache-clear" not in told
    assert _numbers(repository) == [1, 2]


def test_a_write_held_up_by_the_catalogs_owner_tells_its_reader_plainly_and_logs_why(
    repository: ListedRepository,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """What stopped a read that a write made alone is for the log, and not for its reader.

    The catalog's owner holds off every read another process makes, and the read gives
    up. What stopped its last try is the pool's own wording, which tells a reader
    nothing: the reader is told to retry, in a sentence of its own, and the line logged
    for the read names what stopped it.
    """

    built_apart(repository, source_pulls_directory(SLUG), _filled([1, 2]))
    # SQLite's wait for the owner's lock, cut so that the test is short.
    monkeypatch.setattr(local_sqlite, "BUSY_TIMEOUT_MS", 100)
    catalog = repository.home / source_pulls_catalog(SLUG)
    with (
        owned_by_another_process(catalog, [_ONE_MORE_ROW], reads_held_off=True),
        caplog.at_level(logging.INFO, logger=pull_catalog.__name__),
        pytest.raises(ReadRaceError) as held,
    ):
        pull_catalog._read(repository.home, SLUG, pull_catalog._state)  # pyright: ignore[reportPrivateUsage]
    why = str(held.value.__cause__)
    told = str(
        cache_unwritable(
            "the changed files of pull request #7",
            held.value,
            source=repository.source,
            checkout=repository.checkout,
        )
    )
    assert why and why not in told and told.endswith(". Retry in a moment")
    assert why in caplog.text


def _both_lists(
    repository: ListedRepository, then: Callable[[ListedRepository], None] = lambda _apart: None
) -> None:
    """This build's own store, whole and fresh, as an earlier process of this build left it."""

    def issues(apart: ListedRepository) -> None:
        seed_issue_catalog(apart, default_issue_items())
        then(apart)

    built_apart(repository, source_pulls_directory(SLUG), _filled([1, 2], then=issues))


@pytest.mark.parametrize("meets", ["as it begins", "once it knows the account"])
@pytest.mark.parametrize("of", _REFRESHES)
def test_a_refresh_waits_for_this_builds_own_store_and_goes_on_from_what_it_holds(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, of: str, meets: str
) -> None:
    """A read that another thread holds up is waited for, as the refresh's writes would be.

    The list is whole and fresh, so GitHub has nothing to be asked for. Read as one never
    fetched, it would be asked for the first page, and the page would then be refused, as
    the store holds the list it began from. The pool's own wait for a turn suits a read
    with a reader behind it, and is nothing here.
    """

    module, _kept, _retry = _REFRESHES[of]
    refresh = {
        "pull requests": lambda: refresh_pull_list(repository, "all"),
        "issues": lambda: issue_list_refresh.refresh_issue_list(repository, "all"),
    }[of]
    _both_lists(repository)
    monkeypatch.setattr(local_sqlite, "COLD_READ_TURN_WAIT_S", 0.01)
    another = _AnotherThread(repository, source_pulls_catalog(SLUG))
    soon = threading.Timer(0.3, another.leave)

    def comes() -> None:
        another.come()
        soon.start()

    async def account() -> str:
        if meets == "once it knows the account":
            comes()
        return READER

    monkeypatch.setattr(module, "active_account", account)
    monkeypatch.setattr(module, "_read_page", _raising(AssertionError("GitHub was asked")))
    try:
        if meets == "as it begins":
            comes()
        state = asyncio.run(refresh())
    finally:
        soon.join(20)
        another.leave()
    assert state.cached["all"] == {"pull requests": 2, "issues": len(default_issue_items())}[of]


@pytest.mark.parametrize("of", _REFRESHES)
def test_a_refresh_is_held_by_a_limit_it_had_to_wait_to_read(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, of: str
) -> None:
    """GitHub's limit is read again before every page, and one that is in use holds as well."""

    module, kept, _retry = _REFRESHES[of]

    def limited(apart: ListedRepository) -> None:
        stamp = PullRefreshStamp(
            outcome="rate_limited",
            at=utc_stamp(FETCHED_AT),
            reset_at=utc_stamp(FETCHED_AT + timedelta(hours=1)),
        )
        getattr(module, kept)(apart.home, apart.slug, "all", stamp)

    _both_lists(repository, limited)
    monkeypatch.setattr(local_sqlite, "COLD_READ_TURN_WAIT_S", 0.01)
    another = _AnotherThread(repository, source_pulls_catalog(SLUG))
    soon = threading.Timer(0.3, another.leave)

    def as_a_page_is_due() -> tuple[PullListName, int]:
        another.come()
        soon.start()
        return "all", 500

    async def account() -> str:
        return READER

    monkeypatch.setattr(module, "active_account", account)
    monkeypatch.setattr(module, "_read_page", _raising(AssertionError("GitHub was asked")))
    refresh = {
        "pull requests": refresh_pull_list,
        "issues": issue_list_refresh.refresh_issue_list,
    }[of]
    try:
        with pytest.raises(PullDataError) as held:
            asyncio.run(refresh(repository, "all", demand=as_a_page_is_due, retry=True))
    finally:
        soon.join(20)
        another.leave()
    assert held.value.state == "rate_limited"


def _killed_in_a_write(repository: ListedRepository, catalog: str) -> None:
    """Whoever wrote the catalog at *catalog* was killed inside a transaction, journal and all."""

    with left_in_the_middle_of_a_write(repository.home / catalog, [("DELETE FROM pulls", [])]):
        pass


def test_this_builds_store_is_whole_again_when_its_list_is_next_read_after_a_crash(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A writer killed inside a transaction leaves this build's store to be rolled back.

    Only an open that may write rolls it back, and the list's read makes one, as it does
    to bring an older catalog to this build's schema. So the rows are there again with
    no refresh, and GitHub is asked for nothing: the store is neither in use for as long
    as the journal lies there nor a repository never fetched.
    """

    built_apart(repository, source_pulls_directory(SLUG), _filled([1, 2]))
    _killed_in_a_write(repository, source_pulls_catalog(SLUG))
    assert read_catalog(repository.home, SLUG) is None  # a read alone rolls nothing back
    answered = _envelope(repository)
    assert answered["state"] != "absent"
    assert sorted(row["number"] for row in answered["rows"]) == [1, 2]


@pytest.mark.parametrize("of", _REFRESHES)
def test_a_refresh_finds_what_this_builds_store_held_when_its_writer_was_killed(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, of: str
) -> None:
    """A reader's Retry is not refused there, and the store is whole before GitHub is asked.

    The refresh is due, since no read tells what is saved. Its job opens the store for
    writing first, which rolls the dead writer's transaction back, and then goes on from
    the list the store held, however GitHub answers.
    """

    module, _kept, refresh = _REFRESHES[of]
    _both_lists(repository)
    _killed_in_a_write(repository, source_pulls_catalog(SLUG))
    wanted = {"pull requests": _pulls_wanted, "issues": _issues_wanted}[of]
    assert wanted(repository, retry=True) is True
    saved: list[object] = []

    async def offline() -> str:
        saved.append(_numbers(repository))
        raise PullDataError("network_error", "GitHub did not answer")

    monkeypatch.setattr(module, "active_account", offline)
    with pytest.raises(PullDataError) as failed:
        asyncio.run(refresh(repository))
    assert failed.value.state == "network_error"
    assert saved == [[1, 2]]


def test_an_earlier_store_left_in_a_write_shows_why_this_build_cannot_carry_it(
    repository: ListedRepository,
) -> None:
    """Where the cache cannot be written, that is what the reader is told.

    The earlier store's journal is rolled back in the copy a carry makes, and here no
    copy can be made. Nothing uses that store, so the list does not say it is in use,
    which would refuse every refresh: the refresh starts, and ends with the reason that
    this build's store cannot be written.
    """

    require_mode_denials()
    built_apart(repository, LEGACY, _filled([1, 2]))
    _killed_in_a_write(repository, legacy_pulls_catalog(SLUG))
    source = _source(repository)
    source.chmod(0o500)
    try:
        for _ in range(2):
            assert _envelope(repository)["state"] == "absent"
        assert _pulls_wanted(repository, retry=True) is True
        with pytest.raises(PullDataError) as refused:
            asyncio.run(refresh_pull_list(repository, "all", retry=True))
    finally:
        source.chmod(0o700)
    assert refused.value.state == "cache_unwritable"
    assert "Retry in a moment" not in str(refused.value)
    assert _envelope(repository)["state"] == "absent"


def test_a_directory_others_can_read_above_the_stores_is_not_held_against_them(
    repository: ListedRepository,
) -> None:
    """What is wrong on this build's side of a carry is no judgment of the other side.

    The source's directory is the one every store of the source is below, this build's
    too. While others can read it, nothing below it reads as private, and a read
    answers as on any build. A write puts it right, as a write always did, and the
    earlier store is then carried: it was never looked at while the fault was this
    build's to mend, so nothing was held against it.
    """

    earlier = built_apart(repository, LEGACY, _filled([1, 2]))
    theirs = snapshot(earlier)
    source = _source(repository)
    source.chmod(0o750)
    try:
        assert _numbers(repository) is None
        assert not _own(repository).exists()
        assert write_pull_status(repository, _status(1))
        assert stat.S_IMODE(source.stat().st_mode) == 0o700
    finally:
        source.chmod(0o700)
    assert _numbers(repository) == [1, 2]
    LOCAL_SQLITE_POOL.close_all()
    assert changed(theirs, snapshot(earlier)) == []


def _store_made_first(repository: ListedRepository) -> Path:
    ensure_pulls_directory(repository.home, SLUG)
    return _own(repository)


def _source(repository: ListedRepository) -> Path:
    return repository.home / "sources" / SLUG


# Which directory refuses writes: this build's store, which a write made and something
# closed since, or the source's, as in a cache that is read-only throughout.
_UNWRITABLE: dict[str, Callable[[ListedRepository], Path]] = {
    "this build's store": _store_made_first,
    "the whole source": _source,
}


@pytest.mark.parametrize("which", _UNWRITABLE)
def test_a_store_that_cannot_be_written_shows_what_the_earlier_version_kept(
    repository: ListedRepository,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    which: str,
) -> None:
    """A cache this process may not write shows what was saved in it, and says nothing.

    The version before read its list from the store it wrote, so this one reads that
    store where it stands until it can carry it. Nothing is written or created for
    that, a payload reads as one never fetched, a write fails as on any cache that
    cannot be written, and the earlier store is not judged for a carry at all: nothing
    can be carried while this one cannot be written, and nothing held against it.
    """

    earlier = built_apart(repository, LEGACY, _filled([1, 2]))
    refusing = _UNWRITABLE[which](repository)
    judged: list[str] = []
    look = pull_catalog._look_at_candidate  # pyright: ignore[reportPrivateUsage]

    def counted(home: Path, relative: str, until: float) -> Any:
        judged.append(relative)
        return look(home, relative, until)

    monkeypatch.setattr(pull_catalog, "_look_at_candidate", counted)
    catalog = repository.home / source_pulls_catalog(SLUG)
    refusing.chmod(0o500)
    try:
        before = snapshot(_source(repository))
        with caplog.at_level(logging.DEBUG, logger=provider_seed.__name__):
            for _ in range(3):
                assert _numbers(repository) == [1, 2]
                _as_a_new_process()
        assert [record for record in caplog.records if record.levelno >= logging.WARNING] == []
        store = catalog_blob_store(repository.home, SLUG)
        assert store.read_bytes(PULL_RECORD_BLOB_KIND, "1", max_bytes=PAYLOAD_MAX).status == (
            "missing"
        )
        assert store.read_stamp(PULL_RECORD_BLOB_KIND, "1") is None
        # What is asked of the catalog a write would touch is never asked of theirs.
        with monkeypatch.context() as own_only:
            asked_of_theirs = AssertionError("an earlier store was asked about this build's")
            own_only.setattr(provider_seed, "stand_in", _raising(asked_of_theirs))
            assert pull_catalog.upgrade_catalog(repository) is False
            assert pull_catalog.catalog_refusal(repository.home, SLUG) is None
        if which == "this build's store" or modes_deny():
            # The directory's own refusal, or the home's that it cannot make one there.
            with pytest.raises((PermissionError, PrivateStorageError)):
                write_pull_status(repository, _status(1))
        assert judged == [] and not catalog.exists()
        assert changed(before, snapshot(_source(repository))) == []
    finally:
        refusing.chmod(0o700)
    theirs = snapshot(earlier)
    _as_a_new_process()
    assert _numbers(repository) == [1, 2]
    assert catalog.exists() and _read_payload(repository, 1) == ("ok", _payload(1))
    LOCAL_SQLITE_POOL.close_all()
    assert changed(theirs, snapshot(earlier)) == []


@pytest.mark.parametrize("owner", OWNERS)
def test_a_store_left_with_its_log_stands_in_where_no_copy_of_it_can_be_made(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, owner: str
) -> None:
    """A stopped server's store answers reads where it stands, with no copy and no write.

    Every server leaves its store with a log. On a disk with no room, the temporary
    folder's included, this build can neither carry that store nor copy it to read it,
    and the version before showed its list all the same. So the read goes to the store
    where it stands: what the log holds is shown, whatever the store's size, and no
    byte of the earlier store is written.
    """

    require_no_fchown_by_sqlite()
    earlier = built_apart(repository, OWNERS[owner], _filled([1, 2]))
    with owned_by_another_process(earlier / "catalog.sqlite3", [_ONE_MORE_ROW]):
        pass
    theirs = snapshot(earlier)
    no_room = OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
    monkeypatch.setattr(provider_seed, "_could_be_written", lambda _home, _slug: False)
    monkeypatch.setattr(sqlite_access, "COPY_MAX_BYTES", 100)
    monkeypatch.setattr(sqlite_access, "_private_copy", _raising(no_room))
    for _ in range(2):
        assert _numbers(repository) == [1, 2, 99]
        _as_a_new_process()
    assert not _own(repository).exists()
    LOCAL_SQLITE_POOL.close_all()
    assert changed(theirs, snapshot(earlier)) == []


def test_a_failure_nobody_expects_is_said_once_for_a_read(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    built_apart(repository, LEGACY, _filled([1, 2]))
    failure = OSError(errno.EIO, "Input/output error")
    monkeypatch.setattr(pull_catalog, "carry_blobs", _raising(failure, times=1))
    with caplog.at_level(logging.WARNING, logger=provider_seed.__name__):
        assert _numbers(repository) == [1, 2]
        assert _numbers(repository) == [1, 2]
    assert not (repository.home / source_pulls_catalog(SLUG)).exists()
    said = [record.getMessage() for record in caplog.records]
    assert len(said) == 1 and "a later read tries again" in said[0]


# ── Never on the event loop ─────────────────────────────────────────────────


def test_nothing_is_carried_on_the_event_loop(repository: ListedRepository) -> None:
    """A read there answers without the rows, and the next read off the loop has them.

    A write there would have to begin the store empty beside rows it could carry, which
    would leave them behind for good, so it is refused and creates nothing.
    """

    earlier = built_apart(repository, LEGACY, _filled([1, 2]))
    theirs = snapshot(earlier)

    async def on_the_loop() -> None:
        assert _numbers(repository) is None
        with pytest.raises(provider_seed.BirthOnEventLoopError):
            write_pull_status(repository, _status(1))
        assert not _own(repository).exists()
        assert await asyncio.to_thread(_numbers, repository) == [1, 2]
        # Born now: reads and writes on the loop are what they were before.
        assert _numbers(repository) == [1, 2]
        assert write_pull_status(repository, _status(2))

    asyncio.run(on_the_loop())
    assert changed(theirs, snapshot(earlier)) == []


def test_a_write_on_the_event_loop_with_nothing_to_carry_is_what_it_was(
    repository: ListedRepository,
) -> None:
    async def on_the_loop() -> bool:
        return write_pull_status(repository, _status(1))

    assert asyncio.run(on_the_loop())
    assert read_pull_status(repository.home, SLUG, 1) == _status(1)


# ── Bounds ────────────────────────────────────────────────────────────────


def test_a_catalog_over_the_bound_is_left_where_it_is(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    earlier = built_apart(repository, LEGACY, _filled([1, 2]))
    theirs = snapshot(earlier)
    size = (earlier / "catalog.sqlite3").stat().st_size
    monkeypatch.setattr(provider_seed, "SEED_CATALOG_MAX_BYTES", size - 1)
    assert _numbers(repository) is None
    assert not _own(repository).exists()
    monkeypatch.setattr(provider_seed, "SEED_CATALOG_MAX_BYTES", size)
    _as_a_new_process()
    assert _numbers(repository) == [1, 2]
    assert changed(theirs, snapshot(earlier)) == []


# More stores than are opened, and how many of them are.
_MANY_STORES = 6
_STORES_OPENED = 3


def _many_stores(repository: ListedRepository, *, last: int | None) -> list[Path]:
    """Stores of that many other formats, each with a list of one pull request.

    Store *last* is the one whose list was fetched last, and which was written last.
    """

    stores: list[Path] = []
    for index in range(_MANY_STORES):
        fetched_at = LATER if index == last else f"2026-08-0{index + 1}T12:00:00Z"
        store = built_apart(
            repository,
            store_of_format(SLUG, f"github-c7-{index:012x}"),
            _filled([index + 1], fetched_at=fetched_at),
        )
        written = 1_700_000_000 + (1000 if index == last else index)
        os.utime(store / "catalog.sqlite3", (written, written))
        stores.append(store)
    return stores


@pytest.mark.parametrize("last", range(_MANY_STORES))
def test_of_more_stores_than_are_opened_the_one_written_last_is_carried(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, last: int
) -> None:
    """However many formats left a store, a bounded number is opened, and never by chance.

    A directory lists its entries in no order, so which stores are opened is decided by
    when each was written: a list is no older than the last write of the catalog that
    holds it, so the list fetched last is in a store written last, whichever that is.
    """

    _many_stores(repository, last=last)
    looked: list[str] = []
    look = pull_catalog._look_at_candidate  # pyright: ignore[reportPrivateUsage]

    def counted(home: Path, relative: str, until: float) -> Any:
        looked.append(relative)
        return look(home, relative, until)

    monkeypatch.setattr(pull_catalog, "_look_at_candidate", counted)
    monkeypatch.setattr(provider_seed, "SEED_STORES_MAX", _STORES_OPENED)
    assert _numbers(repository) == [last + 1]
    assert len(looked) == _STORES_OPENED


@pytest.mark.parametrize("cleared_in", range(_MANY_STORES))
def test_of_more_stores_than_are_opened_a_reset_in_any_is_kept(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, cleared_in: int
) -> None:
    """A Reset is a record in one store, and every store's is read, opened or not."""

    stores = _many_stores(repository, last=None)
    shutil.rmtree(stores[cleared_in])

    def cleared(apart: ListedRepository) -> None:
        seed_catalog(apart, [generated_item(9)], fetched_at=EARLIER)
        assert clear_pulls(apart.home, apart.slug) > 0

    built_apart(repository, store_of_format(SLUG, f"github-c7-{cleared_in:012x}"), cleared)
    monkeypatch.setattr(provider_seed, "SEED_STORES_MAX", _STORES_OPENED)
    assert _numbers(repository) is None
    assert not (repository.home / source_pulls_catalog(SLUG)).exists()


def test_the_payloads_observed_last_are_carried_and_the_rest_read_as_never_fetched(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Past the bound a payload is fetched again when wanted: its pointer is not carried."""

    numbers = [1, 2, 3, 4, 5, 6]

    def with_payloads(apart: ListedRepository) -> None:
        for number in numbers:
            _put(apart, number, observed_at=f"2026-08-0{number}T12:00:00Z")

    earlier = built_apart(repository, LEGACY, _filled([9], fetched_at=EARLIER, then=with_payloads))
    theirs = snapshot(earlier)
    monkeypatch.setattr(provider_seed, "SEED_BLOBS_MAX", 3)

    assert _numbers(repository) == [9]
    read = {number: _read_payload(repository, number) for number in [*numbers, 9]}
    assert read == {
        **dict.fromkeys((1, 2, 3), ("missing", None)),
        **{number: ("ok", _payload(number)) for number in (9, 6, 5)},
        4: ("missing", None),
    }
    blobs = repository.home / source_pulls_blobs(SLUG)
    assert len(list(blobs.rglob("*.json"))) == 3
    LOCAL_SQLITE_POOL.close_all()
    assert changed(theirs, snapshot(earlier)) == []


def test_no_kind_of_payload_takes_the_place_of_another(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Kinds take turns, so what a store has one of is carried whatever else it has more of.

    The most recently observed of every kind together would be the pull request payloads
    alone here, and the repository's one payload, observed before them all, would be
    fetched again.
    """

    # Each kind's entities, the most recently observed first.
    kept = {
        "one of a repository": ["only"],
        "a pull request's files": ["5", "4", "3", "2", "1"],
        PULL_RECORD_BLOB_KIND: ["5", "4", "3", "2", "1", "9"],
    }
    months = {"one of a repository": "06", "a pull request's files": "07"}

    def with_payloads(apart: ListedRepository) -> None:
        for number in range(1, 6):
            _put(apart, number, observed_at=f"2026-08-0{number}T12:00:00Z")
        for kind, month in months.items():
            for key in kept[kind]:
                day = key if key.isdigit() else "1"
                observed_at = f"2026-{month}-0{day}T12:00:00Z"
                put_raw_blob(
                    apart.home, SLUG, kind, key, f"{kind} {key}".encode(), observed_at=observed_at
                )

    earlier = built_apart(
        repository, LEGACY, _filled([9], fetched_at="2026-07-20T12:00:00Z", then=with_payloads)
    )
    theirs = snapshot(earlier)
    bound = 7
    monkeypatch.setattr(provider_seed, "SEED_BLOBS_MAX", bound)

    assert _numbers(repository) == [9]
    store = catalog_blob_store(repository.home, SLUG)
    carried = {
        kind: [
            key for key in keys if store.read_bytes(kind, key, max_bytes=PAYLOAD_MAX).status == "ok"
        ]
        for kind, keys in kept.items()
    }
    assert sum(len(keys) for keys in carried.values()) == bound
    deepest = max(len(keys) for keys in carried.values())
    for kind, keys in kept.items():
        assert carried[kind] == keys[: len(carried[kind])], f"{kind}: its most recent"
        assert len(carried[kind]) in (len(keys), deepest, deepest - 1), f"{kind}: its turns"
    LOCAL_SQLITE_POOL.close_all()
    assert changed(theirs, snapshot(earlier)) == []


def _a_pointer_of_a_size_below_nothing(apart: ListedRepository) -> None:
    """The pointer observed last says its payload is smaller than empty."""

    LOCAL_SQLITE_POOL.close_all()
    with contextlib.closing(sqlite3.connect(_own(apart) / "catalog.sqlite3")) as db, db:
        db.execute(
            "INSERT INTO blob_meta(kind, entity_key, revision, blob_sha256, byte_size, reader, "
            "observed_at) VALUES (?, 'none', '', ?, ?, '', '2026-08-10T12:00:00Z')",
            (PULL_RECORD_BLOB_KIND, hashlib.sha256(b"none").hexdigest(), -(1 << 40)),
        )


@pytest.mark.parametrize("pointers", ["as a build writes them", "one of a size below nothing"])
def test_payloads_are_carried_up_to_a_number_of_bytes(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, pointers: str
) -> None:
    def with_payloads(apart: ListedRepository) -> None:
        for number in (1, 2, 3):
            _put(apart, number, observed_at=f"2026-08-0{number}T12:00:00Z")
        if pointers == "one of a size below nothing":
            _a_pointer_of_a_size_below_nothing(apart)

    built_apart(
        repository, LEGACY, _filled([9], fetched_at="2026-08-09T12:00:00Z", then=with_payloads)
    )
    monkeypatch.setattr(provider_seed, "SEED_BLOB_BYTES_MAX", len(_payload(9)) + len(_payload(3)))
    assert _numbers(repository) == [9]
    assert {number: _read_payload(repository, number)[0] for number in (9, 3, 2, 1)} == {
        9: "ok",
        3: "ok",
        2: "missing",
        1: "missing",
    }


def test_a_payload_too_large_for_what_is_left_does_not_end_the_carry_of_smaller_ones(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The byte bound passes over the payload that does not fit, and goes on to those that do."""

    large = b'{"kept": "' + b"x" * 4096 + b'"}'

    def with_payloads(apart: ListedRepository) -> None:
        _put(apart, 1, observed_at="2026-08-01T12:00:00Z")
        put_raw_blob(
            apart.home,
            apart.slug,
            PULL_RECORD_BLOB_KIND,
            "2",
            large,
            observed_at="2026-08-02T12:00:00Z",
        )
        _put(apart, 3, observed_at="2026-08-03T12:00:00Z")

    built_apart(
        repository, LEGACY, _filled([9], fetched_at="2026-08-09T12:00:00Z", then=with_payloads)
    )
    room = sum(len(_payload(number)) for number in (9, 3, 1))
    assert room < len(large)
    monkeypatch.setattr(provider_seed, "SEED_BLOB_BYTES_MAX", room)
    assert _numbers(repository) == [9]
    assert {number: _read_payload(repository, number)[0] for number in (9, 3, 2, 1)} == {
        9: "ok",
        3: "ok",
        2: "missing",
        1: "ok",
    }


def _remove_the_file(blob: Path) -> None:
    blob.unlink()


def _other_bytes(blob: Path) -> None:
    blob.write_bytes(b"x" * blob.stat().st_size)


def _another_length(blob: Path) -> None:
    blob.write_bytes(blob.read_bytes() + b" ")


def _readable_by_others(blob: Path) -> None:
    os.chmod(blob, 0o644)


def _a_second_link(blob: Path) -> None:
    os.link(blob, blob.with_name("another-name"))


def _a_link_to_elsewhere(blob: Path) -> None:
    elsewhere = blob.parent.parent / "elsewhere"
    os.rename(blob, elsewhere)
    os.symlink(elsewhere, blob)


_NOT_THE_PAYLOAD: dict[str, Callable[[Path], None]] = {
    "missing": _remove_the_file,
    "other bytes": _other_bytes,
    "another length": _another_length,
    "readable by others": _readable_by_others,
    "a second link": _a_second_link,
    "a link to elsewhere": _a_link_to_elsewhere,
}


@pytest.mark.parametrize("fault", _NOT_THE_PAYLOAD)
def test_a_payload_that_is_not_what_its_pointer_names_is_left_behind(
    repository: ListedRepository, fault: str
) -> None:
    """It reads here as never fetched, not as damaged, and the earlier file is not touched."""

    def with_a_bad_payload(apart: ListedRepository) -> None:
        _put(apart, 2)
        LOCAL_SQLITE_POOL.close_all()
        _NOT_THE_PAYLOAD[fault](_put(apart, 3))

    earlier = built_apart(repository, LEGACY, _filled([1], then=with_a_bad_payload))
    theirs = snapshot(earlier)
    assert _numbers(repository) == [1]
    assert {number: _read_payload(repository, number) for number in (1, 2, 3)} == {
        1: ("ok", _payload(1)),
        2: ("ok", _payload(2)),
        3: ("missing", None),
    }
    LOCAL_SQLITE_POOL.close_all()
    assert changed(theirs, snapshot(earlier)) == []


def test_a_carried_payload_is_a_private_file_of_this_builds_own(
    repository: ListedRepository,
) -> None:
    """A copy, never a link: the earlier store's file keeps its one name."""

    earlier = built_apart(repository, LEGACY, _filled([1]))
    assert _read_payload(repository, 1) == ("ok", _payload(1))
    relative = blob_relative_path("blobs", _sha256(_payload(1)))
    mine, theirs = _own(repository) / relative, earlier / relative
    assert mine.stat().st_ino != theirs.stat().st_ino
    assert mine.stat().st_nlink == theirs.stat().st_nlink == 1
    assert mine.stat().st_mode & 0o777 == 0o600


# ── Several at once, and a crash at any step ─────────────────────────────────


_OPEN = """
import json, logging, sys
from pathlib import Path

from metabrowser.builtin_plugins.github import provider_format, provider_seed, pull_catalog
from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL
from metabrowser.cache.paths import source_pulls_directory

home, slug, build = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
if build == "other-shapes":
    # A build one of whose models differs: another provider format over the same tables.
    provider_format.PROVIDER_SHAPES = "f" * 64

carried = []


class Carried(logging.Handler):
    def emit(self, record):
        if record.getMessage().startswith("carried"):
            carried.append(record.getMessage())


logging.getLogger(provider_seed.__name__).addHandler(Carried())
logging.getLogger(provider_seed.__name__).setLevel(logging.INFO)
sys.stdin.readline()
state = pull_catalog.read_catalog(home, slug)
rows = None
if state is not None:
    rows = sorted(row["number"] for row in pull_catalog.catalog_window(home, slug, "all", limit=100)[1])
LOCAL_SQLITE_POOL.close_all()
print(json.dumps({
    "format": provider_format.format_id(),
    "store": source_pulls_directory(slug),
    "rows": rows,
    "carried": len(carried),
}))
"""


def _open_at_once(home: Path, builds: list[str]) -> list[dict[str, Any]]:
    """Each of *builds* reads the repository in a process of its own, all at one moment."""

    running = [
        subprocess.Popen(
            [sys.executable, "-c", _OPEN, str(home), SLUG, build],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=dict(os.environ),
        )
        for build in builds
    ]
    reports = []
    for process in running:  # every interpreter is up and has imported: let them go
        assert process.stdin is not None
        process.stdin.write("\n")
        process.stdin.flush()
    for build, process in zip(builds, running, strict=True):
        out, err = process.communicate(timeout=45)
        assert process.returncode == 0, f"{build} failed:\nstdout={out}\nstderr={err}"
        reports.append(json.loads(out.splitlines()[-1]))
    return reports


def test_first_opens_by_several_processes_carry_once(repository: ListedRepository) -> None:
    """Every process reads the rows, one of them carried them, and the store is whole."""

    numbers = list(range(1, 41))
    earlier = built_apart(repository, LEGACY, _filled(numbers))
    theirs = snapshot(earlier)

    reports = _open_at_once(repository.home, ["this-build"] * 6)

    assert [report["rows"] for report in reports] == [numbers] * 6
    assert sum(report["carried"] for report in reports) == 1
    assert not [name for name in _entries(_own(repository)) if "staged" in name]
    assert _numbers(repository) == numbers
    LOCAL_SQLITE_POOL.close_all()
    assert changed(theirs, snapshot(earlier)) == []


def test_first_opens_by_two_builds_each_carry_into_their_own_store(
    repository: ListedRepository,
) -> None:
    """Two formats open one repository at once: each gets the rows, in its own store."""

    numbers = list(range(1, 41))
    earlier = built_apart(
        repository, LEGACY, _filled(numbers, then=lambda apart: make_released_catalog(apart))
    )
    theirs = snapshot(earlier)

    builds = ["this-build", "other-shapes"] * 3
    reports = _open_at_once(repository.home, builds)

    assert [report["rows"] for report in reports] == [numbers] * 6
    stores = {report["format"]: report["store"] for report in reports}
    assert len(stores) == len(set(stores.values())) == 2
    assert stores[provider_format.format_id()] == source_pulls_directory(SLUG)
    for build in ("this-build", "other-shapes"):
        carried = [
            report["carried"] for report, name in zip(reports, builds, strict=True) if name == build
        ]
        assert sum(carried) == 1
    for store in stores.values():
        with contextlib.closing(sqlite3.connect(repository.home / store / "catalog.sqlite3")) as db:
            assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
            assert sorted(n for (n,) in db.execute("SELECT number FROM pulls")) == numbers
    assert changed(theirs, snapshot(earlier)) == []


_CRASH = """
import os, sys
from pathlib import Path

from metabrowser.builtin_plugins.github import provider_seed, pull_catalog, pull_record
from metabrowser.cache import local_sqlite
from metabrowser.cache.paths import source_pulls_catalog

home, slug, step = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
catalog = home / source_pulls_catalog(slug)


def die(*_args, **_kwargs):
    os._exit(70)


def die_after(function):
    def run(*args, **kwargs):
        function(*args, **kwargs)
        os._exit(70)
    return run


if step == "the copy is an empty file":
    pull_catalog._stage_candidate = die
elif step == "the catalog's files are copied":
    local_sqlite.LocalSqlitePool.copy_database = die_after(
        local_sqlite.LocalSqlitePool.copy_database
    )
elif step == "the pages are copied":
    pull_catalog._prepare_carried = die
elif step == "the copy is upgraded and checked":
    pull_catalog._carry_payloads = die
elif step == "the payloads are placed":
    pull_catalog.carry_blobs = die_after(pull_catalog.carry_blobs)
elif step == "the copy is whole":
    local_sqlite.rename_without_replacing = die
elif step == "the catalog is published":
    flush = local_sqlite.sync_directory
    local_sqlite.sync_directory = lambda path: die() if catalog.exists() else flush(path)
elif step == "a reset is recorded":
    provider_seed.record_reset = die_after(provider_seed.record_reset)
    pull_record.clear_pulls(home, slug)
pull_catalog.read_catalog(home, slug)
"""

_CARRY_STEPS = [
    "the copy is an empty file",
    "the catalog's files are copied",
    "the pages are copied",
    "the copy is upgraded and checked",
    "the payloads are placed",
    "the copy is whole",
    "the catalog is published",
]


def _crash_at(home: Path, step: str) -> None:
    done = subprocess.run(
        [sys.executable, "-c", _CRASH, str(home), SLUG, step],
        capture_output=True,
        text=True,
        timeout=45,
        env=dict(os.environ),
        check=False,
    )
    assert done.returncode == 70, f"did not stop at {step!r}:\n{done.stdout}\n{done.stderr}"


@pytest.mark.parametrize("left", ["closed by its owner", "with a log nobody owns"])
@pytest.mark.parametrize("step", _CARRY_STEPS)
def test_a_process_that_dies_while_carrying_leaves_no_catalog_or_a_whole_one(
    repository: ListedRepository, step: str, left: str
) -> None:
    """Whatever step it dies at, the next read has every row, and nothing is left over.

    A store with a log nobody owns is copied as its files, the log beside the copy
    until the copy is opened: a death then leaves both, and neither stays.
    """

    numbers = list(range(1, 41))
    earlier = built_apart(repository, LEGACY, _filled(numbers))
    if left == "with a log nobody owns":
        with owned_by_another_process(earlier / "catalog.sqlite3", [_ONE_MORE_ROW]):
            pass
        numbers = [*numbers, 99]
    theirs = snapshot(earlier)

    _crash_at(repository.home, step)

    catalog = repository.home / source_pulls_catalog(SLUG)
    assert catalog.exists() is (step == "the catalog is published")
    assert changed(theirs, snapshot(earlier)) == []
    assert _numbers(repository) == numbers
    assert _read_payload(repository, 1) == ("ok", _payload(1))
    LOCAL_SQLITE_POOL.close_all()
    over = set(_entries(_own(repository)))
    assert not [name for name in over if "staged" in name or name.endswith("-journal")]
    assert not list((_own(repository) / "blobs" / ".tmp").iterdir())
    assert changed(theirs, snapshot(earlier)) == []


def test_a_process_that_dies_while_resetting_leaves_a_store_nothing_is_carried_into(
    repository: ListedRepository,
) -> None:
    """The Reset is recorded before anything is removed, so no step of it is undone."""

    earlier = built_apart(repository, LEGACY, _filled([1, 2]))
    theirs = snapshot(earlier)
    assert _numbers(repository) == [1, 2]
    LOCAL_SQLITE_POOL.close_all()

    _crash_at(repository.home, "a reset is recorded")

    assert (repository.home / source_pulls_birth(SLUG)).exists()
    clear_pulls(repository.home, SLUG)
    _as_a_new_process()
    assert _numbers(repository) is None
    assert _entries(_own(repository)) == [Path(source_pulls_birth(SLUG)).name]
    assert changed(theirs, snapshot(earlier)) == []


# ── Under a hold ────────────────────────────────────────────────────────────────
#
# A hold says why an automatic refresh was not made: GitHub's rate limit, the share of it
# this process keeps back, or a failure it waits out. The page says a hold only where it
# has nothing to show (``tests/dom/refresh-hold-notices-behavior.js``), so the first read
# of a carried store under a hold must be the carried data, with the hold beside it.


def _kept_metadata(repository: ListedRepository) -> None:
    reader = f"gh:{READER}"
    payload, revision, spilled_notes = parse_repo_pulse_meta(
        repo_metadata_data(), expected_login=READER, fetched_at=EARLIER
    )
    assert publish_repo_metadata(
        repository,
        reader=reader,
        payload=payload,
        revision=revision,
        stamp=PullRefreshStamp(outcome="succeeded", at=EARLIER, reader=reader),
        spilled_notes=spilled_notes,
    )


def _kept_contributors(repository: ListedRepository) -> None:
    reader = f"gh:{READER}"
    profile = parse_user_profile(contributor_user_node("octocat", followers=42))
    assert profile is not None
    assert publish_contributors(
        repository,
        reader=reader,
        attributions=[
            CommitAttributionWrite(
                oid="a" * 40,
                login="octocat",
                email_hash=hash_email("alice@example.com"),
                status="resolved",
                resolved_at=EARLIER,
            )
        ],
        profiles=[(profile, compute_profile_revision(profile), EARLIER)],
        stamp=PullRefreshStamp(outcome="succeeded", at=EARLIER, reader=reader),
    )


# What an earlier version kept of each repository snapshot, fetched long enough ago that
# the page's automatic ask is due.
_KEPT_SNAPSHOT: dict[str, Callable[[ListedRepository], object]] = {
    "repo_metadata": _kept_metadata,
    "activity": lambda repository: _seed_sample_activity(repository, fetched_at=EARLIER),
    "releases": lambda repository: _seed_releases(
        repository, _sample_rest_releases(3), fetched_at=EARLIER
    ),
    "contributors": _kept_contributors,
}
# The snapshots that answer nothing until they are fetched. Activity and contributors
# answer from the pull list too, which the earlier version kept in every case here.
_ABSENT_UNTIL_FETCHED = {"repo_metadata", "releases"}


@pytest.mark.parametrize("owner", OWNERS)
@pytest.mark.parametrize("kept", ["fetched", "never fetched"])
@pytest.mark.parametrize("name", SNAPSHOTS)
@pytest.mark.parametrize("condition", [None, *CONDITIONS])
def test_under_a_hold_the_first_read_answers_as_the_earlier_store_did(
    repository: ListedRepository, owner: str, kept: str, name: str, condition: str | None
) -> None:
    """Held or not, what the earlier version kept is answered, and the hold beside it.

    The envelope is this build's first read of the repository: nothing has opened its
    store before. It is the envelope the earlier store gave where it stood, hold and
    all. So a snapshot that was fetched is shown, which is where the page says nothing
    of a hold, and one that never was is ``absent`` with the hold to say why. The hold
    is named exactly when the automatic ask is refused, as for a store this build filled.
    """

    snapshot_of = SNAPSHOTS[name]
    arrange, reason, resources = None, None, set[str]()
    if condition is not None:
        arrange, reason, resources, _holds_retry = CONDITIONS[condition]
    in_place: dict[str, Any] = {}

    def as_the_earlier_version_left_it(earlier: ListedRepository) -> None:
        if kept == "fetched":
            _KEPT_SNAPSHOT[name](earlier)
        if arrange is not None:
            arrange(earlier, snapshot_of)
        in_place["envelope"] = snapshot_of.envelope(earlier)
        in_place["wanted"] = snapshot_of.wanted(earlier, False)

    earlier = built_apart(
        repository,
        OWNERS[owner],
        _filled([1, 2], fetched_at=EARLIER, then=as_the_earlier_version_left_it),
    )
    theirs = snapshot(earlier)
    # A rate limit the catalog records is in the store and comes with it. The other
    # holds are this process's, or remembered for one repository in one home.
    if arrange is not None and condition != "catalog rate limit":
        arrange(repository, snapshot_of)
    assert not _own(repository).exists()

    first = snapshot_of.envelope(repository)

    assert first == in_place["envelope"]
    assert snapshot_of.wanted(repository, False) is in_place["wanted"]
    held = snapshot_of.resource in resources
    assert (first["hold"] is not None) is held
    if held:
        assert first["hold"]["reason"] == reason
    if kept == "fetched":
        assert first["state"] != "absent"
    elif name in _ABSENT_UNTIL_FETCHED:
        assert first["state"] == "absent"
    LOCAL_SQLITE_POOL.close_all()
    assert changed(theirs, snapshot(earlier)) == []


@pytest.mark.parametrize("owner", OWNERS)
def test_a_rate_limit_the_earlier_version_met_still_holds_after_the_carry(
    repository: ListedRepository, owner: str
) -> None:
    """GitHub's limit is the account's, whichever version met it: it comes with the rows.

    Until the time GitHub named, this build makes no automatic request, and it shows the
    rows it carried. After that time it asks as it does for any stale list.
    """

    reset = FETCHED_AT + timedelta(hours=1)

    def limited(earlier: ListedRepository) -> None:
        stamp = PullRefreshStamp(
            outcome="rate_limited", at=utc_stamp(FETCHED_AT), reset_at=utc_stamp(reset)
        )
        pull_list.write_list_refresh(earlier.home, earlier.slug, "all", stamp)

    built_apart(repository, OWNERS[owner], _filled([1, 2], fetched_at=EARLIER, then=limited))

    first = _envelope(repository)
    assert [row["number"] for row in first["rows"]] == [2, 1]
    assert first["last_refresh"]["outcome"] == "rate_limited"
    for snapshot_of in SNAPSHOTS.values():
        hold = snapshot_of.envelope(repository)["hold"]
        assert hold is not None and hold["reason"] == "rate_limit"
        assert pull_list.parse_stamp(hold["retry_at"]) == reset
        assert not snapshot_of.wanted(repository, False)


# ── The homes these tests open ─────────────────────────────────────────


def test_a_store_built_apart_leaves_its_home_released(repository: ListedRepository) -> None:
    """The home a store is built in is released when the store is built.

    A lease held longer is a descriptor kept open for every store a test builds.
    """

    held = set(storage_lease._LEASES)  # pyright: ignore[reportPrivateUsage]
    built_apart(repository, LEGACY, _filled([1, 2]))
    assert set(storage_lease._LEASES) == held  # pyright: ignore[reportPrivateUsage]
