"""`metab open`: open a folder, file, or GitHub URL in the macOS app or a browser."""

from __future__ import annotations

from typing import Any

import typer

from metabrowser.cli.core.help import MetabCommand
from metabrowser.cli.core.options import (
    attach_global_options,
    offline_option,
    prepare_command_context,
    validate_open_in,
)
from metabrowser.cli.core.target import (
    is_plain_local_root,
    names_existing_path,
    resolve_target_or_event_log,
    root_in_full,
)
from metabrowser.open_in import OPEN_IN_ENV


def _open_action(
    ctx: typer.Context,
    target: str | None = typer.Argument(
        None,
        metavar="TARGET",
        help="Folder, file, or GitHub URL to open (e.g. `.`, `./report.md`, or a PR URL).",
        show_default=False,
    ),
    path: str = typer.Option(
        "",
        "--path",
        metavar="<relpath>",
        help="Relative file or folder path inside TARGET to select on open.",
        show_default=False,
    ),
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
        help="macOS bundle identifier to hand TARGET to (env: METABROWSER_APP_BUNDLE_ID).",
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
        help="Resolve TARGET and report where it would open without sending or starting anything.",
    ),
    event_log: bool = typer.Option(
        False,
        "--event-log",
        help="Open Metabrowser's own event log directory instead of a path.",
    ),
    offline: bool = offline_option(),
) -> None:
    """Open a folder, file, or GitHub URL in the native macOS app (when found) or a browser."""
    context = prepare_command_context(ctx, allow_config_dir=False, offline=offline)
    if open_in == "browser" and app_bundle_id is not None:
        ctx.fail("--app-bundle-id is not valid with --open-in browser, which looks for no app")
    if open_in == "app" and detach:
        ctx.fail("--detach is only valid when opening in a browser")
    resolved_target, log_dir = resolve_target_or_event_log(
        ctx, target, event_log=event_log, command_name="open"
    )
    if log_dir is not None and not path:
        from metabrowser.cli.event_log_cli import newest_segment

        path = newest_segment(log_dir)
    expanded = root_in_full(resolved_target)
    from metabrowser.cli.present import run_present

    run_present(
        expanded,
        local=is_plain_local_root(expanded) or names_existing_path(expanded),
        path=path,
        dry_run=dry_run,
        output_format=context.output_format,
        app_bundle_id=app_bundle_id,
        open_in=open_in,
        detach=detach,
        log_level=context.log_level,
        offline=offline,
    )


def build_open_command() -> Any:
    app = typer.Typer(rich_markup_mode=None, add_completion=False)
    app.command(name="open", cls=MetabCommand)(_open_action)
    cmd = typer.main.get_command(app)
    return attach_global_options(cmd)
