"""Pull-request records: the gh runner, the account check, refresh, bounds, and reads.

Everything runs against ``tests/github_pull_fixture.py``: a ``file://`` origin with
GitHub's ``refs/pull/<n>/head`` standing in for ``https://github.com/octo/demo``, and a
fake ``gh`` replaying scrubbed real responses. Nothing reaches the network or the
``gh`` a developer has signed in.
"""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from metabrowser.builtin_plugins.github import gh_budget, gh_lists, pulls
from metabrowser.builtin_plugins.github.gh import (
    GhError,
    GhResponse,
    gh_api,
    parse_active_account,
    parse_included_response,
    rate_limit_reset,
)
from metabrowser.builtin_plugins.github.gh_lists import active_account
from metabrowser.builtin_plugins.github.pull_catalog import read_pull_status, write_pull_status
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_markdown import render_part
from metabrowser.builtin_plugins.github.pull_record import (
    MAX_BODY_BYTES,
    MAX_DIFF_HUNK_BYTES,
    PULL_RECORD_BLOB_KIND,
    PullRecord,
    apply_text_budget,
    cut_text,
    escaped_size,
    read_pull_refresh,
    serialize_pull_record,
    write_pull_record,
)
from metabrowser.builtin_plugins.github.pull_route import PullView, pull_state
from metabrowser.builtin_plugins.github.pull_status import PullStatus
from metabrowser.builtin_plugins.github.pull_status_store import (
    kept_status,
)
from metabrowser.builtin_plugins.github.pulls import PullDataError, open_pull_request
from metabrowser.cache import pull_refs
from metabrowser.cache.layout import open_cache
from metabrowser.cache.paths import source_pulls_directory
from metabrowser.cache.pull_refs import ref_commit
from metabrowser.git.process import GitError
from metabrowser.mirror_refresh import (
    FRESHNESS_WINDOW_S,
)
from tests.github_pull_fixture import (
    FETCHED_AT,
    READER,
    account,
    blob_path,
    delete_blob_entry,
    ok,
    page,
    put_raw_blob,
    scenario,
)
from tests.github_pulls_support import (
    pinned_pull as pinned_pull,
)
from tests.github_pulls_support import (
    pub_answering_head,
    pub_move_pull_head,
)
from tests.github_pulls_support import (
    pub_api as _api,
)
from tests.github_pulls_support import (
    pub_changed as _changed,
)
from tests.github_pulls_support import (
    pub_gh_commands as _gh_commands,
)
from tests.github_pulls_support import (
    pub_move_origin_ref as _move_origin_ref,
)
from tests.github_pulls_support import (
    pub_read as _read,
)
from tests.github_pulls_support import (
    pub_Stand as _Stand,
)
from tests.github_pulls_support import (
    pub_status_calls as _status_calls,
)
from tests.github_pulls_support import (
    stand as stand,
)
from tests.loop_gate import held_until
from tests.required_tools import needs_git

# Re-exported for sibling pull-request test modules.
_answering_head = pub_answering_head
_move_pull_head = pub_move_pull_head

pytestmark = [
    needs_git,
    pytest.mark.skipif(os.name != "posix", reason="the fake gh is a POSIX script"),
]


def test_included_response_is_split_as_gh_prints_it() -> None:
    # gh 2.98.0 ends the status line with LF and each header with CRLF.
    raw = b'HTTP/2.0 200 OK\nEtag: W/"abc"\r\nLink: <x>; rel="next"\r\n\r\n{"a": 1}'
    response = parse_included_response(raw)
    assert response is not None
    assert (response.status, response.etag, response.has_next_page) == (200, 'W/"abc"', True)
    assert response.json() == {"a": 1}
    not_modified = parse_included_response(b'HTTP/2.0 304 Not Modified\nEtag: "abc"\r\n\r\n')
    assert not_modified is not None and (not_modified.status, not_modified.body) == (304, b"")
    assert parse_included_response(b"error connecting to api.github.com\n") is None


def test_rate_limit_reset_reads_retry_after_then_the_primary_reset() -> None:
    now = datetime(2026, 9, 17, 12, 0, tzinfo=UTC)
    exhausted = GhResponse(
        403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1790181960"}, b"{}"
    )
    assert rate_limit_reset(exhausted, now=now) == "2026-09-23T16:46:00Z"
    secondary = GhResponse(403, {"retry-after": "60", "x-ratelimit-remaining": "0"}, b"{}")
    assert rate_limit_reset(secondary, now=now) == "2026-09-17T12:01:00Z"
    assert (
        rate_limit_reset(GhResponse(403, {"x-ratelimit-remaining": "12"}, b"{}"), now=now) is None
    )
    assert rate_limit_reset(GhResponse(429, {}, b"{}"), now=now) == "unknown"


@pytest.mark.parametrize(
    "headers",
    [
        # Past what a timedelta holds, past what a date holds, and past what int() reads.
        {"retry-after": "99999999999999"},
        {"retry-after": "999999999999"},
        {"retry-after": "9" * 5000},
        # A character that isdigit() takes and int() refuses, which a header can carry.
        {"retry-after": "\u00b2"},
        {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "99999999999999"},
        {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "9" * 5000},
        {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "\u00b2"},
    ],
)
def test_a_rate_limit_time_no_clock_can_hold_says_a_limit_without_a_time(
    headers: dict[str, str],
) -> None:
    """An exception here would end the refresh job with no stamp, and the page would keep
    the previous outcome; a typed ``rate_limited`` with no ``reset_at`` is what it means."""

    now = datetime(2026, 9, 17, 12, 0, tzinfo=UTC)
    assert rate_limit_reset(GhResponse(403, headers, b"{}"), now=now) == "unknown"


