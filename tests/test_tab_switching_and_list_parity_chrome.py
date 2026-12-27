"""Pulls vs Issues list-page parity and cross-tab visual stability in headless Chrome.

Covers three invariants that require a real browser layout engine over a live ``metab serve``
shell (``tests/dom/tab-switching-and-list-parity-chrome.mjs``):

- ``mb-anlr``: ``/pulls`` and ``/issues`` render empty states through the same
  ``.mb-object-empty`` container with identical left/top/padding/height geometry, including
  under a non-zero ``--reading-inset``.
- ``mb-nzhc``: ``/pulls`` and ``/issues`` omit redundant unfiltered totals from
  ``.view-header-line`` (letting ``.view-header-tabs`` hold canonical Open/Closed/All
  counts), keep symmetric bold-numeral ``.nav-metadata`` total lines in the sidebar, and
  render bold ``.summary-number`` matching counts in ``.view-header-line`` when filtered.
- ``mb-vijg``: switching across all tabs (Files Overview/Treemap, Markdown Document/Source,
  Pulls list/detail/sub-tabs, Issues list/detail, and Commits) produces zero blank frames,
  zero visible spinner or ``Refreshing…`` flashes on cached revisits, zero redundant
  ``/issues`` fetches on revisit, and <= 0.5 px chrome/title/toolbar layout shift.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from tests.github_pull_fixture import Origin, clone_checkout, install_fake_gh, scenario
from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_git, require_node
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

SESSION = Path(__file__).resolve().parent / "dom" / "tab-switching-and-list-parity-chrome.mjs"
_METAB = Path(sys.executable).with_name("metab")
_MEASUREMENT_BUDGET_S = 120.0
LIFECYCLE_S = (
    2 * (_BANNER_BUDGET_S + _SERVING_BUDGET_S)
    + _MEASUREMENT_BUDGET_S
    + GROUP_STOP_S
    + 2 * _SERVER_STOP_S
    + PROFILE_TEARDOWN_S
)
pytestmark = pytest.mark.timeout(LIFECYCLE_S + 10)


def _zero_open_scenario(origin: Origin) -> dict[str, Any]:
    """Mutate the canonical GitHub scenario to 0 open / 15 closed PRs and Issues."""
    sc = scenario(origin)
    for key, entry in list(sc["api"].items()):
        if not key.startswith("graphql:") or not isinstance(entry, dict):
            continue
        body = entry.get("body")
        if not isinstance(body, dict):
            continue
        repo = body.get("data", {}).get("repository")
        if not isinstance(repo, dict):
            continue
        is_pulls = key.startswith(
            (
                "graphql:all:",
                "graphql:updated:",
                "graphql:open:",
                "graphql:closed:",
                "graphql:activity:",
            )
        )
        if is_pulls and "open" in repo and "closed" in repo and "all" in repo and "page" in repo:
            repo["open"] = {"totalCount": 0}
            repo["closed"] = {"totalCount": 15}
            repo["all"] = {"totalCount": 15}
            if key.startswith("graphql:open:"):
                repo["page"]["nodes"] = []
                repo["page"]["pageInfo"] = {"hasNextPage": False, "endCursor": None}
            else:
                nodes = repo["page"]["nodes"][:15]
                for node in nodes:
                    node["state"] = "CLOSED"
                    node["isDraft"] = False
                repo["page"]["nodes"] = nodes
                repo["page"]["pageInfo"] = {"hasNextPage": False, "endCursor": None}
        if key.startswith("graphql:issues-"):
            repo["open"] = {"totalCount": 0}
            repo["closed"] = {"totalCount": 15}
            repo["all"] = {"totalCount": 15}
            if key.startswith("graphql:issues-open:"):
                repo["page"]["nodes"] = []
                repo["page"]["pageInfo"] = {"hasNextPage": False, "endCursor": None}
            else:
                nodes = repo["page"]["nodes"][:15]
                for node in nodes:
                    node["state"] = "CLOSED"
                    node["stateReason"] = "COMPLETED"
                repo["page"]["nodes"] = nodes
                repo["page"]["pageInfo"] = {"hasNextPage": False, "endCursor": None}
    return sc


def _start_server(
    root: Path,
    checkout: Path,
    sc: dict[str, Any],
) -> tuple[subprocess.Popen[str], Path, str]:
    fake = install_fake_gh(root, sc)
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(fake)
    tools = _private(root / "tools")
    (tools / "git").symlink_to(require_git())
    env["PATH"] = f"{root / 'fake-gh-bin'}{os.pathsep}{tools}"
    env["METABROWSER_CACHE_DIR"] = str(_private(root / "cache"))
    env["METABROWSER_CONFIG_DIR"] = str(_private(root / "config"))
    env["METABROWSER_LOG_LEVEL"] = "WARNING"
    log = root / "server.log"
    with log.open("w", encoding="utf-8") as out:
        proc = subprocess.Popen(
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
            stdout=out,
            stderr=subprocess.STDOUT,
            text=True,
            env=env,
        )
    try:
        port = _read_port(proc, log)
        _wait_until_serving(proc, port, log)
    except BaseException:
        _stop_server(proc)
        raise
    return proc, log, f"http://127.0.0.1:{port}"


def test_pulls_issues_list_parity_and_cross_tab_stability_in_chrome(
    tmp_path: Path, pull_origin: Origin, chrome_profile: Path
) -> None:
    chrome = require_chrome()
    node = require_node()

    zero_root = _private(tmp_path / "zero-open")
    zero_checkout = clone_checkout(pull_origin, zero_root / "checkout")
    pop_root = _private(tmp_path / "populated")
    pop_checkout = clone_checkout(pull_origin, pop_root / "checkout")

    zero_proc, zero_log, zero_url = _start_server(
        zero_root, zero_checkout, _zero_open_scenario(pull_origin)
    )
    pop_proc: subprocess.Popen[str] | None = None
    pop_log = pop_root / "server.log"
    try:
        pop_proc, pop_log, pop_url = _start_server(pop_root, pop_checkout, scenario(pull_origin))
        result = run_in_own_group(
            [node, str(SESSION), zero_url, pop_url],
            timeout_s=_MEASUREMENT_BUDGET_S,
            env={
                **os.environ,
                "CHROME_BIN": chrome,
                "CHROME_PROFILES": str(chrome_profile),
            },
        )
        if result.timed_out:
            pytest.fail(
                f"ran past {_MEASUREMENT_BUDGET_S} s; stderr:\n{result.stderr}\n"
                f"zero server:\n{_log_tail(zero_log)}\npop server:\n{_log_tail(pop_log)}"
            )
        assert result.returncode == 0, (
            f"{result.stderr or result.stdout}\n"
            f"zero server:\n{_log_tail(zero_log)}\npop server:\n{_log_tail(pop_log)}"
        )
        passed = re.fullmatch(
            r"tab switching and list parity in Chrome: (\d+) checks passed\n", result.stdout
        )
        assert passed is not None and int(passed.group(1)) > 0, result.stdout
    finally:
        if pop_proc is not None:
            _stop_server(pop_proc)
        _stop_server(zero_proc)
