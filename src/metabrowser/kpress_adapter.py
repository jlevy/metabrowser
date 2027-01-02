"""Thin boundary between Metabrowser and the KPress runtime package.

KPress is imported on first use rather than at module load, which is a
deliberate exception to this package's ordinary import style and is confined to
this module.

The reason is measured. Importing `metabrowser.server` costs about 345 ms, of
which KPress and its rendering stack are the single largest contributor, and
every `metab` invocation pays it -- `--help`, `--walk`, and every `--api` route
included. Only three surfaces need the runtime: `/api/kpress/render`,
`/api/kpress/export`, and `/kpress-static/*`. The browser shell needs two KPress
asset URLs, but their public shape -- a stamp of the package's files, then its
version -- can be built from the files and the distribution metadata without
importing the renderer. Serve resolves those unconditional
assets before Uvicorn starts; non-serve modes and data routes do not pay for a
renderer they never use.

The exception is narrow on purpose. Deferring an import trades a startup cost
for a first-call cost and hides an unavailable dependency until run time, so it
earns its place only where the saving is measured and the dependency is heavy
and genuinely optional to most callers. Do not copy this pattern without those
three things; see `docs/dev-workflow.md`.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass
from functools import cache, lru_cache
from html import escape
from importlib.metadata import version as distribution_version
from importlib.util import find_spec
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, Literal, TypedDict, cast
from urllib.parse import quote

from metabrowser import encoded_assets
from metabrowser.asset_stamps import MAX_PREPARED_STYLESHEET_BYTES, StampedTree, TreeStamp
from metabrowser.http_caching import editable_install
from metabrowser.kpress_fences import MarkedMarkdown, mark_fences
from metabrowser.table_breaks import insert_table_cell_breaks

if TYPE_CHECKING:
    # Annotations only. `from __future__ import annotations` makes these
    # strings at run time, so naming them costs nothing.
    from kpress.format.model import DiagramMode
    from kpress.models import KPressAsset, KPressExportRequest
    from markdown_it.token import Token


# Resolved on first use and cached here. This stays a module attribute rather
# than a local inside `_runtime` because it is the seam the KPress tests
# substitute: `monkeypatch.setattr(kpress_adapter, "_kpress_runtime", fake)`
# works exactly as it did when the import was at module level.
_kpress_runtime: Any = None


def _runtime() -> Any:
    """The KPress runtime, imported on first call. See the module docstring."""

    global _kpress_runtime
    if _kpress_runtime is None:
        from kpress import runtime

        _kpress_runtime = runtime
    return _kpress_runtime


# Whether KPress renders in this context highlight fenced code. Pygments' lexers can cost
# far more than their input's size: review G of #348 found 15 of 594 quadratic in a
# line's length (48 KB of `devicetree` took 79 s) and the shell session prompt pattern
# cubic (one 1.6 KB `console` line took 12 s), which no estimate over the text bounds. A
# render of Markdown an untrusted author wrote therefore asks for plain code: each fence
# escaped, as KPress shows one that names no language.
_PLAIN_CODE: ContextVar[bool] = ContextVar("kpress_plain_code", default=False)
_FENCE_IDS: ContextVar[frozenset[str]] = ContextVar("kpress_fence_ids", default=frozenset())
_fence_renderer_installed = False
_fence_renderer_lock = threading.Lock()


def _install_fence_renderer() -> None:
    """Wrap KPress’s fence rule for host markers and its highlighter for inert rendering.

    KPress has no option for it, and its fences call
    ``kpress.format.markdown._highlight_code``, so that function is wrapped. A KPress
    without it raises :class:`KPressRenderError`, so a render that asked for plain code
    fails rather than highlighting.
    """
    global _fence_renderer_installed
    with _fence_renderer_lock:
        if _fence_renderer_installed:
            return
        from kpress.format import markdown as kpress_markdown

        highlight = getattr(kpress_markdown, "_highlight_code", None)
        if not callable(highlight):
            raise KPressRenderError("this KPress has no fence highlighter to turn off")

        def highlight_unless_plain(code: str, language: str) -> str:
            return escape(code) if _PLAIN_CODE.get() else str(highlight(code, language))

        kpress_markdown._highlight_code = highlight_unless_plain  # pyright: ignore[reportPrivateUsage]
        render_fence = kpress_markdown._render_fence  # pyright: ignore[reportPrivateUsage]

        def render_marked_fence(token: Token, *, diagrams: DiagramMode) -> str:
            html = render_fence(token, diagrams=diagrams)
            marker = token.info.rsplit(maxsplit=1)[-1] if token.info.strip() else ""
            if marker in _FENCE_IDS.get():
                return html.replace("</code></pre>", f'<a href="#{marker}"></a></code></pre>', 1)
            return html

        kpress_markdown._render_fence = render_marked_fence  # pyright: ignore[reportPrivateUsage]
        _fence_renderer_installed = True


# Keep the top-level section spine visible while scroll-follow opens the active branch.
_TOC_COLLAPSE_DEPTH = 1

# Lower than KPress's defaults (7 headings, 800 words) so repository READMEs (such
# as Metabrowser's own 9-heading, ~797-word README.md) and 5-section guides show a
# table of contents while short notes (<= 4 headings or < 400 words) stay uncluttered.
TOC_MIN_HEADINGS: Final[int] = 5
TOC_MIN_WORDS: Final[int] = 400


class DocumentOptions(TypedDict):
    host: str
    show_doc_header: bool
    toc_min_headings: int
    toc_min_words: int
    toc_collapse_depth: int
    diagrams: Literal["mermaid"]


def document_options() -> DocumentOptions:
    """Reading policy shared by the dynamic view and standalone KPress pages."""
    return DocumentOptions(
        host="metabrowser",
        show_doc_header=False,
        toc_min_headings=TOC_MIN_HEADINGS,
        toc_min_words=TOC_MIN_WORDS,
        toc_collapse_depth=_TOC_COLLAPSE_DEPTH,
        # Mermaid fences draw as diagrams and SVG fences stay highlighted code.
        diagrams="mermaid",
    )


# These two package assets are unconditional browser-shell dependencies. Serve
# resolves them before Uvicorn starts so their first requests do not pay the
# deferred KPress import while inventory startup is competing for the CPU.
_BROWSER_SHELL_STYLESHEET = "css/style-tokens.css"
_BROWSER_SHELL_ASSET_PATHS = (
    "fonts/source-sans-3-latin-wght-normal.woff2",
    _BROWSER_SHELL_STYLESHEET,
)


@dataclass(frozen=True)
class _PreparedStylesheet:
    path: str
    stamp: TreeStamp
    asset: KPressAsset


_prepared_stylesheet: _PreparedStylesheet | None = None
_static_root_overridden = False


class KPressRenderError(RuntimeError):
    """Raised when KPress is present but cannot render the requested input."""


class KPressInvalidRequestError(ValueError):
    """Raised when a KPress request is malformed (e.g. unknown print profile)."""


class KPressAssetNotFoundError(FileNotFoundError):
    """Raised when a KPress package asset path is missing or unsafe."""


# The `error` of a `kpress_render_error` answer, on a folder and a pin alike: what the
# Document view says (docs/design-system-messages.md). The route's `detail`, `max_size`,
# and `diagnostics` say which bound or which part of the request it was.
RENDER_FAILED_MESSAGE: Final = "This document could not be rendered."
RENDER_TOO_LARGE_MESSAGE: Final = "This document is too large to render."
RENDER_TEXT_ONLY_MESSAGE: Final = "Only a text file can be rendered as a document."


__all__ = [
    "KPressAssetNotFoundError",
    "KPressInvalidRequestError",
    "KPressRenderError",
    "TOC_MIN_HEADINGS",
    "TOC_MIN_WORDS",
    "build_export_request",
    "clear_render_cache",
    "document_options",
    "document_stylesheets",
    "export_kpress_document",
    "get_kpress_static_asset",
    "inert_render",
    "kpress_asset_prefix_settled",
    "kpress_asset_url_prefix",
    "kpress_stamp_is_current",
    "kpress_static_url",
    "prepare_browser_assets",
    "prepared_browser_stylesheet",
    "render_kpress_view",
    "set_kpress_static_root_for_tests",
]


# The KPress modules that draw Mermaid diagrams: the renderer and its controls, and the
# modules they import by relative URL. The page imports the first two as module bundles
# (server.py, `kpress-diagrams` and `kpress-diagram-controls`), and an untrusted page's
# policy admits exactly these (capabilities.untrusted_shell_csp). KPress publishes the
# list as `kpress.contract.PUBLIC_DIAGRAM_SCRIPT_MODULES`; a shell page names it without
# importing KPress, so tests/test_kpress_dependency_contract.py pins the copy.
DIAGRAM_MODULES: Final = (
    "js/diagrams.js",
    "js/diagram-controls.js",
    "js/runtime.js",
    "js/icons.js",
)


def kpress_static_url(rel_path: str, *, prefix: str | None = None) -> str:
    """Content-keyed URL for a KPress static asset (e.g. a vendored font).

    Matches the URL embedded documents request, so chrome that preloads or links
    the same asset shares one download and cache entry instead of fetching a
    second copy. KPress defines this public path as
    ``<asset_url_prefix>v<distribution-version>/<quoted-path>``, and the prefix
    Metabrowser gives it is :func:`kpress_asset_url_prefix`. Building that small
    contract here keeps the shell from importing the renderer; the host
    integration test compares it with KPress' own helper so an upstream change
    cannot drift silently. *prefix* is one :func:`kpress_asset_url_prefix` already
    returned, for a page that names several assets.
    """

    base = kpress_asset_url_prefix() if prefix is None else prefix
    return f"{base}{_kpress_version_segment()}/{quote(rel_path.lstrip('/'))}"


@cache
def _kpress_version_segment() -> str:
    """The version segment KPress puts after the prefix, without importing its runtime."""

    return f"v{distribution_version('kpress')}"


@cache
def _kpress_tree() -> StampedTree | None:
    """The KPress package's files, located without importing it.

    The stamp covers every non-Python file under the package, so it needs nothing of how
    KPress lays out its assets; an upgrade, or an edit in an editable KPress, moves it.
    """

    spec = find_spec("kpress")
    locations = list(spec.submodule_search_locations or []) if spec is not None else []
    if not locations:
        return None
    return StampedTree(Path(locations[0]), live=editable_install("kpress"))


def kpress_asset_url_prefix() -> str:
    """The ``asset_url_prefix`` KPress renders with: ``/kpress-static/@<digest>/``.

    The digest names the KPress tree's contents (:mod:`metabrowser.asset_stamps`), so
    its CSS and JS can be kept without revalidation, which the version alone did not
    allow: an editable KPress serves changed bytes under the same version. KPress puts
    its version segment after it, and its stylesheets and modules reach their fonts and
    imports by relative URL, so everything under it inherits the digest. A KPress that
    cannot be stamped keeps the plain prefix, whose answers are revalidated.
    """

    tree = _kpress_tree()
    stamp = tree.stamp() if tree is not None else None
    return "/kpress-static/" if stamp is None else f"/kpress-static/@{stamp.digest}/"


def kpress_asset_prefix_settled() -> bool:
    """Whether :func:`kpress_asset_url_prefix` would return without touching the disk."""

    tree = _kpress_tree()
    return tree is None or tree.settled


def kpress_stamp_is_current(digest: str | None, body: bytes) -> bool:
    """Whether *body*, requested under ``@<digest>``, is what that stamp names now.

    KPress resolves the file itself, so the check is on the bytes: they must be among the
    files the current stamp was taken from.
    """

    tree = _kpress_tree()
    stamp = tree.latest() if tree is not None and digest is not None else None
    return stamp is not None and stamp.digest == digest and stamp.holds_content(body)


def clear_render_cache() -> None:
    """Clear KPress' in-process render cache."""

    _runtime().clear_render_cache()


