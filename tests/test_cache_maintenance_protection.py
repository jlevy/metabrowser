"""Offline cleanup preserves recorded repositories and can resume legacy admission."""

from __future__ import annotations

import os
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

import pytest

from metabrowser.cache.paths import source_directory, store_directory
from metabrowser.cache.records import CacheLayout, StoreLender
from metabrowser.cli import cache_maintenance
from metabrowser.cli.cache_maintenance import CacheMaintenanceError, cache_cleanup, cache_inventory
from metabrowser.home import (
    CACHEDIR_TAG_CONTENT,
    ensure_private_directory,
    write_private_file_atomic,
)
from metabrowser.storage_lease import cache_use_scope
from tests.cache_home_fixture import (
    FLASK_HTTPS,
    JINJA,
    FixtureSource,
    _stage_and_publish_source,
    _stage_and_publish_store,
    build_empty_home,
    build_populated_home,
)
from tests.test_cache_permissions import _disguise_owner, darwin_only

pytestmark = pytest.mark.skipif(os.name != "posix", reason="owner-only cache is POSIX-only")


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("METABROWSER_CONFIG_DIR", str(tmp_path / "configuration"))
    monkeypatch.setenv("METABROWSER_STATE_DIR", str(tmp_path / "state"))
    cache = tmp_path / "cache"
    cache.mkdir(mode=0o700)
    return cache


