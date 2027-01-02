"""The registry of coding-agent providers.

Every provider registers once in :data:`PROVIDERS` with its discovery, summary, event
streaming, liveness, cache-key, and fallback path-lookup hooks. The catalog worker, disk
store, and routes dispatch strictly through this table so adding a provider touches one
entry instead of branching across the package.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Final

from . import antigravity, claude, codex, gemini
from .homes import is_within
from .model import (
    Agent,
    DriftCollector,
    DriftSummary,
    Event,
    Home,
    LiveSession,
    PidProbe,
    SessionSummary,
    UsageDelta,
)

if TYPE_CHECKING:
    from .catalog import CatalogEntry


@dataclass(frozen=True, slots=True)
class Provider:
    """One agent provider's uniform dispatch entry."""

    agent: Agent
    label: str
    family_versions: Callable[[], Mapping[str, int]]
    discover: Callable[[Home, DriftCollector], list[SessionSummary]]
    summarize: Callable[[Home, SessionSummary], tuple[SessionSummary, DriftSummary]]
    stream: Callable[[Home, SessionSummary, Path | None], Iterator[Event]]
    live: Callable[[Home, float, PidProbe], list[LiveSession]]
    locate_by_path: Callable[[Home, Path, Sequence[CatalogEntry]], CatalogEntry | None] | None = (
        None
    )
    discover_limit: Callable[[], int] | None = None
    discover_since: Callable[[Home, float, DriftCollector], list[SessionSummary]] | None = None
    extra_key_files: Callable[[Path], Iterable[Path]] | None = None
    extract_usage_line: Callable[[bytes], UsageDelta | None] | None = None
    extract_usage_document: Callable[[Path], UsageDelta | None] | None = None
    is_transcript_path: Callable[[Home, Path], bool] | None = None
    direct_file_summary: Callable[[Home, Path], SessionSummary | None] | None = None


def provider_for(name: str | None) -> Provider | None:
    """The registered provider named *name*, or ``None``."""

    if name is None:
        return None
    for agent, provider in PROVIDERS.items():
        if agent == name:
            return provider
    return None


def _claude_stream(home: Home, session: SessionSummary, source: Path | None) -> Iterator[Event]:
    target = source
    if target is None and session.source_paths:
        target = Path(session.source_paths[0])
    if target is None or target.is_symlink() or not is_within(target, home.path):
        return iter(())
    return claude.stream_file(
        target, session.session_id, subagent=target.parent.name == "subagents"
    )


def _claude_locate(
    home: Home, target: Path, entries: Sequence[CatalogEntry]
) -> CatalogEntry | None:
    if not target.name.endswith((".jsonl", ".jsonl.zst")) or not is_within(target, home.path):
        return None
    try:
        rel = target.resolve().relative_to(home.path.resolve())
    except (OSError, ValueError):
        return None
    if not rel.parts or rel.parts[0] != "projects":
        return None
    stem = target.name.removesuffix(".zst").removesuffix(".jsonl")
    for entry in entries:
        if entry.summary.session_id == stem:
            return entry
    return None


def _claude_extra_key_files(path: Path) -> tuple[Path, ...]:
    if path.parent.name != "subagents":
        return ()
    stem = path.name.removesuffix(".zst").removesuffix(".jsonl")
    return (path.parent / f"{stem}.meta.json",)


def _codex_stream(home: Home, session: SessionSummary, _source: Path | None) -> Iterator[Event]:
    return codex.stream_paths(home, session.session_id, session.source_paths)


def _codex_locate(home: Home, target: Path, entries: Sequence[CatalogEntry]) -> CatalogEntry | None:
    if not is_within(target, home.path):
        return None
    thread = codex.rollout_thread_id(target.name)
    if thread is None:
        return None
    for entry in entries:
        if entry.summary.session_id == thread:
            return entry
    return None


PROVIDERS: Final[dict[Agent, Provider]] = {
    "claude": Provider(
        agent="claude",
        label="Claude Code",
        family_versions=lambda: claude.FAMILY_VERSIONS,
        discover=lambda home, _drift: claude.discover(home),
        summarize=lambda home, summary: claude.summarize(home, summary),
        stream=_claude_stream,
        live=lambda home, now, probe: claude.live(home, now, probe),
        locate_by_path=_claude_locate,
        extra_key_files=_claude_extra_key_files,
        extract_usage_line=claude.extract_usage_line,
        is_transcript_path=claude.is_transcript_path,
        direct_file_summary=claude.file_summary,
    ),
    "codex": Provider(
        agent="codex",
        label="Codex",
        family_versions=lambda: codex.FAMILY_VERSIONS,
        discover=lambda home, drift: codex.discover(home, codex.DISCOVER_LIMIT, drift),
        summarize=lambda home, summary: codex.summarize(home, summary),
        stream=_codex_stream,
        live=lambda home, now, _probe: codex.live(home, now),
        locate_by_path=_codex_locate,
        discover_limit=lambda: codex.DISCOVER_LIMIT,
        discover_since=lambda home, since, drift: codex.discover(
            home, codex.DISCOVER_LIMIT, drift, since=since
        ),
        extract_usage_line=codex.extract_usage_line,
        is_transcript_path=codex.is_transcript_path,
        direct_file_summary=codex.file_summary,
    ),
    "antigravity": Provider(
        agent="antigravity",
        label="Antigravity",
        family_versions=lambda: antigravity.FAMILY_VERSIONS,
        discover=lambda home, drift: antigravity.discover(home, antigravity.DISCOVER_LIMIT, drift),
        summarize=lambda home, summary: antigravity.summarize(home, summary),
        stream=lambda home, session, source: antigravity.stream_session(home, session, source),
        live=lambda home, now, _probe: antigravity.live(home, now),
        locate_by_path=antigravity.locate_by_path,
        discover_limit=lambda: antigravity.DISCOVER_LIMIT,
        discover_since=lambda home, since, drift: antigravity.discover_since(
            home, since, antigravity.DISCOVER_LIMIT, drift
        ),
        extract_usage_line=antigravity.extract_usage_line,
        is_transcript_path=antigravity.is_transcript_path,
        direct_file_summary=antigravity.file_summary,
    ),
    "gemini": Provider(
        agent="gemini",
        label="Gemini CLI",
        family_versions=lambda: gemini.FAMILY_VERSIONS,
        discover=lambda home, drift: gemini.discover(home, gemini.DISCOVER_LIMIT, drift),
        summarize=lambda home, summary: gemini.summarize(home, summary),
        stream=lambda home, session, source: gemini.stream_session(home, session, source),
        live=lambda home, now, _probe: gemini.live(home, now),
        locate_by_path=gemini.locate_by_path,
        discover_limit=lambda: gemini.DISCOVER_LIMIT,
        extract_usage_document=gemini.extract_usage_document,
        is_transcript_path=gemini.is_transcript_path,
        direct_file_summary=gemini.file_summary,
    ),
}

# Canonical agent ordering shared by routes, facets, and UI.
AGENTS: Final[tuple[Agent, ...]] = tuple(PROVIDERS)
