"""Deterministic CSS compiler tests for built-in and custom fontsets."""

from __future__ import annotations

import hashlib

from metabrowser.fonts import (
    FontsetManifest,
    ResolvedFontFace,
    compile_fontset_css,
    load_builtin_fontset,
)


def _dummy_manifest(fontset_id: str, roles: tuple[str, ...]) -> FontsetManifest:
    faces = []
    for role in roles:
        digest = hashlib.sha256(f"{fontset_id}:{role}".encode()).hexdigest()
        faces.append(
            ResolvedFontFace(
                role=role,  # type: ignore[arg-type]
                weight="300 800",
                style="normal",
                unicode_range="U+0000-00FF",
                sha256=digest,
                size_bytes=42_000,
                source_url=f"https://fonts.gstatic.com/{fontset_id}-{role}.woff2",
            )
        )
    return FontsetManifest(
        fontset_id=fontset_id,
        sources_digest=hashlib.sha256(fontset_id.encode()).hexdigest(),
        pulled_at="2026-12-28T00:00:00Z",
        faces=faces,
    )


def test_kpress_compiled_css_uses_only_local_blobs_and_sidebar_optional_alias() -> None:
    kpress = load_builtin_fontset("kpress")
    manifest = _dummy_manifest("kpress", ("sans", "serif"))
    css = compile_fontset_css(kpress, manifest)

    assert "https://" not in css
    assert "/api/fonts/blobs/" in css
    assert 'font-family: "Source Sans 3 (mb cache)";' in css
    assert 'font-family: "Source Sans 3 (mb cache, sidebar)";' in css
    assert 'font-family: "PT Serif (mb cache)";' in css
    assert '--font-sans: "Source Sans 3 (mb cache, sidebar)", var(--app-sans-system);' in css
    assert "font-display: optional;" in css
    assert 'html[data-app-font="kpress"]' in css
    assert "--weight-normal: 400;" in css
    assert "--label-caps-scale: 1;" in css
    assert "--mb-sans-light-weight: 410;" in css
    # KPress emits no custom H1-H6 rules or math overrides so stock KPress headings and
    # KPress's native PT Serif / Source Sans 3 math text faces remain untouched.
    assert ".kpress-prose h2" not in css
    assert "MB Math Text - kpress" not in css
    # Heading inline code stays upright and tracks heading weight even without custom headings.
    assert "font-weight: inherit;" in css

    # Uncached KPress still scopes the sidebar to the optional-display KPress fallback alias.
    offline_css = compile_fontset_css(kpress, None)
    assert '--font-sans: "Metabrowser Sidebar Sans", var(--app-sans-system);' in offline_css

    # Any uncached webfont fontset (such as default Public before `metab font pull`) falls
    # back cleanly to bundled Source Sans 3 / PT Serif with matching baseline metrics rather
    # than applying Public's calibrated scales to platform fallback fonts.
    public = load_builtin_fontset("public")
    offline_public = compile_fontset_css(public, None)
    assert '--font-sans: "Source Sans 3 Variable",' in offline_public
    assert '--kpress-host-font-serif: "PT Serif",' in offline_public
    assert '--font-sans: "Metabrowser Sidebar Sans", var(--app-sans-system);' in offline_public
    assert "--font-sans-ex-height: 0.486;" in offline_public
    assert "--label-caps-scale: 1;" in offline_public
    assert "--kpress-line-height-normal: 1.5;" in offline_public
    # Once cached, Public emits its calibrated optical metrics, scales, and line-height.
    cached_public = compile_fontset_css(
        public, _dummy_manifest("public", ("sans", "serif", "mono"))
    )
    assert '--font-sans: "Public Sans (mb cache)",' in cached_public
    assert "--font-sans-ex-height: 0.517;" in cached_public
    assert "--label-caps-scale: 0.91;" in cached_public
    assert "--kpress-line-height-normal: 1.58;" in cached_public


