"""Composable SoftSchema + Pydantic models for Metabrowser fontsets (`.fontset.yml` / `.json`).

The pure typography payload lives in :class:`FontsetSpec` so future broader themes
(`*.theme.yml`, e.g., combining a fontset with color schemes or chrome settings) can
compose `fontset: str | FontsetSpec` directly without breaking standalone `.fontset.yml`
documents.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from contextvars import ContextVar
from functools import cache
from pathlib import Path
from typing import Annotated, Any, Final, Literal, Self
from urllib.parse import urlparse

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)
from softschema import CompileResult, compile_model
from softschema.validate import parse_yaml_text

FONTSET_CONTRACT_ID: Final = "metabrowser.fonts:Fontset/v1"
FONTSET_MAX_BYTES: Final = 64 * 1024
MANIFEST_MAX_BYTES: Final = 256 * 1024
FONTSET_DATA_ROOT: Final = Path(__file__).resolve().parents[1] / "data/fontsets"
BUILTIN_FONTSETS_DIR: Final = FONTSET_DATA_ROOT / "builtin"
SCHEMA_PATH: Final = FONTSET_DATA_ROOT / "schemas/fontset-v1.schema.yaml"

ALLOWED_FONT_HOSTS: Final[frozenset[str]] = frozenset(
    {
        "fonts.googleapis.com",
        "fonts.gstatic.com",
        "cdn.jsdelivr.net",
    }
)
LOOPBACK_HOSTS: Final[frozenset[str]] = frozenset({"127.0.0.1", "localhost", "::1"})

FONTSET_ID_PATTERN: Final = r"^[a-z0-9][a-z0-9-]{0,31}$"
FONTSET_ID_RE: Final = re.compile(FONTSET_ID_PATTERN)
FONT_WEIGHT_RANGE_PATTERN: Final = r"^(?:[1-9][0-9]{0,2}|1000)(?: (?:[1-9][0-9]{0,2}|1000))?$"
FONT_WEIGHT_RANGE_RE: Final = re.compile(FONT_WEIGHT_RANGE_PATTERN)
OPENTYPE_FEATURE_SETTINGS_PATTERN: Final = (
    r'^"[A-Za-z0-9 ]{4}" [0-9]+(?:, ?"[A-Za-z0-9 ]{4}" [0-9]+)*$'
)
OPENTYPE_FEATURE_SETTINGS_RE: Final = re.compile(OPENTYPE_FEATURE_SETTINGS_PATTERN)
FONT_STRETCH_PATTERN: Final = r"^(?:[5-9][0-9]|1[0-9]{2}|200)%$"
FONT_STRETCH_RE: Final = re.compile(FONT_STRETCH_PATTERN)
FONT_SIZE_ADJUST_PATTERN: Final = r"^(?:[5-9][0-9]|1[0-9]{2}|200)(?:\.[0-9]{1,2})?%$"
FONT_SIZE_ADJUST_RE: Final = re.compile(FONT_SIZE_ADJUST_PATTERN)
RESOLVED_STRETCH_PATTERN: Final = (
    r"^(?:normal|ultra-condensed|extra-condensed|condensed|semi-condensed|"
    r"semi-expanded|expanded|extra-expanded|ultra-expanded|"
    r"(?:[5-9][0-9]|1[0-9]{2}|200)%(?: (?:[5-9][0-9]|1[0-9]{2}|200)%)?)$"
)
RESOLVED_STRETCH_RE: Final = re.compile(RESOLVED_STRETCH_PATTERN)
LETTER_SPACING_PATTERN: Final = r"^(?:normal|-?(?:0|[0-9]+(?:\.[0-9]+)?)(?:em|px))$"
LETTER_SPACING_RE: Final = re.compile(LETTER_SPACING_PATTERN)
SUBSET_NAME_PATTERN: Final = r"^[a-z0-9][a-z0-9-]{0,31}$"
UNICODE_RANGE_PATTERN: Final = (
    r"^U\+[0-9A-Fa-f?]{1,6}(?:-[0-9A-Fa-f]{1,6})?"
    r"(?:,[ \t]*U\+[0-9A-Fa-f?]{1,6}(?:-[0-9A-Fa-f]{1,6})?)*$"
)
UNICODE_RANGE_RE: Final = re.compile(UNICODE_RANGE_PATTERN)
UNICODE_RANGE_MAX_CHARS: Final = 4096
SHA256_HEX_PATTERN: Final = r"^[0-9a-f]{64}$"
SHA256_HEX_RE: Final = re.compile(SHA256_HEX_PATTERN)
_SAFE_FAMILY_RE: Final = re.compile(r"^[A-Za-z0-9 _'\",.-]{1,256}$")
_RFC3339_UTC_PATTERN: Final = (
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{3})?Z$"
)

_ALLOW_LOOPBACK_URLS: ContextVar[bool] = ContextVar(
    "metabrowser_fonts_allow_loopback", default=False
)

type FontRoleName = Literal["sans", "serif", "mono"]
type FontDelivery = Literal["system", "cached"]
type HeadingLevelName = Literal["h1", "h2", "h3", "h4", "h5", "h6"]
type HeadingFace = Literal["prose", "sans"]
type HeadingStyle = Literal["auto", "normal", "italic"]
type HeadingCaps = Literal["normal", "small-caps", "all-small-caps", "uppercase"]
type NumeralsMode = Literal["tabular", "proportional"]


def is_allowed_font_url(
    url: str,
    *,
    allowed_hosts: frozenset[str] = ALLOWED_FONT_HOSTS,
    allow_loopback: bool = False,
) -> bool:
    """Return True when *url* targets an allowlisted font host over HTTPS (or loopback in tests)."""

    if not url or any(ord(ch) <= 0x20 or ord(ch) == 0x7F or ch == "\\" for ch in url):
        return False
    try:
        parsed = urlparse(url)
        port = parsed.port
    except ValueError:
        return False
    host = (parsed.hostname or "").lower()
    if not host or parsed.username is not None or parsed.password is not None:
        return False
    if allow_loopback and host in LOOPBACK_HOSTS:
        return parsed.scheme in {"http", "https"} and (port is None or 1 <= port <= 65535)
    return parsed.scheme == "https" and host in allowed_hosts and port in (None, 443)


def _validate_font_url(url: str) -> str:
    allow_loopback = _ALLOW_LOOPBACK_URLS.get()
    if not is_allowed_font_url(url, allow_loopback=allow_loopback):
        allowed = ", ".join(sorted(ALLOWED_FONT_HOSTS))
        raise ValueError(f"font URL must use HTTPS on an allowlisted host ({allowed})")
    return url


def _validate_google_css_url(url: str) -> str:
    allow_loopback = _ALLOW_LOOPBACK_URLS.get()
    if not is_allowed_font_url(
        url,
        allowed_hosts=frozenset({"fonts.googleapis.com"}),
        allow_loopback=allow_loopback,
    ):
        raise ValueError("google_css must use HTTPS on fonts.googleapis.com")
    return url


def _validate_weight_range(value: str | int) -> str:
    text = str(value).strip()
    if FONT_WEIGHT_RANGE_RE.fullmatch(text) is None:
        raise ValueError("weight must be an integer 1-1000 or a range like '300 800'")
    parts = [int(part) for part in text.split(" ")]
    if any(part < 1 or part > 1000 for part in parts):
        raise ValueError("weight values must lie within 1..1000")
    if len(parts) == 2 and parts[0] > parts[1]:
        raise ValueError("weight range lower bound must not exceed upper bound")
    return text


def _validate_no_control_chars(value: str) -> str:
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value):
        raise ValueError("text must not contain control characters")
    return value


def _validate_safe_css_family(value: str) -> str:
    stripped = value.strip()
    if not stripped or _SAFE_FAMILY_RE.fullmatch(stripped) is None:
        raise ValueError("font family stack contains unsupported CSS characters")
    if any(token in stripped for token in (";", "{", "}", "/*", "*/", "\\", "\n", "\r")):
        raise ValueError("font family stack must not contain CSS syntax tokens")
    return stripped


type SafeFamilyStr = Annotated[
    str, StringConstraints(min_length=1, max_length=256), AfterValidator(_validate_safe_css_family)
]
type FontUrlStr = Annotated[
    str, StringConstraints(min_length=8, max_length=2048), AfterValidator(_validate_font_url)
]
type GoogleCssUrlStr = Annotated[
    str, StringConstraints(min_length=8, max_length=2048), AfterValidator(_validate_google_css_url)
]
type WeightRangeStr = Annotated[str | int, AfterValidator(_validate_weight_range)]
type OpenTypeFeaturesStr = Annotated[
    str, StringConstraints(pattern=OPENTYPE_FEATURE_SETTINGS_PATTERN)
]
type FontStretchStr = Annotated[str, StringConstraints(pattern=FONT_STRETCH_PATTERN)]
type FontSizeAdjustStr = Annotated[str, StringConstraints(pattern=FONT_SIZE_ADJUST_PATTERN)]
type UnicodeRangeStr = Annotated[
    str,
    StringConstraints(max_length=UNICODE_RANGE_MAX_CHARS, pattern=UNICODE_RANGE_PATTERN),
]
type LetterSpacingStr = Annotated[str, StringConstraints(pattern=LETTER_SPACING_PATTERN)]
type SubsetStr = Annotated[str, StringConstraints(pattern=SUBSET_NAME_PATTERN)]


class SoftSchemaHeader(BaseModel):
    """SoftSchema envelope header identifying the Fontset contract."""

    model_config = ConfigDict(extra="forbid")

    contract: Literal["metabrowser.fonts:Fontset/v1"] = FONTSET_CONTRACT_ID


class FontFaceSource(BaseModel):
    """One direct CDN `.woff2` face declared in a fontset role."""

    model_config = ConfigDict(extra="forbid")

    url: FontUrlStr
    weight: WeightRangeStr = "400"
    style: Literal["normal", "italic"] = "normal"
    unicode_range: Annotated[str, StringConstraints(pattern=UNICODE_RANGE_PATTERN)] | None = None
    license: Annotated[str, StringConstraints(min_length=1, max_length=64)] | None = None


class FontGlyphOverrideSpec(BaseModel):
    """A `unicode-range` donor face prepended ahead of a role's primary family."""

    model_config = ConfigDict(extra="forbid")

    family: SafeFamilyStr
    unicode_range: UnicodeRangeStr
    size_adjust: FontSizeAdjustStr | None = None
    stretch: FontStretchStr | None = None
    feature_settings: OpenTypeFeaturesStr | None = None
    google_css: GoogleCssUrlStr | None = None
    subsets: list[SubsetStr] = Field(default_factory=lambda: ["latin"], min_length=1, max_length=16)
    faces: list[FontFaceSource] = Field(default_factory=list, max_length=32)

    @model_validator(mode="after")
    def _check_override_source(self) -> Self:
        if self.google_css is not None and self.faces:
            raise ValueError("a glyph override may declare either google_css or faces, not both")
        if self.google_css is None and not self.faces:
            raise ValueError("a glyph override must declare either google_css or faces")
        return self


