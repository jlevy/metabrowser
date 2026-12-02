"""The README's demo, hosted on a release: what `devtools/demo_video.py` declares, checks,
and publishes, against a stand-in `gh` that keeps releases in memory."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest

from devtools import demo_video
from devtools.demo_video import (
    DECLARATION,
    GIF_NAME,
    README,
    STILL_NAME,
    VIDEO_NAME,
    WEBP_NAME,
    Asset,
    Declaration,
    DemoError,
    embed_html,
    parse_declaration,
    picture_html,
    point_readme,
    publish,
    readme_problems,
)

ROOT = Path(__file__).resolve().parents[1]
WEBP = b"RIFF\x00\x01\x00\x00WEBPVP8X" + bytes(range(100))
GIF = b"GIF89a" + bytes(range(200))
PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(120))
MP4 = b"\x00\x00\x00\x18ftypisom" + bytes(range(150))
TAG = "macos-v0.1.0"


def asset(name: str, payload: bytes) -> Asset:
    return Asset(name, len(payload), hashlib.sha256(payload).hexdigest())


DEMO = Declaration(
    TAG,
    asset(WEBP_NAME, WEBP),
    asset(GIF_NAME, GIF),
    asset(STILL_NAME, PNG),
    asset(VIDEO_NAME, MP4),
)
ALL_NAMES = sorted([WEBP_NAME, GIF_NAME, STILL_NAME, VIDEO_NAME])


def on(tag: str) -> Declaration:
    return Declaration(tag, DEMO.webp, DEMO.gif, DEMO.still, DEMO.video)


class FakeGh:
    """`gh release view` and `gh release upload` over releases held in memory. An upload
    records each file's size and digest as GitHub would, or other bytes when `corrupt`."""

    def __init__(self, releases: dict[str, dict[str, object]], corrupt: bool = False) -> None:
        self.releases = releases
        self.corrupt = corrupt
        self.uploads: list[str] = []

    def __call__(self, args: Sequence[str], timeout: float) -> str:
        assert timeout > 0
        command, tag = list(args[:2]), args[2]
        if tag not in self.releases:
            raise DemoError(f"release not found: {tag}")
        release = self.releases[tag]
        if command == ["release", "view"]:
            return json.dumps({"tagName": tag, **release})
        assert command == ["release", "upload"], args
        assets = release["assets"]
        assert isinstance(assets, list)
        for path in map(Path, args[3 : args.index("--repo")]):
            payload = path.read_bytes() + (b"!" if self.corrupt else b"")
            self.uploads.append(path.name)
            assets.append(
                {
                    "name": path.name,
                    "size": len(payload),
                    "digest": f"sha256:{hashlib.sha256(payload).hexdigest()}",
                    "state": "uploaded",
                }
            )
        return ""


def draft(*assets: dict[str, object], is_draft: bool = True) -> dict[str, object]:
    return {"isDraft": is_draft, "isImmutable": False, "assets": list(assets)}


def attached(declared: Asset) -> dict[str, object]:
    return {
        "name": declared.name,
        "size": declared.size,
        "digest": f"sha256:{declared.sha256}",
        "state": "uploaded",
    }


def all_attached() -> list[dict[str, object]]:
    return [attached(declared) for declared in DEMO.assets]


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "images").mkdir()
    (tmp_path / README).write_text("# Metabrowser\n\n![A screenshot](images/screenshot.jpg)\n")
    (tmp_path / "take.webp").write_bytes(WEBP)
    (tmp_path / "take.gif").write_bytes(GIF)
    (tmp_path / "take.png").write_bytes(PNG)
    (tmp_path / "take.mp4").write_bytes(MP4)
    return tmp_path


def publish_take(
    checkout: Path,
    gh: FakeGh,
    tag: str = TAG,
    webp: str = "take.webp",
    gif: str = "take.gif",
    still: str = "take.png",
    video: str = "take.mp4",
) -> Declaration:
    paths = (checkout / webp, checkout / gif, checkout / still, checkout / video)
    return publish(checkout, tag, *paths, gh=gh)


# ── The declaration ─────────────────────────────────────────────────────────────────────


