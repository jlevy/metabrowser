"""Tests for the redesigned `metab` subcommand CLI (`cli/app.py`, `cli/core/`, `cli/commands/`)."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from metabrowser import __version__
from metabrowser.build_version import display_version_line
from metabrowser.cli.app import run_cli
from metabrowser.cli.core.context import should_colorize
from metabrowser.cli.core.output import sanitize_terminal_text


@dataclass(frozen=True)
class _Result:
    exit_code: int
    stdout: str
    stderr: str

    @property
    def output(self) -> str:
        return self.stdout + self.stderr


def _invoke(args: list[str], *, env: dict[str, str] | None = None) -> _Result:
    saved: dict[str, str | None] = {}
    if env:
        for key, value in env.items():
            saved[key] = os.environ.get(key)
            os.environ[key] = value
    stdout_buf = io.StringIO()
    stderr_buf = io.StringIO()
    exit_code = 0
    try:
        with redirect_stdout(stdout_buf), redirect_stderr(stderr_buf):
            try:
                run_cli(args, prog_name="metab")
            except SystemExit as exc:
                exit_code = exc.code if isinstance(exc.code, int) else 1
    finally:
        for key, old in saved.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old
    return _Result(exit_code=exit_code, stdout=stdout_buf.getvalue(), stderr=stderr_buf.getvalue())


# ── Help, grouping, width, and color policy ──────────────────────


def test_root_help_is_grouped_unboxed_and_compact() -> None:
    result = _invoke(["--help"])
    assert result.exit_code == 0
    out = result.output
    for heading in (
        "Global Options:",
        "Viewing & Serving:",
        "Inspecting Data:",
        "State & Extensions:",
        "Diagnostics & Docs:",
        "Quick Start:",
    ):
        assert heading in out
    for cmd in (
        "open",
        "serve",
        "remote",
        "fetch",
        "show",
        "api",
        "walk",
        "diff",
        "config",
        "cache",
        "recent",
        "plugins",
        "logs",
        "doctor",
        "check",
        "docs",
        "help",
    ):
        assert f"  {cmd}" in out
    # No Rich Unicode box borders and readable <= 88-column width.
    assert "╭" not in out
    assert "╰" not in out
    assert "\x1b[" not in out  # non-TTY stdout stays ANSI-free
    assert len(out.splitlines()) <= 60
    assert all(len(line) <= 88 for line in out.splitlines())


def test_bare_root_and_bare_resource_groups_print_concise_help_exit_0() -> None:
    assert _invoke([]).exit_code == 0
    assert "Viewing & Serving:" in _invoke([]).output

    for group, expected_sub in (
        ("config", "show"),
        ("cache", "clean"),
        ("recent", "forget"),
        ("plugins", "show"),
        ("logs", "path"),
    ):
        result = _invoke([group])
        assert result.exit_code == 0, f"{group} exited {result.exit_code}: {result.output}"
        assert "Commands:" in result.output
        assert expected_sub in result.output


def test_help_subcommand_displays_root_and_nested_help() -> None:
    root_res = _invoke(["help"])
    assert root_res.exit_code == 0
    assert "Viewing & Serving:" in root_res.output

    serve_res = _invoke(["help", "serve"])
    assert serve_res.exit_code == 0
    assert "Usage: metab serve" in serve_res.output
    assert "Global Options:" in serve_res.output

    nested_res = _invoke(["help", "cache", "clean"])
    assert nested_res.exit_code == 0
    assert "Usage: metab cache clean" in nested_res.output
    assert "--apply" in nested_res.output

    bad_res = _invoke(["help", "nonexistent"])
    assert bad_res.exit_code == 2
    assert "No such command" in bad_res.output


def test_version_uses_shared_display_line() -> None:
    result = _invoke(["--version"])
    assert result.exit_code == 0
    assert result.output.strip() == display_version_line("metab", __version__)


def test_color_policy_precedence_and_json_override() -> None:
    assert should_colorize("never", is_tty=True, environ={"FORCE_COLOR": "1"}) is False
    assert should_colorize("always", is_tty=False, environ={"NO_COLOR": "1"}) is True
    assert should_colorize("always", is_tty=True, as_json=True) is False
    assert should_colorize("auto", is_tty=True, environ={"NO_COLOR": "1"}) is False
    assert should_colorize("auto", is_tty=True, environ={"NO_COLOR": ""}) is True
    assert should_colorize("auto", is_tty=False, environ={"FORCE_COLOR": "1"}) is True
    assert should_colorize("auto", is_tty=False, environ={"FORCE_COLOR": "0"}) is False
    assert should_colorize("auto", is_tty=False, environ={}) is False

    colored = _invoke(["--color", "always", "--help"])
    assert colored.exit_code == 0
    assert "\x1b[" in colored.output

    plain = _invoke(["--color", "never", "--help"])
    assert plain.exit_code == 0
    assert "\x1b[" not in plain.output


def test_sanitize_terminal_text_escapes_bidi_and_c1_controls() -> None:
    raw = "safe\tcol\nline\u202ereversed\x9b31m"
    cleaned = sanitize_terminal_text(raw)
    assert "\u202e" not in cleaned
    assert "\x9b" not in cleaned
    assert "safe\tcol\nline" in cleaned


# ── Incorrect usage triggers exact contextual help ───────────────


@pytest.mark.parametrize(
    ("args", "expected_usage", "expected_help_hint"),
    [
        (["serve"], "Usage: metab serve", "Try 'metab serve --help' for help."),
        (["open"], "Usage: metab open", "Try 'metab open --help' for help."),
        (["walk"], "Usage: metab walk", "Try 'metab walk --help' for help."),
        (["check"], "Usage: metab check", "Try 'metab check --help' for help."),
        (["--doctor"], "Usage: metab", "Try 'metab --help' for help."),
        (["bogus"], "Usage: metab", "Try 'metab --help' for help."),
        (
            ["remote", "my-vm", "/data", "--zone", "us-west1-a"],
            "Usage: metab remote",
            "Try 'metab remote --help' for help.",
        ),
        (
            ["walk", ".", "--detail", "summary", "--json"],
            "Usage: metab walk",
            "Try 'metab walk --help' for help.",
        ),
        (
            ["walk", ".", "--stream"],
            "Usage: metab walk",
            "Try 'metab walk --help' for help.",
        ),
        (
            ["api", "/api/routes", "--json", "--format", "yaml"],
            "Usage: metab api",
            "Try 'metab api --help' for help.",
        ),
        (
            ["diff", "HEAD", "--patch", "a.py", "--check"],
            "Usage: metab diff",
            "Try 'metab diff --help' for help.",
        ),
        (
            ["open", ".", "--open-in", "browser", "--app-bundle-id", "com.example.app"],
            "Usage: metab open",
            "Try 'metab open --help' for help.",
        ),
    ],
)
def test_incorrect_usage_exits_2_with_exact_help_pointer(
    args: list[str], expected_usage: str, expected_help_hint: str
) -> None:
    result = _invoke(args)
    assert result.exit_code == 2, f"{args!r} -> exit {result.exit_code}: {result.output}"
    assert expected_usage in result.output
    assert expected_help_hint in result.output


def test_open_refuses_config_dir_override(tmp_path: Path) -> None:
    result = _invoke(["open", str(tmp_path), "--dry-run", "--config-dir", str(tmp_path)])
    assert result.exit_code == 2
    assert "--config-dir" in result.output


# ── Unified config commands (`inventory_max_files`, `open_in`, `present_browser`) ─


def test_config_round_trips_all_three_settings_sparsely(tmp_path: Path) -> None:
    cfg_dir = tmp_path / "cfg"
    env = {"METABROWSER_CONFIG_DIR": str(cfg_dir)}

    show0 = _invoke(["config", "show", "--json"], env=env)
    assert show0.exit_code == 0, show0.output
    data0 = json.loads(show0.output)
    names = [s["name"] for s in data0["settings"]]
    assert names == ["inventory_max_files", "open_in", "present_browser"]
    assert all(s["source"] == "default" for s in data0["settings"])
    # Reading defaults never materializes config.yml.
    assert not cfg_dir.exists()

    # Set open_in and present_browser and inventory_max_files.
    assert _invoke(["config", "set", "open_in", "browser"], env=env).exit_code == 0
    assert _invoke(["config", "set", "present_browser", "false"], env=env).exit_code == 0
    assert _invoke(["config", "set", "inventory_max_files", "50000"], env=env).exit_code == 0

    assert _invoke(["config", "get", "open_in"], env=env).output.strip() == "browser"
    assert _invoke(["config", "get", "present_browser"], env=env).output.strip() == "false"
    assert _invoke(["config", "get", "inventory_max_files"], env=env).output.strip() == "50000"

    get_json = _invoke(["--json", "config", "get", "open_in"], env=env)
    assert get_json.exit_code == 0
    assert json.loads(get_json.output)["value"] == "browser"
    assert json.loads(get_json.output)["source"] == "config"

    # Reset reverts to defaults.
    assert _invoke(["config", "reset", "open_in"], env=env).exit_code == 0
    assert _invoke(["config", "get", "open_in"], env=env).output.strip() == "auto"


# ── Lightweight logs commands (no ASGI server startup) ───────────


def test_logs_list_and_path_work_without_server(tmp_path: Path) -> None:
    state_dir = tmp_path / "state"
    events_dir = state_dir / "events"
    events_dir.mkdir(parents=True)
    seg1 = events_dir / "events-20261223T100000Z-p100-000.jsonl"
    seg2 = events_dir / "events-20261223T110000Z-p200-000.jsonl"
    seg1.write_text('{"event":"start"}\n', encoding="utf-8")
    seg2.write_text('{"event":"start"}\n', encoding="utf-8")
    os.utime(seg1, (1_700_000_000, 1_700_000_000))
    os.utime(seg2, (1_700_001_000, 1_700_001_000))

    env = {"METABROWSER_STATE_DIR": str(state_dir)}

    path_res = _invoke(["logs", "path", "--json"], env=env)
    assert path_res.exit_code == 0
    assert json.loads(path_res.output) == {"directory": str(events_dir), "exists": True}

    list_res = _invoke(["logs", "list", "--limit", "1", "--json"], env=env)
    assert list_res.exit_code == 0
    payload = json.loads(list_res.output)
    assert payload["directory"] == str(events_dir)
    assert payload["state"] == "present"
    assert payload["exists"] is True
    assert [f["name"] for f in payload["files"]] == [seg2.name]


def test_logs_list_and_path_when_directory_absent(tmp_path: Path) -> None:
    state_dir = tmp_path / "empty_state"
    env = {"METABROWSER_STATE_DIR": str(state_dir)}

    path_res = _invoke(["logs", "path"], env=env)
    assert path_res.exit_code == 0
    assert path_res.output.strip() == str(state_dir / "events")

    list_res = _invoke(["logs", "list", "--json"], env=env)
    assert list_res.exit_code == 0
    payload = json.loads(list_res.output)
    assert payload == {
        "directory": str(state_dir / "events"),
        "state": "absent",
        "exists": False,
        "files": [],
    }


def test_version_probe_with_color_flag_and_invalid_color() -> None:
    ok = _invoke(["--color", "never", "--version"])
    assert ok.exit_code == 0
    assert "metab " in ok.output

    bad = _invoke(["--color", "bogus", "--version"])
    assert bad.exit_code == 2
    assert "--color" in bad.stderr


def test_json_mode_errors_stay_plain_stderr(tmp_path: Path) -> None:
    res = _invoke(
        ["config", "get", "nonexistent_key", "--json"],
        env={"METABROWSER_CONFIG_DIR": str(tmp_path)},
    )
    assert res.exit_code == 1
    assert res.stdout == ""
    assert res.stderr.startswith("Error: ")
    assert not res.stderr.lstrip().startswith("{")


def test_show_rejects_url_selection_with_explicit_root(tmp_path: Path) -> None:
    res = _invoke(["show", "https://github.com/owner/repo/pull/1", "-C", str(tmp_path)])
    assert res.exit_code == 2
    assert "-C/--root" in res.stderr


def test_remote_host_path_conflict_and_ipv6_parsing() -> None:
    from metabrowser.cli.commands.remote_cmd import _split_host_path

    class _DummyCtx:
        def fail(self, message: str) -> None:
            raise ValueError(message)

    dummy: Any = _DummyCtx()
    assert _split_host_path(dummy, "devbox:/srv/app", None) == ("devbox", "/srv/app")
    assert _split_host_path(dummy, "devbox", "/srv/app") == ("devbox", "/srv/app")
    assert _split_host_path(dummy, "[::1]:/srv/app", None) == ("::1", "/srv/app")
    assert _split_host_path(dummy, "[::1]", "/srv/app") == ("::1", "/srv/app")
    assert _split_host_path(dummy, "::1", "/srv/app") == ("::1", "/srv/app")

    with pytest.raises(ValueError, match="not both"):
        _split_host_path(dummy, "devbox:/srv/app", "/other")
    with pytest.raises(ValueError, match="not both"):
        _split_host_path(dummy, "[::1]:/srv/app", "/other")
    with pytest.raises(ValueError, match="bracketed"):
        _split_host_path(dummy, "::1", None)

    conflict = _invoke(["remote", "devbox:/srv/app", "/other"])
    assert conflict.exit_code == 2


@pytest.mark.parametrize(
    "argv",
    [
        ["--config-dir", "/tmp/cfg", "open", "."],
        ["--config-dir", "/tmp/cfg", "logs", "open"],
        ["docs", "--cache-dir", "/tmp/cache"],
        ["docs", "--config-dir", "/tmp/cfg"],
        ["help", "--cache-dir", "/tmp/cache"],
        ["help", "--config-dir", "/tmp/cfg"],
    ],
)
def test_disallowed_storage_overrides_exit_2(argv: list[str]) -> None:
    res = _invoke(argv)
    assert res.exit_code == 2


# ── End-to-end subcommand smoke tests ────────────────────────────


def test_inspection_and_management_subcommands_end_to_end(tmp_path: Path) -> None:
    folder = tmp_path / "project"
    folder.mkdir()
    (folder / "README.md").write_text("# Hello\n", encoding="utf-8")
    cfg = tmp_path / "cfg"
    cache = tmp_path / "cache"
    env = {"METABROWSER_CONFIG_DIR": str(cfg), "METABROWSER_CACHE_DIR": str(cache)}

    # open --dry-run --json
    open_res = _invoke(["open", str(folder), "--dry-run", "--json"], env=env)
    assert open_res.exit_code == 0, open_res.output
    assert json.loads(open_res.output)["kind"] == "folder"

    # show README.md -C folder --json
    show_res = _invoke(["show", "README.md", "-C", str(folder), "--json"], env=env)
    assert show_res.exit_code == 0, show_res.output
    assert json.loads(show_res.output)["kind"] == "markdown"

    # api /api/routes -C folder --json (pure JSON, no headers)
    api_res = _invoke(["api", "/api/routes", "-C", str(folder), "--json"], env=env)
    assert api_res.exit_code == 0, api_res.output
    assert isinstance(json.loads(api_res.output), dict)

    # walk folder --json
    walk_res = _invoke(["walk", str(folder), "--json"], env=env)
    assert walk_res.exit_code == 0, walk_res.output
    assert "tree" in json.loads(walk_res.output)

    # check folder
    check_res = _invoke(["check", str(folder)], env=env)
    assert check_res.exit_code == 0, check_res.output
    assert "result: pass" in check_res.output

    # recent add / list / forget / clear
    assert (
        _invoke(
            ["recent", "add", str(folder)], env={**env, "METABROWSER_RECORD_RECENT": "1"}
        ).exit_code
        == 0
    )
    rec_res = _invoke(["recent", "list", "--json"], env=env)
    assert rec_res.exit_code == 0
    assert len(json.loads(rec_res.output)["targets"]) == 1
    assert _invoke(["recent", "forget", str(folder)], env=env).exit_code == 0
    assert _invoke(["recent", "clear"], env=env).exit_code == 0

    # plugins list & show
    pl_res = _invoke(["plugins", "list", "--json"], env=env)
    assert pl_res.exit_code == 0
    assert len(json.loads(pl_res.output)["plugins"]) > 0

    # cache list --json
    cache_res = _invoke(["cache", "list", "--json"], env=env)
    assert cache_res.exit_code == 0
    assert "cache_root" in json.loads(cache_res.output)

    # docs list & show
    docs_res = _invoke(["docs", "--json"], env=env)
    assert docs_res.exit_code == 0
    assert any(t["name"] == "concepts" for t in json.loads(docs_res.output)["topics"])

    doc_show = _invoke(["docs", "concepts"], env=env)
    assert doc_show.exit_code == 0
    assert "# Metabrowser Concepts" in doc_show.output


def test_diff_runtime_failure_exits_1_not_2(tmp_path: Path) -> None:
    res = _invoke(["diff", "nonexistent-rev", "-C", str(tmp_path)])
    assert res.exit_code == 1


# ── Lazy-import startup guard ────────────────────────────────────


@pytest.mark.parametrize(
    "argv",
    [
        ["--version"],
        ["--help"],
        ["recent", "list", "--json"],
        ["config", "show", "--json"],
        ["logs", "list", "--json"],
        ["docs"],
    ],
)
def test_lightweight_commands_do_not_import_server_or_uvicorn(
    tmp_path: Path, argv: list[str]
) -> None:
    script = """
import json, sys
from metabrowser.cli.app import run_cli
argv = json.loads(sys.argv[1])
try:
    run_cli(argv)
except SystemExit as exc:
    assert exc.code == 0, f"unexpected exit {exc.code}"
forbidden = [
    m for m in sys.modules
    if m in ("uvicorn", "starlette", "metabrowser.server")
    or m.startswith(("uvicorn.", "starlette."))
]
assert not forbidden, f"lightweight command {argv!r} eagerly imported {forbidden!r}"
"""
    env = {
        **os.environ,
        "METABROWSER_CONFIG_DIR": str(tmp_path / "cfg"),
        "METABROWSER_CACHE_DIR": str(tmp_path / "cache"),
        "METABROWSER_STATE_DIR": str(tmp_path / "state"),
    }
    proc = subprocess.run(
        [sys.executable, "-c", script, json.dumps(argv)],
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"
