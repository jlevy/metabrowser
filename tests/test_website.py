"""Offline invariants for the public site and its content-addressed files."""

import json
import posixpath
import re
from dataclasses import dataclass
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from shutil import copytree
from urllib.parse import unquote, urlsplit

import pytest
import yaml
from markdown_it import MarkdownIt

from metabrowser.kpress_adapter import render_kpress_view
from website import build, fetch_media, film, visuals
from website.manuals import (
    MANUAL_DESCRIPTIONS,
    MANUALS,
    NAV_GROUPS,
    REPO,
    discover_repo_mirrors,
    published_macos_release,
    published_macos_version,
    readme_feature_cards,
    readme_intro_paragraphs,
    readme_sections,
)


class Page(HTMLParser):
    """Collect actual destinations, leaving escaped examples in manuals alone."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.ids: set[str] = set()
        self.urls: list[str] = []
        self.headings: list[str] = []
        self.links: list[dict[str, str]] = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "link":
            self.links.append({k: v or "" for k, v in attrs})
        for key, value in attrs:
            if value and key == "id":
                self.ids.add(value)
                if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
                    self.headings.append(value)
            if value and key in ("href", "src", "data-video"):
                if key != "href" or tag == "link":
                    assert not urlsplit(value).netloc or "canonical" in dict(attrs).values()
                self.urls.append(value)


@dataclass(frozen=True)
class _ParsedBuiltSite:
    root: Path
    pages: dict[Path, Page]
    md_links: dict[Path, tuple[str, ...]]


@pytest.fixture(scope="module")
def built_site(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Build the default offline site once for read-only invariant tests."""
    output = tmp_path_factory.mktemp("website-built").resolve() / "site"
    build.build(output)
    return output


@pytest.fixture(scope="module")
def parsed_built_site(built_site: Path) -> _ParsedBuiltSite:
    """Parse all built HTML and Markdown files once across read-only invariant tests."""
    pages = {
        path: Page(path.read_text(encoding="utf-8")) for path in sorted(built_site.rglob("*.html"))
    }
    parser = MarkdownIt("commonmark")
    md_links: dict[Path, tuple[str, ...]] = {}
    for md_path in sorted([*built_site.rglob("*.md"), built_site / "llms.txt"]):
        hrefs: list[str] = []
        for token in parser.parse(md_path.read_text(encoding="utf-8")):
            for child in token.children or ():
                if child.type == "link_open":
                    href = child.attrGet("href")
                elif child.type == "image":
                    href = child.attrGet("src")
                else:
                    continue
                if isinstance(href, str) and href:
                    hrefs.append(href)
        md_links[md_path] = tuple(hrefs)
    return _ParsedBuiltSite(root=built_site, pages=pages, md_links=md_links)


def check_pages(root: Path, pages: dict[Path, Page] | None = None) -> None:
    root = root.resolve()
    if pages is None:
        pages = {path: Page(path.read_text(encoding="utf-8")) for path in root.rglob("*.html")}
    curated_pages = {
        root / "index.html",
        root / "404.html",
        *(root / rel for rel in MANUALS.values()),
    }
    assert curated_pages <= set(pages)
    for extra in set(pages) - curated_pages:
        assert extra.is_relative_to(root / "repo"), extra
    for path, page in pages.items():
        for value in page.urls:
            url = urlsplit(value)
            if url.scheme or url.netloc:
                continue
            assert posixpath.basename(url.path) != "index.html", (path, value)
            if url.path.startswith("/"):
                rel = unquote(url.path.lstrip("/"))
                target = (
                    root / (f"{rel}index.html" if not rel or rel.endswith("/") else rel)
                ).resolve()
            else:
                rel = unquote(url.path)
                if not rel:
                    target = path
                elif rel.endswith("/"):
                    target = (path.parent / rel / "index.html").resolve()
                else:
                    target = (path.parent / rel).resolve()
            assert target.is_relative_to(root) and target.is_file(), (path, value)
            if url.fragment and target in pages:
                assert unquote(url.fragment) in pages[target].ids, (path, value)
    # Check a real manual against the app's dynamic document, including
    # links in its generated table of contents.
    guide = "docs/guide-installation.md"
    source = (build.ROOT / guide).read_bytes()
    view = render_kpress_view(
        source_text=source.decode(),
        source_path=guide,
        kind="markdown",
        view="document",
        ext=".md",
        mtime_hash=sha256(source).hexdigest(),
        size=len(source),
    )
    native = Page(view["html"])
    published = pages[root / MANUALS[guide]]
    assert native.headings and native.headings == published.headings
    # Every section anchor in the app's TOC matches the published page (the website's
    # "On This Page" TOC heading is intentionally a static <div> rather than a bare "#" link).
    assert {url for url in native.urls if url.startswith("#") and url != "#"} <= set(published.urls)


# Module fixture setup builds and parses the full mirrored site (~358 Markdown pages through
# KPress); repeatability compares two curated builds so xdist CI runners never pay two full
# mirror builds, with headroom for contended 4-worker CI runners across Python 3.12-3.14t.
@pytest.mark.timeout(180)
def test_offline_site_is_repeatable_and_self_contained(
    parsed_built_site: _ParsedBuiltSite, tmp_path: Path
) -> None:
    first = parsed_built_site.root
    check_pages(first, parsed_built_site.pages)
    repeat_a, repeat_b = tmp_path / "repeat-a", tmp_path / "repeat-b"
    build.build(repeat_a, include_mirrors=False)
    build.build(repeat_b, include_mirrors=False)
    files_a = sorted(p.relative_to(repeat_a) for p in repeat_a.rglob("*") if p.is_file())
    files_b = sorted(p.relative_to(repeat_b) for p in repeat_b.rglob("*") if p.is_file())
    assert files_a == files_b
    for rel in files_a:
        assert (repeat_a / rel).read_bytes() == (repeat_b / rel).read_bytes()
    assets = first / "assets"
    for path in assets.iterdir():
        if path.is_file():
            assert sha256(path.read_bytes()).hexdigest().startswith(path.stem.rsplit("-", 1)[1])
    css = next(assets.glob("*.css")).read_text(encoding="utf-8")
    assert "--kpress-doc-accent: var(--link);" in css
    assert "--inline-code-font-size:" in css
    assert '[data-kpress-prose-font="sans"]' in css
    urls = re.findall(r"""url\(["']?([^)"']+)""", css)
    assert urls
    for url in urls:
        if url.startswith("data:"):
            continue
        assert (assets / url).is_file() and (assets / url).parent == assets
    home_html = (first / "index.html").read_text(encoding="utf-8")
    assert "mono-planetaire" not in home_html
    assert "\u2014" not in home_html
    assert "mb-serif-accent" not in home_html
    assert "mb-serif-accent" not in css
    assert 'id="settings-btn"' in home_html
    assert 'id="settings-menu"' in home_html
    for page_html in (home_html, (first / "docs/installation.html").read_text(encoding="utf-8")):
        assert (
            'id="settings-btn" type="button" aria-haspopup="true" aria-expanded="false" aria-controls="settings-menu" aria-label="Settings"'
            in page_html
        )
        menu_match = re.search(
            r'<div class="settings-menu menu" id="settings-menu"[^>]*>(.*?)</div>\s*</body>',
            page_html,
            flags=re.DOTALL,
        )
        assert menu_match is not None
        assert 'aria-label="Settings"' in menu_match.group(0)
        assert "menu-title-link" not in menu_match.group(1)
        assert "Metabrowser" not in menu_match.group(1)
        assert "<a " not in menu_match.group(1)
        assert menu_match.group(1).startswith(
            '<div class="menu-chooser" role="group" aria-label="Theme">'
        )
    assert 'class="mb-card-grid"' in home_html
    assert 'id="examples"' in home_html
    published = published_macos_version()
    expected_dmg = f"{REPO}/releases/download/macos-v{published}/Metabrowser-{published}-arm64.dmg"
    assert f'id="download" class="btn mb-cta" href="{expected_dmg}"' in home_html
    og_files = list(assets.glob("og-image-*.png"))
    assert len(og_files) == 1
    og_data = og_files[0].read_bytes()
    assert og_data[:8] == b"\x89PNG\r\n\x1a\n"
    assert int.from_bytes(og_data[16:20], "big") == 1200
    assert int.from_bytes(og_data[20:24], "big") == 630
    og_public_url = f"https://metabrowser.dev/assets/{og_files[0].name}"
    for html_path in first.rglob("*.html"):
        if html_path.name == "404.html":
            continue
        text = html_path.read_text(encoding="utf-8")
        assert text.count('<meta name="description" content="') == 1, html_path
        assert text.count('<meta property="og:title" content="') == 1, html_path
        assert text.count('<meta property="og:type" content="') == 1, html_path
        assert text.count('<meta property="og:description" content="') == 1, html_path
        assert text.count('<meta property="og:url" content="') == 1, html_path
        assert text.count(f'<meta property="og:image" content="{og_public_url}">') == 1, html_path
        assert text.count('<meta property="og:image:width" content="1200">') == 1, html_path
        assert text.count('<meta property="og:image:height" content="630">') == 1, html_path
        assert text.count('<meta name="twitter:card" content="summary_large_image">') == 1, (
            html_path
        )
        assert text.count('<meta name="twitter:title" content="') == 1, html_path
        assert text.count('<meta name="twitter:description" content="') == 1, html_path
        assert text.count(f'<meta name="twitter:image" content="{og_public_url}">') == 1, html_path
    assert '<meta property="og:type" content="website">' in home_html
    install_html = (first / "docs/installation.html").read_text(encoding="utf-8")
    assert '<meta property="og:type" content="article">' in install_html
    assert '<link rel="alternate" type="text/markdown" href="installation.md">' in install_html
    assert 'data-kpress-widget="doc-actions"' in install_html
    assert '"print": false' in install_html
    assert '"markdown": true' in install_html
    assert "mono-planetaire" not in install_html
    assert 'id="doc-sidebar"' in install_html
    assert 'data-font-choice="serif"' in install_html
    assert (
        'class="mb-doc-nav-item active" href="installation.html" aria-current="page"'
        in install_html
    )
    skill_html = (first / "docs/skill.html").read_text(encoding="utf-8")
    assert "<title>Agent Skill | Metabrowser</title>" in skill_html
    assert "name: metabrowser" not in skill_html
    assert 'href="installation.html#install-metab"' in skill_html
    assert 'href="../repo/CHANGELOG.html"' in skill_html
    for rel in MANUALS.values():
        md_twin = (first / rel).with_suffix(".md")
        md_text = md_twin.read_text(encoding="utf-8")
        if rel == "docs/skill.html":
            assert md_text.startswith("---\nname: metabrowser\n"), md_twin
        else:
            assert md_text.startswith("# "), md_twin


