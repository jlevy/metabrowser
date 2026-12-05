import assert from 'node:assert/strict';
import fs from 'node:fs';
import {validateClock} from './clock-contract.mjs';
const config=JSON.parse(fs.readFileSync(new URL('./config.json',import.meta.url)));
const seq=(...xs)=>assert(xs.every((x,i)=>Number.isFinite(x)&&x>=0&&(!i||x>=xs[i-1])),'append phase chronology');
const integer=x=>assert(Number.isSafeInteger(x)&&x>=0,'append phase count');
const kinds=['applyChunk','blocksHtml','insertAdjacentHTML','renderAllLoaded','rebreak','resize.armed','resize.callback','resize.ignored','resize.scheduled','resize.timer'];
export function validatePhases(record,arm){
 const result=record.result,d=result.block_count_diagnostic,p=result.append_phase_diagnostic,spec=config.cases[arm.case];
 assert.equal(p?.schema,'native-bytes-append-phases/v1');assert.equal(p.arm,arm.arm);assert.equal(p.enabled,arm.arm==='B');assert.equal(p.lines_per_block,128);assert.equal(p.limit,256);
 assert.equal(p.overflow,0);assert.equal(p.errors,0);assert.deepEqual(p.open_spans,[]);assert.equal(p.frozen_after_stock_scroll,true);
 assert.equal(p.page_url,d.page_url);assert.equal(p.page_time_origin,d.page_time_origin);assert.equal(p.executing_module_url,d.semantics.module.url);
 validateClock(p.document_clock,d.document_clock,d.page_url);seq(result.layout_scroll_end.at_ms,p.document_clock.at_ms,d.document_clock.at_ms);
 assert(Array.isArray(p.rows)&&p.rows.length<=p.limit);assert.equal(typeof p.counts,'object');
 if(arm.arm==='A'){assert.deepEqual(p.rows,[]);assert.deepEqual(p.counts,{});return{status:'receipt_disabled_control',stock_blocks:128};}
 const stages=[result.open,...result.clicks];
 const forceIntervals=stages.map(stage=>{const c=stage.diagnostic_clock;seq(c.force_start_ms,c.layout_ms);return[c.force_start_ms,c.layout_ms];});
 const counts={},stack=[];let last=p.document_clock.injected_at_ms;
 for(const [i,r]of p.rows.entries()){
  assert.equal(r.id,i);assert(kinds.includes(r.kind));seq(p.document_clock.injected_at_ms,last,r.start_ms,r.end_ms,p.document_clock.at_ms);last=r.start_ms;
  assert(r.data&&r.result);counts[r.kind]=(counts[r.kind]??0)+1;
  // Stock forceLayout is synchronous JS. Independent root work cannot run
  // inside it, including a zero-duration point; coarse-clock boundary ties can.
  if(r.parent_id===null)for(const [begin,end]of forceIntervals)
   assert(begin===end||r.end_ms<=begin||r.start_ms>=end,'root phase overlaps stock forceLayout');
  while(stack.length&&stack.at(-1).id!==r.parent_id){const previous=stack.pop();assert(previous.end_ms<=r.start_ms,'overlapping synchronous sibling/root spans');}
  assert.equal(stack.at(-1)?.id??null,r.parent_id,'non-depth-first synchronous trace');
  if(r.parent_id!==null){integer(r.parent_id);assert(r.parent_id<i);const parent=p.rows[r.parent_id];seq(parent.start_ms,r.start_ms,r.end_ms,parent.end_ms);}
  if(!r.kind.startsWith('resize.'))stack.push(r);
  if(r.kind==='blocksHtml'){
   assert.equal(r.status,'complete');for(const key of ['bytes','loaded_bytes','loaded_chunks','chars_per_line'])integer(r.data[key]);assert(r.data.bytes>0&&r.data.loaded_chunks>0&&r.data.chars_per_line>=16&&r.data.line_height_px>0&&r.data.accent===true);
   for(const k of ['lines','blocks','html_characters'])integer(r.result[k]);assert(r.result.lines>0&&r.result.html_characters>0);assert.equal(r.result.blocks,Math.ceil(r.result.lines/128));
   assert(['applyChunk','renderAllLoaded'].includes(p.rows[r.parent_id]?.kind));
  }else if(r.kind==='insertAdjacentHTML'){
   assert.equal(r.status,'complete');assert.equal(p.rows[r.parent_id]?.kind,'applyChunk');const formatted=p.rows.filter(x=>x.parent_id===r.parent_id&&x.kind==='blocksHtml');assert.equal(formatted.length,1);seq(formatted[0].end_ms,r.start_ms);
   assert.equal(r.data.html_characters,formatted[0].result.html_characters);assert.equal(r.data.bytes,formatted[0].data.bytes);assert.equal(r.data.loaded_bytes,formatted[0].data.loaded_bytes);
  }else if(r.kind==='renderAllLoaded'){
   assert.equal(r.status,'complete');assert.equal(p.rows[r.parent_id]?.kind,'rebreak');const children=p.rows.filter(x=>x.parent_id===r.id);assert.equal(children.length,r.data.loaded_chunks);assert(children.every(x=>x.kind==='blocksHtml'&&x.data.loaded_bytes===r.data.loaded_bytes));
  }else if(r.kind==='rebreak'){
   assert.equal(p.rows[i-1]?.kind,'resize.timer');assert.equal(p.rows[i-1].data.disposed,false);assert.equal(p.rows[i-1].data.loaded_bytes,r.data.loaded_bytes);
   assert.equal(r.parent_id,null);assert(['no_loaded_content','geometry_unchanged','rebuilt'].includes(r.status));const children=p.rows.filter(x=>x.parent_id===r.id);
   if(r.status==='rebuilt'){assert.equal(children.length,1);assert.equal(children[0].kind,'renderAllLoaded');assert(r.result.chars_per_line!==r.data.chars_per_line||r.result.line_height_px!==r.data.line_height_px);}
   else {assert.equal(children.length,0);if(r.status==='geometry_unchanged'){assert.equal(r.result.chars_per_line,r.data.chars_per_line);assert.equal(r.result.line_height_px,r.data.line_height_px);}}
  }else if(r.kind.startsWith('resize.')){
   assert.equal(r.status,'point');assert.equal(r.start_ms,r.end_ms);
   if(r.kind==='resize.armed'){assert.equal(p.rows[r.parent_id]?.kind,'applyChunk');assert.equal(p.rows[r.parent_id].data.offset,0);}
   else assert.equal(r.parent_id,null);
   if(r.kind==='resize.callback'){
    seq(r.data.width);seq(r.data.last_width);assert.equal(typeof r.data.disposed,'boolean');integer(r.data.loaded_bytes);integer(r.data.loaded_chunks);
    const ignored=r.data.disposed||!r.data.width||Math.abs(r.data.width-r.data.last_width)<1;
    assert.equal(p.rows[i+1]?.kind,ignored?'resize.ignored':'resize.scheduled');
   }else if(r.kind==='resize.ignored'){
    const previous=p.rows[i-1];assert.equal(previous?.kind,'resize.callback');for(const k of ['disposed','width','last_width'])assert.equal(r.data[k],previous.data[k]);
   }else if(r.kind==='resize.scheduled'){
    const previous=p.rows[i-1];assert.equal(previous?.kind,'resize.callback');assert.equal(r.data.width,previous.data.width);assert.equal(r.data.loaded_bytes,previous.data.loaded_bytes);
   }else if(r.kind==='resize.timer'){
    assert.equal(typeof r.data.disposed,'boolean');integer(r.data.loaded_bytes);const scheduled=p.rows.slice(0,i).findLast(x=>x.kind==='resize.scheduled');assert(scheduled);assert(r.start_ms-scheduled.start_ms>=149.9,'existing resize debounce shortened');
    if(!r.data.disposed)assert.equal(p.rows[i+1]?.kind,'rebreak');
   }
  }
 }
 assert.deepEqual(p.counts,counts);
 const applies=p.rows.filter(r=>r.kind==='applyChunk');assert.equal(applies.length,spec.stages.length);
 const attribution=[];
 for(const [i,r]of applies.entries()){
  const expected=spec.stages[i]*1048576,before=i?spec.stages[i-1]*1048576:0,stage=stages[i],clock=stage.diagnostic_clock;
  assert.equal(r.parent_id,null);assert.equal(r.status,'complete');assert.equal(r.data.offset,before);assert.equal(r.data.limit,expected-before);assert.equal(r.data.repaint,i===0);assert.equal(r.data.path,arm.case+'.bin');assert.equal(r.data.loaded_before,before);assert.equal(r.data.next_offset,expected);
  assert.equal(r.result.loaded_bytes,expected);assert.equal(r.result.loaded_chunks,i+1);assert.equal(r.result.accent,true);
  // Resource identity, offset, limit, response and stock clock reconciliation
  // have already passed validateChunkReceipts in the enclosing contract.
  assert(r.start_ms>=clock.stock_request.response_end-.1);seq(clock.trigger_ms,r.start_ms,r.end_ms,clock.dom_ms);
  const children=p.rows.filter(x=>x.parent_id===r.id);assert.deepEqual(children.map(x=>x.kind),i===0?['blocksHtml','insertAdjacentHTML','resize.armed']:['blocksHtml','insertAdjacentHTML']);const [format,insert]=children;
  assert.equal(format.data.bytes,expected-before);assert.equal(format.data.loaded_bytes,expected);assert.equal(format.data.loaded_chunks,i+1);
  seq(format.end_ms,insert.start_ms,insert.end_ms,r.end_ms);
  const apply_ms=r.end_ms-r.start_ms,blocks_html_ms=format.end_ms-format.start_ms,insert_adjacent_html_ms=insert.end_ms-insert.start_ms;
  assert(apply_ms+1e-6>=blocks_html_ms+insert_adjacent_html_ms);
  attribution.push({loaded_bytes:expected,request_offset:before,request_limit:expected-before,apply_chunk_ms:apply_ms,blocks_html_ms,insert_adjacent_html_ms,
   response_to_apply_ms:r.start_ms-clock.stock_request.response_end,other_apply_elapsed_ms:apply_ms-blocks_html_ms-insert_adjacent_html_ms,apply_end_to_stock_dom_ms:clock.dom_ms-r.end_ms,
   stock:{response_to_dom_ms:stage.response_to_dom_ms,force_layout_ms:stage.force_layout_ms,response_to_layout_ms:stage.after_response_ms,frame_ms:stage.frame_ms},
   source_counts:{lines:format.result.lines,blocks:format.result.blocks,html_characters:format.result.html_characters,loaded_chunks:format.data.loaded_chunks}});
 }
 const armed=p.rows.filter(r=>r.kind==='resize.armed');assert.equal(armed.length,1,'ResizeObserver not proven armed');
 let activeChunks=[],geometry=null,pending=null,lastWidth=0;
 for(const r of p.rows.filter(r=>r.parent_id===null)){
  if(r.kind==='applyChunk'){
   activeChunks.push(r.data.next_offset-r.data.offset);const format=p.rows.find(x=>x.parent_id===r.id&&x.kind==='blocksHtml');
   const measured={chars_per_line:format.data.chars_per_line,line_height_px:format.data.line_height_px};
   if(geometry)assert.deepEqual(measured,geometry,'append geometry changed outside rebreak');geometry=measured;
   if(activeChunks.length===1){assert.equal(armed[0].data.loaded_bytes,r.result.loaded_bytes);assert.equal(armed[0].data.loaded_chunks,1);}
  }else if(r.kind==='resize.callback'){
   assert(r.start_ms>=armed[0].end_ms);assert.equal(r.data.last_width,lastWidth);assert.equal(r.data.loaded_bytes,activeChunks.reduce((a,b)=>a+b,0));assert.equal(r.data.loaded_chunks,activeChunks.length);
  }else if(r.kind==='resize.scheduled'){pending=r;lastWidth=r.data.width;}
  else if(r.kind==='resize.timer'){
   assert(pending,'resize timer reused or never scheduled');assert(r.start_ms-pending.start_ms>=149.9);pending=null;
   assert.equal(r.data.loaded_bytes,activeChunks.reduce((a,b)=>a+b,0));
  }else if(r.kind==='rebreak'){
   assert.equal(r.data.loaded_bytes,activeChunks.reduce((a,b)=>a+b,0));assert.equal(r.data.loaded_chunks,activeChunks.length);
   assert.deepEqual({chars_per_line:r.data.chars_per_line,line_height_px:r.data.line_height_px},geometry);
   if(r.status==='rebuilt'){
    geometry={chars_per_line:r.result.chars_per_line,line_height_px:r.result.line_height_px};
    const all=p.rows.find(x=>x.parent_id===r.id&&x.kind==='renderAllLoaded');assert.equal(all.data.loaded_bytes,r.data.loaded_bytes);assert.equal(all.data.loaded_chunks,r.data.loaded_chunks);
    const formats=p.rows.filter(x=>x.parent_id===all.id);assert.deepEqual(formats.map(x=>x.data.bytes),activeChunks,'rebuild chunk sequence differs');
    for(const format of formats)assert.deepEqual({chars_per_line:format.data.chars_per_line,line_height_px:format.data.line_height_px},geometry);
   }
  }
 }
 const final=stages.at(-1).diagnostic_clock,resize=p.rows.filter(r=>r.kind==='rebreak').map(r=>({start_ms:r.start_ms,end_ms:r.end_ms,status:r.status,loaded_bytes:r.data.loaded_bytes,loaded_chunks:r.data.loaded_chunks,
  overlaps_final_response_to_frame:r.start_ms<final.frame_ms&&r.end_ms>final.stock_request.response_end}));
 let mountedBlocks=0,mountedLines=0;
 for(const write of p.rows.filter(r=>['insertAdjacentHTML','renderAllLoaded'].includes(r.kind)).toSorted((a,b)=>a.end_ms-b.end_ms)){
  const built=p.rows.filter(r=>r.kind==='blocksHtml'&&r.parent_id===(write.kind==='renderAllLoaded'?write.id:write.parent_id));
  if(write.kind==='renderAllLoaded'){mountedBlocks=0;mountedLines=0;}
  mountedBlocks+=built.reduce((n,r)=>n+r.result.blocks,0);mountedLines+=built.reduce((n,r)=>n+r.result.lines,0);
 }
 assert.equal(mountedBlocks,d.blocks,'phase block count differs from retained DOM');assert.equal(mountedLines,d.lines,'phase line count differs from retained DOM');
 for(const [index,stage] of stages.entries()){
  const c=stage.diagnostic_clock;seq(c.frame_ms,stage.loaded_observed_after_ms,p.document_clock.at_ms);
  if(index+1<stages.length)assert(stage.loaded_observed_after_ms<=stages[index+1].diagnostic_clock.trigger_ms,'stock loaded observation crosses next append');
  else assert(stage.loaded_observed_after_ms<=result.layout_scroll_start.at_ms);
  const writes=p.rows.filter(r=>['insertAdjacentHTML','renderAllLoaded'].includes(r.kind));
  assert(!writes.some(r=>r.start_ms<stage.loaded_observed_after_ms&&r.end_ms>c.frame_ms),'ambiguous rewrite around stock loaded observation');
  let count=0;for(const write of writes.filter(r=>r.end_ms<=c.frame_ms).toSorted((a,b)=>a.end_ms-b.end_ms)){
   if(write.kind==='renderAllLoaded')count=0;
   count+=p.rows.filter(r=>r.kind==='blocksHtml'&&r.parent_id===(write.kind==='renderAllLoaded'?write.id:write.parent_id)).reduce((n,r)=>n+r.result.blocks,0);
  }
  assert.equal(count,stage.loaded,'phase blocks differ from stock stage');
 }
 return {status:'complete_phase_receipt',diagnostic_only:true,stages:attribution,resize_rebreaks:resize,resize_pending_at_freeze:pending?{schedule_id:pending.id,scheduled_at_ms:pending.start_ms}:null,counts:p.counts,
  limitation:'Elapsed synchronous call boundaries include observer overhead and scheduling/preemption; no CPU/self-time claim. Nested spans are not summed twice. Six controls do not establish equivalence or release readiness.'};
}
