"""Opt-in live smoke test: read real public pull requests with gh and Git.

Run ``make test-live-github`` with a signed-in user for the release check. Nightly
uses ``make test-live-github-installation`` to verify public reads and the refusal to
publish private reader state when GitHub cannot identify a user.

Everything is read-only: ``gh api`` reads of public pull requests, an anonymous clone of
a small public repository, and ``refs/pull/<n>/head`` fetches. Nothing is written to
GitHub. Each command is a separate installed ``metab`` process with a fresh application
home, as a user would run it. Files changed is checked against GitHub's own list, for a
merged pull request from a fork and for an open one.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from metabrowser.git.process import _REPO_PINNING_GIT_VARS  # pyright: ignore[reportPrivateUsage]
from tests.admitted_git import require_admitted_git
from tests.github_live_support import (
    Identity,
    check_identity,
    gh_json,
    require_account_refusal,
    summary,
)

LIVE_ENV = "METABROWSER_LIVE_GITHUB"

pytestmark = [
    pytest.mark.live_github,
    pytest.mark.skipif(os.environ.get(LIVE_ENV) != "1", reason=f"set {LIVE_ENV}=1 to run"),
    pytest.mark.skipif(os.name != "posix", reason="owner-only cache is POSIX-only"),
    # Clones and reads over a real network. Measured on 2026-09-30 from a home
    # connection, on a 10-core M1 Pro at load average 60-90: the seven live tests took
    # 151 s, the slowest 38 s. The network is not ours to bound, so this is generous;
    # it also has to exceed the 300 s bound on one ``metab`` call below.
    pytest.mark.timeout(600),
]

REPOSITORY = "pallets/markupsafe"
REPO_URL = f"https://github.com/{REPOSITORY}"
# Merged, from the crusaderky/markupsafe fork, three commits and five files.
MERGED_FROM_FORK = 507


def _metab() -> str:
    beside = Path(sys.executable).parent / "metab"
    found = str(beside) if beside.is_file() else shutil.which("metab")
    assert found, "the metab console script is not installed in this environment"
    return found


def _env(home: Path, path: str | None = None) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if key not in _REPO_PINNING_GIT_VARS}
    env.update(
        {"METABROWSER_CACHE_DIR": str(home), "METABROWSER_LOG_LEVEL": "ERROR", "TERM": "dumb"}
    )
    if path is not None:
        env["PATH"] = path
    return env


def _run(home: Path, *args: str, path: str | None = None) -> subprocess.CompletedProcess[str]:
    # A refresh may print both the initial 202 and its final answer. JSON mode
    # emits only the terminal document, including on an unsuccessful refresh.
    command = [_metab(), "--json"] if args[0] == "api" else [_metab()]
    return subprocess.run(
        [*command, *args],
        check=False,
        capture_output=True,
        text=True,
        env=_env(home, path),
        stdin=subprocess.DEVNULL,
        timeout=300,
    )


def _envelope(result: subprocess.CompletedProcess[str], *, code: int = 0) -> dict[str, Any]:
    try:
        envelope = json.loads(result.stdout)
    except ValueError:
        pytest.fail(
            f"Expected a terminal JSON document, metab exit {result.returncode}", pytrace=False
        )
    if not isinstance(envelope, dict):
        pytest.fail("Expected a JSON object from metab api", pytrace=False)
    if result.returncode != code:
        pytest.fail(f"metab exit {result.returncode}, {summary(envelope)}", pytrace=False)
    return envelope


@pytest.fixture
def identity() -> Identity:
    require_admitted_git()
    return check_identity()


def _changed_paths(document: dict[str, Any]) -> set[str]:
    return {
        (change.get("new") or change.get("old"))["path"] for change in document["manifest"]["files"]
    }


def _github_files(number: int) -> set[str]:
    return {
        entry["filename"]
        for entry in gh_json(f"repos/{REPOSITORY}/pulls/{number}/files?per_page=100")
    }


def _no_gh_path(tmp_path: Path) -> str:
    """``PATH`` with a ``gh`` first that fails, so a cached read that asked it would fail."""

    directory = tmp_path / "no-gh"
    directory.mkdir(exist_ok=True)
    gh = directory / "gh"
    gh.write_text('#!/bin/sh\nprintf "called\\n" >> "$0.called"\nexit 1\n', encoding="utf-8")
    gh.chmod(gh.stat().st_mode | stat.S_IXUSR)
    return f"{directory}{os.pathsep}{os.environ.get('PATH', '')}"


def _open_pull(home: Path, number: int) -> dict[str, Any]:
    return _envelope(
        _run(
            home,
            "api",
            f"/api/plugin/github/pull?number={number}",
            "-C",
            f"{REPO_URL}/pull/{number}",
        )
    )


def _check_installation_pull(tmp_path: Path, number: int, *, merged: bool) -> None:
    # Public provider reads still work even though there is no authenticated reader.
    pull = gh_json(f"repos/{REPOSITORY}/pulls/{number}")
    assert pull["number"] == number and pull["merged"] is merged
    if merged:
        assert pull["head"]["repo"]["full_name"].casefold() != REPOSITORY
    assert len(_github_files(number)) == min(100, pull["changed_files"])
    home = tmp_path / "home"
    envelope = _open_pull(home, number)
    require_account_refusal(envelope)
    assert envelope["record"] is None and envelope["core_preview"] is None
    assert envelope["comparison_route"] is None
    cached = _envelope(
        _run(
            home,
            "api",
            f"/api/plugin/github/pull?number={number}",
            "-C",
            REPO_URL,
            path=_no_gh_path(tmp_path),
        )
    )
    assert cached["state"] == "absent" and cached["record"] is None
    assert not (tmp_path / "no-gh" / "gh.called").exists(), "a cached pull GET consulted gh"


def _check_files_changed(home: Path, number: int, *, merged: bool) -> dict[str, Any]:
    envelope = _open_pull(home, number)
    record = envelope["record"]
    if envelope["state"] != "current" or record is None:
        pytest.fail(f"Expected a current pull record, got {summary(envelope)}", pytrace=False)
    pull = record["pull"]
    assert envelope["pin"] == pull["head"]["sha"]
    assert record["reader"].startswith("gh:")
    assert pull["merged"] is merged
    comparison = record["comparison"]
    assert comparison["head"] == pull["head"]["sha"]
    assert comparison["base_from"] == ("base_sha" if merged else "base_branch")
    document = _envelope(
        _run(home, "api", envelope["comparison_route"], "-C", f"{REPO_URL}/pull/{number}")
    )
    assert document["resolved"]["base_policy"] == "merge_base"
    assert document["resolved"]["left"]["id"] == comparison["base"]
    assert _changed_paths(document) == _github_files(number)
    return envelope


def test_live_merged_pull_request_from_a_fork(tmp_path: Path, identity: Identity) -> None:
    if identity == "installation":
        _check_installation_pull(tmp_path, MERGED_FROM_FORK, merged=True)
        return
    home = tmp_path / "home"
    first = _check_files_changed(home, MERGED_FROM_FORK, merged=True)
    assert first["record"]["pull"]["head"]["repository"] != REPOSITORY

    # Offline from gh's point of view: the cached record answers, and gh is not asked.
    again = _envelope(
        _run(
            home,
            "api",
            f"/api/plugin/github/pull?number={MERGED_FROM_FORK}",
            "-C",
            f"{REPO_URL}/pull/{MERGED_FROM_FORK}",
            path=_no_gh_path(tmp_path),
        )
    )
    assert again["record"] == first["record"]


def test_live_open_pull_request(tmp_path: Path, identity: Identity) -> None:
    listed = gh_json(f"repos/{REPOSITORY}/pulls?state=open&per_page=1")
    if not listed:
        pytest.skip(f"{REPOSITORY} has no open pull request today")
    if identity == "installation":
        _check_installation_pull(tmp_path, listed[0]["number"], merged=False)
        return
    _check_files_changed(tmp_path / "home", listed[0]["number"], merged=False)


def _github_pull_counts() -> dict[str, int]:
    """Exact provider totals without fetching full PR records or catalog rows."""

    owner, name = REPOSITORY.split("/", 1)
    query = """query($owner:String!,$name:String!) {
      repository(owner:$owner,name:$name) {
        all:pullRequests(first:1) { totalCount }
        open:pullRequests(first:1,states:OPEN) { totalCount }
        closed:pullRequests(first:1,states:[CLOSED,MERGED]) { totalCount }
      }
    }"""
    response = gh_json(
        "graphql", "-f", f"query={query}", "-f", f"owner={owner}", "-f", f"name={name}"
    )
    if response.get("errors"):
        pytest.fail("GitHub GraphQL returned errors for public pull request counts", pytrace=False)
    repository = response["data"]["repository"]
    counts = {state: repository[state]["totalCount"] for state in ("all", "open", "closed")}
    assert all(type(count) is int and count >= 0 for count in counts.values()), counts
    return counts


def test_live_list_of_pull_requests(tmp_path: Path, identity: Identity) -> None:
    """Bounded cache windows, exact totals, Open default, and offline catalog reads."""

    home = tmp_path / "home"
    route = "/api/plugin/github/pulls"
    window_route = f"{route}?state=all&sort=created&limit=100"
    # Resolve the explicit repository URL before observing HTTP-route behavior. Cold
    # acquisition performs its separate provider repository-size admission check.
    acquired = _run(home, "fetch", REPO_URL)
    assert acquired.returncode == 0, "metab fetch could not acquire the public repository"
    offline = _no_gh_path(tmp_path)
    called = tmp_path / "no-gh" / "gh.called"
    absent = _envelope(_run(home, "api", route, "-C", REPO_URL, path=offline))
    assert (absent["state"], absent["reason"], absent["list"]) == ("absent", "not_cached", "open")
    assert absent["rows"] == [] and absent["catalog_fetched"] == 0
    assert absent["total"] is None and absent["repository_total"] is None
    assert not called.exists(), "an uncached GET consulted gh"

    before = _github_pull_counts()
    body = tmp_path / "refresh.json"
    body.write_text('{"state": "all", "target": 500}\n', encoding="utf-8")
    refreshed = _envelope(
        _run(home, "api", f"{route}-refresh", "-C", REPO_URL, "--data", str(body)),
        code=1 if identity == "installation" else 0,
    )
    if identity == "installation":
        require_account_refusal(refreshed)
        assert refreshed["reader"] is None and refreshed["catalog_fetched"] == 0
        assert refreshed["rows"] == [] and refreshed["generation"] is None
        cached = _envelope(_run(home, "api", window_route, "-C", REPO_URL, path=offline))
        assert cached["state"] == "absent" and cached["rows"] == []
        assert cached["reader"] is None and cached["generation"] is None
        assert not called.exists(), "a catalog GET consulted gh after the account refusal"

        github = gh_json(
            f"repos/{REPOSITORY}/pulls?state=all&sort=created&direction=desc&per_page=100"
        )
        after = _github_pull_counts()
        assert after["all"] == after["open"] + after["closed"]
        numbers = [row["number"] for row in github]
        assert numbers == sorted(set(numbers), reverse=True)
        assert (
            min(100, before["all"], after["all"])
            <= len(numbers)
            <= min(100, max(before["all"], after["all"]))
        )
        return

    listed = _envelope(_run(home, "api", window_route, "-C", REPO_URL, path=offline))
    opened = _envelope(_run(home, "api", route, "-C", REPO_URL, path=offline))
    # A closed window includes merged PRs; `at=` on state=all jumps directly to the
    # merged-from-fork fixture even after it falls outside the newest 100 rows.
    closed_route = f"{route}?state=closed&limit=100"
    closed = _envelope(_run(home, "api", closed_route, "-C", REPO_URL, path=offline))
    fork = _envelope(
        _run(
            home,
            "api",
            f"{route}?state=all&at={MERGED_FROM_FORK}&limit=1",
            "-C",
            REPO_URL,
            path=offline,
        )
    )
    after = _github_pull_counts()
    assert listed["state"] == "current" and listed["list"] == "all"
    assert listed["reader"].startswith("gh:")
    assert listed["complete"] is True and listed["refreshing"] is False
    assert listed["count_at"] and listed["generation"]
    assert listed["total"] == listed["repository_total"]
    assert listed["fetched"] == listed["catalog_fetched"]
    assert len(listed["rows"]) == min(100, listed["fetched"])
    assert listed["limit"] == 100
    # Open PRs include drafts (whose display state is "draft").
    assert opened["list"] == "open" and all(
        row["state"] in {"open", "draft"} for row in opened["rows"]
    )
    assert closed["list"] == "closed"
    assert opened["repository_total"] == closed["repository_total"] == listed["repository_total"]
    assert opened["total"] + closed["total"] == listed["repository_total"]
    for state, envelope in (("all", listed), ("open", opened), ("closed", closed)):
        # Public PRs can open or close between commands. Bracket the independent exact
        # count instead of treating two different provider snapshots as one transaction.
        assert (
            min(before[state], after[state])
            <= envelope["total"]
            <= max(before[state], after[state])
        ), (state, before, envelope["total"], after)

    github = gh_json(f"repos/{REPOSITORY}/pulls?state=all&sort=created&direction=desc&per_page=100")
    actual = [row["number"] for row in listed["rows"]]
    expected = [item["number"] for item in github]
    assert actual == sorted(set(actual), reverse=True)
    lower, upper = max(min(actual), min(expected)), min(max(actual), max(expected))
    shared = [number for number in expected if lower <= number <= upper]
    assert len(shared) >= min(50, len(expected)), "the live windows moved too far apart to compare"
    assert [number for number in actual if lower <= number <= upper] == shared
    assert any(row["state"] == "merged" and row["merged_at"] for row in closed["rows"])
    assert fork["rows"][0]["number"] == MERGED_FROM_FORK
    merged = fork["rows"][0]
    assert merged["state"] == "merged" and merged["merged_at"]
    assert merged["head"]["repository"] != REPOSITORY

    again = _envelope(_run(home, "api", window_route, "-C", REPO_URL, path=offline))
    assert again["rows"] == listed["rows"] and again["generation"] == listed["generation"]
    assert again["catalog_fetched"] == listed["catalog_fetched"]
    assert not called.exists(), "a cached catalog GET consulted gh"
