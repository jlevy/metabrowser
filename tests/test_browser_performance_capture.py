"""CLI contract for the dependency-free Chrome performance driver."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from tests.golden_harness import run_session
from tests.process_group import run_in_own_group
from tests.required_tools import require_node

ROOT = Path(__file__).resolve().parents[1]
CAPTURE = ROOT / "explorations" / "performance-loop" / "capture-browser.js"
PROBE = ROOT / "explorations" / "performance-loop" / "probe.js"
RUNNER = ROOT / "explorations" / "performance-loop" / "run.py"
PROBE_CONTRACT = ROOT / "tests" / "dom" / "performance-probe-contract-behavior.js"


def test_capture_browser_teardown_races_and_failures() -> None:
    """Drive the real capture/finally with deterministic child, filesystem and clock edges."""
    script = r"""
const assert = require("node:assert/strict");
const {EventEmitter} = require("node:events");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const source = fs.readFileSync(process.argv[1], "utf8");

async function run({exit = "signal", failures = [], measurementError, closeError,
                    signalError, scenario = ""} = {}) {
  const events = [], sleeps = [], timers = new Set();
  const profile = path.join("owned", "metabrowser-chrome-test");
  const output = path.join("evidence", "profile.json");
  const chrome = new EventEmitter();
  chrome.exitCode = exit === "already-code" ? 0 : null;
  chrome.signalCode = exit === "already-signal" ? "SIGTERM" : null;
  chrome.stderr = {destroy() {events.push("stderr closed");}};
  chrome.unref = () => events.push("child unreferenced");
  chrome.kill = signal => {
    events.push(signal);
    if (signalError) {
      if (exit === "error-event") chrome.emit("error", signalError);
      else throw signalError;
      return false;
    }
    if (exit === "never" || (exit === "kill" && signal === "SIGTERM")) return true;
    const finish = () => {
      chrome.exitCode = exit === "numeric" ? 0 : null;
      chrome.signalCode = exit === "numeric" ? null : signal;
      chrome.emit("exit", chrome.exitCode, chrome.signalCode);
    };
    // Both the immediate edge and the usual asynchronous event must be safe.
    if (exit === "sync") finish(); else queueMicrotask(finish);
    return true;
  };
  const stored = new Map();
  const remove = directory => {
    assert.equal(directory, profile, "cleanup escaped its own mkdtemp directory");
    assert(chrome.exitCode !== null || chrome.signalCode !== null,
           "profile removal began before known browser exit");
    events.push("remove");
    const code = failures.shift();
    if (code) throw Object.assign(new Error(`${code}: owned profile`), {code});
  };
  const fakeFs = {
    existsSync: () => true,
    mkdtempSync: () => profile,
    mkdirSync() {},
    readFileSync: () => "probe",
    writeFileSync(file, value) {stored.set(file, value); events.push("profile written");},
    rmSync: remove,
    promises: {rm: async directory => remove(directory)},
  };
  const context = vm.createContext({
    module: {exports: {}}, WebSocket: function() {}, console,
    process: {stdout: {write() {}}}, measurementError, closeError,
    require: name => name === "node:fs" ? fakeFs : name === "node:child_process" ? {
      spawn(_executable, args, options) {
        assert(args.includes(`--user-data-dir=${profile}`));
        assert.equal(options.detached, undefined);
        return chrome;
      },
    } : require(name),
    setTimeout(callback, ms) {
      sleeps.push(ms);
      const timer = setTimeout(() => {timers.delete(timer); callback();}, 0);
      timers.add(timer);
      return timer;
    },
    clearTimeout(timer) {timers.delete(timer); clearTimeout(timer);},
  });
  vm.runInContext(source, context);
  // Stub the browser boundary, leaving capture's output and teardown paths intact.
  vm.runInContext(`
    devtoolsEndpoint = async () => "ws://test";
    pageTarget = async () => ({webSocketDebuggerUrl: "ws://test"});
    activateHeadedChrome = () => {};
    CdpSession = class {
      on() {}
      async send() {return {usedSize: 1024 * 1024};}
      close() {if (closeError) throw closeError;}
    };
    waitFor = async () => true;
    waitForIndex = async () => {if (measurementError) throw measurementError;};
    waitForClientQuiescence = async () => {};
    startTrustedInputPulse = async () => ({stop: async () => 1});
    evaluate = async () => JSON.stringify({fetches_in_flight: 0, interaction_inputs: 1});
    runFileViewScenario = async () => ({scenario: "file-views"});
  `, context);
  let result, error;
  try {
    result = await context.module.exports.capture({chrome: "chrome", probe: "probe",
      output, scenario, url: "http://127.0.0.1/view/", width: 1600, height: 900});
  } catch (caught) {error = caught;}
  assert.equal(timers.size, 0, "shutdown left a timeout keeping the driver alive");
  assert.equal(chrome.listenerCount("exit"), 0, "shutdown left a stale exit waiter");
  assert.equal(chrome.listenerCount("error"), 0);
  assert(events.includes("stderr closed"));
  assert.equal(events.includes("child unreferenced"),
    chrome.exitCode === null && chrome.signalCode === null);
  return {events, sleeps, stored, output, result, error};
}

