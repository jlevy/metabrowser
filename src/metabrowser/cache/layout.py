"""The cache home format: its record, history, migrations, and future-format refusal.

``layout.yml`` names the directory semantics of the whole application home. This
module owns the current format, the ordered history of formats a release has written,
the migration from each historical format to the next, and the error an older client
raises when it meets a newer home. Migration holds the application-home lock, refuses a
future format before writing anything, publishes the layout after each step so an
interrupted chain resumes where it stopped.

``config.yml`` belongs to the user and lives in the independent configuration directory.
It is created once if absent and is never rewritten when the cache changes. Existing
settings and comments are preserved. Unreadable configuration is refused, never replaced.
"""

from __future__ import annotations

import os
import re
import secrets
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from io import StringIO
from pathlib import Path
from typing import Any, Final, Literal, cast

from frontmatter_format import new_yaml
from ruamel.yaml.error import YAMLError
from softschema.validate import parse_yaml_text

import metabrowser
from metabrowser.cache.atomic import (
    RecordError,
    parse_record,
    read_bytes_bounded,
    serialize_record,
    write_record_atomic,
)
from metabrowser.cache.contracts import parse_application_config
from metabrowser.cache.listing import ListingLimitError, list_private_directory
from metabrowser.cache.locks import (
    CACHE_USE_LOCK_PATH,
    application_cache_lock,
    require_same_cache_root,
)
from metabrowser.cache.mount_locality import require_sqlite_wal_safe
from metabrowser.cache.paths import (
    CONFIG_MAX_BYTES,
    CONFIG_RECORD,
    LAYOUT_RECORD,
    REPOSITORY_STORES,
    SOURCES,
    STAGING,
)
from metabrowser.cache.probe import ProbeReport, probe_application_cache
from metabrowser.cache.reclaim import SweepReport, sweep_staging
from metabrowser.cache.records import (
    CACHE_LAYOUT_CONTRACT_ID,
    LAYOUT_FORMAT_PATTERN,
    ApplicationConfig,
    CacheLayout,
)
from metabrowser.cache.store_rename import (
    LEGACY_REPOSITORY_STORES,
    OlderReleaseBusyError,
    rename_legacy_names,
)
from metabrowser.config_file import CONFIG_FORMAT, CONFIG_METADATA, configuration_values
from metabrowser.dir_lock import DirLock, DirLockTimeoutError
from metabrowser.home import (
    CACHEDIR_TAG_CONTENT,
    CACHEDIR_TAG_PATH,
    F01_DIRECTORIES,
    SharedEntryPolicy,
    _open_file_entry,
    _write_all,
    application_cache,
    configuration_directory,
    ensure_home,
    ensure_private_directory,
    ensure_storage_root,
    validate_storage_separation,
    write_private_file_atomic,
)
from metabrowser.storage_lease import retain_cache_use

LAYOUT_FORMAT: Final = "f04"
CONFIG_FORMAT_HISTORY: Final[tuple[str, ...]] = (CONFIG_FORMAT,)
# Every format a released Metabrowser has written, oldest first, ending with the current
# one. Adding a format appends it here and adds the migration from its predecessor.
# ``f02`` names each repository store by a readable key where ``f01`` spelled the whole
# digest of its identity, and ``f03`` shortens that key, and a source's slug, to single-dash
# words and a base-36 suffix where ``f02`` joined them with ``--`` and spelled the suffix
# in hexadecimal, and moves the stores from ``repository-stores`` to ``repos``
# (``store_rename``). ``f04`` requires a cache use lease before accessing any payload.
FORMAT_HISTORY: Final[tuple[str, ...]] = ("f01", "f02", "f03", LAYOUT_FORMAT)

type Migration = Callable[[Path], None]


# The migration from each historical format to the next one in FORMAT_HISTORY.
#
# One function does both renames, because an entry named as ``f01`` or as ``f02`` is renamed
# straight to its ``f03`` name. The step from ``f02`` of a home that was ``f01`` finds
# nothing left to rename.
def _lease_aware_layout(home: Path) -> None:
    # Migration already holds the shared lease. This is a gate change with no renames.
    retain_cache_use(home)


MIGRATIONS: Final[Mapping[str, Migration]] = {
    "f01": rename_legacy_names,
    "f02": rename_legacy_names,
    "f03": _lease_aware_layout,
}


