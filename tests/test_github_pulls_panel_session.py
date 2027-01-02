"""The Pulls panel session runs production browser code on what a server answers.

``tests/dom/github-pulls-panel-session.js`` drives the GitHub plugin's
``builtin_plugins/github/pulls-panel.js`` -- what the panel shows, its filters, its windows
of rows, Load more, each way a refresh can end, polling only while shown, and walking the
rows with a held key -- through a scripted conversation, and
``tests/golden/cli-ui-github-pulls-panel.tryscript.md`` pins its transcript. So that the
conversation is the real server's and not envelopes a test wrote by hand, its responses come
from the lifecycle, cached-window, and changed-prefix recordings in
``tests/fixtures/github-pulls-*-responses.json``: what the in-process application
answered while it served ``tests/github_pull_fixture.py``'s stand-in, with a fake ``gh``
replaying full-size pages built on a scrubbed real item. The first test here replays that
story and fails when the recording no longer matches.

The clock is fixed, so fetch times are literal. Entity tags are the session's own, since the
server's are scoped to the build; which answers share one is kept. Every list answer carries
its window of rows, and the story reads one list many times, so the recording holds each
distinct window once: an answer whose rows an earlier answer carried names that answer,
``{"same_as": "current"}``, and the session reads it back as those rows. A row is one line of
JSON in a string, so a full page is a hundred lines to review. ``make golden-update`` rewrites
the recording and then the transcript.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import sqlite3
import threading
import time
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import timedelta
from itertools import count
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from metabrowser import server
from metabrowser.builtin_plugins.github import gh, pull_list, pull_list_refresh, pulls
from metabrowser.builtin_plugins.github.gh_lists import utc_stamp
from metabrowser.builtin_plugins.github.pull_catalog import CATALOG_PROJECTION
from metabrowser.builtin_plugins.github.pull_list import (
    ListedRepository,
    read_list_refresh,
    write_list_refresh,
)
from metabrowser.builtin_plugins.github.pull_record import PullRefreshStamp
from metabrowser.builtin_plugins.github.served_pull import ServedPulls
from metabrowser.cache.acquire import acquire_source
from metabrowser.cache.paths import source_pulls_catalog
from metabrowser.cache.repository_store import open_revision
from metabrowser.cache.served_mirror import StoreMirror
from metabrowser.cache.urls import GitSource, RepositorySelection
from metabrowser.git import repo as git_repo
from metabrowser.mirror_refresh import serve_mirror
from metabrowser.server import app
from metabrowser.source import reset_source_session, serve_subject_opener
from metabrowser.source_routes import PIN_HEADER
from tests.github_pull_fixture import (
    ANOTHER_READER,
    CANONICAL,
    DEFAULT_BRANCH,
    FETCHED_AT,
    Origin,
    catalog_entries,
    generated_item,
    install_fake_gh,
    list_page,
    logged_gh_calls,
    scenario,
    seed_catalog,
)
from tests.golden_harness import JSON_BODY, check_recording, read_recording, run_session
from tests.loop_gate import held_until
from tests.required_tools import needs_git
from tests.test_cache_acquire import _allow_installed_git

RECORDING = "github-pulls-panel-responses.json"
FAILURES_RECORDING = "github-pulls-failures-responses.json"
WINDOW_RECORDING = "github-pulls-catalog-window-responses.json"
PREFIX_RECORDING = "github-pulls-catalog-prefix-responses.json"
TRANSCRIPT = "cli-ui-github-pulls-panel.tryscript.md"
_PULLS = "/api/plugin/github/pulls"
_REFRESH = "/api/plugin/github/pulls-refresh"
_STATUSES = "/api/plugin/github/pull-statuses"
pytestmark = [
    needs_git,
    pytest.mark.skipif(os.name != "posix", reason="the fake gh is a POSIX script"),
]


def _answer(response: Any) -> dict[str, Any]:
    """One response as the panel sees it: status, entity tag, and body."""

    body = None if response.status_code == 304 else response.json()
    return {"status": response.status_code, "etag": response.headers.get("etag"), "body": body}


def _session_tags(recorded: dict[str, Any]) -> dict[str, Any]:
    """Alias opaque build tags and catalog generations, preserving every equality relation."""

    own: dict[str, str] = {}
    generations: dict[str, str] = {}
    for answer in recorded.values():
        body = answer["body"]
        envelopes = [body]
        if isinstance(body, dict) and isinstance(body.get("pulls"), dict):
            envelopes.append(body["pulls"])
        for envelope in envelopes:
            if isinstance(envelope, dict) and isinstance(envelope.get("generation"), str):
                envelope["generation"] = generations.setdefault(
                    envelope["generation"], f"catalog-{len(generations) + 1}"
                )
        if answer["etag"] is not None:
            answer["etag"] = own.setdefault(answer["etag"], f'"pulls-{len(own) + 1}"')
    return recorded


def _stored_once(recorded: dict[str, Any]) -> dict[str, Any]:
    """*recorded* with each distinct window of rows and facets written once; see the module docstring."""

    holder: dict[str, str] = {}
    facet_holder: dict[str, str] = {}
    for name, answer in recorded.items():
        body = answer["body"]
        if not isinstance(body, dict):
            continue
        if isinstance(body.get("facets"), dict):
            fkey = json.dumps(body["facets"], sort_keys=True)
            if fkey in facet_holder:
                body["facets"] = {"same_as": facet_holder[fkey]}
            else:
                facet_holder[fkey] = name
        if not isinstance(body.get("rows"), list) or not body["rows"]:
            continue
        key = json.dumps(body["rows"])
        if key in holder:
            body["rows"] = {"same_as": holder[key]}
        else:
            holder[key] = name
            body["rows"] = [json.dumps(row, ensure_ascii=False) for row in body["rows"]]
    return recorded


def _large_items(numbers: range) -> list[dict[str, Any]]:
    return [
        {**generated_item(number), "state": "closed", "closed_at": "2026-09-17T12:00:00Z"}
        for number in numbers
    ]


def _record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, origin: Origin
) -> tuple[dict[str, Any], dict[str, list[str]]]:
    home = tmp_path / "home"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    _allow_installed_git(monkeypatch)
    monkeypatch.setattr(
        "metabrowser.cache.acquire.remote_url_for",
        lambda source: origin.url if source.normalized == CANONICAL else source.normalized,  # pyright: ignore[reportUnknownLambdaType, reportUnknownMemberType]
    )
    clock = [FETCHED_AT]
    monkeypatch.setattr(pull_list, "utc_now", lambda: clock[0])
    elapsed = count(step=300_000_000)
    monkeypatch.setattr(pull_list_refresh, "monotonic_ns", elapsed.__next__)
    monkeypatch.setattr(pulls, "utc_now", lambda: clock[0])
    online = scenario(origin)

    def answering(answers: dict[str, Any]) -> None:
        for name, value in install_fake_gh(tmp_path, answers).items():
            monkeypatch.setenv(name, value)

    answering(online)
    source = GitSource(
        transport="https",
        form="url",
        normalized=CANONICAL,
        selection=RepositorySelection(kind="folder"),
    )
    published = asyncio.run(acquire_source(source, home=home))
    provider_calls = {"source acquisition": logged_gh_calls(tmp_path)}

    async def _pin() -> Any:
        subject = await open_revision(
            home=published.home,
            store_key=published.store_key,
            commit_oid=origin["topic"],
            store_identity=published.store_id,
            ref=f"refs/remotes/origin/{DEFAULT_BRANCH}",
        )
        return subject

    # The serving lifespan owns the pin and any subjects a pin switch replaces it with.
    serve_subject_opener(_pin)
    serve_mirror(
        StoreMirror.from_published(replace(published, source=source)),
        pull_requests=ServedPulls(published),
    )
    git_repo.clear_repo_cache()
    recorded: dict[str, Any] = {}
    gate = threading.Event()
    gate.set()
    original: Callable[..., Awaitable[Any]] = pull_list_refresh.refresh_pull_list

    async def held(*args: Any, **kwargs: Any) -> Any:
        # The test thread sets it; the job is held on the loop until then.
        await held_until(gate, 30)
        return await original(*args, **kwargs)

    monkeypatch.setattr(pull_list_refresh, "refresh_pull_list", held)
    try:
        with TestClient(app) as client:

            def read(**params: str) -> dict[str, Any]:
                return _answer(
                    client.get(_PULLS, params={"state": "all", "limit": "100", **params})
                )

            def ask(**body: Any) -> dict[str, Any]:
                return _answer(client.post(_REFRESH, json=body, headers=JSON_BODY))

            def settled() -> None:
                deadline = time.monotonic() + 50
                while client.get(_PULLS, params={"limit": "0"}).json()["refreshing"]:
                    assert time.monotonic() < deadline, "the catalog job did not finish"
                    time.sleep(0.01)

            def scan_ended() -> None:
                """Wait for the scan of the open pull requests' statuses a list ask starts
                beside the list's job, so the next recorded ask finds none running: whether it
                answers ``joined`` or what the scan's schedule says is then the story's, and
                not the race of that scan's end with the test thread (mb-3n21)."""

                deadline = time.monotonic() + 50
                while client.get(_STATUSES, params={"numbers": "1"}).json()["scanning"]:
                    assert time.monotonic() < deadline, "the status scan did not finish"
                    time.sleep(0.01)

            def calls() -> list[str]:
                """What gh was asked, once the scan a list ask starts has ended: its pages are
                this step's."""

                scan_ended()
                return logged_gh_calls(tmp_path)

            repository = ListedRepository(home, published.slug, "octo", "demo")
            recorded["absent"] = read()
            recorded["landing_absent"] = read(limit="0")
            provider_calls["cold cache reads"] = calls()
            gate.clear()
            recorded["refresh_started"] = ask(state="all", target=500)
            recorded["pending"] = read()
            recorded["landing_pending"] = read(limit="0")
            gate.set()
            settled()
            recorded["current"] = read()
            provider_calls["catalog backfill"] = calls()
            recorded["more_done"] = read()
            recorded["more_window"] = read(after=str(recorded["current"]["body"]["next_after"]))
            recorded["open_current"] = read(state="open")
            recorded["closed_current"] = read(state="closed")
            tag = {"if-none-match": recorded["current"]["etag"]}
            assert (
                client.get(_PULLS, params={"state": "all", "limit": "100"}, headers=tag).status_code
                == 304
            )
            recorded["not_due"] = ask(state="all", target=500)
            assert ask(state="all", target=1000)["body"]["refresh"] == "not_due"
            assert read() == recorded["current"]
            provider_calls["cached windows, filters, scrolling and reopen"] = calls()
            recorded["pin_changed"] = _answer(
                client.get(_PULLS, params={"state": "all"}, headers={PIN_HEADER: "0" * 40})
            )
            clock[0] = FETCHED_AT + timedelta(seconds=61)
            recorded["stale"] = read()
            gate.clear()
            recorded["refresh_again"] = ask(state="all", target=500)
            recorded["stale_refreshing"] = read()
            gate.set()
            settled()
            recorded["refreshed"] = read()
            provider_calls["due metadata refresh"] = calls()
            assert read() == recorded["refreshed"]
            provider_calls["fresh cached revisit"] = calls()

            # The list probe, inside the window of that scan: an automatic ask that finds
            # GitHub's newest pull request in the catalog starts nothing and moves
            # `checked_at`, and one that finds a change starts the delta scan at once. The
            # catalog, its stamp, and the clock are then put back for the stories that follow.
            from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL

            catalog_rel = source_pulls_catalog(published.slug)
            probed_catalog = home / catalog_rel
            probe_snapshot = tmp_path / "before-probes.sqlite3"
            LOCAL_SQLITE_POOL.export_snapshot(home, catalog_rel, probe_snapshot)

            def restore_catalog(snapshot: Path) -> None:
                LOCAL_SQLITE_POOL.close_database(home, catalog_rel)
                for suffix in ("-wal", "-shm", "-journal"):
                    Path(f"{probed_catalog}{suffix}").unlink(missing_ok=True)
                probed_catalog.write_bytes(snapshot.read_bytes())
                probed_catalog.chmod(0o600)

            stamp_before = read_list_refresh(home, published.slug, "all")
            assert stamp_before is not None
            scanned_at = clock[0]
            clock[0] = scanned_at + timedelta(seconds=10)
            recorded["probe_unchanged"] = ask(state="all", target=500, background=True)
            unchanged = recorded["probe_unchanged"]["body"]
            assert (unchanged["refresh"], unchanged["pulls"]["checked_at"]) == (
                "not_due",
                utc_stamp(clock[0]),
            )
            clock[0] = scanned_at + timedelta(seconds=20)
            listed = [
                *online["api"][list_page("all")]["body"],
                *online["api"][list_page("all", 2)]["body"],
            ]
            retitled = [
                {**item, "title": "Retitled between scans", "updated_at": utc_stamp(clock[0])}
                if item["number"] == 106
                else item
                for item in listed
            ]
            answering({**online, "api": {**online["api"], **catalog_entries(retitled)}})
            recorded["probe_changed"] = ask(state="all", target=500, background=True)
            assert recorded["probe_changed"]["body"]["refresh"] == "started"
            settled()
            recorded["probe_scanned"] = read()
            recorded["probe_scanned_more"] = read(
                after=str(recorded["probe_scanned"]["body"]["next_after"]), limit="2"
            )
            assert recorded["probe_scanned"]["body"]["rows"][0]["title"] == "Retitled between scans"
            provider_calls["list probes"] = calls()
            answering(online)
            restore_catalog(probe_snapshot)
            write_list_refresh(home, published.slug, "all", stamp_before)
            clock[0] = scanned_at

            # Two refusals the real worker reaches before asking GitHub anything: a catalog a
            # newer release wrote, and one whose versions cannot be read. Each is asked for
            # through the refresh route, read back through the list route, and the catalog
            # put back as it was for the story that follows.
            catalog = probed_catalog
            saved_snapshot = tmp_path / "before-refusals.sqlite3"
            LOCAL_SQLITE_POOL.export_snapshot(home, catalog_rel, saved_snapshot)

            def newer(db: sqlite3.Connection) -> None:
                (value,) = db.execute("SELECT value FROM checkpoint").fetchone()
                declared = json.loads(value) | {"projection_version": CATALOG_PROJECTION + 1}
                db.execute("UPDATE checkpoint SET value=?", (json.dumps(declared),))
                db.commit()

            def unreadable_checkpoint(db: sqlite3.Connection) -> None:
                db.execute("ALTER TABLE checkpoint RENAME TO kept")
                db.execute("CREATE VIEW checkpoint AS SELECT id, value FROM kept")
                db.commit()

            for name, change in (("newer_cache", newer), ("unknown_cache", unreadable_checkpoint)):
                LOCAL_SQLITE_POOL.close_database(home, catalog_rel)
                with contextlib.closing(sqlite3.connect(catalog)) as db:
                    change(db)
                refused = ask(state="all", target=500, retry=True)
                assert refused["status"] == 202, refused
                settled()
                recorded[f"failed {name}"] = read()
                provider_calls[f"refused {name}"] = calls()
                restore_catalog(saved_snapshot)

            # Actual persisted failure stamps, read through the production cache-only route.
            # Worker/network classification is covered by the catalog backend's own cases.
            for name in (
                "not_logged_in",
                "gh_too_old",
                "not_found_or_private",
                "network_error",
                "gh_failed",
                "account_changed",
                "gh_missing",
                "cache_unwritable",
                "rate_limited",
            ):
                message = "the saved catalog refresh failed"
                if name in {"gh_missing", "gh_too_old", "not_logged_in"}:
                    with monkeypatch.context() as setup:
                        if name == "gh_missing":
                            setup.setattr(gh, "gh_executable", lambda: None)
                        else:
                            auth = (
                                {"stdout": '{"hosts":{}}\n', "exit": 0}
                                if name == "not_logged_in"
                                else {"stderr": "unknown flag: --json\n", "exit": 1}
                            )
                            answering({**online, "auth": auth})
                        with pytest.raises(gh.GhError) as failure:
                            asyncio.run(gh.gh_account())
                        assert failure.value.state == name
                        message = str(failure.value)
                    answering(online)
                stamp = PullRefreshStamp(
                    outcome=name,
                    message=message,
                    at=utc_stamp(clock[0]),
                    reader="gh:octo-reader",
                    reset_at="2026-09-18T00:00:00Z" if name == "rate_limited" else None,
                )
                write_list_refresh(home, published.slug, "all", stamp)
                recorded[f"failed {name}"] = read()
            recorded["rate_limit_holds"] = ask(state="all", target=500, retry=True)
            # The Refresh starts the scan, which the next recorded ask must not find running.
            scan_ended()

            # The following account story is independent of the saved network hold.
            clock[0] = FETCHED_AT + timedelta(days=2)
            items = [
                *online["api"][
                    "repos/octo/demo/pulls?state=all&sort=created&direction=desc&per_page=100&page=1"
                ]["body"],
                *online["api"][
                    "repos/octo/demo/pulls?state=all&sort=created&direction=desc&per_page=100&page=2"
                ]["body"],
            ]
            seed_catalog(repository, items, reader=ANOTHER_READER, fetched_at=utc_stamp(clock[0]))
            write_list_refresh(
                home,
                published.slug,
                "all",
                PullRefreshStamp(
                    outcome="network_error", at=utc_stamp(clock[0]), reader="gh:octo-reader"
                ),
            )
            recorded["another_reader"] = read(state="open")

            clock[0] = FETCHED_AT + timedelta(days=14)
            seed_catalog(
                repository,
                _large_items(range(6000, 5000, -1)),
                repository_id="R_large",
                fetched_at=utc_stamp(clock[0]),
                complete=False,
            )
            write_list_refresh(
                home,
                published.slug,
                "all",
                PullRefreshStamp(outcome="succeeded", at=utc_stamp(clock[0])),
            )
            for index in range(10):
                recorded[f"large_{index}"] = read(
                    state="closed", **({"after": str(6001 - index * 100)} if index else {})
                )
            # Opening a fresh partial catalog resumes durable work even after500 matching
            # rows are cached. Hold the real worker while committed cache pages progress.
            gate.clear()
            recorded["large_resume_started"] = ask(state="closed", target=500)
            # Growing only the older suffix changes progress/counts, not prefix generation.
            seed_catalog(
                repository,
                _large_items(range(6000, 0, -1)),
                repository_id="R_large",
                fetched_at=utc_stamp(clock[0]),
                complete=True,
            )
            recorded["large_progress"] = read(state="closed")
            for index in range(5, 10):
                recorded[f"large_progress_{index}"] = read(
                    state="closed", after=str(6001 - index * 100)
                )
            seed_catalog(
                repository,
                _large_items(range(6001, 0, -1)),
                repository_id="R_large",
                fetched_at=utc_stamp(clock[0] + timedelta(minutes=1)),
            )
            for index in range(10):
                recorded[f"moved_{index}"] = read(
                    state="closed", **({"after": str(6002 - index * 100)} if index else {})
                )

            gate.set()
            settled()
            # The resumed job's ask may have started a scan; it ends before the next ask.
            scan_ended()
            seed_catalog(repository, [], repository_id="R_empty", fetched_at=utc_stamp(clock[0]))
            write_list_refresh(
                home,
                published.slug,
                "all",
                PullRefreshStamp(outcome="gh_missing", at=utc_stamp(clock[0])),
            )
            recorded["open_gh_missing"] = read(state="open", limit="0")
            recorded["landing_gh_missing"] = read(limit="0")
            write_list_refresh(
                home,
                published.slug,
                "all",
                PullRefreshStamp(outcome="succeeded", at=utc_stamp(clock[0])),
            )
            gate.clear()
            recorded["empty_refresh_started"] = ask(state="all", target=500, retry=True)
            recorded["landing_empty_refreshing"] = read(limit="0")
            gate.set()
            settled()
            recorded["landing_found_rows"] = read(limit="0")
    finally:
        gate.set()
        serve_mirror(None)
        git_repo.clear_repo_cache()
    reset_source_session()
    plain = tmp_path / "no-repository"
    plain.mkdir()
    server._set_root_dir(plain)
    with TestClient(app) as client:
        recorded["not_github"] = _answer(client.get(_PULLS, params={"limit": "100"}))
        recorded["not_github_refresh"] = _answer(
            client.post(_REFRESH, json={"state": "all", "target": 500}, headers=JSON_BODY)
        )
    return _session_tags(recorded), provider_calls


