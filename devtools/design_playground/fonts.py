"""Declarative font shortlists, presets, and numeric weight/token bounds for the playground."""

from __future__ import annotations

from typing import Literal, TypedDict

type FontSource = Literal["bundled", "system", "google"]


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
        "note": "Bundled in KPress 0.3.12 (weights 400–800).",
    },
    {
        "id": "source-code-pro",
        "label": "Source Code Pro (Google Fonts)",
        "stack": f'"Source Code Pro", {PLATFORM_MONO_STACK}',
        "source": "google",
        "probe": "Source Code Pro",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Source+Code+Pro:ital,wght@0,300..800;"
            "1,400..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Neutral Adobe variable mono (300–800).",
    },
    {
        "id": "google-sans-code",
        "label": "Google Sans Code (Google Fonts)",
        "stack": f'"Google Sans Code", {PLATFORM_MONO_STACK}',
        "source": "google",
        "probe": "Google Sans Code",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Google+Sans+Code:ital,wght@0,300..800;"
            "1,400..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Variable mono used in Antigravity desktop (300–800).",
    },
    {
        "id": "commit-mono",
        "label": "Commit Mono (Google Fonts)",
        "stack": f'"Commit Mono", {PLATFORM_MONO_STACK}',
        "source": "google",
        "probe": "Commit Mono",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=Commit+Mono:ital,wght@0,400;0,700;"
            "1,400;1,700&display=swap"
        ),
        "variable_weight": False,
        "note": "Neutral anonymous-style mono; static 400/700 on Google Fonts.",
    },
    {
        "id": "ibm-plex-mono",
        "label": "IBM Plex Mono (Google Fonts)",
        "stack": f'"IBM Plex Mono", {PLATFORM_MONO_STACK}',
        "source": "google",
        "probe": "IBM Plex Mono",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:ital,wght@0,300;0,400;0,500;"
            "0,600;0,700;1,400;1,600&display=swap"
        ),
        "variable_weight": False,
        "note": "Technical mono; static weights 300–700.",
    },
    {
        "id": "geist-mono",
        "label": "Geist Mono (Google Fonts)",
        "stack": f'"Geist Mono", {PLATFORM_MONO_STACK}',
        "source": "google",
        "probe": "Geist Mono",
        "google_css": "https://fonts.googleapis.com/css2?family=Geist+Mono:wght@300..800&display=swap",
        "variable_weight": True,
        "note": "Crisp variable mono paired with Geist (300–800).",
    },
    {
        "id": "jetbrains-mono",
        "label": "JetBrains Mono (Google Fonts)",
        "stack": f'"JetBrains Mono", {PLATFORM_MONO_STACK}',
        "source": "google",
        "probe": "JetBrains Mono",
        "google_css": (
            "https://fonts.googleapis.com/css2?family=JetBrains+Mono:ital,wght@0,300..800;"
            "1,400..700&display=swap"
        ),
        "variable_weight": True,
        "note": "Tall x-height variable developer mono (300–800).",
    },
    {
        "id": "fira-code",
        "label": "Fira Code (Google Fonts)",
        "stack": f'"Fira Code", {PLATFORM_MONO_STACK}',
        "source": "google",
        "probe": "Fira Code",
        "google_css": "https://fonts.googleapis.com/css2?family=Fira+Code:wght@300..700&display=swap",
        "variable_weight": True,
        "note": "Variable mono with optional programming ligatures (300–700).",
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
        "default": 600,
        "min": 400,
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
        "default": 0.90,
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
        "default": 13.0,
        "min": 11.0,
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
