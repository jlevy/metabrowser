"""Registry of fail-closed versioned persisted stores and read-only compatibility checks.

Every persisted store that refuses a newer or unknown format on read or write is
registered in :data:`VERSIONED_STORES`. ``tests/test_versioned_store_compatibility.py``
enforces via AST scan that every module defining schema versions, format histories, or
future/newer format errors is either registered here or listed with a stated reason.

Importing this module performs no I/O and loads no plugin, YAML, Pydantic, or SQLite
modules; each store's check imports its owner lazily, and so do the path and the remedy
of a store whose owner alone knows them.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal

type CompatibilityStatus = Literal["ok", "newer", "unknown"]
type StoreLocation = Literal["config", "cache", "cache_source", "plugin_cache"]


@dataclass(frozen=True, slots=True)
class StoreCompatibility:
    """Read-only compatibility verdict for one persisted store instance."""

    store_id: str
    status: CompatibilityStatus
    message: str
    found_version: str | None = None
    supported_version: str | None = None


@dataclass(frozen=True, slots=True)
class VersionedStore:
    """Metadata and read-only compatibility check for a fail-closed persisted store.

    *relative_path* gives the store's path below its location, for the source whose slug
    it is passed when the store is in a source, and *remedy* gives what to do about one
    this release cannot read. Both are functions, called when a verdict is shown, because
    a provider's store is named by the running build's format and cleared by the
    provider's own route, and learning either loads the provider.
    """

    id: str
    location: StoreLocation
    relative_path: Callable[[str | None], str]
    owner_module: str
    remedy: Callable[[], str]
    check: Callable[[Path, str | None], StoreCompatibility | None]


def _always(value: str) -> Callable[..., str]:
    """A store's path or remedy that is the same whatever is asked."""

    def fixed(*_asked: str | None) -> str:
        return value

    return fixed


def _check_config(directory: Path, _source_slug: str | None) -> StoreCompatibility | None:
    from metabrowser.cache.layout import (
        ConfigurationError,
        ConfigurationIOError,
        FutureLayoutFormatError,
        read_config,
    )
    from metabrowser.config_file import CONFIG_FORMAT

    try:
        config = read_config(directory, shared="keep")
    except FutureLayoutFormatError as exc:
        return StoreCompatibility(
            store_id="config",
            status="newer",
            message=str(exc),
            found_version=exc.found,
            supported_version=exc.supported,
        )
    except (ConfigurationError, ConfigurationIOError) as exc:
        return StoreCompatibility(
            store_id="config",
            status="unknown",
            message=str(exc),
            supported_version=CONFIG_FORMAT,
        )
    if config is None:
        return None
    return StoreCompatibility(
        store_id="config",
        status="ok",
        message=f"format {config.format}",
        found_version=config.format,
        supported_version=CONFIG_FORMAT,
    )


def _check_recent_targets(directory: Path, _source_slug: str | None) -> StoreCompatibility | None:
    from metabrowser.home import PrivateStorageError
    from metabrowser.recent_targets import (
        FORMAT,
        NewerFormatError,
        _Damaged,  # pyright: ignore[reportPrivateUsage]
        _load,  # pyright: ignore[reportPrivateUsage]
    )

    try:
        _load(directory, shared="keep")
    except NewerFormatError as exc:
        return StoreCompatibility(
            store_id="recent_targets",
            status="newer",
            message=str(exc),
            found_version=exc.found,
            supported_version=FORMAT,
        )
    except _Damaged as exc:
        return StoreCompatibility(
            store_id="recent_targets",
            status="unknown",
            message=str(exc),
            supported_version=FORMAT,
        )
    except (PrivateStorageError, OSError):
        return None
    return None


def _check_layout(directory: Path, _source_slug: str | None) -> StoreCompatibility | None:
    from metabrowser.cache.layout import (
        LAYOUT_FORMAT,
        FutureLayoutFormatError,
        LayoutError,
        check_layout_format,
    )

    try:
        check_layout_format(directory)
    except FutureLayoutFormatError as exc:
        return StoreCompatibility(
            store_id="layout",
            status="newer",
            message=str(exc),
            found_version=exc.found,
            supported_version=exc.supported,
        )
    except LayoutError as exc:
        return StoreCompatibility(
            store_id="layout",
            status="unknown",
            message=str(exc),
            supported_version=LAYOUT_FORMAT,
        )
    return None


def _check_pull_catalog(home: Path, source_slug: str | None) -> StoreCompatibility | None:
    if source_slug is None:
        raise ValueError("pull_catalog compatibility check requires a source slug")
    from metabrowser.builtin_plugins.github.pull_catalog import (
        CATALOG_SCHEMA,
        catalog_refusal,
    )

    # A check writes nothing: a store this build has not opened is not born here.
    refusal = catalog_refusal(home, source_slug, carry=False)
    if refusal is None:
        return None
    status, message = refusal
    return StoreCompatibility(
        store_id="pull_catalog",
        status=status,
        message=message,
        supported_version=str(CATALOG_SCHEMA),
    )