def test_a_declaration_round_trips() -> None:
    assert parse_declaration(DEMO.text()) == DEMO


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d.pop("release"), "missing release"),
        (lambda d: d.update(note="x"), "extra note"),
        (lambda d: d.update(release="0.1.0"), "must be a tag"),
        (lambda d: d.update(release="v0.1"), "must be a tag"),
        (lambda d: d["assets"].pop("gif"), "missing gif"),
        (lambda d: d["assets"].pop("still"), "missing still"),
        (lambda d: d["assets"]["still"].update(name=GIF_NAME), "must be 'metabrowser-demo.png'"),
        (lambda d: d["assets"].update(image=d["assets"].pop("webp")), "extra image"),
        (lambda d: d["assets"]["webp"].update(name="demo.webp"), "must be 'metabrowser-demo.webp'"),
        (lambda d: d["assets"]["gif"].update(name=WEBP_NAME), "must be 'metabrowser-demo.gif'"),
        (lambda d: d["assets"]["video"].update(size=True), "positive integer"),
        (lambda d: d["assets"]["video"].update(size=0), "positive integer"),
        (lambda d: d["assets"]["gif"].update(sha256="ABC"), "64 lowercase hex"),
        (lambda d: d["assets"]["webp"].update(url="x"), "extra url"),
    ],
)
def test_a_declaration_is_parsed_strictly(
    change: Callable[[dict[str, Any]], object], message: str
) -> None:
    value: dict[str, Any] = json.loads(json.dumps(DEMO.as_json()))
    change(value)
    with pytest.raises(DemoError, match=re.escape(message)):
        parse_declaration(json.dumps(value))


def test_the_app_release_check_admits_the_same_asset_names() -> None:
    script = (ROOT / "apps/macos/scripts/check-release-lib.sh").read_text(encoding="utf-8")
    names = dict(re.findall(r"^demo_(webp|gif|still|video)=(\S+)$", script, re.MULTILINE))
    assert names == {"webp": WEBP_NAME, "gif": GIF_NAME, "still": STILL_NAME, "video": VIDEO_NAME}


# ── The README ──────────────────────────────────────────────────────────────────────────


def test_a_readme_without_a_declaration_names_no_demo() -> None:
    assert readme_problems("# Metabrowser\n", None) == []
    url = f"https://github.com/jlevy/metabrowser/releases/download/{TAG}/{GIF_NAME}"
    assert readme_problems(f"![demo]({url})\n", None) == [
        f"{README} names {url}, but no {DECLARATION} declares a demo"
    ]


def test_the_declared_embed_passes() -> None:
    readme = f"# Metabrowser\n\n{embed_html(DEMO)}\n\nMore prose.\n"
    assert readme_problems(readme, DEMO) == []


def test_the_embed_offers_the_still_first_and_links_the_video_outside_the_picture() -> None:
    # A browser takes the first matching <source>, so reduced motion must be asked first;
    # a link around the picture would turn a click on the image into a download.
    picture = picture_html(DEMO)
    still, webp = picture.index(DEMO.url(DEMO.still)), picture.index(DEMO.url(DEMO.webp))
    assert "prefers-reduced-motion: reduce" in picture[:still] and still < webp
    assert DEMO.url(DEMO.video) not in picture
    picture_end = embed_html(DEMO).index("</picture>")
    assert embed_html(DEMO).index(DEMO.url(DEMO.video)) > picture_end


def test_an_embed_across_lines_with_its_own_alt_text_passes() -> None:
    still, webp, gif, video = (
        DEMO.url(declared) for declared in (DEMO.still, DEMO.webp, DEMO.gif, DEMO.video)
    )
    readme = (
        "<picture>\n"
        f'  <source media="(prefers-reduced-motion:reduce)"\n    srcset="{still}" />\n'
        f'  <source srcset="{webp}" type="image/webp" />\n'
        f'  <img src="{gif}" alt="Metabrowser’s macOS app opening a folder’s overview"\n'
        '    width="1200">\n</picture>\n\n'
        f'<a href="{video}">The demo video</a>\n'
    )
    assert readme_problems(readme, DEMO) == []


