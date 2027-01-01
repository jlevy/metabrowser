"""``fdu`` CLI discovery, version floor, capability probing, and plugin availability.

Mirrors :mod:`metabrowser.builtin_plugins.github.gh_status` while reusing shared helpers
from :mod:`metabrowser.tool_install` and :mod:`metabrowser.plugin_subprocess`.

One source of truth feeds:

- declarative plugin self-disable at discovery time (:func:`plugin_availability`),
- ``metab plugins list`` and macOS Settings → Plugins,
- ``metab doctor`` and macOS Help → Check Setup…, and
- ``GET /api/plugin/code-analysis/status``.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from typing import Final, Literal

from metabrowser.invisible_chars import display_segment
from metabrowser.plugin_api import (
    PluginAvailability,
    Remedy,
    ToolExecutionError,
    run_bounded_tool,
)
from metabrowser.plugin_subprocess import tool_environment
from metabrowser.tool_install import (
    CliToolStatusCache,
    install_method,
    parse_release_tuple,
    version_below_minimum,
)

# The Code Analysis plugin is in progress and disabled by default while the upcoming
# code-analysis stack stabilizes its views and backend contracts. Flip this constant to
# ``True`` to re-enable plugin discovery, routes, static assets, and the folder Code tab.
CODE_ANALYSIS_ENABLED: Final[bool] = False
_DOCTOR_CHECK_TITLE: Final = "fdu (Code Analysis)"

# First fdu release shipping `fdu.report/14` per-row metrics (`--analyze=metrics`,
# `--type-mix`) and `fdu.graph/1` (`--extract=graph --format=jsonl`).
FDU_MINIMUM: Final[tuple[int, int, int]] = (0, 8, 0)
FDU_MINIMUM_LABEL: Final = ".".join(str(part) for part in FDU_MINIMUM)

# Measured 2026-12-29 with fdu 0.8.1 on macOS: `fdu --version` took <15 ms and the
# empty-dir capability probe took <15 ms. Five seconds bounds a hung binary without
# failing under heavy machine load.
FDU_VERSION_TIMEOUT_S: Final[float] = 5.0
FDU_CAPABILITY_TIMEOUT_S: Final[float] = 5.0
FDU_VERSION_MAX_BYTES: Final[int] = 4096
FDU_STATUS_TTL_S: Final[float] = 10.0

INSTALL_PAGE: Final = "https://github.com/jlevy/fdu"
INSTALL_COMMAND: Final = "uv tool install --no-build fdu"
FDU_UPGRADE_COMMANDS: Final[dict[str, str]] = {
    "homebrew": "brew upgrade fdu",
    "macports": "sudo port upgrade fdu",
    "cargo": "cargo install --locked fdu",
    "uv_tool": "uv tool upgrade fdu",
}

_VERSION_TOKEN: Final = re.compile(r"(?:^|\s)v?([0-9]+\.[0-9]+(?:\.[0-9]+)?(?:[-+][^\s]+)?)")

type FduStatusState = Literal["ok", "fdu_missing", "fdu_too_old", "fdu_failed"]


def _shown(path: str) -> str:
    return display_segment(os.fsencode(path))


def fdu_executable() -> str | None:
    """Absolute path of ``fdu`` on ``PATH``, or ``None``. Looked up on every call."""
    found = shutil.which("fdu")
    return os.path.abspath(found) if found else None


def parse_fdu_version(raw: str) -> str | None:
    """Extract the version token from ``fdu --version`` output (e.g. ``fdu 0.8.1``)."""
    first_line = raw.strip().splitlines()[0].strip() if raw.strip() else ""
    if not first_line:
        return None
    match = _VERSION_TOKEN.search(first_line)
    if match is None:
        return None
    token = match.group(1)
    return token if parse_release_tuple(token) is not None else None


def fdu_upgrade_remedy(path: str) -> Remedy:
    """Return the package-manager-aware upgrade remedy for an ``fdu`` below minimum."""
    command = FDU_UPGRADE_COMMANDS.get(install_method(path))
    if command is not None:
        return Remedy(
            f"Update fdu to {FDU_MINIMUM_LABEL} or later to enable Code Analysis.",
            command=command,
            url=INSTALL_PAGE,
        )
    return Remedy(
        f"Update fdu to {FDU_MINIMUM_LABEL} or later to enable Code Analysis.",
        url=INSTALL_PAGE,
    )


def fdu_install_remedy() -> Remedy:
    """Return the installation remedy when ``fdu`` is not found on ``PATH``."""
    return Remedy(
        "Install fdu to enable the Code Analysis tab.",
        command=INSTALL_COMMAND,
        url=INSTALL_PAGE,
    )


@dataclass(frozen=True, slots=True)
class FduStatus:
    """Structured availability and capability status for ``fdu``."""

    state: FduStatusState
    message: str
    fdu_path: str | None = None
    fdu_version: str | None = None
    graph_supported: bool = False
    graph_ignored_flag_supported: bool = False
    remedy: Remedy | None = None

    @property
    def enabled(self) -> bool:
        return self.state == "ok"

    def to_json(self) -> dict[str, object]:
        return {
            "state": self.state,
            "message": self.message,
            "fdu_path": self.fdu_path,
            "fdu_version": self.fdu_version,
            "fdu_minimum": FDU_MINIMUM_LABEL,
            "graph_supported": self.graph_supported,
            "graph_ignored_flag_supported": self.graph_ignored_flag_supported,
            "remedy": self.remedy.to_json() if self.remedy is not None else None,
        }

    def to_availability(self) -> PluginAvailability:
        """Convert into the declarative :class:`PluginAvailability` used by discovery and doctor."""
        if self.state == "ok":
            version_text = (
                f"{self.fdu_version} (needs {FDU_MINIMUM_LABEL} or later)"
                if self.fdu_version
                else f"unknown (needs {FDU_MINIMUM_LABEL} or later)"
            )
            details: tuple[tuple[str, str], ...] = (
                ("executable", _shown(self.fdu_path) if self.fdu_path else "unknown"),
                ("version", version_text),
                ("code tab", "enabled"),
            )
            return PluginAvailability(
                enabled=True,
                doctor_state="ok",
                summary=self.message,
                details=details,
                remedy=None,
                check_id="fdu",
                check_title=_DOCTOR_CHECK_TITLE,
            )
        if self.state == "fdu_missing":
            return PluginAvailability(
                enabled=False,
                doctor_state="info",
                summary=self.message,
                details=(
                    ("executable", "not found on PATH"),
                    ("minimum", FDU_MINIMUM_LABEL),
                    ("unaffected", "all other Metabrowser views work without fdu"),
                ),
                remedy=self.remedy,
                check_id="fdu",
                check_title=_DOCTOR_CHECK_TITLE,
            )
        details_list: list[tuple[str, str]] = [
            ("executable", _shown(self.fdu_path) if self.fdu_path else "not found on PATH"),
        ]
        if self.fdu_version is not None:
            details_list.append(
                ("version", f"{self.fdu_version} (needs {FDU_MINIMUM_LABEL} or later)")
            )
        else:
            details_list.append(("minimum", FDU_MINIMUM_LABEL))
        details_list.append(("unaffected", "all other Metabrowser views work without fdu"))
        return PluginAvailability(
            enabled=False,
            doctor_state="warning",
            summary=self.message,
            details=tuple(details_list),
            remedy=self.remedy,
            check_id="fdu",
            check_title="fdu (Code Analysis)",
        )


def _stat_signature(path: str) -> tuple[str, int, int]:
    real = os.path.realpath(path)
    try:
        st = os.stat(real)
        return (real, st.st_mtime_ns, st.st_size)
    except OSError:
        return (real, 0, 0)


def _status_from_version_output(
    path: str,
    returncode: int,
    stdout: bytes,
    *,
    graph_ignored_flag_supported: bool = False,
) -> FduStatus:
    if returncode != 0:
        return FduStatus(
            state="fdu_failed",
            message=(f"fdu exited {returncode} on --version; the Code Analysis tab is disabled."),
            fdu_path=path,
            remedy=Remedy(
                "Run fdu --version in a terminal to see why it failed.",
                command="fdu --version",
                url=INSTALL_PAGE,
            ),
        )
    version = parse_fdu_version(stdout.decode("utf-8", errors="replace"))
    if version is None:
        return FduStatus(
            state="fdu_failed",
            message=("fdu did not report a readable version; the Code Analysis tab is disabled."),
            fdu_path=path,
            remedy=Remedy(
                "Run fdu --version in a terminal to check the installed fdu binary.",
                command="fdu --version",
                url=INSTALL_PAGE,
            ),
        )
    if version_below_minimum(version, FDU_MINIMUM):
        return FduStatus(
            state="fdu_too_old",
            message=(
                f"fdu {version} is older than {FDU_MINIMUM_LABEL}; "
                "the Code Analysis tab is disabled."
            ),
            fdu_path=path,
            fdu_version=version,
            remedy=fdu_upgrade_remedy(path),
        )
    return FduStatus(
        state="ok",
        message=f"fdu {version} is available; the Code Analysis tab is enabled.",
        fdu_path=path,
        fdu_version=version,
        graph_supported=True,
        graph_ignored_flag_supported=graph_ignored_flag_supported,
    )


def _missing_status() -> FduStatus:
    return FduStatus(
        state="fdu_missing",
        message="fdu is not on PATH; the Code Analysis tab is disabled.",
        remedy=fdu_install_remedy(),
    )


_status_cache: CliToolStatusCache[FduStatus] = CliToolStatusCache(ttl_s=FDU_STATUS_TTL_S)
_sync_cache: tuple[tuple[object, ...], float, FduStatus] | None = None
_graph_ignored_capability: dict[tuple[str, int, int], bool] = {}


def _cache_key(path: str | None) -> tuple[object, ...]:
    if path is None:
        return (None,)
    return (path, _stat_signature(path), os.environ.get("FAKE_FDU_STATUS"))


def forget_fdu_status() -> None:
    """Clear all kept ``fdu`` status and capability probes."""
    global _sync_cache
    _status_cache.forget()
    _sync_cache = None
    _graph_ignored_capability.clear()


async def _probe_graph_ignored_async(path: str) -> bool:
    sig = _stat_signature(path)
    fake_variant = os.environ.get("FAKE_FDU_STATUS")
    if fake_variant is None and sig in _graph_ignored_capability:
        return _graph_ignored_capability[sig]
    with tempfile.TemporaryDirectory(prefix="metab-fdu-probe-") as probe_dir:
        try:
            res = await run_bounded_tool(
                [
                    path,
                    "--extract=graph",
                    "--ignored=exclude",
                    "--format=jsonl",
                    "--scan-depth=0",
                    probe_dir,
                ],
                timeout_s=FDU_CAPABILITY_TIMEOUT_S,
                max_stdout_bytes=FDU_VERSION_MAX_BYTES,
                span_name="fdu capability",
                log_args=[
                    "--extract=graph",
                    "--ignored=exclude",
                    "--format=jsonl",
                    "--scan-depth=0",
                ],
            )
            supported = res.returncode == 0
        except ToolExecutionError:
            supported = False
    if fake_variant is None:
        _graph_ignored_capability[sig] = supported
    return supported


async def _probe_async() -> FduStatus:
    path = fdu_executable()
    if path is None:
        return _missing_status()
    try:
        res = await run_bounded_tool(
            [path, "--version"],
            timeout_s=FDU_VERSION_TIMEOUT_S,
            max_stdout_bytes=FDU_VERSION_MAX_BYTES,
            span_name="fdu --version",
            log_args=["--version"],
        )
    except ToolExecutionError as exc:
        if exc.code == "tool_missing":
            return _missing_status()
        return FduStatus(
            state="fdu_failed",
            message="fdu did not finish --version; the Code Analysis tab is disabled.",
            fdu_path=path,
            remedy=Remedy(
                "Run fdu --version in a terminal to see why it failed.",
                command="fdu --version",
                url=INSTALL_PAGE,
            ),
        )
    preliminary = _status_from_version_output(path, res.returncode, res.stdout)
    if preliminary.state != "ok":
        return preliminary
    graph_ignored = await _probe_graph_ignored_async(path)
    return _status_from_version_output(
        path,
        res.returncode,
        res.stdout,
        graph_ignored_flag_supported=graph_ignored,
    )


async def fdu_status(*, fresh: bool = False) -> FduStatus:
    """Probe ``fdu`` status asynchronously with TTL + single-flight deduplication."""
    if fresh:
        forget_fdu_status()
    path = fdu_executable()
    key = _cache_key(path)
    return await _status_cache.get_or_run(
        key,
        _probe_async,
        flight_key=("fdu-status", *key),
        bypass_cache=fresh,
        store_key=lambda: _cache_key(fdu_executable()),
    )


def fdu_status_sync() -> FduStatus:
    """Bounded synchronous version check for plugin discovery and ``metab doctor``."""
    global _sync_cache
    path = fdu_executable()
    key = _cache_key(path)
    now = time.monotonic()
    if (
        _sync_cache is not None
        and _sync_cache[0] == key
        and now - _sync_cache[1] < FDU_STATUS_TTL_S
    ):
        return _sync_cache[2]
    if path is None:
        status = _missing_status()
        _sync_cache = (key, now, status)
        return status
    try:
        completed = subprocess.run(
            [path, "--version"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=FDU_VERSION_TIMEOUT_S,
            check=False,
            env=tool_environment(),
        )
    except FileNotFoundError:
        status = _missing_status()
    except (OSError, subprocess.TimeoutExpired):
        status = FduStatus(
            state="fdu_failed",
            message="fdu did not finish --version; the Code Analysis tab is disabled.",
            fdu_path=path,
            remedy=Remedy(
                "Run fdu --version in a terminal to see why it failed.",
                command="fdu --version",
                url=INSTALL_PAGE,
            ),
        )
    else:
        status = _status_from_version_output(
            path,
            completed.returncode,
            completed.stdout[:FDU_VERSION_MAX_BYTES],
        )
    _sync_cache = (key, time.monotonic(), status)
    return status


def plugin_availability() -> PluginAvailability:
    """Declarative ``[plugin] availability`` entry point for ``code-analysis``."""
    if not CODE_ANALYSIS_ENABLED:
        return PluginAvailability(
            enabled=False,
            doctor_state="info",
            summary="Disabled while in progress",
            check_id="fdu",
            check_title=_DOCTOR_CHECK_TITLE,
        )
    return fdu_status_sync().to_availability()


__all__ = [
    "CODE_ANALYSIS_ENABLED",
    "FDU_CAPABILITY_TIMEOUT_S",
    "FDU_MINIMUM",
    "FDU_MINIMUM_LABEL",
    "FDU_STATUS_TTL_S",
    "FDU_UPGRADE_COMMANDS",
    "FDU_VERSION_MAX_BYTES",
    "FDU_VERSION_TIMEOUT_S",
    "INSTALL_COMMAND",
    "INSTALL_PAGE",
    "FduStatus",
    "FduStatusState",
    "fdu_executable",
    "fdu_install_remedy",
    "fdu_status",
    "fdu_status_sync",
    "fdu_upgrade_remedy",
    "forget_fdu_status",
    "parse_fdu_version",
    "plugin_availability",
]
