"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { createHash } = require("node:crypto");
const { schedule, armRows, SCHEDULE_SHA } = require("./campaign.cjs");
const { loadFrozenIdentities, identityDigest } = require("./analysis/identities.cjs");
const config = require("./analysis/config.cjs");
const pins = require("./pins.json");
const ready = require("./launch-ready.json");
const wheel = require("./wheel-receipt.json");
const digest = bytes => createHash("sha256").update(bytes).digest("hex");
const read = name => fs.readFileSync(path.join(__dirname, name));

const identities = loadFrozenIdentities(path.join(__dirname, "frozen-identities.json"));
assert.equal(ready.status, "frozen-fixed-study-inputs");
assert.equal(ready.release_authorized, false);
assert.equal(ready.experiment_id, config.experimentId);
assert.equal(SCHEDULE_SHA, ready.schedule_sha256);
assert.equal(ready.identities_sha256, identityDigest(identities));
assert.equal(ready.wheel_receipt_sha256, digest(read("wheel-receipt.json")));
assert.equal(ready.capture_driver_sha256, digest(read("inputs/capture-browser.js")));
assert.equal(ready.analysis_manifest_sha256, digest(read("analysis/manifest.json")));
for (const [relative, hash] of Object.entries(require("./analysis/manifest.json").files)) {
  assert.equal(digest(read("analysis/" + relative)), hash, relative);
}
assert.equal(ready.candidate_wheel_sha256, identities.roles.held.wheel_sha256);
assert.equal(wheel.candidate_wheel_sha256, identities.roles.held.wheel_sha256);
assert.deepEqual(Object.fromEntries(Object.entries(pins.roles).map(([name, value]) =>
  [name, {commit: value.source, tree: value.tree, wheel_sha256: value.wheel_sha256}])), identities.roles);
assert.match(ready.smoke_workflow_head, /^[a-f0-9]{40}$/);
assert.equal(ready.smoke_capture_driver_sha256, ready.capture_driver_sha256);
for (const [file, hash] of Object.entries(pins.bundle_inputs)) assert.equal(digest(read(file)), hash, file);

const arms = [];
for (let index = 1; index <= config.shards; index += 1) {
  const shard = `h${String(index).padStart(2, "0")}`;
  const units = schedule(shard);
  assert.equal(units.filter(unit => unit.kind === "triplet").length, config.tripletsPerShard);
  assert.equal(units.filter(unit => unit.kind === "aa").length, config.aaPairsPerShard);
  arms.push(...armRows(shard, units).flatMap(unit => unit.arms));
}
assert.equal(arms.length, 448);
assert.equal(new Set(arms.map(arm => arm.id)).size, 448);
console.log("Frozen qualification identities, analysis, stock capture driver, and all 448 scheduled arms verified.");
