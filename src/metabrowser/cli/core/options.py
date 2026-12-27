"""Reusable, constant-backed option factories shared across `metab` subcommands."""

from __future__ import annotations

import copy
from collections.abc import Callable, Sequence
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Final

import typer

from metabrowser.cli.common import validate_log_level
from metabrowser.cli.core.context import (
    DEFAULT_COLOR,
    DEFAULT_FORMAT,
    CommandContext,
    get_command_context,
    parse_color_choice,
    parse_output_format,
)
from metabrowser.cli.core.help import MetabCommand, MetabGroup
from metabrowser.open_in import OPEN_IN_CHOICES
from metabrowser.settings import DEFAULT_BROWSER_PORT

# Shared constants referenced directly by option defaults (no magic-number drift, fixes mb-4brq).
DEFAULT_WALK_MAX_DEPTH: Final = 20
DEFAULT_INDEX_TIMEOUT_S: Final = 60.0
DEFAULT_GCP_ZONE: Final = "us-central1-b"
DEFAULT_BIND_HOST: Final = "127.0.0.1"
DEFAULT_SERVE_PORT: Final = DEFAULT_BROWSER_PORT

_FORMAT_OPTION_NAMES: Final[frozenset[str]] = frozenset({"output_format", "as_json", "as_yaml"})


def _format_callback(ctx: typer.Context, _param: Any, value: str | None) -> str | None:
    if value is None:
        return None
    parsed = parse_output_format(value)
    get_command_context(ctx).merge(output_format=parsed)
    return parsed


def _json_callback(ctx: typer.Context, _param: Any, value: bool) -> bool:
    if value:
        get_command_context(ctx).merge(as_json=True)
    return value


def _yaml_callback(ctx: typer.Context, _param: Any, value: bool) -> bool:
    if value:
        get_command_context(ctx).merge(as_yaml=True)
    return value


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


def is_option_explicit(ctx: typer.Context, param_name: str) -> bool:
    """Return True when *param_name* was explicitly supplied on the command line."""
    source = ctx.get_parameter_source(param_name)
    return source is not None and source.name == "COMMANDLINE"


def validate_open_in(value: str | None) -> str | None:
    """Validate `--open-in` against the allowed destination choices."""
    if value is not None and value not in OPEN_IN_CHOICES:
        raise typer.BadParameter(
            f"{value!r} is not one of {', '.join(OPEN_IN_CHOICES)}", param_hint="--open-in"
        )
    return value


@lru_cache(maxsize=2)
def _build_global_option_params(*, allow_format: bool = True) -> tuple[Any, ...]:
    """Construct the shared global option parameters via Typer's public API (cached).

    Using ``typer.Typer`` + ``typer.Option`` instead of instantiating ``TyperOption``
    directly keeps parameter construction portable across Typer releases (including
    releases that vendor Click or add required internal constructor arguments), and
    caching avoids rebuilding throwaway Typer apps for every command.
    """

    def _template(
        output_format: Annotated[
            str | None,
            typer.Option(
                "--format",
                metavar="<fmt>",
                expose_value=False,
                callback=_format_callback,
                help=f"Output format: text, json, yaml (default: {DEFAULT_FORMAT}).",
            ),
        ] = None,
        as_json: Annotated[
            bool,
            typer.Option(
                "--json",
                expose_value=False,
                callback=_json_callback,
                help="Output structured JSON (shorthand for --format json).",
            ),
        ] = False,
        as_yaml: Annotated[
            bool,
            typer.Option(
                "--yaml",
                expose_value=False,
                callback=_yaml_callback,
                help="Output structured YAML (shorthand for --format yaml).",
            ),
        ] = False,
        color: Annotated[
            str | None,
            typer.Option(
                "--color",
                metavar="<when>",
                is_eager=True,
                expose_value=False,
                callback=_color_callback,
                help=f"Colorize output: auto, always, never (default: {DEFAULT_COLOR}).",
            ),
        ] = None,
        cache_dir: Annotated[
            Path | None,
            typer.Option(
                "--cache-dir",
                metavar="<path>",
                expose_value=False,
                callback=_path_callback("cache_dir"),
                help="Override repository cache directory (METABROWSER_CACHE_DIR).",
            ),
        ] = None,
        config_dir: Annotated[
            Path | None,
            typer.Option(
                "--config-dir",
                metavar="<path>",
                expose_value=False,
                callback=_path_callback("config_dir"),
                help="Override configuration directory (METABROWSER_CONFIG_DIR).",
            ),
        ] = None,
        log_level: Annotated[
            str,
            typer.Option(
                "--log-level",
                metavar="<level>",
                expose_value=False,
                callback=_log_level_callback,
                help="Log verbosity: debug, info, warning, error, critical.",
            ),
        ] = "",
    ) -> None:
        del output_format, as_json, as_yaml, color, cache_dir, config_dir, log_level

    mini = typer.Typer(rich_markup_mode=None, add_completion=False)
    mini.command()(_template)
    params = tuple(typer.main.get_command(mini).params)
    if allow_format:
        return params
    return tuple(param for param in params if param.name not in _FORMAT_OPTION_NAMES)


