"""Logical projections of the ``f03`` cache for the read-only ``/api/cache/`` routes.

Each projection resolves the application home per request and never creates it: a
missing home is the ``absent`` state, not an error. A reader opens the existing use
lease without writing it and asks for ``shared="refuse"`` so an entry other users can
reach is reported rather than tightened. A concurrent publisher or staging sweep may
still show an entry mid-move,
and an entry that disappears between listing and reading is left out rather than
reported damaged. Records are read only through :func:`~metabrowser.cache.atomic.read_record`,
:func:`~metabrowser.cache.layout.read_layout`, and :func:`~metabrowser.cache.layout.read_config`,
and directories only through :func:`~metabrowser.cache.listing.list_private_directory`,
so everything reported was verified owner-only on the way in.

Entries are read under the layout this release writes, and every other state is refused
exactly as :func:`~metabrowser.cache.layout.migrate_layout` would refuse it: a newer
format, an unknown one, an older one awaiting migration, or entries with no layout at
all. A home-wide refusal is a typed, path-free :class:`~metabrowser.cache.wire.CacheError`;
a damaged entry is reported beside the readable ones with the reason in ``problems``.

Enumeration is bounded. Names in one directory are cheap next to records, so a listing
reads up to :data:`MAX_DIRECTORY_ENTRIES` names and refuses past that; record reads are
bounded by the page size and, for store references, by :data:`MAX_REFERENCE_SCAN`.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from pydantic import BaseModel

from metabrowser import home as home_module
from metabrowser.cache.atomic import RecordError, read_record
from metabrowser.cache.identity import (
    NAME_SEPARATOR,
    is_slug,
    is_store_key,
    name_suffixes,
    slug_candidates,
    source_identity,
    store_key_candidates,
    store_key_matches_identity,
)
from metabrowser.cache.layout import (
    FORMAT_HISTORY,
    FutureLayoutFormatError,
    LayoutError,
    read_config,
    read_layout,
    retain_cache_for_read,
)
from metabrowser.cache.lender import lender_present, read_alternates
from metabrowser.cache.listing import (
    ListingLimitError,
    list_private_directory,
    verify_private_directory,
)
from metabrowser.cache.locks import is_entry_name
from metabrowser.cache.paths import (
    CACHE_ROOT,
    CONFIG_RECORD,
    LAYOUT_RECORD,
    REPOSITORY_STORES,
    SOURCES,
    STAGING,
    source_directory,
    source_record,
    store_directory,
    store_git_directory,
    store_record,
)
from metabrowser.cache.providers import url_reducers
from metabrowser.cache.records import (
    REPOSITORY_SOURCE_CONTRACT_ID,
    REPOSITORY_SOURCE_STATE_CONTRACT_ID,
    REPOSITORY_STORE_ALIAS_CONTRACT_ID,
    REPOSITORY_STORE_CONTRACT_ID,
    REPOSITORY_STORE_STATE_CONTRACT_ID,
    ApplicationConfig,
    CacheLayout,
    RepositorySource,
    RepositorySourceState,
    RepositoryStore,
    RepositoryStoreAlias,
    RepositoryStoreState,
)
from metabrowser.cache.urls import GitSource, classify_root_argument
from metabrowser.cache.wire import (
    CacheError,
    CacheLayoutResponse,
    CacheSourceResponse,
    CacheSourcesResponse,
    CacheStoresResponse,
    ConfigRecord,
    LayoutState,
    LenderHealth,
    Reclamation,
    RecordName,
    RecordProblem,
    ReferenceState,
    SourceAlias,
    SourceDetail,
    SourceIdentity,
    SourcePublication,
    SourceRow,
    StoreIdentity,
    StoreMode,
    StorePublication,
    StoreRecords,
    StoreReference,
    StoreRow,
    StoreState,
)
from metabrowser.home import PrivateStorageError, SharedEntryPolicy, StorageDirectoryError

log = logging.getLogger(__name__)

# Bounds, measured against homes of real f01 records on macOS APFS with load averages of
# 15-38 from unrelated work, so an idle machine is faster; the ratios are what the bounds
# rest on:
#
# - One verified record read: 1.3-1.7 ms median and 1.7-4.8 ms mean over 500 records.
#   Portable YAML parsing is most of it; path verification is about 0.5 ms.
# - A verified listing: 0.6-1.1 ms for 500 names and 6-11 ms for 10,000.
# - The layout of an empty cache: 3-7 ms.
#
# Against a home of 120 sources and 120 stores, five rounds each, at load average 7-18:
#
# - /api/cache/sources, default page: 102 ms median (98-127 ms). With limit=100: 472 ms
#   median (419-729 ms).
# - /api/cache/stores, default page: 292 ms median (263-313 ms); most of it is the alias
#   scan, which a store's references need whatever the page size is. With limit=100:
#   587 ms median (538-669 ms), where the review measured 3.16 s median (1.48-3.80 s) for
#   the same request on a loaded machine before the default and the budget changed.
#
# At 500 sources both stores requests hit the budget, spend exactly MAX_RECORDS_PER_REQUEST
# reads, and take 825 ms and 834 ms at the median; without it they would have spent 550
# and 700. Page rows reached 5.0 s and 7.3 s in an earlier run that overlapped another
# build on this machine, so the absolute numbers move several fold with load and only the
# ratios are dependable. Record reads dominate listings by three orders of magnitude,
# which is why a page bounds reads and a listing bounds only names.
#
# The cost is not private to these routes. Each projection runs on the process-wide
# default executor through asyncio.to_thread, which also carries tree walking, KPress
# rendering, raw file sizing, and log tailing, so a few concurrent slow cache pages would
# take threads away from browsing itself. That is the reason for a low default page and
# for one budget over the whole request rather than a generous bound per phase.
DEFAULT_PAGE_LIMIT: Final = 25
MAX_PAGE_LIMIT: Final = 100
# Maximum repeatable ``url`` filters accepted by ``GET /api/cache/sources?url=...``.
# Each lookup reads at most ``_SOURCE_ROW_RECORDS`` (3) records, so 64 URLs spend at most
# 192 reads—comfortably under ``MAX_RECORDS_PER_REQUEST`` (400)—while answering an entire
# desktop session restore in a single O(1)-per-URL batch without scanning ``sources/``.
# Pinned to ``RepositoryCache.maxURLFilters`` by ``tests/test_macos_app_pins.py``.
MAX_URL_FILTERS: Final = 64
# Every verified record read in one request, whether it builds a row or resolves a store
# reference, draws from this. An explicit limit=100 spends at most 300 of it on source
# rows or 200 on store rows; what is left bounds the alias scan, and a scan cut short
# reports its stores' references as unknown instead of guessing they have none.
MAX_RECORDS_PER_REQUEST: Final = 400
_SOURCE_ROW_RECORDS: Final = 3
_STORE_ROW_RECORDS: Final = 2
# Past this a listing is refused rather than truncated, because a partial listing cannot
# produce a correctly ordered page.
MAX_DIRECTORY_ENTRIES: Final = 10_000

type CacheAnswer[T] = tuple[int, T | CacheError]

# Answering a request is no reason to change the user's entries, so every read here
# refuses an entry other users can reach instead of tightening it. The refusal becomes a
# per-row `not_private` problem for a record and a typed 409 for a directory.
_READ_ONLY: Final[SharedEntryPolicy] = "refuse"

# The locations a refusal may name: fixed f03 spellings, none of which carries a slug, a
# store key, or a staging entry name.
_FIXED_LAYOUT_PATHS: Final[frozenset[str]] = frozenset(
    {
        CACHE_ROOT,
        LAYOUT_RECORD,
        CONFIG_RECORD,
        SOURCES,
        REPOSITORY_STORES,
        STAGING,
    }
)

_MISSING_MESSAGE: Final = "The record is missing."
_UNREADABLE_MESSAGE: Final = "The record could not be read."
_DURABLE_DIRECTORIES: Final = (SOURCES, REPOSITORY_STORES)


@dataclass(slots=True)
class _Budget:
    """What is left of one request's record reads."""

    remaining: int

    def reserve(self, records: int) -> bool:
        """Take *records* from the budget, or report that they do not fit."""

        if self.remaining < records:
            return False
        self.remaining -= records
        return True


