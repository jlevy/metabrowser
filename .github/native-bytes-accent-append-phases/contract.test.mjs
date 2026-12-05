import assert from 'node:assert/strict';import fs from 'node:fs';import path from 'node:path';import vm from 'node:vm';import {webcrypto,createHash,randomUUID} from 'node:crypto';import {fileURLToPath} from 'node:url';import {test} from 'node:test';
import {EXPERIMENT,config,SCHEDULE,caseSpec,validateRecord,comparePair,summarize,requireHosted} from './contract.mjs';
import overlay from './overlays.cjs';
import {binaryOverlay,restoreBytes} from './binary-overlay.cjs';
import {execFileSync} from 'node:child_process';
const here=path.dirname(fileURLToPath(import.meta.url)),root=path.resolve(here,'../../..'),inputs=process.env.BINARY_INPUTS||path.join(root,'inputs');
const hash=b=>createHash('sha256').update(b).digest('hex');
const modulePath='/plugin-static/binary/@'+'a'.repeat(16)+'/bytes-view.js';
function native(slot){const state={driver_pid:10,frontmost_pid:10,frontmost_owned:true,app_active:true,running_app_active:true,key_window:true,main_window:true,visible:true,occlusion_visible:true,regular_activation_policy:true,window_number:5,window_class:'NSWindow'};
 const events=['before_activation','activation_requested','before_navigation','measurement_completed'].map((event,sequence)=>({...state,event,sequence,kind:'marker',notification_pid:null,at_ms:[0,1,1001,9000][sequence]}));return{schema:'native-foreground-receipt/v1',experiment:EXPERIMENT,condition:'confirmed',slot,settle_seconds:1,activation_api:'NSApplication.activate(ignoringOtherApps:true)',activation_requested_at_ms:0,before_navigation:events[2],at_completion:events[3],events,event_overflow:0,refusals:[],clock:'ProcessInfo.systemUptime-relative; not subtracted from page performance.now'};}
