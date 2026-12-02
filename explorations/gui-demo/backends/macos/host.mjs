// The native backend's host: the WebKit gate's window (apps/macos/webkit-gate/driver),
// started in its `drive` mode, holding the app's own web view class built from the app's
// configuration. It moves no real pointer, needs no permission, and never takes focus from
// whatever the person is doing: input is NSEvents the host hands its own web view and
// window (Drive.swift), and its camera is `WKWebView.takeSnapshot`.
//
// It answers the same `send` and `evaluate` the Chrome backend's browser does, for the
// DevTools methods the driver calls (`TRANSLATED`), so one driver serves both backends and
// the backend is only the transport.
import { execFile, spawn } from "node:child_process";
import path from "node:path";
import readline from "node:readline";
import { promisify } from "node:util";
import { REPO } from "../../corpus.mjs";

const APP = path.join(REPO, "apps", "macos");
// The bound on one command. A snapshot of a 2x window returned in 15 to 96 ms here, at a
// load average of 40 on 10 cores; the first navigation took under 2 s.
export const HOST_BOUND_MS = 15000;
// How long the host has to show its window and say it is ready, a cold launch included.
const READY_BOUND_MS = 30000;
// The bound on each `swift build` that starting the host runs: SwiftPM waits without end
// on the package's `.build` lock while another build holds it. It is not set by a
// measurement, since none of this build is recorded here; it stays under TAKE_BOUND_MS
// (take.mjs, 240 s), which the build runs inside.
const BUILD_BOUND_MS = 180000;

const run = promisify(execFile);

// The Mac virtual key code of each key the driver presses, by its DevTools `code`, and what
// the key types with no modifier held (Carbon's kVK_ constants, HIToolbox/Events.h).
/** @type {Record<string, [number, string]>} */
const KEYS = {
  KeyA: [0x00, "a"],
  KeyS: [0x01, "s"],
  KeyD: [0x02, "d"],
  KeyF: [0x03, "f"],
  KeyH: [0x04, "h"],
  KeyG: [0x05, "g"],
  KeyZ: [0x06, "z"],
  KeyX: [0x07, "x"],
  KeyC: [0x08, "c"],
  KeyV: [0x09, "v"],
  KeyB: [0x0b, "b"],
  KeyQ: [0x0c, "q"],
  KeyW: [0x0d, "w"],
  KeyE: [0x0e, "e"],
  KeyR: [0x0f, "r"],
  KeyY: [0x10, "y"],
  KeyT: [0x11, "t"],
  Digit1: [0x12, "1"],
  Digit2: [0x13, "2"],
  Digit3: [0x14, "3"],
  Digit4: [0x15, "4"],
  Digit6: [0x16, "6"],
  Digit5: [0x17, "5"],
  Equal: [0x18, "="],
  Digit9: [0x19, "9"],
  Digit7: [0x1a, "7"],
  Minus: [0x1b, "-"],
  Digit8: [0x1c, "8"],
  Digit0: [0x1d, "0"],
  BracketRight: [0x1e, "]"],
  KeyO: [0x1f, "o"],
  KeyU: [0x20, "u"],
  BracketLeft: [0x21, "["],
  KeyI: [0x22, "i"],
  KeyP: [0x23, "p"],
  Enter: [0x24, "\r"],
  KeyL: [0x25, "l"],
  KeyJ: [0x26, "j"],
  Quote: [0x27, "'"],
  KeyK: [0x28, "k"],
  Semicolon: [0x29, ";"],
  Backslash: [0x2a, "\\"],
  Comma: [0x2b, ","],
  Slash: [0x2c, "/"],
  KeyN: [0x2d, "n"],
  KeyM: [0x2e, "m"],
  Period: [0x2f, "."],
  Tab: [0x30, "\t"],
  Space: [0x31, " "],
  Backquote: [0x32, "`"],
  Escape: [0x35, "\u001b"],
  // AppKit's function-key characters, NSLeftArrowFunctionKey and its neighbours.
  ArrowLeft: [0x7b, ""],
  ArrowRight: [0x7c, ""],
  ArrowDown: [0x7d, ""],
  ArrowUp: [0x7e, ""],
};
const SHIFT = 8;

/**
 * Run `swift build` on the app package with `args`, under BUILD_BOUND_MS, and return its
 * output; throw, saying why, if it fails or runs past the bound.
 * @param {string[]} args
 * @returns {Promise<string>}
 */
