"use strict";
const {test}=require("node:test"),assert=require("node:assert/strict");
const {observeInput}=require("./order-observation.cjs"),{units,shards}=require("./schedule.cjs");
test("order reversal is one fixed host, neither then both",()=>{assert.deepEqual(shards,["pilot"]);assert.deepEqual(units("pilot").map(u=>[u.id,u.kind,u.roles]),[["pilot-u01","neither",["held"]],["pilot-u02","both",["held"]]]);assert.throws(()=>units("h01"));});
test("page event observations survive missing controlled input and cannot become qualification",()=>{
 const origin=10000,stamp=t=>({mono_ms:t,epoch_ms:origin+t}),stages={};
 ["observed_row","stop_row_return","sentinel_begin","sentinel_done"].forEach((k,i)=>stages[k]=stamp(i));
 const pulses=[0,1].map(i=>{let n=10+40*i;const p={};for(const k of ["move","press","release"])for(const e of ["send","wire_send","wire_reply","ack"]){const name=k+"_"+e;p[name]=stamp(n++);if(i===0&&["send","ack"].includes(e))stages[name]=p[name];}return p;});
 const t={stages,pulses,first_trusted:{is_trusted:true,time_origin:origin,event_timestamp:36,listener_now:37},page_events:{mousemove:[[11,12]],mousedown:[],mouseup:[],click:[[36,37]]}};
 const v=observeInput(t,origin,false);assert.deepEqual(v.trusted_page_events.click[0].listener_wire_window_candidates,[]);assert.equal(v.trusted_page_events.mousemove[0].event_to_listener_ms,1);assert.deepEqual(v.driver_pulses[0],{move:1,press:1,release:1});assert(!("stock_admitted" in v));assert(!("four_source" in v));
 for(const wrong of [x=>x.pulses[0].move_wire_reply=stamp(9),x=>x.page_events.mousemove=[[12,11]],x=>x.first_trusted.time_origin++,x=>x.first_trusted.is_trusted=false]){const x=structuredClone(t);wrong(x);assert.throws(()=>observeInput(x,origin,false));}
});
