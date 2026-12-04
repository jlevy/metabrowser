"""Historical ranges read whole generations, retain checkpoints and exclude symlinks."""

from __future__ import annotations

import gzip
import json
import sqlite3
import threading
from contextlib import closing
from pathlib import Path

import pytest

from metabrowser import server
from metabrowser.builtin_plugins.agents import catalog, routes, usage, usage_history, usage_index
from metabrowser.builtin_plugins.agents.readers import as_dict
from tests import agents_synthetic_home as syn
from tests import agents_usage_fixture as fixture
from tests.test_agents_catalog import ok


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
def test_archive_reads_all_completions_and_malformed_streams_roll_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, suffix: str
) -> None:
    root = tmp_path / "served"
    root.mkdir()
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "cache"))
    server._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]
    path = root / f"session.jsonl{suffix}"
    data = _record("one", 100) + _record("two", 110)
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
