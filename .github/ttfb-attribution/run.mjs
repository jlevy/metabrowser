import {spawn, execFileSync} from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import {pathToFileURL} from 'node:url';
const support = path.join(process.env.RUNNER_TEMP, 'mb-ttfb-attribution');
const evidence = path.join(support, 'evidence');
const {Connection, sleep} = await import(pathToFileURL(path.join(support, 'current/explorations/performance-loop/pr-cdp.mjs')));
const origin = 'http://127.0.0.1:9001';
const children = new Set();
function kill(child, signal='SIGTERM') { try {process.kill(-child.pid,signal);} catch(e) {if(e.code!=='ESRCH') throw e;} }
for(const signal of ['SIGTERM','SIGINT']) process.on(signal,()=>{for(const child of children) kill(child,'SIGKILL');process.exit(130);});
function start(command,args,options={}) {
  const child=spawn(command,args,{detached:true,...options}); children.add(child);
  child.on('exit',()=>children.delete(child)); return child;
}
async function stop(child) {
  if(child.exitCode!==null||child.signalCode!==null)return;
  kill(child); for(let i=0;i<30&&child.exitCode===null&&child.signalCode===null;i++)await sleep(100);
  if(child.exitCode===null&&child.signalCode===null)kill(child,'SIGKILL');
}
async function browser(name) {
  const profile=path.join(support,`chrome-${name}`);fs.mkdirSync(profile,{recursive:true});
  const fd=fs.openSync(path.join(evidence,`${name}.chrome.log`),'w');
  const child=start(process.env.CHROME_BIN,['--remote-debugging-port=0','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-renderer-backgrounding','--disable-background-timer-throttling','--disable-backgrounding-occluded-windows','--disable-features=Translate,MediaRouter','--force-device-scale-factor=1','--window-size=1600,1180',`--user-data-dir=${profile}`,'about:blank'],{stdio:['ignore','ignore',fd]});fs.closeSync(fd);
  let conn;
  try{
    const portFile=path.join(profile,'DevToolsActivePort');const deadline=Date.now()+15000;
    while(!fs.existsSync(portFile)){if(Date.now()>deadline||child.exitCode!==null)throw Error('Chrome unavailable');await sleep(50);}
    const [port,endpoint]=fs.readFileSync(portFile,'utf8').trim().split('\n');
    conn=new Connection(`ws://127.0.0.1:${port}${endpoint}`);await conn.open();
    const version=await conn.send('Browser.getVersion');const page=await conn.newPage();
    await page.send('Page.enable');await page.send('Runtime.enable');await page.send('Network.enable');
    await page.send('Emulation.setDeviceMetricsOverride',{width:1600,height:1040,deviceScaleFactor:1,mobile:false});
    await sleep(500);
    return {page,version,close:async()=>{conn.close();await stop(child);}};
  }catch(e){conn?.close();await stop(child);throw e;}
}
async function json(url) {
 const response=await fetch(url,{signal:AbortSignal.timeout(5000)});if(!response.ok)throw Error(`HTTP ${response.status}`);return response.json();
}
async function navigate(b,stage) {
 const responses=[];const off=b.page.on('Network.responseReceived',p=>{if(p.type==='Document')responses.push(p.response);});
 const loaded=b.page.once('Page.loadEventFired',()=>true,15000);
 const issued=Date.now();const result=await b.page.send('Page.navigate',{url:`${origin}/view/`},15000);
 if(result.errorText)throw Error(result.errorText);
 await loaded;
 const evaluated=await b.page.send('Runtime.evaluate',{expression:'JSON.stringify({timeOrigin:performance.timeOrigin,navigation:performance.getEntriesByType("navigation")[0]?.toJSON(),visible:document.visibilityState,viewport:[innerWidth,innerHeight]})',returnByValue:true});
 off(); if(evaluated.exceptionDetails)throw Error(JSON.stringify(evaluated.exceptionDetails));
 return {stage,issued_epoch_ms:issued,...JSON.parse(evaluated.result.value),document_responses:responses};
}
async function inventoryDone() {
 const end=Date.now()+45000;let progress;
 do{progress=await json(`${origin}/api/index/progress`);if(progress.complete||progress.status==='done')return progress;await sleep(500);}while(Date.now()<end);
 throw Error('Inventory did not settle in 45 seconds');
}
const schedule=['control','prior','current','prior','current','control','current','control','prior'];
for(let i=0;i<schedule.length;i++) {
 const side=schedule[i],name=`${i+1}-${side}`;
 const row={sequence:i+1,side,load_before:os.loadavg(),origin};
 let first,settled,server;
 try{
  const wheel=fs.readFileSync(path.join(support,`${side}.wheel-path`),'utf8').trim();
  const runtime=path.join(support,'runtime/bin/python');
  const installed=execFileSync('uv',['--config-file',path.join(support,'current/uv.toml'),'pip','install','--no-deps','--compile-bytecode','--reinstall-package','metabrowser','--python',runtime,wheel],{encoding:'utf8'});
  fs.writeFileSync(path.join(evidence,`${name}.install.log`),installed);
  execFileSync('uv',['pip','check','--python',runtime],{stdio:'inherit'});
  row.version=execFileSync(path.join(support,'runtime/bin/metab'),['--version'],{encoding:'utf8'}).trim();
  row.wheel=path.basename(wheel);
  // Launch and settle Chrome before the server to hold navigation arrival fixed.
  first=await browser(`${name}-startup`);row.browser=first.version;
  const fd=fs.openSync(path.join(evidence,`${name}.server.log`),'w');
  row.spawn_epoch_ms=Date.now();
  server=start(path.join(support,'runtime/bin/metab'),[path.join(support,'project-10'),'--no-open','--port','9001'],{cwd:path.join(support,'project-10'),stdio:['ignore',fd,fd],env:{...process.env,METABROWSER_INVENTORY_PROVIDER:'python',METABROWSER_DEBUG:'1',METABROWSER_RECORD_RECENT:'0',METABROWSER_REQUEST_LOG:'verbose',METABROWSER_LOG_LEVEL:'INFO',XDG_CACHE_HOME:path.join(support,`${name}-cache`),XDG_CONFIG_HOME:path.join(support,`${name}-config`),METABROWSER_STATE_DIR:path.join(support,`${name}-state`)}});fs.closeSync(fd);
  const deadline=Date.now()+15000;let ready=false;
  while(Date.now()<deadline){try{await json(`${origin}/api/routes`);ready=true;break;}catch(e){if(server.exitCode!==null)throw e;await sleep(50);}}
  if(!ready)throw Error('HTTP readiness deadline');
  row.http_ready_epoch_ms=Date.now();await sleep(825);
  row.startup=await navigate(first,'startup');
  row.progress_after_startup=await json(`${origin}/api/index/progress`);
  row.startup_delay_ms=row.startup.timeOrigin-row.http_ready_epoch_ms;
  row.progress_settled=await inventoryDone();
  await first.close();first=null;
  settled=await browser(`${name}-settled`);
  row.settled=await navigate(settled,'settled-cold-profile');
  row.load_after=os.loadavg();
  fs.writeFileSync(path.join(evidence,`${name}.json`),JSON.stringify(row,null,2)+'\n');
  console.log(JSON.stringify({sequence:i+1,side,startup_ttfb:row.startup.navigation.responseStart,startup_server:row.startup.navigation.serverTiming,settled_ttfb:row.settled.navigation.responseStart,startup_delay_ms:row.startup_delay_ms,progress:row.progress_after_startup.status}));
 }catch(e){row.error=String(e.stack||e);fs.writeFileSync(path.join(evidence,`${name}.json`),JSON.stringify(row,null,2)+'\n');throw e;}
 finally{if(first)await first.close();if(settled)await settled.close();if(server)await stop(server);}
}
