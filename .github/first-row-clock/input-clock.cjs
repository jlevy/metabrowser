"use strict";
const fs=require("node:fs");
const {clock}=require("./host.cjs");
const stamp=()=>({mono_ms:clock(),epoch_ms:Date.now()});
const allowed=["observed_row","stop_row_return","sentinel_begin","sentinel_done","move_send","move_ack","press_send","press_ack","release_send","release_ack","after_cal_begin","after_cal_end"];
function markers(){
  const stages={};return {stages,mark(k){if(allowed.includes(k)&&!Object.hasOwn(stages,k))stages[k]=stamp();}};
}
async function retain(stem,timeline,session){
  const receipt={stages:timeline.stages,pulses:timeline.pulses??[],page_events:null,first_trusted:null};
  try{
    const r=await session.send("Runtime.evaluate",{expression:"({first:globalThis.__clockFirstTrustedPilot??null,events:globalThis.__pulsePageMarks??null})",returnByValue:true,awaitPromise:false,timeout:1000});
    const value=r.result?.value,v=value?.first;
    if(value?.events){const names=["mousemove","mousedown","mouseup","click"];if(names.every(k=>Array.isArray(value.events[k])&&value.events[k].length<=2&&value.events[k].every(a=>Array.isArray(a)&&a.length===2&&a.every(Number.isFinite))))receipt.page_events=Object.fromEntries(names.map(k=>[k,value.events[k]]));}
    if(v && [v.time_origin,v.listener_now,v.event_timestamp].every(Number.isFinite)&&v.is_trusted===true)
      receipt.first_trusted={time_origin:v.time_origin,listener_now:v.listener_now,event_timestamp:v.event_timestamp,is_trusted:true};
  }catch{receipt.read_failure="TRUSTED_RECEIPT_UNAVAILABLE";}
  fs.writeFileSync(stem,JSON.stringify(receipt)+"\n",{flag:"wx",mode:0o600});
}
const namedSignals=new Set(["SIGHUP","SIGINT","SIGQUIT","SIGILL","SIGTRAP","SIGABRT","SIGBUS","SIGFPE","SIGKILL","SIGSEGV","SIGPIPE","SIGALRM","SIGTERM","SIGXCPU","SIGXFSZ","SIGSYS"]);
function childExit(code,signal){
  return {code:Number.isSafeInteger(code)&&code>=0&&code<=255?code:null,signal:signal==null?null:namedSignals.has(signal)?signal:"OTHER"};
}
const publicStates=new Set(["acknowledged","rejected","unacknowledged"]);
async function closeForNetlog(chrome,session,deadlineMs=1500){
  const started=clock(),receipt={requested:false,state:"session_unavailable",command:"not_sent",early_exit:null,deadline_ms:deadlineMs};let timer,onExit;
  try{
    if(chrome.exitCode!==null||chrome.signalCode!==null){receipt.state="already_exited";receipt.early_exit=childExit(chrome.exitCode,chrome.signalCode);}
    else if(session?.socket?.readyState===1){
      receipt.requested=true;receipt.command="unacknowledged";
      const exited=new Promise(resolve=>{onExit=(code,signal)=>resolve(childExit(code,signal));chrome.once("exit",onExit);});
      // A normal browser exit may close the connection before a CDP acknowledgement.
      const command=session.send("Browser.close").then(()=>"acknowledged",()=>"rejected");
      const deadline=new Promise(resolve=>{timer=setTimeout(()=>resolve(null),deadlineMs);});
      const [early,reply]=await Promise.all([Promise.race([exited,deadline]),Promise.race([command,deadline])]);
      receipt.early_exit=early??((chrome.exitCode!==null||chrome.signalCode!==null)?childExit(chrome.exitCode,chrome.signalCode):null);
      receipt.command=reply??"unacknowledged";receipt.state=receipt.early_exit?"exit_before_stock":"timeout";
    }
  }catch{receipt.state="close_observation_failed";}
  finally{if(onExit)chrome.off("exit",onExit);clearTimeout(timer);receipt.elapsed_ms=clock()-started;}
  return receipt;
}
function retainClose(stem,receipt,chrome,cleanup){
  fs.writeFileSync(stem,JSON.stringify({...receipt,stock_cleanup:cleanup,final_exit:childExit(chrome.exitCode,chrome.signalCode)})+"\n",{flag:"wx",mode:0o600});
}
function validateClose(r,validNetlog){
  const assert=require("node:assert/strict");
  assert(r.requested===true&&publicStates.has(r.command)&&r.stock_cleanup==="completed");
  assert(r.deadline_ms===1500&&Number.isFinite(r.elapsed_ms)&&r.elapsed_ms>=0);
  assert(validNetlog===true,"REQUIRES_VALID_NETLOG");
  if(r.state==="exit_before_stock"){
    assert.deepEqual(r.early_exit,{code:0,signal:null});assert.deepEqual(r.final_exit,r.early_exit);
    return "clean_browser_exit";
  }
  assert(r.state==="timeout"&&r.early_exit===null&&r.elapsed_ms+1>=r.deadline_ms);
  assert((r.final_exit.code===0&&r.final_exit.signal===null)||(r.final_exit.code===null&&["SIGTERM","SIGKILL"].includes(r.final_exit.signal)));
  return "stock_cleanup_after_close_timeout";
}
module.exports={markers,retain,closeForNetlog,retainClose,validateClose};
