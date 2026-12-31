"""Deterministic CSS compiler tests for built-in and custom fontsets."""

from __future__ import annotations

import base64
import hashlib

import pytest

from metabrowser.fonts import (
    FontsetManifest,
    ResolvedFontFace,
    compile_fontset_base_css,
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
    assert '--font-serif: "PT Serif",' in offline_public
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
    assert '--font-serif: "Gelasio (mb cache)",' in cached_public
    assert '--kpress-host-font-serif: "Gelasio (mb cache)",' in cached_public
    assert "--font-sans-ex-height: 0.517;" in cached_public
    assert "--label-caps-scale: 0.91;" in cached_public
    assert "--kpress-line-height-normal: 1.58;" in cached_public


def test_system_compiled_css_has_zero_font_faces() -> None:
    system = load_builtin_fontset("system")
    css = compile_fontset_css(system, None)

    assert "@font-face" not in css
    assert "/api/fonts/blobs/" not in css
    assert 'html[data-app-font="system"]' in css
    assert "--font-sans: system-ui" in css
    assert "--font-serif: ui-serif" in css
    assert "--kpress-host-font-serif: ui-serif" in css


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


def test_hyperlegible_compiled_css_keeps_primary_first_with_subtracted_override_range() -> None:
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
    # Primary sans faces exclude the overridden U+0030-0039 digits so primary stays FIRST
    # in the stack (preserving true primary 1ex/1cap/line-box metrics in WebKit & Blink).
    assert "unicode-range: U+0000-002F, U+003A-00FF;" in css
    assert (
        '--font-sans: "Atkinson Hyperlegible Next (mb cache)", '
        '"Radio Canada (mb cache, sans override)",' in css
    )
    assert (
        '--font-sans: "Atkinson Hyperlegible Next (mb cache, sidebar)", '
        '"Radio Canada (mb cache, sans override, sidebar)", var(--app-sans-system);' in css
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


def test_compile_fontset_base_css_supports_http_and_inline_data_uris_without_shell_rules() -> None:
    public = load_builtin_fontset("public")
    manifest = _dummy_manifest("public", ("sans", "serif", "mono"))
    manifest.faces.append(
        ResolvedFontFace(
            role="sans",
            override_index=0,
            weight="400 700",
            style="normal",
            unicode_range="U+0030-0039",
            sha256=hashlib.sha256(b"public:sans:override:0").hexdigest(),
            size_bytes=16_000,
            source_url="https://fonts.gstatic.com/arimo.woff2",
        )
    )

    # 1. HTTP same-origin blob delivery on a custom root selector.
    http_css = compile_fontset_base_css(
        public,
        manifest,
        face_src_fn=lambda face: f"/api/fonts/blobs/{face.sha256}.woff2",
        family_tag="mb cache",
        root_selector='html[data-app-font="public"]',
        font_display="swap",
    )
    assert 'html[data-app-font="public"] {' in http_css
    assert 'src: url("/api/fonts/blobs/' in http_css
    assert 'font-family: "Arimo (mb cache, sans override)";' in http_css
    assert 'font-family: "Public Sans (mb cache)";' in http_css
    assert "unicode-range: U+0000-002F, U+003A-00FF;" in http_css
    assert '--font-sans: "Public Sans (mb cache)", "Arimo (mb cache, sans override)",' in http_css
    assert '--font-serif: "Gelasio (mb cache)",' in http_css
    assert '--kpress-host-font-serif: "Gelasio (mb cache)",' in http_css
    assert '--font-mono: "Google Sans Code (mb cache)",' in http_css
    assert "--weight-medium: 550;" in http_css
    assert "--mono-block-font-size-adjust:" in http_css
    assert "--label-font-size:" in http_css
    # Base layer stays host-neutral: no Metabrowser shell or KPress math selectors.
    assert ".tree-pane" not in http_css
    assert ".kpress-prose" not in http_css
    assert "MB Math Text" not in http_css
    assert "sidebar)" not in http_css

    # 2. Standalone inline base64 data: URI delivery on :root with font-display: block.
    payload_b64 = base64.b64encode(b"wOF2inline-test").decode("ascii")
    inline_css = compile_fontset_base_css(
        public,
        manifest,
        face_src_fn=lambda _face: f"data:font/woff2;base64,{payload_b64}",
        family_tag="embedded",
        root_selector=":root",
        font_display="block",
    )
    assert ":root {" in inline_css
    assert f'src: url("data:font/woff2;base64,{payload_b64}") format("woff2");' in inline_css
    assert "font-display: block;" in inline_css
    assert 'font-family: "Arimo (embedded, sans override)";' in inline_css
    assert 'font-family: "Public Sans (embedded)";' in inline_css
    assert 'font-family: "Gelasio (embedded)";' in inline_css
    assert 'font-family: "Google Sans Code (embedded)";' in inline_css
    assert '--font-serif: "Gelasio (embedded)",' in inline_css

    # 3. System fontset and omitted face_src_fn emit zero @font-face rules cleanly.
    system_css = compile_fontset_base_css(load_builtin_fontset("system"))
    assert "@font-face" not in system_css
    assert ":root {" in system_css
    assert "--font-sans: system-ui" in system_css
    assert "--font-serif: ui-serif" in system_css
    assert "--kpress-host-font-serif: ui-serif" in system_css

    no_src_css = compile_fontset_base_css(public, manifest, face_src_fn=None)
    assert "@font-face" not in no_src_css
    assert "--font-sans: system-ui" in no_src_css

    # 4. Unsafe inputs are rejected cleanly before emitting CSS.
    with pytest.raises(ValueError, match="unsafe CSS URL"):
        compile_fontset_base_css(public, manifest, face_src_fn=lambda _f: 'x") ; } body {')
    with pytest.raises(ValueError, match="root_selector"):
        compile_fontset_base_css(public, root_selector=":root { color: red }")
    with pytest.raises(ValueError, match="family_tag"):
        compile_fontset_base_css(public, family_tag='bad"tag')
    with pytest.raises(ValueError, match="font_display"):
        compile_fontset_base_css(public, font_display="bogus")  # type: ignore[arg-type]


def test_css_validators_reject_control_chars_html_breakout_and_unsafe_schemes() -> None:
    public = load_builtin_fontset("public")
    manifest = _dummy_manifest("public", ("sans",))

    for bad_url in (
        "/fonts/a\x0cb.woff2",
        "/fonts/a\x00b.woff2",
        "/fonts/</style><script>alert(1)</script>",
        "javascript:alert(1)",
        "data:text/html;base64,PHNjcmlwdD4=",
        "data:font/woff2;base64,not valid!",
        "//evil.example/font.woff2",
        "/fonts/with space.woff2",
    ):
        with pytest.raises(ValueError, match="unsafe CSS URL"):
            compile_fontset_base_css(public, manifest, face_src_fn=lambda _f, u=bad_url: u)

    for bad_sel in (
        ":root\x0c",
        ":root</style><script>",
        r"html\7b color:red\7d",
        "@import",
        'html[data-app-font="unclosed]',
        "html]a[",
    ):
        with pytest.raises(ValueError, match="root_selector"):
            compile_fontset_base_css(public, root_selector=bad_sel)

    for bad_tag in ("tag\x0c", "tag</style>", "bad(tag)"):
        with pytest.raises(ValueError, match="family_tag"):
            compile_fontset_base_css(public, family_tag=bad_tag)


def test_css_compiler_offline_fallback_base_url_and_role_stretch_invariants() -> None:
    public = load_builtin_fontset("public").model_copy(deep=True)
    public.roles.sans.stretch = "95%"
    public.roles.sans.feature_settings = '"ss01" 1'
    public.roles.serif.feature_settings = '"onum" 1'
    full_manifest = _dummy_manifest("public", ("sans", "serif", "mono"))

    # Trailing slash on base_url="/" never emits scheme-relative "//api/fonts/blobs/".
    slash_css = compile_fontset_css(public, full_manifest, base_url="/")
    assert 'src: url("/api/fonts/blobs/' in slash_css
    assert "//api/fonts/blobs/" not in slash_css
    # Primary and sidebar @font-face blocks both carry role.stretch.
    assert slash_css.count("font-stretch: 95%;") >= 2

    # Cached fontset whose manifest intentionally omits sans faces does not override .tree-pane
    # with KPress's bundled Source Sans 3 offline alias.
    no_sans_css = compile_fontset_css(public, _dummy_manifest("public", ("serif", "mono")))
    assert "Metabrowser Sidebar Sans" not in no_sans_css

    # Passing manifest with face_src_fn=None + offline_bundled_fallback=True falls back to
    # bundled offline metrics and faces rather than keeping unemitted webfont metrics.
    no_src_offline = compile_fontset_base_css(
        public,
        full_manifest,
        face_src_fn=None,
        offline_bundled_fallback=True,
    )
    assert "@font-face" not in no_src_offline
    assert '--font-sans: "Source Sans 3 Variable",' in no_src_offline
    assert "--font-sans-ex-height: 0.486;" in no_src_offline

    # Offline fallback for a non-KPress fontset omits fontset-specific sans/serif extras so
    # they are not misapplied to the substituted bundled Source Sans 3 / PT Serif faces.
    offline_public = compile_fontset_css(public, None)
    assert "font-stretch: 95%;" not in offline_public
    assert 'font-feature-settings: "onum" 1;' not in offline_public


def test_primary_unicode_range_subtraction_handles_unbounded_wildcards_and_full_overlap() -> None:
    public = load_builtin_fontset("public").model_copy(deep=True)
    # Unbounded primary face (unicode_range=None) splits around U+0030-0039.
    unbounded_manifest = FontsetManifest(
        fontset_id="public",
        sources_digest=hashlib.sha256(b"unbounded").hexdigest(),
        pulled_at="2026-12-31T00:00:00Z",
        faces=[
            ResolvedFontFace(
                role="sans",
                weight="300 800",
                style="normal",
                unicode_range=None,
                sha256=hashlib.sha256(b"ps-all").hexdigest(),
                size_bytes=20_000,
                source_url="https://fonts.gstatic.com/ps-all.woff2",
            ),
            ResolvedFontFace(
                role="sans",
                override_index=0,
                weight="400 700",
                style="normal",
                unicode_range="U+0030-0039",
                sha256=hashlib.sha256(b"arimo-digits").hexdigest(),
                size_bytes=12_000,
                source_url="https://fonts.gstatic.com/arimo.woff2",
            ),
        ],
    )
    css = compile_fontset_css(public, unbounded_manifest)
    assert "unicode-range: U+0000-002F, U+003A-10FFFF;" in css
    assert '--font-sans: "Public Sans (mb cache)", "Arimo (mb cache, sans override)",' in css

    # Wildcard override (U+003?) subtracts U+0030-003F, and a primary face wholly covered
    # by the override is omitted cleanly rather than emitting an empty unicode-range.
    public.roles.sans.overrides[0].unicode_range = "U+003?"
    narrow_manifest = FontsetManifest(
        fontset_id="public",
        sources_digest=hashlib.sha256(b"narrow").hexdigest(),
        pulled_at="2026-12-31T00:00:00Z",
        faces=[
            ResolvedFontFace(
                role="sans",
                weight="300 800",
                style="normal",
                unicode_range="U+0030-0039",
                sha256=hashlib.sha256(b"ps-only-digits").hexdigest(),
                size_bytes=4_000,
                source_url="https://fonts.gstatic.com/ps-digits.woff2",
            ),
            ResolvedFontFace(
                role="sans",
                override_index=0,
                weight="400 700",
                style="normal",
                unicode_range="U+003?",
                sha256=hashlib.sha256(b"arimo-wild").hexdigest(),
                size_bytes=12_000,
                source_url="https://fonts.gstatic.com/arimo-wild.woff2",
            ),
        ],
    )
    narrow_css = compile_fontset_css(public, narrow_manifest)
    assert 'font-family: "Public Sans (mb cache)";' not in narrow_css
    assert '--font-sans: "Arimo (mb cache, sans override)",' in narrow_css