async function swiftBuild(args) {
  try {
    const { stdout } = await run("swift", ["build", "--package-path", APP, ...args], {
      encoding: "utf8",
      maxBuffer: 64 * 1024 * 1024,
      timeout: BUILD_BOUND_MS,
    });
    return stdout;
  } catch (error) {
    const failed = /** @type {Error & {stdout?: string, stderr?: string, killed?: boolean}} */ (
      error
    );
    const why = failed.killed
      ? `not done in ${BUILD_BOUND_MS / 1000} s; another build may hold the package's .build lock`
      : failed.stderr || failed.stdout || failed.message;
    throw new Error(`swift build ${args.join(" ")} failed:\n${why}`, { cause: error });
  }
}

/** Build the host, the app package's WebKitDriver target, and return its path. */
export async function buildHost() {
  await swiftBuild(["--product", "WebKitDriver"]);
  const bin = (await swiftBuild(["--show-bin-path"])).trim();
  if (bin === "") {
    throw new Error("swift build --show-bin-path printed no path");
  }
  return path.join(bin, "WebKitDriver");
}

// System settings the host's frames would otherwise take from whichever Mac films them,
// pinned for this process alone as argument-domain defaults, so a video comes out the same
// on any machine: the blue accent and the coloured traffic lights macOS ships with, where a
// Mac set to Graphite draws them grey.
const PINNED_DEFAULTS = ["-AppleAccentColor", "4", "-AppleAquaColorVariant", "1"];

/**
 * @typedef {import("../chrome/browser.mjs").Browser & {
 *   ready: any, film: (options: Record<string, unknown>) => Promise<void>,
 *   stopFilm: () => Promise<any>, state: () => Promise<any>,
 *   capture: (options: Record<string, unknown>) => Promise<any>,
 *   stopCapture: () => Promise<any>}} Host
 */

/**
 * Start the host with a window of the scenario's size and theme.
 * @param {{window: import("../chrome/browser.mjs").DemoWindow}} options
 * @returns {Promise<Host>}
 */
export async function openHost({ window }) {
  return connectHost(await buildHost(), { window });
}

/**
 * Start the host binary at `binary` and speak its line protocol (Drive.swift).
 * @param {string} binary @param {{window: import("../chrome/browser.mjs").DemoWindow}} options
 * @returns {Promise<Host>}
 */