class _Refusal(Exception):
    """A home-wide answer other than 200, with its typed body."""

    def __init__(self, status: int, body: CacheError) -> None:
        super().__init__(body["error"])
        self.status: int = status
        self.body: CacheError = body


# ── Public projections ─────────────────────────────────────────────


def page_limit(raw: str | None, *, default: int = DEFAULT_PAGE_LIMIT) -> int:
    """Parse and clamp a ``limit`` query parameter, as the Git routes do."""

    try:
        limit = int(raw) if raw else default
    except ValueError:
        return default
    return max(1, min(limit, MAX_PAGE_LIMIT))


def layout_response() -> CacheAnswer[CacheLayoutResponse]:
    """``/api/cache/layout``: format state, config, and reclamation outcomes."""

    return _answer(_layout)


def sources_response(
    *, limit: int, after: str | None, urls: Sequence[str] | None = None
) -> CacheAnswer[CacheSourcesResponse]:
    """``/api/cache/sources``: one page of sources in slug order, or direct ``url`` lookups."""

    if urls is not None:
        return _answer(lambda: _sources_by_urls(limit, after, urls))
    return _answer(lambda: _sources(limit, after))


def source_response(slug: str) -> CacheAnswer[CacheSourceResponse]:
    """``/api/cache/source/{slug}``: one source with its recency and its store's records."""

    return _answer(lambda: _source(slug))


