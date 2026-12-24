"""CLI surface for --no-serve: mode selection, local paths, and fail-closed remotes.

https and file:// are acquired; ssh stays closed.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner

from metabrowser.cli.app import create_cli
from metabrowser.errors import CLIError
from tests.test_cache_acquire import _allow_installed_git
from tests.test_cli_main import _plain_output

runner = CliRunner()
_cli: Any = create_cli()


def test_cli_help_lists_fetch() -> None:
    result = runner.invoke(_cli, ["--help"])
    assert result.exit_code == 0
    assert "fetch" in _plain_output(result)


def test_fetch_requires_url() -> None:
    result = runner.invoke(_cli, ["fetch"])
    output = _plain_output(result)
    assert result.exit_code == 2
    assert "Missing argument 'URL'" in output


def test_port_is_not_valid_with_fetch() -> None:
    result = runner.invoke(_cli, ["fetch", "file:///srv/git/repo.git", "--port", "9000"])
    output = " ".join(_plain_output(result).split())
    assert result.exit_code == 2
    assert "No such option: --port" in output


def test_fetch_rejects_a_local_path(tmp_path: Path) -> None:
    result = runner.invoke(_cli, ["fetch", str(tmp_path)])
    assert isinstance(result.exception, CLIError)
    assert "URL is a local path" in str(result.exception)
    assert "file://" in str(result.exception)


def test_https_fetch_names_an_unreachable_origin_by_its_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """https is acquired now; a closed local port answers without any network."""

    _allow_installed_git(monkeypatch)
    home = tmp_path / "home"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    result = runner.invoke(_cli, ["fetch", "https://127.0.0.1:1/owner/repo.git"])
    assert isinstance(result.exception, CLIError)
    assert str(result.exception) == (
        "https://127.0.0.1:1/owner/repo.git could not be reached; check the network "
        "connection (network_unreachable); nothing was published"
    )
    staging = home / "staging"
    assert not staging.is_dir() or list(staging.iterdir()) == []


def test_ssh_fetch_is_not_acquired() -> None:
    result = runner.invoke(_cli, ["fetch", "ssh://git@example.com/owner/repo.git"])
    assert isinstance(result.exception, CLIError)
    assert "ssh Git sources are not acquired yet" in str(result.exception)


def test_ssh_api_cache_is_not_acquired() -> None:
    result = runner.invoke(
        _cli, ["api", "/api/cache/layout", "-C", "ssh://git@example.com/owner/repo.git"]
    )
    assert isinstance(result.exception, CLIError)
    assert "ssh Git sources are not acquired yet" in str(result.exception)
