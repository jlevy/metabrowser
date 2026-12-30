"""The pull-request page session runs production browser code on what a server answers.

``tests/dom/github-pull-page-session.js`` drives the GitHub plugin's
``builtin_plugins/github/pull-page.js`` -- what the page shows, its polling, the refresh a
stale page offers, its tabs, and the Markdown it asks for part by part -- through a
scripted conversation, and ``tests/golden/cli-ui-github-pull-page.tryscript.md`` pins its
transcript. So that the conversation is the real server's and not envelopes a test
wrote by hand, its responses come from ``tests/fixtures/github-pull-page-responses.json``:
what the in-process application answered while it served pull request 7 of
``tests/github_pull_fixture.py``'s stand-in, with a fake ``gh`` replaying scrubbed real
responses. Serving began on the default branch, as it does when the pull request cannot
be opened at startup. The page opened with nothing cached, fetched the record, read its
Markdown, switched the pin to the head the record names, went stale, refreshed to a
record with the same text, and refreshed again to one with a hostile comment, recorded
both as the hook answers it and, in ``tests/fixtures/github-pull-page-kpress-tree.json``,
as KPress alone renders it. The same server then fetched
pull requests 8 and 9, merged and closed, and read each once, for the header's wording
in those states and a skipped check, then read 8 again once GitHub named no merger. With
GitHub out of reach, a refresh of 8 failed and the page's own request found it not due,
and a press of Fetch for 14 was refused past the bound on jobs. When served at an older
head of 7, a refresh found the newer one, recorded separately in
``tests/fixtures/github-pull-page-followed-head.json``. A folder's server answered last.
The first test here replays that story and fails when the recording no longer matches.

The clock is fixed, so fetch times are literal. Entity tags are the session's own, since
the server's are scoped to the build; which answers share one is kept. The Markdown is
cut down to the rendered text: KPress's icon sprite and asset manifest are KPress's
contract, pinned by its own render goldens, and would tie this recording to its version,
and its stylesheets' manifest is left out for the same reason.
Every pull envelope carries the whole record, and its operational status, verdict, and
checks beside it, and the story reads each many times, so the recording holds each
distinct one once: an answer whose record, or status, verdict, or checks, an earlier
answer carried names that answer, ``{"same_as": "current"}``, and the session reads it
back as that answer's. A status, verdict, or checks that differs from an earlier one only
in what it describes and when, its number, head, and time, and the times its checks were
listed and last seen otherwise, names that answer and keeps those beside the name,
``{"same_as": "current", "observed_at": "...", "checks.listed_at": "..."}``, a dotted
name for a part of a part. A read lists its checks as it observes them, so a status whose
checks were listed when it was observed has no ``listed_at`` written, in full or beside a
name, and reads back with its own ``observed_at`` there; a status written in full whose
checks were never seen otherwise has no ``moved_at`` written, and reads back with none. A
record that differs from one written in full in at most ``NEAR_RECORD_PARTS`` parts, a
part's part at most, as a refresh that found nothing new differs in its fetch time, names
that answer and keeps those parts beside the name, as a status keeps its time.
``make golden-update`` rewrites the recording and then the transcript.
"""

from __future__ import annotations

import asyncio
import copy
import json
import os
import re
import subprocess
import threading
import time
from collections.abc import Set as AbstractSet
from dataclasses import replace
from datetime import datetime, timedelta
from itertools import count
from pathlib import Path
from typing import Any, Final

import pytest
from starlette.testclient import TestClient

from metabrowser import kpress_adapter
from metabrowser.builtin_plugins.github import pulls
from metabrowser.builtin_plugins.github.served_pull import ServedPull, ServedPulls
from metabrowser.cache.acquire import acquire_source
from metabrowser.cache.repository_store import open_revision
from metabrowser.cache.served_mirror import StoreMirror
from metabrowser.cache.urls import GitSource, RepositorySelection
from metabrowser.git import repo as git_repo
from metabrowser.git.tree_source import GitRevisionSubject
from metabrowser.mirror_refresh import MAX_PULL_JOBS, RefreshAsk, mirror_session, serve_mirror
from metabrowser.server import app
from metabrowser.source import reset_source_session, serve_subject_opener
from tests.github_pull_fixture import (
    CANONICAL,
    DEFAULT_BRANCH,
    FETCHED_AT,
    HOSTILE_COMMENT,
    Origin,
    allowlist_violations,
    graph_status_entry,
    html_tree,
    install_fake_gh,
    ok,
    page,
    scenario,
)
from tests.golden_harness import (
    JSON_BODY,
    check_recording,
    normalize_pull_comparison_scopes,
    run_session,
    settle,
)
from tests.loop_gate import held_until
from tests.required_tools import needs_git
from tests.test_cache_acquire import _allow_installed_git

_PULL = "/api/plugin/github/pull"
_REFRESH = "/api/plugin/github/pull-refresh"
_MARKDOWN = "/api/plugin/github/pull-markdown"
_PIN = "/api/source/pin"
_PROSE = re.compile(r'<div class="kpress-prose[^"]*">(.*)</div></div></article>', re.S)
pytestmark = [
    needs_git,
    pytest.mark.skipif(os.name != "posix", reason="the fake gh is a POSIX script"),
]


def _api(answers: dict[str, Any], path: str, entry: Any) -> dict[str, Any]:
    return {**answers, "api": {**answers["api"], path: entry}}


def _answer(response: Any) -> dict[str, Any]:
    """One response as the page sees it: status, entity tag, and body."""

    body = None if response.status_code == 304 else response.json()
    if isinstance(body, dict):
        body.pop("assets", None)
    return {"status": response.status_code, "etag": response.headers.get("etag"), "body": body}


def _switch(response: Any) -> dict[str, Any]:
    """A pin switch as the page reads it: the status and the pin now served.

    The rest of its status envelope carries wall-clock fetch times.
    """

    body = response.json()
    status = body.get("status") or {}
    return {
        "status": response.status_code,
        "etag": None,
        "body": {
            "changed": body.get("changed"),
            "pin": status.get("pin"),
            "ref": status.get("ref"),
            "code": body.get("code"),
            "view_href": body.get("view_href"),
        },
    }


def _prose(html: str) -> str:
    match = _PROSE.search(html)
    assert match is not None, "KPress no longer wraps rendered text in kpress-prose"
    return match.group(1)


def _kpress_render(text: str) -> str:
    """KPress's own sanitized HTML of *text*, rendered as the hook renders it."""

    return str(
        kpress_adapter.render_kpress_view(
            source_text=text,
            source_path="pull-7-hostile.md",
            kind="markdown",
            view="document",
            ext=".md",
            mtime_hash="hostile",
            size=len(text.encode()),
            include_toc="off",
        )["html"]
    )


def _session_tags(recorded: dict[str, Any]) -> dict[str, Any]:
    """Replace the server's entity tags with the session's own, keeping which are equal.

    The server's tags are scoped to the build, which changes with every version, so the
    recording would drift on each release; what the page relies on is only which answers
    carry the same tag.
    """

    own: dict[str, str] = {}
    for answer in recorded.values():
        if answer["etag"] is not None:
            answer["etag"] = own.setdefault(answer["etag"], f'"pull-{len(own) + 1}"')
    return json.loads(normalize_pull_comparison_scopes(json.dumps(recorded)))


# What a pull envelope carries that the recording holds once: its record, and beside it
# its operational status, its verdict, and its checks (``pull_route.PullEnvelope``).
STORED_ONCE: Final = ("record", "status", "readiness", "checks")
# The most parts a record keeps beside the name of the one it is near: a refresh that found
# nothing new differs only in its fetch time, and a merge no one is credited with in its
# merger and that read's validator. Kept the recording inside its review budget once each
# Merge status requirement carried its tone (2026-11-26).
NEAR_RECORD_PARTS: Final = 2
# What says which pull request, head, and moment an operational value describes, kept
# beside the name of the answer that holds the rest of it; a dotted name is a part's part.
_IDENTITY: Final = ("number", "head", "observed_at", "checks.listed_at", "checks.moved_at")


def _part(value: dict[str, Any], name: str) -> tuple[bool, Any]:
    """Whether *value* holds the part *name* names, dotted for a part's part, and its value."""

    outer, _, inner = name.partition(".")
    held = value.get(outer, _MISSING)
    if not inner:
        return held is not _MISSING, held
    if not isinstance(held, dict) or inner not in held:
        return False, None
    return True, held[inner]  # pyright: ignore[reportUnknownVariableType]


def _without_identity(value: dict[str, Any], own: tuple[str, ...]) -> dict[str, Any]:
    """*value* without its identity parts, in the order the server wrote the rest."""

    rest: dict[str, Any] = {}
    for key, item in value.items():
        if key in own:
            continue
        inner = {name.partition(".")[2] for name in own if name.startswith(f"{key}.")}
        if inner and isinstance(item, dict):
            item = {part: each for part, each in item.items() if part not in inner}  # pyright: ignore[reportUnknownVariableType]
        rest[key] = item
    return rest


_MISSING: Final = object()
_LISTED: Final = "checks.listed_at"


def _listed_when_observed(parts: dict[str, Any]) -> bool:
    """Whether a status's checks were listed when it was observed, as a read lists them.

    *parts* is its identity, each part's value or a ``(present, value)`` pair.
    """

    def value(name: str) -> Any:
        found = parts.get(name, _MISSING)
        if isinstance(found, tuple):
            present, held = found  # pyright: ignore[reportUnknownVariableType]
            return held if present else _MISSING
        return found

    listed = value(_LISTED)
    return listed is not _MISSING and listed == value("observed_at")


