import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {execFileSync,spawn} from 'node:child_process';
import {pathToFileURL} from 'node:url';
import {setTimeout as delay} from 'node:timers/promises';
import overlayModule from './overlays.cjs';
import {CASE,requireHosted,validateRecord,summarize} from './contract.mjs';
const {config,sha256}=overlayModule;
requireHosted();
const [candidate,output,driverArgument]=process.argv.slice(2);assert(candidate&&output&&driverArgument&&process.argv.length===5);
const root=fs.realpathSync(candidate),out=path.resolve(output),driver=fs.realpathSync(driverArgument),metab=path.join(root,'.venv/bin/metab');
assert(!fs.existsSync(out),'never resume an observation directory');fs.mkdirSync(out,{recursive:true});
const write=(name,value)=>fs.writeFileSync(path.join(out,name),JSON.stringify(value,null,2)+'\n');
const schedule=JSON.parse(fs.readFileSync(new URL('./schedule.json',import.meta.url)));
const campaign={schema:1,experiment:config.experiment,diagnostic_only:true,base:config.base,cli_commit:config.cli_commit,
 started:new Date().toISOString(),finished:null,integrity_ok:true,stop_reason:null,cleanup_errors:[],
 run_id:process.env.GITHUB_RUN_ID,run_attempt:process.env.GITHUB_RUN_ATTEMPT,
 config_sha256:sha256(fs.readFileSync(new URL('./config.json',import.meta.url))),schedule_sha256:sha256(fs.readFileSync(new URL('./schedule.json',import.meta.url))),
 units:schedule.map(u=>({...u,arms:u.arms.map((arm,i)=>({id:`${u.id}-${arm}`,arm,slot:i+1,status:'not-run',error:null,cleanup_errors:[],admission_errors:[],record:null}))}))};
