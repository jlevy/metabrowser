"""Unit tests for canonical object-model primitives (``metabrowser.objects``)."""

from __future__ import annotations

import math
import subprocess
import sys
from datetime import UTC, datetime, timedelta, timezone
from typing import get_args

import pytest
from pydantic import ValidationError

from metabrowser.builtin_plugins.github.pull_change_sums import SHORT, ChangeSums
from metabrowser.diff.format import Totals
from metabrowser.git.wire import GitCommitStats
from metabrowser.objects import (
    CORE_OBJECT_TYPES,
    GITHUB_OBJECT_TYPES,
    OBJECT_TYPES,
    VIEW_SHAPES,
    Actor,
    BranchSide,
    ChangeTotals,
    CollectionRef,
    FolderTotals,
    IssueTypeSummary,
    Label,
    LinkedEntityRef,
    MilestoneSummary,
    ObjectHeader,
    ObjectType,
    ReactionGroup,
    Reference,
    SubIssuesSummary,
    ViewShape,
    collection_envelope,
    derive_issue_display_state,
    derive_pull_request_state,
    format_utc_timestamp,
    parse_utc_timestamp,
)


def test_vocabulary_constants_are_canonical_and_unique() -> None:
    assert len(set(OBJECT_TYPES)) == len(OBJECT_TYPES)
    assert list(OBJECT_TYPES) == [*CORE_OBJECT_TYPES, *GITHUB_OBJECT_TYPES]
    assert get_args(ObjectType.__value__) == OBJECT_TYPES
    assert get_args(ViewShape.__value__) == VIEW_SHAPES
    assert set(VIEW_SHAPES) == {"nav-row", "wide-row", "card", "page"}
    for token in OBJECT_TYPES:
        assert token == token.lower()
        assert "_" not in token


def test_utc_timestamp_round_trip_and_strict_rejection() -> None:
    aware = datetime(2026, 12, 19, 10, 30, 45, 999999, tzinfo=timezone(timedelta(hours=-6)))
    formatted = format_utc_timestamp(aware)
    assert formatted == "2026-12-19T16:30:45Z"
    assert parse_utc_timestamp(formatted) == datetime(2026, 12, 19, 16, 30, 45, tzinfo=UTC)

    # Epoch seconds floor deterministically to UTC-second precision.
    assert format_utc_timestamp(0) == "1970-01-01T00:00:00Z"
    assert format_utc_timestamp(1700000000.999) == "2023-11-14T22:13:20Z"

    # Years < 1000 round-trip with fixed four-digit padding on every platform (no strftime %Y).
    early = datetime(1, 1, 1, 0, 0, 0, tzinfo=UTC)
    assert format_utc_timestamp(early) == "0001-01-01T00:00:00Z"
    assert parse_utc_timestamp("0001-01-01T00:00:00Z") == early
    y999 = datetime(999, 12, 31, 23, 59, 59, tzinfo=UTC)
    assert format_utc_timestamp(y999) == "0999-12-31T23:59:59Z"
    assert parse_utc_timestamp("0999-12-31T23:59:59Z") == y999

    with pytest.raises(ValueError, match="timezone-aware"):
        format_utc_timestamp(datetime(2026, 12, 19, 16, 0, 0))
    with pytest.raises(ValueError, match="finite"):
        format_utc_timestamp(math.nan)
    with pytest.raises(ValueError, match="finite"):
        format_utc_timestamp(math.inf)
    with pytest.raises(ValueError, match="out of range"):
        format_utc_timestamp(1e20)
    with pytest.raises(ValueError, match="out of range"):
        format_utc_timestamp(-1e20)
    with pytest.raises(ValueError, match="out of range"):
        format_utc_timestamp(10**400)
    with pytest.raises(ValueError, match="out of range"):
        format_utc_timestamp(datetime(9999, 12, 31, 23, 0, tzinfo=timezone(timedelta(hours=-5))))
    with pytest.raises(ValueError, match="out of range"):
        format_utc_timestamp(datetime(1, 1, 1, 1, 0, tzinfo=timezone(timedelta(hours=5))))
    with pytest.raises(TypeError, match="bool"):
        format_utc_timestamp(True)

    for bad in (
        "2026-02-30T00:00:00Z",
        "2026-13-01T00:00:00Z",
        "2026-12-19T16:30:45.123Z",
        "2026-12-19T16:30:45+00:00",
        "2026-12-19 16:30:45Z",
        "٢٠٢٦-12-19T16:30:45Z",
        "not-a-timestamp",
    ):
        with pytest.raises(ValueError):
            parse_utc_timestamp(bad)

    # Non-ASCII digits must fail at the UtcTimestamp regex boundary, not only in AfterValidator.
    with pytest.raises(ValidationError) as exc_info:
        ObjectHeader(
            type="file",
            id="a.md",
            href="/view/a.md",
            title="a.md",
            updated_at="٢٠٢٦-12-19T16:30:45Z",
        )
    assert exc_info.value.errors()[0]["type"] == "string_pattern_mismatch"


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"state": "open"}, "open"),
        ({"state": "OPEN"}, "open"),
        ({"state": "open", "draft": True}, "draft"),
        ({"state": "draft"}, "draft"),
        ({"state": "closed"}, "closed"),
        ({"state": "CLOSED"}, "closed"),
        ({"state": "closed", "draft": True}, "closed"),
        ({"state": "closed", "merged_at": ""}, "closed"),
        ({"state": "closed", "merged_at": "   "}, "closed"),
        ({"state": "open", "merged_at": ""}, "open"),
        ({"state": "open", "draft": True, "merged_at": ""}, "draft"),
        ({"state": "closed", "merged": True}, "merged"),
        ({"state": "closed", "merged_at": "2026-12-19T12:00:00Z"}, "merged"),
        ({"state": "open", "draft": True, "merged": True}, "merged"),
        ({"state": "MERGED"}, "merged"),
    ],
)
def test_derive_pull_request_state(kwargs: dict[str, object], expected: str) -> None:
    assert derive_pull_request_state(**kwargs) == expected  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"state": "archived"},
        {"state": ""},
        {"state": "bogus", "merged": True},
        {"state": "bogus", "merged_at": "2026-12-19T12:00:00Z"},
    ],
)
def test_derive_pull_request_state_rejects_unknown(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="unknown pull-request state"):
        derive_pull_request_state(**kwargs)  # type: ignore[arg-type]


