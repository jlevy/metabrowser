"""Measure what the first read of an unborn provider store costs, and print it.

A build whose provider format is new finds its store missing beside the one an earlier
version filled, and its first read carries that store's catalog and its most recent
payloads over (``metabrowser.builtin_plugins.github.provider_seed``). The bounds there
record the numbers this prints beside them:

- the first read of a store, from the read that finds no catalog to its answer, beside
  an earlier store of several sizes, with the payloads and with none, so the two costs
  can be told apart (``SEED_CATALOG_MAX_BYTES``, ``SEED_BLOBS_MAX``,
  ``SEED_BLOB_BYTES_MAX``);
- the same beside a store of an earlier catalog schema, which is also upgraded: the
  largest step is schema 5's, which builds the title index and the scalar columns;
- the same beside that store as its owner can leave it: closed, which removes the
  write-ahead log; with the owner at work and frames in the log; and with that log left
  by an owner that was killed, which is how a stopped server leaves every store it
  wrote. Each is carried another way (``LocalSqlitePool.copy_database``);
- beside each of those, a read answered from the earlier store where it stands, which
  is what every read costs while this build's store cannot be written
  (``provider_seed.stand_in``), and with ``--standing`` those reads alone;
- with ``--pointers``, what choosing the payloads costs alone, against the number of
  pointers a catalog holds, since the choice reads every pointer and carries few;
- with ``--stores``, what naming the candidates and finding the last Reset cost in a
  source that holds that many stores, since both read every store's name and only the
  looks are bounded (``SEED_STORES_MAX``).

Each store is built by the plugin's own writers through the fixtures the tests use, so
its rows, statuses, and pointers are the shape a real one has: every pull request has a
list row and a status, and the payloads are spread over the kinds a pull request has.
Run it with ``uv run python -m devtools.bench_provider_seed``, and with
``--size PULLS:PAYLOADS:BYTES`` for a store of another size, such as the one at the
catalog's bound, which takes minutes to build, ``--earlier this`` or ``--earlier 5``
for one of the two schemas alone, ``--pointers COUNT`` for the choice alone, and
``--stores COUNT`` for the names alone. It writes only under a temporary folder it
removes, beside this checkout so that it measures the disk the cache is on.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import statistics
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from metabrowser.builtin_plugins.github import provider_seed, pull_catalog, pull_list
from metabrowser.builtin_plugins.github.pull_core_cache import PULL_CORE_BLOB_KIND
from metabrowser.builtin_plugins.github.pull_list import PULL_FILES_BLOB_KIND, ListedRepository
from metabrowser.builtin_plugins.github.pull_record import PULL_RECORD_BLOB_KIND
from metabrowser.builtin_plugins.github.pull_status import BUCKETS, ChecksSummary, PullStatus
from metabrowser.builtin_plugins.github.pull_status_store import PULL_CHECKS_BLOB_KIND
from metabrowser.builtin_plugins.github.pull_timeline import PULL_TIMELINE_BLOB_KIND
from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL
from metabrowser.cache.paths import (
    legacy_pulls_blobs,
    legacy_pulls_catalog,
    legacy_pulls_directory,
    provider_store_birth,
    provider_store_catalog,
    source_provider_stores,
    source_pulls_catalog,
    source_pulls_directory,
)
from metabrowser.home import write_private_file_atomic
from tests.cache_home_fixture import (
    FixtureSource,
    _stage_and_publish_source,  # pyright: ignore[reportPrivateUsage]
    build_empty_home,
)
from tests.github_pull_fixture import (
    CANONICAL,
    FETCHED_AT,
    generated_item,
    make_v5_catalog,
    put_raw_blob,
    seed_catalog,
)
from tests.provider_store_support import hand_store_to, owned_by_another_process

MIB = 1024 * 1024
SOURCE = FixtureSource("https", CANONICAL)
RUNS = 5
# The payloads one pull request has, which the stores measured hold in equal numbers.
KINDS = (
    PULL_RECORD_BLOB_KIND,
    PULL_FILES_BLOB_KIND,
    PULL_TIMELINE_BLOB_KIND,
    PULL_CORE_BLOB_KIND,
    PULL_CHECKS_BLOB_KIND,
)
# Pull requests, payloads, and the bytes of one payload, for each store measured.
SIZES: tuple[tuple[int, int, int], ...] = (
    (2_000, 500, 8_192),
    (20_000, 2_048, 8_192),
    (20_000, 8_192, 8_192),
    (100_000, 2_048, 8_192),
    (2_000, 2_048, 65_536),
)
# What the owner of an earlier store commits to its log before the store is measured
# with one: a page of list rows, each with a space after its body, which is what a
# refresh that found a page of changes writes. SQLite writes no page for a row set to
# the bytes it holds, so the rows have to change.
LOGGED: tuple[tuple[str, tuple[object, ...]], ...] = (
    ("UPDATE pulls SET body = body || ' ' WHERE number <= ?", (pull_catalog.PAGE_SIZE,)),
)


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


def _earlier_store(
    home: Path, pulls: int, payloads: int, payload_bytes: int, *, schema_5: bool
) -> ListedRepository:
    """A home whose source holds an earlier version's store of *pulls* pull requests."""

    build_empty_home(home)
    _stage_and_publish_source(home, SOURCE, opened=False)
    repository = ListedRepository(home, SOURCE.slug, "octo", "demo")
    seed_catalog(repository, [generated_item(number) for number in range(1, pulls + 1)])
    page = pull_catalog.PAGE_SIZE
    for first in range(1, pulls + 1, page):
        statuses = tuple(_status(number) for number in range(first, min(first + page, pulls + 1)))
        assert pull_catalog.write_pull_statuses(repository, statuses) == len(statuses)
    for index in range(payloads):
        kind, number = KINDS[index % len(KINDS)], index // len(KINDS) + 1
        put_raw_blob(home, SOURCE.slug, kind, str(number), os.urandom(payload_bytes))
    if schema_5:
        make_v5_catalog(repository)
    hand_store_to(home, SOURCE.slug, legacy_pulls_directory(SOURCE.slug))
    return repository