def test_recording_is_what_a_served_mirror_answers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    recorded, provider_calls = _record(tmp_path, monkeypatch, pull_origin)
    assert recorded["absent"]["body"]["reason"] == "not_cached"
    assert recorded["absent"]["body"]["filter_totals"] is None
    assert recorded["refresh_started"]["status"] == 202
    assert recorded["pending"]["body"]["state"] == "pending"
    assert recorded["pending"]["body"]["filter_totals"] is None
    current = recorded["current"]["body"]
    assert (
        current["repository_total"],
        current["total"],
        current["fetched"],
        current["complete"],
    ) == (102, 102, 102, True)
    assert len(current["rows"]) == 100
    assert len(recorded["more_window"]["body"]["rows"]) == 2
    assert recorded["open_current"]["body"]["total"] == 100
    assert recorded["closed_current"]["body"]["total"] == 2
    for label in ("current", "open_current", "closed_current", "more_window"):
        assert recorded[label]["body"]["filter_totals"] == {"all": 102, "open": 100, "closed": 2}
    assert recorded["stale"]["body"]["state"] == "stale"
    assert recorded["not_due"]["body"]["refresh"] == "not_due"
    assert recorded["rate_limit_holds"]["body"]["refresh"] == "not_due"
    for name in (
        "not_logged_in",
        "gh_too_old",
        "not_found_or_private",
        "network_error",
        "gh_failed",
        "account_changed",
        "gh_missing",
        "rate_limited",
        "cache_unwritable",
    ):
        envelope = recorded[f"failed {name}"]["body"]
        assert envelope["last_refresh"]["outcome"] == name and envelope["fetched"] == 102
    clear = (
        "`echo '{}' | metab api /api/plugin/github/cache-clear "
        "-C https://github.com/octo/demo --data -`"
    )
    for name in ("newer_cache", "unknown_cache"):
        # A catalog left as it is reads as none, and its refusal names the clear.
        envelope = recorded[f"failed {name}"]["body"]
        assert envelope["last_refresh"]["outcome"] == name
        assert clear in envelope["last_refresh"]["message"]
        assert (envelope["state"], envelope["reason"], envelope["fetched"]) == (
            "absent",
            "not_cached",
            0,
        )
        assert provider_calls[f"refused {name}"] == []
    assert recorded["another_reader"]["body"]["reader"] == f"gh:{ANOTHER_READER}"
    assert recorded["another_reader"]["body"]["state"] == "stale"
    assert (
        recorded["large_0"]["body"]["generation"]
        == recorded["large_progress"]["body"]["generation"]
    )
    assert recorded["large_resume_started"]["status"] == 202
    assert recorded["large_progress"]["body"]["fetched"] == 6000
    assert (
        recorded["large_progress"]["body"]["generation"]
        != recorded["moved_0"]["body"]["generation"]
    )
    assert recorded["moved_0"]["body"]["rows"][0]["number"] == 6001
    assert recorded["not_github"]["body"]["reason"] == "not_github"
    assert recorded["not_github_refresh"]["status"] == 409
    assert recorded["pin_changed"]["body"]["code"] == "pin_changed"
    assert recorded["landing_gh_missing"]["body"]["last_refresh"]["outcome"] == "gh_missing"
    assert recorded["landing_empty_refreshing"]["body"]["fetched"] == 0
    assert recorded["landing_empty_refreshing"]["body"]["filter_totals"] == {
        "all": 0,
        "open": 0,
        "closed": 0,
    }
    assert recorded["landing_empty_refreshing"]["body"]["refreshing"] is True
    assert recorded["landing_found_rows"]["body"]["fetched"] == 102
    # Keep complete route answers, split by scenario so each recording is reviewable.
    stored = _stored_once(recorded)
    windows = {name: answer for name, answer in stored.items() if name.startswith("large_")}
    prefix = {name: answer for name, answer in stored.items() if name.startswith("moved_")}
    failures = {name: answer for name, answer in stored.items() if name.startswith("failed ")}
    lifecycle = {
        name: answer
        for name, answer in stored.items()
        if name not in windows and name not in prefix and name not in failures
    }
    assert len(lifecycle) + len(windows) + len(prefix) + len(failures) == len(stored)
    # Fixture metadata: provider work observed during the real server session, not API fields.
    lifecycle["provider_calls"] = provider_calls
    check_recording(RECORDING, lifecycle, transcript=TRANSCRIPT, indent=1)
    check_recording(FAILURES_RECORDING, failures, transcript=TRANSCRIPT, indent=1)
    check_recording(WINDOW_RECORDING, windows, transcript=TRANSCRIPT, indent=1)
    check_recording(PREFIX_RECORDING, prefix, transcript=TRANSCRIPT, indent=1)


