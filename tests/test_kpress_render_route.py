"""KPress host adapter and route contract tests."""

from __future__ import annotations

import asyncio
import gzip
import json
import re
import zlib
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

from kpress import (
    ASSET_MANIFEST_SCHEMA_VERSION,
    __version__,
)
from kpress import (
    runtime as kpress_runtime,
)
from kpress.models import KPressAsset
from starlette.testclient import TestClient

from metabrowser import kpress_adapter, server


class _FakeQuery:
    def __init__(self, params: dict[str, str]) -> None:
        self._params = params

    def get(self, key: str, default: str = "") -> str:
        return self._params.get(key, default)


def _request(
    *,
    query: dict[str, str] | None = None,
    path_params: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
) -> Any:
    request = Mock(spec=["query_params", "headers", "method", "path_params"])
    request.query_params = _FakeQuery(query or {})
    request.path_params = path_params or {}
    request.headers = headers or {}
    request.method = "GET"
    return request


def _json_body(response: Any) -> dict[str, Any]:
    return json.loads(response.body)


def _empty_asset_manifest() -> dict[str, object]:
    return {
        "schema_version": ASSET_MANIFEST_SCHEMA_VERSION,
        "assets": [],
        "import_map": {},
    }


def test_shell_kpress_asset_url_does_not_load_the_renderer_runtime(monkeypatch) -> None:
    sentinel = object()
    monkeypatch.setattr(kpress_adapter, "_kpress_runtime", sentinel)
    kpress_adapter._kpress_version_segment.cache_clear()

    rel_path = "fonts/source sans.woff2"
    actual = kpress_adapter.kpress_static_url(rel_path)

    # KPress composes the stamped prefix Metabrowser gives it the same way: the
    # stamp, then its own version segment (metabrowser.asset_stamps).
    prefix = kpress_adapter.kpress_asset_url_prefix()
    assert re.fullmatch(r"/kpress-static/@[0-9a-f]{16}/", prefix)
    assert actual == kpress_runtime.static_asset_url(rel_path, prefix=prefix)
    assert actual == f"{prefix}v{__version__}/fonts/source%20sans.woff2"
    assert kpress_adapter._kpress_runtime is sentinel


def test_prepare_browser_assets_resolves_the_two_shell_dependencies(monkeypatch) -> None:
    resolved: list[str] = []

    class RuntimeAssetNotFoundError(FileNotFoundError):
        pass

    fake_runtime = SimpleNamespace(
        KPressAssetNotFoundError=RuntimeAssetNotFoundError,
        get_static_asset=lambda path: (
            resolved.append(path)
            or KPressAsset(content=b"fixture", media_type="text/css", etag='"fixture"')
        ),
    )
    monkeypatch.setattr(kpress_adapter, "_kpress_runtime", fake_runtime)

    kpress_adapter.prepare_browser_assets(precompress=False)

    assert resolved == [
        "fonts/source-sans-3-latin-wght-normal.woff2",
        "css/style-tokens.css",
    ]


def test_prepare_browser_assets_preserves_missing_asset_context(monkeypatch) -> None:
    class RuntimeAssetNotFoundError(FileNotFoundError):
        pass

    missing = RuntimeAssetNotFoundError("not found: source-sans.woff2")

    def fail(_path: str) -> None:
        raise missing

    fake_runtime = SimpleNamespace(
        KPressAssetNotFoundError=RuntimeAssetNotFoundError,
        get_static_asset=fail,
    )
    monkeypatch.setattr(kpress_adapter, "_kpress_runtime", fake_runtime)

    try:
        kpress_adapter.prepare_browser_assets(precompress=False)
    except kpress_adapter.KPressAssetNotFoundError as exc:
        assert str(exc) == "not found: source-sans.woff2"
        assert exc.__cause__ is missing
    else:
        raise AssertionError("missing browser asset did not fail serve preparation")


def test_kpress_render_invalid_request_maps_to_400(tmp_path: Path, monkeypatch) -> None:
    """``server.py`` catches ``KPressInvalidRequestError`` and returns 400 with
    type ``kpress_render_error`` for malformed requests such as a bogus print
    profile.
    """

    server._set_root_dir(tmp_path)
    (tmp_path / "doc.md").write_text("# Doc\n")

    def _bad(**_kwargs: Any) -> dict[str, Any]:
        raise kpress_adapter.KPressInvalidRequestError("Unsupported KPress print profile 'bogus'")

    monkeypatch.setattr(kpress_adapter, "render_kpress_view", _bad)
    response = asyncio.run(
        server.api_kpress_render(_request(query={"path": "doc.md", "view": "rendered"}))
    )
    assert response.status_code == 400
    payload = _json_body(response)
    assert payload["type"] == "kpress_render_error"
    assert payload["error"] == "This document could not be rendered."
    assert "Unsupported KPress print profile" in payload["detail"]
    assert payload["diagnostics"] == ["Unsupported KPress print profile 'bogus'"]


