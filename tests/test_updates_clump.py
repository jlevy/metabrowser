"""Pure property and unit tests for ``metabrowser.updates.clump`` and ``models``."""

from __future__ import annotations

import base64
import json
from typing import Any

import pytest
from pydantic import ValidationError

from metabrowser.commit_ids import short_commit
from metabrowser.objects.common import (
    Actor,
    ChangeTotals,
    ObjectHeader,
    Reference,
    format_utc_timestamp,
)
from metabrowser.updates.clump import (
    CURSOR_MAX_CHARS,
    InvalidUpdatesCursorError,
    StaleUpdatesCursorError,
    compose_rows,
    decode_updates_cursor,
    encode_updates_cursor,
    slice_updates_page,
)
from metabrowser.updates.models import (
    EventRow,
    SourceCoverage,
    UpdateRow,
    UpdatesBucket,
    UpdatesResponse,
    UpdatesScope,
    UpdatesWindow,
)
from metabrowser.updates.registry import UpdateChange

BASE_TS = 1_735_689_600  # 2025-01-01T00:00:00Z (aligned to UTC hour boundary)


def _actor(name: str, *, login: str | None = None, cid: str | None = None) -> Actor:
    return Actor(
        name=name,
        login=login,
        avatar_url=None,
        is_bot=False,
        contributor_id=cid or (f"gh:{login}" if login else "git:1234567890ab"),
    )


def _push_change(
    at: int,
    *,
    branch: str = "refs/heads/feature",
    commit_hex: str,
    actor: Actor | None = None,
    gap_s: int = 900,
) -> UpdateChange:
    oid = commit_hex.ljust(40, "0")[:40]
    actor_obj = actor or _actor("Alice", login="alice")
    return UpdateChange(
        source_id="github-activity",
        subject=Reference(type="ref", id=branch),
        at=at,
        kind="push",
        count_key="pushes",
        title=f"Pushed to {branch}",
        href=f"/commit/{oid}",
        actor=actor_obj,
        clumping=True,
        gap_s=gap_s,
        member=Reference(type="commit", id=oid),
        member_summary=ObjectHeader(
            type="commit",
            id=oid,
            href=f"/commit/{oid}",
            title=f"Commit {short_commit(oid)}",
            updated_at=format_utc_timestamp(at),
            actor=actor_obj,
        ),
        tie_key=oid,
    )


def _commit_change(
    at: int,
    oid: str,
    title: str,
    *,
    parents: tuple[str, ...] = (),
    on_default: bool = True,
    actor: Actor | None = None,
) -> UpdateChange:
    return UpdateChange(
        source_id="commits",
        subject=Reference(type="commit", id=oid),
        at=at,
        kind="commit",
        title=title,
        href=f"/commit/{oid}",
        actor=actor or _actor("Alice", cid="git:ff8d9819fc0e"),
        clumping=False,
        detail={
            "short_id": short_commit(oid),
            "authored_at": format_utc_timestamp(at),
            "is_merge": len(parents) > 1,
        },
        tie_key=oid,
        commit_oid=oid,
        parent_ids=parents,
        on_default_branch=on_default,
    )


def _pull_merged_change(
    at: int,
    number: int,
    title: str,
    *,
    merge_commit_oid: str | None = None,
    pull_head_oid: str | None = None,
    pull_base_ref: str | None = "main",
    actor: Actor | None = None,
) -> UpdateChange:
    return UpdateChange(
        source_id="pull-requests",
        subject=Reference(type="pull-request", id=str(number)),
        at=at,
        kind="merged",
        title=title,
        href=f"/pull/{number}",
        actor=actor or _actor("Alice", login="alice"),
        clumping=False,
        detail={"number": number},
        tie_key=f"pull:{number}",
        merge_commit_oid=merge_commit_oid,
        pull_number=number,
        pull_head_oid=pull_head_oid,
        pull_base_ref=pull_base_ref,
    )


# ── Clumping invariants: local, append-only, capped ─────────────────────────


