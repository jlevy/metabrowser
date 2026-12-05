"use strict";
const assert = require("node:assert/strict"), fs = require("node:fs");
const guard = require("./corpus.cjs"), historical = require("./provenance.json").historical_corpus;
function run() {
  const before = {fingerprint: "1".repeat(64), launch_marker: "2".repeat(64)};
  assert.notEqual(before.fingerprint, historical.fingerprint);
  assert.notEqual(before.launch_marker, historical.launch_marker);
  assert.deepEqual(guard.validateBaseline(before), before, "A new runner establishes its own complete baseline");
  guard.validateLaunchMarker(before, {launch_marker: before.launch_marker});
  guard.validateFinal(before, {...before});
  assert.throws(() => guard.validateLaunchMarker(before, {launch_marker: "3".repeat(64)}), /launch marker changed/);
  assert.throws(() => guard.validateFinal(before, {...before, fingerprint: "4".repeat(64)}), /fingerprint or launch marker changed/);
  assert.throws(() => guard.validateFinal(before, {...before, launch_marker: "5".repeat(64)}), /fingerprint or launch marker changed/);
  assert.throws(() => guard.validateFinal(before, {fingerprint: historical.fingerprint, launch_marker: historical.launch_marker}), /fingerprint or launch marker changed/, "An authenticated old identity cannot qualify mutation of the current run");
  assert.throws(() => guard.validateBaseline({fingerprint: "missing-marker"}));
  assert.throws(() => guard.validateRecipe("/fixture", {readFileSync: () => "invalid-attestation"}), /Malformed/);
  const checks = ["new complete current-run baseline admitted independently of historical runner identities",
    "same-run full-hash and cheap-marker mutations refused", "historical identity cannot qualify a different current-run tree",
    "missing baseline field and malformed generator attestation refused"];
  fs.writeFileSync(__dirname + "/smoke-corpus.json", JSON.stringify({status: "passed", checks, synthetic_only: true}, null, 2) + "\n");
  return checks;
}
if (require.main === module) {run(); process.stdout.write("Corpus admission mocks passed; no corpus build or browser launched.\n");}
module.exports = {run};
