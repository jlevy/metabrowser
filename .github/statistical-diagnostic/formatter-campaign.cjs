"use strict";
const fs = require("node:fs"), path = require("node:path"), cp = require("node:child_process"), crypto = require("node:crypto"), assert = require("node:assert/strict");
const {stopOwnedGroup} = require("./cleanup.cjs");
const studyDir=path.join(__dirname,"inputs/formatter-study"), roster=require(path.join(studyDir,"campaign-integration/roster.cjs")), protocol=roster.verifiedInputs(), variants=require(path.join(studyDir,"variant-manifest.json"));
const basePins=require("./pins.json");
const pins={...basePins,roles:{...basePins.roles,...Object.fromEntries(["A","B"].map(role=>[role,{source:protocol.source.source,wheel_sha256:variants.roles[role].wheel_sha256}]))}};
const frozen = require("./frozen-identities.json");
const identitiesSHA = "9590112a84794711fbe290289e8465701f906f197921314f40df4ca5b8edb844";
const experimentId = protocol.study;
const SCHEDULE_SHA = "a76d9c41df96089637d1b96a31c196e2ad7a0dfeeedc923795664d16180154b9";
const sha = bytes => crypto.createHash("sha256").update(bytes).digest("hex");
const read = file => JSON.parse(fs.readFileSync(file));
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const write = (file, value) => fs.writeFileSync(file, JSON.stringify(value, null, 2) + "\n");
const sameCorpus = (left, right) => left?.corpus_fingerprint === right?.corpus_fingerprint && left?.corpus_launch_marker === right?.corpus_launch_marker;
class IntegrityError extends Error {}
function invariant(ok, message) {if (!ok) throw new IntegrityError(message);}
function parse(argv) {
  const options = {};
  for (let i = 0; i < argv.length; i += 2) {
    assert.ok(["--support", "--output", "--chrome", "--shard"].includes(argv[i]) && argv[i + 1] && !options[argv[i].slice(2)]);
    options[argv[i].slice(2)] = argv[i + 1];
  }
  for (const key of ["support", "output", "chrome", "shard"]) assert.ok(options[key], "Usage: node campaign.cjs --support DIR --output NEW_DIR --chrome FILE --shard h01");
  for (const key of ["support", "output", "chrome"]) options[key] = path.resolve(options[key]);
  return options;
}
function schedule(shard){return roster.units(shard);}
function armRows(shard, units) {
  return units.map(unit => ({...unit, arms: unit.roles.map((role, i) => ({id: `${unit.id}-s${i + 1}`, shard_id: shard,
    unit_id: unit.id, kind: unit.kind, slot: i + 1, role, aa_label: unit.aa_labels?.[i] ?? null,
    status: "not-run", capture_exit: null, record_exit: null, raw_path: null, nonce: null, ledger_row: null, refusal: "scheduled-not-run"}))}));
}
async function quiet(output, now = () => fs.readFileSync("/proc/loadavg", "utf8").trim(), delay = sleep) {
  const samples = [];
  for (let attempt = 1; attempt <= 24; attempt++) {
    const raw = now(), load = Number(raw.split(/\s+/)[0]);
    samples.push({attempt, epoch_ms: Date.now(), raw, admitted: Number.isFinite(load) && load < 1.1});
    write(output, samples);
    if (samples.at(-1).admitted) return true;
    await delay(5000);
  }
  return false;
}
function ledgerRow(file, nonce) {
  const matches = fs.existsSync(file) ? fs.readFileSync(file, "utf8").split("\n").filter(Boolean).map(JSON.parse).filter(r => r.measurement_run_id === nonce) : [];
  invariant(matches.length <= 1, "Duplicate admitted measurement nonce");
  return matches[0] ?? null;
}
function ownedServerGroups(text, executable, corpus) {
  return text.split("\n").filter(Boolean).flatMap(line => {
    const match = line.trim().match(/^(\d+)\s+(\d+)\s+(.+)$/); if (!match) return [];
    const pid = Number(match[1]), group = Number(match[2]), args = match[3].split(/\s+/), index = args.indexOf(executable);
    const tail = args.slice(index);
    if (index < 0 || pid <= 0 || pid !== group || tail.length !== 5 || tail[1] !== corpus || tail[2] !== "--no-open" || tail[3] !== "--port" || !/^\d+$/.test(tail[4])) return [];
    return [{pid, group, command: match[3]}];
  });
}
function admittedResult(row, arm, baseline, exit) {
  invariant([0, 1].includes(exit), "Unexpected exit after stock ledger append");
  invariant(row.measurement_run_id === arm.nonce && row.commit === pins.roles[arm.role].source && row.artifact_sha256 === pins.roles[arm.role].wheel_sha256 &&
    row.corpus_fingerprint === baseline.corpus_fingerprint, "Admitted ledger identity or corpus differs");
  return {ledger_row: row, status: "admitted", refusal: null, hard_gate_failed: exit === 1};
}
async function main(options) {
  invariant(process.platform === "linux" && process.arch === "x64" && process.version === pins.runtime.node, "Runner platform or Node differs");
  for (const name of ["TMPDIR", "UV_CACHE_DIR", "CARGO_TARGET_DIR"]) invariant(process.env[name], `Missing ${name}`);
  invariant(!process.env.METABROWSER_REQUEST_LOG, "Request logging differs from stock capture");
  invariant(!process.env.GH_TOKEN && !process.env.GITHUB_TOKEN, "Timed capture must not inherit a GitHub token");
  invariant(!fs.existsSync(options.output), "Use a fresh output directory");
  fs.mkdirSync(options.output, {recursive: true});
  const source = path.join(options.support, "held"), harness = path.join(source, "explorations/performance-loop/run.py");
  const harnessResults = path.join(source, "explorations/performance-loop/results"), pendingFile = path.join(harnessResults, "pending.json"), ledger = path.join(harnessResults, "runs.jsonl");
  const corpus = path.join(options.support, "project-10"), runtime = path.join(options.support, "browser-env/bin");
  const env = {...process.env, PYTHONPATH: "", PYTHONDONTWRITEBYTECODE: "1", XDG_CACHE_HOME: path.join(options.support, "cache"),
    XDG_CONFIG_HOME: path.join(options.support, "config"), METABROWSER_STATE_DIR: path.join(options.support, "state")};
  const manifest = {schema: "cli-0170-first-row-clock-campaign/v1", shard_id: options.shard, schedule_sha256: SCHEDULE_SHA, experiment_id: experimentId, identities_sha256: identitiesSHA,
    diagnostic_only: true, host_identity: read(path.join(options.support, "evidence/host-identity.json")),
    identities: {source:frozen.roles, derived:variants.roles}, run:{id:process.env.GITHUB_RUN_ID,attempt:process.env.GITHUB_RUN_ATTEMPT,head:process.env.GITHUB_SHA}, boot_id_sha256:sha(fs.readFileSync("/proc/sys/kernel/random/boot_id")), actual_campaign_sha256:sha(fs.readFileSync(__filename)), actual_capture_sha256:sha(fs.readFileSync(path.join(__dirname,"inputs/formatter-capture.js"))),
    integrity_ok: true, status: "started", units: armRows(options.shard, schedule(options.shard)), started_epoch_ms: Date.now()};
  const browserPaths = [options.chrome, fs.realpathSync(options.chrome), '/opt/google/chrome/chrome'];
  const browserFiles = [...new Set(browserPaths)].map(file => ({file, resolved: fs.realpathSync(file)}));
  const browserStamp = () => browserFiles.map(({file}) => {
    const {ino, size, mtimeMs, ctimeMs} = fs.statSync(file);
    return {file, resolved: fs.realpathSync(file), ino, size, mtimeMs, ctimeMs};
  });
  const initialBrowserStamp = browserStamp();
  function sameBrowser() {
    try { return JSON.stringify(browserStamp()) === JSON.stringify(initialBrowserStamp); }
    catch (error) { throw new IntegrityError('Cannot recheck the owned Chrome executable', {cause: error}); }
  }
  const live = new Set(); let serverPid = null, serverNonce = null, baseline = null, cancelled = false;
  const save = () => write(path.join(options.output, "campaign.json"), manifest);
  const event = data => fs.appendFileSync(path.join(options.output, "operations.jsonl"), JSON.stringify({epoch_ms: Date.now(), ...data}) + "\n");
  async function command(executable, args, stem, timeoutMs = 300000) {
    invariant(!cancelled, "Cancelled: no further process may start");
    const stdout = fs.openSync(stem + ".stdout", "wx"), stderr = fs.openSync(stem + ".stderr", "wx");
    const child = cp.spawn(executable, args, {cwd: source, env, detached: true, stdio: ["ignore", stdout, stderr]});
    fs.closeSync(stdout); fs.closeSync(stderr); if (child.pid) live.add(child.pid);
    event({event: "command-start", executable, args, pid: child.pid ?? null, stem: path.basename(stem)});
    let timer;
    const outcome = await Promise.race([new Promise(resolve => {child.once("error", error => resolve({error: String(error)})); child.once("close", (code, signal) => resolve({code, signal}));}),
      new Promise(resolve => {timer = setTimeout(() => resolve({timeout: true}), timeoutMs);})]);
    clearTimeout(timer); const cleanup = await stopOwnedGroup(child.pid); live.delete(child.pid);
    write(stem + ".process.json", {...outcome, cleanup}); event({event: "command-end", stem: path.basename(stem), ...outcome, cleanup});
    invariant(cleanup.group_gone, "Owned command process group remains");
    return outcome;
  }
  const uv = (args, stem, timeout) => command("uv", ["--config-file", path.join(source, "uv.toml"), ...args], stem, timeout);
  const bench = (args, stem) => uv(["run", "--frozen", "python", harness, ...args], stem);
  async function stopServer(stem) {
    if (!serverPid) return;
    const cleanup = await stopOwnedGroup(serverPid); write(stem + ".server-cleanup.json", {...cleanup, nonce: serverNonce});
    invariant(cleanup.group_gone, "Owned server group remains"); serverPid = null; serverNonce = null;
  }
  async function cleanupDiscoveredServers(stem) {
    // A serve failure may occur before the stock pending receipt is written.
    // The exact private runtime path, private corpus path and dedicated PGID
    // identify only servers this isolated launcher can have started.
    const candidates = ownedServerGroups(cp.execFileSync("ps", ["-eo", "pid=,pgid=,args="], {encoding: "utf8"}), path.join(runtime, "metab"), corpus);
    const outcomes = [];
    for (const candidate of candidates) outcomes.push({...candidate, cleanup: await stopOwnedGroup(candidate.pid)});
    write(stem + ".discovered-server-cleanup.json", outcomes);
    invariant(outcomes.every(row => row.cleanup.group_gone), "Unreceipted owned server group remains");
  }
  async function install(role, stem) {
    const wheel = fs.readFileSync(path.join(options.support, `${role}.wheel-path`), "utf8").trim();
    invariant(sha(fs.readFileSync(wheel)) === pins.roles[role].wheel_sha256, "Wheel bytes changed");
    const result = await uv(["pip", "install", "--no-deps", "--compile-bytecode", "--reinstall-package", "metabrowser", "--python", path.join(runtime, "python"), wheel], stem + ".install");
    invariant(result.code === 0, "Pinned wheel installation failed");
    const checked = await uv(["pip", "check", "--python", path.join(runtime, "python")], stem + ".pip-check");
    invariant(checked.code === 0, "Installed dependency check failed");
    return wheel;
  }
  async function installPhase(phase,stem,wheel){
    const p=await command(process.execPath,[path.join(studyDir,"served-asset-v2/install-phase.cjs"),phase,path.basename(stem),options.output,path.join(options.support,"wheels.zip"),wheel,path.join(runtime,"metab"),path.join(source,"devtools/bench_serving.py")],stem+"."+phase+"-attest");
    invariant(p.code===0,"Formatter "+phase+" installation identity unavailable");
  }
  async function launch(role, stem, label) {
    const wheel = await install(role, stem);
    if(role==="A" || role==="B")await installPhase("pre",stem,wheel);
    const old = fs.existsSync(pendingFile) ? read(pendingFile).measurement_run_id : null;
    const result = await bench(["serve", "--metab", path.join(runtime, "metab"), "--artifact", wheel, "--build-ref", pins.roles[role].source,
      "--tree", corpus, "--files", String(pins.visible_files), "--exp", experimentId, "--label", label], stem + ".serve");
    if (result.code !== 0) await cleanupDiscoveredServers(stem);
    invariant(result.code === 0 && fs.existsSync(pendingFile), "Server launch or installed-wheel attestation failed");
    const pending = read(pendingFile); invariant(pending.measurement_run_id !== old && /^[a-f0-9]{32}$/.test(pending.measurement_run_id), "Server nonce is not fresh");
    serverPid = pending.server_pid; serverNonce = pending.measurement_run_id;
    invariant(pending.commit === pins.roles[role].source && pending.artifact_sha256 === pins.roles[role].wheel_sha256 &&
      pending.build_identity === `wheel:sha256:${pins.roles[role].wheel_sha256}` && pending.server_root === corpus, "Pending identity differs");
    invariant(Number.isSafeInteger(serverPid) && serverPid > 0, "Server PID is missing");
    if (baseline) invariant(pending.corpus_fingerprint_baseline === baseline.corpus_fingerprint && pending.corpus_launch_marker === baseline.corpus_launch_marker, "Corpus baseline changed before launch");
    write(stem + ".pending.json", pending); return pending;
  }
  async function fingerprint(stem) {
    const result = await bench(["fingerprint", "--timeout", "120"], stem + ".fingerprint");
    invariant(result.code === 0, "Corpus continuity cannot be re-established after completed walk");
    const pending = read(pendingFile), state = pending.corpus_state_after_run;
    invariant(pending.measurement_run_id === serverNonce && /^[a-f0-9]{64}$/.test(state?.corpus_fingerprint || ""), "Missing same-run corpus fingerprint");
    if (baseline) invariant(sameCorpus(state, baseline), "Corpus fingerprint or launch marker changed");
    else {baseline = state; write(path.join(options.output, "corpus-baseline.json"), state);}
    return state;
  }
  const interrupt = signal => {cancelled = true; manifest.integrity_ok = false; manifest.status = "interrupted"; manifest.error = signal;
    void (async () => {for (const pid of live) await stopOwnedGroup(pid); if (serverPid) await stopOwnedGroup(serverPid); save(); process.exit(signal === "SIGINT" ? 130 : 143);})();};
  process.once("SIGINT", () => interrupt("SIGINT")); process.once("SIGTERM", () => interrupt("SIGTERM")); save();
  try {
    for (const [relative, expected] of Object.entries(pins.source_runtime)) invariant(sha(fs.readFileSync(path.join(source, relative))) === expected, "Harness source differs: " + relative);
    for (const [relative, expected] of Object.entries(pins.bundle_inputs)) invariant(sha(fs.readFileSync(path.join(__dirname, relative))) === expected, "Frozen capture input differs: " + relative);
    cp.execFileSync("sha256sum", ["--check", path.join(options.support, "evidence/chrome-executable.sha256")]);
    invariant(sameBrowser(), "The Chrome executable changed before the campaign started");
    write(path.join(options.output, "browser-file-identity.json"), initialBrowserStamp);
    const warmup = path.join(options.output, "warmup");
    invariant(await quiet(warmup + ".load.json"), "Initial quiet admission failed");
    await launch("published", warmup, "statistical-warmup"); await fingerprint(warmup); await stopServer(warmup);
    for (const unit of manifest.units) {
      for (const arm of unit.arms) {
        const stem = path.join(options.output, arm.id); arm.raw_path = `${arm.id}.json`; arm.started_epoch_ms = Date.now(); save();
        try {
          if (!await quiet(stem + ".load.json")) throw new Error("quiet-admission-refused");
          const traced = true;
          delete env.METABROWSER_REQUEST_LOG;
          for(const k of ["CLOCK_CELL","CLOCK_NETLOG","CLOCK_CDP","CLOCK_SERVER_PID","CLOCK_ARM_ROLE"])delete env[k];
          delete env.METABROWSER_REQUEST_LOG;
          const pending = await launch(arm.role, stem, "formatter-cold-init-"+arm.id+"-"+arm.role); arm.nonce = pending.measurement_run_id;
          const ready = await command("bash", [path.join(__dirname, "ready.sh"), pending.measurement_origin, String(pending.server_spawned_epoch_ms), stem + ".readiness.json"], stem + ".readiness", 45000);
          if (ready.code !== 0) throw new Error("http-readiness-refused");
          invariant(sameBrowser(), "The Chrome executable changed since identity admission");
          if(traced){
            env.CLOCK_CELL="observer-only";
            delete env.CLOCK_NETLOG;
            env.CLOCK_CDP=stem+".clock.json";
            env.CLOCK_SERVER_PID=String(serverPid);env.CLOCK_ARM_ROLE="held";
          }
          arm.host_capture_started=true; save();
          const captured = await command("xvfb-run", ["-a", "-s", "-screen 0 1920x1200x24", process.execPath, path.join(__dirname, traced ? "inputs/formatter-capture.js" : "inputs/capture-browser.js"),
            "--headed", "--chrome", options.chrome, "--width", "1600", "--height", "1040", "--probe", path.join(source, "explorations/performance-loop/probe.js"),
            "--url", pending.url, "--output", stem + ".json"], stem + ".capture");
          write(stem+".clock-setup.json",{id:arm.id,nonce:arm.nonce,role:arm.role,kind:unit.kind,driver_sha256:sha(fs.readFileSync(path.join(__dirname,traced?"inputs/formatter-capture.js":"inputs/capture-browser.js"))),verbose_server:env.METABROWSER_REQUEST_LOG==="verbose",observer_cell:env.CLOCK_CELL??null,cdp_output_set:Boolean(env.CLOCK_CDP),netlog_output_set:Boolean(env.CLOCK_NETLOG)});
          arm.capture_exit = captured.code ?? null; arm.capture_outcome = captured;
          arm.sampler_cleanup=require(path.join(studyDir,"campaign-integration/sampler-cleanup.cjs")).fromFile(stem+".json.formatter-host.json");
          invariant(arm.sampler_cleanup.status==="confirmed_clean_exit","Required sampler cleanup unverified after capture");
          invariant(sameBrowser(), "The Chrome executable changed while the arm was running");
          if (captured.code !== 0 || !fs.existsSync(stem + ".json")) {
            try {
              const profilePrefix = path.join(process.env.TMPDIR, "metabrowser-chrome-");
              const remainingProfiles = fs.readdirSync(process.env.TMPDIR).filter(name => name.startsWith("metabrowser-chrome-")).sort();
              const profileProcesses = cp.execFileSync("ps", ["-eo", "pid=,pgid=,args="], {encoding: "utf8"})
                .split("\n").filter(line => line.includes(profilePrefix));
              write(stem + ".refusal-profile-audit.json", {remainingProfiles, profileProcesses});
              invariant(profileProcesses.length === 0, "Profile-aware Chrome process survived the owned group cleanup");
            } catch (error) {
              throw new IntegrityError("Could not prove isolation after capture refusal: " + String(error), {cause: error});
            }
            throw new Error("browser-capture-refused");
          }
          const raw = read(stem + ".json"); invariant(raw.measurement_run_id === arm.nonce && raw.measurement_origin === pending.measurement_origin, "Raw profile nonce/origin differs");
          arm.raw_sha256 = sha(fs.readFileSync(stem + ".json"));
          const recorded = await bench(["record", "--json-file", stem + ".json"], stem + ".record"); arm.record_exit = recorded.code ?? null;
          arm.record_stdout_path = arm.id + ".record.stdout";
          arm.record_stderr_path = arm.id + ".record.stderr";
          const row = ledgerRow(ledger, arm.nonce);
          if (!row) {
            const diagnostic = fs.readFileSync(stem + ".record.stdout", "utf8") + fs.readFileSync(stem + ".record.stderr", "utf8");
            invariant(!/external build changed|corpus changed|different pending measurement|origin does not match|attestation|identity differs/i.test(diagnostic), "Stock recorder reported identity/corpus failure");
            throw new Error("stock-record-admission-refused");
          }
          // A retained stock hard miss remains an observation, never a retry trigger.
          Object.assign(arm, admittedResult(row, arm, baseline, recorded.code));
          const state = read(pendingFile).corpus_state_after_run;
          invariant(sameCorpus(state, baseline), "Corpus state differs after stock record");
        } catch (error) {
          arm.status = "refused"; arm.refusal = String(error.stack || error);
          if (error instanceof IntegrityError) throw error;
          if(arm.host_capture_started){const exit=require(path.join(studyDir,"campaign-integration/sampler-cleanup.cjs")).fromFile(stem+".json.formatter-host.json");invariant(exit.status==="confirmed_clean_exit","Required sampler cleanup unverified on refusal");}
          // Re-establish only the stock post-walk traversal. This is not an observation retry.
          if (serverPid) await fingerprint(stem);
        } finally {
          if (!fs.existsSync(stem + ".json")) arm.raw_path = null;
          if(arm.host_capture_started)arm.sampler_cleanup=require(path.join(studyDir,"campaign-integration/sampler-cleanup.cjs")).fromFile(stem+".json.formatter-host.json");
          arm.finished_epoch_ms = Date.now(); write(stem + ".arm.json", arm); save();
          await stopServer(stem);
          if(arm.host_capture_started)invariant(arm.sampler_cleanup.status==="confirmed_clean_exit","Required sampler cleanup unverified; stop this host");
          if(arm.record_exit!==null && fs.existsSync(stem+".json.formatter-served.json")){
            const wheel=fs.readFileSync(path.join(options.support,arm.role+".wheel-path"),"utf8").trim();
            await installPhase("post",stem,wheel);
          }
        }
      }
      unit.complete = unit.arms.every(arm => arm.status === "admitted"); save();
    }
    manifest.status = manifest.units.every(u => u.complete) ? "completed" : "completed-with-refusals";
    const post = await uv(["run", "--frozen", "python", path.join(__dirname, "corpus-state.py"), harness, corpus], path.join(options.output, "corpus-after"));
    invariant(post.code === 0, "Final corpus traversal failed");
    const finalState = read(path.join(options.output, "corpus-after.stdout"));
    invariant(sameCorpus(finalState, baseline), "Final corpus state differs");
    for (const [relative, expected] of Object.entries(pins.source_runtime)) invariant(sha(fs.readFileSync(path.join(source, relative))) === expected, "Harness changed during campaign: " + relative);
  } catch (error) {manifest.status = "stopped"; manifest.integrity_ok = false; manifest.error = String(error.stack || error); process.exitCode = 1;}
  finally {
    try {await stopServer(path.join(options.output, "final"));} catch (error) {manifest.integrity_ok = false; manifest.error = String(error); process.exitCode = 1;}
    try {await cleanupDiscoveredServers(path.join(options.output, "final"));} catch (error) {manifest.integrity_ok = false; manifest.error = String(error); process.exitCode = 1;}
    fs.mkdirSync(path.join(options.output, "server-logs"), {recursive: true});
    for (const name of fs.readdirSync(harnessResults)) if (/^server-\d+\.log$/.test(name)) fs.copyFileSync(path.join(harnessResults, name), path.join(options.output, "server-logs", name));
    if (fs.existsSync(ledger)) fs.copyFileSync(ledger, path.join(options.output, "stock-ledger.jsonl"));
    manifest.finished_epoch_ms = Date.now(); save();
  }
}
if (require.main === module) main(parse(process.argv.slice(2))).catch(error => {process.stderr.write(String(error.stack || error) + "\n"); process.exitCode = 1;});
module.exports = {parse, schedule, armRows, quiet, ledgerRow, admittedResult, ownedServerGroups, sameCorpus, SCHEDULE_SHA, sha, IntegrityError};
