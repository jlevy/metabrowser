"""Fetch and verify reviewed website MP4 clips from the public GitHub demos release."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import cast
from urllib.parse import urlsplit

SITE = Path(__file__).resolve().parent
DEFAULT_MANIFEST = SITE / "media-manifest.json"
DEFAULT_POSTERS = SITE / "posters"
DOWNLOAD_TIMEOUT_SECONDS = 60
CHUNK_SIZE = 1024 * 256
_ASSET_NAME_RE = re.compile(r"^website-[a-z][a-z0-9-]*-[a-f0-9]{12}\.mp4$")
_SHA256_RE = re.compile(r"^[a-f0-9]{64}$")


@dataclass(frozen=True)
class ClipEntry:
    key: str
    asset_name: str
    size_bytes: int
    sha256: str


@dataclass(frozen=True)
class MediaManifest:
    release_tag: str
    base_url: str
    clips: dict[str, ClipEntry]


def default_cache_dir() -> Path:
    xdg = os.environ.get("XDG_CACHE_HOME")
    base = Path(xdg) if xdg else Path.home() / ".cache"
    return base / "metabrowser-website-media"


def load_manifest(path: Path = DEFAULT_MANIFEST) -> MediaManifest:
    raw: object = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Media manifest must be a JSON object")
    raw_map = cast(dict[str, object], raw)
    release_tag = raw_map.get("release_tag")
    base_url = raw_map.get("base_url")
    clips_raw = raw_map.get("clips")
    if not isinstance(release_tag, str) or not release_tag:
        raise ValueError("Media manifest requires a non-empty release_tag")
    if (
        not isinstance(base_url, str)
        or not base_url.startswith("https://")
        or not base_url.endswith("/")
    ):
        raise ValueError("Media manifest base_url must be an https:// URL ending with /")
    parsed_base = urlsplit(base_url)
    if parsed_base.netloc != "github.com":
        raise ValueError(f"Media manifest base_url must point to github.com: {base_url}")
    if not isinstance(clips_raw, dict) or not clips_raw:
        raise ValueError("Media manifest clips must be a non-empty mapping")

    clips: dict[str, ClipEntry] = {}
    for key, entry in cast(dict[object, object], clips_raw).items():
        if not isinstance(key, str) or not re.fullmatch(r"[a-z][a-z0-9-]*", key):
            raise ValueError(f"Invalid clip key: {key!r}")
        if not isinstance(entry, dict):
            raise ValueError(f"Clip {key} entry must be an object")
        entry_map = cast(dict[str, object], entry)
        asset_name = entry_map.get("asset_name")
        size_bytes = entry_map.get("size_bytes")
        digest = entry_map.get("sha256")
        if not isinstance(asset_name, str) or not _ASSET_NAME_RE.fullmatch(asset_name):
            raise ValueError(f"Invalid asset_name for {key}: {asset_name!r}")
        if not isinstance(size_bytes, int) or isinstance(size_bytes, bool) or size_bytes <= 0:
            raise ValueError(f"Invalid size_bytes for {key}: {size_bytes!r}")
        if not isinstance(digest, str) or not _SHA256_RE.fullmatch(digest):
            raise ValueError(f"Invalid sha256 for {key}: {digest!r}")
        if not asset_name.endswith(f"-{digest[:12]}.mp4"):
            raise ValueError(f"Clip {key} asset_name hash prefix disagrees with sha256")
        clips[key] = ClipEntry(
            key=key,
            asset_name=asset_name,
            size_bytes=size_bytes,
            sha256=digest,
        )
    return MediaManifest(release_tag=release_tag, base_url=base_url, clips=clips)


def _file_matches(path: Path, expected_size: int, expected_sha256: str) -> bool:
    if not path.is_file() or path.stat().st_size != expected_size:
        return False
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(CHUNK_SIZE):
            hasher.update(chunk)
    return hasher.hexdigest() == expected_sha256


def _download_verified(url: str, dest: Path, expected_size: int, expected_sha256: str) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dest.parent, prefix=f".{dest.name}.", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        request = urllib.request.Request(
            url,
            headers={"User-Agent": "metabrowser-website-build/1.0"},
        )
        hasher = hashlib.sha256()
        total = 0
        with (
            urllib.request.urlopen(request, timeout=DOWNLOAD_TIMEOUT_SECONDS) as response,
            tmp_path.open("wb") as out,
        ):
            while chunk := response.read(CHUNK_SIZE):
                total += len(chunk)
                if total > expected_size:
                    raise ValueError(
                        f"Download exceeded expected size for {dest.name}: >{expected_size} bytes"
                    )
                hasher.update(chunk)
                out.write(chunk)
        if total != expected_size:
            raise ValueError(
                f"Byte size mismatch for {dest.name}: expected {expected_size}, got {total}"
            )
        actual_sha = hasher.hexdigest()
        if actual_sha != expected_sha256:
            raise ValueError(
                f"SHA-256 mismatch for {dest.name}: expected {expected_sha256}, got {actual_sha}"
            )
        tmp_path.replace(dest)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def stage_media(
    manifest_path: Path = DEFAULT_MANIFEST,
    *,
    cache_dir: Path | None = None,
    output_dir: Path | None = None,
    posters_dir: Path = DEFAULT_POSTERS,
) -> Path:
    """Download verified clips into cache_dir and assemble output_dir for website.build."""
    manifest = load_manifest(manifest_path)
    cache = (cache_dir or default_cache_dir()).resolve()
    target = (output_dir or SITE / "media").resolve()
    cache.mkdir(parents=True, exist_ok=True)
    target.mkdir(parents=True, exist_ok=True)

    for key, entry in manifest.clips.items():
        cached = cache / entry.asset_name
        if not _file_matches(cached, entry.size_bytes, entry.sha256):
            url = manifest.base_url + entry.asset_name
            _download_verified(url, cached, entry.size_bytes, entry.sha256)
        dest_mp4 = target / f"{key}.mp4"
        if not _file_matches(dest_mp4, entry.size_bytes, entry.sha256):
            shutil.copy2(cached, dest_mp4)

    for poster in posters_dir.glob("*.webp"):
        shutil.copy2(poster, target / poster.name)
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--cache-dir", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=SITE / "media")
    args = parser.parse_args()
    staged = stage_media(args.manifest, cache_dir=args.cache_dir, output_dir=args.output)
    print(f"Staged verified website media in {staged}")


if __name__ == "__main__":
    main()
