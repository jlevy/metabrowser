"""`metab api`: issue one `/api/` route in-process through the real ASGI stack."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import typer

from metabrowser.cli.core.help import MetabCommand
from metabrowser.cli.core.options import (
    DEFAULT_INDEX_TIMEOUT_S,
    attach_global_options,
    is_option_explicit,
    prepare_command_context,
)
from metabrowser.cli.core.target import (
    classify_target,
    open_folder_on,
    refuse_checkout_on_folder,
    refuse_ref_on_source,
)

_API_FORMATS = ("json", "yaml")


def _validate_api_format(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip().lower()
    if normalized not in _API_FORMATS:
        raise typer.BadParameter(f"must be one of {', '.join(_API_FORMATS)}", param_hint="--format")
    return normalized


def _api_action(
    ctx: typer.Context,
    route: str = typer.Argument(
        ...,
        metavar="ROUTE",
        help="Application route to request (e.g. `/api/routes` or `'/api/tree?depth=2'`).",
    ),
    root: str = typer.Option(
        ".",
        "-C",
        "--root",
        metavar="<target>",
        help="Root directory or Git/GitHub URL to query (default: `.`).",
    ),
    data: Path | None = typer.Option(
        None,
        "--data",
        metavar="<file>",
        help="Send FILE (or `-` for stdin) as the POST request body.",
        show_default=False,
    ),
    fmt: str | None = typer.Option(
        None,
        "--format",
        metavar="<fmt>",
        callback=_validate_api_format,
        help="Structured envelope format without transcript headers: json or yaml.",
        show_default=False,
    ),
    ref: str | None = typer.Option(
        None,
        "--ref",
        metavar="<name>",
        help="Query a local checkout read-only on this branch, tag, or commit ID.",
        show_default=False,
    ),
    checkout: Path | None = typer.Option(
        None,
        "--checkout",
        metavar="<path>",
        help="Borrow Git objects for a remote URL from this local checkout.",
        show_default=False,
    ),
    event_log: bool = typer.Option(
        False,
        "--event-log",
        help="Query Metabrowser's own event log directory.",
    ),
    index_timeout: float = typer.Option(
        DEFAULT_INDEX_TIMEOUT_S,
        "--index-timeout",
        min=0.1,
        metavar="<seconds>",
        help="Maximum seconds to wait for inventory indexing when required.",
    ),
    plugins_dir: list[Path] | None = typer.Option(
        None,
        "--plugins-dir",
        metavar="<dir>",
        help="Extra plugin directory to load (repeatable).",
        show_default=False,
    ),
    untrusted: bool = typer.Option(
        False,
        "--untrusted",
        help="Conservative content-trust profile (active content and mutations off).",
    ),
    no_active_content: bool = typer.Option(
        False,
        "--no-active-content",
        help="Disable active content (inert Markdown, strict CSP, no script sandbox).",
    ),
    allow_edits: bool = typer.Option(
        False,
        "--allow-edits",
        help="Publish the mutations capability as enabled.",
    ),
) -> None:
    """Issue one /api/ route in-process without a listening port."""
    context = prepare_command_context(ctx, use_cache_lease=True)
    if context.as_json and fmt == "yaml":
        ctx.fail("--json conflicts with --format yaml")
    if event_log:
        if is_option_explicit(ctx, "root"):
            ctx.fail("--event-log names the root directory; do not pass -C/--root beside it")
        from metabrowser.cli.event_log_cli import event_log_directory

        target_root = str(event_log_directory())
    else:
        target_root = root

    if context.as_json or fmt == "json":
        api_fmt, api_headers = "json", False
    elif fmt == "yaml":
        api_fmt, api_headers = "yaml", False
    else:
        api_fmt, api_headers = "json", True

    classified = classify_target(ctx, target_root, param_name="root")
    if isinstance(classified, Path):
        refuse_checkout_on_folder(checkout)
        open_folder_on(ref)
        from metabrowser.cli.api_cli import run_api

        run_api(
            classified,
            route=route,
            fmt=api_fmt,
            headers=api_headers,
            data=data,
            plugins_dir=plugins_dir,
            log_level=context.log_level,
            index_timeout_s=index_timeout,
            untrusted=untrusted,
            no_active_content=no_active_content,
            allow_edits=allow_edits,
        )
        return

    refuse_ref_on_source(ref)
    if allow_edits:
        from metabrowser.errors import CLIError

        raise CLIError(
            "--allow-edits is not available on an acquired Git source; "
            "acquired content always runs under the untrusted profile"
        )
    from metabrowser.cli.acquire_cli import is_cache_inspect_route, run_api_after_acquire

    if is_cache_inspect_route(route):
        run_api_after_acquire(
            classified,
            route=route,
            fmt=api_fmt,
            headers=api_headers,
            data=data,
            plugins_dir=plugins_dir,
            log_level=context.log_level,
            index_timeout_s=index_timeout,
            untrusted=True,
            no_active_content=no_active_content,
            allow_edits=False,
            checkout=checkout,
        )
        return

    from metabrowser.cli.git_pin_cli import run_pin_api

    run_pin_api(
        classified,
        route=route,
        fmt=api_fmt,
        headers=api_headers,
        data=data,
        plugins_dir=plugins_dir,
        log_level=context.log_level,
        index_timeout_s=index_timeout,
        no_active_content=no_active_content,
        allow_edits=allow_edits,
        checkout=checkout,
    )


def build_api_command() -> Any:
    app = typer.Typer(rich_markup_mode=None, add_completion=False)
    app.command(name="api", cls=MetabCommand)(_api_action)
    cmd = typer.main.get_command(app)
    return attach_global_options(cmd)
