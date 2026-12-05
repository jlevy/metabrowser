"use strict";
const assert=require("node:assert/strict");
function netlogBindings(log,url,side,arm="held"){
 const {expectedUrls,roles,urlDigest}=require("./network.cjs"),{int32}=require("./wire-shapes.cjs"),urls=expectedUrls(url,arm);
 assert(Array.isArray(log.bindings)&&Array.isArray(log.events));const seen=new Set(),observed={};
 assert.deepEqual(Object.keys(log.roots).sort(),[...roles].sort());assert.deepEqual(Object.keys(log.sockets).sort(),[...roles].sort());
 for(const role of roles){
   const wanted=urls[role],digest=urlDigest(wanted),roots=log.roots[role];assert(Array.isArray(roots)&&roots.length===1);
   const id=roots[0];assert(int32(id)&&id!==0&&!seen.has(id));seen.add(id);
   const bindings=log.bindings.filter(b=>b.id===id||b.role===role);assert(bindings.length>0);
   const sourceTimes=new Set(log.events.filter(e=>e.source_type==="URL_REQUEST"&&e.id===id).map(e=>e.ms));
   let previous=-1;
   for(const b of bindings){assert(b.role===role&&b.id===id&&b.url_sha256===digest&&Number.isFinite(b.ms)&&b.ms>=0&&b.ms>=previous&&sourceTimes.has(b.ms));previous=b.ms;}
   const recorded=role==="document"?side.browser.navigation:side.browser.css.filter(x=>x.startup_style_by_probe_rule);
   assert.equal(recorded.filter(x=>x.name===wanted).length,1);
   const candidates=log.sockets[role];assert(Array.isArray(candidates)&&candidates.length>0&&candidates.every(s=>int32(s)&&s!==0));
   const ids=new Set(candidates);assert.equal(ids.size,candidates.length);
   const socketReads=log.events.filter(e=>ids.has(e.id)&&e.source_type==="SOCKET"&&e.type==="SOCKET_BYTES_RECEIVED"&&Number.isSafeInteger(e.byte_count)&&e.byte_count>0&&Number.isFinite(e.ms)&&e.ms>=0);
   assert(socketReads.length>0);
   observed[role]={url_sha256:digest,netlog_url_request:id,binding_count:bindings.length,candidate_socket_read_observed:true};
 }
 assert(log.bindings.every(b=>seen.has(b.id)&&Object.hasOwn(observed,b.role)));
 return observed;
}
module.exports={netlogBindings};
