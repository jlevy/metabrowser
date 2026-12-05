"use strict";
const assert=require("node:assert/strict");
const vm=require("node:vm");
const fs=require("node:fs");
const {prepare,once}=require("./prepare.cjs");
const output=prepare();
for(const source of Object.values(output))new vm.Script(source);
assert.throws(()=>once("xx", "x", "y"),/Non-unique/);
const {observerSource,alignClock}=require("./prepared/frame-trace-hook.cjs");
const listeners=new Map(),observers=[];
let now=0;
const context={window:{},document:{documentElement:{},addEventListener:(name,cb)=>listeners.set(name,cb),removeEventListener:(name)=>listeners.delete(name),querySelector:()=>null,querySelectorAll:()=>[]},
  performance:{now:()=>++now,timeOrigin:1234,mark:()=>({startTime:++now})},
  getComputedStyle:()=>({fontSize:"16px"}),
  PerformanceObserver:class {constructor(cb){this.cb=cb;observers.push(this);}observe(options){this.options=options;}takeRecords(){return [];}disconnect(){}}};
context.window.top=context.window;
vm.runInNewContext(observerSource("mock","metabrowser-performance-input-sentinel",2),context);
assert.equal(observers[0].options.durationThreshold,16);
const click=listeners.get("click");
click({isTrusted:false,target:{id:"metabrowser-performance-input-sentinel"}});
click({isTrusted:true,target:{id:"different"}});
for(let i=0;i<3;i++)click({isTrusted:true,target:{id:"metabrowser-performance-input-sentinel"},type:"click",timeStamp:10+i});
observers[0].cb({getEntries:()=>[{name:"click",interactionId:1,startTime:10,processingStart:11,processingEnd:12,duration:16,target:{id:"metabrowser-performance-input-sentinel"}}]});
const page=context.window.__metabrowserFrameTrace.collect();
assert.equal(page.receipts_seen,3);assert.equal(page.receipts.length,2);assert.equal(page.receipts_dropped,1);
assert.equal(page.entries[0].observation_source,"callback");assert.equal(listeners.size,0);
assert.equal(alignClock([{name:"x-start",pid:1,tid:2,ts:101000},{name:"x-end",pid:1,tid:2,ts:111000}],{start_mark_ms:1,end_mark_ms:11},"x",1000).status,"aligned");
assert.equal(alignClock([],{start_mark_ms:1,end_mark_ms:11},"x",1000).status,"unavailable");
(async()=>{
  const callbacks=new Map();
  const state=await require("./timing.cjs").start({on:(key,cb)=>callbacks.set(key,cb),send:async()=>({})});
  callbacks.get("Network.requestWillBeSent")({requestId:"1",timestamp:1,wallTime:2,request:{url:"http://127.0.0.1/view/",method:"GET",postData:"omit"},initiator:{type:"script",stack:{private:"omit"}},redirectResponse:{headers:{private:"omit"}}});
  assert.equal(state.events[0].initiatorType,"script");
  assert.ok(!JSON.stringify(state.events).includes("omit"));
  for(let n=0;n<4096;n++)callbacks.get("Network.loadingFinished")({requestId:String(n),timestamp:n,encodedDataLength:10});
  assert.equal(state.events.length,4096);assert.equal(state.seen,4097);
  fs.writeFileSync(__dirname+"/smoke.json",JSON.stringify({status:"passed",checks:["pinned preparation anchors and syntax","bounded trusted receipt collection and overflow","observer callback source","clock alignment refusal","scalar-only CDP retention and overflow"],browser_launched:false,product_launched:false},null,2)+"\n");
  process.stdout.write("Static/mock JS checks passed; no browser or product launched.\n");
})().catch(error=>{process.stderr.write(String(error.stack)+"\n");process.exitCode=1;});
