"""Consumer-agnostic activity source protocol and runtime registration seam.

Core code in :mod:`metabrowser.updates` never imports any provider or built-in plugin
module. Downstream plugins contribute changes either through
:class:`~metabrowser.cache.providers.RepositoryProvider` (discovered lazily after
confirming a Git repository) or by registering an :class:`UpdateSource` /
:class:`UpdateSourceProvider` here at runtime.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Final, Protocol, runtime_checkable

from metabrowser.objects.common import Actor, ChangeTotals, ObjectHeader, Reference
from metabrowser.settings import UPDATES_GAP_S
from metabrowser.updates.models import SourceCoverage, UpdatesScope, UpdatesWindow

if TYPE_CHECKING:
    from metabrowser.git.process import GitLocation
    from metabrowser.git.repo import RepoContext

_TOKEN_RE: Final = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")


@dataclass(frozen=True, slots=True)
class PullContext:
    """Lightweight pull-request interval metadata for Rule R5 open-PR push annotation.

    Emitted by pull-request sources for cached PRs whose lifecycle spans the query window,
    even when ``created_at`` predates ``since_s``.
    """

    number: int
    title: str
    head_ref: str
    created_at: int
    ended_at: int | None = None
    head_oid: str | None = None


@dataclass(frozen=True, slots=True)
class UpdateChange:
    """One atomic activity change yielded by an :class:`UpdateSource`.

    Standalone changes (``clumping=False``) project directly to :class:`EventRow`.
    Clumping changes (``clumping=True``) group by ``subject`` inside fixed UTC-aligned
    spans and per-source gaps into :class:`UpdateRow` entries. Pairing metadata fields
    (``commit_oid``, ``parent_ids``, ``on_default_branch``, ``merge_commit_oid``,
    ``pull_number``, ``pull_head_oid``, ``pull_base_ref``, ``is_activity_merge``,
    ``head_ref``, ``tag_name``, ``before_oid``, ``after_oid``, ``is_draft``,
    ``is_fork_head``, ``pull_created_at``, ``pull_closed_at``, ``stack_number``,
    ``stack_pulls``, ``stack_open``, ``stack_base_ref``, ``comments_count``) are consumed
    strictly by :mod:`metabrowser.updates.subsumption` and :mod:`metabrowser.updates.clump`
    and are never emitted raw.
    """

    source_id: str
    subject: Reference
    at: int
    kind: str
    title: str
    href: str
    actor: Actor | None = None
    clumping: bool = False
    gap_s: int = UPDATES_GAP_S
    count_key: str | None = None
    member: Reference | None = None
    member_summary: ObjectHeader | None = None
    detail: Mapping[str, Any] = field(default_factory=dict)
    changes: ChangeTotals | None = None
    tie_key: str = ""
    update_title: str | None = None
    update_href: str | None = None
    # Pairing and subsumption metadata consumed by subsumption.py / clump.py.
    commit_oid: str | None = None
    parent_ids: tuple[str, ...] = ()
    on_default_branch: bool = False
    merge_commit_oid: str | None = None
    pull_number: int | None = None
    pull_head_oid: str | None = None
    pull_base_ref: str | None = None
    is_activity_merge: bool = False
    head_ref: str | None = None
    tag_name: str | None = None
    before_oid: str | None = None
    after_oid: str | None = None
    is_draft: bool = False
    is_fork_head: bool = False
    pull_created_at: int | None = None
    pull_closed_at: int | None = None
    stack_number: int | None = None
    stack_pulls: tuple[int, ...] = ()
    stack_open: bool | None = None
    stack_base_ref: str | None = None
    comments_count: int | None = None


@dataclass(frozen=True, slots=True)
class UpdateSourceRequest:
    """Normalized query context passed to every :class:`UpdateSource`."""

    location: GitLocation | None
    repo_context: RepoContext | None
    window: UpdatesWindow
    scope: UpdatesScope
    since_s: int | None
    until_s: int | None
    now_s: int
    default_branch: str | None = None
    served_ref: str | None = None
    sync: bool = False
    ref_state: str | None = None
    default_branch_tip: str | None = None
    # Half-open upper bound (``committed_at < commits_until_s``) set during multi-span
    # Git continuation past ``UPDATES_COMMITS_CAP``.
    commits_until_s: int | None = None


@dataclass(frozen=True, slots=True)
class UpdateSourceResult:
    """Output of one :class:`UpdateSource` read."""

    coverage: SourceCoverage
    changes: tuple[UpdateChange, ...] = ()
    truncated: bool = False
    token: str = ""
    actor_map: Mapping[str, Actor] = field(default_factory=dict)
    actor_aliases: Mapping[str, frozenset[str]] = field(default_factory=dict)
    supersedes_kinds: frozenset[tuple[str, str]] = field(default_factory=frozenset)
    memoizable: bool | None = None
    oldest_kept_ts: int | None = None
    pull_contexts: tuple[PullContext, ...] = ()

    def __post_init__(self) -> None:
        if self.memoizable is None:
            object.__setattr__(
                self, "memoizable", getattr(self.coverage, "state", None) != "failed"
            )


class UpdateSource(Protocol):
    """One read-only source of activity changes for ``GET /api/updates``."""

    @property
    def id(self) -> str:
        """Canonical lowercase hyphenated source identifier token."""
        ...

    @property
    def kinds(self) -> frozenset[str]:
        """Event/update kind tokens this source may emit."""
        ...

    async def read(self, query: UpdateSourceRequest) -> UpdateSourceResult:
        """Read activity changes and coverage for *query*. Must be read-only and bounded."""
        ...


@runtime_checkable
class CacheableUpdateSource(UpdateSource, Protocol):
    """Optional extension for an :class:`UpdateSource` supplying a read-only cache token."""

    async def cache_token(self, query: UpdateSourceRequest) -> str | None:
        """Return a deterministic read-only token for *query*, or ``None`` to skip memoization.

        During the pre-compose cache probe in ``GET /api/updates``, ``query.default_branch``
        and ``query.default_branch_tip`` are intentionally ``None`` so memo hits avoid
        spawning ``git for-each-ref``; implementations must not assume they are populated.
        """
        ...


async def source_cache_token(source: UpdateSource, query: UpdateSourceRequest) -> str | None:
    """Return *source*'s read-only cache token when implemented, else ``None``."""
    if not isinstance(source, CacheableUpdateSource):
        return None
    token = await source.cache_token(query)
    return token if isinstance(token, str) else None


