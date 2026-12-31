"""Tests for the dev-only Design System Playground Starlette host and fontset registry API."""

from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Literal, cast

from devtools.design_playground.fonts import build_catalog
from devtools.design_playground.server import REPO_ROOT, create_playground_app
from metabrowser.cli.asgi_client import InProcessClient
from metabrowser.fonts import (
    FONTSET_MAX_BYTES,
    WOFF2_MAGIC,
    FontFaceSource,
    FontGlyphOverrideSpec,
    FontRoleSpec,
    Fontset,
    FontsetRegistry,
    load_builtin_fontset,
)
from metabrowser.fonts.schema import is_allowed_font_url


def _make_cache_dir(tmp_path: Path, name: str = "cache") -> Path:
    cache = tmp_path / name
    cache.mkdir(mode=0o700)
    return cache


def _json_bytes(payload: object) -> bytes:
    return json.dumps(payload).encode("utf-8")


def _custom_system_fontset(fontset_id: str = "studio-sys") -> dict[str, Any]:
    base = load_builtin_fontset("system").model_dump(mode="json")
    base["id"] = fontset_id
    base["label"] = "Studio System"
    base["description"] = "Custom system pairing for tests."
    base["weights"]["sans_bold"] = 660
    return base


def _custom_cached_fontset(fontset_id: str, woff2_url: str) -> dict[str, Any]:
    base = load_builtin_fontset("system").model_dump(mode="json")
    base["id"] = fontset_id
    base["label"] = "Studio Cached"
    base["description"] = "Custom loopback-cached pairing for tests."
    base["delivery"] = "cached"
    base["roles"]["mono"] = {
        "family": "Studio Mono",
        "fallback": base["roles"]["mono"]["fallback"],
        "variable_weight": False,
        "faces": [
            {
                "url": woff2_url,
                "weight": "400",
                "style": "normal",
            }
        ],
    }
    return base


class _LoopbackFontServer:
    """Ephemeral loopback HTTP server serving minimal valid WOFF2 binaries for pull tests."""

    def __init__(self, routes: dict[str, bytes]) -> None:
        self._routes = routes
        routes_ref = routes

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                data = routes_ref.get(self.path)
                if data is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", "font/woff2")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, format: str, *args: object) -> None:
                del format, args

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        port = self._server.server_address[1]
        return f"http://127.0.0.1:{port}"

    def __enter__(self) -> _LoopbackFontServer:
        self._thread.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)


