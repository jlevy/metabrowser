import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {validateClock} from './clock-contract.mjs';
export const CASE='auto256-accent',TEXT_SHA='0f51b4c08c6392764cddc2eededb3293fc142c7876661372f5ee68967d929ea2';
const FIXTURE_TARGETS=new Set(['/fixture.html','/passive-reveal.js','/fixture.js',...Array.from({length:12},(_,i)=>`/clock-payload.txt?sample=${i}`)]);
export function fixtureRequest(method,target){
 const allowed=method==='GET'&&FIXTURE_TARGETS.has(target);
 return{allowed,url:allowed||method==='GET'&&target==='/favicon.ico'?target:null,name:allowed?target.split('?')[0].slice(1):null};
}
const finite=x=>assert(Number.isFinite(x)&&x>=0,'finite nonnegative receipt clock');
const ROLES=new Set(['AXApplication','AXWindow','AXWebArea','AXGroup','AXToolbar','AXTextField','AXButton','AXStaticText','AXImage','AXScrollArea','AXScrollBar','AXSplitGroup','AXTabGroup','AXRadioButton','AXCheckBox','AXPopUpButton','AXMenuButton','AXComboBox','AXSlider','AXLink','AXHeading','AXList','AXRow','AXCell','AXTable','AXOutline','AXSeparator','AXSplitter','AXProgressIndicator','AXIncrementor','AXValueIndicator']);
const role=n=>n?.role?.error===0&&ROLES.has(n.role.value)?n.role.value:null;
const LEAF_ROLES=new Set(['AXTextField','AXButton','AXStaticText','AXImage','AXScrollBar','AXRadioButton','AXCheckBox','AXSlider','AXLink','AXSeparator','AXProgressIndicator','AXValueIndicator']);
const ref=r=>r?.error===0&&r.type==='element'&&typeof r.id==='string'?r.id:null;
const list=r=>r?.count_error===0&&r.read_error===0&&r.truncated===false&&Array.isArray(r.ids)&&r.count===r.ids.length&&new Set(r.ids).size===r.ids.length?r.ids:null;
function graph(phase,pid){
 assert.equal(phase.complete,true,'incomplete AX traversal');assert(Array.isArray(phase.nodes)&&phase.nodes.length>0&&phase.nodes.length<=384);
 const nodes=new Map(phase.nodes.map(n=>[n.id,n]));assert.equal(nodes.size,phase.nodes.length,'duplicate AX node');
 const windows=list(phase.roots?.windows);assert(windows&&windows.length>0&&windows.length<=8,'unreadable AX window roster');
 for(const key of ['focused_window','main_window','focused_ui'])assert(nodes.has(ref(phase.roots[key])),'unreadable AX root');
 for(const id of windows)assert(nodes.has(id),'untraversed AX window');
 for(const n of phase.nodes){
  assert.equal(n.pid_error,0);assert.equal(n.pid,pid);assert(!n.foreign_reference_not_read);assert(role(n),'unknown or unreadable AX role');
  for(const key of ['title','description','url','subrole'])assert.equal(n[key],undefined,'raw AX strings forbidden');
  assert.deepEqual(Object.keys(n.role).sort(),['error','value']);
  if(n.name_matches){for(const key of ['title','description']){const value=n.name_matches[key];assert.deepEqual(Object.keys(value).sort(),['comparison','error']);assert(['equal','different','unreadable'].includes(value.comparison));assert(Number.isInteger(value.error));if(value.error!==0)assert.equal(value.comparison,'unreadable');}assert.equal(n.find_name,Object.values(n.name_matches).some(x=>x.error===0&&x.comparison==='equal'));}
  if(role(n)==='AXWebArea'){
   assert.deepEqual(Object.keys(n.owned_url??{}).sort(),['comparison','error']);assert.equal(n.owned_url.error,0,'unreadable candidate WebArea URL');assert(['equal','different'].includes(n.owned_url.comparison),'unreadable candidate WebArea URL');assert.equal(n.children_not_read,'web content excluded');assert.equal(n.children,undefined);
  }else if(role(n)==='AXApplication'){assert.equal(n.children_not_read,'application menus and unrelated UI excluded');assert.equal(n.children,undefined);}
  else if(n.leaf_children_unsupported){assert(LEAF_ROLES.has(role(n)));assert.deepEqual(n.children,{count_error:-25205,read_error:null,count:null,ids:[],truncated:false});}
  else{const children=list(n.children);assert(children&&children.length<=64,'unreadable or incomplete AX children');for(const child of children)assert(nodes.has(child),'untraversed AX child');}
 }
 return nodes;
}
function parentChain(nodes,start,stop){
 const chain=[],seen=new Set();let node=nodes.get(start);
 for(let i=0;node&&i<24;i++){
  if(seen.has(node.id)||!role(node))return null;seen.add(node.id);chain.push(node.id);
  if(stop(node))return chain;
  const parent=nodes.get(ref(node.parent));
  if(!parent||!list(parent.children)?.includes(node.id))return null;
  node=parent;
 }
 return null;
}
function pageBinding(phase,pid){
 const nodes=graph(phase,pid),web=phase.nodes.filter(n=>role(n)==='AXWebArea'&&n.owned_url.comparison==='equal');
 assert.equal(web.length,1,'exact page URL absent or ambiguous');
 const pageChain=parentChain(nodes,web[0].id,n=>role(n)==='AXWindow');assert(pageChain,'no reciprocal AX page/window path');
 const browser=nodes.get(pageChain.at(-1));assert(list(phase.roots.windows).includes(browser.id));assert.equal(browser.minimized?.error,0);assert.equal(browser.minimized.value,false);assert.equal(ref(web[0].window),browser.id);
 return{nodes,binding:{page_web_area_id:web[0].id,browser_window_id:browser.id,page_chain:pageChain}};
}
export function recipientScope(phase,pid){
 const {nodes,binding}=pageBinding(phase,pid),browser=binding.browser_window_id;
 assert.equal(ref(phase.roots.focused_window),browser,'focused AX window is outside exact page');assert.equal(ref(phase.roots.main_window),browser,'main AX window is outside exact page');
 const focused=nodes.get(ref(phase.roots.focused_ui));assert(focused);assert.notEqual(focused.find_name,true,'Find already focused before Cmd-F');
 const focusedChain=parentChain(nodes,focused.id,n=>n.id===browser);assert(focusedChain,'focused recipient lacks reciprocal exact-page ownership');
 assert.equal(ref(focused.window),browser,'focused recipient AXWindow is outside exact page');
 return{...binding,focused_ui_id:focused.id,focused_chain:focusedChain};
}
export function association(phase,url,pid){
 let result;try{result=pageBinding(phase,pid);}catch{return{associated:false,reason:'exact page binding unavailable in complete redacted AX graph'};}
 const {nodes,binding}=result,field=nodes.get(ref(phase.roots.focused_ui));
 if(!field||role(field)!=='AXTextField'||field.find_name!==true||!field.name_matches||field.field_value?.error!==0||field.field_value.empty!==true||field.field_value.length!==0)return{...binding,associated:false,reason:'focused empty native Find field is not observed'};
 const chain=parentChain(nodes,field.id,n=>n.id===binding.browser_window_id);
 if(!chain||chain.some(id=>role(nodes.get(id))==='AXWebArea'))return{...binding,field_id:field.id,associated:false,reason:'no explicit content-free reciprocal attachment from Find field to exact page window'};
 if(ref(field.window)!==chain.find(id=>role(nodes.get(id))==='AXWindow'))return{...binding,field_id:field.id,associated:false,reason:'Find field AXWindow contradicts parent chain'};
 return{...binding,field_id:field.id,associated:true,find_chain:chain,intermediate_windows:chain.slice(0,-1).filter(id=>role(nodes.get(id))==='AXWindow')};
}
export function validateCDPPage(p,url,baseline){
 assert.equal(p.total_page_targets,1);assert.equal(p.target_list_truncated,false);
 assert.equal(p.targets.length,1,'not sole page target');assert.equal(p.targets[0].type,'page');assert.equal(p.targets[0].url_matches,true);assert.equal(p.targets[0].url,url);assert.equal(p.targets[0].targetId,p.target_id);assert.equal(p.frame.url_matches,true);assert.equal(p.frame.url,url);assert(!p.frame.parentId);assert.equal(typeof p.frame.id,'string');assert(p.frame.id.length>0);assert(Number.isSafeInteger(p.window.windowId));assert.equal(p.window.bounds.windowState,'normal');
 if(baseline){assert.equal(p.target_id,baseline.target_id);assert.equal(p.frame.id,baseline.frame.id);assert.equal(p.window.windowId,baseline.window.windowId);}
}
export function projectCDP({targetInfos,window,frame,targetId},url){
 const pages=targetInfos.filter(t=>t.type==='page');
 return{target_id:targetId,total_page_targets:pages.length,target_list_truncated:pages.length>8,targets:pages.slice(0,8).map(t=>({targetId:t.targetId,type:'page',url:t.url===url?url:null,url_matches:t.url===url})),window,frame:{id:frame.id,url:frame.url===url?url:null,url_matches:frame.url===url,...(frame.parentId?{parentId:frame.parentId}:{})}};
}
export async function authorizeScope({phase,pid,url,baseline,readCDP,retain,send}){
 const scope=recipientScope(phase,pid),current=await readCDP();validateCDPPage(current,url,baseline);await retain(current,scope);await send({command:'allow_single_cmd_f',scope});return scope;
}
export function validateNative(ui,pid,executable,url){
 assert.equal(ui.schema,'chrome-find-ax-discovery/v1');assert.equal(ui.completed,true);assert.equal(ui.status,'observed');assert.equal(ui.trusted,true);
 for(const k of ['query_typed','prompt_requested','tcc_changed'])assert.equal(ui[k],false);
 assert.equal(ui.pid,pid);assert.equal(ui.executable,executable);assert.equal(ui.page_url,url);
 assert.equal(ui.events.length,1);const event=ui.events[0];assert.equal(event.pid,pid);assert.equal(event.code,3);assert.equal(event.command,true);assert.equal(event.unicode,'');finite(event.before_ms);finite(event.after_ms);assert(event.after_ms>=event.before_ms);
 assert.deepEqual(ui.phases.map(p=>p.label),['before_cmd_f','after_cmd_f']);let previous=0;
 const stateCheck=state=>{assert.equal(state.pid,pid);assert.equal(state.executable,executable);assert.equal(state.frontmost_pid,pid);assert.equal(state.active,true);assert.equal(state.regular,true);assert.equal(state.terminated,false);finite(state.at_ms);};
 for(const p of ui.phases){
  graph(p,pid);finite(p.started_at_ms);finite(p.completed_at_ms);assert(p.started_at_ms>=previous&&p.completed_at_ms>=p.started_at_ms);previous=p.completed_at_ms;
  for(const state of [p.state_before,p.state_after])stateCheck(state);
  assert(p.state_before.at_ms<=p.started_at_ms&&p.state_after.at_ms<=p.completed_at_ms&&p.state_after.at_ms>=p.started_at_ms);
  for(const n of p.nodes){assert.match(n.id,/^ax-\d+$/);finite(n.at_ms);assert(n.at_ms>=p.started_at_ms&&n.at_ms<=p.completed_at_ms);}
 }
 const scope=recipientScope(ui.phases[0],pid),authorization=ui.authorization,guard=ui.recipient_guard;
 assert.deepEqual(authorization.scope,scope);assert.deepEqual(guard.scope,scope);assert.equal(guard.verified,true);finite(authorization.at_ms);finite(guard.at_ms);stateCheck(guard.state);
 assert(authorization.at_ms>=ui.phases[0].completed_at_ms&&guard.state.at_ms>=authorization.at_ms&&guard.at_ms>=guard.state.at_ms&&event.before_ms>=guard.at_ms);
 assert(ui.phases[1].started_at_ms>=event.after_ms+900);finite(ui.completed_at_ms);assert(ui.completed_at_ms>=previous);
 const before=association(ui.phases[0],url,pid),after=association(ui.phases[1],url,pid);
 if(!after.browser_window_id||scope.browser_window_id!==after.browser_window_id||scope.page_web_area_id!==after.page_web_area_id)return{associated:false,reason:'exact page/window identity not preserved across Cmd-F',before,after};
 return{associated:after.associated,before,after};
}
export function validateMapping(record){
 const expected=JSON.parse(fs.readFileSync(new URL('./approved-host.json',import.meta.url))).runtime;
 const executable=record.executable;assert.equal(path.posix.normalize(executable),executable);assert(executable.startsWith('/')&&executable.endsWith('/native-chrome-pin/mount/Google Chrome.app/Contents/MacOS/Google Chrome'));
 const bundle=executable.slice(0,-'/Contents/MacOS/Google Chrome'.length),mapping=record.process_mapping;
 assert.equal(mapping.pid,record.launched_pid);assert.equal(mapping.method,'lsof -a -p OWNED_PID -d txt -Fn');assert.equal(mapping.files.length,2);
 const wanted=expected.loaded.map(p=>`${bundle}/${p}`);assert.deepEqual(mapping.files.map(f=>f.observed_path),wanted);assert.deepEqual(mapping.files.map(f=>f.canonical_path),wanted);
 for(const f of mapping.files){assert.equal(f.stamp.length,4);for(const x of f.stamp)assert.match(x,/^\d+$/);assert(BigInt(f.stamp[0])>0n&&BigInt(f.stamp[1])>0n&&BigInt(f.stamp[3])>0n);}
 assert.deepEqual(record.runtime,{product:expected.product,revision:expected.revision,jsVersion:expected.jsVersion,loaded:mapping.files.map(f=>f.canonical_path.slice(bundle.length+1))});
}
export function validateRecord(record,url){
 assert.equal(record.schema,'chrome-find-ax-discovery-page/v1');assert.equal(record.diagnostic_only,true);assert.equal(record.completed,true);assert.equal(record.error,null);
 assert.equal(record.page_url,url);assert.equal(record.case_id,CASE);assert.equal(record.launched_pid,record.cdp_browser_pid);assert(Number.isSafeInteger(record.launched_pid)&&record.launched_pid>1);validateMapping(record);
 assert(!record.navigation_overflow);assert.deepEqual(record.navigation,[{url,url_matches:true,main:true}]);
 const {loaded,before,dispatch,after}=record.cdp_page;validateCDPPage(loaded,url);validateCDPPage(before,url,loaded);validateCDPPage(dispatch,url,before);validateCDPPage(after,url,before);
 assert.deepEqual(record.authorized_scope,recipientScope(record.native_ax.phases[0],record.launched_pid));
 const identity=record.initial_clock,final=record.final_page.clock;validateClock(identity,identity,url);validateClock(final,identity,url);assert.equal(record.final_page.current_case,CASE);
 for(const c of [record.before_native_clock,record.after_native_clock]){validateClock(c,identity,url);assert(c.at_ms<=final.at_ms);}
 assert(record.before_native_clock.at_ms>=record.prepared.initial.clock.at_ms&&record.after_native_clock.at_ms>=record.before_native_clock.at_ms);
 const p=record.prepared;assert.deepEqual(p.spec,{id:CASE,cap:256,auto:true,accent:true});assert.equal(p.observed.normalized_sha256,TEXT_SHA);assert.equal(p.observed.sentinel_count,0);assert.equal(p.armed_clock,null);
 assert.equal(p.total_lines,1536);assert.equal(p.target_line,1472);assert.equal(p.blocks,6);assert.equal(p.accent_spans,2);assert.equal(p.observed.needle_count,1);
 assert.equal(p.needle,'MB_NATIVE_FIND_auto256_accent_189bd7ac');assert.equal(p.observed.lines,1536);assert.deepEqual(p.observed.content_visibility,Array(6).fill('auto'));assert.equal(p.observed.line_height,'20px');
 assert.deepEqual(record.checkpoints.map(x=>x.checkpoint),['native_callback','frame-1','frame-2','frame-4']);
 let previous=identity.at_ms;
 for(const point of [p.initial,...record.checkpoints]){
  validateClock(point.clock,identity,url);assert(point.clock.at_ms>=previous&&point.clock.at_ms<=final.at_ms);previous=point.clock.at_ms;
  if(point!==p.initial)assert(point.clock.at_ms>=record.after_native_clock.at_ms);assert.equal(point.target_text,p.needle);
  assert.equal(point.scroll_top,0);assert.deepEqual(point.scroll_events,[]);assert.equal(point.armed_clock,null);assert.equal(point.range_read_at_ms,null);assert.equal(point.passive_reveal,null);assert.equal(point.revealed,false);assert.equal(point.geometry_kind,'target_block');assert.deepEqual(point.mutations,[]);assert.equal(point.passive_overflow,false);assert(point.target.top>=point.host.bottom);assert.equal(point.selected_text,'');assert.equal(point.exact_target_range,false);
  assert.deepEqual(point.viewport,{width:1200,height:820,dpr:1});for(const entry of point.intersections){assert.equal(entry.scroll_top,0);assert.equal(entry.is_intersecting,false);validateClock(entry.clock,identity,url);}
 }
 assert.equal(record.clock_rows.length,12);assert.deepEqual(record.final_page.clock_rows,record.clock_rows);let prior=identity.at_ms;
 for(const [i,row]of record.clock_rows.entries()){
  validateClock(row.before,identity,url);validateClock(row.after,identity,url);assert(row.before.at_ms>=prior&&row.after.at_ms>=row.before.at_ms&&row.after.at_ms<=final.at_ms);prior=row.after.at_ms;assert.equal(row.index,i);assert.equal(row.status,200);assert.equal(row.body,'native-binary-behavior-clock-v1\n');assert.equal(row.resources.length,1);
  const r=row.resources[0];assert.equal(r.name,new URL(`/clock-payload.txt?sample=${i}`,url).href);assert.equal(r.initiator,'fetch');for(const k of ['start_ms','response_start_ms','response_end_ms'])finite(r[k]);assert(row.before.at_ms<=r.start_ms+1e-6&&r.start_ms<=r.response_start_ms&&r.response_start_ms<=r.response_end_ms&&r.response_end_ms<=row.after.at_ms+1e-6);
 }
 const result=validateNative(record.native_ax,record.launched_pid,record.executable,url);
 return{status:result.associated?'observed_explicit_ax_attachment':'observed_unassociated_ax_windows',association:result,diagnostic_only:true,native_find:'not exercised; Cmd-F only',stock_screen:'unchanged; no qualification'};
}
