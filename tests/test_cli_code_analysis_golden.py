"""Golden CLI transcripts: Code Analysis ``/status``, ``/report``, and ``/graph`` routes.

The ``code-analysis`` plugin is disabled by default while the upcoming code-analysis stack
stabilizes it (:data:`~metabrowser.builtin_plugins.code_analysis.fdu_status.CODE_ANALYSIS_ENABLED`).
These transcripts launch the production CLI entry point in an isolated Python child that
flips ``CODE_ANALYSIS_ENABLED`` before ``metabrowser.server`` imports, so the route
contracts and parity registry stay pinned without adding a production environment variable
or mutating import-time plugin state in the pytest worker.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Final

import metabrowser
from metabrowser.open_in import OPEN_IN_ENV
from tests.golden_harness import (
    block,
    check_golden,
    normalize_console,
)

_STATUS_GH: Final = Path(__file__).parent / "fixtures" / "github-status"
_STATUS_FDU: Final = Path(__file__).parent / "fixtures" / "fdu-status"
_BUILTIN_ROOT: Final = str(Path(metabrowser.__file__).resolve().parent / "builtin_plugins")
_PINNED_MTIME: Final = 1798588800.0  # 2026-12-30T00:00:00Z
_ENABLED_CLI_RUNNER: Final = (
    "import sys\n"
    "from metabrowser.builtin_plugins.code_analysis import fdu_status\n"
    'setattr(fdu_status, "CODE_ANALYSIS_ENABLED", True)\n'
    "from metabrowser.cli.entrypoint import main\n"
    'sys.argv = ["metab", *sys.argv[1:]]\n'
    "sys.exit(main())\n"
)


def _base_env(tmp_path: Path, extra: Mapping[str, str] | None = None) -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "TERM": "dumb",
            "TZ": "UTC",
            "NO_COLOR": "1",
            "COLUMNS": "80",
            "METABROWSER_PLUGINS_DIRS": "",
            "METABROWSER_CONFIG_DIR": str(tmp_path / "config"),
            "METABROWSER_CACHE_DIR": str(tmp_path / "cache"),
            "METABROWSER_EVENT_LOG": "0",
            "METABROWSER_NETWORK_PROBE": "0",
            "METABROWSER_SLOW_SERVER_MS": "60000",
            OPEN_IN_ENV: "browser",
            "PATH": f"{_STATUS_GH}{os.pathsep}{_STATUS_FDU}{os.pathsep}{env.get('PATH', '')}",
        }
    )
    env.pop("FAKE_FDU_STATUS", None)
    env.pop("FAKE_FDU_RUN_ERROR", None)
    if extra:
        env.update(extra)
    return env


def _normalize(text: str, root: Path) -> str:
    text = text.replace(str(_STATUS_FDU / "fdu"), "[FAKE_FDU]")
    text = text.replace(_BUILTIN_ROOT, "[BUILTIN]")
    return normalize_console(text, root)


def _run_block(
    root: Path,
    command: str,
    argv: list[str],
    *,
    env: Mapping[str, str] | None = None,
    expected_status: int = 0,
) -> str:
    completed = subprocess.run(
        [sys.executable, "-c", _ENABLED_CLI_RUNNER, *argv],
        env=_base_env(root, env),
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert completed.returncode == expected_status, (
        f"{command}: exit {completed.returncode}\n{completed.stdout}{completed.stderr}"
    )
    return block(
        command,
        completed.returncode,
        _normalize(completed.stdout, root),
        _normalize(completed.stderr, root),
    )


def _pin_tree_mtimes(root: Path) -> None:
    paths = sorted(root.rglob("*"), key=lambda path: len(path.parts), reverse=True)
    for path in paths:
        os.utime(path, (_PINNED_MTIME, _PINNED_MTIME))
    os.utime(root, (_PINNED_MTIME, _PINNED_MTIME))


def _make_coderoot(tmp_path: Path) -> Path:
    coderoot = tmp_path / "coderoot"
    (coderoot / "src").mkdir(parents=True)
    (coderoot / "vendor").mkdir(parents=True)
    (coderoot / ".gitignore").write_text("vendor/\n", encoding="utf-8")
    (coderoot / "README.md").write_text("# Demo\n", encoding="utf-8")
    (coderoot / "src" / "app.py").write_text("def main():\n    pass\n", encoding="utf-8")
    (coderoot / "vendor" / "dep.py").write_text("def dep():\n    pass\n", encoding="utf-8")
    _pin_tree_mtimes(coderoot)
    return coderoot


def test_golden_code_analysis_status(tmp_path: Path) -> None:
    folder = tmp_path / "folder"
    folder.mkdir()
    (folder / "app.py").write_text('print("hello")\n', encoding="utf-8")
    _pin_tree_mtimes(folder)

    blocks = [
        _run_block(
            tmp_path,
            "metab api /api/plugin/code-analysis/status -C folder --json",
            ["api", "/api/plugin/code-analysis/status", "-C", str(folder), "--json"],
        ),
        _run_block(
            tmp_path,
            "FAKE_FDU_STATUS=ok-graph-ignored metab api '/api/plugin/code-analysis/status?fresh=1' -C folder --json",
            ["api", "/api/plugin/code-analysis/status?fresh=1", "-C", str(folder), "--json"],
            env={"FAKE_FDU_STATUS": "ok-graph-ignored"},
        ),
        _run_block(
            tmp_path,
            "FAKE_FDU_STATUS=too-old metab plugins show code-analysis --json",
            ["plugins", "show", "code-analysis", "--json"],
            env={"FAKE_FDU_STATUS": "too-old"},
        ),
    ]
    check_golden("cli-code-analysis-status.txt", "".join(blocks))


def test_golden_code_analysis_report(tmp_path: Path) -> None:
    coderoot = _make_coderoot(tmp_path)

    blocks = [
        _run_block(
            tmp_path,
            "metab api '/api/plugin/code-analysis/report?include_files=1' -C coderoot --json",
            [
                "api",
                "/api/plugin/code-analysis/report?include_files=1",
                "-C",
                str(coderoot),
                "--json",
            ],
        ),
        _run_block(
            tmp_path,
            "metab api '/api/plugin/code-analysis/report?ignored=include' -C coderoot --json",
            [
                "api",
                "/api/plugin/code-analysis/report?ignored=include",
                "-C",
                str(coderoot),
                "--json",
            ],
        ),
        _run_block(
            tmp_path,
            "metab api '/api/file?path=' -C coderoot --json",
            ["api", "/api/file?path=", "-C", str(coderoot), "--json"],
        ),
        _run_block(
            tmp_path,
            "metab api '/api/plugin/code-analysis/report?ignored=bogus' -C coderoot --json",
            [
                "api",
                "/api/plugin/code-analysis/report?ignored=bogus",
                "-C",
                str(coderoot),
                "--json",
            ],
            expected_status=1,
        ),
    ]
    check_golden("cli-code-analysis-report.txt", "".join(blocks))


def test_golden_code_analysis_graph(tmp_path: Path) -> None:
    coderoot = _make_coderoot(tmp_path)

    blocks = [
        _run_block(
            tmp_path,
            "metab api '/api/plugin/code-analysis/graph' -C coderoot --json",
            ["api", "/api/plugin/code-analysis/graph", "-C", str(coderoot), "--json"],
        ),
        _run_block(
            tmp_path,
            "FAKE_FDU_STATUS=ok-graph-ignored metab api '/api/plugin/code-analysis/graph?fresh=1' -C coderoot --json",
            ["api", "/api/plugin/code-analysis/graph?fresh=1", "-C", str(coderoot), "--json"],
            env={"FAKE_FDU_STATUS": "ok-graph-ignored"},
        ),
        _run_block(
            tmp_path,
            "metab api '/api/plugin/code-analysis/graph?lang=python' -C coderoot --json",
            ["api", "/api/plugin/code-analysis/graph?lang=python", "-C", str(coderoot), "--json"],
        ),
        _run_block(
            tmp_path,
            "metab api '/api/plugin/code-analysis/history' -C coderoot --json",
            ["api", "/api/plugin/code-analysis/history", "-C", str(coderoot), "--json"],
        ),
        _run_block(
            tmp_path,
            "metab api '/api/plugin/code-analysis/graph?path=missing-dir' -C coderoot --json",
            [
                "api",
                "/api/plugin/code-analysis/graph?path=missing-dir",
                "-C",
                str(coderoot),
                "--json",
            ],
            expected_status=1,
        ),
    ]
    check_golden("cli-code-analysis-graph.txt", "".join(blocks))


def test_golden_code_analysis_graph_v2(tmp_path: Path) -> None:
    """Pin single-pass ``fdu.graph/2`` metrics embedding and C/C++ header disambiguation."""
    coderoot = _make_coderoot(tmp_path)

    blocks = [
        _run_block(
            tmp_path,
            "FAKE_FDU_STATUS=ok-v2 FAKE_FDU_FORBID_FILES_VIEW=1 metab api '/api/plugin/code-analysis/graph?fresh=1' -C coderoot --json",
            ["api", "/api/plugin/code-analysis/graph?fresh=1", "-C", str(coderoot), "--json"],
            env={"FAKE_FDU_STATUS": "ok-v2", "FAKE_FDU_FORBID_FILES_VIEW": "1"},
        ),
    ]
    check_golden("cli-code-analysis-graph-v2.txt", "".join(blocks))
