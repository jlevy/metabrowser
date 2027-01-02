"""Build the static site offline from Markdown, the app, and reviewed media."""

import argparse
import json
import multiprocessing
import os
import posixpath
import re
import sys
from collections.abc import Mapping
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from hashlib import sha256
from html import escape, unescape
from html.parser import HTMLParser
from pathlib import Path
from string import Template
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

import kpress
import yaml
from kpress.format import (
    AssetManifest,
    DocumentInput,
    DocumentTree,
    RenderOptions,
    materialize_package_assets,
    parse_markdown,
    render_page,
)

from metabrowser.fonts import (
    compile_fontset_css,
    load_builtin_fontset,
    load_builtin_fontset_text,
)
from metabrowser.fonts.cache import packaged_yaml_digest, parse_manifest_bytes
from metabrowser.fonts.schema import ResolvedFontFace
from metabrowser.kpress_adapter import document_options, kpress_asset_url_prefix
from metabrowser.settings import DOC_MAX_CHARS_DEFAULT
from metabrowser.table_breaks import insert_table_cell_breaks
from website import visuals
from website.manuals import (
    MANUAL_DESCRIPTIONS,
    MANUAL_TITLE_OVERRIDES,
    MANUALS,
    NAV_GROUPS,
    REPO,
    REPO_INDEX_ROUTE,
    REPO_INDEX_SOURCE,
    FeatureCard,
    QuickStart,
    RepoMirrorPlan,
    discover_repo_mirrors,
    extract_markdown_title,
    published_macos_release,
    quick_start,
    readme_built_for_note_html,
    readme_built_for_note_markdown,
    readme_feature_bullets,
    readme_feature_cards,
    readme_intro_html,
    readme_intro_markdown,
    readme_intro_paragraphs,
    readme_sections,
    relative_href,
    render_directory_index_markdown,
    render_repo_breadcrumb,
    render_repo_index_markdown,
    render_sidebar,
    render_stub_markdown,
    rewrite,
    rewrite_markdown,
    strip_yaml_frontmatter,
)

SITE = Path(__file__).resolve().parent
ROOT = SITE.parent
APP = ROOT / "src/metabrowser"
HOME = "website/index.md"
PUBLIC_REPO_EXAMPLES_NOTE = (
    "Pass any public GitHub URL to `uvx` or `metab open` "
    "(requires Git; macOS, Linux, or WSL for GitHub URLs; no `gh` sign-in needed for public clones). "
    "The first run mirrors the repository locally; subsequent opens are instant."
)
_CF_TOKEN_RE = re.compile(r"^[A-Za-z0-9]{16,64}$")
_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_GOATCOUNTER_CODE_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_DEFAULT_UMAMI_SRC = "https://cloud.umami.is/script.js"


def analytics_head_html(env: Mapping[str, str] | None = None) -> str:
    """Return an optional cookieless, deferred analytics script tag from build env vars.

    Returns ``""`` when no analytics provider is configured so local builds, tests, and
    checked-in source stay offline and free of third-party tokens.
    """
    source = os.environ if env is None else env
    cf_token = source.get("METABROWSER_CF_ANALYTICS_TOKEN", "").strip()
    umami_id = source.get("METABROWSER_UMAMI_WEBSITE_ID", "").strip()
    goat_code = source.get("METABROWSER_GOATCOUNTER_CODE", "").strip()
    configured = [
        name
        for name, val in (("cloudflare", cf_token), ("umami", umami_id), ("goatcounter", goat_code))
        if val
    ]
    if not configured:
        return ""
    if len(configured) > 1:
        raise ValueError(
            f"Configure at most one analytics provider, found: {', '.join(configured)}"
        )
    if cf_token:
        if not _CF_TOKEN_RE.fullmatch(cf_token):
            raise ValueError("Invalid METABROWSER_CF_ANALYTICS_TOKEN format")
        beacon = json.dumps({"token": cf_token})
        return (
            '<script defer src="https://static.cloudflareinsights.com/beacon.min.js" '
            f"data-cf-beacon='{beacon}'></script>\n"
        )
    if umami_id:
        if not _UUID_RE.fullmatch(umami_id):
            raise ValueError("Invalid METABROWSER_UMAMI_WEBSITE_ID format (expected UUID)")
        umami_src = (
            source.get("METABROWSER_UMAMI_SRC", _DEFAULT_UMAMI_SRC).strip() or _DEFAULT_UMAMI_SRC
        )
        parsed = urlsplit(umami_src)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or any(ch.isspace() or ord(ch) < 0x20 for ch in umami_src)
        ):
            raise ValueError("METABROWSER_UMAMI_SRC must be an https:// URL without credentials")
        return (
            f'<script defer src="{escape(umami_src)}" '
            f'data-website-id="{escape(umami_id)}"></script>\n'
        )
    if not _GOATCOUNTER_CODE_RE.fullmatch(goat_code):
        raise ValueError("Invalid METABROWSER_GOATCOUNTER_CODE format")
    return (
        f'<script data-goatcounter="https://{goat_code}.goatcounter.com/count" '
        'async src="https://gc.zgo.at/count.js"></script>\n'
    )


def releases_manifest(root: Path | None = None) -> dict[str, object]:
    """Build the static ``releases.json`` manifest from the promoted macOS release record."""
    release = published_macos_release(root)
    tag = f"macos-v{release.version}"
    return {
        "schema_version": 1,
        "macos": {
            "latest": release.version,
            "minimum_cli": release.minimum_cli,
            "download_url": f"{REPO}/releases/download/{tag}/Metabrowser-{release.version}-arm64.dmg",
            "release_url": f"{REPO}/releases/tag/{tag}",
        },
        "website_url": "https://metabrowser.dev",
        "docs_url": "https://metabrowser.dev/docs/",
    }


def asset(output: Path, name: str, data: bytes) -> str:
    """Resolve children before parents so a changed font also changes its stylesheet URL."""
    path = Path(name)
    relative = f"assets/{path.stem}-{sha256(data).hexdigest()[:20]}{path.suffix}"
    target = output / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return relative


def _compile_fonts(output: Path) -> tuple[str, dict[tuple[str, int | None, str], str]]:
    directory = SITE / "fonts"
    fontset = load_builtin_fontset("public")
    manifest = parse_manifest_bytes((directory / "public.yml").read_bytes(), "public")
    if (
        manifest is None
        or manifest.sources_digest != fontset.sources_digest()
        or manifest.packaged_sha256 != packaged_yaml_digest(load_builtin_fontset_text("public"))
    ):
        raise ValueError("Refresh the website's Public font snapshot")
    # A partial app cache can fall back to system fonts. Published pages cannot.
    expected = {
        (role, override, style)
        for role in ("sans", "serif", "mono")
        for override in (None, *range(len(fontset.roles.by_name(role).overrides)))
        for style in ("normal", "italic")
    }
    supplied = {(face.role, face.override_index, face.style) for face in manifest.faces}
    if supplied != expected or len(manifest.faces) != len(supplied):
        raise ValueError("Incomplete or duplicate Public font faces")

    face_paths: dict[tuple[str, int | None, str], str] = {}

    def face_url(face: ResolvedFontFace) -> str:
        data = (directory / f"{face.sha256}.woff2").read_bytes()
        if len(data) != face.size_bytes or sha256(data).hexdigest() != face.sha256:
            raise ValueError(f"Invalid font file: {face.sha256}")
        relative = asset(output, "public.woff2", data)
        face_paths[(face.role, face.override_index, face.style)] = relative
        return Path(relative).name

    css_text = compile_fontset_css(fontset, manifest, face_src_fn=face_url, root_selector=":root")
    return css_text, face_paths


def fonts(output: Path) -> str:
    css_text, _ = _compile_fonts(output)
    return css_text


def build(
    output: Path,
    media: Path | None = None,
    *,
    retain_previous: bool = False,
    include_mirrors: bool = True,
) -> None:
    """Publish only complete builds. Never delete a directory supplied on the CLI."""
    output.mkdir(parents=True, exist_ok=True)
    assets = output / "assets"
    with TemporaryDirectory(dir=output.parent) as work:
        staged = Path(work)
        render(staged, media, include_mirrors=include_mirrors)
        files = [path.relative_to(staged) for path in staged.rglob("*") if path.is_file()]
        for path in files:
            if any((output / p).is_symlink() for p in path.parents):
                raise ValueError(f"Refusing to publish through a symlink: {path}")
        for path in sorted(files, key=lambda p: (p.suffix == ".html", p.name == "index.html")):
            target = output / path
            target.parent.mkdir(parents=True, exist_ok=True)
            (staged / path).replace(target)
        if not retain_previous:
            current = {file.name for file in files if file.parent == Path("assets")}
            # Prune only names this builder produced, never arbitrary user files.
            for file in assets.iterdir():
                if (
                    file.name not in current
                    and re.fullmatch(
                        r"[a-z][a-z0-9-]*-[a-f0-9]{20}\.(css|js|png|jpg|svg|woff2|txt|webp|mp4)",
                        file.name,
                    )
                    and file.is_file()
                ):
                    file.unlink()


