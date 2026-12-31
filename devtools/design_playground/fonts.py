"""Declarative font shortlists, presets, measured metrics, and token bounds for the playground."""

from __future__ import annotations

from typing import Literal, NotRequired, TypedDict

from devtools.design_playground.profiles import FONT_PROFILES, FontProfile

type FontSource = Literal["bundled", "system", "google", "cdn"]
type FontRole = Literal["sans", "serif", "mono"]


class FontFaceSpec(TypedDict):
    """One direct ``@font-face`` source installed on demand in the browser."""

    url: str
    weight: str | int
    style: NotRequired[str]
    format: NotRequired[str]


class FontMetrics(TypedDict):
    """Measured em-relative glyph ratios (roman 400) for metric normalization."""

    advance: float
    cap: float
    xHeight: float


class FontGlyphOverrideOption(TypedDict):
    """Curated ``unicode-range`` glyph override (e.g., clean tabular numerals)."""

    family: str
    unicode_range: str
    size_adjust: NotRequired[str]
    stretch: NotRequired[str]
    feature_settings: NotRequired[str]
    google_css: NotRequired[str]
    subsets: NotRequired[list[str]]
    faces: NotRequired[list[FontFaceSpec]]


class FontOption(TypedDict):
    """One selectable typeface in a role's shortlist."""

    id: str
    label: str
    stack: str
    fallback: str
    source: FontSource
    probe: str
    google_css: str | None
    export_google_css: NotRequired[str]
    variable_weight: bool
    note: str
    faces: NotRequired[list[FontFaceSpec]]
    overrides: NotRequired[list[FontGlyphOverrideOption]]
    metrics: NotRequired[FontMetrics]
    popular: NotRequired[bool]
    license: NotRequired[str]
    stretch: NotRequired[str]
    variation: NotRequired[str]
    feature_settings: NotRequired[str]
    story_features: NotRequired[dict[str, str]]


class PresetSpec(TypedDict):
    """A full fontset preset (faces plus optional weight, scale, heading, and feature overrides)."""

    id: str
    label: str
    sans: str
    serif: str
    mono: str
    weights: NotRequired[dict[str, int]]
    scales: NotRequired[dict[str, float]]
    headings: NotRequired[dict[str, dict[str, str | float | None]]]
    numerals: NotRequired[Literal["tabular", "proportional"]]
    ligatures: NotRequired[Literal["on", "off"]]
    monoFeatures: NotRequired[str]


class WeightControlSpec(TypedDict):
    """A numeric per-class font-weight slider."""

    id: str
    role: FontRole
    label: str
    css_var: str
    default: int
    min: int
    max: int
    step: int


class HeadingLayerSpec(TypedDict):
    """Declarative KPress defaults for one document heading level (H1–H6)."""

    level: Literal["h1", "h2", "h3", "h4", "h5", "h6"]
    label: str
    default_face: Literal["prose", "sans"]
    default_size: float
    linked_weight: str
    default_style: Literal["auto", "normal", "italic"]
    default_caps: Literal["normal", "small-caps", "all-small-caps", "uppercase"]
    default_tracking: float


class ScaleControlSpec(TypedDict):
    """A numeric scale or pixel slider."""

    id: str
    label: str
    css_var: str
    unit: str
    default: float
    min: float
    max: float
    step: float


class PlaygroundCatalog(TypedDict):
    """Full font and tuning metadata serialized to the playground client."""

    sans: list[FontOption]
    serif: list[FontOption]
    mono: list[FontOption]
    presets: list[PresetSpec]
    weights: list[WeightControlSpec]
    headings: list[HeadingLayerSpec]
    scales: list[ScaleControlSpec]
    profiles: dict[str, FontProfile]


SYSTEM_SANS_STACK = (
    '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif'
)
KPRESS_SANS_FALLBACK = (
    '"Source Sans 3 Variable", system-ui, -apple-system, BlinkMacSystemFont, '
    '"Segoe UI", Roboto, sans-serif'
)
SYSTEM_SERIF_STACK = 'ui-serif, "New York", Georgia, "Times New Roman", serif'
KPRESS_SERIF_FALLBACK = '"PT Serif", ui-serif, Georgia, "Times New Roman", serif'
PLATFORM_MONO_STACK = (
    'ui-monospace, "SF Mono", "SFMono-Regular", Menlo, Monaco, Consolas, '
    '"Liberation Mono", "DejaVu Sans Mono", monospace'
)

_FONTSOURCE_CDN = "https://cdn.jsdelivr.net/fontsource/fonts"
_NOTO_SANS_CSS = "https://fonts.googleapis.com/css2?family=Noto+Sans:ital,wght@0,200..900;1,300..800&display=swap"
_ARIMO_CSS = (
    "https://fonts.googleapis.com/css2?family=Arimo:ital,wght@0,400..700;1,400..700&display=swap"
)
_RADIO_CANADA_CSS = "https://fonts.googleapis.com/css2?family=Radio+Canada:ital,wght@0,300..700;1,300..700&display=swap"


def _numeral_override(
    family: str,
    google_css: str,
    unicode_range: str,
    size_adjust: str,
) -> list[FontGlyphOverrideOption]:
    return [
        {
            "family": family,
            "unicode_range": unicode_range,
            "size_adjust": size_adjust,
            "google_css": google_css,
            "subsets": ["latin"],
        }
    ]


def _fs_vf(slug: str, weight: str) -> list[FontFaceSpec]:
    return [
        {
            "url": f"{_FONTSOURCE_CDN}/{slug}:vf@latest/latin-wght-normal.woff2",
            "weight": weight,
            "style": "normal",
            "format": "woff2",
        }
    ]


def _fs_vf_pair(slug: str, weight: str) -> list[FontFaceSpec]:
    return [
        {
            "url": f"{_FONTSOURCE_CDN}/{slug}:vf@latest/latin-wght-normal.woff2",
            "weight": weight,
            "style": "normal",
            "format": "woff2",
        },
        {
            "url": f"{_FONTSOURCE_CDN}/{slug}:vf@latest/latin-wght-italic.woff2",
            "weight": weight,
            "style": "italic",
            "format": "woff2",
        },
    ]


def _fs_static(slug: str, weights: tuple[int, ...] = (400, 700)) -> list[FontFaceSpec]:
    return [
        {
            "url": f"{_FONTSOURCE_CDN}/{slug}@latest/latin-{w}-normal.woff2",
            "weight": w,
            "style": "normal",
            "format": "woff2",
        }
        for w in weights
    ]


