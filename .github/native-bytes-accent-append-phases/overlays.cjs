const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),{createHash}=require('node:crypto');
const config=require('./config.json');
const {binaryOverlay,restoreBytes}=require('./binary-overlay.cjs');
const sha256=b=>createHash('sha256').update(b).digest('hex');
const once=(s,a,b)=>{assert.equal(s.split(a).length,2,a);return s.replace(a,()=>b);};
function overlays(read){
 for(const [file,expected] of Object.entries(config.source_sha256))assert.equal(sha256(read(file)),expected,file);
 const binary='src/metabrowser/builtin_plugins/binary/bytes-view.js',probePath='apps/macos/webkit-gate/probe.js',runnerPath='apps/macos/webkit-gate/run.mjs';
 let bytes=read(binary).toString();
 assert(bytes.includes('nextMetrics.charsPerLine === metrics.charsPerLine'),'reviewed resize guard required');
 bytes=binaryOverlay(bytes);
 let probe=read(probePath).toString();
 probe=once(probe,'    const opened = await whenDom(() => document.querySelector(view.content));\n    forceLayout();','    const opened = await whenDom(() => document.querySelector(view.content));\n    const openForceStarted = now();\n    forceLayout();');
 probe=once(probe,'      dom_ms: round(opened.at),','      dom_ms: round(opened.at),\n      diagnostic_readout: view.signature(opened.value),\n      dom_to_force_ms: round(openForceStarted - opened.at),\n      force_layout_ms: round(layoutAt - openForceStarted),');
 probe=once(probe,'      response_end_ms: openRequest ? round(openRequest.response_end) : null,','      response_end_ms: openRequest ? round(openRequest.response_end) : null,\n      response_to_dom_ms: openRequest ? round(opened.at - openRequest.response_end) : null,\n      diagnostic_clock: {document_clock: globalThis.__binaryLayoutClock.snapshot(), page_time_origin: globalThis.__binaryLayoutClock.origin, page_url: location.href, trigger_ms: 0, dom_ms: opened.at, force_start_ms: openForceStarted, layout_ms: layoutAt, frame_ms: frameAt, stock_request: openRequest},');
 probe=once(probe,'      forceLayout();\n      const clickLayoutAt = now();','      const clickForceStarted = now();\n      forceLayout();\n      const clickLayoutAt = now();');
 probe=once(probe,'        dom_ms: round(changed.at - started),','        dom_ms: round(changed.at - started),\n        diagnostic_readout: view.signature(changed.value),\n        dom_to_force_ms: round(clickForceStarted - changed.at),\n        force_layout_ms: round(clickLayoutAt - clickForceStarted),');
 probe=once(probe,'        response_ms: clickRequest ? round(clickRequest.response_end - started) : null,','        response_ms: clickRequest ? round(clickRequest.response_end - started) : null,\n        response_to_dom_ms: clickRequest ? round(changed.at - clickRequest.response_end) : null,\n        diagnostic_clock: {document_clock: globalThis.__binaryLayoutClock.snapshot(), page_time_origin: globalThis.__binaryLayoutClock.origin, page_url: location.href, trigger_ms: started, dom_ms: changed.at, force_start_ms: clickForceStarted, layout_ms: clickLayoutAt, frame_ms: clickFrameAt, stock_request: clickRequest},');
 probe=once(probe,'    const clicks = [];','    open.module_proof = globalThis.__binaryModuleProof();\n    const clicks = [];');
 probe=once(probe,'      loaded: view.loaded(opened.value),','      loaded: view.loaded(opened.value),\n      loaded_observed_after_ms: now(),');
 probe=once(probe,'      const loadedAfter = view.loaded(changed.value);','      const loadedAfter = view.loaded(changed.value);\n      const loadedObservedAfter = now();');
 probe=once(probe,'        loaded: loadedAfter,','        loaded: loadedAfter,\n        loaded_observed_after_ms: loadedObservedAfter,');
 probe=once(probe,'        blocks: content.querySelectorAll(".binary-bytes-block").length,\n        dom_elements: document.getElementsByTagName("*").length,\n        scroll: await scrollWork(scroller(content)),','        blocks: content.querySelectorAll(".binary-bytes-block").length,\n        dom_elements: document.getElementsByTagName("*").length,\n        layout_scroll_start: globalThis.__binaryLayoutClock.snapshot(),\n        scroll: await scrollWork(scroller(content)),\n        layout_scroll_end: globalThis.__binaryLayoutClock.snapshot(),\n        block_count_diagnostic: await globalThis.__binaryCountPostcheck(content, scroller(content)).catch(error => ({error:String(error)})),');
 probe=once(probe,'        block_count_diagnostic: await globalThis.__binaryCountPostcheck(content, scroller(content)).catch(error => ({error:String(error)})),','        append_phase_diagnostic: globalThis.__binaryAppendPhases.finish(),\n        block_count_diagnostic: await globalThis.__binaryCountPostcheck(content, scroller(content)).catch(error => ({error:String(error)})),');
 let runner=read(runnerPath).toString();
 runner=once(runner,'import { fileURLToPath } from "node:url";','import { fileURLToPath, pathToFileURL } from "node:url";');
 runner=once(runner,'const run = promisify(execFile);','const { withOwnedChrome } = await import(pathToFileURL(path.join(process.env.GITHUB_WORKSPACE,".github/native-bytes-accent-append-phases/chrome-capture.mjs")).href);\nconst run = promisify(execFile);');
 const chromeStart=runner.indexOf('async function withChrome(scratch, cleanup, use) {'),chromeEnd=runner.indexOf('/**\n * Navigates',chromeStart);
 assert(chromeStart>0&&chromeEnd>chromeStart);
 runner=runner.slice(0,chromeStart)+'async function withChrome(scratch, cleanup, use) {\n  return withOwnedChrome({scratch,cleanup,executable:CHROME,flags:CHROME_FLAGS,width:WIDTH,height:HEIGHT,Connection,use});\n}\n\n'+runner.slice(chromeEnd);
 runner=once(runner,'function chromeSample(url, script, scratch, cleanup) {\n  return withChrome(scratch, cleanup, async (connection, page) => {','function chromeSample(url, script, scratch, cleanup) {\n  return withChrome(scratch, cleanup, async (connection, page, chromeProof) => {');
 runner=once(runner,'main().catch((error) => {\n  console.error(`webkit-gate: ${error.stack || error}`);\n  process.exitCode = 1;\n});','export { chromeSample, webkitSample, writeCorpora, machineFacts, screenLocked, loadAverage, CASES };');
 runner=once(runner,'  const chrome = (await run(CHROME, ["--version"])).stdout.trim();','  const chrome = "immutable snapshot: validated outside timed capture";');
 runner=once(runner,'        record = JSON.parse(stdout.slice(0, newline));','        record = JSON.parse(stdout.slice(0, newline));\n        fs.writeFileSync(process.env.BINARY_COUNT_RECORD_PATH, JSON.stringify(record)+"\\n", {flag:"wx"});');
 runner=once(runner,'    const record = JSON.parse(evaluated.result.value);','    const record = JSON.parse(evaluated.result.value);\n    record.chrome_process = chromeProof;\n    fs.writeFileSync(process.env.BINARY_COUNT_RECORD_PATH, JSON.stringify(record)+"\\n", {flag:"wx"});');
 runner=once(runner,'    record.engine = { name: "Chrome", product: version.product, revision: version.revision };','    record.engine = { name: "Chrome", product: version.product, revision: version.revision, jsVersion: version.jsVersion };\n    fs.writeFileSync(process.env.BINARY_COUNT_RECORD_PATH, JSON.stringify(record)+"\\n");');
 // The reviewed common AppKit observer is identical except for its experiment identifier.
 // Exact source input is pinned; this replacement is checked by the static diff test.
 return {[binary]:bytes,[probePath]:probe,[runnerPath]:runner,
 'apps/macos/webkit-gate/driver/WebKitDriver.swift':fs.readFileSync(path.join(__dirname,'WebKitDriver.swift'),'utf8'),
 'apps/macos/webkit-gate/driver/ForegroundExperiment.swift':fs.readFileSync(path.join(__dirname,'ForegroundExperiment.swift'),'utf8')};
}
module.exports={overlays,sha256,config,restoreBytes};
if(require.main===module){
 assert.equal(process.env.GITHUB_ACTIONS,'true');assert.equal(process.env.RUNNER_ENVIRONMENT,'github-hosted');
 const [root,receipt]=process.argv.slice(2);assert(root&&receipt);assert(!fs.existsSync(receipt));
 const outputs=overlays(p=>fs.readFileSync(path.join(root,p)));
 for(const [file,text]of Object.entries(outputs))fs.writeFileSync(path.join(root,file),text);
 fs.writeFileSync(receipt,JSON.stringify({base:config.base,input:config.source_sha256,output:Object.fromEntries(Object.entries(outputs).map(([p,s])=>[p,sha256(s)]))},null,2)+'\n',{flag:'wx'});
}
