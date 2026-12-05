"use strict";
// Derive from the exact successful hosted diagnostic; never edit product sources.
const fs = require("node:fs"), path = require("node:path"), crypto = require("node:crypto");
const {once} = require("./prepare-base.cjs");
const root = __dirname;
const sha = bytes => crypto.createHash("sha256").update(bytes).digest("hex");
function prepare() {
  const provenance = JSON.parse(fs.readFileSync(path.join(root, "provenance.json")));
  for (const [name, pin] of Object.entries(provenance.copied)) {
    if (sha(fs.readFileSync(path.join(root, name))) !== pin.sha256) throw new Error(`Frozen source differs: ${name}`);
  }
  const outputs = require("./prepare-base.cjs").prepare();
  let driver = outputs["capture-browser.cjs"];
  driver = once(driver, 'const timing = require("../timing.cjs");', 'const timing = require("../timing.cjs");\nconst cadence = require("../cadence.cjs");');
  const begin = driver.indexOf("async function startTrustedInputPulse(session, beforeRemove) {");
  const end = driver.indexOf("async function waitForIndex(url, timeoutMs) {", begin);
  if (begin < 0 || end < begin) throw new Error("Pulse replacement anchors missing");
  driver = driver.slice(0, begin) + `async function startTrustedInputPulse(session, beforeRemove, output) {
  const point = await installInputSentinel(session);
  const mark = async name => {
    const before = {epoch_ms: Date.now(), monotonic_ms: performance.now()};
    const page = await evaluate(session, \`(() => ({page_ms: performance.mark(\u0024{JSON.stringify("mb-dephased-" + name)}).startTime, time_origin_ms: performance.timeOrigin}))()\`);
    return {before, page, after: {epoch_ms: Date.now(), monotonic_ms: performance.now()}};
  };
  return cadence.start({condition: process.env.DIAGNOSTIC_CADENCE,
    dispatch: () => dispatchTrustedClickAtPoint(session, point), delay, mark,
    beforeRemove, remove: () => removeInputSentinel(session), output: output + ".cadence.json"});
}

` + driver.slice(end);
  driver = once(driver, "      const response = await fetch(progressUrl);", `      const requestStarted = {epoch_ms: Date.now(), monotonic_ms: performance.now()};
      const response = await fetch(progressUrl);
      const headersReceived = {epoch_ms: Date.now(), monotonic_ms: performance.now()};`);
  driver = once(driver, '      return payload.status === "done" || payload.status === "truncated" ? payload : null;', `      return payload.status === "done" || payload.status === "truncated" ? {...payload, diagnostic_progress: {
        request_started: requestStarted, headers_received: headersReceived,
        body_parsed: {epoch_ms: Date.now(), monotonic_ms: performance.now()},
        request_id: response.headers.get("x-mb-diagnostic-request"), status: response.status,
      }} : null;`);
  driver = once(driver, "const inputPulse = await startTrustedInputPulse(session, () => diagnostic.captureSentinelIdentity());", "const inputPulse = await startTrustedInputPulse(session, () => diagnostic.captureSentinelIdentity(), options.output);");
  driver = once(driver, "    let inputPulseCount;\n    try {\n      await waitForIndex(options.url, options.timeoutMs);", "    let inputPulseCount;\n    try {\n      const completedInventory = await waitForIndex(options.url, options.timeoutMs);\n      await inputPulse.armLate(completedInventory);");
  driver = once(driver, 'await delay(process.env.DIAGNOSTIC_REGIME === "settled" ? 5000 : CLIENT_COMPLETION_SETTLE_MS);', "await delay(CLIENT_COMPLETION_SETTLE_MS);");
  driver = once(driver, "      await waitForClientQuiescence(session, options.timeoutMs);\n    } finally {\n      inputPulseCount", "      const quietState = await waitForClientQuiescence(session, options.timeoutMs);\n      await inputPulse.markQuiet(quietState);\n      await inputPulse.waitLate();\n    } finally {\n      inputPulseCount");
  outputs["capture-browser.cjs"] = driver;
  for (const [name, source] of Object.entries(outputs)) fs.writeFileSync(path.join(root, "prepared", name), source);
  fs.writeFileSync(path.join(root, "prepared.json"), JSON.stringify(Object.fromEntries(Object.entries(outputs).map(([name, source]) => [name, sha(source)])), null, 2) + "\n");
  let campaign = fs.readFileSync(path.join(root, "campaign-base.cjs"), "utf8");
  campaign = once(campaign, 'const HERE=__dirname;', 'const HERE=__dirname;\nconst corpusGuard=require("./corpus.cjs");');
  campaign = once(campaign, 'for(const regime of ["startup","settled"])', 'for(const regime of ["startup"])');
  campaign = once(campaign, 'schema:"browser-hypotheses-campaign/v1"', 'schema:"dephased-input-campaign/v1"');
  campaign = once(campaign, 'before=JSON.parse(await python("candidate",[path.join(HERE,"fingerprint.py"),corpus],"corpus-before"));', `const corpusRecipe=corpusGuard.validateRecipe(options.support);
    const generatorRoot=path.join(options.support,"candidate");
    const generatorHead=(await run("git",["-C",generatorRoot,"rev-parse","HEAD"],{log:path.join(options.output,"corpus-source-head"),timeoutMs:15000})).trim();
    assert.equal(generatorHead,corpusRecipe.source_commit);
    const generatorTree=(await run("git",["-C",generatorRoot,"rev-parse","HEAD^{tree}"],{log:path.join(options.output,"corpus-source-tree"),timeoutMs:15000})).trim();
    assert.equal(generatorTree,corpusRecipe.source_tree);
    await run("git",["-C",generatorRoot,"diff","--quiet",corpusRecipe.source_commit,"--","src","tests","docs","devtools/bench_serving.py","uv.lock","uv.toml","package-lock.json"],{log:path.join(options.output,"corpus-source-clean"),timeoutMs:15000});
    before=corpusGuard.validateBaseline(JSON.parse(await python("candidate",[path.join(HERE,"fingerprint.py"),corpus],"corpus-before")));`);
  campaign = once(campaign, 'manifest.corpus={marker,before};', 'manifest.corpus={marker,recipe:corpusRecipe,before,launch_checks:[],historical_markers_are_not_admission:true};');
  campaign = once(campaign, '      await quiet(path.join(options.output,name+"-quiet.json"));', `      await quiet(path.join(options.output,name+"-quiet.json"));
      const launchMarker=JSON.parse(await python("candidate",[path.join(HERE,"corpus-marker.py"),corpus],name+"-corpus-launch-marker"));
      corpusGuard.validateLaunchMarker(before,launchMarker);
      manifest.corpus.launch_checks.push({arm:arm.arm,epoch_ms:Date.now(),...launchMarker,baseline_fingerprint:before.fingerprint});`);
  campaign = once(campaign, 'assert.deepEqual(after,before,"Corpus changed during campaign");', 'corpusGuard.validateFinal(before,after);');
  campaign = once(campaign, 'const revision=manifest.capability.browser.revision;', `const revision=manifest.capability.browser.revision;
    assert.equal(revision, ${JSON.stringify(provenance.browser.revision)});
    assert.equal(manifest.capability.browser.jsVersion, ${JSON.stringify(provenance.browser.jsVersion)});`);
  campaign = once(campaign, 'const name=String(arm.arm).padStart(2,"0")+"-"+arm.mode+"-"+arm.condition;', 'const name=String(arm.arm).padStart(2,"0")+"-"+arm.condition+"-"+arm.cadence;');
  campaign = once(campaign, 'DIAGNOSTIC_REGIME:regime}', 'DIAGNOSTIC_REGIME:regime,DIAGNOSTIC_CADENCE:arm.cadence}');
  campaign = once(campaign, 'captureRecord.stock_fields={', `await run(process.execPath,[path.join(HERE,"analyze.cjs"),stem],{log:stem+"-dephased-analysis",timeoutMs:30000});
          captureRecord.late_population=read(stem+".dephased.json");
          captureRecord.stock_fields={`);
  campaign = once(campaign, '    manifest.status="completed-diagnostic";', '    assert.equal(manifest.corpus.launch_checks.length,SCHEDULE.length);\n    write(path.join(options.output,"comparison.json"),require("./summarize.cjs").summarize(manifest));\n    manifest.status="completed-diagnostic";');
  fs.writeFileSync(path.join(root, "campaign.cjs"), campaign);
  let smoke = fs.readFileSync(path.join(root, "smoke-campaign-base.cjs"), "utf8");
  smoke = once(smoke, '["control","candidate","candidate-a","candidate-b","candidate-b","candidate-a","candidate","control"]', '["control","candidate","candidate","control","control","candidate","candidate","control"]');
  smoke = once(smoke, 'observations.length,16', 'observations.length,8');
  smoke = once(smoke, 'frame-trace-9a462dbf8d24-aa-candidate-a', 'frame-trace-9a462dbf8d24-ab-candidate');
  smoke = smoke.replace('fixed AB/AA order and same candidate runtime', 'fixed two-block crossed version/cadence order').replace('16 sequential captures without overlap', '8 sequential captures without overlap');
  fs.writeFileSync(path.join(root, "smoke_campaign.cjs"), smoke);
  return outputs;
}
if (require.main === module) {prepare(); process.stdout.write("Prepared dephased diagnostic; no product or browser launched.\n");}
module.exports = {prepare, once};