SANS_OPTIONS: list[FontOption] = [
    {
        "id": "source-sans-3",
        "label": "Source Sans 3 (VF)",
        "stack": f'"Source Sans 3 Variable", {SYSTEM_SANS_STACK}',
        "fallback": KPRESS_SANS_FALLBACK,
        "source": "bundled",
        "probe": "Source Sans 3 Variable",
        "google_css": None,
        "export_google_css": (
            "https://fonts.googleapis.com/css2?family=Source+Sans+3:ital,wght@0,200..900;"
            "1,200..900&display=swap"
        ),
        "variable_weight": True,
        "note": "Adobe humanist variable UI sans (200–900); bundled locally and used in the KPress fontset.",
    },
    {
        "id": "system-sans",
        "label": "System Sans (-apple-system)",
        "stack": SYSTEM_SANS_STACK,
        "fallback": SYSTEM_SANS_STACK,
        "source": "system",
        "probe": "-apple-system",
        "google_css": None,
        "variable_weight": True,
        "note": "Platform UI sans (SF Pro on macOS, Segoe UI on Windows).",
    },
    {
        "id": "inter",
        "label": "Inter (VF opsz)",
        "stack": f'"Inter", {SYSTEM_SANS_STACK}',
        "fallback": SYSTEM_SANS_STACK,
        "source": "google",
        "probe": "Inter",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Inter:ital,opsz,wght@0,14..32,"
            "300..800;1,14..32,300..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Variable UI grotesque with optical sizing (opsz 14–32, wght 300–800).",
    },
    {
        "id": "ibm-plex-sans",
        "label": "IBM Plex Sans (VF)",
        "stack": f'"IBM Plex Sans", {SYSTEM_SANS_STACK}',
        "fallback": SYSTEM_SANS_STACK,
        "source": "google",
        "probe": "IBM Plex Sans",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:ital,wght@0,100..700;"
            "1,100..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Technical grotesque variable family (100–700); pairs with Plex Serif/Mono.",
    },
    {
        "id": "mona-sans",
        "label": "Mona Sans (VF)",
        "stack": f'"Mona Sans", {SYSTEM_SANS_STACK}',
        "fallback": SYSTEM_SANS_STACK,
        "source": "google",
        "probe": "Mona Sans",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Mona+Sans:ital,wght@0,200..900;"
            "1,200..900&display=swap"
        ),
        "variable_weight": True,
        "note": "GitHub's neo-grotesque variable UI sans (200–900).",
    },
    {
        "id": "google-sans-flex",
        "label": "Google Sans Flex (VF opsz)",
        "stack": f'"Google Sans Flex", {SYSTEM_SANS_STACK}',
        "fallback": SYSTEM_SANS_STACK,
        "source": "google",
        "probe": "Google Sans Flex",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Google+Sans+Flex:opsz,wght@6..144,"
            "100..900&display=swap"
        ),
        "overrides": _numeral_override(
            "Noto Sans", _NOTO_SANS_CSS, "U+0030-0039, U+002C, U+002E", "100.3%"
        ),
        "variable_weight": True,
        "note": (
            "Open-source Google Sans variable family (opsz 6–144, wght 100–900); "
            "curated Noto Sans numeral override tightens its wide digits & half-cell comma."
        ),
    },
    {
        "id": "instrument-sans",
        "label": "Instrument Sans (VF)",
        "stack": f'"Instrument Sans", {SYSTEM_SANS_STACK}',
        "fallback": SYSTEM_SANS_STACK,
        "source": "google",
        "probe": "Instrument Sans",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Instrument+Sans:ital,wght@0,400..700;"
            "1,400..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Crisp contemporary neo-grotesque with restrained humanist warmth (400–700).",
    },
    {
        "id": "schibsted-grotesk",
        "label": "Schibsted Grotesk (VF)",
        "stack": f'"Schibsted Grotesk", {SYSTEM_SANS_STACK}',
        "fallback": SYSTEM_SANS_STACK,
        "source": "google",
        "probe": "Schibsted Grotesk",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Schibsted+Grotesk:ital,wght@0,400..900;"
            "1,400..800&display=swap"
        ),
        "overrides": _numeral_override(
            "Noto Sans",
            _NOTO_SANS_CSS,
            "U+0030-0039, U+002C, U+002E, U+003A, U+003B",
            "98.5%",
        ),
        "variable_weight": True,
        "note": (
            "Sharp Nordic editorial/UI grotesque (400–900); curated Noto Sans numeral/punct "
            "override fixes its full-cell 0.635em tabular , . : ; glyphs without a slashed 0."
        ),
    },
    {
        "id": "geist",
        "label": "Geist (VF)",
        "stack": f'"Geist", {SYSTEM_SANS_STACK}',
        "fallback": SYSTEM_SANS_STACK,
        "source": "google",
        "probe": "Geist",
        "google_css": "https://fonts.googleapis.com/css2?family=Geist:wght@300..800&display=swap",
        "variable_weight": True,
        "note": "Developer-focused variable grotesque (300–800).",
    },
    {
        "id": "public-sans",
        "label": "Public Sans (VF)",
        "stack": f'"Public Sans", {SYSTEM_SANS_STACK}',
        "fallback": SYSTEM_SANS_STACK,
        "source": "google",
        "probe": "Public Sans",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Public+Sans:ital,wght@0,300..800;"
            "1,300..700&display=swap"
        ),
        "overrides": _numeral_override("Arimo", _ARIMO_CSS, "U+0030-0039", "105.1%"),
        "variable_weight": True,
        "note": (
            "Neutral USWDS variable neo-grotesque (300–800); curated Arimo numeral "
            "override tightens its 0.700em tabular digits with matched neo-grotesque stems "
            "and an unslashed 0."
        ),
    },
    {
        "id": "dm-sans",
        "label": "DM Sans (VF opsz)",
        "stack": f'"DM Sans", {SYSTEM_SANS_STACK}',
        "fallback": SYSTEM_SANS_STACK,
        "source": "google",
        "probe": "DM Sans",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=DM+Sans:ital,opsz,wght@0,9..40,"
            "200..900;1,9..40,200..800&display=swap"
        ),
        "overrides": _numeral_override("Noto Sans", _NOTO_SANS_CSS, "U+0030-0039", "98.0%"),
        "variable_weight": True,
        "note": (
            "Colophon Foundry geometric-humanist VF (opsz 9–40, wght 200–900); "
            "curated Noto Sans numeral override supplies uniform unslashed tabular digits."
        ),
    },
    {
        "id": "roboto-flex",
        "label": "Roboto Flex (VF opsz)",
        "stack": f'"Roboto Flex", {SYSTEM_SANS_STACK}',
        "fallback": SYSTEM_SANS_STACK,
        "source": "google",
        "probe": "Roboto Flex",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Roboto+Flex:opsz,wght@8..144,"
            "200..900&display=swap"
        ),
        "variable_weight": True,
        "note": "Font Bureau flagship optical-size grotesque VF (opsz 8–144, wght 200–900).",
    },
    {
        "id": "golos-text",
        "label": "Golos Text (VF)",
        "stack": f'"Golos Text", {SYSTEM_SANS_STACK}',
        "fallback": SYSTEM_SANS_STACK,
        "source": "google",
        "probe": "Golos Text",
        "google_css": "https://fonts.googleapis.com/css2?family=Golos+Text:wght@400..900&display=swap",
        "overrides": _numeral_override("Noto Sans", _NOTO_SANS_CSS, "U+0030-0039", "98.0%"),
        "variable_weight": True,
        "note": (
            "Paratype (same foundry as PT Serif) clean digital UI VF (400–900); "
            "curated Noto Sans numeral override evens out its uneven tnum widths."
        ),
    },
    {
        "id": "red-hat-text",
        "label": "Red Hat Text (VF)",
        "stack": f'"Red Hat Text", {SYSTEM_SANS_STACK}',
        "fallback": SYSTEM_SANS_STACK,
        "source": "google",
        "probe": "Red Hat Text",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Red+Hat+Text:ital,wght@0,300..700;"
            "1,300..700&display=swap"
        ),
        "variable_weight": True,
        "note": "MCKL technical geometric-humanist built for developer docs and UI (300–700).",
    },
    {
        "id": "atkinson-hyperlegible-next",
        "label": "Atkinson Hyperlegible Next (VF)",
        "stack": f'"Atkinson Hyperlegible Next", {SYSTEM_SANS_STACK}',
        "fallback": SYSTEM_SANS_STACK,
        "source": "google",
        "probe": "Atkinson Hyperlegible Next",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Atkinson+Hyperlegible+Next:ital,wght@0,200..800;"
            "1,200..800&display=swap"
        ),
        "overrides": _numeral_override("Radio Canada", _RADIO_CANADA_CSS, "U+0030-0039", "96.8%"),
        "variable_weight": True,
        "note": (
            "Braille Institute variable humanist sans (200–800); curated Radio Canada "
            "numeral override replaces its reverse-slashed 0 with wide hyperlegible ovals "
            "and matched 12° true italic."
        ),
    },
    {
        "id": "onest",
        "label": "Onest (VF)",
        "stack": f'"Onest", {SYSTEM_SANS_STACK}',
        "fallback": SYSTEM_SANS_STACK,
        "source": "google",
        "probe": "Onest",
        "google_css": "https://fonts.googleapis.com/css2?family=Onest:wght@200..900&display=swap",
        "overrides": _numeral_override("Noto Sans", _NOTO_SANS_CSS, "U+0030-0039", "99.0%"),
        "variable_weight": True,
        "note": (
            "Calm utilitarian sans for interfaces and technical text (200–900); "
            "curated Noto Sans numeral override tightens its wide 0.672em tabular digits."
        ),
    },
    {
        "id": "figtree",
        "label": "Figtree (VF)",
        "stack": f'"Figtree", {SYSTEM_SANS_STACK}',
        "fallback": SYSTEM_SANS_STACK,
        "source": "google",
        "probe": "Figtree",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Figtree:ital,wght@0,300..900;"
            "1,300..800&display=swap"
        ),
        "variable_weight": True,
        "note": "Clean, subtly warmer geometric-humanist UI alternative to Inter (300–900).",
    },
    {
        "id": "manrope",
        "label": "Manrope (VF)",
        "stack": f'"Manrope", {SYSTEM_SANS_STACK}',
        "fallback": SYSTEM_SANS_STACK,
        "source": "google",
        "probe": "Manrope",
        "google_css": "https://fonts.googleapis.com/css2?family=Manrope:wght@200..800&display=swap",
        "variable_weight": True,
        "note": "Semi-condensed modern sans with crisp tabular-feel numerals (200–800).",
    },
    {
        "id": "hanken-grotesk",
        "label": "Hanken Grotesk (VF)",
        "stack": f'"Hanken Grotesk", {SYSTEM_SANS_STACK}',
        "fallback": SYSTEM_SANS_STACK,
        "source": "google",
        "probe": "Hanken Grotesk",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Hanken+Grotesk:ital,wght@0,200..900;"
            "1,300..800&display=swap"
        ),
        "variable_weight": True,
        "note": "Compact neo-grotesque that holds up cleanly in narrow nav rails and badges (200–900).",
    },
    {
        "id": "rethink-sans",
        "label": "Rethink Sans (VF)",
        "stack": f'"Rethink Sans", {SYSTEM_SANS_STACK}',
        "fallback": SYSTEM_SANS_STACK,
        "source": "google",
        "probe": "Rethink Sans",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Rethink+Sans:ital,wght@0,400..800;"
            "1,400..800&display=swap"
        ),
        "variable_weight": True,
        "note": "Contemporary grotesque blending Swiss restraint with humanist warmth (400–800).",
    },
    {
        "id": "noto-sans",
        "label": "Noto Sans (VF)",
        "stack": f'"Noto Sans", {SYSTEM_SANS_STACK}',
        "fallback": SYSTEM_SANS_STACK,
        "source": "google",
        "probe": "Noto Sans",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Noto+Sans:ital,wght@0,200..900;"
            "1,300..800&display=swap"
        ),
        "variable_weight": True,
        "note": "Neutral humanist workhorse close in structure to Source Sans 3 (200–900).",
    },
    {
        "id": "nunito-sans",
        "label": "Nunito Sans (VF opsz)",
        "stack": f'"Nunito Sans", {SYSTEM_SANS_STACK}',
        "fallback": SYSTEM_SANS_STACK,
        "source": "google",
        "probe": "Nunito Sans",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Nunito+Sans:ital,opsz,wght@0,6..12,"
            "200..900;1,6..12,300..800&display=swap"
        ),
        "variable_weight": True,
        "note": "Warm, open humanist sans with text optical sizing (opsz 6–12, wght 200–900).",
    },
    {
        "id": "plus-jakarta-sans",
        "label": "Plus Jakarta Sans (VF)",
        "stack": f'"Plus Jakarta Sans", {SYSTEM_SANS_STACK}',
        "fallback": SYSTEM_SANS_STACK,
        "source": "google",
        "probe": "Plus Jakarta Sans",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:ital,wght@0,300..800;"
            "1,400..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Clean geometric variable sans (300–800).",
    },
    {
        "id": "pt-sans",
        "label": "PT Sans (static 400/700)",
        "stack": f'"PT Sans", {SYSTEM_SANS_STACK}',
        "fallback": SYSTEM_SANS_STACK,
        "source": "google",
        "probe": "PT Sans",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=PT+Sans:ital,wght@0,400;0,700;"
            "1,400;1,700&display=swap"
        ),
        "variable_weight": False,
        "note": "Paratype's exact humanist companion to PT Serif (static 400/700).",
    },
    {
        "id": "fira-sans",
        "label": "Fira Sans (static 300–700)",
        "stack": f'"Fira Sans", {SYSTEM_SANS_STACK}',
        "fallback": SYSTEM_SANS_STACK,
        "source": "google",
        "probe": "Fira Sans",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Fira+Sans:ital,wght@0,300;0,400;0,500;"
            "0,600;0,700;1,400;1,600&display=swap"
        ),
        "variable_weight": False,
        "note": "Erik Spiekermann / Carrois humanist UI classic; sibling of Fira Code.",
    },
    {
        "id": "space-grotesk",
        "label": "Space Grotesk (VF)",
        "stack": f'"Space Grotesk", {SYSTEM_SANS_STACK}',
        "fallback": SYSTEM_SANS_STACK,
        "source": "google",
        "probe": "Space Grotesk",
        "google_css": "https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@300..700&display=swap",
        "variable_weight": True,
        "note": "Colophon Foundry technical-editorial wildcard with crisp quirks (300–700).",
    },
    {
        "id": "arimo",
        "label": "Arimo (VF)",
        "stack": f'"Arimo", {SYSTEM_SANS_STACK}',
        "fallback": SYSTEM_SANS_STACK,
        "source": "google",
        "probe": "Arimo",
        "google_css": _ARIMO_CSS,
        "variable_weight": True,
        "note": (
            "Steve Matteson's classic neo-grotesque variable sans (400–700, true 12° italic); "
            "clean default tabular digits with zero bold shift (used as Public's 0–9 donor)."
        ),
    },
    {
        "id": "radio-canada",
        "label": "Radio Canada (VF)",
        "stack": f'"Radio Canada", {SYSTEM_SANS_STACK}',
        "fallback": SYSTEM_SANS_STACK,
        "source": "google",
        "probe": "Radio Canada",
        "google_css": _RADIO_CANADA_CSS,
        "variable_weight": True,
        "note": (
            "High-legibility humanist UI variable sans by Coppers & Brasses for CBC "
            "(300–700, true 12° italic); wide unslashed tabular numerals (Hyperlegible's 0–9 donor)."
        ),
    },
    {
        "id": "bricolage-grotesque",
        "label": "Bricolage Grotesque (VF opsz)",
        "stack": f'"Bricolage Grotesque", {SYSTEM_SANS_STACK}',
        "fallback": SYSTEM_SANS_STACK,
        "source": "google",
        "probe": "Bricolage Grotesque",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,"
            "200..800&display=swap"
        ),
        "variable_weight": True,
        "note": "Expressive French humanist grotesque wildcard (opsz 12–96, wght 200–800).",
    },
]

