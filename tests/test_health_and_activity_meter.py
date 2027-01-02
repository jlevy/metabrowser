"""Tests for Wave 4A: ``/api/health``, ``ActivityMeter``, event-log schema & live views,
R9 probe telemetry, ``health.update`` SSE frames, and SSR ``#nav-network-btn`` header markup.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
import yaml
from softschema.validate import validate_structural
from starlette.testclient import TestClient

from metabrowser import event_log, home, network_cause, server
from metabrowser.builtin_plugins.github import gh_budget, gh_status, pull_list_probe, pulls
from metabrowser.builtin_plugins.github.gh_lists import PullDataError
from metabrowser.builtin_plugins.github.provider import GithubProvider
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_record import (
    PULL_RECORD_SCHEMA,
    PullRecord,
    PullRequest,
    PullSide,
    Truncation,
)
from metabrowser.builtin_plugins.github.served_pull import ServedPull, ServedPulls
from metabrowser.cache.providers import ProviderHealthContext
from metabrowser.checkout_store import CheckoutStore
from metabrowser.connectivity import ConnectivityCoordinator, bind_connectivity
from metabrowser.events_route import HealthUpdate, build_lifespan, parse_sse_frames
from metabrowser.health_routes import health_payload
from metabrowser.mirror_refresh import (
    MirrorDisplay,
    MirrorSession,
    OriginProbeError,
    RecordedFreshness,
    RefreshCoordinator,
    RefreshResult,
)
from metabrowser.shell_glyphs import CLOUD_SVG

REPO_ROOT = Path(__file__).resolve().parent.parent
EVENT_LOG_SCHEMA = (
    REPO_ROOT
    / "src"
    / "metabrowser"
    / "data"
    / "event-log-format"
    / "event-log-record-v1.schema.yaml"
)


def _state_dir(tmp_path: Path) -> tuple[Path, Path]:
    state = tmp_path / "state"
    home.ensure_storage_root(state)
    home.ensure_private_directory(state, event_log.EVENTS_DIRECTORY)
    return state, state / event_log.EVENTS_DIRECTORY


@pytest.fixture(autouse=True)
def clean_activity_meter() -> Generator[None]:
    event_log.reset_activity_meter(clock=None)
    yield
    event_log.reset_activity_meter(clock=None)


# ── JSONL schema contract ────────────────────────────────────────


def test_event_log_record_schema_validates_all_record_shapes(tmp_path: Path) -> None:
    schema_doc = yaml.safe_load(EVENT_LOG_SCHEMA.read_text(encoding="utf-8"))
    assert schema_doc["properties"]["v"]["const"] == event_log.SCHEMA_VERSION
    assert set(schema_doc["properties"]["kind"]["enum"]) == set(event_log.KINDS)
    assert "connectivity" in event_log.KINDS
    assert set(schema_doc["properties"]["event"]["enum"]) == set(event_log.EVENT_TYPES)
    assert set(schema_doc["properties"]["outcome"]["enum"]) == set(event_log.OUTCOMES)

    state, directory = _state_dir(tmp_path)
    sink = event_log.EventLog(directory, state)
    try:
        with event_log.installed(sink):
            event_log.mark("lifecycle", "server.start", version="0.1.0")
            event_log.mark(
                "connectivity",
                "connectivity.transition",
                event="state_changed",
                host="api.github.com",
                state="offline",
                cause="dns_failed",
                recovery_epoch=0,
            )
            with event_log.span("request", "GET /api/tree") as req:
                req.set(status=200, bytes=512, req_bytes=12)
                with event_log.span("subprocess", "gh api", attrs={"host": "api.github.com"}) as sp:
                    sp.set(exit=0, stdout_bytes=256, response_body_bytes=128)
            event_log.report(
                "end",
                "fetch /api/tree",
                client="page1-1",
                dur_ms=42.5,
                outcome="ok",
                attrs={"status": 200},
            )
        assert sink.path is not None
        records = [
            json.loads(line)
            for line in sink.path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        assert len(records) >= 5
        for record in records:
            result = validate_structural(record, EVENT_LOG_SCHEMA, strict_extras=True)
            assert result.ok, f"record failed schema validation: {record} -> {result.errors}"
    finally:
        sink.close()


# ── ActivityMeter ────────────────────────────────────────────────


def test_activity_meter_rolling_buckets_and_in_flight() -> None:
    now = [100.0]
    meter = event_log.ActivityMeter(window_s=30, bucket_s=1, clock=lambda: now[0])

    t1 = meter.enter("api", "gh api")
    t_git = meter.enter("git_sync", "git fetch")
    t2 = meter.enter("local", "GET /api/tree")
    snap = meter.snapshot()
    assert snap["bucket_s"] == 1
    assert snap["window_s"] == 30
    assert len(snap["buckets"]) == 30
    assert snap["in_flight"] == {
        "api": 1,
        "git_sync": 1,
        "tool": 0,
        "local": 1,
        "by_tool": {},
        "names": ["gh api", "git fetch", "GET /api/tree"],
    }
    assert snap["tools"] == {}

    meter.leave(t1, outcome="ok", bytes_in=200, bytes_out=50)
    meter.leave(t_git, outcome="ok", bytes_in=500, bytes_out=20)
    meter.leave(t2, outcome="ok", bytes_in=10, bytes_out=1000)

    now[0] = 102.0
    t3 = meter.enter("git_sync", "git fetch")
    meter.leave(t3, outcome="failed", bytes_in=0, bytes_out=0)
    # Healthy link probes do not invent a 4th steady-traffic bar count; failed probes count as errors.
    meter.record("link", outcome="ok")
    meter.record("link", outcome="timeout")

    snap2 = meter.snapshot()
    assert snap2["in_flight"] == {
        "api": 0,
        "git_sync": 0,
        "tool": 0,
        "local": 0,
        "by_tool": {},
        "names": [],
    }
    assert snap2["tools"] == {}
    # Bucket layout: [api_ok, git_sync_ok, error_count, local_count, bytes_in, bytes_out, tool_ok]
    # t=100 sits two seconds behind head t=102 -> index -3; t=102 sits at index -1.
    assert snap2["buckets"][-3] == [1, 1, 0, 1, 710, 1070, 0]
    assert snap2["buckets"][-2] == [0, 0, 0, 0, 0, 0, 0]
    assert snap2["buckets"][-1] == [0, 0, 2, 0, 0, 0, 0]

    # Advancing >= 30 s clears all buckets back to zero for stable idle ETags.
    now[0] = 135.0
    idle = meter.snapshot()
    assert idle["buckets"] == [[0, 0, 0, 0, 0, 0, 0]] * 30

    # snapshot_with_clock returns (snapshot, head_slot, slot_offset_ms) under one lock.
    now[0] = 135.375
    snap_clock, head_slot, offset_ms = meter.snapshot_with_clock()
    assert snap_clock == idle
    assert head_slot == 135
    assert offset_ms == 375

    now[0] = 136.9999
    _snap_edge, head_slot_edge, offset_edge = meter.snapshot_with_clock()
    assert head_slot_edge == 136
    assert 0 <= offset_edge <= 999


def test_activity_meter_active_even_when_event_log_disabled() -> None:
    assert not event_log.enabled()
    now = [200.42]
    event_log.reset_activity_meter(clock=lambda: now[0])

    with event_log.span("subprocess", "gh api", attrs={"host": "api.github.com"}) as sp:
        during, head_slot, offset_ms = event_log.activity_snapshot_with_clock()
        assert during["bucket_s"] == event_log.ACTIVITY_BUCKET_S == 10
        assert during["rate_window_s"] == event_log.ACTIVITY_RATE_WINDOW_S == 10
        assert during["window_s"] == event_log.ACTIVITY_WINDOW_S == 240
        assert head_slot == 20
        assert offset_ms == 420
        assert during["in_flight"]["api"] == 1
        assert during["in_flight"]["git_sync"] == 0
        assert "gh api" in during["in_flight"]["names"]
        sp.set(response_body_bytes=320, request_bytes=40)

    with event_log.span("subprocess", "git fetch", attrs={"args": ["fetch", "origin"]}) as sp_git:
        during_git = event_log.activity_snapshot()
        assert during_git["in_flight"]["git_sync"] == 1
        sp_git.set(stdout_bytes=128)

    # Healthy probe adds zero bar counts; timed-out probe counts in Red Errors.
    with event_log.span("probe", "probe api.github.com:443"):
        pass
    with (
        pytest.raises(TimeoutError),
        event_log.span("probe", "probe api.github.com:443"),
    ):
        raise TimeoutError("timed out")

    after = event_log.activity_snapshot()
    assert after["in_flight"] == {
        "api": 0,
        "git_sync": 0,
        "tool": 0,
        "local": 0,
        "by_tool": {},
        "names": [],
    }
    assert after["tools"] == {}
    assert after["buckets"][-1] == [1, 1, 1, 0, 448, 40, 0]


def test_activity_meter_tracks_tool_channel_per_tool_counts_and_rolling_expiry() -> None:
    now = [100.0]
    meter = event_log.ActivityMeter(window_s=30, bucket_s=10, clock=lambda: now[0])

    tok_fdu = meter.enter("tool", "fdu --view=summary", tool="fdu")
    tok_rg = meter.enter("tool", "rg TODO", tool="rg")
    during = meter.snapshot()
    assert during["in_flight"] == {
        "api": 0,
        "git_sync": 0,
        "tool": 2,
        "local": 0,
        "by_tool": {"fdu": 1, "rg": 1},
        "names": ["fdu --view=summary", "rg TODO"],
    }

    meter.leave(tok_fdu, outcome="ok", bytes_in=4096)
    meter.leave(tok_rg, outcome="failed", bytes_in=128)
    # Cancelled and abandoned tool calls are neither ok nor failures and create no ghost tool stats.
    meter.record("tool", outcome="cancelled", tool="linter")
    meter.record("tool", outcome="abandoned", tool="linter")

    snap1 = meter.snapshot()
    assert snap1["in_flight"]["tool"] == 0
    assert snap1["in_flight"]["by_tool"] == {}
    assert snap1["buckets"][-1] == [0, 0, 1, 0, 4224, 0, 1]
    assert snap1["tools"] == {
        "fdu": {"ok": 1, "errors": 0, "bytes_in": 4096},
        "rg": {"ok": 0, "errors": 1, "bytes_in": 128},
    }

    # Record a newer fdu call in a later bucket, then advance until the first bucket expires.
    now[0] = 120.0
    meter.record("tool", outcome="ok", bytes_in=512, tool="fdu")
    snap2 = meter.snapshot()
    assert snap2["tools"] == {
        "fdu": {"ok": 2, "errors": 0, "bytes_in": 4608},
        "rg": {"ok": 0, "errors": 1, "bytes_in": 128},
    }

    # At t=130 (3 buckets = 30s window covers [110, 120, 130]), t=100 has rolled out.
    now[0] = 130.0
    snap3 = meter.snapshot()
    assert snap3["tools"] == {"fdu": {"ok": 1, "errors": 0, "bytes_in": 512}}
    assert sum(b[6] for b in snap3["buckets"]) == 1
    assert sum(b[2] for b in snap3["buckets"]) == 0

    # Advancing past the full window empties tools completely.
    now[0] = 160.0
    snap4 = meter.snapshot()
    assert snap4["tools"] == {}
    assert snap4["buckets"] == [[0, 0, 0, 0, 0, 0, 0]] * 3


def test_tool_subprocess_spans_meter_stdout_bytes_and_respect_explicit_traffic() -> None:
    now = [400.0]
    event_log.reset_activity_meter(clock=lambda: now[0])

    with event_log.span("subprocess", "fdu --view=summary", attrs={"tool": "fdu"}) as fdu_sp:
        during = event_log.activity_snapshot()
        assert during["in_flight"]["tool"] == 1
        assert during["in_flight"]["by_tool"] == {"fdu": 1}
        assert "fdu --view=summary" in during["in_flight"]["names"]
        fdu_sp.set(stdout_bytes=2048)

    # Explicit traffic="api" keeps the span in API while still recording per-tool stats.
    with event_log.span("subprocess", "gh api", attrs={"tool": "gh", "traffic": "api"}) as gh_sp:
        during_gh = event_log.activity_snapshot()
        assert during_gh["in_flight"]["api"] == 1
        assert during_gh["in_flight"]["tool"] == 0
        assert during_gh["in_flight"]["by_tool"] == {"gh": 1}
        gh_sp.set(stdout_bytes=640)

    after = event_log.activity_snapshot()
    assert after["buckets"][-1] == [1, 0, 0, 0, 2688, 0, 1]
    assert after["tools"] == {
        "fdu": {"ok": 1, "errors": 0, "bytes_in": 2048},
        "gh": {"ok": 1, "errors": 0, "bytes_in": 640},
    }


# ── GET /api/health, ETag 304, and self-observation exclusion ───


def test_api_health_etag_304_and_no_self_observation_loop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "folder"
    root.mkdir()
    (root / "README.md").write_text("# Hi\n", encoding="utf-8")
    state, directory = _state_dir(tmp_path)
    monkeypatch.setenv("METABROWSER_STATE_DIR", str(state))
    server._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]

    now = [500.25]
    event_log.reset_activity_meter(clock=lambda: now[0])
    sink = event_log.EventLog(directory, state)
    try:
        with event_log.installed(sink), TestClient(server.app) as client:
            first = client.get("/api/health")
            assert first.status_code == 200
            etag = first.headers["etag"]
            assert first.headers["x-activity-slot"] == "50"
            assert first.headers["x-activity-slot-offset-ms"] == "250"
            body = first.json()
            assert body["level"] == "online"
            assert body["mode"] == "folder"
            assert body["event_log"]["state"] == "recording"
            assert body["activity"]["bucket_s"] == 10
            assert body["activity"]["rate_window_s"] == 10
            assert body["activity"]["window_s"] == 240
            assert len(body["activity"]["buckets"]) == 24
            assert body["activity"]["buckets"] == [[0, 0, 0, 0, 0, 0, 0]] * 24
            assert body["activity"]["tools"] == {}
            assert body["activity"]["in_flight"]["tool"] == 0
            assert body["activity"]["in_flight"]["by_tool"] == {}

            # Polling /api/health again returns 304 Not Modified, carries fresh server clock
            # headers, and records zero activity!
            now[0] = 500.75
            second = client.get("/api/health", headers={"If-None-Match": etag})
            assert second.status_code == 304
            assert second.headers["x-activity-slot"] == "50"
            assert second.headers["x-activity-slot-offset-ms"] == "750"

            # Opening /api/event-log/view/* also records zero activity and no request span.
            view_resp = client.get("/api/event-log/view/timeline?filter=all")
            assert view_resp.status_code == 200
            now[0] = 510.10
            third = client.get("/api/health", headers={"If-None-Match": etag})
            assert third.status_code == 304
            assert third.headers["x-activity-slot"] == "51"
            assert third.headers["x-activity-slot-offset-ms"] == "100"

            # Verify neither /api/health nor /api/event-log/view/* wrote a request span.
            assert sink.path is not None
            written = [
                json.loads(line)
                for line in sink.path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            names = [r["name"] for r in written if r["kind"] == "request"]
            assert not any("/api/health" in n or "/api/event-log/view" in n for n in names)

            # A real request DOES increment ActivityMeter and invalidates the ETag.
            real = client.get("/api/identity")
            assert real.status_code == 200
            fourth = client.get("/api/health", headers={"If-None-Match": etag})
            assert fourth.status_code == 200
            assert fourth.headers["etag"] != etag
            assert fourth.json()["activity"]["buckets"][-1][3] >= 1
            assert fourth.json()["activity"]["buckets"][-1][5] > 0
    finally:
        sink.close()


# ── Connectivity transitions -> event_log mark + health.update SSE ─


def test_connectivity_transition_emits_event_log_mark_and_sse_health_update(
    tmp_path: Path,
) -> None:
    state, directory = _state_dir(tmp_path)
    sink = event_log.EventLog(directory, state)
    try:
        with event_log.installed(sink):
            coord = ConnectivityCoordinator(manual_offline=False)
            coord.record_failure("api.github.com", "dns_failed")
            coord.record_failure("api.github.com", "dns_failed")
            coord.record_success("api.github.com")
        assert sink.path is not None
        marks = [
            json.loads(line)
            for line in sink.path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        transitions = [
            r
            for r in marks
            if r["kind"] == "connectivity" and r["name"] == "connectivity.transition"
        ]
        assert len(transitions) == 3
        assert transitions[0]["attrs"]["state"] == "degraded"
        assert transitions[0]["attrs"]["host"] == "api.github.com"
        assert transitions[0]["attrs"]["cause"] == "dns_failed"
        assert transitions[1]["attrs"]["state"] == "offline"
        assert transitions[1]["attrs"]["host"] == "api.github.com"
        assert transitions[1]["attrs"]["cause"] == "dns_failed"
        assert transitions[2]["attrs"]["event"] == "recovered"
        assert transitions[2]["attrs"]["state"] == "online"
    finally:
        sink.close()


def test_events_bus_emits_health_update_frame_on_connectivity_transition(tmp_path: Path) -> None:
    root = tmp_path / "watched"
    root.mkdir()
    (root / "a.txt").write_text("hi\n", encoding="utf-8")

    async def scenario() -> None:
        coord = ConnectivityCoordinator(manual_offline=False)
        app = SimpleNamespace(state=SimpleNamespace(connectivity=coord))
        async with build_lifespan(app=cast(Any, app), root_provider=lambda: root):
            bus = app.state.inventory_event_bus
            assert bus is not None
            queue = bus.attach_connection()
            try:
                coord.record_failure("api.github.com", "connect_timeout")
                envelope_deg = await asyncio.wait_for(queue.get(), timeout=2.0)
                assert isinstance(envelope_deg.event, HealthUpdate)
                assert envelope_deg.event.type == "health.update"
                assert envelope_deg.event.level == "degraded"
                assert envelope_deg.event.host == "api.github.com"
                assert envelope_deg.event.cause == "connect_timeout"

                coord.record_failure("api.github.com", "connect_timeout")
                envelope = await asyncio.wait_for(queue.get(), timeout=2.0)
                assert isinstance(envelope.event, HealthUpdate)
                assert envelope.event.type == "health.update"
                assert envelope.event.level == "offline"
                assert envelope.event.host == "api.github.com"
                assert envelope.event.cause == "connect_timeout"

                from metabrowser.events import encode_sse

                frames = list(parse_sse_frames(encode_sse(envelope)))
                assert len(frames) == 1
                assert frames[0]["event"] == "health.update"
                payload = json.loads(frames[0]["data"])
                assert payload["level"] == "offline"
                assert payload["cause"] == "connect_timeout"
            finally:
                bus.detach_connection(queue)

    asyncio.run(scenario())


# ── Live /api/event-log/view/{timeline,slowest,kinds,errors} ─────


def test_live_event_log_views_include_open_spans_and_network_filter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "folder"
    root.mkdir()
    state, directory = _state_dir(tmp_path)
    monkeypatch.setenv("METABROWSER_STATE_DIR", str(state))
    server._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]

    sink = event_log.EventLog(directory, state)
    try:
        with event_log.installed(sink), TestClient(server.app) as client:
            with event_log.span("request", "GET /api/tree") as req:
                req.set(status=200, bytes=100)
            with event_log.span("request", "GET /api/fail") as bad_req:
                bad_req.end("failed", status=502, bytes=10)
            with event_log.span("subprocess", "gh api", attrs={"host": "api.github.com"}) as gh:
                gh.end("timeout", cause="connect_timeout")

            # Start an active in-memory open span that has not yet written an end record.
            live = event_log.begin("job", "mirror.refresh_active", attrs={"key": "demo"})
            try:
                net_timeline = client.get("/api/event-log/view/timeline?filter=network&limit=40")
                assert net_timeline.status_code == 200
                net_rows = net_timeline.json()["rows"]
                net_names = {r["name"] for r in net_rows}
                assert "GET /api/tree" not in net_names
                assert "GET /api/fail" in net_names
                assert "gh api" in net_names
                assert "mirror.refresh_active" in net_names

                all_timeline = client.get("/api/event-log/view/timeline?filter=all&limit=40")
                assert all_timeline.status_code == 200
                all_names = {r["name"] for r in all_timeline.json()["rows"]}
                assert "GET /api/tree" in all_names
                assert "mirror.refresh_active" in all_names

                q_timeline = client.get("/api/event-log/view/timeline?filter=all&q=refresh_active")
                assert q_timeline.status_code == 200
                assert [r["name"] for r in q_timeline.json()["rows"]] == ["mirror.refresh_active"]

                slowest = client.get("/api/event-log/view/slowest?filter=network&limit=10")
                assert slowest.status_code == 200
                assert slowest.json()["view"] == "slowest"

                kinds = client.get("/api/event-log/view/kinds?filter=network&limit=40")
                assert kinds.status_code == 200
                assert kinds.json()["view"] == "kinds"

                errors = client.get("/api/event-log/view/errors?filter=network&limit=40")
                assert errors.status_code == 200
                err_body = errors.json()
                assert err_body["view"] == "errors"
                assert err_body["unfinished"]["total"] >= 1
                assert any(
                    r["name"] == "mirror.refresh_active" for r in err_body["unfinished"]["rows"]
                )
            finally:
                live.end("ok")
    finally:
        sink.close()


def test_filter_network_excludes_local_git_jobs_and_freezes_while_keeping_upstream(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``filter=network`` shares ``event_log.is_network_subprocess`` / ``is_network_job``
    with ``ActivityMeter`` so local ``git`` CLI actions, healthy local background jobs, and
    local browser UI freezes stay out of network views while upstream work stays nested.
    """
    assert event_log.is_network_subprocess("gh api", {"host": "api.github.com"})
    assert event_log.is_network_subprocess("git fetch", {"args": ["fetch", "origin"]})
    assert event_log.is_network_subprocess("git ls-remote", {"args": ["ls-remote", "origin"]})
    assert event_log.is_network_subprocess("git remote", {"args": ["remote", "prune", "origin"]})
    assert not event_log.is_network_subprocess(
        "git remote", {"args": ["remote", "get-url", "origin"]}
    )
    assert not event_log.is_network_subprocess("git remote", {"args": ["remote", "-v"]})
    assert not event_log.is_network_subprocess("git diff", {"args": ["diff", "HEAD"]})
    assert not event_log.is_network_subprocess("git rev-parse", {"args": ["rev-parse", "HEAD"]})
    assert not event_log.is_network_subprocess("git cat-file", {"args": ["cat-file", "-t", "HEAD"]})
    assert event_log.is_network_job("mirror_refresh._pull_job", {"key": "demo", "network": False})
    assert not event_log.is_network_job("git.pulse_prepare", {"key": "demo"})

    root = tmp_path / "folder"
    root.mkdir()
    state, directory = _state_dir(tmp_path)
    monkeypatch.setenv("METABROWSER_STATE_DIR", str(state))
    server._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]

    sink = event_log.EventLog(directory, state)
    try:
        with event_log.installed(sink), TestClient(server.app) as client:
            # Purely local Git CLI subprocesses (both ok and routine exit-128 ref checks).
            with event_log.span("subprocess", "git diff", attrs={"args": ["diff", "HEAD"]}):
                pass
            with event_log.span(
                "subprocess", "git rev-parse", attrs={"args": ["rev-parse", "--verify", "x"]}
            ) as local_miss:
                local_miss.end("failed", exit=128)
            with event_log.span(
                "subprocess", "git remote", attrs={"args": ["remote", "get-url", "origin"]}
            ):
                pass
            # Purely local background jobs.
            with (
                event_log.span("job", "git.pulse_prepare", attrs={"key": "demo"}),
                event_log.span("subprocess", "git for-each-ref", attrs={"args": ["for-each-ref"]}),
            ):
                pass
            with event_log.span("job", "comparison_cache.manifest", attrs={"key": "demo"}):
                pass
            # Local browser freeze and healthy local fetch report.
            event_log.report(
                "end", "render blocked", client="p1", dur_ms=610.0, outcome="ok", attrs={}
            )
            event_log.report(
                "end", "fetch /api/tree", client="p1-1", dur_ms=2500.0, outcome="ok", attrs={}
            )

            # Real network activity: RefreshCoordinator job (network=False), ad-hoc job
            # wrapping gh, git fetch, git remote prune, failed browser fetch, and late wait.
            with event_log.span(
                "job",
                "mirror_refresh.MirrorSession._pull_job",
                attrs={"key": "demo:pull/1", "network": False},
            ):
                with event_log.span("subprocess", "git cat-file", attrs={"args": ["cat-file"]}):
                    pass
                with event_log.span("subprocess", "git fetch", attrs={"args": ["fetch", "origin"]}):
                    pass
            with (
                event_log.span("job", "gh_status.check"),
                event_log.span("subprocess", "gh auth", attrs={"host": "api.github.com"}),
            ):
                pass
            with event_log.span(
                "subprocess", "git remote", attrs={"args": ["remote", "prune", "origin"]}
            ):
                pass
            event_log.report(
                "end",
                "fetch /api/plugin/github/pulls",
                client="p1-2",
                dur_ms=4200.0,
                outcome="failed",
                attrs={},
            )
            event_log.report(
                "end", "wait diff_summary", client="p1", dur_ms=11000.0, outcome="ok", attrs={}
            )

            # ActivityMeter must have counted ONLY the 1 API subprocess (gh auth) and
            # 2 Git Sync subprocesses (git fetch, git remote prune), NEVER local git reads.
            snap = event_log.activity_snapshot()
            api_total = sum(b[0] for b in snap["buckets"])
            git_sync_total = sum(b[1] for b in snap["buckets"])
            assert api_total == 1
            assert git_sync_total == 2

            net_kinds = client.get("/api/event-log/view/kinds?filter=network").json()
            net_names = {entry["name"] for group in net_kinds["kinds"] for entry in group["names"]}
            for excluded in (
                "git diff",
                "git rev-parse",
                "git for-each-ref",
                "git cat-file",
                "git.pulse_prepare",
                "comparison_cache.manifest",
                "render blocked",
                "fetch /api/tree",
                # Delegating wrapper jobs whose remote CLI children are promoted directly.
                "mirror_refresh.MirrorSession._pull_job",
                "gh_status.check",
            ):
                assert excluded not in net_names, f"{excluded} leaked into filter=network"
            for kept in (
                "git fetch",
                "gh auth",
                "git remote",
                "fetch /api/plugin/github/pulls",
                "wait diff_summary",
            ):
                assert kept in net_names, f"{kept} missing from filter=network"
            # Promoted CLI calls still carry their parent wrapper job in `caller`.
            net_rows = client.get("/api/event-log/view/timeline?filter=network").json()["rows"]
            fetch_row = next(r for r in net_rows if r["name"] == "git fetch")
            assert fetch_row["parent"] is None
            assert fetch_row["cli"] == "git fetch origin"
            assert fetch_row["caller"]["job"] == "mirror_refresh.MirrorSession._pull_job"
            auth_row = next(r for r in net_rows if r["name"] == "gh auth")
            assert auth_row["parent"] is None
            assert auth_row["caller"]["job"] == "gh_status.check"
            # Only git remote prune (count=1) survived, not git remote get-url.
            sub_group = next(g for g in net_kinds["kinds"] if g["kind"] == "subprocess")
            remote_row = next(n for n in sub_group["names"] if n["name"] == "git remote")
            assert remote_row["count"] == 1

            # Under filter=all, local git commands, local jobs, and local browser reports appear.
            all_kinds = client.get("/api/event-log/view/kinds?filter=all").json()
            all_names = {entry["name"] for group in all_kinds["kinds"] for entry in group["names"]}
            for present in (
                "git diff",
                "git rev-parse",
                "git for-each-ref",
                "git.pulse_prepare",
                "comparison_cache.manifest",
                "render blocked",
                "fetch /api/tree",
            ):
                assert present in all_names
    finally:
        sink.close()


