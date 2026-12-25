"""`metab doctor`: diagnose runtime, Git, GitHub CLI, paths, app handoff, and plugins."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import typer

from metabrowser.cli.core.help import MetabCommand
from metabrowser.cli.core.options import (
    attach_global_options,
    offline_option,
    prepare_command_context,
)
from metabrowser.cli.core.output import OutputManager


def _doctor_action(
    ctx: typer.Context,
    plugins_dir: list[Path] | None = typer.Option(
        None,
        "--plugins-dir",
        metavar="<dir>",
        help="Extra plugin directory to include in validation (repeatable).",
        show_default=False,
    ),
    offline: bool = offline_option(),
) -> None:
    """Diagnose runtime, Git, gh, storage, app handoff, and plugins."""
    context = prepare_command_context(ctx, offline=offline)
    from metabrowser.cli.plugins import doctor_plugins

    doctor_plugins(plugins_dir, output=OutputManager(context))


def build_doctor_command() -> Any:
    app = typer.Typer(rich_markup_mode=None, add_completion=False)
    app.command(name="doctor", cls=MetabCommand)(_doctor_action)
    cmd = typer.main.get_command(app)
    return attach_global_options(cmd)
