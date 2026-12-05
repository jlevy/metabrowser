"use strict";
const test=require("node:test"),assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path");
const {partialNetwork,inputEvidence}=require("./pilot-review.cjs"),{project,refusal}=require("./private-project.cjs"),{closeForNetlog}=require("./input-clock.cjs");
const e=require("./v1-example.json");
test("actual pinned pilot keeps renderer and transport notices separate",()=>{
  const map=partialNetwork(e.clock,e.side,e.server,e.clock.url);
  assert.equal(e.clock.cdp.rows.length,18);assert.equal(Object.keys(map).length,3);
  assert(map.document.net_finish_s<map.document.renderer_response_notice_s);
  assert(map["tokens-style"].net_finish_s<map["tokens-style"].renderer_data_notice_s.at(-1));
  assert.equal(e.input.interaction_input_coverage_pct,72.2);
  assert.equal(e.input.window_ms,18124);
  const d=structuredClone(e.clock);d.cdp.rows.find(r=>r.method==="loadingFinished").timestamp=1;assert.throws(()=>partialNetwork(d,e.side,e.server,e.clock.url));
});
test("private failure classes return only fixed public fields",()=>{
  // Inject filesystem reads, independent of host temp permissions or real browsing.
  for(const [bytes,expected] of [[null,"NETLOG_ABSENT"],["","NETLOG_SIZE_INVALID"],['{"secret":"NEVER_PRIVATE"', "NETLOG_JSON_INVALID"],['{"secret":"NEVER_PRIVATE"}',"NETLOG_CONSTANTS_INVALID"],
    [JSON.stringify({constants:{logSourceType:{},logEventTypes:{},timeTickOffset:100},events:[{source:{id:-3},phase:0,type:2}]}),"NETLOG_EVENT_SHAPE"],
    [JSON.stringify({constants:{logSourceType:{},logEventTypes:{},timeTickOffset:"secretNEVER_PRIVATE"},events:[]}),"NETLOG_TIME_INVALID"]]){
    const temp=[],replace=(k,fn)=>{temp.push([k,fs[k]]);fs[k]=fn;};
    try{
      const buffer=Buffer.from(bytes??"");
      replace("openSync",()=>{if(bytes===null)throw Object.assign(Error("NEVER_PRIVATE"),{code:"ENOENT"});return 9;});
      replace("closeSync",()=>{});replace("fstatSync",()=>({size:buffer.length,isFile:()=>true}));
      replace("readSync",(_fd,destination,off,len,pos)=>buffer.copy(destination,off,pos,pos+len));
      assert.throws(()=>project("any","out",e.clock.url,"held"),err=>{
        const redacted=refusal(err);assert.equal(redacted.reason,expected);assert(!JSON.stringify(redacted).includes("PRIVATE"));return true;
      });
    }finally{for(const [name,f]of temp)fs[name]=f;}
  }
  assert.deepEqual(refusal(Error("NEVER_PRIVATE")),{reason:"NETLOG_PROJECTION_INVALID"});
});
test("first trusted click binds real dispatch to stock profiler without extending the window",()=>{
  const keys=["observed_row","stop_row_return","sentinel_begin","sentinel_done","move_send","move_ack","press_send","press_ack","release_send","release_ack","after_cal_begin","after_cal_end"],times=[45,46,47,48,49,50,51,52,53,55,56,60];
  const t={stages:Object.fromEntries(keys.map((k,i)=>[k,{mono_ms:times[i],epoch_ms:10000+times[i]}])),first_trusted:{is_trusted:true,time_origin:10000,event_timestamp:53.1,listener_now:53.9}};
  const r={profile_started_at_ms:0,time_origin_epoch_ms:10000,interaction_input_first_ms:54,interaction_input_last_ms:18020,interaction_input_span_ms:17966,window_ms:18124,interaction_input_coverage_pct:99.1};
  assert.equal(inputEvidence(t,r).stock_first_input_ms,54);
  for(const change of [d=>d.first_trusted.is_trusted=false,d=>d.first_trusted.listener_now=500,d=>d.stages.move_ack.mono_ms=900,d=>delete d.stages.press_ack]){const m=structuredClone(t);change(m);assert.throws(()=>inputEvidence(m,r));}
});
test("pilot retains genuine stock dispatch methods, cadence, settle and unmodified qualification",()=>{
  const file=path.join(__dirname,"../statistical-diagnostic/inputs/clock-capture-browser.js"),s=fs.readFileSync(file,"utf8");
  const original=fs.readFileSync(path.join(__dirname,"../statistical-diagnostic/inputs/capture-browser.js"),"utf8");
  const section=(x,a,b)=>x.slice(x.indexOf(a),x.indexOf(b,x.indexOf(a)));
  const clicks=x=>section(x,"async function dispatchTrustedClickAtPoint(","async function pointForSelector(").match(/await session\.send\("Input\.dispatchMouseEvent", \{[\s\S]*?\}\);/g);
  const strip=x=>x.replace(/,timeline\?edge=>timeline\.wire\("(?:move|press|release)",edge\):null/g,"");assert.deepEqual(clicks(strip(s)),clicks(original));assert.equal(clicks(strip(s)).length,3);
  for(const needle of ["const INPUT_PULSE_INTERVAL_MS = 250","await delay(INPUT_PULSE_INTERVAL_MS)","await delay(CLIENT_COMPLETION_SETTLE_MS)","await waitForClientQuiescence(session, options.timeoutMs)","assertControlledInputCount(payload.interaction_inputs, inputPulseCount)"])assert(s.includes(needle)&&original.includes(needle));
  assert(!s.includes("while (payload.interaction_input_coverage"));assert(s.indexOf('await pilot.closeForNetlog')>s.indexOf('await require("./post-profile-timing.cjs").retain'));
});
test("all three independent post-input calibrations follow the release acknowledgement on both clocks",()=>{
 const {validateCalibration}=require("./calibration.cjs");
 const stamp=x=>({mono_ms:x,epoch_ms:10000+x}),cal=(a,b)=>({before:stamp(a),after:stamp(b),cdp_s:(a+b)/2000});
 const marks=["observed_row","stop_row_return","sentinel_begin","sentinel_done","move_send","move_ack","press_send","press_ack","release_send","release_ack","after_cal_begin","after_cal_end"];
 const input={stages:Object.fromEntries(marks.map((k,i)=>[k,stamp(i===11?90:30+i)]))};
 const data={observed_row:stamp(30.5),before:cal(1,2),after_calibrations:[cal(41,51),cal(52,53),cal(56,57)]};data.after=data.after_calibrations[1];validateCalibration(data,input);
 const attacks=[
  (c,t)=>{c.after_calibrations[0]=structuredClone(c.before);},
  (c,t)=>{c.after_calibrations=[c.before,c.before,c.before];c.after=c.before;},
  (c,t)=>{c.after=structuredClone(c.after_calibrations[2]);},
  (c,t)=>{c.after_calibrations.reverse();},
  (c,t)=>{c.after_calibrations[2]=structuredClone(c.after_calibrations[1]);},
  (c,t)=>{c.after_calibrations[2].cdp_s=c.before.cdp_s;},
  (c,t)=>{c.after_calibrations[2].before.epoch_ms=10010;},
  (c,t)=>{t.stages.after_cal_end.mono_ms=42;},
  (c,t)=>{t.stages.release_ack.epoch_ms=10052;},
  (c,t)=>{c.observed_row.epoch_ms=10025;},
  (c,t)=>{t.stages.stop_row_return.mono_ms=30.1;},
  (c,t)=>{c.after_calibrations=[];},
 ];
 for(const change of attacks){const c=structuredClone(data),t=structuredClone(input);change(c,t);assert.throws(()=>validateCalibration(c,t));}
});
test("graceful close, crash, timeout fallback and closed session remain distinct",async()=>{
 const {EventEmitter}=require("node:events"),{closeForNetlog,validateClose}=require("./input-clock.cjs");
 function child(){return Object.assign(new EventEmitter(),{exitCode:null,signalCode:null});}
 async function observe(mode){
   const proc=child();let sends=0;
   const sess={socket:{readyState:mode==="closed"?3:1},send:async method=>{
     assert.equal(method,"Browser.close");sends++;
     if(mode==="timeout")return new Promise(()=>{});
     assert.equal(proc.listenerCount("exit"),1);
     proc.exitCode=mode==="clean"?0:mode==="nonzero"?7:null;
     proc.signalCode=mode==="crash"?"SIGSEGV":null;
     proc.emit("exit",proc.exitCode,proc.signalCode);
     if(mode==="crash")throw Error("NEVER_EXPORT_CDP");
   }};
   const r=await closeForNetlog(proc,sess,8);assert(!JSON.stringify(r).includes("NEVER_EXPORT_CDP"));assert.equal(sends,mode==="closed"?0:1);return r;
 }
 const qualified=(r,exit)=>({...r,deadline_ms:1500,elapsed_ms:r.state==="timeout"?1502:r.elapsed_ms,final_exit:exit,stock_cleanup:"completed"});
 const clean=await observe("clean");assert.equal(clean.command,"acknowledged");assert.equal(validateClose(qualified(clean,clean.early_exit),true),"clean_browser_exit");
 for(const mode of ["crash","nonzero"]){const r=await observe(mode);assert.equal(r.state,"exit_before_stock");assert.throws(()=>validateClose(qualified(r,r.early_exit),true));}
 const fallback=await observe("timeout");assert.equal(fallback.state,"timeout");assert.equal(fallback.command,"unacknowledged");const ok=qualified(fallback,{code:null,signal:"SIGTERM"});assert.equal(validateClose(ok,true),"stock_cleanup_after_close_timeout");assert.throws(()=>validateClose(ok,false));
 for(const delta of [{elapsed_ms:1},{stock_cleanup:"failed"},{requested:false},{final_exit:{code:null,signal:"SIGSEGV"}},{final_exit:{code:1,signal:null}},{command:"unknown"}])assert.throws(()=>validateClose({...ok,...delta},true));
 const unavailable=await observe("closed");assert.equal(unavailable.state,"session_unavailable");assert.throws(()=>validateClose(qualified(unavailable,{code:0,signal:null}),true));
 const proc=child();proc.exitCode=0;const gone=await closeForNetlog(proc,null,5);assert.equal(gone.state,"already_exited");assert.throws(()=>validateClose(qualified(gone,gone.early_exit),true));
});
