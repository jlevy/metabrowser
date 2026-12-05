"""Small synthetic replay proof, not a browser capability calibration."""
from __future__ import annotations

import ast
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
for filename in ("replay_receipts.py", "server/browser_probe.py"):
    ast.parse((HERE / filename).read_text())
spec = importlib.util.spec_from_file_location("receipt_replay", HERE / "replay_receipts.py")
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
directory = HERE / "smoke-fixture"
directory.mkdir(exist_ok=True)
stem = directory / "synthetic"
receipts, observed, rows = [], [], []
for ordinal, duration in enumerate((8, 16, 28), 1):
    start = ordinal * 20
    stamp = 1_000_000 + start * 1000
    local = f"native-{ordinal}"
    receipts.append({"ordinal": ordinal, "name": "click", "timestamp_ms": start, "received_ms": start + 0.5, "trusted": True, "target_is_sentinel": True})
    if duration >= 16:
        observed.append({"name": "click", "interactionId": ordinal, "startTime": start, "processingStart": start + 0.5, "processingEnd": start + 1, "target_is_sentinel": True, "duration": round(duration / 8) * 8, "observation_source": "callback", "observed_at_ms": start + duration + 1})
    data = {"nodeId": 7, "frame": "frame", "interactionId": ordinal, "type": "click", "timeStamp": start, "processingStart": start + 0.5, "processingEnd": start + 1, "duration": duration}
    typed = {"node_id": 7, "frame": "frame", "interaction_id": ordinal, "type": "CLICK_EVENT"}
    rows.extend([
        {"name": "EventTiming", "ph": "b", "ts": stamp, "id": ordinal, "args": {"data": data}},
        {"name": "EventTiming", "ph": "e", "ts": stamp + duration * 1000, "id": ordinal},
        {"name": "EventProcessing", "ph": "b", "ts": stamp + 500, "id2": {"local": local}, "args": {"event_timing": typed}},
        {"name": "EventProcessing", "ph": "e", "ts": stamp + 1000, "id2": {"local": local}},
        {"name": "EventEndTime", "ph": "n", "ts": stamp + duration * 1000, "id2": {"local": local}},
        {"name": "EventPresentation", "ph": "n", "ts": stamp + duration * 1000, "id2": {"local": local}},
    ])
for row in rows:
    row.update(pid=1, tid=2)
    row.setdefault("args", {})
side = {"status": "retained", "invalid_reasons": [], "trace": {"events_dropped": 0}, "clock_alignment": {"status": "aligned", "trace_pid": 1, "trace_tid": 2, "offset_us": 1_000_000}, "target": {"backendNodeId": 7, "frameId": "frame"}, "page": {"entries_dropped": 0, "receipts_dropped": 0, "receipts": receipts, "entries": observed}, "standard_profile": {"measurement_run_id": "mock", "profile_started_at_ms": 0, "profile_snapshot_started_ms": 100}}
side["standard_profile"].update(profile_snapshot_finished_ms=100.01, interaction_percentile_scope="all", interaction_samples_retained=2, interactions=2)
Path(str(stem) + ".json.frame-trace.json").write_text(json.dumps(side))
Path(str(stem) + ".json").write_text(json.dumps({"measurement_run_id": "mock", "interaction_inputs": 3, "interactions": 2, "interaction_p50_ms": 32, "interaction_p95_ms": 32, "interaction_max_ms": 32, "animation_frames": 0, "animation_frame_max_ms": 0}))
trace_path = Path(str(stem) + ".json.trace.jsonl")
trace_path.write_text("\n".join(map(json.dumps, rows)) + "\n")
result = module.replay(stem)
assert result["population"] == 3
assert result["exact_percentiles_ms"]["95"] == 28
assert not result["gestures"][0]["selected"]["observer_selected"]
assert all(g["selected"]["processing_verified"] for g in result["gestures"])
trace_path.write_text("\n".join(map(json.dumps, rows[6:])) + "\n")
try:
    module.replay(stem)
except ValueError:
    pass
else:
    raise AssertionError("A missing below-threshold native click must refuse all-input replay")
trace_path.write_text("\n".join(map(json.dumps, rows)) + "\n")
(HERE / "smoke-replay.json").write_text(json.dumps({"status": "passed", "checks": ["all three inputs retained while observer selects two", "native endpoint and typed processing joins", "fixed-population p95", "missing below-threshold native event refuses attribution"], "synthetic_only": True}, indent=2) + "\n")
print("Synthetic replay checks passed; browser capability remains untested.")
