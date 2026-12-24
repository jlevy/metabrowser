"""`metab plugins`: inspect discovered built-in and operator plugins."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import typer

from metabrowser.cli.core.options import build_resource_group, prepare_command_context
from metabrowser.cli.core.output import OutputManager


def _plugins_list(
    ctx: typer.Context,
    plugins_dir: list[Path] | None = typer.Option(
        None,
        "--plugins-dir",
        metavar="<dir>",
        help="Extra plugin directory to include (repeatable).",
        show_default=False,
    ),
    verbose: bool = typer.Option(
        False,
        "-v",
        "--verbose",
        help="Include full hook route names under each plugin in text output.",
    ),
) -> None:
    """List every discovered plugin and any discovery errors."""
    context = prepare_command_context(ctx)
    from metabrowser.cli.plugins import list_plugins

    list_plugins(plugins_dir, output=OutputManager(context), verbose=verbose)


def _plugins_show(
    ctx: typer.Context,
    name: str = typer.Argument(..., metavar="NAME", help="Plugin name to inspect."),
    plugins_dir: list[Path] | None = typer.Option(
        None,
        "--plugins-dir",
        metavar="<dir>",
        help="Extra plugin directory to include (repeatable).",
        show_default=False,
    ),
) -> None:
    """Print the full resolved manifest for one plugin."""
    context = prepare_command_context(ctx)
    from metabrowser.cli.plugins import show_plugin

    show_plugin(name, plugins_dir, output=OutputManager(context))


def build_plugins_command() -> Any:
    return build_resource_group(
        "plugins",
        help="Inspect discovered plugins (list, show).",
        subcommands=(
            ("list", _plugins_list, True),
            ("show", _plugins_show, True),
        ),
    )