def test_reference_and_collection_ref_invariants() -> None:
    root = Reference(type="folder", id="")
    assert root.id == ""
    nested = Reference(
        type="changed-file", id="src/app.py", parent=Reference(type="pull-request", id="42")
    )
    assert nested.parent is not None and nested.parent.id == "42"

    with pytest.raises(ValidationError):
        Reference(type="pull_request", id="42")
    with pytest.raises(ValidationError):
        Reference.model_validate({"type": "file", "id": "a.py", "extra": 1})

    col = CollectionRef(
        name="pulls", params={"state": "open"}, parent=Reference(type="repository", id="root")
    )
    assert col.params == {"state": "open"}
    with pytest.raises(ValidationError, match="after"):
        CollectionRef(name="pulls", params={"state": "open", "after": "cursor-1"})


def test_actor_branch_folder_label_and_header() -> None:
    actor = Actor(
        name="Dependabot",
        login="dependabot[bot]",
        avatar_url="https://avatars.githubusercontent.com/in/29110?v=4",
        is_bot=True,
        contributor_id="gh:dependabot[bot]",
    )
    assert actor.contributor_id == "gh:dependabot[bot]"
    assert Actor(name="Local Dev", contributor_id="git:0123456789abcdef").contributor_id is not None

    with pytest.raises(ValidationError):
        Actor(name="Bad", contributor_id="email:a@b.com")

    side = BranchSide(ref="main", sha="a" * 40, repository="octo/demo")
    assert side.sha == "a" * 40
    with pytest.raises(ValidationError):
        BranchSide(ref="main", sha="not-a-sha")

    totals = FolderTotals(
        files=10, bytes=2048, unignored_files=8, unignored_bytes=1024, complete=True
    )
    assert totals.unignored_files == 8
    with pytest.raises(ValidationError, match="unignored_files"):
        FolderTotals(files=2, bytes=100, unignored_files=3, unignored_bytes=50, complete=True)
    with pytest.raises(ValidationError, match="unignored_bytes"):
        FolderTotals(files=2, bytes=100, unignored_files=2, unignored_bytes=101, complete=True)

    label = Label(name="bug", color="d73a4a", description="Something broken")
    assert label.color == "d73a4a"
    with pytest.raises(ValidationError):
        Label(name="bug", color="#d73a4a")

    header = ObjectHeader(
        type="pull-request",
        id="42",
        href="/pull/42",
        title="Add object primitives",
        updated_at="2026-12-19T12:00:00Z",
        actor=actor,
    )
    assert header.reference() == Reference(type="pull-request", id="42")


