"""The README's demo video: hosted on a GitHub release, declared by digest in the tree.

Neither the GIF the README shows nor the MP4 it links to is committed. Both are assets of
the release that recorded them, and ``images/metabrowser-demo.json`` declares that release
and each asset's name, size, and SHA-256. The README names the tag in both URLs, so an old
commit's README keeps showing its own recording.
``docs/project/specs/active/plan-2026-12-01-readme-demo-video-release-artifact.md`` has
the design; ``docs/publishing.md`` says when each command runs:

    python -m devtools.demo_video check              # offline: the README matches the declaration
    python -m devtools.demo_video check --release    # online: the release holds the declared bytes
    python -m devtools.demo_video publish --release macos-v0.1.0 \\
        --image attic/gui-demo/quick-macos-frame.gif --video attic/gui-demo/quick-macos-frame.mp4

GitHub serves a release asset as ``application/octet-stream`` with
``content-disposition: attachment``, and github.com's Content Security Policy admits the
asset host for images but not for media. Browsers sniff an image's format, so the GIF can
be embedded; the MP4 can only be linked, and opens as a download.

``publish`` attaches the two files to the release the tag names, a draft or a published
release that is still mutable; it never creates, publishes, or deletes a release, and
never replaces an asset.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, cast

ROOT: Final = Path(__file__).resolve().parents[1]
REPOSITORY: Final = "jlevy/metabrowser"
README: Final = Path("README.md")
DECLARATION: Final = Path("images/metabrowser-demo.json")
# The asset names: the README's image, by its format, and the video it links to.
# apps/macos/scripts/check-release-lib.sh admits the same names on an app release, and
# tests/test_demo_video.py pins that copy to these.
IMAGE_NAMES: Final = {".gif": "metabrowser-demo.gif", ".webp": "metabrowser-demo.webp"}
VIDEO_NAME: Final = "metabrowser-demo.mp4"
# Both release series. The first recording goes on the CLI's published v0.15.0, since no
# macOS app release existed when it was made; a re-record goes on the release it is made
# for, `v*` or `macos-v*` (the plan's "Which Release").
RELEASE_TAG: Final = re.compile(r"(?:macos-)?v\d+\.\d+\.\d+")
SHA256: Final = re.compile(r"[0-9a-f]{64}")
# Any reference to a demo file: a release URL in any form, repository, or tag, or a path
# in the tree. The README may name only the declared URLs. The declaration itself is not
# a demo file.
DEMO_REF: Final = re.compile(r"[^\s()\[\]\"'<>`]*metabrowser-demo\.(?!json\b)\w+")
# What a README shows no reader: HTML comments and fenced code blocks, an unclosed fence
# running to the end as CommonMark has it.
HIDDEN: Final = re.compile(
    r"<!--.*?(?:-->|\Z)|^ {0,3}(?P<fence>`{3,}|~{3,}).*?(?:^ {0,3}(?P=fence)[`~]*[ \t]*$|\Z)",
    re.DOTALL | re.MULTILINE,
)
# `gh release view` answers in about a second; an upload of the two files (about 27 MB
# for the framed take of 2026-12-01) takes as long as the connection needs.
GH_VIEW_TIMEOUT_S: Final = 60
GH_UPLOAD_TIMEOUT_S: Final = 900
READ_CHUNK_BYTES: Final = 1 << 20

type Json = dict[str, object]
type Gh = Callable[[Sequence[str], float], str]


class DemoError(Exception):
    """A declaration, README, file, or release the demo cannot use, with what to do."""


@dataclass(frozen=True)
class Asset:
    name: str
    size: int
    sha256: str

    def as_json(self) -> Json:
        return {"name": self.name, "size": self.size, "sha256": self.sha256}


@dataclass(frozen=True)
class Declaration:
    release: str
    image: Asset
    video: Asset

    def url(self, asset: Asset) -> str:
        return f"https://github.com/{REPOSITORY}/releases/download/{self.release}/{asset.name}"

    def as_json(self) -> Json:
        return {
            "release": self.release,
            "assets": {"image": self.image.as_json(), "video": self.video.as_json()},
        }

    def text(self) -> str:
        return json.dumps(self.as_json(), indent=2) + "\n"


# ── The declaration ─────────────────────────────────────────────────────────────────────


def _exact_keys(value: object, keys: set[str], where: str) -> Json:
    if not isinstance(value, dict):
        raise DemoError(f"{where} must be a JSON object")
    found = set(cast("Json", value))
    if found != keys:
        missing = ", ".join(sorted(keys - found)) or "none"
        extra = ", ".join(sorted(found - keys)) or "none"
        raise DemoError(
            f"{where} must have exactly {sorted(keys)}; missing {missing}, extra {extra}"
        )
    return cast("Json", value)


def _parse_asset(value: object, where: str, names: Sequence[str]) -> Asset:
    fields = _exact_keys(value, {"name", "size", "sha256"}, where)
    name, size, sha256 = fields["name"], fields["size"], fields["sha256"]
    if not isinstance(name, str) or name not in names:
        raise DemoError(f"{where}.name must be one of {list(names)}, not {name!r}")
    if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
        raise DemoError(f"{where}.size must be a positive integer, not {size!r}")
    if not isinstance(sha256, str) or not SHA256.fullmatch(sha256):
        raise DemoError(f"{where}.sha256 must be 64 lowercase hex digits, not {sha256!r}")
    return Asset(name, size, sha256)


def parse_declaration(text: str) -> Declaration:
    """The declaration in ``text``, parsed strictly: anything unexpected is refused."""

    try:
        value = json.loads(text)
    except json.JSONDecodeError as error:
        raise DemoError(f"{DECLARATION} is not JSON: {error}") from error
    top = _exact_keys(value, {"release", "assets"}, str(DECLARATION))
    release = top["release"]
    if not isinstance(release, str) or not RELEASE_TAG.fullmatch(release):
        raise DemoError(
            f"{DECLARATION} release must be a tag such as macos-v0.1.0, not {release!r}"
        )
    assets = _exact_keys(top["assets"], {"image", "video"}, f"{DECLARATION} assets")
    return Declaration(
        release,
        _parse_asset(assets["image"], f"{DECLARATION} assets.image", list(IMAGE_NAMES.values())),
        _parse_asset(assets["video"], f"{DECLARATION} assets.video", [VIDEO_NAME]),
    )


def read_declaration(root: Path) -> Declaration | None:
    path = root / DECLARATION
    if not path.exists():
        return None
    return parse_declaration(path.read_text(encoding="utf-8"))


# ── The README ──────────────────────────────────────────────────────────────────────────


def embed_markdown(declaration: Declaration) -> str:
    """The README's demo: the GIF from the release, linked to the MP4 beside it."""

    image, video = declaration.url(declaration.image), declaration.url(declaration.video)
    return f"[![Metabrowser’s demo video]({image})]({video})"


