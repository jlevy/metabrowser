"""Declarative external-CLI tool registry, stat-keyed probe cache, and runtime health.

One shared registry backs:

- plugin discovery (``discover_plugins()``) — zero subprocesses when absent, concurrent
  bounded ``--version`` probing for present binaries, and **never** executing
  ``capability_probe`` during import/discovery;
- lazy capability probing on first async use, ``metab doctor``, and ``GET /api/tools``;
- unified ``Remedy`` and ``PluginAvailability`` synthesis from ``[[external_tool]]``
  manifest specs; and
- strictly in-memory runtime failure/recovery tracking surfaced in ``GET /api/health``.

Keep top-level imports minimal (stdlib + lightweight helpers only) so importing this
module during CLI startup or plugin discovery never pulls in Starlette, Pydantic, or
heavy parsers.
"""

from __future__ import annotations

import asyncio
import importlib
import inspect
import logging
import os
import re
import shutil
import subprocess
import threading
import time
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, Literal

from metabrowser.invisible_chars import display_segment
from metabrowser.plugin_loader.availability import AvailabilityDoctorState, PluginAvailability
from metabrowser.tool_install import (
    Remedy,
    install_method,
    parse_release_tuple,
    version_below_minimum,
)

if TYPE_CHECKING:
    from metabrowser.cli.doctor import Check
    from metabrowser.plugin_loader.manifest import ExternalToolSpec

log = logging.getLogger(__name__)

type ToolState = Literal["ok", "missing", "too_old", "failed"]
type MeterChannel = Literal["tool", "api", "git_sync"]
type MissingState = Literal["info", "warning"]

# Measured 2026-12-29 with fdu 0.8.1 on macOS: `--version` and empty-dir capability probes
# each take <15 ms. Five seconds bounds a hung binary without flaking under heavy load.
TOOL_VERSION_TIMEOUT_S: Final[float] = 5.0
TOOL_VERSION_MAX_BYTES: Final[int] = 4096
TOOL_STATUS_TTL_S: Final[float] = 10.0
TOOL_PROBE_MAX_WORKERS: Final[int] = 8
_RUNTIME_DETAIL_MAX_CHARS: Final[int] = 240

_DEFAULT_VERSION_TOKEN: Final = re.compile(
    r"(?:^|\s)v?([0-9]+\.[0-9]+(?:\.[0-9]+)?(?:[-+][^\s]+)?)"
)
_ENV_KEY_NON_ALNUM: Final = re.compile(r"[^A-Z0-9]+")
_DROPPED_SUBPROCESS_ENV: Final[frozenset[str]] = frozenset({"CLICOLOR_FORCE"})


class ToolRegistrationConflictError(ValueError):
    """Raised when two plugins declare the same tool ``id`` with incompatible specs."""


def _shown(path: str) -> str:
    return display_segment(os.fsencode(path))


def _display_tool_path(path: str) -> str:
    """Display-safe, home-redacted path for ``GET /api/tools`` wire responses."""
    try:
        rel = Path(path).relative_to(Path.home())
        rendered = "~" if str(rel) == "." else f"~/{rel.as_posix()}"
    except ValueError:
        rendered = path
    return _shown(rendered)


def _utc_now_iso() -> str:
    return datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _probe_environment() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in _DROPPED_SUBPROCESS_ENV}
    env["NO_COLOR"] = "1"
    env["CLICOLOR"] = "0"
    return env


def _fake_status_env_value(binary: str) -> str | None:
    token = _ENV_KEY_NON_ALNUM.sub("_", binary.upper()).strip("_")
    if not token:
        return None
    return os.environ.get(f"FAKE_{token}_STATUS")


def _stat_signature(path: str) -> tuple[str, int, int]:
    real = os.path.realpath(path)
    try:
        st = os.stat(real)
        return (real, st.st_mtime_ns, st.st_size)
    except OSError:
        return (real, 0, 0)


def _cache_signature(binary: str, path: str | None) -> tuple[object, ...]:
    if path is None:
        return (None,)
    return (path, _stat_signature(path), _fake_status_env_value(binary))


def parse_tool_version(
    raw: str,
    *,
    pattern: re.Pattern[str] | None = None,
) -> str | None:
    """Extract a release version token from a CLI's ``--version`` stdout."""
    stripped = raw.strip()
    if not stripped:
        return None
    first_line = stripped.splitlines()[0].strip()
    if not first_line:
        return None
    if pattern is not None:
        match = pattern.search(stripped)
        if match is None:
            return None
        token = match.group(1) if match.lastindex and match.lastindex >= 1 else match.group(0)
        token = token.strip()
        return token if parse_release_tuple(token) is not None else None
    match = _DEFAULT_VERSION_TOKEN.search(first_line)
    if match is None:
        return None
    token = match.group(1)
    return token if parse_release_tuple(token) is not None else None


def tool_install_remedy(spec: ExternalToolSpec) -> Remedy | None:
    """Build the installation :class:`Remedy` for a missing tool."""
    if spec.install_command is None and spec.install_url is None:
        return None
    target = spec.impact or spec.display_name
    return Remedy(
        f"Install {spec.binary} to enable {target}.",
        command=spec.install_command,
        url=spec.install_url,
    )


