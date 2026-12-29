"""Schema, SoftSchema drift, composition, and conformance tests for fontsets."""

from __future__ import annotations

import json
from typing import Any

import pytest
import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

from metabrowser.fonts import (
    BUILTIN_FONTSET_IDS,
    DEFAULT_FONTSET_ID,
    FONTSET_CONTRACT_ID,
    FONTSET_MAX_BYTES,
    FontsetSpec,
    compile_fontset_schema,
    format_fontset_role_summary,
    load_builtin_fontset,
    load_builtin_fontset_text,
    parse_fontset_text,
    validate_fontset_text,
)


def test_fontset_softschema_has_no_drift() -> None:
    result = compile_fontset_schema(check_only=True)
    assert result.drift is False, f"fontset-v1.schema.yaml drifted:\n{result.drift_diff}"
    assert result.out_path.is_file()


def test_builtin_fontsets_validate_and_preserve_curated_defaults() -> None:
    assert DEFAULT_FONTSET_ID == "kpress"
    assert BUILTIN_FONTSET_IDS == (
        "kpress",
        "public",
        "hanken",
        "hyperlegible",
        "noto",
        "plex",
        "system",
    )

    kpress = load_builtin_fontset("kpress")
    hyperlegible = load_builtin_fontset("hyperlegible")
    noto = load_builtin_fontset("noto")
    public = load_builtin_fontset("public")
    hanken = load_builtin_fontset("hanken")
    plex = load_builtin_fontset("plex")
    system = load_builtin_fontset("system")

    assert kpress.softschema.contract == FONTSET_CONTRACT_ID
    assert kpress.label == "KPress"
    assert kpress.delivery == "cached"
    assert kpress.roles.sans.family == "Source Sans 3"
    assert kpress.roles.serif.family == "PT Serif"
    assert kpress.roles.mono.has_remote_sources is False
    # KPress leaves stock KPress heading defaults untouched.
    assert kpress.headings.items() == ()

    assert hyperlegible.label == "Hyperlegible"
    assert hyperlegible.delivery == "cached"
    assert hyperlegible.roles.sans.family == "Atkinson Hyperlegible Next"
    assert len(hyperlegible.roles.sans.overrides) == 1
    ov = hyperlegible.roles.sans.overrides[0]
    assert ov.family == "Noto Sans"
    assert ov.unicode_range == "U+0030-0039"
    assert ov.size_adjust == "93.6%"
    assert hyperlegible.roles.serif.family == "Gelasio"
    assert hyperlegible.roles.serif.size_adjust == "97.6%"
    assert hyperlegible.roles.mono.family == "Google Sans Code"
    assert hyperlegible.roles.mono.size_adjust == "93.3%"
    assert hyperlegible.roles.mono.feature_settings == '"ss01" 1'

    assert public.label == "Public"
    assert public.delivery == "cached"
    assert public.roles.sans.family == "Public Sans"
    assert len(public.roles.sans.overrides) == 1
    pub_ov = public.roles.sans.overrides[0]
    assert pub_ov.family == "Noto Sans"
    assert pub_ov.unicode_range == "U+0030-0039"
    assert pub_ov.size_adjust == "101.3%"
    assert public.roles.serif.family == "Gelasio"
    assert public.roles.serif.variable_weight is True
    assert public.roles.serif.size_adjust == "103.4%"
    assert public.roles.mono.family == "Google Sans Code"
    assert public.roles.mono.size_adjust == "98.8%"
    # Public Sans uses a two-story 'g', so Google Sans Code keeps its native two-story 'g'.
    assert public.roles.mono.feature_settings is None

    assert hanken.label == "Hanken"
    assert hanken.delivery == "cached"
    assert hanken.roles.sans.family == "Hanken Grotesk"
    assert hanken.roles.sans.overrides == []
    assert hanken.roles.serif.family == "Charis SIL"
    assert hanken.roles.serif.variable_weight is False
    assert hanken.roles.serif.size_adjust == "101%"
    assert hanken.roles.mono.family == "Google Sans Code"
    assert hanken.roles.mono.size_adjust == "94.4%"
    # Hanken Grotesk uses a two-story 'g', so Google Sans Code keeps its native two-story 'g'.
    assert hanken.roles.mono.feature_settings is None

    assert plex.label == "Plex"
    assert plex.delivery == "cached"
    assert plex.roles.sans.family == "IBM Plex Sans"
    assert plex.roles.sans.variable_weight is True
    assert plex.roles.sans.overrides == []
    assert plex.roles.serif.family == "IBM Plex Serif"
    assert plex.roles.serif.variable_weight is False
    assert plex.roles.mono.family == "IBM Plex Mono"
    assert plex.roles.mono.variable_weight is False
    assert plex.roles.mono.feature_settings is None

    assert system.delivery == "system"
    assert all(
        not system.roles.by_name(role).has_remote_sources for role in ("sans", "serif", "mono")
    )

    assert noto.delivery == "cached"
    assert noto.roles.sans.family == "Noto Sans"
    assert noto.roles.serif.family == "Noto Serif"
    assert noto.roles.mono.family == "Google Sans Code"
    assert noto.roles.mono.feature_settings == '"ss01" 1'
    heading_map = dict(noto.headings.items())
    assert tuple(heading_map) == ("h1", "h2", "h3", "h4", "h5", "h6")
    assert all(spec.caps == "normal" for spec in heading_map.values())
    assert heading_map["h1"].style == "normal"
    assert heading_map["h2"].style == "auto"
    assert heading_map["h3"].style == "normal"
    assert heading_map["h4"].style == "italic"
    assert heading_map["h5"].style == "normal"
    assert heading_map["h6"].style == "italic"