def test_staging_a_recording_requires_the_whole_set(tmp_path: Path) -> None:
    media = copytree(build.SITE / "posters", tmp_path / "media")
    output = tmp_path / "site"
    output.mkdir()
    (output / "index.html").write_bytes(b"previous release")
    previous = (output / "index.html").read_bytes()
    files = set(output.rglob("*"))
    with pytest.raises(FileNotFoundError):
        build.build(output, media)
    assert (output / "index.html").read_bytes() == previous
    (media / "overview.mp4").write_bytes(b"not a video")
    with pytest.raises(ValueError, match="Invalid video"):
        build.build(output, media)
    assert (output / "index.html").read_bytes() == previous
    assert set(output.rglob("*")) == files


def test_a_still_build_retires_previous_videos_and_stale_svg_only(tmp_path: Path) -> None:
    output = tmp_path / "site"
    film_path = output / build.asset(output, "pulls.mp4", b"old take")
    stale_svg = output / build.asset(output, "favicon.svg", b"<svg viewBox='0 0 1 1'></svg>")
    other = film_path.with_name("notes.txt")
    other.write_text("saved by a person", encoding="utf-8")
    build.build(output, include_mirrors=False)
    assert not film_path.exists()
    assert not stale_svg.exists()
    assert other.is_file()


def test_font_integrity_is_checked_before_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fonts = copytree(build.SITE / "fonts", tmp_path / "fonts")
    monkeypatch.setattr(build, "SITE", tmp_path)
    face = next(fonts.glob("*.woff2"))
    data = face.read_bytes()
    face.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    with pytest.raises(ValueError, match="Invalid font"):
        build.fonts(tmp_path / "output")
    face.write_bytes(data)
    manifest = fonts / "public.yml"
    snapshot = yaml.safe_load(manifest.read_bytes())
    snapshot["faces"].pop()
    manifest.write_text(yaml.safe_dump(snapshot), encoding="utf-8")
    with pytest.raises(ValueError, match="font faces"):
        build.fonts(tmp_path / "output")


def _png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR", path
    return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")


def test_favicon_and_touch_icon_bundle(parsed_built_site: _ParsedBuiltSite) -> None:
    output = parsed_built_site.root

    # Root /favicon.ico: valid multi-size ICO containing 16x16 and 32x32 bitmaps.
    ico_path = output / "favicon.ico"
    assert ico_path.is_file()
    ico = ico_path.read_bytes()
    assert ico[:4] == b"\x00\x00\x01\x00"
    count = int.from_bytes(ico[4:6], "little")
    assert count == 2
    ico_dims: list[tuple[int, int]] = []
    for index in range(count):
        entry = ico[6 + 16 * index : 6 + 16 * (index + 1)]
        width = entry[0] or 256
        height = entry[1] or 256
        size_bytes = int.from_bytes(entry[8:12], "little")
        offset = int.from_bytes(entry[12:16], "little")
        assert size_bytes > 0 and offset + size_bytes <= len(ico)
        ico_dims.append((width, height))
    assert ico_dims == [(16, 16), (32, 32)]

    # Root /apple-touch-icon.png and hashed asset match and are exact 180x180 PNGs.
    root_apple = output / "apple-touch-icon.png"
    assert root_apple.is_file()
    assert _png_size(root_apple) == (180, 180)
    hashed_apples = list((output / "assets").glob("apple-touch-icon-*.png"))
    assert len(hashed_apples) == 1
    assert hashed_apples[0].read_bytes() == root_apple.read_bytes()

    # Hashed SVG and 32x32 PNG favicons exist and are valid.
    hashed_svgs = list((output / "assets").glob("favicon-*.svg"))
    assert len(hashed_svgs) == 1
    svg_text = hashed_svgs[0].read_text(encoding="utf-8").strip()
    assert svg_text.startswith("<svg") and "viewBox=" in svg_text and svg_text.endswith("</svg>")
    hashed_png32s = list((output / "assets").glob("favicon-32-*.png"))
    assert len(hashed_png32s) == 1
    assert _png_size(hashed_png32s[0]) == (32, 32)

    # Root /site.webmanifest: valid JSON whose icons exist with exact PNG dimensions.
    manifest_path = output / "site.webmanifest"
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["name"] == "Metabrowser"
    assert manifest["short_name"] == "Metabrowser"
    assert manifest["theme_color"] == "#ffffff"
    assert manifest["background_color"] == "#ffffff"
    declared_sizes: dict[str, tuple[int, int]] = {}
    for entry in manifest["icons"]:
        target = (manifest_path.parent / entry["src"]).resolve()
        assert target.is_relative_to(output) and target.is_file(), entry
        w, h = _png_size(target)
        assert entry["sizes"] == f"{w}x{h}"
        assert entry["type"] == "image/png"
        declared_sizes[entry["sizes"]] = (w, h)
    assert set(declared_sizes) == {"192x192", "512x512"}

    # Every published page (/, 404.html, /docs/*.html, and mirrored /repo/**/*.html) wires the full icon stack.
    html_pages = parsed_built_site.pages
    assert len(html_pages) > 2 + len(MANUALS)
    for html_path, page in html_pages.items():
        if html_path == output / "404.html":
            base = "/"
        else:
            rel_dir = html_path.relative_to(output).parent
            base = "../" * len(rel_dir.parts) if rel_dir != Path(".") else ""
        icon_links = [link for link in page.links if link.get("rel") == "icon"]
        apple_links = [link for link in page.links if link.get("rel") == "apple-touch-icon"]
        manifest_links = [link for link in page.links if link.get("rel") == "manifest"]
        assert len(icon_links) == 3, html_path
        assert {link.get("href") for link in icon_links} == {
            f"{base}favicon.ico",
            f"{base}assets/{hashed_png32s[0].name}",
            f"{base}assets/{hashed_svgs[0].name}",
        }, html_path
        assert len(apple_links) == 1
        assert apple_links[0].get("sizes") == "180x180"
        assert apple_links[0].get("href") == f"{base}assets/{hashed_apples[0].name}"
        assert len(manifest_links) == 1
        assert manifest_links[0].get("href") == f"{base}site.webmanifest"
        for link in [*icon_links, *apple_links, *manifest_links]:
            href = link["href"]
            target = (
                (output / href.lstrip("/")).resolve()
                if href.startswith("/")
                else (html_path.parent / href).resolve()
            )
            assert target.is_relative_to(output) and target.is_file(), (html_path, href)


def test_a_failed_retake_never_exposes_half_a_movie(tmp_path: Path) -> None:
    movie = tmp_path / "overview.mp4"
    movie.write_bytes(b"first take")
    with pytest.raises(OSError, match="encoder stopped"), film.delivery(movie) as pending:
        pending.write_bytes(b"partial")
        assert movie.read_bytes() == b"first take"
        raise OSError("encoder stopped")
    assert movie.read_bytes() == b"first take"
    with film.delivery(movie) as pending:
        pending.write_bytes(b"second take")
    assert movie.read_bytes() == b"second take"


def test_clips_manifest_matches_homepage_demos_and_walkthrough_order() -> None:
    manifest = film.load_manifest()
    source = (build.SITE / "index.md").read_text(encoding="utf-8")
    _, front, _ = source.split("---\n", 2)
    homepage_demos = list(yaml.safe_load(front)["demos"])
    assert list(manifest.films) == homepage_demos
    assert all(name in manifest.films or name in manifest.extras for name in manifest.order)
    assert "review" in manifest.extras