def tool_upgrade_remedy(
    spec: ExternalToolSpec,
    path: str,
    *,
    target_name: str | None = None,
) -> Remedy:
    """Build the package-manager-aware upgrade :class:`Remedy` for an outdated tool."""
    target = target_name or spec.display_name
    floor = spec.min_version or "a newer release"
    command = spec.upgrade_commands.get(install_method(path))
    return Remedy(
        f"Update {spec.binary} to {floor} or later to enable {target}.",
        command=command,
        url=spec.install_url,
    )


def _tool_failed_remedy(spec: ExternalToolSpec, *, unreadable: bool = False) -> Remedy:
    args_text = " ".join(spec.version_args)
    cmd = f"{spec.binary} {args_text}"
    if unreadable:
        text = f"Run {cmd} in a terminal to check the installed {spec.binary} binary."
    else:
        text = f"Run {cmd} in a terminal to see why it failed."
    return Remedy(text, command=cmd, url=spec.install_url)


@dataclass(frozen=True, slots=True)
class ToolStatus:
    """Structured availability, version, capability, and remedy status for one external CLI."""

    id: str
    binary: str
    display_name: str
    state: ToolState
    enabled: bool
    path: str | None = None
    version: str | None = None
    min_version: str | None = None
    meter_channel: MeterChannel = "tool"
    missing_state: MissingState = "info"
    message: str = ""
    remedy: Remedy | None = None
    capabilities: dict[str, object] = field(default_factory=dict)
    plugins: tuple[str, ...] = ()
    unaffected: str = "all other Metabrowser views work without it"

    def to_json(self) -> dict[str, object]:
        """Serialize to the wire contract returned by ``GET /api/tools``."""
        return {
            "id": self.id,
            "binary": self.binary,
            "display_name": self.display_name,
            "state": self.state,
            "enabled": self.enabled,
            "path": _display_tool_path(self.path) if self.path is not None else None,
            "version": self.version,
            "min_version": self.min_version,
            "meter_channel": self.meter_channel,
            "missing_state": self.missing_state,
            "message": self.message,
            "remedy": self.remedy.to_json() if self.remedy is not None else None,
            "capabilities": dict(self.capabilities),
            "plugins": list(self.plugins),
        }

    def to_availability(self, *, plugin_enabled: bool | None = None) -> PluginAvailability:
        """Convert to a declarative :class:`PluginAvailability` for discovery and Doctor."""
        effective_enabled = self.enabled if plugin_enabled is None else plugin_enabled
        if self.state == "ok":
            if self.version and self.min_version:
                version_text = f"{self.version} (needs {self.min_version} or later)"
            elif self.version:
                version_text = self.version
            elif self.min_version:
                version_text = f"unknown (needs {self.min_version} or later)"
            else:
                version_text = "unknown"
            third_detail = (
                ("plugins", ", ".join(self.plugins)) if self.plugins else ("status", "enabled")
            )
            return PluginAvailability(
                enabled=effective_enabled,
                doctor_state="ok",
                summary=self.message,
                details=(
                    ("executable", _shown(self.path) if self.path else "unknown"),
                    ("version", version_text),
                    third_detail,
                ),
                remedy=None,
                check_id=self.id,
                check_title=self.display_name,
            )

        if self.state == "missing":
            second_detail = (
                ("minimum", self.min_version)
                if self.min_version is not None
                else ("status", "degraded" if effective_enabled else "disabled")
            )
            doctor_state: AvailabilityDoctorState = self.missing_state
            return PluginAvailability(
                enabled=effective_enabled,
                doctor_state=doctor_state,
                summary=self.message,
                details=(
                    ("executable", "not found on PATH"),
                    second_detail,
                    ("unaffected", self.unaffected),
                ),
                remedy=self.remedy,
                check_id=self.id,
                check_title=self.display_name,
            )

        details_list: list[tuple[str, str]] = [
            ("executable", _shown(self.path) if self.path else "not found on PATH"),
        ]
        if self.version is not None and self.min_version is not None:
            details_list.append(("version", f"{self.version} (needs {self.min_version} or later)"))
        elif self.version is not None:
            details_list.append(("version", self.version))
        elif self.min_version is not None:
            details_list.append(("minimum", self.min_version))
        else:
            details_list.append(("status", "failed"))
        details_list.append(("unaffected", self.unaffected))
        return PluginAvailability(
            enabled=effective_enabled,
            doctor_state="warning",
            summary=self.message,
            details=tuple(details_list),
            remedy=self.remedy,
            check_id=self.id,
            check_title=self.display_name,
        )


@dataclass(frozen=True, slots=True)
class _PluginToolBinding:
    plugin_name: str
    plugin_display_name: str
    spec: ExternalToolSpec


@dataclass(frozen=True, slots=True)
class _VersionProbeOutcome:
    """Raw binary probe result independent of any plugin's ``min_version`` floor."""

    kind: Literal["ok", "missing", "nonzero", "unreadable", "error"]
    path: str | None = None
    version: str | None = None
    returncode: int | None = None


@dataclass(frozen=True, slots=True)
class _VersionCacheEntry:
    sig_key: tuple[object, ...]
    at: float
    outcome: _VersionProbeOutcome


