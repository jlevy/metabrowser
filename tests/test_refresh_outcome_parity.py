"""Parity and exhaustiveness gate for GitHub refresh outcome codes.

Python (`PullRefreshStamp.outcome` / `REFRESH_FAILURE_OUTCOMES`) and JavaScript
(`REFRESH_OUTCOME_POLICIES` in `static/plugin-sdk-views.js`) must declare the exact
same set of failure outcomes, with zero duplicated local outcome sets left in shipped
browser scripts.
"""

from __future__ import annotations

import asyncio
import json
import re
import subprocess
from pathlib import Path
from typing import get_args

import pytest
from pydantic import ValidationError

from metabrowser.builtin_plugins.github import gh, gh_lists, pulls
from metabrowser.builtin_plugins.github.pull_record import (
    REFRESH_FAILURE_OUTCOMES,
    REFRESH_OUTCOMES,
    PullRefreshStamp,
)
from metabrowser.builtin_plugins.github.repository_snapshot import HoldReason
from tests.required_tools import require_node

REPO_ROOT = Path(__file__).resolve().parents[1]
PACKAGE = REPO_ROOT / "src" / "metabrowser"
STATIC = PACKAGE / "static"
BUILTIN_PLUGINS = PACKAGE / "builtin_plugins"
SANDBOX = REPO_ROOT / "tests" / "dom" / "sdk-sandbox.js"

REQUIRED_POLICY_KEYS = frozenset({"text", "autoPause", "action", "noticeVisible", "severity"})
VALID_ACTIONS = frozenset({"retry", "reset_data", "install_gh", "update_gh", "none"})
VALID_SEVERITIES = frozenset({"warning", "error"})
FORBIDDEN_LOCAL_SETS = (
    "WATCH_PAUSED",
    "AUTO_HOLD_OUTCOMES",
    "NOTICE_FAILURE_OUTCOMES",
    "REPO_METADATA_AUTO_HOLD",
    "CONTRIBUTORS_AUTO_HOLD",
)


def _load_js_policies(table: str = "REFRESH_OUTCOME_POLICIES") -> dict[str, dict[str, object]]:
    require_node()
    script = (
        f"const {{ createSdkSandbox }} = require({json.dumps(str(SANDBOX))});\n"
        "const s = createSdkSandbox();\n"
        f"process.stdout.write(JSON.stringify(s.metabrowser.{table}));\n"
    )
    result = subprocess.run(
        ["node", "-e", script],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert result.returncode == 0, f"failed to load JS policies:\n{result.stderr}"
    return json.loads(result.stdout)


def test_python_and_js_refresh_failure_outcomes_match_exactly() -> None:
    js_policies = _load_js_policies()
    assert set(js_policies) == set(REFRESH_FAILURE_OUTCOMES)


def test_every_hold_an_envelope_can_name_has_reader_copy() -> None:
    """A rate limit says ``rateLimitText``; every other reason its own fixed sentence."""

    texts = _load_js_policies("REFRESH_HOLD_TEXT")
    assert set(texts) | {"rate_limit"} == set(get_args(HoldReason.__value__))
    for reason, text in texts.items():
        assert isinstance(text, str) and text.strip(), reason
        assert "cache" not in text.lower(), reason


def test_js_refresh_outcome_policies_have_complete_non_optional_shape() -> None:
    js_policies = _load_js_policies()
    for outcome, policy in js_policies.items():
        assert set(policy) == REQUIRED_POLICY_KEYS, f"{outcome}: unexpected keys {set(policy)}"
        assert policy["text"] is None or (
            isinstance(policy["text"], str) and policy["text"].strip()
        )
        assert isinstance(policy["autoPause"], bool), f"{outcome}: autoPause must be bool"
        assert policy["action"] in VALID_ACTIONS, f"{outcome}: invalid action {policy['action']!r}"
        assert isinstance(policy["noticeVisible"], bool), f"{outcome}: noticeVisible must be bool"
        assert policy["severity"] in VALID_SEVERITIES, (
            f"{outcome}: invalid severity {policy['severity']!r}"
        )


def test_pull_refresh_stamp_accepts_canonical_outcomes_and_rejects_unknown() -> None:
    for outcome in sorted(REFRESH_OUTCOMES):
        stamp = PullRefreshStamp(outcome=outcome, at="2026-09-17T12:00:00Z")  # type: ignore[arg-type]
        assert stamp.outcome == outcome

    with pytest.raises(ValidationError):
        PullRefreshStamp(outcome="bogus_outcome", at="2026-09-17T12:00:00Z")  # type: ignore[arg-type]


def test_refresh_outcome_for_error_unifies_gh_server_error() -> None:
    direct = gh.GhServerError(503)
    assert gh_lists.refresh_outcome_for_error(direct) == "github_unavailable"

    wrapped = gh_lists.PullDataError("network_error", "GitHub answered HTTP 502")
    wrapped.__cause__ = gh.GhServerError(502)
    assert gh_lists.refresh_outcome_for_error(wrapped) == "github_unavailable"

    plain_network = gh_lists.PullDataError("network_error", "Could not connect")
    assert gh_lists.refresh_outcome_for_error(plain_network) == "network_error"


def test_pulls_read_graph_core_remaps_gh_server_error(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fail_server(*_args: object, **_kwargs: object) -> dict[str, object]:
        raise gh.GhServerError(503)

    monkeypatch.setattr(pulls, "gh_graphql", fail_server)
    with pytest.raises(gh_lists.PullDataError) as exc_info:
        asyncio.run(pulls._read_graph_core("octo", "demo", 7, "gh:reader"))  # pyright: ignore[reportPrivateUsage]
    assert exc_info.value.state == "github_unavailable"
    assert gh_lists.refresh_outcome_for_error(exc_info.value) == "github_unavailable"


def test_no_duplicate_local_refresh_outcome_sets_in_shipped_js() -> None:
    pattern = re.compile(r"\bconst\s+(" + "|".join(FORBIDDEN_LOCAL_SETS) + r")\s*=\s*new\s+Set\b")
    scripts = [
        *sorted(STATIC.glob("*.js")),
        *sorted(p for p in BUILTIN_PLUGINS.rglob("*.js") if "vendor" not in p.parts),
    ]
    offenders: list[str] = []
    for path in scripts:
        text = path.read_text(encoding="utf-8")
        for match in pattern.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            offenders.append(f"{path.relative_to(PACKAGE)}:{line}: {match.group(1)}")
    assert not offenders, (
        "Use window.metabrowser.REFRESH_OUTCOME_POLICIES instead of local outcome sets:\n  "
        + "\n  ".join(offenders)
    )


def test_persisted_stamp_decoder_tolerates_unknown_outcomes_while_writes_stay_strict() -> None:
    import json

    from pydantic import ValidationError

    from metabrowser.builtin_plugins.github.pull_record import (
        PullRefreshStamp,
        parse_refresh_stamp_json,
    )

    with pytest.raises(ValidationError):
        PullRefreshStamp(outcome="legacy_unknown", at="2026-09-17T12:00:00Z")  # type: ignore[arg-type]

    decoded = parse_refresh_stamp_json(
        json.dumps(
            {
                "outcome": "future_outcome",
                "at": "2026-09-17T12:00:00Z",
                "reset_at": "2026-09-17T13:00:00Z",
                "message": "kept",
            }
        )
    )
    assert decoded.outcome == "gh_failed"
    assert decoded.at == "2026-09-17T12:00:00Z"
    assert decoded.reset_at == "2026-09-17T13:00:00Z"
    assert decoded.message == "kept"
