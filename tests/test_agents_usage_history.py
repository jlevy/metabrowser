"""Historical ranges read whole generations, retain checkpoints and exclude symlinks."""

from __future__ import annotations

import gzip
import json
import os
import sqlite3
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from metabrowser import server
from metabrowser.builtin_plugins.agents import (
    catalog,
    claude,
    codex,
    routes,
    usage,
    usage_history,
    usage_index,
)
from metabrowser.builtin_plugins.agents.model import Home, SessionSummary
from metabrowser.builtin_plugins.agents.readers import as_dict
from metabrowser.plugin_api import PluginCacheUnavailableError
from tests import agents_synthetic_home as syn
from tests import agents_usage_fixture as fixture
from tests.test_agents_catalog import call, ok


@pytest.mark.parametrize(
    ("since", "limit", "expected"),
    [
        (None, 2, [syn.T3, syn.T2]),
        (syn.NOW - 2, 3, [syn.T3, syn.T2, syn.T1]),
        (syn.NOW - 1, 3, [syn.T3, syn.T2]),
    ],
)
def test_codex_discovery_limits_by_effective_timestamp(
    tmp_path: Path, since: float | None, limit: int, expected: list[str]
) -> None:
    home = syn.build(tmp_path).codex
    with closing(sqlite3.connect(home.path / "state_5.sqlite")) as db, db:
        db.execute("UPDATE threads SET updated_at_ms=0, updated_at=0")
        db.executemany(
            "UPDATE threads SET updated_at_ms=?, updated_at=? WHERE id=?",
            [
                ((syn.NOW - 2) * 1000 + 999, syn.NOW, syn.T1),
                (None, syn.NOW - 1, syn.T2),
                ((syn.NOW - 1) * 1000 + 500, syn.NOW - 2, syn.T3),
                (None, syn.NOW - 3, syn.T4),
            ],
        )
    sessions = codex.discover(home, since=since, limit=limit)
    assert [session.session_id for session in sessions] == expected
    assert sessions[0].last_activity == syn.NOW - 0.5


def test_cold_codex_history_matches_warm_history_with_seconds_only_timestamp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    homes = fixture.build(tmp_path / "served")
    with closing(sqlite3.connect(homes.codex.path / "state_5.sqlite")) as db, db:
        db.execute(
            "UPDATE threads SET updated_at_ms=NULL, updated_at=? WHERE id=?",
            (syn.NOW, syn.T8),
        )
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "cache"))
    server._set_root_dir(homes.root)  # pyright: ignore[reportPrivateUsage]
    cold = catalog.HomeCatalog(homes.codex).snapshot()
    entries = tuple(catalog.CatalogEntry(row, "") for row in codex.discover(homes.codex))
    warm = replace(cold, fast_at=syn.NOW, entries=entries, total=len(entries))
    results: list[dict[str, object]] = []

    def allowed(path: Path, _home: Home) -> str:
        return path.relative_to(homes.root).as_posix()

    try:
        for snapshot in (cold, warm):
            result = usage_history.query(
                homes.root,
                ".codex",
                "60m",
                syn.NOW,
                True,
                [snapshot],
                set(),
                allowed,
                Counter(pending_homes=int(snapshot.fast_at is None)),
                30,
            )
            assert (as_dict(result["coverage"]) or {})["history_state"] == "ready"
            results.append(result)
            usage_history.reset()
        assert results[0]["totals"] == results[1]["totals"]
        assert (as_dict(results[0]["totals"]) or {})["responses"] == 2
    finally:
        usage_history.reset()
        catalog.reset()


def test_history_range_includes_old_response_before_large_payload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    homes = fixture.build(tmp_path / "served")
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "cache"))
    server._set_root_dir(homes.root)  # pyright: ignore[reportPrivateUsage]
    try:
        hour = ok(routes.usage_handler, range="60m", folder=".codex")
        six = ok(routes.usage_handler, range="6h", folder=".codex")
        assert (as_dict(hour["totals"]) or {})["responses"] == 2
        assert (as_dict(six["totals"]) or {})["responses"] == 3
        coverage = as_dict(six["coverage"])
        assert (
            coverage
            and coverage["history_state"] == "ready"
            and coverage["oldest_response_at"] == syn.NOW - 10800
        )
        assert coverage["history_files_done"] == coverage["history_files_total"]
    finally:
        usage_history.reset()
        catalog.reset()


def _record(identifier: str, at: int) -> bytes:
    return (
        json.dumps(
            {
                "type": "assistant",
                "timestamp": at,
                "message": {
                    "id": identifier,
                    "model": "model",
                    "usage": {"input_tokens": 15, "output_tokens": 8},
                },
            }
        )
        + "\n"
    ).encode()


def _ids(db: sqlite3.Connection) -> set[str]:
    return {fact.identity for _, fact in usage_index.ordered(db)}