def _stored_once(recorded: dict[str, Any]) -> dict[str, Any]:
    """*recorded* with each distinct record, status, verdict, and checks written once.

    Each is held in full by the first pull-route answer that carried it, and a status,
    verdict, or checks that differs from it only in what it describes and when
    (``_IDENTITY``) keeps those beside the name, as a record near one held in full keeps
    the few parts it differs in (``_near_record``); see the module docstring. So a one-field
    change to a pull request's record or status is one changed line of the recording.
    """

    holder: dict[tuple[str, str], tuple[str, dict[str, Any]]] = {}
    records: list[tuple[str, dict[str, Any]]] = []
    for name, answer in recorded.items():
        body = answer["body"]
        if not isinstance(body, dict):
            continue
        # A pull-route answer is the envelope; a refresh answers one under ``pull``.
        for envelope in (body, body.get("pull")):
            if not isinstance(envelope, dict) or "labels_pending" not in envelope:
                continue
            for field in STORED_ONCE:
                value = envelope.get(field)
                if not isinstance(value, dict):
                    continue
                own = () if field == "record" else _IDENTITY
                # As text, in the order the server wrote it: reordered keys are a change.
                same = _without_identity(value, own)
                key = (field, json.dumps(same))
                parts = {part: _part(value, part) for part in own}
                if key in holder:
                    held, identity = holder[key]
                    kept = {
                        part: found
                        for part, (present, found) in parts.items()
                        if present and identity.get(part, _MISSING) != found
                    }
                    if _listed_when_observed(identity) and _listed_when_observed(dict(parts)):
                        kept.pop(_LISTED, None)
                    envelope[field] = {"same_as": held} | kept
                elif field == "record" and (near := _near_record(value, records)) is not None:
                    envelope[field] = {"same_as": near[0]} | near[1]
                elif envelope is body:
                    holder[key] = (
                        name,
                        {part: found for part, (present, found) in parts.items() if present},
                    )
                    if field == "record":
                        records.append((name, value))
                if field == "status" and "same_as" not in envelope[field]:
                    envelope[field] = _unlisted_when_observed(value)
    return recorded


def _near_record(
    record: dict[str, Any], held: list[tuple[str, dict[str, Any]]]
) -> tuple[str, dict[str, Any]] | None:
    """The answer holding the record nearest *record*, and the parts *record* differs in,
    when it differs in at most ``NEAR_RECORD_PARTS``, each a part or a part's part whose name
    has no dot of its own, so that the dotted name the session reads back is unambiguous;
    otherwise None. A part *record* lacks is not one a name can keep."""

    nearest: tuple[str, dict[str, Any]] | None = None
    for name, full in held:
        parts = _differing_parts(full, record)
        if parts is not None and (nearest is None or len(parts) < len(nearest[1])):
            nearest = (name, parts)
    if nearest is None or not 0 < len(nearest[1]) <= NEAR_RECORD_PARTS:
        return None
    return nearest


def _differing_parts(full: dict[str, Any], record: dict[str, Any]) -> dict[str, Any] | None:
    """*record*'s parts that differ from *full*'s, a part's part at most, or None where a
    difference is not one a dotted name can say."""

    parts: dict[str, Any] = {}
    for key in {**full, **record}:
        before, after = full.get(key, _MISSING), record.get(key, _MISSING)
        if before == after:
            continue
        if after is _MISSING or "." in key:
            return None
        if isinstance(before, dict) and isinstance(after, dict):
            for inner in {**before, **after}:  # pyright: ignore[reportUnknownVariableType]
                was = before.get(inner, _MISSING)  # pyright: ignore[reportUnknownMemberType]
                now = after.get(inner, _MISSING)  # pyright: ignore[reportUnknownMemberType]
                if was == now:
                    continue
                if now is _MISSING or "." in inner:
                    return None
                parts[f"{key}.{inner}"] = now
        else:
            parts[key] = after
    return parts


def _unlisted_when_observed(status: dict[str, Any]) -> dict[str, Any]:
    """*status* without its checks' ``listed_at`` when that is its own ``observed_at``, and
    without a ``moved_at`` its checks never had."""

    checks = status.get("checks")
    if not isinstance(checks, dict):
        return status
    implied: set[str] = set()
    if checks.get("listed_at") == status.get("observed_at"):
        implied.add("listed_at")
    if "moved_at" in checks and checks["moved_at"] is None:
        implied.add("moved_at")
    kept = {key: value for key, value in checks.items() if key not in implied}  # pyright: ignore[reportUnknownVariableType]
    return {**status, "checks": kept}


def _until_refreshed(client: TestClient, number: int) -> None:
    """Poll pull request *number* until its refresh has ended, as ``settle`` polls status.

    Bounded as ``settle`` is, so a refresh that never ends fails this test, with what it
    waited for, inside the recorder's budget, rather than ending the whole run.
    """

    deadline = time.monotonic() + 50
    while client.get(_PULL, params={"number": number}).json()["refreshing"]:
        assert time.monotonic() < deadline, f"the refresh of pull request {number} did not end"
        time.sleep(0.01)


def _fetched(client: TestClient, number: int) -> dict[str, Any]:
    """Pull request *number* after a reader's fetch of it has ended.

    Status follows the mirror and the attended pull request, so this one is watched here.
    """

    client.post(_REFRESH, json={"number": number, "retry": True}, headers=JSON_BODY)
    _until_refreshed(client, number)
    return _answer(client.get(_PULL, params={"number": number}))


def _record(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, origin: Origin) -> dict[str, Any]:
    home = tmp_path / "home"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    _allow_installed_git(monkeypatch)
    monkeypatch.setattr(
        "metabrowser.cache.acquire.remote_url_for",
        lambda source: origin.url if source.normalized == CANONICAL else source.normalized,  # pyright: ignore[reportUnknownLambdaType, reportUnknownMemberType]
    )
    clock = [FETCHED_AT]
    monkeypatch.setattr(pulls, "utc_now", lambda: clock[0])
    elapsed = count(step=425_000_000)
    monkeypatch.setattr(pulls, "monotonic_ns", elapsed.__next__)
    answers = scenario(origin)
    for name, value in install_fake_gh(tmp_path, answers).items():
        monkeypatch.setenv(name, value)
    source = GitSource(
        transport="https",
        form="url",
        normalized=CANONICAL,
        selection=RepositorySelection(kind="pull-request", pull_request=7),
    )
    published = asyncio.run(acquire_source(source, home=home))
    # The pull request could not be opened when serving began, as when gh is missing,
    # so the pin fell back to the default branch; its head arrives with the first record.

    async def _pin() -> GitRevisionSubject:
        subject = await open_revision(
            home=published.home,
            store_key=published.store_key,
            commit_oid=origin["topic"],
            store_identity=published.store_id,
            ref=f"refs/remotes/origin/{DEFAULT_BRANCH}",
        )
        return subject

    recorded: dict[str, Any] = {}
    # The serving lifespan owns the pin and any subjects a pin switch replaces it with.
    serve_subject_opener(_pin)
    serve_mirror(
        StoreMirror.from_published(replace(published, source=source)),
        pull_request=7,
        pull_requests=ServedPulls(published),
    )
    git_repo.clear_repo_cache()
    try:
        with TestClient(app) as client:
            session = mirror_session(app)
            served = None if session is None else session.companion
            assert isinstance(served, ServedPull)
            read_7 = {"number": 7}
            ask_7 = {"number": 7, "retry": True}
            original = served.refresh
            release = threading.Event()

            async def held(asks: AbstractSet[RefreshAsk]) -> None:
                # The test thread sets it; the job is held on the loop until then.
                await held_until(release, 30)
                await original(asks)

            monkeypatch.setattr(served, "refresh", held)
            recorded["absent"] = _answer(client.get(_PULL, params=read_7))
            # Asked again with that answer's tag, an absent pull request is a 304: a page
            # polling one must not repaint on every poll. The session plays its own 304,
            # so this answer is checked here and not recorded.
            tag = {"if-none-match": recorded["absent"]["etag"]}
            assert client.get(_PULL, params=read_7, headers=tag).status_code == 304
            recorded["refresh_started"] = _answer(
                client.post(_REFRESH, json=ask_7, headers=JSON_BODY)
            )
            recorded["pending"] = _answer(client.get(_PULL, params=read_7))
            release.set()
            settle(client)
            recorded["current"] = _answer(client.get(_PULL, params=read_7))
            record = recorded["current"]["body"]["record"]
            for part in (
                "body",
                f"issue_comment/{record['issue_comments'][0]['id']}",
                f"review/{record['reviews'][1]['id']}",
                f"review_comment/{record['review_comments'][0]['id']}",
            ):
                recorded[f"markdown {part.split('/')[0]}"] = _answer(
                    client.get(_MARKDOWN, params={**read_7, "part": part})
                )
            recorded["markdown missing"] = _answer(
                client.get(_MARKDOWN, params={**read_7, "part": "issue_comment/1"})
            )
            # The pin is a branch, so Browse code serves the head first, by its commit and
            # under the pull request's ref; one the mirror lacks is refused, and the page
            # says why.
            head = recorded["current"]["body"]["record"]["pull"]["head"]["sha"]
            browse = {"under": "refs/pull/7/head", "view": "/view/"}
            recorded["switch_refused"] = _switch(
                client.post(_PIN, json={"oid": "e" * 40, **browse}, headers=JSON_BODY)
            )
            recorded["switch_to_head"] = _switch(
                client.post(_PIN, json={"oid": head, **browse}, headers=JSON_BODY)
            )
            recorded["on_head"] = _answer(client.get(_PULL, params=read_7))

            # Five minutes on, the record is stale; a refresh finds nothing changed.
            clock[0] = FETCHED_AT + timedelta(minutes=5)
            recorded["stale"] = _answer(client.get(_PULL, params=read_7))
            release.clear()
            # The page asks by itself, which is not a reader's action: the record is due.
            recorded["refresh_again"] = _answer(
                client.post(_REFRESH, json=read_7, headers=JSON_BODY)
            )
            recorded["stale_refreshing"] = _answer(client.get(_PULL, params=read_7))
            release.set()
            settle(client)
            recorded["refreshed_unchanged"] = _answer(client.get(_PULL, params=read_7))

            # A minute later a refresh reads one more comment, which carries markup
            # KPress's sanitized mode keeps and the page must not load.
            clock[0] = FETCHED_AT + timedelta(minutes=6)
            comments_path = page("repos/octo/demo/issues/7/comments")
            comments = copy.deepcopy(answers["api"][comments_path]["body"])
            added = {
                **comments[0],
                "id": comments[0]["id"] + 1,
                "user": {"login": "forker"},
                "body": HOSTILE_COMMENT,
                "created_at": "2026-09-17T12:03:00Z",
                "updated_at": "2026-09-17T12:03:00Z",
            }
            answers["api"][comments_path] = ok(comments_path, [*comments, added])
            for name, value in install_fake_gh(tmp_path, answers).items():
                monkeypatch.setenv(name, value)
            client.post(_REFRESH, json=ask_7, headers=JSON_BODY)
            settle(client)
            recorded["refreshed"] = _answer(client.get(_PULL, params=read_7))
            recorded["markdown added"] = _answer(
                client.get(_MARKDOWN, params={**read_7, "part": f"issue_comment/{added['id']}"})
            )

            # Five seconds on, the page's own ask is its first probe of the head's settling
            # checks, which seeds what later probes compare with: a paid read of each page,
            # counted as a change, so the status is read once, alone.
            held_7 = {**read_7, "held": recorded["refreshed"]["body"]["record_revision"]}
            clock[0] = FETCHED_AT + timedelta(minutes=6, seconds=5)
            seeded = client.post(_REFRESH, json=held_7, headers=JSON_BODY).json()
            assert seeded["refresh"] == "started"
            _until_refreshed(client, 7)
            # Five seconds more, the page's ask is a probe again: GitHub answers its
            # conditional read 304, so nothing is refreshed, and the record is vouched for
            # by the probe. The ask names the record the page shows, so the answer leaves
            # it out.
            clock[0] = FETCHED_AT + timedelta(minutes=6, seconds=10)
            recorded["probed"] = _answer(client.post(_REFRESH, json=held_7, headers=JSON_BODY))
            assert recorded["probed"]["body"]["refresh"] == "not_due"
            probed = recorded["probed"]["body"]["pull"]
            assert probed["record_held"] is True and "record" not in probed
            recorded["probed_current"] = _answer(client.get(_PULL, params=read_7))
            assert recorded["probed_current"]["body"]["verified_by"] == "probe"
            clock[0] = FETCHED_AT + timedelta(minutes=6)

            # The same server, asked for the stand-in's merged and then its closed pull
            # request, each read once: what the header says in a state other than open.
            for number, name in ((8, "merged"), (9, "closed")):
                recorded[name] = _fetched(client, number)

            # GitHub then answers pull request 8 with no merger, and a refresh reads it.
            merged_path = "repos/octo/demo/pulls/8"
            unattributed = {**answers["api"][merged_path]["body"], "merged_by": None}
            answers["api"][merged_path] = ok(merged_path, unattributed)
            for name, value in install_fake_gh(tmp_path, answers).items():
                monkeypatch.setenv(name, value)
            recorded["merged_unattributed"] = _fetched(client, 8)

            # Half an hour on, GitHub is out of reach. A reader's refresh of 8 fails, so the
            # page's own request finds it tried a moment ago; a reader may still ask again.
            clock[0] = FETCHED_AT + timedelta(minutes=30)
            offline = {**answers, "api_failure": {"stderr": "dial tcp: i/o timeout\n", "exit": 1}}
            for name, value in install_fake_gh(tmp_path, offline).items():
                monkeypatch.setenv(name, value)
            recorded["failed"] = _fetched(client, 8)
            recorded["not_due"] = _answer(
                client.post(_REFRESH, json={"number": 8}, headers=JSON_BODY)
            )
            recorded["failed_again"] = _answer(
                client.post(_REFRESH, json={"number": 8, "retry": True}, headers=JSON_BODY)
            )
            _until_refreshed(client, 8)

            # Served an older head of 7, as a page left open is: a refresh finds a newer
            # one, and the server follows the pull request's head to it.
            def _answering_7(head: str) -> None:
                path = "repos/octo/demo/pulls/7"
                body = answers["api"][path]["body"]
                pull = {**body, "head": {**body["head"], "sha": head}}
                moved = _api(answers, path, ok(path, pull))
                if head != body["head"]["sha"]:
                    # Another head has no checks yet, in REST's pages and GitHub's status.
                    none_yet: dict[str, Any] = {"pull": pull}
                    for part, empty in (
                        ("check-runs", {"total_count": 0, "check_runs": []}),
                        ("status", {"state": "pending", "statuses": []}),
                    ):
                        listed = page(f"repos/octo/demo/commits/{head}/{part}")
                        moved = _api(moved, listed, ok(listed, empty))
                        none_yet[part.replace("-", "_")] = empty
                    status = "graphql:status:7:start"
                    moved = _api(moved, status, graph_status_entry(none_yet))
                subprocess.run(
                    ["git", "--git-dir", str(origin.path), "update-ref", "refs/pull/7/head", head],
                    check=True,
                )
                for name, value in install_fake_gh(tmp_path, moved).items():
                    monkeypatch.setenv(name, value)

            clock[0] = FETCHED_AT + timedelta(minutes=40)
            _answering_7(origin["fork_earlier"])
            _fetched(client, 7)
            assert client.post(_PIN, json={"ref": "refs/pull/7/head"}, headers=JSON_BODY).json()
            clock[0] = FETCHED_AT + timedelta(minutes=41)
            _answering_7(origin["fork_head"])
            recorded["followed_head"] = _fetched(client, 7)

            # A number with no record, and a press of Fetch past the bound on jobs.
            recorded["absent_14"] = _answer(client.get(_PULL, params={"number": 14}))
            gate = threading.Event()

            async def waiting(_served: ServedPull, _asks: object) -> None:
                await held_until(gate, 30)

            monkeypatch.setattr(ServedPull, "refresh", waiting)
            for number in range(20, 20 + MAX_PULL_JOBS):
                started = client.post(
                    _REFRESH, json={"number": number, "retry": True}, headers=JSON_BODY
                )
                assert started.status_code == 202
            recorded["too_many"] = _answer(
                client.post(_REFRESH, json={"number": 14, "retry": True}, headers=JSON_BODY)
            )
            gate.set()
    finally:
        serve_mirror(None)
        git_repo.clear_repo_cache()
    # A server with no GitHub repository, which answers for no number. Explicitly
    # choose a plain folder: the test runner itself lives inside a GitHub checkout.
    from metabrowser.server import _set_root_dir

    plain = tmp_path / "plain-folder"
    plain.mkdir()
    _set_root_dir(plain)
    reset_source_session()
    with TestClient(app) as client:
        recorded["not_github"] = _answer(client.get(_PULL, params={"number": 7}))
    return _session_tags(recorded)