def set_kpress_static_root_for_tests(path: Path | None) -> None:
    """Override KPress static asset root for route tests."""

    global _prepared_stylesheet, _static_root_overridden
    _prepared_stylesheet = None
    _static_root_overridden = path is not None
    _runtime().set_static_root_for_tests(path)


def render_kpress_view(
    *,
    source_text: str,
    source_path: str,
    kind: str,
    view: str,
    ext: str,
    mtime_hash: str,
    size: int,
    frontmatter: dict[str, Any] | None = None,
    frontmatter_error: str | None = None,
    profile: str | None = None,
    include_toc: Literal["auto", "on", "off"] = "auto",
    plain_code: bool = False,
    fence_origin: bytes | None = None,
    asset_url_prefix: str | None = None,
) -> dict[str, Any]:
    """Render a Metabrowser file through KPress.

    ``include_toc="off"`` suppresses the table of contents for a document embedded where it
    is not the page's own, such as the Markdown of a pull request's record and snapshot
    (``builtin_plugins/github``). ``plain_code`` shows fenced code escaped rather than
    highlighted (see :data:`_PLAIN_CODE`). ``asset_url_prefix`` defaults to
    :func:`kpress_asset_url_prefix`; KPress keeps renders by it, so a render made under an
    older stamp never answers for the current one.
    """

    runtime = _runtime()
    marked = (
        mark_fences(source_text, fence_origin, mtime_hash)
        if fence_origin is not None
        else MarkedMarkdown(source_text, ())
    )
    if plain_code or marked.placements:
        _install_fence_renderer()
    # Keep KPress’s cached plain and highlighted renders separate.
    request = runtime.KPressRenderRequest(
        source_text=marked.source,
        source_path=source_path,
        kind=kind,
        view=view,
        ext=ext,
        mtime_hash=f"{mtime_hash}:plain-code" if plain_code else mtime_hash,
        size=size,
        frontmatter=frontmatter or {},
        frontmatter_error=frontmatter_error,
        profile=profile,
        include_theme_resolver=False,
        **document_options(),
        asset_url_prefix=kpress_asset_url_prefix()
        if asset_url_prefix is None
        else asset_url_prefix,
        include_toc=include_toc,
    )
    ids = _FENCE_IDS.set(frozenset(p["id"] for p in marked.placements))
    plain = _PLAIN_CODE.set(plain_code)
    try:
        result = _separate_sanitizer_diagnostics(
            cast("dict[str, Any]", runtime.render_view(request))
        )
        html = result.get("html")
        if isinstance(html, str):
            broken_html = insert_table_cell_breaks(html)
            if broken_html is not html:
                result = {**result, "html": broken_html}
        if marked.placements and result.get("profile") == "document":
            result = {
                **result,
                "structured_fences": list(marked.placements),
                "fence_revision": mtime_hash,
            }
        return result
    except runtime.KPressInvalidRequestError as exc:
        raise KPressInvalidRequestError(str(exc)) from exc
    except runtime.KPressRenderError as exc:
        raise KPressRenderError(str(exc)) from exc
    finally:
        _PLAIN_CODE.reset(plain)
        _FENCE_IDS.reset(ids)


