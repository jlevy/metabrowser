"""Sealed construction point for in-tree inventory providers."""

from __future__ import annotations

from enum import StrEnum
from typing import assert_never

from metabrowser.errors import CLIError
from metabrowser.inventory_engine.contract import InventoryBackend
from metabrowser.inventory_engine.providers.python_inventory import PythonInventoryBackend
from metabrowser.inventory_engine.seams import ProviderSeams


class InventoryProvider(StrEnum):
    """Inventory implementations shipped in this Metabrowser build."""

    PYTHON = "python"


class UnknownInventoryProviderError(CLIError, ValueError):
    """A name that is no provider this build ships.

    A `CLIError`, so a command that reads the name reports one `Error:` line and exits 1
    rather than printing a traceback; `str()` names what to choose instead.
    """


def inventory_provider_choices() -> str:
    """The shipped names as a sentence reads them: `python`, or `a, b, or c`."""

    names = [provider.value for provider in InventoryProvider]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + f", or {names[-1]}"


def resolve_inventory_provider(provider: InventoryProvider | str) -> InventoryProvider:
    """The shipped provider *provider* names, ignoring case and surrounding space.

    An unknown name raises `UnknownInventoryProviderError` rather than falling back to
    another provider.
    """

    normalized = str(provider).strip().lower()
    try:
        return InventoryProvider(normalized)
    except ValueError as error:
        raise UnknownInventoryProviderError(
            f"unknown inventory provider: {provider!r}; choose {inventory_provider_choices()}"
        ) from error


def create_inventory_backend(
    provider: InventoryProvider | str = InventoryProvider.PYTHON,
    *,
    seams: ProviderSeams | None = None,
) -> InventoryBackend:
    """Construct the selected backend or fail explicitly for an unknown name.

    *seams* are the test and measurement seams in `inventory_engine/seams.py`; the
    application passes none.
    """

    selected = resolve_inventory_provider(provider)
    if selected is InventoryProvider.PYTHON:
        return PythonInventoryBackend(seams=seams)
    assert_never(selected)


__all__ = [
    "InventoryProvider",
    "UnknownInventoryProviderError",
    "create_inventory_backend",
    "inventory_provider_choices",
    "resolve_inventory_provider",
]
