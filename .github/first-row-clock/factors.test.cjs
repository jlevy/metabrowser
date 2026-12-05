"use strict";
const {test}=require("node:test"),assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path");
const {cells,actualFlags,pulseTimeline}=require("./factors.cjs"),{audit,int32}=require("./wire-shapes.cjs"),{projectNetlog}=require("./network.cjs"),{units}=require("./schedule.cjs");
test("fixed four assignments and actual/private Chrome flag checks",()=>{
 assert.deepEqual(units("pilot").map(u=>u.kind),["both","neither","observer-only","netlog-only"]);assert.deepEqual(Object.values(cells).map(f=>[f.net,f.obs]),[[true,true],[false,false],[false,true],[true,false]]);
 const file="/private-not-exported",base=["--user-data-dir=/sensitive/profile"],net=["--log-net-log="+file,"--net-log-capture-mode=Default","--net-log-duration=12","--net-log-max-size-mb=16"];
 for(const [k,v] of Object.entries(cells)){const flags=v.net?[...base,...net]:base;const out=actualFlags(flags,k,file);assert(!JSON.stringify(out).includes("sensitive"));assert(!JSON.stringify(out).includes(file));assert.throws(()=>actualFlags([...flags,"--net-log-capture-mode=IncludeSensitive"],k,file));}
});
test("strict signed int32 src and dependency graphs preserve distinct opposite signs and ignore zero",()=>{
 const e=require("./v1-example.json"),doc=e.clock.url,css=e.side.browser.css.map(c=>c.name);
 const ev=(id,type,event,params)=>({source:{id,type},type:event,phase:0,time:"20",params});
 const log={constants:{logEventTypes:{URL_REQUEST_START_JOB:1,SOCKET_BYTES_RECEIVED:2},logSourceType:{URL_REQUEST:1,SOCKET:2},timeTickOffset:"10000"},events:[
   ...[doc,...css].map((url,i)=>ev(-8-i,1,1,{url,source_dependency:{type:2,id:i===0?-12:12}})),ev(-12,2,2,{byte_count:6}),ev(12,2,2,{byte_count:7}),ev(0,1,1,{url:doc})]};
 const c=audit(log);assert.equal(c.source_id.negative,4);assert.equal(c.dependency_id.negative,1);assert.equal(c.source_id.zero,1);assert.equal(c.invalid_rows,0);const out=projectNetlog(log,doc,"held");assert.deepEqual(out.roots.document,[-8]);assert.deepEqual(out.sockets.document,[-12]);assert(out.sockets["tokens-style"].includes(12));
 for(const bad of [undefined,null,"-1",-2147483649,2147483648,1.4]){assert(!int32(bad));for(const k of ["source","dependency"]){const l=structuredClone(log);(k==="source"?l.events[0].source:l.events[0].params.source_dependency).id=bad;assert(audit(l).invalid_rows>0);assert.throws(()=>projectNetlog(l,doc,"held"));}}
 const l=structuredClone(log);l.events[0].phase="SECRET";l.events[2].type=9000;const c2=audit(l);assert.equal(c2.phase.invalid,1);assert.equal(c2.event_type_unknown,1);assert(!JSON.stringify(c2).includes("SECRET"));
});
test("only bounded first-two pulse timestamps are retained",()=>{
 const orig={seen:[],stages:{},mark(k){this.seen.push(k);this.stages[k]={mono_ms:10,epoch_ms:15};}};
 const a=pulseTimeline(orig,0),b=pulseTimeline(orig,1);a.mark("move_send");a.wire("move","send");a.wire("move","reply");a.mark("move_ack");b.mark("move_send");assert.equal(pulseTimeline(orig,2),null);
 assert.deepEqual(orig.seen,["move_send","move_ack"]);assert.equal(orig.pulses.length,2);assert.equal(orig.stages.move_send,orig.pulses[0].move_send);assert.throws(()=>a.wire("move","reply"));
});
test("observer-disabled cells do not enable extra domains; all cells keep exact pulse and fresh nonce",()=>{
 const read=n=>fs.readFileSync(path.join(__dirname,n),"utf8"),campaign=read("../statistical-diagnostic/clock-campaign.cjs"),driver=read("../statistical-diagnostic/inputs/clock-capture-browser.js");
 assert(driver.includes('factors.factors(process.env.CLOCK_CELL).obs?await require'));assert(campaign.includes('if(factors.net)env.CLOCK_NETLOG='));
 assert(campaign.includes('env.METABROWSER_REQUEST_LOG="verbose"'));assert(campaign.includes('if(factors.net){'));assert(campaign.includes('const pending = await launch(arm.role, stem'));
 const src=read("cell-review.cjs");assert(src.includes('if(k==="both"&&net&&obs)'));assert(src.includes('stock_admitted=false')||src.includes('stock_admitted:false'));
});
test("two real event groups bind their own ordered driver marks; missing moves are allowed",()=>{
 const {input}=require("./cell-review.cjs"),stages={},at=n=>({mono_ms:n,epoch_ms:1000+n});
 ["observed_row","stop_row_return","sentinel_begin","sentinel_done"].forEach((k,i)=>stages[k]=at(i));
 const pulses=[0,1].map(i=>{let now=10+i*30;const p={};for(const k of ["move","press","release"])for(const e of ["send","wire_send","wire_reply","ack"]){p[k+"_"+e]=at(now++);if(!i&&["send","ack"].includes(e))stages[k+"_"+e]=p[k+"_"+e];}return p;});
 const events={mousemove:[],mousedown:[[15,15.5],[45,45.5]],mouseup:[[19,19.5],[49,49.5]],click:[[19,19.5],[49,49.5]]};
 const t={stages,pulses,page_events:events,first_trusted:{is_trusted:true,time_origin:1000,listener_now:19.5,event_timestamp:19}};
 const r={time_origin_epoch_ms:1000,profile_started_at_ms:0,interaction_input_first_ms:20,interaction_input_last_ms:50,interaction_input_span_ms:30,window_ms:55};
 assert.equal(input(t,r,false).pulses[1].move.send_to_reply_ms,1);assert.deepEqual(input(t,r,false).trusted_events.click.map(x=>x.wire_window_candidates),[[1],[2]]);
 for(const mutate of [x=>x.pulses[1].press_wire_send=at(0),x=>x.page_events.click.reverse(),x=>x.stages.move_send=at(5),x=>x.first_trusted.is_trusted=false]){
  const v=structuredClone(t);mutate(v);assert.throws(()=>input(v,r,false));
 }
});
test("fixed counters exclude excerpts, inconsistent totals or rows outside the Chromium bounds",()=>{
 const {audit,verifyCounts}=require("./wire-shapes.cjs"),c=audit({constants:{logEventTypes:{A:1},logSourceType:{B:1}},events:[{type:1,phase:0,source:{type:1,id:-2147483648},params:{source_dependency:{type:1,id:2147483647}}}]});
 assert.equal(verifyCounts(c).invalid_rows,0);
 for(const m of [v=>v.raw="private",v=>v.phase.invalid=-1,v=>v.source_id.positive++,v=>v.dependency_absent++,v=>v.events=250001]){const v=structuredClone(c);m(v);assert.throws(()=>verifyCounts(v));}
});
test("dependency-only declarations cannot bridge signed source identities or truncated terminals",()=>{
 const {clock:{url}}=require("./v1-example.json");
 const constants={logEventTypes:{URL_REQUEST_START_JOB:1,SOCKET_BYTES_RECEIVED:2},logSourceType:{URL_REQUEST:1,SOCKET:2,HTTP_STREAM:3,DNS_JOB:4},timeTickOffset:"10000"};
 const event=(type,id,name,params)=>({source:{type,id},type:name,phase:0,time:"21",params});
 const request=type=>event(1,1,1,{url,source_dependency:{type,id:-123}});
 const socket=type=>event(2,5,2,{byte_count:512,source_dependency:{type,id:-123}});
 for(const rows of [[request(3),socket(4)],[socket(4),request(3)],[request(3),event(4,-123,1,{})],[event(4,-123,1,{}),request(3)]]){
  const log={constants,events:rows},shape=audit(log);assert.equal(shape.identity_type_conflict,1);assert.equal(shape.invalid_rows,1);
  assert.throws(()=>projectNetlog(log,url,"held"),/^AssertionError.*NETLOG_EVENT_SHAPE/s);
 }
 for(const type of [1,2,3,4]){
  const noSource=projectNetlog({constants,events:[request(type),socket(type)]},url,"held");
  assert.deepEqual(noSource.sockets.document,type===2?[-123]:[]);assert(!noSource.events.some(e=>e.id===5));
  const seenSource=projectNetlog({constants,events:[request(type),event(type,-123,1,{}),socket(type)]},url,"held");
  assert.deepEqual(seenSource.sockets.document,type===1?[]:type===2?[-123]:[5]);
 }
});
test("NetLog-only requires all three actual measured bindings and socket evidence",()=>{
 const {netlogBindings}=require("./cell-review.cjs"),{expectedUrls}=require("./network.cjs");
 const e=require("./v1-example.json"),url=e.clock.url,urls=expectedUrls(url,"held");
 const constants={logEventTypes:{URL_REQUEST_START_JOB:1,SOCKET_BYTES_RECEIVED:2},logSourceType:{URL_REQUEST:1,SOCKET:2},timeTickOffset:"10000"};
 const events=Object.values(urls).map((u,i)=>({source:{id:-10-i,type:1},type:1,phase:1,time:"20",params:{url:u,source_dependency:{id:17,type:2}}}));
 events.push({source:{id:17,type:2},type:2,phase:0,time:"21",params:{byte_count:210}});
 const build=events=>projectNetlog({constants,events},url,"held"),ok=build(events);
 assert.deepEqual(Object.keys(netlogBindings(ok,url,e.side)),Object.keys(urls));
 for(const subset of [[],events.slice(1),events.slice(0,3)]){
  const p=build(subset);assert.throws(()=>netlogBindings(p,url,e.side));
 }
 for(const change of [p=>p.bindings[0].url_sha256=p.bindings[1].url_sha256,p=>p.roots.document=p.roots["shell-style"],p=>p.bindings[0].ms+=2,p=>p.events[0].source_type="SOCKET",p=>p.sockets.document=[0],p=>p.events.at(-1).byte_count=0]){
  const p=structuredClone(ok);change(p);assert.throws(()=>netlogBindings(p,url,e.side));
 }
 const wrongNonce=url.replace(/[a-f0-9]{32}$/,m=>m.replace(/^./,m[0]==="0"?"1":"0"));assert.throws(()=>netlogBindings(ok,wrongNonce,e.side));
 const wrongSide=structuredClone(e.side);wrongSide.browser.css[0].name+="&stale=1";assert.throws(()=>netlogBindings(ok,url,wrongSide));
});