class FontRoleSpec(BaseModel):
    """One typography role (`sans`, `serif`, or `mono`) inside a fontset."""

    model_config = ConfigDict(extra="forbid")

    family: SafeFamilyStr
    fallback: SafeFamilyStr
    variable_weight: bool = False
    size_adjust: FontSizeAdjustStr | None = None
    stretch: FontStretchStr | None = None
    feature_settings: OpenTypeFeaturesStr | None = None
    google_css: GoogleCssUrlStr | None = None
    subsets: list[SubsetStr] = Field(default_factory=lambda: ["latin"], min_length=1, max_length=16)
    faces: list[FontFaceSource] = Field(default_factory=list, max_length=32)
    overrides: list[FontGlyphOverrideSpec] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def _check_source_exclusivity(self) -> Self:
        if self.google_css is not None and self.faces:
            raise ValueError("a font role may declare either google_css or faces, not both")
        return self

    @property
    def has_remote_sources(self) -> bool:
        return self.google_css is not None or bool(self.faces) or bool(self.overrides)


class FontRolesSpec(BaseModel):
    """The three typeface roles every fontset defines."""

    model_config = ConfigDict(extra="forbid")

    sans: FontRoleSpec
    serif: FontRoleSpec
    mono: FontRoleSpec

    def by_name(self, role: FontRoleName) -> FontRoleSpec:
        if role == "sans":
            return self.sans
        if role == "serif":
            return self.serif
        return self.mono


