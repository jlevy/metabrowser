"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path");
const {factors}=require("./factors.cjs"),{expectedUrls}=require("./network.cjs");
const read=p=>JSON.parse(fs.readFileSync(p));
function sequence(values){assert(values.every((x,i)=>Number.isFinite(x)&&x>=0&&(i===0||values[i-1]<=x)));}
function ordered(stamps){for(const k of ["mono_ms","epoch_ms"])sequence(stamps.map(s=>s?.[k]));}
function observeInput(t,origin,withObserver){
 const names=["move","press","release"].flatMap(s=>["send","wire_send","wire_reply","ack"].map(k=>s+"_"+k));
 const prep=["observed_row","stop_row_return","sentinel_begin","sentinel_done"];
 const m=t.stages,p=t.pulses;assert(Array.isArray(p)&&p.length===2);
 ordered([...prep.map(k=>m[k]),...p.flatMap(x=>names.map(k=>x[k]))]);
 for(const name of ["move","press","release"])for(const edge of ["send","ack"])assert.deepEqual(p[0][name+"_"+edge],m[name+"_"+edge]);
 if(withObserver)ordered([m.release_ack,m.after_cal_begin,m.after_cal_end]);else assert(!m.after_cal_begin&&!m.after_cal_end);
 const first=t.first_trusted;assert.equal(first?.is_trusted,true);assert.equal(first.time_origin,origin);
 sequence([first.event_timestamp,first.listener_now]);assert(origin>0);
 const trusted={};
 for(const [type,command] of [["mousemove","move"],["mousedown","press"],["mouseup","release"],["click","release"]]){
  const entries=t.page_events?.[type];assert(Array.isArray(entries)&&entries.length<=2);
  trusted[type]=entries.map(pair=>{
    assert(Array.isArray(pair)&&pair.length===2);sequence(pair);const [generated,observed]=pair,epoch=origin+observed;
    return {event_timestamp_ms:generated,listener_ms:observed,event_to_listener_ms:observed-generated,
      listener_wire_window_candidates:p.flatMap((r,i)=>epoch>=r[command+"_wire_send"].epoch_ms-3&&epoch<=r[command+"_wire_reply"].epoch_ms+3?[i+1]:[])};
  });
  sequence(trusted[type].map(e=>e.listener_ms));
 }
 assert(trusted.click.length&&Math.abs(trusted.click[0].listener_ms-first.listener_now)<=2);
 return {driver_pulses:p.map(row=>Object.fromEntries(["move","press","release"].map(k=>[k,row[k+"_wire_reply"].mono_ms-row[k+"_wire_send"].mono_ms]))),trusted_page_events:trusted};
}
function capture(dir,a,pins,flagsEvidence){
 const stem=path.join(dir,a.id),p=read(stem+".pending.json"),side=read(path.join(dir,"timing",a.id+".json"));
 assert.deepEqual(a,read(stem+".arm.json"));assert(/^[a-f0-9]{32}$/.test(a.nonce));assert.equal(p.measurement_run_id,a.nonce);
 assert.equal(p.label,"clock-held-"+a.kind);assert.equal(a.role,"held");assert.equal(p.commit,pins.roles.held.source);assert.equal(p.artifact_sha256,pins.roles.held.wheel_sha256);assert.equal(p.build_identity,"wheel:sha256:"+p.artifact_sha256);
 assert.equal(p.measurement_origin,"http://127.0.0.1:"+p.port);assert.equal(p.url,p.measurement_origin+"/view/?measurement_run_id="+a.nonce);expectedUrls(p.url,"held");
 assert.deepEqual(side.errors,[]);assert.equal(side.requested_url,p.url);assert.equal(side.browser.document_url,p.url);assert.equal(side.raw_profile,a.id+".json");assert.equal(side.browser.navigation.length,1);assert.equal(side.browser.navigation[0].type,"navigate");assert.equal(side.browser.navigation[0].name,p.url);
 const launch=read(stem+".json.launch.json"),file=read(path.join(dir,"browser-file-identity.json")).find(x=>x.file==="/opt/google/chrome/chrome");
 flagsEvidence(launch,a,a.nonce,p.url,p,file);const t=read(stem+".json.input-clock.json");
 const outcome={cell:a.kind,nonce:a.nonce,profile_sha256:launch.profile_path_sha256,port:p.port,stock_raw_present:side.raw_profile_present,stock_capture_exit:a.capture_exit};
 if(a.capture_exit!==0){
   assert(a.status==="refused"&&a.record_exit===null&&a.ledger_row===null&&side.raw_profile_present===false&&!fs.existsSync(stem+".json"));
   const output=["stdout","stderr"].map(s=>fs.readFileSync(stem+".capture."+s,"utf8")).join("\n");
   outcome.stock_capture_refusal=output.split("\n").includes("Error: trusted input count differs from the controlled CDP pulse count")?"TRUSTED_INPUT_COUNT_MISMATCH":"OTHER_CAPTURE_REFUSAL";
 }
 outcome.input=observeInput(t,side.browser.time_origin_epoch_ms,factors(a.kind).obs);
 return outcome;
}
module.exports={capture,observeInput};