@pytest.mark.parametrize(
    ("readme", "message"),
    [
        ("# Metabrowser\n", "shows it 0 times"),
        (f"![demo]({DEMO.url(DEMO.gif)})\n", "shows it 0 times"),
        (f"[![demo]({DEMO.url(DEMO.gif)})]({DEMO.url(DEMO.video)})\n", "shows it 0 times"),
        (embed_html(on("macos-v0.0.9")), "which images/metabrowser-demo.json does not declare"),
        (embed_html(DEMO).replace(' type="image/webp"', ""), "shows it 0 times"),
        (embed_html(DEMO) + "\n" + embed_html(DEMO), "shows it 2 times"),
        (
            embed_html(DEMO) + f"\n[the video]({DEMO.url(DEMO.video)})",
            "link the video exactly once",
        ),
        (picture_html(DEMO), "link the video exactly once"),
        (
            embed_html(DEMO).replace(
                f'<source media="(prefers-reduced-motion: reduce)" '
                f'srcset="{DEMO.url(DEMO.still)}">',
                "",
            ),
            "shows it 0 times",
        ),
        (embed_html(DEMO) + "\n" + DEMO.url(DEMO.webp).replace("https:", "http:"), "http://"),
        (
            embed_html(DEMO) + "\n" + DEMO.url(DEMO.gif).replace("//github", "//www.github"),
            "www.github.com",
        ),
        (
            embed_html(DEMO)
            + "\n"
            + DEMO.url(DEMO.video).replace(f"download/{TAG}", "latest/download"),
            "releases/latest/download",
        ),
        (embed_html(DEMO) + "\n![still](images/metabrowser-demo.gif)", "images/metabrowser-demo"),
        (f"<!--\n{embed_html(DEMO)}\n-->\n", "shows it 0 times"),
        (f"```html\n{embed_html(DEMO)}\n```\n", "shows it 0 times"),
        (f"~~~~\n{embed_html(DEMO)}\n", "shows it 0 times"),
    ],
)
def test_a_readme_that_strays_from_the_declaration_fails(readme: str, message: str) -> None:
    problems = readme_problems(readme, DEMO)
    assert any(message in problem for problem in problems), problems


def test_a_readme_without_a_declaration_names_no_demo_file() -> None:
    problems = readme_problems("![still](images/metabrowser-demo.gif)\n", None)
    assert problems == [
        f"{README} names images/metabrowser-demo.gif, but no {DECLARATION} declares a demo"
    ]


def test_references_a_reader_never_sees_are_ignored() -> None:
    hidden = f"<!-- {DEMO.url(DEMO.webp)} -->\n\n```\nimages/metabrowser-demo.gif\n```\n"
    assert readme_problems(hidden, None) == []
    assert readme_problems(f"{hidden}\n{embed_html(DEMO)}\n", DEMO) == []


def test_pointing_the_readme_moves_each_url_to_the_declared_release() -> None:
    readme = f"# Metabrowser\n\n{embed_html(on('macos-v0.0.9'))}\n"
    pointed = point_readme(readme, DEMO)
    assert pointed == f"# Metabrowser\n\n{embed_html(DEMO)}\n"
    assert readme_problems(pointed, DEMO) == []


# ── Publishing ──────────────────────────────────────────────────────────────────────────


def test_publish_attaches_to_the_draft_and_writes_the_declaration(checkout: Path) -> None:
    (checkout / README).write_text(f"# Metabrowser\n\n{embed_html(on('macos-v0.0.9'))}\n")
    gh = FakeGh({TAG: draft()})
    assert publish_take(checkout, gh) == DEMO
    assert sorted(gh.uploads) == ALL_NAMES
    assert parse_declaration((checkout / DECLARATION).read_text()) == DEMO
    assert readme_problems((checkout / README).read_text(), DEMO) == []


def test_publish_attaches_to_a_published_cli_release(checkout: Path) -> None:
    gh = FakeGh({"v0.15.0": draft(is_draft=False)})
    declaration = publish_take(checkout, gh, tag="v0.15.0")
    assert declaration == on("v0.15.0")
    assert sorted(gh.uploads) == ALL_NAMES
    assert demo_video.main(["check", "--release"], root=checkout, gh=gh) == 1  # no embed yet
    (checkout / README).write_text(embed_html(declaration) + "\n")
    assert demo_video.main(["check", "--release"], root=checkout, gh=gh) == 0


def test_publish_again_uploads_nothing(checkout: Path) -> None:
    gh = FakeGh({TAG: draft(*all_attached())})
    assert publish_take(checkout, gh) == DEMO
    assert gh.uploads == []


def test_publish_uploads_only_what_is_missing(checkout: Path) -> None:
    gh = FakeGh({TAG: draft(attached(DEMO.webp))})
    assert publish_take(checkout, gh) == DEMO
    assert sorted(gh.uploads) == sorted([GIF_NAME, STILL_NAME, VIDEO_NAME])


def test_publish_leaves_a_readme_without_a_demo_for_a_person(checkout: Path) -> None:
    before = (checkout / README).read_text()
    publish_take(checkout, FakeGh({TAG: draft()}))
    assert (checkout / README).read_text() == before


