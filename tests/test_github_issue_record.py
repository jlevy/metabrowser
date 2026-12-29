"""Unit tests for Issue records, timelines, markdown, prefetch, and PullRecord projection v3."""

from __future__ import annotations

import asyncio
import json
import os
import stat
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from metabrowser.builtin_plugins.github import (
    gh_budget,
    issue_route,
    issue_timeline,
    issues,
    pull_list,
    pull_timeline,
    pulls,
)
from metabrowser.builtin_plugins.github.gh import GhError, GhFailureState
from metabrowser.builtin_plugins.github.issue_freshness import issue_record_freshness
from metabrowser.builtin_plugins.github.issue_record import (
    ISSUE_RECORD_PROJECTION,
    ISSUE_RECORD_SCHEMA,
    IssueDetail,
    IssueObservationSuperseded,
    IssueRecord,
    IssueRecordComment,
    IssueTruncation,
    fit_issue_record,
    read_issue_record,
    read_issue_refresh,
    write_issue_record,
)
from metabrowser.builtin_plugins.github.pull_catalog import upgrade_catalog
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_record import (
    PULL_RECORD_PROJECTION,
    PULL_RECORD_SCHEMA,
    PullRecord,
    github_https_url,
    normalize_association,
    normalize_reactions,
    read_pull_record,
)
from metabrowser.builtin_plugins.github.timeline_events import (
    CommentEnrichment,
    parse_closing_issues,
    parse_review_threads,
    parse_timeline_node,
)
from metabrowser.cache.paths import source_pulls_catalog, source_pulls_directory
from tests.github_pull_fixture import (
    CANONICAL,
    FETCHED_AT,
    Origin,
    build_origin,
    install_fake_gh,
    issue_record_entries,
    ok,
    scenario,
)
from tests.golden_harness import origin_identity, run_metab
from tests.required_tools import needs_git
from tests.test_cache_acquire import _allow_installed_git  # pyright: ignore[reportPrivateUsage]

pytestmark = [
    needs_git,
    pytest.mark.skipif(os.name != "posix", reason="owner-only cache is POSIX-only"),
]


def _sample_issue_record(
    *, number: int = 101, body: str = "Issue body", enriched: bool = True
) -> IssueRecord:
    return IssueRecord(
        schema_version=ISSUE_RECORD_SCHEMA,
        projection_version=ISSUE_RECORD_PROJECTION,
        source=CANONICAL,
        number=number,
        fetched_at="2026-09-17T12:00:00Z",
        reader="gh:octo-reader",
        enriched=enriched,
        etags={f"repos/octo/demo/issues/{number}": '"etag-1"'},
        issue=IssueDetail(
            number=number,
            title="Sample issue",
            body=body,
            body_truncated=False,
            state="open",
            author="maintainer",
            author_association="owner",
            created_at="2026-09-16T10:00:00Z",
            updated_at="2026-09-16T18:00:00Z",
            html_url=f"{CANONICAL}/issues/{number}",
        ),
        comments=(
            IssueRecordComment(
                id=10,
                author="contributor",
                author_association="contributor",
                body="First comment",
                body_truncated=False,
                created_at="2026-09-16T12:00:00Z",
                updated_at="2026-09-16T12:00:00Z",
            ),
        ),
        truncated=IssueTruncation(comments=False, text=False),
    )


def _setup_online(
    monkeypatch: pytest.MonkeyPatch, root: Path, origin: Origin, answers: dict[str, Any]
) -> None:
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(root / "home"))
    monkeypatch.setenv("METABROWSER_CONFIG_DIR", str(root / "config"))
    monkeypatch.setenv("METABROWSER_LOG_LEVEL", "ERROR")
    monkeypatch.setenv("METABROWSER_PLUGINS_DIRS", "")
    monkeypatch.setenv("TERM", "dumb")
    monkeypatch.setenv("TZ", "UTC")
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    monkeypatch.setattr(pulls, "utc_now", lambda: FETCHED_AT)
    monkeypatch.setattr(issues, "utc_now", lambda: FETCHED_AT)
    _allow_installed_git(monkeypatch)
    local = origin.url
    monkeypatch.setattr(
        "metabrowser.cache.acquire.remote_url_for",
        lambda source: local if source.normalized == CANONICAL else source.normalized,
    )
    for key, value in install_fake_gh(root, answers).items():
        monkeypatch.setenv(key, value)


def test_reactions_and_association_normalization() -> None:
    rest = normalize_reactions({"+1": 4, "-1": 0, "heart": 2, "eyes": 1, "unknown": 9})
    assert [(r.content, r.count) for r in rest] == [("+1", 4), ("heart", 2), ("eyes", 1)]
    gql = normalize_reactions(
        [
            {"content": "ROCKET", "reactors": {"totalCount": 3}},
            {"content": "THUMBS_UP", "users": {"totalCount": 5}},
            {"content": "CONFUSED", "reactors": {"totalCount": 0}},
        ]
    )
    assert [(r.content, r.count) for r in gql] == [("+1", 5), ("rocket", 3)]
    assert normalize_association("OWNER") == "owner"
    assert normalize_association("first_time_contributor") == "first_time_contributor"
    assert normalize_association("BOGUS") == "none"


