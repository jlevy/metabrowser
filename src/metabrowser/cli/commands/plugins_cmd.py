"""`metab plugins`: inspect discovered built-in and operator plugins."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import typer

from metabrowser.cli.core.help import MetabCommand, MetabGroup
from metabrowser.cli.core.options import attach_global_options, prepare_command_context


def _plugins_list(
    ctx: typer.Context,
    plugins_dir: list[Path] | None = typer.Option(
        None,
        "--plugins-dir",
        metavar="<dir>",
        help="Extra plugin directory to include (repeatable).",
        show_default=False,
    ),
) -> None:
    """List every discovered plugin and any discovery errors."""
    context = prepare_command_context(ctx)
    from metabrowser.cli.plugins import list_plugins

    list_plugins(plugins_dir, as_json=context.as_json)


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

    show_plugin(name, plugins_dir, as_json=context.as_json)


def build_plugins_command() -> Any:
    group = MetabGroup(
        name="plugins",
        help="Inspect discovered plugins (list, show).",
        no_args_is_help=True,
    )
    for name, fn in (("list", _plugins_list), ("show", _plugins_show)):
        sub_app = typer.Typer(rich_markup_mode=None, add_completion=False)
        sub_app.command(name=name, cls=MetabCommand)(fn)
        group.add_command(attach_global_options(typer.main.get_command(sub_app)), name=name)
    return group