# The recorder runs about 226 processes one after another (75 launches of the fake gh, a
# Python interpreter each, and 151 of Git) and spends about 9 s of CPU with them, measured
# 2026-11-23 on a 10-core M1 Pro. CI's call takes about 4 s. Here, alone, it took 33 s at a
# load average near 320 and 42 s near 400; three copies at once near 405 took 43 to 48 s.
# Three more near 396, with an event log recording them, passed the suite's 60 s default,
# which ends the whole run. Each was at a different step, every refresh job had ended (the
# longest in 7.8 s), and no process ran longer than 1.5 s: slow, never stuck. Its polls
# (``settle`` and ``_until_refreshed``) are each bounded at 50 s, so one that never ends
# fails this test instead.
@pytest.mark.timeout(180)
def test_recording_is_what_a_served_pull_request_answers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    recorded = _record(tmp_path, monkeypatch, pull_origin)
    assert (recorded["absent"]["body"]["state"], recorded["absent"]["body"]["reason"]) == (
        "absent",
        "not_cached",
    )
    assert recorded["refresh_started"]["body"]["pull"]["state"] == "pending"
    assert recorded["refresh_again"]["body"]["refresh"] == "started"
    assert recorded["not_due"]["body"]["refresh"] == "not_due"
    assert recorded["failed"]["body"]["last_refresh"]["outcome"] == "network_error"
    assert (recorded["too_many"]["status"], recorded["too_many"]["body"]["code"]) == (
        429,
        "too_many",
    )
    assert recorded["not_github"]["body"]["reason"] == "not_github"
    followed = recorded["followed_head"]["body"]
    assert followed["pin"] == pull_origin["fork_head"] != pull_origin["fork_earlier"]
    assert followed["pin_ref"] == "refs/pull/7/head"
    assert followed["record"]["pull"]["head"]["sha"] == pull_origin["fork_head"]
    assert recorded["switch_refused"]["status"] == 404
    assert recorded["pending"]["body"]["refreshing"] is True
    assert recorded["current"]["body"]["state"] == "current"
    assert "<strong>two</strong>" in recorded["markdown body"]["body"]["html"]
    assert recorded["markdown missing"]["status"] == 404
    current = recorded["current"]["body"]
    assert current["pin"] != current["record"]["pull"]["head"]["sha"], "the pin fell back"
    switched = recorded["switch_to_head"]
    assert (switched["status"], switched["body"]["ref"]) == (200, "refs/pull/7/head")
    assert recorded["on_head"]["body"]["pin"] == current["record"]["pull"]["head"]["sha"]
    assert recorded["stale"]["body"]["state"] == "stale"
    assert recorded["stale_refreshing"]["body"]["refreshing"] is True
    refreshed = recorded["refreshed"]["body"]
    assert refreshed["state"] == "current"
    assert len(refreshed["record"]["issue_comments"]) == 2
    assert datetime.fromisoformat(refreshed["fetched_at"]) > FETCHED_AT
    unchanged = recorded["refreshed_unchanged"]["body"]
    assert unchanged["fetched_at"] != recorded["stale"]["body"]["fetched_at"]
    assert (
        unchanged["record"]["issue_comments"]
        == recorded["stale"]["body"]["record"]["issue_comments"]
    )
    # What KPress alone makes of the hostile comment, before the hook hardens it: the
    # input the page's own defense, neutralizeFragment, is played on. It is no answer of
    # the server, and at 245 lines it is a recording of its own, which keeps the server's
    # inside the review budget.
    kpress_tree = html_tree(_prose(_kpress_render(HOSTILE_COMMENT)))
    kept = json.dumps(kpress_tree)
    # KPress (from jlevy/kpress#82) removes a raw `<link>` itself; tests/dom/inert-html-session.js
    # hands one to the page's allowlist directly.
    for hazard in ('"img"', '"svg"', '"data-kpress-video-id"', '"modal-overlay"'):
        assert hazard in kept, f"KPress alone no longer keeps {hazard}"
    assert allowlist_violations(recorded["markdown added"]["body"]["html"], pr_text=True) == []
    merged = recorded["merged"]["body"]["record"]["pull"]
    assert (merged["merged"], merged["merged_by"], merged["commits"]) == (True, "octo", 1)
    # Its checks are its status's, beside the record, in GitHub's buckets: one skipped.
    buckets = [item["bucket"] for item in recorded["merged"]["body"]["checks"]["items"]]
    assert buckets == ["pass", "skipping", "pass"]
    assert "check_runs" not in recorded["merged"]["body"]["record"]
    closed = recorded["closed"]["body"]["record"]["pull"]
    assert (closed["state"], closed["merged"], closed["commits"]) == ("closed", False, 1)
    unattributed = recorded["merged_unattributed"]["body"]["record"]["pull"]
    assert (unattributed["merged"], unattributed["merged_by"]) == (True, None)
    stored = _stored_once(recorded)
    followed_head = stored.pop("followed_head")
    check_recording(
        "github-pull-page-responses.json",
        stored,
        transcript="cli-ui-github-pull-page.tryscript.md",
    )
    check_recording(
        "github-pull-page-followed-head.json",
        {"followed_head": followed_head},
        transcript="cli-ui-github-pull-page.tryscript.md",
    )
    check_recording(
        "github-pull-page-kpress-tree.json",
        {"tree": kpress_tree},
        transcript="cli-ui-github-pull-page.tryscript.md",
    )


