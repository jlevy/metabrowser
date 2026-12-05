import assert from "node:assert/strict";
import fs from "node:fs";
import {test} from "node:test";
import {CASE, EXPERIMENT, FIXTURE_SHA256, SCHEDULE, admissionErrors, exposure, foreground, phases,
  requireHosted, summarizeForeground} from "./contract.mjs";

const state=(active=true)=>({window_class:"NSWindow",driver_pid:42,frontmost_pid:active?42:1,
  frontmost_owned:active,app_active:active,running_app_active:active,key_window:active,
  main_window:active,visible:true,occlusion_visible:true,regular_activation_policy:true,at_ms:1001,window_number:7});
function native(condition,slot) {
  const events=["before_activation","activation_requested","before_navigation","measurement_completed"].map((event,sequence)=>({
    ...state(condition==="confirmed"),kind:"marker",event,sequence,at_ms:[0,1,1001,2000][sequence],notification_pid:null}));
  return {schema:"native-foreground-receipt/v1",experiment:EXPERIMENT,condition,slot,
    settle_seconds:1,event_overflow:0,refusals:[],activation_requested_at_ms:0,
    activation_api:condition==="confirmed"?"NSApplication.activate(ignoringOtherApps:true)":"NSApplication.activate()",
    clock:"ProcessInfo.systemUptime-relative; not subtracted from page performance.now",
    before_navigation:events[2],at_completion:events[3],events};
}
function record(condition,slot) {
  const labels={"file.json.start":30,"file.json.resumed":40,"file.headers.resumed":30,
    "renderFile.enter":40,"composition.resumed":42,"kind.assets.resumed":45,
    "source.escape.start":46,"source.escape.end":50,"source.innerHTML.start":51,"source.innerHTML.end":60,
    "probe.mutation.match":61,"probe.forceLayout.start":62,"probe.forceLayout.end":80,
    "fonts.start":81,"fonts.resumed":82,"stage.commit.start":83,"stage.commit.end":84,
    "probe.raf.enter":90,"probe.postRafTask.enter":110,"probe.frame.await.resumed":111};
  return {engine:{occlusion_detection_disabled:true},web_process_pid:44,
    environment:{visibility:"visible",visibility_at_end:"visible",viewport:{width:1200,height:820},device_pixel_ratio:1,frame_interval_ms:16.7},
    result:{open:{loaded:2097152,dom_ms:61,layout_ms:80,frame_ms:111,response_end_ms:35,after_response_ms:45},clicks:[]},
    foreground_experiment:native(condition,slot),
    source_open_diagnostic:{selected_is_unique_exact_request:true,exact_match_count:1,broad_match_count:1,
      request_overflow:false,dropped_phases:0,profile_error:null,profile:{labels_overflowed:0,resource_timing_buffer_full:0},
      selected_open_request:{name:"http://127.0.0.1:12345/api/file?path=minified-2mib.txt",initiator_type:"fetch",
        start_ms:10,response_start_ms:20,response_end_ms:35,encoded_bytes:2282096,decoded_bytes:2282096},
      phases:Object.entries(labels).map(([label,at_ms])=>({label,at_ms}))}};
}
function samples(){return SCHEDULE.map(slot=>({case:CASE,engine:"webkit",condition:slot.condition,slot:slot.id,
  pair:slot.pair,warmup:slot.warmup,screen_locked:false,error:null,metrics:[{name:"preserved",value:9}],
  record:record(slot.condition,slot.id)}));}
const meta={corpora:{"minified-2mib.txt":{sha256:FIXTURE_SHA256}}};

