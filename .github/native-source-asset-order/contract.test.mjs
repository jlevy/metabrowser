import assert from "node:assert/strict";
import {test} from "node:test";
import {SCHEDULE,admissionErrors,orderPhases,summarizeForeground} from "./contract.mjs";
import {originalFixture,meta} from "./test-fixture.mjs";
Object.assign(meta,{macos:"26.7.2 (25G332)",webkit:"21624.5.1.11.3"});
function fixture(slot){
  const s=originalFixture({...slot,condition:"app"});s.condition=slot.condition;
  Object.assign(s.record.engine,{name:"WKWebView",macos:"26.7.2",webkit_bundle_version:"21624.5.1.11.3"});
  const d=s.record.source_task_diagnostic;
  s.record.source_open_diagnostic.phases.unshift({label:"composition.request",at_ms:9});
  const insertions=d.assets.map((a,i)=>({sequence:i,url:a.name,at_ms:11,async:slot.condition==="bypass",
    target:["view-composition","plugin-sdk-views","view-header"][i],bundle:["view-composition","sdk-views","view-header"][i]}));
  for(const asset of d.assets){asset.encoded_bytes=100;asset.decoded_bytes=100;}
  const events=insertions.flatMap((r,i)=>[{url:r.url,edge:"enter",at_ms:18+i*3},{url:r.url,edge:"resolve",at_ms:19+i*3}]).map((e,i)=>({...e,sequence:i}));
  d.asset_order={schema:"native-source-asset-order-receipt/v1",arm:slot.condition,slot:slot.id,time_origin_ms:d.time_origin_ms,insertions,events,overflow:0,
    resources:d.assets.map(({name,...x})=>({url:name,...x})),resource_count:3,ready:{composition:true,header:true,anchors:true,source:true}};
  return s;
}
test("fixed balanced six pairs and two warmups retain every initial navigation metric",()=>{
  assert.equal(SCHEDULE.length,14);assert.equal(SCHEDULE.filter(x=>x.warmup).length,2);
  for(const condition of ["baseline","bypass"]){const positions=[0,0];for(let p=0;p<6;p++)positions[SCHEDULE.filter(s=>s.pair===p).findIndex(s=>s.condition===condition)]++;assert.deepEqual(positions,[3,3]);}
  const out=summarizeForeground(meta,SCHEDULE.map(fixture));assert.equal(out.status,"complete_diagnostic");assert.equal(out.complete_pairs,6);
  assert.equal(out.medians.baseline.navigation_to_frame_ms,1081);assert.equal(out.median_paired_difference_ms.composition_await_ms,0);
});
test("both warmups must pass semantics and readiness, and never contribute timing",()=>{
  for(const mutate of [s=>{s.record.source_task_diagnostic.payload.canonical_json_sha256="b".repeat(64);},s=>{s.record.source_task_diagnostic.asset_order.ready.header=false;}]){
    const samples=SCHEDULE.map(fixture);mutate(samples[1]);const out=summarizeForeground(meta,samples);assert.equal(out.status,"incomplete_or_refused");assert.equal(out.complete_pairs,0);assert.deepEqual(out.medians.baseline,{});
  }
  const samples=SCHEDULE.map(fixture);samples[0].record.source_task_diagnostic.events.find(x=>x.label==="task.pre.timer").at_ms=6;
  samples[0].record.source_task_diagnostic.events.sort((a,b)=>a.at_ms-b.at_ms);
  const out=summarizeForeground(meta,samples);assert.equal(out.medians.baseline.pre_raf_to_timer_ms,3);
});
test("unknown arms, incorrect ordering and incomplete readiness never look admitted",()=>{
  for(const mutate of [s=>{s.condition="unknown";},s=>{s.record.source_task_diagnostic.asset_order.arm="bypass";},
    s=>{s.record.source_task_diagnostic.asset_order.insertions[0].async=true;},s=>{s.record.source_task_diagnostic.asset_order.events.pop();},
    s=>{s.record.engine.webkit_bundle_version="changed";},s=>{s.record.source_task_diagnostic.asset_order.ready.source=false;},s=>{s.record.source_task_diagnostic.asset_order.overflow=1;},
    s=>{s.record.source_task_diagnostic.asset_order.time_origin_ms=2;},s=>{s.record.source_task_diagnostic.events=s.record.source_task_diagnostic.events.filter(x=>x.label!=="task.post.message");}]){
    const s=fixture(SCHEDULE[0]);mutate(s);assert(admissionErrors(s,meta.expected_source_payload).length);
  }
});
test("target insertion, exact resource and Promise-all chronology cannot be fabricated",()=>{
  for(const mutate of [q=>{q.insertions[0].at_ms=1;},q=>{q.insertions[0].url="http://other.invalid/static/view-composition.js";},
    q=>{q.resources.push({...q.resources[0]});q.resource_count++;},q=>{q.resources[0].response_end_ms++;},
    q=>{q.events[0].at_ms=0;},q=>{q.events[1].at_ms=100;},q=>{q.insertions[0].bundle="shell-tools";}]){
    const s=fixture(SCHEDULE[0]);mutate(s.record.source_task_diagnostic.asset_order);assert.throws(()=>orderPhases(s,meta.expected_source_payload));
  }
});
test("a non-target script must retain FIFO mode in the bypass arm",()=>{
  const s=fixture(SCHEDULE[1]),q=s.record.source_task_diagnostic.asset_order;
  q.insertions.push({sequence:3,url:"http://127.0.0.1:1/static/unrelated.js",at_ms:12,target:null,bundle:null,async:false});
  assert.deepEqual(admissionErrors(s,meta.expected_source_payload),[]);
  q.insertions[3].async=true;assert(admissionErrors(s,meta.expected_source_payload).length);
});
test("missing slots remain explicit and global payload ambiguity suppresses comparisons",()=>{
  const s=SCHEDULE.map(fixture);s.pop();let out=summarizeForeground(meta,s);assert.equal(out.status,"incomplete_or_refused");assert.equal(out.rows.length,14);assert.equal(out.complete_pairs,5);
  const different=SCHEDULE.map(fixture);different[5].record.source_task_diagnostic.payload.canonical_json_sha256="f".repeat(64);
  out=summarizeForeground(meta,different);assert.equal(out.complete_pairs,0);assert.deepEqual(out.medians.bypass,{});
});