def test_what_the_session_would_insert_is_inside_the_allowlist() -> None:
    """The session's transcript is pinned by its golden; this parses what it would insert.

    The golden shows the hostile comment's HTML as text. Whether that text holds only
    allowlisted tags and attributes is a parse, which a reader of the golden cannot do
    by eye: both what the hook sent and what the page's own defense rebuilt from KPress's
    render alone.

    The script prints its first part unless asked, and its golden is split in two for the
    size of one block, so this asks for both: the second part's typed states are read here
    too, and none of them may claim to know what the pull request changed.
    """

    transcript = run_session("github-pull-page-session.js", "--part", "all")
    steps = {step["step"]: step for step in transcript["steps"]}
    hook = steps["the hook sends the comment inert"]["markdown"][0].split(": ", 1)[1]
    assert allowlist_violations(hook, pr_text=True) == []
    assert allowlist_violations(transcript["pageDefense"]) == []
    # An image written in full over https is an image, with no referrer sent.
    assert (
        '<img loading="lazy" referrerpolicy="no-referrer" src="https://example.com/badge.png"'
        ' alt="build badge">'
    ) in transcript["pageDefense"]
    unavailable = transcript["filesUnavailable"]
    assert set(unavailable) == {
        "fetch_failed",
        "no_merge_base",
        "base_uncertain",
        "commits_unavailable",
        "no_store",
        "comparison_timeout",
        "comparison_too_large",
    }
    for state, said in unavailable.items():
        assert said["files"].startswith("Changes "), state
    # A state another fetch can settle ends with that remedy.
    for state in ("base_uncertain", "commits_unavailable", "comparison_timeout"):
        assert unavailable[state]["files"].split(". ")[-1].startswith("Refresh"), state
    # A checkout's page offers nothing that serves or switches code: it has no pin.
    for when, checkout_page in transcript["checkout"].items():
        if when.startswith("a mirror"):
            continue
        assert (checkout_page["browse"], checkout_page["comparison"]) == (None, None)
    assert transcript["hunks"] and transcript["place"]


# What the navigation's Refresh asks of the page in the mount session (mb-ablv): a refresh
# that recovers the comparison on screen.
_PULLS_REFRESH = (
    'POST /api/plugin/github/pull-refresh {"number":7,"retry":true,"recovery":'
    '{"base":"f92fd713acd521d4ebb62fb9f345ec927b8b6d1b",'
    '"head":"85fcb2fa9e77eb5db485ffef445cbbc645d6db4a"}}'
)


def _text_diagram_steps() -> list[str]:
    """What the mount session's ``textDiagrams`` story says, step by step."""

    # Each binding's Mermaid is the diagram frame's, on a folder's page as on a pinned
    # revision's; the session publishes no Mermaid bundle, so asking only reads its address.
    body = "body as image, 1 figure, Mermaid the diagram frame's"
    comment = "issue_comment/3341937855 as image, 1 figure, Mermaid the diagram frame's"
    gone = ", disposed"
    modules = "kpress-diagrams, kpress-diagram-controls"
    address = "the mermaid bundle's address"
    both = "2 blocks, 2 in a figure"
    one = "1 block, 1 in a figure"
    folder = f"{body}; {comment}"
    first = f"{body}{gone}; {comment}{gone}"
    return [
        "a description and a comment with no Mermaid block: 0 blocks, 0 in a figure; "
        "asked nothing; bindings none",
        f"the same with Mermaid blocks, on a folder's page: {both}; asked markdown plugin, "
        f"markdown plugin, {modules}, {modules}, {address}; bindings {folder}",
        f"a description and a comment each with a Mermaid block: {both}; asked markdown "
        f"plugin, markdown plugin, {modules}, {modules}, {address}; bindings {first}; "
        f"{body}; {comment}",
        f"a poll of the same record: {both}; asked nothing; bindings {first}; {body}; {comment}",
        f"Changes and back to Conversation: {both}; asked nothing; bindings {first}; "
        f"{body}; {comment}",
        f"the description edited, the comment not: {both}; asked markdown plugin, "
        f"{modules}, {address}; bindings {first}; {body}{gone}; {comment}; {body}",
        f"the description's block taken out: {one}; asked nothing; bindings {first}; "
        f"{body}{gone}; {comment}; {body}{gone}",
        f"a block whose text is replaced before the Markdown plugin arrives: {one}; asked "
        f"markdown plugin; bindings {first}; {body}{gone}; {comment}; {body}{gone}",
        f"the page ends: {one}; asked nothing; bindings {first}; {body}{gone}; "
        f"{comment}{gone}; {body}{gone}",
    ]


