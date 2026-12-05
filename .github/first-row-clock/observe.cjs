"use strict";
const fs=require("node:fs"),path=require("node:path"),cp=require("node:child_process"),assert=require("node:assert/strict");
const {clock}=require("./host.cjs");
const {collectCDP,projectNetlog}=require("./network.cjs");
const stamp=()=>({mono_ms:clock(),epoch_ms:Date.now()});
const write=(p,x)=>fs.writeFileSync(p,JSON.stringify(x)+"\n",{flag:"wx",mode:0o600});
const flags = () => ["--log-net-log="+process.env.CLOCK_NETLOG,"--net-log-capture-mode=Default","--net-log-duration=12","--net-log-max-size-mb=16"];
async function calibration(session){
  const before=stamp(), result=await session.send("Performance.getMetrics"), after=stamp();
  const cdp_s=result.metrics.find(x=>x.name==="Timestamp")?.value;
  assert(Number.isFinite(cdp_s),"missing CDP monotonic clock");
  return {before,cdp_s,after};
}
async function prepare(session,chrome,url){
  assert(process.env.GITHUB_ACTIONS==="true" && process.env.RUNNER_ENVIRONMENT==="github-hosted" && process.platform==="linux");
  const server=Number(process.env.CLOCK_SERVER_PID);assert(Number.isSafeInteger(server)&&server>1);
  const data={url,chrome_pid:chrome.pid,server_pid:server,driver_pid:process.pid,errors:[]};
  const collector=collectCDP(session,url,clock,process.env.CLOCK_ARM_ROLE);
  const sampler=cp.fork(path.join(__dirname,"host.cjs"),[chrome.pid,server,process.pid].map(String),{stdio:["ignore","ignore","ignore","ipc"]});
  let ready,stopped,readyTimer,stopTimer;
  const starting=new Promise(resolve=>{ready=resolve;readyTimer=setTimeout(()=>resolve(false),2000);});
  const done=new Promise(resolve=>{stopped=resolve;});
  sampler.on("message",message=>{if(message.ready)ready(true);if(message.finished){stopped(message);ready(false);}});
  sampler.on("error",()=>{ready(false);stopped({error:"host sampler could not start"});});
  sampler.on("exit",()=>{ready(false);stopped({error:"host sampler exited without receipt"});});
  try {
    await session.send("Network.enable");
    await session.send("Performance.enable");
    if(!await starting)data.errors.push("sampler did not reach first observation before navigation");
    data.before=await calibration(session);
  }finally {clearTimeout(readyTimer);}
  return {data,begin(){data.navigate_send=stamp();},ack(reply){data.navigate_ack=stamp();data.loader_id=reply.loaderId;},
    async finish(){
      if(data.cdp)return;
      data.observed_row=stamp();data.cdp=collector.finish();
      if(sampler.connected)sampler.send("stop",()=>{});
      try{data.after=await calibration(session);}catch{data.errors.push("CDP_CALIBRATION_FAILED");}
      data.host=await Promise.race([done,new Promise(resolve=>{stopTimer=setTimeout(()=>resolve({error:"host sampler deadline"}),2000);})]);
      clearTimeout(stopTimer);
      if(!sampler.killed && sampler.exitCode===null)sampler.kill("SIGTERM");
      write(process.env.CLOCK_CDP,data);
    }};
}
function project(file,out,url,arm){
  try {
  const bytes=fs.statSync(file).size;
  assert(bytes>0&&bytes<=24*1024*1024,"NetLog absent or outside export bound");
  const receipt=projectNetlog(JSON.parse(fs.readFileSync(file,"utf8")),url,arm);
  receipt.raw_bytes=bytes;receipt.raw_sha256=require("node:crypto").createHash("sha256").update(fs.readFileSync(file)).digest("hex");
  write(out,receipt);
  } catch {throw new Error("NETLOG_PROJECTION_FAILED");}
}
module.exports={prepare,flags,project};
