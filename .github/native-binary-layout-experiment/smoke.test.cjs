const assert = require("node:assert/strict");
const cp = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const ts = require("typescript");
const YAML = require("yaml");
const { config, sha256, overlays, once } = require("./overlays.cjs");
const schedule = require("./schedule.json");
const read = (file) => cp.execFileSync("git", ["show", `${config.base}:${file}`]);
const prepared = overlays(read);
const runnerPath = "apps/macos/webkit-gate/run.mjs";
const probePath = "apps/macos/webkit-gate/probe.js";
const binaryPath = "src/metabrowser/builtin_plugins/binary/bytes-view.js";

function declaredFunction(source, name) {
  const ast = ts.createSourceFile(
    "subject.js",
    source,
    ts.ScriptTarget.Latest,
    true,
    ts.ScriptKind.JS,
  );
  const fn = ast.statements.find((n) => ts.isFunctionDeclaration(n) && n.name?.text === name);
  assert(fn, `missing function ${name}`);
  return fn.getText(ast);
}

test("fixed schedule has 4 hosts, 64 independent pairs and all 128 unique slots", () => {
  assert.deepEqual(
    schedule.hosts.map((h) => h.id),
    config.hosts,
  );
  const ids = new Set();
  for (const host of schedule.hosts) {
    assert.equal(host.units.length, 16);
    for (const engine of config.engines)
      for (const name of config.cases) {
        const units = host.units.filter((u) => u.engine === engine && u.case === name);
        assert.equal(units.length, 4);
        assert.deepEqual(units.map((u) => u.pair).sort(), [1, 2, 3, 4]);
        assert.deepEqual(units.map((u) => u.arms.join("")).sort(), ["AB", "AB", "BA", "BA"]);
        for (const unit of units) {
          assert.equal(unit.host, host.id);
          for (let slot = 1; slot <= 2; slot++) {
            const id = `${unit.id}-s${slot}`;
            assert(!ids.has(id));
            ids.add(id);
          }
        }
      }
  }
  assert.equal(ids.size, 128);
});

test("source pins and unique anchors refuse drift before producing any overlays", () => {
  assert.throws(
    () =>
      overlays((file) =>
        file === binaryPath ? Buffer.concat([read(file), Buffer.from(" ")]) : read(file),
      ),
    /bytes-view/,
  );
  assert.throws(() => once("x x", "x", "y"), /anchor count/);
  assert.throws(() => once("x", "missing", "y"), /anchor count/);
  assert.deepEqual(Object.keys(prepared).sort(), [binaryPath, probePath, runnerPath].sort());
});

test("B changes only inline block size and containment; partial blocks use their real row count", () => {
  const source = prepared[binaryPath];
  const start = source.indexOf("  const blocksHtml = (bytes) => {");
  const end = source.indexOf("\n  };", start) + 5;
  assert(start >= 0 && end > start);
  const builder = source.slice(start, end);
  assert(
    !/getBoundingClientRect|getComputedStyle|offsetHeight|clientHeight|scrollHeight/.test(builder),
  );
  const make = new Function(
    "globalThis",
    "formatByteLines",
    "mb",
    "metrics",
    "accentEnabled",
    "LINES_PER_BLOCK",
    `${builder};return blocksHtml;`,
  );
  const lines = Array.from({ length: 257 }, (_, i) => `line-${i}<span>real</span>`);
  const a = make(
    { __binaryLayoutArm: "A" },
    () => ({ lines }),
    { escapeHtml: (s) => s },
    { charsPerLine: 80, lineHeightPx: 20 },
    true,
    128,
  )(new Uint8Array());
  const b = make(
    { __binaryLayoutArm: "B" },
    () => ({ lines }),
    { escapeHtml: (s) => s },
    { charsPerLine: 80, lineHeightPx: 20 },
    true,
    128,
  )(new Uint8Array());
  assert.equal(b.replace(/; block-size: calc\(\d+ \* 1lh\); contain: size/g, ""), a);
  assert.deepEqual(
    [...b.matchAll(/block-size: calc\((\d+) \* 1lh\)/g)].map((m) => Number(m[1])),
    [128, 128, 1],
  );
  assert.equal([...a.matchAll(/contain-intrinsic-size:/g)].length, 3);
});

test("actual engine drivers and stock measurement helpers are unchanged except receipt retention", () => {
  const before = read(runnerPath).toString(),
    after = prepared[runnerPath];
  for (const name of ["withChrome", "webkitSample", "writeCorpora", "footprint", "navigate"]) {
    assert.equal(declaredFunction(after, name), declaredFunction(before, name), name);
  }
  for (const name of ["chromeSample", "driverRun"]) {
    assert.equal(
      declaredFunction(after, name).replace(/^\s*retainBinaryLayoutRecord\(record\);\n/m, ""),
      declaredFunction(before, name),
      name,
    );
  }
  assert(!after.includes("main().catch("));
  assert(after.includes("export { chromeSample, webkitSample"));
});

