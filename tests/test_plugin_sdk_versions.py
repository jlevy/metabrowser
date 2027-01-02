"""The manifest gate checks supported SDK versions before the manifest schema."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from metabrowser.plugin_loader import manifest
from metabrowser.plugin_loader.discovery import discover_plugins


def test_host_sdk_version_parses_cleanly() -> None:
    assert manifest._parse_sdk_version(manifest.PLUGIN_SDK_VERSION) is not None


@pytest.mark.parametrize("version", ["0.10", "0.10.0", "0.10.2", "0.10.3"])
def test_load_manifest_accepts_supported_sdk_patches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str
) -> None:
    monkeypatch.setattr(manifest, "PLUGIN_SDK_VERSION", "0.10.3")
    path = tmp_path / "manifest.toml"
    path.write_text(f'[plugin]\nname = "patch"\nsdk_version = "{version}"\n')
    assert manifest.load_manifest(path).plugin.sdk_version == version


@pytest.mark.parametrize("version", ["1.0", "1.0.0", "1.1.9", "1.2.0", "1.2.3"])
def test_load_manifest_accepts_supported_major_v1_range(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str
) -> None:
    monkeypatch.setattr(manifest, "PLUGIN_SDK_VERSION", "1.2.3")
    path = tmp_path / "manifest.toml"
    path.write_text(f'[plugin]\nname = "v1"\nsdk_version = "{version}"\n')
    assert manifest.load_manifest(path).plugin.sdk_version == version


@pytest.mark.parametrize(
    ("version", "diagnostic"),
    [
        ("0.10.1", "update Metabrowser"),
        ("0.11.0", "update Metabrowser"),
        ("1.0", "update Metabrowser"),
        ("1.0.0", "update Metabrowser"),
        ("0.9.9", "update the plugin"),
        ("0.010", "invalid sdk_version"),
        ("0.10.0-rc.1", "invalid sdk_version"),
        ("0." + "9" * 5000, "invalid sdk_version"),
    ],
)
def test_load_manifest_reports_unsupported_sdk_before_unknown_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str, diagnostic: str
) -> None:
    monkeypatch.setattr(manifest, "PLUGIN_SDK_VERSION", "0.10")
    path = tmp_path / "manifest.toml"
    path.write_text(
        f'[plugin]\nname = "future"\nsdk_version = "{version}"\nfuture_field = true\n'
        "[[future_table]]\nname = 'x'\n"
    )
    with pytest.raises(ValueError, match=diagnostic) as exc:
        manifest.load_manifest(path)
    assert "future_field" not in str(exc.value)
    assert "future_table" not in str(exc.value)


@pytest.mark.parametrize(
    "plugin_header",
    [
        '[plugin]\nname = "com.acme.future"\nsdk_version = "0.11.0"\nfuture_field = true\n',
        '[plugin]\nsdk_version = "1.0.0"\nfuture_field = true\n',
    ],
)
def test_load_manifest_checks_explicit_future_sdk_regardless_of_plugin_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, plugin_header: str
) -> None:
    monkeypatch.setattr(manifest, "PLUGIN_SDK_VERSION", "0.10")
    path = tmp_path / "manifest.toml"
    path.write_text(f"{plugin_header}[[future_table]]\nname = 'x'\n")
    with pytest.raises(ValueError, match="update Metabrowser") as exc:
        manifest.load_manifest(path)
    assert "future_field" not in str(exc.value)
    assert "future_table" not in str(exc.value)
    assert "com.acme.future" not in str(exc.value)


def test_load_manifest_checks_omitted_sdk_before_unknown_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(manifest, "PLUGIN_SDK_VERSION", "0.10")
    path = tmp_path / "manifest.toml"
    path.write_text('[plugin]\nname = "legacy"\nfuture_field = true\n')
    with pytest.raises(ValueError, match=r"targets plugin SDK '0\.1'.*update the plugin") as exc:
        manifest.load_manifest(path)
    assert "future_field" not in str(exc.value)


def test_load_manifest_still_enforces_extra_forbid_when_sdk_is_compatible(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(manifest, "PLUGIN_SDK_VERSION", "0.10.2")
    path = tmp_path / "manifest.toml"
    path.write_text('[plugin]\nname = "bad-field"\nsdk_version = "0.10.0"\nfuture_field = true\n')
    with pytest.raises(ValidationError, match="future_field"):
        manifest.load_manifest(path)


def test_invalid_host_sdk_version_raises_value_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(manifest, "PLUGIN_SDK_VERSION", "not-a-version")
    with pytest.raises(ValueError, match="invalid host plugin SDK version"):
        manifest._sdk_version_problem("sample", "0.10")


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

    monkeypatch.setattr(manifest, "PLUGIN_SDK_VERSION", "1.2.3")
    v1_next_major = manifest.PluginManifest(
        plugin=manifest.PluginInfo(name="v2", sdk_version="2.0.0")
    )
    assert any("update Metabrowser" in p for p in v1_next_major.validate_consistency())
    v0_old = manifest.PluginManifest(plugin=manifest.PluginInfo(name="v0", sdk_version="0.10"))
    assert any("update the plugin" in p for p in v0_old.validate_consistency())


def test_discovery_reports_sdk_upgrade_hint_for_future_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(manifest, "PLUGIN_SDK_VERSION", "0.10")
    plugin_dir = tmp_path / "future"
    plugin_dir.mkdir()
    (plugin_dir / "index.js").write_text("export {};\n")
    (plugin_dir / "manifest.toml").write_text(
        '[plugin]\nname = "future"\nsdk_version = "0.11.0"\nfuture_field = true\n'
    )
    result = discover_plugins(extra_dirs=[tmp_path])
    assert any("update Metabrowser" in err and "future_field" not in err for err in result.errors)


def test_discovery_reports_sdk_upgrade_hint_even_without_index_js(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(manifest, "PLUGIN_SDK_VERSION", "0.10")
    plugin_dir = tmp_path / "future-no-js"
    plugin_dir.mkdir()
    (plugin_dir / "manifest.toml").write_text(
        '[plugin]\nname = "future-no-js"\nsdk_version = "1.0.0"\n'
    )
    result = discover_plugins(extra_dirs=[tmp_path])
    assert any("update Metabrowser" in err and "index.js" not in err for err in result.errors)