def _pull_catalog_path(source_slug: str | None) -> str:
    """The catalog of this build's provider store, below the source's directory."""

    if source_slug is None:
        raise ValueError("the pull catalog's path requires a source slug")
    from metabrowser.cache.paths import source_directory, source_pulls_catalog

    return source_pulls_catalog(source_slug).removeprefix(f"{source_directory(source_slug)}/")


def _pull_catalog_remedy() -> str:
    """Clear this build's store for the repository, and nothing another version keeps.

    ``metab cache clean --source`` is not the remedy: it removes the whole source, and
    with it what every other version of Metabrowser saved for the repository.
    """

    from metabrowser.builtin_plugins.github.gh_lists import cache_clear_command

    return (
        "Open the repository in Metabrowser and choose Reset saved data on its GitHub "
        f"notice, or run `{cache_clear_command('', checkout=True)}` in a checkout of it. "
        "Either clears only what this version of Metabrowser saved for the repository, "
        "and the next refresh fetches it again."
    )


def _check_agents_ledger(directory: Path, _source_slug: str | None) -> StoreCompatibility | None:
    from metabrowser.builtin_plugins.agents.ledger import (
        LEDGER_SCHEMA,
        check_ledgers_compatibility,
    )

    verdict = check_ledgers_compatibility(directory)
    if verdict is None:
        return None
    status, message, found = verdict
    compat_status: CompatibilityStatus = "newer" if status == "newer" else "unknown"
    return StoreCompatibility(
        store_id="agents_ledger",
        status=compat_status,
        message=message,
        found_version=found,
        supported_version=str(LEDGER_SCHEMA),
    )


VERSIONED_STORES: Final[tuple[VersionedStore, ...]] = (
    VersionedStore(
        id="config",
        location="config",
        relative_path=_always("config.yml"),
        owner_module="metabrowser.cache.layout",
        remedy=_always(
            "Upgrade Metabrowser to a release that reads this configuration format, "
            "or set METABROWSER_CONFIG_DIR to a different private absolute directory. "
            "Keep the newer configuration intact."
        ),
        check=_check_config,
    ),
    VersionedStore(
        id="recent_targets",
        location="config",
        relative_path=_always("recent-targets.yml"),
        owner_module="metabrowser.recent_targets",
        remedy=_always(
            "Upgrade Metabrowser to a release that reads this recent-targets format, "
            "or set METABROWSER_CONFIG_DIR to a different private absolute directory. "
            "Keep the newer file intact."
        ),
        check=_check_recent_targets,
    ),
    VersionedStore(
        id="layout",
        location="cache",
        relative_path=_always("layout.yml"),
        owner_module="metabrowser.cache.layout",
        remedy=_always(
            "Upgrade Metabrowser to a release that reads this cache format, "
            "or set METABROWSER_CACHE_DIR to a different private absolute directory. "
            "Keep the newer cache intact."
        ),
        check=_check_layout,
    ),
    VersionedStore(
        id="pull_catalog",
        location="cache_source",
        relative_path=_pull_catalog_path,
        owner_module="metabrowser.builtin_plugins.github.pull_catalog",
        remedy=_pull_catalog_remedy,
        check=_check_pull_catalog,
    ),
    VersionedStore(
        id="agents_ledger",
        location="plugin_cache",
        relative_path=_always("plugins/agents"),
        owner_module="metabrowser.builtin_plugins.agents.ledger",
        remedy=_always(
            "Upgrade Metabrowser to a release that reads this agents ledger schema, "
            "or remove plugins/agents/ledger-*.sqlite under your cache directory so "
            "Metabrowser rebuilds it from the original agent transcripts."
        ),
        check=_check_agents_ledger,
    ),
)

_STORES_BY_ID: Final[dict[str, VersionedStore]] = {store.id: store for store in VERSIONED_STORES}


def versioned_store(store_id: str) -> VersionedStore:
    """Return the registered :class:`VersionedStore` for *store_id*."""
    return _STORES_BY_ID[store_id]


def stores_at(location: StoreLocation) -> tuple[VersionedStore, ...]:
    """Return every registered :class:`VersionedStore` living at *location*."""
    return tuple(store for store in VERSIONED_STORES if store.location == location)


__all__ = [
    "VERSIONED_STORES",
    "CompatibilityStatus",
    "StoreCompatibility",
    "StoreLocation",
    "VersionedStore",
    "stores_at",
    "versioned_store",
]
