"use strict";
// Run once before serving, once after the capture child and before/at stock recording.
const fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict");
const {execFileSync}=require("node:child_process"),crypto=require("node:crypto");
const hash=b=>crypto.createHash("sha256").update(b).digest("hex");
const [phase,slot,dir,artifact,wheel,launcher,verifier]=process.argv.slice(2);
assert(["pre","post"].includes(phase) && require("../protocol.json").schedule.flatMap(h=>h.slots).some(s=>s.id===slot));
const id=process.env.GITHUB_RUN_ID,attempt=process.env.GITHUB_RUN_ATTEMPT,head=process.env.GITHUB_SHA;
assert(/^[1-9]\d*$/.test(id) && /^[1-9]\d*$/.test(attempt) && /^[a-f0-9]{40}$/.test(head));
const file=path.join(dir,slot+".json"),output=path.join(dir,slot+".formatter-"+phase+"-install.json");
assert(!fs.existsSync(output));
const stock=path.join(__dirname,"../installed-attestation/attest.py");
assert.equal(hash(fs.readFileSync(stock)),"74590e930e219add31f9f6464c3ba64eef479498f92045131647c0022a2adf1b");
const receipt={phase,run:{id,attempt,head},bound_capture:null};
if(phase==="post") {
  const raw=fs.readFileSync(file), seen=fs.readFileSync(file+".formatter-served.json");
  const arm=fs.readFileSync(path.join(dir,slot+".arm.json")),record=fs.readFileSync(path.join(dir,slot+".record.process.json"));
  assert.equal(JSON.parse(arm).id,slot);assert.equal(JSON.parse(arm).record_exit,JSON.parse(record).code);
  receipt.bound_capture={arm_sha256:hash(arm),record_sha256:hash(record),nonce:JSON.parse(raw).measurement_run_id,raw_sha256:hash(raw),observation_sha256:hash(seen)};
} else {
  assert(!fs.existsSync(file) && !fs.existsSync(path.join(dir,slot+".pending.json")));
}
receipt.started_epoch_ms=Date.now();
receipt.install=JSON.parse(execFileSync("uv",["run","--offline","--no-project","--python",path.join(path.dirname(launcher),"python"),
  "python","-IB",stock,slot,artifact,wheel,launcher,verifier],{timeout:90000}));
receipt.finished_epoch_ms=Date.now(); assert(receipt.finished_epoch_ms>=receipt.started_epoch_ms);
fs.writeFileSync(output,JSON.stringify(receipt)+"\n",{flag:"wx",mode:0o600});