export async function connectHost(binary, { window }) {
  const child = spawn(
    binary,
    ["drive", "about:blank", `${window.width}x${window.height}`, window.theme, ...PINNED_DEFAULTS],
    { stdio: ["pipe", "pipe", "inherit"] },
  );
  let nextId = 0;
  /** @type {Map<number, {resolve: (value: any) => void, reject: (error: Error) => void}>} */
  const pending = new Map();
  /** @type {(event: any) => void} */
  let onReady = () => {};
  /** @type {(error: Error) => void} */
  let notReady = () => {};
  const readyEvent = new Promise((resolve, reject) => {
    onReady = resolve;
    notReady = reject;
  });
  /** @type {Error | null} why the host takes no more commands, once it does not */
  let broken = null;
  /**
   * Fail the ready event and every command waiting, and refuse the commands after them, so
   * the take fails through its usual stop path rather than an uncaught error or a bound.
   * @param {Error} error
   */
  const fail = (error) => {
    if (broken !== null) {
      return;
    }
    broken = error;
    notReady(error);
    for (const { reject } of pending.values()) {
      reject(error);
    }
    pending.clear();
  };
  const readyTimer = setTimeout(
    () => fail(new Error(`the host was not ready in ${READY_BOUND_MS} ms`)),
    READY_BOUND_MS,
  );
  readyEvent.then(
    () => clearTimeout(readyTimer),
    () => clearTimeout(readyTimer),
  );
  // A binary that cannot start (ENOENT), and a write to a host that stopped reading (EPIPE),
  // arrive as `error` events, which with no listener end this process unstopped.
  child.on("error", (error) =>
    fail(new Error(`the host failed: ${error.message}`, { cause: error })),
  );
  child.stdin?.on("error", (error) =>
    fail(new Error(`the host's input failed: ${error.message}`, { cause: error })),
  );
  child.on("exit", (code, signal) => {
    fail(new Error(`the host exited (${code ?? signal})`));
  });
  readline.createInterface({ input: /** @type {any} */ (child.stdout) }).on("line", (line) => {
    /** @type {any} */
    let message;
    try {
      message = JSON.parse(line);
    } catch {
      return;
    }
    if (message.event === "ready") {
      onReady(message);
      return;
    }
    if (message.id === undefined || message.id === null) {
      // An error the host could not tie to a command (Drive.swift, `command`): a line whose
      // id it could not read. The command that sent it would wait out its bound.
      if (message.ok === false) {
        fail(new Error(`the host could not read a command: ${message.error}`));
      }
      return;
    }
    const waiting = pending.get(message.id);
    if (waiting !== undefined) {
      pending.delete(message.id);
      if (message.ok) {
        waiting.resolve(message.value);
      } else {
        waiting.reject(new Error(message.error));
      }
    }
  });

  /** @param {Record<string, unknown>} command @param {number} [boundMs] */
  const command = (command, boundMs = HOST_BOUND_MS) => {
    if (broken !== null) {
      return Promise.reject(broken);
    }
    const id = ++nextId;
    return new Promise((resolve, reject) => {
      const bound = setTimeout(() => {
        pending.delete(id);
        reject(new Error(`${command.op}: no answer from the host in ${boundMs} ms`));
      }, boundMs);
      pending.set(id, {
        resolve: (value) => {
          clearTimeout(bound);
          resolve(value);
        },
        reject: (error) => {
          clearTimeout(bound);
          reject(error);
        },
      });
      child.stdin?.write(`${JSON.stringify({ id, ...command })}\n`);
    });
  };

  /** The DevTools methods the driver and the take call, as host commands. */
  const TRANSLATED = {
    /** @param {any} p */
    "Page.addScriptToEvaluateOnNewDocument": (p) => command({ op: "addScript", source: p.source }),
    /** @param {any} p */
    "Page.navigate": (p) => command({ op: "navigate", url: p.url }),
    /** @param {any} p */
    "Page.captureScreenshot": async () => ({ data: await command({ op: "screenshot" }) }),
    /** @param {any} p */
    "Input.dispatchMouseEvent": (p) =>
      p.type === "mouseWheel"
        ? command({ op: "wheel", x: p.x, y: p.y, deltaY: p.deltaY })
        : command({
            op: "mouse",
            type: { mouseMoved: "moved", mousePressed: "down", mouseReleased: "up" }[
              /** @type {string} */ (p.type)
            ],
            x: p.x,
            y: p.y,
          }),
    /** @param {any} p */
    "Input.dispatchKeyEvent": (p) => {
      const key = KEYS[p.code];
      if (key === undefined) {
        throw new Error(`no Mac key code for ${p.code}`);
      }
      const shift = ((p.modifiers ?? 0) & SHIFT) !== 0;
      return command({
        op: "key",
        type: p.type === "keyUp" ? "up" : "down",
        keyCode: key[0],
        characters: p.text ?? (p.key.length === 1 ? p.key : key[1]),
        ignoring: key[1],
        shift,
      });
    },
  };

  /** @param {string} method @param {Record<string, unknown>} [params] */
  const send = async (method, params = {}) => {
    const translate = /** @type {Record<string, (p: any) => Promise<any>>} */ (TRANSLATED)[method];
    if (translate === undefined) {
      throw new Error(`the native host has no ${method}`);
    }
    return translate(params);
  };
  /** @param {string} expression @param {number} [boundMs] */
  const evaluate = async (expression, boundMs = HOST_BOUND_MS) => {
    const text = await command({ op: "eval", expression }, boundMs);
    return text === null ? undefined : JSON.parse(text);
  };
  const close = async () => {
    // A host that never started has no pid, and one that exited has nothing to stop.
    if (child.pid === undefined || child.exitCode !== null || child.signalCode !== null) {
      return;
    }
    child.stdin?.end();
    const gone = new Promise((resolve) => child.once("exit", resolve));
    const late = setTimeout(() => child.kill("SIGKILL"), 5000);
    await gone;
    clearTimeout(late);
  };
  try {
    const ready = await readyEvent;
    const engine = ready.engine;
    return {
      send,
      on: () => {},
      evaluate,
      close,
      version: `WKWebView ${engine.webkit_bundle_version} on macOS ${engine.macos}`,
      window,
      ready,
      film: (options) => command({ op: "film", ...options }),
      stopFilm: () => command({ op: "stopFilm" }, 60000),
      state: () => command({ op: "state" }),
      capture: (options) => command({ op: "capture", ...options }),
      stopCapture: () => command({ op: "stopCapture" }, 60000),
    };
  } catch (error) {
    child.kill("SIGKILL");
    throw error;
  }
}