def test_gh_api_runs_isolated_with_fixed_arguments(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GH_DEBUG", "api")
    monkeypatch.setenv("GH_HOST", "enterprise.example.com")
    monkeypatch.setenv("GH_REPO", "other/repo")
    # Common in dotfiles: either makes gh colorize --include headers and JSON.
    monkeypatch.setenv("CLICOLOR_FORCE", "1")
    monkeypatch.setenv("GH_FORCE_TTY", "1")
    # Under pytest's capture this process's own stdin is already the null device, which
    # a gh that inherited it would pass for one given none. A pipe there tells them apart.
    read_end, write_end = os.pipe()
    own_stdin = os.dup(0)
    os.dup2(read_end, 0)
    try:
        response = asyncio.run(gh_api("repos/octo/demo/pulls/7", etag='W/"x"'))
    finally:
        os.dup2(own_stdin, 0)
        for descriptor in (own_stdin, read_end, write_end):
            os.close(descriptor)
    assert response.status == 200
    (call,) = stand.calls()
    assert call["args"] == [
        "api",
        "--hostname",
        "github.com",
        "--method",
        "GET",
        "--include",
        "-H",
        "X-GitHub-Api-Version: 2022-11-28",
        "-H",
        'If-None-Match: W/"x"',
        "repos/octo/demo/pulls/7",
    ]
    assert call["stdin_null"] is True
    assert call["env"] == {
        "GH_PROMPT_DISABLED": "1",
        "GH_NO_UPDATE_NOTIFIER": "1",
        "NO_COLOR": "1",
        "GH_DEBUG": None,
        "GH_HOST": None,
        "GH_REPO": None,
        "GH_FORCE_TTY": None,
        "CLICOLOR_FORCE": None,
    }


@pytest.mark.parametrize(
    "path",
    [
        "../repos/x",
        "repos/octo/../demo",
        "repos/octo/demo --paginate",
        "-X",
        # Only ``user`` itself is admitted outside a repository (the account check).
        "users/octo",
        "user/repos",
        "user?per_page=1",
        "user/",
        "rate_limit",
    ],
)
def test_gh_api_refuses_a_path_it_did_not_build(path: str) -> None:
    with pytest.raises(ValueError, match="not an API path Metabrowser reads"):
        asyncio.run(gh_api(path))


def test_gh_api_returns_304_and_types_refusals(stand: _Stand) -> None:
    entry = scenario(stand.origin)["api"]["repos/octo/demo/pulls/7"]
    unchanged = asyncio.run(gh_api("repos/octo/demo/pulls/7", etag=entry["headers"]["Etag"]))
    assert (unchanged.status, unchanged.body) == (304, b"")
    with pytest.raises(GhError) as missing:
        asyncio.run(gh_api("repos/octo/demo/pulls/404"))
    assert missing.value.state == "not_found_or_private"
    stand.answer(
        {
            **scenario(stand.origin),
            "api_failure": {
                "stderr": "To get started with GitHub CLI, please run:  gh auth login\n",
                "exit": 4,
            },
        }
    )
    with pytest.raises(GhError) as logged_out:
        asyncio.run(gh_api("repos/octo/demo/pulls/7"))
    assert logged_out.value.state == "not_logged_in"
    # GitHub itself refusing the credentials, in a response gh printed, is the same state.
    path = "repos/octo/demo/pulls/7"
    refusal = {"status": 401, "body": {"message": "Requires authentication"}}
    stand.answer(_api(scenario(stand.origin), path, refusal))
    with pytest.raises(GhError) as refused:
        asyncio.run(gh_api(path))
    assert refused.value.state == "not_logged_in"

    stand.answer(_api(scenario(stand.origin), path, {"status": 502}))
    with pytest.raises(GhError) as upstream:
        asyncio.run(gh_api(path))
    assert upstream.value.state == "network_error"

    api_failure = {
        "stderr": "error connecting to api.github.com\nPlease try gh auth login\n",
        "exit": 1,
    }
    stand.answer({**scenario(stand.origin), "api_failure": api_failure})
    with pytest.raises(GhError) as offline:
        asyncio.run(gh_api(path))
    assert offline.value.state == "network_error"


def test_account_is_the_active_login_even_in_an_error_state() -> None:
    errored = parse_active_account(account("octo", state="error")["stdout"].encode())
    assert errored is not None and errored.login == "octo"
    assert parse_active_account(b'{"hosts":{}}') is None
    inactive = {"hosts": {"github.com": [{"active": False, "login": "other", "state": "success"}]}}
    assert parse_active_account(json.dumps(inactive).encode()) is None
    with pytest.raises(GhError):
        parse_active_account(b'{"hosts":{"github.com":[{"active":true,"login":"bad login"}]}}')


def test_the_account_check_is_a_conditional_read_that_a_304_answers(stand: _Stand) -> None:
    """mb-1bir: ``gh auth status`` cost one core call each time; a ``304`` costs none."""

    assert asyncio.run(active_account()) == READER
    assert asyncio.run(active_account()) == READER
    # The second carries the first's ETag, GitHub answers 304, and the login stands.
    assert _gh_commands(stand) == ["api user", 'api user ["user-octo-reader"]']
    # Another account's token gets a 200 for the old ETag, and its own from then on.
    stand.answer({**scenario(stand.origin), "auth": account("someone-else")})
    assert asyncio.run(active_account()) == "someone-else"
    assert asyncio.run(active_account()) == "someone-else"
    assert _gh_commands(stand) == [
        'api user ["user-octo-reader"]',
        'api user ["user-someone-else"]',
    ]


def test_an_account_check_that_finds_no_account_asks_gh_auth_status_why(stand: _Stand) -> None:
    stand.answer({**scenario(stand.origin), "auth": {"stdout": '{"hosts":{}}\n', "exit": 0}})
    with pytest.raises(PullDataError) as signed_out:
        asyncio.run(active_account())
    assert signed_out.value.state == "not_logged_in"
    assert "gh auth login --hostname github.com" in str(signed_out.value)
    assert _gh_commands(stand) == ["api user", "auth status"]
    # A refused token in the environment: only gh auth status names the variable.
    refused = {
        "active": True,
        "login": "",
        "state": "error",
        "error": "HTTP 401: Bad credentials",
        "tokenSource": "GH_TOKEN",
    }
    stand.answer(
        {
            **scenario(stand.origin),
            "auth": {"stdout": json.dumps({"hosts": {"github.com": [refused]}}), "exit": 0},
        }
    )
    with pytest.raises(PullDataError) as token:
        asyncio.run(active_account())
    assert token.value.state == "not_logged_in"
    assert "replace the token in GH_TOKEN" in str(token.value)


def test_an_account_check_that_cannot_reach_github_fails_immediately_without_auth_status(
    stand: _Stand,
) -> None:
    """Offline, ``gh api user`` fails with ``network_error`` directly without spawning ``gh auth status``."""

    assert asyncio.run(active_account()) == READER
    stand.calls()
    offline = {"stderr": "error connecting to api.github.com\n", "exit": 1}
    stand.answer(
        {**scenario(stand.origin), "auth": account("someone-else"), "api_failure": offline}
    )
    with pytest.raises(PullDataError) as failed:
        asyncio.run(active_account())
    assert failed.value.state == "network_error"
    assert _gh_commands(stand) == ['api user ["user-octo-reader"]']


def test_a_gh_too_old_for_auth_status_json_still_passes_the_account_check(
    stand: _Stand,
) -> None:
    old = {"stderr": "unknown flag: --json\n\nUsage: gh auth status\n", "exit": 1}
    named = {"status": 200, "headers": {"Etag": '"old"'}, "body": {"login": READER}}
    stand.answer(_api({**scenario(stand.origin), "auth": old}, "user", named))
    assert asyncio.run(active_account()) == READER
    assert _gh_commands(stand) == ["api user"]
    # Signed out, it is asked why and cannot say: the status check's own state.
    stand.answer({**scenario(stand.origin), "auth": old})
    with pytest.raises(PullDataError) as too_old:
        asyncio.run(active_account())
    assert too_old.value.state == "gh_too_old"
    assert _gh_commands(stand) == ['api user ["old"]', "auth status"]


def test_an_account_check_github_refuses_keeps_the_last_login_for_the_next(
    stand: _Stand,
) -> None:
    assert asyncio.run(active_account()) == READER
    limited = {
        "status": 403,
        "headers": {"X-Ratelimit-Remaining": "0", "X-Ratelimit-Reset": "1790181960"},
        "body": {"message": "API rate limit exceeded"},
    }
    stand.answer(_api(scenario(stand.origin), "user", limited))
    with pytest.raises(PullDataError) as refused:
        asyncio.run(active_account())
    assert (refused.value.state, refused.value.reset_at) == (
        "rate_limited",
        "2026-09-23T16:46:00Z",
    )
    stand.answer(scenario(stand.origin))
    stand.calls()
    assert asyncio.run(active_account()) == READER
    assert _gh_commands(stand) == ['api user ["user-octo-reader"]']


def test_a_304_names_the_account_to_the_budget_as_a_200_does(stand: _Stand) -> None:
    """Review A5 on #726: the status check can name another account between two checks,
    and the budget then belongs to the one this check answers for."""

    from metabrowser.builtin_plugins.github import gh_budget

    assert asyncio.run(active_account()) == READER
    gh_budget.note_account("someone-else")
    gh_budget.hold("2026-09-17T13:00:00Z", now=FETCHED_AT)
    assert gh_budget.held_until(FETCHED_AT) is not None
    assert asyncio.run(active_account()) == READER
    assert _gh_commands(stand) == ["api user", 'api user ["user-octo-reader"]']
    # The 304 named octo-reader, so someone-else's hold is forgotten.
    assert gh_budget.held_until(FETCHED_AT) is None


def test_a_saved_token_github_refuses_fails_as_gh_auth_status_says(stand: _Stand) -> None:
    """Review A5 on #726: gh names the saved account and says GitHub refused its token."""

    refused = {
        "active": True,
        "login": READER,
        "state": "error",
        "error": "HTTP 401: Bad credentials",
        "tokenSource": "keyring",
    }
    stand.answer(
        {
            **scenario(stand.origin),
            "auth": {"stdout": json.dumps({"hosts": {"github.com": [refused]}}), "exit": 0},
        }
    )
    with pytest.raises(PullDataError) as failed:
        asyncio.run(active_account())
    assert failed.value.state == "not_logged_in"
    # The step gh auth status's own verdict names, not the bare 401's.
    assert "gh auth login --hostname github.com" in str(failed.value)
    assert _gh_commands(stand) == ["api user", "auth status"]


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        # The login becomes the record's reader, so it is checked as gh auth status's is.
        (ok("user", {"login": "not a login"}), "not a GitHub login"),
        (ok("user", {"login": 7}), "not a GitHub login"),
        ({"status": 404, "body": {"message": "Not Found"}}, "would not name the account"),
        # A 304 for a request that sent no ETag names no one.
        ({"status": 304}, "not conditional"),
    ],
)
def test_an_account_answer_that_names_no_login_fails_the_check(
    stand: _Stand, entry: dict[str, Any], message: str
) -> None:
    stand.answer(_api(scenario(stand.origin), "user", entry))
    with pytest.raises(PullDataError) as failed:
        asyncio.run(active_account())
    assert failed.value.state == "gh_failed" and message in str(failed.value)
    assert "pull request" not in str(failed.value)


