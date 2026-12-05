import assert from "node:assert/strict";
import fs from "node:fs";
import {test} from "node:test";
import {admit, gateClock, boundaryCall, createFullRunner, processRows} from "./quiet-boundary.mjs";

test("one post-index insertion leaves all stock measurement and verdict bytes intact", () => {
  const stock=fs.readFileSync("apps/macos/webkit-gate/run.mjs","utf8");
  const runner=createFullRunner(stock);
  assert.equal(runner.split(boundaryCall).length,2);
  assert.equal(runner.replace(boundaryCall,""),stock);
  const hook=runner.indexOf(boundaryCall);
  assert(runner.indexOf("...(await awaitTreemapIndex(server.origin))")<hook);
  assert(hook<runner.indexOf("load_start: loadAverage()") && hook<runner.indexOf("for (const engine of order)"));
  assert.throws(()=>createFullRunner(stock+" "));
});
function fixture(loads) {
  let i=0;
  const rows=[], waits=[], samples=[];
  const hooks={maximum:3,load:()=>[loads[Math.min(i++,loads.length-1)],2,2],
    write:r=>rows.push(r),wait:ms=>{waits.push(ms);return Promise.resolve();},
    processes:async()=>{samples.push(i);return {top:[]};},now:()=>"fixture"};
  return {rows,waits,samples,hooks};
}
test("a new high reading resets admission; quiet samples never start extra process scans",async()=>{
  const f=fixture([3,3,3,3,3,3,3.1,3,3,3,3,3,3,3]);
  await admit(f.hooks);
  assert.deepEqual(f.samples,[1,7]);assert.equal(f.waits.length,13);
  assert(f.waits.every(ms=>ms===10000));
  assert.deepEqual(f.rows.filter(r=>r.accepted).map(r=>[r.sample,r.streak]),[[13,7]]);
});
test("sustained overload refuses after 97 receipts without admitting a warmup",async()=>{
  const f=fixture([4]);await assert.rejects(admit(f.hooks));
  assert.equal(f.rows.length,97);assert.equal(f.waits.length,96);
  assert(!f.rows.some(x=>x.accepted));
});
test("process diagnostics expose at most eight ranked PIDs and only approved name categories",()=>{
  const lines=Array.from({length:14},(_,i)=>[i+1,1,i,100+i,i===13?"Google Chrome Helper":"private job name"].join(" "));
  const rows=processRows(lines.join("\n"));
  assert.equal(rows.length,8);assert.equal(rows[0].family,"chrome");
  assert(rows.slice(1).every(x=>x.family==="other"));assert(!JSON.stringify(rows).includes("private"));
});

test("only actual quiet wait is excluded from the original work budget",()=>{
  let clock=0, expired=0;
  const armed=[];
  const timer=gateClock(1000,()=>{expired++;},{now:()=>clock,schedule:(_fn,ms)=>{armed.push(ms);return ms;},cancel:()=>{}});
  clock=350;timer.notice("quiet-boundary-begin");
  clock=60000;timer.notice("quiet-boundary-end");
  assert.deepEqual(armed,[1000,17*60000,650]);assert(timer.resumed());assert.equal(expired,0);
  timer.notice("quiet-boundary-begin");assert.equal(expired,1);
  timer.stop();
});