def stores_response(*, limit: int, after: str | None) -> CacheAnswer[CacheStoresResponse]:
    """``/api/cache/stores``: one page of stores in key order, with references."""

    return _answer(lambda: _stores(limit, after))


def _answer[T](build: Callable[[], T]) -> CacheAnswer[T]:
    try:
        return 200, build()
    except _Refusal as refusal:
        return refusal.status, refusal.body
    except PrivateStorageError as error:
        return 409, {
            "error": str(error),
            "code": "home_not_private",
            "location": error.location.value,
            "violation": error.violation.value,
        }
    except ListingLimitError as error:
        return 503, {
            "error": (
                f"A cache directory holds more than {error.max_entries} entries, more than "
                "one request lists."
            ),
            "code": "cache_enumeration_limit",
        }
    except OSError:
        # home.py strips file names from these, so the log names no private repository.
        log.warning("Could not read the repository cache", exc_info=True)
        return 500, {
            "error": "The repository cache could not be read.",
            "code": "cache_read_failed",
        }


# ── Home, layout, and config ───────────────────────────────────────


def _resolve_home() -> Path | None:
    """Resolve and verify the home for this request; ``None`` when it does not exist."""

    try:
        home = home_module.application_cache()
    except StorageDirectoryError as error:
        raise _Refusal(409, {"error": str(error), "code": "invalid_home_setting"}) from error
    try:
        home_module.validate_private_home(home)
    except FileNotFoundError:
        return None
    return home


def _future(error: FutureLayoutFormatError) -> _Refusal:
    return _Refusal(
        409,
        {
            "error": str(error),
            "code": "future_format",
            "found": error.found,
            "supported": error.supported,
        },
    )


def _read_layout(home: Path) -> CacheLayout | None:
    try:
        layout = read_layout(home, shared=_READ_ONLY)
        if layout is None or layout.format in FORMAT_HISTORY:
            retain_cache_for_read(home, layout=layout)
    except FutureLayoutFormatError as error:
        raise _future(error) from error
    except LayoutError as error:
        raise _Refusal(409, {"error": str(error), "code": "layout_unreadable"}) from error
    except PrivateStorageError as error:
        raise _not_private(error, home) from error
    if layout is not None and layout.format not in FORMAT_HISTORY:
        raise _Refusal(
            409,
            {
                "error": (
                    f"layout.yml names format {layout.format}, which no Metabrowser release wrote."
                ),
                "code": "layout_unreadable",
            },
        )
    return layout


def _read_config() -> ApplicationConfig | None:
    try:
        home = home_module.configuration_directory()
    except StorageDirectoryError as error:
        raise _Refusal(409, {"error": str(error), "code": "invalid_home_setting"}) from error
    try:
        return read_config(home, shared=_READ_ONLY)
    except FutureLayoutFormatError as error:
        raise _future(error) from error
    except LayoutError as error:
        raise _Refusal(409, {"error": str(error), "code": "config_unreadable"}) from error
    except PrivateStorageError as error:
        raise _not_private(error, home) from error


def _not_private(error: PrivateStorageError, home: Path) -> _Refusal:
    """Refuse a read of the home, naming the fixed layout location that failed.

    A fixed ``f03`` location is not a secret — ``layout_unreadable`` already names
    ``layout.yml`` — and without it a refusal leaves the user to guess which
    directory to fix. Anything else, a slug, a store key, or a path outside the home, is
    left out.
    """

    body: CacheError = {
        "error": str(error),
        "code": "home_not_private",
        "location": error.location.value,
        "violation": error.violation.value,
    }
    try:
        logical = error.path.relative_to(home).as_posix()
    except ValueError:
        logical = ""
    if logical in _FIXED_LAYOUT_PATHS:
        body["path"] = logical
    return _Refusal(409, body)


