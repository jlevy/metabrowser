import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import {summarize,config} from './contract.mjs';
import {validateChromeProof,validateChromeReceipt} from './chrome-capture.mjs';
import {assemble} from './assembly.mjs';
const hash=b=>createHash('sha256').update(b).digest('hex');
export function interpret(campaign,finalization,configHash,scheduleHash){
 assert.equal(campaign.experiment,config.experiment);assert.equal(campaign.config_sha256,configHash);assert.equal(campaign.schedule_sha256,scheduleHash);
 assert.equal(finalization?.exit_code,0,'host exit failed');assert.equal(finalization.end_code,0,'immutable end proof missing');assert.equal(finalization.detach_code,0,'snapshot detach failed');assert.equal(finalization.display_cleanup_code,0,'display cleanup failed');assert.equal(finalization.coverage_verified,true,'terminal coverage proof missing');
 const result=summarize(campaign);assert.equal(result.complete,true,'complete fixed-roster admission required before aggregates');
 return{...result,archive_authentication:'external exact GitHub run/attempt/artifact digest required; member hashes alone do not authenticate origin'};
}
export function admitEvidence(read,readBytes){
 assert.equal(typeof readBytes,'function','raw artifact member reader required');
 const approved=JSON.parse(fs.readFileSync(new URL('../native-final/approved-host.json',import.meta.url)));
 const start=read('chrome-pin/start-files.json'),end=read('chrome-pin/end-files.json');
 for(const proof of [start,end]){assert.deepEqual(proof.content,approved.chrome);assert.equal(proof.verification.strict,true);assert(Array.isArray(proof.fileStamps)&&proof.fileStamps.length===6);}
 assert.deepEqual(end.fileStamps,start.fileStamps,'immutable file identity changed');
 for(const phase of ['start','end'])assert.deepEqual(read('chrome-pin/'+phase+'-runtime.json'),approved.runtime);
 const configHash=hash(fs.readFileSync(new URL('./config.json',import.meta.url))),scheduleHash=hash(fs.readFileSync(new URL('./schedule.json',import.meta.url)));
 assert.deepEqual(read('config.json'),config);assert.deepEqual(read('schedule.json'),JSON.parse(fs.readFileSync(new URL('./schedule.json',import.meta.url))));
 const campaign=read('campaign/campaign.json');
 for(const unit of campaign.units)for(const arm of unit.arms){
  assert.equal(arm.raw_path,arm.id+'/record.json');assert.equal(arm.precleanup_path,arm.id+'/precleanup-record.json');
  const raw=read('campaign/'+arm.raw_path),pre=read('campaign/'+arm.precleanup_path);assert.deepEqual(raw,arm.record,'per-arm raw differs from campaign');
  const {footprint,...beforeFootprint}=raw;assert.deepEqual(pre,beforeFootprint,'precleanup differs beyond final footprint');assert(footprint&&footprint.pid===raw.web_process_pid,'final footprint missing/wrong process');
  const expected=assemble(arm.arm,campaign.module_stamp.resource_path);assert.equal(arm.injected_sha256,hash(expected));
  for(const name of ['injected.js','probe-injected.js'])assert.equal(readBytes(`campaign/${arm.id}/${name}`).toString(),expected,'injected script does not equal frozen assembly');
  if(arm.engine==='chrome'){const proof=read('campaign/'+arm.id+'/chrome-process.json');assert.deepEqual(proof,arm.chrome_process);assert.deepEqual(proof,arm.record?.chrome_process);const bundle=validateChromeReceipt(proof);validateChromeProof(proof,start,bundle);}
 }
 return interpret(campaign,read('host-finalization.json'),configHash,scheduleHash);
}
if(process.argv[1]&&path.resolve(process.argv[1])===fileURLToPath(import.meta.url)){
 assert.equal(process.argv.length,3,'one authenticated member directory required');const root=fs.realpathSync(process.argv[2]);
 const read=name=>fs.readFileSync(path.join(root,name)),json=name=>JSON.parse(read(name));
 const lines=read('SHA256SUMS').toString().trim().split('\n'),seen=new Set();
 for(const line of lines){const m=/^([a-f0-9]{64})  (.+)$/.exec(line);assert(m,'invalid member checksum');const name=m[2];assert(!path.isAbsolute(name)&&!name.split('/').includes('..')&&!seen.has(name));seen.add(name);const file=path.join(root,name);assert.equal(fs.realpathSync(file),file,'symlink member');assert(fs.lstatSync(file).isFile());assert.equal(hash(read(name)),m[1],name);}
 for(const name of ['config.json','schedule.json','campaign/campaign.json','host-finalization.json','chrome-pin/start-files.json','chrome-pin/end-files.json','chrome-pin/start-runtime.json','chrome-pin/end-runtime.json'])assert(seen.has(name),'required authenticated member missing');
 const configHash=hash(fs.readFileSync(new URL('./config.json',import.meta.url))),scheduleHash=hash(fs.readFileSync(new URL('./schedule.json',import.meta.url)));
 assert.equal(hash(read('config.json')),configHash);assert.equal(hash(read('schedule.json')),scheduleHash);
 const boundRead=name=>{assert(seen.has(name),'required authenticated member missing: '+name);return read(name);};
 const verdict=admitEvidence(name=>JSON.parse(boundRead(name)),boundRead);console.log(JSON.stringify(verdict,null,2));if(!verdict.complete)process.exitCode=2;
}
