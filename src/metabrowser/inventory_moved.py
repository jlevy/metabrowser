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

A provider can also fail, and the coordinator replaces its handle (D14 in the same
document). None of these is a fault of the request, so every consumer reports them as one
of three outcomes, never as a 500 or a partial answer. `inventory_outcome` maps every
inventory error to its outcome, and `InventoryOutcomeCode` holds each outcome's one
stable code:

- ``inventory_version_moved``: the files kept changing while the answer was read
  (`VersionUnavailableError`). The same request shortly after usually succeeds.
- ``inventory_provider_failed``: the provider failed while the answer was read, and
  retrying is again the remedy. That is a `ProviderFailureError` from the provider;
  `InventoryRecoveringError` while the supervisor reopens the root; a command that
  returned on a handle recovery detached; a refresh whose publication the stopped relay
  could not confirm (`InventoryPublicationError`); and a provider answer inconsistent
  with itself or with the host's bounds (`InventoryConsistencyError`).
- ``inventory_unavailable``: no answer will come soon. The root was left failed once
  its recovery budget was spent (`InventoryRootFailedError`), and the retry hint is the
  seconds until its next re-probe (`RootOutage.reprobe_in_s`); or the inventory is
  closed or was never opened (`InventoryClosedError`, `InventoryNotOpenError`), which
  nothing will reopen, so the answer carries no retry hint at all.

The first two are transient and carry `INVENTORY_RETRY_AFTER_S`. Each consumer says the
outcome in its own form:

- a route answers 503 with `InventoryOutcome.payload` and, when it has a retry hint,
  ``Retry-After``, through the handler `server.py` registers for every
  `InventoryContractError`; `QueryWorkLimitError` keeps its own, more specific handler
  and its ``inventory_query_limit`` answer;
- ``/api/events`` sends ``fs.resync_required`` with the code as its reason and ends,
  and the browser reconnects with its own backoff for a fresh snapshot; a change the
  event bus cannot project resyncs its connections the same way;
- ``metab --walk`` stops with `InventoryOutcome.message` as its error.

``metab --api`` reaches the routes in process, so it prints the 503 envelope and exits
non-zero. `tests/golden/cli-api-inventory-moved.txt` pins all three outcomes.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from metabrowser.inventory_engine.contract import (
    InventoryClosedError,
    InventoryContractError,
    QueryWorkLimitError,
    VersionUnavailableError,
)
from metabrowser.inventory_engine.coordinator import (
    InventoryNotOpenError,
    InventoryRootFailedError,
)

INVENTORY_RETRY_AFTER_S: Final = 1
"""Seconds a client waits before it asks again after a transient outcome.

Not measured: it is the smallest delay ``Retry-After`` can express in whole seconds. An
assembly has already retried within the request (`_MAX_ASSEMBLY_ATTEMPTS` in
`inventory_engine/tree_page_assembly.py`, `_CATALOG_ASSEMBLY_ATTEMPTS` in
`events_route.py`), so what the hint adds is only a pause past the burst of changes that
exhausted those attempts; a longer one would keep a reader waiting on a version that has
usually settled by then. The supervisor's first reopen is immediate
(`RECOVERY_ATTEMPT_DELAYS_S`), so the same holds for a provider failure.
"""


class InventoryOutcomeCode(StrEnum):
    """The stable token of each outcome: a route body's ``code`` and the SSE resync reason."""

    VERSION_MOVED = "inventory_version_moved"
    PROVIDER_FAILED = "inventory_provider_failed"
    UNAVAILABLE = "inventory_unavailable"


# What a reader is told, one sentence each (docs/design-system-messages.md): a route
# body's `error`, and the command line's error before its retry hint and code.
_SUMMARIES: Final[Mapping[InventoryOutcomeCode, str]] = {
    InventoryOutcomeCode.VERSION_MOVED: "Inventory changed while this answer was read",
    InventoryOutcomeCode.PROVIDER_FAILED: (
        "The inventory provider failed while this answer was read"
    ),
    InventoryOutcomeCode.UNAVAILABLE: "The folder's inventory is unavailable",
}
_MESSAGES: Final[Mapping[InventoryOutcomeCode, str]] = {
    InventoryOutcomeCode.VERSION_MOVED: "the inventory changed while this answer was read",
    InventoryOutcomeCode.PROVIDER_FAILED: (
        "the inventory provider failed while this answer was read"
    ),
    InventoryOutcomeCode.UNAVAILABLE: "the folder's inventory is unavailable",
}


@dataclass(frozen=True, slots=True)
class InventoryOutcome:
    """One answer to an inventory read that cannot be served now.

    ``retry_after_s`` is how long a client waits before it asks again, in whole seconds,
    or None when nothing will change on its own, and the answer carries no hint.
    """

    code: InventoryOutcomeCode
    retry_after_s: int | None

    def __post_init__(self) -> None:
        if self.retry_after_s is not None and self.retry_after_s < 1:
            raise ValueError("retry_after_s must be at least one second")

    def payload(self) -> dict[str, str | int | None]:
        """The 503 body: the existing ``error`` and ``code`` envelope, plus the retry hint."""

        return {
            "error": _SUMMARIES[self.code],
            "code": self.code.value,
            "retry_after_s": self.retry_after_s,
        }

    def headers(self) -> dict[str, str]:
        """The 503 response's headers: the retry hint in the form HTTP defines, if any."""

        if self.retry_after_s is None:
            return {}
        return {"Retry-After": str(self.retry_after_s)}

    def message(self) -> str:
        """The command-line error for the same outcome."""

        if self.retry_after_s is None:
            return f"{_MESSAGES[self.code]} ({self.code.value})"
        return f"{_MESSAGES[self.code]}; retry in {self.retry_after_s}s ({self.code.value})"


def inventory_outcome(error: InventoryContractError) -> InventoryOutcome:
    """The outcome of *error*, for every inventory error but a query limit.

    A `QueryWorkLimitError` is not a failure to serve: it has its own answer,
    ``inventory_query_limit``, which names the query and its bound, so it raises
    `TypeError` here rather than being mistaken for a provider failure.
    """

    match error:
        case QueryWorkLimitError():
            raise TypeError("a query work limit has its own answer, inventory_query_limit")
        case InventoryRootFailedError(outage=outage):
            return InventoryOutcome(InventoryOutcomeCode.UNAVAILABLE, outage.reprobe_in_s)
        case InventoryClosedError() | InventoryNotOpenError():
            return InventoryOutcome(InventoryOutcomeCode.UNAVAILABLE, None)
        case VersionUnavailableError():
            return InventoryOutcome(InventoryOutcomeCode.VERSION_MOVED, INVENTORY_RETRY_AFTER_S)
        case _:
            return InventoryOutcome(InventoryOutcomeCode.PROVIDER_FAILED, INVENTORY_RETRY_AFTER_S)


__all__ = [
    "INVENTORY_RETRY_AFTER_S",
    "InventoryOutcome",
    "InventoryOutcomeCode",
    "inventory_outcome",
]
