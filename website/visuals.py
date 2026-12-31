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
            # start strip, showcase, or example cards keep the chrome's ink, hover, and focus rules.
            block = f":root :is(.mb-site-header, .mb-showcase, .mb-start, .mb-example-card) {{\n{block}\n}}"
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
    result.update(_glyphs(sdk, "destinationGlyphs", ("github", "arrowRight")))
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
