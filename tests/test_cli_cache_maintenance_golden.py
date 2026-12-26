"""Golden CLI sessions for cache cleanup and then reopening remembered targets.

The transcripts pin the cleanup outcome, row identity and ordering. Allocation and
contents are checked separately against the actual filesystem. The one local origin
uses the same deterministic Git fixture as the acquisition transcripts, so each reopen
can prove that it fetched the same revision again.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, tzinfo
from pathlib import Path
from typing import Any, Final
from unittest.mock import patch

import pytest

from metabrowser import recent_targets
from metabrowser.cache.atomic import write_record_atomic
from metabrowser.cache.layout import open_cache, retain_cache_for_read
from metabrowser.cache.maintenance_tree import CacheTree
from metabrowser.cache.paths import (
    legacy_pulls_catalog,
    source_directory,
    source_pulls_catalog,
    source_record,
    store_directory,
)
from metabrowser.cache.records import REPOSITORY_SOURCE_STATE_CONTRACT_ID, RepositorySourceState
from metabrowser.home import (
    configuration_directory,
    ensure_home,
    ensure_private_directory,
    write_private_file_atomic,
)
from metabrowser.plugin_api import plugin_cache_directory
from metabrowser.storage_lease import cache_use_scope
from tests.cache_home_fixture import (
    CLICK,
    FLASK_HTTPS,
    FLASK_REVISION,
    FLASK_SSH,
    FLASK_STORE,
    JINJA,
    MARKUPSAFE,
    ORPHAN_STORE,
    WERKZEUG,
    _stage_and_publish_source,
    build_overlay_home,
    build_populated_home,
)
from tests.golden_harness import (
    block,
    check_golden,
    file_url,
    normalize_console,
    origin_identity,
    run_metab,
    stable_console,
)
from tests.held_port import listener_on
from tests.provider_store_support import ANOTHER_FORMAT, catalog_of_format, snapshot
from tests.required_tools import needs_git
from tests.test_cli_cache_acquire_golden import ORIGIN_REVISION, Session, named_origin, open_session

pytestmark = [
    pytest.mark.skipif(os.name != "posix", reason="owner-only cache is POSIX-only"),
    needs_git,
]

CACHE_USE_LOCK: Final = "locks/use.lock"
REPOSITORY_PORT: Final = 8475
POSIX_BLOCK_BYTES: Final = 512
LARGE_PAYLOAD: Final = b"x" * 65_536
RECENT_OPENED_AT: Final = "2026-10-01T12:00:00Z"
AGE_NOW: Final = datetime(2026, 10, 18, 12, tzinfo=UTC)
AGE_BOUNDARY: Final = "2026-09-18T12:00:00Z"


class _AgeClock(datetime):
    @classmethod
    def now(cls, tz: tzinfo | None = None) -> datetime:  # pyright: ignore[reportIncompatibleMethodOverride]
        return AGE_NOW


def _snapshot(root: Path) -> dict[Path, tuple[int, int, bytes | None]]:
    """Names, inode, mode and regular-file bytes, with no access-time comparisons."""

    return {
        path.relative_to(root): (
            path.stat().st_ino,
            path.stat().st_mode,
            path.read_bytes() if path.is_file() else None,
        )
        for path in [root, *root.rglob("*")]
    }


def _sizes(path: Path) -> tuple[int, int]:
    files = [child.stat() for child in path.rglob("*") if child.is_file()]
    return sum(info.st_size for info in files), sum(
        info.st_blocks for info in files
    ) * POSIX_BLOCK_BYTES


def _rows(rows: list[dict[str, Any]]) -> list[tuple[str, str]]:
    return [(row["kind"], row["key"]) for row in rows]


def _cache(session: Session, *args: str, exit_code: int = 0) -> dict[str, Any]:
    """Run one real command and compact its repeated rows and filesystem-sized fields."""

    command = "metab " + " ".join((*args, "--json"))
    result = run_metab([*args, "--json"])
    assert result.exit_code == exit_code, f"{command}: {result.stdout}{result.stderr}"
    if not result.stdout:
        session.blocks.append(block(command, result.exit_code, result.stdout, result.stderr))
        return {}
    report: dict[str, Any] = json.loads(result.stdout)
    assert Path(report["cache_root"]).resolve() == (session.tmp_path / "home").resolve()
    printout = [
        f"{report['status']}, {report['admission']}, layout {report['layout']}, "
        f"incomplete={report['incomplete']}"
    ]
    if args[:2] == ("cache", "list"):
        # Allocation can vary between filesystems and changes the CLI's ordering.
        # Assert the actual order before printing the same rows by name in the golden.
        rows = report["entries"]
        measured = [row["allocated_bytes"] for row in rows if row["allocated_bytes"] is not None]
        assert [row["allocated_bytes"] for row in rows] == sorted(measured, reverse=True) + [
            None
        ] * (len(rows) - len(measured))
        printout.extend(
            f"{row['kind']} {row['key']} [{row['health']}, {row['attachment']}]"
            for row in sorted(rows, key=lambda row: (row["kind"], row["key"]))
        )
    else:
        for key in ("selected", "removed", "remaining", "excluded"):
            if key in report:
                order = ", ".join(f"{kind} {key}" for kind, key in sorted(_rows(report[key])))
                if key == "excluded" and not order:
                    continue
                printout.append(f"{key}: {order or '(empty)'}")
    if pending := report["pending_cleanup"]["entries"]:
        printout.append("pending: " + ", ".join(f"{kind} {key}" for kind, key in _rows(pending)))
    if error := report.get("error"):
        printout.append(f"error: {error}")
    session.blocks.append(
        block(command, result.exit_code, "\n".join(printout) + "\n", result.stderr)
    )
    return report


def _finish(session: Session) -> str:
    return normalize_console(session.labels.apply("".join(session.blocks)), session.tmp_path)


def _reopen(session: Session, url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Use the app's normal serving flags, stopping just before the listener runs."""

    flags = ["--no-open", "--exit-on-eof", "--host", "127.0.0.1", "--port", str(REPOSITORY_PORT)]
    with (
        patch("metabrowser.cli.serve._QuietForceExitServer"),
        patch(
            "metabrowser.cli.serve.listen_on_available_local_port",
            return_value=listener_on(REPOSITORY_PORT),
        ),
        patch("metabrowser.cli.stdin_lifeline.stop_when_stdin_closes"),
        patch("metabrowser.cli.git_pin_cli.stop_on_interrupt"),
        monkeypatch.context() as scoped,
    ):
        scoped.setenv(recent_targets.RECORD_ENV, "0")
        result = run_metab(["serve", url, *flags])
    assert result.exit_code == 0, result.stdout + result.stderr
    serving, revision, *_ = result.stdout.splitlines(keepends=True)
    assert serving.startswith(f"Serving {url} at http://127.0.0.1:{REPOSITORY_PORT}/view/")
    assert ORIGIN_REVISION in revision
    assert result.stderr == (
        f"cloning {url} into {session.tmp_path / 'home'}\n"
        f"cloned {url} in 0.0 s; starting the server\n"
    )
    session.blocks.append(
        block(
            "metab serve " + " ".join((url, *flags)),
            result.exit_code,
            serving + revision,
            result.stderr,
        )
    )


