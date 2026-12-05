"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path"),crypto=require("node:crypto");
const {target,roles,expectedUrls,urlDigest}=require("./network.cjs"),{units,experiment}=require("./schedule.cjs");
const digest=b=>crypto.createHash("sha256").update(b).digest("hex");
const json=p=>JSON.parse(fs.readFileSync(p));
const finite=Number.isFinite;
function sequence(...xs){assert(xs.every((x,i)=>finite(x)&&x>=0&&(i===0||x>=xs[i-1])));}
function within(value,low,high,epsilon=0){assert([value,low,high].every(finite)&&low<=high&&value>=low-epsilon&&value<=high+epsilon);}
function serverRows(text,url,arm){
  const origin=new URL(url).origin, rows=[];
  for(const line of text.split("\n")){
    const m=line.match(/metabrowser request t=([\d.]+) -> ([\d.]+) \((\d+) ms\) method=GET path=(\S+) status=(\d+) bytes=(\d+) start_ms=([\d.]+) phases=.* end_ms=([\d.]+)\s*$/);
    if(!m)continue;
    const full=origin+m[4],role=target(full,url,arm);
    if(role)rows.push({role,url_sha256:urlDigest(full),arrived_epoch_ms:Number(m[1])*1000,returned_epoch_ms:Number(m[2])*1000,
      duration_int_ms:Number(m[3]),status:Number(m[5]),bytes:Number(m[6]),start_ms:Number(m[7]),end_ms:Number(m[8])});
  }
  return rows;
}
function reviewTrace(data,log,side,server,raw,arm,input){
  require("./calibration.cjs").validateCalibration(data,input);
  const url=side.requested_url,urls=expectedUrls(url,arm), navEpoch=side.browser.time_origin_epoch_ms;
  require("./binding-check.cjs").netlogBindings(log,url,side,arm);
  assert.equal(data.url,url);assert.deepEqual(data.errors,[]);assert.equal(data.cdp.overflow,false);
  sequence(raw.first_row_render_ms,raw.first_row_ms);assert(finite(navEpoch)&&navEpoch>0);
  const stamps=[data.before.before,data.before.after,data.navigate_send,data.navigate_ack,data.observed_row,data.after.before,data.after.after];
  sequence(...stamps.map(s=>s.mono_ms));sequence(...stamps.map(s=>s.epoch_ms));sequence(data.before.cdp_s,data.after.cdp_s);
  const samples=data.host.samples;assert(!data.host.error && data.host.reason==="first row observed" && samples?.length>=2);
  sequence(...samples.flatMap(s=>[s.begin_ms,s.end_ms]));
  assert(samples[0].begin_ms<=data.navigate_send.mono_ms && samples.at(-1).end_ms>=data.observed_row.mono_ms);
  const seen=new Set(samples.flatMap(s=>s.processes.filter(p=>p.threads.length).map(p=>p.role)));
  for(const role of ["capture-driver","server","browser","network-service","renderer"])assert(seen.has(role));
  assert(samples.some(s=>s.cpu_pressure && s.cgroup_cpu && s.system_cpu));
  const cal=[data.before,data.after].map(b=>({min_host_minus_cdp_ms:b.before.mono_ms-b.cdp_s*1000,max_host_minus_cdp_ms:b.after.mono_ms-b.cdp_s*1000,
    min_host_epoch_minus_cdp_ms:b.before.epoch_ms-1-b.cdp_s*1000,max_host_epoch_minus_cdp_ms:b.after.epoch_ms+1-b.cdp_s*1000}));
  const window=[data.navigate_send.epoch_ms,data.observed_row.epoch_ms], tolerance=5; // wall ticks and bounded calibration, never causal order within this tolerance
  for(const c of cal){
    within(c.max_host_epoch_minus_cdp_ms-c.min_host_epoch_minus_cdp_ms,0,10);
    within(c.max_host_minus_cdp_ms-c.min_host_minus_cdp_ms,0,8);
  }
  for(const ms of [navEpoch,navEpoch+raw.first_row_ms])within(ms,...window,tolerance);
  const phases={};
  assert.equal(new Set(roles.flatMap(k=>log.roots[k])).size,3);
  assert.equal(side.browser.css.filter(x=>x.startup_style_by_probe_rule).length,2);
  assert.equal(typeof data.loader_id,"string");assert(data.loader_id.length);
  for(const role of roles){
    const expected=urlDigest(urls[role]),events=data.cdp.rows.filter(x=>x.role===role);
    const get=k=>{const rows=events.filter(x=>x.method===k);assert.equal(rows.length,1);return rows[0];};
    const req=get("requestWillBeSent"),headers=get("responseReceived"),end=get("loadingFinished");
    assert.equal(req.loaderId,data.loader_id);assert.equal(headers.loaderId,data.loader_id);
    assert.equal(typeof req.id,"string");assert(req.id.length);
    assert(events.every(x=>x.id===req.id && x.url_sha256===expected && ["requestWillBeSent","responseReceived","loadingFinished","dataReceived"].includes(x.method)));
    assert.equal(headers.response_url_sha256,expected);assert.equal(req.redirect,false);assert.equal(headers.cache,false);assert.equal(headers.status,200);
    assert(Number.isSafeInteger(headers.connectionId)&&headers.connectionId>=0 && typeof headers.reused==="boolean");
    sequence(req.timestamp,headers.timestamp);sequence(req.timestamp,end.timestamp);sequence(...events.map(e=>e.host_ms));
    const chunks=events.filter(e=>e.method==="dataReceived");assert(chunks.length>0);
    sequence(headers.timestamp,...chunks.map(e=>e.timestamp));
    for(const c of chunks){sequence(c.dataLength);sequence(c.encodedDataLength);}
    const rt=role==="document"?side.browser.navigation:side.browser.css.filter(x=>x.name===urls[role]&&x.startup_style_by_probe_rule);
    assert.equal(rt.length,1);const r=rt[0];assert.equal(r.name,urls[role]);
    sequence(r.fetchStart,r.requestStart,r.responseStart,r.responseEnd);
    const epoch=t=>navEpoch+t, arrival=epoch(r.requestStart),headersAt=epoch(r.responseStart),endAt=epoch(r.responseEnd);
    for(const t of [epoch(r.fetchStart),arrival,headersAt,endAt])within(t,...window,tolerance);
    const srv=server.filter(x=>x.role===role);assert.equal(srv.length,1);
    const s=srv[0];assert.equal(s.url_sha256,expected);assert.equal(s.status,200);assert(Number.isSafeInteger(s.bytes)&&s.bytes>0);
    sequence(s.arrived_epoch_ms,s.returned_epoch_ms);sequence(s.start_ms);sequence(s.end_ms);
    within(s.start_ms,0,s.end_ms,0.55);within(s.returned_epoch_ms-s.arrived_epoch_ms,s.end_ms,s.end_ms,1.1);within(s.duration_int_ms,s.end_ms,s.end_ms,0.55);
    for(const t of [s.arrived_epoch_ms,s.returned_epoch_ms])within(t,...window,tolerance);
    within(s.arrived_epoch_ms,arrival,headersAt,tolerance);within(s.arrived_epoch_ms+s.start_ms,arrival,headersAt,tolerance);
    const offset=1000*(req.wallTime-req.timestamp);assert(finite(offset)&&offset>0);
    for(const b of cal)within(offset,b.min_host_epoch_minus_cdp_ms,b.max_host_epoch_minus_cdp_ms,2);
    within(log.tick_to_unix_ms,offset,offset,tolerance);
    for(const e of events){
      within(e.timestamp,data.before.cdp_s,data.after.cdp_s);
      within(e.timestamp*1000+offset,...window,tolerance);
      within(e.host_ms,data.navigate_send.mono_ms,data.observed_row.mono_ms);
    }
    const timing=headers.timing;sequence(timing.requestTime);sequence(timing.sendStart,timing.sendEnd,timing.receiveHeadersEnd);
    for(const bracket of data.after_calibrations??[data.after]){
      sequence(bracket.before.mono_ms,bracket.after.mono_ms);sequence(bracket.before.epoch_ms,bracket.after.epoch_ms);
      within(offset,bracket.before.epoch_ms-1-bracket.cdp_s*1000,bracket.after.epoch_ms+1-bracket.cdp_s*1000,2);
    }
    assert(timing.requestTime*1000+timing.receiveHeadersEnd<=end.timestamp*1000+1);
    within(timing.requestTime*1000+offset+timing.sendStart,epoch(r.fetchStart),headersAt,tolerance);
    within(timing.requestTime*1000+offset+timing.receiveHeadersEnd,arrival,endAt,tolerance);
    assert.equal(log.roots[role].length,1);
    const root=log.roots[role][0],bindings=log.bindings.filter(b=>b.id===root);
    sequence(...bindings.map(b=>b.ms));
    assert(bindings.length && bindings.every(b=>b.role===role && b.url_sha256===expected));
    assert(bindings.every(b=>b.ms+log.tick_to_unix_ms>=epoch(r.fetchStart)-tolerance && b.ms+log.tick_to_unix_ms<=endAt+tolerance));
    const sockets=log.sockets[role];
    assert(Array.isArray(sockets) && sockets.length && sockets.every(s=>require("./wire-shapes.cjs").int32(s)&&s!==0));
    const reads=log.events.filter(e=>sockets.includes(e.id)&&e.source_type==="SOCKET"&&e.type==="SOCKET_BYTES_RECEIVED"&&Number.isSafeInteger(e.byte_count)&&e.byte_count>0
      && e.ms+log.tick_to_unix_ms>=arrival-tolerance && e.ms+log.tick_to_unix_ms<=endAt+tolerance);
    assert(reads.length);
    phases[role]={url_sha256:expected,cdp_request_id:req.id,netlog_url_request:root,netlog_socket_candidates:sockets,connection_id:headers.connectionId,
      connection_reused:headers.reused,request_host_epoch_minus_cdp_ms:offset,netlog_epoch_offset_minus_cdp_epoch_offset_ms:log.tick_to_unix_ms-offset,
      aligned_for_cross_clock_description:true,shared_socket_reads_in_window:reads.length,loader_id:req.loaderId,
      resource_fetch_to_request_ms:r.requestStart-r.fetchStart,resource_headers_to_end_ms:r.responseEnd-r.responseStart,server:s,
      cdp_first_data_s:chunks[0].timestamp,cdp_finished_s:end.timestamp,cdp_request_s:req.timestamp,cdp_headers_s:headers.timestamp,network_headers_end_to_finish_ms:1000*(end.timestamp-timing.requestTime)-timing.receiveHeadersEnd,renderer_response_notice_to_last_data_ms:1000*(chunks.at(-1).timestamp-headers.timestamp),last_renderer_data_notice_minus_network_finish_ms:1000*(chunks.at(-1).timestamp-end.timestamp)};
  }
  assert.equal(new Set(Object.values(phases).map(p=>p.cdp_request_id)).size,3);
  return {calibration:cal,host_sample_count:samples.length,host_window_covered_through_observed_row:true,phases,first_row_ms:raw.first_row_ms,first_row_render_ms:raw.first_row_render_ms};
}
function roster(campaign,shard){
  const expected=units(shard);assert.equal(campaign.shard_id,shard);assert.equal(campaign.experiment_id,experiment);
  assert.deepEqual(campaign.units.map(x=>[x.id,x.kind,x.roles]),expected.map(x=>[x.id,x.kind,x.roles]));
  const seen=new Set();
  for(const [i,unit] of campaign.units.entries()){
    const wanted=expected[i];
    assert.equal(unit.arms.length,wanted.roles.length);
    for(const [j,arm] of unit.arms.entries()){
      assert.deepEqual([arm.id,arm.shard_id,arm.unit_id,arm.kind,arm.slot,arm.role],[wanted.id+"-s"+(j+1),shard,wanted.id,wanted.kind,j+1,wanted.roles[j]]);
      if(arm.status==="admitted" || arm.nonce!=null){
        assert(/^[a-f0-9]{32}$/.test(arm.nonce));assert(!seen.has(arm.nonce));seen.add(arm.nonce);
      }
    }
  }
  return campaign.units.flatMap(u=>u.arms);
}
function admission(arm,p,raw,side,pins){
  const expected=pins.roles[arm.role],nonce=arm.nonce,ledger=arm.ledger_row;
  for(const x of [p,ledger]){assert.equal(x.measurement_run_id,nonce);assert.equal(x.commit,expected.source);assert.equal(x.artifact_sha256,expected.wheel_sha256);assert.equal(x.build_identity,"wheel:sha256:"+expected.wheel_sha256);}
  assert.equal(p.label,"clock-"+arm.role+"-"+arm.kind);assert.equal(p.url,p.measurement_origin+"/view/?measurement_run_id="+nonce);expectedUrls(p.url,arm.role);
  assert.equal(side.raw_identity.measurement_run_id,nonce);assert.equal(raw.measurement_run_id,nonce);
  assert.equal(raw.measurement_origin,p.measurement_origin);assert.equal(side.raw_identity.measurement_origin,p.measurement_origin);
  assert.equal(side.requested_url,p.url);assert.equal(side.browser.document_url,p.url);assert.equal(side.raw_profile,arm.id+".json");
  sequence(p.server_spawned_epoch_ms,raw.time_origin_epoch_ms);assert(p.server_spawned_epoch_ms>0);
  assert.equal(side.raw_identity.time_origin_epoch_ms,raw.time_origin_epoch_ms);assert.equal(side.browser.time_origin_epoch_ms,raw.time_origin_epoch_ms);assert.deepEqual(side.errors,[]);
  assert.equal(side.browser.navigation.length,1);const nav=side.browser.navigation[0];
  assert.equal(nav.type,"navigate");assert.equal(nav.name,p.url);sequence(nav.fetchStart,nav.requestStart,nav.responseStart,nav.responseEnd);
  sequence(raw.first_row_render_ms,raw.first_row_ms);assert.equal(raw.first_row_ms,ledger.first_row_ms);
  assert([0,1].includes(arm.record_exit));assert.equal(arm.hard_gate_failed,arm.record_exit===1);
}
function main(dir,shard){
  const expected=units(shard).flatMap(u=>u.roles.map((role,i)=>({id:u.id+"-s"+(i+1),mode:u.kind,role})));
  const failures=[],observed=[],campaign=json(path.join(dir,"campaign.json")),pins=require("../statistical-diagnostic/pins.json");
  let arms;try{arms=roster(campaign,shard);}catch{failures.push("INVALID_SLOT_ROSTER");}
  for(const [i,slot] of expected.entries()){
    const row={...slot};observed.push(row);
    if(!arms){row.refusal="INVALID_SLOT_ROSTER";continue;}
    const arm=arms[i];
    try{
      row.stock_status=arm.status;row.hard_gate_failed=arm.hard_gate_failed??null;assert.equal(arm.status,"admitted");
      const stem=path.join(dir,arm.id),bytes=fs.readFileSync(stem+".json"),raw=JSON.parse(bytes),side=json(path.join(dir,"timing",arm.id+".json")),p=json(stem+".pending.json");
      assert.deepEqual(json(stem+".arm.json"),arm);assert.equal(digest(bytes),side.raw_profile_sha256);assert.equal(digest(bytes),arm.raw_sha256);
      admission(arm,p,raw,side,pins);
      row.server_age_at_time_origin_ms=raw.time_origin_epoch_ms-p.server_spawned_epoch_ms;sequence(row.server_age_at_time_origin_ms);
      row.nonce=arm.nonce;row.wheel_sha256=p.artifact_sha256;row.commit=p.commit;row.first_row_ms=raw.first_row_ms;row.document_request_start_ms=side.browser.navigation[0].requestStart;
      if(slot.mode==="trace"){
        const cd=json(stem+".clock.json");assert.equal(cd.server_pid,p.server_pid);
        const text=fs.readFileSync(path.join(dir,"server-logs","server-"+p.port+".log"),"utf8");
        row.trace=reviewTrace(cd,json(stem+".netlog.json"),side,serverRows(text,p.url,arm.role),raw,arm.role,json(stem+".json.input-clock.json"));
        row.server_age_at_navigation_send_ms=cd.navigate_send.epoch_ms-p.server_spawned_epoch_ms;sequence(row.server_age_at_navigation_send_ms);
      } else assert(!fs.existsSync(stem+".clock.json")&&!fs.existsSync(stem+".netlog.json"));
    }catch{delete row.trace;row.refusal="SLOT_EVIDENCE_INVALID";failures.push(slot.id+": "+row.refusal);}
  }
  const complete=campaign.integrity_ok===true && campaign.status==="completed" && failures.length===0;
  fs.writeFileSync(path.join(dir,"clock-diagnostic-summary.json"),JSON.stringify({complete,shard,experiment,diagnostic_only:true,qualification_prior:{first_row_ms:598,budget_ms:350,passed:false},observed,failures},null,2)+"\n",{flag:"wx"});
  if(!complete)process.exitCode=1;
}
if(require.main===module){try{main(...process.argv.slice(2));}catch{process.stderr.write("CAMPAIGN_EVIDENCE_INVALID\n");process.exitCode=1;}}
module.exports={serverRows,reviewTrace,roster,admission,main};
