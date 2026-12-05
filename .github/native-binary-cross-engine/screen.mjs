import assert from 'node:assert/strict';import fs from 'node:fs';import path from 'node:path';import {createHash} from 'node:crypto';import {pathToFileURL} from 'node:url';
import {config,summarize} from './contract.mjs';
import {requireCommonHostedRun} from './hosted-run.mjs';
export function screen(summaries){
 const scope='Descriptive decision support only; not a release threshold change, merge authorization or qualification.';
 const names=Object.keys(config.cases),cases=new Set(summaries.map(s=>s.case));
 if(summaries.length!==3||cases.size!==3||names.some(n=>!cases.has(n))||summaries.some(s=>!s.complete))return{status:'inconclusive',scope,reasons:['All three exact fixture shards and all 84 captures must be admitted.'],summaries};
 let hostedRun;try{hostedRun=requireCommonHostedRun(summaries.map(s=>s.hosted_run));}catch(error){return{status:'inconclusive',scope,reasons:[error.message]};}
 const flags=[];
 for(const s of summaries)for(const [engine,cell]of Object.entries(s.engines)){
  const consider=(endpoint,m)=>{if(m.median_paired_difference>2&&m.median_paired_difference>0.1*m.A&&m.worsened_pairs>=4)flags.push({case:s.case,engine,endpoint,...m});};
  for(const stage of cell.stages)for(const [metric,values]of Object.entries(stage.metrics))consider(`stage-${stage.index}:${metric}`,values);
  for(const row of cell.scroll)consider(`scroll:${row.to}`,row);
 }
 const main=summaries.find(s=>s.case==='binary-32mib').engines.webkit,last=main.stages.at(-1).metrics.force_layout_ms;
 const replicated=main.median_final_force_ratio!==null&&main.median_final_force_ratio<=0.80&&last.improved_pairs>=5;
 const otherWk=summaries.filter(s=>s.case!=='binary-32mib').every(s=>{const m=s.engines.webkit.stages.at(-1).metrics.force_layout_ms;return m.B<=m.A;});
 const status=flags.length?'review_required':replicated&&otherWk?'supports_preparing_focused_fix':'does_not_support_fix';
 return{status,scope,hosted_run:hostedRun,replicated_webkit_32mib:replicated,other_webkit_final_medians_no_worse:otherWk,regression_flags:flags,summaries,
  rubric:{webkit_32mib_final_force_max_median_B_over_A:0.8,minimum_improved_pairs:5,regression_relative:0.1,regression_absolute_ms:2,minimum_worsened_pairs:4},
  release_verdict:'Original native and CLI holds unchanged. Any product change still requires focused tests, ordinary review and the unmodified full native gate.'};
}
export function screenCampaigns(campaigns){
 requireCommonHostedRun(campaigns); // Before any per-fixture summary is computed.
 return screen(campaigns.map(summarize));
}
if(process.argv[1]&&import.meta.url===pathToFileURL(path.resolve(process.argv[1])).href){
 assert.equal(process.argv.length,5,'pass exactly three authenticated artifact member directories');
 const hash=b=>createHash('sha256').update(b).digest('hex'),configHash=hash(fs.readFileSync(new URL('./config.json',import.meta.url))),scheduleHash=hash(fs.readFileSync(new URL('./schedule.json',import.meta.url)));
 const campaigns=process.argv.slice(2).map(dir=>{
  const c=JSON.parse(fs.readFileSync(path.join(dir,'campaign/campaign.json'))),end=JSON.parse(fs.readFileSync(path.join(dir,'host-finalization.json')));
  assert.equal(end.exit_code,0,'host cleanup or capture failed');assert.equal(c.base,config.base);assert.equal(c.cli_commit,config.cli_commit);
  assert.equal(c.config_sha256,configHash);assert.equal(c.schedule_sha256,scheduleHash);
  return c;
 });console.log(JSON.stringify(screenCampaigns(campaigns),null,2));
}
