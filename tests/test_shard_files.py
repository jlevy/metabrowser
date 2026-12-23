"""Tests for pre-collection file sharding (``devtools/shard_files.py``)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from devtools import shard_files

ROOT = Path(__file__).resolve().parents[1]


def _write(root: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def test_tier_classification_handles_pure_and_mixed_modules(tmp_path: Path) -> None:
    _write(
        tmp_path,
        {
            "tests/test_plain.py": "def test_a() -> None:\n    pass\n",
            "tests/test_pure_chrome.py": (
                "def test_ui(chrome_profile) -> None:\n    pass\n"
                "def test_ui_two(tmp_path, chrome_profile) -> None:\n    pass\n"
            ),
            "tests/test_mixed_chrome.py": (
                "def test_ui(chrome_profile) -> None:\n    pass\n"
                "def test_plain_helper() -> None:\n    pass\n"
            ),
            "tests/test_class_chrome.py": (
                "class TestSuite:\n"
                "    def test_plain(self) -> None:\n        pass\n"
                "def test_ui(chrome_profile) -> None:\n    pass\n"
            ),
            "tests/test_pure_serial.py": (
                "import pytest\n"
                "pytestmark = [pytest.mark.serial(reason='wall clock')]\n"
                "def test_timing() -> None:\n    pass\n"
                "def test_chrome_too(chrome_profile) -> None:\n    pass\n"
            ),
            "tests/test_mixed_serial.py": (
                "import pytest\n"
                "@pytest.mark.serial(reason='probe')\n"
                "def test_one() -> None:\n    pass\n"
                "def test_two() -> None:\n    pass\n"
            ),
        },
    )

    assert shard_files.files_for_tier("chrome", root=tmp_path) == [
        "tests/test_class_chrome.py",
        "tests/test_mixed_chrome.py",
        "tests/test_pure_chrome.py",
        "tests/test_pure_serial.py",
    ]
    assert shard_files.files_for_tier("serial", root=tmp_path) == [
        "tests/test_mixed_serial.py",
        "tests/test_pure_serial.py",
    ]
    assert shard_files.files_for_tier("parallel", root=tmp_path) == [
        "tests/test_class_chrome.py",
        "tests/test_mixed_chrome.py",
        "tests/test_mixed_serial.py",
        "tests/test_plain.py",
    ]


@pytest.mark.parametrize("count", [1, 2, 3, 4, 6])
def test_deal_files_is_disjoint_and_complete(count: int) -> None:
    all_parallel = shard_files.files_for_tier("parallel", root=ROOT)
    parts = [shard_files.deal_files(all_parallel, index, count) for index in range(1, count + 1)]
    assert sum(len(part) for part in parts) == len(all_parallel)
    assert set().union(*parts) == set(all_parallel)


def test_empty_shard_exec_exits_zero_without_running_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _write(tmp_path, {"tests/test_only_one.py": "def test_x() -> None:\n    pass\n"})
    monkeypatch.setattr(shard_files.shard_weights, "ROOT", tmp_path)
    monkeypatch.setattr(
        shard_files,
        "files_for_tier",
        lambda tier, *, root=tmp_path: ["tests/test_only_one.py"],
    )
    rc = shard_files.main(["--tier", "parallel", "--shard", "2/2", "--", "false"])
    assert rc == 0
    assert "selects no file here" in capsys.readouterr().out


_COLLECT_TIERS_PLUGIN = """
import json
import os
from pathlib import Path
import pytest
from tests.suite_tiers import CHROME_MARKER, SERIAL_MARKER

@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(items):
    by_tier = {"chrome": set(), "serial": set(), "parallel": set()}
    for item in items:
        mod = item.nodeid.split("::", 1)[0]
        if item.get_closest_marker(CHROME_MARKER) is not None:
            by_tier["chrome"].add(mod)
        elif item.get_closest_marker(SERIAL_MARKER) is not None:
            by_tier["serial"].add(mod)
        else:
            by_tier["parallel"].add(mod)
    out = Path(os.environ["METABROWSER_TIER_DUMP"])
    out.write_text(json.dumps({k: sorted(v) for k, v in by_tier.items()}), encoding="utf-8")
"""


# Full pytest collection across all ~620 modules takes 24 to 37 s on CI (longer on 3.14t);
# raise the test budget above the 50 s inner bound so the subprocess bound fires first.
@pytest.mark.timeout(120)
def test_real_repository_tiers_omit_no_collected_module(tmp_path: Path) -> None:
    """Every module that pytest collects into a tier is included by ``files_for_tier``."""

    import json

    (tmp_path / "dump_tiers_plugin.py").write_text(_COLLECT_TIERS_PLUGIN, encoding="utf-8")
    dump_path = tmp_path / "tiers.json"
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)]),
        "METABROWSER_TIER_DUMP": str(dump_path),
    }
    env.pop("PYTEST_ADDOPTS", None)
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-p",
            "no:cacheprovider",
            "-p",
            "no:sugar",
            "-p",
            "dump_tiers_plugin",
            "--collect-only",
            "-q",
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    collected: dict[str, list[str]] = json.loads(dump_path.read_text(encoding="utf-8"))

    tiers: tuple[shard_files.Tier, ...] = ("chrome", "serial", "parallel")
    for tier in tiers:
        selected = set(shard_files.files_for_tier(tier, root=ROOT))
        missing = sorted(set(collected[tier]) - selected)
        assert missing == [], f"files_for_tier({tier!r}) missed modules: {missing}"
