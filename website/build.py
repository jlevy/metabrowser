"""Build the static site offline from Markdown, the app, and reviewed media."""

import argparse
import json
import re
from dataclasses import replace
from hashlib import sha256
from html import escape
from pathlib import Path
from string import Template
from tempfile import TemporaryDirectory

import yaml
from kpress.format import (
    AssetManifest,
    DocumentInput,
    DocumentTree,
    RenderOptions,
    materialize_package_assets,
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
from website import visuals
from website.manuals import MANUALS, REPO, quick_start, readme_sections, rewrite

SITE = Path(__file__).resolve().parent
ROOT = SITE.parent
APP = ROOT / "src/metabrowser"
HOME = "website/index.md"


def asset(output: Path, name: str, data: bytes) -> str:
    """Resolve children before parents so a changed font also changes its stylesheet URL."""
    path = Path(name)
    relative = f"assets/{path.stem}-{sha256(data).hexdigest()[:20]}{path.suffix}"
    target = output / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return relative


def fonts(output: Path) -> str:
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

    def face_url(face: ResolvedFontFace) -> str:
        data = (directory / f"{face.sha256}.woff2").read_bytes()
        if len(data) != face.size_bytes or sha256(data).hexdigest() != face.sha256:
            raise ValueError(f"Invalid font file: {face.sha256}")
        return Path(asset(output, "public.woff2", data)).name

    return compile_fontset_css(fontset, manifest, face_src_fn=face_url, root_selector=":root")


def build(output: Path, media: Path | None = None) -> None:
    """Publish only complete builds. Never delete a directory supplied on the CLI."""
    output.mkdir(parents=True, exist_ok=True)
    assets = output / "assets"
    with TemporaryDirectory(dir=output.parent) as work:
        staged = Path(work)
        render(staged, media)
        files = [path.relative_to(staged) for path in staged.rglob("*") if path.is_file()]
        for path in files:
            if any((output / p).is_symlink() for p in path.parents):
                raise ValueError(f"Refusing to publish through a symlink: {path}")
        for path in sorted(files, key=lambda p: (p.suffix == ".html", p.name == "index.html")):
            target = output / path
            target.parent.mkdir(parents=True, exist_ok=True)
            (staged / path).replace(target)
        current = {file.name for file in files if file.parent == Path("assets")}
        # Prune only names this builder produced, never arbitrary user files.
        for file in assets.iterdir():
            if (
                file.name not in current
                and re.fullmatch(
                    r"[a-z][a-z0-9-]*-[a-f0-9]{20}\.(css|js|png|jpg|woff2|txt|webp|mp4)", file.name
                )
                and file.is_file()
            ):
                file.unlink()


def render(output: Path, media: Path | None) -> None:
    """A checkout has a still gallery. A filmed build requires the complete local set."""
    source = (SITE / "index.md").read_text(encoding="utf-8")
    _, front, body = source.split("---\n", 2)
    settings = yaml.safe_load(front)
    manuals = {path: (ROOT / path).read_text(encoding="utf-8") for path in MANUALS}
    sections = readme_sections(manuals["README.md"])
    manuals["README.md"] = "\n\n".join(sections.values()) + "\n"
    launch = quick_start(sections["Quick Start"], manuals["docs/guide-installation.md"])

    examples: list[str] = []
    if settings["examples"][0]["target"] != "." or next(iter(settings["demos"])) != "overview":
        raise ValueError(
            "The no-script defaults are the current folder and the repository overview"
        )
    for index, example in enumerate(settings["examples"]):
        examples.append(
            f'<button class="tab-btn{" active" if index == 0 else ""}" aria-pressed="{str(index == 0).lower()}" '
            f'data-target="{escape(example["target"])}" '
            f'data-search="{escape(example.get("search", ""))}">{escape(example["name"])}</button>'
        )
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

    glyphs = visuals.icons(APP)
    gallery = Template((SITE / "template.html").read_text(encoding="utf-8")).substitute(
        **glyphs,
        dmg=escape(launch.dmg),
        macos=escape(launch.macos),
        command=escape(launch.command),
        cover=posters["overview"],
        caption=escape(settings["demos"]["overview"][1]),
        examples="".join(examples),
        tabs="".join(tabs),
        tour=escape(tour),
        tour_title="Full walkthrough" if media else "Watch the demo",
    )
    styles = (
        visuals.theme(APP)
        + f"\n:root {{ --doc-max-chars: {DOC_MAX_CHARS_DEFAULT}; }}\n"
        + fonts(output)
        + (SITE / "site.css").read_text(encoding="utf-8")
    )
    css = asset(output, "site.css", styles.encode())
    icon = asset(output, "metabrowser.png", (ROOT / "images/metabrowser-icon.png").read_bytes())
    script = asset(output, "site.js", (SITE / "site.js").read_bytes())
    notices = visuals.notices(APP) + "\n" + (SITE / "fonts/OFL.txt").read_text(encoding="utf-8")
    credits = asset(output, "credits.txt", notices.encode())
    header = Template((SITE / "header.html").read_text(encoding="utf-8"))

    def save_image(name: str, data: bytes) -> str:
        return asset(output, name, data)

    # Keep KPress's relative CSS, module and font imports intact. The same
    # content stamp the app uses gives the entire subtree immutable URLs.
    stamp = kpress_asset_url_prefix().rstrip("/").split("/")[-1]
    if not re.fullmatch("@[a-f0-9]+", stamp):
        raise ValueError("Could not fingerprint KPress assets")
    directory = f"assets/kpress-{stamp[1:]}"
    manifest = AssetManifest()

    def publish(source: str, route: str, markdown: str) -> None:
        nonlocal manifest
        home = source == HOME
        base = "" if home else "../"
        start = "" if home else "../index.html"
        nav = header.substitute(
            github=glyphs["github"],
            icon=base + icon,
            home=start,
            repo=REPO,
            docs=base + MANUALS["docs/README.md"],
            start_state=" active" if home else "",
            docs_state="" if home else " active",
            start_current=' aria-current="location"' if home else "",
            docs_current="" if home else ' aria-current="page"',
        )
        canonical = route.removesuffix("index.html")
        head = (
            f'<link rel="canonical" href="https://metabrowser.dev/{canonical}">\n'
            f'<link rel="icon" href="{base}{icon}">\n'
            f'<link rel="stylesheet" href="{base}{css}">'
        )
        if home:
            head += (
                f'<meta property="og:image" content="https://metabrowser.dev/{posters["overview"]}">'
                f'<script defer src="{script}"></script>'
            )

        def transform(tree: DocumentTree) -> DocumentTree:
            tree = rewrite(tree, source, save_image)
            if not home:
                return tree
            slot = "<p>METABROWSER_GALLERY</p>"
            if tree.html.count(slot) != 1:
                raise ValueError("Expected one <!-- demos --> slot")
            return replace(tree, html=tree.html.replace(slot, gallery))

        title = markdown.splitlines()[0].removeprefix("# ").replace("**", "").rstrip(".")
        page = render_page(
            DocumentInput(
                title=f"{title} | Metabrowser",
                source_path=source,
                logical_path=route,
                source_text=markdown,
                trust_mode="sanitized",
            ),
            RenderOptions(
                **document_options(),
                content_card=False,
                widgets={"settings": "off"},
                include_toc="off" if home else "auto",
                asset_mode="linked",
                asset_url_prefix=f"{base}{directory}/",
                head_extra_html=head,
                header_html=nav,
                transform_tree=transform,
                footer_html=f'<a href="{start}#get-started">Get started</a>'
                f'<a href="{base}docs/installation.html">Installation</a>'
                f'<a href="{base}docs/interface.html">User guide</a>'
                f'<a href="{base}{credits}">Credits</a>',
            ),
        )
        if page.diagnostics:
            raise ValueError(f"{source}: {page.diagnostics}")
        # Different page depths address the same output files.
        local = [replace(item, public_url=None) for item in page.assets.assets]
        manifest = manifest.merged(replace(page.assets, assets=local))
        target = output / route
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(page.html, encoding="utf-8")

    publish(HOME, "index.html", body.strip().replace("<!-- demos -->", "METABROWSER_GALLERY"))
    for path, route in MANUALS.items():
        publish(path, route, manuals[path])
    materialize_package_assets(manifest, output / directory)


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
    args = parser.parse_args()
    build(args.output, args.media)
