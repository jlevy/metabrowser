"""Golden CLI transcripts for interrupted, failed, and refused file:// acquisition.

These sessions complete ``tests/test_cli_cache_acquire_golden.py``, whose module
description says why they run in-process and what a transcript labels. Apart from the
interruptions below, the floor and the clock are the only behavior replaced:
``require_acquisition_git`` admits the installed Git, and the below-floor session
replaces ``detect_git_version`` instead so the production gate itself refuses. The other
substitutions only observe: a guard fails the test if a cache hit runs Git.

An interruption is a real process death. A child interpreter runs the same CLI with the
production ``publish_entry`` wrapped to SIGKILL the child at a chosen publication, so
no cleanup runs and the next command finds exactly what a crash leaves on disk. The
transcript then inspects that state through ``/api/cache/*`` and shows the next
acquisition recovering from it. Those two sessions also show records a killed child
wrote with the real clock, and those times read ``<TIME>``.
"""

from __future__ import annotations

import errno
import os
import signal
import stat
import subprocess
import sys
import textwrap
from collections.abc import Sequence
from pathlib import Path
from typing import Final

import pytest

from metabrowser.cache import acquire as acquire_module
from metabrowser.cache import layout as layout_module
from metabrowser.cache.urls import GitSource, classify_root_argument
from metabrowser.git import process as git_process
from metabrowser.home import configuration_directory
from tests.cache_home_fixture import FixtureSource, rewrite_as_f01, rewrite_as_f02
from tests.golden_harness import (
    block,
    check_golden,
    file_url,
    origin_identity,
    pinned_git,
    pinned_git_env,
    strip_logs,
)
from tests.required_tools import needs_git
from tests.test_cache_acquire import _remove_owner_write, _restore_owner_write
from tests.test_cli_cache_acquire_golden import (
    ORIGIN_REVISION,
    Session,
    named_origin,
    open_session,
)

posix_only = pytest.mark.skipif(os.name != "posix", reason="owner-only cache is POSIX-only")
skip_as_root = pytest.mark.skipif(
    os.geteuid() == 0, reason="root is never denied by modes, so a denial cannot be staged"
)

pytestmark = [
    posix_only,
    needs_git,
]

CHILD_TIMEOUT: Final = 50
# A Git release below the acquisition floor.
BELOW_FLOOR_GIT: Final = ((2, 43, 0), "git version 2.43.0")

# The child is the production CLI with three substitutions: the acquisition floor admits
# the installed Git and the clock a clone reads its elapsed time from stands still, as
# in every in-process acquisition golden, and the publication after the first
# ``survive`` ones kills the process before its rename can commit.
_KILLED_AT_PUBLICATION: Final = textwrap.dedent(
    """
    import os, signal, sys, time
    from metabrowser.cache import acquire
    from metabrowser.cli import clone_report
    from metabrowser.cli.app import run_cli
    from metabrowser.git.process import detect_git_version

    version, _raw = detect_git_version()
    acquire.require_acquisition_git = lambda: version
    clone_report._monotonic = float
    publish = acquire.publish_entry
    survive = int(sys.argv[1])
    published = 0

    def publish_entry(*args, **kwargs):
        global published
        if published == survive:
            os.kill(os.getpid(), signal.SIGKILL)
            # Publication runs on a worker thread, which on macOS can keep running
            # until the kernel tears the process down; never reach the rename.
            while True:
                time.sleep(1)
        published += 1
        return publish(*args, **kwargs)

    acquire.publish_entry = publish_entry
    run_cli(sys.argv[2:], prog_name="metab")
    """
)


def _killed_at_publication(
    session: Session, command: str, args: Sequence[str], *, survive: int
) -> None:
    """Run *args* in a child killed at the publication after *survive* others."""

    result = subprocess.run(
        [sys.executable, "-c", _KILLED_AT_PUBLICATION, str(survive), *args],
        capture_output=True,
        text=True,
        timeout=CHILD_TIMEOUT,
        check=False,
        env=pinned_git_env(),
    )
    assert result.returncode == -signal.SIGKILL, result.stderr
    session.child_ran = True
    session.blocks.append(block(command, "SIGKILL", result.stdout, strip_logs(result.stderr)))


