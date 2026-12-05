"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const stage = require("./identity-stage.json");
const config = require("./config.cjs");
const schedule = require("./schedule.cjs");
const {createFrozenIdentities, validateFrozenIdentities, identityDigest} = require("./identities.cjs");

const {candidate, freezeFixture} = require("./test-identities.cjs");
test("identity loader refuses an uncreated candidate identity without writing it", () => {
  const {spawnSync} = require("node:child_process"), fs = require("node:fs"), path = require("node:path");
  const absent = path.join(__dirname, "test-uncreated-identities.json");
  assert.equal(fs.existsSync(absent), false);
  const expression = `require(${JSON.stringify(path.join(__dirname, "identities.cjs"))}).loadFrozenIdentities(${JSON.stringify(absent)})`;
  const result = spawnSync(process.execPath, ["-e", expression], {encoding: "utf8"});
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /not frozen/);
  assert.equal(fs.existsSync(absent), false);
});
test("staged and incomplete identities cannot admit a campaign", () => {
  assert.equal(stage.status, "awaiting-final-candidate");
  assert.equal(stage.roles.held, null);
  assert.throws(() => validateFrozenIdentities(stage));
  const record = freezeFixture();
  delete record.roles.held.tree;
  assert.throws(() => validateFrozenIdentities(record));
});
test("freeze binds exact source tree, wheel bytes, allocation and build receipt", () => {
  const record = freezeFixture();
  assert.equal(record.experiment_id, config.experimentId);
  assert.equal(record.schedule_sha256, schedule.digest());
  assert.equal(record.launch_ready, false);
  assert.equal(record.release_authorized, false);
  assert.deepEqual(validateFrozenIdentities(record), record);
  const first = identityDigest(record);
  record.roles.held.wheel_sha256 = "fedcba9876543210".repeat(4);
  assert.notEqual(identityDigest(record), first);
  for (const field of ["commit", "tree", "wheel_sha256"]) {
    const broken = freezeFixture();
    broken.roles.held[field] = "0".repeat(field === "wheel_sha256" ? 64 : 40);
    assert.throws(() => validateFrozenIdentities(broken));
  }
  const changedReference = freezeFixture();
  changedReference.roles.published.tree = candidate().tree;
  assert.throws(() => validateFrozenIdentities(changedReference));
  assert.deepEqual(freezeFixture().roles.published, stage.roles.published);
});
test("freeze rejects a non-main commit, wrong tree and substituted wheel", () => {
  const held = candidate();
  const args = {stage, held, mainCommit: held.commit,
    resolvedTrees: {published: stage.roles.published.tree, earlier: stage.roles.earlier.tree, held: held.tree},
    observedWheelHashes: {published: stage.roles.published.wheel_sha256, earlier: stage.roles.earlier.wheel_sha256, held: held.wheel_sha256},
    buildReceiptSha256: "fedcba9876543210".repeat(4)};
  assert.throws(() => createFrozenIdentities({...args, mainCommit: stage.roles.earlier.commit}));
  assert.throws(() => createFrozenIdentities({...args, resolvedTrees: {...args.resolvedTrees, held: stage.roles.earlier.tree}}));
  assert.throws(() => createFrozenIdentities({...args, observedWheelHashes: {...args.observedWheelHashes, held: stage.roles.earlier.wheel_sha256}}));
  const changed = structuredClone(stage);
  changed.roles.published.wheel_sha256 = held.wheel_sha256;
  assert.throws(() => createFrozenIdentities({...args, stage: changed}));
});
test("identity publication is create-only and leaves an existing freeze unchanged", t => {
  const fs = require("node:fs"), {publishNew} = require("./identities.cjs");
  const files = new Map(), descriptors = new Map(); let fd = 0;
  t.mock.method(fs, "openSync", (file, flag) => {assert.equal(flag, "wx"); assert(!files.has(file)); files.set(file, ""); descriptors.set(++fd, file); return fd;});
  t.mock.method(fs, "writeFileSync", (handle, bytes) => files.set(descriptors.get(handle), bytes));
  t.mock.method(fs, "fsyncSync", () => {});
  t.mock.method(fs, "closeSync", () => {});
  t.mock.method(fs, "linkSync", (source, target) => {assert(!files.has(target), "existing freeze"); files.set(target, files.get(source));});
  t.mock.method(fs, "unlinkSync", file => files.delete(file));
  publishNew("identities.json", "complete first record");
  assert.equal(files.get("identities.json"), "complete first record");
  assert.equal(files.size, 1);
  assert.throws(() => publishNew("identities.json", "replacement"), /existing freeze/);
  assert.equal(files.get("identities.json"), "complete first record");
  assert.equal(files.size, 1);
  t.mock.method(fs, "writeFileSync", () => {throw new Error("partial write");});
  assert.throws(() => publishNew("unpublished.json", "incomplete"), /partial write/);
  assert.equal(files.size, 1);
});

