"""HTTPS allowlisted font downloader for Google Fonts CSS2 stylesheets and CDN `.woff2` files."""

from __future__ import annotations

import hashlib
import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from http.client import HTTPResponse
from typing import Final, Literal
from urllib.parse import urljoin

from metabrowser.fonts.schema import (
    ALLOWED_FONT_HOSTS,
    FontRoleName,
    FontRoleSpec,
    Fontset,
    is_allowed_font_url,
)

# Modern Chromium User-Agent so Google Fonts CSS2 serves variable `.woff2` faces rather
# than legacy static `.ttf` files.
CHROMIUM_USER_AGENT: Final = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
WOFF2_MAGIC: Final = b"wOF2"
# 5 MiB per `.woff2` file: generous for multi-axis variable Latin/extended faces (~30-300 KB
# typical) while preventing unbounded downloads from a misbehaving upstream.
MAX_FONT_FILE_BYTES: Final = 5 * 1024 * 1024
# 256 KiB cap for a Google Fonts CSS2 stylesheet.
MAX_CSS_BYTES: Final = 256 * 1024
DEFAULT_TIMEOUT_S: Final = 15.0
MAX_RETRIES: Final = 2
RETRY_BACKOFF_S: Final = 0.25

_BLOCK_TOKEN_RE: Final = re.compile(
    r"/\*\s*([a-z0-9-]+)\s*\*/|@font-face\s*\{([^}]*)\}",
    re.IGNORECASE | re.DOTALL,
)
_DECL_RE: Final = re.compile(r"([a-z-]+)\s*:\s*([^;]+)", re.IGNORECASE)
_WOFF2_URL_RE: Final = re.compile(
    r"""url\(\s*['"]?([^'")\s]+)['"]?\s*\)\s*format\(\s*['"]?woff2['"]?\s*\)""",
    re.IGNORECASE,
)
_ANY_URL_RE: Final = re.compile(r"""url\(\s*['"]?([^'")\s]+)['"]?\s*\)""", re.IGNORECASE)

type FetchBytesFn = Callable[[str, int], bytes]


class FontDownloadError(RuntimeError):
    """Raised when a font stylesheet or `.woff2` binary cannot be safely fetched or verified."""


@dataclass(frozen=True, slots=True)
class ParsedCssFace:
    """One `@font-face` block extracted from a Google Fonts CSS2 stylesheet."""

    subset: str | None
    url: str
    weight: str
    style: Literal["normal", "italic"]
    unicode_range: str | None
    stretch: str | None


@dataclass(frozen=True, slots=True)
class DownloadedFace:
    """One verified `.woff2` binary ready to be stored in `fonts/blobs/<sha256>.woff2`."""

    role: FontRoleName
    weight: str
    style: Literal["normal", "italic"]
    unicode_range: str | None
    stretch: str | None
    source_url: str
    sha256: str
    data: bytes


