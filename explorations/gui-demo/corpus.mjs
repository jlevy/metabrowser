// The demo corpus and the server that serves it: the application-specific half of a take.
// vidtk drives whatever address it is handed (a scenario's `url`); what is filmed, and how
// it is kept clean, stays in this repository (the research brief's question 6). Ported
// from gui-demo's corpus.mjs with its server stop kept here instead of in the toolkit.
//
// - The corpus is this repository at this checkout's HEAD, the code the server runs, cloned
//   to `src/metabrowser` under the demo home (DEMO_HOME). A take shows the latest committed
//   code and documents, so a commit changes what a take shows: a scenario names files,
//   folders, and pull requests that stay, and a target that finds nothing fails the take.
//   The shell shows the served folder's short name in the navigation pane and its parent's
//   path, with the home folder as `~`, in the page header, so a take's server runs with
//   HOME set to the demo home and the header reads `~/src`: no path of the developer's
//   machine reaches a frame.
// - The demo home is outside this checkout, in the user's cache directory. A clone of the
//   repository inside the tree holds a second root `biome.json`, which stops
//   `make lint-check`, and every tree-walking tool would read its files twice.
// - Each file's modification time is the time of the last commit that changed it. A fresh
//   clone stamps every file with the moment of the clone, and the tree's age column would
//   read `<1m` on every row.
// - The server is this checkout's own `.venv/bin/metab`, with its cache, configuration,
//   and state under the demo home, so a take reads and writes nothing of the developer's.
// - GitHub is reached one of two ways (`GithubMode`). `live` runs the developer's
//   signed-in `gh`, as the product is used, and a pull request's page reads as it does
//   for a reader. `cache` puts a failing `gh` first on PATH, so pull requests come from
//   what the setup run fetched and nothing on screen depends on the network that day; the
//   product then says, on each pull request, that it could not refresh it (gui-demo's
//   README, "What Changes the Brief").
import { execFileSync, spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

// What this process started must stop when it does, however it ends: a `metab` left
// running holds a port, and the next take would film beside it. Each stop is registered
// as its process starts and runs once, newest first. gui-demo's lifecycle.mjs, trimmed
// to the one thing the adapter starts.
/** @type {(() => Promise<void>)[]} */
const stops = [];

/**
 * Register a stop, run at most once, by the caller or when the process is signalled.
 * @param {() => Promise<void>} stop
 * @returns {() => Promise<void>}
 */
export function onStop(stop) {
  let done = false;
  const once = async () => {
    if (!done) {
      done = true;
      stops.splice(stops.indexOf(once), 1);
      await stop();
    }
  };
  stops.push(once);
  return once;
}

/** Run every registered stop, newest first; one that throws does not keep the rest. */
export async function stopAll() {
  for (const stop of [...stops].reverse()) {
    try {
      await stop();
    } catch (error) {
      console.error(`stop failed: ${/** @type {Error} */ (error).message}`);
    }
  }
}

for (const signal of /** @type {const} */ (["SIGINT", "SIGTERM", "SIGHUP"])) {
  process.once(signal, async () => {
    await stopAll();
    process.exit(130);
  });
}

export const HERE = path.dirname(fileURLToPath(import.meta.url));
export const REPO = path.resolve(HERE, "..", "..");
/**
 * Base output stem for a scenario file, mirroring vidtk's `stem()` by stripping compound
 * `.vidtk.{md,markdown,yaml,yml}` suffixes as one unit.
 * @param {string} file
 */
export function scenarioStem(file) {
  const name = path.basename(file);
  const stripped = name.replace(/\.vidtk\.(?:md|markdown|ya?ml)$/i, "");
  return stripped.length > 0 && stripped !== name ? stripped : path.parse(name).name;
}
/**
 * Takes, renders, logs, and Chrome profiles: `attic/gui-demo/` at the repository root,
 * which git ignores and Biome and codespell skip. Rerunning a command recreates all of it.
 */
export const OUT = path.join(REPO, "attic", "gui-demo");
/**
 * HOME for a take's server, and the parent of everything a demo server reads or writes:
 * `METABROWSER_GUI_DEMO_HOME`, or the user's cache directory. Rerunning a setup (`--setup`)
 * recreates all of it, so a cache directory is the right place.
 */
export const DEMO_HOME =
  process.env.METABROWSER_GUI_DEMO_HOME ??
  (os.platform() === "darwin"
    ? path.join(os.homedir(), "Library", "Caches", "metabrowser-gui-demo", "home")
    : path.join(
        process.env.XDG_CACHE_HOME ?? path.join(os.homedir(), ".cache"),
        "metabrowser-gui-demo",
        "home",
      ));
export const CORPUS = path.join(DEMO_HOME, "src", "metabrowser");
export const METAB = process.env.GUI_DEMO_METAB ?? path.join(REPO, ".venv", "bin", "metab");
const CACHE = path.join(DEMO_HOME, ".cache", "metabrowser");
const CONFIG = path.join(DEMO_HOME, ".config", "metabrowser");
const STATE = path.join(DEMO_HOME, ".local", "state", "metabrowser");
/** The cache as the setup run left it, which every take starts from. */
const KEPT_CACHE = path.join(OUT, "kept-cache");

/** The corpus's `origin`, which is what gives a served checkout its Pulls tab. */
export const CORPUS_ORIGIN = "https://github.com/jlevy/metabrowser.git";

// Both operations import the app from the demo checkout. A cold external disk can
// spend over a minute on imports alone, before the server can answer a progress poll.
const STARTUP_TIMEOUT_SECONDS = Number(process.env.METABROWSER_GUI_DEMO_STARTUP_TIMEOUT ?? 60);
if (
  !Number.isSafeInteger(STARTUP_TIMEOUT_SECONDS) ||
  STARTUP_TIMEOUT_SECONDS <= 0 ||
  STARTUP_TIMEOUT_SECONDS > 2147483
) {
  throw new Error(
    "METABROWSER_GUI_DEMO_STARTUP_TIMEOUT must be a positive integer in seconds, up to 2147483",
  );
}
const SERVER_READY_MS = STARTUP_TIMEOUT_SECONDS * 1000;
// How long a stopped server is given to exit after SIGTERM before SIGKILL.
const SERVER_EXIT_MS = 5000;
const POLL_MS = 100;

/** @param {number} ms */
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/** @param {string[]} args @param {string} [cwd] */
function git(args, cwd, timeout = 120000) {
  return execFileSync("git", args, { cwd, encoding: "utf8", timeout }).trim();
}

/**
 * Clone the corpus if it is not already there at this checkout's HEAD. Uncommitted changes
 * are not in it: commit them to film them. The clone has one branch, `main`, at that
 * commit, and no other ref: a full clone of the local repository would bring every local
 * branch name into the branch chooser.
 * @returns {{path: string, commit: string, created: boolean}}
 */
export function buildCorpus() {
  const source = git(["rev-parse", "--path-format=absolute", "--git-common-dir"], REPO);
  const commit = git(["rev-parse", "HEAD^{commit}"], REPO);
  if (fs.existsSync(path.join(CORPUS, ".git"))) {
    // An earlier interrupted build can have an unborn HEAD. Only a missing revision is
    // a cache miss; surface an unreadable or damaged repository.
    const held = spawnSync("git", ["rev-parse", "--verify", "--quiet", "HEAD^{commit}"], {
      cwd: CORPUS,
      encoding: "utf8",
      timeout: 120000,
    });
    if (held.error || (held.status !== 0 && held.status !== 1)) {
      throw held.error ?? new Error(held.stderr || "could not read the demo corpus HEAD");
    }
    if (held.stdout.trim() === commit) {
      return { path: CORPUS, commit, created: false };
    }
  } else if (fs.existsSync(CORPUS) && fs.readdirSync(CORPUS).length > 0) {
    throw new Error(`the demo corpus path already contains files: ${CORPUS}`);
  }
  fs.mkdirSync(path.dirname(CORPUS), { recursive: true });
  const staging = fs.mkdtempSync(`${CORPUS}.building-`);
  try {
    git(["init", "--quiet", "--initial-branch=main", staging]);
    // These operations copy only local history. A full checkout on an external disk
    // can take several minutes; an arbitrary deadline discards all of that work.
    git(["fetch", "--quiet", "--no-tags", source, commit], staging, 0);
    git(["checkout", "--quiet", "-B", "main", "FETCH_HEAD"], staging, 0);
    git(["remote", "add", "origin", CORPUS_ORIGIN], staging);
    stampCommitTimes(staging);
    fs.rmSync(CORPUS, { force: true, recursive: true });
    fs.renameSync(staging, CORPUS);
  } finally {
    fs.rmSync(staging, { force: true, recursive: true });
  }
  return { path: CORPUS, commit, created: true };
}

/**
 * Give each file of the corpus the time of the last commit that changed it, and each
 * folder the newest time among its entries, deepest first. One walk of the first-parent
 * history, as fdu's examples/fdu/commit-mtimes.py dates its own corpus; a path that
 * arrived only through a merge is dated by that merge.
 * @param {string} directory
 */
function stampCommitTimes(directory) {
  const log = execFileSync(
    "git",
    ["log", "--format=%x00%ct", "--name-only", "--first-parent", "-m", "--no-renames", "-z"],
    { cwd: directory, encoding: "utf8", maxBuffer: 256 * 1024 * 1024 },
  );
  /** @type {Map<string, number>} */
  const times = new Map();
  let when = 0;
  let header = false;
  for (const field of log.split("\0")) {
    // An empty field frames each commit, then its time, then its paths; Git puts one
    // newline before the first path.
    if (field === "") {
      header = true;
    } else if (header) {
      when = Number(field.trim());
      header = false;
    } else {
      const file = field.replace(/^\n/, "");
      if (!times.has(file)) {
        times.set(file, when);
      }
    }
  }
  /** @type {Map<string, number>} */
  const folders = new Map();
  for (const file of git(["ls-files", "-z"], directory).split("\0").filter(Boolean)) {
    const time = times.get(file);
    if (time === undefined) {
      continue;
    }
    fs.lutimesSync(path.join(directory, file), time, time);
    for (let folder = path.dirname(file); ; folder = path.dirname(folder)) {
      folders.set(folder, Math.max(folders.get(folder) ?? 0, time));
      if (folder === ".") {
        break;
      }
    }
  }
  const deepestFirst = [...folders.keys()].sort(
    (a, b) => b.split("/").length - a.split("/").length,
  );
  for (const folder of deepestFirst) {
    const time = /** @type {number} */ (folders.get(folder));
    fs.utimesSync(path.join(directory, folder), time, time);
  }
}

/**
 * Copy a directory tree with every entry's permissions, cloning file contents where the
 * file system can. `fs.cpSync` made each directory with the default mode, and `metab`
 * will not use a cache directory other users can read: its Pulls tab then said only
 * "Could not refresh the list."
 * @param {string} from @param {string} to
 */
function copyTree(from, to) {
  const stat = fs.lstatSync(from);
  if (stat.isSymbolicLink()) {
    fs.symlinkSync(fs.readlinkSync(from), to);
  } else if (stat.isDirectory()) {
    fs.mkdirSync(to);
    for (const entry of fs.readdirSync(from)) {
      copyTree(path.join(from, entry), path.join(to, entry));
    }
    fs.chmodSync(to, stat.mode);
  } else {
    fs.copyFileSync(from, to, fs.constants.COPYFILE_FICLONE);
    fs.chmodSync(to, stat.mode);
  }
}

/** Keep the cache as it is now, with no server running: what `restoreCache` puts back. */
export function keepCache() {
  fs.rmSync(KEPT_CACHE, { force: true, recursive: true });
  copyTree(CACHE, KEPT_CACHE);
}

/**
 * Put the kept cache back and empty the state directory, so every take reads the same
 * pull-request records and no take sees what an earlier one wrote: a refresh's outcome,
 * a failure included, is recorded in the cache and shown on the page.
 * @returns {boolean} whether there was a kept cache to put back
 */
export function restoreCache() {
  if (!fs.existsSync(KEPT_CACHE)) {
    return false;
  }
  fs.rmSync(CACHE, { force: true, recursive: true });
  fs.rmSync(STATE, { force: true, recursive: true });
  fs.mkdirSync(path.dirname(CACHE), { recursive: true, mode: 0o700 });
  copyTree(KEPT_CACHE, CACHE);
  return true;
}

/** Empty the cache and the state directory: what the setup run starts from. */
export function clearCache() {
  fs.rmSync(CACHE, { force: true, recursive: true });
  fs.rmSync(STATE, { force: true, recursive: true });
}

/** @returns {Promise<number>} a port that was free a moment ago */
function freePort() {
  return new Promise((resolve, reject) => {
    const probe = net.createServer();
    probe.once("error", reject);
    probe.listen(0, "127.0.0.1", () => {
      const address = probe.address();
      const port = typeof address === "object" && address !== null ? address.port : 0;
      probe.close(() => resolve(port));
    });
  });
}

/**
 * A `gh` for the demo server to find first on PATH, which runs the developer's own with
 * the developer's HOME. The server's HOME is the demo's, and `gh` reads its sign-in from
 * the keychain of the HOME it is given: under the demo's it reports the token invalid.
 * Written under OUT, since it holds this machine's paths.
 * @returns {string} the directory to put first on PATH
 */
function signedInGh() {
  const real = execFileSync("which", ["gh"], { encoding: "utf8" }).trim();
  const bin = path.join(OUT, "bin");
  fs.mkdirSync(bin, { recursive: true });
  const quote = (/** @type {string} */ text) => `'${text.replaceAll("'", "'\\''")}'`;
  fs.writeFileSync(
    path.join(bin, "gh"),
    `#!/bin/sh\nHOME=${quote(os.homedir())} exec ${quote(real)} "$@"\n`,
    { mode: 0o755 },
  );
  return bin;
}

/**
 * @typedef {"live" | "cache"} GithubMode
 * @typedef {{child: import("node:child_process").ChildProcess, base: string, port: number,
 *   log: string, github: GithubMode, version: string, stop: () => Promise<void>}} DemoServer
 *   `stop` is registered with `onStop` as soon as the server is spawned, and runs once.
 */

/**
 * Start `metab` on the corpus and wait until its first inventory is complete.
 * @param {{github: GithubMode}} options
 * @returns {Promise<DemoServer>}
 */
export async function startServer({ github }) {
  for (const directory of [DEMO_HOME, CACHE, CONFIG, STATE]) {
    fs.mkdirSync(directory, { recursive: true, mode: 0o700 });
  }
  // The server's log goes beside the takes, in a folder nothing else may have made yet.
  fs.mkdirSync(OUT, { recursive: true });
  const port = await freePort();
  const log = path.join(OUT, `server-${github}.log`);
  const fd = fs.openSync(log, "w", 0o600);
  /** @type {NodeJS.ProcessEnv} */
  const env = {
    ...process.env,
    METABROWSER_CACHE_DIR: CACHE,
    METABROWSER_CONFIG_DIR: CONFIG,
    METABROWSER_STATE_DIR: STATE,
    METABROWSER_RECORD_RECENT: "0",
    // The header shows the served folder's parent with the home folder as `~`.
    HOME: DEMO_HOME,
  };
  if (github === "live") {
    env.PATH = `${signedInGh()}${path.delimiter}${process.env.PATH}`;
  } else {
    // The failing stand-in the test suite uses, and no probe of the network when it fails.
    env.PATH = `${path.join(REPO, "tests", "no-real-gh")}${path.delimiter}${process.env.PATH}`;
    env.METABROWSER_NETWORK_PROBE = "0";
  }
  /** @type {import("node:child_process").ChildProcess} */
  let child;
  try {
    child = spawn(METAB, ["serve", CORPUS, "--no-open", "--port", String(port)], {
      cwd: DEMO_HOME,
      detached: true,
      env,
      stdio: ["ignore", fd, fd],
    });
  } finally {
    fs.closeSync(fd);
  }
  /** @type {Error | null} */
  let spawnError = null;
  child.once("error", (error) => {
    spawnError = error;
  });
  const base = `http://127.0.0.1:${port}`;
  /** @type {DemoServer} */
  const server = { child, base, port, log, github, version: "", stop: async () => {} };
  // The server runs detached, in its own process group, so nothing else stops it: its stop
  // is registered now, before anything below can throw, and not by the caller once this
  // returns.
  server.stop = onStop(() => stopServer(server));
  try {
    const deadline = Date.now() + SERVER_READY_MS;
    let complete = false;
    while (!complete && Date.now() < deadline) {
      if (spawnError !== null) {
        const cause = /** @type {Error} */ (spawnError);
        throw new Error(`metab could not start: ${cause.message}`, { cause });
      }
      if (child.exitCode !== null || child.signalCode !== null) {
        throw new Error(`metab exited: ${fs.readFileSync(log, "utf8").slice(-1500)}`);
      }
      try {
        const answer = await fetch(`${base}/api/index/progress`, {
          signal: AbortSignal.timeout(2000),
        });
        complete = (await answer.json()).complete === true;
      } catch {
        // Not listening yet.
      }
      if (!complete) {
        await pause(POLL_MS);
      }
    }
    if (!complete) {
      throw new Error(`metab did not finish its inventory in ${SERVER_READY_MS / 1000} s`);
    }
    server.version = execFileSync(METAB, ["--version"], {
      encoding: "utf8",
      timeout: SERVER_READY_MS,
    }).trim();
  } catch (error) {
    await server.stop();
    throw error;
  }
  return server;
}

/** @param {DemoServer | null | undefined} server */
export async function stopServer(server) {
  if (!server) {
    return;
  }
  const { child } = server;
  // A server that never spawned has no pid and nothing to stop.
  const alive = () =>
    child.pid !== undefined && child.exitCode === null && child.signalCode === null;
  /** @param {NodeJS.Signals} signal */
  const signalGroup = (signal) => {
    try {
      process.kill(-(/** @type {number} */ (child.pid)), signal);
    } catch {
      child.kill(signal);
    }
  };
  if (alive()) {
    signalGroup("SIGTERM");
  }
  for (let waited = 0; alive() && waited < SERVER_EXIT_MS; waited += POLL_MS) {
    await pause(POLL_MS);
  }
  if (alive()) {
    signalGroup("SIGKILL");
  }
}
