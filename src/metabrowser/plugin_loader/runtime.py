"""Per-source immutable plugin runtime snapshots and single-owner ``BackendManager``.

Separates static base plugins (built-in, entry-point, operator ``--plugins-dir``)
from the dynamic worktree backend overlay:

- ``base_snapshot`` is immutable and never contains remote backend plugins.
  Pinned Git revisions, ``--untrusted`` / ``--no-active-content`` sessions, and
  Git mirrors always resolve ``base_snapshot`` and make zero remote backend calls.
- ``worktree_snapshot`` is built atomically by :class:`BackendManager` under one
  ``asyncio.Lock`` with monotonic ``attempt_id`` guards so stale handshakes from
  cancelled or superseded attaches never publish after a detach or disable.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from metabrowser.asset_stamps import StampedTree
from metabrowser.backends.client import BackendClient
from metabrowser.backends.protocol import (
    BackendEndpoint,
    BackendError,
    BackendHealth,
    BackendManifestResponse,
    redact_secrets,
    validate_backend_id,
)
from metabrowser.backends.remote_manifest import (
    RemoteLoadedPlugin,
    RemoteManifestError,
    merge_views_non_overridable,
    parse_remote_plugin_declaration,
    resolve_remote_overlay,
)
from metabrowser.capabilities import Capabilities, get_capabilities
from metabrowser.file_kinds import VIEW_REGISTRY
from metabrowser.plugin_loader.classify import (
    CompiledKindRule,
    FileContext,
    build_classifier,
    classify_magic,
    collect_folder_markers,
)
from metabrowser.plugin_loader.discovery import LoadedPlugin
from metabrowser.plugin_loader.manifest import LogAdapterMatchHead, merge_views, view_entry
from metabrowser.plugin_loader.static_assets import (
    DirectoryOffer,
    FileOffer,
    FolderOffer,
    plugin_asset_prefix,
    resolve_directory_offers,
    resolve_file_offers,
    resolve_folder_offers,
)
from metabrowser.source import SourceSession, as_git_revision_subject, get_source_session
from metabrowser.tree import set_folder_markers
from metabrowser.tree_sources import qualified_source

if TYPE_CHECKING:
    from starlette.requests import Request

    from metabrowser.cache.providers import SubsystemHealth

LOG = logging.getLogger(__name__)

BackendState = Literal[
    "discovered",
    "approved",
    "starting",
    "running",
    "degraded",
    "failed",
    "disabled",
    "revoked",
    "stopped",
]

BACKEND_LOG_RING_CAPACITY = 200


def _utc_now_iso() -> str:
    return datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True, slots=True)
class RemoteHookTarget:
    """Routing metadata for one remote plugin ``[[data_hook]]``."""

    backend_id: str
    plugin_name: str
    route: str
    methods: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RemoteLogAdapterTarget:
    """Routing and declarative head-matching metadata for one remote ``[[log_adapter]]``."""

    backend_id: str
    plugin_name: str
    adapter_id: str
    label: str
    match_head: LogAdapterMatchHead


@dataclass(frozen=True, slots=True)
class PluginRuntimeSnapshot:
    """Frozen snapshot of active plugins, classifiers, views, and backend clients.

    Requests capture one snapshot at entry so classification, views, ETags,
    and hook proxying stay internally consistent even when backends attach or
    detach concurrently.
    """

    server_instance_id: str
    generation: int
    overlay_digest: str
    base_plugins: tuple[LoadedPlugin, ...]
    remote_plugins: tuple[RemoteLoadedPlugin, ...]
    base_plugins_by_name: Mapping[str, LoadedPlugin]
    remote_plugins_by_name: Mapping[str, RemoteLoadedPlugin]
    asset_trees: Mapping[str, StampedTree]
    kind_rules: tuple[CompiledKindRule, ...]
    binary_kind_rules: tuple[CompiledKindRule, ...]
    classify: Callable[[FileContext], str | None]
    classify_binary: Callable[[FileContext], str | None]
    views_by_kind: Mapping[str, tuple[dict[str, Any], ...]]
    folder_offers: Mapping[str, FolderOffer | None]
    directory_offers: Mapping[str, DirectoryOffer | None]
    file_offers: Mapping[tuple[str, str], FileOffer | None]
    file_offer_kinds: frozenset[str]
    folder_view_before: Mapping[str, str | None]
    container_kinds: Mapping[str, dict[str, str]]
    container_exts: Mapping[str, dict[str, str]]
    folder_markers: frozenset[str]
    backend_clients: Mapping[str, BackendClient]
    remote_hooks: Mapping[tuple[str, str], RemoteHookTarget]
    remote_table_sources: Mapping[str, tuple[str, str]]
    remote_log_adapters: Mapping[str, RemoteLogAdapterTarget]
    diagnostics: tuple[str, ...] = ()

    def match_remote_log_adapter(self, head_lines: Sequence[str]) -> RemoteLogAdapterTarget | None:
        """Evaluate remote ``[[log_adapter]]`` head predicates in canonical order."""
        if not self.remote_log_adapters:
            return None
        for adapter_id in sorted(
            self.remote_log_adapters,
            key=lambda key: (
                self.remote_log_adapters[key].backend_id,
                self.remote_log_adapters[key].plugin_name,
                key,
            ),
        ):
            target = self.remote_log_adapters[adapter_id]
            if target.match_head.matches_head(head_lines):
                return target
        return None

    @property
    def has_remote_overlay(self) -> bool:
        return bool(self.remote_plugins)

    @property
    def all_plugins(self) -> tuple[LoadedPlugin | RemoteLoadedPlugin, ...]:
        return (*self.base_plugins, *self.remote_plugins)

    def remote_stamp_digest(self, plugin: RemoteLoadedPlugin) -> str:
        """16-hex content stamp matching ``asset_stamps.split_stamp``."""
        return plugin.assets_digest[:16]

    def offered_view_plugins(self) -> dict[str, dict[str, str]]:
        """Map ``kind -> {view_id: plugin_name}`` for offer-gated base views."""
        unconditional: dict[str, set[str]] = {}
        for plugin in self.all_plugins:
            for kind in plugin.manifest.kind:
                unconditional.setdefault(kind.id, set()).add(plugin.name)
            for view in plugin.manifest.view:
                if view.offer is None and view.directory_offer is None:
                    unconditional.setdefault(view.kind, set()).add(plugin.name)
        offered: dict[str, dict[str, str]] = {}
        for plugin in self.base_plugins:
            for view in plugin.manifest.view:
                if (view.offer is not None or view.directory_offer is not None) and (
                    plugin.name not in unconditional.get(view.kind, ())
                ):
                    offered.setdefault(view.kind, {})[view.id] = plugin.name
        return offered

    def build_asset_config_payload(self) -> dict[str, object]:
        """Build the browser's plugin asset table (for inline shell bootstrap and ``/api/plugins/assets``)."""
        plugins: dict[str, dict[str, object]] = {}
        kinds: dict[str, list[str]] = {}

        for plugin in self.base_plugins:
            tree = self.asset_trees.get(plugin.name)
            stamp = tree.stamp() if tree is not None else None
            prefix = plugin_asset_prefix(plugin.name, stamp)
            styles: list[str] = []
            has_default_style = (
                "styles.css" in stamp.files
                if stamp is not None
                else (plugin.static_root / "styles.css").is_file()
            )
            if has_default_style:
                styles.append(f"{prefix}/styles.css")
            for extra in plugin.manifest.plugin.extra_styles:
                url = f"{prefix}/{extra}"
                if url not in styles:
                    styles.append(url)
            plugins[plugin.name] = {
                "name": plugin.name,
                "module": f"{prefix}/index.js",
                "scripts": [f"{prefix}/{extra}" for extra in plugin.manifest.plugin.extra_scripts],
                "styles": styles,
            }
            owned = {
                view.kind
                for view in plugin.manifest.view
                if view.offer is None and view.directory_offer is None
            }
            owned.update(kind.id for kind in plugin.manifest.kind)
            for kind in sorted(owned):
                kinds.setdefault(kind, []).append(plugin.name)

        for rplugin in self.remote_plugins:
            stamp_hex = self.remote_stamp_digest(rplugin)
            prefix = f"/plugin-static/{rplugin.name}/@{stamp_hex}"
            styles = []
            if "styles.css" in rplugin.assets:
                styles.append(f"{prefix}/styles.css")
            for extra in rplugin.manifest.plugin.extra_styles:
                url = f"{prefix}/{extra}"
                if url not in styles:
                    styles.append(url)
            plugins[rplugin.name] = {
                "name": rplugin.name,
                "module": f"{prefix}/index.js",
                "scripts": [f"{prefix}/{extra}" for extra in rplugin.manifest.plugin.extra_scripts],
                "styles": styles,
                "hotLoadable": True,
                "backendId": rplugin.backend_id,
                "requires": list(rplugin.manifest.plugin.requires),
                "assetsDigest": stamp_hex,
            }
            owned = {view.kind for view in rplugin.manifest.view}
            owned.update(kind.id for kind in rplugin.manifest.kind)
            for kind in sorted(owned):
                kinds.setdefault(kind, []).append(rplugin.name)

        payload: dict[str, object] = {
            "server_instance_id": self.server_instance_id,
            "generation": self.generation,
            "overlay_digest": self.overlay_digest,
            "plugins": plugins,
            "kinds": kinds,
        }
        offered = self.offered_view_plugins()
        if offered:
            payload["offeredViews"] = offered
        return payload

    def magic_kind(self, disk_prefix: bytes | None) -> str | None:
        if disk_prefix is None:
            return None
        return classify_magic(list(self.kind_rules), disk_prefix)


