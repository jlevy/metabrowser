"""Unit and integration tests for OS filesystem mount-locality detection and NFS safety."""

from __future__ import annotations

import logging
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any

import pytest

from metabrowser import plugin_api
from metabrowser.cache import local_sqlite, mount_locality, probe
from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL
from metabrowser.cache.mount_locality import (
    CACHE_FILESYSTEM_REMEDY,
    DARWIN_LOCAL_SQLITE_SAFE_TYPES,
    DARWIN_MNT_LOCAL,
    LINUX_LOCAL_SQLITE_SAFE_TYPES,
    CacheFilesystemReport,
    classify_darwin_statfs,
    classify_linux_fs_type,
    clear_relocation_warnings,
    inspect_cache_filesystem,
    match_linux_mount,
    parse_linux_mountinfo,
    require_sqlite_wal_safe,
    resolve_cache_location,
    unescape_mountinfo_field,
)
from metabrowser.cli.cache_maintenance import cache_inventory
from metabrowser.cli.doctor import cache_filesystem_check
from metabrowser.home import (
    METABROWSER_CACHE_DIR_ENV,
    PrivateStorageError,
    PrivateStorageViolation,
    application_cache,
)

# ── Linux /proc/self/mountinfo parsing and matching ─────────────────────────────


def test_mountinfo_octal_unescaping_is_single_pass() -> None:
    assert unescape_mountinfo_field(r"/mnt/my\040nfs\011share\012dir") == "/mnt/my nfs\tshare\ndir"
    assert unescape_mountinfo_field(r"/mnt/back\134slash") == r"/mnt/back\slash"
    # Escaped backslash followed by digits 040 must NOT be double-unescaped into a space.
    assert unescape_mountinfo_field(r"/mnt/literal\134040dir") == r"/mnt/literal\040dir"


def test_mountinfo_over_mounts_shadow_underlying_roots_using_gte() -> None:
    mountinfo = "\n".join(
        [
            "1 0 0:1 / / rw - rootfs rootfs rw",
            "20 1 8:1 / / rw,relatime shared:1 - ext4 /dev/sda1 rw",
            "25 20 0:42 / / rw,relatime master:2 shared:3 - overlay overlay rw",
            "30 25 8:2 / /srv/shared rw,relatime - ext4 /dev/sdb1 rw",
            "31 30 0:55 / /srv/shared rw,relatime - nfs4 filer:/export/shared rw,vers=4.2",
            "32 31 0:60 / /srv/shared/acct/local-scratch rw - tmpfs tmpfs rw",
        ]
    )

    assert match_linux_mount("/var/cache/metabrowser", mountinfo) == ("/", "overlay")
    assert match_linux_mount("/srv/shared/acct/.cache/metabrowser", mountinfo) == (
        "/srv/shared",
        "nfs4",
    )
    assert match_linux_mount("/srv/shared/acct/local-scratch/cache", mountinfo) == (
        "/srv/shared/acct/local-scratch",
        "tmpfs",
    )


def test_mountinfo_matches_only_on_path_component_boundaries() -> None:
    mountinfo = "\n".join(
        [
            "20 1 8:1 / / rw - ext4 /dev/sda1 rw",
            "31 20 0:55 / /mnt/nfs rw - nfs4 filer:/export/nfs rw",
            r"32 20 0:56 / /mnt/My\040SMB\040Drive rw - smb3 //server/share rw",
        ]
    )

    assert match_linux_mount("/mnt/nfs", mountinfo) == ("/mnt/nfs", "nfs4")
    assert match_linux_mount("/mnt/nfs/user/.cache", mountinfo) == ("/mnt/nfs", "nfs4")
    # /mnt/nfs-local MUST NOT match /mnt/nfs!
    assert match_linux_mount("/mnt/nfs-local/cache", mountinfo) == ("/", "ext4")
    # Octal-escaped mount point with spaces matches accurately.
    assert match_linux_mount("/mnt/My SMB Drive/cache", mountinfo) == (
        "/mnt/My SMB Drive",
        "smb3",
    )
    assert match_linux_mount("/mnt/My SMB Drive-extra/cache", mountinfo) == ("/", "ext4")


