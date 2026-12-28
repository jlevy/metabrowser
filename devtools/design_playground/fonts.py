"""Declarative font shortlists, presets, measured metrics, and token bounds for the playground."""

from __future__ import annotations

from typing import Literal, NotRequired, TypedDict

type FontSource = Literal["bundled", "system", "google", "cdn"]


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


class FontOption(TypedDict):
    """One selectable typeface in a role's shortlist."""

    id: str
    label: str
    stack: str
    source: FontSource
    probe: str
    google_css: str | None
    variable_weight: bool
    note: str
    faces: NotRequired[list[FontFaceSpec]]
    metrics: NotRequired[FontMetrics]
    popular: NotRequired[bool]
    license: NotRequired[str]


class PresetSpec(TypedDict):
    """A one-click combination of UI Sans, Document Serif, and Monospace choices."""

    id: str
    label: str
    sans: str
    serif: str
    mono: str


class WeightControlSpec(TypedDict):
    """A numeric per-class font-weight slider."""

    id: str
    label: str
    css_var: str
    default: int
    min: int
    max: int
    step: int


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
    scales: list[ScaleControlSpec]


SYSTEM_SANS_STACK = (
    '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif'
)
SYSTEM_SERIF_STACK = 'ui-serif, "New York", Georgia, "Times New Roman", serif'
PLATFORM_MONO_STACK = (
    'ui-monospace, "SF Mono", "SFMono-Regular", Menlo, Monaco, Consolas, '
    '"Liberation Mono", "DejaVu Sans Mono", monospace'
)

_FONTSOURCE_CDN = "https://cdn.jsdelivr.net/fontsource/fonts"


def _fs_vf(slug: str, weight: str) -> list[FontFaceSpec]:
    return [
        {
            "url": f"{_FONTSOURCE_CDN}/{slug}:vf@latest/latin-wght-normal.woff2",
            "weight": weight,
            "style": "normal",
            "format": "woff2",
        }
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
        "label": "Clean — Source Sans 3 (bundled)",
        "stack": f'"Source Sans 3 Variable", {SYSTEM_SANS_STACK}',
        "source": "bundled",
        "probe": "Source Sans 3 Variable",
        "google_css": None,
        "variable_weight": True,
        "note": "Metabrowser Clean bundled variable UI sans (200–900).",
    },
    {
        "id": "system-sans",
        "label": "System Sans (-apple-system)",
        "stack": SYSTEM_SANS_STACK,
        "source": "system",
        "probe": "-apple-system",
        "google_css": None,
        "variable_weight": True,
        "note": "Platform UI sans (SF Pro on macOS, Segoe UI on Windows).",
    },
    {
        "id": "inter",
        "label": "Inter (Google Fonts)",
        "stack": f'"Inter", {SYSTEM_SANS_STACK}',
        "source": "google",
        "probe": "Inter",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Inter:ital,opsz,wght@0,14..32,"
            "300..800;1,14..32,300..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Variable UI grotesque with optical sizing (300–800).",
    },
    {
        "id": "ibm-plex-sans",
        "label": "IBM Plex Sans (Google Fonts)",
        "stack": f'"IBM Plex Sans", {SYSTEM_SANS_STACK}',
        "source": "google",
        "probe": "IBM Plex Sans",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:ital,wght@0,300;0,400;0,500;"
            "0,600;0,700;1,400;1,600&display=swap"
        ),
        "variable_weight": False,
        "note": "Technical grotesque; static weights 300–700.",
    },
    {
        "id": "public-sans",
        "label": "Public Sans (Google Fonts)",
        "stack": f'"Public Sans", {SYSTEM_SANS_STACK}',
        "source": "google",
        "probe": "Public Sans",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Public+Sans:ital,wght@0,300..800;"
            "1,300..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Neutral variable sans (300–800).",
    },
    {
        "id": "geist",
        "label": "Geist (Google Fonts)",
        "stack": f'"Geist", {SYSTEM_SANS_STACK}',
        "source": "google",
        "probe": "Geist",
        "google_css": "https://fonts.googleapis.com/css2?family=Geist:wght@300..800&display=swap",
        "variable_weight": True,
        "note": "Developer-focused variable grotesque (300–800).",
    },
    {
        "id": "plus-jakarta-sans",
        "label": "Plus Jakarta Sans (Google Fonts)",
        "stack": f'"Plus Jakarta Sans", {SYSTEM_SANS_STACK}',
        "source": "google",
        "probe": "Plus Jakarta Sans",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:ital,wght@0,300..800;"
            "1,400..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Geometric variable sans (300–800).",
    },
]

