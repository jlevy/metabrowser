// Scenario to take: drive the real app with trusted input in real time, film it without a
// cursor, and keep an event track on the camera's clock. The take is never time-scaled.
//
//   node explorations/gui-demo/take.mjs [SCENARIO | --scenario FILE] [--out DIR]
//     [--backend chrome|macos] [--camera NAME] [--frame | --no-frame]
//     [--overlays | --no-overlays] [--github live|cache]
//
// The backend and camera are the scenario's `video:` block (scenarios/README.md), and a
// flag overrides the block. A camera is `none`, `jpeg` or `png` (Chrome's screencast), or
// `stepped` or `stepped-main-thread` (virtual time and a screenshot a frame; experiment 2
// only) on Chrome, and `window`, `window-frame`, or `snapshot` on macOS. A take writes
// `track.jsonl`, `frames/`, and `receipt.json` into its directory (core/track.mjs), and
// exits nonzero if a target was missing or a wait fell back to its bound.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { openBrowser } from "./backends/chrome/browser.mjs";
import { screencastCamera } from "./backends/chrome/camera-screencast.mjs";
import { steppedCamera } from "./backends/chrome/camera-virtual-time.mjs";
import { ChromeDriver, COLD_WAIT_BOUND_MS, WAIT_BOUND_MS } from "./backends/chrome/driver.mjs";
import { snapshotCamera } from "./backends/macos/camera-snapshot.mjs";
import { windowCamera } from "./backends/macos/camera-window.mjs";
import { openHost } from "./backends/macos/host.mjs";
import { loadScenario, resolveVideo, stepsFor } from "./core/scenario.mjs";
import { TRACK_VERSION, Track } from "./core/track.mjs";
import { buildCorpus, CORPUS, HERE, OUT, REPO, restoreCache, startServer } from "./corpus.mjs";
import { onStop, runBounded } from "./lifecycle.mjs";

// The bound on one whole take: its server's start, Chrome's, the steps, and the writes. A
// take of the quick scenario ran 40 to 55 s here in real time.
export const TAKE_BOUND_MS = 240000;
// In `cache` mode, cut the take's Chrome off from every host but this machine, so nothing
// in a frame depends on the network that day. The page is not told it is offline: with
// `navigator.onLine` false the Pulls tab says "Offline." and lists nothing, cache or not.
const ISOLATE = "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1";
// Where the pointer rests when a take starts, as fractions of the window: over the main
// pane, clear of the navigation pane.
const POINTER_START = [0.6, 0.45];

/** @typedef {"chrome" | "macos"} Backend */

// How often the hygiene scan reads the page's visible text while a wait or the tail runs:
// what a wait shows, a placeholder, an error, or a path, is filmed as surely as what a hold
// shows. Text on screen for less than this inside a wait can be missed. It is not set by a
// measurement: no take has timed one read, an `innerText` of the page.
const TEXT_SCAN_MS = 250;

/**
 * Run `scan` every `everyMs` while `pending` is unsettled. Settles as `pending` does,
 * after any scan in flight ends, or rejects as soon as a scan fails.
 * @template T
 * @param {Promise<T>} pending @param {() => Promise<void>} scan @param {number} everyMs
 * @returns {Promise<T>}
 */
export async function scanWhile(pending, scan, everyMs) {
  let settled = false;
  let wake = () => {};
  const done = pending.finally(() => {
    settled = true;
    wake();
  });
  const scanning = (async () => {
    while (!settled) {
      await new Promise((resolve) => {
        const timer = setTimeout(resolve, everyMs);
        wake = () => {
          clearTimeout(timer);
          resolve(undefined);
        };
      });
      if (!settled) {
        await scan();
      }
    }
  })();
  const [result] = await Promise.all([done, scanning]);
  return result;
}

/** Consecutive quiet samples, and the gap between them, that count a page as settled. */
const SETTLE_SAMPLES = 4;
const SETTLE_GAP_MS = 250;

/**
 * Setup only: wait until the page shows no busy state and the Pulls prefetch lane is idle,
 * so the kept cache holds every read this screen starts, not only the ones its wait named.
 * Otherwise a later screen's background reads are cut off as the run moves on, and a take
 * shows them loading.
 * @param {ChromeDriver} driver
 * @param {string} base
 * @returns {Promise<{ok: boolean, ms: number, busy: string[], lane: unknown}>}
 */