def test_cleanup_keeps_recent_targets_and_reopens_a_cleared_mirror(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session, home = open_session(tmp_path, monkeypatch)
    stable_console(monkeypatch)
    monkeypatch.setenv(recent_targets.RECORD_ENV, "1")
    monkeypatch.setattr(recent_targets, "now", lambda: RECENT_OPENED_AT)
    origin = named_origin(tmp_path, "a")
    url = file_url(origin)
    identity = origin_identity(url)
    session.origin("A", url)
    session.labels.add(str(home), "<HOME>")
    session.labels.add(str(home.resolve()), "<HOME>")
    session.labels.add(str(session.root.resolve()), "<ROOT>/root")

    session.note("Remember an existing folder and the URL of an acquired repository.")
    session.no_serve("A", url)
    session.run("metab recent add <ROOT>/root", ["recent", "add", str(session.root)])
    session.run("metab recent add <ORIGIN-A>", ["recent", "add", url])
    recent = session.run("metab recent list --json", ["recent", "list", "--json"]).stdout
    remembered = json.loads(recent)["targets"]
    assert [target["root"] for target in remembered] == [url, str(session.root.resolve())]
    remembered_url: str = remembered[0]["root"]

    session.note("Preview a duplicate store selector without changing the cache.")
    before = _snapshot(home)
    preview = _cache(
        session, "cache", "clean", "--store", identity.store_key, "--store", identity.store_key
    )
    assert _rows(preview["selected"]) == [("store", identity.store_key)]
    assert _snapshot(home) == before

    session.note("Remove the store alone, leaving its source alias and both recent targets.")
    alias = home / source_record(identity.slug, "store-alias.yml")
    old_alias = alias.read_bytes()
    applied = _cache(session, "cache", "clean", "--store", identity.store_key, "--apply")
    assert _rows(applied["removed"]) == [("store", identity.store_key)]
    assert not (home / store_directory(identity.store_key)).exists()
    assert alias.read_bytes() == old_alias
    assert run_metab(["recent", "list", "--json"]).stdout == recent
    dangling = _cache(session, "cache", "list")
    assert dangling["entries"][0]["attachment"] == "dangling"

    session.note("Opening the saved URL follows normal serving and fetches the missing store.")
    _reopen(session, remembered_url, monkeypatch)
    assert alias.read_bytes() == old_alias

    with cache_use_scope():
        plugin = plugin_cache_directory("agents")
    database = plugin / "activity.sqlite3"
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("CREATE TABLE activity (message TEXT)")
        connection.execute("INSERT INTO activity VALUES ('keep until cleanup')")
    database.chmod(0o644)
    ensure_private_directory(home, "staging/acquire-abandoned")
    write_private_file_atomic(home, "staging/acquire-abandoned/data", b"abandoned\n")
    state = tmp_path / "state"
    state.mkdir(mode=0o700)
    (state / "bookmarks").write_bytes(b"durable application state\n")
    monkeypatch.setenv("METABROWSER_STATE_DIR", str(state))
    config_before = _snapshot(configuration_directory())
    state_before = _snapshot(state)
    origin_before = _snapshot(origin)
    lock = home / CACHE_USE_LOCK
    lock_identity = (lock.stat().st_dev, lock.stat().st_ino)

    session.note("Whole-cache cleanup includes abandoned staging and a plugin's SQLite database.")
    before = _snapshot(home)
    whole = _cache(session, "cache", "clean", "--all")
    assert whole["staging"]["apparent_bytes"] > 0
    assert whole["plugins"]["apparent_bytes"] == database.stat().st_size
    assert _snapshot(home) == before
    _cache(session, "cache", "clean", "--all", "--apply")
    assert not database.exists()
    assert not (home / "staging" / "acquire-abandoned").exists()
    assert not alias.exists()
    assert not (home / store_directory(identity.store_key)).exists()
    assert (lock.stat().st_dev, lock.stat().st_ino) == lock_identity
    assert _snapshot(configuration_directory()) == config_before
    assert _snapshot(state) == state_before
    assert _snapshot(origin) == origin_before
    repeated = _cache(session, "cache", "clean", "--all", "--apply")
    assert repeated["removed"] == []
    assert session.run("metab recent list --json", ["recent", "list", "--json"]).stdout == recent
    _reopen(session, remembered_url, monkeypatch)
    check_golden("cli-cache-cleanup-recent.txt", _finish(session))


@pytest.mark.macos_tier
@pytest.mark.parametrize("setting", ["METABROWSER_CONFIG_DIR", "METABROWSER_STATE_DIR"])
def test_cleanup_refuses_an_aliased_storage_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, setting: str
) -> None:
    _, home = open_session(tmp_path, monkeypatch)
    with cache_use_scope():
        open_cache(home)
    alias = home.with_name(home.name.upper())
    if not alias.exists() or not alias.samefile(home):
        pytest.skip("the file system is case-sensitive, so the cache alias cannot overlap")
    durable = ensure_private_directory(home, "plugins/durable")
    (durable / "data").write_bytes(b"durable data\n")
    before = _snapshot(home)

    monkeypatch.setenv(setting, str(alias / "plugins/durable"))
    result = run_metab(["cache", "clean", "--all", "--apply"])

    assert result.exit_code == 1
    assert "must be separate, non-overlapping paths" in result.stderr
    assert _snapshot(home) == before