SERIF_OPTIONS: list[FontOption] = [
    {
        "id": "pt-serif",
        "label": "Clean — PT Serif (bundled)",
        "stack": f'"PT Serif", {SYSTEM_SERIF_STACK}',
        "source": "bundled",
        "probe": "PT Serif",
        "google_css": None,
        "variable_weight": False,
        "note": "Bundled KPress reading serif (400 / 700).",
    },
    {
        "id": "system-serif",
        "label": "System Serif (New York / Georgia)",
        "stack": SYSTEM_SERIF_STACK,
        "source": "system",
        "probe": "Georgia",
        "google_css": None,
        "variable_weight": False,
        "note": "Platform reading serif.",
    },
    {
        "id": "source-serif-4",
        "label": "Source Serif 4 (Google Fonts)",
        "stack": f'"Source Serif 4", {SYSTEM_SERIF_STACK}',
        "source": "google",
        "probe": "Source Serif 4",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Source+Serif+4:ital,opsz,wght@0,8..60,"
            "300..800;1,8..60,400..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Adobe variable serif with optical sizing (300–800).",
    },
    {
        "id": "newsreader",
        "label": "Newsreader (Google Fonts)",
        "stack": f'"Newsreader", {SYSTEM_SERIF_STACK}',
        "source": "google",
        "probe": "Newsreader",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Newsreader:ital,opsz,wght@0,6..72,"
            "300..800;1,6..72,400..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Editorial variable serif with optical sizing (300–800).",
    },
    {
        "id": "ibm-plex-serif",
        "label": "IBM Plex Serif (Google Fonts)",
        "stack": f'"IBM Plex Serif", {SYSTEM_SERIF_STACK}',
        "source": "google",
        "probe": "IBM Plex Serif",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=IBM+Plex+Serif:ital,wght@0,300;0,400;0,500;"
            "0,600;0,700;1,400;1,600&display=swap"
        ),
        "variable_weight": False,
        "note": "Technical serif; static weights 300–700.",
    },
    {
        "id": "literata",
        "label": "Literata (Google Fonts)",
        "stack": f'"Literata", {SYSTEM_SERIF_STACK}',
        "source": "google",
        "probe": "Literata",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Literata:ital,opsz,wght@0,7..72,"
            "300..800;1,7..72,400..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Long-form reading variable serif (300–800).",
    },
    {
        "id": "charter",
        "label": "Charter (macOS local / Georgia fallback)",
        "stack": f'"Charter", "Bitstream Charter", {SYSTEM_SERIF_STACK}',
        "source": "system",
        "probe": "Charter",
        "google_css": None,
        "variable_weight": False,
        "note": "Local system serif on macOS; falls back to Georgia elsewhere.",
    },
]

