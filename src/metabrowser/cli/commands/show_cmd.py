"""`metab show`: inspect route, object identity, kind, views, and model for one selection."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import typer

from metabrowser.cli.core.help import MetabCommand
from metabrowser.cli.core.options import (
    DEFAULT_INDEX_TIMEOUT_S,
    attach_global_options,
    prepare_command_context,
)
from metabrowser.cli.core.target import (
    classify_target,
    is_plain_local_root,
    names_existing_path,
    open_folder_on,
    refuse_checkout_on_folder,
    refuse_ref_on_source,
    root_in_full,
)


def _is_explicit(ctx: typer.Context, param_name: str) -> bool:
    source = ctx.get_parameter_source(param_name)
    return source is not None and source.name == "COMMANDLINE"


def _url_default_selection(source: Any) -> str:
    """Derive the selection path implied by a GitHub/Git source URL."""
    selection = source.selection
    if selection is None:
        return "."
    if selection.pull_request is not None:
        number = selection.pull_request
        tab = selection.pull_tab
        if tab in ("files", "changes"):
            return f"/pull/{number}/files"
        if tab == "checks":
            return f"/pull/{number}/checks"
        return f"/pull/{number}"
    if selection.kind == "commit" and selection.ref:
        return f"/commit/{selection.ref}"
    if selection.path:
        return str(selection.path)
    return "."


def _show_action(
    ctx: typer.Context,
    selection: str = typer.Argument(
        ...,
        metavar="SELECTION",
        help="Path, browser route (e.g. `/commit/HEAD/README.md`), or GitHub URL to inspect.",
    ),
    root: str = typer.Option(
        ".",
        "-C",
        "--root",
        metavar="<target>",
        help="Root directory or Git/GitHub URL to inspect within (default: `.`).",
    ),
    ref: str | None = typer.Option(
        None,
        "--ref",
        metavar="<name>",
        help="Inspect a local checkout read-only on this branch, tag, or commit ID.",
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
        help="Inspect within Metabrowser's own event log directory.",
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
    """Show route, kind, views, and model for one selection."""
    context = prepare_command_context(ctx, use_cache_lease=True)
    explicit_root = _is_explicit(ctx, "root")
    if event_log:
        if explicit_root:
            ctx.fail("--event-log names the root directory; do not pass -C/--root beside it")
        from metabrowser.cli.event_log_cli import event_log_directory

        target_root = str(event_log_directory())
        target_selection = selection
    elif not explicit_root:
        expanded = root_in_full(selection)
        if not (is_plain_local_root(expanded) or names_existing_path(expanded)):
            classified_sel = classify_target(ctx, selection, param_name="selection")
            if not isinstance(classified_sel, Path):
                target_root = selection
                target_selection = _url_default_selection(classified_sel)
            else:
                target_root = root
                target_selection = selection
        else:
            target_root = root
            target_selection = selection
    else:
        expanded = root_in_full(selection)
        if not (is_plain_local_root(expanded) or names_existing_path(expanded)):
            classified_sel = classify_target(ctx, selection, param_name="selection")
            if not isinstance(classified_sel, Path):
                ctx.fail(
                    "SELECTION is a Git/GitHub URL that already names its repository; "
                    "do not pass -C/--root beside it"
                )
        target_root = root
        target_selection = selection

    fmt = "json" if context.as_json else "text"
    classified = classify_target(ctx, target_root, param_name="root")
    if isinstance(classified, Path):
        refuse_checkout_on_folder(checkout)
        open_folder_on(ref)
        from metabrowser.cli.show_cli import run_show

        run_show(
            classified,
            path=target_selection,
            fmt=fmt,
            plugins_dir=plugins_dir,
            log_level=context.log_level,
            index_timeout_s=index_timeout,
            untrusted=untrusted,
            no_active_content=no_active_content,
            allow_edits=allow_edits,
            revision=ref is not None,
        )
        return

    refuse_ref_on_source(ref)
    from metabrowser.cli.git_pin_cli import run_show_after_acquire

    run_show_after_acquire(
        classified,
        path=target_selection,
        fmt=fmt,
        plugins_dir=plugins_dir,
        log_level=context.log_level,
        index_timeout_s=index_timeout,
        no_active_content=no_active_content,
        allow_edits=allow_edits,
        checkout=checkout,
    )


def build_show_command() -> Any:
    app = typer.Typer(rich_markup_mode=None, add_completion=False)
    app.command(name="show", cls=MetabCommand)(_show_action)
    cmd = typer.main.get_command(app)
    return attach_global_options(cmd)
