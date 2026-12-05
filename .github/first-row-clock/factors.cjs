"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),crypto=require("node:crypto");
const cells={"both":{net:true,obs:true},"neither":{net:false,obs:false},"observer-only":{net:false,obs:true},"netlog-only":{net:true,obs:false}};
const hash=s=>crypto.createHash("sha256").update(s).digest("hex"),stamp=()=>({mono_ms:Number(process.hrtime.bigint())/1e6,epoch_ms:Date.now()});
function factors(k){assert(Object.hasOwn(cells,k));return cells[k];}
function actualFlags(argv,k,file){
 const f=factors(k),group=argv.filter(a=>a.startsWith("--log-net-log")||a.startsWith("--net-log-")).sort();
 const expected=f.net?["--log-net-log="+file,"--net-log-capture-mode=Default","--net-log-duration=12","--net-log-max-size-mb=16"].sort():[];
 assert.deepEqual(group,expected);
 const profiles=argv.filter(k=>k.startsWith("--user-data-dir="));assert.equal(profiles.length,1);
 return {netlog_flags:group.map(x=>x.startsWith("--log-net-log=")?"--log-net-log=<private>":x),profile_path_sha256:hash(profiles[0])};
}
function launchEvidence(chrome,session,out,url,observed){
 const k=process.env.CLOCK_CELL,env=process.env;assert.equal(process.platform,"linux");
 const file="/proc/"+chrome.pid+"/exe",real=fs.realpathSync(file);assert.equal(real,"/opt/google/chrome/chrome");
 const a=fs.statSync(file,{bigint:true}),b=fs.statSync(real,{bigint:true});assert(a.dev===b.dev&&a.ino===b.ino);
 const actual=actualFlags(fs.readFileSync("/proc/"+chrome.pid+"/cmdline","utf8").split("\0").filter(Boolean),k,env.CLOCK_NETLOG);
 assert.deepEqual(actualFlags(chrome.spawnargs,k,env.CLOCK_NETLOG),actual);
 const f=factors(k);assert.equal(observed!==null,f.obs);const commands=session.diagnosticSetup??[];
 assert.deepEqual(commands,f.obs?["Network.enable","Performance.enable"]:[]);
 fs.writeFileSync(out,JSON.stringify({cell:k,url_sha256:hash(url),...actual,observer_enabled_commands:commands,host_sampler_started:observed!==null,
  chrome_pid:chrome.pid,driver_pid:process.pid,server_pid:Number(env.CLOCK_SERVER_PID),exe_real:real,dev:String(a.dev),ino:String(a.ino),size:String(a.size),start:stamp()})+"\n",{mode:0o600,flag:"wx"});
}
function pulseTimeline(timeline,index){
 if(index>1)return null;
 const record={};(timeline.pulses??=[]).push(record);
 return {mark(k){assert(!record[k]);if(index===0){timeline.mark(k);record[k]=timeline.stages[k];}else record[k]=stamp();},wire(k,edge){assert(["send","reply"].includes(edge));const key=k+"_wire_"+edge;assert(!record[key]);record[key]=stamp();}};
}
module.exports={cells,factors,actualFlags,launchEvidence,pulseTimeline,hash};
