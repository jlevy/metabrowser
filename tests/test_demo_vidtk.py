"""The demo adapter invokes the CLI declared by its pinned submodule."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.required_tools import require_node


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