def test_cleanup_thresholds_use_records_and_apply_uses_current_sizes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session, home = open_session(tmp_path, monkeypatch)
    stable_console(monkeypatch)
    monkeypatch.setattr("metabrowser.cli.cache_cli.datetime", _AgeClock)
    with cache_use_scope():
        open_cache(home)
        for source in (CLICK, FLASK_HTTPS, WERKZEUG, JINJA, MARKUPSAFE):
            _stage_and_publish_source(home, source, opened=False)
        for source, opened in ((WERKZEUG, RECENT_OPENED_AT), (JINJA, AGE_BOUNDARY)):
            write_record_atomic(
                home,
                source_record(source.slug, "state.yml"),
                RepositorySourceState(last_opened_at=opened),
                REPOSITORY_SOURCE_STATE_CONTRACT_ID,
            )
        write_private_file_atomic(home, source_record(MARKUPSAFE.slug, "source.yml"), b"unknown\n")
        for source in (CLICK, WERKZEUG, JINJA):
            write_private_file_atomic(
                home, f"{source_directory(source.slug)}/payload", LARGE_PAYLOAD
            )
        write_private_file_atomic(
            home, f"{source_directory(MARKUPSAFE.slug)}/payload", LARGE_PAYLOAD * 2
        )

    selected = source_directory(CLICK.slug)
    apparent, minimum = _sizes(home / selected)
    assert _sizes(home / source_directory(FLASK_HTTPS.slug))[1] < minimum
    session.labels.add(str(minimum), "<MINIMUM>")
    age = ("--older-than", "30d")
    space = ("--min-size", str(minimum))

    session.note("Size comes from real files. Age comes from records, with a strict cutoff.")
    initial = _snapshot(home)
    listed = _cache(session, "cache", "list")
    click = next(row for row in listed["entries"] if row["key"] == CLICK.slug)
    assert (click["apparent_bytes"], click["allocated_bytes"]) == (apparent, minimum)
    assert click["timestamp_basis"] == "created_at"
    unknown = next(row for row in listed["entries"] if row["key"] == MARKUPSAFE.slug)
    assert unknown["timestamp"] is None
    old = _cache(session, "cache", "clean", *age)
    assert {key for _, key in _rows(old["selected"])} == {CLICK.slug, FLASK_HTTPS.slug}
    assert _rows(old["excluded"]) == [("source", MARKUPSAFE.slug)]
    large = _cache(session, "cache", "clean", *space)
    assert {key for _, key in _rows(large["selected"])} >= {CLICK.slug, JINJA.slug, WERKZEUG.slug}
    both = _cache(session, "cache", "clean", *age, *space)
    assert _rows(both["selected"]) == [("source", CLICK.slug)]
    filtered = _cache(session, "cache", "list", *age, *space)
    assert _rows(filtered["entries"]) == [("source", CLICK.slug)]
    assert filtered["total"] == listed["total"]
    assert filtered["matching"]["allocated_bytes"] == minimum
    assert _snapshot(home) == initial

    session.note("Apply selects again. The large payload moved from one old source to another.")
    (home / selected / "payload").rename(home / source_directory(FLASK_HTTPS.slug) / "payload")
    assert _sizes(home / source_directory(FLASK_HTTPS.slug))[1] >= minimum
    applied = _cache(session, "cache", "clean", *age, *space, "--apply")
    assert _rows(applied["removed"]) == [("source", FLASK_HTTPS.slug)]
    assert (home / selected).is_dir()
    assert not (home / source_directory(FLASK_HTTPS.slug)).exists()
    noop = _cache(session, "cache", "clean", *age, *space, "--apply")
    assert noop["removed"] == []
    check_golden("cli-cache-cleanup-thresholds.txt", _finish(session))


