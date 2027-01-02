"""The manifest gate checks supported SDK versions before the manifest schema."""

from __future__ import annotations

from pathlib import Path

import pytest

from metabrowser.plugin_loader import manifest
from metabrowser.plugin_loader.discovery import discover_plugins


@pytest.mark.parametrize("version", ["0.10", "0.10.0", "0.10.2", "0.10.3"])
def test_load_manifest_accepts_supported_sdk_patches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str
) -> None:
    monkeypatch.setattr(manifest, "PLUGIN_SDK_VERSION", "0.10.3")
    path = tmp_path / "manifest.toml"
    path.write_text(f'[plugin]\nname = "patch"\nsdk_version = "{version}"\n')
    assert manifest.load_manifest(path).plugin.sdk_version == version


@pytest.mark.parametrize(
    ("version", "diagnostic"),
    [
        ("0.10.1", "update Metabrowser"),
        ("0.11.0", "update Metabrowser"),
        ("0.9.9", "update the plugin"),
        ("0.010", "invalid sdk_version"),
        ("0.10.0-rc.1", "invalid sdk_version"),
    ],
)
def test_load_manifest_reports_unsupported_sdk_before_unknown_fields(
    tmp_path: Path, version: str, diagnostic: str
) -> None:
    path = tmp_path / "manifest.toml"
    path.write_text(
        f'[plugin]\nname = "future"\nsdk_version = "{version}"\nfuture_field = true\n'
        "[[future_table]]\nname = 'x'\n"
    )
    with pytest.raises(ValueError, match=diagnostic) as exc:
        manifest.load_manifest(path)
    assert "future_field" not in str(exc.value)
    assert "future_table" not in str(exc.value)


def test_validate_consistency_enforces_same_sdk_patch_rule(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(manifest, "PLUGIN_SDK_VERSION", "0.10.2")
    ok = manifest.PluginManifest(plugin=manifest.PluginInfo(name="ok", sdk_version="0.10.1"))
    assert ok.validate_consistency() == []

    too_new = manifest.PluginManifest(
        plugin=manifest.PluginInfo(name="too-new", sdk_version="0.10.3")
    )
    problems = too_new.validate_consistency()
    assert len(problems) == 1
    assert "update Metabrowser" in problems[0]


def test_discovery_reports_sdk_upgrade_hint_for_future_manifest(tmp_path: Path) -> None:
    plugin_dir = tmp_path / "future"
    plugin_dir.mkdir()
    (plugin_dir / "index.js").write_text("export {};\n")
    (plugin_dir / "manifest.toml").write_text(
        '[plugin]\nname = "future"\nsdk_version = "0.11.0"\nfuture_field = true\n'
    )
    result = discover_plugins(extra_dirs=[tmp_path])
    assert any("update Metabrowser" in err and "future_field" not in err for err in result.errors)
