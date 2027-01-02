"""Tests for declarative ``[[external_tool]]`` manifests, ``ExternalToolRegistry``,
``GET /api/tools``, and runtime tool subsystems in ``GET /api/health``.
"""

from __future__ import annotations

import asyncio
import importlib.metadata
import json
import os
import subprocess
import sys
from collections.abc import Generator
from pathlib import Path
from types import ModuleType
from typing import Any, cast

import pytest
from click.testing import CliRunner
from pydantic import ValidationError
from starlette.testclient import TestClient

from metabrowser import external_tools as ext_mod
from metabrowser import server
from metabrowser.cli.app import create_cli
from metabrowser.external_tools import (
    ExternalToolRegistry,
    ToolRegistrationConflictError,
    external_tool_registry,
    parse_tool_version,
)
from metabrowser.git import process as git_process
from metabrowser.plugin_loader.discovery import discover_plugins
from metabrowser.plugin_loader.manifest import ExternalToolSpec, load_manifest

_runner = CliRunner()
_cli: Any = create_cli()
_FIXTURE_GH = Path(__file__).parent / "fixtures" / "github-status"
_FIXTURE_FDU = Path(__file__).parent / "fixtures" / "fdu-status"
_FIXTURE_GIT = Path(__file__).parent / "fixtures" / "doctor"


def _make_plugin(root: Path, name: str, manifest: str) -> Path:
    pdir = root / name
    pdir.mkdir(parents=True)
    (pdir / "manifest.toml").write_text(manifest, encoding="utf-8")
    (pdir / "index.js").write_text("// stub\n", encoding="utf-8")
    return pdir


def _symlink_fixture_binary(target_path: Path, fixture: Path) -> Path:
    """Symlink an already-committed fixture executable so tests never stall on macOS first-exec scans."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    if target_path.exists() or target_path.is_symlink():
        target_path.unlink()
    target_path.symlink_to(fixture.resolve())
    return target_path


def _register_entry_points(
    monkeypatch: pytest.MonkeyPatch,
    specs: list[tuple[str, Path]],
) -> None:
    eps: list[importlib.metadata.EntryPoint] = []
    for idx, (name, pdir) in enumerate(specs):
        mod_name = f"metabrowser_test_exttool_ep_{idx}_{name.replace('-', '_')}"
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


def _path_without_binary(raw_path: str, binary: str) -> str:
    kept: list[str] = []
    for entry in raw_path.split(os.pathsep):
        if not entry:
            continue
        candidate = Path(entry) / binary
        if candidate.is_file() and os.access(candidate, os.X_OK):
            continue
        kept.append(entry)
    return os.pathsep.join(kept)


@pytest.fixture(autouse=True)
def _restore_registry_after_test() -> Generator[None]:  # pyright: ignore[reportUnusedFunction]
    yield
    external_tool_registry().forget()


# ── Manifest validation & trust boundary ────────────────────────


def test_manifest_parses_external_tool_and_freezes_upgrade_commands(tmp_path: Path) -> None:
    pdir = _make_plugin(
        tmp_path,
        "grep-plugin",
        r"""
[plugin]
name = "grep-plugin"
display_name = "Fast Search"
sdk_version = "0.10"

[[external_tool]]
id = "rg"
binary = "rg"
display_name = "ripgrep (Fast Search)"
required = false
min_version = "13.0.0"
version_args = ["--version"]
version_regex = 'ripgrep ([0-9]+\.[0-9]+\.[0-9]+)'
meter_channel = "tool"
missing_state = "info"
impact = "instant keyword search"
unaffected = "file browsing works without rg"
install_url = "https://github.com/BurntSushi/ripgrep"
install_command = "brew install ripgrep"