@dataclass(frozen=True, slots=True)
class _CapabilityCacheEntry:
    sig_key: tuple[object, ...]
    at: float
    capabilities: dict[str, object]


@dataclass(slots=True)
class _RuntimeHealthState:
    consecutive_failures: int = 0
    last_error: str | None = None
    last_failure_at: str | None = None
    last_ok_at: str | None = None


type _ProbeKey = tuple[str, tuple[str, ...], str | None]


def _probe_key(spec: ExternalToolSpec) -> _ProbeKey:
    return (spec.binary, spec.version_args, spec.version_regex)


def _which_binary(binary: str) -> str | None:
    found = shutil.which(binary)
    return os.path.abspath(found) if found else None


def _run_version_probe_sync(
    binary: str,
    path: str,
    version_args: tuple[str, ...],
    version_pattern: re.Pattern[str] | None,
) -> _VersionProbeOutcome:
    try:
        completed = subprocess.run(
            [path, *version_args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=TOOL_VERSION_TIMEOUT_S,
            check=False,
            env=_probe_environment(),
        )
    except FileNotFoundError:
        return _VersionProbeOutcome(kind="missing")
    except (OSError, subprocess.TimeoutExpired):
        return _VersionProbeOutcome(kind="error", path=path)
    if completed.returncode != 0:
        return _VersionProbeOutcome(kind="nonzero", path=path, returncode=completed.returncode)
    raw_out = completed.stdout[:TOOL_VERSION_MAX_BYTES].decode("utf-8", errors="replace")
    version = parse_tool_version(raw_out, pattern=version_pattern)
    if version is None:
        return _VersionProbeOutcome(kind="unreadable", path=path)
    return _VersionProbeOutcome(kind="ok", path=path, version=version)


async def _run_version_probe_async(
    binary: str,
    path: str,
    version_args: tuple[str, ...],
    version_pattern: re.Pattern[str] | None,
) -> _VersionProbeOutcome:
    from metabrowser.plugin_subprocess import ToolExecutionError, run_bounded_tool

    try:
        res = await run_bounded_tool(
            [path, *version_args],
            timeout_s=TOOL_VERSION_TIMEOUT_S,
            max_stdout_bytes=TOOL_VERSION_MAX_BYTES,
            span_name=f"{binary} {' '.join(version_args)}",
            log_args=list(version_args),
        )
    except ToolExecutionError as exc:
        if exc.code == "tool_missing":
            return _VersionProbeOutcome(kind="missing")
        return _VersionProbeOutcome(kind="error", path=path)
    if res.returncode != 0:
        return _VersionProbeOutcome(kind="nonzero", path=path, returncode=res.returncode)
    raw_out = res.stdout[:TOOL_VERSION_MAX_BYTES].decode("utf-8", errors="replace")
    version = parse_tool_version(raw_out, pattern=version_pattern)
    if version is None:
        return _VersionProbeOutcome(kind="unreadable", path=path)
    return _VersionProbeOutcome(kind="ok", path=path, version=version)


def _import_callable(spec: str) -> Any:
    module_name, sep, attr = spec.partition(":")
    if not sep or not module_name or not attr:
        raise ValueError(f"malformed callable spec {spec!r}; expected module.path:callable")
    module = importlib.import_module(module_name)
    target = getattr(module, attr)
    if not callable(target):
        raise TypeError(f"{spec!r} is not callable")
    return target


def _normalize_capabilities(raw: object) -> dict[str, object]:
    if not isinstance(raw, Mapping):
        return {}
    return {str(k): v for k, v in raw.items()}


def _run_capability_probe_sync(probe_spec: str, path: str) -> dict[str, object]:
    try:
        fn = _import_callable(probe_spec)
        result = fn(path)
        if inspect.isawaitable(result):
            awaitable = result

            async def _await_result() -> Any:
                return await awaitable

            try:
                asyncio.get_running_loop()
            except RuntimeError:
                result = asyncio.run(_await_result())
            else:
                with ThreadPoolExecutor(max_workers=1) as pool:
                    result = pool.submit(asyncio.run, _await_result()).result(
                        timeout=TOOL_VERSION_TIMEOUT_S
                    )
        return _normalize_capabilities(result)
    except Exception as exc:
        log.warning("external tool capability_probe %r failed: %r", probe_spec, exc)
        return {}


async def _run_capability_probe_async(probe_spec: str, path: str) -> dict[str, object]:
    try:
        fn = _import_callable(probe_spec)
        if inspect.iscoroutinefunction(fn):
            result = await fn(path)
        else:
            result = await asyncio.to_thread(fn, path)
            if inspect.isawaitable(result):
                result = await result
        return _normalize_capabilities(result)
    except Exception as exc:
        log.warning("external tool capability_probe %r failed: %r", probe_spec, exc)
        return {}


def _evaluate_binding(
    binding: _PluginToolBinding,
    outcome: _VersionProbeOutcome,
    *,
    plugins: tuple[str, ...],
    capabilities: Mapping[str, object] | None = None,
) -> ToolStatus:
    spec = binding.spec
    args_text = " ".join(spec.version_args)
    caps = dict(capabilities) if capabilities else {}

    if outcome.kind == "missing":
        if spec.required:
            message = (
                f"{spec.binary} is not on PATH; {spec.impact} is disabled."
                if spec.impact
                else f"{spec.binary} is not on PATH."
            )
        else:
            message = (
                f"{spec.binary} is not on PATH; {spec.impact} is degraded."
                if spec.impact
                else f"{spec.binary} is not on PATH; running in degraded mode."
            )
        return ToolStatus(
            id=spec.id,
            binary=spec.binary,
            display_name=spec.display_name,
            state="missing",
            enabled=False,
            path=None,
            version=None,
            min_version=spec.min_version,
            meter_channel=spec.meter_channel,
            missing_state=spec.missing_state,
            message=message,
            remedy=tool_install_remedy(spec),
            capabilities={},
            plugins=plugins,
            unaffected=spec.unaffected,
        )

    if outcome.kind == "nonzero":
        effect = (
            f"{spec.impact} is {'disabled' if spec.required else 'degraded'}."
            if spec.impact
            else ""
        )
        suffix = f"; {effect}" if effect else "."
        return ToolStatus(
            id=spec.id,
            binary=spec.binary,
            display_name=spec.display_name,
            state="failed",
            enabled=False,
            path=outcome.path,
            version=None,
            min_version=spec.min_version,
            meter_channel=spec.meter_channel,
            missing_state=spec.missing_state,
            message=f"{spec.binary} exited {outcome.returncode} on {args_text}{suffix}",
            remedy=_tool_failed_remedy(spec),
            capabilities={},
            plugins=plugins,
            unaffected=spec.unaffected,
        )

    if outcome.kind == "unreadable":
        effect = (
            f"{spec.impact} is {'disabled' if spec.required else 'degraded'}."
            if spec.impact
            else ""
        )
        suffix = f"; {effect}" if effect else "."
        return ToolStatus(
            id=spec.id,
            binary=spec.binary,
            display_name=spec.display_name,
            state="failed",
            enabled=False,
            path=outcome.path,
            version=None,
            min_version=spec.min_version,
            meter_channel=spec.meter_channel,
            missing_state=spec.missing_state,
            message=f"{spec.binary} did not report a readable version{suffix}",
            remedy=_tool_failed_remedy(spec, unreadable=True),
            capabilities={},
            plugins=plugins,
            unaffected=spec.unaffected,
        )

    if outcome.kind == "error":
        effect = (
            f"{spec.impact} is {'disabled' if spec.required else 'degraded'}."
            if spec.impact
            else ""
        )
        suffix = f"; {effect}" if effect else "."
        return ToolStatus(
            id=spec.id,
            binary=spec.binary,
            display_name=spec.display_name,
            state="failed",
            enabled=False,
            path=outcome.path,
            version=None,
            min_version=spec.min_version,
            meter_channel=spec.meter_channel,
            missing_state=spec.missing_state,
            message=f"{spec.binary} did not finish {args_text}{suffix}",
            remedy=_tool_failed_remedy(spec),
            capabilities={},
            plugins=plugins,
            unaffected=spec.unaffected,
        )

    # outcome.kind == "ok"
    version = outcome.version
    path = outcome.path
    min_tuple = spec.min_version_tuple
    if min_tuple is not None and version_below_minimum(version, min_tuple):
        effect = (
            f"{spec.impact} is {'disabled' if spec.required else 'degraded'}."
            if spec.impact
            else ""
        )
        suffix = f"; {effect}" if effect else "."
        target = binding.plugin_display_name or spec.display_name
        return ToolStatus(
            id=spec.id,
            binary=spec.binary,
            display_name=spec.display_name,
            state="too_old",
            enabled=False,
            path=path,
            version=version,
            min_version=spec.min_version,
            meter_channel=spec.meter_channel,
            missing_state=spec.missing_state,
            message=f"{spec.binary} {version} is older than {spec.min_version}{suffix}",
            remedy=tool_upgrade_remedy(spec, path, target_name=target) if path else None,
            capabilities={},
            plugins=plugins,
            unaffected=spec.unaffected,
        )

    version_part = f" {version}" if version else ""
    if spec.impact:
        message = f"{spec.binary}{version_part} is available; {spec.impact} is enabled."
    else:
        message = f"{spec.binary}{version_part} is available."
    return ToolStatus(
        id=spec.id,
        binary=spec.binary,
        display_name=spec.display_name,
        state="ok",
        enabled=True,
        path=path,
        version=version,
        min_version=spec.min_version,
        meter_channel=spec.meter_channel,
        missing_state=spec.missing_state,
        message=message,
        remedy=None,
        capabilities=caps,
        plugins=plugins,
        unaffected=spec.unaffected,
    )


def _select_representative_binding(bindings: Sequence[_PluginToolBinding]) -> _PluginToolBinding:
    """Choose the binding with the strictest ``min_version`` floor (preferring ``required=True`` on ties)."""
    best = bindings[0]
    best_key = (best.spec.min_version_tuple or (-1, -1, -1), 1 if best.spec.required else 0)
    for binding in bindings[1:]:
        key = (binding.spec.min_version_tuple or (-1, -1, -1), 1 if binding.spec.required else 0)
        if key > best_key:
            best = binding
            best_key = key
    return best


class ExternalToolRegistry:
    """Process-wide registry for declarative ``[[external_tool]]`` binaries.

    Thread-safe across synchronous discovery (``probe_sync_many``) and asynchronous server
    routes (``probe_tool``, ``tools_snapshot``), sharing one stat-signature cache.
    """

    def __init__(self, *, ttl_s: float = TOOL_STATUS_TTL_S) -> None:
        self._ttl_s = ttl_s
        self._lock = threading.RLock()
        self._bindings: dict[str, list[_PluginToolBinding]] = {}
        self._version_cache: dict[_ProbeKey, _VersionCacheEntry] = {}
        self._capability_cache: dict[tuple[str, str], _CapabilityCacheEntry] = {}
        self._last_status: dict[str, ToolStatus] = {}
        self._runtime_health: dict[str, _RuntimeHealthState] = {}

    def register_spec(
        self,
        plugin_name: str,
        spec: ExternalToolSpec,
        *,
        plugin_display_name: str = "",
    ) -> None:
        """Register one plugin's ``[[external_tool]]`` spec.

        Multiple plugins may share a tool ``id`` iff ``binary`` and ``meter_channel``
        agree; conflicts raise :class:`ToolRegistrationConflictError`.
        """
        with self._lock:
            existing = self._bindings.get(spec.id)
            if existing:
                anchor = existing[0]
                if anchor.spec.binary != spec.binary:
                    raise ToolRegistrationConflictError(
                        f"plugin '{plugin_name}' external_tool '{spec.id}' declares binary "
                        f"{spec.binary!r}, conflicting with plugin '{anchor.plugin_name}' "
                        f"({anchor.spec.binary!r})"
                    )
                if anchor.spec.meter_channel != spec.meter_channel:
                    raise ToolRegistrationConflictError(
                        f"plugin '{plugin_name}' external_tool '{spec.id}' declares "
                        f"meter_channel {spec.meter_channel!r}, conflicting with plugin "
                        f"'{anchor.plugin_name}' ({anchor.spec.meter_channel!r})"
                    )
                # Replace any previous binding for the same (plugin_name, tool_id) cleanly.
                updated = [b for b in existing if b.plugin_name != plugin_name]
                updated.append(_PluginToolBinding(plugin_name, plugin_display_name, spec))
                self._bindings[spec.id] = updated
            else:
                self._bindings[spec.id] = [
                    _PluginToolBinding(plugin_name, plugin_display_name, spec)
                ]

    def replace_plugin_registrations(
        self,
        entries: Sequence[tuple[str, str, Sequence[ExternalToolSpec]]],
    ) -> list[tuple[str, str]]:
        """Atomically reconcile tool registrations from a discovery pass.

        *entries* is a sequence of ``(plugin_name, plugin_display_name, specs)`` in
        discovery order. Returns a list of ``(plugin_name, error_message)`` for any plugin
        whose tool declaration conflicted on ``binary`` or ``meter_channel`` with an
        earlier plugin; non-conflicting registrations are committed while preserving
        binary probe caches and runtime health state.
        """
        staged: dict[str, list[_PluginToolBinding]] = {}
        conflicts: list[tuple[str, str]] = []

        for plugin_name, display_name, specs in entries:
            plugin_error: str | None = None
            for spec in specs:
                existing = staged.get(spec.id)
                if existing:
                    anchor = existing[0]
                    if anchor.spec.binary != spec.binary:
                        plugin_error = (
                            f"plugin '{plugin_name}' external_tool '{spec.id}' declares binary "
                            f"{spec.binary!r}, conflicting with plugin '{anchor.plugin_name}' "
                            f"({anchor.spec.binary!r})"
                        )
                        break
                    if anchor.spec.meter_channel != spec.meter_channel:
                        plugin_error = (
                            f"plugin '{plugin_name}' external_tool '{spec.id}' declares "
                            f"meter_channel {spec.meter_channel!r}, conflicting with plugin "
                            f"'{anchor.plugin_name}' ({anchor.spec.meter_channel!r})"
                        )
                        break
            if plugin_error is not None:
                conflicts.append((plugin_name, plugin_error))
                continue
            for spec in specs:
                staged.setdefault(spec.id, []).append(
                    _PluginToolBinding(plugin_name, display_name, spec)
                )

        with self._lock:
            self._bindings = staged
        return conflicts

    def tool_ids(self) -> tuple[str, ...]:
        """Sorted registered plugin external tool IDs."""
        with self._lock:
            return tuple(sorted(self._bindings))

    def get_spec(self, tool_id: str, *, plugin_name: str | None = None) -> ExternalToolSpec | None:
        """Return the registered :class:`ExternalToolSpec` for *tool_id*, or ``None``."""
        with self._lock:
            bindings = self._bindings.get(tool_id)
            if not bindings:
                return None
            if plugin_name is not None:
                for binding in bindings:
                    if binding.plugin_name == plugin_name:
                        return binding.spec
                return None
            return _select_representative_binding(bindings).spec

    def _get_binding_and_plugins(
        self, tool_id: str, *, plugin_name: str | None = None
    ) -> tuple[_PluginToolBinding, tuple[str, ...]]:
        with self._lock:
            bindings = self._bindings.get(tool_id)
            if not bindings:
                raise KeyError(f"external tool {tool_id!r} is not registered")
            plugins = tuple(b.plugin_name for b in bindings)
            if plugin_name is not None:
                for binding in bindings:
                    if binding.plugin_name == plugin_name:
                        return binding, plugins
                raise KeyError(f"plugin {plugin_name!r} did not declare external tool {tool_id!r}")
            return _select_representative_binding(bindings), plugins

    def _cached_version_outcome(
        self,
        spec: ExternalToolSpec,
        sig_key: tuple[object, ...],
        *,
        fresh: bool,
    ) -> _VersionProbeOutcome | None:
        if fresh:
            return None
        key = _probe_key(spec)
        now = time.monotonic()
        with self._lock:
            entry = self._version_cache.get(key)
            if entry is None:
                return None
            if entry.sig_key != sig_key or now - entry.at >= self._ttl_s:
                return None
            return entry.outcome

    def _store_version_outcome(
        self,
        spec: ExternalToolSpec,
        sig_key: tuple[object, ...],
        outcome: _VersionProbeOutcome,
    ) -> None:
        key = _probe_key(spec)
        with self._lock:
            self._version_cache[key] = _VersionCacheEntry(
                sig_key=sig_key,
                at=time.monotonic(),
                outcome=outcome,
            )

    def _cached_capabilities(
        self,
        tool_id: str,
        probe_spec: str,
        sig_key: tuple[object, ...],
        *,
        fresh: bool,
    ) -> dict[str, object] | None:
        if fresh:
            return None
        cache_key = (tool_id, probe_spec)
        now = time.monotonic()
        with self._lock:
            entry = self._capability_cache.get(cache_key)
            if entry is None:
                return None
            if entry.sig_key != sig_key or now - entry.at >= self._ttl_s:
                return None
            return dict(entry.capabilities)

    def _store_capabilities(
        self,
        tool_id: str,
        probe_spec: str,
        sig_key: tuple[object, ...],
        capabilities: dict[str, object],
    ) -> None:
        cache_key = (tool_id, probe_spec)
        with self._lock:
            self._capability_cache[cache_key] = _CapabilityCacheEntry(
                sig_key=sig_key,
                at=time.monotonic(),
                capabilities=dict(capabilities),
            )

    def _record_status(self, status: ToolStatus) -> None:
        with self._lock:
            self._last_status[status.id] = status

    def probe_sync_many(
        self,
        tool_ids: Sequence[str] | None = None,
        *,
        fresh: bool = False,
    ) -> dict[str, ToolStatus]:
        """Probe multiple tools synchronously for discovery (never runs ``capability_probe``).

        - Missing binaries (``shutil.which(binary) is None``) spawn **zero** subprocesses.
        - Present, uncached binaries run ``--version`` concurrently via a bounded thread pool.
        - Results populate the shared stat-signature cache used by async runtime calls.
        """
        with self._lock:
            ids = list(tool_ids) if tool_ids is not None else sorted(self._bindings)
            selected: list[tuple[str, _PluginToolBinding, tuple[str, ...]]] = []
            all_specs: list[ExternalToolSpec] = []
            for tid in ids:
                bindings = self._bindings.get(tid)
                if not bindings:
                    continue
                selected.append(
                    (
                        tid,
                        _select_representative_binding(bindings),
                        tuple(b.plugin_name for b in bindings),
                    )
                )
                all_specs.extend(b.spec for b in bindings)

        # Deduplicate unique binary version probes before spawning any threads/subprocesses.
        outcomes_by_key: dict[_ProbeKey, _VersionProbeOutcome] = {}
        pending: list[tuple[_ProbeKey, ExternalToolSpec, str, tuple[object, ...]]] = []
        seen_pending: set[_ProbeKey] = set()

        for spec in all_specs:
            pkey = _probe_key(spec)
            if pkey in outcomes_by_key or pkey in seen_pending:
                continue
            path = _which_binary(spec.binary)
            sig = _cache_signature(spec.binary, path)
            if path is None:
                outcome = _VersionProbeOutcome(kind="missing")
                self._store_version_outcome(spec, sig, outcome)
                outcomes_by_key[pkey] = outcome
                continue
            cached = self._cached_version_outcome(spec, sig, fresh=fresh)
            if cached is not None:
                outcomes_by_key[pkey] = cached
                continue
            seen_pending.add(pkey)
            pending.append((pkey, spec, path, sig))

        if len(pending) == 1:
            pkey, spec, path, sig = pending[0]
            outcome = _run_version_probe_sync(
                spec.binary, path, spec.version_args, spec.compiled_version_regex
            )
            self._store_version_outcome(spec, sig, outcome)
            outcomes_by_key[pkey] = outcome
        elif len(pending) > 1:
            workers = min(len(pending), TOOL_PROBE_MAX_WORKERS)
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = [
                    (
                        pkey,
                        spec,
                        sig,
                        pool.submit(
                            _run_version_probe_sync,
                            spec.binary,
                            path,
                            spec.version_args,
                            spec.compiled_version_regex,
                        ),
                    )
                    for pkey, spec, path, sig in pending
                ]
                for pkey, spec, sig, fut in futures:
                    outcome = fut.result()
                    self._store_version_outcome(spec, sig, outcome)
                    outcomes_by_key[pkey] = outcome

        results: dict[str, ToolStatus] = {}
        for tid, binding, plugins in selected:
            pkey = _probe_key(binding.spec)
            status = _evaluate_binding(binding, outcomes_by_key[pkey], plugins=plugins)
            self._record_status(status)
            results[tid] = status
        return results

    def probe_sync(
        self,
        tool_id: str,
        *,
        plugin_name: str | None = None,
        fresh: bool = False,
        include_capabilities: bool = False,
    ) -> ToolStatus:
        """Synchronously probe one registered tool (for discovery, Doctor, and sync callers)."""
        binding, plugins = self._get_binding_and_plugins(tool_id, plugin_name=plugin_name)
        spec = binding.spec
        path = _which_binary(spec.binary)
        sig = _cache_signature(spec.binary, path)

        if path is None:
            outcome = _VersionProbeOutcome(kind="missing")
            self._store_version_outcome(spec, sig, outcome)
        else:
            cached = self._cached_version_outcome(spec, sig, fresh=fresh)
            if cached is not None:
                outcome = cached
            else:
                outcome = _run_version_probe_sync(
                    spec.binary, path, spec.version_args, spec.compiled_version_regex
                )
                self._store_version_outcome(spec, sig, outcome)

        preliminary = _evaluate_binding(binding, outcome, plugins=plugins)
        if (
            include_capabilities
            and preliminary.state == "ok"
            and preliminary.path is not None
            and spec.capability_probe is not None
        ):
            caps = self._cached_capabilities(spec.id, spec.capability_probe, sig, fresh=fresh)
            if caps is None:
                caps = _run_capability_probe_sync(spec.capability_probe, preliminary.path)
                self._store_capabilities(spec.id, spec.capability_probe, sig, caps)
            status = _evaluate_binding(binding, outcome, plugins=plugins, capabilities=caps)
        else:
            status = preliminary

        if plugin_name is None:
            self._record_status(status)
        return status

    async def probe_tool(
        self,
        tool_id: str,
        *,
        plugin_name: str | None = None,
        fresh: bool = False,
        include_capabilities: bool = True,
    ) -> ToolStatus:
        """Asynchronously probe one registered tool, sharing the stat-signature cache."""
        binding, plugins = self._get_binding_and_plugins(tool_id, plugin_name=plugin_name)
        spec = binding.spec
        path = _which_binary(spec.binary)
        sig = _cache_signature(spec.binary, path)

        if path is None:
            outcome = _VersionProbeOutcome(kind="missing")
            self._store_version_outcome(spec, sig, outcome)
        else:
            cached = self._cached_version_outcome(spec, sig, fresh=fresh)
            if cached is not None:
                outcome = cached
            else:
                outcome = await _run_version_probe_async(
                    spec.binary, path, spec.version_args, spec.compiled_version_regex
                )
                self._store_version_outcome(spec, sig, outcome)

        preliminary = _evaluate_binding(binding, outcome, plugins=plugins)
        if (
            include_capabilities
            and preliminary.state == "ok"
            and preliminary.path is not None
            and spec.capability_probe is not None
        ):
            caps = self._cached_capabilities(spec.id, spec.capability_probe, sig, fresh=fresh)
            if caps is None:
                caps = await _run_capability_probe_async(spec.capability_probe, preliminary.path)
                self._store_capabilities(spec.id, spec.capability_probe, sig, caps)
            status = _evaluate_binding(binding, outcome, plugins=plugins, capabilities=caps)
        else:
            status = preliminary

        if plugin_name is None:
            self._record_status(status)
        return status

    def evaluate_plugin_tools_sync(
        self,
        plugin_name: str,
        *,
        fresh: bool = False,
    ) -> list[tuple[ExternalToolSpec, ToolStatus]]:
        """Evaluate every ``[[external_tool]]`` declared by *plugin_name* against cached probes."""
        with self._lock:
            plugin_bindings = [
                (tid, binding, tuple(b.plugin_name for b in bindings))
                for tid, bindings in self._bindings.items()
                for binding in bindings
                if binding.plugin_name == plugin_name
            ]
        statuses: list[tuple[ExternalToolSpec, ToolStatus]] = []
        for tid, binding, _plugins in plugin_bindings:
            status = self.probe_sync(
                tid,
                plugin_name=plugin_name,
                fresh=fresh,
                include_capabilities=False,
            )
            statuses.append((binding.spec, status))
        return statuses

    def doctor_checks(
        self,
        *,
        include_capabilities: bool = True,
        exclude_ids: frozenset[str] | set[str] = frozenset(),
    ) -> tuple[Check, ...]:
        """Build ``metab doctor`` :class:`Check` rows for every registered external tool."""
        checks: list[Check] = []
        for tool_id in self.tool_ids():
            if tool_id in exclude_ids:
                continue
            status = self.probe_sync(tool_id, include_capabilities=include_capabilities)
            avail = status.to_availability()
            checks.append(
                avail.to_doctor_check(
                    plugin_name=status.plugins[0] if status.plugins else tool_id,
                    display_name=status.display_name,
                )
            )
        return tuple(checks)

    async def tools_snapshot(self, *, fresh: bool = False) -> dict[str, object]:
        """Return the ``GET /api/tools`` payload (core ``git`` first, then plugin tools)."""
        from metabrowser.git.tool_status import core_git_tool_status

        git_status = await asyncio.to_thread(core_git_tool_status, fresh=fresh)
        ids = self.tool_ids()
        plugin_statuses: list[ToolStatus] = []
        if ids:
            plugin_statuses = list(
                await asyncio.gather(
                    *(self.probe_tool(tid, fresh=fresh, include_capabilities=True) for tid in ids)
                )
            )
        return {
            "schema": "metabrowser.tools/1",
            "tools": [
                git_status.to_json(),
                *(status.to_json() for status in plugin_statuses),
            ],
        }

    # ── Runtime health tracking (strictly in-memory) ────────────

    def note_tool_failure(self, tool_id: str, reason: str) -> None:
        """Record a runtime failure on an enabled external tool (in-memory only)."""
        cleaned = " ".join(reason.split())[:_RUNTIME_DETAIL_MAX_CHARS]
        with self._lock:
            state = self._runtime_health.get(tool_id)
            if state is None:
                state = _RuntimeHealthState()
                self._runtime_health[tool_id] = state
            state.consecutive_failures += 1
            state.last_error = cleaned or "tool failed"
            state.last_failure_at = _utc_now_iso()

    def note_tool_success(self, tool_id: str) -> None:
        """Clear runtime failure state after a successful tool run (in-memory only)."""
        with self._lock:
            state = self._runtime_health.get(tool_id)
            if state is None:
                state = _RuntimeHealthState()
                self._runtime_health[tool_id] = state
            state.consecutive_failures = 0
            state.last_error = None
            state.last_ok_at = _utc_now_iso()

    def runtime_health_subsystems(self) -> dict[str, dict[str, object]]:
        """Return strictly in-memory degraded tool subsystems for ``GET /api/health``.

        Zero subprocesses, zero filesystem reads. Absent optional tools
        (``missing_state == "info"``) emit nothing so local folders stay ``online``.
        An enabled tool with consecutive runtime failures emits ``"tool:<id>"`` until
        the next :meth:`note_tool_success`.
        """
        out: dict[str, dict[str, object]] = {}
        with self._lock:
            for tool_id in sorted(self._runtime_health):
                state = self._runtime_health[tool_id]
                if state.consecutive_failures <= 0:
                    continue
                last = self._last_status.get(tool_id)
                bindings = self._bindings.get(tool_id)
                spec = _select_representative_binding(bindings).spec if bindings else None
                # Never degrade health for an absent optional tool.
                if last is not None and last.state == "missing" and last.missing_state == "info":
                    continue
                display_name = (
                    spec.display_name
                    if spec is not None
                    else (last.display_name if last is not None else tool_id)
                )
                count = state.consecutive_failures
                plural = "" if count == 1 else "s"
                out[f"tool:{tool_id}"] = {
                    "id": f"tool:{tool_id}",
                    "level": "degraded",
                    "summary": f"{display_name} failed ({count} consecutive failure{plural}).",
                    "detail": state.last_error or "",
                    "last_ok_at": state.last_ok_at,
                    "refreshing": False,
                    "reset_at": None,
                    "consecutive_failures": count,
                    "depends_on_remote": False,
                }
        return out

    def forget(self, tool_id: str | None = None) -> None:
        """Clear cached probes and runtime health for *tool_id* (or all tools if ``None``)."""
        with self._lock:
            if tool_id is None:
                self._version_cache.clear()
                self._capability_cache.clear()
                self._last_status.clear()
                self._runtime_health.clear()
                return
            bindings = self._bindings.get(tool_id)
            binaries_to_clear = {tool_id}
            if bindings:
                for binding in bindings:
                    binaries_to_clear.add(binding.spec.binary)
                    self._version_cache.pop(_probe_key(binding.spec), None)
            self._version_cache = {
                k: v for k, v in self._version_cache.items() if k[0] not in binaries_to_clear
            }
            self._capability_cache = {
                k: v for k, v in self._capability_cache.items() if k[0] != tool_id
            }
            self._last_status.pop(tool_id, None)
            self._runtime_health.pop(tool_id, None)

    def reset(self) -> None:
        """Clear all registrations, probe caches, and runtime health (for tests)."""
        with self._lock:
            self._bindings.clear()
            self._version_cache.clear()
            self._capability_cache.clear()
            self._last_status.clear()
            self._runtime_health.clear()


_DEFAULT_REGISTRY: Final = ExternalToolRegistry()


def external_tool_registry() -> ExternalToolRegistry:
    """Return the process-wide :class:`ExternalToolRegistry` singleton."""
    return _DEFAULT_REGISTRY


__all__ = [
    "TOOL_PROBE_MAX_WORKERS",
    "TOOL_STATUS_TTL_S",
    "TOOL_VERSION_MAX_BYTES",
    "TOOL_VERSION_TIMEOUT_S",
    "ExternalToolRegistry",
    "MeterChannel",
    "MissingState",
    "ToolRegistrationConflictError",
    "ToolState",
    "ToolStatus",
    "external_tool_registry",
    "parse_tool_version",
    "tool_install_remedy",
    "tool_upgrade_remedy",
]
