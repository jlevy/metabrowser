import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {spawn,execFileSync} from 'node:child_process';
import {pathToFileURL} from 'node:url';
import {setTimeout as sleep} from 'node:timers/promises';
const approved=JSON.parse(fs.readFileSync(new URL('../native-final/approved-host.json',import.meta.url)));
const fail=(kind,error)=>Object.assign(error instanceof Error?error:new Error(String(error)),{infrastructure_kind:kind});
const stamp=(file,files)=>{const {dev,ino,ctimeNs,size}=files.lstatSync(file,{bigint:true});return[dev,ino,ctimeNs,size].map(String);};
function baseProof(proof,expectedBundle){
 assert.equal(proof.schema,'native-layout-chrome-process/v1');assert.equal(proof.detached,true);assert(Number.isSafeInteger(proof.launched_pid)&&proof.launched_pid>1);
 assert.equal(proof.browser_pid,proof.launched_pid);assert.equal(proof.process_group,proof.launched_pid);assert.equal(proof.lsof_pid,proof.launched_pid);
 assert.equal(proof.executable,expectedBundle+'/Contents/MacOS/Google Chrome');assert.equal(proof.method,'lsof -a -p OWNED_PID -d txt -Fn');
 assert.deepEqual(proof.runtime,approved.runtime);
 assert.equal(proof.files.length,2);const names=approved.runtime.loaded.map(name=>expectedBundle+'/'+name);
 assert.deepEqual(proof.files.map(f=>f.observed_path),names);assert.deepEqual(proof.files.map(f=>f.canonical_path),names);
 for(const file of proof.files){assert.equal(file.stamp.length,4);for(const value of file.stamp)assert.match(value,/^[0-9]+$/);assert(BigInt(file.stamp[0])>0n&&BigInt(file.stamp[1])>0n&&BigInt(file.stamp[3])>0n);}
 assert.equal(proof.verified_before_capture,true);assert(Number.isFinite(proof.verified_at_ms)&&proof.verified_at_ms>=0);
}
export function validateChromeProof(proof,snapshot,expectedBundle){
 baseProof(proof,expectedBundle);assert.deepEqual(snapshot.content,approved.chrome);assert.equal(snapshot.verification.strict,true);
 for(const [i,index]of [1,3].entries())assert.deepEqual(proof.files[i].stamp,snapshot.fileStamps[index],'measured code differs from immutable snapshot file identity');
}
export function validateChromeReceipt(proof){
 assert.equal(typeof proof?.executable,'string');assert.equal(path.posix.normalize(proof.executable),proof.executable);
 assert(proof.executable.startsWith('/')&&proof.executable.endsWith('/native-chrome-pin/mount/Google Chrome.app/Contents/MacOS/Google Chrome'));
 const bundle=proof.executable.slice(0,-'/Contents/MacOS/Google Chrome'.length);baseProof(proof,bundle);
 assert.equal(proof.completed,true);assert.equal(proof.failure,undefined);
 for(const name of ['capture_started_at_ms','capture_finished_at_ms'])assert(Number.isFinite(proof[name])&&proof[name]>=0);
 assert(proof.verified_at_ms<=proof.capture_started_at_ms&&proof.capture_started_at_ms<=proof.capture_finished_at_ms);
 for(const name of ['complete','stop_group_completed','independent_group_absent','profile_removed'])assert.equal(proof.cleanup[name],true);
 assert.equal(proof.cleanup.pid,proof.launched_pid);assert(Number.isFinite(proof.cleanup.at_ms)&&proof.cleanup.at_ms>=proof.capture_finished_at_ms);return bundle;
}
export async function observeChrome(connection,pid,executable,bundle,snapshot,files=fs,run=(cmd,args)=>execFileSync(cmd,args,{encoding:'utf8',timeout:5000,maxBuffer:4*1024*1024}),now=()=>performance.now()){
 assert.equal(files.realpathSync(executable),executable);assert.equal(executable,bundle+'/Contents/MacOS/Google Chrome');
 const version=await connection.send('Browser.getVersion',{},undefined,5000),{processInfo}=await connection.send('SystemInfo.getProcessInfo',{},undefined,5000);
 const browsers=processInfo.filter(p=>p.type==='browser');assert.equal(browsers.length,1);assert.equal(browsers[0].id,pid);
 const processGroup=Number(run('/bin/ps',['-o','pgid=','-p',String(pid)]).trim());assert.equal(processGroup,pid);
 const lines=run('/usr/sbin/lsof',['-a','-p',String(pid),'-d','txt','-Fn']).trim().split('\n');assert.deepEqual(lines.filter(l=>l.startsWith('p')),['p'+pid]);
 const wanted=approved.runtime.loaded.map(name=>bundle+'/'+name),mapped=lines.filter(l=>l.startsWith('n')).map(l=>l.slice(1));
 const positive=mapped.filter(name=>wanted.some(w=>path.basename(w)===path.basename(name)));assert.deepEqual(positive.slice().sort(),wanted.slice().sort(),'missing, ambiguous or outside measured code');
 const proof={schema:'native-layout-chrome-process/v1',detached:true,launched_pid:pid,browser_pid:browsers[0].id,process_group:processGroup,lsof_pid:pid,executable,method:'lsof -a -p OWNED_PID -d txt -Fn',runtime:{product:version.product,revision:version.revision,jsVersion:version.jsVersion,loaded:approved.runtime.loaded},files:wanted.map(file=>({observed_path:positive.find(p=>p===file),canonical_path:files.realpathSync(file),stamp:stamp(file,files)})),verified_before_capture:true,verified_at_ms:now(),cleanup:null};
 validateChromeProof(proof,snapshot,bundle);return proof;
}
export async function closeGroup(pid,{stopGroup,signalGroup},removeProfile){
 if(Number.isSafeInteger(pid)&&pid>1){await stopGroup(pid);assert.equal(signalGroup(pid,0),false,'owned process group still observable after stop');}
 await removeProfile();return{complete:true,stop_group_completed:true,independent_group_absent:true,profile_removed:true,pid:pid??null};
}
export async function withOwnedChrome(options,overrides={}){
 const {scratch,cleanup,executable,flags,width,height,Connection,use}=options;
 const files=overrides.fs??fs,launch=overrides.spawn??spawn,wait=overrides.sleep??sleep,now=overrides.now??(()=>performance.now()),env=overrides.env??process.env;
 assert.equal(env.GITHUB_ACTIONS,'true');assert.equal(env.RUNNER_ENVIRONMENT,'github-hosted');assert.equal(env.RUNNER_OS,'macOS');
 const bundle=files.realpathSync(path.join(env.RUNNER_TEMP,'native-chrome-pin/mount/Google Chrome.app'));
 const snapshot=JSON.parse(files.readFileSync(path.join(env.RUNNER_TEMP,'native-chrome-pin/evidence/start-files.json')));
 assert.deepEqual(snapshot.content,approved.chrome);assert.equal(snapshot.verification.strict,true);assert(Array.isArray(snapshot.fileStamps)&&snapshot.fileStamps.length===6);assert.equal(executable,bundle+'/Contents/MacOS/Google Chrome');assert.equal(files.realpathSync(executable),executable);
 const identity=overrides.identity??await import(pathToFileURL(path.join(env.GITHUB_WORKSPACE,'.github/native-chrome-pin/identity.mjs')).href);
 const profile=files.mkdtempSync(path.join(scratch,'chrome-profile-')),receiptPath=path.join(scratch,'chrome-process.json');
 let connection,child,spawnError,primary,result,ownerVerified=false,proof={schema:'native-layout-chrome-process/v1',completed:false,phase:'spawn'},closing;
 const persist=()=>files.writeFileSync(receiptPath,JSON.stringify(proof,null,2)+'\n');
 const close=()=>closing??=(async()=>{
  try{try{if(ownerVerified)await connection?.send('Browser.close',{},undefined,10000);}catch{}try{connection?.close();}catch{}proof.cleanup=await closeGroup(child?.pid,identity,()=>files.rmSync(profile,{recursive:true,force:true}));proof.cleanup.at_ms=now();persist();}
  catch(error){proof.cleanup={complete:false,pid:child?.pid??null,error:String(error.message)};try{persist();}catch{}throw fail('chrome_cleanup',error);}
 })();
 const release=cleanup.add(close);
 try{
  child=launch(executable,[...flags,`--user-data-dir=${profile}`,'--remote-debugging-port=0','about:blank'],{detached:true,stdio:'ignore'});child.on('error',error=>{spawnError=error;});proof.launched_pid=child.pid;persist();
  const portFile=path.join(profile,'DevToolsActivePort');for(let elapsed=0;!files.existsSync(portFile);elapsed+=100){if(spawnError)throw spawnError;assert(elapsed<30000&&child.exitCode===null&&child.signalCode===null,'Chrome DevTools startup unavailable');await wait(100);}
  await wait(100);
  const [port,socketPath]=files.readFileSync(portFile,'utf8').trim().split('\n');assert.match(port,/^[0-9]+$/);assert.match(socketPath,/^\/devtools\/browser\/[0-9a-f-]+$/);
  connection=new Connection(`ws://127.0.0.1:${port}${socketPath}`);let openTimer;try{await Promise.race([connection.open(),new Promise((_resolve,reject)=>{openTimer=setTimeout(()=>reject(Error('bounded DevTools connection timeout')),10000);})]);}finally{clearTimeout(openTimer);}
  proof=await observeChrome(connection,child.pid,executable,bundle,snapshot,files,overrides.run,now);proof.phase='verified_before_capture';persist();ownerVerified=true;
  const {targetInfos}=await connection.send('Target.getTargets',{},undefined,5000),pages=targetInfos.filter(p=>p.type==='page');assert.equal(pages.length,1);assert.equal(pages[0].url,'about:blank');
  const {sessionId}=await connection.send('Target.attachToTarget',{targetId:pages[0].targetId,flatten:true},undefined,5000),page=connection.adopt(sessionId,pages[0].targetId);
  await page.send('Page.enable');await page.send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:0,mobile:false});await page.send('Emulation.setFocusEmulationEnabled',{enabled:true});await page.send('Page.bringToFront');
  proof.capture_started_at_ms=now();persist();
  try{result=await use(connection,page,proof);}catch(error){primary=error;}finally{proof.capture_finished_at_ms=now();try{persist();}catch(error){if(primary){primary.infrastructure_kind='chrome_receipt_retention';primary.retention_error=String(error.message);}else primary=fail('chrome_receipt_retention',error);}}
 }catch(error){primary=fail('chrome_identity_or_startup',error);proof.failure={kind:primary.infrastructure_kind,message:String(primary.message)};try{persist();}catch{}}
 finally{try{await close();release();}catch(error){if(primary){primary.infrastructure_kind='chrome_cleanup';primary.cleanup_error=String(error.message);}else primary=error;}proof.completed=!primary;try{persist();}catch(error){primary=fail('chrome_receipt_retention',primary??error);}}
 if(primary)throw primary;return result;
}
