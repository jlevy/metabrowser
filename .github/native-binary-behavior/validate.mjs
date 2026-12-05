import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {foreground,validateNative} from './native-receipts.mjs';
const guardContext=vm.createContext({});vm.runInContext(fs.readFileSync(new URL('./passive-reveal.js',import.meta.url),'utf8'),guardContext);
export const passiveReveal=guardContext.__readPassivelyRevealedTarget;
export const CASES=['visible-plain','auto128-plain','auto256-plain','visible-accent','auto128-accent','auto256-accent'];
export const PAYLOAD='native-binary-behavior-clock-v1\n';
const finite=x=>assert(Number.isFinite(x)&&x>=0,'finite nonnegative page clock');
function rectangle(box,empty=false){for(const key of ['top','bottom','left','right'])assert(Number.isFinite(box?.[key]),'finite rectangle');assert(empty?box.top<=box.bottom&&box.left<=box.right:box.top<box.bottom&&box.left<box.right,'invalid rectangle');}
export function validateClock(row,identity,url){
 assert.equal(row.token,identity.token,'document token changed');
 assert.match(row.token,/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
 assert.equal(row.sampled_time_origin,identity.sampled_time_origin,'sampled origin changed');
 assert(Number.isFinite(row.sampled_time_origin)&&row.sampled_time_origin>0);
 assert(Number.isFinite(row.fresh_time_origin)&&row.fresh_time_origin>0);
 assert.equal(row.injected_at_ms,identity.injected_at_ms);finite(row.injected_at_ms);finite(row.at_ms);assert(row.at_ms>=row.injected_at_ms);
 assert.equal(row.page_url,url);assert.equal(row.same_document,true);assert.equal(row.same_performance,true);
 assert.equal(row.visibility,'visible');assert.deepEqual(row.exits,[]);
 assert.deepEqual(row.marker,identity.marker);assert.equal(row.marker.length,1);assert.equal(row.marker[0].name,`behavior-document-${row.token}`);
 finite(row.marker[0].start_ms);assert(row.marker[0].start_ms>=row.injected_at_ms&&row.marker[0].start_ms<=row.at_ms);
 assert.deepEqual(row.navigation,[{name:url,start_ms:0,type:'navigate'}]);
}
export function validateBehavior(record,url){
 assert.equal(record.schema,'native-binary-behavior/v1');assert.equal(record.diagnostic_only,true);assert.equal(record.completed,true);assert.equal(record.error,null);
 assert.equal(record.api,'production PageFind.search -> WKWebView.find');assert.equal(record.page_url,url);
 assert.equal(record.engine.name,'WKWebView');assert.equal(record.engine.webkit_bundle_version,'21624.5.1.11.3');assert.equal(record.engine.web_view_class,'WKWebView');assert.equal(record.engine.occlusion_detection_disabled,true);
 assert.equal(record.navigation.started,1);assert.equal(record.navigation.finished,1);assert.deepEqual(record.navigation.decisions,[{url,allowed:true,main_frame:true}]);
 validateNative(record.foreground_experiment,{condition:'confirmed',slot:'behavior-webkit'});
 const identity=record.initial_clock,final=record.final_page.clock,clocks=[];
 const check=x=>{validateClock(x,identity,url);assert(x.at_ms<=final.at_ms);clocks.push(x);};check(identity);check(final);
 assert.deepEqual(record.cases.map(x=>x.id),CASES);
 assert.equal(record.final_page.current_case,CASES.at(-1),'final fixture case changed');
 let previous=identity.at_ms,previousNative=record.foreground_experiment.before_navigation.at_ms,canonical=null;
 for(const row of record.cases){
  const p=row.prepared,accent=row.id.endsWith('accent'),cap=row.id.startsWith('auto256')?256:128,auto=!row.id.startsWith('visible');
  assert.deepEqual(p.spec,{id:row.id,cap,auto,accent});assert.equal(p.total_lines,1536);assert.equal(p.target_line,1472);assert.equal(p.blocks,1536/cap);assert.equal(p.accent_spans,accent?2:0);
  assert.equal(p.observed.lines,1536);assert.equal(p.observed.needle_count,1);assert.match(p.observed.normalized_sha256,/^[a-f0-9]{64}$/);
  if(canonical===null)canonical=p.observed.normalized_sha256;assert.equal(p.observed.normalized_sha256,canonical,'fixture text differs across block shapes');
  assert.deepEqual(p.observed.content_visibility,Array(1536/cap).fill(auto?'auto':'visible'));assert.equal(p.observed.line_height,'20px');assert.equal(p.observed.white_space,'pre');assert.equal(p.observed.overflow_y,'auto');
  assert.equal(p.observed.scroll_behavior,'auto');assert.equal(typeof p.observed.overflow_anchor_supported,'boolean');
  if(p.observed.overflow_anchor_supported)assert.equal(p.observed.overflow_anchor,'none');else assert([null,''].includes(p.observed.overflow_anchor));
  assert.equal(p.needle,`MB_NATIVE_FIND_${row.id.replaceAll('-','_')}_189bd7ac`);assert.equal(row.native_match_found,true,'native Find did not match');
  assert(foreground(row.native_before)&&foreground(row.native_after),'native Find exposure missing');
  for(const n of [row.native_before,row.native_after]){assert.equal(n.driver_pid,record.foreground_experiment.before_navigation.driver_pid);assert.equal(n.window_number,record.foreground_experiment.before_navigation.window_number);assert(n.at_ms>=record.foreground_experiment.before_navigation.at_ms&&n.at_ms<=record.foreground_experiment.at_completion.at_ms);}
  assert.equal(row.native_before.event,'before_find');assert.equal(row.native_after.event,'after_find');
  finite(row.native_before.at_ms);finite(row.native_after.at_ms);
  assert(row.native_before.at_ms>previousNative&&row.native_after.at_ms>row.native_before.at_ms,'native Find chronology');previousNative=row.native_after.at_ms;
  const initial=p.initial;assert.equal(initial.checkpoint,'before_native_find');assert.equal(initial.geometry_kind,'target_block');assert.equal(initial.scroll_top,0);assert(initial.target.top>=initial.host.bottom,'target not initially offscreen');
  assert.equal(initial.selected_text,'');assert.equal(initial.selection_collapsed,true);assert.equal(initial.range_collapsed,true);assert.equal(initial.exact_target_range,false);assert.equal(initial.selection_in_fixture,true);
  assert.equal(initial.revealed,false);assert.equal(initial.range_read_at_ms,null);assert.equal(initial.passive_reveal,null);assert.equal(initial.armed_clock,null);assert.deepEqual(initial.scroll_events,[]);
  assert.deepEqual(initial.target,initial.intersections.at(-1).target_block);assert.equal(initial.intersections.at(-1).is_intersecting,false);assert.equal(initial.intersections.at(-1).scroll_top,0);
  check(initial.clock);assert(initial.clock.at_ms>=previous);previous=initial.clock.at_ms;
  check(p.armed_clock);assert(p.armed_clock.at_ms>=initial.clock.at_ms);
  assert.deepEqual(row.checkpoints.map(x=>x.checkpoint),['native_callback','frame-1','frame-2','frame-4']);
  for(const point of [initial,...row.checkpoints]){
   assert.deepEqual(point.viewport,{width:1200,height:820,dpr:1});assert.deepEqual(point.mutations,[],'DOM mutated during Find');assert.equal(point.target_text,p.needle);
   for(const box of [point.host,point.target])rectangle(box);
   assert(point.host.top>=0&&point.host.bottom<=820&&point.host.left>=0&&point.host.right<=1200);
   assert.equal(point.passive_overflow,false);finite(point.scroll_top);
   assert(Array.isArray(point.scroll_events)&&point.scroll_events.length<=16);assert(Array.isArray(point.intersections)&&point.intersections.length>=1&&point.intersections.length<=16);
   let passiveAt=identity.at_ms;
   for(const event of point.scroll_events){check(event.clock);assert(event.clock.at_ms>=p.armed_clock.at_ms&&event.clock.at_ms>=passiveAt&&event.clock.at_ms<=point.clock.at_ms);passiveAt=event.clock.at_ms;finite(event.scroll_top);assert.equal(event.is_trusted,true);}
   passiveAt=identity.at_ms;
   for(const entry of point.intersections){check(entry.clock);assert(entry.clock.at_ms>=passiveAt&&entry.clock.at_ms<=point.clock.at_ms);passiveAt=entry.clock.at_ms;finite(entry.entry_time_ms);assert(entry.entry_time_ms<=entry.clock.at_ms+1e-6);finite(entry.scroll_top);assert.equal(entry.target_owned,true);assert.equal(typeof entry.is_intersecting,'boolean');assert(Number.isFinite(entry.intersection_ratio)&&entry.intersection_ratio>=0&&entry.intersection_ratio<=1);rectangle(entry.host);rectangle(entry.target_block);rectangle(entry.intersection,true);assert(Math.abs(entry.target_block.top-(initial.target.top-entry.scroll_top))<=1,'passive block position disagrees with scroll movement');}
   assert.deepEqual(point.host,point.intersections.at(-1).host);
  }
  let priorScroll=initial.scroll_events,priorIntersections=initial.intersections;
  for(const point of row.checkpoints){
   check(point.clock);assert(point.clock.at_ms>=previous);previous=point.clock.at_ms;
   assert.deepEqual(point.armed_clock,p.armed_clock);assert(point.clock.at_ms>=p.armed_clock.at_ms);
   assert.deepEqual(point.scroll_events.slice(0,priorScroll.length),priorScroll);assert.deepEqual(point.intersections.slice(0,priorIntersections.length),priorIntersections);priorScroll=point.scroll_events;priorIntersections=point.intersections;
   assert.equal(point.selected_text,p.needle);assert.equal(point.selection_in_fixture,true);assert.equal(point.selection_collapsed,false);assert.equal(point.range_collapsed,false);
   assert.equal(typeof point.exact_target_range,'boolean');assert.equal(typeof point.revealed,'boolean');
   if(point.geometry_kind==='target_range'){
    const proof=passiveReveal({scroll_top:point.scroll_top,initial_scroll_top:initial.scroll_top,armed_at_ms:p.armed_clock.at_ms,scroll_events:point.scroll_events,intersections:point.intersections,line_offset:p.target_line%cap,line_height:20,cap,viewport:point.viewport},()=>point.target);
    assert(proof,'Range geometry read without prior positive scroll and passive target-line reveal');assert.deepEqual(point.passive_reveal,JSON.parse(JSON.stringify(proof)));
    finite(point.range_read_at_ms);assert(point.range_read_at_ms>=point.intersections.at(-1).clock.at_ms&&point.range_read_at_ms<=point.clock.at_ms,'Range geometry preceded passive reveal');
    const inside=point.target.top>=point.host.top&&point.target.bottom<=point.host.bottom&&point.target.left>=point.host.left&&point.target.right<=point.host.right;
    assert.equal(point.revealed,inside,'reveal boolean disagrees with geometry');
   }else{assert.equal(point.geometry_kind,'target_block');assert.equal(point.range_read_at_ms,null);assert.equal(point.passive_reveal,null);assert.equal(point.revealed,false);assert.deepEqual(point.target,point.intersections.at(-1).target_block);}
  }
  assert.equal(row.checkpoints.at(-1).revealed,true,'native Find did not reveal by frame 4');
 }
 assert.equal(record.clock_rows.length,12);assert.deepEqual(record.final_page.clock_rows,record.clock_rows);
 let last=identity.at_ms;
 for(const [i,row]of record.clock_rows.entries()){
  assert.equal(row.index,i);check(row.before);check(row.after);assert(row.before.at_ms>=last&&row.after.at_ms>=row.before.at_ms);last=row.after.at_ms;
  assert.equal(row.status,200);assert.equal(row.body,PAYLOAD);assert.equal(row.resources.length,1);
  const r=row.resources[0];assert.equal(r.name,new URL(`/clock-payload.txt?sample=${i}`,url).href);assert.equal(r.initiator,'fetch');
  for(const k of ['start_ms','response_start_ms','response_end_ms'])finite(r[k]);
  assert(row.before.at_ms<=r.start_ms+1e-6&&r.start_ms<=r.response_start_ms&&r.response_start_ms<=r.response_end_ms&&r.response_end_ms<=row.after.at_ms+1e-6,'relative ResourceTiming clock mismatch');
 }
 return {status:'webkit_small_fixture_verified',diagnostic_only:true,find_cases:record.cases.length,clock_fetches:record.clock_rows.length,
  fresh_time_origin_range_ms:Math.max(...clocks.map(x=>x.fresh_time_origin))-Math.min(...clocks.map(x=>x.fresh_time_origin)),
  chrome_find:'not_verified',stock_screen:'unchanged; no qualification'};
}
export function validateEligibility(row){
 assert.equal(row.schema,'chrome-find-eligibility/v1');assert.equal(row.method,'AXIsProcessTrusted');assert.equal(typeof row.trusted,'boolean');
 for(const k of ['prompt_requested','tcc_changed','chrome_started','find_exercised'])assert.equal(row[k],false);
 assert.equal(row.status,'not_verified');assert.equal(row.reason,row.trusted?'Chrome menu/query/result adapter is not established by this pilot':'Accessibility permission unavailable');
 return row;
}
