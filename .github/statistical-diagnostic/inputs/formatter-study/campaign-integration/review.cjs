"use strict";
const fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict");
const {scheduled,validatePage,sha}=require("./milestones.cjs");
const served=require("../served-asset-v2/served.cjs");
const stock=require("./stock-evidence.cjs");
function moduleMarks(formatter,servedPage){
  assert.equal(formatter.module_enter_ms,servedPage.enter,"MODULE_ENTRY_DIFFERS");
  assert.equal(formatter.module_exit_ms,servedPage.exit,"MODULE_EXIT_DIFFERS");
}
function slot(dir,id,hostReview,calibrate) {
  const stem=path.join(dir,id),file=stem+".json",read=s=>fs.readFileSync(s),obj=s=>JSON.parse(read(s));
  const arm=obj(stem+".arm.json");assert.equal(arm.id,id);
  const result={id,role:arm.role,stock:arm.status,hard_gate_failed:arm.status==="admitted"?arm.hard_gate_failed:null};
  if(fs.existsSync(file)){
    const bytes=read(file),r=JSON.parse(bytes);assert.equal(r.measurement_run_id,arm.nonce);
    if(arm.raw_sha256!=null)assert.equal(arm.raw_sha256,sha(bytes));
    if(arm.status==="admitted"){assert.equal(arm.raw_sha256,sha(bytes));stock.admitted(r,arm);}
    result.stock_profile=Object.fromEntries(stock.profileFields.map(k=>[k,r[k]??null]));
  }
  if(arm.status==="admitted")assert(fs.existsSync(file),"MISSING_ADMITTED_PROFILE");
  if(!fs.existsSync(file)||!fs.existsSync(file+".formatter-milestones.json"))return {...result,diagnostic:"missing_milestones"};
  const m=obj(file+".formatter-milestones.json");
  if(m.status!=="observed")return {...result,diagnostic:m.status==="partial"?"partial_milestones":"unavailable"};
  const pending=obj(stem+".pending.json"),target=scheduled({output:file,url:pending.url});
  assert.equal(arm.role,target.role);assert.equal(arm.nonce,target.nonce);
  const rawBytes=read(file),raw=JSON.parse(rawBytes),rb=read(file+".formatter-registration.json"),hb=read(file+".formatter-host.json"),host=JSON.parse(hb);
  assert.equal(sha(rawBytes),m.raw_sha256);assert.equal(sha(rb),m.registration_sha256);assert.equal(sha(hb),m.window_sha256);assert.deepEqual(m.target,target);
  const marks=validatePage(target,raw,m.page,JSON.parse(rb));assert.deepEqual(marks,m.marks);
  const serv=obj(file+".formatter-served.json");
  if(serv.status!=="observed")return {...result,diagnostic:"served_asset_unavailable",marks};
  const input=served.inputFiles(file),post=read(stem+".formatter-post-install.json");
  const proofs=served.verify(id,pending.url,input.files,post,serv,{arm:read(stem+".arm.json"),record:read(stem+".record.process.json")});
  moduleMarks(m.page.formatter,serv.observed.page);
  assert(serv.observed.page.observed>=m.page.at && serv.observed.clock.send.mono_ms>=host.after_end.mono_ms,"DEBUGGER_OR_FETCH_EARLY");
  const clock=hostReview.check(obj(stem+".clock.json"),obj(file+".input-clock.json"),rawBytes,host,calibrate);
  const formatter=m.page.formatter,horizon=hostReview.horizon(clock,m,(receipt,ctx)=>{
    assert.deepEqual(receipt.target,target);assert.equal(receipt.raw_sha256,sha(rawBytes));assert.equal(proofs.raw_sha256,receipt.raw_sha256);
    assert.equal(proofs.asset_url,target.asset);assert.equal(proofs.role,target.role);assert.equal(proofs.nonce,target.nonce);
    const binding={url:target.url,raw_sha256:receipt.raw_sha256,time_origin:receipt.page.origin,measurement_run_id:target.nonce};
    const authenticatedMarks=validatePage(target,raw,receipt.page,JSON.parse(rb));assert.deepEqual(authenticatedMarks,receipt.marks);
    return {binding,marks:authenticatedMarks};
  });
  return {...result,diagnostic:"bound_observations",asset:proofs,marks,host_horizon:horizon,locale:m.page.locale,platform:m.page.platform,
    durations_ms:{module:formatter.module_exit_ms-formatter.module_enter_ms,constructor:formatter.constructor_end_ms-formatter.constructor_begin_ms,first_use:formatter.first_use_end_ms-formatter.first_use_begin_ms},
    constructor:hostReview.interval(clock,formatter.constructor_begin_ms,formatter.constructor_end_ms),
    first_use:hostReview.interval(clock,formatter.first_use_begin_ms,formatter.first_use_end_ms),
    module:hostReview.interval(clock,formatter.module_enter_ms,formatter.module_exit_ms)};
}
module.exports={slot,moduleMarks};
