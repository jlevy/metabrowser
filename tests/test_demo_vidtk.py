"""The demo adapter invokes the vendored vidtk submodule or an explicit override."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.required_tools import require_git, require_node


@pytest.mark.parametrize("override", [False, True], ids=["submodule", "override"])
def test_vidtk_uses_declared_entry_and_propagates_status(tmp_path: Path, override: bool) -> None:
    require_node()
    adapter = Path(__file__).resolve().parents[1] / "explorations" / "gui-demo"
    copied = tmp_path / "explorations" / "gui-demo"
    copied.mkdir(parents=True)
    for name in ("demo.mjs", "corpus.mjs", "warm-pulls.mjs", "review.mjs"):
        shutil.copyfile(adapter / name, copied / name)
    env = os.environ.copy()
    env.pop("VIDTK_CLI", None)
    if override:
        entry = tmp_path / "override.cjs"
        env["VIDTK_CLI"] = str(entry)
    else:
        package = tmp_path / "vendor" / "vidtk"
        package.mkdir(parents=True)
        entry = package / "entry.cjs"
        (package / "package.json").write_text(json.dumps({"bin": {"vidtk": entry.name}}))
    entry.write_text("console.log(JSON.stringify(process.argv.slice(2))); process.exitCode = 17;")
    result = subprocess.run(
        ["node", str(copied / "demo.mjs"), "--vidtk", "guide", "two words"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 17, result.stderr
    assert json.loads(result.stdout) == ["guide", "two words"]


@pytest.mark.parametrize("stage", ["matched", "failed-reference", "failed-take"])
def test_ui_check_keeps_reference_and_take_together(tmp_path: Path, stage: str) -> None:
    require_node()
    adapter = Path(__file__).resolve().parents[1] / "explorations" / "gui-demo" / "demo.mjs"
    shutil.copyfile(adapter, tmp_path / "demo.mjs")
    (tmp_path / "warm-pulls.mjs").write_text(
        "export const keepRevealFiles = () => {}, warmPullComparisons = () => {}, warmPullViews = () => {};"
    )
    (tmp_path / "review.mjs").write_text(
        "export const writeReviewPage = () => '', serveReviewPage = async () => ({ url: '' });"
    )
    (tmp_path / "corpus.mjs").write_text(
        """
        export const HERE = process.cwd(), REPO = HERE, OUT = HERE + "/output";
        export const METAB = HERE + "/demo.mjs";
        export const scenarioStem = (f) => f.replace(/\\.vidtk\\.(?:md|markdown|ya?ml)$/i, "").replace(/\\.[^.]+$/, "");
        export const buildCorpus = () => ({ commit: "fixture" });
        const forbidPullCache = () => { throw new Error("Local check used the Pulls cache"); };
        export const restoreCache = forbidPullCache;
        export const clearCache = forbidPullCache, keepCache = forbidPullCache;
        export const startServer = async ({github}) => {
          if (github !== "cache") throw new Error("Local check tried live GitHub");
          return {base: "http://127.0.0.1:12345/", version: "fixture", stop: async () => {}};
        };
        """
    )
    entry = tmp_path / "vidtk.cjs"
    entry.write_text(
        """
        const fs = require("node:fs");
        const [command, ...args] = process.argv.slice(2);
        if (command === "--json") {
          console.log(JSON.stringify({ problems: [] }));
        } else {
          fs.appendFileSync("calls.jsonl", JSON.stringify([command, ...args]) + String.fromCharCode(10));
          if (command === "calibrate" && process.env.TEST_STAGE === "failed-reference") process.exit(1);
          if (command === "take" && process.env.TEST_STAGE === "failed-take") {
            const take = args.at(-1);
            fs.mkdirSync(take);
            fs.writeFileSync(take + "/track.jsonl", "");
            process.exit(1);
          }
          if (command === "audit") {
            console.log(JSON.stringify({
              calibration: { matched: process.env.TEST_STAGE === "matched" }
            }));
          }
        }
        """
    )
    demo = tmp_path / "output" / "transitions-macos"
    demo.mkdir(parents=True)
    sentinel = demo / "transitions.mp4"
    sentinel.write_bytes(b"existing demo")
    env = {**os.environ, "VIDTK_CLI": str(entry), "TEST_STAGE": stage}
    env.pop("METABROWSER_UI_CHECK_OUT", None)
    output = demo
    if stage == "failed-take":
        output = tmp_path / "scratch"
        env["METABROWSER_UI_CHECK_OUT"] = str(output)
    result = subprocess.run(
        ["node", "demo.mjs", "--check-ui", "transitions-macos"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == (0 if stage == "matched" else 1), result.stderr
    assert sentinel.read_bytes() == b"existing demo"
    (run_dir,) = output.glob("ui-check-*")
    calls = [json.loads(line) for line in (tmp_path / "calls.jsonl").read_text().splitlines()]
    (calibrate, *remaining) = calls
    assert calibrate[0] == "calibrate"
    assert calibrate[-2:] == ["--out", str(run_dir / "controls")]
    if stage == "failed-reference":
        assert not remaining
        return
    take, audit = remaining
    assert take[0] == "take"
    assert take[1:-2] == calibrate[1:-2]
    assert take[-2:] == ["--output", str(run_dir / "app.take")]
    assert audit[1:4] == [
        str(run_dir / "app.take"),
        "--calibration",
        str(run_dir / "controls" / "calibration.json"),
    ]
    report = json.loads((run_dir / "audit.json").read_text())
    assert report["calibration"]["matched"] is (stage == "matched")


def test_demo_corpus_recovers_unborn_checkout_and_dates_files(tmp_path: Path) -> None:
    require_node()
    git = require_git()
    source = tmp_path / "repo"
    adapter = source / "explorations" / "gui-demo"
    adapter.mkdir(parents=True)
    shutil.copyfile(
        Path(__file__).resolve().parents[1] / "explorations" / "gui-demo" / "corpus.mjs",
        adapter / "corpus.mjs",
    )
    stamp = 1_000_000_000
    demo_home = tmp_path / "home"
    corpus = demo_home / "src" / "metabrowser"
    corpus.mkdir(parents=True)
    env = {
        **os.environ,
        "GIT_AUTHOR_DATE": f"{stamp} +0000",
        "GIT_COMMITTER_DATE": f"{stamp} +0000",
        "METABROWSER_GUI_DEMO_HOME": str(demo_home),
    }

    def run_git(repo: Path, *args: str) -> str:
        return subprocess.run(
            [git, *args], cwd=repo, env=env, capture_output=True, text=True, check=True
        ).stdout.strip()

    run_git(corpus, "init", "--initial-branch=main")
    run_git(source, "init", "--initial-branch=main")
    run_git(source, "add", ".")
    run_git(
        source, "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-m", "demo"
    )
    run_git(source, "branch", "private-work")
    result = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            'import {buildCorpus} from "./explorations/gui-demo/corpus.mjs"; '
            "console.log(JSON.stringify([buildCorpus(), buildCorpus()]));",
        ],
        cwd=source,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    first, second = json.loads(result.stdout)
    assert first == {
        "path": str(corpus),
        "commit": run_git(source, "rev-parse", "HEAD"),
        "created": True,
    }
    assert second == {**first, "created": False}
    assert run_git(corpus, "for-each-ref", "--format=%(refname)") == "refs/heads/main"
    assert int((corpus / "explorations" / "gui-demo" / "corpus.mjs").stat().st_mtime) == stamp


def test_quick_demo_rehearses_opened_pull_windows_and_local_renders(tmp_path: Path) -> None:
    require_node()
    module = Path(__file__).resolve().parents[1] / "explorations" / "gui-demo" / "warm-pulls.mjs"
    prefix = "/api/plugin/github/"
    reads = [
        "pull-files-summary?numbers=974,977,978",
        "pull-files-summary?numbers=51,52",
        "pull?number=51&warm=1",
        "pull?number=974",
        "guided-review?number=974&step=1",
        "guided-review?number=974&step=1",
        "pull-markdown?number=974&part=body",
    ]
    events = [{"kind": "request", "method": "GET", "status": 200, "url": prefix + r} for r in reads]
    events.append({**events[-1], "url": f"https://elsewhere.invalid{prefix}{reads[-1]}"})
    events.append({**events[-1], "url": prefix + "pull?number=12", "status": 404})
    track = tmp_path / "track.jsonl"
    track.write_text("\n".join(json.dumps(e) for e in events))
    result = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            "const {pullFixtures}=await import(process.argv[1]); "
            "console.log(JSON.stringify(Object.fromEntries(Object.entries(pullFixtures(process.argv[2]))"
            ".map(([key,values])=>[key,[...values]]))));",
            module.as_uri(),
            str(track),
        ],
        check=True,
        text=True,
        capture_output=True,
    )
    assert json.loads(result.stdout) == {
        "opened": [974],
        "reveals": [prefix + reads[0]],
        "headers": [974, 977, 978],
        "renders": [prefix + reads[4], prefix + reads[6]],
    }


def test_quick_demo_prepares_live_revealed_headers(tmp_path: Path) -> None:
    require_node()
    repo = Path(__file__).resolve().parents[1]
    subprocess.run(
        ["node", str(repo / "tests/dom/demo-revealed-headers.mjs"), str(tmp_path)],
        check=True,
        timeout=30,
    )


def test_scenario_stem_strips_vidtk_compound_suffixes() -> None:
    require_node()
    corpus = (Path(__file__).resolve().parents[1] / "explorations/gui-demo/corpus.mjs").as_uri()
    result = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            "const {scenarioStem}=await import(process.argv[1]); "
            "console.log(JSON.stringify(['quick.vidtk.md','a/b/tour.vidtk.yaml','vidtk.md','plain.md'].map(scenarioStem)));",
            corpus,
        ],
        check=True,
        text=True,
        capture_output=True,
    )
    assert json.loads(result.stdout) == ["quick", "tour", "vidtk", "plain"]


def test_review_page_uses_metabrowser_stylesheet_without_color_literals() -> None:
    require_node()
    review = (Path(__file__).resolve().parents[1] / "explorations/gui-demo/review.mjs").as_uri()
    result = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            "const {renderReviewHtml}=await import(process.argv[1]); "
            "process.stdout.write(renderReviewHtml([], '2026-12-26T00:00:00Z'));",
            review,
        ],
        check=True,
        text=True,
        capture_output=True,
    )
    html = result.stdout
    assert "src/metabrowser/static/styles.css" in html
    style_start = html.index("<style>")
    style_end = html.index("</style>", style_start)
    style_block = html[style_start:style_end]
    # No local hex, rgb/rgba, hsl/hsla, or oklch literals — all colors come from styles.css tokens.
    for forbidden in ("#", "rgb(", "rgba(", "hsl(", "hsla(", "oklch("):
        assert forbidden not in style_block, f"unexpected color literal {forbidden!r} in review.mjs"
    # No inline font-size pixel literals in review.mjs rules — use type-scale tokens.
    assert "font-size: 1" not in style_block and "font-size: 2" not in style_block


def test_demo_render_uses_vidtk_make_from_existing_take(tmp_path: Path) -> None:
    require_node()
    adapter = Path(__file__).resolve().parents[1] / "explorations" / "gui-demo"
    copied = tmp_path / "explorations" / "gui-demo"
    copied.mkdir(parents=True)
    for name in ("demo.mjs", "warm-pulls.mjs", "review.mjs"):
        shutil.copyfile(adapter / name, copied / name)
    (copied / "corpus.mjs").write_text(
        """
        import path from "node:path";
        export const HERE = path.resolve("explorations/gui-demo");
        export const REPO = process.cwd();
        export const OUT = path.join(REPO, "out");
        export const METAB = path.join(REPO, "metab");
        export const scenarioStem = (f) => f.replace(/\\.vidtk\\.(?:md|markdown|ya?ml)$/i, "").replace(/\\.[^.]+$/, "");
        export const buildCorpus = () => ({ commit: "fixture" });
        export const clearCache = () => {}, keepCache = () => {}, restoreCache = () => true;
        export const startServer = async () => ({ base: "http://127.0.0.1:9/", version: "0", stop: async () => {} });
        """
    )
    take = tmp_path / "out" / "quick-macos-frame" / "quick.take"
    take.mkdir(parents=True)
    (take / "track.jsonl").write_text("")
    entry = tmp_path / "vidtk.cjs"
    entry.write_text(
        "require('node:fs').writeFileSync('call.json', JSON.stringify(process.argv.slice(2)));"
    )
    env = {**os.environ, "VIDTK_CLI": str(entry)}
    result = subprocess.run(
        [
            "node",
            str(copied / "demo.mjs"),
            "--render",
            "quick-macos-frame",
            "--",
            "--set",
            "stage.padding=24",
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    call = json.loads((tmp_path / "call.json").read_text())
    assert call[:4] == [
        "make",
        str(copied / "scenarios" / "quick.vidtk.md"),
        "--from",
        str(take),
    ]
    assert "--webp" in call
    assert "--still" in call
    assert call[-2:] == ["--set", "stage.padding=24"]
