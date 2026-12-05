import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {createHash} from 'node:crypto';
import {test} from 'node:test';
import {CASES,PAYLOAD,validateBehavior,validateClock,validateEligibility,passiveReveal} from './validate.mjs';
const url='http://127.0.0.1:45678/fixture.html',token='11111111-2222-4333-8444-555555555555';
function clock(at){return {token,sampled_time_origin:1796458551088,fresh_time_origin:1796458551088+Math.floor(at/1000),injected_at_ms:0,at_ms:at,page_url:url,same_document:true,same_performance:true,visibility:'visible',exits:[],marker:[{name:`behavior-document-${token}`,start_ms:0}],navigation:[{name:url,start_ms:0,type:'navigate'}]};}
function native(){const state={driver_pid:10,frontmost_pid:10,frontmost_owned:true,app_active:true,running_app_active:true,key_window:true,main_window:true,visible:true,occlusion_visible:true,regular_activation_policy:true,window_number:5,window_class:'NSWindow'};
 const events=['before_activation','activation_requested','before_navigation','measurement_completed'].map((event,sequence)=>({...state,event,sequence,kind:'marker',notification_pid:null,at_ms:[0,1,1001,14000][sequence]}));return {schema:'native-foreground-receipt/v1',experiment:'native-binary-behavior-001',condition:'confirmed',slot:'behavior-webkit',settle_seconds:1,activation_api:'NSApplication.activate(ignoringOtherApps:true)',activation_requested_at_ms:0,before_navigation:events[2],at_completion:events[3],events,event_overflow:0,refusals:[],clock:'ProcessInfo.systemUptime-relative; not subtracted from page performance.now'};}
