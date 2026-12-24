"""`metab diff`: compute a File Diff Format change set, patch hunks, or apply check."""

from __future__ import annotations

from typing import Any

import typer

from metabrowser.cli.core.help import MetabCommand
from metabrowser.cli.core.options import attach_global_options, prepare_command_context
from metabrowser.cli.core.target import require_local_target


def _diff_action(
    ctx: typer.Context,
    spec: str = typer.Argument(
        ...,
        metavar="SPEC",
        help="Comparison spec: `BASE..TARGET`, `BASE...TARGET`, a revision, or a `.patch`/`.diff` file.",
    ),
    root: str = typer.Option(
        ".",
        "-C",
        "--root",
        metavar="<dir>",
        help="Repository or directory containing SPEC (default: `.`).",
    ),
    patch: str | None = typer.Option(
        None,
        "--patch",
        metavar="<path>",
        help="Print one changed file's unified hunks from the comparison.",
        show_default=False,
    ),
    check: bool = typer.Option(
        False,
        "--check",
        help="Run the apply oracle: rebuild the target tree from the diff and compare hashes.",
    ),
) -> None:
    """Compute a change set, patch hunks, or apply check."""
    context = prepare_command_context(ctx)
    if patch is not None and check:
        ctx.fail("--patch and --check are mutually exclusive")
    if context.as_json and (patch is not None or check):
        ctx.fail("--json is not valid with --patch or --check")

    root_path = require_local_target(ctx, root, command_label="diff", param_name="root")
    from metabrowser.cli.diff_cli import run_diff

    run_diff(
        root_path,
        spec=spec,
        fmt="json" if context.as_json else "text",
        patch_path=patch,
        check=check,
        raise_cli_error=True,
        check_flag="--check",
    )


def build_diff_command() -> Any:
    app = typer.Typer(rich_markup_mode=None, add_completion=False)
    app.command(name="diff", cls=MetabCommand)(_diff_action)
    cmd = typer.main.get_command(app)
    return attach_global_options(cmd)