def _names(home: Path, relative_path: str) -> tuple[str, ...]:
    try:
        return list_private_directory(home, relative_path, max_entries=MAX_DIRECTORY_ENTRIES)
    except FileNotFoundError:
        return ()
    except PrivateStorageError as error:
        raise _not_private(error, home) from error


def _has_entries(home: Path, relative_path: str) -> bool:
    try:
        return bool(list_private_directory(home, relative_path, max_entries=0))
    except FileNotFoundError:
        return False
    except ListingLimitError:
        return True
    except PrivateStorageError as error:
        raise _not_private(error, home) from error


def _refuse_entries_without_layout(home: Path) -> None:
    if any(_has_entries(home, directory) for directory in _DURABLE_DIRECTORIES):
        raise _Refusal(
            409,
            {
                "error": (
                    "The cache has entries but no layout.yml, so their format is "
                    "unknown. Move the cache directory aside, or set METABROWSER_CACHE_DIR to a "
                    "different directory."
                ),
                "code": "layout_missing",
            },
        )


def _entries_layout(home: Path) -> CacheLayout | None:
    """The layout entries are read under; ``None`` when the home has neither."""

    layout = _read_layout(home)
    if layout is None:
        _refuse_entries_without_layout(home)
        return None
    if layout.format != FORMAT_HISTORY[-1]:
        raise _Refusal(
            409,
            {
                "error": (
                    f"This application home uses format {layout.format}, which this release "
                    f"migrates to {FORMAT_HISTORY[-1]} before it reads cache entries. Opening "
                    "any repository with metab migrates the cache."
                ),
                "code": "migration_pending",
            },
        )
    return layout


def _layout() -> CacheLayoutResponse:
    supported = FORMAT_HISTORY[-1]
    home = _resolve_home()
    config = _read_config()
    if home is None:
        return {
            "home": "absent",
            "supported_format": supported,
            "state": "absent",
            "layout": None,
            "config": None if config is None else _config(config),
            "reclamation": None,
        }
    layout = _read_layout(home)
    state: LayoutState
    if layout is None:
        _refuse_entries_without_layout(home)
        state = "uninitialized"
    elif layout.format != supported:
        state = "migration_pending"
    else:
        state = "current"
    return {
        "home": "present",
        "supported_format": supported,
        "state": state,
        "layout": None
        if layout is None
        else {"format": layout.format, "created_by": layout.created_by},
        "config": None if config is None else _config(config),
        "reclamation": _reclamation(home),
    }


def _config(config: ApplicationConfig) -> ConfigRecord:
    return {
        "format": config.format,
        "written_by": config.written_by,
        "upgrades": [{"version": upgrade.version, "at": upgrade.at} for upgrade in config.upgrades],
    }


# ── Reclamation ────────────────────────────────────────────────────


def _reclamation(home: Path) -> Reclamation:
    return {"staging_entries": sum(is_entry_name(name) for name in _names(home, STAGING))}


# ── Records ────────────────────────────────────────────────────────


def _exists(home: Path, relative_path: str) -> bool:
    """Whether an entry is still there; only decides whether to report it at all."""

    return os.path.lexists(home / relative_path)


type CatalogRecordReader = Callable[[Path, str, str], BaseModel]


def _read_catalog_record(home: Path, relative_path: str, contract_id: str) -> BaseModel:
    return read_record(home, relative_path, contract_id, shared=_READ_ONLY)


def read_catalog_record[M: BaseModel](
    home: Path,
    relative_path: str,
    contract_id: str,
    model: type[M],
    record: RecordName,
    problems: list[RecordProblem],
    *,
    required: bool,
    reader: CatalogRecordReader = _read_catalog_record,
) -> M | None:
    """Read one record, noting why it cannot be reported instead of failing the page."""

    try:
        value = reader(home, relative_path, contract_id)
    except FileNotFoundError:
        if required:
            problems.append({"record": record, "code": "missing", "message": _MISSING_MESSAGE})
        return None
    except RecordError as error:
        problems.append({"record": record, "code": "invalid", "message": str(error)})
        return None
    except PrivateStorageError as error:
        problems.append({"record": record, "code": "not_private", "message": str(error)})
        return None
    except OSError:
        log.warning("Could not read a cache record", exc_info=True)
        problems.append({"record": record, "code": "unreadable", "message": _UNREADABLE_MESSAGE})
        return None
    if not isinstance(value, model):
        problems.append(
            {
                "record": record,
                "code": "invalid",
                "message": f"The record is not a {model.__name__}.",
            }
        )
        return None
    return value


