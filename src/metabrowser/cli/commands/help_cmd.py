"""`metab help`: display help for `metab` or any subcommand path."""

from __future__ import annotations

from typing import Any

import typer

from metabrowser.cli.core.help import MetabCommand
from metabrowser.cli.core.options import attach_global_options, prepare_command_context


def _help_action(
    ctx: typer.Context,
    command_path: list[str] = typer.Argument(
        None,
        metavar="COMMAND...",
        help="Subcommand path to show help for (e.g. `serve` or `cache clean`).",
        show_default=False,
    ),
) -> None:
    """Display help for any command."""
    prepare_command_context(
        ctx,
        allow_format=False,
        allow_cache_dir=False,
        allow_config_dir=False,
        config_dir_error="--config-dir is not valid with `metab help`",
    )
    root_ctx = ctx.find_root()
    if not command_path:
        typer.echo(root_ctx.get_help())
        return

    current_ctx: Any = root_ctx
    current_cmd: Any = root_ctx.command
    for token in command_path:
        get_command = getattr(current_cmd, "get_command", None)
        if get_command is None:
            ctx.fail(f"{current_ctx.command_path!r} has no subcommand {token!r}")
        next_cmd = get_command(current_ctx, token)
        if next_cmd is None:
            ctx.fail(f"No such command {token!r}.")
        current_ctx = typer.Context(
            next_cmd,
            info_name=token,
            parent=current_ctx,
            max_content_width=current_ctx.max_content_width,
            terminal_width=current_ctx.terminal_width,
        )
        current_cmd = next_cmd

    typer.echo(current_ctx.get_help())


def build_help_command() -> Any:
    app = typer.Typer(rich_markup_mode=None, add_completion=False)
    app.command(name="help", cls=MetabCommand)(_help_action)
    cmd = typer.main.get_command(app)
    return attach_global_options(cmd, allow_format=False)
