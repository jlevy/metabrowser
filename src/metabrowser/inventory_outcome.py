"""Typed answers for an inventory read that cannot be served now.

A complete answer assembled from bounded pages is read at one engine version: the
directory and filtered trees of ``/api/tree`` (`assemble_tree_pages`), its grouped tree
(`assemble_grouped_tree`), the ``/api/catalog`` assembly, and the ``/api/events``
snapshot. A pinned page whose version the provider no longer retains raises
`VersionUnavailableError`, and the assembly restarts; once its bounded attempts run out
it raises the same error. ``/api/rollup`` falls back from its pinned read to one
unpinned read, and a provider that cannot answer that one at its current version raises
it too. The Version Pins section of
``docs/project/architecture/arch-inventory-provider.md`` states the rule.

None of this is a fault of the request, so every consumer reports an inventory error as
one of two outcomes, never as a 500 or a partial answer. `inventory_outcome` maps each
inventory error to its outcome, and each `InventoryOutcome` member's value is its one
stable code:

- ``inventory_version_moved``: the files kept changing while the answer was read
  (`VersionUnavailableError`). The same request shortly after usually succeeds, so it
  carries `INVENTORY_RETRY_AFTER_S`.
- ``inventory_unavailable``: any other inventory error. The inventory is closed or was
  never opened (`InventoryClosedError`, `InventoryNotOpenError`), or it answered
  inconsistently with itself or with the host's bounds (`InventoryConsistencyError`).
  Nothing says waiting will help, so the answer carries no retry hint.

A `QueryWorkLimitError` is neither: it has its own answer, ``inventory_query_limit``.
Each consumer says the outcome in its own form:

- a route answers 503 with `InventoryOutcome.payload` and, when it has a retry hint,
  ``Retry-After``, through the handler `server.py` registers for every
  `InventoryContractError`;
- ``/api/events`` sends ``fs.resync_required`` with the code as its reason and ends, and
  the browser reconnects with its own backoff for a fresh snapshot; a change the event
  bus cannot read again resyncs the connections it reaches the same way;
- ``metab --walk`` stops with `InventoryOutcome.message` as its error.

``metab --api`` reaches the routes in process, so it prints the 503 body and exits
non-zero. `tests/golden/cli-api-inventory-moved.txt` pins both outcomes.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Final, assert_never

from metabrowser.inventory_engine.contract import (
    InventoryContractError,
    QueryWorkLimitError,
    VersionUnavailableError,
)

INVENTORY_RETRY_AFTER_S: Final = 1
"""Seconds a client waits before it asks again after a moved version.

Not measured: it is the smallest delay ``Retry-After`` can express in whole seconds. An
assembly has already retried within the request (`_MAX_ASSEMBLY_ATTEMPTS` in
`inventory_engine/tree_page_assembly.py`, `_CATALOG_ASSEMBLY_ATTEMPTS` in
`events_route.py`), so what the hint adds is only a pause past the burst of changes that
exhausted those attempts; a longer one would keep a reader waiting on a version that has
usually settled by then.
"""


class InventoryOutcome(StrEnum):
    """One answer to an inventory read that cannot be served now.

    The value is the outcome's stable code: a route body's ``code`` and the SSE resync
    reason. The retry hint follows from the outcome, so no answer can pair a code with
    the wrong hint.
    """

    VERSION_MOVED = "inventory_version_moved"
    UNAVAILABLE = "inventory_unavailable"

    @property
    def retry_after_s(self) -> int | None:
        """Whole seconds a client waits before it asks again, or None for no hint."""

        match self:
            case InventoryOutcome.VERSION_MOVED:
                return INVENTORY_RETRY_AFTER_S
            case InventoryOutcome.UNAVAILABLE:
                return None
            case _:  # pragma: no cover - exhaustive
                assert_never(self)

    @property
    def summary(self) -> str:
        """What a reader is told, in one sentence (docs/design-system-messages.md)."""

        match self:
            case InventoryOutcome.VERSION_MOVED:
                return "Files changed while this was being read."
            case InventoryOutcome.UNAVAILABLE:
                return "The folder’s file list is unavailable."
            case _:  # pragma: no cover - exhaustive
                assert_never(self)

    def payload(self) -> dict[str, str | int | None]:
        """The 503 body: the ``error`` and ``code`` of every typed answer, and the hint.

        The hint is in the body as well as in ``Retry-After`` so that ``metab --api``,
        which prints a body and not its headers, shows it.
        """

        return {"error": self.summary, "code": self.value, "retry_after_s": self.retry_after_s}

    def headers(self) -> dict[str, str]:
        """The 503 response's headers: the retry hint in the form HTTP defines, if any."""

        hint = self.retry_after_s
        return {} if hint is None else {"Retry-After": str(hint)}

    def message(self) -> str:
        """The command-line error for the same outcome."""

        hint = self.retry_after_s
        retry = "" if hint is None else f" Try again in {hint}s."
        return f"{self.value}: {self.summary}{retry}"


def inventory_outcome(error: InventoryContractError) -> InventoryOutcome:
    """The outcome of *error*, for every inventory error but a query limit.

    A `QueryWorkLimitError` is not a failure to serve: it has its own answer,
    ``inventory_query_limit``, which names the query and its bound, so it raises
    `TypeError` here rather than being reported as an unavailable inventory.
    """

    match error:
        case QueryWorkLimitError():
            raise TypeError("a query work limit has its own answer, inventory_query_limit")
        case VersionUnavailableError():
            return InventoryOutcome.VERSION_MOVED
        case _:
            return InventoryOutcome.UNAVAILABLE


__all__ = [
    "INVENTORY_RETRY_AFTER_S",
    "InventoryOutcome",
    "inventory_outcome",
]
