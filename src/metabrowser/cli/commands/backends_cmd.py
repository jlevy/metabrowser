"""`metab backends`: inspect, attach, detach, and verify ``mb-backend/v1`` plugin backends."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import typer

from metabrowser.cli.core.options import build_resource_group, prepare_command_context
from metabrowser.cli.core.output import OutputManager


def _backends_ps(
    ctx: typer.Context,
    root: Path | None = typer.Option(
        None,
        "-C",
        "--root",
        metavar="<dir>",
        help="Filter running servers to this served root directory.",
        show_default=False,
    ),
) -> None:
    """List running local Metabrowser servers and their attached plugin backends."""
    context = prepare_command_context(ctx)
    from metabrowser.cli.backends_cli import run_backends_ps

    run_backends_ps(root=root, output=OutputManager(context))


def _backends_attach(
    ctx: typer.Context,
    binding: str = typer.Argument(
        ...,
        metavar="ID=URL",
        help="Backend binding as `<id>=http://127.0.0.1:<port>`.",
    ),
    root: Path | None = typer.Option(
        None,
        "-C",
        "--root",
        metavar="<dir>",
        help="Target running server serving this directory.",
        show_default=False,
    ),
    instance: str | None = typer.Option(
        None,
        "--instance",
        metavar="<id>",
        help="Target running server instance ID (from `metab backends ps`).",
        show_default=False,
    ),
    token_env: str | None = typer.Option(
        None,
        "--token-env",
        metavar="<var>",
        help="Environment variable holding the backend bearer token.",
        show_default=False,
    ),
    token_file: Path | None = typer.Option(
        None,
        "--token-file",
        metavar="<path>",
        help="Owner-only (0600) file holding the backend bearer token.",
        show_default=False,
    ),
    token_stdin: bool = typer.Option(
        False,
        "--token-stdin",
        help="Read the backend bearer token from standard input.",
    ),
) -> None:
    """Attach a running external plugin backend to a live `metab serve` instance."""
    context = prepare_command_context(ctx)
    from metabrowser.cli.backends_cli import run_backends_attach

    run_backends_attach(
        binding=binding,
        root=root,
        instance_id=instance,
        token_env=token_env,
        token_file=token_file,
        token_stdin=token_stdin,
        output=OutputManager(context),
    )


def _backends_detach(
    ctx: typer.Context,
    backend_id: str = typer.Argument(
        ...,
        metavar="ID",
        help="Attached backend ID to detach from the running server.",
    ),
    root: Path | None = typer.Option(
        None,
        "-C",
        "--root",
        metavar="<dir>",
        help="Target running server serving this directory.",
        show_default=False,
    ),
    instance: str | None = typer.Option(
        None,
        "--instance",
        metavar="<id>",
        help="Target running server instance ID (from `metab backends ps`).",
        show_default=False,
    ),
) -> None:
    """Detach an attached plugin backend without stopping external processes."""
    context = prepare_command_context(ctx)
    from metabrowser.cli.backends_cli import run_backends_detach

    run_backends_detach(
        backend_id=backend_id,
        root=root,
        instance_id=instance,
        output=OutputManager(context),
    )


def _backends_check(
    ctx: typer.Context,
    url: str = typer.Argument(
        ...,
        metavar="URL",
        help="Loopback backend URL (`http://127.0.0.1:<port>`) to validate.",
    ),
    backend_id: str = typer.Option(
        "conformance",
        "--id",
        metavar="<id>",
        help="Expected backend ID reported by `/_mb/health`.",
    ),
    root: Path = typer.Option(
        Path("."),
        "-C",
        "--root",
        metavar="<dir>",
        help="Served root directory sent in `X-Metabrowser-Root` during conformance probes.",
    ),
    token_env: str | None = typer.Option(
        None,
        "--token-env",
        metavar="<var>",
        help="Environment variable holding the backend bearer token.",
        show_default=False,
    ),
    token_file: Path | None = typer.Option(
        None,
        "--token-file",
        metavar="<path>",
        help="Owner-only (0600) file holding the backend bearer token.",
        show_default=False,
    ),
    token_stdin: bool = typer.Option(
        False,
        "--token-stdin",
        help="Read the backend bearer token from standard input.",
    ),
) -> None:
    """Run the `mb-backend/v1` protocol conformance check against a live backend."""
    context = prepare_command_context(ctx)
    from metabrowser.cli.backends_cli import run_backends_check

    run_backends_check(
        url=url,
        backend_id=backend_id,
        root=root,
        token_env=token_env,
        token_file=token_file,
        token_stdin=token_stdin,
        output=OutputManager(context),
    )


def build_backends_command() -> Any:
    return build_resource_group(
        "backends",
        help="Manage plugin backends (ps, attach, detach, check).",
        subcommands=(
            ("ps", _backends_ps, True),
            ("attach", _backends_attach, True),
            ("detach", _backends_detach, True),
            ("check", _backends_check, True),
        ),
    )