async function main() {
  for (const exit of ["numeric", "signal", "sync", "already-code", "already-signal", "kill"]) {
    const runResult = await run({exit, failures: ["ENOTEMPTY", "EBUSY"]});
    assert.equal(runResult.error, undefined, exit);
    assert.equal(JSON.parse(runResult.stored.get(runResult.output)).js_heap_after_gc_mb, 1);
    assert.equal(runResult.result.interaction_inputs, 1);
    assert(runResult.events.indexOf("profile written") < runResult.events.indexOf("remove"));
    assert.deepEqual(runResult.events.filter(value => value.startsWith("SIG")),
      exit.startsWith("already") ? [] : exit === "kill" ? ["SIGTERM", "SIGKILL"] : ["SIGTERM"]);
    assert.equal(runResult.events.filter(value => value === "remove").length, 3);
    const retries = runResult.sleeps.slice(-2);
    assert(retries[0] > 0 && retries[1] > retries[0], "deletion retry needs backoff");
  }
  const scenario = await run({scenario: "file-views"});
  assert.equal(scenario.error, undefined);
  assert.equal(scenario.result.scenario, "file-views");

  const measurementError = new Error("measurement refused");
  const measured = await run({measurementError});
  assert.equal(measured.error, measurementError, "successful cleanup replaced the capture error");
  const both = await run({measurementError, failures: Array(20).fill("ENOTEMPTY")});
  assert.equal(both.error.errors[0], measurementError);
  assert.match(both.error.message, /measurement refused/);
  assert.match(both.error.message, /ENOTEMPTY/);
  const attempts = both.events.filter(value => value === "remove").length;
  assert(attempts > 1 && attempts < 20, "persistent deletion failure must stop retrying");
  assert.equal(both.stored.size, 0);

  const saved = await run({failures: Array(20).fill("ENOTEMPTY")});
  assert.match(saved.error.message, /ENOTEMPTY/);
  assert(saved.stored.has(saved.output), "teardown erased the measured evidence");
  const permanent = await run({failures: ["EIO"]});
  assert.match(permanent.error.message, /EIO/);
  assert.equal(permanent.events.filter(value => value === "remove").length, 1);

  const closeError = new Error("CDP close failed");
  const closing = await run({measurementError, closeError, failures: ["EIO"]});
  assert.equal(closing.error.errors.length, 3);
  assert.equal(closing.error.errors[0], measurementError);
  assert.equal(closing.error.errors[1], closeError);
  assert.match(closing.error.errors[2].message, /EIO/);
  assert.match(closing.error.message, /CDP close failed/);
  assert.match(closing.error.message, /EIO/);
  assert(closing.events.includes("SIGTERM"), "CDP close failure skipped browser cleanup");

  const signalError = new Error("signal permission denied");
  for (const exit of ["error-event", "error-throw"]) {
    const signalling = await run({exit, signalError});
    assert.equal(signalling.error.errors[0], signalError);
    assert(!signalling.events.includes("remove"));
  }
  const unknown = await run({exit: "never"});
  assert.match(unknown.error.message, /Chrome.*exit/);
  assert.deepEqual(unknown.events.filter(value => value.startsWith("SIG")), ["SIGTERM", "SIGKILL"]);
  assert(!unknown.events.includes("remove"), "unconfirmed exit must retain the profile");
  process.stdout.write("teardown races and failures passed\n");
}
// A missed exit event used to leave the production finally awaiting forever.
const bound = setTimeout(() => {throw new Error("capture teardown did not finish");}, 2000);
main().then(() => clearTimeout(bound), error => {clearTimeout(bound); throw error;});
"""
    result = subprocess.run(
        [require_node(), "-e", script, str(CAPTURE)],
        capture_output=True,
        check=False,
        text=True,
        timeout=5,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "teardown races and failures passed\n"


def test_capture_browser_unconfirmed_exit_releases_real_child() -> None:
    """The failed driver exits with its child alive; the owned test group cleans it up."""
    script = r"""
const assert = require("node:assert/strict");
const {spawn} = require("node:child_process");
const {once} = require("node:events");
const driver = String.raw`
const assert = require("node:assert/strict");
const {spawn} = require("node:child_process");
const {once} = require("node:events");
const fs = require("node:fs");
const vm = require("node:vm");
const context = vm.createContext({
  module: {exports: {}}, require, process, clearTimeout,
  setTimeout: callback => setTimeout(callback, 10),
});
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), context);
async function main() {
  // A short-lived real process, with no inherited output pipes or detached group.
  // The outer test's owned group stops it on success, failure, timeout or interrupt.
  const child = spawn(process.execPath, ["-e", "setTimeout(() => {}, 10000)"], {
    stdio: ["ignore", "ignore", "pipe"],
  });
  await once(child, "spawn");
  const signals = [];
  child.kill = signal => {
    signals.push(signal);
    if (process.argv[2] === "signal-error") throw new Error("signal permission denied");
    return true;
  };
  await assert.rejects(context.stopChrome(child),
    process.argv[2] === "signal-error" ? /signal permission denied/ : /retaining its profile/);
  assert.deepEqual(signals,
    process.argv[2] === "signal-error" ? ["SIGTERM"] : ["SIGTERM", "SIGKILL"]);
  assert.equal(child.exitCode, null);
  assert.equal(child.signalCode, null);
  assert(child.stderr.destroyed);
  assert(!process.getActiveResourcesInfo().includes("ProcessWrap"),
    "unconfirmed Chrome exit kept a referenced child process handle");
  process.stdout.write(JSON.stringify({pid: child.pid}) + "\n");
  // Match the capture CLI: report failure without forcing process.exit().
  process.exitCode = 1;
}
main();
`;
async function main() {
  for (const mode of ["timeout", "signal-error"]) {
    const child = spawn(process.execPath, ["-e", driver, process.argv[1], mode], {
      stdio: ["ignore", "pipe", "pipe"],
    });
    let stdout = "", stderr = "";
    child.stdout.on("data", chunk => {stdout += chunk;});
    child.stderr.on("data", chunk => {stderr += chunk;});
    const [code, signal] = await once(child, "close");
    assert.equal(stderr, "");
    assert.equal(code, 1);
    assert.equal(signal, null);
    const receipt = JSON.parse(stdout);
    assert(Number.isSafeInteger(receipt.pid) && receipt.pid > 0);
    // Observe natural driver exit while its exact helper is still alive. This
    // tests liveness rather than requiring shutdown within a wall-time margin.
    process.kill(receipt.pid, 0);
  }
  process.stdout.write("unconfirmed real children released\n");
}
main();
"""
    result = run_in_own_group(
        [require_node(), "-e", script, str(CAPTURE)], timeout_s=5, env=os.environ
    )
    assert not result.timed_out, result.stderr
    assert result.returncode == 0, result.stderr
    assert result.stdout == "unconfirmed real children released\n"


def test_capture_browser_argument_contract() -> None:
    node = require_node()
    script = f"""
const capture = require({json.dumps(str(CAPTURE))});
const parsed = capture.parseArgs([
  "--url", "http://127.0.0.1:8411/view/",
  "--probe", "probe.js",
  "--output", "profile.json",
  "--headed",
  "--startup-span", "startup:agentsOverview",
  "--width", "1600",
  "--height", "900"
]);
process.stdout.write(JSON.stringify(parsed));
"""

    result = subprocess.run(
        [node, "-e", script],
        capture_output=True,
        check=False,
        text=True,
        timeout=10,
    )

    assert result.returncode == 0, result.stderr
    parsed = json.loads(result.stdout)
    assert parsed["headed"] is True
    assert parsed["startupSpan"] == "startup:agentsOverview"
    assert parsed["width"] == 1600
    assert parsed["height"] == 900
    assert parsed["url"] == "http://127.0.0.1:8411/view/"


def test_capture_browser_accepts_the_git_revision_scenario() -> None:
    node = require_node()
    script = f"""
const capture = require({json.dumps(str(CAPTURE))});
const parsed = capture.parseArgs([
  "--url", "http://127.0.0.1:8411/view/",
  "--probe", "probe.js",
  "--output", "profile.json",
  "--scenario", "git-revisions"
]);
process.stdout.write(JSON.stringify(parsed));
"""

    result = subprocess.run(
        [node, "-e", script],
        capture_output=True,
        check=False,
        text=True,
        timeout=10,
    )

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["scenario"] == "git-revisions"


def test_capture_browser_accepts_the_file_view_scenario() -> None:
    node = require_node()
    script = f"""
const capture = require({json.dumps(str(CAPTURE))});
const parsed = capture.parseArgs([
  "--url", "http://127.0.0.1:8411/view/",
  "--probe", "probe.js",
  "--output", "profile.json",
  "--scenario", "file-views"
]);
process.stdout.write(JSON.stringify(parsed));
"""

    result = subprocess.run(
        [node, "-e", script],
        capture_output=True,
        check=False,
        text=True,
        timeout=10,
    )

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["scenario"] == "file-views"


def test_capture_browser_accepts_the_git_history_depth_scenario() -> None:
    node = require_node()
    script = f"""
