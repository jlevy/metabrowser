"use strict";
const fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict");
const {roster,admission,serverRows,reviewTrace}=require("./review.cjs"),{units,experiment}=require("./schedule.cjs");
const {flagsEvidence,input}=require("./cell-review.cjs"),{observeInput}=require("./order-observation.cjs");
const {expectedUrls,roles,urlDigest}=require("./network.cjs"),{verifyCounts}=require("./wire-shapes.cjs"),{hash}=require("./factors.cjs"),{validateClose}=require("./input-clock.cjs");
const read=f=>JSON.parse(fs.readFileSync(f)),seq=(...t)=>assert(t.every((v,i)=>Number.isFinite(v)&&v>=0&&(!i||t[i-1]<=v)));
const traceFiles=[".clock.json",".netlog.json",".netlog-shape.json",".netlog-refusal.json",".json.launch.json",".json.input-clock.json",".json.close-clock.json"];
function browserTiming(side,url,role){
 const allowed=expectedUrls(url,role),browser=side.browser;assert.deepEqual(side.errors,[]);assert.equal(side.requested_url,url);assert.equal(browser.document_url,url);assert.equal(browser.navigation.length,1);assert.equal(browser.navigation[0].type,"navigate");
 const startup=browser.css.filter(t=>t.startup_style_by_probe_rule);assert.deepEqual(startup.map(t=>t.name).sort(),[allowed["shell-style"],allowed["tokens-style"]].sort());
 const result={};for(const r of roles){
  const list=r==="document"?browser.navigation:browser.css.filter(row=>row.startup_style_by_probe_rule);
  const rows=list.filter(x=>x.name===allowed[r]);assert.equal(rows.length,1);const t=rows[0];seq(t.fetchStart,t.requestStart,t.responseStart,t.responseEnd);
  assert(Array.isArray(t.serverTiming));const server=t.serverTiming.filter(s=>s.name==="srv");assert.equal(server.length,1);seq(server[0].duration);
  result[r]={url_sha256:urlDigest(t.name),fetch_start_ms:t.fetchStart,request_start_ms:t.requestStart,headers_to_end_ms:t.responseEnd-t.responseStart,server_timing_ms:server[0].duration};
 }return result;
}
function stockInputs(raw,ledger,hardGateFailed){
 const limits=require("./manifest.json").validated_main.stock_input_limits;
 for(const k of ["first_row_ms","first_row_render_ms","profile_started_at_ms","window_ms","interaction_inputs","interaction_input_first_ms","interaction_input_last_ms","interaction_input_span_ms","interaction_input_coverage_pct"]){
   seq(raw[k]);assert.equal(raw[k],ledger[k]);
 }
 assert(Number.isSafeInteger(raw.interaction_inputs)&&raw.interaction_inputs>=limits.minimum_count);
 assert(raw.interaction_input_coverage_pct>=limits.minimum_coverage_pct&&raw.interaction_input_coverage_pct<=100);
 seq(raw.interaction_input_first_ms,raw.interaction_input_last_ms,raw.window_ms);seq(raw.interaction_input_span_ms,raw.window_ms);
 if(raw.first_row_ms>limits.first_row_gate_ms)assert.equal(hardGateFailed,true);
}
function traceEvidence(stem,dir,arm,p,raw,side,row,profiles){
 const launch=read(stem+".json.launch.json"),hostFile=read(path.join(dir,"browser-file-identity.json")).find(x=>x.file==="/opt/google/chrome/chrome");
 flagsEvidence(launch,{kind:"both"},arm.nonce,p.url,p,hostFile);assert(!profiles.has(launch.profile_path_sha256));profiles.add(launch.profile_path_sha256);
 row.profile_sha256=launch.profile_path_sha256;
 const t=read(stem+".json.input-clock.json");row.input_observation=observeInput(t,side.browser.time_origin_epoch_ms,true);
 if(fs.existsSync(stem+".netlog-shape.json"))row.netlog_shape=verifyCounts(read(stem+".netlog-shape.json"));
 if(fs.existsSync(stem+".netlog-refusal.json")){const reason=read(stem+".netlog-refusal.json").reason;row.netlog_refusal=require("./private-project.cjs").isCode(reason)?reason:"NETLOG_PROJECTION_INVALID";}
 if(!raw||!row.stock_admitted)return;
 input(t,raw,true);assert(!row.netlog_refusal);assert.equal(row.netlog_shape.invalid_rows,0);
 const cd=read(stem+".clock.json"),log=read(stem+".netlog.json");assert.equal(cd.server_pid,p.server_pid);assert.equal(cd.driver_pid,launch.driver_pid);assert.equal(cd.chrome_pid,launch.chrome_pid);assert.equal(log.event_count,row.netlog_shape.events);assert.match(log.raw_sha256,/^[0-9a-f]{64}$/);
 const records=serverRows(fs.readFileSync(path.join(dir,"server-logs","server-"+p.port+".log"),"utf8"),p.url,arm.role);
 const trace=reviewTrace(cd,log,side,records,raw,arm.role,t);
 const close=validateClose(read(stem+".json.close-clock.json"),true);assert.deepEqual(Object.keys(trace.phases).sort(),[...roles].sort());
 row.close=close;row.trace=trace;row.server_age_at_navigation_send_ms=cd.navigate_send.epoch_ms-p.server_spawned_epoch_ms;seq(row.server_age_at_navigation_send_ms);
}
function slotReview(dir,a,row,pins,ledger,ports,profiles){
 const stem=path.join(dir,a.id);assert.deepEqual(read(stem+".arm.json"),a);assert.match(a.nonce,/^[a-f0-9]{32}$/);
 const p=read(stem+".pending.json"),wheel=pins.roles[a.role];assert.equal(p.measurement_run_id,a.nonce);assert.equal(p.commit,wheel.source);assert.equal(p.artifact_sha256,wheel.wheel_sha256);assert.equal(p.build_identity,"wheel:sha256:"+wheel.wheel_sha256);assert.equal(p.label,"clock-"+a.role+"-"+a.kind);assert.equal(p.measurement_origin,"http://127.0.0.1:"+p.port);assert(!ports.has(p.port));ports.add(p.port);
 assert.equal(p.url,p.measurement_origin+"/view/?measurement_run_id="+a.nonce);expectedUrls(p.url,a.role);row.nonce=a.nonce;row.commit=p.commit;row.wheel_sha256=p.artifact_sha256;
 const traced=a.kind==="trace",setup=read(stem+".clock-setup.json"),driver=traced?"clock-capture-browser.js":"capture-browser.js";
 const expectedDriver=require("./manifest.json").files[".github/statistical-diagnostic/inputs/"+driver];
 assert.deepEqual(setup,{id:a.id,nonce:a.nonce,role:a.role,kind:a.kind,driver_sha256:expectedDriver,verbose_server:traced,observer_cell:traced?"both":null,cdp_output_set:traced,netlog_output_set:traced});
 row.driver_sha256=setup.driver_sha256;
 const actual=ledger.filter(x=>x.measurement_run_id===a.nonce),side=read(path.join(dir,"timing",a.id+".json"));assert.equal(side.raw_profile,a.id+".json");
 let raw=null;
 if(fs.existsSync(stem+".json")){
  const bytes=fs.readFileSync(stem+".json");raw=JSON.parse(bytes);assert.equal(a.capture_exit,0);assert.equal(side.raw_profile_present,true);assert.equal(hash(bytes),a.raw_sha256);assert.equal(hash(bytes),side.raw_profile_sha256);assert.equal(raw.measurement_run_id,a.nonce);assert.equal(raw.measurement_origin,p.measurement_origin);assert.equal(side.raw_identity.measurement_run_id,a.nonce);assert.equal(side.raw_identity.measurement_origin,p.measurement_origin);assert.equal(side.raw_identity.time_origin_epoch_ms,raw.time_origin_epoch_ms);assert.equal(raw.time_origin_epoch_ms,side.browser.time_origin_epoch_ms);
  seq(raw.first_row_render_ms,raw.first_row_ms);row.first_row_ms=raw.first_row_ms;row.coverage_pct=raw.interaction_input_coverage_pct;
 }else{assert(a.capture_exit!==0&&a.record_exit===null);assert.equal(side.raw_profile_present,false);}
 if(a.status==="admitted"){assert(raw);assert.deepEqual(actual,[a.ledger_row]);assert.equal(a.ledger_row.label,p.label);admission(a,p,raw,side,pins);stockInputs(raw,a.ledger_row,a.hard_gate_failed);row.stock_admitted=true;row.hard_gate_failed=a.hard_gate_failed;}
 else {assert.equal(a.status,"refused");assert.equal(a.ledger_row,null);assert.deepEqual(actual,[]);row.failures.push("STOCK_ADMISSION_REFUSED");
  const text=[".capture.stdout",".capture.stderr",".record.stdout",".record.stderr"].filter(f=>fs.existsSync(stem+f)).map(f=>fs.readFileSync(stem+f,"utf8")).join("\n");
  row.stock_refusal=text.includes("trusted input count differs from the controlled CDP pulse count")?"TRUSTED_INPUT_COUNT_MISMATCH":text.includes("trusted input did not span the measured loading window")?"STOCK_INPUT_COVERAGE":"OTHER_STOCK_REFUSAL";}
 try {row.browser_timing=browserTiming(side,p.url,a.role);row.server_age_at_time_origin_ms=side.browser.time_origin_epoch_ms-p.server_spawned_epoch_ms;seq(row.server_age_at_time_origin_ms);}catch{row.failures.push("BROWSER_TIMING_INVALID");}
 if(a.kind==="trace"){try{traceEvidence(stem,dir,a,p,raw,side,row,profiles);}catch{delete row.trace;row.failures.push("TRACE_EVIDENCE_INVALID");}}
 else assert(traceFiles.every(f=>!fs.existsSync(stem+f)));
}
function summarize(dir,shard){
 const c=read(path.join(dir,"campaign.json")),pins=require("../statistical-diagnostic/pins.json"),sum={schema:"main-clock-diagnosis/v1",experiment,shard,diagnostic_only:true,qualification_prior:{first_row_ms:598,budget_ms:350,passed:false},complete:false,failures:[],observed:[]};
 const host=c.host_identity;sum.host={runner_id:host?.runner_id,runner_name:host?.runner_name,head:host?.driver_commit};
 let arms;try{arms=roster(c,shard);assert.equal(c.schedule_sha256,require("./manifest.json").schedule_sha256);}catch{arms=null;sum.failures.push("INVALID_SLOT_ROSTER");}
 const f=path.join(dir,"stock-ledger.jsonl"),ledger=fs.existsSync(f)?fs.readFileSync(f,"utf8").trim().split("\n").filter(Boolean).map(JSON.parse):[],ports=new Set(),profiles=new Set();
 for(const u of units(shard))for(const [i,role]of u.roles.entries()){
  const row={id:u.id+"-s"+(i+1),role,mode:u.kind,stock_admitted:false,failures:[]},a=arms?.[sum.observed.length];sum.observed.push(row);
  if(!a){row.failures.push("SLOT_MISSING");continue;}row.stock_status=a.status;row.capture_exit=a.capture_exit;row.record_exit=a.record_exit;
  try{slotReview(dir,a,row,pins,ledger,ports,profiles);}catch{delete row.trace;row.failures.push("SLOT_EVIDENCE_INVALID");}
 }
 sum.complete=c.status==="completed"&&c.integrity_ok===true&&!sum.failures.length&&sum.observed.length===12&&sum.observed.every(x=>x.stock_admitted&&!x.failures.length&&(x.mode!=="trace"||x.trace));
 return sum;
}
if(require.main===module){try{const [dir,shard]=process.argv.slice(2),out=summarize(dir,shard);fs.writeFileSync(path.join(dir,"clock-diagnostic-summary.json"),JSON.stringify(out,null,2)+"\n",{flag:"wx"});if(!out.complete)process.exitCode=1;}catch{process.stderr.write("CAMPAIGN_EVIDENCE_INVALID\n");process.exitCode=1;}}
module.exports={summarize,browserTiming,slotReview,stockInputs};