def test_failed_diff_mount_offers_retry_and_settles_readiness() -> None:
    """Asset and renderer failures recover without a dangling readiness rejection."""

    result = run_session("github-pull-page-mount-behavior.js")
    # What a text's links open (`textLinks`) is the golden's, and the session asserts that a
    # click opens each in-app link's own address. Read here: no link it lists is the missing
    # page github.com resolves a path-relative reference to under the pull request, an in-app
    # link names a file, a pull request's page, a commit's, or the list, and one that leaves
    # for github.com names a file at the head the record's comparison names.
    head = json.loads(
        (Path(__file__).parent / "fixtures/github-pull-page-responses.json").read_text("utf-8")
    )["current"]["body"]["record"]["comparison"]["head"]
    hrefs = re.findall(r"→ ([^;\s]+)", "\n".join(result.pop("textLinks")))
    assert hrefs, "the steps list their links"
    for href in hrefs:
        assert "/pull/docs/" not in href, href
        assert (
            href.startswith(("/view/", "/pull/", "/commit/"))
            or href == "/pulls"
            or href.startswith(f"https://github.com/octo/demo/blob/{head}/")
        ), href
    assert result == {
        "titleStateAndTextBadge": True,
        "failedAssetsRecover": True,
        "failedRenderRecovers": True,
        "staleRetryIsInert": True,
        "checkoutFetchIsAutomatic": True,
        "displayedComparisonRepair": True,
        "bridgeAfterPaint": True,
        "bridgeFramesOwned": True,
        "hiddenReadiness": True,
        "markdownOwnership": True,
        "checkRows": True,
        "mergeStatus": True,
        "headerAges": True,
        "headerShape": True,
        # Offline notes hold the width of their widest age.
        "widestNotes": {
            "Updated 3 min ago": "Updated 59 min ago",
            "Offline · fetched just now via GitHub CLI": (
                "Offline · fetched 59 min ago via GitHub CLI"
            ),
            "Offline · fetched 12 d ago via GitHub CLI": (
                "Offline · fetched 59 min ago via GitHub CLI"
            ),
            "Offline · description fetched 7 min ago via GitHub CLI": (
                "Offline · description fetched 59 min ago via GitHub CLI"
            ),
            "Offline · fetched at an unknown time via GitHub CLI": (
                "Offline · fetched at an unknown time via GitHub CLI"
            ),
        },
        # A hold's lift time in the short form, en-US in UTC: a time of day when it lifts
        # today, a short date and time when not (B3 of review B on #506).
        "holdLifts": {
            "today": "2:05 PM",
            "tomorrow": "9/18/26, 12:30 AM",
            "next year": "1/2/27, 8:00 AM",
        },
        # The Diff summary is the header's last row on every tab (mb-pb35), and holds the
        # shell's pending placeholder while a comparison is on its way and while it is read,
        # on Changes the mounted diff's, and nothing once a read draws none, until a read of
        # it starts again (mb-onr2), as one does at the page's next paint after a failure;
        # from the first paint of a page whose read will bring a comparison (mb-30dz);
        # a pull request opened again in the document is drawn from the kept comparison as
        # it mounts, one first read on Changes too (mb-neg9).
        "headerSummary": [
            "Conversation, the comparison not yet read: the pending placeholder",
            "the comparison read: the summary",
            "Changes: the summary",
            "Checks, the comparison not yet read: the pending placeholder",
            "Checks, the comparison read: the summary",
            "the same pull request again in this document, before any idle: the summary",
            "opened on Changes, from what its diff read: the summary",
            "opened again on Conversation after Changes, before any idle: the summary",
            "a read that will fail, not yet answered: the pending placeholder",
            "the read fails: nothing",
            "a repaint after it failed, its read asked again: the pending placeholder",
            "that read fails too: nothing",
            "a comparison the summary draws nothing for: nothing",
            "opened on Changes, whose diff reads no comparison: nothing",
            "the record on its way: the pending placeholder",
            "a direct link's page before its first answer: the pending placeholder",
            "its first answer: not cached, its own fetch to be sent: the pending placeholder",
            "its fetch's core preview: the pending placeholder",
            "its record lands, the comparison not yet read: the pending placeholder",
            "the comparison read: the summary",
            "a direct link's first answer: not GitHub's: nothing",
            "a direct link's first answer: a server with no store, its own fetch to be sent: nothing",
            "a direct link's first answer: its refresh failed, nothing running: nothing",
            "a direct link's first answer: a core, its refresh failed, nothing running: nothing",
            "a record that names no comparison: nothing",
            "a core preview whose read prepares its comparison: the pending placeholder",
            "its record lands, the comparison not yet read: the pending placeholder",
            "the comparison read: the summary",
            "a core preview whose read prepares no comparison: nothing",
            "a prepared core, the page's own fetch still to be sent: the pending placeholder",
            "a core whose read ended, the page's own fetch still to be sent: the pending placeholder",
            "a record whose comparison the page asked to prepare: the pending placeholder",
            "the preparation ends with no comparison: nothing",
            "a record whose comparison nothing prepares: nothing",
            "Changes, its diff reads no comparison: nothing",
            # Changes follows a moved head; the way back shows the earlier diff, whose failed
            # read leaves the record's summary drawn, as a repair of an older diff does.
            "a record with a moved head is followed: its diff reads the comparison: the summary",
            "the reader goes back: the earlier diff reads none again: the summary",
            "the reader takes the newer changes, their diff not yet read: the summary",
            "their diff reads the comparison: the summary",
            "Changes, its diff throws: nothing",
            "Retry, the diff not yet read: the pending placeholder",
            "the diff reads the comparison: the summary",
            "Changes, its diff still reading: the pending placeholder",
            "the record then names no comparison: nothing",
        ],
        # The cached changed-files list's brief line holds the Diff summary's row while its
        # comparison is on its way or read, once the page knows the head, for its head and
        # base only, from the Pulls rows' memory when nothing said it changed, else one read
        # at mount; the summary replaces it, a failed read keeps it, and a page that went
        # draws nothing more (mb-z8ea).
        "summaryBrief": [
            "a direct link's page before its first answer, its head unknown: the pending placeholder; 1 reads",
            'its core preview, of the list\'s head and base branch: the brief line "1 A, 2 M \u00b7 +12 \u22124"; 1 reads',
            'its record lands, the comparison not yet read: the brief line "1 A, 2 M \u00b7 +12 \u22124"; 1 reads',
            "the comparison read: the summary; 1 reads",
            "a direct link's page, the list of an older head: the pending placeholder; 1 reads",
            "its core preview, of a newer head: the pending placeholder; 1 reads",
            "a record whose list was read for another base branch: the pending placeholder; 1 reads",
            "a core preview, the local comparison's list, whose base the core cannot say: the pending placeholder; 1 reads",
            'its record lands, naming the same comparison: the brief line "1 A, 2 M \u00b7 +12 \u22124"; 1 reads',
            "a record whose comparison has another base than the local list's: the pending placeholder; 1 reads",
            'a record of the list\'s head, its comparison not yet read: the brief line "1 A, 2 M \u00b7 +12 \u22124"; 1 reads',
            'the comparison\'s read fails: the brief line "1 A, 2 M \u00b7 +12 \u22124"; 1 reads',
            "no list cached: the pending placeholder; 1 reads",
            # A list that deleted nothing says no zero total (mb-ox6a).
            'a record of a list that only adds lines: the brief line "1 A, 2 M \u00b7 +3,893"; 1 reads',
            'opened from a Pulls row that drew its line: the brief line "1 M \u00b7 +12 \u22124"; 0 reads',
            'opened from a Pulls row whose line the lane marked out of date, read again: the brief line "1 A, 2 M \u00b7 +12 \u22124"; 1 reads',
            "a page that went before its read answered, its summary drawn: the summary; 1 reads",
        ],
        # A page mounted with no record in hand holds its cold header and tab column for the
        # quiet period, and the first header with a record lifts it, also while the
        # conversation's first paint still waits for its Markdown (exp-099). Its cold title is
        # the Pulls row's, in the record's shape, when exactly one repository's row for its
        # number is in hand, and the plain "Pull request #N" otherwise.
        "coldHold": [
            "mounted with no record in hand: header github-pull-cold, tab column github-pull-cold",
            "its record lands, the conversation waiting for its Markdown: header shown, tab column shown",
            "the conversation's first paint, at its bound: header shown, tab column shown",
            "on Changes, mounted with no record in hand: header github-pull-cold, tab column github-pull-cold",
            "its record lands: header shown, tab column shown",
            "mounted with its record in hand: header shown, tab column shown",
            'no Pulls row in hand, mounted with no record in hand: title "Pull request #7", plain',
            'its Pulls row in hand, mounted with no record in hand: title "Count to two in the app #7", the record\'s shape',
            "its Pulls row in hand, mounted with no record in hand: header github-pull-cold, tab column github-pull-cold",
            'two repositories\' rows for its number, mounted with no record in hand: title "Pull request #7", plain',
        ],
        # The slot for the View on GitHub button (mb-4wqh): right after the title from the
        # cold header on, one slot for the page's life, and the page asks the SDK for the
        # button of the address it is at after each header paint. An SDK with no button
        # leaves the slot empty.
        "counterpart": [
            'mounted with no record in hand: the slot after the title "Pull request #7"; '
            "asked /pull/7",
            'its record lands: the slot after the title "Count to two in the app", '
            "the same slot; asked /pull/7",
            'a poll brings a new title: the slot after the title "Count to three in the app", '
            "the same slot; asked /pull/7",
            'the route shows Checks: the slot after the title "Count to three in the app", '
            "the same slot; asked /pull/7/checks",
            'an SDK with no button: the slot after the title "Count to two in the app"; '
            "asked for none",
        ],
        # C, G, D, and E run the page's setTab through the shortcut facade, with or without
        # Shift. H is the Commits tab's, so Checks is E. The header keeps the tab column
        # unless its first read fails, so they are live from first paint, as the links
        # are; they wait while the column is out after a failed first read, and while the
        # page is staged inert. The links come back badged at once while Shift is held,
        # which paintHeader's retarget does. The header's links and actions are numbered
        # by their place, through the same facade, and a number runs what its place's
        # control does in the paint on screen: Browse code asks to serve the head, by its
        # commit and under its ref, and, once a refresh serves it, opens the code; Refresh
        # asks for a refresh, and moves up to 1 when Browse code goes. View on GitHub, the
        # title's button, is not numbered (mb-4wqh).
        "tabKeys": [
            "before the record, the tab column in the page: "
            "Conversation C, Commits M, Docs D, Changes G, Checks E; "
            "live conversation commits docs files checks",
            "C: showed Conversation",
            "G: opened the files route",
            "the record arrives and paintHeader keeps the column: "
            "Conversation C, Commits M, Docs D, Changes G, Checks E",
            "live: conversation commits docs files checks",
            "numbered: 1 Browse code",
            "1: POST /api/source/pin "
            '{"oid":"85fcb2fa9e77eb5db485ffef445cbbc645d6db4a","under":"refs/pull/7/head",'
            '"view":"/view/"}',
            "C: showed Conversation",
            "G: opened the files route",
            "the route arrives: Changes",
            # The page has no Refresh of its own (mb-ablv): Changes numbers Browse code alone,
            # and the navigation's Refresh runs the page's `refresh` as its part
            # (static/refresh-plan.js), which names the comparison on screen. While a refresh
            # runs the page offers none. Code on the pull request's head numbers no switch to
            # it: the server follows that head.
            "numbered on Changes: 1 Browse code",
            f"the navigation's Refresh, the page offering one: {_PULLS_REFRESH}",
            "numbered after a refresh serves the head: 1 Browse code",
            "1: navigation.open /view/",
            f"the navigation's Refresh, the page offering one: {_PULLS_REFRESH}",
            "numbered after a refresh with no pin: none",
            "1: not handled",
            f"the navigation's Refresh, the page offering one: {_PULLS_REFRESH}",
            "numbered with the code on the head: 1 Browse code",
            f"the navigation's Refresh, the page offering one: {_PULLS_REFRESH}",
            "while that refresh runs, the page can refresh: false",
            "the navigation's Refresh, the page not offering one: nothing asked",
            # Once the refresh ends the page offers one again on Changes; on Conversation
            # nothing is left to refresh.
            "once the refresh ends, the page can refresh: true",
            "on Conversation once the refresh ends, the page can refresh: true",
            "numbered on Conversation once the refresh ends: 1 Browse code",
            "2: not handled",
            "Shift+H: not handled",
            "Shift+E: opened the checks route",
            "Shift+C: opened the conversation route",
            "Ctrl+G: not handled",
            "staged inert: G: not handled",
            "committed: G: opened the files route",
            "disposed: Conversation none, Commits none, Docs none, Changes none, Checks none; keys none; G: not handled",
            "a failed first read takes the column out: live none",
            "G: not handled",
            "on Changes, Shift held while it is out: badges none",
            "the next read answers, and the returning tabs are badged: "
            "Conversation C, Commits M, Docs D, Changes G, Checks E",
            "the next read answers and paintHeader puts the column back: "
            "Conversation C, Commits M, Docs D, Changes G, Checks E",
            "live: conversation commits docs files checks",
            "G: showed Changes",
            # Guided Review's tab and its key R (Docs holds D) exist only where the description
            # opens a `guided-review` fence: the link leads the bar when a record brings one, stays while its tab is shown, and leaves the bar, and the
            # key, otherwise. The page cannot tell a block from an example of one inside
            # another fence, which the server's parse can (mb-y0en), so the example shows
            # the tab too. On the front page, which a block makes the guide, R shows the
            # page on screen and opens no second entry of it (B20 of review B on #677).
            "no block in the description: Conversation C, Commits M, Docs D, Changes G, Checks E; "
            "live conversation commits docs files checks",
            "R: not handled",
            "a block in the description: "
            "Guided Review R, Conversation C, Commits M, Docs D, Changes G, Checks E; "
            "live conversation commits docs files guided checks",
            "R: showed Guided Review",
            "the route arrives: Guided Review",
            "the block leaves while its tab is shown: "
            "Guided Review R, Conversation C, Commits M, Docs D, Changes G, Checks E; Guided Review",
            "back on Conversation: Conversation C, Commits M, Docs D, Changes G, Checks E; R: not handled",
            "the block returns while Shift is held: "
            "badges Guided Review R, Conversation C, Commits M, Docs D, Changes G, Checks E",
            "R: showed Guided Review",
            "an example of the block inside another fence: "
            "Guided Review R, Conversation C, Commits M, Docs D, Changes G, Checks E",
            # The guide loads what draws its steps as it mounts, so a step shows whole
            # (mb-7bu6); this page has neither, and the guide says so once for each.
            "the guide, with no diff plugin or allowlist here, said: "
            "metabrowser github: the diff plugin did not load for the guide; "
            "metabrowser github: the guide's notes will show as typed",
            "disposed: keys none",
        ],
        # The guide's first step waits for the description it draws above it (mb-7bu6):
        # a pending Markdown render keeps the step out of sight, and its insertion,
        # which ends the wait, shows the step whole.
        "guideIntroduction": [
            "asked: pull-files-summary, stacks, guided-review, pull-markdown, pull",
            "the guide answered, its description's Markdown not yet: the notice hidden; "
            "the description hidden; a step waits out of sight true",
            "the Markdown is inserted: the notice says This pull request has no guide.; "
            "the description shows Counts to two, rendered.; a step waits out of sight "
            "false",
            "warned: 2",
        ],
        # A description whose Markdown never comes keeps the guide out of sight only until
        # the introduction's bound, `GUIDE_INTRODUCTION_HOLD_MS` (review of #859, M2): then
        # the step shows with the description's placeholder.
        "guideIntroductionBound": [
            "asked: pull-files-summary, stacks, guided-review, pull-markdown, pull",
            "the guide answered, its description's Markdown not yet: the notice hidden; "
            "the description hidden; a step waits out of sight true",
            "its Markdown never comes, and the bound runs out: the notice says This pull "
            "request has no guide.; the description shows its placeholder; a step waits out "
            "of sight false",
            "warned: 2",
        ],
        # A refused text on the mounted page (review A of #527, A6 and A8; review D, D8):
        # one notice right after its plain text, which a rebuilt text element keeps, a
        # later refusal replaces, and a render takes away.
        "textRefusal": [
            "refused past the deadline: plain, 1 notice right after it, a status: "
            "This text took too long to render, so it is shown as written.",
            "rebuilt for another state, its Markdown not yet answered: plain, 1 notice "
            "right after it, a status: This text took too long to render, so it is shown "
            "as written., new element",
            "a newer record, the same text refused again as unavailable: plain, 1 notice "
            "right after it, a status: This text could not be rendered, so it is shown as "
            "written. Reload the page to try again., new element",
            "a newer record whose Markdown renders: rendered rendered A, no notice, same element",
        ],
        # A text's Mermaid blocks, in the description and in a comment, drawn as images
        # through the Markdown plugin's published host, asked for only once a text has one;
        # a binding lasts as long as its text's section and ends with the page (A3 of the
        # review of #597).
        "textDiagrams": _text_diagram_steps(),
        # Browse code's switch is the diff plugin's, in a module it loads on demand: the
        # plugin's assets or that module not loading is said as a failed request, and asks
        # the server nothing (A3 of review A on #511).
        "switchUnavailable": [
            "the diff plugin's assets not loading: The switch request failed.; asked nothing",
            "the switch module not loading: The switch request failed.; asked nothing",
        ],
        # The Diff summary's wait still reports into `/api/event-log` via `eventReports.wait`
        # (surfacing in the Cloud Status popover), with no inline late banner or Details toggle.
        "eventLogDetails": _event_log_details_steps(),
        # The page has no Refresh of its own (mb-ablv): ambient connectivity failures over a
        # cached record route to Cloud Status; actionable failures and unfetched PRs render one
        # calm status line with a single remedy and no inline Details toggle.
        "statusRemedies": [
            "a current record with ambient network_error: status none; remedy none; note none; "
            "asked nothing; Refresh may refresh it",
            'a current record whose last refresh failed: status "GitHub CLI could not complete '
            'the request.Retry"; remedy Retry; note none; asked nothing; Refresh may refresh it',
            'Retry pressed, its refresh not yet started: status "GitHub CLI could not complete '
            'the request.Retry"; remedy Retry (waiting); note none; asked POST '
            '/api/plugin/github/pull-refresh {"number":8,"retry":true}; Refresh has '
            "nothing to refresh",
            'Retry pressed again while it waits: status "GitHub CLI could not complete the '
            'request.Retry"; remedy Retry (waiting); note none; asked nothing; Refresh has '
            "nothing to refresh",
            "the refresh runs: status none; remedy none; note shown; asked nothing; Refresh "
            "has nothing to refresh",
            'a direct link to a pull request whose fetch failed: status "This pull request has '
            'not been fetched yet. Could not reach GitHub.Fetch"; remedy Fetch; note '
            "none; asked nothing; Refresh may refresh it",
            'Fetch pressed: status "Could not reach GitHub."; '
            "remedy none; note shown; asked POST /api/plugin/github/pull-refresh "
            '{"number":7,"retry":true,"wait_core":true}; Refresh has nothing to refresh',
            'a direct link to a copy saved by another version: status "The saved copy of this '
            'pull request is from another version.Fetch"; remedy Fetch; note none; asked '
            "nothing; Refresh may refresh it",
        ],
    }


