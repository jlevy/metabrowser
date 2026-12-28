"""Opt-in live smoke test: open real public GitHub repositories over HTTPS.

Not part of ``make test`` or ``make verify``: it needs the network and an admitted Git.
Run it with::

    METABROWSER_LIVE_GITHUB=1 uv --config-file uv.toml run --frozen pytest -rs tests/test_github_live_smoke.py

Everything is read-only. One test serves a public repository in-process, asks
``POST /api/source/refresh``, and reads ``/api/source/status``. Clones are anonymous: each ``metab`` process has a fake ``gh``
first on ``PATH`` that answers nothing, so Git's credential helper never returns a real
credential. The real ``gh``, when it is installed and signed in, is used for one thing,
the provider's ``gh api --hostname github.com repos/<o>/<r>`` size check, a GET that
prints only a number. Nothing is ever written to GitHub. Each command is a separate
installed ``metab`` process with a fresh application home, as a user would run it.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import stat
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast
from unittest.mock import patch

import pytest

from metabrowser.builtin_plugins.github.gh import GhError, gh_executable, run_gh
from metabrowser.builtin_plugins.github.provider import GithubProvider
from metabrowser.cache.acquire import RepositoryTooLargeError
from metabrowser.cache.urls import GitSource
from metabrowser.git.process import _REPO_PINNING_GIT_VARS
from tests.admitted_git import require_admitted_git
from tests.held_port import listener_on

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

HELLO = "https://github.com/octocat/Hello-World"
# A small public repository whose branches include names with a slash.
SLASHED = "https://github.com/github/gitignore"


@dataclass(frozen=True, slots=True)
class _Result:
    exit_code: int
    stdout: str
    stderr: str


def _metab() -> str:
    beside = Path(sys.executable).parent / "metab"
    found = str(beside) if beside.is_file() else shutil.which("metab")
    assert found, "the metab console script is not installed in this environment"
    return found


def _no_credentials_path(tmp_path: Path) -> str:
    """``PATH`` with a ``gh`` first that answers nothing, so every clone is anonymous."""

    directory = tmp_path / "no-credentials"
    directory.mkdir(exist_ok=True)
    gh = directory / "gh"
    gh.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    gh.chmod(gh.stat().st_mode | stat.S_IXUSR)
    return f"{directory}{os.pathsep}{os.environ.get('PATH', '')}"


def _run(home: Path, *args: str, path: str | None = None) -> _Result:
    env = {key: value for key, value in os.environ.items() if key not in _REPO_PINNING_GIT_VARS}
    env.update(
        {"METABROWSER_CACHE_DIR": str(home), "METABROWSER_LOG_LEVEL": "ERROR", "TERM": "dumb"}
    )
    if path is not None:
        env["PATH"] = path
    completed = subprocess.run(
        [_metab(), *args],
        check=False,
        capture_output=True,
        text=True,
        env=env,
        stdin=subprocess.DEVNULL,
        timeout=300,
    )
    return _Result(completed.returncode, completed.stdout, completed.stderr)


def _ok(home: Path, *args: str, path: str | None = None) -> _Result:
    result = _run(home, *args, path=path)
    assert result.exit_code == 0, (args, result.stdout, result.stderr)
    return result


def test_live_anonymous_open_of_a_public_repository(tmp_path: Path) -> None:
    require_admitted_git()
    home = tmp_path / "home"
    anonymous = _no_credentials_path(tmp_path)

    first = _ok(home, "fetch", HELLO, path=anonymous)
    assert "acquired: https://github.com/octocat/hello-world\n" in first.stdout
    revision = first.stdout.split("revision: ", 1)[1].split()[0]

    # A cache hit: the same identity, no clone.
    again = _ok(home, "fetch", "https://www.github.com/OctoCat/Hello-World.git", path=anonymous)
    assert again.stdout == first.stdout

    repo = _ok(home, "api", "/api/git/repo", "-C", HELLO, path=anonymous)
    assert f'"revision": "{revision}"' in repo.stdout

    shown = _ok(home, "show", "README", "-C", f"{HELLO}/blob/master/README#L1", path=anonymous)
    assert "kind: text" in shown.stdout
    assert "lines: L1" in shown.stderr and "(branch master)" in shown.stderr


def test_live_tree_url_with_a_slash_containing_ref(tmp_path: Path) -> None:
    require_admitted_git()
    listed = subprocess.run(
        ["git", "ls-remote", "--", SLASHED, "HEAD", "refs/heads/*"],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    ).stdout
    refs = {ref: oid for oid, ref in (line.split("\t", 1) for line in listed.splitlines())}
    default_oid = refs["HEAD"]
    slashed = [
        (oid, ref.removeprefix("refs/heads/"))
        for ref, oid in refs.items()
        if ref.startswith("refs/heads/")
        and "/" in ref.removeprefix("refs/heads/")
        and oid != default_oid
    ]
    if not slashed:
        pytest.skip(f"{SLASHED} has no branch with a slash today whose tip differs from HEAD")
    oid, branch = slashed[0]
    home = tmp_path / "home"
    anonymous = _no_credentials_path(tmp_path)
    url = f"{SLASHED}/tree/{branch}"
    opened = _ok(home, "fetch", url, path=anonymous)
    assert f"pin: {oid} (branch {branch})" in opened.stdout
    source = _ok(home, "api", "/api/source/status", "-C", url, path=anonymous)
    status = json.loads(source.stdout.split("status: 200\n", 1)[1])
    assert (status["pin"], status["ref_name"]) == (oid, branch)

    # The repository status drives Commits, which follows the served revision pin so Files
    # and Commits stay on the same branch (`session_git_location`).
    repo = _ok(home, "api", "/api/git/repo", "-C", url, path=anonymous)
    assert json.loads(repo.stdout.split("status: 200\n", 1)[1])["head"]["revision"] == oid


def test_live_missing_repository_is_a_typed_state(tmp_path: Path) -> None:
    require_admitted_git()
    result = _run(
        tmp_path / "home",
        "fetch",
        "https://github.com/octocat/definitely-not-a-repository-9431",
        path=_no_credentials_path(tmp_path),
    )
    assert result.exit_code == 1
    assert "(not_found_or_private)" in result.stderr
    assert "nothing was published" in result.stderr


def test_live_size_check_with_the_real_gh() -> None:
    """The provider's own read-only size query; no clone, and no credential command."""

    if gh_executable() is None:
        pytest.fail(f"{LIVE_ENV}=1 selected the live tier, which needs gh; it is not installed")
    try:
        asyncio.run(
            run_gh(
                [
                    "api",
                    "--hostname",
                    "github.com",
                    "--method",
                    "GET",
                    "repos/octocat/Hello-World",
                    "--jq",
                    ".size",
                ]
            )
        )
    except GhError as error:
        pytest.fail(
            f"{LIVE_ENV}=1 selected the live tier, but gh cannot read the GitHub API "
            f"(signed out or offline): {error}"
        )
    provider = GithubProvider()
    small = GitSource(
        transport="https", form="url", normalized="https://github.com/octocat/hello-world"
    )
    asyncio.run(provider.check_first_clone(small, free_bytes=2 * 10**9))
    large = GitSource(transport="https", form="url", normalized="https://github.com/torvalds/linux")
    with pytest.raises(RepositoryTooLargeError, match=r"\(too_large\)"):
        asyncio.run(provider.check_first_clone(large, free_bytes=2 * 10**9))


