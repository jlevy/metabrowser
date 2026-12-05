"use strict";
const test = require("node:test"), assert = require("node:assert/strict");
const config = require("./config.cjs"), schedule = require("./schedule.cjs"), stats = require("./statistics.cjs");
const {analyzeCampaigns: analyze} = require("./analyze.cjs");
const {freezeFixture} = require("./test-identities.cjs");
const {identityDigest} = require("./identities.cjs");
const frozen = freezeFixture();
const analyzeCampaigns = campaigns => analyze(campaigns, frozen);
function fixture() {
  return schedule.makeSchedule().shards.map((shard, h) => ({
    schema: "cli-0170-statistical-qualification-campaign/v1", shard_id: shard.id,
    experiment_id: config.experimentId, identities_sha256: identityDigest(frozen),
    schedule_sha256: schedule.digest(), status: "complete", integrity_ok: true,
    host_identity: {runner_id: shard.id, architecture: "x64", node: "v24.18.0", uv: "0.11.26", python: "3.13.14", chrome: {product: "Chrome/158.0.8127.88", revision: "@0cefb18236a23db1ebb6b2bc040fbbaf8cbe759e", jsVersion: "15.8.62.31"}, lock_sha256: "a".repeat(64), capture_sha256: "b".repeat(64), corpus: {recipe_sha256: "c".repeat(64), visible_files: 265950, visible_dirs: 38271}},
    identities: structuredClone(frozen.roles),
    units: shard.units.map((unit, i) => ({...unit, arms: unit.roles.map((role, slot) => {
      const nonce = `${unit.id}-s${slot + 1}`;
      const factor = unit.kind === "aa" ? 1 : role === "held" ? Math.exp(0.06 + ((i * 7 + h) % 5 - 2) * 0.04) : 1;
      const raw = {measurement_run_id: nonce, measurement_valid: true, measurement_origin: "http://127.0.0.1:12345", interaction_p95_ms: 16 * factor, ttfb_ms: 12 * factor};
      return {id: nonce, slot: slot + 1, role, status: "admitted", capture_exit: 0, record_exit: 0, hard_gate_failed: false,
        nonce, raw, raw_sha256: "abcdef0123456789".repeat(4), record_output: {stdout: "recorded stock row", stderr: ""}, raw_path: `${nonce}.json`, ledger_row: {...raw, experiment: config.experimentId, commit: frozen.roles[role].commit, artifact_sha256: frozen.roles[role].wheel_sha256}};
    })})),
  }));
}
function refuse(arm) { arm.status = "refused"; arm.refusal = "trusted input count mismatch"; arm.capture_exit = 1; arm.record_exit = null; delete arm.raw; delete arm.ledger_row; }
test("fixed randomized schedule has independent-unit and position balance", () => {
  const counts = new Map(); let captures = 0;
  for (const shard of schedule.makeSchedule().shards) {
    const triples = shard.units.filter(x => x.kind === "triplet"), aa = shard.units.filter(x => x.kind === "aa");
    assert.equal(triples.length, 16); assert.equal(aa.length, 4);
    assert.equal(aa.filter(x => x.aa_labels[0] === "x").length, 2);
    for (const role of config.roles) for (let slot = 0; slot < 3; slot++) assert([5,6].includes(triples.filter(x => x.roles[slot] === role).length));
    for (const unit of shard.units) {captures += unit.roles.length;if (unit.kind === "triplet") {const key=unit.roles.join();counts.set(key,(counts.get(key)||0)+1);}}
  }
  assert.equal(captures, 448); assert.equal(counts.size, 6); assert([...counts.values()].every(x => x === 21 || x === 22));
  assert.notEqual(schedule.digest(), "8012c2b5581ee42f56987cb457a0e87a6349d88f6bc02f899e9e09b0101d0108");
  assert.equal(schedule.makeSchedule().experiment_id, config.experimentId);
});
test("Student numerics reproduce analytic distributions and published quantiles", () => {
  for (const x of [-10,-2,-0.1,0,0.1,2,10]) {
    assert(Math.abs(stats.tCdf(x,1) - (0.5 + Math.atan(x)/Math.PI)) < 1e-12);
    assert(Math.abs(stats.tCdf(x,2) - (0.5 + x/(2*Math.sqrt(x*x+2)))) < 1e-12);
  }
  assert(Math.abs(stats.tQuantile(.975,10)-2.2281388519649385)<1e-10);
  assert(Math.abs(stats.tQuantile(.9875,16)-2.473)<.001);
});
test("equal host weights and multiplicity-adjusted intervals are explicit", () => {
  const r=stats.stratifiedInterval([[0,1,2],[2,3,4,3]],.9875);
  assert.equal(r.estimate,2);assert(Math.abs(r.se-Math.sqrt((1/3+(2/3)/4)/4))<1e-12);
  assert(r.interval[0]<2 && r.interval[1]>2);
  assert.equal(stats.classify([-.5,.5]).within_margin,false);
  assert.equal(stats.classify([-.1,.1]).within_margin,true);
  assert.equal(stats.classify([.01,.10]).direction,"slower");
  assert.equal(stats.classify([.01,.10]).within_margin,true);
  assert.equal(stats.classify([Math.log(1.3),.5]).practically_slower,false);
});
test("whole-run percentiles, not input counts or shared held duplication, are units", () => {
  const data=fixture(), before=analyzeCampaigns(data);
  assert(before.contrasts.every(x=>x.n===128 && x.decision.within_margin));
  for(const c of data)for(const u of c.units)for(const a of u.arms)a.raw.interactions=1000000;
  const after=analyzeCampaigns(data);
  assert.deepEqual(after.contrasts,before.contrasts);
  assert(after.population_diagnostics.every(x=>x.observer_groups===1000000));
  assert.equal(before.release_qualification,false);assert.equal(before.exp_152_release_hold,"unchanged");
});
test("prospective missingness keeps unaffected paired contrasts and suppresses low N", () => {
  const data=fixture(), units=data[0].units.filter(x=>x.kind==="triplet");
  refuse(units[0].arms.find(x=>x.role==="earlier"));
  let r=analyzeCampaigns(data);
  assert(r.contrasts.filter(x=>x.reference==="published").every(x=>x.n===128));
  assert(r.contrasts.filter(x=>x.reference==="earlier").every(x=>x.n===127));
  for(const u of units.slice(1,5))refuse(u.arms.find(x=>x.role==="earlier"));
  r=analyzeCampaigns(data);
  assert(r.contrasts.filter(x=>x.reference==="earlier").every(x=>!x.interpretable && x.refusal_reasons.includes("insufficient-independent-units")));
  assert.equal(r.unavailable_arms.length,5);
});
test("identity corruption, duplicates, metric mismatch and zero are not silently pooled", () => {
  let data=fixture();data[0].units[0].arms[0].ledger_row.commit="0".repeat(40);assert.throws(()=>analyzeCampaigns(data));
  data=fixture();data[1].host_identity.runner_id=data[0].host_identity.runner_id;assert.throws(()=>analyzeCampaigns(data));
  data=fixture();data[0].units[0].arms[0].raw.ttfb_ms+=1;assert.throws(()=>analyzeCampaigns(data));
  data=fixture();const arm=data[0].units.find(x=>x.kind==="triplet").arms.find(x=>x.role==="held");arm.raw.interaction_p95_ms=0;arm.ledger_row.interaction_p95_ms=0;
  assert(analyzeCampaigns(data).contrasts.filter(x=>x.metric==="interaction_p95_ms").every(x=>!x.interpretable));
});
test("same-build signal and integrity refusal suppress confirmatory labels", () => {
  let data=fixture();data[0].integrity_ok=false;assert(analyzeCampaigns(data).contrasts.every(x=>!x.interpretable));
  data=fixture();for(const c of data)for(const u of c.units.filter(x=>x.kind==="aa")){const y=u.arms[u.aa_labels.indexOf("y")];for(const metric of config.metrics){y.raw[metric]*=1.5+(y.slot*.01);y.ledger_row[metric]=y.raw[metric];}}
  assert(analyzeCampaigns(data).contrasts.every(x=>x.refusal_reasons.includes("same-build-pseudo-role-signal")));
});
test("valid hard-budget misses remain included and visible rather than censored", () => {
  const data=fixture(), arm=data[0].units.find(x=>x.kind==="triplet").arms.find(x=>x.role==="held");
  arm.record_exit=1;arm.hard_gate_failed=true;
  for(const metric of config.metrics){arm.raw[metric]*=100;arm.ledger_row[metric]=arm.raw[metric];}
  const result=analyzeCampaigns(data);
  assert.equal(result.hard_gate_failures.length,1);
  assert(result.contrasts.every(x=>x.n===128));
  arm.hard_gate_failed=false;assert.throws(()=>analyzeCampaigns(data));
});
test("a host that never starts is retained explicitly and suppresses all inference", () => {
  const data=fixture(), stopped=data[0];stopped.integrity_ok=false;stopped.status="not-started";
  stopped.host_identity={runner_id:"failed-allocation",unavailable_reason:"setup failed",node:process.version};
  for(const u of stopped.units)for(const a of u.arms){refuse(a);a.status="not-run";a.refusal="setup failed";a.nonce=null;}
  const result=analyzeCampaigns(data);
  assert.equal(result.unavailable_arms.length,56);assert.equal(result.host_identity_refusals[0].reason,"missing-host-identity");
  assert(result.contrasts.every(x=>!x.interpretable && x.decision===null));
});
test("zero in a same-build control is retained and suppresses inference", () => {
  const data=fixture(),arm=data[0].units.find(x=>x.kind==="aa").arms[0];
  arm.raw.interaction_p95_ms=0;arm.ledger_row.interaction_p95_ms=0;
  const result=analyzeCampaigns(data),aa=result.same_build_controls.find(x=>x.metric==="interaction_p95_ms");
  assert.equal(aa.n,32);assert.equal(aa.positive_n,31);assert.equal(aa.zero_units.length,1);assert.equal(aa.log_interval,null);
  assert(result.contrasts.every(x=>!x.interpretable && x.refusal_reasons.includes("same-build-zero-metric")));
});
module.exports={fixture};

