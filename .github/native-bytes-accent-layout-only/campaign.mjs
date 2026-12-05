import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {captureRefusal,stopRemaining} from './refusals.mjs';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {execFileSync,spawn} from 'node:child_process';
import {pathToFileURL} from 'node:url';
import {setTimeout as delay} from 'node:timers/promises';
import overlayModule from './overlays.cjs';
import {requireHosted,validateRecord,validatePairSemantics,inspectCampaign} from './contract.mjs';
import {verifyInstalled} from './installed-overlay.mjs';
const {config,sha256}=overlayModule;
requireHosted();
const [candidate,output,driverArgument,caseName]=process.argv.slice(2);assert(candidate&&output&&driverArgument&&config.cases[caseName]&&process.argv.length===6);
const root=fs.realpathSync(candidate),out=path.resolve(output),driver=fs.realpathSync(driverArgument),metab=fs.realpathSync(process.env.FINAL_METAB);
assert(!fs.existsSync(out),'never resume an observation directory');fs.mkdirSync(out,{recursive:true});
const write=(name,value)=>fs.writeFileSync(path.join(out,name),JSON.stringify(value,null,2)+'\n');
const allSchedule=JSON.parse(fs.readFileSync(new URL('./schedule.json',import.meta.url))),schedule=allSchedule.shards.find(s=>s.id===caseName).units;
const pristine=JSON.parse(fs.readFileSync(path.join(process.env.NATIVE_FINAL,'evidence/installed-wheel.json')));
const installedOverlay=JSON.parse(fs.readFileSync(path.join(process.env.NATIVE_FINAL,'evidence/installed-overlay.json')));
const moduleStamp=JSON.parse(fs.readFileSync(path.join(process.env.NATIVE_FINAL,'evidence/module-stamp.json')));
assert.equal(moduleStamp.schema,'binary-module-stamp/v1');assert.equal(moduleStamp.sha256,config.binary_overlay_sha256);
assert.match(moduleStamp.stamp,/^[a-f0-9]{16}$/);assert.equal(moduleStamp.resource_path,`/plugin-static/binary/@${moduleStamp.stamp}/bytes-view.js`);
const approved=JSON.parse(fs.readFileSync(new URL('../native-final/approved-host.json',import.meta.url)));
const chromeEvidence=path.join(process.env.RUNNER_TEMP,'native-chrome-pin/evidence');
function chromeProof(phase){const files=JSON.parse(fs.readFileSync(path.join(chromeEvidence,phase+'-files.json'))),runtime=JSON.parse(fs.readFileSync(path.join(chromeEvidence,phase+'-runtime.json')));assert.deepEqual(files.content,approved.chrome);assert.equal(files.verification.strict,true);assert.deepEqual(runtime,approved.runtime);}
const servedFile=caseName+'.bin';
const campaign={schema:1,experiment:config.experiment,diagnostic_only:true,base:config.base,cli_commit:config.cli_commit,
 started:new Date().toISOString(),finished:null,integrity_ok:true,stop_reason:null,cleanup_errors:[],case:caseName,shard_id:caseName,installed_overlay:installedOverlay,module_stamp:moduleStamp,
 run_id:process.env.GITHUB_RUN_ID,run_attempt:process.env.GITHUB_RUN_ATTEMPT,
 workflow_sha:process.env.GITHUB_SHA,repository:process.env.GITHUB_REPOSITORY,workflow_ref:process.env.GITHUB_WORKFLOW_REF,
 config_sha256:sha256(fs.readFileSync(new URL('./config.json',import.meta.url))),schedule_sha256:sha256(fs.readFileSync(new URL('./schedule.json',import.meta.url))),
 units:schedule.map(u=>({...u,arms:u.arms.map((arm,i)=>({id:`${u.id}-${arm}`,arm,engine:u.engine,case:caseName,expected_module_path:moduleStamp.resource_path,slot:i+1,status:'not-run',error:null,cleanup_errors:[],admission_errors:[],record:null}))}))};
