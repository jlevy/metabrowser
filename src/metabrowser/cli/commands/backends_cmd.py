"""`metab backends`: discover, approve, supervise, attach, and verify ``mb-backend/v1`` backends."""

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


def _backends_list(
    ctx: typer.Context,
    root: Path = typer.Option(
        Path("."),
        "-C",
        "--root",
        metavar="<dir>",
        help="Directory to inspect passively for plugin backends (default: `.`).",
    ),
) -> None:
    """Passively list discovered plugin backends and their trust status."""
    context = prepare_command_context(ctx)
    from metabrowser.cli.backends_cli import run_backends_list

    run_backends_list(root=root, output=OutputManager(context))


def _backends_enable(
    ctx: typer.Context,
    backend_id: str = typer.Argument(
        ...,
        metavar="ID",
        help="Discovered backend ID to approve and enable.",
    ),
    root: Path = typer.Option(
        Path("."),
        "-C",
        "--root",
        metavar="<dir>",
        help="Repository or folder containing the backend (default: `.`).",
    ),
    yes: bool = typer.Option(
        False,
        "--yes",
        "-y",
        help="Confirm approval non-interactively after reviewing the launch digest.",
    ),
) -> None:
    """Review and explicitly approve a discovered backend in `backends.toml`."""
    context = prepare_command_context(ctx)
    from metabrowser.cli.backends_cli import run_backends_enable

    run_backends_enable(
        backend_id=backend_id,
        root=root,
        yes=yes,
        output=OutputManager(context),
    )


def _backends_disable(
    ctx: typer.Context,
    backend_id: str = typer.Argument(..., metavar="ID", help="Backend ID to disable."),
    root: Path = typer.Option(
        Path("."),
        "-C",
        "--root",
        metavar="<dir>",
        help="Repository or folder containing the backend (default: `.`).",
    ),
) -> None:
    """Disable a backend and stop any live instance serving this checkout."""
    context = prepare_command_context(ctx)
    from metabrowser.cli.backends_cli import run_backends_disable

    run_backends_disable(backend_id=backend_id, root=root, output=OutputManager(context))


def _backends_revoke(
    ctx: typer.Context,
    backend_id: str = typer.Argument(..., metavar="ID", help="Backend ID to revoke."),
    root: Path = typer.Option(
        Path("."),
        "-C",
        "--root",
        metavar="<dir>",
        help="Repository or folder containing the backend (default: `.`).",
    ),
) -> None:
    """Revoke approval in `backends.toml` and stop every live server instance immediately."""
    context = prepare_command_context(ctx)
    from metabrowser.cli.backends_cli import run_backends_revoke

    run_backends_revoke(backend_id=backend_id, root=root, output=OutputManager(context))


def _backends_add(
    ctx: typer.Context,
    backend_id: str = typer.Argument(..., metavar="ID", help="Backend ID to register."),
    command: list[str] = typer.Argument(
        ...,
        metavar="COMMAND...",
        help="Command argv to launch the backend (pass after `--`).",
    ),
    root: Path = typer.Option(
        Path("."),
        "-C",
        "--root",
        metavar="<dir>",
        help="Repository or folder to bind this manual backend to (default: `.`).",
    ),
    env: list[str] | None = typer.Option(
        None,
        "--env",
        metavar="<var>",
        help="Environment variable name approved for passthrough (repeatable).",
        show_default=False,
    ),
) -> None:
    """Register and approve an explicit operator-configured backend command."""
    context = prepare_command_context(ctx)
    from metabrowser.cli.backends_cli import run_backends_add

    run_backends_add(
        backend_id=backend_id,
        root=root,
        command=command,
        env_passthrough=env or (),
        output=OutputManager(context),
    )


def _backends_remove(
    ctx: typer.Context,
    backend_id: str = typer.Argument(..., metavar="ID", help="Backend ID to remove."),
    root: Path = typer.Option(
        Path("."),
        "-C",
        "--root",
        metavar="<dir>",
        help="Repository or folder whose trust record to remove (default: `.`).",
    ),
) -> None:
    """Remove a backend entry from `backends.toml` and stop live instances."""
    context = prepare_command_context(ctx)
    from metabrowser.cli.backends_cli import run_backends_remove

    run_backends_remove(backend_id=backend_id, root=root, output=OutputManager(context))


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
        help="Manage plugin backends (list, enable, disable, revoke, add, remove, ps, attach, detach, check).",
        subcommands=(
            ("list", _backends_list, True),
            ("enable", _backends_enable, True),
            ("disable", _backends_disable, True),
            ("revoke", _backends_revoke, True),
            ("add", _backends_add, True),
            ("remove", _backends_remove, True),
            ("ps", _backends_ps, True),
            ("attach", _backends_attach, True),
            ("detach", _backends_detach, True),
            ("check", _backends_check, True),
        ),
    )
