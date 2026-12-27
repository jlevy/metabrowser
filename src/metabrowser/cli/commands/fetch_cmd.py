"""`metab fetch`: acquire or refresh a Git/GitHub source into the repository cache."""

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
from metabrowser.cli.core.target import classify_target
from metabrowser.errors import CLIError


def _fetch_action(
    ctx: typer.Context,
    url: str = typer.Argument(
        ...,
        metavar="URL",
        help="Git clone URL (`https://`, `file://`) or GitHub web URL to acquire.",
    ),
    checkout: Path | None = typer.Option(
        None,
        "--checkout",
        metavar="<path>",
        help="Borrow Git objects from this local checkout instead of cloning.",
        show_default=False,
    ),
    offline: bool = offline_option(
        help="Refused: `metab fetch` acquires or refreshes a source from its origin."
    ),
) -> None:
    """Clone or refresh a Git/GitHub source into the cache."""
    if offline:
        raise CLIError(
            "--offline is not valid with `metab fetch`, which acquires or refreshes a "
            "source from its origin"
        )
    from metabrowser.connectivity import OFFLINE_ENV, is_offline_env

    if is_offline_env():
        raise CLIError(f"{OFFLINE_ENV} is set; `metab fetch` requires access to the origin")
    context = prepare_command_context(ctx, use_cache_lease=True)
    classified = classify_target(ctx, url, param_name="url")
    if isinstance(classified, Path):
        raise CLIError(
            "URL is a local path; `metab fetch` acquires a file:// or https:// Git source"
        )

    if not context.is_structured:
        from metabrowser.cli.acquire_cli import run_no_serve

        run_no_serve(classified, log_level=context.log_level, checkout=checkout)
        return

    from metabrowser.cache.lender import show_path
    from metabrowser.cli.acquire_cli import acquire_published_source
    from metabrowser.cli.common import apply_log_level
    from metabrowser.cli.hangup import run_cancelling_on_hangup
    from metabrowser.cli.selection import open_pull_for_cli, resolve_and_check_for_cli

    apply_log_level(context.log_level)
    published = acquire_published_source(classified, announce_hit=True, checkout=checkout)
    payload: dict[str, Any] = {
        "acquired": published.source.normalized,
        "slug": published.slug,
        "store": published.store_id,
        "revision": published.default_revision,
        "borrows": None if published.lender is None else show_path(published.lender.checkout),
    }
    if classified.selection is not None:
        selection = classified.selection
        pull = None
        if selection.pull_request is not None:
            pull = run_cancelling_on_hangup(
                open_pull_for_cli(
                    published,
                    selection.pull_request,
                    fetch="always",
                    anchor=selection.pull_file,
                )
            )
        resolved = run_cancelling_on_hangup(
            resolve_and_check_for_cli(published, selection, pull=pull)
        )
        from metabrowser.git.tree_source import GitPath

        payload["selection"] = {
            "kind": selection.kind,
            "pin": resolved.commit,
            "path": GitPath(resolved.path).display() if resolved.path else None,
            "pull_request": selection.pull_request,
            "issue": selection.issue,
            "comment_anchor": selection.comment_anchor or None,
        }
    OutputManager(context).structured_data(payload)


def build_fetch_command() -> Any:
    app = typer.Typer(rich_markup_mode=None, add_completion=False)
    app.command(name="fetch", cls=MetabCommand)(_fetch_action)
    cmd = typer.main.get_command(app)
    return attach_global_options(cmd)
