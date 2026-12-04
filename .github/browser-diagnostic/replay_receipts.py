"""Join ALL trusted clicks to native gestures, independently of observer selection.

Run through uv; input is one capture stem, without the .json suffix. Endpoint
semantics are inherited from exp-144, with ambiguous joins refusing attribution.
"""
from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any


def percentile(values: list[float], fraction: float) -> float | None:
    return sorted(values)[min(len(values) - 1, math.floor(len(values) * fraction))] if values else None


def one(values: list[Any], label: str) -> Any:
    if len(values) != 1:
        raise ValueError(f"{label}: expected one, found {len(values)}")
    return values[0]


def replay(stem: Path) -> dict[str, Any]:
    side = json.loads(Path(str(stem) + ".json.frame-trace.json").read_text())
    raw = json.loads(Path(str(stem) + ".json").read_text())
    assert side["status"] == "retained" and not side["invalid_reasons"]
    assert side["trace"]["events_dropped"] == 0
    align, page, target, profile = (side[key] for key in ("clock_alignment", "page", "target", "standard_profile"))
    assert align["status"] == "aligned" and page["entries_dropped"] == page["receipts_dropped"] == 0
    assert raw["measurement_run_id"] == profile["measurement_run_id"]
    cutoff = profile["profile_snapshot_started_ms"]
    start = profile["profile_started_at_ms"]
    receipts = [r for r in page["receipts"] if start <= r["received_ms"] < cutoff]
    assert len(receipts) == raw["interaction_inputs"], "Trusted receipt population differs from shipped input counter"
    rows = [r for r in map(json.loads, Path(str(stem) + ".json.trace.jsonl").read_text().splitlines())
            if (r.get("pid"), r.get("tid")) == (align["trace_pid"], align["trace_tid"])]
    native: dict[tuple[int, str], list[dict[str, Any]]] = defaultdict(list)
    typed: dict[tuple[int, str], list[dict[str, Any]]] = defaultdict(list)
    timing_end, processing_end, terminals = set(), set(), set()
    for row in rows:
        name, phase, stamp = row["name"], row["ph"], row["ts"]
        data, td = row.get("args", {}).get("data", {}), row.get("args", {}).get("event_timing", {})
        local = row.get("id2", {}).get("local")
        if name == "EventTiming" and phase == "b" and data.get("nodeId") == target["backendNodeId"] and data.get("frame") == target["frameId"] and data.get("interactionId"):
            native[data["interactionId"], data["type"]].append(row)
        if name == "EventTiming" and phase == "e":
            timing_end.add((row["id"], stamp))
        if name == "EventProcessing" and phase in ("b", "n") and td.get("node_id") == target["backendNodeId"] and td.get("frame") == target["frameId"] and td.get("interaction_id"):
            kind = td["type"].removesuffix("_EVENT").lower().replace("_", "")
            typed[td["interaction_id"], kind].append(row)
        if name == "EventProcessing" and phase == "e":
            processing_end.add((local, stamp))
        if name in ("EventEndTime", "EventPresentation", "EventFallbackTime"):
            terminals.add((name, local, stamp))
    gestures, used = [], set()
    for receipt in receipts:
        assert receipt["trusted"] and receipt["target_is_sentinel"] and receipt["name"] == "click"
        click = one([event for (iid, kind), events in native.items() if kind == "click" for event in events
                     if abs(event["args"]["data"]["timeStamp"] - receipt["timestamp_ms"]) < 0.21], "receipt/native click")
        iid = click["args"]["data"]["interactionId"]
        assert iid not in used, "Two trusted clicks joined to one gesture"
        used.add(iid)
        events = []
        for (event_iid, kind), candidates in native.items():
            if event_iid != iid:
                continue
            event = one(candidates, "gesture event")
            data, ts = event["args"]["data"], event["ts"]
            end = ts + round(data["duration"] * 1000)
            assert (event["id"], end) in timing_end
            assert abs((ts - align["offset_us"]) / 1000 - data["timeStamp"]) < 1.1
            ps = ts + round(1000 * (data["processingStart"] - data["timeStamp"]))
            pe = ts + round(1000 * (data["processingEnd"] - data["timeStamp"]))
            proc = one([p for p in typed[iid, kind] if abs(p["ts"] - ps) <= 2], "typed processing")
            local = proc["id2"]["local"]
            assert ("EventEndTime", local, end) in terminals
            valid_processing = (proc["ph"] == "n" and abs(pe - ps) <= 2) or any((local, pe + delta) in processing_end for delta in (-1, 0, 1))
            if ("EventFallbackTime", local, end) in terminals or proc["args"].get("fallback_reason") not in ("None", None) or proc["args"].get("fallback_time"):
                endpoint = "fallback"
            elif ("EventPresentation", local, end) in terminals:
                endpoint = "presentation-feedback"
            else:
                endpoint = "unknown"
            observed = [e for e in page["entries"] if e["interactionId"] == iid and e["name"] == kind
                        and abs(e["startTime"] - data["timeStamp"]) < 0.21
                        and e["observation_source"] == "callback" and e["observed_at_ms"] < cutoff]
            for entry in observed:
                assert math.floor(data["duration"] / 8 + 0.5) * 8 == entry["duration"]
            events.append({"name": kind, "start_ms": data["timeStamp"], "processing_start_ms": data["processingStart"], "processing_end_ms": data["processingEnd"],
                           "exact_ms": data["duration"], "endpoint": endpoint, "processing_verified": valid_processing,
                           "input_ms": data["processingStart"] - data["timeStamp"] if valid_processing else None,
                           "handling_ms": data["processingEnd"] - data["processingStart"] if valid_processing else None,
                           "after_processing_ms": data["duration"] - (data["processingEnd"] - data["timeStamp"]) if valid_processing else None,
                           "observer_selected": bool(observed)})
        selected = max(events, key=lambda e: e["exact_ms"])
        gestures.append({"ordinal": receipt["ordinal"], "interaction_id": iid, "receipt": receipt, "selected": selected, "events": events})
    values = [g["selected"]["exact_ms"] for g in gestures]
    return {"schema": "all-trusted-receipts/v1", "nonce": raw["measurement_run_id"], "gestures": gestures,
            "population": len(gestures), "exact_percentiles_ms": {str(q): percentile(values, q / 100) for q in (50, 90, 95, 100)},
            "limitations": ["All-input population requires every trusted receipt to have a unique native endpoint; omission refuses replay.", "Exact refers to browser-reported native endpoint, not physical scanout.", "Observer-selected shipped p95 must be reconstructed separately with the retained exp-144 replay."]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stem", type=Path)
    args = parser.parse_args()
    result = replay(args.stem)
    output = Path(str(args.stem) + ".receipts.json")
    with output.open("x") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")
    print(json.dumps({"population": result["population"], "exact_percentiles_ms": result["exact_percentiles_ms"], "output": str(output)}))
