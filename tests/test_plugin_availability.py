"""Tests for declarative plugin availability checks across discovery, plugins CLI, and doctor."""

from __future__ import annotations

import importlib.metadata
import json
import os
import sys
from pathlib import Path
from types import ModuleType
from typing import Any, cast

import pytest
from click.testing import CliRunner
from pydantic import ValidationError

from metabrowser.cli.app import create_cli
from metabrowser.plugin_api import PluginAvailability, Remedy
from metabrowser.plugin_loader.availability import evaluate_availability
from metabrowser.plugin_loader.discovery import discover_plugins
from metabrowser.plugin_loader.manifest import load_manifest

_runner = CliRunner()
_cli: Any = create_cli()
_STATUS_GH = Path(__file__).parent / "fixtures" / "github-status"


@pytest.fixture(autouse=True)
def _fake_status_gh(monkeypatch: pytest.MonkeyPatch) -> None:  # pyright: ignore[reportUnusedFunction]
    monkeypatch.setenv("PATH", f"{_STATUS_GH}{os.pathsep}{os.environ.get('PATH', '')}")


def _make_plugin(root: Path, name: str, manifest: str) -> Path:
    pdir = root / name
    pdir.mkdir(parents=True)
    (pdir / "manifest.toml").write_text(manifest, encoding="utf-8")
    (pdir / "index.js").write_text("// stub\n", encoding="utf-8")
    return pdir


def _register_entry_points(
    monkeypatch: pytest.MonkeyPatch,
    specs: list[tuple[str, Path]],
) -> None:
    eps: list[importlib.metadata.EntryPoint] = []
    for idx, (name, pdir) in enumerate(specs):
        mod_name = f"metabrowser_test_avail_ep_{idx}_{name.replace('-', '_')}"
        mod = ModuleType(mod_name)
        cast(Any, mod).plugin_dir = lambda p=pdir: p
        monkeypatch.setitem(sys.modules, mod_name, mod)
        eps.append(
            importlib.metadata.EntryPoint(
                name=name,
                value=f"{mod_name}:plugin_dir",
                group="metabrowser.plugins",
            )
        )
    monkeypatch.setattr(importlib.metadata, "entry_points", lambda **_kwargs: eps)


def test_manifest_validates_availability_pattern(tmp_path: Path) -> None:
    good = _make_plugin(
        tmp_path,
        "good-avail",
        """
[plugin]
name = "good-avail"
sdk_version = "0.10"
availability = "pkg.mod:check_tool"
""",
    )
    assert load_manifest(good / "manifest.toml").plugin.availability == "pkg.mod:check_tool"

    bad = _make_plugin(
        tmp_path,
        "bad-avail",
        """
[plugin]
name = "bad-avail"
sdk_version = "0.10"
availability = "not_a_callable_spec"
""",
    )
    with pytest.raises(ValidationError):
        load_manifest(bad / "manifest.toml")


def test_evaluate_availability_rejects_bad_return_type(monkeypatch: pytest.MonkeyPatch) -> None:
    mod = ModuleType("metabrowser_test_bad_avail_return")
    cast(Any, mod).bad_return = lambda: {"enabled": False}
    cast(Any, mod).bad_state = lambda: PluginAvailability(
        enabled=False,
        doctor_state=cast(Any, "problem"),
        summary="nope",
    )
    monkeypatch.setitem(sys.modules, mod.__name__, mod)

    with pytest.raises(TypeError, match="expected PluginAvailability"):
        evaluate_availability(f"{mod.__name__}:bad_return")
    with pytest.raises(ValueError, match="invalid doctor_state"):
        evaluate_availability(f"{mod.__name__}:bad_state")