class FutureLayoutFormatError(Exception):
    """Cache or configuration uses a format newer than this release reads."""

    def __init__(
        self, found: str, supported: str, *, storage: Literal["cache", "configuration"] = "cache"
    ) -> None:
        override = (
            "METABROWSER_CONFIG_DIR" if storage == "configuration" else "METABROWSER_CACHE_DIR"
        )
        super().__init__(
            f"This Metabrowser {storage} directory uses format {found}, and this release reads "
            f"formats up to {supported}. Upgrade Metabrowser. For an unpinned PyPI install "
            "managed by uv, run 'uv tool upgrade metabrowser'. For a pinned install, repeat "
            "the install command with a compatible version. If only a development build "
            f"supports the newer format, use that build. To keep this CLI, set {override} to a "
            "separate directory."
        )
        self.found: str = found
        self.supported: str = supported
        self.storage: Literal["cache", "configuration"] = storage


class LayoutError(Exception):
    """The layout or config cannot be read or adopted; nothing was changed.

    ``str()`` names no path; ``path`` is for local logs.
    """

    def __init__(self, message: str, path: Path) -> None:
        super().__init__(message)
        self.path: Path = path


class ConfigurationError(LayoutError):
    """Configuration cannot be read; the CLI can name its path and recovery step."""


class ConfigurationIOError(LayoutError):
    """Reading or creating configuration failed at the filesystem boundary."""

    def __init__(self, error: OSError, path: Path, *, operation: Literal["read", "create"]) -> None:
        if isinstance(error, DirLockTimeoutError):
            reason = "another Metabrowser process held the configuration lock"
        else:
            reason = os.strerror(error.errno) if error.errno is not None else "filesystem error"
        super().__init__(reason, path)
        self.operation: Literal["read", "create"] = operation


@dataclass(frozen=True, slots=True)
class LayoutOutcome:
    """What :func:`migrate_layout` found and published."""

    layout: CacheLayout
    config: ApplicationConfig
    previous_format: str | None
    migrated_through: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CacheHome:
    """An application home verified, migrated, and swept for use."""

    home: Path
    layout: CacheLayout
    config: ApplicationConfig
    probe: ProbeReport
    sweep: SweepReport


def format_number(value: str) -> int:
    """Return the ordinal of a format spelling such as ``f01``."""

    if re.fullmatch(LAYOUT_FORMAT_PATTERN, value) is None:
        raise ValueError(f"not a layout format: {value!r}")
    return int(value[1:])


def _refuse_future(
    found: object, history: Sequence[str], *, storage: Literal["cache", "configuration"] = "cache"
) -> None:
    if not isinstance(found, str):
        return
    try:
        number = format_number(found)
    except ValueError:
        return
    if number > format_number(history[-1]):
        raise FutureLayoutFormatError(found, history[-1], storage=storage)


def _parse_yaml(payload: bytes, path: Path, what: str) -> dict[str, Any]:
    try:
        document = parse_yaml_text(payload.decode("utf-8").removeprefix("\ufeff"))
    except (UnicodeDecodeError, ValueError) as error:
        raise LayoutError(f"{what} is not portable YAML", path) from error
    if not isinstance(document, dict):
        raise LayoutError(f"{what} is not a YAML mapping", path)
    return cast(dict[str, Any], document)


def read_layout(
    home: Path,
    *,
    history: Sequence[str] = FORMAT_HISTORY,
    shared: SharedEntryPolicy = "repair",
) -> CacheLayout | None:
    """Read ``layout.yml``; ``None`` when the home has none yet.

    A format newer than *history* raises :class:`FutureLayoutFormatError` before the
    record is held to this release's contract, so a newer layout is never reported as
    damage. *shared* follows :func:`~metabrowser.cache.atomic.read_bytes_bounded`, so a
    read route can refuse a shared record instead of repairing it.
    """
    payload = _read_layout_payload(home, history=history, shared=shared)
    if payload is None:
        return None
    path = home / LAYOUT_RECORD
    try:
        layout = parse_record(payload, CACHE_LAYOUT_CONTRACT_ID, path)
    except RecordError as error:
        raise LayoutError(str(error), path) from error
    assert isinstance(layout, CacheLayout)
    return layout


def check_layout_format(home: Path) -> None:
    """Check for a newer cache format without changing permissions or loading schemas."""
    _read_layout_payload(home, history=FORMAT_HISTORY, shared="keep")


