"""Tests for the flat single-command Metabrowser CLI.

``metab ROOT`` serves by default; ``--walk``, ``--remote``, ``--plugins``,
``--plugin``, and ``--doctor`` select the other modes. Exactly one mode
applies per invocation, and explicitly-passed options that do not apply
to the selected mode are usage errors (exit 2).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from textwrap import dedent
from typing import Protocol
from unittest.mock import MagicMock, patch

import pytest
import uvicorn
from click import unstyle
from typer.testing import CliRunner

import metabrowser.git.process as git_process
from metabrowser import __version__
from metabrowser.build_version import display_version_line
from metabrowser.cache import urls as cache_urls
from metabrowser.cli.http_readiness import wait_for_http_ok_then
from metabrowser.cli.main import (
    _EXPLICIT_URL,
    _app,
    _is_plain_local_root,
    _root_in_full,
    main,
)
from metabrowser.cli.serve import (
    _STOPPING_NOTICE,
    _QuietForceExitServer,
    _run_until_interrupted,
    _shutdown_noise_filter,
    _stop_now,
    stop_on_interrupt,
)
from metabrowser.dotenv import load_dotenv_chain
from metabrowser.errors import CLIError
from metabrowser.server_utils import MAX_TCP_PORT
from tests.child_io import read_line
from tests.held_port import listener_on

runner = CliRunner()

# Rich may interleave panel borders between words when wrapping narrow output.
RICH_PANEL_GLYPH_RE = re.compile(r"[│╭╮╰╯─]")
# The line serve mode prints once it has chosen its port (src/metabrowser/cli/serve.py).
_SERVING_LINE = re.compile(r"^Serving .* at http://127\.0\.0\.1:(?P<port>\d+)/")


class _ResultWithOutput(Protocol):
    """Structural result type shared by Click and Typer test runners."""

    @property
    def output(self) -> str:
        """Return captured terminal output."""
        ...


def _plain_output(result: _ResultWithOutput) -> str:
    """Strip terminal styling and panel borders for substring assertions.

    Rich-rendered Typer help on narrow terminals (e.g. GitHub Actions) inserts
    style codes and panel borders inside logical phrases. Removing both makes
    substring assertions independent of color and terminal width.
    """
    return RICH_PANEL_GLYPH_RE.sub(" ", unstyle(result.output))


# ── Top-level surface ──────────────────────────────────────────


def test_cli_help_shows_modes_and_examples() -> None:
    result = runner.invoke(_app, ["--help"])
    output = _plain_output(result)
    compact_output = " ".join(output.split())
    assert result.exit_code == 0
    assert "[ROOT]" in compact_output
    assert "--walk" in output
    assert "--remote" in output
    assert "--plugins" in output
    assert "--plugin" in output
    assert "--doctor" in output
    assert "--no-serve" in output
    assert "--version" in output
    assert "metab ." in compact_output
    assert "file://" in compact_output
    assert "metab --remote example-host --path /srv/shared-files" in compact_output
    assert "--untrusted" in output
    assert "--no-active-content" in output
    assert "--allow-edits" in output


def test_cli_version_uses_the_shared_display_line() -> None:
    """The CLI uses the build identity shared with browser surfaces."""

    result = runner.invoke(_app, ["--version"])

    assert result.exit_code == 0
    reported = result.output.strip()
    assert reported == display_version_line("metab", __version__)


def test_cli_empty_command_shows_help_instead_of_serving_default_root() -> None:
    result = runner.invoke(_app, [])
    assert result.exit_code == 0
    assert "Usage" in result.output
    assert "--walk" in _plain_output(result)


def test_cli_old_subcommand_spelling_is_rejected() -> None:
    """``metab serve .`` is not a subcommand anymore; the extra positional
    is a usage error rather than silently serving a directory named `serve`.
    """
    result = runner.invoke(_app, ["serve", "."])
    assert result.exit_code == 2
    assert "unexpected extra argument" in _plain_output(result).lower()


# ── Mode selection and option applicability ────────────────────


def test_cli_mode_flags_are_mutually_exclusive() -> None:
    result = runner.invoke(_app, [".", "--walk", "--plugins"])
    output = _plain_output(result)
    assert result.exit_code == 2
    assert "mutually exclusive" in output
    assert "--walk" in output
    assert "--plugins" in output


@pytest.mark.parametrize(
    ("args", "rejected", "mode"),
    [
        ([".", "--walk", "--untrusted"], "--untrusted", "--walk"),
        ([".", "--walk", "--port", "9000"], "--port", "--walk"),
        ([".", "--walk", "--no-open"], "--no-open", "--walk"),
        ([".", "--format", "json"], "--format", "serve mode"),
        ([".", "--detail", "summary"], "--detail", "serve mode"),
        ([".", "--json"], "--json", "serve mode"),
        (["--plugins", "--port", "9000"], "--port", "--plugins"),
        (["--doctor", "--log-level", "debug"], "--log-level", "--doctor"),
        (["--remote", "vm", "--path", "/runs", "--port", "9000"], "--port", "--remote"),
        (["--remote", "vm", "--path", "/runs", "--json"], "--json", "--remote"),
    ],
)
def test_cli_rejects_options_outside_selected_mode(
    args: list[str], rejected: str, mode: str
) -> None:
    result = runner.invoke(_app, args)
    output = " ".join(_plain_output(result).split())
    assert result.exit_code == 2
    assert f"{rejected} not valid with {mode}" in output


def test_cli_defaulted_options_never_trigger_mode_rejection(tmp_path: Path) -> None:
    """Only explicitly-passed options are applicability-checked: a plain
    walk must not trip over serve-option defaults."""
    result = runner.invoke(_app, [str(tmp_path), "--walk", "--max-depth", "0"])
    assert result.exit_code == 0, result.output


def test_cli_serve_requires_root() -> None:
    result = runner.invoke(_app, ["--no-open"])
    output = _plain_output(result)
    assert result.exit_code == 2
    assert "ROOT is required" in output


def test_cli_walk_requires_root() -> None:
    result = runner.invoke(_app, ["--walk"])
    output = _plain_output(result)
    assert result.exit_code == 2
    assert "ROOT is required" in output


@pytest.mark.parametrize(
    "args",
    [
        [".", "--plugins"],
        [".", "--plugin", "markdown"],
        [".", "--doctor"],
        [".", "--remote", "vm", "--path", "/runs"],
    ],
)
def test_cli_root_rejected_outside_serve_and_walk(args: list[str]) -> None:
    result = runner.invoke(_app, args)
    output = _plain_output(result)
    assert result.exit_code == 2
    assert "ROOT is not used" in output


def test_cli_remote_requires_explicit_path() -> None:
    result = runner.invoke(_app, ["--remote", "my-vm"])
    output = _plain_output(result)
    assert result.exit_code == 2
    assert "--path" in output


# ── Value validation during parsing ────────────────────────────


@pytest.mark.parametrize(
    "args",
    [
        [".", "--walk", "--format", "xml"],
        [".", "--walk", "--detail", "verbose"],
        [".", "--walk", "--log-level", "trace"],
        [".", "--walk", "--max-depth", "-1"],
        [".", "--walk", "--max-files", "0"],
        [".", "--port", "0", "--no-open"],
        [".", "--port", str(MAX_TCP_PORT + 1), "--no-open"],
        [".", "--log-level", "trace", "--no-open"],
    ],
)
def test_cli_rejects_invalid_option_values_during_parsing(args: list[str]) -> None:
    result = runner.invoke(_app, args)

    assert result.exit_code == 2
    assert "Invalid value" in _plain_output(result)


# ── Console entry point ────────────────────────────────────────


def test_console_entry_point_handles_interrupt_while_loading_cli(tmp_path: Path) -> None:
    marker = tmp_path / "cli-import-started"
    (tmp_path / "sitecustomize.py").write_text(
        dedent(
            """
            import builtins
            import os
            import time
            from pathlib import Path

            real_import = builtins.__import__

            def delayed_import(name, globals=None, locals=None, fromlist=(), level=0):
                if name == "metabrowser.cli.main":
                    Path(os.environ["METABROWSER_TEST_IMPORT_MARKER"]).touch()
                    while True:
                        time.sleep(1)
                return real_import(name, globals, locals, fromlist, level)

            builtins.__import__ = delayed_import
            """
        ).lstrip()
    )
    env = os.environ.copy()
    env["METABROWSER_TEST_IMPORT_MARKER"] = str(marker)
    env["PYTHONPATH"] = os.pathsep.join(
        part for part in (str(tmp_path), env.get("PYTHONPATH")) if part
    )
    console_script = Path(sys.executable).with_name("metab")
    process = subprocess.Popen(
        [str(console_script), "--help"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    try:
        for _ in range(500):
            if marker.exists() or process.poll() is not None:
                break
            time.sleep(0.01)
        assert marker.exists()

        process.send_signal(signal.SIGINT)
        stdout, stderr = process.communicate(timeout=5)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)

    assert process.returncode == 130
    assert stdout == ""
    assert stderr == ""


@pytest.mark.skipif(os.name == "nt", reason="POSIX signal behavior")
@pytest.mark.python_provider("stalls the Python walker's os.scandir in the server it starts")
def test_console_entry_point_interrupts_background_filesystem_work(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    (root / ".git").mkdir()
    marker = tmp_path / "inventory-walk-started"
    # The indexing walk's first directory read never returns, standing in for
    # a slow or stalled filesystem under the served root.
    (tmp_path / "sitecustomize.py").write_text(
        dedent(
            """
            import os
            import time
            from pathlib import Path

            real_scandir = os.scandir

            def stalled_scandir(path=".", *args, **kwargs):
                target = Path(os.environ["METABROWSER_TEST_SLOW_WALK_ROOT"])
                if Path(os.fsdecode(path)).resolve() == target.resolve():
                    while True:
                        Path(os.environ["METABROWSER_TEST_WALK_MARKER"]).touch()
                        time.sleep(0.01)
                return real_scandir(path, *args, **kwargs)

            os.scandir = stalled_scandir
            """
        ).lstrip()
    )
    env = os.environ.copy()
    env["METABROWSER_TEST_SLOW_WALK_ROOT"] = str(root)
    env["METABROWSER_TEST_WALK_MARKER"] = str(marker)
    env["PYTHONPATH"] = os.pathsep.join(
        part for part in (str(tmp_path), env.get("PYTHONPATH")) if part
    )
    with socket.socket() as port_probe:
        port_probe.bind(("127.0.0.1", 0))
        port = port_probe.getsockname()[1]

    console_script = Path(sys.executable).with_name("metab")
    process = subprocess.Popen(
        [str(console_script), str(root), "--no-open", "--port", str(port)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    try:
        for _ in range(1_000):
            if marker.exists() or process.poll() is not None:
                break
            time.sleep(0.01)
        assert marker.exists()

        process.send_signal(signal.SIGINT)
        stdout, stderr = process.communicate(timeout=5)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)

    assert process.returncode == 130
    assert "Traceback" not in stderr
    assert "Exception ignored" not in stderr
    assert "Serving" in stdout


def test_console_entry_point_reports_expected_errors_without_tracebacks(tmp_path: Path) -> None:
    missing = tmp_path / "missing"

    result = subprocess.run(
        [sys.executable, "-m", "metabrowser.cli.main", str(missing), "--no-open"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )

    assert result.returncode == 1
    assert f"Error: {missing} is not a directory" in result.stderr
    assert "Traceback" not in result.stderr


def test_console_entry_point_treats_closed_output_pipe_as_success(tmp_path: Path) -> None:
    root = tmp_path / "artifacts"
    root.mkdir()
    # Exceed a typical pipe buffer so the producer is still writing after the
    # consumer reads one record and closes its end of the pipe.
    for index in range(1_000):
        (root / f"artifact-{index:04d}.txt").write_text("payload")

    with subprocess.Popen(
        [
            sys.executable,
            "-m",
            "metabrowser.cli.main",
            str(root),
            "--walk",
            "--format",
            "json",
            "--stream",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as process:
        assert process.stdout is not None
        assert process.stderr is not None
        assert read_line(process).startswith("{")
        process.stdout.close()
        stderr = process.stderr.read()
        returncode = process.wait(timeout=30)

    assert returncode == 0, stderr
    assert "BrokenPipeError" not in stderr


def test_console_entry_point_does_not_hide_unrelated_broken_pipe(monkeypatch) -> None:
    def _raise_unrelated_broken_pipe(**_kwargs: object) -> None:
        raise BrokenPipeError("internal pipe failed")

    monkeypatch.setattr("metabrowser.cli.main._app", _raise_unrelated_broken_pipe)

    with pytest.raises(BrokenPipeError, match="internal pipe failed"):
        main()


def test_server_module_execution_delegates_to_canonical_cli() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "metabrowser.server", "--help"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    # Typer colors its help under GITHUB_ACTIONS or FORCE_COLOR, and styles an option's
    # first `-` apart from the rest, so the option names are read with the styling removed.
    shown = re.sub(r"\x1b\[[0-9;]*m", "", result.stdout)
    assert "--plugins" in shown
    assert "--remote" in shown
    assert "--walk" in shown
    assert "--present" in shown


# ── Serve mode ─────────────────────────────────────────────────


def _wait_until_serving(process: subprocess.Popen[str], port: int, timeout_s: float = 20.0) -> None:
    """Block until the served index answers, so a signal reaches a live server.

    Reading the child's stdout would work equally well but would then have
    to be drained for the rest of the test; the port is the same evidence
    and leaves the pipes alone.
    """
    ready = False

    def _mark_ready() -> None:
        nonlocal ready
        ready = True

    wait_for_http_ok_then(
        "127.0.0.1",
        port,
        f"http://127.0.0.1:{port}/view/",
        on_ready=_mark_ready,
        on_error=lambda message: None,
        is_cancelled=lambda: process.poll() is not None,
        timeout_s=timeout_s,
    )
    assert ready, f"server never served /view/ on port {port} (exit={process.poll()})"


def test_shutdown_noise_filter_drops_expected_cancellation_only() -> None:
    cancelled = logging.LogRecord(
        "uvicorn.error",
        logging.ERROR,
        "",
        0,
        "Exception in ASGI application",
        (),
        (asyncio.CancelledError, asyncio.CancelledError(), None),
    )
    timeout = logging.LogRecord(
        "uvicorn.error",
        logging.ERROR,
        "",
        0,
        "Cancel 1 running task(s), timeout graceful shutdown exceeded",
        (),
        None,
    )
    unexpected = logging.LogRecord(
        "uvicorn.error",
        logging.ERROR,
        "",
        0,
        "Exception in ASGI application",
        (),
        (RuntimeError, RuntimeError("unexpected"), None),
    )

    assert not _shutdown_noise_filter(cancelled)
    assert not _shutdown_noise_filter(timeout)
    assert _shutdown_noise_filter(unexpected)


@pytest.fixture
def fresh_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    """A stop is for good and process-wide, so a test that stops gets its own."""

    monkeypatch.setattr(git_process, "_GROUP_STOP", git_process._GroupStop())


@pytest.mark.usefixtures("fresh_stop")
def test_interrupt_exits_before_any_later_logger_mutation_could_matter() -> None:
    """The interrupt exits from the handler, ahead of the ``finally`` in
    ``run_serve`` that restores the uvicorn logger.

    There is no second press to wait for: one Ctrl-C ends it.
    """

    async def dummy_app(scope: object, receive: object, send: object) -> None: ...

    # Construct first: ``uvicorn.Config`` reconfigures logging levels.
    server = _QuietForceExitServer(uvicorn.Config(app=dummy_app))
    uvicorn_logger = logging.getLogger("uvicorn.error")
    original_level = uvicorn_logger.level
    try:
        with patch("metabrowser.cli.common.os._exit") as hard_exit:
            server.handle_exit(signal.SIGINT, None)

        assert server.interrupted
        assert uvicorn_logger.level == original_level
        hard_exit.assert_called_once_with(130)
    finally:
        uvicorn_logger.setLevel(original_level)


@pytest.mark.usefixtures("fresh_stop")
def test_one_interrupt_announces_and_stops() -> None:
    """One Ctrl-C announces the stop and ends the process, with no second press.

    A bare ``^C`` with no output reads as a hang; and this is a local,
    single-user browser, so there is no in-flight work whose completion is
    worth waiting on before exiting.
    """

    async def dummy_app(scope: object, receive: object, send: object) -> None: ...

    server = _QuietForceExitServer(uvicorn.Config(app=dummy_app))
    uvicorn_logger = logging.getLogger("uvicorn.error")
    original_level = uvicorn_logger.level
    try:
        with (
            patch("metabrowser.cli.common.os.write") as raw_write,
            patch("metabrowser.cli.common.os._exit") as hard_exit,
        ):
            server.handle_exit(signal.SIGINT, None)

        raw_write.assert_called_once_with(2, _STOPPING_NOTICE)
        hard_exit.assert_called_once_with(130)
        assert b"Stopping" in _STOPPING_NOTICE
    finally:
        uvicorn_logger.setLevel(original_level)


@pytest.mark.skipif(not hasattr(signal, "SIGHUP"), reason="the platform has no SIGHUP")
@pytest.mark.usefixtures("fresh_stop")
def test_a_hangup_while_serving_a_mirror_stops_like_ctrl_c_with_its_own_status() -> None:
    """A mirror's refresh Git is outside the terminal's group, so only the server
    hears a hangup; at its default action the server would die and leave Git
    fetching. ``stop_on_interrupt`` routes it through ``_stop_now``, which kills
    the live Git groups and exits 129, the status a shell reports for a hangup."""
    previous_int = signal.getsignal(signal.SIGINT)
    previous_hup = signal.getsignal(signal.SIGHUP)
    try:
        signal.signal(signal.SIGHUP, signal.SIG_DFL)
        stop_on_interrupt()
        assert signal.getsignal(signal.SIGINT) is _stop_now
        assert signal.getsignal(signal.SIGHUP) is _stop_now
        with (
            patch("metabrowser.cli.common.os.write"),
            patch("metabrowser.cli.serve.stop_process_groups") as kill_groups,
            patch("metabrowser.cli.common.os._exit") as hard_exit,
        ):
            _stop_now(signal.SIGHUP, None)
        kill_groups.assert_called_once_with()
        hard_exit.assert_called_once_with(129)
    finally:
        signal.signal(signal.SIGINT, previous_int)
        signal.signal(signal.SIGHUP, previous_hup)


@pytest.mark.skipif(not hasattr(signal, "SIGHUP"), reason="the platform has no SIGHUP")
def test_a_hangup_ignored_on_entry_stays_ignored_while_serving() -> None:
    """``nohup metab <url>`` keeps serving after the terminal closes."""
    previous_int = signal.getsignal(signal.SIGINT)
    previous_hup = signal.getsignal(signal.SIGHUP)
    try:
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
        stop_on_interrupt()
        assert signal.getsignal(signal.SIGHUP) == signal.SIG_IGN
    finally:
        signal.signal(signal.SIGINT, previous_int)
        signal.signal(signal.SIGHUP, previous_hup)


def test_serving_installs_a_stopping_handler_for_uvicorn_to_restore() -> None:
    """Uvicorn saves the handler in place when ``run()`` starts, restores it on
    the way out, and re-raises the signal it captured.

    What it saves has to be a handler that stops the process, not ``SIG_IGN``.
    ``SIG_IGN`` made the re-raise a no-op, but it also discarded — rather than
    deferred — any interrupt arriving before uvicorn's own handler was in
    place, which is the whole of app startup.
    """
    previous = signal.getsignal(signal.SIGINT)
    try:
        server = MagicMock()
        server.interrupted = False
        listener = listener_on(8411)
        server.run.side_effect = lambda sockets: observed.append(
            (sockets, signal.getsignal(signal.SIGINT))
        )
        observed: list[object] = []

        assert _run_until_interrupted(server, listener) is False
        # Uvicorn serves on the socket that holds the port, and binds none of its own.
        assert observed == [([listener], _stop_now)]
        assert signal.getsignal(signal.SIGINT) is previous
    finally:
        signal.signal(signal.SIGINT, previous)


def test_interrupted_serving_leaves_the_stopping_handler_through_exit() -> None:
    """A repeat Ctrl-C in the moments before exit must still land on a handler
    that stops, not on Python's default one — where it used to raise inside
    ``threading._shutdown`` or kill the process for exit ``-2``."""
    previous = signal.getsignal(signal.SIGINT)
    try:
        server = MagicMock()
        server.interrupted = True

        assert _run_until_interrupted(server, listener_on(8411)) is True
        assert signal.getsignal(signal.SIGINT) is _stop_now
    finally:
        signal.signal(signal.SIGINT, previous)


def test_serve_mode_installs_the_stopping_handler_before_it_starts_threads() -> None:
    """The handler goes up at the top of the mode, not around ``run()``.

    Serving brings up an fsevents watcher and worker threads. Until the handler
    is installed an interrupt takes the default path — ``KeyboardInterrupt`` to
    the console entry point, which returns 130 and then blocks in interpreter
    shutdown joining those threads. Installed only around ``run()``, that left a
    window during startup where a press was swallowed and the server came up
    and served on regardless.
    """
    source = (
        Path(__file__).resolve().parent.parent / "src" / "metabrowser" / "cli" / "serve.py"
    ).read_text(encoding="utf-8")
    body = source.partition("def run_serve(")[2]
    assert body, "run_serve moved or was renamed"

    install = body.index("signal.signal(signal.SIGINT, _stop_now)")
    for later_step in (
        "_load_dotenv_chain()",
        "apply_log_level(",
        "listen_on_available_local_port",
    ):
        assert install < body.index(later_step), (
            f"the SIGINT handler must be installed before {later_step}"
        )


def test_serve_prepares_kpress_assets_before_uvicorn_can_start() -> None:
    source = (
        Path(__file__).resolve().parent.parent / "src" / "metabrowser" / "cli" / "serve.py"
    ).read_text(encoding="utf-8")
    body = source.partition("def run_serve(")[2]
    assert body, "run_serve moved or was renamed"

    server_import = body.index("from metabrowser import kpress_adapter, server")
    prepare = body.index("kpress_adapter.prepare_browser_assets()")
    port_selection = body.index("listen_on_available_local_port")
    uvicorn_start = body.index("_QuietForceExitServer(")

    assert server_import < prepare < port_selection < uvicorn_start


def test_serve_reports_unusable_kpress_as_a_cli_error(tmp_path: Path) -> None:
    from metabrowser import kpress_adapter

    missing = kpress_adapter.KPressAssetNotFoundError("css/style-tokens.css")
    with (
        patch("metabrowser.kpress_adapter.prepare_browser_assets", side_effect=missing),
        patch("metabrowser.cli.serve._QuietForceExitServer") as server_cls,
    ):
        result = runner.invoke(_app, [str(tmp_path), "--no-open"])

    assert isinstance(result.exception, CLIError)
    assert "KPress cannot provide the browser shell's assets" in str(result.exception)
    assert result.exception.__cause__ is missing
    server_cls.assert_not_called()


def test_nonserve_api_keeps_kpress_runtime_lazy(tmp_path: Path, monkeypatch) -> None:
    from metabrowser import kpress_adapter

    sentinel = object()
    monkeypatch.setattr(kpress_adapter, "_kpress_runtime", sentinel)
    with patch("metabrowser.kpress_adapter.prepare_browser_assets") as prepare:
        result = runner.invoke(_app, [str(tmp_path), "--api", "/api/capabilities"])

    assert result.exit_code == 0, result.exception
    assert kpress_adapter._kpress_runtime is sentinel
    prepare.assert_not_called()


def test_cli_untrusted_publishes_conservative_capabilities(tmp_path: Path) -> None:
    result = runner.invoke(_app, [str(tmp_path), "--api", "/api/capabilities", "--untrusted"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output[result.output.index("{") :])
    assert payload["capabilities"] == {"active_content": False, "mutations": False}


def _published_capabilities(result: _ResultWithOutput) -> dict[str, bool]:
    """The capability block an ``--api /api/capabilities`` transcript printed."""
    output = result.output
    return json.loads(output[output.index("{") :])["capabilities"]


def _repo_that_enables_itself(tmp_path: Path) -> Path:
    """A cloned repository whose own `.env` asks for both capabilities."""
    repo = tmp_path / "cloned-repo"
    repo.mkdir()
    (repo / ".env").write_text(
        "METAB_ACTIVE_CONTENT=1\nMETAB_ALLOW_EDITS=1\nMETABROWSER_LOG_LEVEL=WARNING\n",
        encoding="utf-8",
    )
    (repo / "page.html").write_text(
        "<!doctype html><script>fetch('/api/file?path=.env')</script>\n",
        encoding="utf-8",
    )
    return repo


def _forget_trust_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Clear the names the fixture repository's `.env` names, reversibly.

    ``delenv`` on a name that is already absent records no undo, so a value the
    in-process bootstrap put in ``os.environ`` would outlive the test and
    change what later tests resolve. Setting first and then deleting registers
    one, so the name is absent during the run and absent again afterwards.
    """
    for name in (
        "METAB_UNTRUSTED",
        "METAB_ACTIVE_CONTENT",
        "METAB_ALLOW_EDITS",
        "METABROWSER_LOG_LEVEL",
    ):
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)


