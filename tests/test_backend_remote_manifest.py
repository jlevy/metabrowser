"""Tests for strict declarative remote manifest validation and overlay ownership."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest

from metabrowser.backends.protocol import BackendAssetEntry, BackendPluginDeclaration
from metabrowser.backends.remote_manifest import (
    RemoteManifestError,
    merge_views_non_overridable,
    parse_remote_plugin_declaration,
    resolve_remote_overlay,
)
from metabrowser.plugin_loader.discovery import discover_plugins
from metabrowser.plugin_loader.manifest import PLUGIN_SDK_VERSION


def _asset(
    path: str, content: bytes = b"export function activate(mb) { return () => {}; }\n"
) -> BackendAssetEntry:
    return BackendAssetEntry(
        path=path,
        sha256=hashlib.sha256(content).hexdigest(),
        bytes=len(content),
    )


def _valid_manifest_toml(
    name: str,
    *,
    kind_id: str | None = None,
    view_kind: str | None = None,
    view_id: str = "card",
    requires: list[str] | None = None,
    extra: str = "",
    sdk_version: str = PLUGIN_SDK_VERSION,
) -> str:
    resolved_kind = kind_id or f"{name}-doc"
    resolved_view_kind = view_kind or resolved_kind
    req_line = f"requires = {requires!r}\n" if requires else ""
    return (
        f"[plugin]\n"
        f'name = "{name}"\n'
        f'display_name = "{name.title()}"\n'
        f'version = "0.1.0"\n'
        f'sdk_version = "{sdk_version}"\n'
        f"{req_line}"
        f"\n"
        f"[[kind]]\n"
        f'id = "{resolved_kind}"\n'
        f"priority = 110\n"
        f"[kind.match]\n"
        f'ext = ".{name}"\n'
        f"\n"
        f"[[view]]\n"
        f'kind = "{resolved_view_kind}"\n'
        f'id = "{view_id}"\n'
        f'label = "Card"\n'
        f"default = true\n"
        f"\n"
        f"[[data_hook]]\n"
        f'route = "info"\n'
        f'methods = ["GET"]\n'
        f"{extra}"
    )


def test_parse_remote_plugin_accepts_declarative_manifest_and_same_minor_patch() -> None:
    decl = BackendPluginDeclaration(
        name="acme",
        manifest_toml=_valid_manifest_toml("acme", sdk_version=f"{PLUGIN_SDK_VERSION}.0"),
        assets=[_asset("index.js")],
    )
    loaded = parse_remote_plugin_declaration("acme-svc", decl)
    assert loaded.name == "acme"
    assert loaded.backend_id == "acme-svc"
    assert loaded.source == "backend:acme-svc"
    assert "index.js" in loaded.assets


@pytest.mark.parametrize(
    ("forbidden_snippet", "expected_fragment"),
    [
        ('[plugin]\nname = "bad"\nsdk_version = "0.10"\nregister = "os"\n', "[plugin].register"),
        (
            '[plugin]\nname = "bad"\nsdk_version = "0.10"\navailability = "os:path"\n',
            "[plugin].availability",
        ),
        (
            '[plugin]\nname = "bad"\nsdk_version = "0.10"\n[[data_hook]]\nroute = "x"\nsidekick = "os:system"\n',
            "sidekick",
        ),
        (
            '[plugin]\nname = "bad"\nsdk_version = "0.10"\nrequires = ["table"]\n[[table_source]]\nkind = "bad-k"\nadapter = "mod:fn"\n',
            "adapter",
        ),
        (
            '[plugin]\nname = "bad"\nsdk_version = "0.10"\nrequires = ["table"]\n[[table_source]]\nkind = "folder"\nwire = true\noffer = "mod:fn"\n',
            "offer",
        ),
        (
            '[plugin]\nname = "bad"\nsdk_version = "0.10"\n[[external_tool]]\nid = "x"\n',
            "external_tool",
        ),
    ],
)
def test_remote_manifest_rejects_every_python_callable_before_pydantic(
    forbidden_snippet: str,
    expected_fragment: str,
) -> None:
    decl = BackendPluginDeclaration(
        name="bad",
        manifest_toml=forbidden_snippet,
        assets=[_asset("index.js")],
    )
    with pytest.raises(RemoteManifestError, match=re.escape(expected_fragment)):
        parse_remote_plugin_declaration("svc", decl)


def test_remote_manifest_reports_future_sdk_before_unknown_schema_fields() -> None:
    decl = BackendPluginDeclaration(
        name="future",
        manifest_toml=(
            '[plugin]\nname = "future"\nsdk_version = "9.0"\nfuture_feature_flag = true\n'
        ),
        assets=[_asset("index.js")],
    )
    with pytest.raises(RemoteManifestError, match="update Metabrowser to a newer release"):
        parse_remote_plugin_declaration("svc", decl)


def test_remote_manifest_requires_index_js_and_extra_assets_in_inventory() -> None:
    decl = BackendPluginDeclaration(
        name="acme",
        manifest_toml=_valid_manifest_toml("acme"),
        assets=[],
    )
    with pytest.raises(RemoteManifestError, match="index.js"):
        parse_remote_plugin_declaration("svc", decl)


def test_remote_manifest_reuses_kind_container_children_hook() -> None:
    extra = (
        "\n[[kind]]\n"
        'id = "acme-bundle"\n'
        "priority = 115\n"
        "[kind.match]\n"
        'ext = ".acmebundle"\n'
        "[kind.container]\n"
        'children = "info"\n'
    )
    decl = BackendPluginDeclaration(
        name="acme",
        manifest_toml=_valid_manifest_toml("acme", extra=extra),
        assets=[_asset("index.js")],
    )
    loaded = parse_remote_plugin_declaration("svc", decl)
    assert any(
        kr.container is not None and kr.container.children == "info" for kr in loaded.manifest.kind
    )


def test_resolve_remote_overlay_protects_builtins_and_is_order_independent() -> None:
    base = discover_plugins().plugins

    # Attempt to shadow a built-in plugin name ("markdown").
    shadow_plugin = parse_remote_plugin_declaration(
        "bad-svc",
        BackendPluginDeclaration(
            name="markdown",
            manifest_toml=_valid_manifest_toml(
                "markdown", kind_id="custom-md", view_kind="custom-md"
            ),
            assets=[_asset("index.js")],
        ),
    )

    # Attempt to override built-in (markdown, rendered) view slot under a different plugin name.
    shadow_view = parse_remote_plugin_declaration(
        "bad-svc",
        BackendPluginDeclaration(
            name="stealth-md",
            manifest_toml=_valid_manifest_toml(
                "stealth-md",
                kind_id="stealth-doc",
                view_kind="markdown",
                view_id="rendered",
            ),
            assets=[_asset("index.js")],
        ),
    )

    # Two backends claiming the same plugin name: canonical ("alpha", "shared") must win
    # regardless of enable/input order.
    winner = parse_remote_plugin_declaration(
        "alpha",
        BackendPluginDeclaration(
            name="shared",
            manifest_toml=_valid_manifest_toml("shared"),
            assets=[_asset("index.js")],
        ),
    )
    loser = parse_remote_plugin_declaration(
        "zeta",
        BackendPluginDeclaration(
            name="shared",
            manifest_toml=_valid_manifest_toml("shared"),
            assets=[_asset("index.js")],
        ),
    )

    # Valid sibling adding a NEW view tab onto built-in markdown kind.
    extra_tab = parse_remote_plugin_declaration(
        "beta",
        BackendPluginDeclaration(
            name="md-extra",
            manifest_toml=_valid_manifest_toml(
                "md-extra",
                kind_id="md-extra-doc",
                view_kind="markdown",
                view_id="workflow-graph",
            ),
            assets=[_asset("index.js")],
        ),
    )

    res_ab = resolve_remote_overlay(base, [shadow_plugin, shadow_view, winner, loser, extra_tab])
    res_ba = resolve_remote_overlay(base, [extra_tab, loser, winner, shadow_view, shadow_plugin])

    assert [p.canonical_key for p in res_ab.accepted] == [("alpha", "shared"), ("beta", "md-extra")]
    assert [p.canonical_key for p in res_ba.accepted] == [("alpha", "shared"), ("beta", "md-extra")]
    assert res_ab.overlay_digest == res_ba.overlay_digest
    assert res_ab.overlay_digest != "base"
    assert any("cannot shadow built-in/base plugin 'markdown'" in d for d in res_ab.diagnostics)
    assert any(
        "cannot override built-in/base view slot ('markdown', 'rendered')" in d
        for d in res_ab.diagnostics
    )
    assert any("already owned by backend 'alpha'" in d for d in res_ab.diagnostics)


def test_resolve_remote_overlay_suspends_dependents_when_provider_disappears() -> None:
    base = discover_plugins().plugins
    provider = parse_remote_plugin_declaration(
        "prov-svc",
        BackendPluginDeclaration(
            name="provider-x",
            manifest_toml=_valid_manifest_toml("provider-x"),
            assets=[_asset("index.js")],
        ),
    )
    consumer = parse_remote_plugin_declaration(
        "cons-svc",
        BackendPluginDeclaration(
            name="consumer-y",
            manifest_toml=_valid_manifest_toml("consumer-y", requires=["provider-x", "markdown"]),
            assets=[_asset("index.js")],
        ),
    )

    with_provider = resolve_remote_overlay(base, [provider, consumer])
    assert [p.name for p in with_provider.accepted] == ["consumer-y", "provider-x"]

    without_provider = resolve_remote_overlay(base, [consumer])
    assert without_provider.accepted == ()
    assert without_provider.overlay_digest == "base"
    assert any(
        "requires 'provider-x', which is not active" in d for d in without_provider.diagnostics
    )


def test_merge_views_non_overridable_keeps_base_slot_intact() -> None:
    merged = merge_views_non_overridable(
        [{"id": "rendered", "label": "Base"}],
        [{"id": "rendered", "label": "Hijack"}, {"id": "graph", "label": "Graph"}],
    )
    assert merged == [
        {"id": "rendered", "label": "Base"},
        {"id": "graph", "label": "Graph"},
    ]


def test_local_table_source_still_rejects_wire_mode(tmp_path: Path) -> None:
    manifest_file = tmp_path / "manifest.toml"
    manifest_file.write_text(
        "[plugin]\n"
        'name = "local-bad"\n'
        f'sdk_version = "{PLUGIN_SDK_VERSION}"\n'
        'requires = ["table"]\n'
        "[[kind]]\n"
        'id = "local-k"\n'
        "[kind.match]\n"
        'ext = ".lk"\n'
        "[[table_source]]\n"
        'kind = "local-k"\n'
        "wire = true\n",
        encoding="utf-8",
    )
    from metabrowser.plugin_loader.manifest import load_manifest

    with pytest.raises(ValueError, match="cannot set wire = true"):
        load_manifest(manifest_file)