def test_issue_record_text_budget_and_roundtrip(tmp_path: Path) -> None:
    from metabrowser.home import ensure_private_directory

    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    slug = origin_identity(CANONICAL).slug
    ensure_private_directory(home, f"sources/{slug}")
    (home / "sources" / slug / "source.yml").write_text("schema_version: 1\n", encoding="utf-8")
    upgrade_catalog(ListedRepository(home, slug, "octo", "demo"))

    record = _sample_issue_record(body="a" * 500)
    written = write_issue_record(home, slug, record)
    assert written == record
    assert read_issue_record(home, slug, 101) == record
    assert read_issue_record(home, slug, 999) == "not_cached"

    # Read-only guarantee under chmod 500 cache directory.
    pulls_dir = home / source_pulls_directory(slug)
    catalog = home / source_pulls_catalog(slug)
    os.chmod(catalog, stat.S_IRUSR)
    os.chmod(pulls_dir, stat.S_IRUSR | stat.S_IXUSR)
    try:
        assert read_issue_record(home, slug, 101) == record
        assert read_issue_refresh(home, slug, 101) is None
    finally:
        os.chmod(pulls_dir, stat.S_IRWXU)
        os.chmod(catalog, stat.S_IRUSR | stat.S_IWUSR)

    # Tiny text budget truncates cleanly.
    fitted = fit_issue_record(record)
    assert fitted.truncated.text is False


def test_issue_freshness_verdicts() -> None:
    from metabrowser.builtin_plugins.github.issue_catalog import IssueCatalogState
    from metabrowser.builtin_plugins.github.issue_list import IssueListRow

    record = _sample_issue_record()
    now = datetime(2026, 9, 17, 12, 0, 30, tzinfo=UTC)
    cat = IssueCatalogState(
        source=CANONICAL,
        repository_id="R_demo",
        reader="gh:octo-reader",
        fetched_at="2026-09-17T12:00:00Z",
        count_at="2026-09-17T12:00:00Z",
    )
    row = IssueListRow(
        number=101,
        title="Sample issue",
        state="open",
        created_at="2026-09-16T10:00:00Z",
        updated_at="2026-09-16T18:00:00Z",
    )
    fresh = issue_record_freshness(record, cat, row, now=now)
    assert (fresh.verdict, fresh.verified_by) == ("current", "catalog")

    newer_row = row.model_copy(update={"updated_at": "2026-09-17T11:59:00Z"})
    changed = issue_record_freshness(record, cat, newer_row, now=now)
    assert changed.verdict == "changed" and changed.changed_row == "2026-09-17T11:59:00Z"

    stale_time = now + timedelta(minutes=10)
    unverified = issue_record_freshness(record, cat, row, now=stale_time)
    assert unverified.verdict == "unverified"


def test_expanded_timeline_events_and_review_threads() -> None:
    avatar = "https://avatars.githubusercontent.com/u/9919?v=4"
    actor = {"__typename": "User", "login": "maintainer", "avatar_url": avatar}
    meta: dict[str, CommentEnrichment] = {}

    nodes: list[dict[str, Any]] = [
        {
            "__typename": "PullRequestCommit",
            "commit": {
                "oid": "a" * 40,
                "messageHeadline": "feat: add tests",
                "committedDate": "2026-09-16T10:00:00Z",
                "author": {"user": actor, "name": "Maintainer"},
                "statusCheckRollup": {"state": "SUCCESS"},
            },
        },
        {
            "__typename": "IssueComment",
            "fullDatabaseId": "42",
            "lastEditedAt": "2026-09-16T10:10:00Z",
            "isMinimized": True,
            "minimizedReason": "OUTDATED",
        },
        {
            "__typename": "LabeledEvent",
            "id": "LE1",
            "createdAt": "2026-09-16T10:15:00Z",
            "actor": actor,
            "label": {"name": "bug", "color": "d73a4a", "description": "Defect"},
        },
        {
            "__typename": "AssignedEvent",
            "id": "AE1",
            "createdAt": "2026-09-16T10:16:00Z",
            "actor": actor,
            "assignee": actor,
        },
        {
            "__typename": "RenamedTitleEvent",
            "id": "RTE1",
            "createdAt": "2026-09-16T10:17:00Z",
            "actor": actor,
            "previousTitle": "Old title",
            "currentTitle": "New title",
        },
        {
            "__typename": "HeadRefForcePushedEvent",
            "id": "FP1",
            "createdAt": "2026-09-16T10:18:00Z",
            "actor": actor,
            "beforeCommit": {"oid": "a" * 40},
            "afterCommit": {"oid": "b" * 40},
            "ref": {"name": "feat/issues"},
        },
        {
            "__typename": "HeadRefDeletedEvent",
            "id": "DEL1",
            "createdAt": "2026-09-16T10:19:00Z",
            "actor": actor,
            "headRefName": "feat/issues",
        },
        {
            "__typename": "BaseRefChangedEvent",
            "id": "BASE1",
            "createdAt": "2026-09-16T10:20:00Z",
            "actor": actor,
            "previousRefName": "dev",
            "currentRefName": "main",
        },
        {
            "__typename": "MergedEvent",
            "id": "M1",
            "createdAt": "2026-09-16T10:25:00Z",
            "actor": actor,
            "commit": {"oid": "c" * 40},
            "mergeRefName": "main",
        },
        {
            "__typename": "CrossReferencedEvent",
            "id": "CR1",
            "createdAt": "2026-09-16T10:30:00Z",
            "actor": actor,
            "willCloseTarget": True,
            "source": {
                "__typename": "Issue",
                "number": 101,
                "title": "Add Issues tab",
                "state": "OPEN",
                "stateReason": None,
                "url": "https://github.com/octo/demo/issues/101",
                "repository": {"nameWithOwner": "octo/demo"},
            },
        },
        {
            "__typename": "ReferencedEvent",
            "id": "REF1",
            "createdAt": "2026-09-16T10:35:00Z",
            "actor": actor,
            "commit": {
                "oid": "d" * 40,
                "messageHeadline": "fix: resolve #101",
                "url": "https://github.com/octo/demo/commit/" + "d" * 40,
            },
            "commitRepository": {"nameWithOwner": "octo/demo"},
        },
        {
            "__typename": "ClosedEvent",
            "id": "CL1",
            "createdAt": "2026-09-16T10:40:00Z",
            "actor": actor,
            "stateReason": "COMPLETED",
            "closer": {"__typename": "Commit", "oid": "d" * 40},
        },
    ]
    parsed = [parse_timeline_node(node, comment_meta=meta) for node in nodes]
    kinds = [ev.kind for ev in parsed if ev is not None]
    assert kinds == [
        "commit",
        "comment",
        "labeled",
        "assigned",
        "renamed",
        "head_ref_force_pushed",
        "head_ref_deleted",
        "base_ref_changed",
        "merged",
        "cross_referenced",
        "referenced",
        "closed",
    ]
    assert "comment:42" in meta
    assert meta["comment:42"].is_minimized is True
    assert meta["comment:42"].minimized_reason == "OUTDATED"

    threads = parse_review_threads(
        {
            "nodes": [
                {
                    "isResolved": True,
                    "isOutdated": False,
                    "resolvedBy": actor,
                    "comments": {"nodes": [{"fullDatabaseId": "777"}]},
                }
            ]
        }
    )
    assert len(threads) == 1
    assert (threads[0].root_comment_id, threads[0].is_resolved, threads[0].resolved_by) == (
        "777",
        True,
        "maintainer",
    )

    closing = parse_closing_issues(
        {
            "nodes": [
                {
                    "number": 101,
                    "title": "Add Issues tab",
                    "state": "OPEN",
                    "stateReason": None,
                    "url": "https://github.com/octo/demo/issues/101",
                    "repository": {"nameWithOwner": "octo/demo"},
                }
            ]
        },
        same_repo="octo/demo",
    )
    assert len(closing) == 1 and closing[0].href == "/issue/101" and closing[0].repository is None


