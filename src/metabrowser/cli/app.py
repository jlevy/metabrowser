"""The redesigned `metab` subcommand CLI application.

Assembles all 20 top-level subcommands and resource groups under one unboxed, grouped,
`tbd`-style root command. Every subcommand is registered lazily via :class:`LazyCommandSpec`
so `--version`, `--help`, and every single command only import the command module they
need, avoiding Uvicorn, Starlette, and `server.py` on lightweight invocations.
"""

from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Final, TextIO, cast

import typer

from metabrowser import __version__
from metabrowser.build_version import display_version_line
from metabrowser.cli.common import PipeTrackingStream, silence_broken_pipe
from metabrowser.cli.core.context import (
    CommandContext,
    color_option_from_argv,
    should_colorize,
    structured_format_in_argv,
)
from metabrowser.cli.core.help import LazyCommandSpec, MetabGroup
from metabrowser.cli.core.options import attach_global_options
from metabrowser.cli.core.output import emit_error
from metabrowser.errors import CLIError

COMMAND_GROUPS: Final[tuple[tuple[str, tuple[str, ...]], ...]] = (
    ("Viewing & Serving", ("open", "serve", "remote", "fetch")),
    ("Inspecting Data", ("show", "api", "walk", "diff")),
    (
        "State & Extensions",
        ("config", "cache", "font", "recent", "plugins", "backends", "logs", "skill"),
    ),
    ("Diagnostics & Docs", ("doctor", "updates", "check", "docs", "help")),
)

LAZY_COMMANDS: Final[dict[str, LazyCommandSpec]] = {
    "open": LazyCommandSpec(
        "metabrowser.cli.commands.open_cmd",
        "build_open_command",
        "Open a folder, file, or GitHub URL in the Mac app or a browser.",
    ),
    "serve": LazyCommandSpec(
        "metabrowser.cli.commands.serve_cmd",
        "build_serve_command",
        "Serve a target on a local HTTP server until stopped.",
    ),
    "remote": LazyCommandSpec(
        "metabrowser.cli.commands.remote_cmd",
        "build_remote_command",
        "Serve a remote directory through an SSH or GCP tunnel.",
    ),
    "fetch": LazyCommandSpec(
        "metabrowser.cli.commands.fetch_cmd",
        "build_fetch_command",
        "Clone or refresh a Git/GitHub source into the cache.",
    ),
    "show": LazyCommandSpec(
        "metabrowser.cli.commands.show_cmd",
        "build_show_command",
        "Show route, kind, views, and model for one selection.",
    ),
    "api": LazyCommandSpec(
        "metabrowser.cli.commands.api_cmd",
        "build_api_command",
        "Issue one /api/ route in-process without a listening port.",
    ),
    "walk": LazyCommandSpec(
        "metabrowser.cli.commands.walk_cmd",
        "build_walk_command",
        "Walk a local directory inventory (text, JSON, YAML).",
    ),
    "diff": LazyCommandSpec(
        "metabrowser.cli.commands.diff_cmd",
        "build_diff_command",
        "Compute a change set, patch hunks, or apply check.",
    ),
    "config": LazyCommandSpec(
        "metabrowser.cli.commands.config_cmd",
        "build_config_command",
        "Manage global settings (show, get, set, reset).",
    ),
    "cache": LazyCommandSpec(
        "metabrowser.cli.commands.cache_cmd",
        "build_cache_command",
        "Manage the repository cache (list, clean).",
    ),
    "font": LazyCommandSpec(
        "metabrowser.cli.commands.font_cmd",
        "build_font_command",
        "Manage font themes (list, show, pull, validate, export, remove).",
    ),
    "recent": LazyCommandSpec(
        "metabrowser.cli.commands.recent_cmd",
        "build_recent_command",
        "Manage recent targets (list, add, forget, clear).",
    ),
    "plugins": LazyCommandSpec(
        "metabrowser.cli.commands.plugins_cmd",
        "build_plugins_command",
        "Inspect discovered plugins (list, show).",
    ),
    "backends": LazyCommandSpec(
        "metabrowser.cli.commands.backends_cmd",
        "build_backends_command",
        "Manage plugin backends (ps, attach, detach, check).",
    ),
    "logs": LazyCommandSpec(
        "metabrowser.cli.commands.logs_cmd",
        "build_logs_command",
        "Inspect or open Metabrowser's own event log.",
    ),
    "skill": LazyCommandSpec(
        "metabrowser.cli.commands.skill_cmd",
        "build_skill_command",
        "Install, inspect, or remove the bundled agent skill.",
    ),
    "doctor": LazyCommandSpec(
        "metabrowser.cli.commands.doctor_cmd",
        "build_doctor_command",
        "Diagnose runtime, Git, gh, storage, app handoff, and plugins.",
    ),
    "updates": LazyCommandSpec(
        "metabrowser.cli.commands.updates_cmd",
        "build_updates_command",
        "Check for metab CLI and macOS app updates.",
    ),
    "check": LazyCommandSpec(
        "metabrowser.cli.commands.check_cmd",
        "build_check_command",
        "Run the in-process navigation API smoke check without a browser.",
    ),
    "docs": LazyCommandSpec(
        "metabrowser.cli.commands.docs_cmd",
        "build_docs_command",
        "List or read bundled manuals.",
    ),
    "help": LazyCommandSpec(
        "metabrowser.cli.commands.help_cmd",
        "build_help_command",
        "Display help for any command.",
    ),
}

ROOT_EPILOG: Final = (
    "Quick Start:\n"
    "  metab open .                                 Open in Mac app (if found) or browser\n"
    "  metab open . --open-in browser               Force browser (--open-in app for app)\n"
    "  metab serve . --no-open                      Serve locally without opening a browser\n"
    "  metab open https://github.com/owner/repo/pull/123\n"
    "  metab show README.md                         Inspect how Metabrowser renders a file\n"
    "  metab api /api/routes --json                 List all server API routes\n"
    "  metab doctor                                 Check setup, tools, and app handoff\n"
    "\n"
    "Run `metab help <command>` for command options, or `metab docs` for full manuals.\n"
    "Guide: https://github.com/jlevy/metabrowser/blob/main/docs/reference-cli.md"
)


def _version_callback(ctx: typer.Context, _param: Any, value: bool) -> None:
    if value:
        typer.echo(display_version_line(ctx.info_name or "metab", __version__))
        raise typer.Exit()


@lru_cache(maxsize=1)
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
            "Browse local files, Git history, and GitHub pull requests in the macOS app, "
            "a browser, or the terminal."
        ),
        epilog=ROOT_EPILOG,
        context_settings={"help_option_names": ["--help", "-h"]},
        no_args_is_help=True,
        command_groups=COMMAND_GROUPS,
        lazy_commands=LAZY_COMMANDS,
        params=[],
    )
    attach_global_options(root)
    root.params.append(_build_version_option_param())
    return root


_cli: MetabGroup | None = None


def _get_cli() -> MetabGroup:
    global _cli
    if _cli is None:
        _cli = create_cli()
    return _cli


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
    initial_structured = structured_format_in_argv(argv)
    initial_ctx = CommandContext(color=initial_color)
    stdout_tty = bool(getattr(original_stdout, "isatty", lambda: False)())
    click_color = should_colorize(initial_color, is_tty=stdout_tty, structured=initial_structured)

    try:
        try:
            _get_cli().main(
                args=argv,
                prog_name=resolved_prog_name,
                standalone_mode=True,
                obj=initial_ctx,
                color=click_color,
            )
        except CLIError as exc:
            emit_error(
                str(exc),
                output_format=initial_ctx.output_format,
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