class FontMetricsSpec(BaseModel):
    """Measured em-relative optical metrics (at opsz 16, weight 400)."""

    model_config = ConfigDict(extra="forbid")

    sans_ex_height: float = Field(ge=0.30, le=0.75)
    sans_char_advance: float = Field(ge=0.30, le=0.70)
    serif_char_advance: float = Field(ge=0.30, le=0.75)


class FontSizesSpec(BaseModel):
    """UI and document type-scale knobs (defaulting to Metabrowser's standard ramp)."""

    model_config = ConfigDict(extra="forbid")

    body_px: float = Field(default=14.0, ge=11.0, le=20.0)
    nav_px: float = Field(default=13.0, ge=10.0, le=18.0)
    ui_small_px: float = Field(default=12.0, ge=9.0, le=16.0)
    label_caps_scale: float = Field(default=1.0, ge=0.80, le=1.15)
    page_title_px: float | None = Field(default=None, ge=14.0, le=36.0)
    doc_body_px: float = Field(default=15.0, ge=12.0, le=22.0)
    prose_line_height: float = Field(default=1.5, ge=1.2, le=2.0)
    mono_block_px: float = Field(default=12.0, ge=9.5, le=18.0)
    inline_code_scale: float = Field(default=0.92, ge=0.70, le=1.20)
    code_block_scale: float = Field(default=0.86, ge=0.70, le=1.20)


