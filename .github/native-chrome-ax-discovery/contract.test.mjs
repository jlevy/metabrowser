import assert from 'node:assert/strict';
import fs from 'node:fs';
import {test} from 'node:test';
import {association,recipientScope,validateCDPPage,authorizeScope,projectCDP,fixtureRequest,validateNative,validateMapping,validateRecord,CASE,TEXT_SHA} from './validate.mjs';
import {admitWith} from './admission.mjs';
const pid=42,url='http://127.0.0.1:43123/fixture.html',executable='/hosted/native-chrome-pin/mount/Google Chrome.app/Contents/MacOS/Google Chrome';
const ref=id=>({error:0,type:'element',id}),list=ids=>({count_error:0,read_error:0,count:ids.length,ids,truncated:false});
const role=value=>({error:0,value});
const matches=comparison=>({error:0,comparison});
function phase(after){
 const at=after?1200:10,state=t=>({at_ms:t,pid,executable,active:true,regular:true,terminated:false,frontmost_pid:pid});
 const node=(id,r,parent,children,window='ax-1')=>({id,pid,pid_error:0,at_ms:at+10,role:role(r),parent:ref(parent),children:list(children),window:ref(window),top_level:ref('ax-1')});
 const nodes=[node('ax-0','AXApplication','ax-9',[]),node('ax-1','AXWindow','ax-0',after?['ax-2','ax-4']:['ax-2']),node('ax-2','AXGroup','ax-1',['ax-3']),node('ax-3','AXWebArea','ax-2',[])];
 delete nodes[0].children;nodes[0].children_not_read='application menus and unrelated UI excluded';nodes[1].minimized={error:0,value:false};nodes[3].owned_url=matches('equal');nodes[3].children_not_read='web content excluded';delete nodes[3].children;
 if(after)nodes.push(node('ax-4','AXWindow','ax-1',['ax-5'],'ax-4'),node('ax-5','AXGroup','ax-4',['ax-6'],'ax-4'),{...node('ax-6','AXTextField','ax-5',[],'ax-4'),find_name:true,name_matches:{title:matches('equal'),description:matches('different')},field_value:{error:0,empty:true,length:0}});
 return{label:after?'after_cmd_f':'before_cmd_f',started_at_ms:at,completed_at_ms:at+100,complete:true,state_before:state(at-1),state_after:state(at+99),roots:{focused_window:ref('ax-1'),main_window:ref('ax-1'),focused_ui:ref(after?'ax-6':'ax-3'),windows:list(after?['ax-1','ax-4']:['ax-1'])},nodes};
}
function native(){const phases=[phase(false),phase(true)],scope=recipientScope(phases[0],pid);return{schema:'chrome-find-ax-discovery/v1',completed:true,status:'observed',trusted:true,query_typed:false,prompt_requested:false,tcc_changed:false,pid,executable,page_url:url,events:[{pid,code:3,command:true,unicode:'',before_ms:200,after_ms:201}],phases,authorization:{scope,at_ms:120},recipient_guard:{scope,verified:true,at_ms:180,state:{...phases[0].state_after,at_ms:170}},completed_at_ms:1400};}
test('separate native Find window is associated only by explicit reciprocal attachment to the exact page',()=>{
 const result=validateNative(native(),pid,executable,url);assert.equal(result.associated,true);assert.deepEqual(result.after.intermediate_windows,['ax-4']);assert.equal(result.after.browser_window_id,'ax-1');
});
test('same PID, title, focus, or a sibling window alone never establishes attachment',()=>{
 for(const mutate of [p=>p.nodes.find(n=>n.id==='ax-4').parent=ref('ax-0'),p=>p.nodes.find(n=>n.id==='ax-1').children=list(['ax-2']),p=>p.nodes.find(n=>n.id==='ax-6').window=ref('ax-1')]){const r=phase(true);mutate(r);assert.equal(association(r,url,pid).associated,false);}
});
test('wrong, missing, duplicate or stale page URL/window bindings remain unassociated',()=>{
 for(const mutate of [p=>p.nodes.find(n=>n.id==='ax-3').owned_url.comparison='different',p=>delete p.nodes.find(n=>n.id==='ax-3').owned_url,p=>p.nodes.push({...p.nodes.find(n=>n.id==='ax-3'),id:'ax-88'}),p=>p.roots.windows=list(['ax-4']),p=>p.nodes.find(n=>n.id==='ax-3').window=ref('ax-4'),p=>p.nodes.find(n=>n.id==='ax-1').children.truncated=true]){const r=phase(true);mutate(r);assert.equal(association(r,url,pid).associated,false);}
 const r=native();r.phases[0].nodes.find(n=>n.id==='ax-3').owned_url.comparison='different';assert.throws(()=>validateNative(r,pid,executable,url));
});
test('content-nested Find spoof, populated field, missing edges and foreign refs cannot pass',()=>{
 for(const mutate of [p=>p.nodes.find(n=>n.id==='ax-5').role=role('AXWebArea'),p=>p.nodes.find(n=>n.id==='ax-6').find_name=false,p=>p.nodes.find(n=>n.id==='ax-6').field_value.empty=false,p=>p.nodes.find(n=>n.id==='ax-5').parent=ref('ax-77'),p=>p.nodes.find(n=>n.id==='ax-4').pid=99]){const r=phase(true);mutate(r);assert.equal(association(r,url,pid).associated,false);}
});
test('second key, typed input, trust prompt, wrong process and partial graph refuse completed discovery',()=>{
 for(const mutate of [r=>r.events.push({...r.events[0]}),r=>r.events[0].unicode='x',r=>r.events[0].code=0,r=>r.query_typed=true,r=>r.tcc_changed=true,r=>r.prompt_requested=true,r=>r.phases[1].state_after.frontmost_pid=99,r=>r.phases[1].complete=false,r=>r.phases[1].started_at_ms=300,r=>r.phases[1].nodes.push({...r.phases[1].nodes[0]})]){const r=native();mutate(r);assert.throws(()=>validateNative(r,pid,executable,url));}
});
test('discovery adapter has only the fixed Cmd-F pair and never enumerates web children',()=>{
 const source=fs.readFileSync(new URL('./ChromeAX.swift',import.meta.url),'utf8');
 assert.equal((source.match(/\.postToPid\(pid\)/g)||[]).length,2);assert(!/keyboardSetUnicodeString|AXUIElementPerformAction|AXUIElementSetAttributeValue|AXIsProcessTrustedWithOptions/.test(source));
 assert(source.includes('"web content excluded"'));assert(source.includes('let fixed = origin'));
});
test('measured process mapping rejects absent/outside/ambiguous code independently of declared runtime',()=>{
 const expected=JSON.parse(fs.readFileSync(new URL('./approved-host.json',import.meta.url))).runtime,bundle=executable.slice(0,-'/Contents/MacOS/Google Chrome'.length);
 const make=()=>({executable,launched_pid:pid,runtime:expected,process_mapping:{pid,method:'lsof -a -p OWNED_PID -d txt -Fn',files:expected.loaded.map(p=>({observed_path:bundle+'/'+p,canonical_path:bundle+'/'+p,stamp:['1','2','3','4']}))}});
 validateMapping(make());for(const mutate of [r=>delete r.process_mapping,r=>r.process_mapping.files[0].observed_path='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',r=>r.process_mapping.files.push({...r.process_mapping.files[0]}),r=>r.process_mapping.pid=99]){const r=make();mutate(r);assert.throws(()=>validateMapping(r));}
});
function record(){
 const token='11111111-2222-4333-8444-555555555555',clock=at=>({token,sampled_time_origin:1800000000000,fresh_time_origin:1800000000000,injected_at_ms:0,at_ms:at,page_url:url,same_document:true,same_performance:true,visibility:'visible',exits:[],marker:[{name:`behavior-document-${token}`,start_ms:0}],navigation:[{name:url,start_ms:0,type:'navigate'}]});
 const runtime=JSON.parse(fs.readFileSync(new URL('./approved-host.json',import.meta.url))).runtime,bundle=executable.slice(0,-'/Contents/MacOS/Google Chrome'.length),needle='MB_NATIVE_FIND_auto256_accent_189bd7ac';
 const point=(checkpoint,at)=>({checkpoint,clock:clock(at),scroll_top:0,scroll_events:[],armed_clock:null,range_read_at_ms:null,passive_reveal:null,revealed:false,geometry_kind:'target_block',mutations:[],passive_overflow:false,target:{top:25640,bottom:30760,left:40,right:1160},host:{top:40,bottom:780,left:40,right:1160},target_text:needle,selected_text:'',exact_target_range:false,viewport:{width:1200,height:820,dpr:1},intersections:[{clock:clock(at-1),scroll_top:0,is_intersecting:false}]});
 const cdp={target_id:'owned-page',total_page_targets:1,target_list_truncated:false,targets:[{targetId:'owned-page',type:'page',url,url_matches:true}],window:{windowId:700,bounds:{windowState:'normal'}},frame:{id:'owned-frame',url,url_matches:true}};
 const clock_rows=Array.from({length:12},(_,i)=>({index:i,status:200,body:'native-binary-behavior-clock-v1\n',before:clock(1000+i*1000),after:clock(1010+i*1000),resources:[{name:new URL(`/clock-payload.txt?sample=${i}`,url).href,initiator:'fetch',start_ms:1001+i*1000,response_start_ms:1002+i*1000,response_end_ms:1003+i*1000}]}));
 return{schema:'chrome-find-ax-discovery-page/v1',diagnostic_only:true,completed:true,error:null,page_url:url,case_id:CASE,launched_pid:pid,cdp_browser_pid:pid,executable,runtime,process_mapping:{pid,method:'lsof -a -p OWNED_PID -d txt -Fn',files:runtime.loaded.map((p,i)=>({observed_path:bundle+'/'+p,canonical_path:bundle+'/'+p,stamp:['1',String(i+2),'3','4']}))},navigation:[{url,url_matches:true,main:true}],cdp_page:{loaded:structuredClone(cdp),before:cdp,dispatch:structuredClone(cdp),after:structuredClone(cdp)},authorized_scope:recipientScope(phase(false),pid),initial_clock:clock(10),before_native_clock:clock(110),after_native_clock:clock(1900),prepared:{spec:{id:CASE,cap:256,auto:true,accent:true},observed:{normalized_sha256:TEXT_SHA,sentinel_count:0,needle_count:1,lines:1536,content_visibility:Array(6).fill('auto'),line_height:'20px'},armed_clock:null,total_lines:1536,target_line:1472,blocks:6,accent_spans:2,needle,initial:point('before_native_find',100)},checkpoints:['native_callback','frame-1','frame-2','frame-4'].map((p,i)=>point(p,2000+i)),clock_rows,final_page:{clock:clock(13000),current_case:CASE,clock_rows},native_ax:native()};
}
test('completed discovery binds the sole CDP page and unchanged fixture without claiming Find behavior',()=>{
 const good=record(),summary=validateRecord(good,url);assert.equal(summary.status,'observed_explicit_ax_attachment');assert.equal(summary.native_find,'not exercised; Cmd-F only');
 for(const mutate of [r=>r.cdp_page.after.targets.push({...r.cdp_page.after.targets[0]}),r=>r.cdp_page.after.frame.id='other',r=>r.cdp_page.after.targets[0].url='about:blank',r=>r.cdp_page.after.window.windowId=701,r=>r.checkpoints[0].scroll_top=1,r=>r.checkpoints[0].range_read_at_ms=1999,r=>r.checkpoints[0].mutations.push('childList'),r=>r.final_page.clock.token='changed',r=>r.clock_rows[0].resources[0].name+='&wrong=1']){const r=record();mutate(r);assert.throws(()=>validateRecord(r,url));}
});
test('successful discovery cannot override changed immutable snapshot or failed cleanup',()=>{
 const approved=JSON.parse(fs.readFileSync(new URL('./approved-host.json',import.meta.url))),make=()=>{
  const r=record(),names=['fixture.html','passive-reveal.js','fixture.js','clock-payload.txt'],fileStamps=Array.from({length:6},()=>['1','2','3','4']);fileStamps[1]=r.process_mapping.files[0].stamp.slice();fileStamps[3]=r.process_mapping.files[1].stamp.slice();
  const requests=['/fixture.html','/passive-reveal.js','/fixture.js',...Array.from({length:12},(_,i)=>`/clock-payload.txt?sample=${i}`)].map(url=>({url,method:'GET',status:200,bytes:10,sha256:'a'.repeat(64)}));
  return{'host-finalization.json':{exit_code:0,snapshot_ready:true,end_code:0,detach_code:0},'cleanup.json':{complete:true},'chrome-pin/start-files.json':{content:approved.chrome,verification:{strict:true},fileStamps},'chrome-pin/end-files.json':{content:structuredClone(approved.chrome),verification:{strict:true},fileStamps:structuredClone(fileStamps)},'chrome-pin/start-runtime.json':approved.runtime,'chrome-pin/end-runtime.json':structuredClone(approved.runtime),'ax-preflight.json':{status:'eligible',trusted:true,prompt_requested:false,tcc_changed:false},'display-admission.json':{width:1600,height:1200,scale:1,refreshHz:60,visibleWidth:1600,visibleHeight:1200},'chrome-record.json':r,'fixture-identity.json':{url,files:Object.fromEntries(names.map(n=>[n,{bytes:10,sha256:'a'.repeat(64)}]))},'server-requests.json':requests,'manifest.json':{files:Object.fromEntries(names.map(n=>[`.github/native-chrome-ax-discovery/${n}`,'a'.repeat(64)]))},'native-ax.json':structuredClone(r.native_ax),'native-ax-exit.json':{code:0,signal:null,error:null}};
 };
 const good=make();assert.equal(admitWith(n=>good[n]).status,'observed_explicit_ax_attachment');
 for(const mutate of [r=>r['host-finalization.json'].end_code=1,r=>r['cleanup.json'].complete=false,r=>r['chrome-pin/end-files.json'].content.cdhash='wrong',r=>r['chrome-record.json'].process_mapping.files[0].stamp[1]='999',r=>r['native-ax.json'].completed=false,r=>r['server-requests.json'].pop()]){const r=make();mutate(r);assert.throws(()=>admitWith(n=>r[n]));}
});
test('missing role, unreadable second WebArea, and enumeration failure away from Find refuse any uniqueness claim',()=>{
 const mutations=[
  p=>delete p.nodes.find(n=>n.id==='ax-5').role,
  p=>p.nodes.find(n=>n.id==='ax-5').role={error:-25204,value:null},
  p=>p.nodes.find(n=>n.id==='ax-5').role={error:0,value:null},
  p=>p.nodes.find(n=>n.id==='ax-2').children.read_error=-25204,
  p=>{const sibling={...structuredClone(p.nodes.find(n=>n.id==='ax-2')),id:'ax-70',children:{count_error:-25204,read_error:null,count:null,ids:[],truncated:false}};p.nodes.push(sibling);p.nodes.find(n=>n.id==='ax-1').children=list(['ax-2','ax-4','ax-70']);},
  p=>{const sibling={...structuredClone(p.nodes.find(n=>n.id==='ax-3')),id:'ax-71',owned_url:{error:-25204,comparison:'unreadable'}};p.nodes.push(sibling);p.nodes.find(n=>n.id==='ax-2').children=list(['ax-3','ax-71']);},
  p=>p.nodes.find(n=>n.id==='ax-2').children=list(['ax-3','ax-unread']),
  p=>p.roots.windows.read_error=-25204,
 ];
 for(const mutate of mutations){const r=native();mutate(r.phases[1]);assert.equal(association(r.phases[1],url,pid).associated,false);assert.throws(()=>validateNative(r,pid,executable,url));}
});
test('raw names, arbitrary roles and unrelated URLs cannot enter admitted AX exports',()=>{
 for(const mutate of [p=>p.nodes[1].title='private title',p=>p.nodes[2].description='private description',p=>p.nodes[3].url={error:0,value:'https://private.invalid/path'},p=>p.nodes[3].owned_url.value=url,p=>p.nodes[2].role.value='private role',p=>p.nodes.find(n=>n.id==='ax-6').name_matches.title.value='Find']){const r=native();mutate(r.phases[1]);assert.throws(()=>validateNative(r,pid,executable,url));}
 const source=fs.readFileSync(new URL('./ChromeAX.swift',import.meta.url),'utf8');assert(!source.includes('row["title"]'));assert(!source.includes('row["description"]'));assert(!source.includes('row["url"]'));assert(source.includes('AXUIElementSetMessagingTimeout(element, 0.15)'));assert(source.includes('AXUIElementSetMessagingTimeout(item, 0.15)'));
});
test('CDP export redacts non-owned page URLs and truncates inventory without admitting it',()=>{
 const input={targetInfos:[{targetId:'owned-page',type:'page',url:'https://private.invalid/title?q=secret',title:'private title'}],window:{windowId:700,bounds:{windowState:'normal'}},frame:{id:'owned-frame',url:'https://private.invalid/other'},targetId:'owned-page'};
 const projected=projectCDP(input,url);assert(!JSON.stringify(projected).includes('private'));assert.equal(projected.targets[0].url,null);assert.equal(projected.frame.url,null);assert.throws(()=>validateCDPPage(projected,url));
 input.targetInfos=Array.from({length:20},(_,i)=>({targetId:String(i),type:'page',url}));const many=projectCDP(input,url);assert.equal(many.targets.length,8);assert.equal(many.total_page_targets,20);assert.equal(many.target_list_truncated,true);assert.throws(()=>validateCDPPage(many,url));
});
test('no authorization is sent for altered CDP target, URL, frame, normal window or failed scope retention',async()=>{
 const baseline=record().cdp_page.before;
 const mutations=[p=>p.targets.push({...p.targets[0]}),p=>p.total_page_targets=2,p=>p.targets[0].url=null,p=>p.targets[0].url_matches=false,p=>p.targets[0].targetId='other',p=>p.frame.id='replacement',p=>p.frame.url=null,p=>p.window.windowId=701,p=>p.window.bounds.windowState='minimized'];
 for(const mutate of mutations){const current=structuredClone(baseline);mutate(current);let sent=0;await assert.rejects(()=>authorizeScope({phase:phase(false),pid,url,baseline,readCDP:async()=>current,retain:async()=>{},send:async()=>{sent++;}}));assert.equal(sent,0);}
 let sent=0;await assert.rejects(()=>authorizeScope({phase:phase(false),pid,url,baseline,readCDP:async()=>structuredClone(baseline),retain:async()=>{throw Error('retention failed');},send:async()=>{sent++;}}));assert.equal(sent,0);
 const order=[];await authorizeScope({phase:phase(false),pid,url,baseline,readCDP:async()=>{order.push('CDP');return baseline;},retain:async()=>{order.push('retain');},send:async msg=>{order.push('authorize');assert.equal(msg.command,'allow_single_cmd_f');assert.deepEqual(msg.scope,recipientScope(phase(false),pid));}});assert.deepEqual(order,['CDP','retain','authorize']);
});
test('unscoped focus/main, pre-existing Find or incomplete traversal cannot authorize even one key',async()=>{
 const mutations=[p=>p.roots.focused_window=ref('ax-2'),p=>p.roots.main_window=ref('ax-2'),p=>p.nodes[3].parent=ref('ax-0'),p=>p.nodes[3].window=ref('ax-2'),p=>p.nodes[3].find_name=true,p=>delete p.nodes[2].role,p=>p.nodes[2].children.count_error=-25204,p=>p.nodes[3].owned_url={error:-25204,comparison:'unreadable'},p=>p.complete=false];
 for(const mutate of mutations){const p=phase(false);mutate(p);let reads=0,sends=0;await assert.rejects(()=>authorizeScope({phase:p,pid,url,baseline:record().cdp_page.before,readCDP:async()=>{reads++;return record().cdp_page.before;},retain:async()=>{},send:async()=>{sends++;}}));assert.equal(reads,0);assert.equal(sends,0);}
});
test('replay requires authorization and the immediate native guard before the fixed event',()=>{
 for(const mutate of [r=>delete r.authorization,r=>delete r.recipient_guard,r=>r.recipient_guard.verified=false,r=>r.recipient_guard.scope.browser_window_id='ax-99',r=>r.recipient_guard.state.frontmost_pid=99,r=>r.recipient_guard.at_ms=201,r=>r.authorization.at_ms=0,r=>r.recipient_guard.state.at_ms=119]){const r=native();mutate(r);assert.throws(()=>validateNative(r,pid,executable,url));}
});
test('only explicit unsupported AXChildren on a known leaf is terminal, never a container or timeout',()=>{
 const good=native(),field=good.phases[1].nodes.find(n=>n.id==='ax-6');field.leaf_children_unsupported=true;field.children={count_error:-25205,read_error:null,count:null,ids:[],truncated:false};assert.equal(validateNative(good,pid,executable,url).associated,true);
 for(const mutate of [f=>f.role=role('AXGroup'),f=>f.children.count_error=-25204,f=>f.children.ids=['unseen'],f=>f.children.count=1]){const r=structuredClone(good);mutate(r.phases[1].nodes.find(n=>n.id==='ax-6'));assert.throws(()=>validateNative(r,pid,executable,url));}
});
test('HTTP receipt accepts only exact raw synthetic targets and never exports normalized private prefixes',()=>{
 const targets=['/fixture.html','/passive-reveal.js','/fixture.js',...Array.from({length:12},(_,i)=>`/clock-payload.txt?sample=${i}`)];
 for(const target of targets){const r=fixtureRequest('GET',target);assert.equal(r.allowed,true);assert.equal(r.url,target);assert.equal(r.name,target.split('?')[0].slice(1));}
 for(const target of ['/sensitive-segment/../fixture.html','/%66ixture.html','//fixture.html','http://private.invalid/fixture.html','/fixture.html?','/clock-payload.txt?sample=00','/clock-payload.txt?sample=12','/clock-payload.txt?sample=1&private=secret','/favicon.ico?private=secret','/%','%','http://[',undefined])assert.deepEqual(fixtureRequest('GET',target),{allowed:false,url:null,name:null});
 assert.deepEqual(fixtureRequest('GET','/favicon.ico'),{allowed:false,url:'/favicon.ico',name:null});assert.deepEqual(fixtureRequest('POST','/fixture.html'),{allowed:false,url:null,name:null});
});
