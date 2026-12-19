"""Canonical object-model primitives shared across core and plugin surfaces.

Provides closed Pydantic v2 wire models for the shared object header, value sub-objects,
fixed-width UTC-second timestamps, four-valued pull-request state derivation, and the
collection transport envelope convention. Importing this package loads neither
``softschema`` nor ``jsonschema``.
"""

from __future__ import annotations

from metabrowser.objects.common import (
    CORE_OBJECT_TYPES,
    GITHUB_OBJECT_TYPES,
    OBJECT_TYPES,
    VIEW_SHAPES,
    Actor,
    BranchSide,
    ChangeTotals,
    CollectionRef,
    CommitSha,
    ContributorId,
    FolderTotals,
    Label,
    LabelColor,
    ObjectHeader,
    ObjectType,
    ObjectTypeToken,
    PullRequestState,
    Reference,
    UtcTimestamp,
    ViewShape,
    collection_envelope,
    derive_pull_request_state,
    format_utc_timestamp,
    parse_utc_timestamp,
)

__all__ = [
    "CORE_OBJECT_TYPES",
    "GITHUB_OBJECT_TYPES",
    "OBJECT_TYPES",
    "VIEW_SHAPES",
    "Actor",
    "BranchSide",
    "ChangeTotals",
    "CollectionRef",
    "CommitSha",
    "ContributorId",
    "FolderTotals",
    "Label",
    "LabelColor",
    "ObjectHeader",
    "ObjectType",
    "ObjectTypeToken",
    "PullRequestState",
    "Reference",
    "UtcTimestamp",
    "ViewShape",
    "collection_envelope",
    "derive_pull_request_state",
    "format_utc_timestamp",
    "parse_utc_timestamp",
]