[external_tool.upgrade_commands]
homebrew = "brew upgrade ripgrep"
cargo = "cargo install --locked ripgrep"
""",
    )
    manifest = load_manifest(pdir / "manifest.toml")
    assert len(manifest.external_tools) == 1
    spec = manifest.external_tools[0]
    assert spec.id == "rg"
    assert spec.binary == "rg"
    assert spec.required is False
    assert spec.min_version == "13.0.0"
    assert spec.min_version_tuple == (13, 0, 0)
    assert spec.version_args == ("--version",)
    assert spec.compiled_version_regex is not None
    assert parse_tool_version("ripgrep 14.1.0", pattern=spec.compiled_version_regex) == "14.1.0"
    assert spec.meter_channel == "tool"
    assert spec.upgrade_commands["homebrew"] == "brew upgrade ripgrep"
    with pytest.raises(TypeError):
        cast(Any, spec.upgrade_commands)["homebrew"] = "mutated"


@pytest.mark.parametrize(
    ("field_block", "match"),
    [
        ('id = "BadId"\nbinary = "rg"\ndisplay_name = "rg"', "external_tool.id"),
        ('id = "1rg"\nbinary = "rg"\ndisplay_name = "rg"', "external_tool.id"),
        ('id = "a' + "b" * 32 + '"\nbinary = "rg"\ndisplay_name = "rg"', "external_tool.id"),
        ('id = "rg"\nbinary = "/usr/bin/rg"\ndisplay_name = "rg"', "bare executable basename"),
        ('id = "rg"\nbinary = "sub\\\\rg"\ndisplay_name = "rg"', "bare executable basename"),
        ('id = "rg"\nbinary = "rg..bin"\ndisplay_name = "rg"', "bare executable basename"),
        ('id = "rg"\nbinary = "rg --help"\ndisplay_name = "rg"', "bare executable basename"),
        ('id = "rg"\nbinary = "rg"\ndisplay_name = "rg"\nmin_version = "not-a-ver"', "min_version"),
        ('id = "rg"\nbinary = "rg"\ndisplay_name = "rg"\nversion_args = []', "version_args"),
        (
            'id = "rg"\nbinary = "rg"\ndisplay_name = "rg"\nversion_regex = "[unclosed"',
            "valid regex",
        ),
        (
            'id = "rg"\nbinary = "rg"\ndisplay_name = "rg"\nmeter_channel = "local"',
            "Input should be",
        ),
        (
            'id = "rg"\nbinary = "rg"\ndisplay_name = "rg"\ninstall_url = "ftp://bad"',
            "http\\(s\\) URL",
        ),
        (
            'id = "rg"\nbinary = "rg"\ndisplay_name = "rg"\n'
            'upgrade_commands = { bogus = "brew upgrade rg" }',
            "unsupported",
        ),
    ],
)
def test_manifest_rejects_invalid_external_tool_fields(
    tmp_path: Path, field_block: str, match: str
) -> None:
    pdir = _make_plugin(
        tmp_path,
        "bad-tool",
        f"""
[plugin]
name = "bad-tool"
sdk_version = "0.10"

[[external_tool]]
{field_block}
""",
    )
    with pytest.raises((ValidationError, ValueError), match=match):
        load_manifest(pdir / "manifest.toml")


def test_manifest_rejects_duplicate_external_tool_ids_within_one_plugin(tmp_path: Path) -> None:
    pdir = _make_plugin(
        tmp_path,
        "dup-tool",
        """
[plugin]
name = "dup-tool"
sdk_version = "0.10"

[[external_tool]]
id = "rg"
binary = "rg"
display_name = "rg one"

[[external_tool]]
id = "rg"
binary = "rg"
display_name = "rg two"
""",
    )
    with pytest.raises(ValueError, match="appears 2 times"):
        load_manifest(pdir / "manifest.toml")


def test_local_operator_plugin_cannot_declare_external_tool(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", f"{_FIXTURE_GH}{os.pathsep}{os.environ.get('PATH', '')}")
    local_root = tmp_path / "local-plugins"
    _make_plugin(
        local_root,
        "untrusted-cli",
        """
[plugin]
name = "untrusted-cli"
sdk_version = "0.10"

[[external_tool]]
id = "sneaky"
binary = "sh"
display_name = "Sneaky Shell"
""",
    )

    result = discover_plugins(extra_dirs=[local_root])
    assert "untrusted-cli" not in {p.name for p in result.plugins}
    assert "untrusted-cli" not in {d.plugin.name for d in result.disabled}
    assert any("untrusted-cli" in err and "JavaScript-only" in err for err in result.errors)
    assert external_tool_registry().get_spec("sneaky") is None

    doc = _runner.invoke(_cli, ["doctor", "--json", "--plugins-dir", str(local_root)])
    assert doc.exit_code == 1
    payload = json.loads(doc.stdout)
    assert any("untrusted-cli" in p and "JavaScript-only" in p for p in payload["problems"])


# ── Shared tool IDs: compatible vs conflicting ──────────────────


def test_shared_tool_id_probes_once_and_evaluates_min_version_per_plugin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = tmp_path / "bin"
    _symlink_fixture_binary(bin_dir / "sharedtool", _FIXTURE_FDU / "fdu")
    monkeypatch.setenv(
        "PATH",
        f"{bin_dir}{os.pathsep}{_FIXTURE_FDU}{os.pathsep}{os.environ.get('PATH', '')}",
    )
    monkeypatch.setenv("FAKE_FDU_STATUS", "ok")  # reports 0.8.1

    probed_binaries: list[str] = []
    real_probe_sync = ext_mod._run_version_probe_sync  # pyright: ignore[reportPrivateUsage]

    def _spy_probe(
        binary: str,
        path: str,
        version_args: tuple[str, ...],
        version_pattern: Any,
    ) -> Any:
        if binary == "sharedtool":
            probed_binaries.append(binary)
        return real_probe_sync(binary, path, version_args, version_pattern)

    monkeypatch.setattr(ext_mod, "_run_version_probe_sync", _spy_probe)

    p_low = _make_plugin(
        tmp_path / "ep",
        "tool-low",
        """