def test_role_summary_surfaces_families_overrides_features_and_edits() -> None:
    assert format_fontset_role_summary(load_builtin_fontset("kpress")) == {
        "sans": "Source Sans 3",
        "serif": "PT Serif",
        "mono": "SF Mono (system)",
    }
    assert format_fontset_role_summary(load_builtin_fontset("hyperlegible")) == {
        "sans": "Atkinson Hyperlegible Next (0–9: Noto Sans 93.6%)",
        "serif": "Gelasio (97.6%)",
        "mono": "Google Sans Code (93.3%; ss01; w460)",
    }
    assert format_fontset_role_summary(load_builtin_fontset("public")) == {
        "sans": "Public Sans (0–9: Noto Sans 101.3%)",
        "serif": "Gelasio (103.4%)",
        "mono": "Google Sans Code (98.8%; w450)",
    }
    assert format_fontset_role_summary(load_builtin_fontset("hanken")) == {
        "sans": "Hanken Grotesk",
        "serif": "Charis SIL (101%)",
        "mono": "Google Sans Code (94.4%; w430)",
    }
    assert format_fontset_role_summary(load_builtin_fontset("plex")) == {
        "sans": "IBM Plex Sans",
        "serif": "IBM Plex Serif",
        "mono": "IBM Plex Mono",
    }
    assert format_fontset_role_summary(load_builtin_fontset("system")) == {
        "sans": "System sans",
        "serif": "System serif",
        "mono": "System mono",
    }

    stock_noto = load_builtin_fontset("noto")
    edited_noto = stock_noto.model_copy(deep=True)
    edited_noto.weights.sans_medium = 610
    edited_noto.features.mono_ligatures = True
    assert format_fontset_role_summary(edited_noto, edited=True, stock=stock_noto) == {
        "sans": "Noto Sans (custom weights)",
        "serif": "Noto Serif (w380)",
        "mono": "Google Sans Code (ss01; w410; ligatures)",
    }


def test_fontset_spec_composes_cleanly_inside_future_theme_model() -> None:
    class MockTheme(BaseModel):
        model_config = ConfigDict(extra="forbid")

        id: str
        fontset: str | FontsetSpec

    by_ref = MockTheme.model_validate({"id": "editorial", "fontset": "noto"})
    assert by_ref.fontset == "noto"

    noto_spec = load_builtin_fontset("noto").to_spec()
    inline = MockTheme.model_validate(
        {"id": "editorial-inline", "fontset": noto_spec.model_dump(mode="json")}
    )
    assert isinstance(inline.fontset, FontsetSpec)
    assert inline.fontset.roles.mono.feature_settings == '"ss01" 1'

    schema = MockTheme.model_json_schema()
    assert "FontsetSpec" in schema.get("$defs", {})


def test_yaml_and_json_fontset_documents_parse_identically() -> None:
    raw_yaml = load_builtin_fontset_text("noto")
    from_yaml = parse_fontset_text(raw_yaml)
    as_json = json.dumps(from_yaml.model_dump(mode="json", exclude_none=True), indent=2)
    from_json = parse_fontset_text(as_json)

    assert from_json.model_dump() == from_yaml.model_dump()
    assert from_json.sources_digest() == from_yaml.sources_digest()


def _base_dict(builtin_id: str = "noto") -> dict[str, Any]:
    parsed = yaml.safe_load(load_builtin_fontset_text(builtin_id))
    assert isinstance(parsed, dict)
    return parsed