class FontWeightsSpec(BaseModel):
    """Unified 9-rung Metabrowser + KPress numeric weight vocabulary (100..900)."""

    model_config = ConfigDict(extra="forbid")

    sans_light: int = Field(default=410, ge=100, le=900)
    sans_regular: int = Field(default=400, ge=100, le=900)
    sans_medium: int = Field(default=500, ge=100, le=900)
    sans_bold: int = Field(default=700, ge=100, le=900)
    prose_regular: int = Field(default=400, ge=100, le=900)
    prose_headings: int = Field(default=400, ge=100, le=900)
    prose_bold: int = Field(default=650, ge=100, le=900)
    mono_regular: int = Field(default=400, ge=100, le=900)
    mono_bold: int = Field(default=700, ge=100, le=900)


class HeadingLayerSpec(BaseModel):
    """Per-level KPress document heading formatting (`H1`..`H6`)."""

    model_config = ConfigDict(extra="forbid")

    face: HeadingFace = "prose"
    size: float | None = Field(default=None, ge=0.75, le=3.0)
    weight: int | None = Field(default=None, ge=100, le=900)
    style: HeadingStyle = "normal"
    caps: HeadingCaps = "normal"
    letter_spacing: LetterSpacingStr | None = None
    line_height: float | None = Field(default=None, ge=0.9, le=2.2)


class FontHeadingsSpec(BaseModel):
    """Optional KPress document heading layer overrides (`h1`..`h6`)."""

    model_config = ConfigDict(extra="forbid")

    h1: HeadingLayerSpec | None = None
    h2: HeadingLayerSpec | None = None
    h3: HeadingLayerSpec | None = None
    h4: HeadingLayerSpec | None = None
    h5: HeadingLayerSpec | None = None
    h6: HeadingLayerSpec | None = None

    def items(self) -> tuple[tuple[HeadingLevelName, HeadingLayerSpec], ...]:
        pairs: list[tuple[HeadingLevelName, HeadingLayerSpec]] = []
        for level in ("h1", "h2", "h3", "h4", "h5", "h6"):
            spec = getattr(self, level)
            if spec is not None:
                pairs.append((level, spec))
        return tuple(pairs)


class FontFeaturesSpec(BaseModel):
    """Global typography feature toggles for a fontset."""

    model_config = ConfigDict(extra="forbid")

    numerals: NumeralsMode = "tabular"
    mono_ligatures: bool = False


