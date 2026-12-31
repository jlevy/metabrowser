"""Downloader, content-addressed cache, live-reload, and single-flight concurrency tests."""

from __future__ import annotations

import hashlib
import http.server
import os
import socketserver
import threading
import time
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
import yaml

from metabrowser.fonts import (
    DEFAULT_FONT_CACHE_STORAGE,
    FONTSET_MAX_BYTES,
    WOFF2_MAGIC,
    FontCacheStorage,
    FontDownloadError,
    FontsetManifest,
    FontsetRegistry,
    MetaBrowserFontCacheStorage,
    ResolvedFontFace,
    StdlibFontCacheStorage,
    blob_path,
    compile_fontset_css,
    load_builtin_fontset,
    load_builtin_fontset_text,
    packaged_yaml_digest,
    parse_fontset_text,
    parse_google_fonts_css,
    pull_fontset,
    read_manifest,
    remove_fontset,
    sweep_unreferenced_blobs,
)
from metabrowser.fonts.cache import (
    _dump_manifest_yaml,
    installed_fontset_path,
    manifest_path,
    write_font_cache_file,
)
from metabrowser.home import (
    CACHEDIR_TAG_CONTENT,
    CACHEDIR_TAG_PATH,
    CACHEDIR_TAG_SIGNATURE,
    PrivateFileTooLargeError,
)


def _fake_woff2(tag: bytes) -> bytes:
    return WOFF2_MAGIC + b"\x00\x01\x00\x00" + tag


class _FontTestServer:
    """Loopback HTTP server serving fake Google Fonts CSS2 stylesheets and `.woff2` blobs."""

    def __init__(
        self, routes: dict[str, tuple[int, dict[str, str], bytes]], *, delay_s: float = 0.0
    ) -> None:
        self.routes = routes
        self.delay_s = delay_s
        self.hits: dict[str, int] = {}
        self._lock = threading.Lock()
        parent = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                with parent._lock:
                    parent.hits[self.path] = parent.hits.get(self.path, 0) + 1
                if parent.delay_s > 0:
                    time.sleep(parent.delay_s)
                entry = parent.routes.get(self.path)
                if entry is None:
                    self.send_response(404)
                    self.end_headers()
                    self.wfile.write(b"not found")
                    return
                status, headers, body = entry
                self.send_response(status)
                for key, value in headers.items():
                    self.send_header(key, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: object) -> None:
                return

        class ReusableServer(socketserver.ThreadingTCPServer):
            allow_reuse_address = True

        self._server = ReusableServer(("127.0.0.1", 0), Handler)
        self.port = self._server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=2.0)


@contextmanager
def _serve(
    routes: dict[str, tuple[int, dict[str, str], bytes]], *, delay_s: float = 0.0
) -> Generator[_FontTestServer]:
    server = _FontTestServer(routes, delay_s=delay_s)
    server.start()
    try:
        yield server
    finally:
        server.stop()


def _loopback_fontset_yaml(
    *,
    fontset_id: str,
    base_url: str,
    mono_woff2_path: str = "/mono-v1.woff2",
    sans_medium: int = 520,
) -> str:
    doc: dict[str, Any] = {
        "softschema": {"contract": "metabrowser.fonts:Fontset/v1"},
        "id": fontset_id,
        "label": "Test Custom",
        "description": "Loopback test fontset.",
        "delivery": "cached",
        "roles": {
            "sans": {
                "family": "Test Sans",
                "fallback": "sans-serif",
                "variable_weight": True,
                "google_css": f"{base_url}/css2/sans",
                "subsets": ["latin"],
            },
            "serif": {
                "family": "Test Serif",
                "fallback": "serif",
                "variable_weight": False,
            },
            "mono": {
                "family": "Test Mono",
                "fallback": "monospace",
                "variable_weight": True,
                "feature_settings": '"ss01" 1',
                "faces": [
                    {
                        "url": f"{base_url}{mono_woff2_path}",
                        "weight": "300 800",
                        "style": "normal",
                    }
                ],
            },
        },
        "metrics": {
            "sans_ex_height": 0.52,
            "sans_char_advance": 0.48,
            "serif_char_advance": 0.49,
        },
        "weights": {
            "sans_light": 370,
            "sans_regular": 400,
            "sans_medium": sans_medium,
            "sans_bold": 670,
            "prose_regular": 400,
            "prose_headings": 410,
            "prose_bold": 660,
            "mono_regular": 400,
            "mono_bold": 650,
        },
    }
    return yaml.safe_dump(doc, sort_keys=False)


def test_parse_google_fonts_css_filters_to_requested_subsets() -> None:
    css = """
    /* cyrillic */
    @font-face {
      font-family: 'Noto Sans';
      font-style: normal;
      font-weight: 200 900;
      src: url(https://fonts.gstatic.com/s/notosans/cyrillic.woff2) format('woff2');
      unicode-range: U+0301, U+0400-045F;
    }
    /* latin */
    @font-face {
      font-family: 'Noto Sans';
      font-style: normal;
      font-weight: 200 900;
      src: url(https://fonts.gstatic.com/s/notosans/latin.woff2) format('woff2');
      unicode-range: U+0000-00FF;
    }
    /* latin */
    @font-face {
      font-family: 'Noto Sans';
      font-style: italic;
      font-weight: 300 800;
      src: url(https://fonts.gstatic.com/s/notosans/latin-italic.woff2) format('woff2');
      unicode-range: U+0000-00FF;
    }
    """
    faces = parse_google_fonts_css(
        css, base_url="https://fonts.googleapis.com/css2?family=Noto+Sans", subsets=["latin"]
    )
    assert len(faces) == 2
    assert [f.style for f in faces] == ["normal", "italic"]
    assert all("latin" in f.url for f in faces)
    assert all("cyrillic" not in f.url for f in faces)