async function settleForSetup(driver, base) {
  const start = Date.now();
  let quiet = 0;
  /** @type {string[]} */
  let busy = [];
  /** @type {unknown} */
  let lane = null;
  while (Date.now() - start < COLD_WAIT_BOUND_MS) {
    busy = (await driver.state()).busy;
    lane = await fetch(`${base}/api/plugin/github/pulls-prefetch`)
      .then((response) => (response.ok ? response.json() : null))
      .catch(() => null);
    const report = /** @type {{running?: unknown, queued?: unknown[]} | null} */ (lane);
    const laneIdle =
      report === null || ((report.running ?? null) === null && (report.queued ?? []).length === 0);
    quiet = busy.length === 0 && laneIdle ? quiet + 1 : 0;
    if (quiet >= SETTLE_SAMPLES) {
      return { ok: true, ms: Date.now() - start, busy, lane };
    }
    await new Promise((resolve) => setTimeout(resolve, SETTLE_GAP_MS));
  }
  return { ok: false, ms: Date.now() - start, busy, lane };
}

const round = (ms) => Math.round(ms * 1000) / 1000;

/**
 * @param {string} name
 * @returns {import("./backends/chrome/camera-screencast.mjs").Camera | null}
 */
export function cameraNamed(name) {
  if (name === "none") {
    return null;
  }
  const windowed = /^window(-frame)?(?:-(png)|-q(\d+))?$/.exec(name);
  if (windowed) {
    const frame = windowed[1] !== undefined;
    return windowCamera(
      windowed[2] === "png"
        ? { frame, format: "png" }
        : { frame, format: "jpeg", quality: Number(windowed[3] ?? 90) },
    );
  }
  const snapshot = /^snapshot(?:-(png)|-q(\d+))?$/.exec(name);
  if (snapshot) {
    return snapshotCamera(
      snapshot[1] === "png"
        ? { format: "png" }
        : { format: "jpeg", quality: Number(snapshot[2] ?? 90) },
    );
  }
  if (name === "png") {
    return screencastCamera({ format: "png" });
  }
  if (name === "stepped" || name === "stepped-main-thread") {
    return steppedCamera({ mainThreadAnimations: name === "stepped-main-thread" });
  }
  const jpeg = /^jpeg(?:-q(\d+))?$/.exec(name);
  if (jpeg) {
    return screencastCamera({ format: "jpeg", quality: Number(jpeg[1] ?? 90) });
  }
  throw new Error(
    `unknown camera "${name}"; choose none, jpeg, jpeg-qN, png, stepped, or stepped-main-thread for Chrome, or window, window-frame (each with -qN or -png), snapshot, snapshot-qN, or snapshot-png for macOS`,
  );
}

/** @param {import("./core/scenario.mjs").StepData} step */
function describe(step) {
  for (const verb of /** @type {const} */ (["click", "hover", "type", "key"])) {
    if (step[verb] !== undefined) {
      return { verb, argument: step[verb] };
    }
  }
  if (step.scroll !== undefined) {
    return { verb: "scroll", argument: `${step.scroll.over} by ${step.scroll.by}` };
  }
  return { verb: "wait", argument: "" };
}

/**
 * Run one take.
 * @param {{
 *   scenario: string,
 *   out: string,
 *   backend?: Backend,
 *   camera: import("./backends/chrome/camera-screencast.mjs").Camera | null,
 *   github?: import("./corpus.mjs").GithubMode,
 *   fresh?: boolean,
 *   overlays?: boolean,
 *   log?: (line: string) => void,
 * }} options `fresh` starts from an empty cache and is the setup's; a take starts from the
 *   cache the setup kept. `backend` is what runs the app: headless Chrome, or the app's
 *   web view in the native host (backends/macos/host.mjs); the scenario's own when it is
 *   not given.
 * @returns {Promise<{ok: boolean, receipt: any}>}
 */