def test_kpress_render_rejects_path_traversal(tmp_path: Path) -> None:
    server._set_root_dir(tmp_path)
    response = asyncio.run(
        server.api_kpress_render(_request(query={"path": "../outside.md", "view": "rendered"}))
    )
    assert response.status_code == 404


def test_kpress_render_accepts_bounded_transformed_source(tmp_path: Path) -> None:
    server._set_root_dir(tmp_path)
    (tmp_path / "doc.md").write_text("# Original\n")
    response = TestClient(server.app).post(
        "/api/kpress/render",
        json={
            "path": "doc.md",
            "view": "rendered",
            "profile": "document",
            "source_text": (
                '<span class="metabrowser-wiki-link" data-mb-wiki-target="Note">Note</span>\n'
            ),
        },
    )

    assert response.status_code == 200
    assert 'data-mb-wiki-target="Note"' in response.json()["html"]


def test_kpress_render_rejects_oversized_transformed_source(tmp_path: Path) -> None:
    server._set_root_dir(tmp_path)
    (tmp_path / "doc.md").write_text("# Original\n")
    response = TestClient(server.app).post(
        "/api/kpress/render",
        json={
            "path": "doc.md",
            "view": "rendered",
            "source_text": "x" * (server._TEXT_PREVIEW_MAX_CHUNK_BYTES + 1),
        },
    )

    assert response.status_code == 413
    assert response.json()["error"] == "This document is too large to render."
    assert response.json()["detail"] == "Transformed source exceeds safety limits"


def test_kpress_render_rejects_invalid_transformed_source_fields(tmp_path: Path) -> None:
    server._set_root_dir(tmp_path)
    (tmp_path / "doc.md").write_text("# Original\n")
    client = TestClient(server.app)
    invalid_profile = client.post(
        "/api/kpress/render",
        json={"path": "doc.md", "view": "rendered", "profile": 7, "source_text": "# Doc"},
    )
    falsy_profiles = [
        client.post(
            "/api/kpress/render",
            json={"path": "doc.md", "view": "rendered", "profile": falsy, "source_text": "# D"},
        )
        for falsy in (False, 0)
    ]
    invalid_encoding = client.post(
        "/api/kpress/render",
        content=b'{"path":"doc.md","view":"rendered","source_text":"\\ud800"}',
        headers={"content-type": "application/json"},
    )

    assert invalid_profile.status_code == 400
    assert invalid_profile.json()["error"] == "This document could not be rendered."
    assert invalid_profile.json()["detail"] == "Invalid render body fields"
    # A falsy non-string profile is malformed, as it is for export, rather than
    # silently selecting the default profile.
    assert [response.status_code for response in falsy_profiles] == [400, 400]
    assert invalid_encoding.status_code == 400
    assert invalid_encoding.json()["detail"].startswith("Invalid transformed source encoding")


def test_kpress_render_route_delegates_file_context(tmp_path: Path, monkeypatch) -> None:
    server._set_root_dir(tmp_path)
    (tmp_path / "doc.md").write_text("---\ntitle: Test\n---\n# Heading\n")
    seen: dict[str, Any] = {}

    def _fake_render(**kwargs: Any) -> dict[str, Any]:
        seen.update(kwargs)
        return {
            "type": "kpress-rendered-document",
            "html": '<article class="kpress kpress-doc">ok</article>',
            "profile": "document",
            "printable": True,
            "assets": _empty_asset_manifest(),
            "diagnostics": [],
        }

    monkeypatch.setattr(kpress_adapter, "render_kpress_view", _fake_render)
    response = asyncio.run(
        server.api_kpress_render(_request(query={"path": "doc.md", "view": "rendered"}))
    )
    assert response.status_code == 200
    payload = _json_body(response)
    assert payload["html"] == '<article class="kpress kpress-doc">ok</article>'
    assert seen["source_path"] == "doc.md"
    assert seen["source_text"].endswith("# Heading\n")
    assert seen["kind"] == "markdown"
    assert seen["view"] == "rendered"
    assert seen["frontmatter"] == {"title": "Test"}
    assert "theme_mode" not in seen
    assert "resolved_theme" not in seen


