"""List and deliberately change the declarative global settings."""

from __future__ import annotations

import json
import os

import typer

from metabrowser.config_file import CONFIG_RECORD
from metabrowser.errors import CLIError
from metabrowser.home import configuration_directory
from metabrowser.invisible_chars import display_segment
from metabrowser.user_settings import SETTINGS, SettingValue, read_setting, update_setting


def run_settings(*, set_value: tuple[str, str] | None, reset: str | None, as_json: bool) -> None:
    if set_value is not None and reset is not None:
        raise CLIError("--set and --reset are mutually exclusive")
    if set_value is not None:
        values = [update_setting(*set_value)]
    elif reset is not None:
        values = [update_setting(reset, None)]
    else:
        values = [read_setting(setting) for setting in SETTINGS]
    path = configuration_directory() / CONFIG_RECORD
    if as_json:
        typer.echo(
            json.dumps(
                {"config_file": str(path), "settings": [_wire(value) for value in values]}, indent=2
            )
        )
        return
    typer.echo(f"Configuration: {display_segment(os.fsencode(path))}")
    for value in values:
        setting = value.definition
        source = "default" if value.source == "default" else f"config; default {setting.default}"
        typer.echo(f"{setting.name} = {value.value} ({source})")
        typer.echo(f"  {setting.help}")
        typer.echo(f"  {setting.applies}")


def _wire(value: SettingValue) -> dict[str, object]:
    setting = value.definition
    return {
        "name": setting.name,
        "value": value.value,
        "default": setting.default,
        "source": value.source,
        "type": "integer",
        "minimum": setting.minimum,
        "maximum": setting.maximum,
        "help": setting.help,
        "applies": setting.applies,
    }