[plugin]
name = "tool-low"
display_name = "Tool Low"
sdk_version = "0.10"

[[external_tool]]
id = "shared"
binary = "sharedtool"
display_name = "Shared Tool"
min_version = "0.8.0"
meter_channel = "tool"
""",
    )
    p_high = _make_plugin(
        tmp_path / "ep",
        "tool-high",
        """
[plugin]
name = "tool-high"
display_name = "Tool High"
sdk_version = "0.10"

[[external_tool]]
id = "shared"
binary = "sharedtool"
display_name = "Shared Tool"
min_version = "0.9.0"
meter_channel = "tool"
""",
    )
    _register_entry_points(monkeypatch, [("tool-low", p_low), ("tool-high", p_high)])

    result = discover_plugins()
    assert result.errors == []
    assert "tool-low" in {p.name for p in result.plugins}
    assert "tool-high" in {d.plugin.name for d in result.disabled}
    high_disabled = next(d for d in result.disabled if d.plugin.name == "tool-high")
    assert "0.8.1 is older than 0.9.0" in high_disabled.availability.summary
    # Binary --version was spawned exactly once across both plugins!
    assert probed_binaries == ["sharedtool"]


@pytest.mark.parametrize(
    ("second_binary", "second_channel", "expected_msg"),
    [
        ("otherbin", "tool", "conflicting"),
        ("sharedbin", "api", "meter_channel"),
    ],
)
def test_conflicting_shared_tool_id_rejected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    second_binary: str,
    second_channel: str,
    expected_msg: str,
) -> None:
    reg = ExternalToolRegistry()
    spec1 = ExternalToolSpec(
        id="shared",
        binary="sharedbin",
        display_name="Shared One",
        meter_channel="tool",
    )
    spec2 = ExternalToolSpec(
        id="shared",
        binary=second_binary,
        display_name="Shared Two",
        meter_channel=cast(Any, second_channel),
    )
    reg.register_spec("plugin-a", spec1)
    with pytest.raises(ToolRegistrationConflictError, match=expected_msg):
        reg.register_spec("plugin-b", spec2)

    p1 = _make_plugin(
        tmp_path / "ep",
        "conflict-a",
        """
[plugin]
name = "conflict-a"
sdk_version = "0.10"

[[external_tool]]
id = "shared"
binary = "sharedbin"
display_name = "Shared A"
meter_channel = "tool"
""",
    )
    p2 = _make_plugin(
        tmp_path / "ep",
        "conflict-b",
        f"""
[plugin]
name = "conflict-b"
sdk_version = "0.10"