@pytest.mark.parametrize(
    ("mutator", "expected_fragment"),
    [
        (lambda d: d.update({"unexpected_key": 1}), "extra"),
        (lambda d: d.update({"id": "../escape"}), "id"),
        (lambda d: d.update({"id": "UpperCase"}), "id"),
        (
            lambda d: d["roles"]["sans"].update({"google_css": "https://evil.example/css"}),
            "fonts.googleapis.com",
        ),
        (
            lambda d: d["roles"]["sans"].update(
                {"google_css": "http://fonts.googleapis.com/css2?family=Inter"}
            ),
            "fonts.googleapis.com",
        ),
        (
            lambda d: d["roles"]["mono"].update(
                {
                    "google_css": None,
                    "faces": [{"url": "https://evil.example/font.woff2", "weight": "400"}],
                }
            ),
            "allowlisted host",
        ),
        (
            lambda d: d["roles"]["mono"].update({"feature_settings": '"ss01" 1; color: red'}),
            "feature_settings",
        ),
        (lambda d: d["roles"]["mono"].update({"stretch": "500%"}), "stretch"),
        (
            lambda d: d["roles"]["mono"].update(
                {
                    "google_css": None,
                    "faces": [
                        {
                            "url": "https://cdn.jsdelivr.net/font.woff2",
                            "weight": "800 300",
                        }
                    ],
                }
            ),
            "lower bound",
        ),
        (lambda d: d["roles"]["sans"].update({"family": "Bad; color:red"}), "family"),
        (
            lambda d: d["roles"]["mono"].update(
                {
                    "faces": [{"url": "https://cdn.jsdelivr.net/font.woff2", "weight": "400"}],
                }
            ),
            "not both",
        ),
        (lambda d: d.update({"delivery": "system"}), "must not declare remote sources"),
    ],
)
def test_invalid_fontset_documents_are_rejected(mutator: Any, expected_fragment: str) -> None:
    doc = _base_dict("noto")
    mutator(doc)
    fontset, errors = validate_fontset_text(yaml.safe_dump(doc, sort_keys=False))
    assert fontset is None
    assert errors
    assert any(expected_fragment.lower() in err.lower() for err in errors), errors


def test_cached_fontset_without_any_remote_sources_is_rejected() -> None:
    doc = _base_dict("system")
    doc["delivery"] = "cached"
    with pytest.raises(ValidationError, match="at least one remote role"):
        parse_fontset_text(yaml.safe_dump(doc, sort_keys=False))


def test_oversized_fontset_document_is_rejected() -> None:
    oversized = load_builtin_fontset_text("system") + "\n# " + ("x" * FONTSET_MAX_BYTES)
    fontset, errors = validate_fontset_text(oversized)
    assert fontset is None
    assert any("maximum size" in err for err in errors)


def test_url_allowlist_rejects_bad_ports_control_chars_and_malformed_ipv6() -> None:
    from metabrowser.fonts.schema import ResolvedFontFace, is_allowed_font_url

    assert is_allowed_font_url("https://fonts.googleapis.com/css2?family=Noto+Sans")
    assert is_allowed_font_url("https://fonts.googleapis.com:443/css2")
    assert not is_allowed_font_url("https://fonts.googleapis.com:8443/css2")
    assert not is_allowed_font_url("https://fonts.googleapis.com:99999/css2")
    assert not is_allowed_font_url("https://fonts.googleapis.com:notaport/css2")
    assert not is_allowed_font_url("https://fonts.googleapis.com/css2\r\nX-Hdr: 1")
    assert not is_allowed_font_url(" https://fonts.googleapis.com/css2")
    assert not is_allowed_font_url("https://[bad/css2")

    # CSS Fonts 4 variable weights up to 1000 are accepted; CSS injection in manifest is refused.
    face = ResolvedFontFace(
        role="sans",
        weight="100 1000",
        style="normal",
        unicode_range="U+0000-00FF, U+0131",
        stretch="75% 125%",
        sha256="a" * 64,
        size_bytes=128,
        source_url="https://fonts.gstatic.com/s/dmsans/v1.woff2",
    )
    assert face.weight == "100 1000"
    with pytest.raises(ValidationError):
        ResolvedFontFace(
            role="sans",
            weight="400",
            style="normal",
            unicode_range="; } body { background: url(https://evil.example/x); } /*",
            sha256="a" * 64,
            size_bytes=128,
            source_url="https://fonts.gstatic.com/s/dmsans/v1.woff2",
        )
    with pytest.raises(ValidationError):
        ResolvedFontFace(
            role="sans",
            weight="400",
            style="normal",
            stretch="100% /*",
            sha256="a" * 64,
            size_bytes=128,
            source_url="https://fonts.gstatic.com/s/dmsans/v1.woff2",
        )


def test_glyph_override_validation_rejects_missing_source_and_bad_size_adjust() -> None:
    from metabrowser.fonts import FontGlyphOverrideSpec

    ok = FontGlyphOverrideSpec(
        family="Noto Sans",
        unicode_range="U+0030-0039",
        size_adjust="93.6%",
        google_css="https://fonts.googleapis.com/css2?family=Noto+Sans:wght@400&display=swap",
    )
    assert ok.size_adjust == "93.6%"

    with pytest.raises(ValidationError):
        FontGlyphOverrideSpec(family="Noto Sans", unicode_range="U+0030-0039")

    with pytest.raises(ValidationError):
        FontGlyphOverrideSpec(
            family="Noto Sans",
            unicode_range="U+0030-0039",
            size_adjust="10%",
            google_css="https://fonts.googleapis.com/css2?family=Noto+Sans:wght@400&display=swap",
        )
