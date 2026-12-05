import assert from "node:assert/strict";
import {EXPERIMENT,validateNative} from "./native-receipts.mjs";
import {taskPhases} from "./task-contract.mjs";
import {phases as stockPhases} from "./stock-phases.mjs";
import {CONTENT_SHA256,validatePayloadReceipt} from "./payload.mjs";
export {EXPERIMENT,CONTENT_SHA256};
export const CASE="source-minified-2mib",PAIRS=6,CONDITIONS=["baseline","bypass"];
export const SCHEDULE=[...CONDITIONS.map(condition=>({id:`warmup-${condition}`,condition,pair:null,warmup:true})),
  ...Array.from({length:PAIRS},(_,pair)=>(pair%2?[...CONDITIONS].reverse():CONDITIONS)
    .map(condition=>({id:`pair-${pair+1}-${condition}`,condition,pair,warmup:false}))).flat()];
export function requireHosted(env=process.env,platform=process.platform){
  assert.equal(platform,"darwin");
  for(const [key,value] of Object.entries({GITHUB_ACTIONS:"true",RUNNER_ENVIRONMENT:"github-hosted",RUNNER_OS:"macOS",CI:"true",MB_NATIVE_FOREGROUND_EXPERIMENT:EXPERIMENT}))assert.equal(env[key],value,key);
}
const targets={"view-composition":"view-composition","plugin-sdk-views":"sdk-views","view-header":"view-header"};
const finite=t=>assert(Number.isFinite(t)&&t>=0,"invalid page timestamp");
export function orderPhases(sample,expected){
  const record=sample.record,d=record.source_task_diagnostic,q=d.asset_order;
  const values={...taskPhases(record,expected),...stockPhases(record,expected.body_bytes)};
  assert.equal(d.condition,"app");assert.equal(d.slot,sample.slot);
  assert.equal(q?.schema,"native-source-asset-order-receipt/v1");assert.equal(q.arm,sample.condition);assert.equal(q.slot,sample.slot);
  assert.equal(q.time_origin_ms,d.time_origin_ms);assert.equal(q.overflow,0);
  assert.deepEqual(q.ready,{composition:true,header:true,anchors:true,source:true});
  assert(Array.isArray(q.insertions)&&q.insertions.length>=3&&q.insertions.length<=128);
  assert(Array.isArray(q.events)&&q.events.length<=256);
  assert.equal(q.resource_count,q.resources.length);assert(q.resources.length<=256);
  const origin=new URL(d.page_url).origin;
  const validUrl=url=>{const u=new URL(url);assert.equal(u.origin,origin);assert.equal(u.hash,"");assert.equal(u.username,"");assert.equal(u.password,"");return u;};
  const urls=new Set();
  for(const [i,row] of q.insertions.entries()){
    assert.equal(row.sequence,i);finite(row.at_ms);validUrl(row.url);assert(!urls.has(row.url),"duplicate script insertion");urls.add(row.url);
    if(i)assert(row.at_ms>=q.insertions[i-1].at_ms);
    assert.equal(row.async,sample.condition==="bypass"&&row.target!==null,"unexpected script ordering mode");
    if(row.target!==null){assert(Object.hasOwn(targets,row.target));assert.equal(row.bundle,targets[row.target]);assert.equal(new URL(row.url).pathname,`/static/${row.target}.js`);}
    else assert.equal(row.bundle,null);
  }
  for(const [i,event] of q.events.entries()){
    assert.equal(event.sequence,i);finite(event.at_ms);assert(urls.has(event.url));assert(["enter","resolve"].includes(event.edge));
    if(i)assert(event.at_ms>=q.events[i-1].at_ms);
    const insertion=q.insertions.find(x=>x.url===event.url);assert(event.at_ms>=insertion.at_ms);
  }
  for(const row of q.insertions){
    const events=q.events.filter(x=>x.url===row.url);
    assert(events.length===0||events.length===1||events.length===2,"duplicate loader callbacks");
    if(events.length)assert.equal(events[0].edge,"enter");
    if(events.length===2)assert.equal(events[1].edge,"resolve");
  }
  for(const resource of q.resources){
    validUrl(resource.url);assert(urls.has(resource.url));
    for(const k of ["start_ms","response_start_ms","response_end_ms","encoded_bytes","decoded_bytes"])finite(resource[k]);
    assert(resource.start_ms<=resource.response_start_ms&&resource.response_start_ms<=resource.response_end_ms);
  }
  const phase=label=>{const found=record.source_open_diagnostic.phases.filter(x=>x.label===label);assert.equal(found.length,1,label);return found[0].at_ms;};
  const requested=phase("composition.request"),resumed=phase("composition.resumed");finite(requested);
  assert(requested<=phase("file.fetch.start"),"compositor request moved after file request");
  const task=label=>{const found=d.events.filter(x=>x.label===label);assert.equal(found.length,1,label);return found[0].at_ms;};
  for(const name of Object.keys(targets)){
    const inserted=q.insertions.filter(x=>x.target===name);assert.equal(inserted.length,1,name);
    const row=inserted[0],rs=q.resources.filter(x=>x.url===row.url);assert.equal(rs.length,1,"ambiguous target resource");assert.equal(rs[0].initiator_type,"script");
    const prior=d.assets.filter(x=>x.name===row.url);assert.equal(prior.length,1);
    for(const key of ["initiator_type","start_ms","response_start_ms","response_end_ms","encoded_bytes","decoded_bytes"])assert.equal(rs[0][key],prior[0][key],key);
    assert(row.at_ms>=requested&&row.at_ms<=rs[0].start_ms+0.051,"target request moved from original selection point");
    const loads=q.events.filter(x=>x.url===row.url);assert.equal(loads.length,2,"incomplete target readiness handshake");
    assert(task(`asset.${name}.exit`)<=loads[0].at_ms&&loads[0].at_ms<=task(`asset.${name}.load`)&&task(`asset.${name}.load`)<=loads[1].at_ms&&loads[1].at_ms<=resumed);
    values[`asset_${name}_insert_to_resource_ms`]=rs[0].start_ms-row.at_ms;
    values[`asset_${name}_loader_callback_ms`]=loads[1].at_ms-loads[0].at_ms;
  }
  return values;
}
export function admissionErrors(sample,expected){
  try{
    validatePayloadReceipt(expected);assert.equal(sample.case,CASE);assert.equal(sample.engine,"webkit");assert(CONDITIONS.includes(sample.condition));
    assert.equal(sample.error,null);assert.equal(sample.screen_locked,false);
    validateNative(sample.record?.foreground_experiment,{condition:"confirmed",slot:sample.slot});
    const e=sample.record.environment;assert.equal(e.visibility,"visible");assert.equal(e.visibility_at_end,"visible");assert.deepEqual(e.viewport,{width:1200,height:820});assert.equal(e.device_pixel_ratio,1);
    assert.equal(sample.record.engine?.name,"WKWebView");assert.equal(sample.record.engine.macos,"26.7.2");assert.equal(sample.record.engine.webkit_bundle_version,"21624.5.1.11.3");
    assert.equal(sample.record.engine.occlusion_detection_disabled,true);assert(Number.isInteger(sample.record.web_process_pid)&&sample.record.web_process_pid>0);
    orderPhases(sample,expected);return [];
  }catch(error){return [String(error.message??error)];}
}
const median=values=>{const a=values.toSorted((a,b)=>a-b),i=Math.floor(a.length/2);return a.length?a.length%2?a[i]:(a[i-1]+a[i])/2:null;};
export function summarizeForeground(meta,samples){
  const errors=[],expected=meta.expected_source_payload;
  const fixtureMatches=meta.corpora?.["minified-2mib.txt"]?.sha256===CONTENT_SHA256;
  const hostMatches=meta.macos==="26.7.2 (25G332)"&&meta.webkit==="21624.5.1.11.3";
  if(!hostMatches)errors.push("host WebKit or OS identity differs from the completed reference");
  if(!fixtureMatches)errors.push("fixture digest mismatch");
  if(samples.length!==SCHEDULE.length)errors.push(`retained ${samples.length} of ${SCHEDULE.length} slots`);
  const rows=SCHEDULE.map((slot,i)=>{
    const s=samples[i],reasons=s?admissionErrors(s,expected):["not_attempted_or_no_retained_sample"];
    if(s&&(s.slot!==slot.id||s.condition!==slot.condition||s.pair!==slot.pair||s.warmup!==slot.warmup))reasons.push("schedule identity mismatch");
    if(reasons.length)errors.push(`${slot.id}: ${reasons.join("; ")}`);
    return {...slot,admitted:reasons.length===0,refusals:reasons,phases:s&&reasons.length===0?orderPhases(s,expected):null,
      payload_sha256:s?.record?.source_task_diagnostic?.payload?.canonical_json_sha256??null,stock_metrics:s?.metrics??[],load:s?.load_average??null};
  });
  const payloads=new Set(samples.map(s=>s.record?.source_task_diagnostic?.payload?.canonical_json_sha256).filter(x=>x!=null));
  const comparable=hostMatches&&fixtureMatches&&payloads.size===1&&payloads.has(expected?.canonical_json_sha256)&&samples.length<=SCHEDULE.length&&rows.filter(x=>x.warmup).every(x=>x.admitted);
  if(!comparable)errors.push("warm-up, payload or roster identity invalid; comparisons suppressed");
  const blocks=Array.from({length:PAIRS},(_,pair)=>{
    const arms=Object.fromEntries(CONDITIONS.map(c=>[c,rows.find(x=>x.pair===pair&&x.condition===c)]));
    const complete=comparable&&Object.values(arms).every(x=>x.admitted);
    const differences=complete?Object.fromEntries(Object.keys(arms.baseline.phases).map(k=>[k,arms.bypass.phases[k]-arms.baseline.phases[k]])):null;
    return {pair,complete,arms,bypass_minus_baseline_ms:differences};
  });
  const complete=blocks.filter(x=>x.complete),medians={};
  for(const c of CONDITIONS){const keys=new Set(complete.flatMap(b=>Object.keys(b.arms[c].phases)));medians[c]=Object.fromEntries([...keys].map(k=>[k,median(complete.map(b=>b.arms[c].phases[k]))]));}
  const deltaKeys=new Set(complete.flatMap(b=>Object.keys(b.bypass_minus_baseline_ms)));
  return {schema:"native-source-asset-order-summary/v1",experiment:EXPERIMENT,diagnostic_only:true,status:errors.length?"incomplete_or_refused":"complete_diagnostic",errors,
    release_qualification:"unchanged and held; loader treatment is diagnostic only",complete_pairs:complete.length,complete_blocks:complete.length,
    payload_comparable:comparable,rows,blocks,medians,median_paired_difference_ms:Object.fromEntries([...deltaKeys].map(k=>[k,median(complete.map(b=>b.bypass_minus_baseline_ms[k]))]))};
}
