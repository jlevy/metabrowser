"""Deterministic CSS compiler turning a validated :class:`Fontset` + manifest into CSS.

:func:`compile_fontset_base_css` compiles host-neutral `@font-face` rules (supporting both
HTTP blob URLs and inline `data:font/woff2;base64,...` data URIs via `face_src_fn`) plus
shared design-system CSS custom properties (`--font-sans`, `--font-serif`,
`--kpress-host-font-serif`, `--font-mono`, nine-rung weights, optical metrics, and
monospace `font-size-adjust`).

:func:`compile_fontset_css` wraps :func:`compile_fontset_base_css` with Metabrowser's
shell selectors, sidebar `font-display: optional` aliases, KPress prose/heading bindings,
and KaTeX math text composites. Every token value comes from validated Pydantic fields —
never raw user CSS.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final, Literal

from metabrowser.fonts.schema import (
    FontMetricsSpec,
    FontRoleName,
    Fontset,
    FontsetManifest,
    FontSizesSpec,
    FontWeightsSpec,
    HeadingCaps,
    HeadingLayerSpec,
    HeadingLevelName,
    ResolvedFontFace,
)

type FontDisplay = Literal["auto", "block", "swap", "fallback", "optional"]
type FaceSrcFn = Callable[[ResolvedFontFace], str]

_ALLOWED_FONT_DISPLAY: Final[frozenset[str]] = frozenset(
    {"auto", "block", "swap", "fallback", "optional"}
)
_UNSAFE_CSS_URL_CHARS: Final[tuple[str, ...]] = ('"', "'", "(", ")", "{", "}", ";", "\\", "<", ">")
_UNSAFE_SELECTOR_TOKENS: Final[tuple[str, ...]] = ("{", "}", ";", "/*", "*/", "\\", "@", "<", ">")
_DATA_WOFF2_URL_RE: Final[re.Pattern[str]] = re.compile(
    r"^data:font/woff2;base64,[A-Za-z0-9+/]+={0,2}$"
)
_URL_SCHEME_RE: Final[re.Pattern[str]] = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*):")
_FAMILY_TAG_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9 _.,/+-]*$")

# Bundled KPress offline faces and their measured baseline tokens, used whenever a
# `delivery: cached` fontset has not yet been pulled (`manifest is None`) so first-run
# offline rendering stays zero-CLS and optically matched to the face actually painted.
_OFFLINE_BUNDLED_SANS: Final[str] = '"Source Sans 3 Variable"'
_OFFLINE_BUNDLED_SERIF: Final[str] = '"PT Serif"'
_OFFLINE_BUNDLED_SIDEBAR: Final[str] = '"Metabrowser Sidebar Sans", var(--app-sans-system)'
_OFFLINE_BUNDLED_METRICS: Final[FontMetricsSpec] = FontMetricsSpec(
    sans_ex_height=0.486,
    sans_char_advance=0.430,
    serif_char_advance=0.459,
)
_OFFLINE_BUNDLED_SIZES: Final[FontSizesSpec] = FontSizesSpec()
_OFFLINE_BUNDLED_WEIGHTS: Final[FontWeightsSpec] = FontWeightsSpec(mono_bold=600)

_CAPS_STYLES: Final[dict[HeadingCaps, tuple[str, str, str, str | None]]] = {
    "normal": ("none", "normal", "normal", None),
    "small-caps": ("none", "small-caps", '"smcp" 1', "0.025em"),
    "all-small-caps": ("none", "all-small-caps", '"c2sc" 1, "smcp" 1', "0.03em"),
    "uppercase": ("uppercase", "normal", "normal", "var(--kpress-caps-spacing, 0.021em)"),
}

_HEADING_DEFAULT_WEIGHT_VAR: Final[dict[HeadingLevelName, str]] = {
    "h1": "var(--mb-prose-heading-weight)",
    "h2": "var(--mb-prose-heading-weight)",
    "h3": "var(--weight-medium)",
    "h4": "var(--weight-medium)",
    "h5": "var(--mb-prose-bold-weight)",
    "h6": "var(--mb-prose-heading-weight)",
}

# Match KPress's `katex-text-face.css` opt-out scope so custom math text composites
# respect every KPress opt-out (system font mode, system fontset, explicit katex text).
_KPRESS_MATH_NOT_OPT_OUT: Final[str] = (
    ':not([data-kpress-fonts="system"], [data-kpress-font-set="system"], '
    '[data-kpress-math-text="katex"], [data-kpress-fonts="system"] *, '
    '[data-kpress-font-set="system"] *, [data-kpress-math-text="katex"] *)'
)
_MATH_UPRIGHT_RANGE: Final[str] = "U+0030-0039, U+0041-005A, U+0061-007A"
_MATH_ITALIC_RANGE: Final[str] = "U+0041-005A, U+0061-007A"


def _has_control_or_html_chars(value: str) -> bool:
    return any(ord(ch) < 0x20 or ord(ch) == 0x7F or ch in "<>" for ch in value)


def _validate_css_url(url: str) -> str:
    if not url or _has_control_or_html_chars(url):
        raise ValueError("font face URL contains unsafe CSS URL characters")
    if url.startswith("//"):
        raise ValueError("font face URL contains unsafe CSS URL scheme-relative prefix")
    scheme_match = _URL_SCHEME_RE.match(url)
    if scheme_match is not None:
        scheme = scheme_match.group(1).lower()
        if scheme == "data":
            if _DATA_WOFF2_URL_RE.fullmatch(url) is None:
                raise ValueError(
                    "font face URL contains unsafe CSS URL data URI "
                    "(expected data:font/woff2;base64,...)"
                )
            return url
        if scheme not in {"http", "https"}:
            raise ValueError(f"font face URL contains unsafe CSS URL scheme: {scheme!r}")
    if any(ch.isspace() or ch in _UNSAFE_CSS_URL_CHARS for ch in url):
        raise ValueError("font face URL contains unsafe CSS URL characters")
    return url


def _validate_selector(selector: str) -> str:
    if _has_control_or_html_chars(selector):
        raise ValueError("root_selector contains unsafe CSS selector syntax")
    stripped = selector.strip()
    if not stripped or any(tok in stripped for tok in _UNSAFE_SELECTOR_TOKENS):
        raise ValueError("root_selector contains unsafe CSS selector syntax")
    quote: str | None = None
    bracket_depth = 0
    for ch in stripped:
        if quote is not None:
            if ch == quote:
                quote = None
            continue
        if ch in {'"', "'"}:
            quote = ch
        elif ch == "[":
            bracket_depth += 1
        elif ch == "]":
            bracket_depth -= 1
            if bracket_depth < 0:
                raise ValueError("root_selector contains unbalanced brackets")
    if quote is not None or bracket_depth != 0:
        raise ValueError("root_selector contains unbalanced quotes or brackets")
    return stripped


def _validate_family_tag(family_tag: str) -> str:
    if _has_control_or_html_chars(family_tag):
        raise ValueError("family_tag contains unsafe CSS characters")
    stripped = family_tag.strip()
    if _FAMILY_TAG_RE.fullmatch(stripped) is None:
        raise ValueError("family_tag contains unsafe CSS characters")
    return stripped


def _validate_font_display(font_display: str) -> str:
    if font_display not in _ALLOWED_FONT_DISPLAY:
        allowed = ", ".join(sorted(_ALLOWED_FONT_DISPLAY))
        raise ValueError(f"font_display must be one of {allowed}")
    return font_display


def _blob_url_src_fn(base_url: str) -> FaceSrcFn:
    if base_url:
        if (
            _has_control_or_html_chars(base_url)
            or any(ch.isspace() or ch in _UNSAFE_CSS_URL_CHARS for ch in base_url)
            or (base_url != "/" and base_url.startswith("//"))
        ):
            raise ValueError("base_url contains unsafe CSS URL characters")
        prefix = base_url.rstrip("/")
        if prefix:
            _validate_css_url(prefix)
    else:
        prefix = ""

    def _src(face: ResolvedFontFace) -> str:
        return f"{prefix}/api/fonts/blobs/{face.sha256}.woff2"

    return _src


def _parse_weight_bounds(weight: str | int) -> tuple[int, int]:
    if isinstance(weight, int):
        return (weight, weight)
    parts = [int(tok) for tok in weight.split() if tok.isdigit()]
    if not parts:
        return (400, 400)
    if len(parts) == 1:
        return (parts[0], parts[0])
    return (min(parts[0], parts[-1]), max(parts[0], parts[-1]))


def _parse_unicode_ranges(unicode_range: str | None) -> list[tuple[int, int]]:
    """Parse a CSS `unicode-range` descriptor into sorted, merged `(lo, hi)` intervals."""
    if not unicode_range:
        return [(0x0000, 0x10FFFF)]
    raw: list[tuple[int, int]] = []
    for raw_part in unicode_range.split(","):
        token = raw_part.strip().upper()
        if not token.startswith("U+"):
            continue
        body = token[2:]
        if "?" in body:
            lo = int(body.replace("?", "0"), 16)
            hi = int(body.replace("?", "F"), 16)
        elif "-" in body:
            lo_s, hi_s = body.split("-", 1)
            lo = int(lo_s, 16)
            hi = int(hi_s, 16)
        else:
            lo = hi = int(body, 16)
        lo = max(0x0000, min(0x10FFFF, lo))
        hi = max(0x0000, min(0x10FFFF, hi))
        if lo <= hi:
            raw.append((lo, hi))
    if not raw:
        return []
    raw.sort()
    merged: list[tuple[int, int]] = [raw[0]]
    for lo, hi in raw[1:]:
        prev_lo, prev_hi = merged[-1]
        if lo <= prev_hi + 1:
            merged[-1] = (prev_lo, max(prev_hi, hi))
        else:
            merged.append((lo, hi))
    return merged


def _subtract_unicode_ranges(
    base: list[tuple[int, int]], excluded: list[tuple[int, int]]
) -> list[tuple[int, int]]:
    """Return sorted, disjoint intervals representing `base \\ excluded`."""
    if not base or not excluded:
        return list(base)
    result: list[tuple[int, int]] = []
    ex_idx = 0
    ex_len = len(excluded)
    for lo, hi in base:
        cur = lo
        while ex_idx < ex_len and excluded[ex_idx][1] < cur:
            ex_idx += 1
        j = ex_idx
        while j < ex_len and excluded[j][0] <= hi:
            ex_lo, ex_hi = excluded[j]
            if ex_lo > cur:
                result.append((cur, ex_lo - 1))
            cur = max(cur, ex_hi + 1)
            if cur > hi:
                break
            j += 1
        if cur <= hi:
            result.append((cur, hi))
    return result


def _format_unicode_ranges(intervals: list[tuple[int, int]]) -> str:
    """Format sorted `(lo, hi)` codepoint intervals as a CSS `unicode-range` list."""
    parts: list[str] = []
    for lo, hi in intervals:
        if lo == hi:
            parts.append(f"U+{lo:04X}")
        else:
            parts.append(f"U+{lo:04X}-{hi:04X}")
    return ", ".join(parts)


def _merge_unicode_range_strings(range_strings: list[str]) -> list[tuple[int, int]]:
    if not range_strings:
        return []
    return _parse_unicode_ranges(", ".join(range_strings))


def _range_intersects(unicode_range: str | None, codepoint_lo: int, codepoint_hi: int) -> bool:
    for lo, hi in _parse_unicode_ranges(unicode_range):
        if lo <= codepoint_hi and hi >= codepoint_lo:
            return True
    return False


def _covers_basic_latin(unicode_range: str | None) -> bool:
    return _range_intersects(unicode_range, 0x0041, 0x007A)


def _select_math_face(
    faces: list[ResolvedFontFace],
    *,
    style: str,
    target_weight: int,
    require_latin: bool = True,
) -> ResolvedFontFace | None:
    if not faces:
        return None
    pool = [f for f in faces if f.style == style] or faces
    if require_latin:
        latin = [f for f in pool if _covers_basic_latin(f.unicode_range)]
        if latin:
            pool = latin

    def distance(face: ResolvedFontFace) -> tuple[int, int]:
        lo, hi = _parse_weight_bounds(face.weight)
        if lo <= target_weight <= hi:
            return (0, hi - lo)
        return (min(abs(target_weight - lo), abs(target_weight - hi)), hi - lo)

    return min(pool, key=distance)


def _emit_math_text_blocks(
    fontset: Fontset,
    *,
    primary_faces_by_role: dict[FontRoleName, list[ResolvedFontFace]],
    override_faces_by_key: dict[tuple[FontRoleName, int], list[ResolvedFontFace]],
    face_src_fn: FaceSrcFn,
    sel: str,
) -> list[str]:
    """Emit KPress-compatible math text `@font-face` composites and `.katex` selectors.

    KPress's own `kpress` fontset already ships native `KPress Math Text` (PT Serif) and
    `KPress Math Text Sans` (Source Sans 3) composites with matching `katex-text-metrics.js`
    tables, and `system` opts out to stock KaTeX Computer Modern via `data-kpress-font-set`.
    Every other cached fontset gets scoped composites built from its own local `.woff2`
    blobs (including `size-adjust`, OpenType features, and numeral overrides), paired at
    runtime with exact canvas-measured KaTeX metrics and scaled Greek (`static/kpress-math.js`).
    """
    if fontset.delivery != "cached" or fontset.id == "kpress":
        return []
    serif_faces = primary_faces_by_role["serif"]
    sans_faces = primary_faces_by_role["sans"]
    if not serif_faces and not sans_faces:
        return []

    blocks: list[str] = []
    w = fontset.weights
    serif_family = f"MB Math Text - {fontset.id}"
    serif_greek = f"MB Math Greek - {fontset.id}"
    sans_family = f"MB Math Text Sans - {fontset.id}"
    sans_greek = f"MB Math Greek Sans - {fontset.id}"

    role_configs: tuple[tuple[FontRoleName, str, int, int], ...] = (
        ("serif", serif_family, w.prose_regular, w.prose_bold),
        ("sans", sans_family, w.sans_regular, w.sans_bold),
    )
    emitted_roles: set[FontRoleName] = set()

    for role_name, composite_family, reg_weight, bold_weight in role_configs:
        faces = primary_faces_by_role[role_name]
        if not faces:
            continue
        role = fontset.roles.by_name(role_name)
        emitted_roles.add(role_name)
        slots: tuple[tuple[str, int, str], ...] = (
            ("normal", reg_weight, _MATH_UPRIGHT_RANGE),
            ("italic", reg_weight, _MATH_ITALIC_RANGE),
            ("normal", bold_weight, _MATH_UPRIGHT_RANGE),
            ("italic", bold_weight, _MATH_ITALIC_RANGE),
        )
        for style, slot_weight, target_range in slots:
            chosen = _select_math_face(faces, style=style, target_weight=slot_weight)
            if chosen is not None:
                pinned = chosen.model_copy(update={"weight": str(slot_weight), "style": style})
                blocks.append(
                    _emit_font_face(
                        composite_family,
                        pinned,
                        display="block",
                        src_url=face_src_fn(pinned),
                        feature_settings=role.feature_settings,
                        size_adjust=role.size_adjust,
                        unicode_range_override=target_range,
                        stretch_override=role.stretch,
                    )
                )
            # Layer role overrides AFTER primary so CSS Fonts 4 resolves e.g. U+0030-0039
            # numeral overrides first inside upright math slots.
            for idx, override in enumerate(role.overrides):
                ov_faces = override_faces_by_key.get((role_name, idx), [])
                if not ov_faces:
                    continue
                if style == "normal":
                    if not (
                        _range_intersects(override.unicode_range, 0x0030, 0x0039)
                        or _range_intersects(override.unicode_range, 0x0041, 0x007A)
                    ):
                        continue
                elif not _range_intersects(override.unicode_range, 0x0041, 0x007A):
                    continue
                ov_chosen = _select_math_face(
                    ov_faces,
                    style=style,
                    target_weight=slot_weight,
                    require_latin=False,
                )
                if ov_chosen is None:
                    continue
                ov_pinned = ov_chosen.model_copy(
                    update={"weight": str(slot_weight), "style": style}
                )
                blocks.append(
                    _emit_font_face(
                        composite_family,
                        ov_pinned,
                        display="block",
                        src_url=face_src_fn(ov_pinned),
                        feature_settings=override.feature_settings,
                        size_adjust=override.size_adjust,
                        unicode_range_override=override.unicode_range,
                        stretch_override=override.stretch,
                    )
                )

    katex_not_opt_out = '.katex:not([data-kpress-math-face="katex"] .katex)'

    if "serif" in emitted_roles:
        serif_scope = (
            f"{sel} :is(.kpress{_KPRESS_MATH_NOT_OPT_OUT}, "
            f'.kpress-tooltip[data-kpress-math-text="prose"])'
        )
        blocks.append(
            f"{serif_scope} {katex_not_opt_out} {{\n"
            f'  font-family: "{serif_family}", "{serif_greek}", KaTeX_Main, "Times New Roman", serif;\n'
            f"  font-weight: {w.prose_regular};\n"
            f"}}"
        )
        blocks.append(
            f"{serif_scope} {katex_not_opt_out} .mathnormal {{\n"
            f'  font-family: "{serif_family}", "{serif_greek}", KaTeX_Math, serif;\n'
            f"  font-style: italic;\n"
            f"}}"
        )
        blocks.append(
            f"{serif_scope} {katex_not_opt_out} .mathit {{\n"
            f'  font-family: "{serif_family}", "{serif_greek}", KaTeX_Main, serif;\n'
            f"  font-style: italic;\n"
            f"}}"
        )
        blocks.append(
            f"{serif_scope} {katex_not_opt_out} .mathbf {{\n"
            f'  font-family: "{serif_family}", "{serif_greek}", KaTeX_Main, serif;\n'
            f"  font-weight: {w.prose_bold};\n"
            f"}}"
        )
        blocks.append(
            f"{serif_scope} {katex_not_opt_out} .boldsymbol {{\n"
            f'  font-family: "{serif_family}", "{serif_greek}", KaTeX_Math, serif;\n'
            f"  font-style: italic;\n"
            f"  font-weight: {w.prose_bold};\n"
            f"}}"
        )
        blocks.append(
            f"{serif_scope} {katex_not_opt_out} .textrm {{\n"
            f'  font-family: "{serif_family}", "{serif_greek}", KaTeX_Main, serif;\n'
            f"}}"
        )
        blocks.append(
            f"{serif_scope} {katex_not_opt_out} .mainrm {{\n"
            f'  font-family: "{serif_family}", "{serif_greek}", KaTeX_Main, serif;\n'
            f"  font-style: normal;\n"
            f"}}"
        )

    if "sans" in emitted_roles:
        sans_doc = f'{sel} .kpress{_KPRESS_MATH_NOT_OPT_OUT} [data-kpress-math-face="sans"]'
        sans_tip = f'{sel} .kpress-tooltip[data-kpress-math-text="prose"].kpress-tooltip-footnote'
        blocks.append(
            f"{sans_doc} {katex_not_opt_out},\n"
            f"{sans_tip} {katex_not_opt_out} {{\n"
            f'  font-family: "{sans_family}", "{sans_greek}", KaTeX_Main, "Times New Roman", serif;\n'
            f"  font-weight: {w.sans_regular};\n"
            f"}}"
        )
        blocks.append(
            f"{sans_doc} {katex_not_opt_out} .mathnormal,\n"
            f"{sans_tip} {katex_not_opt_out} .mathnormal {{\n"
            f'  font-family: "{sans_family}", "{sans_greek}", KaTeX_Math, serif;\n'
            f"  font-style: italic;\n"
            f"}}"
        )
        blocks.append(
            f"{sans_doc} {katex_not_opt_out} .mathit,\n"
            f"{sans_tip} {katex_not_opt_out} .mathit {{\n"
            f'  font-family: "{sans_family}", "{sans_greek}", KaTeX_Main, serif;\n'
            f"  font-style: italic;\n"
            f"}}"
        )
        blocks.append(
            f"{sans_doc} {katex_not_opt_out} .mathbf,\n"
            f"{sans_tip} {katex_not_opt_out} .mathbf {{\n"
            f'  font-family: "{sans_family}", "{sans_greek}", KaTeX_Main, serif;\n'
            f"  font-weight: {w.sans_bold};\n"
            f"}}"
        )
        blocks.append(
            f"{sans_doc} {katex_not_opt_out} .boldsymbol,\n"
            f"{sans_tip} {katex_not_opt_out} .boldsymbol {{\n"
            f'  font-family: "{sans_family}", "{sans_greek}", KaTeX_Math, serif;\n'
            f"  font-style: italic;\n"
            f"  font-weight: {w.sans_bold};\n"
            f"}}"
        )
        blocks.append(
            f"{sans_doc} {katex_not_opt_out} .textrm,\n"
            f"{sans_tip} {katex_not_opt_out} .textrm {{\n"
            f'  font-family: "{sans_family}", "{sans_greek}", KaTeX_Main, serif;\n'
            f"}}"
        )
        blocks.append(
            f"{sans_doc} {katex_not_opt_out} .mainrm,\n"
            f"{sans_tip} {katex_not_opt_out} .mainrm {{\n"
            f'  font-family: "{sans_family}", "{sans_greek}", KaTeX_Main, serif;\n'
            f"  font-style: normal;\n"
            f"}}"
        )

    return blocks


def _fmt_num(value: float) -> str:
    if value == int(value):
        return str(int(value))
    return f"{value:.4f}".rstrip("0").rstrip(".")


def _clean_family_label(family: str) -> str:
    cleaned = family.strip().strip("\"'").replace('"', "").replace("\\", "").strip()
    return cleaned or "Font"


def _duplicate_role_families(fontset: Fontset) -> frozenset[str]:
    role_names: tuple[FontRoleName, ...] = ("sans", "serif", "mono")
    seen_labels: set[str] = set()
    dup_labels: set[str] = set()
    for role_name in role_names:
        label = _clean_family_label(fontset.roles.by_name(role_name).family).lower()
        if label in seen_labels:
            dup_labels.add(label)
        seen_labels.add(label)
    return frozenset(dup_labels)


def _partition_manifest_faces(
    manifest: FontsetManifest | None,
) -> tuple[
    dict[FontRoleName, list[ResolvedFontFace]],
    dict[tuple[FontRoleName, int], list[ResolvedFontFace]],
]:
    primary_faces_by_role: dict[FontRoleName, list[ResolvedFontFace]] = {
        "sans": [],
        "serif": [],
        "mono": [],
    }
    override_faces_by_key: dict[tuple[FontRoleName, int], list[ResolvedFontFace]] = {}
    if manifest is None:
        return primary_faces_by_role, override_faces_by_key
    for face in manifest.faces:
        if face.override_index is None:
            primary_faces_by_role[face.role].append(face)
        else:
            override_faces_by_key.setdefault((face.role, face.override_index), []).append(face)
    return primary_faces_by_role, override_faces_by_key


def _scoped_family(
    family: str,
    *,
    role: FontRoleName,
    duplicate_families: frozenset[str],
    family_tag: str = "mb cache",
    sidebar: bool = False,
    override_index: int | None = None,
    override_count: int = 0,
) -> str:
    base = _clean_family_label(family)
    tags: list[str] = [family_tag] if family_tag else []
    if override_index is not None:
        if override_count > 1:
            tags.append(f"{role} override {override_index + 1}")
        else:
            tags.append(f"{role} override")
    elif base.lower() in duplicate_families:
        tags.append(role)
    if sidebar:
        tags.append("sidebar")
    if not tags:
        return base
    return f"{base} ({', '.join(tags)})"


def _quote_family(name: str) -> str:
    # Quote a CSS family identifier without an ETag-shaped quoted interpolation literal.
    return '"' + name + '"'


def _emit_font_face(
    family: str,
    face: ResolvedFontFace,
    *,
    display: str,
    src_url: str,
    feature_settings: str | None = None,
    size_adjust: str | None = None,
    unicode_range_override: str | None = None,
    stretch_override: str | None = None,
) -> str:
    safe_url = _validate_css_url(src_url)
    lines = [
        "@font-face {",
        f'  font-family: "{family}";',
        f"  font-style: {face.style};",
        f"  font-weight: {face.weight};",
    ]
    stretch = stretch_override or face.stretch
    if stretch:
        lines.append(f"  font-stretch: {stretch};")
    if size_adjust:
        lines.append(f"  size-adjust: {size_adjust};")
    if feature_settings:
        lines.append(f"  font-feature-settings: {feature_settings};")
    lines.append(f"  font-display: {display};")
    lines.append(f'  src: url("{safe_url}") format("woff2");')
    unicode_range = (
        unicode_range_override if unicode_range_override is not None else face.unicode_range
    )
    if unicode_range:
        lines.append(f"  unicode-range: {unicode_range};")
    lines.append("}")
    return "\n".join(lines)


def _compose_mono_features(fontset: Fontset) -> str:
    parts = [
        '"liga" 1, "clig" 1, "calt" 1, "dlig" 1'
        if fontset.features.mono_ligatures
        else '"liga" 0, "calt" 0'
    ]
    extra = fontset.roles.mono.feature_settings
    if extra:
        parts.append(extra)
    return ", ".join(parts)


def _emit_heading_rule(
    selector_prefix: str,
    level: HeadingLevelName,
    spec: HeadingLayerSpec,
) -> list[str]:
    family = "var(--kpress-font-sans)" if spec.face == "sans" else "var(--kpress-font-prose)"
    weight = str(spec.weight) if spec.weight is not None else _HEADING_DEFAULT_WEIGHT_VAR[level]
    transform, caps, features, default_spacing = _CAPS_STYLES[spec.caps]
    spacing = spec.letter_spacing if spec.letter_spacing is not None else default_spacing

    if level == "h1":
        selectors = (
            f"{selector_prefix} .kpress .kpress-doc-header h1,\n"
            f"{selector_prefix} .kpress .kpress-source-header h1,\n"
            f"{selector_prefix} .kpress .kpress-prose h1"
        )
    else:
        selectors = f"{selector_prefix} .kpress .kpress-prose {level}"

    decls = [
        f"  font-family: {family};",
        f"  font-weight: {weight};",
    ]
    if spec.style != "auto":
        decls.append(f"  font-style: {spec.style};")
    decls.append(f"  text-transform: {transform};")
    decls.append(f"  font-variant-caps: {caps};")
    decls.append(f"  font-feature-settings: {features};")
    if spacing is not None:
        decls.append(f"  letter-spacing: {spacing};")
    if spec.line_height is not None:
        decls.append(f"  line-height: {_fmt_num(spec.line_height)};")
    if spec.size is not None and level != "h1":
        decls.append(f"  font-size: calc(var(--kpress-font-size-base) * {_fmt_num(spec.size)});")

    rules = [f"{selectors} {{\n" + "\n".join(decls) + "\n}"]

    if level == "h1" and spec.size is not None:
        rules.append(
            f"{selector_prefix} .kpress .kpress-prose h1 {{\n"
            f"  font-size: calc(var(--kpress-font-size-base) * {_fmt_num(spec.size)});\n"
            f"}}"
        )
        lo = _fmt_num(spec.size * 1.03)
        hi = _fmt_num(spec.size * 1.35)
        rules.append(
            f"{selector_prefix} .kpress .kpress-doc-header h1,\n"
            f"{selector_prefix} .kpress .kpress-source-header h1 {{\n"
            f"  font-size: clamp(\n"
            f"    calc(var(--kpress-font-size-base) * {lo}),\n"
            f"    4.5vw,\n"
            f"    calc(var(--kpress-font-size-base) * {hi})\n"
            f"  );\n"
            f"}}"
        )

    if spec.style == "auto":
        if spec.face == "sans":
            rules.append(f"{selectors} {{\n  font-style: normal;\n}}")
        else:
            rules.append(f"{selectors} {{\n  font-style: italic;\n}}")
            sans_reset = (
                f'{selector_prefix}[data-prose-font="sans"] .kpress .kpress-doc-header h1,\n'
                f'{selector_prefix}[data-prose-font="sans"] .kpress .kpress-source-header h1,\n'
                f'{selector_prefix}[data-prose-font="sans"] .kpress .kpress-prose h1'
                if level == "h1"
                else f'{selector_prefix}[data-prose-font="sans"] .kpress .kpress-prose {level}'
            )
            rules.append(f"{sans_reset} {{\n  font-style: normal;\n}}")
    return rules


@dataclass(frozen=True, slots=True)
class _CompiledBaseCss:
    css: str
    primary_faces_by_role: dict[FontRoleName, list[ResolvedFontFace]]
    override_faces_by_key: dict[tuple[FontRoleName, int], list[ResolvedFontFace]]
    sans_stack: str
    use_bundled_offline: bool
    duplicate_families: frozenset[str]


def _compile_fontset_base(
    fontset: Fontset,
    manifest: FontsetManifest | None = None,
    *,
    face_src_fn: FaceSrcFn | None = None,
    family_tag: str = "mb cache",
    root_selector: str = ":root",
    font_display: FontDisplay = "swap",
    offline_bundled_fallback: bool = False,
) -> _CompiledBaseCss:
    safe_tag = _validate_family_tag(family_tag)
    sel = _validate_selector(root_selector)
    display = _validate_font_display(font_display)

    blocks: list[str] = [f"/* Compiled fontset: {fontset.id} */"]
    role_names: tuple[FontRoleName, ...] = ("sans", "serif", "mono")
    duplicate_families = _duplicate_role_families(fontset)

    emit_faces = fontset.delivery == "cached" and manifest is not None and face_src_fn is not None
    primary_faces_by_role, override_faces_by_key = _partition_manifest_faces(
        manifest if emit_faces else None
    )
    emitted_override_families: dict[FontRoleName, list[str]] = {
        "sans": [],
        "serif": [],
        "mono": [],
    }
    emitted_primary_roles: set[FontRoleName] = set()

    if emit_faces and face_src_fn is not None:
        for role_name in role_names:
            role = fontset.roles.by_name(role_name)
            emitted_override_range_strs: list[str] = []
            for idx, override in enumerate(role.overrides):
                ov_faces = override_faces_by_key.get((role_name, idx), [])
                if not ov_faces:
                    continue
                emitted_override_range_strs.append(override.unicode_range)
                ov_family = _scoped_family(
                    override.family,
                    role=role_name,
                    duplicate_families=duplicate_families,
                    family_tag=safe_tag,
                    override_index=idx,
                    override_count=len(role.overrides),
                )
                emitted_override_families[role_name].append(ov_family)
                for face in ov_faces:
                    blocks.append(
                        _emit_font_face(
                            ov_family,
                            face,
                            display=display,
                            src_url=face_src_fn(face),
                            feature_settings=override.feature_settings,
                            size_adjust=override.size_adjust,
                            unicode_range_override=override.unicode_range,
                            stretch_override=override.stretch,
                        )
                    )
            excluded_ranges = _merge_unicode_range_strings(emitted_override_range_strs)
            family = _scoped_family(
                role.family,
                role=role_name,
                duplicate_families=duplicate_families,
                family_tag=safe_tag,
            )
            for face in primary_faces_by_role[role_name]:
                unicode_range_override: str | None = None
                if excluded_ranges:
                    remaining = _subtract_unicode_ranges(
                        _parse_unicode_ranges(face.unicode_range), excluded_ranges
                    )
                    if not remaining:
                        continue
                    unicode_range_override = _format_unicode_ranges(remaining)
                emitted_primary_roles.add(role_name)
                blocks.append(
                    _emit_font_face(
                        family,
                        face,
                        display=display,
                        src_url=face_src_fn(face),
                        feature_settings=role.feature_settings,
                        size_adjust=role.size_adjust,
                        unicode_range_override=unicode_range_override,
                        stretch_override=role.stretch,
                    )
                )

    use_bundled_offline = (
        offline_bundled_fallback and fontset.delivery == "cached" and not emit_faces
    )

    def role_stack(role_name: FontRoleName) -> str:
        role = fontset.roles.by_name(role_name)
        parts: list[str] = []
        # Keep the primary family FIRST in the stack (with override codepoints subtracted
        # from its unicode-range above) so WebKit and Blink both resolve 1ex, 1cap, and
        # line-box metrics from the primary face rather than from a size-adjusted numeral
        # or glyph override (e.g., Public's Arimo 105.1% U+0030-0039 override).
        if role_name in emitted_primary_roles:
            primary_family = _scoped_family(
                role.family,
                role=role_name,
                duplicate_families=duplicate_families,
                family_tag=safe_tag,
            )
            parts.append(_quote_family(primary_family))
        elif use_bundled_offline and not emitted_override_families[role_name]:
            if role_name == "sans" and "Source Sans 3 Variable" not in role.fallback:
                parts.append(_OFFLINE_BUNDLED_SANS)
            elif role_name == "serif" and "PT Serif" not in role.fallback:
                parts.append(_OFFLINE_BUNDLED_SERIF)
        parts.extend(_quote_family(fam) for fam in emitted_override_families[role_name])
        parts.append(role.fallback)
        return ", ".join(parts)

    sans_stack = role_stack("sans")
    serif_stack = role_stack("serif")
    mono_stack = role_stack("mono")
    numerals = (
        "proportional-nums" if fontset.features.numerals == "proportional" else "tabular-nums"
    )
    mono_features = _compose_mono_features(fontset)
    mono_stretch = fontset.roles.mono.stretch or "100%"
    s = fontset.sizes
    w = _OFFLINE_BUNDLED_WEIGHTS if use_bundled_offline else fontset.weights
    m = _OFFLINE_BUNDLED_METRICS if use_bundled_offline else fontset.metrics
    eff_label_caps_scale = (
        _OFFLINE_BUNDLED_SIZES.label_caps_scale if use_bundled_offline else s.label_caps_scale
    )
    eff_prose_line_height = (
        _OFFLINE_BUNDLED_SIZES.prose_line_height if use_bundled_offline else s.prose_line_height
    )
    eff_inline_code_scale = (
        _OFFLINE_BUNDLED_SIZES.inline_code_scale if use_bundled_offline else s.inline_code_scale
    )
    eff_code_block_scale = (
        _OFFLINE_BUNDLED_SIZES.code_block_scale if use_bundled_offline else s.code_block_scale
    )

    root_decls = [
        f"  --app-sans: {sans_stack};",
        f"  --font-sans: {sans_stack};",
        f"  --font-serif: {serif_stack};",
        f"  --prose-sans-font: {sans_stack};",
        f"  --font-sans-ex-height: {_fmt_num(m.sans_ex_height)};",
        f"  --sans-char-advance: {_fmt_num(m.sans_char_advance)};",
        f"  --doc-char-advance: {_fmt_num(m.serif_char_advance)};",
        f"  --app-mono: {mono_stack};",
        f"  --font-mono: {mono_stack};",
        f"  --kpress-host-font-sans: {sans_stack};",
        f"  --kpress-host-font-body: {sans_stack};",
        f"  --kpress-host-font-serif: {serif_stack};",
        f"  --kpress-host-font-prose: {serif_stack};",
        f"  --kpress-host-font-mono: {mono_stack};",
        f"  --body-font-size: {_fmt_num(s.body_px)}px;",
        f"  --nav-font-size: {_fmt_num(s.nav_px)}px;",
        f"  --ui-small-font-size: {_fmt_num(s.ui_small_px)}px;",
        f"  --label-caps-scale: {_fmt_num(eff_label_caps_scale)};",
        "  --label-font-size: calc(var(--ui-small-font-size) * var(--label-caps-scale));",
        f"  --document-body-font-size: {_fmt_num(s.doc_body_px)}px;",
        f"  --kpress-host-font-size-base: {_fmt_num(s.doc_body_px)}px;",
        f"  --kpress-line-height-normal: {_fmt_num(eff_prose_line_height)};",
        f"  --mono-block-font-size: {_fmt_num(s.mono_block_px)}px;",
        "  --mono-block-font-size-adjust: calc(var(--font-sans-ex-height) * var(--mono-block-scale, 0.92) * (14 / 12));",
        f"  --inline-code-scale: {_fmt_num(eff_inline_code_scale)};",
        f"  --code-block-scale: {_fmt_num(eff_code_block_scale)};",
        f"  --weight-normal: {w.sans_regular};",
        f"  --weight-medium: {w.sans_medium};",
        f"  --weight-bold: {w.sans_bold};",
        f"  --mb-sans-light-weight: {w.sans_light};",
        f"  --mb-prose-body-weight: {w.prose_regular};",
        f"  --mb-prose-heading-weight: {w.prose_headings};",
        f"  --mb-prose-bold-weight: {w.prose_bold};",
        f"  --mb-mono-body-weight: {w.mono_regular};",
        f"  --mb-mono-bold-weight: {w.mono_bold};",
        f"  --tabular-numerals: {numerals};",
        f"  --font-mono-stretch: {mono_stretch};",
        f"  --font-mono-features: {mono_features};",
    ]
    if s.page_title_px is not None:
        root_decls.append(f"  --page-title-font-size: {_fmt_num(s.page_title_px)}px;")
    blocks.append(f"{sel} {{\n" + "\n".join(root_decls) + "\n}")

    return _CompiledBaseCss(
        css="\n\n".join(blocks) + "\n",
        primary_faces_by_role=primary_faces_by_role,
        override_faces_by_key=override_faces_by_key,
        sans_stack=sans_stack,
        use_bundled_offline=use_bundled_offline,
        duplicate_families=duplicate_families,
    )


def compile_fontset_base_css(
    fontset: Fontset,
    manifest: FontsetManifest | None = None,
    *,
    face_src_fn: FaceSrcFn | None = None,
    family_tag: str = "mb cache",
    root_selector: str = ":root",
    font_display: FontDisplay = "swap",
    offline_bundled_fallback: bool = False,
) -> str:
    """Compile host-neutral `@font-face` rules and design-system CSS custom properties.

    When *fontset* has ``delivery == "cached"`` and both *manifest* and *face_src_fn* are
    provided, emits `@font-face` blocks for every role override and primary face using
    ``face_src_fn(face)`` (supporting HTTP blob URLs as well as inline
    ``data:font/woff2;base64,...`` data URIs). Always emits the shared CSS custom
    properties (`--font-sans`, `--font-serif`, `--kpress-host-font-serif`, `--font-mono`,
    nine-rung weights, optical metrics, and `--mono-block-font-size-adjust`) on
    *root_selector*.
    """

    return _compile_fontset_base(
        fontset,
        manifest,
        face_src_fn=face_src_fn,
        family_tag=family_tag,
        root_selector=root_selector,
        font_display=font_display,
        offline_bundled_fallback=offline_bundled_fallback,
    ).css


def compile_fontset_css(
    fontset: Fontset,
    manifest: FontsetManifest | None,
    *,
    base_url: str = "",
    face_src_fn: FaceSrcFn | None = None,
    root_selector: str | None = None,
) -> str:
    """Compile the shell and document styles for a switchable or fixed fontset.

    Static pages supply local face URLs and bind their single fontset to the root.
    """

    src_fn = face_src_fn or _blob_url_src_fn(base_url)
    sel = root_selector or f'html[data-app-font="{fontset.id}"]'
    base = _compile_fontset_base(
        fontset,
        manifest,
        face_src_fn=src_fn,
        family_tag="mb cache",
        root_selector=sel,
        font_display="swap",
        offline_bundled_fallback=True,
    )
    blocks: list[str] = [base.css.rstrip("\n")]

    duplicate_families = base.duplicate_families
    primary_faces_by_role = base.primary_faces_by_role
    override_faces_by_key = base.override_faces_by_key
    sans_stack = base.sans_stack
    use_bundled_offline = base.use_bundled_offline
    emitted_sidebar_override_families: list[str] = []
    emitted_sidebar_primary = False

    if fontset.delivery == "cached" and manifest is not None:
        sans_role = fontset.roles.sans
        emitted_sidebar_override_range_strs: list[str] = []
        for idx, override in enumerate(sans_role.overrides):
            ov_faces = override_faces_by_key.get(("sans", idx), [])
            if not ov_faces:
                continue
            emitted_sidebar_override_range_strs.append(override.unicode_range)
            sb_ov_family = _scoped_family(
                override.family,
                role="sans",
                duplicate_families=duplicate_families,
                sidebar=True,
                override_index=idx,
                override_count=len(sans_role.overrides),
            )
            emitted_sidebar_override_families.append(sb_ov_family)
            for face in ov_faces:
                blocks.append(
                    _emit_font_face(
                        sb_ov_family,
                        face,
                        display="optional",
                        src_url=src_fn(face),
                        feature_settings=override.feature_settings,
                        size_adjust=override.size_adjust,
                        unicode_range_override=override.unicode_range,
                        stretch_override=override.stretch,
                    )
                )
        sidebar_excluded_ranges = _merge_unicode_range_strings(emitted_sidebar_override_range_strs)
        sidebar_family = _scoped_family(
            sans_role.family,
            role="sans",
            duplicate_families=duplicate_families,
            sidebar=True,
        )
        for face in primary_faces_by_role["sans"]:
            unicode_range_override = None
            if sidebar_excluded_ranges:
                remaining = _subtract_unicode_ranges(
                    _parse_unicode_ranges(face.unicode_range), sidebar_excluded_ranges
                )
                if not remaining:
                    continue
                unicode_range_override = _format_unicode_ranges(remaining)
            emitted_sidebar_primary = True
            blocks.append(
                _emit_font_face(
                    sidebar_family,
                    face,
                    display="optional",
                    src_url=src_fn(face),
                    feature_settings=sans_role.feature_settings,
                    size_adjust=sans_role.size_adjust,
                    unicode_range_override=unicode_range_override,
                    stretch_override=sans_role.stretch,
                )
            )

    sidebar_stack: str | None = None
    if emitted_sidebar_primary or emitted_sidebar_override_families:
        sb_parts: list[str] = []
        if emitted_sidebar_primary:
            sb_primary = _scoped_family(
                fontset.roles.sans.family,
                role="sans",
                duplicate_families=duplicate_families,
                sidebar=True,
            )
            sb_parts.append(_quote_family(sb_primary))
        sb_parts.extend(_quote_family(fam) for fam in emitted_sidebar_override_families)
        sb_parts.append("var(--app-sans-system)")
        sidebar_stack = ", ".join(sb_parts)
    elif use_bundled_offline:
        # Uncached webfont fontsets fall back offline to KPress's bundled Source Sans 3
        # registered in the shell with font-display: optional so late fonts cause zero CLS.
        sidebar_stack = _OFFLINE_BUNDLED_SIDEBAR

    m = _OFFLINE_BUNDLED_METRICS if use_bundled_offline else fontset.metrics
    eff_prose_line_height = (
        _OFFLINE_BUNDLED_SIZES.prose_line_height
        if use_bundled_offline
        else fontset.sizes.prose_line_height
    )

    blocks.append(
        f'{sel}[data-prose-font="sans"] {{\n'
        f"  --kpress-host-font-prose: {sans_stack};\n"
        f"  --doc-char-advance: {_fmt_num(m.sans_char_advance)};\n"
        f"}}"
    )

    if sidebar_stack is not None:
        blocks.append(
            f"{sel} .tree-pane\n"
            f"  > :where(.app-header, .nav-tab-bar, .nav-source-ref, [data-nav-toolbar], .nav-metadata-band),\n"
            f"{sel} .tree-pane #tab-files {{\n"
            f"  --font-sans: {sidebar_stack};\n"
            f"  font-family: var(--font-sans);\n"
            f"}}"
        )

    blocks.append(
        f"{sel} .kpress,\n"
        f"{sel} .kpress-page-main,\n"
        f"{sel} .kpress-tooltip {{\n"
        f"  --kpress-line-height-normal: {_fmt_num(eff_prose_line_height)};\n"
        f"  --kpress-font-weight-sans-light: var(--mb-sans-light-weight);\n"
        f"  --kpress-font-weight-sans-regular: var(--weight-normal);\n"
        f"  --kpress-font-weight-sans-medium: var(--weight-medium);\n"
        f"  --kpress-font-weight-sans-bold: var(--weight-bold);\n"
        f"  --_kpress-font-weight-prose: var(--mb-prose-body-weight);\n"
        f"}}"
    )
    blocks.append(
        f'{sel}[data-prose-font="sans"] .kpress,\n'
        f"{sel} .chrome-prose .kpress {{\n"
        f"  --_kpress-font-weight-prose: var(--weight-normal);\n"
        f"}}"
    )
    # Apply prose_bold to serif document prose strong/b while keeping sans reading mode,
    # .chrome-prose, and tables on sans bold (--weight-bold).
    blocks.append(
        f"{sel} .kpress .kpress-prose :is(strong, b) {{\n"
        f"  font-weight: var(--mb-prose-bold-weight);\n"
        f"}}"
    )
    blocks.append(
        f'{sel}[data-prose-font="sans"] .kpress .kpress-prose :is(strong, b),\n'
        f"{sel} .chrome-prose .kpress .kpress-prose :is(strong, b),\n"
        f"{sel} .kpress .kpress-prose .kpress-table :is(strong, b) {{\n"
        f"  font-weight: var(--weight-bold);\n"
        f"}}"
    )

    # Optional sans / serif role stretch and OpenType features, omitted when an uncached
    # fontset falls back offline to a substituted bundled typeface.
    sans_substituted_offline = (
        use_bundled_offline and "Source Sans 3 Variable" not in fontset.roles.sans.fallback
    )
    if not sans_substituted_offline:
        sans_extras: list[str] = []
        if fontset.roles.sans.stretch:
            sans_extras.append(f"  font-stretch: {fontset.roles.sans.stretch};")
        if fontset.roles.sans.feature_settings:
            sans_extras.append(f"  font-feature-settings: {fontset.roles.sans.feature_settings};")
        if sans_extras:
            blocks.append(f"{sel} body {{\n" + "\n".join(sans_extras) + "\n}")

    serif_substituted_offline = (
        use_bundled_offline and "PT Serif" not in fontset.roles.serif.fallback
    )
    if not serif_substituted_offline:
        serif_extras: list[str] = []
        if fontset.roles.serif.stretch:
            serif_extras.append(f"  font-stretch: {fontset.roles.serif.stretch};")
        if fontset.roles.serif.feature_settings:
            serif_extras.append(f"  font-feature-settings: {fontset.roles.serif.feature_settings};")
        if serif_extras:
            blocks.append(
                f'{sel}:not([data-prose-font="sans"]) .kpress .kpress-prose {{\n'
                + "\n".join(serif_extras)
                + "\n}"
            )

    # Monospace weights, stretch, and OpenType features (composing ligatures + feature_settings).
    ligature_mode = (
        "contextual common-ligatures discretionary-ligatures"
        if fontset.features.mono_ligatures
        else "none"
    )
    blocks.append(
        f"{sel} :where(code, pre, pre code, .kpress code, .kpress pre, .kpress pre code, "
        f".kpress kbd, .kpress samp, .code-block, .code-block code, .structured-tree, "
        f".diff-line, .diff-code, .diff-line-text, .diff-split-side, .source-line-numbers, "
        f".git-commit-sha, .github-pull-hunk, .github-pull-hunk-line, .data-literal, "
        f".log-event-header, .agents-event, .event-log-name, .event-log-fact-value, "
        f".event-log-attrs, .event-log-cell-start) {{\n"
        f"  font-weight: var(--mb-mono-body-weight);\n"
        f"  font-stretch: var(--font-mono-stretch);\n"
        f"  font-variant-ligatures: {ligature_mode};\n"
        f"  font-feature-settings: var(--font-mono-features);\n"
        f"}}"
    )
    # Inline monospace inside headings, table headers, definition terms, summaries, and
    # weighted chrome titles tracks enclosing heading weight while staying upright and
    # literal-case (never inheriting italic or uppercase/small-caps from the heading).
    blocks.append(
        f"{sel} :where(h1, h2, h3, h4, h5, h6, th, dt, summary, .page-heading, "
        f".view-header-title, .section-heading, .github-pull-title, .github-pulls-title, "
        f".github-pull-stack-member-title, .github-issue-row-title, .github-pull-file) "
        f"code:not(pre *) {{\n"
        f"  font-weight: inherit;\n"
        f"  font-style: normal;\n"
        f"  text-transform: none;\n"
        f"  font-variant-caps: normal;\n"
        f"  font-feature-settings: var(--font-mono-features);\n"
        f"  letter-spacing: normal;\n"
        f"}}"
    )
    # Bold inline monospace (inside strong/b, bold h5, fallback Markdown headings, table
    # headers, summaries, and bold chrome titles) uses the optically calibrated mono bold
    # weight rather than snapping fixed/variable monos to an over-heavy 700/770 bold.
    blocks.append(
        f"{sel} .kpress-code :is(.kpress-token-k, .kpress-token-kc, .kpress-token-kd, "
        f".kpress-token-kn, .kpress-token-kp, .kpress-token-kr, .kpress-token-kt, "
        f".kpress-token-nc, .kpress-token-ne, .kpress-token-ni, .kpress-token-nt, "
        f".kpress-token-gs, .kpress-token-gh, .kpress-token-gu),\n"
        f"{sel} :where(.kpress-prose h5, .md-body:not(.metabrowser-kpress-host) "
        f":is(h1, h2, h3, h4, h5, h6), th, summary, .page-heading, .view-header-title, "
        f".section-heading, .github-pull-title, .github-pulls-title, "
        f".github-pull-stack-member-title, .github-issue-row-title, .github-pull-file) "
        f"code:not(pre *),\n"
        f"{sel} :is(strong, b) code:not(pre *),\n"
        f"{sel} code:not(pre *) :is(strong, b),\n"
        f"{sel} .hljs-keyword,\n"
        f"{sel} .hljs-strong {{\n"
        f"  font-weight: var(--mb-mono-bold-weight);\n"
        f"}}"
    )

    # Optional H1-H6 heading layer rules. When omitted, still bind prose_headings to
    # KPress's prose heading levels so live edits to weights.prose_headings take effect
    # while leaving KPress's stock 400 defaults visually unchanged.
    heading_items = fontset.headings.items()
    if heading_items:
        for level, spec in heading_items:
            blocks.extend(_emit_heading_rule(sel, level, spec))
        # Keep .chrome-prose headings isolated to UI Sans weights/style.
        blocks.append(
            f"{sel} .chrome-prose .kpress .kpress-prose :is(h1, h2, h3, h4, h5, h6) {{\n"
            f"  font-family: var(--kpress-font-sans);\n"
            f"  font-style: normal;\n"
            f"  text-transform: none;\n"
            f"  font-variant-caps: normal;\n"
            f"  font-feature-settings: normal;\n"
            f"  letter-spacing: normal;\n"
            f"}}"
        )
    else:
        blocks.append(
            f"{sel} .kpress .kpress-doc-header h1,\n"
            f"{sel} .kpress .kpress-source-header h1,\n"
            f"{sel} .kpress .kpress-prose :is(h1, h2, h6) {{\n"
            f"  font-weight: var(--mb-prose-heading-weight);\n"
            f"}}"
        )

    blocks.extend(
        _emit_math_text_blocks(
            fontset,
            primary_faces_by_role=primary_faces_by_role,
            override_faces_by_key=override_faces_by_key,
            face_src_fn=src_fn,
            sel=sel,
        )
    )

    return "\n\n".join(blocks) + "\n"


__all__ = [
    "FaceSrcFn",
    "FontDisplay",
    "compile_fontset_base_css",
    "compile_fontset_css",
]
