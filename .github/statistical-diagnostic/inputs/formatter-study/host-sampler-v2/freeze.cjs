"use strict";
const fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict"),{graft,pins,sha}=require("./graft.cjs");
const root=process.env.FORMATTER_CLOCK_H01;assert(root,"FORMATTER_CLOCK_H01 required");
const original=path.join(__dirname,"../host-sampler"),sum=fs.readFileSync(path.join(original,"SHA256SUMS"),"utf8");
for(const line of sum.trim().split("\n")){const [expected,name]=line.split(/  /);assert.equal(sha(fs.readFileSync(path.join(original,name))),expected);}
const outputs=graft(path.join(root,"clock-inputs"));
const lineage={schema:"formatter-host-sampler-v2-lineage",historical_run:47501378123,historical_shard:"h01",original_sampler_sums_sha256:sha(sum),inputs:pins,
 output_sha256:Object.fromEntries(Object.entries(outputs).map(([n,s])=>[n,sha(s)])),
 historical_receipts:{"h01-u01-s1.clock.json":"9abb689a27a2d6bb26077dadd89b2f78442848cd07a4a7465d670b5330e84570","h01-u01-s1.json.input-clock.json":"980bdf83f1255daa76cf5bb64e3aea2a4d3b907528f6cd003affa9d4c6c580a2"},
 limitation:"Historical receipt provides lineage/calibration context only. No v2 prospective host sidecar exists. Common observer-only campaign integration remains separately reviewed."};
for(const [n,pin] of Object.entries(lineage.historical_receipts))assert.equal(sha(fs.readFileSync(path.join(root,"campaign",n))),pin);
fs.writeFileSync(path.join(__dirname,"lineage.json"),JSON.stringify(lineage,null,2)+"\n");
const names=fs.readdirSync(__dirname).filter(n=>n!=="SHA256SUMS").sort();
fs.writeFileSync(path.join(__dirname,"SHA256SUMS"),names.map(n=>sha(fs.readFileSync(path.join(__dirname,n)))+"  "+n).join("\n")+"\n");
console.log(JSON.stringify({files:names.length,sums_sha256:sha(fs.readFileSync(path.join(__dirname,"SHA256SUMS"))),outputs:lineage.output_sha256},null,2));
