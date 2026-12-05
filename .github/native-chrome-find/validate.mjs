import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import path from 'node:path';
import {validateClock} from './clock-contract.mjs';
const context=vm.createContext({});vm.runInContext(fs.readFileSync(new URL('./passive-reveal.js',import.meta.url),'utf8'),context);
export const passiveReveal=context.__readPassivelyRevealedTarget;
export const CASE='auto256-accent',QUERY='MB_NATIVE_FIND_auto256_accent_189bd7ac',PAYLOAD='native-binary-behavior-clock-v1\n';
// The normalized text digest from authenticated behavior run 47500694998, all six shapes.
export const TEXT_SHA='0f51b4c08c6392764cddc2eededb3293fc142c7876661372f5ee68967d929ea2';
const finite=x=>assert(Number.isFinite(x)&&x>=0,'finite nonnegative clock');
const rectangle=(r,empty=false)=>{for(const k of ['top','bottom','left','right'])assert(Number.isFinite(r?.[k]));assert(empty?r.top<=r.bottom&&r.left<=r.right:r.top<r.bottom&&r.left<r.right);};
export function validateAncestry(chain,pid,fieldID,windowID){
 assert(Array.isArray(chain)&&chain.length>=3&&chain.length<=12);assert.equal(new Set(chain.map(n=>n.id)).size,chain.length);
 assert.equal(chain[0].id,fieldID);assert.equal(chain[0].role,'AXTextField');assert.equal(chain.at(-1).id,windowID);assert.equal(chain.at(-1).role,'AXWindow');
 for(const [i,n]of chain.entries()){assert.match(n.id,/^\d+$/);assert.equal(n.pid,pid);assert.notEqual(n.role,'AXWebArea');if(i<chain.length-1){assert.notEqual(n.role,'AXWindow');assert.equal(n.parent_id,chain[i+1].id);}}
}
export function validateToolbar(bar,pid,query,result){
 assert.equal(bar.pid,pid);assert.equal(bar.window_role,'AXWindow');assert.equal(bar.window_minimized,false);
 assert.equal(bar.scope_within_focused_window,true);assert.equal(bar.excluded_web_areas,true);assert.equal(bar.query,query);assert.equal(bar.field_value,query);assert.equal(bar.result_label,result);
 assert.equal(bar.close_count,1);assert.equal(bar.result_count,1);finite(bar.at_ms);
 validateAncestry(bar.ancestry,pid,bar.field_id,bar.window_id);
 const scopeIndex=bar.ancestry.findIndex(n=>n.id===bar.scope_id);assert(scopeIndex>0&&scopeIndex<bar.ancestry.length-1,'Find subtree must be strictly below native window');
 assert.equal(new Set([bar.field_id,bar.close_id,bar.result_id]).size,3,'native Find controls must be distinct');
 assert(Array.isArray(bar.nodes)&&bar.nodes.length>=4&&bar.nodes.length<=600);assert.equal(new Set(bar.nodes.map(n=>n.id)).size,bar.nodes.length);
 const nodes=new Map(bar.nodes.map(n=>[n.id,n]));assert(nodes.has(bar.scope_id));
 for(const n of bar.nodes){
  assert.equal(n.pid,pid);assert.notEqual(n.role,'AXWebArea');assert.notEqual(n.role,'AXWindow');assert.equal(typeof n.focused_field,'boolean');assert.match(n.id,/^\d+$/);
  let current=n;const seen=new Set();while(current.id!==bar.scope_id){assert(!seen.has(current.id));seen.add(current.id);current=nodes.get(current.parent_id);assert(current,'native control escapes Find subtree');}
 }
 for(const n of bar.ancestry.slice(0,scopeIndex+1)){const observed=nodes.get(n.id);assert(observed);for(const k of ['id','parent_id','pid','role'])assert.equal(observed[k],n[k]);}
 const fields=bar.nodes.filter(n=>n.focused_field);assert.equal(fields.length,1);const field=fields[0];assert.equal(field.id,bar.field_id);assert.equal(field.role,'AXTextField');assert.equal(field.value,query);assert([field.title,field.description].includes('Find'));
 const closes=bar.nodes.filter(n=>n.role==='AXButton'&&[n.title,n.description].includes('Close find bar'));assert.equal(closes.length,1);assert.equal(closes[0].id,bar.close_id);
 const results=bar.nodes.filter(n=>!n.focused_field&&[n.title,n.description].includes(result));assert.equal(results.length,1);assert.equal(results[0].id,bar.result_id);
 assert(!bar.nodes.some(n=>[n.title,n.description].includes(result==='No results'?'Result 1 of 1':'No results')),'conflicting stale result label');
}
export function validateMapping(record){
 const expected=JSON.parse(fs.readFileSync(new URL('./approved-host.json',import.meta.url))).runtime;
 const executable=record.executable;assert.equal(path.posix.normalize(executable),executable);assert(executable.startsWith('/')&&executable.endsWith('/native-chrome-pin/mount/Google Chrome.app/Contents/MacOS/Google Chrome'));
 const bundle=executable.slice(0,-'/Contents/MacOS/Google Chrome'.length),mapping=record.process_mapping;
 assert.equal(mapping.pid,record.launched_pid);assert.equal(mapping.method,'lsof -a -p OWNED_PID -d txt -Fn');assert.equal(mapping.files.length,2);
 const wanted=expected.loaded.map(p=>`${bundle}/${p}`);
 assert.deepEqual(mapping.files.map(f=>f.observed_path),wanted);assert.deepEqual(mapping.files.map(f=>f.canonical_path),wanted);
 for(const f of mapping.files){assert.equal(f.stamp.length,4);for(const x of f.stamp)assert.match(x,/^\d+$/);assert(BigInt(f.stamp[0])>0n&&BigInt(f.stamp[1])>0n&&BigInt(f.stamp[3])>0n);}
 assert.deepEqual(record.runtime,{product:expected.product,revision:expected.revision,jsVersion:expected.jsVersion,loaded:mapping.files.map(f=>f.canonical_path.slice(bundle.length+1))});
}
export function validateUI(ui,pid,executable){
 assert.equal(ui.schema,'chrome-native-find-ui/v2');assert.equal(ui.status,'native_toolbar_match');
 assert.equal(ui.trusted,true);assert.equal(ui.prompt_requested,false);assert.equal(ui.tcc_changed,false);
 assert.equal(ui.method,'CGEvent.postToPid native Find sentinel zero-to-one; AX ancestry and toolbar readback');
 assert.equal(ui.pid,pid);assert.equal(ui.executable,executable);assert.equal(ui.query,QUERY);
 assert.equal(ui.before_activation.label,'before_activation');assert.equal(ui.before_activation.pid,pid);assert.equal(ui.before_activation.executable,executable);
 let previous=ui.before_activation.at_ms;finite(previous);
 for(const label of ['before_find','before_transition','after_find']){
  const r=ui[label];assert.equal(r.label,label);assert.equal(r.pid,pid);assert.equal(r.executable,executable);
  for(const key of ['active','regular'])assert.equal(r[key],true);assert.equal(r.terminated,false);assert.equal(r.frontmost_pid,pid);
  finite(r.at_ms);assert(r.at_ms>previous);previous=r.at_ms;
 }
 finite(ui.completed_at_ms);assert(ui.completed_at_ms>=previous);
 const events=[{code:3,command:true,unicode:''},{code:0,command:true,unicode:''},...Array.from('~'+QUERY,unicode=>({code:0,command:false,unicode})),{code:123,command:true,unicode:''},{code:117,command:false,unicode:''}];
 assert.equal(ui.events.length,events.length);previous=ui.before_find.at_ms;
 for(const [i,event] of ui.events.entries()){
  assert.equal(event.pid,pid);finite(event.before_ms);finite(event.after_ms);assert(event.before_ms>=previous&&event.after_ms>=event.before_ms&&event.after_ms<ui.after_find.at_ms);previous=event.after_ms;
  for(const k of ['code','command','unicode'])assert.equal(event[k],events[i][k]);
 }
 assert.equal(ui.field_before.role,'AXTextField');assert([ui.field_before.title,ui.field_before.description].includes('Find'));assert.equal(ui.field_before.value,'','unexpected initial native query');
 finite(ui.field_before.at_ms);assert(ui.field_before.at_ms>=ui.events[0].after_ms&&ui.field_before.at_ms<=ui.events[1].before_ms);
 assert.equal(ui.field_values.length,QUERY.length+1);
 for(const [i,row]of ui.field_values.entries()){assert.equal(row.value,('~'+QUERY).slice(0,i+1));finite(row.at_ms);assert(row.at_ms>=ui.events[i+2].after_ms&&row.at_ms<=ui.events[i+3].before_ms);}
 const zero=ui.zero_toolbar,again=ui.zero_rechecked,bar=ui.toolbar;
 validateToolbar(zero,pid,'~'+QUERY,'No results');validateToolbar(again,pid,'~'+QUERY,'No results');validateToolbar(bar,pid,QUERY,'Result 1 of 1');
 validateAncestry(ui.initial_ancestry,pid,bar.field_id,bar.window_id);
 for(const r of [zero,again])for(const k of ['field_id','close_id','result_id','scope_id','window_id','ancestry'])assert.deepEqual(r[k],bar[k],'Find native identity changed during transition');
 assert.deepEqual(ui.initial_ancestry,bar.ancestry);
 finite(ui.zero_ready_at_ms);finite(ui.page_arm_ack_at_ms);
 assert(zero.at_ms>=ui.field_values.at(-1).at_ms&&ui.zero_ready_at_ms>=zero.at_ms&&ui.page_arm_ack_at_ms>ui.zero_ready_at_ms);
 assert(again.at_ms>=ui.page_arm_ack_at_ms&&ui.before_transition.at_ms>=again.at_ms&&ui.events.at(-2).before_ms>=ui.before_transition.at_ms);
 assert(bar.at_ms>=ui.events.at(-1).after_ms&&bar.at_ms<ui.after_find.at_ms);
}
export function validateRecord(record,url){
 assert.equal(record.schema,'chrome-native-find-pilot/v1');assert.equal(record.diagnostic_only,true);assert.equal(record.completed,true);assert.equal(record.error,null);
 assert.equal(record.page_url,url);assert.equal(record.api,'native Chrome Find toolbar');assert.equal(record.case_id,CASE);
 assert.equal(record.launched_pid,record.cdp_browser_pid);assert(Number.isSafeInteger(record.launched_pid)&&record.launched_pid>1);
 validateMapping(record);
 assert.equal(record.navigation.length,1);assert.equal(record.navigation[0].url,url);assert.equal(record.navigation[0].main,true);
 validateUI(record.native_ui,record.launched_pid,record.executable);
 assert.equal(record.native_zero_ui.status,'zero_ready');assert.equal(record.native_zero_ui.schema,'chrome-native-find-ui/v2');
 assert.deepEqual(record.native_zero_ui.zero_toolbar,record.native_ui.zero_toolbar);assert.equal(record.native_zero_ui.zero_ready_at_ms,record.native_ui.zero_ready_at_ms);
 assert.deepEqual(record.native_zero_ui.events,record.native_ui.events.slice(0,-2));assert.deepEqual(record.native_zero_ui.field_values,record.native_ui.field_values);assert.deepEqual(record.native_zero_ui.initial_ancestry,record.native_ui.initial_ancestry);
 const identity=record.initial_clock,final=record.final_page.clock,clocks=[];
 const check=x=>{validateClock(x,identity,url);assert(x.at_ms<=final.at_ms);clocks.push(x);};check(identity);check(final);
 assert.equal(record.final_page.current_case,CASE);
 const p=record.prepared,initial=p.initial;
 assert.deepEqual(p.spec,{id:CASE,cap:256,auto:true,accent:true});assert.equal(p.needle,QUERY);
 assert.equal(p.total_lines,1536);assert.equal(p.target_line,1472);assert.equal(p.blocks,6);assert.equal(p.accent_spans,2);
 const observed=p.observed;assert.equal(observed.lines,1536);assert.equal(observed.needle_count,1);assert.equal(observed.sentinel_count,0);assert.equal(observed.normalized_sha256,TEXT_SHA);
 assert.deepEqual(observed.content_visibility,Array(6).fill('auto'));assert.equal(observed.line_height,'20px');assert.equal(observed.white_space,'pre');assert.equal(observed.overflow_y,'auto');assert.equal(observed.scroll_behavior,'auto');
 assert.equal(observed.overflow_anchor_supported,true);assert.equal(observed.overflow_anchor,'none');
 assert.equal(initial.checkpoint,'before_native_find');assert.equal(initial.scroll_top,0);assert(initial.target.top>=initial.host.bottom);
 assert.equal(initial.selected_text,'');assert.equal(initial.selection_collapsed,true);assert.equal(initial.range_collapsed,true);assert.equal(initial.exact_target_range,false);assert.equal(initial.selection_in_fixture,true);
 assert.equal(initial.revealed,false);assert.equal(initial.geometry_kind,'target_block');assert.equal(initial.range_read_at_ms,null);assert.equal(initial.passive_reveal,null);assert.equal(initial.armed_clock,null);assert.deepEqual(initial.scroll_events,[]);
 assert.equal(initial.intersections.at(-1).is_intersecting,false);assert.equal(initial.intersections.at(-1).scroll_top,0);
 assert.equal(p.armed_clock,null);const zero=record.arming.zero,armed=record.arming.armed_clock;
 assert.equal(zero.checkpoint,'zero_result_before_arm');assert.equal(zero.armed_clock,null);assert.equal(zero.scroll_top,0);assert.deepEqual(zero.scroll_events,[]);assert.equal(zero.revealed,false);assert.equal(zero.range_read_at_ms,null);assert.equal(zero.passive_reveal,null);assert.equal(zero.geometry_kind,'target_block');assert(zero.target.top>=zero.host.bottom);
 assert(zero.intersections.every(x=>x.scroll_top===0&&x.is_intersecting===false));
 assert.equal(zero.selected_text,'');assert.equal(zero.selection_collapsed,true);assert.equal(zero.range_collapsed,true);assert.equal(zero.exact_target_range,false);
 check(initial.clock);check(zero.clock);check(armed);assert(initial.clock.at_ms>=identity.at_ms&&armed.at_ms>=zero.clock.at_ms);
 check(record.before_native_clock);check(record.after_native_clock);assert(record.before_native_clock.at_ms>=initial.clock.at_ms&&zero.clock.at_ms>=record.before_native_clock.at_ms&&record.after_native_clock.at_ms>armed.at_ms);
 assert.deepEqual(record.checkpoints.map(p=>p.checkpoint),['native_callback','frame-1','frame-2','frame-4']);
 let previous=initial.clock.at_ms,previousScroll=[],previousIntersection=[];
 for(const point of [initial,zero,...record.checkpoints]){
  check(point.clock);assert(point.clock.at_ms>=previous);previous=point.clock.at_ms;
  if(point!==initial&&point!==zero){assert(point.clock.at_ms>=record.after_native_clock.at_ms);assert.deepEqual(point.armed_clock,armed);}
  assert.deepEqual(point.viewport,{width:1200,height:820,dpr:1});assert.deepEqual(point.mutations,[],'DOM mutated during native Find');assert.equal(point.target_text,QUERY);
  rectangle(point.host);rectangle(point.target);assert(point.host.top>=0&&point.host.bottom<=820&&point.host.left>=0&&point.host.right<=1200);
  assert.equal(point.passive_overflow,false);finite(point.scroll_top);
  assert(Array.isArray(point.scroll_events)&&point.scroll_events.length<=16);assert(Array.isArray(point.intersections)&&point.intersections.length>=1&&point.intersections.length<=16);
  assert.deepEqual(point.scroll_events.slice(0,previousScroll.length),previousScroll);assert.deepEqual(point.intersections.slice(0,previousIntersection.length),previousIntersection);
  previousScroll=point.scroll_events;previousIntersection=point.intersections;
  let last=identity.at_ms;
  for(const event of point.scroll_events){check(event.clock);finite(event.scroll_top);assert.equal(event.is_trusted,true);assert(event.clock.at_ms>=armed.at_ms&&event.clock.at_ms>=last&&event.clock.at_ms<=point.clock.at_ms);last=event.clock.at_ms;}
  last=identity.at_ms;
  for(const entry of point.intersections){
   check(entry.clock);assert(entry.clock.at_ms>=last&&entry.clock.at_ms<=point.clock.at_ms);last=entry.clock.at_ms;finite(entry.entry_time_ms);assert(entry.entry_time_ms<=entry.clock.at_ms+1e-6);
   finite(entry.scroll_top);assert.equal(entry.target_owned,true);assert.equal(typeof entry.is_intersecting,'boolean');assert(Number.isFinite(entry.intersection_ratio)&&entry.intersection_ratio>=0&&entry.intersection_ratio<=1);
   rectangle(entry.host);rectangle(entry.target_block);rectangle(entry.intersection,true);assert(Math.abs(entry.target_block.top-(initial.target.top-entry.scroll_top))<=1);
  }
  assert.deepEqual(point.host,point.intersections.at(-1).host);
  // Chrome's native Find markers are not DOM Selection; preserve Selection as raw evidence.
  for(const key of ['selection_collapsed','range_collapsed','selection_in_fixture','exact_target_range','revealed'])assert.equal(typeof point[key],'boolean');assert.equal(typeof point.selected_text,'string');
  if(point.geometry_kind==='target_range'){
   const proof=passiveReveal({scroll_top:point.scroll_top,initial_scroll_top:0,armed_at_ms:armed.at_ms,scroll_events:point.scroll_events,intersections:point.intersections,line_offset:192,line_height:20,cap:256,viewport:point.viewport},()=>point.target);
   assert(proof,'Range read without prior positive native scroll and passive reveal');assert.deepEqual(point.passive_reveal,JSON.parse(JSON.stringify(proof)));
   finite(point.range_read_at_ms);assert(point.range_read_at_ms>=point.intersections.at(-1).clock.at_ms&&point.range_read_at_ms<=point.clock.at_ms);
   assert.equal(point.revealed,point.target.top>=point.host.top&&point.target.bottom<=point.host.bottom&&point.target.left>=point.host.left&&point.target.right<=point.host.right);
  }else{assert.equal(point.geometry_kind,'target_block');assert.equal(point.revealed,false);assert.equal(point.range_read_at_ms,null);assert.equal(point.passive_reveal,null);assert.deepEqual(point.target,point.intersections.at(-1).target_block);}
 }
 assert.equal(record.checkpoints.at(-1).revealed,true,'native Find did not passively reveal by frame 4');
 assert.equal(record.clock_rows.length,12);assert.deepEqual(record.final_page.clock_rows,record.clock_rows);let last=identity.at_ms;
 for(const [i,row]of record.clock_rows.entries()){
  assert.equal(row.index,i);check(row.before);check(row.after);assert(row.before.at_ms>=last&&row.after.at_ms>=row.before.at_ms);last=row.after.at_ms;
  assert.equal(row.status,200);assert.equal(row.body,PAYLOAD);assert.equal(row.resources.length,1);const r=row.resources[0];
  assert.equal(r.name,new URL(`/clock-payload.txt?sample=${i}`,url).href);assert.equal(r.initiator,'fetch');for(const k of ['start_ms','response_start_ms','response_end_ms'])finite(r[k]);
  assert(row.before.at_ms<=r.start_ms+1e-6&&r.start_ms<=r.response_start_ms&&r.response_start_ms<=r.response_end_ms&&r.response_end_ms<=row.after.at_ms+1e-6);
 }
 return {status:'chrome_small_fixture_native_find_verified',diagnostic_only:true,find_cases:1,clock_fetches:12,
  scroll_top:record.checkpoints.at(-1).scroll_top,fresh_time_origin_range_ms:Math.max(...clocks.map(x=>x.fresh_time_origin))-Math.min(...clocks.map(x=>x.fresh_time_origin)),stock_screen:'unchanged; no qualification',layout_comparison:'not measured'};
}
