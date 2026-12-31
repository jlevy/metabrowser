"""Redacted provider checks shared by the live pull tests and their offline regressions."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import UTC, datetime
from typing import Any, Literal

import pytest

from metabrowser.builtin_plugins.github.gh import parse_included_response, rate_limit_reset

type Identity = Literal["user", "installation"]


def gh_json(*args: str, expect_denied_user: bool = False) -> Any:
    """Check status and process exit together. Never print provider bodies or headers."""

    result = subprocess.run(
        ["gh", "api", "--include", "--hostname", "github.com", *args],
        check=False,
        capture_output=True,
        stdin=subprocess.DEVNULL,
        timeout=60,
    )
    response = parse_included_response(result.stdout)
    if response is None:
        pytest.fail(f"gh returned no HTTP response (exit {result.returncode})", pytrace=False)
    status = response.status
    limited = rate_limit_reset(response, now=datetime.now(UTC)) is not None
    if args == ("user",):
        print(f"GitHub GET /user HTTP {status}, rate limited={limited}")
    expected = (403, 1) if expect_denied_user else (200, 0)
    if limited or (status, result.returncode) != expected:
        pytest.fail(
            f"Expected HTTP {expected[0]}, got HTTP {status}, gh exit {result.returncode}, "
            f"rate limited={limited}",
            pytrace=False,
        )
    try:
        body = json.loads(response.body)
    except ValueError:
        pytest.fail(f"GitHub returned invalid JSON (HTTP {status})", pytrace=False)
    if expect_denied_user and (
        args != ("user",) or body.get("message") != "Resource not accessible by integration"
    ):
        pytest.fail("Expected GitHub's installation-token refusal for GET /user", pytrace=False)
    return body


def check_identity() -> Identity:
    """Probe the configured credential explicitly. An unexpected failure never selects a mode."""

    if shutil.which("gh") is None:
        pytest.fail("The live tier needs gh on PATH")
    identity = os.environ.get("METABROWSER_LIVE_GITHUB_IDENTITY", "user")
    if identity not in ("user", "installation"):
        pytest.fail("Choose user or installation for METABROWSER_LIVE_GITHUB_IDENTITY")
    resources = gh_json("rate_limit")["resources"]
    for name in ("core", "graphql"):
        remaining = resources[name]["remaining"]
        limit = resources[name]["limit"]
        if type(remaining) is not int or type(limit) is not int or not 0 < remaining <= limit:
            pytest.fail(f"GitHub {name} budget is invalid or exhausted", pytrace=False)
        print(f"GitHub {name} budget {remaining}/{limit} remaining")
    user = gh_json("user", expect_denied_user=identity == "installation")
    if identity == "user" and not (isinstance(user.get("login"), str) and user["login"]):
        pytest.fail("GitHub returned no signed-in user", pytrace=False)
    return "installation" if identity == "installation" else "user"


def _category(value: object, allowed: tuple[str, ...]) -> str:
    return value if isinstance(value, str) and value in allowed else "unknown"


def summary(envelope: dict[str, Any]) -> str:
    """Show only known protocol labels. Neither login nor provider error text is safe."""

    state = _category(envelope.get("state"), ("absent", "pending", "current", "stale"))
    refresh = envelope.get("last_refresh") or {}
    outcome = _category(
        refresh.get("outcome"),
        ("succeeded", "gh_failed", "not_logged_in", "rate_limited", "not_found_or_private"),
    )
    return f"state={state}, refresh={outcome}"


def require_account_refusal(envelope: dict[str, Any]) -> None:
    """Only a specific failed account check, with no published result, is expected."""

    refresh = envelope.get("last_refresh") or {}
    if (
        envelope.get("state") != "absent"
        or envelope.get("reason") != "not_cached"
        or envelope.get("refreshing") is not False
        or refresh.get("outcome") != "gh_failed"
        or refresh.get("message") != "GitHub would not name the account gh is signed in to"
        or refresh["reset_at"] is not None
    ):
        pytest.fail(f"Expected a refused reader check, got {summary(envelope)}", pytrace=False)
