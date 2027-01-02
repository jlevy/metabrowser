"""Hardening tests for agents plugin compressed transcripts and rollouts.

Covers Round 1 review findings:
- `A2`, `D6`, `E10`: `JsonlReader` buffered read counts, exact `bytes_read`, oversize
  lines, byte-budget cutoffs, and reusable `__iter__` resetting `truncated` / `bytes_read`.
- `A6`, `D2`: Indexed Codex `.jsonl.zst` and `.jsonl` rollouts defer eager `/api/file`
  JSONL parsing (keeping SQLite-backed `Session` fast and working even when rollouts
  exceed `_JSONL_PARSE_MAX_BYTES`, both with and without `thread_history`) while
  `?projection=jsonl` parses on demand or reports clear limits.
- `A7`: Truncated/damaged second frame in Claude `.jsonl.zst` and Codex rollout fallback
  keeps `status="unknown"` with `drift.truncated=True`, and `/api/plugin/agents/records`
  sets `truncated=True` and `next_cursor=None`.
- `B2`: Claude stem lookup discovers all five codecs (`.jsonl.gz`, `.zst`, `.bz2`,
  `.xz`, `.zlib`).
- `D7`: Single-pass `claude.summarize` (opens transcript once, no double-pass
  `_origin_of`) and decoded-byte `SUMMARY_PASS_BUDGET_BYTES` accounting via
  `SUMMARY_DECODED_BYTES`.
"""

from __future__ import annotations

import bz2
import gzip
import json
import lzma
import sqlite3
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from metabrowser import jsonl_view, server
from metabrowser.builtin_plugins.agents import catalog, claude, codex
from metabrowser.builtin_plugins.agents.model import Home
from metabrowser.builtin_plugins.agents.readers import JsonlReader
from metabrowser.gz_io import CODECS, ArtifactPath, compress_zstd
from metabrowser.source import reset_source_session
from tests import agents_synthetic_home as syn

_COMPRESSORS: dict[str, Callable[[bytes], bytes]] = {
    ".gz": lambda data: gzip.compress(data, mtime=0),
    ".zst": compress_zstd,
    ".zlib": zlib.compress,
    ".bz2": bz2.compress,
    ".xz": lzma.compress,
}


def _client(root: Path) -> TestClient:
    reset_source_session()
    server._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]
    return TestClient(server.app)


# ── A2, D6, E10: JsonlReader buffering, bytes_read, and reusability ──────


def test_jsonl_reader_buffers_reads_tracks_bytes_and_resets_on_reiteration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = [{"type": "user", "idx": i, "pad": "x" * 24} for i in range(400)]
    raw = ("\n".join(json.dumps(r) for r in rows) + "\n").encode("utf-8")
    target = tmp_path / "session.jsonl.zst"
    target.write_bytes(compress_zstd(raw))

    readinto_calls = 0
    real_open = ArtifactPath.open_binary

    def _tracked_open(self: ArtifactPath, *args: Any, **kwargs: Any) -> Any:
        fh: Any = real_open(self, *args, **kwargs)
        orig_readinto = fh.raw.readinto

        def _wrapped_readinto(buf: Any) -> int:
            nonlocal readinto_calls
            readinto_calls += 1
            return orig_readinto(buf)

        fh.raw.readinto = _wrapped_readinto  # type: ignore[method-assign]
        return fh

    monkeypatch.setattr(ArtifactPath, "open_binary", _tracked_open)

    # First pass with tight budget truncates; second pass with higher budget resets cleanly.
    reader = JsonlReader(target, budget=512)
    partial = list(reader)
    assert reader.truncated is True
    assert 0 < len(partial) < len(rows)
    assert reader.bytes_read > 0

    reader.budget = len(raw) * 2
    readinto_calls = 0
    full = [obj for _, obj in reader if obj is not None]
    assert len(full) == len(rows)
    assert reader.truncated is False
    assert reader.bytes_read == len(raw)
    # 8 KiB buffered reader means 400 lines (~20 KiB) take only a handful of raw reads,
    # never 1 per byte or 1 per line.
    assert readinto_calls < 20, f"expected buffered reads, got {readinto_calls}"


# ── A6, D2: Indexed Codex rollouts defer eager JSONL parsing on /api/file ─