const capture = require({json.dumps(str(CAPTURE))});
const parsed = capture.parseArgs([
  "--url", "http://127.0.0.1:8411/view/",
  "--probe", "probe.js",
  "--output", "profile.json",
  "--scenario", "git-history-depth",
  "--history-rows", "10000"
]);
process.stdout.write(JSON.stringify(parsed));
"""

    result = subprocess.run(
        [node, "-e", script],
        capture_output=True,
        check=False,
        text=True,
        timeout=10,
    )

    assert result.returncode == 0, result.stderr
    parsed = json.loads(result.stdout)
    assert parsed["scenario"] == "git-history-depth"
    assert parsed["historyRows"] == 10_000


def test_capture_browser_requires_rows_for_the_git_history_depth_scenario() -> None:
    node = require_node()
    script = f"""
const capture = require({json.dumps(str(CAPTURE))});
try {{
  capture.parseArgs([
    "--url", "http://127.0.0.1:8411/view/",
    "--probe", "probe.js",
    "--output", "profile.json",
    "--scenario", "git-history-depth"
  ]);
}} catch (error) {{
  process.stdout.write(String(error.message));
}}
"""

    result = subprocess.run(
        [node, "-e", script],
        capture_output=True,
        check=False,
        text=True,
        timeout=10,
    )

    assert result.returncode == 0, result.stderr
    assert "--history-rows is required" in result.stdout


def test_capture_browser_accepts_the_git_history_rebase_scenario() -> None:
    node = require_node()
    script = f"""
const capture = require({json.dumps(str(CAPTURE))});
const parsed = capture.parseArgs([
  "--url", "http://127.0.0.1:8411/view/",
  "--probe", "probe.js",
  "--output", "profile.json",
  "--scenario", "git-history-rebase"
]);
process.stdout.write(JSON.stringify(parsed));
"""

    result = subprocess.run(
        [node, "-e", script],
        capture_output=True,
        check=False,
        text=True,
        timeout=10,
    )

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["scenario"] == "git-history-rebase"


def test_capture_browser_rejects_an_unknown_scenario() -> None:
    node = require_node()
    script = f"""
const capture = require({json.dumps(str(CAPTURE))});
try {{
  capture.parseArgs([
    "--url", "http://127.0.0.1:8411/view/",
    "--probe", "probe.js",
    "--output", "profile.json",
    "--scenario", "unknown"
  ]);
}} catch (error) {{
  process.stdout.write(String(error.message));
}}
"""

    result = subprocess.run(
        [node, "-e", script],
        capture_output=True,
        check=False,
        text=True,
        timeout=10,
    )

    assert result.returncode == 0, result.stderr
    assert "unknown scenario" in result.stdout


def test_git_revision_scenario_uses_trusted_clicks_and_paint_boundaries() -> None:
    source = CAPTURE.read_text(encoding="utf-8")

    assert "async function runGitFilesRoundTrip" in source
    assert "async function runGitRevisionScenario" in source
    assert "dispatchTrustedClickForSelector" in source
    assert "startGitBlankFrameMonitor" in source
    assert "awaitNextPaint" in source
    assert "assertGitTransitionHealth" in source
    assert 'schema: "git-revision-navigation/v1"' in source
    assert '"gitRevision:selectionFeedback"' in source
    assert '"gitRevision:selectToReady"' in source
    assert 'document.querySelectorAll(".git-commit-diff .diff-root")' in source
    assert "git_files_roundtrip" in source

    capture_flow = source.split("async function capture", 1)[1]
    assert capture_flow.index("runGitFilesRoundTrip") < capture_flow.index("waitForIndex")
    post_preflight = capture_flow.split("gitFilesRoundTrip = await runGitFilesRoundTrip", 1)[1]
    assert post_preflight.index("const preflightTimeOrigin") < post_preflight.index(
        'session.send("Page.navigate"'
    )
    assert "performance.timeOrigin !==" in post_preflight

    runner = RUNNER.read_text(encoding="utf-8")
    assert (
        'choices=["git-revisions", "file-views", "git-history-depth", "git-history-rebase"]'
        in runner
    )
    assert 'command.extend(["--scenario", scenario])' in runner
    assert 'command.extend(["--history-rows", str(args.history_rows)])' in runner


def test_git_files_roundtrip_rejects_frozen_folder_disclosure() -> None:
    node = require_node()
    script = f"""
const capture = require({json.dumps(str(CAPTURE))});
const healthy = {{
  path: "docs",
  return_to_files_ms: 5,
  folder_expand_ms: 8,
  before: {{
    aria_expanded: "false",
    group_collapsed: true,
    group_display: "none",
    group_inline_display: "",
    group_visibility: "hidden",
    row_collapsed: true,
    row_expanded: false
  }},
  after: {{
    aria_expanded: "true",
    group_collapsed: false,
    group_display: "block",
    group_inline_display: "",
    group_visibility: "visible",
    row_collapsed: false,
    row_expanded: true
  }}
}};
capture.assertGitFilesRoundTripHealth(healthy);
for (const [field, mutate] of [
  ["before.row_expanded", (value) => value.before.row_expanded = true],
  ["before.group_collapsed", (value) => value.before.group_collapsed = false],
  ["before.group_inline_display", (value) => value.before.group_inline_display = "none"],
  ["before.group_visibility", (value) => value.before.group_visibility = "visible"],
  ["before.aria_expanded", (value) => value.before.aria_expanded = "true"],
  ["after.row_expanded", (value) => value.after.row_expanded = false],
  ["after.row_collapsed", (value) => value.after.row_collapsed = true],
  ["after.group_collapsed", (value) => value.after.group_collapsed = true],
  ["after.group_display", (value) => value.after.group_display = "none"],
  ["after.group_inline_display", (value) => value.after.group_inline_display = "none"],
  ["after.group_visibility", (value) => value.after.group_visibility = "hidden"],
  ["after.aria_expanded", (value) => value.after.aria_expanded = "false"]
]) {{
  const candidate = structuredClone(healthy);
  mutate(candidate);
  try {{
    capture.assertGitFilesRoundTripHealth(candidate);
  }} catch (error) {{
    process.stdout.write(`${{field}}:${{String(error.message)}}\n`);
  }}
}}
"""

    result = subprocess.run(
        [node, "-e", script],
        capture_output=True,
        check=False,
        text=True,
        timeout=10,
    )

    assert result.returncode == 0, result.stderr
    for field in (
        "before.row_expanded",
        "before.group_collapsed",
        "before.group_inline_display",
        "before.group_visibility",
        "before.aria_expanded",
        "after.row_expanded",
        "after.row_collapsed",
        "after.group_collapsed",
        "after.group_display",
        "after.group_inline_display",
        "after.group_visibility",
        "after.aria_expanded",
    ):
        assert f"{field}:" in result.stdout


def test_navigation_scenarios_prepare_click_coordinates_before_timing() -> None:
    source = CAPTURE.read_text(encoding="utf-8")
    file_transition = source.split("async function measureFileTransition", 1)[1].split(
        "async function", 1
    )[0]
    git_transition = source.split("async function measureGitTransition", 1)[1].split(
        "async function", 1
    )[0]

    assert file_transition.index("const point = await pointForFilePath") < file_transition.index(
        "const started = await evaluate"
    )
    assert file_transition.index("startFileBlankFrameMonitor") < file_transition.index(
        "dispatchTrustedClickAtPoint(session, point)"
    )
    assert git_transition.index("const point = await pointForSelector") < git_transition.index(
        "const started = await evaluate"
    )
    assert git_transition.index("startGitBlankFrameMonitor") < git_transition.index(
        "dispatchTrustedClickAtPoint(session, point)"
    )


def test_git_revision_scenario_rejects_stale_or_unmeasured_transitions() -> None:
    node = require_node()
    script = f"""