OG_WIDTH = 1200
OG_HEIGHT = 630
DEFAULT_DESCRIPTION = (
    "Effortlessly review millions of files and thousands of PRs. "
    "Web and native macOS app with fast offline caching."
)
TWITTER_CREATOR = "@ojoshe"
DARK_THEME_COLOR = "#15171e"
EARLY_FONT_OVERRIDE_STYLE = (
    "<style>:root{"
    '--kpress-host-font-sans:"Public Sans (mb cache)","Arimo (mb cache, sans override)",system-ui,sans-serif;'
    '--kpress-host-font-body:"Public Sans (mb cache)","Arimo (mb cache, sans override)",system-ui,sans-serif;'
    '--kpress-host-font-serif:"Gelasio (mb cache)",ui-serif,Georgia,serif;'
    '--kpress-host-font-prose:"Gelasio (mb cache)",ui-serif,Georgia,serif;'
    "}</style>"
)
NOT_FOUND_BOOTSTRAP = (
    "<style>html,body{margin:0;padding:0;}</style>\n"
    "<script>(function(){"
    "var r=document.documentElement,t='system';"
    "try{var s=localStorage.getItem('kpress.theme');"
    "if(s==='light'||s==='dark'||s==='system')t=s;}catch(e){}"
    "var d=t==='system'?(matchMedia('(prefers-color-scheme:dark)').matches?'dark':'light'):t;"
    "r.dataset.kpressTheme=t;r.dataset.kpressResolvedTheme=d;r.style.colorScheme=d;"
    "})();</script>"
)
SPECULATION_RULES = (
    '<script type="speculationrules">'
    '{"prefetch":[{"where":{"href_matches":"/*"},"eagerness":"moderate"}]}'
    "</script>"
)
# Render Static Sites serve physical index.html files directly without applying
# routes redirects, so normalize direct /index.html and /docs/index.html visits
# before paint while preserving file:// local previews, queries, and fragments.
CANONICAL_INDEX_SCRIPT = (
    "<script>(function(){"
    "if(location.protocol!=='file:'&&location.pathname.endsWith('/index.html'))"
    "history.replaceState(null,'',location.pathname.slice(0,-10)+location.search+location.hash);"
    "})();</script>"
)
ICO_SIZES = (16, 32)
FAVICON_PNG_SIZE = 32
APPLE_TOUCH_ICON_SIZE = 180
MANIFEST_ICON_SMALL_SIZE = 192
MANIFEST_ICON_LARGE_SIZE = 512

# Measured across all 21 curated manuals and 334 mirrored /repo/ pages via
# kpress.format.parse_markdown (2027-01-02):
# - Every curated manual has >= 443 words and >= 2 TOC headings (21/21 receive a TOC).
# - Scrollable mirrored docs such as docs/benchmark-scale.md (3 headings, 454 words)
#   and file-rollup-format/README.md (2 headings, 335 words) receive a TOC.
# - Single-screen no-scroll pages stay uncluttered: repo stubs (1 heading, 64 words),
#   docs redirect stubs (30-38 words), short vidtk scenarios (55-118 words), and
#   compact directory indexes (11-73 words) omit the TOC while holding the rail slot.
WEBSITE_TOC_MIN_HEADINGS = 2
WEBSITE_TOC_MIN_WORDS = 150


@dataclass(frozen=True)
class _FaviconBundle:
    svg: str
    png_32: str
    apple_touch: str


@dataclass(frozen=True)
class _DocPageContext:
    """Immutable inputs shared by every non-homepage document render (serial or worker)."""

    root: Path
    header_template: str
    glyphs: dict[str, str]
    icon: str
    css: str
    script: str
    og_image: str
    og_alt: str
    favicons: _FaviconBundle
    face_paths: dict[tuple[str, int | None, str], str]
    kpress_dir: str
    analytics_snippet: str
    uvx_cli: str
    mirror_plan: RepoMirrorPlan | None


@dataclass(frozen=True)
class _RenderedDocPage:
    """Deterministic output produced for a single document page."""

    route: str
    html: str
    markdown: str
    images: tuple[tuple[str, bytes], ...]
    asset_manifest: AssetManifest


_worker_doc_ctx: _DocPageContext | None = None


def _init_doc_worker(ctx: _DocPageContext) -> None:
    global _worker_doc_ctx
    _worker_doc_ctx = ctx


def _hashed_asset_path(name: str, data: bytes) -> str:
    path = Path(name)
    return f"assets/{path.stem}-{sha256(data).hexdigest()[:20]}{path.suffix}"


def _render_doc_page(
    ctx: _DocPageContext,
    source: str,
    route: str,
    markdown: str,
    mirrored: bool,
) -> _RenderedDocPage:
    """Render one non-homepage Markdown page into HTML, Markdown twin, and asset records."""
    route_dir = posixpath.dirname(route)
    depth = 0 if not route_dir else route_dir.count("/") + 1
    base = "../" * depth
    start = relative_href("index.html", route_dir)
    docs_href = relative_href(MANUALS["docs/README.md"], route_dir)
    drawer_btn = (
        '<button type="button" class="icon-btn mb-drawer-toggle" id="doc-drawer-toggle" '
        'aria-controls="doc-sidebar" aria-expanded="false" aria-label="Toggle manuals menu" '
        f'title="Manuals">{ctx.glyphs["list"]}</button>'
    )
    nav = Template(ctx.header_template).substitute(
        github=ctx.glyphs["github"],
        gear=ctx.glyphs["gear"],
        icon=base + ctx.icon,
        home=start,
        repo=REPO,
        docs=docs_href,
        header_class=" mb-docs-header",
        drawer_btn=drawer_btn,
        start_state="",
        docs_state=" active",
        start_current="",
        docs_current=' aria-current="page"',
    )
    html_markdown = strip_yaml_frontmatter(markdown)
    title = MANUAL_TITLE_OVERRIDES.get(route) or extract_markdown_title(markdown, fallback=source)
    page_title = f"{title} | Metabrowser"
    if route in MANUAL_DESCRIPTIONS:
        description = MANUAL_DESCRIPTIONS[route]
    else:
        derived = _extract_description(html_markdown)
        description = (
            f"Mirrored repository document {source} from Metabrowser."
            if derived == DEFAULT_DESCRIPTION
            else derived
        )
    canonical = route.removesuffix("index.html")
    page_url = f"https://metabrowser.dev/{canonical}"
    og_url = f"https://metabrowser.dev/{ctx.og_image}"
    md_name = Path(route).with_suffix(".md").name
    alt_md = (
        f'<link rel="alternate" type="text/markdown" href="{escape(md_name)}">\n'
        f'<link rel="describedby" type="text/markdown" href="{base}llms.txt">\n'
    )
    robots_meta = '<meta name="robots" content="noindex">\n' if mirrored else ""
    preload_keys = (("sans", None, "normal"), ("sans", 0, "normal"), ("mono", None, "normal"))
    early_head = (
        EARLY_FONT_OVERRIDE_STYLE
        + "\n"
        + "\n".join(
            f'<link rel="preload" as="font" type="font/woff2" href="{base}{ctx.face_paths[key]}" crossorigin>'
            for key in preload_keys
        )
        + "\n"
    )
    head = (
        f'<meta name="description" content="{escape(description)}">\n'
        f"{robots_meta}"
        f'<link rel="canonical" href="{page_url}">\n'
        f"{CANONICAL_INDEX_SCRIPT}\n"
        f"{alt_md}"
        f'<link rel="icon" href="{base}favicon.ico" sizes="32x32">\n'
        f'<link rel="icon" type="image/png" sizes="32x32" href="{base}{ctx.favicons.png_32}">\n'
        f'<link rel="icon" type="image/svg+xml" href="{base}{ctx.favicons.svg}">\n'
        f'<link rel="apple-touch-icon" sizes="180x180" href="{base}{ctx.favicons.apple_touch}">\n'
        f'<link rel="manifest" href="{base}site.webmanifest">\n'
        '<meta name="theme-color" media="(prefers-color-scheme: light)" content="#ffffff">\n'
        f'<meta name="theme-color" media="(prefers-color-scheme: dark)" content="{DARK_THEME_COLOR}">\n'
        '<meta property="og:site_name" content="Metabrowser">\n'
        f'<meta property="og:description" content="{escape(description)}">\n'
        f'<meta property="og:url" content="{page_url}">\n'
        f'<meta property="og:image" content="{og_url}">\n'
        '<meta property="og:image:type" content="image/png">\n'
        f'<meta property="og:image:width" content="{OG_WIDTH}">\n'
        f'<meta property="og:image:height" content="{OG_HEIGHT}">\n'
        f'<meta property="og:image:alt" content="{escape(ctx.og_alt)}">\n'
        f'<meta name="twitter:creator" content="{TWITTER_CREATOR}">\n'
        f'<meta name="twitter:description" content="{escape(description)}">\n'
        f'<meta name="twitter:image" content="{og_url}">\n'
        f'<meta name="twitter:image:alt" content="{escape(ctx.og_alt)}">\n'
        f'<link rel="stylesheet" href="{base}{ctx.css}">\n'
        f'<script defer src="{base}{ctx.script}"></script>\n'
        f"{ctx.analytics_snippet}"
        f"{SPECULATION_RULES}"
    )

    collected_images: dict[str, bytes] = {}

    def record_image(name: str, data: bytes) -> str:
        rel = _hashed_asset_path(name, data)
        collected_images[rel] = data
        return rel

    def transform(tree: DocumentTree) -> DocumentTree:
        tree = rewrite(tree, source, record_image, target_route=route, mirror_plan=ctx.mirror_plan)
        broken = insert_table_cell_breaks(tree.html)
        return replace(tree, html=broken) if broken is not tree.html else tree

    doc_options = document_options()
    doc_options["toc_min_headings"] = WEBSITE_TOC_MIN_HEADINGS
    doc_options["toc_min_words"] = WEBSITE_TOC_MIN_WORDS
    page = render_page(
        DocumentInput(
            title=page_title,
            source_path=source,
            logical_path=route,
            source_text=html_markdown,
            trust_mode="sanitized",
        ),
        RenderOptions(
            **doc_options,
            mono_font="system",
            prose_font="sans",
            content_card=True,
            widgets={
                "settings": "off",
                "doc-actions": {
                    "print": False,
                    "markdown": True,
                    "markdown_url": md_name,
                },
            },
            include_toc="auto",
            toc_rail="reserved",
            asset_mode="linked",
            asset_url_prefix=f"{base}{ctx.kpress_dir}/",
            head_extra_html=head,
            header_html="",
            transform_tree=transform,
            footer_html=_render_footer_html(uvx_cli=ctx.uvx_cli, base=base),
        ),
    )
    if page.diagnostics:
        if not mirrored:
            raise ValueError(f"{source}: {page.diagnostics}")
        errors = [diag for diag in page.diagnostics if diag.get("severity") == "error"]
        if errors:
            raise ValueError(f"{source}: {errors}")
    html = page.html
    html = re.sub(
        r'(<link\s+rel="stylesheet"\s+href="[^"]*style-tokens\.css"[^>]*>)',
        lambda m: f"{early_head}{m.group(1)}",
        html,
        count=1,
    )
    html = re.sub(
        r'<link\s+rel="stylesheet"\s+href="([^"]*(?:print|print-fonts)\.css)"\s*/?>',
        r'<link rel="stylesheet" href="\1" media="print">',
        html,
    )
    html = html.replace(
        '<meta property="og:type" content="website">',
        '<meta property="og:type" content="article">',
        1,
    )
    sidebar = render_sidebar(route, source=source, title=title, mirror_plan=ctx.mirror_plan)
    breadcrumb = render_repo_breadcrumb(route, source, mirror_plan=ctx.mirror_plan)
    html = _relabel_website_toc(html)
    html = _wrap_doc_shell(html, nav, sidebar, breadcrumb=breadcrumb)
    menu_html = _render_settings_menu(ctx.glyphs, include_reading_font=True)
    html = html.replace("</body>", f"  {menu_html}\n</body>", 1)
    html = _decorate_directional_links(html, ctx.glyphs, docs_external_only=True)
    local_assets = [replace(item, public_url=None) for item in page.assets.assets]
    rewritten_md = rewrite_markdown(
        markdown, source, record_image, target_route=route, mirror_plan=ctx.mirror_plan
    )
    footer_md = _render_footer_markdown(uvx_cli=ctx.uvx_cli, base=base)
    return _RenderedDocPage(
        route=route,
        html=html,
        markdown=f"{rewritten_md.rstrip()}\n\n{footer_md}",
        images=tuple(sorted(collected_images.items())),
        asset_manifest=replace(page.assets, assets=local_assets),
    )