# KPress's diagnostic types for raw HTML its sanitizer removed: `html_sanitized_tag`,
# `html_sanitized_attribute`, and the catch-all `html_sanitized`.
_SANITIZER_DIAGNOSTIC_PREFIX = "html_sanitized"


def is_sanitizer_diagnostic(diagnostic: object) -> bool:
    """Whether *diagnostic* records raw HTML that KPress's sanitizer removed."""

    if not isinstance(diagnostic, dict):
        return False
    kind = cast("dict[str, Any]", diagnostic).get("type")
    return isinstance(kind, str) and kind.startswith(_SANITIZER_DIAGNOSTIC_PREFIX)


def _separate_sanitizer_diagnostics(rendered: dict[str, Any]) -> dict[str, Any]:
    """*rendered* with its sanitizer diagnostics moved to ``sanitizer_diagnostics``.

    ``diagnostics`` is what the reader's Diagnostics disclosure shows: faults in the
    document, such as a broken anchor, a missing footnote, or unparseable front
    matter. A sanitizer diagnostic is not one. It records that KPress removed a
    `<script>` or a `javascript:` link, which is the safe outcome and what GitHub,
    for which most of these documents are written, does without a word. So it is kept
    apart, for `--api` and debugging, rather than shown above the document.

    A new mapping: KPress keeps renders, and this one must not change what it keeps.
    """

    diagnostics = rendered.get("diagnostics")
    items = cast("list[object]", diagnostics) if isinstance(diagnostics, list) else []
    return {
        **rendered,
        "diagnostics": [item for item in items if not is_sanitizer_diagnostic(item)],
        "sanitizer_diagnostics": [item for item in items if is_sanitizer_diagnostic(item)],
    }


