"""Manifest-driven plugin asset emission.

The shell previously hardcoded optional plugin assets in the index template.
Plugins now declare extra JS or CSS files in their
manifest's ``[plugin].extra_scripts`` / ``extra_styles`` lists, and
the loader emits ``<link>`` / ``<script>`` tags for each. This module
exercises:

1. The manifest schema accepts the new fields.
2. The loader rejects malformed entries (slashes, traversal).
3. The shell configures assets by kind without fetching them eagerly.
"""

from __future__ import annotations

import asyncio
import json
import re
import threading
from pathlib import Path
from typing import Any
from unittest.mock import Mock, patch

import pytest

from metabrowser import server
from metabrowser.asset_stamps import StampedTree
from metabrowser.plugin_loader.discovery import LoadedPlugin
from metabrowser.plugin_loader.manifest import PLUGIN_SDK_VERSION, PluginManifest


def _build_manifest(
    extra_scripts: list[str] | None = None,
    extra_styles: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "plugin": {
            "name": "fixture",
            "sdk_version": PLUGIN_SDK_VERSION,
            "extra_scripts": extra_scripts or [],
            "extra_styles": extra_styles or [],
        },
    }


def test_manifest_accepts_extra_scripts_and_styles() -> None:
    m = PluginManifest.model_validate(
        _build_manifest(extra_scripts=["lib.js", "helpers.js"], extra_styles=["theme.css"])
    )
    assert m.plugin.extra_scripts == ["lib.js", "helpers.js"]
    assert m.plugin.extra_styles == ["theme.css"]
    assert m.validate_consistency() == []


def test_manifest_rejects_slashed_extra_script() -> None:
    m = PluginManifest.model_validate(_build_manifest(extra_scripts=["sub/lib.js"]))
    problems = m.validate_consistency()
    assert any("extra_scripts" in p and "sub/lib.js" in p for p in problems), problems


def test_manifest_rejects_traversal_in_extra_script() -> None:
    m = PluginManifest.model_validate(_build_manifest(extra_scripts=["../escape.js"]))
    problems = m.validate_consistency()
    assert any("extra_scripts" in p for p in problems), problems


def test_manifest_rejects_dotfile_in_extra_script() -> None:
    m = PluginManifest.model_validate(_build_manifest(extra_scripts=[".hidden.js"]))
    problems = m.validate_consistency()
    assert any("extra_scripts" in p for p in problems), problems


def test_manifest_rejects_slashed_extra_style() -> None:
    m = PluginManifest.model_validate(_build_manifest(extra_styles=["theme/dark.css"]))
    problems = m.validate_consistency()
    assert any("extra_styles" in p for p in problems), problems


def test_index_configures_plugin_assets_for_on_demand_loading(tmp_path: Path) -> None:
    server._set_root_dir(tmp_path)
    fake_manifest = PluginManifest.model_validate(
        {
            "plugin": {
                "name": "fixture",
                "sdk_version": PLUGIN_SDK_VERSION,
                "extra_scripts": ["alpha.js", "beta.js"],
                "extra_styles": ["palette.css"],
            },
            "kind": [{"id": "fixture-kind", "match": {"ext": ".fixture"}}],
            "view": [{"kind": "fixture-kind", "id": "source", "label": "Source"}],
        }
    )
    fake = LoadedPlugin(
        name="fixture",
        static_root=tmp_path,
        manifest=fake_manifest,
        source="builtin",
    )

    with patch.object(server, "_LOADED_PLUGINS", [fake]):
        response = asyncio.run(server.index(Mock()))
    body = bytes(response.body).decode("utf-8")

    bundles_idx = body.index("window.METABROWSER_ASSET_BUNDLES")
    config_idx = body.index("MetabrowserPluginHost.configureAssets")
    composition_idx = body.index('"view-composition":', bundles_idx)
    sdk_idx = body.index('<script src="/static/plugin-sdk.js')
    app_idx = body.index('<script src="/static/app.js')
    assert bundles_idx <= composition_idx < sdk_idx < config_idx < app_idx
    assert '<script src="/static/view-composition.js' not in body
    assert config_idx < app_idx
    assert body.index("/plugin-static/fixture/alpha.js") < body.index(
        "/plugin-static/fixture/beta.js"
    )
    assert '"fixture-kind"' in body
    assert '<script src="/plugin-static/fixture/' not in body
    assert '<script type="module" src="/plugin-static/fixture/' not in body
    assert '<link rel="stylesheet" href="/plugin-static/fixture/' not in body
    assert "/plugin-static/markdown/markdown-worker.js" not in body


def test_asset_config_deduplicates_the_default_stylesheet(tmp_path: Path) -> None:
    tmp_path.joinpath("styles.css").write_text("", encoding="utf-8")
    fake_manifest = PluginManifest.model_validate(
        {
            "plugin": {
                "name": "fixture",
                "sdk_version": PLUGIN_SDK_VERSION,
                "extra_styles": ["styles.css", "theme.css"],
            },
            "kind": [{"id": "fixture-kind", "match": {"ext": ".fixture"}}],
        }
    )
    fake = LoadedPlugin(
        name="fixture",
        static_root=tmp_path,
        manifest=fake_manifest,
        source="builtin",
    )

    with patch.object(server, "_LOADED_PLUGINS", [fake]):
        config = server._build_plugin_asset_config_block()

    assert config.count("/plugin-static/fixture/styles.css") == 1
    assert config.count("/plugin-static/fixture/theme.css") == 1