def test_clumping_is_local_across_utc_span_boundaries() -> None:
    """Two changes 1 second apart across a UTC hour boundary MUST NOT clump together."""
    just_before = BASE_TS + 3599  # 00:59:59Z
    just_after = BASE_TS + 3600  # 01:00:00Z
    changes = [
        _push_change(just_before, commit_hex="1111111"),
        _push_change(just_after, commit_hex="2222222"),
    ]

    composed = compose_rows(changes, span_s=3600, now_s=just_after + 60)

    assert len(composed.rows) == 2
    newer, older = composed.rows
    assert isinstance(newer, UpdateRow) and isinstance(older, UpdateRow)
    assert newer.since == format_utc_timestamp(just_after)
    assert newer.until == format_utc_timestamp(just_after)
    assert newer.open is True
    assert older.since == format_utc_timestamp(just_before)
    assert older.until == format_utc_timestamp(just_before)
    assert older.open is False
    assert newer.id != older.id


def test_clumping_is_append_only_while_open_and_closes_after_gap_or_span() -> None:
    """Arriving changes inside gap_s and the same UTC span keep since and id stable."""
    t0 = BASE_TS + 100
    t1 = BASE_TS + 400
    t2 = BASE_TS + 800

    step1 = compose_rows([_push_change(t0, commit_hex="a1")], span_s=3600, now_s=t0 + 10)
    step2 = compose_rows(
        [_push_change(t0, commit_hex="a1"), _push_change(t1, commit_hex="b2")],
        span_s=3600,
        now_s=t1 + 10,
    )
    step3 = compose_rows(
        [
            _push_change(t0, commit_hex="a1"),
            _push_change(t1, commit_hex="b2"),
            _push_change(t2, commit_hex="c3"),
        ],
        span_s=3600,
        now_s=t2 + 10,
    )

    r1, r2, r3 = step1.rows[0], step2.rows[0], step3.rows[0]
    assert isinstance(r1, UpdateRow) and isinstance(r2, UpdateRow) and isinstance(r3, UpdateRow)
    assert r1.id == r2.id == r3.id == f"ref/refs/heads/feature@{format_utc_timestamp(t0)}"
    assert r1.since == r2.since == r3.since == format_utc_timestamp(t0)
    assert r1.until == format_utc_timestamp(t0)
    assert r2.until == format_utc_timestamp(t1)
    assert r3.until == format_utc_timestamp(t2)
    assert r3.updated_at == r3.until
    assert r3.counts == {"pushes": 3}
    assert r3.open is True
    # Members are ordered newest-first.
    assert [m.id for m in r3.members] == [
        "c3".ljust(40, "0"),
        "b2".ljust(40, "0"),
        "a1".ljust(40, "0"),
    ]

    # Advancing now_s past gap_s closes the update without altering id/since/until.
    after_gap = compose_rows(
        [
            _push_change(t0, commit_hex="a1"),
            _push_change(t1, commit_hex="b2"),
            _push_change(t2, commit_hex="c3"),
        ],
        span_s=3600,
        now_s=t2 + 901,
    )
    closed = after_gap.rows[0]
    assert isinstance(closed, UpdateRow)
    assert closed.id == r3.id
    assert closed.open is False

    # Advancing now_s into the next UTC span also closes even if within gap_s.
    t_late = BASE_TS + 3500
    late_open = compose_rows(
        [_push_change(t_late, commit_hex="d4")],
        span_s=3600,
        now_s=BASE_TS + 3599,
    ).rows[0]
    late_next_span = compose_rows(
        [_push_change(t_late, commit_hex="d4")],
        span_s=3600,
        now_s=BASE_TS + 3600,
    ).rows[0]
    assert isinstance(late_open, UpdateRow) and late_open.open is True
    assert isinstance(late_next_span, UpdateRow) and late_next_span.open is False