def _render_doc_page_worker(
    args: tuple[str, str, str, bool],
) -> _RenderedDocPage:
    if _worker_doc_ctx is None:
        raise RuntimeError("Document worker context was not initialized")
    return _render_doc_page(_worker_doc_ctx, *args)


def _verify_png(data: bytes, expected_size: tuple[int, int], label: str) -> None:
    """Confirm a checked-in PNG carries a valid IHDR header at the exact pixel dimensions."""
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError(f"Invalid {label}: expected PNG")
    width = int.from_bytes(data[16:20], "big")
    height = int.from_bytes(data[20:24], "big")
    if (width, height) != expected_size:
        raise ValueError(
            f"Expected {expected_size[0]}x{expected_size[1]} {label}, got {width}x{height}"
        )


def _verify_ico(data: bytes, expected_sizes: tuple[int, ...]) -> None:
    """Confirm favicon.ico carries a valid multi-size ICO header and bounded image entries."""
    if len(data) < 6 or data[:4] != b"\x00\x00\x01\x00":
        raise ValueError("Invalid favicon.ico: expected ICO header")
    count = int.from_bytes(data[4:6], "little")
    if count != len(expected_sizes) or len(data) < 6 + 16 * count:
        raise ValueError(f"Expected {len(expected_sizes)} ICO entries, got {count}")
    found: list[int] = []
    for index in range(count):
        entry = data[6 + 16 * index : 6 + 16 * (index + 1)]
        width = entry[0] or 256
        height = entry[1] or 256
        size_bytes = int.from_bytes(entry[8:12], "little")
        offset = int.from_bytes(entry[12:16], "little")
        if width != height or size_bytes == 0 or offset + size_bytes > len(data):
            raise ValueError(f"Corrupt ICO entry {index}: {width}x{height} ({size_bytes} bytes)")
        found.append(width)
    if tuple(found) != expected_sizes:
        raise ValueError(f"Expected ICO sizes {expected_sizes}, got {tuple(found)}")


def _verify_svg(data: bytes, label: str) -> None:
    """Confirm a checked-in SVG favicon is well-formed UTF-8 SVG with an explicit viewBox."""
    text = data.decode("utf-8").strip()
    if not text.startswith("<svg") or "viewBox=" not in text or not text.endswith("</svg>"):
        raise ValueError(f"Invalid {label}: expected <svg ... viewBox=...>...</svg>")


def _extract_description(markdown: str, *, limit: int = 180) -> str:
    """Derive a clean plain-text page description from opening prose paragraphs."""
    # Only the opening paragraphs contribute to a 180-char meta description; avoid
    # parsing multi-hundred-KB mirrored documents twice just to read the lead.
    sample = markdown[:8192]
    if len(markdown) > 8192:
        cutoff = sample.rfind("\n\n")
        if cutoff > 256:
            sample = sample[:cutoff]
    html = parse_markdown(sample, title="", trust_mode="sanitized").html
    paragraphs: list[str] = []
    for match in re.finditer(r"<p>(.*?)</p>", html, flags=re.DOTALL):
        plain = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", "", match.group(1)))).strip()
        if len(plain) < 20 or plain == "METABROWSER_GALLERY":
            continue
        paragraphs.append(plain)
    if not paragraphs:
        return DEFAULT_DESCRIPTION
    combined = paragraphs[0]
    for extra in paragraphs[1:]:
        candidate = f"{combined} {extra}"
        if len(candidate) <= limit:
            combined = candidate
        else:
            break
    if len(combined) <= limit:
        return combined
    cut = combined[:limit].rsplit(" ", 1)[0].rstrip(".,;:-\u2014")
    return f"{cut}…"


def _load_og_image(output: Path) -> str:
    """Verify and publish the 1200x630 PNG social share image."""
    data = (SITE / "posters/og-image.png").read_bytes()
    _verify_png(data, (OG_WIDTH, OG_HEIGHT), "OG image")
    return asset(output, "og-image.png", data)


def _load_favicons(output: Path, icon_512: str) -> _FaviconBundle:
    """Verify and publish the modern favicon, touch-icon, and web-manifest bundle.

    Source icons in website/icons/ are generated deterministically from the official
    release vector master (apps/macos/AppIcon/metabrowser-icon.svg) via
    apps/macos/AppIcon/render-svg.swift so offline and --no-dev builds stay dependency-free.
    """
    icons_dir = SITE / "icons"

    ico_data = (icons_dir / "favicon.ico").read_bytes()
    _verify_ico(ico_data, ICO_SIZES)
    (output / "favicon.ico").write_bytes(ico_data)

    svg_data = (icons_dir / "favicon.svg").read_bytes()
    _verify_svg(svg_data, "favicon.svg")
    svg_asset = asset(output, "favicon.svg", svg_data)

    png_32_data = (icons_dir / "favicon-32.png").read_bytes()
    _verify_png(png_32_data, (FAVICON_PNG_SIZE, FAVICON_PNG_SIZE), "favicon-32.png")
    png_32_asset = asset(output, "favicon-32.png", png_32_data)

    apple_data = (icons_dir / "apple-touch-icon.png").read_bytes()
    _verify_png(apple_data, (APPLE_TOUCH_ICON_SIZE, APPLE_TOUCH_ICON_SIZE), "apple-touch-icon.png")
    (output / "apple-touch-icon.png").write_bytes(apple_data)
    apple_asset = asset(output, "apple-touch-icon.png", apple_data)

    icon_192_data = (icons_dir / "icon-192.png").read_bytes()
    _verify_png(icon_192_data, (MANIFEST_ICON_SMALL_SIZE, MANIFEST_ICON_SMALL_SIZE), "icon-192.png")
    icon_192_asset = asset(output, "icon-192.png", icon_192_data)

    webmanifest = {
        "name": "Metabrowser",
        "short_name": "Metabrowser",
        "icons": [
            {
                "src": icon_192_asset,
                "sizes": f"{MANIFEST_ICON_SMALL_SIZE}x{MANIFEST_ICON_SMALL_SIZE}",
                "type": "image/png",
            },
            {
                "src": icon_512,
                "sizes": f"{MANIFEST_ICON_LARGE_SIZE}x{MANIFEST_ICON_LARGE_SIZE}",
                "type": "image/png",
            },
        ],
        "theme_color": "#ffffff",
        "background_color": "#ffffff",
        "display": "standalone",
    }
    (output / "site.webmanifest").write_text(
        json.dumps(webmanifest, indent=2) + "\n", encoding="utf-8"
    )
    return _FaviconBundle(svg=svg_asset, png_32=png_32_asset, apple_touch=apple_asset)


def _render_inline_markdown(markdown: str) -> str:
    """Render concise card copy through KPress's sanitized Markdown parser."""
    tree = parse_markdown(markdown.strip(), title="", trust_mode="sanitized")
    html = tree.html.strip()
    if html.startswith("<p>") and html.endswith("</p>") and html.count("<p>") == 1:
        return html[3:-4]
    return html


