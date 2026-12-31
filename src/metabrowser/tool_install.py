"""How a command-line tool that ``metab`` runs was installed, its version checks, and its
upgrade remedy.

``metab`` and its built-in plugins run external CLIs such as ``git``, ``gh``, and ``fdu``;
each owner keeps its own version floor beside its code (``ACQUISITION_MINIMUM`` in
:mod:`metabrowser.git.process`, ``GH_MINIMUM`` in the GitHub plugin's ``gh_status.py``,
etc.). This module shares the common path-based package-manager detection, semantic
release comparison, location formatting, TTL + single-flight status caching, and
:class:`Remedy` contract so ``metab doctor``, ``metab plugins``, and the macOS app report
every tool uniformly.
"""

from __future__ import annotations

import asyncio
import os
import re
import sys
import time
import weakref
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Literal

type InstallMethod = Literal["homebrew", "macports", "apple", "cargo", "uv_tool", "other"]
"""Who installed a tool: Homebrew, MacPorts, Apple, Cargo, uv tool, or anything else."""

_RELEASE: Final = re.compile(r"^([0-9]+)\.([0-9]+)(?:\.([0-9]+))?")
_UV_RECEIPT: Final = "uv-receipt.toml"


def _is_cargo_path(path: str) -> bool:
    parts = Path(path).parts
    return len(parts) >= 3 and parts[-3] == ".cargo" and parts[-2] == "bin"


def _is_uv_tool_path(path: str) -> bool:
    resolved = Path(path)
    parent = resolved.parent
    if parent.name == "bin" and (parent.parent / _UV_RECEIPT).is_file():
        return True
    parts = resolved.parts
    for index in range(len(parts) - 2):
        if parts[index] == "uv" and parts[index + 1] == "tools":
            return True
    return False


def install_method(executable: str) -> InstallMethod:
    """Which package manager installed *executable*, read from its canonical path.

    Homebrew links ``bin/<tool>`` to a version under ``Cellar/``, MacPorts installs under
    ``/opt/local/``, Apple's Command Line Tools and Xcode live under ``/usr/bin/``,
    ``/Library/Developer/CommandLineTools/``, or ``*.app/Contents/Developer/``, Cargo
    installs into ``~/.cargo/bin/``, and ``uv tool install`` places a tool under a uv
    tool environment carrying ``uv-receipt.toml``. Reads only paths, never the tool.
    """

    real = os.path.realpath(executable)
    if "/Cellar/" in real:
        return "homebrew"
    if real.startswith("/opt/local/"):
        return "macports"
    if sys.platform == "darwin" and (
        real.startswith(("/usr/bin/", "/Library/Developer/CommandLineTools/"))
        or ".app/Contents/Developer/" in real
    ):
        return "apple"
    if _is_cargo_path(real) or _is_cargo_path(executable):
        return "cargo"
    if _is_uv_tool_path(real):
        return "uv_tool"
    return "other"


def parse_release_tuple(version: str | None) -> tuple[int, int, int] | None:
    """Parse leading ``MAJOR.MINOR[.PATCH]`` numbers from a CLI version string."""

    if version is None:
        return None
    match = _RELEASE.match(version.strip())
    if match is None:
        return None
    return (int(match.group(1)), int(match.group(2)), int(match.group(3) or 0))


def version_below_minimum(version: str | None, minimum: tuple[int, int, int]) -> bool:
    """Whether *version* parses to a release tuple strictly older than *minimum*.

    Unparseable or ``None`` versions return ``False`` so callers can handle unknown
    versions explicitly without falsely declaring them below floor.
    """

    found = parse_release_tuple(version)
    return found is not None and found < minimum


def format_tool_location(
    path: str | None,
    version: str | None,
    minimum_label: str,
) -> str:
    """Format a tool's path, version, and minimum floor for doctor text/details."""

    if path is None:
        return "not found on PATH"
    version_text = f"version {version}" if version else "version unknown"
    return f"{path} ({version_text}; needs {minimum_label} or later)"


@dataclass(frozen=True, slots=True)
class Remedy:
    """What fixes a check: a sentence, and the one command to run or page to open.

    ``command`` is a shell command to copy as it is, ``url`` a page to open; either may
    be ``None``, and both are when nothing the user runs fixes it.
    """

    text: str
    command: str | None = None
    url: str | None = None

    def to_json(self) -> dict[str, str | None]:
        return {"text": self.text, "command": self.command, "url": self.url}


type _CacheKey = tuple[object, ...]


@dataclass(frozen=True, slots=True)
class _CacheEntry[T]:
    key: _CacheKey
    at: float
    value: T


class CliToolStatusCache[T]:
    """TTL + per-event-loop single-flight cache for external CLI status probes.

    Concurrent callers in the same event loop awaiting the same ``flight_key`` share one
    in-flight task (shielded so cancelling one caller does not abort the others).
    Calling :meth:`forget` bumps the generation so any check that started earlier is
    neither joined nor stored after it finishes.
    """

    def __init__(self, *, ttl_s: float) -> None:
        self._ttl_s = ttl_s
        self._kept: _CacheEntry[T] | None = None
        self._generation = 0
        self._in_flight: weakref.WeakKeyDictionary[
            asyncio.AbstractEventLoop, dict[_CacheKey, asyncio.Task[Any]]
        ] = weakref.WeakKeyDictionary()

    @property
    def generation(self) -> int:
        return self._generation

    def kept(self, key: _CacheKey) -> T | None:
        """Return the cached value if fresh and matching *key*, without running a probe."""
        entry = self._kept
        if entry is None or entry.key != key or time.monotonic() - entry.at >= self._ttl_s:
            return None
        return entry.value

    def forget(self) -> None:
        """Invalidate the cached value and advance the generation."""
        self._kept = None
        self._generation += 1

    async def once[V](
        self,
        flight_key: _CacheKey,
        run: Callable[[], Coroutine[Any, Any, V]],
    ) -> V:
        """Run *run* once per active *flight_key* in the current event loop."""
        from metabrowser import event_log

        loop = asyncio.get_running_loop()
        tasks = self._in_flight.setdefault(loop, {})
        task = tasks.get(flight_key)
        if task is None or task.done():
            task = loop.create_task(event_log.job(run(), event_log.job_name(run)))
            tasks[flight_key] = task
        try:
            return await asyncio.shield(task)
        finally:
            if task.done() and tasks.get(flight_key) is task:
                del tasks[flight_key]

    async def get_or_run(
        self,
        key: _CacheKey,
        run: Callable[[], Coroutine[Any, Any, T]],
        *,
        flight_key: _CacheKey | None = None,
        bypass_cache: bool = False,
        store_key: Callable[[], _CacheKey] | None = None,
    ) -> T:
        """Return a fresh cached value for *key*, or run *run* single-flight and cache it."""
        if not bypass_cache:
            cached = self.kept(key)
            if cached is not None:
                return cached
        generation = self._generation
        effective_flight = (
            (generation, *flight_key) if flight_key is not None else (generation, *key)
        )
        value = await self.once(effective_flight, run)
        if generation == self._generation:
            final_key = store_key() if store_key is not None else key
            self._kept = _CacheEntry(final_key, time.monotonic(), value)
        return value


__all__ = [
    "CliToolStatusCache",
    "InstallMethod",
    "Remedy",
    "format_tool_location",
    "install_method",
    "parse_release_tuple",
    "version_below_minimum",
]
