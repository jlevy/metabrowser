"""The provider format: every shape this build persists for a repository, as one id.

Two builds may share a provider store only when they agree on all of it: the catalog's
tables, the versions it declares, the models it validates what it reads against, and the
version of every payload kept beside it. :func:`format_id` names that agreement, and
:func:`metabrowser.cache.paths.source_pulls_directory` puts the name in the store's path,
so builds that disagree never open the same file. Neither can then refuse what the other
wrote as a newer release's, nor replace it
(docs/project/architecture/arch-storage-and-data-flow.md, under Provider Stores).

The id is computed, never committed: :func:`format_fingerprint` hashes what
:func:`format_inputs` reads from the running code, so a working tree with an edited schema
gets a store of its own with no step for its author to forget.

Nothing here is imported from the plugin until an id is asked for, and then only the
catalog and the three modules it already imports. ``metab doctor`` and ``metab cache``
spell a provider path through :mod:`metabrowser.cache.compatibility`, which loads the
catalog and nothing more of the plugin. That is why the payload versions of the modules
that import the catalog are held here: the constants as their definitions, which those
modules import back, and the versions a model declares on itself in
:data:`PAYLOAD_VERSIONS`. Measured on 2026-12-25 on Linux with Python 3.13, in five
fresh processes with the catalog loaded: an id took 4.0 to 5.4 ms and loaded no further
module of Metabrowser, where importing the eight modules those payload versions belong
to took 173 to 228 ms and loaded 87.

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

# The version each payload model of the provider store declares on itself, as
# ``<module>.<class>.<field>`` and the values its ``Literal`` admits. These are copies:
# the models' modules import the catalog, so reading them where they are would load them
# for an id (the cost above). The gate in ``tests/test_github_provider_format.py`` reads
# each from source and fails when a copy differs, is missing, or names no model.
PAYLOAD_VERSIONS: Final[Mapping[str, tuple[int, ...]]] = {
    "contributors.ContributorProfile.schema_version": (1,),
    "contributors._ContributorsRefreshOp.schema_version": (1,),
    "pull_core_cache.CachedCore.schema_version": (2,),
    "pull_core_cache.CachedCoreFailure.schema_version": (1,),
    "pull_labels.LabelCache.schema_version": (1,),
    "pull_stack_retained.RetainedStackPair.version": (2,),
    "pull_stacks.StackCache.schema_version": (1,),
    "repo_metadata.ReleaseNotesBlob.schema_version": (1,),
}

# How much of the fingerprint an id shows, in hexadecimal digits: 48 bits. An id only has
# to tell apart the formats that ever share one cache, and among a thousand of those a
# collision has a chance near two in a billion.
_ID_DIGITS: Final = 12

# What a JSON Schema says about a value without constraining it, which a documentation
# edit changes.
_ANNOTATIONS: Final = frozenset({"title", "description", "examples"})
# Where a JSON Schema keeps other schemas: by name, alone, and in a list.
_SCHEMAS_BY_NAME: Final = frozenset(
    {"properties", "patternProperties", "$defs", "definitions", "dependentSchemas"}
)
_SCHEMAS_ALONE: Final = frozenset(
    {
        "items",
        "additionalProperties",
        "contains",
        "propertyNames",
        "not",
        "if",
        "then",
        "else",
        "unevaluatedItems",
        "unevaluatedProperties",
    }
)
_SCHEMAS_LISTED: Final = frozenset({"prefixItems", "anyOf", "oneOf", "allOf"})


def _constraints(schema: object) -> object:
    """*schema* without its annotations, in every schema it holds.

    Only a keyword of a schema is dropped. A property called ``title``, or a default or
    an enumerated value that holds such a key, is data and stays.
    """

    if not isinstance(schema, dict):
        return schema
    kept: dict[str, object] = {}
    for key, value in schema.items():
        if not isinstance(key, str) or key in _ANNOTATIONS:
            continue
        if key in _SCHEMAS_BY_NAME and isinstance(value, dict):
            kept[key] = {name: _constraints(inner) for name, inner in value.items()}
        elif key in _SCHEMAS_ALONE:
            kept[key] = _constraints(value)
        elif key in _SCHEMAS_LISTED and isinstance(value, list):
            kept[key] = [_constraints(inner) for inner in value]
        else:
            kept[key] = value
    return kept


def format_inputs() -> dict[str, object]:
    """Everything two builds must agree on to share a provider store, as a JSON document.

    - ``catalog``: every ``sqlite_schema`` row of the catalog, the blob pointers' table
      among them.
    - ``models``: the JSON Schema of each model the catalog validates what it reads
      against, without annotations, so a constraint moves the id and a docstring does not.
    - ``payloads``: :data:`PAYLOAD_VERSIONS`.
    - ``versions``: every version constant of the provider store, and the protocol.

    The schemas are Pydantic's, so two installs of one commit with different Pydantic
    releases can differ here. They then keep separate stores, which is the safe side.
    """

    from metabrowser.builtin_plugins.github import pull_catalog, pull_list, pull_record, pull_status

    return {
        "catalog": [list(entry) for entry in pull_catalog.catalog_shape()],
        "models": {
            "pull_catalog.CatalogState": _constraints(
                pull_catalog.CatalogState.model_json_schema()
            ),
            "pull_list.PullListRow": _constraints(pull_list.PullListRow.model_json_schema()),
            "pull_status.PullStatus": _constraints(pull_status.PullStatus.model_json_schema()),
        },
        "payloads": {name: list(admitted) for name, admitted in PAYLOAD_VERSIONS.items()},
        "versions": {
            "CATALOG_PROJECTION": pull_catalog.CATALOG_PROJECTION,
            "CATALOG_SCHEMA": pull_catalog.CATALOG_SCHEMA,
            "CHECKPOINT_SCHEMA": pull_catalog.CHECKPOINT_SCHEMA,
            "PROVIDER_STORE_PROTOCOL": PROVIDER_STORE_PROTOCOL,
            "PULL_FILES_SCHEMA": pull_list.PULL_FILES_SCHEMA,
            "PULL_RECORD_PROJECTION": pull_record.PULL_RECORD_PROJECTION,
            "PULL_RECORD_SCHEMA": pull_record.PULL_RECORD_SCHEMA,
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
    "PAYLOAD_VERSIONS",
    "PROVIDER_STORE_PROTOCOL",
    "REPO_ACTIVITY_SCHEMA_VERSION",
    "REPO_METADATA_SCHEMA_VERSION",
    "REPO_RELEASES_SCHEMA_VERSION",
    "format_fingerprint",
    "format_id",
    "format_inputs",
]