def read_catalog_alias(
    home: Path,
    relative_path: str,
    problems: list[RecordProblem],
    *,
    reader: CatalogRecordReader = _read_catalog_record,
) -> RepositoryStoreAlias | None:
    """Read an optional alias and distinguish absence from unreadable evidence."""

    return read_catalog_record(
        home,
        relative_path,
        REPOSITORY_STORE_ALIAS_CONTRACT_ID,
        RepositoryStoreAlias,
        "store-alias.yml",
        problems,
        required=False,
        reader=reader,
    )


# ── Sources ────────────────────────────────────────────────────────


def _source_identity(source: RepositorySource) -> SourceIdentity:
    return {
        "id": source.id,
        "display_url": source.display_url,
        "clone_url": source.clone_url,
        "transport": source.transport,
        "created_at": source.created_at,
    }


def _source_alias(alias: RepositoryStoreAlias) -> SourceAlias:
    return {
        "store_id": alias.store_id,
        "generation": alias.generation,
        "updated_at": alias.updated_at,
    }


def _source_row(
    home: Path,
    slug: str,
    stores: _StoreNames | None = None,
    *,
    has_store: Callable[[str], bool] | None = None,
    expected_source_id: str | None = None,
) -> tuple[SourceRow, RepositoryStoreAlias | None] | None:
    """One source's three records, with ``publication`` decided after all of them.

    Both routes build their row here, so one entry cannot be ``published`` on the list
    and ``damaged`` on its own route, or carry problems its publication ignores. When
    *expected_source_id* is set (direct ``?url=`` lookup), a readable ``source.yml``
    whose identity differs belongs to a prefix-colliding source and returns ``None``.
    """

    problems: list[RecordProblem] = []
    source = read_catalog_record(
        home,
        source_record(slug, "source.yml"),
        REPOSITORY_SOURCE_CONTRACT_ID,
        RepositorySource,
        "source.yml",
        problems,
        required=True,
    )
    if source is None and not _exists(home, source_directory(slug)):
        return None
    if expected_source_id is not None and source is not None and source.id != expected_source_id:
        return None
    alias = read_catalog_alias(home, source_record(slug, "store-alias.yml"), problems)
    state = read_catalog_record(
        home,
        source_record(slug, "state.yml"),
        REPOSITORY_SOURCE_STATE_CONTRACT_ID,
        RepositorySourceState,
        "state.yml",
        problems,
        required=False,
    )
    if source is not None and source.slug != slug:
        problems.append(
            {
                "record": "source.yml",
                "code": "mismatch",
                "message": "source.yml records a different slug than the entry it is in.",
            }
        )
    if source is not None and alias is not None and alias.source_id != source.id:
        problems.append(
            {
                "record": "store-alias.yml",
                "code": "mismatch",
                "message": "store-alias.yml names a different source than source.yml.",
            }
        )
    store_present = (
        has_store(alias.store_id)
        if alias is not None and has_store is not None
        else bool(stores.named_for(alias.store_id))
        if alias is not None and stores is not None
        else False
    )
    publication: SourcePublication
    if any(problem["code"] == "not_private" for problem in problems):
        publication = "not_private"
    elif problems:
        publication = "damaged"
    elif alias is None:
        publication = "unattached"
    elif not store_present:
        publication = "dangling"
    else:
        publication = "published"
    row: SourceRow = {
        "slug": slug,
        "publication": publication,
        "identity": None if source is None else _source_identity(source),
        "alias": None if alias is None else _source_alias(alias),
        "state": None if state is None else {"last_opened_at": state.last_opened_at},
        "problems": problems,
    }
    return row, alias


@dataclass(frozen=True, slots=True)
class _StoreNames:
    """The store keys a request lists, indexed by the suffix each one ends in.

    A key does not spell its store's identity, only a short encoding of the start of its
    digest, so which directory an alias names is answered from the suffixes: the keys that
    end in one of the suffixes of its ``store_id``. Names alone decide it, and the store's
    own record says whether the directory is its (:func:`_store_records`), so the answer
    costs no read.
    """

    by_suffix: Mapping[str, tuple[str, ...]]

    @classmethod
    def of(cls, names: Sequence[str]) -> _StoreNames:
        grouped: dict[str, list[str]] = {}
        for key in names:
            if is_store_key(key):
                grouped.setdefault(key.rpartition(NAME_SEPARATOR)[2], []).append(key)
        return cls({suffix: tuple(found) for suffix, found in grouped.items()})

    def named_for(self, store_id: str) -> tuple[str, ...]:
        """The listed keys that end in a suffix of *store_id*, shortest suffix first."""

        return tuple(
            key for suffix in name_suffixes(store_id) for key in self.by_suffix.get(suffix, ())
        )