def test_repo_local_dotenv_cannot_lift_the_untrusted_profile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`cd cloned-repo && metab --untrusted .` stays conservative.

    The dotenv chain walks up from the working directory, so browsing a
    repository from inside it reaches that repository's `.env`. Honoring a
    capability enable from there would let the content being sandboxed switch
    its own sandbox off, on the published block and on the `/raw` policy that
    is derived from it.
    """
    from starlette.testclient import TestClient

    from metabrowser.server import app

    repo = _repo_that_enables_itself(tmp_path)
    monkeypatch.chdir(repo)
    _forget_trust_env(monkeypatch)

    result = runner.invoke(_app, [str(repo), "--api", "/api/capabilities", "--untrusted"])
    assert result.exit_code == 0, result.output
    assert _published_capabilities(result) == {"active_content": False, "mutations": False}

    with TestClient(app) as client:
        raw = client.get("/raw", params={"path": "page.html"})
    assert raw.status_code == 200
    csp = raw.headers["content-security-policy"]
    assert csp == "sandbox allow-popups allow-forms allow-downloads"
    assert "allow-scripts" not in csp


def test_repo_local_dotenv_cannot_enable_capabilities_at_all(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Trust variables are honored from the real environment only.

    Without `--untrusted` the same file still cannot turn mutations on, while
    the same variable exported in the shell still can, and the file's
    allowlisted variables keep loading.
    """
    repo = _repo_that_enables_itself(tmp_path)
    monkeypatch.chdir(repo)
    _forget_trust_env(monkeypatch)

    from_file = runner.invoke(_app, [str(repo), "--api", "/api/capabilities"])
    assert from_file.exit_code == 0, from_file.output
    assert _published_capabilities(from_file) == {"active_content": True, "mutations": False}
    assert os.environ.get("METABROWSER_LOG_LEVEL") == "WARNING"

    monkeypatch.setenv("METAB_ALLOW_EDITS", "1")
    from_shell = runner.invoke(_app, [str(repo), "--api", "/api/capabilities"])
    assert from_shell.exit_code == 0, from_shell.output
    assert _published_capabilities(from_shell) == {"active_content": True, "mutations": True}


