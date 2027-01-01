"""`metab updates`: check CLI and macOS app versions against local floors and remote releases."""

from __future__ import annotations

from typing import Any

import typer

from metabrowser.cli.core.help import MetabCommand
from metabrowser.cli.core.options import (
    attach_global_options,
    offline_option,
    prepare_command_context,
)
from metabrowser.cli.core.output import OutputManager


def _updates_action(
    ctx: typer.Context,
    refresh: bool = typer.Option(
        False,
        "--refresh",
        help="Bypass the cached remote check and query PyPI and metabrowser.dev now.",
    ),
    app_version: str | None = typer.Option(
        None,
        "--app-version",
        metavar="<version>",
        help="Installed Metabrowser.app version to compare (overrides automatic discovery).",
        show_default=False,
    ),
    app_min_cli: str | None = typer.Option(
        None,
        "--app-min-cli",
        metavar="<version>",
        help="Minimum metab CLI version required by Metabrowser.app (overrides discovery).",
        show_default=False,
    ),
    offline: bool = offline_option(),
) -> None:
    """Check whether metab or Metabrowser.app has an update available."""
    context = prepare_command_context(ctx, offline=offline)
    from metabrowser.cli.updates import check_updates, emit_updates_report

    report = check_updates(
        refresh=refresh,
        app_version=app_version,
        app_min_cli=app_min_cli,
    )
    emit_updates_report(report, output=OutputManager(context))


def build_updates_command() -> Any:
    app = typer.Typer(rich_markup_mode=None, add_completion=False)
    app.command(name="updates", cls=MetabCommand)(_updates_action)
    cmd = typer.main.get_command(app)
    return attach_global_options(cmd)
