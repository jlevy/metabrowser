"""Bounded, root-authorized live tail sampling across all four coding-agent providers."""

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

from . import antigravity, codex, gemini
from .ledger import USAGE_PREFILTER_TOKENS, is_malformed_metering_line
from .model import Agent, Home, RateLimitRecord, SessionSummary
from .providers import PROVIDERS
from .readers import as_dict, as_int, as_str, clip, open_readonly
from .usage import Observation, fact_to_observation

# Reading the last 512 KiB from the 8, 16 and 32 newest real Codex sources took
# 54, 124 and 354 ms and found 146, 276 and 519 metered responses. Bound a cold
# read to the middle sample per home; a poll reopens, but never reparses, an
# unchanged file. The catalog worker handles discovery independently.
FILES_PER_HOME: Final = 16
TAIL_BYTES: Final = 512 * 1024
# An indexed 128 KiB window recovered 135 of 156 response models absent from the
# tail. The latest 52 indexed turns placed the matching context up to 186 KB
# after their start, so read at most 256 KiB. Try the two newest missing turns per file.
CONTEXT_BYTES: Final = 256 * 1024
CONTEXT_TURNS: Final = 2

_HOME_SOURCE_ROOTS: Final[dict[Agent, tuple[str, ...]]] = {
    "claude": ("projects",),
    "codex": ("sessions", "archived_sessions"),
    "antigravity": ("brain",),
    "gemini": ("tmp",),
}


@dataclass(frozen=True, slots=True)
class Tail:
    facts: tuple[Observation, ...]
    rate_limits: tuple[RateLimitRecord, ...]
    cut: bool
    legacy_only: bool
    invalid: int


