"""Browserless state-machine, invariant, and bundle tests for surface-store.js."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, cast

from devtools import check_startup_scripts
from tests.required_tools import require_node

SESSION = Path(__file__).resolve().parent / "dom" / "surface-store-session.js"
INTEGRATION_SESSION = Path(__file__).resolve().parent / "dom" / "file-surface-retention-session.js"


def _run_session(session_path: Path = SESSION) -> dict[str, Any]:
    require_node()
    result = subprocess.run(
        ["node", str(session_path)],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return cast(dict[str, Any], json.loads(result.stdout))


def test_surface_store_state_machine_and_invariants() -> None:
    report = _run_session()
    assert report["helpersAndWeight"]["ok"] is True
    assert report["claimBoundTransitions"]["ok"] is True
    assert report["singleDisposalAndReentrancy"]["ok"] is True
    assert report["twoTierBudgets"]["ok"] is True
    assert report["markDirtyDependentPaths"]["ok"] is True
    assert report["coldBootAndBfcache"]["ok"] is True
    assert report["resumeSameEntryAndThrowRecovery"]["ok"] is True
    assert report["mountUnmanagedAndEvictFile"]["ok"] is True
    assert report["resumeScrollOrdering"]["ok"] is True
    assert report["allowlistStageAndMeta"]["ok"] is True
    assert report["bfcacheAncestorAndWeightCache"]["ok"] is True


def test_file_surface_retention_shell_integration() -> None:
    report = _run_session(INTEGRATION_SESSION)
    assert report["ok"] is True
    assert report["renderCounts"]["md:rendered:docs/guide.md"] == 2
    assert report["renderCounts"]["text:source:src/app.py"] == 1
    assert report["renderCounts"]["folder:overview:"] == 2
    assert report["mathRefreshCalls"] == 1


def test_surface_store_bundle_registration_and_zero_startup_cost() -> None:
    folder_html = check_startup_scripts.render_folder_shell()
    startup_paths = check_startup_scripts.startup_script_paths(folder_html)
    assert "/static/surface-store.js" not in startup_paths

    bundles = json.loads(
        folder_html.split("window.METABROWSER_ASSET_BUNDLES=", 1)[1].split(";</script>", 1)[0]
    )

    assert [
        (entry["src"].partition("?")[0], entry.get("provides"))
        for entry in bundles["surface-store"]
    ] == [("/static/surface-store.js", "MetabrowserSurfaceStore")]

    main_tabs_srcs = [entry["src"].partition("?")[0] for entry in bundles["main-tabs"]]
    assert main_tabs_srcs.index("/static/surface-store.js") < main_tabs_srcs.index(
        "/static/main-tabs.js"
    )

    shell_tools_srcs = [entry["src"].partition("?")[0] for entry in bundles["shell-tools"]]
    assert shell_tools_srcs.index("/static/surface-store.js") < shell_tools_srcs.index(
        "/static/main-tabs.js"
    )
