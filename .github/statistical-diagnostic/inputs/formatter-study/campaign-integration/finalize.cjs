"use strict";
const fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict");
const {units,verifiedInputs,hash}=require("./roster.cjs");
function inventory(shard,campaign) {
  const expected=units(shard).flatMap(u=>u.roles.map((role,i)=>({id:u.id+"-s"+(i+1),role})));
  if(!campaign)return expected.map(a=>({...a,stock:"not-run",reason:"campaign_evidence_missing"}));
  assert.equal(campaign.shard_id,shard);assert.equal(campaign.experiment_id,verifiedInputs().study);
  const slots=campaign.units.flatMap(u=>u.arms);assert.deepEqual(slots.map(s=>[s.id,s.role]),expected.map(s=>[s.id,s.role]));
  return slots.map(s=>({id:s.id,role:s.role,stock:s.status,nonce:s.nonce,hard_gate_failed:s.hard_gate_failed??null}));
}
function finalize(dir,shard) {
  const rows=inventory(shard,fs.existsSync(path.join(dir,"campaign.json"))?JSON.parse(fs.readFileSync(path.join(dir,"campaign.json"))):null);
  return rows.map(r=>{
    const stem=path.join(dir,r.id);
    const suffixes=[".arm.json",".pending.json",".capture.process.json",".record.process.json",".json",".formatter-pre-install.json",".formatter-post-install.json",
      ".json.formatter-registration.json",".json.formatter-host.json",".json.formatter-milestones.json",".json.formatter-served.json",".json.input-clock.json",".clock.json",".json.launch.json"];
    const retained={};
    for(const suffix of suffixes)if(fs.existsSync(stem+suffix))retained[suffix]=hash(fs.readFileSync(stem+suffix));
    const timing=path.join(dir,"timing",r.id+".json");if(fs.existsSync(timing))retained.timing_sha256=hash(fs.readFileSync(timing));
    return {...r,retained};
  });
}
if(require.main===module){assert.equal(process.argv.length,4);console.log(JSON.stringify(finalize(process.argv[2],process.argv[3]),null,2));}
module.exports={inventory,finalize};