SERIF_OPTIONS: list[FontOption] = [
    {
        "id": "pt-serif",
        "label": "PT Serif (static 400/700)",
        "stack": f'"PT Serif", {SYSTEM_SERIF_STACK}',
        "fallback": KPRESS_SERIF_FALLBACK,
        "source": "bundled",
        "probe": "PT Serif",
        "google_css": None,
        "export_google_css": (
            "https://fonts.googleapis.com/css2?family=PT+Serif:ital,wght@0,400;0,700;"
            "1,400;1,700&display=swap"
        ),
        "variable_weight": False,
        "note": "Crisp transitional-humanist serif (400 / 700); bundled locally and used in the KPress fontset.",
    },
    {
        "id": "system-serif",
        "label": "System Serif (New York / Georgia)",
        "stack": SYSTEM_SERIF_STACK,
        "fallback": SYSTEM_SERIF_STACK,
        "source": "system",
        "probe": "Georgia",
        "google_css": None,
        "variable_weight": False,
        "note": "Platform reading serif (New York on macOS, Georgia fallback).",
    },
    {
        "id": "literata",
        "label": "Literata (VF opsz)",
        "stack": f'"Literata", {SYSTEM_SERIF_STACK}',
        "fallback": SYSTEM_SERIF_STACK,
        "source": "google",
        "probe": "Literata",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Literata:ital,opsz,wght@0,7..72,"
            "300..800;1,7..72,400..700&display=swap"
        ),
        "variable_weight": True,
        "note": "TypeTogether digital book VF (opsz 7–72, wght 300–800); generous x-height.",
    },
    {
        "id": "ibm-plex-serif",
        "label": "IBM Plex Serif (static 300–700)",
        "stack": f'"IBM Plex Serif", {SYSTEM_SERIF_STACK}',
        "fallback": SYSTEM_SERIF_STACK,
        "source": "google",
        "probe": "IBM Plex Serif",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=IBM+Plex+Serif:ital,wght@0,300;0,400;0,500;"
            "0,600;0,700;1,400;1,600&display=swap"
        ),
        "variable_weight": False,
        "note": "Contemporary technical transitional serif engineered to pair with Plex Sans/Mono.",
    },
    {
        "id": "source-serif-4",
        "label": "Source Serif 4 (VF opsz)",
        "stack": f'"Source Serif 4", {SYSTEM_SERIF_STACK}',
        "fallback": SYSTEM_SERIF_STACK,
        "source": "google",
        "probe": "Source Serif 4",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Source+Serif+4:ital,opsz,wght@0,8..60,"
            "300..800;1,8..60,400..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Adobe companion to Source Sans 3 (opsz 8–60, wght 300–800).",
    },
    {
        "id": "roboto-serif",
        "label": "Roboto Serif (VF opsz)",
        "stack": f'"Roboto Serif", {SYSTEM_SERIF_STACK}',
        "fallback": SYSTEM_SERIF_STACK,
        "source": "google",
        "probe": "Roboto Serif",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Roboto+Serif:ital,opsz,wght@0,8..144,"
            "300..800;1,8..144,300..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Commercial Type screen-first technical VF (opsz 8–144, wght 300–800).",
    },
    {
        "id": "spectral",
        "label": "Spectral (static 300–700)",
        "stack": f'"Spectral", {SYSTEM_SERIF_STACK}',
        "fallback": SYSTEM_SERIF_STACK,
        "source": "google",
        "probe": "Spectral",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Spectral:ital,wght@0,300;0,400;0,500;"
            "0,600;0,700;1,400;1,600&display=swap"
        ),
        "variable_weight": False,
        "note": "Production Type screen-first editorial serif built for dense digital documents.",
    },
    {
        "id": "stix-two-text",
        "label": "STIX Two Text (VF)",
        "stack": f'"STIX Two Text", {SYSTEM_SERIF_STACK}',
        "fallback": SYSTEM_SERIF_STACK,
        "source": "google",
        "probe": "STIX Two Text",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=STIX+Two+Text:ital,wght@0,400..700;"
            "1,400..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Tiro Typeworks scientific/technical publishing standard (wght 400–700).",
    },
    {
        "id": "newsreader",
        "label": "Newsreader (VF opsz)",
        "stack": f'"Newsreader", {SYSTEM_SERIF_STACK}',
        "fallback": SYSTEM_SERIF_STACK,
        "source": "google",
        "probe": "Newsreader",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Newsreader:ital,opsz,wght@0,6..72,"
            "300..800;1,6..72,400..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Production Type crisp editorial serif (opsz 6–72, wght 300–800).",
    },
    {
        "id": "piazzolla",
        "label": "Piazzolla (VF opsz)",
        "stack": f'"Piazzolla", {SYSTEM_SERIF_STACK}',
        "fallback": SYSTEM_SERIF_STACK,
        "source": "google",
        "probe": "Piazzolla",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Piazzolla:ital,opsz,wght@0,8..30,"
            "300..800;1,8..30,300..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Distinctive, space-efficient editorial VF tuned for text opsz 8–30.",
    },
    {
        "id": "merriweather",
        "label": "Merriweather (VF opsz)",
        "stack": f'"Merriweather", {SYSTEM_SERIF_STACK}',
        "fallback": SYSTEM_SERIF_STACK,
        "source": "google",
        "probe": "Merriweather",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Merriweather:ital,opsz,wght@0,18..144,"
            "300..900;1,18..144,300..900&display=swap"
        ),
        "variable_weight": True,
        "note": "Sturdy screen-reading workhorse with tall x-height (opsz 18–144, wght 300–900).",
    },
    {
        "id": "bitter",
        "label": "Bitter (VF)",
        "stack": f'"Bitter", {SYSTEM_SERIF_STACK}',
        "fallback": SYSTEM_SERIF_STACK,
        "source": "google",
        "probe": "Bitter",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Bitter:ital,wght@0,300..800;"
            "1,300..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Contemporary low-contrast slab serif for screen text; pairs cleanly with code.",
    },
    {
        "id": "gelasio",
        "label": "Gelasio (VF)",
        "stack": f'"Gelasio", {SYSTEM_SERIF_STACK}',
        "fallback": SYSTEM_SERIF_STACK,
        "source": "google",
        "probe": "Gelasio",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Gelasio:ital,wght@0,400..700;"
            "1,400..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Sturdy Georgia-proportioned screen serif (wght 400–700).",
    },
    {
        "id": "noto-serif",
        "label": "Noto Serif (VF)",
        "stack": f'"Noto Serif", {SYSTEM_SERIF_STACK}',
        "fallback": SYSTEM_SERIF_STACK,
        "source": "google",
        "probe": "Noto Serif",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Noto+Serif:ital,wght@0,300..800;"
            "1,300..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Clean neutral transitional workhorse with broad glyph coverage (300–800).",
    },
    {
        "id": "domine",
        "label": "Domine (VF)",
        "stack": f'"Domine", {SYSTEM_SERIF_STACK}',
        "fallback": SYSTEM_SERIF_STACK,
        "source": "google",
        "probe": "Domine",
        "google_css": "https://fonts.googleapis.com/css2?family=Domine:wght@400..700&display=swap",
        "variable_weight": True,
        "note": "Sturdy web-body transitional/slab serif built for 14–16px reading (400–700).",
    },
    {
        "id": "faustina",
        "label": "Faustina (VF)",
        "stack": f'"Faustina", {SYSTEM_SERIF_STACK}',
        "fallback": SYSTEM_SERIF_STACK,
        "source": "google",
        "probe": "Faustina",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Faustina:ital,wght@0,300..800;"
            "1,300..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Crisp contemporary editorial serif with open counters (300–800).",
    },
    {
        "id": "lora",
        "label": "Lora (VF)",
        "stack": f'"Lora", {SYSTEM_SERIF_STACK}',
        "fallback": SYSTEM_SERIF_STACK,
        "source": "google",
        "probe": "Lora",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Lora:ital,wght@0,400..700;"
            "1,400..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Balanced contemporary serif with brushed curves (wght 400–700).",
    },
    {
        "id": "vollkorn",
        "label": "Vollkorn (VF)",
        "stack": f'"Vollkorn", {SYSTEM_SERIF_STACK}',
        "fallback": SYSTEM_SERIF_STACK,
        "source": "google",
        "probe": "Vollkorn",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Vollkorn:ital,wght@0,400..900;"
            "1,400..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Sturdy, darker-color daily book serif with warm character (400–900).",
    },
    {
        "id": "brygada-1918",
        "label": "Brygada 1918 (VF)",
        "stack": f'"Brygada 1918", {SYSTEM_SERIF_STACK}',
        "fallback": SYSTEM_SERIF_STACK,
        "source": "google",
        "probe": "Brygada 1918",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Brygada+1918:ital,wght@0,400..700;"
            "1,400..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Distinctive, sharp early-20th-century editorial revival (400–700).",
    },
    {
        "id": "petrona",
        "label": "Petrona (VF)",
        "stack": f'"Petrona", {SYSTEM_SERIF_STACK}',
        "fallback": SYSTEM_SERIF_STACK,
        "source": "google",
        "probe": "Petrona",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Petrona:ital,wght@0,300..800;"
            "1,300..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Subtle asymmetric humanist screen serif with understated personality (300–800).",
    },
    {
        "id": "crimson-pro",
        "label": "Crimson Pro (VF)",
        "stack": f'"Crimson Pro", {SYSTEM_SERIF_STACK}',
        "fallback": SYSTEM_SERIF_STACK,
        "source": "google",
        "probe": "Crimson Pro",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Crimson+Pro:ital,wght@0,300..800;"
            "1,300..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Refined Garalde scholarly/book serif with classic proportions (300–800).",
    },
    {
        "id": "alegreya",
        "label": "Alegreya (VF)",
        "stack": f'"Alegreya", {SYSTEM_SERIF_STACK}',
        "fallback": SYSTEM_SERIF_STACK,
        "source": "google",
        "probe": "Alegreya",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Alegreya:ital,wght@0,400..800;"
            "1,400..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Dynamic humanist literary serif with crisp calligraphic italics (400–800).",
    },
    {
        "id": "eb-garamond",
        "label": "EB Garamond (VF)",
        "stack": f'"EB Garamond", {SYSTEM_SERIF_STACK}',
        "fallback": SYSTEM_SERIF_STACK,
        "source": "google",
        "probe": "EB Garamond",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=EB+Garamond:ital,wght@0,400..800;"
            "1,400..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Classical Garamond benchmark (400–800).",
    },
    {
        "id": "fraunces",
        "label": "Fraunces (VF opsz)",
        "stack": f'"Fraunces", {SYSTEM_SERIF_STACK}',
        "fallback": SYSTEM_SERIF_STACK,
        "source": "google",
        "probe": "Fraunces",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Fraunces:ital,opsz,wght@0,9..144,"
            "300..800;1,9..144,300..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Expressive soft-serif wildcard with optical size (opsz 9–144, wght 300–800).",
    },
    {
        "id": "charter",
        "label": "Charter (macOS local / Georgia fallback)",
        "stack": f'"Charter", "Bitstream Charter", {SYSTEM_SERIF_STACK}',
        "fallback": f'"Charter", "Bitstream Charter", {SYSTEM_SERIF_STACK}',
        "source": "system",
        "probe": "Charter",
        "google_css": None,
        "variable_weight": False,
        "note": "Matthew Carter's Bitstream Charter (local on macOS; Georgia fallback).",
    },
    {
        "id": "manuale",
        "label": "Manuale (VF)",
        "stack": f'"Manuale", {SYSTEM_SERIF_STACK}',
        "fallback": SYSTEM_SERIF_STACK,
        "source": "google",
        "probe": "Manuale",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Manuale:ital,wght@0,300..800;"
            "1,300..800&display=swap"
        ),
        "variable_weight": True,
        "note": "Omnibus-Type sturdy neutral screen-editorial serif with calm true italic (300–800).",
    },
    {
        "id": "libre-baskerville",
        "label": "Libre Baskerville (VF)",
        "stack": f'"Libre Baskerville", {SYSTEM_SERIF_STACK}',
        "fallback": SYSTEM_SERIF_STACK,
        "source": "google",
        "probe": "Libre Baskerville",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Libre+Baskerville:ital,wght@0,400..700;"
            "1,400..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Classic American Transitional serif with generous screen x-height and true italic (400–700).",
    },
    {
        "id": "baskervville",
        "label": "Baskervville (VF)",
        "stack": f'"Baskervville", {SYSTEM_SERIF_STACK}',
        "fallback": SYSTEM_SERIF_STACK,
        "source": "google",
        "probe": "Baskervville",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Baskervville:ital,wght@0,400..700;"
            "1,400..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Crisp French Transitional revival with high-contrast forms and sharp italic (400–700).",
    },
    {
        "id": "libertinus-serif",
        "label": "Libertinus Serif (400–700)",
        "stack": f'"Libertinus Serif", {SYSTEM_SERIF_STACK}',
        "fallback": SYSTEM_SERIF_STACK,
        "source": "google",
        "probe": "Libertinus Serif",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Libertinus+Serif:ital,wght@0,400;0,600;"
            "0,700;1,400;1,600;1,700&display=swap"
        ),
        "variable_weight": False,
        "note": "Authoritative open-source Linux Libertine successor; calm technical/academic italic (400/600/700).",
    },
    {
        "id": "charis-sil",
        "label": "Charis SIL (400 / 700)",
        "stack": f'"Charis SIL", {SYSTEM_SERIF_STACK}',
        "fallback": SYSTEM_SERIF_STACK,
        "source": "google",
        "probe": "Charis SIL",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Charis+SIL:ital,wght@0,400;0,700;"
            "1,400;1,700&display=swap"
        ),
        "variable_weight": False,
        "note": "SIL extended Charter workhorse with crisp utilitarian proportions and calm italic (400/700).",
    },
]

