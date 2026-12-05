import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {createHash} from "node:crypto";
import {execFileSync, spawn} from "node:child_process";
import {fileURLToPath} from "node:url";
import {CASE, EXPERIMENT, PAIRS, SCHEDULE, requireHosted, summarizeForeground} from "./contract.mjs";

requireHosted();
const root = process.cwd(), evidence = path.join(root,"native-foreground-evidence");
const manifest = JSON.parse(fs.readFileSync(new URL("./manifest.json",import.meta.url)));
const sha = bytes=>createHash("sha256").update(bytes).digest("hex");
const command = (name,args)=>execFileSync(name,args,{encoding:"utf8",timeout:120000}).trim();
assert.equal(path.resolve(root,".github/native-foreground/run-hosted.mjs"),fileURLToPath(import.meta.url));
assert.equal(manifest.experiment,EXPERIMENT);
assert.equal(command("git",["rev-parse","HEAD"]),process.env.GITHUB_SHA);
assert.equal(command("git",["rev-parse","HEAD^"]),manifest.base);
assert.equal(command("git",["rev-parse","HEAD^^{tree}"]),manifest.base_tree);
assert.equal(command("git",["status","--porcelain","--untracked-files=no"]),"");
const changed=command("git",["diff-tree","--no-commit-id","--name-only","-r","HEAD"]).split("\n").sort();
assert.deepEqual(changed,[...Object.keys(manifest.files),".github/native-foreground/manifest.json"].sort());
for (const [name,expected] of Object.entries({...manifest.files,...manifest.unchanged_phase_files})) {
  assert.equal(sha(fs.readFileSync(path.join(root,name))),expected,name);
}
assert.deepEqual(process.argv.slice(2),process.argv.length===3?["--verify-only"]:[]);
if (process.argv[2]==="--verify-only") {
  console.log("Frozen hosted-only foreground inputs verified.");
  process.exit(0);
}
fs.mkdirSync(evidence,{recursive:true});
const write=(name,value)=>fs.writeFileSync(path.join(evidence,name),JSON.stringify(value,null,2)+"\n");
const invocation=["apps/macos/webkit-gate/run.mjs","--pairs",String(PAIRS),"--warmup","1","--cases",CASE,"--out",path.join(evidence,"full")];
write("identity.json",{experiment:EXPERIMENT,source:manifest.base,instrumentation:process.env.GITHUB_SHA,
  manifest_sha256:sha(fs.readFileSync(new URL("./manifest.json",import.meta.url))),
  run_id:process.env.GITHUB_RUN_ID,run_attempt:process.env.GITHUB_RUN_ATTEMPT,
  runtime:command(path.join(root,".venv/bin/metab"),["--version"]),invocation,schedule:SCHEDULE,
  purpose:"Hosted native foreground mechanism diagnosis only; both release holds unchanged; Chrome unused"});
function snapshot(label) {
  const commands={};
  for (const [name,file,args] of [["os","sw_vers",[]],["xcode","xcodebuild",["-version"]],
    ["swift","swift",["--version"]],["power","pmset",["-g","custom"]],["power_source","pmset",["-g","batt"]]]) {
    try {commands[name]={output:command(file,args)};} catch(error) {commands[name]={error:String(error)};}
  }
  write(label+".json",{at:new Date().toISOString(),cpu:os.cpus()[0]?.model,cores:os.cpus().length,memory:os.totalmem(),load:os.loadavg(),commands});
}
snapshot("host-before");
const gui=JSON.parse(command("swift",["-e",[
  "import AppKit", "import Foundation",
  'let value: [String: Any] = ["lowPowerMode": ProcessInfo.processInfo.isLowPowerModeEnabled,',
  '"screens": NSScreen.screens.map { screen in ["width": screen.visibleFrame.width, "height": screen.visibleFrame.height, "scale": screen.backingScaleFactor] }]',
  "let data = try JSONSerialization.data(withJSONObject: value, options: [.sortedKeys])",
  "print(String(decoding: data, as: UTF8.self))",
].join("\n")]));
write("gui.json",gui);
assert.equal(gui.lowPowerMode,false);
assert(gui.screens.some(s=>s.width>=1200 && s.height>=842 && s.scale===1));
assert.equal(fs.statSync("/dev/console").uid,process.getuid());
command("launchctl",["print",`gui/${process.getuid()}`]);
const log=fs.openSync(path.join(evidence,"full.log"),"wx");
const child=spawn(process.execPath,invocation,{stdio:["ignore","pipe","pipe"]});
const forward=data=>{fs.writeSync(log,data);process.stdout.write(data);};
child.stdout.on("data",forward);child.stderr.on("data",forward);
let deadline=false;
const timer=setTimeout(()=>{deadline=true;child.kill("SIGTERM");},25*60*1000);
const stop=()=>child.kill("SIGTERM");
process.on("SIGTERM",stop);process.on("SIGINT",stop);
let outcome;
try {
  outcome=await new Promise(resolve=>{
    child.once("error",error=>resolve({error:String(error)}));
    child.once("close",(code,signal)=>resolve({code,signal}));
  });
} finally {
  clearTimeout(timer);process.off("SIGTERM",stop);process.off("SIGINT",stop);fs.closeSync(log);
  snapshot("host-after");
}
// Summarize all planned slots even after a stopped harness; never retry or replace a sample.
const full=path.join(evidence,"full");
let samples=[], meta={};
const errors=[];
try {meta=JSON.parse(fs.readFileSync(path.join(full,"meta.json")));} catch(error) {errors.push(String(error));}
try {
  for (const line of fs.readFileSync(path.join(full,"samples.jsonl"),"utf8").trim().split("\n").filter(Boolean)) {
    try {samples.push(JSON.parse(line));} catch(error) {errors.push("Invalid retained sample: "+String(error));}
  }
} catch(error) {errors.push(String(error));}
const summary=summarizeForeground(meta,samples);
if (deadline) errors.push("fixed 25-minute harness bound reached");
if (outcome.code!==0) errors.push("harness failed: "+JSON.stringify(outcome));
if (!meta.finished) errors.push("harness has no completion timestamp");
errors.push(...summary.errors);
write("diagnostic-verdict.json",{experiment:EXPERIMENT,status:errors.length?"incomplete_or_refused":"complete_diagnostic",
  errors,outcome,deadline,summary,scope:"Descriptive native activation A/B; no native ratio gate or CLI qualification decision"});
console.log(JSON.stringify({status:errors.length?"incomplete_or_refused":"complete_diagnostic",errors,
  complete_pairs:summary.complete_pairs,pairs_with_exposure_contrast:summary.pairs_with_exposure_contrast}));
if (errors.length) process.exitCode=1;