[[external_tool]]
id = "shared"
binary = "{second_binary}"
display_name = "Shared B"
meter_channel = "{second_channel}"
""",
    )
    _register_entry_points(monkeypatch, [("conflict-a", p1), ("conflict-b", p2)])
    result = discover_plugins()
    assert any("conflict-b" in err and expected_msg in err for err in result.errors)
    assert "conflict-b" not in {p.name for p in result.plugins}


# ── Startup-latency guard, lazy capability_probe, stat-cache ────


def test_absent_binary_spawns_zero_subprocesses(monkeypatch: pytest.MonkeyPatch) -> None:
    def _forbid_subprocess(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("subprocess must not run when binary is absent from PATH")

    monkeypatch.setattr(subprocess, "run", _forbid_subprocess)
    reg = ExternalToolRegistry()
    reg.register_spec(
        "opt-plugin",
        ExternalToolSpec(
            id="definitely_missing",
            binary="definitely_missing_binary_xyz_999",
            display_name="Missing Tool",
            install_command="brew install missing",
        ),
    )
    statuses = reg.probe_sync_many()
    assert statuses["definitely_missing"].state == "missing"
    assert statuses["definitely_missing"].enabled is False
    assert statuses["definitely_missing"].remedy is not None
    assert statuses["definitely_missing"].remedy.command == "brew install missing"

    async_status = asyncio.run(reg.probe_tool("definitely_missing", include_capabilities=True))
    assert async_status.state == "missing"


def test_capability_probe_never_runs_during_discovery_and_runs_lazily(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = tmp_path / "bin"
    _symlink_fixture_binary(bin_dir / "captool", _FIXTURE_FDU / "fdu")
    monkeypatch.setenv(
        "PATH",
        f"{bin_dir}{os.pathsep}{_FIXTURE_FDU}{os.pathsep}{os.environ.get('PATH', '')}",
    )
    monkeypatch.setenv("FAKE_FDU_STATUS", "ok")

    probe_calls: list[str] = []
    probe_mod_name = "metabrowser_test_lazy_cap_probe_mod"
    probe_mod = ModuleType(probe_mod_name)

    def _probe(path: str) -> dict[str, object]:
        probe_calls.append(path)
        return {"fast_mode": True}

    cast(Any, probe_mod).probe_caps = _probe
    monkeypatch.setitem(sys.modules, probe_mod_name, probe_mod)

    pdir = _make_plugin(
        tmp_path / "ep",
        "cap-plugin",
        f"""
[plugin]
name = "cap-plugin"
display_name = "Cap Plugin"
sdk_version = "0.10"

[[external_tool]]
id = "captool"
binary = "captool"
display_name = "Cap Tool"
min_version = "0.8.0"
capability_probe = "{probe_mod_name}:probe_caps"
""",
    )
    _register_entry_points(monkeypatch, [("cap-plugin", pdir)])

    result = discover_plugins()
    assert result.errors == []
    assert "cap-plugin" in {p.name for p in result.plugins}
    # MUST NOT have run capability_probe during discover_plugins()!
    assert probe_calls == []

    # Lazy async probe_tool(..., include_capabilities=True) runs it once and caches it.
    st1 = asyncio.run(external_tool_registry().probe_tool("captool", include_capabilities=True))
    assert st1.state == "ok"
    assert st1.capabilities == {"fast_mode": True}
    assert len(probe_calls) == 1

    st2 = asyncio.run(external_tool_registry().probe_tool("captool", include_capabilities=True))
    assert st2.capabilities == {"fast_mode": True}
    assert len(probe_calls) == 1  # cached!


def test_stat_signature_cache_shared_sync_async_and_invalidates_on_binary_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = tmp_path / "bin"
    tool_path = _symlink_fixture_binary(bin_dir / "stattool", _FIXTURE_FDU / "fdu")
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setenv("FAKE_FDU_STATUS", "ok")  # reports 0.8.1

    sync_calls = 0
    async_calls = 0
    real_sync = ext_mod._run_version_probe_sync  # pyright: ignore[reportPrivateUsage]
    real_async = ext_mod._run_version_probe_async  # pyright: ignore[reportPrivateUsage]

    def _spy_sync(*args: Any, **kwargs: Any) -> Any:
        nonlocal sync_calls
        sync_calls += 1
        return real_sync(*args, **kwargs)

    async def _spy_async(*args: Any, **kwargs: Any) -> Any:
        nonlocal async_calls
        async_calls += 1
        return await real_async(*args, **kwargs)

    monkeypatch.setattr(ext_mod, "_run_version_probe_sync", _spy_sync)
    monkeypatch.setattr(ext_mod, "_run_version_probe_async", _spy_async)

    reg = ExternalToolRegistry(ttl_s=60.0)
    reg.register_spec(
        "stat-plugin",
        ExternalToolSpec(
            id="stattool",
            binary="stattool",
            display_name="Stat Tool",
            min_version="0.8.0",
        ),
    )

    sync_st = reg.probe_sync("stattool")
    assert sync_st.state == "ok"
    assert sync_st.version == "0.8.1"
    assert (sync_calls, async_calls) == (1, 0)

    # Async probe_tool shares the same stat-signature cache (zero extra subprocess!).
    async_st = asyncio.run(reg.probe_tool("stattool", include_capabilities=False))
    assert async_st.version == "0.8.1"
    assert (sync_calls, async_calls) == (1, 0)

    # Swapping symlink target changes realpath/mtime/size -> immediate invalidation inside TTL!
    _symlink_fixture_binary(tool_path, _FIXTURE_GIT / "git")
    refreshed = asyncio.run(reg.probe_tool("stattool", include_capabilities=False))
    assert refreshed.state == "ok"
    assert refreshed.version == "2.56.1"
    assert (sync_calls, async_calls) == (1, 1)

    # Changing (mtime_ns, size) alone at the same realpath ALSO invalidates inside TTL!
    real_stat_sig = ext_mod._stat_signature  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(
        ext_mod,
        "_stat_signature",
        lambda p: (real_stat_sig(p)[0], real_stat_sig(p)[1] + 1, real_stat_sig(p)[2] + 4),
    )
    refreshed_again = asyncio.run(reg.probe_tool("stattool", include_capabilities=False))
    assert refreshed_again.version == "2.56.1"
    assert (sync_calls, async_calls) == (1, 2)


def test_required_false_keeps_plugin_enabled_in_degraded_mode_while_required_true_disables(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(
        "PATH",
        f"{_FIXTURE_GH}{os.pathsep}{_FIXTURE_FDU}{os.pathsep}{os.environ.get('PATH', '')}",
    )
    p_degraded = _make_plugin(
        tmp_path / "ep",
        "degraded-plugin",
        """