def test_system_compiled_css_has_zero_font_faces() -> None:
    system = load_builtin_fontset("system")
    css = compile_fontset_css(system, None)

    assert "@font-face" not in css
    assert "/api/fonts/blobs/" not in css
    assert 'html[data-app-font="system"]' in css
    assert "--font-sans: -apple-system" in css


def test_noto_compiled_css_emits_ss01_composed_with_ligatures_and_heading_ladder() -> None:
    noto = load_builtin_fontset("noto")
    manifest = _dummy_manifest("noto", ("sans", "serif", "mono"))
    css = compile_fontset_css(noto, manifest)

    assert "https://" not in css
    assert '--font-mono-features: "liga" 0, "calt" 0, "ss01" 1;' in css
    # Role feature_settings are baked directly into @font-face so every surface using
    # Google Sans Code (mb cache) (including plugins and structured trees) gets ss01 by construction.
    assert '  font-family: "Google Sans Code (mb cache)";\n' in css
    assert '  font-feature-settings: "ss01" 1;\n' in css
    assert ".structured-tree" in css
    assert "--mb-sans-light-weight: 370;" in css
    assert "--weight-medium: 500;" in css
    assert "--weight-bold: 650;" in css
    assert "--mb-prose-body-weight: 380;" in css
    assert "--mb-prose-heading-weight: 380;" in css
    assert "--mb-prose-bold-weight: 630;" in css
    assert "--mb-mono-body-weight: 400;" in css
    assert "--mb-mono-bold-weight: 580;" in css
    assert "--label-caps-scale: 0.92;" in css
    assert "--kpress-line-height-normal: 1.6;" in css
    # Sans reading mode uses sans regular/bold rather than serif prose weights.
    assert 'html[data-app-font="noto"][data-prose-font="sans"] .kpress' in css
    assert (
        'html[data-app-font="noto"][data-prose-font="sans"] .kpress .kpress-prose :is(strong, b)'
        in css
    )
    # Alternating roman / italic headings with small caps disabled.
    assert ".kpress-prose h1" in css
    assert ".kpress-prose h2" in css
    assert ".kpress-prose h3" in css
    assert ".kpress-prose h4" in css
    assert ".kpress-prose h5" in css
    assert ".kpress-prose h6" in css
    assert "font-variant-caps: small-caps;" not in css
    assert ".chrome-prose .kpress .kpress-prose :is(h1, h2, h3, h4, h5, h6)" in css
    # Inline code in headings inherits enclosing weight and stays upright/literal-case.
    assert "code:not(pre *)" in css
    assert "font-weight: inherit;" in css
    # KPress Math Text composites mirror KPress's serif + sans math text contract.
    assert 'font-family: "MB Math Text - noto";' in css
    assert 'font-family: "MB Math Text Sans - noto";' in css
    assert (
        'font-family: "MB Math Text - noto", "MB Math Greek - noto", KaTeX_Main, '
        '"Times New Roman", serif;' in css
    )
    assert (
        'font-family: "MB Math Text Sans - noto", "MB Math Greek Sans - noto", '
        'KaTeX_Main, "Times New Roman", serif;' in css
    )


def test_mono_ligatures_enabled_preserves_custom_feature_settings() -> None:
    noto = load_builtin_fontset("noto").model_copy(deep=True)
    noto.features.mono_ligatures = True
    css = compile_fontset_css(noto, None)

    assert '"liga" 1, "clig" 1, "calt" 1, "dlig" 1, "ss01" 1' in css
    # Offline (no manifest) falls back cleanly without broken @font-face URLs.
    assert "@font-face" not in css


