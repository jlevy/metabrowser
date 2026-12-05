"use strict";
const fs=require("node:fs"),path=require("node:path"),test=require("node:test"),assert=require("node:assert/strict"),vm=require("node:vm"),{readPage,urls,observe}=require("./formatter-observe.cjs"),{view}=require("./formatter-review.cjs"),pins=require("./formatter-assets.json");
const url="http://127.0.0.1:9031/view/?measurement_run_id="+"4".repeat(32),allow=urls(url);
function samples(frames){
 const scripts=Object.values(allow).map(src=>({src,async:false,defer:false,type:""})),resources=scripts.map(({src},i)=>({name:src,initiatorType:"script",startTime:5,requestStart:6,responseStart:7,responseEnd:8,responseStatus:200,decodedBodySize:Object.values(pins)[i].bytes}));
 return vm.runInNewContext("("+readPage.toString()+")(url,allow)",{url,allow,location:{href:url},document:{scripts},PerformanceObserver:{supportedEntryTypes:["long-animation-frame"]},performance:{now:()=>150,timeOrigin:1000,getEntriesByType:t=>t==="resource"?resources:frames}});
}
const klass={sourceURL:allow.formatter,invoker:allow.formatter,invokerType:"classic-script",windowAttribution:"self",startTime:11,executionStart:13,duration:54,pauseDuration:0,forcedStyleAndLayoutDuration:0};
const side={errors:[],requested_url:url,browser:{document_url:url,time_origin_epoch_ms:1000,navigation:[{type:"navigate",name:url}]}},raw={profile_started_at_ms:0,window_ms:100,first_row_ms:70,time_origin_epoch_ms:1000,resource_timing_buffer_full:0,startup_script_paths:Object.values(pins).map(x=>x.path),label_totals:[{label:"renderTreeNodes:root",first_end_ms:70,first_duration_ms:3}]};
const browser=require("../statistical-diagnostic/pins.json").browser;
const make=frames=>({browser,page:JSON.parse(JSON.stringify(samples(frames))),source:Object.fromEntries(Object.entries(pins).map(([k,p])=>[k,{sha256:p.sha256,bytes:p.bytes}]))});
test("read existing buffers and distinguish the two exact script URL identities",()=>{
 const f={startTime:10,duration:60,scripts:[klass,{...klass,sourceURL:allow.shell,invoker:allow.shell,executionStart:0}]};
 const r=view(make([f]),url,side,raw);assert.equal(r.assets.formatter.scripts[0].execution_to_end_ms,52);assert.equal(r.assets.formatter.scripts[0].start_to_execution_ms,2);assert.equal(r.assets.formatter.scripts[0].relative_to_stock_row,"before");assert.equal(r.assets.shell.scripts[0].execution_to_end_ms,null);assert.equal(r.stock_marks["renderFile:folder"],null);
 assert.equal(view(make([]),url,side,raw).assets.formatter.status,"no_matching_buffered_entry");
 assert.equal(view(make([{...f,scripts:[{...klass,invokerType:"event-listener"}]}]),url,side,raw).assets.formatter.scripts.length,0);
 assert.throws(()=>samples(Array.from({length:200},()=>f)));
 for(const change of [o=>o.source.formatter.sha256="0".repeat(64),o=>o.page.url=url+"x",o=>o.page.time_origin++,o=>o.page.assets.formatter.resource.decoded_bytes--,o=>o.page.assets.formatter.scripts[0].execution_start_ms=4,o=>o.page.assets.formatter.scripts[0].script_duration_ms=200,o=>o.page.assets.formatter.scripts[0].source_url=allow.shell,o=>o.page.assets.formatter.resource_url=allow.shell,o=>{const s=o.page.assets.formatter.scripts[0];s.frame_start_ms=109;s.script_start_ms=110;s.execution_start_ms=111;s.script_duration_ms=10;},o=>o.page.export_at_ms=Infinity]){const x=make([f]);change(x);assert.throws(()=>view(x,url,side,raw));}
});
test("a stock window starting after the formatter cannot be mistaken for the cold-start window",()=>{
 const observed=make([{startTime:10,duration:60,scripts:[klass]}]);
 assert.equal(view(observed,url,side,raw).assets.formatter.scripts[0].script_start_ms,11);
 const late={...raw,profile_started_at_ms:30,window_ms:70};
 assert.equal(late.profile_started_at_ms+late.window_ms,raw.window_ms);
 assert.throws(()=>view(observed,url,side,late),/COLD_START_WINDOW_REQUIRED/);
});
test("exact archived driver differs by one post-stock-finalizer addition; only one cold ordinary held slot",()=>{
 const loc=path.join(__dirname,"../statistical-diagnostic/inputs"),original=fs.readFileSync(path.join(loc,"capture-browser.js"),"utf8"),driver=fs.readFileSync(path.join(loc,"formatter-observation.js"),"utf8");
 const suffix='    try {await require("../../first-row-clock/formatter-observe.cjs").retain(session, options);}\n    catch {process.stderr.write("FORMATTER_OBSERVATION_EXPORT_FAILED\\n");}\n';
 assert.equal(driver.split(suffix).length,2);assert.equal(driver.replace(suffix,""),original);assert(driver.indexOf(suffix)>driver.indexOf('await require("./post-profile-timing.cjs").retain'));assert(driver.indexOf(suffix)<driver.lastIndexOf("await cleanupCapture"));
 assert.deepEqual(require("./schedule.cjs").units("pilot"),[{id:"pilot-u01",kind:"ordinary",roles:["held"]}]);
});
test("unauthenticated debugger source, wrong context or duplicate script must fail closed",async()=>{
 for(const failure of ["duplicate","context","source"]){let handler;const mock={on(n,cb){handler=cb;},async send(method,p){if(method==="Browser.getVersion")return browser;if(method==="Debugger.enable"){for(const u of Object.values(allow))handler({url:u,scriptId:"1",executionContextId:1});if(failure==="duplicate")handler({url:allow.formatter,scriptId:"2",executionContextId:2});return {};}
 if(method==="Debugger.getScriptSource")return {scriptSource:"wrong bytes"};
 return {result:{value:p.contextId?failure==="context"?"wrong-url":url:make([]).page}};}};await assert.rejects(()=>observe(mock,url));}
});
test("post-profile inspector hashes genuinely pinned JS bytes and emits only fixed evidence",async()=>{
 const cp=require("node:child_process"),m=require("./manifest.json"),expected=make([{startTime:10,duration:60,scripts:[klass]}]);let handler;
 const roles=Object.keys(pins),source=Object.fromEntries(roles.map(role=>[role,cp.execFileSync("git",["show",m.base+":src/metabrowser"+pins[role].path.split("?")[0]],{encoding:"utf8"})]));
 const s={on(_n,cb){handler=cb;},async send(method,p){
    if(method==="Browser.getVersion")return browser;
    if(method==="Debugger.enable"){for(const key of roles)handler({url:allow[key],scriptId:key,executionContextId:3});return {};}
    if(method==="Debugger.getScriptSource")return {scriptSource:source[p.scriptId]};
    return {result:{value:p.contextId?url:expected.page}};
 }};
 const r=await observe(s,url);assert.deepEqual(r,expected);assert(!JSON.stringify(r).includes("const integerFormatter"));assert.equal(view(r,url,side,raw).assets.formatter.scripts.length,1);
});
