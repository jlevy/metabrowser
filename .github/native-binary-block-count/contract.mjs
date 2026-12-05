import assert from 'node:assert/strict';
import {validateNative,EXPERIMENT} from './native-receipts.mjs';
export {EXPERIMENT};
export const CASE='binary-32mib';
export const EXPECTED_BYTES=[1048576,2097152,4194304,8388608,16777216,25165824,33554432];
export function requireHosted(env=process.env,platform=process.platform){
 assert.equal(platform,'darwin');for(const[k,v]of Object.entries({GITHUB_ACTIONS:'true',RUNNER_ENVIRONMENT:'github-hosted',RUNNER_OS:'macOS',CI:'true',MB_NATIVE_FOREGROUND_EXPERIMENT:EXPERIMENT}))assert.equal(env[k],v,k);
 assert(!env.GITHUB_TOKEN&&!env.GH_TOKEN,'capture inherits no GitHub credentials');
}
const finite=(x,label)=>assert(Number.isFinite(x)&&x>=0,label);
export function validateRecord(record,arm){
 assert(!record.capture_error&&!record.foreground_refusal,'capture failure');
 validateNative(record.foreground_experiment,{condition:'confirmed',slot:arm.id});
 assert.equal(record.engine?.name,'WKWebView');assert.equal(record.engine.webkit_bundle_version,'21624.5.1.11.3');assert.equal(record.engine.occlusion_detection_disabled,true);
 assert(Number.isInteger(record.web_process_pid)&&record.web_process_pid>0);
 const e=record.environment;assert.equal(e.visibility,'visible');assert.equal(e.visibility_at_end,'visible');assert.deepEqual(e.viewport,{width:1200,height:820});assert.equal(e.device_pixel_ratio,1);
 const result=record.result,d=result.block_count_diagnostic;
 assert.equal(record.case,'binary');assert.equal(result.clicks.length,6);assert.equal(result.readout,'Showing 32.0 MB of 32.0 MB.');assert.equal(result.accent_dropped,true);
 assert.equal(d?.schema,'binary-block-count-dom/v1');assert.equal(d.arm,arm.arm);assert.equal(d.lines_per_block,arm.arm==='A'?128:256);assert.equal(d.post_timing,true);assert.deepEqual(d.errors,[]);
 finite(d.page_time_origin,'page clock');assert(d.page_time_origin>0);
 const url=new URL(d.page_url);assert.equal(url.protocol,'http:');assert.equal(url.hostname,'127.0.0.1');assert.equal(url.pathname,'/view/binary-32mib.bin');assert.equal(url.search,'');
 assert.equal(d.blocks,result.blocks);assert.equal(d.line_counts.length,d.blocks);assert(d.line_counts.every(x=>Number.isInteger(x)&&x>0&&x<=d.lines_per_block));assert(d.line_counts.includes(d.lines_per_block));
 assert.equal(d.lines,d.line_counts.reduce((a,b)=>a+b,0));assert.equal(d.canonical_characters,d.literal_dom_characters+d.blocks-1);
 assert.equal(d.nodes.text_characters,d.literal_dom_characters);assert(d.nodes.elements>=d.blocks&&d.nodes.text_nodes>=d.blocks);
 assert.match(d.canonical_sha256,/^[a-f0-9]{64}$/);assert(d.canonical_utf8_bytes>=d.canonical_characters&&d.canonical_characters>33554432);
 assert.equal(d.geometry.length,3);assert.deepEqual(d.geometry.map(x=>x.index),[0,Math.floor(d.blocks/2),d.blocks-1]);
 for(const g of d.geometry){assert.equal(g.lines,d.line_counts[g.index]);assert.equal(g.selected,true);assert.equal(g.content_visibility,'auto');assert(!/\bsize\b/.test(g.contain));finite(g.size_error_px,'geometry');assert(g.size_error_px<=1);assert(g.text_height<=g.height+1);assert.equal(g.expected_height,g.lines*g.line_height);assert(Math.abs(g.height-g.expected_height)<=1);}
 const f=d.find;assert.equal(f.api,'window.find');assert.equal(f.available,true);assert.equal(f.found,true);assert.equal(f.error,null);assert.equal(f.initial.initially_offscreen,true);assert(f.initial.target.top>=f.initial.host.bottom);
 assert.deepEqual(f.checkpoints.map(x=>x.checkpoint),['immediate','frame-1','frame-2','frame-4']);
 let at=f.initial.at_ms;for(const p of f.checkpoints){finite(p.at_ms,'find clock');assert(p.at_ms>=at);at=p.at_ms;assert.equal(p.selected,true);if(p.checkpoint!=='immediate'){assert.equal(p.revealed,true);assert(p.selection&&p.selection.top<p.host.bottom&&p.selection.bottom>p.host.top);}}
 assert.equal(result.scroll.samples.length,5);assert.deepEqual(result.scroll.samples.map(x=>x.to),[0.5,1,0.25,0.75,0]);for(const p of result.scroll.samples)finite(p.work_ms,'scroll');
 finite(d.scroll_height,'scroll height');assert(d.scroll_height>result.scroll.client_height);assert(Math.abs(d.scroll_height-result.scroll.scroll_height)<=1,'postcheck changed scroll geometry');
 const stages=[result.open,...result.clicks];let count=0;
 for(const[i,s]of stages.entries()){
  for(const key of ['dom_ms','layout_ms','frame_ms','after_response_ms','dom_to_force_ms','force_layout_ms','loaded'])finite(s[key],key);
  assert(s.dom_ms<=s.layout_ms&&s.layout_ms<=s.frame_ms);assert(Math.abs(s.layout_ms-s.dom_ms-s.dom_to_force_ms-s.force_layout_ms)<=2);
  assert.equal(s.diagnostic_readout,`Showing ${(EXPECTED_BYTES[i]/1048576).toFixed(1)} MB of 32.0 MB.`);
  assert(s.loaded>count);if(i)assert.equal(s.added,s.loaded-count);count=s.loaded;
 }
 assert.equal(count,d.blocks);return d;
}
export function validatePairSemantics(a,b){
 const da=validateRecord(a.record,a),db=validateRecord(b.record,b);
 assert.equal(a.arm,'A');assert.equal(b.arm,'B');
 for(const key of ['canonical_sha256','canonical_characters','canonical_utf8_bytes','lines'])assert.equal(da[key],db[key],`paired ${key}`);
 assert(Math.abs(da.scroll_height-db.scroll_height)<=1,'paired scroll geometry differs');
 // Partial chunk-ending blocks make exact halving unnecessary; each arm must
 // retain the same ordered text, while B materially reduces the block roster.
 assert(db.blocks<da.blocks&&db.blocks>=da.blocks/2-7&&db.blocks<=da.blocks/2+7,'treatment did not halve block population');
 return {da,db};
}
export function comparePair(a,b){
 const {da,db}=validatePairSemantics(a,b);
 const stage=(x,i)=>[x.record.result.open,...x.record.result.clicks][i];
 const finalA=stage(a,6),finalB=stage(b,6);
 return {a:a.id,b:b.id,final_force_ms:{A:finalA.force_layout_ms,B:finalB.force_layout_ms},ratio:finalA.force_layout_ms>0?finalB.force_layout_ms/finalA.force_layout_ms:null,
  stages:Array.from({length:7},(_,i)=>({index:i,A:stage(a,i),B:stage(b,i)})),scroll:{A:a.record.result.scroll,B:b.record.result.scroll},dom:{A:da,B:db}};
}
export function summarize(campaign){
 const errors=[];if(campaign.integrity_ok!==true)errors.push('host integrity refused');if(!campaign.finished)errors.push('host not completed');if(campaign.final_corpus_verified!==true)errors.push('final corpus verification missing');
 const planned=[{id:'warmup',pair:null,warmup:true,arms:['A','B']},...Array.from({length:6},(_,i)=>({id:`pair-${i+1}`,pair:i+1,warmup:false,arms:i%2?['B','A']:['A','B']}))];
 try{assert.deepEqual(campaign.units.map(u=>({id:u.id,pair:u.pair,warmup:u.warmup,arms:u.arms.map(a=>a.arm)})),planned);for(const u of campaign.units)for(const a of u.arms)assert.equal(a.id,`${u.id}-${a.arm}`);}catch{errors.push('fixed schedule identity mismatch');}
 const pairs=[];
 for(const unit of campaign.units){
  for(const arm of unit.arms){if(arm.status!=='captured'||arm.error||arm.cleanup_errors?.length||arm.admission_errors?.length)errors.push(`${arm.id}: incomplete or refused`);try{validateRecord(arm.record,arm);}catch(error){errors.push(`${arm.id}: ${error.message}`);}}
  if(unit.warmup){try{validatePairSemantics(unit.arms.find(x=>x.arm==='A'),unit.arms.find(x=>x.arm==='B'));}catch(error){errors.push(`warmup semantics: ${error.message}`);}continue;}
  try{const A=unit.arms.find(x=>x.arm==='A'),B=unit.arms.find(x=>x.arm==='B');assert(A.status==='captured'&&B.status==='captured'&&!A.error&&!B.error);assert.deepEqual(A.admission_errors,[]);assert.deepEqual(B.admission_errors,[]);pairs.push({pair:unit.pair,order:unit.arms.map(x=>x.arm).join(''),...comparePair(A,B)});}catch(error){errors.push(`pair ${unit.pair}: ${error.message}`);}
 }
 const complete=errors.length===0&&pairs.length===6;
 const median=xs=>{const s=xs.toSorted((a,b)=>a-b);return(s[2]+s[3])/2;};
 return {schema:1,diagnostic_only:true,complete,status:complete?'complete_diagnostic':'incomplete_or_refused',errors,retained_pairs:pairs,
  median_final_force_ratio:complete&&pairs.every(p=>p.ratio!==null)?median(pairs.map(p=>p.ratio)):null,
  release_verdict:'unchanged; this is not native or CLI qualification'};
}