def test_change_totals_lossless_projections() -> None:
    sums = ChangeSums(
        files=6,
        additions=42,
        deletions=17,
        exact=True,
        statuses=(("added", 1), ("modified", 2), ("removed", 3)),
        short=False,
    )
    projected_sums = ChangeTotals.from_change_sums(sums)
    assert projected_sums == ChangeTotals(
        files=6,
        additions=42,
        deletions=17,
        exact=True,
        statuses={"added": 1, "modified": 2, "deleted": 3},
        short=False,
    )
    assert ChangeTotals.from_change_sums(SHORT) == ChangeTotals(
        files=None, additions=None, deletions=None, exact=False, statuses=None, short=True
    )

    git_stats: GitCommitStats = {
        "files_changed": 4,
        "files_modified": 2,
        "files_added": 1,
        "files_deleted": 1,
        "additions": 30,
        "deletions": 12,
    }
    assert ChangeTotals.from_git_commit_stats(git_stats) == ChangeTotals(
        files=4,
        additions=30,
        deletions=12,
        exact=True,
        statuses={"added": 1, "modified": 2, "deleted": 1},
        short=False,
    )
    shallow: GitCommitStats = {
        "files_changed": None,
        "files_modified": None,
        "files_added": None,
        "files_deleted": None,
        "additions": None,
        "deletions": None,
    }
    assert ChangeTotals.from_git_commit_stats(shallow) == ChangeTotals(
        files=None, additions=None, deletions=None, exact=False, statuses=None, short=False
    )

    diff_totals = Totals(files=2, additions=None, deletions=None, exact=False)
    assert ChangeTotals.from_diff_totals(diff_totals) == ChangeTotals(
        files=2, additions=None, deletions=None, exact=False, statuses=None, short=False
    )

    with pytest.raises(ValidationError, match="invalid status count"):
        ChangeTotals(statuses={"": 1})
    with pytest.raises(ValidationError, match="invalid status count"):
        ChangeTotals(statuses={"added": -1})


def test_collection_envelope_and_collision_guard() -> None:
    env = collection_envelope(
        rows=[{"type": "pull-request", "id": "1"}],
        next_after="cursor-2",
        complete=False,
        truncated=False,
        generation="gen-1",
        extra={"total": 12},
    )
    assert env == {
        "rows": [{"type": "pull-request", "id": "1"}],
        "next_after": "cursor-2",
        "complete": False,
        "truncated": False,
        "generation": "gen-1",
        "total": 12,
    }
    with pytest.raises(ValueError, match="collide"):
        collection_envelope(
            rows=[],
            next_after=None,
            complete=True,
            truncated=False,
            generation="g",
            extra={"rows": []},
        )
    with pytest.raises(TypeError, match="bool"):
        collection_envelope(
            rows=[],
            next_after=None,
            complete=True,
            truncated=False,
            generation=True,
        )


def test_objects_module_loads_no_schema_libraries() -> None:
    script = (
        "import sys, metabrowser.objects\n"
        "bad = [m for m in ('softschema', 'jsonschema') if m in sys.modules]\n"
        "assert not bad, f'unexpected schema libraries imported: {bad}'\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", script], check=False, capture_output=True, text=True
    )
    assert proc.returncode == 0, proc.stderr


