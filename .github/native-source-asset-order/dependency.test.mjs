import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
import {test} from "node:test";
const root=new URL("../../",import.meta.url);
const read=name=>fs.readFileSync(new URL(name,root),"utf8");
const names=["view-composition","plugin-sdk-views","view-header"],bundles=["view-composition","sdk-views","view-header"];
const permutations=[[0,1,2],[0,2,1],[1,0,2],[1,2,0],[2,0,1],[2,1,0]];
const files=names.map(n=>read(`src/metabrowser/static/${n}.js`));
function sandbox(arm="baseline"){
  const scripts=[],events=[],listeners=new Map();let clock=0;
  const w={__mbTaskConfig:{condition:"app",arm,slot:"test"},location:{origin:"http://127.0.0.1:1",href:"http://127.0.0.1:1/view/minified-2mib.txt"},
    performance:{now:()=>++clock,timeOrigin:1,getEntriesByType:()=>[]},URL,TextEncoder,
    metabrowser:{registerView(){},escapeHtml:s=>s,delegateOwnerAttribute:()=>"",ownDelegate:()=>"",formatSize:()=>""},
    addEventListener:(name,fn)=>{const set=listeners.get(name)||new Set();set.add(fn);listeners.set(name,set);},removeEventListener:(name,fn)=>listeners.get(name)?.delete(fn),
    dispatchEvent:event=>{events.push(event.type);for(const fn of listeners.get(event.type)||[])fn(event);},CustomEvent:class{constructor(type,options){this.type=type;this.detail=options.detail;}},
    METABROWSER_ASSET_BUNDLES:Object.fromEntries(names.map((n,i)=>[bundles[i],[{src:`/static/${n}.js?v=pin`,...(i===1?{provides:"MetabrowserSourceLineAnchors"}:i===2?{provides:"MetabrowserViewHeader"}:{})}]])),
    document:{addEventListener(){},currentScript:null,createElement:()=>({async:true,remove(){}}),head:{appendChild:s=>scripts.push(s)}}};
  w.window=w;w.globalThis=w;const ctx=vm.createContext(w);
  return {w,ctx,scripts,events,evalFile:i=>{w.document.currentScript={src:`http://127.0.0.1:1/static/${names[i]}.js?v=pin`};vm.runInContext(files[i],ctx);w.document.currentScript=null;}};
}
const tick=()=>new Promise(resolve=>setImmediate(resolve));
test("exact three modules evaluate independently and in all six permutations",()=>{
  for(let i=0;i<3;i++){const s=sandbox();s.evalFile(i);}
  let keys;
  for(const order of permutations){const s=sandbox();for(const i of order)s.evalFile(i);
    assert.equal(typeof s.w.MetabrowserViewComposition.createLifecycle,"function");assert.equal(typeof s.w.MetabrowserViewHeader.create,"function");
    assert.equal(typeof s.w.MetabrowserSourceLineAnchors.mount,"function");assert.equal(typeof s.w.metabrowser.renderSourceView,"function");
    const actual=Object.keys(s.w.metabrowser).sort();if(keys)assert.deepEqual(actual,keys);keys=actual;
  }
});
test("actual Promise-all handshake never mounts early under any evaluation order",async()=>{
  const app=read("src/metabrowser/static/app.js"),start=app.indexOf("async function loadViewComposition() {"),end=app.indexOf("\nfunction disposeActivePluginViews",start);
  assert(start>0&&end>start);
  for(const arm of ["baseline","bypass"])for(const order of permutations){
    const s=sandbox(arm);vm.runInContext(read(".github/native-source-asset-order/order-observer.js"),s.ctx);vm.runInContext(read("src/metabrowser/static/asset-loader.js"),s.ctx);
    s.w._perf={measureAsync:(_label,fn)=>fn()};vm.runInContext("let pluginViewLifecycle=null;\n"+app.slice(start,end)+"\nglobalThis.startComposition=loadViewComposition;",s.ctx);
    let settled=false;const pending=s.w.startComposition().then(value=>{settled=true;return value;});await tick();assert.equal(s.scripts.length,3);
    // Repeated consumers share each original script, even while evaluation is held.
    const shared=s.w.MetabrowserAssets.ensureAsset("sdk-views");await tick();assert.equal(s.scripts.length,3);
    for(const [position,i] of order.entries()){
      assert.equal(s.scripts[i].async,arm==="bypass");s.evalFile(i);s.scripts[i].onload();await tick();assert.equal(settled,position===2);
    }
    const ready=await pending;await shared;assert.equal(typeof ready.lifecycle.begin,"function");
    const receipt=s.w.__mbAssetOrderFinish();assert.equal(receipt.insertions.length,3);assert.equal(receipt.events.length,6);assert.equal(receipt.overflow,0);
    assert.equal(Object.values(receipt.ready).every(Boolean),true);
  }
});
test("ordinary scripts stay ordered and malformed target bundle fails closed",async()=>{
  const s=sandbox("bypass");s.w.METABROWSER_ASSET_BUNDLES.other=[{src:"/static/other.js"}];
  vm.runInContext(read(".github/native-source-asset-order/order-observer.js"),s.ctx);vm.runInContext(read("src/metabrowser/static/asset-loader.js"),s.ctx);
  const pending=s.w.MetabrowserAssets.ensureAsset("other");await tick();assert.equal(s.scripts[0].async,false);s.scripts[0].onload();await pending;
  const broken=sandbox("bypass");broken.w.METABROWSER_ASSET_BUNDLES["sdk-views"].push({src:"/static/extra.js"});
  vm.runInContext(read(".github/native-source-asset-order/order-observer.js"),broken.ctx);vm.runInContext(read("src/metabrowser/static/asset-loader.js"),broken.ctx);
  await assert.rejects(broken.w.MetabrowserAssets.ensureAsset("sdk-views"),/one classic script/);assert.equal(broken.scripts.length,0);
});
test("original provided-global validation rejects a missing SDK despite load event",async()=>{
  const s=sandbox("bypass");vm.runInContext(read(".github/native-source-asset-order/order-observer.js"),s.ctx);vm.runInContext(read("src/metabrowser/static/asset-loader.js"),s.ctx);
  const pending=s.w.MetabrowserAssets.ensureAsset("sdk-views");const refusal=assert.rejects(pending,/did not provide/);await tick();s.scripts[0].onload();await refusal;
  const q=s.w.__mbAssetOrderFinish();assert.equal(q.events.length,1);assert.equal(q.events[0].edge,"enter");
});