class FontsetSpec(BaseModel):
    """Composable typography payload reusable inside standalone Fontsets and future Themes."""

    model_config = ConfigDict(extra="forbid")

    delivery: FontDelivery
    roles: FontRolesSpec
    metrics: FontMetricsSpec
    sizes: FontSizesSpec = Field(default_factory=FontSizesSpec)
    weights: FontWeightsSpec = Field(default_factory=FontWeightsSpec)
    headings: FontHeadingsSpec = Field(default_factory=FontHeadingsSpec)
    features: FontFeaturesSpec = Field(default_factory=FontFeaturesSpec)

    @model_validator(mode="after")
    def _check_delivery_sources(self) -> Self:
        remote_roles = [
            name
            for name in ("sans", "serif", "mono")
            if self.roles.by_name(name).has_remote_sources
        ]
        if self.delivery == "system" and remote_roles:
            joined = ", ".join(remote_roles)
            raise ValueError(
                f"delivery='system' fontsets must not declare remote sources ({joined})"
            )
        if self.delivery == "cached" and not remote_roles:
            raise ValueError("delivery='cached' fontsets must declare at least one remote role")
        return self

    def sources_digest(self) -> str:
        """Return a stable SHA-256 digest of all declared remote font URLs and subsets."""

        payload: dict[str, Any] = {}
        for role_name in ("sans", "serif", "mono"):
            role = self.roles.by_name(role_name)
            role_payload: dict[str, Any] = {
                "google_css": role.google_css,
                "subsets": list(role.subsets) if role.google_css is not None else [],
                "faces": [
                    {
                        "url": face.url,
                        "weight": str(face.weight),
                        "style": face.style,
                        "unicode_range": face.unicode_range,
                    }
                    for face in role.faces
                ],
            }
            if role.overrides:
                role_payload["overrides"] = [
                    {
                        "unicode_range": ov.unicode_range,
                        "google_css": ov.google_css,
                        "subsets": list(ov.subsets) if ov.google_css is not None else [],
                        "faces": [
                            {
                                "url": face.url,
                                "weight": str(face.weight),
                                "style": face.style,
                                "unicode_range": face.unicode_range,
                            }
                            for face in ov.faces
                        ],
                    }
                    for ov in role.overrides
                ]
            payload[role_name] = role_payload
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(canonical).hexdigest()


class Fontset(FontsetSpec):
    """Standalone `.fontset.yml` / `.fontset.json` document (`metabrowser.fonts:Fontset/v1`)."""

    model_config = ConfigDict(extra="forbid")

    softschema: SoftSchemaHeader = Field(default_factory=SoftSchemaHeader)
    id: Annotated[str, StringConstraints(pattern=FONTSET_ID_PATTERN)]
    label: Annotated[
        str,
        StringConstraints(min_length=1, max_length=64),
        AfterValidator(_validate_no_control_chars),
    ]
    description: Annotated[
        str, StringConstraints(max_length=240), AfterValidator(_validate_no_control_chars)
    ] = ""

    def to_spec(self) -> FontsetSpec:
        """Extract the pure composable :class:`FontsetSpec` payload."""

        return FontsetSpec.model_validate(
            {
                "delivery": self.delivery,
                "roles": self.roles.model_dump(mode="python"),
                "metrics": self.metrics.model_dump(mode="python"),
                "sizes": self.sizes.model_dump(mode="python"),
                "weights": self.weights.model_dump(mode="python"),
                "headings": self.headings.model_dump(mode="python"),
                "features": self.features.model_dump(mode="python"),
            }
        )


class ResolvedFontFace(BaseModel):
    """One downloaded `.woff2` face recorded in `fonts/manifests/<id>.yml`."""

    model_config = ConfigDict(extra="forbid")

    role: FontRoleName
    override_index: Annotated[int, Field(ge=0, le=15)] | None = None
    weight: WeightRangeStr
    style: Literal["normal", "italic"] = "normal"
    unicode_range: UnicodeRangeStr | None = None
    stretch: Annotated[str, StringConstraints(pattern=RESOLVED_STRETCH_PATTERN)] | None = None
    sha256: Annotated[str, StringConstraints(pattern=SHA256_HEX_PATTERN)]
    size_bytes: int = Field(ge=1)
    source_url: str = Field(min_length=8, max_length=2048)