MONO_OPTIONS: list[FontOption] = [
    {
        "id": "platform-mono",
        "label": "Platform Mono (SF Mono / Menlo / Consolas)",
        "stack": PLATFORM_MONO_STACK,
        "fallback": PLATFORM_MONO_STACK,
        "source": "system",
        "probe": "SF Mono",
        "google_css": None,
        "variable_weight": False,
        "popular": True,
        "license": "System",
        "note": "Current Metabrowser --app-mono stack.",
    },
    {
        "id": "planetaire-mono",
        "label": "Planetaire Mono Text (bundled)",
        "stack": f'"Planetaire Mono Text", {PLATFORM_MONO_STACK}',
        "fallback": PLATFORM_MONO_STACK,
        "source": "bundled",
        "probe": "Planetaire Mono Text",
        "google_css": None,
        "variable_weight": False,
        "popular": True,
        "license": "OFL-1.1",
        "metrics": {"advance": 0.602, "cap": 0.76, "xHeight": 0.56},
        "note": "Bundled in KPress (B612 letters, Hack punctuation, dotted zero).",
    },
    {
        "id": "source-code-pro",
        "label": "Source Code Pro (Fontsource VF)",
        "stack": f'"Source Code Pro PG", {PLATFORM_MONO_STACK}',
        "fallback": PLATFORM_MONO_STACK,
        "source": "cdn",
        "probe": "Source Code Pro PG",
        "google_css": None,
        "faces": _fs_vf_pair("source-code-pro", "200 900"),
        "variable_weight": True,
        "popular": True,
        "license": "OFL-1.1",
        "metrics": {"advance": 0.6, "cap": 0.656, "xHeight": 0.486},
        "note": "Adobe source family; neutral coding face with true italic (variable 200–900).",
    },
    {
        "id": "google-sans-code",
        "label": "Google Sans Code (Google VF)",
        "stack": f'"Google Sans Code", {PLATFORM_MONO_STACK}',
        "fallback": PLATFORM_MONO_STACK,
        "source": "google",
        "probe": "Google Sans Code",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Google+Sans+Code:ital,wght@"
            "0,300..800;1,300..800&display=swap"
        ),
        "story_features": {"g1": '"ss01" 1', "g2": ""},
        "variable_weight": True,
        "popular": True,
        "license": "OFL-1.1",
        "metrics": {"advance": 0.6, "cap": 0.716, "xHeight": 0.524},
        "note": (
            "Google developer VF with true italic, slashed 0, native 2-story g, "
            "and OpenType ss01 1-story g (300–800)."
        ),
    },
    {
        "id": "jetbrains-mono",
        "label": "JetBrains Mono (Fontsource VF)",
        "stack": f'"JetBrains Mono PG", {PLATFORM_MONO_STACK}',
        "fallback": PLATFORM_MONO_STACK,
        "source": "cdn",
        "probe": "JetBrains Mono PG",
        "google_css": None,
        "faces": _fs_vf_pair("jetbrains-mono", "100 800"),
        "variable_weight": True,
        "popular": True,
        "license": "OFL-1.1",
        "metrics": {"advance": 0.6, "cap": 0.73, "xHeight": 0.55},
        "note": "Tall x-height IDE variable face with true italic (100–800).",
    },
    {
        "id": "geist-mono",
        "label": "Geist Mono (Fontsource VF)",
        "stack": f'"Geist Mono PG", {PLATFORM_MONO_STACK}',
        "fallback": PLATFORM_MONO_STACK,
        "source": "cdn",
        "probe": "Geist Mono PG",
        "google_css": None,
        "faces": _fs_vf_pair("geist-mono", "100 900"),
        "variable_weight": True,
        "popular": True,
        "license": "OFL-1.1",
        "metrics": {"advance": 0.6, "cap": 0.71, "xHeight": 0.53},
        "note": "Crisp developer UI variable face with true italic (100–900).",
    },
    {
        "id": "ibm-plex-mono",
        "label": "IBM Plex Mono (400–700)",
        "stack": f'"IBM Plex Mono", {PLATFORM_MONO_STACK}',
        "fallback": PLATFORM_MONO_STACK,
        "source": "google",
        "probe": "IBM Plex Mono",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:ital,wght@0,400;0,500;0,600;0,700;"
            "1,400;1,600&display=swap"
        ),
        "variable_weight": False,
        "popular": True,
        "license": "OFL-1.1",
        "metrics": {"advance": 0.6, "cap": 0.698, "xHeight": 0.516},
        "note": "IBM Plex technical mono (400–700) with true italic (9.0°).",
    },
    {
        "id": "fira-code",
        "label": "Fira Code (Fontsource VF)",
        "stack": f'"Fira Code PG", {PLATFORM_MONO_STACK}',
        "fallback": PLATFORM_MONO_STACK,
        "source": "cdn",
        "probe": "Fira Code PG",
        "google_css": None,
        "faces": _fs_vf("fira-code", "300 700"),
        "variable_weight": True,
        "popular": True,
        "license": "OFL-1.1",
        "metrics": {"advance": 0.6, "cap": 0.688, "xHeight": 0.526},
        "note": "Fira lineage with optional programming ligatures (300–700).",
    },
    {
        "id": "commit-mono",
        "label": "Commit Mono (Fontsource)",
        "stack": f'"Commit Mono PG", {PLATFORM_MONO_STACK}',
        "fallback": PLATFORM_MONO_STACK,
        "source": "cdn",
        "probe": "Commit Mono PG",
        "google_css": None,
        "faces": _fs_static("commit-mono", (400, 700)),
        "variable_weight": False,
        "popular": True,
        "license": "OFL-1.1",
        "metrics": {"advance": 0.6, "cap": 0.7, "xHeight": 0.54},
        "note": "Neutral anonymous-style coding face with smart kerning (400/700).",
    },
    {
        "id": "noto-sans-mono",
        "label": "Noto Sans Mono (Fontsource VF)",
        "stack": f'"Noto Sans Mono PG", {PLATFORM_MONO_STACK}',
        "fallback": PLATFORM_MONO_STACK,
        "source": "cdn",
        "probe": "Noto Sans Mono PG",
        "google_css": None,
        "faces": _fs_vf("noto-sans-mono", "100 900"),
        "variable_weight": True,
        "popular": True,
        "license": "OFL-1.1",
        "metrics": {"advance": 0.6, "cap": 0.714, "xHeight": 0.536},
        "note": "Noto family humanist variable mono; Droid/Vera lineage close to Hack (100–900).",
    },
    {
        "id": "inconsolata-wide",
        "label": "Inconsolata Wide (wdth 115% VF)",
        "stack": f'"Inconsolata", {PLATFORM_MONO_STACK}',
        "fallback": PLATFORM_MONO_STACK,
        "source": "google",
        "probe": "Inconsolata",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Inconsolata:wdth,wght@50..200,"
            "200..900&display=swap"
        ),
        "stretch": "115%",
        "variation": '"wdth" 115',
        "variable_weight": True,
        "popular": True,
        "license": "OFL-1.1",
        "metrics": {"advance": 0.56, "cap": 0.623, "xHeight": 0.457},
        "note": "Raph Levien's humanist mono opened via its variable wdth axis to 115% (0.56em advance, 200–900).",
    },
    {
        "id": "ubuntu-sans-mono",
        "label": "Ubuntu Sans Mono (Fontsource VF)",
        "stack": f'"Ubuntu Sans Mono PG", {PLATFORM_MONO_STACK}',
        "fallback": PLATFORM_MONO_STACK,
        "source": "cdn",
        "probe": "Ubuntu Sans Mono PG",
        "google_css": None,
        "faces": _fs_vf_pair("ubuntu-sans-mono", "400 700"),
        "variable_weight": True,
        "popular": True,
        "license": "Ubuntu-Font-1.0",
        "metrics": {"advance": 0.56, "cap": 0.693, "xHeight": 0.518},
        "note": "Dalton Maag humanist open-aperture variable mono with true italic (400–700).",
    },
    {
        "id": "red-hat-mono",
        "label": "Red Hat Mono (Fontsource VF)",
        "stack": f'"Red Hat Mono PG", {PLATFORM_MONO_STACK}',
        "fallback": PLATFORM_MONO_STACK,
        "source": "cdn",
        "probe": "Red Hat Mono PG",
        "google_css": None,
        "faces": _fs_vf_pair("red-hat-mono", "300 700"),
        "variable_weight": True,
        "popular": True,
        "license": "OFL-1.1",
        "metrics": {"advance": 0.6, "cap": 0.7, "xHeight": 0.488},
        "note": "Open-aperture technical-humanist VF companion to Red Hat Text, with true italic (300–700).",
    },
    {
        "id": "m-plus-code-latin",
        "label": "M PLUS Code Latin (wdth 112% VF)",
        "stack": f'"M PLUS Code Latin", {PLATFORM_MONO_STACK}',
        "fallback": PLATFORM_MONO_STACK,
        "source": "google",
        "probe": "M PLUS Code Latin",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=M+PLUS+Code+Latin:wdth,wght@100..125,"
            "100..700&display=swap"
        ),
        "stretch": "112%",
        "variation": '"wdth" 112',
        "variable_weight": True,
        "popular": False,
        "license": "OFL-1.1",
        "metrics": {"advance": 0.548, "cap": 0.73, "xHeight": 0.52},
        "note": "Rounded humanist coding VF opened to wdth 112% (0.55em advance, 100–700).",
    },
    {
        "id": "hack",
        "label": "Hack (jsDelivr)",
        "stack": f'"Hack PG", {PLATFORM_MONO_STACK}',
        "fallback": PLATFORM_MONO_STACK,
        "source": "cdn",
        "probe": "Hack PG",
        "google_css": None,
        "faces": [
            {
                "url": "https://cdn.jsdelivr.net/npm/hack-font@3/build/web/fonts/hack-regular-subset.woff2",
                "weight": 400,
                "style": "normal",
                "format": "woff2",
            },
            {
                "url": "https://cdn.jsdelivr.net/npm/hack-font@3/build/web/fonts/hack-bold-subset.woff2",
                "weight": 700,
                "style": "normal",
                "format": "woff2",
            },
            {
                "url": "https://cdn.jsdelivr.net/npm/hack-font@3/build/web/fonts/hack-italic-subset.woff2",
                "weight": 400,
                "style": "italic",
                "format": "woff2",
            },
            {
                "url": "https://cdn.jsdelivr.net/npm/hack-font@3/build/web/fonts/hack-bolditalic-subset.woff2",
                "weight": 700,
                "style": "italic",
                "format": "woff2",
            },
        ],
        "variable_weight": False,
        "popular": True,
        "license": "MIT + Bitstream Vera",
        "metrics": {"advance": 0.602, "cap": 0.729, "xHeight": 0.547},
        "note": "Source-code workhorse derived from DejaVu / Bitstream Vera (400/700).",
    },
    {
        "id": "cascadia-code",
        "label": "Cascadia Code (Fontsource VF)",
        "stack": f'"Cascadia Code PG", {PLATFORM_MONO_STACK}',
        "fallback": PLATFORM_MONO_STACK,
        "source": "cdn",
        "probe": "Cascadia Code PG",
        "google_css": None,
        "faces": _fs_vf("cascadia-code", "200 700"),
        "variable_weight": True,
        "popular": False,
        "license": "OFL-1.1",
        "metrics": {"advance": 0.586, "cap": 0.693, "xHeight": 0.518},
        "note": "Windows Terminal & Visual Studio variable face (200–700).",
    },
    {
        "id": "monaspace-neon",
        "label": "Monaspace Neon (Fontsource)",
        "stack": f'"Monaspace Neon PG", {PLATFORM_MONO_STACK}',
        "fallback": PLATFORM_MONO_STACK,
        "source": "cdn",
        "probe": "Monaspace Neon PG",
        "google_css": None,
        "faces": _fs_static("monaspace-neon", (400, 500, 600, 700)),
        "variable_weight": False,
        "popular": False,
        "license": "OFL-1.1",
        "metrics": {"advance": 0.62, "cap": 0.73, "xHeight": 0.514},
        "note": "GitHub Next neo-grotesque texture-healing family (400–700).",
    },
    {
        "id": "roboto-mono",
        "label": "Roboto Mono (Fontsource VF)",
        "stack": f'"Roboto Mono PG", {PLATFORM_MONO_STACK}',
        "fallback": PLATFORM_MONO_STACK,
        "source": "cdn",
        "probe": "Roboto Mono PG",
        "google_css": None,
        "faces": _fs_vf("roboto-mono", "100 700"),
        "variable_weight": True,
        "popular": False,
        "license": "Apache-2.0 / OFL",
        "metrics": {"advance": 0.6, "cap": 0.711, "xHeight": 0.528},
        "note": "Android/Google monospace baseline (variable 100–700).",
    },
    {
        "id": "intel-one-mono",
        "label": "Intel One Mono (Fontsource)",
        "stack": f'"Intel One Mono PG", {PLATFORM_MONO_STACK}',
        "fallback": PLATFORM_MONO_STACK,
        "source": "cdn",
        "probe": "Intel One Mono PG",
        "google_css": None,
        "faces": _fs_static("intel-one-mono", (400, 500, 600, 700)),
        "variable_weight": False,
        "popular": False,
        "license": "OFL-1.1",
        "metrics": {"advance": 0.614, "cap": 0.655, "xHeight": 0.465},
        "note": "Low-vision-informed expressive developer face (400–700).",
    },
    {
        "id": "atkinson-hyperlegible-mono",
        "label": "Atkinson Hyperlegible Mono (Fontsource VF)",
        "stack": f'"Atkinson Hyperlegible Mono PG", {PLATFORM_MONO_STACK}',
        "fallback": PLATFORM_MONO_STACK,
        "source": "cdn",
        "probe": "Atkinson Hyperlegible Mono PG",
        "google_css": None,
        "faces": _fs_vf("atkinson-hyperlegible-mono", "200 800"),
        "variable_weight": True,
        "popular": False,
        "license": "OFL-1.1",
        "metrics": {"advance": 0.632, "cap": 0.668, "xHeight": 0.496},
        "note": "Accessibility-first mono designed for letterform legibility (200–800).",
    },
    {
        "id": "inconsolata",
        "label": "Inconsolata (Fontsource VF)",
        "stack": f'"Inconsolata PG", {PLATFORM_MONO_STACK}',
        "fallback": PLATFORM_MONO_STACK,
        "source": "cdn",
        "probe": "Inconsolata PG",
        "google_css": None,
        "faces": _fs_vf("inconsolata", "200 900"),
        "variable_weight": True,
        "popular": False,
        "license": "OFL-1.1",
        "metrics": {"advance": 0.5, "cap": 0.623, "xHeight": 0.457},
        "note": "Compact humanist coding classic (narrow 0.50em advance, 200–900).",
    },
    {
        "id": "iosevka",
        "label": "Iosevka (Fontsource)",
        "stack": f'"Iosevka PG", {PLATFORM_MONO_STACK}',
        "fallback": PLATFORM_MONO_STACK,
        "source": "cdn",
        "probe": "Iosevka PG",
        "google_css": None,
        "faces": _fs_static("iosevka", (400, 500, 600, 700)),
        "variable_weight": False,
        "popular": False,
        "license": "OFL-1.1",
        "metrics": {"advance": 0.5, "cap": 0.735, "xHeight": 0.52},
        "note": "Narrow high-density coding face (0.50em advance, 400–700).",
    },
    {
        "id": "pt-mono",
        "label": "PT Mono (Fontsource)",
        "stack": f'"PT Mono PG", {PLATFORM_MONO_STACK}',
        "fallback": PLATFORM_MONO_STACK,
        "source": "cdn",
        "probe": "PT Mono PG",
        "google_css": None,
        "faces": _fs_static("pt-mono", (400,)),
        "variable_weight": False,
        "popular": False,
        "license": "OFL-1.1",
        "metrics": {"advance": 0.6, "cap": 0.7, "xHeight": 0.5},
        "note": "Upright serif-companion mono from the PT family (400).",
    },
    {
        "id": "martian-mono",
        "label": "Martian Mono (Fontsource VF)",
        "stack": f'"Martian Mono PG", {PLATFORM_MONO_STACK}',
        "fallback": PLATFORM_MONO_STACK,
        "source": "cdn",
        "probe": "Martian Mono PG",
        "google_css": None,
        "faces": _fs_vf("martian-mono", "100 800"),
        "variable_weight": True,
        "popular": False,
        "license": "OFL-1.1",
        "metrics": {"advance": 0.7, "cap": 0.8, "xHeight": 0.6},
        "note": "Wide geometric variable mono (0.70em advance, 100–800).",
    },
]

