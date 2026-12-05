"use strict";
const fs=require("node:fs"),path=require("node:path"),vm=require("node:vm"),assert=require("node:assert/strict"),hash=b=>require("node:crypto").createHash("sha256").update(b).digest("hex");
const [root,stockFile]=process.argv.slice(2),manifest=JSON.parse(fs.readFileSync(path.join(root,"variant-manifest.json"))),stock=fs.readFileSync(stockFile,"utf8");
assert.equal(hash(stock),manifest.source_asset_sha256);
const locale=process.env.EXPECT_LOCALE;
assert.equal(new Intl.NumberFormat().resolvedOptions().locale,locale);
function load(code){
 const calls=[];let tick=0;
 const NumberFormat=new Proxy(Intl.NumberFormat,{construct(target,args){calls.push(args);return Reflect.construct(target,args);}});
 const w={};vm.runInNewContext(code,{Intl:{NumberFormat},window:w,performance:{now:()=>++tick},document:{currentScript:{src:"http://127.0.0.1:9031/static/formatters.js?v=unit"}}});return {w,calls};
}
const values=[-1,0,-0,1,1.9,2.5,1234567,4294967296,Number.MAX_SAFE_INTEGER,Infinity,NaN,"10","11.8",null,undefined];
const original=load(stock);
for(const role of ["A","B"]){const code=fs.readFileSync(path.join(root,role,"formatters.js"),"utf8");assert.equal(hash(code),manifest.roles[role].asset_sha256);const {w,calls}=load(code),read=w.__metabrowserFormatterDiagnostic;
 const m=read();assert.equal(calls.length,role==="A"?1:0);assert.equal(m.first_use_begin_ms,null);assert(m.module_exit_ms>m.module_enter_ms);
 assert.deepEqual(Object.keys(w.MetabrowserFormatters),Object.keys(original.w.MetabrowserFormatters));
 assert.equal(w.MetabrowserFormatters.formatBytes(1200),original.w.MetabrowserFormatters.formatBytes(1200));assert.equal(read().first_use_begin_ms,null);
 for(const n of values){for(const k of ["formatInteger","formatFileCount"])assert.equal(w.MetabrowserFormatters[k](n),original.w.MetabrowserFormatters[k](n));}
 const e=read();assert(e.first_use_completed);assert.equal(calls.length,1);assert.equal(calls[0][0],undefined);assert.equal(JSON.stringify(calls[0][1]),'{"maximumFractionDigits":0}');
 const sort=role==="A"?[e.module_enter_ms,e.constructor_begin_ms,e.constructor_end_ms,e.module_exit_ms,e.first_use_begin_ms,e.first_use_end_ms]:[e.module_enter_ms,e.module_exit_ms,e.first_use_begin_ms,e.constructor_begin_ms,e.constructor_end_ms,e.first_use_end_ms];assert(sort.every((x,i)=>Number.isFinite(x)&&(i===0||x>sort[i-1])));
}
console.log(JSON.stringify({locale,roles:["A","B"],values:values.length}));