def test_admission_retries_an_interrupted_untagged_cache(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plugin = ensure_private_directory(home, "plugins/softschema")
    with closing(sqlite3.connect(plugin / ("a" * 64 + ".sqlite"))) as database:
        database.execute(
            "CREATE TABLE snapshot (id INTEGER PRIMARY KEY, contents TEXT, generation TEXT)"
        )

    partial_tag = "staging/.CACHEDIR.TAG.1122334455667788.tmp"

    def interrupt(cache: Path, *, previous: CacheLayout | None, root_fd: int) -> None:
        assert previous is None
        assert os.fstat(root_fd).st_ino == cache.stat().st_ino
        ensure_private_directory(cache, "staging")
        write_private_file_atomic(cache, partial_tag, CACHEDIR_TAG_CONTENT[:32])
        raise OSError("interrupted after staging the cache tag")

    with monkeypatch.context() as interrupted:
        interrupted.setattr(cache_maintenance, "write_admitted_layout", interrupt)
        first = cache_cleanup(home, all_entries=True, apply=True, admit_legacy=True)
    assert first["status"] == "incomplete"
    assert not plugin.exists()
    assert not (home / "CACHEDIR.TAG").exists()
    assert (home / partial_tag).is_file()

    other = "staging/ordinary-data"
    write_private_file_atomic(home, other, b"preserve\n")
    with pytest.raises(
        CacheMaintenanceError, match="staging payloads have no Metabrowser cache tag"
    ):
        cache_cleanup(home, all_entries=True, apply=True, admit_legacy=True)
    assert (home / other).read_bytes() == b"preserve\n"
    (home / other).unlink()
    assert cache_inventory(home)["admission"] == "legacy"

    retry = cache_cleanup(home, all_entries=True, apply=True, admit_legacy=True)
    assert retry["status"] == "applied"
    assert not (home / partial_tag).exists()
    assert retry["pending_cleanup"]["entries"] == []
    assert (home / "CACHEDIR.TAG").read_bytes() == CACHEDIR_TAG_CONTENT


@pytest.mark.parametrize("protected", ["checkout", "common-directory"])
def test_exact_cleanup_protects_an_unselected_store_lender(home: Path, protected: str) -> None:
    selected = source_directory(JINJA.slug)
    with cache_use_scope():
        build_empty_home(home)
        _stage_and_publish_source(home, JINJA, opened=False)
        nested = ensure_private_directory(home, f"{selected}/protected")
        checkout = nested if protected == "checkout" else home.parent / "outside-checkout"
        objects = (
            nested / "objects"
            if protected == "common-directory"
            else home.parent / "elsewhere" / "objects"
        )
        lender = StoreLender(checkout=str(checkout), objects=str(objects), remote="origin")
        _stage_and_publish_store(home, FLASK_HTTPS.store(), with_revision=True, lender=lender)
    write_private_file_atomic(home, f"{selected}/protected/data", b"lender\n")

    with pytest.raises(CacheMaintenanceError, match="contains a recorded overlay lender"):
        cache_cleanup(home, sources=[JINJA.slug], apply=True)
    with pytest.raises(CacheMaintenanceError, match="protects a recorded overlay lender"):
        cache_cleanup(home, stores=[FLASK_HTTPS.store_key()], apply=True)
    with pytest.raises(CacheMaintenanceError, match="contains a recorded overlay lender"):
        cache_cleanup(home, all_entries=True, apply=True)
    assert (nested / "data").read_bytes() == b"lender\n"
    assert (home / store_directory(FLASK_HTTPS.store_key())).is_dir()
    assert not (home / "cleanup").exists()


@pytest.mark.parametrize("detached", [False, True])
def test_whole_cleanup_protects_a_file_origin_under_a_payload(home: Path, detached: bool) -> None:
    with cache_use_scope():
        build_empty_home(home)
        origin = ensure_private_directory(home, "plugins/example/local#origin.git")
        recorded = FixtureSource("file", origin.as_uri())
        _stage_and_publish_source(home, recorded, opened=False)
    record_path = "plugins/example/local#origin.git/already-existing"
    write_private_file_atomic(home, record_path, b"origin\n")
    if detached:
        ensure_private_directory(home, "cleanup")
        pending = home / "cleanup/area.plugins.1122334455667788"
        (home / "plugins").rename(pending)
        payload = pending / "example/local#origin.git/already-existing"
    else:
        payload = home / record_path

    with pytest.raises(CacheMaintenanceError, match="protects a recorded file origin"):
        cache_cleanup(home, sources=[recorded.slug], apply=True)
    assert (home / source_directory(recorded.slug)).is_dir()
    preview = cache_cleanup(home, all_entries=True)
    assert preview["status"] == "preview"
    assert preview["error"] is not None
    assert "contains a recorded file origin" in preview["error"]
    with pytest.raises(CacheMaintenanceError, match="contains a recorded file origin"):
        cache_cleanup(home, all_entries=True, apply=True)
    assert payload.read_bytes() == b"origin\n"


@pytest.mark.parametrize("area", ["", "sources", "repos"])
@pytest.mark.parametrize(
    "kind",
    [
        "unknown",
        "directory",
        "symlink",
        "hardlink",
        "writable",
        "executable",
        "owner_exec",
        "setuid",
        "foreign",
    ],
)
def test_finder_metadata_exception_keeps_unsafe_entries_untrusted(
    home: Path, monkeypatch: pytest.MonkeyPatch, area: str, kind: str
) -> None:
    with cache_use_scope():
        build_populated_home(home)
    outside = home.parent / "outside"
    outside.write_bytes(b"preserve outside data\n")
    outside.chmod(0o600)
    metadata = home / area / ("unknown.txt" if kind == "unknown" else ".DS_Store")
    modes = {
        "writable": 0o666,
        "executable": 0o645,
        "owner_exec": 0o744,
        "setuid": 0o4644,
    }
    if kind == "directory":
        metadata.mkdir(mode=0o700)
    elif kind == "symlink":
        metadata.symlink_to(outside)
    elif kind == "hardlink":
        metadata.hardlink_to(outside)
    else:
        metadata.write_bytes(b"untrusted metadata\n")
        metadata.chmod(modes.get(kind, 0o600))
    if kind == "foreign":
        _disguise_owner(monkeypatch, metadata, os.geteuid() + 1)

    def snapshot() -> dict[Path, tuple[tuple[int, ...], bytes | None]]:
        return {
            path.relative_to(home): (
                tuple(path.lstat()[:7]),
                path.read_bytes() if path.is_file() else None,
            )
            for path in [home, *home.rglob("*")]
        }

    before = snapshot()

    listed = cache_inventory(home)
    assert listed["incomplete"]
    assert listed["admission"] == ("audit_only" if not area else "current")
    if not area and kind != "unknown":
        assert len(listed["diagnostics"]) == 1
    if area and kind != "unknown":
        assert not any("Unrecognized" in message for message in listed["diagnostics"])
    preview = cache_cleanup(home, min_size=0)
    assert preview["error"] is not None
    with pytest.raises(CacheMaintenanceError):
        cache_cleanup(home, min_size=0, apply=True)
    if not area or kind not in ("unknown", "directory"):
        with pytest.raises(CacheMaintenanceError):
            cache_cleanup(home, all_entries=True, apply=True)
    assert snapshot() == before
    assert outside.read_bytes() == b"preserve outside data\n"


def test_finder_metadata_exception_stays_scoped_to_root_sources_and_repos(home: Path) -> None:
    with cache_use_scope():
        build_populated_home(home)
    nested = home / source_directory(FLASK_HTTPS.slug) / ".DS_Store"
    nested.write_bytes(b"Finder window metadata\n")
    nested.chmod(0o644)

    listed = cache_inventory(home)
    assert listed["incomplete"]
    with pytest.raises(CacheMaintenanceError):
        cache_cleanup(home, all_entries=True, apply=True)
    assert nested.read_bytes() == b"Finder window metadata\n"


@pytest.mark.parametrize("area", ["", "sources", "repos"])
def test_finder_metadata_preserves_unversioned_legacy_admission(home: Path, area: str) -> None:
    write_private_file_atomic(home, "CACHEDIR.TAG", CACHEDIR_TAG_CONTENT)
    for directory in ("sources", "repos", "staging", "staging/partial"):
        ensure_private_directory(home, directory)
    write_private_file_atomic(home, "staging/partial/data", b"old staging data\n")
    metadata = home / area / ".DS_Store"
    metadata.write_bytes(b"Finder window metadata\n")

    if area:
        metadata.chmod(0o666)
        blocked = cache_inventory(home)
        assert blocked["admission"] == "audit_only"
        assert blocked["incomplete"]

    metadata.chmod(0o644)
    listed = cache_inventory(home)
    assert listed["admission"] == "legacy"
    assert not listed["incomplete"]
    cleared = cache_cleanup(home, all_entries=True, apply=True, admit_legacy=True)
    assert cleared["error"] is None
    assert metadata.exists() == (area == "")


@darwin_only
@pytest.mark.parametrize("area", ["", "sources", "repos"])
@pytest.mark.parametrize("rights", ["read,write", "read"])
def test_finder_metadata_does_not_admit_shared_acl(home: Path, area: str, rights: str) -> None:
    with cache_use_scope():
        build_empty_home(home)
    metadata = home / area / ".DS_Store"
    metadata.write_bytes(b"Finder window metadata\n")
    metadata.chmod(0o644)
    subprocess.run(
        ["/bin/chmod", "+a", f"group:everyone allow {rights}", str(metadata)],
        check=True,
        capture_output=True,
    )
    try:
        listed = cache_inventory(home)
        assert listed["admission"] == ("audit_only" if not area else "current")
        assert listed["incomplete"]
        preview = cache_cleanup(home, all_entries=True)
        assert preview["error"] is not None
        assert "shared access control list" in preview["error"]
        with pytest.raises(CacheMaintenanceError, match="shared access control list"):
            cache_cleanup(home, all_entries=True, apply=True)
        assert metadata.read_bytes() == b"Finder window metadata\n"
        assert not (home / "cleanup").exists()
    finally:
        subprocess.run(["/bin/chmod", "-N", str(metadata)], check=True, capture_output=True)
