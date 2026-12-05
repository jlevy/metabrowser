"use strict";
// Side process on the hosted Linux guest. Keep only numeric clocks, counters and approved roles.
const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");
const clock = () => Number(process.hrtime.bigint()) / 1e6;
function read(file) {
  try {return fs.readFileSync(file, "utf8").trim();} catch {return null;}
}
function numbers(file) {
  const line = read(file);
  return line ? line.split(/\s+/).map(Number) : null;
}
function pidState(pid) {
  const text = read("/proc/" + pid + "/stat");
  if (!text) return null;
  const fields = text.slice(text.lastIndexOf(")") + 2).split(" ");
  return {pid, parent:Number(fields[1]), start_ticks:Number(fields[19])};
}
function processRoster(chrome, server, driver) {
  const states = fs.readdirSync("/proc").filter(n => /^\d+$/.test(n)).map(n => pidState(Number(n)));
  const all=states.filter(Boolean),unreadable_state_count=states.length-all.length;
  const index = new Map(all.map(p => [p.pid,p]));
  function descendsFrom(p, root) {
    const seen = new Set();
    while(p && !seen.has(p.pid)) {
      if(p.pid === root) return true;
      seen.add(p.pid); p=index.get(p.parent);
    }
    return false;
  }
  const out = [];
  for(const p of all) {
    let role;
    if(p.pid === driver) role = "capture-driver";
    else if(p.pid === server) role = "server";
    else if(p.pid === chrome) role = "browser";
    else if(descendsFrom(p,chrome)) {
      const cmd = read("/proc/" + p.pid + "/cmdline") || "";
      if(!cmd) role="unknown-chrome-descendant";
      else if(cmd.includes("--type=renderer")) role = "renderer";
      else if(cmd.includes("network.mojom.NetworkService")) role = "network-service";
    }
    if(role) out.push({...p,role});
  }
  assert(out.length <= 48, "observer process limit");
  out.unreadable_state_count=unreadable_state_count;
  return out;
}
function cgroupDir() {
  const relative = read("/proc/self/cgroup")?.split("\n").find(s=>s.startsWith("0::"))?.slice(3);
  if(!relative) return null;
  const root="/sys/fs/cgroup";
  const nested=path.join(root,relative);
  return nested.startsWith(root) && fs.existsSync(path.join(nested,"cpu.stat")) ? nested : fs.existsSync(root+"/cpu.stat") ? root : null;
}
function sample(roster, cg) {
  const begin_ms=clock();
  const processes = roster.flatMap(p => {
    if(pidState(p.pid)?.start_ticks!==p.start_ticks) return [];
    const root="/proc/"+p.pid+"/task/";
    let tasks;
    try {tasks=fs.readdirSync(root);} catch{return [];}
    assert(tasks.length<=200,"observer thread limit");
    const threads=tasks.flatMap(tid=>{
      const stats=numbers(root+tid+"/schedstat");
      return stats?.length===3 && stats.every(Number.isFinite) ? [[Number(tid),...stats]] : [];
    });
    if(pidState(p.pid)?.start_ticks!==p.start_ticks)return [];
    return [{...p,threads,identity_verified:true}];
  });
  return {begin_ms,processes,system_cpu:read("/proc/stat")?.split("\n")[0],
    cpu_pressure:read("/proc/pressure/cpu"),cgroup_cpu:cg&&read(cg+"/cpu.stat"),cgroup_pressure:cg&&read(cg+"/cpu.pressure"),end_ms:clock()};
}
function main() {
  assert(process.platform==="linux" && process.env.GITHUB_ACTIONS==="true" && process.send);
  const [chrome,server,driver]=process.argv.slice(2).map(Number);
  assert([chrome,server,driver].every(p=>Number.isSafeInteger(p)&&p>0));
  const cg=cgroupDir(),samples=[];
  let roster, timer, done=false;
  function finish(reason,error) {
    if(done)return;
    done=true;clearTimeout(timer);
    process.send({finished:true,reason,error,samples},()=>process.disconnect());
  }
  function tick() {
    try {
      if(samples.length%3===0) roster=processRoster(chrome,server,driver);
      samples.push(sample(roster,cg));
      if(samples.length===1)process.send({ready:true});
      if(samples.length===81)finish("4s observation limit");
      else timer=setTimeout(tick,50);
    } catch {finish("observer error","HOST_SAMPLE_INVALID");}
  }
  process.once("message",()=>{if(done)return;try{samples.push(sample(roster,cg));finish("first row observed");}catch{finish("observer error","HOST_SAMPLE_INVALID");}});
  process.once("disconnect",()=>process.exit());
  tick();
}
if(require.main===module)require("./window.cjs").run({clock,cgroupDir,processRoster,sample,pidState});
module.exports={clock,processRoster,sample};