def test_a_held_key_asks_for_no_row_it_passes() -> None:
    """The cost the golden shows as lists of requests, held as one relation.

    However far a key walks, the walk's requests are the one stop's, and the only rows it
    touches are the two at each step: a held key costs nothing per row but those two marks.
    """

    steps = {step["step"]: step for step in run_session("github-pulls-panel-session.js")["steps"]}
    walking = steps["a key held for 40 rows"]
    assert walking["requests"] == [], "a row walked past read something"
    assert "opened" not in walking, "a row walked past opened"
    assert walking["painted"] == 0, "a step repainted the list"
    assert walking["marks"] == 80, "a step touched more than the two rows that changed"
    # The one read of the row it stopped on, and then the one opening.
    assert len(steps["the key is let go"]["requests"]) == 1
    assert len(steps["the row it stopped on opens"]["opened"]) == 1


def test_the_recording_holds_every_failure_the_plan_names() -> None:
    """Each typed state of the plan's table has a recorded answer the session plays."""

    recording = read_recording(FAILURES_RECORDING)
    for name in (
        "gh_missing",
        "gh_too_old",
        "not_logged_in",
        "rate_limited",
        "network_error",
        "not_found_or_private",
        "account_changed",
        "gh_failed",
        "cache_unwritable",
        "newer_cache",
        "unknown_cache",
    ):
        assert f"failed {name}" in recording, name