def test_kpress_render_route_forwards_the_toc_choice(tmp_path: Path, monkeypatch) -> None:
    """A document embedded in host navigation renders without a TOC.

    The Overview's README panel is the caller: the panel stack around it is
    already the reader's way through the folder, so a second navigation inside
    the embed competes with it. Suppressing it at the render beats host CSS,
    which would build the sidebar layout and then cover it up.
    """

    server._set_root_dir(tmp_path)
    (tmp_path / "doc.md").write_text("# Heading\n")
    seen: dict[str, Any] = {}

    def _fake_render(**kwargs: Any) -> dict[str, Any]:
        seen.update(kwargs)
        return {
            "type": "kpress-rendered-document",
            "html": "<article>ok</article>",
            "profile": "document",
            "printable": True,
            "assets": _empty_asset_manifest(),
            "diagnostics": [],
        }

    monkeypatch.setattr(kpress_adapter, "render_kpress_view", _fake_render)

    response = asyncio.run(
        server.api_kpress_render(
            _request(query={"path": "doc.md", "view": "rendered", "toc": "off"})
        )
    )
    assert response.status_code == 200
    assert seen["include_toc"] == "off"

    # Absent means KPress' own thresholds decide, which is what opening the
    # same README as a file must keep doing.
    seen.clear()
    response = asyncio.run(
        server.api_kpress_render(_request(query={"path": "doc.md", "view": "rendered"}))
    )
    assert response.status_code == 200
    assert seen["include_toc"] == "auto"


def test_kpress_auto_toc_thresholds_include_readme_and_skip_short_docs() -> None:
    """Repository README.md and 5-heading >=400-word docs show TOC; shorter docs stay uncluttered."""

    readme = Path(__file__).resolve().parent.parent / "README.md"
    text = readme.read_text(encoding="utf-8")
    rendered = kpress_adapter.render_kpress_view(
        source_text=text,
        source_path="README.md",
        kind="document",
        view="markdown",
        ext=".md",
        mtime_hash="toc-threshold-test",
        size=len(text.encode("utf-8")),
        include_toc="auto",
    )
    assert "kpress-toc" in rendered["html"], "repository README.md should render a TOC"

    para = ("word " * 90).strip()
    five_sections = "\n\n".join(f"## Section {i}\n\n{para}" for i in range(1, 6)) + "\n"
    four_sections = "\n\n".join(f"## Section {i}\n\n{para}" for i in range(1, 5)) + "\n"
    short_five = "\n\n".join(f"## Section {i}\n\nBrief line." for i in range(1, 6)) + "\n"

    for name, source, expect_toc in (
        ("five-long.md", five_sections, True),
        ("four-long.md", four_sections, False),
        ("five-short.md", short_five, False),
    ):
        result = kpress_adapter.render_kpress_view(
            source_text=source,
            source_path=name,
            kind="document",
            view="markdown",
            ext=".md",
            mtime_hash=f"toc-{name}",
            size=len(source.encode("utf-8")),
            include_toc="auto",
        )
        assert ("kpress-toc" in result["html"]) is expect_toc, name


def test_kpress_render_route_rejects_an_unknown_toc_value(tmp_path: Path, monkeypatch) -> None:
    """A typo must fail loudly rather than render the other layout."""

    server._set_root_dir(tmp_path)
    (tmp_path / "doc.md").write_text("# Heading\n")
    called = False

    def _fake_render(**_kwargs: Any) -> dict[str, Any]:
        nonlocal called
        called = True
        return {}

    monkeypatch.setattr(kpress_adapter, "render_kpress_view", _fake_render)
    response = asyncio.run(
        server.api_kpress_render(
            _request(query={"path": "doc.md", "view": "rendered", "toc": "none"})
        )
    )

    assert response.status_code == 400
    assert not called, "an out-of-contract value reached the renderer"