const capture = require({json.dumps(str(CAPTURE))});
const healthy = {{
  revision: "new",
  selected_revision: "new",
  route_revision: "new",
  rendered_revision: "new",
  mounted_comparisons: 1,
  blank_frames: 0,
  blank_duration_ms: 0,
  pending_seen: true,
  pending_active: false,
  aria_busy: false,
  pending_onset_ms: 5,
  pending_clear_ms: 15,
  phase_labels: [
    "gitRevision:selectionFeedback",
    "gitRevision:selectToReady",
    "gitRevision:rowAnchor"
  ]
}};
capture.assertGitTransitionHealth(healthy);
for (const [field, value] of [
  ["selected_revision", "old"],
  ["route_revision", "old"],
  ["rendered_revision", "old"],
  ["mounted_comparisons", 2],
  ["blank_frames", 1],
  ["pending_seen", false],
  ["pending_active", true],
  ["aria_busy", true],
  ["pending_onset_ms", null],
  ["pending_clear_ms", null],
  ["pending_clear_ms", 4],
  ["phase_labels", ["gitRevision:selectionFeedback", "gitRevision:selectToReady"]]
]) {{
  try {{
    capture.assertGitTransitionHealth({{...healthy, [field]: value}});
  }} catch (error) {{
    process.stdout.write(`${{field}}:${{String(error.message)}}\n`);
  }}
}}
"""

    result = subprocess.run(
        [node, "-e", script],
        capture_output=True,
        check=False,
        text=True,
        timeout=10,
    )

    assert result.returncode == 0, result.stderr
    for field in (
        "selected_revision",
        "route_revision",
        "rendered_revision",
        "mounted_comparisons",
        "blank_frames",
        "pending_seen",
        "pending_active",
        "aria_busy",
        "pending_onset_ms",
        "pending_clear_ms",
        "phase_labels",
    ):
        assert f"{field}:" in result.stdout


def test_file_view_scenario_uses_trusted_clicks_and_painted_readiness() -> None:
    source = CAPTURE.read_text(encoding="utf-8")

    assert "async function runFileViewScenario" in source
    assert "dispatchTrustedClickForFilePath" in source
    assert "startFileBlankFrameMonitor" in source
    assert "waitForFileView" in source
    assert "assertFileTransitionHealth" in source
    assert 'schema: "file-view-navigation/v1"' in source
    assert '"fileNavigation:selectToReady"' in source
    assert '"fileNavigation:paintReady"' in source
    assert 'candidates.structured, "cold-structured"' in source
    assert "candidates.structured" in source


def test_file_view_scenario_rejects_blank_stale_or_unmeasured_transitions() -> None:
    node = require_node()
    script = f"""
const capture = require({json.dumps(str(CAPTURE))});
const healthy = {{
  path: "src/app.js",
  selected_path: "src/app.js",
  route_path: "src/app.js",
  rendered_path: "src/app.js",
  rendered_view: "source",
  active_mounts: 1,
  active_view_nonempty: true,
  blank_frames: 0,
  blank_duration_ms: 0,
  pending_seen: true,
  pending_active: false,
  aria_busy: false,
  file_fetches: 1,
  phase_labels: ["fileNavigation:assets", "fileNavigation:activeView",
    "fileNavigation:paintReady", "fileNavigation:selectToReady"]
}};
capture.assertFileTransitionHealth(healthy);
for (const [field, value] of [
  ["selected_path", "old.js"],
  ["route_path", "old.js"],
  ["rendered_path", "old.js"],
  ["rendered_view", ""],
  ["active_mounts", 2],
  ["active_view_nonempty", false],
  ["blank_frames", 1],
  ["pending_seen", false],
  ["pending_active", true],
  ["aria_busy", true],
  ["file_fetches", 2],
  ["phase_labels", ["fileNavigation:assets"]]
]) {{
  try {{
    capture.assertFileTransitionHealth({{...healthy, [field]: value}});
  }} catch (error) {{
    process.stdout.write(`${{field}}:${{String(error.message)}}\n`);
  }}
}}
"""

    result = subprocess.run(
        [node, "-e", script],
        capture_output=True,
        check=False,
        text=True,
        timeout=10,
    )

    assert result.returncode == 0, result.stderr
    for field in (
        "selected_path",
        "route_path",
        "rendered_path",
        "rendered_view",
        "active_mounts",
        "active_view_nonempty",
        "blank_frames",
        "pending_seen",
        "pending_active",
        "aria_busy",
        "file_fetches",
        "phase_labels",
    ):
        assert f"{field}:" in result.stdout


def test_probe_measures_a_framed_region_beside_its_frame() -> None:
    """A stand-in is laid out by the container that sizes the region, not inside its frame.

    The preview pane is a column's only child since it was wrapped in ``.preview-frame``.
    A stand-in placed in that column took half of it, so ``frame_missing_px`` read 450 px
    of a 900 px pane as missing though the shell ships the pane at full height. A region
    with siblings is measured as before.
    """

    shapes = run_session("probe-stand-in-behavior.js")

    full = {"settled": 900, "shipped": 900, "restored": True}
    assert shapes["pane_in_the_row"] == full
    assert shapes["pane_alone_in_a_frame"] == full
    assert shapes["pane_alone_in_two_frames"] == full
    assert shapes["region_with_siblings"] == {"settled": 300, "shipped": 225, "restored": True}


def test_probe_exports_the_profile_time_origin() -> None:
    source = PROBE.read_text(encoding="utf-8")

    # `run.py record` subtracts the server spawn time from this wall-clock origin.
    assert "const origin = performance.timeOrigin;" in source
    assert "time_origin_epoch_ms: origin," in source


def test_probe_exports_fetch_concurrency_provenance() -> None:
    source = PROBE.read_text(encoding="utf-8")

    assert "fetches_in_flight_max: perf.fetches_in_flight_max ?? null" in source
    assert "fetches_in_flight_max_by_key: perf.fetches_in_flight_max_by_key ?? null" in source
    assert (
        "fetch_concurrency_keys_overflowed: perf.fetch_concurrency_keys_overflowed ?? null"
        in source
    )


def test_capture_browser_records_controlled_retained_heap() -> None:
    source = CAPTURE.read_text(encoding="utf-8")

    assert 'session.send("HeapProfiler.collectGarbage")' in source
    assert 'session.send("Runtime.getHeapUsage")' in source
    assert "payload.js_heap_after_gc_mb" in source
    # The default load profile and the Git interaction scenario each collect only
    # after their product snapshot. The default path is the final collection.
    assert source.index("const probe = fs.readFileSync") < source.rindex(
        'session.send("HeapProfiler.collectGarbage")'
    )


def test_capture_browser_counts_uncaught_page_exceptions_from_navigation() -> None:
    source = CAPTURE.read_text(encoding="utf-8")

    listener = source.index('session.on("Runtime.exceptionThrown"')
    navigation = source.index('session.send("Page.navigate"')
    export = source.index("payload.page_exceptions")

    assert listener < navigation < export
    assert 'await session.send("Runtime.enable")' in source


def test_probe_counts_rendered_preview_errors() -> None:
    source = PROBE.read_text(encoding="utf-8")

    assert 'document.querySelectorAll("#preview-pane .preview-error")' in source
    assert "rendered_preview_errors:" in source


def test_probe_counts_rows_materialized_inside_collapsed_diff_folds() -> None:
    source = PROBE.read_text(encoding="utf-8")

    assert ".diff-fold-group.diff-fold-collapsed .diff-line" in source
    assert ".diff-fold-group.diff-fold-collapsed .diff-split-row" in source
    assert "collapsed_diff_rows_materialized:" in source


def test_capture_browser_pulses_non_product_input_through_loading() -> None:
    source = CAPTURE.read_text(encoding="utf-8")

    assert "startTrustedInputPulse(session)" in source
    assert "await waitForIndex(options.url, options.timeoutMs)" in source
    assert "inputPulseCount = await inputPulse.stop()" in source
    assert "INPUT_PULSE_INTERVAL_MS" in source
    assert "metabrowser-performance-input-sentinel" in source
    stop_start = source.index("async stop()")
    stop_block = source[stop_start : stop_start + 900]
    assert stop_block.index("await dispatchTrustedClickAtPoint(session, point)") < (
        stop_block.index("await removeInputSentinel(session)")
    )
    assert "assertControlledInputCount(payload.interaction_inputs, inputPulseCount)" in source


def test_capture_browser_rejects_input_outside_the_controlled_pulse() -> None:
    node = require_node()
    script = f"""
