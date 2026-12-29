"""CLI --no-serve, file:// cache inspection, and the pin modes. Nothing binds a port."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner

from metabrowser.cache import acquire as acquire_module
from metabrowser.cache.paths import SOURCES, STAGING, source_record
from metabrowser.cli.app import create_cli
from metabrowser.errors import CLIError
from metabrowser.git.process import (
    GitCommandError,
    GitError,
    GitOutputTooLargeError,
    GitTimeoutError,
    GitUnavailableError,
    UnsupportedGitVersionError,
)
from metabrowser.git.tree_source import GitPath
from tests.golden_harness import cache_hit_stderr, first_clone_stderr
from tests.required_tools import needs_git
from tests.test_cache_acquire import (
    _allow_installed_git,
    _git,
    _origin,
    _remove_owner_write,
    _restore_owner_write,
)

posix_only = pytest.mark.skipif(os.name != "posix", reason="owner-only cache is POSIX-only")
skip_as_root = pytest.mark.skipif(
    os.geteuid() == 0, reason="root is never denied by modes, so a denial cannot be staged"
)

pytestmark = needs_git

runner = CliRunner()
_cli: Any = create_cli()


def _isolate_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    _allow_installed_git(monkeypatch)
    return home


def _file_url(origin: Path) -> str:
    return f"file://{origin.resolve()}"


@posix_only
def test_no_serve_acquires_a_file_source_and_prints_logical_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = _isolate_home(tmp_path, monkeypatch)
    url = _file_url(_origin(tmp_path))
    result = runner.invoke(_cli, ["fetch", url])
    assert result.exit_code == 0, result.output
    assert "Serving" not in result.output
    assert "acquired: " in result.output
    assert "slug: " in result.output
    assert "store: sha256:" in result.output
    assert "revision: " in result.output
    assert list((home / STAGING).iterdir()) == []
    assert any((home / SOURCES).iterdir())
    assert "repository.git" not in result.output
    # What it printed as data names no place on disk. stderr says where clones are
    # kept, the cache directory, and that the clone is done, and nothing else: no line
    # names the store's own directory under it.
    assert str(home) not in result.stdout
    assert re.fullmatch(first_clone_stderr(url, home), result.stderr), result.stderr


@posix_only
def test_a_second_no_serve_reuses_the_published_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = _isolate_home(tmp_path, monkeypatch)
    url = _file_url(_origin(tmp_path))
    first = runner.invoke(_cli, ["fetch", url])
    second = runner.invoke(_cli, ["fetch", url])
    assert first.exit_code == 0, first.output
    assert second.exit_code == 0, second.output
    assert first.stdout == second.stdout
    # The second run is visibly not a clone, and each says only its own lines.
    assert re.fullmatch(first_clone_stderr(url, home), first.stderr), first.stderr
    assert re.fullmatch(cache_hit_stderr(url, home), second.stderr), second.stderr


@posix_only
def test_file_url_api_cache_layout_acquires_then_inspects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = _isolate_home(tmp_path, monkeypatch)
    url = _file_url(_origin(tmp_path))
    result = runner.invoke(_cli, ["api", "/api/cache/layout", "-C", url])
    assert result.exit_code == 0, result.output
    assert "api: /api/cache/layout" in result.output
    assert '"home": "present"' in result.output
    assert '"state": "current"' in result.output
    assert re.fullmatch(first_clone_stderr(url, home), result.stderr), result.stderr
    slug = next(path.name for path in (home / SOURCES).iterdir() if path.is_dir())
    listed = runner.invoke(_cli, ["api", "/api/cache/sources", "-C", url])
    assert listed.exit_code == 0, listed.output
    assert slug in listed.output
    assert '"publication": "published"' in listed.output
    # A route mode says nothing of a clone it found in the cache.
    assert listed.stderr == ""


@posix_only
def test_file_url_api_applies_the_content_trust_flags(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``--untrusted`` reaches the capability block on the acquire path too.

    ``--api`` accepts the content-trust flags, so accepting them and then not
    applying them on a ``file://`` source would drop the operator's decision
    silently.
    """
    from metabrowser.capabilities import get_capabilities

    _isolate_home(tmp_path, monkeypatch)
    url = _file_url(_origin(tmp_path))
    result = runner.invoke(_cli, ["api", "/api/cache/layout", "-C", url, "--untrusted"])
    assert result.exit_code == 0, result.output
    assert get_capabilities().active_content is False
    assert get_capabilities().mutations is False


