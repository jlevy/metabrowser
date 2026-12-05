"use strict";
// Synthetic calibration only. No product or benchmark corpus is opened.
const fs = require("node:fs"), path = require("node:path"), os = require("node:os"), http = require("node:http"), cp = require("node:child_process"), crypto = require("node:crypto"), assert = require("node:assert/strict");
const driver = require("../prepared/capture-browser.cjs"), {FrameTrace} = require("../prepared/frame-trace-hook.cjs");
const {retainChromeOutcome, waitChromeEndpoint} = require("../capability.cjs");
const {pulse, COUNT} = require("./sequence.cjs"), {stopOwnedGroup} = require("./cleanup.cjs");
const expected = require("../provenance.json").browser;
const write = (file, data) => fs.writeFileSync(file, JSON.stringify(data, null, 2) + "\n", {flag: "wx"});
async function capture(chromePath, stem, condition) {
  assert.ok(["stock", "dephased"].includes(condition));
  assert.equal(process.platform, "linux"); assert.equal(process.version, "v24.18.0");
  assert.ok(process.env.TMPDIR && process.env.DISPLAY);
  assert.ok(!fs.existsSync(stem + ".json")); fs.mkdirSync(path.dirname(stem), {recursive: true});
  const server = http.createServer((_req, res) => {res.writeHead(200, {"content-type": "text/html"}); res.end(`<!doctype html><title>Post-move input calibration</title><body>Synthetic input calibration<script>window.calCount=0;document.addEventListener('click',e=>{if(e.isTrusted&&e.target.id==='metabrowser-performance-input-sentinel')window.calCount++;},true);</script></body>`);});
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), "mb-post-move-calibration-"));
  // Same browser flags as the frozen launcher; a separate owned process group permits bounded cleanup.
  const chrome = cp.spawn(chromePath, [`--user-data-dir=${profile}`, "--remote-debugging-port=0", "--no-first-run", "--no-default-browser-check", "--disable-background-networking", "--disable-component-update", "--disable-sync", "--window-size=1600,1040", "about:blank"], {detached: true, stdio: ["ignore", "ignore", "pipe"]});
  const outcome = retainChromeOutcome(chrome, chromePath), nonce = crypto.randomBytes(16).toString("hex");
  write(stem + ".process.json", {chrome_pid: chrome.pid ?? null, profile, owned_process_group: true});
  let session, trace, failure = null, completed = false;
  const journal = {condition};
  try {
    const endpoint = await waitChromeEndpoint(chrome, outcome); await driver.delay(500);
    const target = await driver.pageTarget(endpoint, "about:blank"); session = new driver.CdpSession(target.webSocketDebuggerUrl);
    await session.send("Page.enable"); await session.send("Runtime.enable");
    const browser = await session.send("Browser.getVersion");
    for (const key of ["product", "revision", "jsVersion"]) assert.equal(browser[key], expected[key]);
    process.env.DIAGNOSTIC_CHROME_REVISION = browser.revision;
    await session.send("Emulation.setDeviceMetricsOverride", {deviceScaleFactor: 1, width: 1600, height: 1040, mobile: false});
    trace = new FrameTrace({output: stem + ".json"}, {measurement_run_id: nonce, mode: "post-move-calibration", condition, browser});
    await trace.start(session, driver.evaluate, "metabrowser-performance-input-sentinel");
    await session.send("Page.navigate", {url: `http://127.0.0.1:${server.address().port}/?measurement_run_id=${nonce}`});
    for (let attempt = 0; attempt < 50; attempt++) {if (await driver.evaluate(session, "document.readyState==='complete'")) break; await driver.delay(100);}
    assert.ok(await driver.evaluate(session, "document.readyState==='complete'"));
    const point = await driver.installInputSentinel(session);
    // Common prelude supplies a native frame clock. It stops before all counted inputs.
    await driver.evaluate(session, `new Promise(resolve=>{const node=document.getElementById('metabrowser-performance-input-sentinel');const start=performance.now();let count=0;function step(){node.style.backgroundColor=count++%2?'rgba(0,0,0,0.001)':'rgba(255,255,255,0.001)';if(performance.now()-start<3000)requestAnimationFrame(step);else {node.dataset.pulse='a';node.style.backgroundColor='rgba(0,0,0,0.001)';resolve(count);}}requestAnimationFrame(step);})`, true);
    await driver.delay(100);
    async function mark(name) {
      const before = {monotonic_ms: performance.now(), epoch_ms: Date.now()};
      const page = await driver.evaluate(session, `({page_ms:performance.mark(${JSON.stringify("mb-calibration-" + name)}).startTime,time_origin_ms:performance.timeOrigin})`);
      return {before, page, after: {monotonic_ms: performance.now(), epoch_ms: Date.now()}};
    }
    journal.frame_calibration_end = await mark("frame-calibration-end");
    await pulse({condition, point, send: (method, params) => session.send(method, params), delay: driver.delay, journal});
    await driver.delay(100); journal.after_inputs = await mark("after-inputs");
    await trace.captureSentinelIdentity();
    const payload = await driver.evaluate(session, `(()=>{const started=performance.now();return {measurement_run_id:${JSON.stringify(nonce)},time_origin_epoch_ms:performance.timeOrigin,profile_started_at_ms:0,interaction_inputs:window.calCount,diagnostic_snapshot:{started_ms:started,finished_ms:performance.now()},synthetic_calibration:true};})()`);
    assert.equal(payload.interaction_inputs, COUNT);
    const side = await trace.finish(payload);
    assert.equal(side.status, "retained", JSON.stringify(side.invalid_reasons));
    write(stem + ".json", payload); write(stem + ".browser.json", browser);
    write(stem + ".collected.json", {status: "collected", condition, count: COUNT, diagnostic_only: true});
    completed = true;
  } catch (error) {failure = error; write(stem + ".capture-failure.json", {error: String(error.stack || error)});}
  finally {
    try {await trace?.finish(null);} catch (error) {journal.trace_finalization_error = String(error);}
    session?.close();
    write(stem + ".commands.json", journal);
    let cleanup;
    try {cleanup = await stopOwnedGroup(chrome.pid);} catch (error) {cleanup = {group_gone: false, error: String(error)};}
    server.close();
    write(stem + ".cleanup.json", {...cleanup, profile, completed_capture_retained: completed, chrome: outcome});
    if (!cleanup.group_gone && !failure) failure = new Error("Chrome group remains; completed evidence retained, stop before next capture");
  }
  if (failure) throw failure;
}
if (require.main === module) {assert.equal(process.argv.length, 5, "Usage: node capture.cjs CHROME NEW_STEM stock|dephased"); capture(...process.argv.slice(2)).catch(error => {process.stderr.write(String(error.stack || error) + "\n"); process.exitCode = 1;});}
module.exports = {capture};
