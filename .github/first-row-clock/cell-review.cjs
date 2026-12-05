"use strict";
const fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict");
const {roster,admission,reviewTrace,serverRows}=require("./review.cjs");
const {partialNetwork}=require("./pilot-review.cjs"),{validateCalibration}=require("./calibration.cjs"),{cells,factors,hash}=require("./factors.cjs");
const read=p=>JSON.parse(fs.readFileSync(p)),seq=(...xs)=>assert(xs.every((x,i)=>Number.isFinite(x)&&x>=0&&(i===0||x>=xs[i-1]))),ordered=xs=>{for(const k of ["mono_ms","epoch_ms"])seq(...xs.map(s=>s?.[k]));};
const q=(a,b)=>b.mono_ms-a.mono_ms;
function input(t,raw,withObserver){
 const marks=t.stages,base=["observed_row","stop_row_return","sentinel_begin","sentinel_done","move_send","move_ack","press_send","press_ack","release_send","release_ack"];
 ordered(base.map(k=>marks[k]));
 assert.equal(t.pulses.length,2);const results=[];
 for(const [i,p]of t.pulses.entries()){
   const names=["move","press","release"].flatMap(k=>[k+"_send",k+"_wire_send",k+"_wire_reply",k+"_ack"]);
   ordered(names.map(k=>p[k]));if(i===0){for(const k of base.slice(4))assert.deepEqual(p[k],marks[k]);}
   else ordered([t.pulses[0].release_ack,p.move_send]);
   results.push(Object.fromEntries(["move","press","release"].map(k=>[k,{send_to_reply_ms:q(p[k+"_wire_send"],p[k+"_wire_reply"]),call_to_ws_ms:q(p[k+"_send"],p[k+"_wire_send"]),reply_to_await_ms:q(p[k+"_wire_reply"],p[k+"_ack"])}])));
 }
 if(withObserver)ordered([marks.release_ack,marks.after_cal_begin,marks.after_cal_end]);else assert(!marks.after_cal_begin&&!marks.after_cal_end);
 const first=t.first_trusted;seq(first.event_timestamp,first.listener_now);seq(raw.interaction_input_first_ms,raw.interaction_input_last_ms);seq(raw.interaction_input_span_ms,raw.window_ms);assert.equal(first.is_trusted,true);assert.equal(first.time_origin,raw.time_origin_epoch_ms);
 assert(Math.abs(raw.profile_started_at_ms+raw.interaction_input_first_ms-first.listener_now)<=2);
 const events={};for(const [type,stage] of [["mousemove","move"],["mousedown","press"],["mouseup","release"],["click","release"]]){
   const rows=t.page_events?.[type];assert(Array.isArray(rows)&&rows.length<=2);if(type!=="mousemove")assert.equal(rows.length,2);
   events[type]=rows.map(([generated,observed],i)=>{
     seq(generated,observed);const epoch=first.time_origin+observed;
     // Identical successive positions may coalesce a DOM move. Never infer its pulse by index.
     const matches=t.pulses.flatMap((p,n)=>epoch>=p[stage+"_wire_send"].epoch_ms-3&&epoch<=p[stage+"_wire_reply"].epoch_ms+3?[n+1]:[]);
     if(type!=="mousemove")assert.deepEqual(matches,[i+1]);
     return {event_timestamp_ms:generated,listener_ms:observed,wire_window_candidates:matches};
   });
 }
 assert(Math.abs(events.click[0].listener_ms-first.listener_now)<=2);
 return {pulses:results,trusted_events:events,sentinel_install_ms:q(marks.sentinel_begin,marks.sentinel_done)};
}
function netlogBindings(log,url,side){
 const {expectedUrls,roles,urlDigest}=require("./network.cjs"),{int32}=require("./wire-shapes.cjs"),urls=expectedUrls(url,"held");
 assert(Array.isArray(log.bindings)&&Array.isArray(log.events));const seen=new Set(),observed={};
 assert.deepEqual(Object.keys(log.roots).sort(),[...roles].sort());assert.deepEqual(Object.keys(log.sockets).sort(),[...roles].sort());
 for(const role of roles){
   const wanted=urls[role],digest=urlDigest(wanted),roots=log.roots[role];assert(Array.isArray(roots)&&roots.length===1);
   const id=roots[0];assert(int32(id)&&id!==0&&!seen.has(id));seen.add(id);
   const bindings=log.bindings.filter(b=>b.id===id||b.role===role);assert(bindings.length>0);
   const sourceTimes=new Set(log.events.filter(e=>e.source_type==="URL_REQUEST"&&e.id===id).map(e=>e.ms));
   let previous=-1;
   for(const b of bindings){assert(b.role===role&&b.id===id&&b.url_sha256===digest&&Number.isFinite(b.ms)&&b.ms>=0&&b.ms>=previous&&sourceTimes.has(b.ms));previous=b.ms;}
   const recorded=role==="document"?side.browser.navigation:side.browser.css.filter(x=>x.startup_style_by_probe_rule);
   assert.equal(recorded.filter(x=>x.name===wanted).length,1);
   const candidates=log.sockets[role];assert(Array.isArray(candidates)&&candidates.length>0&&candidates.every(s=>int32(s)&&s!==0));
   const ids=new Set(candidates);assert.equal(ids.size,candidates.length);
   const socketReads=log.events.filter(e=>ids.has(e.id)&&e.source_type==="SOCKET"&&e.type==="SOCKET_BYTES_RECEIVED"&&Number.isSafeInteger(e.byte_count)&&e.byte_count>0&&Number.isFinite(e.ms)&&e.ms>=0);
   assert(socketReads.length>0);
   observed[role]={url_sha256:digest,netlog_url_request:id,binding_count:bindings.length,candidate_socket_read_observed:true};
 }
 assert(log.bindings.every(b=>seen.has(b.id)&&Object.hasOwn(observed,b.role)));
 return observed;
}
function flagsEvidence(x,arm,nonce,url,pending,hostFlags){
 const f=factors(arm.kind);assert.equal(x.cell,arm.kind);assert.equal(x.url_sha256,hash(url));assert.equal(x.server_pid,pending.server_pid);assert(Number.isInteger(x.driver_pid)&&x.driver_pid>1&&Number.isInteger(x.chrome_pid)&&x.chrome_pid>1);assert.equal(x.exe_real,"/opt/google/chrome/chrome");assert.match(x.dev,/^\d+$/);assert.match(x.ino,/^[1-9]\d*$/);assert.equal(x.ino,String(hostFlags.ino));assert.equal(x.size,String(hostFlags.size));assert.equal(x.host_sampler_started,f.obs);assert.match(x.profile_path_sha256,/^[a-f0-9]{64}$/);assert(url.endsWith(nonce));
 assert.deepEqual(x.observer_enabled_commands,f.obs?["Network.enable","Performance.enable"]:[]);assert.deepEqual(x.netlog_flags,f.net?["--log-net-log=<private>","--net-log-capture-mode=Default","--net-log-duration=12","--net-log-max-size-mb=16"]:[]);
}
function main(dir){
 const order=["neither","both"];
 const summary={schema:"first-input-reversed-order/v1",status:"incomplete",fixed_order:order,rows:[],failures:[],qualification_authorized:false,prior_held_first_row_ms:598,budget_ms:350};
 const c=read(path.join(dir,"campaign.json")),stockLedger=path.join(dir,"stock-ledger.jsonl");
 const ledger=fs.existsSync(stockLedger)?fs.readFileSync(stockLedger,"utf8").trim().split("\n").filter(Boolean).map(JSON.parse):[];
 let arms=[];try{arms=roster(c,"pilot");assert.deepEqual(arms.map(a=>a.kind),order);assert(arms.every(a=>a.role==="held"));}catch{summary.failures.push("ROSTER_INVALID");arms=[];}
 const inputProfiles=new Set(),inputPorts=new Set();
 const pins=require("../statistical-diagnostic/pins.json"),profilePaths=new Set(),nonces=new Set(),ports=new Set();
 for(const [i,k] of order.entries()){
  const f=factors(k),a=arms[i],row={slot:i+1,cell:k,stock_admitted:false,complete_evidence:false,failures:[]};summary.rows.push(row);
  if(!a){row.failures.push("SLOT_MISSING");continue;}
  row.stock_status=a.status;row.record_exit=a.record_exit;
  try{
    const obs=require("./order-observation.cjs").capture(dir,a,pins,flagsEvidence);
    assert(!inputProfiles.has(obs.profile_sha256)&&!inputPorts.has(obs.port));inputProfiles.add(obs.profile_sha256);inputPorts.add(obs.port);
    row.order_observation=obs;
  }catch{row.failures.push("ORDER_OBSERVATION_UNAVAILABLE");}
  if(a.capture_exit!==0){row.failures.push("STOCK_CAPTURE_REFUSED_OR_INCOMPLETE");continue;}
  try {
   const stem=path.join(dir,a.id),p=read(stem+".pending.json"),bytes=fs.readFileSync(stem+".json"),raw=JSON.parse(bytes),side=read(path.join(dir,"timing",a.id+".json"));
   assert.deepEqual(a,read(stem+".arm.json"));assert.equal(a.capture_exit,0);assert.match(a.nonce,/^[a-f0-9]{32}$/);assert(!nonces.has(a.nonce));nonces.add(a.nonce);
   assert.equal(raw.measurement_run_id,a.nonce);assert.equal(p.measurement_run_id,a.nonce);assert.equal(side.raw_identity.measurement_run_id,a.nonce);assert.equal(side.raw_identity.measurement_origin,p.measurement_origin);assert.equal(raw.measurement_origin,p.measurement_origin);
   assert(!ports.has(p.port));ports.add(p.port);assert.equal(p.measurement_origin,"http://127.0.0.1:"+p.port);assert.equal(p.url,p.measurement_origin+"/view/?measurement_run_id="+a.nonce);assert.equal(p.label,"clock-held-"+k);assert.equal(p.commit,pins.roles.held.source);assert.equal(p.artifact_sha256,pins.roles.held.wheel_sha256);assert.equal(p.build_identity,"wheel:sha256:"+p.artifact_sha256);
   assert.equal(side.requested_url,p.url);assert.equal(side.browser.document_url,p.url);assert.deepEqual(side.errors,[]);assert.equal(side.raw_profile,a.id+".json");assert.equal(side.raw_profile_sha256,hash(bytes));assert.equal(a.raw_sha256,hash(bytes));assert.equal(side.browser.time_origin_epoch_ms,raw.time_origin_epoch_ms);assert.equal(side.raw_identity.time_origin_epoch_ms,raw.time_origin_epoch_ms);
   assert.equal(side.browser.navigation.length,1);assert.equal(side.browser.navigation[0].type,"navigate");assert.equal(side.browser.navigation[0].name,p.url);
   const rows=ledger.filter(x=>x.measurement_run_id===a.nonce);
   if(a.status==="admitted"){admission(a,p,raw,side,pins);assert.deepEqual(rows,[a.ledger_row]);row.stock_admitted=true;row.stock_hard_gate_failed=a.hard_gate_failed;}
   else {assert.equal(a.status,"refused");assert.equal(a.ledger_row,null);assert.equal(rows.length,0);row.stock_refusal=fs.readFileSync(stem+".record.stderr","utf8").includes("trusted input did not span the measured loading window")?"STOCK_INPUT_COVERAGE":"OTHER_STOCK_REFUSAL";}
   row.nonce=a.nonce;row.first_row_ms=raw.first_row_ms;row.stock_coverage_pct=raw.interaction_input_coverage_pct;row.stock_first_input_ms=raw.interaction_input_first_ms;row.stock_last_input_ms=raw.interaction_input_last_ms;row.stock_input_span_ms=raw.interaction_input_span_ms;row.stock_input_count=raw.interaction_inputs;row.stock_window_ms=raw.window_ms;row.server_age_at_time_origin_ms=raw.time_origin_epoch_ms-p.server_spawned_epoch_ms;seq(row.server_age_at_time_origin_ms);
   const launch=read(stem+".json.launch.json"),hostFlags=read(path.join(dir,"browser-file-identity.json")).find(x=>x.file==="/opt/google/chrome/chrome");
   flagsEvidence(launch,a,a.nonce,p.url,p,hostFlags);assert(!profilePaths.has(launch.profile_path_sha256));profilePaths.add(launch.profile_path_sha256);row.launch=launch;
   const timeline=read(stem+".json.input-clock.json");try{row.input=input(timeline,raw,f.obs);}catch{row.failures.push("INPUT_EVIDENCE_INVALID");}
   const server=serverRows(fs.readFileSync(path.join(dir,"server-logs","server-"+p.port+".log"),"utf8"),p.url,"held");assert.deepEqual(server.map(x=>x.role).sort(),["document","shell-style","tokens-style"]);
   let obs=null,net=null;
   if(f.obs){obs=read(stem+".clock.json");assert.equal(obs.server_pid,p.server_pid);assert.equal(obs.chrome_pid,launch.chrome_pid);assert.equal(obs.driver_pid,launch.driver_pid);assert(!obs.host.error && obs.host.reason==="first row observed");assert(obs.host.samples.length>=2);validateCalibration(obs,timeline);row.observer_roles=Object.keys(partialNetwork(obs,side,server,p.url));}
   else assert(!fs.existsSync(stem+".clock.json"));
   if(f.net){
     if(fs.existsSync(stem+".netlog-shape.json"))row.shapes=require("./wire-shapes.cjs").verifyCounts(read(stem+".netlog-shape.json"));
     if(fs.existsSync(stem+".netlog.json")){net=read(stem+".netlog.json");assert.equal(row.shapes.invalid_rows,0);assert.equal(row.shapes.events,net.event_count);assert.match(net.raw_sha256,/^[0-9a-f]{64}$/);}
     else{const e=read(stem+".netlog-refusal.json");row.failures.push(require("./private-project.cjs").isCode(e.reason)?e.reason:"NETLOG_PROJECTION_INVALID");}
   }else for(const suffix of [".netlog-shape.json",".netlog.json",".netlog-refusal.json"])assert(!fs.existsSync(stem+suffix));
   if(k==="netlog-only"&&net){try{row.netlog_url_bindings=netlogBindings(net,p.url,side);}catch{row.failures.push("NETLOG_URL_BINDINGS_INVALID");}}
   if(k==="both"&&net&&obs){try{row.four_source=reviewTrace(obs,net,side,server,raw,"held",timeline);}catch{row.failures.push("FOUR_SOURCE_TRACE_INVALID");}}
   // The V2 both-ON check remains a full four-source prerequisite. Control cells without
   // a NetLog cannot use an unverified timeout fallback as evidence of a graceful flush.
   const close=read(stem+".json.close-clock.json");if(!f.net)assert.equal(close.state,"exit_before_stock");
   row.close=require("./input-clock.cjs").validateClose(close,k==="both"?Boolean(row.four_source):f.net?Boolean(row.netlog_url_bindings):true);
   row.complete_evidence=row.failures.length===0;
  } catch {row.failures.push("CELL_EVIDENCE_INVALID");}
 }
 const evidence=summary.rows.every(x=>x.complete_evidence)&&summary.failures.length===0&&c.integrity_ok===true;
 summary.instrumentation_complete=evidence;summary.all_stock_admitted=evidence&&c.status==="completed"&&summary.rows.every(x=>x.stock_admitted);
 summary.status=summary.all_stock_admitted?"completed_diagnostic_only":"incomplete_or_stock_refusal";
 summary.four_source_and_stock_in_both_cell=summary.rows.some(row=>row.cell==="both"&&Boolean(row.four_source)&&row.stock_admitted&&row.complete_evidence);
 fs.writeFileSync(path.join(dir,"first-input-reversed-order.json"),JSON.stringify(summary,null,2)+"\n",{flag:"wx"});if(!summary.all_stock_admitted)process.exitCode=1;
}
if(require.main===module){try{main(process.argv[2]);}catch{process.stderr.write("FACTORIAL_INCOMPLETE\n");process.exitCode=1;}}
module.exports={input,flagsEvidence,netlogBindings,main};
