import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import { once } from "node:events";
import test from "node:test";
import { sameCopy, runtimeIdentity, signingIdentity, stopGroup } from "./identity.mjs";

test("the codesign display supplies the requirement and CDHash on separate streams", {
  skip: process.platform !== "darwin",
}, () => {
  const display = spawnSync("/usr/bin/codesign", ["-d", "-r-", "--verbose=4", "/bin/bash"], {
    encoding: "utf8",
  });
  const signed = signingIdentity(display);
  assert.match(signed.designated, /^designated => .+$/);
  assert.match(signed.cdhash, /^[0-9a-f]{40}$/);
});

test("group termination reaps a TERM-resistant helper after its leader exits", {
  timeout: 10_000,
}, async () => {
  const group = spawn(
    "/bin/sh",
    ["-c", "trap '' TERM; sleep 15 </dev/null >/dev/null 2>&1 & echo $!"],
    {
      detached: true,
      stdio: ["ignore", "pipe", "inherit"],
    },
  );
  const exited = once(group, "exit");
  const chunks = [];
  for await (const chunk of group.stdout) chunks.push(chunk);
  const [code] = await exited;
  assert.equal(code, 0);
  const helper = Number(Buffer.concat(chunks).toString().trim());
  assert.ok(Number.isSafeInteger(helper) && helper > 1);
  process.kill(helper, 0);
  await stopGroup(group.pid, 700);
  assert.throws(() => process.kill(helper, 0), { code: "ESRCH" });
});

const content = {
  version: "158.0.8127.89",
  binaries: [
    { path: "Contents/MacOS/Google Chrome", sha256: "ab".repeat(32) },
    { path: "Contents/Frameworks/lib", sha256: "cd".repeat(32) },
  ],
};
const installed = { content, fileStamps: Array.from({ length: 5 }, (_, i) => ["1", String(i)]) };
const copied = { content, fileStamps: Array.from({ length: 5 }, (_, i) => ["2", String(i)]) };

test("independent files retain both hashes, including when the launcher does not change", () => {
  sameCopy(installed, copied);
  const different = structuredClone(copied);
  different.content.binaries[1].sha256 = "dc".repeat(32);
  assert.throws(() => sameCopy(installed, different), /snapshot differs/);
  assert.throws(() => sameCopy(installed, installed), /shared file identity/);
});

test("a running browser must match the copied version and expose both engine identities", () => {
  const cdp = {
    product: "Chrome/" + content.version,
    revision: "@" + "ab".repeat(20),
    jsVersion: "15.8.1",
  };
  assert.deepEqual(runtimeIdentity(cdp, content.version), cdp);
  assert.throws(() => runtimeIdentity(cdp, "158.0.8127.108"));
  for (const field of ["revision", "jsVersion"]) {
    assert.throws(() => runtimeIdentity({ ...cdp, [field]: "" }, content.version));
  }
});
