"use strict";
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const { execFileSync } = require("node:child_process");
const config = require("./config.cjs");
const schedule = require("./schedule.cjs");
const pinnedStage = JSON.parse(
  fs.readFileSync(path.join(__dirname, "identity-stage.json.txt"), "utf8"),
);

const sha256 = (bytes) => crypto.createHash("sha256").update(bytes).digest("hex");
const identityBytes = (record) => `${JSON.stringify(record, null, 2)}\n`;
const identityDigest = (record) => sha256(identityBytes(record));
function exactHex(value, length, label) {
  assert(
    typeof value === "string" &&
      new RegExp(`^[a-f0-9]{${length}}$`).test(value) &&
      !/^0+$/.test(value),
    `Missing exact ${label}`,
  );
}
function validateRole(identity) {
  assert(identity && typeof identity === "object", "Missing product identity");
  assert.deepEqual(Object.keys(identity).sort(), ["commit", "tree", "wheel_sha256"]);
  exactHex(identity.commit, 40, "source commit");
  exactHex(identity.tree, 40, "source tree");
  exactHex(identity.wheel_sha256, 64, "wheel SHA-256");
}
function validateFrozenIdentities(record) {
  assert.equal(record.schema, "cli-0170-qualification-identities/v1");
  assert.equal(record.status, "identities-frozen-awaiting-launch-review");
  assert.equal(record.experiment_id, config.experimentId);
  assert.equal(record.schedule_sha256, schedule.digest());
  assert.equal(record.launch_ready, false, "Identity freeze alone never authorizes launch");
  assert.equal(record.release_authorized, false);
  assert.deepEqual(Object.keys(record.roles).sort(), [...config.roles].sort());
  for (const role of config.roles) {
    validateRole(record.roles[role]);
  }
  for (const role of config.references) {
    assert.deepEqual(record.roles[role], pinnedStage.roles[role], `Changed ${role} reference`);
  }
  assert.equal(record.main_commit_at_freeze, record.roles.held.commit);
  exactHex(record.build_receipt_sha256, 64, "candidate build receipt SHA-256");
  assert.equal(record.observations_started, false);
  return record;
}
function createFrozenIdentities({
  stage,
  held,
  mainCommit,
  resolvedTrees,
  observedWheelHashes,
  buildReceiptSha256,
}) {
  assert.deepEqual(
    stage,
    pinnedStage,
    "Staging record differs from the declared reference identities",
  );
  validateRole(held);
  assert.equal(mainCommit, held.commit, "Candidate is not the locally verified main reference");
  const roles = structuredClone({ ...stage.roles, held });
  for (const role of config.roles) {
    assert.equal(resolvedTrees[role], roles[role].tree, `${role} commit/tree mismatch`);
    assert.equal(observedWheelHashes[role], roles[role].wheel_sha256, `${role} wheel bytes differ`);
  }
  return validateFrozenIdentities({
    schema: "cli-0170-qualification-identities/v1",
    experiment_id: config.experimentId,
    status: "identities-frozen-awaiting-launch-review",
    schedule_sha256: schedule.digest(),
    roles,
    main_commit_at_freeze: mainCommit,
    build_receipt_sha256: buildReceiptSha256,
    observations_started: false,
    launch_ready: false,
    release_authorized: false,
  });
}
function loadFrozenIdentities(file = path.join(__dirname, "frozen-identities.json.txt")) {
  assert(
    fs.existsSync(file),
    "Final candidate identities are not frozen; staged values cannot admit observations",
  );
  const bytes = fs.readFileSync(file, "utf8");
  const record = validateFrozenIdentities(JSON.parse(bytes));
  assert.equal(bytes, identityBytes(record), "Identity file must use its canonical frozen bytes");
  return record;
}
function publishNew(target, bytes) {
  const staging = `${target}.staging-${crypto.randomUUID()}`;
  const fd = fs.openSync(staging, "wx", 0o600);
  try {
    try {
      fs.writeFileSync(fd, bytes);
      fs.fsyncSync(fd);
    } finally {
      fs.closeSync(fd);
    }
    fs.linkSync(staging, target);
  } finally {
    fs.unlinkSync(staging);
  }
}
function main(argv) {
  if (argv[0] === "--check") {
    assert.equal(argv.length, 1);
    const record = loadFrozenIdentities();
    process.stdout.write(
      `${JSON.stringify({ status: record.status, identities_sha256: identityDigest(record), launch_ready: false })}\n`,
    );
    return;
  }
  assert.equal(
    argv.length,
    7,
    "Usage: node identities.cjs REPO MAIN_REF CANDIDATE.json PUBLISHED.whl EARLIER.whl HELD.whl BUILD-RECEIPT.json; or --check",
  );
  const [repo, mainRef, candidateFile, publishedWheel, earlierWheel, heldWheel, receiptFile] = argv;
  assert(
    /^refs\/(heads\/main|remotes\/origin\/main)$/.test(mainRef),
    "Use an explicit local main reference after independent remote readback",
  );
  const git = (revision) =>
    execFileSync("git", ["-C", repo, "rev-parse", "--verify", revision], {
      encoding: "utf8",
    }).trim();
  const held = JSON.parse(fs.readFileSync(candidateFile));
  validateRole(held);
  const roles = { ...pinnedStage.roles, held };
  const receiptBytes = fs.readFileSync(receiptFile),
    receipt = JSON.parse(receiptBytes);
  assert.equal(receipt.candidate_commit, held.commit);
  assert.equal(receipt.candidate_tree, held.tree);
  assert.equal(receipt.wheel_sha256, held.wheel_sha256);
  // The root workflow independently reviews this retained receipt. Reading it
  // binds the evidence; it does not authenticate arbitrary user-supplied prose.
  const record = createFrozenIdentities({
    stage: pinnedStage,
    held,
    mainCommit: git(`${mainRef}^{commit}`),
    resolvedTrees: Object.fromEntries(
      config.roles.map((role) => [role, git(`${roles[role].commit}^{tree}`)]),
    ),
    observedWheelHashes: Object.fromEntries(
      config.roles.map((role, i) => [
        role,
        sha256(fs.readFileSync([publishedWheel, earlierWheel, heldWheel][i])),
      ]),
    ),
    buildReceiptSha256: sha256(receiptBytes),
  });
  publishNew(path.join(__dirname, "frozen-identities.json.txt"), identityBytes(record));
  process.stdout.write(`${identityDigest(record)}  frozen-identities.json.txt\n`);
}
if (require.main === module) {
  main(process.argv.slice(2));
}
module.exports = {
  createFrozenIdentities,
  validateFrozenIdentities,
  loadFrozenIdentities,
  identityBytes,
  identityDigest,
  publishNew,
};
