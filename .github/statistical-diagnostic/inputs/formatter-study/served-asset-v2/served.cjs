"use strict";
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const routes = require("./production-routes.json");
const protocol = require("../protocol.json");
const variants = require("../variant-manifest.json");
const sha = bytes => crypto.createHash("sha256").update(bytes).digest("hex");
const parse = bytes => JSON.parse(bytes);
const hex = /^[0-9a-f]{64}$/;
const freeze = "e02672a8b2fe445a912cf48baf0b2fd852c956417ff94e5d51235459e83c47f7";
const artifact = "d20f510bfb1d415f61a2a4b1780b9c20b8b635bbba06c90dbc1bfceec31e6dfb";
function ordered(...times) {
  assert(times.every((x,i) => Number.isFinite(x) && x >= 0 && (!i || x >= times[i-1])), "CLOCK_ORDER");
}
function phaseReceipt(bytes,phase) {
  const r=parse(bytes); assert.equal(r.phase,phase); assert.match(r.run.id,/^[1-9]\d*$/); assert.match(r.run.attempt,/^[1-9]\d*$/);
  assert.match(r.run.head,/^[a-f0-9]{40}$/); ordered(r.started_epoch_ms,r.finished_epoch_ms); return r;
}
function capture(slotId, url, files) {
  const slot = protocol.schedule.flatMap(h => h.slots).find(s => s.id === slotId);
  assert(slot, "UNKNOWN_SLOT");
  const raw = parse(files.raw), timing = parse(files.timing), pending = parse(files.pending), prior = phaseReceipt(files.pre,"pre"), pre = prior.install;
  assert.equal(prior.bound_capture,null); ordered(prior.finished_epoch_ms,pending.server_spawned_epoch_ms,raw.time_origin_epoch_ms);
  const doc = new URL(url);
  assert.equal(doc.href,url);
  assert.match(url,/^http:\/\/127\.0\.0\.1:[1-9]\d{0,4}\/view\/\?measurement_run_id=[a-f0-9]{32}$/);
  const nonce = doc.searchParams.get("measurement_run_id");
  const variant = variants.roles[slot.role], route = routes[slot.role];
  assert.equal(route.sha256,slot.formatter_asset_sha256);
  assert.equal(pre.slot,slot.id); assert.equal(pre.role,slot.role);
  assert.equal(pre.study_freeze_sha256,freeze); assert.equal(pre.artifact_sha256,artifact);
  assert.equal(pre.source_commit,slot.source_commit); assert.equal(pre.original_wheel_sha256,protocol.source.wheel_sha256);
  assert.equal(pre.derived_wheel_sha256,slot.diagnostic_wheel_sha256); assert.equal(pre.installed_formatter_sha256,route.sha256);
  assert.equal(pre.derived_record_sha256,variant.record_sha256); assert.equal(pre.original_to_derived_members,739);
  assert.equal(pre.installed_payload_members,738); assert.equal(pre.installed_record_bound_rows,739);
  assert.equal(pre.stock_verifier_sha256,protocol.source.source_runtime["devtools/bench_serving.py"]);
  for(const key of ["launcher_sha256","environment_sha256","installed_record_sha256"]) assert.match(pre[key],hex);
  assert.equal(pre.metab_version,"metab 0.17.0.dev340+64f7afb"); assert.equal(pending.experiment,protocol.study);
  assert.equal(pending.url,url); assert.equal(pending.port,Number(doc.port)); assert.equal(pending.label,"formatter-cold-init-"+slot.id+"-"+slot.role);
  assert.equal(pending.commit,slot.source_commit); assert.equal(pending.artifact_sha256,pre.derived_wheel_sha256);
  assert.equal(pending.build_identity,"wheel:sha256:"+pre.derived_wheel_sha256); assert.equal(pending.build_version,pre.metab_version);
  assert.equal(pending.launcher_sha256,pre.launcher_sha256); assert.equal(pending.environment_identity,"environment:sha256:"+pre.environment_sha256);
  for(const obj of [pending,raw,timing.raw_identity]){
    assert.equal(obj.measurement_origin,doc.origin); assert.equal(obj.measurement_run_id,nonce);
  }
  assert.deepEqual(timing.errors,[]); assert.equal(timing.raw_profile_present,true);
  assert.equal(timing.raw_profile,slot.id+".json"); assert.equal(timing.raw_profile_sha256,sha(files.raw));
  assert.equal(timing.requested_url,url); assert.equal(timing.browser.document_url,url);
  assert.equal(timing.browser.navigation.length,1); const nav=timing.browser.navigation[0];
  assert.equal(nav.name,url); assert.equal(nav.type,"navigate"); assert.equal(nav.startTime,0);
  assert.equal(raw.profile_started_at_ms,0); assert.equal(raw.resource_timing_buffer_full,0);
  assert.equal(timing.raw_identity.resource_timing_buffer_full,0);
  assert(raw.time_origin_epoch_ms>0 && Number.isFinite(raw.time_origin_epoch_ms));
  assert.equal(raw.time_origin_epoch_ms,timing.browser.time_origin_epoch_ms); assert.equal(raw.time_origin_epoch_ms,timing.raw_identity.time_origin_epoch_ms);
  ordered(raw.first_row_ms,raw.window_ms,timing.browser.exported_at_ms);
  assert.deepEqual(raw.startup_script_paths.filter(p=>new URL(p,url).pathname==="/static/formatters.js"),[route.path]);
  return {slot:slot.id,role:slot.role,run:prior.run,nonce,url,asset:doc.origin+route.path,bytes:route.bytes,sha256:route.sha256,
    timeOrigin:raw.time_origin_epoch_ms,windowEnd:raw.window_ms,after:timing.browser.exported_at_ms,
    inputs:Object.fromEntries(Object.entries(files).map(([k,v])=>[k,sha(v)]))};
}
// Serialized into the *parsed formatter's context* after stock profile/timing export.
function inspectPage(url,asset,timeOrigin) {
  if(window!==top || location.href!==url || performance.timeOrigin!==timeOrigin) throw Error("PAGE_CHANGED");
  const tags=Array.from(document.scripts).filter(s=>s.src && new URL(s.src).pathname==="/static/formatters.js");
  const entries=performance.getEntriesByType("resource").filter(r=>r.initiatorType==="script" && new URL(r.name).pathname==="/static/formatters.js");
  if(tags.length!==1 || tags[0].src!==asset || tags[0].async || tags[0].defer || tags[0].type==="module" ||
      entries.length!==1 || entries[0].name!==asset) throw Error("RESOURCE_UNBOUND");
  const m=window.__metabrowserFormatterDiagnostic(), r=entries[0];
  return {url:location.href,top:window===top,origin:performance.timeOrigin,observed:performance.now(),tag:tags[0].src,resource:r.name,
    script:m.script_url,enter:m.module_enter_ms,exit:m.module_exit_ms,status:r.responseStatus,decoded:r.decodedBodySize,
    start:r.startTime,request:r.requestStart,headers:r.responseStart,end:r.responseEnd};
}
async function fetchFresh(url,asset,timeOrigin,size) {
  function matched() { return window===top && location.href===url && performance.timeOrigin===timeOrigin &&
    !navigator.serviceWorker?.controller; }
  if(!matched()) throw Error("PAGE_CHANGED");
  const start=performance.now(), wallStart=Date.now();
  const response=await fetch(asset,{cache:"no-store",redirect:"error",credentials:"omit",mode:"same-origin",signal:AbortSignal.timeout(2000)});
  if(!matched() || !response.ok || response.status!==200 || response.redirected || response.type!=="basic" ||
     response.url!==asset || !response.body) throw Error("FRESH_RESPONSE_UNBOUND");
  const reader=response.body.getReader(), data=new Uint8Array(size); let count=0;
  while(true) {
    const {value,done}=await reader.read(); if(done) break;
    if(count+value.length>size) {await reader.cancel(); throw Error("BODY_SIZE");}
    data.set(value,count); count+=value.length;
  }
  if(count!==size) throw Error("BODY_SIZE");
  const digest=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",data)),v=>v.toString(16).padStart(2,"0")).join("");
  if(!matched()) throw Error("PAGE_CHANGED");
  return {url:response.url,document_url:location.href,origin:performance.timeOrigin,status:response.status,redirected:response.redirected,
    type:response.type,bytes:count,sha256:digest,start,end:performance.now(),wall_start:wallStart,wall_end:Date.now()};
}
function check(c,observed) {
  const {browser,page,parsed,fresh}=observed;
  assert.deepEqual(browser,protocol.source.chrome);
  verifyContext(c,observed);
  for(const name of ["tag","resource","script"]) assert.equal(page[name],c.asset);
  assert.equal(parsed.url,c.asset); assert.equal(parsed.sha256,c.sha256); assert.equal(parsed.bytes,c.bytes);
  assert.equal(page.url,c.url); assert.equal(page.origin,c.timeOrigin); assert.equal(page.status,200); assert.equal(page.decoded,c.bytes);
  ordered(page.start,page.request,page.headers,page.end,page.enter,page.exit,c.windowEnd,c.after,page.observed,fresh.start,fresh.end);
  assert.equal(fresh.url,c.asset); assert.equal(fresh.document_url,c.url); assert.equal(fresh.origin,c.timeOrigin);
  assert.equal(fresh.status,200); assert.equal(fresh.type,"basic"); assert.equal(fresh.redirected,false);
  assert.equal(fresh.bytes,c.bytes); assert.equal(fresh.sha256,c.sha256);
}
const hostStamp=()=>({epoch_ms:Date.now(),mono_ms:Number(process.hrtime.bigint())/1e6});
function verifyContext(c,{world,clock,page,parsed,fresh}) {
  assert.equal(world.replayed,true);assert.equal(world.before.url,c.url);assert.equal(world.before.top,true);
  assert.deepEqual(world.before,world.after);assert.match(world.before.frame,hex);assert.match(world.before.loader,hex);
  assert.equal(world.runtime.origin,new URL(c.url).origin);assert.equal(world.runtime.frame,world.before.frame);
  assert.equal(world.runtime.is_default,true);assert.match(world.runtime.unique,hex);
  assert(Number.isSafeInteger(world.runtime.id)&&world.runtime.id>0);assert.equal(world.runtime.id,world.script.id);
  assert.equal(world.script.frame,world.before.frame);assert.equal(world.script.is_default,true);
  assert.match(world.script.script_id,hex);assert.equal(parsed.script_id,world.script.script_id);assert.equal(page.top,true);
  assert.equal(world.page_context,world.runtime.unique);assert.equal(world.fresh_context,world.runtime.unique);
  const a=clock.send,b=clock.ack;ordered(a.mono_ms,b.mono_ms);ordered(a.epoch_ms,b.epoch_ms);
  assert(Math.abs((b.epoch_ms-a.epoch_ms)-(b.mono_ms-a.mono_ms))<=3,"HOST_CLOCK_SHIFT");
  ordered(a.epoch_ms-1,fresh.wall_start,fresh.wall_end,b.epoch_ms+1);
  for(const [epoch,offset] of [[fresh.wall_start,fresh.start],[fresh.wall_end,fresh.end]])
    assert(Math.abs(epoch-(c.timeOrigin+offset))<=2,"PAGE_HOST_CLOCK_MISMATCH");
}
async function observe(session,c,signal,stamp=hostStamp) {
  const base=await session.send("Browser.getVersion");
  const browser={product:base.product,revision:base.revision,jsVersion:base.jsVersion}; assert.deepEqual(browser,protocol.source.chrome);
  async function frame() {
    const f=(await session.send("Page.getFrameTree")).frameTree.frame;
    assert.equal(f.url,c.url); assert(!f.parentId && f.id && f.loaderId); return [f.id,f.loaderId];
  }
  const before=await frame(), ids=[],contexts=[];
  await session.send("Runtime.disable");
  session.on("Runtime.executionContextCreated",({context:p})=>{
    if(p.auxData?.frameId===before[0] && p.auxData.isDefault===true && contexts.length<2) contexts.push(p);
  });
  await session.send("Runtime.enable");
  assert.equal(contexts.length,1,"MAIN_DEFAULT_CONTEXT_UNBOUND");
  const main=contexts[0];
  assert(main.origin===new URL(c.url).origin && Number.isSafeInteger(main.id) && main.id>0 &&
    typeof main.uniqueId==="string" && main.uniqueId.length>0);
  session.on("Debugger.scriptParsed",p=>{if(p.url===c.asset && ids.length<2) ids.push(p);});
  await session.send("Debugger.enable");
  assert.equal(ids.length,1,"AMBIGUOUS_PARSED_SCRIPT");
  const {scriptId,executionContextId:contextId,executionContextAuxData:aux}=ids[0];
  assert(typeof scriptId==="string" && scriptId.length && contextId===main.id &&
    aux?.frameId===before[0] && aux.isDefault===true,"PARSED_WORLD_UNBOUND");
  async function evaluate(fn,args) {
    const result=await session.send("Runtime.evaluate",{uniqueContextId:main.uniqueId,expression:"("+fn.toString()+")(..."+JSON.stringify(args)+")",
      awaitPromise:true,returnByValue:true,userGesture:false,timeout:3000});
    assert(!result.exceptionDetails && result.result?.value,"PAGE_EVIDENCE_REFUSED"); return result.result.value;
  }
  const page=await evaluate(inspectPage,[c.url,c.asset,c.timeOrigin]);
  const source=(await session.send("Debugger.getScriptSource",{scriptId})).scriptSource;
  assert.equal(typeof source,"string");const parsed={url:c.asset,script_id:sha(scriptId),bytes:Buffer.byteLength(source),sha256:sha(source)};
  assert.equal(parsed.sha256,c.sha256); assert.equal(page.script,c.asset); ordered(c.after,page.observed);
  signal?.throwIfAborted();
  const send=stamp(), fresh=await evaluate(fetchFresh,[c.url,c.asset,c.timeOrigin,c.bytes]),ack=stamp();
  const after=await frame();assert.deepEqual(after,before);assert.equal(ids.length,1);assert.equal(contexts.length,1);
  const frameProof=([id,loader])=>({frame:sha(id),loader:sha(loader),url:c.url,top:true});
  const unique=sha(main.uniqueId);
  const world={replayed:true,before:frameProof(before),after:frameProof(after),
    runtime:{id:main.id,unique,frame:sha(main.auxData.frameId),is_default:main.auxData.isDefault,origin:main.origin},
    script:{id:contextId,script_id:sha(scriptId),frame:sha(aux.frameId),is_default:aux.isDefault},
    page_context:unique,fresh_context:unique};
  const result={browser,page,parsed,fresh,world,clock:{send,ack}};check(c,result);return result;
}
function inputFiles(output) {
  const dir=path.dirname(output), id=path.basename(output,".json"), stem=path.join(dir,id);
  return {slot:id,files:{raw:fs.readFileSync(output),timing:fs.readFileSync(path.join(dir,"timing",id+".json")),
    pending:fs.readFileSync(stem+".pending.json"),pre:fs.readFileSync(stem+".formatter-pre-install.json")}};
}
async function retain(session,options) {
  let result,timer;const abort=new AbortController();
  try {
    const input=inputFiles(options.output), c=capture(input.slot,options.url,input.files);
    const observed=await Promise.race([observe(session,c,abort.signal),new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error()),5500);})]);
    result={status:"observed",capture:c,observed};
  } catch {result={status:"unavailable"};} finally {abort.abort();clearTimeout(timer);}
  fs.writeFileSync(options.output+".formatter-served.json",JSON.stringify(result)+"\n",{flag:"wx",mode:0o600});
}
function verify(slot,url,files,post,receipt,recordFiles) {
  const c=capture(slot,url,files);assert.equal(receipt.status,"observed");assert.deepEqual(c,receipt.capture);
  check(c,receipt.observed);const second=phaseReceipt(post,"post");
  assert.deepEqual(second.run,c.run); assert.deepEqual(second.install,parse(files.pre).install,"RECORD_TIME_INSTALL_DIFFERS");
  const arm=parse(recordFiles.arm),record=parse(recordFiles.record),pending=parse(files.pending);
  assert.equal(arm.id,c.slot);assert.equal(arm.nonce,c.nonce);assert.equal(arm.role,c.role);assert.equal(arm.raw_path,c.slot+".json");
  assert.equal(arm.raw_sha256,c.inputs.raw);assert.equal(arm.record_stdout_path,c.slot+".record.stdout");assert.equal(arm.record_stderr_path,c.slot+".record.stderr");
  assert(Number.isSafeInteger(record.code) && record.code>=0 && record.code===arm.record_exit && record.signal===null && record.cleanup.group_gone===true);
  assert.equal(arm.capture_exit,0);
  ordered(arm.started_epoch_ms,parse(files.pre).started_epoch_ms,parse(files.pre).finished_epoch_ms,pending.server_spawned_epoch_ms,
    c.timeOrigin,receipt.observed.clock.ack.epoch_ms,arm.finished_epoch_ms,second.started_epoch_ms);
  assert(second.started_epoch_ms>=Math.ceil(c.timeOrigin+receipt.observed.fresh.end),"POST_BEFORE_FRESH_FETCH");

  assert.deepEqual(second.bound_capture,{nonce:c.nonce,raw_sha256:c.inputs.raw,observation_sha256:sha(JSON.stringify(receipt)+"\n"),arm_sha256:sha(recordFiles.arm),record_sha256:sha(recordFiles.record)});
  return {slot,role:c.role,nonce:c.nonce,pre_sha256:c.inputs.pre,post_sha256:sha(post),raw_sha256:c.inputs.raw,
    stock_admission:"separate",executed_and_served_sha256:c.sha256,asset_url:c.asset};
}
module.exports={capture,observe,verify,retain,inputFiles,inspectPage,fetchFresh};
if(require.main===module) {
  assert.equal(process.argv.length,3,"expected path to slot's stock profile");
  const output=process.argv[2], {slot,files}=inputFiles(output);
  const post=fs.readFileSync(path.join(path.dirname(output),slot+".formatter-post-install.json"));
  const report=parse(fs.readFileSync(output+".formatter-served.json"));
  const stem=path.join(path.dirname(output),slot);
  const recordFiles={arm:fs.readFileSync(stem+".arm.json"),record:fs.readFileSync(stem+".record.process.json")};
  process.stdout.write(JSON.stringify(verify(slot,parse(files.pending).url,files,post,report,recordFiles))+"\n");
}
