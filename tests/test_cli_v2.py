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
from metabrowser.cli.core.context import (
    color_option_from_argv,
    should_colorize,
    structured_format_in_argv,
)
from metabrowser.cli.core.output import Palette, format_structured, render_table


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
        "font",
        "recent",
        "plugins",
        "backends",
        "logs",
        "skill",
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
        ("font", "pull"),
        ("recent", "forget"),
        ("plugins", "show"),
        ("backends", "ps"),
        ("logs", "path"),
        ("skill", "install"),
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
    assert should_colorize("always", is_tty=True, structured=True) is False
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

    # Last --color option wins.
    assert color_option_from_argv(["--color", "never", "--color", "always", "--help"]) == "always"
    assert color_option_from_argv(["--color=always", "--color=never", "--help"]) == "never"
    assert color_option_from_argv(["show", "README.md", "--ref", "--color"]) == "auto"
    last_always = _invoke(["--color", "never", "--color", "always", "--help"])
    assert last_always.exit_code == 0
    assert "\x1b[" in last_always.output
    last_never = _invoke(["--color", "always", "--color", "never", "--help"])
    assert last_never.exit_code == 0
    assert "\x1b[" not in last_never.output

    # Option values named "--json" or positional args after "--" do not trigger structured mode.
    assert structured_format_in_argv(["show", "README.md", "--ref", "--json"]) is False
    assert (
        structured_format_in_argv(["remote", "devbox", "/srv", "--ssh-options", "--json"]) is False
    )
    assert structured_format_in_argv(["show", "--", "--json"]) is False
    assert structured_format_in_argv(["show", "README.md", "--json"]) is True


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

    ev_res = _invoke(["show", "https://github.com/owner/repo/pull/1", "--event-log"])
    assert ev_res.exit_code == 2
    assert "--event-log" in ev_res.stderr


def test_show_allows_special_filenames_inside_explicit_root(tmp_path: Path) -> None:
    special = tmp_path / "foo::bar.txt"
    special.write_text("hello\n", encoding="utf-8")
    res = _invoke(["show", "foo::bar.txt", "-C", str(tmp_path), "--json"])
    assert res.exit_code == 0, res.output
    assert json.loads(res.output)["kind"] == "text"


def test_remote_host_path_conflict_and_ipv6_parsing() -> None:
    from metabrowser.cli.commands.remote_cmd import _split_host_path
    from metabrowser.cli.ssh_utils import build_ssh_command, build_ssh_tunnel_command

    class _DummyCtx:
        def fail(self, message: str) -> None:
            raise ValueError(message)

    dummy: Any = _DummyCtx()
    assert _split_host_path(dummy, "devbox:/srv/app", None) == ("devbox", "/srv/app")
    assert _split_host_path(dummy, "devbox", "/srv/app") == ("devbox", "/srv/app")
    assert _split_host_path(dummy, "[::1]:/srv/app", None) == ("::1", "/srv/app")
    assert _split_host_path(dummy, "[::1]", "/srv/app") == ("::1", "/srv/app")
    assert _split_host_path(dummy, "user@[::1]:/srv/app", None) == ("user@::1", "/srv/app")
    assert _split_host_path(dummy, "user@[::1]", "/srv/app") == ("user@::1", "/srv/app")
    assert _split_host_path(dummy, "[fe80::1%en0]:/srv/app", None) == ("fe80::1%en0", "/srv/app")
    assert _split_host_path(dummy, "::1", "/srv/app") == ("::1", "/srv/app")

    with pytest.raises(ValueError, match="not both"):
        _split_host_path(dummy, "devbox:/srv/app", "/other")
    with pytest.raises(ValueError, match="not both"):
        _split_host_path(dummy, "[::1]:/srv/app", "/other")
    with pytest.raises(ValueError, match="bracketed"):
        _split_host_path(dummy, "::1", None)

    # Reject option-injection and non-IPv6 bracketed hosts.
    for bad_args in (
        ["remote", "[-oProxyCommand=id]:/srv/app"],
        ["remote", "[-oProxyCommand=id]", "/srv/app"],
        ["remote", "user@[-oProxyCommand=id]:/srv/app"],
        ["remote", "--", "-oProxyCommand=id", "/srv/app"],
        ["remote", "--", "-oProxyCommand=id:/srv/app"],
        ["remote", "bad host", "/srv/app"],
    ):
        res = _invoke(bad_args)
        assert res.exit_code == 2, f"{bad_args!r} -> {res.exit_code}: {res.output}"

    with pytest.raises(ValueError, match="invalid SSH host"):
        build_ssh_command("-oProxyCommand=id", remote_cmd="true")
    with pytest.raises(ValueError, match="invalid SSH host"):
        build_ssh_tunnel_command(
            "-oProxyCommand=id", remote_cmd="true", local_port=8000, remote_port=8000
        )

    # Malformed --ssh-options exits 2 with a clean error naming the option.
    bad_opts = _invoke(["remote", "devbox", "/srv/app", "--ssh-options", "-i 'unterminated"])
    assert bad_opts.exit_code == 2
    assert "--ssh-options" in bad_opts.stderr

    conflict = _invoke(["remote", "devbox:/srv/app", "/other"])
    assert conflict.exit_code == 2


