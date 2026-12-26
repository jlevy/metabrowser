"""The provider format: every shape this build persists for a repository, as one id.

Two builds may share a provider store only when they agree on all of it: the catalog's
tables, the versions it declares, the version of every payload kept beside it, and the
shape of every model it keeps. :func:`format_id` names that agreement, and
:func:`metabrowser.cache.paths.source_pulls_directory` puts the name in the store's path,
so builds that disagree never open the same file. Neither can then refuse what the other
wrote as a newer release's, nor replace it
(docs/project/architecture/arch-storage-and-data-flow.md, under Provider Stores).

The id is computed, never committed: :func:`format_fingerprint` hashes what
:func:`format_inputs` reads from the running code, so a working tree with an edited schema
gets a store of its own with no step for its author to forget.

Every input is a literal this repository's source spells: a table's SQL, a version
number, a name. Nothing a dependency renders is one. An install is not locked to the
versions this repository was tested with, so an id that followed how Pydantic words a
JSON Schema, or how SQLite or Python prints anything, would move a reader's data to
another store when a dependency was upgraded under the same Metabrowser. A model's
shape therefore reaches the id as a literal too: the version its module declares for it,
and :data:`PROVIDER_SHAPES`, the digest of the shapes as
``tests/test_github_provider_shapes.py`` reads them. That test fails when a model the
store keeps changes shape and the literal does not.

Nothing here is imported from the plugin until an id is asked for, and then only the
catalog and the two modules it already imports. ``metab doctor`` and ``metab cache``
spell a provider path through :mod:`metabrowser.cache.compatibility`, which loads the
catalog and nothing more of the plugin. That is why the payload versions of the modules
that import the catalog are held here: the constants as their definitions, which those
modules import back, and the versions a model declares on itself in
:data:`PAYLOAD_VERSIONS`. Measured on 2026-12-25 on Linux with Python 3.13, in five
fresh processes with the catalog loaded: an id took 0.07 to 0.11 ms and loaded no further
module of Metabrowser, where importing the eight modules those payload versions belong
to took 158 to 161 ms and loaded 87.

A version the plugin declares cannot be left out: ``tests/test_github_provider_format.py``
reads every module of the plugin and fails, naming it, for a version constant or a
model's version field that is not an input.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from functools import cache
from typing import Final

# The rules by which builds coordinate inside one store: which process may create,
# replace, and remove what. A change to them comes with a new number, so builds that
# coordinate differently never share a store.
PROVIDER_STORE_PROTOCOL: Final = 1

# The payload a repository's metadata, its releases, and its activity are each kept as.
# ``repo_metadata.py``, ``releases.py``, and ``activity.py`` import these back and say
# what each version holds.
REPO_METADATA_SCHEMA_VERSION: Final = 1
REPO_RELEASES_SCHEMA_VERSION: Final = 1
REPO_ACTIVITY_SCHEMA_VERSION: Final = 1
ISSUE_CHECKPOINT_SCHEMA: Final = 1
ISSUE_CATALOG_PROJECTION: Final = 1
ISSUE_RECORD_SCHEMA: Final = 1
ISSUE_RECORD_PROJECTION: Final = 1
ISSUE_TIMELINE_PROJECTION: Final = 1
PULL_COMMITS_SCHEMA: Final = 1
PULL_TIMELINE_PROJECTION: Final = 2

# The version each model of the provider store declares on itself, as
# ``<module>.<class>.<field>`` and the values its ``Literal`` admits. These are copies:
# most of the models' modules import the catalog, so reading them where they are would
# load them for an id (the cost above). The gate in
# ``tests/test_github_provider_format.py`` reads each from source and fails when a copy
# differs, is missing, or names no model.
PAYLOAD_VERSIONS: Final[Mapping[str, tuple[int, ...]]] = {
    "contributors.ContributorProfile.schema_version": (1,),
    "contributors._ContributorsRefreshOp.schema_version": (1,),
    "pull_catalog.CatalogState.schema_version": (1, 2),
    "pull_core_cache.CachedCore.schema_version": (2,),
    "pull_core_cache.CachedCoreFailure.schema_version": (1,),
    "pull_labels.LabelCache.schema_version": (1,),
    "pull_stack_retained.RetainedStackPair.version": (2,),
    "pull_stacks.StackCache.schema_version": (1,),
    "repo_metadata.ReleaseNotesBlob.schema_version": (1,),
}

# The digest of the shape of every model a provider store keeps: what each admits and
# writes, as ``tests/test_github_provider_shapes.py`` reads the models, which fails when
# this is not the digest of what it reads and prints the one that is. A model that
# changes shape therefore moves the id, and two branches that change one differently get
# two ids. ``tests/golden/github-provider-shapes.txt`` shows the shapes this names.
PROVIDER_SHAPES: Final = "cd2cc67a6a82ceb1e2deb78a000157971c12d04bc0f1e66f511cb660fad44868"

# How much of the fingerprint an id shows, in hexadecimal digits: 48 bits. An id only has
# to tell apart the formats that ever share one cache, and among a thousand of those a
# collision has a chance near two in a billion.
_ID_DIGITS: Final = 12


def format_inputs() -> dict[str, object]:
    """Everything two builds must agree on to share a provider store, as a JSON document.

    - ``catalog``: every ``sqlite_schema`` row of the catalog as its module spells
      them, the blob pointers' table among them.
    - ``payloads``: :data:`PAYLOAD_VERSIONS`.
    - ``shapes``: :data:`PROVIDER_SHAPES`.
    - ``versions``: every version constant of the provider store, and the protocol.

    Whole numbers, text, and ``None`` only, each from a literal in this repository.
    """

    from metabrowser.builtin_plugins.github import pull_catalog, pull_list, pull_record

    return {
        "catalog": [list(entry) for entry in pull_catalog.catalog_shape()],
        "payloads": {name: list(admitted) for name, admitted in PAYLOAD_VERSIONS.items()},
        "shapes": PROVIDER_SHAPES,
        "versions": {
            "CATALOG_PROJECTION": pull_catalog.CATALOG_PROJECTION,
            "CATALOG_SCHEMA": pull_catalog.CATALOG_SCHEMA,
            "CHECKPOINT_SCHEMA": pull_catalog.CHECKPOINT_SCHEMA,
            "ISSUE_CATALOG_PROJECTION": ISSUE_CATALOG_PROJECTION,
            "ISSUE_CHECKPOINT_SCHEMA": ISSUE_CHECKPOINT_SCHEMA,
            "ISSUE_RECORD_PROJECTION": ISSUE_RECORD_PROJECTION,
            "ISSUE_RECORD_SCHEMA": ISSUE_RECORD_SCHEMA,
            "ISSUE_TIMELINE_PROJECTION": ISSUE_TIMELINE_PROJECTION,
            "PROVIDER_STORE_PROTOCOL": PROVIDER_STORE_PROTOCOL,
            "PULL_COMMITS_SCHEMA": PULL_COMMITS_SCHEMA,
            "PULL_FILES_SCHEMA": pull_list.PULL_FILES_SCHEMA,
            "PULL_RECORD_PROJECTION": pull_record.PULL_RECORD_PROJECTION,
            "PULL_RECORD_SCHEMA": pull_record.PULL_RECORD_SCHEMA,
            "PULL_TIMELINE_PROJECTION": PULL_TIMELINE_PROJECTION,
            "REPO_ACTIVITY_SCHEMA_VERSION": REPO_ACTIVITY_SCHEMA_VERSION,
            "REPO_METADATA_SCHEMA_VERSION": REPO_METADATA_SCHEMA_VERSION,
            "REPO_RELEASES_SCHEMA_VERSION": REPO_RELEASES_SCHEMA_VERSION,
        },
    }


def format_fingerprint() -> str:
    """The SHA-256 of :func:`format_inputs` as canonical JSON, in hexadecimal.

    Canonical is sorted keys and no optional space, so it is the same in every process
    whatever its hash seed.
    """

    document = json.dumps(format_inputs(), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(document.encode()).hexdigest()


@cache
def format_id() -> str:
    """The id of this build's provider format, which names its store in every source.

    ``github-c<catalog schema>-<the start of the fingerprint>``. The schema number is for
    a person reading a cache directory; the fingerprint alone decides whether two builds
    share a store. Computed once in a process.
    """

    from metabrowser.builtin_plugins.github.pull_catalog import CATALOG_SCHEMA

    return f"github-c{CATALOG_SCHEMA}-{format_fingerprint()[:_ID_DIGITS]}"


__all__ = [
    "ISSUE_CATALOG_PROJECTION",
    "ISSUE_CHECKPOINT_SCHEMA",
    "ISSUE_RECORD_PROJECTION",
    "ISSUE_RECORD_SCHEMA",
    "ISSUE_TIMELINE_PROJECTION",
    "PAYLOAD_VERSIONS",
    "PROVIDER_SHAPES",
    "PROVIDER_STORE_PROTOCOL",
    "PULL_COMMITS_SCHEMA",
    "PULL_TIMELINE_PROJECTION",
    "REPO_ACTIVITY_SCHEMA_VERSION",
    "REPO_METADATA_SCHEMA_VERSION",
    "REPO_RELEASES_SCHEMA_VERSION",
    "format_fingerprint",
    "format_id",
    "format_inputs",
]
