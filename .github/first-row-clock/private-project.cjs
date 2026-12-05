"use strict";
const fs=require("node:fs"),crypto=require("node:crypto");
const {projectNetlog}=require("./network.cjs");
const limit=24*1024*1024;
const codes=new Set(["NETLOG_ABSENT","NETLOG_OPEN_FAILED","NETLOG_SIZE_INVALID","NETLOG_READ_FAILED","NETLOG_JSON_INVALID","NETLOG_CONSTANTS_INVALID","NETLOG_EVENT_LIMIT","NETLOG_EVENT_SHAPE","NETLOG_EVENT_ENUM","NETLOG_TIME_INVALID","NETLOG_PROJECTION_LIMIT","NETLOG_PROJECTION_INVALID","NETLOG_OUTPUT_FAILED"]);
class Reason extends Error {
  constructor(code,meta={}){super(code);this.safe_code=codes.has(code)?code:"NETLOG_PROJECTION_INVALID";this.meta=meta;}
}
const fixed=(code,meta)=>{throw new Reason(code,meta);};
function project(file,out,url,arm,shapeOut){
  const metadata={};let fd;
  try{fd=fs.openSync(file,fs.constants.O_RDONLY|fs.constants.O_NOFOLLOW);}catch(e){fixed(e.code==="ENOENT"?"NETLOG_ABSENT":"NETLOG_OPEN_FAILED",metadata);}
  let bytes;
  try{
    const st=fs.fstatSync(fd);metadata.raw_bytes=st.size;
    if(!st.isFile()||st.size<1||st.size>limit)fixed("NETLOG_SIZE_INVALID",metadata);
    bytes=Buffer.alloc(st.size);
    let i=0;while(i<bytes.length){const n=fs.readSync(fd,bytes,i,bytes.length-i,i);if(!n)fixed("NETLOG_READ_FAILED",metadata);i+=n;}
    if(fs.fstatSync(fd).size!==st.size)fixed("NETLOG_READ_FAILED",metadata);
  }catch(e){if(e instanceof Reason)throw e;fixed("NETLOG_READ_FAILED",metadata);}
  finally{fs.closeSync(fd);}
  metadata.raw_sha256=crypto.createHash("sha256").update(bytes).digest("hex");
  let parsed;try{parsed=JSON.parse(bytes.toString("utf8"));}catch{fixed("NETLOG_JSON_INVALID",metadata);}
  if(!parsed||typeof parsed!=="object"||Array.isArray(parsed)||!Array.isArray(parsed.events)||!parsed.constants||!["logEventTypes","logSourceType"].every(k=>parsed.constants[k]&&typeof parsed.constants[k]==="object"&&!Array.isArray(parsed.constants[k])))fixed("NETLOG_CONSTANTS_INVALID",metadata);
  metadata.event_count=parsed.events.length;
  if(shapeOut){try{const counts=require("./wire-shapes.cjs").audit(parsed);fs.writeFileSync(shapeOut,JSON.stringify(counts)+"\n",{flag:"wx",mode:0o600});}catch(e){fixed(codes.has(e.message)?e.message:"NETLOG_OUTPUT_FAILED",metadata);}}
  let receipt;try{receipt=projectNetlog(parsed,url,arm);}catch(e){fixed(codes.has(e.message)?e.message:"NETLOG_PROJECTION_INVALID",metadata);}
  try{fs.writeFileSync(out,JSON.stringify({...receipt,...metadata})+"\n",{flag:"wx",mode:0o600});}catch{fixed("NETLOG_OUTPUT_FAILED",metadata);}
}
function refusal(e){
  if(!(e instanceof Reason))return {reason:"NETLOG_PROJECTION_INVALID"};
  return {reason:e.safe_code,...Object.fromEntries(Object.entries(e.meta).filter(([k,v])=>k==="raw_sha256"?typeof v==="string"&&/^[0-9a-f]{64}$/.test(v):["raw_bytes","event_count"].includes(k)&&Number.isSafeInteger(v)&&v>=0))};
}
module.exports={project,refusal,isCode:k=>codes.has(k)};