class FontsetManifest(BaseModel):
    """Local cache manifest (`fonts/manifests/<id>.yml`) binding roles to content-addressed blobs."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    fontset_id: Annotated[str, StringConstraints(pattern=FONTSET_ID_PATTERN)]
    sources_digest: Annotated[str, StringConstraints(pattern=SHA256_HEX_PATTERN)]
    packaged_sha256: Annotated[str, StringConstraints(pattern=SHA256_HEX_PATTERN)] | None = None
    pulled_at: Annotated[str, StringConstraints(pattern=_RFC3339_UTC_PATTERN)]
    faces: list[ResolvedFontFace] = Field(default_factory=list)


def _format_validation_errors(error: ValidationError) -> list[str]:
    messages: list[str] = []
    for entry in error.errors(include_url=False, include_input=False):
        loc = ".".join(str(part) for part in entry.get("loc", ())) or "fontset"
        msg = str(entry.get("msg") or entry.get("type") or "invalid value")
        messages.append(f"{loc}: {msg}")
    return messages


def parse_fontset_text(text: str, *, allow_loopback: bool = False) -> Fontset:
    """Parse and strictly validate a `.fontset.yml` or `.fontset.json` string."""

    if len(text.encode("utf-8")) > FONTSET_MAX_BYTES:
        raise ValueError(f"fontset file exceeds maximum size ({FONTSET_MAX_BYTES} bytes)")
    raw = parse_yaml_text(text)
    if not isinstance(raw, dict):
        raise ValueError("fontset document must be a YAML or JSON mapping")
    token = _ALLOW_LOOPBACK_URLS.set(allow_loopback)
    try:
        return Fontset.model_validate(raw)
    finally:
        _ALLOW_LOOPBACK_URLS.reset(token)


def validate_fontset_text(
    text: str, *, allow_loopback: bool = False
) -> tuple[Fontset | None, list[str]]:
    """Validate `.fontset.yml` / `.fontset.json` text and return ``(fontset, errors)``."""

    try:
        fontset = parse_fontset_text(text, allow_loopback=allow_loopback)
    except ValidationError as error:
        return None, _format_validation_errors(error)
    except ValueError as error:
        return None, [str(error)]
    return fontset, []


def read_bounded_file_bytes(path: Path, max_bytes: int, *, nofollow: bool = False) -> bytes:
    """Read at most *max_bytes* from regular file *path* using a single bounded descriptor."""

    flags = os.O_RDONLY
    if nofollow and hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(path, flags)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise OSError(f"{path.name!r} is not a regular file")
        if st.st_size > max_bytes:
            raise ValueError(f"file {path.name!r} exceeds maximum size ({max_bytes} bytes)")
        chunks: list[bytes] = []
        remaining = max_bytes + 1
        while remaining > 0:
            chunk = os.read(fd, remaining)
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
    finally:
        os.close(fd)
    data = b"".join(chunks)
    if len(data) > max_bytes:
        raise ValueError(f"file {path.name!r} exceeds maximum size ({max_bytes} bytes)")
    return data


def parse_fontset_file(path: Path, *, allow_loopback: bool = False) -> Fontset:
    """Read, bound-check, and validate a local `.fontset.yml` or `.fontset.json` file."""

    raw = read_bounded_file_bytes(path, FONTSET_MAX_BYTES)
    return parse_fontset_text(raw.decode("utf-8-sig"), allow_loopback=allow_loopback)


def compile_fontset_schema(*, check_only: bool = False) -> CompileResult:
    """Compile the Draft 2020-12 JSON Schema for `metabrowser.fonts:Fontset/v1`."""

    return compile_model(
        Fontset,
        SCHEMA_PATH,
        contract_id=FONTSET_CONTRACT_ID,
        check_only=check_only,
    )


@cache
def fontset_schema_sha256() -> str:
    """Return the canonical SHA-256 hex digest of the `Fontset/v1` SoftSchema contract."""

    if SCHEMA_PATH.is_file():
        parsed = parse_yaml_text(SCHEMA_PATH.read_text(encoding="utf-8"))
        if isinstance(parsed, dict):
            x_meta = parsed.get("x-softschema")
            if isinstance(x_meta, dict):
                digest = x_meta.get("schema_sha256")
                if isinstance(digest, str) and SHA256_HEX_RE.fullmatch(digest) is not None:
                    return digest
    compiled_sha = compile_fontset_schema(check_only=True).schema_sha256
    if not isinstance(compiled_sha, str) or SHA256_HEX_RE.fullmatch(compiled_sha) is None:
        raise ValueError("compiled Fontset/v1 schema did not produce a valid schema_sha256")
    return compiled_sha
