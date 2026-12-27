"""Private, disposable PR metadata catalog with bounded indexed reads and WAL page writes.

The SQLite database belongs to the GitHub plugin, not a served repository, and opens
through :mod:`metabrowser.cache.local_sqlite` in local WAL mode. GET opens it read-only
with zero filesystem side effects across all four WAL on-disk states; the one write a
read makes is the birth of a store that has never held anything, below, and until that
store can be born a read answers from the earlier version's catalog where it stands
(:func:`_read`). A page's rows,
counts and resume cursor commit together under SQLite WAL ``BEGIN IMMEDIATE`` with
bounded retries and no source-alias lock contention; no network operation runs while
a transaction is open. Beside the rows, ``pull_status`` keeps each pull request's newest
operational status (:func:`write_pull_status`), ``pull_ops`` and ``repo_ops`` consolidate
tiny operational sidecar metadata, and ``blob_meta`` indexes Tier 2
:class:`~metabrowser.cache.provider_blobs.ProviderBlobStore` files — none of which moves
any catalog row, checkpoint, or generation.

This build's store is born from the one an earlier version kept
(:mod:`~metabrowser.builtin_plugins.github.provider_seed`). A private copy of that
version's catalog, at a version :data:`_UPGRADES` names and with exactly its schema, is
brought to this one (WAL ``CATALOG_SCHEMA = 9``) inside the copy (:func:`_stage_candidate`,
:func:`_prepare_candidate`, :func:`_upgrade`), so its
rows, statuses, operational tables, repository metadata, contributor tables, and
checkpoint come with it, scalar columns and ``pulls_fts`` are backfilled from
``pulls.body``, and the payloads of each kind that it observed most recently are copied
beside it (:func:`_carry_payloads`). The earlier version's store is only read. A catalog of an
earlier schema standing in this build's own store is brought to this one in place by the
first writer or the first ranked read (:func:`upgrade_catalog`); the schema is part of the
store's name, so no released build leaves one there. A catalog this release cannot use
is left as it is, unless SQLite cannot read it as a database.

The catalog is in this build's provider store, which the provider format names
(:func:`~metabrowser.cache.paths.source_pulls_directory`,
:mod:`~metabrowser.builtin_plugins.github.provider_format`). A build with other tables,
versions, or models has another file, so what a writer finds here was written by a build
of the same format, or is damage. Only damage is replaced: a file that is not SQLite, one
that is empty, and one SQLite finds damaged once its versions were read are
:class:`CatalogDamagedError`, and since the catalog is disposable a writer replaces it
with an empty one under the maintenance :class:`DirLock` (:func:`_replacing_damage`), as
a cached record another schema wrote is fetched again.

Everything else stays where it is until the reader clears the cache. A catalog that
declares a schema, checkpoint schema, or row projection past this release's says a newer
Metabrowser wrote it (:class:`NewerCatalogError`). One whose versions cannot all be read
safely says nothing (:class:`UnknownCatalogError`): an unsupported SQLite journal format;
anything named checkpoint, in any letter case, but this release's exact table; a
checkpoint that is not a JSON object of text, or that gives a version as anything but a
whole number; and damage or an error where the versions are kept. And a database SQLite
reads whose schema has objects of its own, or whose checkpoint is outside the model, is
:class:`CatalogUnusableError`, which a writer reports as :class:`UnknownCatalogError`.
Builds that share a store agree on what is well formed, so a well-formed catalog one of
them cannot use is a fault to show: replacing it would have two builds rebuild each
other's catalog page by page for as long as both run, and lose the rows each time.
Readers replace nothing and answer nothing. ``tests/test_github_pull_list.py`` pins the
shape each version names, so a change to the tables, the checkpoint, or a row fails there
until it raises one.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import logging
import os
import re
import sqlite3
import threading
import unicodedata
import uuid
from collections import OrderedDict
from collections.abc import Callable, Generator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import islice, zip_longest
from pathlib import Path
from typing import Any, Final, Literal, NotRequired, Self, TypedDict

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, model_validator

from metabrowser import sqlite_access
from metabrowser.builtin_plugins.github import provider_seed
from metabrowser.builtin_plugins.github.catalog_wait import CatalogBusyError, ends_at, left_s
from metabrowser.builtin_plugins.github.pull_list import (
    ListedRepository,
    PullListRow,
    parse_stamp,
    project_pull_list_row,
)
from metabrowser.builtin_plugins.github.pull_record import (
    ensure_pulls_directory,
)
from metabrowser.builtin_plugins.github.pull_status import (
    PullStatus,
    kept_observation,
    observation_key,
)
from metabrowser.builtin_plugins.github.refresh_metrics import GitHubAnswers, RefreshTiming
from metabrowser.cache.local_sqlite import (
    DEFAULT_CACHE_KIB,
    DIR_LOCK_TIMEOUT_S,
    LOCAL_SQLITE_POOL,
    CopyTargetError,
    CopyTooLargeError,
    DirLockTimeoutError,
    EmptyDatabaseError,
    NameTakenError,
    NotSqliteDatabaseError,
    OversizedUnrecoveredWalError,
    ReadRaceError,
    ReadTurnError,
    UnownedLogError,
    WriteTurnError,
    is_busy_error,
    run_retried_read,
)
from metabrowser.cache.paths import (
    MAX_PULL_REQUEST_NUMBER,
    PULL_LIST_NAMES,
    PullListName,
    source_pulls_blobs,
    source_pulls_catalog,
    source_pulls_directory,
)
from metabrowser.cache.provider_blobs import BLOB_META_SCHEMA, ProviderBlobStore, carry_blobs
from metabrowser.home import PrivateStorageError, private_directory_is_writable
from metabrowser.objects.common import derive_pull_request_state
from metabrowser.storage_lease import (
    CacheUseScope,
    cache_use_epoch,
    current_cache_use_scope,
    register_scope_close_callback,
)

log = logging.getLogger(__name__)

# The tables and indexes, as ``PRAGMA user_version``. 2 indexed the Pulls list by
# activity for all three filters; 3 added ``pull_status``, each pull request's newest
# operational status (:func:`write_pull_status`); 4 moved the catalog to local SQLite WAL
# mode via ``cache/local_sqlite.py`` so already-shipped builds (<= 0.17.0) read
# ``header[60:64]`` and refuse it as ``newer_cache`` without a layout bump; 5 added
# ``pull_ops``, ``repo_ops``, and ``blob_meta`` (plus ``blob_meta_sha``), strictly
# decoupled from ``checkpoint.revision``, to consolidate all eleven tiny operational
# sidecar JSON families and index Tier 2 :class:`ProviderBlobStore` files; 6 added
# indexed scalar columns on ``pulls`` (``title``, ``author``, ``head_repository``,
# ``head_ref``, ``draft``, ``merged_at``), ``pulls_head_repo_number`` and
# ``pulls_author_number`` indexes, and the external-content FTS5 virtual table
# ``pulls_fts`` maintained explicitly inside ``_commit``'s ``BEGIN IMMEDIATE``
# transaction (zero schema triggers, deterministic under ``SQLITE_DBCONFIG_DEFENSIVE`` +
# ``PRAGMA trusted_schema = OFF`` across every SQLite release); 7 added ``repo_metadata``,
# strictly decoupled from ``checkpoint.revision``, to persist the repository's standing
# metadata and recent release summaries scoped by ``reader``; 8 added
# ``commit_attributions`` (with ``commit_attributions_reader_login``) and
# ``contributor_profiles``, strictly decoupled from ``checkpoint.revision``, to persist
# per-reader GitHub commit-to-login unification and contributor user profiles; 9 added
# the GitHub Issues catalog (``issues`` with 7 secondary indexes, trigger-free external-
# content ``issues_fts`` + 4 shadow tables, and ``issue_ops``, all decoupled from PR
# ``checkpoint.revision``) plus symmetric filter/sort scalar columns and 4 secondary
# indexes on ``pulls`` (``created_at``, ``comments_count``, ``reactions_count``,
# ``milestone``, ``review_decision``, ``labels_text``, ``assignees_text``). Earlier
# catalogs (1, 3, 4, 5, 6, 7, and 8) are brought to 9 in place (:data:`_UPGRADES`).
CATALOG_SCHEMA = 9
# Version 2 separates each tab's activity cursor from the creation-order backfill.
CHECKPOINT_SCHEMA = 2
# 2 added each row's head commit; 3 added colored labels, bot/association flags,
# comments/reactions counts, assignees, milestone, and review decision.
CATALOG_PROJECTION = 3
# SQLite's primary result codes for a file that is not a database or is damaged.
_DAMAGED_CODES: Final = frozenset({sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB})
# And for a condition of the moment, which says nothing about what the file declares.
_TRANSIENT_CODES: Final = frozenset(
    {
        sqlite3.SQLITE_BUSY,
        sqlite3.SQLITE_LOCKED,
        sqlite3.SQLITE_NOMEM,
        sqlite3.SQLITE_IOERR,
        sqlite3.SQLITE_CANTOPEN,
        sqlite3.SQLITE_PERM,
        sqlite3.SQLITE_READONLY,
        sqlite3.SQLITE_FULL,
    }
)
# Rows one catalog page holds: the most a GitHub GraphQL connection returns, which the
# catalog query asks for. A page or a publication holding more is refused.
PAGE_SIZE = 100
# The most rows one ``GET pulls`` window answers, its ``limit``.
MAX_WINDOW = 1000
# The most pull requests one ``pull-cores-prepare`` batch names.
MAX_CATALOG_MEMBERS = 8
# The most completions one Quick Search query answers.
_SEARCH_RESULT_LIMIT = 12
# Maximum terms embedded directly in FTS5 MATCH / fallback LIKE SQL expressions so a
# crafted many-word query never grows SQL expression depth; Python always verifies every
# term on the matched scalar title.
_SEARCH_MAX_SQL_TERMS: Final = 16
_SEARCH_MAX_LIKE_SQL_TERMS: Final = 8
# Bounded window for text searches (newest PRs) and opcode budget.
# Measured 2026-12-15 on macOS (load average 6.6–8.4) over a synthetic 50,000-row
# post-VACUUM catalog via ``catalog_search`` (median of 9): FTS5 ``auth token`` (500
# matches) 0.434 ms (< 1,000 opcodes); FTS5 very common ``update`` (49,500 matches,
# native ``ORDER BY f.rowid DESC``) 1.840 ms (< 1,000 opcodes); warm RAM overlay hit
# 0.293 ms; bounded scalar ``pulls.title`` fallback mid-word ``oken`` (500 matches)
# 0.673 ms; full 50,000-row zero-hit fallback ``xyz_none`` 16.749 ms (~600k opcodes,
# ~900k for 3-term worst case; down from 62–69 ms with ``json_extract`` + Python UDF).
# 1.5M opcodes admits the full bounded multi-term fallback while capping runaway work.
_SEARCH_TITLE_ROWS = 50_000
_SEARCH_READ_OPCODES = 1_500_000

# The newest rows one read of the pull requests' head branches looks through, and the
# most SQLite steps it takes. Queries use ``pulls_head_repo_number`` directly (zero
# ``json_extract``, zero full table scan), and ``ref_pulls.py`` + the process-local warm
# RAM overlay keep the answer per ``(epoch, revision)``. Measured 2026-12-15 on macOS
# (median of 9): 500 own-repo hits (5k catalog, 10% own-repo) 1.353 ms; 25,000 own-repo
# hits (50k catalog, 50% own-repo) 53.683 ms SQLite miss (down from 102 ms ``json_extract``
# scan), 0.299 ms warm RAM overlay hit, and 0.346 ms held ``known`` revision.
_HEADS_SCAN_ROWS: Final = 50_000
_HEADS_READ_OPCODES: Final = 2_000_000

# Bounded process-local ``(epoch, revision)`` warm RAM overlay for repeated
# ``catalog_window``, ``catalog_heads``, and ``catalog_search`` GET reads. Entries are
# keyed by ``(home_dev, home_ino, slug, cache_use_epoch, state.epoch, state.revision,
# query_tag)`` and superseded revisions for the same source are evicted on insert.
# Measured 2026-12-15 at 50,000 rows (median of 9, including FD-free privacy verification
# and 1-row checkpoint check): ``catalog_window(all, 100)`` 0.337 ms hit vs 1.023 ms miss;
# ``catalog_heads`` (25k hits) 0.299 ms hit vs 53.683 ms miss; ``catalog_search`` 0.293 ms
# hit. Capped at 64 entries and 100,000 total cached rows (~10–15 MiB worst-case heap).
_WARM_OVERLAY_MAX_ENTRIES: Final = 64
_WARM_OVERLAY_MAX_ROWS: Final = 100_000

# One-shot post-backfill ``VACUUM`` configuration: descending-order GitHub backfills
# split B-tree leaves on the left (~50% fill, ~2x size). Once ``done["all"]`` is true
# and ``pulls`` holds at least this many rows, a single ``VACUUM`` + ``TRUNCATE``
# checkpoint runs under the per-source maintenance ``DirLock`` and records the vacuumed
# epoch in ``repo_ops`` under :data:`CATALOG_VACUUM_OP_KEY`. Measured 2026-12-15 on macOS
# after descending ``publish_page`` backfills: at 5,000 rows 4.77 MiB -> 2.95 MiB (-38.2%)
# in 55.1 ms; at 50,000 rows 66.98 MiB -> 39.27 MiB (-41.4%) in 255.0 ms.
CATALOG_VACUUM_OP_KEY: Final = "catalog_vacuum"
POST_BACKFILL_VACUUM_MIN_ROWS: Final = 5_000

# One exact disposable schema: no user triggers, views, or missing query indexes.
# Initialization and admission share the same SQL so neither can drift independently.
type _SchemaEntry = tuple[str, str, str, str | None]

_SCHEMA_V1: Final[tuple[_SchemaEntry, ...]] = (
    (
        "table",
        "checkpoint",
        "checkpoint",
        "CREATE TABLE checkpoint(id INTEGER PRIMARY KEY CHECK(id=1), value TEXT NOT NULL)",
    ),
    (
        "table",
        "pulls",
        "pulls",
        "CREATE TABLE pulls(number INTEGER PRIMARY KEY, state TEXT NOT NULL, updated_at TEXT NOT NULL, body TEXT NOT NULL)",
    ),
    (
        "index",
        "pulls_state_number",
        "pulls",
        "CREATE INDEX pulls_state_number ON pulls(state, number DESC)",
    ),
)
_ACTIVITY_INDEXES: Final[tuple[_SchemaEntry, ...]] = (
    (
        "index",
        "pulls_updated_number",
        "pulls",
        "CREATE INDEX pulls_updated_number ON pulls(updated_at DESC, number DESC)",
    ),
    (
        "index",
        "pulls_state_updated_number",
        "pulls",
        "CREATE INDEX pulls_state_updated_number ON pulls(state, updated_at DESC, number DESC)",
    ),
)
_STATUS_TABLE: Final[tuple[_SchemaEntry, ...]] = (
    (
        "table",
        "pull_status",
        "pull_status",
        "CREATE TABLE pull_status(number INTEGER PRIMARY KEY, head TEXT NOT NULL, observed_at TEXT NOT NULL, body TEXT NOT NULL)",
    ),
)
_SCHEMA_V4: Final[tuple[_SchemaEntry, ...]] = _SCHEMA_V1[:2] + _ACTIVITY_INDEXES + _STATUS_TABLE
_OPS_TABLES: Final[tuple[_SchemaEntry, ...]] = (
    (
        "table",
        "pull_ops",
        "pull_ops",
        "CREATE TABLE pull_ops("
        "kind TEXT NOT NULL, "
        "number INTEGER NOT NULL, "
        "version INTEGER NOT NULL DEFAULT 1, "
        "updated_at TEXT NOT NULL, "
        "body TEXT NOT NULL, "
        "PRIMARY KEY(kind, number))",
    ),
    ("index", "sqlite_autoindex_pull_ops_1", "pull_ops", None),
    (
        "table",
        "repo_ops",
        "repo_ops",
        "CREATE TABLE repo_ops("
        "key TEXT PRIMARY KEY, "
        "version INTEGER NOT NULL DEFAULT 1, "
        "updated_at TEXT NOT NULL, "
        "body TEXT NOT NULL)",
    ),
    ("index", "sqlite_autoindex_repo_ops_1", "repo_ops", None),
)
_PHASE2_SCHEMA: Final[tuple[_SchemaEntry, ...]] = _OPS_TABLES + BLOB_META_SCHEMA
_SCHEMA_V5: Final[tuple[_SchemaEntry, ...]] = _SCHEMA_V4 + _PHASE2_SCHEMA
_PULLS_TABLE_V6: Final[_SchemaEntry] = (
    "table",
    "pulls",
    "pulls",
    "CREATE TABLE pulls("
    "number INTEGER PRIMARY KEY, "
    "state TEXT NOT NULL, "
    "updated_at TEXT NOT NULL, "
    "body TEXT NOT NULL, "
    "title TEXT NOT NULL DEFAULT '', "
    "author TEXT NOT NULL DEFAULT '', "
    "head_repository TEXT NOT NULL DEFAULT '', "
    "head_ref TEXT NOT NULL DEFAULT '', "
    "draft INTEGER NOT NULL DEFAULT 0, "
    "merged_at TEXT)",
)
_PHASE3_INDEXES: Final[tuple[_SchemaEntry, ...]] = (
    (
        "index",
        "pulls_head_repo_number",
        "pulls",
        "CREATE INDEX pulls_head_repo_number ON pulls(head_repository COLLATE NOCASE, number DESC)",
    ),
    (
        "index",
        "pulls_author_number",
        "pulls",
        "CREATE INDEX pulls_author_number ON pulls(author COLLATE NOCASE, number DESC)",
    ),
)
_FTS_TABLE: Final[tuple[_SchemaEntry, ...]] = (
    (
        "table",
        "pulls_fts",
        "pulls_fts",
        "CREATE VIRTUAL TABLE pulls_fts USING fts5("
        "title, author, head_ref, "
        "content='pulls', content_rowid='number', tokenize='unicode61')",
    ),
)
_FTS_SHADOW_TABLES: Final[tuple[_SchemaEntry, ...]] = (
    (
        "table",
        "pulls_fts_data",
        "pulls_fts_data",
        "CREATE TABLE 'pulls_fts_data'(id INTEGER PRIMARY KEY, block BLOB)",
    ),
    (
        "table",
        "pulls_fts_idx",
        "pulls_fts_idx",
        "CREATE TABLE 'pulls_fts_idx'(segid, term, pgno, PRIMARY KEY(segid, term)) WITHOUT ROWID",
    ),
    (
        "table",
        "pulls_fts_docsize",
        "pulls_fts_docsize",
        "CREATE TABLE 'pulls_fts_docsize'(id INTEGER PRIMARY KEY, sz BLOB)",
    ),
    (
        "table",
        "pulls_fts_config",
        "pulls_fts_config",
        "CREATE TABLE 'pulls_fts_config'(k PRIMARY KEY, v) WITHOUT ROWID",
    ),
)
_SCHEMA_V6: Final[tuple[_SchemaEntry, ...]] = (
    _SCHEMA_V1[0],
    _PULLS_TABLE_V6,
    *_ACTIVITY_INDEXES,
    *_PHASE3_INDEXES,
    *_FTS_TABLE,
    *_FTS_SHADOW_TABLES,
    *_STATUS_TABLE,
    *_PHASE2_SCHEMA,
)
_REPO_METADATA_TABLE: Final[tuple[_SchemaEntry, ...]] = (
    (
        "table",
        "repo_metadata",
        "repo_metadata",
        "CREATE TABLE repo_metadata("
        "reader TEXT NOT NULL PRIMARY KEY, "
        "source TEXT NOT NULL, "
        "revision TEXT NOT NULL, "
        "payload_json TEXT NOT NULL, "
        "stamp_json TEXT NOT NULL, "
        "observed_at TEXT NOT NULL)",
    ),
    ("index", "sqlite_autoindex_repo_metadata_1", "repo_metadata", None),
)
_SCHEMA_V7: Final[tuple[_SchemaEntry, ...]] = _SCHEMA_V6 + _REPO_METADATA_TABLE
_CONTRIBUTORS_TABLES: Final[tuple[_SchemaEntry, ...]] = (
    (
        "table",
        "commit_attributions",
        "commit_attributions",
        "CREATE TABLE commit_attributions("
        "reader TEXT NOT NULL, "
        "oid TEXT NOT NULL, "
        "source TEXT NOT NULL, "
        "login TEXT, "
        "email_hash TEXT NOT NULL, "
        "status TEXT NOT NULL, "
        "resolved_at TEXT NOT NULL, "
        "PRIMARY KEY(reader, oid))",
    ),
    ("index", "sqlite_autoindex_commit_attributions_1", "commit_attributions", None),
    (
        "index",
        "commit_attributions_reader_login",
        "commit_attributions",
        "CREATE INDEX commit_attributions_reader_login "
        "ON commit_attributions(reader, login COLLATE NOCASE)",
    ),
    (
        "table",
        "contributor_profiles",
        "contributor_profiles",
        "CREATE TABLE contributor_profiles("
        "reader TEXT NOT NULL, "
        "login TEXT NOT NULL, "
        "source TEXT NOT NULL, "
        "revision TEXT NOT NULL, "
        "payload_json TEXT NOT NULL, "
        "fetched_at TEXT NOT NULL, "
        "observed_at TEXT NOT NULL, "
        "PRIMARY KEY(reader, login COLLATE NOCASE))",
    ),
    ("index", "sqlite_autoindex_contributor_profiles_1", "contributor_profiles", None),
)
_SCHEMA_V8: Final[tuple[_SchemaEntry, ...]] = _SCHEMA_V7 + _CONTRIBUTORS_TABLES
_PULLS_TABLE_V9: Final[_SchemaEntry] = (
    "table",
    "pulls",
    "pulls",
    "CREATE TABLE pulls("
    "number INTEGER PRIMARY KEY, "
    "state TEXT NOT NULL, "
    "updated_at TEXT NOT NULL, "
    "body TEXT NOT NULL, "
    "title TEXT NOT NULL DEFAULT '', "
    "author TEXT NOT NULL DEFAULT '', "
    "head_repository TEXT NOT NULL DEFAULT '', "
    "head_ref TEXT NOT NULL DEFAULT '', "
    "draft INTEGER NOT NULL DEFAULT 0, "
    "merged_at TEXT, "
    "created_at TEXT NOT NULL DEFAULT '', "
    "comments_count INTEGER NOT NULL DEFAULT 0, "
    "reactions_count INTEGER NOT NULL DEFAULT 0, "
    "milestone TEXT NOT NULL DEFAULT '', "
    "review_decision TEXT NOT NULL DEFAULT '', "
    "labels_text TEXT NOT NULL DEFAULT '', "
    "assignees_text TEXT NOT NULL DEFAULT '')",
)
_PULLS_V9_INDEXES: Final[tuple[_SchemaEntry, ...]] = (
    (
        "index",
        "pulls_created_number",
        "pulls",
        "CREATE INDEX pulls_created_number ON pulls(created_at DESC, number DESC)",
    ),
    (
        "index",
        "pulls_state_created_number",
        "pulls",
        "CREATE INDEX pulls_state_created_number ON pulls(state, created_at DESC, number DESC)",
    ),
    (
        "index",
        "pulls_comments_number",
        "pulls",
        "CREATE INDEX pulls_comments_number ON pulls(comments_count DESC, number DESC)",
    ),
    (
        "index",
        "pulls_reactions_number",
        "pulls",
        "CREATE INDEX pulls_reactions_number ON pulls(reactions_count DESC, number DESC)",
    ),
    (
        "index",
        "pulls_state_milestone",
        "pulls",
        "CREATE INDEX pulls_state_milestone ON pulls(state, milestone COLLATE NOCASE)",
    ),
    (
        "index",
        "pulls_state_review",
        "pulls",
        "CREATE INDEX pulls_state_review ON pulls(state, review_decision)",
    ),
)
_ISSUES_TABLES: Final[tuple[_SchemaEntry, ...]] = (
    (
        "table",
        "issues",
        "issues",
        "CREATE TABLE issues("
        "number INTEGER PRIMARY KEY, "
        "state TEXT NOT NULL, "
        "state_reason TEXT, "
        "updated_at TEXT NOT NULL, "
        "created_at TEXT NOT NULL, "
        "closed_at TEXT, "
        "comments_count INTEGER NOT NULL DEFAULT 0, "
        "reactions_count INTEGER NOT NULL DEFAULT 0, "
        "author TEXT NOT NULL DEFAULT '', "
        "milestone TEXT NOT NULL DEFAULT '', "
        "issue_type TEXT NOT NULL DEFAULT '', "
        "labels_text TEXT NOT NULL DEFAULT '', "
        "assignees_text TEXT NOT NULL DEFAULT '', "
        "locked INTEGER NOT NULL DEFAULT 0, "
        "pinned INTEGER NOT NULL DEFAULT 0, "
        "title TEXT NOT NULL DEFAULT '', "
        "body TEXT NOT NULL)",
    ),
    (
        "index",
        "issues_updated_number",
        "issues",
        "CREATE INDEX issues_updated_number ON issues(updated_at DESC, number DESC)",
    ),
    (
        "index",
        "issues_state_updated_number",
        "issues",
        "CREATE INDEX issues_state_updated_number ON issues(state, updated_at DESC, number DESC)",
    ),
    (
        "index",
        "issues_created_number",
        "issues",
        "CREATE INDEX issues_created_number ON issues(created_at DESC, number DESC)",
    ),
    (
        "index",
        "issues_state_created_number",
        "issues",
        "CREATE INDEX issues_state_created_number ON issues(state, created_at DESC, number DESC)",
    ),
    (
        "index",
        "issues_comments_number",
        "issues",
        "CREATE INDEX issues_comments_number ON issues(comments_count DESC, number DESC)",
    ),
    (
        "index",
        "issues_reactions_number",
        "issues",
        "CREATE INDEX issues_reactions_number ON issues(reactions_count DESC, number DESC)",
    ),
    (
        "index",
        "issues_author_number",
        "issues",
        "CREATE INDEX issues_author_number ON issues(author COLLATE NOCASE, number DESC)",
    ),
    (
        "index",
        "issues_state_milestone",
        "issues",
        "CREATE INDEX issues_state_milestone ON issues(state, milestone COLLATE NOCASE)",
    ),
    (
        "index",
        "issues_state_type",
        "issues",
        "CREATE INDEX issues_state_type ON issues(state, issue_type COLLATE NOCASE)",
    ),
    (
        "table",
        "issue_ops",
        "issue_ops",
        "CREATE TABLE issue_ops("
        "kind TEXT NOT NULL, "
        "number INTEGER NOT NULL, "
        "version INTEGER NOT NULL DEFAULT 1, "
        "updated_at TEXT NOT NULL, "
        "body TEXT NOT NULL, "
        "PRIMARY KEY(kind, number))",
    ),
    ("index", "sqlite_autoindex_issue_ops_1", "issue_ops", None),
)
_ISSUES_FTS_TABLE: Final[tuple[_SchemaEntry, ...]] = (
    (
        "table",
        "issues_fts",
        "issues_fts",
        "CREATE VIRTUAL TABLE issues_fts USING fts5("
        "title, author, labels_text, milestone, issue_type, "
        "content='issues', content_rowid='number', tokenize='unicode61')",
    ),
)
_ISSUES_FTS_SHADOW_TABLES: Final[tuple[_SchemaEntry, ...]] = (
    (
        "table",
        "issues_fts_data",
        "issues_fts_data",
        "CREATE TABLE 'issues_fts_data'(id INTEGER PRIMARY KEY, block BLOB)",
    ),
    (
        "table",
        "issues_fts_idx",
        "issues_fts_idx",
        "CREATE TABLE 'issues_fts_idx'(segid, term, pgno, PRIMARY KEY(segid, term)) WITHOUT ROWID",
    ),
    (
        "table",
        "issues_fts_docsize",
        "issues_fts_docsize",
        "CREATE TABLE 'issues_fts_docsize'(id INTEGER PRIMARY KEY, sz BLOB)",
    ),
    (
        "table",
        "issues_fts_config",
        "issues_fts_config",
        "CREATE TABLE 'issues_fts_config'(k PRIMARY KEY, v) WITHOUT ROWID",
    ),
)
_FTS_SHADOW_NAMES: Final[frozenset[str]] = frozenset(
    name for _, name, _, _ in (*_FTS_SHADOW_TABLES, *_ISSUES_FTS_SHADOW_TABLES)
)
_SCHEMA: Final[tuple[_SchemaEntry, ...]] = (
    _SCHEMA_V1[0],
    _PULLS_TABLE_V9,
    *_ACTIVITY_INDEXES,
    *_PHASE3_INDEXES,
    *_PULLS_V9_INDEXES,
    *_FTS_TABLE,
    *_FTS_SHADOW_TABLES,
    *_STATUS_TABLE,
    *_PHASE2_SCHEMA,
    *_REPO_METADATA_TABLE,
    *_CONTRIBUTORS_TABLES,
    *_ISSUES_TABLES,
    *_ISSUES_FTS_TABLE,
    *_ISSUES_FTS_SHADOW_TABLES,
)
_EXPECTED_SCHEMAS: Final[dict[int, frozenset[_SchemaEntry]]] = {
    1: frozenset(_SCHEMA_V1),
    3: frozenset(_SCHEMA_V4),
    4: frozenset(_SCHEMA_V4),
    5: frozenset(_SCHEMA_V5),
    6: frozenset(_SCHEMA_V6),
    7: frozenset(_SCHEMA_V7),
    8: frozenset(_SCHEMA_V8),
    CATALOG_SCHEMA: frozenset(_SCHEMA),
}
# SQLite's own internal query-planner statistics table created by ``PRAGMA optimize`` on
# clean pool shutdown. Matched by exact 4-tuple only, never a wildcard.
_SQLITE_INTERNAL_SCHEMA: Final[frozenset[_SchemaEntry]] = frozenset(
    {("table", "sqlite_stat1", "sqlite_stat1", "CREATE TABLE sqlite_stat1(tbl,idx,stat)")}
)
_SCHEMA_QUERY_LIMIT: Final = len(_SCHEMA) + len(_SQLITE_INTERNAL_SCHEMA) + 1

# Exact filenames of superseded legacy flat/sidecar JSON files directly under the
# catalog's directory, swept post-commit when an earlier catalog upgrades to v5.
# Never matches ``catalog.sqlite3*``, ``blobs/``, or ``.maintenance.lock``.
_LEGACY_PULLS_JSON_RE: Final = re.compile(
    r"^(?:"
    r"[1-9][0-9]{0,9}(?:\.(?:core|refresh|refresh-timing|checks|status\.refresh|"
    r"checks\.probe|snapshots|timeline|files|files\.refresh))?"
    r"|stack-[1-9][0-9]{0,9}\.snapshots"
    r"|stacks|labels|cores\.refresh|statuses\.scan|catalog\.refresh-timing"
    r"|list-(?:all|open|closed)\.refresh"
    r")\.json$"
)


class CatalogUnusableError(ValueError):
    """The catalog cannot be used, and its versions were read: none is past this release's.

    A writer leaves it as it is, and hears :class:`UnknownCatalogError`, unless it is a
    :class:`CatalogDamagedError`.
    """


class CatalogDamagedError(CatalogUnusableError):
    """SQLite cannot read the catalog as a database: it is none, is empty, or is damaged.

    It alone lets a writer replace the catalog. A database SQLite reads is another matter,
    whatever its shape: a store holds one provider format
    (:func:`~metabrowser.cache.paths.source_pulls_directory`), so builds that agree on
    the format agree on what is well formed, and replacing what one of them wrote would
    start the two rebuilding each other's catalog.
    """


class NewerCatalogError(ValueError):
    """A newer Metabrowser wrote the catalog; ``str()`` says what it declares."""


class UnknownCatalogError(ValueError):
    """The catalog's versions cannot all be read safely, so it is left as it is."""


