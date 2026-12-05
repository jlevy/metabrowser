"use strict";
const fs=require("node:fs"),assert=require("node:assert/strict"),crypto=require("node:crypto"),pins=require("./formatter-assets.json");
const hash=b=>crypto.createHash("sha256").update(b).digest("hex");
function urls(documentUrl){
 assert(/^http:\/\/127\.0\.0\.1:[1-9]\d{0,4}\/view\/\?measurement_run_id=[a-f0-9]{32}$/.test(documentUrl));
 const d=new URL(documentUrl);assert.equal(d.href,documentUrl);return Object.fromEntries(Object.entries(pins).map(([role,p])=>[role,d.origin+p.path]));
}
// Runs only after the stock measurement and its ordinary timing export. Returns fixed numbers and enums.
function readPage(doc,allowed){
 if(location.href!==doc)throw Error("DOCUMENT_CHANGED");
 const all=performance.getEntriesByType("resource"),frames=performance.getEntriesByType("long-animation-frame");
 if(!PerformanceObserver.supportedEntryTypes.includes("long-animation-frame")||frames.length>=200||all.length>4096)throw Error("TIMING_UNAVAILABLE");
 const scripts=Array.from(document.scripts);
 const assets={};
 for(const [role,url]of Object.entries(allowed)){
  const tags=scripts.filter(t=>t.src===url),records=all.filter(e=>e.name===url&&e.initiatorType==="script");
  if(tags.length!==1||records.length!==1||tags[0].async||tags[0].defer||tags[0].type==="module")throw Error("ASSET_UNBOUND");
  const r=records[0],entries=[];
  for(const f of frames){
    if(f.scripts.length>256)throw Error("TIMING_UNAVAILABLE");
    for(const s of f.scripts){
      if(s.sourceURL!==url||s.invokerType!=="classic-script")continue;
      if(s.invoker!==url||s.windowAttribution!=="self"||entries.length>=32)throw Error("SCRIPT_UNBOUND");
      entries.push({source_url:s.sourceURL,invoker_url:s.invoker,invoker_type:s.invokerType,window_attribution:s.windowAttribution,frame_start_ms:f.startTime,frame_duration_ms:f.duration,script_start_ms:s.startTime,execution_start_ms:s.executionStart,script_duration_ms:s.duration,pause_ms:s.pauseDuration,forced_style_layout_ms:s.forcedStyleAndLayoutDuration});
    }
  }
  assets[role]={tag_url:tags[0].src,resource_url:r.name,resource:{start_ms:r.startTime,request_ms:r.requestStart,headers_ms:r.responseStart,end_ms:r.responseEnd,status:r.responseStatus,decoded_bytes:r.decodedBodySize},scripts:entries};
 }
 return {url:location.href,time_origin:performance.timeOrigin,export_at_ms:performance.now(),buffered_frames:frames.length,assets};
}
async function observe(session,url){
 const allowed=urls(url),ids=new Map(Object.values(allowed).map(v=>[v,[]]));
 const version=await session.send("Browser.getVersion"),browser={product:version.product,revision:version.revision,jsVersion:version.jsVersion};assert.deepEqual(browser,require("../statistical-diagnostic/pins.json").browser,"CHROME_IDENTITY");
 const evaluated=await session.send("Runtime.evaluate",{expression:"("+readPage.toString()+")("+JSON.stringify(url)+","+JSON.stringify(allowed)+")",returnByValue:true,awaitPromise:false,timeout:1000,userGesture:false});
 assert(!evaluated.exceptionDetails&&evaluated.result?.value,"PAGE_TIMING_UNAVAILABLE");const page=evaluated.result.value;
 session.on("Debugger.scriptParsed",p=>{const match=ids.get(p.url);if(match&&match.length<2)match.push([p.scriptId,p.executionContextId]);});
 await session.send("Debugger.enable");
 const source={};for(const [key,expected]of Object.entries(allowed)){
   const records=ids.get(expected);assert(records.length===1,"SCRIPT_ID_AMBIGUOUS");const [scriptId,contextId]=records[0];assert(typeof scriptId==="string"&&Number.isSafeInteger(contextId)&&contextId>0);
   const cas=await session.send("Runtime.evaluate",{contextId,expression:"location.href",returnByValue:true,timeout:1000,userGesture:false});assert(cas.result?.value===url,"SCRIPT_CONTEXT_MISMATCH");
   const code=(await session.send("Debugger.getScriptSource",{scriptId})).scriptSource;assert(typeof code==="string");
   source[key]={sha256:hash(code),bytes:Buffer.byteLength(code)};assert(source[key].sha256===pins[key].sha256&&source[key].bytes===pins[key].bytes,"PARSED_SOURCE_MISMATCH");
 }
 return {page,source,browser};
}
async function retain(session,options){
 let timer,outcome;
 try{assert(session);outcome=await Promise.race([observe(session,options.url),new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error("CDP_DEADLINE")),4000);})]);}
 catch(e){const reasons=["CHROME_IDENTITY","PAGE_TIMING_UNAVAILABLE","SCRIPT_ID_AMBIGUOUS","SCRIPT_CONTEXT_MISMATCH","PARSED_SOURCE_MISMATCH","CDP_DEADLINE"];outcome={error:reasons.includes(e.message)?e.message:"FORMATTER_OBSERVATION_UNAVAILABLE"};}finally{clearTimeout(timer);}
 fs.writeFileSync(options.output+".formatter.json",JSON.stringify(outcome)+"\n",{flag:"wx",mode:0o600});
}
module.exports={urls,readPage,observe,retain};
