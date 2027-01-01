"""Tests for fdu CLI discovery, version floor, capability probing, and self-disabling plugin."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner
from starlette.testclient import TestClient

from metabrowser.builtin_plugins.code_analysis import fdu_status as fdu_status_mod
from metabrowser.builtin_plugins.code_analysis.fdu_status import (
    CODE_ANALYSIS_ENABLED,
    FDU_MINIMUM_LABEL,
    INSTALL_COMMAND,
    INSTALL_PAGE,
    fdu_executable,
    fdu_status,
    fdu_status_sync,
    fdu_upgrade_remedy,
    forget_fdu_status,
    parse_fdu_version,
    plugin_availability,
)
from metabrowser.cli.app import create_cli
from metabrowser.file_kinds import VIEW_REGISTRY
from metabrowser.keymap import check_view_keys
from metabrowser.plugin_loader.discovery import discover_plugins
from metabrowser.plugin_loader.manifest import merge_views, view_entry
from metabrowser.plugin_loader.static_assets import build_plugin_routes, plugin_asset_trees

_runner = CliRunner()
_cli: Any = create_cli()
_STATUS_GH = Path(__file__).parent / "fixtures" / "github-status"
_STATUS_FDU = Path(__file__).parent / "fixtures" / "fdu-status"
_NO_REAL_FDU = str(Path(__file__).resolve().parent / "no-real-fdu")


def _path_without_fdu(raw_path: str) -> str:
    kept: list[str] = []
    for entry in raw_path.split(os.pathsep):
        if not entry:
            continue
        candidate = Path(entry) / "fdu"
        if candidate.is_file() and os.access(candidate, os.X_OK):
            continue
        kept.append(entry)
    return os.pathsep.join(kept)


def test_parse_fdu_version_variants() -> None:
    assert parse_fdu_version("fdu 0.8.1\n") == "0.8.1"
    assert parse_fdu_version("fdu v0.9.0-beta.1 (abc123)") == "0.9.0-beta.1"
    assert parse_fdu_version("0.8.0") == "0.8.0"
    assert parse_fdu_version("garbage") is None
    assert parse_fdu_version("") is None


def test_fdu_upgrade_remedy_matches_install_method(tmp_path: Path) -> None:
    brew_cellar = tmp_path / "Cellar" / "fdu" / "0.7.0" / "bin" / "fdu"
    brew_cellar.parent.mkdir(parents=True)
    brew_cellar.write_text("", encoding="utf-8")
    assert fdu_upgrade_remedy(str(brew_cellar)).command == "brew upgrade fdu"

    cargo = tmp_path / ".cargo" / "bin" / "fdu"
    cargo.parent.mkdir(parents=True)
    cargo.write_text("", encoding="utf-8")
    assert fdu_upgrade_remedy(str(cargo)).command == "cargo install --locked fdu"

    uv_root = tmp_path / "uv" / "tools" / "fdu"
    uv_bin = uv_root / "bin" / "fdu"
    uv_bin.parent.mkdir(parents=True)
    uv_bin.write_text("", encoding="utf-8")
    (uv_root / "uv-receipt.toml").write_text("[tool]\n", encoding="utf-8")
    assert fdu_upgrade_remedy(str(uv_bin)).command == "uv tool upgrade fdu"

    other = tmp_path / "custom" / "fdu"
    other.parent.mkdir(parents=True)
    other.write_text("", encoding="utf-8")
    other_remedy = fdu_upgrade_remedy(str(other))
    assert other_remedy.command is None
    assert other_remedy.url == INSTALL_PAGE


def test_code_analysis_disabled_by_default_without_spawning_fdu(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With the default flag off, code-analysis stays disabled and never spawns fdu."""
    assert CODE_ANALYSIS_ENABLED is False
    monkeypatch.setenv(
        "PATH",
        f"{_STATUS_GH}{os.pathsep}{_STATUS_FDU}{os.pathsep}{os.environ.get('PATH', '')}",
    )
    monkeypatch.setenv("FAKE_FDU_STATUS", "ok")
    forget_fdu_status()

    real_run = subprocess.run

    def _forbid_fdu(args: Any, *pos: Any, **kwargs: Any) -> Any:
        cmd = args[0] if isinstance(args, (list, tuple)) and args else str(args)
        if Path(str(cmd)).name == "fdu":
            raise AssertionError(f"fdu subprocess must not be spawned while disabled: {args!r}")
        return real_run(args, *pos, **kwargs)

    monkeypatch.setattr(subprocess, "run", _forbid_fdu)

    avail = plugin_availability()
    assert avail.enabled is False
    assert avail.doctor_state == "info"
    assert avail.summary == "Disabled while in progress"
    assert avail.check_id == "fdu"
    assert avail.check_title == "Code analysis (fdu)"
    assert avail.remedy is None

    result = discover_plugins()
    assert result.errors == []
    assert "code-analysis" not in {p.name for p in result.plugins}
    assert "code-analysis" not in plugin_asset_trees(result.plugins)
    assert not any(view.id == "code" for plugin in result.plugins for view in plugin.manifest.view)
    assert not any(
        "code-analysis" in getattr(route, "path", "")
        for route in build_plugin_routes(result.plugins)
    )
    disabled = next(d for d in result.disabled if d.plugin.name == "code-analysis")
    assert disabled.availability == avail

    doc_res = _runner.invoke(_cli, ["doctor", "--json"])
    assert doc_res.exit_code == 0
    doc = json.loads(doc_res.stdout)
    assert doc["ok"] is True
    fdu_chk = next(c for c in doc["checks"] if c["id"] == "fdu")
    assert fdu_chk["title"] == "Code analysis (fdu)"
    assert fdu_chk["state"] == "info"
    assert fdu_chk["summary"] == "Disabled while in progress"
    assert fdu_chk["remedy"] is None


