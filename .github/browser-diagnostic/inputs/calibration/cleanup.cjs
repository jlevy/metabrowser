"use strict";
// Keep profiles in unique disposable scratch. Never rmSync from capture cleanup.
function groupExists(pid, kill = process.kill) {
  try {kill(-pid, 0); return true;} catch (error) {if (error.code === "ESRCH") return false; throw error;}
}
async function stopOwnedGroup(pid, {kill = process.kill, sleep = ms => new Promise(resolve => setTimeout(resolve, ms))} = {}) {
  const result = {pid, signals: [], group_gone: false, profile_policy: "Retain unique scratch profile; external job cleanup only after processes stop"};
  if (!pid) return {...result, group_gone: true};
  for (const signal of ["SIGTERM", "SIGKILL"]) {
    if (!groupExists(pid, kill)) return {...result, group_gone: true};
    try {kill(-pid, signal); result.signals.push(signal);} catch (error) {if (error.code !== "ESRCH") throw error;}
    for (let attempt = 0; attempt < 100; attempt++) {
      if (!groupExists(pid, kill)) return {...result, group_gone: true};
      await sleep(20);
    }
  }
  return {...result, group_gone: !groupExists(pid, kill)};
}
module.exports = {stopOwnedGroup, groupExists};
