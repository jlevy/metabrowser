import assert from "node:assert/strict";
import { execFileSync, spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { setTimeout as delay } from "node:timers/promises";
import overlaysModule from "./overlays.cjs";

const { config, sha256 } = overlaysModule;
const here = path.dirname(fileURLToPath(import.meta.url));
const scheduleBytes = fs.readFileSync(path.join(here, "schedule.json"));
const schedule = JSON.parse(scheduleBytes);
const args = Object.fromEntries(
  Array.from({ length: (process.argv.length - 2) / 2 }, (_, i) => [
    process.argv[2 + i * 2],
    process.argv[3 + i * 2],
  ]),
);
assert.deepEqual(Object.keys(args).sort(), ["--driver", "--host", "--metab", "--out", "--root"]);
assert.equal(process.platform, "darwin");
assert.equal(process.env.GITHUB_ACTIONS, "true");
assert.equal(process.env.RUNNER_ENVIRONMENT, "github-hosted");
assert(
  !process.env.GH_TOKEN && !process.env.GITHUB_TOKEN,
  "capture must not inherit a GitHub token",
);
const root = fs.realpathSync(args["--root"]);
const out = path.resolve(args["--out"]);
const metab = path.resolve(args["--metab"]);
assert.equal(metab, path.join(root, ".venv/bin/metab"), "use this candidate’s locked editable CLI");
const driver = fs.realpathSync(args["--driver"]);
const host = schedule.hosts.find((h) => h.id === args["--host"]);
assert(host, "unknown host slot");
assert(!fs.existsSync(out), "never resume or replace an observation directory");
fs.mkdirSync(out, { recursive: true });
const save = (name, value) =>
  fs.writeFileSync(path.join(out, name), JSON.stringify(value, null, 2) + "\n");
const campaign = {
  schema: 1,
  diagnostic_only: true,
  host: host.id,
  runner_id: `${process.env.GITHUB_RUN_ID}/${process.env.GITHUB_RUN_ATTEMPT}/${host.id}`,
  schedule_sha256: sha256(scheduleBytes),
  config_sha256: sha256(fs.readFileSync(path.join(here, "config.json"))),
  base: config.base,
  integrity_ok: true,
  stop_reason: null,
  started: new Date().toISOString(),
  units: host.units.map((unit) => ({
    ...unit,
    arms: unit.arms.map((arm, i) => ({
      id: `${unit.id}-s${i + 1}`,
      arm,
      status: "not-run",
      record_path: null,
      precleanup_record_path: null,
      error: null,
      cleanup_errors: [],
    })),
  })),
};
const checkpoint = () => {
  save("campaign.next.json", campaign);
  fs.renameSync(path.join(out, "campaign.next.json"), path.join(out, "campaign.json"));
};
checkpoint();
const modulePath = (p) => pathToFileURL(path.join(root, p)).href;
let cleanup;
let restore;
const collectFileFacts = (dir) =>
  Object.fromEntries(
    fs
      .readdirSync(dir, { recursive: true })
      .map((name) => String(name))
      .filter((name) => fs.statSync(path.join(dir, name)).isFile())
      .map((name) => {
        const stat = fs.statSync(path.join(dir, name));
        return [name, { size: stat.size, mtime: stat.mtimeMs, ino: stat.ino }];
      }),
  );

try {
  const capture = await import(modulePath("apps/macos/webkit-gate/run.mjs"));
  const { Cleanup, cleanUpBeforeExit, startMetab, terminate } = await import(
    modulePath("apps/macos/webkit-gate/processes.mjs")
  );
  cleanup = new Cleanup();
  restore = cleanUpBeforeExit(cleanup);
  const scratch = path.join(out, "scratch");
  fs.mkdirSync(scratch);
  const corpus = path.join(out, "corpus");
  const postcheck = fs.readFileSync(path.join(here, "postcheck.js"), "utf8");
  const probe = fs.readFileSync(path.join(root, "apps/macos/webkit-gate/probe.js"), "utf8");
  const facts = await capture.machineFacts(metab);
  const uvVersion = execFileSync("uv", ["--version"], { encoding: "utf8" }).trim();
  const pythonVersion = execFileSync(
    "uv",
    ["run", "--frozen", "--no-sync", "--project", root, "python", "--version"],
    { encoding: "utf8" },
  ).trim();
  assert.equal(process.version, "v24.18.0");
  assert.match(uvVersion, /^uv 0\.11\.26(?:\s|$)/);
  assert.equal(pythonVersion, "Python 3.13.14");
  assert.equal(facts.commit, config.base.slice(0, 12));
  for (const name of ["macos", "webkit", "chrome"])
    assert.equal(facts[name], config.expected[name], name);
  campaign.host_identity = {
    ...facts,
    node: process.version,
    uv: uvVersion,
    python: pythonVersion,
    architecture: process.arch,
    driver_sha256: sha256(fs.readFileSync(driver)),
    kernel: os.release(),
    memory: os.totalmem(),
  };
  const overlayFiles = JSON.parse(
    fs.readFileSync(args["--root"] + "/binary-layout-overlay.json"),
  ).output;
  const expectedFiles = { ...config.source_sha256, ...overlayFiles };
  for (const [file, hash] of Object.entries(expectedFiles))
    assert.equal(sha256(fs.readFileSync(path.join(root, file))), hash, file);
  campaign.overlays = overlayFiles;
  const corpora = await capture.writeCorpora(corpus);
  campaign.corpora = corpora.files;
  const corpusFacts = collectFileFacts(corpus);
  const server = await startMetab(metab, corpus, scratch, { cleanup });
  const servedModule = await fetch(`${server.origin}/plugin-static/binary/bytes-view.js`, {
    signal: AbortSignal.timeout(10000),
  });
  assert.equal(servedModule.status, 200);
  campaign.served_binary_sha256 = sha256(Buffer.from(await servedModule.arrayBuffer()));
  assert.equal(
    campaign.served_binary_sha256,
    expectedFiles["src/metabrowser/builtin_plugins/binary/bytes-view.js"],
  );
  const servers = { metab: server.origin, static: server.origin, treemap: null };
  const awake = spawn("/usr/bin/caffeinate", ["-d", "-i", "-u", "-w", String(process.pid)], {
    stdio: "ignore",
  });
  cleanup.add(() => terminate(awake));

  // Exactly the prior hosted admission, after the driver build and corpus work.
  // This is a bounded pre-campaign wait, never an observation retry.
  let quiet = 0;
  for (let attempt = 0; attempt < 97; attempt++) {
    const load = os.loadavg();
    fs.appendFileSync(
      path.join(out, "load-admission.jsonl"),
      JSON.stringify({ attempt, at: new Date().toISOString(), load, maximum: os.cpus().length }) +
        "\n",
    );
    quiet = load[0] <= os.cpus().length ? quiet + 1 : 0;
    if (quiet >= 7) break;
    if (attempt === 96) throw new Error("bounded initial quiet admission refused");
    await delay(10000);
  }
  checkpoint();
  for (const unit of campaign.units) {
    for (const arm of unit.arms) {
      assert.deepEqual(collectFileFacts(corpus), corpusFacts, "corpus changed within host");
      for (const [file, hash] of Object.entries(expectedFiles))
        assert.equal(sha256(fs.readFileSync(path.join(root, file))), hash, file);
      assert.equal(await capture.screenLocked(), false, "screen locked");
      assert.equal(
        sha256(fs.readFileSync(driver)),
        campaign.host_identity.driver_sha256,
        "driver changed",
      );
      const armDir = path.join(out, arm.id);
      fs.mkdirSync(armDir);
      arm.precleanup_record_path = `${arm.id}/precleanup-record.json`;
      process.env.BINARY_LAYOUT_RECORD_PATH = path.join(out, arm.precleanup_record_path);
      const script =
        `globalThis.__binaryLayoutArm=${JSON.stringify(arm.arm)};\n` +
        `globalThis.__webkitGateConfig=${JSON.stringify({ ...capture.CASES[unit.case].config, timeoutMs: 120000 })};\n` +
        postcheck +
        "\n" +
        probe;
      fs.writeFileSync(path.join(armDir, "injected.js"), script);
      arm.injected_sha256 = sha256(script);
      arm.load_average = capture.loadAverage();
      arm.started = new Date().toISOString();
      const started = Date.now();
      const owned = new Cleanup();
      const release = cleanup.add(() => owned.run());
      let record;
      try {
        const url = capture.CASES[unit.case].url(servers);
        record =
          unit.engine === "chrome"
            ? await capture.chromeSample(url, script, armDir, owned)
            : await capture.webkitSample(driver, url, script, armDir, owned);
        arm.record_path = `${arm.id}/record.json`;
        save(arm.record_path, record);
        arm.metrics = capture.CASES[unit.case].metrics(record);
        arm.status = "captured";
      } catch (error) {
        arm.error = String(error.stack || error);
        arm.status = "refused";
      } finally {
        arm.wall_ms = Date.now() - started;
        arm.cleanup_errors = (await owned.run()).map(String);
        release();
        delete process.env.BINARY_LAYOUT_RECORD_PATH;
        checkpoint();
      }
      if (arm.cleanup_errors.length) throw new Error(`owned cleanup failed: ${arm.id}`);
      if (record) {
        assert.deepEqual(
          record.environment.viewport,
          config.expected.viewport,
          "viewport mismatch",
        );
        assert.equal(record.environment.device_pixel_ratio, config.expected.dpr);
        assert.equal(record.environment.visibility, "visible");
        assert.equal(record.environment.visibility_at_end, "visible");
        if (unit.engine === "chrome") {
          assert.equal(record.engine.product, config.expected.chrome_product);
          assert.equal(record.engine.revision, config.expected.chrome_revision);
        }
        const semantics = record.result.layout_experiment;
        assert.equal(semantics.arm, arm.arm, "arm attribution mismatch");
        if (!semantics.postcheck_error) {
          assert.equal(semantics.inline_treatment_valid, true, "inline treatment mismatch");
        }
        arm.semantic_ok =
          !semantics.postcheck_error &&
          semantics.inline_treatment_valid &&
          semantics.css_supported &&
          semantics.errors.length === 0;
        arm.find_ok =
          !semantics.postcheck_error &&
          semantics.find.available &&
          semantics.find.initially_offscreen &&
          semantics.find.found &&
          semantics.find.selected &&
          semantics.find.revealed &&
          !semantics.find.error;
        // These checks retain the capture and refuse a semantics-preserving
        // interpretation; they never substitute a new observation.
      }
      checkpoint();
    }
  }
  for (const [file, entry] of Object.entries(corpora.files)) {
    assert.equal(
      sha256(fs.readFileSync(path.join(corpus, file))),
      entry.sha256,
      "final corpus digest",
    );
  }
  const arms = campaign.units.flatMap((unit) => unit.arms);
  campaign.measurement_complete = arms.every((arm) => arm.status === "captured");
  campaign.semantics_complete = arms.every((arm) => arm.semantic_ok === true);
  campaign.find_capability_complete = arms.every((arm) => arm.find_ok === true);
  if (
    !campaign.measurement_complete ||
    !campaign.semantics_complete ||
    !campaign.find_capability_complete
  ) {
    process.exitCode = 2;
  }
} catch (error) {
  campaign.integrity_ok = false;
  campaign.stop_reason = String(error.stack || error);
  process.exitCode = 2;
} finally {
  campaign.cleanup_errors = ((await cleanup?.run()) ?? []).map(String);
  if (campaign.cleanup_errors.length) {
    campaign.integrity_ok = false;
    process.exitCode = 2;
  }
  campaign.finished = new Date().toISOString();
  checkpoint();
  restore?.();
}