export async function runTake({
  scenario: file,
  out,
  backend: backendOption,
  camera,
  github = "live",
  fresh = false,
  overlays: overlaysOption,
  log = () => {},
}) {
  const loaded = loadScenario(file, { DEMO_CORPUS: CORPUS });
  const { scenario, map } = loaded;
  const backend = backendOption ?? resolveVideo(file, scenario.video).backend;
  // Whether the render draws its text overlays (scenario.mjs, `overlays`): recorded with
  // the take, which the stage and the checks read it from.
  const overlays = overlaysOption ?? resolveVideo(file, scenario.video).overlays;
  if (backend !== "chrome" && backend !== "macos") {
    throw new Error(`unknown backend "${backend}"; choose chrome or macos`);
  }
  if (path.resolve(scenario.target.open) !== CORPUS) {
    throw new Error(`${file}: target.open must be $DEMO_CORPUS, the folder corpus.mjs serves`);
  }
  const corpus = buildCorpus();
  if (!fresh && !restoreCache()) {
    throw new Error("no kept cache: run `node explorations/gui-demo/setup.mjs` once, online");
  }
  fs.rmSync(out, { force: true, recursive: true });
  fs.mkdirSync(out, { recursive: true });

  const cameraBackend = /** @type {any} */ (camera)?.backend ?? "chrome";
  if (camera !== null && cameraBackend !== backend) {
    throw new Error(`camera ${camera.name} films the ${cameraBackend} backend, not ${backend}`);
  }
  if (backend === "macos" && github === "cache") {
    throw new Error("the macos backend has no network isolation; film it with --github live");
  }
  const server = await startServer({ github });
  // Registered by startServer as it spawned the server.
  const stopTheServer = server.stop;
  const browser =
    backend === "macos"
      ? await openHost({ window: scenario.target.window })
      : await openBrowser({
          profiles: path.join(OUT, "profiles"),
          window: scenario.target.window,
          args: [...(github === "cache" ? [ISOLATE] : []), ...(camera?.chromeArgs ?? [])],
          emulateScale: camera?.emulateScale === true,
        });
  const closeBrowser = onStop(() => browser.close());
  const driver = new ChromeDriver(browser, {
    map,
    pointerSeed: scenario.pointer.seed,
    typingSeed: scenario.typing.seed,
    wpm: scenario.typing.wpm,
    // The setup's run reads from GitHub what a take reads from the cache.
    waitBoundMs: fresh ? COLD_WAIT_BOUND_MS : WAIT_BOUND_MS,
  });
  /** @type {string[]} */
  const failures = [];
  /** @type {any[]} */
  const stepResults = [];
  /** @type {Track | null} */
  let track = null;
  /** @type {any} */
  let capture = null;
  /** @type {any} */
  let clock = null;
  /** @type {any} */
  let host = null;
  try {
    await driver.install();
    await driver.open(`${server.base}/`);
    for (const reference of map.opened) {
      const opened = await driver.wait(reference, null);
      if (!opened.ok) {
        throw new Error(`open: ${reference} did not hold: ${opened.failing?.join("; ")}`);
      }
    }
    const { width, height } = scenario.target.window;
    await driver.park({
      x: Math.round(width * POINTER_START[0]),
      y: Math.round(height * POINTER_START[1]),
    });
    await driver.wait("still", null);
    clock = await driver.syncClock();
    if (camera !== null) {
      await camera.start(browser, path.join(out, "frames"), driver);
    }
    const startMs = driver.clock.pageNow();
    track = new Track(startMs);
    const steps = stepsFor(scenario, backend);
    /** Move everything logged so far, by the page and by the driver, onto the track. */
    const drain = async () => {
      const logged = await driver.drain();
      for (const { at, ...sent } of logged.sent) {
        track?.add(at, "sent", sent);
      }
      for (const { t, seen, ...input } of logged.inputs) {
        track?.add(t, "input", { ...input, seen_ms: round(seen - t) });
      }
      for (const { t, read, ...frame } of logged.frames) {
        track?.add(t, "page", { ...frame, read_ms: round(read - t) });
      }
      for (const { t, ...region } of logged.regions) {
        track?.add(t, "region", region);
      }
      for (const { t, ...busy } of logged.busy) {
        track?.add(t, "busy", busy);
      }
      for (const { t, ...fetched } of logged.fetches ?? []) {
        track?.add(t, "fetch", fetched);
      }
    };
    let lastText = "";
    /**
     * Put what a viewer could read now on the track, for the hygiene scan. The scans made
     * while a wait or the tail runs add a dump only when the text changed, so a long wait
     * does not repeat the same page into the track.
     * @param {number} step @param {string} when @param {boolean} [ifChanged]
     */
    const noteText = async (step, when, ifChanged = false) => {
      const at = driver.clock.pageNow();
      const seen = await driver.visibleText();
      const key = `${seen.title}\n${seen.text}`;
      if (ifChanged && key === lastText) {
        return;
      }
      lastText = key;
      track?.add(at, "text", { step, when, ...seen });
    };
    await drain();
    await noteText(-1, "start");
    await driver.clock.sleepUntil(driver.clock.now() + (scenario.lead_in ?? 0) * 1000);

    for (const [index, step] of steps.entries()) {
      const { verb, argument } = describe(step);
      const label = `step ${index + 1}/${steps.length} ${verb} ${argument}`.trim();
      track.add(driver.clock.pageNow(), "step", {
        step: index,
        phase: "begin",
        verb,
        argument,
        ...(step.label === undefined ? {} : { label: step.label }),
        ...(step.wait === undefined ? {} : { wait: step.wait }),
        ...(step.hold === undefined ? {} : { hold: step.hold }),
      });
      if (step.chapter !== undefined) {
        track.add(driver.clock.pageNow(), "chapter", { step: index, title: step.chapter });
      }
      if (step.caption !== undefined) {
        track.add(driver.clock.pageNow(), "caption", { step: index, text: step.caption });
      }
      if (step.zoom === "out") {
        track.add(driver.clock.pageNow(), "zoom", { step: index, out: true });
      }
      /** @type {number | null} */
      let mark = null;
      if (step.click !== undefined || step.hover !== undefined) {
        const reference = /** @type {string} */ (step.click ?? step.hover);
        const target = await driver.locate(reference);
        track.add(driver.clock.pageNow(), "target", { step: index, name: reference, ...target });
        await driver.hover(target);
        if (step.click !== undefined) {
          mark = await driver.mark();
          await driver.press();
        }
      } else if (step.key !== undefined) {
        if (step.key === "Enter" && steps[index - 1]?.type !== undefined) {
          await driver.pauseBeforeEnter();
        }
        mark = await driver.mark();
        await driver.key(step.key);
      } else if (step.type !== undefined) {
        mark = await driver.type(step.type);
      } else if (step.scroll !== undefined) {
        const target = await driver.locate(step.scroll.over);
        track.add(driver.clock.pageNow(), "target", {
          step: index,
          name: step.scroll.over,
          ...target,
        });
        await driver.hover(target);
        mark = await driver.mark();
        await driver.scroll(target.point, step.scroll.by);
      }
      // Every action is followed by a wait: the one the step names, or `settled`.
      const waitName = step.wait ?? (mark === null ? null : "settled");
      /** @type {any} */
      let result = {
        step: index,
        ...(step.label === undefined ? {} : { label: step.label }),
        verb,
        argument,
        wait: waitName,
        ok: true,
      };
      if (waitName !== null) {
        const waited = await scanWhile(
          driver.wait(waitName, mark),
          () => noteText(index, "during-wait", true),
          TEXT_SCAN_MS,
        );
        const from = waited.input;
        const since = (/** @type {number | null | undefined} */ at) =>
          from === null || at === null || at === undefined ? null : round(at - from);
        result = {
          ...result,
          ok: waited.ok,
          first_change_ms: since(waited.first_change),
          ready_ms: since(waited.ready),
          still_ms: since(waited.resolved),
          frames: waited.frames,
          ...(waited.ok ? {} : { failing: waited.failing }),
        };
        track.add(waited.resolved, "wait", result);
        if (!waited.ok) {
          failures.push(`${label}: wait ${waitName} fell back to its bound`);
        }
      }
      stepResults.push(result);
      log(`${label}${result.ready_ms == null ? "" : `  ${result.ready_ms} ms`}`);
      if (failures.length > 0) {
        break;
      }
      if (typeof step.zoom === "object") {
        const target = await driver.locate(step.zoom.to);
        track.add(driver.clock.pageNow(), "zoom", {
          step: index,
          to: step.zoom.to,
          scale: step.zoom.scale,
          rect: target.rect,
        });
      }
      await noteText(index, "after-wait");
      if (fresh) {
        const settled = await settleForSetup(driver, server.base);
        log(
          `${label}  settled in ${settled.ms} ms${settled.ok ? "" : `, still ${settled.busy.join(", ")} ${JSON.stringify(settled.lane)}`}`,
        );
      }
      if (step.hold !== undefined) {
        await driver.clock.sleepUntil(driver.clock.now() + step.hold * 1000);
        await noteText(index, "after-hold");
      }
      await drain();
      track.add(driver.clock.pageNow(), "step", { step: index, phase: "end" });
    }
    if (failures.length === 0) {
      // The tail is filmed, and a still is drawn at its end, so its text is scanned too.
      const last = steps.length - 1;
      await scanWhile(
        driver.clock.sleepUntil(driver.clock.now() + (scenario.tail ?? 0) * 1000),
        () => noteText(last, "during-tail", true),
        TEXT_SCAN_MS,
      );
      await noteText(last, "end-of-tail");
    }
    await drain();
    track.add(driver.clock.pageNow(), "end", { ok: failures.length === 0 });
  } catch (error) {
    failures.push(/** @type {Error} */ (error).message);
  } finally {
    if (failures.length > 0) {
      // What the page looked like when the take failed, for whoever fixes the scenario.
      try {
        const { data } = await browser.send("Page.captureScreenshot", { format: "png" });
        fs.writeFileSync(path.join(out, "failure.png"), Buffer.from(data, "base64"));
      } catch {
        // A browser that cannot answer has nothing to show.
      }
    }
    if (camera !== null) {
      try {
        capture = await camera.stop();
      } catch (error) {
        failures.push(`camera: ${/** @type {Error} */ (error).message}`);
      }
    }
    if (backend === "macos") {
      // Whether a person made the host's app active by clicking its window, and how much
      // of their real input it kept out of the take.
      host = await /** @type {any} */ (browser).state().catch(() => null);
    }
    await closeBrowser();
    await stopTheServer();
  }

  const relative = (/** @type {string} */ p) => path.relative(REPO, p);
  if (track !== null && capture !== null) {
    // A camera's frame times are on the wall clock, or already on the page's.
    const wallAhead = capture.clock === "page" ? 0 : (clock?.wall_ahead_ms ?? 0);
    for (const frame of capture.frames) {
      track.add(frame.wall_ms - wallAhead, "frame", {
        index: frame.index,
        file: frame.file,
        bytes: frame.bytes,
        ...(frame.sha256 === undefined ? {} : { sha256: frame.sha256 }),
        ...(frame.picture === undefined ? {} : { picture: frame.picture }),
      });
    }
    for (const bar of capture.windowFrame?.titleBars ?? []) {
      track.add(bar.wall_ms - wallAhead, "title_bar", {
        file: bar.file,
        top: capture.windowFrame?.top,
      });
    }
  }
  const duration = track === null ? 0 : (track.sorted().at(-1)?.t ?? 0);
  const receipt = {
    kind: "gui-demo.take",
    track_version: TRACK_VERSION,
    ok: failures.length === 0,
    failures,
    title: scenario.title,
    overlays,
    scenario: relative(loaded.file),
    targets: relative(loaded.mapFile),
    backend,
    window: scenario.target.window,
    seeds: { pointer: scenario.pointer.seed, typing: scenario.typing.seed },
    ...(scenario.captions === undefined ? {} : { captions: scenario.captions }),
    github,
    camera:
      camera === null
        ? { name: "none", frames: 0 }
        : {
            name: camera.name,
            real_time: camera.realTime,
            frames: capture?.frames.length ?? 0,
            width: capture?.width ?? 0,
            height: capture?.height ?? 0,
            ...(capture?.stats ?? {}),
          },
    clock:
      clock === null
        ? null
        : {
            epoch_ms: track?.epochMs ?? null,
            page_ahead_of_driver_ms: round(clock.page_ahead_ms),
            round_trip_ms: round(clock.round_trip_ms),
            wall_ahead_of_page_ms: round(clock.wall_ahead_ms),
          },
    ...(host === null ? {} : { host }),
    duration_seconds: Math.round(duration * 1000) / 1000,
    steps: stepResults,
    corpus: { commit: corpus.commit },
    tools: {
      [backend === "macos" ? "webkit" : "chrome"]: browser.version,
      metab: server.version,
      node: process.version,
    },
    machine: {
      platform: `${os.platform()} ${os.arch()}`,
      cpus: os.cpus().length,
      loadavg: os.loadavg().map((load) => Math.round(load * 100) / 100),
    },
  };
  if (track !== null) {
    const { steps: _steps, ...about } = receipt;
    track.write(path.join(out, "track.jsonl"), { ...about, t: 0, kind: "take" });
  }
  fs.writeFileSync(path.join(out, "receipt.json"), `${JSON.stringify(receipt, null, 2)}\n`);
  return { ok: receipt.ok, receipt };
}