def test_mountinfo_skips_malformed_lines_cleanly() -> None:
    mountinfo = "\n".join(
        [
            "",
            "malformed line without separator",
            "1 2 3:4 / /mnt rw no-dash-here ext4 /dev/sda1",
            "20 1 8:1 / / rw - ext4 /dev/sda1 rw",
        ]
    )
    assert parse_linux_mountinfo(mountinfo) == [("/", "ext4")]
    assert match_linux_mount("/tmp/cache", mountinfo) == ("/", "ext4")
    assert match_linux_mount("relative/path", mountinfo) is None


@pytest.mark.parametrize("fs_type", sorted(LINUX_LOCAL_SQLITE_SAFE_TYPES))
def test_linux_local_filesystems_are_sqlite_wal_safe(fs_type: str) -> None:
    target = Path("/var/cache/metabrowser")
    report = classify_linux_fs_type(target, target, mount_point="/", fs_type=fs_type)
    assert report.sqlite_wal_safe is True
    assert report.classification == "local_sqlite_safe"
    assert report.remedy is None


@pytest.mark.parametrize(
    ("fs_type", "expected_class"),
    [
        ("nfs", "network_or_remote"),
        ("nfs4", "network_or_remote"),
        ("cifs", "network_or_remote"),
        ("smb3", "network_or_remote"),
        ("9p", "network_or_remote"),
        ("autofs", "network_or_remote"),
        ("fuse.sshfs", "network_or_remote"),
        ("fuse.gcsfuse", "network_or_remote"),
        ("fuse.s3fs", "network_or_remote"),
        ("fuse", "unverified_fuse"),
        ("fuseblk", "unverified_fuse"),
        ("fuse.encfs", "unverified_fuse"),
        ("vfat", "unknown"),
        ("exfat", "unknown"),
    ],
)
def test_linux_remote_fuse_and_unknown_filesystems_are_refused_with_remedy(
    fs_type: str, expected_class: str
) -> None:
    target = Path("/mnt/share/cache")
    report = classify_linux_fs_type(target, target, mount_point="/mnt/share", fs_type=fs_type)
    assert report.sqlite_wal_safe is False
    assert report.classification == expected_class
    assert report.remedy is not None
    assert "METABROWSER_CACHE_DIR" in report.remedy
    assert "XDG_CACHE_HOME" in report.remedy
    assert "-shm" in report.remedy
    assert "POSIX" in report.remedy


# ── macOS statfs(2) classification & live read-only walk ────────────────────────


@pytest.mark.parametrize("fs_type", sorted(DARWIN_LOCAL_SQLITE_SAFE_TYPES))
def test_darwin_local_filesystems_with_mnt_local_are_safe(fs_type: str) -> None:
    target = Path("/var/cache/metabrowser")
    report = classify_darwin_statfs(
        target,
        target,
        fs_type=fs_type,
        mount_point="/System/Volumes/Data",
        f_flags=DARWIN_MNT_LOCAL,
    )
    assert report.sqlite_wal_safe is True
    assert report.classification == "local_sqlite_safe"
    assert report.remedy is None