def test_pull_offline_hit_live_edit_and_stale_repull_sweep(tmp_path: Path) -> None:
    cache_root = tmp_path / "cache"
    sans_upright = _fake_woff2(b"sans-upright-v1")
    sans_italic = _fake_woff2(b"sans-italic-v1")
    mono_v1 = _fake_woff2(b"mono-v1")
    mono_v2 = _fake_woff2(b"mono-v2-replacement")

    css_body = (
        b"/* cyrillic */\n"
        b"@font-face { font-family: 'Test Sans'; font-style: normal; font-weight: 200 900; "
        b"src: url(/sans-cyrillic.woff2) format('woff2'); unicode-range: U+0400-045F; }\n"
        b"/* latin */\n"
        b"@font-face { font-family: 'Test Sans'; font-style: normal; font-weight: 200 900; "
        b"src: url(/sans-latin.woff2) format('woff2'); unicode-range: U+0000-00FF; }\n"
        b"/* latin */\n"
        b"@font-face { font-family: 'Test Sans'; font-style: italic; font-weight: 300 800; "
        b"src: url(/sans-latin-italic.woff2) format('woff2'); unicode-range: U+0000-00FF; }\n"
    )

    routes = {
        "/css2/sans": (200, {"Content-Type": "text/css"}, css_body),
        "/sans-latin.woff2": (200, {"Content-Type": "font/woff2"}, sans_upright),
        "/sans-latin-italic.woff2": (200, {"Content-Type": "font/woff2"}, sans_italic),
        "/mono-v1.woff2": (200, {"Content-Type": "font/woff2"}, mono_v1),
        "/mono-v2.woff2": (200, {"Content-Type": "font/woff2"}, mono_v2),
    }

    registry = FontsetRegistry(cache_root=cache_root, allow_loopback=True)
    mono_v1_sha = hashlib.sha256(mono_v1).hexdigest()
    mono_v2_sha = hashlib.sha256(mono_v2).hexdigest()

    with _serve(routes) as srv:
        raw_yaml = _loopback_fontset_yaml(fontset_id="custom-lab", base_url=srv.base_url)
        fs = parse_fontset_text(raw_yaml, allow_loopback=True)
        pulled = pull_fontset(
            fs,
            cache_root=cache_root,
            source_yaml_text=raw_yaml,
            allow_loopback=True,
        )
        assert pulled.status == "cached"
        assert pulled.face_count == 3  # 2 latin sans + 1 mono (cyrillic excluded!)
        assert pulled.downloaded_bytes == len(sans_upright) + len(sans_italic) + len(mono_v1)
        assert "/sans-cyrillic.woff2" not in srv.hits
        assert (cache_root / CACHEDIR_TAG_PATH).read_bytes() == CACHEDIR_TAG_CONTENT
        assert blob_path(cache_root, mono_v1_sha).is_file()
        assert manifest_path(cache_root, "custom-lab").is_file()
        inst = installed_fontset_path(cache_root, "custom-lab")
        assert inst.is_file()

        entry_before = registry.get("custom-lab")
        assert entry_before is not None
        assert entry_before.status == "cached"

    # Server is now STOPPED: offline second load and idempotent pull require zero network!
    offline_entry = registry.get("custom-lab")
    assert offline_entry is not None
    assert offline_entry.status == "cached"
    idempotent = pull_fontset(offline_entry.fontset, cache_root=cache_root, allow_loopback=True)  # type: ignore[arg-type]
    assert idempotent.downloaded_bytes == 0
    assert idempotent.face_count == 3

    # Live-edit weights in fonts/installed/custom-lab.fontset.yml (no URL change) -> instant ETag & CSS update, zero network!
    edited_yaml = raw_yaml.replace("sans_medium: 520", "sans_medium: 580")
    inst.write_text(edited_yaml, encoding="utf-8")
    edited_entry = registry.get("custom-lab")
    assert edited_entry is not None
    assert edited_entry.status == "cached"
    assert edited_entry.etag != offline_entry.etag
    assert edited_entry.fontset is not None
    assert edited_entry.fontset.weights.sans_medium == 580
    css = compile_fontset_css(edited_entry.fontset, edited_entry.manifest)
    assert "--weight-medium: 580;" in css

    # Live-edit font URL -> registry detects stale status, re-pull fetches new blob & sweeps orphan v1 blob!
    with _serve(routes) as srv2:
        stale_yaml = _loopback_fontset_yaml(
            fontset_id="custom-lab",
            base_url=srv2.base_url,
            mono_woff2_path="/mono-v2.woff2",
            sans_medium=580,
        )
        inst.write_text(stale_yaml, encoding="utf-8")
        stale_entry = registry.get("custom-lab")
        assert stale_entry is not None
        assert stale_entry.status == "stale"
        assert stale_entry.fontset is not None

        repulled = pull_fontset(stale_entry.fontset, cache_root=cache_root, allow_loopback=True)
        assert repulled.status == "cached"
        assert mono_v1_sha in repulled.swept_blobs
        assert not blob_path(cache_root, mono_v1_sha).exists()
        assert blob_path(cache_root, mono_v2_sha).is_file()
        refreshed = registry.get("custom-lab")
        assert refreshed is not None
        assert refreshed.status == "cached"

    # Remove fontset -> removes manifest + installed YAML + sweeps remaining blobs!
    removed = remove_fontset("custom-lab", cache_root=cache_root)
    assert removed.removed_manifest is True
    assert removed.removed_installed is True
    assert mono_v2_sha in removed.swept_blobs
    assert not blob_path(cache_root, mono_v2_sha).exists()
    assert registry.get("custom-lab") is None


def test_corrupt_edited_builtin_falls_back_gracefully(tmp_path: Path) -> None:
    cache_root = tmp_path / "cache"
    cache_root.mkdir(mode=0o700)
    write_font_cache_file(
        cache_root,
        "fonts/installed/noto.fontset.yml",
        b"id: noto\nweights:\n  sans_bold: 9999\n",
    )

    registry = FontsetRegistry(cache_root=cache_root)
    entry = registry.get("noto")
    assert entry is not None
    assert entry.status == "invalid"
    assert entry.errors
    # Effective fontset falls back to packaged Noto without raising!
    assert entry.effective_fontset is not None
    assert entry.effective_fontset.id == "noto"
    assert entry.effective_fontset.roles.mono.feature_settings == '"ss01" 1'


def test_downloader_rejects_non_woff2_oversized_and_off_allowlist_redirects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.fonts import downloader

    cache_root = tmp_path / "cache"
    routes = {
        "/css2/sans": (
            200,
            {"Content-Type": "text/css"},
            b"/* latin */\n@font-face { font-family: 'S'; font-weight: 400; src: url(/ok.woff2) format('woff2'); }\n",
        ),
        "/ok.woff2": (200, {"Content-Type": "font/woff2"}, _fake_woff2(b"ok")),
        "/bad-magic.woff2": (200, {"Content-Type": "text/html"}, b"<html>not a font</html>"),
        "/huge.woff2": (200, {"Content-Type": "font/woff2"}, _fake_woff2(b"A" * 1024)),
        "/redirect-evil.woff2": (302, {"Location": "https://evil.example/steal.woff2"}, b""),
    }

    with _serve(routes) as srv:
        bad_magic_fs = parse_fontset_text(
            _loopback_fontset_yaml(
                fontset_id="bad-magic", base_url=srv.base_url, mono_woff2_path="/bad-magic.woff2"
            ),
            allow_loopback=True,
        )
        with pytest.raises(FontDownloadError, match="not a valid WOFF2"):
            pull_fontset(bad_magic_fs, cache_root=cache_root, allow_loopback=True)

        redirect_fs = parse_fontset_text(
            _loopback_fontset_yaml(
                fontset_id="bad-redir",
                base_url=srv.base_url,
                mono_woff2_path="/redirect-evil.woff2",
            ),
            allow_loopback=True,
        )
        with pytest.raises(FontDownloadError, match="not an allowlisted font URL"):
            pull_fontset(redirect_fs, cache_root=cache_root, allow_loopback=True)

        monkeypatch.setattr(downloader, "MAX_FONT_FILE_BYTES", 128)
        huge_fs = parse_fontset_text(
            _loopback_fontset_yaml(
                fontset_id="too-big", base_url=srv.base_url, mono_woff2_path="/huge.woff2"
            ),
            allow_loopback=True,
        )
        with pytest.raises(FontDownloadError, match="exceeded limit"):
            pull_fontset(huge_fs, cache_root=cache_root, allow_loopback=True)


