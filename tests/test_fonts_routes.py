"""HTTP route tests for `/api/fonts/*`: metadata, compiled CSS live reload, pulls, and blobs."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
import yaml
from starlette.testclient import TestClient

from metabrowser import server
from metabrowser.fonts import WOFF2_MAGIC, load_builtin_fontset, load_builtin_fontset_text
from metabrowser.fonts.cache import (
    _atomic_write_private_bytes,
    _dump_manifest_yaml,
    blob_path,
    installed_fontset_path,
    manifest_path,
)
from metabrowser.fonts.schema import FontsetManifest, ResolvedFontFace
from metabrowser.home import CACHEDIR_TAG_CONTENT, CACHEDIR_TAG_PATH


def _seed_fontset(cache_dir: Path, fontset_id: str, blob_bytes: bytes) -> str:
    fs = load_builtin_fontset(fontset_id)
    digest = hashlib.sha256(blob_bytes).hexdigest()
    _atomic_write_private_bytes(cache_dir / CACHEDIR_TAG_PATH, CACHEDIR_TAG_CONTENT)
    _atomic_write_private_bytes(blob_path(cache_dir, digest), blob_bytes)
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
    _atomic_write_private_bytes(
        manifest_path(cache_dir, fontset_id),
        _dump_manifest_yaml(manifest).encode("utf-8"),
    )
    _atomic_write_private_bytes(
        installed_fontset_path(cache_dir, fontset_id),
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
    assert body["default"] == "clean"
    noto_meta = next(item for item in body["fontsets"] if item["id"] == "noto")
    assert noto_meta["status"] == "cached"
    assert noto_meta["etag"]

    css_resp = client.get("/api/fonts/fontsets/noto.css")
    assert css_resp.status_code == 200
    assert css_resp.headers["content-type"].startswith("text/css")
    assert f"/api/fonts/blobs/{digest}.woff2" in css_resp.text
    assert "--weight-medium: 520;" in css_resp.text
    etag1 = css_resp.headers["etag"]

    # Matching If-None-Match returns 304 Not Modified.
    cached_resp = client.get("/api/fonts/fontsets/noto.css", headers={"If-None-Match": etag1})
    assert cached_resp.status_code == 304

    # Live-edit weight in fonts/installed/noto.fontset.yml -> instant new ETag & CSS, no restart!
    inst = installed_fontset_path(cache_dir, "noto")
    inst.write_text(
        inst.read_text(encoding="utf-8").replace("sans_medium: 520", "sans_medium: 615"),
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
    assert "--weight-medium: 520;" in fallback_resp.text


def test_blob_route_serves_only_known_manifest_digests_with_strict_headers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir = _setup_cache(tmp_path, monkeypatch)
    raw = WOFF2_MAGIC + b"verified-blob-payload"
    digest = _seed_fontset(cache_dir, "clean", raw)

    # Plant an unreferenced orphan blob on disk; route must refuse to serve it.
    orphan = WOFF2_MAGIC + b"unreferenced-orphan"
    orphan_sha = hashlib.sha256(orphan).hexdigest()
    _atomic_write_private_bytes(blob_path(cache_dir, orphan_sha), orphan)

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
    broken = installed_fontset_path(cache_dir, "noto")
    broken.parent.mkdir(parents=True, exist_ok=True)
    broken.write_text("id: noto\nweights:\n  sans_bold: 9999\n", encoding="utf-8")
    bad_resp = client.post("/api/fonts/fontsets/noto/pull", json={})
    assert bad_resp.status_code == 422
    assert bad_resp.json()["code"] == "invalid_fontset"
    assert bad_resp.json()["errors"]


def test_shell_renders_cached_blob_preload_and_custom_installed_fontset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir = _setup_cache(tmp_path, monkeypatch)
    digest = _seed_fontset(cache_dir, "noto", WOFF2_MAGIC + b"noto-preload")

    # Add a custom system fontset into fonts/installed/ and confirm it appears in #app-font-select.
    custom = yaml.safe_load(load_builtin_fontset_text("system"))
    custom["id"] = "studio-custom"
    custom["label"] = "Studio Custom"
    _atomic_write_private_bytes(
        installed_fontset_path(cache_dir, "studio-custom"),
        yaml.safe_dump(custom, sort_keys=False).encode("utf-8"),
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
    assert '<option value="studio-custom">Studio Custom</option>' in html
    assert 'id="app-fontset-css" href="/api/fonts/fontsets/noto.css?v=' in html
    assert json.dumps("studio-custom") in html