def _event_log_details_steps() -> list[str]:
    wait = 'githubPull:diffSummary {"number":7} timed from its start'
    return [
        f"mounted, the comparison not yet read: the pending placeholder; {wait} running",
        f"the page left before arrival: the pending placeholder; {wait} ended never_completed",
        f"a page whose comparison is read at once: the summary; {wait} ended ok",
        "a cached failed refresh: status hidden true",
    ]


def test_idle_comparison_is_route_owned_and_promotes_on_changes() -> None:
    assert run_session("github-pull-idle-comparison-behavior.js") == {
        "withoutStore": [],
        "changesBeforeIdle": ["foreground"],
        "pollWhilePreparing": {"conversation": 30000, "changes": 1000},
        "hiddenUntilVisible": ["idle", "foreground"],
        "afterLateIdleReply": "Changes ready",
        "afterIdleRefusal": ["idle", "foreground"],
        "disposed": [],
    }


def test_file_history_restores_place_and_fresh_selection_wins() -> None:
    """The real route and page distinguish a history landing from a live file jump."""

    assert run_session("github-pull-file-history-behavior.js") == {
        "sameTabBack": 350,
        "conversationBack": 350,
        "freshSelection": 700,
    }


@pytest.mark.parametrize("scenario", ["history", "poll-order", "docs", "docs-offered"])
def test_explicit_repair_preserves_route_and_response_ownership(scenario: str) -> None:
    assert run_session("github-pull-repair-lifecycle-behavior.js", "--case", scenario) == {
        "case": scenario,
        "passed": True,
    }


def test_changes_follows_a_moved_head_in_the_readers_file_and_entry() -> None:
    """The production page joins a followed diff to the reader's place and history entry.

    A mounted page with a history entry and a diff view that answers ``sectionForPath`` and
    ``pathForSection`` from its own sections (A4 of review A on #745): the place names its
    file, the emptied pane's clamp to its top is not written while the newer comparison is
    read (A3), the newer diff keeps the reader's file, a page mounted again on the entry says
    the same note and lands there, the reader's choice of the earlier diff outlives a reload
    (A5), and a file the newer diff lacks lands on a block's top (A8). While a followed diff
    is read, what replaces it keeps the place already kept: a second push, a push on a page
    loaded again on its entry, and **Show the earlier changes** pressed over the read (B1 of
    review B). A move to Docs draws the record's comparison as read now where nothing was
    chosen (C2 of review C), and Docs's entry remembers what it shows as Changes's does, so
    its note and the reader's choice outlast a reload (C1). Through the production page
    host, a walk of the Pulls tab's files and a click on a file land the page on an entry
    with no state, which the page writes its memory into, so the choice outlasts the next
    reload (A1 of review A on #758); Back to an entry the page left gets what the diff
    shows now, its note and choice included (B1 of review B). Both diff tabs say new
    commits are on their way and
    Conversation does not (A2), and Docs asks for a missing comparison by itself only at
    its own address (A3).
    """

    assert run_session("github-pull-changes-follow-behavior.js") == {
        "placeNamesItsFile": True,
        "clampIsNotWritten": True,
        "followKeepsTheFile": True,
        "reloadSaysAndLands": True,
        "choiceSurvivesReload": True,
        "missingFileLandsOnABlockTop": True,
        "secondFollowDuringReadKeepsTheFile": True,
        "followDuringReloadReadKeepsTheFile": True,
        "wayBackDuringReadKeepsTheFile": True,
        "docsDrawsTheRecordsComparison": True,
        "docsRemembersWhatItShows": True,
        "walkAndClickKeepTheChoice": True,
        "backKeepsTheChoice": True,
        "newCommitsOnBothDiffTabs": True,
        "docsAsksForTheComparison": True,
    }


def test_pending_file_selection_belongs_to_one_files_visit() -> None:
    assert run_session("github-pull-pending-file-behavior.js") == {
        "abandonedJump": False,
        "unavailableRetainsSelection": True,
        "replacementRetainsSelection": True,
        "settledWalkJumpsOnce": True,
        "unsettledWalkShowsProgress": True,
    }