def get_kpress_static_asset(rel_path: str) -> KPressAsset:
    """Read a safe KPress package static asset."""

    runtime = _runtime()
    try:
        return runtime.get_static_asset(rel_path)
    except runtime.KPressAssetNotFoundError as exc:
        raise KPressAssetNotFoundError(str(exc)) from exc


def prepared_browser_stylesheet(path: str) -> KPressAsset | None:
    """The installed shell stylesheet at its exact prepared address, without I/O.

    Installed package trees stay fixed for the process, as their stamps do. An
    editable tree, an old stamp, and every other path still use KPress's reader.
    """

    prepared = _prepared_stylesheet
    if prepared is None or path != prepared.path:
        return None
    tree = _kpress_tree()
    if tree is None or tree.live or tree.latest() is not prepared.stamp:
        return None
    return prepared.asset


def prepare_browser_assets(*, precompress: bool) -> None:
    """Initialize KPress and resolve the browser shell's required assets.

    Serve calls this before Uvicorn starts. Other CLI modes keep the deferred
    runtime boundary and pay no KPress renderer import cost. The package's asset
    stamp is taken here too, so the first page does not wait for its files to be
    read. Keep its token stylesheet and, for compressed delivery, its gzip bytes
    too: that request then needs neither a file read nor a worker dispatch while
    the inventory is running. Retention uses the same bound as the core stylesheet.
    """

    global _prepared_stylesheet
    _prepared_stylesheet = None
    assets = {rel: get_kpress_static_asset(rel) for rel in _BROWSER_SHELL_ASSET_PATHS}
    prefix = kpress_asset_url_prefix()
    tree = _kpress_tree()
    if _static_root_overridden or tree is None or tree.live:
        return
    stamp = tree.latest()
    stylesheet = assets[_BROWSER_SHELL_STYLESHEET]
    if (
        stamp is None
        or len(stylesheet.content) > MAX_PREPARED_STYLESHEET_BYTES
        or not stamp.holds_content(stylesheet.content)
    ):
        return
    encoded_assets.ENCODED_ASSETS.prepare(
        f"kpress:{stylesheet.etag}", stylesheet.content, precompress=precompress
    )
    path = kpress_static_url(_BROWSER_SHELL_STYLESHEET, prefix=prefix).removeprefix(
        "/kpress-static/"
    )
    _prepared_stylesheet = _PreparedStylesheet(path, stamp, stylesheet)


