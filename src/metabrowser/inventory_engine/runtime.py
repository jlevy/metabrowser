"""Application-owned composition root for the inventory engine."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Final

from metabrowser.constants import LOGS_DIR, STATE_DIR
from metabrowser.file_type_registry import load_file_type_registry_document
from metabrowser.inventory_engine.contract import (
    DiscoveryBudget,
    InventoryBackend,
    InventoryConfig,
    native_inventory_path,
)
from metabrowser.inventory_engine.coordinator import (
    HostChange,
    HostVersion,
    InventoryCoordinator,
)
from metabrowser.inventory_engine.factory import (
    InventoryProvider,
    UnknownInventoryProviderError,
    create_inventory_backend,
    inventory_provider_choices,
    resolve_inventory_provider,
)
from metabrowser.invisible_chars import display_segment
from metabrowser.projections import (
    invalidate_all_projection_caches,
)
from metabrowser.projections import (
    invalidate_path as invalidate_projection_path,
)
from metabrowser.settings import (
    INVENTORY_MAX_FILES,
    SSE_BUS_INVENTORY_QUEUE_SIZE,
)
from metabrowser.source import RepositorySubject


def default_inventory_config() -> InventoryConfig:
    """Build the provider config matching Metabrowser's current inventory scope."""

    return InventoryConfig(
        registry_document=load_file_type_registry_document(),
        budget=DiscoveryBudget(max_files=INVENTORY_MAX_FILES),
        hidden_allowlist=tuple(sorted((LOGS_DIR, STATE_DIR))),
        change_queue_size=SSE_BUS_INVENTORY_QUEUE_SIZE,
    )


# The variable that chooses the provider. It is read from the process environment only:
# `dotenv.py` refuses it from a browsed folder's `.env`, because a folder must not choose
# the engine that walks it.
INVENTORY_PROVIDER_ENV: Final = "METABROWSER_INVENTORY_PROVIDER"
# How much of a refused value the refusal repeats: every provider name is far shorter, and
# a variable can hold kilobytes, all of which would land on one line.
_QUOTED_CHARS: Final = 40


def _quoted(value: str) -> str:
    """*value* as a refusal repeats it: `repr` escapes controls and the surrogates
    `os.environ` keeps for undecodable bytes, cut at `_QUOTED_CHARS`, with what a reader
    could not see made visible."""

    text = repr(value[:_QUOTED_CHARS]) + ("…" if len(value) > _QUOTED_CHARS else "")
    return display_segment(text.encode(errors="surrogateescape"))


def inventory_provider_from_environment() -> InventoryProvider:
    """The provider `INVENTORY_PROVIDER_ENV` names, or the Python provider when it is unset.

    An unknown name, the empty one included, raises `UnknownInventoryProviderError`, whose
    message repeats the value and names the variable, rather than falling back.
    """

    named = os.environ.get(INVENTORY_PROVIDER_ENV)
    if named is None:
        return InventoryProvider.PYTHON
    try:
        return resolve_inventory_provider(named)
    except UnknownInventoryProviderError as error:
        raise UnknownInventoryProviderError(
            f"{INVENTORY_PROVIDER_ENV} {_quoted(named)} is not an inventory provider this "
            f"build ships; set it to {inventory_provider_choices()}, or unset it"
        ) from error


class InventoryRuntime:
    """Own one coordinator for one application lifespan.

    *backend*, when given, is served instead of the one *provider* names: a harness that
    builds the backend itself, with the test seams of `inventory_engine/seams.py` or
    wrapped as `tests/perturbed_provider.py` wraps it, passes it here. The application
    lifespan passes none.
    """

    def __init__(
        self,
        *,
        provider: InventoryProvider | str = InventoryProvider.PYTHON,
        config: InventoryConfig | None = None,
        backend: InventoryBackend | None = None,
    ) -> None:
        self.config = config if config is not None else default_inventory_config()
        self.coordinator = InventoryCoordinator(
            backend=backend if backend is not None else create_inventory_backend(provider),
            config=self.config,
        )
        self._root: Path | None = None
        # One grouped-tree assembly at a time (`/api/tree?group_by=`). A grouped read
        # retains every group's remaining rows at once for its continuations, and the
        # provider keeps all continuations within `MAX_ASSEMBLED_ROWS`, evicting the
        # oldest first; overlapping grouped reads on a wide folder evicted each other's
        # pages and reran whole passes, and failed past a few at once. Overlap buys no
        # throughput either: the passes share the interpreter lock, so one, two, and four
        # at once took 2.5, 5.2, and 10.8 s on 200,000 files in 20 folders (review B of
        # #466, B1). A read waits its turn instead.
        self.grouped_tree_admission = asyncio.Lock()
        self._remove_invalidation_listener = self.coordinator.add_invalidation_listener(
            self._invalidate_host_projections
        )

    def _invalidate_host_projections(self, change: HostChange) -> None:
        root = self._root
        if root is None:
            return
        if change.reset or change.all_dirty:
            invalidate_all_projection_caches()
            return
        if not change.facts_changed:
            return
        # The coordinator publishes every entry it discovers, so this listener sees the
        # whole first walk, against projection caches that are still empty. Resolving
        # each path, a syscall, once per cache measured 45,516 resolves for 22,758
        # entries on this repository, about 2s of a 4.9s walk. `MtimeCache.delete`
        # returns before resolving anything when its cache is empty, which removes that
        # cost without changing what is invalidated. Skipping this loop during discovery
        # instead would also skip real watcher and `refresh()` invalidations that arrive
        # during the first walk, since the watcher starts before it.
        for relative_path in change.dirty_paths:
            # Dirty paths are canonical identities; the projection caches are keyed by
            # resolved filesystem paths, so this crosses back to the platform spelling.
            native_relative = native_inventory_path(relative_path)
            if native_relative is None:
                continue
            invalidate_projection_path(root / native_relative)

    async def open(self, root: Path) -> HostVersion:
        """Open the initial served root."""

        version = await self.coordinator.open(root)
        self._root = await asyncio.to_thread(root.resolve)
        return version

    async def open_subject(self, subject: RepositorySubject) -> HostVersion:
        """Open inventory for a navigable, indexable subject.

        A Git pin leaves ``_root`` unset so projection invalidation stays off.
        """

        version = await self.coordinator.open_subject(subject)
        root = subject.filesystem_root
        self._root = None if root is None else await asyncio.to_thread(root.resolve)
        return version

    async def replace_root(self, root: Path) -> HostVersion:
        """Replace the served root within the same application lifespan."""

        version = await self.coordinator.replace_root(root)
        self._root = await asyncio.to_thread(root.resolve)
        return version

    async def close(self) -> None:
        """Promptly stop and join all inventory work."""

        await self.coordinator.close()
        self._remove_invalidation_listener()
        self._root = None


__all__ = [
    "INVENTORY_PROVIDER_ENV",
    "InventoryRuntime",
    "default_inventory_config",
    "inventory_provider_from_environment",
]
