"""A build writes its own provider store, and nothing else in a source.

A source can hold what several versions of Metabrowser fetched for one repository: the
directory the releases before provider stores used, and one store for each provider
format since. They used to share one catalog, where a build that met a catalog newer
than it read refused every write, and two builds with one schema number and different
tables replaced each other's rows. Now a build opens only the store its format names.

So whatever else a source holds, whether older, the same, newer, or unreadable, reading,
refreshing, and clearing through this build leaves it byte for byte, and this build's
own answers are those of a repository first visited. The snapshots compare inode and
modification time as well as bytes, which is what "never written, replaced, or deleted"
means: equal bytes would not show a rewrite.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from metabrowser.builtin_plugins.github import provider_format, pull_catalog, pull_list
from metabrowser.builtin_plugins.github.pull_catalog import (
    catalog_refusal,
    catalog_window,
    read_catalog,
    upgrade_catalog,
)
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_list_refresh import refresh_pull_list
from metabrowser.builtin_plugins.github.pull_list_route import (
    ListView,
    ListWindow,
    pull_list_envelope,
)
from metabrowser.builtin_plugins.github.pull_record import PULL_RECORD_BLOB_KIND, clear_pulls
from metabrowser.builtin_plugins.github.pull_status import BUCKETS, ChecksSummary, PullStatus
from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL
from metabrowser.cache.paths import (
    legacy_pulls_directory,
    source_directory,
    source_provider_stores,
    source_pulls_blobs,
    source_pulls_catalog,
    source_pulls_directory,
)
from tests.cache_home_fixture import (  # pyright: ignore[reportPrivateUsage]
    FixtureSource,
    _stage_and_publish_source,
    build_empty_home,
)
from tests.github_pull_fixture import (
    CANONICAL,
    FETCHED_AT,
    blob_path,
    generated_item,
    make_released_catalog,
    put_raw_blob,
    seed_catalog,
)
from tests.provider_store_support import (
    ANOTHER_FORMAT,
    catalog_of_format,
    hand_store_to,
    snapshot,
    store_of_format,
)
from tests.test_github_pull_list import _provider  # pyright: ignore[reportPrivateUsage]

SOURCE = FixtureSource("https", CANONICAL)

# What the other store holds when this build meets it.
_KINDS = ["older", "current", "newer", "unreadable"]
# Whose it is: the releases before provider stores, or a build with another format.
_OWNERS = ["an earlier release", "another format"]


@pytest.fixture
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ListedRepository:
    home = tmp_path / "home"
    build_empty_home(home)
    _stage_and_publish_source(home, SOURCE, opened=False)
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    return ListedRepository(home, SOURCE.slug, "octo", "demo")


def _status(number: int) -> PullStatus:
    return PullStatus(
        number=number,
        head="a" * 40,
        base_ref="main",
        observed_at="2026-10-01T12:00:00Z",
        observed_by="read",
        conflicts="mergeable",
        merge_state="clean",
        checks=ChecksSummary(
            state="success", counts={bucket: int(bucket == "pass") for bucket in BUCKETS}
        ),
    )


def _fill(repository: ListedRepository, numbers: list[int]) -> None:
    """A list, a status, and a blob, as a build that had fetched *numbers* keeps them."""

    seed_catalog(repository, [generated_item(number) for number in numbers])
    assert pull_catalog.write_pull_status(repository, _status(numbers[0]))
    put_raw_blob(
        repository.home, repository.slug, PULL_RECORD_BLOB_KIND, str(numbers[0]), b'{"kept": 1}'
    )


def _another_versions_store(repository: ListedRepository, owner: str, kind: str) -> Path:
    """Leave beside this build what *owner* would keep for the repository, of *kind*."""

    _fill(repository, [1, 2])
    catalog = repository.home / source_pulls_catalog(repository.slug)
    if kind == "older":
        make_released_catalog(repository)
    elif kind != "current":
        LOCAL_SQLITE_POOL.close_all()
        if kind == "newer":
            with contextlib.closing(sqlite3.connect(catalog)) as db, db:
                db.execute(f"PRAGMA user_version={pull_catalog.CATALOG_SCHEMA + 90}")
        else:
            catalog.write_bytes(b"not a database" * 10)
    directory = (
        legacy_pulls_directory(repository.slug)
        if owner == "an earlier release"
        else store_of_format(repository.slug, ANOTHER_FORMAT)
    )
    return hand_store_to(repository.home, repository.slug, directory)


@pytest.mark.parametrize("kind", _KINDS)
@pytest.mark.parametrize("owner", _OWNERS)
def test_a_store_this_build_does_not_own_is_never_written_replaced_or_removed(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, owner: str, kind: str
) -> None:
    """Every way this build reaches a repository's data leaves another version's alone.

    And none of it is an error: whatever the other store holds, this build reads a
    repository first visited, fetches its own list, and clears its own store.
    """

    home, slug = repository.home, repository.slug
    other = _another_versions_store(repository, owner, kind)
    theirs = snapshot(other)
    own = home / source_pulls_directory(slug)
    assert not own.exists()

    # Reading: no list, no refusal, nothing to upgrade, and nothing created.
    envelope = pull_list_envelope(ListView(repository, None, False), ListWindow("all"))
    assert (envelope["state"], envelope["reason"]) == ("absent", "not_cached")
    assert envelope["last_refresh"] is None
    assert read_catalog(home, slug) is None
    assert catalog_refusal(home, slug) is None
    assert upgrade_catalog(repository) is False
    assert blob_path(home, slug, PULL_RECORD_BLOB_KIND, "1") is None
    assert not own.exists()
    assert snapshot(other) == theirs

    # Refreshing and writing: this build's list comes from GitHub, into its own store.
    items = [generated_item(number) for number in (7, 8, 9)]
    calls = _provider(monkeypatch, items)
    assert asyncio.run(refresh_pull_list(repository, "all")).cached["all"] == 3
    assert calls
    assert pull_catalog.write_pull_status(repository, _status(7))
    put_raw_blob(home, slug, PULL_RECORD_BLOB_KIND, "7", b'{"mine": 7}')
    window = catalog_window(home, slug, "all", limit=10)
    assert [row["number"] for row in window[1]] == [9, 8, 7]
    assert snapshot(other) == theirs

    # Clearing: this build's store, emptied, and nothing beside it.
    assert clear_pulls(home, slug) > 0
    assert list(own.iterdir()) == []
    assert read_catalog(home, slug) is None
    assert snapshot(other) == theirs

    assert asyncio.run(refresh_pull_list(repository, "all", retry=True)).cached["all"] == 3
    LOCAL_SQLITE_POOL.close_all()
    assert snapshot(other) == theirs


def test_a_source_holds_the_stores_of_every_version_side_by_side(
    repository: ListedRepository,
) -> None:
    """This build's store is the only thing it adds to a source, and it adds it once."""

    home, slug = repository.home, repository.slug
    source = home / source_directory(slug)
    before = {path.name for path in source.iterdir()}
    legacy = _another_versions_store(repository, "an earlier release", "current")
    another = _another_versions_store(repository, "another format", "newer")
    _fill(repository, [5])

    stores = home / source_provider_stores(slug)
    assert {path.name for path in source.iterdir()} - before == {legacy.name, stores.name}
    assert {path.name for path in stores.iterdir()} == {
        another.name,
        provider_format.format_id(),
    }
    assert (home / source_pulls_catalog(slug)).is_file()
    assert (home / source_pulls_blobs(slug)).is_dir()


