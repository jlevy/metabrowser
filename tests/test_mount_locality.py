"""Unit and integration tests for OS filesystem mount-locality detection and NFS safety."""

from __future__ import annotations

import errno
import logging
import os
import sqlite3
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest

from metabrowser import plugin_api
from metabrowser.cache import layout as layout_module
from metabrowser.cache import local_sqlite, mount_locality, probe
from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL
from metabrowser.cache.mount_locality import (
    CACHE_FILESYSTEM_REMEDY,
    DARWIN_LOCAL_SQLITE_SAFE_TYPES,
    DARWIN_MNT_LOCAL,
    LINUX_LOCAL_SQLITE_SAFE_TYPES,
    RELOCATED_CACHE_REMEDY,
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
from metabrowser.cli.doctor import cache_check, cache_filesystem_check
from metabrowser.dir_lock import DirLock
from metabrowser.home import (
    METABROWSER_CACHE_DIR_ENV,
    PrivateStorageError,
    PrivateStorageViolation,
    application_cache,
)
from metabrowser.storage_lease import cache_use_retained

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
        ("fuseblk.ntfs", "unverified_fuse"),
        ("fuseblk.exfat", "unverified_fuse"),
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
        # Local non-allowlisted filesystem fails closed (including devfs).
        ("devfs", DARWIN_MNT_LOCAL, "unknown"),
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
    st_dev = os.stat(nfs_root).st_dev
    if hasattr(os, "major") and hasattr(os, "minor"):
        nfs_major, nfs_minor = os.major(st_dev), os.minor(st_dev)
        nfs_dev = f"{nfs_major}:{nfs_minor}"
        root_dev = f"{nfs_major + 1}:{nfs_minor + 1}"
    else:
        nfs_dev = "0:55"
        root_dev = "8:1"
    mountinfo = (
        f"20 1 {root_dev} / / rw - ext4 /dev/sda1 rw\n"
        f"31 20 {nfs_dev} / {real_nfs} rw - nfs4 filer:/export rw\n"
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
    assert resolved.active.path == Path("/tmp") / f"metabrowser-cache-{os.geteuid()}"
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

    # 4. require_sqlite_wal_safe raises path-free PrivateStorageError without double trailing period.
    with pytest.raises(PrivateStorageError) as direct_err:
        require_sqlite_wal_safe(nfs_cache)
    assert str(tmp_path) not in str(direct_err.value)
    assert not str(direct_err.value).endswith("..")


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


# ── Regression tests for mount-tree fidelity, fail-closed paths, WAL read/export, and Doctor ──


def test_mountinfo_splits_strictly_on_newline_and_preserves_cr_and_unicode_separators() -> None:
    mountinfo = (
        "20 1 8:1 / / rw - ext4 /dev/sda1 rw\n"
        "31 20 0:55 / /mnt/weird\rdir rw - nfs4 filer:/export rw\n"
        "32 20 0:56 / /mnt/uni\u2028dir rw - nfs4 filer:/uni rw\n"
    )
    assert match_linux_mount("/mnt/weird\rdir/cache", mountinfo) == ("/mnt/weird\rdir", "nfs4")
    assert match_linux_mount("/mnt/uni\u2028dir/cache", mountinfo) == ("/mnt/uni\u2028dir", "nfs4")


def test_mountinfo_tree_walk_shadows_hidden_submounts_under_ancestor_overmount() -> None:
    # Mount 30 (tmpfs at /srv/data/local) hangs off 20; mount 31 (nfs4 at /srv/data)
    # over-mounts /srv/data on 20, hiding mount 30 from the Linux VFS.
    parent_overmount = "\n".join(
        [
            "20 1 8:1 / / rw - ext4 /dev/sda1 rw",
            "30 20 0:60 / /srv/data/local rw - tmpfs tmpfs rw",
            "31 20 0:55 / /srv/data rw - nfs4 filer:/export rw",
        ]
    )
    assert match_linux_mount("/srv/data/local/metabrowser", parent_overmount) == (
        "/srv/data",
        "nfs4",
    )
    # Cross-check with st_dev (0:55) also selects /srv/data nfs4.
    assert match_linux_mount(
        "/srv/data/local/metabrowser", parent_overmount, probe_dev=(0, 55)
    ) == ("/srv/data", "nfs4")

    # Root over-mount 25 (nfs4 at /) hides mount 21 (tmpfs at /var/cache) attached to old root 20.
    root_overmount = "\n".join(
        [
            "20 1 8:1 / / rw - ext4 /dev/sda1 rw",
            "21 20 0:60 / /var/cache rw - tmpfs tmpfs rw",
            "25 20 0:55 / / rw - nfs4 filer:/root rw",
        ]
    )
    assert match_linux_mount("/var/cache/metabrowser", root_overmount) == ("/", "nfs4")


def test_inspect_fails_closed_on_symlink_loop_eacces_enotdir_and_estale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. Symlink loop -> unknown / sqlite_wal_safe=False.
    loop_a = tmp_path / "loop_a"
    loop_b = tmp_path / "loop_b"
    loop_a.symlink_to(loop_b)
    loop_b.symlink_to(loop_a)
    loop_report = inspect_cache_filesystem(loop_a / "cache")
    assert loop_report.sqlite_wal_safe is False
    assert loop_report.classification == "unknown"

    # 2. Non-directory component along path -> fail closed.
    regular = tmp_path / "not-a-dir"
    regular.write_text("x", encoding="utf-8")
    enotdir_report = inspect_cache_filesystem(regular / "cache")
    assert enotdir_report.sqlite_wal_safe is False
    assert enotdir_report.classification == "unknown"

    # 3. Unsearchable ancestor (EACCES) -> fail closed (never climb to /).
    if os.geteuid() != 0:
        locked = tmp_path / "locked"
        locked.mkdir(mode=0o700)
        locked.chmod(0o000)
        try:
            eacces_report = inspect_cache_filesystem(locked / "sub" / "cache")
            assert eacces_report.sqlite_wal_safe is False
            assert eacces_report.classification == "unknown"
        finally:
            locked.chmod(0o700)

    # 4. Simulated ESTALE / EIO on mount directory -> fail closed.
    stale_dir = tmp_path / "stale-mount"
    stale_dir.mkdir()
    resolved_stale_dir = stale_dir.resolve()
    real_lstat = os.lstat

    def estale_lstat(path: os.PathLike[str] | str, *args: Any, **kwargs: Any) -> os.stat_result:
        if Path(path) in (stale_dir, resolved_stale_dir):
            raise OSError(errno.ESTALE, os.strerror(errno.ESTALE))
        return real_lstat(path, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", estale_lstat)
    estale_report = inspect_cache_filesystem(stale_dir / "cache")
    assert estale_report.sqlite_wal_safe is False
    assert estale_report.classification == "unknown"


def test_relocation_rejects_shared_xdg_runtime_prefers_private_tmpdir_and_handles_looping_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    clear_relocation_warnings()
    assert "$(id -u)" in CACHE_FILESYSTEM_REMEDY and "$USER" not in CACHE_FILESYSTEM_REMEDY
    assert "$(id -u)" in RELOCATED_CACHE_REMEDY and "$USER" not in RELOCATED_CACHE_REMEDY
    assert "devfs" not in DARWIN_LOCAL_SQLITE_SAFE_TYPES

    nfs_home = tmp_path / "nfs-home"
    nfs_home.mkdir()
    private_tmp = tmp_path / "private-tmpdir"
    private_tmp.mkdir(mode=0o700)
    private_tmp.chmod(0o700)
    state_dir = tmp_path / "state"
    state_dir.mkdir(mode=0o700)

    monkeypatch.setattr(mount_locality, "inspect_cache_filesystem", _fake_inspector((nfs_home,)))
    monkeypatch.setenv("HOME", str(nfs_home))

    # 1. Shared sticky XDG_RUNTIME_DIR=/tmp MUST be rejected; verified 0700 TMPDIR is chosen.
    env = {
        "HOME": str(nfs_home),
        "XDG_RUNTIME_DIR": "/tmp",
        "TMPDIR": str(private_tmp),
        "METABROWSER_CONFIG_DIR": str(tmp_path / "cfg"),
        "METABROWSER_STATE_DIR": str(state_dir),
    }
    resolved = resolve_cache_location(env, emit_warning=False)
    assert resolved.relocated is True
    assert resolved.active.path == private_tmp / "metabrowser-cache"

    # 2. Candidate overlapping state_directory is rejected and logged at DEBUG.
    overlap_candidate = state_dir / "sub"
    with caplog.at_level(logging.DEBUG, logger="metabrowser.cache.mount_locality"):
        assert mount_locality.verify_relocation_candidate(overlap_candidate, environ=env) is None
    assert any("state" in rec.message for rec in caplog.records)

    # 3. Symlink loop in XDG_RUNTIME_DIR does not crash resolve_cache_location or Doctor.
    loop_a = tmp_path / "rt_loop_a"
    loop_b = tmp_path / "rt_loop_b"
    loop_a.symlink_to(loop_b)
    loop_b.symlink_to(loop_a)
    monkeypatch.delenv(METABROWSER_CACHE_DIR_ENV, raising=False)
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(loop_a))
    monkeypatch.setenv("TMPDIR", str(private_tmp))
    monkeypatch.setenv("METABROWSER_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("METABROWSER_STATE_DIR", str(state_dir))
    check = cache_filesystem_check()
    assert check.state == "warning"
    assert dict(check.details)["active directory"] == str(
        (private_tmp / "metabrowser-cache").resolve()
    )

    # 4. Detected non-allowlisted filesystem ("exfat" -> classification="unknown", fs_type="exfat")
    #    still auto-relocates when METABROWSER_CACHE_DIR is unset.
    exfat_home = tmp_path / "exfat-home"
    exfat_home.mkdir()
    monkeypatch.setattr(
        mount_locality,
        "inspect_cache_filesystem",
        _fake_inspector((exfat_home,), fs_type="exfat", classification="unknown"),
    )
    monkeypatch.setenv("HOME", str(exfat_home))
    reloc_exfat = resolve_cache_location(
        {
            "HOME": str(exfat_home),
            "TMPDIR": str(private_tmp),
            "METABROWSER_CONFIG_DIR": str(tmp_path / "cfg"),
        },
        emit_warning=False,
    )
    assert reloc_exfat.relocated is True
    assert reloc_exfat.active.path == private_tmp / "metabrowser-cache"


def test_doctor_unknown_fs_is_problem_sanitizes_fs_type_and_labels_relocated_xdg_cache_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clear_relocation_warnings()
    cfg = tmp_path / "cfg"
    cfg.mkdir(mode=0o700)
    monkeypatch.setenv("METABROWSER_CONFIG_DIR", str(cfg))
    nfs_xdg = tmp_path / "nfs-xdg"
    nfs_xdg.mkdir()
    fake_nfs = _fake_inspector((nfs_xdg,))

    # 1. Unavailable mount metadata (classification="unknown", fs_type=None) -> state == "problem".
    unknown_cache = tmp_path / "unknown-cache"
    monkeypatch.setenv(METABROWSER_CACHE_DIR_ENV, str(unknown_cache))
    monkeypatch.setattr(
        mount_locality,
        "inspect_cache_filesystem",
        lambda p: CacheFilesystemReport(
            path=p,
            resolved_path=p,
            mount_point=None,
            fs_type=None,
            sqlite_wal_safe=False,
            classification="unknown",
            reason="mount metadata unavailable",
            remedy=CACHE_FILESYSTEM_REMEDY,
        ),
    )
    unknown_check = cache_filesystem_check()
    assert unknown_check.state == "problem"

    # 2. ANSI escapes in fs_type are sanitized in summary and details.
    monkeypatch.setattr(
        mount_locality,
        "inspect_cache_filesystem",
        lambda p: CacheFilesystemReport(
            path=p,
            resolved_path=p,
            mount_point="/mnt/hostile",
            fs_type="fuse.\x1b[31mPWN\x1b[0m",
            sqlite_wal_safe=False,
            classification="unverified_fuse",
            reason="filesystem type 'fuse.\x1b[31mPWN\x1b[0m' is an unverified FUSE mount",
            remedy=CACHE_FILESYSTEM_REMEDY,
        ),
    )
    ansi_check = cache_filesystem_check()
    assert ansi_check.state == "problem"
    assert "\x1b" not in ansi_check.summary
    assert all("\x1b" not in value for _, value in ansi_check.details)

    # 3. Auto-relocated XDG_CACHE_HOME reports accurate source and avoids false app-override warning.
    runtime = tmp_path / "rt"
    runtime.mkdir(mode=0o700)
    monkeypatch.setattr(mount_locality, "inspect_cache_filesystem", fake_nfs)
    monkeypatch.delenv(METABROWSER_CACHE_DIR_ENV, raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", str(nfs_xdg))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(runtime))
    monkeypatch.setenv("METABROWSER_CACHE_RESERVE_MB", "0")

    c_check = cache_check(app_path="/Applications/Metabrowser.app")
    assert c_check.state == "ok", c_check.summary
    assert dict(c_check.details)["source"] == "auto-relocated (XDG_CACHE_HOME)"
    assert "app's servers" not in dict(c_check.details)
    fs_check = cache_filesystem_check()
    assert fs_check.state == "warning"
    assert fs_check.summary.startswith("XDG_CACHE_HOME cache on nfs4 auto-relocated")


def test_open_cache_refuses_nfs_before_flock_or_lease_leak_and_config_lock_timeout_is_clear(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import fcntl

    nfs_cache = tmp_path / "nfs-cache"
    nfs_cache.mkdir(mode=0o700)
    (nfs_cache / "locks").mkdir(mode=0o700)
    (nfs_cache / "locks" / "use.lock").write_bytes(b"")
    (nfs_cache / "locks" / "use.lock").chmod(0o600)
    cfg = tmp_path / "cfg"
    cfg.mkdir(mode=0o700)
    monkeypatch.setenv("METABROWSER_CONFIG_DIR", str(cfg))
    monkeypatch.setattr(mount_locality, "inspect_cache_filesystem", _fake_inspector((nfs_cache,)))

    def fail_flock(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("flock must not be called before require_sqlite_wal_safe")

    monkeypatch.setattr(fcntl, "flock", fail_flock)

    with pytest.raises(PrivateStorageError) as exc_info:
        layout_module.open_cache(nfs_cache)
    assert exc_info.value.violation is PrivateStorageViolation.UNVERIFIABLE
    assert not cache_use_retained(nfs_cache)

    with pytest.raises(PrivateStorageError):
        layout_module.migrate_layout(nfs_cache)
    assert not cache_use_retained(nfs_cache)

    # C8: DirLock timeout during ensure_configuration preserves actionable lock message.
    with DirLock(cfg, ".config.lock", heartbeat_s=0):
        # Patch default DirLock timeout inside ensure_configuration cleanly.
        orig_init = DirLock.__init__

        def short_init(
            self: DirLock, parent: Path, name: str = ".maintenance.lock", **kw: Any
        ) -> None:
            kw.setdefault("timeout_s", 0.05)
            orig_init(self, parent, name, **kw)

        monkeypatch.setattr(DirLock, "__init__", short_init)
        with pytest.raises(layout_module.ConfigurationIOError) as cfg_err:
            layout_module.ensure_configuration(version="0.0.0-test")
        assert "configuration lock" in str(cfg_err.value)


def test_export_snapshot_and_in_place_read_never_open_live_dirty_wal_on_non_local_mount(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nfs_home = tmp_path / "nfs-wal"
    nfs_home.mkdir(mode=0o700)
    db_path = nfs_home / "catalog.sqlite3"

    # Spawn a subprocess writer that holds an active WAL transaction / SHM_DMS_BYTE lock.
    writer = subprocess.Popen(
        [
            sys.executable,
            "-c",
            textwrap.dedent(
                """
                import sqlite3, sys
                conn = sqlite3.connect(sys.argv[1], isolation_level=None)
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA wal_autocheckpoint=0")
                conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, label TEXT)")
                conn.execute("INSERT INTO items VALUES (1, 'from-live-wal')")
                print("ready", flush=True)
                sys.stdin.readline()
                conn.close()
                """
            ),
            str(db_path),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert writer.stdout is not None and writer.stdout.readline().strip() == "ready"
        db_path.chmod(0o600)
        for suffix in ("-wal", "-shm"):
            sidecar = Path(f"{db_path}{suffix}")
            if sidecar.exists():
                sidecar.chmod(0o600)

        monkeypatch.setattr(
            mount_locality, "inspect_cache_filesystem", _fake_inspector((nfs_home,))
        )
        monkeypatch.setattr(local_sqlite, "inspect_cache_filesystem", _fake_inspector((nfs_home,)))

        real_connect = sqlite3.connect
        remote_uri_prefix = db_path.as_uri()
        opened_targets: list[str] = []

        def guarded_connect(database: Any, *args: Any, **kwargs: Any) -> sqlite3.Connection:
            target = str(database)
            opened_targets.append(target)
            if target.startswith(remote_uri_prefix):
                raise AssertionError(
                    f"must not open live dirty WAL directly on non-local mount: {target}"
                )
            return real_connect(database, *args, **kwargs)

        monkeypatch.setattr(sqlite3, "connect", guarded_connect)

        # 1. Cold read with in_place=True must fall through to local private copy (Case 4).
        rows = LOCAL_SQLITE_POOL.read(
            nfs_home,
            "catalog.sqlite3",
            lambda conn: conn.execute("SELECT id, label FROM items").fetchall(),
            in_place=True,
        )
        assert rows == [(1, "from-live-wal")]

        # 2. export_snapshot() must also use local private copy instead of remote ?mode=ro.
        dest = tmp_path / "exported.sqlite3"
        LOCAL_SQLITE_POOL.export_snapshot(nfs_home, "catalog.sqlite3", dest)
        assert dest.is_file()
        with real_connect(dest) as exported:
            assert exported.execute("SELECT id, label FROM items").fetchall() == [
                (1, "from-live-wal")
            ]
        assert opened_targets, "expected guarded_connect to observe local private copy opens"
    finally:
        if writer.stdin is not None:
            writer.stdin.write("done\n")
            writer.stdin.flush()
        writer.wait(timeout=5)
