"""`metab config`: inspect and update global settings in `config.yml`."""

from __future__ import annotations

import os
from typing import Any

import typer

from metabrowser.cli.core.help import MetabCommand, MetabGroup
from metabrowser.cli.core.options import attach_global_options, prepare_command_context
from metabrowser.cli.core.output import OutputManager


def _wire_setting(value: Any) -> dict[str, object]:
    setting = value.definition
    payload: dict[str, object] = {
        "name": setting.name,
        "value": value.value,
        "default": setting.default,
        "source": value.source,
        "type": setting.kind,
        "help": setting.help,
        "applies": setting.applies,
    }
    if setting.kind == "integer":
        payload["minimum"] = setting.minimum
        payload["maximum"] = setting.maximum
    elif setting.kind == "choice":
        payload["choices"] = list(setting.choices)
    return payload


def _format_scalar(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _echo_settings(output: OutputManager, config_path: Any, values: list[Any]) -> None:
    from metabrowser.invisible_chars import display_segment

    if output.as_json:
        output.json_data(
            {
                "config_file": str(config_path),
                "settings": [_wire_setting(value) for value in values],
            }
        )
        return
    output.text(f"Configuration: {display_segment(os.fsencode(config_path))}")
    for value in values:
        setting = value.definition
        source = (
            "default"
            if value.source == "default"
            else f"config; default {_format_scalar(setting.default)}"
        )
        output.text(f"{setting.name} = {_format_scalar(value.value)} ({source})")
        output.text(f"  {setting.help}")
        output.text(f"  {setting.applies}")


def _config_show(ctx: typer.Context) -> None:
    """Show all global settings, effective values, defaults, and sources."""
    context = prepare_command_context(ctx)
    from metabrowser.config_file import CONFIG_RECORD
    from metabrowser.home import configuration_directory
    from metabrowser.user_settings import ALL_SETTINGS, read_config_setting

    values = [read_config_setting(setting) for setting in ALL_SETTINGS]
    _echo_settings(OutputManager(context), configuration_directory() / CONFIG_RECORD, values)


def _config_get(
    ctx: typer.Context,
    key: str = typer.Argument(..., metavar="KEY", help="Setting name (e.g. `open_in`)."),
) -> None:
    """Print the effective value of one global setting."""
    context = prepare_command_context(ctx)
    from metabrowser.config_file import CONFIG_RECORD
    from metabrowser.home import configuration_directory
    from metabrowser.user_settings import config_setting_definition, read_config_setting

    value = read_config_setting(config_setting_definition(key))
    output = OutputManager(context)
    if output.as_json:
        output.json_data(
            {
                "config_file": str(configuration_directory() / CONFIG_RECORD),
                **_wire_setting(value),
            }
        )
        return
    output.text(_format_scalar(value.value))


def _config_set(
    ctx: typer.Context,
    key: str = typer.Argument(..., metavar="KEY", help="Setting name to update."),
    value: str = typer.Argument(..., metavar="VALUE", help="New setting value."),
) -> None:
    """Save an override for one global setting."""
    context = prepare_command_context(ctx)
    from metabrowser.config_file import CONFIG_RECORD
    from metabrowser.home import configuration_directory
    from metabrowser.user_settings import update_config_setting

    updated = update_config_setting(key, value)
    _echo_settings(OutputManager(context), configuration_directory() / CONFIG_RECORD, [updated])


def _config_reset(
    ctx: typer.Context,
    key: str = typer.Argument(..., metavar="KEY", help="Setting name to reset to its default."),
) -> None:
    """Remove a global setting override and revert to the built-in default."""
    context = prepare_command_context(ctx)
    from metabrowser.config_file import CONFIG_RECORD
    from metabrowser.home import configuration_directory
    from metabrowser.user_settings import update_config_setting

    updated = update_config_setting(key, None)
    _echo_settings(OutputManager(context), configuration_directory() / CONFIG_RECORD, [updated])


def build_config_command() -> Any:
    group = MetabGroup(
        name="config",
        help="Manage global settings (show, get, set, reset).",
        no_args_is_help=True,
    )
    for name, fn in (
        ("show", _config_show),
        ("get", _config_get),
        ("set", _config_set),
        ("reset", _config_reset),
    ):
        sub_app = typer.Typer(rich_markup_mode=None, add_completion=False)
        sub_app.command(name=name, cls=MetabCommand)(fn)
        group.add_command(attach_global_options(typer.main.get_command(sub_app)), name=name)
    return group
