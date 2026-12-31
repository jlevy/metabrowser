"""Build the single-page site offline from Markdown, the app, and reviewed media."""

import argparse
import json
import re
from hashlib import sha256
from html import escape
from pathlib import Path
from string import Template
from tempfile import TemporaryDirectory

import yaml
from kpress.format import DocumentInput, RenderOptions, render_fragment

from metabrowser.fonts import (
    compile_fontset_base_css,
    load_builtin_fontset,
    load_builtin_fontset_text,
)
from metabrowser.fonts.cache import packaged_yaml_digest, parse_manifest_bytes
from metabrowser.fonts.schema import ResolvedFontFace
from website import visuals

SITE = Path(__file__).resolve().parent
ROOT = SITE.parent
APP = ROOT / "src/metabrowser"
REPO = "https://github.com/jlevy/metabrowser"


def prose(text: str) -> str:
    """Keep KPress's sanitized article and omit its unused interactive chrome."""
    result = render_fragment(
        DocumentInput(
            title="", source_text=text.strip(), source_path="index.md", trust_mode="sanitized"
        ),
        RenderOptions(show_doc_header=False, include_toc="off"),
    )
    _, start, article = result.html.partition("<article ")
    if not start or result.diagnostics:
        raise ValueError(f"Unexpected KPress output: {result.diagnostics}")
    return start + article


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

    return compile_fontset_base_css(fontset, manifest, face_src_fn=face_url, family_tag="mb site")


def build(output: Path, media: Path | None = None) -> None:
    """Publish only complete builds. Never delete a directory supplied on the CLI."""
    output.mkdir(parents=True, exist_ok=True)
    assets = output / "assets"
    if assets.is_symlink():
        raise ValueError("Refusing to publish through a symlinked assets directory")
    assets.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as work:
        staged = Path(work)
        render(staged, media)
        current = {file.name for file in (staged / "assets").iterdir()}
        for name in current:
            (staged / "assets" / name).replace(assets / name)
        (staged / "index.html").replace(output / "index.html")
        # Prune only names this builder produced, never arbitrary user files.
        for file in assets.iterdir():
            if (
                file.name not in current
                and re.fullmatch(
                    r"[a-z][a-z0-9-]*-[a-f0-9]{20}\.(css|js|png|woff2|txt|webp|mp4)", file.name
                )
                and file.is_file()
            ):
                file.unlink()


def render(output: Path, media: Path | None) -> None:
    """A checkout has a still gallery. A filmed build requires the complete local set."""
    source = (SITE / "index.md").read_text(encoding="utf-8")
    _, front, body = source.split("---\n", 2)
    settings = yaml.safe_load(front)
    intro, details = body.split("<!-- demos -->")
    examples: list[str] = []
    if settings["examples"][0]["target"] != "." or next(iter(settings["demos"])) != "overview":
        raise ValueError(
            "The no-script defaults are the current folder and the repository overview"
        )
    for index, example in enumerate(settings["examples"]):
        examples.append(
            f'<button aria-pressed="{str(index == 0).lower()}" '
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
            f'<a href="{posters[key]}" id="demo-{key}" data-caption="{escape(description)}"'
            f"{movie}>{escape(name)}</a>"
        )

    if media:
        tour = video(output, media, "walkthrough")
    else:
        release = json.loads(
            (ROOT / "docs/demos/metabrowser-demo.json").read_text(encoding="utf-8")
        )
        tour = release["base_url"] + release["assets"]["video"]["name"]

    styles = visuals.theme(APP) + fonts(output) + (SITE / "site.css").read_text(encoding="utf-8")
    licenses = visuals.notices(APP) + "\n" + (SITE / "fonts/OFL.txt").read_text(encoding="utf-8")
    page = Template((SITE / "template.html").read_text(encoding="utf-8")).substitute(
        **visuals.icons(APP),
        repo=REPO,
        docs=f"{REPO}/blob/main/docs",
        intro=prose(intro),
        details=prose(details),
        icon=asset(output, "metabrowser.png", (ROOT / "images/metabrowser-icon.png").read_bytes()),
        styles=asset(output, "site.css", styles.encode()),
        script=asset(output, "site.js", (SITE / "site.js").read_bytes()),
        licenses=asset(output, "credits.txt", licenses.encode()),
        cover=posters["overview"],
        caption=escape(settings["demos"]["overview"][1]),
        examples="".join(examples),
        tabs="".join(tabs),
        tour=escape(tour),
        tour_title="Full walkthrough" if media else "Watch the demo",
    )
    (output / "index.html").write_text(page, encoding="utf-8")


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