@pytest.mark.parametrize(
    ("fs_type", "flags", "expected_class"),
    [
        ("nfs", 0, "network_or_remote"),
        ("smbfs", 0, "network_or_remote"),
        ("afpfs", 0, "network_or_remote"),
        ("webdav", 0, "network_or_remote"),
        # Even if MNT_LOCAL is absent on an otherwise known type, classify as remote.
        ("apfs", 0, "network_or_remote"),
        # FUSE is unverified even when MNT_LOCAL is set.
        ("osxfuse", DARWIN_MNT_LOCAL, "unverified_fuse"),
        ("macfuse", DARWIN_MNT_LOCAL, "unverified_fuse"),
        ("fusefs", DARWIN_MNT_LOCAL, "unverified_fuse"),
        ("fuse-t", DARWIN_MNT_LOCAL, "unverified_fuse"),
        ("fuse.sshfs", DARWIN_MNT_LOCAL, "unverified_fuse"),
        # Local non-allowlisted filesystem fails closed.
        ("exfat", DARWIN_MNT_LOCAL, "unknown"),
        ("msdos", DARWIN_MNT_LOCAL, "unknown"),
    ],
)
def test_darwin_non_local_fuse_and_unknown_classifications(
    fs_type: str, flags: int, expected_class: str
) -> None:
    target = Path("/Volumes/Share/cache")
    report = classify_darwin_statfs(
        target, target, fs_type=fs_type, mount_point="/Volumes/Share", f_flags=flags
    )
    assert report.sqlite_wal_safe is False
    assert report.classification == expected_class
    assert report.remedy == CACHE_FILESYSTEM_REMEDY


def test_live_inspect_walks_nearest_existing_ancestor_without_creating_anything(
    tmp_path: Path,
) -> None:
    missing = tmp_path / "never" / "created" / "cache"
    report = inspect_cache_filesystem(missing)
    assert not (tmp_path / "never").exists()
    assert report.sqlite_wal_safe is True
    assert report.classification == "local_sqlite_safe"
    assert report.mount_point is not None and report.mount_point.startswith("/")
    assert report.fs_type is not None


def test_inspect_follows_symlinked_home_to_underlying_mount(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nfs_root = tmp_path / "nfs-export"
    nfs_root.mkdir()
    link = tmp_path / "home-link"
    link.symlink_to(nfs_root)
    real_nfs = str(nfs_root.resolve())

    monkeypatch.setattr(sys, "platform", "linux")
    mountinfo = (
        f"20 1 8:1 / / rw - ext4 /dev/sda1 rw\n31 20 0:55 / {real_nfs} rw - nfs4 filer:/export rw\n"
    )
    monkeypatch.setattr(mount_locality, "_read_linux_mountinfo", lambda: mountinfo)

    report = inspect_cache_filesystem(link / ".cache" / "metabrowser")
    assert report.resolved_path == Path(real_nfs) / ".cache" / "metabrowser"
    assert report.mount_point == real_nfs
    assert report.fs_type == "nfs4"
    assert report.sqlite_wal_safe is False
    assert report.classification == "network_or_remote"
    assert not (nfs_root / ".cache").exists()


# ── Auto-relocation, candidate verification, and single warning per process ─────


def _fake_inspector(
    nfs_prefixes: tuple[Path, ...],
    *,
    fs_type: str = "nfs4",
    classification: str = "network_or_remote",
) -> Any:
    real_inspect = mount_locality.inspect_cache_filesystem
    resolved_prefixes = tuple(Path(os.path.realpath(p)) for p in nfs_prefixes)

    def inspect_fn(path: Path) -> CacheFilesystemReport:
        resolved = Path(os.path.realpath(path))
        for prefix in resolved_prefixes:
            if resolved == prefix or prefix in resolved.parents:
                return CacheFilesystemReport(
                    path=path,
                    resolved_path=resolved,
                    mount_point=str(prefix),
                    fs_type=fs_type,
                    sqlite_wal_safe=False,
                    classification=classification,  # type: ignore[arg-type]
                    reason=f"filesystem type {fs_type!r} is a network or remote mount",
                    remedy=CACHE_FILESYSTEM_REMEDY,
                )
        return real_inspect(path)

    return inspect_fn


def test_default_non_local_cache_auto_relocates_to_xdg_runtime_dir_and_warns_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    clear_relocation_warnings()
    nfs_home = tmp_path / "nfs-home"
    nfs_home.mkdir()
    runtime_dir = tmp_path / "runtime"
    runtime_dir.mkdir(mode=0o700)
    config_dir = tmp_path / "config"

    monkeypatch.setattr(mount_locality, "inspect_cache_filesystem", _fake_inspector((nfs_home,)))
    monkeypatch.delenv(METABROWSER_CACHE_DIR_ENV, raising=False)
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    monkeypatch.setenv("HOME", str(nfs_home))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(runtime_dir))
    monkeypatch.setenv("METABROWSER_CONFIG_DIR", str(config_dir))

    with caplog.at_level(logging.WARNING, logger="metabrowser.cache.mount_locality"):
        first = application_cache()
        second = application_cache()

    expected = runtime_dir / "metabrowser-cache"
    assert first == expected
    assert second == expected
    # Read-only resolution creates nothing on disk.
    assert not expected.exists()
    assert not (nfs_home / ".cache").exists()
    # Exactly ONE diagnostic warning logged per process.
    assert len(caplog.records) == 1
    assert "nfs4" in caplog.messages[0]
    assert "METABROWSER_CACHE_DIR" in caplog.messages[0]