def test_incomplete_manifest_scan_defers_sweep_until_recovery(tmp_path: Path) -> None:
    from unittest.mock import patch

    from metabrowser.home import PrivateDirectory

    root = tmp_path / "cache"
    raw = _fake_woff2(b"shared")
    digest = hashlib.sha256(raw).hexdigest()
    keep = write_font_cache_file(root, f"fonts/blobs/{digest}.woff2", raw)
    orphan = write_font_cache_file(root, f"fonts/blobs/{'a' * 64}.woff2", b"orphan")
    manifest = FontsetManifest(
        fontset_id="noto",
        sources_digest=load_builtin_fontset("noto").sources_digest(),
        pulled_at="2026-12-28T00:00:00Z",
        faces=[
            ResolvedFontFace(
                role="sans",
                weight="400",
                sha256=digest,
                size_bytes=len(raw),
                source_url="https://fonts.gstatic.com/shared.woff2",
            )
        ],
    )
    write_font_cache_file(root, "fonts/manifests/noto.yml", b"incomplete: [")
    assert sweep_unreferenced_blobs(root) == ()
    assert keep.read_bytes() == raw
    assert orphan.exists()
    write_font_cache_file(root, "fonts/manifests/noto.yml", _dump_manifest_yaml(manifest).encode())
    with patch.object(PrivateDirectory, "list_regular_stats", side_effect=PermissionError):
        assert sweep_unreferenced_blobs(root) == ()
    with patch.object(DEFAULT_FONT_CACHE_STORAGE, "read_file_bounded", side_effect=PermissionError):
        assert sweep_unreferenced_blobs(root) == ()
    assert keep.read_bytes() == raw
    assert orphan.exists()
    assert sweep_unreferenced_blobs(root) == ("a" * 64,)
    assert keep.read_bytes() == raw
    assert not orphan.exists()


def test_normal_pull_repairs_a_corrupt_blob_with_the_expected_name(tmp_path: Path) -> None:
    root = tmp_path / "cache"
    stock = load_builtin_fontset("public")
    data = _fake_woff2(b"original")
    calls: list[str] = []

    def fetch(url: str, _limit: int) -> bytes:
        calls.append(url)
        if "fonts.googleapis.com" in url:
            return b"@font-face {src: url('https://fonts.gstatic.com/face.woff2') format('woff2');}"
        return data

    pull_fontset(stock, cache_root=root, fetch_bytes=fetch)
    path = blob_path(root, hashlib.sha256(data).hexdigest())
    calls.clear()
    path.write_bytes(data[:-1] + b"!")
    repair = pull_fontset(stock, cache_root=root, fetch_bytes=fetch)
    assert calls
    assert repair.downloaded_bytes == len(data)
    assert path.read_bytes() == data
    calls.clear()
    pull_fontset(stock, cache_root=root, fetch_bytes=fetch)
    assert calls == []


def test_offline_gate_rechecks_retries_and_injected_fetches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.fonts import downloader

    offline = False
    calls = 0

    class Opener:
        def open(self, _request: object, *, timeout: float) -> None:
            nonlocal calls, offline
            calls += 1
            offline = True
            raise TimeoutError

    monkeypatch.setattr("urllib.request.build_opener", lambda *_: Opener())
    with pytest.raises(downloader.FontOfflineError):
        downloader._default_fetch_bytes(
            "https://fonts.gstatic.com/test.woff2", 256, is_offline=lambda: offline
        )
    assert calls == 1

    offline = False
    calls = 0

    def fetch(_url: str, _limit: int) -> bytes:
        nonlocal calls, offline
        calls += 1
        offline = True
        return b"@font-face {src: url('https://fonts.gstatic.com/face.woff2') format('woff2');}"

    with pytest.raises(downloader.FontOfflineError):
        pull_fontset(
            load_builtin_fontset("public"),
            cache_root=tmp_path / "cache",
            fetch_bytes=fetch,
            is_offline=lambda: offline,
        )
    assert calls == 1


def test_concurrent_pulls_coalesce_via_single_flight_lock(tmp_path: Path) -> None:
    cache_root = tmp_path / "cache"
    sans_blob = _fake_woff2(b"concurrent-sans")
    mono_blob = _fake_woff2(b"concurrent-mono")
    routes = {
        "/css2/sans": (
            200,
            {"Content-Type": "text/css"},
            b"/* latin */\n@font-face { font-family: 'S'; font-weight: 400; src: url(/s.woff2) format('woff2'); }\n",
        ),
        "/s.woff2": (200, {"Content-Type": "font/woff2"}, sans_blob),
        "/mono-v1.woff2": (200, {"Content-Type": "font/woff2"}, mono_blob),
    }

    with _serve(routes, delay_s=0.03) as srv:
        raw = _loopback_fontset_yaml(fontset_id="shared-race", base_url=srv.base_url)
        fs = parse_fontset_text(raw, allow_loopback=True)
        outcomes: list[int] = []
        errors: list[Exception] = []

        def worker() -> None:
            try:
                res = pull_fontset(fs, cache_root=cache_root, allow_loopback=True)
                outcomes.append(res.downloaded_bytes)
            except Exception as exc:  # pragma: no cover
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5.0)

        assert not errors
        assert len(outcomes) == 5
        # Exactly one thread performed the download; the other 4 observed the cached manifest!
        assert sorted(outcomes) == [0, 0, 0, 0, len(sans_blob) + len(mono_blob)]
        assert srv.hits["/s.woff2"] == 1
        assert srv.hits["/mono-v1.woff2"] == 1


def test_fonts_dirname_matches_cache_layout_constant() -> None:
    from metabrowser.cache.paths import FONTS
    from metabrowser.fonts.cache import FONTS_DIRNAME

    assert FONTS_DIRNAME == FONTS


def test_parse_google_fonts_css_is_linear_time_and_accepts_weight_1000() -> None:
    import time

    from metabrowser.fonts.downloader import parse_google_fonts_css

    # Previously caused >10s quadratic ReDoS on 32 KiB without colons.
    adversarial = "@font-face{" + ("a" * 65536) + "}"
    started = time.monotonic()
    assert parse_google_fonts_css(adversarial, base_url="https://fonts.googleapis.com/css2") == []
    assert time.monotonic() - started < 0.5

    # CSS Fonts 4 variable range 100 1000 parses cleanly.
    css_1000 = (
        "/* latin */\n"
        "@font-face {\n"
        "  font-family: 'DM Sans';\n"
        "  font-style: normal;\n"
        "  font-weight: 100 1000;\n"
        "  font-stretch: 75% 125%;\n"
        "  src: url(https://fonts.gstatic.com/dm.woff2) format('woff2');\n"
        "  unicode-range: U+0000-00FF;\n"
        "}\n"
    )
    faces = parse_google_fonts_css(css_1000, base_url="https://fonts.googleapis.com/css2")
    assert len(faces) == 1
    assert faces[0].weight == "100 1000"
    assert faces[0].stretch == "75% 125%"


def test_failed_pull_does_not_pollute_installed_and_yml_precedes_json(tmp_path: Path) -> None:
    cache_root = tmp_path / "cache"
    cache_root.mkdir(mode=0o700)
    registry = FontsetRegistry(cache_root=cache_root, allow_loopback=True)

    # Failed download must NOT leave behind a phantom fonts/installed/custom-fail.fontset.yml.
    with _serve({"/css2/sans": (404, {"Content-Type": "text/plain"}, b"nope")}) as srv:
        raw = _loopback_fontset_yaml(fontset_id="custom-fail", base_url=srv.base_url)
        fs = parse_fontset_text(raw, allow_loopback=True)
        with pytest.raises(FontDownloadError):
            pull_fontset(
                fs,
                cache_root=cache_root,
                source_yaml_text=raw,
                materialize_installed=True,
                overwrite_installed=True,
                allow_loopback=True,
            )
    assert not installed_fontset_path(cache_root, "custom-fail").exists()
    assert registry.get("custom-fail") is None

    # .fontset.yml takes precedence over sibling .fontset.json, and overwrite_installed removes .json.
    sys_yaml = load_builtin_fontset_text("system")
    sys_json = yaml.safe_load(sys_yaml)
    sys_json["label"] = "Old JSON System"
    write_font_cache_file(
        cache_root,
        "fonts/installed/system.fontset.json",
        yaml.safe_dump(sys_json, sort_keys=False).encode("utf-8"),
    )
    entry_json = registry.get("system")
    assert entry_json is not None and entry_json.label == "Old JSON System"

    sys_model = load_builtin_fontset("system").model_copy(deep=True)
    sys_model.label = "New YML System"
    pull_fontset(
        sys_model,
        cache_root=cache_root,
        materialize_installed=True,
        overwrite_installed=True,
    )
    assert not (cache_root / "fonts/installed/system.fontset.json").exists()
    entry_yml = registry.get("system")
    assert entry_yml is not None and entry_yml.label == "New YML System"


