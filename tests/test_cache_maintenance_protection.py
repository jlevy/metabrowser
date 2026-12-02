"""Offline cleanup preserves recorded repositories and can resume legacy admission."""

from __future__ import annotations

import os
import sqlite3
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
)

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