@pytest.mark.parametrize(
    "argv",
    [
        ["config", "--json", "show"],
        ["cache", "--json", "list"],
        ["recent", "--json", "list"],
        ["plugins", "--json", "list"],
        ["logs", "--json", "list"],
        ["logs", "--color", "never", "list"],
    ],
)
def test_global_options_work_between_resource_group_and_subcommand(
    tmp_path: Path, argv: list[str]
) -> None:
    env = {
        "METABROWSER_CONFIG_DIR": str(tmp_path / "cfg"),
        "METABROWSER_CACHE_DIR": str(tmp_path / "cache"),
        "METABROWSER_STATE_DIR": str(tmp_path / "state"),
    }
    res = _invoke(argv, env=env)
    assert res.exit_code == 0, f"{argv!r} -> {res.exit_code}: {res.output}"


@pytest.mark.parametrize(
    "argv",
    [
        ["serve", ".", "--json"],
        ["--json", "serve", "."],
        ["remote", "devbox", "/srv/app", "--json"],
        ["--json", "remote", "devbox", "/srv/app"],
        ["check", ".", "--json"],
        ["--json", "check", "."],
        ["recent", "clear", "--json"],
        ["recent", "--json", "clear"],
        ["recent", "add", ".", "--json"],
        ["recent", "forget", ".", "--json"],
        ["logs", "serve", "--json"],
        ["logs", "--json", "serve"],
        ["help", "--json"],
        ["--json", "help"],
    ],
)
def test_text_only_commands_reject_json(argv: list[str]) -> None:
    res = _invoke(argv)
    assert res.exit_code == 2, f"{argv!r} -> {res.exit_code}: {res.output}"


@pytest.mark.parametrize(
    ("argv", "expected_opt"),
    [
        (["walk", ".", "--format", "bogus"], "--format"),
        (["walk", ".", "--detail", "bogus"], "--detail"),
        (["walk", ".", "--age", "bogus"], "--age"),
        (["walk", ".", "--min-size", "bogus"], "--min-size"),
        (["cache", "list", "--min-size", "bogus"], "--min-size"),
        (["cache", "clean", "--min-size", "bogus"], "--min-size"),
    ],
)
def test_option_validation_errors_name_the_offending_option(
    argv: list[str], expected_opt: str
) -> None:
    res = _invoke(argv)
    assert res.exit_code == 2, f"{argv!r} -> {res.exit_code}: {res.output}"
    assert expected_opt in res.stderr


def test_logs_open_config_dir_error_and_open_event_log_newest_segment(tmp_path: Path) -> None:
    bad = _invoke(["logs", "open", "--config-dir", str(tmp_path)])
    assert bad.exit_code == 2
    assert "metab logs open" in bad.stderr

    state_dir = tmp_path / "state"
    events_dir = state_dir / "events"
    events_dir.mkdir(parents=True)
    seg = events_dir / "events-20261223T120000Z-p300-000.jsonl"
    seg.write_text('{"event":"start"}\n', encoding="utf-8")
    env = {
        "METABROWSER_STATE_DIR": str(state_dir),
        "METABROWSER_CONFIG_DIR": str(tmp_path / "cfg"),
    }
    res = _invoke(["open", "--event-log", "--dry-run", "--json"], env=env)
    assert res.exit_code == 0, res.output
    assert json.loads(res.output)["page"] == f"/view/{seg.name}"