def _read_layout_payload(
    home: Path, *, history: Sequence[str], shared: SharedEntryPolicy
) -> bytes | None:
    path = home / LAYOUT_RECORD
    try:
        payload = read_bytes_bounded(home, LAYOUT_RECORD, shared=shared)
    except FileNotFoundError:
        return None
    except RecordError as error:
        raise LayoutError(str(error), path) from error
    document = _parse_yaml(payload, path, "layout.yml")
    envelope = document.get("layout")
    if isinstance(envelope, dict):
        _refuse_future(cast(dict[str, object], envelope).get("format"), history)
    return payload


def read_config(
    home: Path,
    *,
    history: Sequence[str] = CONFIG_FORMAT_HISTORY,
    shared: SharedEntryPolicy = "repair",
) -> ApplicationConfig | None:
    """Read and validate the complete user-owned config, without writing defaults."""
    values = read_config_values(home, history=history, shared=shared)
    if values is None:
        return None
    path = home / CONFIG_RECORD
    try:
        return parse_application_config(values)
    except ValueError as error:
        raise ConfigurationError(str(error), path) from error


def read_config_values(
    home: Path,
    *,
    history: Sequence[str] = CONFIG_FORMAT_HISTORY,
    shared: SharedEntryPolicy = "repair",
    repair_setting: str | None = None,
) -> dict[str, Any] | None:
    """Read a bounded config envelope and refuse future formats; None when absent.

    A setting writer may repair its own value before parsing the complete record.
    Every caller must validate values with ``parse_application_config`` before use.

    Keep validation and I/O failures distinct so a CLI can suggest a reset only for
    malformed data. A future format keeps its upgrade guidance. *shared* follows
    :func:`read_layout`.
    """

    path = home / CONFIG_RECORD
    try:
        payload = read_bytes_bounded(home, CONFIG_RECORD, max_bytes=CONFIG_MAX_BYTES, shared=shared)
    except FileNotFoundError:
        return None
    except RecordError as error:
        raise ConfigurationError(str(error), path) from error
    except OSError as error:
        raise ConfigurationIOError(error, path, operation="read") from error
    if repair_setting is not None:
        # A targeted repair may remove a value outside portable YAML's integer domain.
        # Parse with duplicate-key and alias rejection, remove only that leaf, then hold
        # the entire remaining document to the same portable envelope contract below.
        try:
            writer = new_yaml(typ="rt", allow_aliases=False, suppress_vals=None)
            repairing = writer.load(payload.decode("utf-8").removeprefix("\ufeff"))
            if isinstance(repairing, dict) and isinstance(repairing.get("config"), dict):
                repairing["config"].pop(repair_setting, None)
            stream = StringIO()
            writer.dump(repairing, stream)
            payload = stream.getvalue().encode("utf-8")
        except (YAMLError, ValueError, RecursionError) as error:
            raise ConfigurationError(
                "config.yml cannot be parsed for a setting repair", path
            ) from error
    try:
        document = _parse_yaml(payload, path, "config.yml")
    except LayoutError as error:
        raise ConfigurationError(str(error), path) from error
    values = document.get("config")
    if isinstance(values, dict):
        _refuse_future(
            cast(dict[str, object], values).get("format"), history, storage="configuration"
        )
    try:
        return configuration_values(document)
    except ValueError as error:
        raise ConfigurationError(
            "config.yml has an invalid softschema header or config mapping", path
        ) from error


def serialize_config(config: ApplicationConfig) -> bytes:
    """Serialize config with its header and every setting it carries."""

    document = {"softschema": dict(CONFIG_METADATA), "config": config.model_dump(mode="json")}
    parse_application_config(document["config"])
    stream = StringIO()
    writer = new_yaml(typ="safe", allow_aliases=False, suppress_vals=None)
    # Keep the header first and the user's settings in the order they wrote them.
    writer.representer.sort_base_mapping_type_on_output = False  # pyright: ignore[reportAttributeAccessIssue]
    writer.dump(document, stream)
    text = stream.getvalue()
    if parse_yaml_text(text) != document:
        raise ValueError("config.yml holds values that do not survive portable YAML")
    return text.encode()


