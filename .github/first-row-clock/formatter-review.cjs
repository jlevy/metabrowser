"use strict";
const fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict"),crypto=require("node:crypto");
const {urls}=require("./formatter-observe.cjs"),{roster,admission}=require("./review.cjs"),{stockInputs}=require("./main-review.cjs"),assets=require("./formatter-assets.json"),manifest=require("./manifest.json");
const read=f=>JSON.parse(fs.readFileSync(f)),hash=b=>crypto.createHash("sha256").update(b).digest("hex");
function seq(...v){assert(v.every((n,i)=>Number.isFinite(n)&&n>=0&&(!i||n>=v[i-1])));}
function view(receipt,url,side,raw){
 const allowed=urls(url),p=receipt.page;assert(p);assert.deepEqual(receipt.browser,require("../statistical-diagnostic/pins.json").browser);assert.deepEqual(side.errors,[]);assert.equal(side.requested_url,url);assert.equal(side.browser.document_url,url);assert.equal(side.browser.navigation.length,1);assert.equal(side.browser.navigation[0].name,url);assert.equal(side.browser.navigation[0].type,"navigate");
 assert.equal(p.url,url);assert.equal(p.time_origin,side.browser.time_origin_epoch_ms);assert.equal(p.time_origin,raw.time_origin_epoch_ms);assert(p.time_origin>0);
 assert(Number.isInteger(p.buffered_frames)&&p.buffered_frames>=0&&p.buffered_frames<200);assert.equal(raw.resource_timing_buffer_full,0);assert.deepEqual(Object.keys(p.assets).sort(),Object.keys(assets).sort());assert.deepEqual(Object.keys(receipt.source).sort(),Object.keys(assets).sort());
 // This fixed cold-start capture never resets the stock profiler. Its timestamps start at navigation.
 assert.equal(raw.profile_started_at_ms,0,"COLD_START_WINDOW_REQUIRED");seq(raw.window_ms);assert(raw.window_ms>0);const end=raw.window_ms;seq(raw.first_row_ms,end);seq(p.export_at_ms);assert(p.export_at_ms>=end-1);
 const result={};for(const [key,asset]of Object.entries(assets)){
  const src=receipt.source[key],v=p.assets[key],r=v.resource;
  assert.equal(v.tag_url,allowed[key]);assert.equal(v.resource_url,allowed[key]);assert.equal(src.sha256,asset.sha256);assert.equal(src.bytes,asset.bytes);assert.equal(r.status,200);assert.equal(r.decoded_bytes,asset.bytes);seq(r.start_ms,r.request_ms,r.headers_ms,r.end_ms,end);
  assert.equal(raw.startup_script_paths.filter(x=>new URL(x,url).href===allowed[key]).length,1);
  assert(Array.isArray(v.scripts)&&v.scripts.length<=32);let prev=-1;
  const scripts=v.scripts.map(s=>{
   assert.equal(s.source_url,allowed[key]);assert.equal(s.invoker_url,allowed[key]);assert.equal(s.invoker_type,"classic-script");assert.equal(s.window_attribution,"self");
   const finish=s.script_start_ms+s.script_duration_ms;seq(s.frame_start_ms,s.script_start_ms,finish);assert(s.script_start_ms>=r.start_ms-1&&finish<=end+1);assert(Number.isFinite(s.frame_duration_ms)&&s.frame_duration_ms>0);
   assert(finish<=s.frame_start_ms+s.frame_duration_ms+1);assert(finish<=p.export_at_ms+1);
   seq(s.pause_ms,s.script_duration_ms);seq(s.forced_style_layout_ms,s.script_duration_ms);assert(s.script_start_ms>=prev);prev=s.script_start_ms;
   if(s.execution_start_ms!==0)seq(s.script_start_ms,s.execution_start_ms,finish);
   return {...s,script_end_ms:finish,execution_boundary_observed:s.execution_start_ms!==0,
    start_to_execution_ms:s.execution_start_ms===0?null:s.execution_start_ms-s.script_start_ms,
    execution_to_end_ms:s.execution_start_ms===0?null:finish-s.execution_start_ms,
    relative_to_stock_row:finish<raw.first_row_ms-0.5?"before":s.script_start_ms>raw.first_row_ms+0.5?"after":"overlaps_or_rounds_to_row"};
  });
  result[key]={script_sha256:src.sha256,resource:r,scripts,status:scripts.length?"buffered_classic_script":"no_matching_buffered_entry"};
 }
 const labels={};for(const name of ["renderTreeNodes:root","renderFile:folder","fileNavigation:selectToReady"]){
  const matches=raw.label_totals.filter(x=>x.label===name);assert(matches.length<=1);if(!matches.length){labels[name]=null;continue;}
  const x=matches[0];seq(x.first_duration_ms,x.first_end_ms,end);labels[name]={end_ms:x.first_end_ms,duration_ms:x.first_duration_ms};
 }assert.equal(labels["renderTreeNodes:root"]?.end_ms,raw.first_row_ms);return {assets:result,stock_marks:labels};
}
function main(dir){
 const out={experiment:manifest.experiment,stock_admitted:false,hard_gate_failed:null,status:"incomplete",release_authorized:false};let valid=false;
 try{
  const c=read(path.join(dir,"campaign.json")),arms=roster(c,"pilot");assert.equal(c.schedule_sha256,manifest.schedule_sha256);assert.equal(arms.length,1);
  const a=arms[0],stem=path.join(dir,a.id);out.stock_status=a.status;out.capture_exit=a.capture_exit;out.record_exit=a.record_exit;assert.deepEqual(read(stem+".arm.json"),a);
  out.observer_receipt_present=fs.existsSync(stem+".json.formatter.json");
  if(a.status!=="admitted"){out.status="stock_refused_or_not_run";throw Error();}
  const p=read(stem+".pending.json"),side=read(path.join(dir,"timing",a.id+".json"));assert.equal(a.capture_exit,0);
  const bytes=fs.readFileSync(stem+".json"),raw=JSON.parse(bytes),pins=require("../statistical-diagnostic/pins.json");assert.equal(hash(bytes),a.raw_sha256);assert.equal(hash(bytes),side.raw_profile_sha256);assert.equal(p.label,"clock-held-ordinary");
  const ledger=fs.readFileSync(path.join(dir,"stock-ledger.jsonl"),"utf8").trim().split("\n").map(JSON.parse).filter(x=>x.measurement_run_id===a.nonce);assert.deepEqual(ledger,[a.ledger_row]);assert.equal(ledger[0].label,p.label);
  admission(a,p,raw,side,pins);stockInputs(raw,a.ledger_row,a.hard_gate_failed);out.stock_admitted=true;out.first_row_ms=raw.first_row_ms;out.hard_gate_failed=a.hard_gate_failed;
  assert.equal(c.status,"completed");assert.equal(c.integrity_ok,true);assert.deepEqual(c.host_identity.chrome,pins.browser);assert.deepEqual(read(stem+".clock-setup.json"),{id:a.id,nonce:a.nonce,role:"held",kind:"ordinary",driver_sha256:manifest.observation.new_driver_sha256,verbose_server:false,observer_cell:null,cdp_output_set:false,netlog_output_set:false});
  const rec=read(stem+".json.formatter.json");if(rec.error){const allow=["CHROME_IDENTITY","PAGE_TIMING_UNAVAILABLE","SCRIPT_ID_AMBIGUOUS","SCRIPT_CONTEXT_MISMATCH","PARSED_SOURCE_MISMATCH","CDP_DEADLINE"];out.observer_error=allow.includes(rec.error)?rec.error:"FORMATTER_OBSERVATION_UNAVAILABLE";throw Error();}out.observation=view(rec,p.url,side,raw);out.status=out.observation.assets.formatter.scripts.length?"formatter_frame_observed":"no_matching_formatter_frame";valid=true;
 }catch{if(out.status==="incomplete")out.refusal="EVIDENCE_INCOMPLETE";}
 fs.writeFileSync(path.join(dir,"formatter-feasibility.json"),JSON.stringify(out,null,2)+"\n",{flag:"wx"});if(!valid)process.exitCode=1;
}
if(require.main===module)main(process.argv[2]);module.exports={view,main};