def _store_names(home: Path) -> _StoreNames:
    return _StoreNames.of(_names(home, REPOSITORY_STORES))


def _invalid_parameter(message: str) -> _Refusal:
    return _Refusal(400, {"error": message, "code": "invalid_parameter"})


def _sources_by_urls(limit: int, after: str | None, urls: Sequence[str]) -> CacheSourcesResponse:
    """Direct O(1)-per-URL lookup on ``GET /api/cache/sources?url=...`` without scanning."""

    if after is not None:
        raise _invalid_parameter("after cannot be combined with url.")
    if len(urls) > MAX_URL_FILTERS:
        raise _invalid_parameter(
            f"At most {MAX_URL_FILTERS} url filters are permitted per request."
        )
    effective_limit = max(1, min(limit, MAX_PAGE_LIMIT))
    reducers = url_reducers()
    requested: list[tuple[GitSource, str]] = []
    seen_ids: set[str] = set()
    for raw_url in urls:
        classified = classify_root_argument(raw_url, reducers=reducers)
        if not isinstance(classified, GitSource):
            raise _invalid_parameter("Each url filter must be a valid Git repository URL.")
        try:
            src_id = source_identity(classified.transport, classified.normalized)
        except ValueError as error:
            raise _invalid_parameter(
                "Each url filter must be a valid Git repository URL."
            ) from error
        if src_id in seen_ids:
            continue
        seen_ids.add(src_id)
        requested.append((classified, src_id))

    home = _resolve_home()
    layout = None if home is None else _entries_layout(home)
    if home is None or layout is None:
        return {
            "home": "absent" if home is None else "present",
            "layout_format": None,
            "sources": [],
            "unrecognized_entries": 0,
            "limit": effective_limit,
            "next_after": None,
        }
    try:
        sources_present = verify_private_directory(home, SOURCES, shared=_READ_ONLY)
        stores_present = verify_private_directory(home, REPOSITORY_STORES, shared=_READ_ONLY)
    except PrivateStorageError as error:
        raise _not_private(error, home) from error
    if not sources_present:
        return {
            "home": "present",
            "layout_format": layout.format,
            "sources": [],
            "unrecognized_entries": 0,
            "limit": effective_limit,
            "next_after": None,
        }

    budget = _Budget(MAX_RECORDS_PER_REQUEST)
    rows: list[SourceRow] = []
    for source, src_id in requested:
        for candidate in slug_candidates(source.transport, source.normalized, src_id):
            if not _exists(home, source_directory(candidate)):
                continue
            if not budget.reserve(_SOURCE_ROW_RECORDS):
                break

            def _has_store(store_id: str, *, _src: GitSource = source) -> bool:
                return stores_present and any(
                    _exists(home, store_directory(key))
                    for key in store_key_candidates(_src.transport, _src.normalized, store_id)
                )

            read = _source_row(
                home,
                candidate,
                has_store=_has_store,
                expected_source_id=src_id,
            )
            if read is not None:
                rows.append(read[0])
                break
    rows.sort(key=lambda row: row["slug"])
    rows = rows[:effective_limit]
    return {
        "home": "present",
        "layout_format": layout.format,
        "sources": rows,
        "unrecognized_entries": 0,
        "limit": effective_limit,
        "next_after": None,
    }


