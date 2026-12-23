"""The redesigned `metab` subcommand CLI application.

Assembles all 17 top-level subcommands and resource groups under one unboxed, grouped,
`tbd`-style root command. Every subcommand lazily imports its domain module so
lightweight invocations (`--version`, `--help`, `open --dry-run`, `recent list`,
`config show`, `logs list`, `docs`) avoid importing Uvicorn, Starlette, or `server.py`.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Annotated, Any, Final, TextIO, cast

import typer

from metabrowser import __version__
from metabrowser.build_version import display_version_line
from metabrowser.cli.commands.api_cmd import build_api_command
from metabrowser.cli.commands.cache_cmd import build_cache_command
from metabrowser.cli.commands.check_cmd import build_check_command
from metabrowser.cli.commands.config_cmd import build_config_command
from metabrowser.cli.commands.diff_cmd import build_diff_command
from metabrowser.cli.commands.docs_cmd import build_docs_command
from metabrowser.cli.commands.doctor_cmd import build_doctor_command
from metabrowser.cli.commands.fetch_cmd import build_fetch_command
from metabrowser.cli.commands.help_cmd import build_help_command
from metabrowser.cli.commands.logs_cmd import build_logs_command
from metabrowser.cli.commands.open_cmd import build_open_command
from metabrowser.cli.commands.plugins_cmd import build_plugins_command
from metabrowser.cli.commands.recent_cmd import build_recent_command
from metabrowser.cli.commands.remote_cmd import build_remote_command
from metabrowser.cli.commands.serve_cmd import build_serve_command
from metabrowser.cli.commands.show_cmd import build_show_command
from metabrowser.cli.commands.walk_cmd import build_walk_command
from metabrowser.cli.common import PipeTrackingStream, silence_broken_pipe
from metabrowser.cli.core.context import (
    CommandContext,
    color_option_from_argv,
    json_flag_in_argv,
    should_colorize,
)
from metabrowser.cli.core.help import MetabGroup
from metabrowser.cli.core.options import attach_global_options
from metabrowser.cli.core.output import emit_error
from metabrowser.errors import CLIError

COMMAND_GROUPS: Final[tuple[tuple[str, tuple[str, ...]], ...]] = (
    ("Viewing & Serving", ("open", "serve", "remote", "fetch")),
    ("Inspecting Data", ("show", "api", "walk", "diff")),
    ("State & Extensions", ("config", "cache", "recent", "plugins", "logs")),
    ("Diagnostics & Docs", ("doctor", "check", "docs", "help")),
)

ROOT_EPILOG: Final = (
    "Quick Start:\n"
    "  metab open .                                 Open the current folder\n"
    "  metab serve . --no-open                      Serve locally without opening a browser\n"
    "  metab open https://github.com/owner/repo/pull/123\n"
    "  metab show README.md                         Inspect how Metabrowser renders a file\n"
    "  metab api /api/routes --json                 List all server API routes\n"
    "  metab doctor                                 Check your installation and tools\n"
    "\n"
    "Run `metab help <command>` for command options, or `metab docs` for full manuals.\n"
    "Guide: https://github.com/jlevy/metabrowser/blob/main/docs/reference-cli.md"
)


def _version_callback(ctx: typer.Context, _param: Any, value: bool) -> None:
    if value:
        typer.echo(display_version_line(ctx.info_name or "metab", __version__))
        raise typer.Exit()


def _build_version_option_param() -> Any:
    def _template(
        show_version: Annotated[
            bool,
            typer.Option(
                "--version",
                is_eager=True,
                expose_value=False,
                callback=_version_callback,
                help="Show version and exit.",
            ),
        ] = False,
    ) -> None:
        del show_version

    mini = typer.Typer(rich_markup_mode=None, add_completion=False)
    mini.command()(_template)
    return typer.main.get_command(mini).params[0]


def _default_prog_name() -> str:
    argv0 = Path(sys.argv[0]).name if sys.argv else ""
    if argv0 == "metabrowser":
        return "metabrowser"
    return "metab"


def create_cli() -> MetabGroup:
    """Build and return the root `metab` Click/Typer command group."""
    root = MetabGroup(
        name="metab",
        help=(
            "Browse local files, Git history, and GitHub pull requests from your browser "
            "or terminal."
        ),
        epilog=ROOT_EPILOG,
        context_settings={"help_option_names": ["--help", "-h"]},
        no_args_is_help=True,
        command_groups=COMMAND_GROUPS,
        params=[],
    )
    attach_global_options(root)
    root.params.append(_build_version_option_param())

    commands: tuple[tuple[str, Any], ...] = (
        ("open", build_open_command()),
        ("serve", build_serve_command()),
        ("remote", build_remote_command()),
        ("fetch", build_fetch_command()),
        ("show", build_show_command()),
        ("api", build_api_command()),
        ("walk", build_walk_command()),
        ("diff", build_diff_command()),
        ("config", build_config_command()),
        ("cache", build_cache_command()),
        ("recent", build_recent_command()),
        ("plugins", build_plugins_command()),
        ("logs", build_logs_command()),
        ("doctor", build_doctor_command()),
        ("check", build_check_command()),
        ("docs", build_docs_command()),
        ("help", build_help_command()),
    )
    for name, command in commands:
        root.add_command(command, name=name)
    return root


_cli = create_cli()


def run_cli(argv: list[str], *, prog_name: str | None = None) -> None:
    """Execute the `metab` CLI with explicit *argv*, broken-pipe handling, and error formatting."""
    resolved_prog_name = _default_prog_name() if prog_name is None else prog_name
    original_stdout = sys.stdout
    original_stderr = sys.stderr
    stdout = PipeTrackingStream(original_stdout)
    stderr = PipeTrackingStream(original_stderr)
    sys.stdout = cast(TextIO, stdout)
    sys.stderr = cast(TextIO, stderr)

    def silence_broken() -> bool:
        if stdout.broken_pipe:
            silence_broken_pipe(original_stdout)
        if stderr.broken_pipe:
            silence_broken_pipe(original_stderr)
        return stdout.broken_pipe or stderr.broken_pipe

    initial_color = color_option_from_argv(argv)
    initial_json = json_flag_in_argv(argv)
    initial_ctx = CommandContext(as_json=initial_json, color=initial_color)
    stdout_tty = bool(getattr(original_stdout, "isatty", lambda: False)())
    click_color = should_colorize(initial_color, is_tty=stdout_tty, as_json=initial_json)

    try:
        try:
            _cli.main(
                args=argv,
                prog_name=resolved_prog_name,
                standalone_mode=True,
                obj=initial_ctx,
                color=click_color,
            )
        except CLIError as exc:
            emit_error(
                str(exc),
                as_json=initial_ctx.as_json,
                color=initial_ctx.color,
            )
            raise SystemExit(1) from None
    except SystemExit as exc:
        if silence_broken() and exc.code == 1:
            return
        raise
    except BrokenPipeError:
        if not silence_broken():
            raise
    else:
        silence_broken()
    finally:
        sys.stdout = original_stdout
        sys.stderr = original_stderr


def main() -> None:
    """Console-script entry point for the redesigned `metab` subcommand CLI."""
    run_cli(sys.argv[1:])


if __name__ == "__main__":
    main()