def test_project_pull_list_row_conforms_to_pull_request_summary() -> None:
    from metabrowser.builtin_plugins.github.pull_list import (
        PullListRow,
        PullRequestSummary,
        project_pull_list_row,
    )

    row = PullListRow(
        number=42,
        title="feat: unify object model",
        state="open",
        draft=True,
        merged_at=None,
        author="dependabot[bot]",
        author_avatar_url="https://avatars.githubusercontent.com/in/29110?v=4",
        created_at="2026-12-19T10:00:00Z",
        updated_at="2026-12-19T12:00:00Z",
        closed_at=None,
        base_ref="main",
        head_ref="feat/objects",
        head_repository="octo/fork",
        labels=(Label(name="bug"), Label(name="priority")),
        head_oid="a" * 40,
    )
    projected = project_pull_list_row(row)
    validated = PullRequestSummary.model_validate(projected)
    assert validated.type == "pull-request"
    assert validated.id == "42"
    assert validated.href == "/pull/42"
    assert validated.state == "draft"
    assert validated.actor is not None
    assert validated.actor.is_bot is True
    assert validated.actor.contributor_id == "gh:dependabot[bot]"
    assert validated.head.sha == "a" * 40
    assert validated.head.repository == "octo/fork"
    assert validated.base.ref == "main"
    assert [label.name for label in validated.labels] == ["bug", "priority"]
    assert validated.model_dump(mode="json") == projected

    ghost = PullListRow(
        number=7,
        title="Old merged item",
        state="closed",
        draft=False,
        merged_at="2026-12-18T09:00:00Z",
        author=None,
        author_avatar_url=None,
        created_at="2026-12-17T08:00:00Z",
        updated_at="2026-12-18T09:00:00Z",
        closed_at="2026-12-18T09:00:00Z",
        base_ref="main",
        head_ref="old-branch",
        head_repository=None,
        labels=(),
        head_oid=None,
    )
    ghost_projected = project_pull_list_row(ghost)
    ghost_validated = PullRequestSummary.model_validate(ghost_projected)
    assert ghost_validated.state == "merged"
    assert ghost_validated.actor is None
    assert ghost_validated.model_dump(mode="json") == ghost_projected

    # A13: empty-string label names in cached PullListRow are filtered so PullRequestSummary validates.
    empty_labels_row = PullListRow.model_validate(
        {
            "number": 8,
            "title": "Row with blank label",
            "state": "open",
            "draft": False,
            "merged_at": None,
            "author": "ada",
            "author_avatar_url": None,
            "created_at": "2026-12-17T08:00:00Z",
            "updated_at": "2026-12-18T09:00:00Z",
            "closed_at": None,
            "base_ref": "main",
            "head_ref": "feat/labels",
            "head_repository": None,
            "labels": ("", "bug", ""),
            "head_oid": None,
        }
    )
    empty_labels_projected = project_pull_list_row(empty_labels_row)
    empty_labels_validated = PullRequestSummary.model_validate(empty_labels_projected)
    assert [label.name for label in empty_labels_validated.labels] == ["bug"]
    assert empty_labels_validated.model_dump(mode="json") == empty_labels_projected


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"state": "open"}, "open"),
        ({"state": "OPEN"}, "open"),
        ({"state": "open", "state_reason": "reopened"}, "open"),
        ({"state": "closed"}, "completed"),
        ({"state": "CLOSED", "state_reason": None}, "completed"),
        ({"state": "closed", "state_reason": ""}, "completed"),
        ({"state": "closed", "state_reason": "completed"}, "completed"),
        ({"state": "closed", "state_reason": "COMPLETED"}, "completed"),
        ({"state": "closed", "state_reason": "reopened"}, "completed"),
        ({"state": "closed", "state_reason": "not_planned"}, "not_planned"),
        ({"state": "closed", "state_reason": "NOT_PLANNED"}, "not_planned"),
        ({"state": "closed", "state_reason": "duplicate"}, "not_planned"),
        ({"state": "closed", "state_reason": "DUPLICATE"}, "not_planned"),
    ],
)
def test_derive_issue_display_state(kwargs: dict[str, object], expected: str) -> None:
    assert derive_issue_display_state(**kwargs) == expected  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"state": "merged"},
        {"state": ""},
        {"state": "closed", "state_reason": "wontfix"},
    ],
)
def test_derive_issue_display_state_rejects_unknown(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="unknown issue"):
        derive_issue_display_state(**kwargs)  # type: ignore[arg-type]


def test_github_issue_and_pr_shared_value_primitives() -> None:
    ms = MilestoneSummary(
        number=4,
        title="v1.3",
        state="open",
        due_on="2026-11-01T00:00:00Z",
        open_issues=3,
        closed_issues=7,
    )
    assert ms.number == 4 and ms.state == "open"
    with pytest.raises(ValidationError):
        MilestoneSummary(number=0, title="v1.3", state="open")
    with pytest.raises(ValidationError):
        MilestoneSummary(number=1, title="", state="open")

    issue_type = IssueTypeSummary(name="Task", color="yellow", description="Scoped work")
    assert issue_type.color == "yellow"
    with pytest.raises(ValidationError):
        IssueTypeSummary(name="Task", color="YELLOW")
    with pytest.raises(ValidationError):
        IssueTypeSummary(name="Task", color="#ffee00")

    sub = SubIssuesSummary(total=5, completed=2, percent_completed=40)
    assert sub.percent_completed == 40
    with pytest.raises(ValidationError, match="completed cannot exceed total"):
        SubIssuesSummary(total=2, completed=3, percent_completed=100)
    with pytest.raises(ValidationError):
        SubIssuesSummary(total=2, completed=1, percent_completed=101)

    reaction = ReactionGroup(content="+1", count=4)
    assert reaction.content == "+1"
    with pytest.raises(ValidationError):
        ReactionGroup(content="+1", count=0)
    with pytest.raises(ValidationError):
        ReactionGroup(content="thumbsup", count=1)  # type: ignore[arg-type]

    linked_pr = LinkedEntityRef(
        type="pull-request",
        number=42,
        title="Fix caching",
        state="merged",
        href="/pull/42",
    )
    assert linked_pr.type == "pull-request"
    linked_issue = LinkedEntityRef(
        type="issue",
        number=1008,
        title="Support issues tab",
        state="closed",
        state_reason="completed",
        href="/issue/1008",
        repository="octo/demo",
    )
    assert linked_issue.state_reason == "completed"
    with pytest.raises(ValidationError, match="unknown pull-request state"):
        LinkedEntityRef(type="pull-request", number=1, title="x", state="bogus", href="/pull/1")
    with pytest.raises(ValidationError, match="state_reason applies only to issues"):
        LinkedEntityRef(
            type="pull-request",
            number=1,
            title="x",
            state="closed",
            state_reason="completed",
            href="/pull/1",
        )
    with pytest.raises(ValidationError, match="unknown issue state"):
        LinkedEntityRef(type="issue", number=1, title="x", state="merged", href="/issue/1")
