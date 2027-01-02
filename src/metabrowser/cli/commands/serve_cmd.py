"""`metab serve`: serve a folder, file, or Git/GitHub source on a local HTTP server."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import typer

from metabrowser.cli.core.help import MetabCommand
from metabrowser.cli.core.options import (
    DEFAULT_BIND_HOST,
    DEFAULT_SERVE_PORT,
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
from metabrowser.server_utils import MAX_TCP_PORT


def _serve_action(
    ctx: typer.Context,
    target: str | None = typer.Argument(
        None,
        metavar="TARGET",
        help="Directory, file, or Git/GitHub URL to serve (e.g. `.` or a PR URL).",
        show_default=False,
    ),
    path: str = typer.Option(
        "",
        "--path",
        metavar="<relpath>",
        help="Relative path within TARGET to select on launch.",
        show_default=False,
    ),
    port: int = typer.Option(
        DEFAULT_SERVE_PORT,
        "--port",
        min=1,
        max=MAX_TCP_PORT,
        metavar="<port>",
        help="First TCP port to try (walks upward if occupied).",
    ),
    host: str = typer.Option(
        DEFAULT_BIND_HOST,
        "--host",
        metavar="<addr>",
        help="Host address to bind (default: loopback).",
    ),
    no_open: bool = typer.Option(
        False,
        "--no-open",
        help="Start serving without auto-opening a browser.",
    ),
    exit_on_eof: bool = typer.Option(
        False,
        "--exit-on-eof",
        help="Stop serving when stdin closes (used by desktop app supervision).",
    ),
    ref: str | None = typer.Option(
        None,
        "--ref",
        metavar="<name>",
        help="Open a local checkout read-only on this branch, tag, or commit ID.",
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
        help="Serve Metabrowser's own event log directory at its newest segment.",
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
    """Serve a target on a local HTTP server until stopped."""
    context = prepare_command_context(
        ctx, allow_format=False, use_cache_lease=True, offline=offline
    )
    resolved_target, log_dir = resolve_target_or_event_log(
        ctx, target, event_log=event_log, command_name="serve"
    )
    if log_dir is not None and not path:
        from metabrowser.cli.event_log_cli import newest_segment

        path = newest_segment(log_dir)

    if exit_on_eof:
        from metabrowser.cli.stdin_lifeline import stop_when_stdin_closes

        stop_when_stdin_closes()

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
        from metabrowser.cli.serve import run_serve

        run_serve(
            classified,
            path=path,
            port=port,
            host=host,
            no_open=no_open,
            local_client=exit_on_eof,
            plugins_dir=plugins_dir,
            startup_backends=startup_backends,
            log_level=context.log_level,
            untrusted=untrusted,
            no_active_content=no_active_content,
            allow_edits=allow_edits,
        )
        return

    if backend or backend_token_env or backend_token_file:
        from metabrowser.errors import CLIError

        raise CLIError("--backend is only supported for trusted local folder worktrees")
    refuse_ref_on_source(ref)
    from metabrowser.cli.git_pin_cli import run_serve_pin

    run_serve_pin(
        classified,
        path=path,
        port=port,
        host=host,
        no_open=no_open,
        local_client=exit_on_eof,
        plugins_dir=plugins_dir,
        log_level=context.log_level,
        no_active_content=no_active_content,
        allow_edits=allow_edits,
        checkout=checkout,
    )


def build_serve_command() -> Any:
    app = typer.Typer(rich_markup_mode=None, add_completion=False)
    app.command(name="serve", cls=MetabCommand)(_serve_action)
    cmd = typer.main.get_command(app)
    return attach_global_options(cmd, allow_format=False)
