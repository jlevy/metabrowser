"""Logical paths of the ``f04`` layout, relative to the application home.

Every cache module and the read routes spell layout locations through these names, so a
physical spelling changes in one place. Callers pass only validated slugs, store keys,
and entry names; the helpers refuse anything else rather than build a path from it.
"""

from __future__ import annotations

from typing import Final, Literal

from metabrowser.cache.identity import is_slug, is_store_key
from metabrowser.cache.locks import is_entry_name
from metabrowser.cache.providers import provider_store_format
from metabrowser.config_file import CONFIG_MAX_BYTES, CONFIG_RECORD

CACHE_ROOT: Final = "."
LAYOUT_RECORD: Final = "layout.yml"
STAGING: Final = "staging"
FONTS: Final = "fonts"
SOURCES: Final = "sources"
# The directory of the repository stores, one per Git database. Its name is `repos`, and
# the code still says "repository store" for an entry of it. An `f02` home named it
# `repository-stores` (``store_rename.LEGACY_REPOSITORY_STORES``).
REPOSITORY_STORES: Final = "repos"
# The bare repository inside a store, and inside a staging entry that becomes one.
REPOSITORY_GIT: Final = "repository.git"
# The directory, in a source, of its provider stores: one for each provider format, named
# by the format's id. This is the one spelling of it, here and in every test
# (``tests/test_provider_store_paths.py``).
PROVIDER_STORES: Final = "provider"
# Where every version before provider stores keeps the same data: one directory for all
# of them. Those versions own it. This one never creates, writes, or removes anything in
# it, short of removing the whole source.
_LEGACY_PULLS: Final = "pulls"
_CATALOG: Final = "catalog.sqlite3"
# What a provider store records of its own birth, beside its catalog
# (``builtin_plugins/github/provider_seed.py``).
_BIRTH_RECORD: Final = "format.json"
STAGING_LOCKS: Final = "locks/staging"
# The GitHub URL grammar's ``^[1-9][0-9]{0,9}$``.
MAX_PULL_REQUEST_NUMBER: Final = 9_999_999_999
# The catalog filters a provider exposes: GitHub's open, closed, or all pull requests.
type PullListName = Literal["all", "open", "closed"]
PULL_LIST_NAMES: Final[tuple[PullListName, ...]] = ("all", "open", "closed")

type SourceRecordName = Literal["source.yml", "state.yml", "store-alias.yml"]
type StoreRecordName = Literal["store.yml", "state.yml"]


def source_directory(slug: str) -> str:
    """Return ``sources/<slug>``."""

    if not is_slug(slug):
        raise ValueError("invalid source slug")
    return f"{SOURCES}/{slug}"


def source_record(slug: str, name: SourceRecordName) -> str:
    """Return the path of one record of a source."""

    return f"{source_directory(slug)}/{name}"


def source_provider_stores(slug: str) -> str:
    """Return ``sources/<slug>/provider``, which holds one store for each provider format."""

    return f"{source_directory(slug)}/{PROVIDER_STORES}"


def provider_store_directory(slug: str, format_id: str) -> str:
    """Return ``sources/<slug>/provider/<format_id>``, the store of one provider format.

    A build writes only the store of its own format (:func:`source_pulls_directory`). It
    names another format's to read it once, when its own store is born
    (``builtin_plugins/github/provider_seed.py``).
    """

    if not is_entry_name(format_id):
        raise ValueError("a provider format id is not an entry name")
    return f"{source_provider_stores(slug)}/{format_id}"


def provider_store_catalog(slug: str, format_id: str) -> str:
    """Return the catalog in :func:`provider_store_directory`."""

    return f"{provider_store_directory(slug, format_id)}/{_CATALOG}"


def provider_store_blobs(slug: str, format_id: str) -> str:
    """Return ``blobs`` in :func:`provider_store_directory`."""

    return f"{provider_store_directory(slug, format_id)}/blobs"