def test_discovery_self_disables_and_propagates_requires(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    avail_mod = ModuleType("metabrowser_test_avail_provider")
    cast(Any, avail_mod).check_disabled = lambda: PluginAvailability(
        enabled=False,
        doctor_state="info",
        summary="opt-cli is not on PATH.",
        details=(("opt-cli", "not found on PATH"),),
        remedy=Remedy(
            "Install opt-cli to enable Optional Tool.",
            command="brew install opt-cli",
            url="https://example.com/opt-cli",
        ),
        check_id="opt_cli",
        check_title="Optional CLI",
    )
    monkeypatch.setitem(sys.modules, avail_mod.__name__, avail_mod)

    provider_dir = _make_plugin(
        tmp_path,
        "opt-provider",
        f"""
[plugin]
name = "opt-provider"
display_name = "Optional Provider"
sdk_version = "0.10"
availability = "{avail_mod.__name__}:check_disabled"
register = "metabrowser_test_never_imported_when_disabled"

[[kind]]
id = "opt-kind"
match = {{ ext = ".optk" }}
""",
    )
    dependent_dir = _make_plugin(
        tmp_path,
        "opt-consumer",
        """
[plugin]
name = "opt-consumer"
display_name = "Optional Consumer"
sdk_version = "0.10"
requires = ["opt-provider"]
""",
    )
    _register_entry_points(
        monkeypatch,
        [("opt-provider", provider_dir), ("opt-consumer", dependent_dir)],
    )

    result = discover_plugins()

    assert result.errors == []
    assert "opt-provider" not in {p.name for p in result.plugins}
    assert "opt-consumer" not in {p.name for p in result.plugins}
    disabled_by_name = {d.plugin.name: d.availability for d in result.disabled}
    assert {"opt-provider", "opt-consumer"} <= set(disabled_by_name)
    assert disabled_by_name["opt-provider"].doctor_state == "info"
    assert "requires 'opt-provider', which is disabled" in disabled_by_name["opt-consumer"].summary
    assert "metabrowser_test_never_imported_when_disabled" not in sys.modules

    # CLI plugins list exits 0, shows STATUS=disabled and additive JSON fields.
    list_text = _runner.invoke(_cli, ["plugins", "list"])
    assert list_text.exit_code == 0
    assert "STATUS" in list_text.stdout
    assert "opt-provider" in list_text.stdout
    assert "off" in list_text.stdout
    assert "Disabled plugins:" in list_text.stdout
    assert "brew install opt-cli" in list_text.stdout

    list_json = _runner.invoke(_cli, ["plugins", "list", "--json"])
    assert list_json.exit_code == 0
    payload = json.loads(list_json.stdout)
    assert payload["errors"] == []
    provider_row = next(p for p in payload["plugins"] if p["name"] == "opt-provider")
    assert provider_row["enabled"] is False
    assert provider_row["availability_summary"] == "opt-cli is not on PATH."
    assert provider_row["remedy"] == {
        "text": "Install opt-cli to enable Optional Tool.",
        "command": "brew install opt-cli",
        "url": "https://example.com/opt-cli",
    }

    # CLI plugins show works for disabled plugins in text and JSON.
    show_text = _runner.invoke(_cli, ["plugins", "show", "opt-provider"])
    assert show_text.exit_code == 0
    assert "disabled" in show_text.stdout
    assert "brew install opt-cli" in show_text.stdout

    show_json = _runner.invoke(_cli, ["plugins", "show", "opt-provider", "--json"])
    assert show_json.exit_code == 0
    assert json.loads(show_json.stdout)["plugin"]["enabled"] is False

    # CLI doctor exits 0, appends one availability check (not duplicate for transitive),
    # and mentions disabled count in plugins check.
    doctor_json = _runner.invoke(_cli, ["doctor", "--json"])
    assert doctor_json.exit_code == 0
    doc = json.loads(doctor_json.stdout)
    assert doc["ok"] is True
    assert set(doc) == {"ok", "plugin_count", "problems", "open_in", "github", "checks"}
    plugins_chk = doc["checks"][0]
    assert plugins_chk["id"] == "plugins"
    assert plugins_chk["state"] == "ok"
    assert any(
        d["name"] == "disabled" and d["value"] == str(len(result.disabled))
        for d in plugins_chk["details"]
    )
    opt_checks = [c for c in doc["checks"] if c["id"] == "opt_cli"]
    assert len(opt_checks) == 1
    assert opt_checks[0]["state"] == "info"
    assert opt_checks[0]["remedy"]["command"] == "brew install opt-cli"


def test_discovery_enabled_availability_mounts_plugin_and_doctor_ok_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    avail_mod = ModuleType("metabrowser_test_avail_enabled")
    cast(Any, avail_mod).check_ok = lambda: PluginAvailability(
        enabled=True,
        doctor_state="ok",
        summary="opt-cli 1.2.3 is ready.",
        details=(("opt-cli", "/usr/local/bin/opt-cli (version 1.2.3; needs 1.0.0 or later)"),),
        check_id="opt_cli",
        check_title="Optional CLI",
    )
    monkeypatch.setitem(sys.modules, avail_mod.__name__, avail_mod)

    pdir = _make_plugin(
        tmp_path,
        "opt-enabled",
        f"""
[plugin]
name = "opt-enabled"
display_name = "Optional Enabled"
sdk_version = "0.10"
availability = "{avail_mod.__name__}:check_ok"
""",
    )
    _register_entry_points(monkeypatch, [("opt-enabled", pdir)])

    result = discover_plugins()
    assert result.errors == []
    assert "opt-enabled" not in {d.plugin.name for d in result.disabled}
    loaded = next(p for p in result.plugins if p.name == "opt-enabled")
    assert loaded.availability is not None
    assert loaded.availability.enabled is True

    doctor_json = _runner.invoke(_cli, ["doctor", "--json"])
    assert doctor_json.exit_code == 0
    doc = json.loads(doctor_json.stdout)
    opt_check = next(c for c in doc["checks"] if c["id"] == "opt_cli")
    assert opt_check["state"] == "ok"
    assert opt_check["summary"] == "opt-cli 1.2.3 is ready."


def test_discovery_records_error_when_availability_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    avail_mod = ModuleType("metabrowser_test_avail_raises")

    def _boom() -> PluginAvailability:
        raise RuntimeError("boom")

    cast(Any, avail_mod).boom = _boom
    monkeypatch.setitem(sys.modules, avail_mod.__name__, avail_mod)

    pdir = _make_plugin(
        tmp_path,
        "broken-avail",
        f"""
[plugin]
name = "broken-avail"
sdk_version = "0.10"
availability = "{avail_mod.__name__}:boom"
""",
    )
    _register_entry_points(monkeypatch, [("broken-avail", pdir)])

    result = discover_plugins()
    assert "broken-avail" not in {p.name for p in result.plugins}
    assert "broken-avail" not in {d.plugin.name for d in result.disabled}
    assert any("availability check" in err and "boom" in err for err in result.errors)


def test_doctor_flags_local_availability_and_broken_sidekick_on_disabled_plugin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    local_root = tmp_path / "local"
    _make_plugin(
        local_root,
        "local-avail",
        """
[plugin]
name = "local-avail"
sdk_version = "0.10"
availability = "nonexistent.mod:check"
""",
    )
    doc_local = _runner.invoke(_cli, ["doctor", "--json", "--plugins-dir", str(local_root)])
    assert doc_local.exit_code == 1
    payload = json.loads(doc_local.stdout)
    assert any(
        "local-avail" in p and "availability check" in p and "JavaScript-only" in p
        for p in payload["problems"]
    )

    avail_mod = ModuleType("metabrowser_test_disabled_bad_hook")
    cast(Any, avail_mod).off = lambda: PluginAvailability(
        enabled=False,
        doctor_state="info",
        summary="tool absent",
    )
    monkeypatch.setitem(sys.modules, avail_mod.__name__, avail_mod)
    ep_dir = _make_plugin(
        tmp_path / "ep",
        "disabled-bad-hook",
        f"""
[plugin]
name = "disabled-bad-hook"
sdk_version = "0.10"
availability = "{avail_mod.__name__}:off"

[[data_hook]]
route = "ping"
sidekick = "metabrowser_no_such_module_xyz:handler"
""",
    )
    _register_entry_points(monkeypatch, [("disabled-bad-hook", ep_dir)])
    doc_ep = _runner.invoke(_cli, ["doctor", "--json"])
    assert doc_ep.exit_code == 1
    ep_payload = json.loads(doc_ep.stdout)
    assert any(
        "disabled-bad-hook" in p and "metabrowser_no_such_module_xyz" in p
        for p in ep_payload["problems"]
    )