def _render_intro_section(intro_html: str) -> str:
    """Render the README orientation paragraphs under the How Does It Work? heading."""
    return (
        '<section class="mb-section mb-intro" id="overview" aria-labelledby="overview-heading">'
        '<h2 id="overview-heading">How Does It Work?</h2>'
        f'<div class="mb-intro-body">{intro_html}</div>'
        "</section>"
    )


def _render_story_section(heading: str, paragraphs: list[str]) -> str:
    """Render the brief editorial story section before Selected Features."""
    story_html = "".join(f"<p>{_render_inline_markdown(paragraph)}</p>" for paragraph in paragraphs)
    return (
        '<section class="mb-section mb-story" id="why" aria-labelledby="why-heading">'
        f'<h2 id="why-heading">{escape(heading)}</h2>'
        f'<div class="mb-story-body">{story_html}</div>'
        "</section>"
    )


def _render_features_section(
    feature_cards: tuple[FeatureCard, ...],
    built_for_note_html: str,
) -> str:
    """Render README.md's What It's Built For bullets as a 2x3 grid of non-nested cards."""
    tiles: list[str] = []
    for card in feature_cards:
        tiles.append(
            '<div class="mb-card mb-feature-card">'
            f'<h3 class="mb-card-title">{escape(card.title)}</h3>'
            f'<p class="mb-card-body">{card.body_html}</p>'
            "</div>"
        )
    note = (
        f'<p class="mb-editorial-note mb-features-note">{built_for_note_html}</p>'
        if built_for_note_html
        else ""
    )
    return (
        '<section class="mb-section" id="features" aria-labelledby="features-heading">'
        '<h2 id="features-heading">What It’s Built For</h2>'
        f'<div class="mb-card-grid">{"".join(tiles)}</div>'
        f"{note}"
        "</section>"
    )


def _render_home_sections(
    examples: list[dict[str, str]],
    command_prefix: str,
    copy_svg: str,
    manuals_highlights: list[list[str]],
    colophon: list[str | list[str]],
) -> str:
    """Build reusable hairline card grids for repo examples, manuals, and colophon."""
    example_cards: list[str] = []
    for item in examples:
        full_cmd = f"{command_prefix} {item['target']}"
        search_tip = (
            f' Press <kbd class="kbd">T</kbd> and search for <code>{escape(item["search"])}</code>.'
            if item.get("search")
            else ""
        )
        example_cards.append(
            '<div class="mb-card mb-example-card">'
            f'<h3 class="mb-card-title">{escape(item["name"])}</h3>'
            f'<p class="mb-card-body">{escape(item["description"])}{search_tip}</p>'
            '<div class="mb-command-bar">'
            f"<code>{escape(full_cmd)}</code>"
            f'<button type="button" class="btn mb-copy-btn" data-copy-command hidden>'
            f'{copy_svg} <span aria-live="polite">Copy</span></button>'
            "</div>"
            "</div>"
        )
    manual_cards: list[str] = []
    for title, href, summary in manuals_highlights:
        manual_cards.append(
            f'<a class="mb-card mb-link-card" href="{escape(href)}">'
            f'<span class="mb-card-title">{escape(title)}</span>'
            f'<span class="mb-card-body">{escape(summary)}</span>'
            "</a>"
        )
    colophon_blocks: list[str] = []
    for item in colophon:
        if isinstance(item, list):
            lines_html = "<br>".join(_render_inline_markdown(line) for line in item)
            colophon_blocks.append(f'<p class="mb-colophon-credits">{lines_html}</p>')
        else:
            colophon_blocks.append(f"<p>{_render_inline_markdown(item)}</p>")
    colophon_paragraphs = "".join(colophon_blocks)
    return (
        '<section class="mb-section" id="examples" aria-labelledby="examples-heading">'
        '<h2 id="examples-heading">Try Metabrowser on a Large Public Repository</h2>'
        f'<p class="mb-editorial-note">{_render_inline_markdown(PUBLIC_REPO_EXAMPLES_NOTE)}</p>'
        f'<div class="mb-card-grid">{"".join(example_cards)}</div>'
        "</section>"
        '<section class="mb-section" id="manuals" aria-labelledby="manuals-heading">'
        '<h2 id="manuals-heading">Read More</h2>'
        '<p class="mb-editorial-note">'
        "All the documentation below is also in the built-in manual, the Metabrowser "
        "skill, and the CLI for agents (via <code>metab docs</code>)."
        "</p>"
        f'<div class="mb-card-grid mb-manual-grid">{"".join(manual_cards)}</div>'
        "</section>"
        '<hr class="mb-colophon-rule">'
        '<section class="mb-colophon" aria-label="Colophon">'
        f"{colophon_paragraphs}"
        "</section>"
    )


def _render_home_markdown(
    *,
    headline: str,
    subtitle: str,
    launch: QuickStart,
    uvx_cli: str,
    raw_readme: str,
    story_heading: str,
    story_paragraphs: list[str],
    examples: list[dict[str, str]],
    colophon: list[str | list[str]],
    mirror_plan: RepoMirrorPlan | None = None,
) -> str:
    """Build pure Markdown for /index.md from the exact same sources as index.html."""

    def _no_images(_name: str, _data: bytes) -> str:
        raise ValueError("Unexpected image in homepage Markdown")

    release_url = f"{REPO}/releases/tag/macos-v{launch.version}"
    dmg_name = Path(urlsplit(launch.dmg).path).name
    rewritten_subtitle = rewrite_markdown(
        subtitle, HOME, _no_images, target_route="index.html", mirror_plan=mirror_plan
    ).strip()
    intro_md = readme_intro_markdown(raw_readme, _no_images, mirror_plan=mirror_plan)
    rewritten_story = [
        rewrite_markdown(
            paragraph, HOME, _no_images, target_route="index.html", mirror_plan=mirror_plan
        ).strip()
        for paragraph in story_paragraphs
    ]
    feature_lines = [
        rewrite_markdown(
            f"- **{title}.** {' '.join(body_md.split())}",
            "README.md",
            _no_images,
            target_route="index.html",
            mirror_plan=mirror_plan,
        )
        for title, body_md in readme_feature_bullets(raw_readme)
    ]
    note_raw = readme_built_for_note_markdown(raw_readme)
    note_md = (
        rewrite_markdown(
            note_raw, "README.md", _no_images, target_route="index.html", mirror_plan=mirror_plan
        ).strip()
        if note_raw
        else ""
    )

    example_lines: list[str] = []
    for item in examples:
        full_cmd = f"{launch.command} {item['target']}"
        search_tip = f" Press `T` and search for `{item['search']}`." if item.get("search") else ""
        example_lines.append(
            f"- **{item['name']}:** {item['description']}{search_tip} Run `{full_cmd}`."
        )

    manual_sections: list[str] = []
    for group_title, items in NAV_GROUPS:
        group_lines = [f"### {group_title}", ""]
        for label, route in items:
            md_href = Path(route).with_suffix(".md").as_posix()
            group_lines.append(f"- [{label}]({md_href}): {MANUAL_DESCRIPTIONS[route]}")
        manual_sections.append("\n".join(group_lines))

    colophon_blocks: list[str] = []
    for item in colophon:
        if isinstance(item, list):
            colophon_blocks.append(
                "\n".join(
                    rewrite_markdown(
                        f"- {entry}",
                        HOME,
                        _no_images,
                        target_route="index.html",
                        mirror_plan=mirror_plan,
                    ).strip()
                    for entry in item
                )
            )
        else:
            colophon_blocks.append(
                rewrite_markdown(
                    item, HOME, _no_images, target_route="index.html", mirror_plan=mirror_plan
                ).strip()
            )

    parts: list[str] = [
        f"# Metabrowser: {headline}",
        (
            "> Machine-readable index: [llms.txt](llms.txt). "
            f"From a shell, run `{uvx_cli} docs` to list and read the manuals offline."
        ),
        rewritten_subtitle,
        "\n".join(
            [
                "## Try Metabrowser",
                "",
                "### Native app for macOS",
                "",
                f"- Requirement: macOS {launch.macos}+ (Apple silicon), version `{launch.version}`",
                f"- Download: [{dmg_name}]({launch.dmg})",
                (
                    "- Links: [Installation guide](docs/installation.md#the-macos-app) | "
                    f"[Release notes]({release_url})"
                ),
                (
                    "- Setup: The app walks you through "
                    "[installing the `metab` CLI](docs/installation.md#install-metab) and "
                    "[installing `gh` (GitHub CLI)](docs/installation.md#git-and-github-setup) "
                    "for GitHub support (optional for local files)."
                ),
                "",
                "### CLI and web for macOS, Windows, and Linux",
                "",
                "```shell",
                f"{launch.command} .",
                "```",
                "",
                (
                    "Browse your current folder, try a public repository below, or "
                    "[install permanently](docs/installation.md#install-metab) with `uv tool install`."
                ),
                "",
                "Requirements:",
                "",
                "- [Install uv](docs/installation.md#install-uv)",
                (
                    "- [Install `gh` (GitHub CLI)](docs/installation.md#git-and-github-setup) "
                    "for GitHub support (optional for local files)"
                ),
                "",
                "### Three-Part Setup Overview",
                "",
                (
                    "1. **`metab` CLI (required):** Install with "
                    "[uv](docs/installation.md#install-metab). Local folders and Git history "
                    "work immediately."
                ),
                (
                    "2. **GitHub CLI (`gh`) (optional):** Local files work without `gh`. "
                    "Install and run `gh auth login` for "
                    "[GitHub PRs, issues, and private repos]"
                    "(docs/installation.md#git-and-github-setup)."
                ),
                (
                    "3. **Agent Skill (optional):** Run `metab skill install --global` so "
                    "[coding agents](docs/working-with-agents.md) can inspect workspaces "
                    "and open targets."
                ),
                "",
                (
                    "Run `metab doctor` (or **Help > Check Setup…** / "
                    "**Settings > CLI Setup** in the macOS app) anytime to "
                    "[check all three](docs/installation.md#diagnose-your-setup)."
                ),
            ]
        ),
        f"## How Does It Work?\n\n{intro_md}",
        f"## {story_heading}\n\n" + "\n\n".join(rewritten_story),
        "## What It’s Built For\n\n"
        + "\n".join(feature_lines)
        + (f"\n\n{note_md}" if note_md else ""),
        "\n".join(
            [
                "## Try Metabrowser on a Large Public Repository",
                "",
                PUBLIC_REPO_EXAMPLES_NOTE,
                "",
                *example_lines,
            ]
        ),
        "## Manuals\n\n"
        f"All documentation below is also available offline via `metab docs` or `{uvx_cli} docs`.\n\n"
        + "\n\n".join(manual_sections),
        "## Colophon\n\n" + "\n\n".join(colophon_blocks),
        _render_footer_markdown(uvx_cli=uvx_cli, base="").rstrip("\n"),
    ]
    return "\n\n".join(parts) + "\n"