const checkpoint=()=>{write('campaign.next.json',campaign);fs.renameSync(path.join(out,'campaign.next.json'),path.join(out,'campaign.json'));};checkpoint();
const command=(file,args)=>execFileSync(file,args,{encoding:'utf8',timeout:120000}).trim();
let cleanup,restore,deadline;
try{
 assert.equal(command('git',['-C',root,'rev-parse','HEAD']),config.base);
 const capture=await import(pathToFileURL(path.join(root,'apps/macos/webkit-gate/run.mjs')).href);
 const processes=await import(pathToFileURL(path.join(root,'apps/macos/webkit-gate/processes.mjs')).href);
 cleanup=new processes.Cleanup();restore=processes.cleanUpBeforeExit(cleanup);
 deadline=setTimeout(()=>process.kill(process.pid,'SIGTERM'),50*60*1000);
 const overlay=JSON.parse(fs.readFileSync(path.join(root,'bytes-accent-layout-overlay.json')));
 const expected={...config.source_sha256,...overlay.output};
 const checkSources=()=>{verifyInstalled(pristine,installedOverlay);for(const[p,h]of Object.entries(expected))assert.equal(sha256(fs.readFileSync(path.join(root,p))),h,p);assert.equal(sha256(fs.readFileSync(driver)),campaign.host_identity.driver_sha256);assert.deepEqual(command('git',['-C',root,'diff','--name-only']).split('\n').sort(),Object.keys(overlay.output).filter(p=>p!=='apps/macos/webkit-gate/driver/ForegroundExperiment.swift').sort(),'only frozen common overlays may change tracked candidate files');};
 chromeProof('start');assert.equal(fs.realpathSync(process.env.CHROME_BIN),path.join(fs.realpathSync(process.env.RUNNER_TEMP),'native-chrome-pin/mount/Google Chrome.app/Contents/MacOS/Google Chrome'));
 const facts=await capture.machineFacts(metab);
 for(const key of ['macos','webkit'])assert.equal(facts[key],config.expected[key],key);
 assert.equal(facts.commit,config.base.slice(0,12));assert.equal(process.version,config.expected.node);
 const uv=command('uv',['--version']),python=command('uv',['run','--offline','--no-project','--python',path.join(process.env.NATIVE_FINAL,'wheel-env/bin/python'),'python','--version']);
 assert.match(uv,/^uv 0\.11\.26(?:\s|$)/);assert.equal(python,config.expected.python);
 campaign.host_identity={...facts,node:process.version,uv,python,architecture:process.arch,kernel:os.release(),memory:os.totalmem(),driver_sha256:sha256(fs.readFileSync(driver)),xcode:command('xcodebuild',['-version'])};
 assert.equal(campaign.host_identity.xcode,'Xcode 26.6\nBuild version 17F113');
 checkSources();campaign.overlays=overlay;
 assert.equal(fs.statSync('/dev/console').uid,process.getuid());command('launchctl',['print',`gui/${process.getuid()}`]);
 const corpus=path.join(out,'corpus'),scratch=path.join(out,'scratch');fs.mkdirSync(scratch);
 const corpora=await capture.writeCorpora(corpus);campaign.corpora=corpora.files;
 assert.equal(corpora.files[servedFile].bytes,config.cases[caseName].bytes);
 const binaryDigest=corpora.files[servedFile].sha256;assert.equal(binaryDigest,config.cases[caseName].sha256);
 campaign.corpus_recipe=config.corpus_recipe;checkpoint();
 const awake=spawn('/usr/bin/caffeinate',['-d','-i','-u','-w',String(process.pid)],{stdio:'ignore'});cleanup.add(()=>processes.terminate(awake));
 // One bounded admission after corpus/build. Never retry a measured slot.
 let quiet=0;for(let i=0;i<97;i++){const load=os.loadavg();fs.appendFileSync(path.join(out,'load-admission.jsonl'),JSON.stringify({at:new Date().toISOString(),load,maximum:os.cpus().length})+'\n');quiet=load[0]<=os.cpus().length?quiet+1:0;if(quiet>=7)break;if(i===96)throw Error('bounded quiet admission refused');await delay(10000);}
 const probe=fs.readFileSync(path.join(root,'apps/macos/webkit-gate/probe.js'),'utf8'),postcheck=['clock.js','module-proof.js','semantics.js','postcheck.js'].map(name=>fs.readFileSync(new URL('./'+name,import.meta.url),'utf8')).join('\n');
 for(const unit of campaign.units){
  const serverCleanup=new processes.Cleanup(),releaseServer=cleanup.add(()=>serverCleanup.run());
  unit.session={id:randomUUID(),pid:null,origin:null,closed:false,cleanup_errors:[],served_binary_sha256:null};checkpoint();
  try{
  const pairScratch=path.join(scratch,unit.id);fs.mkdirSync(pairScratch);
  const server=await processes.startMetab(metab,corpus,pairScratch,{cleanup:serverCleanup});unit.session.pid=server.child.pid;unit.session.origin=server.origin;checkpoint();
  const response=await fetch(server.origin+moduleStamp.resource_path,{signal:AbortSignal.timeout(10000),redirect:'error'});assert.equal(response.status,200);
  unit.session.served_binary_sha256=sha256(Buffer.from(await response.arrayBuffer()));assert.equal(unit.session.served_binary_sha256,expected['src/metabrowser/builtin_plugins/binary/bytes-view.js']);
  for(const arm of unit.arms){arm.server_session=unit.session.id;
  checkSources();assert.equal(sha256(fs.readFileSync(path.join(corpus,servedFile))),binaryDigest);
  arm.screen_locked=await capture.screenLocked();assert.equal(arm.screen_locked,false,'screen locked');
  const dir=path.join(out,arm.id);fs.mkdirSync(dir);arm.raw_path=`${arm.id}/record.json`;arm.precleanup_path=`${arm.id}/precleanup-record.json`;
  process.env.BINARY_COUNT_RECORD_PATH=path.join(out,arm.precleanup_path);process.env.MB_NATIVE_FOREGROUND_CONDITION='confirmed';process.env.MB_NATIVE_FOREGROUND_SLOT=arm.id;
  const script=`globalThis.__binaryExpectedModulePath=${JSON.stringify(moduleStamp.resource_path)};globalThis.__binaryFixtureBytes=${config.cases[caseName].bytes};globalThis.__binaryBlockLines=${arm.arm==='A'?128:256};globalThis.__binaryBlockArm=${JSON.stringify(arm.arm)};\nglobalThis.__webkitGateConfig=${JSON.stringify({...capture.CASES[caseName].config,timeoutMs:120000})};\n${postcheck}\n${probe}`;
  fs.writeFileSync(path.join(dir,'injected.js'),script);arm.injected_sha256=sha256(script);arm.load_average=capture.loadAverage();arm.started=new Date().toISOString();checkpoint();
  const owned=new processes.Cleanup(),release=cleanup.add(()=>owned.run()),started=Date.now();
  try{arm.record=arm.engine==='webkit'?await capture.webkitSample(driver,capture.CASES[caseName].url({metab:server.origin}),script,dir,owned):await capture.chromeSample(capture.CASES[caseName].url({metab:server.origin}),script,dir,owned);write(arm.raw_path,arm.record);arm.metrics=capture.CASES[caseName].metrics(arm.record);arm.status='captured';}
  catch(error){const refusal=captureRefusal(error);arm.error=refusal.error;arm.failure_kind=refusal.kind;arm.infrastructure_refusal=refusal.fatal;arm.status='refused';if(!arm.record&&fs.existsSync(path.join(out,arm.precleanup_path))){try{arm.record=JSON.parse(fs.readFileSync(path.join(out,arm.precleanup_path)));}catch(parseError){arm.partial_read_error=String(parseError);}}}
  finally{arm.wall_ms=Date.now()-started;arm.cleanup_errors=(await owned.run()).map(String);release();delete process.env.BINARY_COUNT_RECORD_PATH;delete process.env.MB_NATIVE_FOREGROUND_SLOT;checkpoint();}
  if(fs.existsSync(path.join(dir,'chrome-process.json')))arm.chrome_process=JSON.parse(fs.readFileSync(path.join(dir,'chrome-process.json')));
  checkpoint();
  if(arm.infrastructure_refusal)throw Error(arm.failure_kind+': '+arm.id);
  if(arm.cleanup_errors.length)throw Error(`owned cleanup failed: ${arm.id}`);
  if(arm.record){try{validateRecord(arm.record,arm);}catch(error){arm.admission_errors.push(String(error.message));}}
  // Runtime identity or exposed foreground loss is an isolation refusal: no
  // later slot from this contaminated host is silently admitted.
  if(arm.engine==='webkit'&&arm.record?.engine&&arm.record.engine.webkit_bundle_version!==config.expected.webkit)throw Error('WebKit identity changed');
  if(arm.admission_errors.length){checkpoint();throw Error(`${arm.id}: ${arm.admission_errors.join('; ')}`);}
  if(arm===unit.arms.at(-1)){
   if(unit.warmup&&unit.arms.some(a=>a.status!=='captured'||a.error))throw Error('warmup incomplete; measured slots remain unattempted');
   if(unit.arms.every(a=>a.record))validatePairSemantics(unit.arms.find(a=>a.arm==='A'),unit.arms.find(a=>a.arm==='B'));
  }
  checkpoint();
  }
  }catch(error){unit.error=String(error.stack||error);throw error;}finally{unit.session.cleanup_errors=(await serverCleanup.run()).map(String);unit.session.closed=unit.session.cleanup_errors.length===0;releaseServer();checkpoint();if(unit.session.cleanup_errors.length&&!unit.error)throw Error('pair server cleanup failed');}
 }
 for(const[file,entry]of Object.entries(corpora.files))assert.equal(sha256(fs.readFileSync(path.join(corpus,file))),entry.sha256,'final corpus digest');
 checkSources();campaign.final_corpus_verified=true;
 command('bash',[path.resolve(new URL('../native-chrome-pin/pin.sh',import.meta.url).pathname),'end']);chromeProof('end');campaign.final_chrome_verified=true;
}catch(error){stopRemaining(campaign,error);process.exitCode=2;}
finally{
 if(deadline)clearTimeout(deadline);campaign.cleanup_errors=((await cleanup?.run())??[]).map(String);if(campaign.cleanup_errors.length){campaign.integrity_ok=false;process.exitCode=2;}
 campaign.finished=new Date().toISOString();checkpoint();restore?.();
 const inspection=inspectCampaign(campaign),captureComplete=inspection.errors.length===0&&inspection.pairs.length===12;
 write('capture-status.json',{status:captureComplete?'capture_complete_pending_finalization':'incomplete_or_refused',complete:false,terminal_finalization_pending:true,errors:inspection.errors,attempted_slots:campaign.units.flatMap(u=>u.arms).filter(a=>a.status!=='not-run').length});if(!captureComplete)process.exitCode=2;
 console.log(JSON.stringify({status:captureComplete?'capture_complete_pending_finalization':'incomplete_or_refused',terminal_finalization_pending:true}));
}