def test_index_reuses_append_checkpoint_retracts_rewrites_and_rejects_links(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "cache"))
    root = tmp_path / "served"
    root.mkdir()
    plain = root / "session.jsonl"
    plain.write_bytes(_record("first", 100) + b'{"type":"assistant"')
    server._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]
    source = usage_index.Source(plain.name, "", "claude", 110)
    stop = threading.Event()
    with closing(usage_index.Index(root).connect()) as db:
        usage_index.index_source(db, source, stop)
        assert _ids(db) == {"first"}
        with plain.open("ab") as stream:
            stream.write(b"}\n" + _record("second", 110))
        usage_index.index_source(db, source, stop)
        assert _ids(db) == {"first", "second"}
        plain.write_bytes(_record("replacement", 115))
        usage_index.index_source(db, source, stop)
        assert _ids(db) == {"replacement"}
        with monkeypatch.context() as m:

            def unexpected(*_args: object) -> None:
                raise AssertionError("unchanged data was reparsed")

            m.setattr(usage_index, "parse_meter_lines", unexpected)
            usage_index.index_source(db, source, stop)
        outside = tmp_path / "elsewhere.jsonl"
        plain.rename(outside)
        plain.symlink_to(outside)
        with pytest.raises(OSError):
            usage_index.index_source(db, source, stop)


@pytest.mark.parametrize("suffix", [".gz", ".zst"])
@pytest.mark.parametrize("trailing_lf", [True, False])
def test_archive_reads_all_completions_and_malformed_streams_roll_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, suffix: str, trailing_lf: bool
) -> None:
    root = tmp_path / "served"
    root.mkdir()
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "cache"))
    server._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]
    path = root / f"session.jsonl{suffix}"
    data = _record("one", 100) + _record("two", 110)
    if not trailing_lf:
        data = data.rstrip(b"\n")
    source = usage_index.Source(path.name, "", "claude", 110)
    stop = threading.Event()
    with closing(usage_index.Index(root).connect()) as db:
        if suffix == ".gz":
            path.write_bytes(gzip.compress(data))
        elif usage_index.zstd is None:
            path.write_bytes(b"unsupported")
            with pytest.raises(usage_index.UnsupportedArchive):
                usage_index.index_source(db, source, stop)
            return
        else:
            path.write_bytes(usage_index.zstd.compress(data))
        usage_index.index_source(db, source, stop)
        totals = usage.reduce_ordered(usage_index.ordered(db), "6h", 120)["totals"]
        assert (as_dict(totals) or {})["responses"] == 2
        path.write_bytes(b"malformed compressed file")
        with pytest.raises((OSError, *usage_index.archive_errors())):
            usage_index.index_source(db, source, stop)


def test_cold_claude_joins_a_running_mixed_range_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    homes = fixture.build(tmp_path / "served")
    # Claude uses transcript mtime as its catalog clock.
    transcript = homes.claude.path / "projects" / "-work-alpha" / f"{syn.S1}.jsonl"
    os.utime(transcript, (syn.NOW, syn.NOW))
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "cache"))
    server._set_root_dir(homes.root)  # pyright: ignore[reportPrivateUsage]
    entered, release = threading.Event(), threading.Event()
    discover = claude.discover
    indexed: list[str] = []
    index_source = usage_index.index_source

    def delayed(home: Home) -> list[SessionSummary]:
        entered.set()
        release.wait()
        return discover(home)

    def capture(
        db: sqlite3.Connection, source: usage_index.Source, stop: threading.Event
    ) -> usage_index.Scan:
        indexed.append(source.path)
        return index_source(db, source, stop)

    monkeypatch.setattr(claude, "discover", delayed)
    monkeypatch.setattr(usage_index, "index_source", capture)
    # A single sync request starts the pass on both homes. An ordinary browser
    # poll must see Codex totals while the first Claude catalog is still cold.
    with ThreadPoolExecutor(max_workers=1) as pool:
        final = pool.submit(ok, routes.usage_handler, range="6h")
        try:
            assert entered.wait(30)
            until = time.monotonic() + 30
            while True:
                status, page = call(routes.usage_handler, range="6h", now=syn.NOW)
                assert status == 200
                if (as_dict(page["totals"]) or {})["responses"] == 3:
                    break
                assert time.monotonic() < until, page["coverage"]
                time.sleep(0.025)
            partial = as_dict(page["coverage"])
            assert (
                partial and partial["history_state"] == "indexing" and partial["pending_homes"] == 1
            )
            assert not final.done()
        finally:
            release.set()
        try:
            merged = final.result(timeout=30)
            covered = as_dict(merged["coverage"])
            assert covered and covered["history_state"] == "ready" and covered["pending_homes"] == 0
            assert (as_dict(merged["totals"]) or {})["responses"] == 4
            assert len(indexed) == len(set(indexed))
        finally:
            usage_history.reset()
            catalog.reset()


