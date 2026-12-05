"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path"),crypto=require("node:crypto");
const hash=b=>crypto.createHash("sha256").update(b).digest("hex");
const root=path.join(__dirname,"..");
const pins={"freeze.json":"e02672a8b2fe445a912cf48baf0b2fd852c956417ff94e5d51235459e83c47f7",
  "installed-attestation/SHA256SUMS":"ecb924b08bf52ac0a0e9542df82aa25f49eae476b578648597efcb5ebb5f33eb",
  "served-asset-v2/SHA256SUMS":"42dbbe3d2f91d9693ad17d998b1451f4c9e80e1e28947fa3c8d22f11024551f7",
  "panel-observer/SHA256SUMS":"1d261b26297011fcfe5d11e9852fd02fd2a754b5c33b1b63a0f57d005d435b78"};
function verifiedInputs() {
  for(const [rel,pin] of Object.entries(pins)){
    const f=path.join(root,rel), b=fs.readFileSync(f);assert.equal(hash(b),pin);
    const entries=rel==="freeze.json"?Object.entries(JSON.parse(b).files):
      b.toString().trim().split("\n").map(line=>{const m=/^([0-9a-f]{64})  ([\w.-]+)$/.exec(line);assert(m);return [m[2],m[1]];});
    assert(entries.length>0 && new Set(entries.map(([name])=>name)).size===entries.length);
    for(const [name,digest] of entries)assert.equal(hash(fs.readFileSync(path.join(path.dirname(f),name))),digest);
  }
  return JSON.parse(fs.readFileSync(path.join(root,"protocol.json")));
}
function units(shard) {
  const p=verifiedInputs(),h=p.schedule.find(s=>s.host===shard);assert(h);
  assert.equal(h.slots.length,4);assert.equal(h.slots.map(s=>s.role).join(""),{h01:"ABBA",h02:"BAAB"}[shard]);
  return [0,1].map(i=>({id:shard+"-p0"+(i+1),kind:"formatter",roles:h.slots.slice(i*2,i*2+2).map((s,j)=>{
    assert.equal(s.id,shard+"-p0"+(i+1)+"-s"+(j+1)); return s.role;
  })}));
}
function paired(archives) {
  const study=verifiedInputs(),fixed=study.schedule.flatMap(h=>h.slots),seen=new Set(),hosts=new Set(),boots=new Set();
  let run;const rows=[];
  assert.equal(archives.length,2);
  for(const shard of ["h01","h02"]){
    const matches=archives.filter(a=>a.campaign.shard_id===shard);assert.equal(matches.length,1);
    const {campaign:c,run:source}=matches[0];
    assert(/^[1-9]\d*$/.test(source.id) && /^[1-9]\d*$/.test(source.attempt) && /^[a-f0-9]{40}$/.test(source.head));
    if(run)assert.deepEqual(source,run);else run=source;
    assert.deepEqual(c.run,source);assert.equal(c.experiment_id,study.study);
    const h=c.host_identity;assert.equal(h.shard_id,shard);assert.equal(h.driver_commit,source.head);
    assert.equal(h.runner_id,source.id+":"+source.attempt+":capture:"+shard);assert(typeof h.runner_name==="string" && h.runner_name.trim().length);
    assert.match(c.boot_id_sha256,/^[a-f0-9]{64}$/);assert(!boots.has(c.boot_id_sha256) && !hosts.has(h.runner_name));
    hosts.add(h.runner_name);boots.add(c.boot_id_sha256);assert.deepEqual(h.chrome,study.source.chrome);
    assert.deepEqual(h.corpus,{visible_files:study.source.corpus.visible_files,visible_dirs:study.source.corpus.visible_dirs,projects:study.source.corpus.projects,recipe_sha256:study.source.source_runtime["devtools/bench_serving.py"]});
    assert.deepEqual(h.locks,Object.fromEntries(["uv.lock","uv.toml","package-lock.json"].map(k=>[k,study.source.source_runtime[k]])));
    assert.equal(h.node,study.source.runtime.node);assert.equal(h.architecture,study.source.runtime.arch);
    assert(h.python.startsWith(study.source.runtime.python+" ")&&h.uv.startsWith("uv "+study.source.runtime.uv+" "));
    const all=c.units.flatMap(u=>u.arms),expected=fixed.filter(s=>s.id.startsWith(shard+"-"));
    assert.deepEqual(all.map(a=>[a.id,a.role]),expected.map(s=>[s.id,s.role]));
    for(const a of all){assert(["not-run","refused","admitted"].includes(a.status));if(a.nonce!==null){assert.match(a.nonce,/^[a-f0-9]{32}$/);assert(!seen.has(a.nonce));seen.add(a.nonce);}
      if(a.status==="admitted"){const s=expected.find(s=>s.id===a.id);assert(a.nonce&&a.ledger_row);
        assert.equal(a.ledger_row.measurement_run_id,a.nonce);assert.equal(a.ledger_row.commit,s.source_commit);assert.equal(a.ledger_row.artifact_sha256,s.diagnostic_wheel_sha256);
        assert.equal(a.ledger_row.label,"formatter-cold-init-"+a.id+"-"+a.role);assert.equal(a.hard_gate_failed,a.record_exit===1);}
      rows.push({id:a.id,role:a.role,stock:a.status,hard_gate_failed:a.status==="admitted"?a.hard_gate_failed:null,nonce:a.nonce});}
  }
  return {run,rows,qualification:"diagnostic_only"};
}
module.exports={verifiedInputs,units,paired,hash};