def test_pulls_landing_leaves_connection_status_to_the_sidebar() -> None:
    paint = run_session("github-pulls-panel-session.js", "--part", "all")["paint"]
    assert paint["landing"] == "shared github-pulls-page"
    # The list lends the navigation's Refresh the page beside it and itself as it mounts, and
    # its own part asks nothing while the list loads (static/refresh-plan.js).
    assert paint["lent to the one Refresh"] == ["page", "pulls"]
    assert paint["the list's part while the list loads"] == "asks nothing"


def test_operational_status_keeps_one_scoped_owner_and_recovery_focus() -> None:
    story = run_session("github-pulls-panel-session.js", "--part", "all")
    assert all(story["operationalStatus"].values())
    visibility = story["operationalVisibility"]
    assert visibility["hiddenWhileAway"] and visibility["disposed"]
    assert visibility["unchangedRead"] == 304
    assert "GitHub CLI could not complete the request." in visibility["returned"]
    recovery = story["paint"]["operational recovery"]
    assert recovery["heldRows"] > 0
    assert recovery["browserFailure"] == {
        "action": "refresh",
        "scope": "github.pulls",
        "code": "invalid_response",
    }
    assert recovery["retryKeptFocus"] and recovery["retryWasInert"]
    assert recovery["focusReturnedToList"] and recovery["statusCleared"]
    assert recovery["contentAdvisorySeparate"]


def _assert_all_true_booleans(result: dict[str, Any], *, expected_flags: set[str]) -> None:
    """Assert the exact set of boolean invariant flags in *result* are all True."""
    bool_flags = {key for key, value in result.items() if isinstance(value, bool)}
    assert bool_flags == expected_flags, (
        f"unexpected boolean flags: missing={sorted(expected_flags - bool_flags)}, "
        f"extra={sorted(bool_flags - expected_flags)}"
    )
    failed = sorted(key for key in bool_flags if result[key] is not True)
    assert not failed, f"expected all invariant flags True, failed: {failed}"


def test_catalog_windows_and_late_request_ownership() -> None:
    result = run_session("github-pulls-catalog-behavior.js")
    _assert_all_true_booleans(
        result,
        expected_flags={
            "abortedTailKeepsWake",
            "acceptedTopArrivalsAreOneShot",
            "cachedGrowthKeepsEveryRow",
            "directAndHistoryFiltersKeepPriority",
            "failedProviderUsesCacheOnly",
            "failedWindowDoesNotSpin",
            "focusCoalesces",
            "freshPartialCatalogResumes",
            "hiddenTailIsIdle",
            "hiddenWarmupYieldsToVisibleDemand",
            "interactiveFilterKeepsPriority",
            "keepsSelection",
            "lateFilterRejected",
            "lateWindowRejected",
            "localReadFailureDoesNotPost",
            "mixedGenerationRejected",
            "newerRefreshKeepsOwnership",
            "offlineKeepsCache",
            "ownerTransferred",
            "parkAndResume",
            "rateResetWake",
            "reconnectUsesBackgroundHint",
            "reloadCoalesces",
            "repeatedScrollSharesRequest",
            "retryKeepsPriorFailure",
            "setupUsesQuietProbe",
            "staleTailCannotChangeFilter",
            "transientRetriesAutomatically",
        },
    )
    assert result["defaultFilter"] == "open"
    assert result["initialRows"] == 500
    assert result["rateHeldScrollRows"] == 1000
    assert result["scrollRows"] == 600
    assert result["terminalRows"] == 645
    assert result["uncappedScrollRows"] == 2500
    assert result["parkedTailRows"] == 2000
    assert result["countNotices"] == 0
    assert result["progressOnlyReads"] == 1
    assert result["generationPages"] == 10
    assert result["detailReads"] == 0
    assert result["priorityTarget"] == 600


def test_variable_height_catalog_window_keeps_protected_anchors() -> None:
    assert run_session("github-pulls-window-behavior.js") == {
        "catalogRows": 5000,
        "mountedRowsBound": 101,
        "expandedHeight": 1200,
        "protectedAnchors": True,
        "prefixAnchorPreserved": True,
    }


def test_viewport_resize_and_distant_focus_keep_the_mounted_window_complete() -> None:
    result = run_session("github-pulls-viewport-behavior.js")
    assert result == {
        "case": "viewport-height-increase",
        "before": 43,
        "after": 78,
        "observedRoot": 1,
        "gapStartsAt": None,
        "viewportHeight": 3000,
        "oneVisibleFlash": True,
        "changedRowFlash": True,
        "retainedReadingPlace": True,
        # The titles of an admitted core batch breathe, with no row busy, until a settled
        # receipt, a new window, or going offline ends it; `beat` is alignRefreshing's one
        # start time ("Refreshing Content" in docs/design-system.md; review A on #354).
        "titleBreathing": {
            "admitted": {
                "asked": [454, 453, 452, 451],
                "breathing": [454, 453, 452, 451],
                "busyRows": 0,
            },
            "settled": [],
            "moved": {"asked": [404, 403, 402], "breathing": [404, 403, 402]},
            "offline": [],
            "beat": [100, 100, 50, 100],
        },
    }


