"use strict";
// Tiny synthetic capability capture only. No product, corpus, dependency install,
// or publication. It refuses any build other than exp-152's recorded .88 build.
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const http = require("node:http");
const crypto = require("node:crypto");
const driver = require("./prepared/capture-browser.cjs");
const {FrameTrace} = require("./prepared/frame-trace-hook.cjs");
async function main() {
  const [chromePath, output, ...rest] = process.argv.slice(2);
  if (!chromePath || !output || rest.length) throw new Error("Usage: node capability.cjs CHROME OUTPUT.json");
  if (!process.env.TMPDIR) throw new Error("Set a task-specific TMPDIR explicitly");
  if (fs.existsSync(output)) throw new Error("Use fresh evidence output");
  const nonce = crypto.randomBytes(16).toString("hex");
  const server = http.createServer((_req, res) => {
    res.writeHead(200,{"content-type":"text/html"});
    res.end(`<!doctype html><title>Native input capability</title><body>Capability fixture<script>
      window.capCount=0; window.capSlow=false;
      document.addEventListener('click',e=>{if(!e.isTrusted||e.target.id!=='metabrowser-performance-input-sentinel')return;
        window.capCount++;if(window.capSlow){const end=performance.now()+20;while(performance.now()<end){}}},true);
      </script></body>`);
  });
  await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
  const profile = fs.mkdtempSync(path.join(os.tmpdir(),"mb-endpoint-capability-"));
  const options = {headed:true,width:1600,height:1040,output};
  const chrome = driver.launchChrome(chromePath,options,profile);
  let session, trace;
  try {
    const endpoint = await driver.devtoolsEndpoint(chrome,15000);
    await driver.delay(500);
    const target = await driver.pageTarget(endpoint,"about:blank");
    session = new driver.CdpSession(target.webSocketDebuggerUrl);
    await session.send("Page.enable");
    await session.send("Runtime.enable");
    const browser = await session.send("Browser.getVersion");
    if(browser.product!=="Chrome/158.0.8127.88" || !/^@[a-f0-9]{40}$/.test(browser.revision)) throw new Error("Capability requires exp-152 Chrome build .88 and a full revision");
    process.env.DIAGNOSTIC_CHROME_REVISION = browser.revision;
    await session.send("Emulation.setDeviceMetricsOverride",{deviceScaleFactor:1,width:1600,height:1040,mobile:false});
    trace = new FrameTrace(options,{measurement_run_id:nonce,mode:"capability",browser});
    await trace.start(session,driver.evaluate,"metabrowser-performance-input-sentinel");
    await session.send("Page.navigate",{url:`http://127.0.0.1:${server.address().port}/?measurement_run_id=${nonce}`});
    for(let n=0;n<50;n++){if(await driver.evaluate(session,"document.readyState==='complete'"))break;await driver.delay(100);}
    if(!await driver.evaluate(session,"document.readyState==='complete'"))throw new Error("Fixture navigation timeout");
    const point = await driver.installInputSentinel(session);
    for(let n=0;n<12;n++) {
      if(n===6)await driver.evaluate(session,"window.capSlow=true");
      await driver.dispatchTrustedClickAtPoint(session,point);
      await driver.delay(250);
    }
    await driver.delay(100);
    await trace.captureSentinelIdentity();
    const payload = await driver.evaluate(session,`(()=>{const start=performance.now();return {measurement_run_id:${JSON.stringify(nonce)},time_origin_epoch_ms:performance.timeOrigin,profile_started_at_ms:0,interaction_inputs:window.capCount,diagnostic_snapshot:{started_ms:start,finished_ms:performance.now()},capability:true};})()`);
    if(payload.interaction_inputs!==12)throw new Error("Synthetic trusted input count differs");
    const side = await trace.finish(payload);
    fs.writeFileSync(output,JSON.stringify(payload,null,2)+"\n",{flag:"wx"});
    fs.writeFileSync(output+".browser.json",JSON.stringify(browser,null,2)+"\n",{flag:"wx"});
    if(side.status!=="retained")throw new Error(`Capability collection incomplete: ${side.invalid_reasons}`);
    process.stdout.write("Collected; run replay_receipts.py and capability-check.cjs before admitting any campaign.\n");
  } finally {
    try {await trace?.finish(null);} catch {}
    session?.close();
    chrome.kill("SIGTERM");
    await Promise.race([new Promise(resolve=>chrome.once("exit",resolve)),driver.delay(2000)]);
    if(chrome.exitCode===null && chrome.signalCode===null) {
      const stopped=new Promise(resolve=>chrome.once("exit",resolve));
      chrome.kill("SIGKILL");
      await Promise.race([stopped,driver.delay(2000)]);
    }
    server.close();
    if(chrome.exitCode!==null || chrome.signalCode!==null)fs.rmSync(profile,{recursive:true,force:true});
  }
}
main().catch(error=>{process.stderr.write(String(error.stack||error)+"\n");process.exitCode=1;});
