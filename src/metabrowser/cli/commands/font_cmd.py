"""`metab font`: inspect, download, validate, export, and clean configurable fontsets."""

from __future__ import annotations

from typing import Any

import typer

from metabrowser.cli.core.options import build_resource_group, prepare_command_context
from metabrowser.cli.core.output import OutputManager


def _font_list(ctx: typer.Context) -> None:
    """List curated built-in and custom installed fontsets with cache status."""
    context = prepare_command_context(ctx)
    from metabrowser.cli.fonts import list_fontsets

    list_fontsets(output=OutputManager(context))


def _font_show(
    ctx: typer.Context,
    fontset_id: str = typer.Argument(
        ...,
        metavar="ID",
        help="Fontset id (e.g. kpress, public, hanken, hyperlegible, noto, plex).",
    ),
) -> None:
    """Show roles, weights, cache status, and editable YAML path for one fontset."""
    context = prepare_command_context(ctx)
    from metabrowser.cli.fonts import show_fontset

    show_fontset(fontset_id, output=OutputManager(context))


def _font_pull(
    ctx: typer.Context,
    target: str | None = typer.Argument(
        None,
        metavar="[ID_OR_FILE]",
        help="Fontset id (e.g. kpress, public, hanken, hyperlegible, noto, plex) or path to a .fontset.yml/.json file.",
    ),
    pull_all: bool = typer.Option(
        False,
        "--all",
        help="Pull all curated built-in and installed custom fontsets.",
    ),
    builtins_only: bool = typer.Option(
        False,
        "--builtins-only",
        help="With --all, skip custom fontsets and locally edited built-ins.",
    ),
    force: bool = typer.Option(
        False,
        "--force",
        help="Re-download .woff2 blobs even when the local manifest is up to date.",
    ),
    reset: bool = typer.Option(
        False,
        "--reset",
        help="Reset an edited built-in fontset YAML in cache back to packaged defaults.",
    ),
) -> None:
    """Download fontset .woff2 binaries into the local cache."""
    context = prepare_command_context(ctx)
    from metabrowser.cli.fonts import pull_fontsets

    pull_fontsets(
        ctx,
        target=target,
        pull_all=pull_all,
        builtins_only=builtins_only,
        force=force,
        reset=reset,
        output=OutputManager(context),
    )


def _font_validate(
    ctx: typer.Context,
    target: str = typer.Argument(
        ...,
        metavar="ID_OR_FILE",
        help="Path to a .fontset.yml/.json file or an installed fontset id.",
    ),
) -> None:
    """Validate a fontset YAML/JSON document against the Fontset/v1 schema."""
    context = prepare_command_context(ctx)
    from metabrowser.cli.fonts import validate_fontset_command

    validate_fontset_command(target, output=OutputManager(context))


def _font_export(ctx: typer.Context) -> None:
    """Export curated built-in fontset definitions as deterministic JSON (or YAML)."""
    context = prepare_command_context(ctx)
    if context.has_explicit_format() and context.output_format == "text":
        ctx.fail("--format text is not supported by `metab font export` (use json or yaml)")
    if not context.has_explicit_format():
        context.output_format = "json"
    from metabrowser.cli.fonts import export_fontsets

    export_fontsets(output=OutputManager(context))


def _font_remove(
    ctx: typer.Context,
    fontset_id: str = typer.Argument(..., metavar="ID", help="Fontset id to remove from cache."),
) -> None:
    """Remove a fontset's cached blobs, manifest, and editable YAML override."""
    context = prepare_command_context(ctx)
    from metabrowser.cli.fonts import remove_fontset_command

    remove_fontset_command(fontset_id, output=OutputManager(context))


def build_font_command() -> Any:
    return build_resource_group(
        "font",
        help="Manage font themes and local font cache (list, show, pull, validate, export, remove).",
        subcommands=(
            ("list", _font_list, True),
            ("show", _font_show, True),
            ("pull", _font_pull, True),
            ("validate", _font_validate, True),
            ("export", _font_export, True),
            ("remove", _font_remove, True),
        ),
    )