def readme_problems(readme: str, declaration: Declaration | None) -> list[str]:
    """What is wrong with the README's demo references, given the declaration (or its
    absence). References a reader never sees, in comments and code fences, are ignored."""

    shown = HIDDEN.sub("", readme)
    found = DEMO_REF.findall(shown)
    if declaration is None:
        return [
            f"{README} names {ref}, but no {DECLARATION} declares a demo"
            for ref in dict.fromkeys(found)
        ]
    image, video = declaration.url(declaration.image), declaration.url(declaration.video)
    problems = [
        f"{README} names {ref}, which {DECLARATION} does not declare; it declares {image} and {video}"
        for ref in dict.fromkeys(found)
        if ref not in (image, video)
    ]
    embed = re.compile(r"\[!\[[^\]]*\]\(" + re.escape(image) + r"\)\]\(" + re.escape(video) + r"\)")
    embeds = len(embed.findall(shown))
    if embeds != 1:
        problems.append(
            f"{README} must embed the declared demo exactly once, as an image linked to its "
            f"video, such as {embed_markdown(declaration)}; it does {embeds} times"
        )
    elif found.count(image) != 1 or found.count(video) != 1:
        problems.append(f"{README} must name each declared demo asset only in its embed")
    return problems


def point_readme(readme: str, declaration: Declaration) -> str:
    """The README with each demo reference pointed at the declared release's asset of its
    kind; a reference of another kind is left for the check to name."""

    image = declaration.url(declaration.image)
    targets = dict.fromkeys(IMAGE_NAMES, image) | {".mp4": declaration.url(declaration.video)}
    return DEMO_REF.sub(
        lambda match: targets.get(Path(match.group(0)).suffix, match.group(0)), readme
    )


# ── The release ─────────────────────────────────────────────────────────────────────────


