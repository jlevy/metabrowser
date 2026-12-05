"use strict";
// Cross-run reproducibility and same-run tree identity are different checks.
const assert = require("node:assert/strict"), fs = require("node:fs"), path = require("node:path"), crypto = require("node:crypto");
const provenance = require("./provenance.json");
const sha = bytes => crypto.createHash("sha256").update(bytes).digest("hex");
function validateBaseline(value) {
  assert.deepEqual(Object.keys(value).sort(), ["fingerprint", "launch_marker"]);
  for (const key of ["fingerprint", "launch_marker"]) assert.match(value[key], /^[a-f0-9]{64}$/);
  // Historical markers intentionally do not participate: mtimes/inodes are local.
  return value;
}
function validateLaunchMarker(baseline, current) {
  validateBaseline(baseline);
  assert.equal(current.launch_marker, baseline.launch_marker, "Current campaign corpus launch marker changed");
}
function validateFinal(baseline, current) {
  validateBaseline(baseline); validateBaseline(current);
  assert.deepEqual(current, baseline, "Current campaign corpus fingerprint or launch marker changed");
}
function validateRecipe(support, io = fs) {
  const expected = provenance.corpus_recipe;
  const source = path.join(support, "candidate");
  const recorded = new Map(io.readFileSync(path.join(support, "evidence/runtime-inputs.sha256"), "utf8").trim().split("\n").map(line => {
    const match = line.match(/^([a-f0-9]{64})\s+(.+)$/);
    assert.ok(match, "Malformed generation-input attestation"); return [match[2], match[1]];
  }));
  const actual = {};
  for (const [name, digest] of Object.entries(expected.files)) {
    actual[name] = sha(io.readFileSync(path.join(source, name)));
    assert.equal(actual[name], digest, `Generator/lock source differs: ${name}`);
    assert.equal(recorded.get(name), digest, `Generation-input attestation differs: ${name}`);
  }
  return {source_commit: expected.source_commit, source_tree: expected.source_tree, files: actual,
    install_recipe: expected.install_recipe, comparison_scope: "Same generator commit, locks, pinned installation recipe and structural counts; not the same physical tree"};
}
module.exports = {validateBaseline, validateLaunchMarker, validateFinal, validateRecipe};