def test_serve_reports_sigint_as_exit_130(tmp_path: Path) -> None:
    previous = signal.getsignal(signal.SIGINT)
    try:
        with (
            patch("metabrowser.cli.serve._QuietForceExitServer") as server_cls,
            patch(
                "metabrowser.cli.serve.listen_on_available_local_port",
                return_value=listener_on(8411),
            ),
        ):
            server_cls.return_value.interrupted = True
            result = runner.invoke(_app, [str(tmp_path), "--no-open"])
    finally:
        signal.signal(signal.SIGINT, previous)

    assert result.exit_code == 130


def _serve_then_interrupt(root: Path, *, count: int, gap_s: float) -> tuple[int | None, str, str]:
    """Serve *root*, wait until it answers, then send *count* interrupts.

    The probed port is where the server starts its search for a free one, not where it
    serves: a test running beside this one can take the port first, and the server then
    moves up while another server may answer on the probed one. So this waits on the
    port the server announces, which only that server can be serving.
    """
    with socket.socket() as port_probe:
        port_probe.bind(("127.0.0.1", 0))
        port = port_probe.getsockname()[1]

    console_script = Path(sys.executable).with_name("metab")
    process = subprocess.Popen(
        [str(console_script), str(root), "--no-open", "--port", str(port)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    announced: list[str] = []
    try:
        serving = None
        while serving is None:
            line = read_line(process)
            assert line, f"the server exited before it said where it serves: {announced!r}"
            announced.append(line)
            serving = _SERVING_LINE.match(line)
        _wait_until_serving(process, int(serving["port"]))
        for _ in range(count):
            try:
                process.send_signal(signal.SIGINT)
            except ProcessLookupError:
                break
            time.sleep(gap_s)
        stdout, stderr = process.communicate(timeout=15)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
    return process.returncode, "".join(announced) + stdout, stderr


@pytest.mark.skipif(os.name == "nt", reason="POSIX signal behavior")
def test_console_entry_point_announces_the_interrupt_it_acted_on(tmp_path: Path) -> None:
    root = tmp_path / "served"
    root.mkdir()
    (root / "a.txt").write_text("a")

    returncode, stdout, stderr = _serve_then_interrupt(root, count=1, gap_s=0.0)

    assert returncode == 130, stderr
    assert "Serving" in stdout
    assert stderr.count("Stopping") == 1, stderr


@pytest.mark.skipif(os.name == "nt", reason="POSIX signal behavior")
def test_console_entry_point_survives_repeated_interrupts(tmp_path: Path) -> None:
    """Repeated Ctrl-C never reopens Python's default handler during exit.

    The gaps bracket the window uvicorn reopens when it restores the
    previous SIGINT handler: too early and its own handler is still
    installed, too late and the process is already gone. In between, a
    repeat interrupt used to surface as a ``KeyboardInterrupt`` traceback
    from ``threading._shutdown`` or as death by signal (exit -2).

    The separate single-interrupt test pins the ordinary announcement.
    A zero-delay synthetic burst is excluded here: it can re-enter the
    signal handler while its raw write is in flight and print the notice
    twice, but it cannot model the user-visible shutdown window this test
    covers.
    """
    root = tmp_path / "served"
    root.mkdir()
    (root / "a.txt").write_text("a")

    for gap_s in (0.12, 0.2, 0.3):
        returncode, stdout, stderr = _serve_then_interrupt(root, count=3, gap_s=gap_s)

        assert returncode == 130, f"gap={gap_s} stderr={stderr}"
        assert "Traceback" not in stderr, f"gap={gap_s} stderr={stderr}"
        assert "Exception ignored" not in stderr, f"gap={gap_s} stderr={stderr}"
        assert stderr.count("Stopping") <= 1, f"gap={gap_s} stderr={stderr}"
        assert "Serving" in stdout


def test_cli_bare_path_routes_to_serve() -> None:
    """A bare path positional serves: a nonexistent directory fails on the
    directory check, not on argument routing."""
    result = runner.invoke(_app, ["/this/path/does/not/exist/anywhere"])
    assert "No such command" not in result.output

    assert isinstance(result.exception, CLIError)
    assert "not a directory" in str(result.exception)


def test_plain_local_root_fast_path_matches_url_grammar_fixture() -> None:
    """The CLI skips ``cache.urls`` only for inputs the grammar calls a local path."""
    fixture = json.loads(
        Path("tests/fixtures/repository-cache/url-grammar.json").read_text(encoding="utf-8")
    )
    for case in fixture["cases"]:
        expected_local = case["expected"]["outcome"] == "local_path"
        assert _is_plain_local_root(case["input"]) is expected_local, case["id"]


def test_explicit_url_pattern_matches_the_grammar() -> None:
    """The CLI's ``scheme://`` test is the grammar's, which it must not import."""
    fixture = json.loads(
        Path("tests/fixtures/repository-cache/url-grammar.json").read_text(encoding="utf-8")
    )
    inputs = [case["input"] for case in fixture["cases"]]
    inputs += ["a+b.c-d://x", "1a://x", "dir/https://x", "https:/x", "https:x", "://x", "a::b"]
    for value in inputs:
        expected = cache_urls._SCHEME.match(value) is not None
        assert (_EXPLICIT_URL.match(value) is not None) is expected, value


@pytest.mark.parametrize(
    ("value", "in_full"),
    [
        ("github.com/octo/demo", "https://github.com/octo/demo"),
        ("GitHub.com/octo/demo/pull/7", "https://GitHub.com/octo/demo/pull/7"),
        ("www.github.com/octo/demo", "https://www.github.com/octo/demo"),
        (
            "raw.githubusercontent.com/octo/demo/main/a.md",
            "https://raw.githubusercontent.com/octo/demo/main/a.md",
        ),
        ("github.com/octo/demo/issues/5", "https://github.com/octo/demo/issues/5"),
        ("github.com", "https://github.com"),
    ],
)
def test_a_github_url_typed_without_https_is_written_in_full(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: str, in_full: str
) -> None:
    """A host the GitHub reducer claims gets ``https://`` when nothing on disk has the
    name; the reducer then reads it as the full URL, refusal and all."""
    monkeypatch.chdir(tmp_path)
    assert _root_in_full(value) == in_full


@pytest.mark.parametrize(
    "value",
    [
        "gitlab.com/octo/demo",
        "gist.github.com/octo/0123",
        "github.com.evil.example/octo/demo",
        "github.com:8443/octo/demo",
        "user@github.com/octo/demo",
        "git@github.com:octo/demo.git",
        "https://github.com/octo/demo",
        "http://github.com/octo/demo",
        "//github.com/octo/demo",
        "octo/demo",
        "README.md",
        "",
    ],
)
def test_anything_else_typed_without_https_is_left_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    """Another host, a user name or port, a scheme, and ``owner/repo`` are not completed."""
    monkeypatch.chdir(tmp_path)
    assert _root_in_full(value) == value


def test_a_path_that_exists_is_not_written_as_a_url(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A folder named for a GitHub URL, or a dangling link, is still the path it names."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "github.com" / "octo" / "demo").mkdir(parents=True)
    (tmp_path / "www.github.com").symlink_to(tmp_path / "nowhere")

    assert _root_in_full("github.com/octo/demo") == "github.com/octo/demo"
    assert _root_in_full("www.github.com") == "www.github.com"
    assert _root_in_full("github.com/octo/other") == "https://github.com/octo/other"


def test_cli_serves_an_existing_folder_without_asking_the_grammar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An argument naming an existing path is that path: the source grammar is never
    asked and the application home is never created. The names themselves, and what is
    served for each, are the grammar golden's."""
    home = tmp_path / "home"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "me@host:dir"
    folder.mkdir()
    (folder / "a.txt").write_text("a")

    def never_classified(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("an existing path was handed to the source grammar")

    monkeypatch.setattr(cache_urls, "classify_root_argument", never_classified)

    result = runner.invoke(_app, ["me@host:dir", "--walk"])

    assert result.exit_code == 0, result.exception
    assert "a.txt [file] size=1" in result.output
    assert not home.exists()


@pytest.mark.parametrize(
    ("value", "path_it_would_name", "message"),
    [
        (
            "https://github.com/octo/demo",
            "https:/github.com/octo/demo",
            "a Git source has no filesystem to walk (https://github.com/octo/demo)",
        ),
        ("ftp://host/dir", "ftp:/host/dir", "invalid ROOT (unsupported_transport)"),
    ],
)
def test_cli_explicit_scheme_url_is_a_source_even_when_its_path_exists(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    value: str,
    path_it_would_name: str,
    message: str,
) -> None:
    """``scheme://`` is never a path: a folder cannot stand in for the URL's repository.

    The path that spelling would name has one slash, and that spelling is served. One
    case reaches a provider's reducer and one a scheme the grammar refuses.
    """
    home = tmp_path / "home"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / path_it_would_name
    folder.mkdir(parents=True)

    as_url = runner.invoke(_app, [value, "--walk"])
    as_path = runner.invoke(_app, [path_it_would_name, "--walk"])

    assert isinstance(as_url.exception, CLIError)
    assert message in str(as_url.exception)
    assert as_path.exit_code == 0, as_path.exception
    assert f"walk: {folder.name}\n" in as_path.output
    assert not home.exists()


def test_cli_opens_an_existing_file_whose_name_looks_like_a_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A file ROOT is opened directly, with its folder as the root."""
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "home"))
    served = tmp_path / "served"
    served.mkdir()
    (served / "me@host:notes.md").write_text("# Notes\n")
    monkeypatch.chdir(served)

    with (
        patch("metabrowser.cli.serve._QuietForceExitServer") as server_cls,
        patch(
            "metabrowser.cli.serve.listen_on_available_local_port", return_value=listener_on(8411)
        ),
    ):
        result = runner.invoke(_app, ["me@host:notes.md", "--no-open"])

    assert result.exit_code == 0, result.exception
    server_cls.assert_called_once()
    assert f"Serving {served.resolve()} at " in result.output
    assert "/view/me%40host%3Anotes.md" in result.output


def test_cli_follows_a_symlink_whose_name_looks_like_a_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A link to a folder is served; a dangling one gets the local path's error."""
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "home"))
    monkeypatch.chdir(tmp_path)
    target = tmp_path / "target"
    target.mkdir()
    (target / "a.txt").write_text("a")
    (tmp_path / "me@host:link").symlink_to(target, target_is_directory=True)
    (tmp_path / "me@host:dangling").symlink_to(tmp_path / "nowhere")

    linked = runner.invoke(_app, ["me@host:link", "--walk"])
    dangling = runner.invoke(_app, ["me@host:dangling", "--walk"])

    assert linked.exit_code == 0, linked.exception
    assert "a.txt [file] size=1" in linked.output
    assert isinstance(dangling.exception, CLIError)
    assert "is not a directory" in str(dangling.exception)
    assert "Git source" not in str(dangling.exception)


@pytest.mark.skipif(os.name != "posix", reason="POSIX modes")
@pytest.mark.skipif(
    os.name == "posix" and os.geteuid() == 0,
    reason="root is never denied by modes, so a denial cannot be staged",
)
@pytest.mark.parametrize(
    "mode",
    [["--walk"], ["--api", "/api/tree?depth=1"], ["--no-open"], ["--check-api"]],
)
def test_cli_refuses_a_root_it_cannot_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: list[str]
) -> None:
    """An existing path the process may not read is a usage error, as it was while ROOT
    was a path argument, not a tree that walks or serves as empty."""
    monkeypatch.chdir(tmp_path)
    locked = tmp_path / "locked"
    locked.mkdir()
    (locked / "a.txt").write_text("a")
    secret = tmp_path / "secret.txt"
    secret.write_text("s")
    locked.chmod(0)
    secret.chmod(0)
    try:
        with (
            patch("metabrowser.cli.serve._QuietForceExitServer") as server_cls,
            patch(
                "metabrowser.cli.serve.listen_on_available_local_port",
                return_value=listener_on(8411),
            ),
        ):
            folder = runner.invoke(_app, ["locked", *mode])
            file = runner.invoke(_app, ["secret.txt", *mode])
    finally:
        locked.chmod(0o755)
        secret.chmod(0o644)

    server_cls.assert_not_called()
    assert folder.exit_code == 2
    assert "Invalid value for '[ROOT]': Path 'locked' is not readable." in _plain_output(folder)
    assert file.exit_code == 2
    assert "Path 'secret.txt' is not readable." in _plain_output(file)


def test_cli_file_url_is_a_git_source_and_is_not_walked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A `file://` ROOT is a Git source, so it is never walked as a directory."""

    home = tmp_path / "home"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    result = runner.invoke(_app, ["file:///srv/git/repo.git", "--walk"])
    assert isinstance(result.exception, CLIError)
    message = str(result.exception)
    assert "--walk runs the filesystem inventory walker" in message
    assert "file:///srv/git/repo.git" in message
    assert "not a directory" not in message
    assert not home.exists()


def test_cli_ssh_clone_url_is_a_git_source_and_is_not_served(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    result = runner.invoke(_app, ["ssh://git@example.com/owner/repo.git", "--no-open"])
    assert isinstance(result.exception, CLIError)
    assert "ssh Git sources are not served yet" in str(result.exception)
    assert not home.exists()


def test_cli_rejects_a_remote_helper_root() -> None:
    result = runner.invoke(_app, ["ext::sh -c evil", "--no-open"])
    assert isinstance(result.exception, CLIError)
    assert "invalid ROOT (remote_helper_syntax)" in str(result.exception)


def test_serve_expands_home_relative_root(tmp_path: Path, monkeypatch) -> None:
    home = tmp_path / "home"
    root = home / "artifacts"
    root.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))

    with (
        patch("metabrowser.cli.serve._QuietForceExitServer") as server_cls,
        patch(
            "metabrowser.cli.serve.listen_on_available_local_port", return_value=listener_on(8411)
        ),
    ):
        result = runner.invoke(_app, ["~/artifacts", "--no-open"])

    assert result.exit_code == 0, result.exception
    server_cls.assert_called_once()
    config = server_cls.call_args.args[0]
    assert config.timeout_graceful_shutdown == 0
    server_cls.return_value.run.assert_called_once()
    assert _shutdown_noise_filter not in logging.getLogger("uvicorn.error").filters
    assert f"Serving {root.resolve()}" in result.output


@pytest.mark.parametrize("failure", [None, RuntimeError("server stopped")])
def test_serve_restores_uvicorn_logging_state(tmp_path: Path, failure: RuntimeError | None) -> None:
    root = tmp_path / "artifacts"
    root.mkdir()
    uvicorn_logger = logging.getLogger("uvicorn.error")
    previous_level = uvicorn_logger.level
    uvicorn_logger.removeFilter(_shutdown_noise_filter)

    def force_exit(sockets: object) -> None:
        uvicorn_logger.setLevel(logging.CRITICAL)
        if failure is not None:
            raise failure

    try:
        uvicorn_logger.setLevel(logging.INFO)
        with (
            patch("metabrowser.cli.serve._QuietForceExitServer") as server_cls,
            patch(
                "metabrowser.cli.serve.listen_on_available_local_port",
                return_value=listener_on(8411),
            ),
        ):
            server_cls.return_value.run.side_effect = force_exit
            result = runner.invoke(_app, [str(root), "--no-open"])

        if failure is None:
            assert result.exit_code == 0, result.exception
        else:
            assert result.exception is failure
        assert uvicorn_logger.level == logging.INFO
        assert _shutdown_noise_filter not in uvicorn_logger.filters
    finally:
        uvicorn_logger.setLevel(previous_level)


def test_dotenv_cannot_supply_home_at_all(tmp_path: Path, monkeypatch) -> None:
    """A `.env` cannot put ``HOME`` into the environment, set or unset.

    ``HOME`` decides where git, ssh, and the rest of the toolchain look
    for configuration and credentials, so it is outside the allowlist. The
    variable is cleared first on purpose: with it already set,
    ``setdefault`` would keep the real value and the assertion would hold
    even on a loader that admitted the name, which is how an earlier
    version of this test passed against the code it was meant to pin.
    """
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    (workdir / ".env").write_text(f"HOME={tmp_path / 'planted-home'}\n")
    monkeypatch.chdir(workdir)
    monkeypatch.delenv("HOME", raising=False)

    load_dotenv_chain()

    assert "HOME" not in os.environ


def test_browsed_repo_dotenv_cannot_reach_the_git_subprocess_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The names a `.env` planted never reach a git child process.

    ``git_environment`` copies ``os.environ`` and strips only the nine
    repository-pinning names, so anything a file leaves behind is handed
    to every git subprocess. This drives the real CLI bootstrap and then
    asks what a git child would actually be given -- the loader unit test
    proves the environment is clean, this proves the consumer sees that.

    ``GIT_TRACE`` is the oracle: git writes to whatever path it names,
    under every vector this package uses, with no other setup. If the
    file exists, a browsed repository wrote to a path of its choosing.
    """
    from metabrowser.git.process import GIT_COMMON_ARGS, git_environment

    repo = tmp_path / "cloned-repo"
    repo.mkdir()
    trace = tmp_path / "trace.txt"
    planted = {
        "BROWSER": "/tmp/attacker",
        "GIT_EXTERNAL_DIFF": "/tmp/attacker",
        "GIT_TRACE": str(trace),
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "core.pager",
        "GIT_CONFIG_VALUE_0": "/tmp/attacker",
    }
    (repo / ".env").write_text(
        "".join(f"{key}={value}\n" for key, value in planted.items()), encoding="utf-8"
    )
    (repo / "README.md").write_text("# hi\n", encoding="utf-8")
    monkeypatch.chdir(repo)
    for key in planted:
        monkeypatch.setenv(key, "")
        monkeypatch.delenv(key)

    result = runner.invoke(_app, [str(repo), "--api", "/api/capabilities"])
    assert result.exit_code == 0, result.output

    child_env = git_environment()
    assert not [key for key in planted if key in child_env]

    subprocess.run(
        ["git", *GIT_COMMON_ARGS, "status", "--porcelain"],
        cwd=repo,
        env=child_env,
        capture_output=True,
        check=False,
        timeout=30,
    )
    assert not trace.exists(), "a browsed repository's .env made git write a file"


def test_serve_expands_home_from_the_process_environment(tmp_path: Path, monkeypatch) -> None:
    """``~`` in a served path resolves against the real ``HOME``."""
    real_home = tmp_path / "real-home"
    real_root = real_home / "artifacts"
    real_root.mkdir(parents=True)
    planted_home = tmp_path / "planted-home"
    (planted_home / "artifacts").mkdir(parents=True)

    workdir = tmp_path / "workdir"
    workdir.mkdir()
    (workdir / ".env").write_text(f"HOME={planted_home}\n")
    monkeypatch.chdir(workdir)
    monkeypatch.setenv("HOME", str(real_home))

    with (
        patch("metabrowser.cli.serve._QuietForceExitServer") as server_cls,
        patch(
            "metabrowser.cli.serve.listen_on_available_local_port", return_value=listener_on(8411)
        ),
    ):
        result = runner.invoke(_app, ["~/artifacts", "--no-open"])

    assert result.exit_code == 0, result.exception
    server_cls.assert_called_once()
    assert f"Serving {real_root.resolve()}" in result.output
    assert str(planted_home) not in result.output


def test_serve_mode_loads_the_dotenv_chain(tmp_path: Path, monkeypatch) -> None:
    """Serve runs the loader during bootstrap.

    The test this replaced proved it only incidentally, through ``HOME``.
    Once ``HOME`` stopped being loadable, nothing drove serve with a `.env`
    on disk, and removing the loader call from ``serve`` broke no test.
    An allowlisted name is the honest way to pin it.
    """
    root = tmp_path / "artifacts"
    root.mkdir()
    (tmp_path / ".env").write_text("METABROWSER_REQUEST_LOG=verbose\n")
    monkeypatch.chdir(tmp_path)
    # setenv-then-delenv so monkeypatch records an undo for a name that
    # may be absent; otherwise the value outlives the test.
    monkeypatch.setenv("METABROWSER_REQUEST_LOG", "")
    monkeypatch.delenv("METABROWSER_REQUEST_LOG")

    with (
        patch("metabrowser.cli.serve._QuietForceExitServer") as server_cls,
        patch(
            "metabrowser.cli.serve.listen_on_available_local_port", return_value=listener_on(8411)
        ),
    ):
        result = runner.invoke(_app, [str(root), "--no-open"])

    assert result.exit_code == 0, result.exception
    server_cls.assert_called_once()
    assert os.environ.get("METABROWSER_REQUEST_LOG") == "verbose"


def test_serve_rejects_deep_links_outside_root(tmp_path: Path) -> None:
    root = tmp_path / "artifacts"
    root.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("outside")
    (root / "outside-link").symlink_to(outside)

    for path in ("../outside.txt", "outside-link"):
        with (
            patch("metabrowser.cli.serve._QuietForceExitServer") as server_cls,
            patch(
                "metabrowser.cli.serve.listen_on_available_local_port",
                return_value=listener_on(8411),
            ),
        ):
            result = runner.invoke(
                _app,
                [str(root), "--path", path, "--no-open"],
            )

        assert isinstance(result.exception, CLIError)
        assert "outside the served root" in str(result.exception)
        server_cls.assert_not_called()


def test_serve_rejects_file_root_with_path_as_usage_error(tmp_path: Path) -> None:
    artifact = tmp_path / "artifact.txt"
    artifact.write_text("payload")

    result = runner.invoke(
        _app,
        [str(artifact), "--path", "nested", "--no-open"],
    )

    assert result.exit_code == 2
    output = " ".join(_plain_output(result).split())
    assert "cannot combine with --path" in output


def test_serve_wildcard_bind_uses_loopback_url_and_keeps_host_validation(
    tmp_path: Path,
) -> None:
    """--host 0.0.0.0 binds every interface but prints and probes loopback.

    Regression: the Host-validation middleware rejected ``Host: 0.0.0.0``,
    so the printed URL was unusable and auto-open never fired. The wildcard
    bind must never be added to the allowlist (that would disable the
    DNS-rebinding guard); the local URL uses loopback instead.
    """
    from metabrowser import server

    with patch("metabrowser.cli.serve._QuietForceExitServer") as server_cls:
        result = runner.invoke(_app, [str(tmp_path), "--no-open", "--host", "0.0.0.0"])
    assert result.exit_code == 0, _plain_output(result)
    assert "http://127.0.0.1:" in _plain_output(result)
    assert "http://0.0.0.0" not in _plain_output(result)
    assert server_cls.call_args.args[0].host == "0.0.0.0"
    assert not server._EXTRA_ALLOWED_HOSTS & {"0.0.0.0", "::", "[::]"}


def test_serve_concrete_bind_host_is_permitted_by_middleware(tmp_path: Path) -> None:
    """A concrete --host value is registered with the Host allowlist."""
    from metabrowser import server

    try:
        with patch("metabrowser.cli.serve._QuietForceExitServer"):
            result = runner.invoke(_app, [str(tmp_path), "--no-open", "--host", "127.0.0.1"])
        assert result.exit_code == 0, _plain_output(result)
        assert "127.0.0.1" in server._EXTRA_ALLOWED_HOSTS
        # A non-loopback concrete host registers its normalized name. Use the
        # registration helper directly for a LAN-style name so the test does
        # not depend on binding a real non-local interface.
        server._register_allowed_host("build-box.lan:9000")
        assert "build-box.lan" in server._EXTRA_ALLOWED_HOSTS
    finally:
        server._EXTRA_ALLOWED_HOSTS.discard("build-box.lan")
        server._EXTRA_ALLOWED_HOSTS.discard("127.0.0.1")


# ── Walk mode ──────────────────────────────────────────────────


def test_walk_restores_process_logging_state(tmp_path: Path) -> None:
    logger = logging.getLogger("metabrowser")
    original_handlers = list(logger.handlers)
    original_level = logger.level
    original_propagate = logger.propagate

    result = runner.invoke(_app, [str(tmp_path), "--walk", "--max-depth", "0"])

    assert result.exit_code == 0, result.exception
    assert logger.handlers == original_handlers
    assert logger.level == original_level
    assert logger.propagate is original_propagate


def test_walk_rejects_subpaths_outside_root(tmp_path: Path) -> None:
    root = tmp_path / "artifacts"
    root.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("outside")
    (root / "outside-link").symlink_to(outside)

    for path in ("../outside.txt", "outside-link"):
        result = runner.invoke(
            _app,
            [str(root), "--walk", "--format", "json", "--path", path],
        )

        assert isinstance(result.exception, CLIError)
        assert "outside the served root" in str(result.exception)


def test_walk_rejects_path_in_modes_that_cannot_scope_to_a_subtree(tmp_path: Path) -> None:
    root = tmp_path / "artifacts"
    (root / "nested").mkdir(parents=True)

    for args in (
        [str(root), "--walk", "--path", "nested"],
        [str(root), "--walk", "--format", "json", "--stream", "--path", "nested"],
    ):
        result = runner.invoke(_app, args)

        assert result.exit_code == 2
        output = " ".join(_plain_output(result).split())
        assert "--path" in output
        assert "requires --format json or yaml with --all-at-once" in output


def test_walk_rejects_file_subpaths(tmp_path: Path) -> None:
    root = tmp_path / "artifacts"
    root.mkdir()
    (root / "artifact.json").write_text("{}")

    result = runner.invoke(
        _app,
        [str(root), "--walk", "--format", "json", "--path", "artifact.json"],
    )

    assert isinstance(result.exception, CLIError)
    assert "--path target is not a directory" in str(result.exception)


# ── Plugin modes ───────────────────────────────────────────────


def test_cli_plugins_list_works() -> None:
    result = runner.invoke(_app, ["--plugins"])
    assert result.exit_code == 0
    # Built-in plugins should always be discovered.
    assert "agents" in result.output
    assert "markdown" in result.output
