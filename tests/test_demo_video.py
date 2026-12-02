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
    IMAGE_NAMES,
    README,
    VIDEO_NAME,
    Asset,
    Declaration,
    DemoError,
    embed_markdown,
    parse_declaration,
    point_readme,
    publish,
    readme_problems,
)

ROOT = Path(__file__).resolve().parents[1]
GIF = b"GIF89a" + bytes(range(200))
MP4 = b"\x00\x00\x00\x18ftypisom" + bytes(range(150))
WEBP = b"RIFF\x00\x01\x00\x00WEBPVP8X" + bytes(range(100))
IMAGE_NAME = IMAGE_NAMES[".gif"]
TAG = "macos-v0.1.0"


def asset(name: str, payload: bytes) -> Asset:
    return Asset(name, len(payload), hashlib.sha256(payload).hexdigest())


DEMO = Declaration(TAG, asset(IMAGE_NAME, GIF), asset(VIDEO_NAME, MP4))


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


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "images").mkdir()
    (tmp_path / README).write_text("# Metabrowser\n\n![A screenshot](images/screenshot.jpg)\n")
    (tmp_path / "take.gif").write_bytes(GIF)
    (tmp_path / "take.mp4").write_bytes(MP4)
    return tmp_path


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
        (lambda d: d["assets"].pop("video"), "missing video"),
        (lambda d: d["assets"]["image"].update(name="demo.gif"), "must be one of"),
        (lambda d: d["assets"]["video"].update(name="metabrowser-demo.gif"), "must be one of"),
        (lambda d: d["assets"]["video"].update(size=True), "positive integer"),
        (lambda d: d["assets"]["video"].update(size=0), "positive integer"),
        (lambda d: d["assets"]["image"].update(sha256="ABC"), "64 lowercase hex"),
        (lambda d: d["assets"]["image"].update(url="x"), "extra url"),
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
    names = dict(re.findall(r"^demo_(gif|webp|video)=(\S+)$", script, re.MULTILINE))
    assert names == {"gif": IMAGE_NAMES[".gif"], "webp": IMAGE_NAMES[".webp"], "video": VIDEO_NAME}


# ── The README ──────────────────────────────────────────────────────────────────────────


def test_a_readme_without_a_declaration_names_no_demo() -> None:
    assert readme_problems("# Metabrowser\n", None) == []
    url = f"https://github.com/jlevy/metabrowser/releases/download/{TAG}/{IMAGE_NAME}"
    assert readme_problems(f"![demo]({url})\n", None) == [
        f"{README} names {url}, but no {DECLARATION} declares a demo"
    ]


def test_the_declared_embed_passes() -> None:
    readme = f"# Metabrowser\n\n{embed_markdown(DEMO)}\n\n*Click for the video.*\n"
    assert readme_problems(readme, DEMO) == []


def test_an_embed_with_its_alt_text_across_lines_passes() -> None:
    image, video = DEMO.url(DEMO.image), DEMO.url(DEMO.video)
    readme = (
        f"[![Metabrowser’s macOS app opening a folder’s overview,\na file]({image})]({video})\n"
    )
    assert readme_problems(readme, DEMO) == []


