"""HTTP route tests for `/api/fonts/*`: metadata, compiled CSS live reload, pulls, and blobs."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
import yaml
from starlette.testclient import TestClient

from metabrowser import server
from metabrowser.fonts import (
    WOFF2_MAGIC,
    FontsetEntry,
    FontsetRegistry,
    load_builtin_fontset,
    load_builtin_fontset_text,
)
from metabrowser.fonts.cache import (
    _dump_manifest_yaml,
    blob_path,
    installed_fontset_path,
    remove_fontset,
    write_font_cache_file,
)
from metabrowser.fonts.schema import FontsetManifest, ResolvedFontFace
from metabrowser.home import CACHEDIR_TAG_CONTENT, CACHEDIR_TAG_PATH


def _seed_fontset(cache_dir: Path, fontset_id: str, blob_bytes: bytes) -> str:
    fs = load_builtin_fontset(fontset_id)
    digest = hashlib.sha256(blob_bytes).hexdigest()
    write_font_cache_file(cache_dir, CACHEDIR_TAG_PATH, CACHEDIR_TAG_CONTENT)
    write_font_cache_file(cache_dir, f"fonts/blobs/{digest}.woff2", blob_bytes)
    manifest = FontsetManifest(
        fontset_id=fontset_id,
        sources_digest=fs.sources_digest(),
        pulled_at="2026-12-28T00:00:00Z",
        faces=[
            ResolvedFontFace(
                role="sans",
                weight="300 800",
                style="normal",
                unicode_range="U+0000-00FF",
                sha256=digest,
                size_bytes=len(blob_bytes),
                source_url="https://fonts.gstatic.com/seeded.woff2",
            )
        ],
    )
    write_font_cache_file(
        cache_dir,
        f"fonts/manifests/{fontset_id}.yml",
        _dump_manifest_yaml(manifest).encode("utf-8"),
    )
    write_font_cache_file(
        cache_dir,
        f"fonts/installed/{fontset_id}.fontset.yml",
        load_builtin_fontset_text(fontset_id).encode("utf-8"),
    )
    return digest


def _setup_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(mode=0o700)
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache_dir))
    return cache_dir


def test_fontsets_css_live_reload_and_etag_304(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir = _setup_cache(tmp_path, monkeypatch)
    digest = _seed_fontset(cache_dir, "noto", WOFF2_MAGIC + b"noto-sans-bytes")

    client = TestClient(server.app)

    listing = client.get("/api/fonts/fontsets")
    assert listing.status_code == 200
    body = listing.json()
    assert body["default"] == "public"
    assert [item["id"] for item in body["fontsets"]][:7] == [
        "kpress",
        "public",
        "hanken",
        "hyperlegible",
        "noto",
        "plex",
        "system",
    ]
    noto_meta = next(item for item in body["fontsets"] if item["id"] == "noto")
    assert noto_meta["status"] == "cached"
    assert noto_meta["etag"]
    assert noto_meta["roleSummary"] == {
        "sans": "Noto Sans",
        "serif": "Noto Serif (w380)",
        "mono": "Google Sans Code (ss01)",
    }

    css_resp = client.get("/api/fonts/fontsets/noto.css")
    assert css_resp.status_code == 200
    assert css_resp.headers["content-type"].startswith("text/css")
    assert f"/api/fonts/blobs/{digest}.woff2" in css_resp.text
    assert "--weight-medium: 500;" in css_resp.text
    assert "--mb-prose-body-weight: 380;" in css_resp.text
    assert "--kpress-line-height-normal: 1.6;" in css_resp.text
    etag1 = css_resp.headers["etag"]

    # Matching If-None-Match returns 304 Not Modified.
    cached_resp = client.get("/api/fonts/fontsets/noto.css", headers={"If-None-Match": etag1})
    assert cached_resp.status_code == 304

    # Live-edit weight in fonts/installed/noto.fontset.yml -> instant new ETag & CSS, no restart!
    inst = installed_fontset_path(cache_dir, "noto")
    inst.write_text(
        inst.read_text(encoding="utf-8").replace("sans_medium: 500", "sans_medium: 615"),
        encoding="utf-8",
    )
    edited_resp = client.get("/api/fonts/fontsets/noto.css", headers={"If-None-Match": etag1})
    assert edited_resp.status_code == 200
    assert edited_resp.headers["etag"] != etag1
    assert "--weight-medium: 615;" in edited_resp.text

    # Corrupt edit falls back cleanly to packaged Noto without returning 500.
    inst.write_text("id: noto\nweights: [broken\n", encoding="utf-8")
    fallback_resp = client.get("/api/fonts/fontsets/noto.css")
    assert fallback_resp.status_code == 200
    assert "--weight-medium: 500;" in fallback_resp.text


def test_blob_route_serves_only_known_manifest_digests_with_strict_headers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir = _setup_cache(tmp_path, monkeypatch)
    raw = WOFF2_MAGIC + b"verified-blob-payload"
    digest = _seed_fontset(cache_dir, "kpress", raw)

    # Plant an unreferenced orphan blob on disk; route must refuse to serve it.
    orphan = WOFF2_MAGIC + b"unreferenced-orphan"
    orphan_sha = hashlib.sha256(orphan).hexdigest()
    write_font_cache_file(cache_dir, f"fonts/blobs/{orphan_sha}.woff2", orphan)

    client = TestClient(server.app)

    ok = client.get(f"/api/fonts/blobs/{digest}.woff2")
    assert ok.status_code == 200
    assert ok.content == raw
    assert ok.headers["content-type"] == "font/woff2"
    assert ok.headers["x-content-type-options"] == "nosniff"
    assert "immutable" in ok.headers["cache-control"]

    assert client.get(f"/api/fonts/blobs/{orphan_sha}.woff2").status_code == 404
    assert client.get("/api/fonts/blobs/not-a-sha.woff2").status_code == 404
    assert client.get("/api/fonts/fontsets/nonexistent.css").status_code == 404


@pytest.mark.parametrize("damage", ["truncate", "replace", "manifest-length"])
def test_blob_integrity_is_checked_before_and_after_immutable_delivery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, damage: str
) -> None:
    root = _setup_cache(tmp_path, monkeypatch)
    raw = WOFF2_MAGIC + b"payload"
    digest = _seed_fontset(root, "noto", raw)
    url = f"/api/fonts/blobs/{digest}.woff2"
    client = TestClient(server.app)
    assert client.get(url).content == raw

    blob = blob_path(root, digest)
    if damage == "manifest-length":
        path = root / "fonts/manifests/noto.yml"
        manifest = path.read_bytes()
        path.write_bytes(manifest.replace(f"size_bytes: {len(raw)}".encode(), b"size_bytes: 1"))
    else:
        blob.write_bytes(raw[:5] if damage == "truncate" else raw[:-1] + b"!")
    damaged = client.get(url)
    assert damaged.status_code == 404
    assert "no-store" in damaged.headers["cache-control"]
    assert digest not in client.get("/api/fonts/fontsets/noto.css").text
    monkeypatch.setenv("METABROWSER_OFFLINE", "1")
    miss = client.post("/api/fonts/fontsets/noto/pull", json={})
    assert miss.status_code == 503
    assert miss.json()["fontset"]["status"] == "not_cached"
    _seed_fontset(root, "noto", raw)
    assert client.get(url).content == raw


def test_offline_pull_refuses_a_cache_miss_after_admission(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _setup_cache(tmp_path, monkeypatch)
    digest = _seed_fontset(root, "noto", WOFF2_MAGIC + b"hit")
    monkeypatch.setenv("METABROWSER_OFFLINE", "1")
    get = FontsetRegistry.get

    def evict(registry: FontsetRegistry, fontset_id: str) -> FontsetEntry | None:
        entry = get(registry, fontset_id)
        if entry and entry.status == "cached":
            blob_path(root, digest).unlink()
        return entry

    def forbidden(*_args: object, **_kwargs: object) -> bytes:
        pytest.fail("attempted font download after offline cache eviction")

    monkeypatch.setattr(FontsetRegistry, "get", evict)
    monkeypatch.setattr("metabrowser.fonts.downloader._default_fetch_bytes", forbidden)
    response = TestClient(server.app).post("/api/fonts/fontsets/noto/pull", json={})
    assert response.status_code == 503
    assert response.json()["code"] == "offline"
    assert response.json()["fontset"]["status"] == "not_cached"


def test_pull_route_rejects_an_override_removed_after_selection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _setup_cache(tmp_path, monkeypatch)
    edited = load_builtin_fontset_text("public").replace("sans_medium: 550", "sans_medium: 605")
    write_font_cache_file(root, "fonts/installed/public.fontset.yml", edited.encode())
    get = FontsetRegistry.get

    def remove_after_selection(registry: FontsetRegistry, fontset_id: str) -> FontsetEntry | None:
        entry = get(registry, fontset_id)
        assert entry and entry.edited
        assert remove_fontset(fontset_id, cache_root=root).removed_installed
        return entry

    def forbidden(*_args: object, **_kwargs: object) -> bytes:
        pytest.fail("attempted to fetch a removed override")

    monkeypatch.setattr(FontsetRegistry, "get", remove_after_selection)
    monkeypatch.setattr("metabrowser.fonts.downloader._default_fetch_bytes", forbidden)
    response = TestClient(server.app).post("/api/fonts/fontsets/public/pull", json={})
    assert response.status_code == 503
    assert "removed" in response.json()["detail"]
    assert not installed_fontset_path(root, "public").exists()


def test_pull_route_handles_system_invalid_and_unknown_fontsets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir = _setup_cache(tmp_path, monkeypatch)
    client = TestClient(server.app)

    sys_resp = client.post("/api/fonts/fontsets/system/pull", json={})
    assert sys_resp.status_code == 200
    assert sys_resp.json()["pulled"]["status"] == "system"

    assert client.post("/api/fonts/fontsets/does-not-exist/pull", json={}).status_code == 404

    # Corrupt installed YAML returns 422 with structured validation errors.
    write_font_cache_file(
        cache_dir,
        "fonts/installed/noto.fontset.yml",
        b"id: noto\nweights:\n  sans_bold: 9999\n",
    )
    bad_resp = client.post("/api/fonts/fontsets/noto/pull", json={})
    assert bad_resp.status_code == 422
    assert bad_resp.json()["code"] == "invalid_fontset"
    assert bad_resp.json()["errors"]

    # Non-boolean force is rejected with 400; oversized body returns 413.
    bad_force = client.post("/api/fonts/fontsets/system/pull", json={"force": "false"})
    assert bad_force.status_code == 400
    huge = client.post(
        "/api/fonts/fontsets/system/pull",
        content=b'{"pad":"' + (b"x" * 5000) + b'"}',
        headers={"Content-Type": "application/json"},
    )
    assert huge.status_code == 413

    # Manual offline mode refuses uncached pulls with 503 without outbound traffic.
    monkeypatch.setenv("METABROWSER_OFFLINE", "1")
    offline_resp = client.post("/api/fonts/fontsets/kpress/pull", json={})
    assert offline_resp.status_code == 503
    assert offline_resp.json()["code"] == "offline"


@pytest.mark.parametrize("state", ["missing", "relative", "file", "link"])
def test_shell_falls_back_without_writing_to_unusable_font_storage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, state: str
) -> None:
    import asyncio

    from tests.test_browser_recent_ui import shell_request

    root = tmp_path / "unavailable"
    if state == "relative":
        monkeypatch.chdir(tmp_path)
    if state == "file":
        root.write_bytes(b"keep")
    elif state == "link":
        target = tmp_path / "target"
        target.mkdir(mode=0o700)
        root.symlink_to(target)
    monkeypatch.setenv("METABROWSER_CACHE_DIR", root.name if state == "relative" else str(root))
    response = asyncio.run(server.index(shell_request()))
    assert response.status_code == 200
    assert 'id="app-fontset-css"' in bytes(response.body).decode()
    client = TestClient(server.app)
    assert client.get("/api/fonts/fontsets/public.css").status_code == 200
    assert client.post("/api/fonts/fontsets/system/pull", json={}).status_code == 200
    if state != "missing":
        assert "font" in caplog.text.lower() and "storage" in caplog.text.lower()
    if state == "file":
        assert root.read_bytes() == b"keep"
    elif state == "link":
        assert list(root.iterdir()) == []
    else:
        assert not root.exists()


def test_font_reads_run_outside_the_request_loop_and_recover_from_a_listing_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    import asyncio
    import os

    from metabrowser.fonts import cache
    from metabrowser.home import PrivateDirectory
    from tests.test_browser_recent_ui import shell_request

    root = _setup_cache(tmp_path, monkeypatch)
    digest = _seed_fontset(root, "public", WOFF2_MAGIC + b"payload")
    raw = load_builtin_fontset_text("system").replace("id: system", "id: studio").encode()
    installed = write_font_cache_file(root, "fonts/installed/studio.fontset.yml", raw)
    original = PrivateDirectory.list_regular_stats

    def scan(directory: PrivateDirectory, *, max_entries: int) -> dict[str, os.stat_result]:
        with pytest.raises(RuntimeError, match="no running event loop"):
            asyncio.get_running_loop()
        return original(directory, max_entries=max_entries)

    monkeypatch.setattr(PrivateDirectory, "list_regular_stats", scan)
    client = TestClient(server.app)
    with monkeypatch.context() as bounded:
        bounded.setattr(cache, "MAX_FONTSET_FILES", 1)
        assert asyncio.run(server.index(shell_request())).status_code == 200
        assert "limit" in caplog.text
        assert installed.read_bytes() == raw
    assert "studio" in client.get("/api/fonts/fontsets").text
    assert client.get("/api/fonts/fontsets/studio.css").status_code == 200
    assert client.get(f"/api/fonts/blobs/{digest}.woff2").status_code == 200


def test_registry_reuses_verification_and_invalidates_on_cache_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import Mock

    from metabrowser.fonts import registry as module

    root = _setup_cache(tmp_path, monkeypatch)
    raw = WOFF2_MAGIC + b"fixture"
    digest = _seed_fontset(root, "public", raw)
    registry = FontsetRegistry(cache_root=root)
    verify = Mock(wraps=module.manifest_blobs_present)
    monkeypatch.setattr(module, "manifest_blobs_present", verify)
    assert registry.known_blob_digests() == {digest}
    assert registry.read_blob(digest) == raw
    assert registry.known_blob_digests() == {digest}
    assert verify.call_count == 1
    (root / "fonts/manifests/public.yml").unlink()
    assert registry.read_blob(digest) is None
    assert not registry.known_blob_digests()
    _seed_fontset(root, "public", raw)
    assert registry.read_blob(digest) == raw


@pytest.mark.parametrize("damage", ["missing", "invalid", "transient"])
def test_registry_keeps_healthy_verification_when_another_set_needs_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, damage: str
) -> None:
    from unittest.mock import Mock

    from metabrowser.fonts import registry as module
    from metabrowser.fonts.cache import FontCacheStorage

    root = _setup_cache(tmp_path, monkeypatch)
    healthy = WOFF2_MAGIC + b"healthy"
    recovering = WOFF2_MAGIC + b"recovering"
    digest = _seed_fontset(root, "public", healthy)
    other = _seed_fontset(root, "noto", recovering)
    if damage == "missing":
        blob_path(root, other).unlink()
    elif damage == "invalid":
        installed_fontset_path(root, "noto").write_bytes(b"broken: [")

    verified: list[str] = []
    original = module.manifest_blobs_present
    failing = damage == "transient"

    def verify(base: Path, manifest: FontsetManifest, *, storage: FontCacheStorage) -> bool:
        verified.append(manifest.fontset_id)
        if failing and manifest.fontset_id == "noto":
            return False
        return original(base, manifest, storage=storage)

    read = Mock(wraps=module.read_verified_blob)
    monkeypatch.setattr(module, "manifest_blobs_present", verify)
    monkeypatch.setattr(module, "read_verified_blob", read)
    registry = FontsetRegistry(cache_root=root)
    entry = registry.get("noto")
    assert entry is not None and entry.status == (
        "invalid" if damage == "invalid" else "not_cached"
    )
    for _ in range(3):
        assert registry.read_blob(digest) == healthy
    assert read.call_count == 3
    assert verified.count("public") == 1

    # A refused read can succeed on retry without any change to file identity.
    failing = False
    if damage == "missing":
        write_font_cache_file(root, f"fonts/blobs/{other}.woff2", recovering)
    elif damage == "invalid":
        installed_fontset_path(root, "noto").write_text(load_builtin_fontset_text("noto"))
    restored = registry.get("noto")
    assert restored is not None and restored.status == "cached"
    assert registry.read_blob(other) == recovering
    assert verified.count("public") == 1
    # A changed face invalidates its own verification, even at the same size.
    blob_path(root, digest).write_bytes(healthy[:-1] + b"!")
    assert registry.read_blob(digest) is None
    assert digest not in registry.known_blob_digests()


def test_shell_renders_cached_blob_preload_and_custom_installed_fontset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir = _setup_cache(tmp_path, monkeypatch)
    digest = _seed_fontset(cache_dir, "noto", WOFF2_MAGIC + b"noto-preload")

    # Add a custom system fontset (including </script> in label) + an invalid custom file.
    custom = yaml.safe_load(load_builtin_fontset_text("system"))
    custom["id"] = "studio-custom"
    custom["label"] = "Studio </script><script>alert(1)</script>"
    write_font_cache_file(
        cache_dir,
        "fonts/installed/studio-custom.fontset.yml",
        yaml.safe_dump(custom, sort_keys=False).encode("utf-8"),
    )
    write_font_cache_file(
        cache_dir,
        "fonts/installed/broken-custom.fontset.yml",
        b"id: broken-custom\nweights: [broken\n",
    )

    import asyncio

    from tests.test_browser_recent_ui import shell_request

    req = shell_request()
    req.cookies["metabrowser.interfaceFont"] = "noto"
    response = asyncio.run(server.index(req))
    html = (
        response.body.decode()
        if isinstance(response.body, (bytes, bytearray))
        else str(response.body)
    )

    assert f'href="/api/fonts/blobs/{digest}.woff2"' in html
    assert '<option value="noto" selected>Noto</option>' in html
    assert 'value="studio-custom"' in html
    # Unrenderable invalid custom fontsets are excluded from #app-font-select.
    assert 'value="broken-custom"' not in html
    # Label inside window.METABROWSER_SETTINGS must never break out of <script>.
    assert "</script><script>alert(1)" not in html
    assert "\\u003c/script>" in html
    assert 'id="app-fontset-css" href="/api/fonts/fontsets/noto.css?v=' in html
    assert json.dumps("studio-custom") in html


def test_blob_route_refuses_symlink_and_css_etag_changes_on_invalid_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir = _setup_cache(tmp_path, monkeypatch)
    digest = _seed_fontset(cache_dir, "noto", WOFF2_MAGIC + b"etag-and-symlink")
    client = TestClient(server.app)

    good = client.get("/api/fonts/fontsets/noto.css")
    assert good.status_code == 200
    assert "@font-face" in good.text

    # Corrupt override drops manifest fallback -> distinct ETag, never stale 304.
    write_font_cache_file(
        cache_dir,
        "fonts/installed/noto.fontset.yml",
        b"id: noto\nweights:\n  sans_bold: 9999\n",
    )
    degraded = client.get(
        "/api/fonts/fontsets/noto.css", headers={"If-None-Match": good.headers["etag"]}
    )
    assert degraded.status_code == 200
    assert degraded.headers["etag"] != good.headers["etag"]

    # Replacing a known blob with a symlink must be refused with 404.
    outside = tmp_path / "outside.woff2"
    outside.write_bytes(WOFF2_MAGIC + b"outside")
    bpath = blob_path(cache_dir, digest)
    bpath.unlink()
    bpath.symlink_to(outside)
    assert client.get(f"/api/fonts/blobs/{digest}.woff2").status_code == 404


def test_pull_route_passes_packaged_sha256_only_for_untouched_builtins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.fonts import routes as font_routes
    from metabrowser.fonts.cache import PullResult, packaged_yaml_digest

    cache_dir = _setup_cache(tmp_path, monkeypatch)
    _seed_fontset(cache_dir, "noto", WOFF2_MAGIC + b"noto-upgrade-bytes")
    stale_text = load_builtin_fontset_text("noto").replace("mono_bold: 580", "mono_bold: 650")
    stale_sha = packaged_yaml_digest(stale_text.encode("utf-8"))
    # Simulate an untouched installed YAML from an older packaged release.
    write_font_cache_file(
        cache_dir,
        "fonts/installed/noto.fontset.yml",
        stale_text.encode("utf-8"),
    )
    old_manifest = FontsetManifest(
        fontset_id="noto",
        sources_digest=load_builtin_fontset("noto").sources_digest(),
        pulled_at="2026-12-28T00:00:00Z",
        packaged_sha256=stale_sha,
        faces=[],
    )
    write_font_cache_file(
        cache_dir,
        "fonts/manifests/noto.yml",
        _dump_manifest_yaml(old_manifest).encode("utf-8"),
    )

    calls: list[dict[str, object]] = []

    def fake_pull_fontset(*args: object, **kwargs: object) -> PullResult:
        calls.append({"args": args, **kwargs})
        return PullResult(
            fontset_id="noto",
            status="cached",
            downloaded_bytes=0,
            total_bytes=0,
            face_count=0,
            manifest_path=None,
            installed_path=None,
            swept_blobs=(),
        )

    monkeypatch.setattr(font_routes, "pull_fontset", fake_pull_fontset)
    client = TestClient(server.app)

    untouched_resp = client.post("/api/fonts/fontsets/noto/pull", json={})
    assert untouched_resp.status_code == 200
    assert calls[-1]["source_yaml_text"] == load_builtin_fontset_text("noto")
    assert calls[-1]["packaged_sha256"] == packaged_yaml_digest(
        load_builtin_fontset_text("noto").encode("utf-8")
    )

    # Now simulate a user edit: installed bytes no longer match manifest.packaged_sha256.
    user_edited = stale_text.replace("sans_medium: 500", "sans_medium: 560")
    write_font_cache_file(
        cache_dir,
        "fonts/installed/noto.fontset.yml",
        user_edited.encode("utf-8"),
    )
    edited_resp = client.post("/api/fonts/fontsets/noto/pull", json={})
    assert edited_resp.status_code == 200
    assert calls[-1]["source_yaml_text"] is None
    assert calls[-1]["packaged_sha256"] is None