def _as_a_new_process(repository: ListedRepository) -> None:
    """Leave this build's store unborn, with nothing open or remembered of the source."""

    shutil.rmtree(repository.home / source_pulls_directory(repository.slug), ignore_errors=True)
    LOCAL_SQLITE_POOL.close_all()
    pull_catalog.clear_warm_overlay()
    provider_seed._refused.clear()  # pyright: ignore[reportPrivateUsage]
    provider_seed._deferred.clear()  # pyright: ignore[reportPrivateUsage]
    provider_seed._struck.clear()  # pyright: ignore[reportPrivateUsage]
    provider_seed._standing.clear()  # pyright: ignore[reportPrivateUsage]


def _first_read(repository: ListedRepository) -> float:
    """Seconds from a read that finds no catalog to its answer, on an unborn store."""

    home, slug = repository.home, repository.slug
    _as_a_new_process(repository)
    started = time.perf_counter()
    state = pull_catalog.read_catalog(home, slug)
    elapsed = time.perf_counter() - started
    if state is None:
        raise SystemExit(
            f"nothing was carried: the catalog and its log are {_catalog_bytes(home):,} "
            f"bytes, and the bound is {provider_seed.SEED_CATALOG_MAX_BYTES:,}"
        )
    return elapsed


def _timed(repository: ListedRepository) -> tuple[float, float]:
    times = [_first_read(repository) for _ in range(RUNS)]
    return statistics.median(times), max(times)