def test_step_anchored_take_resolution_follows_shifted_timelines(tmp_path: Path) -> None:
    take = tmp_path / "demo.take"
    frames = take / "frames"
    frames.mkdir(parents=True)
    for idx in range(1, 5):
        (frames / f"{idx:06d}.jpg").write_bytes(b"jpg")
    # Simulate a slower retake where every step shifted +11.5 seconds in wall-clock time.
    lines = [
        '{"kind":"frame","t":0.0,"file":"000001.jpg"}',
        '{"kind":"chapter","step":1,"title":"Quick Search"}',
        '{"kind":"step","step":1,"phase":"begin","t":11.5,"verb":"key","argument":"T"}',
        '{"kind":"wait","step":1,"t":11.8}',
        '{"kind":"step","step":1,"phase":"end","t":12.2}',
        '{"kind":"frame","t":11.5,"file":"000002.jpg"}',
        '{"kind":"frame","t":12.0,"file":"000003.jpg"}',
        '{"kind":"frame","t":13.0,"file":"000004.jpg"}',
    ]
    (take / "track.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    track = film.parse_take(take)
    assert (
        film.resolve_take_anchor(
            track,
            film.TakeAnchor(chapter="Quick Search", at="settled", offset=0.2),
            default_at="begin",
            label="test",
        )
        == 12.0
    )
    with pytest.raises(ValueError, match="not found"):
        film.resolve_take_anchor(
            track,
            film.TakeAnchor(chapter="Missing Chapter"),
            default_at="begin",
            label="test",
        )


def test_parse_take_rejects_traversal_and_non_monotonic_timestamps(tmp_path: Path) -> None:
    traversal = tmp_path / "traversal.take"
    traversal.mkdir()
    (traversal / "track.jsonl").write_text(
        '{"kind":"frame","t":0.0,"file":"../escape.jpg"}\n', encoding="utf-8"
    )
    with pytest.raises(ValueError, match="Invalid frame record"):
        film.parse_take(traversal)

    backward = tmp_path / "backward.take"
    backward.mkdir()
    (backward / "track.jsonl").write_text(
        '{"kind":"frame","t":1.0,"file":"000001.jpg"}\n'
        '{"kind":"frame","t":0.5,"file":"000002.jpg"}\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Invalid frame record"):
        film.parse_take(backward)


def test_concat_manifest_escapes_spaces_and_apostrophes_and_rejects_newlines(
    tmp_path: Path,
) -> None:
    spaced = tmp_path / "it's a clip.mp4"
    manifest_text = film.concat_manifest([spaced])
    assert "%20" not in manifest_text and "%27" not in manifest_text
    assert r"it'\''s a clip.mp4" in manifest_text
    with pytest.raises(ValueError, match="Newline"):
        film.concat_manifest([tmp_path / "bad\nname.mp4"])


def test_preflight_rejects_empty_frames_and_checks_tools_for_posters_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cap = tmp_path / "captures" / "overview"
    cap.mkdir(parents=True)
    (cap / "0000.png").write_bytes(b"")
    (cap / "0001.png").write_bytes(b"png")
    (cap / "marks.json").write_text(
        '{"scene":"overview","fps":30,"frames":2,"marks":{"start":0,"poster":1,"end":2}}\n',
        encoding="utf-8",
    )
    manifest = film.load_manifest()
    monkeypatch.setattr(film.shutil, "which", lambda tool: tool if tool == "cwebp" else None)
    _, errors = film.preflight(
        manifest,
        ["overview"],
        masters=tmp_path / "masters",
        captures=tmp_path / "captures",
        posters_only=True,
    )
    # Posters-only mode needs only the selected poster frame (0001.png) and cwebp, not ffmpeg.
    assert errors == []
    _, full_errors = film.preflight(
        manifest,
        ["overview"],
        masters=tmp_path / "masters",
        captures=tmp_path / "captures",
        posters_only=False,
    )
    assert any("missing or empty frame" in err for err in full_errors)
    assert any("ffmpeg" in err for err in full_errors)


def test_performance_seo_and_metadata_invariants(built_site: Path) -> None:
    output = built_site

    home_html = (output / "index.html").read_text(encoding="utf-8")
    # Inline host font overrides and font preloads must precede KPress's stylesheet link.
    for rel in ("index.html", "docs/quick-start.html"):
        page_html = (output / rel).read_text(encoding="utf-8")
        override_pos = page_html.find("--kpress-host-font-body")
        prose_pos = page_html.find("--kpress-host-font-prose")
        preload_pos = page_html.find('rel="preload" as="font"')
        tokens_pos = page_html.find('<link rel="stylesheet" href="')
        assert 0 < override_pos < prose_pos < preload_pos < tokens_pos, rel
        assert 'print.css" media="print"' in page_html, rel
        assert 'print-fonts.css" media="print"' in page_html, rel
    assert "syntax.css" not in home_html
    assert "js/theme.js" not in home_html
    assert 'content="#15171e"' in home_html
    assert 'name="twitter:creator" content="@ojoshe"' in home_html
    assert '<script type="speculationrules">' in home_html
    for rel in ("index.html", "docs/index.html"):
        page_html = (output / rel).read_text(encoding="utf-8")
        head_html = page_html.split("</head>", 1)[0]
        assert "location.pathname.endsWith('/index.html')" in head_html, rel
        assert "history.replaceState" in head_html, rel
        assert "location.protocol!=='file:'" in head_html, rel

    # All preloaded fonts exist and materialized KPress files are world-readable (0644+).
    for href in re.findall(r'<link rel="preload" as="font"[^>]+href="([^"]+)"', home_html):
        assert (output / href).is_file(), href
    for kpress_file in (output / "assets").glob("kpress-*/**/*"):
        if kpress_file.is_file():
            assert (kpress_file.stat().st_mode & 0o444) == 0o444, kpress_file

    # sitemap.xml, robots.txt, releases.json, and 404.html are present and consistent.
    sitemap = (output / "sitemap.xml").read_text(encoding="utf-8")
    assert "https://metabrowser.dev/" in sitemap
    for route in MANUALS.values():
        assert f"https://metabrowser.dev/{route.removesuffix('index.html')}" in sitemap
    robots = (output / "robots.txt").read_text(encoding="utf-8")
    assert "Sitemap: https://metabrowser.dev/sitemap.xml" in robots
    releases_path = output / "releases.json"
    assert releases_path.is_file()
    releases = json.loads(releases_path.read_text(encoding="utf-8"))
    published_release = published_macos_release()
    assert releases == {
        "schema_version": 1,
        "macos": {
            "latest": published_release.version,
            "minimum_cli": published_release.minimum_cli,
            "download_url": (
                f"{REPO}/releases/download/macos-v{published_release.version}/"
                f"Metabrowser-{published_release.version}-arm64.dmg"
            ),
            "release_url": f"{REPO}/releases/tag/macos-v{published_release.version}",
        },
        "website_url": "https://metabrowser.dev",
        "docs_url": "https://metabrowser.dev/docs/",
    }
    not_found = (output / "404.html").read_text(encoding="utf-8")
    assert 'name="robots" content="noindex"' in not_found
    assert 'content="#15171e"' in not_found
    assert "html,body{margin:0;padding:0;}" in not_found
    assert "localStorage.getItem('kpress.theme')" in not_found

    # Every page has a unique, clean meta description without trailing colons.
    descriptions: list[str] = []
    for rel in ("index.html", *MANUALS.values()):
        page_html = (output / rel).read_text(encoding="utf-8")
        match = re.search(r'<meta name="description" content="([^"]+)">', page_html)
        assert match is not None, rel
        desc = match.group(1)
        assert 40 <= len(desc) <= 180 and not desc.endswith(":"), (rel, desc)
        descriptions.append(desc)
    assert len(descriptions) == len(set(descriptions))

    # Docs screenshots declare explicit width/height and decoding="async".
    history_html = (output / "docs/history.html").read_text(encoding="utf-8")
    assert re.search(
        r'<img[^>]+screenshot-commits[^>]+width="\d+" height="\d+" decoding="async"',
        history_html,
    )


def test_retain_previous_keeps_prior_hashed_assets(tmp_path: Path) -> None:
    output = tmp_path / "site"
    old_asset = output / build.asset(output, "overview.mp4", b"previous clip")
    build.build(output, retain_previous=True, include_mirrors=False)
    assert old_asset.is_file()
    build.build(output, retain_previous=False, include_mirrors=False)
    assert not old_asset.exists()


def test_media_manifest_and_fetch_media_verification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest = fetch_media.load_manifest()
    source = (build.SITE / "index.md").read_text(encoding="utf-8")
    _, front, _ = source.split("---\n", 2)
    expected_keys = {*yaml.safe_load(front)["demos"], "walkthrough"}
    assert set(manifest.clips) == expected_keys

    # Build a tiny local fixture manifest and verify cache reuse + mismatch rejection.
    clip_bytes = b"\x00\x00\x00\x18ftypmp42moovmdat-demo"
    digest = sha256(clip_bytes).hexdigest()
    asset_name = f"website-overview-{digest[:12]}.mp4"
    manifest_file = tmp_path / "manifest.json"
    manifest_file.write_text(
        json.dumps(
            {
                "release_tag": "demos",
                "base_url": "https://github.com/jlevy/metabrowser/releases/download/demos/",
                "clips": {
                    "overview": {
                        "asset_name": asset_name,
                        "size_bytes": len(clip_bytes),
                        "sha256": digest,
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / asset_name).write_bytes(clip_bytes)
    posters = tmp_path / "posters"
    posters.mkdir()
    (posters / "overview.webp").write_bytes(b"RIFF\x00\x00\x00\x00WEBP")

    def _forbid_network(*_args: object, **_kwargs: object) -> None:
        pytest.fail("Cached verified clip must not trigger a network download")

    monkeypatch.setattr(fetch_media.urllib.request, "urlopen", _forbid_network)
    out = fetch_media.stage_media(
        manifest_file, cache_dir=cache, output_dir=tmp_path / "media", posters_dir=posters
    )
    assert (out / "overview.mp4").read_bytes() == clip_bytes
    assert (out / "overview.webp").is_file()

    # Corrupt download fails verification and leaves no partial file in cache.
    bad_cache = tmp_path / "bad-cache"

    class _FakeResponse:
        def __init__(self, payload: bytes) -> None:
            self._payload = payload
            self._offset = 0

        def read(self, size: int = -1) -> bytes:
            if self._offset >= len(self._payload):
                return b""
            end = len(self._payload) if size < 0 else self._offset + size
            chunk = self._payload[self._offset : end]
            self._offset = end
            return chunk

        def __enter__(self) -> "_FakeResponse":
            return self

        def __exit__(self, *_exc: object) -> None:
            return None

    monkeypatch.setattr(
        fetch_media.urllib.request,
        "urlopen",
        lambda *_a, **_kw: _FakeResponse(b"X" * len(clip_bytes)),
    )
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        fetch_media.stage_media(
            manifest_file,
            cache_dir=bad_cache,
            output_dir=tmp_path / "bad-media",
            posters_dir=posters,
        )
    assert not list(bad_cache.iterdir())


def test_root_render_blueprint_declares_static_headers_domains_and_zero_secrets() -> None:
    blueprint = yaml.safe_load((build.ROOT / "render.yaml").read_text(encoding="utf-8"))
    assert blueprint["previews"]["generation"] == "manual"
    services = blueprint["services"]
    assert len(services) == 1
    service = services[0]
    assert service["runtime"] == "static"
    assert service["staticPublishPath"] == "./website/dist"
    assert service["domains"] == ["metabrowser.dev", "www.metabrowser.dev"]
    filter_paths: list[str] = service["buildFilter"]["paths"]

    def _matches_build_filter(rel: str) -> bool:
        path = PurePosixPath(rel)
        for pattern in filter_paths:
            if pattern.endswith("/**"):
                prefix = pattern[:-3]
                if rel == prefix or rel.startswith(f"{prefix}/"):
                    return True
            elif path.match(pattern) or rel == pattern:
                return True
        return False

    assert _matches_build_filter("apps/macos/PUBLISHED_RELEASE.json")
    assert "skills/**" in filter_paths
    assert "LICENSE" in filter_paths

    # Pin buildFilter.paths against every actual mirrored source so Render rebuilds stay in sync.
    index_source = (build.SITE / "index.md").read_text(encoding="utf-8")
    _, front, body = index_source.split("---\n", 2)
    settings = yaml.safe_load(front)
    manuals_map = {path: (build.ROOT / path).read_text(encoding="utf-8") for path in MANUALS}
    raw_readme = manuals_map["README.md"]
    readme_seed = (
        "\n\n".join(readme_intro_paragraphs(raw_readme))
        + "\n\n"
        + "\n\n".join(readme_sections(raw_readme).values())
        + "\n"
    )
    home_parts: list[str] = [body, *settings["story"]["paragraphs"]]
    for item in settings["colophon"]:
        if isinstance(item, list):
            home_parts.extend(str(entry) for entry in item)
        else:
            home_parts.append(str(item))
    for title, href, _summary in settings["manuals_highlights"]:
        home_parts.append(f"[{title}]({href})")
    plan = discover_repo_mirrors(
        {build.HOME: "\n\n".join(home_parts), **manuals_map, "README.md": readme_seed},
        root=build.ROOT,
    )
    uncovered = [
        rel
        for rel in (
            *MANUALS,
            *plan.markdown_files,
            *plan.raw_files,
            *plan.stub_files,
        )
        if not _matches_build_filter(rel)
    ]
    assert uncovered == [], f"render.yaml buildFilter.paths missing mirrored sources: {uncovered}"
    env_keys = {entry["key"] for entry in service["envVars"]}
    assert env_keys == {"SKIP_INSTALL_DEPS", "UV_PYTHON_DOWNLOADS"}
    headers = {(h["path"], h["name"]): h["value"] for h in service["headers"]}
    assert headers[("/*", "Cache-Control")] == "no-cache"
    assert headers[("/assets/*", "Cache-Control")] == "public, max-age=31536000, immutable"
    assert headers[("/*", "X-Content-Type-Options")] == "nosniff"
    assert headers[("/*", "X-Frame-Options")] == "SAMEORIGIN"
    assert headers[("/*", "Link")] == '</llms.txt>; rel="describedby"; type="text/markdown"'
    assert "max-age=31536000" in headers[("/*", "Strict-Transport-Security")]
    assert headers[("/*.md", "Content-Type")] == "text/markdown; charset=utf-8"
    assert headers[("/*.md", "X-Robots-Tag")] == "noindex"
    assert headers[("/**/*.md", "Content-Type")] == "text/markdown; charset=utf-8"
    assert headers[("/**/*.md", "X-Robots-Tag")] == "noindex"
    assert headers[("/repo/*", "X-Robots-Tag")] == "noindex"
    assert headers[("/raw/*", "Content-Type")] == "text/plain; charset=utf-8"
    assert headers[("/raw/*", "X-Robots-Tag")] == "noindex"
    assert headers[("/llms.txt", "Content-Type")] == "text/markdown; charset=utf-8"
    assert headers[("/llms.txt", "X-Robots-Tag")] == "noindex"


# Spawns render-asset-cache.sh for a full build across ~380 curated and mirrored pages.
@pytest.mark.timeout(120)
def test_render_asset_cache_prunes_stale_assets_and_preserves_recent_ones(
    tmp_path: Path,
) -> None:
    import os
    import subprocess
    import time

    cache_home = tmp_path / "xdg-cache"
    cache_assets = cache_home / "metabrowser-website-assets"
    cache_assets.mkdir(parents=True)
    stale = cache_assets / "site-00000000000000000001.css"
    recent = cache_assets / "site-00000000000000000002.css"
    stale.write_bytes(b"stale")
    recent.write_bytes(b"recent")
    old_mtime = time.time() - 32 * 86400
    recent_mtime = time.time() - 5 * 86400
    os.utime(stale, (old_mtime, old_mtime))
    os.utime(recent, (recent_mtime, recent_mtime))

    out = tmp_path / "dist"
    env = {
        **os.environ,
        "XDG_CACHE_HOME": str(cache_home),
        "WEBSITE_OUTPUT": str(out),
        "WEBSITE_MEDIA": "",
    }
    subprocess.run(
        ["bash", str(build.SITE / "render-asset-cache.sh"), "--no-mirrors"],
        cwd=build.ROOT,
        env=env,
        check=True,
    )
    assert not stale.exists()
    assert not (out / "assets" / stale.name).exists()
    assert recent.is_file()
    assert (out / "assets" / recent.name).is_file()
    # Preserving mtime keeps untouched recent assets aging toward the 30-day window.
    assert abs(recent.stat().st_mtime - recent_mtime) < 2.0


def test_releases_manifest_follows_promoted_record_not_dev_swift_minimum(tmp_path: Path) -> None:
    """A development bump in MetabVersion.swift must not change published releases.json;
    promoting apps/macos/PUBLISHED_RELEASE.json advances version and minimum_cli together.
    """
    macos_dir = tmp_path / "apps/macos"
    swift_dir = macos_dir / "Sources/ShellCore/Setup"
    swift_dir.mkdir(parents=True)
    record_path = macos_dir / "PUBLISHED_RELEASE.json"
    record_path.write_text('{"version": "0.3.2", "minimum_cli": "0.21.0"}\n', encoding="utf-8")
    (swift_dir / "MetabVersion.swift").write_text(
        "public static let minimumRelease = [0, 99, 0]\n", encoding="utf-8"
    )

    before = build.releases_manifest(tmp_path)
    assert before["macos"] == {
        "latest": "0.3.2",
        "minimum_cli": "0.21.0",
        "download_url": f"{REPO}/releases/download/macos-v0.3.2/Metabrowser-0.3.2-arm64.dmg",
        "release_url": f"{REPO}/releases/tag/macos-v0.3.2",
    }

    record_path.write_text('{"version": "0.3.3", "minimum_cli": "0.22.0"}\n', encoding="utf-8")
    after = build.releases_manifest(tmp_path)
    assert after["macos"] == {
        "latest": "0.3.3",
        "minimum_cli": "0.22.0",
        "download_url": f"{REPO}/releases/download/macos-v0.3.3/Metabrowser-0.3.3-arm64.dmg",
        "release_url": f"{REPO}/releases/tag/macos-v0.3.3",
    }


class _AnchorNestingCheck(HTMLParser):
    """Verify no anchor tag is ever nested inside another anchor tag."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self._depth = 0
        self.nested = False
        self.feed(html)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            if self._depth > 0:
                self.nested = True
            self._depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._depth > 0:
            self._depth -= 1


def test_homepage_single_source_dialogs_showcase_and_lucide_icons(built_site: Path) -> None:
    # website/index.md must not duplicate features YAML; README.md is the single source.
    index_source = (build.SITE / "index.md").read_text(encoding="utf-8")
    _, front, _ = index_source.split("---\n", 2)
    settings = yaml.safe_load(front)
    assert "features" not in settings

    # Zero em dashes across README.md and website source files.
    for path in (
        build.ROOT / "README.md",
        build.SITE / "index.md",
        build.SITE / "template.html",
        build.SITE / "site.css",
        build.SITE / "site.js",
        build.SITE / "clips.yml",
    ):
        assert "\u2014" not in path.read_text(encoding="utf-8"), path

    output = built_site
    home_html = (output / "index.html").read_text(encoding="utf-8")
    assert "\u2014" not in home_html

    # Zero nested <a> tags anywhere on the homepage.
    assert not _AnchorNestingCheck(home_html).nested

    # Single-source orientation intro from README.md renders inside #overview.
    intro_match = re.search(
        r'<section class="mb-section mb-intro" id="overview"[^>]*>(.*?)</section>',
        home_html,
        flags=re.DOTALL,
    )
    assert intro_match is not None
    intro_html = intro_match.group(1)
    assert '<h2 id="overview-heading">How Does It Work?</h2>' in intro_html
    assert intro_html.count("<p>") == 2
    for term in ("native macOS app", "coding agent", "<code>github.com</code>"):
        assert term in intro_html

    # Homepage section order: Try -> Overview -> Why a New Browser? -> Selected Features -> What It's Built For.
    pos_start = home_html.index('id="get-started"')
    pos_overview = home_html.index('id="overview"')
    pos_why = home_html.index('id="why"')
    pos_showcase = home_html.index('id="showcase-heading"')
    pos_features = home_html.index('id="features"')
    assert pos_start < pos_overview < pos_why < pos_showcase < pos_features

    # What It's Built For renders 6 <div class="mb-card mb-feature-card"> tiles from README.md
    # with rewritten docs/*.html links.
    raw_readme = (build.ROOT / "README.md").read_text(encoding="utf-8")
    expected_cards = readme_feature_cards(raw_readme)
    assert len(expected_cards) == 6
    features_match = re.search(
        r'<section class="mb-section" id="features"[^>]*>(.*?)</section>',
        home_html,
        flags=re.DOTALL,
    )
    assert features_match is not None
    features_html = features_match.group(1)
    assert "What It’s Built For" in features_html
    assert features_html.count('<div class="mb-card mb-feature-card">') == 6
    assert '<a class="mb-card' not in features_html
    for card in expected_cards:
        assert card.title in features_html
    for expected_href in (
        'href="docs/pull-requests.html#stacks"',
        'href="docs/guided-review.html"',
        'href="docs/files.html#reading-files"',
        'href="docs/keyboard.html"',
        'href="docs/installation.html#the-agent-skill"',
        'href="docs/working-with-agents.html"',
        'href="docs/design.html#stay-fast-online-and-graceful-offline"',
        'href="docs/plugin-quickstart.html"',
    ):
        assert expected_href in features_html
    assert "native GitHub PR stacks" in re.sub(r"<[^>]+>", "", features_html)
    assert "native GitHub PR stacks" in home_html

    # Fixed-height Mac download card: no .mac-guide, no modal popover, clean links without checksums or ampersands.
    published = published_macos_version()
    assert "mac-guide" not in home_html
    assert "mac-install-dialog" not in home_html
    assert "mac-install-trigger" not in home_html
    assert "checksums" not in home_html.lower()
    assert f"Apple silicon · v{published}" in home_html
    assert re.search(
        r'<a href="docs/installation\.html#the-macos-app">Installation <span class="mb-link-tail">guide<span class="mb-dir-arrow" data-dir="right"><svg aria-hidden="true" ',
        home_html,
    )
    assert re.search(
        rf'<a href="{re.escape(build.REPO)}/releases/tag/macos-v{re.escape(published)}" target="_blank" rel="noopener">Release <span class="mb-link-tail">notes<span class="mb-dir-arrow" data-dir="external"><svg aria-hidden="true" ',
        home_html,
    )

    # Directional link arrow vocabulary across header, start strip, cards, colophon, footer, and docs.
    # 1. Same-page downward jump (#examples) uses arrow-down.
    assert re.search(
        r'<a href="#examples">try a public <span class="mb-link-tail">repository<span class="mb-dir-arrow" data-dir="down"><svg aria-hidden="true" ',
        home_html,
    )
    # 2. Internal cross-page links (Install uv, install permanently, feature cards, manual cards) use arrow-right.
    assert re.search(
        r'<a href="docs/installation\.html#install-uv">Install <span class="mb-link-tail">uv<span class="mb-dir-arrow" data-dir="right"><svg aria-hidden="true" ',
        home_html,
    )
    assert re.search(
        r'<a class="mb-card mb-link-card" href="docs/quick-start\.html"><span class="mb-card-title">Quick <span class="mb-link-tail">Start<span class="mb-dir-arrow" data-dir="right"><svg aria-hidden="true" [^>]+>.*?</svg></span></span></span><span class="mb-card-body">',
        home_html,
    )
    # 3. External links (top-nav GitHub, colophon) use arrow-up-right.
    assert re.search(
        rf'<a class="tab-btn" href="{re.escape(build.REPO)}"><svg aria-hidden="true" [^>]+>.*?</svg> <span class="mb-link-tail">GitHub<span class="mb-dir-arrow" data-dir="external"><svg aria-hidden="true" ',
        home_html,
    )
    assert re.search(
        r'<a href="https://x\.com/ojoshe"[^>]*><span class="mb-link-tail">ojoshe<span class="mb-dir-arrow" data-dir="external"><svg aria-hidden="true" ',
        home_html,
    )
    # 4. Excluded chrome (wordmark, Overview/Docs tabs, feature demo tabs, #still, #download, #screenshot, #tour, settings menu) never receive directional arrows.
    assert re.search(
        r'<a class="header-path wordmark" href="\./"><span><img[^>]+>Metabrowser</span></a>',
        home_html,
    )
    assert '<a class="tab-btn active" href="./" aria-current="page">Overview</a>' in home_html
    assert '<a class="tab-btn" href="docs/">Docs</a>' in home_html
    assert not re.search(
        r'<a id="(?:download|still|screenshot|tour)"[^>]*>.*?mb-dir-arrow', home_html
    )
    # 5. Docs pages decorate external prose links with arrow-up-right and leave sidebar/TOC/MD badge clean.
    install_html = (output / "docs/installation.html").read_text(encoding="utf-8")
    assert re.search(
        r'<a class="header-path wordmark" href="\.\./"><span><img[^>]+>Metabrowser</span></a>',
        install_html,
    )
    assert '<a class="tab-btn" href="../">Overview</a>' in install_html
    assert '<a class="tab-btn active" href="./" aria-current="page">Docs</a>' in install_html
    sidebar_match = re.search(
        r'<aside class="mb-doc-sidebar" id="doc-sidebar"[^>]*>(.*?)</aside>',
        install_html,
        flags=re.DOTALL,
    )
    assert sidebar_match is not None and "mb-dir-arrow" not in sidebar_match.group(1)
    assert '<a class="mb-doc-nav-item" href="./">Documentation Index</a>' in sidebar_match.group(1)
    assert re.search(
        r'<a href="https://docs\.astral\.sh/uv/[^"]*"[^>]*>.*?<span class="mb-dir-arrow" data-dir="external"><svg aria-hidden="true" ',
        install_html,
    )

    # Walkthrough modal has a Lucide x Close button with aria-hidden="true".
    walkthrough_match = re.search(
        r'<dialog id="walkthrough-dialog"[^>]*>(.*?)</dialog>',
        home_html,
        flags=re.DOTALL,
    )
    assert walkthrough_match is not None
    assert re.search(
        r'<button[^>]*class="btn mb-dialog-close"[^>]*><svg aria-hidden="true" ',
        walkthrough_match.group(1),
    )

    # Showcase caption sits between the tab bar and frame; Play/Screenshot sit in .mb-showcase-foot
    # and #tour renders outside .mb-showcase-foot in its own .mb-showcase-tour row.
    showcase_match = re.search(
        r'<div class="tab-bar tabs"[^>]*>.*?</div>\s*'
        r'<div class="caption mb-showcase-caption"[^>]*>(.*?)</div>\s*'
        r'<div class="mb-showcase-frame">',
        home_html,
        flags=re.DOTALL,
    )
    assert showcase_match is not None
    assert showcase_match.group(1).strip()

    foot_match = re.search(
        r'<div class="mb-showcase-foot">(.*?)</div>\s*<div class="mb-showcase-tour">(.*?)</div>',
        home_html,
        flags=re.DOTALL,
    )
    assert foot_match is not None
    foot_html, tour_row_html = foot_match.groups()
    assert 'class="caption' not in foot_html
    assert 'id="play"' in foot_html
    assert "aria-pressed" not in foot_html
    assert 'id="screenshot"' in foot_html
    assert 'id="tour"' not in foot_html
    assert 'id="tour"' in tour_row_html

    # Every decorative SVG emitted by visuals.icons() carries aria-hidden="true".
    glyphs = visuals.icons(build.APP)
    assert glyphs and all(svg.startswith('<svg aria-hidden="true" ') for svg in glyphs.values())
    home_page_match = re.search(
        r'<div class="mb-home-page">(.*?)<footer class="kpress-site-footer"',
        home_html,
        flags=re.DOTALL,
    )
    assert home_page_match is not None
    home_svgs = re.findall(r"<svg\b[^>]*>", home_page_match.group(1))
    assert home_svgs and all('aria-hidden="true"' in tag for tag in home_svgs)

    # Lucide SVGs render inside Download, Play/Pause, Screenshot, and Full walkthrough controls.
    assert re.search(
        r'<a id="download"[^>]*><svg aria-hidden="true" [^>]+>.*?<path d="M12 15V3"',
        home_html,
    )
    assert re.search(r'<span class="mb-play-icon"[^>]*><svg aria-hidden="true" ', foot_html)
    assert re.search(r'<span class="mb-pause-icon"[^>]*><svg aria-hidden="true" ', foot_html)
    assert re.search(r'<a id="screenshot"[^>]*><svg aria-hidden="true" ', foot_html)
    assert re.search(r'<a id="tour"[^>]*><svg aria-hidden="true" ', tour_row_html)

    # System Design Principles is linked from Why a New Browser?, manuals highlights, and docs sidebar.
    why_match = re.search(
        r'<section class="mb-section mb-story" id="why"[^>]*>(.*?)</section>',
        home_html,
        flags=re.DOTALL,
    )
    assert why_match is not None
    assert 'href="docs/design.html"' in why_match.group(1)
    assert "Metabrowser System Design Principles" in re.sub(r"<[^>]+>", "", why_match.group(1))
    assert 'data-dir="right"' in why_match.group(1)

    manuals_match = re.search(
        r'<section class="mb-section" id="manuals"[^>]*>(.*?)</section>',
        home_html,
        flags=re.DOTALL,
    )
    assert manuals_match is not None
    assert 'href="docs/design.html"' in manuals_match.group(1)
    assert "System Design Principles" in re.sub(r"<[^>]+>", "", manuals_match.group(1))

    doc_html = (output / "docs/design.html").read_text(encoding="utf-8")
    assert "Metabrowser System Design Principles" in doc_html


def test_analytics_head_html_supports_cookieless_providers_and_defaults_empty(
    built_site: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert build.analytics_head_html({}) == ""

    cf = build.analytics_head_html({"METABROWSER_CF_ANALYTICS_TOKEN": "a1b2c3d4e5f60718"})
    assert "static.cloudflareinsights.com/beacon.min.js" in cf
    assert "defer" in cf
    assert '"token": "a1b2c3d4e5f60718"' in cf

    umami = build.analytics_head_html(
        {"METABROWSER_UMAMI_WEBSITE_ID": "12345678-1234-1234-1234-123456789abc"}
    )
    assert 'src="https://cloud.umami.is/script.js"' in umami
    assert 'data-website-id="12345678-1234-1234-1234-123456789abc"' in umami

    umami_custom = build.analytics_head_html(
        {
            "METABROWSER_UMAMI_WEBSITE_ID": "12345678-1234-1234-1234-123456789abc",
            "METABROWSER_UMAMI_SRC": "https://analytics.example.com/script.js",
        }
    )
    assert 'src="https://analytics.example.com/script.js"' in umami_custom

    goat = build.analytics_head_html({"METABROWSER_GOATCOUNTER_CODE": "metabrowser"})
    assert 'data-goatcounter="https://metabrowser.goatcounter.com/count"' in goat
    assert 'src="https://gc.zgo.at/count.js"' in goat

    with pytest.raises(ValueError, match="at most one"):
        build.analytics_head_html(
            {
                "METABROWSER_CF_ANALYTICS_TOKEN": "a1b2c3d4e5f60718",
                "METABROWSER_GOATCOUNTER_CODE": "metabrowser",
            }
        )
    with pytest.raises(ValueError, match="METABROWSER_CF_ANALYTICS_TOKEN"):
        build.analytics_head_html({"METABROWSER_CF_ANALYTICS_TOKEN": "bad token!"})
    with pytest.raises(ValueError, match="METABROWSER_UMAMI_WEBSITE_ID"):
        build.analytics_head_html({"METABROWSER_UMAMI_WEBSITE_ID": "not-a-uuid"})
    for bad_src in (
        "http://insecure.example/script.js",
        "https://user:pass@analytics.example/script.js",
        "https://:443/script.js",
        "https://analytics.example/script.js\nfoo",
    ):
        with pytest.raises(ValueError, match="https://"):
            build.analytics_head_html(
                {
                    "METABROWSER_UMAMI_WEBSITE_ID": "12345678-1234-1234-1234-123456789abc",
                    "METABROWSER_UMAMI_SRC": bad_src,
                }
            )
    for bad_code in ("../evil", "metabrowser-"):
        with pytest.raises(ValueError, match="METABROWSER_GOATCOUNTER_CODE"):
            build.analytics_head_html({"METABROWSER_GOATCOUNTER_CODE": bad_code})

    # Default build omits third-party analytics when env vars are unset.
    built_home = (built_site / "index.html").read_text(encoding="utf-8")
    assert "cloudflareinsights.com" not in built_home
    assert "umami" not in built_home
    assert "goatcounter.com" not in built_home

    # Configured build injects the deferred beacon into both homepage and manual pages.
    for key in (
        "METABROWSER_CF_ANALYTICS_TOKEN",
        "METABROWSER_UMAMI_WEBSITE_ID",
        "METABROWSER_UMAMI_SRC",
        "METABROWSER_GOATCOUNTER_CODE",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("METABROWSER_CF_ANALYTICS_TOKEN", "a1b2c3d4e5f60718")
    output_with_cf = tmp_path / "site-cf"
    build.build(output_with_cf, include_mirrors=False)
    for rel in ("index.html", "docs/design.html"):
        html = (output_with_cf / rel).read_text(encoding="utf-8")
        assert "static.cloudflareinsights.com/beacon.min.js" in html, rel
        assert '"token": "a1b2c3d4e5f60718"' in html, rel


def test_agent_friendly_markdown_mirrors_llms_txt_and_footer(
    parsed_built_site: _ParsedBuiltSite,
) -> None:
    output = parsed_built_site.root
    pages = parsed_built_site.pages
    llms_path = output / "llms.txt"
    assert llms_path.is_file()
    assert not (output / "llms-full.txt").exists()

    # Every published curated HTML page (except 404.html) declares alternate .md and describedby
    # llms.txt, and pairs with a pure Markdown twin.
    for rel in ("index.html", *MANUALS.values()):
        html_path = output / rel
        md_path = html_path.with_suffix(".md")
        assert md_path.is_file(), md_path
        md_text = md_path.read_text(encoding="utf-8")
        if rel == "docs/skill.html":
            assert md_text.startswith("---\nname: metabrowser\n"), md_path
        else:
            assert md_text.startswith("# "), md_path
            assert not md_text.startswith("---\n"), md_path
        assert "\u2014" not in md_text, md_path

        page = pages[html_path]
        expected_md_href = md_path.name
        expected_llms_href = "llms.txt" if rel == "index.html" else "../llms.txt"
        expected_md_footer = (
            "\n\n---\n\n"
            "© 2027 Joshua Levy\n\n"
            f"Agents: run `uvx metabrowser@latest docs` or read [llms.txt]({expected_llms_href}) "
            "(every page also serves `.md`).\n"
        )
        assert md_text.endswith(expected_md_footer), rel
        alt_links = [
            link
            for link in page.links
            if link.get("rel") == "alternate" and link.get("type") == "text/markdown"
        ]
        desc_links = [
            link
            for link in page.links
            if link.get("rel") == "describedby" and link.get("type") == "text/markdown"
        ]
        assert [link.get("href") for link in alt_links] == [expected_md_href], rel
        assert [link.get("href") for link in desc_links] == [expected_llms_href], rel

        # Plain-text footer has copyright, llms.txt, and the CLI agent hint (no old nav-link row).
        html_text = html_path.read_text(encoding="utf-8")
        footer_match = re.search(
            r'<footer class="kpress-site-footer"[^>]*>(.*?)</footer>',
            html_text,
            flags=re.DOTALL,
        )
        assert footer_match is not None, rel
        footer_html = footer_match.group(1)
        assert '<p class="mb-footer-meta">© 2027 Joshua Levy</p>' in footer_html, rel
        assert "License" not in footer_html, rel
        assert "Credits" not in footer_html, rel
        assert f'href="{expected_md_href}"' not in footer_html, rel
        assert "Quick Start" not in footer_html, rel
        assert f'href="{expected_llms_href}"' in footer_html, rel
        assert 'class="mb-footer-agent"' in footer_html, rel
        assert "uvx metabrowser@latest docs" in footer_html, rel

    # Verify every link across every built .md file (curated and mirrored under repo/) and
    # /llms.txt resolves to an actual file in output/ with valid #fragment targets.
    md_links = parsed_built_site.md_links
    assert len(md_links) > 1 + len(MANUALS) + 1
    checked_links = 0
    for md_path, hrefs in md_links.items():
        for href in hrefs:
            checked_links += 1
            url = urlsplit(href)
            if url.scheme in ("http", "https", "mailto"):
                if url.netloc == "metabrowser.dev":
                    rel_target = unquote(url.path.lstrip("/"))
                    resolved = (
                        output
                        / (
                            f"{rel_target}index.html"
                            if not rel_target or rel_target.endswith("/")
                            else rel_target
                        )
                    ).resolve()
                    assert resolved.is_relative_to(output) and resolved.is_file(), (
                        md_path,
                        href,
                    )
                continue
            if url.scheme or url.netloc:
                continue
            target = (
                (md_path.parent / unquote(url.path)).resolve() if url.path else md_path.resolve()
            )
            assert target.is_relative_to(output) and target.is_file(), (md_path, href)
            if url.fragment and target.suffix == ".md":
                html_twin = target.with_suffix(".html")
                assert html_twin in pages, (md_path, href)
                assert unquote(url.fragment) in pages[html_twin].ids, (md_path, href)
    assert checked_links > 500

    # Homepage /index.md structure, single-source content, and colophon ordering.
    home_md = (output / "index.md").read_text(encoding="utf-8")
    home_html = (output / "index.html").read_text(encoding="utf-8")
    expected_headline = "Effortlessly review millions of files and thousands of PRs"
    expected_desc = (
        "Understand massive GitHub repos. See what hundreds of agents are changing on "
        "local or remote filesystems. Web and native macOS app with fast offline caching."
    )
    published = published_macos_version()
    assert f"<title>Metabrowser: {expected_headline}.</title>" in home_html
    hero_match = re.search(r'<section class="mb-hero">(.*?)</section>', home_html, flags=re.DOTALL)
    assert hero_match is not None
    hero_html = hero_match.group(1)
    assert re.search(
        rf'<span class="mb-hero-logo-wrap"><img class="mb-hero-logo"[^>]+></span><span class="mb-hero-wordmark">METABROWSER</span><h1\b[^>]*>{re.escape(expected_headline)}\.</h1>',
        hero_html,
    )
    assert hero_html.count("<p>") == 2
    assert (
        "<p>Understand massive GitHub repos.\n"
        "See what hundreds of agents are changing on local or remote filesystems.</p>"
        in hero_html
        or "<p>Understand massive GitHub repos. "
        "See what hundreds of agents are changing on local or remote filesystems.</p>"
        in hero_html
    )
    assert "<p>Web and native macOS app with fast offline caching.</p>" in hero_html
    assert f'<meta name="description" content="{expected_desc}">' in home_html
    assert f'<meta property="og:description" content="{expected_desc}">' in home_html
    assert f'<meta name="twitter:description" content="{expected_desc}">' in home_html
    assert (
        f'<meta property="og:image:alt" content="Metabrowser: {expected_headline}.">' in home_html
    )
    assert home_md.startswith(f"# Metabrowser: {expected_headline}\n")
    assert "\n\nWeb and native macOS app with fast offline caching.\n\n" in home_md
    assert "[llms.txt](llms.txt)" in home_md
    assert "uvx metabrowser@latest docs" in home_md
    assert f"Metabrowser-{published}-arm64.dmg" in home_md
    assert "uvx metabrowser@latest open ." in home_md
    home_text = re.sub(r"<[^>]+>", "", home_html)
    for surface_name, text in (("index.html", home_text), ("index.md", home_md)):
        for snippet in (
            "Install uv",
            "gh auth login",
            "metab skill install --global",
            "metab doctor",
        ):
            assert snippet in text, (surface_name, snippet)
    assert 'class="mb-start-reqs"' in home_html
    assert "Requires <a" not in home_html
    assert 'class="mb-setup-summary"' in home_html
    assert "### Three-Part Setup Overview" in home_md
    for heading in (
        "## Try Metabrowser",
        "## How Does It Work?",
        "## Why a New Browser?",
        "## What It’s Built For",
        "## Try Metabrowser on a Large Public Repository",
        "## Manuals",
        "## Colophon",
    ):
        assert heading in home_md
    for _, items in NAV_GROUPS:
        for _, route in items:
            assert f"({Path(route).with_suffix('.md').as_posix()})" in home_md

    # Colophon order and copy match in both index.html and index.md.
    for surface_name, text in (("index.html", home_html), ("index.md", home_md)):
        pos_built = text.index("Built with 🤍 by ")
        pos_hear = text.index("I’d love to hear if you find it useful or what you do with it.")
        pos_agent = text.index("Metabrowser is 100% agent-written with Neon, Astra, and Fable.")
        assert pos_built < pos_hear < pos_agent, surface_name

    # /llms.txt conforms to llmstxt.org and indexes every manual + CLI docs guidance.
    llms_text = llms_path.read_text(encoding="utf-8")
    assert "\u2014" not in llms_text
    assert llms_text.startswith(f"# Metabrowser\n\n> {expected_headline}.")
    assert "Base URL: https://metabrowser.dev" in llms_text
    assert "https://metabrowser.dev/index.md" in llms_text
    assert "uvx metabrowser@latest docs" in llms_text
    assert "uvx metabrowser@latest docs <topic>" in llms_text
    assert "uvx metabrowser@latest skill show" in llms_text
    assert "https://metabrowser.dev/docs/skill.md" in llms_text
    assert "https://metabrowser.dev/raw/LICENSE" in llms_text
    assert f"{REPO}/blob/" not in llms_text
    assert f"[GitHub Repository]({REPO})" in llms_text
    for route, description in MANUAL_DESCRIPTIONS.items():
        md_url = f"https://metabrowser.dev/{Path(route).with_suffix('.md').as_posix()}"
        assert md_url in llms_text, route
        assert description in llms_text, route


def test_zero_github_blob_main_links_and_self_hosted_mirrors(
    parsed_built_site: _ParsedBuiltSite,
) -> None:
    """Every /blob/main/ and /tree/main/ link is self-hosted by construction, unsafe/oversized
    files are stubbed instead of emitted verbatim under /raw/, and curated pages link to GitHub
    only for the repository home and Releases / DMG downloads.
    """
    output = parsed_built_site.root
    curated_files = {
        output / "index.html",
        output / "index.md",
        output / "404.html",
        output / "llms.txt",
        *(output / rel for rel in MANUALS.values()),
        *((output / rel).with_suffix(".md") for rel in MANUALS.values()),
    }

    # Verify key self-hosted mirrors and bounded stubs exist, and colophon points to raw/LICENSE.
    for expected in (
        "docs/skill.html",
        "docs/skill.md",
        "raw/LICENSE",
        "raw/src/metabrowser/cli/doctor.py",
        "raw/src/metabrowser/builtin_plugins/github/collection-v1.schema.yaml",
        "repo/CHANGELOG.html",
        "repo/CHANGELOG.md",
        "repo/docs/benchmark-scale.html",
        "repo/docs/design-system.html",
        "repo/explorations/performance-loop/report.html",
        "repo/explorations/performance-loop/report.md",
        "repo/skills/metabrowser/index.html",
        "repo/skills/metabrowser/index.md",
        "raw/skills/metabrowser/agents/openai.yaml",
    ):
        assert (output / expected).is_file(), expected
    assert 'href="raw/LICENSE"' in (output / "index.html").read_text(encoding="utf-8")
    assert "[AGPL-3.0-or-later](raw/LICENSE)" in (output / "index.md").read_text(encoding="utf-8")

    # Oversized generated report is stubbed (compact HTML + MD) and never pulls in runs.jsonl.
    report_stub_md = (output / "repo/explorations/performance-loop/report.md").read_text(
        encoding="utf-8"
    )
    assert "not mirrored verbatim on `metabrowser.dev`" in report_stub_md
    assert f"uvx metabrowser@latest open {REPO}" in report_stub_md
    assert not (output / "raw/explorations/performance-loop/results/runs.jsonl").exists()

    # Never emit active web formats, .env files, or .jsonl/.ndjson data logs under /raw/.
    disallowed_raw_exts = {".html", ".htm", ".svg", ".xhtml", ".env", ".jsonl", ".ndjson"}
    for raw_file in (output / "raw").rglob("*"):
        if not raw_file.is_file():
            continue
        assert raw_file.suffix.lower() not in disallowed_raw_exts, raw_file
        assert not raw_file.name.lower().startswith(".env"), raw_file

    # Scan EVERY built HTML, Markdown, and llms.txt file for disallowed GitHub links.
    def _assert_allowed_github_href(path: Path, href: str) -> None:
        if not href.startswith(REPO):
            return
        if href == REPO or href.startswith(f"{REPO}/releases"):
            return
        rel = path.relative_to(output)
        assert not href.startswith((f"{REPO}/blob/main/", f"{REPO}/tree/main/")), (rel, href)
        if path in curated_files:
            pytest.fail(f"Curated page {rel} must not link to GitHub path: {href}")

    for html_path, page in parsed_built_site.pages.items():
        for href in page.urls:
            _assert_allowed_github_href(html_path, href)

    for md_path, hrefs in parsed_built_site.md_links.items():
        for href in hrefs:
            _assert_allowed_github_href(md_path, href)


def test_website_z_index_stacking_keeps_gear_menu_and_header_above_doc_actions(
    built_site: Path,
) -> None:
    output = built_site

    # Confirm site.css loads after KPress components.css on /docs/cli.html so overrides apply.
    cli_html = (output / "docs/cli.html").read_text(encoding="utf-8")
    kpress_css_pos = cli_html.index("components.css")
    site_css_match = re.search(r'href="\.\./(assets/site-[a-f0-9]+\.css)"', cli_html)
    assert site_css_match is not None
    assert kpress_css_pos < site_css_match.start()

    site_css = (output / site_css_match.group(1)).read_text(encoding="utf-8")
    kpress_components_css = next((output / "assets").glob("kpress-*/css/components.css")).read_text(
        encoding="utf-8"
    )

    def _rule_z_index(css_text: str, selector: str) -> int:
        pattern = re.compile(
            rf"(?:^|[}}\n])[ \t]*{re.escape(selector)}\s*\{{([^}}]*)\}}",
            re.DOTALL,
        )
        z_values = [
            int(z_match.group(1))
            for match in pattern.finditer(css_text)
            if (z_match := re.search(r"\bz-index\s*:\s*(\d+)\s*;", match.group(1))) is not None
        ]
        assert z_values, f"Missing numeric z-index for {selector}"
        return z_values[-1]

    kpress_doc_actions_z = _rule_z_index(kpress_components_css, ".kpress-doc-actions")
    kpress_menu_z = _rule_z_index(kpress_components_css, ".kpress-menu")
    kpress_tooltip_z = _rule_z_index(kpress_components_css, ".kpress-tooltip")
    in_card_doc_actions_z = _rule_z_index(site_css, ".kpress-long-text .kpress-doc-actions")
    header_z = _rule_z_index(site_css, ".mb-site-header")
    backdrop_z = _rule_z_index(site_css, ".mb-doc-backdrop")
    sidebar_z = _rule_z_index(site_css, ".mb-doc-sidebar")
    settings_menu_z = _rule_z_index(site_css, "#settings-menu")

    assert in_card_doc_actions_z < header_z < backdrop_z < sidebar_z < settings_menu_z
    assert header_z > kpress_doc_actions_z
    assert settings_menu_z > kpress_doc_actions_z
    assert settings_menu_z > kpress_menu_z
    assert settings_menu_z < kpress_tooltip_z
    assert re.search(
        r"\.kpress-toc-toggle\s*\{[^}]*top:\s*calc\(45px \+ 0\.75rem\);",
        site_css,
    )


class _AnchorAttrCollector(HTMLParser):
    """Collect anchor attributes within an HTML fragment."""

    def __init__(self, fragment: str) -> None:
        super().__init__()
        self.anchors: list[dict[str, str]] = []
        self.feed(fragment)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self.anchors.append({k: v or "" for k, v in attrs})


def test_docs_and_repo_hierarchy_sidebar_active_state_and_breadcrumbs(
    parsed_built_site: _ParsedBuiltSite,
) -> None:
    """Every /docs/ and /repo/ page highlights exactly one active item in #doc-sidebar,
    and every /repo/ page renders a valid hierarchy breadcrumb whose links resolve.
    """
    output = parsed_built_site.root
    assert (output / "repo/index.html").is_file()
    assert (output / "repo/index.md").is_file()

    doc_and_repo_pages = [
        path
        for path in sorted(parsed_built_site.pages)
        if path.is_relative_to(output / "docs") or path.is_relative_to(output / "repo")
    ]
    assert len(doc_and_repo_pages) > len(MANUALS)

    for html_path in doc_and_repo_pages:
        rel = html_path.relative_to(output).as_posix()
        text = html_path.read_text(encoding="utf-8")
        sidebar_match = re.search(
            r'<aside class="mb-doc-sidebar" id="doc-sidebar"[^>]*>(.*?)</aside>',
            text,
            flags=re.DOTALL,
        )
        assert sidebar_match is not None, rel
        sidebar_html = sidebar_match.group(1)
        assert "mb-dir-arrow" not in sidebar_html, rel

        anchors = _AnchorAttrCollector(sidebar_html).anchors
        active_items = [
            a
            for a in anchors
            if "mb-doc-nav-item" in a.get("class", "").split()
            and "active" in a.get("class", "").split()
        ]
        current_items = [a for a in anchors if a.get("aria-current") == "page"]
        assert len(active_items) == 1, (rel, active_items)
        assert current_items == active_items, (rel, current_items, active_items)

        is_repo = rel.startswith("repo/")
        if not is_repo:
            assert "mb-doc-nav-group-repo" not in sidebar_html, rel
            assert "mb-doc-breadcrumb" not in text, rel
            continue

        assert "mb-doc-nav-group-repo" in sidebar_html, rel
        assert '<div class="mb-doc-nav-title">Repository</div>' in sidebar_html, rel

        crumb_matches = re.findall(
            r'<nav class="mb-doc-breadcrumb kpress-no-print" aria-label="Breadcrumb">(.*?)</nav>',
            text,
            flags=re.DOTALL,
        )
        assert len(crumb_matches) == 1, rel
        crumb_html = crumb_matches[0]
        assert "mb-dir-arrow" not in crumb_html, rel
        assert '<li aria-current="page">' in crumb_html, rel
        crumb_anchors = _AnchorAttrCollector(crumb_html).anchors
        assert crumb_anchors, rel
        for anchor in crumb_anchors:
            href = anchor.get("href", "")
            assert href and posixpath.basename(urlsplit(href).path) != "index.html", (rel, href)
            target_path = urlsplit(href).path
            target = (
                (html_path.parent / unquote(target_path) / "index.html").resolve()
                if target_path.endswith("/")
                else (html_path.parent / unquote(target_path)).resolve()
            )
            assert target.is_relative_to(output) and target.is_file(), (rel, href, target)

    # Concrete hierarchy checks on /repo/, /repo/docs/benchmark-scale.html, and deep architecture doc.
    repo_index_html = (output / "repo/index.html").read_text(encoding="utf-8")
    assert (
        '<a class="mb-doc-nav-item active" href="./" aria-current="page">Repository Mirror</a>'
        in repo_index_html
    )
    assert '<li><a href="../docs/">Docs</a></li>' in repo_index_html

    bench_html = (output / "repo/docs/benchmark-scale.html").read_text(encoding="utf-8")
    assert '<a class="mb-doc-nav-item" href="../">Repository Mirror</a>' in bench_html
    assert (
        '<span class="mb-doc-nav-label">Scale Benchmark</span>'
        '<span class="mb-doc-nav-path">docs/benchmark-scale.md</span>'
    ) in bench_html
    assert (
        '<li><a href="../../docs/">Docs</a></li>'
        '<li><a href="../">Repository</a></li>'
        '<li><a href="../../docs/">docs</a></li>'
        '<li aria-current="page"><span class="mb-doc-breadcrumb-current">benchmark-scale.md</span></li>'
    ) in bench_html

    arch_html = (output / "repo/docs/project/architecture/arch-plugin-system.html").read_text(
        encoding="utf-8"
    )
    assert (
        '<a class="mb-doc-nav-item mb-doc-nav-item-parent" href="../README.html">docs/project/</a>'
        in arch_html
    )
    assert '<li><a href="../README.html">project</a></li>' in arch_html
    assert '<li><span class="mb-doc-breadcrumb-segment">architecture</span></li>' in arch_html


def test_website_toc_threshold_covers_all_curated_manuals_and_omits_no_scroll_stubs(
    parsed_built_site: _ParsedBuiltSite,
) -> None:
    """Every curated manual and scrollable mirrored doc renders a right-hand TOC, while
    single-screen no-scroll stubs omit it and preserve the reserved rail slot.
    """
    output = parsed_built_site.root
    for rel in MANUALS.values():
        html = (output / rel).read_text(encoding="utf-8")
        assert '<nav class="kpress-toc ' in html, f"Expected TOC on curated manual {rel}"
        assert '<div class="kpress-toc-title toc-title">On This Page</div>' in html, (
            f"Expected non-link 'On This Page' TOC heading on {rel}"
        )
        assert "data-kpress-toc-top" not in html, rel
        assert 'aria-label="On this page"' in html, rel

    # Scrollable mirrored docs receive a TOC.
    for rel in ("repo/index.html", "repo/docs/benchmark-scale.html"):
        html = (output / rel).read_text(encoding="utf-8")
        assert '<nav class="kpress-toc ' in html, f"Expected TOC on mirrored doc {rel}"
        assert '<div class="kpress-toc-title toc-title">On This Page</div>' in html, rel
        assert "data-kpress-toc-top" not in html, rel

    # Single-screen no-scroll stubs and compact directory indexes omit the TOC while holding the rail.
    for rel in (
        "repo/docs/command-line.html",
        "repo/explorations/performance-loop/report.html",
        "repo/docs/project/qa/index.html",
    ):
        html = (output / rel).read_text(encoding="utf-8")
        assert '<nav class="kpress-toc ' not in html, f"Unexpected TOC on tiny page {rel}"
        assert 'data-kpress-toc-rail="reserved"' in html, rel

    # Plugin Quickstart points to real mirrored built-in plugin examples and renders a multi-item TOC.
    quickstart_html = (output / "docs/plugin-quickstart.html").read_text(encoding="utf-8")
    for expected_href in (
        'href="../repo/src/metabrowser/builtin_plugins/html/"',
        'href="../raw/src/metabrowser/builtin_plugins/html/manifest.toml"',
        'href="../repo/src/metabrowser/builtin_plugins/delimited/"',
        'href="../raw/src/metabrowser/builtin_plugins/delimited/source.py"',
        'href="../repo/src/metabrowser/builtin_plugins/binary/"',
        'href="../raw/src/metabrowser/builtin_plugins/binary/sidekick.py"',
    ):
        assert expected_href in quickstart_html, expected_href