def _compile_snapshot(
    *,
    server_instance_id: str,
    generation: int,
    overlay_digest: str,
    base_plugins: Sequence[LoadedPlugin],
    remote_plugins: Sequence[RemoteLoadedPlugin],
    asset_trees: Mapping[str, StampedTree],
    backend_clients: Mapping[str, BackendClient],
    diagnostics: Sequence[str] = (),
) -> PluginRuntimeSnapshot:
    base_tuple = tuple(base_plugins)
    remote_tuple = tuple(remote_plugins)
    base_by_name = {plugin.name: plugin for plugin in base_tuple}
    remote_by_name = {plugin.name: plugin for plugin in remote_tuple}

    kind_rules: list[CompiledKindRule] = []
    binary_kind_rules: list[CompiledKindRule] = []
    base_views_by_kind: dict[str, list[dict[str, Any]]] = {}
    remote_views_by_kind: dict[str, list[dict[str, Any]]] = {}
    folder_view_before: dict[str, str | None] = {}
    container_kinds: dict[str, dict[str, str]] = {}
    container_exts: dict[str, dict[str, str]] = {}
    remote_hooks: dict[tuple[str, str], RemoteHookTarget] = {}
    remote_table_sources: dict[str, tuple[str, str]] = {}
    remote_log_adapters: dict[str, RemoteLogAdapterTarget] = {}

    for idx, plugin in enumerate(base_tuple):
        for kr in plugin.manifest.kind:
            (binary_kind_rules if kr.binary else kind_rules).append(
                CompiledKindRule(rule=kr, plugin_name=plugin.name, discovery_index=idx)
            )
            if kr.container is not None:
                container_kinds[kr.id] = {
                    "plugin": plugin.name,
                    "children": kr.container.children,
                }
        for view in plugin.manifest.view:
            base_views_by_kind.setdefault(view.kind, []).append(view_entry(view))
            if view.kind == "folder":
                folder_view_before[view.id] = view.before

    # Remote plugins are already sorted canonically by (backend_id, plugin_name)
    # and follow base plugins in discovery_index, so built-in rules tie-break first
    # at equal priority while remote plugins with higher explicit priority can claim
    # domain-specific files.
    base_count = len(base_tuple)
    for offset, rplugin in enumerate(remote_tuple):
        for kr in rplugin.manifest.kind:
            (binary_kind_rules if kr.binary else kind_rules).append(
                CompiledKindRule(
                    rule=kr,
                    plugin_name=rplugin.name,
                    discovery_index=base_count + offset,
                )
            )
            if kr.container is not None and kr.id not in container_kinds:
                container_kinds[kr.id] = {
                    "plugin": rplugin.name,
                    "children": kr.container.children,
                }
        for view in rplugin.manifest.view:
            remote_views_by_kind.setdefault(view.kind, []).append(view_entry(view))
            if view.kind == "folder" and view.id not in folder_view_before:
                folder_view_before[view.id] = view.before
        for hook in rplugin.manifest.data_hook:
            remote_hooks[(rplugin.name, hook.route)] = RemoteHookTarget(
                backend_id=rplugin.backend_id,
                plugin_name=rplugin.name,
                route=hook.route,
                methods=tuple(hook.methods),
            )
        for ts in rplugin.manifest.table_source:
            if ts.wire:
                remote_table_sources[ts.kind] = (rplugin.backend_id, rplugin.name)
        for la in rplugin.manifest.log_adapter:
            if la.id not in remote_log_adapters:
                remote_log_adapters[la.id] = RemoteLogAdapterTarget(
                    backend_id=rplugin.backend_id,
                    plugin_name=rplugin.name,
                    adapter_id=la.id,
                    label=la.label or la.id,
                    match_head=la.match_head,
                )

    for plugin_obj in (*base_tuple, *remote_tuple):
        for kr in plugin_obj.manifest.kind:
            info = container_kinds.get(kr.id)
            if info is None:
                continue
            exts = [kr.match.ext] if kr.match.ext else (kr.match.exts or [])
            for ext in exts:
                if ext and ext not in container_exts:
                    container_exts[ext] = {"kind": kr.id, **info}

    all_kinds = (
        set(VIEW_REGISTRY.keys())
        | set(base_views_by_kind.keys())
        | set(remote_views_by_kind.keys())
    )
    views_by_kind: dict[str, tuple[dict[str, Any], ...]] = {}
    for kind in all_kinds:
        base_merged = merge_views(VIEW_REGISTRY.get(kind, []), base_views_by_kind.get(kind, []))
        if kind in remote_views_by_kind:
            combined = merge_views_non_overridable(base_merged, remote_views_by_kind[kind])
        else:
            combined = base_merged
        views_by_kind[kind] = tuple(combined)

    base_list = list(base_tuple)
    folder_offers = resolve_folder_offers(base_list)
    directory_offers = resolve_directory_offers(base_list)
    file_offers = resolve_file_offers(base_list)
    file_offer_kinds = frozenset(kind for kind, _view in file_offers)

    classify_fn = build_classifier(kind_rules)
    classify_binary_fn = build_classifier(binary_kind_rules)
    folder_markers = frozenset(collect_folder_markers(kind_rules + binary_kind_rules))

    return PluginRuntimeSnapshot(
        server_instance_id=server_instance_id,
        generation=generation,
        overlay_digest=overlay_digest,
        base_plugins=base_tuple,
        remote_plugins=remote_tuple,
        base_plugins_by_name=base_by_name,
        remote_plugins_by_name=remote_by_name,
        asset_trees=dict(asset_trees),
        kind_rules=tuple(kind_rules),
        binary_kind_rules=tuple(binary_kind_rules),
        classify=classify_fn,
        classify_binary=classify_binary_fn,
        views_by_kind=views_by_kind,
        folder_offers=folder_offers,
        directory_offers=directory_offers,
        file_offers=file_offers,
        file_offer_kinds=file_offer_kinds,
        folder_view_before=folder_view_before,
        container_kinds=container_kinds,
        container_exts=container_exts,
        folder_markers=folder_markers,
        backend_clients=dict(backend_clients),
        remote_hooks=remote_hooks,
        remote_table_sources=remote_table_sources,
        remote_log_adapters=remote_log_adapters,
        diagnostics=tuple(diagnostics),
    )