MONO_OPTIONS: list[FontOption] = [
    {
        "id": "platform-mono",
        "label": "Platform Mono (SF Mono / Menlo / Consolas)",
        "stack": PLATFORM_MONO_STACK,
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
        "label": "Planetaire Mono Text (KPress bundled)",
        "stack": f'"Planetaire Mono Text", {PLATFORM_MONO_STACK}',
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
        "source": "cdn",
        "probe": "Source Code Pro PG",
        "google_css": None,
        "faces": _fs_vf("source-code-pro", "200 900"),
        "variable_weight": True,
        "popular": True,
        "license": "OFL-1.1",
        "metrics": {"advance": 0.6, "cap": 0.656, "xHeight": 0.486},
        "note": "Adobe source family; neutral coding face (variable 200–900).",
    },
    {
        "id": "google-sans-code",
        "label": "Google Sans Code (Fontsource VF)",
        "stack": f'"Google Sans Code PG", {PLATFORM_MONO_STACK}',
        "source": "cdn",
        "probe": "Google Sans Code PG",
        "google_css": None,
        "faces": _fs_vf("google-sans-code", "300 800"),
        "variable_weight": True,
        "popular": True,
        "license": "OFL-1.1",
        "metrics": {"advance": 0.6, "cap": 0.716, "xHeight": 0.524},
        "note": "Google developer-docs variable code face (300–800).",
    },
    {
        "id": "jetbrains-mono",
        "label": "JetBrains Mono (Fontsource VF)",
        "stack": f'"JetBrains Mono PG", {PLATFORM_MONO_STACK}',
        "source": "cdn",
        "probe": "JetBrains Mono PG",
        "google_css": None,
        "faces": _fs_vf("jetbrains-mono", "100 800"),
        "variable_weight": True,
        "popular": True,
        "license": "OFL-1.1",
        "metrics": {"advance": 0.6, "cap": 0.73, "xHeight": 0.55},
        "note": "Tall x-height IDE variable face (100–800).",
    },
    {
        "id": "geist-mono",
        "label": "Geist Mono (Fontsource VF)",
        "stack": f'"Geist Mono PG", {PLATFORM_MONO_STACK}',
        "source": "cdn",
        "probe": "Geist Mono PG",
        "google_css": None,
        "faces": _fs_vf("geist-mono", "100 900"),
        "variable_weight": True,
        "popular": True,
        "license": "OFL-1.1",
        "metrics": {"advance": 0.6, "cap": 0.71, "xHeight": 0.53},
        "note": "Crisp developer UI variable face (100–900).",
    },
    {
        "id": "ibm-plex-mono",
        "label": "IBM Plex Mono (Fontsource)",
        "stack": f'"IBM Plex Mono PG", {PLATFORM_MONO_STACK}',
        "source": "cdn",
        "probe": "IBM Plex Mono PG",
        "google_css": None,
        "faces": _fs_static("ibm-plex-mono", (400, 500, 600, 700)),
        "variable_weight": False,
        "popular": True,
        "license": "OFL-1.1",
        "metrics": {"advance": 0.6, "cap": 0.698, "xHeight": 0.516},
        "note": "IBM Plex technical mono (400–700).",
    },
    {
        "id": "fira-code",
        "label": "Fira Code (Fontsource VF)",
        "stack": f'"Fira Code PG", {PLATFORM_MONO_STACK}',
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
        "id": "hack",
        "label": "Hack (jsDelivr)",
        "stack": f'"Hack PG", {PLATFORM_MONO_STACK}',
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
        ],
        "variable_weight": False,
        "popular": False,
        "license": "MIT + Bitstream Vera",
        "metrics": {"advance": 0.602, "cap": 0.729, "xHeight": 0.547},
        "note": "Source-code workhorse derived from DejaVu / Bitstream Vera (400/700).",
    },
    {
        "id": "cascadia-code",
        "label": "Cascadia Code (Fontsource VF)",
        "stack": f'"Cascadia Code PG", {PLATFORM_MONO_STACK}',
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
        "id": "clean-default",
        "label": "Clean (current)",
        "sans": "source-sans-3",
        "serif": "pt-serif",
        "mono": "platform-mono",
    },
    {
        "id": "system",
        "label": "System",
        "sans": "system-sans",
        "serif": "system-serif",
        "mono": "platform-mono",
    },
    {
        "id": "clean-google-sans-code",
        "label": "Clean + Google Sans Code",
        "sans": "source-sans-3",
        "serif": "pt-serif",
        "mono": "google-sans-code",
    },
    {
        "id": "clean-source-code-pro",
        "label": "Clean + Source Code Pro",
        "sans": "source-sans-3",
        "serif": "pt-serif",
        "mono": "source-code-pro",
    },
    {
        "id": "clean-commit-mono",
        "label": "Clean + Commit Mono",
        "sans": "source-sans-3",
        "serif": "pt-serif",
        "mono": "commit-mono",
    },
    {
        "id": "clean-geist-mono",
        "label": "Clean + Geist Mono",
        "sans": "source-sans-3",
        "serif": "pt-serif",
        "mono": "geist-mono",
    },
    {
        "id": "clean-planetaire",
        "label": "Clean + Planetaire",
        "sans": "source-sans-3",
        "serif": "pt-serif",
        "mono": "planetaire-mono",
    },
]