/** The scenario a command makes when it names none: the quick click-through. */
export const DEFAULT_SCENARIO = path.join(HERE, "scenarios", "quick.md");

/**
 * Where a video's take and deliveries go, by its output name (`video.output`): the take's
 * directory, and the deliveries' path without an extension.
 * @param {string} output
 * @returns {{take: string, out: string}}
 */
export function videoPaths(output) {
  return { take: path.join(OUT, "takes", output), out: path.join(OUT, output) };
}

/**
 * The take and deliveries of the default scenario's video, as make.mjs makes it with no
 * flags: what render.mjs and verify.mjs read when they are not told.
 * @returns {{take: string, out: string}}
 */
export function defaultVideoPaths() {
  const { scenario } = loadScenario(DEFAULT_SCENARIO, { DEMO_CORPUS: CORPUS });
  return videoPaths(resolveVideo(DEFAULT_SCENARIO, scenario.video).output);
}

/** @param {string[]} argv @param {string} name @param {string} fallback */
export function option(argv, name, fallback) {
  const at = argv.indexOf(name);
  return at >= 0 && argv[at + 1] !== undefined ? argv[at + 1] : fallback;
}

/**
 * `--overlays` or `--no-overlays`, or undefined for neither: whether the video draws its
 * text overlays (scenario.mjs, `overlays`).
 * @param {string[]} argv @returns {boolean | undefined}
 */
