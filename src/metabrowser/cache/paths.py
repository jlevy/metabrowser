"""Logical paths of the ``f04`` layout, relative to the application home.

Every cache module and the read routes spell layout locations through these names, so a
physical spelling changes in one place. Callers pass only validated slugs, store keys,
and entry names; the helpers refuse anything else rather than build a path from it.
"""

from __future__ import annotations

from typing import Final, Literal

from metabrowser.cache.identity import is_slug, is_store_key
from metabrowser.cache.locks import is_entry_name
from metabrowser.config_file import CONFIG_MAX_BYTES, CONFIG_RECORD

CACHE_ROOT: Final = "."
LAYOUT_RECORD: Final = "layout.yml"
STAGING: Final = "staging"
SOURCES: Final = "sources"
# The directory of the repository stores, one per Git database. Its name is `repos`, and
# the code still says "repository store" for an entry of it. An `f02` home named it
# `repository-stores` (``store_rename.LEGACY_REPOSITORY_STORES``).
REPOSITORY_STORES: Final = "repos"
# The bare repository inside a store, and inside a staging entry that becomes one.
REPOSITORY_GIT: Final = "repository.git"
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


def source_pulls_directory(slug: str) -> str:
    """Return ``sources/<slug>/pulls``, where a provider keeps its WAL catalog and blobs."""

    return f"{source_directory(slug)}/pulls"


def source_pulls_catalog(slug: str) -> str:
    """Return ``sources/<slug>/pulls/catalog.sqlite3``."""

    return f"{source_pulls_directory(slug)}/catalog.sqlite3"


def source_pulls_blobs(slug: str) -> str:
    """Return ``sources/<slug>/pulls/blobs``, the content-addressed Tier 2 blob root."""

    return f"{source_pulls_directory(slug)}/blobs"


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
    "LAYOUT_RECORD",
    "MAX_PULL_REQUEST_NUMBER",
    "PULL_LIST_NAMES",
    "PullListName",
    "REPOSITORY_GIT",
    "REPOSITORY_STORES",
    "SOURCES",
    "STAGING",
    "STAGING_LOCKS",
    "source_directory",
    "source_pulls_blobs",
    "source_pulls_catalog",
    "source_pulls_directory",
    "source_record",
    "staging_entry",
    "store_directory",
    "store_git_directory",
    "store_record",
]