PRESETS: list[PresetSpec] = [
    {
        "id": "noto-mono",
        "label": "Noto + Noto Sans Mono (Full Noto VF)",
        "sans": "noto-sans",
        "serif": "noto-serif",
        "mono": "noto-sans-mono",
        "weights": {
            "sansLight": 380,
            "uiNormal": 400,
            "uiMedium": 520,
            "uiBold": 680,
            "proseBody": 400,
            "proseHeading": 420,
            "proseBold": 650,
            "monoBody": 400,
            "monoBold": 680,
        },
    },
    {
        "id": "noto-inconsolata-wide",
        "label": "Noto + Inconsolata Wide (wdth 115% VF)",
        "sans": "noto-sans",
        "serif": "noto-serif",
        "mono": "inconsolata-wide",
        "weights": {
            "sansLight": 380,
            "uiNormal": 400,
            "uiMedium": 520,
            "uiBold": 680,
            "proseBody": 400,
            "proseHeading": 420,
            "proseBold": 650,
            "monoBody": 460,
            "monoBold": 700,
        },
    },
    {
        "id": "noto-hack",
        "label": "Noto + Hack (static 400/700)",
        "sans": "noto-sans",
        "serif": "noto-serif",
        "mono": "hack",
        "weights": {
            "sansLight": 380,
            "uiNormal": 400,
            "uiMedium": 520,
            "uiBold": 680,
            "proseBody": 400,
            "proseHeading": 420,
            "proseBold": 650,
            "monoBody": 400,
            "monoBold": 700,
        },
    },
    {
        "id": "kpress-google-sans-code",
        "label": "KPress + Google Sans Code",
        "sans": "source-sans-3",
        "serif": "pt-serif",
        "mono": "google-sans-code",
    },
    {
        "id": "kpress-source-code-pro",
        "label": "KPress + Source Code Pro",
        "sans": "source-sans-3",
        "serif": "pt-serif",
        "mono": "source-code-pro",
    },
    {
        "id": "kpress-commit-mono",
        "label": "KPress + Commit Mono",
        "sans": "source-sans-3",
        "serif": "pt-serif",
        "mono": "commit-mono",
    },
    {
        "id": "kpress-geist-mono",
        "label": "KPress + Geist Mono",
        "sans": "source-sans-3",
        "serif": "pt-serif",
        "mono": "geist-mono",
    },
    {
        "id": "kpress-planetaire",
        "label": "KPress + Planetaire",
        "sans": "source-sans-3",
        "serif": "pt-serif",
        "mono": "planetaire-mono",
    },
]