@pytest.mark.parametrize("suffix", ["", ".gz"])
def test_unterminated_mutable_records_and_archive_cap_fragments_are_deferred(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, suffix: str
) -> None:
    root = tmp_path / "served"
    root.mkdir()
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "cache"))
    server._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]
    path = root / f"session.jsonl{suffix}"
    first = _record("one", 100)
    second = _record("two", 110).rstrip(b"\n")
    data = first + second
    if suffix:
        # The byte cap lands on a valid JSON prefix of an invalid record. It is
        # neither an archive EOF nor a complete record and must not be metered.
        monkeypatch.setattr(usage_index, "ARCHIVE_BYTES", len(data))
        data += b"not-json\n"
    if suffix == ".gz":
        data = gzip.compress(data)
    path.write_bytes(data)
    source = usage_index.Source(path.name, "", "claude", 110)
    with closing(usage_index.Index(root).connect()) as db:
        scan = usage_index.index_source(db, source, threading.Event())
        assert _ids(db) == {"one"}
        assert scan.limited == bool(suffix)
        if not suffix:
            assert scan.offset == len(first)
            with path.open("ab") as stream:
                stream.write(b"\n")
            usage_index.index_source(db, source, threading.Event())
            assert _ids(db) == {"one", "two"}


@pytest.mark.parametrize("memory", [False, True])
@pytest.mark.parametrize("replace_first", [False, True])
def test_concurrent_scopes_share_one_writer_and_round_robin_without_mixing_sources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, memory: bool, replace_first: bool
) -> None:
    root = tmp_path / "served"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "cache"))
    cache = tmp_path / "cache"
    cache.mkdir(mode=0o700)

    def private_cache(_name: str) -> Path:
        if memory:
            raise PluginCacheUnavailableError("not available")
        # This test owns its temporary cache; ancestor-permission checks belong
        # to the cache API tests, rather than deciding which writer we exercise.
        return cache

    monkeypatch.setattr(usage_index, "plugin_cache_directory", private_cache)
    snapshots: list[catalog.Snapshot] = []
    for name, count in (("alpha", 2), ("beta", 3)):
        home = Home("claude", root / name)
        project = home.path / "projects" / "project"
        project.mkdir(parents=True)
        entries: list[catalog.CatalogEntry] = []
        for i in range(count):
            path = project / f"{i}.jsonl"
            path.write_bytes(_record(f"{name}-{i}", 100 + i))
            summary = SessionSummary(
                "claude", str(i), last_activity=100 + i, source_paths=(str(path),)
            )
            entries.append(catalog.CatalogEntry(summary, ""))
        snapshots.append(
            replace(catalog.HomeCatalog(home).snapshot(), fast_at=120, entries=tuple(entries))
        )
    server._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]
    entered, release = threading.Event(), threading.Event()
    order: list[str] = []
    worker_threads: set[int] = set()
    stops: list[tuple[str, threading.Event]] = []
    index_source = usage_index.index_source

    def capture(
        db: sqlite3.Connection, source: usage_index.Source, stop: threading.Event
    ) -> usage_index.Scan:
        order.append(source.home)
        stops.append((source.home, stop))
        worker_threads.add(threading.get_ident())
        if len(order) == 1:
            entered.set()
            assert release.wait(10), "the second folder never joined the scheduler"
        return index_source(db, source, stop)

    def allowed(path: Path, home: Home) -> str | None:
        return path.relative_to(root).as_posix() if path.is_relative_to(home.path) else None

    def query(snapshot: catalog.Snapshot, wait: float, now: float = 120) -> dict[str, object]:
        return usage_history.query(
            root,
            snapshot.home.path.name,
            "6h",
            now,
            True,
            [snapshot],
            set(),
            allowed,
            Counter(),
            wait,
        )

    monkeypatch.setattr(usage_index, "index_source", capture)
    try:
        query(snapshots[0], 0)
        assert entered.wait(10), "the first folder never started indexing"
        query(snapshots[1], 0)
        if replace_first:
            query(snapshots[0], 0, 121)
            assert stops[0][1].is_set()
        release.set()
        results = [query(snapshots[0], 10, 121 if replace_first else 120), query(snapshots[1], 10)]
        assert len(worker_threads) == 1
        turns = order[1:] if replace_first else order
        assert turns[:4] == [
            "alpha",
            "beta",
            "alpha",
            "beta",
        ]
        assert all(not stop.is_set() for home, stop in stops if home == "beta")
        for result, count in zip(results, (2, 3), strict=True):
            coverage = as_dict(result["coverage"]) or {}
            assert coverage["history_state"] == "ready"
            assert coverage["history_cache"] == ("memory" if memory else "disk")
            assert coverage["history_files_done"] == count
            assert (as_dict(result["totals"]) or {})["responses"] == count
    finally:
        release.set()
        usage_history.reset()
