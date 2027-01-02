"""SPA-side tests for logical-extension propagation + compression badge.

Mirrors the textual-assertion pattern used in ``test_browser_v2``: load
``app.js`` as text and assert the relevant helpers and dispatch sites
exist. No JS runtime in the test environment.
"""

from __future__ import annotations

from metabrowser import server as proc_browser
from metabrowser.gz_io import CODECS
from metabrowser.settings import client_settings_dict


def _app_js() -> str:
    return proc_browser.STATIC_DIR.joinpath("app.js").read_text()


def _view_header_js() -> str:
    return proc_browser.STATIC_DIR.joinpath("view-header.js").read_text()


def _styles_css() -> str:
    return proc_browser.STATIC_DIR.joinpath("styles.css").read_text()


# ── Helpers exist ─────────────────────────────────────────────────


def test_tree_uses_server_logical_ext_metadata() -> None:
    js = _app_js()
    assert "node.logical_ext" in js
    assert 'data-logical-ext="' in js


def test_get_logical_name_uses_injected_compression_codecs() -> None:
    js = _app_js()
    assert "function getLogicalName(entry" in js
    assert "entry?.compressed" in js
    assert "COMPRESSION_CODECS" in js
    codecs = client_settings_dict()["COMPRESSION_CODECS"]
    assert set(codecs) == {codec.name for codec in CODECS.values()}
    for codec in CODECS.values():
        assert codecs[codec.name] == {
            "suffix": codec.suffix,
            "glyph": codec.glyph,
            "label": codec.label,
        }


# ── Dispatch sites use logical name ───────────────────────────────


def test_tree_emit_uses_logical_name_for_icon_dispatch() -> None:
    """`getFileIcon(getLogicalName(node, ...))`, not `getFileIcon(node.name)`."""
    js = _app_js()
    assert "getFileIcon(getLogicalName(node" in js
    # Make sure the old direct call site is gone (would re-introduce
    # the .gz-classifies-wrong bug).
    assert "getFileIcon(node.name)" not in js


# ── Badge rendering ───────────────────────────────────────────────


def test_tree_emit_adds_compressed_class_and_format_aware_badge() -> None:
    js = _app_js()
    assert 'compressed ? " is-compressed" : ""' in js
    assert 'node.compression || "compressed"' in js
    assert "compression-badge" in js


def test_tree_emit_attaches_data_logical_ext_attr_when_present() -> None:
    """Server-attached `logical_ext` must round-trip into the DOM so
    prefetch + future scripts can read it."""
    js = _app_js()
    assert 'data-logical-ext="' in js


def test_render_badges_and_header_expose_compressed_metadata() -> None:
    """Preview-pane file header gets a codec badge, uncompressed size when
    known, and a raw download link whenever ``compressed: true``."""
    js = _view_header_js()
    assert "if (data?.compressed)" in js
    assert "badge-compressed" in js
    assert "file-header-uncompressed" in js
    assert "file-header-raw-download" in js
    assert "raw=1" in js


# ── CSS ───────────────────────────────────────────────────────────


def test_styles_define_compression_badge_overlay() -> None:
    css = _styles_css()
    assert ".tree-item-icon.is-compressed" in css
    assert ".compression-badge" in css
    # Uses real tokens already in this codebase (not the placeholder
    # names from the first-draft spec sketch).
    assert "var(--font-mono)" in css[css.index(".compression-badge") :]
    assert "var(--muted)" in css[css.index(".compression-badge") :]


def test_styles_define_file_header_compressed_badge() -> None:
    css = _styles_css()
    assert ".badge-compressed" in css