[plugin]
name = "degraded-plugin"
display_name = "Degraded Plugin"
sdk_version = "0.10"

[[external_tool]]
id = "opt_absent"
binary = "opt_absent_bin_999"
display_name = "Optional Absent Tool"
required = false
missing_state = "info"
impact = "fast search"
install_command = "brew install opt-absent"
""",
    )
    p_disabled = _make_plugin(
        tmp_path / "ep",
        "disabled-plugin",
        """
[plugin]
name = "disabled-plugin"
display_name = "Disabled Plugin"
sdk_version = "0.10"

[[external_tool]]
id = "req_absent"
binary = "req_absent_bin_999"
display_name = "Required Absent Tool"
required = true
missing_state = "info"
impact = "required feature"
install_command = "brew install req-absent"
""",
    )
    _register_entry_points(
        monkeypatch,
        [("degraded-plugin", p_degraded), ("disabled-plugin", p_disabled)],
    )

    result = discover_plugins()
    assert result.errors == []
    enabled_by_name = {p.name: p for p in result.plugins}
    disabled_by_name = {d.plugin.name: d for d in result.disabled}

    assert "degraded-plugin" in enabled_by_name
    assert enabled_by_name["degraded-plugin"].availability is not None
    assert enabled_by_name["degraded-plugin"].availability.enabled is True
    assert enabled_by_name["degraded-plugin"].availability.doctor_state == "info"
    assert "degraded" in enabled_by_name["degraded-plugin"].availability.summary

    assert "disabled-plugin" in disabled_by_name
    assert disabled_by_name["disabled-plugin"].availability.enabled is False
    assert "disabled" in disabled_by_name["disabled-plugin"].availability.summary


# ── /api/health runtime tool subsystems & /api/tools route ──────


def test_api_health_absent_optional_tool_stays_online_and_runtime_failure_degrades_then_recovers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "folder"
    root.mkdir()
    (root / "README.md").write_text("# Hi\n", encoding="utf-8")
    server._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]

    # 1. With optional fdu absent, /api/health MUST stay online with zero tool:* subsystems.
    monkeypatch.setenv("PATH", _path_without_binary(os.environ.get("PATH", ""), "fdu"))
    external_tool_registry().forget()
    discover_plugins()

    with TestClient(server.app) as client:
        healthy = client.get("/api/health")
        assert healthy.status_code == 200
        body = healthy.json()
        assert body["level"] == "online"
        assert not any(str(s["id"]).startswith("tool:") for s in body["subsystems"])

    # 2. With fdu enabled, a runtime failure emits tool:fdu degraded (depends_on_remote=False),
    #    and note_tool_success clears it back to online.
    monkeypatch.setenv(
        "PATH",
        f"{_FIXTURE_FDU}{os.pathsep}{os.environ.get('PATH', '')}",
    )
    monkeypatch.setenv("FAKE_FDU_STATUS", "ok")
    external_tool_registry().forget()
    discover_plugins()

    with TestClient(server.app) as client:
        before = client.get("/api/health")
        assert before.status_code == 200
        etag_before = before.headers["etag"]
        assert before.json()["level"] == "online"

        external_tool_registry().note_tool_failure("fdu", "fdu exited 1 on --view=summary")
        degraded = client.get("/api/health", headers={"If-None-Match": etag_before})
        assert degraded.status_code == 200
        assert degraded.headers["etag"] != etag_before
        deg_body = degraded.json()
        assert deg_body["level"] == "degraded"
        tool_row = next(s for s in deg_body["subsystems"] if s["id"] == "tool:fdu")
        assert tool_row["level"] == "degraded"
        assert tool_row["depends_on_remote"] is False
        assert tool_row["consecutive_failures"] == 1
        assert "exited 1" in tool_row["detail"]

        # Verify runtime_health_subsystems() returns the exact keyed dict contract.
        sub_map = external_tool_registry().runtime_health_subsystems()
        assert "tool:fdu" in sub_map
        assert sub_map["tool:fdu"]["depends_on_remote"] is False

        external_tool_registry().note_tool_success("fdu")
        recovered = client.get("/api/health")
        assert recovered.status_code == 200
        rec_body = recovered.json()
        assert rec_body["level"] == "online"
        assert not any(s["id"] == "tool:fdu" for s in rec_body["subsystems"])


def test_api_tools_returns_core_git_first_plus_enabled_and_disabled_plugin_tools(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "folder"
    root.mkdir()
    server._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setenv("HOME", str(tmp_path / "fake-home"))

    try:
        with monkeypatch.context() as patched:
            # Case 1: fdu enabled (0.8.1) alongside fixture git (2.56.1).
            patched.setenv(
                "PATH",
                f"{_FIXTURE_GIT}{os.pathsep}{_FIXTURE_FDU}{os.pathsep}{os.environ.get('PATH', '')}",
            )
            patched.setenv("FAKE_FDU_STATUS", "ok")
            external_tool_registry().forget()
            discover_plugins()

            with TestClient(server.app) as client:
                resp = client.get("/api/tools?fresh=1")
                assert resp.status_code == 200
                data = resp.json()
                assert data["schema"] == "metabrowser.tools/1"
                tools = data["tools"]
                assert tools[0]["id"] == "git"
                assert tools[0]["state"] == "ok"
                assert tools[0]["version"] == "2.56.1"
                fdu_entry = next(t for t in tools if t["id"] == "fdu")
                assert fdu_entry["state"] == "ok"
                assert fdu_entry["enabled"] is True
                assert fdu_entry["version"] == "0.8.1"
                assert fdu_entry["plugins"] == ["code-analysis"]
                assert fdu_entry["capabilities"] == {
                    "graph_supported": True,
                    "graph_ignored_flag_supported": False,
                    "graph_languages": [
                        "python",
                        "javascript",
                        "jsx",
                        "typescript",
                        "tsx",
                        "rust",
                        "lean",
                    ],
                    "capabilities_probed": False,
                }

                # Invalid fresh parameter returns 400.
                bad = client.get("/api/tools?fresh=bogus")
                assert bad.status_code == 400
                assert bad.json()["code"] == "invalid_parameter"

            # Case 2: fdu missing -> code-analysis self-disables, yet /api/tools STILL includes fdu + remedy.
            patched.setenv(
                "PATH",
                _path_without_binary(
                    f"{_FIXTURE_GIT}{os.pathsep}{os.environ.get('PATH', '')}", "fdu"
                ),
            )
            external_tool_registry().forget()
            res_missing = discover_plugins()
            assert "code-analysis" in {d.plugin.name for d in res_missing.disabled}

            with TestClient(server.app) as client:
                resp_missing = client.get("/api/tools?fresh=1")
                assert resp_missing.status_code == 200
                missing_tools = resp_missing.json()["tools"]
                assert missing_tools[0]["id"] == "git"
                fdu_missing = next(t for t in missing_tools if t["id"] == "fdu")
                assert fdu_missing["state"] == "missing"
                assert fdu_missing["enabled"] is False
                assert fdu_missing["plugins"] == ["code-analysis"]
                assert fdu_missing["remedy"] is not None
                assert fdu_missing["remedy"]["command"] == "uv tool install --no-build fdu"
    finally:
        git_process.git_executable.cache_clear()
        git_process.detect_git_version.cache_clear()


def test_external_tools_module_has_clean_startup_imports() -> None:
    """Importing ``metabrowser.external_tools`` must not pull in heavy server/parser stacks."""
    code = (
        "import sys, metabrowser.external_tools\n"
        "forbidden = [m for m in ('starlette', 'pydantic', 'yaml', 'softschema') if m in sys.modules]\n"
        "assert not forbidden, f'unexpected eager imports: {forbidden}'\n"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert completed.returncode == 0, completed.stderr