def serialize_config_setting(
    home: Path, config: ApplicationConfig, name: str, value: int | str | bool | None
) -> bytes:
    """Serialize one intentional setting edit, retaining the user's other YAML and comments.

    The caller holds the configuration directory's lock and validates the full record
    first. Only this setting changes; a missing file gets the standard envelope.
    """
    try:
        previous = read_bytes_bounded(home, CONFIG_RECORD, max_bytes=CONFIG_MAX_BYTES)
    except FileNotFoundError:
        return serialize_config(config)
    writer = new_yaml(typ="rt", allow_aliases=False, suppress_vals=None)
    document = writer.load(previous.decode("utf-8").removeprefix("\ufeff"))
    values = document["config"]
    if value is None:
        values.pop(name, None)
    else:
        values[name] = value
    stream = StringIO()
    writer.dump(document, stream)
    payload = stream.getvalue().encode("utf-8")
    parsed = _parse_yaml(payload, home / CONFIG_RECORD, "config.yml")
    parse_application_config(parsed["config"])
    if len(payload) > CONFIG_MAX_BYTES:
        raise ConfigurationError("updated config.yml exceeds its size bound", home / CONFIG_RECORD)
    return payload


def ensure_configuration(*, version: str) -> ApplicationConfig:
    """Create missing configuration once, independently of the cache layout.

    Uses :class:`~metabrowser.dir_lock.DirLock` and lock-free atomic create-only
    publication so ``~/.config/metabrowser/config.yml`` initializes cleanly with zero
    ``flock`` system calls even when ``$HOME`` lives on NFS.
    """
    from metabrowser.user_settings import CONFIG_LOCK_DIR

    directory = configuration_directory()
    config = read_config(directory)
    if config is not None:
        return config
    path = directory / CONFIG_RECORD
    try:
        ensure_storage_root(directory)
    except OSError as error:
        raise ConfigurationIOError(error, path, operation="create") from error
    try:
        with DirLock(directory, CONFIG_LOCK_DIR):
            existing = read_config(directory)
            if existing is not None:
                return existing
            config = ApplicationConfig(format=CONFIG_FORMAT, written_by=version, upgrades=[])
            payload = serialize_config(config)
            try:
                write_private_file_atomic(
                    directory, CONFIG_RECORD, payload, replace=False, lock_temporaries=False
                )
            except FileExistsError as error:
                existing = read_config(directory)
                if existing is None:
                    raise LayoutError(
                        "configuration disappeared during initialization",
                        directory / CONFIG_RECORD,
                    ) from error
                return existing
    except (DirLockTimeoutError, OSError) as error:
        raise ConfigurationIOError(error, path, operation="create") from error
    return config


def _has_durable_entries(home: Path) -> bool:
    """Whether the cache holds data a layout would have to describe.

    Staging is disposable in every format, so a crash that left it behind before the
    first layout was published does not block creating it. Each directory is
    listed through the verified, no-follow path the read routes use, so a link where one
    of them belongs is refused with a typed, path-free
    :class:`~metabrowser.home.PrivateStorageError` instead of being followed out of the
    home. ``keep`` leaves an over-shared directory to the repairing writes that follow.
    """

    # A home whose stores are still in the directory ``f01`` and ``f02`` named has data too.
    for directory in (SOURCES, REPOSITORY_STORES, LEGACY_REPOSITORY_STORES):
        try:
            if list_private_directory(home, directory, max_entries=0, shared="keep"):
                return True
        except FileNotFoundError:
            continue
        except ListingLimitError:
            return True
    return False


def _refuse_unrecognized_entries(home: Path) -> None:
    if _has_durable_entries(home):
        raise LayoutError(
            "the cache has entries but no layout.yml, so their format is "
            "unknown. Move the cache directory aside, or set METABROWSER_CACHE_DIR to a "
            "different directory",
            home / LAYOUT_RECORD,
        )


def retain_cache_for_read(home: Path, *, layout: CacheLayout | None = None) -> bool:
    """Retain a present lease without writing. An uninitialized or legacy home may lack one."""

    if layout is None:
        layout = read_layout(home, shared="keep")
    if (layout is None or layout.format != LAYOUT_FORMAT) and not os.path.lexists(
        home / CACHE_USE_LOCK_PATH
    ):
        return False
    try:
        retain_cache_use(home)
    except FileNotFoundError as error:
        if layout is not None and layout.format == LAYOUT_FORMAT:
            raise LayoutError(
                "the initialized cache is missing its use lock", home / CACHE_USE_LOCK_PATH
            ) from error
        return False
    return True


