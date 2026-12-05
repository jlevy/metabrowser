import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import http from 'node:http';
import {createHash} from 'node:crypto';
import {spawn,execFileSync} from 'node:child_process';
import {setTimeout as delay} from 'node:timers/promises';
import {Connection} from '../../explorations/performance-loop/pr-cdp.mjs';
import {stopGroup} from '../native-chrome-pin/identity.mjs';
import {CASE,validateRecord,validateCDPPage,authorizeScope,projectCDP,fixtureRequest} from './validate.mjs';
const here=path.dirname(new URL(import.meta.url).pathname),[driver,out]=process.argv.slice(2);
assert.equal(process.platform,'darwin');assert.equal(process.arch,'arm64');
for(const [k,v]of Object.entries({GITHUB_ACTIONS:'true',RUNNER_ENVIRONMENT:'github-hosted',RUNNER_OS:'macOS',CI:'true'}))assert.equal(process.env[k],v);
assert(!process.env.GH_TOKEN&&!process.env.GITHUB_TOKEN);assert(driver&&out);fs.mkdirSync(out,{recursive:true});
const approved=JSON.parse(fs.readFileSync(path.join(here,'approved-host.json')));
const bundle=fs.realpathSync(path.join(process.env.RUNNER_TEMP,'native-chrome-pin/mount/Google Chrome.app'));
const executable=fs.realpathSync(process.env.CHROME_BIN);assert.equal(executable,path.join(bundle,'Contents/MacOS/Google Chrome'));
const hash=x=>createHash('sha256').update(x).digest('hex'),write=(name,x)=>fs.writeFileSync(path.join(out,name),JSON.stringify(x,null,2)+'\n');
const names=['fixture.html','passive-reveal.js','fixture.js','clock-payload.txt'],files=Object.fromEntries(names.map(n=>[n,fs.readFileSync(path.join(here,n))]));
const requests=[],summary={schema:'chrome-find-ax-discovery-summary/v1',diagnostic_only:true,run_id:process.env.GITHUB_RUN_ID,run_attempt:process.env.GITHUB_RUN_ATTEMPT,workflow_sha:process.env.GITHUB_SHA,status:'incomplete'};
const record={schema:'chrome-find-ax-discovery-page/v1',diagnostic_only:true,api:'read-only AX discovery after one native Cmd-F',case_id:CASE,completed:false,error:null,executable,navigation:[]};
let chrome,helper,connection,server,profile,chromeError,terminating=false,stage='setup';
const chromeLog={bytes:0,hash:createHash('sha256')};
const flush=()=>{write('chrome-record.json',record);write('server-requests.json',requests);write('summary.json',summary);write('chrome-stderr-metadata.json',{bytes:chromeLog.bytes,sha256:chromeLog.hash.copy().digest('hex'),raw_retained:false});};
const persist=()=>{flush();};
async function inspect(args,onReady){
 return await new Promise((resolve,reject)=>{
  helper=spawn(driver,args,{env:process.env,stdio:['pipe','pipe','pipe']});let stdout='',failure,ready=false,authorizing=false,stderrBytes=0;const stderrHash=createHash('sha256');
  const fail=error=>{failure=Error('AX scope or helper refusal');helper?.stdin.end();helper?.kill('SIGKILL');};
  const timer=setTimeout(()=>{failure=Error('AX discovery timeout');helper?.kill('SIGKILL');},30000);
  helper.stdout.on('data',b=>{
   stdout+=b;if(stdout.length>1500000){fail();return;}
   if(!ready&&stdout.includes('\n')){
    const index=stdout.indexOf('\n'),line=stdout.slice(0,index);
    if(line==='AX_SCOPE_READY'){
     ready=true;stdout=stdout.slice(index+1);authorizing=true;
     void onReady(message=>new Promise((ok,no)=>{if(!helper?.stdin.writable){no(Error('helper stdin unavailable'));return;}helper.stdin.end(JSON.stringify(message)+'\n',error=>error?no(error):ok());})).then(()=>{authorizing=false;},fail);
    }
   }
  });
  helper.stderr.on('data',b=>{stderrBytes+=b.length;stderrHash.update(b);});helper.on('error',fail);helper.stdin.on('error',fail);
  helper.on('close',(code,signal)=>{
   clearTimeout(timer);helper=null;write('native-ax-stream-metadata.json',{stderr_bytes:stderrBytes,stderr_sha256:stderrHash.digest('hex'),stdout_bytes:Buffer.byteLength(stdout),stdout_sha256:hash(stdout),scope_ready:ready,raw_retained:false});write('native-ax-exit.json',{code,signal,error:failure?'AX helper or scope refusal':null});
   if(failure||code!==0||authorizing){reject(failure??Error('AX discovery process failed'));return;}
   try{const result=JSON.parse(stdout);assert.deepEqual(result,JSON.parse(fs.readFileSync(path.join(out,'native-ax.json'))));resolve(result);}catch{reject(Error('AX receipt decode failed'));}
  });
 });
}
async function cleanup(){
 helper?.kill('SIGKILL');connection?.close();
 if(chrome?.pid)await stopGroup(chrome.pid);
 if(server){server.closeAllConnections();await new Promise(resolve=>server.close(resolve));}
 if(profile)fs.rmSync(profile,{recursive:true,force:true});
}
async function interrupt(signal,code){
 if(terminating)return;terminating=true;record.error=signal;summary.status='interrupted';summary.error=signal;flush();
 try{await cleanup();write('cleanup.json',{complete:true,interrupted:true});}catch{write('cleanup.json',{complete:false,interrupted:true,error:'cleanup_failed'});summary.status='cleanup_failed';summary.cleanup_error='cleanup_failed';flush();}process.exit(code);
}
process.once('SIGTERM',()=>void interrupt('SIGTERM',143));process.once('SIGINT',()=>void interrupt('SIGINT',130));
const guard=setTimeout(()=>void interrupt('bounded pilot deadline',124),100000);
try{
 server=http.createServer((req,res)=>{
  const request=fixtureRequest(req.method,req.url),{allowed}=request,name=request.name??'refused';
  const bytes=allowed?files[name]:Buffer.from('not found'),status=allowed?200:404;
  if(requests.length>=40){res.writeHead(429);res.end();return;}
  requests.push({url:request.url,method:req.method==='GET'?'GET':'other',status,bytes:bytes.length,sha256:hash(bytes)});
  res.writeHead(status,{'content-type':name.endsWith('.js')?'application/javascript; charset=utf-8':name.endsWith('.html')?'text/html; charset=utf-8':'text/plain; charset=utf-8','cache-control':'no-store','content-length':bytes.length,'content-security-policy':"default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'"});res.end(bytes);
 });
 await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(0,'127.0.0.1',resolve);});
 const url=`http://127.0.0.1:${server.address().port}/fixture.html`;record.page_url=url;
 write('fixture-identity.json',{url,files:Object.fromEntries(names.map(n=>[n,{bytes:files[n].length,sha256:hash(files[n])}]))});
 profile=fs.mkdtempSync(path.join(process.env.TMPDIR,'chrome-find-profile-'));
 const args=['--no-first-run','--no-default-browser-check','--disable-extensions','--disable-component-update','--disable-background-networking','--disable-sync','--disable-default-apps','--disable-breakpad','--disable-search-engine-choice-screen','--use-mock-keychain','--password-store=basic','--disable-backgrounding-occluded-windows','--disable-renderer-backgrounding','--disable-background-timer-throttling','--window-position=0,0','--window-size=1200,1020',`--user-data-dir=${profile}`,'--remote-debugging-port=0','about:blank'];
 chrome=spawn(executable,args,{detached:true,stdio:['ignore','ignore','pipe']});chrome.on('error',e=>{chromeError=e;});chrome.stderr.on('data',b=>{chromeLog.bytes+=b.length;chromeLog.hash.update(b);});
 record.launched_pid=chrome.pid;record.chrome_args=args;persist();
 const portFile=path.join(profile,'DevToolsActivePort'),deadline=performance.now()+30000;
 while(!fs.existsSync(portFile)){if(chromeError)throw chromeError;assert(chrome.exitCode===null&&chrome.signalCode===null&&performance.now()<deadline,'Chrome failed to expose DevTools');await delay(100);}
 const [port,socket]=fs.readFileSync(portFile,'utf8').trim().split('\n');assert.match(port,/^\d+$/);assert.match(socket,/^\/devtools\/browser\/[0-9a-f-]+$/);
 connection=new Connection(`ws://127.0.0.1:${port}${socket}`);await Promise.race([connection.open(),delay(10000,null,{ref:false}).then(()=>{throw Error('DevTools open timeout');})]);
 const version=await connection.send('Browser.getVersion',{},undefined,5000),{processInfo}=await connection.send('SystemInfo.getProcessInfo',{},undefined,5000);
 assert.equal(processInfo.filter(p=>p.type==='browser').length,1);record.cdp_browser_pid=processInfo.find(p=>p.type==='browser').id;assert.equal(record.cdp_browser_pid,chrome.pid);
 const mapped=execFileSync('/usr/sbin/lsof',['-a','-p',String(chrome.pid),'-d','txt','-Fn'],{encoding:'utf8',timeout:5000}).split('\n').filter(s=>s.startsWith('n')).map(s=>s.slice(1));
 const wanted=approved.runtime.loaded.map(relative=>path.join(bundle,relative));
 const positive=mapped.filter(p=>wanted.some(w=>path.basename(w)===path.basename(p)));assert.deepEqual(positive.slice().sort(),wanted.slice().sort(),'ambiguous or outside measured code mapping');
 const fileStamp=file=>{const {dev,ino,ctimeNs,size}=fs.lstatSync(file,{bigint:true});return[dev,ino,ctimeNs,size].map(String);};
 record.process_mapping={pid:chrome.pid,method:'lsof -a -p OWNED_PID -d txt -Fn',files:wanted.map(p=>({observed_path:positive.find(x=>x===p),canonical_path:fs.realpathSync(p),stamp:fileStamp(p)}))};
 const loaded=record.process_mapping.files.map(f=>path.relative(bundle,f.canonical_path));
 record.runtime={product:version.product,revision:version.revision,jsVersion:version.jsVersion,loaded};assert.deepEqual(record.runtime,approved.runtime);persist();
 const {targetInfos}=await connection.send('Target.getTargets',{},undefined,5000),pages=targetInfos.filter(t=>t.type==='page');assert.equal(pages.length,1);assert.equal(pages[0].url,'about:blank');
 const {sessionId}=await connection.send('Target.attachToTarget',{targetId:pages[0].targetId,flatten:true},undefined,5000),page=connection.adopt(sessionId,pages[0].targetId);
 await page.send('Page.enable',{},5000);await page.send('Runtime.enable',{},5000);
 page.on('Page.frameNavigated',({frame})=>{if(record.navigation.length<8)record.navigation.push({url:frame.url===url?url:null,url_matches:frame.url===url,main:!frame.parentId});else record.navigation_overflow=true;});
 await page.send('Emulation.setDeviceMetricsOverride',{width:1200,height:820,deviceScaleFactor:1,mobile:false},5000);
 await page.send('Page.addScriptToEvaluateOnNewDocument',{source:fs.readFileSync(path.join(here,'clock.js'),'utf8')},5000);
 const evaluate=async(expression)=>{const r=await page.send('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true},20000);assert(!r.exceptionDetails,'fixture evaluation refused');return r.result.value;};
 const loadedPage=page.once('Page.loadEventFired',()=>true,15000);await page.send('Page.navigate',{url},5000);await loadedPage;
 const pageIdentity=async()=>{
  assert(!record.navigation_overflow,'navigation bound exceeded');assert.deepEqual(record.navigation,[{url,url_matches:true,main:true}],'unexpected navigation before native event');
  const {targetInfos}=await connection.send('Target.getTargets',{},undefined,5000);
  const window=await connection.send('Browser.getWindowForTarget',{targetId:pages[0].targetId},undefined,5000),{frameTree}=await page.send('Page.getFrameTree',{},5000);
  return projectCDP({targetInfos,window,frame:frameTree.frame,targetId:pages[0].targetId},url);
 };
 record.cdp_page={loaded:await pageIdentity()};persist();validateCDPPage(record.cdp_page.loaded,url);
 record.initial_clock=await evaluate('__behaviorClock.snapshot()');
 record.prepared=await evaluate(`__behaviorFixture.prepare(${JSON.stringify(CASE)})`);persist();
 record.before_native_clock=await evaluate('__behaviorClock.snapshot()');
 stage='pre_event_cdp';record.cdp_page.before=await pageIdentity();persist();validateCDPPage(record.cdp_page.before,url,record.cdp_page.loaded);
 stage='ax_scope_and_cmd_f';record.native_ax=await inspect([String(chrome.pid),executable,url,path.join(out,'native-ax.json')],async send=>{
  const partial=JSON.parse(fs.readFileSync(path.join(out,'native-ax.json')));assert.equal(partial.phases.length,1);assert.deepEqual(partial.events,[]);
  await authorizeScope({phase:partial.phases[0],pid:chrome.pid,url,baseline:record.cdp_page.before,readCDP:pageIdentity,retain:async(current,scope)=>{record.cdp_page.dispatch=current;record.authorized_scope=scope;persist();},send});
 });persist();
 stage='post_event_cdp';record.cdp_page.after=await pageIdentity();persist();validateCDPPage(record.cdp_page.after,url,record.cdp_page.before);
 record.after_native_clock=await evaluate('__behaviorClock.snapshot()');
 record.checkpoints=await evaluate('__behaviorFixture.checkpoints()');persist();
 record.clock_rows=await evaluate('__behaviorFixture.clockDone');record.final_page=await evaluate('__behaviorFixture.export()');persist();
 if(record.native_ax.status!=='observed'){summary.status='inability';throw Error(record.native_ax.reason??'AX discovery incomplete');}
 const expected=['/fixture.html','/passive-reveal.js','/fixture.js',...Array.from({length:12},(_,i)=>`/clock-payload.txt?sample=${i}`)];
 assert.deepEqual(requests.filter(x=>x.status===200).map(x=>x.url).sort(),expected.slice().sort());assert(requests.every(x=>x.method==='GET'&&(x.status===200||x.url==='/favicon.ico')));
 assert.deepEqual(requests.filter(x=>x.url.startsWith('/clock-payload.txt')).map(x=>x.url),expected.slice(3));
 record.completed=true;Object.assign(summary,validateRecord(record,url));
}catch{record.error='diagnostic_refused';record.refusal_stage=stage;record.completed=false;if(summary.status!=='inability')summary.status='refused';summary.error=record.error;summary.refusal_stage=stage;process.exitCode=2;}
finally{
 clearTimeout(guard);flush();
 try{await cleanup();write('cleanup.json',{complete:true});}catch{write('cleanup.json',{complete:false,error:'cleanup_failed'});summary.status='cleanup_failed';summary.cleanup_error='cleanup_failed';process.exitCode=2;}flush();
}