def build_base_snapshot(
    base_plugins: Sequence[LoadedPlugin],
    *,
    asset_trees: Mapping[str, StampedTree],
    server_instance_id: str | None = None,
) -> PluginRuntimeSnapshot:
    """Build the immutable base snapshot containing only built-in/entry-point/local plugins."""
    return _compile_snapshot(
        server_instance_id=server_instance_id or secrets.token_hex(8),
        generation=0,
        overlay_digest="base",
        base_plugins=base_plugins,
        remote_plugins=(),
        asset_trees=asset_trees,
        backend_clients={},
    )


@dataclass
class ManagedBackendEntry:
    """Mutable lifecycle state owned exclusively by :class:`BackendManager`."""

    backend_id: str
    source_kind: Literal["attached", "supervised"]
    endpoint: BackendEndpoint | None = None
    state: BackendState = "starting"
    client: BackendClient | None = None
    health: BackendHealth | None = None
    manifest_response: BackendManifestResponse | None = None
    parsed_plugins: tuple[RemoteLoadedPlugin, ...] = ()
    active_plugins: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()
    last_error: str | None = None
    last_ok_at: str | None = None
    consecutive_failures: int = 0
    attempt_id: int = 0
    connect_task: asyncio.Task[Any] | None = None
    log_lines: deque[str] = field(default_factory=lambda: deque(maxlen=BACKEND_LOG_RING_CAPACITY))
    secret_values: tuple[str, ...] = ()

    def append_log(self, line: str) -> None:
        cleaned = redact_secrets(line.rstrip("\r\n"), self.secret_values)
        self.log_lines.append(f"{_utc_now_iso()} {cleaned}")

    def to_wire_dict(self) -> dict[str, Any]:
        client_breaker_open = bool(self.client is not None and self.client.breaker_open)
        client_peer_changed = bool(self.client is not None and self.client.peer_changed)
        effective_state: BackendState = self.state
        if self.state == "running" and (client_breaker_open or client_peer_changed):
            effective_state = "degraded"
        return {
            "id": self.backend_id,
            "source_kind": self.source_kind,
            "state": effective_state,
            "url": self.endpoint.base_url if self.endpoint is not None else None,
            "instance_id": self.health.instance_id if self.health is not None else None,
            "protocol": self.health.protocol if self.health is not None else None,
            "capabilities": list(self.health.capabilities) if self.health is not None else [],
            "plugins": list(self.active_plugins),
            "declared_plugins": [p.name for p in self.parsed_plugins],
            "errors": list(self.errors),
            "last_error": self.last_error or (self.client.last_error if self.client else None),
            "last_ok_at": self.last_ok_at,
            "consecutive_failures": self.consecutive_failures,
            "breaker_open": client_breaker_open,
            "peer_changed": client_peer_changed,
        }