SITE_COPYRIGHT = "© 2027 Joshua Levy"


def _render_footer_html(*, uvx_cli: str, base: str) -> str:
    """Build the two-line HTML footer shared by the homepage and every manual page."""
    return (
        f'<p class="mb-footer-meta">{SITE_COPYRIGHT}</p>'
        '<p class="mb-footer-agent">'
        f"Agents: run <code>{escape(uvx_cli)} docs</code> or read "
        f'<a href="{base}llms.txt">llms.txt</a> '
        "(every page also serves <code>.md</code>)."
        "</p>"
    )


def _render_footer_markdown(*, uvx_cli: str, base: str) -> str:
    """Build the matching plain Markdown footer appended to every published .md twin."""
    return (
        "---\n\n"
        f"{SITE_COPYRIGHT}\n\n"
        f"Agents: run `{uvx_cli} docs` or read [llms.txt]({base}llms.txt) "
        "(every page also serves `.md`).\n"
    )


def _render_llms_txt(uvx_cli: str) -> str:
    """Build /llms.txt following llmstxt.org conventions from NAV_GROUPS and MANUAL_DESCRIPTIONS."""
    base_url = "https://metabrowser.dev"
    sections: list[str] = [
        "# Metabrowser",
        (
            "> Effortlessly review millions of files and thousands of PRs. Understand massive "
            "GitHub repos and see what hundreds of agents are changing on local or remote "
            "filesystems. Web and native macOS app with fast offline caching, backed by one "
            "Python CLI (`metab`)."
        ),
        f"Base URL: {base_url}",
        (
            "Every HTML page on metabrowser.dev has a plain Markdown twin at the same path with "
            f"`.md` instead of `.html` (the homepage is {base_url}/index.md)."
        ),
        "\n".join(
            [
                (
                    "From a shell or coding agent with terminal access, you can read the bundled "
                    "manuals and Agent Skill offline with `uvx` (or `metab` once installed):"
                ),
                "",
                f"- `{uvx_cli} docs`: list all manual topics with approximate sizes",
                f"- `{uvx_cli} docs <topic>`: print any manual topic as clean Markdown",
                f"- `{uvx_cli} skill show`: print the bundled Metabrowser Agent Skill",
            ]
        ),
        "\n".join(
            [
                "## Overview",
                "",
                (
                    f"- [Homepage]({base_url}/index.md): Download links, quick-start commands, "
                    "overview, feature summary, public repository examples, and manual directory."
                ),
            ]
        ),
    ]
    for group_title, items in NAV_GROUPS:
        lines = [f"## {group_title}", ""]
        for label, route in items:
            md_url = f"{base_url}/{Path(route).with_suffix('.md').as_posix()}"
            lines.append(f"- [{label}]({md_url}): {MANUAL_DESCRIPTIONS[route]}")
        sections.append("\n".join(lines))
    sections.append(
        "\n".join(
            [
                "## Optional",
                "",
                (
                    f"- [License (AGPL-3.0-or-later)]({base_url}/raw/LICENSE): "
                    "Full GNU Affero General Public License v3.0 text."
                ),
                (
                    f"- [GitHub Repository]({REPO}): Source code, issue tracker, macOS releases, "
                    "and full documentation tree."
                ),
            ]
        )
    )
    return "\n\n".join(sections) + "\n"


def _render_settings_menu(glyphs: dict[str, str], *, include_reading_font: bool) -> str:
    """Render Metabrowser's exact body-level #settings-menu popover."""
    reading_font = (
        '<div class="menu-separator"></div>'
        '<div class="menu-chooser" role="group" aria-label="Reading font">'
        f'<button class="menu-seg" type="button" role="menuitemradio" data-font-choice="serif" aria-checked="false" aria-label="Serif reading font" title="Serif reading font">{glyphs["serif"]}</button>'
        f'<button class="menu-seg" type="button" role="menuitemradio" data-font-choice="sans" aria-checked="true" aria-label="Sans-serif reading font" title="Sans-serif reading font">{glyphs["sans"]}</button>'
        "</div>"
        if include_reading_font
        else ""
    )
    return (
        '<div class="settings-menu menu" id="settings-menu" role="menu" aria-label="Settings" hidden>'
        '<div class="menu-chooser" role="group" aria-label="Theme">'
        f'<button class="menu-seg" type="button" role="menuitemradio" data-theme-choice="system" aria-checked="true" aria-label="System theme" title="System theme">{glyphs["monitor"]}</button>'
        f'<button class="menu-seg" type="button" role="menuitemradio" data-theme-choice="light" aria-checked="false" aria-label="Light theme" title="Light theme">{glyphs["sun"]}</button>'
        f'<button class="menu-seg" type="button" role="menuitemradio" data-theme-choice="dark" aria-checked="false" aria-label="Dark theme" title="Dark theme">{glyphs["moon"]}</button>'
        "</div>"
        f"{reading_font}"
        "</div>"
    )


_VOID_HTML_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)
_EXCLUDED_LINK_CONTAINER_TAGS = frozenset({"pre", "script", "style", "svg"})
_EXCLUDED_LINK_CONTAINER_IDS = frozenset({"doc-sidebar", "settings-menu"})
_EXCLUDED_LINK_CONTAINER_CLASSES = frozenset(
    {"kpress-toc", "kpress-doc-actions", "mb-doc-breadcrumb", "tabs"}
)
_EXCLUDED_LINK_IDS = frozenset({"download", "still", "screenshot", "tour"})
_EXCLUDED_LINK_CLASSES = frozenset(
    {
        "wordmark",
        "header-anchor",
        "kpress-heading-anchor",
        "kpress-doc-actions-btn",
        "mb-cta",
        "mb-action-link",
        "mb-tour-btn",
    }
)
_TRAILING_INLINE_ELEMENT = re.compile(r"(<(code|strong|em|b|i|kbd|span)\b[^>]*>[^<]*</\2>)$")
_TRAILING_WORD = re.compile(r"([^\s<>]+)$")
_LINK_CARD_TITLE = re.compile(r'(<span class="mb-card-title">)(.*?)(</span>)', flags=re.DOTALL)


def _attach_directional_arrow(inner_html: str, arrow_span: str) -> str:
    """Glue a trailing directional arrow to the final word or inline tag so it never orphans."""
    trimmed = inner_html.rstrip()
    trailing_ws = inner_html[len(trimmed) :]
    inline_match = _TRAILING_INLINE_ELEMENT.search(trimmed)
    if inline_match is not None:
        head = trimmed[: inline_match.start()]
        tail = inline_match.group(1)
        return f'{head}<span class="mb-link-tail">{tail}{arrow_span}</span>{trailing_ws}'
    word_match = _TRAILING_WORD.search(trimmed)
    if word_match is not None:
        head = trimmed[: word_match.start()]
        tail = word_match.group(1)
        return f'{head}<span class="mb-link-tail">{tail}{arrow_span}</span>{trailing_ws}'
    return f"{trimmed}\u2060{arrow_span}{trailing_ws}"


class _DirectionalLinkCollector(HTMLParser):
    """Locate candidate <a> inner spans and element IDs without mutating unrelated markup."""

    def __init__(self, html: str) -> None:
        super().__init__(convert_charrefs=False)
        self._line_offsets = [0]
        for line in html.splitlines(keepends=True):
            self._line_offsets.append(self._line_offsets[-1] + len(line))
        self._stack: list[tuple[str, bool, bool]] = []
        self._excluded_depth = 0
        self._footer_depth = 0
        self._open_anchor: tuple[int, dict[str, str], bool] | None = None
        self.anchors: list[tuple[int, int, dict[str, str], bool]] = []
        self.id_positions: dict[str, int] = {}
        self.feed(html)
        self.close()

    def _offset(self) -> int:
        line, col = self.getpos()
        return self._line_offsets[line - 1] + col

    def _record_id(self, attrs_dict: dict[str, str], pos: int) -> None:
        elem_id = attrs_dict.get("id", "")
        if elem_id and elem_id not in self.id_positions:
            self.id_positions[elem_id] = pos

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        pos = self._offset()
        attrs_dict = {key: value or "" for key, value in attrs}
        self._record_id(attrs_dict, pos)
        if tag in _VOID_HTML_TAGS:
            return
        classes = set(attrs_dict.get("class", "").split())
        is_excluded = (
            tag in _EXCLUDED_LINK_CONTAINER_TAGS
            or attrs_dict.get("id", "") in _EXCLUDED_LINK_CONTAINER_IDS
            or bool(classes & _EXCLUDED_LINK_CONTAINER_CLASSES)
        )
        is_footer = "kpress-site-footer" in classes
        if tag == "a" and self._excluded_depth == 0 and self._open_anchor is None:
            raw = self.get_starttag_text() or ""
            self._open_anchor = (pos + len(raw), attrs_dict, self._footer_depth > 0)
        self._stack.append((tag, is_excluded, is_footer))
        if is_excluded:
            self._excluded_depth += 1
        if is_footer:
            self._footer_depth += 1

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        pos = self._offset()
        attrs_dict = {key: value or "" for key, value in attrs}
        self._record_id(attrs_dict, pos)

    def handle_endtag(self, tag: str) -> None:
        pos = self._offset()
        if tag == "a" and self._open_anchor is not None:
            inner_start, attrs_dict, in_footer = self._open_anchor
            self.anchors.append((inner_start, pos, attrs_dict, in_footer))
            self._open_anchor = None
        for index in range(len(self._stack) - 1, -1, -1):
            if self._stack[index][0] == tag:
                for _, is_excluded, is_footer in self._stack[index:]:
                    if is_excluded:
                        self._excluded_depth -= 1
                    if is_footer:
                        self._footer_depth -= 1
                del self._stack[index:]
                break