def test_clumping_is_strictly_capped_under_span_s_for_continuous_drip() -> None:
    """A continuous drip every 10 min across 6 hours must never produce a row spanning >= span_s."""
    span_s = 3600
    changes = [
        _push_change(BASE_TS + i * 600, commit_hex=f"{i + 1:06x}", gap_s=900) for i in range(36)
    ]

    composed = compose_rows(changes, span_s=span_s, now_s=BASE_TS + 36 * 600)

    assert len(composed.rows) == 6
    for row in composed.rows:
        assert isinstance(row, UpdateRow)
        since_epoch = (
            int(row.since[11:13]) * 3600 + int(row.since[14:16]) * 60 + int(row.since[17:19])
        )
        until_epoch = (
            int(row.until[11:13]) * 3600 + int(row.until[14:16]) * 60 + int(row.until[17:19])
        )
        assert 0 <= until_epoch - since_epoch < span_s
        assert row.counts == {"pushes": 6}


def test_gap_splitting_within_one_span_produces_distinct_ids() -> None:
    changes = [
        _push_change(BASE_TS + 100, commit_hex="a1", gap_s=300),
        _push_change(BASE_TS + 400, commit_hex="a2", gap_s=300),  # exactly 300s -> joins
        _push_change(BASE_TS + 701, commit_hex="b1", gap_s=300),  # 301s -> splits
        _push_change(BASE_TS + 900, commit_hex="b2", gap_s=300),  # 199s -> joins second run
    ]

    composed = compose_rows(changes, span_s=3600, now_s=BASE_TS + 1000)

    assert len(composed.rows) == 2
    second, first = composed.rows
    assert isinstance(first, UpdateRow) and isinstance(second, UpdateRow)
    assert first.counts == {"pushes": 2}
    assert second.counts == {"pushes": 2}
    assert first.since == format_utc_timestamp(BASE_TS + 100)
    assert second.since == format_utc_timestamp(BASE_TS + 701)
    assert first.id != second.id


def test_members_are_bounded_and_deduplicated_while_retaining_full_summaries() -> None:
    changes = [
        _push_change(BASE_TS + i * 10, commit_hex=f"{i + 1:06x}", gap_s=900) for i in range(25)
    ]
    # Add a duplicate member reference to verify dedupe.
    changes.append(_push_change(BASE_TS + 255, commit_hex=f"{25:06x}", gap_s=900))

    composed = compose_rows(changes, span_s=3600, now_s=BASE_TS + 300, max_members=20)

    assert len(composed.rows) == 1
    row = composed.rows[0]
    assert isinstance(row, UpdateRow)
    assert len(row.members) == 20
    assert row.members_truncated is True
    assert row.counts == {"pushes": 26}
    # Full summaries retained for /api/updates/item disclosure expansion.
    assert len(composed.member_summaries[row.id]) == 25
    assert composed.member_summaries[row.id][0].id == f"{25:06x}".ljust(40, "0")


# ── Two-tier squash-merge pairing & cross-source deduplication ──────────────


def test_tier1_explicit_merge_commit_oid_collapses_commit_into_merged_event() -> None:
    oid = "a" * 40
    changes = [
        _commit_change(BASE_TS + 100, oid, "Add activity composer"),
        _pull_merged_change(BASE_TS + 105, 42, "Add activity composer", merge_commit_oid=oid),
    ]

    composed = compose_rows(changes, now_s=BASE_TS + 500, default_branch="main")

    assert len(composed.rows) == 1
    row = composed.rows[0]
    assert isinstance(row, EventRow)
    assert row.kind == "merged"
    assert row.subject == Reference(type="pull-request", id="42")
    assert row.detail["merge_commit"] == {"type": "commit", "id": oid}
    assert row.detail["merge_commit_short"] == short_commit(oid)


def test_tier1_activity_pr_merge_bridges_commit_and_suppresses_duplicates() -> None:
    oid = "b" * 40
    activity_merge = UpdateChange(
        source_id="github-activity",
        subject=Reference(type="ref", id="refs/heads/main"),
        at=BASE_TS + 202,
        kind="merged",
        title="Merged pull request onto main",
        href=f"/commit/{oid}",
        actor=_actor("Alice", login="alice"),
        clumping=False,
        merge_commit_oid=oid,
        pull_base_ref="main",
        is_activity_merge=True,
        tie_key=f"act:{oid}",
    )
    changes = [
        _commit_change(BASE_TS + 200, oid, "Ship feature without suffix"),
        _pull_merged_change(BASE_TS + 205, 77, "Ship feature"),
        activity_merge,
    ]

    composed = compose_rows(changes, now_s=BASE_TS + 500, default_branch="main")

    assert len(composed.rows) == 1
    row = composed.rows[0]
    assert isinstance(row, EventRow)
    assert row.subject == Reference(type="pull-request", id="77")
    assert row.detail["merge_commit"] == {"type": "commit", "id": oid}


