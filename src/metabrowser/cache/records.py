"""Strict records for the application home and the ``f03`` repository cache.

Each YAML family has one Pydantic model and one versioned SoftSchema contract, bound in
:mod:`metabrowser.cache.contracts`. Machine-owned records forbid undeclared fields and
validate strictly, because Metabrowser is their only producer. ``config.yml`` is the one
user-owned record: it allows unknown settings at every level so a compatible older
client preserves what a newer one or the user wrote, while its known fields still
validate and credential-shaped keys are refused anywhere in it.

Identity and mutable state are separate records. ``source.yml`` and ``store.yml`` hold
what an entry is; ``store-alias.yml`` is the generation-checked attachment from a source
to a store; each ``state.yml`` holds what changes.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Annotated, Any, Final, Literal, Self, cast

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    StringConstraints,
    model_serializer,
    model_validator,
)

from metabrowser.cache.identity import (
    NAME_MAX_BYTES,
    SOURCE_ADDRESS_MAX_BYTES,
    GitTransport,
    ObjectFormat,
    is_slug,
    slug_matches_identity,
    source_identity,
)
from metabrowser.config_file import (
    CONFIG_CONTRACT_ID,
    CONTRIBUTOR_ALIAS_EMAIL_PATTERN,
    CONTRIBUTOR_ALIAS_LOGIN_PATTERN,
    CONTRIBUTOR_ALIAS_REPO_PATTERN,
    CONTRIBUTOR_ALIASES_MAX_ENTRIES,
)
from metabrowser.open_in import OpenInChoice
from metabrowser.user_settings import INVENTORY_LIMIT

CACHE_LAYOUT_CONTRACT_ID: Final = "metabrowser.cache:CacheLayout/v1"
# `v1` is what `f01` and `f02` wrote: a slug of words joined by `--` and hexadecimal digits.
# `f03` spells it with single dashes and a base-36 suffix, which a `v1` reader would
# reject, so it is a new contract and the migration rewrites each record
# (``store_rename.LEGACY_SOURCE_CONTRACT_ID``). No `v1` reader is kept.
REPOSITORY_SOURCE_CONTRACT_ID: Final = "metabrowser.cache:RepositorySource/v2"
REPOSITORY_SOURCE_STATE_CONTRACT_ID: Final = "metabrowser.cache:RepositorySourceState/v1"
REPOSITORY_STORE_ALIAS_CONTRACT_ID: Final = "metabrowser.cache:RepositoryStoreAlias/v1"
REPOSITORY_STORE_CONTRACT_ID: Final = "metabrowser.cache:RepositoryStore/v1"
REPOSITORY_STORE_STATE_CONTRACT_ID: Final = "metabrowser.cache:RepositoryStoreState/v1"

MAX_SAFE_INTEGER: Final = 9_007_199_254_740_991
# A layout format is `f` and at least two decimal digits, so formats order by number.
LAYOUT_FORMAT_PATTERN: Final = r"^f[0-9]{2,}$"
_GIT_REF_MAX_LENGTH: Final = 1024
# A borrowed directory is a line of Git's alternates file and a line of a command printed
# on a terminal, so it has no control character. PATH_MAX is 1024 on macOS and 4096 on
# Linux.
_ABSOLUTE_PATH_MAX_LENGTH: Final = 4096
# Portable across JSON Schema engines, so it is also the structural pattern.
_RFC3339_UTC_PATTERN: Final = (
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{3})?Z$"
)
# A config key naming a secret. Config is user-owned and permissive, so this is the one
# rule that applies to settings Metabrowser does not otherwise know.
_CREDENTIAL_KEY_RE: Final = re.compile(
    r"(?:^|[_.-])(?:token|tokens|password|passwd|secret|secrets|credential|credentials|"
    r"api[_-]?key|private[_-]?key|access[_-]?key)$",
    re.IGNORECASE,
)


def canonical_now() -> str:
    """The current time in the canonical RFC 3339 UTC spelling every record uses."""

    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _require_timestamp(value: str) -> str:
    if re.fullmatch(_RFC3339_UTC_PATTERN, value) is None or value.endswith(".000Z"):
        raise ValueError("timestamps must use canonical RFC 3339 UTC syntax")
    try:
        datetime.fromisoformat(value.removesuffix("Z") + "+00:00")
    except ValueError as error:
        raise ValueError("timestamps must use canonical RFC 3339 UTC syntax") from error
    return value


def _require_slug(value: str) -> str:
    if not is_slug(value):
        raise ValueError("a source slug is bounded lowercase ASCII tokens joined by '-'")
    return value


def _require_remote_name(value: str) -> str:
    if ".." in value or value.endswith("/") or "//" in value:
        raise ValueError("a remote name is a path below refs/remotes and never climbs out of it")
    return value


type CanonicalTimestamp = Annotated[
    str,
    StringConstraints(pattern=_RFC3339_UTC_PATTERN),
    AfterValidator(_require_timestamp),
]
type Sha256Identity = Annotated[str, StringConstraints(pattern=r"^sha256:[0-9a-f]{64}$")]
type SourceSlug = Annotated[
    str,
    StringConstraints(
        min_length=1,
        max_length=NAME_MAX_BYTES,
        pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)+$",
    ),
    AfterValidator(_require_slug),
]
type LayoutFormat = Annotated[str, StringConstraints(pattern=LAYOUT_FORMAT_PATTERN)]
type MetabrowserVersion = Annotated[
    str, StringConstraints(min_length=1, max_length=128, pattern=r"^[0-9A-Za-z.+!_-]+$")
]
# Printable ASCII without whitespace: the credential-free spellings the root-argument
# grammar accepts, bounded exactly as identity derivation bounds them.
type SourceAddress = Annotated[
    str, StringConstraints(min_length=1, max_length=SOURCE_ADDRESS_MAX_BYTES, pattern=r"^[!-~]+$")
]
type GitRefName = Annotated[
    str,
    StringConstraints(min_length=6, max_length=_GIT_REF_MAX_LENGTH, pattern=r"^refs/[!-~]+$"),
]
type GitObjectId = Annotated[str, StringConstraints(pattern=r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")]
type GitVersion = Annotated[
    str, StringConstraints(min_length=1, max_length=128, pattern=r"^[0-9]+\.[0-9]+[!-~]*$")
]
type Generation = Annotated[int, Field(ge=1, le=MAX_SAFE_INTEGER)]
type AbsolutePath = Annotated[
    str,
    StringConstraints(
        min_length=1, max_length=_ABSOLUTE_PATH_MAX_LENGTH, pattern=r"^/[^\x00-\x1f\x7f]*$"
    ),
]
# The tips of an overlay's negotiation are read from ``refs/remotes/<remote>/`` under the
# lender, so a name never climbs out of it.
type GitRemoteName = Annotated[
    str,
    StringConstraints(min_length=1, max_length=255, pattern=r"^[A-Za-z0-9_][A-Za-z0-9._/-]*$"),
    AfterValidator(_require_remote_name),
    Field(
        description=(
            "A Git remote name, as a path below refs/remotes. The pattern admits a name "
            "that climbs out of it; the model refuses '..', a trailing '/', and '//', "
            "which the compiled schema alone does not express."
        )
    ),
]


class _MachineRecord(BaseModel):
    """A record only Metabrowser writes: closed, immutable, and strictly typed."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class _UserRecord(BaseModel):
    """A user-owned record: known fields validate, unknown settings are kept."""

    model_config = ConfigDict(extra="allow", frozen=True, strict=True)


