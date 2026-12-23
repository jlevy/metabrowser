"""Split part 2 of ``tests/test_github_pulls.py`` for balanced CI sharding."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import threading
import time
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from metabrowser.builtin_plugins.github import gh_budget, pulls
from metabrowser.builtin_plugins.github.pull_file_anchor import path_digest
from metabrowser.builtin_plugins.github.pull_record import (
    PULL_RECORD_BLOB_KIND,
    PullRecord,
    PullRefreshStamp,
    read_pull_record,
    write_pull_refresh,
)
from metabrowser.builtin_plugins.github.pulls import PullDataError
from metabrowser.builtin_plugins.github.served_pull import (
    MAX_KEPT_PULLS,
    ServedPull,
    ServedPulls,
    served_pull,
)
from metabrowser.cache import pull_refs
from metabrowser.cache.acquire import PublishedSource
from metabrowser.cache.locks import LockBusyError, store_fetch_lock
from metabrowser.cache.paths import source_pulls_directory
from metabrowser.cache.pull_refs import ref_commit
from metabrowser.cache.resolve import resolve_pin
from metabrowser.cache.served_mirror import StoreMirror
from metabrowser.git import repo as git_repo
from metabrowser.git.process import repository_store_target
from metabrowser.mirror_refresh import (
    FRESHNESS_WINDOW_S,
    MAX_PULL_JOBS,
    InvalidSelectionError,
    mirror_session,
    serve_mirror,
)
from metabrowser.server import app
from metabrowser.source_routes import PIN_HEADER
from tests.github_pull_fixture import (
    CANONICAL,
    DEFAULT_BRANCH,
    FETCHED_AT,
    delete_blob_entry,
    logged_gh_calls,
    scenario,
)
from tests.github_pulls_support import pinned_pull as pinned_pull
from tests.github_pulls_support import pub_answering_head as _answering_head
from tests.github_pulls_support import pub_api as _api
from tests.github_pulls_support import pub_ASK_7 as _ASK_7
from tests.github_pulls_support import pub_at as _at
from tests.github_pulls_support import pub_attended_refresh as _attended_refresh
from tests.github_pulls_support import pub_gated_mirror_fetch as _gated_mirror_fetch
from tests.github_pulls_support import pub_gh_reads as _gh_reads
from tests.github_pulls_support import pub_JSON as _JSON
from tests.github_pulls_support import pub_move_origin_ref as _move_origin_ref
from tests.github_pulls_support import pub_move_pull_head as _move_pull_head
from tests.github_pulls_support import pub_quiet as _quiet
from tests.github_pulls_support import pub_read as _read
from tests.github_pulls_support import pub_read_the_record as _read_the_record
from tests.github_pulls_support import pub_REFRESH_ROUTE as _REFRESH_ROUTE
from tests.github_pulls_support import pub_serve as _serve
from tests.github_pulls_support import pub_serving_repository_url as _serving_repository_url
from tests.github_pulls_support import pub_Stand as _Stand
from tests.github_pulls_support import pub_until as _until
from tests.github_pulls_support import stand as stand
from tests.golden_harness import settle
from tests.loop_gate import held_until
from tests.required_tools import needs_git

pytestmark = [
    needs_git,
    pytest.mark.skipif(os.name != "posix", reason="the fake gh is a POSIX script"),
]


def test_the_route_parses_a_record_again_only_when_it_changed(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.github import pull_route

    stand, client = pinned_pull
    reads: list[int] = []
    original = pull_route.read_pull_record

    def counting(home: Path, slug: str, number: int) -> PullRecord | str:
        reads.append(number)
        return original(home, slug, number)

    monkeypatch.setattr(pull_route, "read_pull_record", counting)
    observed: list[int] = []
    observation_key = pull_route.pull_observation_key

    def count_observation(record: PullRecord) -> str:
        observed.append(record.number)
        return observation_key(record)

    monkeypatch.setattr(pull_route, "pull_observation_key", count_observation)
    home, slug = stand.published.home, stand.published.slug
    first, _, first_revision = pull_route.cached_pull_record(home, slug, 7)
    again, _, again_revision = pull_route.cached_pull_record(home, slug, 7)
    assert again is first and reads == [7] and again_revision == first_revision
    assert observed == []
    for _ in range(2):
        assert _read(client, 7).json()["refresh_timing"]["provider"] == "github_cli"
    assert observed == [7]
    stand.refresh(7)
    pull_route.cached_pull_record(home, slug, 7)
    assert reads == [7, 7]
    assert observed == [7]
    assert _read(client, 7).json()["refresh_timing"]["provider"] == "github_cli"
    assert observed == [7, 7]


def test_a_fetch_takes_the_mirror_fetch_lock_and_hands_it_to_git(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Leftovers are removed under the lock, Git inherits its descriptor, and a lock
    another refresh keeps past the wait is ``refreshing_elsewhere``."""

    home, store_key = stand.published.home, stand.published.store_key
    claimed: list[int] = []
    cleaned: list[bool] = []
    handed: list[tuple[int, ...]] = []
    claim, cleanup, git = (
        pull_refs._claim_fetch_lock,  # pyright: ignore[reportPrivateUsage]
        pull_refs.remove_interrupted_fetch_leftovers,
        pull_refs.run_git,
    )

    def claiming(published: PublishedSource, owner: Any) -> Any:
        lock = claim(published, owner)
        claimed.append(lock.descriptor)
        return lock

    def cleaning(git_dir: Path) -> tuple[str, ...]:
        with pytest.raises(LockBusyError):
            store_fetch_lock(home, store_key)
        cleaned.append(True)
        return cleanup(git_dir)

    async def recording(args: list[str], **kwargs: Any) -> bytes:
        if "fetch" in args:
            handed.append(tuple(kwargs.get("pass_fds", ())))
        return await git(args, **kwargs)

    monkeypatch.setattr(pull_refs, "_claim_fetch_lock", claiming)
    monkeypatch.setattr(pull_refs, "remove_interrupted_fetch_leftovers", cleaning)
    monkeypatch.setattr(pull_refs, "run_git", recording)
    stand.refresh(7)
    assert claimed and handed == [(descriptor,) for descriptor in claimed]
    assert cleaned == [True] * len(claimed)
    store_fetch_lock(home, store_key).release()  # released after the fetch

    monkeypatch.setattr(pull_refs, "FETCH_LOCK_WAIT_S", 0.0)
    delete_blob_entry(home, stand.published.slug, PULL_RECORD_BLOB_KIND, "7")
    held = store_fetch_lock(home, store_key)
    try:
        with pytest.raises(PullDataError) as busy:
            stand.refresh(7)
    finally:
        held.release()
    assert busy.value.state == "refreshing_elsewhere"
    assert stand.record(7) == "not_cached"