def _damaged(exc: sqlite3.Error) -> bool:
    # Extended result codes keep the primary code in their low byte.
    return getattr(exc, "sqlite_errorcode", 0) & 0xFF in _DAMAGED_CODES


_DAMAGED_VERSIONS: Final = "the catalog is damaged where its versions are kept"


def failure_line(exc: BaseException) -> str:
    """*exc* and the chain of causes under it, on one line, for a server log.

    One line, because a log line is what a transcript drops: a traceback or a
    validation error's own lines would be printed into it.
    """

    links: list[str] = []
    current: BaseException | None = exc
    while current is not None and len(links) < 4:
        links.append(f"{type(current).__name__}: {' '.join(str(current).split())}")
        current = current.__cause__
    return " <- ".join(links)


def _refuse_newer(what: str, found: object, supported: int) -> None:
    if type(found) is int and found > supported:
        # A version is a small number; one past a billion is told as that, not spelled out.
        shown = found if found < 10**9 else "past a billion"
        raise NewerCatalogError(f"{what} {shown}, where this release reads up to {supported}")


def _json_kind(value: object) -> str:
    """What a version given as something other than a whole number is: its JSON kind."""

    if isinstance(value, bool):
        return "true or false"
    if isinstance(value, str):
        return "text"
    if isinstance(value, float):
        return "a fraction"
    if isinstance(value, list):
        return "a list"
    return "an object" if isinstance(value, dict) else "null"


class CatalogState(BaseModel):
    """Constant-size checkpoint; neither rows nor per-page history live here."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal[1, 2] = 2
    # The projection the creation-order backfill reads under. What the list's rows hold
    # is :attr:`rows_projection`, which reads this with ``done`` and ``backfill_cursor``.
    projection_version: int = Field(default=0, ge=0, le=CATALOG_PROJECTION)
    source: str
    repository_id: str
    reader: str
    epoch: str = Field(default_factory=lambda: uuid.uuid4().hex)
    revision: int = 0
    generations: dict[str, int] = Field(default_factory=lambda: dict.fromkeys(PULL_LIST_NAMES, 0))
    totals: dict[str, int] = Field(default_factory=lambda: dict.fromkeys(PULL_LIST_NAMES, 0))
    cached: dict[str, int] = Field(default_factory=lambda: dict.fromkeys(PULL_LIST_NAMES, 0))
    cursors: dict[str, str | None] = Field(default_factory=lambda: dict.fromkeys(PULL_LIST_NAMES))
    covered: dict[str, int] = Field(default_factory=lambda: dict.fromkeys(PULL_LIST_NAMES, 0))
    done: dict[str, bool] = Field(default_factory=lambda: dict.fromkeys(PULL_LIST_NAMES, False))
    backfill_cursor: str | None = None
    # A resumed activity cursor must see the same newest update as its first page.
    prefix_heads: dict[str, tuple[str, int] | None] = Field(
        default_factory=lambda: dict.fromkeys(PULL_LIST_NAMES)
    )
    fetched_at: str
    count_at: str
    watermark: str | None = None
    delta_cursor: str | None = None
    delta_watermark: str | None = None
    delta_started: bool = False
    # When the running delta scan asked for its first page, which its fetched_at becomes:
    # a row changed later can sit on a page already read.
    delta_started_at: str | None = None
    truncated: bool = False

    @model_validator(mode="after")
    def _valid_checkpoint(self) -> Self:
        for values in (self.generations, self.totals, self.cached, self.covered):
            if set(values) != set(PULL_LIST_NAMES) or any(value < 0 for value in values.values()):
                raise ValueError("invalid catalog counts")
        for values in (self.cursors, self.done, self.prefix_heads):
            if set(values) != set(PULL_LIST_NAMES):
                raise ValueError("invalid catalog scans")
        for cursor in (*self.cursors.values(), self.backfill_cursor, self.delta_cursor):
            if cursor is not None and not 1 <= len(cursor) <= 1024:
                raise ValueError("invalid catalog cursor")
        if self.revision < 0 or not self.epoch or len(self.epoch) > 64:
            raise ValueError("invalid catalog revision")
        if not self.source.startswith("https://github.com/") or not self.reader.startswith("gh:"):
            raise ValueError("invalid catalog identity")
        if not 1 <= len(self.repository_id) <= 256:
            raise ValueError("invalid repository identity")
        for stamp in (
            self.fetched_at,
            self.count_at,
            self.watermark,
            self.delta_watermark,
            self.delta_started_at,
        ):
            if stamp is not None:
                parse_stamp(stamp)
        for head in self.prefix_heads.values():
            if head is not None:
                stamp, number = head
                parse_stamp(stamp)
                if not 1 <= number <= MAX_PULL_REQUEST_NUMBER:
                    raise ValueError("invalid activity prefix head")
        return self

    def generation(self, name: PullListName) -> str:
        return f"{self.epoch}:{self.generations[name]}"

    @property
    def rows_projection(self) -> int:
        """The earliest row projection a row of this list may still be as it was read under.

        ``CATALOG_PROJECTION`` once this build has read every row. Until then it is the
        projection of the version that filled the list, which this build carried or
        upgraded in place: those rows lack what later projections added, so a filter, a
        sort, or a facet on one of those fields has no answer yet
        (``catalog_query.unanswered``).

        The backfill reads such a list again, and a whole list stays whole throughout:
        ``done`` is not withdrawn, since no pull request is missing. So that a pass under
        way is told from one not begun, its first page names this build's projection in
        ``projection_version``, and ``backfill_cursor`` stands until its last page. The
        projection of the rows it has not reached is then no longer kept, and they count
        as the earliest, 0.
        """

        if self.projection_version < CATALOG_PROJECTION:
            return self.projection_version
        return 0 if self.done["all"] and self.backfill_cursor is not None else CATALOG_PROJECTION

    @property
    def backfill_due(self) -> bool:
        """Whether the creation-order backfill has pages to read: the list is not whole,
        or it is and some row is an earlier projection's (:attr:`rows_projection`)."""

        return not self.done["all"] or self.rows_projection < CATALOG_PROJECTION

    @property
    def backfill_from(self) -> str | None:
        """The cursor the backfill reads its next page after, ``None`` for the first page.

        A whole list of an earlier projection has not begun the pass that reads it again,
        and that pass begins at the first page whatever cursor stands: a reader's own scan
        can complete a list while its backfill is part way, which leaves that cursor.
        """

        if self.done["all"] and self.projection_version < CATALOG_PROJECTION:
            return None
        return self.backfill_cursor


def _relative(slug: str) -> str:
    return source_pulls_catalog(slug)


# The longest value a catalog statement reads: ``pulls.body`` is a few KiB, while
# ``pull_ops('stack_snapshots', ...)`` and ``repo_ops('statuses_scan')`` cap at 128 KiB
# (measured 79,089 B and 115,755 B at worst-case model bounds); 160 KiB leaves headroom
# above both while still bounding every SQLite value tightly.
_CATALOG_VALUE_MAX_BYTES: Final = 160 * 1024
# The catalog connection's page cache, in KiB (hardened WAL profile).
_CATALOG_CACHE_KIB: Final = DEFAULT_CACHE_KIB


def _inspect_catalog_header(header: bytes) -> None:
    """Refuse a newer ``user_version`` or unknown SQLite format from the 100-byte header."""
    _refuse_newer("catalog schema", int.from_bytes(header[60:64]), CATALOG_SCHEMA)
    if header[18:20] not in (b"\x01\x01", b"\x02\x02"):
        raise UnknownCatalogError("the catalog uses an unsupported SQLite journal format")


def _admit_catalog_write(db: sqlite3.Connection) -> None:
    """Read-only admission check run before a cold writer opens RW or switches to WAL."""
    _state(db, allow_previous=True)


@contextlib.contextmanager
def _database(
    home: Path, slug: str, *, write: bool = False, read_opcodes: int = 100_000
) -> Generator[sqlite3.Connection]:
    """A pooled WAL connection (or four-case RO connection) via :data:`LOCAL_SQLITE_POOL`."""
    with _database_at(home, _relative(slug), write=write, read_opcodes=read_opcodes) as db:
        yield db


