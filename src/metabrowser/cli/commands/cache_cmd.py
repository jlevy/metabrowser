"""`metab cache`: inspect and clean Metabrowser's repository mirror cache."""

from __future__ import annotations

from typing import Any

import typer

from metabrowser.cli.core.options import (
    build_resource_group,
    is_option_explicit,
    prepare_command_context,
)
from metabrowser.cli.core.output import OutputManager


def _validate_min_size_option(value: str) -> str:
    if not value:
        return ""
    from metabrowser.cli.walk_cli import validate_min_size

    return validate_min_size(value)


def _cache_list(
    ctx: typer.Context,
    older_than: str | None = typer.Option(
        None,
        "--older-than",
        metavar="<days>",
        help="Select entries last used more than this many days ago (e.g. `30d`).",
        show_default=False,
    ),
    min_size: str = typer.Option(
        "",
        "--min-size",
        metavar="<size>",
        callback=_validate_min_size_option,
        help="Select entries at least this large (bytes or k/m/g suffix, e.g. `100m`).",
        show_default=False,
    ),
) -> None:
    """Inspect repository cache entries, allocated sizes, and recorded activity."""
    context = prepare_command_context(ctx, use_cache_lease=True)
    from metabrowser.cli.cache_cli import run_cache_command

    run_cache_command(
        ctx,
        clean=False,
        older_than=older_than,
        min_size=min_size if is_option_explicit(ctx, "min_size") else None,
        sources=(),
        stores=(),
        all_entries=False,
        apply=False,
        admit_legacy=False,
        output=OutputManager(context),
    )


def _cache_clean(
    ctx: typer.Context,
    older_than: str | None = typer.Option(
        None,
        "--older-than",
        metavar="<days>",
        help="Select entries last used more than this many days ago (e.g. `30d`).",
        show_default=False,
    ),
    min_size: str = typer.Option(
        "",
        "--min-size",
        metavar="<size>",
        callback=_validate_min_size_option,
        help="Select entries at least this large (bytes or k/m/g suffix, e.g. `100m`).",
        show_default=False,
    ),
    source: list[str] = typer.Option(
        [],
        "--source",
        metavar="<slug>",
        help="Select an exact cache source slug from `metab cache list`. Repeatable.",
    ),
    store: list[str] = typer.Option(
        [],
        "--store",
        metavar="<key>",
        help="Select an exact Git store key from `metab cache list`. Repeatable.",
    ),
    all_entries: bool = typer.Option(
        False,
        "--all",
        help="Select every managed cache payload.",
    ),
    fonts_only: bool = typer.Option(
        False,
        "--fonts",
        help="Select downloaded font binaries and keep editable fontsets.",
    ),
    apply: bool = typer.Option(
        False,
        "--apply",
        help="Permanently remove the selected payloads from an idle cache.",
    ),
    admit_legacy: bool = typer.Option(
        False,
        "--admit-legacy",
        help="Allow whole-cache cleanup on a recognized older layout after stopping old clients.",
    ),
) -> None:
    """Preview repository cache removals; pass --apply to delete them."""
    context = prepare_command_context(ctx, use_cache_lease=True)
    from metabrowser.cli.cache_cli import run_cache_command

    run_cache_command(
        ctx,
        clean=True,
        older_than=older_than,
        min_size=min_size if is_option_explicit(ctx, "min_size") else None,
        sources=source,
        stores=store,
        all_entries=all_entries,
        fonts_only=fonts_only,
        apply=apply,
        admit_legacy=admit_legacy,
        output=OutputManager(context),
    )


def build_cache_command() -> Any:
    return build_resource_group(
        "cache",
        help="Manage the repository cache (list, clean).",
        subcommands=(
            ("list", _cache_list, True),
            ("clean", _cache_clean, True),
        ),
    )