def test_cleanup_audits_shared_stores_and_retries_a_detached_removal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session, home = open_session(tmp_path, monkeypatch)
    stable_console(monkeypatch)
    config = configuration_directory()

    session.note("Inspecting and previewing a missing cache leaves both directories absent.")
    empty = _cache(session, "cache", "list")
    assert empty["entries"] == []
    _cache(session, "cache", "clean", "--all")
    _cache(session, "cache", "clean", "--source", CLICK.slug, exit_code=1)
    assert not home.exists() and not config.exists()

    with cache_use_scope():
        build_populated_home(home)

    session.note("Two aliases share one store. A separate store has no alias.")
    audited = _cache(session, "cache", "list")
    stores = {row["key"]: row for row in audited["entries"] if row["kind"] == "store"}
    assert set(stores[FLASK_STORE.key]["source_slugs"]) == {FLASK_HTTPS.slug, FLASK_SSH.slug}
    assert stores[ORPHAN_STORE.key]["source_slugs"] == []
    text = run_metab(["cache", "list"])
    assert text.exit_code == 0, text.stdout + text.stderr
    row_offsets = [text.stdout.index(f"{kind} {key}  ") for kind, key in _rows(audited["entries"])]
    assert row_offsets == sorted(row_offsets)
    preview = run_metab(["cache", "clean", "--store", FLASK_STORE.key])
    assert preview.exit_code == 0, preview.stdout + preview.stderr
    assert f"  Sources: {', '.join(stores[FLASK_STORE.key]['source_slugs'])}" in preview.stdout
    session.blocks.append(
        block(
            f"metab cache clean --store {FLASK_STORE.key}",
            preview.exit_code,
            re.sub(r"\b[\d,]+ bytes allocated\b", "<SIZE> bytes allocated", preview.stdout),
            preview.stderr,
        )
    )

    session.note("An unknown selector refuses the entire apply, including the known source.")
    original = _snapshot(home)
    _cache(
        session,
        "cache",
        "clean",
        "--source",
        FLASK_HTTPS.slug,
        "--source",
        JINJA.slug,
        "--apply",
        exit_code=1,
    )
    assert _snapshot(home) == original

    session.note("Cache inventory stays available while a reader prevents apply.")
    with cache_use_scope():
        assert retain_cache_for_read(home)
        _cache(session, "cache", "list")
        _cache(session, "cache", "clean", "--source", FLASK_HTTPS.slug, "--apply", exit_code=1)
        assert _snapshot(home) == original

    session.note("A failed unlink leaves the detached source and reports it for retry.")
    source = home / source_directory(FLASK_HTTPS.slug)
    pending = home / "cleanup" / f"source.{FLASK_HTTPS.slug}"
    store = home / store_directory(FLASK_STORE.key)
    old_store = _snapshot(store)
    source_before = _snapshot(source)
    with patch.object(CacheTree, "remove_pending", side_effect=OSError("fixture unlink failed")):
        interrupted = _cache(
            session, "cache", "clean", "--source", FLASK_HTTPS.slug, "--apply", exit_code=1
        )
    assert interrupted["remaining"][0]["detached"] is True
    assert not source.exists()
    assert _snapshot(pending) == source_before
    assert _snapshot(store) == old_store
    pending_report = _cache(session, "cache", "list")
    assert _rows(pending_report["pending_cleanup"]["entries"]) == [("source", FLASK_HTTPS.slug)]

    with cache_use_scope():
        _stage_and_publish_source(home, FLASK_HTTPS, opened=False)
    republished = _snapshot(source)
    session.note("Retry clears the detached entry and keeps the republished source and store.")
    retried = _cache(session, "cache", "clean", "--source", FLASK_HTTPS.slug, "--apply")
    assert _rows(retried["removed"]) == [("source", FLASK_HTTPS.slug)]
    assert not pending.exists()
    assert _snapshot(source) == republished
    assert _snapshot(store) == old_store
    assert (home / source_record(FLASK_SSH.slug, "store-alias.yml")).is_file()
    check_golden("cli-cache-cleanup-retry.txt", _finish(session))