def test_concurrent_two_fontset_pulls_never_sweep_each_others_blobs(tmp_path: Path) -> None:
    cache_root = tmp_path / "cache"
    cache_root.mkdir(mode=0o700)
    b1 = WOFF2_MAGIC + b"fontset-alpha-blob"
    b2 = WOFF2_MAGIC + b"fontset-beta-blob"
    m1 = WOFF2_MAGIC + b"mono-alpha-blob"
    m2 = WOFF2_MAGIC + b"mono-beta-blob"
    routes = {
        "/css2/sans": (
            200,
            {"Content-Type": "text/css"},
            b"/* latin */\n@font-face { font-family: 'A'; font-weight: 400; src: url(/a.woff2) format('woff2'); }\n",
        ),
        "/a.woff2": (200, {"Content-Type": "font/woff2"}, b1),
        "/b.woff2": (200, {"Content-Type": "font/woff2"}, b2),
        "/mono-v1.woff2": (200, {"Content-Type": "font/woff2"}, m1),
        "/mono-v2.woff2": (200, {"Content-Type": "font/woff2"}, m2),
        "/css2/sans-b": (
            200,
            {"Content-Type": "text/css"},
            b"/* latin */\n@font-face { font-family: 'B'; font-weight: 400; src: url(/b.woff2) format('woff2'); }\n",
        ),
    }
    with _serve(routes, delay_s=0.02) as srv:
        raw_a = _loopback_fontset_yaml(
            fontset_id="alpha-set", base_url=srv.base_url, mono_woff2_path="/mono-v1.woff2"
        )
        raw_b = _loopback_fontset_yaml(
            fontset_id="beta-set", base_url=srv.base_url, mono_woff2_path="/mono-v2.woff2"
        ).replace("/css2/sans", "/css2/sans-b")
        fs_a = parse_fontset_text(raw_a, allow_loopback=True)
        fs_b = parse_fontset_text(raw_b, allow_loopback=True)
        errors: list[Exception] = []

        def run_pull(fs: object) -> None:
            try:
                pull_fontset(fs, cache_root=cache_root, allow_loopback=True)  # type: ignore[arg-type]
            except Exception as exc:  # pragma: no cover
                errors.append(exc)

        t1 = threading.Thread(target=run_pull, args=(fs_a,))
        t2 = threading.Thread(target=run_pull, args=(fs_b,))
        t1.start()
        t2.start()
        t1.join(timeout=5.0)
        t2.join(timeout=5.0)
        assert not errors

    reg = FontsetRegistry(cache_root=cache_root, allow_loopback=True)
    ea = reg.get("alpha-set")
    eb = reg.get("beta-set")
    assert ea is not None and ea.status == "cached"
    assert eb is not None and eb.status == "cached"


def test_registry_handles_missing_blobs_symlink_refusal_and_toctou(tmp_path: Path) -> None:
    cache_root = tmp_path / "cache"
    cache_root.mkdir(mode=0o700)

    # Plant a symlink inside fonts/installed/; registry must ignore it instead of reading outside cache.
    outside = tmp_path / "secret.yml"
    outside.write_text(load_builtin_fontset_text("system"), encoding="utf-8")
    inst_dir = cache_root / "fonts/installed"
    inst_dir.mkdir(parents=True, mode=0o700)
    (cache_root / "fonts").chmod(0o700)
    (inst_dir / "sym-set.fontset.yml").symlink_to(outside)

    reg = FontsetRegistry(cache_root=cache_root)
    assert reg.get("sym-set") is None

    # Missing blob clears entry.manifest and changes ETag once restored.
    raw = WOFF2_MAGIC + b"blob-recovery"
    digest = hashlib.sha256(raw).hexdigest()
    fs = load_builtin_fontset("noto")
    manifest = FontsetManifest(
        fontset_id="noto",
        sources_digest=fs.sources_digest(),
        pulled_at="2026-12-28T00:00:00Z",
        faces=[
            ResolvedFontFace(
                role="sans",
                weight="400",
                style="normal",
                sha256=digest,
                size_bytes=len(raw),
                source_url="https://fonts.gstatic.com/noto.woff2",
            )
        ],
    )
    write_font_cache_file(
        cache_root,
        "fonts/manifests/noto.yml",
        _dump_manifest_yaml(manifest).encode("utf-8"),
    )
    missing = reg.get("noto")
    assert missing is not None
    assert missing.status == "not_cached"
    assert missing.manifest is None

    write_font_cache_file(cache_root, f"fonts/blobs/{digest}.woff2", raw)
    restored = reg.get("noto")
    assert restored is not None
    assert restored.status == "cached"
    assert restored.manifest is not None
    assert restored.etag != missing.etag


def test_pull_downloads_role_glyph_overrides_and_records_override_index(tmp_path: Path) -> None:
    cache_root = tmp_path / "cache"
    cache_root.mkdir(mode=0o700)
    sans_blob = WOFF2_MAGIC + b"atkinson-primary"
    ov_blob = WOFF2_MAGIC + b"noto-numeral-donor"
    mono_blob = WOFF2_MAGIC + b"gsc-mono"
    routes = {
        "/css2/sans": (
            200,
            {"Content-Type": "text/css"},
            b"/* latin */\n@font-face { font-family: 'Atkinson'; font-weight: 200 800; src: url(/atk.woff2) format('woff2'); unicode-range: U+0000-00FF; }\n",
        ),
        "/css2/override": (
            200,
            {"Content-Type": "text/css"},
            b"/* latin */\n@font-face { font-family: 'Noto Sans'; font-weight: 200 900; src: url(/noto.woff2) format('woff2'); unicode-range: U+0000-00FF; }\n",
        ),
        "/atk.woff2": (200, {"Content-Type": "font/woff2"}, sans_blob),
        "/noto.woff2": (200, {"Content-Type": "font/woff2"}, ov_blob),
        "/mono-v1.woff2": (200, {"Content-Type": "font/woff2"}, mono_blob),
    }
    with _serve(routes) as srv:
        raw_doc = yaml.safe_load(
            _loopback_fontset_yaml(fontset_id="hyper-local", base_url=srv.base_url)
        )
        raw_doc["roles"]["sans"]["overrides"] = [
            {
                "family": "Noto Sans",
                "unicode_range": "U+0030-0039",
                "size_adjust": "93.6%",
                "google_css": f"{srv.base_url}/css2/override",
                "subsets": ["latin"],
            }
        ]
        raw_yaml = yaml.safe_dump(raw_doc, sort_keys=False)
        fs = parse_fontset_text(raw_yaml, allow_loopback=True)
        res = pull_fontset(
            fs,
            cache_root=cache_root,
            source_yaml_text=raw_yaml,
            materialize_installed=True,
            overwrite_installed=True,
            allow_loopback=True,
        )
    assert res.status == "cached"
    assert res.face_count == 3
    manifest = read_manifest(cache_root, "hyper-local")
    assert manifest is not None
    ov_faces = [f for f in manifest.faces if f.override_index == 0]
    assert len(ov_faces) == 1
    assert ov_faces[0].role == "sans"
    assert ov_faces[0].unicode_range == "U+0030-0039"
    assert ov_faces[0].sha256 == hashlib.sha256(ov_blob).hexdigest()

    # Overwriting that cached ID with a delivery=system fontset removes its stale manifest
    # and sweeps all orphaned blobs atomically.
    sys_override = load_builtin_fontset("system").model_copy(update={"id": "hyper-local"})
    sys_res = pull_fontset(
        sys_override,
        cache_root=cache_root,
        materialize_installed=True,
        overwrite_installed=True,
    )
    assert sys_res.status == "system"
    assert read_manifest(cache_root, "hyper-local") is None
    assert len(sys_res.swept_blobs) == 3
    assert list((cache_root / "fonts/blobs").glob("*.woff2")) == []