def attach_global_options(command: Any, *, allow_format: bool = True) -> Any:
    """Attach the shared global options to a command or group so they work before or after it."""
    params = list(command.params)
    existing_names = {param.name for param in params}
    global_params = [
        copy.copy(param)
        for param in _build_global_option_params(allow_format=allow_format)
        if param.name not in existing_names
    ]
    command.params = [*params, *global_params]
    return command


def build_resource_group(
    name: str,
    *,
    help: str,
    subcommands: Sequence[tuple[str, Callable[..., Any], bool]],
) -> MetabGroup:
    """Build a resource `MetabGroup` with global options attached to the group and every leaf."""
    group = MetabGroup(name=name, help=help, no_args_is_help=True)
    attach_global_options(
        group, allow_format=any(allow_format for _, _, allow_format in subcommands)
    )
    for sub_name, fn, allow_format in subcommands:
        sub_app = typer.Typer(rich_markup_mode=None, add_completion=False)
        sub_app.command(name=sub_name, cls=MetabCommand)(fn)
        group.add_command(
            attach_global_options(typer.main.get_command(sub_app), allow_format=allow_format),
            name=sub_name,
        )
    return group


def offline_option(
    *,
    help: str = "Disable all outbound network requests (METABROWSER_OFFLINE=1).",
) -> Any:
    """Shared ``--offline`` option factory for subcommands."""
    return typer.Option(False, "--offline", help=help)


def prepare_command_context(
    ctx: typer.Context,
    *,
    allow_format: bool = True,
    allow_cache_dir: bool = True,
    allow_config_dir: bool = True,
    config_dir_error: str | None = None,
    use_cache_lease: bool = False,
    offline: bool = False,
) -> CommandContext:
    """Finalize format resolution, storage overrides, offline scope, and optional cache lease."""
    context = get_command_context(ctx)
    if offline:
        context.merge(offline=True)
    if not allow_format:
        if context.has_explicit_format():
            ctx.fail(f"{context.format_flag_label()} is not supported by `{ctx.command_path}`")
    else:
        context.resolve_output_format(ctx)
    if not allow_cache_dir and context.cache_dir is not None:
        ctx.fail(f"--cache-dir is not valid with `{ctx.command_path}`")
    if not allow_config_dir and context.explicit_config_dir:
        message = config_dir_error or (
            f"--config-dir is not valid with `{ctx.command_path}`, so no option lifts "
            "present_browser"
        )
        ctx.fail(message)
    context.apply_storage_overrides(ctx)
    context.apply_offline_override(ctx)
    if use_cache_lease:
        from metabrowser.storage_lease import cache_use_scope

        ctx.with_resource(cache_use_scope(reuse=True))
    return context
