import assert from 'node:assert/strict';import fs from 'node:fs';import path from 'node:path';import vm from 'node:vm';import {webcrypto,createHash} from 'node:crypto';import {fileURLToPath} from 'node:url';import {test} from 'node:test';
import {EXPERIMENT,config,SCHEDULE,caseSpec,validateRecord,comparePair,summarize,requireHosted} from './contract.mjs';
import overlay from './overlays.cjs';
import {screen,screenCampaigns} from './screen.mjs';
import {binaryOverlay,restoreBytes} from './binary-overlay.cjs';
import {execFileSync} from 'node:child_process';
const here=path.dirname(fileURLToPath(import.meta.url)),root=path.resolve(here,'../../..'),inputs=process.env.BINARY_INPUTS||path.join(root,'inputs');
const hash=b=>createHash('sha256').update(b).digest('hex');
const modulePath='/plugin-static/binary/@'+'a'.repeat(16)+'/bytes-view.js';
function native(slot){const state={driver_pid:10,frontmost_pid:10,frontmost_owned:true,app_active:true,running_app_active:true,key_window:true,main_window:true,visible:true,occlusion_visible:true,regular_activation_policy:true,window_number:5,window_class:'NSWindow'};
 const events=['before_activation','activation_requested','before_navigation','measurement_completed'].map((event,sequence)=>({...state,event,sequence,kind:'marker',notification_pid:null,at_ms:[0,1,1001,9000][sequence]}));return{schema:'native-foreground-receipt/v1',experiment:EXPERIMENT,condition:'confirmed',slot,settle_seconds:1,activation_api:'NSApplication.activate(ignoringOtherApps:true)',activation_requested_at_ms:0,before_navigation:events[2],at_completion:events[3],events,event_overflow:0,refusals:[],clock:'ProcessInfo.systemUptime-relative; not subtracted from page performance.now'};}