const capture = require({json.dumps(str(CAPTURE))});
capture.assertControlledInputCount(12, 12);
try {{
  capture.assertControlledInputCount(13, 12);
}} catch (error) {{
  process.stdout.write(String(error.message));
}}
"""

    result = subprocess.run(
        [node, "-e", script],
        capture_output=True,
        check=False,
        text=True,
        timeout=10,
    )

    assert result.returncode == 0, result.stderr
    assert "differs from the controlled CDP pulse count" in result.stdout


def test_git_revision_scenario_rejects_deferred_request_storms() -> None:
    node = require_node()
    script = f"""
const capture = require({json.dumps(str(CAPTURE))});
const healthy = {{
  candidate_revision: "old",
  target_revision: "new",
  pending_files: 3,
  max_deferred_fetches_in_flight: 2,
  fetch_concurrency_keys_overflowed: 0,
  obsolete_successes: 0,
  aborted_requests: 2,
  mounted_comparisons: 1,
  selected_revision: "new",
  route_revision: "new",
  rendered_revision: "new"
}};
capture.assertDeferredHydrationHealth(healthy);
for (const [field, value] of [
  ["candidate_revision", ""],
  ["target_revision", ""],
  ["pending_files", 2],
  ["max_deferred_fetches_in_flight", 3],
  ["fetch_concurrency_keys_overflowed", 1],
  ["obsolete_successes", 1],
  ["aborted_requests", 0],
  ["mounted_comparisons", 2],
  ["route_revision", "old"],
  ["rendered_revision", "old"]
]) {{
  try {{
    capture.assertDeferredHydrationHealth({{...healthy, [field]: value}});
  }} catch (error) {{
    process.stdout.write(`${{field}}:${{String(error.message)}}\n`);
  }}
}}
"""

    result = subprocess.run(
        [node, "-e", script],
        capture_output=True,
        check=False,
        text=True,
        timeout=10,
    )

    assert result.returncode == 0, result.stderr
    for field in (
        "candidate_revision",
        "target_revision",
        "pending_files",
        "max_deferred_fetches_in_flight",
        "fetch_concurrency_keys_overflowed",
        "obsolete_successes",
        "aborted_requests",
        "mounted_comparisons",
        "route_revision",
        "rendered_revision",
    ):
        assert f"{field}:" in result.stdout


def test_git_revision_scenario_exercises_deferred_hydration() -> None:
    source = CAPTURE.read_text(encoding="utf-8")

    assert "async function runDeferredHydrationScenario" in source
    assert 'document.querySelectorAll(".diff-file-body")' in source
    assert 'document.querySelectorAll(".diff-progress")' in source
    assert 'fetches_in_flight_max_by_key["/api/plugin/diff/comparison?file"]' in source
    assert "window.metabrowser.perf.reset()" in source
    assert "assertDeferredHydrationHealth(deferredHydration)" in source
    assert "deferred_hydration: deferredHydration" in source


def test_probe_freezes_product_responsiveness_before_diagnostic_work() -> None:
    source = PROBE.read_text(encoding="utf-8")
    snapshot = source.index("profiler ? profiler.snapshot()")

    assert snapshot < source.index("new PerformanceObserver")
    assert snapshot < source.index('fetch("/api/tree?depth=1"')


def test_probe_hard_gates_every_synchronous_catalog_delivery_path() -> None:
    source = PROBE.read_text(encoding="utf-8")
    labels = source[
        source.index("const inventoryDeliveryLabels") : source.index("const inventoryDeliveryRows")
    ]

    assert '"apiCatalog:parse"' in labels
    assert '"knownFileCatalog:applyBulkSnapshot"' in labels
    assert '"knownFileCatalog:applyCatalogChange"' in labels
    assert '"knownFileCatalog:applyEventChange"' in labels
    assert '"apiCatalog:body"' not in labels
    required = source[
        source.index("const requiredInitialDeliveryLabels") : source.index(
            "const missingInitialDeliveryLabels"
        )
    ]
    assert '"apiCatalog:parse"' in required
    assert '"knownFileCatalog:applyBulkSnapshot"' in required
    assert '"knownFileCatalog:applyCatalogChange"' not in required


def test_probe_requires_each_initial_catalog_delivery_label() -> None:
    node = require_node()

    result = subprocess.run(
        [node, str(PROBE_CONTRACT)],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert "behavior: OK" in result.stdout


def test_probe_does_not_classify_script_preloads_as_stylesheets() -> None:
    source = PROBE.read_text(encoding="utf-8")
    scripts = source[source.index("const scripts =") : source.index("const startupScripts =")]
    styles = source[source.index("const styles =") : source.index("const images =")]

    assert 'pathname.endsWith(".js")' in scripts
    assert 'initiatorType === "script"' not in scripts
    assert 'pathname.endsWith(".css")' in styles
    assert 'initiatorType === "link"' not in styles


def test_probe_attributes_startup_resource_queue_and_server_time() -> None:
    source = PROBE.read_text(encoding="utf-8")
    startup = source[
        source.index("startup_scripts_slowest:") : source.index("startup_style_server_ms_max:")
    ]

    assert startup.count("response_start_ms:") == 2
    assert startup.count("wait_ms:") == 2
    assert startup.count("download_ms:") == 2
    assert startup.count('entry.name === "srv"') == 2


def test_probe_attributes_render_blocking_startup_styles() -> None:
    source = PROBE.read_text(encoding="utf-8")
    selection = source[source.index("const blockingStyleUrls") : source.index("const images =")]
    report = source[
        source.index("startup_style_server_ms_max:") : source.index("style_transfer_kb:")
    ]

    assert "querySelectorAll('link[rel~=\"stylesheet\"]')" in selection
    assert "!link.disabled" in selection
    assert "matchMedia(link.media).matches" in selection
    assert "r.startTime < Number(nav.domContentLoadedEventEnd)" in selection
    assert "startup_style_wait_ms_max:" in report
    assert "startup_style_last_response_ms:" in report
    assert "response_end_ms:" in report
    assert "wait_ms:" in report
    assert 'entry.name === "srv"' in report


def test_deferred_git_selection_uses_the_trusted_input_boundary() -> None:
    result = subprocess.run(
        [require_node(), str(ROOT / "tests/dom/git-deferred-selection-boundary.js")],
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("OK:"), result.stdout


def test_netlog_summary_handles_negative_int32_ids_redacts_secrets_and_extracts_timings() -> None:
    netlog_module = ROOT / "explorations" / "performance-loop" / "netlog-summary.js"
    script = r"""