def test_setup_guidance_retains_cached_content_and_failure_distinctions() -> None:
    result = run_session("github-setup-guidance-behavior.js")
    _assert_all_true_booleans(
        result,
        expected_flags={
            "authUsesNormalizedGuidance",
            "backendTextWithheld",
            "cachedRecordPreserved",
            "checkoutHealthCalmForOptionalGh",
            "issuesPanelAndGhTooOldCovered",
            "nullMessageFallbacks",
            "otherFailureKindsPreserved",
            "policyParityHeld",
            "setupBannerEnrichedFromStatus",
        },
    )
    assert result["setupStates"] == 3
    assert result["views"] == 3
    assert result["surfaces"] == 5
    assert result["matrixOutcomes"] == 25
    assert result["staleCacheOutcomesChecked"] == 3


def test_optional_native_stack_state_is_shared_and_owned() -> None:
    result = run_session("github-pull-stacks-behavior.js")
    _assert_all_true_booleans(
        result,
        expected_flags={
            "authoritativeMembership",
            "disposal",
            "failureRetention",
            "hiddenReadAhead",
            "identityGuard",
            "initialFailureRetry",
            "lateOwnerGuard",
            "multipleStacks",
            "retryWindow",
            "sharedRead",
            "tabAndReaderIntent",
        },
    )
    assert result["rowCaptions"]["single"]["text"] == "2/3"
    assert result["rowCaptions"]["foreign"] is None
    assert len(result["rowCaptions"]["shared"]["parts"]) == 2


def test_a_pull_requests_absent_field_draws_neither_itself_nor_its_dot() -> None:
    # stackMemberRow's two layouts (docs/design-system.md, "One Order for a Pull Request's
    # Fields"), over members with and without a place and an author, drawn so or changed to
    # so: the session asserts each invariant and says which it held.
    session = run_session("github-stack-member-row-behavior.js")
    assert session.pop("drawings") == 2 * session.pop("cases")
    assert session == {
        "dotsSitBetweenFields": True,
        "absentFieldsDrawNothing": True,
        "fieldsKeepTheOneOrder": True,
        "changedRowsReadAsDrawn": True,
        "layoutsAgree": True,
    }


def test_native_stack_navigation_and_cold_page_skeleton_preserve_cached_content() -> None:
    result = run_session("github-pull-stack-mount-behavior.js")
    _assert_all_true_booleans(
        result,
        expected_flags={
            "authoritativeStack",
            "cachedRefreshRetained",
            "coldSkeleton",
            "disposedWorkReleased",
            "explicitReaderIntent",
            "fileCleared",
            "memberStateTakenBack",
            "orderedNeighbors",
            "pendingSkeleton",
            "recordNotedBack",
            "stackActivationFocus",
            "tabPreserved",
        },
    )


def test_recording_optional_stack_metadata_answers_real_routes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The UI's optional snapshot comes from the actual cache-only route and worker."""
    from metabrowser import paths_safe
    from tests.cache_home_fixture import FixtureSource, _stage_and_publish_source, build_empty_home
    from tests.github_pull_fixture import account, ok

    paths_safe._set_root_dir(tmp_path)  # pyright: ignore[reportPrivateUsage]
    home = tmp_path / "home"
    build_empty_home(home)
    source = FixtureSource("https", CANONICAL)
    _stage_and_publish_source(home, source, opened=False)
    repository = ListedRepository(home, source.slug, "octo", "demo")
    monkeypatch.setattr(
        "metabrowser.builtin_plugins.github.pull_list_route.served_repository",
        lambda _app: repository,
    )
    clock = [FETCHED_AT]
    monkeypatch.setattr(pull_list, "utc_now", lambda: clock[0])
    answers: dict[str, Any] = {"auth": account(), "api": {}}
    endpoint = "repos/octo/demo/stacks?per_page=100&page=1"

    def install() -> None:
        for name, value in install_fake_gh(tmp_path, answers).items():
            monkeypatch.setenv(name, value)

    install()
    recorded: dict[str, Any] = {}
    with TestClient(app) as client:

        def read(name: str) -> dict[str, Any]:
            logged_gh_calls(tmp_path)  # Drain the completed explicit worker's calls.
            response = client.get("/api/plugin/github/stacks")
            assert logged_gh_calls(tmp_path) == [], "stack GET must stay cache-only"
            recorded[name] = _answer(response)
            return recorded[name]["body"]

        def refresh() -> None:
            response = client.post(
                "/api/plugin/github/stacks-refresh", json={"retry": True}, headers=JSON_BODY
            )
            assert response.status_code == 202
            deadline = time.monotonic() + 20
            while client.get("/api/plugin/github/stacks").json()["refreshing"]:
                assert time.monotonic() < deadline, "optional stack job did not finish"
                time.sleep(0.01)

        assert read("absent")["reason"] == "not_cached"
        refresh()
        assert read("missing")["reason"] == "gh_stack_missing"
        clock[0] += timedelta(seconds=301)
        answers["stack_version"] = "0.1.0"
        answers["api"][endpoint] = ok(
            endpoint,
            [
                {
                    "number": 286,
                    "url": "https://api.github.com/repos/octo/demo/stacks/286",
                    "base": {"ref": "main"},
                    "open": True,
                    "pull_requests": [{"number": n} for n in (6, 7, 8)],
                }
            ],
        )
        # Native membership has no titles; the cache-only projection reads the
        # already-discovered repository catalog without additional provider calls.
        seed_catalog(
            repository,
            [generated_item(n) | {"title": f"Stack change {n}"} for n in (6, 7, 8)],
            fetched_at=utc_stamp(clock[0]),
        )
        install()
        refresh()
        present = read("current")
        assert present["stacks"][0]["pulls"] == [6, 7, 8]
        assert present["stacks"][0]["updated_at"] == generated_item(8)["updated_at"]
        assert present["stacks"][0]["leaders"]["open"]["number"] == 8
        assert present["stacks"][0]["leaders"]["all"]["number"] == 8
        response = client.get(
            "/api/plugin/github/stacks",
            headers={
                "if-none-match": recorded["current"]["etag"],
            },
        )
        recorded["unchanged"] = _answer(response)
        assert response.status_code == 304
        clock[0] += timedelta(seconds=301)
        answers.pop("stack_version")
        install()
        refresh()
        failed = read("failed_retained")
        assert failed["state"] == "stale" and failed["stacks"] == present["stacks"]
        clock[0] += timedelta(seconds=301)
        answers["stack_version"] = "0.1.0"
        answers["api"][endpoint] = ok(endpoint, [])
        install()
        refresh()
        empty = read("empty")
        assert empty["complete"] and empty["stacks"] == [] and empty["state"] == "current"
        # Two stacks that share pull request 8, which the Pulls tab's stack groups place
        # once (tests/dom/github-pulls-stack-groups-session.js). Recorded last, so the
        # answers above keep their tags.
        clock[0] += timedelta(seconds=301)
        answers["api"][endpoint] = ok(
            endpoint,
            [
                {
                    "number": number,
                    "url": f"https://api.github.com/repos/octo/demo/stacks/{number}",
                    "base": {"ref": "main"},
                    "open": True,
                    "pull_requests": [{"number": n} for n in pulls],
                }
                for number, pulls in ((286, (6, 7, 8)), (290, (8, 9, 10)))
            ],
        )
        seed_catalog(
            repository,
            [generated_item(n) | {"title": f"Stack change {n}"} for n in (6, 7, 9)]
            + [
                generated_item(8) | {"title": "Stack change 8", "updated_at": utc_stamp(clock[0])},
                generated_item(10)
                | {
                    "title": "Stack change 10",
                    "state": "closed",
                    "updated_at": utc_stamp(clock[0] + timedelta(seconds=1)),
                },
            ],
            fetched_at=utc_stamp(clock[0]),
        )
        install()
        refresh()
        shared = read("shared")
        assert [stack["pulls"] for stack in shared["stacks"]] == [[6, 7, 8], [8, 9, 10]]
        earlier, newer = (stack["leaders"] for stack in shared["stacks"])
        assert {name: row["number"] for name, row in earlier.items()} == {"open": 7, "all": 7}
        assert {name: row["number"] for name, row in newer.items()} == {
            "open": 8,
            "closed": 10,
            "all": 10,
        }
    check_recording(
        "github-stacks-responses.json",
        _session_tags(recorded),
        transcript="cli-ui-github-pulls-panel.tryscript.md",
    )