def test_unmatched_activity_merge_survives_when_pulls_catalog_absent() -> None:
    oid = "c" * 40
    activity_merge = UpdateChange(
        source_id="github-activity",
        subject=Reference(type="ref", id="refs/heads/main"),
        at=BASE_TS + 202,
        kind="merged",
        title="Merged pull request onto main",
        href=f"/commit/{oid}",
        actor=_actor("Alice", login="alice"),
        clumping=False,
        merge_commit_oid=oid,
        pull_base_ref="main",
        is_activity_merge=True,
        tie_key=f"act:{oid}",
    )
    changes = [
        _commit_change(BASE_TS + 200, oid, "Some commit"),
        activity_merge,
    ]

    composed = compose_rows(changes, now_s=BASE_TS + 500, default_branch="main")

    assert len(composed.rows) == 1
    row = composed.rows[0]
    assert isinstance(row, EventRow)
    assert row.kind == "merged"
    assert row.detail["merge_commit"] == {"type": "commit", "id": oid}


def test_tier2_two_parent_merge_matches_by_head_oid_even_past_120s() -> None:
    base_oid = "1" * 40
    head_oid = "2" * 40
    merge_oid = "3" * 40
    changes = [
        _commit_change(
            BASE_TS + 100,
            merge_oid,
            "Merge branch 'feature' into main",
            parents=(base_oid, head_oid),
            on_default=True,
        ),
        _pull_merged_change(
            BASE_TS + 500,  # > 120s away; cryptographic parent[1] == head_oid still pairs
            88,
            "Feature branch work",
            pull_head_oid=head_oid,
        ),
    ]

    composed = compose_rows(changes, now_s=BASE_TS + 1000, default_branch="main")

    assert len(composed.rows) == 1
    row = composed.rows[0]
    assert isinstance(row, EventRow)
    assert row.subject == Reference(type="pull-request", id="88")
    assert row.detail["merge_commit"] == {"type": "commit", "id": merge_oid}


def test_tier2_squash_merge_subject_matches_only_default_branch_within_120s() -> None:
    oid_ok = "d" * 40
    oid_off_branch = "e" * 40
    oid_too_far = "f" * 40
    changes = [
        _commit_change(BASE_TS + 100, oid_ok, "Add updates route (#91)", on_default=True),
        _pull_merged_change(BASE_TS + 220, 91, "Add updates route", pull_base_ref="main"),
        # Off-default branch commit must NOT pair via Tier 2 squash fallback.
        _commit_change(BASE_TS + 100, oid_off_branch, "Side work (#92)", on_default=False),
        _pull_merged_change(BASE_TS + 105, 92, "Side work", pull_base_ref="main"),
        # > 120s skew must NOT pair via Tier 2 squash fallback.
        _commit_change(BASE_TS + 100, oid_too_far, "Old squash (#93)", on_default=True),
        _pull_merged_change(BASE_TS + 221, 93, "Old squash", pull_base_ref="main"),
    ]

    composed = compose_rows(changes, now_s=BASE_TS + 500, default_branch="main")

    by_subj = {(r.subject.type, r.subject.id): r for r in composed.rows if isinstance(r, EventRow)}
    assert ("commit", oid_ok) not in by_subj
    assert by_subj[("pull-request", "91")].detail["merge_commit"] == {
        "type": "commit",
        "id": oid_ok,
    }
    assert ("commit", oid_off_branch) in by_subj
    assert "merge_commit" not in by_subj[("pull-request", "92")].detail
    assert ("commit", oid_too_far) in by_subj
    assert "merge_commit" not in by_subj[("pull-request", "93")].detail