def _sources(limit: int, after: str | None) -> CacheSourcesResponse:
    if after is not None and not is_slug(after):
        raise _invalid_parameter("after must be a source slug.")
    home = _resolve_home()
    layout = None if home is None else _entries_layout(home)
    if home is None or layout is None:
        return {
            "home": "absent" if home is None else "present",
            "layout_format": None,
            "sources": [],
            "unrecognized_entries": 0,
            "limit": limit,
            "next_after": None,
        }
    names = _names(home, SOURCES)
    slugs = [name for name in names if is_slug(name)]
    stores = _store_names(home)
    candidates = [slug for slug in slugs if after is None or slug > after]
    budget = _Budget(MAX_RECORDS_PER_REQUEST)
    rows: list[SourceRow] = []
    read_through: str | None = None
    for slug in candidates[:limit]:
        if not budget.reserve(_SOURCE_ROW_RECORDS):
            break
        read_through = slug
        read = _source_row(home, slug, stores)
        if read is not None:
            rows.append(read[0])
    delivered = 0 if read_through is None else candidates.index(read_through) + 1
    return {
        "home": "present",
        "layout_format": layout.format,
        "sources": rows,
        "unrecognized_entries": len(names) - len(slugs),
        "limit": limit,
        "next_after": read_through if len(candidates) > delivered else None,
    }


def _source(slug: str) -> CacheSourceResponse:
    if not is_slug(slug):
        raise _invalid_parameter("The source slug is malformed.")
    not_found = _Refusal(404, {"error": "No source has this slug.", "code": "source_not_found"})
    home = _resolve_home()
    layout = None if home is None else _entries_layout(home)
    if home is None or layout is None or slug not in _names(home, SOURCES):
        raise not_found
    stores = _store_names(home)
    read = _source_row(home, slug, stores)
    if read is None:
        raise not_found
    row, alias = read
    store = None
    if alias is not None and row["publication"] == "published":
        store = _aliased_store(home, alias.store_id, stores)
    detail: SourceDetail = {
        "slug": row["slug"],
        "publication": row["publication"],
        "identity": row["identity"],
        "alias": row["alias"],
        "state": row["state"],
        "problems": row["problems"],
        "store": store,
    }
    return {"home": "present", "layout_format": layout.format, "source": detail}


# ── Stores ─────────────────────────────────────────────────────────


def _store_identity(store: RepositoryStore) -> StoreIdentity:
    acquisition = store.acquisition
    return {
        "created_at": store.created_at,
        "acquisition": {
            "git_version": acquisition.git_version,
            "object_format": acquisition.object_format,
        },
    }


def _store_state(state: RepositoryStoreState) -> StoreState:
    operation = state.last_operation
    return {
        "default_remote_ref": state.default_remote_ref,
        "default_revision": state.default_revision,
        "last_fetch_at": state.last_fetch_at,
        "last_operation": {
            "kind": operation.kind,
            "outcome": operation.outcome,
            "at": operation.at,
        },
    }


def _borrowing_disagrees(home: Path, key: str, store: RepositoryStore) -> bool:
    """Whether the alternates file names anything but what ``store.yml`` says it borrows."""

    named = read_alternates(home / store_git_directory(key))
    return named != (store.lender.objects if store.lender is not None else None)


def _store_records(home: Path, key: str) -> StoreRecords | None:
    problems: list[RecordProblem] = []
    store = read_catalog_record(
        home,
        store_record(key, "store.yml"),
        REPOSITORY_STORE_CONTRACT_ID,
        RepositoryStore,
        "store.yml",
        problems,
        required=True,
    )
    if store is None and not _exists(home, store_directory(key)):
        return None
    state = read_catalog_record(
        home,
        store_record(key, "state.yml"),
        REPOSITORY_STORE_STATE_CONTRACT_ID,
        RepositoryStoreState,
        "state.yml",
        problems,
        required=True,
    )
    if store is not None and not store_key_matches_identity(key, store.id):
        problems.append(
            {
                "record": "store.yml",
                "code": "mismatch",
                "message": "store.yml records a different identity than the entry it is in.",
            }
        )
    if store is not None and _borrowing_disagrees(home, key, store):
        problems.append(
            {
                "record": "store.yml",
                "code": "mismatch",
                "message": "store.yml disagrees with the store's alternates file about what "
                "it borrows.",
            }
        )
    publication: StorePublication = "published"
    if any(problem["code"] == "not_private" for problem in problems):
        publication = "not_private"
    elif problems:
        publication = "damaged"
    mode: StoreMode | None = None
    lender: LenderHealth | None = None
    if store is not None:
        mode = "full" if store.lender is None else "overlay"
        if store.lender is not None:
            lender = "present" if lender_present(store.lender) else "lender_missing"
    return {
        "key": key,
        "id": None if store is None else store.id,
        "publication": publication,
        "mode": mode,
        "lender": lender,
        "identity": None if store is None else _store_identity(store),
        "state": None if state is None else _store_state(state),
        "problems": problems,
    }


