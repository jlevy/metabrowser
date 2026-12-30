"""Declarative availability checks for Metabrowser plugins.

A plugin that depends on an optional external tool or runtime condition can declare
``[plugin] availability = "module.path:callable"`` in its ``manifest.toml``. Discovery
runs the callable once for built-in and entry-point plugins (operator-directory plugins
are JavaScript-only and never run Python):

- ``enabled=True`` loads the plugin normally and keeps its :class:`PluginAvailability`
  so ``metab doctor`` can report its ``ok`` check row.
- ``enabled=False`` places the plugin in ``DiscoveryResult.disabled`` instead of
  ``DiscoveryResult.plugins``. Because every server registration reads
  ``DiscoveryResult.plugins``, a disabled plugin mounts no routes, kinds, views, table
  sources, or static assets by construction, and raises no discovery error.

A malformed return value or an unexpected exception from the callable is still a hard
discovery error so broken manifests surface loudly.
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from metabrowser.tool_install import Remedy

if TYPE_CHECKING:
    from metabrowser.cli.doctor import Check
    from metabrowser.plugin_loader.discovery import LoadedPlugin

type AvailabilityDoctorState = Literal["ok", "info", "warning"]
"""Doctor severity an availability check may report (never ``problem``)."""

_ALLOWED_DOCTOR_STATES = frozenset({"ok", "info", "warning"})


@dataclass(frozen=True, slots=True)
class PluginAvailability:
    """Outcome of a plugin's ``[plugin] availability`` check."""

    enabled: bool
    doctor_state: AvailabilityDoctorState
    summary: str
    details: tuple[tuple[str, str], ...] = ()
    remedy: Remedy | None = None
    check_id: str | None = None
    check_title: str | None = None

    def to_remedy_json(self) -> dict[str, str | None] | None:
        return self.remedy.to_json() if self.remedy is not None else None

    def to_doctor_check(self, *, plugin_name: str, display_name: str) -> Check:
        """Project this availability result into a standard ``metab doctor`` check row."""
        from metabrowser.cli.doctor import Check

        return Check(
            id=self.check_id or f"plugin:{plugin_name}",
            title=self.check_title or display_name or plugin_name,
            state=self.doctor_state,
            summary=self.summary,
            details=self.details,
            remedy=self.remedy,
        )


@dataclass(frozen=True, slots=True)
class DisabledPlugin:
    """A discovered, valid plugin kept inactive because its availability check was unmet."""

    plugin: LoadedPlugin
    availability: PluginAvailability


def evaluate_availability(spec: str) -> PluginAvailability:
    """Import and invoke ``module.path:callable`` and validate its :class:`PluginAvailability`.

    Raises ``ImportError``, ``AttributeError``, ``TypeError``, ``ValueError``, or whatever
    the callable raises so discovery records it as a load error.
    """
    module_name, sep, attr = spec.partition(":")
    if not sep or not module_name or not attr:
        raise ValueError(f"malformed availability callable {spec!r}; expected module.path:callable")
    module = importlib.import_module(module_name)
    target = getattr(module, attr)
    if not callable(target):
        raise TypeError(f"{spec!r} is not callable")
    outcome = target()
    if not isinstance(outcome, PluginAvailability):
        raise TypeError(f"{spec!r} returned {type(outcome).__name__}, expected PluginAvailability")
    if outcome.doctor_state not in _ALLOWED_DOCTOR_STATES:
        raise ValueError(
            f"{spec!r} returned invalid doctor_state {outcome.doctor_state!r}; "
            "expected 'ok', 'info', or 'warning'"
        )
    return outcome


__all__ = [
    "AvailabilityDoctorState",
    "DisabledPlugin",
    "PluginAvailability",
    "evaluate_availability",
]