def test_untouched_builtin_auto_upgrades_while_user_edits_are_preserved(tmp_path: Path) -> None:
    from metabrowser.fonts import (
        FontsetManifest,
        ResolvedFontFace,
        load_builtin_fontset_text,
        packaged_yaml_digest,
    )
    from metabrowser.fonts.cache import _dump_manifest_yaml

    cache_root = tmp_path / "cache"
    cache_root.mkdir(mode=0o700)

    current_text = load_builtin_fontset_text("public")
    current_fs = load_builtin_fontset("public")
    current_sha = packaged_yaml_digest(current_text)

    # Simulate an untouched installed YAML written by an older metab release (different mono weight).
    old_text = current_text.replace("mono_regular: 400", "mono_regular: 450")
    assert old_text != current_text
    old_sha = packaged_yaml_digest(old_text)

    blob = _fake_woff2(b"public-upgrade-blob")
    blob_sha = hashlib.sha256(blob).hexdigest()
    write_font_cache_file(cache_root, CACHEDIR_TAG_PATH, CACHEDIR_TAG_CONTENT)
    write_font_cache_file(cache_root, f"fonts/blobs/{blob_sha}.woff2", blob)
    write_font_cache_file(
        cache_root, "fonts/installed/public.fontset.yml", old_text.encode("utf-8")
    )
    manifest = FontsetManifest(
        fontset_id="public",
        sources_digest=current_fs.sources_digest(),
        packaged_sha256=old_sha,
        pulled_at="2026-12-28T00:00:00Z",
        faces=[
            ResolvedFontFace(
                role="sans",
                weight="300 800",
                style="normal",
                unicode_range="U+0000-00FF",
                sha256=blob_sha,
                size_bytes=len(blob),
                source_url="https://fonts.gstatic.com/public.woff2",
            )
        ],
    )
    write_font_cache_file(
        cache_root,
        "fonts/manifests/public.yml",
        _dump_manifest_yaml(manifest).encode("utf-8"),
    )

    # 1. Registry immediately serves the upgraded packaged built-in without waiting for --reset.
    registry = FontsetRegistry(cache_root=cache_root)
    entry = registry.get("public")
    assert entry is not None
    assert entry.edited is False
    assert entry.status == "cached"
    assert entry.fontset is not None
    assert entry.fontset.weights.mono_regular == 400

    # A warmup uses the current package offline, leaving the editable file and
    # its origin alone. A later process must still recognize that file as stock.
    inst = installed_fontset_path(cache_root, "public")
    original = inst.stat()
    pulled = pull_fontset(
        current_fs,
        cache_root=cache_root,
        source_yaml_text=current_text,
        packaged_sha256=current_sha,
        materialize_installed=True,
        overwrite_installed=False,
    )
    assert pulled.downloaded_bytes == 0
    assert os.path.samestat(inst.stat(), original)
    assert inst.read_text() == old_text
    updated_manifest = read_manifest(cache_root, "public")
    assert updated_manifest is not None
    assert updated_manifest.packaged_sha256 == old_sha
    fresh = FontsetRegistry(cache_root=cache_root).get("public")
    assert fresh is not None and not fresh.edited and fresh.fontset == current_fs

    # 3. Genuine user edit is honored by the registry and preserved by regular pull.
    user_edited = current_text.replace("sans_medium: 550", "sans_medium: 605")
    inst.write_text(user_edited, encoding="utf-8")
    edited_entry = registry.get("public")
    assert edited_entry is not None
    assert edited_entry.edited is True
    assert edited_entry.fontset is not None
    assert edited_entry.fontset.weights.sans_medium == 605

    # A previously selected packaged built-in must not replace the override's
    # offline manifest if the edit happened before the pull acquired its lock.
    with pytest.raises(OSError, match="installed override"):
        pull_fontset(
            current_fs,
            cache_root=cache_root,
            source_yaml_text=current_text,
            packaged_sha256=current_sha,
            force=True,
            fetch_bytes=lambda *_: pytest.fail("a stale stock pull must not fetch"),
        )
    assert read_manifest(cache_root, "public") == updated_manifest
    assert inst.read_text(encoding="utf-8") == user_edited

    pull_fontset(
        edited_entry.fontset,
        cache_root=cache_root,
        source_yaml_text=None,
        packaged_sha256=None,
        materialize_installed=True,
        overwrite_installed=False,
    )
    assert "sans_medium: 605" in inst.read_text(encoding="utf-8")


@pytest.mark.parametrize("replace", [False, True])
@pytest.mark.parametrize("during", ["download", "commit"])
def test_builtin_upgrade_preserves_edits_and_offline_fonts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, replace: bool, during: str
) -> None:
    root = tmp_path / "cache"
    stock = load_builtin_fontset_text("public")
    old = stock.replace("mono_regular: 400", "mono_regular: 450")
    edited = old.replace("sans_medium: 550", "sans_medium: 605").encode()
    current = load_builtin_fontset("public")
    installed = write_font_cache_file(root, "fonts/installed/public.fontset.yml", old.encode())
    sibling = write_font_cache_file(root, "fonts/installed/public.fontset.json", b"{}")
    blob = _fake_woff2(b"offline")

    def fetch(url: str, _limit: int) -> bytes:
        if "fonts.googleapis.com" in url:
            return b"@font-face {src: url('https://fonts.gstatic.com/face.woff2') format('woff2');}"
        return blob

    pull_fontset(
        parse_fontset_text(old),
        cache_root=root,
        source_yaml_text=old,
        packaged_sha256=packaged_yaml_digest(old),
        fetch_bytes=fetch,
    )
    manifest = manifest_path(root, "public")
    prior = manifest.read_bytes()
    offline = blob_path(root, hashlib.sha256(blob).hexdigest())
    assert offline.read_bytes() == blob
    blob = _fake_woff2(b"upgrade")
    real_replace = os.replace

    def save() -> None:
        if replace:
            editor = installed.with_suffix(".save")
            editor.write_bytes(edited)
            real_replace(editor, installed)
        else:
            installed.write_bytes(edited)

    def save_before_rename(src: Path, dst: Path) -> None:
        if dst in (installed, manifest) and installed.read_bytes() != edited:
            save()
        real_replace(src, dst)

    def download(url: str, limit: int) -> bytes:
        if during == "download" and installed.read_bytes() != edited:
            save()
        return fetch(url, limit)

    monkeypatch.setattr(os, "replace", save_before_rename)
    with pytest.raises(OSError, match="changed"):
        pull_fontset(
            current,
            cache_root=root,
            source_yaml_text=stock,
            packaged_sha256=packaged_yaml_digest(stock),
            force=True,
            fetch_bytes=download,
        )
    assert installed.read_bytes() == edited
    assert sibling.read_bytes() == b"{}"
    assert manifest.read_bytes() == prior
    assert offline.read_bytes() == _fake_woff2(b"offline")
    entry = FontsetRegistry(cache_root=root).get("public")
    assert entry is not None and entry.edited and entry.fontset is not None
    assert entry.status == "cached"
    assert entry.fontset.weights.sans_medium == 605


