"use strict";
const assert=require("node:assert/strict"),crypto=require("node:crypto");
const {LIMIT,PERIOD}=require("./window.cjs");
const hash=b=>crypto.createHash("sha256").update(b).digest("hex");
const order=(...x)=>assert(x.every((v,i)=>Number.isFinite(v)&&v>=0&&(!i||v>=x[i-1])),"UNORDERED_CLOCK");
const roles=["browser","server","capture-driver","renderer","network-service"];
const key=p=>`${p.role}/${p.pid}/${p.start_ticks}`;
function rowEligibility(row){
  const h=row.host,s=h.samples,missing=[];
  if(h.error)return {status:"observer_error",reason:h.error};
  if(h.reason==="4s observation limit")return {status:"cutoff_without_row_stop_receipt"};
  assert.equal(h.reason,"first row observed","ROW_HOST_REASON_INVALID");
  if(s.length<2)missing.push("too_few_samples");
  if(!s.length||s[0].begin_ms>row.navigate_send.mono_ms||s.at(-1).end_ms<row.observed_row.mono_ms)missing.push("row_not_enclosed");
  for(const role of roles)if(!s.some(v=>v.processes.some(p=>p.role===role&&p.threads.length)))missing.push(role+":threads_missing");
  if(!s.some(v=>v.cpu_pressure&&v.cgroup_cpu&&v.system_cpu))missing.push("host_counters_missing");
  return {status:missing.length?"insufficient":"eligible",missing};
}
function check(row,input,rawBytes,ext,validateCalibration){
  validateCalibration(row,input);const raw=JSON.parse(rawBytes),h=ext.host,r=row.host;
  assert.deepEqual(row.errors,[]);assert.equal(ext.status,"observed");assert.equal(ext.raw_sha256,hash(rawBytes));
  assert.equal(ext.url,row.url);assert.equal(ext.loader_id,row.loader_id);assert(row.loader_id);
  const u=new URL(row.url);assert.equal(u.searchParams.get("measurement_run_id"),raw.measurement_run_id);
  assert.equal(u.origin,raw.measurement_origin);assert.equal(raw.profile_started_at_ms,0);assert.equal(ext.time_origin,raw.time_origin_epoch_ms);
  if(input.first_trusted!=null)assert.equal(input.first_trusted.time_origin,raw.time_origin_epoch_ms,"INPUT_TIME_ORIGIN_MISMATCH");
  assert.deepEqual(ext.pids,[row.chrome_pid,row.server_pid,row.driver_pid]);
  assert.equal(ext.cleanup.status,"confirmed_exit");assert.equal(ext.cleanup.code,0);assert.equal(ext.cleanup.signal,null);
  assert.equal(ext.cleanup.term_sent,false);assert.equal(ext.cleanup.kill_sent,false);
  assert.equal(h.identity.pid,ext.sampler_pid);assert.equal(ext.cleanup.pid,ext.sampler_pid);
  assert(Number.isSafeInteger(h.identity.pid)&&h.identity.pid>1&&Number.isSafeInteger(h.identity.start_ticks)&&h.identity.start_ticks>0);
  assert(/^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(h.identity.uuid));
  assert.deepEqual(r.identity,h.identity,"SAMPLER_CHILD_MISMATCH");assert.deepEqual(r.controls,h.controls,"CONTROL_BASELINE_MISMATCH");
  assert.equal(h.controls.length,3);for(const [i,role] of roles.slice(0,3).entries()){
    const p=h.controls[i];assert.equal(p.role,role);assert.equal(p.pid,ext.pids[i]);assert(Number.isSafeInteger(p.start_ticks)&&p.start_ticks>0);
  }
  assert.equal(new Set(h.controls.map(p=>p.pid)).size,3);
  assert.equal(h.reason,"deadline");assert(!h.error);assert.equal(h.period_ms,PERIOD);
  assert.equal(h.deadline_ms,h.start_ms+LIMIT);order(h.start_ms,row.navigate_send.mono_ms,h.deadline_ms,h.ended_ms,ext.after_begin.mono_ms);
  assert(h.samples.length>=2&&h.samples.length<=LIMIT/PERIOD);
  const rowStop=r.reason==="first row observed"?r.samples.at(-1):null;
  assert(["first row observed","4s observation limit","observer error"].includes(r.reason));
  if(rowStop){assert.equal(rowStop.sample_kind,"row-stop");assert(rowStop.begin_ms>=row.observed_row.mono_ms,"ROW_READ_PRECEDES_OBSERVATION");}
  const prefix=rowStop?r.samples.slice(0,-1):r.samples;
  if(rowStop)assert.equal(rowStop.sequence,prefix.length,"ROW_PREFIX_TRUNCATED");
  assert.deepEqual(prefix,h.samples.slice(0,prefix.length),"ROW_PERIODIC_PREFIX_MISMATCH");
  if(r.reason==="4s observation limit")assert.deepEqual(r.samples,h.samples,"CUTOFF_STREAM_MISMATCH");
  assert(h.samples.every(s=>s.sample_kind==="periodic"));
  assert(h.samples.every((s,i)=>!i||s.sequence>h.samples[i-1].sequence),"PERIODIC_STREAM_REORDERED");
  const all=[...h.samples,...(rowStop?[rowStop]:[])].sort((a,b)=>a.sequence-b.sequence);
  assert.equal(new Set(all.map(s=>s.sequence)).size,all.length);
  for(const [i,s] of all.entries()){
    assert.equal(s.sequence,i);order(h.start_ms,s.begin_ms,s.proc_begin_ms,s.proc_end_ms,s.end_ms,h.deadline_ms);
    if(i){assert(s.begin_ms-all[i-1].begin_ms>=PERIOD-1e-6,"SAMPLE_START_BURST");assert(s.proc_begin_ms-all[i-1].proc_begin_ms>=PERIOD-1e-6,"PROC_START_BURST");order(all[i-1].end_ms,s.begin_ms);}
    assert(Number.isSafeInteger(s.roster_unreadable_state_count)&&s.roster_unreadable_state_count>=0);
    assert(Array.isArray(s.roster));const candidates=new Set();for(const p of s.roster){
      assert(Number.isSafeInteger(p.pid)&&p.pid>0&&Number.isSafeInteger(p.start_ticks)&&p.start_ticks>0&&[...roles,"unknown-chrome-descendant"].includes(p.role)&&!candidates.has(p.pid));candidates.add(p.pid);
    }
    const seen=new Set();for(const p of s.processes){
      assert(Number.isSafeInteger(p.pid)&&p.pid>0&&Number.isSafeInteger(p.start_ticks)&&p.start_ticks>0&&!seen.has(p.pid));seen.add(p.pid);
      assert(roles.includes(p.role));assert.equal(p.identity_verified,true,"PROCESS_POST_READ_IDENTITY_UNVERIFIED");assert(s.roster.some(v=>key(v)===key(p)),"PROCESS_NOT_IN_OBSERVED_ROSTER");assert(Array.isArray(p.threads));const tids=new Set();
      for(const t of p.threads){assert(t.length===4&&t.every(x=>Number.isSafeInteger(x)&&x>=0)&&!tids.has(t[0]));tids.add(t[0]);}
    }
  }
  assert(h.samples[0].end_ms<=row.navigate_send.mono_ms);
  if(h.excluded_read){const x=h.excluded_read;order(h.start_ms,x.begin_ms,x.proc_begin_ms,x.proc_end_ms,x.end_ms,h.ended_ms);
    assert(x.end_ms>h.deadline_ms);assert(x.begin_ms<h.deadline_ms,"READ_ATTEMPT_AFTER_DEADLINE");
    assert(x.sequence===all.length);assert(x.begin_ms-all.at(-1).begin_ms>=PERIOD-1e-6);
  }
  const later=ext.after_attempts;assert.equal(later.length,3);
  for(const k of ["mono_ms","epoch_ms"])order(row.before.before[k],row.before.after[k],row.navigate_send[k],row.navigate_ack[k],row.observed_row[k],input.stages.after_cal_end[k],ext.after_begin[k],...later.flatMap(b=>[b.before[k],b.after[k]]),ext.after_end[k]);
  let last=row.after_calibrations.at(-1).cdp_s;for(const b of later){assert(b.cdp_s>last&&b.before.mono_ms<b.after.mono_ms&&b.before.epoch_ms<=b.after.epoch_ms);last=b.cdp_s;}
  const narrow=b=>b.after.mono_ms-b.before.mono_ms<=8&&b.after.epoch_ms-b.before.epoch_ms<=8;
  const after=later.find(narrow);assert(after&&narrow(row.before));
  const doc=row.cdp.rows.filter(v=>v.role==="document"&&v.method==="requestWillBeSent");
  assert.equal(doc.length,1);const d=doc[0];assert(!row.cdp.overflow&&d.redirect===false&&d.loaderId===row.loader_id&&d.url_sha256===hash(row.url));
  order(row.before.cdp_s,d.timestamp,row.after.cdp_s);order(row.navigate_send.mono_ms,d.host_ms,row.observed_row.mono_ms);
  // Offset agreement alone cannot detect jointly shifted wall/CDP request clocks.
  order(row.navigate_send.epoch_ms-5,d.wallTime*1000,row.observed_row.epoch_ms+5);
  order(row.navigate_send.epoch_ms-5,raw.time_origin_epoch_ms,row.navigate_ack.epoch_ms+5);
  order(raw.time_origin_epoch_ms,raw.time_origin_epoch_ms+raw.first_row_ms,row.observed_row.epoch_ms+5);
  const offset=1000*(d.wallTime-d.timestamp);assert(Number.isFinite(offset));
  const calibrations=[row.before,row.after,after];
  for(const b of [row.before,...row.after_calibrations,...later])order(b.before.epoch_ms-3,offset+1000*b.cdp_s,b.after.epoch_ms+3);
  const low=calibrations.map(b=>b.before.mono_ms-b.cdp_s*1000),high=calibrations.map(b=>b.after.mono_ms-b.cdp_s*1000);
  assert(Math.max(...low)<=Math.min(...high)+2,"CLOCK_OFFSET_DRIFT");
  assert(d.timestamp*1000+Math.min(...low)-5<=d.host_ms,"DOCUMENT_DELIVERY_PRECEDES_REQUEST");
  const anchor=raw.time_origin_epoch_ms-offset;
  return {samples:all,periodic_samples:h.samples,controls:h.controls,deadline:h.deadline_ms,start:h.start_ms,min:anchor+Math.min(...low)-3,max:anchor+Math.max(...high)+3,
    url:row.url,origin:raw.time_origin_epoch_ms,time_origin:raw.time_origin_epoch_ms,raw_sha256:ext.raw_sha256,measurement_run_id:raw.measurement_run_id,
    row_host_eligibility:rowEligibility(row),input_origin_status:input.first_trusted==null?"first_trusted_absent":"matched",window:raw.window_ms};
}
function processCoverage(c,covered){
  const issues=[],processes=[];
  if(c.samples.some(s=>s.roster_unreadable_state_count>0))issues.push({role:"process_census",status:"unidentified_census_state"});
  if(c.samples.some(s=>s.roster?.some(p=>p.role==="unknown-chrome-descendant")))issues.push({role:"process_census",status:"unknown_chrome_descendant"});
  const baseline=c.controls??[];
  for(const b of baseline)if(c.samples.some(s=>s.processes.filter(p=>key(p)===key(b)).length!==1))issues.push({role:b.role,status:"fixed_control_identity_missing_or_changed"});
  for(const role of roles){
    const across=c.samples.map(s=>(s.roster??s.processes).filter(p=>p.role===role));
    const ids=new Set(across.flat().map(key));
    if(ids.size!==1||across.some(a=>a.length!==1))issues.push({role,status:ids.size>1?"candidate_set_changed_or_ambiguous":"candidate_missing"});
    if(covered.some(s=>s.processes.filter(p=>p.role===role).length!==1))issues.push({role,status:"candidate_counters_missing_or_ambiguous"});
  }
  for(const p of covered[0].processes){
    if(roles.slice(0,3).includes(p.role)&&!baseline.some(b=>key(b)===key(p)))continue;
    const series=covered.map(s=>s.processes.filter(q=>key(q)===key(p)));
    if(series.some(a=>a.length!==1)){issues.push({role:p.role,status:"interval_identity_missing_or_changed"});continue;}
    const threads=series.map(a=>a[0].threads.filter(t=>t[0]===p.pid));
    if(threads.some(a=>a.length!==1)){issues.push({role:p.role,status:"main_tid_missing"});continue;}
    const counters=threads.map(a=>a[0]);
    if([1,2,3].some(k=>counters.some((t,i)=>i&&t[k]<counters[i-1][k]))){issues.push({role:p.role,status:"counter_reset"});continue;}
    processes.push({role:p.role,pid:p.pid,start_ticks:p.start_ticks,main_tid_cpu_ns:counters.at(-1)[1]-counters[0][1],main_tid_runnable_wait_ns:counters.at(-1)[2]-counters[0][2]});
  }
  return {issues,descriptive_processes:processes};
}
function interval(c,begin,end){
  const base={diagnostic_only:true,page_marks_binding:"caller_required",renderer_attribution:"target_to_pid_unverified"};
  const result=(status,extra={})=>({...base,status,...extra});
  if(begin==null||end==null)return result("absent_mark");
  order(begin,end,c.window);
  if(c.max+end>c.deadline)return result("after_deadline");
  if(end-begin<PERIOD)return result("narrower_than_period");
  const left=c.samples.findLastIndex(s=>s.end_ms<=c.min+begin),right=c.samples.findIndex(s=>s.begin_ms>=c.max+end);
  if(left<0||right<=left)return result("unbracketed");
  const covered=c.samples.slice(left,right+1),first=covered[0],last=covered.at(-1);
  const uncertainty={begin_edge_ms:c.max+begin-first.begin_ms,end_edge_ms:last.end_ms-(c.min+end)};
  if(uncertainty.begin_edge_ms>PERIOD*2||uncertainty.end_edge_ms>PERIOD*2||covered.some((s,i)=>i&&s.end_ms-covered[i-1].begin_ms>PERIOD*2))return result("edge_uncertainty_exceeds_bound",{uncertainty});
  const coverage=processCoverage(c,covered);
  if(covered.some(s=>!s.system_cpu||!s.cgroup_cpu||!s.cpu_pressure||!s.cgroup_pressure))coverage.issues.push({role:"host",status:"host_counters_missing"});
  if(c.row_host_eligibility?.status==="insufficient"||c.row_host_eligibility?.status==="observer_error")coverage.issues.push({role:"row_host",status:c.row_host_eligibility.status});
  return result(coverage.issues.length?"process_counters_insufficient":"enclosing_sample_counters",{sample_begin_ms:first.begin_ms,sample_end_ms:last.end_ms,uncertainty,...coverage});
}
function horizon(c,receipt,validateMarks){
  if(typeof validateMarks!=="function")return {status:"unbound_marks",diagnostic_only:true};
  const {binding,marks}=validateMarks(receipt,c);
  assert.deepEqual(binding,{url:c.url,raw_sha256:c.raw_sha256,time_origin:c.time_origin,measurement_run_id:c.measurement_run_id},"MARK_BINDING_MISMATCH");
  const ends=["constructor_end","first_use_end","populated_count","same_folder_ready"].map(k=>marks[k]);
  if(ends.some(x=>x==null))return {status:"required_mark_absent",diagnostic_only:true};
  ends.forEach(x=>order(x,c.window));const last=Math.max(...ends),coverage=interval(c,0,last);
  coverage.page_marks_binding="validated_receipt";
  return {status:"bound_diagnostic_marks",diagnostic_only:true,last_required_page_ms:last,coverage};
}
module.exports={check,interval,horizon,rowEligibility,processCoverage};