const assert = require("node:assert/strict");
const netlog = require(process.argv[1]);

const doc = {
  constants: {
    logEventTypes: {
      REQUEST_ALIVE: 1,
      URL_REQUEST_START_JOB: 2,
      HOST_RESOLVER_IMPL_REQUEST: 3,
      TCP_CONNECT: 4,
      HTTP_TRANSACTION_SEND_REQUEST: 5,
      HTTP_TRANSACTION_READ_HEADERS: 6,
      HTTP_TRANSACTION_READ_BODY: 7,
    },
    logEventPhase: { PHASE_NONE: 0, PHASE_BEGIN: 1, PHASE_END: 2 },
    logSourceType: { URL_REQUEST: 10, SOCKET: 11, HOST_RESOLVER_IMPL_JOB: 12 },
  },
  events: [
    // Negative signed int32 source and dependency IDs (observed in Chromium NetLog).
    {
      source: { id: -42, type: 10 },
      type: 1,
      phase: 1,
      time: "1000.0",
      params: { url: "http://127.0.0.1:8600/view/?token=SUPER_SECRET_TOKEN&cookie=SESSION123#frag" },
    },
    {
      source: { id: -42, type: 10 },
      type: 2,
      phase: 0,
      time: "1005.0",
      params: { source_dependency: { id: -99, type: 11 } },
    },
    {
      source: { id: -99, type: 11 },
      type: 4,
      phase: 1,
      time: "1010.0",
      params: { source_dependency: { id: -100, type: 12 } },
    },
    { source: { id: -100, type: 12 }, type: 3, phase: 1, time: "1010.2" },
    { source: { id: -100, type: 12 }, type: 3, phase: 2, time: "1010.7" },
    { source: { id: -99, type: 11 }, type: 4, phase: 2, time: "1012.5" },
    { source: { id: -42, type: 10 }, type: 5, phase: 1, time: "1270.4" },
    { source: { id: -42, type: 10 }, type: 5, phase: 2, time: "1271.4" },
    { source: { id: -42, type: 10 }, type: 6, phase: 1, time: "1271.4" },
    { source: { id: -42, type: 10 }, type: 6, phase: 2, time: "1289.3" },
    { source: { id: -42, type: 10 }, type: 7, phase: 1, time: "1290.0" },
    { source: { id: -42, type: 10 }, type: 7, phase: 2, time: "1457.3" },
    { source: { id: -42, type: 10 }, type: 1, phase: 2, time: "1458.0" },
    // Off-origin request with a secret must be excluded entirely.
    {
      source: { id: 7, type: 10 },
      type: 1,
      phase: 1,
      time: "1000.0",
      params: { url: "https://example.invalid/secret?auth=BEARER_DO_NOT_LEAK" },
    },
  ],
};

const summary = netlog.summarizeNetLogObject(doc, { targetOrigin: "http://127.0.0.1:8600/view/" });
const serialized = JSON.stringify(summary);
assert.equal(summary.available, true);
assert.equal(summary.capture_mode, "Default");
assert.equal(summary.requests_matched, 1);
assert.ok(summary.negative_source_ids_seen >= 1);
assert.ok(summary.negative_dependency_ids_seen >= 1);
assert.equal(summary.max_pre_request_delay_ms, 270.4);
assert.equal(summary.max_dns_ms, 0.5);
assert.equal(summary.max_socket_connect_ms, 2.5);
assert.equal(summary.max_read_headers_ms, 17.9);
assert.equal(summary.max_loopback_body_stall_ms, 168);
assert.equal(summary.slowest_requests[0].path, "/view/");
assert.ok(!serialized.includes("SUPER_SECRET_TOKEN"));
assert.ok(!serialized.includes("SESSION123"));
assert.ok(!serialized.includes("BEARER_DO_NOT_LEAK"));

// Parse failure must never echo raw NetLog content or secrets.
const broken = netlog.summarizeNetLogText('{"events": [{"Authorization": "Bearer TOP_SECRET_999"');
assert.equal(broken.available, false);
assert.ok(!JSON.stringify(broken).includes("TOP_SECRET_999"));
process.stdout.write("netlog summary ok\n");
"""
    result = subprocess.run(
        [require_node(), "-e", script, str(netlog_module)],
        capture_output=True,
        check=False,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "netlog summary ok\n"


def test_capture_browser_warmup_and_netlog_teardown_lifecycle() -> None:
    """Verify --warmup, --warmup-first, and --net-log lifecycle, metadata, and cleanup."""
    script = r"""
const assert = require("node:assert/strict");
const {EventEmitter} = require("node:events");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const captureModule = require(process.argv[1]);
const parsedWarmup = captureModule.parseArgs(["--warmup", "--headed", "--width", "1280", "--height", "800"]);
assert.equal(parsedWarmup.warmup, true);
assert.equal(parsedWarmup.headed, true);
assert.equal(parsedWarmup.url, "");

const parsedNetLog = captureModule.parseArgs([
  "--url", "http://127.0.0.1:8600/view/",
  "--probe", "probe.js",
  "--output", "out.json",
  "--net-log-file", "sidecar/raw-netlog.json",
  "--warmup-first",
  "--startup-span", "startup:agentsConversation",
]);
assert.equal(parsedNetLog.netLog, true);
assert.equal(parsedNetLog.netLogFile, "sidecar/raw-netlog.json");
assert.equal(parsedNetLog.warmupFirst, true);
assert.equal(parsedNetLog.startupSpan, "startup:agentsConversation");
assert.throws(
  () => captureModule.parseArgs(["--warmup", "--startup-span", "startup:agentsConversation"]),
  /cannot be used with --warmup/,
);
assert.throws(
  () => captureModule.parseArgs(["--warmup", "--warmup-first"]),
  /cannot be combined/,
);