def test_offline_legacy_admission_requires_explicit_whole_cache_apply(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session, home = open_session(tmp_path, monkeypatch)
    stable_console(monkeypatch)
    config = configuration_directory()
    ensure_home(home)
    staged = "staging/acquire-abandoned"
    ensure_private_directory(home, staged)
    write_private_file_atomic(home, f"{staged}/payload", b"abandoned\n")
    before = _snapshot(home)
    # A repository first clone on this volume would fail the free-space check.
    monkeypatch.setenv("METABROWSER_CACHE_RESERVE_MB", "1000000000")

    session.note("Audit and preview recognize a staging-only legacy cache without changing it.")
    audited = _cache(session, "cache", "list")
    assert audited["admission"] == "legacy"
    assert audited["staging"]["apparent_bytes"] == len(b"abandoned\n")
    _cache(session, "cache", "clean", "--all")
    _cache(session, "cache", "clean", "--all", "--apply", exit_code=1)
    assert _snapshot(home) == before
    assert not config.exists()

    session.note("Explicit admission removes the legacy payload without opening a repository.")
    admitted = _cache(session, "cache", "clean", "--all", "--apply", "--admit-legacy")
    assert admitted["status"] == "applied"
    assert not (home / staged).exists()
    assert not config.exists()
    assert (home / CACHE_USE_LOCK).is_file()
    assert _cache(session, "cache", "list")["admission"] == "current"
    check_golden("cli-cache-cleanup-legacy.txt", _finish(session))


def test_removing_a_borrowing_store_unlinks_shallow_without_touching_the_lender(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session, home = open_session(tmp_path, monkeypatch)
    checkouts = tmp_path / "checkouts"
    with cache_use_scope():
        build_overlay_home(home, checkouts)
    checkout = checkouts / JINJA.slug
    shallow = checkout / ".git" / "shallow"
    shallow.write_text(f"{FLASK_REVISION}\n", encoding="ascii")
    store = home / store_directory(JINJA.store_key())
    (store / "repository.git" / "shallow").symlink_to(shallow)
    lender_before = _snapshot(checkout)

    session.note("A store's shallow link is removed with the store. The lender stays intact.")
    result = _cache(session, "cache", "clean", "--store", JINJA.store_key(), "--apply")
    assert _rows(result["removed"]) == [("store", JINJA.store_key())]
    assert not store.exists()
    assert _snapshot(checkout) == lender_before
    check_golden("cli-cache-cleanup-overlay.txt", _finish(session))


@pytest.mark.parametrize("area", ["", "sources", "repos"])
def test_finder_metadata_keeps_cleanup_inventory_complete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, area: str
) -> None:
    session, home = open_session(tmp_path, monkeypatch)
    stable_console(monkeypatch)
    with cache_use_scope():
        build_populated_home(home)
    baseline = json.loads(run_metab(["cache", "list", "--json"]).stdout)
    metadata = home / area / ".DS_Store"
    metadata.write_bytes(b"Finder window metadata\n")
    metadata.chmod(0o644)
    info = metadata.stat()
    before = _snapshot(home)

    listed = _cache(session, "cache", "list")
    assert listed["admission"] == "current"
    assert not listed["incomplete"]
    assert listed["diagnostics"] == []
    assert listed["entries"] == baseline["entries"]
    assert listed["total"] == {
        "apparent_bytes": baseline["total"]["apparent_bytes"] + info.st_size,
        "allocated_bytes": baseline["total"]["allocated_bytes"]
        + info.st_blocks * POSIX_BLOCK_BYTES,
    }
    selectors = ("--source", FLASK_HTTPS.slug, "--store", FLASK_STORE.key)
    preview = _cache(session, "cache", "clean", *selectors)
    assert preview["error"] is None
    assert set(_rows(preview["selected"])) == {
        ("source", FLASK_HTTPS.slug),
        ("store", FLASK_STORE.key),
    }
    threshold = _cache(session, "cache", "clean", "--min-size", "0")
    assert threshold["error"] is None
    assert not threshold["incomplete"]
    assert _snapshot(home) == before

    applied = _cache(session, "cache", "clean", *selectors, "--apply")
    assert applied["error"] is None
    assert set(_rows(applied["removed"])) == set(_rows(preview["selected"]))
    assert not (home / source_directory(FLASK_HTTPS.slug)).exists()
    assert not (home / store_directory(FLASK_STORE.key)).exists()
    assert (metadata.stat().st_ino, metadata.stat().st_mode, metadata.read_bytes()) == before[
        metadata.relative_to(home)
    ]
    cleared = _cache(session, "cache", "clean", "--all", "--apply")
    assert cleared["error"] is None
    assert not cleared["incomplete"]
    assert metadata.exists() == (area == "")
    assert _cache(session, "cache", "list")["total"] == {
        "apparent_bytes": info.st_size if area == "" else 0,
        "allocated_bytes": info.st_blocks * POSIX_BLOCK_BYTES if area == "" else 0,
    }
    check_golden("cli-cache-cleanup-finder.txt", _finish(session))


def _plant_catalog(home: Path, relative: str, variant: str) -> Path:
    """A private catalog at *relative* below *home* that this release does not read."""

    ensure_private_directory(home, relative.rpartition("/")[0])
    catalog = home / relative
    with closing(sqlite3.connect(catalog)) as db, db:
        if variant == "future":
            db.execute("PRAGMA user_version = 99")
        else:
            db.execute("CREATE TABLE t(x)")
    if variant == "unknown":
        data = bytearray(catalog.read_bytes())
        data[18:20] = b"\x03\x03"
        catalog.write_bytes(data)
    catalog.chmod(0o600)
    return catalog


def _source_row(report: dict[str, Any], slug: str) -> dict[str, Any]:
    return next(
        entry for entry in report["entries"] if entry["kind"] == "source" and entry["key"] == slug
    )


@pytest.mark.parametrize(
    ("variant", "expected_snippet"),
    [
        ("future", "catalog schema 99"),
        ("unknown", "unsupported SQLite journal format"),
    ],
)
def test_cache_list_reports_incompatible_pull_catalog_without_blocking_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, variant: str, expected_snippet: str
) -> None:
    _, home = open_session(tmp_path, monkeypatch)
    stable_console(monkeypatch)
    with cache_use_scope():
        build_populated_home(home)
    slug = FLASK_HTTPS.slug
    catalog = _plant_catalog(home, source_pulls_catalog(slug), variant)
    before = snapshot(catalog.parent)

    listed = run_metab(["cache", "list", "--json"])
    assert listed.exit_code == 0, listed.stderr
    report = json.loads(listed.stdout)
    assert report["incomplete"] is False
    row = _source_row(report, slug)
    assert row["health"] == "damaged"
    # The diagnostic names the file it is about, below the source.
    (named,) = (
        diagnostic
        for diagnostic in row["diagnostics"]
        if home / source_directory(slug) / diagnostic.partition(": ")[0] == catalog
    )
    assert expected_snippet in named
    assert any(
        slug in diagnostic and expected_snippet in diagnostic
        for diagnostic in report["diagnostics"]
    )
    assert snapshot(catalog.parent) == before

    cleaned = run_metab(["cache", "clean", "--source", slug, "--apply", "--json"])
    assert cleaned.exit_code == 0, cleaned.stderr
    clean_report = json.loads(cleaned.stdout)
    assert clean_report["status"] == "applied"
    assert _rows(clean_report["removed"]) == [("source", slug)]
    assert not (home / source_directory(slug)).exists()


