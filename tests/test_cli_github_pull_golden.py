"""Golden CLI transcript: pull-request URLs fetched, refreshed, and read offline.

Each command runs the production CLI in-process, as ``tests/test_cli_github_url_golden.py``
does, with these substitutions and nothing else:

- ``metabrowser.cache.acquire.remote_url_for`` fetches ``https://github.com/octo/demo``,
  ``refs/pull/<n>/head`` included, from the local origin in
  ``tests/github_pull_fixture.py``;
- a fake ``gh`` first on ``PATH`` replays scrubbed real API responses, and logs every
  call, which the transcript lists after each command;
- the clock is fixed, so ``fetched_at`` and the record's state are the same every run.

The Git floor is replaced as in the other acquisition goldens
(``tests/golden_harness.py``). The real ``gh`` and GitHub are the opt-in live smoke test,
``tests/test_github_pull_live_smoke.py``. Cached reads with no ``gh`` at all run as a
subprocess in ``tests/golden/cli-github-pull.tryscript.md``.

A pull envelope carries the whole record, and this story reads pull request 7's a
dozen times. The transcript prints a record in full once and after that as
``<RECORD n>``: the record of pull request *n*, equal to the last one printed in full.
A record that differs is printed in full again, so a read that changed it shows as the
whole record appearing where the label was. The envelope's operational status, its
verdict, and its checks, which the status read keeps beside the record, are printed the
same way, as ``<STATUS n>``, ``<READINESS head>``, and ``<CHECKS n>``
(``golden_harness.operational_once``).
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from metabrowser.builtin_plugins.github import gh_budget, pull_timeline
from metabrowser.builtin_plugins.github.gh_status import SIGN_IN_STATES
from metabrowser.cache import pull_refs
from metabrowser.cache.urls import GitSource
from metabrowser.git.process import GitCommandError
from tests.github_pull_fixture import (
    CANONICAL,
    DEFAULT_BRANCH,
    FETCHED_AT,
    Origin,
    account,
    in_a_stable_order,
    install_fake_gh,
    logged_gh_calls,
    ok,
    scenario,
)
from tests.golden_harness import (
    Invocation,
    Labels,
    check_golden,
    isolate_cli,
    label_home,
    normalize_pull_comparison_scopes,
    operational_once,
    origin_identity,
    quoted,
    run_metab,
)
from tests.required_tools import needs_git

pytestmark = [
    needs_git,
    pytest.mark.skipif(os.name != "posix", reason="owner-only cache is POSIX-only"),
]

PULL = f"{CANONICAL}/pull"
ROUTE = "/api/plugin/github/pull"
# A record as the CLI prints it inside an envelope: the key, then the object up to the
# brace that closes it, which is the first one at the key's own indentation.
_RECORD = re.compile(r'^( *)"record": (\{\n.*?\n\1\})', re.MULTILINE | re.DOTALL)


class _Session:
    """The stand-in origin, the fake gh, and a transcript of what each command did."""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, origin: Origin) -> None:
        self.tmp_path = tmp_path
        self.monkeypatch = monkeypatch
        self.home = isolate_cli(tmp_path, monkeypatch).home
        self.origin = origin
        # Each pull request's record as last printed in full, by number, and the
        # numbers printed in full, in order. The record is kept as JSON text, which
        # holds the order of its keys: a dictionary comparison would not.
        self.printed: dict[int, str] = {}
        self.in_full: list[int] = []
        local = self.origin.url

        def remote_url_for(source: GitSource) -> str:
            return local if source.normalized == CANONICAL else source.normalized

        monkeypatch.setattr("metabrowser.cache.acquire.remote_url_for", remote_url_for)
        monkeypatch.setattr("metabrowser.builtin_plugins.github.pulls.utc_now", lambda: FETCHED_AT)
        self.blocks: list[str] = []
        self.answer(scenario(self.origin))

    def answer(self, answers: dict[str, Any]) -> None:
        for name, value in install_fake_gh(self.tmp_path, answers).items():
            self.monkeypatch.setenv(name, value)

    def _once(self, found: re.Match[str]) -> str:
        record = json.loads(found.group(2))
        number, text = record["number"], json.dumps(record)
        if self.printed.get(number) == text:
            return f'{found.group(1)}"record": "<RECORD {number}>"'
        self.printed[number] = text
        self.in_full.append(number)
        return found.group(0)

    def run(self, *args: str) -> Invocation:
        result = run_metab(args)
        # A request body lives in the sandbox; the transcript names the file alone.
        shown = [arg.removeprefix(f"{self.tmp_path}/") for arg in args]
        printed = replace(result, stdout=_RECORD.sub(self._once, result.stdout))
        self.blocks.append(
            printed.block(
                " ".join(quoted(arg) for arg in shown),
                gh=in_a_stable_order(logged_gh_calls(self.tmp_path)),
            )
        )
        return result


def _body(tmp_path: Path, **fields: Any) -> str:
    """A request body in the sandbox, which the transcript names by its file alone."""

    name = "reader" if fields.get("retry") else "held" if "held" in fields else "automatic"
    body = tmp_path / f"{name}.json"
    body.write_text(json.dumps(fields) + "\n", encoding="utf-8")
    return str(body)


def _with(answers: dict[str, Any], **changes: Any) -> dict[str, Any]:
    return {**answers, **changes}


def _api(answers: dict[str, Any], path: str, entry: Any) -> dict[str, Any]:
    return {**answers, "api": {**answers["api"], path: entry}}


def test_golden_pull_requests_fetch_refresh_and_read_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    session = _Session(tmp_path, monkeypatch, pull_origin)
    origin = session.origin
    online = scenario(origin)

    session.blocks.append(
        "## <RECORD n> is the record of pull request n, equal to the last one printed in "
        "full above; a record that differs is printed in full. <STATUS n>, <READINESS "
        "head>, and <CHECKS n> are its status, verdict, and checks, the same way.\n"
    )
    first = session.run("api", f"{ROUTE}?number=7", "-C", f"{PULL}/7")
    assert first.exit_code == 0, first.stderr
    envelope = first.payload()
    assert envelope["state"] == "current"
    assert envelope["pin"] == origin["fork_head"]
    assert envelope["record"]["comparison"]["base"] == origin["base"]
    refreshed = session.run("fetch", f"{PULL}/7")
    assert refreshed.exit_code == 0, refreshed.stderr
    # The route a page posts to, through a refresh that completes: the one-shot command
    # prints the 202, waits, prints the record after it, and exits 0. A subprocess
    # transcript cannot show this, because it has no `gh` and no origin to fetch from.
    routed = session.run(
        "api",
        f"{ROUTE}-refresh",
        "-C",
        f"{PULL}/7",
        "--data",
        _body(tmp_path, number=7, retry=True),
    )
    assert routed.exit_code == 0, routed.stderr
    started, _after, ended = routed.stdout.partition(f"after: {ROUTE}?number=7\nstatus: 200\n")
    assert started.startswith("api: /api/plugin/github/pull-refresh\nstatus: 202\n")
    assert json.loads(started[started.index("{") :])["refresh"] == "started"
    assert json.loads(ended)["state"] == "current"
    assert json.loads(ended)["record"] == envelope["record"]
    fork_commit = session.run(
        "show", "src/app.txt", "-C", f"{PULL}/7/commits/{origin['fork_earlier'][:7]}"
    )
    assert fork_commit.exit_code == 0, fork_commit.stderr

    # GitHub refuses the status query alone: the record's refresh succeeds as ever, and the
    # status the read before kept stays, named unavailable.
    session.blocks.append(
        "## GitHub refuses the status query alone: the record is read and published as "
        "ever, the status an earlier read kept is still answered, and status_unavailable "
        "says why. The Checks tab's model line prints the verdict and each requirement.\n"
    )
    status_page = "graphql:status:7:start"
    session.answer(_api(online, status_page, {"status": 502, "body": {"message": "Bad Gateway"}}))
    refused = session.run("fetch", f"{PULL}/7")
    assert refused.exit_code == 0 and "the refresh failed" not in refused.stdout
    checks_tab = session.run("show", "/pull/7/checks", "-C", f"{PULL}/7")
    assert checks_tab.exit_code == 0, checks_tab.stderr
    assert (
        " readiness=checks_pending requirements=conflicts:met,checks:waiting,reviews:waiting"
        " status_unavailable=" in checks_tab.stdout
    )
    session.answer(online)

    # Offline: every API read fails, and nothing that reads the cache asks gh.
    session.answer(
        _with(online, api_failure={"stderr": "error connecting to api.github.com\n", "exit": 1})
    )
    offline = session.run("api", f"{ROUTE}?number=7", "-C", f"{PULL}/7")
    assert offline.exit_code == 0, offline.stderr
    assert offline.payload()["record"] == envelope["record"]
    stale = session.run("fetch", f"{PULL}/7")
    assert stale.exit_code == 0 and "; the refresh failed: " in stale.stdout
    assert "(network_error))" in stale.stdout

    session.answer(online)
    # A repository URL names no pull request. A number with no record is only read: no
    # request of this kind asks gh until a reader's own says to, and then the page is there.
    session.blocks.append(
        "## A repository URL, and a pull request no URL named: asked for by a request that "
        "is not a reader's, nothing starts; asked for by a reader's, it is fetched.\n"
    )
    untouched = session.run("api", f"{ROUTE}?number=10", "-C", CANONICAL)
    assert untouched.payload()["reason"] == "not_cached"
    automatic = session.run(
        "api", f"{ROUTE}-refresh", "-C", CANONICAL, "--data", _body(tmp_path, number=10)
    )
    assert automatic.exit_code == 0, automatic.stderr
    assert automatic.payload()["refresh"] == "not_cached"
    assert logged_gh_calls(tmp_path) == []
    fetched = session.run(
        "api", f"{ROUTE}-refresh", "-C", CANONICAL, "--data", _body(tmp_path, number=10, retry=True)
    )
    assert fetched.exit_code == 0, fetched.stderr
    # Fresh now, so the same automatic request is not due.
    not_due = session.run(
        "api", f"{ROUTE}-refresh", "-C", CANONICAL, "--data", _body(tmp_path, number=10)
    )
    assert not_due.exit_code == 0, not_due.stderr
    assert not_due.payload()["refresh"] == "not_due"
    assert logged_gh_calls(tmp_path) == []
    # A page left open names the record it shows, and the answer leaves that record out.
    revision = not_due.payload()["pull"]["record_revision"]
    session.blocks.append(
        "## held.json names that record_revision as the record the asker holds: the answer "
        "says record_held in place of the record.\n"
    )
    held = session.run(
        "api",
        f"{ROUTE}-refresh",
        "-C",
        CANONICAL,
        "--data",
        _body(tmp_path, number=10, held=revision),
    )
    assert held.exit_code == 0, held.stderr
    answered = held.payload()["pull"]
    assert answered["record_held"] is True and "record" not in answered
    whole = not_due.payload()["pull"]
    assert {name: answered[name] for name in answered if name != "record_held"} == {
        name: whole[name] for name in whole if name != "record"
    }
    assert logged_gh_calls(tmp_path) == []
    # The pin is still the default branch, and status names no pull request.
    status = session.run("api", "/api/source/status", "-C", CANONICAL).payload()
    assert (status["pull_request"], status["ref"]) == (
        None,
        f"refs/remotes/origin/{DEFAULT_BRANCH}",
    )

    for number in (8, 9):
        assert session.run("fetch", f"{PULL}/{number}").exit_code == 0
    merged = session.run("api", f"{ROUTE}?number=8", "-C", f"{PULL}/8")
    assert merged.payload()["record"]["comparison"] == {
        "base": origin["base"],
        "head": origin["merged_head"],
        "base_commit": origin["topic_before_merge"],
        "base_from": "base_sha",
    }

    # A secondary limit: requests remain and nothing says when it lifts.
    secondary = _api(
        online,
        "repos/octo/demo/pulls/11",
        {
            "status": 403,
            "headers": {"X-Ratelimit-Remaining": "4990"},
            "body": {"message": "You have exceeded a secondary rate limit."},
        },
    )
    refusals: list[tuple[str, dict[str, Any]]] = [
        ("not_found_or_private", online),
        ("not_logged_in", _with(online, auth={"stdout": '{"hosts":{}}\n', "exit": 0})),
        (
            "gh_too_old",
            _with(
                online,
                auth={"stderr": "unknown flag: --json\n\nUsage: gh auth status\n", "exit": 1},
            ),
        ),
        (
            "rate_limited",
            _api(
                online,
                "repos/octo/demo/pulls/11",
                {
                    "status": 403,
                    "headers": {"X-Ratelimit-Remaining": "0", "X-Ratelimit-Reset": "1790181960"},
                    "body": {"message": "API rate limit exceeded"},
                },
            ),
        ),
        (
            "rate_limited",
            _api(
                online,
                "repos/octo/demo/pulls/11",
                {
                    "status": 429,
                    "headers": {"Retry-After": "120"},
                    "body": {"message": "slow down"},
                },
            ),
        ),
        ("rate_limited", secondary),
        (
            "network_error",
            _with(online, api_failure={"stderr": "dial tcp: i/o timeout\n", "exit": 1}),
        ),
    ]
    for state, answers in refusals:
        session.answer(answers)
        refused = session.run("fetch", f"{PULL}/11")
        if state in SIGN_IN_STATES:
            # Only gh reads a pull request, so the default branch would answer another
            # URL: the command stops with the step that fixes it.
            assert refused.exit_code == 1, (state, refused.stdout)
            assert refused.stderr.rstrip().endswith(f"({state})"), (state, refused.stderr)
            continue
        assert refused.exit_code == 0, (state, refused.stderr)
        assert f"({state}); the pin is the default branch)" in refused.stdout, (
            state,
            refused.stdout,
        )

    # With no reset time to give, the refusal's stamp says null, and is kept: the route
    # answers from it, so the next command within the window does not ask gh again.
    session.answer(secondary)
    limited = session.run("api", f"{ROUTE}?number=11", "-C", f"{PULL}/11")
    last = limited.payload()["last_refresh"]
    assert (last["outcome"], last["reset_at"]) == ("rate_limited", None)

    # The API shows the pull request while Git's fetch of its head is answered as a
    # repository GitHub does not show, as for credentials that stopped opening it
    # between the two. The one substitution: that fetch raises with the text Git
    # printed for such a repository; classifying it and the message are production code.
    session.answer(online)
    real_git = pull_refs.run_git

    async def head_not_shown(args: list[str], **kwargs: Any) -> bytes:
        if "fetch" in args and any("refs/pull/" in arg for arg in args):
            raise GitCommandError(
                args,
                128,
                "remote: Repository not found.\n"
                "fatal: repository 'https://github.com/octo/demo/' not found",
            )
        return await real_git(args, **kwargs)

    with monkeypatch.context() as patched:
        patched.setattr(pull_refs, "run_git", head_not_shown)
        session.blocks.append(
            "## Git's fetch of refs/pull/7/head is answered here with the text Git printed "
            "for a repository GitHub does not show.\n"
        )
        hidden = session.run("fetch", f"{PULL}/7")
    assert hidden.exit_code == 0 and "(not_found_or_private))" in hidden.stdout

    # The account switches between the two account checks around a complete read.
    session.answer(_with(online, auth=[account("octo-reader"), account("someone-else")]))
    switched = session.run("fetch", f"{PULL}/7")
    assert switched.exit_code == 0 and "(account_changed))" in switched.stdout

    # The API names a head that refs/pull/7/head does not: read again once, then give up
    # and answer from the cached record.
    path = "repos/octo/demo/pulls/7"
    body = online["api"][path]["body"]
    moved = ok(path, {**body, "head": {**body["head"], "sha": origin["merged_head"]}})
    session.answer(_api(online, path, moved))
    mismatch = session.run("fetch", f"{PULL}/7")
    assert mismatch.exit_code == 0 and "(head_mismatch))" in mismatch.stdout

    monkeypatch.setattr("metabrowser.builtin_plugins.github.gh.gh_executable", lambda: None)
    missing = session.run("api", f"{ROUTE}?number=11", "-C", f"{PULL}/11")
    assert missing.exit_code == 1 and missing.stderr.rstrip().endswith("(gh_missing)")
    assert missing.stdout == ""
    # The cached record outlived every failed refresh.
    kept = session.run("api", f"{ROUTE}?number=7", "-C", f"{PULL}/7")
    assert kept.exit_code == 0 and kept.payload()["record"] == envelope["record"]

    # The records and refresh stamps lie beside the source's own records, where the
    # cache reads nothing as damage: the source and its store are published, with no
    # problems. Read from a local root, which opens no source and asks gh nothing.
    (tmp_path / "root").mkdir()
    slug = origin_identity(CANONICAL).slug
    cached = session.run("api", f"/api/cache/source/{slug}", "-C", str(tmp_path / "root"))
    assert cached.exit_code == 0, cached.stderr

    rendered = normalize_pull_comparison_scopes(
        label_home(Labels().apply("".join(session.blocks)), session.home)
    )
    assert str(tmp_path) not in rendered and str(session.home) not in rendered
    assert "file://" not in rendered
    # One full print of each distinct record: pull request 7's, 10's, and 8's.
    assert session.in_full == [7, 10, 8]
    check_golden("cli-github-pull-refresh.txt", operational_once(rendered))


def test_golden_pull_timeline_fetch_and_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    session = _Session(tmp_path, monkeypatch, pull_origin)
    selected = f"{PULL}/7"
    acquired = session.run("fetch", selected)
    assert acquired.exit_code == 0, acquired.stderr
    cached = run_metab(("api", f"{ROUTE}?number=7", "-C", selected))
    assert cached.exit_code == 0, cached.stderr
    envelope = cached.payload()
    record = envelope["record"]
    head = record["pull"]["head"]["sha"]
    base_ref = record["pull"]["base"]["ref"]
    comment = str(record["issue_comments"][0]["id"])
    review = str(record["reviews"][0]["id"])
    first = pull_origin["fork_earlier"]
    page = {
        "viewer": {"login": record["reader"].removeprefix("gh:")},
        "repository": {
            "nameWithOwner": "octo/demo",
            "pullRequest": {
                "number": 7,
                "baseRefName": base_ref,
                "headRefOid": head,
                "timelineItems": {
                    "nodes": [
                        {
                            "__typename": "PullRequestCommit",
                            "commit": {
                                "oid": first,
                                "messageHeadline": "Prepare the fixture",
                                "committedDate": "2026-08-29T00:00:00Z",
                            },
                        },
                        {"__typename": "IssueComment", "fullDatabaseId": comment},
                        {
                            "__typename": "PullRequestCommit",
                            "commit": {
                                "oid": head,
                                "messageHeadline": "Address the review",
                                "committedDate": "2026-08-29T01:00:00Z",
                            },
                        },
                        {
                            "__typename": "PullRequestReview",
                            "fullDatabaseId": review,
                            "state": "APPROVED",
                        },
                    ],
                    "pageInfo": {"hasNextPage": False, "endCursor": None},
                },
            },
        },
    }
    online = scenario(pull_origin)
    path = "graphql:timeline:7:start"
    session.answer(_api(online, path, ok(path, {"data": page})))
    revision = envelope["record_revision"]
    body = tmp_path / "timeline.json"
    body.write_text(json.dumps({"number": 7, "record_revision": revision}), encoding="utf-8")
    read_args = ("api", f"{ROUTE}-timeline?number=7", "-C", selected)
    refresh_args = ("api", f"{ROUTE}-timeline-refresh", "-C", selected, "--data", str(body))
    session.blocks.append(
        "## Cache-only GET reads strictly from disk with zero gh calls before any refresh.\n"
    )
    absent = session.run(*read_args)
    assert absent.exit_code == 0, absent.stderr
    assert absent.payload() == {
        "record_revision": revision,
        "state": "unavailable",
        "events": [],
        "refreshing": False,
        "hold": None,
        "last_refresh": None,
    }, session.blocks[-1]
    assert "gh api graphql timeline" not in session.blocks[-1]
    session.blocks.append(
        "## GitHub reports 1,000 of 5,000 GraphQL points left, under the quarter automatic "
        "work leaves to the reader. The page's own ask for the timeline waits: nothing is "
        "asked of GitHub, and the answer says to ask again in a minute, which the page does "
        "for as long as the budget refuses.\n"
    )
    reset_at = (datetime.now(UTC) + timedelta(hours=1)).replace(microsecond=0)
    gh_budget.observe(
        {
            "x-ratelimit-limit": "5000",
            "x-ratelimit-remaining": "1000",
            "x-ratelimit-reset": str(int(reset_at.timestamp())),
        },
        resource="graphql",
    )
    waiting = session.run(*refresh_args)
    assert waiting.exit_code == 0, waiting.stderr
    waiting_payload = waiting.payload()
    assert waiting_payload["refresh"] == "not_due"
    assert waiting_payload["timeline"]["state"] == "unavailable"
    assert waiting_payload["timeline"]["retryable"] is True
    assert waiting_payload["timeline"]["retry_after_s"] == pull_timeline.HELD_RETRY_S
    assert waiting_payload["timeline"]["hold"]["reason"] == "below_floor"
    assert "gh api graphql timeline" not in session.blocks[-1]
    gh_budget.forget()
    pull_timeline.forget()
    session.blocks.append("## With the budget above the floor again, the coordinator reads it.\n")
    live = session.run(*refresh_args)
    assert live.exit_code == 0, live.stderr
    assert (
        "status: 202" in live.stdout
        and f"after: {ROUTE}-timeline?number=7&record_revision={revision}" in live.stdout
    )
    expected_events = [
        {
            "kind": "commit",
            "oid": first,
            "subject": "Prepare the fixture",
            "committed_at": "2026-08-29T00:00:00Z",
        },
        {"kind": "comment", "id": comment},
        {
            "kind": "commit",
            "oid": head,
            "subject": "Address the review",
            "committed_at": "2026-08-29T01:00:00Z",
        },
        {"kind": "review", "id": review},
    ]
    session.answer(
        _with(online, api_failure={"stderr": "error connecting to api.github.com\n", "exit": 1})
    )
    held = session.run(*read_args)
    assert held.exit_code == 0, held.stderr
    assert held.payload()["state"] == "complete"
    assert held.payload()["events"] == expected_events
    assert held.payload()["refreshing"] is False
    assert "gh api graphql timeline" not in session.blocks[-1]
    unchanged = run_metab(("api", f"{ROUTE}?number=7", "-C", selected))
    assert unchanged.payload() == envelope
    rendered = label_home(Labels().apply("".join(session.blocks)), session.home)
    # Normalize wall-clock reset_at/at stamps produced by the live clock inside the golden.
    rendered = rendered.replace(reset_at.strftime("%Y-%m-%dT%H:%M:%SZ"), "<RESET_AT>")
    assert str(tmp_path) not in rendered
    check_golden("cli-github-pull-timeline.txt", operational_once(rendered))