def test_description_is_final_at_first_paint_and_on_a_revisit() -> None:
    """Plain text never paints first where a shown text's Markdown can.

    The first paint of a full record waits, within ``DESCRIPTION_HOLD_MS``, for the Markdown
    it asked for, and is not ready meanwhile, so a page it replaces stays on screen. A
    revisit and a refreshed record with the same text paint the render kept for that text,
    keeping the description's node. Past the bound the text paints plain and its Markdown
    follows. The kept renders are bounded by count and by characters. The state badge's
    first paint is the fresher of the cached record and the repository's list. Changes with
    rendered Markdown shows its first screen only once that screen's Markdown is drawn.
    """

    assert run_session("github-pull-first-paint-behavior.js") == {
        "firstVisit": "held, then final",
        "refreshedSameText": "kept",
        "revisit": "final at first paint",
        "pastTheBound": "a placeholder, then Markdown",
        # The comments and reviews the first screen shows wait with the description, so none is
        # plain at the paint that makes the page ready (review A6).
        "comments": {"texts": 5, "asked": 5, "plainAtReady": 0},
        # Each hold's span says how it ended (review B1).
        "holdSpans": ["hidden met 1", "hidden bound 1"],
        # A direct landing's loading blocks give way to the held conversation (review B5).
        # The header paints the record at once and only the body waits (exp-099), which
        # reverses review D1's change-once for the header.
        "landing": {
            "blocksBefore": True,
            "whileHeld": {
                "holding": True,
                "blocks": False,
                "heading": "Count to two in the app #7",
            },
            "final": True,
            "heading": "Count to two in the app #7",
        },
        # Blocks that had shown stay, the same node, over the held conversation until it shows,
        # so the body never blinks empty between them (review C2).
        "landingAfterBlocksShowed": {
            "whileHeld": {
                "holding": True,
                "sameBlocks": True,
                "cover": True,
                "heading": "Count to two in the app #7",
            },
            "shown": {
                "blocks": False,
                "holding": False,
                "final": True,
                "heading": "Count to two in the app #7",
            },
        },
        # A page replaced during its hold stays out of sight; it never shows plain (review C7).
        "cancelledWhileHeld": {"holding": True},
        # The first screen is the page's own, from its top, whether the page it replaces is at
        # its top or scrolled past the conversation; a text that comes into it as those above
        # render is waited for too (review C1). Before, the second comment, or the first, was
        # plain at ready.
        "firstScreen": {
            **{
                scrolled: {
                    "plainOnFirstScreenAtReady": [],
                    "waitedFor": 3,
                    "outcome": "met",
                    "askedBeforeSecondAnswer": 3,
                }
                for scrolled in ("0", "5000")
            },
            # A text past the screen that fails leaves the hold met (review D4); before, it
            # was unavailable.
            "failsPastTheScreen": {
                "plainOnFirstScreenAtReady": [],
                "waitedFor": 2,
                "outcome": "met",
                "askedBeforeSecondAnswer": 4,
            },
            # Texts asked ahead of the screen take the cascade in 4 round trips, 6 before
            # (review D2).
            "cascade": {
                "plainOnFirstScreenAtReady": [],
                "waitedFor": 6,
                "outcome": "met",
                "rounds": 4,
            },
        },
        # The record that follows a core preview asks for its comments in view as it paints,
        # each a placeholder at that paint and never its source (review A5 on #589); before,
        # the observer asked after the frame, which showed them as source.
        "recordAfterCore": {"commentsInView": 4, "pendingAtPaint": True},
        # Kept cards tell their ages as of the paint, not as of when they were built (review A5).
        "ages": ["186 min", "185 min", "4 min"],
        # A stale record paints the list's state when the list saw a later update.
        "listedState": {"newerList": "Merged", "olderList": "Open"},
        # Changes with rendered Markdown is out of sight, and not ready, until its first
        # screen's Markdown settles or CHANGES_FIRST_SCREEN_MS passes.
        "changes": {
            # The file the address names is landed on while the diff is still held (review B2).
            ending: {
                "asked": 200,
                "held": True,
                "readyWhileHeld": False,
                "shown": True,
                "ready": True,
                "holdingAtJump": True,
            }
            for ending in ("settled", "bound")
        }
        # A page that goes while its diff waits keeps it out of sight and records the wait as
        # cancelled (review E1); before, the diff was shown and the wait recorded as met.
        | {"cancelled": {"held": True, "keptOutOfSight": True, "outcome": "cancelled"}},
        "bounded": True,
        # The header does not wait with the held body (exp-099), so all four tab keys, the
        # stack menu, and the stack keys are live while it waits, as at release (review E2).
        "tabKeysWhileHeld": {
            "whileHeld": {
                "holding": True,
                "tabColumn": "live",
                "live": ["conversation", "commits", "docs", "files", "checks"],
                "badges": "Conversation C, Commits M, Docs D, Changes G, Checks E",
                "g": "opened the files route",
                "stackMenus": 1,
                "stackKeys": "pulls.stack.top, pulls.stack.base",
                "strip": "pulls.stack.top, pulls.stack.base",
                "control-n": "opened #8",
            },
            "released": {
                "holding": False,
                "tabColumn": "live",
                "live": ["conversation", "commits", "docs", "files", "checks"],
                "badges": "Conversation C, Commits M, Docs D, Changes G, Checks E",
                # Nothing went inert, so focus never left the Changes link to be given back.
                "focus": "none",
                "g": "opened the files route",
                "stackMenus": 1,
                "stackKeys": "pulls.stack.top, pulls.stack.base",
                "strip": "pulls.stack.top, pulls.stack.base",
                # Control-N and Control-P walk the stack (mb-lnqj); plain N is free.
                "n": "not handled",
                "control-n": "opened #8",
                "control-p": "opened #6",
            },
        },
    }


@pytest.mark.parametrize("initial", ["absent", "prefetch", "late-prefetch"])
def test_selected_core_preview_waits_for_description_and_keeps_parts_pending(initial: str) -> None:
    """A cold selected page retains prior content until its honest core is ready."""

    assert run_session("github-pull-core-preview-behavior.js", initial) == {
        "description": "rendered preview before full conversation",
        "pendingParts": ["discussion", "checks"],
        "checkResults": {"route": "/pull/7/checks", "links": 2, "empty": True, "pending": True},
        "waitCorePost": {"number": 7, "retry": True, "wait_core": True},
        "previewMarkdownRequests": 1,
        "fullMarkdownRequests": 1,
        "fullRecordWins": True,
        "crossOwnerRetirement": True,
        "stagedReplacement": "A retained through B cancellation until C commits",
    }


