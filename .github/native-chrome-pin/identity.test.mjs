import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import { once } from "node:events";
import test from "node:test";
import {
  exactSidebandFailure,
  removableSideband,
  sameCopy,
  sameSource,
  runtimeIdentity,
  signingIdentity,
  stopGroup,
  signalGroup,
} from "./identity.mjs";

test("a different first sideband offender is equivalent only when every identity field matches", () => {
  const base = "/Applications/Google Chrome.app";
  const message =
    base +
    ": resource fork, Finder information, or similar detritus not allowed\nIn subcomponent: " +
    base +
    "/Contents/";
  const before = {
    content: { codeResourcesSha256: "01".repeat(32) },
    fileStamps: [["1", "2"]],
    verification: {
      strict: false,
      diagnostic: message + "one",
      sidebands: [{ path: "Contents/one" }, { path: "Contents/two" }],
    },
  };
  const after = structuredClone(before);
  after.verification.diagnostic = message + "two";
  sameSource(before, after);
  for (const mutate of [
    (obs) => obs.verification.sidebands.pop(),
    (obs) => (obs.verification.diagnostic += "\nother error"),
    (obs) => (obs.verification.diagnostic = message + "../../outside"),
    (obs) => (obs.verification.strict = true),
    (obs) => (obs.content.codeResourcesSha256 = "02".repeat(32)),
    (obs) => (obs.fileStamps[0][1] = "3"),
  ]) {
    const changed = structuredClone(after);
    mutate(changed);
    assert.throws(() => sameSource(before, changed));
  }
  assert.equal(after.verification.diagnostic, message + "two");
});

test("only the isolated Finder sideband diagnostic permits a source recheck", () => {
  const bundle = "/Applications/Google Chrome.app";
  const message =
    bundle +
    ": resource fork, Finder information, or similar detritus not allowed\nIn subcomponent: " +
    bundle +
    "/Contents/Helpers/GPU.app\n";
  const result = { status: 1, stderr: message };
  assert.ok(exactSidebandFailure(result, bundle));
  for (const changed of [
    message + "invalid signature\n",
    "a sealed resource is missing",
    message.replace("In subcomponent: " + bundle, "In subcomponent: /unexpected"),
  ]) {
    assert.ok(!exactSidebandFailure({ ...result, stderr: changed }, bundle));
  }
  assert.ok(!exactSidebandFailure({ ...result, signal: "SIGTERM" }, bundle));
});

test("private copy only drops fixed FinderInfo and empty resource forks", () => {
  assert.ok(removableSideband({ name: "com.apple.FinderInfo", bytes: 32 }));
  assert.ok(removableSideband({ name: "com.apple.ResourceFork", bytes: 0 }));
  for (const [name, bytes] of [
    ["com.apple.FinderInfo", 33],
    ["com.apple.ResourceFork", 1],
    ["com.apple.quarantine", 32],
  ]) {
    assert.ok(!removableSideband({ name, bytes }));
  }
});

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

test("a transient denied probe waits for confirmed group disappearance", () => {
  const responses = ['EPERM', 'EPERM', 'ESRCH'];
  const send = (target, signal) => {
    assert.equal(target, -127);
    assert.equal(signal, 0);
    const code = responses.shift();
    throw Object.assign(new Error(code), { code });
  };
  assert.equal(signalGroup(127, 0, send), true);
  assert.equal(signalGroup(127, 0, send), true);
  assert.equal(signalGroup(127, 0, send), false);
  const denied = () => { throw Object.assign(new Error('denied'), { code: 'EPERM' }); };
  assert.throws(() => signalGroup(127, 'SIGTERM', denied), { code: 'EPERM' });
  assert.throws(() => signalGroup(127, 'SIGKILL', denied), { code: 'EPERM' });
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