def test_playground_catalog_invariants_and_schema_compatibility() -> None:
    catalog = build_catalog()
    sans_ids = {item["id"] for item in catalog["sans"]}
    serif_ids = {item["id"] for item in catalog["serif"]}
    mono_ids = {item["id"] for item in catalog["mono"]}

    assert len(catalog["sans"]) == 29
    assert len(catalog["serif"]) == 30
    assert len(catalog["mono"]) == 24
    all_ids = sans_ids | serif_ids | mono_ids
    assert len(all_ids) == 83

    # Profiles match catalog options 1:1 with matching role assignments.
    profiles = catalog["profiles"]
    assert set(profiles) == all_ids
    for role in ("sans", "serif", "mono"):
        for opt in catalog[role]:
            prof = profiles[opt["id"]]
            assert prof["role"] == role
            assert 0.0 <= prof["italicAngle"] <= 25.0, opt["id"]
            if prof["hasItalic"]:
                assert prof["italicAngle"] > 0.0, opt["id"]
            assert not opt["label"].startswith(("KPress", "Clean")), opt["label"]
            assert opt["fallback"].strip(), opt["id"]
            if opt["source"] == "bundled":
                assert opt["google_css"] is None, opt["id"]

            # Every option's remote sources and descriptors must satisfy FontRoleSpec.
            export_css = opt.get("export_google_css") or opt["google_css"]
            if export_css is not None:
                assert is_allowed_font_url(export_css), opt["id"]
            faces: list[FontFaceSource] = []
            for face in opt.get("faces", []):
                style: Literal["normal", "italic"] = (
                    "italic" if face.get("style") == "italic" else "normal"
                )
                faces.append(
                    FontFaceSource(
                        url=face["url"],
                        weight=face["weight"],
                        style=style,
                    )
                )
            overrides: list[FontGlyphOverrideSpec] = [
                FontGlyphOverrideSpec.model_validate(ov) for ov in opt.get("overrides", [])
            ]
            FontRoleSpec(
                family=opt["probe"],
                fallback=opt["fallback"],
                variable_weight=opt["variable_weight"],
                stretch=opt.get("stretch"),
                feature_settings=opt.get("feature_settings"),
                google_css=export_css,
                faces=faces,
                overrides=overrides,
            )

    # Initial load must never pull Google Fonts automatically.
    assert catalog["sans"][0]["google_css"] is None
    assert catalog["serif"][0]["google_css"] is None
    assert catalog["mono"][0]["google_css"] is None

    # KPress bundled options expose export_google_css matching kpress.fontset.yml.
    kpress = load_builtin_fontset("kpress")
    sans_by_id = {item["id"]: item for item in catalog["sans"]}
    serif_by_id = {item["id"]: item for item in catalog["serif"]}
    mono_by_id = {item["id"]: item for item in catalog["mono"]}
    assert sans_by_id["source-sans-3"].get("export_google_css") == kpress.roles.sans.google_css
    assert serif_by_id["pt-serif"].get("export_google_css") == kpress.roles.serif.google_css
    assert "Charter" in serif_by_id["charter"]["fallback"]
    for new_serif in (
        "manuale",
        "libre-baskerville",
        "baskervville",
        "libertinus-serif",
        "charis-sil",
    ):
        assert new_serif in serif_by_id
    for donor_sans in ("arimo", "radio-canada"):
        assert donor_sans in sans_by_id
    for fixed_sans in (
        "public-sans",
        "schibsted-grotesk",
        "dm-sans",
        "atkinson-hyperlegible-next",
        "onest",
        "golos-text",
        "google-sans-flex",
    ):
        assert sans_by_id[fixed_sans].get("overrides"), fixed_sans

    # Google Sans Code adapts its g-story to the paired sans (ss01 for 1-story g, native 2-story g otherwise).
    assert mono_by_id["google-sans-code"].get("story_features") == {"g1": '"ss01" 1', "g2": ""}
    presets_by_id = {preset["id"]: preset for preset in catalog["presets"]}
    assert presets_by_id["kpress-google-sans-code"].get("monoFeatures") is None
    assert not (
        {"kpress", "hyperlegible", "noto", "public", "hanken", "plex", "system"}
        & set(presets_by_id)
    )

    # Unified 9-rung weights using production --mb-* / --weight-* tokens.
    assert len(catalog["weights"]) == 9
    assert all(item["step"] == 10 for item in catalog["weights"])
    assert all(not item["css_var"].startswith("--pg-") for item in catalog["weights"])
    weight_ids = {item["id"] for item in catalog["weights"]}
    for preset in catalog["presets"]:
        assert preset["sans"] in sans_ids
        assert preset["serif"] in serif_ids
        assert preset["mono"] in mono_ids
        assert set(preset.get("weights", {})).issubset(weight_ids)

    assert len(catalog["headings"]) == 6
    scale_ids = {item["id"] for item in catalog["scales"]}
    assert {
        "proseLineHeight",
        "labelCapsScale",
        "serifSizeAdjust",
        "monoSizeAdjust",
        "inlineCodeScale",
    }.issubset(scale_ids)


def test_playground_asgi_serves_shell_assets_and_real_metabrowser_routes(tmp_path: Path) -> None:
    cache = _make_cache_dir(tmp_path)
    app = create_playground_app(REPO_ROOT, cache_root=cache)

    async def exercise() -> None:
        async with InProcessClient(cast(Any, app), label="design-playground") as client:
            index = await client.get("/")
            assert index.status_code == 200
            html = index.text()
            assert "Design System Playground" in html
            # No external stylesheet <link> on initial load; Google Fonts load strictly on demand.
            assert 'href="https://fonts.googleapis.com' not in html
            assert "/static/styles.css" in html
            assert "/plugin-static/diff/styles.css" in html
            assert "/kpress-static/" in html

            config_resp = await client.get("/playground/api/config")
            assert config_resp.status_code == 200
            payload = config_resp.json()
            assert payload["repo_name"] == REPO_ROOT.name
            assert any(doc["path"] == "docs/design-system.md" for doc in payload["docs"])
            fontset_ids = [item["id"] for item in payload["fontsets"]]
            assert fontset_ids[:7] == [
                "kpress",
                "public",
                "hanken",
                "hyperlegible",
                "noto",
                "plex",
                "system",
            ]

            for asset in (
                "/playground/assets/playground.css",
                "/playground/assets/tuner.js",
                "/playground/assets/tabs.js",
                "/playground/assets/matrix.js",
                "/static/styles.css",
                "/plugin-static/diff/styles.css",
            ):
                resp = await client.get(asset)
                assert resp.status_code == 200, asset
                assert len(resp.body) > 0, asset

            doc_resp = await client.get("/api/kpress/render?path=README.md&view=document")
            assert doc_resp.status_code == 200
            rendered = doc_resp.json()
            assert "<h1" in rendered["html"]

    asyncio.run(exercise())