def build_export_request(**kwargs: Any) -> KPressExportRequest:
    """Construct a KPress static-export request.

    The model is imported here rather than named at module scope because it is
    constructed, not merely annotated -- the distinction the deferred import in
    this module has to respect.
    """

    from kpress.models import KPressExportRequest as _KPressExportRequest

    return _KPressExportRequest(**kwargs)


def export_kpress_document(request: KPressExportRequest) -> dict[str, object]:
    """Delegate static export requests to KPress publisher APIs.

    The publish pipeline raises ``KPressPublishError`` (and subclasses like the
    optimizer/missing-dependency errors), which is a sibling of
    ``KPressRenderError`` rather than a subclass — so it is translated explicitly
    here to the adapter's render-error type, which the export route maps to a 502
    rather than letting it surface as an unstructured 500.
    """

    runtime = _runtime()
    try:
        return cast("dict[str, object]", runtime.export_document(request))
    except runtime.KPressInvalidRequestError as exc:
        raise KPressInvalidRequestError(str(exc)) from exc
    except (runtime.KPressPublishError, runtime.KPressRenderError) as exc:
        raise KPressRenderError(str(exc)) from exc


# KPress's table of contents -- its toggle, backdrop, and nav -- sits in the layout ahead
# of the prose, where nothing the document wrote can be: titles in it are escaped.
_KPRESS_PROSE = '<div class="kpress-prose'
_KPRESS_TOC = re.compile(r"<button\b[^>]*\bdata-kpress-toc-toggle\b.*?</nav>", re.DOTALL)
# KPress's front-matter error notice, ahead of the layout: the sentence the server handed
# it, escaped. The allowlist drops its box and keeps its title and sentence, run together
# with no space between them ahead of the prose, so the page draws the notice from the
# render's `frontmatter_error` diagnostic instead (builtin_plugins/markdown/inert-render.js).
_KPRESS_FRONTMATTER_ERROR = re.compile(
    r'<aside class="kpress-frontmatter-error"[^>]*>.*?</aside>', re.DOTALL
)
_KPRESS_FRONTMATTER_DISCLOSURE = re.compile(r'<details\s+class="kpress-frontmatter(?:\s[^"]*)?"')


def _without_kpress_toc(html: str) -> tuple[str, bool]:
    """*html* without KPress's table of contents or front-matter error notice, and whether
    it had a table of contents."""

    prose = html.find(_KPRESS_PROSE)
    if prose < 0:
        return html, False
    chrome, found = _KPRESS_TOC.subn("", html[:prose], count=1)
    chrome = _KPRESS_FRONTMATTER_ERROR.sub("", chrome, count=1)
    return chrome + html[prose:], found > 0