def test_image_asset_config_includes_its_on_demand_stylesheet() -> None:
    config = server._build_plugin_asset_config_block()
    prefix = "<script>window.MetabrowserPluginHost.configureAssets("
    assets = json.loads(config.removeprefix(prefix).removesuffix(");</script>"))

    # Every URL is under the plugin's content stamp (tests/test_asset_stamps.py).
    assert assets["kinds"]["image"] == ["image"]
    image = assets["plugins"]["image"]
    prefix = image["module"].removesuffix("/index.js")
    assert re.fullmatch(r"/plugin-static/image/@[0-9a-f]{16}", prefix)
    assert image == {
        "name": "image",
        "module": f"{prefix}/index.js",
        "scripts": [],
        "styles": [f"{prefix}/styles.css"],
    }


def test_asset_config_names_every_plugin_once_and_each_kind_by_plugin() -> None:
    """A plugin is described once, whatever number of kinds it serves, so a plugin with
    no kind of its own is still configured, and ``metabrowser.plugins.load`` reaches it
    by name; each kind lists the plugins its views come from, in discovery order."""
    config = server._build_plugin_asset_config_block()
    prefix = "<script>window.MetabrowserPluginHost.configureAssets("
    assets = json.loads(config.removeprefix(prefix).removesuffix(");</script>"))

    assert list(assets["plugins"]) == [plugin.name for plugin in server._LOADED_PLUGINS]
    assert assets["kinds"]["markdown"] == ["markdown"]
    assert assets["kinds"]["structured"] == ["structured"]
    assert assets["kinds"]["folder"] == ["folder"]
    assert assets["offeredViews"]["markdown"] == {"record": "softschema"}
    assert assets["offeredViews"]["structured"] == {
        "record": "softschema",
        "schema": "softschema",
    }
    assert assets["offeredViews"]["folder"]["table"] == "softschema"
    assert all(name in assets["plugins"] for names in assets["kinds"].values() for name in names)


@pytest.mark.parametrize(
    ("live", "stamped"),
    [(False, True), (True, True), (False, False), (True, False)],
    ids=["installed", "live", "unstamped-installed", "unstamped-live"],
)
def test_stylesheet_membership_follows_the_asset_tree(
    tmp_path: Path, live: bool, stamped: bool
) -> None:
    plugin = LoadedPlugin(
        name="fixture",
        static_root=tmp_path,
        manifest=PluginManifest.model_validate(_build_manifest()),
        source="builtin",
    )
    (tmp_path / "index.js").touch()
    (tmp_path / "helper.js").touch()
    stylesheet = tmp_path / "styles.css"
    stylesheet.touch()
    tree = StampedTree(tmp_path, live=live, max_files=3 if stamped else 1)
    tree.stamp()
    # Model an installed core and KPress so only the plugin can require a worker.
    settled_tree = StampedTree(tmp_path, live=False)
    settled_tree.stamp()
    is_file = Path.is_file
    stylesheet_probes: list[int] = []

    def record_probe(path: Path) -> bool:
        if path == stylesheet:
            stylesheet_probes.append(threading.get_ident())
        return is_file(path)

    def read_asset_config() -> dict[str, Any]:
        block, _ = asyncio.run(server._shell_asset_config())
        config = block.removeprefix("<script>window.MetabrowserPluginHost.configureAssets(")
        return json.loads(config.removesuffix(");</script>"))["plugins"][plugin.name]

    with (
        patch.object(server, "_STATIC_TREE", settled_tree),
        patch.object(server.kpress_adapter, "_kpress_tree", return_value=settled_tree),
        patch.object(server, "_LOADED_PLUGINS", [plugin]),
        patch.object(server, "_PLUGIN_ASSET_TREES", {plugin.name: tree}),
        patch.object(Path, "is_file", record_probe),
    ):
        before = read_asset_config()
        assert before["styles"] == [before["module"].removesuffix("index.js") + "styles.css"]
        if live or not stamped:
            stylesheet.unlink()
            after = read_asset_config()
            assert after["styles"] == []
            assert (after["module"] != before["module"]) == stamped
            stylesheet.touch()
            assert read_asset_config() == before

    if not stamped:
        assert stylesheet_probes and threading.get_ident() not in stylesheet_probes
    else:
        assert stylesheet_probes == []


def test_file_render_waits_for_the_selected_kind_plugin() -> None:
    app = (server.STATIC_DIR / "app.js").read_text(encoding="utf-8")
    composition = (server.STATIC_DIR / "view-composition.js").read_text(encoding="utf-8")
    render = app[app.index("async function renderFile(data") :][:3_000]
    prepare = composition[composition.index("async function prepareFileRender(") :][:2_000]

    assert "options.viewComposition" in render
    assert "value: await loadViewComposition()" in render
    assert "viewComposition.composition.prepareFileRender" in render
    assert 'const kind = data.kind || data.type || "unknown"' in prepare
    assert "window.metabrowser.ensureKindAssets(k)" in prepare
    assert "window.metabrowser.getRegisteredView(k, viewId)" in prepare
    assert composition.index("await options.ensureKindAssets(options.kind)") < composition.index(
        "options.getRegisteredView(options.kind, view.id)"
    )


def test_server_no_hardcoded_optional_asset_paths() -> None:
    """metabrowser core emits NO plugin-asset paths by name.

    Optional assets should only appear through plugin manifests, never as
    literals in ``server.py``.
    """
    src = Path(server.__file__).read_text(encoding="utf-8")
    # The historical block contained the literal "viz.css" and "viz.js" strings.
    assert "viz.css" not in src, "server.py should not name plugin assets directly"
    assert "viz.js" not in src, "server.py should not name plugin assets directly"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