def test_an_account_answer_with_no_etag_is_asked_for_unconditionally_next(
    stand: _Stand,
) -> None:
    """Review A5 on #726: the old ETag would be another answer's."""

    assert asyncio.run(active_account()) == READER
    bare = {
        "status": 200,
        "headers": {"X-Ratelimit-Limit": "5000"},
        "body": {"login": "someone-else"},
    }
    stand.answer(_api(scenario(stand.origin), "user", bare))
    assert asyncio.run(active_account()) == "someone-else"
    assert asyncio.run(active_account()) == "someone-else"
    assert _gh_commands(stand) == ["api user", 'api user ["user-octo-reader"]', "api user"]


@pytest.mark.parametrize(
    ("state", "diagnostic", "outcome", "message"),
    [
        (
            "error",
            "dial tcp: no such host",
            "network_error",
            "api.github.com did not resolve (DNS)",
        ),
        ("timeout", None, "network_error", "GitHub did not answer in time"),
        ("error", "HTTP 503: private diagnostic", "network_error", "GitHub answered HTTP 503"),
        ("error", "HTTP 401: private diagnostic", "not_logged_in", "gh auth login"),
        ("error", "private diagnostic", "gh_failed", "not a GitHub login"),
    ],
)
def test_environment_token_login_resolution_failure_is_typed(
    state: str, diagnostic: str | None, outcome: str, message: str
) -> None:
    active = {"active": True, "login": "", "state": state, "error": diagnostic}
    payload = {"hosts": {"github.com": [active]}}
    with pytest.raises(GhError) as failure:
        parse_active_account(json.dumps(payload).encode())
    assert failure.value.state == outcome
    assert message in str(failure.value) and "private diagnostic" not in str(failure.value)


def test_merged_and_closed_pull_requests_compare_from_base_sha(stand: _Stand) -> None:
    origin = stand.origin
    merged = stand.refresh(8)
    assert merged.pull.merged and merged.comparison is not None
    assert (merged.comparison.base_commit, merged.comparison.base_from) == (
        origin["topic_before_merge"],
        "base_sha",
    )
    # 9's base.sha is on no mirrored ref, so it is fetched by ID first.
    closed = stand.refresh(9)
    assert closed.pull.head.repository is None and closed.pull.author is None
    assert closed.comparison is not None
    assert closed.comparison.base_commit == origin["rewritten_base"]
    assert closed.comparison.base == origin["base"]
    draft = stand.refresh(10)
    assert draft.pull.draft and draft.comparison is not None
    assert draft.comparison.base == origin["topic"]
    # Whether each can merge is its status's, read after its record.
    home, slug = stand.published.home, stand.published.slug
    conflicts = {number: read_pull_status(home, slug, number) for number in (8, 9, 10)}
    assert {number: kept and kept.conflicts for number, kept in conflicts.items()} == {
        8: "unknown",
        9: "unknown",
        10: "conflicting",
    }


def test_etags_are_not_sent_for_another_reader(stand: _Stand) -> None:
    stand.refresh(7)
    stand.answer({**scenario(stand.origin), "auth": account("someone-else")})
    stand.calls()
    record = stand.refresh(7)
    assert record.reader == "gh:someone-else"
    # The pull request's own reads; the account check's ``user`` is conditional on the
    # account, not on a record.
    sent = [
        call["args"]
        for call in stand.calls()
        if call["args"][0] == "api" and call["args"][-1] != "user"
    ]
    assert not any(arg.startswith("If-None-Match: ") for args in sent for arg in args)


def test_a_record_read_while_the_account_changed_is_discarded(stand: _Stand) -> None:
    stand.answer({**scenario(stand.origin), "auth": [account(READER), account("someone-else")]})
    with pytest.raises(PullDataError) as changed:
        stand.refresh(7)
    assert changed.value.state == "account_changed"
    assert stand.record(7) == "not_cached"


def test_a_head_that_moved_once_is_read_again(stand: _Stand) -> None:
    answers = scenario(stand.origin)
    path = "repos/octo/demo/pulls/7"
    body = answers["api"][path]["body"]
    earlier = stand.origin["fork_earlier"]
    stale = ok(path, {**body, "head": {**body["head"], "sha": earlier}})
    answers = _api(answers, path, [stale, answers["api"][path]])
    for part, empty in (
        ("check-runs", {"total_count": 0, "check_runs": []}),
        ("status", {"state": "pending", "statuses": []}),
    ):
        listed = page(f"repos/octo/demo/commits/{earlier}/{part}")
        answers = _api(answers, listed, ok(listed, empty))
    stand.answer(answers)
    record = stand.refresh(7)
    assert record.pull.head.sha == stand.origin["fork_head"]
    reads = [call for call in stand.calls() if call["args"][-1] == path]
    assert len(reads) == 2


