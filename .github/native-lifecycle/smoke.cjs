#!/usr/bin/env node
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { spawnSync } = require("node:child_process");
const read = (name) => fs.readFileSync(path.join(__dirname, name), "utf8");
assert.equal(spawnSync("bash", ["-n", path.join(__dirname, "run.sh")]).status, 0);
const refused = spawnSync("bash", [path.join(__dirname, "run.sh")], {
  env: { ...process.env, GITHUB_ACTIONS: "" },
  encoding: "utf8",
});
assert.equal(refused.status, 2);
assert.match(refused.stderr, /local app launch refused/);
const selfHosted = spawnSync("bash", [path.join(__dirname, "run.sh")], {
  env: { ...process.env, GITHUB_ACTIONS: "true", RUNNER_ENVIRONMENT: "self-hosted" },
  encoding: "utf8",
});
assert.equal(selfHosted.status, 2);
assert.match(selfHosted.stderr, /local app launch refused/);
const workflow = read("cli-0170-native-lifecycle.yml");
assert.match(workflow, /ref: a9685d185fa591f4a9011fcf1ff633c82c01df51/);
assert.match(workflow, /15911705105\/zip/);
assert.match(workflow, /eaa601294358ef01fb829b5d653b91dd2cb1f4d3ce43da927cbe0e5c14491dc9/);
assert.match(workflow, /2c41153a2952b7f5f9d0297e369b0fc3aee72dad9dc5d371d6e5f3af0641b180/);
assert.match(workflow, /unset GH_TOKEN/);
assert.match(workflow, /! -path '\.\/SHA256SUMS'/);
assert.equal((workflow.match(/if: always\(\)/g) || []).length, 2);
assert.doesNotMatch(
  workflow,
  /make macos|NOTARIZE=1|SIGN_IDENTITY=|security import|xcrun notarytool/,
);
const swift = read("Lifecycle.swift");
assert.match(swift, /configuration\.createsNewApplicationInstance = true/);
assert.match(swift, /configuration\.allowsRunningApplicationSubstitution = false/);
assert.match(swift, /normal_quit_requested.*app\.terminate\(\)/);
assert.match(swift, /app\.isTerminated && gone\(server\.pid\)/);
assert.match(swift, /let identity = childIdentity/);
assert.doesNotMatch(
  swift + read("run.sh"),
  /\bpkill\b|\bkillall\b|tccutil|osascript|AXIsProcessTrusted|CGDisplaySetDisplayMode/,
);
console.log(
  "PASS: hosted guard, shell syntax, fixed package/source pins, owned AppKit and child lifecycle, unconditional evidence, no build/signing/UI-automation hooks",
);