# ── config.yml ─────────────────────────────────────────────────────


type AliasEmail = Annotated[
    str,
    StringConstraints(min_length=3, max_length=254, pattern=CONTRIBUTOR_ALIAS_EMAIL_PATTERN),
]
type AliasLogin = Annotated[
    str,
    StringConstraints(min_length=1, max_length=100, pattern=CONTRIBUTOR_ALIAS_LOGIN_PATTERN),
]
type AliasRepo = Annotated[
    str,
    StringConstraints(min_length=3, max_length=140, pattern=CONTRIBUTOR_ALIAS_REPO_PATTERN),
]


class ContributorAliases(_MachineRecord):
    """Optional ``contributor_aliases`` block in ``config.yml`` (emails hashed in memory)."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        populate_by_name=True,
        serialize_by_alias=True,
    )

    global_aliases: dict[AliasEmail, AliasLogin] | None = Field(
        default=None,
        alias="global",
    )
    repos: dict[AliasRepo, dict[AliasEmail, AliasLogin]] | None = Field(
        default=None,
    )

    @model_serializer(mode="wrap")
    def _omit_unset_sections(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        dumped = cast(dict[str, Any], handler(self))
        for key in ("global", "repos"):
            if dumped.get(key) is None:
                dumped.pop(key, None)
        return dumped

    @model_validator(mode="after")
    def _validate_normalized_uniqueness_and_bounds(self) -> Self:
        total = 0
        if self.global_aliases is not None:
            seen_global: set[str] = set()
            for email in self.global_aliases:
                normalized = email.strip().lower()
                if normalized in seen_global:
                    raise ValueError(
                        "contributor_aliases.global contains duplicate case-insensitive email entries"
                    )
                seen_global.add(normalized)
            total += len(self.global_aliases)
        if self.repos is not None:
            seen_repos: set[str] = set()
            for raw_repo, entries in self.repos.items():
                _owner, _sep, repo_name = raw_repo.partition("/")
                if repo_name in (".", ".."):
                    raise ValueError('contributor_aliases.repos keys must use "owner/repo" syntax')
                normalized_repo = raw_repo.lower()
                if normalized_repo in seen_repos:
                    raise ValueError(
                        "contributor_aliases.repos contains duplicate case-insensitive repository keys"
                    )
                seen_repos.add(normalized_repo)
                seen_repo_emails: set[str] = set()
                for email in entries:
                    normalized = email.strip().lower()
                    if normalized in seen_repo_emails:
                        raise ValueError(
                            "contributor_aliases.repos contains duplicate case-insensitive email entries"
                        )
                    seen_repo_emails.add(normalized)
                total += len(entries)
        if total > CONTRIBUTOR_ALIASES_MAX_ENTRIES:
            raise ValueError(
                f"contributor_aliases may define at most {CONTRIBUTOR_ALIASES_MAX_ENTRIES} entries"
            )
        return self


class ConfigUpgrade(_UserRecord):
    """One Metabrowser release that migrated the application home."""

    version: MetabrowserVersion
    at: CanonicalTimestamp


class ApplicationConfig(_UserRecord):
    """``config.yml``: the user-owned application configuration.

    ``format`` names the home format this configuration was last published for.
    Migration publishes it last, so a layout ahead of its config marks an interrupted
    migration rather than a user edit.
    """

    format: LayoutFormat
    written_by: MetabrowserVersion
    upgrades: list[ConfigUpgrade]
    open_in: OpenInChoice | None = None
    """Where ``metab TARGET --present`` opens a target (:mod:`metabrowser.open_in`), a
    setting only the user writes; absent, which this release reads as ``auto``."""
    present_browser: bool | None = None
    """Whether ``--present`` may start a server for a browser
    (:func:`metabrowser.open_in.browser_delivery_allowed`), a setting only the user
    writes and no flag overrides; absent, which allows it."""

    inventory_max_files: (
        Annotated[int, Field(ge=INVENTORY_LIMIT.minimum, le=INVENTORY_LIMIT.maximum)] | None
    ) = None
    """Optional global discovery coverage override; absent uses INVENTORY_LIMIT.default."""

    contributor_aliases: ContributorAliases | None = None
    """Optional global and per-repository commit email to GitHub login overrides; emails
    are hashed immediately in memory via SHA-256 and never exposed on HTTP wire payloads."""

    @model_serializer(mode="wrap")
    def _unset_settings_have_no_key(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        dumped = cast(dict[str, Any], handler(self))
        for setting in ("open_in", "present_browser", "contributor_aliases"):
            if dumped.get(setting) is None:
                dumped.pop(setting, None)
        if dumped.get(INVENTORY_LIMIT.name) in (None, INVENTORY_LIMIT.default):
            dumped.pop(INVENTORY_LIMIT.name, None)
        return dumped

    @model_validator(mode="before")
    @classmethod
    def _refuse_credentials(cls, data: Any) -> Any:
        pending: list[object] = [data]
        while pending:
            current = pending.pop()
            if isinstance(current, dict):
                for key, value in cast(dict[object, object], current).items():
                    if isinstance(key, str) and _CREDENTIAL_KEY_RE.search(key):
                        raise ValueError(
                            "config.yml must not hold credentials; keep them in the Git or "
                            "provider credential store"
                        )
                    pending.append(value)
            elif isinstance(current, list):
                pending.extend(cast(list[object], current))
        return data


# ── layout.yml ───────────────────────────────────────────────


class CacheLayout(_MachineRecord):
    """``layout.yml``: the directory-semantics format of the cache."""

    format: LayoutFormat
    created_by: MetabrowserVersion


# ── sources/<slug>/ ──────────────────────────────────────────


class RepositorySource(_MachineRecord):
    """``source.yml``: the stable identity of one credential-free Git source."""

    id: Sha256Identity
    slug: SourceSlug
    display_url: SourceAddress
    clone_url: SourceAddress
    transport: GitTransport
    created_at: CanonicalTimestamp

    @model_validator(mode="after")
    def _identity_matches_its_material(self) -> Self:
        if source_identity(self.transport, self.clone_url) != self.id:
            raise ValueError("source id does not match its transport and clone URL")
        if not slug_matches_identity(self.slug, self.id):
            raise ValueError("source slug does not end in a base-36 digest suffix of its id")
        return self


class RepositorySourceState(_MachineRecord):
    """A source's ``state.yml``: optional recency bookkeeping, never a correctness input."""

    last_opened_at: CanonicalTimestamp | None