@contextlib.contextmanager
def _database_at(
    home: Path,
    relative: str,
    *,
    write: bool = False,
    read_opcodes: int = 100_000,
    private_copy: bool = True,
    in_place: bool = False,
    turn_until: float | None = None,
) -> Generator[sqlite3.Connection]:
    """:func:`_database` for the catalog at *relative* below *home*.

    This build's own, or the one another version keeps, which only a read ever opens
    (:func:`_look_at_candidate`, :func:`_read`). *private_copy* false reads it only where
    it stands, *in_place* reads a log nobody owns where it stands before it copies, and
    *turn_until* is how long a read waits for another thread of this process to be done
    with it (:meth:`~metabrowser.cache.local_sqlite.LocalSqlitePool.read_connection`):
    with none given, until the wait it is in ends (:mod:`.catalog_wait`), or as long as
    the pool lets a read made alone.
    """
    try:
        if write:
            with LOCAL_SQLITE_POOL.write_connection(
                home,
                relative,
                value_max_bytes=_CATALOG_VALUE_MAX_BYTES,
                cache_kib=_CATALOG_CACHE_KIB,
                inspect_header=_inspect_catalog_header,
                admit_write=_admit_catalog_write,
            ) as connection:
                yield connection
        else:
            with LOCAL_SQLITE_POOL.read_connection(
                home,
                relative,
                read_opcodes=read_opcodes,
                value_max_bytes=_CATALOG_VALUE_MAX_BYTES,
                cache_kib=_CATALOG_CACHE_KIB,
                inspect_header=_inspect_catalog_header,
                private_copy=private_copy,
                in_place=in_place,
                turn_until=ends_at() if turn_until is None else turn_until,
            ) as connection:
                yield connection
    except NotSqliteDatabaseError as exc:
        raise CatalogDamagedError("the catalog is not an SQLite database") from exc
    except EmptyDatabaseError as exc:
        raise CatalogDamagedError("the catalog is empty") from exc


def _read[T](
    home: Path,
    slug: str,
    fn: Callable[[sqlite3.Connection], T],
    *,
    read_opcodes: int = 100_000,
    carry: bool = True,
    stand_in: bool = True,
) -> T:
    """Run *fn* through :func:`_database`, retrying lock-free validation races cleanly.

    Every read of this build's catalog passes here. One that finds no catalog first lets
    the store be born (:func:`_born`): where an earlier version kept one this build can
    use, it is carried into this build's store and read. Nothing else a read does writes
    anything, and a read with nothing to carry creates nothing.

    A store that cannot be born now, because this build cannot write it, its disk has no
    room, or the carry is held up, is still unborn. *fn* then runs on the catalog of
    the best earlier store where that one stands
    (:func:`~.provider_seed.stand_in`), read-only and as this build reads its own, so
    the reader sees what the version before showed and not a repository never fetched.
    Only the catalog stands in: a payload is read from this build's store alone, and
    one that is not there reads as one never fetched.

    *carry* false reads the store as it stands, lets nothing be born, and lets nothing
    stand in: for a check of the cache, which looks at every source and must write to
    none. *stand_in* false lets it be born and reads only this build's own: for a
    question about the catalog a write is about to touch.

    A catalog in use, this build's or the one that would stand in, that was not read in
    the time a read waits raises :class:`~metabrowser.cache.local_sqlite.ReadRaceError`
    and is logged here, since most callers answer it as they answer no catalog. In a wait
    that several reads share (:mod:`.catalog_wait`), every wait here ends when that one
    does, and it raises :class:`~.catalog_wait.CatalogBusyError`, which none of them does.
    """

    def attempt() -> T:
        return run_retried_read(
            lambda: _database(home, slug, write=False, read_opcodes=read_opcodes),
            fn,
            deadline=ends_at(),
        )

    def answer() -> T:
        try:
            return attempt()
        except FileNotFoundError:
            if not carry:
                raise
            born = _born(
                home, slug, wait_s=lambda: left_s(provider_seed.SEED_READ_WAIT_S), creating=False
            )
            standing = (
                provider_seed.stand_in(home, slug, look=_look_where_it_stands)
                if stand_in and not born
                else None
            )
            if not born and standing is None:
                raise
        if standing is None:
            return attempt()
        try:
            return _read_at(home, standing.catalog, fn, read_opcodes=read_opcodes, in_place=True)
        except (NewerCatalogError, UnknownCatalogError, CatalogUnusableError) as exc:
            # What stood in when it was looked at no longer does, and it is not this
            # build's catalog to refuse: this build's store has none.
            raise FileNotFoundError(errno.ENOENT, "the catalog does not exist") from exc

    try:
        return answer()
    except ReadRaceError as exc:
        log.info("the catalog of %s is in use and was not read: %s", slug, exc)
        if ends_at() is None:
            raise
        raise CatalogBusyError from exc


def _read_at[T](
    home: Path,
    relative: str,
    fn: Callable[[sqlite3.Connection], T],
    *,
    read_opcodes: int = 100_000,
    private_copy: bool = True,
    in_place: bool = False,
    turn_until: float | None = None,
) -> T:
    """Run *fn* on a read connection to a catalog another version keeps, at *relative*.

    The connection and the retries of :func:`_read`, and nothing of its birth. A read
    given *turn_until* is a carry's, which tries a catalog again by its own count, so
    its retries are the pool's and do not go on until a shared wait ends. The pool
    reads a catalog this process has not written as the one thread that is at it
    (:meth:`~metabrowser.cache.local_sqlite.LocalSqlitePool.read_connection`), which is every
    read of another version's and, until this process first writes it, of this build's.
    """
    return run_retried_read(
        lambda: _database_at(
            home,
            relative,
            write=False,
            read_opcodes=read_opcodes,
            private_copy=private_copy,
            in_place=in_place,
            turn_until=turn_until,
        ),
        fn,
        deadline=ends_at() if turn_until is None else None,
    )


def _write_tx[T](
    home: Path,
    slug: str,
    fn: Callable[[sqlite3.Connection], T],
    *,
    turn_until: float | None = None,
) -> T:
    """Run *fn* inside ``BEGIN IMMEDIATE ... COMMIT`` with jittered ``SQLITE_BUSY`` retries."""
    try:
        return LOCAL_SQLITE_POOL.write_transaction(
            home,
            _relative(slug),
            fn,
            value_max_bytes=_CATALOG_VALUE_MAX_BYTES,
            cache_kib=_CATALOG_CACHE_KIB,
            inspect_header=_inspect_catalog_header,
            admit_write=_admit_catalog_write,
            turn_until=turn_until,
        )
    except NotSqliteDatabaseError as exc:
        raise CatalogDamagedError("the catalog is not an SQLite database") from exc
    except EmptyDatabaseError as exc:
        raise CatalogDamagedError("the catalog is empty") from exc


def _declarations(db: sqlite3.Connection) -> tuple[object, object]:
    """``user_version`` and the raw checkpoint, after refusing a version past this release's.

    Every version a catalog declares is read here, before anything about it is judged, so
    no catalog that says a newer release wrote it is taken for a damaged one. The
    checkpoint is read only from a table of this release's own definition, which a
    ``SELECT`` reads without running anything the catalog defines. It is found as SQLite
    resolves the name, ignoring ASCII case, in ``main``, the one schema these connections
    have: any object so named that is not that exact table, whatever its kind or
    spelling, is :class:`UnknownCatalogError`, and only no such object declares nothing.
    """
    version: object = db.execute("PRAGMA main.user_version").fetchone()[0]
    _refuse_newer("catalog schema", version, CATALOG_SCHEMA)
    defined = db.execute(
        "SELECT type, sql FROM main.sqlite_schema WHERE name = 'checkpoint' COLLATE NOCASE LIMIT 2"
    ).fetchall()
    if not defined:
        return version, None
    if defined != [("table", _SCHEMA[0][3])]:
        raise UnknownCatalogError("the catalog's checkpoint table is not one this release reads")
    row = db.execute("SELECT value FROM main.checkpoint WHERE id=1").fetchone()
    value: object = row[0] if row is not None else None
    _refuse_newer_checkpoint(value)
    return version, value


def _state(db: sqlite3.Connection, *, allow_previous: bool = False) -> CatalogState | None:
    """The checkpoint, or ``None`` for none, after admitting the exact schema.

    Raises :class:`NewerCatalogError` for a version past this release's,
    :class:`UnknownCatalogError` when the versions cannot be read, damage there included,
    and only then :class:`CatalogUnusableError` for anything else this release cannot use.
    """
    try:
        version, value = _declarations(db)
        schema = db.execute(
            "SELECT type,name,tbl_name,sql FROM main.sqlite_schema LIMIT ?",
            (_SCHEMA_QUERY_LIMIT,),
        ).fetchall()
    except sqlite3.DatabaseError as exc:
        # A condition of the moment says nothing about the catalog; anything else leaves
        # its versions unread.
        if getattr(exc, "sqlite_errorcode", 0) & 0xFF in _TRANSIENT_CODES:
            raise
        why = _DAMAGED_VERSIONS if _damaged(exc) else f"its versions could not be read: {exc}"
        raise UnknownCatalogError(why) from exc
    if version != CATALOG_SCHEMA and not (
        version in (3, 4, 5, 6, 7, 8) or (allow_previous and version in _UPGRADES)
    ):
        raise CatalogUnusableError("unknown catalog schema")
    user_schema = frozenset(schema) - _SQLITE_INTERNAL_SCHEMA
    expected_schema = _EXPECTED_SCHEMAS.get(version) if type(version) is int else None
    if expected_schema is None or user_schema != expected_schema:
        raise CatalogUnusableError("unsupported catalog schema")
    if value is None:
        return None
    if not isinstance(value, str):  # _refuse_newer_checkpoint refused any other already
        raise UnknownCatalogError("the catalog's checkpoint is not text")
    try:
        state = CatalogState.model_validate_json(value)
    except ValidationError as exc:
        raise CatalogUnusableError("the catalog's checkpoint is outside its model") from exc
    if state.schema_version == 1:
        complete = state.done["all"]
        state = state.model_copy(
            update={
                "schema_version": CHECKPOINT_SCHEMA,
                "backfill_cursor": None if complete else state.cursors["all"],
                "cursors": dict.fromkeys(PULL_LIST_NAMES),
                "covered": dict.fromkeys(PULL_LIST_NAMES, 0),
                "done": dict.fromkeys(PULL_LIST_NAMES, complete),
                "prefix_heads": dict.fromkeys(PULL_LIST_NAMES),
            }
        )
    return state


def _ddl(entries: Sequence[_SchemaEntry]) -> tuple[str, ...]:
    return tuple(
        sql for _, name, _, sql in entries if sql is not None and name not in _FTS_SHADOW_NAMES
    )


# In-place upgrade statements from any pre-v6 ``pulls`` layout to v6: add the six indexed
# scalar columns (producing byte-identical ``sqlite_schema.sql`` to :data:`_PULLS_TABLE_V6`),
# backfill them from existing ``pulls.body`` JSON, create the secondary indexes and
# external-content ``pulls_fts`` virtual table, and populate ``pulls_fts`` via ``rebuild``.
_PHASE3_UPGRADE_STATEMENTS: Final[tuple[str, ...]] = (
    "ALTER TABLE pulls ADD COLUMN title TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE pulls ADD COLUMN author TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE pulls ADD COLUMN head_repository TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE pulls ADD COLUMN head_ref TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE pulls ADD COLUMN draft INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE pulls ADD COLUMN merged_at TEXT",
    "UPDATE pulls SET "
    "title = CASE WHEN json_valid(body) THEN COALESCE(CAST(json_extract(body, '$.title') AS TEXT), '') ELSE '' END, "
    "author = CASE WHEN json_valid(body) THEN COALESCE(CAST(json_extract(body, '$.author') AS TEXT), '') ELSE '' END, "
    "head_repository = CASE WHEN json_valid(body) THEN COALESCE(CAST(json_extract(body, '$.head_repository') AS TEXT), '') ELSE '' END, "
    "head_ref = CASE WHEN json_valid(body) THEN COALESCE(CAST(json_extract(body, '$.head_ref') AS TEXT), '') ELSE '' END, "
    "draft = CASE WHEN json_valid(body) AND json_extract(body, '$.draft') THEN 1 ELSE 0 END, "
    "merged_at = CASE WHEN json_valid(body) AND typeof(json_extract(body, '$.merged_at')) = 'text' "
    "THEN json_extract(body, '$.merged_at') ELSE NULL END",
    *_ddl(_PHASE3_INDEXES + _FTS_TABLE),
    "INSERT INTO pulls_fts(pulls_fts) VALUES('rebuild')",
)

# In-place upgrade statements from any v6–v8 ``pulls`` layout to v9: add the seven
# symmetric filter/sort scalar columns on ``pulls`` (producing byte-identical
# ``sqlite_schema.sql`` to :data:`_PULLS_TABLE_V9`), backfill them from existing
# ``pulls.body`` JSON without Python UDFs, create the four new ``pulls`` sort indexes,
# and create the GitHub Issues catalog tables (``issues``, 7 secondary indexes,
# ``issue_ops``, and trigger-free external-content ``issues_fts``).
_V9_UPGRADE_STATEMENTS: Final[tuple[str, ...]] = (
    "ALTER TABLE pulls ADD COLUMN created_at TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE pulls ADD COLUMN comments_count INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE pulls ADD COLUMN reactions_count INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE pulls ADD COLUMN milestone TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE pulls ADD COLUMN review_decision TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE pulls ADD COLUMN labels_text TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE pulls ADD COLUMN assignees_text TEXT NOT NULL DEFAULT ''",
    "UPDATE pulls SET "
    "created_at = CASE WHEN json_valid(body) THEN COALESCE(CAST(json_extract(body, '$.created_at') AS TEXT), '') ELSE '' END, "
    "comments_count = CASE WHEN json_valid(body) AND typeof(json_extract(body, '$.comments_count')) = 'integer' "
    "AND json_extract(body, '$.comments_count') >= 0 THEN json_extract(body, '$.comments_count') ELSE 0 END, "
    "reactions_count = CASE WHEN json_valid(body) AND typeof(json_extract(body, '$.reactions_count')) = 'integer' "
    "AND json_extract(body, '$.reactions_count') >= 0 THEN json_extract(body, '$.reactions_count') ELSE 0 END, "
    "milestone = CASE WHEN json_valid(body) AND json_type(body, '$.milestone') = 'object' "
    "THEN COALESCE(CAST(json_extract(body, '$.milestone.title') AS TEXT), '') "
    "WHEN json_valid(body) AND json_type(body, '$.milestone') = 'text' "
    "THEN json_extract(body, '$.milestone') ELSE '' END, "
    "review_decision = CASE WHEN json_valid(body) AND json_type(body, '$.review_decision') = 'text' "
    "THEN lower(json_extract(body, '$.review_decision')) ELSE '' END, "
    "labels_text = CASE WHEN json_valid(body) AND json_type(body, '$.labels') = 'array' THEN COALESCE(("
    "SELECT char(10) || group_concat(lbl, char(10)) || char(10) FROM ("
    "SELECT DISTINCT lower(trim(CASE "
    "WHEN json_each.type = 'text' THEN json_each.value "
    "WHEN json_each.type = 'object' THEN COALESCE(CAST(json_extract(json_each.value, '$.name') AS TEXT), '') "
    "ELSE '' END)) AS lbl "
    "FROM json_each(pulls.body, '$.labels') WHERE lbl <> '' ORDER BY lbl"
    ")), '') ELSE '' END, "
    "assignees_text = CASE WHEN json_valid(body) AND json_type(body, '$.assignees') = 'array' THEN COALESCE(("
    "SELECT char(10) || group_concat(asn, char(10)) || char(10) FROM ("
    "SELECT DISTINCT lower(trim(CASE "
    "WHEN json_each.type = 'text' THEN json_each.value "
    "WHEN json_each.type = 'object' THEN COALESCE(CAST(json_extract(json_each.value, '$.login') AS TEXT), '') "
    "ELSE '' END)) AS asn "
    "FROM json_each(pulls.body, '$.assignees') WHERE asn <> '' ORDER BY asn"
    ")), '') ELSE '' END",
    *_ddl(_PULLS_V9_INDEXES + _ISSUES_TABLES + _ISSUES_FTS_TABLE),
)

# The schema each earlier version declares that is brought to this one in place, and the
# statements that do: 1 ordered by creation and had no ``pull_status``, so its creation
# index gives way to the activity indexes, ``pull_status``, the v5 operational/blob
# tables, the v6 scalar columns, indexes, and ``pulls_fts``, the v7 ``repo_metadata``
# table, the v8 contributor tables, and the v9 issues catalog and ``pulls`` sort/filter
# columns; 3 (rollback) and 4 (WAL) add v5/v6/v7/v8/v9 while advancing to WAL mode +
# ``user_version = 9``; 5 preserves ``checkpoint``, ``pulls``, ``pull_status``,
# ``pull_ops``, ``repo_ops``, and ``blob_meta`` while adding v6 + v7 + v8 + v9; 6
# preserves all v6 tables, indexes, and ``pulls_fts`` while adding v7 + v8 + v9; 7
# preserves all v7 tables including ``repo_metadata`` while adding v8 + v9; 8 preserves
# all v8 tables including contributor tables while adding the v9 issues catalog and
# ``pulls`` scalar/index extensions. A catalog an earlier release wrote keeps its rows,
# statuses, operational rows, blob metadata, repository metadata, contributor tables, and
# checkpoint, and its list is not read again.
_UPGRADES: Final[dict[int, tuple[frozenset[_SchemaEntry], tuple[str, ...]]]] = {
    1: (
        frozenset(_SCHEMA_V1),
        (
            "DROP INDEX pulls_state_number",
            *_ddl(_ACTIVITY_INDEXES + _STATUS_TABLE + _PHASE2_SCHEMA),
            *_PHASE3_UPGRADE_STATEMENTS,
            *_ddl(_REPO_METADATA_TABLE),
            *_ddl(_CONTRIBUTORS_TABLES),
            *_V9_UPGRADE_STATEMENTS,
        ),
    ),
    3: (
        frozenset(_SCHEMA_V4),
        (
            *_ddl(_PHASE2_SCHEMA),
            *_PHASE3_UPGRADE_STATEMENTS,
            *_ddl(_REPO_METADATA_TABLE),
            *_ddl(_CONTRIBUTORS_TABLES),
            *_V9_UPGRADE_STATEMENTS,
        ),
    ),
    4: (
        frozenset(_SCHEMA_V4),
        (
            *_ddl(_PHASE2_SCHEMA),
            *_PHASE3_UPGRADE_STATEMENTS,
            *_ddl(_REPO_METADATA_TABLE),
            *_ddl(_CONTRIBUTORS_TABLES),
            *_V9_UPGRADE_STATEMENTS,
        ),
    ),
    5: (
        frozenset(_SCHEMA_V5),
        (
            *_PHASE3_UPGRADE_STATEMENTS,
            *_ddl(_REPO_METADATA_TABLE),
            *_ddl(_CONTRIBUTORS_TABLES),
            *_V9_UPGRADE_STATEMENTS,
        ),
    ),
    6: (
        frozenset(_SCHEMA_V6),
        (
            *_ddl(_REPO_METADATA_TABLE),
            *_ddl(_CONTRIBUTORS_TABLES),
            *_V9_UPGRADE_STATEMENTS,
        ),
    ),
    7: (
        frozenset(_SCHEMA_V7),
        (*_ddl(_CONTRIBUTORS_TABLES), *_V9_UPGRADE_STATEMENTS),
    ),
    8: (
        frozenset(_SCHEMA_V8),
        _V9_UPGRADE_STATEMENTS,
    ),
}