def test_relocation_rejects_symlinked_or_permissive_candidates_and_falls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clear_relocation_warnings()
    nfs_home = tmp_path / "nfs-home"
    nfs_home.mkdir()
    runtime_dir = tmp_path / "runtime"
    runtime_dir.mkdir(mode=0o700)
    # 1. Symlink at $XDG_RUNTIME_DIR/metabrowser-cache must be rejected.
    decoy = tmp_path / "decoy"
    decoy.mkdir(mode=0o700)
    (runtime_dir / "metabrowser-cache").symlink_to(decoy)

    monkeypatch.setattr(mount_locality, "inspect_cache_filesystem", _fake_inspector((nfs_home,)))
    env = {
        "HOME": str(nfs_home),
        "XDG_RUNTIME_DIR": str(runtime_dir),
        "METABROWSER_CONFIG_DIR": str(tmp_path / "cfg"),
    }
    monkeypatch.setenv("HOME", str(nfs_home))

    resolved = resolve_cache_location(env, emit_warning=False)
    assert resolved.relocated is True
    assert resolved.active.path == Path("/tmp") / f"metabrowser-cache-{os.getuid()}"
    assert resolved.active.relocated_from == nfs_home / ".cache" / "metabrowser"

    # 2. Permissive 0755 directory at candidate must also be rejected without repairing it.
    (runtime_dir / "metabrowser-cache").unlink()
    permissive = runtime_dir / "metabrowser-cache"
    permissive.mkdir(mode=0o755)
    permissive.chmod(0o755)
    assert mount_locality.verify_relocation_candidate(permissive, environ=env) is None
    assert (permissive.stat().st_mode & 0o777) == 0o755

    # 3. Valid existing 0700 directory owned by current UID IS accepted.
    permissive.chmod(0o700)
    accepted = mount_locality.verify_relocation_candidate(permissive, environ=env)
    assert accepted is not None and accepted.sqlite_wal_safe is True


