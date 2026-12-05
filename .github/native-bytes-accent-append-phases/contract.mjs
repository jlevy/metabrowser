import assert from 'node:assert/strict';
import {validateNative,EXPERIMENT} from './native-receipts.mjs';
export {EXPERIMENT};
import fs from 'node:fs';
import {validateChunkReceipts} from './chunk-receipts.mjs';
import {validatePhases} from './phase-contract.mjs';
import {validateClock} from './clock-contract.mjs';
import {validateChromeReceipt} from './chrome-capture.mjs';
import {hostedIdentity} from './hosted-run.mjs';
export const config=JSON.parse(fs.readFileSync(new URL('./config.json',import.meta.url)));
export const SCHEDULE=JSON.parse(fs.readFileSync(new URL('./schedule.json',import.meta.url)));
export const caseSpec=name=>{const spec=config.cases[name];assert(spec,'unknown fixture');return spec;};
export function requireHosted(env=process.env,platform=process.platform){
 assert.equal(platform,'darwin');for(const[k,v]of Object.entries({GITHUB_ACTIONS:'true',RUNNER_ENVIRONMENT:'github-hosted',RUNNER_OS:'macOS',CI:'true',MB_NATIVE_FOREGROUND_EXPERIMENT:EXPERIMENT}))assert.equal(env[k],v,k);
 assert(!env.GITHUB_TOKEN&&!env.GH_TOKEN,'capture inherits no GitHub credentials');
}
const finite=(x,label)=>assert(Number.isFinite(x)&&x>=0,label);
export function validateRecord(record,arm){
 const spec=caseSpec(arm.case);assert.equal(arm.engine,'webkit');
 assert(!record.capture_error&&!record.foreground_refusal,'capture failure');
 if(arm.engine==='webkit'){
  validateNative(record.foreground_experiment,{condition:'confirmed',slot:arm.id});
  assert.equal(record.engine?.name,'WKWebView');assert.equal(record.engine.webkit_bundle_version,config.expected.webkit);assert.equal(record.engine.macos,'26.7.2');assert.equal(record.engine.occlusion_detection_disabled,true);
  assert(Number.isInteger(record.web_process_pid)&&record.web_process_pid>0);
 }else{validateChromeReceipt(record.chrome_process);assert.equal(record.engine?.name,'Chrome');for(const k of ['product','revision','jsVersion'])assert.equal(record.engine[k],config.expected.chrome[k],k);}
 const e=record.environment;assert.equal(e.visibility,'visible');assert.equal(e.visibility_at_end,'visible');assert.deepEqual(e.viewport,{width:1200,height:820});assert.equal(e.device_pixel_ratio,1);
 const result=record.result,d=result.block_count_diagnostic;
 assert(!d?.error,'Bytes postcheck refused: '+d?.error);
 assert.equal(record.case,'binary');assert.equal(result.clicks.length,spec.stages.length-1);assert.equal(result.readout,`Showing ${(spec.bytes/1048576).toFixed(1)} MB of ${(spec.bytes/1048576).toFixed(1)} MB.`);assert.equal(result.accent_dropped,spec.accent_dropped);
 assert.equal(d?.schema,'binary-block-count-dom/v1');assert.equal(d.arm,arm.arm);assert.equal(d.lines_per_block,128);assert.equal(d.post_timing,true);assert.deepEqual(d.errors,[]);
 finite(d.page_time_origin,'page clock');assert(d.page_time_origin>0);
 const url=new URL(d.page_url);assert.equal(url.protocol,'http:');assert.equal(url.hostname,'127.0.0.1');assert.equal(url.pathname,`/view/${arm.case}.bin`);assert.equal(url.search,'');
 validateChunkReceipts(result,d,spec,arm.case);
 assert.equal(d.blocks,result.blocks);assert.equal(d.line_counts.length,d.blocks);assert(d.line_counts.every(x=>Number.isInteger(x)&&x>0&&x<=d.lines_per_block));assert(d.line_counts.includes(d.lines_per_block));
 assert.equal(d.lines,d.line_counts.reduce((a,b)=>a+b,0));assert.equal(d.canonical_characters,d.literal_dom_characters+d.blocks-1);
 assert.equal(d.nodes.text_characters,d.literal_dom_characters);assert(d.nodes.elements>=d.blocks&&d.nodes.text_nodes>=d.blocks);
 assert.match(d.canonical_sha256,/^[a-f0-9]{64}$/);assert(d.canonical_utf8_bytes>=d.canonical_characters&&d.canonical_characters>spec.bytes);
 assert.equal(d.geometry.length,3);assert.deepEqual(d.geometry.map(x=>x.index),[0,Math.floor(d.blocks/2),d.blocks-1]);
 for(const g of d.geometry){assert.equal(g.lines,d.line_counts[g.index]);assert.equal(g.selected,true);assert.equal(g.content_visibility,'auto');assert(!/\bsize\b/.test(g.contain));finite(g.size_error_px,'geometry');assert(g.size_error_px<=1);assert(g.text_height<=g.height+1);assert.equal(g.expected_height,g.lines*g.line_height);assert(Math.abs(g.height-g.expected_height)<=1);}
 assert.equal(d.scope,'layout-only');assert.equal(d.find,undefined);assert.equal(d.accent_find,undefined);
 validateClock(d.document_clock,d.document_clock,d.page_url);validateClock(d.clock_end,d.document_clock,d.page_url);assert.equal(d.page_time_origin,d.document_clock.sampled_time_origin);assert(d.clock_end.at_ms>=d.document_clock.at_ms);
 for(const clock of [result.layout_scroll_start,result.layout_scroll_end])validateClock(clock,d.document_clock,d.page_url);
 assert(result.layout_scroll_start.at_ms>=result.clicks.at(-1).diagnostic_clock.frame_ms&&result.layout_scroll_end.at_ms>=result.layout_scroll_start.at_ms&&d.document_clock.at_ms>=result.layout_scroll_end.at_ms);
 const semantic=d.semantics;assert.equal(semantic?.schema,'binary-cross-semantics/v1');const ac=semantic.accent;
 assert.deepEqual(semantic.rendered_payload,{bytes:spec.bytes,sha256:spec.sha256},'rendered bytes differ from the stock fixture');
 assert.equal(ac.tokens_valid,true);assert.match(ac.coverage_sha256,/^[a-f0-9]{64}$/);
 for(const key of ['span_count','characters','range_count'])assert(Number.isSafeInteger(ac[key])&&ac[key]>=0);
 if(spec.accent_dropped){assert.equal(ac.span_count,0);assert.equal(ac.characters,0);assert.equal(ac.range_count,0);assert.equal(ac.selection,null);}
 else{assert(ac.span_count>0&&ac.characters>0&&ac.range_count>0);assert.equal(ac.selection?.selected,true);assert.match(ac.selection.text,/^(?:‹[0-9A-F]{2}›)+$/);}
 assert.deepEqual(semantic.boundaries.map(x=>x.line),[256,512,768]);for(const b of semantic.boundaries){assert.equal(b.valid,true);assert.equal(b.range_text,b.expected);assert(typeof b.expected==='string'&&b.expected.length>0&&b.expected.length<=32);assert(Number.isInteger(b.tail_chars)&&b.tail_chars>0&&b.tail_chars<=16);assert(b.selected_text===b.expected||b.selected_text===b.expected.slice(0,b.tail_chars)+'\n'+b.expected.slice(b.tail_chars));}
 assert.match(arm.expected_module_path,/^\/plugin-static\/binary\/@[a-f0-9]{16}\/bytes-view\.js$/);
 const module=semantic.module,mu=new URL(module.url);assert.equal(mu.origin,url.origin);assert.equal(mu.pathname,arm.expected_module_path);assert.equal(mu.search,'');assert.equal(mu.hash,'');assert.equal(module.fresh_status,200);assert.equal(module.after_stock_timing,true);
 for(const [proof,minimum]of [[result.open.module_proof,result.open.diagnostic_clock.frame_ms],[module.executed_proof,result.clicks.at(-1).diagnostic_clock.frame_ms]]){
  assert.equal(proof?.schema,'executing-bytes-module/v1');assert.equal(proof.url,module.url);assert.equal(proof.expected_path,arm.expected_module_path);assert.equal(proof.source,'import.meta.url');assert.equal(proof.page_time_origin,d.page_time_origin);validateClock(proof.document_clock,d.document_clock,d.page_url);finite(proof.checked_at_ms,'module proof clock');assert(proof.checked_at_ms>=minimum&&proof.checked_at_ms>=proof.document_clock.at_ms&&proof.checked_at_ms<=d.clock_end.at_ms);
 }
 assert.equal(module.fresh_sha256,config.binary_overlay_sha256);assert(Number.isSafeInteger(module.fresh_bytes)&&module.fresh_bytes>0&&module.fresh_bytes<=100000);
 assert.equal(module.resource_count,module.resources.length);assert(module.resource_count>=0&&module.resource_count<=64);for(const r of module.resources){assert.equal(r.url,module.url);finite(r.start_ms,'module start');finite(r.response_end_ms,'module end');assert(r.start_ms<=r.response_end_ms);}
 assert.equal(result.scroll.samples.length,5);assert.deepEqual(result.scroll.samples.map(x=>x.to),[0.5,1,0.25,0.75,0]);for(const p of result.scroll.samples)finite(p.work_ms,'scroll');
 finite(d.scroll_height,'scroll height');assert(d.scroll_height>result.scroll.client_height);assert(Math.abs(d.scroll_height-result.scroll.scroll_height)<=1,'postcheck changed scroll geometry');
 const stages=[result.open,...result.clicks];let count=0;
 for(const[i,s]of stages.entries()){
  for(const key of ['dom_ms','layout_ms','frame_ms','after_response_ms','response_to_dom_ms','dom_to_force_ms','force_layout_ms','loaded'])finite(s[key],key);
  assert(s.dom_ms<=s.layout_ms&&s.layout_ms<=s.frame_ms);assert(Math.abs(s.layout_ms-s.dom_ms-s.dom_to_force_ms-s.force_layout_ms)<=2);
  assert.equal(s.diagnostic_readout,`Showing ${spec.stages[i].toFixed(1)} MB of ${(spec.bytes/1048576).toFixed(1)} MB.`);
  assert(s.loaded>count);if(i)assert.equal(s.added,s.loaded-count);count=s.loaded;
 }
 assert.equal(count,d.blocks);validatePhases(record,arm);return d;
}
export function validatePairSemantics(a,b){
 const da=validateRecord(a.record,a),db=validateRecord(b.record,b);
 assert.equal(a.arm,'A');assert.equal(b.arm,'B');assert.equal(a.case,b.case);assert.equal(a.engine,b.engine);
 for(const key of ['canonical_sha256','canonical_characters','canonical_utf8_bytes','lines'])assert.equal(da[key],db[key],`paired ${key}`);
 assert(Math.abs(da.scroll_height-db.scroll_height)<=1,'paired scroll geometry differs');
 assert.deepEqual(da.semantics.accent,db.semantics.accent,'paired accent semantics differ');
 assert.deepEqual(da.semantics.boundaries,db.semantics.boundaries,'paired boundary selections differ');
 // Both observer conditions preserve the exact stock block roster and text.
 assert.equal(db.blocks,da.blocks,'both observer arms retain stock 128 blocks');assert.deepEqual(db.line_counts,da.line_counts);assert.deepEqual(db.nodes,da.nodes);
 return {da,db};
}
export function comparePair(a,b){
 const {da,db}=validatePairSemantics(a,b);
 const stage=(x,i)=>[x.record.result.open,...x.record.result.clicks][i];
 const last=caseSpec(a.case).stages.length-1,finalA=stage(a,last),finalB=stage(b,last);
 return {a:a.id,b:b.id,final_force_ms:{A:finalA.force_layout_ms,B:finalB.force_layout_ms},ratio:finalA.force_layout_ms>0?finalB.force_layout_ms/finalA.force_layout_ms:null,
  stages:Array.from({length:last+1},(_,i)=>({index:i,A:stage(a,i),B:stage(b,i)})),scroll:{A:a.record.result.scroll,B:b.record.result.scroll},dom:{A:da,B:db}};
}
export function inspectCampaign(campaign){
 const errors=[];
 let hostedRun=null;try{hostedRun=hostedIdentity(campaign);}catch(error){errors.push('hosted identity refused: '+error.message);}
 const spec=config.cases[campaign.case];
 if(!spec||campaign.corpora?.[campaign.case+'.bin']?.bytes!==spec.bytes||campaign.corpora?.[campaign.case+'.bin']?.sha256!==spec.sha256)errors.push('stock fixture payload identity refused');
 if(campaign.experiment!==config.experiment)errors.push('wrong experiment');
 if(!Array.isArray(campaign.cleanup_errors)||campaign.cleanup_errors.length)errors.push('campaign cleanup proof missing or failed');
 if(campaign.integrity_ok!==true)errors.push('host integrity refused');if(!campaign.finished)errors.push('host not completed');
 if(campaign.final_corpus_verified!==true)errors.push('final corpus verification missing');if(campaign.final_chrome_verified!==true)errors.push('final immutable Chrome proof missing');
 if(campaign.installed_overlay?.wheel_sha256!==config.product.wheel_sha256||campaign.installed_overlay?.overlay_sha256!==config.binary_overlay_sha256||campaign.installed_overlay?.all_other_package_files_unchanged!==true)errors.push('exact installed wheel binding missing');
 const stamp=campaign.module_stamp;if(stamp?.schema!=='binary-module-stamp/v1'||stamp.sha256!==config.binary_overlay_sha256||!/^[a-f0-9]{16}$/.test(stamp.stamp)||stamp.resource_path!==`/plugin-static/binary/@${stamp.stamp}/bytes-view.js`||stamp.derivation!=='installed StampedTree + plugin_asset_prefix')errors.push('installed production module stamp missing');
 const shard=SCHEDULE.shards.find(s=>s.id===campaign.shard_id);if(!shard||campaign.case!==shard.case)errors.push('unknown fixture shard');
 try{assert.deepEqual(campaign.units.map(u=>({id:u.id,pair:u.pair,warmup:u.warmup,engine:u.engine,arms:u.arms.map(a=>a.arm)})),shard.units);
  for(const u of campaign.units)for(const a of u.arms){assert.equal(a.id,`${u.id}-${a.arm}`);assert.equal(a.engine,u.engine);assert.equal(a.case,shard.case);assert.equal(a.expected_module_path,stamp.resource_path);}
 }catch{errors.push('fixed schedule identity mismatch');}
 const pairs=[],documentTokens=new Set(),serverSessions=new Set();
 for(const unit of campaign.units??[]){try{assert.match(unit.session.id,/^[a-f0-9-]{36}$/);assert(!serverSessions.has(unit.session.id));serverSessions.add(unit.session.id);assert(Number.isSafeInteger(unit.session.pid)&&unit.session.pid>1);assert.deepEqual(unit.session.cleanup_errors,[]);assert.equal(unit.session.closed,true);assert.equal(unit.session.served_binary_sha256,config.binary_overlay_sha256);const origin=new URL(unit.session.origin);assert.equal(origin.protocol,'http:');assert.equal(origin.hostname,'127.0.0.1');for(const arm of unit.arms){assert.equal(arm.server_session,unit.session.id);assert.equal(new URL(arm.record.result.block_count_diagnostic.page_url).origin,origin.origin);const token=arm.record.result.block_count_diagnostic.document_clock.token;assert(!documentTokens.has(token));documentTokens.add(token);}}catch{errors.push(unit.id+': fresh pair server/document isolation refused');}}

 for(const unit of campaign.units??[]){
  for(const arm of unit.arms){if(arm.status!=='captured'||arm.error||arm.cleanup_errors?.length||arm.admission_errors?.length)errors.push(`${arm.id}: incomplete or refused`);try{assert.deepEqual(arm.cleanup_errors,[]);assert.equal(arm.screen_locked,false);validateRecord(arm.record,arm);if(arm.engine==='chrome')assert.deepEqual(arm.chrome_process,arm.record.chrome_process,'separate process receipt differs');}catch(error){errors.push(`${arm.id}: ${error.message}`);}}
  const a=unit.arms.find(x=>x.arm==='A'),b=unit.arms.find(x=>x.arm==='B');
  if(unit.warmup){try{validatePairSemantics(a,b);}catch(error){errors.push(`${unit.engine} warmup semantics: ${error.message}`);}continue;}
  try{assert(a.status==='captured'&&b.status==='captured'&&!a.error&&!b.error);assert.deepEqual(a.admission_errors,[]);assert.deepEqual(b.admission_errors,[]);
   pairs.push({pair:unit.pair,engine:unit.engine,case:campaign.case,order:unit.arms.map(x=>x.arm).join(''),...comparePair(a,b)});
  }catch(error){errors.push(`${unit.engine} pair ${unit.pair}: ${error.message}`);}
 }
 for(const engine of ['webkit']){
  const records=(campaign.units??[]).filter(u=>u.engine===engine).flatMap(u=>u.arms.map(a=>a.record?.result?.block_count_diagnostic));
  if(new Set(records.filter(Boolean).map(d=>d.canonical_sha256)).size!==1)errors.push(`${engine}: rendered line identity differs across captures`);
 }
 return{errors,hostedRun,pairs};
}
export function summarize(campaign){
 const {errors,hostedRun,pairs}=inspectCampaign(campaign);
 const complete=errors.length===0&&pairs.length===6,median=xs=>{const s=xs.toSorted((a,b)=>a-b),i=s.length/2;return s.length===6?(s[i-1]+s[i])/2:null;};
 const engines={};
 for(const engine of ['webkit']){
  const cell=pairs.filter(p=>p.engine===engine),count=config.cases[campaign.case]?.stages.length??0;
  engines[engine]={retained_pairs:cell,median_final_force_ratio:complete&&cell.every(p=>p.ratio!==null)?median(cell.map(p=>p.ratio)):null,
   stages:complete?Array.from({length:count},(_,index)=>({index,loaded_mib:caseSpec(campaign.case).stages[index],
    metrics:Object.fromEntries(['force_layout_ms','dom_to_force_ms','after_response_ms','response_to_dom_ms','dom_ms','layout_ms','frame_ms'].map(metric=>[metric,{
     A:median(cell.map(p=>p.stages[index].A[metric])),B:median(cell.map(p=>p.stages[index].B[metric])),
     median_paired_difference:median(cell.map(p=>p.stages[index].B[metric]-p.stages[index].A[metric])),
     improved_pairs:cell.filter(p=>p.stages[index].B[metric]<p.stages[index].A[metric]).length,worsened_pairs:cell.filter(p=>p.stages[index].B[metric]>p.stages[index].A[metric]).length,
     median_B_over_A:cell.every(p=>p.stages[index].A[metric]>0)?median(cell.map(p=>p.stages[index].B[metric]/p.stages[index].A[metric])):null,
     median_A_over_B:cell.every(p=>p.stages[index].B[metric]>0)?median(cell.map(p=>p.stages[index].A[metric]/p.stages[index].B[metric])):null}]))})):[],
   scroll:complete?Array.from({length:5},(_,i)=>({to:cell[0].scroll.A.samples[i].to,A:median(cell.map(p=>p.scroll.A.samples[i].work_ms)),B:median(cell.map(p=>p.scroll.B.samples[i].work_ms)),
    median_paired_difference:median(cell.map(p=>p.scroll.B.samples[i].work_ms-p.scroll.A.samples[i].work_ms)),
    improved_pairs:cell.filter(p=>p.scroll.B.samples[i].work_ms<p.scroll.A.samples[i].work_ms).length,worsened_pairs:cell.filter(p=>p.scroll.B.samples[i].work_ms>p.scroll.A.samples[i].work_ms).length,
    median_B_over_A:cell.every(p=>p.scroll.A.samples[i].work_ms>0)?median(cell.map(p=>p.scroll.B.samples[i].work_ms/p.scroll.A.samples[i].work_ms)):null,
    median_A_over_B:cell.every(p=>p.scroll.B.samples[i].work_ms>0)?median(cell.map(p=>p.scroll.A.samples[i].work_ms/p.scroll.B.samples[i].work_ms)):null})):[]};
 }
 return {schema:1,experiment:config.experiment,case:campaign.case,hosted_run:hostedRun,diagnostic_only:true,complete,status:complete?'complete_diagnostic':'incomplete_or_refused',errors,
  retained_pairs:pairs,engines,append_phase_rows:complete?pairs.map(p=>({pair:p.pair,order:p.order,analysis:validatePhases(campaign.units.find(u=>u.pair===p.pair).arms.find(a=>a.arm==='B').record,campaign.units.find(u=>u.pair===p.pair).arms.find(a=>a.arm==='B'))})):[],find_verdict:'unmeasured; original Find guard unchanged',original_screen:'inconclusive; this separate mechanism study does not complete it',product_decision:'none; complete means retained layout-only attribution, not a recommendation',release_verdict:'unchanged; neither release qualified'};
}
