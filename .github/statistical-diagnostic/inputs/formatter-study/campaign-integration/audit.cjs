"use strict";
// Inputs are already archive- and member-authenticated evidence directories, one per matrix host.
const fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict");
const {paired,hash,units}=require("./roster.cjs"),{slot}=require("./review.cjs"),{inventory}=require("./finalize.cjs");
function inspectHost(dir,id,run,hostReview,calibrate) {
  const camp=path.join(dir,"campaign"),file=path.join(camp,"campaign.json");
  if(!fs.existsSync(file))return {host:id,status:"missing_campaign",slots:inventory(id,null)};
  const c=JSON.parse(fs.readFileSync(file));assert.deepEqual(c.run,run);assert.equal(c.shard_id,id);
  const keptSource=path.join(dir,"authenticated-source");
  assert.equal(c.actual_campaign_sha256,hash(fs.readFileSync(path.join(keptSource,"formatter-campaign.cjs"))));
  assert.equal(c.actual_capture_sha256,hash(fs.readFileSync(path.join(keptSource,"formatter-capture.js"))));
  const hostFile=path.join(dir,"host-identity.json");assert.deepEqual(c.host_identity,JSON.parse(fs.readFileSync(hostFile)));
  const arms=c.units.flatMap(u=>u.arms);const admitted=arms.filter(a=>a.status==="admitted");
  const ledgerFile=path.join(camp,"stock-ledger.jsonl"),hasLedger=fs.existsSync(ledgerFile);
  if(admitted.length||["completed","completed-with-refusals"].includes(c.status))assert(hasLedger,"MISSING_STOCK_LEDGER");
  const ledger=hasLedger?require("./stock-evidence.cjs").appended(fs.readFileSync(ledgerFile),arms):[];
  let halted=false;const rows=inventory(id,c),details=rows.map(r=>{
    if(halted)assert.equal(r.stock,"not-run","ARM_ATTEMPT_AFTER_FAILED_SAMPLER_EXIT");
    if(!fs.existsSync(path.join(camp,r.id+".arm.json")))return {...r,diagnostic:"arm_receipt_missing"};
    const original=JSON.parse(fs.readFileSync(path.join(camp,r.id+".arm.json")));assert.deepEqual(original,arms.find(a=>a.id===r.id));
    if(original.host_capture_started){const cleanup=require("./sampler-cleanup.cjs").fromFile(path.join(camp,r.id+".json.formatter-host.json"));
      assert.deepEqual(cleanup,original.sampler_cleanup);
      if(cleanup.status!=="confirmed_clean_exit"){assert.equal(c.integrity_ok,false);halted=true;return {...r,diagnostic:cleanup.status};}}
    const setupFile=path.join(camp,r.id+".clock-setup.json"),launchFile=path.join(camp,r.id+".json.launch.json");
    if(original.status==="admitted")assert(fs.existsSync(setupFile)&&fs.existsSync(launchFile),"OBSERVED_FLAGS_MISSING");
    if(fs.existsSync(setupFile)){const setup=JSON.parse(fs.readFileSync(setupFile));assert.equal(setup.id,r.id);assert.equal(setup.nonce,original.nonce);
      assert.equal(setup.driver_sha256,c.actual_capture_sha256);assert.equal(setup.role,original.role);assert.equal(setup.kind,"formatter");
      assert.equal(setup.observer_cell,"observer-only");assert.equal(setup.verbose_server,false);assert.equal(setup.cdp_output_set,true);assert.equal(setup.netlog_output_set,false);}
    if(fs.existsSync(launchFile)){const l=JSON.parse(fs.readFileSync(launchFile)),p=JSON.parse(fs.readFileSync(path.join(camp,r.id+".pending.json")));
      assert.equal(l.cell,"observer-only");assert.equal(l.host_sampler_started,true);assert.equal(l.server_pid,p.server_pid);assert.equal(l.url_sha256,hash(p.url));
      assert.deepEqual(l.netlog_flags,[]);assert.deepEqual(l.observer_enabled_commands,["Network.enable","Performance.enable"]);
      assert.equal(l.exe_real,"/opt/google/chrome/chrome");}
    for(const phase of ["pre","post"]){
      const attestFile=path.join(camp,r.id+".formatter-"+phase+"-install.json");
      if(original.status==="admitted")assert(fs.existsSync(attestFile),"MISSING_ROLE_INSTALL_RECEIPT");
      if(fs.existsSync(attestFile)){const attest=JSON.parse(fs.readFileSync(attestFile));assert.deepEqual(attest.run,run);
        assert.equal(attest.install.role,r.role);assert.equal(attest.install.slot,r.id);assert.equal(attest.phase,phase);}
    }
    const found=ledger.filter(l=>l.measurement_run_id===original.nonce);assert.deepEqual(found,original.status==="admitted"?[original.ledger_row]:[]);
    return slot(camp,r.id,hostReview,calibrate);
  });
  return {host:id,status:c.status,campaign:c,slots:details};
}
function pairedDifferences(hosts) {
  return hosts.flatMap(h=>units(h.host).map((u,i)=>{
    const p=h.slots.slice(i*2,i*2+2);
    if(p.length!==2 || !p.every(r=>r.stock==="admitted" && r.diagnostic==="bound_observations"))return {id:u.id,status:"incomplete_pair"};
    if(h.campaign?.integrity_ok!==true || !["completed","completed-with-refusals"].includes(h.campaign.status))return {id:u.id,status:"host_integrity_unconfirmed"};
    const a=p.find(r=>r.role==="A"),b=p.find(r=>r.role==="B");assert(a&&b);
    if(a.locale!==b.locale||a.platform!==b.platform)return {id:u.id,status:"locale_or_platform_mismatch"};
    const delta={};for(const k of ["first_row_ms","first_row_render_ms","interaction_input_coverage_pct","long_task_max_ms_first_5s","animation_frame_max_ms"]){
      const x=a.stock_profile[k],y=b.stock_profile[k];delta[k]=Number.isFinite(x)&&Number.isFinite(y)?y-x:null;
    }
    for(const k of ["module","constructor","first_use"])delta[k+"_ms"]=b.durations_ms[k]-a.durations_ms[k];
    for(const k of ["populated_count","same_folder_ready"])delta[k+"_ms"]=b.marks[k]-a.marks[k];
    return {id:u.id,status:"descriptive_pair",order:p.map(r=>r.role),delta_B_minus_A:delta,hard_gate_failed:[a.hard_gate_failed,b.hard_gate_failed]};
  }));
}
function report(h01,h02,run) {
  const root=path.join(__dirname,".."),hp=require("./host-input.json");assert.match(hp.reviewed_manifest_sha256??"",/^[a-f0-9]{64}$/);
  const hdr=path.join(root,hp.component),manifest=fs.readFileSync(path.join(hdr,"SHA256SUMS"));assert.equal(hash(manifest),hp.reviewed_manifest_sha256);
  for(const line of manifest.toString().trim().split("\n")){const m=/^([a-f0-9]{64})  ([\w.-]+)$/.exec(line);assert(m);assert.equal(hash(fs.readFileSync(path.join(hdr,m[2]))),m[1]);}
  const review=require(path.join(hdr,"coverage.cjs"));
  const hosts=[h01,h02].map((dir,i)=>{const id="h0"+(i+1),cal=path.join(dir,"authenticated-source/first-row-clock/calibration.cjs");
    if(!fs.existsSync(cal))return {host:id,status:"missing_host_sources",slots:inventory(id,null)};
    assert.equal(hash(fs.readFileSync(cal)),"8c8771f65c04da54a38686b0b9bb4e6d75de890f04abf8ef814f969630fb0885");
    return inspectHost(dir,id,run,review,require(path.resolve(cal)).validateCalibration);
  });
  if(hosts.some(h=>!h.campaign))return {run,status:"incomplete_host_evidence",hosts};
  const roster=paired(hosts.map(h=>({run,campaign:h.campaign})));
  return {run,roster:roster.rows,within_host_pairs:pairedDifferences(hosts),hosts:hosts.map(({campaign,...h})=>h),scope:"diagnosis_only"};
}
if(require.main===module){assert.equal(process.argv.length,7);const [a,b,id,attempt,head]=process.argv.slice(2);console.log(JSON.stringify(report(a,b,{id,attempt,head}),null,2));}
module.exports={inspectHost,report,pairedDifferences};