def test_cross_source_tag_created_deduplication_prefers_authoritative_actor() -> None:
    local_tag = UpdateChange(
        source_id="refs",
        subject=Reference(type="ref", id="refs/tags/v1.0.0"),
        at=BASE_TS + 100,
        kind="tag-created",
        title="Tag v1.0.0",
        href="/commit/" + ("a" * 40),
        actor=None,
        clumping=False,
    )
    gh_tag = UpdateChange(
        source_id="github-activity",
        subject=Reference(type="ref", id="refs/tags/v1.0.0"),
        at=BASE_TS + 100,
        kind="tag-created",
        title="Tag v1.0.0",
        href="/commit/" + ("a" * 40),
        actor=_actor("Alice", login="alice"),
        clumping=False,
    )

    composed = compose_rows([local_tag, gh_tag], now_s=BASE_TS + 500)

    assert len(composed.rows) == 1
    assert composed.rows[0].actor is not None
    assert composed.rows[0].actor.login == "alice"


# ── Strict total order & exhaustive page-cut invariance ─────────────────────


def test_strict_total_order_and_exhaustive_page_cuts_match_unpaged_output() -> None:
    """Every page size 1..N+2 concatenates identically to the unpaged output with zero gaps."""
    changes: list[UpdateChange] = []
    # Mix standalone commits, same-second collisions, PR events, and multi-span clumped pushes.
    for i in range(6):
        oid = f"{i + 1:040x}"
        changes.append(_commit_change(BASE_TS + (i % 3) * 120, oid, f"Commit {i}"))
    # Two distinct events on the exact same subject, kind, and second -> deterministic ~2 suffix.
    changes.append(
        UpdateChange(
            source_id="custom",
            subject=Reference(type="release", id="v2.0"),
            at=BASE_TS + 120,
            kind="release",
            title="Release v2.0 alpha",
            href="/view/",
            tie_key="1",
        )
    )
    changes.append(
        UpdateChange(
            source_id="custom",
            subject=Reference(type="release", id="v2.0"),
            at=BASE_TS + 120,
            kind="release",
            title="Release v2.0 beta",
            href="/view/",
            tie_key="2",
        )
    )
    # Clumped updates across two spans and two branches.
    changes.append(_push_change(BASE_TS + 60, branch="refs/heads/a", commit_hex="aa1"))
    changes.append(_push_change(BASE_TS + 120, branch="refs/heads/a", commit_hex="aa2"))
    changes.append(_push_change(BASE_TS + 3700, branch="refs/heads/b", commit_hex="bb1"))

    composed = compose_rows(changes, span_s=3600, now_s=BASE_TS + 4000)
    all_rows = composed.rows
    assert len(all_rows) == 10

    # Strict descending total order on (updated_at, type, id).
    keys = [(r.updated_at, r.type, r.id) for r in all_rows]
    assert keys == sorted(keys, reverse=True)
    assert len(set(keys)) == len(keys)

    # Same-second collision disambiguated cleanly.
    release_ids = sorted(r.id for r in all_rows if r.subject.type == "release")
    assert release_ids == [
        "release/v2.0/release@2025-01-01T00:02:00Z",
        "release/v2.0/release@2025-01-01T00:02:00Z~2",
    ]

    # Exhaustive page cuts at EVERY possible page size 1..len+2.
    gen = "0123456789abcdef"
    for page_size in range(1, len(all_rows) + 3):
        collected: list[EventRow | UpdateRow] = []
        cursor: str | None = None
        seen_cursors: set[str] = set()
        while True:
            page, next_after = slice_updates_page(
                all_rows,
                gen,
                after=cursor,
                limit=page_size,
            )
            assert len(page) <= page_size
            collected.extend(page)
            if next_after is None:
                break
            assert next_after not in seen_cursors
            seen_cursors.add(next_after)
            cursor = next_after
        assert tuple(collected) == all_rows


# ── Cursor codec & closed wire model checks ─────────────────────────────────