test("hard misses are attributed to candidate and both reference roles without censorship", () => {
  const data = fixture();
  for (const role of ["published", "earlier"]) {
    const arm = data[0].units.find(u => u.kind === "triplet").arms.find(a => a.role === role);
    arm.record_exit = 1; arm.hard_gate_failed = true;
    arm.ledger_row.startup_style_server_ms_max = 81.2;
    arm.record_output.stdout += "\n[hard] startup_style_server_ms_max: 81.2 > 75";
  }
  let report = analyzeCampaigns(data);
  assert.equal(report.fresh_qualification.candidate_hard_gate.status, "passed-admitted-captures");
  assert.equal(report.fresh_qualification.reference_hard_failures.published.length, 1);
  assert.equal(report.fresh_qualification.reference_hard_failures.earlier.length, 1);
  assert.equal(report.fresh_qualification.status, "within-margin-pending-ordinary-review");
  assert(report.contrasts.every(c => c.n === 128));
  const held = data[0].units.find(u => u.kind === "aa").arms[0];
  held.record_exit = 1; held.hard_gate_failed = true;
  report = analyzeCampaigns(data);
  assert.equal(report.fresh_qualification.status, "blocked-candidate-hard-gate");
  assert.equal(report.fresh_qualification.candidate_hard_gate.failures[0].kind, "aa");
  assert.equal(report.ordinary_release_review.admitted_records.length, 448);
  assert(report.ordinary_release_review.admitted_records.some(r => r.ledger_row.startup_style_server_ms_max === 81.2));
  assert.equal(report.release_qualification, false);
});
test("old campaigns and changed tree/identity digests are refused before inference", () => {
  let data = fixture(); data[0].experiment_id = "old"; assert.throws(() => analyzeCampaigns(data));
  data = fixture(); data[0].identities_sha256 = "0".repeat(64); assert.throws(() => analyzeCampaigns(data));
  data = fixture(); data[0].identities.held.tree = "0".repeat(40); assert.throws(() => analyzeCampaigns(data));
  assert.throws(() => analyze(fixture(), require("./identity-stage.json")));
});
test("statistical statuses distinguish insufficiency, meaningful slowdown and inconclusive margin", () => {
  let data = fixture();
  for (const c of data) for (const u of c.units.filter(u => u.kind === "triplet")) {
    const a = u.arms.find(a => a.role === "held");
    for (const metric of config.metrics) a.ledger_row[metric] = a.raw[metric] *= 2;
  }
  let report = analyzeCampaigns(data);
  assert.equal(report.fresh_qualification.status, "blocked-meaningful-slowdown");
  data = fixture();
  for (const c of data) for (const u of c.units.filter(u => u.kind === "triplet")) {
    const a = u.arms.find(a => a.role === "held");
    for (const metric of config.metrics) a.ledger_row[metric] = a.raw[metric] *= 1.3 / Math.exp(0.06);
  }
  report = analyzeCampaigns(data);
  assert.equal(report.fresh_qualification.status, "inconclusive");
  for (const u of data[0].units.filter(u => u.kind === "aa").slice(0, 3)) refuse(u.arms[0]);
  report = analyzeCampaigns(data);
  assert.equal(report.fresh_qualification.statistical_status, "withheld");
  assert.equal(report.fresh_qualification.status, "withheld-insufficient-or-invalid-evidence");
});
test("collector retains exact raw digest and recorder output and rejects archive escape", t => {
  const fs = require("node:fs"), crypto = require("node:crypto");
  const {loadCampaign} = require("./analyze.cjs");
  const arm = {status: "admitted", raw_path: "raw.json", record_stdout_path: "record.stdout", record_stderr_path: "record.stderr"};
  const rawBytes = Buffer.from('{"ttfb_ms":12}\n');
  const files = {"/archive/campaign.json": () => JSON.stringify({units: [{arms: [arm]}]}),
    "/archive/raw.json": () => rawBytes, "/archive/record.stdout": () => "recorded exact row\n", "/archive/record.stderr": () => ""};
  t.mock.method(fs, "readFileSync", file => {assert(files[file], file); return files[file]();});
  t.mock.method(fs, "realpathSync", file => file);
  const result = loadCampaign("/archive/campaign.json").units[0].arms[0];
  assert.equal(result.raw_sha256, crypto.createHash("sha256").update(rawBytes).digest("hex"));
  assert.deepEqual(result.record_output, {stdout: "recorded exact row\n", stderr: ""});
  arm.raw_sha256 = "0".repeat(64);
  assert.throws(() => loadCampaign("/archive/campaign.json"), /digest differs/);
  delete arm.raw_sha256;
  arm.raw_path = "../outside.json";
  assert.throws(() => loadCampaign("/archive/campaign.json"), /inside its shard/);
  arm.raw_path = "raw.json";
  t.mock.method(fs, "realpathSync", file => file === "/archive/raw.json" ? "/outside/raw.json" : file);
  assert.throws(() => loadCampaign("/archive/campaign.json"), /symlink escapes/);
});