def _snapshot(home: Path) -> list[tuple[str, int, int, int]]:
    """Every entry below *home* with its mode, size, and modification time."""

    entries: list[tuple[str, int, int, int]] = []
    for directory, names, files in os.walk(home):
        for name in [*names, *files]:
            path = Path(directory) / name
            info = path.lstat()
            entries.append(
                (
                    str(path.relative_to(home)),
                    stat.S_IMODE(info.st_mode),
                    info.st_size if path.is_file() else 0,
                    info.st_mtime_ns,
                )
            )
    return sorted(entries)


# ── Interruption ──────────────────────────────────────────────────


def test_golden_interrupted_before_store_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session, home = open_session(tmp_path, monkeypatch)
    url = file_url(named_origin(tmp_path, "a"))
    session.origin("A", url)

    session.note("A child is killed at the rename that would publish the store.")
    _killed_at_publication(session, "metab fetch <ORIGIN-A>", ["fetch", url], survive=0)
    assert len(list((home / "staging").iterdir())) == 1
    assert list((home / "repos").iterdir()) == []

    session.note("Nothing is published: one abandoned staging entry, no store, no source.")
    assert '"staging_entries": 1' in session.inspect("/api/cache/layout")
    assert '"stores": []' in session.inspect("/api/cache/stores")
    assert '"sources": []' in session.inspect("/api/cache/sources")

    session.note("The next acquisition sweeps the entry, fetches again, and publishes.")
    assert ORIGIN_REVISION in session.no_serve("A", url).stdout
    assert '"staging_entries": 0' in session.inspect("/api/cache/layout")
    assert '"reference_state": "referenced"' in session.inspect("/api/cache/stores")
    assert '"publication": "published"' in session.inspect("/api/cache/sources")
    assert list((home / "staging").iterdir()) == []

    check_golden("cli-cache-interrupt-store.txt", session.render())


def test_golden_interrupted_between_store_and_alias_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session, home = open_session(tmp_path, monkeypatch)
    url = file_url(named_origin(tmp_path, "a"))
    session.origin("A", url)

    session.note("A child publishes the store and is killed at the source alias rename.")
    _killed_at_publication(session, "metab fetch <ORIGIN-A>", ["fetch", url], survive=1)
    assert len(list((home / "repos").iterdir())) == 1
    assert list((home / "sources").iterdir()) == []

    session.note(
        "The store is published but unreferenced, and the source is not visible: "
        "the alias is the visibility commit."
    )
    assert '"staging_entries": 1' in session.inspect("/api/cache/layout")
    assert '"reference_state": "unreferenced"' in session.inspect("/api/cache/stores")
    assert '"sources": []' in session.inspect("/api/cache/sources")

    (orphan,) = list((home / "repos").iterdir())
    orphan_inode = orphan.stat().st_ino
    session.note(
        "The next acquisition fetches again, finds the same store already published, "
        "reuses it, and publishes the alias."
    )
    assert ORIGIN_REVISION in session.no_serve("A", url).stdout
    assert orphan.name == origin_identity(url).store_key
    assert orphan.stat().st_ino == orphan_inode
    layout = session.inspect("/api/cache/layout")
    assert '"staging_entries": 0' in layout
    stores = session.inspect("/api/cache/stores")
    assert '"reference_state": "unreferenced"' not in stores
    assert stores.count('"publication": "published"') == 1
    assert '"publication": "published"' in session.inspect("/api/cache/sources")

    check_golden("cli-cache-interrupt-alias.txt", session.render())


# ── Fetch failures ────────────────────────────────────────────────


