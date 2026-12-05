"use strict";
const assert=require("node:assert/strict");
const crypto=require("node:crypto");
const urlDigest=url=>crypto.createHash("sha256").update(url).digest("hex");
const styles={
  held:"/static/styles.css?v=5b9ffb9d875e21755424b14c1e931668",
  published:"/static/styles.css?v=4e158bc9f91902d687bf5f33db93747a"
};
const tokens="/kpress-static/@d5d8f1b526343e97/v0.3.12/css/style-tokens.css";
function expectedUrls(documentUrl,arm){
  const d=new URL(documentUrl);
  assert(Object.hasOwn(styles,arm));
  assert(/^http:\/\/127\.0\.0\.1:[1-9][0-9]{0,4}\/view\/\?measurement_run_id=[a-f0-9]{32}$/.test(documentUrl) && d.href===documentUrl);
  return {document:documentUrl,"shell-style":d.origin+styles[arm],"tokens-style":d.origin+tokens};
}
function target(url,documentUrl,arm){
  if(typeof url!=="string")return null;
  const allowed=expectedUrls(documentUrl,arm);
  return Object.keys(allowed).find(role=>url===allowed[role])??null;
}
const roles=["document","shell-style","tokens-style"];
const finite=Number.isFinite;
function collectCDP(session,url,clock,arm) {
  const rows=[],ids=new Map();
  let active=true,overflow=false;
  function add(row){if(rows.length<1536)rows.push(row);else overflow=true;}
  for(const method of ["requestWillBeSent","responseReceived","dataReceived","loadingFinished","loadingFailed","requestServedFromCache"]){
    session.on("Network."+method,p=>{
      if(!active)return;
      const id=p.requestId;
      if(method==="requestWillBeSent"){
        const role=target(p.request.url,url,arm);
        if(!role){if(ids.has(id))add({id,role:ids.get(id).role,method:"unexpectedRedirect"});return;}
        ids.set(id,{role,url_sha256:urlDigest(p.request.url)});
      }
      if(!ids.has(id))return;
      const row={method,id,...ids.get(id),host_ms:clock()};
      for(const key of ["timestamp","wallTime","encodedDataLength","dataLength"])if(finite(p[key]))row[key]=p[key];
      if(p.loaderId)row.loaderId=p.loaderId;
      if(method==="requestWillBeSent")row.redirect=Boolean(p.redirectResponse);
      if(p.response){
        const r=p.response;
        row.response_url_sha256=target(r.url,url,arm)?urlDigest(r.url):null;
        row.status=r.status;row.connectionId=r.connectionId;row.reused=r.connectionReused;
        row.cache=Boolean(r.fromDiskCache||r.fromServiceWorker||r.fromPrefetchCache);
        row.timing=Object.fromEntries(Object.entries(r.timing||{}).filter(([k,v])=>
          ["requestTime","proxyStart","proxyEnd","dnsStart","dnsEnd","connectStart","connectEnd","sendStart","sendEnd","receiveHeadersStart","receiveHeadersEnd"].includes(k)&&finite(v)));
      }
      add(row);
    });
  }
  return {finish(){active=false;return {rows,overflow};}};
}
function netTime(value){
  assert((typeof value==="number"||typeof value==="string"&&/^\d+(?:\.\d+)?$/.test(value)) && Number.isFinite(Number(value)) && Number(value)>=0,"NETLOG_TIME_INVALID");
  return Number(value);
}
function projectNetlog(log,url,arm){
  const c=log.constants, ev=log.events;
  const {audit,int32}=require("./wire-shapes.cjs"),declared=new Map();assert(audit(log,declared).invalid_rows===0,"NETLOG_EVENT_SHAPE");
  assert(Array.isArray(ev) && ev.length<=250000,"NETLOG_EVENT_LIMIT");
  const names=Object.fromEntries(Object.entries(c.logEventTypes).map(([k,v])=>[v,k]));
  const nodes=Object.fromEntries(Object.entries(c.logSourceType).map(([k,v])=>[v,k]));
  const roots=Object.fromEntries(roles.map(k=>[k,new Set()]));
  const linked=new Map(),kinds=new Map(),bindings=[];
  function connect(a,b){if(!linked.has(a))linked.set(a,new Set());linked.get(a).add(b);}
  for(const e of ev){
    if(e.source.id===0)continue; // Chromium invalid sentinel, never a graph join.
    // Audit has already bound all source and dependency declarations.
    kinds.set(e.source.id,nodes[e.source.type]);
    const role=target(e.params?.url,url,arm);
    if(role && nodes[e.source.type]==="URL_REQUEST"){roots[role].add(e.source.id);bindings.push({role,id:e.source.id,url_sha256:urlDigest(e.params.url),ms:netTime(e.time)}); }
    const dep=e.params?.source_dependency?.id;
    if(int32(dep)&&dep!==0){connect(e.source.id,dep);connect(dep,e.source.id);}
  }
  const reachable=new Set();
  const sockets={};
  // Follow dependency edges in either direction but stop at another request or a socket.
  // Sequential users may share a socket; record candidates, never assign individual bytes.
  for(const role of roles){
    const seen=new Set(roots[role]),queue=[...seen],found=new Set();
    for(const root of queue)reachable.add(root);
    for(let i=0;i<queue.length;i++)for(const n of linked.get(queue[i])||[]){
      if(seen.has(n))continue;
      seen.add(n);
      const kind=nodes[declared.get(n)];
      if(kind==="SOCKET"){found.add(n);reachable.add(n);continue;}
      if(kind!=="URL_REQUEST" && kinds.has(n)){reachable.add(n);queue.push(n);}
    }
    sockets[role]=[...found].sort((a,b)=>a-b);
  }
  const rows=[];
  for(const e of ev){
    if(!reachable.has(e.source.id))continue;
    const name=names[e.type],kind=nodes[e.source.type];
    assert(/^[A-Z][A-Z0-9_]+$/.test(name)&&/^[A-Z][A-Z0-9_]+$/.test(kind),"NETLOG_EVENT_ENUM");
    const row={type:name,source_type:kind,id:e.source.id,phase:e.phase,ms:netTime(e.time)};
    assert(finite(row.ms));
    if(int32(e.params?.source_dependency?.id)&&e.params.source_dependency.id!==0)row.dependency=e.params.source_dependency.id;
    if(Number.isSafeInteger(e.params?.byte_count))row.byte_count=e.params.byte_count;
    rows.push(row);
    assert(rows.length<=65000,"NETLOG_PROJECTION_LIMIT");
  }
  const offset=netTime(c.timeTickOffset);assert(finite(offset)&&offset>0,"NETLOG_TIME_INVALID");
  return {tick_to_unix_ms:offset,bindings,sockets,roots:Object.fromEntries(roles.map(k=>[k,[...roots[k]]])),events:rows};
}
module.exports={urlDigest,expectedUrls,target,roles,collectCDP,projectNetlog};