def _decorate_directional_links(
    html: str,
    glyphs: dict[str, str],
    *,
    docs_external_only: bool = False,
) -> str:
    """Attach Lucide directional arrows to links by destination so vocabulary cannot drift."""
    collector = _DirectionalLinkCollector(html)
    replacements: list[tuple[int, int, str]] = []
    for inner_start, inner_end, attrs, in_footer in collector.anchors:
        href = attrs.get("href", "").strip()
        if not href:
            continue
        classes = set(attrs.get("class", "").split())
        if attrs.get("id", "") in _EXCLUDED_LINK_IDS or (classes & _EXCLUDED_LINK_CLASSES):
            continue
        inner = html[inner_start:inner_end]
        if "mb-dir-arrow" in inner:
            continue
        visible_text = re.sub(r"\s+", "", unescape(re.sub(r"<[^>]+>", "", inner)))
        if not visible_text:
            continue
        url = urlsplit(unescape(href))
        if url.scheme in ("http", "https") and url.netloc.lower() not in (
            "metabrowser.dev",
            "www.metabrowser.dev",
        ):
            direction, svg = "external", glyphs["arrow_up_right"]
        elif "tab-btn" in classes:
            continue
        elif not url.scheme and not url.netloc and not url.path and url.fragment:
            if docs_external_only or collector.id_positions.get(url.fragment, -1) <= inner_end:
                continue
            direction, svg = "down", glyphs["arrow_down"]
        elif not url.scheme and not url.netloc and url.path:
            if docs_external_only and not in_footer:
                continue
            direction, svg = "right", glyphs["arrow_right"]
        else:
            continue
        arrow_span = f'<span class="mb-dir-arrow" data-dir="{direction}">{svg}</span>'
        if "mb-link-card" in classes:
            new_inner, count = _LINK_CARD_TITLE.subn(
                lambda m, span=arrow_span: (
                    f"{m.group(1)}{_attach_directional_arrow(m.group(2), span)}{m.group(3)}"
                ),
                inner,
                count=1,
            )
            if count == 0:
                continue
        else:
            new_inner = _attach_directional_arrow(inner, arrow_span)
        replacements.append((inner_start, inner_end, new_inner))
    if not replacements:
        return html
    parts: list[str] = []
    cursor = 0
    for start, end, replacement in replacements:
        parts.append(html[cursor:start])
        parts.append(replacement)
        cursor = end
    parts.append(html[cursor:])
    return "".join(parts)


def _wrap_home_shell(html: str, nav: str, home_page_html: str) -> str:
    """Mount the homepage outside .kpress-prose with the exact same top-bar shell as /docs/."""
    body_tag = '<body class="kpress-frame" data-kpress-frame>'
    main_tag = '<main class="kpress-page-main kpress-viewport" data-kpress-viewport>'
    if body_tag not in html or main_tag not in html:
        raise ValueError("Unexpected KPress standalone homepage structure")
    html = html.replace(body_tag, '<body class="kpress-frame mb-home-body" data-kpress-frame>', 1)
    html = html.replace(
        main_tag,
        f'{nav}\n  <main class="kpress-page-main kpress-viewport mb-home-pane" data-kpress-viewport>',
        1,
    )
    article = re.search(r'<article class="kpress\b[^>]*>[\s\S]*?</article>', html)
    if article is None:
        raise ValueError("Unexpected KPress standalone homepage article")
    return (
        html[: article.start()]
        + f'<div class="mb-home-page">{home_page_html}</div>'
        + html[article.end() :]
    )


def _relabel_website_toc(html: str) -> str:
    """Relabel KPress's right-hand outline from a 'Contents' link to a static 'On This Page' heading."""
    if '<nav class="kpress-toc ' not in html:
        return html
    updated = html.replace(
        '<a href="#" class="kpress-toc-title toc-link toc-title" data-kpress-toc-top>Contents</a>',
        '<div class="kpress-toc-title toc-title">On This Page</div>',
        1,
    )
    if updated == html:
        raise ValueError("Unexpected KPress TOC title markup; could not relabel to 'On This Page'")
    updated = updated.replace(
        '<nav class="kpress-toc kpress-no-print" aria-label="Table of contents"',
        '<nav class="kpress-toc kpress-no-print" aria-label="On this page"',
        1,
    )
    return updated.replace(
        'data-kpress-toc-toggle aria-expanded="false" aria-label="Table of contents" title="Table of contents"',
        'data-kpress-toc-toggle aria-expanded="false" aria-label="On this page" title="On this page"',
        1,
    )


def _wrap_doc_shell(html: str, nav: str, sidebar: str, *, breadcrumb: str = "") -> str:
    """Mount the static two-pane Metabrowser document browser around KPress's viewport."""
    body_tag = '<body class="kpress-frame" data-kpress-frame>'
    main_tag = '<main class="kpress-page-main kpress-viewport" data-kpress-viewport>'
    close_body = "</body>"
    if body_tag not in html or main_tag not in html or close_body not in html:
        raise ValueError("Unexpected KPress standalone page structure")
    html = html.replace(body_tag, '<body class="kpress-frame mb-docs-body" data-kpress-frame>', 1)
    html = html.replace(
        main_tag,
        f'{nav}\n  <div class="mb-doc-shell">\n    {sidebar}\n'
        '    <main class="kpress-page-main kpress-viewport mb-doc-pane" data-kpress-viewport>',
        1,
    )
    if breadcrumb:
        html, replaced = re.subn(
            r'(<div class="kpress-prose\b[^>]*>)',
            lambda match: f"{match.group(1)}{breadcrumb}",
            html,
            count=1,
        )
        if replaced != 1:
            raise ValueError("Unexpected KPress prose container structure")
    return html.replace(close_body, "  </div>\n</body>", 1)