def test_codex_rollout_defers_jsonl_on_api_file_even_when_over_jsonl_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    syn.build(tmp_path)
    # T1 has thread_history; T8 has NO thread_history (falls back to rollout).
    rollout_t1 = f".codex/sessions/2026/11/18/rollout-2026-11-18T00-00-00-{syn.T1}.jsonl.zst"
    rollout_t8 = f".codex/sessions/2026/11/18/rollout-2026-11-18T04-00-00-{syn.T8}.jsonl"
    assert (tmp_path / rollout_t1).is_file()
    assert (tmp_path / rollout_t8).is_file()

    # Make the JSONL parse cap smaller than both rollouts so eager parsing would fail!
    monkeypatch.setattr(jsonl_view, "_JSONL_PARSE_MAX_BYTES", 64)

    open_bounds: list[int] = []
    real_open = ArtifactPath.open_binary

    def _spy_open(self: ArtifactPath, *args: Any, **kwargs: Any) -> Any:
        if self.disk_path.name.startswith("rollout-"):
            open_bounds.append(int(kwargs.get("max_output_bytes", -1)))
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(ArtifactPath, "open_binary", _spy_open)

    with _client(tmp_path) as client:
        for rel in (rollout_t1, rollout_t8):
            open_bounds.clear()
            env = client.get("/api/file", params={"path": rel}).json()
            assert env["type"] == "jsonl", (rel, env)
            assert env["kind"] == "agent-log", (rel, env)
            assert env["jsonl_deferred"] is True
            assert "events" not in env
            assert [v["id"] for v in env["views"]] == ["session", "log", "charts", "raw"]
            # Compressed rollout read only the bounded adapter-sniff prefix, not the whole file.
            if rel.endswith(".zst"):
                assert open_bounds == [server._JSONL_ADAPTER_SNIFF_BYTES]  # pyright: ignore[reportPrivateUsage]

            # Session and records routes both succeed on the over-limit rollout!
            sess = client.get(
                "/api/plugin/agents/session",
                params={"sync": "1", "now": str(int(syn.NOW)), "path": rel},
            )
            assert sess.status_code == 200, (rel, sess.text)
            recs = client.get(
                "/api/plugin/agents/records",
                params={"sync": "1", "now": str(int(syn.NOW)), "path": rel, "limit": "4"},
            )
            assert recs.status_code == 200, (rel, recs.text)

            # Switching explicitly to Log/Charts/Raw (`projection=jsonl`) reports the limit clearly.
            eager = client.get("/api/file", params={"path": rel, "projection": "jsonl"}).json()
            assert eager["type"] == "error" or eager.get("raw_truncation") is not None

    # Under-limit rollout: default `/api/file` stays deferred, while `?projection=jsonl` returns full events.
    monkeypatch.setattr(jsonl_view, "_JSONL_PARSE_MAX_BYTES", 64 * 1024 * 1024)
    with _client(tmp_path) as client:
        full = client.get("/api/file", params={"path": rollout_t1, "projection": "jsonl"}).json()
        assert full["type"] == "jsonl"
        assert full.get("jsonl_deferred") is not True
        assert len(full["events"]) > 0


# ── A7: Truncated/damaged compressed transcripts preserve unknown & flag ─


def test_truncated_claude_and_codex_transcripts_flag_truncation_in_summary_and_records(
    tmp_path: Path,
) -> None:
    built = syn.build(tmp_path)

    # 1. Claude transcript with a valid first frame followed by a damaged second frame.
    claude_dir = built.claude.path / "projects/-work-alpha"
    sid = "cccccccc-0000-4000-8000-000000000001"
    good_records = [
        {
            "type": "user",
            "sessionId": sid,
            "timestamp": "2026-11-18T00:00:00Z",
            "cwd": "/work/alpha",
            "message": {"role": "user", "content": "hello"},
        },
        {
            "type": "assistant",
            "sessionId": sid,
            "timestamp": "2026-11-18T00:00:05Z",
            "cwd": "/work/alpha",
            "message": {"role": "assistant", "content": "partial reply", "model": "claude-test"},
        },
    ]
    good_frame = compress_zstd(
        ("\n".join(json.dumps(r) for r in good_records) + "\n").encode("utf-8")
    )
    damaged_second_frame = compress_zstd(b'{"type":"user"}\n' * 100)[:-12]
    claude_file = claude_dir / f"{sid}.jsonl.zst"
    claude_file.write_bytes(good_frame + damaged_second_frame)

    discovered = {s.session_id: s for s in claude.discover(built.claude)}
    assert sid in discovered
    summary, drift = claude.summarize(built.claude, discovered[sid])
    assert drift.truncated is True
    assert summary.status == "unknown"
    assert summary.ended_at is None

    # 2. Codex rollout fallback (T8 has no thread_history rows) with damaged second zst frame.
    t8_plain = built.codex.path / f"sessions/2026/11/18/rollout-2026-11-18T04-00-00-{syn.T8}.jsonl"
    t8_zst = t8_plain.with_suffix(".jsonl.zst")
    first_lines = b"\n".join(t8_plain.read_bytes().splitlines()[:3]) + b"\n"
    t8_zst.write_bytes(compress_zstd(first_lines) + damaged_second_frame)
    t8_plain.unlink()
    # Point state_5.sqlite rollout_path to the .jsonl.zst file.
    conn = sqlite3.connect(built.codex.path / "state_5.sqlite")
    try:
        conn.execute(
            "UPDATE threads SET rollout_path = ? WHERE id = ?",
            (str(t8_zst), syn.T8),
        )
        conn.commit()
    finally:
        conn.close()

    codex_disc = {s.session_id: s for s in codex.discover(built.codex)}
    c_summary, c_drift = codex.summarize(built.codex, codex_disc[syn.T8])
    assert c_drift.truncated is True
    assert c_summary.status == "unknown"

    # Both transcripts report truncated=True and next_cursor=None through `/api/plugin/agents/records`.
    with _client(tmp_path) as client:
        for rel in (
            f".claude/projects/-work-alpha/{sid}.jsonl.zst",
            f".codex/sessions/2026/11/18/rollout-2026-11-18T04-00-00-{syn.T8}.jsonl.zst",
        ):
            r = client.get(
                "/api/plugin/agents/records",
                params={"sync": "1", "now": str(int(syn.NOW)), "path": rel, "limit": "50"},
            )
            assert r.status_code == 200, (rel, r.text)
            body = r.json()
            assert body["truncated"] is True, (rel, body)
            assert body["next_cursor"] is None, (rel, body)


