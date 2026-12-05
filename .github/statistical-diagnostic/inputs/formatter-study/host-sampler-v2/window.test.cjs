"use strict";
const test=require("node:test"),assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path"),vm=require("node:vm"),{EventEmitter}=require("node:events");
const {start}=require("./window.cjs"),{check,interval,horizon,rowEligibility}=require("./coverage.cjs"),{supervise}=require("./extension.cjs"),{graft,graftHost,sha,pins}=require("./graft.cjs");
const validateCalibration=require("../../cli-0170-formatter-attribution-feasibility/source/.github/first-row-clock/calibration.cjs").validateCalibration;
const identity={uuid:"12345678-1234-1234-1234-123456789abc",pid:99,start_ticks:100};
const controls=["browser","server","capture-driver"].map((role,i)=>({role,pid:i+10,start_ticks:100+i}));
function dry(cost=1,roster=0){
 let now=0,next,dead=false;const messages=[],reads=[];
 const state=start({now:()=>now,identity,controls,read(){const attempt=now;now+=roster;const begin=now;now+=cost;reads.push({attempt,begin,end:now});return {begin_ms:begin,end_ms:now};},
 arm(cb,delay){next={cb,at:now+delay};return 1;},cancel(){next=null;},send(m,cb){messages.push(structuredClone(m));cb?.();},disconnect(){dead=true;}});
 return {messages,reads,get now(){return now;},step(late=0){assert(next);const n=next;next=null;now=n.at+late;n.cb();},stop(){state.message("stop");},abort(){state.message("abort");},finish(){for(let i=0;!dead&&i<500;i++)this.step();assert(dead);}};
}
function fixture(){
 const epoch=1800000000000,stamp=t=>({mono_ms:t,epoch_ms:epoch+t}),cal=t=>({before:stamp(t),after:stamp(t+1),cdp_s:(t+.5)/1000});
 const processes=t=>[...controls,{role:"renderer",pid:20,start_ticks:200},{role:"network-service",pid:21,start_ticks:201}].map(p=>({...p,identity_verified:true,threads:[[p.pid,1000+t*100,500+t*20,t+1]]}));
 const all=Array.from({length:80},(_,i)=>({begin_ms:i*50,end_ms:i*50+1,proc_begin_ms:i*50,proc_end_ms:i*50+1,sequence:i,sample_kind:i===4?"row-stop":"periodic",roster_unreadable_state_count:0,processes:processes(i*50),roster:processes(i*50).map(({role,pid,start_ticks})=>({role,pid,start_ticks})),system_cpu:"cpu 100",cpu_pressure:"some total=0",cgroup_cpu:"usage_usec 10",cgroup_pressure:"some total=0"}));
 const url="http://127.0.0.1:8000/view/?measurement_run_id="+"a".repeat(32),raw={measurement_run_id:"a".repeat(32),measurement_origin:"http://127.0.0.1:8000",time_origin_epoch_ms:epoch+15,profile_started_at_ms:0,window_ms:6000,first_row_ms:180};
 const rawBytes=Buffer.from(JSON.stringify(raw));
 const row={url,chrome_pid:10,server_pid:11,driver_pid:12,errors:[],loader_id:"loader",navigate_send:stamp(10),navigate_ack:stamp(20),observed_row:stamp(200),before:cal(2),after:cal(300),after_calibrations:[300,310,320].map(cal),
 cdp:{overflow:false,rows:[{role:"document",method:"requestWillBeSent",redirect:false,loaderId:"loader",url_sha256:sha(url),timestamp:.015,wallTime:(epoch+15)/1000,host_ms:16}]},
 host:{reason:"first row observed",identity,controls,samples:all.slice(0,5)}};
 const stages={};for(const [i,n] of ["observed_row","stop_row_return","sentinel_begin","sentinel_done","move_send","move_ack","press_send","press_ack","release_send","release_ack","after_cal_begin"].entries())stages[n]=stamp(200+i*2);stages.after_cal_end=stamp(330);
 const ext={status:"observed",sampler_pid:99,cleanup:{status:"confirmed_exit",pid:99,code:0,signal:null,term_sent:false,kill_sent:false},loader_id:row.loader_id,url,time_origin:raw.time_origin_epoch_ms,raw_sha256:sha(rawBytes),pids:[10,11,12],
 after_begin:stamp(5000),after_end:stamp(5030),after_attempts:[5001,5011,5021].map(cal),host:{reason:"deadline",identity,controls,period_ms:50,start_ms:0,deadline_ms:4000,ended_ms:4000,excluded_read:null,samples:all.filter(s=>s.sample_kind==="periodic")}};
 return {row,input:{stages},rawBytes,ext};
}
const checked=f=>check(f.row,f.input,f.rawBytes,f.ext,validateCalibration);
function both(f,fn){for(const s of [...f.row.host.samples,...f.ext.host.samples])fn(s);}
test("actual jitter starts [0,99,149] and forced stop never bursts",()=>{
 const h=dry(.1);h.step(49);h.stop();h.step();h.finish();assert.deepEqual(h.reads.slice(0,3).map(r=>r.begin),[0,99,149]);
 for(let i=1;i<h.reads.length;i++)assert(h.reads[i].begin-h.reads[i-1].begin>=50-1e-9);
 const row=h.messages.find(m=>m.finished),w=h.messages.find(m=>m.window);assert.equal(row.reason,"first row observed");assert.equal(row.samples.at(-1).sample_kind,"row-stop");
 assert.deepEqual(row.samples.slice(0,-1),w.samples.slice(0,row.samples.length-1));assert.equal(w.deadline_ms,4000);
});
test("long refresh and read retain straddling and entirely post-deadline inner reads separately",()=>{
 for(const [cost,roster] of [[4050,0],[1,4050],[93,7]]){const h=dry(cost,roster);h.finish();const w=h.messages.at(-1);assert(w.samples.every(s=>s.end_ms<=4000));assert.equal(w.reason,"deadline");
 if(roster>4000){assert(w.excluded_read.proc_begin_ms>4000);assert.equal(w.excluded_read.begin_ms,0);}if(cost>4000)assert(w.excluded_read.proc_begin_ms<4000&&w.excluded_read.end_ms>4000);}
});
test("cutoff before row preserves full periodic stream and abort remains explicit",()=>{
 const h=dry();h.finish();h.stop();const row=h.messages.find(m=>m.finished),full=h.messages.at(-1);assert.equal(row.reason,"4s observation limit");assert.deepEqual(row.samples,full.samples);
 const a=dry();a.abort();assert.equal(a.messages.at(-1).reason,"partial");assert.equal(a.messages.find(m=>m.finished).reason,"observer error");
});
test("valid bound row prefix, post brackets and original row eligibility",()=>{
 const c=checked(fixture());assert.equal(c.row_host_eligibility.status,"eligible");const result=interval(c,100,250);assert.equal(result.status,"enclosing_sample_counters");assert.equal(result.descriptive_processes.length,5);assert.equal(result.diagnostic_only,true);
});
test("missing/changed fixed controls, renderer churn and missing main TID refuse attribution",()=>{
 for(const change of [s=>s.processes.splice(1,1),s=>{s.processes.find(p=>p.role==="server").start_ticks++;s.roster.find(p=>p.role==="server").start_ticks++;},s=>{s.processes.find(p=>p.role==="renderer").start_ticks++;s.roster.find(p=>p.role==="renderer").start_ticks++;},s=>s.processes.forEach(p=>p.threads=[]),s=>s.processes.find(p=>p.role==="server").threads=[[123,1,2,3]]]){
 const f=fixture();change(f.ext.host.samples[5]);const c=checked(f),r=interval(c,100,400);assert.equal(r.status,"process_counters_insufficient");assert(r.issues.length>0);}
 const f=fixture();f.ext.host.samples.at(-1).processes.find(p=>p.role==="renderer").start_ticks++;f.ext.host.samples.at(-1).roster.find(p=>p.role==="renderer").start_ticks++;assert.equal(interval(checked(f),100,250).status,"process_counters_insufficient");
});
test("long read uncertainty cannot masquerade as narrow enclosing edges",()=>{
 const c={window:3000,min:0,max:0,deadline:4000,controls:[],samples:[{begin_ms:0,end_ms:1050,processes:[],system_cpu:"x",cgroup_cpu:"x",cpu_pressure:"x",cgroup_pressure:"x"},{begin_ms:1135,end_ms:2110,processes:[],system_cpu:"x",cgroup_cpu:"x",cpu_pressure:"x",cgroup_pressure:"x"}]};
 assert.equal(interval(c,1060,1130).status,"edge_uncertainty_exceeds_bound");
 c.samples[0].begin_ms=1040;c.samples[1].end_ms=1140;assert.equal(interval(c,1060,1130).status,"process_counters_insufficient");
});
test("missing host counters and resetting counters remain explicit",()=>{
 const f=fixture();f.ext.host.samples[5].cgroup_pressure="";assert.equal(interval(checked(f),100,400).status,"process_counters_insufficient");
 const g=fixture();g.ext.host.samples[5].processes[0].threads[0][1]=0;assert(interval(checked(g),100,400).issues.some(x=>x.status==="counter_reset"));
});
test("same-child prefix, child pid, baseline and actual cleanup cannot be spliced",()=>{
 for(const mutate of [f=>f.row.host.identity={...identity,uuid:"ffffffff-1234-1234-1234-123456789abc"},f=>f.ext.sampler_pid++,f=>f.row.host.samples[1]=structuredClone({...f.row.host.samples[1],system_cpu:"other"}),f=>f.ext.host.controls=structuredClone(f.ext.host.controls).reverse(),f=>f.ext.cleanup.term_sent=true,f=>f.ext.cleanup.status="exit_unverified"]){const f=fixture();mutate(f);assert.throws(()=>checked(f));}
});
test("row extra cannot precede observation or omit intervening periodic samples",()=>{
 const early=fixture();early.row.observed_row.mono_ms=200.5;early.row.observed_row.epoch_ms+=.5;assert.throws(()=>checked(early),/ROW_READ_PRECEDES_OBSERVATION/);
 const short=fixture();short.row.host.samples=[short.row.host.samples[0],short.row.host.samples.at(-1)];assert.throws(()=>checked(short),/ROW_PREFIX_TRUNCATED/);
 const reordered=fixture();[reordered.ext.host.samples[6],reordered.ext.host.samples[7]]=[reordered.ext.host.samples[7],reordered.ext.host.samples[6]];assert.throws(()=>checked(reordered),/PERIODIC_STREAM_REORDERED/);
});
test("real document request delivery/navigation clocks defeat jointly shifted CDP+wall values",()=>{
 for(const mutate of [d=>{d.timestamp+=1;d.wallTime+=1;},d=>d.host_ms=9,d=>d.host_ms=201]){const f=fixture();mutate(f.row.cdp.rows[0]);assert.throws(()=>checked(f));}
 for(const mutate of [f=>f.ext.after_attempts.reverse(),f=>f.ext.after_attempts.forEach(b=>b.cdp_s+=1),f=>f.ext.raw_sha256="0".repeat(64),f=>f.ext.loader_id="other"]){const f=fixture();mutate(f);assert.throws(()=>checked(f));}
});
test("valid overrun schema includes a refresh whose inner sample begins after cutoff",()=>{
 for(const [inner,end] of [[3995,4005],[4005,4006]]){const f=fixture();const last=f.ext.host.samples.pop();f.ext.host.excluded_read={...last,proc_begin_ms:inner,proc_end_ms:end,end_ms:end};f.ext.host.ended_ms=end;assert.doesNotThrow(()=>checked(f));}
});
test("late row is cutoff, never row-covered; prior independent marks remain diagnostic",()=>{
 const f=fixture();f.row.host={...f.row.host,reason:"4s observation limit",samples:f.ext.host.samples.map((s,i)=>({...s,sequence:i}))};f.ext.host.samples=f.row.host.samples;
 f.row.observed_row.mono_ms=4200;f.row.observed_row.epoch_ms+=4000;
 for(const v of Object.values(f.input.stages)){v.mono_ms+=4000;v.epoch_ms+=4000;}
 for(const b of f.row.after_calibrations){b.before.mono_ms+=4000;b.before.epoch_ms+=4000;b.after.mono_ms+=4000;b.after.epoch_ms+=4000;b.cdp_s+=4;}
 f.row.after=f.row.after_calibrations[0];const raw=JSON.parse(f.rawBytes);raw.first_row_ms=4180;f.rawBytes=Buffer.from(JSON.stringify(raw));f.ext.raw_sha256=sha(f.rawBytes);
 const c=checked(f);assert.equal(c.row_host_eligibility.status,"cutoff_without_row_stop_receipt");assert.equal(interval(c,100,250).status,"edge_uncertainty_exceeds_bound");assert.equal(interval(c,300,450).status,"enclosing_sample_counters");assert.equal(interval(c,100,4500).status,"after_deadline");
 f.row.host.reason="first row observed";assert.throws(()=>checked(f));
});
test("undefined/null absent and unbound scalar marks never qualify horizon",()=>{
 const c=checked(fixture());for(const v of [null,undefined])assert.equal(interval(c,v,100).status,"absent_mark");assert.equal(interval(c,30,31).status,"narrower_than_period");
 const marks={constructor_end:120,first_use_end:150,populated_count:250,same_folder_ready:350};assert.equal(horizon(c,marks).status,"unbound_marks");
 const binding={url:c.url,raw_sha256:c.raw_sha256,time_origin:c.time_origin,measurement_run_id:c.measurement_run_id};
 assert.equal(horizon(c,{marks,binding},r=>r).coverage.page_marks_binding,"validated_receipt");assert.throws(()=>horizon(c,{marks,binding:{...binding,url:"other"}},r=>r));
});
test("TERM/KILL supervision distinguishes unconfirmed, forced and clean exit",async()=>{
 for(const mode of ["clean","term","kill","never"]){const child=new EventEmitter();child.pid=99;child.connected=true;let disconnected=false,unref=false;child.disconnect=()=>{disconnected=true;};child.unref=()=>{unref=true;};const tasks=[];child.kill=s=>{if(mode==="term"&&s==="SIGTERM"||mode==="kill"&&s==="SIGKILL")child.emit("exit",null,s);};
 const p=supervise(child,{arm(fn,ms){const t={fn,ms};tasks.push(t);return t;},cancel(t){if(t)t.cancelled=true;}});
 if(mode==="clean")child.emit("exit",0,null);for(let i=0;i<tasks.length;i++)if(!tasks[i].cancelled)tasks[i].fn();
 const out=await p;assert.equal(out.status,mode==="never"?"exit_unverified":"confirmed_exit");assert.equal(out.term_sent,mode!=="clean");assert.equal(out.kill_sent,["kill","never"].includes(mode));assert.equal(disconnected,mode==="never");assert.equal(unref,mode==="never");assert.equal(out.unverified_detached,mode==="never");}
});
test("actual graft drops counters if PID incarnation changes during schedstat walk",()=>{
 const stock=fs.readFileSync(path.join(__dirname,"../../cli-0170-formatter-attribution-feasibility/source/.github/first-row-clock/host.cjs"),"utf8"),source=graftHost(stock);
 for(const raced of [false,true]){let stats=0;const fakeFs={readFileSync(name){if(name==="/proc/10/stat"){const fields=Array(20).fill("0");fields[1]="1";fields[19]=String(++stats===2&&raced?101:100);return "10 (owned) "+fields.join(" ");}if(name.endsWith("/schedstat"))return "100 20 3";return "some total=0";},readdirSync(){return ["10"];}};
 const module={exports:{}};vm.runInNewContext(source,{module,require:n=>n==="node:fs"?fakeFs:require(n),process});const sample=module.exports.sample([{pid:10,role:"browser",start_ticks:100}],null);
 assert.equal(stats,2);assert.equal(sample.processes.length,raced?0:1);if(!raced)assert.equal(sample.processes[0].identity_verified,true);}
});
test("a fresh roster is gathered each actual read and retains candidates even without counters",()=>{
 let calls=0,sends=[],next;const processMock=new EventEmitter();Object.assign(processMock,{platform:"linux",env:{GITHUB_ACTIONS:"true"},argv:["node","host","10","11","12"],pid:99,send(m,cb){sends.push(m);cb?.();},disconnect(){},exit(){}});
 let now=0;const module={exports:{}};vm.runInNewContext(fs.readFileSync(path.join(__dirname,"window.cjs"),"utf8"),{module,require,process:processMock,setTimeout(cb){next=cb;return 1;},clearTimeout(){}});
 const api={clock:()=>now,cgroupDir:()=>null,pidState:pid=>({start_ticks:pid+100}),processRoster(){calls++;return Object.assign([...controls,...(calls===2?[{role:"renderer",pid:77,start_ticks:177}]:[])],{unreadable_state_count:0});},sample(){const begin=now;now++;return {begin_ms:begin,end_ms:now,processes:[]};}};
 module.exports.run(api);now=50;next();now=100;next();processMock.emit("message","abort");const w=sends.find(m=>m.window);assert.equal(calls,3);assert(w.samples[1].roster.some(p=>p.pid===77));assert(!w.samples[0].roster.some(p=>p.pid===77));
 const f=fixture();f.ext.host.samples[5].roster.push({role:"renderer",pid:77,start_ticks:177});assert.equal(interval(checked(f),100,400).status,"process_counters_insufficient");
});
test("interior slow reads, final original CDP bracket and input origin cannot bypass coverage",()=>{
 const c=checked(fixture()),base=c.samples[0];c.samples=[[0,1],[50,51],[100,101],[150,450],[450,750],[800,801],[850,851]].map(([begin_ms,end_ms])=>({...base,begin_ms,end_ms}));assert.equal(interval(c,60,810).status,"edge_uncertainty_exceeds_bound");
 const f=fixture();f.row.after_calibrations[2].cdp_s=99;assert.throws(()=>checked(f));
 for(const group of ["original","later"]){const bad=fixture();(group==="original"?bad.row.after_calibrations:bad.ext.after_attempts)[1].cdp_s+=.005;assert.throws(()=>checked(bad));}
 const g=fixture();g.input.first_trusted={time_origin:JSON.parse(g.rawBytes).time_origin_epoch_ms+1};assert.throws(()=>checked(g),/INPUT_TIME_ORIGIN_MISMATCH/);
 g.input.first_trusted.time_origin--;assert.equal(checked(g).input_origin_status,"matched");
});
test("a stable replacement control never contributes descriptive CPU for the original",()=>{
 const f=fixture();for(const s of f.ext.host.samples.filter(s=>s.begin_ms>=250)){for(const list of [s.processes,s.roster])list.find(p=>p.role==="server").start_ticks++;}
 const result=interval(checked(f),300,450);assert.equal(result.status,"process_counters_insufficient");assert(!result.descriptive_processes.some(p=>p.role==="server"));assert(result.descriptive_processes.some(p=>p.role==="browser"));
});
test("roster candidate without counters in first enclosing sample remains insufficient",()=>{
 for(const role of ["renderer","network-service"]){const f=fixture(),s=f.ext.host.samples.find(s=>s.begin_ms===100);s.processes=s.processes.filter(p=>p.role!==role);const result=interval(checked(f),100,250);
 assert.equal(result.status,"process_counters_insufficient");assert(result.issues.some(x=>x.role===role&&x.status==="candidate_counters_missing_or_ambiguous"));assert(result.descriptive_processes.some(p=>p.role==="browser"));}
});
test("real roster exposes unreadable live descendant and unidentified census states",()=>{
 const stock=fs.readFileSync(path.join(__dirname,"../../cli-0170-formatter-attribution-feasibility/source/.github/first-row-clock/host.cjs"),"utf8"),source=graftHost(stock);
 const fakeFs={readdirSync(){return ["10","11","12","20","21","99"];},readFileSync(name){
   const m=name.match(/^\/proc\/(\d+)\/(stat|cmdline)$/);assert(m);const pid=Number(m[1]);if(pid===99)throw Error("unreadable");
   if(m[2]==="cmdline"){if(pid===21)throw Error("unreadable");return "--type=renderer";}
   const fields=Array(20).fill("0");fields[1]=pid>=20?"10":"1";fields[19]=String(pid+100);return `${pid} (owned) `+fields.join(" ");
 }};
 const module={exports:{}};vm.runInNewContext(source,{module,require:n=>n==="node:fs"?fakeFs:require(n),process});const roster=module.exports.processRoster(10,11,12);
 assert.equal(roster.unreadable_state_count,1);assert(roster.some(p=>p.pid===20&&p.role==="renderer"));assert(roster.some(p=>p.pid===21&&p.role==="unknown-chrome-descendant"));
 for(const kind of ["unknown","census"]){const f=fixture(),s=f.ext.host.samples[5];if(kind==="unknown")s.roster.push({pid:77,start_ticks:177,role:"unknown-chrome-descendant"});else s.roster_unreadable_state_count=1;
 const r=interval(checked(f),100,250);assert.equal(r.status,"process_counters_insufficient");assert(r.descriptive_processes.some(p=>p.role==="browser"));assert(r.issues.some(x=>x.role==="process_census"));}
});
const archive=process.env.FORMATTER_CLOCK_H01;
test("authenticated historical lineage preserves calibration and post-stock-only graft",{skip:!archive},()=>{
 const inputs=path.join(archive,"clock-inputs"),dir=path.join(archive,"campaign"),read=n=>fs.readFileSync(path.join(dir,n));
 const rb=read("h01-u01-s1.clock.json"),ib=read("h01-u01-s1.json.input-clock.json"),raw=JSON.parse(read("h01-u01-s1.json"));
 assert.equal(sha(rb),"9abb689a27a2d6bb26077dadd89b2f78442848cd07a4a7465d670b5330e84570");assert.equal(sha(ib),"980bdf83f1255daa76cf5bb64e3aea2a4d3b907528f6cd003affa9d4c6c580a2");
 const row=JSON.parse(rb),input=JSON.parse(ib);validateCalibration(row,input);assert.equal(rowEligibility(row).status,"eligible");assert.equal(raw.first_row_ms,503);
 const source=graft(inputs);for(const n of Object.keys(pins))new vm.Script(source[n]);assert.equal(sha(source["calibration.cjs"]),pins["calibration.cjs"]);
 assert.equal(source["clock-capture-browser.js"].split("\n").filter(s=>!s.includes("await clockObserver?.finishWindow(options)")).join("\n"),fs.readFileSync(path.join(inputs,"clock-capture-browser.js"),"utf8"));
 assert(source["clock-capture-browser.js"].indexOf("await clockObserver?.finishWindow(options)")>source["clock-capture-browser.js"].lastIndexOf('await require("./post-profile-timing.cjs").retain'));
 // The archive has no v2 sampler identity or later window. It must never be relabeled prospective.
 assert.throws(()=>check(row,input,read("h01-u01-s1.json"),fixture().ext,validateCalibration));
});
module.exports={fixture};