def test_golden_fetch_failures_leave_other_sources_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session, home = open_session(tmp_path, monkeypatch)
    url = file_url(named_origin(tmp_path, "a"))
    session.origin("A", url)
    missing = tmp_path / "missing.git"
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "README").write_text("not a repository\n", encoding="utf-8")
    empty = tmp_path / "empty.git"
    empty.mkdir()
    pinned_git(empty, "init", "-q", "--bare", "--initial-branch=topic")
    detached_origin = named_origin(tmp_path, "detached")
    detached = detached_origin.parent / "work"
    pinned_git(detached, "checkout", "-q", "--detach")
    failures = {
        "MISSING": ("a path that does not exist", missing),
        "PLAIN": ("a directory that is not a repository", plain),
        "EMPTY": ("a repository with no commits", empty),
        "DETACHED": ("a repository whose HEAD is not a branch", detached),
    }
    for letter, (_why, path) in failures.items():
        session.origin(letter, file_url(path))

    session.note("Source A is acquired.")
    first = session.no_serve("A", url)
    snapshot = _snapshot(home / "repos")

    for letter, (why, path) in failures.items():
        session.note(f"Source {letter}, {why}, fails without publishing anything.")
        failed = session.no_serve(letter, file_url(path), exit_code=1)
        assert str(tmp_path) not in failed.stdout + failed.error
    session.note("The route mode refuses the same way and never issues the route.")
    session.run(
        "metab api /api/cache/sources -C <ORIGIN-MISSING>",
        ["api", "/api/cache/sources", "-C", file_url(missing)],
        exit_code=1,
    )

    session.note("Only A is published, its alias generation is unchanged, and staging is empty.")
    layout = session.inspect("/api/cache/layout")
    assert '"staging_entries": 0' in layout
    sources = session.inspect("/api/cache/sources")
    assert sources.count('"slug":') == 1
    assert '"generation": 1' in sources
    session.inspect("/api/cache/stores")
    assert _snapshot(home / "repos") == snapshot

    session.note("A is still a cache hit, and another spelling of A normalizes to A.")
    hit = session.no_serve("A", url)
    assert hit.stdout == first.stdout
    path_a = url.removeprefix("file://")
    folded = session.run(
        "metab fetch FILE://LocalHost<PATH-A>/",
        ["fetch", f"FILE://LocalHost{path_a}/"],
    )
    assert (folded.stdout, folded.stderr) == (hit.stdout, hit.stderr)
    assert _snapshot(home / "repos") == snapshot

    check_golden("cli-cache-fetch-failures.txt", session.render())


# ── Unsupported Git ───────────────────────────────────────────────