def render(output: Path, media: Path | None, *, include_mirrors: bool = True) -> None:
    """A checkout has a still gallery. A filmed build requires the complete local set."""
    source = (SITE / "index.md").read_text(encoding="utf-8")
    _, front, body = source.split("---\n", 2)
    settings = yaml.safe_load(front)
    manuals = {path: (ROOT / path).read_text(encoding="utf-8") for path in MANUALS}
    raw_readme = manuals["README.md"]
    sections = readme_sections(raw_readme)
    manuals["README.md"] = "\n\n".join(sections.values()) + "\n"
    launch = quick_start(sections["Quick Start"], manuals["docs/guide-installation.md"])
    uvx_cli = launch.command.removesuffix(" open")

    # Validate demo posters and filmed clips up front so missing/corrupt media fails fast.
    if next(iter(settings["demos"])) != "overview":
        raise ValueError("The no-script default demo must be the repository overview")
    tabs: list[str] = []
    posters: dict[str, str] = {}
    for key, (name, description) in settings["demos"].items():
        if not re.fullmatch("[a-z][a-z0-9-]*", key):
            raise ValueError(f"Invalid demo name: {key}")
        image = f"{key}.webp"
        data = ((media or SITE / "posters") / image).read_bytes()
        if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
            raise ValueError(f"Invalid poster: {image}")
        posters[key] = asset(output, image, data)
        movie = ""
        if media:
            movie = f' data-video="{video(output, media, key)}"'
        tabs.append(
            f'<a class="tab-btn{" active" if key == "overview" else ""}" href="{posters[key]}"'
            f' id="demo-{key}" data-caption="{escape(description)}"'
            f"{movie}>{escape(name)}</a>"
        )

    if media:
        tour = video(output, media, "walkthrough")
    else:
        release = json.loads(
            (ROOT / "docs/demos/metabrowser-demo.json").read_text(encoding="utf-8")
        )
        tour = release["base_url"] + release["assets"]["video"]["name"]

    mirror_plan: RepoMirrorPlan | None = None
    if include_mirrors:
        home_seed_parts: list[str] = [body]
        home_seed_parts.extend(settings["story"]["paragraphs"])
        colophon_items: list[str | list[str]] = settings["colophon"]
        for item in colophon_items:
            if isinstance(item, list):
                home_seed_parts.extend(item)
            else:
                home_seed_parts.append(item)
        for title, href, _summary in settings["manuals_highlights"]:
            home_seed_parts.append(f"[{title}]({href})")
        readme_seed = (
            "\n\n".join(readme_intro_paragraphs(raw_readme)) + "\n\n" + manuals["README.md"]
        )
        mirror_plan = discover_repo_mirrors(
            {
                HOME: "\n\n".join(home_seed_parts),
                **manuals,
                "README.md": readme_seed,
            },
            root=ROOT,
        )

    def _no_images(_name: str, _data: bytes) -> str:
        raise ValueError("Unexpected image in homepage card")

    glyphs = visuals.icons(APP)
    intro_section = _render_intro_section(
        readme_intro_html(raw_readme, _no_images, mirror_plan=mirror_plan)
    )
    story_section = rewrite(
        DocumentTree(
            title="",
            html=_render_story_section(
                settings["story"]["heading"],
                settings["story"]["paragraphs"],
            ),
            profile="document",
        ),
        HOME,
        _no_images,
        mirror_plan=mirror_plan,
    ).html
    release_url = f"{REPO}/releases/tag/macos-v{launch.version}"
    gallery = Template((SITE / "template.html").read_text(encoding="utf-8")).substitute(
        **glyphs,
        dmg=escape(launch.dmg),
        macos=escape(launch.macos),
        version=escape(launch.version),
        release_url=escape(release_url),
        command=escape(launch.command),
        intro=intro_section,
        story=story_section,
        cover=posters["overview"],
        caption=escape(settings["demos"]["overview"][1]),
        tabs="".join(tabs),
        tour=escape(tour),
        tour_title="Full walkthrough" if media else "Watch the demo",
    )

    features_section = _render_features_section(
        readme_feature_cards(raw_readme, _no_images, mirror_plan=mirror_plan),
        readme_built_for_note_html(raw_readme, _no_images, mirror_plan=mirror_plan),
    )
    home_sections = (
        features_section
        + rewrite(
            DocumentTree(
                title="",
                html=_render_home_sections(
                    settings["examples"],
                    launch.command,
                    glyphs["copy"],
                    settings["manuals_highlights"],
                    settings["colophon"],
                ),
                profile="document",
            ),
            HOME,
            _no_images,
            mirror_plan=mirror_plan,
        ).html
    )
    font_css, face_paths = _compile_fonts(output)
    styles = (
        visuals.theme(APP)
        + f"\n:root {{ --doc-max-chars: {DOC_MAX_CHARS_DEFAULT}; }}\n"
        + font_css
        + (SITE / "site.css").read_text(encoding="utf-8")
    )
    css = asset(output, "site.css", styles.encode())
    icon_data = (ROOT / "images/metabrowser-icon.png").read_bytes()
    _verify_png(
        icon_data, (MANIFEST_ICON_LARGE_SIZE, MANIFEST_ICON_LARGE_SIZE), "metabrowser-icon.png"
    )
    manifest_icon_512 = asset(output, "metabrowser.png", icon_data)
    favicons = _load_favicons(output, manifest_icon_512)
    icon = favicons.svg
    home_headline = (
        body.strip()
        .splitlines()[0]
        .removeprefix("# ")
        .replace("**", "")
        .replace("*", "")
        .rstrip(".")
    )
    og_alt = f"Metabrowser: {home_headline}."
    og_image = _load_og_image(output)
    if set(MANUAL_DESCRIPTIONS) != set(MANUALS.values()):
        raise ValueError("MANUAL_DESCRIPTIONS must cover every published manual route")
    script = asset(output, "site.js", (SITE / "site.js").read_bytes())
    kpress_licenses = Path(kpress.__file__).parent / "licenses"
    kpress_notices = "\n\n".join(
        path.read_text(encoding="utf-8").strip()
        for path in sorted(kpress_licenses.glob("*.txt"))
        if path.name != "katex.txt"
    )
    notices = (
        visuals.notices(APP).strip()
        + "\n\n"
        + (SITE / "fonts/OFL.txt").read_text(encoding="utf-8").strip()
        + "\n\n"
        + kpress_notices
        + "\n"
    )
    _ = asset(output, "credits.txt", notices.encode())
    header_text = (SITE / "header.html").read_text(encoding="utf-8")
    header = Template(header_text)

    def save_image(name: str, data: bytes) -> str:
        return asset(output, name, data)

    # Keep KPress's relative CSS, module and font imports intact. The same
    # content stamp the app uses gives the entire subtree immutable URLs.
    stamp = kpress_asset_url_prefix().rstrip("/").split("/")[-1]
    if not re.fullmatch("@[a-f0-9]+", stamp):
        raise ValueError("Could not fingerprint KPress assets")
    directory = f"assets/kpress-{stamp[1:]}"
    manifest = AssetManifest()

    analytics_snippet = analytics_head_html()
    doc_ctx = _DocPageContext(
        root=ROOT,
        header_template=header_text,
        glyphs=glyphs,
        icon=icon,
        css=css,
        script=script,
        og_image=og_image,
        og_alt=og_alt,
        favicons=favicons,
        face_paths=face_paths,
        kpress_dir=directory,
        analytics_snippet=analytics_snippet,
        uvx_cli=uvx_cli,
        mirror_plan=mirror_plan,
    )

    def _write_rendered_doc(rendered: _RenderedDocPage) -> None:
        nonlocal manifest
        for rel_img, img_bytes in rendered.images:
            img_target = output / rel_img
            img_target.parent.mkdir(parents=True, exist_ok=True)
            img_target.write_bytes(img_bytes)
        manifest = manifest.merged(rendered.asset_manifest)
        target = output / rendered.route
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(rendered.html, encoding="utf-8")
        target.with_suffix(".md").write_text(rendered.markdown, encoding="utf-8")

    def publish_home(markdown: str) -> None:
        nonlocal manifest
        route = "index.html"
        start = relative_href("index.html", "")
        docs_href = relative_href(MANUALS["docs/README.md"], "")
        nav = header.substitute(
            github=glyphs["github"],
            gear=glyphs["gear"],
            icon=icon,
            home=start,
            repo=REPO,
            docs=docs_href,
            header_class=" mb-home-header",
            drawer_btn="",
            start_state=" active",
            docs_state="",
            start_current=' aria-current="page"',
            docs_current="",
        )
        description = _extract_description(markdown)
        page_url = "https://metabrowser.dev/"
        og_url = f"https://metabrowser.dev/{og_image}"
        alt_md = (
            '<link rel="alternate" type="text/markdown" href="index.md">\n'
            '<link rel="describedby" type="text/markdown" href="llms.txt">\n'
        )
        preload_keys = (("sans", None, "normal"), ("serif", None, "normal"), ("sans", 0, "normal"))
        early_head = (
            EARLY_FONT_OVERRIDE_STYLE
            + "\n"
            + "\n".join(
                f'<link rel="preload" as="font" type="font/woff2" href="{face_paths[key]}" crossorigin>'
                for key in preload_keys
            )
            + "\n"
        )
        head = (
            f'<meta name="description" content="{escape(description)}">\n'
            f'<link rel="canonical" href="{page_url}">\n'
            f"{CANONICAL_INDEX_SCRIPT}\n"
            f"{alt_md}"
            '<link rel="icon" href="favicon.ico" sizes="32x32">\n'
            f'<link rel="icon" type="image/png" sizes="32x32" href="{favicons.png_32}">\n'
            f'<link rel="icon" type="image/svg+xml" href="{favicons.svg}">\n'
            f'<link rel="apple-touch-icon" sizes="180x180" href="{favicons.apple_touch}">\n'
            '<link rel="manifest" href="site.webmanifest">\n'
            '<meta name="theme-color" media="(prefers-color-scheme: light)" content="#ffffff">\n'
            f'<meta name="theme-color" media="(prefers-color-scheme: dark)" content="{DARK_THEME_COLOR}">\n'
            '<meta property="og:site_name" content="Metabrowser">\n'
            f'<meta property="og:description" content="{escape(description)}">\n'
            f'<meta property="og:url" content="{page_url}">\n'
            f'<meta property="og:image" content="{og_url}">\n'
            '<meta property="og:image:type" content="image/png">\n'
            f'<meta property="og:image:width" content="{OG_WIDTH}">\n'
            f'<meta property="og:image:height" content="{OG_HEIGHT}">\n'
            f'<meta property="og:image:alt" content="{escape(og_alt)}">\n'
            f'<meta name="twitter:creator" content="{TWITTER_CREATOR}">\n'
            f'<meta name="twitter:description" content="{escape(description)}">\n'
            f'<meta name="twitter:image" content="{og_url}">\n'
            f'<meta name="twitter:image:alt" content="{escape(og_alt)}">\n'
            f'<link rel="stylesheet" href="{css}">\n'
            f'<script defer src="{script}"></script>\n'
            f"{analytics_snippet}"
            f"{SPECULATION_RULES}"
        )

        hero_html = ""

        def transform(tree: DocumentTree) -> DocumentTree:
            nonlocal hero_html
            tree = rewrite(tree, HOME, save_image, target_route=route, mirror_plan=mirror_plan)
            slot = "<p>METABROWSER_GALLERY</p>"
            if tree.html.count(slot) != 1:
                raise ValueError("Expected one <!-- demos --> slot")
            hero_html = tree.html.replace(slot, "").strip()
            return replace(tree, html=hero_html)

        page = render_page(
            DocumentInput(
                title=og_alt,
                source_path=HOME,
                logical_path=route,
                source_text=markdown,
                trust_mode="sanitized",
            ),
            RenderOptions(
                **document_options(),
                mono_font="system",
                prose_font="sans",
                content_card=False,
                widgets={"settings": "off"},
                include_toc="off",
                asset_mode="linked",
                asset_url_prefix=f"{directory}/",
                head_extra_html=head,
                header_html="",
                transform_tree=transform,
                footer_html=_render_footer_html(uvx_cli=uvx_cli, base=""),
            ),
        )
        if page.diagnostics:
            raise ValueError(f"{HOME}: {page.diagnostics}")
        html = page.html
        html = re.sub(
            r'(<link\s+rel="stylesheet"\s+href="[^"]*style-tokens\.css"[^>]*>)',
            lambda m: f"{early_head}{m.group(1)}",
            html,
            count=1,
        )
        html = re.sub(
            r'<link\s+rel="stylesheet"\s+href="([^"]*(?:print|print-fonts)\.css)"\s*/?>',
            r'<link rel="stylesheet" href="\1" media="print">',
            html,
        )
        html = re.sub(r'\s*<link\s+rel="stylesheet"\s+href="[^"]*syntax\.css"\s*/?>', "", html)
        html = re.sub(
            r'\s*<script\s+type="module"\s+src="[^"]*js/theme\.js"\s*></script>', "", html
        )
        menu_html = _render_settings_menu(glyphs, include_reading_font=False)
        hero_block = (
            '<section class="mb-hero">'
            f'<span class="mb-hero-logo-wrap"><img class="mb-hero-logo" src="{icon}" width="64" height="64" alt=""></span>'
            '<span class="mb-hero-wordmark">METABROWSER</span>'
            f"{hero_html}"
            "</section>"
        )
        html = _wrap_home_shell(html, nav, f"{hero_block}\n{gallery}\n{home_sections}")
        html = html.replace("</body>", f"  {menu_html}\n</body>", 1)
        html = _decorate_directional_links(html, glyphs, docs_external_only=False)
        local = [replace(item, public_url=None) for item in page.assets.assets]
        manifest = manifest.merged(replace(page.assets, assets=local))
        (output / route).write_text(html, encoding="utf-8")

    home_subtitle = "\n".join(
        line.strip() for line in body.split("<!-- demos -->", 1)[0].strip().splitlines()[1:]
    ).strip()
    publish_home(body.strip().replace("<!-- demos -->", "METABROWSER_GALLERY"))
    (output / "index.md").write_text(
        _render_home_markdown(
            headline=home_headline,
            subtitle=home_subtitle,
            launch=launch,
            uvx_cli=uvx_cli,
            raw_readme=raw_readme,
            story_heading=settings["story"]["heading"],
            story_paragraphs=settings["story"]["paragraphs"],
            examples=settings["examples"],
            colophon=settings["colophon"],
            mirror_plan=mirror_plan,
        ),
        encoding="utf-8",
    )
    (output / "llms.txt").write_text(_render_llms_txt(uvx_cli), encoding="utf-8")

    doc_jobs: list[tuple[str, str, str, bool]] = [
        (path, route, manuals[path], False) for path, route in MANUALS.items()
    ]
    if mirror_plan is not None:
        repo_index_md = render_repo_index_markdown(mirror_plan, root=ROOT)
        doc_jobs.append((REPO_INDEX_SOURCE, REPO_INDEX_ROUTE, repo_index_md, True))
        for rel, route in mirror_plan.markdown_files.items():
            doc_jobs.append((rel, route, (ROOT / rel).read_text(encoding="utf-8"), True))
        for rel, stub in mirror_plan.stub_files.items():
            doc_jobs.append((rel, stub.html_route, render_stub_markdown(rel, stub), True))
        for dir_rel, route in mirror_plan.directories.items():
            dir_md = render_directory_index_markdown(dir_rel, mirror_plan)
            doc_jobs.append((f"{dir_rel}/index.md", route, dir_md, True))

    # Schedule largest documents first so worker tails overlap, then merge in route order.
    # Never fork() (unsafe under multi-threaded pytest-timeout); pass doc_ctx once per worker.
    # forkserver does not re-import __main__, so it works under pytest-xdist (<string> __main__).
    start_methods = multiprocessing.get_all_start_methods()
    has_forkserver = "forkserver" in start_methods
    main_file = getattr(sys.modules.get("__main__"), "__file__", None)
    can_spawn = isinstance(main_file, str) and Path(main_file).is_file()
    mp_method = "forkserver" if has_forkserver else ("spawn" if can_spawn else None)
    max_workers = min(os.cpu_count() or 1, 4 if os.environ.get("PYTEST_XDIST_WORKER") else 8)
    if mp_method is not None and max_workers > 1 and len(doc_jobs) >= 32:
        scheduled = sorted(doc_jobs, key=lambda job: (-len(job[2]), job[1]))
        mp_ctx = multiprocessing.get_context(mp_method)
        with ProcessPoolExecutor(
            max_workers=max_workers,
            mp_context=mp_ctx,
            initializer=_init_doc_worker,
            initargs=(doc_ctx,),
        ) as pool:
            rendered_pages = list(pool.map(_render_doc_page_worker, scheduled, chunksize=1))
    else:
        rendered_pages = [
            _render_doc_page(doc_ctx, src, route, md, mirrored)
            for src, route, md, mirrored in doc_jobs
        ]
    for rendered in sorted(rendered_pages, key=lambda item: item.route):
        _write_rendered_doc(rendered)

    if mirror_plan is not None:
        for rel, route in mirror_plan.raw_files.items():
            raw_text = (ROOT / rel).read_bytes().decode("utf-8")
            target = output / route
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(raw_text, encoding="utf-8")
    kpress_dir = output / directory
    materialize_package_assets(manifest, kpress_dir)
    # Normalize KPress materialized permissions (tracked upstream in jlevy/kpress#112).
    kpress_dir.chmod(0o755)
    for item in kpress_dir.rglob("*"):
        item.chmod(0o755 if item.is_dir() else 0o644)

    # Search and static-host support files: sitemap.xml, robots.txt, and 404.html.
    urls = [
        f"https://metabrowser.dev/{route.removesuffix('index.html')}"
        for route in ("index.html", *MANUALS.values())
    ]
    sitemap_entries = "\n".join(f"  <url><loc>{escape(url)}</loc></url>" for url in urls)
    (output / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{sitemap_entries}\n"
        "</urlset>\n",
        encoding="utf-8",
    )
    (output / "robots.txt").write_text(
        "User-agent: *\nAllow: /\nSitemap: https://metabrowser.dev/sitemap.xml\n",
        encoding="utf-8",
    )
    (output / "releases.json").write_text(
        json.dumps(releases_manifest(ROOT), indent=2) + "\n",
        encoding="utf-8",
    )
    not_found_nav = header.substitute(
        github=glyphs["github"],
        gear=glyphs["gear"],
        icon="/" + icon,
        home="/",
        repo=REPO,
        docs="/docs/",
        header_class=" mb-home-header",
        drawer_btn="",
        start_state="",
        docs_state="",
        start_current="",
        docs_current="",
    )
    not_found_menu = _render_settings_menu(glyphs, include_reading_font=False)
    not_found_html = _decorate_directional_links(
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
        "  <title>Page Not Found | Metabrowser</title>\n"
        '  <meta name="robots" content="noindex">\n'
        '  <meta name="theme-color" media="(prefers-color-scheme: light)" content="#ffffff">\n'
        f'  <meta name="theme-color" media="(prefers-color-scheme: dark)" content="{DARK_THEME_COLOR}">\n'
        f"  {NOT_FOUND_BOOTSTRAP}\n"
        '  <link rel="icon" href="/favicon.ico" sizes="32x32">\n'
        f'  <link rel="icon" type="image/png" sizes="32x32" href="/{favicons.png_32}">\n'
        f'  <link rel="icon" type="image/svg+xml" href="/{favicons.svg}">\n'
        f'  <link rel="apple-touch-icon" sizes="180x180" href="/{favicons.apple_touch}">\n'
        '  <link rel="manifest" href="/site.webmanifest">\n'
        f'  <link rel="stylesheet" href="/{css}">\n'
        f'  <script defer src="/{script}"></script>\n'
        "</head>\n"
        '<body class="kpress-frame mb-home-body">\n'
        f"  {not_found_nav}\n"
        '  <main class="kpress-page-main kpress-viewport mb-home-pane">\n'
        '    <div class="mb-home-page">\n'
        '      <section class="mb-hero">\n'
        f'        <span class="mb-hero-logo-wrap"><img class="mb-hero-logo" src="/{icon}" width="64" height="64" alt=""></span>\n'
        "        <h1>Page not found.</h1>\n"
        "        <p>The page you requested does not exist on metabrowser.dev. "
        '<a href="/">Return to the overview</a> or <a href="/docs/">browse the docs</a>.</p>\n'
        "      </section>\n"
        "    </div>\n"
        "  </main>\n"
        f"  {not_found_menu}\n"
        "</body>\n"
        "</html>\n",
        glyphs,
    )
    (output / "404.html").write_text(not_found_html, encoding="utf-8")


def video(output: Path, media: Path, key: str) -> str:
    name = f"{key}.mp4"
    data = (media / name).read_bytes()
    if data[4:8] != b"ftyp" or b"moov" not in data or b"mdat" not in data:
        raise ValueError(f"Invalid video: {name}")
    return asset(output, name, data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=SITE / "dist")
    local_media = SITE / "media"
    parser.add_argument(
        "--media",
        type=Path,
        default=local_media if local_media.is_dir() else None,
        help="Directory of exported clips and stills",
    )
    parser.add_argument(
        "--retain-previous",
        action="store_true",
        help="Keep previously published hashed assets alongside the new build",
    )
    parser.add_argument(
        "--no-mirrors",
        action="store_false",
        dest="include_mirrors",
        help="Skip mirroring linked repository files outside the curated manuals",
    )
    args = parser.parse_args()
    build(
        args.output,
        args.media,
        retain_previous=args.retain_previous,
        include_mirrors=args.include_mirrors,
    )
