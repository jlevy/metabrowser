"use strict";
const {strict:assert}=require("node:assert");
const names=["missing","null","wrong_type","non_integer","out_of_range","negative","zero","positive"];
const bucket=()=>Object.fromEntries(names.map(n=>[n,0]));
const int32=v=>Number.isInteger(v)&&v>=-2147483648&&v<=2147483647;
function classify(parent,key){
 if(!parent||typeof parent!=="object"||!Object.hasOwn(parent,key))return "missing";
 const v=parent[key];if(v===null)return "null";if(typeof v!=="number")return "wrong_type";
 if(!Number.isInteger(v))return "non_integer";if(!int32(v))return "out_of_range";return v===0?"zero":v<0?"negative":"positive";
}
function audit(log,declared=new Map()){
 assert(Array.isArray(log.events)&&log.events.length<=250000,"NETLOG_EVENT_LIMIT");
 const counts={events:log.events.length,source_id:bucket(),dependency_id:bucket(),dependency_absent:0,event_type_unknown:0,source_type_unknown:0,dependency_type_unknown:0,identity_type_conflict:0,
   phase:{none:0,begin:0,end:0,invalid:0},invalid_rows:0};
 const types=new Set(Object.values(log.constants.logSourceType)),events=new Set(Object.values(log.constants.logEventTypes));
 function bind(ref){
  if(!int32(ref?.id)||ref.id===0||!int32(ref?.type)||!types.has(ref.type))return true;
  if(declared.has(ref.id))return declared.get(ref.id)===ref.type;
  declared.set(ref.id,ref.type);return true;
 }
 for(const e of log.events){
  const src=e?.source,dep=e?.params?.source_dependency,hasDep=Object.hasOwn(e?.params??{},"source_dependency");const id=classify(src,"id");counts.source_id[id]++;
  if(hasDep)counts.dependency_id[classify(dep,"id")]++;else counts.dependency_absent++;
  const eventOK=int32(e?.type)&&events.has(e.type),sourceOK=int32(src?.type)&&types.has(src.type),depOK=!hasDep||(int32(dep?.type)&&types.has(dep.type));
  if(!eventOK)counts.event_type_unknown++;if(!sourceOK)counts.source_type_unknown++;if(!depOK)counts.dependency_type_unknown++;
  const phase=e?.phase,phaseOK=Number.isInteger(phase)&&phase>=0&&phase<=2;
  counts.phase[phaseOK?["none","begin","end"][phase]:"invalid"]++;
  const sourceBound=bind(src),dependencyBound=bind(dep),consistent=sourceBound&&dependencyBound;
  if(!consistent)counts.identity_type_conflict++;
  if(!consistent||!int32(src?.id)||!eventOK||!sourceOK||!depOK||hasDep&&!int32(dep?.id)||!phaseOK)counts.invalid_rows++;
 }
 return counts;
}
function verifyCounts(c){
 const template=audit({events:[],constants:{logSourceType:{},logEventTypes:{}}});
 function shape(value,ref){if(typeof ref==="number"){assert(Number.isSafeInteger(value)&&value>=0&&value<=250000);return;}
  assert(value&&typeof value==="object"&&!Array.isArray(value));assert.deepEqual(Object.keys(value).sort(),Object.keys(ref).sort());for(const k of Object.keys(ref))shape(value[k],ref[k]);}
 shape(c,template);const sum=obj=>Object.values(obj).reduce((a,b)=>a+b,0);
 assert.equal(sum(c.source_id),c.events);assert.equal(sum(c.dependency_id)+c.dependency_absent,c.events);assert.equal(sum(c.phase),c.events);
 for(const k of ["dependency_absent","event_type_unknown","source_type_unknown","dependency_type_unknown","identity_type_conflict","invalid_rows"])assert(c[k]<=c.events);
 assert(c.identity_type_conflict<=c.invalid_rows);return c;
}
module.exports={int32,audit,verifyCounts};
