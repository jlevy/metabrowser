"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = process.argv[2];
assert(root);
const read = file => JSON.parse(fs.readFileSync(path.join(root, file), "utf8"));
const manifest = read("campaign.json");
assert.equal(manifest.integrity_ok, true);
assert(["completed", "completed-with-refusals"].includes(manifest.status));
const arms = manifest.units.flatMap(unit => unit.arms);
assert.equal(arms.length, 7);
const result = {
  shard: manifest.shard_id,
  scheduled: arms.length,
  recorded: 0,
  technicalRefusals: [],
  hardMisses: [],
  audits: [],
};
for (const arm of arms) {
  const profile = read(arm.id + ".profile-audit.json");
  const chromePids = read(arm.id + ".capture.chrome-pids.json");
  const processReceipt = read(arm.id + ".capture.process.json");
  assert.deepEqual(profile, {count: 0, remaining: []});
  assert.deepEqual(chromePids, {profileProcesses: []});
  assert.equal(processReceipt.cleanup.group_gone, true);
  assert.equal(processReceipt.code, arm.capture_exit);
  const stderr = fs.readFileSync(path.join(root, arm.id + ".capture.stderr"), "utf8");
  assert.doesNotMatch(stderr, /Chrome teardown failed|ENOTEMPTY|EBUSY/);
  if (arm.status === "admitted") {
    assert.equal(arm.capture_exit, 0);
    assert.equal(arm.ledger_row.measurement_run_id, arm.nonce);
    assert.equal(read(arm.raw_path).measurement_run_id, arm.nonce);
    result.recorded += 1;
    if (arm.hard_gate_failed) result.hardMisses.push(arm.id);
  } else {
    assert.equal(arm.status, "refused");
    result.technicalRefusals.push({id: arm.id, reason: arm.refusal});
  }
  result.audits.push({id: arm.id, profileCount: profile.count, captureExit: arm.capture_exit});
}
fs.writeFileSync(path.join(root, "teardown-proof.json"), JSON.stringify(result, null, 2) + "\n", {flag: "wx"});
assert(result.recorded >= 5, "Need five stock captures with clean owned teardown and valid stock ledger rows");
console.log(JSON.stringify(result));
