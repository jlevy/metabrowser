"use strict";
const fs = require("node:fs"), path = require("node:path"), os = require("node:os"), cp = require("node:child_process"), vm = require("node:vm"), assert = require("node:assert/strict");
const driver = require("./campaign.cjs"), pins = require("./pins.json"), finalizer = require("./finalize.cjs");
const {semanticVersion, captureVersions} = require("./tool-readiness.cjs");
async function main() {
  const scratch = fs.mkdtempSync(path.join(process.env.TMPDIR || os.tmpdir(), "mb-statistical-mocks-"));
  try {
    for (const name of fs.readdirSync(__dirname).filter(n => n.endsWith(".cjs"))) new vm.Script(fs.readFileSync(path.join(__dirname, name), "utf8"));
    for (const name of ["setup.sh", "ready.sh", "run-hosted.sh", "install-chrome.sh"]) assert.equal(cp.spawnSync("bash", ["-n", path.join(__dirname, name)]).status, 0);
    assert.equal(semanticVersion("uv", "uv 0.11.26\n"), "0.11.26");
    assert.equal(semanticVersion("uv", "uv 0.11.26 (x86_64-unknown-linux-gnu)\n"), "0.11.26");
    assert.equal(semanticVersion("uv", "uv 0.11.27 (x86_64-unknown-linux-gnu)"), "0.11.27");
    assert.equal(semanticVersion("uv", "uv 0.11.26-dev (x86_64-unknown-linux-gnu)"), null);
    assert.equal(semanticVersion("uv", "uv 0.11.260"), "0.11.260");
    const decorated = "uv 0.11.26 (x86_64-unknown-linux-gnu)\n";
    const versions = captureVersions(path.join(scratch, "versions.json"), tool => ({status: 0, stdout: tool === "uv" ? decorated : "v24.18.0\n", stderr: ""}));
    assert.equal(versions.status, "verified"); assert.equal(versions.checks[1].full_stdout, decorated);
    assert.equal(fs.readFileSync(path.join(scratch, "versions.json.uv.stdout"), "utf8"), decorated);
    const wrong = captureVersions(path.join(scratch, "wrong-versions.json"), tool => ({status: 0, stdout: tool === "uv" ? "uv 0.11.27 (x86_64-unknown-linux-gnu)\n" : "v24.18.0\n", stderr: ""}));
    assert.equal(wrong.status, "refused"); assert.equal(wrong.checks[1].observed, "0.11.27");
    const failed = captureVersions(path.join(scratch, "failed-versions.json"), tool => ({status: tool === "uv" ? 1 : 0, stdout: tool === "uv" ? decorated : "v24.18.0\n", stderr: "failure receipt\n"}));
    assert.equal(failed.status, "refused"); assert.equal(failed.checks[1].full_stderr, "failure receipt\n");
    const all = [], labels = [];
    for (let i = 1; i <= 8; i++) {
      const shard = `h${String(i).padStart(2, "0")}`, units = driver.schedule(shard), rows = driver.armRows(shard, units);
      assert.equal(units.filter(u => u.kind === "triplet").length, 16); assert.equal(units.filter(u => u.kind === "aa").length, 4);
      assert.equal(rows.flatMap(u => u.arms).length, 56);
      rows.forEach(u => {assert.deepEqual(u.arms.map(a => a.role), u.roles); u.arms.forEach((a, slot) => {assert.equal(a.slot, slot + 1); assert.equal(a.id, `${u.id}-s${slot + 1}`); assert.equal(a.status, "not-run"); assert.ok(a.refusal);});});
      all.push(...rows.flatMap(u => u.arms)); labels.push(...units.filter(u => u.kind === "aa").map(u => u.aa_labels.join("")));
    }
    assert.equal(all.length, 448); assert.equal(new Set(all.map(a => a.id)).size, 448);
    assert.equal(all.filter(a => a.role === "published").length, 128); assert.equal(all.filter(a => a.role === "earlier").length, 128);
    assert.equal(labels.filter(v => v === "xy").length, 16); assert.equal(labels.filter(v => v === "yx").length, 16);
    assert.throws(() => driver.schedule("h09")); assert.throws(() => driver.parse(["--shard", "h01"]));
    assert.throws(() => driver.parse(["--unknown", "x"]));
    let reads = 0, waits = 0;
    assert.ok(await driver.quiet(path.join(scratch, "quiet.json"), () => ++reads < 3 ? "1.10 0 0" : "1.09 0 0", async ms => {assert.equal(ms, 5000); waits++;}));
    assert.equal(reads, 3); assert.equal(waits, 2);
    reads = 0; waits = 0;
    assert.equal(await driver.quiet(path.join(scratch, "busy.json"), () => {reads++; return "2 0 0";}, async () => {waits++;}), false);
    assert.equal(reads, 24); assert.equal(waits, 24);
    const nonce = "a".repeat(32), arm = {nonce, role: "held"}, baseline = {corpus_fingerprint: "b".repeat(64)};
    const row = {measurement_run_id: nonce, commit: pins.roles.held.source, artifact_sha256: pins.roles.held.wheel_sha256, corpus_fingerprint: baseline.corpus_fingerprint};
    assert.equal(driver.admittedResult(row, arm, baseline, 0).hard_gate_failed, false);
    assert.equal(driver.admittedResult(row, arm, baseline, 1).hard_gate_failed, true);
    assert.equal(driver.admittedResult(row, arm, baseline, 1).status, "admitted");
    assert.ok(driver.sameCorpus({corpus_launch_marker: "m", corpus_fingerprint: "f"}, {corpus_fingerprint: "f", corpus_launch_marker: "m"}));
    assert.equal(driver.sameCorpus({corpus_launch_marker: "changed", corpus_fingerprint: "f"}, {corpus_fingerprint: "f", corpus_launch_marker: "m"}), false);
    for (const exit of [null, 2, 130]) assert.throws(() => driver.admittedResult(row, arm, baseline, exit), driver.IntegrityError);
    for (const key of ["measurement_run_id", "commit", "artifact_sha256", "corpus_fingerprint"]) assert.throws(() => driver.admittedResult({...row, [key]: "wrong"}, arm, baseline, 0), driver.IntegrityError);
    const ledger = path.join(scratch, "ledger.jsonl"); fs.writeFileSync(ledger, JSON.stringify(row) + "\n");
    assert.deepEqual(driver.ledgerRow(ledger, nonce), row); assert.equal(driver.ledgerRow(ledger, "absent"), null);
    fs.appendFileSync(ledger, JSON.stringify(row) + "\n"); assert.throws(() => driver.ledgerRow(ledger, nonce), driver.IntegrityError);
    const owned = "/owned/browser-env/bin/metab", corpus = "/owned/project-10";
    const processes = [`123 123 /owned/browser-env/bin/python ${owned} ${corpus} --no-open --port 9010`,
      `124 124 /elsewhere/metab ${corpus} --no-open --port 9010`, `125 125 ${owned} /user/repo --no-open --port 9010`,
      `126 120 ${owned} ${corpus} --no-open --port 9010`, `127 127 ${owned} ${corpus} --no-open --port 9010 extra`].join("\n");
    assert.deepEqual(driver.ownedServerGroups(processes, owned, corpus).map(p => p.pid), [123]);
    finalizer.main(scratch, "h01");
    const stubFile = path.join(scratch, "evidence/campaign/campaign.json"), stub = JSON.parse(fs.readFileSync(stubFile));
    assert.equal(stub.integrity_ok, false); assert.equal(stub.units.flatMap(u => u.arms).length, 56);
    assert.ok(stub.units.every(u => u.arms.every(a => a.status === "not-run" && a.refusal)));
    const before = fs.readFileSync(stubFile, "utf8"); finalizer.main(scratch, "h01"); assert.equal(fs.readFileSync(stubFile, "utf8"), before);
    for (const [name, expected] of Object.entries(pins.bundle_inputs)) assert.equal(driver.sha(fs.readFileSync(path.join(__dirname, name))), expected, "Frozen input differs");
    const workflow = fs.readFileSync(path.join(__dirname, "cli-0170-statistical.yml"), "utf8"), runner = fs.readFileSync(path.join(__dirname, "campaign.cjs"), "utf8");
    assert.ok(workflow.includes("fail-fast: false")); assert.ok(workflow.includes("max-parallel: 8"));
    assert.ok(!runner.includes("technicalRefusal"), "A refusal must not skip distinct scheduled arms");
    const result = {status: "passed", browser_launched: false, product_launched: false,
      checks: ["semantic pinned uv version accepts platform decoration and retains full receipts; wrong versions and failed commands refuse", "fixed8×56schedule and128triplets/32balanced same-build pairs", "original24×5s quiet admission without observation retry",
        "stock hard misses stay admitted; invalid exits/identity refuse", "fresh unique ledger nonce", "owned server cleanup excludes unrelated processes",
        "complete stopped-shard roster retained idempotently", "frozen stock capture hashes and all source syntax", "matrix cannot cancel sibling shards"]};
    fs.writeFileSync(path.join(__dirname, "smoke.json"), JSON.stringify(result, null, 2) + "\n");
    process.stdout.write("Statistical launcher mocks passed; no Chrome, product, builds or hosted job launched.\n");
  } finally {fs.rmSync(scratch, {recursive: true, force: true});}
}
main().catch(error => {process.stderr.write(String(error.stack || error) + "\n"); process.exitCode = 1;});