class UpdateSourceProvider(Protocol):
    """Factory that contributes request-scoped :class:`UpdateSource` instances for an app."""

    async def provide(self, app: Any) -> tuple[UpdateSource, ...]:
        """Return zero or more :class:`UpdateSource` instances for *app*."""
        ...


_REGISTERED_SOURCES: dict[str, UpdateSource] = {}
_REGISTERED_PROVIDERS: dict[str, UpdateSourceProvider] = {}


def _validate_token(token: str, *, what: str) -> None:
    if not token or len(token) > 64 or _TOKEN_RE.fullmatch(token) is None:
        raise ValueError(f"invalid {what} token: {token!r}")


def register_update_source(source: UpdateSource) -> None:
    """Register a runtime :class:`UpdateSource` by its canonical ``id``."""
    _validate_token(source.id, what="update source id")
    for kind in source.kinds:
        _validate_token(kind, what="update kind")
    _REGISTERED_SOURCES[source.id] = source


def unregister_update_source(source_id: str) -> None:
    """Remove a previously registered :class:`UpdateSource`, if present."""
    _REGISTERED_SOURCES.pop(source_id, None)


def registered_update_sources() -> tuple[UpdateSource, ...]:
    """Return every runtime-registered :class:`UpdateSource` in registration order."""
    return tuple(_REGISTERED_SOURCES.values())


def register_update_source_provider(name: str, provider: UpdateSourceProvider) -> None:
    """Register a runtime :class:`UpdateSourceProvider` factory by canonical *name*."""
    _validate_token(name, what="update source provider name")
    _REGISTERED_PROVIDERS[name] = provider


def unregister_update_source_provider(name: str) -> None:
    """Remove a previously registered :class:`UpdateSourceProvider`, if present."""
    _REGISTERED_PROVIDERS.pop(name, None)


def registered_update_source_providers() -> tuple[UpdateSourceProvider, ...]:
    """Return every runtime-registered :class:`UpdateSourceProvider` in registration order."""
    return tuple(_REGISTERED_PROVIDERS.values())


def clear_registered_update_sources() -> None:
    """Clear all runtime-registered sources and providers (intended for isolated tests)."""
    _REGISTERED_SOURCES.clear()
    _REGISTERED_PROVIDERS.clear()


__all__ = [
    "CacheableUpdateSource",
    "PullContext",
    "UpdateChange",
    "UpdateSource",
    "UpdateSourceProvider",
    "UpdateSourceRequest",
    "UpdateSourceResult",
    "clear_registered_update_sources",
    "register_update_source",
    "register_update_source_provider",
    "registered_update_source_providers",
    "registered_update_sources",
    "source_cache_token",
    "unregister_update_source",
    "unregister_update_source_provider",
]
