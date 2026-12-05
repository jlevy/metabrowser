import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
import {webcrypto} from "node:crypto";
import {test} from "node:test";
import {CASE,CONTENT_SHA256,EXPERIMENT,SCHEDULE,admissionErrors,requireHosted,summarizeForeground,taskPhases} from "./contract.mjs";
import {validateNative} from "./native-receipts.mjs";
function native(slot){
  const state={driver_pid:10,frontmost_pid:10,frontmost_owned:true,app_active:true,running_app_active:true,
    key_window:true,main_window:true,visible:true,occlusion_visible:true,regular_activation_policy:true,window_number:5,window_class:"NSWindow"};
  const events=["before_activation","activation_requested","before_navigation","measurement_completed"].map((event,sequence)=>({...state,event,sequence,kind:"marker",notification_pid:null,at_ms:[0,1,1001,9000][sequence]}));
  return {schema:"native-foreground-receipt/v1",experiment:EXPERIMENT,condition:"confirmed",slot,
    settle_seconds:1,activation_api:"NSApplication.activate(ignoringOtherApps:true)",activation_requested_at_ms:0,
    before_navigation:events[2],at_completion:events[3],events,event_overflow:0,refusals:[],
    clock:"ProcessInfo.systemUptime-relative; not subtracted from page performance.now"};
}
function fixture(slot){
  const phases={"file.fetch.start":10,"file.headers.resumed":30,"file.json.start":31,"file.json.resumed":40,
    "task.pre.raf":1,"task.pre.microtask":2,"task.pre.message":3,"task.pre.timer":4,
    "task.post.raf":80,"task.post.microtask":81,"task.post.message":90,"task.post.timer":1080,
    "control.mount.start":41,"control.mount.end":42,"control.layout.start":43,"control.layout.end":75};
  const assets=[],urls={};
  if(slot.condition==="app"){
    for(const [i,name] of ["view-composition","plugin-sdk-views","view-header"].entries()){
      phases[`asset.${name}.enter`]=17+i*3;phases[`asset.${name}.exit`]=18+i*3;phases[`asset.${name}.load`]=19+i*3;
      const url=`http://127.0.0.1:1/static/${name}.js?v=abc`;
      for(const edge of ["enter","exit","load"])urls[`asset.${name}.${edge}`]=url;
      assets.push({name:url,initiator_type:"script",start_ms:12,response_start_ms:13,response_end_ms:16+i*3});
    }
    phases["preview.begin.start"]=5;phases["preview.begin.end"]=6;phases["placeholder.scheduled"]=7;
  }
  const diagnostic={schema:"native-source-task-receipt/v1",condition:slot.condition,slot:slot.id,dropped:0,
    time_origin_ms:1,page_origin:"http://127.0.0.1:1",page_url:`http://127.0.0.1:1/${slot.condition==="app"?"view/minified-2mib.txt":"static/native-source-task-control.html"}`,
    events:Object.entries(phases).map(([label,at_ms])=>({label,at_ms,...(urls[label]?{url:urls[label]}:{}),...(label==="preview.begin.end"?{retained:false}:{})})).sort((a,b)=>a.at_ms-b.at_ms),request_count:1,
    requests:[{name:"http://127.0.0.1:1/api/file?path=minified-2mib.txt",initiator_type:"fetch",start_ms:10,response_start_ms:20,response_end_ms:35,encoded_bytes:FIXTURE_BODY_BYTES,decoded_bytes:FIXTURE_BODY_BYTES}],
    assets,asset_count:assets.length,loaded_dom:slot.condition==="app"?{matches:1,own_text_chars:2097152,own_text_sha256:CONTENT_SHA256,own_text_equals_payload:true}:null,
    payload:{content_chars:2097152,content_utf8_bytes:2097152,content_sha256:CONTENT_SHA256,canonical_json_sha256:"a".repeat(64)}};
  const mounted=slot.condition==="mount", request={...diagnostic.requests[0],transfer_bytes:FIXTURE_BODY_BYTES};
  const stockPhases={"file.fetch.start":10,"file.headers.resumed":30,"file.json.start":31,"file.json.resumed":40,"renderFile.enter":40,
    "composition.resumed":42,"kind.assets.resumed":45,"source.format.start":46,"source.escape.start":47,"source.escape.end":49,"source.format.end":50,
    "source.innerHTML.start":51,"source.innerHTML.end":60,"source.anchors.end":61,"probe.mutation.match":62,"probe.dom.await.resumed":63,
    "probe.forceLayout.start":64,"probe.forceLayout.end":75,"fonts.start":76,"fonts.resumed":77,"stage.commit.start":78,"stage.commit.end":79,
    "probe.raf.enter":80,"probe.postRafTask.enter":1080,"probe.frame.await.resumed":1081};
  return {case:CASE,engine:"webkit",condition:slot.condition,slot:slot.id,pair:slot.pair,warmup:slot.warmup,error:null,screen_locked:false,metrics:[],
    record:{foreground_experiment:native(slot.id),engine:{occlusion_detection_disabled:true},web_process_pid:11,
      environment:{visibility:"visible",visibility_at_end:"visible",viewport:{width:1200,height:820},device_pixel_ratio:1},source_task_diagnostic:diagnostic,
      result:{dom:{initial:{body_children:0,pre_count:0},body_children:mounted?1:0,pre_count:mounted?1:0,pre_is_only_body_child:mounted,
        child_nodes:mounted?[{type:3,chars:2097152}]:[],text_chars:mounted?2097152:0,
        text_sha256:mounted?CONTENT_SHA256:"e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",text_equals_payload:mounted},
        geometry:{root_width:1200,root_height:820,pre_client_width:mounted?1184:null,pre_scroll_width:mounted?20000000:null},
        open:{response_end_ms:35,after_response_ms:40,frame_ms:1081,dom_ms:62,layout_ms:75,loaded:2097152},clicks:[]},
      source_open_diagnostic:{selected_is_unique_exact_request:true,dropped_phases:0,request_overflow:false,profile_error:null,time_origin_ms:1,path:"/view/minified-2mib.txt",
        profile:{labels_overflowed:0,resource_timing_buffer_full:0},exact_match_count:1,broad_match_count:1,selected_open_request:request,
        exact_file_matches:[{...request}],broad_file_matches:[{...request}],phases:Object.entries(stockPhases).map(([label,at_ms])=>({label,at_ms}))}}};
}
const FIXTURE_BODY_BYTES=2_282_095;
const expectedPayload={schema:"native-source-task-payload/v1",url:"http://127.0.0.1:1/api/file?path=minified-2mib.txt",
  body_bytes:FIXTURE_BODY_BYTES,body_sha256:"b".repeat(64),content_sha256:CONTENT_SHA256,canonical_json_sha256:"a".repeat(64)};
