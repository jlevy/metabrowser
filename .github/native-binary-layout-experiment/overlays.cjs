const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const config = require("./config.json");

const sha256 = (bytes) => crypto.createHash("sha256").update(bytes).digest("hex");
function once(source, before, after) {
  assert.equal(source.split(before).length - 1, 1, `anchor count: ${before.slice(0, 90)}`);
  return source.replace(before, after);
}

// All transforms are applied in memory first. A missing pin/anchor prevents any write.
function overlays(read) {
  for (const [file, digest] of Object.entries(config.source_sha256)) {
    assert.equal(sha256(read(file)), digest, file);
  }
  const paths = {
    binary: "src/metabrowser/builtin_plugins/binary/bytes-view.js",
    probe: "apps/macos/webkit-gate/probe.js",
    runner: "apps/macos/webkit-gate/run.mjs",
  };
  let binary = read(paths.binary).toString();
  binary = once(
    binary,
    "    metrics = measureSurface(content);\n",
    `    const nextMetrics = measureSurface(content);
    if (
      nextMetrics.charsPerLine === metrics.charsPerLine &&
      nextMetrics.lineHeightPx === metrics.lineHeightPx
    ) {
      return;
    }
    metrics = nextMetrics;
`,
  );
  // N comes from the existing formatter, not from a layout read. Both arms run
  // the same builder; only B appends the declared CSS properties to its blocks.
  binary = once(
    binary,
    '`<div class="binary-bytes-block" style="contain-intrinsic-size: auto ${height}px">`',
    '`<div class="binary-bytes-block" style="contain-intrinsic-size: auto ${height}px${globalThis.__binaryLayoutArm === "B" ? `; block-size: calc(${slice.length} * 1lh); contain: size` : ""}">`',
  );

  let probe = read(paths.probe).toString();
  probe = once(
    probe,
    "    const opened = await whenDom(() => document.querySelector(view.content));\n    forceLayout();",
    "    const opened = await whenDom(() => document.querySelector(view.content));\n    const openForceStarted = now();\n    forceLayout();",
  );
  probe = once(
    probe,
    "      dom_ms: round(opened.at),",
    "      dom_ms: round(opened.at),\n      dom_to_force_ms: round(openForceStarted - opened.at),\n      force_layout_ms: round(layoutAt - openForceStarted),",
  );
  probe = once(
    probe,
    "      forceLayout();\n      const clickLayoutAt = now();",
    "      const clickForceStarted = now();\n      forceLayout();\n      const clickLayoutAt = now();",
  );
  probe = once(
    probe,
    "        dom_ms: round(changed.at - started),",
    "        dom_ms: round(changed.at - started),\n        dom_to_force_ms: round(clickForceStarted - changed.at),\n        force_layout_ms: round(clickLayoutAt - clickForceStarted),",
  );
  // This exact anchor belongs only to binary(), after every stock scroll sample.
  probe = once(
    probe,
    '        blocks: content.querySelectorAll(".binary-bytes-block").length,\n        dom_elements: document.getElementsByTagName("*").length,\n        scroll: await scrollWork(scroller(content)),',
    '        blocks: content.querySelectorAll(".binary-bytes-block").length,\n        dom_elements: document.getElementsByTagName("*").length,\n        scroll: await scrollWork(scroller(content)),\n        layout_experiment: await globalThis.__binaryLayoutPostcheck(content).catch(error => ({arm: globalThis.__binaryLayoutArm, postcheck_error: String(error)})),',
  );

  let runner = read(paths.runner).toString();
  runner = once(
    runner,
    "main().catch((error) => {\n  console.error(`webkit-gate: ${error.stack || error}`);\n  process.exitCode = 1;\n});",
    "export { chromeSample, webkitSample, writeCorpora, machineFacts, screenLocked, loadAverage, CASES };",
  );
  // Preserve a completed receipt before footprint collection or owned profile
  // deletion can fail. The scheduler still records the eventual capture error.
  runner = once(
    runner,
    "    const record = JSON.parse(evaluated.result.value);",
    "    const record = JSON.parse(evaluated.result.value);\n    retainBinaryLayoutRecord(record);",
  );
  runner = once(
    runner,
    "        record = JSON.parse(stdout.slice(0, newline));",
    "        record = JSON.parse(stdout.slice(0, newline));\n        retainBinaryLayoutRecord(record);",
  );
  runner += `\nfunction retainBinaryLayoutRecord(record) {
  const target = process.env.BINARY_LAYOUT_RECORD_PATH;
  if (!target) throw new Error("missing diagnostic receipt path");
  fs.writeFileSync(target, JSON.stringify(record) + "\\n", {flag: "wx"});
}\n`;
  return { [paths.binary]: binary, [paths.probe]: probe, [paths.runner]: runner };
}

module.exports = { config, sha256, once, overlays };

if (require.main === module) {
  assert.equal(process.env.GITHUB_ACTIONS, "true");
  assert.equal(process.env.RUNNER_ENVIRONMENT, "github-hosted");
  const [root, receipt] = process.argv.slice(2).map((p) => path.resolve(p));
  assert(root && receipt, "usage: overlays.cjs CANDIDATE_ROOT RECEIPT");
  const cp = require("node:child_process");
  assert.equal(
    cp.execFileSync("git", ["-C", root, "rev-parse", "HEAD"], { encoding: "utf8" }).trim(),
    config.base,
  );
  assert.equal(
    cp.execFileSync("git", ["-C", root, "status", "--porcelain"], { encoding: "utf8" }),
    "",
  );
  const files = overlays((file) => fs.readFileSync(path.join(root, file)));
  assert(!fs.existsSync(receipt), "refuse an existing receipt");
  for (const [file, text] of Object.entries(files)) fs.writeFileSync(path.join(root, file), text);
  fs.writeFileSync(
    receipt,
    JSON.stringify(
      {
        base: config.base,
        input: config.source_sha256,
        output: Object.fromEntries(Object.entries(files).map(([p, s]) => [p, sha256(s)])),
      },
      null,
      2,
    ) + "\n",
    { flag: "wx" },
  );
}