test("probe keeps the stock frame and scroll implementation and runs semantic reads last", () => {
  const before = read(probePath).toString(),
    after = prepared[probePath];
  // Their full source lives inside the IIFE, so parse it recursively.
  const find = (source, name) => {
    let found;
    const ast = ts.createSourceFile(
      "probe.js",
      source,
      ts.ScriptTarget.Latest,
      true,
      ts.ScriptKind.JS,
    );
    const visit = (node) => {
      if (ts.isFunctionDeclaration(node) && node.name?.text === name) found = node.getText(ast);
      ts.forEachChild(node, visit);
    };
    visit(ast);
    assert(found);
    return found;
  };
  assert.equal(find(after, "scrollWork"), find(before, "scrollWork"));
  assert.equal(find(after, "openAndLoad").match(/button.click\(\)/g).length, 1);
  assert.equal((after.match(/dom_to_force_ms:/g) || []).length, 2);
  assert.equal((after.match(/force_layout_ms:/g) || []).length, 2);
  assert(
    after.includes(
      "scroll: await scrollWork(scroller(content)),\n        layout_experiment: await",
    ),
  );
});

test("all overlays and runtime files parse without launching a process or browser", () => {
  for (const [file, source] of Object.entries(prepared)) {
    cp.execFileSync(process.execPath, ["--input-type=module", "--check"], { input: source });
    assert(sha256(source).length === 64, file);
  }
  for (const name of ["campaign.mjs", "postcheck.js", "overlays.cjs"]) {
    cp.execFileSync(process.execPath, ["--check", path.join(__dirname, name)]);
  }
  const source = fs.readFileSync(path.join(__dirname, "campaign.mjs"), "utf8");
  assert.match(source, /assert.equal\(process.env.GITHUB_ACTIONS,\s*["']true["']\)/);
  assert.match(source, /assert.equal\(process.env.RUNNER_ENVIRONMENT,\s*["']github-hosted["']\)/);
  assert.match(source, /never resume or replace an observation directory/);
});

test("hosted template fixes four independent jobs, approved pins and unconditional evidence", () => {
  const workflow = YAML.parse(
    fs.readFileSync(path.join(__dirname, "workflow.template.yml"), "utf8"),
  );
  assert.deepEqual(workflow.permissions, { contents: "read" });
  assert.deepEqual(workflow.jobs.diagnostic.strategy.matrix.host, config.hosts);
  assert.equal(workflow.jobs.diagnostic.strategy["fail-fast"], false);
  assert.equal(workflow.concurrency["cancel-in-progress"], false);
  const steps = workflow.jobs.diagnostic.steps;
  for (const step of steps) {
    if (step.uses) assert.match(step.uses, /@[a-f0-9]{40}$/);
    if (step.run) cp.execFileSync("bash", ["-n"], { input: step.run });
  }
  const checkouts = steps.filter((s) => s.uses?.startsWith("actions/checkout@"));
  assert.equal(checkouts.length, 2);
  assert(checkouts.every((s) => s.with["persist-credentials"] === false));
  assert.equal(checkouts[1].with.ref, config.base);
  assert.equal(checkouts[1].with["fetch-depth"], 0);
  const upload = steps.find((s) => s.uses?.startsWith("actions/upload-artifact@"));
  assert.equal(upload.if, "always()");
  assert(upload.with.path.includes("!binary-layout-evidence/campaign/corpus/**"));
  cp.execFileSync("bash", ["-n", path.join(__dirname, "host-run.sh")]);
});

test("the retention hook writes each completed receipt once before later cleanup", () => {
  const source = declaredFunction(prepared[runnerPath], "retainBinaryLayoutRecord");
  const written = new Map();
  const retained = new Function("fs", "process", source + ";return retainBinaryLayoutRecord;")(
    {
      writeFileSync(file, contents, options) {
        assert.equal(options.flag, "wx");
        if (written.has(file)) throw new Error("EEXIST");
        written.set(file, contents);
      },
    },
    { env: { BINARY_LAYOUT_RECORD_PATH: "arm/raw.json" } },
  );
  retained({ result: { complete: true } });
  assert.throws(() => retained({ result: { replacement: true } }), /EEXIST/);
  assert.deepEqual(JSON.parse(written.get("arm/raw.json")), { result: { complete: true } });
});
