"""``config.yml``, the user-owned configuration: its name, the bound on its size, and the
reader of one setting.

Two kinds of reader share these. ``cache/layout.py`` reads the whole record through its
contract (``ApplicationConfig`` in ``cache/records.py``). :func:`configured_setting` reads
one setting from its ``config`` mapping without loading the cache package, which a
folder's server and a client mode never import beyond its route table
(``tests/test_plugin_public_api.py``): :mod:`metabrowser.open_in` reads the settings
``metab --present`` needs with it, and ``inventory_engine/selection.py`` the inventory
provider. ``cache/paths.py`` names them with the rest of the layout. The file lives in
``configuration_directory()`` (``metabrowser.home``).
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Final, cast

from metabrowser.invisible_chars import display_segment

CONFIG_RECORD: Final = "config.yml"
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
# and a mode that opens an inventory read their one setting within the same bound
# (`configured_setting`).
CONFIG_MAX_BYTES: Final = 16 * 1024


def _shown(path: Path) -> str:
    return display_segment(os.fsencode(path))


def configured_setting(
    setting: str,
    *,
    error: Callable[[str], Exception],
    fix: str,
    otherwise: str,
    directory: Path | None = None,
) -> tuple[Path, object]:
    """``config.yml``'s path, as a person reads it, and the value of *setting* in its
    ``config`` mapping.

    *directory* is the configuration directory, ``configuration_directory()`` when
    ``None``. No directory, no file, and a file without the setting all give ``None`` for
    the value. Raises what *error* makes of a message when the file cannot be read or is
    not YAML with a ``config`` mapping: one about the file ends with *fix*, and one about
    where it is kept with the sentence *otherwise*. A caller checks the value itself.

    It reads the file within :data:`CONFIG_MAX_BYTES` through the owner-only helper the
    full reader uses, and changes nothing on disk. It checks only the ``config`` mapping:
    the softschema header and the record's other fields are the full reader's to check,
    which it does when the cache is next opened and names the file then.
    """

    # Imported here: only a setting that no flag or variable gives reads the file, and the
    # owner-only helpers are nothing else `--present` needs.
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
        raise error(f"{exc} {otherwise}") from exc
    path = home / CONFIG_RECORD
    try:
        payload = read_private_file_bounded(
            home, CONFIG_RECORD, max_bytes=CONFIG_MAX_BYTES, shared="keep"
        )
    except FileNotFoundError:
        return path, None
    except PrivateFileTooLargeError as exc:
        raise error(
            f"{_shown(path)} is larger than {CONFIG_MAX_BYTES} bytes, so it is not read; {fix}"
        ) from exc
    except PrivateStorageError as exc:
        raise error(f"{exc} {otherwise}") from exc
    except OSError as exc:
        why = exc.strerror or "it cannot be read"
        raise error(f"{_shown(path)} cannot be read ({why}); {fix}") from exc
    try:
        document: object = yaml.load(payload, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
    except Exception as exc:
        # PyYAML raises its YAMLError for text it cannot parse, and RecursionError, among
        # others, for a document nested past the interpreter's limit: each one means
        # this file holds no setting to read.
        raise error(f"{_shown(path)} is not YAML; {fix}") from exc
    values = (
        cast(dict[object, object], document).get("config") if isinstance(document, dict) else None
    )
    if not isinstance(values, dict):
        raise error(f"{_shown(path)} has no config mapping; {fix}")
    return path, cast(dict[object, object], values).get(setting)


__all__ = ["CONFIG_MAX_BYTES", "CONFIG_RECORD", "configured_setting"]
