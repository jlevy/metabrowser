"use strict";
const fs=require("node:fs"),assert=require("node:assert/strict"),crypto=require("node:crypto");
const hash=b=>crypto.createHash("sha256").update(b).digest("hex");
// The observation limit belongs to the child; these later bounds supervise its exit.
function supervise(sampler,{arm=setTimeout,cancel=clearTimeout}={}){
  let resolve,done=false,timer,term=false,kill=false;
  const exit=new Promise(r=>{resolve=r;});
  function finish(code,signal,verified){
    if(done)return;done=true;cancel(timer);
    let detached=false,ipcUnref=false,childUnref=false;
    if(!verified){
      try{if(sampler.connected)sampler.disconnect();}catch{}
      try{sampler.channel?.unref?.();ipcUnref=true;}catch{}
      try{sampler.unref();childUnref=true;}catch{}
      detached=ipcUnref&&childUnref;
    }
    resolve({status:verified?"confirmed_exit":"exit_unverified",pid:sampler.pid,code,signal,term_sent:term,kill_sent:kill,unverified_detached:detached});
  }
  sampler.once("exit",(code,signal)=>finish(code,signal,true));
  function schedule(fn,ms){timer=arm(fn,ms);timer?.unref?.();}
  schedule(()=>{
    if(done)return;term=true;try{sampler.kill("SIGTERM");}catch{}
    if(done)return;
    schedule(()=>{
      if(done)return;kill=true;try{sampler.kill("SIGKILL");}catch{}
      if(!done)schedule(()=>finish(null,null,false),750);
    },750);
  },6500);
  return exit;
}
function attach(sampler,calibration,clock){
  let resolve;const window=new Promise(r=>{resolve=r;}),exit=supervise(sampler);
  sampler.on("message",m=>{if(m.window)resolve(m);});
  sampler.once("exit",()=>resolve({error:"SAMPLER_EXIT"}));sampler.once("error",()=>resolve({error:"SAMPLER_FAILURE"}));
  let pending;
  return function finish(session,options,data){
    if(pending)return pending;
    pending=(async()=>{
      let timer,out={status:"incomplete",sampler_pid:sampler.pid};
      try{
        const present=fs.existsSync(options.output);if(!present&&sampler.connected)sampler.send("abort",()=>{});
        out.host=await Promise.race([window,new Promise(r=>{timer=setTimeout(()=>r({error:"WINDOW_IPC_DEADLINE"}),4700);})]);
        assert(!out.host.error&&present);assert.equal(out.host.identity.pid,sampler.pid);
        const rawBytes=fs.readFileSync(options.output),raw=JSON.parse(rawBytes);assert.equal(data.url,options.url);
        const probe=async()=>{
          const tree=(await session.send("Page.getFrameTree")).frameTree.frame;
          assert(tree.id&&!tree.parentId&&tree.loaderId===data.loader_id&&tree.url===options.url);
          const result=await session.send("Runtime.evaluate",{expression:"({url:location.href, top:window===top, origin:performance.timeOrigin})",returnByValue:true,timeout:1000});
          assert(!result.exceptionDetails);const page=result.result.value;
          assert(page.top&&page.url===options.url&&page.origin===raw.time_origin_epoch_ms);return tree.id;
        };
        const frame=await probe(),stamp=()=>({mono_ms:clock(),epoch_ms:Date.now()}),begin=stamp(),attempts=[];
        for(let i=0;i<3;i++)attempts.push(await calibration(session));
        const end=stamp();assert.equal(await probe(),frame);
        Object.assign(out,{status:"observed",url:options.url,loader_id:data.loader_id,raw_sha256:hash(rawBytes),
          pids:[data.chrome_pid,data.server_pid,data.driver_pid],time_origin:raw.time_origin_epoch_ms,after_begin:begin,after_attempts:attempts,after_end:end});
      }catch{out.reason="WINDOW_BINDING_UNAVAILABLE";}finally{clearTimeout(timer);}
      out.cleanup=await exit;
      if(out.cleanup.status!=="confirmed_exit"||out.cleanup.code!==0||out.cleanup.signal!==null||out.cleanup.term_sent||out.cleanup.kill_sent){out.status="incomplete";out.cleanup_reason="SAMPLER_EXIT_NOT_CLEAN";}
      fs.writeFileSync(options.output+".formatter-host.json",JSON.stringify(out)+"\n",{flag:"wx",mode:0o600});
      return out;
    })();
    return pending;
  };
}
module.exports={attach,supervise};