class _AllowlistedRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Reject redirects that leave the allowlisted font hosts or downgrade off HTTPS."""

    def __init__(self, *, allow_loopback: bool) -> None:
        super().__init__()
        self._allow_loopback = allow_loopback

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: object,
        code: int,
        msg: str,
        headers: object,
        newurl: str,
    ) -> urllib.request.Request | None:
        resolved = urljoin(req.full_url, newurl)
        if not is_allowed_font_url(resolved, allow_loopback=self._allow_loopback):
            raise FontDownloadError(f"redirect target is not an allowlisted font URL: {resolved!r}")
        return super().redirect_request(req, fp, code, msg, headers, resolved)  # type: ignore[arg-type]


def _default_fetch_bytes(
    url: str,
    max_bytes: int,
    *,
    allow_loopback: bool = False,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    retries: int = MAX_RETRIES,
) -> bytes:
    if not is_allowed_font_url(url, allow_loopback=allow_loopback):
        allowed = ", ".join(sorted(ALLOWED_FONT_HOSTS))
        raise FontDownloadError(
            f"refusing font fetch from non-allowlisted URL {url!r} (allowed: {allowed})"
        )

    opener = urllib.request.build_opener(_AllowlistedRedirectHandler(allow_loopback=allow_loopback))
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": CHROMIUM_USER_AGENT,
                "Accept": "text/css,font/woff2,*/*;q=0.1",
            },
        )
        try:
            with opener.open(request, timeout=timeout_s) as response:
                http_resp: HTTPResponse = response
                final_url = str(http_resp.url or url)
                if not is_allowed_font_url(final_url, allow_loopback=allow_loopback):
                    raise FontDownloadError(
                        f"final response URL is not an allowlisted font host: {final_url!r}"
                    )
                data = http_resp.read(max_bytes + 1)
                if len(data) > max_bytes:
                    raise FontDownloadError(
                        f"font response from {url!r} exceeded limit ({max_bytes} bytes)"
                    )
                return data
        except FontDownloadError:
            raise
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            last_error = error
            if attempt < retries:
                time.sleep(RETRY_BACKOFF_S * (attempt + 1))
                continue
            raise FontDownloadError(f"failed to download {url!r}: {error}") from error
    raise FontDownloadError(f"failed to download {url!r}: {last_error}")


def parse_google_fonts_css(
    css_text: str,
    *,
    base_url: str,
    subsets: tuple[str, ...] | list[str] = ("latin",),
) -> list[ParsedCssFace]:
    """Parse `@font-face` rules from a Google Fonts CSS2 response, filtered by *subsets*.

    Google Fonts precedes each `@font-face` block with a subset comment such as
    `/* latin */` or `/* cyrillic */`. When subset comments are present, only blocks
    whose subset appears in *subsets* are returned; when a stylesheet contains no subset
    comments at all, every `woff2` face is admitted.
    """

    wanted = {s.lower() for s in subsets}
    current_subset: str | None = None
    saw_subset_comment = False
    all_faces: list[ParsedCssFace] = []

    for match in _BLOCK_TOKEN_RE.finditer(css_text):
        comment_subset, body = match.group(1), match.group(2)
        if comment_subset is not None:
            current_subset = comment_subset.lower()
            saw_subset_comment = True
            continue
        if body is None:
            continue
        decls: dict[str, str] = {}
        for decl_match in _DECL_RE.finditer(body):
            decls[decl_match.group(1).strip().lower()] = decl_match.group(2).strip()
        src = decls.get("src", "")
        url_match = _WOFF2_URL_RE.search(src)
        if url_match is None:
            any_match = _ANY_URL_RE.search(src)
            if any_match is not None and any_match.group(1).lower().endswith(".woff2"):
                url_match = any_match
            else:
                continue
        resolved_url = urljoin(base_url, url_match.group(1))
        raw_style = decls.get("font-style", "normal").strip().lower()
        style: Literal["normal", "italic"] = "italic" if raw_style == "italic" else "normal"
        raw_weight = re.sub(r"\s+", " ", decls.get("font-weight", "400").strip())
        if raw_weight == "normal":
            raw_weight = "400"
        elif raw_weight == "bold":
            raw_weight = "700"
        unicode_range = decls.get("unicode-range")
        stretch = decls.get("font-stretch")
        all_faces.append(
            ParsedCssFace(
                subset=current_subset,
                url=resolved_url,
                weight=raw_weight,
                style=style,
                unicode_range=unicode_range,
                stretch=stretch,
            )
        )

    if not saw_subset_comment:
        return all_faces
    return [face for face in all_faces if face.subset in wanted]


def verify_woff2_bytes(data: bytes, *, source_url: str) -> str:
    """Verify `wOF2` magic header and byte cap, returning the lowercase SHA-256 hex digest."""

    if len(data) < 4 or data[:4] != WOFF2_MAGIC:
        raise FontDownloadError(f"downloaded file from {source_url!r} is not a valid WOFF2 binary")
    if len(data) > MAX_FONT_FILE_BYTES:
        raise FontDownloadError(
            f"downloaded WOFF2 from {source_url!r} exceeds {MAX_FONT_FILE_BYTES} bytes"
        )
    return hashlib.sha256(data).hexdigest()


def _download_role_faces(
    role_name: FontRoleName,
    role: FontRoleSpec,
    *,
    fetch: FetchBytesFn,
    allow_loopback: bool,
) -> list[DownloadedFace]:
    if not role.has_remote_sources:
        return []

    downloaded: list[DownloadedFace] = []
    seen_urls: dict[str, tuple[str, bytes]] = {}

    def fetch_woff2(url: str) -> tuple[str, bytes]:
        if url in seen_urls:
            return seen_urls[url]
        if not is_allowed_font_url(url, allow_loopback=allow_loopback):
            raise FontDownloadError(f"font face URL is not on an allowlisted host: {url!r}")
        raw = fetch(url, MAX_FONT_FILE_BYTES)
        digest = verify_woff2_bytes(raw, source_url=url)
        seen_urls[url] = (digest, raw)
        return digest, raw

    if role.google_css is not None:
        css_bytes = fetch(role.google_css, MAX_CSS_BYTES)
        css_text = css_bytes.decode("utf-8", errors="replace")
        parsed_faces = parse_google_fonts_css(
            css_text,
            base_url=role.google_css,
            subsets=role.subsets,
        )
        if not parsed_faces:
            raise FontDownloadError(
                f"no WOFF2 @font-face rules matched subsets {role.subsets!r} for role {role_name!r}"
            )
        for face in parsed_faces:
            digest, raw = fetch_woff2(face.url)
            downloaded.append(
                DownloadedFace(
                    role=role_name,
                    weight=face.weight,
                    style=face.style,
                    unicode_range=face.unicode_range,
                    stretch=face.stretch,
                    source_url=face.url,
                    sha256=digest,
                    data=raw,
                )
            )
        return downloaded

    for face_spec in role.faces:
        digest, raw = fetch_woff2(face_spec.url)
        downloaded.append(
            DownloadedFace(
                role=role_name,
                weight=str(face_spec.weight),
                style=face_spec.style,
                unicode_range=face_spec.unicode_range,
                stretch=role.stretch,
                source_url=face_spec.url,
                sha256=digest,
                data=raw,
            )
        )
    return downloaded


def download_fontset_faces(
    fontset: Fontset,
    *,
    allow_loopback: bool = False,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    fetch_bytes: FetchBytesFn | None = None,
) -> list[DownloadedFace]:
    """Download and verify every remote `.woff2` face declared by *fontset*."""

    if fontset.delivery == "system":
        return []
    fetcher: FetchBytesFn = (
        fetch_bytes
        if fetch_bytes is not None
        else (
            lambda url, limit: _default_fetch_bytes(
                url,
                limit,
                allow_loopback=allow_loopback,
                timeout_s=timeout_s,
            )
        )
    )
    faces: list[DownloadedFace] = []
    for role_name in ("sans", "serif", "mono"):
        role = fontset.roles.by_name(role_name)
        faces.extend(
            _download_role_faces(
                role_name,
                role,
                fetch=fetcher,
                allow_loopback=allow_loopback,
            )
        )
    return faces
