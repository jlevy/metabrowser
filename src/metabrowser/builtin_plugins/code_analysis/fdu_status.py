"""``fdu`` capability probe and status adapter over :mod:`metabrowser.external_tools`.

Discovery, version floor evaluation, stat-signature caching, and package-manager remedies
are declared once in ``manifest.toml`` under ``[[external_tool]]`` and owned by
:class:`~metabrowser.external_tools.ExternalToolRegistry`. This module supplies only the
``fdu``-specific graph capability probe (:func:`probe_fdu_capabilities`) and the
:class:`FduStatus` projection consumed by ``code-analysis`` routes and tests.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Final, Literal

from metabrowser.external_tools import (
    TOOL_STATUS_TTL_S,
    TOOL_VERSION_MAX_BYTES,
    TOOL_VERSION_TIMEOUT_S,
    ToolStatus,
    external_tool_registry,
    parse_tool_version,
    tool_install_remedy,
    tool_upgrade_remedy,
)
from metabrowser.plugin_api import PluginAvailability, Remedy
from metabrowser.plugin_loader.manifest import ExternalToolSpec, load_manifest
from metabrowser.plugin_subprocess import tool_environment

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
FDU_VERSION_TIMEOUT_S: Final[float] = TOOL_VERSION_TIMEOUT_S
FDU_CAPABILITY_TIMEOUT_S: Final[float] = 5.0
FDU_VERSION_MAX_BYTES: Final[int] = TOOL_VERSION_MAX_BYTES
FDU_STATUS_TTL_S: Final[float] = TOOL_STATUS_TTL_S

INSTALL_PAGE: Final = "https://github.com/jlevy/fdu"
INSTALL_COMMAND: Final = "uv tool install --no-build fdu"
FDU_UPGRADE_COMMANDS: Final[dict[str, str]] = {
    "homebrew": "brew upgrade fdu",
    "macports": "sudo port upgrade fdu",
    "cargo": "cargo install --locked fdu",
    "uv_tool": "uv tool upgrade fdu",
}

type FduStatusState = Literal["ok", "fdu_missing", "fdu_too_old", "fdu_failed"]

_TOOL_TO_FDU_STATE: Final[Mapping[str, FduStatusState]] = {
    "ok": "ok",
    "missing": "fdu_missing",
    "too_old": "fdu_too_old",
    "failed": "fdu_failed",
}


@cache
def _fdu_tool_spec() -> ExternalToolSpec:
    manifest = load_manifest(Path(__file__).with_name("manifest.toml"))
    for spec in manifest.external_tools:
        if spec.id == "fdu":
            return spec
    raise RuntimeError("code-analysis manifest.toml is missing [[external_tool]] id='fdu'")


def _ensure_fdu_registered() -> ExternalToolSpec:
    spec = _fdu_tool_spec()
    registry = external_tool_registry()
    if registry.get_spec("fdu") is None:
        registry.register_spec("code-analysis", spec, plugin_display_name="Code Analysis")
    return spec


def fdu_executable() -> str | None:
    """Absolute path of ``fdu`` on ``PATH``, or ``None``. Looked up on every call."""
    found = shutil.which("fdu")
    return os.path.abspath(found) if found else None


def parse_fdu_version(raw: str) -> str | None:
    """Extract the version token from ``fdu --version`` output (e.g. ``fdu 0.8.1``)."""
    return parse_tool_version(raw)


def fdu_upgrade_remedy(path: str) -> Remedy:
    """Return the package-manager-aware upgrade remedy for an ``fdu`` below minimum."""
    return tool_upgrade_remedy(_fdu_tool_spec(), path, target_name="Code Analysis")


def fdu_install_remedy() -> Remedy:
    """Return the installation remedy when ``fdu`` is not found on ``PATH``."""
    remedy = tool_install_remedy(_fdu_tool_spec())
    assert remedy is not None
    return remedy


def probe_fdu_capabilities(path: str) -> dict[str, object]:
    """Lazily probe ``fdu`` graph capability flags (never run during server import)."""
    supported = False
    with tempfile.TemporaryDirectory(prefix="metab-fdu-probe-") as probe_dir:
        try:
            completed = subprocess.run(
                [
                    path,
                    "--extract=graph",
                    "--ignored=exclude",
                    "--format=jsonl",
                    "--scan-depth=0",
                    probe_dir,
                ],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=FDU_CAPABILITY_TIMEOUT_S,
                check=False,
                env=tool_environment(),
            )
            supported = completed.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            supported = False
    return {
        "graph_supported": True,
        "graph_ignored_flag_supported": supported,
    }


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
    _tool_status: ToolStatus | None = None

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
        if self._tool_status is not None:
            return self._tool_status.to_availability()
        spec = _fdu_tool_spec()
        tool_state: Literal["ok", "missing", "too_old", "failed"] = (
            "ok"
            if self.state == "ok"
            else "missing"
            if self.state == "fdu_missing"
            else "too_old"
            if self.state == "fdu_too_old"
            else "failed"
        )
        return ToolStatus(
            id=spec.id,
            binary=spec.binary,
            display_name=spec.display_name,
            state=tool_state,
            enabled=self.enabled,
            path=self.fdu_path,
            version=self.fdu_version,
            min_version=spec.min_version,
            meter_channel=spec.meter_channel,
            missing_state=spec.missing_state,
            message=self.message,
            remedy=self.remedy,
            capabilities={
                "graph_supported": self.graph_supported,
                "graph_ignored_flag_supported": self.graph_ignored_flag_supported,
            },
            plugins=("code-analysis",),
            unaffected=spec.unaffected,
        ).to_availability()


def _from_tool_status(status: ToolStatus) -> FduStatus:
    return FduStatus(
        state=_TOOL_TO_FDU_STATE[status.state],
        message=status.message,
        fdu_path=status.path,
        fdu_version=status.version,
        graph_supported=bool(status.capabilities.get("graph_supported", status.state == "ok")),
        graph_ignored_flag_supported=bool(
            status.capabilities.get("graph_ignored_flag_supported", False)
        ),
        remedy=status.remedy,
        _tool_status=status,
    )


def forget_fdu_status() -> None:
    """Clear all kept ``fdu`` status and capability probes."""
    external_tool_registry().forget("fdu")


async def fdu_status(*, fresh: bool = False) -> FduStatus:
    """Probe ``fdu`` status asynchronously via :class:`ExternalToolRegistry`."""
    _ensure_fdu_registered()
    if fresh:
        forget_fdu_status()
    status = await external_tool_registry().probe_tool(
        "fdu", fresh=fresh, include_capabilities=True
    )
    return _from_tool_status(status)


def fdu_status_sync() -> FduStatus:
    """Bounded synchronous version check via :class:`ExternalToolRegistry`."""
    _ensure_fdu_registered()
    status = external_tool_registry().probe_sync("fdu", include_capabilities=False)
    return _from_tool_status(status)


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
    "probe_fdu_capabilities",
]