@pytest.mark.parametrize("backend", [MetaBrowserFontCacheStorage(), StdlibFontCacheStorage()])
@pytest.mark.parametrize("cache_hit", [False, True])
def test_first_pull_does_not_replace_an_editor_save_after_sync(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, backend: FontCacheStorage, cache_hit: bool
) -> None:
    root = tmp_path / "cache"
    stock = load_builtin_fontset_text("public")
    edited = (stock + "# saved by an editor\n").encode()
    installed = installed_fontset_path(root, "public")
    manifest = manifest_path(root, "public")

    def fetch(url: str, _limit: int) -> bytes:
        if "fonts.googleapis.com" in url:
            return b"@font-face {src: url('https://fonts.gstatic.com/face.woff2') format('woff2');}"
        return _fake_woff2(b"first")

    def pull() -> None:
        pull_fontset(
            load_builtin_fontset("public"),
            cache_root=root,
            source_yaml_text=stock,
            packaged_sha256=packaged_yaml_digest(stock),
            fetch_bytes=fetch,
            storage=backend,
        )

    if cache_hit:
        pull()
        installed.unlink()
    prior = manifest.read_bytes() if cache_hit else None
    real_sync = os.fsync

    def save_after_sync(fd: int) -> None:
        real_sync(fd)
        for temporary in installed.parent.glob("*.tmp"):
            if os.path.samestat(os.fstat(fd), temporary.stat()):
                installed.write_bytes(edited)

    monkeypatch.setattr(os, "fsync", save_after_sync)
    with pytest.raises(OSError, match="changed"):
        pull()
    assert installed.read_bytes() == edited
    assert (manifest.read_bytes() if manifest.exists() else None) == prior
    assert not list(installed.parent.glob("*.tmp"))


@pytest.mark.parametrize("event", ["during_download", "after_commit", "failed_sync"])
def test_obsolete_or_failed_pull_does_not_sweep_another_manifests_faces(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, event: str
) -> None:
    root = tmp_path / "cache"
    current = load_builtin_fontset("public")
    blob = _fake_woff2(b"previous")

    def fetch(url: str, _limit: int) -> bytes:
        if "fonts.googleapis.com" in url:
            return b"@font-face {src: url('https://fonts.gstatic.com/face.woff2') format('woff2');}"
        return blob

    pull_fontset(current, cache_root=root, fetch_bytes=fetch)
    path = manifest_path(root, "public")
    prior = path.read_bytes()
    other = prior + b"# new manifest\n"
    offline = blob_path(root, hashlib.sha256(blob).hexdigest())
    blob = _fake_woff2(b"next")
    real_replace = os.replace

    def intercept_commit(src: Path, dst: Path) -> None:
        real_replace(src, dst)
        if dst == path and path.read_bytes() != prior:
            if event == "failed_sync":
                raise OSError("simulated failure after rename")
            if event == "after_commit":
                path.write_bytes(other)

    def download(url: str, limit: int) -> bytes:
        if event == "during_download":
            path.write_bytes(other)
        return fetch(url, limit)

    monkeypatch.setattr(os, "replace", intercept_commit)
    with pytest.raises(OSError):
        pull_fontset(current, cache_root=root, fetch_bytes=download, force=True)
    assert path.read_bytes() == (prior if event == "failed_sync" else other)
    assert offline.read_bytes() == _fake_woff2(b"previous")


def test_cached_reset_checks_manifest_growth_before_replacing_edits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.fonts import cache

    root = tmp_path / "cache"
    stock = load_builtin_fontset_text("public")
    edited = stock + "# local customization\n"

    def fetch(url: str, _limit: int) -> bytes:
        if "fonts.googleapis.com" in url:
            return b"@font-face {src: url('https://fonts.gstatic.com/face.woff2') format('woff2');}"
        return _fake_woff2(b"offline")

    pull_fontset(
        parse_fontset_text(edited), source_yaml_text=edited, cache_root=root, fetch_bytes=fetch
    )
    path = manifest_path(root, "public")
    prior = path.read_bytes()
    # Reset adds the packaged digest even when it can reuse every cached face.
    monkeypatch.setattr(cache, "MANIFEST_MAX_BYTES", len(prior))
    with pytest.raises(PrivateFileTooLargeError, match="manifest"):
        pull_fontset(
            load_builtin_fontset("public"),
            source_yaml_text=stock,
            packaged_sha256=packaged_yaml_digest(stock),
            cache_root=root,
            overwrite_installed=True,
            fetch_bytes=lambda *_: pytest.fail("a cached reset must not download"),
        )
    assert path.read_bytes() == prior
    assert installed_fontset_path(root, "public").read_bytes() == edited.encode()


def test_oversized_resolved_manifest_keeps_the_previous_offline_fontset(tmp_path: Path) -> None:
    root = tmp_path / "cache"
    doc = yaml.safe_load(load_builtin_fontset_text("system"))
    doc.update(id="studio", delivery="cached")
    sans = doc["roles"]["sans"]
    sans["faces"] = [{"url": "https://fonts.gstatic.com/base.woff2"}]
    original = yaml.safe_dump(doc)
    offline = _fake_woff2(b"offline")
    pull_fontset(
        parse_fontset_text(original),
        source_yaml_text=original,
        cache_root=root,
        fetch_bytes=lambda *_: offline,
    )
    manifest = manifest_path(root, "studio")
    prior = manifest.read_bytes()
    # A small definition expands each override's Unicode range into every resolved face.
    sans["overrides"] = [
        {
            "family": "Donor",
            "unicode_range": ",".join(f"U+{start + n:04X}" for n in range(450)),
            "faces": [{"url": f"https://fonts.gstatic.com/{i}.woff2"} for i in range(32)],
        }
        for start in (0, 500, 1000)
    ]
    replacement = yaml.safe_dump(doc)
    assert len(replacement.encode()) < FONTSET_MAX_BYTES
    with pytest.raises(PrivateFileTooLargeError, match="manifest"):
        pull_fontset(
            parse_fontset_text(replacement),
            source_yaml_text=replacement,
            cache_root=root,
            overwrite_installed=True,
            force=True,
            fetch_bytes=lambda *_: _fake_woff2(b"replacement"),
        )
    assert manifest.read_bytes() == prior
    assert installed_fontset_path(root, "studio").read_bytes() == original.encode()
    assert [p.read_bytes() for p in (root / "fonts/blobs").iterdir()] == [offline]
    assert (
        FontsetRegistry(cache_root=root).read_blob(hashlib.sha256(offline).hexdigest()) == offline
    )


@pytest.mark.parametrize("area", ["installed", "manifests", "blobs"])
def test_font_pull_checks_all_directory_limits_before_publishing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, area: str
) -> None:
    from metabrowser.fonts import cache

    root = tmp_path / "cache"
    current = load_builtin_fontset("public")
    blob = _fake_woff2(b"first")

    def fetch(url: str, _limit: int) -> bytes:
        if "fonts.googleapis.com" in url:
            return b"@font-face {src: url('https://fonts.gstatic.com/face.woff2') format('woff2');}"
        return blob

    pull_fontset(current, cache_root=root, fetch_bytes=fetch)
    if area == "blobs":
        monkeypatch.setattr(cache, "MAX_BLOB_FILES", 1)
    else:
        monkeypatch.setattr(cache, "MAX_FONTSET_FILES", 1)
        if area == "manifests":
            installed_fontset_path(root, "public").unlink()
        else:
            manifest_path(root, "public").unlink()
    original = blob_path(root, hashlib.sha256(blob).hexdigest())
    blob = _fake_woff2(b"second")
    with pytest.raises(OSError, match=f"fonts/{area}"):
        pull_fontset(load_builtin_fontset("noto"), cache_root=root, fetch_bytes=fetch)
    assert original.read_bytes() == _fake_woff2(b"first")
    assert not blob_path(root, hashlib.sha256(blob).hexdigest()).exists()
    assert not manifest_path(root, "noto").exists()
    assert not installed_fontset_path(root, "noto").exists()


