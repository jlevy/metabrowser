"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path"),crypto=require("node:crypto");
const panel=require("../panel-observer/folder-count.cjs"),routes=require("../served-asset-v2/production-routes.json");
const protocol=require("../protocol.json"), label="fileNavigation:selectToReady";
const sha=b=>crypto.createHash("sha256").update(b).digest("hex");
function slotFor(id){const s=protocol.schedule.flatMap(h=>h.slots).find(s=>s.id===id);assert(s);return s;}
function scheduled(options) {
  const id=path.basename(options.output,".json"),slot=slotFor(id),doc=new URL(options.url),nonce=doc.searchParams.get("measurement_run_id");
  assert(/^http:\/\/127\.0\.0\.1:[1-9]\d{0,4}\/view\/\?measurement_run_id=[a-f0-9]{32}$/.test(options.url));assert.equal(doc.href,options.url);
  return {id:slot.id,role:slot.role,url:doc.href,nonce,path:"",asset:doc.origin+routes[slot.role].path};
}
async function register(session,options) {
  const target=scheduled(options);
  const {identifier}=await session.send("Page.addScriptToEvaluateOnNewDocument",{source:panel.observerSource(target)});
  assert(typeof identifier==="string" && identifier.length);
  fs.writeFileSync(options.output+".formatter-registration.json",JSON.stringify({target,script_id_sha256:sha(identifier),injection_sha256:sha(panel.observerSource(target))})+"\n",{flag:"wx",mode:0o600});
}
// Runs only after normal stock capture and the four-second host sampler have finished.
function snapshot(expected,key) {
  if(window!==top || location.href!==expected.url)throw Error("DOCUMENT_CHANGED");
  const perf=window.metabrowser.perf.snapshot(),pane=document.getElementById("preview-pane"),route=window.metabrowser.navigation.current()?.path;
  const active=pane?.querySelectorAll('.folder-overview-host[data-plugin-view="overview"][data-active-view="true"]');
  const selected=document.querySelectorAll(".tree-item.selected");
  const spans=perf.raw_measure.filter(s=>s.label==="fileNavigation:selectToReady").map(s=>({label:s.label,path:s.meta?.path,ts:s.ts,duration_ms:s.duration_ms,threw:s.threw===true}));
  const summaries=perf.label_totals.filter(s=>s.label==="fileNavigation:selectToReady");
  if(spans.length>500||summaries.length>1)throw Error("INVALID_SNAPSHOT");
  return {url:location.href,origin:performance.timeOrigin,at:performance.now(),locale:navigator.language,platform:navigator.platform,folder:window[key](),formatter:window.__metabrowserFormatterDiagnostic(),
    seen:perf.measure_samples_seen,kept:perf.measure_samples_retained,raw_length:perf.raw_measure.length,capacity:perf.sample_capacity,overflow:perf.labels_overflowed,
    spans,summaries,final:{route,committed:pane?.getAttribute("data-rendered-path")??null,connected:pane?.isConnected===true,
      selected:Array.from(selected,e=>({path:e.getAttribute("data-path"),folder:e.classList.contains("tree-folder")})),active_count:active?.length??0,overview_connected:active?.[0]?.isConnected===true,
      error_count:pane?.querySelectorAll('.folder-overview-panel-error,[data-severity="error"],[role="alert"]').length??null}};
}
const ordered=(...v)=>assert(v.every((x,i)=>Number.isFinite(x)&&x>=0&&(!i||x>=v[i-1])),"MILESTONE_CLOCK");
function validatePage(target,raw,p,registration) {
  assert.deepEqual(registration.target,target);assert.equal(registration.injection_sha256,sha(panel.observerSource(target)));assert.match(registration.script_id_sha256,/^[a-f0-9]{64}$/);
  assert.equal(raw.measurement_run_id,target.nonce);assert.equal(raw.measurement_origin,new URL(target.url).origin);
  assert.equal(raw.profile_started_at_ms,0);assert.equal(p.url,target.url);assert.equal(p.origin,raw.time_origin_epoch_ms);assert(p.origin>0);ordered(raw.first_row_ms,raw.window_ms,p.at);
  assert(typeof p.locale==="string" && p.locale.length>0 && p.locale.length<=64);assert(typeof p.platform==="string" && p.platform.length>0 && p.platform.length<=64);
  const count=panel.validateFolderCount(p.folder,{...target,time_origin_ms:p.origin,export_after_ms:raw.window_ms});
  assert.equal(count.status,"count_observed","COUNT_UNAVAILABLE");
  const f=p.final;assert.equal(f.route,target.path);assert.equal(f.committed,target.path);
  assert.equal(f.connected,true);assert.equal(f.active_count,1);assert.equal(f.overview_connected,true);assert.equal(f.error_count,0);
  assert(f.selected.length===0||(f.selected.length===1&&f.selected[0].path===target.path&&f.selected[0].folder===true),"WRONG_SELECTED_FOLDER");
  assert.equal(raw.labels_overflowed,0);assert.equal(p.overflow,0);
  assert(Number.isSafeInteger(p.seen)&&Number.isSafeInteger(p.kept)&&p.seen>=p.kept&&p.kept===p.raw_length&&p.kept<=p.capacity);
  assert(raw.measure_samples_seen>=raw.measure_samples_retained && p.seen>=raw.measure_samples_seen);
  const totals=raw.label_totals.filter(s=>s.label===label);
  assert.equal(totals.length,1);assert.equal(p.summaries.length,1);assert.deepEqual(p.summaries[0],totals[0]);
  // The lifetime counter is independent of the ring buffer. One stock label here and one
  // corresponding raw observation proves the target itself was not evicted, even if unrelated spans were.
  assert.equal(totals[0].count,1,"AMBIGUOUS_NAVIGATION");assert.equal(p.spans.length,totals[0].count,"READY_SPAN_NOT_RETAINED");
  const span=p.spans[0];assert.equal(span.label,label);assert.equal(span.path,target.path);assert.equal(span.threw,false);
  const ready=span.ts-p.origin;ordered(span.duration_ms,ready,raw.window_ms);assert(Number.isSafeInteger(span.ts));
  assert.equal(totals[0].first_end_ms,Math.round(ready));assert.equal(totals[0].first_duration_ms,Math.round(span.duration_ms));
  const m=p.formatter;assert.equal(m.script_url,target.asset);assert.equal(m.constructor_calls,1);assert.equal(m.first_use_completed,true);
  ordered(m.module_enter_ms,m.module_exit_ms,raw.window_ms);ordered(m.constructor_begin_ms,m.constructor_end_ms,raw.window_ms);ordered(m.first_use_begin_ms,m.first_use_end_ms,raw.window_ms);
  if(target.role==="A")ordered(m.module_enter_ms,m.constructor_begin_ms,m.constructor_end_ms,m.module_exit_ms,m.first_use_begin_ms);
  else ordered(m.module_exit_ms,m.first_use_begin_ms,m.constructor_begin_ms,m.constructor_end_ms,m.first_use_end_ms);
  return {constructor_end:m.constructor_end_ms,first_use_end:m.first_use_end_ms,populated_count:count.first_populated_count_ms,same_folder_ready:ready};
}
async function finish(session,options) {
  const file=options.output, target=scheduled(options);let outcome={status:"unavailable"},reason="HOST_WINDOW_UNAVAILABLE";
  try {
    const hostBytes=fs.readFileSync(file+".formatter-host.json"),host=JSON.parse(hostBytes);
    assert.equal(host.status,"observed");assert.equal(host.url,target.url);assert.equal(host.host.reason,"deadline");assert(!host.host.error);
    ordered(host.host.deadline_ms,host.host.ended_ms,host.after_begin.mono_ms);
    const rawBytes=fs.readFileSync(file),raw=JSON.parse(rawBytes);assert.equal(host.raw_sha256,sha(rawBytes));
    reason="MILESTONES_UNAVAILABLE";
    const result=await session.send("Runtime.evaluate",{expression:"("+snapshot.toString()+")("+JSON.stringify(target)+","+JSON.stringify(panel.receiptKey)+")",returnByValue:true,userGesture:false,timeout:1600});
    assert(!result.exceptionDetails&&result.result?.value);
    const page=result.result.value,rb=fs.readFileSync(file+".formatter-registration.json");
    outcome={status:"partial",target,raw_sha256:sha(rawBytes),window_sha256:sha(hostBytes),registration_sha256:sha(rb),page};
    const marks=validatePage(target,raw,page,JSON.parse(rb));outcome={...outcome,status:"observed",marks};
  }catch{outcome.reason=reason;}
  fs.writeFileSync(file+".formatter-milestones.json",JSON.stringify(outcome)+"\n",{flag:"wx",mode:0o600});
  if(outcome.status==="observed")await require("../served-asset-v2/served.cjs").retain(session,options);
  else fs.writeFileSync(file+".formatter-served.json",JSON.stringify({status:"unavailable",reason:"TIMED_MILESTONES_INCOMPLETE"})+"\n",{flag:"wx",mode:0o600});
}
module.exports={scheduled,register,snapshot,validatePage,finish,slotFor,sha};