def test_explicit_non_local_cache_dir_is_not_relocated_and_refuses_all_wal_entry_points(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nfs_cache = tmp_path / "nfs-cache"
    nfs_cache.mkdir(mode=0o700)
    config_dir = tmp_path / "cfg"
    config_dir.mkdir(mode=0o700)

    monkeypatch.setattr(mount_locality, "inspect_cache_filesystem", _fake_inspector((nfs_cache,)))
    monkeypatch.setattr(local_sqlite, "inspect_cache_filesystem", _fake_inspector((nfs_cache,)))
    monkeypatch.setenv(METABROWSER_CACHE_DIR_ENV, str(nfs_cache))
    monkeypatch.setenv("METABROWSER_CONFIG_DIR", str(config_dir))

    # application_cache() honors explicit METABROWSER_CACHE_DIR (no silent relocation).
    assert application_cache() == nfs_cache

    # 1. plugin_cache_directory() raises PluginCacheUnavailableError with remedy and NO raw path.
    with pytest.raises(plugin_api.PluginCacheUnavailableError) as plugin_err:
        plugin_api.plugin_cache_directory("softschema")
    assert "METABROWSER_CACHE_DIR" in str(plugin_err.value)
    assert "XDG_CACHE_HOME" in str(plugin_err.value)
    assert str(tmp_path) not in str(plugin_err.value)

    # 2. probe_application_cache() fast-fails BEFORE spawning _Child or creating locks/.
    def must_not_spawn(*_args: object, **_kwargs: object) -> Any:
        raise AssertionError("probe subprocess must not run when mount is already proved non-local")

    monkeypatch.setattr(probe, "_Child", must_not_spawn)
    with pytest.raises(PrivateStorageError) as probe_err:
        probe.probe_application_cache(nfs_cache, force=True)
    assert probe_err.value.violation is PrivateStorageViolation.UNVERIFIABLE
    assert "METABROWSER_CACHE_DIR" in str(probe_err.value)
    assert not (nfs_cache / "locks").exists()

    # 3. LOCAL_SQLITE_POOL refuses ensure_initialized, write_connection, replace_database, vacuum.
    def _empty_db() -> bytes:
        with sqlite3.connect(":memory:") as db:
            db.execute("CREATE TABLE t (id INTEGER PRIMARY KEY)")
            return db.serialize()

    with pytest.raises(PrivateStorageError) as init_err:
        LOCAL_SQLITE_POOL.ensure_initialized(nfs_cache, "catalog.sqlite3", _empty_db)
    assert init_err.value.violation is PrivateStorageViolation.UNVERIFIABLE
    assert "METABROWSER_CACHE_DIR" in str(init_err.value)
    assert not (nfs_cache / "catalog.sqlite3").exists()

    # Even if a database file already sits on the non-local mount, write_connection refuses it.
    db_file = nfs_cache / "existing.sqlite3"
    db_file.write_bytes(_empty_db())
    db_file.chmod(0o600)
    with (
        pytest.raises(PrivateStorageError) as write_err,
        LOCAL_SQLITE_POOL.write_connection(nfs_cache, "existing.sqlite3"),
    ):
        pass
    assert write_err.value.violation is PrivateStorageViolation.UNVERIFIABLE
    assert not (nfs_cache / "existing.sqlite3-wal").exists()
    assert not (nfs_cache / "existing.sqlite3-shm").exists()

    # 4. require_sqlite_wal_safe raises path-free PrivateStorageError.
    with pytest.raises(PrivateStorageError) as direct_err:
        require_sqlite_wal_safe(nfs_cache)
    assert str(tmp_path) not in str(direct_err.value)


# ── Doctor Cache filesystem check & cache list summary ──────────────────────────


def test_doctor_cache_filesystem_check_covers_local_relocated_and_explicit_nfs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clear_relocation_warnings()
    local_cache = tmp_path / "local-cache"
    nfs_home = tmp_path / "nfs-home"
    nfs_home.mkdir()
    runtime_dir = tmp_path / "runtime"
    runtime_dir.mkdir(mode=0o700)
    config_dir = tmp_path / "config"
    config_dir.mkdir(mode=0o700)
    monkeypatch.setenv("METABROWSER_CONFIG_DIR", str(config_dir))

    # 1. Local cache -> ok, nothing created.
    monkeypatch.setenv(METABROWSER_CACHE_DIR_ENV, str(local_cache))
    ok_check = cache_filesystem_check()
    assert ok_check.id == "cache_filesystem"
    assert ok_check.title == "Cache filesystem"
    assert ok_check.state == "ok"
    assert ok_check.remedy is None
    assert not local_cache.exists()
    details = dict(ok_check.details)
    assert set(details) == {"directory", "mount point", "filesystem", "sqlite wal"}

    # 2. Default NFS home auto-relocated -> warning naming original & active paths + advice.
    monkeypatch.setattr(mount_locality, "inspect_cache_filesystem", _fake_inspector((nfs_home,)))
    monkeypatch.delenv(METABROWSER_CACHE_DIR_ENV, raising=False)
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    monkeypatch.setenv("HOME", str(nfs_home))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(runtime_dir))

    reloc_check = cache_filesystem_check()
    assert reloc_check.state == "warning"
    reloc_details = dict(reloc_check.details)
    assert reloc_details["original directory"] == str(nfs_home / ".cache" / "metabrowser")
    assert reloc_details["active directory"] == str((runtime_dir / "metabrowser-cache").resolve())
    assert "nfs4" in reloc_details["original filesystem"]
    assert reloc_check.remedy is not None
    assert "METABROWSER_CACHE_DIR" in reloc_check.remedy.text
    assert "XDG_CACHE_HOME" in reloc_check.remedy.text
    assert not (runtime_dir / "metabrowser-cache").exists()
    assert not (nfs_home / ".cache").exists()

    # 3. Explicit NFS METABROWSER_CACHE_DIR -> problem with full reconfiguration advice.
    nfs_explicit = nfs_home / "explicit-cache"
    monkeypatch.setenv(METABROWSER_CACHE_DIR_ENV, str(nfs_explicit))
    bad_check = cache_filesystem_check()
    assert bad_check.state == "problem"
    bad_details = dict(bad_check.details)
    assert bad_details["filesystem"] == "nfs4"
    assert bad_details["sqlite wal"] == "unsupported (network_or_remote)"
    assert bad_check.remedy is not None
    assert "METABROWSER_CACHE_DIR" in bad_check.remedy.text
    assert "XDG_CACHE_HOME" in bad_check.remedy.text
    assert "-shm" in bad_check.remedy.text
    assert not nfs_explicit.exists()


