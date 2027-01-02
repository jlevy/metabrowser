"""Strict declarative remote manifest validation and deterministic overlay ownership.

Remote manifests returned over ``mb-backend/v1`` are validated against a strict
declarative subset **before** any import-capable resolver sees them: every field
that imports or executes host-side Python or local binaries is rejected.
Built-in plugin names, ``(kind, view_id)`` slots, log-adapter names, and
table-source kinds are non-overridable; conflicts across active backends are
resolved deterministically by canonical ``(backend_id, plugin_name)`` order,
independent of enable or startup timing.
"""

from __future__ import annotations

import hashlib
import json
import re
import tomllib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from pydantic import ValidationError

from metabrowser.backends.protocol import (
    BackendAssetEntry,
    BackendPluginDeclaration,
    validate_backend_id,
)
from metabrowser.file_kinds import VIEW_REGISTRY
from metabrowser.plugin_loader.discovery import LoadedPlugin
from metabrowser.plugin_loader.manifest import (
    PLUGIN_SDK_VERSION,
    PluginManifest,
)

# Bounded Cargo-style MAJOR.MINOR[.PATCH] SDK parser used ahead of Pydantic's
# extra="forbid" schema check so manifests targeting a newer SDK report an
# actionable upgrade diagnostic rather than an unknown-field error.
_SDK_VERSION_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^(0|[1-9][0-9]{0,3})\.(0|[1-9][0-9]{0,3})(?:\.(0|[1-9][0-9]{0,3}))?$"
)

# Raw top-level and nested TOML keys forbidden in remote backend manifests.
_FORBIDDEN_TOP_LEVEL_KEYS: Final[frozenset[str]] = frozenset({"external_tool"})
_FORBIDDEN_PLUGIN_KEYS: Final[frozenset[str]] = frozenset({"register", "availability"})
_FORBIDDEN_HOOK_KEYS: Final[frozenset[str]] = frozenset({"sidekick"})
_FORBIDDEN_TABLE_KEYS: Final[frozenset[str]] = frozenset({"adapter", "offer", "directory_offer"})


def _parse_sdk_version(raw: str) -> tuple[int, int, int] | None:
    match = _SDK_VERSION_PATTERN.fullmatch(raw)
    if match is None:
        return None
    return (
        int(match.group(1)),
        int(match.group(2)),
        int(match.group(3)) if match.group(3) is not None else 0,
    )


def _sdk_version_compatible(required: tuple[int, int, int], host: tuple[int, int, int]) -> bool:
    if required[0] == 0:
        return host[0] == 0 and host[1] == required[1] and host[2] >= required[2]
    return host[0] == required[0] and (host[1], host[2]) >= (required[1], required[2])


def _check_raw_sdk_version(data: Mapping[str, Any]) -> str | None:
    host = _parse_sdk_version(PLUGIN_SDK_VERSION)
    if host is None:
        raise ValueError(f"invalid host plugin SDK version: {PLUGIN_SDK_VERSION!r}")
    plugin_table = data.get("plugin")
    if not isinstance(plugin_table, Mapping):
        return None
    raw_sdk = plugin_table.get("sdk_version")
    if not isinstance(raw_sdk, str):
        return None
    parsed = _parse_sdk_version(raw_sdk)
    if parsed is None:
        return (
            f"remote plugin manifest declares invalid sdk_version {raw_sdk!r}; "
            f"expected MAJOR.MINOR[.PATCH] compatible with {PLUGIN_SDK_VERSION!r}"
        )
    if _sdk_version_compatible(parsed, host):
        return None
    action = (
        "update Metabrowser to a newer release"
        if parsed > host
        else "update the plugin for the current SDK and set sdk_version accordingly"
    )
    return (
        f"remote plugin manifest targets plugin SDK {raw_sdk!r}, "
        f"but this Metabrowser provides {PLUGIN_SDK_VERSION!r}; {action}"
    )


def _check_raw_forbidden_callables(data: Mapping[str, Any]) -> list[str]:
    """Reject every Python-callable or host-execution key before Pydantic runs."""
    problems: list[str] = []
    for key in sorted(_FORBIDDEN_TOP_LEVEL_KEYS):
        if key in data:
            problems.append(f"remote manifest forbids top-level [[{key}]]")
    plugin_table = data.get("plugin")
    if isinstance(plugin_table, Mapping):
        for key in sorted(_FORBIDDEN_PLUGIN_KEYS):
            if key in plugin_table:
                problems.append(f"remote manifest forbids [plugin].{key}")
    hooks = data.get("data_hook")
    if isinstance(hooks, list):
        for idx, hook in enumerate(hooks):
            if isinstance(hook, Mapping):
                for key in sorted(_FORBIDDEN_HOOK_KEYS):
                    if key in hook:
                        problems.append(f"remote manifest forbids [[data_hook]][{idx}].{key}")
    tables = data.get("table_source")
    if isinstance(tables, list):
        for idx, table in enumerate(tables):
            if isinstance(table, Mapping):
                for key in sorted(_FORBIDDEN_TABLE_KEYS):
                    if key in table:
                        problems.append(f"remote manifest forbids [[table_source]][{idx}].{key}")
    return problems