def test_pages_follow_link_and_stop_at_the_cap(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pulls, "MAX_ISSUE_COMMENTS", 150)
    answers = scenario(stand.origin)
    base = "repos/octo/demo/issues/7/comments"
    template = answers["api"][page(base)]["body"][0]

    def comments(start: int, count: int) -> list[dict[str, Any]]:
        return [{**template, "id": start + index} for index in range(count)]

    def listed(number: int, count: int, *, more: bool) -> dict[str, Any]:
        path = f"{base}?per_page=100&page={number}"
        link = (
            {"Link": f'<https://api.github.com/{base}?page={number + 1}>; rel="next"'}
            if more
            else {}
        )
        return ok(path, comments(number * 1000, count), link)

    answers = _api(answers, page(base), listed(1, 100, more=True))
    answers = _api(answers, f"{base}?per_page=100&page=2", listed(2, 100, more=True))
    record = pulls.refresh_pull_request
    stand.answer(answers)
    cut = asyncio.run(record(stand.published, 7))
    assert len(cut.issue_comments) == 150 and cut.truncated.issue_comments
    pages_read = [call["args"][-1] for call in stand.calls() if base in call["args"][-1]]
    assert pages_read == [page(base), f"{base}?per_page=100&page=2"]


def test_bodies_and_hunks_are_cut_and_say_so(stand: _Stand) -> None:
    answers = scenario(stand.origin)
    path = "repos/octo/demo/pulls/7"
    long_body = "é" * MAX_BODY_BYTES
    answers = _api(answers, path, ok(path, {**answers["api"][path]["body"], "body": long_body}))
    comments = page("repos/octo/demo/pulls/7/comments")
    hunk = "@@ -1 +1 @@\n" + "\n".join(f"+line {index}" for index in range(4000))
    listed = [{**answers["api"][comments]["body"][0], "diff_hunk": hunk}]
    answers = _api(answers, comments, ok(comments, listed))
    stand.answer(answers)
    record = stand.refresh(7)
    assert record.pull.body_truncated and len(record.pull.body.encode()) <= MAX_BODY_BYTES
    kept = record.review_comments[0]
    assert kept.diff_hunk_truncated and kept.diff_hunk.endswith("+line 3999")
    assert (
        kept.diff_hunk.startswith("+line ") and len(kept.diff_hunk.encode()) <= MAX_DIFF_HUNK_BYTES
    )


def test_the_text_budget_cuts_later_text_first(stand: _Stand) -> None:
    record = stand.refresh(7)
    budget = escaped_size(record.pull.body) + 10
    cut = apply_text_budget(record, budget)
    assert cut.truncated.text and not cut.pull.body_truncated
    assert cut.issue_comments[0].body_truncated
    assert len(cut.issue_comments[0].body.encode()) == 10
    assert all(comment.body == "" for comment in cut.review_comments)
    assert apply_text_budget(record) == record


def test_cut_text_respects_characters() -> None:
    assert cut_text("aé", 2) == ("a", True)
    assert cut_text("one\ntwo\nthree", 7, keep="tail") == ("three", True)
    assert cut_text("short", 10) == ("short", False)


def test_a_record_from_another_schema_or_damaged_is_refetched(stand: _Stand) -> None:
    record = stand.refresh(7)
    home, slug = stand.published.home, stand.published.slug
    path = blob_path(home, slug, PULL_RECORD_BLOB_KIND, "7")
    assert path is not None
    payload = json.loads(path.read_bytes())

    def replace(raw: bytes) -> None:
        put_raw_blob(home, slug, PULL_RECORD_BLOB_KIND, "7", raw)

    replace(json.dumps({**payload, "schema_version": 0}).encode("utf-8"))
    assert stand.record(7) == "schema_mismatch"
    replace(b"{not json")
    assert stand.record(7) == "unreadable"
    replace(json.dumps({**payload, "reader": "anonymous"}).encode("utf-8"))
    assert stand.record(7) == "unreadable"
    replace(json.dumps({**payload, "number": 8}).encode("utf-8"))
    assert stand.record(7) == "unreadable"
    # What a record may hold is checked again when it is read, not only when it is
    # written: a login that is not one, a link that is not https, and a field the record
    # does not have, such as GitHub's own rendering of a body.
    pull = payload["pull"]
    for damaged in (
        {**payload, "pull": {**pull, "author": "not a login"}},
        {**payload, "pull": {**pull, "html_url": "javascript:alert(1)"}},
        {**payload, "pull": {**pull, "body_html": "<script>alert(1)</script>"}},
        # A field an earlier schema had, now the status's.
        {**payload, "pull": {**pull, "mergeable": "mergeable"}},
    ):
        replace(json.dumps(damaged).encode("utf-8"))
        assert stand.record(7) == "unreadable"
    stand.calls()
    pin = asyncio.run(open_pull_request(stand.published, 7, fetch="if_missing"))
    assert pin.head == record.pull.head.sha
    assert any(call["args"][0] == "api" for call in stand.calls())
    assert stand.record(7) == record


def test_a_cached_record_is_read_without_gh(stand: _Stand, monkeypatch: pytest.MonkeyPatch) -> None:
    stand.refresh(7)
    stand.calls()
    monkeypatch.setattr("metabrowser.builtin_plugins.github.gh.gh_executable", lambda: None)
    pin = asyncio.run(open_pull_request(stand.published, 7, fetch="if_missing"))
    assert pin.summary == f"open; fetched 2026-09-17T12:00:00Z by gh:{READER}"
    assert stand.calls() == []
    # A failed refresh beside a usable record answers from it and says why.
    kept = asyncio.run(open_pull_request(stand.published, 7, fetch="always"))
    assert kept.head == pin.head
    assert kept.summary.endswith(
        "; the refresh failed: Metabrowser could not find GitHub CLI (gh). Install it from https://cli.github.com/, then run gh auth login --hostname github.com. (gh_missing)"
    )
    # With no record to answer from, the failure is raised.
    delete_blob_entry(stand.published.home, stand.published.slug, PULL_RECORD_BLOB_KIND, "7")
    with pytest.raises(PullDataError) as refused:
        asyncio.run(open_pull_request(stand.published, 7, fetch="if_missing"))
    assert refused.value.state == "gh_missing"


def test_serialization_validates_and_bounds(stand: _Stand, monkeypatch: pytest.MonkeyPatch) -> None:
    record = stand.refresh(7)
    assert json.loads(serialize_pull_record(record))["number"] == 7
    monkeypatch.setattr("metabrowser.builtin_plugins.github.pull_record.MAX_PULL_RECORD_BYTES", 100)
    with pytest.raises(Exception, match="would be"):
        write_pull_record(stand.published.home, stand.published.slug, record)


