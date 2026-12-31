"""The application-home resolver, the ``f01`` skeleton, and its separation from browsing.

Every home here is temporary. The browsing tests point ``METABROWSER_CACHE_DIR`` at a missing,
a permissive, and a symlinked directory, run ordinary local browsing both in process and
as a real ``metab`` subprocess, and prove the cache root was never resolved,
validated, or created.
"""

from __future__ import annotations

import errno
import json
import os
import re
import stat
import subprocess
import sys
import textwrap
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from metabrowser import home as home_module
from metabrowser import recent_targets
from metabrowser.cache import layout as layout_module
from metabrowser.cache.atomic import write_record_atomic
from metabrowser.cache.layout import (
    FORMAT_HISTORY,
    LAYOUT_FORMAT,
    MIGRATIONS,
    FutureLayoutFormatError,
    LayoutError,
    format_number,
    migrate_layout,
    open_cache,
    read_config,
    read_layout,
)
from metabrowser.cache.locks import application_cache_lock
from metabrowser.cache.paths import CONFIG_MAX_BYTES
from metabrowser.cache.records import CacheLayout
from metabrowser.cli.app import create_cli
from metabrowser.home import (
    CACHEDIR_TAG_CONTENT,
    CACHEDIR_TAG_SIGNATURE,
    DEFAULT_CACHE_NAME,
    F01_DIRECTORIES,
    METABROWSER_CACHE_DIR_ENV,
    PrivateStorageError,
    PrivateStorageViolation,
    StorageDirectoryError,
    application_cache,
    configuration_directory,
    ensure_home,
    write_private_file_atomic,
)
from tests.cache_home_fixture import (
    ALIASED_AT,
    FLASK_HTTPS,
    FLASK_STORE,
    ORPHAN_STORE,
    _attach,
    _stage_and_publish_source,
    _stage_and_publish_store,
)
from tests.golden_harness import run_metab
from tests.held_port import listener_on

posix_only = pytest.mark.skipif(os.name != "posix", reason="owner-only storage is POSIX-only")
skip_as_root = pytest.mark.skipif(
    os.name == "posix" and os.geteuid() == 0,
    reason="root is never denied by modes, so a denial cannot be staged",
)
CHILD_TIMEOUT = 50


def _mode(path: Path) -> int:
    return stat.S_IMODE(os.lstat(path).st_mode)


def _content(path: Path, mode: int) -> object:
    """What an entry holds: a link's target, a file's bytes, or nothing for a directory."""

    if stat.S_ISLNK(mode):
        return os.readlink(path)
    if not stat.S_ISREG(mode):
        return None
    try:
        return path.read_bytes()
    except OSError as error:
        return type(error).__name__


def _snapshot(root: Path) -> dict[str, tuple[int, int, object]]:
    """Every entry below *root* (links not followed) with its mode, inode, and content."""

    status = os.lstat(root)
    entries: dict[str, tuple[int, int, object]] = {".": (status.st_mode, status.st_ino, None)}
    for path in sorted(root.rglob("*")):
        status = os.lstat(path)
        entries[str(path.relative_to(root))] = (
            status.st_mode,
            status.st_ino,
            _content(path, status.st_mode),
        )
    return entries


# ── Resolution ─────────────────────────────────────────────────────


def test_the_default_home_is_dot_metabrowser_in_the_user_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))

    assert application_cache({}) == tmp_path / DEFAULT_CACHE_NAME
    assert not (tmp_path / DEFAULT_CACHE_NAME).exists()


def test_metabrowser_home_overrides_the_default_without_touching_it(tmp_path: Path) -> None:
    chosen = tmp_path / "missing" / "home"

    assert application_cache({METABROWSER_CACHE_DIR_ENV: str(chosen)}) == chosen
    assert not (tmp_path / "missing").exists()


def test_the_process_environment_is_the_default_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(METABROWSER_CACHE_DIR_ENV, str(tmp_path / "home"))

    assert application_cache() == tmp_path / "home"


@pytest.mark.parametrize("value", ["", "relative/home", "~/home", "/tmp/../home"])
def test_an_unusable_metabrowser_home_is_refused_rather_than_ignored(value: str) -> None:
    with pytest.raises(StorageDirectoryError, match="METABROWSER_CACHE_DIR"):
        application_cache({METABROWSER_CACHE_DIR_ENV: value})


# ── Skeleton ───────────────────────────────────────────────────────


@posix_only
def test_ensure_home_creates_the_private_f01_skeleton_and_cachedir_tag(tmp_path: Path) -> None:
    home = tmp_path / "home"

    cache_root = ensure_home(home)

    assert cache_root == home
    assert _mode(home) == 0o700
    for directory in F01_DIRECTORIES:
        assert (home / directory).is_dir(), directory
        assert _mode(home / directory) == 0o700, directory
    tag = home / "CACHEDIR.TAG"
    assert tag.read_bytes() == CACHEDIR_TAG_CONTENT
    assert tag.read_bytes().startswith(CACHEDIR_TAG_SIGNATURE)
    assert _mode(tag) == 0o600
    assert not (_config_root() / "config.yml").exists()
    assert not (home / "layout.yml").exists()


@posix_only
def test_ensure_home_is_idempotent_and_keeps_a_valid_tag(tmp_path: Path) -> None:
    home = tmp_path / "home"
    ensure_home(home)
    tag = home / "CACHEDIR.TAG"
    write_private_file_atomic(home, "CACHEDIR.TAG", CACHEDIR_TAG_SIGNATURE + b"\n# mine\n")
    before = _snapshot(home)

    ensure_home(home)

    assert _snapshot(home) == before
    assert tag.read_bytes().endswith(b"# mine\n")