def test_font_cache_storage_protocol_supports_stdlib_and_custom_injection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert isinstance(DEFAULT_FONT_CACHE_STORAGE, MetaBrowserFontCacheStorage)
    assert isinstance(DEFAULT_FONT_CACHE_STORAGE, FontCacheStorage)

    stdlib_root = tmp_path / "stdlib-cache"
    stdlib_storage = StdlibFontCacheStorage(default_root=stdlib_root)
    assert isinstance(stdlib_storage, FontCacheStorage)
    assert stdlib_storage.default_cache_root() == stdlib_root

    # Recording spy wrapping StdlibFontCacheStorage verifies every cache/registry op
    # routes through the injected FontCacheStorage without touching metabrowser.home.
    calls: list[str] = []

    class RecordingDirectory:
        def __init__(self, rel: str, inner: Any) -> None:
            self._rel = rel
            self._inner = inner

        def open(self, name: str, flags: int) -> int:
            calls.append(f"dir.open:{self._rel}/{name}")
            return int(self._inner.open(name, flags))

        def list_regular_names(self) -> list[str]:
            calls.append(f"dir.list_regular_names:{self._rel}")
            return list(self._inner.list_regular_names())

        def unlink_regular(self, name: str) -> bool:
            calls.append(f"dir.unlink_regular:{self._rel}/{name}")
            return bool(self._inner.unlink_regular(name))

        def stat_entry(self, name: str) -> Any:
            calls.append(f"dir.stat_entry:{self._rel}/{name}")
            return self._inner.stat_entry(name)

    class RecordingStorage(StdlibFontCacheStorage):
        def ensure_directory(self, base: Path, relative_path: str = "") -> Path:
            calls.append(f"ensure_directory:{relative_path}")
            return super().ensure_directory(base, relative_path)

        @contextmanager
        def open_directory(
            self, base: Path, relative_path: str, *, shared: Any = "repair"
        ) -> Generator[Any]:
            calls.append(f"open_directory:{relative_path}")
            with super().open_directory(base, relative_path, shared=shared) as handle:
                yield RecordingDirectory(relative_path, handle)

        def write_file_atomic(
            self, base: Path, relative_path: str, data: bytes, *, replace: bool = True
        ) -> None:
            calls.append(f"write_file_atomic:{relative_path}")
            super().write_file_atomic(base, relative_path, data, replace=replace)

        def read_file_bounded(
            self, base: Path, relative_path: str, *, max_bytes: int, shared: Any = "repair"
        ) -> bytes:
            calls.append(f"read_file_bounded:{relative_path}")
            return super().read_file_bounded(
                base, relative_path, max_bytes=max_bytes, shared=shared
            )

        def ensure_cachedir_tag(self, base: Path) -> None:
            calls.append("ensure_cachedir_tag")
            super().ensure_cachedir_tag(base)

    # Poison metabrowser.home primitives (both on home and bound in fonts.cache)
    # to prove the injected backend never calls them.
    import metabrowser.fonts.cache as fonts_cache_mod
    import metabrowser.home as mb_home

    def _forbidden(*_args: object, **_kwargs: object) -> Any:
        raise AssertionError(
            "metabrowser.home should not be called when custom storage is injected"
        )

    for attr in (
        "application_cache",
        "ensure_private_directory",
        "write_private_file_atomic",
        "read_private_file_bounded",
        "open_private_file",
        "private_directory",
    ):
        monkeypatch.setattr(mb_home, attr, _forbidden)
        monkeypatch.setattr(fonts_cache_mod, attr, _forbidden)

    spy = RecordingStorage(default_root=stdlib_root)
    assert isinstance(spy, FontCacheStorage)

    sans_blob = _fake_woff2(b"stdlib-sans")
    mono_blob = _fake_woff2(b"stdlib-mono")
    routes = {
        "/css2/sans": (
            200,
            {"Content-Type": "text/css"},
            b"/* latin */\n@font-face { font-family: 'S'; font-weight: 400; src: url(/s.woff2) format('woff2'); }\n",
        ),
        "/s.woff2": (200, {"Content-Type": "font/woff2"}, sans_blob),
        "/mono-v1.woff2": (200, {"Content-Type": "font/woff2"}, mono_blob),
    }

    with _serve(routes) as srv:
        raw_yaml = _loopback_fontset_yaml(fontset_id="stdlib-set", base_url=srv.base_url)
        fs = parse_fontset_text(raw_yaml, allow_loopback=True)
        pulled = pull_fontset(
            fs,
            source_yaml_text=raw_yaml,
            allow_loopback=True,
            storage=spy,
        )
    assert pulled.status == "cached"
    assert pulled.face_count == 2
    assert (stdlib_root / CACHEDIR_TAG_PATH).read_bytes() == CACHEDIR_TAG_CONTENT
    assert "ensure_cachedir_tag" in calls
    assert any(c.startswith("write_file_atomic:fonts/blobs/") for c in calls)

    registry = FontsetRegistry(allow_loopback=True, storage=spy)
    assert registry.cache_root == stdlib_root
    entry = registry.get("stdlib-set")
    assert entry is not None
    assert entry.status == "cached"
    assert entry.manifest is not None
    assert len(entry.manifest.faces) == 2

    # StdlibFontCacheStorage enforces traversal, symlink, and bounded-read guards.
    with pytest.raises(ValueError, match="relative path"):
        spy.read_file_bounded(stdlib_root, "../escape", max_bytes=64)
    with pytest.raises(ValueError, match="larger than its reader allows"):
        spy.read_file_bounded(stdlib_root, "fonts/manifests/stdlib-set.yml", max_bytes=4)
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    (stdlib_root / "fonts/installed/sym.fontset.yml").symlink_to(outside)
    assert registry.get("sym") is None

    # Removal through the injected backend cleans manifest, installed YAML, and blobs.
    removed = remove_fontset("stdlib-set", storage=spy)
    assert removed.removed_manifest is True
    assert removed.removed_installed is True
    assert len(removed.swept_blobs) == 2
    assert registry.get("stdlib-set") is None
    # Verify directory enumeration, stat, lock verification, and unlink all went through
    # FontCacheDirectory rather than raw filesystem bypasses.
    assert "dir.list_regular_names:fonts/installed" in calls
    assert "dir.list_regular_names:fonts/blobs" in calls
    assert any(c.startswith("dir.stat_entry:fonts/locks/") for c in calls)
    assert any(c.startswith("dir.stat_entry:fonts/installed/") for c in calls)
    assert any(c.startswith("dir.unlink_regular:fonts/blobs/") for c in calls)


