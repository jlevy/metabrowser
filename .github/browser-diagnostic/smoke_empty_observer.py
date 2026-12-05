"""The stock observer can select zero gestures while native capture succeeds."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

replay = Path(__file__).with_name("replay_observer.py")
with tempfile.TemporaryDirectory() as scratch:
    stem = Path(scratch) / "empty-observer"
    raw = {
        "measurement_run_id": "mock-empty",
        "interactions": 0,
        "interaction_p95_ms": None,
        "interaction_p50_ms": None,
        "interaction_max_ms": 0,
        "animation_frames": 0,
        "animation_frame_max_ms": 0,
    }
    side = {
        "status": "retained",
        "invalid_reasons": [],
        "trace": {"events_dropped": 0},
        "clock_alignment": {"status": "aligned", "trace_pid": 1, "trace_tid": 2},
        "page": {"entries_dropped": 0, "entries": []},
        "target": {"backendNodeId": 1, "frameId": "frame"},
        "standard_profile": {
            "measurement_run_id": "mock-empty",
            "interaction_percentile_scope": "all",
            "interaction_samples_retained": 0,
            "interactions": 0,
            "profile_started_at_ms": 0,
            "profile_snapshot_started_ms": 1,
            "profile_snapshot_finished_ms": 2,
        },
    }
    stem.with_suffix(".json").write_text(json.dumps(raw))
    stem.with_suffix(".json.frame-trace.json").write_text(json.dumps(side))
    stem.with_suffix(".json.trace.jsonl").write_text("")
    subprocess.run([sys.executable, str(replay), str(stem)], check=True)
    result = json.loads(stem.with_suffix(".analysis.json").read_text())
    assert result["groups"] == 0
    assert all(event is None for event in result["percentile_events"].values())
    raw["interactions"] = 1
    stem.with_suffix(".json").write_text(json.dumps(raw))
    failure = subprocess.run([sys.executable, str(replay), str(stem)], capture_output=True)
    assert failure.returncode and b"group count" in failure.stderr
