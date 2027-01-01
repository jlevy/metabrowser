"""Exercise the live reader checks offline, including the account refusal in the CLI."""

from __future__ import annotations

import json
import os
from typing import Any, cast

import pytest
from click.testing import CliRunner

from metabrowser.cli.app import create_cli
from tests.github_live_support import check_identity, require_account_refusal, summary
from tests.github_pull_fixture import CANONICAL, scenario
from tests.github_pulls_support import pub_Stand as _Stand
from tests.github_pulls_support import stand as stand
from tests.required_tools import needs_git

pytestmark = [
    needs_git,
    pytest.mark.skipif(os.name != "posix", reason="the fake gh is a POSIX script"),
]

_DENIED = {"status": 403, "body": {"message": "Resource not accessible by integration"}}


def _install(stand: _Stand, user: dict[str, Any]) -> None:
    answers = scenario(stand.origin)
    budget = {"remaining": 100, "limit": 1000}
    answers["api"]["rate_limit"] = {
        "status": 200,
        "headers": {"Content-Type": "application/json"},
        "body": {"resources": {"core": budget, "graphql": budget}},
    }
    answers["api"]["user"] = {"headers": {"Content-Type": "application/json"}, **user}
    stand.answer(answers)


def test_an_installation_cannot_publish_a_reader_or_use_the_signed_in_check(stand: _Stand) -> None:
    _install(stand, _DENIED)
    stand.monkeypatch.setenv("METABROWSER_LIVE_GITHUB_IDENTITY", "user")
    with pytest.raises(pytest.fail.Exception, match="Expected HTTP 200"):
        check_identity()
    stand.monkeypatch.setenv("METABROWSER_LIVE_GITHUB_IDENTITY", "installation")
    assert check_identity() == "installation"

    def api(*args: str, code: int) -> dict[str, Any]:
        result = CliRunner().invoke(cast(Any, create_cli()), ["--json", "api", *args])
        assert result.exit_code == code, (result.stdout, result.stderr)
        return json.loads(result.stdout)

    pull = api("/api/plugin/github/pull?number=7", "-C", f"{CANONICAL}/pull/7", code=0)
    require_account_refusal(pull)
    assert pull["record"] is None and pull["core_preview"] is None
    unrelated = {**pull["last_refresh"], "message": "provider unavailable"}
    with pytest.raises(pytest.fail.Exception, match="Expected a refused reader check"):
        require_account_refusal({**pull, "last_refresh": unrelated})
    body = stand.tmp_path / "refresh.json"
    body.write_text('{"state":"all","target":500}', encoding="utf-8")
    catalog = api("/api/plugin/github/pulls-refresh", "-C", CANONICAL, "--data", str(body), code=1)
    require_account_refusal(catalog)
    assert catalog["rows"] == [] and catalog["reader"] is None


def test_an_installation_check_rejects_unexpected_provider_outcomes(
    stand: _Stand, capsys: pytest.CaptureFixture[str]
) -> None:
    stand.monkeypatch.setenv("METABROWSER_LIVE_GITHUB_IDENTITY", "installation")
    for user, diagnostic in (
        ({"status": 200, "body": {"login": "private-login"}}, "got HTTP 200"),
        ({"status": 401, "body": {"message": "private-message"}}, "got HTTP 401"),
        ({"status": 403, "body": {"message": "private-message"}}, "installation-token refusal"),
        ({**_DENIED, "headers": {"X-RateLimit-Remaining": "0"}}, "rate limited=True"),
    ):
        _install(stand, user)
        with pytest.raises(pytest.fail.Exception, match=diagnostic) as failure:
            check_identity()
        assert "private-" not in str(failure.value)
    assert "private-" not in capsys.readouterr().out
    assert "private-" not in summary(
        {"state": "private-login", "last_refresh": {"outcome": "private-message"}}
    )
