"""`metab cache`: inspect and clean Metabrowser's repository mirror cache."""

from __future__ import annotations

from typing import Any

import typer

from metabrowser.cli.core.help import MetabCommand, MetabGroup
from metabrowser.cli.core.options import attach_global_options, prepare_command_context


def _is_explicit(ctx: typer.Context, param_name: str) -> bool:
    source = ctx.get_parameter_source(param_name)
    return source is not None and source.name == "COMMANDLINE"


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
        help="Select entries at least this large (bytes or k/m/g suffix, e.g. `100m`).",
        show_default=False,
    ),
) -> None:
    """Inspect repository cache entries, allocated sizes, and recorded activity."""
    context = prepare_command_context(ctx, use_cache_lease=True)
    from metabrowser.cli.cache_cli import run_cache_command
    from metabrowser.cli.walk_cli import validate_min_size

    if _is_explicit(ctx, "min_size"):
        min_size = validate_min_size(min_size)
    run_cache_command(
        ctx,
        clean=False,
        older_than=older_than,
        min_size=min_size if _is_explicit(ctx, "min_size") else None,
        sources=(),
        stores=(),
        all_entries=False,
        apply=False,
        admit_legacy=False,
        as_json=context.as_json,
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
    from metabrowser.cli.walk_cli import validate_min_size

    if _is_explicit(ctx, "min_size"):
        min_size = validate_min_size(min_size)
    run_cache_command(
        ctx,
        clean=True,
        older_than=older_than,
        min_size=min_size if _is_explicit(ctx, "min_size") else None,
        sources=source,
        stores=store,
        all_entries=all_entries,
        apply=apply,
        admit_legacy=admit_legacy,
        as_json=context.as_json,
    )


def build_cache_command() -> Any:
    group = MetabGroup(
        name="cache",
        help="Manage the repository cache (list, clean).",
        no_args_is_help=True,
    )
    for name, fn in (("list", _cache_list), ("clean", _cache_clean)):
        sub_app = typer.Typer(rich_markup_mode=None, add_completion=False)
        sub_app.command(name=name, cls=MetabCommand)(fn)
        group.add_command(attach_global_options(typer.main.get_command(sub_app)), name=name)
    return group