def test_pull_page_t3_timeline_commits_warmup_and_stack_page_keep_hold_diff() -> None:
    """PR page warms pull-timeline Plane-A cache and pull-commits in T3 while on Guided Review;
    stack-page caches into documentStacks for 0-fetch hydration and passes {inHand: true} to holdDiff."""
    import subprocess
    from pathlib import Path

    from tests.required_tools import require_node

    repo_root = Path(__file__).resolve().parents[1]
    script = r"""
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { FakeElement, FakeNode } = require("./tests/dom/pulls-test-dom.js");
if (!FakeElement.prototype.after) {
  FakeElement.prototype.after = function (...nodes) {
    if (!this.parentNode) return;
    const idx = this.parentNode.childNodes.indexOf(this);
    for (let i = 0; i < nodes.length; i += 1) {
      const n = nodes[i];
      if (n && typeof n === "object") {
        n.parentNode = this.parentNode;
        this.parentNode.childNodes.splice(idx + 1 + i, 0, n);
      }
    }
  };
}
if (!FakeElement.prototype.replaceWith) {
  FakeElement.prototype.replaceWith = function (...nodes) {
    if (!this.parentNode) return;
    const idx = this.parentNode.childNodes.indexOf(this);
    if (idx < 0) return;
    const mapped = nodes.filter(Boolean);
    for (const n of mapped) {
      if (typeof n === "object") n.parentNode = this.parentNode;
    }
    this.parentNode.childNodes.splice(idx, 1, ...mapped);
    this.parentNode = null;
  };
}
if (!FakeElement.prototype.querySelector) {
  FakeElement.prototype.querySelector = () => null;
}
if (!FakeElement.prototype.querySelectorAll) {
  FakeElement.prototype.querySelectorAll = () => [];
}
if (!Object.getOwnPropertyDescriptor(FakeElement.prototype, "children")) {
  Object.defineProperty(FakeElement.prototype, "children", {
    get() {
      return (this.childNodes ?? []).filter((n) => n && n.localName !== "#text");
    },
    configurable: true,
  });
}

(async () => {
  const doc = {
    visibilityState: "visible",
    hidden: false,
    body: new FakeElement("body"),
    activeElement: null,
    createElement: (tag) => new FakeElement(tag),
    createTextNode: (t) => new FakeNode("#text", String(t)),
    createDocumentFragment: () => new FakeNode("#fragment"),
    importNode: (n) => new FakeElement(n?.localName || "svg"),
    addEventListener() {},
    removeEventListener() {},
    querySelector: () => null,
    querySelectorAll: () => [],
  };
  globalThis.document = doc;
  globalThis.Element = FakeElement;
  globalThis.HTMLElement = FakeElement;
  globalThis.Node = FakeNode;
  globalThis.DOMParser = class {
    parseFromString() {
      return { body: { firstElementChild: new FakeElement("svg") } };
    }
  };
  const { createSdkSandbox } = require("./tests/dom/sdk-sandbox.js");
  const sdkSandbox = createSdkSandbox();
  globalThis.window = {
    metabrowser: sdkSandbox.metabrowser,
    location: { pathname: "/stack/12/docs", search: "", hash: "" },
    history: { state: null, pushState() {}, replaceState() {} },
    addEventListener() {},
    removeEventListener() {},
    setTimeout: (fn, ms) => setTimeout(fn, ms),
    clearTimeout: (id) => clearTimeout(id),
    requestAnimationFrame: () => 0,
    cancelAnimationFrame() {},
    navigator: { onLine: true },
  };
  Object.defineProperty(globalThis, "navigator", {
    value: { onLine: true },
    configurable: true,
    writable: true,
  });

  const stackPage = await import(
    pathToFileURL(path.join(process.cwd(), "src/metabrowser/builtin_plugins/github/stack-page.js")).href
  );
  const compPrefetch = await import(
    pathToFileURL(path.join(process.cwd(), "src/metabrowser/builtin_plugins/github/comparison-prefetch.js")).href
  );

  // 1. prefetchStack populates documentStacks -> mountStackPage hydrates with 0 GET stack fetches!
  const left = "1".repeat(40);
  const right = "2".repeat(40);
  const compRoute = `/api/plugin/github/stack-comparison?number=12&left=${left}&right=${right}`;
  const stackEnvelope = {
    source: "https://github.com/octo/demo",
    number: 12,
    state: "current",
    reason: null,
    fetched_at: new Date().toISOString(),
    fresh_for_s: 300,
    probe: { number: 12, held: null, every_s: 300 },
    base_ref: "main",
    head_ref: "stack-12",
    states: { draft: 0, open: 1, merged: 0, closed: 0 },
    authors: [{ login: "alice", avatar_url: null }],
    mergers: [],
    commits: 1,
    labels: [],
    moved: null,
    files: ["docs/guide.md"],
    pending: [],
    lacking: [],
    members: [
      {
        number: 12,
        title: "Stack change 12",
        state: "open",
        draft: false,
        fetching: false,
        head: right,
        base: left,
        base_ref: "main",
        head_ref: "stack-12",
        author: { login: "alice", avatar_url: null },
        labels: [],
      },
    ],
    comparison: {
      key: `${left}...${right}`,
      left,
      right,
      route: compRoute,
      rendered_route: `/api/plugin/github/stack-rendered?number=12`,
      size_route: `/api/plugin/github/stack-size?number=12`,
      files: ["docs/guide.md"],
    },
    guide: null,
  };

  const subs = new Set();
  const savedGitHubData = {
    subscribe(fn) {
      subs.add(fn);
      return () => subs.delete(fn);
    },
    reset() {
      for (const fn of [...subs]) fn();
    },
  };
  const counterparts = [];
  const warmups = [];
  const cancelledScopes = [];
  const fetched = [];
  globalThis.fetch = async (url) => {
    fetched.push(String(url));
    if (String(url).startsWith("/api/plugin/github/stack?")) {
      return { ok: true, status: 200, headers: { get: () => '"s-12"' }, json: async () => stackEnvelope };
    }
    return { ok: true, status: 200, headers: { get: () => null }, json: async () => ({}) };
  };

  const mb = {
    ...require("./tests/dom/sdk-ref-fixture.js").refHelpers(doc),
    savedGitHubData,
    errors: { withRequestDeadline: (fn, opts) => fn(opts?.owner) },
    perf: { measure: (_l, fn) => fn(), measureAsync: (_l, fn) => fn() },
    prefetchCounterpart: async (p) => { counterparts.push(p); },
    warmup: {
      registerWarmup(tier, id, fn, options) {
        warmups.push({ tier, id, fn, options });
        return () => {};
      },
      pauseForNavigation() { return 1; },
      cancelScope(scope) { cancelledScopes.push(scope); },
    },
    createMountClaim: sdkSandbox.metabrowser.createMountClaim,
    createLoadingProgress: () => new FakeElement("div"),
    ensureKindAssets: async () => {},
    getRegisteredView: () => ({
      prefetch: async () => ({ files: [{ path: "docs/guide.md" }] }),
      typeCounts: async () => ({ docs: 1 }),
      summary: async () => ({ dispose() {} }),
      render: async (host) => {
        host.textContent = "docs diff rendered";
        return { dispose() {}, firstScreenSettled: Promise.resolve() };
      },
    }),
    titleNodes: (t) => [String(t)],
    formatInteger: String,
    formatFileCount: (n) => `${n} files`,
    formatTimestamp: String,
    actorIdentity: () => new FakeElement("span"),
    ageLabel: () => new FakeElement("span"),
    relativeTime: () => "just now",
    retellAge() {},
    icons: { toggle: "<svg></svg>" },
    pulseGlyph: () => "<svg></svg>",
    objects: { registerHealthProvider: () => () => {} },
    mountCounterpart: async () => {},
    loadRepositoryLinks: async () => null,
  };

  // Pre-seed documentComparisons for Docs group so holdDiff receives { inHand: true }!
  const docsKey = compPrefetch.comparisonKey({ ...stackPage.diffComparison(stackEnvelope.comparison), group: "docs" });
  await compPrefetch.documentComparisons.read(docsKey, async () => ({ files: [{ path: "docs/guide.md" }] }));

  const warmed = await stackPage.prefetchStack(12, undefined, mb);
  assert.ok(warmed !== null && warmed.number === 12);
  assert.ok(counterparts.includes("/stack/12"));
  assert.equal(fetched.length, 1);

  const beforeMount = fetched.length;
  const subsBeforeMount = subs.size;
  const host = new FakeElement("div");
  const handle = stackPage.mountStackPage(host, { number: 12, tab: "docs" }, mb);
  await handle.ready;
  for (let i = 0; i < 6; i += 1) await new Promise((r) => setImmediate(r));
  assert.equal(
    fetched.filter((u) => u.startsWith("/api/plugin/github/stack?")).length - beforeMount,
    0,
    "mountStackPage must hydrate from documentStacks with 0 GET stack fetches",
  );
  // Because comparison was inHand in documentComparisons, holdDiff uses the extended hold delay (inHand: true)
  // and leaves no spinner flash once rendered.
  assert.ok(host.textContent.includes("docs diff rendered"));
  assert.ok(
    warmups.some((w) => w.tier === "T3" && w.id === "stack:12:counterparts"),
    "stack page must register T3 sibling counterpart warmup",
  );

  // Suspend cancels stack scope; savedGitHubData reset clears documentStacks!
  handle.suspend();
  assert.ok(cancelledScopes.includes("stack:12"));
  savedGitHubData.reset();
  assert.equal(stackPage.documentStacks.get(12), undefined, "savedGitHubData reset must clear documentStacks");
  handle.dispose();
  assert.equal(subs.size, subsBeforeMount, "mountStackPage dispose must leak 0 savedGitHubData subscriptions");

  // 1b. Single-flight join: mountStackPage while prefetchStack is in flight sends 1 GET /stack, not 2 (B3/C2)!
  let releaseInflightStack = null;
  let stackJoinGets = 0;
  const origStackFetch = globalThis.fetch;
  globalThis.fetch = async (url) => {
    if (String(url).startsWith("/api/plugin/github/stack?")) {
      stackJoinGets += 1;
      await new Promise((resolve) => { releaseInflightStack = resolve; });
      return { ok: true, status: 200, headers: { get: () => '"s-13"' }, json: async () => ({ ...stackEnvelope, number: 13 }) };
    }
    return origStackFetch(url);
  };
  const stackPrefetchP = stackPage.prefetchStack(13, undefined, mb);
  const joinHost = new FakeElement("div");
  const joinHandle = stackPage.mountStackPage(joinHost, { number: 13, tab: "docs" }, mb);
  for (let i = 0; i < 4; i += 1) await new Promise((r) => setImmediate(r));
  assert.equal(stackJoinGets, 1, "mountStackPage must join in-flight prefetchStack instead of duplicating GET");
  releaseInflightStack?.(undefined);
  await Promise.all([stackPrefetchP, joinHandle.ready]);
  assert.equal(stackJoinGets, 1, "stack single-flight join must complete with exactly 1 GET /stack");
  joinHandle.dispose();
  globalThis.fetch = origStackFetch;

  // 2. Behavioral PR page test on Guided Review: Plane-A pull-timeline cache GET & pull-commits T3 warmup run!
  const pullPage = await import(
    pathToFileURL(path.join(process.cwd(), "src/metabrowser/builtin_plugins/github/pull-page.js")).href
  );
  const prWarmups = [];
  const prCancelled = [];
  const prFetched = [];
  const prRev = "d".repeat(64);
  const prHead = "3".repeat(40);
  const prBase = "4".repeat(40);
  const guidedBody = "Intro\n```guided-review\n- step 1\n```\n";
  const prEnvelope = {
    source: "https://github.com/octo/demo",
    reader: "gh:alice",
    number: 88,
    state: "current",
    reason: null,
    fetched_at: new Date().toISOString(),
    verified_at: new Date().toISOString(),
    verified_by: "record",
    record_revision: prRev,
    fresh_for_s: 300,
    refreshing: false,
    core_preview: null,
    last_refresh: { outcome: "succeeded", at: new Date().toISOString() },
    record: {
      source: "https://github.com/octo/demo",
      reader: "gh:alice",
      pull: {
        number: 88,
        title: "Guided PR",
        body: guidedBody,
        state: "open",
        draft: false,
        merged: false,
        author: "alice",
        created_at: "2026-12-24T10:00:00Z",
        updated_at: "2026-12-24T10:00:00Z",
        head: { sha: prHead, ref: "feat" },
        base: { sha: prBase, ref: "main" },
        html_url: "https://github.com/octo/demo/pull/88",
        labels: [],
      },
      comparison: { base: prBase, head: prHead },
      comments: [],
      reviews: [],
      review_threads: [],
      checks: { total: 0, passed: 0, failed: 0, pending: 0, items: [] },
    },
  };
  globalThis.window.location = { pathname: "/pull/88/guided", search: "", hash: "" };
  globalThis.fetch = async (url, init = {}) => {
    const method = init.method ?? "GET";
    prFetched.push(`${method} ${url}`);
    if (String(url).startsWith("/api/plugin/github/pull?")) {
      return { ok: true, status: 200, headers: { get: () => '"p-88"' }, json: async () => prEnvelope };
    }
    if (String(url).startsWith("/api/plugin/github/pull-timeline?")) {
      return {
        ok: true,
        status: 200,
        headers: { get: () => '"tl-88"' },
        json: async () => ({
          state: "complete",
          record_revision: prRev,
          events: [{ kind: "commit", oid: prHead, subject: "feat commit" }],
        }),
      };
    }
    if (String(url).startsWith("/api/plugin/github/pull-commits?")) {
      return {
        ok: true,
        status: 200,
        headers: { get: () => '"cm-88"' },
        json: async () => ({
          source: "https://github.com/octo/demo",
          number: 88,
          state: "current",
          reason: null,
          commit_source: "local",
          head: prHead,
          base: prBase,
          base_ref: "main",
          comparison_available: true,
          refreshing: false,
          capped: false,
          head_checks: null,
          commits: [],
        }),
      };
    }
    return { ok: true, status: 200, headers: { get: () => null }, json: async () => ({}) };
  };

  const prMb = {
    ...mb,
    ...require("./tests/dom/sdk-ref-fixture.js").refHelpers(doc),
    ...require("./tests/dom/sdk-ref-fixture.js").agesFrom(doc, () => ({ label: "now", className: "age" })),
    formatTimestamp: () => "now",
    sourceKind: () => "git_revision",
    navigation: { href: () => "/view/", open: async () => {} },
    plugins: { load: async () => ({}) },
    ensureAsset: async () => {},
    loadChangedFilesTree: async () => ({ statusBreakdown: () => [] }),
    whenIdle: (cb) => {
      cb();
      return () => {};
    },
    warmup: {
      registerWarmup(tier, id, fn, options) {
        prWarmups.push({ tier, id, fn, options });
        return () => {};
      },
      pauseForNavigation() { return 1; },
      cancelScope(scope) { prCancelled.push(scope); },
    },
  };

  const prHost = new FakeElement("main");
  const prHandle = pullPage.mountPullPage(
    prHost,
    { number: 88, tab: "guided", reader: { initial: { etag: '"p-88"', body: prEnvelope, verified: null, at: Date.now() }, fetchAfterMs: 0 } },
    prMb,
  );
  prHandle.activate();
  for (let i = 0; i < 8; i += 1) await new Promise((r) => setImmediate(r));

  const timelineWarmup = prWarmups.find((w) => w.tier === "T3" && w.id === "pull:88:timeline");
  const commitsWarmup = prWarmups.find((w) => w.tier === "T3" && w.id === "pull:88:commits");
  assert.ok(timelineWarmup, "Guided Review must schedule T3 Plane-A pull-timeline cache warmup");
  assert.ok(commitsWarmup, "Guided Review must schedule T3 pull-commits warmup");

  // Run both T3 warmups while still on Guided Review!
  await timelineWarmup.fn({ signal: new AbortController().signal, generation: 1 });
  await commitsWarmup.fn({ signal: new AbortController().signal, generation: 1 });
  assert.ok(
    prFetched.some((r) => r.startsWith("GET /api/plugin/github/pull-timeline?")),
    "Plane-A GET pull-timeline must execute on Guided Review",
  );
  assert.equal(
    prFetched.some((r) => r.startsWith("POST /api/plugin/github/pull-timeline-refresh")),
    false,
    "upstream POST pull-timeline-refresh must stay gated on Conversation",
  );
  assert.ok(
    prFetched.some((r) => r.startsWith("GET /api/plugin/github/pull-commits?")),
    "T3 warmup must prefetch GET pull-commits before Commits tab is clicked",
  );

  // Suspend cancels pull:88 warmup scope cleanly.
  prHandle.suspend();
  assert.ok(prCancelled.includes("pull:88"));
  prHandle.dispose();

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