const source = fs.readFileSync(process.argv[1], "utf8");
const spawns = [];
const removed = [];
const stored = new Map();
const dispatchedInputs = [];
let profileCounter = 0;

const fakeNetLogJson = JSON.stringify({
  constants: {
    logEventTypes: {
      REQUEST_ALIVE: 1,
      HTTP_TRANSACTION_SEND_REQUEST: 2,
      HTTP_TRANSACTION_READ_HEADERS: 3,
      HTTP_TRANSACTION_READ_BODY: 4,
    },
    logEventPhase: { PHASE_NONE: 0, PHASE_BEGIN: 1, PHASE_END: 2 },
    logSourceType: { URL_REQUEST: 10 },
  },
  events: [
    { source: { id: -5, type: 10 }, type: 1, phase: 1, time: "10.0", params: { url: "http://127.0.0.1:8600/view/?secret=hide" } },
    { source: { id: -5, type: 10 }, type: 2, phase: 1, time: "25.0" },
    { source: { id: -5, type: 10 }, type: 2, phase: 2, time: "26.0" },
    { source: { id: -5, type: 10 }, type: 3, phase: 1, time: "26.0" },
    { source: { id: -5, type: 10 }, type: 3, phase: 2, time: "36.0" },
    { source: { id: -5, type: 10 }, type: 4, phase: 1, time: "36.5" },
    { source: { id: -5, type: 10 }, type: 4, phase: 2, time: "46.0" },
    { source: { id: -5, type: 10 }, type: 1, phase: 2, time: "47.0" },
  ],
});

function makeFakeChrome() {
  const chrome = new EventEmitter();
  chrome.exitCode = null;
  chrome.signalCode = null;
  chrome.stderr = { destroy() {} };
  chrome.unref = () => {};
  chrome.kill = (signal) => {
    queueMicrotask(() => {
      chrome.signalCode = signal;
      chrome.emit("exit", null, signal);
    });
    return true;
  };
  return chrome;
}

const fakeFs = {
  existsSync: () => true,
  mkdtempSync(prefix) {
    profileCounter += 1;
    return `${prefix}${profileCounter}`;
  },
  mkdirSync() {},
  readFileSync(file) {
    if (String(file).endsWith("chrome-netlog.json")) {
      return fakeNetLogJson;
    }
    return "probe";
  },
  writeFileSync(file, value) {
    stored.set(file, value);
  },
  promises: {
    rm: async (directory) => {
      removed.push(directory);
    },
  },
};

const context = vm.createContext({
  module: { exports: {} },
  WebSocket: function () {},
  console,
  process: { stdout: { write() {} }, platform: "linux" },
  require: (name) => {
    if (name === "node:fs") {
      return fakeFs;
    }
    if (name === "node:child_process") {
      return {
        spawn(_executable, args) {
          spawns.push(args);
          return makeFakeChrome();
        },
      };
    }
    return require(name);
  },
  setTimeout: (cb) => setTimeout(cb, 0),
  clearTimeout,
});
vm.runInContext(source, context);
vm.runInContext(`
  devtoolsEndpoint = async () => "ws://test";
  pageTarget = async () => ({ webSocketDebuggerUrl: "ws://test" });
  activateHeadedChrome = () => {};
  CdpSession = class {
    on() {}
    async send(method, params) {
      if (method === "Input.dispatchMouseEvent") {
        dispatchedInputs.push(params.type);
      }
      return { usedSize: 2 * 1024 * 1024 };
    }
    close() {}
  };
  waitFor = async () => true;
  waitForIndex = async () => {};
  waitForClientQuiescence = async () => {};
  startTrustedInputPulse = async () => ({ stop: async () => 5 });
  evaluate = async (_session, expression) =>
    expression === "Math.round(performance.now())"
      ? 123
      : JSON.stringify({ fetches_in_flight: 0, interaction_inputs: 5 });
`, context);
context.dispatchedInputs = dispatchedInputs;

async function main() {
  const output = path.join("evidence", "profile.json");
  await context.module.exports.capture({
    chrome: "chrome",
    headed: true,
    height: 900,
    netLog: true,
    netLogFile: "",
    output,
    probe: "probe",
    scenario: "",
    startupSpan: "startup:agentsConversation",
    url: "http://127.0.0.1:8600/view/",
    warmupFirst: true,
    width: 1600,
  });

  // Two Chrome launches: first unmeasured warmup (no NetLog), then measured capture (with NetLog).
  assert.equal(spawns.length, 2);
  assert.ok(!spawns[0].some((arg) => arg.startsWith("--log-net-log=")));
  assert.ok(spawns[1].some((arg) => arg.startsWith("--log-net-log=") && arg.endsWith("chrome-netlog.json")));
  assert.ok(spawns[1].includes("--net-log-capture-mode=Default"));
  assert.deepEqual(dispatchedInputs, ["mouseMoved", "mousePressed", "mouseReleased"]);
  assert.equal(removed.length, 2);

  const written = JSON.parse(stored.get(output));
  assert.equal(written.interaction_inputs, 5);
  assert.equal(written.file_index_observed_ms, 123);
  assert.equal(written.browser_warmup.warmed_up, true);
  assert.equal(written.browser_warmup.measured, false);
  assert.equal(written.netlog_summary.available, true);
  assert.equal(written.netlog_summary.max_pre_request_delay_ms, 15);
  assert.equal(written.netlog_summary.max_loopback_body_stall_ms, 10);
  assert.equal(written.netlog_summary.slowest_requests[0].path, "/view/");
  assert.ok(!stored.get(output).includes("secret=hide"));
  process.stdout.write("warmup and netlog lifecycle ok\n");
}

main().catch((error) => {
  process.stderr.write(String(error.stack || error) + "\n");
  process.exitCode = 1;
});
"""
    result = subprocess.run(
        [require_node(), "-e", script, str(CAPTURE)],
        capture_output=True,
        check=False,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "warmup and netlog lifecycle ok\n"


def test_netlog_nested_envelopes_fail_closed_origin_and_cleanup_on_post_exit_error() -> None:
    """Cover Review A1-A3 hardening: nested NetLog spans, fail-closed targetOrigin, scheme filtering, and teardown cleanup."""
    netlog_module = ROOT / "explorations" / "performance-loop" / "netlog-summary.js"
    script = r"""
const assert = require("node:assert/strict");
const {EventEmitter} = require("node:events");
const fs = require("node:fs");
const vm = require("node:vm");
const netlog = require(process.argv[1]);
const captureSource = fs.readFileSync(process.argv[2], "utf8");