WEIGHT_CONTROLS: list[WeightControlSpec] = [
    {
        "id": "uiNormal",
        "label": "UI Normal",
        "css_var": "--weight-normal",
        "default": 400,
        "min": 300,
        "max": 600,
        "step": 10,
    },
    {
        "id": "uiMedium",
        "label": "UI Medium",
        "css_var": "--weight-medium",
        "default": 500,
        "min": 350,
        "max": 700,
        "step": 10,
    },
    {
        "id": "uiBold",
        "label": "UI Bold",
        "css_var": "--weight-bold",
        "default": 600,
        "min": 500,
        "max": 800,
        "step": 10,
    },
    {
        "id": "proseBody",
        "label": "Prose Body",
        "css_var": "--pg-prose-body-weight",
        "default": 400,
        "min": 300,
        "max": 600,
        "step": 10,
    },
    {
        "id": "proseHeading",
        "label": "Prose Headings",
        "css_var": "--pg-prose-heading-weight",
        "default": 400,
        "min": 300,
        "max": 800,
        "step": 10,
    },
    {
        "id": "monoBody",
        "label": "Mono Body",
        "css_var": "--pg-mono-body-weight",
        "default": 400,
        "min": 300,
        "max": 600,
        "step": 10,
    },
    {
        "id": "monoBold",
        "label": "Mono Bold",
        "css_var": "--pg-mono-bold-weight",
        "default": 600,
        "min": 500,
        "max": 800,
        "step": 10,
    },
]

SCALE_CONTROLS: list[ScaleControlSpec] = [
    {
        "id": "inlineCodeScale",
        "label": "Inline Code Scale",
        "css_var": "--pg-inline-code-scale",
        "unit": "em",
        "default": 0.92,
        "min": 0.75,
        "max": 1.10,
        "step": 0.01,
    },
    {
        "id": "codeBlockScale",
        "label": "Prose Code-Block Scale",
        "css_var": "--pg-code-block-scale",
        "unit": "em",
        "default": 0.86,
        "min": 0.75,
        "max": 1.05,
        "step": 0.01,
    },
    {
        "id": "monoBlockPx",
        "label": "Mono Block Size",
        "css_var": "--mono-block-font-size",
        "unit": "px",
        "default": 12.0,
        "min": 10.5,
        "max": 16.0,
        "step": 0.5,
    },
    {
        "id": "docBodyPx",
        "label": "Doc Body Size",
        "css_var": "--pg-doc-body-size",
        "unit": "px",
        "default": 15.0,
        "min": 13.0,
        "max": 18.0,
        "step": 0.5,
    },
    {
        "id": "scrollbarWidth",
        "label": "Scrollbar Width",
        "css_var": "--scrollbar-width",
        "unit": "px",
        "default": 7.0,
        "min": 4.0,
        "max": 12.0,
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
        "scales": SCALE_CONTROLS,
    }
