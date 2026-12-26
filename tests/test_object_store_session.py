"""The shared browser object store (`mb.objects`) and SDK view-header frame, held to invariants.

tests/dom/object-store-session.js runs the production `static/plugin-sdk-views.js` and
`static/view-header.js` without a browser, and `cli-ui-object-store.tryscript.md` pins its
record. These tests assert the invariants that must hold regardless of internal changes.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tests.required_tools import require_node

ROOT = Path(__file__).resolve().parents[1]
SESSION = ROOT / "tests" / "dom" / "object-store-session.js"
SESSION_TIMEOUT_S = 30


@pytest.fixture(scope="module")
def steps() -> dict[str, dict[str, Any]]:
    require_node()
    result = subprocess.run(
        ["node", str(SESSION)],
        capture_output=True,
        text=True,
        timeout=SESSION_TIMEOUT_S,
        check=False,
        cwd=ROOT,
    )
    assert result.returncode == 0, result.stderr
    return {step["step"]: step for step in json.loads(result.stdout)["steps"]}


def test_normalizer_merge_precedence_and_atomic_facets(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["strict normalizer, merge precedence, and atomic keyed facets"]
    assert [entry["error"] for entry in step["rejected"]] == [
        "TypeError",
        "TypeError",
        "TypeError",
        "TypeError",
        "TypeError",
        "TypeError",
        "TypeError",
        "TypeError",
    ]
    assert step["titleAfterStale"] == "Initial title"
    assert step["idempotentDelta"] == 0
    assert step["finalSummaryAndFacets"] == {
        "title": "Updated title",
        "readiness": {"verdict": "ready"},
        "changes": {"files": 3, "additions": 20, "deletions": 4},
    }
    assert step["parentKeysDistinct"] is True


def test_coalesced_ensure_isolates_caller_cancellation(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["coalesced ensure with independent caller cancellation"]
    assert step["loadCalls"] == 1
    assert step["p1Aborted"] is True
    assert step["abortedWhileWaiterRemains"] is False
    assert step["company"] == "Analytical Engine"
    assert step["cachedSame"] is True


def test_shared_projection_handle_and_embedded_object_seeding(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["ref-counted shared projection handle and embedded object seeding"]
    assert step["reads"] == 1
    assert step["refreshes"] == 2
    assert step["initialStates"] == ["pending", "current"]
    assert step["seededContributor"] == "Ada"
    assert step["refreshErrored"] is True
    assert step["afterFailure"] == {"freshness": "stale", "commits": 42}
    assert step["afterSuccess"] == {"freshness": "current", "commits": 45}


def test_scope_isolation_refresh_plan_and_closed_registries(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["pin scoping, repository persistence, refresh-plan bridge, and closed shapes"]
    assert step["afterPinSwitch"] == {"commitPresent": False, "pullPresent": True}
    assert step["afterRepoSwitch"] == {"pullPresent": False}
    assert step["providedParts"] == ["pulls", "released:pulls"]
    assert step["badShapeRejected"] is True
    assert step["afterCursorRejected"] is True


def test_shared_collection_handle_paging_refresh_facets_and_release(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "ref-counted shared collection handle: paging, refresh, live facet propagation, and release"
    ]
    assert step["afterFirstPage"] == {"opened": 1, "ids": ["1"], "freshness": "current"}
    assert step["afterLoadMore"] == {"ids": ["1", "2"], "pageCalls": 2}
    assert step["facetNotifiedCollection"] is True
    assert step["afterRefresh"] == {
        "ids": ["3", "1"],
        "refreshCalls": 1,
        "readinessKept": "ready",
    }
    assert step["releasedAfterFirst"] == 0
    assert step["releasedAfterLast"] == 1


def test_sdk_view_header_frame_updates_in_place_and_disposes(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["SDK view-header frame renders, updates in place, and disposes cleanly"]
    assert step["initialHadRuled"] is True
    assert step["initialCounterpart"] is True
    assert step["endFollowsTitle"] is True
    assert step["slotsFrozenInitially"] is True
    assert step["sameElementAfterUpdate"] is True
    assert step["tabbedAfterUpdate"] is True
    assert step["pathAndClassUpdated"] is True
    assert step["slotsFrozenAfterTabs"] is True
    assert step["ruledAfterClearingTabs"] is True
    assert step["hostEmptyAfterDispose"] is True


def test_scope_guarded_async_ensure_and_projection_prevent_poisoning(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["scope-guarded async ensure and projection prevent cross-scope poisoning"]
    assert step["firstEnsureSignalAborted"] is True
    assert step["ensureCalls"] == 2
    assert step["poisonedByOldEnsure"] is False
    assert step["freshCommitTitle"] == "Fresh rev-2 commit"
    assert step["afterStaleRead"] == {
        "freshness": "absent",
        "value": None,
        "seededCount": 0,
        "poisonInStore": False,
    }
    assert step["afterStaleRejection"] == {"freshness": "absent", "error": None}
    assert step["disposedOnInvalidatedRelease"] == 1


def test_aborted_ensure_relaunches_direct_load_caches_facets_and_cap_stays_o1(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["aborted ensure relaunches cleanly, direct load caches facets, and cap stays O(1)"]
    assert step["p1Outcome"] == "AbortError"
    assert step["loadsAfterSecondCaller"] == 2
    assert step["loadsAfterCacheCheck"] == 2
    assert step["directCompany"] == "Compiler Lab"
    assert step["directCacheHit"] is True
    assert step["pinnedSubsIntact"] is True
    assert step["unsubsEvictedWhileOverCap"] is True


def test_projection_refresh_during_read_idle_eviction_collection_invalidation_and_pin_event(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "projection mid-read refresh, bounded idle eviction, collection invalidation, and pin-changed wiring"
    ]
    assert step["refreshInvocations"] == 1
    assert step["refreshedVersion"] == 2
    assert step["valueAfterSupersededRead"] == 2
    assert step["postReleaseRefreshSkipped"] is True
    assert step["postReleaseNotifications"] == 0
    assert step["disposedByIdleCap"] == ["race"]
    assert step["disposedAfterInvalidation"] == ["race", "a", "b"]
    assert step["invalidatedSawEmpty"] is True
    assert step["pinChangedResult"] == {
        "revision": "sha-next",
        "commitEvicted": True,
        "pullRetained": True,
    }


def test_subscribe_unsubscribe_is_idempotent_and_preserves_later_subscribers(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["idempotent subscribe unsubscribe preserves later subscribers and pinning"]
    assert step["sub1Calls"] == 0
    assert step["sub2Calls"] == 1
    assert step["liveSubRetainedUnderCap"] is True
    assert step["evictedAfterLiveUnsub"] is True


def test_facet_revision_ordering_handles_epoch_seq_and_rejects_non_finite(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "facet revision ordering enforces epoch:seq monotonicity and rejects non-finite numbers"
    ]
    assert step["rejectedNotifications"] == 0
    assert step["verdictAfterRejected"] == "ready"
    assert step["filesAfterRejected"] == 5
    assert step["verdictAfterSeqAdvance"] == "needs-review"
    assert step["finalVerdict"] == "merged"
    assert step["finalFiles"] == 7
    assert step["acceptedNotifications"] == 2


def test_projection_dispose_is_at_most_once_on_sync_release_during_invalidation(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "projection source.dispose() runs at most once on synchronous release during invalidation"
    ]
    assert step["zeroIdleDisposes"] == 1
    assert step["defaultIdleDisposes"] == 1


def test_tracked_work_belongs_to_its_epoch_so_a_restart_drops_its_count(
    steps: dict[str, dict[str, Any]],
) -> None:
    stories = steps["tracked work belongs to its epoch, so a restart drops what it counted"][
        "stories"
    ]
    for story in stories.values():
        # In flight from the read through the restarted refresh, never settled between.
        assert story["afterRead"] == "refreshing"
        assert story["duringRestart"] == "refreshing"
        assert story["value"] == {"answer": "restarted"}
        assert story["notified"][-1] == "current"
        assert "current" not in story["notified"][:-1]
    # Work from before the restart, which the source never cancels, counts for nothing once
    # the restarted refresh answers, and its late answer changes nothing.
    alone = stories["restart tracks nothing"]
    assert alone["afterRestart"] == alone["afterLateSettle"] == "current"
    # The late answer releases only its own count, not the work the restart started.
    own = stories["restart tracks its own"]
    assert own["afterRestart"] == own["afterLateSettle"] == "refreshing"
    assert own["afterOwnSettle"] == "current"


def test_refresh_run_tells_each_caller_how_its_own_run_ended(
    steps: dict[str, dict[str, Any]],
) -> None:
    stories = steps["refreshRun tells each caller how its own run ended"]["stories"]
    shared = stories["two callers share one run"]
    told = [story for story in stories.values() if story is not shared]
    told += [shared["first"], shared["joined"]]
    # Never rejected, whatever became of the request.
    assert not any("rejected" in story for story in told)

    taken = stories["its answer is taken"]
    assert taken["ended"] == "applied"
    assert taken["snapshot"] == taken["whenTold"]["value"]
    failed = stories["its request fails"]
    assert (failed["ended"], failed["error"]) == ("failed", "no answer")
    assert failed["whenTold"]["value"] == taken["snapshot"]

    # The end is told of the run, not read off the handle: a subscriber's ask was on its
    # way when this caller heard of its own failure, and that is what the handle showed.
    raced = stories["its request fails, and a subscriber asks next"]
    assert (raced["ended"], raced["error"]) == ("failed", "no answer")
    assert raced["whenTold"]["freshness"] == "refreshing"
    assert raced["whenTold"]["error"] is None
    after = stories["the subscriber's ask fails after it"]
    assert (after["ended"], after["error"]) == ("failed", "no answer either")

    # A run the projection moved past is told neither its late answer nor its late failure,
    # and the projection keeps what the later run gave it.
    for name in (
        "another ask overtakes it, and its answer comes late",
        "another ask overtakes it, and its request fails late",
        "a restart overtakes it",
        "an invalidation overtakes it",
    ):
        assert set(stories[name]) == {"ended", "whenTold"}, name
        assert stories[name]["ended"] == "superseded", name
    overtaking = stories["the ask that overtook it"]
    assert (overtaking["ended"], overtaking["snapshot"]) == ("applied", {"answer": "overtaking"})

    # A request aborted with nothing in its place is not superseded: no run is on its way
    # for the caller to look at, so one that asked again as it heard would ask without end.
    aborted = stories["its request is aborted"]
    assert set(aborted) == {"ended", "whenTold"}
    assert aborted["ended"] == "aborted"
    assert (aborted["whenTold"]["freshness"], aborted["whenTold"]["error"]) == ("stale", None)

    # Callers that share a run hear the same of it, and `refresh()` rejects as it did.
    assert shared["requests"] == 1
    assert shared["first"] == shared["joined"]
    assert (shared["first"]["ended"], shared["first"]["error"]) == ("failed", "no answer")
    assert shared["refresh"] == "rejected: no answer"
    # A released handle runs nothing, and nothing is on its way for it either.
    assert stories["its handle was released"] == {"ended": "aborted", "requests": 0}

    # The end told is how the run's own promise settled, so `refreshRun` and `refresh()`
    # agree whatever a source's hook throws while the projection takes the answer or the
    # failure. Written by those handlers on their way, an answer that could not be seeded
    # was told `applied`, and a failure the source could not date, `superseded`.
    unseeded = stories["its answer arrives, and the source cannot seed from it"]
    assert (unseeded["ended"], unseeded["error"]) == ("failed", "nothing to seed from")
    assert unseeded["refresh"] == "rejected: nothing to seed from"
    undated = stories["its request fails, and the source cannot say when to read again"]
    assert (undated["ended"], undated["error"]) == ("failed", "no time to give")
    assert undated["refresh"] == "rejected: no time to give"