def _upgrade(db: sqlite3.Connection) -> bool:
    """Bring an earlier schema to this one, in the caller's open transaction.

    Only a catalog whose ``user_version`` is one :data:`_UPGRADES` names, with exactly that
    version's tables and index, is changed, and its new tables and version commit with the
    write that follows, so another writer or reader sees the catalog before or after,
    never between. Anything else, an older or unknown version, another schema, or a newer
    release's, is left for :func:`_state` to judge as it always has. Returns whether an
    upgrade ran.
    """

    version: object = db.execute("PRAGMA main.user_version").fetchone()[0]
    if type(version) is not int or version not in _UPGRADES:
        return False
    expected, statements = _UPGRADES[version]
    schema = db.execute(
        "SELECT type,name,tbl_name,sql FROM main.sqlite_schema LIMIT ?",
        (_SCHEMA_QUERY_LIMIT,),
    ).fetchall()
    user_schema = [entry for entry in schema if entry not in _SQLITE_INTERNAL_SCHEMA]
    if frozenset(user_schema) != expected or len(user_schema) != len(expected):
        return False
    for statement in statements:
        db.execute(statement)
    _backfill_v9_sentinels(db)
    db.execute(f"PRAGMA main.user_version={CATALOG_SCHEMA}")
    if version == 1:
        upgraded_state = _state(db, allow_previous=True)
        if upgraded_state is not None:
            db.execute(
                "UPDATE checkpoint SET value=? WHERE id=1",
                (upgraded_state.model_dump_json(),),
            )
    return True


def _finish_upgrade(home: Path, slug: str) -> None:
    """Best-effort passive WAL checkpoint and legacy JSON sweep after an in-place upgrade."""
    _WARM_OVERLAY.clear_source(home, slug)
    with contextlib.suppress(
        DirLockTimeoutError,
        PrivateStorageError,
        OSError,
        sqlite3.Error,
        NotSqliteDatabaseError,
        EmptyDatabaseError,
        NewerCatalogError,
        UnknownCatalogError,
        CatalogUnusableError,
    ):
        LOCAL_SQLITE_POOL.passive_checkpoint(
            home,
            _relative(slug),
            value_max_bytes=_CATALOG_VALUE_MAX_BYTES,
            cache_kib=_CATALOG_CACHE_KIB,
            inspect_header=_inspect_catalog_header,
            admit_write=_admit_catalog_write,
        )
    _sweep_legacy_pulls_json(home, slug)


def _sweep_legacy_pulls_json(home: Path, slug: str) -> None:
    """Best-effort post-upgrade sweep of superseded legacy flat/sidecar JSON files.

    Runs only on write paths after an in-place upgrade commits — never on ``GET`` — and
    removes only direct regular files matching :data:`_LEGACY_PULLS_JSON_RE`, leaving
    ``catalog.sqlite3*``, ``blobs/``, ``.maintenance.lock``, and any symlinks untouched.
    """
    pulls_dir = home / source_pulls_directory(slug)
    try:
        fd = os.open(pulls_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        return
    try:
        with os.scandir(fd) as entries:
            stale = [
                entry.name
                for entry in entries
                if entry.is_file(follow_symlinks=False)
                and _LEGACY_PULLS_JSON_RE.fullmatch(entry.name)
            ]
        for name in stale:
            with contextlib.suppress(OSError):
                os.unlink(name, dir_fd=fd)
    except OSError:
        return
    finally:
        os.close(fd)


def _refuse_newer_checkpoint(value: object) -> None:
    """Raise :class:`NewerCatalogError` when a checkpoint declares a newer version.

    Only the two version fields are read, so a checkpoint is judged by what it says it is
    and not by fields this release has never seen. One whose versions cannot be read, not
    a JSON object of text or with a version that is not a whole number, is
    :class:`UnknownCatalogError`: it may be a later encoding. *value* is at most the
    connection's 32 KiB value limit; ``None`` is no checkpoint.
    """
    if value is None:
        return
    if not isinstance(value, str):
        raise UnknownCatalogError("the catalog's checkpoint is not text")
    try:
        declared = json.loads(value)
    except ValueError:
        raise UnknownCatalogError("the catalog's checkpoint is not JSON") from None
    if not isinstance(declared, dict):
        raise UnknownCatalogError("the catalog's checkpoint is not a JSON object")
    fields: dict[str, object] = declared  # pyright: ignore[reportUnknownVariableType]
    for key, what, supported in (
        ("schema_version", "checkpoint schema", CHECKPOINT_SCHEMA),
        ("projection_version", "row projection", CATALOG_PROJECTION),
    ):
        found = fields.get(key)
        if key in fields and type(found) is not int:
            # Named by its kind alone: the value is the file's, and may be long.
            raise UnknownCatalogError(
                f"the catalog's checkpoint gives its {what} as {_json_kind(found)}"
            )
        _refuse_newer(what, found, supported)


type CatalogRefusal = tuple[Literal["newer", "unknown"], str]


def catalog_refusal(home: Path, slug: str, *, carry: bool = True) -> CatalogRefusal | None:
    """Why no write may touch the catalog here, or ``None``. Blocking and bounded.

    ``newer`` with what a newer Metabrowser's catalog declares, or ``unknown`` with why its
    versions cannot be read or why this release cannot use what it read. Only a catalog
    SQLite cannot read as a database is no refusal: a writer replaces that one
    (:func:`_replacing_damage`). It reads as :func:`read_catalog` does, changing nothing
    in the catalog, so a refresh can stop before it asks GitHub for a page it could not
    publish.

    A refresh asks before it writes, and what it asks about is the store it is about to
    write, born if it was not, and never an earlier store standing in for it. A check of
    the cache (``metab doctor``, cache maintenance) passes *carry* false: it asks about
    every source, a store this build has not opened refuses nothing, and the check
    creates none.
    """
    try:
        _read(
            home,
            slug,
            lambda db: _state(db, allow_previous=True),
            carry=carry,
            stand_in=False,
        )
    except NewerCatalogError as exc:
        return "newer", str(exc)
    except UnknownCatalogError as exc:
        return "unknown", str(exc)
    except CatalogDamagedError:
        return None
    except CatalogUnusableError as exc:
        return "unknown", str(exc)
    except sqlite3.DatabaseError as exc:
        # Opening reads the schema; damage there leaves the versions unread too.
        return ("unknown", _DAMAGED_VERSIONS) if _damaged(exc) else None
    except (
        FileNotFoundError,
        OversizedUnrecoveredWalError,
        PrivateStorageError,
        OSError,
        ValueError,
    ):
        return None
    return None


def read_catalog(home: Path, slug: str) -> CatalogState | None:
    """Read a checkpoint, changing no permissions and creating nothing but a store's birth.

    The one thing any read may create is this build's store, carried from what an
    earlier version kept (:func:`_read`).
    """
    try:
        return _read(home, slug, lambda db: _state(db, allow_previous=True))
    except (FileNotFoundError, PrivateStorageError, OSError, sqlite3.Error, ValueError):
        return None


class CatalogRefreshTiming(BaseModel):
    """The last successful job that published pages for a catalog epoch."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    epoch: str = Field(min_length=1, max_length=64)
    finished_at: AwareDatetime
    duration_ms: int = Field(ge=0)
    github: GitHubAnswers | None = Field(default=None, exclude_if=lambda value: value is None)

    def wire(self) -> RefreshTiming:
        timing: RefreshTiming = {
            "finished_at": self.finished_at.astimezone(UTC).isoformat().replace("+00:00", "Z"),
            "duration_ms": self.duration_ms,
        }
        if self.github is not None:
            self.github.add_to(timing)
        return timing


def read_catalog_refresh_timing(home: Path, slug: str) -> CatalogRefreshTiming | None:
    """Read the catalog timing record from ``repo_ops`` without mutating the cache."""

    row = read_repo_op(home, slug, "catalog_timing")
    if row is None:
        return None
    try:
        return CatalogRefreshTiming.model_validate_json(row.body)
    except ValueError:
        return None


def write_catalog_refresh_timing(
    repository: ListedRepository, timing: CatalogRefreshTiming
) -> None:
    """Keep a completion in ``repo_ops`` while it still describes the served catalog."""

    home, slug = repository.home, repository.slug

    def update(db: sqlite3.Connection, held: OpRow | None) -> tuple[str | None, None]:
        state = _state(db)
        if state is None or (state.source, state.epoch) != (repository.source, timing.epoch):
            return None, None
        if held is not None:
            try:
                previous = CatalogRefreshTiming.model_validate_json(held.body)
            except ValueError:
                previous = None
            if (
                previous is not None
                and previous.epoch == timing.epoch
                and previous.finished_at > timing.finished_at
            ):
                return None, None
        return timing.model_dump_json(), None

    try:
        update_repo_op(home, slug, "catalog_timing", update, source_label=repository.source)
    except (
        PrivateStorageError,
        OSError,
        sqlite3.Error,
        NewerCatalogError,
        UnknownCatalogError,
    ) as exc:
        log.debug("could not keep pull-request catalog refresh timing: %s", exc)


def bear_store(repository: ListedRepository) -> None:
    """Settle the birth of this build's store before a refresh asks GitHub. Blocking.

    A refresh keeps what GitHub answers in this build's store, and its first write to a
    store that has never held anything carries an earlier version's catalog into it
    (:func:`_bear`). Where that cannot be done now, the write fails, and it would fail
    after every fetch with the request already spent: on a cache this process may not
    write, on a disk with no room for the copy, while another process holds the store's
    lock. So a refresh takes that step first. This carries, or raises what the write
    would have raised. It creates no empty catalog, and does nothing for a store that is
    born or has nothing to carry.
    """

    _bear(repository.home, repository.slug)


def upgrade_catalog(repository: ListedRepository) -> bool:
    """Prepare an existing v1/v3/v4/v5/v6/v7/v8 cache locally. Return whether the current schema is ready.

    It asks about this build's own catalog, which the upgrade then writes, and never
    about an earlier store a read would answer from. A catalog that no read can tell the
    contents of until something opens it for writing
    (:class:`~metabrowser.cache.local_sqlite.UnownedLogError`: its writer died inside a
    transaction, for one) is opened so here, whatever its version. So the list a crash
    left is there at the next read of it, and a refresh finds it before it asks GitHub.

    An answer makes this write before it can read, so the write is in the wait its reads
    share, and gives up as they do (:func:`_read`).
    """
    try:

        def inspect(db: sqlite3.Connection) -> tuple[bool, bool]:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in _UPGRADES:
                return version == CATALOG_SCHEMA, False
            listed = _state(db, allow_previous=True)
            return False, listed is not None and listed.source == repository.source

        ready, should_upgrade = _read(repository.home, repository.slug, inspect, stand_in=False)
        if ready or not should_upgrade:
            return ready
    except UnownedLogError as exc:
        log.info("the catalog of %s is opened for writing to be read: %s", repository.slug, exc)
    except (FileNotFoundError, CatalogUnusableError, OversizedUnrecoveredWalError):
        # The normal publication path initializes a missing or unusable cache.
        return False

    def migrate(db: sqlite3.Connection) -> tuple[bool, bool]:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version not in _UPGRADES:
            # Another activator may have completed the migration while we waited.
            return version == CATALOG_SCHEMA, False
        state = _state(db, allow_previous=True)
        if state is None or state.source != repository.source:
            return False, False
        upgraded = _upgrade(db)
        db.execute("UPDATE checkpoint SET value=? WHERE id=1", (state.model_dump_json(),))
        return True, upgraded

    try:
        migrated, upgraded = _write_tx(
            repository.home, repository.slug, migrate, turn_until=ends_at()
        )
    except (FileNotFoundError, CatalogUnusableError):
        return False
    except sqlite3.OperationalError as exc:
        if not isinstance(exc, WriteTurnError) and not is_busy_error(exc):
            raise
        log.info("the catalog of %s is in use and was not upgraded: %s", repository.slug, exc)
        if ends_at() is None:
            raise
        raise CatalogBusyError from exc
    if upgraded:
        _finish_upgrade(repository.home, repository.slug)
    return migrated


def _row_wire(row: PullListRow) -> dict[str, Any]:
    return project_pull_list_row(row)


# ── Process-local (epoch, revision) warm RAM overlay ────────────────────────────


type _OverlaySourceKey = tuple[int, int, str]
type _OverlayEntryKey = tuple[int, int, str, object | None, str, int, tuple[object, ...]]
type _FrozenWindow = tuple[CatalogState, tuple[dict[str, Any], ...], int | None]


@dataclass(frozen=True, slots=True)
class _OverlayEntry:
    source_key: _OverlaySourceKey
    home_str: str
    scope: CacheUseScope
    catalog_version: tuple[str, int]
    row_count: int
    value: object


class _CatalogWarmOverlay:
    """Bounded thread-safe LRU cache keyed by ``(home_dev, home_ino, slug, lease_epoch, epoch, rev, tag)``."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: OrderedDict[_OverlayEntryKey, _OverlayEntry] = OrderedDict()
        self._total_rows = 0

    def get(self, key: _OverlayEntryKey) -> object | None:
        with self._lock:
            entry = self._items.get(key)
            if entry is None:
                return None
            self._items.move_to_end(key)
            return entry.value

    def put(
        self,
        key: _OverlayEntryKey,
        value: object,
        *,
        home_str: str,
        row_count: int,
    ) -> None:
        if row_count > _WARM_OVERLAY_MAX_ROWS:
            return
        source_key: _OverlaySourceKey = (key[0], key[1], key[2])
        catalog_version = (key[4], key[5])
        scope = current_cache_use_scope()
        with self._lock:
            stale = [
                existing_key
                for existing_key, existing in self._items.items()
                if existing.source_key == source_key and existing.catalog_version != catalog_version
            ]
            for existing_key in stale:
                removed = self._items.pop(existing_key)
                self._total_rows -= removed.row_count
            previous = self._items.pop(key, None)
            if previous is not None:
                self._total_rows -= previous.row_count
            self._items[key] = _OverlayEntry(
                source_key=source_key,
                home_str=home_str,
                scope=scope,
                catalog_version=catalog_version,
                row_count=row_count,
                value=value,
            )
            self._total_rows += row_count
            while (
                len(self._items) > _WARM_OVERLAY_MAX_ENTRIES
                or self._total_rows > _WARM_OVERLAY_MAX_ROWS
            ):
                _, evicted = self._items.popitem(last=False)
                self._total_rows -= evicted.row_count

    def clear_source(self, home: str | Path, slug: str) -> None:
        home_str = str(home)
        home_id = _home_identity(Path(home))
        with self._lock:
            targets = [
                key
                for key, entry in self._items.items()
                if entry.source_key[2] == slug
                and (
                    entry.home_str == home_str
                    or (
                        home_id is not None
                        and (entry.source_key[0], entry.source_key[1]) == home_id
                    )
                )
            ]
            for key in targets:
                removed = self._items.pop(key)
                self._total_rows -= removed.row_count

    def on_scope_close(
        self, scope: CacheUseScope, released_roots: tuple[tuple[int, int], ...]
    ) -> None:
        released = set(released_roots)
        with self._lock:
            targets = [
                key
                for key, entry in self._items.items()
                if (entry.source_key[0], entry.source_key[1]) in released or entry.scope is scope
            ]
            for key in targets:
                removed = self._items.pop(key)
                self._total_rows -= removed.row_count

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self._total_rows = 0

    def after_fork_in_child(self) -> None:
        self._items = OrderedDict()
        self._total_rows = 0
        self._lock = threading.Lock()


def _home_identity(home: Path) -> tuple[int, int] | None:
    try:
        info = os.lstat(home)
    except OSError:
        return None
    return (info.st_dev, info.st_ino)


_WARM_OVERLAY: Final = _CatalogWarmOverlay()
register_scope_close_callback(_WARM_OVERLAY.on_scope_close)
if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_WARM_OVERLAY.after_fork_in_child)


def clear_warm_overlay() -> None:
    """Clear all entries from the process-local catalog warm RAM overlay."""
    _WARM_OVERLAY.clear()


def _clear_warm_overlay_for_source(home: str, slug: str) -> None:
    """Drop warm RAM overlay entries belonging to ``(home, slug)``."""
    _WARM_OVERLAY.clear_source(home, slug)


def _copy_wire_row(row: dict[str, Any]) -> dict[str, Any]:
    milestone = row.get("milestone")
    return row | {
        "actor": None if row["actor"] is None else dict(row["actor"]),
        "base": dict(row["base"]),
        "head": dict(row["head"]),
        "labels": [dict(label) for label in row["labels"]],
        "assignees": [dict(assignee) for assignee in row.get("assignees", ())],
        "milestone": None if milestone is None else dict(milestone),
    }


def _freeze_window_rows(wire: Sequence[dict[str, Any]]) -> tuple[dict[str, Any], ...]:
    return tuple(_copy_wire_row(row) for row in wire)


def _copy_window_result(
    frozen: _FrozenWindow,
) -> tuple[CatalogState, list[dict[str, Any]], int | None]:
    state, rows, next_after = frozen
    return state, [_copy_wire_row(row) for row in rows], next_after


def _copy_search_envelope(envelope: PullSearchEnvelope) -> PullSearchEnvelope:
    copied: PullSearchEnvelope = {
        "rows": [dict(row) for row in envelope["rows"]],  # type: ignore[misc]
        "complete": envelope["complete"],
        "limited": envelope["limited"],
        "truncated": envelope["truncated"],
    }
    if "degraded" in envelope:
        copied["degraded"] = envelope["degraded"]
    return copied


def catalog_window(
    home: Path, slug: str, name: PullListName, *, limit: int, after: int | None = None
) -> tuple[CatalogState | None, list[dict[str, Any]], int | None]:
    """Read one consistent indexed window, bounded independently of repository size."""
    if not 0 <= limit <= MAX_WINDOW or name not in PULL_LIST_NAMES:
        raise ValueError("invalid catalog window")
    home_id = _home_identity(home)
    lease_epoch = cache_use_epoch(home)
    query_tag: tuple[object, ...] = ("window", name, limit, after)

    def query(
        db: sqlite3.Connection,
    ) -> tuple[CatalogState | None, list[dict[str, Any]], int | None]:
        db.execute("BEGIN")
        state = _state(db)
        overlay_key: _OverlayEntryKey | None = None
        if state is not None and home_id is not None:
            overlay_key = (
                home_id[0],
                home_id[1],
                slug,
                lease_epoch,
                state.epoch,
                state.revision,
                query_tag,
            )
            cached = _WARM_OVERLAY.get(overlay_key)
            if isinstance(cached, tuple):
                return _copy_window_result(cached)  # type: ignore[arg-type]
        scope = "state=? AND " if name != "all" else ""
        scope_args = (name,) if scope else ()
        select = "SELECT body FROM pulls WHERE " + scope
        take = limit + 1 if limit else 0
        found: list[tuple[str]] = []
        boundary = None
        if after is not None:
            cursor = db.execute("SELECT updated_at FROM pulls WHERE number=?", (after,))
            boundary = cursor.fetchone()
            if boundary is None:
                if state is not None and overlay_key is not None:
                    _WARM_OVERLAY.put(
                        overlay_key, (state, (), None), home_str=str(home), row_count=0
                    )
                return state, [], None
            # A row-value inequality can walk the entire equal-timestamp range.
            # Seek within it by number before seeking the older timestamps.
            found = db.execute(
                select + "updated_at=? AND number<? ORDER BY number DESC LIMIT ?",
                (*scope_args, boundary[0], after, take),
            ).fetchall()
        found.extend(
            db.execute(
                select
                + ("updated_at<?" if boundary is not None else "1")
                + " ORDER BY updated_at DESC, number DESC LIMIT ?",
                (*scope_args, *(boundary or ()), take - len(found)),
            ).fetchall()
        )
        rows = [PullListRow.model_validate_json(body) for (body,) in found[:limit]]
        wire = [_row_wire(row) for row in rows]
        next_after = rows[-1].number if len(found) > limit and rows else None
        if state is not None and overlay_key is not None:
            _WARM_OVERLAY.put(
                overlay_key,
                (state, _freeze_window_rows(wire), next_after),
                home_str=str(home),
                row_count=len(wire),
            )
        return state, wire, next_after

    try:
        return _read(home, slug, query)
    except (FileNotFoundError, PrivateStorageError, OSError, sqlite3.Error, ValueError):
        return None, [], None