def test_kpress_render_route_uses_logical_size_for_gzip(tmp_path: Path, monkeypatch) -> None:
    server._set_root_dir(tmp_path)
    content = "---\ntitle: Compressed\n---\n# Heading\n" + ("Repeated content.\n" * 200)
    compressed = gzip.compress(content.encode())
    source = tmp_path / "doc.md.gz"
    source.write_bytes(compressed)
    seen: dict[str, Any] = {}

    def _fake_render(**kwargs: Any) -> dict[str, Any]:
        seen.update(kwargs)
        return {
            "type": "kpress-rendered-document",
            "html": '<article class="kpress kpress-doc">ok</article>',
            "profile": "document",
            "printable": True,
            "assets": _empty_asset_manifest(),
            "diagnostics": [],
        }

    monkeypatch.setattr(kpress_adapter, "render_kpress_view", _fake_render)
    response = asyncio.run(
        server.api_kpress_render(_request(query={"path": "doc.md.gz", "view": "rendered"}))
    )

    assert response.status_code == 200
    assert seen["source_text"] == content
    assert seen["frontmatter"] == {"title": "Compressed"}
    assert seen["size"] == len(content.encode())
    assert seen["size"] > source.stat().st_size


def test_kpress_render_route_reads_zlib_source_and_frontmatter(tmp_path: Path, monkeypatch) -> None:
    server._set_root_dir(tmp_path)
    content = "---\ntitle: Zlib document\n---\n# Heading\n"
    source = tmp_path / "doc.md.zlib"
    source.write_bytes(zlib.compress(content.encode()))
    seen: dict[str, Any] = {}

    def _fake_render(**kwargs: Any) -> dict[str, Any]:
        seen.update(kwargs)
        return {
            "type": "kpress-rendered-document",
            "html": '<article class="kpress kpress-doc">ok</article>',
            "profile": "document",
            "printable": True,
            "assets": _empty_asset_manifest(),
            "diagnostics": [],
        }

    monkeypatch.setattr(kpress_adapter, "render_kpress_view", _fake_render)
    response = asyncio.run(
        server.api_kpress_render(_request(query={"path": source.name, "view": "rendered"}))
    )

    assert response.status_code == 200
    assert seen["source_text"] == content
    assert seen["source_path"] == source.name
    assert seen["frontmatter"] == {"title": "Zlib document"}
    assert seen["size"] == len(content.encode())


def test_kpress_render_route_degrades_truncated_gzip(tmp_path: Path) -> None:
    server._set_root_dir(tmp_path)
    (tmp_path / "doc.md.gz").write_bytes(b"\x1f\x8b")

    response = asyncio.run(
        server.api_kpress_render(_request(query={"path": "doc.md.gz", "view": "rendered"}))
    )

    assert response.status_code == 400
    assert _json_body(response)["type"] == "kpress_render_error"


def test_kpress_render_rejects_forged_gzip_size_before_full_read(tmp_path: Path) -> None:
    server._set_root_dir(tmp_path)
    payload = b"# Heading\n" + b"x" * server._TEXT_PREVIEW_MAX_CHUNK_BYTES
    compressed = bytearray(gzip.compress(payload))
    compressed[-4:] = (1).to_bytes(4, "little")
    (tmp_path / "forged.md.gz").write_bytes(compressed)

    response = asyncio.run(
        server.api_kpress_render(_request(query={"path": "forged.md.gz", "view": "rendered"}))
    )
    assert response.status_code == 413
    payload_json = _json_body(response)
    assert payload_json["type"] == "kpress_render_error"
    assert payload_json["max_size"] == server._TEXT_PREVIEW_MAX_CHUNK_BYTES
    payload = _json_body(response)
    assert payload["error"]


def test_kpress_static_asset_serving_and_304(tmp_path: Path) -> None:
    static_root = tmp_path / "static"
    static_root.mkdir()
    (static_root / "document.css").write_text(".kpress{color:black}\n")
    kpress_adapter.set_kpress_static_root_for_tests(static_root)
    try:
        first = asyncio.run(
            server.kpress_static_asset(_request(path_params={"path": "document.css"}))
        )
        assert first.status_code == 200
        assert first.body == b".kpress{color:black}\n"
        etag = first.headers["etag"]
        second = asyncio.run(
            server.kpress_static_asset(
                _request(path_params={"path": "document.css"}, headers={"if-none-match": etag})
            )
        )
        assert second.status_code == 304
    finally:
        kpress_adapter.set_kpress_static_root_for_tests(None)


def test_kpress_static_asset_serves_format_static_package_layout() -> None:
    kpress_adapter.set_kpress_static_root_for_tests(None)

    asset = kpress_adapter.get_kpress_static_asset("css/document.css")
    assert b".kpress" in asset.content
    assert asset.media_type == "text/css"


