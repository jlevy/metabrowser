"use strict";
const fs=require("node:fs"),assert=require("node:assert/strict"),crypto=require("node:crypto");
function inspect(bytes) {
  if(!bytes)return {status:"missing_sampler_cleanup"};
  try{
    const x=JSON.parse(bytes),p=x.cleanup,h=x.host.identity;
    assert(Number.isSafeInteger(x.sampler_pid)&&x.sampler_pid>1&&x.sampler_pid===h.pid&&p.pid===h.pid);
    assert(Number.isSafeInteger(h.start_ticks)&&h.start_ticks>0&&/^[0-9a-f]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(h.uuid));
    assert(p.status==="confirmed_exit"&&p.code===0&&p.signal===null&&p.term_sent===false&&p.kill_sent===false&&p.unverified_detached===false);
    return {status:"confirmed_clean_exit",pid:p.pid,identity:h.uuid,start_ticks:h.start_ticks,
      host_receipt_sha256:crypto.createHash("sha256").update(bytes).digest("hex")};
  }catch{return {status:"unverified_sampler_cleanup"};}
}
function fromFile(name){try{return inspect(fs.readFileSync(name));}catch{return {status:"missing_sampler_cleanup"};}}
module.exports={inspect,fromFile};