def test_cache_inventory_includes_filesystem_summary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = tmp_path / "cache"
    config = tmp_path / "config"
    monkeypatch.setenv("METABROWSER_CONFIG_DIR", str(config))
    result = cache_inventory(cache)
    fs = result["filesystem"]
    assert fs["sqlite_wal_safe"] is True
    assert fs["classification"] == "local_sqlite_safe"
    assert fs["fs_type"] is not None
    assert fs["mount_point"] is not None
    assert fs["relocated_from"] is None
    assert fs["remedy"] is None
    assert not cache.exists()


def test_softschema_collection_runs_in_ram_when_explicit_cache_is_non_local(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.softschema.indexer import CollectionIndex

    nfs_cache = tmp_path / "nfs-cache"
    nfs_cache.mkdir(mode=0o700)
    config = tmp_path / "config"
    config.mkdir(mode=0o700)
    folder = tmp_path / "collection"
    folder.mkdir()
    (folder / "ada.json").write_text(
        '{"softschema":{"contract":"example:Person/v1","envelope":"person"},'
        '"person":{"name":"Ada"}}',
        encoding="utf-8",
    )

    monkeypatch.setattr(mount_locality, "inspect_cache_filesystem", _fake_inspector((nfs_cache,)))
    monkeypatch.setattr(local_sqlite, "inspect_cache_filesystem", _fake_inspector((nfs_cache,)))
    monkeypatch.setenv(METABROWSER_CACHE_DIR_ENV, str(nfs_cache))
    monkeypatch.setenv("METABROWSER_CONFIG_DIR", str(config))

    index = CollectionIndex(folder, folder)
    try:
        view = index.request(wait=10.0)
        assert view.indexing is False
        assert view.failed is False
        assert view.cache_available is False
        assert view.snapshot is not None
        assert len(view.snapshot.records) == 1
        assert not (nfs_cache / "plugins").exists()
    finally:
        index.stop()
