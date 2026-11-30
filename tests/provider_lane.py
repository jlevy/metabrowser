"""Which inventory provider a whole test run serves, beside the one its environment selects.

A run serves the provider ``METABROWSER_INVENTORY_PROVIDER`` selects, through the sealed
factory, as a served folder does. A *lane* can also be installed here, whose wrap every
backend built in the run's process is served behind: the application lifespan's and
``--walk``'s, through `InventoryRuntime`, and the test harnesses', through
`wrapped_backend`. `tests/neutral_provider.py`, the neutral lane, installs one; nothing
else does, and nothing in ``src/`` reads this module, so no ``metab`` command and no
``config.yml`` can select what a lane serves.

A test that reaches into the Python provider's own internals, its store or its walker, is
marked ``python_provider`` with its reason, and ``tests/conftest.py`` serves it the
Python provider unwrapped whatever the lane (:func:`suspended_lane`), so it runs in every
lane rather than failing in one or being skipped there.

This module imports no part of the server, so ``tests/conftest.py`` can import it before
anything reads the environment it sets.
"""

from __future__ import annotations

from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from metabrowser.inventory_engine.contract import InventoryBackend

type RunWrap = Callable[[InventoryBackend], InventoryBackend]

PYTHON_PROVIDER_MARKER: Final = "python_provider"
PYTHON_PROVIDER_HELP: Final = (
    "reaches the Python inventory provider's own internals, so it is served that provider "
    "unwrapped whatever the run selects; set with the internal it reaches as the reason "
    "(tests/provider_lane.py)"
)


@dataclass(frozen=True, slots=True)
class Lane:
    """A provider a whole run serves: the selected one behind *wrap*, which names itself
    *provider_name* in its diagnostics."""

    provider_name: str
    wrap: RunWrap


_lane: Lane | None = None


def current_lane() -> Lane | None:
    """The lane this run serves, or ``None`` for the selected provider as it is."""

    return _lane


def install_lane(lane: Lane | None) -> None:
    """Serve every backend built from now on as *lane* says, or as it is."""

    global _lane
    _lane = lane


def wrapped_backend(backend: InventoryBackend) -> InventoryBackend:
    """*backend* behind this run's lane, if it has one."""

    lane = _lane
    return backend if lane is None else lane.wrap(backend)


@contextmanager
def suspended_lane() -> Generator[None]:
    """Serve backends as they are until the block ends, as a ``python_provider`` test
    needs."""

    global _lane
    lane, _lane = _lane, None
    try:
        yield
    finally:
        _lane = lane


__all__ = [
    "PYTHON_PROVIDER_HELP",
    "PYTHON_PROVIDER_MARKER",
    "Lane",
    "RunWrap",
    "current_lane",
    "install_lane",
    "suspended_lane",
    "wrapped_backend",
]
