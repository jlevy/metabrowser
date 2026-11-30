"""Sealed construction point for in-tree inventory providers.

The names are :class:`~metabrowser.inventory_engine.selection.InventoryProvider`, and
which one a process serves is ``inventory_engine/selection.py``'s to say; this module is
the only one that imports a concrete provider (``tests/test_inventory_provider_ownership.py``).
"""

from __future__ import annotations

from typing import assert_never

from metabrowser.inventory_engine.contract import InventoryBackend
from metabrowser.inventory_engine.providers.python_inventory import PythonInventoryBackend
from metabrowser.inventory_engine.seams import ProviderSeams
from metabrowser.inventory_engine.selection import (
    DEFAULT_INVENTORY_PROVIDER,
    InventoryProvider,
    require_installed,
    resolve_inventory_provider,
)


def create_inventory_backend(
    provider: InventoryProvider | str = DEFAULT_INVENTORY_PROVIDER,
    *,
    seams: ProviderSeams | None = None,
) -> InventoryBackend:
    """Construct the selected backend or fail explicitly.

    An unknown name raises ``UnknownInventoryProviderError``, and a provider this
    environment cannot construct ``InventoryProviderUnavailableError``, before anything
    is imported for it; a provider that an install adds is imported in its own branch,
    after that check. *seams* are the test and measurement seams in
    `inventory_engine/seams.py`; the application passes none.
    """

    selected = require_installed(resolve_inventory_provider(provider))
    if selected is InventoryProvider.PYTHON:
        return PythonInventoryBackend(seams=seams)
    if selected is InventoryProvider.FDU:
        # Imported here, after the availability check: the module imports fdu, which only
        # the `fdu` extra installs, and a process serving Python never loads it.
        from metabrowser.inventory_engine.providers.fdu_inventory import FduInventoryBackend

        return FduInventoryBackend(seams=seams)
    assert_never(selected)


__all__ = ["create_inventory_backend"]