def preflight_layout(home: Path, *, history: Sequence[str] = FORMAT_HISTORY) -> CacheLayout | None:
    """Refuse unknown data before locks, skeleton creation, probes, or mode repairs.

    ``keep`` leaves a merely over-shared home to the ordinary repairing path, but a
    record this process cannot read at all — a link, a second hard link, or permissions
    that deny its owner — raises :class:`~metabrowser.home.PrivateStorageError` here.
    That record is what would have said whether the home may be adopted, so answering
    with it is the whole point of reading before anything is created or repaired.
    """

    validate_storage_separation(home)
    layout = read_layout(home, history=history, shared="keep")
    read_config(configuration_directory(), shared="keep")
    if layout is None:
        retain_cache_for_read(home, layout=layout)
        if _has_durable_entries(home):
            # A concurrent opener may have written layout.yml and published a source
            # between read_layout() above and scanning durable entries here.
            layout = read_layout(home, history=history, shared="keep")
            if layout is None:
                _refuse_unrecognized_entries(home)
    if layout is not None and layout.format not in history:
        raise LayoutError(
            f"layout.yml names format {layout.format}, which no Metabrowser release wrote",
            home / LAYOUT_RECORD,
        )
    return layout


def _retain_for_open(home: Path, layout: CacheLayout | None) -> None:
    ensure_storage_root(home)
    # The enclosing lock directory may predate the lease. Its modes can be repaired
    # without unlinking or modifying the stable lease inode inside it.
    ensure_private_directory(home, "locks")
    if layout is not None and layout.format == LAYOUT_FORMAT:
        retain_cache_for_read(home, layout=layout)
    else:
        retain_cache_use(home, create=True)


def migrate_layout(
    home: Path,
    *,
    version: str | None = None,
    history: Sequence[str] = FORMAT_HISTORY,
    migrations: Mapping[str, Migration] = MIGRATIONS,
) -> LayoutOutcome:
    """Bring the home to the current format under the application-home lock.

    Configuration is initialized independently in the configuration directory and is
    never rewritten by cache migration. A new cache receives ``layout.yml``; an older
    cache runs each migration in *history* order. A future layout or config raises
    :class:`FutureLayoutFormatError` before anything is written; a home with cache
    entries but no layout raises :class:`LayoutError` rather than adopting them.
    """

    version = metabrowser.__version__ if version is None else version
    current = history[-1]
    validate_storage_separation(home)
    require_sqlite_wal_safe(home)
    previous_layout = preflight_layout(home, history=history)
    _retain_for_open(home, previous_layout)
    config = ensure_configuration(version=version)
    with application_cache_lock(home):
        layout = read_layout(home, history=history)
        if layout is None:
            _refuse_unrecognized_entries(home)
            layout = CacheLayout(format=current, created_by=version)
            write_record_atomic(
                home, LAYOUT_RECORD, layout, CACHE_LAYOUT_CONTRACT_ID, replace=False
            )
            return LayoutOutcome(layout, config, None, ())
        previous = layout.format
        if previous not in history:
            raise LayoutError(
                f"layout.yml names format {previous}, which no Metabrowser release wrote",
                home / LAYOUT_RECORD,
            )
        migrated: list[str] = []
        start = history.index(previous)
        for source, target in zip(history[start:], history[start + 1 :], strict=False):
            migration = migrations.get(source)
            if migration is None:
                raise RuntimeError(f"no migration from layout format {source} to {target}")
            try:
                migration(home)
            except OlderReleaseBusyError as error:
                # Nothing was renamed and the layout is as it was, so the next open retries.
                raise LayoutError(str(error), home / "locks/stores") from error
            layout = CacheLayout(format=target, created_by=layout.created_by)
            write_record_atomic(home, LAYOUT_RECORD, layout, CACHE_LAYOUT_CONTRACT_ID)
            migrated.append(target)
        return LayoutOutcome(layout, config, previous, tuple(migrated))


def open_cache(home: Path | None = None, *, version: str | None = None) -> CacheHome:
    """Prepare the application home for cache use.

    Resolves the home when none is given, creates or verifies its owner-only skeleton and
    ``CACHEDIR.TAG``, probes its locks and publication, migrates its layout, and runs the
    startup sweep of ``staging/``. It never deletes a published store.
    Ordinary local browsing never calls this. Read routes do not.
    """

    home = application_cache() if home is None else home
    validate_storage_separation(home)
    require_sqlite_wal_safe(home)
    layout = preflight_layout(home)
    _retain_for_open(home, layout)
    ensure_home(home)
    probe = probe_application_cache(home)
    outcome = migrate_layout(home, version=version)
    sweep = sweep_staging(home)
    return CacheHome(home, outcome.layout, outcome.config, probe, sweep)


