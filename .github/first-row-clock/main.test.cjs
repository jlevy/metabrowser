"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path"),{test}=require("node:test"),{aggregate}=require("./main-aggregate.cjs"),{expectedUrls}=require("./network.cjs"),{browserTiming}=require("./main-review.cjs"),{shards,units,experiment}=require("./schedule.cjs");
test("original 36-slot roster, independently matched machines and no pilot substitutions",()=>{
 const h="a".repeat(40);let salt=0;const input=shards.map((shard,i)=>({shard,experiment,diagnostic_only:true,complete:true,host:{head:h,runner_id:"123:2:capture:"+shard,runner_name:"host"+i},observed:units(shard).flatMap(u=>u.roles.map((role,j)=>({id:u.id+"-s"+(j+1),mode:u.kind,role,stock_admitted:true,nonce:(++salt).toString(16).padStart(32,"0"),failures:[],trace:u.kind==="trace"?{phases:{document:{}, "shell-style":{}, "tokens-style":{}}}:undefined})))}));
 assert.equal(aggregate(input,"123","2",h).fully_joined_traces,24);assert(aggregate(input,"123","2",h).complete);
 for(const mutate of [x=>x.pop(),x=>x[1].host.runner_name=x[0].host.runner_name,x=>x[1].host.runner_id="123:1:capture:h02",x=>x[2].host.head="b".repeat(40),x=>x[1].observed[0].nonce=x[0].observed[0].nonce,x=>x[1].observed[0].id="pilot-u01-s1",x=>x[0].observed[0].role="earlier"]){const x=structuredClone(input);mutate(x);assert.throws(()=>aggregate(x,"123","2",h));}
 const x=structuredClone(input);delete x[0].observed[0].trace;x[0].observed[0].stock_admitted=false;x[0].observed[0].failures=["STOCK_ADMISSION_REFUSED"];const out=aggregate(x,"123","2",h);assert(!out.complete);assert.equal(out.slots,36);assert.equal(out.fully_joined_traces,23);
});
test("per-role browser timing requires both exact current CSS URLs and one stock navigation",()=>{
 const url="http://127.0.0.1:9031/view/?measurement_run_id="+"a".repeat(32);for(const role of ["held","published"]){const urls=Object.values(expectedUrls(url,role)),records=urls.map(name=>({name,type:"navigate",fetchStart:0,requestStart:1,responseStart:4,responseEnd:9,serverTiming:[{name:"srv",duration:2}],startup_style_by_probe_rule:true}));const side={errors:[],requested_url:url,browser:{document_url:url,navigation:records.slice(0,1),css:records.slice(1)}};assert.equal(browserTiming(side,url,role)["tokens-style"].headers_to_end_ms,5); const foreign=structuredClone(side);foreign.browser.css.push({...records[1],name:new URL("/third.css",url).href});assert.throws(()=>browserTiming(foreign,url,role));assert.throws(()=>browserTiming(side,url,role==="held"?"published":"held"));const bad=structuredClone(side);bad.browser.css[0].responseEnd=-1;assert.throws(()=>browserTiming(bad,url,role));}
});
test("trace selection alone enables both observers while ordinary arms use the frozen stock capture",()=>{
 const driver=fs.readFileSync(path.join(__dirname,"../statistical-diagnostic/clock-campaign.cjs"),"utf8");assert(driver.includes('if(traced)env.METABROWSER_REQUEST_LOG="verbose";'));assert(driver.includes('if(traced){\n            env.CLOCK_CELL="both";'));assert(driver.includes('traced ? "inputs/clock-capture-browser.js" : "inputs/capture-browser.js"'));assert(driver.includes('delete env[k]'));
});
test("both build roles require real emitted URL_REQUEST rows with all three bound identifiers and times",()=>{
 const {netlogBindings}=require("./binding-check.cjs"),{projectNetlog}=require("./network.cjs"),url="http://127.0.0.1:9031/view/?measurement_run_id="+"4".repeat(32);
 for(const role of ["held","published"]){
  const names=Object.values(expectedUrls(url,role)),events=names.map((name,i)=>({source:{id:-8-i,type:1},type:1,phase:1,time:"12",params:{url:name,source_dependency:{id:5,type:2}}}));
  events.push({source:{id:5,type:2},type:2,phase:0,time:"13",params:{byte_count:12}});
  const log=projectNetlog({constants:{logSourceType:{URL_REQUEST:1,SOCKET:2},logEventTypes:{URL_REQUEST_START_JOB:1,SOCKET_BYTES_RECEIVED:2},timeTickOffset:10},events},url,role);
  const side={browser:{navigation:[{name:url}],css:names.slice(1).map(name=>({name,startup_style_by_probe_rule:true}))}};
  assert.equal(Object.keys(netlogBindings(log,url,side,role)).length,3);
  for(const bogus of [-999999,999999]){const other=structuredClone(log);other.roots.document=[bogus];other.bindings.find(b=>b.role==="document").id=bogus;assert.throws(()=>netlogBindings(other,url,side,role));}
  for(const f of [x=>x.events=x.events.filter(e=>e.source_type!=="URL_REQUEST"),x=>x.bindings[0].ms+=1,x=>x.events[0].source_type="SOCKET",x=>x.bindings[1].url_sha256=x.bindings[2].url_sha256]){const v=structuredClone(log);f(v);assert.throws(()=>netlogBindings(v,url,side,role));}
 }
});
test("stock raw profile and ledger must agree on input and stock boundaries",()=>{
 const {stockInputs}=require("./main-review.cjs"),p={first_row_ms:350,first_row_render_ms:4,profile_started_at_ms:0,window_ms:100,interaction_inputs:5,interaction_input_first_ms:10,interaction_input_last_ms:90,interaction_input_span_ms:80,interaction_input_coverage_pct:80};
 assert.doesNotThrow(()=>stockInputs(p,{...p},false));
 for(const k of Object.keys(p))assert.throws(()=>stockInputs(p,{...p,[k]:p[k]+1},false));
 for(const b of [{interaction_inputs:4},{interaction_input_coverage_pct:79.9},{first_row_ms:351},{interaction_input_last_ms:101}]){const v={...p,...b};assert.throws(()=>stockInputs(v,{...v},false));}
 const missed={...p,first_row_ms:351};assert.doesNotThrow(()=>stockInputs(missed,{...missed},true));
});
