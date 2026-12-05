"use strict";
// Derive diagnostic copies only; all input hashes are pinned in inputs.json.
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const root = __dirname;
const pins = JSON.parse(fs.readFileSync(path.join(root, "inputs.json")));
const sha = bytes => crypto.createHash("sha256").update(bytes).digest("hex");
function input(name) {
  const bytes = fs.readFileSync(path.join(root, "inputs", name));
  if (sha(bytes) !== pins[name].sha256) throw new Error(`Input changed: ${name}`);
  return bytes.toString();
}
function once(source, from, to) {
  if (source.split(from).length !== 2) throw new Error(`Non-unique preparation anchor: ${from.slice(0, 90)}`);
  return source.replace(from, to);
}
function prepare() {
  let hook = input("frame-trace-hook.cjs");
  hook = once(hook, '541f4ddb73fc014fc868f09ecffc21ec10d5b3e7', '9a462dbf8d2407302185bd78c51c0beaaee5361c');
  hook = once(hook, '32575b57390ddebaa082075b5107aa966fba7f55', '86902f246ac4d6b2ca93155d17d38fd1f3d42bb6');
  hook = once(hook, 'this.browser.product !== "Chrome/158.0.8127.36" || this.browser.revision !== "@14d6f648e8cd7ad750a4044200ce94d3321be260"', 'this.browser.product !== "Chrome/158.0.8127.88" || !process.env.DIAGNOSTIC_CHROME_REVISION || this.browser.revision !== process.env.DIAGNOSTIC_CHROME_REVISION');
  hook = once(hook, 'Existing serve/record attestation remains authoritative', 'Diagnostic context only; wheel-byte and dependency attestation must be retained by launcher. Not a stock serve/record receipt');
  hook = once(hook, '    const entries = [];', `    const entries = [];
    const receipts = [];
    let receiptsSeen = 0;
    const receipt = event => {
      if (!event.isTrusted || event.target?.id !== ${JSON.stringify("metabrowser-performance-input-sentinel")}) return;
      receiptsSeen += 1;
      if (receipts.length < \${cap}) receipts.push({
        ordinal: receiptsSeen, name: event.type, timestamp_ms: event.timeStamp,
        received_ms: performance.now(), trusted: event.isTrusted,
        target_is_sentinel: true,
      });
    };
    document.addEventListener("click", receipt, true);`);
  hook = once(hook, '      observer.disconnect();', '      observer.disconnect();\n      document.removeEventListener("click", receipt, true);');
  hook = once(hook, 'entries_seen: seen, entries_dropped: seen - entries.length, entries};', 'entries_seen: seen, entries_dropped: seen - entries.length, entries,\n        receipts_seen: receiptsSeen, receipts_dropped: receiptsSeen - receipts.length, receipts};');
  hook = once(hook, 'if (page?.entries_dropped) this.errors.push("page_event_cap");', 'if (page?.entries_dropped) this.errors.push("page_event_cap");\n    if (page?.receipts_dropped) this.errors.push("receipt_cap");');

  // Apply the reviewed exp-144 attachment points to the exact exp-152 driver.
  let driver = input("capture-browser.js");
  driver = once(driver, 'const path = require("node:path");', 'const path = require("node:path");\nconst frameTrace = require("./frame-trace-hook.cjs");\nconst timing = require("../timing.cjs");');
  driver = once(driver, 'async function capture(options) {', 'async function capture(options) {\n  const diagnosticContext = frameTrace.readContext(options);');
  driver = once(driver, '  let session = null;', '  let session = null;\n  let diagnostic = null;\n  let network = null;');
  driver = once(driver, '    await session.send("Runtime.enable");', '    await session.send("Runtime.enable");\n    diagnostic = new frameTrace.FrameTrace(options, diagnosticContext);\n    await diagnostic.start(session, evaluate, INPUT_SENTINEL_ID);\n    network = await timing.start(session);');
  driver = once(driver, 'async function startTrustedInputPulse(session) {', 'async function startTrustedInputPulse(session, beforeRemove) {');
  driver = once(driver, '        await removeInputSentinel(session);', '        await beforeRemove?.();\n        await removeInputSentinel(session);');
  driver = once(driver, 'const inputPulse = await startTrustedInputPulse(session);', 'const inputPulse = await startTrustedInputPulse(session, () => diagnostic.captureSentinelIdentity());');
  driver = once(driver, '      // client quiet, then require a stable zero-in-flight window.\n      await delay(CLIENT_COMPLETION_SETTLE_MS);', '      // client quiet, then require a stable zero-in-flight window.\n      await delay(process.env.DIAGNOSTIC_REGIME === "settled" ? 5000 : CLIENT_COMPLETION_SETTLE_MS);');
  driver = once(driver, '    payload.page_exceptions = pageExceptions;\n    // Close', '    payload.page_exceptions = pageExceptions;\n    await diagnostic.finish(payload);\n    // Close');
  driver = once(driver, '  } finally {\n    session?.close();', `  } finally {
    try { await diagnostic?.finish(null); }
    catch (error) { process.stderr.write(String(error) + "\\n"); }
    try { await timing.finish(session, options, network); }
    catch (error) { process.stderr.write(String(error) + "\\n"); }
    session?.close();`);
  driver = once(driver, 'module.exports = {', 'module.exports = {\n  CdpSession, delay, devtoolsEndpoint, evaluate, installInputSentinel, launchChrome, pageTarget, removeInputSentinel,');
  let probe = input("probe.js");
  probe = once(probe, '  const perf = profiler ? profiler.snapshot() : { raw_measure: [], label_totals: [] };', '  const snapshotStarted = performance.now();\n  const perf = profiler ? profiler.snapshot() : { raw_measure: [], label_totals: [] };\n  const snapshotFinished = performance.now();');
  probe = once(probe, '    measurement_origin: location.origin,', '    measurement_origin: location.origin,\n    diagnostic_snapshot: {started_ms: snapshotStarted, finished_ms: snapshotFinished},');
  const out = path.join(root, "prepared");
  fs.mkdirSync(out, {recursive: true});
  const outputs = {"capture-browser.cjs": driver, "frame-trace-hook.cjs": hook, "probe.js": probe};
  for (const [name, source] of Object.entries(outputs)) fs.writeFileSync(path.join(out, name), source);
  fs.writeFileSync(path.join(root, "prepared.json"), JSON.stringify(Object.fromEntries(Object.entries(outputs).map(([name,source]) => [name,sha(source)])), null, 2) + "\n");
  return outputs;
}
if (require.main === module) { prepare(); process.stdout.write("Prepared pinned diagnostic copies. No browser or product launched.\n"); }
module.exports = {once, prepare};
