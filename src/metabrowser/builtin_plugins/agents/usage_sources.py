"""Bounded, root-authorized samples of the catalog's recent metering sources."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from contextlib import closing
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final

from cachetools import LRUCache

from metabrowser.plugin_api import (
    UnsupportedSourceCapabilityError,
    open_follow_file,
    register_root_callback,
)

from . import codex
from .homes import MAX_HOME_ENTRIES
from .model import Agent, Home, SessionSummary
from .readers import as_dict, as_int, as_str, clip, open_readonly
from .usage import Observation, claude_response, codex_response

# Reading the last 512 KiB from the 8, 16 and 32 newest real Codex sources took
# 54, 124 and 354 ms and found 146, 276 and 519 metered responses. Bound a cold
# read to the middle sample per home; a poll reopens, but never reparses, an
# unchanged file. The catalog worker handles discovery independently.
FILES_PER_HOME: Final = 16
TAIL_BYTES: Final = 512 * 1024
# An indexed 128 KiB window recovered 135 of 156 response models absent from the
# tail. The latest 52 indexed turns placed the matching context up to 186 KB
# after their start, so read at most 256 KiB. One turn can account for many
# responses. Try the two newest missing turns per file.
CONTEXT_BYTES: Final = 256 * 1024
CONTEXT_TURNS: Final = 2

_PARSERS: Final = {"claude": claude_response, "codex": codex_response}


@dataclass(frozen=True, slots=True)
class Tail:
    facts: tuple[Observation, ...]
    cut: bool
    legacy_only: bool
    invalid: int


_cache: LRUCache[tuple[object, ...], Tail] = LRUCache(maxsize=64)
_lock = threading.Lock()


def _reset() -> None:
    with _lock:
        _cache.clear()


register_root_callback(_reset)


def _decode(line: bytes) -> dict[str, object] | None:
    try:
        return as_dict(json.loads(line))
    except (ValueError, RecursionError):
        return None


def _turn_model(record: dict[str, object]) -> tuple[str, str] | None:
    if record.get("type") == "turn_context":
        payload = as_dict(record.get("payload")) or {}
        turn, model = as_str(payload.get("turn_id")), as_str(payload.get("model"))
        if turn and model:
            return turn, clip(model, 160)
    return None


def _indexed_models(
    fd: int,
    database: Path,
    missing: dict[str, str],
    models: dict[str, str],
) -> None:
    """Verify each optional index hint against the actual task-start and turn ID."""
    conn = open_readonly(database)
    if conn is None:
        return
    with closing(conn):
        # A matching index makes a lookup a few dozen VM operations. An older or
        # unsupported schema must not accidentally scan an entire history table.
        conn.set_progress_handler(lambda: 1, 2000)
        try:
            conn.execute("PRAGMA busy_timeout=0")
            for turn, thread in missing.items():
                row = conn.execute(
                    "SELECT rollout_byte_offset FROM thread_turns WHERE thread_id=? AND turn_id=?",
                    (thread, turn),
                ).fetchone()
                offset = as_int(row[0]) if row else None
                if offset is None or not 0 <= offset < os.fstat(fd).st_size:
                    continue
                if offset and os.pread(fd, 1, offset - 1) != b"\n":
                    continue
                lines = os.pread(fd, CONTEXT_BYTES, offset).split(b"\n")[:-1]
                start = _decode(lines[0]) if lines else None
                payload = as_dict(start.get("payload")) if start else None
                if not (
                    start
                    and start.get("type") == "event_msg"
                    and payload
                    and payload.get("type") == "task_started"
                    and payload.get("turn_id") == turn
                ):
                    continue
                for line in lines[1:]:
                    if (
                        b'"turn_context"' in line
                        and (match := _turn_model(_decode(line) or {}))
                        and match[0] == turn
                    ):
                        models[turn] = match[1]
                        break
        except sqlite3.Error:
            return


def parse_meter_lines(
    lines: Iterable[bytes], agent: Agent, models: dict[str, str]
) -> tuple[list[Observation], bool, int]:
    """Read provider response IDs and exact turn contexts, without retaining event bodies."""
    facts: list[Observation] = []
    legacy = False
    invalid = 0
    for line in lines:
        if agent == "codex" and not any(
            k in line for k in (b'"turn_context"', b'"token_usage_record"', b'"token_count"')
        ):
            continue
        if agent == "claude" and b'"usage"' not in line:
            continue
        record = _decode(line)
        if record is None:
            invalid += 1
            continue
        if agent == "codex":
            if match := _turn_model(record):
                models[match[0]] = match[1]
                continue
            if record.get("type") == "event_msg":
                legacy |= (as_dict(record.get("payload")) or {}).get("type") == "token_count"
                continue
        fact = _PARSERS[agent](record)
        if fact:
            if fact.turn and fact.turn in models:
                fact = replace(fact, response=replace(fact.response, model=models[fact.turn]))
            facts.append(fact)
        elif record.get("type") == "token_usage_record" or (
            record.get("type") == "assistant"
            and not record.get("isApiErrorMessage")
            and "usage" in (as_dict(record.get("message")) or {})
        ):
            invalid += 1
    return facts, legacy, invalid


def _read_tail(fd: int, size: int, agent: Agent, database: Path | None) -> Tail:
    start = max(0, size - TAIL_BYTES)
    lines = os.pread(fd, size - start, start).split(b"\n")[:-1]
    if start and os.pread(fd, 1, start - 1) != b"\n":
        lines = lines[1:]
    models: dict[str, str] = {}
    facts, legacy, invalid = parse_meter_lines(lines, agent, models)
    if agent == "codex":
        missing: dict[str, str] = {}
        for fact in reversed(facts):
            if fact.turn and fact.thread and fact.turn not in models:
                missing[fact.turn] = fact.thread
                if len(missing) == CONTEXT_TURNS:
                    break
        if missing and database:
            _indexed_models(fd, database, missing, models)
        facts = [
            f
            if f.response.model
            else replace(f, response=replace(f.response, model=models.get(f.turn or "")))
            for f in facts
        ]
    return Tail(tuple(facts), bool(start), legacy and not facts, invalid)


def _tail(home: Home, relative: str, database: Path | None) -> Tail:
    # Authorization and opening precede every cache hit. Only the derived facts
    # survive a read; message bodies and raw JSON never enter the cache.
    with open_follow_file(relative) as fd:
        st = os.fstat(fd)
        key = (home, relative, st.st_dev, st.st_ino, st.st_ctime_ns, st.st_size)
        with _lock:
            hit = _cache.get(key)
        if hit is not None:
            return hit
        result = _read_tail(fd, st.st_size, home.agent, database)
        with _lock:
            _cache[key] = result
        return result


def sample_home(
    home: Home,
    entries: Sequence[SessionSummary],
    running: set[str],
    allowed: Callable[[Path, Home], str | None],
    coverage: Counter[str],
    sources: set[str],
) -> list[tuple[str, Observation]]:
    """Consider live sessions first and then the most recently active sessions."""
    facts: list[tuple[str, Observation]] = []
    ordered = sorted(
        entries, key=lambda s: (s.session_id not in running, -(s.last_activity or 0), s.session_id)
    )
    database = (
        codex.history_db(home, entry_limit=MAX_HOME_ENTRIES) if home.agent == "codex" else None
    )
    if database is not None and allowed(database, home) is None:
        database = None
    attempts = 0
    for session in ordered:
        if not session.source_paths:
            coverage["unavailable_sessions"] += 1
        for name in reversed(session.source_paths):
            path = Path(name)
            if path.suffix != ".jsonl":
                coverage["unsupported_files"] += 1
                continue
            if attempts >= FILES_PER_HOME:
                coverage["unsampled_files"] += 1
                continue
            attempts += 1
            roots = ("projects",) if home.agent == "claude" else ("sessions", "archived_sessions")
            relative = (
                allowed(path, home)
                if any(path.is_relative_to(home.path / r) for r in roots)
                else None
            )
            if not relative:
                coverage["unavailable_files"] += 1
                continue
            try:
                sample = _tail(home, relative, database)
            except (OSError, UnsupportedSourceCapabilityError):
                coverage["unavailable_files"] += 1
                continue
            coverage["sampled_files"] += 1
            sources.add(relative)
            coverage["partial_files"] += int(sample.cut)
            coverage["legacy_files"] += int(sample.legacy_only)
            coverage["invalid_records"] += sample.invalid
            facts.extend((str(home.path), fact) for fact in sample.facts)
    return facts


_COVERAGE_NOTES: Final = {
    "pending_homes": "Session discovery is in progress.",
    "empty_codex_catalogs": "No indexed Codex sessions were available to sample.",
    "discovery_errors": "Session discovery reported a read error.",
    "limited_homes": "The catalog's session discovery limit was reached.",
    "unavailable_sessions": "Some cataloged sessions have no local metering source.",
    "unsupported_files": "Compressed and non-JSONL sources are outside this sample.",
    "unsampled_files": "Only the most recently active plain sources were sampled.",
    "unavailable_files": "Some sources could not be read inside this home.",
    "partial_files": "Large files contribute only their recent records.",
    "legacy_files": "Some Codex sources report only legacy counters.",
    "invalid_records": "Some metering records lack a readable response identity or token counts.",
}


def coverage_json(counts: Counter[str], sources: set[str]) -> dict[str, object]:
    notes = [note for name, note in _COVERAGE_NOTES.items() if counts[name]]
    return {
        "partial": bool(notes),
        "notes": notes,
        "sampled_files": counts["sampled_files"],
        "sources": sorted(sources),
        **{key: counts[key] for key in _COVERAGE_NOTES},
    }
