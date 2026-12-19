"""The `/pulls` wide-row page (`builtin_plugins/github/pulls-page.js`), held to its invariants.

tests/dom/github-pulls-page-session.js drives the production ES module over the real
`mb.objects` store, SDK view-header frame, and `mountList` host without a browser, and
`tests/golden/cli-ui-github-pulls-page.tryscript.md` pins its transcript.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tests.required_tools import require_node

ROOT = Path(__file__).resolve().parents[1]
SESSION = ROOT / "tests" / "dom" / "github-pulls-page-session.js"
SESSION_TIMEOUT_S = 30


@pytest.fixture(scope="module")
def steps() -> dict[str, dict[str, Any]]:
    require_node()
    result = subprocess.run(
        ["node", str(SESSION)],
        capture_output=True,
        text=True,
        timeout=SESSION_TIMEOUT_S,
        check=False,
        cwd=ROOT,
    )
    assert result.returncode == 0, result.stderr
    return {step["step"]: step for step in json.loads(result.stdout)["steps"]}


def test_pull_request_normalizer_rejects_malformed_rows(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["strict pull-request normalizer"]
    assert step["acceptedNumber"] == 42
    assert [entry["error"] for entry in step["rejected"]] == ["TypeError"] * 4


def test_describe_pull_wide_row_projects_branches_labels_and_facets(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["pure describePullWideRow projections"]
    same_repo = step["sameRepo"]
    assert same_repo["number"] == 42
    assert same_repo["state"] == "open"
    assert same_repo["headLabel"] == "feat/item-42"
    assert same_repo["baseLabel"] == "main"
    assert same_repo["labelColor"] == "d73a4a"
    assert same_repo["labelTip"] == "Something broken"
    assert same_repo["changes"] == {"files": 3, "additions": 24, "deletions": 5, "exact": True}
    assert same_repo["readiness"] == {
        "verdict": "ready",
        "tone": "ok",
        "label": "Ready to merge",
    }
    assert same_repo["contributorId"] == "gh:ada"

    fork_draft = step["forkDraft"]
    assert fork_draft["number"] == 41
    assert fork_draft["state"] == "draft"
    assert fork_draft["authorName"] == "ghost"
    assert fork_draft["headLabel"] == "forker/demo:patch-1"
    assert fork_draft["baseLabel"] == "main"
    assert fork_draft["density"] == "compact"


def test_pulls_page_mounts_wide_rows_preserves_avatars_and_switches_filters(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "/pulls wide-row page mount, live facets preserving avatar <img>, filter tabs, and disposal"
    ]
    assert step["headerTitle"] == "Pull Requests"
    assert step["counterpartPage"] == "/pulls"
    assert step["initialRowNumbers"] == ["#42", "#41"]
    assert step["avatarPreserved"] is True
    assert step["imgCreationsDeltaAfterFacets"] == 0
    assert "+31" in step["changesText"]
    assert step["readinessVerdict"] == "ready"
    assert step["closedRowNumbers"] == ["#9"]
    assert step["emptyAfterDispose"] is True
