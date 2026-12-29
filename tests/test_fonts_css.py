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


def test_clean_compiled_css_uses_only_local_blobs_and_sidebar_optional_alias() -> None:
    clean = load_builtin_fontset("clean")
    manifest = _dummy_manifest("clean", ("sans", "serif"))
    css = compile_fontset_css(clean, manifest)

    assert "https://" not in css
    assert "/api/fonts/blobs/" in css
    assert 'font-family: "MB-clean-sans";' in css
    assert 'font-family: "MB-clean-sidebar-sans";' in css
    assert '--font-sans: "MB-clean-sidebar-sans", var(--app-sans-system);' in css
    assert "font-display: optional;" in css
    assert 'html[data-app-font="clean"]' in css
    assert "--weight-normal: 400;" in css
    assert "--mb-sans-light-weight: 410;" in css
    # Clean emits no custom H1-H6 rules so stock KPress heading styles remain untouched.
    assert ".kpress-prose h2" not in css

    # Uncached Clean still scopes the sidebar to the optional-display KPress fallback alias.
    offline_css = compile_fontset_css(clean, None)
    assert '--font-sans: "Metabrowser Sidebar Sans", var(--app-sans-system);' in offline_css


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
    # MB-noto-mono (including plugins and structured trees) gets ss01 by construction.
    assert '  font-family: "MB-noto-mono";\n' in css
    assert '  font-feature-settings: "ss01" 1;\n' in css
    assert ".structured-tree" in css
    assert "--mb-sans-light-weight: 370;" in css
    assert "--weight-medium: 520;" in css
    assert "--weight-bold: 670;" in css
    assert "--mb-prose-heading-weight: 410;" in css
    assert "--mb-prose-bold-weight: 660;" in css
    assert "--mb-mono-bold-weight: 650;" in css
    # Alternating roman / italic headings with small caps disabled.
    assert ".kpress-prose h1" in css
    assert ".kpress-prose h2" in css
    assert ".kpress-prose h3" in css
    assert ".kpress-prose h4" in css
    assert ".kpress-prose h5" in css
    assert ".kpress-prose h6" in css
    assert "font-variant-caps: small-caps;" not in css
    assert ".chrome-prose .kpress .kpress-prose :is(h1, h2, h3, h4, h5, h6)" in css
    assert ".kpress :is(h1, h2, h3, h4, h5, h6) code" in css


def test_mono_ligatures_enabled_preserves_custom_feature_settings() -> None:
    noto = load_builtin_fontset("noto").model_copy(deep=True)
    noto.features.mono_ligatures = True
    css = compile_fontset_css(noto, None)

    assert '"liga" 1, "clig" 1, "calt" 1, "dlig" 1, "ss01" 1' in css
    # Offline (no manifest) falls back cleanly without broken @font-face URLs.
    assert "@font-face" not in css


def test_css_compiler_prevents_label_breakout_and_wires_prose_bold_headings_and_role_features() -> (
    None
):
    clean = load_builtin_fontset("clean").model_copy(deep=True)
    clean.label = '*/ @import url("https://evil.example/x.css"); /*'
    clean.roles.sans.feature_settings = '"cv01" 1'
    clean.roles.serif.stretch = "95%"
    css = compile_fontset_css(clean, None)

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