def _anchored_headings(headings: object, anchors: dict[str, str]) -> list[dict[str, Any]]:
    """KPress's table-of-contents entries, each pointing at its heading's anchor; an entry
    whose heading has none is left out."""

    entries: list[dict[str, Any]] = []
    for entry in cast("list[object]", headings) if isinstance(headings, list) else []:
        if not isinstance(entry, dict):
            continue
        href = str(cast("dict[str, object]", entry).get("href") or "")
        anchor = anchors.get(href[1:]) if href.startswith("#") else None
        if anchor is not None:
            entries.append({**cast("dict[str, Any]", entry), "href": f"#{anchor}"})
    return entries


def _assets_loading(assets: dict[str, Any], loading: frozenset[str]) -> dict[str, Any]:
    """*assets*, a KPress asset manifest, keeping only entries loaded one of these ways."""

    kept = [
        asset
        for asset in cast("list[object]", assets.get("assets") or [])
        if isinstance(asset, dict) and asset.get("loading") in loading
    ]
    return {key: value for key, value in assets.items() if key not in {"assets", "import_map"}} | {
        "assets": kept
    }


def document_stylesheets(*, asset_url_prefix: str | None = None) -> dict[str, Any]:
    """The manifest of KPress's stylesheets, for prose a page sets in a KPress article itself.

    What KPress lists for an empty document, so no text chooses what a page loads, and
    stylesheets alone: nothing in it runs. A page gives it to ``loadKpressAssets``. One
    render per asset stamp, so once per process in a release.
    """

    return _document_stylesheets(
        kpress_asset_url_prefix() if asset_url_prefix is None else asset_url_prefix
    )


# A live KPress tree moves its stamp at each edit; the last few are enough to keep.
@lru_cache(maxsize=4)
def _document_stylesheets(asset_url_prefix: str) -> dict[str, Any]:
    rendered = render_kpress_view(
        source_text="",
        source_path="document-stylesheets.md",
        kind="markdown",
        view="document",
        ext=".md",
        mtime_hash="document-stylesheets",
        size=0,
        include_toc="off",
        asset_url_prefix=asset_url_prefix,
    )
    return _assets_loading(cast("dict[str, Any]", rendered["assets"]), frozenset({"stylesheet"}))


def inert_render(
    rendered: dict[str, Any],
    *,
    rewrite_local: Callable[[str, bool], str | None] | None = None,
    allow_images: bool = True,
) -> dict[str, Any]:
    """*rendered* for a page that must not trust it: allowlisted HTML and no scripts.

    Under the untrusted profile (active content off) a document's author is not the
    reader's to trust: its HTML is reduced to :mod:`metabrowser.inert_html`'s allowlist,
    references inside the document kept for the page to resolve, and every KPress
    script leaves the asset list -- KPress adds entry points for what a document
    contains, such as a video popover, and the document must not choose what the page
    loads. Stylesheets stay, and so does KPress's reading type. ``inert`` tells the page
    to apply the same allowlist again before inserting the HTML.

    KPress's table of contents leaves the HTML too, since its script cannot run; ``toc``
    says whether KPress drew one, and the model's ``headings`` -- its entries -- point at
    the headings' ``user-content-`` anchors, for the page to draw its own from them. So
    does its front-matter error notice, whose box the allowlist cannot keep; the page draws
    it from the ``frontmatter_error`` diagnostic, which stays.

    *rewrite_local* is passed to :func:`~metabrowser.inert_html.harden_document`: a page
    that shows a document from outside the served tree, such as a pull request's rendered
    Markdown, gives it to write each reference inside the document as an address there.
    """

    from metabrowser.inert_html import harden_document

    inert = dict(rendered)
    html, inert["toc"] = _without_kpress_toc(str(rendered.get("html", "")))
    prose = html.find(_KPRESS_PROSE)
    if prose >= 0 and _KPRESS_FRONTMATTER_DISCLOSURE.search(html, 0, prose):
        inert["frontmatter_disclosure"] = True
    inert["html"], anchors = harden_document(
        html, rewrite_local=rewrite_local, allow_images=allow_images
    )
    assets = rendered.get("assets")
    if isinstance(assets, dict):
        inert["assets"] = _assets_loading(
            cast("dict[str, Any]", assets), frozenset({"stylesheet", "resource"})
        )
    inert["widgets"] = {}
    model = rendered.get("model")
    if isinstance(model, dict):
        model = cast("dict[str, Any]", model)
        inert["model"] = {
            **model,
            "headings": _anchored_headings(model.get("headings"), anchors),
            "widgets": {},
        }
    inert["inert"] = True
    return inert
