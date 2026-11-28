"""The manifest gate checks supported SDK versions before the manifest schema."""

from pathlib import Path

import pytest

from metabrowser.plugin_loader import manifest


@pytest.mark.parametrize("version", ["0.8", "0.8.0", "0.8.2", "0.8.3"])
def test_load_manifest_accepts_supported_sdk_patches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str
) -> None:
    monkeypatch.setattr(manifest, "PLUGIN_SDK_VERSION", "0.8.3")
    path = tmp_path / "manifest.toml"
    path.write_text(f'[plugin]\nname = "patch"\nsdk_version = "{version}"\n')
    assert manifest.load_manifest(path).plugin.sdk_version == version


@pytest.mark.parametrize(
    ("version", "diagnostic"),
    [
        ("0.8.1", "update Metabrowser"),
        ("0.9.0", "update Metabrowser"),
        ("0.7.9", "update the plugin"),
        ("0.08", "invalid sdk_version"),
        ("0.8.0-rc.1", "invalid sdk_version"),
    ],
)
def test_load_manifest_reports_unsupported_sdk_before_unknown_fields(
    tmp_path: Path, version: str, diagnostic: str
) -> None:
    path = tmp_path / "manifest.toml"
    path.write_text(f'[plugin]\nname = "future"\nsdk_version = "{version}"\nfuture_field = true\n')
    with pytest.raises(ValueError, match=diagnostic) as exc:
        manifest.load_manifest(path)
    assert "future_field" not in str(exc.value)
