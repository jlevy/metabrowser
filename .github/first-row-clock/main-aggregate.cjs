"use strict";
const assert=require("node:assert/strict"),{shards,units,experiment}=require("./schedule.cjs");
function aggregate(summaries,run,attempt,head){
 assert(/^[1-9]\d*$/.test(run)&&/^[1-9]\d*$/.test(attempt)&&/^[a-f0-9]{40}$/.test(head));
 assert.equal(summaries.length,3);const runners=new Set(),nonces=new Set(),ids=new Set();let complete=true,joined=0,admitted=0;
 for(const [i,s]of summaries.entries()){
  const shard=shards[i];assert.equal(s.shard,shard);assert.equal(s.experiment,experiment);assert.equal(s.diagnostic_only,true);
  assert.equal(s.host.head,head);assert.equal(s.host.runner_id,run+":"+attempt+":capture:"+shard);assert(typeof s.host.runner_name==="string"&&s.host.runner_name.trim()&&!runners.has(s.host.runner_name));runners.add(s.host.runner_name);
  const expected=units(shard).flatMap(u=>u.roles.map((r,n)=>[u.id+"-s"+(n+1),u.kind,r]));assert.deepEqual(s.observed.map(r=>[r.id,r.mode,r.role]),expected);
  for(const r of s.observed){
   assert(!ids.has(r.id));ids.add(r.id);if(r.nonce!=null){assert(/^[a-f0-9]{32}$/.test(r.nonce)&&!nonces.has(r.nonce));nonces.add(r.nonce);}
   if(r.stock_admitted)admitted++;if(r.trace){assert(r.stock_admitted&&r.mode==="trace");assert.deepEqual(Object.keys(r.trace.phases).sort(),["document","shell-style","tokens-style"]);joined++;}
   if(!r.stock_admitted||r.failures.length||r.mode==="trace"&&!r.trace)complete=false;
  }
  if(!s.complete)complete=false;
 }
 return {experiment,run,attempt,head,hosts:[...runners],slots:ids.size,admitted,fully_joined_traces:joined,complete:complete&&ids.size===36&&nonces.size===36&&admitted===36&&joined===24,prior_first_row_ms:598,prior_budget_ms:350,release_authorized:false,summaries};
}
if(require.main===module){const [run,attempt,head,...dirs]=process.argv.slice(2);assert.equal(dirs.length,3);const fs=require("node:fs"),path=require("node:path"),{summarize}=require("./main-review.cjs");
 const rows=dirs.map((dir,i)=>{const replay=summarize(dir,shards[i]);assert.deepEqual(replay,JSON.parse(fs.readFileSync(path.join(dir,"clock-diagnostic-summary.json"))));return replay;});
 const out=aggregate(rows,run,attempt,head);process.stdout.write(JSON.stringify(out,null,2)+"\n");if(!out.complete)process.exitCode=1;}
module.exports={aggregate};
