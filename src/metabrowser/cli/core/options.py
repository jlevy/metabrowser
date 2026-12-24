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
    CommandContext,
    get_command_context,
    parse_color_choice,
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
def _build_global_option_params(*, allow_json: bool = True) -> tuple[Any, ...]:
    """Construct the shared global option parameters via Typer's public API (cached).

    Using ``typer.Typer`` + ``typer.Option`` instead of instantiating ``TyperOption``
    directly keeps parameter construction portable across Typer releases (including
    releases that vendor Click or add required internal constructor arguments), and
    caching avoids rebuilding throwaway Typer apps for every command.
    """

    def _template(
        as_json: Annotated[
            bool,
            typer.Option(
                "--json",
                expose_value=False,
                callback=_merge_bool("as_json"),
                help="Output structured JSON to stdout.",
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
        del as_json, color, cache_dir, config_dir, log_level

    mini = typer.Typer(rich_markup_mode=None, add_completion=False)
    mini.command()(_template)
    params = tuple(typer.main.get_command(mini).params)
    if allow_json:
        return params
    return tuple(param for param in params if param.name != "as_json")


def attach_global_options(command: Any, *, allow_json: bool = True) -> Any:
    """Attach the shared global options to a command or group so they work before or after it."""
    params = list(command.params)
    existing_names = {param.name for param in params}
    global_params = [
        copy.copy(param)
        for param in _build_global_option_params(allow_json=allow_json)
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
    attach_global_options(group, allow_json=any(allow_json for _, _, allow_json in subcommands))
    for sub_name, fn, allow_json in subcommands:
        sub_app = typer.Typer(rich_markup_mode=None, add_completion=False)
        sub_app.command(name=sub_name, cls=MetabCommand)(fn)
        group.add_command(
            attach_global_options(typer.main.get_command(sub_app), allow_json=allow_json),
            name=sub_name,
        )
    return group


def prepare_command_context(
    ctx: typer.Context,
    *,
    allow_json: bool = True,
    allow_cache_dir: bool = True,
    allow_config_dir: bool = True,
    config_dir_error: str | None = None,
    use_cache_lease: bool = False,
) -> CommandContext:
    """Finalize storage overrides and optional cache-use lease for a subcommand."""
    context = get_command_context(ctx)
    if not allow_json and context.as_json:
        ctx.fail(f"--json is not supported by `{ctx.command_path}`")
    if not allow_cache_dir and context.cache_dir is not None:
        ctx.fail(f"--cache-dir is not valid with `{ctx.command_path}`")
    if not allow_config_dir and context.explicit_config_dir:
        message = config_dir_error or (
            f"--config-dir is not valid with `{ctx.command_path}`, so no option lifts "
            "present_browser"
        )
        ctx.fail(message)
    context.apply_storage_overrides(ctx)
    if use_cache_lease:
        from metabrowser.storage_lease import cache_use_scope

        ctx.with_resource(cache_use_scope(reuse=True))
    return context
