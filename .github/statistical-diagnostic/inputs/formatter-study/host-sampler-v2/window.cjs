"use strict";
const assert=require("node:assert/strict"),crypto=require("node:crypto");
const PERIOD=50,LIMIT=4000;
function start({now,read,arm,cancel,send,disconnect,identity,controls}) {
  const start=now(),deadline=start+LIMIT,samples=[];
  let timer,row=false,pendingRow=false,done=false,nextStart=start,excluded=null,sequence=0;
  function rowMessage(reason,extra,error){
    if(row)return;row=true;
    send({finished:true,reason,error,identity,controls,samples:extra?[...samples,extra]:[...samples]});
  }
  function finish(reason,error){
    if(done)return;done=true;cancel(timer);
    rowMessage(reason==="deadline"?"4s observation limit":"observer error",null,error);
    send({window:true,reason,error,identity,controls,start_ms:start,deadline_ms:deadline,ended_ms:now(),
      excluded_read:excluded,period_ms:PERIOD,samples:[...samples]},disconnect);
  }
  function schedule(){timer=arm(tick,Math.max(0,Math.min(deadline,nextStart)-now()));}
  function tick(){
    if(done)return;
    try{
      if(now()>=deadline)return finish("deadline");
      if(now()<nextStart)return schedule();
      const began=now(),v=read(),ended=now();
      assert(began<=v.begin_ms&&v.begin_ms<=v.end_ms&&v.end_ms<=ended);
      // Include roster refresh and every /proc read, not only sample()'s inner reads.
      const value={...v,proc_begin_ms:v.begin_ms,proc_end_ms:v.end_ms,begin_ms:began,end_ms:ended,
        sequence:sequence++,sample_kind:pendingRow?"row-stop":"periodic"};
      nextStart=Math.max(began+PERIOD,v.begin_ms+PERIOD,ended);
      if(ended>deadline){excluded=value;return finish("deadline");}
      if(pendingRow){pendingRow=false;rowMessage("first row observed",value);}
      else {samples.push(value);if(samples.length===1)send({ready:true,identity,controls});}
      if(now()>=deadline)return finish("deadline");
      schedule();
    }catch{finish("observer error","HOST_SAMPLE_INVALID");}
  }
  tick();
  return {message(msg){
    if(done)return;
    if(msg==="abort")return finish("partial","CAPTURE_ENDED_EARLY");
    if(msg!=="stop"||row||pendingRow)return;
    pendingRow=true;cancel(timer);schedule();
  }};
}
function run(api){
  assert(process.platform==="linux"&&process.env.GITHUB_ACTIONS==="true"&&process.send);
  const pids=process.argv.slice(2).map(Number);assert(pids.length===3&&pids.every(n=>Number.isSafeInteger(n)&&n>1));
  const roles=["browser","server","capture-driver"],controls=pids.map((pid,i)=>({pid,role:roles[i],start_ticks:api.pidState(pid)?.start_ticks}));
  assert(controls.every(p=>Number.isSafeInteger(p.start_ticks)&&p.start_ticks>0));
  const identity={uuid:crypto.randomUUID(),pid:process.pid,start_ticks:api.pidState(process.pid)?.start_ticks};
  assert(Number.isSafeInteger(identity.start_ticks)&&identity.start_ticks>0);
  const cg=api.cgroupDir();
  const window=start({now:api.clock,read(){
    const roster=api.processRoster(...pids);assert(Number.isSafeInteger(roster.unreadable_state_count)&&roster.unreadable_state_count>=0);
    return {...api.sample(roster.filter(p=>p.role!=="unknown-chrome-descendant"),cg),roster,roster_unreadable_state_count:roster.unreadable_state_count};
  },
    identity,controls,arm:setTimeout,cancel:clearTimeout,send:(m,cb)=>process.send(m,cb),disconnect:()=>process.disconnect()});
  process.on("message",window.message);process.once("disconnect",()=>process.exit());
}
module.exports={start,run,PERIOD,LIMIT};
