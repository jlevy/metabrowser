"""Offline invariants for the public site and its content-addressed files."""

import re
from hashlib import sha256
from pathlib import Path
from shutil import copytree

import pytest
import yaml

from website import build, film


def test_offline_site_is_repeatable_and_self_contained(tmp_path: Path) -> None:
    first, second = tmp_path / "first", tmp_path / "second"
    build.build(first)
    build.build(second)
    html = (first / "index.html").read_text(encoding="utf-8")
    assert html == (second / "index.html").read_text(encoding="utf-8")
    assets = first / "assets"
    for path in assets.iterdir():
        data = path.read_bytes()
        assert sha256(data).hexdigest().startswith(path.stem.rsplit("-", 1)[1])
        assert data == (second / "assets" / path.name).read_bytes()
    for src in re.findall(r'\bsrc="([^"]+)"', html):
        assert (first / src).is_file() and (first / src).parent == assets
    for link in re.findall(r'href="(assets/[^"]+)"', html):
        assert (first / link).is_file()
    for link in re.findall(r'href="#([^"]+)"', html):
        assert f'id="{link}"' in html
    css = next(assets.glob("*.css")).read_text(encoding="utf-8")
    urls = re.findall(r"""url\(["']?([^)"']+)""", css)
    assert urls
    for url in urls:
        assert (assets / url).is_file() and (assets / url).parent == assets


def test_staging_a_recording_requires_the_whole_set(tmp_path: Path) -> None:
    media = copytree(build.SITE / "posters", tmp_path / "media")
    output = tmp_path / "site"
    build.build(output)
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