def test_cursor_codec_round_trip_and_strict_rejection() -> None:
    row = EventRow(
        type="event",
        id="commit/" + ("a" * 40) + "/commit@2025-01-01T00:00:00Z",
        href="/commit/" + ("a" * 40),
        title="Hello",
        updated_at="2025-01-01T00:00:00Z",
        kind="commit",
        subject=Reference(type="commit", id="a" * 40),
    )
    gen = "abcdef0123456789"
    token = encode_updates_cursor(gen, row)
    assert "=" not in token
    assert len(token) <= CURSOR_MAX_CHARS

    decoded = decode_updates_cursor(token)
    assert decoded.generation == gen
    assert decoded.updated_at == row.updated_at
    assert decoded.type == "event"
    assert decoded.id == row.id

    # Stale generation raises StaleUpdatesCursorError.
    with pytest.raises(StaleUpdatesCursorError):
        slice_updates_page([row], "1111111111111111", after=token, limit=10)

    def _b64(obj: Any) -> str:
        raw = json.dumps(obj, separators=(",", ":")).encode("utf-8")
        return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")

    malformed = [
        "",
        "v2:" + gen + ":" + _b64(["2025-01-01T00:00:00Z", "event", "x"]),
        "v1:nothex:" + _b64(["2025-01-01T00:00:00Z", "event", "x"]),
        "v1:" + gen + ":not==padded",
        "v1:" + gen + ":" + _b64(["2025-01-01T00:00:00Z", "event"]),  # wrong arity
        "v1:" + gen + ":" + _b64(["2025-99-99T00:00:00Z", "event", "x"]),  # invalid timestamp
        "v1:" + gen + ":" + _b64(["2025-01-01T00:00:00Z", "commit", "x"]),  # invalid type
        "v1:" + gen + ":" + _b64(["2025-01-01T00:00:00Z", "event", ""]),  # empty id
        "v1:" + gen + ":" + ("a" * (CURSOR_MAX_CHARS + 10)),
    ]
    for bad in malformed:
        with pytest.raises(InvalidUpdatesCursorError, match="invalid"):
            decode_updates_cursor(bad)


def test_closed_wire_models_forbid_extra_fields_and_omit_none_changes() -> None:
    event = EventRow(
        type="event",
        id="commit/" + ("a" * 40) + "/commit@2025-01-01T00:00:00Z",
        href="/commit/" + ("a" * 40),
        title="Test",
        updated_at="2025-01-01T00:00:00Z",
        kind="commit",
        subject=Reference(type="commit", id="a" * 40),
    )
    dumped = event.model_dump(mode="json")
    assert "changes" not in dumped

    event_with_changes = event.model_copy(
        update={"changes": ChangeTotals(files=2, additions=10, deletions=3, exact=True)}
    )
    assert event_with_changes.model_dump(mode="json")["changes"]["files"] == 2

    with pytest.raises(ValidationError):
        EventRow.model_validate({**dumped, "unexpected": 1})

    with pytest.raises(ValidationError):
        UpdatesBucket(start="2025-01-02T00:00:00Z", end="2025-01-01T00:00:00Z")

    with pytest.raises(ValidationError):
        UpdateRow(
            type="update",
            id="ref/main@2025-01-01T00:00:00Z",
            href="/view/",
            title="Bad update",
            updated_at="2025-01-01T00:10:00Z",
            subject=Reference(type="ref", id="refs/heads/main"),
            since="2025-01-01T00:10:00Z",
            until="2025-01-01T00:05:00Z",
            open=False,
            counts={"pushes": 1},
        )

    envelope = UpdatesResponse(
        rows=(event,),
        next_after=None,
        complete=True,
        truncated=False,
        generation="0123456789abcdef",
        is_repo=True,
        window=UpdatesWindow.d30,
        scope=UpdatesScope.default,
        sources=(SourceCoverage(id="commits", state="ready"),),
        counts_by_kind={"commit": 1},
    ).to_wire()
    assert set(envelope) == {
        "rows",
        "next_after",
        "complete",
        "truncated",
        "generation",
        "is_repo",
        "window",
        "scope",
        "sources",
        "counts_by_kind",
        "bucket",
    }