class RepositoryStoreAlias(_MachineRecord):
    """``store-alias.yml``: the generation-checked attachment from a source to a store."""

    source_id: Sha256Identity
    store_id: Sha256Identity
    generation: Generation
    updated_at: CanonicalTimestamp


# ── repos/<store-key>/ ───────────────────────────────────────


class StoreAcquisition(_MachineRecord):
    """How a store's Git database was first populated: a fetch of every object."""

    git_version: GitVersion
    object_format: ObjectFormat


class StoreLender(_MachineRecord):
    """The checkout an overlay store borrows objects from.

    ``objects`` is the directory ``objects/info/alternates`` names, which for a linked
    worktree is the common directory's. ``checkout`` is what is shown, the checkout's
    root when the store was created, and ``remote`` the remote of that checkout whose
    identity is the source's, whose ``refs/remotes/<remote>/`` are the tips a fetch
    negotiates from.
    """

    objects: AbsolutePath
    checkout: AbsolutePath
    remote: GitRemoteName


class RepositoryStore(_MachineRecord):
    """``store.yml``: identity and acquisition metadata of a Git database.

    A store that borrows objects from a checkout has ``lender``. Absent means a full
    store, as every store written before overlays existed is. Only ``--checkout`` naming
    a new place for a lender that has gone rewrites this record.
    """

    id: Sha256Identity
    created_at: CanonicalTimestamp
    acquisition: StoreAcquisition
    lender: StoreLender | None = None

    @model_serializer(mode="wrap")
    def _full_store_has_no_lender_key(
        self, handler: SerializerFunctionWrapHandler
    ) -> dict[str, Any]:
        dumped = cast(dict[str, Any], handler(self))
        if dumped.get("lender") is None:
            dumped.pop("lender", None)
        return dumped


