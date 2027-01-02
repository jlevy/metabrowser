"""`metab check`: run the in-process navigation API smoke check against a target."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import typer

from metabrowser.cli.core.help import MetabCommand
from metabrowser.cli.core.options import (
    DEFAULT_INDEX_TIMEOUT_S,
    attach_global_options,
    offline_option,
    prepare_command_context,
)
from metabrowser.cli.core.target import (
    classify_target,
    open_folder_on,
    refuse_checkout_on_folder,
    refuse_ref_on_source,
    resolve_target_or_event_log,
)


def _check_action(
    ctx: typer.Context,
    target: str | None = typer.Argument(
        None,
        metavar="TARGET",
        help="Directory or Git/GitHub URL to check (e.g. `.`).",
        show_default=False,
    ),
    ref: str | None = typer.Option(
        None,
        "--ref",
        metavar="<name>",
        help="Check a local checkout read-only on this branch, tag, or commit ID.",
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
        help="Check Metabrowser's own event log directory instead of a path.",
    ),
    index_timeout: float = typer.Option(
        DEFAULT_INDEX_TIMEOUT_S,
        "--index-timeout",
        min=0.1,
        metavar="<seconds>",
        help="Maximum seconds to wait for inventory indexing.",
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
    """Run the in-process navigation API smoke check without a browser."""
    context = prepare_command_context(
        ctx, allow_format=False, use_cache_lease=True, offline=offline
    )
    resolved_target, _log_dir = resolve_target_or_event_log(
        ctx, target, event_log=event_log, command_name="check"
    )
    classified = classify_target(ctx, resolved_target)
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
        from metabrowser.cli.check_api import run_api_check

        run_api_check(
            classified,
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
    from metabrowser.cli.git_pin_cli import run_pin_api_check

    run_pin_api_check(
        classified,
        plugins_dir=plugins_dir,
        log_level=context.log_level,
        index_timeout_s=index_timeout,
        no_active_content=no_active_content,
        allow_edits=allow_edits,
        checkout=checkout,
    )


def build_check_command() -> Any:
    app = typer.Typer(rich_markup_mode=None, add_completion=False)
    app.command(name="check", cls=MetabCommand)(_check_action)
    cmd = typer.main.get_command(app)
    return attach_global_options(cmd, allow_format=False)
