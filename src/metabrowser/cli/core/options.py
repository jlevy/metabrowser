"""Reusable, constant-backed option factories shared across `metab` subcommands."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, Final

import typer
from typer.core import TyperOption

from metabrowser.cli.common import validate_log_level
from metabrowser.cli.core.context import (
    DEFAULT_COLOR,
    CommandContext,
    get_command_context,
    parse_color_choice,
)
from metabrowser.settings import DEFAULT_BROWSER_PORT

# Shared constants referenced directly by option defaults (no magic-number drift, fixes mb-4brq).
DEFAULT_WALK_MAX_DEPTH: Final = 20
DEFAULT_INDEX_TIMEOUT_S: Final = 60.0
DEFAULT_GCP_ZONE: Final = "us-central1-b"
DEFAULT_BIND_HOST: Final = "127.0.0.1"
DEFAULT_SERVE_PORT: Final = DEFAULT_BROWSER_PORT


def _merge_bool(field: str) -> Callable[[typer.Context, Any, bool], bool]:
    def callback(ctx: typer.Context, _param: Any, value: bool) -> bool:
        if value:
            context = get_command_context(ctx)
            setattr(context, field, True)
        return value

    return callback


def _color_callback(ctx: typer.Context, _param: Any, value: str | None) -> str | None:
    if value is None:
        return None
    parsed = parse_color_choice(value)
    get_command_context(ctx).merge(color=parsed)
    return parsed


def _path_callback(field: str) -> Callable[[typer.Context, Any, Path | None], Path | None]:
    def callback(ctx: typer.Context, _param: Any, value: Path | None) -> Path | None:
        if value is not None:
            context = get_command_context(ctx)
            if field == "cache_dir":
                context.merge(cache_dir=value)
            elif field == "config_dir":
                context.merge(config_dir=value)
        return value

    return callback


def _log_level_callback(ctx: typer.Context, _param: Any, value: str | None) -> str:
    if not value:
        return ""
    validated = validate_log_level(value)
    get_command_context(ctx).merge(log_level=validated)
    return validated


def attach_global_options(command: Any) -> Any:
    """Attach the shared global options to a leaf command so they work before or after it."""
    params = list(command.params)
    existing_names = {param.name for param in params}
    global_params: list[Any] = []
    if "as_json" not in existing_names:
        global_params.append(
            TyperOption(
                param_decls=["--json", "as_json"],
                is_flag=True,
                default=False,
                expose_value=False,
                callback=_merge_bool("as_json"),
                help="Output structured JSON to stdout.",
            )
        )
    if "color" not in existing_names:
        global_params.append(
            TyperOption(
                param_decls=["--color"],
                metavar="<when>",
                default=None,
                is_eager=True,
                expose_value=False,
                callback=_color_callback,
                help=f"Colorize output: auto, always, never (default: {DEFAULT_COLOR}).",
            )
        )
    if "cache_dir" not in existing_names:
        global_params.append(
            TyperOption(
                param_decls=["--cache-dir"],
                type=Path,
                metavar="<path>",
                default=None,
                expose_value=False,
                callback=_path_callback("cache_dir"),
                help="Override repository cache directory (METABROWSER_CACHE_DIR).",
            )
        )
    if "config_dir" not in existing_names:
        global_params.append(
            TyperOption(
                param_decls=["--config-dir"],
                type=Path,
                metavar="<path>",
                default=None,
                expose_value=False,
                callback=_path_callback("config_dir"),
                help="Override configuration directory (METABROWSER_CONFIG_DIR).",
            )
        )
    if "log_level" not in existing_names:
        global_params.append(
            TyperOption(
                param_decls=["--log-level"],
                metavar="<level>",
                default="",
                expose_value=False,
                callback=_log_level_callback,
                help="Log verbosity: debug, info, warning, error, critical.",
            )
        )
    command.params = [*params, *global_params]
    return command


def prepare_command_context(
    ctx: typer.Context,
    *,
    allow_cache_dir: bool = True,
    allow_config_dir: bool = True,
    config_dir_error: str | None = None,
    use_cache_lease: bool = False,
) -> CommandContext:
    """Finalize storage overrides and optional cache-use lease for a subcommand."""
    context = get_command_context(ctx)
    if not allow_cache_dir and context.cache_dir is not None:
        ctx.fail(f"--cache-dir is not valid with `{ctx.command_path}`")
    if not allow_config_dir and context.explicit_config_dir:
        message = config_dir_error or (
            "--config-dir is not valid with `metab open`, so no option lifts present_browser"
        )
        ctx.fail(message)
    context.apply_storage_overrides(ctx)
    if use_cache_lease:
        from metabrowser.storage_lease import cache_use_scope

        ctx.with_resource(cache_use_scope(reuse=True))
    return context
