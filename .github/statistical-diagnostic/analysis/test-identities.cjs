"use strict";
const stage=require("./identity-stage.json");
const {createFrozenIdentities}=require("./identities.cjs");
function candidate() {
  return {commit: "0123456789abcdef0123456789abcdef01234567", tree: "89abcdef0123456789abcdef0123456789abcdef", wheel_sha256: "0123456789abcdef".repeat(4)};
}
function freezeFixture() {
  const held = candidate();
  return createFrozenIdentities({stage, held, mainCommit: held.commit,
    resolvedTrees: {...Object.fromEntries(Object.entries(stage.roles).filter(([, value]) => value).map(([role, value]) => [role, value.tree])), held: held.tree},
    observedWheelHashes: {...Object.fromEntries(Object.entries(stage.roles).filter(([, value]) => value).map(([role, value]) => [role, value.wheel_sha256])), held: held.wheel_sha256},
    buildReceiptSha256: "fedcba9876543210".repeat(4)});
}
module.exports={candidate,freezeFixture};