def _aliased_store(home: Path, store_id: str, stores: _StoreNames) -> StoreRecords | None:
    """The records of the store *store_id* names, among the directories its key may be.

    A store whose own record names *store_id* is the one. A directory whose record cannot
    be read is shown when none does, since it may be the store, and its problems say why
    it cannot be said. A directory that records another identity is that store's.
    """

    unreadable: StoreRecords | None = None
    for key in stores.named_for(store_id):
        records = _store_records(home, key)
        if records is None:
            continue
        if records["id"] == store_id:
            return records
        if records["id"] is None and unreadable is None:
            unreadable = records
    return unreadable


def _references(home: Path, budget: _Budget) -> tuple[dict[str, list[StoreReference]], bool]:
    """Every readable alias by the store it names, and whether nothing else could refer.

    An unrecognized source entry and an unreadable alias may each name a store, so they
    make the answer incomplete. So does running out of the request's record budget, which
    is why the aliases read before that still count as references while the stores none
    of them names are reported unknown.
    """

    complete = True
    names = _names(home, SOURCES)
    slugs = [name for name in names if is_slug(name)]
    if len(slugs) != len(names):
        complete = False
    references: dict[str, list[StoreReference]] = {}
    for slug in slugs:
        if not budget.reserve(1):
            complete = False
            break
        problems: list[RecordProblem] = []
        alias = read_catalog_alias(home, source_record(slug, "store-alias.yml"), problems)
        if problems:
            complete = False
        if alias is None:
            continue
        references.setdefault(alias.store_id, []).append(
            {"slug": slug, "generation": alias.generation}
        )
    return references, complete


def _referenced_by(
    references: Mapping[str, list[StoreReference]], records: StoreRecords
) -> list[StoreReference]:
    """The aliases that name a store: by its recorded identity, or by its key's suffix.

    A store whose record cannot be read has no identity to match, so an alias is taken to
    name it when the key ends in a suffix of its store's digest, which can over-report a
    store that shares the suffix and never under-reports.
    """

    store_id = records["id"]
    if store_id is not None:
        return references.get(store_id, [])
    return [
        reference
        for named, found in references.items()
        if store_key_matches_identity(records["key"], named)
        for reference in found
    ]


def _stores(limit: int, after: str | None) -> CacheStoresResponse:
    if after is not None and not is_store_key(after):
        raise _invalid_parameter("after must be a repository store key.")
    home = _resolve_home()
    layout = None if home is None else _entries_layout(home)
    if home is None or layout is None:
        return {
            "home": "absent" if home is None else "present",
            "layout_format": None,
            "stores": [],
            "unrecognized_entries": 0,
            "limit": limit,
            "next_after": None,
        }
    names = _names(home, REPOSITORY_STORES)
    keys = [name for name in names if is_store_key(name)]
    candidates = [key for key in keys if after is None or key > after]
    # The page is what the caller asked for, so it draws from the budget before the
    # references do; what is left decides how much of the alias scan runs.
    budget = _Budget(MAX_RECORDS_PER_REQUEST)
    page: list[str] = []
    for key in candidates[:limit]:
        if not budget.reserve(_STORE_ROW_RECORDS):
            break
        page.append(key)
    references, complete = _references(home, budget)
    rows: list[StoreRow] = []
    for key in page:
        records = _store_records(home, key)
        if records is None:
            continue
        referenced_by = _referenced_by(references, records)
        reference_state: ReferenceState
        if referenced_by:
            reference_state = "referenced"
        elif complete:
            reference_state = "unreferenced"
        else:
            reference_state = "unknown"
        rows.append(
            {
                "key": records["key"],
                "id": records["id"],
                "publication": records["publication"],
                "mode": records["mode"],
                "lender": records["lender"],
                "identity": records["identity"],
                "state": records["state"],
                "problems": records["problems"],
                "referenced_by": referenced_by,
                "reference_state": reference_state,
            }
        )
    return {
        "home": "present",
        "layout_format": layout.format,
        "stores": rows,
        "unrecognized_entries": len(names) - len(keys),
        "limit": limit,
        "next_after": page[-1] if page and len(candidates) > len(page) else None,
    }


__all__ = [
    "DEFAULT_PAGE_LIMIT",
    "MAX_DIRECTORY_ENTRIES",
    "MAX_PAGE_LIMIT",
    "MAX_RECORDS_PER_REQUEST",
    "MAX_URL_FILTERS",
    "CacheAnswer",
    "layout_response",
    "page_limit",
    "source_response",
    "sources_response",
    "stores_response",
]
