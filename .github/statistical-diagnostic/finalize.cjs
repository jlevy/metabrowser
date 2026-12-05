"use strict";
const fs = require("node:fs"), path = require("node:path"), assert = require("node:assert/strict");
const {armRows, schedule, SCHEDULE_SHA} = require("./campaign.cjs"), pins = require("./pins.json");
function main(support, shard) {
  const directory = path.join(support, "evidence/campaign"), file = path.join(directory, "campaign.json");
  fs.mkdirSync(directory, {recursive: true});
  if (fs.existsSync(file)) {
    const campaign = JSON.parse(fs.readFileSync(file));
    if (campaign.status === "started") {campaign.status = "stopped-externally"; campaign.integrity_ok = false; campaign.error = "Launcher ended before final campaign receipt";
      fs.writeFileSync(file, JSON.stringify(campaign, null, 2) + "\n");}
    return;
  }
  const identity = path.join(support, "evidence/host-identity.json");
  const host = fs.existsSync(identity) ? JSON.parse(fs.readFileSync(identity)) : {
    runner_id: `${process.env.GITHUB_RUN_ID}:${process.env.GITHUB_RUN_ATTEMPT}:${process.env.GITHUB_JOB}:${shard}`,
    unavailable_reason: "Setup did not reach verified host identity", architecture: process.arch, node: process.version};
  const units = armRows(shard, schedule(shard));
  for (const unit of units) for (const arm of unit.arms) arm.refusal = "setup-or-prelaunch-failure; inspect retained job and setup evidence";
  fs.writeFileSync(file, JSON.stringify({schema: "cli-0170-statistical-campaign/v1", shard_id: shard, schedule_sha256: SCHEDULE_SHA,
    diagnostic_only: true, host_identity: host, identities: Object.fromEntries(Object.entries(pins.roles).map(([role, p]) => [role, {commit: p.source, wheel_sha256: p.wheel_sha256}])),
    integrity_ok: false, status: "not-started", units}, null, 2) + "\n", {flag: "wx"});
}
if (require.main === module) {assert.equal(process.argv.length, 4); main(...process.argv.slice(2));}
module.exports = {main};