def write_admitted_layout(home: Path, *, previous: CacheLayout | None, root_fd: int) -> None:
    """Publish the empty layout after offline maintenance detached all legacy payloads."""

    from metabrowser.cache.maintenance_tree import CacheTree

    require_same_cache_root(home, root_fd)
    tree = CacheTree(home, root_fd)
    for relative in F01_DIRECTORIES:
        if relative:
            tree.make_directory(tuple(relative.split("/")))
    try:
        tag = tree.read_prefix((CACHEDIR_TAG_PATH,), len(CACHEDIR_TAG_CONTENT) + 1)
    except FileNotFoundError:
        tag = None
    version = metabrowser.__version__ if previous is None else previous.created_by
    layout = serialize_record(
        CacheLayout(format=LAYOUT_FORMAT, created_by=version), CACHE_LAYOUT_CONTRACT_ID
    )
    with tree.directory((STAGING,)) as staging_fd:
        if tag != CACHEDIR_TAG_CONTENT:
            _write_root_control(
                home,
                root_fd,
                staging_fd,
                CACHEDIR_TAG_PATH,
                CACHEDIR_TAG_CONTENT,
                replace=tag is not None,
            )
        _write_root_control(
            home, root_fd, staging_fd, LAYOUT_RECORD, layout, replace=previous is not None
        )
    require_same_cache_root(home, root_fd)


def _write_root_control(
    home: Path, root_fd: int, staging_fd: int, name: str, data: bytes, *, replace: bool
) -> None:
    from metabrowser.cache.maintenance_tree import _rename

    temporary = f".{name}.{secrets.token_hex(8)}.tmp"
    fd = _open_file_entry(
        staging_fd,
        temporary,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL,
        home / STAGING / temporary,
        shared="refuse",
    )
    try:
        _write_all(fd, data)
        os.fsync(fd)
        require_same_cache_root(home, root_fd)
        if replace:
            os.replace(temporary, name, src_dir_fd=staging_fd, dst_dir_fd=root_fd)
        else:
            _rename(staging_fd, temporary, root_fd, name)
        os.fsync(root_fd)
        os.fsync(staging_fd)
    finally:
        os.close(fd)
        with suppress(FileNotFoundError):
            os.unlink(temporary, dir_fd=staging_fd)


def open_plugin_cache(home: Path) -> None:
    """Make the plugin cache usable without a Git probe, startup sweep, or configuration."""

    validate_storage_separation(home)
    require_sqlite_wal_safe(home)
    layout = read_layout(home, shared="keep")
    retained = retain_cache_for_read(home, layout=layout)
    # A plugin can work with released cache layouts while a later repository open
    # performs their store migration. A fresh plugin home gets the common ownership
    # marker. Older unmarked plugin homes remain subject to offline admission checks.
    if not retained:
        _retain_for_open(home, layout)
    if layout is not None:
        return
    with application_cache_lock(home):
        if read_layout(home, shared="keep") is None and _can_mark_plugin_home(home):
            ensure_home(home)
            layout = CacheLayout(format=LAYOUT_FORMAT, created_by=metabrowser.__version__)
            write_record_atomic(
                home, LAYOUT_RECORD, layout, CACHE_LAYOUT_CONTRACT_ID, replace=False
            )


def _can_mark_plugin_home(home: Path) -> bool:
    try:
        names = list_private_directory(home, "", max_entries=1)
        locks = list_private_directory(home, "locks", max_entries=2)
    except ListingLimitError:
        return False
    # Do not claim a pre-existing unmarked directory by writing an ownership marker
    # alongside data we have not verified. Concurrent SDK opens share the home lock.
    return names == ("locks",) and locks == ("home.lock", "use.lock")


__all__ = [
    "FORMAT_HISTORY",
    "LAYOUT_FORMAT",
    "LAYOUT_FORMAT_PATTERN",
    "MIGRATIONS",
    "CacheHome",
    "ConfigurationError",
    "ConfigurationIOError",
    "FutureLayoutFormatError",
    "LayoutError",
    "LayoutOutcome",
    "Migration",
    "check_layout_format",
    "format_number",
    "migrate_layout",
    "open_cache",
    "open_plugin_cache",
    "preflight_layout",
    "read_config",
    "read_layout",
    "retain_cache_for_read",
    "serialize_config",
    "write_admitted_layout",
]
