"use strict";
// Sequential diagnostic only: consumes installed environments and an existing corpus.
const fs=require("node:fs");
const path=require("node:path");
const os=require("node:os");
const net=require("node:net");
const cp=require("node:child_process");
const crypto=require("node:crypto");
const assert=require("node:assert/strict");
const HERE=__dirname;
const contract=JSON.parse(fs.readFileSync(path.join(HERE,"launch-contract.json")));
const SCHEDULE=contract.schedule;
const WHEELS={control:"4187401ec5a87f78d3727206bfedc311e39b09a247420e79fa15facccff99795",candidate:"a2e1b3950fb723445c38e95b30d4f0a5cd80c80be9780d7d2a0fc0ba3cb380ec"};
const SOURCES={control:"86902f246ac4d6b2ca93155d17d38fd1f3d42bb6",candidate:"9a462dbf8d2407302185bd78c51c0beaaee5361c"};
const children=new Set();
let cancelled=false;
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const sha=bytes=>crypto.createHash("sha256").update(bytes).digest("hex");
const read=file=>JSON.parse(fs.readFileSync(file,"utf8"));
const write=(file,data)=>fs.writeFileSync(file,JSON.stringify(data,null,2)+"\n",{flag:"wx"});
const sideFor=condition=>condition==="control"?"control":"candidate";
const canonicalName=name=>name.toLowerCase().replace(/[-_.]+/g,"-");
function parse(argv){
  if(argv.length===1&&argv[0]==="--help")return {help:true};
  const options={};
  for(let i=0;i<argv.length;i+=2){const name=argv[i];if(!["--support","--output","--chrome"].includes(name)||!argv[i+1]||options[name.slice(2)])throw new Error("Usage: node campaign.cjs --support DIR --output NEW_DIR --chrome FILE");options[name.slice(2)]=path.resolve(argv[i+1]);}
  for(const key of ["support","output","chrome"])if(!options[key])throw new Error(`Missing --${key}`);
  return options;
}
function validateIdentity(identity,expected,side){
  assert.equal(identity.python,"3.13.14");
  if(side==="control")assert.equal(identity.version,"0.16.0");
  const names=identity.distributions.map(([name])=>canonicalName(name));assert.equal(new Set(names).size,names.length,"Distribution names collide after PEP503 normalization");
  const actual=Object.fromEntries(identity.distributions.map(([name,version])=>[canonicalName(name),version]));delete actual.metabrowser;
  assert.deepEqual(actual,expected,"Locked runtime dependencies differ from exp-152");
}
function validateCorpusGitMarker(corpus,io=fs){
  const marker=path.join(corpus,".git"),head=path.join(marker,"HEAD");
  const markerStat=io.lstatSync(marker);assert.ok(markerStat.isDirectory()&&!markerStat.isSymbolicLink(),"Stock synthetic .git must be an ordinary directory");
  assert.deepEqual(io.readdirSync(marker).sort(),["HEAD"],"Only the stock synthetic HEAD is allowed");
  const headStat=io.lstatSync(head);assert.ok(headStat.isFile()&&!headStat.isSymbolicLink());
  assert.equal(io.readFileSync(head,"utf8"),"ref: refs/heads/main\n");
  for(let current=path.dirname(corpus);;current=path.dirname(current)){assert.ok(!io.existsSync(path.join(current,".git")),"Corpus must not be nested in a real checkout");if(current===path.dirname(current))break;}
}
function contextFor(arm,regime,origin,fingerprint,pendingPath,nonce){
  assert.ok(["startup","settled"].includes(regime));
  assert.match(nonce,/^[a-f0-9]{32}$/);assert.match(fingerprint,/^[a-f0-9]{64}$/);
  assert.equal(new URL(origin).hostname,"127.0.0.1");
  const side=sideFor(arm.condition);
  return {context:{...arm,regime,corpus_fingerprint:fingerprint,pending:pendingPath},pending:{commit:SOURCES[side],label:`frame-trace-9a462dbf8d24-${arm.mode}-${arm.condition}`,artifact_sha256:WHEELS[side],build_identity:`wheel:sha256:${WHEELS[side]}`,corpus_fingerprint_baseline:fingerprint,measurement_run_id:nonce,measurement_origin:origin}};
}
async function runSchedule(executeArm){for(const arm of SCHEDULE)await executeArm(arm);}
async function runRegimes(capture){for(const regime of ["startup","settled"])await capture(regime);}
function groupExists(pid){try{process.kill(-pid,0);return true;}catch(error){if(error.code==="ESRCH")return false;throw error;}}
async function stopGroup(child){
  if(!child.pid)return;
  for(const signal of ["SIGTERM","SIGKILL"]){
    if(!groupExists(child.pid))return;
    try{process.kill(-child.pid,signal);}catch(error){if(error.code!=="ESRCH")throw error;}
    for(let n=0;n<50;n++){if(!groupExists(child.pid))return;await sleep(100);}
  }
  if(groupExists(child.pid))throw new Error(`Process group ${child.pid} did not stop`);
}
function launch(command,args,options){
  if(cancelled)throw new Error("Campaign cancellation requested; no further process may launch");
  const out=fs.openSync(options.log+".stdout","wx"),err=fs.openSync(options.log+".stderr","wx");
  let child;
  try{child=cp.spawn(command,args,{cwd:options.cwd||HERE,env:options.env||process.env,detached:true,stdio:["ignore",out,err]});}
  finally{fs.closeSync(out);fs.closeSync(err);}
  child.done=new Promise((resolve,reject)=>{child.once("error",reject);child.once("close",(code,signal)=>resolve({code,signal}));});
  child.done.catch(()=>{}); // Server readiness checks own spawn failures too.
  children.add(child);child.done.then(()=>children.delete(child),()=>children.delete(child));
  return child;
}
async function run(command,args,options){
  const child=launch(command,args,options);let timer;
  try{
    const result=await Promise.race([child.done,new Promise((_,reject)=>{timer=setTimeout(()=>reject(new Error(`Command timeout: ${command}`)),options.timeoutMs||180000);})]);
    if(result.code!==0)throw new Error(`Command failed (${result.code}/${result.signal}): ${command}; see ${options.log}.stderr`);
    return fs.readFileSync(options.log+".stdout","utf8");
  }catch(error){await stopGroup(child);throw error;}
  finally{clearTimeout(timer);}
}
async function freePort(){const server=net.createServer();await new Promise((resolve,reject)=>{server.once("error",reject);server.listen(0,"127.0.0.1",resolve);});const port=server.address().port;await new Promise(resolve=>server.close(resolve));return port;}
async function getJson(url,cap=32*1024*1024,timeoutMs=5000){
  const started=Date.now();const response=await fetch(url,{headers:{Connection:"close"},signal:AbortSignal.timeout(timeoutMs)});
  if(!response.ok)throw new Error(`HTTP ${response.status}: ${url}`);
  const chunks=[];let bytes=0;for await(const chunk of response.body){bytes+=chunk.length;if(bytes>cap)throw new Error(`Response evidence cap exceeded: ${url}`);chunks.push(chunk);}
  return {started_epoch_ms:started,ended_epoch_ms:Date.now(),body:JSON.parse(Buffer.concat(chunks).toString()),bytes};
}
async function ready(origin,child){
  const attempts=[],deadline=Date.now()+30000;
  for(let n=0;n<150&&Date.now()<deadline;n++){
    if(child.exitCode!==null||child.signalCode!==null)throw new Error("Server exited before HTTP readiness");
    try{const response=await getJson(origin+"/api/routes",2*1024*1024,Math.max(1,Math.min(5000,deadline-Date.now())));return {attempts,response};}
    catch(error){attempts.push({at:Date.now(),error:String(error)});await sleep(200);}
  }
  throw new Error("Server HTTP readiness deadline exceeded");
}
async function quiet(file){
  const samples=[];for(let n=0;n<24;n++){const load=os.loadavg();samples.push({attempt:n+1,epoch_ms:Date.now(),load});if(load[0]<1.1){write(file,{admitted:true,samples});return;}if(n<23)await sleep(5000);}
  write(file,{admitted:false,samples});throw new Error("Original quiet predicate refused; no arm launched");
}
function verifyJoins(network,server){
  assert.equal(network.dropped,0);assert.equal(network.page.resources_dropped,0);
  assert.equal(network.page.visibility,"visible");
  assert.ok(!server.identity.request_overflow);
  const ids=new Set(server.rows.map(row=>String(row.request)));
  for(const row of server.rows)assert.ok(!row.thread_overflow&&!row.coordinator_overflow);
  const targets=network.events.filter(event=>event.method==="Network.responseReceived"&&["/view/","/api/tree"].includes(new URL(event.response.url).pathname));
  assert.ok(targets.some(event=>new URL(event.response.url).pathname==="/view/"));
  for(const event of targets){const headers=Object.fromEntries(Object.entries(event.response.headers).map(([k,v])=>[k.toLowerCase(),v]));assert.ok(ids.has(String(headers["x-mb-diagnostic-request"])),"Browser response lacks a unique retained server request");}
}
function fixedPopulation(replay,regime){
  const selected=replay.gestures.filter(g=>regime==="startup"?g.ordinal<=24:g.ordinal>=5&&g.ordinal<=20);
  const expected=regime==="startup"?24:16;
  const values=selected.map(g=>g.selected.exact_ms).sort((a,b)=>a-b);
  return {expected,observed:values.length,complete:values.length===expected,exact_ms:values,p95_ms:values.length===expected?values[Math.min(values.length-1,Math.floor(values.length*.95))]:null};
}
async function main(options){
  if(options.help){process.stdout.write("Usage: node campaign.cjs --support DIR --output NEW_DIR --chrome FILE\n");return;}
  assert.equal(process.platform,"linux");assert.equal(process.arch,"x64");
  assert.equal(process.version,"v24.18.0","Use the frozen exp-152 Node runtime");
  for(const key of ["TMPDIR","UV_CACHE_DIR","CARGO_TARGET_DIR"])assert.ok(process.env[key],`Set task-specific ${key}`);
  assert.ok(!fs.existsSync(options.output),"Fresh evidence directory required");
  assert.ok(fs.existsSync(options.chrome));
  fs.mkdirSync(options.output,{recursive:true});
  const manifest={schema:"browser-hypotheses-campaign/v1",started_epoch_ms:Date.now(),status:"started",diagnostic_only:true,arms:[],host:{platform:os.platform(),release:os.release(),arch:os.arch(),cpus:os.cpus().map(cpu=>cpu.model),node:process.version},schedule:SCHEDULE};
  for(const [signal,code]of [["SIGINT",130],["SIGTERM",143]])process.once(signal,()=>{
    cancelled=true;
    try{write(path.join(options.output,"campaign-interrupted.json"),{...manifest,status:"interrupted",signal,at_epoch_ms:Date.now()});}catch{}
    Promise.allSettled([...children].map(stopGroup)).then(()=>process.exit(code));
  });
  let activeServer=null;
  const corpus=path.join(options.support,"project-10");
  const py=side=>path.join(options.support,side+"-env/bin/python");
  const python=async(side,args,name,timeoutMs=180000)=>run("uv",["run","--no-project","--offline","--python",py(side),"python",...args],{log:path.join(options.output,name),cwd:options.support,timeoutMs,env:{...process.env,PYTHONPATH:"",PYTHONDONTWRITEBYTECODE:"1"}});
  let before=null;
  try{
    const pins=read(path.join(HERE,"inputs.json"));
    for(const [name,pin]of Object.entries(pins)){const file=name.startsWith("server/")?path.join(HERE,name):path.join(HERE,"inputs",name);assert.equal(sha(fs.readFileSync(file)),pin.sha256,`Pinned input differs: ${name}`);}
    const prepared=read(path.join(HERE,"prepared.json"));for(const [name,digest]of Object.entries(prepared))assert.equal(sha(fs.readFileSync(path.join(HERE,"prepared",name))),digest);
    const marker=read(path.join(corpus,".bench-corpus.json"));for(const [k,v]of Object.entries({projects:10,shape:2,files:393892,dirs:38271}))assert.equal(marker[k],v);
    validateCorpusGitMarker(corpus);
    const dependencies=read(path.join(HERE,"server/active/expected-dependencies.json"));
    manifest.identities={};
    for(const side of ["control","candidate"]){
      const wheel=fs.readFileSync(path.join(options.support,side+".wheel-path"),"utf8").trim();assert.equal(sha(fs.readFileSync(wheel)),WHEELS[side]);
      const code="import runpy,sys; ns=runpy.run_path(sys.argv[1]); sys.argv=[sys.argv[0],sys.argv[2]]; exec(ns['CHECK_INSTALL'])";
      const identity=JSON.parse(await python(side,["-c",code,path.join(HERE,"server/active/run.py"),wheel],side+"-installed-identity"));validateIdentity(identity,dependencies,side);manifest.identities[side]=identity;
    }
    before=JSON.parse(await python("candidate",[path.join(HERE,"fingerprint.py"),corpus],"corpus-before"));
    manifest.corpus={marker,before};
    const capability=path.join(options.output,"capability");
    await run("xvfb-run",["-a","-s","-screen 0 1920x1200x24",process.execPath,path.join(HERE,"capability.cjs"),options.chrome,capability+".json"],{log:capability+"-capture",timeoutMs:60000});
    await python("candidate",[path.join(HERE,"replay_receipts.py"),capability],"capability-replay");
    await run(process.execPath,[path.join(HERE,"capability-check.cjs"),capability],{log:capability+"-check",timeoutMs:15000});
    manifest.capability=read(capability+".capability.json");assert.equal(manifest.capability.status,"passed");
    const revision=manifest.capability.browser.revision;
    await runSchedule(async arm=>{
      const name=String(arm.arm).padStart(2,"0")+"-"+arm.mode+"-"+arm.condition;
      process.stdout.write(`Starting fixed arm ${name}\n`);
      await quiet(path.join(options.output,name+"-quiet.json"));
      const state=path.join(options.output,name+"-state");fs.mkdirSync(state);
      const side=sideFor(arm.condition),port=await freePort(),origin=`http://127.0.0.1:${port}`;
      const env={...process.env,SHELL_DIAGNOSTIC_MODE:"phases",METABROWSER_INVENTORY_PROVIDER:"python",METABROWSER_RECORD_RECENT:"0",METABROWSER_STATE_DIR:state,XDG_CONFIG_HOME:path.join(state,"config"),XDG_CACHE_HOME:path.join(state,"cache"),PYTHONDONTWRITEBYTECODE:"1"};delete env.PYTHONPATH;delete env.METABROWSER_REQUEST_LOG;
      const command=["run","--no-project","--offline","--python",py(side),"python",path.join(HERE,"server/browser_probe.py"),corpus,"--no-open","--host","127.0.0.1","--port",String(port)];
      const armRecord={...arm,side,origin,started_epoch_ms:Date.now(),captures:[]};manifest.arms.push(armRecord);
      activeServer=launch("uv",command,{cwd:corpus,env,log:path.join(options.output,name+"-server")});
      try{
        write(path.join(options.output,name+"-readiness.json"),await ready(origin,activeServer));
        await runRegimes(async regime=>{
          const stem=path.join(options.output,name+"-"+regime);
          if(regime==="settled"){
            const progress=await getJson(origin+"/api/index/progress");write(stem+"-progress.json",progress);assert.equal(progress.body.status,"done","Settled arm requires done, not truncated");
            const provider=await getJson(origin+"/api/tree?depth=1");write(stem+"-preflight-tree.json",provider);
            const phases=(await getJson(origin+"/_shell-diagnostic")).body;
            const latest=phases.rows.filter(row=>row.path==="/api/tree").at(-1);
            assert.ok(latest?.threads.some(t=>t.provider?.coverage_complete===true),"Settled provider coverage is incomplete");
          }
          const nonce=crypto.randomBytes(16).toString("hex"),pending=stem+".pending.json";
          const contexts=contextFor(arm,regime,origin,before.fingerprint,pending,nonce);write(pending,contexts.pending);write(stem+".context.json",contexts.context);
          const captureEnv={...env,FRAME_TRACE_CONTEXT:stem+".context.json",DIAGNOSTIC_CHROME_REVISION:revision,DIAGNOSTIC_REGIME:regime};
          const captureRecord={regime,nonce,stem:path.basename(stem),started_epoch_ms:Date.now(),status:"started"};armRecord.captures.push(captureRecord);
          try{
            await run("xvfb-run",["-a","-s","-screen 0 1920x1200x24",process.execPath,path.join(HERE,"prepared/capture-browser.cjs"),"--headed","--chrome",options.chrome,"--width","1600","--height","1040","--probe",path.join(HERE,"prepared/probe.js"),"--url",`${origin}/view/?measurement_run_id=${nonce}`,"--output",stem+".json"],{env:captureEnv,log:stem+"-capture",timeoutMs:240000});
          }finally{
            try{write(stem+".server.json",await getJson(origin+"/_shell-diagnostic"));}catch(error){write(stem+".server-refusal.json",{error:String(error)});}
          }
          const raw=read(stem+".json"),network=read(stem+".json.network.json"),server=read(stem+".server.json").body;
          assert.equal(raw.page_exceptions,0);assert.equal(raw.page_visible,true);verifyJoins(network,server);
          await python("candidate",[path.join(HERE,"replay_receipts.py"),stem],path.basename(stem)+"-receipt-replay");
          await python("candidate",[path.join(HERE,"replay_observer.py"),stem],path.basename(stem)+"-observer-replay");
          const replay=read(stem+".receipts.json");captureRecord.fixed_population=fixedPopulation(replay,regime);
          captureRecord.stock_fields={ttfb_ms:raw.ttfb_ms,interaction_inputs:raw.interaction_inputs,interactions:raw.interactions,interaction_p95_ms:raw.interaction_p95_ms};
          captureRecord.status="retained";captureRecord.ended_epoch_ms=Date.now();
          write(stem+".receipt.json",captureRecord);
        });
      }finally{await stopGroup(activeServer);activeServer=null;armRecord.ended_epoch_ms=Date.now();}
    });
    manifest.status="completed-diagnostic";
  }catch(error){manifest.status="refused-or-incomplete";manifest.error=String(error.stack||error);throw error;}
  finally{
    if(activeServer){try{await stopGroup(activeServer);}catch(error){manifest.cleanup_error=String(error);manifest.status="cleanup-failed";}}
    if(before){try{const after=JSON.parse(await python("candidate",[path.join(HERE,"fingerprint.py"),corpus],"corpus-after"));manifest.corpus.after=after;assert.deepEqual(after,before,"Corpus changed during campaign");}catch(error){manifest.corpus_error=String(error);manifest.status="corpus-refused";process.exitCode=1;}}
    manifest.ended_epoch_ms=Date.now();write(path.join(options.output,"campaign.json"),manifest);
    if(manifest.status!=="completed-diagnostic")process.exitCode=1;
  }
}
if(require.main===module)main(parse(process.argv.slice(2))).catch(error=>{process.stderr.write(String(error.stack||error)+"\n");process.exitCode=1;});
module.exports={SCHEDULE,WHEELS,SOURCES,parse,sideFor,canonicalName,contextFor,validateIdentity,validateCorpusGitMarker,runSchedule,runRegimes,verifyJoins,fixedPopulation};
