"""`metab recent`: manage recently opened folders and repositories."""

from __future__ import annotations

from typing import Any

import typer

from metabrowser.cli.core.help import MetabCommand, MetabGroup
from metabrowser.cli.core.options import attach_global_options, prepare_command_context
from metabrowser.cli.core.target import classify_target


def _recent_list(ctx: typer.Context) -> None:
    """List recent targets, most recently opened first."""
    context = prepare_command_context(ctx)
    from metabrowser.cli import recent_cli

    recent_cli.list_recent(as_json=context.as_json)


def _recent_add(
    ctx: typer.Context,
    target: str = typer.Argument(
        ...,
        metavar="TARGET",
        help="Folder, file, or repository URL to record as recently opened.",
    ),
) -> None:
    """Record TARGET as a recent target without serving it."""
    prepare_command_context(ctx)
    from metabrowser.cli import recent_cli

    recent_cli.add_recent(classify_target(ctx, target))


def _recent_forget(
    ctx: typer.Context,
    target: str = typer.Argument(
        ...,
        metavar="TARGET",
        help="Folder or repository URL to remove from recent targets.",
    ),
) -> None:
    """Remove TARGET from the recent targets list."""
    prepare_command_context(ctx)
    from metabrowser.cli import recent_cli

    recent_cli.forget_recent(classify_target(ctx, target))


def _recent_clear(ctx: typer.Context) -> None:
    """Empty the list of recent targets."""
    prepare_command_context(ctx)
    from metabrowser.cli import recent_cli

    recent_cli.clear_recent()


def build_recent_command() -> Any:
    group = MetabGroup(
        name="recent",
        help="Manage recent targets (list, add, forget, clear).",
        no_args_is_help=True,
    )
    for name, fn in (
        ("list", _recent_list),
        ("add", _recent_add),
        ("forget", _recent_forget),
        ("clear", _recent_clear),
    ):
        sub_app = typer.Typer(rich_markup_mode=None, add_completion=False)
        sub_app.command(name=name, cls=MetabCommand)(fn)
        group.add_command(attach_global_options(typer.main.get_command(sub_app)), name=name)
    return group
