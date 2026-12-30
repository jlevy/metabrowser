"""Which agent homes a folder holds.

A folder is:

- a **Claude Code home** when it has a ``projects/`` directory and at least one file or
  directory Claude Code writes beside it;
- a **Codex home** when it has a ``state_<N>.sqlite`` store, or a ``sessions/`` directory
  with a Codex marker and no ``projects/``;
- an **Antigravity home** when it has ``conversation_summaries.db`` (regular file) or a
  ``brain/`` directory with an Antigravity marker beside it;
- a **Gemini CLI home** when it is not an Antigravity home and has ``projects.json`` or a
  real ``tmp/`` or ``history/`` directory beside a Gemini CLI marker.

A folder also *holds* homes when it directly contains ``.claude``, ``.codex``,
``.gemini/antigravity`` (or ``antigravity`` inside ``~/.gemini``), or ``.gemini``, and
each directory is itself a real (non-symlink) home. Serving ``~/.gemini/antigravity``,
``~/.gemini``, or ``~`` all reach the same homes without duplicates.

Everything here is a handful of ``stat`` calls and one directory listing at most, so a
view's ``offer`` predicate can call :func:`holds_homes` on every folder it renders.
"""

from __future__ import annotations

import os
import re
import stat
from collections.abc import Callable
from pathlib import Path
from typing import Final

from .model import Agent, Home

# What Claude Code writes beside ``projects/`` in its home. One of these, plus
# ``projects/``, is what separates a home from a folder that merely has a ``projects``
# directory.
CLAUDE_MARKERS: Final = (
    "settings.json",
    "history.jsonl",
    "sessions",
    "plugins",
    "shell-snapshots",
    "session-env",
    "file-history",
    "todos",
    "statsig",
    "ide",
)

# What Codex writes beside ``sessions/`` in its home. ``sessions/`` alone is a common
# folder name, so it counts only with one of these.
CODEX_MARKERS: Final = ("config.toml", "history.jsonl", "session_index.jsonl", "archived_sessions")

# The store file a Codex home keeps its thread catalog in; ``N`` is its generation.
_CODEX_STORE: Final = re.compile(r"state_\d+\.sqlite")

# The most directory entries examined to find a Codex store. A Codex home holds a few
# dozen entries, so a folder with more than this is not one.
MAX_HOME_ENTRIES: Final = 2000

# What Antigravity writes beside ``brain/`` in ``~/.gemini/antigravity``.
ANTIGRAVITY_MARKERS: Final = (
    "conversations",
    "presence",
    "daemon",
    "annotations",
    "antigravity_state.pbtxt",
)

# What Gemini CLI writes beside ``tmp/`` or ``history/`` in ``~/.gemini``.
GEMINI_MARKERS: Final = (
    "settings.json",
    "projects.json",
    "state.json",
    "google_accounts.json",
    "installation_id",
)

# What Gemini CLI writes beside ``projects.json`` to distinguish ``~/.gemini`` from an
# ordinary folder that merely contains a ``projects.json`` file. ``lexists`` is used so a
# dangling ``tmp`` symlink still counts as a Gemini CLI home companion.
GEMINI_PROJECT_COMPANIONS: Final = (
    "tmp",
    "history",
    "antigravity",
    "settings.json",
    "state.json",
    "google_accounts.json",
    "installation_id",
    "oauth_creds.json",
)

# The nested subdirectories that can hold an agent home, in canonical report order.
# Multi-segment entries validate every segment as a real non-symlink directory.
NESTED_PATHS: Final[tuple[tuple[tuple[str, ...], Agent], ...]] = (
    ((".claude",), "claude"),
    ((".codex",), "codex"),
    ((".gemini", "antigravity"), "antigravity"),
    (("antigravity",), "antigravity"),
    ((".gemini",), "gemini"),
)


def is_within(path: Path, root: Path) -> bool:
    """True when *path* resolves inside (or equal to) *root*."""

    try:
        resolved_root = root.resolve()
        resolved_path = path.resolve()
    except OSError:
        return False
    return resolved_path == resolved_root or resolved_root in resolved_path.parents


def is_claude_home(folder: Path) -> bool:
    """True when *folder* has ``projects/`` and one Claude Code marker."""

    if not _is_real_dir(folder / "projects"):
        return False
    return any(os.path.lexists(folder / marker) for marker in CLAUDE_MARKERS)


