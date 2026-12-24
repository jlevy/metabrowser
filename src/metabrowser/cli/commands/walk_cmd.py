"""`metab walk`: walk a local directory with the inventory walker and dump the result."""

from __future__ import annotations

from typing import Any

import typer

from metabrowser.cli.core.help import MetabCommand
from metabrowser.cli.core.options import (
    DEFAULT_WALK_MAX_DEPTH,
    attach_global_options,
    is_option_explicit,
    prepare_command_context,
)
from metabrowser.cli.core.target import require_local_target, resolve_target_or_event_log


def _validate_format_option(value: str | None) -> str | None:
    if value is None:
        return None
    from metabrowser.cli.walk_cli import validate_format

    return validate_format(value)


def _validate_detail_option(value: str) -> str:
    from metabrowser.cli.walk_cli import validate_detail

    return validate_detail(value)


def _validate_age_option(value: str) -> str:
    if not value:
        return ""
    from metabrowser.cli.walk_cli import validate_age

    return validate_age(value)


def _validate_min_size_option(value: str) -> str:
    if not value:
        return ""
    from metabrowser.cli.walk_cli import validate_min_size

    return validate_min_size(value)


def _walk_action(
    ctx: typer.Context,
    target: str | None = typer.Argument(
        None,
        metavar="TARGET",
        help="Local directory to walk (e.g. `.` or `./notes`).",
        show_default=False,
    ),
    path: str = typer.Option(
        "",
        "--path",
        metavar="<subtree>",
        help="Subtree for a JSON/YAML all-at-once tree envelope.",
        show_default=False,
    ),
    fmt: str | None = typer.Option(
        None,
        "--format",
        metavar="<fmt>",
        callback=_validate_format_option,
        help="Output format: text, json, or yaml (default: text; `--json` selects json).",
        show_default=False,
    ),
    stream: bool = typer.Option(
        False,
        "--stream/--all-at-once",
        help="Emit one walker record per line (json->JSONL, yaml->doc stream) instead of one envelope.",
    ),
    detail: str = typer.Option(
        "all",
        "--detail",
        metavar="<level>",
        callback=_validate_detail_option,
        help="Text-report detail level: summary, dirs, or all (text format only).",
    ),
    max_depth: int = typer.Option(
        DEFAULT_WALK_MAX_DEPTH,
        "--max-depth",
        min=0,
        metavar="<n>",
        help="Maximum walk depth.",
    ),
    max_files: int | None = typer.Option(
        None,
        "--max-files",
        min=1,
        metavar="<n>",
        help="Max files before truncation for this walk (default: inventory_max_files setting).",
        show_default=False,
    ),
    filter_type: list[str] = typer.Option(
        [],
        "--type",
        metavar="<token>",
        help="Keep only files matching extension (.md) or filename (README). Repeatable.",
    ),
    filter_age: str = typer.Option(
        "",
        "--age",
        metavar="<window>",
        callback=_validate_age_option,
        help="Keep only files modified within a window: live, 1h, 24h, 7d, 30d.",
        show_default=False,
    ),
    filter_min_size: str = typer.Option(
        "",
        "--min-size",
        metavar="<size>",
        callback=_validate_min_size_option,
        help="Keep only files at least this large (bytes or k/m/g suffix, e.g. 10m).",
        show_default=False,
    ),
    filter_ignored: bool = typer.Option(
        True,
        "--ignored/--no-ignored",
        help="Include gitignored entries in the result.",
    ),
    event_log: bool = typer.Option(
        False,
        "--event-log",
        help="Walk Metabrowser's own event log directory instead of a path.",
    ),
) -> None:
    """Walk a local directory inventory (text, JSON, YAML)."""
    context = prepare_command_context(ctx)
    resolved_target, _log_dir = resolve_target_or_event_log(
        ctx, target, event_log=event_log, command_name="walk"
    )
    from metabrowser.cli.walk_cli import run_walk

    if context.as_json:
        if fmt is not None and fmt != "json":
            ctx.fail(f"--json conflicts with --format {fmt}")
        effective_fmt = "json"
    else:
        effective_fmt = fmt if fmt is not None else "text"

    if effective_fmt != "text" and is_option_explicit(ctx, "detail"):
        ctx.fail("--detail is only valid with text output")
    if effective_fmt == "text" and is_option_explicit(ctx, "stream") and stream:
        ctx.fail("--stream requires --json or --format json|yaml")

    root_path = require_local_target(ctx, resolved_target, command_label="walk")
    if max_files is None:
        from metabrowser.user_settings import inventory_max_files

        max_files = inventory_max_files()
    run_walk(
        root_path,
        fmt=effective_fmt,
        stream=stream,
        subpath=path,
        detail=detail,
        max_depth=max_depth,
        max_files=max_files,
        log_level=context.log_level,
        types=tuple(filter_type),
        age=filter_age,
        min_size=filter_min_size,
        include_ignored=filter_ignored,
    )


def build_walk_command() -> Any:
    app = typer.Typer(rich_markup_mode=None, add_completion=False)
    app.command(name="walk", cls=MetabCommand)(_walk_action)
    cmd = typer.main.get_command(app)
    return attach_global_options(cmd)