def test_real_page_history_owns_file_selection_separately_from_retained_cursor() -> None:
    result = run_session("github-pulls-file-selection-session.js")["selection"]
    assert result == {
        "observations": {
            "initial": ["/pull/105/files/src/app.txt"],
            "repeat": ["/pull/105/files/src/app.txt"],
            "leaving": [],
            "ignoredOld": [],
            "arriving": ["/pull/106/files/src/app.txt"],
            "sameHandle": ["/pull/106/files/src/app.txt"],
            "explicit": ["/pull/106/files/docs/new.md"],
            "unavailable": ["/pull/106/files/docs/new.md"],
            "reported": ["/pull/106/files/docs/new.md"],
            "history": ["/pull/105/files/src/app.txt"],
            "lateAfterHistory": [],
        },
        "back": "mount",
        "readerExpansionRetained": True,
        "rovingAnchorRetained": True,
        "disposed": 0,
    }


def test_a_selection_reads_its_record_once() -> None:
    """A click reads the record once: the page joins the peek's read or takes its answer.

    The mousedown's peek starts the read before the click, and the open waits only so long
    for it. A read still on its way is the page's first read; one that answered within a fast
    poll counts as it; the pointer resting on the clicked row reads nothing more. Only a
    record read ahead long before the click is asked again, with its tag. Before the page
    joined, the same stories read two and three times.
    """

    assert run_session("github-pull-selection-read-behavior.js") == {
        "slowRead": ["panel"],
        "fastRead": ["panel"],
        "oldReadAhead": ["panel", "page revalidates"],
        # The second read is the other row's own peek; the page's read is the first.
        "hoverAway": ["panel", "panel"],
        # Four rows clicked 300 ms apart on a server that answers nothing: each read handed to
        # a page ends with the page that replaced it, and the last with its own (review B3).
        "superseded": {"reads": 4, "inFlight": 1, "afterLastPageWent": 0},
    }


def test_background_core_warming_covers_viewport_and_catalog_without_stranding_reconnect() -> None:
    """Transport batches never cap coverage, and recovery keeps the settled cursor.

    No batch stalls the walk: one left unanswered is passed over, and none holds up what
    the reader sees.
    """

    assert run_session("github-pr-prefetch-behavior.js") == {
        "catalogRows": 24,
        "settledOwnershipReleases": 3,
        "prefixOwnership": {"retained": 3, "revoked": 4},
        "latePassReceipts": ["ready", "partial", "failed", "busy", "not_owner", "invalid"],
        "hiddenBatches": [8, 8, 8],
        "busyAttemptsMs": [0, 1000, 3000, 7000],
        "allVisibleReadyMs": 10120,
        "recoveredAfterLongBusyMs": 91000,
        "cachedAfterColdStart": 24,
        "recoveredRaceAndRevision": [24, 25],
        "recoveredTransientAndPartial": [24, 24],
        "cachedPastPartialCohort": 24,
        "cachedAfterReconnect": 24,
        "completedBeforeDisconnect": 8,
        "backgroundRequestsAfterCompletion": 18,
        # A batch no answer ever comes for: each lane passes over it after two attempts,
        # 1 s apart, which once stalled at 8 of 24 rows. The walk returns to it after its
        # pass once its 30 s have passed: at 41 s, not at the visible lane's 34 s.
        "passedOver": {
            "cached": 16,
            "atMs": 7000,
            "attempts": ["open@3000", "open@4000", "all@9000", "all@10000", "all@41000"],
        },
        # A visible demand aborts the background batch on its way instead of waiting for it.
        "preemption": {"visibleSentAfterMs": 0, "backgroundAbortedAfterMs": 0},
        # Every answer taking 6.5 s, the slowest logged, still covers the catalog.
        "slowCoveredMs": 49060,
        "giveUpMs": {"visible": 10000, "background": 30000},
        # Disposal, a pause, or a hidden page aborts the batch on its way at once, and the
        # token the server admitted for it is released.
        "tornDown": [
            {"exit": exit, "abortedAfterMs": 0, "released": 1}
            for exit in ("dispose", "pause", "hide")
        ],
        # Failures per batch in five virtual minutes, none retried before its deadline.
        "staggeredFailures": [2, 11, 10],
        # Two minutes of `held` answers back off to SLOW_POLL_MS whatever failure they name,
        # a rate limit whose reset has passed too, which was waited for a second at a time,
        # 119 asks (review B1 of #761). A reset still ahead is woken at once, then the same.
        "heldBackoff": {
            **{
                failure: {"asks": 8, "gapsMs": [1000, 2000, 4000, 8000, 16000, 30000, 30000]}
                for failure in ("none", "lapsedRateLimit", "staleNetworkError")
            },
            "rateLimitAhead": {"asks": 6, "gapsMs": [59000, 2000, 4000, 8000, 16000]},
        },
        # A cold list whose first read takes 40 s, every batch of the walk held: the rows in
        # view are asked for one sample (PEEK_MS) after the list is painted, a batch at a time,
        # and wait for nothing the walk does, as in Chromium.
        "laneHolds": {"listedAtMs": 40000, "viewBatchesAskedAfterMs": [60, 1120, 2180]},
    }


def test_rows_likely_to_be_expanded_have_their_files_listed_behind_the_reader() -> None:
    """The rows in view and a row rested on are listed first; a later expansion reads the
    cache. Nothing is asked below the floor, during a walk, or while the rows' own metadata
    is read or its admission unanswered, including by a files ask that waited behind
    another; an unanswered ask holds up none of the reader's reads."""

    facts = run_session("github-pulls-files-prefetch-behavior.js")
    # Rows landed on are asked for at once; rows scrolled to once they stay put.
    assert facts["scrolled"] == {"asksBeforeDwell": 0, "asks": 1}
    # A drawn stack's members whose lists its change line waits for take the last places,
    # and each list the lane refreshes reaches the stack lines (review B of #484, B1, B2).
    assert facts["stackAsk"][-4:] == [9001, 9002, 9003, 9004]
    assert sorted(facts["listedForStacks"]) == sorted(facts["stackAsk"])
    assert facts["visibleAsk"]["afterMs"] == 0
    assert len(facts["visibleAsk"]["files"]) == 16
    assert facts["restedAsk"] == {"afterMs": 0, "first": 89}
    assert all(entry.endswith(" by prefetch") for entry in facts["listed"])
    assert facts["expandedAfterPrefetch"] == {
        "drawnAfterMs": 0,
        "rows": 4,
        "refreshAsks": 0,
        "githubReads": [],
    }
    assert facts["expandedOutOfView"] == {
        "drawnAfterMs": 2000,
        "rows": 4,
        "refreshAsks": 1,
        "githubReads": ["reader"],
    }
    # A pick reads ahead the rows its reveal draws, REVEAL_ROWS each side, picked row first.
    assert facts["revealAsk"] == {
        "first": facts["revealAsk"]["first"],
        "count": 25,
        "aroundPicked": True,
    }
    assert facts["revealUnknown"] == []
    assert facts["belowFloor"] == {"asks": 1, "githubReads": 0}
    assert facts["afterFloor"] == {"asks": 1, "firstRead": 97}
    behind = facts["behindMetadata"]
    assert behind["filesAskedMs"] >= behind["metadataSettledMs"]
    assert behind["listsBeforeSettled"] == 0
    assert (facts["asksDuringWalk"], facts["asksOnceStopped"]) == (0, 1)
    assert facts["readerReadsWhileAskHeld"] == ["pull-files +0 ms", "pull +0 ms"]
    # Review A1: a files ask that waited behind another is checked again when sent.
    assert facts["pendingThenWalk"] == {"sentWhile": 0, "sentAfter": 1}
    assert facts["pendingThenMetadata"] == {"sentWhile": 0, "sentAfter": 1}
    assert facts["pendingThenDeferred"] == {"sentWhile": 0, "sentAfter": 0}
    # Review A2: a metadata admission whose answer is on its way is reader work.
    assert facts["admissionHeld"] == {"asks": 0}
    assert facts["admissionAnswered"] == {"askedAfterMs": 3000, "first": 104}


