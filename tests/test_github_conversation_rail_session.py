"""Browserless session tests for shared GitHub UI, Conversation engine, and Metadata Rail."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from metabrowser.builtin_plugins.github.pull_record import PullLabel
from metabrowser.builtin_plugins.github.timeline_events import (
    CommentEnrichment,
    ReviewThreadState,
    TimelineAssignEvent,
    TimelineCommitRefEvent,
    TimelineCrossRefEvent,
    TimelineIssueTypeEvent,
    TimelineLabelEvent,
    TimelineLifecycleEvent,
    TimelineMilestoneEvent,
    TimelineRefEvent,
    TimelineRenameEvent,
    TimelineReviewRequestEvent,
    TimelineSubIssueEvent,
    parse_closing_issues,
    parse_review_threads,
)
from tests.required_tools import needs_node

REPO_ROOT = Path(__file__).resolve().parent.parent
SESSION_SCRIPT = REPO_ROOT / "tests/dom/github-conversation-rail-session.js"


@needs_node
def test_shared_conversation_and_metadata_rail_session() -> None:
    result = subprocess.run(
        ["node", str(SESSION_SCRIPT)],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["prRailOrder"] == [
        "reviewers",
        "assignees",
        "labels",
        "projects",
        "milestone",
        "development",
        "participants",
        "lock",
    ]
    assert data["issueRailBotOnlyOrder"] == [
        "assignees",
        "labels",
        "type",
        "milestone",
        "relationships",
        "development",
    ]
    assert data["timelineKinds"] == [
        "labeled",
        "renamed",
        "cross_referenced",
        "head_ref_force_pushed",
        "closed",
    ]
    assert data["cacheStats"]["descriptions"]["texts"] == 2
    assert data["cacheStats"]["parts"]["texts"] == 1
    assert data["suggestionCount"] == 1
    assert data["resolvedThreadReplies"] == 1


@needs_node
def test_python_to_js_timeline_wire_schema_parity() -> None:
    """Serialize real Pydantic timeline models and verify JS parses and renders every field."""
    revision = "a" * 64
    commit_oid = "1234567890abcdef1234567890abcdef12345678"
    merge_oid = "fedcba0987654321fedcba0987654321fedcba09"
    events = [
        TimelineLabelEvent(
            kind="labeled",
            id="ev-lbl",
            actor="alice",
            created_at="2026-12-24T10:00:00Z",
            label=PullLabel(name="bug", color="d73a4a", description="Broken"),
        ),
        TimelineAssignEvent(
            kind="assigned",
            id="ev-asg",
            actor="alice",
            created_at="2026-12-24T10:01:00Z",
            assignee="bob",
        ),
        TimelineMilestoneEvent(
            kind="milestoned",
            id="ev-ms",
            actor="alice",
            created_at="2026-12-24T10:02:00Z",
            milestone_title="v1.0",
        ),
        TimelineRenameEvent(
            id="ev-ren",
            actor="alice",
            created_at="2026-12-24T10:03:00Z",
            previous_title="Draft title",
            current_title="Final title",
        ),
        TimelineLifecycleEvent(
            kind="closed",
            id="ev-close-commit",
            actor="alice",
            created_at="2026-12-24T10:04:00Z",
            state_reason="duplicate",
            commit_oid=commit_oid,
        ),
        TimelineLifecycleEvent(
            kind="closed",
            id="ev-close-pr",
            actor="alice",
            created_at="2026-12-24T10:05:00Z",
            state_reason="completed",
            closer_number=99,
            closer_title="Resolve root cause",
            closer_repository="octo/demo",
            closer_url="https://github.com/octo/demo/pull/99",
        ),
        TimelineLifecycleEvent(
            kind="closed",
            id="ev-closed-xrepo",
            actor="alice",
            created_at="2026-12-24T10:05:30Z",
            state_reason="completed",
            closer_number=55,
            closer_title="Upstream fix",
            closer_repository="other/repo",
            closer_url="https://github.com/other/repo/pull/55",
        ),
        TimelineLifecycleEvent(
            kind="merged",
            id="ev-merged",
            actor="maintainer",
            created_at="2026-12-24T10:06:00Z",
            commit_oid=merge_oid,
            merge_ref_name="main",
        ),
        TimelineRefEvent(
            kind="base_ref_changed",
            id="ev-base",
            actor="alice",
            created_at="2026-12-24T10:07:00Z",
            previous_ref_name="release/1.0",
            current_ref_name="main",
        ),
        TimelineReviewRequestEvent(
            kind="review_requested",
            id="ev-rev-user",
            actor="alice",
            created_at="2026-12-24T10:08:00Z",
            requested_reviewer="carol",
        ),
        TimelineReviewRequestEvent(
            kind="review_request_removed",
            id="ev-rev-team",
            actor="alice",
            created_at="2026-12-24T10:09:00Z",
            requested_team="platform-reviewers",
        ),
        TimelineCrossRefEvent(
            kind="cross_referenced",
            id="ev-xref",
            actor="bob",
            created_at="2026-12-24T10:10:00Z",
            source_kind="issue",
            source_number=55,
            source_title="Skipped idea",
            source_state="closed",
            source_state_reason="not_planned",
            source_repository="octo/demo",
            source_url="https://github.com/octo/demo/issues/55",
        ),
        TimelineCrossRefEvent(
            kind="connected",
            id="ev-conn",
            actor="bob",
            created_at="2026-12-24T10:11:00Z",
            source_kind="issue",
            source_number=77,
            source_title="Dup linked issue",
            source_state="closed",
            source_state_reason="duplicate",
            source_repository="other/repo",
            source_url="https://github.com/other/repo/issues/77",
        ),
        TimelineCrossRefEvent(
            kind="disconnected",
            id="ev-disc",
            actor="bob",
            created_at="2026-12-24T10:12:00Z",
            source_kind="pull",
            source_number=88,
            source_title="Unlinked change",
            source_state="open",
            source_repository="octo/demo",
            source_url="https://github.com/octo/demo/pull/88",
        ),
        TimelineCommitRefEvent(
            id="ev-cref",
            actor="bob",
            created_at="2026-12-24T10:13:00Z",
            commit_oid=commit_oid,
            commit_message="Mention fix",
            commit_repository="octo/demo",
            commit_url=f"https://github.com/octo/demo/commit/{commit_oid}",
        ),
        TimelineIssueTypeEvent(
            kind="issue_type_added",
            id="ev-type-add",
            actor="alice",
            created_at="2026-12-24T10:14:00Z",
            issue_type_name="Bug",
        ),
        TimelineIssueTypeEvent(
            kind="issue_type_changed",
            id="ev-type-chg",
            actor="alice",
            created_at="2026-12-24T10:15:00Z",
            prev_issue_type_name="Bug",
            issue_type_name="Task",
        ),
        TimelineIssueTypeEvent(
            kind="issue_type_removed",
            id="ev-type-rem",
            actor="alice",
            created_at="2026-12-24T10:16:00Z",
            issue_type_name="Task",
        ),
        TimelineSubIssueEvent(
            kind="sub_issue_added",
            id="ev-sub-add",
            actor="alice",
            created_at="2026-12-24T10:17:00Z",
            subject_number=120,
            subject_title="Child task",
            subject_state="closed",
            subject_state_reason="duplicate",
            subject_url="https://github.com/octo/demo/issues/120",
        ),
        TimelineSubIssueEvent(
            kind="parent_issue_added",
            id="ev-par-add",
            actor="alice",
            created_at="2026-12-24T10:18:00Z",
            subject_number=10,
            subject_title="Parent epic",
            subject_state="open",
            subject_url="https://github.com/other/repo/issues/10",
        ),
    ]
    review_threads = parse_review_threads(
        {
            "nodes": [
                {
                    "isResolved": True,
                    "isOutdated": True,
                    "resolvedBy": {
                        "__typename": "User",
                        "login": "maintainer",
                        "avatar_url": "https://avatars.githubusercontent.com/u/9919?s=40",
                    },
                    "comments": {"nodes": [{"fullDatabaseId": "777"}]},
                }
            ]
        }
    )
    assert isinstance(review_threads[0], ReviewThreadState)
    closing_issues = parse_closing_issues(
        {
            "nodes": [
                {
                    "number": 42,
                    "title": "Closes target",
                    "state": "OPEN",
                    "repository": {"nameWithOwner": "octo/demo"},
                    "url": "https://github.com/octo/demo/issues/42",
                }
            ]
        },
        same_repo="octo/demo",
    )
    comment_meta = {
        "comment:101": CommentEnrichment(
            last_edited_at="2026-12-24T11:00:00Z",
            is_minimized=True,
            minimized_reason="OUTDATED",
        ).model_dump(mode="json"),
        "review:202": CommentEnrichment(
            last_edited_at="2026-12-24T11:05:00Z",
        ).model_dump(mode="json"),
    }
    payload = {
        "revision": revision,
        "sameRepo": "octo/demo",
        "projection": {
            "record_revision": revision,
            "state": "complete",
            "events": [ev.model_dump(mode="json") for ev in events],
            "review_threads": [rt.model_dump(mode="json") for rt in review_threads],
            "closing_issues": [ci.model_dump(mode="json") for ci in closing_issues],
            "comment_meta": comment_meta,
            "description_edited_at": "2026-12-24T09:00:00Z",
            "description_reactions": [
                {"content": "+1", "count": 4},
                {"content": "rocket", "count": 2},
                {"content": "heart", "count": 0},
            ],
        },
        "reviewComments": [
            {
                "id": 777,
                "path": "src/app.py",
                "line": 12,
                "outdated": False,
                "reply": False,
                "at": "2026-12-24T10:00:00Z",
            },
            {
                "id": 778,
                "path": "src/app.py",
                "line": 12,
                "outdated": False,
                "reply": True,
                "inReplyTo": 777,
                "at": "2026-12-24T10:01:00Z",
            },
        ],
    }

    result = subprocess.run(
        ["node", str(SESSION_SCRIPT), "--wire-stdin"],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)

    assert data["eventCount"] == len(events)
    assert data["reviewThreadCount"] == 1
    assert data["closingIssueCount"] == 1
    assert data["commentMetaKeys"] == ["comment:101", "review:202"]
    assert data["descriptionReactions"] == [
        {"content": "+1", "count": 4},
        {"content": "rocket", "count": 2},
    ]
    assert data["threads"] == [
        {
            "rootId": 777,
            "replyCount": 1,
            "resolved": True,
            "resolvedBy": "maintainer",
            "outdated": True,
        }
    ]

    by_kind = data["renderedByKind"]
    assert "closed this as duplicate in 1234567" in by_kind["closed"][0]["text"]
    assert "closed this as completed in Resolve root cause#99" in by_kind["closed"][1]["text"]
    assert by_kind["closed"][1]["links"] == [{"href": "/pull/99", "external": None}]
    assert "closed this as completed in Upstream fix#55other/repo" in by_kind["closed"][2]["text"]
    assert by_kind["closed"][2]["links"] == [
        {"href": "https://github.com/other/repo/pull/55", "external": "true"}
    ]
    assert "merged commit fedcba0 into main" in by_kind["merged"][0]["text"]
    assert "from release/1.0 to main" in by_kind["base_ref_changed"][0]["text"]
    assert "requested a review from carol" in by_kind["review_requested"][0]["text"]
    assert (
        "removed review request for @platform-reviewers"
        in by_kind["review_request_removed"][0]["text"]
    )
    assert by_kind["cross_referenced"][0]["issueStates"] == ["not_planned"]
    assert by_kind["cross_referenced"][0]["links"] == [{"href": "/issue/55", "external": None}]
    assert "linked Dup linked issue#77" in by_kind["connected"][0]["text"]
    assert by_kind["connected"][0]["issueStates"] == ["not_planned"]
    assert by_kind["connected"][0]["links"] == [
        {"href": "https://github.com/other/repo/issues/77", "external": "true"}
    ]
    assert "unlinked Unlinked change#88" in by_kind["disconnected"][0]["text"]
    assert by_kind["disconnected"][0]["links"] == [{"href": "/pull/88", "external": None}]
    assert "set the type to Bug" in by_kind["issue_type_added"][0]["text"]
    assert "changed the type from Bug to Task" in by_kind["issue_type_changed"][0]["text"]
    assert "removed the type Task" in by_kind["issue_type_removed"][0]["text"]
    assert "added sub-issue Child task#120" in by_kind["sub_issue_added"][0]["text"]
    assert by_kind["sub_issue_added"][0]["issueStates"] == ["not_planned"]
    assert by_kind["sub_issue_added"][0]["links"] == [{"href": "/issue/120", "external": None}]
    assert "added parent issue Parent epic#10" in by_kind["parent_issue_added"][0]["text"]
    assert by_kind["parent_issue_added"][0]["links"] == [
        {"href": "https://github.com/other/repo/issues/10", "external": "true"}
    ]