def test_the_startup_sweep_leaves_records_alone(stand: _Stand) -> None:
    """The cache is opened, and swept, only for a source it does not hold yet.

    No transcript opens it while a record exists, so none would show a sweep that took
    the records with it.
    """

    record = stand.refresh(7)
    home, slug = stand.published.home, stand.published.slug
    stamp = read_pull_refresh(home, slug, 7)
    assert stamp is not None and stamp.outcome == "succeeded"
    open_cache(home)
    assert stand.record(7) == record
    assert read_pull_refresh(home, slug, 7) == stamp


def test_route_states_follow_age_and_refresh(stand: _Stand) -> None:
    record = stand.refresh(7)
    fresh = FETCHED_AT + timedelta(seconds=FRESHNESS_WINDOW_S)
    assert pull_state(record, now=fresh) == ("current", None)
    assert pull_state(record, now=fresh + timedelta(seconds=1)) == ("stale", None)
    assert pull_state("not_cached", now=fresh) == ("absent", "not_cached")
    assert pull_state("not_cached", now=fresh, refreshing=True) == ("pending", None)


def test_the_pull_route_and_the_comparison_it_names(
    pinned_pull: tuple[_Stand, TestClient],
) -> None:
    stand, client = pinned_pull
    origin = stand.origin
    envelope = _read(client, 7).json()
    assert (envelope["state"], envelope["number"], envelope["pin"]) == (
        "current",
        7,
        origin["fork_head"],
    )
    assert envelope["pin_ref"] == "refs/pull/7/head"
    assert envelope["record"]["reader"] == f"gh:{READER}"
    comparison = client.get(envelope["comparison_route"])
    assert comparison.status_code == 200
    body = comparison.json()
    assert body["resolved"]["base_policy"] == "merge_base"
    assert body["resolved"]["left"]["id"] == origin["base"]
    assert _changed(body) == {"docs/new.md", "src/app.txt"}
    # Merge base, not direct: the base branch's own README change is not the PR's.
    direct = client.get(
        "/api/plugin/diff/comparison",
        params={"left": origin["topic"], "right": origin["fork_head"]},
    ).json()
    assert direct["resolved"]["base_policy"] == "direct"
    assert "README.md" in _changed(direct)
    by_merge_base = client.get(
        "/api/plugin/diff/comparison",
        params={"left": origin["topic"], "right": origin["fork_head"], "base_policy": "merge_base"},
    ).json()
    assert by_merge_base["resolved"]["left"]["id"] == origin["base"]
    assert _changed(by_merge_base) == {"docs/new.md", "src/app.txt"}


def test_the_pull_route_answers_an_unchanged_record_with_a_304(
    pinned_pull: tuple[_Stand, TestClient],
) -> None:
    stand, client = pinned_pull
    first = _read(client, 7)
    etag = first.headers["etag"]
    unchanged = _read(client, 7, etag=etag)
    assert (unchanged.status_code, unchanged.content) == (304, b"")
    assert unchanged.headers["cache-control"] == "no-store"
    # Aging past the freshness window changes the state, and so the tag.
    stand.monkeypatch.setattr(
        pulls, "utc_now", lambda: FETCHED_AT + timedelta(seconds=FRESHNESS_WINDOW_S + 1)
    )
    aged = _read(client, 7, etag=etag)
    assert (aged.status_code, aged.json()["state"]) == (200, "stale")
    assert aged.headers["etag"] != etag


