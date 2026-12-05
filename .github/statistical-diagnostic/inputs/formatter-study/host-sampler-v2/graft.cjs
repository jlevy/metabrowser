"use strict";
const fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict"),crypto=require("node:crypto");
const pins={"host.cjs":"b99f99b05471590fa201756aa1fe8c93f2cf4edefb775e3e001e4915592fb682","observe.cjs":"63b74b5a7c843f489368f89569811b149e639370bde9ac516a9b02593519eb27","clock-capture-browser.js":"6abc3675b29a474787b41abbbffa9ee9eb1c7b6b1bdadba47c0db0b7abd260a0","calibration.cjs":"8c8771f65c04da54a38686b0b9bb4e6d75de890f04abf8ef814f969630fb0885"};
const sha=b=>crypto.createHash("sha256").update(b).digest("hex");
function graftHost(source){
  assert.equal(sha(source),pins["host.cjs"]);
  function replace(a,b){assert.equal(source.split(a).length,2);source=source.replace(a,b);}
  replace('  const all = fs.readdirSync("/proc").filter(n => /^\\d+$/.test(n)).map(n => pidState(Number(n))).filter(Boolean);',
    '  const states = fs.readdirSync("/proc").filter(n => /^\\d+$/.test(n)).map(n => pidState(Number(n)));\n  const all=states.filter(Boolean),unreadable_state_count=states.length-all.length;');
  replace('      if(cmd.includes("--type=renderer")) role = "renderer";',
    '      if(!cmd) role="unknown-chrome-descendant";\n      else if(cmd.includes("--type=renderer")) role = "renderer";');
  replace('  return out;','  out.unreadable_state_count=unreadable_state_count;\n  return out;');
  const from='    return [{...p,threads}];';assert.equal(source.split(from).length,2);
  source=source.replace(from,'    if(pidState(p.pid)?.start_ticks!==p.start_ticks)return [];\n    return [{...p,threads,identity_verified:true}];');
  const main='if(require.main===module)main();';assert.equal(source.split(main).length,2);
  return source.replace(main,'if(require.main===module)require("./window.cjs").run({clock,cgroupDir,processRoster,sample,pidState});');
}
function graft(dir) {
  const out={};
  for(const [name,pin] of Object.entries(pins)){const b=fs.readFileSync(path.join(dir,name));assert.equal(sha(b),pin);out[name]=b.toString();}
  function replace(name,a,b){assert.equal(out[name].split(a).length,2);out[name]=out[name].replace(a,b);}
  out["host.cjs"]=graftHost(out["host.cjs"]);
  replace("observe.cjs","  let ready,stopped,readyTimer,stopTimer;",'  const finishWindow=require("./extension.cjs").attach(sampler,calibration,clock);\n  let ready,stopped,readyTimer,stopTimer;');
  replace("observe.cjs","  return {data,begin()", "  return {data,finishWindow:(options)=>finishWindow(session,options,data),begin()");
  replace("observe.cjs",'      if(!sampler.killed && sampler.exitCode===null)sampler.kill("SIGTERM");','      // The one extended sampler disconnects at its own deadline; its supervisor bounds termination.');
  replace("clock-capture-browser.js",'    let closeReceipt,stockCleanup="failed";','    try {await clockObserver?.finishWindow(options);} catch {process.stderr.write("FORMATTER_HOST_EXPORT_FAILED\\n");}\n    let closeReceipt,stockCleanup="failed";');
  return out;
}
module.exports={graft,graftHost,pins,sha};