@posix_only
@pytest.mark.parametrize(
    ("flags", "env"),
    [
        ([], {}),
        (["--untrusted"], {}),
        ([], {"METAB_ACTIVE_CONTENT": "1", "METAB_ALLOW_EDITS": "1"}),
        ([], {"METAB_UNTRUSTED": "0"}),
    ],
    ids=["default", "explicit", "env-enables", "env-trusted"],
)
def test_pin_api_always_runs_under_the_untrusted_profile(
    flags: list[str],
    env: dict[str, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Acquired content is third-party, so no flag or variable lifts the profile.

    ``/api/capabilities`` is the wire form, so this reads the answer the
    browser would read rather than a process global.
    """
    _isolate_home(tmp_path, monkeypatch)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    url = _file_url(_origin(tmp_path))
    result = runner.invoke(_cli, ["api", "/api/capabilities", "-C", url, *flags])
    assert result.exit_code == 0, result.output
    assert '"active_content": false' in result.output
    assert '"mutations": false' in result.output


@posix_only
@pytest.mark.parametrize("mode", [["api", "/api/capabilities", "-C"], ["show", "README", "-C"]])
def test_pin_refuses_allow_edits_instead_of_dropping_it(
    mode: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = _isolate_home(tmp_path, monkeypatch)
    url = _file_url(_origin(tmp_path))
    result = runner.invoke(_cli, [*mode, url, "--allow-edits"])
    assert isinstance(result.exception, CLIError)
    assert "--allow-edits is not available on an acquired Git source" in str(result.exception)
    assert not home.exists()


@posix_only
def test_pin_show_runs_under_the_untrusted_profile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.capabilities import get_capabilities

    _isolate_home(tmp_path, monkeypatch)
    monkeypatch.setenv("METAB_ACTIVE_CONTENT", "1")
    url = _file_url(_origin(tmp_path))
    result = runner.invoke(_cli, ["show", "README", "-C", url])
    assert result.exit_code == 0, result.output
    assert get_capabilities().active_content is False
    assert get_capabilities().mutations is False


@posix_only
def test_a_pin_in_a_populated_cache_sees_only_its_own_tree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another cached source's objects are unreachable from a pin's content routes."""
    home = _isolate_home(tmp_path, monkeypatch)
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    first_url = _file_url(_origin(first))
    second_origin = _origin(second)
    work = second / "work"
    (work / "OTHER").write_text("other source\n", encoding="utf-8")
    _git(work, "add", "OTHER")
    _git(work, "commit", "-qm", "second")
    _git(work, "push", "-q", str(second_origin), "HEAD:topic")
    assert runner.invoke(_cli, ["fetch", _file_url(second_origin)]).exit_code == 0
    assert len([p for p in (home / SOURCES).iterdir() if p.is_dir()]) == 1

    tree = runner.invoke(_cli, ["api", "/api/tree?depth=1", "-C", first_url])
    assert tree.exit_code == 0, tree.output
    assert "README" in tree.output
    assert "OTHER" not in tree.output
    other_wire = GitPath.from_segments(b"OTHER").to_wire()
    missing = runner.invoke(_cli, ["api", f"/api/file?path={other_wire}", "-C", first_url])
    assert "other source" not in missing.output
    assert len([p for p in (home / SOURCES).iterdir() if p.is_dir()]) == 2


@posix_only
def test_file_url_api_tree_attaches_the_default_pin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = _isolate_home(tmp_path, monkeypatch)
    url = _file_url(_origin(tmp_path))
    result = runner.invoke(_cli, ["api", "/api/tree", "-C", url])
    assert result.exit_code == 0, result.output
    assert "Serving" not in result.output
    assert '"subject": "git_revision"' in result.output
    assert '"kind": "tree"' in result.output
    assert "README" in result.output
    assert str(home) not in result.stdout
    assert re.fullmatch(first_clone_stderr(url, home), result.stderr), result.stderr
    assert "repository.git" not in result.output


@posix_only
def test_file_url_show_reports_the_pin_blob(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _isolate_home(tmp_path, monkeypatch)
    url = _file_url(_origin(tmp_path))
    result = runner.invoke(_cli, ["show", "README", "-C", url])
    assert result.exit_code == 0, result.output
    assert "Serving" not in result.output
    assert "show: README" in result.output
    assert "route: /view/" in result.output
    assert "kind: text" in result.output
    assert "model: text envelope" in result.output


@posix_only
def test_ssh_show_stays_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = _isolate_home(tmp_path, monkeypatch)
    result = runner.invoke(_cli, ["show", "README", "-C", "ssh://git@example.com/owner/repo.git"])
    assert isinstance(result.exception, CLIError)
    assert "ssh Git sources are not opened yet" in str(result.exception)
    assert not home.exists()


@posix_only
def test_ssh_api_tree_stays_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = _isolate_home(tmp_path, monkeypatch)
    result = runner.invoke(_cli, ["api", "/api/tree", "-C", "ssh://git@example.com/owner/repo.git"])
    assert isinstance(result.exception, CLIError)
    assert "ssh Git sources are not served yet" in str(result.exception)
    assert not home.exists()


@posix_only
def test_serve_stays_closed_to_ssh_without_creating_the_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    result = runner.invoke(_cli, ["serve", "ssh://git@example.com/o/r.git", "--no-open"])
    assert isinstance(result.exception, CLIError)
    assert "ssh Git sources are not served yet" in str(result.exception)
    assert "ssh stays closed" in str(result.exception)
    assert not home.exists()


@posix_only
@pytest.mark.parametrize(
    "mode",
    [["serve", "--no-open"], ["check"]],
)
def test_serve_and_check_api_refuse_allow_edits_before_acquiring(
    mode: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = _isolate_home(tmp_path, monkeypatch)
    url = _file_url(_origin(tmp_path))
    result = runner.invoke(_cli, [*mode, url, "--allow-edits"])
    assert isinstance(result.exception, CLIError)
    assert "--allow-edits is not available on an acquired Git source" in str(result.exception)
    assert not home.exists()


@posix_only
def test_walk_refuses_a_git_source_and_names_the_tree_route(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The walker reads a filesystem; a pin's complete listing is ``/api/tree``."""

    home = _isolate_home(tmp_path, monkeypatch)
    url = _file_url(_origin(tmp_path))
    result = runner.invoke(_cli, ["walk", url])
    assert isinstance(result.exception, CLIError)
    assert "`metab walk` runs the filesystem inventory walker" in str(result.exception)
    assert "metab api '/api/tree?depth=N' -C <url>" in str(result.exception)
    assert not home.exists()


@posix_only
def test_check_api_runs_the_navigation_scenario_on_the_pin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The live filter's typed refusal is the pin's pass, not a failure."""

    from metabrowser.capabilities import get_capabilities

    _isolate_home(tmp_path, monkeypatch)
    monkeypatch.setenv("METAB_ACTIVE_CONTENT", "1")
    url = _file_url(_origin(tmp_path))
    result = runner.invoke(_cli, ["check", url])
    assert result.exit_code == 0, result.output
    assert f"api check: {url}" in result.output
    assert "live filter: 409; unsupported_for_subject" in result.output
    assert "final nav: 200; rows=1; files=1; size=6; index=done" in result.output
    assert "result: pass" in result.output
    assert get_capabilities().active_content is False


@posix_only
def test_api_on_a_local_root_sees_a_prior_no_serve_acquire(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = _isolate_home(tmp_path, monkeypatch)
    url = _file_url(_origin(tmp_path))
    acquired = runner.invoke(_cli, ["fetch", url])
    assert acquired.exit_code == 0, acquired.output
    slug = next(
        line.split(": ", 1)[1] for line in acquired.output.splitlines() if line.startswith("slug: ")
    )
    assert (home / source_record(slug, "source.yml")).is_file()
    empty = tmp_path / "empty"
    empty.mkdir()
    listed = runner.invoke(_cli, ["api", "/api/cache/source/" + slug, "-C", str(empty)])
    assert listed.exit_code == 0, listed.output
    assert slug in listed.output
    assert '"publication": "published"' in listed.output


@posix_only
def test_no_serve_refuses_below_floor_git_without_creating_the_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))

    def refuse() -> tuple[int, int, int]:
        raise UnsupportedGitVersionError("git version 2.39.5", "2.43.7")

    monkeypatch.setattr("metabrowser.cache.acquire.require_acquisition_git", refuse)
    url = _file_url(_origin(tmp_path))
    result = runner.invoke(_cli, ["fetch", url])
    assert isinstance(result.exception, CLIError)
    assert "unsupported Git version" in str(result.exception)
    assert not home.exists()


@posix_only
def test_no_serve_refuses_below_floor_git_without_writing_an_empty_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))

    def refuse() -> tuple[int, int, int]:
        raise UnsupportedGitVersionError("git version 2.39.5", "2.43.7")

    monkeypatch.setattr("metabrowser.cache.acquire.require_acquisition_git", refuse)
    url = _file_url(_origin(tmp_path))
    result = runner.invoke(_cli, ["fetch", url])
    assert isinstance(result.exception, CLIError)
    assert "unsupported Git version" in str(result.exception)
    assert list(home.iterdir()) == []


@posix_only
def test_a_git_that_reports_a_below_floor_version_is_refused(tmp_path: Path) -> None:
    """Nothing substituted: a ``git`` first on ``PATH`` answers 2.43.0, and the CLI refuses.

    A separate process, so detection, parsing, and the floor run as shipped, on any
    machine's Git. The stand-in answers ``version`` and logs every call, so one logged
    call shows the refusal came before any other Git ran.
    """

    url = _file_url(_origin(tmp_path))
    old_git = tmp_path / "old-git" / "git"
    old_git.parent.mkdir()
    old_git.write_text(
        '#!/bin/sh\necho "$*" >> "$0.calls"\n'
        '[ "$1" = version ] && echo "git version 2.43.0" && exit 0\nexit 97\n',
        encoding="utf-8",
    )
    old_git.chmod(0o755)
    home = tmp_path / "home"
    metab = "from metabrowser.cli.entrypoint import main; main()"
    result = subprocess.run(
        [sys.executable, "-c", metab, "fetch", url],
        env={
            **os.environ,
            "METABROWSER_CACHE_DIR": str(home),
            "PATH": f"{old_git.parent}{os.pathsep}{os.environ['PATH']}",
        },
        capture_output=True,
        text=True,
        timeout=50,
        check=False,
    )
    assert result.returncode == 1, result.stderr
    assert "unsupported Git version (git version 2.43.0)" in result.stderr
    assert Path(f"{old_git}.calls").read_text(encoding="utf-8") == "version\n"
    assert not home.exists()


@posix_only
@pytest.mark.parametrize(
    "mode",
    [
        ["fetch", "https://github.com/octo/demo"],
        ["show", "README", "-C", "https://github.com/octo/demo"],
    ],
)
def test_no_git_on_path_is_reported_as_missing_and_not_as_a_version(
    mode: list[str], tmp_path: Path
) -> None:
    """Nothing substituted: a ``PATH`` with no ``git`` on it, in a process of its own.

    The URL is never contacted. The refusal comes before anything reaches for the
    network, and with no ``git`` and no ``gh`` nothing here could.
    """

    empty = tmp_path / "bin"
    empty.mkdir()
    home = tmp_path / "home"
    metab = "from metabrowser.cli.entrypoint import main; main()"
    result = subprocess.run(
        [sys.executable, "-c", metab, *mode],
        env={**os.environ, "METABROWSER_CACHE_DIR": str(home), "PATH": str(empty)},
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=50,
        check=False,
    )
    assert result.returncode == 1, result.stderr
    assert result.stderr == (
        "Error: git was not found on PATH; acquisition requires Git 2.43.7 or a patched "
        "release at least 2.50.1 on a newer track\n"
    )
    assert result.stdout == ""
    assert not home.exists()


@posix_only
@skip_as_root
def test_no_serve_reuses_a_cache_hit_when_the_home_has_no_owner_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = _isolate_home(tmp_path, monkeypatch)
    url = _file_url(_origin(tmp_path))
    first = runner.invoke(_cli, ["fetch", url])
    assert first.exit_code == 0, first.output
    _remove_owner_write(home)
    try:
        second = runner.invoke(_cli, ["fetch", url])
        assert second.exit_code == 0, second.output
        assert second.stdout == first.stdout
        assert re.fullmatch(cache_hit_stderr(url, home), second.stderr), second.stderr
        assert list((home / STAGING).iterdir()) == []
    finally:
        _restore_owner_write(home)


@posix_only
@skip_as_root
def test_no_serve_miss_against_a_home_without_owner_write_does_not_fetch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = _isolate_home(tmp_path, monkeypatch)
    first_url = _file_url(_origin(tmp_path))
    first = runner.invoke(_cli, ["fetch", first_url])
    assert first.exit_code == 0, first.output
    other = tmp_path / "other"
    other.mkdir()
    other_url = _file_url(_origin(other))
    sources_before = {path.name for path in (home / SOURCES).iterdir() if path.is_dir()}
    _remove_owner_write(home)
    try:
        result = runner.invoke(_cli, ["fetch", other_url])
        assert isinstance(result.exception, CLIError)
        assert list((home / STAGING).iterdir()) == []
        assert {path.name for path in (home / SOURCES).iterdir() if path.is_dir()} == sources_before
    finally:
        _restore_owner_write(home)


def _git_failure(kind: str, args: list[str]) -> GitError:
    """The error ``run_git`` raises for *kind*, with its real path-bearing message."""
    command = " ".join(args)
    if kind == "timeout":
        return GitTimeoutError(f"git {command} exceeded 900s and was terminated")
    if kind == "too-large":
        return GitOutputTooLargeError(f"git {command} produced more than 1 bytes on stdout")
    if kind == "unavailable":
        return GitUnavailableError(f"could not run git: [Errno 2] No such file: {args[-1]!r}")
    return GitCommandError(args, 128, f"fatal: cannot mkdir {args[-1]}")


@posix_only
def test_git_failures_during_acquisition_are_distinct_path_free_cli_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = _isolate_home(tmp_path, monkeypatch)
    url = _file_url(_origin(tmp_path))
    real_run = acquire_module._run
    messages: dict[str, str] = {}
    for kind in ("timeout", "too-large", "unavailable", "command"):

        async def fail_init(
            args: list[str],
            *,
            cwd: Path | None = None,
            git_dir: Path | None = None,
            timeout_s: float | None = None,
            pass_fds: tuple[int, ...] = (),
            kind: str = kind,
        ) -> bytes:
            if args[0] == "init":
                raise _git_failure(kind, args)
            return await real_run(
                args, cwd=cwd, git_dir=git_dir, timeout_s=timeout_s, pass_fds=pass_fds
            )

        monkeypatch.setattr(acquire_module, "_run", fail_init)
        result = runner.invoke(_cli, ["fetch", url])
        assert isinstance(result.exception, CLIError), (kind, result.exception)
        assert isinstance(result.exception.__cause__, GitError)
        message = str(result.exception)
        assert str(tmp_path) not in message
        assert str(tmp_path.resolve()) not in message
        assert "repository.git" not in message
        assert list((home / STAGING).iterdir()) == []
        assert list((home / SOURCES).iterdir()) == []
        messages[kind] = message
    assert len(set(messages.values())) == len(messages)
    assert "900" in messages["timeout"]


@posix_only
def test_pin_html_offers_only_source_under_the_forced_profile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pin never offers HTML preview, so it cannot 404 on a relative reference (mb-g5je)."""
    _isolate_home(tmp_path, monkeypatch)
    origin = _origin(tmp_path)
    work = tmp_path / "work"
    (work / "page.html").write_text('<img src="logo.png"><a href="b.html">b</a>\n')
    _git(work, "add", "page.html")
    _git(work, "commit", "-qm", "page")
    _git(work, "push", "-q", str(origin), "HEAD:topic")
    result = runner.invoke(_cli, ["show", "page.html", "-C", _file_url(origin)])
    assert result.exit_code == 0, result.output
    assert "kind: html" in result.output
    assert "views: source (default)" in result.output
    assert "preview" not in result.output


def test_cli_storage_overrides_are_exact_and_scoped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.home import application_cache, configuration_directory

    observed: list[tuple[Path, Path]] = []

    def inspect(*args: object, **kwargs: object) -> None:
        observed.append((application_cache(), configuration_directory()))

    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "environment-cache"))
    monkeypatch.setenv("METABROWSER_CONFIG_DIR", str(tmp_path / "environment-config"))
    monkeypatch.setattr("metabrowser.cli.acquire_cli.run_no_serve", inspect)
    result = runner.invoke(
        _cli,
        [
            "fetch",
            "file:///unused.git",
            "--cache-dir",
            str(tmp_path / "flag-cache"),
            "--config-dir",
            str(tmp_path / "flag-config"),
        ],
    )
    assert result.exit_code == 0, result.output
    assert observed == [(tmp_path / "flag-cache", tmp_path / "flag-config")]
    assert application_cache() == tmp_path / "environment-cache"
    assert configuration_directory() == tmp_path / "environment-config"
    assert not (tmp_path / "flag-cache").exists()
    assert not (tmp_path / "flag-config").exists()