# ── B2: Claude stem lookup covers all 5 registered codecs ────────────────


@pytest.mark.parametrize("suffix", tuple(CODECS))
def test_claude_stem_lookup_finds_all_five_compressed_codecs(tmp_path: Path, suffix: str) -> None:
    home_dir = tmp_path / ".claude"
    proj = home_dir / "projects/-work-stem"
    proj.mkdir(parents=True)
    sid = "dddddddd-0000-4000-8000-000000000001"
    rec = {
        "type": "user",
        "sessionId": sid,
        "timestamp": "2026-11-18T00:00:00Z",
        "cwd": "/work/stem",
        "message": {"role": "user", "content": "hi"},
    }
    raw = (json.dumps(rec) + "\n").encode("utf-8")
    target = proj / f"{sid}.jsonl{suffix}"
    target.write_bytes(_COMPRESSORS[suffix](raw))

    home = Home("claude", home_dir)
    sessions = claude.discover(home)
    assert [s.session_id for s in sessions] == [sid]
    events = list(claude.stream(home, sid))
    assert len(events) == 1
    assert events[0].summary == "hi"


# ── D7: Single-pass claude.summarize & decoded-byte summary pass budget ──


def test_claude_summarize_opens_once_and_catalog_charges_decoded_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home_dir = tmp_path / ".claude"
    proj = home_dir / "projects/-work-budget"
    proj.mkdir(parents=True)

    # Create 2 tiny-on-disk compressed transcripts (~400 B compressed, ~12 KiB decoded each).
    for idx in (1, 2):
        sid = f"eeeeeeee-0000-4000-8000-00000000000{idx}"
        rows = [
            {
                "type": "user",
                "sessionId": sid,
                "timestamp": f"2026-11-18T00:00:{i:02d}Z",
                "cwd": "/work/budget",
                "message": {"role": "user", "content": "a" * 200},
            }
            for i in range(45)
        ]
        raw = ("\n".join(json.dumps(r) for r in rows) + "\n").encode("utf-8")
        (proj / f"{sid}.jsonl.zst").write_bytes(compress_zstd(raw))

    home = Home("claude", home_dir)
    discovered = claude.discover(home)
    assert len(discovered) == 2

    opens = 0
    real_open = ArtifactPath.open_binary

    def _count_open(self: ArtifactPath, *args: Any, **kwargs: Any) -> Any:
        nonlocal opens
        opens += 1
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(ArtifactPath, "open_binary", _count_open)
    claude.summarize(home, discovered[0])
    assert opens == 1, f"expected single pass in claude.summarize, got {opens} opens"

    # Set SUMMARY_PASS_BUDGET_BYTES larger than on-disk compressed size (~400 B)
    # but smaller than decoded size (~12 KiB), so one pass hits budget after 1 session!
    monkeypatch.setattr(catalog, "SUMMARY_PASS_BUDGET_BYTES", 4000)
    monkeypatch.setattr(ArtifactPath, "open_binary", real_open)
    hc = catalog.HomeCatalog(home)
    hc._pass()  # pyright: ignore[reportPrivateUsage]
    snap = hc.snapshot()
    assert snap.pending_budget is True
    assert snap.summarized == 1
