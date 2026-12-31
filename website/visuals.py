"""Extract the website's shared tokens and SVGs from the trusted app sources."""

import re
from pathlib import Path
from urllib.parse import unquote

_COLORS = ("bg", "text", "border", "link", "code-bg", "muted", "sidebar-bg")
_SHARED = (
    "tab-active-color",
    "tab-active-border-width",
    "ui-small-font-size",
    "label-caps-scale",
    "weight-bold",
    "label-letter-spacing",
    "label-font-weight",
    "label-font-size",
    "file-tab-padding-x",
    "section-bar-height",
)


def _one(pattern: str, source: str, name: str) -> str:
    matches = re.findall(pattern, source, re.MULTILINE)
    if len(matches) != 1:
        raise ValueError(f"Expected one {name}, found {len(matches)}")
    return matches[0]


def theme(package: Path) -> str:
    """Load before the compiled Public fontset, which overrides the base font metrics."""
    css = (package / "static/styles.css").read_text(encoding="utf-8")
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
    light = "\n".join(re.findall(r"^:root\s*\{([^{}]*)\}", css, re.MULTILINE))
    dark = _one(r'^\[data-theme="dark"\]\s*\{([^{}]*)\}', css, "dark theme")

    def token(block: str, name: str) -> str:
        return _one(rf"^\s*--{name}:\s*([^;]+);", block, f"--{name}").strip()

    lines = [":root {", "  color-scheme: light dark;"]
    for name in _COLORS:
        lines.append(f"  --{name}: light-dark({token(light, name)}, {token(dark, name)});")
    for name in _SHARED:
        lines.append(f"  --{name}: {token(light, name)};")
    return "\n".join([*lines, "}", ""])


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
    result = _glyphs(registry, "ICONS", ("copy", "doc"))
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