const meta={corpora:{"minified-2mib.txt":{sha256:CONTENT_SHA256}},expected_source_payload:expectedPayload};
test("fixed six balanced triples plus three warmups preserve complete roster",()=>{
  assert.equal(SCHEDULE.length,21);assert.equal(SCHEDULE.filter(x=>x.warmup).length,3);
  for(const condition of ["bare","mount","app"]){
    const counts=[0,0,0];for(let p=0;p<6;p++)counts[SCHEDULE.filter(x=>x.pair===p).findIndex(x=>x.condition===condition)]++;
    assert.deepEqual(counts,[2,2,2]);
  }
  const result=summarizeForeground(meta,SCHEDULE.map(fixture));assert.equal(result.status,"complete_diagnostic");assert.equal(result.complete_blocks,6);
  assert.equal(result.medians.bare.post_raf_to_timer_ms,1000);assert.equal(result.medians.app.post_raf_to_message_ms,10);
});
test("different semantic payload, dropped lane or missing arm cannot look complete",()=>{
  for(const change of [x=>{x[4].record.source_task_diagnostic.payload.canonical_json_sha256="b".repeat(64);},
    x=>{x[4].record.source_task_diagnostic.events=x[4].record.source_task_diagnostic.events.filter(e=>e.label!=="task.post.message");},
    x=>{x.pop();},x=>{x[5].record.source_task_diagnostic.dropped=1;},x=>{x[5].record.source_task_diagnostic.requests[0].encoded_bytes=100;}]){
    const input=SCHEDULE.map(fixture);change(input);const result=summarizeForeground(meta,input);assert.equal(result.status,"incomplete_or_refused");assert.equal(result.rows.length,21);
  }
});
test("native guard retains strict marker, activity and loss rules",()=>{
  const n=native("slot");validateNative(n,{condition:"confirmed",slot:"slot"});
  for(const modify of [n=>{n.events=[];},n=>{n.before_navigation.app_active=false;},n=>{n.before_navigation.at_ms=500;},n=>{n.events[3].window_number=8;}]){
    const item=native("slot");modify(item);assert.throws(()=>validateNative(item,{condition:"confirmed",slot:"slot"}));
  }
});
test("app assets, placeholder pairing and native slot identity are checked",()=>{
  for(const modify of [s=>{s.record.source_task_diagnostic.assets=[];},s=>{s.record.source_task_diagnostic.events.push({label:"placeholder.callback.start",at_ms:10});},
    s=>{s.record.foreground_experiment.slot="other";},s=>{s.record.environment.visibility="hidden";}]){
    const sample=fixture(SCHEDULE.find(x=>x.condition==="app"));modify(sample);assert(admissionErrors(sample,expectedPayload).length);
  }
});
test("a negative headers gap is legal and task lanes remain independent",()=>{
  const sample=fixture(SCHEDULE[0]);assert.equal(taskPhases(sample.record,expectedPayload).response_end_to_headers_ms,-5);
  assert.equal(taskPhases(sample.record,expectedPayload).post_raf_to_message_ms,10);assert.equal(taskPhases(sample.record,expectedPayload).post_raf_to_timer_ms,1000);
});
test("observer uses real asynchronous independent lanes and exports only after completion",async()=>{
  let time=0;const events=new Map();
  const context={__mbTaskConfig:{condition:"bare",slot:"mock"},performance:{now:()=>++time,timeOrigin:1,getEntriesByType:()=>[]},
    location:{origin:"http://127.0.0.1:1",href:"http://127.0.0.1:1/static/control.html"},URL,TextEncoder,crypto:webcrypto,
    MessageChannel,setTimeout,clearTimeout,requestAnimationFrame:cb=>setTimeout(cb,0),
    addEventListener:(name,fn)=>events.set(name,fn),removeEventListener:name=>events.delete(name)};
  vm.runInNewContext(fs.readFileSync(new URL("./observer.js",import.meta.url),"utf8"),context);
  context.__mbTaskPayload({content:"synthetic"});
  context.__mbTaskRaf("post");
  const result=await context.__mbTaskFinish();
  assert.equal(result.dropped,0);assert.equal(result.events.filter(x=>x.label.startsWith("task.")).length,8);
  for(const phase of ["pre","post"])for(const lane of ["microtask","message","timer"])assert(result.events.some(x=>x.label===`task.${phase}.${lane}`));
  assert.equal(events.size,0);assert.match(result.payload.canonical_json_sha256,/^[a-f0-9]{64}$/);
});
test("host guard refuses a local machine",()=>{assert.throws(()=>requireHosted({},"darwin"));});
test("same-document origin, exact request identity and stock clock boundaries are mandatory",()=>{
  const mutations=[
    s=>{s.record.source_task_diagnostic.time_origin_ms=0;},
    s=>{delete s.record.source_task_diagnostic.time_origin_ms;},
    s=>{s.record.source_open_diagnostic.time_origin_ms=2;},
    s=>{s.record.source_task_diagnostic.page_origin="http://127.0.0.1:2";},
    s=>{s.record.source_task_diagnostic.requests[0].name="http://127.0.0.1:2/api/file?path=minified-2mib.txt";},
    s=>{s.record.source_open_diagnostic.selected_open_request.start_ms=11;},
    s=>{s.record.source_open_diagnostic.exact_file_matches[0].response_end_ms=36;},
    s=>{s.record.source_open_diagnostic.profile.resource_timing_buffer_full=1;},
    s=>{s.record.result.open.frame_ms+=10;},
    s=>{s.record.result.open.layout_ms+=10;},
    s=>{s.record.source_task_diagnostic.events.find(e=>e.label==="task.post.timer").at_ms=1082;},
    s=>{s.record.source_task_diagnostic.loaded_dom.own_text_sha256="0".repeat(64);},
  ];
  for(const change of mutations){const s=fixture(SCHEDULE.find(x=>x.condition==="app"));change(s);s.record.source_task_diagnostic.events.sort((a,b)=>a.at_ms-b.at_ms);assert(admissionErrors(s,expectedPayload).length);}
});
test("ordered fetch, preview, placeholder and mount phases cannot be missing or inverted",()=>{
  for(const [condition,change] of [
    ["bare",d=>{d.events=d.events.filter(e=>e.label!=="file.fetch.start");}],
    ["bare",d=>{d.events.find(e=>e.label==="file.json.resumed").at_ms=44;}],
    ["mount",d=>{d.events.find(e=>e.label==="control.layout.start").at_ms=81;}],
    ["app",d=>{d.events=d.events.filter(e=>!e.label.startsWith("preview.begin"));}],
    ["app",d=>{d.events.push({...d.events.find(e=>e.label==="preview.begin.start")});}],
    ["app",d=>{delete d.events.find(e=>e.label==="preview.begin.end").retained;}],
    ["app",d=>{d.events.find(e=>e.label==="placeholder.scheduled").at_ms=4;}],
    ["app",d=>{d.events.push({label:"placeholder.callback.start",at_ms:44},{label:"placeholder.callback.end",at_ms:45});}],
  ]){
    const sample=fixture(SCHEDULE.find(x=>x.condition===condition));change(sample.record.source_task_diagnostic);
    sample.record.source_task_diagnostic.events.sort((a,b)=>a.at_ms-b.at_ms);assert(admissionErrors(sample,expectedPayload).length);
  }
});
test("one same-origin asset instance must match entry, exit and loader URLs",()=>{
  for(const change of [
    d=>{d.assets.push({...d.assets[0],initiator_type:"link"});d.asset_count++;},
    d=>{d.assets[0].initiator_type="link";},
    d=>{const old=d.assets[0].name,next=old.replace(":1/",":2/");d.assets[0].name=next;for(const e of d.events)if(e.url===old)e.url=next;},
    d=>{d.events.find(e=>e.label==="asset.view-header.enter").url+="changed";},
    d=>{d.events.find(e=>e.label==="asset.view-header.exit").url=null;},
  ]){const s=fixture(SCHEDULE.find(x=>x.condition==="app"));change(s.record.source_task_diagnostic);assert(admissionErrors(s,expectedPayload).length);}
});
test("observed control DOM, text and overflowing pre geometry cannot be inferred from the condition",()=>{
  for(const change of [
    r=>{r.dom.pre_count=0;},r=>{r.dom.child_nodes[0].type=1;},r=>{r.dom.text_chars=1;},
    r=>{r.dom.text_equals_payload=false;},r=>{r.dom.text_sha256="0".repeat(64);},
    r=>{r.geometry.pre_scroll_width=r.geometry.pre_client_width;},r=>{r.geometry.pre_client_width=null;},
  ]){const s=fixture(SCHEDULE.find(x=>x.condition==="mount"));change(s.record.result);assert(admissionErrors(s,expectedPayload).length);}
  const bare=fixture(SCHEDULE[0]);bare.record.result.dom.body_children=1;assert(admissionErrors(bare,expectedPayload).length);
});
test("ambiguous global payload keeps raw rows but suppresses comparable blocks and every median",()=>{
  const input=SCHEDULE.map(fixture);input[4].record.source_task_diagnostic.payload.canonical_json_sha256="b".repeat(64);
  const result=summarizeForeground(meta,input);
  assert.equal(result.complete_blocks,0);assert.equal(result.payload_comparable,false);
  assert.equal(result.rows.length,21);assert.equal(result.rows.filter(x=>x.phases!==null).length,20);
  assert.equal(result.rows[4].admitted,false);
  assert(result.blocks.every(x=>!x.complete&&x.comparison_refusal));
  assert.deepEqual(result.medians,{bare:{},mount:{},app:{}});
});
test("control HTML has an explicit empty body and no trailing parser whitespace",()=>{
  const html=fs.readFileSync(new URL("../../src/metabrowser/static/native-source-task-control.html",import.meta.url),"utf8");
  assert(html.endsWith("<body></body></html>"));assert.equal(html,html.trimEnd());
});
test("both control conditions read the same response once; only mount adds the unchanged text",async()=>{
  for(const condition of ["bare","mount"]){
    const content="x".repeat(2097152),payload={content},children=[],marks=[];
    let fetches=0,reads=0,retained;
    const context={__mbTaskConfig:{condition,slot:`mock-${condition}`},
      __mbTaskMark:label=>marks.push(label),__mbTaskPayload:value=>{retained=value;},__mbTaskRaf:()=>{},
      __mbTaskFinish:async()=>({complete:true}),innerWidth:1200,innerHeight:820,devicePixelRatio:1,
      TextEncoder,crypto:webcrypto,
      document:{readyState:"complete",visibilityState:"visible",body:{childNodes:children,get firstChild(){return children[0];},appendChild:node=>children.push(node)},
        documentElement:{scrollWidth:1200,scrollHeight:820},querySelector:()=>children.find(x=>x.tag==="pre")??null,querySelectorAll:()=>children.filter(x=>x.tag==="pre"),
        createElement:tag=>({tag,style:{},childNodes:[],clientWidth:1184,scrollWidth:20000000,get textContent(){return this.childNodes.map(x=>x.textContent).join("");},appendChild(node){this.childNodes.push(node);}}),
        createTextNode:text=>({nodeType:3,textContent:text})},
      requestAnimationFrame:callback=>setTimeout(callback,0),
      fetch:async url=>{assert.equal(url,"/api/file?path=minified-2mib.txt");fetches++;return {ok:true,json:async()=>{reads++;return payload;}};}};
    vm.runInNewContext(fs.readFileSync(new URL("./control.js",import.meta.url),"utf8"),context);
    const result=await context.__webkitGate.done;
    assert.equal(fetches,1);assert.equal(reads,1);assert.equal(retained,payload);
    assert.equal(result.result.dom.pre_count,condition==="mount"?1:0);assert.equal(children.length,condition==="mount"?1:0);
    if(condition==="mount"){assert.equal(children[0].childNodes[0].textContent,content);assert.equal(result.result.dom.text_equals_payload,true);}
    assert(marks.indexOf("file.json.resumed")<marks.indexOf("control.mount.start"));
  }
});

test("comparison requires a preflight even when all page payload hashes match one another",()=>{
  const samples=SCHEDULE.map(fixture);
  const missing=summarizeForeground({...meta,expected_source_payload:undefined},samples);
  assert.equal(missing.complete_blocks,0);
  assert.equal(missing.status,"incomplete_or_refused");
  const wrongHash=summarizeForeground({...meta,expected_source_payload:{...expectedPayload,canonical_json_sha256:"e".repeat(64)}},samples);
  assert.equal(wrongHash.complete_blocks,0);
  assert.equal(wrongHash.status,"incomplete_or_refused");
  const wrongOrigin=summarizeForeground({...meta,expected_source_payload:{...expectedPayload,url:expectedPayload.url.replace(":1/",":2/")}},samples);
  assert.equal(wrongOrigin.complete_blocks,0);
});