class RemoteManifestError(ValueError):
    """Raised when a remote backend plugin manifest fails declarative validation."""


@dataclass(frozen=True, slots=True)
class RemoteLoadedPlugin:
    """Validated remote plugin served over ``mb-backend/v1``.

    Intentionally carries ``backend_id`` and an explicit ``assets`` inventory
    rather than a host filesystem ``static_root`` so static serving and hooks
    can never fall through to host disk reads.
    """

    backend_id: str
    name: str
    manifest: PluginManifest
    assets: Mapping[str, BackendAssetEntry]
    manifest_sha256: str
    assets_digest: str

    @property
    def source(self) -> str:
        return f"backend:{self.backend_id}"

    @property
    def canonical_key(self) -> tuple[str, str]:
        return (self.backend_id, self.name)

    def asset_entry(self, relative_path: str) -> BackendAssetEntry | None:
        return self.assets.get(relative_path)


def _compute_assets_digest(assets: Sequence[BackendAssetEntry]) -> str:
    canonical = [
        {"path": entry.path, "sha256": entry.sha256, "bytes": entry.bytes}
        for entry in sorted(assets, key=lambda item: item.path)
    ]
    raw = json.dumps(canonical, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def parse_remote_plugin_declaration(
    backend_id: str,
    declaration: BackendPluginDeclaration,
) -> RemoteLoadedPlugin:
    """Parse and validate one remote plugin declaration from ``GET /_mb/manifest``.

    Checks raw TOML for forbidden Python-callable fields and pre-schema SDK
    compatibility before Pydantic runs, then validates manifest consistency in
    strict remote mode and ensures declared browser assets exist in the asset
    inventory.
    """
    validated_backend_id = validate_backend_id(backend_id)
    try:
        raw_data = tomllib.loads(declaration.manifest_toml)
    except tomllib.TOMLDecodeError as exc:
        raise RemoteManifestError(
            f"backend '{validated_backend_id}' plugin '{declaration.name}' has invalid TOML"
        ) from exc

    sdk_problem = _check_raw_sdk_version(raw_data)
    if sdk_problem is not None:
        raise RemoteManifestError(
            f"backend '{validated_backend_id}' plugin '{declaration.name}': {sdk_problem}"
        )

    forbidden = _check_raw_forbidden_callables(raw_data)
    if forbidden:
        raise RemoteManifestError(
            f"backend '{validated_backend_id}' plugin '{declaration.name}' rejected: "
            + "; ".join(forbidden)
        )

    # Normalize patch-compatible sdk_version to host PLUGIN_SDK_VERSION only after
    # our strict pre-schema caret check accepted it, so PluginManifest's exact
    # equality check accepts same-minor patches cleanly.
    normalized_data = dict(raw_data)
    if isinstance(raw_data.get("plugin"), Mapping):
        plugin_copy = dict(raw_data["plugin"])
        if isinstance(plugin_copy.get("sdk_version"), str):
            plugin_copy["sdk_version"] = PLUGIN_SDK_VERSION
        normalized_data["plugin"] = plugin_copy

    try:
        manifest = PluginManifest.model_validate(normalized_data)
    except ValidationError as exc:
        raise RemoteManifestError(
            f"backend '{validated_backend_id}' plugin '{declaration.name}' failed manifest "
            "schema validation"
        ) from exc

    if manifest.plugin.name != declaration.name:
        raise RemoteManifestError(
            f"backend '{validated_backend_id}' manifest declares plugin name "
            f"{manifest.plugin.name!r} but envelope named {declaration.name!r}"
        )

    problems = manifest.validate_consistency(remote=True)
    asset_map = {entry.path: entry for entry in declaration.assets}
    if "index.js" not in asset_map:
        problems.append(
            f"remote plugin '{manifest.plugin.name}' asset inventory must include 'index.js'"
        )
    for script in manifest.plugin.extra_scripts:
        if script not in asset_map:
            problems.append(
                f"remote plugin '{manifest.plugin.name}' extra_scripts entry {script!r} "
                "is missing from manifest asset inventory"
            )
    for style in manifest.plugin.extra_styles:
        if style not in asset_map:
            problems.append(
                f"remote plugin '{manifest.plugin.name}' extra_styles entry {style!r} "
                "is missing from manifest asset inventory"
            )

    if problems:
        raise RemoteManifestError(
            f"backend '{validated_backend_id}' plugin '{declaration.name}' has "
            f"{len(problems)} problem(s): " + "; ".join(problems)
        )

    manifest_sha256 = hashlib.sha256(declaration.manifest_toml.encode("utf-8")).hexdigest()
    assets_digest = _compute_assets_digest(declaration.assets)
    return RemoteLoadedPlugin(
        backend_id=validated_backend_id,
        name=manifest.plugin.name,
        manifest=manifest,
        assets=asset_map,
        manifest_sha256=manifest_sha256,
        assets_digest=assets_digest,
    )


@dataclass(frozen=True, slots=True)
class RemoteOverlayResolution:
    """Deterministic result of combining base plugins with active remote plugins."""

    accepted: tuple[RemoteLoadedPlugin, ...]
    diagnostics: tuple[str, ...]
    overlay_digest: str


def compute_overlay_digest(remote_plugins: Sequence[RemoteLoadedPlugin]) -> str:
    """Compute a restart-stable content fingerprint for active remote plugins.

    Returns ``"base"`` when no remote plugins are active.
    """
    if not remote_plugins:
        return "base"
    canonical = [
        {
            "backend_id": plugin.backend_id,
            "name": plugin.name,
            "manifest_sha256": plugin.manifest_sha256,
            "assets_digest": plugin.assets_digest,
        }
        for plugin in sorted(remote_plugins, key=lambda item: item.canonical_key)
    ]
    raw = json.dumps(canonical, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:24]


def _resolve_combined_requirements(
    base_plugins: Sequence[LoadedPlugin],
    remote_plugins: Sequence[RemoteLoadedPlugin],
) -> tuple[list[RemoteLoadedPlugin], list[str]]:
    """Recompute ``requires`` graph across base + remote plugins.

    Base plugins are never refused by remote plugins; any remote plugin whose
    ``requires`` names a missing or refused provider (or participates in a cycle)
    is cleanly suspended with a diagnostic message.
    """
    base_names = {plugin.name for plugin in base_plugins}
    remote_by_name = {plugin.name: plugin for plugin in remote_plugins}
    requires_map: dict[str, tuple[str, ...]] = {
        plugin.name: tuple(plugin.manifest.plugin.requires) for plugin in base_plugins
    }
    for plugin in remote_plugins:
        requires_map[plugin.name] = tuple(plugin.manifest.plugin.requires)

    refused: dict[str, str] = {}

    def find_cycle(start: str) -> list[str] | None:
        previous: dict[str, str] = {}
        frontier = [start]
        while frontier:
            following: list[str] = []
            for current in frontier:
                for provider in requires_map.get(current, ()):
                    if provider == start:
                        chain = [current]
                        while chain[-1] != start:
                            chain.append(previous[chain[-1]])
                        return [*reversed(chain), start]
                    if provider in requires_map and provider not in previous:
                        previous[provider] = current
                        following.append(provider)
            frontier = following
        return None

    for plugin in remote_plugins:
        cycle = find_cycle(plugin.name)
        if cycle is not None:
            refused[plugin.name] = (
                f"remote plugin '{plugin.name}' (backend '{plugin.backend_id}') is refused: "
                "its requirements form a cycle, " + " -> ".join(cycle)
            )

    changed = True
    while changed:
        changed = False
        for plugin in remote_plugins:
            if plugin.name in refused:
                continue
            for provider in plugin.manifest.plugin.requires:
                if provider in base_names:
                    continue
                if provider not in remote_by_name:
                    cause = "which is not active"
                elif provider in refused:
                    cause = "which was refused"
                else:
                    continue
                refused[plugin.name] = (
                    f"remote plugin '{plugin.name}' (backend '{plugin.backend_id}') is suspended: "
                    f"it requires '{provider}', {cause}"
                )
                changed = True
                break

    kept = [plugin for plugin in remote_plugins if plugin.name not in refused]
    return kept, list(refused.values())


def resolve_remote_overlay(
    base_plugins: Sequence[LoadedPlugin],
    candidates: Sequence[RemoteLoadedPlugin],
    *,
    builtin_log_adapters: Iterable[str] = (),
    remote_log_adapters: Mapping[tuple[str, str], Sequence[str]] | None = None,
) -> RemoteOverlayResolution:
    """Resolve active remote plugins deterministically on top of *base_plugins*.

    Guarantees:
    - Built-in/base plugin names, ``(kind, view_id)`` slots (including
      ``VIEW_REGISTRY`` entries), log-adapter names, and table-source kinds
      cannot be shadowed by remote backends.
    - Across remote backends, conflicts are settled in canonical
      ``(backend_id, plugin_name)`` order, independent of enable or startup order.
    - ``requires`` is recomputed over the final kept set so disappearing
      providers cleanly suspend dependent remote plugins.
    """
    diagnostics: list[str] = []

    protected_plugin_names: set[str] = {plugin.name for plugin in base_plugins}
    protected_view_slots: set[tuple[str, str]] = {
        (kind, str(view["id"]))
        for kind, views in VIEW_REGISTRY.items()
        for view in views
        if "id" in view
    }
    protected_table_kinds: set[str] = set()
    for base in base_plugins:
        for view in base.manifest.view:
            protected_view_slots.add((view.kind, view.id))
        for ts in base.manifest.table_source:
            protected_table_kinds.add(ts.kind)
    protected_adapters: set[str] = set(builtin_log_adapters)

    claimed_plugins: dict[str, str] = {}
    claimed_view_slots: dict[tuple[str, str], tuple[str, str]] = {}
    claimed_table_kinds: dict[str, tuple[str, str]] = {}
    claimed_adapters: dict[str, tuple[str, str]] = {}

    accepted_pre_req: list[RemoteLoadedPlugin] = []
    ordered_candidates = sorted(candidates, key=lambda item: item.canonical_key)

    for candidate in ordered_candidates:
        owner = candidate.canonical_key
        declared_adapters = [spec.id for spec in candidate.manifest.log_adapter]
        extra_adapters = (
            list(remote_log_adapters.get(owner, ())) if remote_log_adapters is not None else []
        )
        adapter_names = tuple(dict.fromkeys((*declared_adapters, *extra_adapters)))
        conflict_reasons: list[str] = []

        if candidate.name in protected_plugin_names:
            conflict_reasons.append(f"cannot shadow built-in/base plugin '{candidate.name}'")
        elif candidate.name in claimed_plugins:
            conflict_reasons.append(
                f"plugin name '{candidate.name}' is already owned by backend "
                f"'{claimed_plugins[candidate.name]}'"
            )

        for view in candidate.manifest.view:
            slot = (view.kind, view.id)
            if slot in protected_view_slots:
                conflict_reasons.append(
                    f"cannot override built-in/base view slot ({view.kind!r}, {view.id!r})"
                )
            elif slot in claimed_view_slots:
                prior_backend, prior_plugin = claimed_view_slots[slot]
                conflict_reasons.append(
                    f"view slot ({view.kind!r}, {view.id!r}) is already owned by "
                    f"{prior_backend}:{prior_plugin}"
                )

        for ts in candidate.manifest.table_source:
            if ts.kind in protected_table_kinds:
                conflict_reasons.append(
                    f"cannot override built-in/base table_source kind '{ts.kind}'"
                )
            elif ts.kind in claimed_table_kinds:
                prior_backend, prior_plugin = claimed_table_kinds[ts.kind]
                conflict_reasons.append(
                    f"table_source kind '{ts.kind}' is already owned by "
                    f"{prior_backend}:{prior_plugin}"
                )

        for adapter in adapter_names:
            if adapter in protected_adapters:
                conflict_reasons.append(f"cannot override built-in log adapter '{adapter}'")
            elif adapter in claimed_adapters:
                prior_backend, prior_plugin = claimed_adapters[adapter]
                conflict_reasons.append(
                    f"log adapter '{adapter}' is already owned by {prior_backend}:{prior_plugin}"
                )

        if conflict_reasons:
            diagnostics.append(
                f"remote plugin '{candidate.name}' (backend '{candidate.backend_id}') rejected: "
                + "; ".join(conflict_reasons)
            )
            continue

        claimed_plugins[candidate.name] = candidate.backend_id
        for view in candidate.manifest.view:
            claimed_view_slots[(view.kind, view.id)] = owner
        for ts in candidate.manifest.table_source:
            claimed_table_kinds[ts.kind] = owner
        for adapter in adapter_names:
            claimed_adapters[adapter] = owner
        accepted_pre_req.append(candidate)

    kept, req_diagnostics = _resolve_combined_requirements(base_plugins, accepted_pre_req)
    diagnostics.extend(req_diagnostics)
    return RemoteOverlayResolution(
        accepted=tuple(kept),
        diagnostics=tuple(diagnostics),
        overlay_digest=compute_overlay_digest(kept),
    )


def merge_views_non_overridable(
    base_views: Iterable[Mapping[str, Any]],
    remote_views: Iterable[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Append remote view entries without ever replacing an existing base view ID."""
    out = [dict(view) for view in base_views]
    existing_ids = {str(view["id"]) for view in out if "id" in view}
    for view in remote_views:
        view_id = str(view["id"])
        if view_id in existing_ids:
            continue
        existing_ids.add(view_id)
        out.append(dict(view))
    return out