@dataclass(frozen=True, slots=True)
class StartupBackendSpec:
    """In-memory specification for a ``--backend`` attached at process startup."""

    backend_id: str
    endpoint: BackendEndpoint
    token: str


class BackendManager:
    """Single-owner lifecycle and snapshot coordinator for ``mb-backend/v1`` backends.

    All mutations serialize through ``self._lock`` with monotonic per-backend
    ``attempt_id`` tokens so late handshake completions cannot resurrect a
    detached or disabled backend.
    """

    def __init__(
        self,
        base_snapshot: PluginRuntimeSnapshot,
        *,
        served_root_provider: Callable[[], Path | None] | None = None,
    ) -> None:
        self._base_snapshot = base_snapshot
        self._worktree_snapshot = base_snapshot
        self._server_instance_id = base_snapshot.server_instance_id
        self._generation = 0
        self._lock = asyncio.Lock()
        self._backends: dict[str, ManagedBackendEntry] = {}
        self._served_root_provider = served_root_provider
        self._event_publisher: Callable[[Any], None] | None = None
        self._startup_specs: list[StartupBackendSpec] = []

    @property
    def server_instance_id(self) -> str:
        return self._server_instance_id

    @property
    def generation(self) -> int:
        return self._generation

    @property
    def base_snapshot(self) -> PluginRuntimeSnapshot:
        return self._base_snapshot

    @property
    def worktree_snapshot(self) -> PluginRuntimeSnapshot:
        return self._worktree_snapshot

    def set_event_publisher(self, publisher: Callable[[Any], None] | None) -> None:
        self._event_publisher = publisher

    def set_startup_specs(self, specs: Sequence[StartupBackendSpec]) -> None:
        self._startup_specs = list(specs)

    def _served_root(self) -> Path:
        if self._served_root_provider is not None:
            root = self._served_root_provider()
            if root is not None:
                return root
        return Path.cwd()

    def _emit_plugins_changed(self, changed_backends: Sequence[str]) -> None:
        if self._event_publisher is None:
            return
        from metabrowser.events import PluginsChanged

        event = PluginsChanged(
            server_instance_id=self._server_instance_id,
            generation=self._generation,
            overlay_digest=self._worktree_snapshot.overlay_digest,
            changed_backends=tuple(sorted(set(changed_backends))),
        )
        try:
            self._event_publisher(event)
        except Exception:
            LOG.debug("plugins.changed publish failed", exc_info=True)

    def _rebuild_snapshot_locked(self, changed_backends: Sequence[str]) -> PluginRuntimeSnapshot:
        candidates: list[RemoteLoadedPlugin] = []
        active_clients: dict[str, BackendClient] = {}
        for backend_id in sorted(self._backends):
            entry = self._backends[backend_id]
            if entry.state in ("running", "degraded") and entry.client is not None:
                candidates.extend(entry.parsed_plugins)
                active_clients[backend_id] = entry.client

        from metabrowser.logutil.parsing import registered_log_adapters

        resolution = resolve_remote_overlay(
            self._base_snapshot.base_plugins,
            candidates,
            builtin_log_adapters=registered_log_adapters(),
        )
        accepted_by_backend: dict[str, list[str]] = {}
        for plugin in resolution.accepted:
            accepted_by_backend.setdefault(plugin.backend_id, []).append(plugin.name)
        for backend_id, entry in self._backends.items():
            entry.active_plugins = tuple(sorted(accepted_by_backend.get(backend_id, ())))

        self._generation += 1
        snapshot = _compile_snapshot(
            server_instance_id=self._server_instance_id,
            generation=self._generation,
            overlay_digest=resolution.overlay_digest,
            base_plugins=self._base_snapshot.base_plugins,
            remote_plugins=resolution.accepted,
            asset_trees=self._base_snapshot.asset_trees,
            backend_clients=active_clients,
            diagnostics=resolution.diagnostics,
        )
        self._worktree_snapshot = snapshot
        set_folder_markers(set(snapshot.folder_markers))
        self._emit_plugins_changed(changed_backends)
        return snapshot

    async def attach_startup_backends(self) -> None:
        """Attach every ``--backend`` configured before server lifespan start."""
        if not self._startup_specs:
            return
        for spec in self._startup_specs:
            try:
                await self.attach_external(
                    spec.backend_id,
                    spec.endpoint,
                    token=spec.token,
                )
            except Exception as exc:
                LOG.warning(
                    "startup --backend '%s' (%s) failed to attach: %s",
                    spec.backend_id,
                    spec.endpoint.base_url,
                    exc,
                )

    async def attach_external(
        self,
        backend_id: str,
        endpoint: BackendEndpoint,
        *,
        token: str,
        served_root: Path | None = None,
        client_factory: Callable[..., BackendClient] | None = None,
    ) -> dict[str, Any]:
        """Attach or re-attach an already-running external ``mb-backend/v1`` server."""
        validated_id = validate_backend_id(backend_id)
        if endpoint.backend_id != validated_id:
            endpoint = BackendEndpoint(
                backend_id=validated_id,
                host=endpoint.host,
                port=endpoint.port,
            )
        root = (served_root or self._served_root()).resolve()

        async with self._lock:
            entry = self._backends.get(validated_id)
            if entry is None:
                entry = ManagedBackendEntry(
                    backend_id=validated_id,
                    source_kind="attached",
                    endpoint=endpoint,
                    state="starting",
                )
                self._backends[validated_id] = entry
            else:
                if entry.connect_task is not None and not entry.connect_task.done():
                    entry.connect_task.cancel()
                entry.source_kind = "attached"
                entry.endpoint = endpoint
                entry.state = "starting"
            entry.attempt_id += 1
            my_attempt = entry.attempt_id
            entry.secret_values = (token,)
            entry.append_log(f"attaching external backend at {endpoint.base_url}")

        factory = client_factory or BackendClient
        client = factory(endpoint, token=token, served_root=root)

        parsed_plugins: list[RemoteLoadedPlugin] = []
        parse_errors: list[str] = []
        try:
            health, manifest_response = await client.handshake()
            for decl in manifest_response.plugins:
                try:
                    parsed_plugins.append(parse_remote_plugin_declaration(validated_id, decl))
                except RemoteManifestError as exc:
                    parse_errors.append(str(exc))
        except Exception as exc:
            client.close()
            safe_err = redact_secrets(str(exc), (token,))
            async with self._lock:
                current = self._backends.get(validated_id)
                if current is not None and current.attempt_id == my_attempt:
                    old_client = current.client
                    current.client = None
                    if old_client is not None:
                        old_client.close()
                    current.state = "failed"
                    current.last_error = safe_err
                    current.consecutive_failures += 1
                    current.errors = (safe_err,)
                    current.parsed_plugins = ()
                    current.append_log(f"attach failed: {safe_err}")
                    self._rebuild_snapshot_locked((validated_id,))
            raise

        # Re-check attempt_id under lock so a detach/disable during handshake wins.
        async with self._lock:
            current = self._backends.get(validated_id)
            if current is None or current.attempt_id != my_attempt:
                client.close()
                return {
                    "id": validated_id,
                    "state": "superseded",
                    "attached": False,
                }
            old_client = current.client
            current.client = client
            if old_client is not None and old_client is not client:
                old_client.close()
            current.health = health
            current.manifest_response = manifest_response
            current.parsed_plugins = tuple(parsed_plugins)
            current.errors = tuple(parse_errors)
            current.last_error = parse_errors[0] if parse_errors else None
            current.last_ok_at = _utc_now_iso()
            current.consecutive_failures = 0
            current.state = "degraded" if (parse_errors and not parsed_plugins) else "running"
            current.append_log(
                f"attached instance={health.instance_id} plugins={[p.name for p in parsed_plugins]}"
            )
            self._rebuild_snapshot_locked((validated_id,))
            return current.to_wire_dict()

    async def detach(self, backend_id: str) -> bool:
        """Detach *backend_id* from the live overlay without stopping external processes."""
        validated_id = validate_backend_id(backend_id)
        async with self._lock:
            entry = self._backends.pop(validated_id, None)
            if entry is None:
                return False
            entry.attempt_id += 1
            if entry.connect_task is not None and not entry.connect_task.done():
                entry.connect_task.cancel()
            if entry.client is not None:
                entry.client.close()
                entry.client = None
            entry.state = "stopped"
            self._rebuild_snapshot_locked((validated_id,))
            return True

    async def disable(self, backend_id: str) -> bool:
        """Transition *backend_id* to ``disabled`` and retire its active client."""
        validated_id = validate_backend_id(backend_id)
        async with self._lock:
            entry = self._backends.get(validated_id)
            if entry is None:
                return False
            entry.attempt_id += 1
            if entry.connect_task is not None and not entry.connect_task.done():
                entry.connect_task.cancel()
            if entry.client is not None:
                entry.client.close()
                entry.client = None
            entry.state = "disabled"
            entry.parsed_plugins = ()
            entry.append_log("backend disabled")
            self._rebuild_snapshot_locked((validated_id,))
            return True

    def record_runtime_error(self, backend_id: str, exc: BackendError) -> None:
        """Record an in-flight backend proxy error in memory without locking the hot path."""
        entry = self._backends.get(backend_id)
        if entry is None:
            return
        safe_msg = redact_secrets(str(exc), entry.secret_values)
        entry.last_error = safe_msg
        entry.consecutive_failures += 1
        entry.append_log(f"runtime error: {safe_msg}")
        if entry.client is not None and (entry.client.breaker_open or entry.client.peer_changed):
            entry.state = "degraded"

    def record_runtime_success(self, backend_id: str) -> None:
        entry = self._backends.get(backend_id)
        if entry is None:
            return
        entry.last_ok_at = _utc_now_iso()
        entry.consecutive_failures = 0
        if entry.state == "degraded" and entry.parsed_plugins:
            entry.state = "running"

    def backends_payload(self) -> dict[str, Any]:
        """Serialize ``GET /api/backends`` deterministically with zero secrets."""
        rows = [self._backends[bid].to_wire_dict() for bid in sorted(self._backends)]
        return {
            "server_instance_id": self._server_instance_id,
            "generation": self._generation,
            "overlay_digest": self._worktree_snapshot.overlay_digest,
            "backends": rows,
            "diagnostics": list(self._worktree_snapshot.diagnostics),
        }

    def backend_log_payload(self, backend_id: str) -> dict[str, Any] | None:
        entry = self._backends.get(backend_id)
        if entry is None:
            return None
        return {
            "backend_id": entry.backend_id,
            "state": entry.state,
            "lines": list(entry.log_lines),
        }

    def health_subsystems(self) -> list[SubsystemHealth]:
        """Strictly in-memory subsystem rows for ``GET /api/health``."""
        rows: list[SubsystemHealth] = []
        for backend_id in sorted(self._backends):
            entry = self._backends[backend_id]
            wire = entry.to_wire_dict()
            state = wire["state"]
            level: Literal["online", "degraded", "offline"]
            if state == "running":
                level = "online"
                summary = (
                    f"Plugin backend '{backend_id}' is running "
                    f"({len(entry.active_plugins)} plugin(s))."
                )
            elif state in ("starting", "degraded"):
                level = "degraded"
                summary = (
                    f"Plugin backend '{backend_id}' is {state}: "
                    f"{wire['last_error'] or 'awaiting ready state'}."
                )
            elif state in ("disabled", "stopped"):
                level = "online"
                summary = f"Plugin backend '{backend_id}' is {state}."
            else:
                level = "offline"
                summary = (
                    f"Plugin backend '{backend_id}' is {state}: "
                    f"{wire['last_error'] or 'unavailable'}."
                )
            rows.append(
                {
                    "id": f"backend:{backend_id}",
                    "level": level,
                    "summary": summary,
                    "last_ok_at": entry.last_ok_at,
                    "refreshing": state == "starting",
                    "reset_at": None,
                    "consecutive_failures": entry.consecutive_failures,
                }
            )
        return rows

    async def aclose(self) -> None:
        """Retire all backend clients cleanly during application shutdown."""
        async with self._lock:
            for entry in self._backends.values():
                entry.attempt_id += 1
                if entry.connect_task is not None and not entry.connect_task.done():
                    entry.connect_task.cancel()
                if entry.client is not None:
                    entry.client.close()
                    entry.client = None
            self._backends.clear()
            self._worktree_snapshot = self._base_snapshot
            set_folder_markers(set(self._base_snapshot.folder_markers))


