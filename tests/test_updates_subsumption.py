"""Comprehensive unit and integration tests for R1–R6 subsumption, verb taxonomy,
zero-cost GitHub signal enrichment, ungrouping/provenance, and multi-span pagination."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from metabrowser import paths_safe
from metabrowser.builtin_plugins.github import activity, pull_list, pull_stacks
from metabrowser.builtin_plugins.github.activity import (
    EventItem,
    RepoActivityPayload,
    compute_activity_revision,
    parse_event_items,
    publish_repo_activity,
)
from metabrowser.builtin_plugins.github.issue_catalog import (
    IssueCatalogState,
    publish_issue_page,
)
from metabrowser.builtin_plugins.github.issue_list import IssueListRow
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_record import PullRefreshStamp
from metabrowser.commit_ids import short_commit
from metabrowser.git import repo as git_repo
from metabrowser.git.history import clear_kept_scopes
from metabrowser.git.ref_state import clear_ref_state_cache
from metabrowser.git.route_memo import GIT_ANSWERS
from metabrowser.objects.common import Actor, Reference, format_utc_timestamp
from metabrowser.server import app
from metabrowser.settings import UPDATES_INLINE_ASSOCIATED_MAX
from metabrowser.source import reset_source_session
from metabrowser.updates import routes as updates_routes
from metabrowser.updates.clump import compose_rows, decode_updates_cursor
from metabrowser.updates.models import (
    CANONICAL_UPDATE_KINDS,
    EventRow,
    SourceCoverage,
    UpdateRow,
    UpdatesScope,
    UpdatesWindow,
)
from metabrowser.updates.registry import (
    PullContext,
    UpdateChange,
    UpdateSourceRequest,
    UpdateSourceResult,
    clear_registered_update_sources,
    register_update_source,
)
from metabrowser.updates.sources import CommitsUpdateSource, RefsUpdateSource
from metabrowser.updates.subsumption import (
    BRANCH_CREATE_PAIR_WINDOW_S,
    BRANCH_CREATE_SKEW_S,
    BRANCH_DELETE_EXACT_OID_WINDOW_S,
    BRANCH_DELETE_PAIR_WINDOW_S,
    SQUASH_PAIR_WINDOW_S,
    STACK_LAND_WINDOW_S,
    STACK_OPEN_WINDOW_S,
)
from metabrowser.updates.verbs import CANONICAL_EVENT_VERBS, describe_event_verb, kind_tier
from tests.cache_home_fixture import (  # pyright: ignore[reportPrivateUsage]
    FixtureSource,
    _stage_and_publish_source,
    build_empty_home,
)
from tests.github_pull_fixture import (
    CANONICAL,
    FETCHED_AT,
    READER,
    git_env,
    head_item,
    seed_catalog,
)
from tests.required_tools import needs_git

BASE_TS = 1_735_689_600  # 2025-01-01T00:00:00Z (UTC hour & day aligned)
SOURCE = FixtureSource("https", CANONICAL)
STAMP = FETCHED_AT.isoformat().replace("+00:00", "Z")
GH_NOW_S = int(FETCHED_AT.timestamp()) + 3600


@pytest.fixture(autouse=True)
def clean_state() -> Generator[None, None, None]:
    clear_registered_update_sources()
    GIT_ANSWERS.clear()
    clear_ref_state_cache()
    clear_kept_scopes()
    git_repo.clear_repo_cache()
    reset_source_session()
    activity.forget()
    yield
    clear_registered_update_sources()
    GIT_ANSWERS.clear()
    clear_ref_state_cache()
    clear_kept_scopes()
    git_repo.clear_repo_cache()
    reset_source_session()
    activity.forget()


def _actor(name: str, *, login: str | None = None) -> Actor:
    return Actor(
        name=name,
        login=login,
        avatar_url=None,
        is_bot=False,
        contributor_id=f"gh:{login}" if login else "git:111111111111",
    )


def _oid(seed: int) -> str:
    return f"{seed:040x}"


def _commit(at: int, seed: int, title: str, *, on_default: bool = True) -> UpdateChange:
    oid = _oid(seed)
    return UpdateChange(
        source_id="commits",
        subject=Reference(type="commit", id=oid),
        at=at,
        kind="commit",
        title=title,
        href=f"/commit/{oid}",
        actor=_actor("Alice", login="alice"),
        detail={"short_id": short_commit(oid), "authored_at": format_utc_timestamp(at)},
        tie_key=oid,
        commit_oid=oid,
        on_default_branch=on_default,
    )


def _pr_change(
    at: int,
    number: int,
    kind: str,
    title: str,
    *,
    head_ref: str,
    head_oid: str | None = None,
    merge_oid: str | None = None,
    base_ref: str = "main",
    actor: Actor | None = None,
    created_at: int | None = None,
    closed_at: int | None = None,
    is_fork: bool = False,
    stack_number: int | None = None,
    stack_pulls: tuple[int, ...] = (),
    stack_open: bool | None = None,
    comments_count: int | None = None,
) -> UpdateChange:
    detail: dict[str, Any] = {"number": number, "base_ref": base_ref, "head_ref": head_ref}
    if comments_count is not None:
        detail["comments_count"] = comments_count
    return UpdateChange(
        source_id="pull-requests",
        subject=Reference(type="pull-request", id=str(number)),
        at=at,
        kind=kind,
        title=title,
        href=f"/pull/{number}",
        actor=actor or _actor("Alice", login="alice"),
        detail=detail,
        tie_key=f"pr:{number}:{kind}",
        pull_number=number,
        pull_head_oid=head_oid,
        pull_base_ref=base_ref,
        merge_commit_oid=merge_oid,
        head_ref=head_ref,
        is_fork_head=is_fork,
        pull_created_at=created_at,
        pull_closed_at=closed_at,
        stack_number=stack_number,
        stack_pulls=stack_pulls,
        stack_open=stack_open,
        stack_base_ref=base_ref if stack_number is not None else None,
        comments_count=comments_count,
    )


def _branch_event(
    at: int,
    kind: str,
    branch: str,
    *,
    before_oid: str | None = None,
    after_oid: str | None = None,
    actor: Actor | None = None,
    clumping: bool = False,
    tie_key: str = "",
) -> UpdateChange:
    ref_id = f"refs/heads/{branch}"
    oid = after_oid or before_oid
    href = f"/commit/{oid}" if oid else "/view/"
    return UpdateChange(
        source_id="github-activity",
        subject=Reference(type="ref", id=ref_id),
        at=at,
        kind=kind,
        title=branch,
        update_title=branch if clumping else None,
        href=href,
        update_href=href if clumping else None,
        actor=actor or _actor("Alice", login="alice"),
        clumping=clumping,
        count_key="pushes" if kind == "push" else None,
        member=Reference(type="commit", id=oid) if (clumping and oid) else None,
        detail={
            "ref": ref_id,
            "branch": branch,
            **({"before": before_oid} if before_oid else {}),
            **({"after": after_oid} if after_oid else {}),
        },
        tie_key=tie_key or f"{kind}:{branch}:{at}",
        head_ref=branch,
        before_oid=before_oid,
        after_oid=after_oid,
    )


# ── Single-source verb taxonomy completeness ─────────────────────────────────


def test_verb_table_covers_every_canonical_kind_and_detail_refinements() -> None:
    assert set(CANONICAL_EVENT_VERBS) == CANONICAL_UPDATE_KINDS
    for kind in CANONICAL_UPDATE_KINDS:
        desc = describe_event_verb(kind)
        assert desc.verb
        assert desc.badge
        assert desc.tone in ("neutral", "success", "warning", "danger", "info", "merged")
        assert desc.tier in (1, 2, 3)
        assert kind_tier(kind) == desc.tier

    assert describe_event_verb("release", {"is_prerelease": True}).verb == "published pre-release"
    assert describe_event_verb("release", {"is_prerelease": True}).badge == "Pre-release"
    assert describe_event_verb("opened", {"draft": True}).verb == "opened draft"
    assert describe_event_verb("opened", {"draft": True}).badge == "Draft"
    assert describe_event_verb("opened", {"action": "reopened"}).verb == "reopened"
    assert describe_event_verb("issue-opened", {"action": "reopened"}).verb == "reopened issue"
    assert describe_event_verb("issue-closed", {"state_reason": "completed"}).badge == "Completed"
    assert (
        describe_event_verb("issue-closed", {"state_reason": "not_planned"}).badge == "Not planned"
    )
    assert describe_event_verb("issue-closed", {"state_reason": "not_planned"}).tone == "neutral"
    assert describe_event_verb("commit", {"is_merge": True}).verb == "merged commit"
    custom = describe_event_verb("deploy-finished")
    assert custom.verb == "deploy finished"
    assert custom.tier == 2


# ── Rule R1: Release subsumes Tag ────────────────────────────────────────────


def test_r1_non_draft_release_subsumes_deduped_tag_and_preserves_commit_sha() -> None:
    tag_oid = _oid(10)
    local_tag = UpdateChange(
        source_id="refs",
        subject=Reference(type="ref", id="refs/tags/v0.20.0"),
        at=BASE_TS + 100,
        kind="tag-created",
        title="v0.20.0",
        href=f"/commit/{tag_oid}",
        actor=None,
        detail={
            "ref": "refs/tags/v0.20.0",
            "tag_name": "v0.20.0",
            "oid": tag_oid,
            "short_id": short_commit(tag_oid),
        },
        tag_name="v0.20.0",
    )
    gh_tag = UpdateChange(
        source_id="github-activity",
        subject=Reference(type="ref", id="refs/tags/v0.20.0"),
        at=BASE_TS + 102,
        kind="tag-created",
        title="v0.20.0",
        href="/view/",
        actor=_actor("Alice", login="alice"),
        detail={"ref": "refs/tags/v0.20.0", "tag_name": "v0.20.0"},
        tag_name="v0.20.0",
    )
    release = UpdateChange(
        source_id="github-activity",
        subject=Reference(type="release", id="RE_1"),
        at=BASE_TS + 105,
        kind="release",
        title="v0.20.0",
        href="https://github.com/octo/demo/releases/tag/v0.20.0",
        actor=_actor("Alice", login="alice"),
        detail={"tag_name": "v0.20.0", "is_prerelease": False},
        tag_name="v0.20.0",
    )
    standalone_tag = UpdateChange(
        source_id="refs",
        subject=Reference(type="ref", id="refs/tags/v0.20.0-rc1"),
        at=BASE_TS + 50,
        kind="tag-created",
        title="v0.20.0-rc1",
        href=f"/commit/{_oid(11)}",
        detail={"ref": "refs/tags/v0.20.0-rc1", "tag_name": "v0.20.0-rc1", "oid": _oid(11)},
        tag_name="v0.20.0-rc1",
    )
    draft_release = UpdateChange(
        source_id="github-activity",
        subject=Reference(type="release", id="RE_draft"),
        at=BASE_TS + 60,
        kind="release",
        title="v0.20.0-rc1 draft",
        href="/view/",
        detail={"tag_name": "v0.20.0-rc1"},
        tag_name="v0.20.0-rc1",
        is_draft=True,
    )

    composed = compose_rows(
        [local_tag, gh_tag, release, standalone_tag, draft_release],
        now_s=BASE_TS + 500,
    )

    # Grouped: non-draft release subsumes v0.20.0 tag; draft release leaves rc1 tag primary.
    grouped_kinds = [(r.kind, r.title) for r in composed.rows if isinstance(r, EventRow)]
    assert ("release", "v0.20.0") in grouped_kinds
    assert ("tag-created", "v0.20.0") not in grouped_kinds
    assert ("tag-created", "v0.20.0-rc1") in grouped_kinds

    rel_row = next(
        r for r in composed.rows if isinstance(r, EventRow) and r.id.startswith("release/RE_1/")
    )
    assert rel_row.tier == 1
    assert rel_row.verb == "published release"
    assert rel_row.associated_count == 1
    assert rel_row.associated_truncated is False
    tag_child = rel_row.associated[0]
    assert tag_child.kind == "tag-created"
    assert tag_child.actor is not None and tag_child.actor.login == "alice"
    assert tag_child.detail["oid"] == tag_oid
    assert tag_child.href == f"/commit/{tag_oid}"

    # Raw stream: v0.20.0 tag appears top-level with parent_event pointing to RE_1.
    raw_tag = next(
        r
        for r in composed.raw_rows
        if isinstance(r, EventRow) and r.kind == "tag-created" and r.title == "v0.20.0"
    )
    assert raw_tag.detail["parent_event"] == {
        "type": "event",
        "id": rel_row.id,
        "kind": "release",
        "title": "v0.20.0",
        "href": rel_row.href,
    }


# ── Rules R2, R3, R4: PR lifecycle & reused branch name isolation ────────────


def test_r2_r3_r4_reused_branch_names_never_cross_claim_across_sequential_prs() -> None:
    """Two sequential PRs reusing `fix/cache` within 600s pair strictly 1-to-1."""
    head_1 = _oid(101)
    merge_1 = _oid(102)
    head_2 = _oid(201)
    merge_2 = _oid(202)
    head_3 = _oid(301)

    changes = [
        # Pull 1: branch created -> initial push -> opened -> iterative push -> merged -> commit + deleted
        _branch_event(BASE_TS + 10, "branch-created", "fix/cache", after_oid=head_1),
        _branch_event(
            BASE_TS + 20, "push", "fix/cache", after_oid=head_1, clumping=True, tie_key="p1-init"
        ),
        _pr_change(
            BASE_TS + 30,
            1,
            "opened",
            "First cache fix",
            head_ref="fix/cache",
            head_oid=head_1,
            created_at=BASE_TS + 30,
            closed_at=BASE_TS + 300,
        ),
        # Iterative push 200s after open (> 120s SQUASH_PAIR_WINDOW_S): NOT subsumed by R3, annotated by R5!
        _branch_event(
            BASE_TS + 230, "push", "fix/cache", after_oid=head_1, clumping=True, tie_key="p1-iter"
        ),
        _commit(BASE_TS + 298, 102, "First cache fix (#1)"),
        _pr_change(
            BASE_TS + 300,
            1,
            "merged",
            "First cache fix",
            head_ref="fix/cache",
            head_oid=head_1,
            merge_oid=merge_1,
            created_at=BASE_TS + 30,
            closed_at=BASE_TS + 300,
        ),
        _branch_event(BASE_TS + 305, "branch-deleted", "fix/cache", before_oid=head_1),
        # Pull 2 reuses exact same branch name `fix/cache` 50s later!
        _branch_event(BASE_TS + 350, "branch-created", "fix/cache", after_oid=head_2),
        _pr_change(
            BASE_TS + 360,
            2,
            "opened",
            "Second cache fix",
            head_ref="fix/cache",
            head_oid=head_2,
            created_at=BASE_TS + 360,
            closed_at=BASE_TS + 420,
        ),
        _commit(BASE_TS + 419, 202, "Second cache fix (#2)"),
        _pr_change(
            BASE_TS + 420,
            2,
            "merged",
            "Second cache fix",
            head_ref="fix/cache",
            head_oid=head_2,
            merge_oid=merge_2,
            created_at=BASE_TS + 360,
            closed_at=BASE_TS + 420,
        ),
        _branch_event(BASE_TS + 425, "branch-deleted", "fix/cache", before_oid=head_2),
        # Pull 3 reuses `fix/cache` again, then closes unmerged -> R4 claims its branch-deleted!
        _pr_change(
            BASE_TS + 500,
            3,
            "opened",
            "Abandoned cache experiment",
            head_ref="fix/cache",
            head_oid=head_3,
            created_at=BASE_TS + 500,
            closed_at=BASE_TS + 560,
        ),
        _pr_change(
            BASE_TS + 560,
            3,
            "closed",
            "Abandoned cache experiment",
            head_ref="fix/cache",
            head_oid=head_3,
            created_at=BASE_TS + 500,
            closed_at=BASE_TS + 560,
        ),
        _branch_event(BASE_TS + 580, "branch-deleted", "fix/cache", before_oid=head_3),
    ]

    composed = compose_rows(changes, now_s=BASE_TS + 1000, default_branch="main")

    # Top-level grouped rows: 6 PR events + 1 iterative R5 push UpdateRow (zero orphaned branches/commits!).
    assert len(composed.rows) == 7
    by_pr_kind = {
        (r.subject.id, r.kind): r
        for r in composed.rows
        if isinstance(r, EventRow) and r.subject.type == "pull-request"
    }

    # Pull 1 opened claimed bc(t=10) + initial push(t=20).
    pull1_open = by_pr_kind[("1", "opened")]
    assert [a.kind for a in pull1_open.associated] == ["branch-created", "push"]
    assert pull1_open.associated[0].detail["after"] == head_1

    # Pull 1 merged claimed commit(merge_1) + bd(t=305, head_1).
    pull1_merge = by_pr_kind[("1", "merged")]
    assert [a.kind for a in pull1_merge.associated] == ["commit", "branch-deleted"]
    assert pull1_merge.associated[0].subject.id == merge_1
    assert pull1_merge.associated[1].detail["before"] == head_1

    # Pull 2 opened claimed bc(t=350, head_2) — NOT bc(t=10)!
    pull2_open = by_pr_kind[("2", "opened")]
    assert [a.kind for a in pull2_open.associated] == ["branch-created"]
    assert pull2_open.associated[0].detail["after"] == head_2

    # Pull 2 merged claimed commit(merge_2) + bd(t=425, head_2).
    pull2_merge = by_pr_kind[("2", "merged")]
    assert [a.kind for a in pull2_merge.associated] == ["commit", "branch-deleted"]
    assert pull2_merge.associated[0].subject.id == merge_2
    assert pull2_merge.associated[1].detail["before"] == head_2

    # Pull 3 closed (unmerged) claimed bd(t=580, head_3) via R4!
    pull3_close = by_pr_kind[("3", "closed")]
    assert [a.kind for a in pull3_close.associated] == ["branch-deleted"]
    assert pull3_close.associated[0].detail["before"] == head_3

    # Iterative push at t=230 stayed visible as UpdateRow annotated with pull 1 via R5!
    push_rows = [r for r in composed.rows if isinstance(r, UpdateRow)]
    assert len(push_rows) == 1
    assert push_rows[0].detail == {"pull_number": 1, "pull_title": "First cache fix"}


def test_r2_exact_oid_branch_delete_matches_up_to_24h_while_window_caps_at_600s() -> None:
    head_exact = _oid(401)
    changes = [
        _pr_change(
            BASE_TS,
            10,
            "merged",
            "Exact OID PR",
            head_ref="feat/exact",
            head_oid=head_exact,
        ),
        # Deleted 12 hours later, exact OID match -> claimed!
        _branch_event(
            BASE_TS + 12 * 3600,
            "branch-deleted",
            "feat/exact",
            before_oid=head_exact,
        ),
        _pr_change(
            BASE_TS,
            11,
            "merged",
            "Late delete PR",
            head_ref="feat/late",
            head_oid=_oid(402),
        ),
        # Deleted 601s later with different OID -> NOT claimed!
        _branch_event(
            BASE_TS + BRANCH_DELETE_PAIR_WINDOW_S + 1,
            "branch-deleted",
            "feat/late",
            before_oid=_oid(999),
        ),
    ]
    composed = compose_rows(
        changes, now_s=BASE_TS + BRANCH_DELETE_EXACT_OID_WINDOW_S, default_branch="main"
    )
    by_kind_title = {(r.kind, r.title): r for r in composed.rows if isinstance(r, EventRow)}
    assert by_kind_title[("merged", "Exact OID PR")].associated_count == 1
    assert ("branch-deleted", "feat/exact") not in by_kind_title
    assert by_kind_title[("merged", "Late delete PR")].associated_count == 0
    assert ("branch-deleted", "feat/late") in by_kind_title


def test_r3_branch_created_respects_actor_preference_skew_and_window_bounds() -> None:
    alice = _actor("Alice", login="alice")
    bob = _actor("Bob", login="bob")
    changes = [
        # Skew: opened 60s BEFORE branch-created (within BRANCH_CREATE_SKEW_S=120s) -> claimed!
        _pr_change(BASE_TS + 100, 20, "opened", "Skew PR", head_ref="feat/skew", actor=alice),
        _branch_event(
            BASE_TS + 100 + BRANCH_CREATE_SKEW_S, "branch-created", "feat/skew", actor=alice
        ),
        # Too old: created > 24h before open -> NOT claimed!
        _branch_event(BASE_TS, "branch-created", "feat/ancient", actor=bob),
        _pr_change(
            BASE_TS + BRANCH_CREATE_PAIR_WINDOW_S + 1,
            21,
            "opened",
            "Ancient branch PR",
            head_ref="feat/ancient",
            actor=bob,
        ),
    ]
    composed = compose_rows(changes, now_s=BASE_TS + BRANCH_CREATE_PAIR_WINDOW_S + 100)
    by_title = {(r.kind, r.title): r for r in composed.rows if isinstance(r, EventRow)}
    assert by_title[("opened", "Skew PR")].associated_count == 1
    assert ("branch-created", "feat/skew") not in by_title
    assert by_title[("opened", "Ancient branch PR")].associated_count == 0
    assert ("branch-created", "feat/ancient") in by_title


# ── Rule R5: Open-PR push/force-push context & immediate force-push attach ───


def test_r5_open_pr_context_from_pull_contexts_and_immediate_force_push_attach() -> None:
    # Pull request 50 opened 10 days ago (outside window -> supplied via PullContext only).
    ctx_50 = PullContext(
        number=50,
        title="Long-running refactor",
        head_ref="feat/refactor",
        created_at=BASE_TS - 10 * 86_400,
        ended_at=None,
    )
    changes = [
        # Iterative push and standalone force-push on long-running open pull 50 -> annotated!
        _branch_event(BASE_TS + 100, "push", "feat/refactor", after_oid=_oid(501), clumping=True),
        _branch_event(BASE_TS + 500, "force-push", "feat/refactor", after_oid=_oid(502)),
        # Immediate force-push within 120s of pull 51 merge -> attached to pull 51 merged!
        _branch_event(BASE_TS + 800, "force-push", "feat/rebase", after_oid=_oid(510)),
        _pr_change(
            BASE_TS + 800 + SQUASH_PAIR_WINDOW_S,
            51,
            "merged",
            "Rebased pull",
            head_ref="feat/rebase",
            head_oid=_oid(510),
        ),
        # Push to default branch `main` must NEVER be annotated by a fork pull with head_ref="main"!
        _pr_change(
            BASE_TS + 50,
            52,
            "opened",
            "Fork pull from main",
            head_ref="main",
            is_fork=True,
        ),
        _branch_event(BASE_TS + 200, "push", "main", after_oid=_oid(520), clumping=True),
    ]

    composed = compose_rows(
        changes,
        now_s=BASE_TS + 2000,
        default_branch="main",
        pull_contexts=(ctx_50,),
    )

    push_refactor = next(
        r for r in composed.rows if isinstance(r, UpdateRow) and r.title == "feat/refactor"
    )
    assert push_refactor.detail == {"pull_number": 50, "pull_title": "Long-running refactor"}

    fp_refactor = next(
        r
        for r in composed.rows
        if isinstance(r, EventRow) and r.kind == "force-push" and r.title == "feat/refactor"
    )
    assert fp_refactor.detail["pull_number"] == 50
    assert fp_refactor.detail["pull_title"] == "Long-running refactor"

    pull_51 = next(r for r in composed.rows if isinstance(r, EventRow) and r.subject.id == "51")
    assert [a.kind for a in pull_51.associated] == ["force-push"]
    assert pull_51.associated[0].detail["pull_number"] == 51

    push_main = next(r for r in composed.rows if isinstance(r, UpdateRow) and r.title == "main")
    assert push_main.detail == {}


# ── Rule R6: 5-PR stack landing vs 1-PR partial stack vs stack opened ────────


def test_r6_five_pr_stack_landing_truncates_inline_and_resolves_full_associated() -> None:
    stack_pulls = (40, 41, 42, 43, 44)
    changes: list[UpdateChange] = []
    for idx, pnum in enumerate(stack_pulls):
        h_oid = _oid(1000 + pnum)
        m_oid = _oid(2000 + pnum)
        t_merge = BASE_TS + idx * 60
        changes.append(_commit(t_merge - 1, 2000 + pnum, f"Layer {idx + 1} (#{pnum})"))
        changes.append(
            _pr_change(
                t_merge,
                pnum,
                "merged",
                f"Layer {idx + 1}",
                head_ref=f"stack/layer-{idx + 1}",
                head_oid=h_oid,
                merge_oid=m_oid,
                stack_number=12,
                stack_pulls=stack_pulls,
                stack_open=False,
                comments_count=idx + 1,
            )
        )
        changes.append(
            _branch_event(t_merge + 5, "branch-deleted", f"stack/layer-{idx + 1}", before_oid=h_oid)
        )

    # Also add a separate stack #13 where only ONE PR merged alone -> MUST NOT synthesize stack!
    changes.append(
        _pr_change(
            BASE_TS + 5000,
            71,
            "merged",
            "Partial stack layer",
            head_ref="stack/solo-1",
            stack_number=13,
            stack_pulls=(70, 71, 72),
            stack_open=True,
        )
    )

    composed = compose_rows(changes, now_s=BASE_TS + 6000, default_branch="main")

    assert len(composed.rows) == 2
    stack_row = next(
        r for r in composed.rows if isinstance(r, EventRow) and r.kind == "stack-merged"
    )
    assert stack_row.tier == 1
    assert stack_row.verb == "landed stack"
    assert stack_row.subject == Reference(type="pull-stack", id="12")
    assert stack_row.href == "/stack/12"
    assert stack_row.detail["stack_number"] == 12
    assert stack_row.detail["base_ref"] == "main"
    assert stack_row.detail["pr_count"] == 5
    assert stack_row.detail["pr_numbers"] == [40, 41, 42, 43, 44]
    assert stack_row.detail["complete_stack"] is True
    assert stack_row.detail["comments_count"] == 15

    # 5 PRs + 5 merge commits + 5 deleted branches = 15 associated events!
    assert stack_row.associated_count == 15
    assert len(stack_row.associated) == UPDATES_INLINE_ASSOCIATED_MAX == 12
    assert stack_row.associated_truncated is True
    # First 5 inline associated events are the 5 member PRs in bottom-to-top order!
    assert [a.subject.id for a in stack_row.associated[:5]] == ["40", "41", "42", "43", "44"]
    assert all(a.kind == "merged" for a in stack_row.associated[:5])

    full_assoc = composed.associated_events[stack_row.id]
    assert len(full_assoc) == 15
    assert [a.kind for a in full_assoc] == (
        ["merged"] * 5 + ["commit"] * 5 + ["branch-deleted"] * 5
    )

    # Single-PR stack #13 kept its individual PR row annotated with stack_number & stack_position!
    solo_pr = next(r for r in composed.rows if isinstance(r, EventRow) and r.subject.id == "71")
    assert solo_pr.kind == "merged"
    assert solo_pr.detail["stack_number"] == 13
    assert solo_pr.detail["stack_position"] == 2
    assert solo_pr.detail["stack_size"] == 3

    # Raw stream exposes all 16 underlying events with parent_event provenance links!
    assert len(composed.raw_rows) == 16
    raw_pr40 = next(
        r
        for r in composed.raw_rows
        if isinstance(r, EventRow) and r.subject == Reference(type="pull-request", id="40")
    )
    assert raw_pr40.detail["parent_event"]["kind"] == "stack-merged"
    assert raw_pr40.detail["parent_event"]["href"] == "/stack/12"


def test_r6_closed_stack_same_utc_day_and_stack_opened_clustering() -> None:
    pulls = (80, 81)
    # Closed stack whose 2 PRs merged 4 hours apart (> STACK_LAND_WINDOW_S) on the SAME UTC day!
    changes = [
        _pr_change(
            BASE_TS + 100,
            80,
            "opened",
            "Stack open 1",
            head_ref="st/1",
            stack_number=20,
            stack_pulls=pulls,
            stack_open=False,
        ),
        _branch_event(BASE_TS + 90, "branch-created", "st/1"),
        _pr_change(
            BASE_TS + 100 + STACK_OPEN_WINDOW_S,
            81,
            "opened",
            "Stack open 2",
            head_ref="st/2",
            stack_number=20,
            stack_pulls=pulls,
            stack_open=False,
        ),
        _branch_event(BASE_TS + 95, "branch-created", "st/2"),
        _pr_change(
            BASE_TS + 3_600,
            80,
            "merged",
            "Stack open 1",
            head_ref="st/1",
            stack_number=20,
            stack_pulls=pulls,
            stack_open=False,
        ),
        _pr_change(
            BASE_TS + 3_600 + STACK_LAND_WINDOW_S + 10_000,
            81,
            "merged",
            "Stack open 2",
            head_ref="st/2",
            stack_number=20,
            stack_pulls=pulls,
            stack_open=False,
        ),
    ]

    composed = compose_rows(changes, now_s=BASE_TS + 50_000, default_branch="main")

    kinds = [r.kind for r in composed.rows if isinstance(r, EventRow)]
    assert kinds == ["stack-merged", "stack-opened"]
    merged_stack = composed.rows[0]
    opened_stack = composed.rows[1]
    assert isinstance(merged_stack, EventRow) and isinstance(opened_stack, EventRow)
    assert merged_stack.detail["complete_stack"] is True
    assert [a.kind for a in opened_stack.associated] == [
        "opened",
        "opened",
        "branch-created",
        "branch-created",
    ]


# ── Route integration: grouped=0, lower-level kinds, /api/updates/item ──────


def test_route_grouped_zero_lower_level_kinds_and_event_item_resolution(tmp_path: Path) -> None:
    folder = tmp_path / "plain"
    folder.mkdir()
    paths_safe._set_root_dir(folder)

    stack_pulls = (1, 2, 3, 4, 5)

    class _StackSource:
        @property
        def id(self) -> str:
            return "synthetic-stack"

        @property
        def kinds(self) -> frozenset[str]:
            return frozenset(
                {"stack-merged", "merged", "commit", "branch-deleted", "release", "tag-created"}
            )

        async def read(self, query: UpdateSourceRequest) -> UpdateSourceResult:
            del query
            items: list[UpdateChange] = []
            for idx, pnum in enumerate(stack_pulls):
                h_oid = _oid(500 + pnum)
                m_oid = _oid(600 + pnum)
                ts = BASE_TS - 1000 + idx * 30
                items.append(_commit(ts - 1, 600 + pnum, f"PR {pnum} (#{pnum})"))
                items.append(
                    _pr_change(
                        ts,
                        pnum,
                        "merged",
                        f"PR {pnum}",
                        head_ref=f"st/p{pnum}",
                        head_oid=h_oid,
                        merge_oid=m_oid,
                        stack_number=9,
                        stack_pulls=stack_pulls,
                        stack_open=False,
                    )
                )
                items.append(
                    _branch_event(ts + 5, "branch-deleted", f"st/p{pnum}", before_oid=h_oid)
                )
            return UpdateSourceResult(
                coverage=SourceCoverage(id=self.id, state="ready"),
                changes=tuple(items),
                token="stack-v1",
            )

    register_update_source(_StackSource())
    client = TestClient(app)

    # 1. Default grouped=1 collapses 15 events into 1 stack-merged row (inline 12, truncated=True).
    res_grouped = client.get("/api/updates", params={"now": str(BASE_TS)})
    assert res_grouped.status_code == 200
    gbody = res_grouped.json()
    assert gbody["grouped"] is True
    assert gbody["anchored_now"] == BASE_TS
    assert gbody["counts_by_kind"] == {"stack-merged": 1}
    assert gbody["raw_counts_by_kind"] == {"branch-deleted": 5, "commit": 5, "merged": 5}
    assert len(gbody["rows"]) == 1
    stack_item = gbody["rows"][0]
    assert stack_item["associated_count"] == 15
    assert len(stack_item["associated"]) == 12
    assert stack_item["associated_truncated"] is True

    # 2. /api/updates/item?type=event resolves ALL 15 associated_events!
    item_res = client.get(
        "/api/updates/item",
        params={"type": "event", "id": stack_item["id"], "now": str(BASE_TS)},
    )
    assert item_res.status_code == 200
    ibody = item_res.json()
    assert ibody["item"] == stack_item
    assert len(ibody["associated_events"]) == 15

    # 3. grouped=0 returns all 15 raw events with detail.parent_event links.
    res_raw = client.get("/api/updates", params={"grouped": "0", "now": str(BASE_TS)})
    assert res_raw.status_code == 200
    rbody = res_raw.json()
    assert rbody["grouped"] is False
    assert len(rbody["rows"]) == 15
    assert rbody["counts_by_kind"] == {"branch-deleted": 5, "commit": 5, "merged": 5}
    assert rbody["raw_counts_by_kind"] == rbody["counts_by_kind"]
    assert all("parent_event" in row["detail"] for row in rbody["rows"])

    # 4. grouped=1 with lower-level kinds=commit lifts subsumption automatically!
    res_commits = client.get(
        "/api/updates", params={"grouped": "1", "kinds": "commit", "now": str(BASE_TS)}
    )
    assert res_commits.status_code == 200
    cbody = res_commits.json()
    assert cbody["grouped"] is False
    assert len(cbody["rows"]) == 5
    assert all(row["kind"] == "commit" and "parent_event" in row["detail"] for row in cbody["rows"])
    # Pre-kind grouped counts_by_kind AND raw_counts_by_kind remain exact!
    assert cbody["counts_by_kind"] == {"stack-merged": 1}
    assert cbody["raw_counts_by_kind"] == {"branch-deleted": 5, "commit": 5, "merged": 5}

    # Subsumed commit ID also resolves cleanly via /api/updates/item!
    commit_id = cbody["rows"][0]["id"]
    c_item = client.get(
        "/api/updates/item", params={"type": "event", "id": commit_id, "now": str(BASE_TS)}
    )
    assert c_item.status_code == 200
    assert c_item.json()["item"]["id"] == commit_id


# ── Zero-cost GitHub signal enrichment (review comments, ready, closer, stacks) ─


@needs_git
def test_github_signal_enrichment_review_comments_ready_closer_and_stacks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    env = git_env(checkout)

    def _git(*args: str, when: str = "2026-09-16T10:00:00Z") -> str:
        run_env = {
            **env,
            "GIT_AUTHOR_NAME": "Alice",
            "GIT_AUTHOR_EMAIL": "alice@example.com",
            "GIT_COMMITTER_NAME": "Alice",
            "GIT_COMMITTER_EMAIL": "alice@example.com",
            "GIT_AUTHOR_DATE": when,
            "GIT_COMMITTER_DATE": when,
        }
        return subprocess.run(
            ["git", "-C", str(checkout), *args],
            check=True,
            capture_output=True,
            text=True,
            env=run_env,
        ).stdout.strip()

    _git("init", "-q", "--initial-branch=main", ".")
    _git("remote", "add", "origin", CANONICAL + ".git")
    (checkout / "a.txt").write_text("one\n", encoding="utf-8")
    _git("add", "a.txt")
    _git("commit", "-qm", "Stack layer 1 (#41)", when="2026-09-16T12:00:00Z")
    c1 = _git("rev-parse", "HEAD")
    (checkout / "b.txt").write_text("two\n", encoding="utf-8")
    _git("add", "b.txt")
    _git("commit", "-qm", "Stack layer 2 (#42)", when="2026-09-16T12:05:00Z")
    c2 = _git("rev-parse", "HEAD")

    home = tmp_path / "home"
    build_empty_home(home)
    _stage_and_publish_source(home, SOURCE, opened=False)
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)

    repo = ListedRepository(home, SOURCE.slug, "octo", "demo")
    reader = f"gh:{READER}"

    # 1. Seed 2 merged pulls in a cached NativeStack #7, with comments_count!
    pull_41 = head_item(41, "stack/s1", "Stack layer 1", state="closed", merged=True)
    pull_41["created_at"] = "2026-09-15T10:00:00Z"
    pull_41["updated_at"] = "2026-09-16T12:00:00Z"
    pull_41["merged_at"] = "2026-09-16T12:00:00Z"
    pull_41["closed_at"] = "2026-09-16T12:00:00Z"
    pull_41["comments"] = 3
    pull_41["base"] = {"ref": "main"}

    pull_42 = head_item(42, "stack/s2", "Stack layer 2", state="closed", merged=True)
    pull_42["created_at"] = "2026-09-15T10:02:00Z"
    pull_42["updated_at"] = "2026-09-16T12:05:00Z"
    pull_42["merged_at"] = "2026-09-16T12:05:00Z"
    pull_42["closed_at"] = "2026-09-16T12:05:00Z"
    pull_42["comments"] = 4
    pull_42["base"] = {"ref": "main"}

    seed_catalog(repo, [pull_41, pull_42], reader=READER)

    # Seed cached NativeStack #7 offline.
    stack_snap = pull_stacks.StackSnapshot(
        source=repo.source,
        reader=reader,
        fetched_at=STAMP,
        complete=True,
        pages=(
            pull_stacks.StackPage(
                etag='W/"st-7"',
                has_next=False,
                stacks=(
                    pull_stacks.NativeStack(number=7, base_ref="main", open=False, pulls=(41, 42)),
                ),
            ),
        ),
    )
    assert pull_stacks.publish_stacks(
        repo, None, stack_snap, PullRefreshStamp(outcome="succeeded", at=STAMP, reader=reader)
    )

    # 2. Seed cached Issues catalog with a recent closed issue (#99) and an older closed issue (#98).
    issue_99 = IssueListRow(
        number=99,
        title="Recent closed issue",
        state="closed",
        state_reason="completed",
        author="octocat",
        created_at="2026-09-15T09:00:00Z",
        updated_at="2026-09-16T14:00:00Z",
        closed_at="2026-09-16T14:00:00Z",
        comments_count=5,
    )
    issue_98 = IssueListRow(
        number=98,
        title="Historical closed issue",
        state="closed",
        state_reason="not_planned",
        author="octocat",
        created_at="2026-09-10T09:00:00Z",
        updated_at="2026-09-11T14:00:00Z",
        closed_at="2026-09-11T14:00:00Z",
        comments_count=1,
    )
    issue_cp = IssueCatalogState(
        source=repo.source,
        repository_id="R_demo",
        reader=reader,
        epoch="ep-issues",
        revision=1,
        fetched_at=STAMP,
        count_at=STAMP,
        totals={"all": 2, "open": 0, "closed": 2},
        cached={"all": 2, "open": 0, "closed": 2},
        done={"all": True, "open": True, "closed": True},
        has_issues_enabled=True,
    )
    assert publish_issue_page(repo, None, issue_cp, (issue_99, issue_98))

    # 3. Parse & publish GitHub /events containing PullRequestReviewCommentEvent,
    #    PullRequestEvent(ready_for_review), and IssuesEvent(closed) for #99!
    raw_events: list[object] = [
        {
            "id": "ev-rc-1",
            "type": "PullRequestReviewCommentEvent",
            "created_at": "2026-09-16T15:00:00Z",
            "actor": {"login": "reviewer", "type": "User"},
            "payload": {
                "action": "created",
                "pull_request": {
                    "number": 42,
                    "title": "Stack layer 2",
                    "html_url": f"{CANONICAL}/pull/42",
                },
                "comment": {
                    "id": 9001,
                    "path": "src/app.py",
                    "html_url": f"{CANONICAL}/pull/42#discussion_r9001",
                },
            },
        },
        {
            "id": "ev-rc-2",
            "type": "PullRequestReviewCommentEvent",
            "created_at": "2026-09-16T15:04:00Z",
            "actor": {"login": "reviewer", "type": "User"},
            "payload": {
                "action": "created",
                "pull_request": {
                    "number": 42,
                    "title": "Stack layer 2",
                    "html_url": f"{CANONICAL}/pull/42",
                },
                "comment": {
                    "id": 9002,
                    "path": "src/util.py",
                    "html_url": f"{CANONICAL}/pull/42#discussion_r9002",
                },
            },
        },
        {
            "id": "ev-ready-1",
            "type": "PullRequestEvent",
            "created_at": "2026-09-16T11:30:00Z",
            "actor": {"login": "octocat", "type": "User"},
            "payload": {
                "action": "ready_for_review",
                "pull_request": {
                    "number": 42,
                    "title": "Stack layer 2",
                    "html_url": f"{CANONICAL}/pull/42",
                },
            },
        },
        {
            "id": "ev-issue-close-99",
            "type": "IssuesEvent",
            "created_at": "2026-09-16T14:00:05Z",
            "actor": {"login": "closer-dev", "type": "User"},
            "payload": {
                "action": "closed",
                "issue": {
                    "number": 99,
                    "title": "Recent closed issue",
                    "html_url": f"{CANONICAL}/issues/99",
                    "state_reason": "completed",
                },
            },
        },
    ]
    parsed_events = parse_event_items(raw_events)
    assert len(parsed_events) == 4
    rc_item = next(e for e in parsed_events if e.id == "ev-rc-1")
    assert isinstance(rc_item, EventItem)
    assert rc_item.event_type == "PullRequestReviewCommentEvent"
    assert rc_item.path == "src/app.py"
    assert rc_item.is_pull_request is True
    # Existing events without path omit "path" from wire JSON.
    ready_item = next(e for e in parsed_events if e.id == "ev-ready-1")
    assert "path" not in ready_item.model_dump(mode="json")

    payload = RepoActivityPayload(
        fetched_at=STAMP,
        activity_checked_at=STAMP,
        events_checked_at=STAMP,
        events_covers_since="2026-09-16T11:30:00Z",
        events_poll_interval_s=60,
        activity_items=(),
        event_items=parsed_events,
    )
    assert publish_repo_activity(
        repo,
        reader=reader,
        payload=payload,
        revision=compute_activity_revision((), parsed_events),
        activity_etag=None,
        events_etag='W/"ev-sig"',
        stamp=PullRefreshStamp(outcome="succeeded", at=STAMP, reader=reader),
    )

    paths_safe._set_root_dir(checkout)
    with TestClient(app) as client:
        res = client.get(f"/api/updates?window=30d&scope=default&sync=1&now={GH_NOW_S}")
        assert res.status_code == 200
        body = res.json()
        rows = body["rows"]

        # 1. Both inline review comments clumped into one UpdateRow with clean subject title!
        comment_upd = next(r for r in rows if r["type"] == "update" and "comments" in r["counts"])
        assert comment_upd["subject"] == {"type": "pull-request", "id": "42", "parent": None}
        assert comment_upd["title"] == "Stack layer 2"
        assert comment_upd["counts"] == {"comments": 2}

        # 2. ready-for-review emitted even though pulls catalog is ready!
        ready_row = next(
            r for r in rows if r["type"] == "event" and r["kind"] == "ready-for-review"
        )
        assert ready_row["tier"] == 1
        assert ready_row["verb"] == "marked ready for review"
        assert ready_row["title"] == "Stack layer 2"

        # 3. Issue #99 closed carries actual closer actor from IssuesEvent + comments_count!
        i99_closed = next(
            r
            for r in rows
            if r["type"] == "event" and r["kind"] == "issue-closed" and r["subject"]["id"] == "99"
        )
        assert i99_closed["actor"]["login"] == "closer-dev"
        assert i99_closed["verb"] == "completed issue"
        assert i99_closed["detail"]["comments_count"] == 5

        # Historical issue #98 (outside /events) keeps actor=None and comments_count=1.
        i98_closed = next(
            r
            for r in rows
            if r["type"] == "event" and r["kind"] == "issue-closed" and r["subject"]["id"] == "98"
        )
        assert i98_closed["actor"] is None
        assert i98_closed["verb"] == "closed issue (not planned)"
        assert i98_closed["detail"]["comments_count"] == 1

        # 4. Cached NativeStack #7 synthesized stack-merged AND stack-opened!
        stack_merged = next(r for r in rows if r["type"] == "event" and r["kind"] == "stack-merged")
        assert stack_merged["subject"] == {"type": "pull-stack", "id": "7", "parent": None}
        assert stack_merged["detail"]["pr_numbers"] == [41, 42]
        assert stack_merged["associated_count"] == 4  # 2 PRs + 2 paired squash commits (c1, c2)!
        assoc_commit_ids = {
            a["subject"]["id"] for a in stack_merged["associated"] if a["kind"] == "commit"
        }
        assert assoc_commit_ids == {c1, c2}


# ── Snapshot-anchored pagination & v2 multi-span continuation invariance ───────


@needs_git
def test_multi_span_pagination_invariance_and_anchored_now_clock_ticks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Walking all pages at limit=4, limit=10, and limit=50 past commits_cap matches exactly,
    survives simulated UTC minute-boundary clock ticks when `now=anchored_now` is passed,
    and triggers 409 updates_stale immediately when a new commit lands."""
    repo = tmp_path / "many-commits"
    repo.mkdir()
    pinning = (
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_COMMON_DIR",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    )

    def _run_git(*args: str, when: str) -> str:
        env = {k: v for k, v in os.environ.items() if k not in pinning}
        env.update(
            {
                "GIT_AUTHOR_NAME": "Alice",
                "GIT_AUTHOR_EMAIL": "alice@example.com",
                "GIT_COMMITTER_NAME": "Alice",
                "GIT_COMMITTER_EMAIL": "alice@example.com",
                "GIT_AUTHOR_DATE": when,
                "GIT_COMMITTER_DATE": when,
                "GIT_CONFIG_GLOBAL": str(repo / ".gitconfig-absent"),
                "GIT_CONFIG_SYSTEM": str(repo / ".gitconfig-absent"),
            }
        )
        return subprocess.run(
            ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True, env=env
        ).stdout.strip()

    _run_git("init", "-q", "--initial-branch=main", ".", when="2024-12-01T00:00:00Z")

    # Create 25 commits spanning 12+ UTC hours (30 min apart) PLUS a tag in the middle.
    expected_oids: list[str] = []
    for i in range(25):
        ts = BASE_TS - (25 - i) * 1800  # every 30 min ending at BASE_TS - 1800
        when = format_utc_timestamp(ts)
        (repo / "log.txt").write_text(f"step {i}\n", encoding="utf-8")
        _run_git("add", "log.txt", when=when)
        _run_git("commit", "-qm", f"Commit #{i:02d}", when=when)
        expected_oids.append(_run_git("rev-parse", "HEAD", when=when))
    _run_git(
        "tag",
        "-a",
        "v1.0.0",
        "-m",
        "Mid tag",
        expected_oids[12],
        when=format_utc_timestamp(BASE_TS - 13 * 1800 + 60),
    )

    paths_safe._set_root_dir(repo)
    client = TestClient(app)

    # First collect ground truth with uncapped commits_cap=100.
    monkeypatch.setattr(
        updates_routes,
        "core_update_sources",
        lambda: (CommitsUpdateSource(commits_cap=100), RefsUpdateSource()),
    )
    truth_res = client.get("/api/updates", params={"window": "all", "limit": "100"})
    assert truth_res.status_code == 200
    truth_rows = truth_res.json()["rows"]
    assert len(truth_rows) == 26  # 25 commits + 1 tag

    # Now enforce small commits_cap=6 (forces 5+ multi-span continuation walks!) and simulate
    # wall-clock ticking across 6 UTC minute boundaries while client pins `now=<anchored_now>`.
    monkeypatch.setattr(
        updates_routes,
        "core_update_sources",
        lambda: (CommitsUpdateSource(commits_cap=6), RefsUpdateSource()),
    )
    fake_wall = [float(BASE_TS + 15)]
    monkeypatch.setattr(updates_routes.time, "time", lambda: fake_wall[0])

    for page_limit in (4, 10, 50):
        collected: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        seen_span_boundaries: list[int | None] = []

        first_res = client.get("/api/updates", params={"window": "all", "limit": str(page_limit)})
        assert first_res.status_code == 200
        first_body = first_res.json()
        anchored_now = first_body["anchored_now"]
        pinned_gen = first_body["generation"]
        assert isinstance(anchored_now, int) and anchored_now >= BASE_TS

        page_body = first_body
        while True:
            assert page_body["generation"] == pinned_gen
            for row in page_body["rows"]:
                assert row["id"] not in seen_ids, f"duplicate row {row['id']}"
                seen_ids.add(row["id"])
                collected.append(row)
            next_after = page_body["next_after"]
            if next_after is None:
                break
            decoded = decode_updates_cursor(next_after)
            seen_span_boundaries.append(decoded.span_before_s)
            # Advance wall-clock across a minute boundary before every subsequent page!
            fake_wall[0] += 75.0
            nxt = client.get(
                "/api/updates",
                params={
                    "window": "all",
                    "limit": str(page_limit),
                    "now": str(anchored_now),
                    "after": next_after,
                },
            )
            assert nxt.status_code == 200, nxt.text
            page_body = nxt.json()

        assert [r["id"] for r in collected] == [r["id"] for r in truth_rows]
        assert any(sb is not None for sb in seen_span_boundaries)

    # Verify a real commit landing mid-scroll STILL triggers 409 updates_stale on a span cursor!
    p1 = client.get("/api/updates", params={"window": "all", "limit": "50"}).json()
    span_cursor = p1["next_after"]
    assert span_cursor is not None
    assert decode_updates_cursor(span_cursor).span_before_s is not None
    (repo / "extra.txt").write_text("new\n", encoding="utf-8")
    _run_git("add", "extra.txt", when=format_utc_timestamp(BASE_TS - 10))
    _run_git("commit", "-qm", "Late arrival", when=format_utc_timestamp(BASE_TS - 10))
    clear_ref_state_cache()
    git_repo.clear_repo_cache()

    stale = client.get(
        "/api/updates",
        params={
            "window": "all",
            "limit": "50",
            "now": str(p1["anchored_now"]),
            "after": span_cursor,
        },
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "updates_stale"


@needs_git
def test_multi_span_pagination_handles_dense_single_hour_commits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When all `commits_cap` commits fall inside one single UTC hour, dense-hour fallback
    still paginates every commit with zero duplicates and zero skips."""
    repo = tmp_path / "dense-hour"
    repo.mkdir()
    pinning = (
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_COMMON_DIR",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    )

    def _run_git(*args: str, when: str) -> str:
        env = {k: v for k, v in os.environ.items() if k not in pinning}
        env.update(
            {
                "GIT_AUTHOR_NAME": "Alice",
                "GIT_AUTHOR_EMAIL": "alice@example.com",
                "GIT_COMMITTER_NAME": "Alice",
                "GIT_COMMITTER_EMAIL": "alice@example.com",
                "GIT_AUTHOR_DATE": when,
                "GIT_COMMITTER_DATE": when,
                "GIT_CONFIG_GLOBAL": str(repo / ".gitconfig-absent"),
                "GIT_CONFIG_SYSTEM": str(repo / ".gitconfig-absent"),
            }
        )
        return subprocess.run(
            ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True, env=env
        ).stdout.strip()

    _run_git("init", "-q", "--initial-branch=main", ".", when=format_utc_timestamp(BASE_TS))
    for i in range(15):
        when = format_utc_timestamp(BASE_TS + 60 + i * 10)  # all 15 within 00:01..00:03:20Z!
        (repo / "f.txt").write_text(f"{i}\n", encoding="utf-8")
        _run_git("add", "f.txt", when=when)
        _run_git("commit", "-qm", f"Dense {i:02d}", when=when)

    paths_safe._set_root_dir(repo)
    monkeypatch.setattr(
        updates_routes,
        "core_update_sources",
        lambda: (CommitsUpdateSource(commits_cap=5), RefsUpdateSource()),
    )
    client = TestClient(app)

    collected: list[str] = []
    after: str | None = None
    while True:
        params: dict[str, str] = {"window": "all", "limit": "3", "now": str(BASE_TS + 600)}
        if after is not None:
            params["after"] = after
        res = client.get("/api/updates", params=params)
        assert res.status_code == 200, res.text
        body = res.json()
        collected.extend(r["title"] for r in body["rows"])
        after = body["next_after"]
        if after is None:
            break

    assert collected == [f"Dense {i:02d}" for i in range(14, -1, -1)]


def test_r3_reused_branch_never_cross_claims_across_closed_prs() -> None:
    """R3 Part A (skewed branch-created) and Part B (initial push) never steal
    events across a reused branch name separated by an intervening pull request open/close."""
    # Part A: Earlier pull 1 opened at t=1000, closed at t=1020; later pull 2 opened at t=1050;
    # branch-created for pull 2 lands at t=1040 (within skew of pull 1 if unguarded, and before pull 2).
    pr1_open = _pr_change(
        BASE_TS + 1000,
        1,
        "opened",
        "First feature",
        head_ref="feat/reuse",
        created_at=BASE_TS + 1000,
        closed_at=BASE_TS + 1020,
    )
    pr1_close = _pr_change(
        BASE_TS + 1020,
        1,
        "closed",
        "First feature",
        head_ref="feat/reuse",
        created_at=BASE_TS + 1000,
        closed_at=BASE_TS + 1020,
    )
    bc2 = _branch_event(BASE_TS + 1040, "branch-created", "feat/reuse", after_oid=_oid(102))
    pr2_open = _pr_change(
        BASE_TS + 1050,
        2,
        "opened",
        "Second feature",
        head_ref="feat/reuse",
        created_at=BASE_TS + 1050,
    )
    # Part B: Push for closed pull 1 at t=1010 must not be claimed by pull 2 at t=1050.
    push1 = _branch_event(
        BASE_TS + 1010,
        "push",
        "feat/reuse",
        before_oid=_oid(100),
        after_oid=_oid(101),
        clumping=True,
    )
    composed = compose_rows(
        [pr1_open, push1, pr1_close, bc2, pr2_open],
        now_s=BASE_TS + 2000,
        default_branch="main",
    )
    pr1_row = next(
        r
        for r in composed.rows
        if isinstance(r, EventRow) and r.subject.id == "1" and r.kind == "opened"
    )
    pr2_row = next(
        r
        for r in composed.rows
        if isinstance(r, EventRow) and r.subject.id == "2" and r.kind == "opened"
    )
    assert [c.kind for c in pr1_row.associated] == ["push"]
    assert pr1_row.associated[0].detail.get("pull_number") == 1
    assert [c.kind for c in pr2_row.associated] == ["branch-created"]


def test_empty_body_commented_review_dropped_and_deleted_fork_not_same_repo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Empty-body PullRequestReviewEvent(state='commented') wrapper reviews are dropped so
    inline diff comments aren't double-counted, and deleted-fork pull requests
    (`head_repository=None`) are treated as forks (`is_fork_head=True`)."""
    raw_events = [
        {
            "id": "rev-empty",
            "type": "PullRequestReviewEvent",
            "created_at": STAMP,
            "actor": {"login": "bob", "type": "User"},
            "payload": {
                "action": "submitted",
                "review": {"state": "commented", "body": "   ", "html_url": f"{CANONICAL}/pull/5"},
                "pull_request": {
                    "number": 5,
                    "title": "Fix bug",
                    "html_url": f"{CANONICAL}/pull/5",
                },
            },
        },
        {
            "id": "rev-nonempty",
            "type": "PullRequestReviewEvent",
            "created_at": STAMP,
            "actor": {"login": "bob", "type": "User"},
            "payload": {
                "action": "submitted",
                "review": {
                    "state": "commented",
                    "body": "Looks good overall!",
                    "html_url": f"{CANONICAL}/pull/5#pullrequestreview-2",
                },
                "pull_request": {
                    "number": 5,
                    "title": "Fix bug",
                    "html_url": f"{CANONICAL}/pull/5",
                },
            },
        },
        {
            "id": "rev-approved-empty",
            "type": "PullRequestReviewEvent",
            "created_at": STAMP,
            "actor": {"login": "bob", "type": "User"},
            "payload": {
                "action": "submitted",
                "review": {
                    "state": "approved",
                    "body": "",
                    "html_url": f"{CANONICAL}/pull/5#pullrequestreview-3",
                },
                "pull_request": {
                    "number": 5,
                    "title": "Fix bug",
                    "html_url": f"{CANONICAL}/pull/5",
                },
            },
        },
    ]
    parsed = parse_event_items(raw_events)
    assert [ev.id for ev in parsed] == ["rev-nonempty", "rev-approved-empty"]

    # Deleted fork PR (`head_repository=None`) must set is_fork_head=True and skip PullContext.
    home = tmp_path / "cache"
    build_empty_home(home)
    _stage_and_publish_source(home, SOURCE, opened=False)
    repo = ListedRepository(home, SOURCE.slug, "octo", "demo")
    fork_pr = {
        **head_item(55, "main", "External deleted-fork PR", head_repository=None),
        "created_at": STAMP,
        "updated_at": STAMP,
        "user": {"login": "contrib"},
    }
    seed_catalog(repo, [fork_pr], fetched_at=STAMP)
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    shared = activity._SharedUpdatesSnapshot(repo)  # pyright: ignore[reportPrivateUsage]
    pr_src = activity.PullRequestsUpdateSource(shared)
    req = UpdateSourceRequest(
        location=None,
        repo_context=None,
        window=UpdatesWindow.all,
        scope=UpdatesScope.all,
        since_s=None,
        until_s=None,
        now_s=GH_NOW_S,
        default_branch="main",
        served_ref="main",
        sync=False,
    )
    import asyncio

    res = asyncio.run(pr_src.read(req))
    assert len(res.changes) == 1
    assert res.changes[0].is_fork_head is True
    assert res.pull_contexts == ()


@needs_git
def test_multi_span_shallow_clone_and_empty_hop_cursor_and_boundary_pairing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Multi-span invariants:
    - Shallow clone paginates across spans without flipping generation (no 409 updates_stale).
    - Exceeding _MAX_EMPTY_SPAN_HOPS under actor= emits a span-boundary cursor instead of dropping history.
    - Merged pull requests straddling a span boundary in either direction still pair with their merge commit.
    - /api/updates/item for release/ resolves tags older than 24h without clipping."""
    pinning = (
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_COMMON_DIR",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    )

    def _run_git(
        cwd: Path, *args: str, when: str, author: str = "Alice", email: str = "alice@example.com"
    ) -> str:
        env = {k: v for k, v in os.environ.items() if k not in pinning}
        env.update(
            {
                "GIT_AUTHOR_NAME": author,
                "GIT_AUTHOR_EMAIL": email,
                "GIT_COMMITTER_NAME": author,
                "GIT_COMMITTER_EMAIL": email,
                "GIT_AUTHOR_DATE": when,
                "GIT_COMMITTER_DATE": when,
                "GIT_CONFIG_GLOBAL": str(tmp_path / ".gitconfig-absent"),
                "GIT_CONFIG_SYSTEM": str(tmp_path / ".gitconfig-absent"),
            }
        )
        return subprocess.run(
            ["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True, env=env
        ).stdout.strip()

    origin = tmp_path / "origin"
    origin.mkdir()
    _run_git(origin, "init", "-q", "--initial-branch=main", ".", when=format_utc_timestamp(BASE_TS))

    # Build 26 commits across 26 hours:
    # - Commit 0 (oldest, BASE_TS): Alice (beyond _MAX_EMPTY_SPAN_HOPS=4 from newest!)
    # - Commits 1..24: Bob
    # - Commit 25 (newest, BASE_TS + 25*3600): Alice
    # Also tag commit 0 as v1.0.0 so a release published 10 days later exercises A7!
    oids: list[str] = []
    for i in range(26):
        ts = BASE_TS + i * 3600
        author, email = (
            ("Alice", "alice@example.com") if i in (0, 25) else ("Bob", "bob@example.com")
        )
        (origin / "f.txt").write_text(f"step {i}\n", encoding="utf-8")
        _run_git(origin, "add", "f.txt", when=format_utc_timestamp(ts), author=author, email=email)
        _run_git(
            origin,
            "commit",
            "-qm",
            f"Commit {i:02d}",
            when=format_utc_timestamp(ts),
            author=author,
            email=email,
        )
        oids.append(_run_git(origin, "rev-parse", "HEAD", when=format_utc_timestamp(ts)))
    _run_git(origin, "tag", "v1.0.0", oids[0], when=format_utc_timestamp(BASE_TS))

    # Shallow clone (depth 20) to exercise A2 (coverage.reason None -> "shallow" on final span).
    shallow = tmp_path / "shallow"
    subprocess.run(
        ["git", "clone", "-q", "--depth=20", f"file://{origin}", str(shallow)],
        check=True,
        capture_output=True,
        text=True,
        env={k: v for k, v in os.environ.items() if k not in pinning},
    )

    paths_safe._set_root_dir(shallow)
    monkeypatch.setattr(
        updates_routes,
        "core_update_sources",
        lambda: (CommitsUpdateSource(commits_cap=4), RefsUpdateSource()),
    )
    client = TestClient(app)

    # A2: Walk entire shallow history across multiple spans without 409 updates_stale.
    shallow_titles: list[str] = []
    after: str | None = None
    anchored = BASE_TS + 30 * 3600
    while True:
        params: dict[str, str] = {"window": "all", "limit": "3", "now": str(anchored)}
        if after is not None:
            params["after"] = after
        res = client.get("/api/updates", params=params)
        assert res.status_code == 200, res.text
        body = res.json()
        shallow_titles.extend(r["title"] for r in body["rows"] if r["kind"] == "commit")
        after = body["next_after"]
        if after is None:
            break
    assert len(shallow_titles) == 20
    assert shallow_titles[0] == "Commit 25"
    assert shallow_titles[-1] == "Commit 06"

    # A3: Switch to full origin repo (26 commits, cap=4 -> >6 spans). Filter actor=Alice's
    # contributor_id: Alice authored Commit 25 (span 1) and Commit 00 (final span, >4 empty hops away!).
    from metabrowser.git.pulse import contributor_id_for

    alice_cid = contributor_id_for("Alice", "alice@example.com")
    paths_safe._set_root_dir(origin)
    clear_ref_state_cache()
    git_repo.clear_repo_cache()
    GIT_ANSWERS.clear()
    alice_titles: list[str] = []
    after = None
    for _ in range(12):
        params = {"window": "all", "limit": "2", "actor": alice_cid, "now": str(anchored)}
        if after is not None:
            params["after"] = after
        res = client.get("/api/updates", params=params)
        assert res.status_code == 200, res.text
        body = res.json()
        alice_titles.extend(r["title"] for r in body["rows"] if r["kind"] == "commit")
        after = body["next_after"]
        if after is None:
            break
    assert alice_titles == ["Commit 25", "Commit 00"]

    # A4 & A7: Register a lightweight fake provider source emitting:
    # - Pull 99 merged at Commit 21's ts + 10s (spans boundary!) and pull 98 merged at Commit 22's ts - 5s (skew!)
    # - Release v1.0.0 published 10 days after Commit 00's tag (verifying /api/updates/item A7).
    pr99_at = BASE_TS + 21 * 3600 + 10
    pr98_at = BASE_TS + 22 * 3600 - 5
    release_at = BASE_TS + 10 * 86_400

    class _BoundarySource:
        id = "test-boundary"
        kinds = frozenset({"merged", "release"})

        async def cache_token(self, query: UpdateSourceRequest) -> str | None:
            return "boundary-tok"

        async def read(self, query: UpdateSourceRequest) -> UpdateSourceResult:
            all_items = (
                _pr_change(
                    pr99_at,
                    99,
                    "merged",
                    "Boundary normal",
                    head_ref="feat/b99",
                    merge_oid=oids[21],
                ),
                _pr_change(
                    pr98_at,
                    98,
                    "merged",
                    "Boundary skew",
                    head_ref="feat/b98",
                    merge_oid=oids[22],
                ),
                UpdateChange(
                    source_id=self.id,
                    subject=Reference(type="release", id="v1.0.0"),
                    at=release_at,
                    kind="release",
                    title="Release 1.0.0",
                    href="/view/#pulse-releases",
                    actor=_actor("Alice", login="alice"),
                    detail={"tag_name": "v1.0.0"},
                    tie_key="release:v1.0.0",
                    tag_name="v1.0.0",
                ),
            )
            kept = tuple(
                c
                for c in all_items
                if (query.since_s is None or c.at >= query.since_s)
                and (query.until_s is None or c.at < query.until_s)
            )
            return UpdateSourceResult(
                coverage=SourceCoverage(id=self.id, state="ready"),
                changes=kept,
                token="boundary-tok",
            )

    register_update_source(_BoundarySource())
    GIT_ANSWERS.clear()
    seen_prs: dict[str, dict[str, Any]] = {}
    release_row_id: str | None = None
    after = None
    for _ in range(12):
        params = {"window": "all", "limit": "5", "now": str(release_at + 60)}
        if after is not None:
            params["after"] = after
        res = client.get("/api/updates", params=params)
        assert res.status_code == 200, res.text
        body = res.json()
        for row in body["rows"]:
            if row["kind"] == "merged":
                seen_prs[row["subject"]["id"]] = row
            elif row["kind"] == "release":
                release_row_id = row["id"]
        after = body["next_after"]
        if after is None:
            break
    assert "99" in seen_prs and seen_prs["99"]["associated_count"] >= 1
    assert any(a["kind"] == "commit" for a in seen_prs["99"]["associated"])
    assert "98" in seen_prs and seen_prs["98"]["associated_count"] >= 1
    assert any(a["kind"] == "commit" for a in seen_prs["98"]["associated"])

    # A7: Unbounded /api/updates/item for release/ resolves the 10-day-older tag-created child!
    assert release_row_id is not None
    item_res = client.get(
        "/api/updates/item",
        params={"type": "event", "id": release_row_id, "now": str(release_at + 60)},
    )
    assert item_res.status_code == 200, item_res.text
    item_body = item_res.json()
    assert any(a["kind"] == "tag-created" for a in item_body["item"]["associated"])
