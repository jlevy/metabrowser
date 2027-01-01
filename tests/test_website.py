"""Offline invariants for the public site and its content-addressed files."""

import re
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
from shutil import copytree
from urllib.parse import unquote, urlsplit

import pytest
import yaml

from metabrowser.kpress_adapter import render_kpress_view
from website import build, film
from website.manuals import MANUALS


class Page(HTMLParser):
    """Collect actual destinations, leaving escaped examples in manuals alone."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.ids: set[str] = set()
        self.urls: list[str] = []
        self.headings: list[str] = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for key, value in attrs:
            if value and key == "id":
                self.ids.add(value)
                if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
                    self.headings.append(value)
            if value and key in ("href", "src", "data-video"):
                if key != "href" or tag == "link":
                    assert not urlsplit(value).netloc or "canonical" in dict(attrs).values()
                self.urls.append(value)


def check_pages(root: Path) -> None:
    pages = {path: Page(path.read_text(encoding="utf-8")) for path in root.rglob("*.html")}
    assert set(pages) == {root / "index.html", *(root / rel for rel in MANUALS.values())}
    for path, page in pages.items():
        for value in page.urls:
            url = urlsplit(value)
            if url.scheme or url.netloc:
                continue
            target = (path.parent / unquote(url.path)).resolve() if url.path else path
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
    assert {url for url in native.urls if url.startswith("#")} <= set(published.urls)


def test_offline_site_is_repeatable_and_self_contained(tmp_path: Path) -> None:
    first, second = tmp_path / "first", tmp_path / "second"
    build.build(first)
    build.build(second)
    check_pages(first)
    for path in first.rglob("*"):
        if path.is_file():
            assert path.read_bytes() == (second / path.relative_to(first)).read_bytes()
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
    assert 'class="mb-card-grid"' in home_html
    assert 'id="examples"' in home_html
    og_files = list(assets.glob("og-image-*.png"))
    assert len(og_files) == 1
    og_data = og_files[0].read_bytes()
    assert og_data[:8] == b"\x89PNG\r\n\x1a\n"
    assert int.from_bytes(og_data[16:20], "big") == 1200
    assert int.from_bytes(og_data[20:24], "big") == 630
    og_public_url = f"https://metabrowser.dev/assets/{og_files[0].name}"
    for html_path in first.rglob("*.html"):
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
    for rel in MANUALS.values():
        md_twin = (first / rel).with_suffix(".md")
        assert md_twin.is_file() and md_twin.read_text(encoding="utf-8").startswith("# "), md_twin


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


def test_a_still_build_retires_previous_videos_only(tmp_path: Path) -> None:
    output = tmp_path / "site"
    film_path = output / build.asset(output, "pulls.mp4", b"old take")
    other = film_path.with_name("notes.txt")
    other.write_text("saved by a person", encoding="utf-8")
    build.build(output)
    assert not film_path.exists()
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