_cache: LRUCache[tuple[object, ...], Tail] = LRUCache(maxsize=96)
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
    """Verify each optional Codex history index hint against the rollout task-start and turn ID."""
    conn = open_readonly(database)
    if conn is None:
        return
    with closing(conn):
        try:
            for turn, thread in missing.items():
                row = conn.execute(
                    "SELECT rollout_byte_offset FROM thread_turns WHERE thread_id=? AND turn_id=?",
                    (thread, turn),
                    max_rows=1,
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
        except (sqlite3.Error, OSError):
            return


def parse_meter_lines(
    lines: Iterable[bytes], agent: Agent, models: dict[str, str]
) -> tuple[list[Observation], list[RateLimitRecord], bool, int]:
    """Read provider usage observations and exact turn contexts without retaining event bodies."""

    provider = PROVIDERS[agent]
    extract = provider.extract_usage_line
    if extract is None:
        return [], [], False, 0

    facts: list[Observation] = []
    rate_limits: list[RateLimitRecord] = []
    legacy = False
    invalid = 0
    for line in lines:
        if not any(token in line for token in USAGE_PREFILTER_TOKENS):
            continue
        delta = extract(line)
        if delta is not None:
            for turn_id, model in delta.turn_models:
                models[turn_id] = model
            if delta.rate_limits:
                rate_limits.extend(delta.rate_limits)
            legacy |= delta.legacy
            for fact in delta.facts:
                thread: str | None = None
                if agent == "codex":
                    rec = _decode(line)
                    payload = as_dict(rec.get("payload")) if rec else None
                    thread = as_str(payload.get("thread_id")) if payload else None
                obs = fact_to_observation(agent, fact, thread=thread)
                if obs.turn and obs.turn in models and not obs.response.model:
                    obs = replace(obs, response=replace(obs.response, model=models[obs.turn]))
                facts.append(obs)
            continue

        if is_malformed_metering_line(line, agent):
            invalid += 1
    return facts, rate_limits, legacy, invalid


def _read_jsonl_tail(fd: int, size: int, agent: Agent, database: Path | None) -> Tail:
    start = max(0, size - TAIL_BYTES)
    lines = os.pread(fd, size - start, start).split(b"\n")[:-1]
    if start and os.pread(fd, 1, start - 1) != b"\n":
        lines = lines[1:]
    models: dict[str, str] = {}
    facts, limits, legacy, invalid = parse_meter_lines(lines, agent, models)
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
    return Tail(tuple(facts), tuple(limits), bool(start), legacy and not facts, invalid)


def _jsonl_tail(home: Home, relative: str, database: Path | None) -> Tail:
    with open_follow_file(relative) as fd:
        st = os.fstat(fd)
        key = (home, relative, st.st_dev, st.st_ino, st.st_ctime_ns, st.st_size)
        with _lock:
            hit = _cache.get(key)
        if hit is not None:
            return hit
        result = _read_jsonl_tail(fd, st.st_size, home.agent, database)
        with _lock:
            _cache[key] = result
        return result


def _gemini_document(home: Home, path: Path, relative: str) -> Tail:
    with open_follow_file(relative) as fd:
        st = os.fstat(fd)
        key = (home, relative, st.st_dev, st.st_ino, st.st_ctime_ns, st.st_size)
        with _lock:
            hit = _cache.get(key)
        if hit is not None:
            return hit
    delta = gemini.extract_usage_document(path)
    if delta is None:
        result = Tail((), (), False, False, 1)
    else:
        obs = tuple(fact_to_observation("gemini", fact) for fact in delta.facts)
        result = Tail(obs, delta.rate_limits, False, False, 0)
    with _lock:
        _cache[key] = result
    return result


def allowed_in_home(
    path: Path, home: Home, allowed: Callable[[Path, Home], str | None]
) -> str | None:
    """Return the served-relative path if *path* lives inside *home*'s metering subdirectories."""
    roots = _HOME_SOURCE_ROOTS[home.agent]
    if not any(path.is_relative_to(home.path / root_name) for root_name in roots):
        return None
    return allowed(path, home)


def observation_scope_key(home: Home, path: Path) -> str:
    """Stable deduplication scope key for *path* inside *home*.

    Antigravity's ``step:<n>`` response identities are conversation-local, so scoping by
    conversation ID deduplicates ``transcript_full.jsonl`` and ``transcript.jsonl`` of the
    same conversation while preventing distinct conversations from colliding.
    """

    if home.agent == "antigravity":
        cid = antigravity.conversation_id_from_path(path) or path.as_posix()
        return f"{home.path}\0{cid}"
    return str(home.path)


def sample_home(
    home: Home,
    entries: Sequence[SessionSummary],
    running: set[str],
    allowed: Callable[[Path, Home], str | None],
    coverage: Counter[str],
    sources: set[str],
    *,
    rate_limits: list[tuple[Agent, RateLimitRecord]] | None = None,
) -> list[tuple[str, Observation]]:
    """Sample live sessions first and then the most recently active sessions for *home*."""

    facts: list[tuple[str, Observation]] = []
    ordered = sorted(
        entries, key=lambda s: (s.session_id not in running, -(s.last_activity or 0), s.session_id)
    )
    database = codex.history_db(home) if home.agent == "codex" else None
    if database is not None and allowed(database, home) is None:
        database = None
    attempts = 0
    for session in ordered:
        if not session.source_paths:
            coverage["unavailable_sessions"] += 1
        for name in reversed(session.source_paths):
            path = Path(name)
            if home.agent == "gemini":
                if not (path.name.startswith("session-") and path.suffix == ".json"):
                    coverage["unsupported_files"] += 1
                    continue
            elif path.suffix != ".jsonl":
                coverage["unsupported_files"] += 1
                continue
            if attempts >= FILES_PER_HOME:
                coverage["unsampled_files"] += 1
                continue
            attempts += 1
            relative = allowed_in_home(path, home, allowed)
            if not relative:
                coverage["unavailable_files"] += 1
                continue
            try:
                sample = (
                    _gemini_document(home, path, relative)
                    if home.agent == "gemini"
                    else _jsonl_tail(home, relative, database)
                )
            except (OSError, UnsupportedSourceCapabilityError):
                coverage["unavailable_files"] += 1
                continue
            coverage["sampled_files"] += 1
            sources.add(relative)
            coverage["partial_files"] += int(sample.cut)
            coverage["legacy_files"] += int(sample.legacy_only)
            coverage["invalid_records"] += sample.invalid
            scope_key = observation_scope_key(home, path)
            facts.extend((scope_key, fact) for fact in sample.facts)
            if rate_limits is not None and sample.rate_limits:
                rate_limits.extend((home.agent, rec) for rec in sample.rate_limits)
    return facts


_COVERAGE_NOTES: Final[dict[str, str]] = {
    "pending_homes": "Session discovery is in progress.",
    "empty_codex_catalogs": "No indexed Codex sessions were available to sample.",
    "discovery_errors": "Session discovery reported a read error.",
    "limited_homes": "The catalog's session discovery limit was reached.",
    "unavailable_sessions": "Some cataloged sessions have no local metering source.",
    "unsupported_files": "Compressed and non-JSONL sources are outside this live sample.",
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