def test_hyperlegible_compiled_css_prepends_numeral_override_and_disambiguates_duplicates() -> None:
    hyper = load_builtin_fontset("hyperlegible")
    manifest = _dummy_manifest("hyperlegible", ("sans", "serif", "mono"))
    manifest.faces.append(
        ResolvedFontFace(
            role="sans",
            override_index=0,
            weight="200 900",
            style="normal",
            unicode_range="U+0030-0039",
            sha256=hashlib.sha256(b"hyperlegible:sans:override:0").hexdigest(),
            size_bytes=28_000,
            source_url="https://fonts.gstatic.com/noto-sans.woff2",
        )
    )
    css = compile_fontset_css(hyper, manifest)

    assert 'font-family: "Atkinson Hyperlegible Next (mb cache)";' in css
    assert 'font-family: "Radio Canada (mb cache, sans override)";' in css
    assert 'font-family: "Radio Canada (mb cache, sans override, sidebar)";' in css
    assert "size-adjust: 96.8%;" in css
    assert "unicode-range: U+0030-0039;" in css
    assert (
        '--font-sans: "Radio Canada (mb cache, sans override)", '
        '"Atkinson Hyperlegible Next (mb cache)",' in css
    )
    assert (
        '--font-sans: "Radio Canada (mb cache, sans override, sidebar)", '
        '"Atkinson Hyperlegible Next (mb cache, sidebar)", var(--app-sans-system);' in css
    )
    assert 'font-family: "Gelasio (mb cache)";' in css
    assert "size-adjust: 97.6%;" in css
    assert 'font-family: "Google Sans Code (mb cache)";' in css
    assert "size-adjust: 93.3%;" in css
    # Sans math composite layers the U+0030-0039 numeral override AFTER the primary sans face
    # so CSS Fonts 4 resolves digits in upright sans math to the override face.
    sans_math_start = css.index('font-family: "MB Math Text Sans - hyperlegible";')
    sans_math_block = css[sans_math_start:]
    primary_pos = sans_math_block.index("unicode-range: U+0030-0039, U+0041-005A, U+0061-007A;")
    override_pos = sans_math_block.index("unicode-range: U+0030-0039;")
    assert override_pos > primary_pos

    # Duplicate family names across two roles are automatically disambiguated by role.
    dup = load_builtin_fontset("noto").model_copy(deep=True)
    dup.roles.serif.family = dup.roles.sans.family
    dup_css = compile_fontset_css(dup, _dummy_manifest("noto", ("sans", "serif", "mono")))
    assert 'font-family: "Noto Sans (mb cache, sans)";' in dup_css
    assert 'font-family: "Noto Sans (mb cache, serif)";' in dup_css


def test_css_compiler_prevents_label_breakout_and_wires_prose_bold_headings_and_role_features() -> (
    None
):
    kpress = load_builtin_fontset("kpress").model_copy(deep=True)
    kpress.label = '*/ @import url("https://evil.example/x.css"); /*'
    kpress.roles.sans.feature_settings = '"cv01" 1'
    kpress.roles.serif.stretch = "95%"
    css = compile_fontset_css(kpress, None)

    assert "@import" not in css
    assert "evil.example" not in css
    assert ".kpress .kpress-prose :is(strong, b)" in css
    assert "font-weight: var(--mb-prose-bold-weight);" in css
    assert ".kpress .kpress-prose :is(h1, h2, h6)" in css
    assert "font-weight: var(--mb-prose-heading-weight);" in css
    assert ".chrome-prose .kpress .kpress-prose :is(h1, h2, h6)" not in css
    assert 'font-feature-settings: "cv01" 1;' in css
    assert "font-stretch: 95%;" in css

    # h1 with style: auto + face: prose resets doc/source header h1 under Sans reading mode.
    noto = load_builtin_fontset("noto").model_copy(deep=True)
    assert noto.headings.h1 is not None
    noto.headings.h1.style = "auto"
    noto_css = compile_fontset_css(noto, None)
    assert '[data-prose-font="sans"] .kpress .kpress-doc-header h1' in noto_css
    assert '[data-prose-font="sans"] .kpress .kpress-source-header h1' in noto_css
