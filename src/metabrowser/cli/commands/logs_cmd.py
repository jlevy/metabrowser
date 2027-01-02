"""`metab logs`: inspect or open Metabrowser's own event log without starting a server."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import typer

from metabrowser.cli.core.options import (
    DEFAULT_BIND_HOST,
    DEFAULT_SERVE_PORT,
    build_resource_group,
    prepare_command_context,
    validate_open_in,
)
from metabrowser.cli.core.output import OutputManager
from metabrowser.open_in import OPEN_IN_ENV
from metabrowser.server_utils import MAX_TCP_PORT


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

    def _render_text() -> None:
        from metabrowser.invisible_chars import display_segment

        p = output.stdout_palette
        output.text(f"{p.title('Event log:')} {display_segment(os.fsencode(listing['directory']))}")
        files = listing["files"]
        if not files:
            output.text(p.dim("No event log segments."))
            return
        for entry in files:
            pid_label = f"pid={entry['pid']}"
            output.text(
                f"{p.command(entry['name'])}  {entry['size_bytes']:,} bytes  {p.dim(pid_label)}"
            )

    output.data(listing, _render_text)


def _logs_path(ctx: typer.Context) -> None:
    """Print the configured event-log directory path."""
    context = prepare_command_context(ctx)
    from metabrowser.cli.event_log_cli import configured_event_log_directory

    directory = configured_event_log_directory()
    output = OutputManager(context)

    def _render_text() -> None:
        from metabrowser.invisible_chars import display_segment

        output.text(display_segment(os.fsencode(directory)))

    output.data({"directory": str(directory), "exists": directory.is_dir()}, _render_text)


def _logs_open(
    ctx: typer.Context,
    open_in: str | None = typer.Option(
        None,
        "--open-in",
        metavar="<where>",
        callback=validate_open_in,
        help=(
            f"Destination: auto (native app when found, else browser), app, or browser "
            f"(env: {OPEN_IN_ENV}; config: open_in)."
        ),
        show_default=False,
    ),
    app_bundle_id: str | None = typer.Option(
        None,
        "--app-bundle-id",
        metavar="<id>",
        help="macOS bundle identifier to hand the event log to.",
        show_default=False,
    ),
    detach: bool = typer.Option(
        False,
        "--detach",
        help=(
            "Start a detached background server when opening in a browser "
            "(prints URL, PID, and log)."
        ),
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
    if open_in == "app" and detach:
        ctx.fail("--detach is only valid when opening in a browser")
    from metabrowser.cli.event_log_cli import event_log_directory, newest_segment
    from metabrowser.cli.present import run_present

    log_dir = event_log_directory()
    run_present(
        str(log_dir),
        local=True,
        path=newest_segment(log_dir),
        dry_run=dry_run,
        output_format=context.output_format,
        app_bundle_id=app_bundle_id,
        open_in=open_in,
        detach=detach,
        log_level=context.log_level,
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
    context = prepare_command_context(ctx, allow_format=False, use_cache_lease=True)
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
    return build_resource_group(
        "logs",
        help="Inspect or open Metabrowser's own event log.",
        subcommands=(
            ("list", _logs_list, True),
            ("path", _logs_path, True),
            ("open", _logs_open, True),
            ("serve", _logs_serve, False),
        ),
    )
