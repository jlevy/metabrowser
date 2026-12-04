"""Join observer callbacks to Chromium trace events, with explicit measurement and endpoint identities."""
import argparse
import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

parser=argparse.ArgumentParser()
parser.add_argument("archive", type=Path)
parser.add_argument("out", type=Path)
args=parser.parse_args()
args.out.mkdir(parents=True,exist_ok=True)

def percentile(xs, fraction):
    if not xs: return None
    return sorted(xs)[min(len(xs)-1, math.floor(len(xs)*fraction))]

def quant(xs):
    return {str(p):percentile(xs,p/100) for p in (50,90,95,100)}

def one(items, description):
    if len(items)!=1: raise ValueError(f"{description}: expected one match, got {len(items)}")
    return items[0]

def analyze(archive,stem):
    side=json.loads(archive.read(stem+".json.frame-trace.json"))
    raw=json.loads(archive.read(stem+".json"))
    assert side["status"]=="retained" and not side["invalid_reasons"] and side["trace"]["events_dropped"]==0
    align=side["clock_alignment"]
    assert align["status"]=="aligned" and side["page"]["entries_dropped"]==0
    pid,tid=align["trace_pid"],align["trace_tid"]
    rows=[r for r in map(json.loads,archive.open(stem+".json.trace.jsonl")) if (r.get("pid"),r.get("tid"))==(pid,tid)]
    page=side["page"]; profile=side["standard_profile"]; target=side["target"]
    assert profile["measurement_run_id"]==raw["measurement_run_id"]
    assert profile["interaction_percentile_scope"]=="all"
    assert profile["interaction_samples_retained"]==profile["interactions"]
    start=profile["profile_started_at_ms"]; s0=profile["profile_snapshot_started_ms"]; s1=profile["profile_snapshot_finished_ms"]
    grouped=defaultdict(list); timings=defaultdict(list); typed=defaultdict(list)
    timing_end=set(); proc_end=set(); terminal=set(); overlaps=[]; presents=[]; by_request={}
    for row in rows:
        n,ph,ts=row["name"],row["ph"],row["ts"]
        data=row["args"].get("data",{}); typed_data=row["args"].get("event_timing",{})
        local=row.get("id2",{}).get("local")
        if n=="EventTiming" and ph=="b" and data.get("nodeId")==target["backendNodeId"] and data.get("frame")==target["frameId"] and data.get("interactionId"):
            timings[data["interactionId"],data["type"]].append(row)
        if n=="EventTiming" and ph=="e": timing_end.add((row["id"],ts))
        if n=="EventProcessing" and ph in ("b","n") and typed_data.get("node_id")==target["backendNodeId"] and typed_data.get("frame")==target["frameId"] and typed_data.get("interaction_id"):
            typename=typed_data["type"].removesuffix("_EVENT").lower().replace("_","")
            typed[typed_data["interaction_id"],typename].append(row)
        if n=="EventProcessing" and ph=="e": proc_end.add((local,ts))
        if n in ("EventEndTime","EventPresentation","EventFallbackTime"): terminal.add((n,local,ts))
        if n=="AnimationFrame::Presentation": presents.append(ts)
        if data.get("requestId") and data.get("url"): by_request[data["requestId"]]=data["url"]
        if n in ("Paint","PrePaint","Layout","UpdateLayoutTree","FunctionCall","ResourceReceiveResponse","ResourceReceivedData","ResourceFinish","FireAnimationFrame","AnimationFrame::Render","AnimationFrame::StyleAndLayout") or "inventory" in n.lower() or "progress" in n.lower():
            overlaps.append(row)
    for entry in page["entries"]:
        if not entry["interactionId"] or entry["startTime"] < start: continue
        if entry["observation_source"]!="callback": continue
        when=entry["observed_at_ms"]
        if when >= s1: continue
        assert when < s0, (stem, "ambiguous snapshot membership",entry)
        assert entry["target_is_sentinel"]
        interaction_id=entry["interactionId"]; name=entry["name"]; key=(interaction_id,name)
        event=one([t for t in timings[key] if abs(t["args"]["data"]["timeStamp"]-entry["startTime"])<.21],(stem,key,"native"))
        d=event["args"]["data"]; event_ts=event["ts"]; event_end=event_ts+round(d["duration"]*1000)
        assert (event["id"],event_end) in timing_end
        assert abs((event_ts-align["offset_us"])/1000-entry["startTime"])<1.1
        assert math.floor(d["duration"]/8+0.5)*8==entry["duration"]
        ps=event_ts+round(1000*(d["processingStart"]-d["timeStamp"])); pe=event_ts+round(1000*(d["processingEnd"]-d["timeStamp"]))
        proc=one([p for p in typed[key] if abs(p["ts"]-ps)<=2],(stem,key,"processing")); loc=proc["id2"]["local"]
        assert abs(entry["processingStart"]-d["processingStart"])<.21 and abs(entry["processingEnd"]-d["processingEnd"])<.21
        typed_end_matches = (proc["ph"]=="n" and abs(pe-ps)<=2) or any((loc,pe+delta) in proc_end for delta in (-1,0,1))
        assert ("EventEndTime",loc,event_end) in terminal
        flag=proc["args"].get("fallback_reason"); ft=proc["args"].get("fallback_time")
        if ("EventFallbackTime",loc,event_end) in terminal or flag not in ("None",None) or ft:
            klass="fallback"
        elif ("EventPresentation",loc,event_end) in terminal:
            klass="presentation-feedback"
        else:
            klass="unknown"
        seen=[]
        for r in overlaps:
            t=r["ts"]; dur=r.get("dur",0); end=t+dur
            if t>event_end or end<event_ts: continue
            data=r["args"].get("data",{}); url=data.get("url") or by_request.get(data.get("requestId"),"")
            seen.append({"name":r["name"],"start_after_input_ms":round((t-event_ts)/1000,3),"duration_ms":dur/1000,"post_processing_overlap_ms":round(max(0,min(end,event_end)-max(t,pe))/1000,3),"path":url.split("?",1)[0].split("/")[-1] if "/api/" not in url else "/api/"+url.split("/api/")[-1].split("?")[0],"function":data.get("functionName",""),"line":data.get("lineNumber"),"node":data.get("nodeName","")})
        group_window=[p for p in presents if event_ts<=p<=event_end]
        group={"gesture":interaction_id,"type":name,"rounded_ms":entry["duration"],"exact_ms":d["duration"],"input_ms":round(d["processingStart"]-d["timeStamp"],3),"handler_ms":round(d["processingEnd"]-d["processingStart"],3),"after_processing_ms":round(d["duration"]-(d["processingEnd"]-d["timeStamp"]),3),"start_ms":d["timeStamp"],"processing_end_ms":d["processingEnd"],"local_trace_id":loc,"endpoint":klass,"typed_processing_end_verified":typed_end_matches,"trace_overlaps":seen,"animation_frame_presentation_markers":len(group_window),"coincident_animation_frame_presentation":event_end in presents}
        grouped[interaction_id].append(group)
    gestures=[max(v,key=lambda g:g["exact_ms"]) for v in grouped.values()]
    ordered=sorted(gestures,key=lambda g:g["exact_ms"])
    rounded=[g["rounded_ms"] for g in gestures]; exact=[g["exact_ms"] for g in gestures]
    assert len(grouped)==raw["interactions"],(stem,"group count",len(grouped),raw["interactions"])
    assert percentile(rounded,.95)==raw["interaction_p95_ms"] and max(rounded)==raw["interaction_max_ms"] and percentile(rounded,.50)==raw["interaction_p50_ms"]
    quantile_events={str(p):ordered[min(len(ordered)-1,math.floor(len(ordered)*p/100))] for p in (50,90,95,100)}
    result={"capture":stem,"nonce":profile["measurement_run_id"],"observed_events":sum(map(len,grouped.values())),"groups":len(gestures),"rounded":quant(rounded),"exact":quant(exact),"percentile_events":quantile_events,"endpoint_counts":dict(Counter(g["endpoint"] for rows in grouped.values() for g in rows)),"settled":page.get("settled"),"sampled_raf_gaps":raw.get("raf_frame_gaps"),"long_frame_count":raw["animation_frames"],"max_long_frame_ms":raw["animation_frame_max_ms"],"native_presentation_marker_intervals_ms":quant([(b-a)/1000 for a,b in zip(sorted(set(presents)),sorted(set(presents))[1:])]),"gestures":gestures,"all_observer_events":list(grouped.values())}
    (args.out/(stem+".analysis.json")).write_text(json.dumps(result,separators=(",",":"))+"\n")
    print(stem,len(gestures),str(quant(rounded)),str(quant(exact)),result["endpoint_counts"],flush=True)
    return result

with ZipFile(args.archive) as archive:
    results=[]
    for name in sorted(archive.namelist()):
        if name.endswith(".json.frame-trace.json"):
            results.append(analyze(archive,name.removesuffix(".json.frame-trace.json")))
    assert results
    summary=[{k:v for k,v in r.items() if k not in ("gestures","all_observer_events")} for r in results]
    (args.out/"summary.json").write_text(json.dumps(summary,indent=2)+"\n")