def test_playground_handles_non_git_folder_cleanly(tmp_path: Path) -> None:
    folder = tmp_path / "plain"
    folder.mkdir()
    (folder / "notes.md").write_text("# Notes\n\nPlain folder check.\n", encoding="utf-8")
    cache = _make_cache_dir(tmp_path)
    app = create_playground_app(folder, cache_root=cache)

    async def exercise() -> None:
        async with InProcessClient(cast(Any, app), label="design-playground-plain") as client:
            config_resp = await client.get("/playground/api/config")
            assert config_resp.status_code == 200
            payload = config_resp.json()
            assert payload["commits"] == []
            assert payload["docs"] == [{"path": "notes.md", "label": "notes.md"}]
            assert [item["id"] for item in payload["fontsets"]][:7] == [
                "kpress",
                "public",
                "hanken",
                "hyperlegible",
                "noto",
                "plex",
                "system",
            ]

    asyncio.run(exercise())


def test_playground_fontset_yaml_and_import_round_trip(tmp_path: Path) -> None:
    cache = _make_cache_dir(tmp_path)
    app = create_playground_app(REPO_ROOT, cache_root=cache)

    async def exercise() -> None:
        async with InProcessClient(cast(Any, app), label="design-playground-yaml") as client:
            listing = await client.get("/playground/api/fontsets")
            assert listing.status_code == 200
            listing_data = listing.json()
            assert listing_data["default"] == "public"
            by_id = {item["id"]: item for item in listing_data["fontsets"]}
            assert [item["id"] for item in listing_data["fontsets"]][:7] == [
                "kpress",
                "public",
                "hanken",
                "hyperlegible",
                "noto",
                "plex",
                "system",
            ]
            for builtin_id in ("kpress", "public", "hanken", "hyperlegible", "noto", "plex"):
                assert by_id[builtin_id]["fontset"] is not None

                yaml_resp = await client.post(
                    "/playground/api/fontset-yaml",
                    body=_json_bytes({"fontset": by_id[builtin_id]["fontset"]}),
                )
                assert yaml_resp.status_code == 200
                yaml_payload = yaml_resp.json()
                assert f"id: {builtin_id}" in yaml_payload["yaml"]

                import_resp = await client.post(
                    "/playground/api/fontset-import",
                    body=_json_bytes({"text": yaml_payload["yaml"]}),
                )
                assert import_resp.status_code == 200
                round_tripped = Fontset.model_validate(import_resp.json()["fontset"])
                assert round_tripped == load_builtin_fontset(builtin_id)
                if builtin_id == "hyperlegible":
                    assert len(round_tripped.roles.sans.overrides) == 1
                    ov = round_tripped.roles.sans.overrides[0]
                    assert ov.family == "Radio Canada"
                    assert ov.unicode_range == "U+0030-0039"
                    assert ov.size_adjust == "96.8%"
                    assert round_tripped.roles.mono.feature_settings == '"ss01" 1'
                    assert round_tripped.sizes.inline_code_scale == 0.945
                    assert round_tripped.sizes.code_block_scale == 0.885
                elif builtin_id == "noto":
                    assert round_tripped.roles.mono.feature_settings == '"ss01" 1'
                    assert round_tripped.sizes.inline_code_scale == 0.94
                    assert round_tripped.sizes.code_block_scale == 0.88
                    assert round_tripped.weights.prose_regular == 380
                    assert round_tripped.sizes.prose_line_height == 1.6
                    assert round_tripped.sizes.label_caps_scale == 0.92
                elif builtin_id == "public":
                    assert round_tripped.roles.serif.family == "Gelasio"
                    assert round_tripped.roles.serif.size_adjust == "103.4%"
                    assert round_tripped.roles.mono.size_adjust == "98.8%"
                    assert round_tripped.sizes.label_caps_scale == 0.91
                    assert round_tripped.sizes.prose_line_height == 1.58
                    assert round_tripped.sizes.inline_code_scale == 0.96
                    assert round_tripped.sizes.code_block_scale == 0.9
                    assert round_tripped.weights.mono_regular == 400
                    assert len(round_tripped.roles.sans.overrides) == 1
                    ov = round_tripped.roles.sans.overrides[0]
                    assert ov.family == "Arimo"
                    assert ov.unicode_range == "U+0030-0039"
                    assert ov.size_adjust == "105.1%"
                    assert round_tripped.roles.mono.feature_settings is None
                elif builtin_id == "hanken":
                    assert round_tripped.roles.serif.family == "Charis SIL"
                    assert round_tripped.roles.mono.feature_settings is None
                elif builtin_id == "plex":
                    assert round_tripped.roles.sans.family == "IBM Plex Sans"
                    assert round_tripped.roles.serif.family == "IBM Plex Serif"
                    assert round_tripped.roles.mono.family == "IBM Plex Mono"
                    assert round_tripped.roles.mono.feature_settings is None

            # Invalid fontset schema returns 422 with structured error list.
            bad_yaml = await client.post(
                "/playground/api/fontset-yaml",
                body=_json_bytes({"fontset": {"id": "broken", "delivery": "system"}}),
            )
            assert bad_yaml.status_code == 422
            assert bad_yaml.json()["errors"]

            bad_import = await client.post(
                "/playground/api/fontset-import",
                body=_json_bytes({"text": "id: broken\nweights:\n  sans_bold: 9999\n"}),
            )
            assert bad_import.status_code == 422
            assert bad_import.json()["errors"]

            # Oversized text rejected with 413; malformed JSON rejected with 400.
            oversized = await client.post(
                "/playground/api/fontset-import",
                body=_json_bytes({"text": "a" * (FONTSET_MAX_BYTES + 1)}),
            )
            assert oversized.status_code == 413

            malformed = await client.post("/playground/api/fontset-yaml", body=b"{not-json")
            assert malformed.status_code == 400

    asyncio.run(exercise())