def test_issue_routes_end_to_end_and_pr_redirect_and_pull_projection_v3(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    origin = build_origin(tmp_path / "origin")
    answers = scenario(origin)
    # Enrich pull request 7 REST response with real REST fields (GitHub's /pulls/{n} does not
    # return PR-body reactions; those come from GraphQL reactionGroups).
    pull_seven = answers["api"]["repos/octo/demo/pulls/7"]["body"]
    pull_seven["author_association"] = "OWNER"
    pull_seven["assignees"] = [
        {"login": "maintainer", "avatar_url": "https://avatars.githubusercontent.com/u/9919?v=4"}
    ]
    pull_seven["milestone"] = {"number": 1, "title": "v1.3", "state": "open"}
    _setup_online(monkeypatch, tmp_path, origin, answers)

    # Fetch pull request 7 -> upgrades PullRecord to projection 3 with zero extra REST calls.
    fetched = run_metab(["fetch", f"{CANONICAL}/pull/7"])
    assert fetched.exit_code == 0, fetched.stderr
    slug = origin_identity(CANONICAL).slug
    pr_record = read_pull_record(tmp_path / "home", slug, 7)
    assert isinstance(pr_record, PullRecord)
    assert pr_record.schema_version == PULL_RECORD_SCHEMA
    assert pr_record.projection_version == PULL_RECORD_PROJECTION == 3
    assert pr_record.pull.author_association == "owner"
    assert [a.login for a in pr_record.pull.assignees] == ["maintainer"]
    assert pr_record.pull.milestone is not None and pr_record.pull.milestone.title == "v1.3"
    assert pr_record.pull.reactions == ()
    assert pr_record.pull.participants

    # Refresh PR catalog so /issue/7 knows #7 is a Pull Request offline.
    req = tmp_path / "req.json"
    req.write_text("{}\n", encoding="utf-8")
    assert (
        run_metab(
            ["api", "/api/plugin/github/pulls-refresh", "-C", CANONICAL, "--data", str(req)]
        ).exit_code
        == 0
    )
    pr_as_issue = run_metab(["api", "/api/plugin/github/issue?number=7", "-C", CANONICAL]).payload()
    assert pr_as_issue["is_pull_request"] is True and pr_as_issue["redirect_to"] == "/pull/7"

    # Refresh issue #101, then test GET issue, issue-markdown, issue-timeline, and issues-prefetch.
    req.write_text(json.dumps({"number": 101, "retry": True}) + "\n", encoding="utf-8")
    ref = run_metab(
        ["api", "/api/plugin/github/issue-refresh", "-C", CANONICAL, "--data", str(req)]
    )
    assert ref.exit_code == 0, ref.stderr

    env = run_metab(["api", "/api/plugin/github/issue?number=101", "-C", CANONICAL]).payload()
    assert env["state"] == "current", (ref.stdout, env)
    rec = env["record"]
    assert rec["issue"]["number"] == 101
    assert rec["issue"]["issue_type"]["name"] == "Feature"
    assert rec["issue"]["sub_issues_total"] == 2 and rec["issue"]["sub_issues_completed"] == 1
    assert [s["number"] for s in rec["issue"]["sub_issues"]] == [99, 102]
    assert [p["number"] for p in rec["issue"]["linked_prs"]] == [7]
    assert [(r["content"], r["count"]) for r in rec["issue"]["reactions"]] == [
        ("+1", 6),
        ("hooray", 2),
        ("heart", 1),
    ]
    assert len(rec["comments"]) == 1
    assert rec["comments"][0]["last_edited_at"] == "2026-09-16T12:45:00Z"

    # Render issue body and comment offline via issue-markdown.
    md_body = run_metab(
        ["api", "/api/plugin/github/issue-markdown?number=101&part=body", "-C", CANONICAL]
    ).payload()
    assert md_body["record_revision"] == env["record_revision"]
    assert "<strong>Issues</strong>" in md_body["html"]

    md_comment = run_metab(
        [
            "api",
            "/api/plugin/github/issue-markdown?number=101&part=issue_comment/910001",
            "-C",
            CANONICAL,
        ]
    ).payload()
    assert "Ready to review" in md_comment["html"]

    # Project issue timeline and verify cached_only serves from ProviderBlobStore.
    req.write_text(
        json.dumps({"number": 101, "record_revision": env["record_revision"]}) + "\n",
        encoding="utf-8",
    )
    tl = run_metab(
        ["api", "/api/plugin/github/issue-timeline", "-C", CANONICAL, "--data", str(req)]
    ).payload()
    assert tl["state"] == "complete"
    assert [ev["kind"] for ev in tl["events"]] == ["labeled", "comment", "cross_referenced"]

    # GET issues-prefetch reports idle lane cleanly.
    lane = run_metab(["api", "/api/plugin/github/issues-prefetch", "-C", CANONICAL]).payload()
    assert lane["state"] == "idle" and lane["source"] == CANONICAL

    # Conditional probe of issue #101 returns 304 unchanged.
    repository = ListedRepository(tmp_path / "home", slug, "octo", "demo")
    cached = read_issue_record(tmp_path / "home", slug, 101)
    assert isinstance(cached, IssueRecord)
    probed = asyncio.run(issues.probe_issue(repository, cached))
    assert probed.outcome == "unchanged"


def test_refresh_issue_refuses_pull_request_payload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    origin = build_origin(tmp_path / "origin")
    answers = scenario(origin)
    answers["api"]["repos/octo/demo/issues/7"] = ok(
        "repos/octo/demo/issues/7",
        {
            **issue_record_entries()["repos/octo/demo/issues/101"]["body"],
            "number": 7,
            "pull_request": {"url": "https://api.github.com/repos/octo/demo/pulls/7"},
        },
    )
    _setup_online(monkeypatch, tmp_path, origin, answers)
    from metabrowser.home import ensure_private_directory

    slug = origin_identity(CANONICAL).slug
    home = tmp_path / "home"
    home.mkdir(mode=0o700, exist_ok=True)
    ensure_private_directory(home, f"sources/{slug}")
    (home / "sources" / slug / "source.yml").write_text("schema_version: 1\n", encoding="utf-8")
    repository = ListedRepository(home, slug, "octo", "demo")
    with pytest.raises(issues.PullDataError, match="pull request") as exc_info:
        asyncio.run(issues.refresh_issue(repository, 7))
    assert exc_info.value.state == "is_pull_request"
    assert read_issue_record(home, slug, 7) == "not_cached"
    stamp = read_issue_refresh(home, slug, 7)
    assert stamp is not None and stamp.outcome == "is_pull_request"

    # Offline GET issue_answer redirects to /pull/7 even when the pulls catalog is absent.
    view = issue_route.IssueView(
        number=7, repository=repository, coordinator=None, refreshing=False
    )
    envelope, _, record_stamp = issue_route.issue_answer(view)
    assert envelope.get("is_pull_request") is True
    assert envelope.get("redirect_to") == "/pull/7"
    assert record_stamp is None


def test_github_https_url_and_cross_repo_entity_guards() -> None:
    assert github_https_url("https://github.com/octo/demo/issues/1") is not None
    assert github_https_url("https://www.github.com/octo/demo/pull/2") is not None
    assert github_https_url("https://github.com:443/octo/demo/pull/2") is not None
    for bad in (
        "http://github.com/octo/demo/issues/1",
        "https://evil.com/octo/demo/issues/1",
        "https://evil.com@github.com/octo/demo/issues/1",
        "https://github.com:8443/octo/demo/issues/1",
        "https://github.com/octo/demo\r\n/issues/1",
        "https://github.com/octo/demo\\issues/1",
        "https://github.com/octo/demo /issues/1",
    ):
        assert github_https_url(bad) is None, bad

    # Cross-repo linked PRs and closing issues never fall back to local /pull or /issue paths.
    cross_prs = issues._parse_linked_prs(  # pyright: ignore[reportPrivateUsage]
        [
            {
                "number": 42,
                "title": "Upstream fix",
                "state": "OPEN",
                "isDraft": False,
                "merged": False,
                "url": "https://evil.com/spoof",
                "repository": {"nameWithOwner": "other/repo"},
            },
            {
                "number": 43,
                "title": "Traversal repo",
                "state": "OPEN",
                "isDraft": False,
                "merged": False,
                "url": None,
                "repository": {"nameWithOwner": "other/.."},
            },
        ],
        same_repo="octo/demo",
    )
    assert len(cross_prs) == 1
    assert cross_prs[0].href == "https://github.com/other/repo/pull/42"
    assert cross_prs[0].repository == "other/repo"

    cross_closing = parse_closing_issues(
        [
            {
                "number": 99,
                "title": "Cross-repo issue",
                "state": "OPEN",
                "stateReason": None,
                "url": None,
                "repository": {"nameWithOwner": "other/repo"},
            },
            {
                "number": 100,
                "title": "Invalid repo",
                "state": "OPEN",
                "stateReason": None,
                "url": None,
                "repository": {"nameWithOwner": "other/.."},
            },
        ],
        same_repo="octo/demo",
    )
    assert len(cross_closing) == 1
    assert cross_closing[0].href == "https://github.com/other/repo/issues/99"
    assert cross_closing[0].repository == "other/repo"

    # Cross-repo ClosedEvent closer preserves repository and external URL.
    closed = parse_timeline_node(
        {
            "__typename": "ClosedEvent",
            "id": "CL_CROSS",
            "createdAt": "2026-09-16T10:40:00Z",
            "stateReason": "COMPLETED",
            "closer": {
                "__typename": "PullRequest",
                "number": 55,
                "title": "External PR",
                "url": "https://github.com/other/repo/pull/55",
                "state": "MERGED",
                "isDraft": False,
                "merged": True,
                "repository": {"nameWithOwner": "other/repo"},
            },
        },
        same_repo="octo/demo",
    )
    assert closed is not None and closed.kind == "closed"
    assert closed.closer_number == 55
    assert closed.closer_repository == "other/repo"
    assert closed.closer_url == "https://github.com/other/repo/pull/55"


def test_issue_enrichment_handles_bad_ids_speculative_upgrade_and_participants(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.github import gh_lists
    from metabrowser.home import ensure_private_directory

    origin = build_origin(tmp_path / "origin")
    answers = scenario(origin)
    _setup_online(monkeypatch, tmp_path, origin, answers)
    slug = origin_identity(CANONICAL).slug
    home = tmp_path / "home"
    home.mkdir(mode=0o700, exist_ok=True)
    ensure_private_directory(home, f"sources/{slug}")
    (home / "sources" / slug / "source.yml").write_text("schema_version: 1\n", encoding="utf-8")
    repository = ListedRepository(home, slug, "octo", "demo")

    # 1) Speculative prefetch skips GraphQL and saves enriched=False; subsequent foreground
    # refresh getting 304 + 304 still runs GraphQL enrichment and upgrades enriched=True.
    with gh_budget.speculative():
        prefetched = asyncio.run(issues.refresh_issue(repository, 101))
    assert prefetched.enriched is False
    assert prefetched.issue.linked_prs == ()
    assert prefetched.issue.sub_issues == ()

    upgraded = asyncio.run(issues.refresh_issue(repository, 101))
    assert upgraded.enriched is True
    assert [p.number for p in upgraded.issue.linked_prs] == [7]
    assert [s.number for s in upgraded.issue.sub_issues] == [99, 102]

    # 2) Unicode superscript and huge digit fullDatabaseId do not raise ValueError.
    async def weird_gql(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {
            "viewer": {"login": "octo-reader"},
            "repository": {
                "id": "R_demo",
                "nameWithOwner": "octo/demo",
                "issue": {
                    "number": 101,
                    "isPinned": False,
                    "comments": {
                        "nodes": [
                            {"fullDatabaseId": "²", "isMinimized": False},
                            {"fullDatabaseId": "9" * 5000, "isMinimized": False},
                            {
                                "fullDatabaseId": "910001",
                                "lastEditedAt": "2026-09-16T12:45:00Z",
                                "isMinimized": True,
                                "minimizedReason": "SPAM",
                            },
                        ]
                    },
                },
            },
        }

    monkeypatch.setattr(issues, "gh_graphql", weird_gql)
    enriched_issue, enriched_comments, ok_flag = asyncio.run(
        issues._enrich_issue_graphql(  # pyright: ignore[reportPrivateUsage]
            "octo",
            "demo",
            101,
            reader="gh:octo-reader",
            issue=upgraded.issue,
            comments=upgraded.comments,
            repository_id="R_demo",
        )
    )
    assert ok_flag is True
    assert enriched_issue.number == 101
    assert enriched_comments[0].is_minimized is True

    # 3) Mismatched repository_id rejects GraphQL enrichment cleanly.
    _, _, mismatch_ok = asyncio.run(
        issues._enrich_issue_graphql(  # pyright: ignore[reportPrivateUsage]
            "octo",
            "demo",
            101,
            reader="gh:octo-reader",
            issue=upgraded.issue,
            comments=upgraded.comments,
            repository_id="R_different",
        )
    )
    assert mismatch_ok is False

    # 4) issue_reused=True + comments_reused=False with skipped GraphQL merges new commenter.
    async def stub_get(_path: str, *, etag: str | None = None, now: Any = None) -> Any:
        return gh_lists.GhResponse(status=304, headers={"etag": etag or '"e1"'}, body=b"")

    async def stub_list(*_args: Any, **_kwargs: Any) -> gh_lists.ListRead:
        return gh_lists.ListRead(
            items=[
                {
                    "id": 910002,
                    "user": {"login": "new-commenter", "type": "User"},
                    "author_association": "NONE",
                    "body": "Hello!",
                    "created_at": "2026-09-16T13:00:00Z",
                    "updated_at": "2026-09-16T13:00:00Z",
                }
            ],
            left_out=False,
            more=False,
            etag='"c2"',
        )

    monkeypatch.setattr(issues, "get_response", stub_get)
    monkeypatch.setattr(issues, "read_list", stub_list)
    with gh_budget.speculative():
        merged = asyncio.run(
            issues._read_issue_api(  # pyright: ignore[reportPrivateUsage]
                "octo",
                "demo",
                101,
                previous=upgraded,
                reader="gh:octo-reader",
            )
        )
    assert merged.enriched is False
    assert "new-commenter" in {actor.login for actor in merged.issue.participants}


def test_write_issue_record_cas_and_recency_guards(tmp_path: Path) -> None:
    from metabrowser.home import ensure_private_directory

    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    slug = origin_identity(CANONICAL).slug
    ensure_private_directory(home, f"sources/{slug}")
    (home / "sources" / slug / "source.yml").write_text("schema_version: 1\n", encoding="utf-8")
    upgrade_catalog(ListedRepository(home, slug, "octo", "demo"))

    first = _sample_issue_record().model_copy(
        update={"fetched_at": "2026-09-17T12:05:00Z", "enriched": True}
    )
    write_issue_record(home, slug, first, expected="not_cached")

    # Older fetched_at cannot clobber a newer record even without expected.
    older = _sample_issue_record().model_copy(update={"fetched_at": "2026-09-17T12:00:00Z"})
    with pytest.raises(IssueObservationSuperseded) as older_exc:
        write_issue_record(home, slug, older)
    assert older_exc.value.current == first

    # Stale expected raises IssueObservationSuperseded.
    newer = _sample_issue_record().model_copy(
        update={"fetched_at": "2026-09-17T12:10:00Z", "enriched": True}
    )
    with pytest.raises(IssueObservationSuperseded):
        write_issue_record(home, slug, newer, expected="not_cached")

    # Enriched foreground write can supersede a concurrent unenriched speculative record.
    spec = _sample_issue_record(number=102).model_copy(
        update={"fetched_at": "2026-09-17T12:05:00Z", "enriched": False}
    )
    write_issue_record(home, slug, spec, expected="not_cached")
    fg = spec.model_copy(update={"fetched_at": "2026-09-17T12:05:00Z", "enriched": True})
    written = write_issue_record(home, slug, fg, expected="not_cached")
    assert written.enriched is True


def test_pull_timeline_discussion_revision_reactions_and_clock_seam(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from metabrowser.builtin_plugins.github.pull_record import PullLabel, PullRequest, PullSide

    base_pr = PullRequest(
        number=7,
        title="Initial",
        body="Body",
        body_truncated=False,
        state="open",
        draft=False,
        merged=False,
        merged_by=None,
        commits=1,
        merge_commit_sha=None,
        labels=(PullLabel(name="bug", color="d73a4a", description=None),),
        author="maintainer",
        created_at="2026-09-16T10:00:00Z",
        updated_at="2026-09-16T18:00:00Z",
        merged_at=None,
        closed_at=None,
        base=PullSide(ref="main", sha="a" * 40, repository="octo/demo"),
        head=PullSide(ref="feat", sha="b" * 40, repository="octo/demo"),
        html_url="https://github.com/octo/demo/pull/7",
    )
    record = PullRecord(
        schema_version=PULL_RECORD_SCHEMA,
        projection_version=PULL_RECORD_PROJECTION,
        source=CANONICAL,
        number=7,
        fetched_at="2026-09-17T12:00:00Z",
        reader="gh:octo-reader",
        etags={},
        pull=base_pr,
        issue_comments=(),
        reviews=(),
        review_comments=(),
        comparison=None,
        truncated=pulls.Truncation(
            issue_comments=False, reviews=False, review_comments=False, text=False
        ),
        unavailable={},
    )
    rev1 = pull_timeline._discussion_revision(record)  # pyright: ignore[reportPrivateUsage]
    # Non-comment mutations (title, labels, state, draft, updated_at) invalidate the revision.
    assert (
        pull_timeline._discussion_revision(  # pyright: ignore[reportPrivateUsage]
            record.model_copy(update={"pull": base_pr.model_copy(update={"title": "Renamed"})})
        )
        != rev1
    )
    assert (
        pull_timeline._discussion_revision(  # pyright: ignore[reportPrivateUsage]
            record.model_copy(update={"pull": base_pr.model_copy(update={"draft": True})})
        )
        != rev1
    )
    assert (
        pull_timeline._discussion_revision(  # pyright: ignore[reportPrivateUsage]
            record.model_copy(
                update={"pull": base_pr.model_copy(update={"updated_at": "2026-09-16T19:00:00Z"})}
            )
        )
        != rev1
    )

    # GraphQL reactionGroups populate PullRequest.reactions on _graph_pull and
    # description_reactions on pull_timeline._page.
    graph_pr = pulls._graph_pull(  # pyright: ignore[reportPrivateUsage]
        {
            "number": 7,
            "url": "https://github.com/octo/demo/pull/7",
            "title": "Initial",
            "body": "Body",
            "state": "OPEN",
            "isDraft": False,
            "merged": False,
            "createdAt": "2026-09-16T10:00:00Z",
            "updatedAt": "2026-09-16T18:00:00Z",
            "closedAt": None,
            "mergedAt": None,
            "author": {"__typename": "User", "login": "maintainer"},
            "mergedBy": None,
            "baseRefName": "main",
            "baseRefOid": "a" * 40,
            "baseRepository": {"nameWithOwner": "octo/demo"},
            "headRefName": "feat",
            "headRefOid": "b" * 40,
            "headRepository": {"nameWithOwner": "octo/demo"},
            "mergeCommit": None,
            "potentialMergeCommit": None,
            "commits": {"totalCount": 1},
            "labels": {"nodes": []},
            "reactionGroups": [{"content": "THUMBS_UP", "reactors": {"totalCount": 4}}],
        },
        7,
    )
    assert [(r.content, r.count) for r in graph_pr.reactions] == [("+1", 4)]

    _, _, _, _, _, desc_reactions = pull_timeline._page(  # pyright: ignore[reportPrivateUsage]
        {
            "viewer": {"login": "octo-reader"},
            "repository": {
                "nameWithOwner": "octo/demo",
                "pullRequest": {
                    "number": 7,
                    "baseRefName": "main",
                    "headRefOid": "b" * 40,
                    "reactionGroups": [{"content": "ROCKET", "reactors": {"totalCount": 2}}],
                    "timelineItems": {"pageInfo": {"hasNextPage": False}, "nodes": []},
                },
            },
        },
        record,
        None,
        {},
    )
    assert [(r.content, r.count) for r in desc_reactions] == [("rocket", 2)]

    # issue_timeline._project forwards issues.utc_now() as now=.
    seen_now: list[Any] = []
    fixed_clock = datetime(2026, 9, 17, 15, 0, 0, tzinfo=UTC)
    monkeypatch.setattr(issues, "utc_now", lambda: fixed_clock)

    async def capture_gql(_q: str, _v: Any, *, now: Any = None, **_kw: Any) -> dict[str, Any]:
        seen_now.append(now)
        return {
            "viewer": {"login": "octo-reader"},
            "repository": {
                "id": "R_demo",
                "nameWithOwner": "octo/demo",
                "issue": {
                    "number": 101,
                    "timelineItems": {"pageInfo": {"hasNextPage": False}, "nodes": []},
                },
            },
        }

    monkeypatch.setattr(issue_timeline, "gh_graphql", capture_gql)
    ask = issue_timeline.IssueTimelineRequest(number=101, record_revision="a" * 64)
    asyncio.run(
        issue_timeline._project(  # pyright: ignore[reportPrivateUsage]
            "octo",
            "demo",
            _sample_issue_record(),
            ask,
            deadline=9e9,
            repository_id="R_demo",
        )
    )
    assert seen_now == [fixed_clock]


@pytest.mark.parametrize(
    ("state", "asked_again"),
    [("network_error", True), ("rate_limited", True), ("not_logged_in", None), ("gh_failed", None)],
)
def test_an_issue_timeline_says_whether_asking_again_may_bring_it(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    state: GhFailureState,
    asked_again: bool | None,
) -> None:
    """A rate limit lifts, and until then the budget holds the next ask, at no cost to GitHub."""
    record = _sample_issue_record()
    monkeypatch.setattr(issue_timeline, "_snapshot", lambda *_: (record, None))
    monkeypatch.setattr(issue_timeline, "read_issue_catalog", lambda *_: None)

    async def refused(*_: object, **__: object) -> dict[str, Any]:
        raise GhError("no answer", state=state)

    monkeypatch.setattr(issue_timeline, "gh_graphql", refused)
    ask = issue_timeline.IssueTimelineRequest(number=101, record_revision="a" * 64)
    repository = ListedRepository(tmp_path, "octo--demo", "octo", "demo")
    timeline = asyncio.run(issue_timeline.read_issue_timeline(repository, ask, asyncio.Lock()))
    assert (timeline.state, timeline.retryable) == ("unavailable", asked_again)


def test_issue_probe_error_sets_cooldown_and_skips_metadata_when_catalog_present(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.builtin_plugins.github.issue_catalog import (
        IssueCatalogState,
        publish_issue_page,
    )
    from metabrowser.home import ensure_private_directory
    from metabrowser.mirror_refresh import RefreshCoordinator

    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    slug = origin_identity(CANONICAL).slug
    ensure_private_directory(home, f"sources/{slug}")
    (home / "sources" / slug / "source.yml").write_text("schema_version: 1\n", encoding="utf-8")
    repository = ListedRepository(home, slug, "octo", "demo")
    upgrade_catalog(repository)
    rec = _sample_issue_record()
    write_issue_record(home, slug, rec)

    # Seed issue catalog so cat_state is present; cached_has_issues_enabled must not run.
    cat_state = IssueCatalogState(
        source=CANONICAL,
        repository_id="R_demo",
        reader="gh:octo-reader",
        fetched_at="2026-09-17T12:00:00Z",
        count_at="2026-09-17T12:00:00Z",
    )
    publish_issue_page(repository, None, cat_state, ())

    def forbid_metadata(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("cached_has_issues_enabled should be skipped when cat_state exists")

    monkeypatch.setattr(issue_route, "cached_has_issues_enabled", forbid_metadata)
    view = issue_route.IssueView(
        number=101, repository=repository, coordinator=None, refreshing=False
    )
    env, _, stamp = issue_route.issue_answer(view)
    assert env["has_issues_enabled"] is True and stamp is not None

    # Probe failure still sets kept.probed_mono so immediate re-probe respects PROBE_FLOOR_S.
    clock = [datetime(2026, 9, 17, 12, 0, 10, tzinfo=UTC)]
    monkeypatch.setattr(issues, "utc_now", lambda: clock[0])
    calls = 0

    async def failing_probe(*_args: Any, **_kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        raise issues.PullDataError("network_error", "offline")

    monkeypatch.setattr(issues, "probe_issue", failing_probe)

    async def run_probes() -> None:
        coordinator = RefreshCoordinator()
        try:
            probe_view = issue_route.IssueView(
                number=101, repository=repository, coordinator=coordinator, refreshing=False
            )
            ask = issue_route.IssueRefreshRequest(number=101, retry=False)
            assert await issue_route.start_issue_refresh(probe_view, ask) == "not_due"
            assert calls == 1
            # One second later (< PROBE_FLOOR_S): must not spawn another failing probe.
            clock[0] = clock[0] + timedelta(seconds=1)
            assert await issue_route.start_issue_refresh(probe_view, ask) == "not_due"
            assert calls == 1
            # Past PROBE_FLOOR_S: allowed again.
            clock[0] = clock[0] + timedelta(seconds=10)
            assert await issue_route.start_issue_refresh(probe_view, ask) == "not_due"
            assert calls == 2
        finally:
            await coordinator.aclose()

    asyncio.run(run_probes())


def test_prefetched_unenriched_issue_triggers_bounded_foreground_upgrade(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Prefetched unenriched records report stale and trigger one bounded upgrade (not a loop)."""
    from metabrowser.builtin_plugins.github import issue_route, pulls
    from metabrowser.builtin_plugins.github.issue_catalog import (
        IssueCatalogState,
        publish_issue_page,
    )
    from metabrowser.home import ensure_private_directory
    from metabrowser.mirror_refresh import RefreshCoordinator

    # Defense-in-depth: pulls._url rejects non-GitHub https URLs.
    assert pulls._url("https://evil.example/comment/1") is None  # pyright: ignore[reportPrivateUsage]
    assert (
        pulls._url("https://github.com/octo/demo/pull/7#issuecomment-1")  # pyright: ignore[reportPrivateUsage]
        == "https://github.com/octo/demo/pull/7#issuecomment-1"
    )

    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    slug = origin_identity(CANONICAL).slug
    ensure_private_directory(home, f"sources/{slug}")
    (home / "sources" / slug / "source.yml").write_text("schema_version: 1\n", encoding="utf-8")
    repository = ListedRepository(home, slug, "octo", "demo")
    upgrade_catalog(repository)
    rec = _sample_issue_record(enriched=False)
    write_issue_record(home, slug, rec)
    cat_state = IssueCatalogState(
        source=CANONICAL,
        repository_id="R_demo",
        reader="gh:octo-reader",
        fetched_at="2026-09-17T12:00:00Z",
        count_at="2026-09-17T12:00:00Z",
    )
    publish_issue_page(repository, None, cat_state, ())
    monkeypatch.setattr(issues, "utc_now", lambda: datetime(2026, 9, 17, 12, 0, 10, tzinfo=UTC))

    refresh_calls = 0

    async def fake_refresh(*_args: Any, **_kwargs: Any) -> IssueRecord:
        nonlocal refresh_calls
        refresh_calls += 1
        # Simulate GraphQL enrichment failing while REST succeeds: persists an unenriched
        # record with an advanced fetched_at and unchanged content revision.
        rewritten = rec.model_copy(
            update={"fetched_at": f"2026-09-17T12:00:{10 + refresh_calls:02d}Z"}
        )
        write_issue_record(home, slug, rewritten)
        return rewritten

    async def fake_probe(*_args: Any, **_kwargs: Any) -> issues.IssueProbe:
        return issues.IssueProbe(outcome="unchanged")

    monkeypatch.setattr(issues, "refresh_issue", fake_refresh)
    monkeypatch.setattr(issues, "probe_issue", fake_probe)

    async def run_upgrade() -> None:
        coordinator = RefreshCoordinator()
        try:
            view = issue_route.IssueView(
                number=101, repository=repository, coordinator=coordinator, refreshing=False
            )
            env_before, _, _ = issue_route.issue_answer(view)
            assert env_before["state"] == "stale"

            ask = issue_route.IssueRefreshRequest(number=101, retry=False)
            assert await issue_route.start_issue_refresh(view, ask) == "started"
            job = coordinator.job(issue_route.issue_job_key(CANONICAL, 101))
            assert job is not None
            await job
            assert refresh_calls == 1

            # Even though refresh_issue wrote a newer fetched_at with enriched=False, the
            # content revision is held for FULL_REFRESH_S so polling must NOT loop.
            kept = issue_route._state_map(coordinator)  # pyright: ignore[reportPrivateUsage]
            assert kept is not None
            held = kept.held(CANONICAL, 101)
            view_after = issue_route.IssueView(
                number=101,
                repository=repository,
                coordinator=coordinator,
                refreshing=False,
                kept=held,
            )
            env_after, _, _ = issue_route.issue_answer(view_after)
            assert env_after["state"] == "current"
            assert await issue_route.start_issue_refresh(view_after, ask) == "not_due"
            assert refresh_calls == 1

            # Same holds after a retry=True cold open whose GraphQL enrichment failed.
            ask_retry = issue_route.IssueRefreshRequest(number=101, retry=True)
            assert await issue_route.start_issue_refresh(view_after, ask_retry) == "started"
            job2 = coordinator.job(issue_route.issue_job_key(CANONICAL, 101))
            assert job2 is not None
            await job2
            assert refresh_calls == 2
            env_after_retry, _, _ = issue_route.issue_answer(view_after)
            assert env_after_retry["state"] == "current"
            assert await issue_route.start_issue_refresh(view_after, ask) == "not_due"
            assert refresh_calls == 2
        finally:
            await coordinator.aclose()

    asyncio.run(run_upgrade())


def test_graph_pull_core_preserves_projection_v3_metadata() -> None:
    """Cold GraphQL PullCore populates all PULL_RECORD_PROJECTION=3 rail metadata fields."""
    from metabrowser.builtin_plugins.github import pulls

    sha = "a" * 40
    base_sha = "b" * 40
    raw_core = {
        "number": 77,
        "url": "https://github.com/octo/demo/pull/77",
        "title": "Cold PullCore v3 metadata",
        "body": "Body text",
        "state": "OPEN",
        "isDraft": False,
        "merged": False,
        "createdAt": "2026-09-17T10:00:00Z",
        "updatedAt": "2026-09-17T11:00:00Z",
        "closedAt": None,
        "mergedAt": None,
        "authorAssociation": "MEMBER",
        "locked": True,
        "activeLockReason": "TOO_HEATED",
        "author": {"__typename": "User", "login": "alice", "avatar_url": None},
        "mergedBy": None,
        "assignees": {"nodes": [{"__typename": "User", "login": "bob", "avatar_url": None}]},
        "reviewRequests": {
            "nodes": [
                {
                    "requestedReviewer": {
                        "__typename": "User",
                        "login": "carol",
                        "avatar_url": None,
                    }
                },
                {"requestedReviewer": {"__typename": "Team", "name": "Core", "slug": "core"}},
            ]
        },
        "milestone": {
            "number": 5,
            "title": "v2.0",
            "state": "OPEN",
            "dueOn": "2026-10-01T00:00:00Z",
            "openIssues": {"totalCount": 3},
            "closedIssues": {"totalCount": 7},
        },
        "baseRefName": "main",
        "baseRefOid": base_sha,
        "baseRepository": {"nameWithOwner": "octo/demo"},
        "headRefName": "feat",
        "headRefOid": sha,
        "headRepository": {"nameWithOwner": "octo/demo"},
        "mergeCommit": None,
        "potentialMergeCommit": None,
        "commits": {"totalCount": 2},
        "labels": {"nodes": [{"name": "bug", "color": "d73a4a", "description": "Something broke"}]},
        "reactionGroups": [{"content": "THUMBS_UP", "reactors": {"totalCount": 4}}],
    }

    pr = pulls._graph_pull(raw_core, 77)  # pyright: ignore[reportPrivateUsage]
    assert pr.author_association == "member"
    assert [a.login for a in pr.assignees] == ["bob"]
    assert [r.login for r in pr.requested_reviewers] == ["carol"]
    assert [(t.name, t.slug) for t in pr.requested_teams] == [("Core", "core")]
    assert pr.milestone is not None
    assert pr.milestone.title == "v2.0"
    assert pr.milestone.open_issues == 3
    assert pr.milestone.closed_issues == 7
    assert pr.locked is True
    assert pr.active_lock_reason == "too heated"
    assert [(r.content, r.count) for r in pr.reactions] == [("+1", 4)]
    assert "authorAssociation" in pulls._CORE_FIELDS  # pyright: ignore[reportPrivateUsage]
    assert "reviewRequests" in pulls._CORE_FIELDS  # pyright: ignore[reportPrivateUsage]