WEIGHT_CONTROLS: list[WeightControlSpec] = [
    {
        "id": "sansLight",
        "role": "sans",
        "label": "Sans Light (TOC sub)",
        "css_var": "--mb-sans-light-weight",
        "default": 410,
        "min": 200,
        "max": 600,
        "step": 10,
    },
    {
        "id": "uiNormal",
        "role": "sans",
        "label": "Sans Regular (UI · PR)",
        "css_var": "--weight-normal",
        "default": 400,
        "min": 200,
        "max": 700,
        "step": 10,
    },
    {
        "id": "uiMedium",
        "role": "sans",
        "label": "Sans Medium (Chips · TOC 1 · H3/H4)",
        "css_var": "--weight-medium",
        "default": 500,
        "min": 300,
        "max": 800,
        "step": 10,
    },
    {
        "id": "uiBold",
        "role": "sans",
        "label": "Sans Bold (Titles · Badges · Th)",
        "css_var": "--weight-bold",
        "default": 700,
        "min": 400,
        "max": 900,
        "step": 10,
    },
    {
        "id": "proseBody",
        "role": "serif",
        "label": "Prose Regular (Doc body)",
        "css_var": "--mb-prose-body-weight",
        "default": 400,
        "min": 200,
        "max": 700,
        "step": 10,
    },
    {
        "id": "proseHeading",
        "role": "serif",
        "label": "Prose Headings (H1 · H2 · H6)",
        "css_var": "--mb-prose-heading-weight",
        "default": 400,
        "min": 200,
        "max": 900,
        "step": 10,
    },
    {
        "id": "proseBold",
        "role": "serif",
        "label": "Prose Bold (Doc strong · H5)",
        "css_var": "--mb-prose-bold-weight",
        "default": 650,
        "min": 400,
        "max": 900,
        "step": 10,
    },
    {
        "id": "monoBody",
        "role": "mono",
        "label": "Mono Regular (Code · Diffs · SHA)",
        "css_var": "--mb-mono-body-weight",
        "default": 400,
        "min": 200,
        "max": 700,
        "step": 10,
    },
    {
        "id": "monoBold",
        "role": "mono",
        "label": "Mono Bold (Syntax · Bold code)",
        "css_var": "--mb-mono-bold-weight",
        "default": 600,
        "min": 400,
        "max": 900,
        "step": 10,
    },
]