def test_classify_traffic_and_multi_category_live_view_filtering(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Provider-agnostic ``classify_traffic`` + ``traffic=`` multi-category filtering on
    ``/api/event-log/view/*``: honors explicit ``attrs["traffic"]`` and ``attrs["service"]``,
    separates ``api`` vs ``git_sync`` vs ``local`` vs ``link``, auto-includes ``link``
    whenever any remote category is selected, and excludes ``link`` when only ``local`` is
    selected.
    """
    # Explicit provider-agnostic override beats name/kind heuristics.
    assert event_log.classify_traffic("subprocess", "custom-cli", {"traffic": "api"}) == "api"
    assert (
        event_log.classify_traffic("request", "GET /custom", {"traffic": "git_sync"}) == "git_sync"
    )
    assert event_log.classify_traffic("subprocess", "glab mr list", {}) == "api"
    assert event_log.classify_provider("subprocess", "glab mr list", {}) == "gitlab"
    assert event_log.classify_traffic("job", "plugin.http", {"service": "linear"}) == "api"
    assert event_log.classify_provider("job", "plugin.http", {"service": "linear"}) == "linear"
    assert event_log.classify_traffic("subprocess", "gh api", {}) == "api"
    assert event_log.classify_provider("subprocess", "gh api", {}) == "github"
    assert (
        event_log.classify_traffic("subprocess", "git fetch", {"host": "github.com"}) == "git_sync"
    )
    assert event_log.classify_provider("subprocess", "git fetch", {}) == "git"
    assert (
        event_log.classify_traffic("subprocess", "git remote", {"args": ["remote", "show", "-n"]})
        == "local"
    )
    assert event_log.classify_traffic("subprocess", "git diff", {}) == "local"
    assert event_log.classify_traffic("probe", "probe api.github.com:443", {}) == "link"
    assert event_log.classify_traffic("connectivity", "connectivity.transition", {}) == "link"
    assert event_log.classify_traffic("request", "GET /api/tree", {}) == "local"
    assert event_log.classify_traffic("browser", "render blocked", {}) == "local"
    assert event_log.classify_traffic("loop", "event_loop.turn", {}) == "local"
    assert event_log.classify_traffic("lifecycle", "server.start", {}) == "local"

    root = tmp_path / "folder"
    root.mkdir()
    state, directory = _state_dir(tmp_path)
    monkeypatch.setenv("METABROWSER_STATE_DIR", str(state))
    server._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]

    sink = event_log.EventLog(directory, state)
    try:
        with event_log.installed(sink), TestClient(server.app) as client:
            with event_log.span("request", "GET /api/tree") as req:
                req.set(status=200, bytes=100)
            with event_log.span("subprocess", "gh api", attrs={"host": "api.github.com"}):
                pass
            with event_log.span("subprocess", "git fetch", attrs={"args": ["fetch", "origin"]}):
                pass
            with event_log.span("probe", "probe api.github.com:443"):
                pass
            event_log.mark("connectivity", "connectivity.transition", state="online")

            # API only -> includes gh api + link rows, excludes git fetch and local request.
            api_only = client.get("/api/event-log/view/timeline?traffic=api")
            assert api_only.status_code == 200
            api_body = api_only.json()
            assert api_body["traffic"] == ["api"]
            api_by_name = {r["name"]: r for r in api_body["rows"]}
            assert "gh api" in api_by_name
            assert api_by_name["gh api"]["traffic"] == "api"
            assert api_by_name["gh api"]["provider"] == "github"
            assert "probe api.github.com:443" in api_by_name
            assert api_by_name["probe api.github.com:443"]["traffic"] == "link"
            assert "connectivity.transition" in api_by_name
            assert "git fetch" not in api_by_name
            assert "GET /api/tree" not in api_by_name

            # Git Sync only -> includes git fetch + link rows, excludes gh api and local.
            git_only = client.get("/api/event-log/view/timeline?traffic=git_sync").json()
            git_by_name = {r["name"]: r for r in git_only["rows"]}
            assert "git fetch" in git_by_name
            assert git_by_name["git fetch"]["traffic"] == "git_sync"
            assert git_by_name["git fetch"]["provider"] == "git"
            assert "probe api.github.com:443" in git_by_name
            assert "gh api" not in git_by_name
            assert "GET /api/tree" not in git_by_name

            # Local only -> includes local request, excludes api, git_sync, AND link rows.
            local_only = client.get("/api/event-log/view/timeline?traffic=local").json()
            local_names = {r["name"] for r in local_only["rows"]}
            assert "GET /api/tree" in local_names
            assert "gh api" not in local_names
            assert "git fetch" not in local_names
            assert "probe api.github.com:443" not in local_names
            assert "connectivity.transition" not in local_names

            # Invalid traffic category -> 400 invalid_query.
            bad = client.get("/api/event-log/view/timeline?traffic=bogus")
            assert bad.status_code == 400
            assert bad.json()["code"] == "invalid_query"
    finally:
        sink.close()


def test_activity_meter_honors_explicit_traffic_service_and_excludes_cancelled_from_errors() -> (
    None
):
    """A4: ``ActivityMeter`` honors explicit ``attrs["traffic"]`` / ``attrs["service"]``
    on non-subprocess spans (matching ``classify_traffic``), never double-counts untagged
    ``RefreshCoordinator`` parent jobs, and excludes ``cancelled``/``abandoned`` from Red
    Errors across every traffic category."""

    now = [300.0]
    event_log.reset_activity_meter(clock=lambda: now[0])

    # Non-subprocess API spans carrying explicit service/traffic attrs MUST meter in API.
    with event_log.span("job", "linear.issues.fetch", attrs={"service": "linear"}) as linear_span:
        during = event_log.activity_snapshot()
        assert during["in_flight"]["api"] == 1
        assert "linear.issues.fetch" in during["in_flight"]["names"]
        linear_span.set(response_body_bytes=400, request_bytes=60)

    with event_log.span("job", "forgejo.api", attrs={"traffic": "api"}) as forgejo_span:
        forgejo_span.set(response_body_bytes=120)

    with event_log.span("request", "GET /custom", attrs={"traffic": "api"}) as custom_req:
        custom_req.set(response_body_bytes=80)

    # Untagged RefreshCoordinator parent job wrapping gh api MUST NOT double-count API.
    with (
        event_log.span(
            "job",
            "pull_prefetch._run",
            attrs={"key": "demo:prefetch", "network": True},
        ),
        event_log.span("subprocess", "gh api", attrs={"host": "api.github.com"}),
    ):
        pass

    after_ok = event_log.activity_snapshot()
    # 3 explicit API spans + 1 gh api subprocess = 4 API ok (parent job not double-counted).
    assert after_ok["buckets"][-1] == [4, 0, 0, 0, 600, 60, 0]

    # Cancelled and abandoned spans across api, git_sync, tool, link, and local NEVER count as Red Errors.
    now[0] = 310.0
    for outcome in ("cancelled", "abandoned"):
        with event_log.span("subprocess", "gh api", attrs={"host": "api.github.com"}) as sp:
            sp.end(outcome)
        with event_log.span("subprocess", "git fetch", attrs={"args": ["fetch", "origin"]}) as sp:
            sp.end(outcome)
        with event_log.span("subprocess", "fdu", attrs={"tool": "fdu", "traffic": "tool"}) as sp:
            sp.end(outcome)
        with event_log.span("probe", "probe api.github.com:443") as sp:
            sp.end(outcome)
        with event_log.span("request", "GET /api/tree") as sp:
            sp.end(outcome)

    after_quiet = event_log.activity_snapshot()
    # bucket[2] (Red Errors) MUST be 0; only the 2 quiet local requests accrue in bucket[3].
    assert after_quiet["buckets"][-1] == [0, 0, 0, 2, 0, 0, 0]
    assert after_quiet["tools"] == {}

    # Actual failures (failed, timeout, never_completed) still surface in Red Errors.
    now[0] = 320.0
    for outcome in ("failed", "timeout", "never_completed"):
        with event_log.span("subprocess", "gh api", attrs={"host": "api.github.com"}) as sp:
            sp.end(outcome)
    after_err = event_log.activity_snapshot()
    assert after_err["buckets"][-1][2] == 3


def test_live_views_in_progress_vs_never_completed_and_early_failed_refresh_jobs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A1 & A6 live route verification: ``outcome=in_progress`` vs ``outcome=never_completed``
    are disjoint on ``/api/event-log/view/timeline``, and in-flight/early-failed remote
    refresh jobs stay visible under ``traffic=api`` / ``traffic=git_sync``."""

    root = tmp_path / "folder"
    root.mkdir()
    state, directory = _state_dir(tmp_path)
    monkeypatch.setenv("METABROWSER_STATE_DIR", str(state))
    server._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]

    sink = event_log.EventLog(directory, state)
    try:
        with event_log.installed(sink), TestClient(server.app) as client:
            event_log.report(
                "end",
                "fetch /api/plugin/github/pulls",
                client="page1-1",
                dur_ms=4000.0,
                outcome="never_completed",
                attrs={"path": "/pull/7"},
            )
            with event_log.span(
                "job",
                "mirror_refresh.StoreSession._refresh_job",
                attrs={"key": "demo:mirror", "network": False},
            ) as early_fail:
                early_fail.end("failed", error="offline")

            live_api = event_log.begin(
                "job",
                "pull_prefetch._run",
                attrs={"key": "demo:prefetch", "network": True},
            )
            try:
                in_prog = client.get("/api/event-log/view/timeline?filter=all&outcome=in_progress")
                assert in_prog.status_code == 200
                in_prog_rows = in_prog.json()["rows"]
                assert [r["name"] for r in in_prog_rows] == ["pull_prefetch._run"]
                assert in_prog_rows[0]["outcome"] is None
                assert in_prog_rows[0]["traffic"] == "api"

                never = client.get(
                    "/api/event-log/view/timeline?filter=all&outcome=never_completed"
                )
                assert never.status_code == 200
                never_rows = never.json()["rows"]
                assert [r["name"] for r in never_rows] == ["fetch /api/plugin/github/pulls"]
                assert never_rows[0]["outcome"] == "never_completed"

                api_rows = client.get("/api/event-log/view/timeline?traffic=api").json()["rows"]
                assert any(
                    r["name"] == "pull_prefetch._run" and r["traffic"] == "api" for r in api_rows
                )
                git_rows = client.get("/api/event-log/view/timeline?traffic=git_sync").json()[
                    "rows"
                ]
                assert any(
                    r["name"] == "mirror_refresh.StoreSession._refresh_job"
                    and r["traffic"] == "git_sync"
                    for r in git_rows
                )
                local_rows = client.get("/api/event-log/view/timeline?traffic=local").json()["rows"]
                assert not any(
                    r["name"] in {"pull_prefetch._run", "mirror_refresh.StoreSession._refresh_job"}
                    for r in local_rows
                )
            finally:
                live_api.end("ok")
    finally:
        sink.close()


def test_live_event_log_views_support_traffic_tool_and_tool_filter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "folder"
    root.mkdir()
    state, directory = _state_dir(tmp_path)
    monkeypatch.setenv("METABROWSER_STATE_DIR", str(state))
    server._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]

    sink = event_log.EventLog(directory, state)
    try:
        with event_log.installed(sink), TestClient(server.app) as client:
            with (
                event_log.span("job", "code_analysis.report_job"),
                event_log.span(
                    "subprocess",
                    "fdu",
                    attrs={
                        "tool": "fdu",
                        "traffic": "tool",
                        "provider": "fdu",
                        "plugin": "code-analysis",
                        "args": ["--view=summary", "<root>"],
                    },
                ) as fdu_sp,
            ):
                fdu_sp.set(exit=0, stdout_bytes=1024)
            with event_log.span("subprocess", "gh api", attrs={"args": ["api", "user"]}):
                pass
            with event_log.span("probe", "probe api.github.com:443"):
                pass

            # traffic=tool promotes fdu out of its wrapper job and excludes link probes and gh.
            tool_resp = client.get("/api/event-log/view/timeline?traffic=tool")
            assert tool_resp.status_code == 200
            tool_body = tool_resp.json()
            assert tool_body["traffic"] == ["tool"]
            assert [r["name"] for r in tool_body["rows"]] == ["fdu"]
            assert tool_body["rows"][0]["tool"] == "fdu"
            assert tool_body["rows"][0]["traffic"] == "tool"
            assert tool_body["rows"][0]["parent"] is None
            assert tool_body["rows"][0]["caller"]["job"] == "code_analysis.report_job"

            # ?tool=fdu filters across timeline, slowest, kinds, and errors, echoing query.tool.
            by_fdu = client.get("/api/event-log/view/timeline?tool=fdu")
            assert by_fdu.status_code == 200
            by_fdu_body = by_fdu.json()
            assert by_fdu_body["query"]["tool"] == ["fdu"]
            assert [r["name"] for r in by_fdu_body["rows"]] == ["fdu"]

            # ?tool=gh matches legacy gh subprocess spans without explicit attrs.tool.
            by_gh = client.get("/api/event-log/view/timeline?tool=gh")
            assert by_gh.status_code == 200
            assert [(r["name"], r["tool"]) for r in by_gh.json()["rows"]] == [("gh api", "gh")]

            # Invalid tool ID returns 400 invalid_query.
            bad_tool = client.get("/api/event-log/view/timeline?tool=Bad!Tool")
            assert bad_tool.status_code == 400
            assert bad_tool.json()["code"] == "invalid_query"
    finally:
        sink.close()


# ── R9 Probe Telemetry (StoreSession, ServedPull, ListProbe) ─────


class _FakeMirror:
    def __init__(self, *, fail_probe: bool = True) -> None:
        self.key = "store-1"
        self.canonical_origin = "https://github.com/octo/demo"
        self.display = MirrorDisplay(name="demo", origin=self.canonical_origin, location="~/m")
        self.fail_probe = fail_probe

    async def origin_tip(self, ref: str) -> str | None:
        if self.fail_probe:
            raise OriginProbeError("probe failed", cause="dns_failed")
        return "a" * 40

    async def recorded_freshness(self) -> RecordedFreshness:
        return RecordedFreshness(None, None, None, None)

    async def refresh(self) -> RefreshResult:
        return RefreshResult("succeeded", "2026-12-25T00:00:00Z")

    async def ref_tip(self, ref: str) -> str | None:
        return "a" * 40

    async def refresh_running_elsewhere(self) -> bool:
        return False


def test_r9_store_session_probe_telemetry_flips_health_immediately() -> None:
    async def scenario() -> None:
        coord = ConnectivityCoordinator(manual_offline=False)
        refresh_coord = RefreshCoordinator()
        mirror = _FakeMirror(fail_probe=True)
        session = MirrorSession(
            cast(Any, mirror),
            refresh_coord,
            connectivity=coord,
        )
        session._tip = ("refs/remotes/origin/trunk", "a" * 40)  # pyright: ignore[reportPrivateUsage]
        try:
            with bind_connectivity(coord):
                end = await session._probe("refs/remotes/origin/trunk", 10.0)  # pyright: ignore[reportPrivateUsage]
                assert end == "failed"
                assert session.last_probe_outcome == "failed"
                assert session.last_probe_cause == "dns_failed"
                assert session.last_probe_at is not None
                # Single unprobed transport failure enters degraded in both coordinator and mirror health.
                assert coord.host_state("github.com").state == "degraded"
                assert coord.host_state("github.com").cause == "dns_failed"
                fake_app = SimpleNamespace(
                    state=SimpleNamespace(
                        connectivity=coord,
                        source_mirror=session,
                        refresh_jobs=refresh_coord,
                        checkout_store=None,
                        inventory_runtime=None,
                    )
                )
                health_degraded = await health_payload(fake_app)
                assert health_degraded["level"] == "degraded"
                mirror_degraded = next(
                    s for s in health_degraded["subsystems"] if s["id"] == "mirror"
                )
                assert mirror_degraded["level"] == "degraded"

                # Second consecutive transport failure confirms offline in both coordinator and mirror.
                end_confirm = await session._probe("refs/remotes/origin/trunk", 15.0)  # pyright: ignore[reportPrivateUsage]
                assert end_confirm == "failed"
                assert coord.host_state("github.com").state == "offline"
                assert coord.host_state("github.com").cause == "dns_failed"

                health = await health_payload(fake_app)
                assert health["level"] == "offline"
                assert health["mode"] == "mirror"
                mirror_row = next(s for s in health["subsystems"] if s["id"] == "mirror")
                assert mirror_row["level"] == "offline"
                assert mirror_row["consecutive_failures"] >= 1

                # Recovery on next probe heals both ConnectivityCoordinator and mirror health.
                mirror.fail_probe = False
                end2 = await session._probe("refs/remotes/origin/trunk", 20.0)  # pyright: ignore[reportPrivateUsage]
                assert end2 in {"unchanged", "held"}
                assert session.last_probe_outcome == "ok"
                assert session.last_probe_cause is None
                assert coord.host_state("github.com").state == "online"
        finally:
            await refresh_coord.aclose()

    asyncio.run(scenario())


def _sample_pull_record() -> PullRecord:
    return PullRecord(
        schema_version=PULL_RECORD_SCHEMA,
        source="https://github.com/octo/demo",
        number=1,
        reader="gh:octocat",
        fetched_at="2026-12-25T00:00:00Z",
        etags={},
        pull=PullRequest(
            number=1,
            title="Test",
            body="",
            body_truncated=False,
            state="open",
            draft=False,
            merged=False,
            merged_by=None,
            commits=1,
            merge_commit_sha=None,
            author="octocat",
            created_at="2026-12-25T00:00:00Z",
            updated_at="2026-12-25T00:00:00Z",
            merged_at=None,
            closed_at=None,
            base=PullSide(ref="main", sha="1" * 40, repository="octo/demo"),
            head=PullSide(ref="feat", sha="2" * 40, repository="octo/demo"),
            labels=(),
            html_url="https://github.com/octo/demo/pull/1",
        ),
        issue_comments=(),
        reviews=(),
        review_comments=(),
        comparison=None,
        truncated=Truncation(
            issue_comments=False,
            reviews=False,
            review_comments=False,
            text=False,
        ),
        unavailable={},
    )


def test_r9_github_probes_and_provider_health_summary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gh_budget.forget()
    gh_status.forget_github_status()

    async def scenario() -> None:
        clock_s = [1_766_620_800.0]
        coord = ConnectivityCoordinator(
            manual_offline=False,
            wall_time=lambda: clock_s[0],
            monotonic=lambda: clock_s[0],
        )
        refresh_coord = RefreshCoordinator()
        repo = ListedRepository(home=tmp_path, slug="octo-demo", owner="octo", repo="demo")
        served_set = ServedPulls(repo)
        pull = ServedPull(published=repo, number=1, fetched_at="2026-12-25T00:00:00Z")
        served_set._keep(pull)  # pyright: ignore[reportPrivateUsage]

        async def fail_pull_probe(*_args: Any, **_kwargs: Any) -> Any:
            raise PullDataError("network_error", "dial tcp: lookup api.github.com: no such host")

        monkeypatch.setattr(pulls, "probe_pull_request", fail_pull_probe)
        provider = GithubProvider()
        fake_app = SimpleNamespace(
            state=SimpleNamespace(
                connectivity=coord,
                source_mirror=None,
                refresh_jobs=refresh_coord,
                checkout_store=None,
            )
        )
        ctx = ProviderHealthContext(
            app=fake_app,
            connectivity=coord,
            mode="checkout",
            repository_url="https://github.com/octo/demo",
        )
        with bind_connectivity(coord):
            await pull._probe(_sample_pull_record(), None, None)  # pyright: ignore[reportPrivateUsage]
            assert pull.last_probe_outcome == "failed"
            assert pull.last_probe_cause == "dns_failed"
            assert pull.last_probe_at is not None
            # Single unprobed transport failure enters degraded; a second confirms offline.
            assert coord.host_state(network_cause.GITHUB_API_HOST).state == "degraded"
            await pull._probe(_sample_pull_record(), None, None)  # pyright: ignore[reportPrivateUsage]
            assert coord.host_state(network_cause.GITHUB_API_HOST).state == "offline"

            summary_offline = provider.health_summary(ctx)
            assert summary_offline is not None
            assert summary_offline["id"] == "github"
            assert summary_offline["level"] == "offline"
            assert summary_offline["consecutive_failures"] >= 2

            # Advance past the offline backoff (10s for 2nd failure) so ListProbe gets the
            # half-open canary, fails with rate_limited, records telemetry, and updates
            # ConnectivityCoordinator.
            clock_s[0] += 15.0
            lp = pull_list_probe.list_probe(refresh_coord, repo.source)

            async def fail_list_ask(*_args: Any, **_kwargs: Any) -> Any:
                raise PullDataError("rate_limited", "API rate limit exceeded")

            monkeypatch.setattr(lp, "_ask", fail_list_ask)
            await lp._run(repo)  # pyright: ignore[reportPrivateUsage]
            assert lp.last_probe_outcome == "failed"
            assert lp.last_probe_cause == "rate_limited"
            assert lp.last_probe_at is not None

            summary_degraded = provider.health_summary(ctx)
            assert summary_degraded is not None
            assert summary_degraded["level"] == "degraded"
            assert summary_degraded["consecutive_failures"] >= 2

            # Rate-limit hold surfaces degraded with reset_at once host recovers.
            coord.record_success(network_cause.GITHUB_API_HOST)
            reset = (datetime.now(UTC) + timedelta(minutes=15)).strftime("%Y-%m-%dT%H:%M:%SZ")
            gh_budget.hold(reset, now=datetime.now(UTC))
            summary_rl = provider.health_summary(ctx)
            assert summary_rl is not None
            assert summary_rl["level"] == "degraded"
            assert summary_rl["reset_at"] == reset

            # Manual offline surfaces offline cleanly.
            coord.set_manual_offline(True)
            summary_manual = provider.health_summary(ctx)
            assert summary_manual is not None
            assert summary_manual["level"] == "offline"
        await refresh_coord.aclose()

    try:
        asyncio.run(scenario())
    finally:
        gh_budget.forget()
        gh_status.forget_github_status()


# ── CheckoutStore pre-adoption visibility ────────────────────────


def test_checkout_store_pre_adoption_states_in_health(tmp_path: Path) -> None:
    async def scenario() -> None:
        coord = ConnectivityCoordinator(manual_offline=False)
        refresh_coord = RefreshCoordinator()
        store = CheckoutStore(
            tmp_path,
            refresh_coord,
            serving=True,
            connectivity=coord,
        )
        fake_app = SimpleNamespace(
            state=SimpleNamespace(
                connectivity=coord,
                source_mirror=None,
                refresh_jobs=refresh_coord,
                checkout_store=store,
                inventory_runtime=None,
            )
        )
        # Before open finishes: acquiring
        acquiring = await health_payload(fake_app)
        assert acquiring["mode"] == "checkout"
        row_acq = next(s for s in acquiring["subsystems"] if s["id"] == "checkout_store")
        assert row_acq["level"] == "online"
        assert row_acq["refreshing"] is True

        # After acquisition fails before adoption: absent with reason + next_retry_at
        store._opened = True  # pyright: ignore[reportPrivateUsage]
        cast(Any, store)._origin = SimpleNamespace(
            source=None,
            home=None,
            address="https://github.com/octo/demo",
            absent=None,
        )
        store._failed("network_error", None)  # pyright: ignore[reportPrivateUsage]
        absent = await health_payload(fake_app)
        assert absent["level"] == "offline"
        row_abs = next(s for s in absent["subsystems"] if s["id"] == "checkout_store")
        assert row_abs["level"] == "offline"
        assert row_abs["reset_at"] is not None
        assert row_abs["consecutive_failures"] == 1
        await refresh_coord.aclose()

    asyncio.run(scenario())


# ── Review A regressions (A2, A6, A12) ───────────────────────────


def test_github_provider_ignores_expired_pull_rate_limit_and_keeps_latest_future_reset(
    tmp_path: Path,
) -> None:
    """A2: An expired ``pull.last["reset_at"]`` must not latch GitHub health to ``degraded``."""
    gh_budget.forget()
    gh_status.forget_github_status()

    async def scenario() -> None:
        coord = ConnectivityCoordinator(manual_offline=False)
        refresh_coord = RefreshCoordinator()
        repo = ListedRepository(home=tmp_path, slug="octo-demo", owner="octo", repo="demo")
        served_set = ServedPulls(repo)
        now = datetime.now(UTC)
        past_reset = (now - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        expired_pull = ServedPull(published=repo, number=1, fetched_at="2026-12-25T00:00:00Z")
        expired_pull.last = {
            "outcome": "rate_limited",
            "message": "GitHub API rate limit exceeded",
            "at": past_reset,
            "reset_at": past_reset,
        }
        served_set._keep(expired_pull)  # pyright: ignore[reportPrivateUsage]

        mirror = _FakeMirror(fail_probe=False)
        mirror_sess = MirrorSession(
            cast(Any, mirror),
            refresh_coord,
            connectivity=coord,
            pull_requests=served_set,
        )
        provider = GithubProvider()
        fake_app = SimpleNamespace(
            state=SimpleNamespace(
                connectivity=coord,
                source_mirror=mirror_sess,
                refresh_jobs=refresh_coord,
                checkout_store=None,
            )
        )
        ctx = ProviderHealthContext(
            app=fake_app,
            connectivity=coord,
            mode="mirror",
            repository_url="https://github.com/octo/demo",
        )
        summary_expired = provider.health_summary(ctx)
        assert summary_expired is not None
        assert summary_expired["level"] == "online"
        assert summary_expired["reset_at"] is None

        # When multiple held pulls carry future reset_at stamps, keep the latest future one.
        soon_reset = (now + timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
        later_reset = (now + timedelta(minutes=25)).strftime("%Y-%m-%dT%H:%M:%SZ")
        pull_soon = ServedPull(published=repo, number=2, fetched_at="2026-12-25T00:00:00Z")
        pull_soon.last = {
            "outcome": "rate_limited",
            "message": "GitHub API rate limit exceeded",
            "at": past_reset,
            "reset_at": soon_reset,
        }
        pull_later = ServedPull(published=repo, number=3, fetched_at="2026-12-25T00:00:00Z")
        pull_later.last = {
            "outcome": "rate_limited",
            "message": "GitHub API rate limit exceeded",
            "at": past_reset,
            "reset_at": later_reset,
        }
        served_set._keep(pull_soon)  # pyright: ignore[reportPrivateUsage]
        served_set._keep(pull_later)  # pyright: ignore[reportPrivateUsage]

        summary_future = provider.health_summary(ctx)
        assert summary_future is not None
        assert summary_future["level"] == "degraded"
        assert summary_future["reset_at"] == later_reset
        await refresh_coord.aclose()

    try:
        asyncio.run(scenario())
    finally:
        gh_budget.forget()
        gh_status.forget_github_status()


def test_mirror_and_checkout_store_clear_degraded_outcome_and_sync_adopted_session_on_recovery(
    tmp_path: Path,
) -> None:
    """A6: Degraded refresh outcomes clear after recovery/healthy probe, and
    ``CheckoutStore.health_snapshot()`` syncs its adopted session's connectivity epoch.
    """

    class _DegradedMirror(_FakeMirror):
        async def recorded_freshness(self) -> RecordedFreshness:
            return RecordedFreshness(
                last_fetch_at="2026-12-25T08:00:00Z",
                last_operation="refresh",
                last_outcome="server_error",
                last_outcome_at="2026-12-25T09:00:00Z",
            )

    async def scenario() -> None:
        wall = [datetime(2026, 12, 25, 9, 1, 0, tzinfo=UTC).timestamp()]
        mono = [100.0]
        coord = ConnectivityCoordinator(
            manual_offline=False,
            monotonic=lambda: mono[0],
            wall_time=lambda: wall[0],
        )
        refresh_coord = RefreshCoordinator()
        mirror = _DegradedMirror(fail_probe=False)
        session = MirrorSession(cast(Any, mirror), refresh_coord, connectivity=coord)
        session._recorded = await mirror.recorded_freshness()  # pyright: ignore[reportPrivateUsage]
        try:
            # Before recovery, server_error surfaces as degraded.
            fake_mirror_app = SimpleNamespace(
                state=SimpleNamespace(
                    connectivity=coord,
                    source_mirror=session,
                    refresh_jobs=refresh_coord,
                    checkout_store=None,
                    inventory_runtime=None,
                )
            )
            before = await health_payload(fake_mirror_app)
            mirror_before = next(s for s in before["subsystems"] if s["id"] == "mirror")
            assert mirror_before["level"] == "degraded"
            assert mirror_before["consecutive_failures"] == 1

            # Trigger failures then recover at 09:05 -> mirror clears degraded outcome & failures.
            coord.record_failure("github.com", "connect_timeout")
            session._consecutive_failures = 3  # pyright: ignore[reportPrivateUsage]
            session.last_probe_outcome = "failed"
            session.last_probe_at = "2026-12-25T09:01:00Z"
            wall[0] = datetime(2026, 12, 25, 9, 5, 0, tzinfo=UTC).timestamp()
            mono[0] = 340.0
            coord.record_success("github.com")

            after = await health_payload(fake_mirror_app)
            mirror_after = next(s for s in after["subsystems"] if s["id"] == "mirror")
            assert mirror_after["level"] == "online"
            assert mirror_after["consecutive_failures"] == 0

            # Now test CheckoutStore adopting a session with stale failure counters before recovery.
            session2 = MirrorSession(cast(Any, mirror), refresh_coord, connectivity=coord)
            session2._recorded = await mirror.recorded_freshness()  # pyright: ignore[reportPrivateUsage]
            session2._consecutive_failures = 3  # pyright: ignore[reportPrivateUsage]
            session2.last_probe_outcome = "failed"
            session2.last_probe_at = "2026-12-25T09:04:00Z"
            store = CheckoutStore(tmp_path, refresh_coord, serving=True, connectivity=coord)
            store._opened = True  # pyright: ignore[reportPrivateUsage]
            cast(Any, store)._origin = SimpleNamespace(
                source=None,
                home=None,
                address="https://github.com/octo/demo",
                absent=None,
            )
            store.session = session2

            # Advance connectivity epoch via failure -> recovery at 09:10 without touching session2.
            coord.record_failure("github.com", "connect_timeout")
            wall[0] = datetime(2026, 12, 25, 9, 10, 0, tzinfo=UTC).timestamp()
            mono[0] = 640.0
            coord.record_success("github.com")

            snap = store.health_snapshot()
            assert snap is not None
            assert snap["consecutive_failures"] == 0

            fake_checkout_app = SimpleNamespace(
                state=SimpleNamespace(
                    connectivity=coord,
                    source_mirror=None,
                    refresh_jobs=refresh_coord,
                    checkout_store=store,
                    inventory_runtime=None,
                )
            )
            checkout_health = await health_payload(fake_checkout_app)
            cs_row = next(s for s in checkout_health["subsystems"] if s["id"] == "checkout_store")
            assert cs_row["level"] == "online"
            assert cs_row["consecutive_failures"] == 0
        finally:
            await refresh_coord.aclose()

    asyncio.run(scenario())


def test_live_event_log_views_do_not_fall_back_to_prior_segment_when_served_logging_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A12: When a served process turns logging off, live views do not show an earlier server's
    segment unless explicitly requested via ``?file=``, while one-shot CLI still falls back.
    """
    from metabrowser import event_log_route

    state, directory = _state_dir(tmp_path)
    prior_name = "events-20261119T210201Z-p4242-000.jsonl"
    fixture = REPO_ROOT / "tests" / "fixtures" / "event-log" / prior_name
    home.write_private_file_atomic(
        state, f"{event_log.EVENTS_DIRECTORY}/{prior_name}", fixture.read_bytes()
    )

    # Served mode with logging turned off -> no fallback to prior server's file.
    monkeypatch.setattr(
        event_log,
        "_state",
        event_log._ProcessState(  # pyright: ignore[reportPrivateUsage]
            role="served",
            policy="disabled",
            policy_source="environment",
            off_reason="METABROWSER_EVENT_LOG turns it off",
        ),
    )
    status_off, body_off = event_log_route.read_live_view(
        "timeline", {}, state=state, directory=directory
    )
    assert status_off == 200
    assert body_off["file"] is None
    assert body_off["rows"] == []

    # Explicit `?file=` still inspects that file even when served logging is off.
    status_explicit, body_explicit = event_log_route.read_live_view(
        "timeline", {"file": prior_name}, state=state, directory=directory
    )
    assert status_explicit == 200
    assert body_explicit["file"] == prior_name
    assert len(body_explicit["rows"]) > 0

    # One-shot mode (`metab api`) still falls back to the latest segment on disk.
    monkeypatch.setattr(
        event_log,
        "_state",
        event_log._ProcessState(role="one_shot"),  # pyright: ignore[reportPrivateUsage]
    )
    status_oneshot, body_oneshot = event_log_route.read_live_view(
        "timeline", {}, state=state, directory=directory
    )
    assert status_oneshot == 200
    assert body_oneshot["file"] == prior_name
    assert len(body_oneshot["rows"]) > 0


# ── SSR #nav-network-btn markup & shell-tools ordering ───────────


def test_ssr_header_nav_network_button_and_shell_tools_bundle(tmp_path: Path) -> None:
    root = tmp_path / "shell"
    root.mkdir()
    (root / "README.md").write_text("# Hello\n", encoding="utf-8")
    server._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]

    with TestClient(server.app) as client:
        html = client.get("/view/").text

    # Exact ordering inside .app-header:
    #   Left group:  #header-home -> #root-details
    #   Right group: #nav-network-btn -> #settings-control
    # Refresh (`#nav-refresh`) lives inside `#network-status-panel` (mounted by
    # health-status.js immediately right of Work offline), not in `.app-header`.
    idx_home = html.index('id="header-home"')
    idx_info = html.index('id="root-details"')
    idx_network = html.index('id="nav-network-btn"')
    idx_settings = html.index('id="settings-control"')
    assert idx_home < idx_info < idx_network < idx_settings
    assert 'id="nav-refresh"' not in html

    # Exact SSR attributes, meter on the left + sculpted CLOUD_SVG on the right, 8 meter spans
    btn_match = re.search(r'<button[^>]*id="nav-network-btn"[^>]*>.*?</button>', html, re.DOTALL)
    assert btn_match is not None
    btn_html = btn_match.group(0)
    assert 'class="icon-btn nav-network-btn"' in btn_html
    assert 'data-health="online"' in btn_html
    assert 'aria-label="Network and logs (online)"' in btn_html
    assert 'aria-haspopup="true"' in btn_html
    assert 'aria-expanded="false"' in btn_html
    assert 'aria-controls="network-status-panel"' in btn_html
    assert 'data-tip-text="Network and logs"' in btn_html
    assert CLOUD_SVG in btn_html
    assert 'class="nav-network-cloud-body"' in CLOUD_SVG
    assert 'class="nav-network-cloud-slash"' in CLOUD_SVG
    assert btn_html.index('class="nav-network-meter"') < btn_html.index('class="nav-network-icon"')
    assert btn_html.count('<span class="nav-network-bar"></span>') == 8

    # health-status.js is placed directly before refresh-plan.js in shell-tools (on-demand)
    bundles_match = re.search(
        r"window\.METABROWSER_ASSET_BUNDLES\s*=\s*(\{.*?\});</script>", html, re.DOTALL
    )
    assert bundles_match is not None
    bundles = json.loads(bundles_match.group(1))
    shell_srcs = [entry["src"].split("?", 1)[0] for entry in bundles["shell-tools"]]
    idx_health_js = shell_srcs.index("/static/health-status.js")
    idx_refresh_js = shell_srcs.index("/static/refresh-plan.js")
    assert idx_health_js + 1 == idx_refresh_js


def test_api_health_exposes_per_host_probe_summary_and_recent_transitions() -> None:
    """mb-w67y + mb-r99f: GET /api/health exposes connectivity.recent_transitions and
    connectivity.hosts[host].probe alongside probe-aware degraded/online transitions."""

    wall = [datetime(2026, 12, 25, 12, 0, 0, tzinfo=UTC).timestamp()]
    mono = [100.0]
    coord = ConnectivityCoordinator(
        manual_offline=False,
        wall_time=lambda: wall[0],
        monotonic=lambda: mono[0],
        jitter_rng=lambda: 0.5,
    )
    reachable_probe = network_cause.ProbeResult(
        host="api.github.com",
        port=443,
        via_proxy=False,
        verdict="reachable",
        dns_ms=4.5,
        attempts=(network_cause.Attempt("140.82.112.6", "connected", 55.0),),
        timeout_s=3.0,
        control=None,
        at=100.0,
        at_wall="2026-12-25T12:00:00Z",
    )
    fake_app = SimpleNamespace(
        state=SimpleNamespace(
            connectivity=coord,
            source_mirror=None,
            refresh_jobs=None,
            checkout_store=None,
            inventory_runtime=None,
        )
    )

    async def scenario() -> None:
        coord.record_failure(
            "api.github.com",
            "connect_timeout",
            probe=reachable_probe,
            detail="TLS handshake timeout",
        )
        degraded_payload = await health_payload(fake_app)
        assert degraded_payload["level"] == "degraded"
        conn = degraded_payload["connectivity"]
        assert conn["state"] == "degraded"
        host_entry = conn["hosts"]["api.github.com"]
        assert host_entry["state"] == "degraded"
        assert host_entry["cause"] == "connect_timeout"
        assert host_entry["consecutive_failures"] == 1
        assert host_entry["next_probe_at"] is not None
        assert host_entry["probe"] == {
            "target": "api.github.com:443",
            "verdict": "reachable",
            "reachable": True,
            "latency_ms": 55.0,
            "probed_at": "2026-12-25T12:00:00Z",
        }
        assert len(conn["recent_transitions"]) == 1
        assert conn["recent_transitions"][0]["from_state"] == "online"
        assert conn["recent_transitions"][0]["to_state"] == "degraded"
        assert conn["recent_transitions"][0]["detail"] == "TLS handshake timeout"
        assert conn["recent_transitions"][0]["probe"]["reachable"] is True

        wall[0] += 6.0
        mono[0] += 6.0
        coord.record_success("api.github.com", probe=reachable_probe)
        recovered_payload = await health_payload(fake_app)
        assert recovered_payload["level"] == "online"
        rec_transitions = recovered_payload["connectivity"]["recent_transitions"]
        assert len(rec_transitions) == 2
        assert rec_transitions[-1]["from_state"] == "degraded"
        assert rec_transitions[-1]["to_state"] == "online"
        assert rec_transitions[-1]["duration_s"] == pytest.approx(6.0)

    asyncio.run(scenario())