def test_live_serve_refresh_and_status(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Serve a public repository in-process, refresh it over HTTPS, and read status.

    Read-only, and anonymous: the fake ``gh`` is first on ``PATH`` for the process, so
    the credential helper and the size check both find nothing.
    """

    require_admitted_git()
    from click.testing import CliRunner
    from starlette.testclient import TestClient

    from metabrowser import server
    from metabrowser.cli.app import create_cli

    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "home"))
    monkeypatch.setenv("PATH", _no_credentials_path(tmp_path))
    monkeypatch.setattr("metabrowser.cli.git_pin_cli.stop_on_interrupt", lambda: None)
    with (
        patch("metabrowser.cli.serve._QuietForceExitServer"),
        patch(
            "metabrowser.cli.serve.listen_on_available_local_port", return_value=listener_on(8411)
        ),
    ):
        result = CliRunner().invoke(
            cast(Any, create_cli()), ["serve", f"{HELLO}/blob/master/README#L1", "--no-open"]
        )
    assert result.exit_code == 0, result.output
    assert "Revision: " in result.stdout and "(master)" in result.stdout
    with TestClient(server.app) as client:
        status = client.get("/api/source/status").json()
        assert status["ref_name"] == "master" and status["refreshable"] is True
        pin = status["pin"]
        started = client.post(
            "/api/source/refresh", json={}, headers={"content-type": "application/json"}
        )
        assert started.status_code == 202
        deadline = time.monotonic() + 120
        while client.get("/api/source/status").json()["refreshing"]:
            assert time.monotonic() < deadline, "the refresh did not finish"
            time.sleep(0.2)
        after = client.get("/api/source/status").json()
        assert after["last_outcome"]["operation"] == "refresh"
        assert after["last_outcome"]["outcome"] == "succeeded", after
        assert after["pin"] == pin and after["latest"] is not None
        shell = client.get("/view/").text
        assert '"owner": "octocat"' in shell and '"name": "hello-world"' in shell
