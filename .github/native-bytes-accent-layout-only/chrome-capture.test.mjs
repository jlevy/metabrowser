import assert from 'node:assert/strict';
import fs from 'node:fs';
import {EventEmitter} from 'node:events';
import {test} from 'node:test';
import {observeChrome,validateChromeProof,validateChromeReceipt,closeGroup,withOwnedChrome} from './chrome-capture.mjs';
import {captureRefusal,stopRemaining} from './refusals.mjs';
const approved=JSON.parse(fs.readFileSync(new URL('../native-final/approved-host.json',import.meta.url))),bundle='/hosted/native-chrome-pin/mount/Google Chrome.app',exe=bundle+'/Contents/MacOS/Google Chrome',wanted=approved.runtime.loaded.map(p=>bundle+'/'+p);
const snapshot=()=>({content:structuredClone(approved.chrome),verification:{strict:true},fileStamps:Array.from({length:6},()=>['1','2','3','4'])});
function harness(){
 const events=[],saved=new Map();let clock=0;
 const state={pid:42,pgid:'42',lsof:['p42',...wanted.map(p=>'n'+p),'n/unrelated/private/file'].join('\n'),version:structuredClone(approved.runtime),snapshot:snapshot(),alive:false};
 const files={realpathSync:p=>p,lstatSync:()=>({dev:1n,ino:2n,ctimeNs:3n,size:4n}),mkdtempSync:()=>'/capture/profile',existsSync:()=>true,readFileSync:p=>p.endsWith('start-files.json')?JSON.stringify(state.snapshot):'12345\n/devtools/browser/1234-abcd\n',writeFileSync:(p,s)=>{saved.set(p,JSON.parse(s));events.push('receipt');},rmSync:()=>events.push('profile-remove')};
 const run=(command)=>command==='/bin/ps'?state.pgid:state.lsof;
 class Connection{async open(){events.push('CDP-open');}async send(method){events.push(method);if(method==='Browser.getVersion')return state.version;if(method==='SystemInfo.getProcessInfo')return{processInfo:[{type:'browser',id:state.pid}]};if(method==='Target.getTargets')return{targetInfos:[{type:'page',targetId:'page',url:'about:blank'}]};if(method==='Target.attachToTarget')return{sessionId:'session'};return{};}adopt(){return{send:async method=>events.push(method)};}close(){events.push('transport-close');}}
 const child=new EventEmitter();Object.assign(child,{pid:42,exitCode:null,signalCode:null});
 const identity={stopGroup:async pid=>{assert.equal(pid,42);events.push('stop-group');},signalGroup:(pid,signal)=>{assert.equal(pid,42);assert.equal(signal,0);events.push('independent-probe');return state.alive;}};
 const cleanup={add:fn=>{state.cleanup=fn;return()=>events.push('release');}};
 const deps={fs:files,spawn:(_exe,_args,options)=>{assert.equal(_exe,exe);assert.equal(options.detached,true);events.push('spawn-detached');return child;},run,identity,now:()=>++clock,sleep:async()=>{},env:{GITHUB_ACTIONS:'true',RUNNER_ENVIRONMENT:'github-hosted',RUNNER_OS:'macOS',RUNNER_TEMP:'/hosted',GITHUB_WORKSPACE:'/workspace'}};
 return{state,events,saved,files,run,identity,Connection,options:{scratch:'/capture',cleanup,executable:exe,flags:['stock-flag'],width:1200,height:820,Connection,use:async(_c,_p,proof)=>{events.push('capture');assert.equal(saved.get('/capture/chrome-process.json').verified_before_capture,true);return{chrome_process:proof};}},deps};
}
test('measured PID, PGID, exact code mappings and stamps bind the actual pre-navigation process',async()=>{
 const h=harness(),proof=await observeChrome(new h.Connection(),42,exe,bundle,h.state.snapshot,h.files,h.run,()=>1);validateChromeProof(proof,h.state.snapshot,bundle);assert.equal(proof.browser_pid,42);assert.equal(proof.files.length,2);assert(!JSON.stringify(proof).includes('private'));
 for(const change of [h=>h.state.pid=43,h=>h.state.pgid='43',h=>h.state.lsof+='\np43',h=>h.state.lsof+='\nn/other/Google Chrome',h=>h.state.lsof=h.state.lsof.replace(wanted[1],'/other/Google Chrome Framework'),h=>h.files.realpathSync=p=>p===exe?p:'/outside/Google Chrome Framework',h=>h.state.snapshot.fileStamps[3][1]='99',h=>h.state.version.revision='wrong']){const h=harness();change(h);await assert.rejects(()=>observeChrome(new h.Connection(),42,exe,bundle,h.state.snapshot,h.files,h.run,()=>1));}
});
test('capture starts only after proof and returns only after independent owned-group disappearance',async()=>{
 const h=harness(),result=await withOwnedChrome(h.options,h.deps);validateChromeReceipt(result.chrome_process);assert(h.events.indexOf('SystemInfo.getProcessInfo')<h.events.indexOf('Target.attachToTarget'));assert(h.events.indexOf('SystemInfo.getProcessInfo')<h.events.indexOf('capture'));assert(h.events.indexOf('capture')<h.events.indexOf('stop-group'));assert(h.events.indexOf('stop-group')<h.events.indexOf('independent-probe'));assert(h.events.indexOf('independent-probe')<h.events.indexOf('profile-remove'));assert(h.events.indexOf('profile-remove')<h.events.indexOf('release'));assert.equal(h.saved.get('/capture/chrome-process.json').completed,true);
});
test('identity refusal never invokes capture and still retains the owned cleanup result',async()=>{
 const h=harness();h.state.pid=43;await assert.rejects(()=>withOwnedChrome(h.options,h.deps),e=>e.infrastructure_kind==='chrome_identity_or_startup');assert(!h.events.includes('capture'));for(const event of h.events)assert(!event.startsWith('Page.')&&!event.startsWith('Emulation.')&&event!=='Target.attachToTarget'&&event!=='Browser.close','unverified peer mutation: '+event);assert(h.events.includes('transport-close'));assert(h.events.includes('independent-probe'));assert.equal(h.saved.get('/capture/chrome-process.json').cleanup.complete,true);
});
test('failed or denied group disappearance does not remove the profile or admit the record',async()=>{
 for(const mode of ['still-present','stop-denied']){const h=harness();if(mode==='still-present')h.state.alive=true;else h.identity.stopGroup=async()=>{throw Object.assign(Error('EPERM'),{code:'EPERM'});};await assert.rejects(()=>withOwnedChrome(h.options,h.deps),e=>e.infrastructure_kind==='chrome_cleanup');assert(!h.events.includes('profile-remove'));assert.equal(h.saved.get('/capture/chrome-process.json').cleanup.complete,false);}
 let removed=false;await assert.rejects(()=>closeGroup(42,{stopGroup:async()=>{},signalGroup:()=>true},()=>{removed=true;}));assert.equal(removed,false);
});
test('primary capture error survives cleanup failure and blocks every remaining slot',async()=>{
 const h=harness(),primary=Error('primary capture unavailable');h.options.use=async()=>{throw primary;};h.state.alive=true;await assert.rejects(()=>withOwnedChrome(h.options,h.deps),e=>e===primary&&e.infrastructure_kind==='chrome_cleanup'&&Boolean(e.cleanup_error));
 for(const error of [Object.assign(Error('bad identity'),{infrastructure_kind:'chrome_identity_or_startup'}),primary,Error('native capture ended without receipt')]){const refusal=captureRefusal(error);assert.equal(refusal.fatal,true);const active={status:'refused',error:refusal.error},later={status:'not-run'};const c={integrity_ok:true,units:[{arms:[active,later]}]};stopRemaining(c,error);assert.equal(c.integrity_ok,false);assert.equal(c.units[0].arms[0],active);assert.equal(later.status,'not-run');assert.match(later.not_run_reason,/stopped_after/);}
});