def effective_plugin_runtime(
    app: Any,
    request: Request | None = None,
    *,
    session: SourceSession | None = None,
    capabilities: Capabilities | None = None,
) -> PluginRuntimeSnapshot:
    """Resolve the active :class:`PluginRuntimeSnapshot` for one request.

    Returns ``worktree_snapshot`` **only** when serving a trusted local worktree
    (``active_content=True``, not a pinned Git revision, and no non-worktree
    ``_mb_source`` qualification). Pinned Git revisions, mirrors, and
    ``--untrusted`` / ``--no-active-content`` sessions always receive
    ``base_snapshot`` and make zero remote backend calls.
    """
    manager = getattr(getattr(app, "state", None), "backend_manager", None)
    if not isinstance(manager, BackendManager):
        from metabrowser import server

        return server._BASE_PLUGIN_SNAPSHOT

    caps = get_capabilities() if capabilities is None else capabilities
    if not caps.active_content:
        return manager.base_snapshot

    if request is not None:
        scope = getattr(request, "scope", None)
        bound = qualified_source(scope) if isinstance(scope, Mapping) else None
        if bound is not None and bound.kind != "worktree":
            return manager.base_snapshot

    active_session = session
    if active_session is None:
        try:
            active_session = get_source_session()
        except Exception:
            active_session = None
    if active_session is not None and as_git_revision_subject(active_session.subject) is not None:
        return manager.base_snapshot

    return manager.worktree_snapshot


__all__ = [
    "BACKEND_LOG_RING_CAPACITY",
    "BackendManager",
    "BackendState",
    "ManagedBackendEntry",
    "PluginRuntimeSnapshot",
    "RemoteHookTarget",
    "StartupBackendSpec",
    "build_base_snapshot",
    "effective_plugin_runtime",
]