// 1. Nested TCP_CONNECT wrapping TCP_CONNECT_ATTEMPT and HOST_RESOLVER_MANAGER_REQUEST
// wrapping HOST_RESOLVER_SYSTEM_TASK must NOT double-count (~2x).
const nestedDoc = {
  constants: {
    logEventTypes: {
      REQUEST_ALIVE: 1,
      URL_REQUEST_START_JOB: 2,
      HOST_RESOLVER_MANAGER_REQUEST: 3,
      HOST_RESOLVER_SYSTEM_TASK: 4,
      TCP_CONNECT: 5,
      TCP_CONNECT_ATTEMPT: 6,
      HTTP_TRANSACTION_SEND_REQUEST: 7,
    },
    logEventPhase: { PHASE_NONE: 0, PHASE_BEGIN: 1, PHASE_END: 2 },
    logSourceType: { URL_REQUEST: 10, SOCKET: 11, HOST_RESOLVER_IMPL_JOB: 12 },
  },
  events: [
    // Request 1: outer envelopes wrap inner tasks on linked sources.
    { source: { id: 1, type: 10 }, type: 1, phase: 1, time: "100.0", params: { url: "http://127.0.0.1:8600/outer" } },
    { source: { id: 1, type: 10 }, type: 2, phase: 0, time: "101.0", params: { source_dependency: { id: 2, type: 11 } } },
    { source: { id: 2, type: 11 }, type: 5, phase: 1, time: "102.0", params: { source_dependency: { id: 3, type: 12 } } },
    { source: { id: 2, type: 11 }, type: 6, phase: 1, time: "102.2" },
    { source: { id: 2, type: 11 }, type: 6, phase: 2, time: "104.2" },
    { source: { id: 2, type: 11 }, type: 5, phase: 2, time: "104.5" },
    { source: { id: 3, type: 12 }, type: 3, phase: 1, time: "101.0" },
    { source: { id: 3, type: 12 }, type: 4, phase: 1, time: "101.1" },
    { source: { id: 3, type: 12 }, type: 4, phase: 2, time: "101.8" },
    { source: { id: 3, type: 12 }, type: 3, phase: 2, time: "102.0" },
    { source: { id: 1, type: 10 }, type: 7, phase: 1, time: "105.0" },
    { source: { id: 1, type: 10 }, type: 1, phase: 2, time: "110.0" },
    // Request 2: only inner fallback tasks present (no outer envelope).
    { source: { id: 21, type: 10 }, type: 1, phase: 1, time: "200.0", params: { url: "http://127.0.0.1:8600/fallback" } },
    { source: { id: 21, type: 10 }, type: 2, phase: 0, time: "201.0", params: { source_dependency: { id: 22, type: 11 } } },
    { source: { id: 22, type: 11 }, type: 6, phase: 1, time: "202.0", params: { source_dependency: { id: 23, type: 12 } } },
    { source: { id: 22, type: 11 }, type: 6, phase: 2, time: "205.0" },
    { source: { id: 23, type: 12 }, type: 4, phase: 1, time: "201.0" },
    { source: { id: 23, type: 12 }, type: 4, phase: 2, time: "202.5" },
    { source: { id: 21, type: 10 }, type: 7, phase: 1, time: "206.0" },
    { source: { id: 21, type: 10 }, type: 1, phase: 2, time: "212.0" },
    // Non-HTTP(S) URLs must never leak payloads or local paths even with no targetOrigin.
    { source: { id: 31, type: 10 }, type: 1, phase: 1, time: "300.0", params: { url: "data:text/plain;base64,U0VDUkVU" } },
    { source: { id: 31, type: 10 }, type: 1, phase: 2, time: "305.0" },
    { source: { id: 32, type: 10 }, type: 1, phase: 1, time: "300.0", params: { url: "file:///private/local/secret.txt" } },
    { source: { id: 32, type: 10 }, type: 1, phase: 2, time: "305.0" },
  ],
};

const summary = netlog.summarizeNetLogObject(nestedDoc);
assert.equal(summary.available, true);
assert.equal(summary.requests_matched, 2);
const byPath = Object.fromEntries(summary.slowest_requests.map((item) => [item.path, item]));
assert.equal(byPath["/outer"].socket_connect_ms, 2.5);
assert.equal(byPath["/outer"].dns_ms, 1);
assert.equal(byPath["/fallback"].socket_connect_ms, 3);
assert.equal(byPath["/fallback"].dns_ms, 1.5);
assert.ok(!JSON.stringify(summary).includes("U0VDUkVU"));
assert.ok(!JSON.stringify(summary).includes("secret.txt"));

// 2. Non-empty invalid or non-HTTP(S) targetOrigin must fail closed.
const badOrigin = netlog.summarizeNetLogObject(nestedDoc, { targetOrigin: "not-a-valid-url" });
assert.equal(badOrigin.available, false);
assert.equal(badOrigin.error, "invalid target origin");

const fileOrigin = netlog.summarizeNetLogObject(nestedDoc, { targetOrigin: "file:///tmp/x" });
assert.equal(fileOrigin.available, false);
assert.equal(fileOrigin.error, "invalid target origin");

assert.equal(netlog.sanitizeUrlPath("data:text/html,hello", ""), null);
assert.equal(netlog.sanitizeUrlPath("file:///etc/passwd", ""), null);

// 3. cleanupCapture must still remove profileDirectory even if afterChromeExit throws.
async function testCleanupIsolation() {
  const events = [];
  const chrome = new EventEmitter();
  chrome.exitCode = null;
  chrome.signalCode = null;
  chrome.stderr = { destroy() { events.push("stderr"); } };
  chrome.unref = () => {};
  chrome.kill = (signal) => {
    events.push(signal);
    queueMicrotask(() => {
      chrome.signalCode = signal;
      chrome.emit("exit", null, signal);
    });
    return true;
  };
  const fakeFs = {
    promises: {
      rm: async (dir) => {
        events.push(`rm:${dir}`);
      },
    },
  };
  const context = vm.createContext({
    module: { exports: {} },
    require: (name) => (name === "node:fs" ? fakeFs : require(name)),
    process: { stdout: { write() {} } },
    setTimeout: (cb) => setTimeout(cb, 0),
    clearTimeout,
  });
  vm.runInContext(captureSource, context);

  const postExitError = new Error("disk full rewriting profile");
  let caught = null;
  try {
    await context.cleanupCapture(chrome, { close() {} }, "owned/profile", [], async () => {
      events.push("afterChromeExit");
      throw postExitError;
    });
  } catch (error) {
    caught = error;
  }
  assert.equal(caught?.name, "AggregateError");
  assert.equal(caught.errors.length, 1);
  assert.equal(caught.errors[0], postExitError);
  assert.deepEqual(events, ["SIGTERM", "stderr", "afterChromeExit", "rm:owned/profile"]);
  process.stdout.write("review A1-A3 checks ok\n");
}

testCleanupIsolation().catch((error) => {
  process.stderr.write(String(error.stack || error) + "\n");
  process.exitCode = 1;
});
"""
    result = subprocess.run(
        [require_node(), "-e", script, str(netlog_module), str(CAPTURE)],
        capture_output=True,
        check=False,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "review A1-A3 checks ok\n"
