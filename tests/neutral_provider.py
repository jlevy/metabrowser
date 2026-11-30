"""The neutral lane: serve a whole pytest run a deliberately different inventory provider.

``make test-neutral`` loads this plugin (``-p tests.neutral_provider``) and runs the
product inventory suites with every backend built in the process served behind
`tests/perturbed_provider.py`'s :data:`~tests.perturbed_provider.NEUTRAL` perturbation:
renamed, with its observer's own words renamed too, its data batches split into a
state-only half and the data at versions of their own, its sequences strided and offset
per handle, its batches coalesced over a window and made all-dirty past fdu's dirty-path
bound and while discovery runs, its pages cut short and continued, and every delivery
delayed. Everything it changes is a choice the contract leaves to a provider, so a test
that passes on the shipped provider and fails here has found a place where the host, or
the test, relied on that provider's habits rather than on the contract (Inventory
Provider Contract, Provider Conformance Registry). It does not make every such choice
differently: its projections are the shipped provider's, so aggregates are pending, and
`empty` unknown, only where that provider reports them so (The Neutral Lane).

It is a lane, not a provider: the wrap is installed through `tests/provider_lane.py`,
which reaches the application lifespan and ``--walk`` by wrapping the sealed factory
where `InventoryRuntime` calls it, and the test harnesses through
`tests.inventory_harness.selected_inventory_backend`. Nothing in ``src/`` names it, so
no ``metab`` flag, variable, or ``config.yml`` setting selects it, and a ``metab``
subprocess a test starts serves the provider its own selection names. A test that
reaches the Python provider's internals is marked ``python_provider`` and served that
provider unwrapped here too.

xdist starts its workers with the run's arguments, so each worker loads this plugin.
"""

from __future__ import annotations

from typing import Final

import pytest

from metabrowser.inventory_engine import runtime
from metabrowser.inventory_engine.contract import InventoryBackend
from metabrowser.inventory_engine.factory import create_inventory_backend
from metabrowser.inventory_engine.seams import ProviderSeams
from metabrowser.inventory_engine.selection import DEFAULT_INVENTORY_PROVIDER, InventoryProvider
from tests.perturbed_provider import NEUTRAL, PerturbedBackend
from tests.provider_lane import Lane, install_lane, wrapped_backend

_PATCH: Final = pytest.StashKey[pytest.MonkeyPatch]()
# What the neutral provider calls itself.
NEUTRAL_NAME: Final = NEUTRAL.provider_name or "neutral"


def neutral(backend: InventoryBackend) -> InventoryBackend:
    """*backend* as the neutral lane serves it."""

    return PerturbedBackend(backend, NEUTRAL)


def pytest_configure(config: pytest.Config) -> None:
    def lane_backend(
        provider: InventoryProvider | str = DEFAULT_INVENTORY_PROVIDER,
        *,
        seams: ProviderSeams | None = None,
    ) -> InventoryBackend:
        return wrapped_backend(create_inventory_backend(provider, seams=seams))

    patch = pytest.MonkeyPatch()
    patch.setattr(runtime, "create_inventory_backend", lane_backend)
    config.stash[_PATCH] = patch
    install_lane(Lane(provider_name=NEUTRAL_NAME, wrap=neutral))


def pytest_unconfigure(config: pytest.Config) -> None:
    install_lane(None)
    patch = config.stash.get(_PATCH, None)
    if patch is not None:
        patch.undo()


def pytest_report_header(config: pytest.Config) -> str:
    del config
    return "inventory lane: neutral (tests/neutral_provider.py)"


__all__ = ["neutral"]