@pytest.mark.parametrize("variant", ["future", "unknown"])
@pytest.mark.parametrize("owner", ["an earlier release", "another format"])
def test_cache_list_does_not_report_or_touch_a_store_this_build_does_not_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, variant: str, owner: str
) -> None:
    """Another version's data is measured with its source and is no finding of this build's.

    Removing the source still removes it: the source is the reader's to remove whole.
    """

    _, home = open_session(tmp_path, monkeypatch)
    stable_console(monkeypatch)
    with cache_use_scope():
        build_populated_home(home)
    slug = FLASK_HTTPS.slug
    healthy = _source_row(json.loads(run_metab(["cache", "list", "--json"]).stdout), slug)
    relative = (
        legacy_pulls_catalog(slug)
        if owner == "an earlier release"
        else catalog_of_format(slug, ANOTHER_FORMAT)
    )
    catalog = _plant_catalog(home, relative, variant)
    before = snapshot(catalog.parent)

    listed = run_metab(["cache", "list", "--json"])
    assert listed.exit_code == 0, listed.stderr
    report = json.loads(listed.stdout)
    row = _source_row(report, slug)
    assert (row["health"], row["diagnostics"]) == (healthy["health"], healthy["diagnostics"])
    assert row["apparent_bytes"] == healthy["apparent_bytes"] + catalog.stat().st_size
    assert not any(slug in diagnostic for diagnostic in report["diagnostics"])
    assert snapshot(catalog.parent) == before

    cleaned = run_metab(["cache", "clean", "--source", slug, "--apply", "--json"])
    assert cleaned.exit_code == 0, cleaned.stderr
    assert _rows(json.loads(cleaned.stdout)["removed"]) == [("source", slug)]
    assert not (home / source_directory(slug)).exists()