def test_labels_pending_holds_while_the_label_job_runs_and_the_set_lacks_a_shown_label(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A record cached before label colors names its labels alone (``mb-varu``).

    The pull route reads the set from the cache alone. Only ``labels-refresh`` starts its
    job, and while that job runs and the set does not hold a label the record names,
    ``labels_pending`` says so, which makes the page poll fast. Once the job has published,
    the label the set holds has its entry, and one it does not hold leaves nothing pending.
    """

    from metabrowser.builtin_plugins.github import pull_labels

    stand, client = pinned_pull
    path = blob_path(stand.published.home, stand.published.slug, PULL_RECORD_BLOB_KIND, "7")
    assert path is not None
    old = json.loads(path.read_bytes())
    old["projection_version"] = 1
    old["pull"]["labels"] = ["enhancement", "deleted-on-github"]
    put_raw_blob(
        stand.published.home,
        stand.published.slug,
        PULL_RECORD_BLOB_KIND,
        "7",
        json.dumps(old).encode("utf-8"),
    )
    stand.calls()
    bare = _read(client, 7).json()
    assert (bare["repository_labels"], bare["labels_pending"]) == ([], False)
    # A read is cache-only: it asked GitHub for nothing, the label set included.
    assert stand.calls() == []
    release = threading.Event()
    real = pull_labels.gh_api

    async def held(path: str, *, etag: str | None = None) -> GhResponse:
        await held_until(release, 30)
        return await real(path, etag=etag)

    monkeypatch.setattr(pull_labels, "gh_api", held)
    started = client.post("/api/plugin/github/labels-refresh", json={})
    assert (started.status_code, started.json()["refresh"]) == (202, "started")
    assert client.post("/api/plugin/github/labels-refresh", json={}).json()["refresh"] == "joined"
    running = _read(client, 7, etag=None).json()
    assert (running["repository_labels"], running["labels_pending"]) == ([], True)
    release.set()
    deadline = time.monotonic() + 30
    while client.get("/api/plugin/github/labels").json()["refreshing"]:
        assert time.monotonic() < deadline, "the label job did not end"
        time.sleep(0.05)
    colored = _read(client, 7).json()
    assert colored["repository_labels"] == [
        {
            "name": "enhancement",
            "color": "2700af",
            "description": "A label's description is its chip's tooltip",
        }
    ]
    # The set does not hold the other label, and no job runs: nothing is pending.
    assert colored["labels_pending"] is False
    assert [label["color"] for label in colored["record"]["pull"]["labels"]] == [None, None]


@pytest.mark.parametrize(
    ("part", "answer"),
    [
        ("", (400, "invalid_part")),
        ("pull/7", (400, "invalid_part")),
        ("../body", (400, "invalid_part")),
        ("body/1", (400, "invalid_part")),
        ("review/", (400, "invalid_part")),
        (f"issue_comment/{'1' * 21}", (400, "invalid_part")),
        # A part's name is judged before anything is read, so these two reach the next
        # check, which finds no GitHub repository.
        ("body", (409, "not_github")),
        ("review_comment/1", (409, "not_github")),
    ],
)
def test_the_markdown_route_names_a_part_before_it_reads_anything(
    part: str, answer: tuple[int, str]
) -> None:
    nothing = PullView(number=7, host=None, pin=None, pin_ref=None, refreshing=False, kept=None)
    status, body = asyncio.run(render_part(nothing, part))
    assert (status, body["code"]) == answer


def test_a_core_description_and_its_record_share_one_render(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A text renders by its part, its page, and itself, not by when it was read (mb-d59o).

    The record that follows a core preview usually carries the same description. Keyed by
    the core's ``observed_at`` and the record's ``fetched_at``, the two asked the Markdown
    child for two renders of one text, so the record's could not join the core's in flight.
    """

    from types import SimpleNamespace

    from metabrowser.builtin_plugins.github import pull_markdown, pull_text_render

    fixtures = Path(__file__).parent / "fixtures" / "github-pull-page-responses.json"
    recorded = json.loads(fixtures.read_text(encoding="utf-8"))
    record = PullRecord.model_validate(recorded["current"]["body"]["record"])
    asked: list[Any] = []

    class Child:
        async def render_inert(self, request: Any) -> dict[str, Any]:
            asked.append(request)
            return {"html": "<p>rendered</p>"}

    cached: list[Any] = ["not_cached", record]
    monkeypatch.setattr(pull_text_render, "shared_worker", Child)
    monkeypatch.setattr(pull_markdown.kpress_adapter, "document_stylesheets", dict)
    monkeypatch.setattr(
        pull_markdown, "cached_pull_record", lambda *_: (cached.pop(0), None, "f" * 64)
    )
    preview: Any = {
        "pull": record.pull.model_dump(mode="json"),
        "observed_at": "2026-09-17T11:59:00Z",
        "revision": "a" * 64,
    }

    async def core() -> Any:
        return preview

    view = PullView(
        number=7,
        host=SimpleNamespace(pulls=SimpleNamespace(home=Path(), slug="octo/demo")),  # pyright: ignore[reportArgumentType]
        pin=None,
        pin_ref=None,
        refreshing=False,
        kept=None,
    )
    early = asyncio.run(render_part(view, "body", current_core=core))
    later = asyncio.run(render_part(view, "body", current_core=core))
    assert (early[0], early[1]["core_revision"], later[0], later[1]["record_revision"]) == (
        200,
        "a" * 64,
        200,
        "f" * 64,
    )
    assert record.fetched_at != preview["observed_at"]
    assert len(asked) == 2
    assert asked[0].flight_key == asked[1].flight_key


def test_the_envelope_carries_the_status_its_verdict_and_checks_beside_the_record(
    pinned_pull: tuple[_Stand, TestClient],
) -> None:
    stand, client = pinned_pull
    answered = _read(client, 7)
    envelope = answered.json()
    head = envelope["record"]["pull"]["head"]["sha"]
    assert envelope["status"]["head"] == envelope["checks"]["head"] == head
    readiness = envelope["readiness"]
    assert (readiness["verdict"], readiness["head"]) == ("checks_pending", head)
    assert [row["kind"] for row in readiness["requirements"]] == ["conflicts", "checks", "reviews"]
    assert envelope["status_unavailable"] is None
    assert "readiness" not in envelope["record"]
    etag = answered.headers["etag"]
    assert _read(client, 7, etag=etag).status_code == 304
    # A newer read of the same head moves its observed_at, and so the tag.
    status = PullStatus.model_validate(envelope["status"])
    later = status.model_copy(update={"observed_at": "2026-09-17T12:05:00Z"})
    repository = ListedRepository(stand.published.home, stand.published.slug, "octo", "demo")
    assert write_pull_status(repository, later)
    moved = _read(client, 7, etag=etag)
    assert moved.status_code == 200 and moved.headers["etag"] != etag
    assert moved.json()["status"]["observed_at"] == "2026-09-17T12:05:00Z"
    # One for another head is kept and shown, and judges nothing: the verdict is status unavailable.
    pushed = later.model_copy(update={"head": "f" * 40, "observed_at": "2026-09-17T12:06:00Z"})
    assert write_pull_status(repository, pushed)
    other = _read(client, 7, etag=moved.headers["etag"])
    assert other.status_code == 200
    assert other.json()["readiness"] == {
        "verdict": "status_unavailable",
        "tone": "attention",
        "label": "Status unavailable",
        "head": head,
        "observed_at": None,
        "requirements": [],
        "auto_merge": None,
        "auto_merge_summary": None,
    }


def test_a_record_that_is_gone_or_replaced_stops_being_answered(
    pinned_pull: tuple[_Stand, TestClient],
) -> None:
    """The route keeps a parsed record in memory, and only while its file is the same."""

    stand, client = pinned_pull

    def answers() -> tuple[tuple[str, str | None, Any], tuple[int, str | None]]:
        envelope = _read(client, 7).json()
        text = client.get("/api/plugin/github/pull-markdown", params={"number": 7, "part": "body"})
        return (
            (envelope["state"], envelope["reason"], envelope["record"]),
            (text.status_code, text.json().get("code")),
        )

    read, rendered = answers()
    assert (read[0], rendered) == ("current", (200, None)) and read[2] is not None
    record = blob_path(stand.published.home, stand.published.slug, PULL_RECORD_BLOB_KIND, "7")
    assert record is not None
    elsewhere = stand.tmp_path / "elsewhere.json"
    record.rename(elsewhere)
    assert answers() == (("absent", "not_cached", None), (404, "not_cached"))
    # A link to the same bytes is not the record: the cache reads regular files only.
    record.symlink_to(elsewhere)
    assert answers() == (("absent", "unreadable", None), (404, "unreadable"))


def test_the_markdown_route_drops_the_kpress_icon_sprite(
    pinned_pull: tuple[_Stand, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser import kpress_adapter

    # KPress puts its icon sprite (several KB of SVG symbols) in every render. A long
    # conversation must not carry one copy per text, so the route answers none. The route
    # renders in the Markdown child, so KPress's own render of the text is made here.
    stand, client = pinned_pull
    record = stand.record(7)
    assert isinstance(record, PullRecord)
    raw = kpress_adapter.render_kpress_view(
        source_text=record.pull.body or "",
        source_path="pull-7-body.md",
        kind="markdown",
        view="document",
        ext=".md",
        mtime_hash="sprite",
        size=0,
        include_toc="off",
        plain_code=True,
    )
    assert "<symbol" in str(raw["html"])
    answered = client.get("/api/plugin/github/pull-markdown", params={"number": 7, "part": "body"})
    # A refusal names its code in the body; indexing it would say only that a key is missing.
    assert answered.status_code == 200, answered.text
    html = answered.json()["html"]
    for gone in ("<svg", "<symbol", "<use"):
        assert gone not in html, gone


def test_the_markdown_route_keeps_a_mermaid_block_for_the_page_to_draw(
    pinned_pull: tuple[_Stand, TestClient],
) -> None:
    """A text's Mermaid fence reaches the page as GitHub's fallback markup, the one block it
    draws as an image (pull-page.js, `drawTextDiagrams`); any other fence stays code."""

    stand, client = pinned_pull
    record = stand.record(7)
    assert isinstance(record, PullRecord)
    text = "Two boxes:\n\n```mermaid\nflowchart LR\n  A --> B\n```\n\n```python\nx = 1\n```\n"
    write_pull_record(
        stand.published.home,
        stand.published.slug,
        record.model_copy(update={"pull": record.pull.model_copy(update={"body": text})}),
    )
    answered = client.get("/api/plugin/github/pull-markdown", params={"number": 7, "part": "body"})
    # A refusal names its code in the body; indexing it would say only that a key is missing.
    assert answered.status_code == 200, answered.text
    html = answered.json()["html"]
    assert '<pre lang="mermaid"><code>flowchart LR\n  A --&gt; B\n</code></pre>' in html
    assert (html.count("<pre"), html.count("lang=")) == (2, 1)


def test_the_markdown_route_names_only_kpress_stylesheets_and_the_same_ones_for_any_text(
    pinned_pull: tuple[_Stand, TestClient],
) -> None:
    """A page sets a text in KPress's stylesheets; a comment must not choose what it loads."""

    _stand, client = pinned_pull
    answered = client.get("/api/plugin/github/pull-markdown", params={"number": 7, "part": "body"})
    assert answered.status_code == 200, answered.text
    answer = answered.json()
    assets = answer["assets"]["assets"]
    assert {asset["id"] for asset in assets} >= {"css/document.css", "css/components.css"}
    assert {asset["loading"] for asset in assets} == {"stylesheet"}
    assert "import_map" not in answer["assets"]
    # Computed once, from no text at all.
    from metabrowser import kpress_adapter

    assert answer["assets"] == kpress_adapter.document_stylesheets()


def test_harden_keeps_the_allowlist_and_is_idempotent() -> None:
    from metabrowser.inert_html import harden

    base = "https://github.com/o/r/pull/1"
    source = (
        '<p class="x">a &amp; b &lt;c&gt; <code class="language-py">x</code></p>'
        '<img alt="&quot;q&quot;"><ol start="3" id="o"><li>i</li></ol>'
        '<table><tr><td colspan="2" rowspan="100" align="CENTER" style="x">t</td></tr></table>'
        '<details open data-x="1"><summary>s</summary>d</details><custom-tag>kept text</custom-tag>'
    )
    once = harden(source, base)
    assert once == (
        '<p>a &amp; b &lt;c&gt; <code>x</code></p><span class="mb-image-fallback">"q"</span>'
        '<ol start="3"><li>i</li></ol>'
        '<table><tr><td colspan="2" align="center">t</td></tr></table>'
        "<details open><summary>s</summary>d</details>kept text"
    )
    assert harden(once, base) == once


def test_unreadable_optional_fields_are_left_empty_and_items_left_out(stand: _Stand) -> None:
    answers = scenario(stand.origin)
    comments = page("repos/octo/demo/issues/7/comments")
    comment = answers["api"][comments]["body"][0]
    odd = [{**comment, "user": {"login": "not a login"}}, {**comment, "id": "seven"}]
    answers = _api(answers, comments, ok(comments, odd))
    stand.answer(answers)
    record = stand.refresh(7)
    assert [comment.author for comment in record.issue_comments] == [None]
    assert record.truncated.issue_comments


def test_a_record_reads_no_checks_so_refused_check_pages_change_nothing(stand: _Stand) -> None:
    """Whether a pull request conflicts and how its checks stand are its status's, read
    with GraphQL: the full read asks neither check page, so a token without checks access
    leaves the record whole, and its status is read all the same."""

    answers = scenario(stand.origin)
    head = stand.origin["fork_head"]
    checks = page(f"repos/octo/demo/commits/{head}/check-runs")
    status_path = page(f"repos/octo/demo/commits/{head}/status")
    answers = _api(answers, checks, {"status": 403, "body": {"message": "Resource not accessible"}})
    answers = _api(answers, status_path, {"status": 422, "body": {"message": "No commit found"}})
    stand.answer(answers)
    record = stand.refresh(7)
    assert record.unavailable == {} and record.comparison is not None
    asked = [" ".join(call["args"]) for call in stand.calls()]
    assert not any("/commits/" in call for call in asked)
    assert sum("query=query PullStatus(" in call for call in asked) == 1
    assert set(record.model_dump()) >= {"pull", "issue_comments", "reviews", "review_comments"}
    assert not {"check_runs", "status"} & set(record.model_dump())
    assert "mergeable" not in record.pull.model_dump()


def test_a_refresh_keeps_the_status_beside_the_record_and_out_of_it(stand: _Stand) -> None:
    """The status is read after the record is published, and kept apart from it."""

    record = stand.refresh(7)
    assert _status_calls(stand) == ["number=7"]
    kept = kept_status(stand.published.home, stand.published.slug, 7)
    assert kept.status is not None and kept.checks is not None and kept.unavailable is None
    assert kept.status.head == kept.checks.head == record.pull.head.sha
    assert (kept.status.merge_state, kept.status.checks.state) == ("blocked", "pending")
    assert {item.name for item in kept.checks.items} == {
        "tests (3.13)",
        "docs",
        "docs/readthedocs.org:demo",
    }
    # The record is what it was before there was a status: nothing of it lives there.
    assert stand.record(7) == record and "merge_state" not in record.model_dump_json()


def test_a_status_read_github_refuses_leaves_the_record_and_the_status_before_it(
    stand: _Stand,
) -> None:
    first = stand.refresh(7)
    home, slug = stand.published.home, stand.published.slug
    before = kept_status(home, slug, 7)
    stand.monkeypatch.setattr(pulls, "utc_now", lambda: FETCHED_AT + timedelta(minutes=5))
    path = "graphql:status:7:start"
    stand.answer(_api(scenario(stand.origin), path, {"status": 502, "body": {"message": "bad"}}))
    record = stand.refresh(7)
    assert record.fetched_at > first.fetched_at
    assert pulls.last_refresh(stand.published, 7).outcome == "succeeded"  # pyright: ignore[reportOptionalMemberAccess]
    kept = kept_status(home, slug, 7)
    assert (kept.status, kept.checks) == (before.status, before.checks)
    assert kept.unavailable is not None and kept.unavailable != "succeeded"


def test_the_prefetch_leaves_the_status_to_the_page(stand: _Stand) -> None:
    """A record nobody is looking at reads no status: the prefetch's caps leave it out."""

    async def speculative() -> PullRecord:
        with gh_budget.speculative():
            return await pulls.refresh_pull_request(stand.published, 7)

    asyncio.run(speculative())
    assert _status_calls(stand) == []
    assert kept_status(stand.published.home, stand.published.slug, 7).status is None


def test_a_base_that_cannot_be_fetched_leaves_no_comparison(stand: _Stand) -> None:
    answers = scenario(stand.origin)
    path = "repos/octo/demo/pulls/9"
    body = answers["api"][path]["body"]
    gone = {**body, "base": {**body["base"], "sha": "1" * 40}}
    stand.answer(_api(answers, path, ok(path, gone)))
    record = stand.refresh(9)
    assert record.comparison is None
    assert record.unavailable == {"comparison": "fetch_failed"}


def test_an_oversized_page_is_asked_for_again_smaller(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("metabrowser.builtin_plugins.github.gh.GH_API_MAX_BYTES", 4000)
    answers = scenario(stand.origin)
    base = "repos/octo/demo/issues/7/comments"
    template = answers["api"][page(base)]["body"][0]
    comments = [
        {**template, "id": 1, "body": "first"},
        {**template, "id": 2, "body": "big " * 2000},
        {**template, "id": 3, "body": "third"},
    ]
    for size in (100, 50, 25, 5):
        path = f"{base}?per_page={size}&page=1"
        answers = _api(answers, path, ok(path, comments))
    for number, comment in enumerate(comments, start=1):
        path = f"{base}?per_page=1&page={number}"
        more = {"Link": f'<https://api.github.com/{base}?page={number + 1}>; rel="next"'}
        answers = _api(answers, path, ok(path, [comment], more if number < 3 else None))
    stand.answer(answers)
    record = stand.refresh(7)
    assert [comment.id for comment in record.issue_comments] == [1, 3]
    assert record.truncated.issue_comments
    asked = [call["args"][-1] for call in stand.calls() if call["args"][-1].startswith(base)]
    assert asked == [
        f"{base}?per_page=100&page=1",
        f"{base}?per_page=50&page=1",
        f"{base}?per_page=25&page=1",
        f"{base}?per_page=5&page=1",
        f"{base}?per_page=1&page=1",
        f"{base}?per_page=1&page=2",
        f"{base}?per_page=1&page=3",
    ]


def test_a_list_stops_at_its_page_cap(stand: _Stand, monkeypatch: pytest.MonkeyPatch) -> None:
    # Requests, not items: pages asked for again smaller spend the same allowance.
    monkeypatch.setattr(gh_lists, "EXTRA_PAGE_REQUESTS", 0)
    monkeypatch.setattr("metabrowser.builtin_plugins.github.gh.GH_API_MAX_BYTES", 4000)
    answers = scenario(stand.origin)
    base = "repos/octo/demo/pulls/7/reviews"
    template = answers["api"][page(base)]["body"][0]
    reviews = [{**template, "id": number, "body": "x" * 1500} for number in range(1, 11)]
    for size in (100, 50, 25, 5):
        path = f"{base}?per_page={size}&page=1"
        answers = _api(answers, path, ok(path, reviews[:size]))
    for number, review in enumerate(reviews, start=1):
        path = f"{base}?per_page=1&page={number}"
        more = {"Link": f'<https://api.github.com/{base}?page={number + 1}>; rel="next"'}
        answers = _api(answers, path, ok(path, [review], more))
    stand.answer(answers)
    record = stand.refresh(7)
    # The cap of 500 reviews allows five requests: four oversized, then one review.
    assert [review.id for review in record.reviews] == [1]
    assert record.truncated.reviews


def test_text_escaping_counts_against_the_read_bound(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    answers = scenario(stand.origin)
    comments = page("repos/octo/demo/issues/7/comments")
    control = [{**answers["api"][comments]["body"][0], "body": "\x01" * 60000}]
    stand.answer(_api(answers, comments, ok(comments, control)))
    monkeypatch.setattr(
        "metabrowser.builtin_plugins.github.pull_record.MAX_PULL_RECORD_BYTES", 120_000
    )
    record = stand.refresh(7)
    written = blob_path(stand.published.home, stand.published.slug, PULL_RECORD_BLOB_KIND, "7")
    assert written is not None
    assert written.stat().st_size <= 120_000
    assert record.truncated.text and record.issue_comments[0].body_truncated
    assert escaped_size(record.issue_comments[0].body) < 120_000


def test_a_reused_list_keeps_the_text_budget_cut(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("metabrowser.builtin_plugins.github.pull_record.MAX_TEXT_BYTES", 80)
    first = stand.refresh(7)
    assert first.truncated.text
    again = stand.refresh(7)
    assert again.truncated.text
    assert again.issue_comments == first.issue_comments


def test_a_body_that_is_not_json_is_a_typed_failure(stand: _Stand) -> None:
    comments = page("repos/octo/demo/issues/7/comments")
    answers = _api(scenario(stand.origin), comments, {"status": 200, "raw": "<html>"})
    stand.answer(answers)
    with pytest.raises(PullDataError) as refused:
        stand.refresh(7)
    assert refused.value.state == "gh_failed"


def test_a_record_the_cache_cannot_hold_or_read_is_typed(stand: _Stand) -> None:
    import shutil

    record = stand.refresh(7)
    written = blob_path(stand.published.home, stand.published.slug, PULL_RECORD_BLOB_KIND, "7")
    assert written is not None
    elsewhere = stand.tmp_path / "elsewhere.json"
    written.rename(elsewhere)
    written.symlink_to(elsewhere)
    assert stand.record(7) == "unreadable"
    written.unlink()
    pulls_dir = stand.published.home / source_pulls_directory(stand.published.slug)
    shutil.rmtree(pulls_dir)
    pulls_dir.write_text("not a directory", encoding="utf-8")
    with pytest.raises(PullDataError) as refused:
        stand.refresh(7)
    assert refused.value.state == "cache_unwritable"
    assert record.number == 7


def test_a_fetch_that_cannot_write_one_ref_writes_none(stand: _Stand) -> None:
    """The head is not left in the store beside a base branch Git could not update."""

    mirrored = "refs/remotes/origin/topic"
    _move_origin_ref(stand, "refs/heads/topic", stand.origin["draft_head"])
    # Git cannot take the base branch's lock while a directory has the lock's name.
    (stand.published.git_dir / f"{mirrored}.lock").mkdir(parents=True)
    with pytest.raises(PullDataError) as refused:
        stand.refresh(7)
    # The whole message: Git's own, which names the lock's path in the home, is not in it.
    assert (refused.value.state, str(refused.value)) == (
        "fetch_failed",
        "Git could not fetch the pull request",
    )
    assert asyncio.run(ref_commit(stand.published, "refs/pull/7/head")) is None
    assert asyncio.run(ref_commit(stand.published, mirrored)) == stand.origin["topic"]


def test_a_pull_requests_fetch_brings_no_tags(stand: _Stand) -> None:
    """A tag pointing into what is fetched would otherwise follow it into the store, where
    a tag is a name the mirror resolves; only the mirror's own update changes those."""

    _move_origin_ref(stand, "refs/tags/follows-the-head", stand.origin["fork_head"])
    stand.refresh(7)
    head = asyncio.run(ref_commit(stand.published, "refs/pull/7/head"))
    assert head == stand.origin["fork_head"]
    assert asyncio.run(ref_commit(stand.published, "refs/tags/follows-the-head")) is None


@pytest.mark.parametrize("number", [8, 9])
def test_only_an_open_pull_requests_refresh_fetches_its_base_branch(
    stand: _Stand, number: int
) -> None:
    """A merged or closed one compares from ``base.sha``, so it has no reason to move the
    mirror's branch, which a reader's pin may name. An open one compares from that branch."""

    mirrored = "refs/remotes/origin/topic"
    _move_origin_ref(stand, "refs/heads/topic", stand.origin["draft_head"])
    assert stand.refresh(number).pull.state == "closed"
    assert asyncio.run(ref_commit(stand.published, mirrored)) == stand.origin["topic"]
    assert stand.refresh(7).pull.state == "open"
    assert asyncio.run(ref_commit(stand.published, mirrored)) == stand.origin["draft_head"]


def test_a_git_failure_is_reported_without_gits_own_text(
    stand: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Git's message can name a path inside the application home; the refusal never does."""

    said = f"fatal: unable to read {stand.published.git_dir}/packed-refs"
    git = pull_refs.run_git

    async def failing(args: list[str], **kwargs: Any) -> bytes:
        if "show-ref" in args:
            raise GitError(said)
        return await git(args, **kwargs)

    monkeypatch.setattr(pull_refs, "run_git", failing)
    with pytest.raises(PullDataError) as refused:
        stand.refresh(7)
    message = "a Git command failed while reading it (--log-level debug shows Git's own message)"
    assert (refused.value.state, str(refused.value)) == ("git_failed", message)
    # The stamp is what the route and the next command show of it.
    stamp = read_pull_refresh(stand.published.home, stand.published.slug, 7)
    assert stamp is not None and (stamp.outcome, stamp.message) == ("git_failed", message)