# ── Two builds at once ──────────────────────────────────────────

# One build of the plugin, working on a repository's data as a server would: a first
# list, then a page, a status, and a blob at a time. ``later-schema`` and ``other-tables``
# make it a build with another provider format before it first asks where its store is:
# a later catalog schema, or the same schema number over tables with one more index.
_BUILD = """
import json, logging, sys
from collections import Counter
from pathlib import Path

from metabrowser.builtin_plugins.github import provider_format, pull_catalog
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_list_refresh import _row
from metabrowser.builtin_plugins.github.pull_record import PULL_RECORD_BLOB_KIND
from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL
from metabrowser.cache.paths import source_pulls_directory
from tests.github_pull_fixture import generated_item, put_raw_blob, seed_catalog
from tests.test_github_provider_store import _status

home, slug, build, first, count = Path(sys.argv[1]), sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5])
if build == "later-schema":
    pull_catalog.CATALOG_SCHEMA += 1
    pull_catalog._EXPECTED_SCHEMAS[pull_catalog.CATALOG_SCHEMA] = frozenset(pull_catalog._SCHEMA)
elif build == "other-tables":
    index = ("index", "pulls_extra", "pulls", "CREATE INDEX pulls_extra ON pulls(state)")
    pull_catalog._SCHEMA = (*pull_catalog._SCHEMA, index)
    pull_catalog._EXPECTED_SCHEMAS[pull_catalog.CATALOG_SCHEMA] = frozenset(pull_catalog._SCHEMA)
    pull_catalog._SCHEMA_QUERY_LIMIT += 1

replaced = []


class Replacements(logging.Handler):
    def emit(self, record):
        if record.getMessage().startswith("replacing"):
            replaced.append(record.getMessage())


logging.getLogger(pull_catalog.__name__).addHandler(Replacements())
repository = ListedRepository(home, slug, "octo", "demo")
errors = Counter()
written = []
try:
    for number in range(first, first + count):
        try:
            if not written:
                seed_catalog(repository, [generated_item(number)])
            else:
                while True:
                    current = pull_catalog.read_catalog(home, slug)
                    assert current is not None, "this build's catalog is gone"
                    row, _ = _row(generated_item(number))
                    if pull_catalog.publish_page(repository, current, current, (row,)):
                        break
            assert pull_catalog.write_pull_statuses(repository, (_status(number),)) == 1
            put_raw_blob(home, slug, PULL_RECORD_BLOB_KIND, str(number), build.encode() + b" %d" % number)
            written.append(number)
        except Exception as exc:
            errors[type(exc).__name__] += 1
finally:
    LOCAL_SQLITE_POOL.close_all()
print(json.dumps({
    "format": provider_format.format_id(),
    "store": source_pulls_directory(slug),
    "written": written,
    "errors": dict(errors),
    "replaced": replaced,
}))
"""

