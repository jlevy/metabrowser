"""Application-owned inventory runtime helpers for integration tests.

The harness serves whichever provider `METABROWSER_INVENTORY_PROVIDER` selects, resolved
as the application lifespan resolves it, through the sealed factory, so every module
that opens inventory through it runs against any shipped provider unchanged, and behind
the run's lane wrap when it has one (`tests/provider_lane.py`), as the neutral lane
does. A test that needs to hold a provider at a known point passes `ProviderSeams`
(`inventory_engine/seams.py`) rather than patching one provider's internals, and one
that needs the provider's granularity or identity perturbed passes a *wrap* such as
`tests/perturbed_provider.py`. A test that builds a backend itself takes
`selected_inventory_backend`, so it is served what the harness serves.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

from metabrowser.events_route import _EventBus
from metabrowser.inventory_engine.contract import InventoryBackend, InventoryConfig, LifecyclePhase
from metabrowser.inventory_engine.factory import create_inventory_backend
from metabrowser.inventory_engine.runtime import InventoryRuntime, default_inventory_config
from metabrowser.inventory_engine.seams import ProviderSeams
from metabrowser.inventory_engine.selection import InventoryProvider, resolve_provider_selection
from tests.provider_lane import current_lane, wrapped_backend


def selected_inventory_provider() -> InventoryProvider:
    """The provider the environment selects, resolved as the application lifespan does.

    Each test has a configuration directory of its own with no ``config.yml``
    (``tests/conftest.py``), so only the variable chooses here.
    """

    return resolve_provider_selection().provider


def served_provider_name() -> str:
    """The name the provider this run serves gives itself in its diagnostics: its lane's,
    or else the selected provider's own (`tests/provider_lane.py`)."""

    lane = current_lane()
    return lane.provider_name if lane is not None else selected_inventory_provider().value


def selected_inventory_backend(*, seams: ProviderSeams | None = None) -> InventoryBackend:
    """The selected provider's backend, with *seams*, behind the run's lane wrap if any."""

    return wrapped_backend(create_inventory_backend(selected_inventory_provider(), seams=seams))


@dataclass(frozen=True, slots=True)
class InventoryHarness:
    """One runtime, event bus, and request-app state owned by a test."""

    runtime: InventoryRuntime
    bus: _EventBus
    app: SimpleNamespace


async def wait_until_settled(runtime: InventoryRuntime, *, timeout: float = 5.0) -> None:
    """Wait until discovery reaches a terminal serving phase."""

    async def poll() -> None:
        while True:
            _cursor, _version, state = await runtime.coordinator.checkpoint()
            if state.phase in {
                LifecyclePhase.READY,
                LifecyclePhase.WATCHING,
                LifecyclePhase.FAILED,
                LifecyclePhase.STOPPED,
            }:
                return
            await asyncio.sleep(0.01)

    await asyncio.wait_for(poll(), timeout=timeout)


@asynccontextmanager
async def inventory_harness(
    root: Path,
    *,
    config: InventoryConfig | None = None,
    settle: bool = True,
    seams: ProviderSeams | None = None,
    wrap: Callable[[InventoryBackend], InventoryBackend] | None = None,
) -> AsyncGenerator[InventoryHarness]:
    """Open and reliably close an application-shaped inventory plane.

    *seams* reach the selected provider; *wrap*, when given, receives that backend and
    returns the one the runtime serves.
    """

    backend = selected_inventory_backend(seams=seams)
    runtime = InventoryRuntime(
        config=config or default_inventory_config(),
        backend=wrap(backend) if wrap is not None else backend,
    )
    await runtime.open(root)
    if settle:
        await wait_until_settled(runtime)
    cursor, _version, _state = await runtime.coordinator.checkpoint()
    bus = _EventBus(runtime.coordinator, config=runtime.config)
    await bus.start(after=cursor)
    app = SimpleNamespace(
        state=SimpleNamespace(
            inventory_runtime=runtime,
            inventory_event_bus=bus,
        )
    )
    try:
        yield InventoryHarness(runtime=runtime, bus=bus, app=app)
    finally:
        await bus.close()
        await runtime.close()


def next_registry_revision(document: str) -> str:
    """The file-type registry *document* with its revision one higher, whatever it is."""
    return re.sub(
        r"^registry_revision = (\d+)$",
        lambda match: f"registry_revision = {int(match[1]) + 1}",
        document,
        count=1,
        flags=re.MULTILINE,
    )