export function overlaysFlag(argv) {
  if (argv.includes("--no-overlays")) {
    return false;
  }
  return argv.includes("--overlays") ? true : undefined;
}

/** The options that take a value, so a positional argument is not mistaken for one. */
const FLAGS_WITH_VALUE = new Set([
  "--scenario",
  "--out",
  "--backend",
  "--camera",
  "--github",
  "--take",
]);

/**
 * The first argument that is neither a flag nor a flag's value: the scenario, when a
 * command line names one that way.
 * @param {string[]} argv
 * @returns {string | undefined}
 */
export function positional(argv) {
  return argv.find((arg, at) => !arg.startsWith("--") && !FLAGS_WITH_VALUE.has(argv[at - 1]));
}

/**
 * The `video:` fields a command line overrides: `--backend`, `--camera`, `--frame` or
 * `--no-frame`, and the video's name under `outFlag` where the command makes a video
 * (make.mjs: `--out`; take.mjs's `--out` is a directory, so it passes none).
 * @param {string[]} argv @param {string} [outFlag]
 * @returns {Partial<import("./core/scenario.mjs").VideoData>}
 */
export function videoOverrides(argv, outFlag) {
  /** @type {Partial<import("./core/scenario.mjs").VideoData>} */
  const overrides = {};
  const backend = option(argv, "--backend", "");
  if (backend !== "") {
    if (backend !== "chrome" && backend !== "macos") {
      throw new Error(`unknown backend "${backend}"; choose chrome or macos`);
    }
    overrides.backend = backend;
  }
  const camera = option(argv, "--camera", "");
  if (camera !== "") {
    overrides.camera = camera;
  }
  if (argv.includes("--frame")) {
    overrides.frame = true;
  }
  if (argv.includes("--no-frame")) {
    overrides.frame = false;
  }
  const overlays = overlaysFlag(argv);
  if (overlays !== undefined) {
    overrides.overlays = overlays;
  }
  if (outFlag !== undefined && option(argv, outFlag, "") !== "") {
    overrides.output = option(argv, outFlag, "");
  }
  return overrides;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  await runBounded(TAKE_BOUND_MS, async () => {
    const argv = process.argv.slice(2);
    const file = path.resolve(positional(argv) ?? option(argv, "--scenario", DEFAULT_SCENARIO));
    const video = resolveVideo(
      file,
      loadScenario(file, { DEMO_CORPUS: CORPUS }).scenario.video,
      videoOverrides(argv),
    );
    const { ok, receipt } = await runTake({
      scenario: file,
      out: path.resolve(option(argv, "--out", videoPaths(video.output).take)),
      backend: video.backend,
      camera: cameraNamed(video.camera),
      github: option(argv, "--github", "live") === "cache" ? "cache" : "live",
      overlays: video.overlays,
      log: (line) => console.log(line),
    });
    console.log(
      `${ok ? "take ok" : "TAKE FAILED"}: ${receipt.steps.length} steps, ` +
        `${receipt.duration_seconds} s, ${receipt.camera.frames} frames (${receipt.camera.name})`,
    );
    for (const failure of receipt.failures) {
      console.error(`  ${failure}`);
    }
    if (!ok) {
      process.exitCode = 1;
    }
  });
}
