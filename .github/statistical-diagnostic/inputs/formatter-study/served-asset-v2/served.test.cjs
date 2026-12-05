"use strict";
const assert=require("node:assert/strict"), test=require("node:test"), fs=require("node:fs"), path=require("node:path");
const vm=require("node:vm"), crypto=require("node:crypto");
const {capture,observe,verify}=require("./served.cjs");
const {graft,addition}=require("./graft.cjs");
const protocol=require("../protocol.json"), routes=require("./production-routes.json"), proofs=require("../installed-attestation/local-replay.json").identity_receipts;
const dir=process.env.FORMATTER_FORENSIC_CAMPAIGN, original=process.env.FORMATTER_ORDINARY_DRIVER;
assert(dir && original);
const hash=b=>crypto.createHash("sha256").update(b).digest("hex"), bytes=o=>Buffer.from(JSON.stringify(o)), stem="pilot-u01-s1";
function retained(file,expected){const b=fs.readFileSync(path.join(dir,file));assert.equal(hash(b),expected);return JSON.parse(b);}
const raw=retained(stem+".json","8c256f0901d7b03eb35a033a1c2a97a1b3744d0af7270dd53c1b470c1d87b50a");
const timing=retained("timing/"+stem+".json","914291f8033c662cc87ff441fdf9bc1ba6f456cbfb53d2399d2bad11a2820825");
const pending=retained(stem+".pending.json","46546dc8be2c82359038c4a79c3b18649ad84df23c2e0daa27aae7e452b077ea");
const old=retained(stem+".json.formatter.json","d091fb2fd9426acbc29fa74dc300daf989328585bc7055752a5a70e910de86e4");
test("one-shot archived stock identities and refusal survive unaltered; its bytes cannot authenticate a study arm",()=>{
  assert.equal(raw.first_row_ms,157);assert.equal(raw.interaction_input_coverage_pct,78.6);
  assert.equal(pending.url,old.page.url);assert.equal(old.page.time_origin,raw.time_origin_epoch_ms);
  assert.equal(timing.browser.document_url,pending.url);assert.equal(old.source.formatter.sha256,"aa26e3f1353b7a98e291e788d17aa99171691e9bc76bc1f469bff0b8219e0cbf");
  for(const proof of proofs) assert.throws(()=>capture(proof.slot,pending.url,{raw:bytes(raw),timing:bytes(timing),pending:bytes(pending),pre:bytes(proof)}));
});
test("exact stock driver plus a single callback after ordinary timing; all cleanup and refusal paths remain",()=>{
  const source=fs.readFileSync(original), updated=graft(source);
  assert.equal(updated.replace(addition,""),source.toString());assert(updated.indexOf(addition)>updated.indexOf('await require("./post-profile-timing.cjs").retain'));
  assert.throws(()=>graft(Buffer.concat([source,Buffer.from(" ")])));
});
function fixture(role){
  const proof=proofs.find(p=>p.role===role),route=routes[role],r=structuredClone(raw),t=structuredClone(timing),p=structuredClone(pending);
  r.startup_script_paths=r.startup_script_paths.map(v=>v.startsWith("/static/formatters.js?")?route.path:v);
  t.raw_profile=proof.slot+".json";t.raw_profile_sha256=hash(bytes(r));
  Object.assign(p,{experiment:protocol.study,label:"formatter-cold-init-"+proof.slot+"-"+role,artifact_sha256:proof.derived_wheel_sha256,
    build_identity:"wheel:sha256:"+proof.derived_wheel_sha256,environment_identity:"environment:sha256:"+proof.environment_sha256,launcher_sha256:proof.launcher_sha256});
  const pre={phase:"pre",run:{id:"1",attempt:"1",head:"a".repeat(40)},started_epoch_ms:p.server_spawned_epoch_ms-5,finished_epoch_ms:p.server_spawned_epoch_ms-2,bound_capture:null,install:proof};
  const files={raw:bytes(r),timing:bytes(t),pending:bytes(p),pre:bytes(pre)};
  return {proof,files,c:capture(proof.slot,p.url,files),body:fs.readFileSync(path.join(__dirname,"../variants/",role==="A"?"eager.js":"lazy.js"))};
}
// A deterministic page/CDP fixture executes the actual variant, page reader and fresh-body fetch code.
// Inputs reuse the archived *shape*; these are prospective protocol tests, never browser observations.
function browserMock(f,mut={}) {
  const {c,body}=f;
  let now=55,frames=0,fetches=0,runtimeState="stock-enabled";const listeners={};
  const tag={src:c.asset,type:"",async:false,defer:false},rt={name:c.asset,initiatorType:"script",startTime:19,
    requestStart:27,responseStart:51,responseEnd:52,responseStatus:200,decodedBodySize:c.bytes};
  const win={location:new URL(c.url),document:{scripts:[tag],currentScript:tag},performance:{now:()=>++now,timeOrigin:c.timeOrigin,
    getEntriesByType:()=>[rt]},navigator:{serviceWorker:{controller:null}},Date:{now:()=>Math.floor(c.timeOrigin+now)},crypto:crypto.webcrypto,URL,AbortSignal,Uint8Array};
  win.window=win;win.top=win;
  win.fetch=async(url,init)=>{
    fetches++;assert.equal(url,c.asset);assert.equal(init.cache,"no-store");assert.equal(init.redirect,"error");assert.equal(init.credentials,"omit");assert.equal(init.mode,"same-origin");assert(init.signal instanceof AbortSignal);
    return {url:c.asset,status:200,ok:true,type:"basic",redirected:false,body:new Response(body).body,...mut.response};
  };
  vm.createContext(win);vm.runInContext(body.toString(),win);now=c.after+1;
  if(mut.window) mut.window(win,tag,rt);
  return {get fetches(){return fetches;},stamp:()=>({epoch_ms:Math.floor(c.timeOrigin+now),mono_ms:now}),on(name,cb){listeners[name]=cb;},async send(method,p){
    if(method==="Browser.getVersion")return protocol.source.chrome;
    if(method==="Page.getFrameTree")return {frameTree:{frame:{id:"frame1",loaderId:++frames===2 && mut.frame?"changed":"loader1",url:c.url}}};
    if(method==="Runtime.disable"){assert.equal(runtimeState,"stock-enabled");runtimeState="disabled";return {};}
    if(method==="Runtime.enable"){assert.equal(runtimeState,"disabled");runtimeState="replayed";const ctx={id:4,uniqueId:"unique-world",origin:new URL(c.url).origin,auxData:{frameId:"frame1",isDefault:true}};
      const emit=()=>listeners["Runtime.executionContextCreated"]({context:{...ctx,...mut.context}});
      if(!mut.noReplay)emit();if(mut.doubleWorld)emit();return {};}
    if(method==="Debugger.enable"){assert.equal(runtimeState,"replayed");const listener=listeners["Debugger.scriptParsed"];const event={url:c.asset,scriptId:"script1",executionContextId:4,executionContextAuxData:{frameId:"frame1",isDefault:true}};
      listener({...event,...mut.event});if(mut.duplicate)listener(event);return {};}
    if(method==="Debugger.getScriptSource"){assert.equal(p.scriptId,"script1");return {scriptSource:mut.source||body.toString()};}
    if(method==="Runtime.evaluate"){assert.equal(p.uniqueContextId,"unique-world");assert.equal(p.contextId,undefined);return {result:{value:structuredClone(await vm.runInContext(p.expression,win))}};}
    throw Error("unexpected CDP method");
  }};
}
for(const role of ["A","B"])test("executable fixture and installed-inventory role "+role+" bind the document, bytes, clocks and post-install",async()=>{
  const f=fixture(role),mock=browserMock(f),observed=await observe(mock,f.c,undefined,mock.stamp);
  assert.equal(mock.fetches,1);
  const receipt={status:"observed",capture:f.c,observed};
  const done=Math.ceil(f.c.timeOrigin+f.c.after+50);
  const records={arm:bytes({id:f.c.slot,role:f.c.role,nonce:f.c.nonce,raw_sha256:f.c.inputs.raw,raw_path:f.c.slot+".json",
    record_stdout_path:f.c.slot+".record.stdout",record_stderr_path:f.c.slot+".record.stderr",started_epoch_ms:JSON.parse(f.files.pre).started_epoch_ms-10,
    finished_epoch_ms:done,record_exit:1,capture_exit:0}),record:bytes({code:1,signal:null,cleanup:{group_gone:true}})};
  const phase={...JSON.parse(f.files.pre),phase:"post",started_epoch_ms:f.c.timeOrigin+f.c.after+100,finished_epoch_ms:f.c.timeOrigin+f.c.after+110,bound_capture:{arm_sha256:hash(records.arm),record_sha256:hash(records.record),nonce:f.c.nonce,raw_sha256:f.c.inputs.raw,observation_sha256:hash(JSON.stringify(receipt)+"\n")}},post=bytes(phase);
  assert.equal(verify(f.c.slot,f.c.url,f.files,post,receipt,records).executed_and_served_sha256,routes[role].sha256);
  for(const bad of [JSON.parse(f.files.pre),{...phase,started_epoch_ms:Math.floor(f.c.timeOrigin)-1},{...phase,started_epoch_ms:done-1},{...phase,install:proofs.find(p=>p.role!==role)},{...phase,run:{...phase.run,attempt:"2"}},{...phase,bound_capture:{...phase.bound_capture,observation_sha256:"0".repeat(64)}}]) assert.throws(()=>verify(f.c.slot,f.c.url,f.files,bytes(bad),receipt,records));
  for(const change of [o=>delete o.world.script.is_default,o=>delete o.world.runtime.frame,o=>o.world.runtime.id++,
    o=>o.world.after.loader=hash("navigated"),o=>o.world.page_context=hash("different context"),o=>o.clock.ack.epoch_ms+=20,
    o=>o.fresh.wall_end+=20,o=>delete o.world.script.script_id]){
    const altered=structuredClone(receipt);change(altered.observed);
    const forged={...phase,bound_capture:{...phase.bound_capture,observation_sha256:hash(JSON.stringify(altered)+"\n")}};
    assert.throws(()=>verify(f.c.slot,f.c.url,f.files,bytes(forged),altered,records));
  }
  for(const shift of [a=>a.finished_epoch_ms=Math.floor(f.c.timeOrigin)-1,a=>a.finished_epoch_ms=phase.started_epoch_ms+1,a=>a.nonce="0".repeat(32)]){
    const arm=JSON.parse(records.arm);shift(arm);const changed={...records,arm:bytes(arm)};
    const forged={...phase,bound_capture:{...phase.bound_capture,arm_sha256:hash(changed.arm)}};
    assert.throws(()=>verify(f.c.slot,f.c.url,f.files,bytes(forged),receipt,changed));
  }
  for(const mutate of [r=>r.observed.page.enter=1,r=>r.observed.parsed.sha256="0".repeat(64),r=>r.observed.fresh.url+="&other=1",
    r=>r.observed.fresh.start=f.c.windowEnd-1,r=>r.observed.page.decoded++,r=>r.observed.fresh.bytes--,
    r=>r.observed.fresh.origin++,r=>r.observed.fresh.redirected=true,r=>r.capture.inputs.pre="0".repeat(64)]){
    const bad=structuredClone(receipt);mutate(bad);assert.throws(()=>verify(f.c.slot,f.c.url,f.files,post,bad,records));
  }
});
test("refuse another context/loader, stale URL, duplicated parse, redirected or worker-controlled response",async()=>{
  const f=fixture("A");
  for(const bad of [{duplicate:true},{noReplay:true},{doubleWorld:true},{context:{uniqueId:""}},{context:{origin:"http://elsewhere"}},{event:{executionContextAuxData:undefined}},{event:{executionContextAuxData:{}}},{event:{executionContextAuxData:{frameId:"frame1"}}},{event:{executionContextAuxData:{isDefault:true}}},{event:{executionContextId:8}},{event:{executionContextAuxData:{frameId:"iframe"}}},{frame:true},{source:"wrong"},
    {window(w,t){t.src+="&v=other";}},{window(w){w.location=new URL(f.c.url+"0");}},{window(w){w.navigator.serviceWorker.controller={};}},
    {response:{url:f.c.asset+"&other=1"}},{response:{redirected:true}},{response:{body:new Response("short").body}},
    {response:{body:new Response(Buffer.alloc(f.c.bytes,1)).body}}]){const mock=browserMock(f,bad);await assert.rejects(()=>observe(mock,f.c,undefined,mock.stamp));}
});
test("cross-capture input and missing resource evidence fail before any fetch",()=>{
  const f=fixture("A");
  for(const [file,change] of [["raw",p=>p.measurement_run_id="0".repeat(32)],["raw",p=>p.profile_started_at_ms=20],
    ["raw",p=>p.startup_script_paths.push(routes.B.path)],["pre",p=>p.install.installed_record_bound_rows--],
    ["pending",p=>p.label="formatter-cold-init-h01-p01-s2-B"],["pending",p=>p.artifact_sha256=proofs[1].derived_wheel_sha256],
    ["timing",p=>p.browser.time_origin_epoch_ms++],["timing",p=>p.raw_profile_sha256="0".repeat(64)]]){
    const files={...f.files},p=JSON.parse(files[file]);change(p);files[file]=bytes(p);
    if(file==="raw"){const t=JSON.parse(files.timing);t.raw_profile_sha256=hash(files.raw);files.timing=bytes(t);}
    assert.throws(()=>capture(f.c.slot,f.c.url,files));
  }
});