HEADING_LAYERS: list[HeadingLayerSpec] = [
    {
        "level": "h1",
        "label": "H1",
        "default_face": "prose",
        "default_size": 1.68,
        "linked_weight": "proseHeading",
        "default_style": "normal",
        "default_caps": "normal",
        "default_tracking": 0.0,
    },
    {
        "level": "h2",
        "label": "H2",
        "default_face": "prose",
        "default_size": 1.38,
        "linked_weight": "proseHeading",
        "default_style": "auto",
        "default_caps": "normal",
        "default_tracking": 0.0,
    },
    {
        "level": "h3",
        "label": "H3",
        "default_face": "sans",
        "default_size": 1.18,
        "linked_weight": "uiMedium",
        "default_style": "normal",
        "default_caps": "normal",
        "default_tracking": 0.0,
    },
    {
        "level": "h4",
        "label": "H4",
        "default_face": "sans",
        "default_size": 1.08,
        "linked_weight": "uiMedium",
        "default_style": "italic",
        "default_caps": "normal",
        "default_tracking": 0.0,
    },
    {
        "level": "h5",
        "label": "H5",
        "default_face": "prose",
        "default_size": 1.00,
        "linked_weight": "proseBold",
        "default_style": "normal",
        "default_caps": "normal",
        "default_tracking": 0.0,
    },
    {
        "level": "h6",
        "label": "H6",
        "default_face": "prose",
        "default_size": 1.00,
        "linked_weight": "proseHeading",
        "default_style": "italic",
        "default_caps": "normal",
        "default_tracking": 0.0,
    },
]