function fixture(){
 const foreground=native();
 const cases=CASES.map((id,i)=>{const accent=id.endsWith('accent'),cap=id.startsWith('auto256')?256:128,auto=!id.startsWith('visible'),needle=`MB_NATIVE_FIND_${id.replaceAll('-','_')}_189bd7ac`,start=100+i*100;
  const host={top:40,bottom:780,left:40,right:1160},blockTop=40+Math.floor(1472/cap)*cap*20,armed=clock(start+0.1);
  const initialEntry={clock:clock(start-0.5),entry_time_ms:start-0.6,scroll_top:0,target_owned:true,is_intersecting:false,intersection_ratio:0,target_block:{top:blockTop,bottom:blockTop+cap*20,left:40,right:1160},host,intersection:{top:0,bottom:0,left:0,right:0}};
  const revealedEntry={clock:clock(start+0.7),entry_time_ms:start+0.6,scroll_top:29080,target_owned:true,is_intersecting:true,intersection_ratio:740/(cap*20),target_block:{top:blockTop-29080,bottom:blockTop+cap*20-29080,left:40,right:1160},host,intersection:host};
  const scroll={clock:clock(start+0.5),scroll_top:29080,is_trusted:true};
  const point=(checkpoint,t,initial=false)=>{const target=initial?initialEntry.target_block:{top:400,bottom:420,left:40,right:500};return {checkpoint,clock:clock(t),scroll_top:initial?0:29080,geometry_kind:initial?'target_block':'target_range',host,target,target_text:needle,selected_text:initial?'':needle,selection_collapsed:initial,range_collapsed:initial,selection_in_fixture:true,exact_target_range:!initial,revealed:!initial,viewport:{width:1200,height:820,dpr:1},mutations:[],armed_clock:initial?null:armed,range_read_at_ms:initial?null:start+0.9,passive_overflow:false,scroll_events:initial?[]:[scroll],intersections:initial?[initialEntry]:[initialEntry,revealedEntry],passive_reveal:initial?null:{rect:target,scroll_event_index:0,intersection_index:1,expected_line:{top:400,bottom:420},scroll_top:29080}};};
  return {id,prepared:{spec:{id,cap,auto,accent},needle,total_lines:1536,target_line:1472,blocks:1536/cap,accent_spans:accent?2:0,observed:{lines:1536,needle_count:1,normalized_sha256:'a'.repeat(64),content_visibility:Array(1536/cap).fill(auto?'auto':'visible'),line_height:'20px',white_space:'pre',overflow_y:'auto',overflow_anchor_supported:true,overflow_anchor:'none',scroll_behavior:'auto'},initial:point('before_native_find',start,true),armed_clock:armed},native_match_found:true,native_before:{...foreground.before_navigation,event:'before_find',at_ms:2000+i*100},native_after:{...foreground.before_navigation,event:'after_find',at_ms:2050+i*100},checkpoints:['native_callback','frame-1','frame-2','frame-4'].map((x,j)=>point(x,start+j+1))};
 });
 const clock_rows=Array.from({length:12},(_,i)=>({index:i,before:clock(1000+i*1000),after:clock(1010+i*1000),status:200,body:PAYLOAD,resources:[{name:new URL(`/clock-payload.txt?sample=${i}`,url).href,initiator:'fetch',start_ms:1001+i*1000,response_start_ms:1005+i*1000,response_end_ms:1009+i*1000}]}));
 return {schema:'native-binary-behavior/v1',diagnostic_only:true,completed:true,error:null,api:'production PageFind.search -> WKWebView.find',page_url:url,engine:{name:'WKWebView',webkit_bundle_version:'21624.5.1.11.3',web_view_class:'WKWebView',occlusion_detection_disabled:true},navigation:{started:1,finished:1,decisions:[{url,allowed:true,main_frame:true}]},foreground_experiment:foreground,initial_clock:clock(10),cases,clock_rows,final_page:{clock:clock(13000),clock_rows,current_case:CASES.at(-1)}};
}
test('fixed native fixture accepts fresh timeOrigin drift on one preserved relative axis',()=>{
 const r=fixture(),summary=validateBehavior(r,url);assert.equal(summary.find_cases,6);assert.equal(summary.clock_fetches,12);assert.equal(summary.fresh_time_origin_range_ms,13);assert.equal(summary.chrome_find,'not_verified');
});
test('document-start implementation freezes one sampled origin and rejects changed document identity',()=>{
 let tick=10,origin=100000;const markers=[],events={};const document={visibilityState:'visible'};
 const performance={get timeOrigin(){return origin++;},now:()=>tick++,mark:name=>markers.push({name,startTime:tick++}),getEntriesByName:name=>markers.filter(x=>x.name===name),getEntriesByType:()=>[{name:url,startTime:0,type:'navigate'}]};
 const ctx=vm.createContext({document,performance,location:{href:url},crypto:{randomUUID:()=>token},addEventListener:(name,fn)=>events[name]=fn});vm.runInContext(fs.readFileSync(new URL('./clock.js',import.meta.url),'utf8'),ctx);
 const copy=x=>JSON.parse(JSON.stringify(x));const first=copy(ctx.__behaviorClock.snapshot());const later=copy(ctx.__behaviorClock.snapshot());validateClock(later,first,url);assert(later.fresh_time_origin>first.fresh_time_origin);assert.equal(later.sampled_time_origin,first.sampled_time_origin);
 assert.throws(()=>vm.runInContext(fs.readFileSync(new URL('./clock.js',import.meta.url),'utf8'),ctx),/duplicate/);
 ctx.document={visibilityState:'visible'};assert.throws(()=>validateClock(copy(ctx.__behaviorClock.snapshot()),first,url));ctx.document=document;
 events.pagehide();assert.throws(()=>validateClock(copy(ctx.__behaviorClock.snapshot()),first,url));
});
test('navigation, token, marker, relative clock and resource mismatches fail closed',()=>{
 const mutations=[r=>r.cases[1].checkpoints[0].clock.token='aaaaaaaa-2222-4333-8444-555555555555',r=>r.final_page.clock.sampled_time_origin++,r=>r.initial_clock.marker.push({...r.initial_clock.marker[0]}),r=>r.clock_rows[0].resources[0].response_end_ms=2000,r=>r.clock_rows[1].resources.push({...r.clock_rows[1].resources[0]}),r=>r.clock_rows[0].resources[0].name+='&wrong=1',r=>r.clock_rows[0].after.same_performance=false,r=>r.navigation.started=2,r=>r.navigation.decisions[0].allowed=false,r=>r.cases[0].checkpoints[1].clock.at_ms=0];
 for(const mutate of mutations){const r=fixture();mutate(r);assert.throws(()=>validateBehavior(r,url));}
});
test('native match alone cannot hide a reveal, text, DOM or exposure failure',()=>{
 for(const mutate of [r=>r.cases[1].checkpoints.at(-1).revealed=false,r=>r.cases[2].checkpoints.at(-1).target.top=30000,r=>r.cases[3].native_match_found=false,r=>r.cases[4].checkpoints[0].selected_text='wrong',r=>r.cases[5].checkpoints[1].mutations.push('childList'),r=>r.cases[0].native_after.frontmost_pid=55,r=>r.cases[0].prepared.initial.scroll_top=1,r=>r.cases.pop()]){const r=fixture();mutate(r);assert.throws(()=>validateBehavior(r,url));}
});
test('passive guard never reads Range geometry without an actual positive scroll',()=>{
 const row=fixture().cases[1],p=row.checkpoints[0];let reads=0;
 const state={scroll_top:p.scroll_top,initial_scroll_top:0,armed_at_ms:row.prepared.armed_clock.at_ms,scroll_events:p.scroll_events,intersections:p.intersections,line_offset:64,line_height:20,cap:128,viewport:p.viewport};
 assert(passiveReveal(state,()=>{reads++;return p.target;}));assert.equal(reads,1);
 for(const mutate of [s=>{s.scroll_top=0;},s=>{s.scroll_events=[];},s=>{s.scroll_events[0].is_trusted=false;},s=>{s.intersections.at(-1).is_intersecting=false;},s=>{s.intersections.at(-1).target_block.top=900;},s=>{s.intersections.at(-1).entry_time_ms=s.armed_at_ms-1;}]){
  const changed=structuredClone(state);mutate(changed);assert.equal(passiveReveal(changed,()=>{throw Error('observer caused the reveal');}),null);
 }
});
test('forged visible target rectangle with no scroll is refused, including visible controls',()=>{
 for(const id of ['visible-plain','auto128-plain']){const r=fixture(),row=r.cases.find(x=>x.id===id);for(const point of row.checkpoints){point.scroll_top=0;point.scroll_events=[];point.passive_reveal.scroll_top=0;point.intersections.at(-1).scroll_top=0;}assert.throws(()=>validateBehavior(r,url));}
});
test('preselected target, native label and sequential chronology forgeries are refused',()=>{
 const mutations=[r=>{r.cases[0].prepared.initial.selected_text=r.cases[0].prepared.needle;},r=>{r.cases[0].prepared.initial.selection_collapsed=false;},r=>{r.cases[0].prepared.initial.range_collapsed=false;},r=>{r.cases[0].prepared.initial.exact_target_range=true;},r=>{r.final_page.current_case='visible-plain';},r=>{r.cases[0].native_before.event='after_find';},r=>{r.cases[0].native_after.event='before_find';},r=>{r.cases[0].native_after.at_ms=NaN;},r=>{r.cases[0].native_after.at_ms=r.cases[0].native_before.at_ms;},r=>{r.cases[1].native_before.at_ms=r.cases[0].native_after.at_ms-1;},r=>{r.cases[0].checkpoints[0].range_read_at_ms=r.cases[0].prepared.armed_clock.at_ms;}];
 for(const mutate of mutations){const r=fixture();mutate(r);assert.throws(()=>validateBehavior(r,url));}
});
test('Chrome eligibility is never reported as actual Find validation',()=>{
 for(const trusted of [false,true]){const row={schema:'chrome-find-eligibility/v1',method:'AXIsProcessTrusted',trusted,prompt_requested:false,tcc_changed:false,chrome_started:false,find_exercised:false,status:'not_verified',reason:trusted?'Chrome menu/query/result adapter is not established by this pilot':'Accessibility permission unavailable'};validateEligibility(row);assert.throws(()=>validateEligibility({...row,find_exercised:true}));assert.throws(()=>validateEligibility({...row,prompt_requested:true}));}
});
test('rendered fixture and containment receipts must agree across block shapes',()=>{
 for(const mutate of [r=>r.cases[1].prepared.observed.normalized_sha256='b'.repeat(64),r=>r.cases[1].prepared.observed.content_visibility[0]='visible',r=>r.cases[1].prepared.observed.needle_count=2,r=>r.cases[0].prepared.observed.lines=1535]){const r=fixture();mutate(r);assert.throws(()=>validateBehavior(r,url));}
});
test('production PageFind is exact and no clock payload body is synthesized in admission',()=>{
 const bytes=fs.readFileSync(new URL('./PageFind.swift',import.meta.url));const blob=createHash('sha1').update(Buffer.concat([Buffer.from(`blob ${bytes.length}\0`),bytes])).digest('hex');assert.equal(blob,'d26ca3e00fddcc120815fb157ba005c1261500cc');
 assert.equal(fs.readFileSync(new URL('./clock-payload.txt',import.meta.url),'utf8'),PAYLOAD);
 const r=fixture();r.clock_rows[0].body='wrong';assert.throws(()=>validateBehavior(r,url));
});