test("fixed complete schedule has 14 captures, six balanced pairs, no engine substitution",()=>{
  assert.equal(SCHEDULE.length,14);
  assert.equal(SCHEDULE.filter(x=>x.warmup).length,2);
  assert.deepEqual(Array.from({length:6},(_,pair)=>SCHEDULE.find(x=>x.pair===pair).condition),
    ["confirmed","stock","confirmed","stock","confirmed","stock"]);
  const result=summarizeForeground(meta,samples());
  assert.equal(result.status,"complete_diagnostic");assert.equal(result.complete_pairs,6);
  assert.equal(result.pairs_with_exposure_contrast,6);
  assert.equal(result.medians.response_end_to_headers_ms.stock,-5);
  assert.deepEqual(result.rows[0].stock_metrics,[{name:"preserved",value:9}]);
});
test("foreground means actual owned application plus ordinary key visible window",()=>{
  assert(foreground(state()));
  for(const key of ["frontmost_owned","app_active","running_app_active","key_window","visible","occlusion_visible","regular_activation_policy"])
    assert(!foreground({...state(),[key]:false}));
  assert(!foreground({...state(),window_class:"DriveWindow"}));
  assert(!foreground({...state(),frontmost_pid:99}));
});
test("A already active is retained without manufacturing an exposure contrast",()=>{
  const input=samples();
  for(const sample of input.filter(x=>x.condition==="stock")) {
    for(const event of sample.record.foreground_experiment.events) Object.assign(event,{...state(),at_ms:event.at_ms});
  }
  const result=summarizeForeground(meta,input);
  assert.equal(result.complete_pairs,6);assert.equal(result.pairs_with_exposure_contrast,0);
});
test("unknown or mixed stock activity is never called an exposure contrast",()=>{
  const input=samples();
  for(const sample of input.filter(x=>x.condition==="stock")) {
    for(const event of sample.record.foreground_experiment.events) event.app_active=true;
  }
  const result=summarizeForeground(meta,input);
  assert.equal(result.complete_pairs,6);assert.equal(result.pairs_with_exposure_contrast,0);
  assert.equal(exposure({...state(false),frontmost_pid:null}),"mixed_or_unknown");
  assert.equal(exposure({}),"mixed_or_unknown");
});
test("activation failure, loss, wrong slot, overflow, and unequal settling refuse B without deleting raw measurements",()=>{
  for(const mutate of [
    f=>{f.before_navigation=state(false);}, f=>{f.at_completion=state(false);},
    f=>{f.events.push({...state(false),at_ms:1100});}, f=>{f.refusals.push("foreground_lost_during_measurement");},
    f=>{f.event_overflow=1;},f=>{f.slot="another-slot";},f=>{f.settle_seconds=2;},
    f=>{f.before_navigation.at_ms=500;},
  ]) {
    const input=samples(), sample=input.find(x=>!x.warmup&&x.condition==="confirmed");
    mutate(sample.record.foreground_experiment);
    const result=summarizeForeground(meta,input);
    assert.equal(result.complete_pairs,5);assert.equal(result.status,"incomplete_or_refused");
    assert.equal(sample.record.result.open.loaded,2097152);
    assert.deepEqual(result.rows.find(x=>x.id===sample.slot).stock_metrics,[{name:"preserved",value:9}]);
  }
});
test("receipt markers, both-arm native field types and PID/window chronology are mandatory",()=>{
  for(const condition of ["stock","confirmed"]) for(const mutate of [
    f=>{f.events=[];}, f=>{delete f.events[2].app_active;},f=>{f.events[2].frontmost_owned="false";},
    f=>{f.events[2].frontmost_pid=42;f.events[2].frontmost_owned=false;},
    f=>{f.events[3].window_number=8;},f=>{f.events[3].driver_pid=43;},
    f=>{f.events[3].at_ms=1000;},f=>{f.events[0].sequence=9;},
    f=>{f.events[1].event="missing-activation";},f=>{f.before_navigation={...f.before_navigation,at_ms:1002};},
    f=>{f.events[1].at_ms=500;},
  ]) {
    const sample=samples().find(x=>x.condition===condition);
    mutate(sample.record.foreground_experiment);assert(admissionErrors(sample).length);
  }
});
test("typed deactivation or activation away refuses B even if instantaneous queries lag",()=>{
  for(const [kind,event,notification_pid] of [
    ["app_deactivated","NSApplicationDidResignActiveNotification",null],
    ["window_key_lost","NSWindowDidResignKeyNotification",null],
    ["workspace_activated","NSWorkspaceDidActivateApplicationNotification",99],
  ]) {
    const sample=samples().find(x=>x.condition==="confirmed"), f=sample.record.foreground_experiment;
    f.events.splice(3,0,{...state(),kind,event,notification_pid,sequence:3,at_ms:1500});
    f.events[4].sequence=4;
    assert(admissionErrors(sample).length);
  }
});
test("pre-navigation synchronous notifications and unavailable early window identity are allowed",()=>{
  const sample=samples()[1],f=sample.record.foreground_experiment;
  f.events[0].window_number=-1;
  f.events.splice(1,0,{...state(),kind:"window_key_gained",event:"NSWindowDidBecomeKeyNotification",notification_pid:null,at_ms:0.5});
  f.events.forEach((e,i)=>{e.sequence=i;});
  assert.deepEqual(admissionErrors(sample),[]);
});
test("missing, failed, duplicated and reordered slots stay explicit; warm-ups never enter medians",()=>{
  for(const input of [samples().slice(0,8),samples().map((x,i)=>i===3?{...x,error:"capture failed"}:x),
    samples().map((x,i)=>i===3?{...x,slot:"duplicate"}:x),samples().toReversed()]) {
    const result=summarizeForeground(meta,input);
    assert.equal(result.rows.length,14);assert.equal(result.pairs.length,6);assert(result.errors.length);
    assert(result.complete_pairs<6);
  }
  const input=samples();input[0].record.source_open_diagnostic.phases.find(x=>x.label==="file.headers.resumed").at_ms=9000;
  assert.equal(summarizeForeground(meta,input).medians.response_end_to_headers_ms.stock,-5);
  const missing=summarizeForeground(meta,[]);
  assert(missing.rows.every(x=>x.actual_foreground===null && x.actual_foreground_at_end===null));
});
test("stock metric clock agreement and exact selected request fail closed",()=>{
  for(const mutate of [
    r=>{r.source_open_diagnostic.exact_match_count=2;},r=>{r.source_open_diagnostic.selected_open_request.name="http://127.0.0.1/api/file?path=other.txt";},
    r=>{r.result.open.after_response_ms+=10;},r=>{r.environment.visibility_at_end="hidden";},
    r=>{r.source_open_diagnostic.profile.resource_timing_buffer_full=1;},
  ]) {const sample=samples()[1];mutate(sample.record);assert(admissionErrors(sample).length);}
  assert.equal(phases(samples()[1].record).response_end_to_headers_ms,-5);
});
test("host guard refuses local machines and unowned runners",()=>{
  const env={GITHUB_ACTIONS:"true",RUNNER_ENVIRONMENT:"github-hosted",RUNNER_OS:"macOS",CI:"true",MB_NATIVE_FOREGROUND_EXPERIMENT:EXPERIMENT};
  requireHosted(env,"darwin");
  assert.throws(()=>requireHosted({},"darwin"));assert.throws(()=>requireHosted(env,"linux"));
  assert.throws(()=>requireHosted({...env,RUNNER_ENVIRONMENT:"self-hosted"},"darwin"));
});
test("staged harness changes activation and schedule, leaving the stock page probe inherited",()=>{
  const root=new URL("../../",import.meta.url);
  const driver=fs.readFileSync(new URL("apps/macos/webkit-gate/driver/WebKitDriver.swift",root),"utf8");
  const native=fs.readFileSync(new URL("apps/macos/webkit-gate/driver/ForegroundExperiment.swift",root),"utf8");
  const runner=fs.readFileSync(new URL("apps/macos/webkit-gate/run.mjs",root),"utf8");
  assert(driver.includes('let windowClass = mode == "drive" ? DriveWindow.self : NSWindow.self'));
  assert(driver.indexOf("ForegroundExperiment(window: window)")<driver.indexOf("window.makeKeyAndOrderFront(nil)"));
  assert(native.includes("NSApp.activate(ignoringOtherApps: true)"));
  assert(native.includes("NSApp.activate()"));assert(!native.includes("override var isKeyWindow"));
  assert(runner.includes("record = await webkitSample(driver, url, script, scratch, cleanup);"));
  assert(!runner.includes('const chrome = (await run(CHROME'));
  assert(!runner.includes('? await chromeSample(url'));
});
