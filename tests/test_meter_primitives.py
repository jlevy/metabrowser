"""Shared MenuMeters speedometer primitives (static/meter-primitives.js), held to invariants.

``tests/dom/meter-primitives-session.js`` runs the unmodified production
``static/meter-primitives.js`` without a browser, and
``tests/golden/cli-ui-meter-primitives.tryscript.md`` pins its transcript.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from starlette.testclient import TestClient

from metabrowser import server
from tests.required_tools import require_node

ROOT = Path(__file__).resolve().parents[1]
SESSION = ROOT / "tests" / "dom" / "meter-primitives-session.js"
SESSION_TIMEOUT_S = 30


def test_meter_primitives_on_demand_bundle_and_shell_tools_order(tmp_path: Path) -> None:
    """``meter-primitives.js`` stays on the on-demand tier (0 eager startup bytes), loads
    directly ahead of ``health-status.js`` in ``shell-tools``, and is published as its own
    named ``meter-primitives`` bundle for plugin speedometers.
    """
    root = tmp_path / "meter-bundle"
    root.mkdir()
    (root / "README.md").write_text("# Hello\n", encoding="utf-8")
    server._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]

    with TestClient(server.app) as client:
        html = client.get("/view/").text

    assert '<script src="/static/meter-primitives.js' not in html

    bundles_match = re.search(
        r"window\.METABROWSER_ASSET_BUNDLES\s*=\s*(\{.*?\});</script>", html, re.DOTALL
    )
    assert bundles_match is not None
    bundles = json.loads(bundles_match.group(1))

    assert "meter-primitives" in bundles
    primitive_entries = bundles["meter-primitives"]
    assert len(primitive_entries) == 1
    assert primitive_entries[0]["src"].split("?", 1)[0] == "/static/meter-primitives.js"
    assert primitive_entries[0]["provides"] == "MetabrowserMeterPrimitives"

    shell_srcs = [entry["src"].split("?", 1)[0] for entry in bundles["shell-tools"]]
    idx_prim = shell_srcs.index("/static/meter-primitives.js")
    idx_health = shell_srcs.index("/static/health-status.js")
    idx_refresh = shell_srcs.index("/static/refresh-plan.js")
    assert idx_prim + 1 == idx_health
    assert idx_health + 1 == idx_refresh
    assert bundles["shell-tools"][idx_health].get("provides") == "MetabrowserHealthStatus"


def test_meter_primitives_browserless_invariants() -> None:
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
    data = json.loads(result.stdout)

    assert data["prefersReducedMotion"] == {
        "reducedTrue": True,
        "reducedFalse": False,
        "reducedMissing": False,
        "reducedThrows": False,
    }
    assert data["durations"] == {
        "0": "0s",
        "5": "5s",
        "60": "60s",
        "90": "90s",
        "120": "2m",
        "240": "4m",
    }
    assert data["directionalRates"]["up"]["dataset"] == {"zero": "false", "direction": "up"}
    assert data["directionalRates"]["downZero"]["dataset"] == {"zero": "true", "direction": "down"}
    assert data["directionalRates"]["neutral"]["dataset"] == {"zero": "true"}
    assert data["slideCalls"] == 1

    clock = data["conveyorClock"]
    assert clock["runningUnanchored"] is False
    assert clock["t0"] == {"slot": 200, "phase": 0.2, "running": True}
    assert clock["tMid"] == {"slot": 200, "phase": 0.5, "runningAfterRaf": True}
    assert clock["nonFiniteGuarded"] == {
        "nanSlot": 200,
        "nanPhase": 0.5,
        "infSlot": 200,
        "infPhase": 0.5,
    }
    assert clock["tJitter"]["phase"] >= clock["tMid"]["phase"]
    assert clock["tSnap"] == {"slot": 205, "phase": 0.1}
    assert clock["bucketSwitch"] == {
        "directBucketChanged": True,
        "runningAfterDirectBucket": False,
        "anchorBucketChanged": False,
        "slot": 102,
        "bucketMs": 10000,
        "phase": 0.25,
    }
    assert clock["reducedMotion"] == {"phase": 0, "running": False}
    assert clock["hideCancelledRaf"] is True
    assert clock["runningHidden"] is False
    assert clock["runningResumed"] is True
    assert clock["idle"] == {"active": False, "phase": 0, "running": False}
    assert clock["disposeCancelledOnce"] is True
    assert clock["runningDisposed"] is False
    assert clock["postDisposeSlot"] == 102
    assert clock["hiddenAtConstructRecovered"] is True