def test_code_analysis_self_disables_when_fdu_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fdu_status_mod, "CODE_ANALYSIS_ENABLED", True)
    clean_path = _path_without_fdu(f"{_STATUS_GH}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setenv("PATH", clean_path)
    forget_fdu_status()

    status = fdu_status_sync()
    assert status.state == "fdu_missing"
    assert status.enabled is False
    assert status.remedy is not None
    assert status.remedy.command == INSTALL_COMMAND

    avail = plugin_availability()
    assert avail.enabled is False
    assert avail.doctor_state == "info"
    assert avail.check_id == "fdu"

    result = discover_plugins()
    assert result.errors == []
    assert "code-analysis" not in {p.name for p in result.plugins}
    disabled = next(d for d in result.disabled if d.plugin.name == "code-analysis")
    assert disabled.availability.doctor_state == "info"

    # Server routes built from enabled plugins mount nothing for code-analysis.
    routes = build_plugin_routes(result.plugins)
    assert not any("code-analysis" in getattr(r, "path", "") for r in routes)

    # Doctor exits 0 with calm info row for fdu.
    doc_res = _runner.invoke(_cli, ["doctor", "--json"])
    assert doc_res.exit_code == 0
    doc = json.loads(doc_res.stdout)
    assert doc["ok"] is True
    fdu_chk = next(c for c in doc["checks"] if c["id"] == "fdu")
    assert fdu_chk["state"] == "info"
    assert fdu_chk["remedy"]["command"] == INSTALL_COMMAND


def test_code_analysis_enables_automatically_when_fdu_available(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(fdu_status_mod, "CODE_ANALYSIS_ENABLED", True)
    monkeypatch.setenv(
        "PATH",
        f"{_STATUS_GH}{os.pathsep}{_STATUS_FDU}{os.pathsep}{os.environ.get('PATH', '')}",
    )
    monkeypatch.setenv("FAKE_FDU_STATUS", "ok")
    forget_fdu_status()

    result = discover_plugins()
    assert result.errors == []
    assert result.disabled == []
    plugin = next(p for p in result.plugins if p.name == "code-analysis")
    assert plugin.availability is not None
    assert plugin.availability.enabled is True
    assert plugin.availability.doctor_state == "ok"

    # Verify folder view key 'e' has zero collisions with existing folder views or shell keys.
    folder_plugin_views = [
        view_entry(v) for p in result.plugins for v in p.manifest.view if v.kind == "folder"
    ]
    merged = merge_views(VIEW_REGISTRY.get("folder", []), folder_plugin_views)
    key_check = check_view_keys("folder", merged)
    assert key_check.problems == []
    code_view = next(v for v in key_check.views if v["id"] == "code")
    assert code_view["key"] == "e"

    # Status route answers with probed capability flags.
    from starlette.applications import Starlette

    app = Starlette(routes=build_plugin_routes(result.plugins))
    with TestClient(app) as client:
        resp = client.get("/api/plugin/code-analysis/status")
        assert resp.status_code == 200
        body = resp.json()
        assert body["state"] == "ok"
        assert body["fdu_version"] == "0.8.1"
        assert body["fdu_minimum"] == FDU_MINIMUM_LABEL
        assert body["graph_supported"] is True
        assert body["graph_ignored_flag_supported"] is False

        monkeypatch.setenv("FAKE_FDU_STATUS", "ok-graph-ignored")
        resp2 = client.get("/api/plugin/code-analysis/status?fresh=1")
        assert resp2.status_code == 200
        assert resp2.json()["graph_ignored_flag_supported"] is True


@pytest.mark.parametrize("variant", ["too-old", "failed"])
def test_incompatible_fdu_leaves_no_code_tab_routes_or_assets(
    monkeypatch: pytest.MonkeyPatch, variant: str
) -> None:
    monkeypatch.setattr(fdu_status_mod, "CODE_ANALYSIS_ENABLED", True)
    monkeypatch.setenv(
        "PATH",
        f"{_STATUS_GH}{os.pathsep}{_STATUS_FDU}{os.pathsep}{os.environ.get('PATH', '')}",
    )
    monkeypatch.setenv("FAKE_FDU_STATUS", variant)
    forget_fdu_status()
    result = discover_plugins()
    assert not result.errors
    assert "code-analysis" not in plugin_asset_trees(result.plugins)
    assert not any(view.id == "code" for plugin in result.plugins for view in plugin.manifest.view)
    assert not any(
        "code-analysis" in getattr(route, "path", "")
        for route in build_plugin_routes(result.plugins)
    )
    disabled = next(item for item in result.disabled if item.plugin.name == "code-analysis")
    assert disabled.availability.doctor_state == "warning"


def test_code_analysis_disables_with_warning_when_fdu_too_old_or_failed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(fdu_status_mod, "CODE_ANALYSIS_ENABLED", True)
    monkeypatch.setenv(
        "PATH",
        f"{_STATUS_GH}{os.pathsep}{_STATUS_FDU}{os.pathsep}{os.environ.get('PATH', '')}",
    )

    monkeypatch.setenv("FAKE_FDU_STATUS", "too-old")
    forget_fdu_status()
    old_status = asyncio.run(fdu_status(fresh=True))
    assert old_status.state == "fdu_too_old"
    assert old_status.fdu_version == "0.7.0"
    assert old_status.to_availability().doctor_state == "warning"

    monkeypatch.setenv("FAKE_FDU_STATUS", "failed")
    forget_fdu_status()
    failed_status = asyncio.run(fdu_status(fresh=True))
    assert failed_status.state == "fdu_failed"
    assert failed_status.to_availability().doctor_state == "warning"

    # Doctor still exits 0 (warnings never fail doctor).
    doc_res = _runner.invoke(_cli, ["doctor", "--json"])
    assert doc_res.exit_code == 0
    doc = json.loads(doc_res.stdout)
    fdu_chk = next(c for c in doc["checks"] if c["id"] == "fdu")
    assert fdu_chk["state"] == "warning"


@pytest.mark.live_fdu
def test_live_fdu_status_matches_installed_binary(monkeypatch: pytest.MonkeyPatch) -> None:
    host_path = os.pathsep.join(
        entry
        for entry in os.environ.get("PATH", "").split(os.pathsep)
        if entry and os.path.abspath(entry) != _NO_REAL_FDU
    )
    monkeypatch.setenv("PATH", host_path)
    if fdu_executable() is None:
        # Host runner (e.g. CI) has no fdu installed; deterministic stand-ins above cover all states.
        return
    forget_fdu_status()
    status = asyncio.run(fdu_status(fresh=True))
    assert status.state == "ok"
    assert status.fdu_path is not None
    assert status.fdu_version is not None
    assert status.graph_supported is True
