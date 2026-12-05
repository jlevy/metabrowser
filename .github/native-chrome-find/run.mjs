import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import http from 'node:http';
import {createHash} from 'node:crypto';
import {spawn,execFileSync} from 'node:child_process';
import {setTimeout as delay} from 'node:timers/promises';
import {Connection} from '../../explorations/performance-loop/pr-cdp.mjs';
import {stopGroup} from '../native-chrome-pin/identity.mjs';
import {CASE,QUERY,validateRecord} from './validate.mjs';
const here=path.dirname(new URL(import.meta.url).pathname),[driver,out]=process.argv.slice(2);
assert.equal(process.platform,'darwin');assert.equal(process.arch,'arm64');
for(const [k,v]of Object.entries({GITHUB_ACTIONS:'true',RUNNER_ENVIRONMENT:'github-hosted',RUNNER_OS:'macOS',CI:'true'}))assert.equal(process.env[k],v);
assert(!process.env.GH_TOKEN&&!process.env.GITHUB_TOKEN);assert(driver&&out);fs.mkdirSync(out,{recursive:true});
const approved=JSON.parse(fs.readFileSync(path.join(here,'approved-host.json')));
const bundle=fs.realpathSync(path.join(process.env.RUNNER_TEMP,'native-chrome-pin/mount/Google Chrome.app'));
const executable=fs.realpathSync(process.env.CHROME_BIN);assert.equal(executable,path.join(bundle,'Contents/MacOS/Google Chrome'));
const hash=x=>createHash('sha256').update(x).digest('hex'),write=(name,x)=>fs.writeFileSync(path.join(out,name),JSON.stringify(x,null,2)+'\n');
const names=['fixture.html','passive-reveal.js','fixture.js','clock-payload.txt'],files=Object.fromEntries(names.map(n=>[n,fs.readFileSync(path.join(here,n))]));
const requests=[],summary={schema:'chrome-native-find-summary/v1',diagnostic_only:true,run_id:process.env.GITHUB_RUN_ID,run_attempt:process.env.GITHUB_RUN_ATTEMPT,workflow_sha:process.env.GITHUB_SHA,status:'incomplete'};
const record={schema:'chrome-native-find-pilot/v1',diagnostic_only:true,api:'native Chrome Find toolbar',case_id:CASE,completed:false,error:null,executable,navigation:[]};
let chrome,helper,connection,server,profile,chromeError,stderr='',terminating=false;
const flush=()=>{write('chrome-record.json',record);write('server-requests.json',requests);write('summary.json',summary);fs.writeFileSync(path.join(out,'chrome.stderr'),stderr);};
const persist=()=>{flush();};
async function ui(args,name,onZero){
 return await new Promise((resolve,reject)=>{
  helper=spawn(driver,args,{env:process.env,stdio:['pipe','pipe','pipe']});let output='',pending='',error='',failure,final,zeroCount=0,chain=Promise.resolve();
  const timer=setTimeout(()=>{failure=Error('native UI helper timeout');helper?.kill('SIGKILL');},35000);
  helper.stdout.on('data',b=>{
   output+=b;pending+=b;if(output.length>1000000){failure=Error('native UI output bound');helper?.kill('SIGKILL');return;}
   let newline;while((newline=pending.indexOf('\n'))>=0){
    const line=pending.slice(0,newline);pending=pending.slice(newline+1);
    chain=chain.then(async()=>{
     const message=JSON.parse(line);assert(['zero_ready','final'].includes(message.kind),'unknown native helper phase');
     if(message.kind==='zero_ready'){
      assert.equal(++zeroCount,1);assert(!final);write(name+'-zero.json',message.receipt);
      await onZero(message.receipt);assert(helper&&!failure);helper.stdin.write('page_armed\n');
     }else{assert(!final);final=message.receipt;}
    }).catch(e=>{failure=e;helper?.kill('SIGKILL');});
   }
  });
  helper.stderr.on('data',b=>{error=(error+b).slice(-100000);});helper.on('error',e=>{failure=e;});
  helper.on('close',async(code,signal)=>{clearTimeout(timer);helper=null;await chain;fs.writeFileSync(path.join(out,name+'.stdout'),output);fs.writeFileSync(path.join(out,name+'.stderr'),error);write(name+'-exit.json',{code,signal,error:failure?.message??null});if(final)write(name+'.json',final);if(failure||code!==0||!final||pending)reject(failure??Error(`native UI exit ${code} ${signal}; final receipt ${!!final}`));else resolve(final);});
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
 try{await cleanup();}catch(e){summary.cleanup_error=String(e);flush();}process.exit(code);
}
process.once('SIGTERM',()=>void interrupt('SIGTERM',143));process.once('SIGINT',()=>void interrupt('SIGINT',130));
const guard=setTimeout(()=>void interrupt('bounded pilot deadline',124),100000);
try{
 server=http.createServer((req,res)=>{
  const url=new URL(req.url,'http://127.0.0.1'),name=url.pathname.slice(1);
  const allowed=req.method==='GET'&&Object.hasOwn(files,name)&&(name==='clock-payload.txt'?/^\?sample=(?:[0-9]|10|11)$/.test(url.search):url.search==='');
  const bytes=allowed?files[name]:Buffer.from('not found'),status=allowed?200:404;
  if(requests.length>=40){res.writeHead(429);res.end();return;}
  requests.push({url:req.url,method:req.method,status,bytes:bytes.length,sha256:hash(bytes)});
  res.writeHead(status,{'content-type':name.endsWith('.js')?'application/javascript; charset=utf-8':name.endsWith('.html')?'text/html; charset=utf-8':'text/plain; charset=utf-8','cache-control':'no-store','content-length':bytes.length,'content-security-policy':"default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'"});res.end(bytes);
 });
 await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(0,'127.0.0.1',resolve);});
 const url=`http://127.0.0.1:${server.address().port}/fixture.html`;record.page_url=url;
 write('fixture-identity.json',{url,files:Object.fromEntries(names.map(n=>[n,{bytes:files[n].length,sha256:hash(files[n])}]))});
 profile=fs.mkdtempSync(path.join(process.env.TMPDIR,'chrome-find-profile-'));
 const args=['--no-first-run','--no-default-browser-check','--disable-extensions','--disable-component-update','--disable-background-networking','--disable-sync','--disable-default-apps','--disable-breakpad','--disable-search-engine-choice-screen','--use-mock-keychain','--password-store=basic','--disable-backgrounding-occluded-windows','--disable-renderer-backgrounding','--disable-background-timer-throttling','--window-position=0,0','--window-size=1200,1020',`--user-data-dir=${profile}`,'--remote-debugging-port=0','about:blank'];
 chrome=spawn(executable,args,{detached:true,stdio:['ignore','ignore','pipe']});chrome.on('error',e=>{chromeError=e;});chrome.stderr.on('data',b=>{stderr=(stderr+b).slice(-200000);});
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
 page.on('Page.frameNavigated',({frame})=>{record.navigation.push({url:frame.url,main:!frame.parentId});});
 await page.send('Emulation.setDeviceMetricsOverride',{width:1200,height:820,deviceScaleFactor:1,mobile:false},5000);
 await page.send('Page.addScriptToEvaluateOnNewDocument',{source:fs.readFileSync(path.join(here,'clock.js'),'utf8')},5000);
 const evaluate=async(expression)=>{const r=await page.send('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true},20000);assert(!r.exceptionDetails,JSON.stringify(r.exceptionDetails));return r.result.value;};
 const loadedPage=page.once('Page.loadEventFired',()=>true,15000);await page.send('Page.navigate',{url},5000);await loadedPage;
 record.initial_clock=await evaluate('__behaviorClock.snapshot()');
 record.prepared=await evaluate(`__behaviorFixture.prepare(${JSON.stringify(CASE)})`);persist();
 record.before_native_clock=await evaluate('__behaviorClock.snapshot()');
 record.native_ui=await ui([String(chrome.pid),executable,QUERY],'native-ui',async zero=>{
  record.native_zero_ui=zero;persist();
  record.arming=await evaluate('__behaviorFixture.zeroAndArm()');persist();
 });persist();
 record.after_native_clock=await evaluate('__behaviorClock.snapshot()');
 record.checkpoints=await evaluate('__behaviorFixture.checkpoints()');persist();
 record.clock_rows=await evaluate('__behaviorFixture.clockDone');record.final_page=await evaluate('__behaviorFixture.export()');persist();
 if(record.native_ui.status!=='native_toolbar_match'){summary.status='inability';throw Error(record.native_ui.reason??'native toolbar unverified');}
 const expected=['/fixture.html','/passive-reveal.js','/fixture.js',...Array.from({length:12},(_,i)=>`/clock-payload.txt?sample=${i}`)];
 assert.deepEqual(requests.filter(x=>x.status===200).map(x=>x.url).sort(),expected.slice().sort());assert(requests.every(x=>x.method==='GET'&&(x.status===200||x.url==='/favicon.ico')));
 assert.deepEqual(requests.filter(x=>x.url.startsWith('/clock-payload.txt')).map(x=>x.url),expected.slice(3));
 record.completed=true;Object.assign(summary,validateRecord(record,url));
}catch(error){record.error=String(error.stack??error);record.completed=false;if(summary.status!=='inability')summary.status='refused';summary.error=record.error;process.exitCode=2;}
finally{
 clearTimeout(guard);flush();
 try{await cleanup();write('cleanup.json',{complete:true});}catch(error){write('cleanup.json',{complete:false,error:String(error)});summary.status='refused';summary.cleanup_error=String(error);process.exitCode=2;}flush();
}