def run_gh(args: Sequence[str], timeout: float) -> str:
    """One ``gh`` command's output; any failure is a DemoError naming the command."""

    command = ["gh", *args]
    try:
        completed = subprocess.run(
            command, capture_output=True, text=True, timeout=timeout, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise DemoError(f"`{' '.join(command)}` did not finish: {error}") from error
    if completed.returncode != 0:
        raise DemoError(f"`{' '.join(command)}` failed: {completed.stderr.strip()}")
    return completed.stdout


def read_release(tag: str, gh: Gh) -> Json:
    """The release's draft and immutable states and its assets, drafts included."""

    answer = gh(
        [
            "release",
            "view",
            tag,
            "--repo",
            REPOSITORY,
            "--json",
            "tagName,isDraft,isImmutable,assets",
        ],
        GH_VIEW_TIMEOUT_S,
    )
    try:
        value: object = json.loads(answer)
    except json.JSONDecodeError as error:
        raise DemoError(f"gh release view {tag} answered with no JSON: {error}") from error
    release = cast("Json", value) if isinstance(value, dict) else None
    if release is None or release.get("tagName") != tag:
        raise DemoError(f"the release read is not {tag}'s: {answer[:200]}")
    return release


def _assets_by_name(release: Json) -> dict[str, Mapping[str, object]]:
    assets = release.get("assets")
    if not isinstance(assets, list):
        raise DemoError("the release read has no asset list")
    return {
        str(asset.get("name")): asset
        for asset in cast("list[Mapping[str, object]]", assets)
        if isinstance(asset, dict)
    }


def asset_problem(asset: Asset, attached: Mapping[str, object] | None) -> str | None:
    """Why the attached asset is not the declared one, or None when it is."""

    if attached is None:
        return f"{asset.name} is not attached"
    if attached.get("state") != "uploaded":
        return f"{asset.name} is {attached.get('state')!r}, not uploaded"
    if attached.get("size") != asset.size:
        return f"{asset.name} is {attached.get('size')} bytes, not the declared {asset.size}"
    if attached.get("digest") != f"sha256:{asset.sha256}":
        return f"{asset.name} has digest {attached.get('digest')!r}, not sha256:{asset.sha256}"
    return None


def assets_problems(declaration: Declaration, release: Json) -> list[str]:
    """Why the release's assets are not the declared ones, draft or not."""

    attached = _assets_by_name(release)
    problems = (
        asset_problem(asset, attached.get(asset.name))
        for asset in (declaration.image, declaration.video)
    )
    return [f"{declaration.release}: {problem}" for problem in problems if problem is not None]


def release_problems(declaration: Declaration, release: Json) -> list[str]:
    """Why the declared release does not serve the declared assets to everyone: a draft's
    assets are not public, so a README naming them shows a broken image."""

    problems = assets_problems(declaration, release)
    if release.get("isDraft") is not False:
        problems.insert(
            0,
            f"{declaration.release} is a draft, so its assets are not public; commit the "
            "declaration once the owner has published it",
        )
    return problems


def tracked_demo_files(root: Path) -> list[str]:
    """The demo files git tracks under ``root``, which must be none: the demo lives only
    on its release."""

    try:
        completed = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z", "--", "*metabrowser-demo.*"],
            capture_output=True,
            text=True,
            timeout=GH_VIEW_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise DemoError(f"`git ls-files` did not finish: {error}") from error
    if completed.returncode != 0:
        raise DemoError(f"`git ls-files` failed: {completed.stderr.strip()}")
    return [
        path
        for path in completed.stdout.split("\0")
        if path and DEMO_REF.fullmatch(Path(path).name)
    ]


# ── Publishing ──────────────────────────────────────────────────────────────────────────


def describe(path: Path, name: str) -> Asset:
    """The file at ``path`` as the asset ``name``, after checking it is that kind of file."""

    try:
        with path.open("rb") as file:
            head = file.read(12)
            digest = hashlib.sha256(head)
            size = len(head)
            while chunk := file.read(READ_CHUNK_BYTES):
                digest.update(chunk)
                size += len(chunk)
    except OSError as error:
        raise DemoError(f"cannot read {path}: {error}") from error
    if name.endswith(".gif") and head[:6] not in (b"GIF87a", b"GIF89a"):
        raise DemoError(f"{path} is not a GIF")
    if name.endswith(".webp") and (head[:4] != b"RIFF" or head[8:12] != b"WEBP"):
        raise DemoError(f"{path} is not a WebP")
    if name.endswith(".mp4") and head[4:8] != b"ftyp":
        raise DemoError(f"{path} is not an MP4: it has no ftyp box")
    return Asset(name, size, digest.hexdigest())


def publish(
    root: Path,
    tag: str,
    image_path: Path,
    video_path: Path,
    *,
    gh: Gh = run_gh,
) -> Declaration:
    """Attach the two files to the release ``tag``, a draft or a published one, check
    GitHub's digests, and write the declaration and the README's demo URLs. The README's
    image is a GIF or a WebP, named by its suffix. Returns the declaration."""

    if not RELEASE_TAG.fullmatch(tag):
        raise DemoError(f"RELEASE must be a tag such as v0.15.0 or macos-v0.1.0, not {tag!r}")
    image_name = IMAGE_NAMES.get(image_path.suffix.lower())
    if image_name is None:
        raise DemoError(f"{image_path} must be one of {sorted(IMAGE_NAMES)}, by its suffix")
    declaration = Declaration(
        tag, describe(image_path, image_name), describe(video_path, VIDEO_NAME)
    )
    release = read_release(tag, gh)
    attached = _assets_by_name(release)
    uploads: list[tuple[Asset, Path]] = []
    for asset, path in ((declaration.image, image_path), (declaration.video, video_path)):
        if asset.name not in attached:
            uploads.append((asset, path))
        elif asset_problem(asset, attached[asset.name]) is not None:
            state = attached[asset.name].get("state")
            held = (
                "with other bytes. Look at it on the release"
                if state == "uploaded"
                else f"from an upload that did not finish (state {state!r})"
            )
            raise DemoError(
                f"{tag} already holds {asset.name} {held}; to replace it, run "
                f"`gh release delete-asset {tag} {asset.name} --repo {REPOSITORY}`, "
                "then this again"
            )
    if uploads:
        # `gh release upload` names an asset after its file, so each is staged under its name.
        with tempfile.TemporaryDirectory(prefix="metabrowser-demo-") as staging:
            staged = [Path(staging) / asset.name for asset, _ in uploads]
            for (_, path), target in zip(uploads, staged, strict=True):
                shutil.copyfile(path, target)
            gh(
                ["release", "upload", tag, *map(str, staged), "--repo", REPOSITORY],
                GH_UPLOAD_TIMEOUT_S,
            )
    problems = assets_problems(declaration, read_release(tag, gh))
    if problems:
        raise DemoError("after the upload, " + "; ".join(problems))
    (root / DECLARATION).write_text(declaration.text(), encoding="utf-8")
    readme_path = root / README
    readme = readme_path.read_text(encoding="utf-8")
    readme_path.write_text(point_readme(readme, declaration), encoding="utf-8")
    return declaration


# ── The command ─────────────────────────────────────────────────────────────────────────


def main(argv: list[str] | None = None, root: Path = ROOT, gh: Gh = run_gh) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m devtools.demo_video",
        description="Check or publish the README's demo, hosted on a GitHub release.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    check_parser = commands.add_parser("check", help="the README's demo URLs match the declaration")
    check_parser.add_argument(
        "--release",
        action="store_true",
        help="also read the declared release and require its assets' sizes and digests",
    )
    publish_parser = commands.add_parser(
        "publish", help="attach a recording to a release and write the declaration"
    )
    publish_parser.add_argument("--release", required=True, metavar="TAG", help="the release's tag")
    publish_parser.add_argument(
        "--image", required=True, type=Path, help="the README's image, a .gif or a .webp"
    )
    publish_parser.add_argument("--video", required=True, type=Path, help="the MP4 it links to")
    args = parser.parse_args(argv)

    try:
        if args.command == "publish":
            declaration = publish(root, args.release, args.image, args.video, gh=gh)
            print(
                f"Attached {declaration.image.name} and {VIDEO_NAME} to {declaration.release} "
                f"and wrote {DECLARATION}."
            )
            readme = (root / README).read_text(encoding="utf-8")
            if readme_problems(readme, declaration):
                print(
                    f"Put the demo in {README}, then run `make demo-check`:\n\n{embed_markdown(declaration)}"
                )
            else:
                print(f"{README} names the new assets.")
            return 0
        declaration = read_declaration(root)
        problems = readme_problems((root / README).read_text(encoding="utf-8"), declaration)
        problems += [
            f"{path} is a demo file in the tree; the demo lives only on its release"
            for path in tracked_demo_files(root)
        ]
        if args.release and declaration is not None:
            problems += release_problems(declaration, read_release(declaration.release, gh))
    except DemoError as error:
        print(error, file=sys.stderr)
        return 1
    if problems:
        print("Demo checks failed:")
        print("\n".join(f"- {problem}" for problem in problems))
        return 1
    if declaration is None:
        unread = ", so there is no release to read" if args.release else ""
        print(f"Demo checks passed: no demo is declared{unread}, and the README names none.")
    else:
        where = f" and the published {declaration.release} holds them" if args.release else ""
        print(f"Demo checks passed: the README names the declared assets{where}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