@pytest.mark.parametrize(
    ("releases", "message"),
    [
        (
            {TAG: draft({**attached(DEMO.gif), "size": 7})},
            "already holds metabrowser-demo.gif with other bytes",
        ),
        (
            {TAG: draft({**attached(DEMO.webp), "state": "starter"})},
            "already holds metabrowser-demo.webp from an upload that did not finish (state 'starter')",
        ),
        ({}, "release not found"),
    ],
)
def test_publish_refuses_what_it_must_not_change(
    checkout: Path, releases: dict[str, dict[str, object]], message: str
) -> None:
    gh = FakeGh(releases)
    with pytest.raises(DemoError, match=re.escape(message)):
        publish_take(checkout, gh)
    assert gh.uploads == []
    assert not (checkout / DECLARATION).exists()


@pytest.mark.parametrize(
    ("files", "message"),
    [
        ({"webp": "take.gif"}, "is not a WebP"),
        ({"gif": "take.webp"}, "is not a GIF"),
        ({"still": "take.gif"}, "is not a PNG"),
        ({"video": "take.gif"}, "no ftyp box"),
        ({"tag": "latest"}, "must be a tag"),
    ],
)
def test_publish_refuses_a_file_of_the_wrong_kind(
    checkout: Path, files: dict[str, str], message: str
) -> None:
    gh = FakeGh({TAG: draft()})
    with pytest.raises(DemoError, match=message):
        publish_take(checkout, gh, **files)
    assert gh.uploads == []


def test_publish_refuses_an_upload_github_recorded_with_other_bytes(checkout: Path) -> None:
    gh = FakeGh({TAG: draft()}, corrupt=True)
    with pytest.raises(DemoError, match="after the upload, macos-v0.1.0: metabrowser-demo.webp is"):
        publish_take(checkout, gh)
    assert not (checkout / DECLARATION).exists()


# ── The command ─────────────────────────────────────────────────────────────────────────


def declare(checkout: Path) -> None:
    (checkout / DECLARATION).write_text(DEMO.text())
    (checkout / README).write_text(embed_html(DEMO) + "\n")


def test_check_release_passes_on_the_declared_bytes(
    checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    declare(checkout)
    gh = FakeGh({TAG: draft(*all_attached(), is_draft=False)})
    assert demo_video.main(["check", "--release"], root=checkout, gh=gh) == 0
    assert "macos-v0.1.0 holds them" in capsys.readouterr().out


def test_check_release_names_each_asset_that_differs(
    checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    declare(checkout)
    gh = FakeGh(
        {
            TAG: draft(
                {**attached(DEMO.webp), "state": "starter"},
                {**attached(DEMO.gif), "digest": "sha256:0"},
                is_draft=False,
            )
        }
    )
    assert demo_video.main(["check", "--release"], root=checkout, gh=gh) == 1
    out = capsys.readouterr().out
    assert "metabrowser-demo.webp is 'starter', not uploaded" in out
    assert "metabrowser-demo.gif has digest 'sha256:0'" in out
    assert "metabrowser-demo.mp4 is not attached" in out


def test_check_release_refuses_a_draft_whose_assets_are_not_public(
    checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    declare(checkout)
    gh = FakeGh({TAG: draft(*all_attached())})
    assert demo_video.main(["check", "--release"], root=checkout, gh=gh) == 1
    assert "macos-v0.1.0 is a draft, so its assets are not public" in capsys.readouterr().out


def test_check_release_without_a_declaration_says_so(
    checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert demo_video.main(["check", "--release"], root=checkout, gh=FakeGh({})) == 0
    assert "no demo is declared, so there is no release to read" in capsys.readouterr().out


def test_check_fails_on_a_demo_file_in_the_tree(
    checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (checkout / "images" / WEBP_NAME).write_bytes(WEBP)
    assert demo_video.main(["check"], root=checkout, gh=FakeGh({})) == 0
    subprocess.run(["git", "-C", str(checkout), "add", "images"], check=True)
    assert demo_video.main(["check"], root=checkout, gh=FakeGh({})) == 1
    assert "images/metabrowser-demo.webp is a demo file in the tree" in capsys.readouterr().out


def test_check_without_the_network_reads_no_release(checkout: Path) -> None:
    declare(checkout)
    assert demo_video.main(["check"], root=checkout, gh=FakeGh({})) == 0


def test_the_repository_passes_its_own_check() -> None:
    assert demo_video.main(["check"], root=ROOT, gh=FakeGh({})) == 0
