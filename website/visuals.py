"""Extract the website's shared tokens and SVGs from the trusted app sources."""

import re
from pathlib import Path
from urllib.parse import unquote


def _one(pattern: str, source: str, name: str) -> str:
    matches = re.findall(pattern, source, re.MULTILINE)
    if len(matches) != 1:
        raise ValueError(f"Expected one {name}, found {len(matches)}")
    return matches[0]


def _regions(stylesheet: Path) -> str:
    """The shell consumes these regions in place. Static pages omit the rest."""
    css = stylesheet.read_text(encoding="utf-8")
    sections = css.split("/* standalone:")
    if len(sections) == 1 or len(sections) % 2 == 0:
        raise ValueError(f"Unbalanced standalone regions in {stylesheet.name}")
    fragments: list[str] = []
    for section, closing in zip(sections[1::2], sections[2::2], strict=True):
        mode, _, block = section.partition(" */")
        if mode not in ("start", "controls") or not closing.startswith("end */"):
            raise ValueError(f"Invalid standalone region in {stylesheet.name}")
        if mode == "controls":
            # KPress prose styles all links. Controls inside the header,
            # start strip, showcase, dialogs, or example cards keep the chrome's ink, hover, and focus rules.
            block = f":root :is(.mb-site-header, .mb-showcase, .mb-start, .mb-dialog, .mb-example-card) {{\n{block}\n}}"
        fragments.append(block)
    return re.sub(r"/\*.*?\*/", "", "\n".join(fragments), flags=re.DOTALL)


def theme(package: Path) -> str:
    rules = _regions(package / "static/styles.css")
    # KPress resolves the system theme and reading-font preference before first
    # paint. Bind both attributes directly to Metabrowser's dark palette and
    # sans-prose rules so static pages stay in sync with the app.
    rules = rules.replace('[data-theme="dark"]', '[data-kpress-resolved-theme="dark"]')
    rules = rules.replace('[data-prose-font="sans"]', '[data-kpress-prose-font="sans"]')
    # In a standalone page KPress owns the document host, including the
    # desktop outline on the right and the narrow-screen drawer.
    reader = _regions(package / "builtin_plugins/markdown/markdown.css")
    reader = reader.replace(".metabrowser-markdown-document", ".kpress-page-main")
    return rules + "\n@media screen {\n" + reader + "\n}\n"


def _glyphs(source: str, table: str, names: tuple[str, ...]) -> dict[str, str]:
    body = _one(rf"^\s*(?:var|const) {table} = \{{([\s\S]*?)^\s*\}};", source, table)
    return {
        name: _one(
            rf"""^\s*{name}:\s*(?://[^\n]*\n\s*)?['"\x60](<svg [^\n]*?</svg>)['"\x60],""",
            body,
            f"{table}.{name}",
        )
        for name in names
    }


# Lucide v1.17.0 (ISC; https://lucide.dev) glyphs used by website showcase and modal controls.
# Each entry uses the exact ``SA`` stroke attributes extracted from ``static/icons.js``.
_SITE_LUCIDE_GLYPHS: dict[str, str] = {
    # Lucide `play`
    "play": (
        "<svg ${SA}>"
        '<path d="M5 5a2 2 0 0 1 3.008-1.728l11.997 6.998a2 2 0 0 1 .003 3.458l-12 7A2 2 0 0 1 5 19z"/>'
        "</svg>"
    ),
    # Lucide `pause`
    "pause": (
        "<svg ${SA}>"
        '<rect x="14" y="4" width="4" height="16" rx="1"/>'
        '<rect x="6" y="4" width="4" height="16" rx="1"/>'
        "</svg>"
    ),
    # Lucide `x`
    "x": '<svg ${SA}><path d="M18 6 6 18"/><path d="m6 6 12 12"/></svg>',
    # Lucide `film`
    "film": (
        "<svg ${SA}>"
        '<rect width="18" height="18" x="3" y="3" rx="2"/>'
        '<path d="M7 3v18"/><path d="M17 3v18"/>'
        '<path d="M3 7.5h4"/><path d="M3 12h4"/><path d="M3 16.5h4"/>'
        '<path d="M17 7.5h4"/><path d="M17 12h4"/><path d="M17 16.5h4"/>'
        "</svg>"
    ),
    # Lucide `download`
    "download": (
        "<svg ${SA}>"
        '<path d="M12 15V3"/>'
        '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>'
        '<path d="m7 10 5 5 5-5"/>'
        "</svg>"
    ),
    # Lucide `arrow-right` (internal cross-page navigation)
    "arrow_right": '<svg ${SA}><path d="M5 12h14"/><path d="m12 5 7 7-7 7"/></svg>',
    # Lucide `arrow-down` (same-page downward section jump)
    "arrow_down": '<svg ${SA}><path d="M12 5v14"/><path d="m19 12-7 7-7-7"/></svg>',
    # Lucide `arrow-up-right` (external link off metabrowser.dev)
    "arrow_up_right": '<svg ${SA}><path d="M7 7h10v10"/><path d="M7 17 17 7"/></svg>',
}


def icons(package: Path) -> dict[str, str]:
    """Read SVG literals in the registry and SDK without executing JavaScript."""
    registry = (package / "static/icons.js").read_text(encoding="utf-8")
    sdk = (package / "static/plugin-sdk-views.js").read_text(encoding="utf-8")
    stroke = _one(r"^\s*var S =\s*'([^']+)';", registry, "S")
    attrs = _one(r"^\s*var SA = \x60([^\x60]+)\x60;", registry, "SA")
    attrs = attrs.replace("${S}", stroke)
    result = _glyphs(
        registry,
        "ICONS",
        ("copy", "gear", "sun", "moon", "monitor", "serif", "sans", "list"),
    )
    result.update(_glyphs(sdk, "destinationGlyphs", ("github",)))
    result.update(_SITE_LUCIDE_GLYPHS)
    css = (package / "static/styles.css").read_text(encoding="utf-8")
    mask = _one(
        r'^\.mb-image-fallback::before\s*\{[^}]*?url\("data:image/svg\+xml,([^"]+)"\)',
        css,
        "Lucide image mask",
    )
    result["image"] = unquote(mask).replace("stroke='#000'", "stroke='currentColor'")
    for name, svg in result.items():
        svg = svg.replace("${SA}", attrs).replace("${S}", stroke)
        if "${" in svg:
            raise ValueError(f"Unexpected interpolation in {name}")
        if "aria-hidden=" not in svg:
            svg = svg.replace("<svg ", '<svg aria-hidden="true" ', 1)
        result[name] = svg
    return result


def notices(package: Path) -> str:
    """Preserve the MIT and ISC notices beside the SDK destination glyphs."""
    sdk = (package / "static/plugin-sdk-views.js").read_text(encoding="utf-8")
    blocks: list[str] = []
    for license_name in ("MIT", "ISC"):
        text = _one(
            rf"^\s*\* ({license_name} License\n\s*\* Copyright [\s\S]*?)\n\s*\*/",
            sdk,
            f"{license_name} notice",
        )
        blocks.append(re.sub(r"^\s*\* ", "", text, flags=re.MULTILINE))
    return "\n\n".join(blocks) + "\n"