def catalog_position(
    home: Path, slug: str, number: int, *, limit: int
) -> tuple[CatalogState | None, list[dict[str, Any]], int | None]:
    """Read an exact PR and its position in All, capped at the requested depth."""
    if not 0 <= limit <= MAX_WINDOW:
        raise ValueError("invalid catalog position limit")

    def query(
        db: sqlite3.Connection,
    ) -> tuple[CatalogState | None, list[dict[str, Any]], int | None]:
        db.execute("BEGIN")
        state = _state(db)
        found = db.execute("SELECT updated_at,body FROM pulls WHERE number=?", (number,)).fetchone()
        if found is None:
            return state, [], None
        row = PullListRow.model_validate_json(found[1])
        (position,) = db.execute(
            "SELECT COUNT(*) FROM (SELECT 1 FROM pulls WHERE updated_at > ? "
            "UNION ALL SELECT 1 FROM pulls WHERE updated_at = ? AND number > ? LIMIT ?)",
            (found[0], found[0], number, limit),
        ).fetchone()
        return state, [_row_wire(row)], position

    try:
        return _read(home, slug, query)
    except (FileNotFoundError, PrivateStorageError, OSError, sqlite3.Error, ValueError):
        return None, [], None


class PullSearchRow(TypedDict):
    number: int
    title: str
    state: Literal["open", "closed", "merged", "draft"]


type CatalogDegradedReason = Literal["newer_cache", "catalog_unusable"]


class PullSearchEnvelope(TypedDict):
    rows: list[PullSearchRow]
    complete: bool
    limited: bool
    truncated: bool
    degraded: NotRequired[CatalogDegradedReason]


def _search_numbers(
    db: sqlite3.Connection, digits: str, *, include_prefix: bool
) -> list[tuple[str]]:
    canonical = digits.lstrip("0")
    max_width = len(str(MAX_PULL_REQUEST_NUMBER))
    if not canonical or len(canonical) > max_width:
        return []
    number = int(canonical)
    if number > MAX_PULL_REQUEST_NUMBER:
        return []
    rows: list[tuple[str]] = db.execute(
        "SELECT body FROM pulls WHERE number = ?", (number,)
    ).fetchall()
    if include_prefix and digits == canonical:
        # A decimal prefix gives one disjoint primary-key range per additional
        # digit. Longer numbers sort first and the exact number stays at the top.
        for width in range(max_width - len(canonical), 0, -1):
            scale = 10**width
            remaining = _SEARCH_RESULT_LIMIT + 1 - len(rows)
            rows.extend(
                db.execute(
                    "SELECT body FROM pulls WHERE number BETWEEN ? AND ? "
                    "ORDER BY number DESC LIMIT ?",
                    (
                        number * scale,
                        min((number + 1) * scale - 1, MAX_PULL_REQUEST_NUMBER),
                        remaining,
                    ),
                )
            )
            if len(rows) > _SEARCH_RESULT_LIMIT:
                break
    return rows


def _search_row_from_scalars(
    number: object, status: object, draft: object, merged: object, title: object
) -> PullSearchRow | None:
    if type(number) is not int or status not in ("open", "closed") or not isinstance(title, str):
        return None
    shown = derive_pull_request_state(state=status, draft=bool(draft), merged=bool(merged))
    return {"number": number, "title": title, "state": shown}


def _search_row_from_body(body: str) -> PullSearchRow:
    row = PullListRow.model_validate_json(body)
    return {
        "number": row.number,
        "title": row.title,
        "state": derive_pull_request_state(
            state=row.state, draft=row.draft, merged_at=row.merged_at
        ),
    }


def _is_fts_token_char(ch: str) -> bool:
    category = unicodedata.category(ch)
    return bool(category) and category[0] in ("L", "N", "M")


def _fts5_title_query(raw_terms: Sequence[str]) -> str | None:
    """Build an escaped FTS5 ``title`` prefix query from *raw_terms*, or ``None`` if no tokens.

    Splits on non-unicode61 characters and double-quotes every token so operators
    (``AND``, ``OR``, ``NOT``, ``NEAR``) and punctuation (``-``, ``:``, ``"``, ``*``,
    ``+``, ``^``, parentheses) can never produce an FTS5 syntax error.
    """
    tokens: list[str] = []
    for term in raw_terms:
        buf: list[str] = []
        for ch in term:
            if _is_fts_token_char(ch):
                buf.append(ch)
            elif buf:
                tokens.append("".join(buf))
                buf.clear()
        if buf:
            tokens.append("".join(buf))
    unique = tuple(dict.fromkeys(tokens))[:_SEARCH_MAX_SQL_TERMS]
    if not unique:
        return None
    quoted = " ".join('"' + token.replace('"', '""') + '"*' for token in unique)
    return f"title : ({quoted})"