const checkpoint=()=>{write('campaign.next.json',campaign);fs.renameSync(path.join(out,'campaign.next.json'),path.join(out,'campaign.json'));};checkpoint();
const command=(file,args)=>execFileSync(file,args,{encoding:'utf8',timeout:120000}).trim();
let cleanup,restore,deadline;
try{
 assert.equal(command('git',['-C',root,'rev-parse','HEAD']),config.base);
 const capture=await import(pathToFileURL(path.join(root,'apps/macos/webkit-gate/run.mjs')).href);
 const processes=await import(pathToFileURL(path.join(root,'apps/macos/webkit-gate/processes.mjs')).href);
 cleanup=new processes.Cleanup();restore=processes.cleanUpBeforeExit(cleanup);
 deadline=setTimeout(()=>process.kill(process.pid,'SIGTERM'),25*60*1000);
 const overlay=JSON.parse(fs.readFileSync(path.join(root,'binary-block-count-overlay.json')));
 const expected={...config.source_sha256,...overlay.output};
 const checkSources=()=>{for(const[p,h]of Object.entries(expected))assert.equal(sha256(fs.readFileSync(path.join(root,p))),h,p);assert.equal(sha256(fs.readFileSync(driver)),campaign.host_identity.driver_sha256);assert.deepEqual(command('git',['-C',root,'diff','--name-only']).split('\n').sort(),Object.keys(overlay.output).filter(p=>p!=='apps/macos/webkit-gate/driver/ForegroundExperiment.swift').sort(),'only frozen common overlays may change tracked candidate files');};
 const facts=await capture.machineFacts(metab);
 for(const key of ['macos','webkit'])assert.equal(facts[key],config.expected[key],key);
 assert.equal(facts.commit,config.base.slice(0,12));assert.equal(process.version,config.expected.node);
 const uv=command('uv',['--version']),python=command('uv',['run','--frozen','--no-sync','--project',root,'python','--version']);
 assert.match(uv,/^uv 0\.11\.26(?:\s|$)/);assert.equal(python,config.expected.python);
 campaign.host_identity={...facts,node:process.version,uv,python,architecture:process.arch,kernel:os.release(),memory:os.totalmem(),driver_sha256:sha256(fs.readFileSync(driver)),xcode:command('xcodebuild',['-version'])};
 assert.equal(campaign.host_identity.xcode,'Xcode 26.6\nBuild version 17F113');
 checkSources();campaign.overlays=overlay;
 assert.equal(fs.statSync('/dev/console').uid,process.getuid());command('launchctl',['print',`gui/${process.getuid()}`]);
 const corpus=path.join(out,'corpus'),scratch=path.join(out,'scratch');fs.mkdirSync(scratch);
 const corpora=await capture.writeCorpora(corpus);campaign.corpora=corpora.files;
 assert.equal(corpora.files['binary-32mib.bin'].bytes,config.corpus_recipe.bytes);
 const binaryDigest=corpora.files['binary-32mib.bin'].sha256;assert.match(binaryDigest,/^[a-f0-9]{64}$/);
 campaign.corpus_recipe=config.corpus_recipe;checkpoint();
 const server=await processes.startMetab(metab,corpus,scratch,{cleanup});
 const response=await fetch(server.origin+'/plugin-static/binary/bytes-view.js',{signal:AbortSignal.timeout(10000)});assert.equal(response.status,200);
 campaign.served_binary_sha256=sha256(Buffer.from(await response.arrayBuffer()));assert.equal(campaign.served_binary_sha256,expected['src/metabrowser/builtin_plugins/binary/bytes-view.js']);
 const awake=spawn('/usr/bin/caffeinate',['-d','-i','-u','-w',String(process.pid)],{stdio:'ignore'});cleanup.add(()=>processes.terminate(awake));
 // One bounded admission after corpus/build. Never retry a measured slot.
 let quiet=0;for(let i=0;i<97;i++){const load=os.loadavg();fs.appendFileSync(path.join(out,'load-admission.jsonl'),JSON.stringify({at:new Date().toISOString(),load,maximum:os.cpus().length})+'\n');quiet=load[0]<=os.cpus().length?quiet+1:0;if(quiet>=7)break;if(i===96)throw Error('bounded quiet admission refused');await delay(10000);}
 const probe=fs.readFileSync(path.join(root,'apps/macos/webkit-gate/probe.js'),'utf8'),postcheck=fs.readFileSync(new URL('./postcheck.js',import.meta.url),'utf8');
 for(const unit of campaign.units)for(const arm of unit.arms){
  checkSources();assert.equal(sha256(fs.readFileSync(path.join(corpus,'binary-32mib.bin'))),binaryDigest);
  arm.screen_locked=await capture.screenLocked();assert.equal(arm.screen_locked,false,'screen locked');
  const dir=path.join(out,arm.id);fs.mkdirSync(dir);arm.raw_path=`${arm.id}/record.json`;arm.precleanup_path=`${arm.id}/precleanup-record.json`;
  process.env.BINARY_COUNT_RECORD_PATH=path.join(out,arm.precleanup_path);process.env.MB_NATIVE_FOREGROUND_CONDITION='confirmed';process.env.MB_NATIVE_FOREGROUND_SLOT=arm.id;
  const script=`globalThis.__binaryBlockLines=${arm.arm==='A'?128:256};globalThis.__binaryBlockArm=${JSON.stringify(arm.arm)};\nglobalThis.__webkitGateConfig=${JSON.stringify({...capture.CASES[CASE].config,timeoutMs:120000})};\n${postcheck}\n${probe}`;
  fs.writeFileSync(path.join(dir,'injected.js'),script);arm.injected_sha256=sha256(script);arm.load_average=capture.loadAverage();arm.started=new Date().toISOString();checkpoint();
  const owned=new processes.Cleanup(),release=cleanup.add(()=>owned.run()),started=Date.now();
  try{arm.record=await capture.webkitSample(driver,capture.CASES[CASE].url({metab:server.origin}),script,dir,owned);write(arm.raw_path,arm.record);arm.metrics=capture.CASES[CASE].metrics(arm.record);arm.status='captured';}
  catch(error){arm.error=String(error.stack||error);arm.status='refused';if(!arm.record&&fs.existsSync(path.join(out,arm.precleanup_path))){try{arm.record=JSON.parse(fs.readFileSync(path.join(out,arm.precleanup_path)));}catch(parseError){arm.partial_read_error=String(parseError);}}}
  finally{arm.wall_ms=Date.now()-started;arm.cleanup_errors=(await owned.run()).map(String);release();delete process.env.BINARY_COUNT_RECORD_PATH;delete process.env.MB_NATIVE_FOREGROUND_SLOT;checkpoint();}
  if(arm.cleanup_errors.length)throw Error(`owned cleanup failed: ${arm.id}`);
  if(arm.record){try{validateRecord(arm.record,arm);}catch(error){arm.admission_errors.push(String(error.message));}}
  // Runtime identity or exposed foreground loss is an isolation refusal: no
  // later slot from this contaminated host is silently admitted.
  if(arm.record?.engine&&arm.record.engine.webkit_bundle_version!==config.expected.webkit)throw Error('WebKit identity changed');
  if(arm.admission_errors.length){checkpoint();throw Error(`${arm.id}: ${arm.admission_errors.join('; ')}`);}
  checkpoint();
 }
 for(const[file,entry]of Object.entries(corpora.files))assert.equal(sha256(fs.readFileSync(path.join(corpus,file))),entry.sha256,'final corpus digest');
 checkSources();campaign.final_corpus_verified=true;
}catch(error){campaign.integrity_ok=false;campaign.stop_reason=String(error.stack||error);process.exitCode=2;}
finally{
 if(deadline)clearTimeout(deadline);campaign.cleanup_errors=((await cleanup?.run())??[]).map(String);if(campaign.cleanup_errors.length){campaign.integrity_ok=false;process.exitCode=2;}
 campaign.finished=new Date().toISOString();checkpoint();restore?.();
 const summary=summarize(campaign);write('diagnostic-summary.json',summary);if(!summary.complete)process.exitCode=2;
 console.log(JSON.stringify({status:summary.status,retained_pairs:summary.retained_pairs.length,median_final_force_ratio:summary.median_final_force_ratio}));
}