def _stood_in(repository: ListedRepository) -> tuple[float, float] | None:
    """Seconds for a read answered from the earlier store where it stands, and for the next.

    The first chooses the store, and the next finds the choice remembered. This build's
    store is one that cannot be written by the answer of that check alone, so that the
    tool measures the same as any user. ``None`` when the earlier store cannot be read
    where it stands.
    """

    home, slug = repository.home, repository.slug
    kept = provider_seed._could_be_written  # pyright: ignore[reportPrivateUsage]
    provider_seed._could_be_written = lambda home, slug: False  # pyright: ignore[reportPrivateUsage]
    try:
        firsts: list[float] = []
        nexts: list[float] = []
        for _ in range(RUNS):
            _as_a_new_process(repository)
            started = time.perf_counter()
            state = pull_catalog.read_catalog(home, slug)
            firsts.append(time.perf_counter() - started)
            if state is None:
                return None
            pull_catalog.clear_warm_overlay()
            started = time.perf_counter()
            state = pull_catalog.read_catalog(home, slug)
            nexts.append(time.perf_counter() - started)
            assert state is not None
            assert not (home / source_pulls_directory(slug)).exists(), "a read created the store"
        return statistics.median(firsts), statistics.median(nexts)
    finally:
        provider_seed._could_be_written = kept  # pyright: ignore[reportPrivateUsage]


def _without_payloads(measure: Callable[[], tuple[float, float]]) -> tuple[float, float]:
    kept = provider_seed.SEED_BLOBS_MAX
    provider_seed.SEED_BLOBS_MAX = 0  # pyright: ignore[reportAttributeAccessIssue]
    try:
        return measure()
    finally:
        provider_seed.SEED_BLOBS_MAX = kept  # pyright: ignore[reportAttributeAccessIssue]


def _catalog_bytes(home: Path) -> int:
    """The earlier store's catalog with its write-ahead log, which is what the bound counts."""

    catalog = home / legacy_pulls_catalog(SOURCE.slug)
    log = catalog.with_name(f"{catalog.name}-wal")
    return catalog.stat().st_size + (log.stat().st_size if log.exists() else 0)


