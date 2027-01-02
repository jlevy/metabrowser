"""`metab show`: inspect route, object identity, kind, views, and model for one selection."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import typer

from metabrowser.cli.core.help import MetabCommand
from metabrowser.cli.core.options import (
    DEFAULT_INDEX_TIMEOUT_S,
    attach_global_options,
    is_option_explicit,
    offline_option,
    prepare_command_context,
)
from metabrowser.cli.core.target import (
    EXPLICIT_URL_RE,
    classify_target,
    open_folder_on,
    refuse_checkout_on_folder,
    refuse_ref_on_source,
    selection_as_git_source,
)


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
    backend: list[str] | None = typer.Option(
        None,
        "--backend",
        metavar="<id>=<url>",
        help="Attach an external mb-backend/v1 server on loopback (repeatable).",
        show_default=False,
    ),
    backend_token_env: list[str] | None = typer.Option(
        None,
        "--backend-token-env",
        metavar="[<id>=]<var>",
        help="Environment variable holding a --backend bearer token (repeatable).",
        show_default=False,
    ),
    backend_token_file: list[str] | None = typer.Option(
        None,
        "--backend-token-file",
        metavar="[<id>=]<path>",
        help="Owner-only (0600) file holding a --backend bearer token (repeatable).",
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
    offline: bool = offline_option(),
) -> None:
    """Show route, kind, views, and model for one selection."""
    context = prepare_command_context(ctx, use_cache_lease=True, offline=offline)
    explicit_root = is_option_explicit(ctx, "root")
    fmt = context.output_format

    if event_log:
        if explicit_root:
            ctx.fail("--event-log names the root directory; do not pass -C/--root beside it")
        if EXPLICIT_URL_RE.match(selection) is not None or (
            selection_as_git_source(selection, reject_invalid_explicit_url=False) is not None
        ):
            ctx.fail(
                "SELECTION is a Git/GitHub URL that already names its repository; "
                "do not pass --event-log beside it"
            )
        from metabrowser.cli.event_log_cli import event_log_directory

        classified: Any = event_log_directory()
        target_selection: str | None = selection
    elif not explicit_root:
        url_source = selection_as_git_source(selection)
        if url_source is not None:
            classified = url_source
            target_selection = None
        else:
            classified = classify_target(ctx, root, param_name="root")
            target_selection = selection
    else:
        classified = classify_target(ctx, root, param_name="root")
        local_base = classified if isinstance(classified, Path) else None
        if EXPLICIT_URL_RE.match(selection) is not None or (
            selection_as_git_source(
                selection, local_base=local_base, reject_invalid_explicit_url=False
            )
            is not None
        ):
            ctx.fail(
                "SELECTION is a Git/GitHub URL that already names its repository; "
                "do not pass -C/--root beside it"
            )
        target_selection = selection

    if isinstance(classified, Path):
        if (backend or backend_token_env or backend_token_file) and (
            ref is not None or untrusted or no_active_content
        ):
            from metabrowser.errors import CLIError

            raise CLIError(
                "--backend is only supported for trusted local folder worktrees "
                "(not --ref, --untrusted, or --no-active-content)"
            )
        from metabrowser.backends.cli_specs import resolve_startup_backends

        startup_backends = resolve_startup_backends(
            backend,
            token_envs=backend_token_env,
            token_files=backend_token_file,
        )
        refuse_checkout_on_folder(checkout)
        open_folder_on(ref)
        from metabrowser.cli.show_cli import run_show

        run_show(
            classified,
            path=target_selection or ".",
            fmt=fmt,
            plugins_dir=plugins_dir,
            startup_backends=startup_backends,
            log_level=context.log_level,
            index_timeout_s=index_timeout,
            untrusted=untrusted,
            no_active_content=no_active_content,
            allow_edits=allow_edits,
            revision=ref is not None,
        )
        return

    if backend or backend_token_env or backend_token_file:
        from metabrowser.errors import CLIError

        raise CLIError("--backend is only supported for trusted local folder worktrees")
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
