"""Root header repository standing, shared pulse projections, and Repository Pulse panel invariants.

``tests/dom/repo-pulse-session.js`` runs the production ``static/view-header.js``,
``static/plugin-sdk-views.js``, ``builtin_plugins/folder/overview-registry.js``, and
``builtin_plugins/folder/repo-pulse-panel.js`` browserlessly, and
``tests/golden/cli-ui-repo-pulse.tryscript.md`` pins its record.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tests.required_tools import require_node

ROOT = Path(__file__).resolve().parents[1]
SESSION = ROOT / "tests" / "dom" / "repo-pulse-session.js"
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


def test_root_header_standing_model_and_provisional_honesty(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["root header describeRepoStanding and compact counts"]
    assert step["githubRootCheck"] == {"root": True, "subfolder": False, "none": False}
    assert step["compactSamples"] == [
        [0, "0"],
        [42, "42"],
        [999, "999"],
        [1000, "1k"],
        [12400, "12.4k"],
        [1250000, "1.3M"],
    ]
    ready = step["ready"]
    assert ready["mode"] == "ready"
    assert ready["badges"] == ["Public:muted", "Archived:warning", "Template:muted"]
    assert ready["forkParent"] == {
        "name": "upstream/demo",
        "url": "https://github.com/upstream/demo",
    }
    assert ready["counters"] == [
        {"key": "stars", "display": "12.4k", "label": "stars", "tooltip": "12,400 stars"},
        {"key": "forks", "display": "342", "label": "forks", "tooltip": None},
        {"key": "watchers", "display": "1.1k", "label": "watchers", "tooltip": "1,050 watchers"},
    ]
    assert ready["license"]["label"] == "MIT"
    assert ready["license"]["href"] == "/view/LICENSE"
    assert ready["latestReleaseTag"] == "v1.2.0"
    assert ready["ci"] == {
        "state": "success",
        "label": "Passing",
        "tone": "success",
        "icon": "circleCheck",
    }
    assert step["unsafeAndFailure"]["forkUrl"] is None
    assert step["unsafeAndFailure"]["releaseHref"] is None
    assert step["unsafeAndFailure"]["licenseSpdx"] is None
    assert step["unsafeAndFailure"]["ci"]["tone"] == "error"
    assert step["unsafeAndFailure"]["singularStar"] == "star"
    assert step["pendingCiTone"] == "warning"
    assert step["provisionalModes"] == {
        "pendingCold": "pending",
        "pendingCounters": 0,
        "quietSignedOut": "quiet",
        "quietCounters": 0,
        "hiddenLocal": "hidden",
    }
    assert step["renderedContainsSvgAndSummaryNumber"] is True


def test_panel_order_and_describe_repo_pulse_across_local_and_github(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["panel order and pure describeRepoPulse (local Git vs GitHub)"]
    assert step["ordered"] == ["repo.pulse", "folder.file-overview", "folder.readme"]
    assert step["rejectedOrder"] is True
    assert step["timeframeSample"] == {"label": "Nov 2024 – Dec 2024", "duration": "43 days"}
    assert step["communityFiles"] == [
        ["License", "/view/LICENSE"],
        ["Contributing", "/view/CONTRIBUTING.md"],
        ["Security", "/view/SECURITY.md"],
        ["Code of Conduct", "/view/CODE_OF_CONDUCT.md"],
    ]
    local = step["local"]
    assert local["state"] == "ready"
    assert local["commitsDefault"] == 10
    assert local["commitsAll"] == 14
    assert local["showAllCommits"] is True
    assert local["shallowSince"] == "2024-06-01"
    assert local["counts"] == ["branches:3", "tags:2"]
    assert local["cadenceHeights"] == [67, 0, 100]
    assert local["contributorCount"] == 5
    assert local["contributorsTotal"] == 7
    assert local["metadataNotice"] is False

    github = step["github"]
    assert github["description"] == "Fast offline-first repository browser."
    assert github["homepage"] == {"url": "https://example.com/demo", "label": "example.com/demo"}
    assert github["topics"] == ["git", "python"]
    assert github["hasRail"] is True
    assert "pulls:2:/pulls" in github["counts"]
    assert "issues:5:https://github.com/octo/demo/issues" in github["counts"]
    assert github["recentKinds"][0] == "pull:/pull/41"
    assert step["failureNotice"] == {
        "showNotice": True,
        "severity": "error",
        "actionLabel": "Retry",
    }
    assert step["signedOutNotice"] is False


def test_live_projections_idempotent_repaint_image_preservation_and_plain_folder(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "live shared projections, polling, idempotent repaint, image preservation, pin switch, plain folder"
    ]
    assert step["sharedNoDuplicatePost"] is True
    assert step["initialGetBeforeAutoPost"] is True
    assert step["gitPulsePolledToReady"] is True
    assert step["idempotentSameRevisionDelta"] == 0
    assert step["standingContains124kBefore"] is True
    assert step["standingContains125kAfter"] is True
    assert step["avatarImgPreserved"] is True
    assert step["repoStillCachedAfterPin"] == 12500
    assert step["contributorEvictedAfterPin"] is True
    assert step["pulseRefetchedAfterPin"] is True
    assert step["metaNotRefetchedAfterPin"] is True
    assert step["subfolderResolved"] is None
    assert step["plainFolderResolved"] is None
    assert step["plainFolderExtraRequests"] == 0