def test_background_freshness_asks_only_while_visible_and_names_one_fetch_age() -> None:
    """The prefetch policy and the page's catalog ask; the transcript shows the rest."""

    facts = run_session("github-pulls-prefetch-behavior.js")
    assert facts["afterScan"] == {
        "records": [119, 117, 120, 116],
        "files": [118, 119, 117],
        "changed": True,
    }
    assert facts["sameScanAsksOnce"] and facts["nextScanAsksAgain"]
    assert facts["afterLanding"]["files"] == [110, 111, 109]
    assert 110 not in facts["afterLanding"]["records"]
    assert facts["quiet"] == {"refreshing": 1, "failed": 0, "hidden": 0, "offline": 0}
    assert facts["lapsedRead"] == [
        "POST /api/plugin/github/pulls-refresh",
        "GET /api/plugin/github/pull?number=7",
    ]
    assert facts["withinWindow"] == ["GET /api/plugin/github/pull?number=7"]
    # Verification leaves the actual record fetch as the Refresh receipt.
    assert facts["checked"] == {
        "finished_at": "2026-09-17T09:00:00Z",
        "label": "Last fetched",
        "provider": "github_cli",
    }
    assert facts["checkedAfter304"] == facts["checked"]
    assert facts["pendingChecks"][-1] == "POST /api/plugin/github/pull-refresh"
    assert facts["pendingFreshness"] is None
    assert facts["headMoved"] == "New commits were pushed; updating."
    assert facts["headStill"] is None
    assert facts["breathingWhileRead"] == [] and facts["breathingAfter"] == []
    assert facts["breathingOffline"] == []


def test_a_warmed_pull_request_reads_its_guides_first_step() -> None:
    """The Pulls tab's warmer reads the front page of a guided pull request (mb-8x43): once
    for the document, and only for a record whose description carries a guide."""

    facts = run_session("github-warm-guide-behavior.js")
    assert facts["asked"] == [
        "/api/plugin/github/guided-review?number=7&step=1",
        "/api/plugin/github/pull-markdown?number=7&part=body",
    ]


def test_hidden_pulls_panel_startup_deferral_and_wakeup_paths() -> None:
    """Hidden mountPullsPanel startup defers on non-Pulls routes until Overview settles or
    the ceiling timer fires, wakes on every interaction path, executes retry: true on explicit
    Refresh while deferred, and cleans up timers/listeners on dispose (Review A3)."""

    facts = run_session("github-pulls-deferral-behavior.js")
    assert facts["eventWakeResult"] == {
        "deferredReqs": 0,
        "ceilingMs": 1500,
        "startedAfterEvent": True,
        "ceilingClearedAfterEvent": True,
        "listenersAfterEvent": 0,
    }
    assert facts["ceilingWakeResult"] == {
        "startedAfterCeiling": True,
        "listenersAfterCeiling": 0,
    }
    assert facts["immediateRoutes"] == {
        "/pulls": {"startedImmediately": True, "ceilingTimerCount": 0},
        "/pull/7": {"startedImmediately": True, "ceilingTimerCount": 0},
        "/stack/1": {"startedImmediately": True, "ceilingTimerCount": 0},
    }
    assert facts["alreadySettledStarted"] is True
    for label in ("setShown", "setCurrentPull", "setCurrentStack", "pick", "ensureStarted"):
        assert facts["directWakeups"][label] == {
            "started": True,
            "ceilingCleared": True,
            "listenerCleared": True,
        }
    assert facts["explicitRefreshResult"] == {
        "startedCatalogGet": True,
        "executedRetryRefresh": True,
    }
    assert facts["disposeCleanupResult"] == {
        "timersAfterDispose": 0,
        "listenersAfterDispose": 0,
        "requestsAfterDispose": 0,
    }


def test_pulls_request_does_not_report_plugin_error_as_invalid_response() -> None:
    """Degraded HTTP 200 plugin_error responses translate to 500 before invalid_response checks."""

    facts = run_session("github-pulls-plugin-error-behavior.js")
    assert facts == {
        "listDegradedStatus": 500,
        "refreshDegradedStatus": 500,
        "malformedStatus": 200,
        "failureDetails": [
            {
                "action": "refresh",
                "scope": "github.pulls",
                "code": "invalid_response",
            }
        ],
    }