def test_a_served_pull_request_is_stale_by_its_record_or_its_last_try(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failing refresh is tried once a window, by this server and by the next command."""

    window = FRESHNESS_WINDOW_S
    assert served_pull(stand.published, 7).is_stale(FETCHED_AT, window_s=window)
    stand.refresh(7)
    served = served_pull(stand.published, 7)
    assert served.key == f"{stand.published.store_key}:pull/7"
    assert served.last is not None and served.last["outcome"] == "succeeded"
    assert not served.is_stale(FETCHED_AT + timedelta(seconds=window), window_s=window)
    later = FETCHED_AT + timedelta(seconds=window + 1)
    assert served.is_stale(later, window_s=window)

    # gh goes missing. The server's refresh fails and keeps how it ended beside the
    # record, where the next command reads it.
    monkeypatch.setattr(pulls, "utc_now", lambda: later)
    monkeypatch.setattr("metabrowser.builtin_plugins.github.gh.gh_executable", lambda: None)
    asyncio.run(served.refresh({"record"}))
    for tried in (served, served_pull(stand.published, 7)):
        assert tried.last is not None and tried.last["outcome"] == "gh_missing"
        assert tried.fetched_at == "2026-09-17T12:00:00Z"
        # Asked a moment ago, so gh is not asked again within the window.
        assert not tried.is_stale(later, window_s=window)
        assert tried.is_stale(later + timedelta(seconds=window + 1), window_s=window)


def test_after_a_rate_limit_no_automatic_attempt_runs_before_it_lifts(stand: _Stand) -> None:
    """``reset_at`` is obeyed, and not only reported; a limit with no reset waits a window."""

    window = FRESHNESS_WINDOW_S
    tried_at = FETCHED_AT + timedelta(hours=1)
    lifts_at = tried_at + timedelta(minutes=10)
    stamp = "%Y-%m-%dT%H:%M:%SZ"
    write_pull_refresh(
        stand.published.home,
        stand.published.slug,
        7,
        PullRefreshStamp(
            outcome="rate_limited",
            message="API rate limit exceeded",
            reset_at=lifts_at.strftime(stamp),
            at=tried_at.strftime(stamp),
        ),
        expected=read_pull_record(stand.published.home, stand.published.slug, 7),
    )
    limited = served_pull(stand.published, 7)
    past_the_window = tried_at + timedelta(seconds=window + 1)
    assert not limited.is_stale(past_the_window, window_s=window)
    assert not limited.is_stale(lifts_at - timedelta(seconds=1), window_s=window)
    assert limited.is_stale(lifts_at, window_s=window)

    assert limited.last is not None
    limited.last = {**limited.last, "reset_at": None}
    assert not limited.is_stale(tried_at, window_s=window)
    assert limited.is_stale(past_the_window, window_s=window)
    # Only a rate limit holds a refresh back past the window.
    limited.last = {**limited.last, "outcome": "gh_failed", "reset_at": lifts_at.strftime(stamp)}
    assert limited.is_stale(past_the_window, window_s=window)


def test_the_set_gives_one_state_for_a_number_and_keeps_a_bounded_number(stand: _Stand) -> None:
    """The numbers are request text, so memory is bounded, oldest first. The attended pull
    request and one whose refresh is running are never dropped, because something still
    writes to their state, and a second object for the number would miss it."""

    async def scenario() -> None:
        pulls_set = ServedPulls(stand.published)
        assert pulls_set.held(1) is None, "held reads nothing"
        attended = await pulls_set.attend(1)
        assert await pulls_set.companion(1) is attended
        running = await pulls_set.companion(2)
        running._refreshing = True  # pyright: ignore[reportPrivateUsage]
        oldest = await pulls_set.companion(3)
        for number in range(4, MAX_KEPT_PULLS + 1):
            await pulls_set.companion(number)
        assert pulls_set.held(MAX_KEPT_PULLS) is not None, "at the bound, nothing has gone"
        assert pulls_set.held(3) is oldest, "and asking for one renews it"
        await pulls_set.companion(MAX_KEPT_PULLS + 1)
        # Past the bound: 4 is now the oldest that may go, after 1 and 2, which may not.
        assert pulls_set.held(1) is attended and pulls_set.held(2) is running
        assert pulls_set.held(3) is oldest
        assert pulls_set.held(4) is None
        # Read again from disk, it is a new state, and the set still holds the bound.
        assert (await pulls_set.companion(4)).number == 4
        kept = [n for n in range(1, MAX_KEPT_PULLS + 2) if pulls_set.held(n) is not None]
        assert len(kept) == MAX_KEPT_PULLS
        assert pulls_set.key(9) == f"{stand.published.store_key}:pull/9"

    asyncio.run(scenario())


def test_a_pull_request_head_is_pinned_by_its_ref(stand: _Stand) -> None:
    stand.refresh(7)
    target = repository_store_target(git_dir=stand.published.git_dir)
    resolved = asyncio.run(resolve_pin(target, ref="refs/pull/7/head"))
    assert (resolved.commit_oid, resolved.ref) == (stand.origin["fork_head"], "refs/pull/7/head")
    for ref in ("refs/pull/0/head", "refs/pull/7/merge", "refs/pull/x/head", "refs/heads/topic"):
        with pytest.raises(InvalidSelectionError):
            asyncio.run(resolve_pin(target, ref=ref))


def test_a_commit_is_pinned_under_the_head_of_any_pull_request_it_is_the_tip_of(
    stand: _Stand,
) -> None:
    """View file on any pull request's Files changed switches by commit ID. The newest pull
    request wins by number, not by the text of its ref, and a ref the server was serving
    comes before any of them."""

    target = repository_store_target(git_dir=stand.published.git_dir)
    merged = stand.origin["merged_head"]
    assert asyncio.run(resolve_pin(target, oid=merged)).ref is None
    stand.refresh(8)
    assert asyncio.run(resolve_pin(target, oid=merged)).ref == "refs/pull/8/head"

    def also_at(ref: str) -> None:
        subprocess.run(
            ["git", "--git-dir", str(stand.published.git_dir), "update-ref", ref, merged],
            check=True,
        )

    # "9" sorts after "123" as text, and "refs/pull/200/merge" is no pull request's head.
    for ref in ("refs/pull/9/head", "refs/pull/123/head", "refs/pull/200/merge"):
        also_at(ref)
    assert asyncio.run(resolve_pin(target, oid=merged)).ref == "refs/pull/123/head"
    kept = asyncio.run(resolve_pin(target, oid=merged, keep_refs=("refs/pull/9/head",)))
    assert kept.ref == "refs/pull/9/head"
    # A commit no head has is served under no ref, as before.
    assert asyncio.run(resolve_pin(target, oid=stand.origin["topic"])).ref is None


def test_a_switch_by_commit_is_served_under_the_ref_it_names(
    pinned_pull: tuple[_Stand, TestClient],
) -> None:
    """View on branch switches by commit ID and names its pull request's head ref, so of two
    pull requests that share a head the page's own is the one served. A ref the commit is
    not the tip of is refused, as is a name no pin could be under."""

    stand, client = pinned_pull
    merged = stand.origin["merged_head"]
    stand.refresh(8)
    subprocess.run(
        [
            "git",
            "--git-dir",
            str(stand.published.git_dir),
            "update-ref",
            "refs/pull/12/head",
            merged,
        ],
        check=True,
    )

    def switch(body: dict[str, str]) -> Any:
        return client.post("/api/source/pin", json=body, headers=_JSON)

    newest = switch({"oid": merged})
    assert newest.status_code == 200, newest.text
    assert newest.json()["status"]["ref"] == "refs/pull/12/head"
    named = switch({"oid": merged, "under": "refs/pull/8/head", "view": "/view/"})
    assert named.status_code == 200, named.text
    assert (named.json()["changed"], named.json()["status"]["ref"]) == (True, "refs/pull/8/head")
    assert named.json()["view_href"] == "/view/"
    # The pull request's ref is elsewhere: the commit is the tip of pull request 7's head,
    # which the server would otherwise serve it under, and nothing is switched.
    elsewhere = switch({"oid": stand.origin["fork_head"], "under": "refs/pull/8/head"})
    assert (elsewhere.status_code, elsewhere.json()["code"]) == (409, "ref_moved")
    served = client.get("/api/source/status").json()
    assert (served["pin"], served["ref"]) == (merged, "refs/pull/8/head")
    for body in (
        {"ref": "refs/pull/8/head", "under": "refs/pull/8/head"},
        {"oid": merged, "under": "refs/pull/8/merge"},
        {"oid": merged, "under": "refs/heads/topic"},
        {"oid": merged, "under": 8},
    ):
        refused = client.post("/api/source/pin", json=body, headers=_JSON)
        assert refused.status_code == 400, (body, refused.text)
        assert refused.json()["code"] == "invalid_selection"


def test_a_switch_under_a_pull_requests_head_that_moved_on_switches_nothing(
    pinned_pull: tuple[_Stand, TestClient],
) -> None:
    """Review M1 on #511: a Changes diff drawn for an earlier head keeps View on branch.

    Its switch, and Browse code on a page whose record is as old, names that earlier head
    under ``refs/pull/7/head``, which is now at the newer one. Served under no ref, the
    page would land on a bare commit under a tooltip that called it this pull request's
    head; the route refuses with ``ref_moved``, says why in words, and the pin stays.
    """

    stand, client = pinned_pull
    earlier, head = stand.origin["fork_earlier"], stand.origin["fork_head"]
    away = client.post("/api/source/pin", json={"oid": stand.origin["topic"]}, headers=_JSON)
    assert away.status_code == 200, away.text
    before = client.get("/api/source/status").json()

    refused = client.post(
        "/api/source/pin",
        json={"oid": earlier, "under": "refs/pull/7/head", "view": "/view/"},
        headers=_JSON,
    )
    assert refused.status_code == 409, refused.text
    assert refused.json() == {
        "error": "refs/pull/7/head is no longer at that commit",
        "code": "ref_moved",
    }
    after = client.get("/api/source/status").json()
    assert (after["generation"], after["pin"], after["ref"]) == (
        before["generation"],
        stand.origin["topic"],
        before["ref"],
    )
    # The head the ref is at now is the pull request's, and is served under it.
    current = client.post(
        "/api/source/pin", json={"oid": head, "under": "refs/pull/7/head"}, headers=_JSON
    )
    assert current.status_code == 200, current.text
    assert current.json()["status"]["ref"] == "refs/pull/7/head"


def test_the_refresh_route_starts_or_joins_one_job(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    _stand, client = pinned_pull
    session = mirror_session(app)
    served = None if session is None else session.companion
    assert isinstance(served, ServedPull)
    release = threading.Event()
    runs: list[int] = []

    async def held(_asks: object) -> None:
        runs.append(7)
        # The job stays running until the test thread sets it.
        await held_until(release, 30)

    monkeypatch.setattr(served, "refresh", held)
    first = client.post(_REFRESH_ROUTE, json=_ASK_7, headers=_JSON)
    assert (first.status_code, first.headers["cache-control"]) == (202, "no-store")
    body = first.json()
    assert (body["refresh"], body["pull"]["number"], body["pull"]["refreshing"]) == (
        "started",
        7,
        True,
    )
    assert client.post(_REFRESH_ROUTE, json=_ASK_7, headers=_JSON).json()["refresh"] == "joined"
    assert _read(client, 7).json()["refreshing"] is True
    assert client.get("/api/source/status").json()["refreshing"] is True
    release.set()
    settle(client)
    assert runs == [7]
    assert _read(client, 7).json()["refreshing"] is False


def test_the_refresh_route_refuses_what_is_not_a_refresh_request(
    pinned_pull: tuple[_Stand, TestClient],
) -> None:
    _stand, client = pinned_pull
    assert client.get(_REFRESH_ROUTE).status_code == 405
    for content, status in (
        (b"[]", 400),
        (b"{", 400),
        (b'{"x": "' + b"y" * 2000 + b'"}', 413),
        # The number is required, whole, and within what a pull request's number can be.
        (b"{}", 400),
        (b'{"retry": true}', 400),
        (b'{"number": "7"}', 400),
        (b'{"number": true}', 400),
        (b'{"number": 0}', 400),
        (b'{"number": 7.5}', 400),
        (b'{"number": 10000000000}', 400),
        (b'{"number": 7, "retry": "yes"}', 400),
        (b'{"number": 7, "comparison": true}', 400),
        (b'{"number": 7, "prepare_comparison": null}', 400),
        (b'{"number": 7, "prepare_comparison": true}', 400),
        (b'{"number": 7, "prepare_comparison": "abc"}', 400),
        (b'{"number": 7, "retry": true, "prepare_comparison": "' + b"a" * 64 + b'"}', 400),
        (b'{"number": 7, "retry": true, "comparison": "yes"}', 400),
        (b'{"number": 7, "state": "open"}', 400),
        # The record an asker holds is named by its whole revision, and not while idle.
        (b'{"number": 7, "held": null}', 400),
        (b'{"number": 7, "held": "abc"}', 400),
        (b'{"number": 7, "held": 7}', 400),
        (
            b'{"number": 7, "held": "'
            + b"a" * 64
            + b'", "prepare_comparison": "'
            + b"a" * 64
            + b'"}',
            400,
        ),
    ):
        refused = client.post(_REFRESH_ROUTE, content=content, headers=_JSON)
        assert (refused.status_code, refused.json()["code"]) == (status, "invalid_request")
    # The application's own guards: another origin, a body not declared as JSON, and a
    # page for a pin the server no longer serves.
    other = {**_JSON, "origin": "https://example.invalid"}
    assert client.post(_REFRESH_ROUTE, json=_ASK_7, headers=other).status_code == 403
    plain = {"content-type": "text/plain"}
    assert client.post(_REFRESH_ROUTE, content=b"{}", headers=plain).status_code == 415
    outdated = client.post(_REFRESH_ROUTE, json=_ASK_7, headers={**_JSON, PIN_HEADER: "0" * 40})
    assert (outdated.status_code, outdated.json()["code"]) == (409, "pin_changed")


def test_a_refresh_answer_leaves_out_the_record_its_asker_holds(
    pinned_pull: tuple[_Stand, TestClient],
) -> None:
    """An ask that names the record it holds gets every field but that record (mb-jd08).

    A visible page asks every ``probe_every_s``; what the whole envelope cost each time
    is recorded beside ``pull_route.refresh_answer_pull``.
    """

    _stand, client = pinned_pull

    def ask(**fields: Any) -> tuple[int, dict[str, Any]]:
        answer = client.post(_REFRESH_ROUTE, json={"number": 7, **fields}, headers=_JSON)
        return answer.status_code, answer.json()["pull"]

    status, whole = ask()
    assert status == 200 and whole["record"]["number"] == 7 and "record_held" not in whole
    revision = whole["record_revision"]

    status, held = ask(held=revision)
    assert status == 200 and held["record_held"] is True and "record" not in held
    # Everything else an envelope says still arrives: the state, the verdict, the outcome.
    assert set(held) - {"record_held"} == set(whole) - {"record"}
    assert (held["record_revision"], held["state"], held["fetched_at"]) == (
        revision,
        whole["state"],
        whole["fetched_at"],
    )
    # The answer is smaller by the record, and by nothing else: the status, its verdict,
    # and the checks are not the record's, and change without it.
    saved = len(json.dumps(whole)) - len(json.dumps(held))
    assert abs(saved - len(json.dumps(whole["record"]))) < 32
    assert held["checks"] == whole["checks"] and held["readiness"] == whole["readiness"]

    # Another revision is a record the asker does not have, so it is sent.
    status, other = ask(held="0" * 64)
    assert status == 200 and other["record"] == whole["record"] and "record_held" not in other

    # A reader's own refresh may name it too, and its answer as it starts holds that record.
    status, started = ask(retry=True, held=revision)
    assert status == 202 and started["record_held"] is True and "record" not in started


def test_a_served_pull_request_pins_its_head_and_refreshes_beside_the_mirror(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Serve mode: the cold read pins the head, the pull route answers, a refresh runs in
    the coordinator, and the pin follows a newer head that refresh finds (mb-6a6w)."""

    monkeypatch.setattr("metabrowser.cli.git_pin_cli.stop_on_interrupt", lambda: None)
    # The session's freshness window reads the wall clock, so records do too here.
    monkeypatch.setattr(pulls, "utc_now", lambda: datetime.now(UTC).replace(microsecond=0))
    earlier, head = stand.origin["fork_earlier"], stand.origin["fork_head"]
    _move_pull_head(stand, earlier)
    stand.answer(_answering_head(stand, earlier))
    try:
        result = _serve(f"{CANONICAL}/pull/7")
        assert result.exit_code == 0, result.output
        assert f"Revision: {earlier} (refs/pull/7/head)\n" in result.stdout
        with TestClient(app) as client:
            status = settle(client)
            assert (status["pin"], status["pull_request"], status["stale"]) == (earlier, 7, False)
            envelope = _read(client, 7).json()
            assert (envelope["state"], envelope["pin"]) == ("current", earlier)
            assert envelope["record"]["pull"]["head"]["sha"] == earlier

            _move_pull_head(stand, head)
            stand.answer(scenario(stand.origin))
            started = client.post(_REFRESH_ROUTE, json=_ASK_7, headers=_JSON)
            assert started.status_code == 202 and started.json()["pull"]["refreshing"] is True
            status = settle(client)
            # The pull request's own job observed the mirror when it ended, and the pin,
            # served under the pull request's head, went with the ref it had just fetched.
            assert (status["follows"], status["ref"]) == (True, "refs/pull/7/head")
            assert (status["pin"], status["latest"]) == (head, head)
            envelope = _read(client, 7).json()
            assert envelope["last_refresh"]["outcome"] == "succeeded"
            assert (envelope["pin"], envelope["record"]["pull"]["head"]["sha"]) == (head, head)

            # A page drawn for the earlier head asks for the ref, which changes nothing now.
            taken = client.post("/api/source/pin", json={"ref": "refs/pull/7/head"}, headers=_JSON)
            assert taken.status_code == 200, taken.text
            assert taken.json()["status"]["pin"] == head

            # The record's age alone makes the served source stale.
            session = mirror_session(app)
            served = None if session is None else session.companion
            assert isinstance(served, ServedPull)
            served.fetched_at = "2020-01-01T00:00:00Z"
            served._last_attempt = None  # pyright: ignore[reportPrivateUsage]
            assert client.get("/api/source/status").json()["stale"] is True
    finally:
        serve_mirror(None)
        git_repo.clear_repo_cache()


def test_a_commit_pinned_by_its_id_stays_when_the_pull_request_it_heads_moves(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A commit opened by its ID stays put, also while it is a pull request's head.

    The mirror names such a pin by the pull request whose head it is, so the selector can
    say so, but the reader asked for a commit: the next push must not move it, and a pull
    request they never opened is not attended, so nothing probes it (A2 of review A on
    #745, reproduced as the review did: from a page on the branch, with no pull request
    attended, pin the head by ID and refresh). The newer head is reported as ``latest``.
    A request that names the ref, as Browse code and View on branch do with ``under``,
    follows it.
    """

    monkeypatch.setattr("metabrowser.cli.git_pin_cli.stop_on_interrupt", lambda: None)
    monkeypatch.setattr(pulls, "utc_now", lambda: datetime.now(UTC).replace(microsecond=0))
    earlier, head = stand.origin["fork_earlier"], stand.origin["fork_head"]
    _move_pull_head(stand, earlier)
    stand.answer(_answering_head(stand, earlier))

    def pin(client: TestClient, body: dict[str, str]) -> dict[str, Any]:
        answer = client.post("/api/source/pin", json=body, headers=_JSON)
        assert answer.status_code == 200, answer.text
        return answer.json()["status"]

    try:
        result = _serve(CANONICAL)
        assert result.exit_code == 0, result.output
        with TestClient(app) as client:
            assert settle(client)["pull_request"] is None
            assert client.post(_REFRESH_ROUTE, json=_ASK_7, headers=_JSON).status_code == 202
            _until(client, 7)
            by_id = pin(client, {"oid": earlier})
            assert (by_id["pin"], by_id["ref"]) == (earlier, "refs/pull/7/head")
            assert (by_id["follows"], by_id["pull_request"]) == (False, None)

            _move_pull_head(stand, head)
            stand.answer(scenario(stand.origin))
            assert client.post(_REFRESH_ROUTE, json=_ASK_7, headers=_JSON).status_code == 202
            deadline = time.monotonic() + 30
            while _read(client, 7).json()["record"]["pull"]["head"]["sha"] != head:
                assert time.monotonic() < deadline, "the refresh did not read the newer head"
                time.sleep(0.01)
            _until(client, 7)
            status = client.get("/api/source/status").json()
            assert (status["pin"], status["latest"]) == (earlier, head)
            assert (status["follows"], status["pull_request"]) == (False, None)

            named = pin(client, {"oid": head, "under": "refs/pull/7/head"})
            assert (named["pin"], named["follows"], named["pull_request"]) == (head, True, 7)
    finally:
        serve_mirror(None)
        git_repo.clear_repo_cache()


def test_a_record_another_process_published_moves_the_pin_on_that_pull_requests_head(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two servers on one store: the one that only reads the other's record follows too.

    The other process's refresh fetched the newer head into the shared store and wrote the
    record. This server ran no job, so nothing observed the mirror; the read that adopts
    the record asks for that (A7 of review A on #745).
    """

    monkeypatch.setattr("metabrowser.cli.git_pin_cli.stop_on_interrupt", lambda: None)
    monkeypatch.setattr(pulls, "utc_now", lambda: datetime.now(UTC).replace(microsecond=0))
    earlier, head = stand.origin["fork_earlier"], stand.origin["fork_head"]
    _move_pull_head(stand, earlier)
    stand.answer(_answering_head(stand, earlier))
    try:
        result = _serve(f"{CANONICAL}/pull/7")
        assert result.exit_code == 0, result.output
        with TestClient(app) as client:
            assert settle(client)["pin"] == earlier
            _move_pull_head(stand, head)
            stand.answer(scenario(stand.origin))
            time.sleep(1.1)  # A record's time has one-second resolution; this one is newer.
            assert stand.refresh(7).pull.head.sha == head
            assert client.get("/api/source/status").json()["pin"] == earlier
            assert _read(client, 7).json()["record"]["pull"]["head"]["sha"] == head
            deadline = time.monotonic() + 30
            while client.get("/api/source/status").json()["pin"] != head:
                assert time.monotonic() < deadline, "the pin did not follow the adopted head"
                time.sleep(0.01)
    finally:
        serve_mirror(None)
        git_repo.clear_repo_cache()


def test_a_switch_by_commit_id_back_to_the_head_keeps_the_pull_requests_ref(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A commit asked for by its ID alone: the merge base, and back to the head.

    Back on the head, the server serves it under ``refs/pull/7/head`` again, so the
    selector names the pull request rather than a bare commit, also after a branch was
    served in between. Asked for by ID, the head stays put (``follows`` is false) and the
    attended pull request stays the one the URL named: only a request that names the ref,
    as View on branch does with ``under``, follows it (A2 of review A, B5 of review B on
    #745).
    """

    monkeypatch.setattr("metabrowser.cli.git_pin_cli.stop_on_interrupt", lambda: None)
    monkeypatch.setattr(pulls, "utc_now", lambda: datetime.now(UTC).replace(microsecond=0))
    head = stand.origin["fork_head"]
    try:
        result = _serve(f"{CANONICAL}/pull/7")
        assert result.exit_code == 0, result.output
        with TestClient(app) as client:
            assert settle(client)["ref"] == "refs/pull/7/head"
            base = _read(client, 7).json()["record"]["comparison"]["base"]

            def pin(body: dict[str, str]) -> dict[str, Any]:
                answer = client.post("/api/source/pin", json=body, headers=_JSON)
                assert answer.status_code == 200, answer.text
                return answer.json()["status"]

            at_base = pin({"oid": base})
            assert (at_base["pin"], at_base["ref"], at_base["pull_request"]) == (base, None, 7)
            at_head = pin({"oid": head})
            assert (at_head["pin"], at_head["ref"]) == (head, "refs/pull/7/head")
            assert (at_head["follows"], at_head["pull_request"]) == (False, 7)
            # A branch served in between is the ref last served; the head is still the
            # pull request's.
            assert pin({"ref": DEFAULT_BRANCH})["ref"] == f"refs/remotes/origin/{DEFAULT_BRANCH}"
            assert pin({"oid": base})["ref"] is None
            again = pin({"oid": head})
            assert (again["pin"], again["ref"]) == (head, "refs/pull/7/head")
            assert (again["follows"], again["pull_request"]) == (False, 7)
    finally:
        serve_mirror(None)
        git_repo.clear_repo_cache()


def test_a_changes_url_anchoring_one_file_is_served_at_that_file(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    """GitHub's `#diff-<sha256 of the path>` opens the file it names on the Changes tab.

    The first open fetches the record, whose comparison lists the changed files; an
    anchor that names none of them opens the tab itself, and the banner says why.
    """

    monkeypatch.setattr("metabrowser.cli.git_pin_cli.stop_on_interrupt", lambda: None)
    app_txt = path_digest("src/app.txt")
    try:
        result = _serve(f"{CANONICAL}/pull/7/files#diff-{app_txt}R2")
        assert result.exit_code == 0, result.output
        served = next(line for line in result.stdout.splitlines() if line.startswith("Serving "))
        assert served.split()[3] == "http://127.0.0.1:8411/pull/7/files/src/app.txt"
        assert "Selection: pull-request files\nFile: src/app.txt\n" in result.stdout
        assert "Diff line: R2 (the Changes tab opens at the file, not the line)\n" in (
            result.stdout
        )
        with TestClient(app) as client:
            assert client.get("/pull/7/files/src/app.txt").status_code == 200
    finally:
        serve_mirror(None)
        git_repo.clear_repo_cache()
    try:
        result = _serve(f"{CANONICAL}/pull/7/files#diff-{path_digest('README.md')}")
        assert result.exit_code == 0, result.output
        served = next(line for line in result.stdout.splitlines() if line.startswith("Serving "))
        assert served.split()[3] == "http://127.0.0.1:8411/pull/7/files"
        note = next(line for line in result.stdout.splitlines() if line.startswith("File: "))
        assert note.startswith("File: not resolved: no file pull request 7 changes ")
        assert note.endswith("(file_not_changed); opening the Changes tab")
    finally:
        serve_mirror(None)
        git_repo.clear_repo_cache()


def test_a_pin_on_another_pull_requests_head_makes_it_the_attended_one(
    pinned_pull: tuple[_Stand, TestClient],
) -> None:
    """Status and staleness follow the pull request the code on screen belongs to, and a
    branch leaves the attended one as it was, since a way back to it is still its head."""

    stand, client = pinned_pull
    stand.refresh(8)
    session = mirror_session(app)
    assert session is not None
    assert client.get("/api/source/status").json()["pull_request"] == 7

    def pin(body: dict[str, str]) -> dict[str, Any]:
        answer = client.post("/api/source/pin", json=body, headers=_JSON)
        assert answer.status_code == 200, answer.text
        return answer.json()["status"]

    assert pin({"ref": "refs/pull/8/head"})["pull_request"] == 8
    attended = session.companion
    assert isinstance(attended, ServedPull) and attended.number == 8
    assert attended.key == f"{stand.published.store_key}:pull/8"
    assert pin({"ref": DEFAULT_BRANCH})["pull_request"] == 8
    assert session.companion is attended
    assert pin({"ref": "refs/pull/7/head"})["pull_request"] == 7
    # A switch by commit ID alone is named by the head it is, and attends nothing new: the
    # reader opened a commit. Naming the head too, as View on branch does, attends it.
    by_commit = pin({"oid": stand.origin["merged_head"]})
    assert (by_commit["ref"], by_commit["pull_request"]) == ("refs/pull/8/head", 7)
    assert by_commit["follows"] is False
    # The same commit asked for by the head's name is the same pin, which now follows the
    # head and attends its pull request.
    flipped = pin({"ref": "refs/pull/8/head"})
    assert (flipped["pin"], flipped["pull_request"], flipped["follows"]) == (
        stand.origin["merged_head"],
        8,
        True,
    )
    assert pin({"ref": "refs/pull/7/head"})["pull_request"] == 7
    assert pin({"ref": DEFAULT_BRANCH})["follows"] is True
    named = pin({"oid": stand.origin["merged_head"], "under": "refs/pull/8/head"})
    assert (named["ref"], named["pull_request"], named["follows"]) == ("refs/pull/8/head", 8, True)


def test_on_a_repository_url_only_a_readers_action_adds_a_pull_request_to_the_cache(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The checkpoint, and the rule behind it: a read, a link, and a request that is not a
    reader's own run no gh and write nothing, and a reader's Fetch opens the page.

    The fake gh's log and the source's directory are the evidence. A folder's guarantee is
    the import boundary; this is what holds on a mirror, where gh is always one call away.
    """

    stand.calls()
    home, slug = stand.published.home, stand.published.slug
    pulls_dir = home / source_pulls_directory(slug)
    try:
        _serving_repository_url(stand, monkeypatch)
        stand.calls()
        with TestClient(app) as client:
            settle(client)
            assert client.get("/pull/8").status_code == 200
            before = sorted(pulls_dir.iterdir()) if pulls_dir.exists() else []
            for _ in range(2):
                assert _read(client, 8).json()["reason"] == "not_cached"
            markdown = client.get(
                "/api/plugin/github/pull-markdown", params={"number": 8, "part": "body"}
            )
            assert (markdown.status_code, markdown.json()["code"]) == (404, "not_cached")
            automatic = client.post(_REFRESH_ROUTE, json={"number": 8}, headers=_JSON)
            assert (automatic.status_code, automatic.json()["refresh"]) == (200, "not_cached")
            assert automatic.json()["pull"]["refreshing"] is False
            for _ in range(10):
                assert not client.get("/api/source/status").json()["refreshing"]
            assert _gh_reads(stand) == []
            assert (sorted(pulls_dir.iterdir()) if pulls_dir.exists() else []) == before

            fetched = client.post(_REFRESH_ROUTE, json={"number": 8, "retry": True}, headers=_JSON)
            assert (fetched.status_code, fetched.json()["refresh"]) == (202, "started")
            assert fetched.json()["pull"]["state"] == "pending"
            while _read(client, 8).json()["refreshing"]:
                time.sleep(0.01)
            page = _read(client, 8).json()
            assert (page["state"], page["record"]["pull"]["number"]) == ("current", 8)
            assert any("pulls/8" in " ".join(args) for args in _gh_reads(stand))
            # Files changed compares the pull request's own commits, whatever is pinned.
            assert client.get(page["comparison_route"]).status_code == 200
            # Opening it moved no pin, and left the status naming no pull request.
            status = client.get("/api/source/status").json()
            assert (status["pull_request"], status["ref"]) == (
                None,
                f"refs/remotes/origin/{DEFAULT_BRANCH}",
            )
    finally:
        serve_mirror(None)
        git_repo.clear_repo_cache()


def test_an_automatic_request_refreshes_a_record_once_a_window_and_waits_for_a_rate_limit(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each number is held to one attempt per window, and a rate limit to its reset; a
    reader's own request is not held to either."""

    stand.refresh(8)
    now = [FETCHED_AT]
    monkeypatch.setattr(pulls, "utc_now", lambda: now[0])

    def ask(client: TestClient, **fields: Any) -> tuple[int, str]:
        answer = client.post(_REFRESH_ROUTE, json={"number": 8, **fields}, headers=_JSON)
        while _read(client, 8).json()["refreshing"]:
            time.sleep(0.01)
        return answer.status_code, answer.json()["refresh"]

    try:
        _serving_repository_url(stand, monkeypatch)
        with TestClient(app) as client:
            settle(client)
            assert ask(client) == (200, "not_due"), "just fetched"
            now[0] = FETCHED_AT + timedelta(seconds=FRESHNESS_WINDOW_S + 1)
            assert ask(client) == (202, "started"), "stale"
            assert _read(client, 8).json()["state"] == "current"
            assert ask(client) == (200, "not_due")

            # A failing refresh: asked again only after a window.
            stand.answer({**scenario(stand.origin), "api_failure": {"stderr": "x\n", "exit": 1}})
            now[0] += timedelta(seconds=FRESHNESS_WINDOW_S + 1)
            assert ask(client) == (202, "started")
            assert _read(client, 8).json()["last_refresh"]["outcome"] != "succeeded"
            assert ask(client) == (200, "not_due")
            assert ask(client, retry=True) == (202, "started"), "a reader is not held to it"
            now[0] += timedelta(seconds=FRESHNESS_WINDOW_S + 1)

            # A rate limit: past the window, and still not due until it lifts.
            lifts_at = now[0] + timedelta(minutes=30)
            path = "repos/octo/demo/pulls/8"
            stand.answer(
                _api(
                    scenario(stand.origin),
                    path,
                    {
                        "status": 403,
                        "headers": {
                            "X-Ratelimit-Remaining": "0",
                            "X-Ratelimit-Reset": str(int(lifts_at.timestamp())),
                        },
                        "body": {"message": "API rate limit exceeded"},
                    },
                )
            )
            assert ask(client) == (202, "started")
            last = _read(client, 8).json()["last_refresh"]
            assert (last["outcome"], last["reset_at"]) == (
                "rate_limited",
                lifts_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
            )
            now[0] += timedelta(seconds=FRESHNESS_WINDOW_S + 1)
            assert ask(client) == (200, "not_due"), "past the window, before the reset"
            now[0] = lifts_at
            stand.answer(scenario(stand.origin))
            assert ask(client) == (202, "started"), "the limit has lifted"
            assert _read(client, 8).json()["state"] == "current"
    finally:
        serve_mirror(None)
        git_repo.clear_repo_cache()


def test_past_the_bound_on_jobs_a_request_is_refused_and_starts_nothing(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A number already running is joined at the bound. The attended pull request's refresh
    is never refused, and a job that ends makes room. Asserted over the jobs that ran, with
    no gh, since what is bounded is starting them."""

    _stand, client = pinned_pull
    gate = threading.Event()
    ran: list[int] = []

    async def waiting(served: ServedPull, _asks: object) -> None:
        ran.append(served.number)
        await held_until(gate, 30)

    monkeypatch.setattr(ServedPull, "refresh", waiting)

    def ask(number: int) -> tuple[int, str]:
        answer = client.post(_REFRESH_ROUTE, json={"number": number, "retry": True}, headers=_JSON)
        return answer.status_code, answer.json()["refresh"]

    first_past = 100 + MAX_PULL_JOBS
    for number in range(100, first_past):
        assert ask(number) == (202, "started")
    assert ask(first_past) == (429, "too_many")
    refused = client.post(
        _REFRESH_ROUTE, json={"number": first_past, "retry": True}, headers=_JSON
    ).json()
    assert refused["code"] == "too_many" and refused["pull"]["refreshing"] is False
    assert ask(100) == (202, "joined"), "a number already running is joined at the bound"
    session = mirror_session(app)
    assert session is not None
    assert client.portal is not None
    assert client.portal.call(_attended_refresh, session) == "started"
    assert _read(client, first_past).json()["refreshing"] is False
    gate.set()
    while (
        _read(client, 100 + MAX_PULL_JOBS - 1).json()["refreshing"]
        or _read(client, 7).json()["refreshing"]
    ):
        time.sleep(0.01)
    assert ask(first_past) == (202, "started"), "the jobs ended, so there is room"
    while _read(client, first_past).json()["refreshing"]:
        time.sleep(0.01)
    assert sorted(ran) == sorted({*range(100, first_past), 7, first_past})
    assert len(ran) == MAX_PULL_JOBS + 2, "one job for each"


def test_on_a_real_session_a_queue_of_pull_requests_delays_neither_the_mirror_nor_the_attended(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Through the routes, with the real mirror and the real set, and only the time a refresh
    takes held on a gate: both go next after the job running, whatever is queued."""

    _stand, client = pinned_pull
    ran: list[object] = []
    release = threading.Semaphore(0)

    async def waiting(served: ServedPull, _asks: object) -> None:
        ran.append(served.number)
        await held_until(release, 30)

    original = StoreMirror.refresh

    async def recording(self: StoreMirror) -> Any:
        ran.append("mirror")
        await held_until(release, 30)
        return await original(self)

    monkeypatch.setattr(ServedPull, "refresh", waiting)
    monkeypatch.setattr(StoreMirror, "refresh", recording)

    def wait_for(count: int) -> None:
        deadline = time.monotonic() + 30
        while len(ran) < count and time.monotonic() < deadline:
            time.sleep(0.01)
        assert len(ran) >= count, ran

    def ask(number: int) -> None:
        answer = client.post(_REFRESH_ROUTE, json={"number": number, "retry": True}, headers=_JSON)
        assert answer.status_code == 202, answer.text

    for number in (100, 101, 102):
        ask(number)
    wait_for(1)
    # A reader's own request for the fetch a commit waits for: the attended job and the mirror's.
    fetch = client.post("/api/source/refresh", json={"for": "commit", "retry": True}, headers=_JSON)
    assert fetch.status_code == 202, fetch.text
    time.sleep(0.2)
    assert ran == [100], "the store has one job at a time"
    for count in range(2, 6):
        release.release()
        wait_for(count)
    release.release()
    session = mirror_session(app)
    assert session is not None
    while session.pull_refreshing(102) or session.pull_refreshing(7) or session.refreshing():
        time.sleep(0.01)
    assert ran == [100, 7, "mirror", 101, 102]


def test_the_attended_pull_request_may_run_one_over_the_bound_and_no_more(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Through the page's route as through the freshness row's, the attended number is not
    refused because other numbers filled the bound. It is one over the bound and not one per
    attended switch: past that it is refused like any other, and asking again finds room."""

    _stand, client = pinned_pull
    gate = threading.Event()
    ran: list[int] = []

    async def waiting(served: ServedPull, _asks: object) -> None:
        ran.append(served.number)
        await held_until(gate, 30)

    monkeypatch.setattr(ServedPull, "refresh", waiting)

    def ask(number: int) -> tuple[int, str]:
        answer = client.post(_REFRESH_ROUTE, json={"number": number, "retry": True}, headers=_JSON)
        return answer.status_code, answer.json()["refresh"]

    session = mirror_session(app)
    assert session is not None and client.portal is not None
    assert client.get("/api/source/status").json()["pull_request"] == 7
    for number in range(100, 100 + MAX_PULL_JOBS):
        assert ask(number) == (202, "started")
    assert ask(100 + MAX_PULL_JOBS) == (429, "too_many")
    assert ask(7) == (202, "started"), "the attended number, at the bound, on the page's route"
    assert ask(7) == (202, "joined")

    # Each switch onto another head used to start one more job past the bound.
    for number in (8, 9, 10):
        client.portal.call(session.attend, number)
        assert client.portal.call(_attended_refresh, session) == "too_many"
        assert ask(number) == (429, "too_many")
        assert _read(client, number).json()["refreshing"] is False

    # A source refresh that would refresh only that pull request says so, and starts nothing.
    monkeypatch.setattr(session, "_fetch_on_miss", True)
    monkeypatch.setattr(type(session), "_mirror_stale", lambda _self, _now: False)
    refused = client.post("/api/source/refresh", json={}, headers=_JSON)
    assert refused.status_code == 429, refused.text
    assert (refused.json()["refresh"], refused.json()["code"]) == ("too_many", "too_many")
    assert refused.json()["status"]["pull_request"] == 10
    assert session.pull_refreshing(10) is False

    gate.set()
    while any(session.pull_refreshing(number) for number in (*range(100, 100 + MAX_PULL_JOBS), 7)):
        time.sleep(0.01)
    assert sorted(ran) == sorted({*range(100, 100 + MAX_PULL_JOBS), 7}), "nothing past the bound"
    assert client.portal.call(_attended_refresh, session) == "started", "there is room now"
    while session.pull_refreshing(10):
        time.sleep(0.01)


def test_a_source_refresh_for_a_due_status_reads_nothing_once_a_hold_is_noted_before_its_turn(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The attended pull request's status alone is due, so the source's refresh starts its
    job beside the mirror's fetch, and the job waits behind that fetch for its turn at the
    store. A rate-limit hold noted meanwhile holds the status and the record alike. The job
    was asked for what was due and none of it still is, so it reads nothing; it read the
    record in full, as an ask for the record would have."""

    stand, client = pinned_pull
    # Past the status's window, and inside the record's while a probe vouches for it.
    now = _at(monkeypatch, FRESHNESS_WINDOW_S + 1)
    session = mirror_session(app)
    assert session is not None and client.portal is not None
    companion = session.companion
    assert isinstance(companion, ServedPull)

    def only_the_status_due() -> tuple[bool, bool]:
        companion.checks_due = True
        companion.probed_at = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        return (
            companion.status_due(now),
            companion.record_due(now, window_s=companion.record_window(now)),
        )

    assert client.portal.call(only_the_status_due) == (True, False)
    release = _gated_mirror_fetch(monkeypatch)
    logged_gh_calls(stand.tmp_path)
    answer = client.post("/api/source/refresh", json={}, headers=_JSON)
    assert answer.status_code == 202, answer.text
    assert session.pull_refreshing(7), "the status alone was due, so its job started"
    client.portal.call(partial(gh_budget.hold, "2026-09-17T13:00:00Z", now=now))
    release.set()
    _quiet(session)
    assert logged_gh_calls(stand.tmp_path) == []


def test_a_pages_ask_that_joins_a_job_for_the_record_leaves_it_reading_the_record(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A page's ask probes the pull request and finds its checks changed, and by then a
    reader's retry of a commit fetch has started its job, which waits behind the mirror's
    fetch for its turn at the store; the page's ask joins it. The retry asked for the
    record, which is what brings a newer head, so the job reads the record and its status
    after it, whoever joined. It read the status alone, as the page's ask would have."""

    from metabrowser.builtin_plugins.github import served_pull as served_module

    stand, client = pinned_pull
    # After the status was last read, so a change a probe finds in it is due.
    _at(monkeypatch, 5)
    # The probe is held below for as long as the test takes, not the page's usual wait.
    monkeypatch.setattr(served_module, "PROBE_WAIT_S", 30)
    session = mirror_session(app)
    assert session is not None
    probing, probed = threading.Event(), threading.Event()

    async def probe(*_args: object, **_kwargs: object) -> pulls.PullProbe:
        probing.set()
        await held_until(probed, 30)
        return pulls.PullProbe("checks_changed", {})

    monkeypatch.setattr(pulls, "probe_pull_request", probe)
    release = _gated_mirror_fetch(monkeypatch)
    fetch = client.post("/api/source/refresh", json={}, headers=_JSON)
    assert fetch.status_code == 202, fetch.text
    assert not session.pull_refreshing(7), "nothing of the pull request was due"
    logged_gh_calls(stand.tmp_path)
    answers: list[str] = []

    def page_ask() -> None:
        answer = client.post(_REFRESH_ROUTE, json={"number": 7}, headers=_JSON)
        answers.append(answer.json()["refresh"])

    page = threading.Thread(target=page_ask, name="page-ask")
    page.start()
    try:
        assert probing.wait(30), "the page's ask did not probe"
        retry = client.post(
            "/api/source/refresh", json={"for": "commit", "retry": True}, headers=_JSON
        )
        assert retry.status_code == 202, retry.text
        assert session.pull_refreshing(7)
    finally:
        probed.set()
        page.join(30)
    assert answers == ["joined"]
    release.set()
    _quiet(session)
    assert _read_the_record(logged_gh_calls(stand.tmp_path))


def test_a_pages_ask_refused_too_many_leaves_nothing_for_the_next_job(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Past the bound, a page's ask that found the status alone due is refused and starts
    nothing, and nothing of it is left for the pull request's next job: the reader's retry
    of a commit fetch that starts one later reads the record, as it asked. It read the
    status alone, as the refused ask would have."""

    stand, client = pinned_pull
    # After the status was last read, so a change a probe finds in it is due.
    _at(monkeypatch, 5)
    session = mirror_session(app)
    assert session is not None and client.portal is not None
    gate = threading.Event()
    queued = {*range(100, 100 + MAX_PULL_JOBS), 8}
    original = ServedPull.refresh

    async def held_or_read(served: ServedPull, *asks: Any) -> None:
        if served.number in queued:
            await held_until(gate, 30)
            return
        await original(served, *asks)

    async def checks_changed(*_args: object, **_kwargs: object) -> pulls.PullProbe:
        return pulls.PullProbe("checks_changed", {})

    monkeypatch.setattr(ServedPull, "refresh", held_or_read)
    monkeypatch.setattr(pulls, "probe_pull_request", checks_changed)

    def ask(number: int, **fields: Any) -> str:
        answer = client.post(_REFRESH_ROUTE, json={"number": number, **fields}, headers=_JSON)
        return answer.json()["refresh"]

    for number in range(100, 100 + MAX_PULL_JOBS):
        assert ask(number, retry=True) == "started"
    # The attended pull request's one place past the bound is held by an earlier attended.
    client.portal.call(session.attend, 8)
    assert ask(8, retry=True) == "started"
    client.portal.call(session.attend, 7)
    logged_gh_calls(stand.tmp_path)
    assert ask(7) == "too_many"
    gate.set()
    _quiet(session, queued)
    retry = client.post("/api/source/refresh", json={"for": "commit", "retry": True}, headers=_JSON)
    assert retry.status_code == 202, retry.text
    _quiet(session)
    assert _read_the_record(logged_gh_calls(stand.tmp_path))


def test_a_commit_url_newer_than_the_record_refreshes_the_pull_request_to_serve_it(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only the pull request's refresh fetches refs/pull/7/head, which brings the commit."""

    monkeypatch.setattr("metabrowser.cli.git_pin_cli.stop_on_interrupt", lambda: None)
    earlier, head = stand.origin["fork_earlier"], stand.origin["fork_head"]
    _move_pull_head(stand, earlier)
    stand.answer(_answering_head(stand, earlier))
    stand.refresh(7)
    _move_pull_head(stand, head)
    stand.answer(scenario(stand.origin))
    stand.calls()
    try:
        result = _serve(f"{CANONICAL}/pull/7/commits/{head[:7]}")
        assert result.exit_code == 0, result.output
        assert f"Revision: {head}" in result.stdout
        reads = [call for call in stand.calls() if call["args"][:1] == ["api"]]
        assert reads, "the pull request was read again"
        with TestClient(app) as client:
            status = client.get("/api/source/status").json()
            assert (status["pin"], status["selection_state"]) == (head, None)
    finally:
        serve_mirror(None)
        git_repo.clear_repo_cache()


def test_a_base_branch_folded_by_case_is_put_back(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The mirror update's check and restore wrap the pull request's fetch too.

    A fold needs a filesystem that ignores case, so the check is told it found one. The
    fetch and the restore are Git's: the base branch the fetch advanced is back.
    """

    async def ignores_case(target: Any) -> bool:
        return True

    monkeypatch.setattr(pull_refs, "store_ignores_case", ignores_case)
    monkeypatch.setattr(pull_refs, "folded_refs", lambda **_: ("refs/remotes/origin/x",))
    _move_origin_ref(stand, "refs/heads/topic", stand.origin["draft_head"])
    with pytest.raises(PullDataError) as folded:
        stand.refresh(7)
    assert folded.value.state == "fetch_failed" and "letter case" in str(folded.value)
    mirrored = asyncio.run(ref_commit(stand.published, "refs/remotes/origin/topic"))
    assert mirrored == stand.origin["topic"]