@posix_only
@pytest.mark.parametrize("content", [b"", b"Signature: 00000000\n"], ids=["torn", "foreign"])
def test_ensure_home_replaces_a_tag_without_the_signature(tmp_path: Path, content: bytes) -> None:
    home = tmp_path / "home"
    ensure_home(home)
    write_private_file_atomic(home, "CACHEDIR.TAG", content)

    ensure_home(home)

    assert (home / "CACHEDIR.TAG").read_bytes() == CACHEDIR_TAG_CONTENT


@posix_only
def test_ensure_home_refuses_a_permissive_home_without_repairing_it(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    home.chmod(0o755)

    with pytest.raises(PrivateStorageError) as refused:
        ensure_home(home)

    assert refused.value.violation is PrivateStorageViolation.PERMISSIVE
    assert _mode(home) == 0o755
    assert list(home.iterdir()) == []


# ── Local browsing never touches the application cache ─────────────


def _browsing_root(tmp_path: Path) -> Path:
    root = tmp_path / "browse"
    root.mkdir()
    (root / "README.md").write_text("# Local\n")
    return root


def _home_variants(tmp_path: Path) -> dict[str, Path]:
    permissive = tmp_path / "permissive-home"
    permissive.mkdir()
    permissive.chmod(0o777)
    target = tmp_path / "symlink-target"
    target.mkdir()
    target.chmod(0o755)
    link = tmp_path / "symlinked-home"
    link.symlink_to(target, target_is_directory=True)
    return {
        "missing": tmp_path / "missing-home",
        "permissive": permissive,
        "symlinked": link,
    }


# Nothing a folder's server does may call these at all.
_FORBIDDEN_CALLS = ("application_cache", "ensure_home", "validate_private_home")
# These reach the cache and the configuration directory alike. Serving a folder writes
# only its recent target there; inventory construction may read its operator config.
# Refuse every cache call and every configuration write outside the recent targets.
# What a folder's serve may name in the configuration directory: the directory itself,
# the list, its lock, and the temporary file an atomic write of the list renames.
_RECENT_TARGET_ENTRY = re.compile(
    "|".join(
        (
            "",
            re.escape(recent_targets.STORE_FILE),
            re.escape(recent_targets.LOCK_DIR),
            rf"\.{re.escape(recent_targets.STORE_FILE)}\.[0-9a-f]{{16}}\.tmp",
        )
    )
)
_FORBIDDEN_FOR_THE_CACHE = (
    "ensure_private_directory",
    "open_private_file",
    "write_private_file_atomic",
)


@pytest.mark.parametrize("variant", ["missing", "permissive", "symlinked"])
def test_local_browsing_in_process_never_calls_the_application_cache(
    tmp_path: Path,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
    variant: str,
) -> None:
    """Serving, ``--api``, and ``--show`` on a folder leave the cache alone, whatever it is.

    The one thing a folder's server writes outside its root is its recent target, in the
    configuration directory, which is kept apart here so that everything else, the cache
    and the served folder included, is compared entry for entry.
    """

    root = _browsing_root(tmp_path)
    chosen = _home_variants(tmp_path)[variant]
    config = tmp_path_factory.mktemp("configuration") / "metabrowser"
    monkeypatch.setenv(METABROWSER_CACHE_DIR_ENV, str(chosen))
    monkeypatch.setenv("METABROWSER_CONFIG_DIR", str(config))
    # The suite runs with recording off; here the record is part of what is checked.
    monkeypatch.setenv(recent_targets.RECORD_ENV, "1")
    before = _snapshot(tmp_path)
    calls: list[str] = []

    def forbid(name: str) -> Any:
        def refuse(*_args: object, **_kwargs: object) -> Any:
            calls.append(name)
            raise AssertionError(f"local browsing called metabrowser.home.{name}")

        return refuse

    def forbid_for_the_cache(name: str) -> Any:
        real = getattr(home_module, name)

        def refuse_all_but_the_list(home: Path, *args: Any, **kwargs: Any) -> Any:
            if home == chosen or chosen in home.parents:
                calls.append(name)
                raise AssertionError(f"local browsing called metabrowser.home.{name} on the cache")
            entry = args[0] if args else kwargs.get("relative_path", "")
            flags = args[1] if len(args) > 1 else kwargs.get("flags")
            config_read = (
                name == "open_private_file"
                and entry == "config.yml"
                and flags in (os.O_RDONLY, os.O_RDONLY | os.O_NONBLOCK)
            )
            if home == config and not _RECENT_TARGET_ENTRY.fullmatch(entry) and not config_read:
                calls.append(f"{name}:{entry}")
                raise AssertionError(
                    f"local browsing called metabrowser.home.{name} for {entry!r} in the "
                    "configuration directory"
                )
            return real(home, *args, **kwargs)

        return refuse_all_but_the_list

    for name in _FORBIDDEN_CALLS:
        monkeypatch.setattr(home_module, name, forbid(name))
    for name in _FORBIDDEN_FOR_THE_CACHE:
        monkeypatch.setattr(home_module, name, forbid_for_the_cache(name))
        monkeypatch.setattr(recent_targets, name, getattr(home_module, name), raising=False)
    runner = CliRunner()
    cli: Any = create_cli()

    with (
        patch("metabrowser.cli.serve._QuietForceExitServer"),
        patch(
            "metabrowser.cli.serve.listen_on_available_local_port", return_value=listener_on(8411)
        ),
    ):
        served = runner.invoke(cli, ["serve", str(root), "--no-open"])
    recorded = recent_targets.read(config).targets
    api = runner.invoke(cli, ["api", "/api/tree?depth=1", "-C", str(root)])
    shown = runner.invoke(cli, ["show", "README.md", "-C", str(root)])

    assert served.exit_code == 0, served.output
    assert api.exit_code == 0, api.output
    assert shown.exit_code == 0, shown.output
    assert calls == []
    assert _snapshot(tmp_path) == before
    # The serve recorded its folder, and the two data modes recorded nothing.
    assert [(target.mode, target.root) for target in recorded] == [
        ("folder", recent_targets.recorded_path(root))
    ]
    assert recent_targets.read(config).targets == recorded
    # And it wrote nothing else there: no `config.yml`, no lingering lock dir, and no temporary file.
    assert sorted(entry.name for entry in config.iterdir()) == [
        recent_targets.STORE_FILE,
    ]


@posix_only
@pytest.mark.parametrize("variant", ["missing", "permissive", "symlinked"])
def test_metab_browsing_a_local_directory_loads_only_the_cache_route_table(
    tmp_path: Path, variant: str
) -> None:
    root = _browsing_root(tmp_path)
    chosen = _home_variants(tmp_path)[variant]
    before = _snapshot(tmp_path)
    script = textwrap.dedent(
        """
        import atexit, json, sys
        def report():
            loaded = sorted(
                name for name in sys.modules
                if name == "metabrowser.home" or name.startswith("metabrowser.cache")
            )
            sys.stderr.write("\\nloaded-modules:" + json.dumps(loaded) + "\\n")
        atexit.register(report)
        sys.argv = ["metab", *sys.argv[1:]]
        from metabrowser.cli.entrypoint import main
        main()
        """
    )
    environment = {**os.environ, METABROWSER_CACHE_DIR_ENV: str(chosen)}

    result = subprocess.run(
        [sys.executable, "-c", script, "api", "/api/tree?depth=1", "-C", str(root)],
        capture_output=True,
        text=True,
        env=environment,
        timeout=CHILD_TIMEOUT,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert '"tree"' in result.stdout
    loaded = json.loads(result.stderr.rpartition("loaded-modules:")[2])
    # The inventory reads its optional setting through home.py. Only a cache request
    # imports the cache beyond its route table, including contracts and the lender
    # whose reads of checkout files have no business on a plain folder.
    assert loaded == ["metabrowser.cache", "metabrowser.cache.routes", "metabrowser.home"]
    assert _snapshot(tmp_path) == before


@posix_only
@skip_as_root
@pytest.mark.parametrize(
    "variant",
    ["missing", "private", "permissive", "symlinked", "unreadable", "shared-file", "linked-file"],
)
def test_local_browsing_uses_only_available_private_operator_settings_without_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, variant: str
) -> None:
    from metabrowser.user_settings import INVENTORY_LIMIT, update_config_setting

    root = _browsing_root(tmp_path)
    # A served folder cannot supply the operator's setting, even with a matching name.
    (root / "config.yml").write_text("config: {inventory_max_files: 1}\n")
    (root / "another.txt").write_text("entry")
    config = tmp_path / "operator-config"
    if variant != "missing":
        update_config_setting("inventory_max_files", "2", directory=config)
    if variant == "permissive":
        config.chmod(0o755)
    elif variant == "symlinked":
        target = tmp_path / "private-target"
        config.rename(target)
        config.symlink_to(target, target_is_directory=True)
    elif variant == "shared-file":
        (config / "config.yml").chmod(0o644)
    elif variant == "linked-file":
        target = tmp_path / "operator-setting.yml"
        (config / "config.yml").rename(target)
        (config / "config.yml").symlink_to(target)
    monkeypatch.setenv("METABROWSER_CONFIG_DIR", str(config))
    cache = tmp_path / "missing-cache"
    monkeypatch.setenv(METABROWSER_CACHE_DIR_ENV, str(cache))
    # Snapshot the unreadable directory's content before denying access; its mode and
    # contents must both survive browsing and explicit inspection.
    before = _snapshot(tmp_path)
    if variant == "unreadable":
        config.chmod(0o000)
    try:
        result = run_metab(["api", "/api/index/meta", "-C", str(root), "--json"])
        assert result.exit_code == 0, result.stderr
        expected = 2 if variant == "private" else INVENTORY_LIMIT.default
        metadata = json.loads(result.stdout)
        assert metadata["max_files"] == expected
        assert metadata["indexed_files"] == (2 if variant == "private" else 3)
        assert metadata["truncated"] is (variant == "private")
        inspection = run_metab(["config", "show"])
        if variant in ("missing", "private"):
            assert inspection.exit_code == 0, inspection.stderr
        else:
            assert inspection.exit_code == 1
            assert "Check your configuration directory" in inspection.stderr
        if variant == "unreadable":
            assert _mode(config) == 0o000
    finally:
        if variant == "unreadable":
            config.chmod(0o700)
    assert _snapshot(tmp_path) == before
    assert not cache.exists()


# ── Layout format, migration, and config ───────────────────────────


_LAYOUT_HEADER = (
    "softschema:\n"
    "  contract: metabrowser.cache:CacheLayout/{version}\n"
    "  envelope: layout\n"
    "  status: enforced\n"
)
_CONFIG_HEADER = (
    "softschema:\n"
    "  contract: metabrowser.config:ApplicationConfig/v1\n"
    "  envelope: config\n"
    "  status: permissive\n"
)


@pytest.fixture
def cache_home(tmp_path: Path) -> Path:
    """A prepared skeleton whose home lock file exists, as after any earlier cache use.

    Taking a lock creates its lock file the first time; with that file present, a
    refused migration must leave every entry in the home exactly as it was.
    """

    home = tmp_path / "home"
    ensure_home(home)
    application_cache_lock(home).release()
    return home


def _write_layout(home: Path, fmt: str, *, version: str = "v1", extra: str = "") -> None:
    text = _LAYOUT_HEADER.format(version=version)
    text += f"layout:\n  format: {fmt}\n  created_by: 0.11.0\n{extra}"
    write_private_file_atomic(home, "layout.yml", text.encode())


def _config_root() -> Path:
    directory = configuration_directory()
    home_module.ensure_private_directory(directory)
    return directory


def _write_config(home: Path, body: str) -> None:
    write_private_file_atomic(_config_root(), "config.yml", (_CONFIG_HEADER + body).encode())


def _record_writes(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    writes: list[str] = []
    real_record = write_record_atomic
    real_file = write_private_file_atomic

    def record_write(home: Path, relative_path: str, *args: Any, **kwargs: Any) -> None:
        writes.append(relative_path)
        real_record(home, relative_path, *args, **kwargs)

    def file_write(home: Path, relative_path: str, *args: Any, **kwargs: Any) -> None:
        writes.append(relative_path)
        real_file(home, relative_path, *args, **kwargs)

    monkeypatch.setattr(layout_module, "write_record_atomic", record_write)
    monkeypatch.setattr(layout_module, "write_private_file_atomic", file_write)
    return writes


def test_the_current_format_ends_the_history_and_every_older_format_migrates() -> None:
    assert FORMAT_HISTORY[-1] == LAYOUT_FORMAT == "f04"
    assert set(MIGRATIONS) == set(FORMAT_HISTORY[:-1])
    assert [format_number(value) for value in FORMAT_HISTORY] == sorted(
        {format_number(value) for value in FORMAT_HISTORY}
    )


@posix_only
def test_a_new_cache_initializes_separate_configuration_and_layout(
    cache_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    writes = _record_writes(monkeypatch)

    outcome = migrate_layout(cache_home, version="0.11.0")

    assert writes == ["config.yml", "layout.yml"]
    assert outcome.layout == CacheLayout(format=LAYOUT_FORMAT, created_by="0.11.0")
    assert outcome.config.model_dump(mode="json") == {
        "format": "f01",
        "written_by": "0.11.0",
        "upgrades": [],
    }
    assert read_layout(cache_home) == outcome.layout
    assert read_config(configuration_directory()) == outcome.config
    assert (configuration_directory() / "config.yml").read_text().startswith("softschema:\n")
    assert _mode(configuration_directory() / "config.yml") == 0o600


@posix_only
def test_reopening_a_current_home_writes_nothing(
    cache_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    migrate_layout(cache_home, version="0.11.0")
    before = _snapshot(cache_home)
    writes = _record_writes(monkeypatch)

    outcome = migrate_layout(cache_home, version="0.12.0")

    assert writes == []
    assert outcome.previous_format == LAYOUT_FORMAT
    assert _snapshot(cache_home) == before


@posix_only
@pytest.mark.parametrize(
    ("setup", "supported"),
    [
        (lambda home: _write_layout(home, "f05"), "f04"),
        (lambda home: _write_layout(home, "f07", version="v3", extra="  shards: 256\n"), "f04"),
        (
            lambda home: (
                _write_layout(home, LAYOUT_FORMAT),
                _write_config(
                    home, "config:\n  format: f02\n  written_by: 0.13.0\n  upgrades: []\n"
                ),
            ),
            "f01",
        ),
    ],
    ids=["future-layout", "future-layout-contract", "future-config"],
)
def test_an_older_client_refuses_a_future_home_before_writing(
    cache_home: Path, setup: Callable[[Path], object], supported: str
) -> None:
    setup(cache_home)
    before = _snapshot(cache_home)
    contents = {
        path: (cache_home / path).read_bytes()
        for path in ("layout.yml", "config.yml")
        if (cache_home / path).exists()
    }

    with pytest.raises(FutureLayoutFormatError, match="Upgrade Metabrowser") as refused:
        migrate_layout(cache_home, version="0.11.0")

    assert refused.value.supported == supported
    assert "uv tool upgrade metabrowser" in str(refused.value)
    assert str(cache_home) not in str(refused.value)
    assert _snapshot(cache_home) == before
    assert all((cache_home / path).read_bytes() == data for path, data in contents.items())

    # Preparing the home for use reads the format before it creates or probes anything.
    with pytest.raises(FutureLayoutFormatError, match="Upgrade Metabrowser"):
        open_cache(cache_home, version="0.11.0")

    assert _snapshot(cache_home) == before
    assert all((cache_home / path).read_bytes() == data for path, data in contents.items())


@posix_only
@pytest.mark.parametrize("prepare", [open_cache, migrate_layout])
def test_a_shared_future_home_is_refused_before_its_modes_are_tightened(
    cache_home: Path,
    prepare: Callable[..., object],
) -> None:
    """The future-format answer must precede every change, repairs included."""

    _write_layout(cache_home, "f05")
    (cache_home / "locks").chmod(0o755)
    (cache_home / "layout.yml").chmod(0o644)
    before = _snapshot(cache_home)

    with pytest.raises(FutureLayoutFormatError, match="Upgrade Metabrowser"):
        prepare(cache_home, version="0.11.0")

    assert _snapshot(cache_home) == before


@posix_only
def test_a_shared_but_readable_home_is_still_repaired_and_then_prepared(
    cache_home: Path,
) -> None:
    """Only a future format precedes repair; an ordinary shared home is repaired.

    The preflight reads with ``keep``, which neither tightens nor refuses an over-shared
    entry, so every one of them must still be repaired by the reads that follow it.
    """

    (cache_home / "locks").chmod(0o755)

    open_cache(cache_home, version="0.11.0")

    assert stat.S_IMODE((cache_home / "locks").stat().st_mode) == 0o700

    shared = {"locks": 0o755, "layout.yml": 0o644}
    for entry, mode in shared.items():
        (cache_home / entry).chmod(mode)

    opened = open_cache(cache_home, version="0.11.0")

    assert opened.layout.format == LAYOUT_FORMAT
    assert {entry: _mode(cache_home / entry) for entry in shared} == {
        "locks": 0o700,
        "layout.yml": 0o600,
    }


@posix_only
@pytest.mark.parametrize("prepare", [open_cache, migrate_layout])
def test_a_future_home_that_was_never_prepared_stays_uncreated(
    tmp_path: Path, prepare: Callable[..., object]
) -> None:
    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    write_private_file_atomic(
        _config_root(),
        "config.yml",
        (
            _CONFIG_HEADER + "config:\n  format: f09\n  written_by: 0.99.0\n  upgrades: []\n"
        ).encode(),
    )
    before = _snapshot(home)

    with pytest.raises(FutureLayoutFormatError):
        prepare(home, version="0.11.0")

    assert _snapshot(home) == before
    assert not (home / "locks").exists()


@posix_only
def test_an_unreadable_config_is_refused_with_a_bounded_value_free_message(
    cache_home: Path,
) -> None:
    secret = "ghp-examplesecrettokenvalue"
    # Far more failures than are reported, and still inside the config bound, so this is
    # the bounded-reasons refusal rather than the one for an oversized record.
    upgrades = "".join(f'    - {{version: "{secret}", at: "{secret}"}}\n' for _ in range(150))
    body = f'config:\n  format: f01\n  written_by: "{secret}"\n  upgrades:\n{upgrades}'
    _write_config(cache_home, body)

    with pytest.raises(LayoutError) as refused:
        migrate_layout(cache_home, version="0.11.0")

    message = str(refused.value)
    assert "does not satisfy its contract" in message
    assert len(message) <= 4096
    assert secret not in message
    assert str(cache_home) not in message


@posix_only
def test_a_config_past_its_bound_is_refused_rather_than_parsed(cache_home: Path) -> None:
    """The bound is a claim about parsing cost, so it holds before the parser runs."""

    settings = "".join(f"  k{index:06d}: v\n" for index in range(3000))
    _write_config(cache_home, f"config:\n  format: f01\n  written_by: 0.11.0\n{settings}")
    assert (configuration_directory() / "config.yml").stat().st_size > CONFIG_MAX_BYTES
    before = _snapshot(cache_home)

    with pytest.raises(LayoutError, match="larger than any valid record"):
        migrate_layout(cache_home, version="0.11.0")

    assert _snapshot(cache_home) == before


@posix_only
def test_cache_migrations_preserve_independent_configuration(
    cache_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_layout(cache_home, "f01")
    _write_config(
        cache_home,
        "config:\n  format: f01\n  written_by: 0.11.0\n  upgrades: []\n"
        "  theme:\n    accent: teal\n  editor: vim\n",
    )
    seen: list[tuple[str, str | None]] = []

    def migration(name: str) -> Callable[[Path], None]:
        def migrate(home: Path) -> None:
            layout = read_layout(home, history=("f01", "f02", "f03"))
            seen.append((name, None if layout is None else layout.format))

        return migrate

    writes = _record_writes(monkeypatch)
    outcome = migrate_layout(
        cache_home,
        version="0.13.0",
        history=("f01", "f02", "f03"),
        migrations={"f01": migration("to-f02"), "f02": migration("to-f03")},
    )

    assert seen == [("to-f02", "f01"), ("to-f03", "f02")]
    assert writes == ["layout.yml", "layout.yml"]
    assert outcome.migrated_through == ("f02", "f03")
    assert outcome.layout.format == "f03"
    config = outcome.config.model_dump(mode="json")
    assert config["format"] == "f01"
    assert config["written_by"] == "0.11.0"
    assert config["upgrades"] == []
    assert config["theme"] == {"accent": "teal"}
    assert list(config) == ["format", "written_by", "upgrades", "theme", "editor"]


@posix_only
def test_an_interrupted_migration_resumes_from_its_last_published_step(cache_home: Path) -> None:
    _write_layout(cache_home, "f01")
    calls: list[str] = []
    history = ("f01", "f02", "f03")

    def to_f02(_home: Path) -> None:
        calls.append("to-f02")

    def crashing_to_f03(_home: Path) -> None:
        calls.append("to-f03")
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        migrate_layout(
            cache_home,
            version="0.13.0",
            history=history,
            migrations={"f01": to_f02, "f02": crashing_to_f03},
        )
    assert read_layout(cache_home, history=history) == CacheLayout(
        format="f02", created_by="0.11.0"
    )
    config = read_config(configuration_directory(), history=history)
    assert config is not None and config.format == "f01"

    def to_f03(_home: Path) -> None:
        calls.append("resumed-to-f03")

    outcome = migrate_layout(
        cache_home, version="0.13.0", history=history, migrations={"f01": to_f02, "f02": to_f03}
    )

    assert calls == ["to-f02", "to-f03", "resumed-to-f03"]
    assert outcome.layout.format == "f03"
    assert outcome.config.format == "f01"
    assert outcome.config.upgrades == []


@posix_only
def test_missing_configuration_is_initialized_without_rewriting_cache(
    cache_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    migrate_layout(cache_home, version="0.11.0")
    (configuration_directory() / "config.yml").unlink()
    writes = _record_writes(monkeypatch)

    outcome = migrate_layout(cache_home, version="0.11.0")

    assert writes == ["config.yml"]
    assert outcome.config.format == "f01"


@posix_only
def test_a_missing_migration_is_a_programming_error(cache_home: Path) -> None:
    _write_layout(cache_home, "f01")

    with pytest.raises(RuntimeError, match="no migration from layout format f01"):
        migrate_layout(cache_home, version="0.12.0", history=("f01", "f02"), migrations={})


@posix_only
@pytest.mark.parametrize(
    "setup",
    [
        lambda home: _write_layout(home, "f00"),
        lambda home: write_private_file_atomic(home, "layout.yml", b"layout: [\n"),
        lambda home: _write_layout(home, "f01", extra="  schema: /tmp/any.schema.yaml\n"),
        lambda home: home_module.ensure_private_directory(home, "sources/unknown"),
        lambda home: _write_config(
            home,
            "config:\n  format: f01\n  written_by: x\n  upgrades: []\n  github_token: secret\n",
        ),
        lambda home: write_private_file_atomic(
            _config_root(),
            "config.yml",
            (
                _CONFIG_HEADER.replace(
                    "status: permissive", "status: permissive\n  schema: /tmp/x.yaml"
                )
            ).encode()
            + b"config:\n  format: f01\n  written_by: x\n  upgrades: []\n",
        ),
        lambda home: write_private_file_atomic(_config_root(), "config.yml", b"format: f01\n"),
    ],
    ids=[
        "unreleased-older-format",
        "malformed-layout",
        "layout-with-undeclared-field",
        "entries-without-layout",
        "config-with-credential",
        "config-naming-a-schema",
        "config-without-header",
    ],
)
def test_an_unreadable_home_is_refused_and_left_unchanged(
    cache_home: Path, setup: Callable[[Path], object]
) -> None:
    setup(cache_home)
    before = _snapshot(cache_home)

    with pytest.raises(LayoutError) as refused:
        migrate_layout(cache_home, version="0.11.0")

    assert str(cache_home) not in str(refused.value)
    assert _snapshot(cache_home) == before


@posix_only
def test_open_cache_prepares_probes_migrates_and_sweeps(tmp_path: Path) -> None:
    home = tmp_path / "home"
    ensure_home(home)
    home_module.ensure_private_directory(home, "staging/crashed-clone/objects")

    opened = open_cache(home, version="0.11.0")

    assert opened.home == home
    assert opened.layout.format == LAYOUT_FORMAT
    assert opened.config.format == "f01"
    assert opened.sweep.removed == ("staging/crashed-clone",)
    assert not (home / "staging/crashed-clone").exists()
    assert (home / "CACHEDIR.TAG").exists()


@posix_only
def test_open_cache_keeps_an_unreferenced_store_and_an_aliased_one(tmp_path: Path) -> None:
    """Nothing deletes a published store; the next acquisition of its source reuses it."""
    home = tmp_path / "home"
    ensure_home(home)
    migrate_layout(home, version="0.11.0")
    _stage_and_publish_store(home, ORPHAN_STORE, with_revision=False)
    _stage_and_publish_store(home, FLASK_STORE, with_revision=True)
    _stage_and_publish_source(home, FLASK_HTTPS, opened=True)
    _attach(home, FLASK_HTTPS, FLASK_STORE, generation=1, at=ALIASED_AT)

    open_cache(home, version="0.11.0")

    assert (home / f"repos/{ORPHAN_STORE.key}").is_dir()
    assert (home / f"repos/{FLASK_STORE.key}").is_dir()


@posix_only
def test_open_cache_resolves_metabrowser_home_when_no_home_is_given(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(METABROWSER_CACHE_DIR_ENV, str(tmp_path / "chosen"))

    opened = open_cache(version="0.11.0")

    assert opened.home == tmp_path / "chosen"
    assert (tmp_path / "chosen/layout.yml").is_file()


@posix_only
@pytest.mark.parametrize("prepare", [open_cache, migrate_layout])
@pytest.mark.parametrize(
    "directory",
    ["sources", "repos", "repository-stores"],
)
def test_unrecognized_durable_cache_is_refused_without_any_mutation(
    tmp_path: Path, prepare: Callable[..., object], directory: str
) -> None:
    home = tmp_path / "home"
    durable = home / directory
    durable.mkdir(parents=True)
    home.chmod(0o700)
    data = durable / "unknown-record"
    data.write_bytes(b"unrecognized durable data")
    before = _snapshot(home)

    with pytest.raises(LayoutError, match="no layout.yml"):
        prepare(home)

    assert _snapshot(home) == before
    assert data.read_bytes() == b"unrecognized durable data"


def _durable_directory_is_a_file(home: Path) -> None:
    (home / "sources").rmdir()
    write_private_file_atomic(home, "sources", b"not a directory")


def _durable_directory_is_a_link(home: Path) -> None:
    outside = home.parent / "elsewhere"
    outside.mkdir(mode=0o700)
    (outside / "an-entry").write_bytes(b"data from outside the home")
    (home / "sources").rmdir()
    os.symlink(outside, home / "sources")


def _durable_directory_denies_its_owner(home: Path) -> None:
    (home / "sources").chmod(0o000)


@posix_only
@pytest.mark.parametrize("prepare", [open_cache, migrate_layout])
@pytest.mark.parametrize(
    "damage",
    [
        _durable_directory_is_a_file,
        _durable_directory_is_a_link,
        pytest.param(_durable_directory_denies_its_owner, marks=skip_as_root),
    ],
    ids=["regular-file", "symlink", "owner-denied"],
)
def test_a_durable_directory_that_is_not_one_is_refused_without_naming_a_path(
    tmp_path: Path, prepare: Callable[..., object], damage: Callable[[Path], None]
) -> None:
    """Looking for entries must not follow a link out of the home or leak where it looked."""

    home = tmp_path / "home"
    home_module.ensure_private_directory(home, "sources")
    damage(home)
    before = _snapshot(home)
    try:
        with pytest.raises(PrivateStorageError) as refused:
            prepare(home, version="0.11.0")

        assert str(home) not in str(refused.value)
        assert str(tmp_path) not in str(refused.value)
        assert _snapshot(home) == before
    finally:
        # Restore what pytest needs to delete the temporary directory. A link's
        # own mode never blocks deleting it, and Linux refuses to change it:
        # fchmodat rejects AT_SYMLINK_NOFOLLOW, which reaches Python as a
        # NotImplementedError. So repair only an entry that is not a link.
        entry = home / "sources"
        if not entry.is_symlink():
            entry.chmod(0o700)


def _symlinked_config_beside_durable_entries(home: Path) -> None:
    """A dotfiles-style ``config.yml`` link, beside entries no layout describes."""

    home_module.ensure_private_directory(home, "sources/some-entry")
    target = home.parent / "dotfiles-config.yml"
    target.write_text("softschema: {}\n")
    (_config_root() / "config.yml").unlink(missing_ok=True)
    os.symlink(target, _config_root() / "config.yml")


def _hard_linked_future_layout(home: Path) -> None:
    """A future ``layout.yml`` whose bytes are reachable from outside the home."""

    home_module.ensure_private_directory(home, "cache")
    _write_layout(home, "f05")
    os.link(home / "layout.yml", home.parent / "backup-of-layout.yml")


def _unreadable_future_layout(home: Path) -> None:
    """A future ``layout.yml`` whose own permissions deny its owner a read."""

    home_module.ensure_private_directory(home, "cache")
    _write_layout(home, "f05")
    (home / "layout.yml").chmod(0o200)


@posix_only
@pytest.mark.parametrize("prepare", [open_cache, migrate_layout])
@pytest.mark.parametrize("prepared", [False, True], ids=["bare-home", "existing-skeleton"])
@pytest.mark.parametrize(
    "damage",
    [
        _symlinked_config_beside_durable_entries,
        _hard_linked_future_layout,
        pytest.param(_unreadable_future_layout, marks=skip_as_root),
    ],
    ids=["symlinked-config", "hard-linked-layout", "unreadable-layout"],
)
def test_a_record_that_cannot_be_verified_is_refused_without_any_mutation(
    tmp_path: Path,
    prepare: Callable[..., object],
    prepared: bool,
    damage: Callable[[Path], None],
) -> None:
    """A record the preflight cannot read is an answer, not a reason to carry on.

    Nothing below may be created, probed, or repaired before the refusal: the home may
    hold entries this release must not adopt, and the unreadable record is exactly what
    would have said so.
    """

    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    if prepared:
        ensure_home(home)
    damage(home)
    before = _snapshot(home)

    with pytest.raises(PrivateStorageError) as refused:
        prepare(home, version="0.11.0")

    assert str(home) not in str(refused.value)
    assert _snapshot(home) == before


@pytest.mark.parametrize(
    "resolver, override, xdg, default",
    [
        (application_cache, "METABROWSER_CACHE_DIR", "XDG_CACHE_HOME", ".cache"),
        (configuration_directory, "METABROWSER_CONFIG_DIR", "XDG_CONFIG_HOME", ".config"),
    ],
)
def test_storage_directory_precedence_and_no_legacy_fallback(
    resolver: Callable[..., Path],
    override: str,
    xdg: str,
    default: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    assert (
        resolver({"METABROWSER_HOME": str(tmp_path / "legacy")})
        == tmp_path / default / "metabrowser"
    )
    assert resolver({xdg: str(tmp_path / "base")}) == tmp_path / "base/metabrowser"
    assert (
        resolver({override: str(tmp_path / "exact"), xdg: str(tmp_path / "base")})
        == tmp_path / "exact"
    )
    for name in (override, xdg):
        for value in ("", "relative", "/tmp/../bad"):
            with pytest.raises(StorageDirectoryError, match=name):
                resolver({name: value})
    assert not (tmp_path / default).exists()


def test_rebuilding_cache_preserves_config_bytes(tmp_path: Path) -> None:
    import shutil

    cache = tmp_path / "new-base/cache"
    open_cache(cache, version="0.12.0")
    config = configuration_directory() / "config.yml"
    content = config.read_bytes() + b"# Keep my comments.\n"
    config.write_bytes(content)
    shutil.rmtree(cache)
    open_cache(cache, version="0.13.0")
    assert config.read_bytes() == content
    assert not (cache / "config.yml").exists()
    assert (cache / "layout.yml").is_file()
    assert not (cache / "cache").exists()


@pytest.mark.parametrize("relative", ["", "nested"])
def test_config_cannot_be_inside_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, relative: str
) -> None:
    cache = tmp_path / "cache-root"
    monkeypatch.setenv("METABROWSER_CONFIG_DIR", str(cache / relative))
    with pytest.raises(StorageDirectoryError, match="non-overlapping"):
        open_cache(cache)
    assert not cache.exists()


@posix_only
def test_configuration_refusals_name_configuration_without_exposing_paths(tmp_path: Path) -> None:
    directory = tmp_path / "private-config"
    directory.mkdir(mode=0o755)
    directory.chmod(0o755)
    before = _snapshot(directory)
    with pytest.raises(PrivateStorageError) as refused:
        read_config(directory, shared="refuse")
    message = str(refused.value)
    assert "METABROWSER_CONFIG_DIR" in message
    assert "application home" not in message
    assert str(directory) not in message
    assert _snapshot(directory) == before


@posix_only
def test_future_configuration_names_its_own_override(tmp_path: Path) -> None:
    directory = tmp_path / "private-config"
    directory.mkdir(mode=0o700)
    write_private_file_atomic(
        directory,
        "config.yml",
        (
            _CONFIG_HEADER + "config:\n  format: f02\n  written_by: 0.13.0\n  upgrades: []\n"
        ).encode(),
    )
    before = _snapshot(directory)
    with pytest.raises(FutureLayoutFormatError) as refused:
        read_config(directory)
    message = str(refused.value)
    assert "configuration" in message
    assert "METABROWSER_CONFIG_DIR" in message
    assert "METABROWSER_CACHE_DIR" not in message
    assert str(directory) not in message
    assert _snapshot(directory) == before


@posix_only
def test_preflight_layout_rereads_concurrent_layout_and_still_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """preflight_layout tolerates a concurrent opener publishing layout.yml yet still fails closed."""
    from metabrowser.cache.layout import preflight_layout

    def make_durable_home(name: str) -> Path:
        h = tmp_path / name
        h.mkdir(mode=0o700)
        (h / "sources").mkdir(mode=0o700)
        (h / "sources" / "demo").mkdir(mode=0o700)
        return h

    # 1. Valid layout.yml appears between retain_cache_for_read() and durable entry scan -> succeeds.
    valid_home = make_durable_home("valid")
    valid_layout = CacheLayout(format=LAYOUT_FORMAT, created_by="0.18.0")
    calls = 0

    def read_valid(*_args: Any, **_kwargs: Any) -> CacheLayout | None:
        nonlocal calls
        calls += 1
        return None if calls <= 2 else valid_layout

    monkeypatch.setattr(layout_module, "read_layout", read_valid)
    assert preflight_layout(valid_home) == valid_layout
    assert calls == 3

    # 2. Future layout format on re-read still raises FutureLayoutFormatError.
    future_home = make_durable_home("future")
    calls = 0

    def read_future(*_args: Any, **_kwargs: Any) -> CacheLayout | None:
        nonlocal calls
        calls += 1
        if calls <= 2:
            return None
        raise FutureLayoutFormatError("f99", LAYOUT_FORMAT)

    monkeypatch.setattr(layout_module, "read_layout", read_future)
    with pytest.raises(FutureLayoutFormatError):
        preflight_layout(future_home)
    assert calls == 3

    # 3. Unknown format on re-read (f00 not in history) still fails closed with LayoutError.
    unknown_home = make_durable_home("unknown")
    unknown_layout = CacheLayout(format="f00", created_by="0.1.0")
    calls = 0

    def read_unknown(*_args: Any, **_kwargs: Any) -> CacheLayout | None:
        nonlocal calls
        calls += 1
        return None if calls <= 2 else unknown_layout

    monkeypatch.setattr(layout_module, "read_layout", read_unknown)
    with pytest.raises(LayoutError, match="f00"):
        preflight_layout(unknown_home)
    assert calls == 3

    # 4. Still-absent layout.yml with durable entries still fails closed with LayoutError.
    absent_home = make_durable_home("absent")
    monkeypatch.setattr(layout_module, "read_layout", lambda *_a, **_kw: None)
    with pytest.raises(LayoutError):
        preflight_layout(absent_home)


@posix_only
def test_ensure_home_retries_cachedir_tag_file_exists_and_refuses_symlink_in_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ensure_home retries create-only CACHEDIR.TAG races, refuses symlinks, and bounds retries."""
    real_write = home_module.write_private_file_atomic

    # 1. Another opener creates a valid CACHEDIR.TAG in the race window -> retry reads and succeeds.
    race_home = tmp_path / "race-valid"
    write_calls = 0

    def race_valid_write(
        target_home: Path,
        relative_path: str,
        data: bytes,
        *,
        replace: bool = True,
        lock_temporaries: bool = True,
    ) -> None:
        nonlocal write_calls
        write_calls += 1
        if relative_path == home_module.CACHEDIR_TAG_PATH and not replace and write_calls == 1:
            real_write(
                target_home,
                relative_path,
                CACHEDIR_TAG_CONTENT,
                replace=False,
                lock_temporaries=lock_temporaries,
            )
            raise FileExistsError("created concurrently")
        real_write(
            target_home,
            relative_path,
            data,
            replace=replace,
            lock_temporaries=lock_temporaries,
        )

    monkeypatch.setattr(home_module, "write_private_file_atomic", race_valid_write)
    assert ensure_home(race_home) == race_home / home_module.CACHE_DIRECTORY
    assert write_calls == 1
    assert (race_home / home_module.CACHEDIR_TAG_PATH).read_bytes() == CACHEDIR_TAG_CONTENT

    # 2. A symlink appears in the race window -> refused with SYMLINK rather than overwritten.
    symlink_home = tmp_path / "race-symlink"
    decoy = tmp_path / "decoy.txt"
    decoy.write_text("do not overwrite")
    sym_calls = 0

    def race_symlink_write(
        target_home: Path,
        relative_path: str,
        data: bytes,
        *,
        replace: bool = True,
        lock_temporaries: bool = True,
    ) -> None:
        nonlocal sym_calls
        sym_calls += 1
        if relative_path == home_module.CACHEDIR_TAG_PATH and not replace and sym_calls == 1:
            os.symlink(decoy, target_home / relative_path)
            raise FileExistsError("symlink planted concurrently")
        real_write(
            target_home,
            relative_path,
            data,
            replace=replace,
            lock_temporaries=lock_temporaries,
        )

    monkeypatch.setattr(home_module, "write_private_file_atomic", race_symlink_write)
    with pytest.raises(PrivateStorageError) as exc_info:
        ensure_home(symlink_home)
    assert exc_info.value.violation is PrivateStorageViolation.SYMLINK
    assert decoy.read_text() == "do not overwrite"

    # 3. Repeated FileExistsError exhausts MAX_READ_OPENS and propagates FileExistsError.
    exhaust_home = tmp_path / "race-exhaust"
    exhaust_calls = 0

    def always_exists(*_args: Any, **_kwargs: Any) -> None:
        nonlocal exhaust_calls
        exhaust_calls += 1
        raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST))

    monkeypatch.setattr(home_module, "write_private_file_atomic", always_exists)
    with pytest.raises(FileExistsError):
        ensure_home(exhaust_home)
    assert exhaust_calls == home_module.MAX_READ_OPENS
