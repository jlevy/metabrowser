import assert from "node:assert/strict";
import { execFileSync, spawn, spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { setTimeout as delay } from "node:timers/promises";
import { pathToFileURL } from "node:url";
import { Connection } from "../../explorations/performance-loop/pr-cdp.mjs";

const executable = "Contents/MacOS/Google Chrome";
const framework = "Contents/Frameworks/Google Chrome Framework.framework";
const requirement =
  'identifier "com.google.Chrome" and anchor apple generic and certificate 1[field.1.2.840.113635.100.6.2.6] exists and certificate leaf[field.1.2.840.113635.100.6.1.13] exists and certificate leaf[subject.OU] = "EQHXZ8M8AV"';
const run = (command, args) => execFileSync(command, args, { encoding: "utf8" }).trim();
const json = (file) => JSON.parse(fs.readFileSync(file, "utf8"));

function fileStamp(file) {
  const { dev, ino, ctimeNs, size } = fs.lstatSync(file, { bigint: true });
  return [dev, ino, ctimeNs, size].map(String);
}

function inside(bundle, relative) {
  const resolved = fs.realpathSync(path.join(bundle, relative));
  assert.ok(resolved.startsWith(bundle + path.sep), "file resolves outside bundle");
  return resolved;
}

async function sha256(file) {
  const hash = createHash("sha256");
  for await (const chunk of fs.createReadStream(file)) hash.update(chunk);
  return hash.digest("hex");
}

export function signingIdentity(display) {
  assert.equal(display.status, 0, display.stderr);
  const designated = display.stdout.match(/^designated => .+$/m)?.[0];
  assert.ok(designated, "missing designated requirement");
  const cdhash = display.stderr.match(/^CDHash=([a-f0-9]{40})$/m)?.[1];
  assert.ok(cdhash, "missing signed code directory hash");
  return { designated, cdhash };
}

const installedChrome = "/Applications/Google Chrome.app";
const metadataDiagnostic = ": resource fork, Finder information, or similar detritus not allowed";

export function exactSidebandFailure(result, bundle) {
  if (result.status !== 1 || result.error || result.signal) return false;
  const lines = result.stderr.trim().split("\n");
  if (lines[0] !== bundle + metadataDiagnostic) return false;
  if (lines.length === 1) return true;
  const prefix = "In subcomponent: " + bundle + "/";
  if (lines.length !== 2 || !lines[1].startsWith(prefix)) return false;
  return lines[1]
    .slice(prefix.length)
    .split("/")
    .every((part) => part && part !== "." && part !== "..");
}

export function sameSource(before, after) {
  function comparable(observation) {
    const { verification } = observation;
    const lines = verification.diagnostic.split("\n");
    // Codesign reports only the first offending subcomponent, which can vary between identical scans.
    if (verification.strict || lines.length !== 2) return observation;
    assert.ok(
      exactSidebandFailure({ status: 1, stderr: verification.diagnostic }, installedChrome),
    );
    return {
      ...observation,
      verification: { ...verification, diagnostic: lines[0] + "\nIn subcomponent: [verified]" },
    };
  }
  assert.deepEqual(comparable(before), comparable(after), "installed Chrome changed during copy");
}

export function removableSideband(attr) {
  // FinderInfo is a fixed-size Finder descriptor; a populated resource fork needs separate review.
  return (
    (attr.name === "com.apple.FinderInfo" && attr.bytes === 32) ||
    (attr.name === "com.apple.ResourceFork" && attr.bytes === 0)
  );
}

function sidebands(bundle) {
  const listing = execFileSync("/usr/bin/xattr", ["-rs", bundle], {
    encoding: "utf8",
    maxBuffer: 32 * 1024 * 1024,
  });
  const records = [];
  for (const line of listing.trimEnd().split("\n").sort()) {
    const match = /^(.+): (com\.apple\.(?:FinderInfo|ResourceFork))$/.exec(line);
    if (!match) continue;
    const [, file, name] = match;
    assert.ok(
      file === bundle ||
        (file.startsWith(bundle + "/") && inside(bundle, path.relative(bundle, file))),
    );
    const hex = run("/usr/bin/xattr", ["-psx", name, file]).replace(/\s/g, "");
    assert.match(hex, /^(?:[a-f0-9]{2})*$/i);
    const data = Buffer.from(hex, "hex");
    records.push({
      path: path.relative(bundle, file),
      name,
      bytes: data.length,
      sha256: createHash("sha256").update(data).digest("hex"),
    });
  }
  return records;
}

function cleanStage(source) {
  const bundle = path.join(
    fs.realpathSync(process.env.RUNNER_TEMP),
    "native-chrome-pin/stage/Google Chrome.app",
  );
  assert.equal(fs.realpathSync(bundle), bundle, "staging path must not be a symlink");
  for (const attr of source.verification.sidebands) {
    assert.ok(removableSideband(attr), "unreviewed source sideband data in " + attr.path);
  }
  const attrs = sidebands(bundle);
  for (const attr of attrs) {
    assert.notDeepEqual(
      fileStamp(path.join(bundle, attr.path)).slice(0, 2),
      fileStamp(path.join(installedChrome, attr.path)).slice(0, 2),
      "metadata target aliases installed source",
    );
    assert.ok(
      source.verification.sidebands.some(
        (record) =>
          record.path === attr.path && record.name === attr.name && record.sha256 === attr.sha256,
      ),
      "staged metadata differs from the signed source",
    );
    assert.ok(removableSideband(attr), "unreviewed sideband data in " + attr.path);
  }
  for (const attr of attrs) {
    run("/usr/bin/xattr", ["-sd", attr.name, path.join(bundle, attr.path)]);
  }
  assert.deepEqual(sidebands(bundle), []);
  return { removed: attrs };
}

async function files(input) {
  const bundle = fs.realpathSync(input);
  const binary = inside(bundle, executable);
  const library = inside(bundle, framework + "/Google Chrome Framework");
  const current = path.join(bundle, framework, "Versions/Current");
  const plist = inside(bundle, "Contents/Info.plist");
  const resources = inside(bundle, "Contents/_CodeSignature/CodeResources");
  const stamps = () => [bundle, binary, current, library, plist, resources].map(fileStamp);
  const before = stamps();
  const signing = "/usr/bin/codesign";
  const strict = spawnSync(
    signing,
    ["--verify", "--deep", "--strict", "--all-architectures", bundle],
    { encoding: "utf8" },
  );
  if (strict.stderr) process.stderr.write(strict.stderr);
  const verification = {
    strict: strict.status === 0,
    diagnostic: strict.stderr.trim(),
    sidebands: bundle === installedChrome ? sidebands(bundle) : [],
  };
  if (!verification.strict) {
    assert.ok(bundle === installedChrome && exactSidebandFailure(strict, bundle), strict.stderr);
    const subcomponent = verification.diagnostic.split("\n")[1];
    if (subcomponent) {
      const relative = subcomponent.slice(("In subcomponent: " + bundle + "/").length);
      const actual = path.relative(bundle, inside(bundle, relative));
      assert.ok(
        verification.sidebands.some(
          (record) => record.path === actual || record.path.startsWith(actual + "/"),
        ),
        "codesign-reported subcomponent must contain observed sideband metadata",
      );
    }
    run(signing, ["--verify", "--deep", "--strict=symlinks", "--all-architectures", bundle]);
    assert.ok(
      verification.sidebands.length,
      "strict source diagnostic without identified metadata",
    );
  }
  run(signing, ["--verify", "--all-architectures", "-R=" + requirement, bundle]);
  const display = spawnSync(
    signing,
    ["-d", "--architecture", "arm64", "-r-", "--verbose=4", bundle],
    { encoding: "utf8" },
  );
  const { designated, cdhash } = signingIdentity(display);
  const version = run("/usr/bin/plutil", [
    "-extract",
    "CFBundleShortVersionString",
    "raw",
    "-o",
    "-",
    plist,
  ]);
  const content = {
    requirement,
    designated,
    cdhash,
    version,
    codeResourcesSha256: await sha256(resources),
    binaries: [],
  };
  for (const file of [binary, library]) {
    const architectures = run("/usr/bin/lipo", ["-archs", file]).split(/\s+/);
    assert.ok(architectures.includes("arm64"));
    content.binaries.push({
      path: path.relative(bundle, file),
      architectures,
      sha256: await sha256(file),
    });
  }
  assert.deepEqual(stamps(), before, "bundle changed while reading");
  return { content, fileStamps: before, verification };
}

export function sameCopy(source, copy) {
  assert.deepEqual(copy.content, source.content, "snapshot differs from installed signed Chrome");
  for (const i of [1, 3]) {
    assert.notDeepEqual(
      copy.fileStamps[i].slice(0, 2),
      source.fileStamps[i].slice(0, 2),
      "shared file identity",
    );
  }
}

export function runtimeIdentity(version, bundleVersion) {
  assert.equal(version.product, "Chrome/" + bundleVersion);
  assert.match(version.revision, /^@[0-9a-f]{40}$/);
  assert.match(version.jsVersion, /^\d+(\.\d+)+.*$/);
  return { product: version.product, revision: version.revision, jsVersion: version.jsVersion };
}

function readOnly(bundle) {
  // EROFS specifically distinguishes a read-only mount from a writable volume with an ACL.
  assert.throws(
    () => {
      const probeFile = path.join(path.dirname(bundle), ".write-test");
      fs.closeSync(fs.openSync(probeFile, "wx"));
      fs.unlinkSync(probeFile);
    },
    { code: "EROFS" },
  );
}

export function signalGroup(pid, signal, send = process.kill) {
  try {
    send(-pid, signal);
    return true;
  } catch (error) {
    if (error.code === "ESRCH") return false;
    // Darwin can deny signal 0 while a just-killed group member is being reaped.
    // Keep polling for ESRCH. A denied probe does not prove the group is gone.
    if (signal === 0 && error.code === "EPERM") return true;
    throw error;
  }
}

export async function stopGroup(pid, graceMs = 5000) {
  assert.ok(Number.isSafeInteger(pid) && pid > 1);
  for (const signal of ["SIGTERM", "SIGKILL"]) {
    if (!signalGroup(pid, signal)) return;
    const deadline = performance.now() + graceMs;
    do {
      if (!signalGroup(pid, 0)) return;
      await delay(50);
    } while (performance.now() < deadline);
  }
  assert.ok(!signalGroup(pid, 0), "private browser process group survived SIGKILL");
}

async function probe(input, processEvidence) {
  const bundle = fs.realpathSync(input);
  readOnly(bundle);
  const version = run("/usr/bin/plutil", [
    "-extract",
    "CFBundleShortVersionString",
    "raw",
    "-o",
    "-",
    inside(bundle, "Contents/Info.plist"),
  ]);
  const binary = inside(bundle, executable);
  const library = inside(bundle, framework + "/Google Chrome Framework");
  const profile = fs.mkdtempSync(path.join(process.env.TMPDIR, "chrome-profile-"));
  const child = spawn(
    binary,
    [
      "--no-first-run",
      "--no-default-browser-check",
      "--disable-background-networking",
      "--use-mock-keychain",
      "--remote-debugging-port=0",
      "--user-data-dir=" + profile,
      "about:blank",
    ],
    { stdio: "ignore", detached: true },
  );
  let launchError;
  child.on("error", (error) => {
    launchError = error;
  });
  let connection;
  try {
    const portFile = path.join(profile, "DevToolsActivePort");
    const deadline = Date.now() + 30_000;
    while (!fs.existsSync(portFile)) {
      if (launchError) throw launchError;
      assert.ok(
        child.exitCode === null && child.signalCode === null && Date.now() < deadline,
        "Chrome did not open CDP",
      );
      await delay(100);
    }
    const [port, socket] = fs.readFileSync(portFile, "utf8").trim().split("\n");
    assert.match(port, /^\d+$/);
    assert.match(socket, /^\/devtools\/browser\/[0-9a-f-]+$/);
    connection = new Connection("ws://127.0.0.1:" + port + socket);
    await Promise.race([
      connection.open(),
      delay(10_000, null, { ref: false }).then(() => {
        throw Error("CDP connection timed out");
      }),
    ]);
    const browser = runtimeIdentity(await connection.send("Browser.getVersion"), version);
    const { processInfo } = await connection.send("SystemInfo.getProcessInfo");
    assert.ok(
      processInfo.some((p) => p.type === "browser" && p.id === child.pid),
      "unexpected CDP process",
    );
    const names = run("/usr/sbin/lsof", ["-a", "-p", String(child.pid), "-d", "txt", "-Fn"])
      .split("\n")
      .filter((s) => s.startsWith("n"))
      .map((s) => s.slice(1));
    const loaded = [binary, library].map((wanted) => {
      const paths = names
        .filter((file) => path.basename(file) === path.basename(wanted))
        .map((file) => fs.realpathSync(file));
      assert.deepEqual([...new Set(paths)], [wanted], "unexpected loaded Chrome code");
      return path.relative(bundle, wanted);
    });
    fs.writeFileSync(
      processEvidence,
      JSON.stringify(
        {
          launchedPid: child.pid,
          cdpBrowserPid: processInfo.find((p) => p.type === "browser" && p.id === child.pid).id,
          mappedFiles: loaded.map((name) => path.join(bundle, name)),
        },
        null,
        2,
      ) + "\n",
      { flag: "wx" },
    );
    return { ...browser, loaded };
  } finally {
    connection?.close();
    if (child.pid) await stopGroup(child.pid);
    fs.rmSync(profile, { recursive: true, force: true });
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  assert.ok(
    process.env.GITHUB_ACTIONS === "true" &&
      process.env.RUNNER_ENVIRONMENT === "github-hosted" &&
      process.platform === "darwin" &&
      process.arch === "arm64",
    "hosted Apple silicon only",
  );
  const [mode, input, processEvidence] = process.argv.slice(2);
  if (mode === "compare-source") {
    sameSource(
      json(path.join(input, "source-before.json")),
      json(path.join(input, "source-after.json")),
    );
  } else if (mode === "compare-copy") {
    sameCopy(
      json(path.join(input, "source-after.json")),
      json(path.join(input, "start-files.json")),
    );
  } else if (mode === "clean-stage") {
    console.log(JSON.stringify(cleanStage(json(input)), null, 2));
  } else {
    assert.ok(mode === "files" || mode === "probe");
    console.log(
      JSON.stringify(
        await (mode === "files" ? files(input) : probe(input, processEvidence)),
        null,
        2,
      ),
    );
  }
}