type RecordedOutcome = Literal[
    "succeeded",
    "default_branch_unknown",
    "origin_unavailable",
    "fetch_failed",
    "validation_failed",
    "not_found_or_private",
    "network_unreachable",
    "connection_interrupted",
    "tls_failed",
    "timed_out",
    "server_error",
    "rate_limited",
    "proxy_auth_required",
    "ref_case_collision",
]


class StoreOperation(_MachineRecord):
    """The last Git operation that finished against a store, and how, by name.

    A refresh records its typed outcome, so a later start reports what happened rather
    than a bare failure. ``default_branch_unknown`` fetched everything but found no
    branch at the origin's HEAD. An https origin's failure is named by what Git
    reported (``not_found_or_private`` through ``proxy_auth_required``), and
    ``ref_case_collision`` names an origin whose refs differ only in letter case on a
    case-insensitive store. An outcome that says why no fetch ran in one process, such
    as another process refreshing the store, is not recorded.
    """

    kind: Literal["acquire", "refresh"]
    outcome: RecordedOutcome
    at: CanonicalTimestamp


class RepositoryStoreState(_MachineRecord):
    """A store's ``state.yml``: mutable Git observations, replaced atomically."""

    default_remote_ref: GitRefName | None
    default_revision: GitObjectId | None
    last_fetch_at: CanonicalTimestamp | None
    last_operation: StoreOperation

    @model_validator(mode="after")
    def _revision_needs_its_ref(self) -> Self:
        if (self.default_remote_ref is None) != (self.default_revision is None):
            raise ValueError("a default revision and its remote ref are recorded together")
        return self


__all__ = [
    "CACHE_LAYOUT_CONTRACT_ID",
    "CONFIG_CONTRACT_ID",
    "LAYOUT_FORMAT_PATTERN",
    "MAX_SAFE_INTEGER",
    "REPOSITORY_SOURCE_CONTRACT_ID",
    "REPOSITORY_SOURCE_STATE_CONTRACT_ID",
    "REPOSITORY_STORE_ALIAS_CONTRACT_ID",
    "REPOSITORY_STORE_CONTRACT_ID",
    "REPOSITORY_STORE_STATE_CONTRACT_ID",
    "ApplicationConfig",
    "CacheLayout",
    "ConfigUpgrade",
    "ContributorAliases",
    "RecordedOutcome",
    "RepositorySource",
    "RepositorySourceState",
    "RepositoryStore",
    "RepositoryStoreAlias",
    "RepositoryStoreState",
    "StoreAcquisition",
    "StoreLender",
    "StoreOperation",
    "canonical_now",
]
