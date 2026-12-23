"""`metab remote`: serve a remote directory through an SSH or GCP tunnel."""

from __future__ import annotations

from typing import Any

import typer

from metabrowser.cli.core.help import MetabCommand
from metabrowser.cli.core.options import (
    DEFAULT_GCP_ZONE,
    DEFAULT_SERVE_PORT,
    attach_global_options,
    prepare_command_context,
)
from metabrowser.server_utils import MAX_TCP_PORT


def _is_explicit(ctx: typer.Context, param_name: str) -> bool:
    source = ctx.get_parameter_source(param_name)
    return source is not None and source.name == "COMMANDLINE"


def _split_host_path(ctx: typer.Context, host: str, path: str | None) -> tuple[str, str]:
    if path is not None:
        return host, path
    if ":" in host:
        remote_host, remote_path = host.split(":", 1)
        if remote_host and remote_path:
            return remote_host, remote_path
    ctx.fail(
        "Missing remote directory PATH. Pass `metab remote <host> <path>` or "
        "`metab remote <host>:<path>`."
    )


def _remote_action(
    ctx: typer.Context,
    host: str = typer.Argument(
        ...,
        metavar="HOST",
        help="SSH host name (or `HOST:PATH` shorthand).",
    ),
    path: str | None = typer.Argument(
        None,
        metavar="PATH",
        help="Remote directory to serve (optional when passed as `HOST:PATH`).",
        show_default=False,
    ),
    port: int = typer.Option(
        DEFAULT_SERVE_PORT,
        "--port",
        min=1,
        max=MAX_TCP_PORT,
        metavar="<port>",
        help="Starting port for local and remote port search (walks upward).",
    ),
    no_open: bool = typer.Option(
        False,
        "--no-open",
        help="Open the tunnel without auto-opening a browser.",
    ),
    ssh_options: str = typer.Option(
        "",
        "--ssh-options",
        metavar="<flags>",
        help="Extra flags passed to ssh (e.g. '-i ~/.ssh/mykey').",
        show_default=False,
    ),
    gcp: bool = typer.Option(
        False,
        "--gcp",
        help="Connect via `gcloud compute ssh` instead of plain `ssh`.",
    ),
    zone: str = typer.Option(
        DEFAULT_GCP_ZONE,
        "--zone",
        metavar="<zone>",
        help="GCP Compute Engine zone (requires --gcp).",
    ),
    project: str = typer.Option(
        "",
        "--project",
        metavar="<id>",
        help="GCP project ID (requires --gcp; env: METABROWSER_GCP_PROJECT).",
        show_default=False,
    ),
) -> None:
    """Serve a remote directory through an SSH or GCP tunnel."""
    prepare_command_context(ctx)
    if not gcp:
        if _is_explicit(ctx, "zone"):
            ctx.fail("--zone requires --gcp")
        if _is_explicit(ctx, "project"):
            ctx.fail("--project requires --gcp")
    elif _is_explicit(ctx, "ssh_options"):
        ctx.fail("--ssh-options is not used with --gcp")

    remote_host, remote_path = _split_host_path(ctx, host, path)
    from metabrowser.cli.remote import run_remote

    run_remote(
        remote_host,
        path=remote_path,
        base_port=port,
        no_open=no_open,
        ssh_options=ssh_options,
        gcp=gcp,
        zone=zone,
        project=project,
    )


def build_remote_command() -> Any:
    app = typer.Typer(rich_markup_mode=None, add_completion=False)
    app.command(name="remote", cls=MetabCommand)(_remote_action)
    cmd = typer.main.get_command(app)
    return attach_global_options(cmd)
