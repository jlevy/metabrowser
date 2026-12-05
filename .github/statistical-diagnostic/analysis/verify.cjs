"use strict";
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const config = require("./config.cjs");
const schedule = require("./schedule.cjs");
const {loadFrozenIdentities, identityDigest} = require("./identities.cjs");
const sha = bytes => crypto.createHash("sha256").update(bytes).digest("hex");
function verify(requireIdentities = false) {
  const manifestBytes = fs.readFileSync(path.join(__dirname, "manifest.json"));
  const manifest = JSON.parse(manifestBytes);
  assert.equal(manifest.schema, "cli-0170-statistical-qualification-design-freeze/v1");
  assert.equal(manifest.experiment_id, config.experimentId);
  assert.equal(manifest.schedule_sha256, schedule.digest());
  assert.equal(manifest.launch_ready, false);
  for (const [file, digest] of Object.entries(manifest.files)) {
    assert.equal(path.basename(file), file);
    assert.equal(sha(fs.readFileSync(path.join(__dirname, file))), digest, `Frozen design differs: ${file}`);
  }
  assert.equal(fs.readFileSync(path.join(__dirname, "schedule.json"), "utf8"), schedule.bytes());
  const contract = JSON.parse(fs.readFileSync(path.join(__dirname, "interface.json")));
  assert.equal(contract.experiment_id, config.experimentId);
  assert.equal(contract.schedule_sha256, schedule.digest());
  const hasIdentities = fs.existsSync(path.join(__dirname, "frozen-identities.json"));
  const identities = requireIdentities || hasIdentities ? loadFrozenIdentities() : null;
  return {schema: "cli-0170-qualification-verification/v1", experiment_id: config.experimentId,
    status: identities ? "identities-frozen-awaiting-independent-launch-review" : "design-frozen-awaiting-final-candidate",
    design_manifest_sha256: sha(manifestBytes), schedule_sha256: schedule.digest(),
    identities_sha256: identities ? identityDigest(identities) : null,
    launch_ready: false, release_authorized: false};
}
if (require.main === module) {
  assert(process.argv.length === 2 || (process.argv.length === 3 && process.argv[2] === "--require-identities"));
  process.stdout.write(JSON.stringify(verify(process.argv.includes("--require-identities")), null, 2) + "\n");
}
module.exports = {verify};
