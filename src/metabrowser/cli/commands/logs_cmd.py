"""`metab logs`: inspect or open Metabrowser's own event log without starting a server."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import typer

from metabrowser.cli.core.help import MetabCommand, MetabGroup
from metabrowser.cli.core.options import (
    DEFAULT_BIND_HOST,
    DEFAULT_SERVE_PORT,
    attach_global_options,
    prepare_command_context,
)
from metabrowser.cli.core.output import OutputManager
from metabrowser.open_in import OPEN_IN_CHOICES, OPEN_IN_ENV
from metabrowser.server_utils import MAX_TCP_PORT


def _validate_open_in(value: str | None) -> str | None:
    if value is not None and value not in OPEN_IN_CHOICES:
        raise typer.BadParameter(
            f"{value!r} is not one of {', '.join(OPEN_IN_CHOICES)}", param_hint="--open-in"
        )
    return value


def _logs_list(
    ctx: typer.Context,
    limit: int | None = typer.Option(
        None,
        "--limit",
        min=1,
        metavar="<n>",
        help="Maximum number of newest log segments to list.",
        show_default=False,
    ),
) -> None:
    """List event-log segments newest-first without starting a server."""
    context = prepare_command_context(ctx)
    from metabrowser.cli.event_log_cli import event_log_listing

    listing = event_log_listing(limit=limit)
    output = OutputManager(context)
    if output.as_json:
        output.json_data(listing)
        return
    output.text(f"Event log: {listing['directory']}")
    files = listing["files"]
    if not files:
        output.text("No event log segments.")
        return
    for entry in files:
        output.text(f"{entry['name']}  {entry['size_bytes']:,} bytes  pid={entry['pid']}")


def _logs_path(ctx: typer.Context) -> None:
    """Print the configured event-log directory path."""
    context = prepare_command_context(ctx)
    from metabrowser.cli.event_log_cli import configured_event_log_directory

    directory = configured_event_log_directory()
    output = OutputManager(context)
    if output.as_json:
        output.json_data({"directory": str(directory), "exists": directory.is_dir()})
        return
    output.text(str(directory))


def _logs_open(
    ctx: typer.Context,
    open_in: str | None = typer.Option(
        None,
        "--open-in",
        metavar="<where>",
        callback=_validate_open_in,
        help=f"Destination: auto, app, or browser (env: {OPEN_IN_ENV}; config: open_in).",
        show_default=False,
    ),
    app_bundle_id: str | None = typer.Option(
        None,
        "--app-bundle-id",
        metavar="<id>",
        help="macOS bundle identifier to hand the event log to.",
        show_default=False,
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Resolve the event log target and print where it would open without sending.",
    ),
) -> None:
    """Open Metabrowser's own event log in the app or a browser."""
    context = prepare_command_context(ctx, allow_config_dir=False)
    if open_in == "browser" and app_bundle_id is not None:
        ctx.fail("--app-bundle-id is not valid with --open-in browser, which looks for no app")
    from metabrowser.cli.event_log_cli import event_log_directory, newest_segment
    from metabrowser.cli.present import run_present

    log_dir = event_log_directory()
    run_present(
        str(log_dir),
        local=True,
        path=newest_segment(log_dir),
        dry_run=dry_run,
        as_json=context.as_json,
        app_bundle_id=app_bundle_id,
        open_in=open_in,
    )


def _logs_serve(
    ctx: typer.Context,
    port: int = typer.Option(
        DEFAULT_SERVE_PORT,
        "--port",
        min=1,
        max=MAX_TCP_PORT,
        metavar="<port>",
        help="First TCP port to try (walks upward if occupied).",
    ),
    host: str = typer.Option(
        DEFAULT_BIND_HOST,
        "--host",
        metavar="<addr>",
        help="Host address to bind (default: loopback).",
    ),
    no_open: bool = typer.Option(
        False,
        "--no-open",
        help="Start serving without auto-opening a browser.",
    ),
    exit_on_eof: bool = typer.Option(
        False,
        "--exit-on-eof",
        help="Stop serving when stdin closes.",
    ),
    plugins_dir: list[Path] | None = typer.Option(
        None,
        "--plugins-dir",
        metavar="<dir>",
        help="Extra plugin directory to load (repeatable).",
        show_default=False,
    ),
) -> None:
    """Serve Metabrowser's own event log directory at its newest segment."""
    context = prepare_command_context(ctx, use_cache_lease=True)
    from metabrowser.cli.event_log_cli import event_log_directory, newest_segment

    log_dir = event_log_directory()
    if exit_on_eof:
        from metabrowser.cli.stdin_lifeline import stop_when_stdin_closes

        stop_when_stdin_closes()
    from metabrowser.cli.serve import run_serve

    run_serve(
        log_dir,
        path=newest_segment(log_dir),
        port=port,
        host=host,
        no_open=no_open,
        local_client=exit_on_eof,
        plugins_dir=plugins_dir,
        log_level=context.log_level,
    )


def build_logs_command() -> Any:
    group = MetabGroup(
        name="logs",
        help="Inspect or open Metabrowser's own event log.",
        no_args_is_help=True,
    )
    for name, fn in (
        ("list", _logs_list),
        ("path", _logs_path),
        ("open", _logs_open),
        ("serve", _logs_serve),
    ):
        sub_app = typer.Typer(rich_markup_mode=None, add_completion=False)
        sub_app.command(name=name, cls=MetabCommand)(fn)
        group.add_command(attach_global_options(typer.main.get_command(sub_app)), name=name)
    return group