def test_stdlib_storage_hardening_cachedir_tag_parity_and_digest_newlines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os
    import stat

    from metabrowser.fonts import packaged_yaml_digest

    storage = StdlibFontCacheStorage()

    # 1. Intermediate symlink traversal is refused on every StdlibFontCacheStorage operation.
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir(mode=0o700)
    (outside_dir / "leak.txt").write_bytes(b"secret")
    sym_root = tmp_path / "sym-cache"
    sym_root.mkdir(mode=0o700)
    (sym_root / "fonts").symlink_to(outside_dir)

    with pytest.raises(OSError), storage.open_directory(sym_root, "fonts", shared="keep"):
        pass
    with pytest.raises(OSError):
        storage.read_file_bounded(sym_root, "fonts/leak.txt", max_bytes=64, shared="keep")
    with pytest.raises(OSError):
        storage.write_file_atomic(sym_root, "fonts/new.txt", b"x")
    with pytest.raises(OSError):
        storage.ensure_directory(sym_root, "fonts/sub")

    # 2. Directory handle cannot be used after exiting its context manager.
    real_root = tmp_path / "real-cache"
    storage.ensure_directory(real_root, "fonts/blobs")
    storage.write_file_atomic(real_root, "fonts/blobs/sample.woff2", _fake_woff2(b"ok"))
    with storage.open_directory(real_root, "fonts/blobs", shared="keep") as escaped:
        assert escaped.list_regular_names() == ["sample.woff2"]
    with pytest.raises(ValueError, match="after its context exited"):
        escaped.list_regular_names()
    with pytest.raises(ValueError, match="after its context exited"):
        escaped.stat_entry("sample.woff2")
    with pytest.raises(ValueError, match="after its context exited"):
        escaped.unlink_regular("sample.woff2")
    with pytest.raises(ValueError, match="after its context exited"):
        escaped.open("sample.woff2", os.O_RDONLY)

    # 3. Permissive pre-existing directories are refused under shared="refuse" and tightened
    #    under ensure_directory / shared="repair".
    if os.name == "posix":
        perm_dir = real_root / "fonts" / "perm"
        perm_dir.mkdir(mode=0o755)
        perm_dir.chmod(0o755)
        with (
            pytest.raises(PermissionError),
            storage.open_directory(real_root, "fonts/perm", shared="refuse"),
        ):
            pass
        storage.ensure_directory(real_root, "fonts/perm")
        assert stat.S_IMODE(perm_dir.stat().st_mode) & (stat.S_IRWXG | stat.S_IRWXO) == 0

    # 4. ensure_cachedir_tag repairs corrupted tags and preserves valid >64-byte third-party tags
    #    identically on both MetaBrowserFontCacheStorage and StdlibFontCacheStorage.
    long_valid_tag = CACHEDIR_TAG_SIGNATURE + b"\n# " + (b"comment-" * 20) + b"\n"
    assert len(long_valid_tag) > 64
    for idx, backend in enumerate((MetaBrowserFontCacheStorage(), StdlibFontCacheStorage())):
        tag_root = tmp_path / f"tag-root-{idx}"
        tag_file = tag_root / CACHEDIR_TAG_PATH
        backend.ensure_cachedir_tag(tag_root)
        assert tag_file.read_bytes() == CACHEDIR_TAG_CONTENT

        tag_file.write_bytes(b"corrupted-tag")
        backend.ensure_cachedir_tag(tag_root)
        assert tag_file.read_bytes() == CACHEDIR_TAG_CONTENT

        tag_file.write_bytes(long_valid_tag)
        backend.ensure_cachedir_tag(tag_root)
        assert tag_file.read_bytes() == long_valid_tag

    # 5. StdlibFontCacheStorage.default_cache_root validates env paths against relative/'..' values.
    monkeypatch.delenv("METABROWSER_CACHE_DIR", raising=False)
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    for bad in ("", "relative/cache", "/tmp/../escape"):
        monkeypatch.setenv("METABROWSER_CACHE_DIR", bad)
        with pytest.raises(ValueError, match="METABROWSER_CACHE_DIR"):
            storage.default_cache_root()
    monkeypatch.delenv("METABROWSER_CACHE_DIR", raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", "relative/xdg")
    with pytest.raises(ValueError, match="XDG_CACHE_HOME"):
        storage.default_cache_root()

    # 6. packaged_yaml_digest normalizes CRLF / CR / LF across bytes and str inputs.
    lf_text = "id: public\nlabel: Public\n"
    crlf_bytes = b"id: public\r\nlabel: Public\r\n"
    assert packaged_yaml_digest(lf_text) == packaged_yaml_digest(crlf_bytes)
    assert packaged_yaml_digest(lf_text) == packaged_yaml_digest("id: public\r\nlabel: Public\r\n")

    # 7. Registry and manifest_blobs_present retry PrivateStorageError(replaced=True) on
    #    concurrent atomic replacement instead of degrading to invalid/missing.
    from metabrowser.fonts.cache import manifest_blobs_present
    from metabrowser.home import (
        PrivateStorageError,
        PrivateStorageLocation,
        PrivateStorageViolation,
    )

    retry_root = tmp_path / "retry-cache"
    storage.ensure_directory(retry_root, "fonts/installed")
    storage.ensure_directory(retry_root, "fonts/blobs")
    storage.ensure_directory(retry_root, "fonts/manifests")
    blob_bytes = _fake_woff2(b"retry-blob")
    blob_sha = hashlib.sha256(blob_bytes).hexdigest()
    storage.write_file_atomic(retry_root, f"fonts/blobs/{blob_sha}.woff2", blob_bytes)
    storage.write_file_atomic(
        retry_root,
        "fonts/installed/public.fontset.yml",
        load_builtin_fontset_text("public").encode("utf-8"),
    )
    retry_manifest = FontsetManifest(
        fontset_id="public",
        sources_digest=load_builtin_fontset("public").sources_digest(),
        pulled_at="2026-12-30T00:00:00Z",
        faces=[
            ResolvedFontFace(
                role="sans",
                weight="400",
                style="normal",
                sha256=blob_sha,
                size_bytes=len(blob_bytes),
                source_url="https://fonts.gstatic.com/public.woff2",
            )
        ],
    )
    storage.write_file_atomic(
        retry_root,
        "fonts/manifests/public.yml",
        _dump_manifest_yaml(retry_manifest).encode("utf-8"),
    )

    injected_races: dict[str, int] = {}

    class FlakyReplaceDirectory:
        def __init__(self, inner: Any) -> None:
            self._inner = inner

        def open(self, name: str, flags: int) -> int:
            count = injected_races.get(name, 0)
            injected_races[name] = count + 1
            if count == 0:
                raise PrivateStorageError(
                    PrivateStorageViolation.UNVERIFIABLE,
                    PrivateStorageLocation.ENTRY,
                    retry_root / name,
                    replaced=True,
                )
            return int(self._inner.open(name, flags))

        def list_regular_names(self) -> list[str]:
            return list(self._inner.list_regular_names())

        def unlink_regular(self, name: str) -> bool:
            return bool(self._inner.unlink_regular(name))

        def stat_entry(self, name: str) -> Any:
            return self._inner.stat_entry(name)

    class FlakyReplaceStorage(StdlibFontCacheStorage):
        @contextmanager
        def open_directory(
            self, base: Path, relative_path: str, *, shared: Any = "repair"
        ) -> Generator[Any]:
            with super().open_directory(base, relative_path, shared=shared) as inner:
                yield FlakyReplaceDirectory(inner)

    flaky = FlakyReplaceStorage(default_root=retry_root)
    assert manifest_blobs_present(retry_root, retry_manifest, storage=flaky) is True
    assert injected_races[f"{blob_sha}.woff2"] == 2
    retry_reg = FontsetRegistry(cache_root=retry_root, storage=flaky)
    retry_entry = retry_reg.get("public")
    assert retry_entry is not None
    assert retry_entry.status == "cached"
    assert injected_races["public.fontset.yml"] == 2