function fixture(arm,id,engine='webkit',caseName='binary-32mib'){
 const spec=caseSpec(caseName),cap=arm==='A'?128:256,blocks=arm==='A'?128:64,canonical=spec.bytes+1000000,literal=canonical-blocks+1;
 const find=accented=>({accented,accent_spans:accented?2:0,api:'window.find',available:true,found:true,error:null,initial:{initially_offscreen:true,at_ms:1,target:{top:900},host:{bottom:820}},checkpoints:['immediate','frame-1','frame-2','frame-4'].map((checkpoint,i)=>({checkpoint,at_ms:i+2,selected:true,revealed:true,selection:{top:100,bottom:120},host:{top:0,bottom:820}}))});
 const moduleUrl='http://127.0.0.1:1'+modulePath;
 const d={schema:'binary-block-count-dom/v1',arm,lines_per_block:cap,post_timing:true,page_time_origin:1,page_url:`http://127.0.0.1:1/view/${caseName}.bin`,blocks,line_counts:Array(blocks).fill(cap),lines:16384,literal_dom_characters:literal,canonical_characters:canonical,canonical_utf8_bytes:canonical,canonical_sha256:'a'.repeat(64),nodes:{elements:blocks,text_nodes:blocks,text_characters:literal},scroll_height:300000,errors:[],
 geometry:[0,Math.floor(blocks/2),blocks-1].map(index=>({index,lines:cap,line_height:18,height:cap*18,text_height:cap*18-3,expected_height:cap*18,size_error_px:0,selected:true,content_visibility:'auto',contain:'none'})),find:find(false),accent_find:find(true),
 semantics:{schema:'binary-cross-semantics/v1',rendered_payload:{bytes:spec.bytes,sha256:spec.sha256},accent:{span_count:spec.accent_dropped?0:100,characters:spec.accent_dropped?0:400,range_count:spec.accent_dropped?0:100,coverage_sha256:'b'.repeat(64),tokens_valid:true,selection:spec.accent_dropped?null:{text:'‹00›',selected:true}},
 boundaries:[256,512,768].map(line=>({line,tail_chars:2,expected:'abcd',range_text:'abcd',selected_text:'ab\ncd',valid:true})),
 module:{url:moduleUrl,resource_count:1,resources:[{url:moduleUrl,start_ms:1,response_end_ms:2,initiator_type:'script'}],fresh_status:200,fresh_bytes:20000,fresh_sha256:config.binary_overlay_sha256,after_stock_timing:true}}};
 const counts=spec.stages.map((_x,i)=>i===spec.stages.length-1?blocks:Math.floor((i+1)*blocks/spec.stages.length)),stages=counts.map((loaded,i)=>({dom_ms:100,layout_ms:150,frame_ms:180,after_response_ms:80,dom_to_force_ms:0,force_layout_ms:50,loaded,added:i?loaded-counts[i-1]:undefined,diagnostic_readout:`Showing ${spec.stages[i].toFixed(1)} MB of ${(spec.bytes/1048576).toFixed(1)} MB.`}));
 d.chunk_resources=stages.map((s,i)=>{const trigger=i*1000,offset=i===0?0:spec.stages[i-1]*1048576,limit=(spec.stages[i]-(i===0?0:spec.stages[i-1]))*1048576;
  s.response_to_dom_ms=30;s[i===0?'response_end_ms':'response_ms']=70;
  s.diagnostic_clock={page_time_origin:d.page_time_origin,page_url:d.page_url,trigger_ms:trigger,dom_ms:trigger+100,force_start_ms:trigger+100,layout_ms:trigger+150,frame_ms:trigger+180,stock_request:{start:trigger+10,response_end:trigger+70}};
  return{url:`http://127.0.0.1:1/api/plugin/binary/chunk?path=${caseName}.bin&offset=${offset}&limit=${limit}`,initiator_type:'fetch',start_ms:trigger+10,response_start_ms:trigger+20,response_end_ms:trigger+70};
 });
 const proof={schema:'executing-bytes-module/v1',url:moduleUrl,expected_path:modulePath,source:'import.meta.url',page_time_origin:1,checked_at_ms:200};
 stages[0].module_proof=proof;d.semantics.module.executed_proof={...proof,checked_at_ms:100000};
 return{id,arm,engine,case:caseName,expected_module_path:modulePath,status:'captured',error:null,cleanup_errors:[],admission_errors:[],record:{case:'binary',foreground_experiment:engine==='webkit'?native(id):undefined,engine:engine==='webkit'?{name:'WKWebView',macos:'26.7.2',webkit_bundle_version:config.expected.webkit,occlusion_detection_disabled:true}:{name:'Chrome',...config.expected.chrome},web_process_pid:11,environment:{visibility:'visible',visibility_at_end:'visible',viewport:{width:1200,height:820},device_pixel_ratio:1},result:{open:stages[0],clicks:stages.slice(1),readout:`Showing ${(spec.bytes/1048576).toFixed(1)} MB of ${(spec.bytes/1048576).toFixed(1)} MB.`,accent_dropped:spec.accent_dropped,blocks,scroll:{scroll_height:300000,client_height:820,samples:[0.5,1,0.25,0.75,0].map(to=>({to,work_ms:20}))},block_count_diagnostic:d}}};
}
function campaign(caseName='binary-32mib'){return{module_stamp:{schema:'binary-module-stamp/v1',stamp:'a'.repeat(16),resource_path:modulePath,sha256:config.binary_overlay_sha256,derivation:'installed StampedTree + plugin_asset_prefix'},case:caseName,shard_id:caseName,run_id:'123',run_attempt:'1',workflow_sha:'d'.repeat(40),repository:'jlevy/metabrowser',workflow_ref:`jlevy/metabrowser/.github/workflows/cli-0170-native-binary-cross-engine.yml@refs/heads/${config.branch}`,corpora:{[caseName+'.bin']:{bytes:caseSpec(caseName).bytes,sha256:caseSpec(caseName).sha256}},integrity_ok:true,final_corpus_verified:true,final_chrome_verified:true,installed_overlay:{wheel_sha256:config.product.wheel_sha256,overlay_sha256:config.binary_overlay_sha256,all_other_package_files_unchanged:true},finished:'done',units:SCHEDULE.shards.find(x=>x.id===caseName).units.map(u=>({...u,arms:u.arms.map(arm=>fixture(arm,`${u.id}-${arm}`,u.engine,caseName))}))};}
function finalForce(arm,value){const s=arm.record.result.clicks.at(-1);s.force_layout_ms=value;s.layout_ms=s.dom_ms+value;s.frame_ms=s.layout_ms+30;s.after_response_ms=s.layout_ms-s.response_ms;s.diagnostic_clock.layout_ms=s.diagnostic_clock.trigger_ms+s.layout_ms;s.diagnostic_clock.frame_ms=s.diagnostic_clock.trigger_ms+s.frame_ms;}
test('84 fixed captures keep six pairs separate for every engine and fixture',()=>{
 assert.equal(SCHEDULE.shards.length,3);assert.equal(SCHEDULE.shards.reduce((n,s)=>n+s.units.reduce((m,u)=>m+u.arms.length,0),0),84);
 for(const shard of SCHEDULE.shards){const c=campaign(shard.id),result=summarize(c);assert.equal(result.complete,true);assert.equal(result.retained_pairs.length,12);
  for(const engine of ['chrome','webkit']){const measured=shard.units.filter(x=>!x.warmup&&x.engine===engine);assert.equal(measured.length,6);assert.equal(measured.filter(x=>x.arms.join('')==='AB').length,3);assert.equal(result.engines[engine].median_final_force_ratio,1);assert.equal(result.engines[engine].stages.length,caseSpec(shard.id).stages.length);}
 }
});
test('archive trio cannot pool different runs, attempts, heads or missing hosted identities',()=>{
 const make=()=>Object.keys(config.cases).map(campaign);assert.equal(screenCampaigns(make()).status,'does_not_support_fix');
 for(const[key,value]of [['run_id','124'],['run_attempt','2'],['workflow_sha','e'.repeat(40)],['run_id',undefined],['run_attempt',1],['repository','other/repo'],['workflow_ref','other']]){
  const campaigns=make();campaigns[1][key]=value;assert.throws(()=>screenCampaigns(campaigns));
 }
 const mixed=make();mixed[1].run_attempt='2';const result=screen(mixed.map(summarize));assert.equal(result.status,'inconclusive');assert.equal(result.summaries,undefined);
});
test('required warmup semantics and all slots survive partial failure without aggregate acceptance',()=>{
 for(const change of [c=>c.units.pop(),c=>{c.units[3].arms[0].status='refused';},c=>{c.integrity_ok=false;},c=>{c.final_chrome_verified=false;},c=>{c.installed_overlay.overlay_sha256='0'.repeat(64);},c=>{c.units[0].arms[1].record.result.block_count_diagnostic.canonical_sha256='b'.repeat(64);}]){
  const c=campaign();change(c);const result=summarize(c);assert.equal(result.complete,false);for(const e of Object.values(result.engines)){assert.equal(e.median_final_force_ratio,null);assert.deepEqual(e.stages,[]);}
 }
 const c=campaign();finalForce(c.units[0].arms[1],5000);assert.equal(summarize(c).engines.webkit.median_final_force_ratio,1);
});
test('native or Chrome identity, fixture stages, accent, Find and fresh module mismatches refuse',()=>{
 for(const change of [a=>{a.record.foreground_experiment.events=[];},a=>{a.record.engine.webkit_bundle_version='other';},a=>{a.record.result.clicks.pop();},a=>{a.record.result.accent_dropped=false;},a=>{a.record.result.clicks[1].diagnostic_readout='wrong';},a=>{a.record.result.block_count_diagnostic.accent_find.accent_spans=0;},a=>{a.record.result.block_count_diagnostic.semantics.module.fresh_sha256='0'.repeat(64);},a=>{a.record.result.block_count_diagnostic.semantics.boundaries[0].selected_text='wrong';}]){const a=fixture('A','x');change(a);assert.throws(()=>validateRecord(a.record,a));}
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
  (r,d)=>{d.chunk_resources[0].url=d.chunk_resources[0].url.replace('binary-32mib.bin','binary-8mib.bin');},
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
 const c=campaign();for(const u of c.units)for(const a of u.arms)finalForce(a,0);const r=summarize(c);assert.equal(r.complete,true);assert.equal(r.engines.chrome.median_final_force_ratio,null);assert.throws(()=>requireHosted({},'darwin'));
});
test('exact production formatter preserves all line and accent HTML under both grouping sizes',async()=>{
 const read=p=>fs.readFileSync(path.join(inputs,p)),outputs=overlay.overlays(read),p='src/metabrowser/builtin_plugins/binary/bytes-view.js';
 assert.equal(restoreBytes(outputs[p]),read(p).toString());assert.equal(hash(outputs[p]),config.binary_overlay_sha256);
 assert.throws(()=>overlay.overlays(p=>Buffer.concat([read(p),Buffer.from(' ')])));
 const formatter=await import('data:text/javascript;base64,'+read('src/metabrowser/builtin_plugins/binary/byte-format.js').toString('base64'));
 const body=outputs[p].slice(outputs[p].indexOf('  const blocksHtml = (bytes) => {'),outputs[p].indexOf('  /** Every Load more control'));
 const build=(cap,accent)=>vm.runInNewContext(body+';blocksHtml;',{LINES_PER_BLOCK:cap,formatByteLines:formatter.formatByteLines,metrics:{charsPerLine:80,lineHeightPx:18},accentEnabled:accent,mb:{escapeHtml:s=>s.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')}});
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
 for(const cap of [128,256]){let registered=false;const context=vm.createContext({URL,location:{origin:p.origin},performance:{timeOrigin:1,now:()=>200},__binaryBlockLines:cap,__binaryExpectedModulePath:p.prefix+'/bytes-view.js',window:{metabrowser:{registerView:(kind,view,x)=>{assert.equal(kind,'binary');assert.equal(view,'bytes');assert.equal(typeof x.render,'function');registered=true;}}}});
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
 const resource='metabrowser/builtin_plugins/binary/bytes-view.js',raw='const LINES_PER_BLOCK = 128;',modified=binaryOverlay(raw),store=new Map([['/env/site/'+resource,raw],['/env/site/metabrowser/__init__.py','init'],['/candidate/src/'+resource,raw]]);
 const fake={realpathSync:x=>x,readFileSync:x=>{assert(store.has(x),x);return store.get(x);},writeFileSync:(p,x)=>store.set(p,x),
  readdirSync:dir=>[...new Set([...store.keys()].filter(p=>p.startsWith(dir+'/')).map(p=>p.slice(dir.length+1).split('/')[0]))].map(name=>({name,isDirectory:()=>!store.has(dir+'/'+name),isFile:()=>store.has(dir+'/'+name)}))};
 const ctx={fs:fake,path,assert,Object,overlay:{restoreBytes,sha256:hash,config:{source_sha256:{['src/'+resource]:hash(raw)},product:{wheel_sha256:config.product.wheel_sha256},cli_commit:config.cli_commit}}};vm.runInNewContext(body+';globalThis.install=installOverlay;globalThis.verify=verifyInstalled;',ctx);
 const pristine={location:'/env/site',files:{[resource]:hash(raw),'metabrowser/__init__.py':hash('init')}};
 const receipt=ctx.install(pristine,'/env','/candidate',{['src/'+resource]:modified});assert.equal(receipt.checked_package_files,2);assert.equal(store.get('/env/site/metabrowser/__init__.py'),'init');
 store.set('/env/site/metabrowser/unexpected.js','extra');assert.throws(()=>ctx.verify(pristine,receipt));store.delete('/env/site/metabrowser/unexpected.js');
 store.set('/env/site/metabrowser/__pycache__/compiled.pyc','runtime cache');assert.equal(ctx.verify(pristine,receipt),2);
 store.set('/env/site/metabrowser/__init__.py','changed');assert.throws(()=>ctx.verify(pristine,receipt));
});
test('locked descriptive screen requires replication and honors both regression floors',()=>{
 const inputs=()=>Object.keys(config.cases).map(name=>{const c=campaign(name);for(const u of c.units)for(const a of u.arms)if(a.arm==='B')finalForce(a,30);return summarize(c);});
 assert.equal(screen(inputs()).status,'supports_preparing_focused_fix');
 const partial=inputs();partial[0].complete=false;assert.equal(screen(partial).status,'inconclusive');
 const noBenefit=Object.keys(config.cases).map(name=>summarize(campaign(name)));assert.equal(screen(noBenefit).status,'does_not_support_fix');
 for(const [ratio,improved,supported]of [[0.80,5,true],[0.800001,6,false],[0.79,4,false]]){
  const summaries=inputs(),wk=summaries[0].engines.webkit;wk.median_final_force_ratio=ratio;wk.stages.at(-1).metrics.force_layout_ms.improved_pairs=improved;
  assert.equal(screen(summaries).status,supported?'supports_preparing_focused_fix':'does_not_support_fix');
 }
 for(const metric of ['frame_ms','response_to_dom_ms'])for(const [delta,baseline,worse,flagged]of [[2,10,6,false],[10,100,6,false],[3,100,6,false],[3,10,3,false],[3,10,4,true]]){
  const summaries=inputs(),m=summaries[1].engines.chrome.stages[0].metrics[metric];assert(m);Object.assign(m,{A:baseline,B:baseline+delta,median_paired_difference:delta,worsened_pairs:worse});
  assert.equal(screen(summaries).status,flagged?'review_required':'supports_preparing_focused_fix');
 }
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
test('plain and accent-split Find probes execute the bounded reveal receipts',async()=>{
 const source=fs.readFileSync(path.join(here,'find-probe.js'),'utf8');
 for(const cap of [128,256])for(const accented of [false,true]){
  let selected='',host=null,range=null,time=0,found=false;
  const selection={rangeCount:0,removeAllRanges(){this.rangeCount=0;selected='';},addRange(r){this.rangeCount=1;range=r;},toString:()=>selected,getRangeAt:()=>range};
  const element=()=>({children:[],style:{},scrollTop:0,append(e){this.children.push(e);},remove(){},get firstElementChild(){return this.children[0];},get lastElementChild(){return this.children.at(-1);},get firstChild(){return{textContent:this.textContent};},set innerHTML(value){this.html=value;this.textContent=value.replace(/<[^>]*>/g,'');},querySelectorAll(){return this.children.some(x=>x.html)?[{},{}]:[];},getBoundingClientRect(){return this===host?{top:40,bottom:780}:{top:found?100:10000,bottom:found?120:12000};}});
  const context={performance:{now:()=>++time},requestAnimationFrame:cb=>setTimeout(cb,0),setTimeout,clearTimeout,getSelection:()=>selection,
   document:{createElement:element,body:{append(e){host=e;found=false;}},createRange:()=>({setStart(){},collapse(){},getBoundingClientRect:()=>({top:100,bottom:120})})},window:{find(needle){selected=needle;found=true;host.scrollTop=10000;return true;}}};
  vm.runInNewContext(source,context);const result=await context.__binaryCountFind(cap,accented);assert.equal(result.accent_spans,accented?2:0);assert.equal(result.found,true);assert.equal(result.initial.initially_offscreen,true);assert.equal(result.checkpoints.length,4);assert(result.checkpoints.every(p=>p.selected&&p.revealed));
 }
});
