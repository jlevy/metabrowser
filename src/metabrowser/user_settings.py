"""Declarative, operator-owned settings, resolved without materializing defaults.

``ALL_SETTINGS`` owns each public setting name, default, value contract, help, and
application scope across ``config.yml`` (``inventory_max_files``, ``open_in``, and
``present_browser``). Runtime consumers read config.yml without loading the full
schema/cache stack. Only the config CLI writes overrides; repositories and requests
cannot.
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
from metabrowser.open_in import DEFAULT_OPEN_IN, OPEN_IN_CHOICES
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

    @property
    def kind(self) -> Literal["integer"]:
        return "integer"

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


@dataclass(frozen=True, slots=True)
class ChoiceSetting:
    """One closed-string-enum global setting and its public contract."""

    name: str
    default: str
    choices: tuple[str, ...]
    help: str
    applies: str

    @property
    def kind(self) -> Literal["choice"]:
        return "choice"

    def validate(self, value: object) -> str:
        if not isinstance(value, str) or value not in self.choices:
            allowed = ", ".join(self.choices)
            raise CLIError(f"{self.name} must be one of: {allowed}")
        return value

    def parse(self, text: str) -> str:
        return self.validate(text.strip().lower())


@dataclass(frozen=True, slots=True)
class BooleanSetting:
    """One boolean global setting and its public contract."""

    name: str
    default: bool
    help: str
    applies: str

    @property
    def kind(self) -> Literal["boolean"]:
        return "boolean"

    def validate(self, value: object) -> bool:
        if type(value) is not bool:
            raise CLIError(f"{self.name} must be true or false")
        return value

    def parse(self, text: str) -> bool:
        normalized = text.strip().lower()
        if normalized == "true":
            return True
        if normalized == "false":
            return False
        raise CLIError(f"{self.name} must be true or false")


type AnySetting = IntegerSetting | ChoiceSetting | BooleanSetting
type SettingScalar = int | str | bool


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
OPEN_IN_SETTING: Final = ChoiceSetting(
    name="open_in",
    default=DEFAULT_OPEN_IN,
    choices=OPEN_IN_CHOICES,
    help="Where `metab open` opens a target: auto (app then browser), app, or browser.",
    applies="Every `metab open` invocation unless overridden by --open-in or METABROWSER_OPEN_IN.",
)
PRESENT_BROWSER_SETTING: Final = BooleanSetting(
    name="present_browser",
    default=True,
    help="Allow `metab open` to start a detached browser server when not using the app.",
    applies="Read from config.yml alone by `metab open`; no flag or env var overrides false.",
)

# Legacy single-setting tuple kept while cli/settings_cli.py and cli/main.py remain live;
# consolidated with ALL_SETTINGS during the Layer 3 CLI cutover.
SETTINGS: Final = (INVENTORY_LIMIT,)
ALL_SETTINGS: Final[tuple[AnySetting, ...]] = (
    INVENTORY_LIMIT,
    OPEN_IN_SETTING,
    PRESENT_BROWSER_SETTING,
)


@dataclass(frozen=True, slots=True)
class SettingValue:
    definition: IntegerSetting
    value: int
    source: Literal["default", "config"]


@dataclass(frozen=True, slots=True)
class ConfigSettingValue:
    definition: AnySetting
    value: SettingScalar
    source: Literal["default", "config"]


def setting_definition(name: str) -> IntegerSetting:
    for setting in SETTINGS:
        if setting.name == name:
            return setting
    raise CLIError(f"Unknown setting {name!r}; list settings with metab --settings")


def config_setting_definition(name: str) -> AnySetting:
    for setting in ALL_SETTINGS:
        if setting.name == name:
            return setting
    names = ", ".join(setting.name for setting in ALL_SETTINGS)
    raise CLIError(f"Unknown setting {name!r}; available settings: {names}")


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


def read_config_setting(setting: AnySetting, directory: Path | None = None) -> ConfigSettingValue:
    """Read any declared config.yml setting without importing schema/cache modules."""
    path, value = configured_value(
        setting.name,
        f"fix {setting.name} there",
        "Check your configuration directory.",
        directory,
        portable=True,
    )
    if value is None:
        return ConfigSettingValue(setting, setting.default, "default")
    try:
        parsed = setting.validate(value)
    except CLIError as exc:
        raise ConfigSettingError(
            f"{path.name}: {exc}; reset with metab config reset {setting.name}"
        ) from exc
    return ConfigSettingValue(setting, parsed, "config")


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


def _write_setting_override(
    setting: AnySetting,
    selected: SettingScalar,
    *,
    directory: Path | None = None,
) -> Literal["default", "config"]:
    """Read-modify-write one override under the configuration directory's owning lock."""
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

    is_default = selected == setting.default and type(selected) is type(setting.default)
    try:
        home = directory if directory is not None else configuration_directory()
        # A reset of a never-created config must not create its directory or a lock.
        if is_default and not home.exists():
            return "default"
        ensure_storage_root(home)
        ensure_private_directory(home, LOCKS_DIRECTORY)
        with application_cache_lock(home):
            values = read_config_values(home, repair_setting=setting.name)
            if values is None:
                if is_default:
                    return "default"
                values = ApplicationConfig(
                    format=CONFIG_FORMAT, written_by=__version__, upgrades=[]
                ).model_dump(mode="json")
            if is_default:
                values.pop(setting.name, None)
            else:
                values[setting.name] = selected
            updated = parse_application_config(values)
            payload = serialize_config_setting(
                home, updated, setting.name, None if is_default else selected
            )
            write_private_file_atomic(home, CONFIG_RECORD, payload)
    except (LayoutError, FutureLayoutFormatError, PrivateStorageError, OSError, ValueError) as exc:
        raise CLIError(f"Cannot update config.yml: {exc}") from exc
    return "default" if is_default else "config"


def update_setting(name: str, value: str | None, *, directory: Path | None = None) -> SettingValue:
    """Update a legacy integer setting override."""
    setting = setting_definition(name)
    selected = setting.default if value is None else setting.parse(value)
    source = _write_setting_override(setting, selected, directory=directory)
    return SettingValue(setting, selected, source)


def update_config_setting(
    name: str, value: str | None, *, directory: Path | None = None
) -> ConfigSettingValue:
    """Update or reset any declared global setting in config.yml."""
    setting = config_setting_definition(name)
    selected: SettingScalar = setting.default if value is None else setting.parse(value)
    source = _write_setting_override(setting, selected, directory=directory)
    return ConfigSettingValue(setting, selected, source)
