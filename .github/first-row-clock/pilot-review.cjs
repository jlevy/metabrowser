"use strict";
const fs=require("node:fs"),path=require("node:path"),crypto=require("node:crypto"),assert=require("node:assert/strict");
const {roster,serverRows,reviewTrace}=require("./review.cjs"),{expectedUrls,roles,urlDigest}=require("./network.cjs");
const read=p=>JSON.parse(fs.readFileSync(p));
const digest=b=>crypto.createHash("sha256").update(b).digest("hex");
const seq=(...xs)=>assert(xs.every((x,i)=>Number.isFinite(x)&&x>=0&&(i===0||x>=xs[i-1])));
function inputEvidence(t,raw){
  const names=["observed_row","stop_row_return","sentinel_begin","sentinel_done","move_send","move_ack","press_send","press_ack","release_send","release_ack","after_cal_begin","after_cal_end"];
  for(const field of ["epoch_ms","mono_ms"])seq(...names.map(k=>t.stages[k]?.[field]));
  const first=t.first_trusted;assert.equal(first.is_trusted,true);assert.equal(first.time_origin,raw.time_origin_epoch_ms);
  seq(first.event_timestamp,first.listener_now);
  // The stock document capture listener runs earlier in this very same click dispatch.
  const recorded=raw.profile_started_at_ms+raw.interaction_input_first_ms;
  assert(Number.isFinite(recorded)&&recorded>=0&&Math.abs(recorded-first.listener_now)<=2);
  const clickEpoch=first.time_origin+first.listener_now;
  assert(clickEpoch>=t.stages.release_send.epoch_ms-3 && clickEpoch<=t.stages.release_ack.epoch_ms+3);
  seq(raw.interaction_input_first_ms,raw.interaction_input_last_ms);seq(raw.interaction_input_span_ms,raw.window_ms);
  const keys=["sentinel_begin","sentinel_done","move_send","move_ack","press_send","press_ack","release_send","release_ack"];
  return {first_trusted:first,stock_first_input_ms:raw.interaction_input_first_ms,stock_last_input_ms:raw.interaction_input_last_ms,stock_span_ms:raw.interaction_input_span_ms,stock_window_ms:raw.window_ms,stock_coverage_pct:raw.interaction_input_coverage_pct,
    phases_ms_after_row:Object.fromEntries(keys.map(k=>[k,t.stages[k].mono_ms-t.stages.observed_row.mono_ms]))};
}
function partialNetwork(data,side,server,url){
  assert.equal(data.url,url);assert.equal(data.cdp.overflow,false);assert.deepEqual(data.errors,[]);
  const urls=expectedUrls(url,"held"),result={};
  for(const role of roles){
    const sha=urlDigest(urls[role]),cd=data.cdp.rows.filter(r=>r.role===role),req=cd.filter(r=>r.method==="requestWillBeSent"),resp=cd.filter(r=>r.method==="responseReceived"),end=cd.filter(r=>r.method==="loadingFinished"),chunks=cd.filter(r=>r.method==="dataReceived");
    assert(req.length===1&&resp.length===1&&end.length===1&&chunks.length);assert(cd.every(r=>r.id===req[0].id&&r.url_sha256===sha));assert.equal(resp[0].response_url_sha256,sha);
    assert.equal(resp[0].status,200);assert.equal(resp[0].cache,false);assert.equal(req[0].redirect,false);assert.equal(req[0].loaderId,data.loader_id);assert.equal(resp[0].loaderId,data.loader_id);
    assert(cd.every(e=>["requestWillBeSent","responseReceived","dataReceived","loadingFinished"].includes(e.method)));
    seq(req[0].timestamp,resp[0].timestamp,...chunks.map(c=>c.timestamp));seq(req[0].timestamp,end[0].timestamp);seq(...cd.map(e=>e.host_ms));
    const rt=(role==="document"?side.browser.navigation:side.browser.css.filter(e=>e.startup_style_by_probe_rule)).filter(e=>e.name===urls[role]);
    assert.equal(rt.length,1);seq(rt[0].fetchStart,rt[0].requestStart,rt[0].responseStart,rt[0].responseEnd);
    const sr=server.filter(x=>x.role===role&&x.url_sha256===sha);assert.equal(sr.length,1);assert.equal(sr[0].status,200);seq(sr[0].arrived_epoch_ms,sr[0].returned_epoch_ms);
    result[role]={url_sha256:sha,cdp_request_id:req[0].id,net_finish_s:end[0].timestamp,renderer_response_notice_s:resp[0].timestamp,renderer_data_notice_s:chunks.map(c=>c.timestamp)};
  }
  return result; // Independent source coverage only. Cross-clock claims require full reviewTrace.
}
function main(dir){
  const summary={prior_run:47495024976,diagnostic_only:true,complete:false,failures:[]},fail=k=>summary.failures.push(k);
  try{
    const c=read(path.join(dir,"campaign.json")),arms=roster(c,"pilot");assert.equal(arms.length,1);
    const arm=arms[0],stem=path.join(dir,arm.id),rawBytes=fs.readFileSync(stem+".json"),raw=JSON.parse(rawBytes),side=read(path.join(dir,"timing",arm.id+".json")),p=read(stem+".pending.json");
    const pins=require("../statistical-diagnostic/pins.json").roles.held;assert.equal(p.commit,pins.source);assert.equal(p.artifact_sha256,pins.wheel_sha256);assert.equal(p.build_identity,"wheel:sha256:"+pins.wheel_sha256);
    assert.equal(raw.measurement_run_id,arm.nonce);assert.equal(p.measurement_run_id,arm.nonce);assert.equal(p.measurement_origin,raw.measurement_origin);
    assert.equal(p.url,p.measurement_origin+"/view/?measurement_run_id="+arm.nonce);assert.equal(side.requested_url,p.url);assert.equal(side.browser.document_url,p.url);assert.equal(side.raw_identity.measurement_run_id,arm.nonce);
    assert.equal(side.raw_profile_sha256,digest(rawBytes));assert.equal(arm.raw_sha256,digest(rawBytes));assert.equal(side.browser.time_origin_epoch_ms,raw.time_origin_epoch_ms);assert.deepEqual(side.errors,[]);
    const stock=read(path.join(dir,"clock-diagnostic-summary.json"));summary.stock_admitted=arm.status==="admitted";summary.stock_record_exit=arm.record_exit;
    summary.stock_observed={first_row_ms:raw.first_row_ms,input_count:raw.interaction_inputs,first_input_ms:raw.interaction_input_first_ms,last_input_ms:raw.interaction_input_last_ms,window_ms:raw.window_ms,coverage_pct:raw.interaction_input_coverage_pct};
    const input=read(stem+".json.input-clock.json");
    try{summary.input=inputEvidence(input,raw);}catch{fail("INPUT_TIMELINE_INVALID");}
    const data=read(stem+".clock.json"),server=serverRows(fs.readFileSync(path.join(dir,"server-logs","server-"+p.port+".log"),"utf8"),p.url,"held");
    assert.equal(data.server_pid,p.server_pid);
    try{summary.three_source_network=partialNetwork(data,side,server,p.url);}catch{fail("THREE_SOURCE_RECEIPTS_INVALID");}
    if(fs.existsSync(stem+".netlog.json")){
      try{assert.equal(data.after_calibrations?.length,3);summary.four_source_trace=reviewTrace(data,read(stem+".netlog.json"),side,server,raw,"held",input);}catch{fail("FOUR_SOURCE_TRACE_INVALID");}
    }else{const r=read(stem+".netlog-refusal.json");const known=require("./private-project.cjs").isCode;summary.netlog_failure=known(r.reason)?r.reason:"NETLOG_PROJECTION_INVALID";fail(summary.netlog_failure);}
    try{summary.close=require("./input-clock.cjs").validateClose(read(stem+".json.close-clock.json"),Boolean(summary.four_source_trace));}catch{fail("BROWSER_CLOSE_EVIDENCE_INVALID");}
    if(!summary.stock_admitted)fail("STOCK_ADMISSION_REFUSED");
    if(stock.complete!==true||c.integrity_ok!==true||c.status!=="completed")fail("CAMPAIGN_INCOMPLETE");
    summary.complete=summary.failures.length===0;
  }catch{fail("PILOT_EVIDENCE_INVALID");}
  fs.writeFileSync(path.join(dir,"pilot-feasibility-v2.json"),JSON.stringify(summary,null,2)+"\n",{flag:"wx"});
  if(!summary.complete)process.exitCode=1;
}
if(require.main===module)main(process.argv[2]);
module.exports={partialNetwork,inputEvidence};
