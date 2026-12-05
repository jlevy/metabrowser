"use strict";
const {test}=require("node:test"),assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path");
const {roles,target,expectedUrls,urlDigest,collectCDP,projectNetlog}=require("./network.cjs"),{serverRows,reviewTrace,roster,admission}=require("./review.cjs"),{shards,units,experiment}=require("./schedule.cjs");
const pilot=require("./study.json").pilot,arm="held",nonce="abcdef0123456789".repeat(2),doc="http://127.0.0.1:9000/view/?measurement_run_id="+nonce;
const expected=expectedUrls(doc,arm),[url,css,tokens]=Object.values(expected);
test("main counterbalance or separate one-capture pilot",()=>{
  if(pilot){assert.deepEqual(shards,["pilot"]);assert.deepEqual(units("pilot"),[{"id":"pilot-u01","kind":"both","roles":["held"]},{"id":"pilot-u02","kind":"neither","roles":["held"]},{"id":"pilot-u03","kind":"observer-only","roles":["held"]},{"id":"pilot-u04","kind":"netlog-only","roles":["held"]}]);return;}
  const all=[];
  for(const h of shards){
    const local=units(h);all.push(...local);
    for(const [mode,count] of [["trace",4],["ordinary",2]]){
      const selected=local.filter(u=>u.kind===mode);assert.equal(selected.length,count);assert.equal(selected.filter(u=>u.roles[0]==="held").length,count/2);
      assert(selected.every(u=>u.roles.includes("held")&&u.roles.includes("published")));
    }
  }
  assert.equal(new Set(all.map(x=>x.id)).size,18);assert.throws(()=>units("pilot"));
});
test("only the three full qualified URLs for this wheel and nonce are accepted",()=>{
  assert.deepEqual([doc,css,tokens].map(u=>target(u,doc,arm)),roles);
  for(const u of [doc.replace(nonce,nonce.slice(1)),css.replace("9000","9001"),css+"&secret=s",tokens+"#x",tokens.replace("0.3.12","0.3.13"),expectedUrls(doc,"published")["shell-style"]])assert.equal(target(u,doc,arm),null);
  assert.throws(()=>expectedUrls(doc.replace("127.0.0.1","offsite.invalid"),arm));
});
function fixture(){
  const handlers={},collector=collectCDP({on:(s,f)=>{handlers[s]=f;}},doc,()=>45,arm);
  const send=(m,x)=>handlers["Network."+m](x);
  const events=[],server=[],cssRows=[],navigation=[];
  for(const [i,u] of [doc,css,tokens].entries()){
    const base={requestId:String(i),loaderId:"loaded",timestamp:.010};
    send("requestWillBeSent",{...base,wallTime:10.01,request:{url:u,headers:{private:"NEVER_RETAIN"}}});
    send("responseReceived",{...base,timestamp:.020,response:{url:u,status:200,connectionId:i,connectionReused:i>0,timing:{requestTime:.010,sendStart:0,sendEnd:1,receiveHeadersEnd:10},headers:{secret:"NEVER_RETAIN"}}});
    send("dataReceived",{...base,timestamp:.030,dataLength:512,encodedDataLength:30,data:"NEVER_RETAIN"});
    send("loadingFinished",{...base,timestamp:.040});
    events.push({type:1,source:{type:1,id:i+1},phase:0,time:10,params:{url:u,headers:"NEVER_RETAIN",source_dependency:{id:10,type:2}}});
    server.push({status:200,bytes:512,start_ms:5,end_ms:6,duration_int_ms:6,arrived_epoch_ms:10011,returned_epoch_ms:10017,role:roles[i],url_sha256:urlDigest(u)});
    const rt={name:u,fetchStart:1,requestStart:5,responseStart:15,responseEnd:35,startup_style_by_probe_rule:true};(i?cssRows:navigation).push(rt);
  }
  events.push({type:2,source:{type:2,id:10},phase:0,time:20,params:{bytes:"NEVER_RETAIN",byte_count:800}});
  const stamp=t=>({mono_ms:t,epoch_ms:10000+t});
  const data={url:doc,before:{before:stamp(1),after:stamp(2),cdp_s:.0015},after:{before:stamp(51),after:stamp(52),cdp_s:.0515},
    navigate_send:stamp(3),navigate_ack:stamp(11),observed_row:stamp(50),errors:[],cdp:collector.finish(),loader_id:"loaded",host:{reason:"first row observed",samples:[1,50].map(t=>({begin_ms:t,end_ms:t+1,processes:["capture-driver","server","renderer","browser","network-service"].map(role=>({role,threads:[[1,2,3,4]]})),system_cpu:"cpu 100",cgroup_cpu:"nr_throttled 1",cpu_pressure:"some total=0"}))}};
  const net=projectNetlog({constants:{logEventTypes:{URL_REQUEST_START_JOB:1,SOCKET_BYTES_RECEIVED:2},logSourceType:{URL_REQUEST:1,SOCKET:2},timeTickOffset:10000},events},doc,arm);
  const cal=(a,b)=>({before:stamp(a),after:stamp(b),cdp_s:(a+b)/2000});
  data.after_calibrations=[cal(71,72),cal(74,75),cal(77,78)];data.after=data.after_calibrations[0];
  const names=["observed_row","stop_row_return","sentinel_begin","sentinel_done","move_send","move_ack","press_send","press_ack","release_send","release_ack","after_cal_begin","after_cal_end"];
  const input={stages:Object.fromEntries(names.map((k,i)=>[k,stamp([50,51,53,54,55,56,57,58,59,60,65,80][i])]))};
  return [data,net,{requested_url:doc,browser:{navigation,css:cssRows,time_origin_epoch_ms:10005}},server,{first_row_ms:40,first_row_render_ms:4},arm,input];
}
test("all sources retain exactly the full-URL digest, including a shared socket",()=>{
  const args=fixture(),r=reviewTrace(...args);
  assert.deepEqual(Object.keys(r.phases),roles);assert.equal(r.phases.document.resource_fetch_to_request_ms,4);
  assert.equal(r.phases["tokens-style"].netlog_url_request,3);assert(!JSON.stringify(args).includes("NEVER_RETAIN"));
  assert(Object.values(r.phases).every(p=>p.shared_socket_reads_in_window===1));
});
test("identity, endpoint, interval and coverage failures produce no cross-clock attribution",()=>{
  for(const change of [a=>a[0].cdp.rows.push(a[0].cdp.rows[0]),a=>a[1].roots.document.push(7),a=>a[0].before.after.mono_ms=100,
    a=>a[0].cdp.rows[1].cache=true,a=>a[0].cdp.rows[0].loaderId="wrong",a=>a[0].host.samples=[],a=>a[3].pop(),a=>a[0].cdp.overflow=true,
    a=>a[0].cdp.rows[0].url_sha256="fff",a=>a[0].cdp.rows[1].response_url_sha256="fff",a=>a[1].bindings[1].url_sha256="fff",a=>a[3][1].url_sha256="fff",
    a=>a[2].browser.css[0].name=css.replace("5b9f","aa99"),a=>a[2].browser.css[0].requestStart=null,a=>a[2].browser.css[0].responseStart=0,
    a=>a[3][1].arrived_epoch_ms=50,a=>a[3][0].returned_epoch_ms=10010,a=>delete a[3][0].arrived_epoch_ms,a=>a[3][0].end_ms=10001,
    a=>a[0].cdp.rows[0].timestamp=.08,a=>a[0].cdp.rows[2].timestamp=.015,a=>a[0].cdp.rows[1].timing.receiveHeadersEnd=NaN,
    a=>a[0].host.samples[1].end_ms=49,a=>a[2].browser.time_origin_epoch_ms=30000,a=>a[0].navigate_ack.epoch_ms=8000,
    a=>a[1].tick_to_unix_ms+=100,a=>a[1].events.at(-1).ms=5000,a=>a[1].bindings[0].ms=300,a=>a[1].events.at(-1).byte_count=0]){
    const args=fixture();change(args);assert.throws(()=>reviewTrace(...args));
  }
});
test("server redaction binds full query and strips unrelated text",()=>{
  const result=serverRows("log metabrowser request t=10.001 -> 10.101 (100 ms) method=GET path="+new URL(doc).pathname+new URL(doc).search+" status=200 bytes=512 start_ms=10 phases=secret-token end_ms=100.1",doc,arm);
  assert.equal(result.length,1);assert.equal(result[0].url_sha256,urlDigest(doc));assert.equal(result[0].end_ms,100.1);assert(!JSON.stringify(result).includes("secret"));
});
test("private invalid NetLog never returns parser excerpts",()=>{
  const {project}=require("./observe.cjs");
  assert.throws(()=>project(__filename,"unused",doc,arm),e=>e.safe_code==="NETLOG_JSON_INVALID");
});
function campaign(){
  const h=shards[0];let n=0;
  const us=units(h).map(u=>({...u,arms:u.roles.map((r,i)=>({role:r,id:u.id+"-s"+(i+1),unit_id:u.id,shard_id:h,kind:u.kind,slot:i+1,status:"admitted",nonce:String(++n).padStart(32,"0")}))}));
  return {shard_id:h,experiment_id:experiment,units:us};
}
test("roster rejects omitted, duplicate, extra and incorrect slot tuples or reused nonces",()=>{
  assert.equal(roster(campaign(),shards[0]).length,pilot?4:12);
  for(const f of [c=>c.units[0].arms.pop(),c=>c.units[0].arms.push(c.units[0].arms[0]),c=>c.units[0].arms[0].role="wrong",
    c=>c.units[0].arms[0].nonce=null,c=>c.units[0].arms[0].id="../other",c=>c.units[1].arms[0].nonce=c.units[0].arms[0].nonce,c=>c.units.reverse()]){
    const c=campaign();f(c);assert.throws(()=>roster(c,shards[0]));
  }
});
test("receipt binds scheduled role/nonce/commit/wheel, immutable pending and raw sidecar",()=>{
  const a=campaign().units[0].arms[0],{roles:pins}=require("../statistical-diagnostic/pins.json"),u=doc.replace(nonce,a.nonce),origin=new URL(u).origin;
  const identity={measurement_run_id:a.nonce,commit:pins[a.role].source,artifact_sha256:pins[a.role].wheel_sha256,build_identity:"wheel:sha256:"+pins[a.role].wheel_sha256};
  a.record_exit=1;a.hard_gate_failed=true;a.ledger_row={...identity,first_row_ms:598};
  const p={...identity,server_spawned_epoch_ms:500,url:u,measurement_origin:origin,label:"clock-"+a.role+"-"+a.kind};
  const raw={measurement_run_id:a.nonce,measurement_origin:origin,time_origin_epoch_ms:1000,first_row_ms:598,first_row_render_ms:4};
  const side={errors:[],requested_url:u,raw_identity:raw,raw_profile:a.id+".json",browser:{time_origin_epoch_ms:1000,document_url:u,navigation:[{name:u,type:"navigate",fetchStart:2,requestStart:4,responseStart:6,responseEnd:9}]}};
  const args=[a,p,raw,side,{roles:pins}];admission(...args);
  for(const change of [x=>x[1].commit=pins.earlier.source,x=>x[1].label="held",x=>x[0].ledger_row.artifact_sha256=pins.earlier.wheel_sha256,x=>x[3].raw_identity.measurement_run_id="bad",x=>x[0].hard_gate_failed=false]){
    const copy=structuredClone(args);change(copy);assert.throws(()=>admission(...copy));
  }
});
test("ordinary capture preserves the authenticated stock driver and single cold navigation",()=>{
  const base=path.join(__dirname,"../statistical-diagnostic/inputs"),stock=fs.readFileSync(path.join(base,"capture-browser.js"),"utf8"),trace=fs.readFileSync(path.join(base,"clock-capture-browser.js"),"utf8");
  assert.equal(require("node:crypto").createHash("sha256").update(stock).digest("hex"),"8e99137cf14f30ecc0839f5c15a4a96f21b54db18b8579cce82fbd0b3671aaa7");
  assert.equal(trace.split('const navReply=await session.send("Page.navigate",{url:options.url})').length,2);
  assert(!trace.includes("Page.reload"));assert(trace.includes('await delay(BROWSER_STARTUP_SETTLE_MS)'));
  for(const text of [trace,fs.readFileSync(path.join(__dirname,"observe.cjs"),"utf8")])assert(!/Fetch\.enable|Network\.setCacheDisabled|Network\.emulateNetworkConditions/.test(text));
});