def test_logs_text_output_escapes_control_chars_in_path(tmp_path: Path) -> None:
    state_dir = tmp_path / "bad\u202estate"
    env = {"METABROWSER_STATE_DIR": str(state_dir)}

    path_text = _invoke(["logs", "path"], env=env)
    assert path_text.exit_code == 0
    assert "\u202e" not in path_text.stdout

    list_text = _invoke(["logs", "list"], env=env)
    assert list_text.exit_code == 0
    assert "\u202e" not in list_text.stdout

    path_json = _invoke(["logs", "path", "--json"], env=env)
    assert path_json.exit_code == 0
    assert json.loads(path_json.stdout)["directory"] == str(state_dir / "events")


def test_show_url_and_fetch_json_and_cache_api_allow_edits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "origin"
    repo.mkdir()
    git_env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.com",
    }
    subprocess.run(["git", "init", "-b", "main", str(repo)], check=True, env=git_env)
    (repo / "README.md").write_text("# Origin\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "README.md"], check=True, env=git_env)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "init"], check=True, env=git_env)

    env = {
        "METABROWSER_CONFIG_DIR": str(tmp_path / "cfg"),
        "METABROWSER_CACHE_DIR": str(tmp_path / "cache"),
    }
    url = repo.as_uri()

    # `metab show <git-url>` resolves the default selection cleanly (no AttributeError).
    show_url = _invoke(["show", url, "--json"], env=env)
    assert show_url.exit_code == 0, show_url.output
    assert json.loads(show_url.stdout)["kind"] == "folder"

    # `_default_show_selection` handles commit, blob, tree, and pull selections cleanly.
    from metabrowser.cache.acquire import PublishedSource
    from metabrowser.cache.resolve import ResolvedSelection
    from metabrowser.cache.urls import GitSource, RepositorySelection
    from metabrowser.cli.git_pin_cli import _default_show_selection, _Selected

    def _make_selected(
        selection: RepositorySelection | None,
        resolved: ResolvedSelection | None,
        *,
        commit: str = "a" * 40,
    ) -> _Selected:
        pub = PublishedSource(
            home=tmp_path / "cache",
            slug="github.com/o/r",
            store_key="store1",
            git_dir=tmp_path / "cache" / "store1",
            source=GitSource(
                transport="https",
                form="url",
                normalized="https://github.com/o/r.git",
                selection=selection,
            ),
            source_id="src1",
            store_id="id1",
            object_format="sha1",
            default_remote_ref="refs/heads/main",
            default_revision="a" * 40,
        )
        return _Selected(
            published=pub,
            commit=commit,
            ref="refs/heads/main",
            resolved=resolved,
            pending=False,
        )

    blob_sel = RepositorySelection(kind="file", ref_and_path=(b"main", b"README.md"), plain=True)
    blob_res = ResolvedSelection(
        via="branch",
        name="main",
        ref="refs/heads/main",
        commit="a" * 40,
        path=(b"README.md",),
    )
    assert _default_show_selection(_make_selected(blob_sel, blob_res)).startswith("/view/g1-")
    assert "?" not in _default_show_selection(_make_selected(blob_sel, blob_res))

    commit_sel = RepositorySelection(kind="commit", commit="abc1234")
    commit_res = ResolvedSelection(via="commit", name="abc1234", ref=None, commit="b" * 40)
    assert (
        _default_show_selection(_make_selected(commit_sel, commit_res, commit="b" * 40))
        == f"/commit/{'b' * 40}"
    )

    pr_sel = RepositorySelection(kind="pull-request", pull_request=7, pull_tab="files")
    pr_res = ResolvedSelection(
        via="pull_request", name="7", ref="refs/pull/7/head", commit="c" * 40
    )
    assert (
        _default_show_selection(_make_selected(pr_sel, pr_res, commit="c" * 40)) == "/pull/7/files"
    )

    # `--allow-edits` is refused even on `/api/cache/...` routes for a Git source.
    cache_edits = _invoke(
        ["api", "/api/cache/layout", "-C", url, "--allow-edits", "--json"], env=env
    )
    assert cache_edits.exit_code == 1
    assert "--allow-edits" in cache_edits.stderr

    # `metab fetch <url> --json` serializes tuple[bytes, ...] ResolvedSelection.path cleanly.
    fake_pub = PublishedSource(
        home=tmp_path / "cache",
        slug="github.com/o/r",
        store_key="store1",
        git_dir=tmp_path / "cache" / "store1",
        source=GitSource(
            transport="https",
            form="url",
            normalized="https://github.com/o/r.git",
            selection=blob_sel,
        ),
        source_id="src1",
        store_id="id1",
        object_format="sha1",
        default_remote_ref="refs/heads/main",
        default_revision="a" * 40,
        fetched=False,
    )
    monkeypatch.setattr(
        "metabrowser.cli.acquire_cli.acquire_published_source",
        lambda *_a, **_kw: fake_pub,
    )

    async def _fake_resolve(*_a: Any, **_kw: Any) -> ResolvedSelection:
        return blob_res

    monkeypatch.setattr("metabrowser.cli.selection.resolve_and_check_for_cli", _fake_resolve)
    fetch_res = _invoke(["fetch", "https://github.com/o/r/blob/main/README.md", "--json"], env=env)
    assert fetch_res.exit_code == 0, fetch_res.output
    fetch_data = json.loads(fetch_res.stdout)
    assert fetch_data["selection"]["path"] == "README.md"


def test_docs_json_ignores_stdout_tty(monkeypatch: pytest.MonkeyPatch) -> None:
    seen_terminal: list[bool] = []
    from metabrowser.cli import help_topics

    real_manual_links = help_topics._manual_links

    def _spy(text: str, *, ref: str, terminal: bool) -> str:
        seen_terminal.append(terminal)
        return real_manual_links(text, ref=ref, terminal=terminal)

    monkeypatch.setattr(help_topics, "_manual_links", _spy)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    res = _invoke(["docs", "concepts", "--json"])
    assert res.exit_code == 0, res.output
    assert seen_terminal == [False]
    assert json.loads(res.stdout)["name"] == "concepts"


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
    assert "diff error:" not in res.stderr
    assert res.stderr.count("Error:") == 1


# ── Lazy-import startup guard ────────────────────────────────────


@pytest.mark.parametrize(
    ("argv", "extra_forbidden"),
    [
        (["--version"], ()),
        (["--help"], ()),
        (["recent", "list", "--json"], ()),
        (["config", "show", "--json"], ("softschema", "metabrowser.cache")),
        (["logs", "list", "--json"], ()),
        (["skill", "status", "--json"], ("softschema", "metabrowser.cache")),
        (["docs"], ()),
    ],
)
def test_lightweight_commands_do_not_import_server_or_uvicorn(
    tmp_path: Path, argv: list[str], extra_forbidden: tuple[str, ...]
) -> None:
    _assert_no_heavy_imports(tmp_path, argv, extra_forbidden=extra_forbidden)


def test_open_dry_run_does_not_import_server_or_uvicorn(tmp_path: Path) -> None:
    _assert_no_heavy_imports(tmp_path, ["open", str(tmp_path), "--dry-run", "--json"])


def _assert_no_heavy_imports(
    tmp_path: Path, argv: list[str], *, extra_forbidden: tuple[str, ...] = ()
) -> None:
    script = """
import json, sys
from metabrowser.cli.app import run_cli
argv = json.loads(sys.argv[1])
extra = tuple(json.loads(sys.argv[2]))
try:
    run_cli(argv)
except SystemExit as exc:
    assert exc.code == 0, f"unexpected exit {exc.code}"
prefixes = ("uvicorn", "starlette", "metabrowser.server") + extra
forbidden = [
    m for m in sys.modules
    if any(m == p or m.startswith(p + ".") for p in prefixes)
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
        [sys.executable, "-c", script, json.dumps(argv), json.dumps(list(extra_forbidden))],
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"


# ── Systematic text/json/yaml formats & colorized tables ────────


def test_structured_format_argv_prescan_and_color_suppression() -> None:
    assert structured_format_in_argv(["plugins", "list", "--yaml"]) is True
    assert structured_format_in_argv(["plugins", "list", "--format", "yaml"]) is True
    assert structured_format_in_argv(["plugins", "list", "--format=json"]) is True
    assert structured_format_in_argv(["plugins", "list", "--format", "text"]) is False
    assert (
        structured_format_in_argv(["plugins", "list", "--format", "yaml", "--format", "text"])
        is False
    )
    assert structured_format_in_argv(["show", "README.md", "--ref", "--yaml"]) is False
    assert structured_format_in_argv(["show", "--", "--yaml"]) is False

    assert should_colorize("always", is_tty=True, output_format="yaml") is False
    assert should_colorize("always", is_tty=True, output_format="json") is False
    assert should_colorize("always", is_tty=True, output_format="text") is True

    yaml_colored = _invoke(["--color", "always", "plugins", "list", "--yaml"])
    assert yaml_colored.exit_code == 0
    assert "\x1b[" not in yaml_colored.stdout

    # `--color always` must also preserve ANSI on stderr when top-level CLIError fires.
    err_colored = _invoke(["--color", "always", "config", "get", "nonexistent_setting"])
    assert err_colored.exit_code == 1
    assert "\x1b[" in err_colored.stderr

    err_plain = _invoke(["--color", "never", "config", "get", "nonexistent_setting"])
    assert err_plain.exit_code == 1
    assert "\x1b[" not in err_plain.stderr

    # `format_structured` refuses non-structured format tokens rather than silently emitting JSON.
    with pytest.raises(ValueError, match="unsupported structured format"):
        format_structured({"a": 1}, "text")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "argv",
    [
        ["plugins", "list", "--json", "--yaml"],
        ["--json", "plugins", "list", "--yaml"],
        ["plugins", "--yaml", "list", "--json"],
        ["plugins", "list", "--json", "--format", "yaml"],
        ["plugins", "list", "--json", "--format", "text"],
        ["plugins", "list", "--yaml", "--format", "json"],
        ["plugins", "list", "--yaml", "--format", "text"],
        ["--format", "json", "plugins", "list", "--format", "yaml"],
        ["--format", "json", "--yaml", "plugins", "list", "--format", "yaml"],
        ["plugins", "list", "--format", "bogus"],
        ["walk", ".", "--detail", "summary", "--yaml"],
        ["diff", "HEAD", "--patch", "README.md", "--yaml"],
        ["diff", "HEAD", "--check", "--yaml"],
    ],
)
def test_conflicting_or_invalid_format_flags_exit_2(argv: list[str]) -> None:
    res = _invoke(argv)
    assert res.exit_code == 2, f"{argv!r} -> {res.exit_code}: {res.output}"


def test_render_table_invariants_sanitization_and_validation() -> None:
    import re

    ansi_re = re.compile(r"\x1b\[[0-9;]*m")

    # Empty headers with no rows returns empty string; rows without headers raises ValueError.
    assert render_table([], []) == ""
    with pytest.raises(ValueError, match="without headers"):
        render_table([], [["a"]])

    # Ragged rows, mismatched alignments, and mismatched cell_styles raise ValueError.
    with pytest.raises(ValueError, match="expected 2"):
        render_table(["A", "B"], [["only-one"]])
    with pytest.raises(ValueError, match="alignments length"):
        render_table(["A", "B"], [["1", "2"]], alignments=("left",))
    with pytest.raises(ValueError, match="cell_styles length"):
        render_table(["A", "B"], [["1", "2"]], cell_styles=(None,))

    # Empty trailing cells emit zero trailing whitespace, and control/bidi chars are sanitized.
    table_plain = render_table(
        ["NAME", "COUNT", "NOTE"],
        [
            ["alpha", "3", ""],
            ["bad\x1b[31m\u202ename", "12", "ok"],
            ["", "", ""],
        ],
        alignments=("left", "right", "left"),
        palette=Palette(enabled=False),
    )
    assert "\x1b[" not in table_plain
    assert "\u202e" not in table_plain
    lines = table_plain.split("\n")
    assert all(line == line.rstrip() for line in lines)
    assert lines[4] == ""

    table_colored = render_table(
        ["NAME", "COUNT", "NOTE"],
        [
            ["alpha", "3", ""],
            ["bad\x1b[31m\u202ename", "12", "ok"],
            ["", "", ""],
        ],
        alignments=("left", "right", "left"),
        cell_styles=(lambda s, p: p.command(s), None, None),
        palette=Palette(enabled=True),
    )
    assert "\x1b[" in table_colored
    assert [ansi_re.sub("", line) for line in table_colored.split("\n")] == lines


def test_agreeing_format_flags_succeed() -> None:
    assert _invoke(["plugins", "list", "--json", "--format", "json"]).exit_code == 0
    assert _invoke(["plugins", "list", "--yaml", "--format", "yaml"]).exit_code == 0


@pytest.mark.parametrize(
    "argv",
    [
        ["serve", ".", "--yaml"],
        ["--yaml", "serve", "."],
        ["serve", ".", "--format", "json"],
        ["--format", "yaml", "serve", "."],
        ["--format", "text", "serve", "."],
        ["remote", "devbox", "/srv/app", "--yaml"],
        ["--format", "yaml", "remote", "devbox", "/srv/app"],
        ["check", ".", "--yaml"],
        ["--format", "json", "check", "."],
        ["recent", "add", ".", "--yaml"],
        ["recent", "forget", ".", "--format", "yaml"],
        ["recent", "clear", "--yaml"],
        ["recent", "--yaml", "clear"],
        ["logs", "serve", "--yaml"],
        ["logs", "--format", "yaml", "serve"],
        ["help", "--yaml"],
        ["--format", "json", "help"],
    ],
)
def test_text_only_commands_reject_yaml_and_format(argv: list[str]) -> None:
    res = _invoke(argv)
    assert res.exit_code == 2, f"{argv!r} -> {res.exit_code}: {res.output}"


def test_json_and_yaml_emit_identical_data_across_structured_commands(tmp_path: Path) -> None:
    import yaml

    folder = tmp_path / "repo"
    folder.mkdir()
    (folder / "README.md").write_text("# Hello\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(folder)], check=True)
    subprocess.run(["git", "-C", str(folder), "config", "user.name", "Test"], check=True)
    subprocess.run(["git", "-C", str(folder), "config", "user.email", "t@example.com"], check=True)
    subprocess.run(["git", "-C", str(folder), "add", "README.md"], check=True)
    subprocess.run(["git", "-C", str(folder), "commit", "-q", "-m", "init"], check=True)

    env = {
        "METABROWSER_CONFIG_DIR": str(tmp_path / "cfg"),
        "METABROWSER_CACHE_DIR": str(tmp_path / "cache"),
        "METABROWSER_STATE_DIR": str(tmp_path / "state"),
        "METABROWSER_OPEN_IN": "browser",
    }

    commands: list[list[str]] = [
        ["plugins", "list"],
        ["plugins", "show", "markdown"],
        ["config", "show"],
        ["config", "get", "open_in"],
        ["cache", "list"],
        ["recent", "list"],
        ["logs", "list"],
        ["logs", "path"],
        ["docs"],
        ["docs", "concepts"],
        ["open", str(folder), "--dry-run"],
        ["walk", str(folder)],
        ["show", "README.md", "-C", str(folder)],
        ["api", "/api/routes", "-C", str(folder)],
        ["diff", "HEAD", "-C", str(folder)],
    ]
    for cmd in commands:
        json_res = _invoke([*cmd, "--json"], env=env)
        fmt_json_res = _invoke([*cmd, "--format", "json"], env=env)
        yaml_res = _invoke([*cmd, "--yaml"], env=env)
        fmt_yaml_res = _invoke([*cmd, "--format", "yaml"], env=env)

        assert json_res.exit_code == 0, f"{cmd} --json failed: {json_res.output}"
        assert fmt_json_res.exit_code == 0, f"{cmd} --format json failed: {fmt_json_res.output}"
        assert yaml_res.exit_code == 0, f"{cmd} --yaml failed: {yaml_res.output}"
        assert fmt_yaml_res.exit_code == 0, f"{cmd} --format yaml failed: {fmt_yaml_res.output}"

        assert json_res.stdout == fmt_json_res.stdout, f"{cmd}: --json vs --format json differed"
        assert yaml_res.stdout == fmt_yaml_res.stdout, f"{cmd}: --yaml vs --format yaml differed"
        assert json.loads(json_res.stdout) == yaml.safe_load(yaml_res.stdout), (
            f"{cmd}: JSON and YAML data differed"
        )


def test_plugins_list_table_width_no_trailing_spaces_color_and_verbose() -> None:
    import re

    ansi_re = re.compile(r"\x1b\[[0-9;]*m")

    plain = _invoke(["plugins", "list", "--color", "never"])
    assert plain.exit_code == 0
    assert "\x1b[" not in plain.stdout
    plain_lines = plain.stdout.splitlines()
    assert len(plain_lines) > 5
    assert all(len(line) <= 88 for line in plain_lines), (
        f"line exceeded 88 cols: {max(len(line) for line in plain_lines)}"
    )
    assert all(line == line.rstrip() for line in plain_lines)

    colored = _invoke(["plugins", "list", "--color", "always"])
    assert colored.exit_code == 0
    assert "\x1b[" in colored.stdout
    stripped_lines = [ansi_re.sub("", line) for line in colored.stdout.splitlines()]
    assert stripped_lines == plain_lines

    verbose = _invoke(["plugins", "list", "-v", "--color", "never"])
    assert verbose.exit_code == 0
    assert "Data hooks:" in verbose.stdout
    assert "github:" in verbose.stdout
    assert "pull-refresh" in verbose.stdout
    # Hyphenated route names must not be split across lines mid-token.
    assert "pull-rendered-diff" in verbose.stdout
    assert "labels-refresh" in verbose.stdout
    assert all(len(line) <= 88 for line in verbose.stdout.splitlines())


def test_yaml_error_refusal_stream_and_mutation_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import re

    import yaml

    from metabrowser.cli import doctor

    ansi_re = re.compile(r"\x1b\[[0-9;]*m")
    folder = tmp_path / "repo"
    folder.mkdir()
    (folder / "README.md").write_text("# Hello\n", encoding="utf-8")
    env = {
        "METABROWSER_CONFIG_DIR": str(tmp_path / "cfg"),
        "METABROWSER_CACHE_DIR": str(tmp_path / "cache"),
        "METABROWSER_STATE_DIR": str(tmp_path / "state"),
        "METABROWSER_OPEN_IN": "browser",
    }

    # Unknown plugin in --yaml emits structured YAML error on stderr and exits 1.
    missing_json = _invoke(["plugins", "show", "no-such-plugin", "--json"], env=env)
    missing_yaml = _invoke(["plugins", "show", "no-such-plugin", "--yaml"], env=env)
    assert missing_json.exit_code == 1 and missing_yaml.exit_code == 1
    assert missing_yaml.stdout == ""
    assert json.loads(missing_json.stderr) == yaml.safe_load(missing_yaml.stderr)

    # Open refusal in --yaml emits structured refusal payload on stdout and exits 3.
    refuse_json = _invoke(
        ["open", str(tmp_path / "does-not-exist"), "--dry-run", "--json"], env=env
    )
    refuse_yaml = _invoke(
        ["open", str(tmp_path / "does-not-exist"), "--dry-run", "--yaml"], env=env
    )
    assert refuse_json.exit_code == 3 and refuse_yaml.exit_code == 3
    assert json.loads(refuse_json.stdout) == yaml.safe_load(refuse_yaml.stdout)

    # Config set & reset round-trip identically in JSON and YAML.
    set_yaml = _invoke(["config", "set", "open_in", "browser", "--yaml"], env=env)
    assert set_yaml.exit_code == 0
    assert yaml.safe_load(set_yaml.stdout)["settings"][0]["value"] == "browser"
    reset_yaml = _invoke(["config", "reset", "open_in", "--yaml"], env=env)
    assert reset_yaml.exit_code == 0
    assert yaml.safe_load(reset_yaml.stdout)["settings"][0]["source"] == "default"

    # Cache clean preview matches between JSON and YAML.
    clean_json = _invoke(["cache", "clean", "--all", "--json"], env=env)
    clean_yaml = _invoke(["cache", "clean", "--all", "--yaml"], env=env)
    assert clean_json.exit_code == 0 and clean_yaml.exit_code == 0
    assert json.loads(clean_json.stdout) == yaml.safe_load(clean_yaml.stdout)

    # Walk streaming YAML emits one YAML document per JSONL record.
    stream_json = _invoke(["walk", str(folder), "--stream", "--json"], env=env)
    stream_yaml = _invoke(["walk", str(folder), "--stream", "--yaml"], env=env)
    assert stream_json.exit_code == 0 and stream_yaml.exit_code == 0
    jsonl_records = [json.loads(line) for line in stream_json.stdout.splitlines() if line.strip()]
    yaml_records = list(yaml.safe_load_all(stream_yaml.stdout))
    assert jsonl_records == yaml_records

    # Doctor with a broken plugin emits matching structured YAML/JSON and exits 1.
    status_gh = Path(__file__).parent / "fixtures" / "github-status"
    doctor_env = {**env, "PATH": f"{status_gh}{os.pathsep}{os.environ.get('PATH', '')}"}
    broken_dir = tmp_path / "broken_plugins"
    broken_plugin = broken_dir / "bad"
    broken_plugin.mkdir(parents=True)
    (broken_plugin / "manifest.toml").write_text('[plugin]\nname = "bad"\nsdk_version = "0.10"\n')
    # The free space is measured afresh by each run and moves as other tests write.
    monkeypatch.setattr(doctor, "volume_free_bytes", lambda _directory: 90_600_000_000)
    doc_json = _invoke(["doctor", "--plugins-dir", str(broken_dir), "--json"], env=doctor_env)
    doc_yaml = _invoke(["doctor", "--plugins-dir", str(broken_dir), "--yaml"], env=doctor_env)
    assert doc_json.exit_code == 1 and doc_yaml.exit_code == 1
    assert json.loads(doc_json.stdout)["ok"] is False
    assert json.loads(doc_json.stdout) == yaml.safe_load(doc_yaml.stdout)

    # ANSI-strip parity across all newly colorized text commands.
    for cmd in (
        ["plugins", "show", "markdown"],
        ["config", "show"],
        ["cache", "list"],
        ["recent", "list"],
        ["logs", "list"],
        ["docs"],
    ):
        plain = _invoke([*cmd, "--color", "never"], env=env)
        colored = _invoke([*cmd, "--color", "always"], env=env)
        assert plain.exit_code == 0 and colored.exit_code == 0
        assert "\x1b[" not in plain.stdout
        assert "\x1b[" in colored.stdout
        assert ansi_re.sub("", colored.stdout) == plain.stdout


@pytest.mark.parametrize(
    "argv",
    [
        ["--version"],
        ["--help"],
        ["logs", "list", "--json"],
        ["docs", "--json"],
        ["plugins", "list"],
        ["plugins", "list", "--json"],
        ["walk", "{folder}", "--max-files", "100"],
        ["walk", "{folder}", "--max-files", "100", "--json"],
    ],
)
def test_non_yaml_invocations_do_not_eagerly_import_pyyaml(tmp_path: Path, argv: list[str]) -> None:
    folder = tmp_path / "tree"
    folder.mkdir()
    (folder / "README.md").write_text("# hi\n", encoding="utf-8")
    resolved_argv = [token.format(folder=str(folder)) for token in argv]
    script = """
import json, sys
from metabrowser.cli.app import run_cli
argv = json.loads(sys.argv[1])
try:
    run_cli(argv)
except SystemExit as exc:
    assert exc.code == 0, f"unexpected exit {exc.code}"
imported_yaml = [m for m in sys.modules if m == "yaml" or m.startswith("yaml.")]
assert not imported_yaml, f"non-YAML command {argv!r} eagerly imported {imported_yaml!r}"
"""
    env = {
        **os.environ,
        "METABROWSER_CONFIG_DIR": str(tmp_path / "cfg"),
        "METABROWSER_CACHE_DIR": str(tmp_path / "cache"),
        "METABROWSER_STATE_DIR": str(tmp_path / "state"),
    }
    proc = subprocess.run(
        [sys.executable, "-c", script, json.dumps(resolved_argv)],
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"