def test_pulls_panel_non_overview_immediate_start_and_background_core_pause() -> None:
    """Non-Overview routes skip hidden deferral, and background pumpCores / pull-cores-prepare
    walks yield and abort immediately whenever warmup.isPaused() is true."""
    import subprocess
    from pathlib import Path

    from tests.required_tools import require_node

    repo_root = Path(__file__).resolve().parents[1]
    script = r"""
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

(async () => {
  const { createSdkSandbox } = require("./tests/dom/sdk-sandbox.js");
  const sandbox = createSdkSandbox();
  globalThis.window = { metabrowser: sandbox.metabrowser };
  const panel = await import(
    pathToFileURL(path.join(process.cwd(), "src/metabrowser/builtin_plugins/github/pulls-panel.js")).href
  );

  // 1. shouldDeferHiddenPullsStart: ONLY Overview (/view/ or /view) defers when unsettled.
  const unsettledStore = { peekProjection: () => undefined };
  const settledStore = {
    peekProjection: ({ name }) =>
      name === "git-pulse" ? { is_repo: true, progress: { state: "ready" } } : { ok: true },
  };
  assert.equal(panel.shouldDeferHiddenPullsStart("/view/", false, true, unsettledStore), true);
  assert.equal(panel.shouldDeferHiddenPullsStart("/view/", false, false, unsettledStore), true);
  assert.equal(panel.shouldDeferHiddenPullsStart("/view/", false, true, settledStore), false);
  assert.equal(
    panel.shouldDeferHiddenPullsStart("/view/README.md", false, true, unsettledStore),
    false,
    "non-Overview file route must not wait 1.5 s for Overview event",
  );
  assert.equal(
    panel.shouldDeferHiddenPullsStart("/commit/deadbeef", false, true, unsettledStore),
    false,
    "non-Overview commit route must not wait 1.5 s for Overview event",
  );
  assert.equal(panel.shouldDeferHiddenPullsStart("/issues", false, true, unsettledStore), false);

  // 2. Background pumpCores / pull-cores-prepare yields when warmup is paused & aborts in-flight walk.
  let paused = true;
  let now = 1_000_000;
  let nextTimer = 1;
  const timers = new Map();
  let bgTask = null;
  const sent = [];
  let inFlightWarmAbort = false;
  let resolveSlowWarm = null;

  const sampleRow = (n) => ({
    type: "pull-request",
    id: String(n),
    number: n,
    title: `PR ${n}`,
    state: "open",
    draft: false,
    updated_at: "2026-12-24T12:00:00Z",
    created_at: "2026-12-24T11:00:00Z",
    actor: { login: "alice", avatar_url: null },
    head: { sha: "a".repeat(40), ref: `pr-${n}` },
    base: { ref: "main" },
  });

  const controller = panel.createPullsController(
    {
      isWarmupPaused: () => paused,
      scheduleBackgroundCores(cb) {
        const entry = { cb, ac: new AbortController(), cancelled: false };
        bgTask = entry;
        return () => {
          entry.cancelled = true;
          entry.ac.abort();
        };
      },
      async request(method, route, opts = {}) {
        sent.push(`${method} ${route}`);
        if (method === "GET" && route.includes("state=all&limit=8")) {
          return await new Promise((resolve, reject) => {
            opts.signal?.addEventListener(
              "abort",
              () => {
                inFlightWarmAbort = true;
                reject(new Error("aborted"));
              },
              { once: true },
            );
            resolveSlowWarm = () =>
              resolve({
                status: 200,
                etag: '"w1"',
                body: {
                  source: "https://github.com/octo/demo",
                  reader: "gh:alice",
                  state: "current",
                  reason: null,
                  list: "all",
                  generation: "1:1",
                  fetched_at: "2026-12-24T12:00:00Z",
                  verified_at: "2026-12-24T12:00:00Z",
                  verified_by: "catalog",
                  fresh_for_s: 300,
                  refreshing: false,
                  complete: true,
                  last_refresh: { outcome: "succeeded", at: "2026-12-24T12:00:00Z" },
                  rows: [sampleRow(10)],
                },
              });
          });
        }
        if (method === "POST" && route.includes("pull-cores-prepare")) {
          return {
            status: 200,
            etag: null,
            body: { preparation: "ready", ready_numbers: [10], skipped_numbers: [] },
          };
        }
        return {
          status: 200,
          etag: '"e1"',
          body: {
            source: "https://github.com/octo/demo",
            reader: "gh:alice",
            state: "current",
            reason: null,
            list: "open",
            generation: "1:1",
            fetched_at: "2026-12-24T12:00:00Z",
            verified_at: "2026-12-24T12:00:00Z",
            verified_by: "catalog",
            fresh_for_s: 300,
            refreshing: false,
            complete: true,
            last_refresh: { outcome: "succeeded", at: "2026-12-24T12:00:00Z" },
            rows: [sampleRow(10), sampleRow(9)],
          },
        };
      },
      schedule(cb, ms) {
        const id = nextTimer++;
        timers.set(id, { cb, ms });
        return id;
      },
      cancel(id) {
        timers.delete(id);
      },
      now: () => now,
      isVisible: () => true,
      isOnline: () => true,
      formatCount: String,
      render() {},
      markCurrent() {},
      markAnchor() {},
      reveal() {},
      open() {},
      filterChanged() {},
    },
    { filter: "open" },
  );

  await controller.start({ shown: false, refreshAhead: true });
  for (let i = 0; i < 6; i += 1) await new Promise((r) => setImmediate(r));
  assert.ok(bgTask !== null, "background core walk should register via scheduleBackgroundCores");

  // While paused, running the queued callback sends 0 state=all&limit=8 or pull-cores-prepare requests.
  const beforePausedRun = sent.length;
  const pausedEntry = bgTask;
  bgTask = null;
  await pausedEntry.cb(pausedEntry.ac.signal);
  assert.equal(
    sent.slice(beforePausedRun).filter((r) => r.includes("limit=8") || r.includes("pull-cores-prepare")).length,
    0,
    "must not send background core walk while warmup is paused",
  );
  assert.ok(bgTask !== null, "must re-queue background walk for resume");

  // Unpause -> starts GET pulls?state=all&limit=8, then T4 navigation aborts its signal mid-flight!
  paused = false;
  const runningEntry = bgTask;
  bgTask = null;
  const runningPromise = runningEntry.cb(runningEntry.ac.signal);
  for (let i = 0; i < 4; i += 1) await new Promise((r) => setImmediate(r));
  assert.ok(sent.some((r) => r.includes("state=all&limit=8")));

  paused = true;
  runningEntry.ac.abort();
  await runningPromise;
  assert.equal(inFlightWarmAbort, true, "T4 abort signal must immediately abort in-flight warmRead");
  assert.ok(bgTask !== null, "must re-queue walk after abort so resumeWhenIdle picks it up");

  // Visible-lane prepareVisible MUST still fire pull-cores-prepare even while background warmup is paused!
  const beforeVisible = sent.length;
  controller.setShown(true);
  controller.prepareVisible([10, 9]);
  for (let i = 0; i < 4; i += 1) await new Promise((r) => setImmediate(r));
  assert.equal(
    sent.slice(beforeVisible).filter((r) => r.includes("pull-cores-prepare")).length,
    1,
    "visible-lane prepareVisible must never be gated by background warmup pause",
  );

  // Disposing the controller before aborting the background T3 signal must NOT re-enqueue pulls:core-walk (A5).
  paused = false;
  const disposeEntry = bgTask;
  bgTask = null;
  if (disposeEntry !== null) {
    const p = disposeEntry.cb(disposeEntry.ac.signal);
    for (let i = 0; i < 2; i += 1) await new Promise((r) => setImmediate(r));
    controller.dispose();
    paused = true;
    disposeEntry.ac.abort();
    await p;
    assert.equal(bgTask, null, "aborted T3 signal after controller.dispose() must not re-enqueue pulls:core-walk");
  } else {
    controller.dispose();
  }

  // 3. createComparisonWarmer returns the run() Promise and aborts on warmSignal / isWarmupPaused (A1/B1/C1).
  const compMod = await import(
    pathToFileURL(path.join(process.cwd(), "src/metabrowser/builtin_plugins/github/comparison-prefetch.js")).href
  );
  let warmerPaused = false;
  let scheduledWarm = null;
  let warmReadAborted = false;
  let warmReads = 0;
  const warmer = compMod.createComparisonWarmer({
    keep: compMod.createComparisonKeep(),
    sizeKeep: compMod.createPullSizeKeep(),
    read(number, readSignal) {
      warmReads += 1;
      return new Promise((_resolve, reject) => {
        readSignal.addEventListener(
          "abort",
          () => {
            warmReadAborted = true;
            reject(new DOMException("aborted", "AbortError"));
          },
          { once: true },
        );
      });
    },
    load: async () => ({}),
    schedule(cb) {
      const ac = new AbortController();
      scheduledWarm = { cb, ac };
      return () => ac.abort();
    },
    cancel(cancel) {
      cancel();
    },
    isVisible: () => true,
    isWarmupPaused: () => warmerPaused,
    now: () => now,
  });
  warmer.want([679, 680]);
  assert.ok(scheduledWarm !== null, "warmer must schedule its first item");
  const warmItem = scheduledWarm;
  scheduledWarm = null;
  const warmPromise = warmItem.cb(warmItem.ac.signal);
  assert.ok(warmPromise && typeof warmPromise.then === "function", "warmer schedule callback must return run() Promise");
  for (let i = 0; i < 2; i += 1) await new Promise((r) => setImmediate(r));
  assert.equal(warmReads, 1);
  // Pausing for navigation aborts the in-flight warm and re-queues without reading the next item while paused.
  warmerPaused = true;
  warmItem.ac.abort();
  await warmPromise;
  assert.equal(warmReadAborted, true, "T4 abort signal must abort in-flight comparison warmer read");
  assert.ok(scheduledWarm !== null, "paused warmer re-schedules for resumeWhenIdle");
  const pausedWarmItem = scheduledWarm;
  scheduledWarm = null;
  await pausedWarmItem.cb(pausedWarmItem.ac.signal);
  assert.equal(warmReads, 1, "paused warmer must not start new PR reads");
  warmer.dispose();

  process.stdout.write("OK\n");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
"""
    result = subprocess.run(
        [require_node(), "-e", script],
        cwd=repo_root,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "OK"