def _escape_like_pattern(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _search_title_fts_and_fallback(
    db: sqlite3.Connection, text: str, *, oldest: int
) -> list[PullSearchRow]:
    """Search ``pulls`` titles via ``pulls_fts`` first, falling back to bounded scalar ``LIKE``.

    Uses zero ``json_extract`` and zero Python UDFs: FTS5 handles word/prefix matches in
    native descending ``rowid`` order, and the fallback scans scalar ``pulls.title`` with
    escaped ``LIKE`` (plus ``length(CAST(title AS BLOB)) > length(title)`` for full
    Unicode casefolding such as ``ß`` <-> ``ss``) only when FTS5 yields fewer than
    ``_SEARCH_RESULT_LIMIT`` verified matches.
    """
    raw_terms = tuple(dict.fromkeys(text.split()))
    terms = tuple(dict.fromkeys(text.casefold().split()))
    want = _SEARCH_RESULT_LIMIT + 1

    fts_expr = _fts5_title_query(raw_terms)
    fts_rows: list[PullSearchRow] = []
    if fts_expr is not None:
        extra_clauses: list[str] = []
        extra_params: list[object] = []
        for term in terms:
            if (
                len(extra_clauses) < _SEARCH_MAX_LIKE_SQL_TERMS
                and term.isascii()
                and "\x00" not in term
                and not all(_is_fts_token_char(ch) for ch in term)
            ):
                extra_clauses.append(
                    "(p.title LIKE ? ESCAPE '\\' OR length(CAST(p.title AS BLOB)) > length(p.title))"
                )
                extra_params.append(_escape_like_pattern(term))
        extra_sql = (" AND " + " AND ".join(extra_clauses)) if extra_clauses else ""
        cursor = db.execute(
            "SELECT p.number, p.state, p.draft, p.merged_at IS NOT NULL, p.title "
            "FROM pulls_fts f JOIN pulls p ON p.number = f.rowid "
            f"WHERE pulls_fts MATCH ? AND f.rowid >= ?{extra_sql} "
            "ORDER BY f.rowid DESC LIMIT ?",
            (fts_expr, oldest, *extra_params, want),
        )
        for number, status, draft, merged, title in cursor:
            parsed = _search_row_from_scalars(number, status, draft, merged, title)
            if parsed is None:
                continue
            folded = parsed["title"].casefold()
            if all(term in folded for term in terms):
                fts_rows.append(parsed)
                if len(fts_rows) >= want:
                    break

    if len(fts_rows) >= _SEARCH_RESULT_LIMIT:
        return fts_rows

    # Bounded fallback on scalar pulls.title for mid-word substrings, punctuation-only
    # queries, or multi-character Unicode casefold expansions (e.g., "STRASSE" -> "Straße").
    ascii_like_terms = tuple(term for term in terms if term.isascii() and "\x00" not in term)[
        :_SEARCH_MAX_LIKE_SQL_TERMS
    ]
    has_nul = any("\x00" in term for term in terms)
    fallback_params: list[object] = [oldest]
    if has_nul:
        where_extra = ""
    elif ascii_like_terms:
        likes = " AND ".join("title LIKE ? ESCAPE '\\'" for _ in ascii_like_terms)
        where_extra = f" AND (({likes}) OR length(CAST(title AS BLOB)) > length(title))"
        fallback_params.extend(_escape_like_pattern(term) for term in ascii_like_terms)
    else:
        where_extra = " AND length(CAST(title AS BLOB)) > length(title)"

    fallback_rows: list[PullSearchRow] = []
    cursor = db.execute(
        "SELECT number, state, draft, merged_at IS NOT NULL, title "
        f"FROM pulls WHERE number >= ?{where_extra} ORDER BY number DESC",
        fallback_params,
    )
    for number, status, draft, merged, title in cursor:
        parsed = _search_row_from_scalars(number, status, draft, merged, title)
        if parsed is None:
            continue
        folded = parsed["title"].casefold()
        if all(term in folded for term in terms):
            fallback_rows.append(parsed)
            if len(fallback_rows) >= want:
                break
    return fallback_rows


def _search_title_legacy_body(
    db: sqlite3.Connection, text: str, *, scan_limit: int
) -> list[PullSearchRow]:
    """Read-only title scan for pre-v6 catalogs lacking scalar columns and ``pulls_fts``.

    Strictly read-only (safe on ``chmod 0o500`` caches), bounded to the newest
    *scan_limit* rows via ``SELECT body FROM pulls ORDER BY number DESC LIMIT ?``, and
    never invoked on ``version >= 6`` catalogs.
    """
    terms = tuple(dict.fromkeys(text.casefold().split()))
    want = _SEARCH_RESULT_LIMIT + 1
    matches: list[PullSearchRow] = []
    cursor = db.execute(
        "SELECT body FROM pulls ORDER BY number DESC LIMIT ?",
        (scan_limit,),
    )
    for (body,) in cursor:
        if not isinstance(body, str):
            continue
        try:
            row = _search_row_from_body(body)
        except ValueError:
            continue
        folded = row["title"].casefold()
        if all(term in folded for term in terms):
            matches.append(row)
            if len(matches) >= want:
                break
    return matches


def catalog_search_with_version(
    repository: ListedRepository | None, query: str
) -> tuple[PullSearchEnvelope, int | None]:
    """Read-only PR catalog search returning ``(envelope, user_version)``.

    On ``version < 6`` catalogs, runs a bounded read-only scan over ``pulls.body`` without
    mutating disk. On newer or unreadable catalogs, surfaces ``degraded`` without modifying
    the healthy envelope shape.
    """
    empty = PullSearchEnvelope(rows=[], complete=False, limited=False, truncated=False)
    if repository is None:
        return empty, None
    explicit = query.startswith("#")
    text = query[1:].strip() if explicit else query
    home_id = _home_identity(repository.home)
    lease_epoch = cache_use_epoch(repository.home)
    query_tag: tuple[object, ...] = ("search", repository.source, query, _SEARCH_TITLE_ROWS)

    def run(db: sqlite3.Connection) -> tuple[PullSearchEnvelope, int | None]:
        db.execute("BEGIN")
        state = _state(db, allow_previous=True)
        if state is None or state.source != repository.source:
            return empty, None
        version = db.execute("PRAGMA main.user_version").fetchone()[0]
        if type(version) is not int:
            raise CatalogUnusableError("unknown catalog schema")
        overlay_key: _OverlayEntryKey | None = None
        if version >= 6 and home_id is not None:
            overlay_key = (
                home_id[0],
                home_id[1],
                repository.slug,
                lease_epoch,
                state.epoch,
                state.revision,
                query_tag,
            )
            cached = _WARM_OVERLAY.get(overlay_key)
            if isinstance(cached, dict):
                return _copy_search_envelope(cached), version  # type: ignore[arg-type]

        complete = state.done["all"]
        limited = False
        rows: list[PullSearchRow]
        if text.isascii() and text.isdecimal():
            rows = [
                _search_row_from_body(body)
                for (body,) in _search_numbers(db, text, include_prefix=explicit)
            ]
        elif not text:
            rows = [
                _search_row_from_body(body)
                for (body,) in db.execute(
                    "SELECT body FROM pulls ORDER BY number DESC LIMIT ?",
                    (_SEARCH_RESULT_LIMIT + 1,),
                )
            ]
        elif version < 6:
            limited = state.cached["all"] > _SEARCH_TITLE_ROWS
            rows = _search_title_legacy_body(db, text, scan_limit=_SEARCH_TITLE_ROWS)
        else:
            limited = state.cached["all"] > _SEARCH_TITLE_ROWS
            oldest = 1
            if limited:
                cutoff = db.execute(
                    "SELECT number FROM pulls ORDER BY number DESC LIMIT 1 OFFSET ?",
                    (_SEARCH_TITLE_ROWS - 1,),
                ).fetchone()
                if cutoff is not None:
                    oldest = cutoff[0]
            rows = _search_title_fts_and_fallback(db, text, oldest=oldest)

        envelope: PullSearchEnvelope = {
            "rows": rows[:_SEARCH_RESULT_LIMIT],
            "complete": complete,
            "limited": limited,
            "truncated": len(rows) > _SEARCH_RESULT_LIMIT,
        }
        if overlay_key is not None:
            _WARM_OVERLAY.put(
                overlay_key,
                _copy_search_envelope(envelope),
                home_str=str(repository.home),
                row_count=len(envelope["rows"]),
            )
        return envelope, version

    try:
        return _read(repository.home, repository.slug, run, read_opcodes=_SEARCH_READ_OPCODES)
    except NewerCatalogError:
        return {**empty, "degraded": "newer_cache"}, None
    except (UnknownCatalogError, CatalogUnusableError):
        return {**empty, "degraded": "catalog_unusable"}, None
    except sqlite3.DatabaseError as exc:
        if _damaged(exc):
            return {**empty, "degraded": "catalog_unusable"}, None
        return empty, None
    except (FileNotFoundError, PrivateStorageError, OSError, sqlite3.Error, ValueError):
        return empty, None


def catalog_search(repository: ListedRepository | None, query: str) -> PullSearchEnvelope:
    """Read recent pulls or search local metadata across open and closed PRs."""
    return catalog_search_with_version(repository, query)[0]


@dataclass(frozen=True, slots=True)
class HeadPull:
    """One pull request of the repository itself, as the ref chooser's row shows it."""

    number: int
    title: str
    state: Literal["open", "draft", "merged", "closed"]
    head_ref: str


@dataclass(frozen=True, slots=True)
class CatalogHeads:
    """What :func:`catalog_heads` read.

    ``pulls`` are the newest first, ``None`` when the catalog is the revision the caller
    already holds. ``limited`` is whether the catalog held more rows than were looked
    through, so the oldest were not.
    """

    state: CatalogState | None
    pulls: tuple[HeadPull, ...] | None
    limited: bool


def catalog_heads(
    repository: ListedRepository, *, known: tuple[str, int] | None = None
) -> CatalogHeads:
    """The cached pull requests whose head is a branch of *repository* itself.

    A pull request from a fork, or from a fork that was deleted, is left out: its branch is
    not one of the repository's. Only the newest ``_HEADS_SCAN_ROWS`` rows are looked
    through using the ``pulls_head_repo_number`` index (or a bounded read-only ``pulls.body``
    scan on pre-v6 catalogs). *known* is the ``(epoch, revision)`` of the catalog the caller
    holds the answer for: the pull requests are then not read again. Reads the cache alone,
    bounded; a catalog that cannot be read answers as an absent one.
    """

    absent = CatalogHeads(None, (), False)
    name = f"{repository.owner}/{repository.repo}"
    home_id = _home_identity(repository.home)
    lease_epoch = cache_use_epoch(repository.home)
    query_tag: tuple[object, ...] = ("heads", repository.source, name.casefold(), _HEADS_SCAN_ROWS)

    def query(
        db: sqlite3.Connection,
    ) -> tuple[
        CatalogState | None,
        bool,
        list[tuple[object, ...]] | None,
        list[tuple[object, ...]] | None,
        CatalogHeads | None,
        _OverlayEntryKey | None,
    ]:
        db.execute("BEGIN")
        state = _state(db, allow_previous=True)
        if state is None or state.source != repository.source:
            return None, False, None, None, None, None
        version = db.execute("PRAGMA main.user_version").fetchone()[0]
        if type(version) is not int:
            return None, False, None, None, None, None
        limited = state.cached["all"] > _HEADS_SCAN_ROWS
        if known == (state.epoch, state.revision):
            return state, limited, None, None, None, None
        overlay_key: _OverlayEntryKey | None = None
        if version >= 6 and home_id is not None:
            overlay_key = (
                home_id[0],
                home_id[1],
                repository.slug,
                lease_epoch,
                state.epoch,
                state.revision,
                query_tag,
            )
            cached = _WARM_OVERLAY.get(overlay_key)
            if isinstance(cached, CatalogHeads):
                return state, limited, None, None, cached, overlay_key
        if version < 6:
            legacy_bodies = db.execute(
                "SELECT body FROM pulls ORDER BY number DESC LIMIT ?",
                (_HEADS_SCAN_ROWS,),
            ).fetchall()
            return state, limited, None, legacy_bodies, None, None
        oldest = 1
        if limited:
            cutoff = db.execute(
                "SELECT number FROM pulls ORDER BY number DESC LIMIT 1 OFFSET ?",
                (_HEADS_SCAN_ROWS - 1,),
            ).fetchone()
            if cutoff is not None:
                oldest = cutoff[0]
        # Fetch all matching rows inside the short snapshot via pulls_head_repo_number and
        # build HeadPull objects after releasing the read transaction so WAL checkpointing
        # is never pinned by Python work.
        found = db.execute(
            "SELECT number, state, draft, merged_at IS NOT NULL, title, head_ref "
            "FROM pulls WHERE head_repository = ? COLLATE NOCASE AND number >= ? "
            "ORDER BY number DESC",
            (name, oldest),
        ).fetchall()
        return state, limited, found, None, None, overlay_key

    try:
        state, limited, found, legacy_bodies, cached_heads, overlay_key = _read(
            repository.home, repository.slug, query, read_opcodes=_HEADS_READ_OPCODES
        )
    except (FileNotFoundError, PrivateStorageError, OSError, sqlite3.Error, ValueError):
        return absent
    if state is None:
        return absent
    if cached_heads is not None:
        return cached_heads
    if found is None and legacy_bodies is None:
        return CatalogHeads(state, None, limited)
    pulls: list[HeadPull] = []
    if legacy_bodies is not None:
        target_cf = name.casefold()
        for (body,) in legacy_bodies:
            if not isinstance(body, str):
                continue
            try:
                row = PullListRow.model_validate_json(body)
            except ValueError:
                continue
            if (
                row.head_repository is None
                or row.head_repository.casefold() != target_cf
                or not row.head_ref
            ):
                continue
            shown = derive_pull_request_state(
                state=row.state, draft=row.draft, merged_at=row.merged_at
            )
            pulls.append(HeadPull(row.number, row.title, shown, row.head_ref))
    else:
        assert found is not None
        for number, status, draft, merged, title, head_ref in found:
            if (
                not isinstance(number, int)
                or status not in ("open", "closed")
                or not isinstance(title, str)
                or not isinstance(head_ref, str)
                or not head_ref
            ):
                continue
            shown = derive_pull_request_state(state=status, draft=bool(draft), merged=bool(merged))
            pulls.append(HeadPull(number, title, shown, head_ref))
    result = CatalogHeads(state, tuple(pulls), limited)
    if overlay_key is not None:
        _WARM_OVERLAY.put(
            overlay_key,
            result,
            home_str=str(repository.home),
            row_count=len(pulls),
        )
    return result


@dataclass(frozen=True, slots=True)
class CatalogMember:
    updated_at: str
    fingerprint: bytes


def select_catalog_members(
    db: sqlite3.Connection, name: PullListName, numbers: tuple[int, ...]
) -> tuple[CatalogState | None, dict[int, CatalogMember]]:
    """Fingerprint *numbers* inside an already-open transaction."""
    state = _state(db, allow_previous=True)
    placeholders = ",".join("?" for _ in numbers)
    # NOT INDEXED still uses the INTEGER PRIMARY KEY. A state index could
    # otherwise make SQLite walk the entire state for these few numbers.
    sql = f"SELECT number,updated_at,body FROM pulls NOT INDEXED WHERE number IN ({placeholders})"
    values: tuple[int | str, ...] = numbers
    if name != "all":
        sql += " AND state = ?"
        values = (*numbers, name)
    members: dict[int, CatalogMember] = {}
    for number, stamp, summary in db.execute(sql, values):
        if not isinstance(stamp, str) or not isinstance(summary, str):
            return None, {}
        parse_stamp(stamp)
        members[number] = CatalogMember(stamp, hashlib.sha256(summary.encode()).digest())
    return state, members


def catalog_members(
    home: Path, slug: str, name: PullListName, numbers: tuple[int, ...]
) -> tuple[CatalogState | None, dict[int, CatalogMember]]:
    """Fingerprint the bounded summaries found by number in one checkpoint snapshot."""
    if not numbers or len(numbers) > MAX_CATALOG_MEMBERS or name not in PULL_LIST_NAMES:
        raise ValueError("invalid catalog membership request")

    def query(db: sqlite3.Connection) -> tuple[CatalogState | None, dict[int, CatalogMember]]:
        db.execute("BEGIN")
        return select_catalog_members(db, name, numbers)

    try:
        return _read(home, slug, query)
    except (FileNotFoundError, PrivateStorageError, OSError, sqlite3.Error, ValueError):
        return None, {}


def catalog_rows(
    repository: ListedRepository, reader: str, numbers: tuple[int, ...]
) -> dict[int, PullListRow]:
    """Read one indexed batch of rows, using the catalog's existing window bound."""
    if not numbers or len(numbers) > MAX_WINDOW:
        raise ValueError("invalid catalog row request")

    def query(db: sqlite3.Connection) -> dict[int, PullListRow]:
        db.execute("BEGIN")
        state = _state(db, allow_previous=True)
        if state is None or (state.source, state.reader) != (repository.source, reader):
            return {}
        placeholders = ",".join("?" for _ in numbers)
        rows = db.execute(
            f"SELECT number,body FROM pulls WHERE number IN ({placeholders})", numbers
        )
        found: dict[int, PullListRow] = {}
        for number, body in rows:
            row = PullListRow.model_validate_json(body)
            if row.number != number:
                return {}
            found[number] = row
        return found

    try:
        return _read(repository.home, repository.slug, query)
    except (FileNotFoundError, PrivateStorageError, OSError, sqlite3.Error, ValueError):
        return {}


def catalog_member(
    home: Path, slug: str, number: int
) -> tuple[CatalogState | None, PullListRow | None]:
    """The checkpoint and one number's row, read in one transaction. Blocking and bounded.

    A record is checked against both together, so a scan that publishes between two reads
    cannot pair one scan's row with another's time. Every ``GET pull`` reads it: on the
    fixture's 102-row catalog it took a median 1.09 ms and at most 1.94 ms in 200 runs,
    at a load average of 23 (2026-11-11), half of reading the two apart.
    """

    def query(db: sqlite3.Connection) -> tuple[CatalogState | None, PullListRow | None]:
        db.execute("BEGIN")
        state = _state(db, allow_previous=True)
        row = db.execute("SELECT body FROM pulls WHERE number=?", (number,)).fetchone()
        return state, PullListRow.model_validate_json(row[0]) if row else None

    try:
        return _read(home, slug, query)
    except (FileNotFoundError, PrivateStorageError, OSError, sqlite3.Error, ValueError):
        return None, None


def catalog_row(home: Path, slug: str, number: int) -> PullListRow | None:
    def query(db: sqlite3.Connection) -> PullListRow | None:
        db.execute("BEGIN")
        _state(db)
        row = db.execute("SELECT body FROM pulls WHERE number=?", (number,)).fetchone()
        return PullListRow.model_validate_json(row[0]) if row else None

    try:
        return _read(home, slug, query)
    except (FileNotFoundError, PrivateStorageError, OSError, sqlite3.Error, ValueError):
        return None


def _bear(home: Path, slug: str) -> None:
    """Carry what an earlier version kept into a store about to be written. Blocking.

    A store that has never held anything is born from an earlier version's catalog
    before a write creates anything of it: the empty catalog a write would create makes
    the store born with nothing. A carry that cannot be made now raises, so the write
    fails, creates nothing, and leaves the store unborn.
    """

    _born(home, slug, wait_s=lambda: DIR_LOCK_TIMEOUT_S, creating=True)


def _initialize_path(home: Path, slug: str) -> None:
    _bear(home, slug)
    ensure_pulls_directory(home, slug)
    if not private_directory_is_writable(home, source_pulls_directory(slug)):
        raise PermissionError(errno.EACCES, os.strerror(errno.EACCES))
    # Publish a complete initialized database atomically under DirLock if absent or empty,
    # never opening or closing raw FDs when the catalog already exists.
    LOCAL_SQLITE_POOL.ensure_initialized(home, _relative(slug), _empty_catalog)


def _born(home: Path, slug: str, *, wait_s: Callable[[], float], creating: bool) -> bool:
    """Let this build's store be born, and say whether it has a catalog to read now.

    :func:`~.provider_seed.ensure_born` with what a catalog is: which one this build can
    carry, how a whole copy of it is made, and how the copy is brought to this build's
    schema.
    """

    return provider_seed.ensure_born(
        home,
        slug,
        look=_look_at_candidate,
        stage=_stage_candidate,
        prepare=_prepare_candidate,
        wait_s=wait_s,
        creating=creating,
    )


# What reading or upgrading a catalog another version keeps raises that is a judgment of
# it: this build does not carry that catalog. Damage SQLite reports is one more
# (:func:`_damaged`). Anything else says nothing about what the catalog holds, so it is
# no reason to go on without it: the store stays unborn
# (:func:`~.provider_seed.ensure_born`).
_NOT_CARRIED: Final = (
    FileNotFoundError,
    NewerCatalogError,
    UnknownCatalogError,
    CatalogUnusableError,
    NotSqliteDatabaseError,
    EmptyDatabaseError,
    CopyTooLargeError,
    PrivateStorageError,
    ValidationError,
)
_NO_ROOM: Final = frozenset({errno.ENOSPC, errno.EDQUOT})


def _candidate_busy(exc: sqlite3.Error | OSError) -> provider_seed.CarryDeferredError | None:
    """*exc*, met while a candidate and nothing else was being read, as why the carry waits.

    The candidate's owner is writing it or holds it locked, a journal lies beside it
    that cannot be rolled back in a copy, or its files cannot be opened or read: each is
    :class:`~.provider_seed.CandidateBusyError`, which counts against the candidate while
    its files stay as they are, unless the read's wait was over when it came. Three are
    conditions of this process and count against nothing. No memory is ``None``, for
    the caller to raise as it is. No room is a plain
    :class:`~.provider_seed.CarryDeferredError`. A read that waited its time for another
    thread of this process to be done with the candidate
    (:class:`~metabrowser.cache.local_sqlite.ReadTurnError`) is a
    :class:`~.provider_seed.CarryWaitsError`: a copy being made of a large catalog holds
    its turn that long, the candidate is as good as it was, and the wait ends by itself.

    The reason given is a sentence of this module's. It reaches a reader in a refresh's
    message, and the exception's text can name a file below the home, so the exception
    is the caller's cause and no part of the sentence.
    """

    if isinstance(exc, ReadTurnError):
        return provider_seed.CarryWaitsError(
            errno.EAGAIN,
            "what an earlier version saved is still being read and cannot be carried over yet",
        )
    if isinstance(exc, sqlite3.Error):
        code: object = getattr(exc, "sqlite_errorcode", None)
        primary = code & 0xFF if type(code) is int else None
        if primary == sqlite3.SQLITE_NOMEM:
            return None
        if primary == sqlite3.SQLITE_FULL:
            return _no_room(exc)
    elif exc.errno == errno.ENOMEM:
        return None
    return provider_seed.CandidateBusyError(
        errno.EAGAIN, "what an earlier version saved is in use and cannot be carried over yet"
    )


def _no_room(exc: sqlite3.Error | OSError) -> provider_seed.CarryDeferredError | None:
    """*exc* as no room on this build's disk for the copy, or ``None`` for any other.

    A condition of this build's store and not of any candidate, so it never counts
    against one.
    """

    if isinstance(exc, sqlite3.Error):
        code: object = getattr(exc, "sqlite_errorcode", None)
        full = type(code) is int and code & 0xFF == sqlite3.SQLITE_FULL
    else:
        full = exc.errno in _NO_ROOM
    if not full:
        return None
    return provider_seed.CarryDeferredError(
        errno.EAGAIN, "this disk has no room to carry over what an earlier version saved"
    )


def _fetched(state: CatalogState | None) -> provider_seed.Carriable:
    return provider_seed.Carriable(parse_stamp(state.fetched_at) if state is not None else None)


def _look_at_candidate(
    home: Path, relative: str, until: float
) -> provider_seed.Carriable | provider_seed.Unread | None:
    """Whether this build can carry the catalog at *relative*, and when its list was fetched.

    It is read where it stands and as this build reads its own: the header refuses a
    newer version before anything is opened, and :func:`_state` admits only a schema this
    build has or upgrades, with a checkpoint it reads. ``None`` for any other, which is
    left as it is. :data:`~.provider_seed.UNREAD` for one whose log no connection reads
    in place, the state a stopped server leaves, and for one whose writer died inside a
    transaction and left its journal: it is read from its copy
    (:func:`_stage_candidate`), never from one in the temporary folder, so nothing but
    the candidate is touched here and a failure is the candidate's alone
    (:func:`_candidate_busy`). The look waits until *until* for another thread of this
    process to be done with the candidate (:func:`~.provider_seed.ensure_born`).
    """

    try:
        state = _read_at(
            home,
            relative,
            lambda db: _state(db, allow_previous=True),
            private_copy=False,
            turn_until=until,
        )
    except UnownedLogError:
        return provider_seed.UNREAD
    except _NOT_CARRIED:
        return None
    except (sqlite3.Error, OSError) as exc:
        if isinstance(exc, sqlite3.Error) and _damaged(exc):
            return None
        deferred = _candidate_busy(exc)
        if deferred is None:
            raise
        raise deferred from exc
    return _fetched(state)


def _look_where_it_stands(home: Path, relative: str) -> provider_seed.Carriable | None:
    """Whether a read can answer from the catalog at *relative*, and when its list was fetched.

    For :func:`~.provider_seed.stand_in`: what a read of this build's own catalog admits,
    a schema it reads without upgrading, through the read every catalog gets. A log
    nobody owns, which is how a stopped server leaves its store, is read where it stands
    and nothing is written beside it or copied; only one with no index file beside it
    is read from a private copy. ``None`` for a catalog this build does not read so.
    What says nothing about the catalog is raised, a directory that is not private
    among it: the same read may pass once the reader has put that right.
    """

    try:
        return _fetched(_read_at(home, relative, _state, in_place=True))
    except PrivateStorageError:
        raise
    except (*_NOT_CARRIED, OversizedUnrecoveredWalError):
        return None
    except sqlite3.Error as exc:
        if _damaged(exc):
            return None
        raise


def _stage_candidate(
    home: Path, candidate: provider_seed.Candidate, staged: str, until: float
) -> provider_seed.Carriable | None:
    """Write the catalog *candidate* names to the file *staged*, as it stands, and say what it is.

    The pool makes the copy
    (:meth:`~metabrowser.cache.local_sqlite.LocalSqlitePool.copy_database`). A catalog a
    connection reads in place is admitted inside that read and its pages copied by
    SQLite's backup, which runs none of its SQL and writes nothing beside it. One whose
    log no connection reads in place is copied as its files, the main file and the log,
    into this build's store, where opening the copy recovers it as its owner's next
    start would have: a stopped server leaves every catalog it wrote so, and a catalog
    past what one request may copy was otherwise never carried. One whose writer died
    inside a transaction is copied with its journal, which the same opening rolls back:
    the releases before write-ahead logs left a catalog so when they were killed in a
    write. Either way the copy is then given a rollback journal, which folds a log into
    it and leaves the file alone the whole database, and what
    :func:`_look_at_candidate` would say of the candidate is read from the copy.

    ``None`` for a candidate that turns out not to be one this build keeps; the copy is
    the caller's to remove. The pool says whose a failure of the copy is. One of
    reading the candidate is raised as :func:`_candidate_busy` has it. One of writing
    the copy is this build's own: :class:`~.provider_seed.CarryDeferredError` when the
    disk has no room, and any other as it is. The copy waits until *until* for another
    thread of this process to be done with the candidate.
    """

    target = home / staged
    try:
        LOCAL_SQLITE_POOL.copy_database(
            home,
            candidate.catalog,
            staged,
            max_bytes=provider_seed.SEED_CATALOG_MAX_BYTES,
            admit=lambda db: _state(db, allow_previous=True),
            value_max_bytes=_CATALOG_VALUE_MAX_BYTES,
            cache_kib=_CATALOG_CACHE_KIB,
            inspect_header=_inspect_catalog_header,
            turn_until=until,
        )
    except _NOT_CARRIED:
        return None
    except CopyTargetError as exc:
        deferred = _no_room(exc)
        if deferred is None:
            raise
        raise deferred from exc
    except (sqlite3.Error, OSError) as exc:
        if isinstance(exc, sqlite3.Error) and _damaged(exc):
            return None
        deferred = _candidate_busy(exc)
        if deferred is None:
            raise
        raise deferred from exc
    try:
        with contextlib.closing(
            sqlite3.connect(target, isolation_level=None, cached_statements=0)
        ) as copied:
            sqlite_access.apply_settings(
                copied, value_max_bytes=_CATALOG_VALUE_MAX_BYTES, cache_kib=_CATALOG_CACHE_KIB
            )
            if copied.execute("PRAGMA journal_mode = DELETE").fetchone()[0] != "delete":
                return None
            state = _state(copied, allow_previous=True)
    except _NOT_CARRIED:
        return None
    except sqlite3.Error as exc:
        if _damaged(exc):
            return None
        deferred = _no_room(exc)
        if deferred is None:
            raise
        raise deferred from exc
    return _fetched(state)


def _prepare_candidate(
    home: Path, slug: str, candidate: provider_seed.Candidate, staged: str
) -> bool:
    """Make the copy of *candidate* in the file *staged* this build's own.

    The copy is upgraded and checked (:func:`_prepare_carried`), and the payloads it
    points at are brought into this build's blob directory (:func:`_carry_payloads`), in
    one transaction on a connection of its own, under the settings every catalog
    connection has and with a rollback journal, so the file alone is the whole database
    once it commits, and no pointer in it names a payload that is not here.

    False for a copy that turns out not to be one this build keeps; it is the caller's
    to remove. Every failure here is of this build's own store, since the candidate's
    catalog is no longer read: :class:`~.provider_seed.CarryDeferredError` when this
    disk has no room, and any other as it is.
    """

    try:
        with contextlib.closing(
            sqlite3.connect(home / staged, isolation_level=None, cached_statements=0)
        ) as copied:
            sqlite_access.apply_settings(
                copied, value_max_bytes=_CATALOG_VALUE_MAX_BYTES, cache_kib=_CATALOG_CACHE_KIB
            )
            if copied.execute("PRAGMA journal_mode = DELETE").fetchone()[0] != "delete":
                return False
            copied.execute("PRAGMA synchronous = FULL")
            copied.execute("PRAGMA temp_store = MEMORY")
            copied.execute("BEGIN IMMEDIATE")
            try:
                try:
                    _prepare_carried(copied)
                except _NOT_CARRIED:
                    copied.execute("ROLLBACK")
                    return False
                _carry_payloads(copied, home, slug, candidate)
            except BaseException:
                if copied.in_transaction:
                    copied.execute("ROLLBACK")
                raise
            copied.execute("COMMIT")
    except sqlite3.Error as exc:
        if _damaged(exc):
            return False
        deferred = _no_room(exc)
        if deferred is None:
            raise
        raise deferred from exc
    except OSError as exc:
        deferred = _no_room(exc)
        if deferred is None:
            raise
        raise deferred from exc
    return True


def _prepare_carried(db: sqlite3.Connection) -> None:
    """Make a copied catalog this build's own, inside its write transaction, or refuse it.

    The same steps a catalog found in place takes: admit it, bring an earlier schema to
    this one, and keep its checkpoint as this release writes one (:func:`upgrade_catalog`).
    Then what only a carried catalog needs. It must now be exactly this build's schema,
    because nothing else ever stands in this build's store. And every list row and
    status must be one this build's models read, because a build with another format id
    may differ in a model without having declared it.
    """

    state = _state(db, allow_previous=True)
    if _upgrade(db) and state is not None:
        db.execute("UPDATE checkpoint SET value=? WHERE id=1", (state.model_dump_json(),))
    _state(db)
    if db.execute("PRAGMA main.user_version").fetchone()[0] != CATALOG_SCHEMA:
        raise CatalogUnusableError("the carried catalog is not this build's schema")
    for (body,) in db.execute("SELECT body FROM pulls"):
        PullListRow.model_validate_json(body)
    for (body,) in db.execute("SELECT body FROM pull_status"):
        PullStatus.model_validate_json(body)
    issue_checkpoint = db.execute(
        "SELECT body FROM repo_ops WHERE key = 'issue_checkpoint'"
    ).fetchone()
    has_issues = db.execute("SELECT 1 FROM issues LIMIT 1").fetchone() is not None
    if issue_checkpoint is not None or has_issues:
        from metabrowser.builtin_plugins.github.issue_catalog import IssueCatalogState
        from metabrowser.builtin_plugins.github.issue_list import IssueListRow

        if issue_checkpoint is not None:
            IssueCatalogState.model_validate_json(issue_checkpoint[0])
        for (body,) in db.execute("SELECT body FROM issues"):
            IssueListRow.model_validate_json(body)


def _pointers_in_turn(db: sqlite3.Connection) -> list[tuple[object, object]]:
    """The digest and size of each pointer whose payload is carried, in the order carried.

    Kinds of payload take turns, each giving the one it observed most recently, so no
    kind takes the place of another. What a repository has one of (its labels, its
    stacks, its list of releases) is carried however many payloads of pull requests were
    observed after it, and a pull request's record, changed files, and timeline are
    carried to the same depth, where the most recent of all kinds together would be
    whichever kind a refresh last wrote in bulk.

    One bounded query for each kind: between them they read the table once.
    """

    limit = provider_seed.SEED_BLOBS_MAX
    kinds = db.execute(
        "SELECT DISTINCT kind FROM blob_meta ORDER BY kind LIMIT ?", (limit,)
    ).fetchall()
    newest: list[list[tuple[object, object]]] = [
        db.execute(
            "SELECT blob_sha256, byte_size FROM blob_meta WHERE kind = ? "
            "ORDER BY observed_at DESC, entity_key LIMIT ?",
            (kind, limit),
        ).fetchall()
        for (kind,) in kinds
    ]
    in_turn = (pointer for turn in zip_longest(*newest) for pointer in turn if pointer is not None)
    return list(islice(in_turn, limit))


def _carry_payloads(
    db: sqlite3.Connection, home: Path, slug: str, candidate: provider_seed.Candidate
) -> None:
    """Bring the payloads a copied catalog points at into this build's blob directory.

    In the order of :func:`_pointers_in_turn`, up to
    :data:`~.provider_seed.SEED_BLOBS_MAX` pointers and
    :data:`~.provider_seed.SEED_BLOB_BYTES_MAX` bytes, each verified against the digest
    its pointer names (:func:`~metabrowser.cache.provider_blobs.carry_blobs`). A payload
    with more bytes than are left is passed over for the ones after it that fit. Every
    other pointer is removed in this transaction, so the payload it named reads as one
    never fetched, which every reader of a payload already answers, and is fetched
    again when it is next wanted.
    """

    wanted: dict[str, int] = {}
    total = 0
    for digest, byte_size in _pointers_in_turn(db):
        if type(digest) is not str or type(byte_size) is not int or byte_size < 0:
            continue  # nothing this build wrote: a size below nothing would lower the sum
        if digest in wanted:
            continue
        if total + byte_size > provider_seed.SEED_BLOB_BYTES_MAX:
            continue  # this one has no room left, and a smaller one after it may
        wanted[digest] = byte_size
        total += byte_size
    arrived = (
        carry_blobs(home, candidate.blobs, source_pulls_blobs(slug), wanted.items())
        if wanted
        else set[str]()
    )
    db.execute("CREATE TEMP TABLE carried_blobs(blob_sha256 TEXT PRIMARY KEY) WITHOUT ROWID")
    db.executemany(
        "INSERT INTO carried_blobs VALUES (?)", ((digest,) for digest in sorted(arrived))
    )
    db.execute(
        "DELETE FROM blob_meta WHERE blob_sha256 NOT IN (SELECT blob_sha256 FROM carried_blobs)"
    )
    db.execute("DROP TABLE carried_blobs")


def _initialize(repository: ListedRepository) -> None:
    _initialize_path(repository.home, repository.slug)


def _empty_catalog() -> bytes:
    with sqlite3.connect(":memory:") as db:
        db.executescript(";".join(_ddl(_SCHEMA)) + f";PRAGMA user_version={CATALOG_SCHEMA};")
        return db.serialize()


def catalog_shape() -> tuple[tuple[str, str, str, str | None], ...]:
    """Every ``sqlite_schema`` row of this release's catalog, as admission compares them.

    An input of the provider format's id (:mod:`.provider_format`): two builds whose rows
    differ keep their catalogs in different stores.
    """
    return _SCHEMA


def _replace_path(home: Path, slug: str) -> None:
    """Publish an empty catalog over one SQLite cannot read, under maintenance DirLock.

    Closes pooled connections, and removes the old file and then its sidecars before the
    new file takes the name: SQLite would apply a journal or WAL left beside the old file
    to the new one. The old file is removed, not written, so none of its SQL runs.
    """
    _WARM_OVERLAY.clear_source(home, slug)
    LOCAL_SQLITE_POOL.replace_database(home, _relative(slug), _empty_catalog)


def _replacing_damage[T](home: Path, slug: str, label: str, write: Callable[[], T]) -> T:
    """Run a writer's transaction, replacing the catalog once if SQLite cannot read it.

    A catalog that is no database, is empty, or is damaged (:class:`CatalogDamagedError`)
    is replaced with an empty one and logged, and *write* runs again. Any other catalog
    this release cannot use is a database SQLite reads, of a shape or with a checkpoint
    this format does not have. It is left as it is and the writer hears
    :class:`UnknownCatalogError`, as for a catalog whose versions cannot be read: only
    the reader clearing the cache removes it. *label* names the repository in the log.

    If another program makes a file at the catalog's name while it is replaced
    (:class:`~metabrowser.cache.local_sqlite.NameTakenError`), that is logged and raised,
    and *write* is not run in that file. It is an ``OSError``, which the writer's caller
    answers as ``cache_unwritable`` with the command that clears the cache.
    """
    try:
        try:
            return write()
        except CatalogDamagedError as exc:
            log.warning(
                "replacing the pull-request catalog of %s, which SQLite cannot read "
                "(%s); its list is fetched again",
                label,
                failure_line(exc),
            )
            try:
                _replace_path(home, slug)
            except NameTakenError as taken:
                log.warning(
                    "the pull-request catalog of %s was not replaced (%s), so the write "
                    "was not made",
                    label,
                    failure_line(taken),
                )
                raise
            return write()
    except CatalogDamagedError:
        raise
    except CatalogUnusableError as exc:
        raise UnknownCatalogError(str(exc)) from exc


# ── Operational tables (``pull_ops`` / ``repo_ops``) and ``ProviderBlobStore`` ──


type OpStamp = tuple[int, str]


@dataclass(frozen=True, slots=True)
class OpRow:
    """One row from ``pull_ops`` or ``repo_ops``, strictly decoupled from ``checkpoint``."""

    version: int
    updated_at: str
    body: str

    @property
    def stamp(self) -> OpStamp:
        """Monotonic version paired with microsecond UTC timestamp (safe across cache clears)."""
        return (self.version, self.updated_at)


def _op_updated_at() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def catalog_write_tx[T](
    home: Path,
    slug: str,
    fn: Callable[[sqlite3.Connection], T],
    *,
    source_label: str | None = None,
) -> T:
    """Run *fn* inside a v5 ``BEGIN IMMEDIATE`` transaction on ``catalog.sqlite3``.

    Verifies that *slug* names a published source, initializes an absent catalog,
    upgrades v1/v3/v4 catalogs in place (sweeping superseded legacy JSON files after
    ``COMMIT``), replaces a catalog SQLite cannot read once under maintenance
    :class:`DirLock` (:func:`_replacing_damage`), and leaves every other catalog this
    release cannot use completely untouched, raising :class:`NewerCatalogError` or
    :class:`UnknownCatalogError`.
    """
    source = home / f"sources/{slug}/source.yml"
    if not source.is_file() or source.is_symlink():
        raise FileNotFoundError("no source is published under this slug")
    _initialize_path(home, slug)

    def run_once() -> tuple[T, bool]:
        def apply(db: sqlite3.Connection) -> tuple[T, bool]:
            classified = False
            try:
                upgraded = _upgrade(db)
                _state(db)
                classified = True
                return fn(db), upgraded
            except sqlite3.DatabaseError as exc:
                if not _damaged(exc):
                    raise
                if not classified:
                    raise UnknownCatalogError(_DAMAGED_VERSIONS) from exc
                raise CatalogDamagedError("the catalog is damaged") from exc

        return _write_tx(home, slug, apply)

    result, upgraded = _replacing_damage(home, slug, source_label or slug, run_once)
    if upgraded:
        _finish_upgrade(home, slug)
    return result


def _read_v5_strict[T](
    home: Path, slug: str, fn: Callable[[sqlite3.Connection], T], *, read_opcodes: int = 100_000
) -> T:
    """Run *fn* read-only on a v5+ catalog; raise ``FileNotFoundError`` if absent or ``< v5``."""

    def query(db: sqlite3.Connection) -> T:
        db.execute("BEGIN")
        _state(db, allow_previous=True)
        version = db.execute("PRAGMA main.user_version").fetchone()[0]
        if type(version) is not int or version < 5:
            raise FileNotFoundError("the catalog has not upgraded to operational tables yet")
        return fn(db)

    return _read(home, slug, query, read_opcodes=read_opcodes)


def catalog_read_v5[T](
    home: Path,
    slug: str,
    fn: Callable[[sqlite3.Connection], T],
    *,
    default: T,
    strict: bool = False,
    read_opcodes: int = 100_000,
) -> T:
    """Run *fn* read-only on v5 tables with zero disk mutations; return *default* if absent."""
    try:
        return _read_v5_strict(home, slug, fn, read_opcodes=read_opcodes)
    except FileNotFoundError:
        return default
    except (PrivateStorageError, OSError, sqlite3.Error, ValueError):
        if strict:
            raise
        return default


def _read_v7_strict[T](
    home: Path, slug: str, fn: Callable[[sqlite3.Connection], T], *, read_opcodes: int = 100_000
) -> T:
    """Run *fn* read-only on a v7+ catalog; raise ``FileNotFoundError`` if absent or ``< v7``."""

    def query(db: sqlite3.Connection) -> T:
        db.execute("BEGIN")
        _state(db, allow_previous=True)
        version = db.execute("PRAGMA main.user_version").fetchone()[0]
        if type(version) is not int or version < 7:
            raise FileNotFoundError("the catalog has not upgraded to repository metadata yet")
        return fn(db)

    return _read(home, slug, query, read_opcodes=read_opcodes)


def catalog_read_v7[T](
    home: Path,
    slug: str,
    fn: Callable[[sqlite3.Connection], T],
    *,
    default: T,
    strict: bool = False,
    read_opcodes: int = 100_000,
) -> T:
    """Run *fn* read-only on v7 tables with zero disk mutations; return *default* if absent."""
    try:
        return _read_v7_strict(home, slug, fn, read_opcodes=read_opcodes)
    except FileNotFoundError:
        return default
    except (PrivateStorageError, OSError, sqlite3.Error, ValueError):
        if strict:
            raise
        return default


def _read_v9_strict[T](
    home: Path, slug: str, fn: Callable[[sqlite3.Connection], T], *, read_opcodes: int = 100_000
) -> T:
    """Run *fn* read-only on a v9+ catalog; raise ``FileNotFoundError`` if absent or ``< v9``."""

    def query(db: sqlite3.Connection) -> T:
        db.execute("BEGIN")
        _state(db, allow_previous=True)
        version = db.execute("PRAGMA main.user_version").fetchone()[0]
        if type(version) is not int or version < 9:
            raise FileNotFoundError("the catalog has not upgraded to issues tables yet")
        return fn(db)

    return _read(home, slug, query, read_opcodes=read_opcodes)


def catalog_read_v9[T](
    home: Path,
    slug: str,
    fn: Callable[[sqlite3.Connection], T],
    *,
    default: T,
    strict: bool = False,
    read_opcodes: int = 100_000,
) -> T:
    """Run *fn* read-only on v9 tables with zero disk mutations; return *default* if absent."""
    try:
        return _read_v9_strict(home, slug, fn, read_opcodes=read_opcodes)
    except FileNotFoundError:
        return default
    except (PrivateStorageError, OSError, sqlite3.Error, ValueError):
        if strict:
            raise
        return default


def catalog_read_snapshot[T](
    home: Path,
    slug: str,
    fn: Callable[[sqlite3.Connection, int, CatalogState | None], T],
    *,
    default: T,
    strict: bool = False,
    read_opcodes: int = 100_000,
) -> T:
    """Run *fn(db, user_version, state)* inside one read-only snapshot with zero disk writes."""

    def query(db: sqlite3.Connection) -> T:
        db.execute("BEGIN")
        state = _state(db, allow_previous=True)
        version = db.execute("PRAGMA main.user_version").fetchone()[0]
        if type(version) is not int:
            raise CatalogUnusableError("unknown catalog schema")
        return fn(db, version, state)

    try:
        return _read(home, slug, query, read_opcodes=read_opcodes)
    except FileNotFoundError:
        return default
    except (PrivateStorageError, OSError, sqlite3.Error, ValueError):
        if strict:
            raise
        return default


def _row_to_op(row: tuple[object, ...] | None) -> OpRow | None:
    if row is None:
        return None
    version, updated_at, body = row
    if type(version) is not int or not isinstance(updated_at, str) or not isinstance(body, str):
        return None
    return OpRow(version=version, updated_at=updated_at, body=body)


def select_pull_op(db: sqlite3.Connection, kind: str, number: int) -> OpRow | None:
    """Read one ``pull_ops`` row inside an open transaction."""
    row = db.execute(
        "SELECT version, updated_at, body FROM pull_ops WHERE kind = ? AND number = ?",
        (kind, number),
    ).fetchone()
    return _row_to_op(row)


def upsert_pull_op(
    db: sqlite3.Connection, kind: str, number: int, body: str, *, updated_at: str | None = None
) -> OpRow:
    """Upsert one ``pull_ops`` row inside ``BEGIN IMMEDIATE``, incrementing ``version``."""
    stamp = _op_updated_at() if updated_at is None else updated_at
    row = db.execute(
        "INSERT INTO pull_ops(kind, number, version, updated_at, body) VALUES(?, ?, 1, ?, ?) "
        "ON CONFLICT(kind, number) DO UPDATE SET "
        "version = pull_ops.version + 1, updated_at = excluded.updated_at, body = excluded.body "
        "RETURNING version, updated_at, body",
        (kind, number, stamp, body),
    ).fetchone()
    return OpRow(version=int(row[0]), updated_at=str(row[1]), body=str(row[2]))


def read_pull_op(
    home: Path, slug: str, kind: str, number: int, *, strict: bool = False
) -> OpRow | None:
    """Read one ``pull_ops`` row with zero filesystem side effects."""
    return catalog_read_v5(
        home, slug, lambda db: select_pull_op(db, kind, number), default=None, strict=strict
    )


def read_pull_op_stamp(home: Path, slug: str, kind: str, number: int) -> OpStamp | None:
    """Read ``(version, updated_at)`` of one ``pull_ops`` row without transferring its body."""

    def query(db: sqlite3.Connection) -> OpStamp | None:
        row = db.execute(
            "SELECT version, updated_at FROM pull_ops WHERE kind = ? AND number = ?",
            (kind, number),
        ).fetchone()
        if row is None or type(row[0]) is not int or not isinstance(row[1], str):
            return None
        return (row[0], row[1])

    return catalog_read_v5(home, slug, query, default=None)


def write_pull_op(home: Path, slug: str, kind: str, number: int, body: str) -> OpRow:
    """Unconditionally upsert one ``pull_ops`` row without touching ``checkpoint``."""
    return catalog_write_tx(home, slug, lambda db: upsert_pull_op(db, kind, number, body))


def update_pull_op[T](
    home: Path,
    slug: str,
    kind: str,
    number: int,
    fn: Callable[[sqlite3.Connection, OpRow | None], tuple[str | None, T]],
    *,
    source_label: str | None = None,
) -> tuple[OpRow | None, T]:
    """Run an atomic read-modify-write on ``pull_ops(kind, number)`` without touching ``checkpoint``."""

    def apply(db: sqlite3.Connection) -> tuple[OpRow | None, T]:
        held = select_pull_op(db, kind, number)
        new_body, value = fn(db, held)
        if new_body is None:
            return held, value
        return upsert_pull_op(db, kind, number, new_body), value

    return catalog_write_tx(home, slug, apply, source_label=source_label)


def select_issue_op(db: sqlite3.Connection, kind: str, number: int) -> OpRow | None:
    """Read one ``issue_ops`` row inside an open transaction."""
    row = db.execute(
        "SELECT version, updated_at, body FROM issue_ops WHERE kind = ? AND number = ?",
        (kind, number),
    ).fetchone()
    return _row_to_op(row)


def upsert_issue_op(
    db: sqlite3.Connection, kind: str, number: int, body: str, *, updated_at: str | None = None
) -> OpRow:
    """Upsert one ``issue_ops`` row inside ``BEGIN IMMEDIATE``, incrementing ``version``."""
    stamp = _op_updated_at() if updated_at is None else updated_at
    row = db.execute(
        "INSERT INTO issue_ops(kind, number, version, updated_at, body) VALUES(?, ?, 1, ?, ?) "
        "ON CONFLICT(kind, number) DO UPDATE SET "
        "version = issue_ops.version + 1, updated_at = excluded.updated_at, body = excluded.body "
        "RETURNING version, updated_at, body",
        (kind, number, stamp, body),
    ).fetchone()
    return OpRow(version=int(row[0]), updated_at=str(row[1]), body=str(row[2]))


def read_issue_op(
    home: Path, slug: str, kind: str, number: int, *, strict: bool = False
) -> OpRow | None:
    """Read one ``issue_ops`` row with zero filesystem side effects."""
    return catalog_read_v9(
        home, slug, lambda db: select_issue_op(db, kind, number), default=None, strict=strict
    )


def read_issue_op_stamp(home: Path, slug: str, kind: str, number: int) -> OpStamp | None:
    """Read ``(version, updated_at)`` of one ``issue_ops`` row without transferring its body."""

    def query(db: sqlite3.Connection) -> OpStamp | None:
        row = db.execute(
            "SELECT version, updated_at FROM issue_ops WHERE kind = ? AND number = ?",
            (kind, number),
        ).fetchone()
        if row is None or type(row[0]) is not int or not isinstance(row[1], str):
            return None
        return (row[0], row[1])

    return catalog_read_v9(home, slug, query, default=None)


def write_issue_op(home: Path, slug: str, kind: str, number: int, body: str) -> OpRow:
    """Unconditionally upsert one ``issue_ops`` row without touching ``checkpoint``."""
    return catalog_write_tx(home, slug, lambda db: upsert_issue_op(db, kind, number, body))


def update_issue_op[T](
    home: Path,
    slug: str,
    kind: str,
    number: int,
    fn: Callable[[sqlite3.Connection, OpRow | None], tuple[str | None, T]],
    *,
    source_label: str | None = None,
) -> tuple[OpRow | None, T]:
    """Run an atomic read-modify-write on ``issue_ops(kind, number)`` without touching ``checkpoint``."""

    def apply(db: sqlite3.Connection) -> tuple[OpRow | None, T]:
        held = select_issue_op(db, kind, number)
        new_body, value = fn(db, held)
        if new_body is None:
            return held, value
        return upsert_issue_op(db, kind, number, new_body), value

    return catalog_write_tx(home, slug, apply, source_label=source_label)


def select_repo_op(db: sqlite3.Connection, key: str) -> OpRow | None:
    """Read one ``repo_ops`` row inside an open transaction."""
    row = db.execute(
        "SELECT version, updated_at, body FROM repo_ops WHERE key = ?", (key,)
    ).fetchone()
    return _row_to_op(row)


def upsert_repo_op(
    db: sqlite3.Connection, key: str, body: str, *, updated_at: str | None = None
) -> OpRow:
    """Upsert one ``repo_ops`` row inside ``BEGIN IMMEDIATE``, incrementing ``version``."""
    stamp = _op_updated_at() if updated_at is None else updated_at
    row = db.execute(
        "INSERT INTO repo_ops(key, version, updated_at, body) VALUES(?, 1, ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET "
        "version = repo_ops.version + 1, updated_at = excluded.updated_at, body = excluded.body "
        "RETURNING version, updated_at, body",
        (key, stamp, body),
    ).fetchone()
    return OpRow(version=int(row[0]), updated_at=str(row[1]), body=str(row[2]))


def read_repo_op(home: Path, slug: str, key: str, *, strict: bool = False) -> OpRow | None:
    """Read one ``repo_ops`` row with zero filesystem side effects."""
    return catalog_read_v5(
        home, slug, lambda db: select_repo_op(db, key), default=None, strict=strict
    )


def write_repo_op(home: Path, slug: str, key: str, body: str) -> OpRow:
    """Unconditionally upsert one ``repo_ops`` row without touching ``checkpoint``."""
    return catalog_write_tx(home, slug, lambda db: upsert_repo_op(db, key, body))


def update_repo_op[T](
    home: Path,
    slug: str,
    key: str,
    fn: Callable[[sqlite3.Connection, OpRow | None], tuple[str | None, T]],
    *,
    source_label: str | None = None,
) -> tuple[OpRow | None, T]:
    """Run an atomic read-modify-write on ``repo_ops(key)`` without touching ``checkpoint``."""

    def apply(db: sqlite3.Connection) -> tuple[OpRow | None, T]:
        held = select_repo_op(db, key)
        new_body, value = fn(db, held)
        if new_body is None:
            return held, value
        return upsert_repo_op(db, key, new_body), value

    return catalog_write_tx(home, slug, apply, source_label=source_label)


def catalog_blob_store(
    home: Path, slug: str, *, source_label: str | None = None
) -> ProviderBlobStore:
    """Return a :class:`ProviderBlobStore` backed by the catalog of this build's provider store."""

    def run_read[T](fn: Callable[[sqlite3.Connection], T]) -> T:
        return _read_v5_strict(home, slug, fn)

    def run_write_tx[T](fn: Callable[[sqlite3.Connection], T]) -> T:
        return catalog_write_tx(home, slug, fn, source_label=source_label)

    return ProviderBlobStore(
        home,
        source_pulls_blobs(slug),
        run_read=run_read,
        run_write_tx=run_write_tx,
    )


def publish_page(
    repository: ListedRepository,
    expected: CatalogState | None,
    proposed: CatalogState,
    rows: tuple[PullListRow, ...],
) -> bool:
    """Commit one page and checkpoint, or reject a superseded publisher. Blocking.

    The caller uses run_lock_section, so a cancelled waiter cannot publish later.
    An account/repository change replaces the disposable catalog in one transaction.
    A catalog an earlier release wrote is upgraded in that transaction, keeping its rows
    (:func:`_upgrade`). A catalog SQLite cannot read as a database is replaced with an
    empty one first under DirLock, and logged (:func:`_replacing_damage`); a publisher
    that expected a checkpoint is then superseded, and rereads. A newer release's catalog
    raises :class:`NewerCatalogError`, and one whose versions cannot be read, or that this
    release cannot use though SQLite reads it, :class:`UnknownCatalogError`; they are left
    as they are.
    """
    if proposed.source != repository.source:
        raise ValueError("a catalog publication belongs to its source")
    if len(rows) > PAGE_SIZE:
        raise ValueError("a catalog transaction contains at most one page")
    # No orphan source is created by a failed claim.
    source = repository.home / f"sources/{repository.slug}/source.yml"
    if not source.is_file() or source.is_symlink():
        raise FileNotFoundError("no source is published under this slug")
    _initialize(repository)
    return _replacing_damage(
        repository.home,
        repository.slug,
        repository.source,
        lambda: _commit(repository, expected, proposed, rows),
    )


def write_pull_status(repository: ListedRepository, status: PullStatus) -> bool:
    """Keep *status* as its pull request's newest, unless a newer one is kept. Blocking.

    :func:`write_pull_statuses` for one status; whether *status* is now the one kept.
    """

    return write_pull_statuses(repository, (status,)) == 1


def write_pull_statuses(repository: ListedRepository, statuses: Sequence[PullStatus]) -> int:
    """Keep each of *statuses* as its pull request's newest, in one transaction. Blocking.

    One row per pull request number, in a table of its own: a status changes with every
    check, and a catalog row's change would move its fingerprint, its core, and its
    window's generation. Each row becomes what :func:`~.pull_status.kept_observation`
    keeps of the row held and the one written: the newer observation, whatever its head,
    so two reads that end out of order leave the later, with the latest list of checks
    that still describes it; the same whatever order they are written in. The checkpoint
    is not touched, so no window or revision moves.
    At most :data:`PAGE_SIZE` statuses, the most one page of GitHub's answers holds.

    The caller uses ``run_lock_section``: the rows commit in one short WAL
    ``BEGIN IMMEDIATE`` transaction, with no network work inside it. A catalog an earlier
    release wrote is upgraded in that transaction, keeping its rows (:func:`_upgrade`). A
    catalog SQLite cannot read as a database is replaced with an empty one first, as
    :func:`publish_page` replaces it, and a newer release's raises
    :class:`NewerCatalogError` and any other this release cannot use
    :class:`UnknownCatalogError`, all left as they are. How many of *statuses* are now
    the newest kept for their number.
    """
    if len(statuses) > PAGE_SIZE:
        raise ValueError("a status transaction holds at most one page")
    if len({status.number for status in statuses}) != len(statuses):
        raise ValueError("a status transaction names each pull request once")
    source = repository.home / f"sources/{repository.slug}/source.yml"
    if not source.is_file() or source.is_symlink():
        raise FileNotFoundError("no source is published under this slug")
    _initialize(repository)
    return _replacing_damage(
        repository.home,
        repository.slug,
        repository.source,
        lambda: _put_statuses(repository, statuses),
    )


def select_pull_status(db: sqlite3.Connection, number: int) -> PullStatus | None:
    """The status a writer's transaction holds for *number*; a row it cannot read is none."""

    row = db.execute(
        "SELECT head,observed_at,body FROM pull_status WHERE number=?", (number,)
    ).fetchone()
    return None if row is None else _row_status(number, row)


_held_status = select_pull_status


def _row_status(number: int, row: tuple[object, ...]) -> PullStatus | None:
    """The status a ``(head, observed_at, body)`` row of *number* holds, if it agrees with it."""

    if not isinstance(row[2], str):
        return None
    try:
        status = PullStatus.model_validate_json(row[2])
    except ValueError:
        return None
    if (status.number, status.head, status.observed_at) != (number, row[0], row[1]):
        return None
    return status


def _put_statuses(repository: ListedRepository, statuses: Sequence[PullStatus]) -> int:
    def apply(db: sqlite3.Connection) -> tuple[int, bool]:
        classified = False
        try:
            upgraded = _upgrade(db)
            _state(db)
            classified = True
            newest = 0
            for status in statuses:
                held = _held_status(db, status.number)
                kept = kept_observation(held, status)
                newest += observation_key(kept) == observation_key(status)
                if kept == held:
                    continue
                db.execute(
                    "INSERT INTO pull_status VALUES(?,?,?,?) ON CONFLICT(number) DO UPDATE SET "
                    "head=excluded.head,observed_at=excluded.observed_at,body=excluded.body",
                    (kept.number, kept.head, kept.observed_at, kept.model_dump_json()),
                )
            return newest, upgraded
        except sqlite3.DatabaseError as exc:
            if not _damaged(exc):
                raise
            if not classified:
                raise UnknownCatalogError(_DAMAGED_VERSIONS) from exc
            raise CatalogDamagedError("the catalog is damaged") from exc

    newest, upgraded = _write_tx(repository.home, repository.slug, apply)
    if upgraded:
        _finish_upgrade(repository.home, repository.slug)
    return newest


def read_pull_status(home: Path, slug: str, number: int) -> PullStatus | None:
    """The newest kept status of pull request *number*, or ``None``. Blocking and bounded.

    Read-only, as every catalog read is. A row another release wrote in a shape this one
    cannot read is no status, and the next read of the pull request replaces it.
    """

    def query(db: sqlite3.Connection) -> tuple[object, ...] | None:
        db.execute("BEGIN")
        _state(db)
        return db.execute(
            "SELECT head,observed_at,body FROM pull_status WHERE number=?", (number,)
        ).fetchone()

    try:
        row = _read(home, slug, query)
    except (FileNotFoundError, PrivateStorageError, OSError, sqlite3.Error, ValueError):
        return None
    return None if row is None else _row_status(number, row)


@dataclass(frozen=True, slots=True)
class CatalogStatuses:
    """The checkpoint, and the rows and kept statuses of some numbers, from one snapshot."""

    state: CatalogState | None
    rows: dict[int, PullListRow]
    statuses: dict[int, PullStatus]


# The most pull requests one read of rows and their statuses names: a Pulls window's rows
# (``MAX_SUMMARY_NUMBERS`` in ``pull_files_summary.py`` has the measurement). Both reads are
# by primary key, so the read is two indexed lookups a number.
MAX_STATUS_NUMBERS: Final = 100


def catalog_statuses(home: Path, slug: str, numbers: tuple[int, ...]) -> CatalogStatuses:
    """The rows of *numbers* and their kept statuses, in one transaction. Blocking, bounded.

    A row another release wrote in a shape this one cannot read is no row, and a status
    likewise no status; a catalog that cannot be read at all has neither.
    """
    if not numbers or len(numbers) > MAX_STATUS_NUMBERS or len(set(numbers)) != len(numbers):
        raise ValueError("invalid catalog status request")
    placeholders = ",".join("?" for _ in numbers)

    def query(db: sqlite3.Connection) -> CatalogStatuses:
        rows: dict[int, PullListRow] = {}
        statuses: dict[int, PullStatus] = {}
        db.execute("BEGIN")
        state = _state(db)
        for number, body in db.execute(
            f"SELECT number,body FROM pulls WHERE number IN ({placeholders})", numbers
        ):
            try:
                row = PullListRow.model_validate_json(body)
            except ValueError:
                continue
            if row.number == number:
                rows[number] = row
        for number, head, observed_at, body in db.execute(
            "SELECT number,head,observed_at,body FROM pull_status "
            f"WHERE number IN ({placeholders})",
            numbers,
        ):
            status = _row_status(number, (head, observed_at, body))
            if status is not None:
                statuses[number] = status
        return CatalogStatuses(state, rows, statuses)

    try:
        return _read(home, slug, query)
    except (FileNotFoundError, PrivateStorageError, OSError, sqlite3.Error, ValueError):
        return CatalogStatuses(None, {}, {})


def encode_sentinel_terms(terms: Sequence[str]) -> str:
    """Encode exact-match filter tokens as ``\\n<sorted lower terms>\\n`` (or ``''``).

    Wrapping each token in ``\\n`` sentinels guarantees ``INSTR(col, '\\nbug\\n') > 0``
    matches label ``"bug"`` without ever false-matching ``"debug"``. Embedded line
    breaks are collapsed to spaces so one token can never split into two sentinels.
    """
    cleaned: set[str] = set()
    for term in terms:
        if not term:
            continue
        normalized = term.replace("\r", " ").replace("\n", " ").strip().lower()
        if normalized:
            cleaned.add(normalized)
    if not cleaned:
        return ""
    return "\n" + "\n".join(sorted(cleaned)) + "\n"


def _backfill_v9_sentinels(db: sqlite3.Connection) -> None:
    """Backfill ``pulls.labels_text`` and ``pulls.assignees_text`` with Python Unicode folding.

    SQLite's built-in ``lower()`` folds only ASCII ``A-Z`` and subquery ``ORDER BY`` is not
    guaranteed into ``group_concat``. Recomputing sentinels via :func:`encode_sentinel_terms`
    in the upgrade transaction guarantees upgraded rows match freshly written v9 rows
    byte-for-byte for Unicode labels and assignees.
    """
    updates: list[tuple[str, str, int]] = []
    for number, body in db.execute("SELECT number, body FROM pulls").fetchall():
        if not isinstance(number, int) or not isinstance(body, str):
            continue
        try:
            parsed = json.loads(body)
        except ValueError:
            continue
        if not isinstance(parsed, dict):
            continue
        raw_labels = parsed.get("labels")
        label_terms: list[str] = []
        if isinstance(raw_labels, list):
            for entry in raw_labels:
                if isinstance(entry, str):
                    label_terms.append(entry)
                elif isinstance(entry, dict) and isinstance(entry.get("name"), str):
                    label_terms.append(entry["name"])
        raw_assignees = parsed.get("assignees")
        assignee_terms: list[str] = []
        if isinstance(raw_assignees, list):
            for entry in raw_assignees:
                if isinstance(entry, str):
                    assignee_terms.append(entry)
                elif isinstance(entry, dict) and isinstance(entry.get("login"), str):
                    assignee_terms.append(entry["login"])
        updates.append(
            (encode_sentinel_terms(label_terms), encode_sentinel_terms(assignee_terms), number)
        )
    if updates:
        db.executemany(
            "UPDATE pulls SET labels_text = ?, assignees_text = ? WHERE number = ?",
            updates,
        )


def _row_scalars(
    row: PullListRow,
) -> tuple[str, str, str, str, int, str | None, str, int, int, str, str, str, str]:
    """Extract indexed scalar columns persisted beside ``pulls.body``."""
    return (
        row.title,
        row.author or "",
        row.head_repository or "",
        row.head_ref,
        int(row.draft),
        row.merged_at,
        row.created_at,
        row.comments_count,
        row.reactions_count,
        row.milestone.title if row.milestone is not None else "",
        row.review_decision or "",
        encode_sentinel_terms([label.name for label in row.labels]),
        encode_sentinel_terms([a.login or a.name for a in row.assignees]),
    )


def _sync_pulls_fts_row(
    db: sqlite3.Connection,
    number: int,
    old_fts: tuple[str, str, str] | None,
    new_fts: tuple[str, str, str],
) -> None:
    """Maintain external-content ``pulls_fts`` explicitly inside ``_commit``'s transaction.

    Updating ``pulls_fts`` in Python inside ``BEGIN IMMEDIATE`` avoids schema triggers
    (which SQLite ``< 3.41.0`` refuses under ``PRAGMA trusted_schema = OFF``), keeps
    account resets O(1) via ``delete-all``, and skips FTS5 writes when only non-indexed
    fields (such as labels or state) changed.
    """
    if old_fts is None:
        db.execute(
            "INSERT INTO pulls_fts(rowid,title,author,head_ref) VALUES(?,?,?,?)",
            (number, new_fts[0], new_fts[1], new_fts[2]),
        )
        return
    if old_fts == new_fts:
        return
    db.execute(
        "INSERT INTO pulls_fts(pulls_fts,rowid,title,author,head_ref) VALUES('delete',?,?,?,?)",
        (number, old_fts[0], old_fts[1], old_fts[2]),
    )
    db.execute(
        "INSERT INTO pulls_fts(rowid,title,author,head_ref) VALUES(?,?,?,?)",
        (number, new_fts[0], new_fts[1], new_fts[2]),
    )


class CatalogVacuumRecord(BaseModel):
    """The backfill epoch for which one-shot post-backfill ``VACUUM`` already ran."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    epoch: str = Field(min_length=1, max_length=64)
    rows: int = Field(ge=0)
    vacuumed_at: AwareDatetime


def read_catalog_vacuum(home: Path, slug: str) -> CatalogVacuumRecord | None:
    """Read the recorded post-backfill vacuum epoch from ``repo_ops`` without mutating disk."""
    row = read_repo_op(home, slug, CATALOG_VACUUM_OP_KEY)
    if row is None:
        return None
    try:
        return CatalogVacuumRecord.model_validate_json(row.body)
    except ValueError:
        return None


def _select_vacuum_record(db: sqlite3.Connection) -> CatalogVacuumRecord | None:
    row = select_repo_op(db, CATALOG_VACUUM_OP_KEY)
    if row is None:
        return None
    try:
        return CatalogVacuumRecord.model_validate_json(row.body)
    except ValueError:
        return None


def vacuum_catalog_after_backfill(repository: ListedRepository) -> bool:
    """Run a one-shot ``VACUUM`` under maintenance ``DirLock`` after bulk backfill completes.

    Descending-order GitHub backfills split SQLite B-tree leaves on the left (~50% fill).
    Once ``state.done["all"]`` is true and ``pulls`` holds at least
    :data:`POST_BACKFILL_VACUUM_MIN_ROWS` rows, this runs a single ``VACUUM`` plus
    ``TRUNCATE`` checkpoint under the per-source maintenance :class:`DirLock` and records
    the vacuumed epoch in ``repo_ops`` (``key = 'catalog_vacuum'``) without touching
    ``checkpoint`` or bumping ``checkpoint.revision``. Never runs on ``GET`` paths or
    repeats for an already-vacuumed epoch.
    """
    home, slug = repository.home, repository.slug
    state = read_catalog(home, slug)
    if (
        state is None
        or state.source != repository.source
        or not state.done["all"]
        or state.cached["all"] < POST_BACKFILL_VACUUM_MIN_ROWS
    ):
        return False
    recorded = read_catalog_vacuum(home, slug)
    if recorded is not None and recorded.epoch == state.epoch:
        return False

    target_epoch = state.epoch
    measured_rows = state.cached["all"]

    def should_vacuum(db: sqlite3.Connection) -> bool:
        nonlocal target_epoch, measured_rows
        version = db.execute("PRAGMA main.user_version").fetchone()[0]
        if version != CATALOG_SCHEMA:
            return False
        current = _state(db)
        if current is None or current.source != repository.source or not current.done["all"]:
            return False
        already = _select_vacuum_record(db)
        if already is not None and already.epoch == current.epoch:
            return False
        (row_count,) = db.execute("SELECT COUNT(*) FROM pulls").fetchone()
        if type(row_count) is not int or row_count < POST_BACKFILL_VACUUM_MIN_ROWS:
            return False
        target_epoch = current.epoch
        measured_rows = row_count
        return True

    def on_vacuumed(db: sqlite3.Connection) -> None:
        record = CatalogVacuumRecord(
            epoch=target_epoch,
            rows=measured_rows,
            vacuumed_at=datetime.now(UTC),
        )
        upsert_repo_op(db, CATALOG_VACUUM_OP_KEY, record.model_dump_json())

    try:
        return LOCAL_SQLITE_POOL.vacuum(
            home,
            _relative(slug),
            value_max_bytes=_CATALOG_VALUE_MAX_BYTES,
            cache_kib=_CATALOG_CACHE_KIB,
            inspect_header=_inspect_catalog_header,
            admit_write=_admit_catalog_write,
            should_vacuum=should_vacuum,
            on_vacuumed=on_vacuumed,
        )
    except (
        DirLockTimeoutError,
        PrivateStorageError,
        OSError,
        sqlite3.Error,
        NewerCatalogError,
        UnknownCatalogError,
        CatalogUnusableError,
    ) as exc:
        log.debug("could not run post-backfill catalog VACUUM: %s", exc)
        return False


def _commit(
    repository: ListedRepository,
    expected: CatalogState | None,
    proposed: CatalogState,
    rows: tuple[PullListRow, ...],
) -> bool:
    """One page's transaction.

    Damage SQLite finds once the versions are read is :class:`CatalogDamagedError`;
    before, it is :class:`UnknownCatalogError`.
    """

    def apply(db: sqlite3.Connection) -> tuple[bool, bool]:
        classified = False
        try:
            upgraded = _upgrade(db)
            current = _state(db)
            classified = True
            current_key = (current.epoch, current.revision) if current else None
            expected_key = (expected.epoch, expected.revision) if expected else None
            if current_key != expected_key:
                return False, upgraded
            reset = current is None or (current.reader, current.repository_id, current.source) != (
                proposed.reader,
                proposed.repository_id,
                proposed.source,
            )
            if reset:
                # The statuses, operational metadata, and blobs stay: each names its own
                # head/reader/observation and is judged independently of the list rows.
                db.execute("DELETE FROM pulls")
                db.execute("INSERT INTO pulls_fts(pulls_fts) VALUES('delete-all')")
                counts = dict.fromkeys(PULL_LIST_NAMES, 0)
                generations = dict.fromkeys(PULL_LIST_NAMES, 0)
            else:
                assert current is not None
                counts = dict(current.cached)
                generations = dict(current.generations)
            minima = {
                name: db.execute(
                    "SELECT updated_at,number FROM pulls"
                    + (" WHERE state=?" if name != "all" else "")
                    + " ORDER BY updated_at,number LIMIT 1",
                    (name,) if name != "all" else (),
                ).fetchone()
                for name in PULL_LIST_NAMES
            }
            changed: set[PullListName] = set()
            for row in rows:
                body = row.model_dump_json()
                old = db.execute(
                    "SELECT state,updated_at,body,title,author,head_ref FROM pulls WHERE number=?",
                    (row.number,),
                ).fetchone()
                if old and (old[1] > row.updated_at or old[2] == body):
                    continue
                if old:
                    counts[old[0]] -= 1
                    changed.update(("all", old[0], row.state))
                    old_fts: tuple[str, str, str] | None = (old[3], old[4], old[5])
                else:
                    counts["all"] += 1
                    for name in ("all", row.state):
                        oldest = minima[name]
                        if not reset and (oldest is None or (row.updated_at, row.number) > oldest):
                            changed.add(name)
                    old_fts = None
                counts[row.state] += 1
                (
                    title,
                    author,
                    head_repository,
                    head_ref,
                    draft,
                    merged_at,
                    created_at,
                    comments_count,
                    reactions_count,
                    milestone,
                    review_decision,
                    labels_text,
                    assignees_text,
                ) = _row_scalars(row)
                db.execute(
                    "INSERT INTO pulls("
                    "number,state,updated_at,body,title,author,head_repository,head_ref,draft,merged_at,"
                    "created_at,comments_count,reactions_count,milestone,review_decision,labels_text,assignees_text"
                    ") VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(number) DO UPDATE SET "
                    "state=excluded.state,updated_at=excluded.updated_at,body=excluded.body,"
                    "title=excluded.title,author=excluded.author,head_repository=excluded.head_repository,"
                    "head_ref=excluded.head_ref,draft=excluded.draft,merged_at=excluded.merged_at,"
                    "created_at=excluded.created_at,comments_count=excluded.comments_count,"
                    "reactions_count=excluded.reactions_count,milestone=excluded.milestone,"
                    "review_decision=excluded.review_decision,labels_text=excluded.labels_text,"
                    "assignees_text=excluded.assignees_text",
                    (
                        row.number,
                        row.state,
                        row.updated_at,
                        body,
                        title,
                        author,
                        head_repository,
                        head_ref,
                        draft,
                        merged_at,
                        created_at,
                        comments_count,
                        reactions_count,
                        milestone,
                        review_decision,
                        labels_text,
                        assignees_text,
                    ),
                )
                _sync_pulls_fts_row(db, row.number, old_fts, (title, author, head_ref))
            for name in changed:
                generations[name] += 1
            final = proposed.model_copy(
                update={
                    "cached": counts,
                    "generations": generations,
                    "revision": (current.revision if current else 0) + 1,
                }
            )
            db.execute(
                "INSERT INTO checkpoint VALUES(1,?) ON CONFLICT(id) DO UPDATE SET value=excluded.value",
                (final.model_dump_json(),),
            )
            return True, upgraded
        except sqlite3.DatabaseError as exc:
            if not _damaged(exc):
                raise
            # Damage found before the versions were read cannot say none is newer.
            if not classified:
                raise UnknownCatalogError(_DAMAGED_VERSIONS) from exc
            # SQLite's own words stay on the cause, which the writer's log line names
            # (`failure_line`); the message becomes a refresh outcome's.
            raise CatalogDamagedError("the catalog is damaged") from exc

    accepted, upgraded = _write_tx(repository.home, repository.slug, apply)
    if upgraded:
        _finish_upgrade(repository.home, repository.slug)
    return accepted