def test_playground_fontset_save_pull_override_and_delete_round_trip(tmp_path: Path) -> None:
    cache = _make_cache_dir(tmp_path)
    woff2_bytes = WOFF2_MAGIC + (b"\x00" * 64)

    with _LoopbackFontServer({"/studio-mono.woff2": woff2_bytes}) as srv:
        app = create_playground_app(REPO_ROOT, cache_root=cache, allow_loopback=True)
        cached_payload = _custom_cached_fontset(
            "studio-cached", f"{srv.base_url}/studio-mono.woff2"
        )
        system_payload = _custom_system_fontset("studio-sys")

        async def exercise() -> None:
            async with InProcessClient(cast(Any, app), label="design-playground-crud") as client:
                # 1. Save custom delivery=system fontset.
                sys_resp = await client.post(
                    "/playground/api/fontsets/studio-sys",
                    body=_json_bytes({"fontset": system_payload}),
                )
                assert sys_resp.status_code == 200
                sys_data = sys_resp.json()
                assert sys_data["entry"]["status"] == "system"
                assert sys_data["pulled"]["status"] == "system"
                assert Path(sys_data["entry"]["installedPath"]).is_file()

                # 2. Save custom delivery=cached fontset pulled from loopback server.
                cached_resp = await client.post(
                    "/playground/api/fontsets/studio-cached",
                    body=_json_bytes({"fontset": cached_payload, "pull": True}),
                )
                assert cached_resp.status_code == 200
                cached_data = cached_resp.json()
                assert cached_data["entry"]["status"] == "cached"
                assert cached_data["pulled"]["faceCount"] == 1
                assert cached_data["pulled"]["downloadedBytes"] == len(woff2_bytes)
                installed_cached = Path(cached_data["entry"]["installedPath"])
                assert installed_cached.is_file()

                # Visible both via HTTP route and direct FontsetRegistry inspection.
                listed = await client.get("/playground/api/fontsets")
                assert listed.status_code == 200
                listed_by_id = {item["id"]: item for item in listed.json()["fontsets"]}
                assert listed_by_id["studio-sys"]["status"] == "system"
                assert listed_by_id["studio-cached"]["status"] == "cached"

                reg = FontsetRegistry(cache, allow_loopback=True)
                reg_cached = reg.get("studio-cached")
                assert reg_cached is not None
                assert reg_cached.status == "cached"
                assert reg_cached.manifest is not None
                assert len(reg_cached.manifest.faces) == 1

                # 3. Save delivery=cached with pull=False writes YAML only (status=not_cached).
                yaml_only_payload = _custom_cached_fontset(
                    "studio-unpulled", f"{srv.base_url}/studio-mono.woff2"
                )
                alt_sibling = cache / "fonts/installed/studio-unpulled.fontset.yaml"
                alt_sibling.write_text("stale: true\n", encoding="utf-8")
                no_pull_resp = await client.post(
                    "/playground/api/fontsets/studio-unpulled",
                    body=_json_bytes({"fontset": yaml_only_payload, "pull": False}),
                )
                assert no_pull_resp.status_code == 200
                no_pull_data = no_pull_resp.json()
                assert no_pull_data["pulled"] is None
                assert no_pull_data["entry"]["status"] == "not_cached"
                assert Path(no_pull_data["entry"]["installedPath"]).is_file()
                assert not alt_sibling.exists()

                # 4. Upstream 404 during pull returns 502 and leaves no broken entry.
                missing_payload = _custom_cached_fontset(
                    "studio-missing", f"{srv.base_url}/missing.woff2"
                )
                fail_resp = await client.post(
                    "/playground/api/fontsets/studio-missing",
                    body=_json_bytes({"fontset": missing_payload, "pull": True}),
                )
                assert fail_resp.status_code == 502
                assert fail_resp.json()["detail"]
                assert reg.get("studio-missing") is None

                # 5. DELETE custom cached fontset removes YAML, manifest, and sweeps its blob.
                del_resp = await client.request("DELETE", "/playground/api/fontsets/studio-cached")
                assert del_resp.status_code == 200
                del_data = del_resp.json()
                assert del_data["removed"]["removedManifest"] is True
                assert del_data["removed"]["removedInstalled"] is True
                assert len(del_data["removed"]["sweptBlobs"]) == 1
                assert not installed_cached.exists()
                assert all(item["id"] != "studio-cached" for item in del_data["fontsets"])
                assert reg.get("studio-cached") is None

                # 6. Editing a built-in override and deleting it resets back to stock built-in.
                edited_system = load_builtin_fontset("system").model_dump(mode="json")
                edited_system["weights"]["sans_bold"] = 640
                edit_resp = await client.post(
                    "/playground/api/fontsets/system",
                    body=_json_bytes({"fontset": edited_system}),
                )
                assert edit_resp.status_code == 200
                assert edit_resp.json()["entry"]["builtin"] is True
                assert edit_resp.json()["entry"]["edited"] is True
                assert edit_resp.json()["entry"]["fontset"]["weights"]["sans_bold"] == 640

                reset_resp = await client.request("DELETE", "/playground/api/fontsets/system")
                assert reset_resp.status_code == 200
                reset_entry = next(
                    item for item in reset_resp.json()["fontsets"] if item["id"] == "system"
                )
                assert reset_entry["builtin"] is True
                assert reset_entry["edited"] is False
                assert reset_entry["installedPath"] is None
                assert reset_entry["fontset"]["weights"]["sans_bold"] == 700

                # 7. Validation errors: bad ID, mismatched ID, invalid body, non-bool flags.
                bad_id_post = await client.post(
                    "/playground/api/fontsets/Bad_ID",
                    body=_json_bytes({"fontset": system_payload}),
                )
                assert bad_id_post.status_code == 400
                bad_id_del = await client.request("DELETE", "/playground/api/fontsets/Bad_ID")
                assert bad_id_del.status_code == 400

                mismatch = await client.post(
                    "/playground/api/fontsets/different-id",
                    body=_json_bytes({"fontset": system_payload}),
                )
                assert mismatch.status_code == 422

                bad_pull_flag = await client.post(
                    "/playground/api/fontsets/studio-sys",
                    body=_json_bytes({"fontset": system_payload, "pull": "true"}),
                )
                assert bad_pull_flag.status_code == 400

                bad_force_flag = await client.post(
                    "/playground/api/fontsets/studio-sys",
                    body=_json_bytes({"fontset": system_payload, "force": 1}),
                )
                assert bad_force_flag.status_code == 400

                # 8. Valid fontset IDs like "yaml" and "import" never collide with utility routes.
                for reserved_like in ("yaml", "import"):
                    res_payload = _custom_system_fontset(reserved_like)
                    save_res = await client.post(
                        f"/playground/api/fontsets/{reserved_like}",
                        body=_json_bytes({"fontset": res_payload}),
                    )
                    assert save_res.status_code == 200, reserved_like
                    assert save_res.json()["entry"]["id"] == reserved_like
                    assert Path(save_res.json()["entry"]["installedPath"]).is_file()
                    del_res = await client.request(
                        "DELETE", f"/playground/api/fontsets/{reserved_like}"
                    )
                    assert del_res.status_code == 200, reserved_like

        asyncio.run(exercise())
