"""`metab remote`: serve a remote directory through an SSH or GCP tunnel."""

from __future__ import annotations

import ipaddress
import shlex
from typing import Any

import typer

from metabrowser.cli.core.help import MetabCommand
from metabrowser.cli.core.options import (
    DEFAULT_GCP_ZONE,
    DEFAULT_SERVE_PORT,
    attach_global_options,
    is_option_explicit,
    offline_option,
    prepare_command_context,
)
from metabrowser.errors import CLIError
from metabrowser.server_utils import MAX_TCP_PORT


def _validate_remote_host(ctx: typer.Context, host: str) -> str:
    if not host:
        ctx.fail("Remote HOST must not be empty.")
    if host.startswith("-"):
        ctx.fail(f"Invalid remote HOST {host!r}: host names must not start with `-`.")
    if any(ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7F for ch in host):
        ctx.fail(
            f"Invalid remote HOST {host!r}: whitespace and control characters are not allowed."
        )
    return host


def _validate_bracketed_ipv6(ctx: typer.Context, address: str) -> str:
    base, _, _zone = address.partition("%")
    try:
        ipaddress.IPv6Address(base)
    except ValueError:
        ctx.fail(
            f"Invalid bracketed IPv6 host `[{address}]`. "
            "Brackets are only valid around IPv6 addresses (e.g. `[::1]:/path`)."
        )
    return address


def _split_host_path(ctx: typer.Context, host: str, path: str | None) -> tuple[str, str]:
    user_prefix = ""
    host_part = host
    if "@" in host and "[" in host:
        at = host.find("@")
        bracket = host.find("[")
        if 0 < at < bracket:
            user_prefix = host[: at + 1]
            host_part = host[at + 1 :]

    if host_part.startswith("["):
        close = host_part.find("]")
        if close <= 1:
            ctx.fail("Malformed bracketed host. Pass `[::1]:/path` or `::1 /path`.")
        bracketed_addr = _validate_bracketed_ipv6(ctx, host_part[1:close])
        remote_host = _validate_remote_host(ctx, f"{user_prefix}{bracketed_addr}")
        rest = host_part[close + 1 :]
        if rest == "":
            if path is not None:
                return remote_host, path
            ctx.fail(
                "Missing remote directory PATH. Pass `metab remote <host> <path>` or "
                "`metab remote <host>:<path>`."
            )
        if rest.startswith(":"):
            if path is not None:
                ctx.fail("Pass either `HOST:PATH` or `HOST PATH`, not both.")
            remote_path = rest[1:]
            if remote_path:
                return remote_host, remote_path
            ctx.fail("Missing remote directory PATH after `:` in `HOST:PATH`.")
        ctx.fail("Malformed bracketed host. Pass `[::1]:/path` or `::1 /path`.")

    colon_count = host.count(":")
    if colon_count == 1:
        if path is not None:
            ctx.fail("Pass either `HOST:PATH` or `HOST PATH`, not both.")
        remote_host, remote_path = host.split(":", 1)
        if remote_host and remote_path:
            return _validate_remote_host(ctx, remote_host), remote_path
        ctx.fail(
            "Missing remote directory PATH. Pass `metab remote <host> <path>` or "
            "`metab remote <host>:<path>`."
        )
    if colon_count > 1:
        if path is not None:
            return _validate_remote_host(ctx, host), path
        ctx.fail(
            "IPv6 addresses in `HOST:PATH` form must be bracketed (e.g. `[::1]:/path`), "
            "or pass `HOST PATH` as separate arguments."
        )
    if path is not None:
        return _validate_remote_host(ctx, host), path
    ctx.fail(
        "Missing remote directory PATH. Pass `metab remote <host> <path>` or "
        "`metab remote <host>:<path>`."
    )


def _validate_ssh_options(value: str) -> str:
    if not value:
        return ""
    try:
        shlex.split(value)
    except ValueError as exc:
        raise typer.BadParameter(f"invalid quoting: {exc}", param_hint="--ssh-options") from None
    return value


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
        callback=_validate_ssh_options,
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
    offline: bool = offline_option(
        help="Refused: `metab remote` requires an SSH or GCP network tunnel."
    ),
) -> None:
    """Serve a remote directory through an SSH or GCP tunnel."""
    if offline:
        raise CLIError(
            "--offline is not valid with `metab remote`, which requires an SSH or GCP "
            "network tunnel"
        )
    from metabrowser.connectivity import OFFLINE_ENV, is_offline_env

    if is_offline_env():
        raise CLIError(
            f"{OFFLINE_ENV} is set; `metab remote` requires an SSH or GCP network tunnel"
        )
    prepare_command_context(ctx, allow_format=False)
    if not gcp:
        if is_option_explicit(ctx, "zone"):
            ctx.fail("--zone requires --gcp")
        if is_option_explicit(ctx, "project"):
            ctx.fail("--project requires --gcp")
    elif is_option_explicit(ctx, "ssh_options"):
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
    return attach_global_options(cmd, allow_format=False)
