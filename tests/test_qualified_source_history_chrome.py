"""Source-qualified pages exercise Chrome's own history against a real server."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from metabrowser.git.process import acquisition_allowed, detect_git_version
from tests.github_pull_fixture import Origin, clone_checkout, install_fake_gh, scenario
from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import needs_git, require_chrome, require_node
from tests.source_checkout_fixture import git
from tests.test_nav_metadata_chrome import (
    _BANNER_BUDGET_S,
    _SERVER_STOP_S,
    _SERVING_BUDGET_S,
    _free_port,
    _log_tail,
    _private,
    _read_port,
    _stop_server,
    _wait_until_serving,
)

_SESSION = Path(__file__).resolve().parent / "dom" / "qualified-source-history-chrome.mjs"
_METAB = Path(sys.executable).with_name("metab")
_SESSION_BUDGET_S = 160
LIFECYCLE_S = (
    _BANNER_BUDGET_S
    + _SERVING_BUDGET_S
    + _SESSION_BUDGET_S
    + GROUP_STOP_S
    + 2 * _SERVER_STOP_S
    + PROFILE_TEARDOWN_S
)
pytestmark = [
    needs_git,
    pytest.mark.skipif(os.name != "posix", reason="the checkout fixture needs POSIX"),
    pytest.mark.timeout(LIFECYCLE_S + 10),
]


def test_history_keeps_the_url_source_when_a_branch_moves(
    tmp_path: Path, pull_origin: Origin, chrome_profile: Path
) -> None:
    chrome = require_chrome()
    version, raw = detect_git_version()
    if not acquisition_allowed(version):
        pytest.skip(f"needs a Git the acquisition floor admits; found {raw or 'no git'!r}")

    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    initial = pull_origin["base"]
    advanced = pull_origin["fork_head"]
    git(checkout, "branch", "main", initial)
    git(checkout, "branch", "review-base", initial)
    git(checkout, "fetch", "-q", pull_origin.url, "refs/pull/7/head:refs/pull/7/head")
    (checkout / "src" / "app.txt").write_text("live checkout fixture\n", encoding="utf-8")
    (checkout / "checkout-only.txt").write_text("untracked checkout marker\n", encoding="utf-8")
    # The browser trace moves just this fixture ref, atomically, without handing a
    # process inheriting the test environment a Git command that could write elsewhere.
    reference = checkout / ".git" / "refs" / "heads" / "main"
    update = checkout / ".git" / "source-test-next"
    update.write_text(f"{advanced}\n", encoding="ascii")
    env = {
        **{name: value for name, value in os.environ.items() if not name.startswith("GIT_")},
        **install_fake_gh(tmp_path, scenario(pull_origin)),
        "METABROWSER_CONFIG_DIR": str(_private(tmp_path / "config")),
        "METABROWSER_CACHE_DIR": str(_private(tmp_path / "cache")),
        "METABROWSER_LOG_LEVEL": "WARNING",
    }
    log = tmp_path / "server.log"
    with log.open("w", encoding="utf-8") as output:
        server = subprocess.Popen(
            [
                str(_METAB),
                "serve",
                str(checkout),
                "--no-open",
                "--port",
                str(_free_port()),
                "--exit-on-eof",
            ],
            stdin=subprocess.PIPE,
            stdout=output,
            stderr=subprocess.STDOUT,
            text=True,
            env=env,
            start_new_session=True,
        )
    try:
        port = _read_port(server, log)
        _wait_until_serving(server, port, log)
        result = run_in_own_group(
            [
                require_node(),
                str(_SESSION),
                f"http://127.0.0.1:{port}",
                initial,
                str(reference),
                str(update),
            ],
            timeout_s=_SESSION_BUDGET_S,
            env={**os.environ, "CHROME_BIN": chrome, "CHROME_PROFILES": str(chrome_profile)},
        )
        assert not result.timed_out, result.stderr
        assert result.returncode == 0, f"{result.stdout}\n{result.stderr}\n{_log_tail(log)}"
        assert reference.read_text(encoding="ascii").strip() == advanced
        assert (checkout / "src" / "app.txt").read_text(
            encoding="utf-8"
        ) == "live checkout fixture\n"
    finally:
        _stop_server(server)