SCALE_CONTROLS: list[ScaleControlSpec] = [
    {
        "id": "docBodyPx",
        "label": "Doc Body Size",
        "css_var": "--document-body-font-size",
        "unit": "px",
        "default": 15.0,
        "min": 12.0,
        "max": 22.0,
        "step": 0.5,
    },
    {
        "id": "proseLineHeight",
        "label": "Prose Line Height",
        "css_var": "--pg-prose-line-height",
        "unit": "",
        "default": 1.50,
        "min": 1.30,
        "max": 1.80,
        "step": 0.02,
    },
    {
        "id": "labelCapsScale",
        "label": "All-Caps Label Scale",
        "css_var": "--label-caps-scale",
        "unit": "",
        "default": 1.00,
        "min": 0.85,
        "max": 1.10,
        "step": 0.01,
    },
    {
        "id": "serifSizeAdjust",
        "label": "Serif size-adjust",
        "css_var": "--pg-serif-size-adjust",
        "unit": "%",
        "default": 100.0,
        "min": 88.0,
        "max": 112.0,
        "step": 0.2,
    },
    {
        "id": "monoSizeAdjust",
        "label": "Mono size-adjust",
        "css_var": "--pg-mono-size-adjust",
        "unit": "%",
        "default": 100.0,
        "min": 88.0,
        "max": 112.0,
        "step": 0.2,
    },
    {
        "id": "monoBlockPx",
        "label": "Diff & Chrome Block Size",
        "css_var": "--mono-block-font-size",
        "unit": "px",
        "default": 12.0,
        "min": 10.0,
        "max": 18.0,
        "step": 0.5,
    },
    {
        "id": "inlineCodeScale",
        "label": "Inline Code Scale",
        "css_var": "--inline-code-scale",
        "unit": "",
        "default": 0.95,
        "min": 0.75,
        "max": 1.15,
        "step": 0.005,
    },
    {
        "id": "codeBlockScale",
        "label": "Document Code Block Scale",
        "css_var": "--code-block-scale",
        "unit": "",
        "default": 0.90,
        "min": 0.75,
        "max": 1.10,
        "step": 0.005,
    },
    {
        "id": "scrollbarWidth",
        "label": "Scrollbar Width",
        "css_var": "--scrollbar-width",
        "unit": "px",
        "default": 10.0,
        "min": 4.0,
        "max": 16.0,
        "step": 1.0,
    },
]


def build_catalog() -> PlaygroundCatalog:
    """Return the complete declarative catalog for the playground UI."""

    return {
        "sans": SANS_OPTIONS,
        "serif": SERIF_OPTIONS,
        "mono": MONO_OPTIONS,
        "presets": PRESETS,
        "weights": WEIGHT_CONTROLS,
        "headings": HEADING_LAYERS,
        "scales": SCALE_CONTROLS,
        "profiles": FONT_PROFILES,
    }
