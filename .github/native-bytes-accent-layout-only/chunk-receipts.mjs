import assert from 'node:assert/strict';
import {validateClock} from './clock-contract.mjs';
const round=x=>Math.round(x*10)/10;
const finite=(x,label)=>assert(Number.isFinite(x)&&x>=0,label);
const CLOCK_EPSILON=0.1+1e-9;
// Resource Timing and performance.now share the document clock. Stock exported
// durations round to 0.1 ms; compare them to the retained unrounded boundaries.
export function validateChunkReceipts(result,diagnostic,spec,caseName){
 const resources=diagnostic.chunk_resources,stages=[result.open,...result.clicks],page=new URL(diagnostic.page_url);
 assert(Array.isArray(resources)&&resources.length>=stages.length&&resources.length<=64,'bounded chunk resource history');
 const route='/api/plugin/binary/chunk';
 const endpoint=resources.filter(r=>new URL(r.url).pathname===route);
 assert.equal(endpoint.length,stages.length,'exactly one chunk request per stage');
 const used=new Set();let previousFrame=0;
 for(const[i,s]of stages.entries()){
  const clock=s.diagnostic_clock;assert(clock,'missing stage clock');
  assert.equal(clock.page_time_origin,diagnostic.page_time_origin,'sampled stage document clock');
  validateClock(clock.document_clock,diagnostic.document_clock,diagnostic.page_url);
  assert(clock.document_clock.at_ms>=clock.frame_ms&&clock.document_clock.at_ms<=diagnostic.document_clock.at_ms,'stage receipt lies outside post-frame/pre-postcheck window');
  assert.equal(clock.page_url,diagnostic.page_url,'stage document identity');
  for(const key of ['trigger_ms','dom_ms','force_start_ms','layout_ms','frame_ms'])finite(clock[key],key);
  assert(clock.trigger_ms>=previousFrame&&clock.trigger_ms<=clock.dom_ms&&clock.dom_ms<=clock.force_start_ms&&clock.force_start_ms<=clock.layout_ms&&clock.layout_ms<=clock.frame_ms,'stage chronology');
  if(i===0)assert.equal(clock.trigger_ms,0,'opening trigger');previousFrame=clock.frame_ms;
  const offset=i===0?0:spec.stages[i-1]*1048576,limit=(spec.stages[i]-(i===0?0:spec.stages[i-1]))*1048576;
  const expected=[['limit',String(limit)],['offset',String(offset)],['path',caseName+'.bin']];
  const matches=endpoint.filter(r=>{
   const u=new URL(r.url);return u.origin===page.origin&&u.hash===''&&u.username===''&&u.password===''&&JSON.stringify([...u.searchParams].sort())===JSON.stringify(expected);
  });assert.equal(matches.length,1,'exact fixture/offset/limit resource');const r=matches[0];
  assert(!used.has(r),'resource reused by another stage');used.add(r);
  assert.equal(r.initiator_type,'fetch');for(const key of ['start_ms','response_start_ms','response_end_ms'])finite(r[key],key);
  assert(r.start_ms<=r.response_start_ms&&r.response_start_ms<=r.response_end_ms&&r.response_end_ms>0,'resource chronology');
  assert(r.start_ms+CLOCK_EPSILON>=clock.trigger_ms&&r.response_end_ms<=clock.dom_ms+CLOCK_EPSILON,'response outside stage DOM window');
  assert.deepEqual(clock.stock_request,{start:r.start_ms,response_end:r.response_end_ms},'stock request must select this exact response');
  assert.equal(resources.filter(x=>x.start_ms===r.start_ms&&x.response_end_ms===r.response_end_ms).length,1,'ambiguous stock request timestamps');
  for(const[key,raw]of Object.entries({dom_ms:clock.dom_ms-clock.trigger_ms,layout_ms:clock.layout_ms-clock.trigger_ms,frame_ms:clock.frame_ms-clock.trigger_ms,
   dom_to_force_ms:clock.force_start_ms-clock.dom_ms,force_layout_ms:clock.layout_ms-clock.force_start_ms,
   after_response_ms:clock.layout_ms-r.response_end_ms,response_to_dom_ms:clock.dom_ms-r.response_end_ms,
   [i===0?'response_end_ms':'response_ms']:r.response_end_ms-clock.trigger_ms}))assert.equal(s[key],round(raw),'stock duration reconciliation: '+key);
 }
 return true;
}
