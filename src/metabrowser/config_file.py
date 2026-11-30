"""``config.yml``, the user-owned configuration: its name and the bound on its size.

The full reader in ``cache/layout.py`` validates the record through its contract
(``ApplicationConfig`` in ``cache/records.py``). ``configured_value`` reads a bounded
leaf for :mod:`metabrowser.open_in` and :mod:`metabrowser.user_settings`, without
loading the cache package, which a folder's server and a client mode never import
beyond its route table
(``tests/test_plugin_public_api.py``). ``cache/paths.py`` names them with the rest of the
layout. The file lives in ``configuration_directory()`` (``metabrowser.home``).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Final, cast

from metabrowser.errors import CLIError
from metabrowser.invisible_chars import display_segment

CONFIG_RECORD: Final = "config.yml"
CONFIG_FORMAT: Final = "f01"
CONFIG_CONTRACT_ID: Final = "metabrowser.config:ApplicationConfig/v1"
CONFIG_METADATA: Final = {
    "contract": CONFIG_CONTRACT_ID,
    "envelope": "config",
    "status": "permissive",
}
# Every /api/cache/layout request reads and validates the whole config on a shared
# thread, so this bound is a claim about that cost. Measured on macOS arm64 and Python
# 3.14 by filling config.yml to each candidate bound and timing the route, five rounds
# each, on a machine also running unrelated work; maxima ran about 20% above the medians
# below:
#
# - Unknown settings, the most expensive shape: 25 ms at 4 KiB, 87 ms at 16 KiB, 181 ms
#   at 32 KiB, 341 ms at 64 KiB, and 1.33 s at 256 KiB. Cost is linear in the file, about
#   5 ms per KiB, almost all of it portable YAML parsing.
# - Upgrade entries: 22 ms, 70 ms, 136 ms, 274 ms, and 1.06 s at those sizes.
# - Deeply nested flow sequences are refused by the parser at about 220 ms whatever the
#   bound is, so no bound governs that shape.
#
# 16 KiB puts the worst shape beside what an ordinary cache page costs, which the
# measurements above DEFAULT_PAGE_LIMIT in cache/projection.py record. It holds about 300
# upgrade entries beside the 179-byte config this release writes, far more than a home
# accumulates, and no released Metabrowser has written a larger one. `metab --present`
# reads its one setting, `open_in`, within the same bound (`metabrowser.open_in`).
CONFIG_MAX_BYTES: Final = 16 * 1024


class ConfigSettingError(CLIError):
    """A user-owned config setting cannot be read safely."""


class ConfigStorageError(ConfigSettingError):
    """Operator storage is unavailable or unsafe; no setting value was read."""


def configuration_values(document: object) -> dict[str, Any]:
    """Validate the shared config envelope, leaving field validation to each consumer."""
    if not isinstance(document, dict) or set(document) != {"softschema", "config"}:
        raise ValueError("config.yml must contain only its softschema header and a config mapping")
    typed = cast(dict[str, Any], document)
    if typed["softschema"] != CONFIG_METADATA:
        raise ValueError(
            f"config.yml must declare contract {CONFIG_CONTRACT_ID}, envelope config, and "
            "status permissive, and must not name a schema"
        )
    if not isinstance(typed["config"], dict):
        raise ValueError("config.yml config must be a mapping")
    return cast(dict[str, Any], typed["config"])


def configured_value(
    setting: str, fix: str, otherwise: str, directory: Path | None, *, portable: bool = False
) -> tuple[Path, object]:
    """``config.yml``'s path and the value of *setting* in its ``config`` mapping.

    *directory* is the configuration directory, ``configuration_directory()`` when
    ``None``. No directory, no file, and a file without the setting all give ``None`` for
    the value. Raises :class:`ConfigSettingError` when the file cannot be read or is not YAML
    with a ``config`` mapping: one about the file ends with *fix*, and one about where
    it is kept with the sentence *otherwise*. Storage failures raise the narrower
    :class:`ConfigStorageError`, so an optional runtime setting can use its default
    while explicit settings inspection still reports the remedy. With *portable*,
    shared entries are refused without reading or repairing them, only key presence is
    checked cheaply, and a present key is decoded again by the full reader's portable
    parser with its envelope validated before any value is returned.
    """

    # Imported here: only a setting that neither the flag nor the environment gives reads
    # the file, and the owner-only helpers are nothing else in `--present` needs.
    import yaml

    from metabrowser.home import (
        PrivateFileTooLargeError,
        PrivateStorageError,
        StorageDirectoryError,
        configuration_directory,
        read_private_file_bounded,
    )

    try:
        home = directory if directory is not None else configuration_directory()
    except StorageDirectoryError as exc:
        raise ConfigStorageError(f"{exc} {otherwise}") from exc
    path = home / CONFIG_RECORD
    try:
        payload = read_private_file_bounded(
            home, CONFIG_RECORD, max_bytes=CONFIG_MAX_BYTES, shared="refuse" if portable else "keep"
        )
    except FileNotFoundError:
        return path, None
    except PrivateFileTooLargeError as exc:
        raise ConfigSettingError(
            f"{display_segment(os.fsencode(path))} is larger than {CONFIG_MAX_BYTES} bytes, so it is not read; {fix}"
        ) from exc
    except PrivateStorageError as exc:
        raise ConfigStorageError(f"{exc} {otherwise}") from exc
    except OSError as exc:
        why = exc.strerror or "it cannot be read"
        raise ConfigStorageError(
            f"{display_segment(os.fsencode(path))} cannot be read ({why}); {fix}"
        ) from exc
    document: object = None
    try:
        if portable:
            # Compose nodes for presence alone: quoted/escaped string keys are decoded,
            # duplicate config mappings remain visible, and no numeric value is built.
            node = yaml.compose(payload, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
            if not isinstance(node, yaml.MappingNode):
                raise ValueError("the document is not a mapping")
            configs = [
                value
                for key, value in node.value
                if isinstance(key, yaml.ScalarNode) and key.value == "config"
            ]
            if not configs or any(not isinstance(value, yaml.MappingNode) for value in configs):
                raise ValueError("there is no config mapping")
            present = any(
                isinstance(key, yaml.ScalarNode) and key.value == setting
                for values in configs
                if isinstance(values, yaml.MappingNode)
                for key, _value in values.value
            )
            if not present:
                # No value from this pass can select a budget. An absent key follows
                # the code default and keeps unrelated preferences off the portable
                # parser import path. Scan all config mappings so a duplicate cannot
                # hide an override from the portable decoder's ambiguity check.
                return path, None
        else:
            document = yaml.load(payload, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
    except Exception as exc:
        # Preserve the delivery reader's behavior for parser failures, including deeply
        # nested documents. This pass only tests key presence for portable settings.
        raise ConfigSettingError(
            f"{display_segment(os.fsencode(path))} is not YAML; {fix}"
        ) from exc
    if not portable:
        values = (
            cast(dict[object, object], document).get("config")
            if isinstance(document, dict)
            else None
        )
        if not isinstance(values, dict):
            raise ConfigSettingError(
                f"{display_segment(os.fsencode(path))} has no config mapping; {fix}"
            )
        return path, cast(dict[object, object], values).get(setting)

    # Only a present override needs the full reader's public portable decoder.
    # Decode its value, including null, and validate the shared envelope.
    # Three interleaved fresh processes on macOS arm64/Python 3.14 (2026-11-30,
    # shared host) measured 27-52 ms absent, 23-76 ms for a 209-byte sparse config,
    # and 481-742 ms for a 192-byte override, chiefly parser imports. Only the
    # explicit override pays that import cost. Resolve once per inventory/source;
    # revision requests do this on a worker thread.
    from softschema.validate import parse_yaml_text

    try:
        document = parse_yaml_text(payload.decode("utf-8").removeprefix("\ufeff"))
        typed_values = configuration_values(document)
    except (ValueError, RecursionError) as exc:
        raise ConfigSettingError(f"{display_segment(os.fsencode(path))}: {exc}; {fix}") from exc
    if typed_values.get("format") != CONFIG_FORMAT:
        raise ConfigSettingError(
            f"{display_segment(os.fsencode(path))} has an unsupported configuration format; "
            "upgrade Metabrowser or repair its config format"
        )
    return path, typed_values.get(setting)


__all__ = [
    "CONFIG_CONTRACT_ID",
    "CONFIG_FORMAT",
    "CONFIG_METADATA",
    "configuration_values",
    "CONFIG_MAX_BYTES",
    "CONFIG_RECORD",
    "ConfigSettingError",
    "ConfigStorageError",
    "configured_value",
]