def _below_floor_git(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run the production floor check against a Git below the floor."""

    monkeypatch.setattr(
        "metabrowser.cache.acquire.require_acquisition_git", git_process.require_acquisition_git
    )
    monkeypatch.setattr(git_process, "detect_git_version", lambda: BELOW_FLOOR_GIT)


def test_golden_below_floor_git_refuses_a_miss_and_still_reuses_a_hit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session, home = open_session(tmp_path, monkeypatch)
    url_a = file_url(named_origin(tmp_path, "a"))
    url_b = file_url(named_origin(tmp_path, "b"))
    session.origin("A", url_a)
    session.origin("B", url_b)
    installed = git_process.detect_git_version()[0]
    assert installed is not None

    _below_floor_git(monkeypatch)
    session.note(
        "Git 2.43.0 is below the acquisition floor. The first acquisition is refused "
        "and the application home is not created."
    )
    refused = session.no_serve("A", url_a, exit_code=1)
    assert "unsupported Git version (git version 2.43.0)" in refused.stderr
    assert not home.exists()
    session.run(
        "metab api /api/cache/layout -C <ORIGIN-A>",
        ["api", "/api/cache/layout", "-C", url_a],
        exit_code=1,
    )
    assert not home.exists()
    assert '"home": "absent"' in session.inspect("/api/cache/layout")
    assert not home.exists()

    session.note("An empty directory named as the home is left empty.")
    home.mkdir(mode=0o700)
    session.no_serve("A", url_a, exit_code=1)
    assert list(home.iterdir()) == []

    session.note("With a Git at or above the floor, A is acquired.")
    monkeypatch.setattr("metabrowser.cache.acquire.require_acquisition_git", lambda: installed)
    acquired = session.no_serve("A", url_a)

    _below_floor_git(monkeypatch)
    origin_a = Path(url_a.removeprefix("file://"))
    origin_a.rename(origin_a.with_name("moved.git"))

    async def no_git(*_args: object, **_kwargs: object) -> bytes:
        raise AssertionError("a cache hit runs no Git")

    monkeypatch.setattr(acquire_module, "_run", no_git)
    session.note(
        "Below the floor again, with origin A moved away, A is reused without Git, and a "
        "new source B is refused without changing the home."
    )
    assert session.no_serve("A", url_a).stdout == acquired.stdout
    before = _snapshot(home)
    session.no_serve("B", url_b, exit_code=1)
    assert _snapshot(home) == before
    sources = session.inspect("/api/cache/sources")
    assert sources.count('"slug":') == 1

    check_golden("cli-cache-unsupported-git.txt", session.render())


# ── Repair guidance ───────────────────────────────────────────────


def test_golden_refusals_name_their_repair(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    session, home = open_session(tmp_path, monkeypatch)
    url_a = file_url(named_origin(tmp_path, "a"))
    url_b = file_url(named_origin(tmp_path, "b"))
    session.origin("A", url_a)
    session.origin("B", url_b)

    session.note("METABROWSER_CACHE_DIR must name an absolute path; nothing is created otherwise.")
    for value in ("", "relative/home"):
        monkeypatch.setenv("METABROWSER_CACHE_DIR", value)
        session.run(
            f"METABROWSER_CACHE_DIR={value} metab fetch <ORIGIN-A>",
            ["fetch", url_a],
            exit_code=1,
        )
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    assert not home.exists()
    assert not (Path.cwd() / "relative").exists()

    session.note("A is acquired into a private home.")
    acquired = session.no_serve("A", url_a)

    session.note(
        "A home other users can read refuses both a cache hit and a new acquisition, "
        "says how to fix it, and is not changed."
    )
    home.chmod(0o755)
    before = _snapshot(home)
    assert "Run chmod 700 on it" in session.no_serve("A", url_a, exit_code=1).stderr
    assert "Run chmod 700 on it" in session.no_serve("B", url_b, exit_code=1).stderr
    assert _snapshot(home) == before
    session.note("After chmod 700, A is reused and B is acquired.")
    home.chmod(0o700)
    assert session.no_serve("A", url_a).stdout == acquired.stdout
    session.no_serve("B", url_b)

    session.note(
        "A broken config names the file and how to recreate it without changing the cache."
    )
    config = configuration_directory() / "config.yml"
    session.labels.add(str(config.parent), "<CONFIG>")
    broken = b"softschema: [\n"
    config.write_bytes(broken)
    before = _snapshot(home)
    refused = session.no_serve("A", url_a, exit_code=1)
    assert str(config) in refused.stderr
    assert "Move this config file aside or remove it" in refused.stderr
    assert "restart Metabrowser" in refused.stderr
    assert "Traceback" not in refused.stderr
    assert config.read_bytes() == broken
    assert _snapshot(home) == before

    config.rename(config.with_name("config.yml.saved"))
    session.note(
        "A full configuration disk names the file and leaves the cached repository intact."
    )

    def no_space(
        home: Path,
        relative_path: str,
        data: bytes,
        *,
        replace: bool = True,
        lock_temporaries: bool = True,
    ) -> None:
        assert (
            home == config.parent
            and relative_path == config.name
            and not replace
            and not lock_temporaries
        )
        raise OSError(errno.ENOSPC, "fixture detail that must not reach the console")

    before = _snapshot(home)
    with monkeypatch.context() as writing:
        writing.setattr(layout_module, "write_private_file_atomic", no_space)
        refused = session.no_serve("A", url_a, exit_code=1)
    assert str(config) in refused.stderr
    assert "Could not create configuration" in refused.stderr
    assert "writable and has free space" in refused.stderr
    assert "fixture detail" not in refused.stderr
    assert "remove it" not in refused.stderr and "Traceback" not in refused.stderr
    assert not config.exists()
    assert _snapshot(home) == before

    session.note("The next start recreates the config and reuses the cached repository.")
    assert session.no_serve("A", url_a).stdout == acquired.stdout
    fresh = config.read_bytes()
    assert b"contract: metabrowser.config:ApplicationConfig/v1" in fresh
    assert config.with_name("config.yml.saved").read_bytes() == broken

    session.note(
        "A valid config from a newer format instead asks for an upgrade and stays unchanged."
    )
    config.write_bytes(
        fresh.replace(b"format: f01", b"format: f02", 1).replace(
            b"ApplicationConfig/v1", b"ApplicationConfig/v2", 1
        )
    )
    before = _snapshot(home)
    newer = config.read_bytes()
    refused = session.no_serve("A", url_a, exit_code=1)
    assert "Upgrade Metabrowser" in refused.stderr
    assert "remove it" not in refused.stderr
    assert config.read_bytes() == newer
    assert _snapshot(home) == before
    config.write_bytes(fresh)

    session.note("A home written by a newer release is refused before anything is written.")
    layout = home / "layout.yml"
    layout.write_text(
        layout.read_text(encoding="utf-8").replace("format: f04", "format: f05", 1),
        encoding="utf-8",
    )
    before = _snapshot(home)
    refused = session.no_serve("A", url_a, exit_code=1)
    assert "Upgrade Metabrowser" in refused.stderr
    assert _snapshot(home) == before

    session.note("Another METABROWSER_CACHE_DIR, as the message suggests, acquires independently.")
    other = tmp_path / "other-home"
    session.homes[other] = "<OTHER-HOME>"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(other))
    session.no_serve("A", url_a)
    assert _snapshot(home) == before

    check_golden("cli-cache-repair-guidance.txt", session.render())


def test_golden_a_cache_an_earlier_release_wrote_is_migrated_by_its_first_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session, home = open_session(tmp_path, monkeypatch)
    url = file_url(named_origin(tmp_path, "a"))
    session.origin("A", url)

    session.note("A repository is cloned, and its store is named for it.")
    acquired = session.no_serve("A", url)
    (store,) = list((home / "repos").iterdir())
    inode = store.stat().st_ino
    session.inspect("/api/cache/stores")

    session.note(
        "The cache is rewritten as the first release left it: the store is named by "
        "the whole digest of its identity, and the layout says f01."
    )
    rewrite_as_f01(home)
    (legacy,) = list((home / "repository-stores").iterdir())
    assert legacy.name != store.name and len(legacy.name) == 64

    session.note("A read answers that the home awaits its migration, and changes nothing.")
    before = _snapshot(home)
    session.inspect("/api/cache/layout")
    session.inspect("/api/cache/stores", exit_code=1)
    assert _snapshot(home) == before

    session.note(
        "The first open of a repository migrates the home, renames the store where it stands, "
        "and reuses it: nothing is fetched."
    )
    assert session.no_serve("A", url).stdout == acquired.stdout
    (migrated,) = list((home / "repos").iterdir())
    assert migrated.name == store.name and migrated.stat().st_ino == inode
    session.inspect("/api/cache/layout")
    session.inspect("/api/cache/stores")

    check_golden("cli-cache-migrated.txt", session.render())


def test_golden_a_cache_the_previous_layout_wrote_is_renamed_by_its_first_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session, home = open_session(tmp_path, monkeypatch)
    url = file_url(named_origin(tmp_path, "a"))
    session.origin("A", url)

    session.note("A repository is cloned, and its store is named for it.")
    acquired = session.no_serve("A", url)
    (store,) = list((home / "repos").iterdir())
    inode = store.stat().st_ino
    session.inspect("/api/cache/stores")

    session.note(
        "The cache is rewritten as the previous layout left it: the store is named by its "
        "repository's words joined by two dashes and 16 hexadecimal digits of its identity, "
        "and the layout says f02."
    )
    identity = origin_identity(url)
    classified = classify_root_argument(url)
    assert isinstance(classified, GitSource)
    fixture = FixtureSource(classified.transport, classified.normalized).store()
    assert fixture.id == identity.store_id
    rewrite_as_f02(home, [fixture])
    (previous,) = list((home / "repository-stores").iterdir())
    assert previous.name != store.name and "--" in previous.name

    session.note("A read answers that the home awaits its migration, and changes nothing.")
    before = _snapshot(home)
    session.inspect("/api/cache/layout")
    session.inspect("/api/cache/stores", exit_code=1)
    assert _snapshot(home) == before

    session.note(
        "The first open of a repository renames the store where it stands, to its current key, "
        "and reuses it: nothing is fetched."
    )
    assert session.no_serve("A", url).stdout == acquired.stdout
    (migrated,) = list((home / "repos").iterdir())
    assert migrated.name == store.name and migrated.stat().st_ino == inode
    session.inspect("/api/cache/layout")
    session.inspect("/api/cache/stores")

    check_golden("cli-cache-migrated-f02.txt", session.render())


@skip_as_root
def test_golden_a_home_without_owner_write_refuses_a_miss_and_reuses_a_hit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session, home = open_session(tmp_path, monkeypatch)
    url_a = file_url(named_origin(tmp_path, "a"))
    url_b = file_url(named_origin(tmp_path, "b"))
    session.origin("A", url_a)
    session.origin("B", url_b)

    session.note("A is acquired, then the owner's write permission is removed from the home.")
    acquired = session.no_serve("A", url_a)
    _remove_owner_write(home)
    try:
        before = _snapshot(home)
        session.note("A is reused. A new source B is refused, and nothing in the home changes.")
        assert session.no_serve("A", url_a).stdout == acquired.stdout
        refused = session.no_serve("B", url_b, exit_code=1)
        assert str(tmp_path) not in refused.stdout + refused.error
        assert _snapshot(home) == before
    finally:
        _restore_owner_write(home)

    session.note("With owner write restored, B is acquired.")
    session.no_serve("B", url_b)

    check_golden("cli-cache-readonly-miss.txt", session.render())