const terminal=()=>({exit_code:0,end_code:0,detach_code:0,display_cleanup_code:0,coverage_verified:true});
function chromeProof(){const bundle='/hosted/native-chrome-pin/mount/Google Chrome.app',runtime=config.expected.chrome;return{schema:'native-layout-chrome-process/v1',detached:true,launched_pid:42,browser_pid:42,process_group:42,lsof_pid:42,executable:bundle+'/Contents/MacOS/Google Chrome',method:'lsof -a -p OWNED_PID -d txt -Fn',runtime,files:runtime.loaded.map(name=>({observed_path:bundle+'/'+name,canonical_path:bundle+'/'+name,stamp:['1','2','3','4']})),verified_before_capture:true,verified_at_ms:1,capture_started_at_ms:2,capture_finished_at_ms:3,cleanup:{complete:true,stop_group_completed:true,independent_group_absent:true,profile_removed:true,pid:42,at_ms:4},completed:true};}
function fixture(arm,id,engine='webkit',caseName='binary-accent-8mib'){
 const spec=caseSpec(caseName),cap=128,blocks=128,canonical=spec.bytes+1000000,literal=canonical-blocks+1;
 const moduleUrl='http://127.0.0.1:1'+modulePath;
 const d={schema:'binary-block-count-dom/v1',arm,lines_per_block:cap,post_timing:true,page_time_origin:1,page_url:`http://127.0.0.1:1/view/${caseName}.bin`,blocks,line_counts:Array(blocks).fill(cap),lines:16384,literal_dom_characters:literal,canonical_characters:canonical,canonical_utf8_bytes:canonical,canonical_sha256:'a'.repeat(64),nodes:{elements:blocks,text_nodes:blocks,text_characters:literal},scroll_height:300000,errors:[],
 geometry:[0,Math.floor(blocks/2),blocks-1].map(index=>({index,lines:cap,line_height:18,height:cap*18,text_height:cap*18-3,expected_height:cap*18,size_error_px:0,selected:true,content_visibility:'auto',contain:'none'})),scope:'layout-only',
 semantics:{schema:'binary-cross-semantics/v1',rendered_payload:{bytes:spec.bytes,sha256:spec.sha256},accent:{span_count:spec.accent_dropped?0:100,characters:spec.accent_dropped?0:400,range_count:spec.accent_dropped?0:100,coverage_sha256:'b'.repeat(64),tokens_valid:true,selection:spec.accent_dropped?null:{text:'‹00›',selected:true}},
 boundaries:[256,512,768].map(line=>({line,tail_chars:2,expected:'abcd',range_text:'abcd',selected_text:'ab\ncd',valid:true})),
 module:{url:moduleUrl,resource_count:1,resources:[{url:moduleUrl,start_ms:1,response_end_ms:2,initiator_type:'script'}],fresh_status:200,fresh_bytes:20000,fresh_sha256:config.binary_overlay_sha256,after_stock_timing:true}}};
 const token=randomUUID(),clock=at=>({token,sampled_time_origin:1,fresh_time_origin:4,injected_at_ms:0,at_ms:at,page_url:d.page_url,same_document:true,same_performance:true,visibility:'visible',hidden_seen:false,visibility_overflow:0,visibility_events:[],exits:[],marker:[{name:`binary-layout-document-${token}`,start_ms:0}],navigation:[{name:d.page_url,start_ms:0,type:'navigate'}]});d.document_clock=clock(6000);d.clock_end=clock(100100);
 const counts=spec.stages.map((_x,i)=>i===spec.stages.length-1?blocks:Math.floor((i+1)*blocks/spec.stages.length)),stages=counts.map((loaded,i)=>({dom_ms:100,layout_ms:150,frame_ms:180,loaded_observed_after_ms:181,after_response_ms:80,dom_to_force_ms:0,force_layout_ms:50,loaded,added:i?loaded-counts[i-1]:undefined,diagnostic_readout:`Showing ${spec.stages[i].toFixed(1)} MB of ${(spec.bytes/1048576).toFixed(1)} MB.`}));
 d.chunk_resources=stages.map((s,i)=>{const trigger=i*1000,offset=i===0?0:spec.stages[i-1]*1048576,limit=(spec.stages[i]-(i===0?0:spec.stages[i-1]))*1048576;
  s.loaded_observed_after_ms=trigger+181;s.response_to_dom_ms=30;s[i===0?'response_end_ms':'response_ms']=70;
  s.diagnostic_clock={document_clock:clock(trigger+181),page_time_origin:d.page_time_origin,page_url:d.page_url,trigger_ms:trigger,dom_ms:trigger+100,force_start_ms:trigger+100,layout_ms:trigger+150,frame_ms:trigger+180,stock_request:{start:trigger+10,response_end:trigger+70}};
  return{url:`http://127.0.0.1:1/api/plugin/binary/chunk?path=${caseName}.bin&offset=${offset}&limit=${limit}`,initiator_type:'fetch',start_ms:trigger+10,response_start_ms:trigger+20,response_end_ms:trigger+70};
 });
 const proof={schema:'executing-bytes-module/v1',url:moduleUrl,expected_path:modulePath,source:'import.meta.url',document_clock:clock(200),page_time_origin:1,checked_at_ms:200};
 stages[0].module_proof=proof;d.semantics.module.executed_proof={...proof,document_clock:clock(100000),checked_at_ms:100000};
 const chrome=engine==='chrome'?chromeProof():undefined;
 const armRecord={chrome_process:chrome,id,arm,engine,case:caseName,expected_module_path:modulePath,status:'captured',screen_locked:false,error:null,cleanup_errors:[],admission_errors:[],record:{chrome_process:chrome,case:'binary',foreground_experiment:engine==='webkit'?native(id):undefined,engine:engine==='webkit'?{name:'WKWebView',macos:'26.7.2',webkit_bundle_version:config.expected.webkit,occlusion_detection_disabled:true}:{name:'Chrome',...config.expected.chrome},web_process_pid:11,environment:{visibility:'visible',visibility_at_end:'visible',viewport:{width:1200,height:820},device_pixel_ratio:1},result:{layout_scroll_start:clock(4000),layout_scroll_end:clock(5000),open:stages[0],clicks:stages.slice(1),readout:`Showing ${(spec.bytes/1048576).toFixed(1)} MB of ${(spec.bytes/1048576).toFixed(1)} MB.`,accent_dropped:spec.accent_dropped,blocks,scroll:{scroll_height:300000,client_height:820,samples:[0.5,1,0.25,0.75,0].map(to=>({to,work_ms:20}))},block_count_diagnostic:d}}};
 armRecord.record.result.append_phase_diagnostic=phaseFixture(armRecord,clock);return armRecord;
}
function phaseFixture(a,clock){
 const r=a.record.result,d=r.block_count_diagnostic,rows=[],counts={};
 if(a.arm==='B')for(const [i,s]of [r.open,...r.clicks].entries()){
  const spec=caseSpec(a.case),loaded=spec.stages[i]*1048576,before=i?spec.stages[i-1]*1048576:0,t=s.diagnostic_clock.trigger_ms,id=rows.length;
  rows.push({id,kind:'applyChunk',parent_id:null,start_ms:t+75,end_ms:t+95,status:'complete',data:{offset:before,limit:loaded-before,repaint:i===0,path:a.case+'.bin',loaded_before:before,next_offset:loaded},result:{loaded_bytes:loaded,loaded_chunks:i+1,accent:true}},
  {id:id+1,kind:'blocksHtml',parent_id:id,start_ms:t+80,end_ms:t+85,status:'complete',data:{bytes:loaded-before,loaded_bytes:loaded,loaded_chunks:i+1,chars_per_line:80,line_height_px:18,accent:true},result:{lines:4096,blocks:32,html_characters:10000}},
  {id:id+2,kind:'insertAdjacentHTML',parent_id:id,start_ms:t+86,end_ms:t+90,status:'complete',data:{bytes:loaded-before,loaded_bytes:loaded,loaded_chunks:i+1,html_characters:10000},result:{}});
  if(i===0)rows.push({id:rows.length,kind:'resize.armed',parent_id:id,start_ms:t+91,end_ms:t+91,status:'point',data:{loaded_bytes:loaded,loaded_chunks:1},result:{}});
 }
 for(const row of rows)counts[row.kind]=(counts[row.kind]??0)+1;
 return {schema:'native-bytes-append-phases/v1',arm:a.arm,enabled:a.arm==='B',lines_per_block:128,limit:256,overflow:0,errors:0,open_spans:[],rows,counts,document_clock:clock(5500),page_url:d.page_url,page_time_origin:d.page_time_origin,executing_module_url:d.semantics.module.url,frozen_after_stock_scroll:true};
}
function campaign(caseName='binary-accent-8mib'){return{module_stamp:{schema:'binary-module-stamp/v1',stamp:'a'.repeat(16),resource_path:modulePath,sha256:config.binary_overlay_sha256,derivation:'installed StampedTree + plugin_asset_prefix'},case:caseName,shard_id:caseName,run_id:'123',run_attempt:'1',workflow_sha:'d'.repeat(40),repository:'jlevy/metabrowser',workflow_ref:`jlevy/metabrowser/.github/workflows/cli-0170-native-bytes-accent-append-phases.yml@refs/heads/${config.branch}`,corpora:{[caseName+'.bin']:{bytes:caseSpec(caseName).bytes,sha256:caseSpec(caseName).sha256}},integrity_ok:true,final_corpus_verified:true,final_chrome_verified:true,installed_overlay:{wheel_sha256:config.product.wheel_sha256,overlay_sha256:config.binary_overlay_sha256,all_other_package_files_unchanged:true},cleanup_errors:[],experiment:config.experiment,finished:'done',units:SCHEDULE.shards.find(x=>x.id===caseName).units.map(u=>{const session={id:randomUUID(),pid:100,origin:'http://127.0.0.1:1',closed:true,cleanup_errors:[],served_binary_sha256:config.binary_overlay_sha256};return{...u,session,arms:u.arms.map(arm=>({...fixture(arm,`${u.id}-${arm}`,u.engine,caseName),server_session:session.id}))};})};}
function finalForce(arm,value){const s=arm.record.result.clicks.at(-1);s.force_layout_ms=value;s.layout_ms=s.dom_ms+value;s.frame_ms=s.layout_ms+30;s.after_response_ms=s.layout_ms-s.response_ms;s.diagnostic_clock.layout_ms=s.diagnostic_clock.trigger_ms+s.layout_ms;s.diagnostic_clock.frame_ms=s.diagnostic_clock.trigger_ms+s.frame_ms;s.diagnostic_clock.document_clock.at_ms=s.diagnostic_clock.frame_ms+1;s.loaded_observed_after_ms=s.diagnostic_clock.frame_ms+1;}
test('14 fixed WebKit captures retain six independent observer-control pairs',()=>{
 assert.equal(SCHEDULE.shards.length,1);assert.equal(SCHEDULE.shards.reduce((n,s)=>n+s.units.reduce((m,u)=>m+u.arms.length,0),0),14);
 for(const shard of SCHEDULE.shards){const c=campaign(shard.id),result=summarize(c);assert.equal(result.complete,true);assert.equal(result.retained_pairs.length,6);
  for(const engine of ['webkit']){const measured=shard.units.filter(x=>!x.warmup&&x.engine===engine);assert.equal(measured.length,6);assert.equal(measured.filter(x=>x.arms.join('')==='AB').length,3);assert.equal(result.engines[engine].median_final_force_ratio,1);assert.equal(result.engines[engine].stages.length,caseSpec(shard.id).stages.length);}
 }
});
test('required warmup semantics and all slots survive partial failure without aggregate acceptance',()=>{
 for(const change of [c=>c.units.pop(),c=>{c.units[3].arms[0].status='refused';},c=>{c.integrity_ok=false;},c=>{c.final_chrome_verified=false;},c=>{c.installed_overlay.overlay_sha256='0'.repeat(64);},c=>{c.units[0].arms[1].record.result.block_count_diagnostic.canonical_sha256='b'.repeat(64);}]){
  const c=campaign();change(c);const result=summarize(c);assert.equal(result.complete,false);for(const e of Object.values(result.engines)){assert.equal(e.median_final_force_ratio,null);assert.deepEqual(e.stages,[]);}
 }
 const c=campaign();finalForce(c.units[0].arms[1],300);assert.equal(summarize(c).engines.webkit.median_final_force_ratio,1);
});
test('native or Chrome identity, fixture stages, accent and fresh module mismatches refuse',()=>{
 for(const change of [a=>{a.record.foreground_experiment.events=[];},a=>{a.record.engine.webkit_bundle_version='other';},a=>{a.record.result.clicks.pop();},a=>{a.record.result.accent_dropped=true;},a=>{a.record.result.clicks[1].diagnostic_readout='wrong';},a=>{a.record.result.block_count_diagnostic.semantics.module.fresh_sha256='0'.repeat(64);},a=>{a.record.result.block_count_diagnostic.semantics.boundaries[0].selected_text='wrong';}]){const a=fixture('A','x');change(a);assert.throws(()=>validateRecord(a.record,a));}
 const chrome=fixture('A','x','chrome');chrome.record.engine.revision='@'+'0'.repeat(40);assert.throws(()=>validateRecord(chrome.record,chrome));
 const accent=fixture('A','x','webkit','binary-accent-8mib');accent.record.result.block_count_diagnostic.semantics.accent.span_count=0;assert.throws(()=>validateRecord(accent.record,accent));
});
test('text-equivalent grouping cannot hide changed accent coverage or boundary selection',()=>{
 for(const caseName of Object.keys(config.cases)){const a=fixture('A','a','webkit',caseName),b=fixture('B','b','webkit',caseName);assert.equal(comparePair(a,b).ratio,1);
  const bad=structuredClone(b);bad.record.result.block_count_diagnostic.semantics.accent.coverage_sha256='c'.repeat(64);assert.throws(()=>comparePair(a,bad));
 }
});
test('every stage requires one exact chunk and reconciled raw response/DOM/layout clocks',()=>{
 const changes=[
  (r,d)=>{r.open.response_end_ms=null;},(r,d)=>{r.open.after_response_ms=1000000;},
  (r,d)=>{r.clicks[0].response_ms=101;},(r,d)=>{r.open.response_to_dom_ms=31;},
  (r,d)=>{r.clicks[0].diagnostic_clock.dom_ms=1069;},(r,d)=>{r.open.diagnostic_clock.page_time_origin=2;},
  (r,d)=>{r.open.diagnostic_clock.stock_request=null;},(r,d)=>{r.clicks[0].diagnostic_clock.trigger_ms=1100;},
  (r,d)=>{d.chunk_resources[0].url=d.chunk_resources[0].url.replace('127.0.0.1:1','127.0.0.1:2');},
  (r,d)=>{d.chunk_resources[0].url=d.chunk_resources[0].url.replace('/chunk?','/chunk-other?');},
  (r,d)=>{d.chunk_resources[0].url=d.chunk_resources[0].url.replace('/api/plugin/binary/chunk','/assets/chunk.js');},
  (r,d)=>{d.chunk_resources[0].url=d.chunk_resources[0].url.replace('offset=0','offset=1');},
  (r,d)=>{d.chunk_resources[0].url=d.chunk_resources[0].url.replace('limit=1048576','limit=1');},
  (r,d)=>{d.chunk_resources[0].url=d.chunk_resources[0].url.replace('binary-accent-8mib.bin','binary-8mib.bin');},
  (r,d)=>{d.chunk_resources[0].url+='&offset=0';},
  (r,d)=>{d.chunk_resources.push(structuredClone(d.chunk_resources[0]));},
  (r,d)=>{d.chunk_resources.push({...d.chunk_resources[0],url:'http://127.0.0.1:1/assets/chunk.js'});},
  (r,d)=>{d.chunk_resources[0].response_end_ms=101;},(r,d)=>{d.chunk_resources[1].start_ms=999;},
  (r,d)=>{d.chunk_resources=[];},
 ];
 for(const change of changes){const a=fixture('A','x'),r=a.record.result,d=r.block_count_diagnostic;change(r,d);assert.throws(()=>validateRecord(a.record,a));}
 const a=fixture('A','x'),s=a.record.result.open,r=a.record.result.block_count_diagnostic.chunk_resources[0];
 r.response_end_ms=70.04;s.diagnostic_clock.stock_request.response_end=70.04;assert.doesNotThrow(()=>validateRecord(a.record,a));
 r.response_end_ms=70.06;s.diagnostic_clock.stock_request.response_end=70.06;assert.throws(()=>validateRecord(a.record,a));
});
test('zero baseline force stays retained with no ratio and local invocation refuses',()=>{
 const c=campaign();for(const u of c.units)for(const a of u.arms)finalForce(a,0);const r=summarize(c);assert.equal(r.complete,true);assert.equal(r.engines.webkit.median_final_force_ratio,null);assert.throws(()=>requireHosted({},'darwin'));
});
test('exact production formatter preserves all line and accent HTML under both grouping sizes',async()=>{
 const read=p=>fs.readFileSync(path.join(inputs,p)),outputs=overlay.overlays(read),p='src/metabrowser/builtin_plugins/binary/bytes-view.js';
 assert.equal(restoreBytes(outputs[p]),read(p).toString());assert.equal(hash(outputs[p]),config.binary_overlay_sha256);
 assert.throws(()=>overlay.overlays(p=>Buffer.concat([read(p),Buffer.from(' ')])));
 const formatter=await import('data:text/javascript;base64,'+read('src/metabrowser/builtin_plugins/binary/byte-format.js').toString('base64'));
 const body=outputs[p].slice(outputs[p].indexOf('  const blocksHtml = (bytes) => {'),outputs[p].indexOf('  /** Every Load more control'));
 const build=(cap,accent)=>vm.runInNewContext(body+';blocksHtml;',{LINES_PER_BLOCK:cap,appendPhases:{begin:()=>null,end:()=>{}},state:{bytesLoaded:120003},loaded:[1],formatByteLines:formatter.formatByteLines,metrics:{charsPerLine:80,lineHeightPx:18},accentEnabled:accent,mb:{escapeHtml:s=>s.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')}});
 const unpack=html=>[...html.matchAll(/<div class="binary-bytes-block" style="contain-intrinsic-size: auto (\d+)px">([\s\S]*?)<\/div>/g)].map(m=>{assert.equal(Number(m[1]),m[2].split('\n').length*18);return m[2];});
 for(const accent of [false,true])for(const shape of [i=>i%256,i=>i%513===0?0:65,i=>[38,60,62,0,255][i%5]]){
  const bytes=Uint8Array.from({length:120003},(_,i)=>shape(i)),a=unpack(build(128,accent)(bytes)),b=unpack(build(256,accent)(bytes));assert.equal(a.join('\n'),b.join('\n'));assert(b.length<a.length);assert.equal(b.length,Math.ceil(a.length/2));if(accent)assert(a.join('').includes('binary-byte-code'));
 }
});
test('exact production relative module graph exposes its stamped executing URL before appends',()=>{
 const read=p=>fs.readFileSync(path.join(inputs,p),'utf8'),outputs=overlay.overlays(read);
 const prefixTemplate=read('src/metabrowser/plugin_loader/static_assets.py').match(/return f"([^"\n]*\{stamp\.digest\}[^"\n]*)"/)[1];
 const prefix=prefixTemplate.replace('{name}','binary').replace('{stamp.digest}','a'.repeat(16)),origin='http://127.0.0.1:1';
 const payload={origin,prefix,proof:fs.readFileSync(path.join(here,'module-proof.js'),'utf8'),files:{'index.js':read('src/metabrowser/builtin_plugins/binary/index.js'),'bytes-view.js':outputs['src/metabrowser/builtin_plugins/binary/bytes-view.js'],'byte-format.js':read('src/metabrowser/builtin_plugins/binary/byte-format.js')}};
 const script=`import fs from 'node:fs';import vm from 'node:vm';import assert from 'node:assert/strict';const p=JSON.parse(fs.readFileSync(0,'utf8'));
 for(const cap of [128,256]){let registered=false;const context=vm.createContext({URL,location:{origin:p.origin},performance:{timeOrigin:1,now:()=>200},__binaryLayoutClock:{origin:1,snapshot:()=>({at_ms:200})},__binaryBlockLines:cap,__binaryExpectedModulePath:p.prefix+'/bytes-view.js',window:{metabrowser:{registerView:(kind,view,x)=>{assert.equal(kind,'binary');assert.equal(view,'bytes');assert.equal(typeof x.render,'function');registered=true;}}}});
 const modules=new Map(Object.entries(p.files).map(([name,source])=>{const url=p.origin+p.prefix+'/'+name;return[url,new vm.SourceTextModule(source,{context,identifier:url,initializeImportMeta:(meta,module)=>{meta.url=module.identifier;}})];}));
 const entry=modules.get(p.origin+p.prefix+'/index.js');await entry.link((specifier,from)=>{const module=modules.get(new URL(specifier,from.identifier).href);assert(module,'unexpected relative import');return module;});await entry.evaluate();assert(registered);vm.runInContext(p.proof,context);
 const proof=context.__binaryModuleProof();assert.equal(proof.url,p.origin+p.prefix+'/bytes-view.js');assert.equal(proof.source,'import.meta.url');
 const original=context.__binaryExecutedModuleUrl;for(const bad of [undefined,()=>p.origin+'/plugin-static/binary/bytes-view.js',()=>p.origin+p.prefix+'/other.js',()=>proof.url+'?wrong',()=>proof.url.replace(':1/',':2/')]){context.__binaryExecutedModuleUrl=bad;assert.throws(()=>context.__binaryModuleProof(),/Bytes module provenance:/);}context.__binaryExecutedModuleUrl=original;}
 console.log('exact stamped module graph and refusal cases passed');`;
 assert.match(execFileSync(process.execPath,['--experimental-vm-modules','--input-type=module','-e',script],{input:JSON.stringify(payload),encoding:'utf8',stdio:['pipe','pipe','pipe']}),/passed/);
 const probe=outputs['apps/macos/webkit-gate/probe.js'];assert(probe.indexOf('open.module_proof = globalThis.__binaryModuleProof()')>probe.indexOf('const frameAt ='));assert(probe.indexOf('open.module_proof = globalThis.__binaryModuleProof()')<probe.indexOf('const clicks = []'));
});
test('module provenance remains mandatory with absent or duplicated Resource Timing and explicit postcheck errors',()=>{
 for(const count of [0,2]){const a=fixture('A','x'),m=a.record.result.block_count_diagnostic.semantics.module;m.resources=Array.from({length:count},()=>structuredClone(m.resources[0]));m.resource_count=count;assert.doesNotThrow(()=>validateRecord(a.record,a));}
 for(const change of [a=>{delete a.record.result.open.module_proof;},a=>{a.record.result.block_count_diagnostic.semantics.module.executed_proof.url+='?wrong';},a=>{a.expected_module_path='/plugin-static/binary/bytes-view.js';}]){const a=fixture('A','x');change(a);assert.throws(()=>validateRecord(a.record,a));}
 const a=fixture('A','x');a.record.result.block_count_diagnostic.error='Error: specific observer failure';assert.throws(()=>validateRecord(a.record,a),/Bytes postcheck refused: Error: specific observer failure/);
 const c=campaign();delete c.module_stamp;assert.equal(summarize(c).complete,false);
});
test('installed-wheel overlay changes one exact resource and detects any unrelated file drift',()=>{
 const source=fs.readFileSync(path.join(here,'installed-overlay.mjs'),'utf8'),body=source.slice(source.indexOf("const relative="),source.indexOf("if(process.argv[1]")).replaceAll('export function','function');
 const resource='metabrowser/builtin_plugins/binary/bytes-view.js',raw=fs.readFileSync(path.join(inputs,'src/metabrowser/builtin_plugins/binary/bytes-view.js'),'utf8'),modified=binaryOverlay(raw),store=new Map([['/env/site/'+resource,raw],['/env/site/metabrowser/__init__.py','init'],['/candidate/src/'+resource,raw]]);
 const fake={realpathSync:x=>x,readFileSync:x=>{assert(store.has(x),x);return store.get(x);},writeFileSync:(p,x)=>store.set(p,x),
  readdirSync:dir=>[...new Set([...store.keys()].filter(p=>p.startsWith(dir+'/')).map(p=>p.slice(dir.length+1).split('/')[0]))].map(name=>({name,isDirectory:()=>!store.has(dir+'/'+name),isFile:()=>store.has(dir+'/'+name)}))};
 const ctx={fs:fake,path,assert,Object,overlay:{restoreBytes,sha256:hash,config:{source_sha256:{['src/'+resource]:hash(raw)},product:{wheel_sha256:config.product.wheel_sha256},cli_commit:config.cli_commit}}};vm.runInNewContext(body+';globalThis.install=installOverlay;globalThis.verify=verifyInstalled;',ctx);
 const pristine={location:'/env/site',files:{[resource]:hash(raw),'metabrowser/__init__.py':hash('init')}};
 const receipt=ctx.install(pristine,'/env','/candidate',{['src/'+resource]:modified});assert.equal(receipt.checked_package_files,2);assert.equal(store.get('/env/site/metabrowser/__init__.py'),'init');
 store.set('/env/site/metabrowser/unexpected.js','extra');assert.throws(()=>ctx.verify(pristine,receipt));store.delete('/env/site/metabrowser/unexpected.js');
 store.set('/env/site/metabrowser/__pycache__/compiled.pyc','runtime cache');assert.equal(ctx.verify(pristine,receipt),2);
 store.set('/env/site/metabrowser/__init__.py','changed');assert.throws(()=>ctx.verify(pristine,receipt));
});
test('rendered Bytes inverse reconstructs exact raw bytes across arbitrary line and block boundaries',async()=>{
 const source=fs.readFileSync(path.join(here,'semantics.js'),'utf8'),context={crypto:webcrypto,Uint8Array};vm.runInNewContext(source,context);
 const bytes=Uint8Array.from({length:1024},(_,i)=>i%256),formatter=await import('data:text/javascript;base64,'+fs.readFileSync(path.join(inputs,'src/metabrowser/builtin_plugins/binary/byte-format.js')).toString('base64'));
 const text=Array.from(bytes,x=>formatter.displayForByte(x));const chunks=[text.slice(0,256).join('\n'),text.slice(256).join('')];
 const got=await context.__binaryRenderedPayload(chunks,bytes.length);assert.equal(got.sha256,hash(bytes));assert.equal(got.bytes,bytes.length);
 await assert.rejects(context.__binaryRenderedPayload(['‹GG›'],1));await assert.rejects(context.__binaryRenderedPayload(['a'],2));await assert.rejects(context.__binaryRenderedPayload(['ab'],1));
});
test('new semantic observer proves byte identity, accent coverage and the same logical boundary selections',async()=>{
 const source=fs.readFileSync(path.join(here,'semantics.js'),'utf8');
 for(const accented of [false,true]){const results=[];for(const cap of [128,256]){
  const scrollOwner={scrollTop:0,clientHeight:820},blocks=[];
  for(let b=0;b<1024/cap;b++){
   const block={_nodes:[],_spans:[],closest:()=>null,scrollIntoView(){scrollOwner.scrollTop=1000;},querySelectorAll(){return this._spans;},contains(x){return this._spans.includes(x);}};
   const lines=Array(cap).fill('‹00›abcd');block.textContent=lines.join('\n');
   if(accented)for(let j=0;j<cap;j++){const span={textContent:'‹00›',closest(){return this;}};block._spans.push(span);block._nodes.push({textContent:'‹00›',parentElement:span},{textContent:'abcd'+(j+1<cap?'\n':''),parentElement:block});}
   else block._nodes=[{textContent:block.textContent,parentElement:block}];blocks.push(block);
  }
  let range;const selection={removeAllRanges(){range=null;},addRange(r){range=r;},toString(){return range?.node?.textContent??range?.cloneContents().textContent??'';}};
  const moduleBody=new TextEncoder().encode('exact module'),moduleUrl='http://127.0.0.1:1'+modulePath;
  const context={__binaryModuleProof:()=>({url:moduleUrl}),__binaryFixtureBytes:5120,performance:{getEntriesByType:()=>[{name:moduleUrl,initiatorType:'script',startTime:1,responseEnd:2}]},location:{origin:'http://127.0.0.1:1'},URL,AbortSignal,TextEncoder,Uint8Array,crypto:webcrypto,NodeFilter:{SHOW_TEXT:4},getSelection:()=>selection,fetch:async()=>({status:200,arrayBuffer:async()=>moduleBody.buffer}),
   document:{createTreeWalker:block=>{let i=-1;return{nextNode(){this.currentNode=block._nodes[++i];return !!this.currentNode;}};},createRange:()=>({setStart(node,at){this.left=node;this.from=at;},setEnd(node,at){this.right=node;this.to=at;},cloneContents(){return{textContent:this.left.textContent.slice(this.from)+this.right.textContent.slice(0,this.to)};},selectNodeContents(node){this.node=node;}})}};
  vm.runInNewContext(source,context);const result=await context.__binaryCrossSemantics({querySelector:()=>blocks[0]._spans[0]??null},blocks,blocks.map(b=>b.textContent),scrollOwner,async()=>{});results.push(result);
  assert.equal(result.rendered_payload.sha256,hash(Uint8Array.from({length:5120},(_,i)=>[0,97,98,99,100][i%5])));assert.equal(result.accent.span_count,accented?1024:0);assert(result.boundaries.every(x=>x.valid));assert.equal(result.module.fresh_sha256,hash(moduleBody));
  context.__binaryFixtureBytes++;await assert.rejects(context.__binaryCrossSemantics({querySelector:()=>blocks[0]._spans[0]??null},blocks,blocks.map(b=>b.textContent),scrollOwner,async()=>{}),/incomplete/);
 }
 assert.deepEqual(JSON.parse(JSON.stringify(results[0].accent)),JSON.parse(JSON.stringify(results[1].accent)));assert.deepEqual(JSON.parse(JSON.stringify(results[0].boundaries)),JSON.parse(JSON.stringify(results[1].boundaries)));
 }
});
test('fresh origin getter drift stays diagnostic but document, clock axis and post-timing boundaries remain exact',()=>{
 const good=fixture('A','clock');good.record.result.block_count_diagnostic.clock_end.fresh_time_origin=8;assert.doesNotThrow(()=>validateRecord(good.record,good));
 for(const mutate of [r=>r.open.diagnostic_clock.document_clock.token=randomUUID(),r=>r.open.diagnostic_clock.document_clock.sampled_time_origin=2,r=>r.open.diagnostic_clock.document_clock.same_performance=false,r=>r.open.diagnostic_clock.document_clock.exits.push({event:'pagehide',at_ms:1}),r=>r.open.diagnostic_clock.document_clock.at_ms=179,r=>r.layout_scroll_start.at_ms=1,r=>r.layout_scroll_end.at_ms=3999,r=>r.block_count_diagnostic.clock_end.at_ms=5999,r=>r.block_count_diagnostic.clock_end.visibility='hidden',r=>r.block_count_diagnostic.document_clock.page_url+='?other']){const a=fixture('A','clock');mutate(a.record.result);assert.throws(()=>validateRecord(a.record,a));}
});
test('layout scope cannot import Find receipts or infer original screen success',()=>{
 const a=fixture('A','scope');a.record.result.block_count_diagnostic.find={found:true};assert.throws(()=>validateRecord(a.record,a));
 const c=campaign(),r=summarize(c);assert.equal(r.complete,true);assert.match(r.find_verdict,/unmeasured/);assert.match(r.original_screen,/inconclusive/);assert.match(r.product_decision,/none/);
 const source=fs.readFileSync(path.join(here,'postcheck.js'),'utf8'),runner=fs.readFileSync(path.join(here,'campaign.mjs'),'utf8');assert(!/window\.find|__binaryCountFind/.test(source));assert(!runner.includes('find-probe.js'));
});
test('fresh pair server and document identities, shutdown and exact supplied resource are mandatory',()=>{
 for(const mutate of [c=>c.units[1].session.id=c.units[0].session.id,c=>c.units[0].session.closed=false,c=>c.units[0].session.cleanup_errors.push('denied'),c=>c.units[0].session.served_binary_sha256='0'.repeat(64),c=>c.units[0].arms[0].server_session='wrong',c=>c.units[0].session.origin='http://127.0.0.1:2',c=>c.units[0].arms[1].record.result.block_count_diagnostic.document_clock.token=c.units[0].arms[0].record.result.block_count_diagnostic.document_clock.token,c=>c.cleanup_errors.push('denied')]){const c=campaign();mutate(c);const r=summarize(c);assert.equal(r.complete,false);for(const cell of Object.values(r.engines)){assert.equal(cell.median_final_force_ratio,null);assert.deepEqual(cell.stages,[]);}}
 const units=SCHEDULE.shards[0].units;assert.deepEqual(units.slice(1,3).map(u=>u.arms.join('')),['AB','BA']);for(let pair=1;pair<=6;pair++){const block=units.filter(u=>u.pair===pair);assert.deepEqual(block.map(u=>u.engine),['webkit']);assert.equal(block[0].arms.join(''),pair%2?'AB':'BA');}
});
test('document-start observer keeps a single immutable identity while fresh WebKit getter changes',async()=>{
 const {validateClock}=await import('./clock-contract.mjs');let now=0,origin=1000;const marks=[],events={},doc={visibilityState:'visible',addEventListener:(name,cb)=>{events[name]=cb;}},page='http://127.0.0.1:1/view/binary-accent-8mib.bin';
 const performance={get timeOrigin(){return origin++;},now:()=>++now,mark:name=>marks.push({name,startTime:++now}),getEntriesByName:name=>marks.filter(m=>m.name===name),getEntriesByType:()=>[{name:page,startTime:0,type:'navigate'}]};
 const context={document:doc,performance,location:{href:page},crypto:webcrypto,addEventListener:(name,cb)=>{events[name]=cb;}};vm.runInNewContext(fs.readFileSync(path.join(here,'clock.js'),'utf8'),context);
 const clean=x=>JSON.parse(JSON.stringify(x)),a=clean(context.__binaryLayoutClock.snapshot()),b=clean(context.__binaryLayoutClock.snapshot());assert.notEqual(a.fresh_time_origin,b.fresh_time_origin);validateClock(b,a,page);assert.equal(Object.getOwnPropertyDescriptor(context,'__binaryLayoutClock').writable,false);assert.throws(()=>vm.runInNewContext(fs.readFileSync(path.join(here,'clock.js'),'utf8'),context));events.pagehide();assert.throws(()=>validateClock(clean(context.__binaryLayoutClock.snapshot()),a,page));
});
test('no aggregates can be exported before end, detach, coverage and cleanup proof',async()=>{
 const {interpret}=await import('./analyze.mjs'),c=campaign();c.config_sha256='a';c.schedule_sha256='b';assert.equal(interpret(c,terminal(),'a','b').complete,true);
 for(const mutate of [r=>r.exit_code=2,r=>r.end_code=1,r=>r.detach_code=1,r=>r.display_cleanup_code=1,r=>r.coverage_verified=false,r=>delete r.detach_code]){const final=terminal();mutate(final);assert.throws(()=>interpret(c,final,'a','b'));}
 assert.throws(()=>interpret(c,terminal(),'wrong','b'));const partial=structuredClone(c);partial.units.pop();assert.throws(()=>interpret(partial,terminal(),'a','b'));
 const runner=fs.readFileSync(path.join(here,'campaign.mjs'),'utf8');assert(!runner.includes('summarize('));assert(!runner.includes('median_final_force_ratio'));assert(!runner.includes('diagnostic-summary.json'));
});
test('final interpreter independently requires immutable snapshot and runtime receipts',async()=>{
 const {admitEvidence}=await import('./analyze.mjs'),{assemble}=await import('./assembly.mjs'),approved=JSON.parse(fs.readFileSync(path.join(here,'../native-final/approved-host.json'))),c=campaign();
 c.config_sha256=hash(fs.readFileSync(path.join(here,'config.json')));c.schedule_sha256=hash(fs.readFileSync(path.join(here,'schedule.json')));
 const records={'campaign/campaign.json':c,'host-finalization.json':terminal(),'config.json':config,'schedule.json':SCHEDULE};
 for(const phase of ['start','end']){records[`chrome-pin/${phase}-files.json`]={content:structuredClone(approved.chrome),verification:{strict:true},fileStamps:Array.from({length:6},()=>['1','2','3','4'])};records[`chrome-pin/${phase}-runtime.json`]=structuredClone(approved.runtime);}
 for(const unit of c.units)for(const arm of unit.arms)if(arm.engine==='chrome')records['campaign/'+arm.id+'/chrome-process.json']=structuredClone(arm.chrome_process);
 for(const unit of c.units)for(const arm of unit.arms){
  arm.raw_path=arm.id+'/record.json';arm.precleanup_path=arm.id+'/precleanup-record.json';const script=assemble(arm.arm,modulePath);arm.injected_sha256=hash(script);
  records['campaign/'+arm.precleanup_path]=structuredClone(arm.record);arm.record.footprint={pid:arm.record.web_process_pid,priority:31,total_bytes:100,other_bytes:100};records['campaign/'+arm.raw_path]=structuredClone(arm.record);
  for(const name of ['injected.js','probe-injected.js'])records['campaign/'+arm.id+'/'+name]=script;
 }
 assert.equal(admitEvidence(name=>records[name],name=>Buffer.from(records[name])).complete,true);
 for(const mutate of [r=>delete r['chrome-pin/end-files.json'],r=>r['chrome-pin/end-files.json'].content.cdhash='wrong',r=>r['chrome-pin/end-files.json'].fileStamps[0][0]='2',r=>r['chrome-pin/end-runtime.json'].revision='other',r=>r['chrome-pin/start-files.json'].verification.strict=false,r=>delete r['campaign/warmup-webkit-A/record.json'],r=>r['campaign/warmup-webkit-A/record.json'].case='other',r=>r['campaign/warmup-webkit-A/precleanup-record.json'].case='other',r=>r['campaign/warmup-webkit-A/injected.js']+='wrong',r=>r['campaign/warmup-webkit-A/probe-injected.js']+='wrong']){const bad=structuredClone(records);mutate(bad);assert.throws(()=>admitEvidence(name=>bad[name],name=>Buffer.from(bad[name])));}
});
test('stock scroll work and single-product delta are retained without a generic eager fixture change',()=>{
 const read=p=>fs.readFileSync(path.join(inputs,p)),outputs=overlay.overlays(read),source=read('apps/macos/webkit-gate/probe.js').toString(),modified=outputs['apps/macos/webkit-gate/probe.js'];
 const scroll=s=>s.slice(s.indexOf('  async function scrollWork('),s.indexOf('  /**\n   * Open a view by navigation'));
 assert.equal(scroll(modified),scroll(source));assert.equal(restoreBytes(outputs['src/metabrowser/builtin_plugins/binary/bytes-view.js']),read('src/metabrowser/builtin_plugins/binary/bytes-view.js').toString());
 const start=modified.indexOf('layout_scroll_start:'),stock=modified.indexOf('scroll: await scrollWork(scroller(content)),',start),end=modified.indexOf('layout_scroll_end:',stock),post=modified.indexOf('block_count_diagnostic:',end);assert(start<stock&&stock<end&&end<post);
 assert.deepEqual(Object.keys(config.cases),['binary-accent-8mib']);assert.equal(config.cases['binary-accent-8mib'].sha256,'f3b83168b497dd165e38e6dcc20ed5b67fcbe1220431723d18a3567e5cbd0096');
});
test('hidden then visible between checkpoints remains latched and refuses the entire timed capture',async()=>{
 const {validateClock}=await import('./clock-contract.mjs');let now=0;const events={},marks=[],page='http://127.0.0.1:1/view/binary-accent-8mib.bin',document={visibilityState:'visible',addEventListener:(name,cb)=>{events[name]=cb;}};
 const context={document,performance:{timeOrigin:1,now:()=>++now,mark:name=>marks.push({name,startTime:++now}),getEntriesByName:name=>marks.filter(x=>x.name===name),getEntriesByType:()=>[{name:page,startTime:0,type:'navigate'}]},location:{href:page},crypto:webcrypto,addEventListener:(name,cb)=>{events[name]=cb;}};
 vm.runInNewContext(fs.readFileSync(path.join(here,'clock.js'),'utf8'),context);const clean=x=>JSON.parse(JSON.stringify(x)),before=clean(context.__binaryLayoutClock.snapshot());document.visibilityState='hidden';events.visibilitychange();document.visibilityState='visible';events.visibilitychange();const after=clean(context.__binaryLayoutClock.snapshot());assert.equal(after.visibility,'visible');assert.equal(after.hidden_seen,true);assert.deepEqual(after.visibility_events.map(x=>x.visibility),['hidden','visible']);assert.throws(()=>validateClock(after,before,page));for(let i=0;i<30;i++)events.visibilitychange();const overflow=clean(context.__binaryLayoutClock.snapshot());assert.equal(overflow.visibility_events.length,16);assert(overflow.visibility_overflow>0);assert.throws(()=>validateClock(overflow,before,page));
});
test('CDP version alone, missing measured mapping, or unconfirmed group cleanup cannot admit Chrome',()=>{
 for(const mutate of [r=>delete r.chrome_process,r=>r.chrome_process.browser_pid=99,r=>r.chrome_process.process_group=99,r=>r.chrome_process.files.pop(),r=>r.chrome_process.files[0].canonical_path='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',r=>r.chrome_process.cleanup.independent_group_absent=false,r=>r.chrome_process.cleanup.complete=false,r=>r.chrome_process.capture_started_at_ms=0,r=>r.chrome_process.cleanup.at_ms=0]){const a=fixture('A','chrome','chrome');mutate(a.record);assert.throws(()=>validateRecord(a.record,a));}
});
test('Chrome page capture timing is stock with only post-timing evidence additions',()=>{
 const read=p=>fs.readFileSync(path.join(inputs,p)),outputs=overlay.overlays(read),raw=read('apps/macos/webkit-gate/run.mjs').toString();
 const take=s=>s.slice(s.indexOf('function chromeSample('),s.indexOf('/**\n * Chrome\'s print'));
 const restored=take(outputs['apps/macos/webkit-gate/run.mjs']).replace('async (connection, page, chromeProof)','async (connection, page)').replace('    record.chrome_process = chromeProof;\n','').replace('    fs.writeFileSync(process.env.BINARY_COUNT_RECORD_PATH, JSON.stringify(record)+"\\n", {flag:"wx"});\n','').replace('    fs.writeFileSync(process.env.BINARY_COUNT_RECORD_PATH, JSON.stringify(record)+"\\n");\n','').replace(', jsVersion: version.jsVersion','');assert.equal(restored,take(raw));
});
test('bound append receipts reject missing phases, clocks, wrong chunk and observer mode',()=>{
 for(const mutate of [p=>p.rows.pop(),p=>p.rows[1].parent_id=null,p=>p.rows[1].end_ms=10000,p=>p.rows[0].data.offset=1,p=>p.rows[0].data.limit=2,p=>p.rows[0].data.path='other.bin',p=>p.rows[0].start_ms=60,p=>p.rows[2].data.html_characters++,p=>p.counts.blocksHtml--,p=>p.open_spans=[0],p=>p.overflow=1,p=>p.enabled=false,p=>p.document_clock.token=randomUUID(),p=>p.executing_module_url+='?wrong',p=>p.document_clock.at_ms=4900]){const a=fixture('B','phase');mutate(a.record.result.append_phase_diagnostic);assert.throws(()=>validateRecord(a.record,a));}
 const a=fixture('A','control');a.record.result.append_phase_diagnostic.rows=[{}];assert.throws(()=>validateRecord(a.record,a));
 const c=campaign();c.units[2].arms.find(a=>a.arm==='B').record.result.append_phase_diagnostic.errors=1;const out=summarize(c);assert.equal(out.complete,false);assert.deepEqual(out.append_phase_rows,[]);
});
test('collector disabled control does not sample time; enabled rows are bounded and freeze before postchecks',()=>{
 const script=fs.readFileSync(path.join(here,'append-phases.js'),'utf8');assert(!/getBoundingClientRect|clientWidth|offsetWidth|querySelector|requestAnimationFrame|setTimeout|fetch\(/.test(script));
 for(const enabled of [false,true]){let now=0;const context={__binaryLayoutClock:{origin:1,snapshot:()=>({at_ms:now})},__binaryBlockArm:enabled?'B':'A',__binaryBlockLines:128,__binaryAppendPhaseEnabled:enabled,__binaryExecutedModuleUrl:()=>'/owned',location:{href:'/fixture'},performance:{now:()=>++now}};
  vm.runInNewContext(script,context);const p=context.__binaryAppendPhases,r=p.begin('outer',{n:1});const inner=p.begin('inner',{});p.end(inner,'complete');p.end(r,'complete');const after=now;const receipt=p.finish();p.begin('postcheck',{});assert.equal(now,after);assert.equal(receipt.rows.length,enabled?2:0);assert.equal(enabled?receipt.rows[1].parent_id:null,enabled?0:null);if(!enabled)assert.equal(now,0);assert.throws(()=>p.finish());
 }
 let now=0;const context={__binaryLayoutClock:{origin:1,snapshot:()=>({at_ms:now})},__binaryBlockArm:'B',__binaryBlockLines:128,__binaryAppendPhaseEnabled:true,__binaryExecutedModuleUrl:()=>'/owned',location:{href:'/fixture'},performance:{now:()=>++now}};vm.runInNewContext(script,context);for(let i=0;i<300;i++)context.__binaryAppendPhases.point('point',{});const receipt=context.__binaryAppendPhases.finish();assert.equal(receipt.rows.length,256);assert.equal(receipt.overflow,44);
 const outputs=overlay.overlays(p=>fs.readFileSync(path.join(inputs,p)));const probe=outputs['apps/macos/webkit-gate/probe.js'];assert(probe.indexOf('append_phase_diagnostic:')>probe.indexOf('layout_scroll_end:'));assert(probe.indexOf('append_phase_diagnostic:')<probe.indexOf('block_count_diagnostic:'));
});
test('exact original and instrumented resize paths make identical existing layout reads and rebuild decisions',()=>{
 const raw=fs.readFileSync(path.join(inputs,'src/metabrowser/builtin_plugins/binary/bytes-view.js'),'utf8'),modified=binaryOverlay(raw),logs=[];
 for(const source of [raw,modified]){let reads=0,writes=0,timer,callback,geometry={charsPerLine:80,lineHeightPx:18};const content={set innerHTML(v){writes++;},insertAdjacentHTML(){writes++;}},observed=[];
  const context={state:{bytesLoaded:100},loaded:[new Uint8Array(100)],disposed:false,resizeObserver:null,resizeTimer:null,RESIZE_DEBOUNCE_MS:150,metrics:{charsPerLine:80,lineHeightPx:18},container:{},contentEl:()=>content,measureSurface:()=>{reads++;return geometry;},blocksHtml:()=>'<div>text</div>',syncControls:()=>{},setTimeout:cb=>{timer=cb;return 1;},clearTimeout:()=>{},ResizeObserver:class{constructor(cb){callback=cb;}observe(){}},appendPhases:{begin:(kind,data)=>({kind,data}),end:(row,status)=>observed.push({kind:row.kind,status}),point:(kind,data)=>observed.push({kind,data})}};
  const body=source.slice(source.indexOf('  const renderAllLoaded ='),source.indexOf('  /**\n   * @param {Record<string, unknown>} data'));vm.runInNewContext(body+';watchResize();',context);
  callback([{contentRect:{width:800}}]);timer();assert.equal(writes,0);geometry={charsPerLine:81,lineHeightPx:18};callback([{contentRect:{width:900}}]);timer();assert.equal(writes,1);logs.push({reads,writes});
  if(source===modified){assert(observed.some(x=>x.kind==='rebreak'&&x.status==='geometry_unchanged'));assert(observed.some(x=>x.kind==='rebreak'&&x.status==='rebuilt'));assert.equal(observed.filter(x=>x.kind==='resize.callback').length,2);}
 }
 assert.deepEqual(logs[0],logs[1]);assert.deepEqual(logs[0],{reads:2,writes:1});
});
test('actual rebuild attribution needs the recorded callback, debounce and nested loaded chunks',()=>{
 const a=fixture('B','resize'),p=a.record.result.append_phase_diagnostic,b=8388608,id=p.rows.length;
 const point=(kind,t,data)=>({id:p.rows.length,kind,parent_id:null,start_ms:t,end_ms:t,status:'point',data,result:{}});
 p.rows.push(point('resize.callback',4100,{width:900,last_width:0,disposed:false,loaded_bytes:b,loaded_chunks:4}));p.rows.push(point('resize.scheduled',4100.1,{width:900,loaded_bytes:b}));p.rows.push(point('resize.timer',4251,{disposed:false,loaded_bytes:b}));
 const rid=p.rows.length;p.rows.push({id:rid,kind:'rebreak',parent_id:null,start_ms:4252,end_ms:4260,status:'rebuilt',data:{loaded_bytes:b,loaded_chunks:4,chars_per_line:80,line_height_px:18},result:{chars_per_line:81,line_height_px:18}});
 const all=p.rows.length;p.rows.push({id:all,kind:'renderAllLoaded',parent_id:rid,start_ms:4253,end_ms:4259,status:'complete',data:{loaded_bytes:b,loaded_chunks:4},result:{}});
 for(let i=0;i<4;i++)p.rows.push({id:p.rows.length,kind:'blocksHtml',parent_id:all,start_ms:4253.1+i,end_ms:4253.6+i,status:'complete',data:{bytes:[1,1,2,4][i]*1048576,loaded_bytes:b,loaded_chunks:4,chars_per_line:81,line_height_px:18,accent:true},result:{lines:4096,blocks:32,html_characters:10000}});
 p.counts={};for(const r of p.rows)p.counts[r.kind]=(p.counts[r.kind]??0)+1;assert.doesNotThrow(()=>validateRecord(a.record,a));
 for(const change of [x=>x.rows[id].data.width=0,x=>x.rows[id+2].start_ms=x.rows[id+2].end_ms=4110,x=>x.rows[rid].status='geometry_unchanged',x=>x.rows[all].data.loaded_chunks=3,x=>x.rows.at(-1).result.blocks=33,x=>x.rows.at(-1).data.bytes--,x=>x.rows[rid].data.loaded_bytes--,x=>x.rows[all].data.loaded_bytes--,x=>x.rows.at(-1).data.chars_per_line--]){const wrong=structuredClone(a);change(wrong.record.result.append_phase_diagnostic);assert.throws(()=>validateRecord(wrong.record,wrong));}
});
test('synchronous sibling overlap, absent observer arming and displaced stage counts refuse',()=>{
 const mutations=[p=>p.rows[2].start_ms=84,p=>p.rows[4].start_ms=90,p=>{p.rows=p.rows.filter(r=>r.kind!=='resize.armed');p.rows.forEach((r,i)=>r.id=i);delete p.counts['resize.armed'];},p=>{p.rows[1].result.lines=4224;p.rows[1].result.blocks=33;p.rows[5].result.lines=3968;p.rows[5].result.blocks=31;}];
 for(const mutate of mutations){const a=fixture('B','impossible');mutate(a.record.result.append_phase_diagnostic);assert.throws(()=>validateRecord(a.record,a));}
});
test('a pending resize schedule is consumed once and the original chunk sequence survives rebuilds',()=>{
 const a=fixture('B','timer'),p=a.record.result.append_phase_diagnostic;
 const add=(kind,start_ms,data,status='point',result={})=>{const row={id:p.rows.length,kind,parent_id:null,start_ms,end_ms:start_ms,status,data,result};p.rows.push(row);return row;};
 add('resize.callback',4100,{width:800,last_width:0,disposed:false,loaded_bytes:8388608,loaded_chunks:4});add('resize.scheduled',4101,{width:800,loaded_bytes:8388608});add('resize.timer',4252,{disposed:false,loaded_bytes:8388608});
 const rebreak=add('rebreak',4253,{loaded_bytes:8388608,loaded_chunks:4,chars_per_line:80,line_height_px:18},'geometry_unchanged',{chars_per_line:80,line_height_px:18});rebreak.end_ms=4254;
 const recount=x=>{x.counts={};for(const r of x.rows)x.counts[r.kind]=(x.counts[r.kind]??0)+1;};recount(p);assert.doesNotThrow(()=>validateRecord(a.record,a));
 add('resize.timer',4300,{disposed:false,loaded_bytes:8388608});const duplicate=add('rebreak',4301,{loaded_bytes:8388608,loaded_chunks:4,chars_per_line:80,line_height_px:18},'geometry_unchanged',{chars_per_line:80,line_height_px:18});duplicate.end_ms=4302;recount(p);assert.throws(()=>validateRecord(a.record,a),/reused|scheduled/);
});
test('all stock forceLayout intervals exclude root callbacks and rebuilds but preserve boundary ties',async()=>{
 const {validatePhases}=await import('./phase-contract.mjs');
 function retimeOpening(a){
  const s=a.record.result.open,c=s.diagnostic_clock;
  c.force_start_ms=300;c.layout_ms=350;c.frame_ms=380;c.document_clock.at_ms=381;
  s.dom_to_force_ms=200;s.layout_ms=350;s.frame_ms=380;s.after_response_ms=280;s.loaded_observed_after_ms=381;
  s.module_proof.document_clock.at_ms=382;s.module_proof.checked_at_ms=382;
 }
 function insertRows(a,extra){
  const p=a.record.result.append_phase_diagnostic,old=p.rows.map(r=>({...r,parent:r.parent_id===null?null:p.rows[r.parent_id]}));
  // Preserve object identity to remap parents after inserting new root callbacks.
  const byId=new Map(p.rows.map((r,i)=>[r,old[i]]));for(const r of old)if(r.parent)r.parent=byId.get(r.parent);
  const all=[...old,...extra].sort((a,b)=>a.start_ms-b.start_ms);const ids=new Map(all.map((r,i)=>[r,i]));
  p.rows=all.map((r,id)=>{const {parent,...rest}=r;return {...rest,id,parent_id:parent?ids.get(parent):null};});p.counts={};for(const r of p.rows)p.counts[r.kind]=(p.counts[r.kind]??0)+1;
 }
 const point=(kind,at,data)=>({kind,start_ms:at,end_ms:at,status:'point',data,result:{},parent:null});
 function withCallback(index,at){
  const a=fixture('B',`callback-${index}`);retimeOpening(a);const loaded=caseSpec(a.case).stages[index]*1048576;
  insertRows(a,[point('resize.callback',at,{width:0,last_width:0,disposed:false,loaded_bytes:loaded,loaded_chunks:index+1}),point('resize.ignored',at,{width:0,last_width:0,disposed:false})]);return a;
 }
 function withRebuild(index,begin,end){
  const a=fixture('B',`rebuild-${index}`);retimeOpening(a);const stages=caseSpec(a.case).stages,loaded=stages[index]*1048576;
  const scheduled=index===0?96:index*1000-200,prior=index===0?1048576:stages[index-1]*1048576;
  const timer=point('resize.timer',begin,{disposed:false,loaded_bytes:loaded});
  const rebreak={kind:'rebreak',start_ms:begin,end_ms:end,status:'rebuilt',data:{loaded_bytes:loaded,loaded_chunks:index+1,chars_per_line:80,line_height_px:18},result:{chars_per_line:81,line_height_px:18},parent:null};
  const duration=end-begin,all={kind:'renderAllLoaded',start_ms:begin+duration*.1,end_ms:end-duration*.1,status:'complete',data:{loaded_bytes:loaded,loaded_chunks:index+1},result:{},parent:rebreak};
  const extra=[point('resize.callback',scheduled,{width:900,last_width:0,disposed:false,loaded_bytes:prior,loaded_chunks:index===0?1:index}),point('resize.scheduled',scheduled,{width:900,loaded_bytes:prior}),timer,rebreak,all];
  for(let i=0;i<=index;i++)extra.push({kind:'blocksHtml',start_ms:begin+duration*(.2+.5*i/(index+1)),end_ms:begin+duration*(.2+(.5*i+.4)/(index+1)),status:'complete',data:{bytes:[1,1,2,4][i]*1048576,loaded_bytes:loaded,loaded_chunks:index+1,chars_per_line:81,line_height_px:18,accent:true},result:{lines:4096,blocks:32,html_characters:10000},parent:all});
  for(const r of a.record.result.append_phase_diagnostic.rows)if(r.kind==='blocksHtml'&&r.data.loaded_chunks>index+1)r.data.chars_per_line=81;
  insertRows(a,extra);return a;
 }
 for(let index=0;index<4;index++){
  const force=index===0?300:index*1000+100,layout=force+50;
  for(const at of [force-1,force,layout,layout+1]){const a=withCallback(index,at);assert.doesNotThrow(()=>validateRecord(a.record,a),`point boundary ${index}/${at}`);}
  for(const at of [force+1,layout-1]){const a=withCallback(index,at);assert.throws(()=>validateRecord(a.record,a),/root phase overlaps stock forceLayout/,`point interior ${index}/${at}`);assert.throws(()=>validatePhases(a.record,a),/root phase overlaps stock forceLayout/);}
  for(const [begin,end]of [[force-4,force-1],[force-4,force],[layout,layout+20],[layout+1,layout+21]]){const a=withRebuild(index,begin,end);assert.doesNotThrow(()=>validateRecord(a.record,a),`span boundary ${index}/${begin}`);}
  // The last stage reproduces the reported 3111–3141 rebuild during 3100–3150 forceLayout.
  for(const [begin,end]of [[force+11,force+41],[force-1,force+10],[layout-10,layout+10],[force-1,layout+10]]){const a=withRebuild(index,begin,end);assert.throws(()=>validateRecord(a.record,a),/root phase overlaps stock forceLayout/,`span overlap ${index}/${begin}`);assert.throws(()=>validatePhases(a.record,a),/root phase overlaps stock forceLayout/);}
  const zero=withCallback(index,force);const stage=[zero.record.result.open,...zero.record.result.clicks][index];
  stage.diagnostic_clock.layout_ms=force;stage.diagnostic_clock.frame_ms=force+30;stage.diagnostic_clock.document_clock.at_ms=force+31;
  stage.force_layout_ms=0;stage.layout_ms=force-stage.diagnostic_clock.trigger_ms;stage.frame_ms=stage.layout_ms+30;stage.after_response_ms=force-stage.diagnostic_clock.stock_request.response_end;stage.loaded_observed_after_ms=force+31;
  assert.doesNotThrow(()=>validateRecord(zero.record,zero),'zero-width force interval has no interior');
 }
});
