"""The demo adapter invokes the CLI declared by its pinned submodule."""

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
    for name in ("demo.mjs", "corpus.mjs"):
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
