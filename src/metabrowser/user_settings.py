"""Declarative, operator-owned settings, resolved without materializing defaults.

``SETTINGS`` owns each public name, default, value contract, help, and application
scope. Runtime consumers read config.yml once when constructing their inventory or
Git source. Only the settings CLI writes overrides; repositories and requests cannot.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal

from metabrowser.config_file import (
    CONFIG_RECORD,
    ConfigSettingError,
    ConfigStorageError,
    configured_value,
)
from metabrowser.errors import CLIError
from metabrowser.settings import INVENTORY_MAX_FILES


@dataclass(frozen=True, slots=True)
class IntegerSetting:
    """One positive-integer global setting and its public contract."""

    name: str
    default: int
    minimum: int
    maximum: int
    help: str
    applies: str

    def validate(self, value: object) -> int:
        if type(value) is not int or not self.minimum <= value <= self.maximum:
            raise CLIError(
                f"{self.name} must be an integer between {self.minimum} and {self.maximum}"
            )
        return value

    def parse(self, text: str) -> int:
        if not text.isascii() or not text.isdecimal():
            raise CLIError(
                f"{self.name} must be an integer between {self.minimum} and {self.maximum}"
            )
        try:
            return self.validate(int(text))
        except ValueError as exc:
            raise CLIError(f"{self.name} is too large to parse as an integer") from exc


INVENTORY_LIMIT: Final = IntegerSetting(
    name="inventory_max_files",
    default=INVENTORY_MAX_FILES,
    minimum=1,
    # max_files is a JSON number consumed by JavaScript, whose exact integer domain ends here.
    # This representational bound makes no claim about practical indexing capacity.
    maximum=2**53 - 1,
    help="Maximum files indexed per root. Higher limits use more memory and discovery time.",
    applies="New folder inventories, Git revision sources, and walks; restart existing servers.",
)
SETTINGS: Final = (INVENTORY_LIMIT,)


@dataclass(frozen=True, slots=True)
class SettingValue:
    definition: IntegerSetting
    value: int
    source: Literal["default", "config"]


def setting_definition(name: str) -> IntegerSetting:
    for setting in SETTINGS:
        if setting.name == name:
            return setting
    raise CLIError(f"Unknown setting {name!r}; list settings with metab --settings")


def read_setting(setting: IntegerSetting, directory: Path | None = None) -> SettingValue:
    path, value = configured_value(
        setting.name,
        f"fix {setting.name} there",
        "Check your configuration directory.",
        directory,
        portable=True,
    )
    if value is None:
        return SettingValue(setting, setting.default, "default")
    try:
        parsed = setting.validate(value)
    except CLIError as exc:
        raise ConfigSettingError(
            f"{path.name}: {exc}; reset with metab --settings --reset {setting.name}"
        ) from exc
    return SettingValue(setting, parsed, "config")


def inventory_max_files(directory: Path | None = None) -> int:
    """Use a private override when available, without making storage a browsing dependency.

    Unavailable or unsafe operator storage leaves ordinary browsing on the code default;
    ``read_setting`` still reports its remedy to the explicit settings CLI. Malformed
    readable config and invalid values remain errors, never silently ignored overrides.
    """
    try:
        return read_setting(INVENTORY_LIMIT, directory).value
    except ConfigStorageError:
        return INVENTORY_LIMIT.default


def update_setting(name: str, value: str | None, *, directory: Path | None = None) -> SettingValue:
    """Read-modify-write one override under the configuration directory's owning lock.

    None resets. Saving the default also removes the key. An absent file stays absent
    for either operation. Other settings and unknown user fields survive publication.
    """
    from metabrowser import __version__
    from metabrowser.cache.contracts import parse_application_config
    from metabrowser.cache.layout import (
        CONFIG_FORMAT,
        FutureLayoutFormatError,
        LayoutError,
        read_config_values,
        serialize_config_setting,
    )
    from metabrowser.cache.locks import LOCKS_DIRECTORY, application_cache_lock
    from metabrowser.cache.records import ApplicationConfig
    from metabrowser.home import (
        PrivateStorageError,
        configuration_directory,
        ensure_private_directory,
        ensure_storage_root,
        write_private_file_atomic,
    )

    setting = setting_definition(name)
    selected = setting.default if value is None else setting.parse(value)
    try:
        home = directory if directory is not None else configuration_directory()
        # A reset of a never-created config must not create its directory or a lock.
        if selected == setting.default and not home.exists():
            return SettingValue(setting, selected, "default")
        ensure_storage_root(home)
        ensure_private_directory(home, LOCKS_DIRECTORY)
        with application_cache_lock(home):
            values = read_config_values(home, repair_setting=setting.name)
            if values is None:
                if selected == setting.default:
                    return SettingValue(setting, selected, "default")
                values = ApplicationConfig(
                    format=CONFIG_FORMAT, written_by=__version__, upgrades=[]
                ).model_dump(mode="json")
            if selected == setting.default:
                values.pop(name, None)
            else:
                values[name] = selected
            updated = parse_application_config(values)
            payload = serialize_config_setting(
                home, updated, setting.name, None if selected == setting.default else selected
            )
            write_private_file_atomic(home, CONFIG_RECORD, payload)
    except (LayoutError, FutureLayoutFormatError, PrivateStorageError, OSError, ValueError) as exc:
        raise CLIError(f"Cannot update config.yml: {exc}") from exc
    return SettingValue(setting, selected, "default" if selected == setting.default else "config")