def provider_store_birth(slug: str, format_id: str) -> str:
    """Return ``format.json`` in :func:`provider_store_directory`, the record of its birth."""

    return f"{provider_store_directory(slug, format_id)}/{_BIRTH_RECORD}"


def source_pulls_directory(slug: str) -> str:
    """Return ``sources/<slug>/provider/<format-id>``, this build's provider store.

    A provider keeps its WAL catalog and its blobs there. The format id
    (:func:`~metabrowser.cache.providers.provider_store_format`) names every shape the
    build persists, so a build with other shapes has another directory, and no build
    refuses, upgrades, writes, or replaces what a different one wrote. Every caller that
    asks for the provider's directory gets this one, whichever build it runs in.
    """

    return provider_store_directory(slug, provider_store_format())


def source_pulls_catalog(slug: str) -> str:
    """Return the catalog of this build's provider store, ``catalog.sqlite3`` in it."""

    return f"{source_pulls_directory(slug)}/{_CATALOG}"


def source_pulls_blobs(slug: str) -> str:
    """Return ``blobs`` in this build's provider store, the content-addressed Tier 2 root."""

    return f"{source_pulls_directory(slug)}/blobs"


def source_pulls_birth(slug: str) -> str:
    """Return ``format.json`` in this build's provider store, the record of its birth."""

    return provider_store_birth(slug, provider_store_format())


def legacy_pulls_directory(slug: str) -> str:
    """Return ``sources/<slug>/pulls``, the store of the versions before provider stores.

    Nothing in this build writes there (:data:`_LEGACY_PULLS`). The name is for what
    reads it and for the tests that prove it is left byte for byte.
    """

    return f"{source_directory(slug)}/{_LEGACY_PULLS}"


def legacy_pulls_catalog(slug: str) -> str:
    """Return ``sources/<slug>/pulls/catalog.sqlite3``, the catalog of that legacy store."""

    return f"{legacy_pulls_directory(slug)}/{_CATALOG}"


def legacy_pulls_blobs(slug: str) -> str:
    """Return ``sources/<slug>/pulls/blobs``, the payloads of that legacy store."""

    return f"{legacy_pulls_directory(slug)}/blobs"


def store_directory(store_key: str) -> str:
    """Return ``repos/<store-key>``."""

    if not is_store_key(store_key):
        raise ValueError("invalid store key")
    return f"{REPOSITORY_STORES}/{store_key}"


def store_record(store_key: str, name: StoreRecordName) -> str:
    """Return the path of one record of a repository store."""

    return f"{store_directory(store_key)}/{name}"


def store_git_directory(store_key: str) -> str:
    """Return ``repos/<store-key>/repository.git``, the bare repository of a store."""

    return f"{store_directory(store_key)}/{REPOSITORY_GIT}"


def staging_entry(entry: str) -> str:
    """Return ``staging/<entry>``."""

    if not is_entry_name(entry):
        raise ValueError("invalid staging entry name")
    return f"{STAGING}/{entry}"


__all__ = [
    "CACHE_ROOT",
    "CONFIG_MAX_BYTES",
    "CONFIG_RECORD",
    "FONTS",
    "LAYOUT_RECORD",
    "MAX_PULL_REQUEST_NUMBER",
    "PROVIDER_STORES",
    "PULL_LIST_NAMES",
    "PullListName",
    "REPOSITORY_GIT",
    "REPOSITORY_STORES",
    "SOURCES",
    "STAGING",
    "STAGING_LOCKS",
    "legacy_pulls_blobs",
    "legacy_pulls_catalog",
    "legacy_pulls_directory",
    "provider_store_birth",
    "provider_store_blobs",
    "provider_store_catalog",
    "provider_store_directory",
    "source_directory",
    "source_provider_stores",
    "source_pulls_birth",
    "source_pulls_blobs",
    "source_pulls_catalog",
    "source_pulls_directory",
    "source_record",
    "staging_entry",
    "store_directory",
    "store_git_directory",
    "store_record",
]
