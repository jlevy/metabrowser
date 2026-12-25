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
- with ``--pointers``, what choosing the payloads costs alone, against the number of
  pointers a catalog holds, since the choice reads every pointer and carries few.

Each store is built by the plugin's own writers through the fixtures the tests use, so
its rows, statuses, and pointers are the shape a real one has: every pull request has a
list row and a status, and the payloads are spread over the kinds a pull request has.
Run it with ``uv run python -m devtools.bench_provider_seed``, and with
``--size PULLS:PAYLOADS:BYTES`` for a store of another size, such as the one at the
catalog's bound, which takes minutes to build, ``--earlier this`` or ``--earlier 5``
for one of the two schemas alone, and ``--pointers COUNT`` for the choice alone. It
writes only under a temporary folder it removes, beside this checkout so that it
measures the disk the cache is on.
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
    source_pulls_catalog,
    source_pulls_directory,
)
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
from tests.provider_store_support import hand_store_to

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


def _first_read(repository: ListedRepository) -> float:
    """Seconds from a read that finds no catalog to its answer, on an unborn store."""

    home, slug = repository.home, repository.slug
    shutil.rmtree(home / source_pulls_directory(slug), ignore_errors=True)
    LOCAL_SQLITE_POOL.close_all()
    pull_catalog.clear_warm_overlay()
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
    if counts:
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
                f"{alone * 1000:.0f} ms (slowest {alone_slowest * 1000:.0f}){each}",
                flush=True,
            )
            LOCAL_SQLITE_POOL.close_all()


if __name__ == "__main__":
    main()
