"use strict";
// Separate about:blank preflight; never runs inside a product capture.
const fs = require("node:fs"), path = require("node:path"), os = require("node:os"), cp = require("node:child_process"), assert = require("node:assert/strict");
const {stopOwnedGroup} = require("./cleanup.cjs"), expected = require("./pins.json").browser;
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
async function main(chrome, output) {
  assert.ok(process.env.TMPDIR && process.env.DISPLAY); assert.ok(!fs.existsSync(output));
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), "mb-statistical-identity-"));
  const child = cp.spawn(chrome, [`--user-data-dir=${profile}`, "--remote-debugging-port=0", "--no-first-run", "--no-default-browser-check",
    "--disable-background-networking", "--disable-component-update", "--disable-sync", "--window-size=1600,1040", "about:blank"], {detached: true, stdio: ["ignore", "ignore", "pipe"]});
  const result = {profile, pid: child.pid, stderr: "", browser: null}; let socket;
  child.stderr.setEncoding("utf8"); child.stderr.on("data", chunk => {result.stderr = (result.stderr + chunk).slice(-32000);});
  child.on("error", error => {result.spawn_error = String(error);});
  try {
    let endpoint;
    for (let attempt = 0; attempt < 300; attempt++) {
      assert.equal(result.spawn_error, undefined); assert.equal(child.exitCode, null); assert.equal(child.signalCode, null);
      endpoint = result.stderr.match(/DevTools listening on (ws:\/\/[^\s]+)/)?.[1];
      if (endpoint) break; await sleep(50);
    }
    assert.ok(endpoint, "Chrome DevTools endpoint unavailable");
    socket = new WebSocket(endpoint);
    result.browser = await new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error("Browser identity request timed out")), 5000);
      socket.addEventListener("open", () => socket.send(JSON.stringify({id: 1, method: "Browser.getVersion"})), {once: true});
      socket.addEventListener("message", event => {const message = JSON.parse(event.data); if (message.id === 1) {clearTimeout(timer); message.error ? reject(new Error(JSON.stringify(message.error))) : resolve(message.result);}});
      socket.addEventListener("error", () => {clearTimeout(timer); reject(new Error("Chrome identity WebSocket failed"));}, {once: true});
    });
    for (const [key, value] of Object.entries(expected)) assert.equal(result.browser[key], value);
    result.status = "verified";
  } catch (error) {result.status = "refused"; result.error = String(error.stack || error); throw error;}
  finally {socket?.close(); result.cleanup = await stopOwnedGroup(child.pid); result.exit_code = child.exitCode; result.exit_signal = child.signalCode;
    fs.writeFileSync(output, JSON.stringify(result, null, 2) + "\n", {flag: "wx"}); assert.ok(result.cleanup.group_gone);}
}
if (require.main === module) {assert.equal(process.argv.length, 4); main(...process.argv.slice(2)).catch(error => {process.stderr.write(String(error) + "\n"); process.exitCode = 1;});}
module.exports = {main};