def _choice(under: Path, pointers: int) -> None:
    """Print what choosing the payloads to carry costs in a catalog of *pointers* pointers.

    The pointers are rows alone, with no payload behind them: the choice reads the table.
    """

    with tempfile.TemporaryDirectory(prefix=".bench-provider-seed-", dir=under) as made:
        home = Path(made) / "home"
        build_empty_home(home)
        _stage_and_publish_source(home, SOURCE, opened=False)
        seed_catalog(ListedRepository(home, SOURCE.slug, "octo", "demo"), [generated_item(1)])
        LOCAL_SQLITE_POOL.close_all()
        catalog = home / source_pulls_catalog(SOURCE.slug)
        with sqlite3.connect(catalog) as db:
            db.executemany(
                "INSERT INTO blob_meta(kind, entity_key, revision, blob_sha256, byte_size, "
                "reader, observed_at) VALUES (?, ?, ?, ?, 8192, 'reader', ?)",
                (
                    (
                        KINDS[index % len(KINDS)],
                        str(index // len(KINDS) + 1),
                        f"revision-{index}",
                        f"{index:064x}",
                        # Spread over a month, in no order the table is kept in.
                        f"2026-09-{1 + index * 7919 % 28:02d}T{index * 31 % 24:02d}:00:00Z",
                    )
                    for index in range(pointers)
                ),
            )
        db.close()
        times: list[float] = []
        chosen = 0
        for _ in range(RUNS):
            db = sqlite3.connect(catalog)
            try:
                db.execute("PRAGMA temp_store = MEMORY")
                started = time.perf_counter()
                chosen = len(pull_catalog._pointers_in_turn(db))  # pyright: ignore[reportPrivateUsage]
                times.append(time.perf_counter() - started)
            finally:
                db.close()
        print(
            f"choosing {chosen:,} of {pointers:,} pointers, in a catalog of "
            f"{catalog.stat().st_size / MIB:.1f} MiB: {statistics.median(times) * 1000:.0f} ms "
            f"(slowest {max(times) * 1000:.0f})",
            flush=True,
        )


def _names(under: Path, stores: int) -> None:
    """Print what the names of *stores* stores cost a read of a source that holds them.

    Every store holds a catalog and the record of a Reset, which is the most there is to
    read of one: a file's times for the first, and the record itself for the second.
    """

    with tempfile.TemporaryDirectory(prefix=".bench-provider-seed-", dir=under) as made:
        home = Path(made) / "home"
        build_empty_home(home)
        _stage_and_publish_source(home, SOURCE, opened=False)
        record = provider_seed.StoreBirth(born="reset", at="2026-10-01T12:00:00Z")
        (home / source_provider_stores(SOURCE.slug)).mkdir(mode=0o700)
        for index in range(stores):
            name = f"github-c8-{index:012x}"
            catalog = home / provider_store_catalog(SOURCE.slug, name)
            catalog.parent.mkdir(mode=0o700)
            os.close(os.open(catalog, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
            write_private_file_atomic(
                home,
                provider_store_birth(SOURCE.slug, name),
                (record.model_dump_json() + "\n").encode(),
            )
        named: list[float] = []
        cleared: list[float] = []
        for _ in range(RUNS):
            started = time.perf_counter()
            found = provider_seed.candidates(home, SOURCE.slug)
            named.append(time.perf_counter() - started)
            assert len(found) == min(stores, provider_seed.SEED_STORES_MAX)
            started = time.perf_counter()
            assert provider_seed.cleared_at(home, SOURCE.slug) is not None
            cleared.append(time.perf_counter() - started)
        print(
            f"a source of {stores:,} stores, each with a catalog and the record of a Reset: "
            f"naming the candidates {statistics.median(named) * 1000:.1f} ms "
            f"(slowest {max(named) * 1000:.1f}), finding the last Reset "
            f"{statistics.median(cleared) * 1000:.1f} ms (slowest {max(cleared) * 1000:.1f})",
            flush=True,
        )


def _size(text: str) -> tuple[int, int, int]:
    pulls, payloads, payload_bytes = (int(part) for part in text.split(":"))
    return pulls, payloads, payload_bytes


def _tree_bytes(directory: Path) -> int:
    if not directory.is_dir():
        return 0
    return sum(path.lstat().st_size for path in directory.rglob("*") if path.is_file())


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    parser.add_argument(
        "--under",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="the folder the temporary cache homes are made in",
    )
    parser.add_argument(
        "--size",
        action="append",
        metavar="PULLS:PAYLOADS:BYTES",
        help="measure a store of this size instead of the standard ones; may repeat",
    )
    parser.add_argument(
        "--earlier",
        choices=("this", "5", "both"),
        default="both",
        help="the catalog schema of the earlier store: this build's, schema 5, or each",
    )
    parser.add_argument(
        "--pointers",
        action="append",
        type=int,
        metavar="COUNT",
        help="measure only the choice of payloads among this many pointers; may repeat",
    )
    parser.add_argument(
        "--stores",
        action="append",
        type=int,
        metavar="COUNT",
        help="measure only what the names of this many stores in a source cost; may repeat",
    )
    parser.add_argument(
        "--standing",
        action="store_true",
        help="measure only the reads answered from the earlier store where it stands",
    )
    arguments = parser.parse_args()
    under: Path = arguments.under
    chosen: list[str] = arguments.size or []
    sizes = tuple(_size(text) for text in chosen) or SIZES
    pull_list.utc_now = lambda: FETCHED_AT
    load = os.getloadavg()[0]
    print(f"{os.cpu_count()} CPUs at a load of {load:.1f}; {RUNS} runs each, median and slowest")
    counts: list[int] = arguments.pointers or []
    for pointers in counts:
        _choice(under, pointers)
    held: list[int] = arguments.stores or []
    for stores in held:
        _names(under, stores)
    if counts or held:
        return
    # The upgrade from schema 5 is a cost of the catalog alone: once for each row count.
    upgraded = {pulls: (pulls, payloads, size) for pulls, payloads, size in reversed(sizes)}
    earlier: str = arguments.earlier
    cases = [(False, size) for size in sizes if earlier != "5"] + [
        (True, size) for size in upgraded.values() if earlier != "this"
    ]
    for schema_5, (pulls, payloads, payload_bytes) in cases:
        with tempfile.TemporaryDirectory(prefix=".bench-provider-seed-", dir=under) as made:
            home = Path(made) / "home"
            repository = _earlier_store(home, pulls, payloads, payload_bytes, schema_5=schema_5)
            catalog = _catalog_bytes(home)
            if arguments.standing:
                closed = _where_it_stands(_stood_in(repository))
                with owned_by_another_process(home / legacy_pulls_catalog(SOURCE.slug), LOGGED):
                    owned_stood = _where_it_stands(_stood_in(repository))
                print(
                    f"{'schema 5' if schema_5 else 'this schema'}: {pulls:,} pull requests, "
                    f"a catalog of {catalog / MIB:.1f} MiB, closed{closed}\n"
                    f"    with its owner at work{owned_stood}\n"
                    f"    left with its log by an owner that was killed"
                    f"{_where_it_stands(_stood_in(repository))}",
                    flush=True,
                )
                LOCAL_SQLITE_POOL.close_all()
                continue
            blobs = _tree_bytes(home / legacy_pulls_blobs(SOURCE.slug))
            whole, whole_slowest = _timed(repository)
            alone, alone_slowest = _without_payloads(lambda r=repository: _timed(r))
            carried = min(payloads, provider_seed.SEED_BLOBS_MAX)
            each = (
                f", so {(whole - alone) / carried * 1e6:.0f} us for each of the "
                f"{carried:,} payloads carried"
                if carried
                else ""
            )
            print(
                f"{'schema 5' if schema_5 else 'this schema'}: {pulls:,} pull requests, "
                f"a catalog of {catalog / MIB:.1f} MiB, {payloads:,} payloads of "
                f"{blobs / MIB:.1f} MiB: first read {whole * 1000:.0f} ms "
                f"(slowest {whole_slowest * 1000:.0f}); the catalog alone "
                f"{alone * 1000:.0f} ms (slowest {alone_slowest * 1000:.0f}){each}"
                f"{_where_it_stands(_stood_in(repository))}",
                flush=True,
            )

            # The same store as its owner leaves it when it is not closed. The payloads
            # cost the same however the catalog was left, so the catalog is carried alone.
            def catalog_alone(r: ListedRepository = repository) -> tuple[float, float]:
                return _without_payloads(lambda: _timed(r))

            with owned_by_another_process(home / legacy_pulls_catalog(SOURCE.slug), LOGGED):
                logged = f"{(_catalog_bytes(home) - catalog) / 1024:,.0f} KiB"
                owned, owned_slowest = catalog_alone()
                owned_stood = _where_it_stands(_stood_in(repository))
            left, left_slowest = catalog_alone()
            print(
                f"    with its owner at work and {logged} in its log: the catalog alone "
                f"{owned * 1000:.0f} ms (slowest {owned_slowest * 1000:.0f}){owned_stood}\n"
                f"    left with that log by an owner that was killed: the catalog alone "
                f"{left * 1000:.0f} ms (slowest {left_slowest * 1000:.0f})"
                f"{_where_it_stands(_stood_in(repository))}",
                flush=True,
            )
            LOCAL_SQLITE_POOL.close_all()


def _where_it_stands(stood: tuple[float, float] | None) -> str:
    if stood is None:
        return "; it cannot be read where it stands"
    first, following = stood
    return f"; a read where it stands {first * 1000:.1f} ms, and the next {following * 1000:.1f} ms"


if __name__ == "__main__":
    main()