def is_codex_home(folder: Path) -> bool:
    """True when *folder* has a ``state_<N>.sqlite`` store, or ``sessions/`` with a Codex
    marker and no ``projects/`` (Claude Code's layout, where ``sessions/`` holds pid files)."""

    if (
        _is_real_dir(folder / "sessions")
        and not _is_real_dir(folder / "projects")
        and any(os.path.lexists(folder / marker) for marker in CODEX_MARKERS)
    ):
        return True
    try:
        with os.scandir(folder) as entries:
            for count, entry in enumerate(entries):
                if count >= MAX_HOME_ENTRIES:
                    return False
                if _CODEX_STORE.fullmatch(entry.name) and entry.is_file(follow_symlinks=False):
                    return True
    except OSError:
        return False
    return False


def is_antigravity_home(folder: Path) -> bool:
    """True when *folder* has ``conversation_summaries.db`` or ``brain/`` plus a marker."""

    if _is_real_file(folder / "conversation_summaries.db"):
        return True
    if not _is_real_dir(folder / "brain"):
        return False
    return any(os.path.lexists(folder / marker) for marker in ANTIGRAVITY_MARKERS)


def is_gemini_home(folder: Path) -> bool:
    """True when *folder* is a Gemini CLI home (``~/.gemini``), not another agent's home."""

    if is_antigravity_home(folder) or is_claude_home(folder) or is_codex_home(folder):
        return False
    if _is_real_file(folder / "projects.json") and any(
        os.path.lexists(folder / marker) for marker in GEMINI_PROJECT_COMPANIONS
    ):
        return True
    return (_is_real_dir(folder / "tmp") or _is_real_dir(folder / "history")) and any(
        os.path.lexists(folder / marker) for marker in GEMINI_MARKERS
    )


_HOME_DETECTORS: Final[tuple[tuple[Agent, Callable[[Path], bool]], ...]] = (
    ("claude", is_claude_home),
    ("codex", is_codex_home),
    ("antigravity", is_antigravity_home),
    ("gemini", is_gemini_home),
)
_DETECTOR_BY_AGENT: Final[dict[Agent, Callable[[Path], bool]]] = dict(_HOME_DETECTORS)


def _real_nested_dir(folder: Path, segments: tuple[str, ...]) -> Path | None:
    current = folder
    for segment in segments:
        current = current / segment
        if not _is_real_dir(current):
            return None
    return current


def homes_in(folder: Path) -> tuple[Home, ...]:
    """The homes *folder* is or holds: itself first, then nested agent homes."""

    found: list[Home] = []
    seen: set[tuple[Agent, Path]] = set()

    def record(agent: Agent, candidate: Path) -> None:
        try:
            resolved = candidate.resolve()
        except OSError:
            return
        key = (agent, resolved)
        if key not in seen:
            seen.add(key)
            found.append(Home(agent, candidate))

    for agent, detector in _HOME_DETECTORS:
        if detector(folder):
            record(agent, folder)
    for segments, agent in NESTED_PATHS:
        nested = _real_nested_dir(folder, segments)
        if nested is not None and _DETECTOR_BY_AGENT[agent](nested):
            record(agent, nested)
    return tuple(found)


def holds_homes(folder: Path) -> bool:
    """True when :func:`homes_in` would report a home; the cheap predicate for ``offer``."""

    return bool(homes_in(folder))


def _is_real_dir(path: Path) -> bool:
    try:
        return not path.is_symlink() and path.is_dir()
    except OSError:
        return False


def _is_real_file(path: Path) -> bool:
    try:
        return stat.S_ISREG(os.lstat(path).st_mode)
    except OSError:
        return False


# How many directories above a file `home_of` looks, so a deep path costs a bounded
# number of stats.
MAX_ASCENT: Final = 8


def home_of(path: Path, stop: Path) -> Home | None:
    """The home whose directory contains *path*, looking up to *stop* (the served root).

    Looks at most :data:`MAX_ASCENT` directories up, and never above *stop*.
    """

    try:
        resolved_stop = stop.resolve()
        resolved_path = path.resolve()
    except OSError:
        return None
    if resolved_path != resolved_stop and resolved_stop not in resolved_path.parents:
        return None
    folder = path.parent
    for _ in range(MAX_ASCENT):
        try:
            resolved_folder = folder.resolve()
        except OSError:
            return None
        if resolved_folder != resolved_stop and resolved_stop not in resolved_folder.parents:
            return None
        for agent, detector in _HOME_DETECTORS:
            if detector(folder):
                return Home(agent, folder)
        if resolved_folder == resolved_stop or folder.parent == folder:
            return None
        folder = folder.parent
    return None