@pytest.mark.parametrize(
    ("readme", "message"),
    [
        ("# Metabrowser\n", "does 0 times"),
        (f"![demo]({DEMO.url(DEMO.image)})\n", "does 0 times"),
        (
            embed_markdown(Declaration("macos-v0.0.9", DEMO.image, DEMO.video)),
            "which images/metabrowser-demo.json does not declare",
        ),
        (embed_markdown(DEMO) + "\n" + embed_markdown(DEMO), "does 2 times"),
        (embed_markdown(DEMO) + f"\n[the video]({DEMO.url(DEMO.video)})", "only in its embed"),
        (embed_markdown(DEMO) + "\n" + DEMO.url(DEMO.image).replace("https:", "http:"), "http://"),
        (
            embed_markdown(DEMO) + "\n" + DEMO.url(DEMO.image).replace("//github", "//www.github"),
            "www.github.com",
        ),
        (
            embed_markdown(DEMO)
            + "\n"
            + DEMO.url(DEMO.video).replace(f"download/{TAG}", "latest/download"),
            "releases/latest/download",
        ),
        (
            embed_markdown(DEMO) + "\n![still](images/metabrowser-demo.gif)",
            "images/metabrowser-demo",
        ),
        (f"<!--\n{embed_markdown(DEMO)}\n-->\n", "does 0 times"),
        (f"```markdown\n{embed_markdown(DEMO)}\n```\n", "does 0 times"),
        (f"~~~~\n{embed_markdown(DEMO)}\n", "does 0 times"),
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
    hidden = f"<!-- {DEMO.url(DEMO.image)} -->\n\n```\nimages/metabrowser-demo.gif\n```\n"
    assert readme_problems(hidden, None) == []
    assert readme_problems(f"{hidden}\n{embed_markdown(DEMO)}\n", DEMO) == []


def test_pointing_the_readme_moves_each_url_to_the_declared_release() -> None:
    old = Declaration("macos-v0.0.9", DEMO.image, DEMO.video)
    readme = f"# Metabrowser\n\n{embed_markdown(old)}\n"
    pointed = point_readme(readme, DEMO)
    assert pointed == f"# Metabrowser\n\n{embed_markdown(DEMO)}\n"
    assert readme_problems(pointed, DEMO) == []


# ── Publishing ──────────────────────────────────────────────────────────────────────────


def test_publish_attaches_to_the_draft_and_writes_the_declaration(checkout: Path) -> None:
    (checkout / README).write_text(
        f"# Metabrowser\n\n{embed_markdown(Declaration('macos-v0.0.9', DEMO.image, DEMO.video))}\n"
    )
    gh = FakeGh({TAG: draft()})
    declaration = publish(checkout, TAG, checkout / "take.gif", checkout / "take.mp4", gh=gh)
    assert declaration == DEMO
    assert sorted(gh.uploads) == [IMAGE_NAME, VIDEO_NAME]
    assert parse_declaration((checkout / DECLARATION).read_text()) == DEMO
    assert readme_problems((checkout / README).read_text(), DEMO) == []


def test_publish_attaches_to_a_published_cli_release(checkout: Path) -> None:
    gh = FakeGh({"v0.15.0": draft(is_draft=False)})
    declaration = publish(checkout, "v0.15.0", checkout / "take.gif", checkout / "take.mp4", gh=gh)
    assert declaration == Declaration("v0.15.0", DEMO.image, DEMO.video)
    assert sorted(gh.uploads) == [IMAGE_NAME, VIDEO_NAME]
    assert demo_video.main(["check", "--release"], root=checkout, gh=gh) == 1  # no embed yet
    (checkout / README).write_text(embed_markdown(declaration) + "\n")
    assert demo_video.main(["check", "--release"], root=checkout, gh=gh) == 0


def test_publish_takes_a_webp_and_points_the_readme_at_it(checkout: Path) -> None:
    (checkout / "take.webp").write_bytes(WEBP)
    (checkout / README).write_text(embed_markdown(DEMO) + "\n")
    gh = FakeGh({TAG: draft()})
    declaration = publish(checkout, TAG, checkout / "take.webp", checkout / "take.mp4", gh=gh)
    assert declaration.image == asset(IMAGE_NAMES[".webp"], WEBP)
    assert sorted(gh.uploads) == [VIDEO_NAME, IMAGE_NAMES[".webp"]]
    assert parse_declaration((checkout / DECLARATION).read_text()) == declaration
    assert readme_problems((checkout / README).read_text(), declaration) == []


def test_publish_again_uploads_nothing(checkout: Path) -> None:
    gh = FakeGh({TAG: draft(attached(DEMO.image), attached(DEMO.video))})
    assert publish(checkout, TAG, checkout / "take.gif", checkout / "take.mp4", gh=gh) == DEMO
    assert gh.uploads == []


def test_publish_leaves_a_readme_without_a_demo_for_a_person(checkout: Path) -> None:
    before = (checkout / README).read_text()
    publish(checkout, TAG, checkout / "take.gif", checkout / "take.mp4", gh=FakeGh({TAG: draft()}))
    assert (checkout / README).read_text() == before


@pytest.mark.parametrize(
    ("releases", "message"),
    [
        (
            {TAG: draft({**attached(DEMO.image), "size": 7})},
            "already holds metabrowser-demo.gif with other bytes",
        ),
        (
            {TAG: draft({**attached(DEMO.image), "state": "starter"})},
            "already holds metabrowser-demo.gif from an upload that did not finish (state 'starter')",
        ),
        ({}, "release not found"),
    ],
)
def test_publish_refuses_what_it_must_not_change(
    checkout: Path, releases: dict[str, dict[str, object]], message: str
) -> None:
    gh = FakeGh(releases)
    with pytest.raises(DemoError, match=re.escape(message)):
        publish(checkout, TAG, checkout / "take.gif", checkout / "take.mp4", gh=gh)
    assert gh.uploads == []
    assert not (checkout / DECLARATION).exists()


def test_publish_refuses_a_file_of_the_wrong_kind(checkout: Path) -> None:
    gh = FakeGh({TAG: draft()})
    (checkout / "wrong.gif").write_bytes(MP4)
    (checkout / "wrong.webp").write_bytes(GIF)
    with pytest.raises(DemoError, match="is not a GIF"):
        publish(checkout, TAG, checkout / "wrong.gif", checkout / "take.mp4", gh=gh)
    with pytest.raises(DemoError, match="is not a WebP"):
        publish(checkout, TAG, checkout / "wrong.webp", checkout / "take.mp4", gh=gh)
    with pytest.raises(DemoError, match="must be one of"):
        publish(checkout, TAG, checkout / "take.mp4", checkout / "take.mp4", gh=gh)
    with pytest.raises(DemoError, match="no ftyp box"):
        publish(checkout, TAG, checkout / "take.gif", checkout / "take.gif", gh=gh)
    with pytest.raises(DemoError, match="must be a tag"):
        publish(checkout, "latest", checkout / "take.gif", checkout / "take.mp4", gh=gh)


def test_publish_refuses_an_upload_github_recorded_with_other_bytes(checkout: Path) -> None:
    gh = FakeGh({TAG: draft()}, corrupt=True)
    with pytest.raises(DemoError, match="after the upload, macos-v0.1.0: metabrowser-demo.gif is"):
        publish(checkout, TAG, checkout / "take.gif", checkout / "take.mp4", gh=gh)
    assert not (checkout / DECLARATION).exists()


# ── The command ─────────────────────────────────────────────────────────────────────────


def test_check_release_passes_on_the_declared_bytes(
    checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (checkout / DECLARATION).write_text(DEMO.text())
    (checkout / README).write_text(embed_markdown(DEMO) + "\n")
    gh = FakeGh({TAG: draft(attached(DEMO.image), attached(DEMO.video), is_draft=False)})
    assert demo_video.main(["check", "--release"], root=checkout, gh=gh) == 0
    assert "macos-v0.1.0 holds them" in capsys.readouterr().out


def test_check_release_names_each_asset_that_differs(
    checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (checkout / DECLARATION).write_text(DEMO.text())
    (checkout / README).write_text(embed_markdown(DEMO) + "\n")
    gh = FakeGh({TAG: draft({**attached(DEMO.image), "state": "starter"}, is_draft=False)})
    assert demo_video.main(["check", "--release"], root=checkout, gh=gh) == 1
    out = capsys.readouterr().out
    assert "metabrowser-demo.gif is 'starter', not uploaded" in out
    assert "metabrowser-demo.mp4 is not attached" in out


def test_check_release_refuses_a_draft_whose_assets_are_not_public(
    checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (checkout / DECLARATION).write_text(DEMO.text())
    (checkout / README).write_text(embed_markdown(DEMO) + "\n")
    gh = FakeGh({TAG: draft(attached(DEMO.image), attached(DEMO.video))})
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
    (checkout / "images" / IMAGE_NAME).write_bytes(GIF)
    assert demo_video.main(["check"], root=checkout, gh=FakeGh({})) == 0
    subprocess.run(["git", "-C", str(checkout), "add", "images"], check=True)
    assert demo_video.main(["check"], root=checkout, gh=FakeGh({})) == 1
    assert "images/metabrowser-demo.gif is a demo file in the tree" in capsys.readouterr().out


def test_check_without_the_network_reads_no_release(checkout: Path) -> None:
    (checkout / DECLARATION).write_text(DEMO.text())
    (checkout / README).write_text(embed_markdown(DEMO) + "\n")
    assert demo_video.main(["check"], root=checkout, gh=FakeGh({})) == 0


def test_the_repository_passes_its_own_check() -> None:
    assert demo_video.main(["check"], root=ROOT, gh=FakeGh({})) == 0