def test_kpress_versioned_static_asset_revalidates_via_no_cache() -> None:

    kpress_adapter.set_kpress_static_root_for_tests(None)
    response = asyncio.run(
        server.kpress_static_asset(
            _request(path_params={"path": f"v{__version__}/css/document.css"})
        )
    )
    assert response.status_code == 200
    # The version alone is not a content key: an editable KPress serves changed
    # bytes under the same version, and these assets are injected dynamically, so
    # even a hard reload doesn't bust them. Without the content stamp the page
    # names (tests/test_asset_stamps.py), the answer is revalidated against the
    # content-addressed ETag: a cheap 304 when unchanged, fresh bytes otherwise.
    assert response.headers["Cache-Control"] == "no-cache"
    assert response.headers["ETag"].startswith('"kp-')


def test_kpress_versioned_font_asset_is_immutable() -> None:

    kpress_adapter.set_kpress_static_root_for_tests(None)
    response = asyncio.run(
        server.kpress_static_asset(
            _request(
                path_params={"path": f"v{__version__}/fonts/source-sans-3-latin-wght-normal.woff2"}
            )
        )
    )
    assert response.status_code == 200
    # Fonts are the one asset class cached hard: large, stable per KPress
    # version, and not edited during local dev. An immutable cache means repeat
    # Metabrowser visits pay zero font bytes and skip the revalidation round-trip
    # before first paint (the preloaded chrome face in the page <head>).
    assert response.headers["Cache-Control"] == "public, max-age=31536000, immutable"


def test_kpress_versioned_static_asset_revalidates_with_304() -> None:

    kpress_adapter.set_kpress_static_root_for_tests(None)
    path = f"v{__version__}/css/document.css"
    first = asyncio.run(server.kpress_static_asset(_request(path_params={"path": path})))
    etag = first.headers["ETag"]
    # A conditional reload carrying the matching ETag returns a cheap 304 — the
    # mechanism a normal browser reload uses now that the asset isn't immutable.
    second = asyncio.run(
        server.kpress_static_asset(
            _request(path_params={"path": path}, headers={"if-none-match": etag})
        )
    )
    assert second.status_code == 304


def test_kpress_static_asset_rejects_traversal(tmp_path: Path) -> None:
    kpress_adapter.set_kpress_static_root_for_tests(tmp_path)
    try:
        response = asyncio.run(
            server.kpress_static_asset(_request(path_params={"path": "../secret.css"}))
        )
        assert response.status_code == 404
    finally:
        kpress_adapter.set_kpress_static_root_for_tests(None)


def test_kpress_adapter_builds_runtime_request(monkeypatch) -> None:
    seen: list[Any] = []

    class FakeRequest:
        def __init__(self, **kwargs: Any) -> None:
            self.kwargs = kwargs
            seen.append(self)

    def render_view(request: FakeRequest) -> dict[str, Any]:
        return {
            "type": "kpress-rendered-document",
            "html": "<article>rendered</article>",
            "profile": request.kwargs["profile"],
            "printable": True,
            "assets": {
                "schema_version": ASSET_MANIFEST_SCHEMA_VERSION,
                "assets": [
                    {
                        "id": "css/document.css",
                        "path": "css/document.css",
                        "public_url": "/kpress-static/css/document.css",
                        "entry_point": True,
                        "loading": "stylesheet",
                    }
                ],
                "import_map": {},
            },
            "diagnostics": [],
        }

    fake_runtime = SimpleNamespace(
        KPressRenderRequest=FakeRequest,
        render_view=render_view,
    )
    monkeypatch.setattr(kpress_adapter, "_kpress_runtime", fake_runtime)

    result = kpress_adapter.render_kpress_view(
        source_text="# One\n",
        source_path="doc.md",
        kind="markdown",
        view="rendered",
        ext=".md",
        mtime_hash="a",
        size=6,
        profile="document",
        frontmatter={"title": "One"},
    )

    assert result["html"] == "<article>rendered</article>"
    assert len(seen) == 1
    assert seen[0].kwargs["source_text"] == "# One\n"
    assert seen[0].kwargs["frontmatter"] == {"title": "One"}
    assert seen[0].kwargs["asset_url_prefix"] == kpress_adapter.kpress_asset_url_prefix()
    assert re.fullmatch(r"/kpress-static/@[0-9a-f]{16}/", seen[0].kwargs["asset_url_prefix"])
    assert seen[0].kwargs["host"] == "metabrowser"


