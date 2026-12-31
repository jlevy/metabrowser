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
    urls = re.findall(r"""url\(["']?([^)"']+)""", css)
    assert urls
    for url in urls:
        if url.startswith("data:"):
            continue
        assert (assets / url).is_file() and (assets / url).parent == assets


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


def test_poster_needs_only_the_selected_frame_and_no_encoder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(film.shutil, "which", lambda tool: tool if tool == "cwebp" else None)
    # A later edit can choose a different moment. Select it across a cut.
    monkeypatch.setitem(film.FILMS, "preview", (1.0, [("first", 0, 1), ("second", 2, 3)]))
    frame = tmp_path / "second" / f"{2 * film.FPS:04d}.png"
    frame.parent.mkdir()
    frame.write_bytes(b"existing poster source")
    plan = film.prepare(tmp_path, tmp_path, ["preview"], posters_only=True)
    assert plan["preview"] == [frame]
    with pytest.raises(ValueError, match="ffmpeg"):
        film.prepare(tmp_path, tmp_path, ["preview"], posters_only=False)


def test_preflight_reports_all_missing_scenes_before_rendering(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(film.shutil, "which", lambda tool: tool)
    monkeypatch.setitem(film.SOURCES, "saved", "demo.take")
    monkeypatch.setitem(film.FILMS, "one", (0, [("saved", 0, 1)]))
    monkeypatch.setitem(film.FILMS, "two", (0, [("direct", 0, 1)]))
    with pytest.raises(ValueError) as failure:
        film.prepare(tmp_path, tmp_path, ["one", "two"], posters_only=False)
    assert "track.jsonl" in str(failure.value)
    assert "0000.png" in str(failure.value)
    assert not list(tmp_path.iterdir())


def test_preflight_rejects_an_incomplete_take_before_resampling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(film.shutil, "which", lambda tool: tool)
    monkeypatch.setitem(film.SOURCES, "source", "retake")
    monkeypatch.setitem(film.FILMS, "preview", (0, [("source", 0, 2)]))
    track = tmp_path / "retake" / "track.jsonl"
    track.parent.mkdir()
    track.write_text(
        '{"kind":"frame","file":"first.jpg","t":0}\n{"kind":"frame","file":"last.jpg","t":1}\n'
    )
    with pytest.raises(ValueError, match="Cut outside"):
        film.prepare(tmp_path, tmp_path, ["preview"], posters_only=False)
