import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import { createHash } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { setTimeout as sleep } from "node:timers/promises";
import { promisify } from "node:util";

const execute = promisify(execFile);
export const stockSha = "73c4bca44ebed680213a573e28ebfd466afc7c2349cdc7e4c8abf99672df25f9";
const anchor = "  const servers = { metab: metab.origin, static: files.origin, treemap: treemap?.origin ?? null };\n";
export const boundaryCall = [
  "  const { awaitQuietBoundary } = await import(path.join(process.env.GITHUB_WORKSPACE, '.github/native-final/quiet-boundary.mjs'));",
  "  await awaitQuietBoundary({ treemap, pid: process.pid });",
  "",
].join("\n");
export const sha256 = bytes => createHash("sha256").update(bytes).digest("hex");

export function createFullRunner(source) {
  assert.equal(sha256(source), stockSha, "Pinned stock harness changed");
  assert.equal(source.split(anchor).length, 2);
  return source.replace(anchor, anchor + boundaryCall);
}

export function processRows(stdout) {
  const parsed = [];
  for (const line of stdout.trim().split("\n")) {
    // ucomm is the kernel command name; command-line arguments are never requested.
    const m = line.trim().match(/^(\d+)\s+(\d+)\s+([\d.]+)\s+(\d+)\s+(.+)$/);
    if (!m) continue;
    const name = path.basename(m[5]).toLowerCase();
    const family = name.includes("chrome") ? "chrome" : name.includes("webkit") ? "webkit" :
      name.includes("swift") || name.includes("clang") ? "compiler" :
      name.startsWith("mdworker") || ["mds","mds_stores"].includes(name) ? "metadata" :
      ["node","python","python3","metab","windowserver","kernel_task","corespotlightd"].includes(name) ? name : "other";
    parsed.push({pid:Number(m[1]), ppid:Number(m[2]), cpu_percent:Number(m[3]), rss_kib:Number(m[4]), family});
  }
  assert(parsed.length, "No parseable process rows");
  return parsed.sort((a,b) => b.cpu_percent-a.cpu_percent || b.rss_kib-a.rss_kib || a.pid-b.pid).slice(0,8);
}

async function boundaryProcesses() {
  try {
    const {stdout} = await execute("/bin/ps", ["-ax","-o","pid=,ppid=,pcpu=,rss=,ucomm="],
      {timeout:1500, killSignal:"SIGKILL",maxBuffer:1024*1024,env:{PATH:"/usr/bin:/bin",LC_ALL:"C"}});
    return {top:processRows(stdout)};
  } catch {
    return {unavailable:true};
  }
}

// Cumulative ticks are retained so readers can difference adjacent cadence samples.
// Free memory is not a memory-pressure or swap measurement.
export function cpuSnapshot() {
  const cpu_ticks_ms = {user:0,nice:0,sys:0,idle:0,irq:0};
  for (const cpu of os.cpus()) for (const key of Object.keys(cpu_ticks_ms)) cpu_ticks_ms[key] += cpu.times[key];
  return {cpu_ticks_ms,free_memory_bytes:os.freemem()};
}

// Same load[0] threshold, streak, 10-second period and 97 observations as admit-load.mjs.
// During the setup wait only, sample named process families on the existing cadence.
// No process snapshot is started after the first quiet sample of a quiet streak.
export async function admit({maximum, load, write, wait, processes, now}) {
  let streak = 0;
  for (let sample=0; sample<97; sample++) {
    const at = now(), values = load();
    assert(Number.isFinite(values[0]) && values[0]>=0);
    streak = values[0] <= maximum ? streak+1 : 0;
    const inspect = sample===0 || streak===0;
    const row = {sample, at, load:values, maximum, streak, accepted:streak===7};
    // Start the period immediately. A bounded process read runs within it, before warm-ups.
    const pause = sample<96 && streak<7 ? wait(10000) : null;
    if (inspect) row.processes = await processes();
    write(row);
    if (streak===7) return;
    if (pause) await pause;
  }
  throw Error("Full gate never reached the common post-setup quiet admission");
}

// Preserve the stock full-harness budget for all non-admission work. Only one
// bounded post-setup wait can pause that clock; malformed transitions fail closed.
export function gateClock(limit, expire, hooks = {}) {
  const now = hooks.now ?? (() => performance.now());
  const schedule = hooks.schedule ?? setTimeout;
  const cancel = hooks.cancel ?? clearTimeout;
  const started = now();
  let timer = schedule(expire, limit);
  let state = "running", remaining;
  function arm(ms) {cancel(timer); timer = schedule(expire, ms);}
  return {
    notice(tag) {
      if (tag === "quiet-boundary-begin" && state === "running") {
        remaining = limit - (now() - started);
        if (remaining <= 0) return expire();
        state = "waiting";
        arm(17 * 60_000);
      } else if (tag === "quiet-boundary-end" && state === "waiting") {
        state = "resumed";
        arm(remaining);
      } else {
        expire();
      }
    },
    resumed: () => state === "resumed",
    stop: () => cancel(timer),
  };
}

export async function awaitQuietBoundary({treemap,pid}) {
  const env=process.env;
  assert.equal(process.platform,"darwin");
  assert.equal(env.GITHUB_ACTIONS,"true"); assert.equal(env.RUNNER_ENVIRONMENT,"github-hosted");
  assert.equal(env.RUNNER_OS,"macOS"); assert.equal(env.CI,"true");
  assert.equal(env.NATIVE_TREE_DIR,process.cwd());
  assert.equal(treemap?.index_status,"done");
  const evidence=path.join(env.NATIVE_FINAL,"evidence");
  const journal=path.join(evidence,"full-quiet-boundary.jsonl");
  const fd=fs.openSync(journal,"wx");
  try {
    const write=row=>fs.writeSync(fd,JSON.stringify(row)+"\n");
    write({event:"full_setup_ready",at:new Date().toISOString(),pid,index_ms:treemap.index_ms,index_status:treemap.index_status});
    assert.equal(typeof process.send,"function");
    process.send("quiet-boundary-begin");
    await admit({maximum:os.cpus().length,load:os.loadavg,write,wait:sleep,processes:boundaryProcesses,now:()=>new Date().toISOString()});
    process.send("quiet-boundary-end");
  } finally {fs.closeSync(fd);}
}
