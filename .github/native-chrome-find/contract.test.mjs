import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {test} from 'node:test';
import {CASE,QUERY,PAYLOAD,TEXT_SHA,validateUI,validateRecord,validateToolbar,passiveReveal} from './validate.mjs';
import {admitWith} from './admission.mjs';
import {validateClock} from './clock-contract.mjs';
const url='http://127.0.0.1:45678/fixture.html',token='11111111-2222-4333-8444-555555555555';
const executable='/hosted/private/native-chrome-pin/mount/Google Chrome.app/Contents/MacOS/Google Chrome';
const clock=at=>({token,sampled_time_origin:1796458551088,fresh_time_origin:1796458551088+Math.floor(at/1000),injected_at_ms:0,at_ms:at,page_url:url,same_document:true,same_performance:true,visibility:'visible',exits:[],marker:[{name:`behavior-document-${token}`,start_ms:0}],navigation:[{name:url,start_ms:0,type:'navigate'}]});
function ui(){
 const state=(label,at)=>({label,at_ms:at,pid:42,executable,active:true,regular:true,terminated:false,frontmost_pid:42});
 const specs=[{code:3,command:true,unicode:''},{code:0,command:true,unicode:''},...Array.from('~'+QUERY,unicode=>({code:0,command:false,unicode})),{code:123,command:true,unicode:''},{code:117,command:false,unicode:''}];
 const events=specs.map((s,i)=>{const at=i<specs.length-2?10+i:100+i-(specs.length-2);return{...s,pid:42,before_ms:at,after_ms:at+0.5};});
 const chain=[{id:'10',parent_id:'20',pid:42,role:'AXTextField'},{id:'20',parent_id:'30',pid:42,role:'AXGroup'},{id:'30',parent_id:'40',pid:42,role:'AXWindow'}];
 const bar=(at,q,result)=>({at_ms:at,pid:42,window_id:'30',scope_id:'20',field_id:'10',close_id:'11',result_id:'12',ancestry:structuredClone(chain),window_role:'AXWindow',window_minimized:false,scope_within_focused_window:true,excluded_web_areas:true,query:q,field_value:q,result_label:result,close_count:1,result_count:1,nodes:[
  {id:'10',parent_id:'20',pid:42,role:'AXTextField',title:'Find',description:'',value:q,focused_field:true},
  {id:'11',parent_id:'20',pid:42,role:'AXButton',title:'',description:'Close find bar',value:'',focused_field:false},
  {id:'12',parent_id:'20',pid:42,role:'AXStaticText',title:result,description:'',value:result==='No results'?'0/0':'1/1',focused_field:false},
  {id:'20',parent_id:'30',pid:42,role:'AXGroup',title:'Find in page',description:'',value:'',focused_field:false}]});
 return {schema:'chrome-native-find-ui/v2',status:'native_toolbar_match',trusted:true,prompt_requested:false,tcc_changed:false,method:'CGEvent.postToPid native Find sentinel zero-to-one; AX ancestry and toolbar readback',pid:42,executable,query:QUERY,
  before_activation:state('before_activation',0),before_find:state('before_find',1),before_transition:state('before_transition',95),after_find:state('after_find',120),completed_at_ms:121,events,
  field_before:{role:'AXTextField',title:'Find',description:'',value:'',at_ms:10.75},initial_ancestry:chain,
  field_values:Array.from('~'+QUERY,(_,i)=>({at_ms:12.75+i,value:('~'+QUERY).slice(0,i+1)})),zero_ready_at_ms:81,page_arm_ack_at_ms:90,
  zero_toolbar:bar(80,'~'+QUERY,'No results'),zero_rechecked:bar(91,'~'+QUERY,'No results'),toolbar:bar(110,QUERY,'Result 1 of 1')};
}
function fixture(){
 const host={top:40,bottom:780,left:40,right:1160},blockTop=25640,armed=clock(170);
 const initialEntry={clock:clock(99.5),entry_time_ms:99.4,scroll_top:0,target_owned:true,is_intersecting:false,intersection_ratio:0,target_block:{top:blockTop,bottom:blockTop+5120,left:40,right:1160},host,intersection:{top:0,bottom:0,left:0,right:0}};
 const revealedEntry={clock:clock(190),entry_time_ms:189.9,scroll_top:29080,target_owned:true,is_intersecting:true,intersection_ratio:740/5120,target_block:{top:blockTop-29080,bottom:blockTop+5120-29080,left:40,right:1160},host,intersection:host};
 const zeroEntry={...initialEntry,clock:clock(149.5),entry_time_ms:149.4};
 const scroll={clock:clock(180),scroll_top:29080,is_trusted:true};
 const point=(checkpoint,t,initial=false)=>{const target=initial?initialEntry.target_block:{top:400,bottom:420,left:40,right:500};return {checkpoint,clock:clock(t),scroll_top:initial?0:29080,geometry_kind:initial?'target_block':'target_range',host,target,target_text:QUERY,selected_text:'',selection_collapsed:true,range_collapsed:true,selection_in_fixture:true,exact_target_range:false,revealed:!initial,viewport:{width:1200,height:820,dpr:1},mutations:[],armed_clock:initial?null:armed,range_read_at_ms:initial?null:t-0.1,passive_overflow:false,scroll_events:initial?[]:[scroll],intersections:initial?[initialEntry]:[initialEntry,zeroEntry,revealedEntry],passive_reveal:initial?null:{rect:target,scroll_event_index:0,intersection_index:2,expected_line:{top:400,bottom:420},scroll_top:29080}};};
 const clock_rows=Array.from({length:12},(_,i)=>({index:i,before:clock(1000+i*1000),after:clock(1010+i*1000),status:200,body:PAYLOAD,resources:[{name:new URL(`/clock-payload.txt?sample=${i}`,url).href,initiator:'fetch',start_ms:1001+i*1000,response_start_ms:1005+i*1000,response_end_ms:1009+i*1000}]}));
 const runtime=JSON.parse(fs.readFileSync(new URL('./approved-host.json',import.meta.url))).runtime;
 const zero={...point('zero_result_before_arm',150,true),intersections:[initialEntry,zeroEntry]},native_ui=ui();
 const process_mapping={pid:42,method:'lsof -a -p OWNED_PID -d txt -Fn',files:runtime.loaded.map((p,i)=>({observed_path:executable.slice(0,-'/Contents/MacOS/Google Chrome'.length)+'/'+p,canonical_path:executable.slice(0,-'/Contents/MacOS/Google Chrome'.length)+'/'+p,stamp:['1',String(10+i),'123456','456789']}))};
 const native_zero_ui={...structuredClone(native_ui),status:'zero_ready',events:structuredClone(native_ui.events.slice(0,-2))};
 return {schema:'chrome-native-find-pilot/v1',diagnostic_only:true,completed:true,error:null,api:'native Chrome Find toolbar',case_id:CASE,page_url:url,launched_pid:42,cdp_browser_pid:42,executable,runtime,process_mapping,navigation:[{url,main:true}],native_ui,native_zero_ui,initial_clock:clock(10),before_native_clock:clock(110),after_native_clock:clock(200),arming:{zero,armed_clock:armed},
  prepared:{spec:{id:CASE,cap:256,auto:true,accent:true},needle:QUERY,total_lines:1536,target_line:1472,blocks:6,accent_spans:2,observed:{lines:1536,needle_count:1,sentinel_count:0,normalized_sha256:TEXT_SHA,content_visibility:Array(6).fill('auto'),line_height:'20px',white_space:'pre',overflow_y:'auto',overflow_anchor_supported:true,overflow_anchor:'none',scroll_behavior:'auto'},initial:point('before_native_find',100,true),armed_clock:null},
  checkpoints:['native_callback','frame-1','frame-2','frame-4'].map((p,i)=>point(p,201+i)),clock_rows,final_page:{clock:clock(13000),clock_rows,current_case:CASE}};
}
test('native toolbar plus passive reveal works without DOM Selection',()=>{const r=fixture();assert.equal(validateRecord(r,url).status,'chrome_small_fixture_native_find_verified');assert.equal(r.checkpoints.at(-1).selected_text,'');});
test('trust, native action and PID ownership cannot be replaced by eligibility',()=>{
 for(const mutate of [u=>u.status='eligible',u=>u.trusted=false,u=>u.prompt_requested=true,u=>u.tcc_changed=true,u=>u.method='window.find',u=>u.after_find.frontmost_pid=99,u=>u.after_find.executable='/other',u=>u.events[2].pid=99,u=>u.events.pop(),u=>u.events[0].command=false,u=>u.events[3].unicode='wrong']){const x=ui();mutate(x);assert.throws(()=>validateUI(x,42,executable));}
});
test('only an exact native toolbar query/result in the focused owned window admits',()=>{
 for(const mutate of [u=>u.toolbar.field_value='wrong',u=>u.toolbar.nodes[0].value='wrong',u=>u.toolbar.nodes[0].title='Address',u=>u.toolbar.nodes[1].description='Close tab',u=>u.toolbar.nodes[2].title='1/1',u=>u.toolbar.nodes[2].role='AXWebArea',u=>u.toolbar.nodes[2].pid=99,u=>u.toolbar.nodes.push({...u.toolbar.nodes[2]}),u=>u.toolbar.scope_within_focused_window=false,u=>u.toolbar.window_minimized=true,u=>u.toolbar.excluded_web_areas=false]){const x=ui();mutate(x);assert.throws(()=>validateUI(x,42,executable));}
});
test('native event/field/result chronology is checked separately from page clocks',()=>{
 for(const mutate of [u=>u.before_find.at_ms=100,u=>u.after_find.at_ms=NaN,u=>u.field_before.at_ms=0,u=>u.toolbar.at_ms=0,u=>u.events[2].before_ms=0,u=>u.completed_at_ms=0]){const x=ui();mutate(x);assert.throws(()=>validateUI(x,42,executable));}
});
test('no-scroll visible-rectangle false positive is rejected',()=>{
 const r=fixture();for(const point of r.checkpoints){point.scroll_top=0;point.scroll_events=[];point.passive_reveal.scroll_top=0;point.intersections.at(-1).scroll_top=0;}assert.throws(()=>validateRecord(r,url));
 const point=fixture().checkpoints[0],state={scroll_top:0,initial_scroll_top:0,armed_at_ms:100.1,scroll_events:[],intersections:point.intersections,line_offset:192,line_height:20,cap:256,viewport:point.viewport};assert.equal(passiveReveal(state,()=>{throw Error('forced reveal');}),null);
});
test('preselection, mutations, wrong document and late Range reads cannot hide failure',()=>{
 for(const mutate of [r=>r.prepared.initial.selected_text=QUERY,r=>r.prepared.initial.selection_collapsed=false,r=>r.checkpoints[0].mutations.push('childList'),r=>r.checkpoints[0].range_read_at_ms=120,r=>r.checkpoints[0].scroll_events[0].is_trusted=false,r=>r.checkpoints.at(-1).revealed=false,r=>r.final_page.current_case='other',r=>r.final_page.clock.token='aaaaaaaa-2222-4333-8444-555555555555',r=>r.final_page.clock.sampled_time_origin++,r=>r.checkpoints[0].clock.same_document=false,r=>r.navigation.push({url,main:true}),r=>r.runtime.revision='wrong',r=>r.cdp_browser_pid=99]){const x=fixture();mutate(x);assert.throws(()=>validateRecord(x,url));}
});
test('fixed twelve exact relative resource receipts are required',()=>{
 for(const mutate of [r=>r.clock_rows[0].body='wrong',r=>r.clock_rows[0].resources[0].name+='&wrong=1',r=>r.clock_rows[0].resources[0].response_end_ms=2000,r=>r.clock_rows[0].resources.push({...r.clock_rows[0].resources[0]}),r=>r.clock_rows.pop()]){const x=fixture();mutate(x);assert.throws(()=>validateRecord(x,url));}
});
test('document-start implementation freezes one origin while retaining fresh getter drift',()=>{
 let tick=10,origin=100000;const markers=[],events={},document={visibilityState:'visible'};
 const performance={get timeOrigin(){return origin++;},now:()=>tick++,mark:name=>markers.push({name,startTime:tick++}),getEntriesByName:name=>markers.filter(x=>x.name===name),getEntriesByType:()=>[{name:url,startTime:0,type:'navigate'}]};
 const ctx=vm.createContext({document,performance,location:{href:url},crypto:{randomUUID:()=>token},addEventListener:(name,fn)=>events[name]=fn});vm.runInContext(fs.readFileSync(new URL('./clock.js',import.meta.url),'utf8'),ctx);
 const copy=x=>JSON.parse(JSON.stringify(x)),first=copy(ctx.__behaviorClock.snapshot()),later=copy(ctx.__behaviorClock.snapshot());validateClock(later,first,url);assert(later.fresh_time_origin>first.fresh_time_origin);assert.equal(later.sampled_time_origin,first.sampled_time_origin);
 events.pagehide();assert.throws(()=>validateClock(copy(ctx.__behaviorClock.snapshot()),first,url));
});
test('archive admission refuses missing finalization, changed snapshot and server identities',()=>{
 const approved=JSON.parse(fs.readFileSync(new URL('./approved-host.json',import.meta.url)));
 const make=()=>{
  const record=fixture(),names=['fixture.html','passive-reveal.js','fixture.js','clock-payload.txt'];
  const manifest={files:Object.fromEntries(names.map(n=>[`.github/native-chrome-find/${n}`,'a'.repeat(64)]))};
  const requests=['/fixture.html','/passive-reveal.js','/fixture.js',...Array.from({length:12},(_,i)=>`/clock-payload.txt?sample=${i}`)].map(url=>({url,method:'GET',status:200,bytes:20,sha256:'a'.repeat(64)}));
  const fileStamps=Array.from({length:6},()=>['1','2','3','4']);fileStamps[1]=record.process_mapping.files[0].stamp.slice();fileStamps[3]=record.process_mapping.files[1].stamp.slice();
  return {'host-finalization.json':{exit_code:0,snapshot_ready:true,end_code:0,detach_code:0},'cleanup.json':{complete:true},'chrome-pin/start-files.json':{content:approved.chrome,verification:{strict:true},fileStamps},'chrome-pin/end-files.json':{content:structuredClone(approved.chrome),verification:{strict:true},fileStamps:structuredClone(fileStamps)},'chrome-pin/start-runtime.json':approved.runtime,'chrome-pin/end-runtime.json':structuredClone(approved.runtime),'ax-preflight.json':{status:'eligible',trusted:true,prompt_requested:false,tcc_changed:false},'display-admission.json':{width:1600,height:1200,scale:1,refreshHz:60,visibleWidth:1600,visibleHeight:1200},'chrome-record.json':record,'fixture-identity.json':{url,files:Object.fromEntries(names.map(n=>[n,{bytes:20,sha256:'a'.repeat(64)}]))},'server-requests.json':requests,'manifest.json':manifest,'native-ui.json':structuredClone(record.native_ui),'native-ui-zero.json':structuredClone(record.native_zero_ui),'native-ui-exit.json':{code:0,signal:null,error:null}};
 };
 const good=make();assert.equal(admitWith(name=>good[name]).status,'chrome_small_fixture_native_find_verified');
 for(const mutate of [r=>delete r['host-finalization.json'],r=>r['host-finalization.json'].end_code=1,r=>r['cleanup.json'].complete=false,r=>r['chrome-pin/end-files.json'].content.cdhash='wrong',r=>r['chrome-pin/end-runtime.json'].revision='wrong',r=>r['server-requests.json'][0].sha256='wrong',r=>r['server-requests.json'].pop(),r=>r['native-ui.json'].status='inability',r=>r['ax-preflight.json'].trusted=false,r=>r['chrome-record.json'].process_mapping.files[0].stamp[1]='999',r=>delete r['native-ui-zero.json']]){const rows=make();mutate(rows);assert.throws(()=>admitWith(name=>rows[name]));}
});
test('stale prefix results cannot pass the observed sentinel zero-to-one transition',()=>{
 for(const mutate of [u=>delete u.zero_toolbar,u=>u.zero_toolbar.result_label='Result 1 of 1',u=>u.zero_toolbar.nodes[2].title='Result 1 of 1',u=>u.zero_rechecked.field_value=QUERY,u=>u.field_values[0].value=QUERY[0],u=>u.events[2].unicode=QUERY[0],u=>u.events.at(-1).code=51,u=>u.page_arm_ack_at_ms=u.zero_ready_at_ms,u=>u.zero_toolbar.at_ms=u.toolbar.at_ms,u=>u.toolbar.result_id='999']){const r=ui();mutate(r);assert.throws(()=>validateUI(r,42,executable));}
 for(const mutate of [r=>r.arming.zero.scroll_top=1,r=>r.arming.zero.scroll_events.push(r.checkpoints[0].scroll_events[0]),r=>r.arming.zero.intersections.at(-1).is_intersecting=true,r=>r.arming.zero.range_read_at_ms=150,r=>r.prepared.armed_clock=clock(105),r=>r.arming.armed_clock.at_ms=140,r=>r.checkpoints[0].scroll_events[0].clock.at_ms=160,r=>r.prepared.observed.sentinel_count=1]){const r=fixture();mutate(r);assert.throws(()=>validateRecord(r,url));}
});
test('content ancestry, whole-window aggregation and merged status/close nodes are refused',()=>{
 for(const mutate of [b=>b.ancestry[1].role='AXWebArea',b=>b.ancestry[0].parent_id='30',b=>b.scope_id=b.window_id,b=>b.nodes[3].role='AXWebArea',b=>b.nodes[1].parent_id='30',b=>b.nodes[2].parent_id='999',b=>b.nodes[2].id=b.close_id,b=>{b.nodes[1].title='Result 1 of 1';b.nodes.splice(2,1);b.result_id=b.close_id;},b=>b.ancestry.at(-1).role='AXGroup',b=>b.nodes[0].parent_id='999']){const bar=ui().toolbar;mutate(bar);assert.throws(()=>validateToolbar(bar,42,QUERY,'Result 1 of 1'));}
});
test('measured code mappings cannot be missing, outside, ambiguous, or merely declared',()=>{
 for(const mutate of [r=>delete r.process_mapping,r=>r.process_mapping.files=[],r=>r.process_mapping.pid=99,r=>r.process_mapping.files[0].observed_path='/unrelated/Google Chrome',r=>r.process_mapping.files[0].canonical_path='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',r=>r.process_mapping.files.push({...r.process_mapping.files[0]}),r=>r.process_mapping.files[1]={...r.process_mapping.files[0]},r=>r.process_mapping.files[0].stamp=[],r=>r.executable='/unrelated/Google Chrome']){const r=fixture();mutate(r);assert.throws(()=>validateRecord(r,url));}
});
test('actual zero-state arming waits for passive zero scroll and never measures a target Range',async()=>{
 const source=fs.readFileSync(new URL('./fixture.js',import.meta.url),'utf8'),start=source.indexOf('  async function zeroAndArm()'),end=source.indexOf('  async function checkpoints()',start);assert(start>0&&end>start);
 const body=source.slice(start,end);
 const make=zero=>{const effects=[],current={observing:true,armed_clock:null,target_block:{}};const context=vm.createContext({current,intersectionsObserver:{unobserve:x=>effects.push('unobserve'),observe:x=>effects.push('observe')},frame:async()=>effects.push('frame'),snapshot:label=>{assert.equal(label,'zero_result_before_arm');return zero;},clock:{snapshot:()=>clock(170)}});vm.runInContext(body,context);return{context,current,effects};};
 const good=make(fixture().arming.zero),result=await good.context.zeroAndArm();assert.equal(result.armed_clock.at_ms,170);assert.equal(good.current.armed,true);assert.deepEqual(good.effects,['unobserve','observe','frame']);
 for(const mutate of [z=>z.scroll_top=1,z=>z.scroll_events.push({}),z=>z.intersections.at(-1).is_intersecting=true,z=>z.range_read_at_ms=150,z=>z.mutations.push('childList')]){const zero=structuredClone(fixture().arming.zero);mutate(zero);const r=make(zero);await assert.rejects(r.context.zeroAndArm());assert.equal(r.current.armed_clock,null);}
});