def test_trusted_kpress_render_drops_a_label_that_could_click_a_shell_control(
    tmp_path: Path,
) -> None:
    """A trusted folder keeps class, id, and data-*, but KPress removes `<label>`.

    A `<label for=…>` click is a synthetic click on the named element, which would carry
    a stamped shell control's owner mark (see tests/dom/shell-delegate-owner-session.js).
    The shell gives stamped controls no id; this pins the second layer, so a KPress
    change that starts keeping labels is noticed here.
    """

    server._set_root_dir(tmp_path)
    (tmp_path / "doc.md").write_text(
        '# T\n\n<label for="print-view-btn">Print</label>\n\n<label>Wrap <b>x</b></label>\n'
    )
    response = TestClient(server.app).get(
        "/api/kpress/render", params={"path": "doc.md", "view": "rendered"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body.get("inert") is not True
    assert "<label" not in body["html"]
    assert "for=" not in body["html"]
    assert "Print" in body["html"]


def test_sanitizer_diagnostics_stay_out_of_the_reader_diagnostics(tmp_path: Path) -> None:
    """A removed `<script>` is the safe outcome, not a fault in the document.

    The render keeps what KPress's sanitizer removed apart, in `sanitizer_diagnostics`,
    so the reader's Diagnostics disclosure shows only faults the author can fix, such as
    a broken anchor.
    """

    server._set_root_dir(tmp_path)
    (tmp_path / "doc.md").write_text(
        "# T\n\nSee [nowhere](#missing).\n\n<script>alert(1)</script>\n"
        '<a href="javascript:alert(1)">x</a>\n'
    )
    response = TestClient(server.app).get(
        "/api/kpress/render", params={"path": "doc.md", "view": "rendered"}
    )
    assert response.status_code == 200
    body = response.json()
    assert "<script" not in body["html"]
    assert "javascript:" not in body["html"]
    assert [item["type"] for item in body["diagnostics"]] == ["broken_anchor"]
    assert {item["type"] for item in body["sanitizer_diagnostics"]} == {
        "html_sanitized_tag",
        "html_sanitized_attribute",
    }


def test_sanitizer_diagnostic_membership() -> None:
    assert kpress_adapter.is_sanitizer_diagnostic({"type": "html_sanitized"})
    assert kpress_adapter.is_sanitizer_diagnostic({"type": "html_sanitized_tag"})
    assert kpress_adapter.is_sanitizer_diagnostic({"type": "html_sanitized_attribute"})
    assert not kpress_adapter.is_sanitizer_diagnostic({"type": "broken_anchor"})
    assert not kpress_adapter.is_sanitizer_diagnostic({"type": "frontmatter_error"})
    assert not kpress_adapter.is_sanitizer_diagnostic("html_sanitized")


def test_rendered_fence_navigation_tracks_the_authored_revision(tmp_path: Path) -> None:
    from strif import file_mtime_hash

    source = (
        "---\r\ntitle: Notes\r\n---\r\n# Notes\r\n\r\n"
        '<pre class="kpress-code"><code class="language-yaml">value: one</code></pre>\r\n\r\n'
        "```yml example\r\nvalue: one\r\n```\r\n"
    )
    file = tmp_path / "doc.md"
    file.write_bytes(source.encode())
    server._set_root_dir(tmp_path)
    with TestClient(server.app) as client:

        def render(text: str) -> dict[str, Any]:
            response = client.post(
                "/api/kpress/render",
                json={
                    "path": "doc.md",
                    "profile": "document",
                    "view": "rendered",
                    "source_text": text,
                },
            )
            assert response.status_code == 200
            return response.json()

        wiki = source.replace("# Notes", '# <span id="obsidian-heading-Notes"></span>Notes')
        result = render(wiki.replace("\r\n", "\n"))
        assert result["fence_revision"] == file_mtime_hash(file)
        (placement,) = result["structured_fences"]
        assert (placement["opening_line"], placement["format"]) == (8, "yaml")
        marker = f'<a href="#{placement["id"]}"></a>'
        assert result["html"].count(marker) == 1
        assert result["html"].index(marker) > result["html"].index("</pre>")
        replay = render(wiki.replace("value: one</code>", f"value: one{marker}</code>"))
        assert replay["structured_fences"][0]["id"] != placement["id"]
        assert "structured_fences" not in render(wiki.replace("value: one\r\n", "value: two\r\n"))
        assert "structured_fences" not in render("\n" + wiki)
        raw = client.get("/api/kpress/render", params={"path": "doc.md", "view": "source"}).json()
        assert "structured_fences" not in raw and "mb-fence-" not in raw["html"]