_PER_BUILD = 12


@pytest.mark.parametrize("other", ["later-schema", "other-tables"])
def test_two_builds_of_different_formats_work_on_one_repository_at_once(
    repository: ListedRepository, other: str
) -> None:
    """Neither refuses what the other wrote, and neither replaces it.

    On one catalog, a build beside a later schema failed most of its writes as a newer
    release's, and a build beside other tables under the same schema number had its rows
    replaced. Here every write of both succeeds, each store ends with exactly its own
    build's rows, statuses, and blobs, and an earlier release's store beside them is as
    it was.
    """

    home, slug = repository.home, repository.slug
    legacy = _another_versions_store(repository, "an earlier release", "older")
    kept = snapshot(legacy)
    builds = {"this-build": 100, other: 200}
    running = {
        build: subprocess.Popen(
            [sys.executable, "-c", _BUILD, str(home), slug, build, str(first), str(_PER_BUILD)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=dict(os.environ),
        )
        for build, first in builds.items()
    }
    reports: dict[str, dict[str, Any]] = {}
    for build, process in running.items():
        out, err = process.communicate(timeout=50)
        assert process.returncode == 0, f"{build} failed:\nstdout={out}\nstderr={err}"
        reports[build] = json.loads(out.splitlines()[-1])

    for build, first in builds.items():
        report = reports[build]
        assert report["errors"] == {} and report["replaced"] == [], (build, report)
        assert report["written"] == list(range(first, first + _PER_BUILD))
    mine, theirs = reports["this-build"], reports[other]
    assert mine["format"] == provider_format.format_id() != theirs["format"]
    assert mine["store"] == source_pulls_directory(slug)
    assert theirs["store"] == store_of_format(slug, theirs["format"])

    # Each store holds its own build's work and none of the other's.
    for report, catalog in (
        (mine, source_pulls_catalog(slug)),
        (theirs, catalog_of_format(slug, theirs["format"])),
    ):
        with contextlib.closing(sqlite3.connect(home / catalog)) as db:
            rows = sorted(number for (number,) in db.execute("SELECT number FROM pulls"))
            statuses = sorted(number for (number,) in db.execute("SELECT number FROM pull_status"))
            blobs = sorted(int(key) for (key,) in db.execute("SELECT entity_key FROM blob_meta"))
        assert rows == statuses == blobs == report["written"]
    assert snapshot(legacy) == kept
