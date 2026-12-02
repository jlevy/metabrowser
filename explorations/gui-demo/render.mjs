// Take to master to deliveries.
//
//   node explorations/gui-demo/render.mjs [--take DIR] [--out PATH-WITHOUT-EXTENSION] [--workers N]
//     [--overlays | --no-overlays]
//   node explorations/gui-demo/render.mjs [--take DIR] --still FILE.png
//
// Borrowed from fdu: packages/cli-animate/src/render.ts at commit 9d6dba3c. `capture`,
// `probe`, and `deliver` are ports from TypeScript to JavaScript with JSDoc types; the
// frame loop, the ffmpeg pipe and its back-pressure, and the ffprobe fields are the
// original's. What a port to this repository had to change:
//
// - Chrome is this repository's own DevTools session (backends/chrome/browser.mjs), not
//   playwright-core, which the repository does not install.
// - The stage shows a take (core/composition.mjs writes its data), not a terminal cast, so
//   there is no font check and the stage's size is known before the page loads.
// - After each seek the loop also keeps the stage's `describe`, for `verify.mjs`.
// - The stage server, atomic writes, and tool lookup are a few local lines, where
//   cli-animate has modules (server.ts, fsutil.ts, tools.ts).
// - `probe` throws when ffprobe fails or passes its bound, where the original returned no
//   fields.
//
// Capture happens once, into a lossless RGB master: the frame at time t is the stage's
// drawing after seeking to t, so no frame depends on how fast this machine renders. Every
// delivery is then derived from the master by ffmpeg, so `verify`, which reads the
// master, checks the same frames every delivery shows. Borrowed code is folded back into
// cli-animate when the core is extracted (see README.md, "Borrowed Files").
import { execFileSync, spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { openBrowser } from "./backends/chrome/browser.mjs";
import { composeStage } from "./core/composition.mjs";
import { stageSize } from "./core/overlays.mjs";
import { profile as getProfile, masterArgs } from "./core/profiles.mjs";
import { HERE, OUT, REPO } from "./corpus.mjs";
import { onStop, runBounded } from "./lifecycle.mjs";
import { defaultVideoPaths, option, overlaysFlag } from "./take.mjs";

// The bound on one render: about 900 screenshots of a 2560x1960 stage at 0.15 to 0.3 s
// each, and three encodes. A render of the quick scenario took 4 to 6 minutes here.
export const RENDER_BOUND_MS = 900000;
// The bound on one ffprobe of a delivery, or on `ffmpeg -version`: an ffprobe of the
// quick-macos-frame web MP4 took 0.09 s here at a load average of 11 (2026-12-01).
const PROBE_BOUND_MS = 30000;
// The output's frames a second: a 60 Hz display's, and the rate Chrome draws the app at.
const FPS = 60;
// Seconds the last frame is held after the take ends. The scenario's own `tail` is already
// in the take; this only keeps a player from cutting the last frame short.
const HOLD_END = 0.5;
// Chrome windows that draw and screenshot the stage at once. Measurement, quick-window-frame
// (846 screenshots of a 2560x2024 stage, 10 cores, load average 20 to 60 from other work):
// one PNG screenshot took 0.23 s of the 0.30 s each frame cost, so the capture spent 198 of
// 260 s there, in Chrome's PNG encode (a JPEG at quality 100 took 0.13 s, but the master is
// lossless). A frame's picture depends only on its time, so windows draw different frames
// in parallel and the pipe to ffmpeg still gets them in order. See `workers` in the
// receipt's `phase_seconds` for a render's own split.
const RENDER_WORKERS = 4;
// Pictures a worker may hold ahead of the frame being written, so the PNGs held (about
// 1.8 MB each at this stage size) stay a few tens of MB.
const LOOKAHEAD_PER_WORKER = 3;

const TYPES = /** @type {Record<string, string>} */ ({
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".mjs": "text/javascript; charset=utf-8",
  ".json": "application/json",
  ".jpg": "image/jpeg",
  ".png": "image/png",
});

/**
 * Serve the stage page, the modules it imports, and one take, on a port of this machine.
 * @param {string} takeDir
 * @returns {Promise<{url: string, close: () => Promise<void>}>}
 */
export function startStageServer(takeDir) {
  const roots = /** @type {[string, string][]} */ ([
    ["/take/", takeDir],
    ["/core/", path.join(HERE, "core")],
    ["/", path.join(HERE, "stage")],
  ]);
  const server = http.createServer((request, response) => {
    const asked = decodeURIComponent(new URL(request.url ?? "/", "http://stage").pathname);
    const [prefix, root] = roots.find(([start]) => asked.startsWith(start)) ?? roots[2];
    const file = path.join(root, asked.slice(prefix.length));
    if (!file.startsWith(root) || !fs.existsSync(file) || !fs.statSync(file).isFile()) {
      response.writeHead(404).end("not found");
      return;
    }
    response.writeHead(200, {
      "content-type": TYPES[path.extname(file)] ?? "application/octet-stream",
      "cache-control": "no-store",
    });
    fs.createReadStream(file).pipe(response);
  });
  return new Promise((resolve) => {
    server.listen(0, "127.0.0.1", () => {
      const address = /** @type {import("node:net").AddressInfo} */ (server.address());
      resolve({
        url: `http://127.0.0.1:${address.port}`,
        close: () => new Promise((done) => server.close(() => done())),
      });
    });
  });
}

/**
 * @typedef {{
 *   master: string, fps: number, scale: number, width: number, height: number,
 *   frames: number, screenshots: number, take_duration_seconds: number,
 *   capture_seconds: number, chromium: string, phase_seconds: Record<string, number>,
 * }} Capture
 * @typedef {{codec?: string, profile?: string, level?: string, pix_fmt?: string,
 *   color_space?: string, color_transfer?: string, color_primaries?: string}} StreamInfo
 */

/**
 * @param {import("node:child_process").ChildProcess} child @param {string} what
 * @returns {Promise<void>}
 */
function exited(child, what) {
  return new Promise((resolve, reject) => {
    child.on("error", reject);
    child.on("close", (code) =>
      code === 0 ? resolve() : reject(new Error(`${what} exited with status ${String(code)}`)),
    );
  });
}

/**
 * A child that frames are written to on its stdin, with back-pressure: ffmpeg reading the
 * capture's pictures.
 * @param {string} command @param {string[]} args @param {string} what its name in errors
 */
export function framePipe(command, args, what) {
  const child = spawn(command, args, { stdio: ["pipe", "inherit", "inherit"] });
  // If the child dies, report its exit status rather than a broken pipe.
  /** @type {Error | undefined} */
  let failed;
  const done = exited(child, what).catch((error) => {
    failed = error;
  });
  const stdin = /** @type {import("node:stream").Writable} */ (child.stdin);
  stdin.on("error", () => undefined);
  return {
    child,
    /** @param {Buffer} frame @returns {Promise<void>} */
    send(frame) {
      if (failed) {
        return Promise.reject(failed);
      }
      return new Promise((resolve) => {
        if (stdin.write(frame)) {
          resolve();
          return;
        }
        const settle = () => {
          stdin.off("drain", settle);
          stdin.off("close", settle);
          resolve();
        };
        stdin.on("drain", settle);
        stdin.on("close", settle);
      });
    },
    /** End the input, wait for the child to exit, and throw if it failed. */
    async finish() {
      stdin.end();
      await done;
      if (failed) {
        throw failed;
      }
    },
    /**
     * Stop the child at once. A capture that fails in its frame loop leaves ffmpeg reading
     * stdin, and an open pipe keeps this process alive until RENDER_BOUND_MS.
     */
    async abort() {
      stdin.destroy();
      child.kill("SIGKILL");
      await done;
    },
  };
}

/**
 * Capture a take into a lossless RGB master at `masterPath`.
 * @param {string} takeDir @param {string} masterPath
 * @param {{fps?: number, holdEnd?: number, workers?: number, overlays?: boolean, onProgress?: (done: number, total: number) => void}} [options]
 * @returns {Promise<Capture & {composite: object[]}>}
 */
export async function capture(takeDir, masterPath, options = {}) {
  const composeStarted = performance.now();
  const data = composeStage(takeDir, { overlays: options.overlays });
  const composeSeconds = (performance.now() - composeStarted) / 1000;
  fs.writeFileSync(path.join(takeDir, "stage.json"), `${JSON.stringify(data)}\n`);
  const fps = options.fps ?? 60;
  const { scale } = data.window;
  const size = stageSize(data);
  const workerCount = Math.max(1, options.workers ?? RENDER_WORKERS);

  const server = await startStageServer(takeDir);
  const closeServer = onStop(server.close);
  /** @type {import("./backends/chrome/browser.mjs").Browser[]} */
  const browsers = [];
  const closeBrowsers = onStop(async () => {
    await Promise.all(browsers.map((browser) => browser.close()));
  });
  const started = performance.now();
  fs.mkdirSync(path.dirname(masterPath), { recursive: true });
  const temporary = `${masterPath}.partial.mp4`;
  /** @type {ReturnType<typeof framePipe> | null} */
  let pipe = null;
  try {
    /** Open one Chrome on the stage and wait for it to load. */
    const openStage = async () => {
      const browser = await openBrowser({
        profiles: path.join(OUT, "profiles"),
        window: { ...size, scale, theme: "light" },
      });
      browsers.push(browser);
      await browser.send("Page.navigate", {
        url: `${server.url}/stage.html?mode=capture&fps=${fps}`,
      });
      const loaded = Date.now() + 30000;
      while (!(await browser.evaluate("'stageReady' in window || 'stageError' in window"))) {
        if (Date.now() > loaded) {
          throw new Error("the stage did not load in 30 s");
        }
        await new Promise((resolve) => setTimeout(resolve, 50));
      }
      const failure = await browser.evaluate("window.stageError");
      if (failure) {
        throw new Error(`stage failed: ${failure}`);
      }
      return browser;
    };
    const [first] = await Promise.all(Array.from({ length: workerCount }, openStage));
    const stage = await first.evaluate(
      "({ size: window.stage.size, duration: window.stage.duration, eventTimes: window.stage.eventTimes })",
    );
    if (stage.size.width !== size.width || stage.size.height !== size.height) {
      throw new Error(`the stage is ${stage.size.width}x${stage.size.height}, not the window`);
    }

    const total = Math.ceil((stage.duration + (options.holdEnd ?? HOLD_END)) * fps);
    // Which output frames draw a new picture: the first, and each the stage's state
    // changes at. The rest repeat the frame before.
    /** @type {{frame: number, t: number}[]} */
    const jobs = [];
    /** @type {number[]} the job each output frame shows, or -1 before the first */
    const jobOf = [];
    for (let i = 0, cursor = 0; i < total; i++) {
      const t = Math.min(i / fps, stage.duration);
      let changed = jobs.length === 0;
      while (cursor < stage.eventTimes.length && stage.eventTimes[cursor] <= t) {
        cursor++;
        changed = true;
      }
      if (changed) {
        jobs.push({ frame: i, t });
      }
      jobOf.push(jobs.length - 1);
    }

    pipe = framePipe(
      "ffmpeg",
      // biome-ignore format: the pipe's arguments in one row, as in the original
      ["-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", String(fps), "-i", "-", ...masterArgs(fps), "-r", String(fps), temporary],
      "ffmpeg",
    );
    const { send } = pipe;

    const phase = { seek: 0, screenshot: 0, send: 0 };
    /** @type {{picture: Promise<{drawn: object, png: Buffer}>, resolve: Function, reject: Function}[]} */
    const pictures = jobs.map(() => {
      /** @type {any} */
      const slot = {};
      slot.picture = new Promise((resolve, reject) => {
        slot.resolve = resolve;
        slot.reject = reject;
      });
      slot.picture.catch(() => undefined);
      return slot;
    });
    // Workers take jobs in order and stay within LOOKAHEAD of the one being written, which
    // bounds the PNGs held in memory.
    let nextJob = 0;
    let written = 0;
    let stopped = false;
    /** @type {(() => void)[]} */
    let waiting = [];
    const wake = () => {
      const woken = waiting;
      waiting = [];
      for (const resume of woken) {
        resume();
      }
    };
    /** @param {import("./backends/chrome/browser.mjs").Browser} browser */
    const work = async (browser) => {
      while (!stopped && nextJob < jobs.length) {
        const job = nextJob++;
        while (!stopped && job - written >= workerCount * LOOKAHEAD_PER_WORKER) {
          await new Promise((resume) => waiting.push(/** @type {() => void} */ (resume)));
        }
        try {
          const seekStarted = performance.now();
          const drawn = await browser.evaluate(
            `window.stage.seek(${jobs[job].t}).then(() => window.stage.describe())`,
          );
          const shotStarted = performance.now();
          const shot = await browser.send("Page.captureScreenshot", {
            format: "png",
            optimizeForSpeed: true,
          });
          phase.seek += shotStarted - seekStarted;
          phase.screenshot += performance.now() - shotStarted;
          pictures[job].resolve({ drawn, png: Buffer.from(shot.data, "base64") });
        } catch (error) {
          // Every picture still owed fails with this one, so the writer does not wait on a
          // job no worker will take.
          stopped = true;
          for (const slot of pictures) {
            slot.reject(error);
          }
          wake();
          return;
        }
      }
    };
    const workers = browsers.map(work);

    /** @type {Buffer | undefined} */
    let frame;
    /** @type {object[]} */
    const composite = [];
    let shownJob = -1;
    for (let i = 0; i < total; i++) {
      if (jobOf[i] !== shownJob) {
        shownJob = jobOf[i];
        const { drawn, png } = await pictures[shownJob].picture;
        composite.push({ frame: i, t: jobs[shownJob].t, ...drawn });
        frame = png;
        written = shownJob;
        wake();
      }
      const sendStarted = performance.now();
      await send(/** @type {Buffer} */ (frame));
      phase.send += performance.now() - sendStarted;
      if (i % fps === 0) {
        options.onProgress?.(i, total);
      }
    }
    await Promise.all(workers);
    const drainStarted = performance.now();
    await pipe.finish();
    const drainSeconds = (performance.now() - drainStarted) / 1000;
    fs.renameSync(temporary, masterPath);
    const round1 = (/** @type {number} */ ms) => Math.round(ms / 100) / 10;
    return {
      master: masterPath,
      fps,
      scale,
      width: stage.size.width * scale,
      height: stage.size.height * scale,
      frames: total,
      screenshots: jobs.length,
      take_duration_seconds: stage.duration,
      capture_seconds: Math.round(performance.now() - started) / 1000,
      // Where the capture's time went, in seconds. `seek` and `screenshot` are summed over
      // the workers, so they exceed the wall time when the workers overlap.
      phase_seconds: {
        compose: Math.round(composeSeconds * 10) / 10,
        workers: workerCount,
        seek: round1(phase.seek),
        screenshot: round1(phase.screenshot),
        send_to_ffmpeg: round1(phase.send),
        encode_drain: Math.round(drainSeconds * 10) / 10,
      },
      chromium: first.version,
      composite,
    };
  } catch (error) {
    // ffmpeg is still reading stdin when the frame loop throws (`abort`).
    await pipe?.abort();
    fs.rmSync(temporary, { force: true });
    throw error;
  } finally {
    await closeBrowsers();
    await closeServer();
  }
}

/**
 * Codec, level, and colour tags of the first video stream, as ffprobe reports them.
 * Throws when ffprobe fails or runs past PROBE_BOUND_MS.
 * @param {string} videoPath
 * @returns {StreamInfo}
 */
export function probe(videoPath) {
  const result = spawnSync(
    "ffprobe",
    // biome-ignore format: ffprobe's arguments in one row, as in the original
    ["-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name,profile,level,pix_fmt,color_space,color_transfer,color_primaries", "-of", "json", videoPath],
    { encoding: "utf8", timeout: PROBE_BOUND_MS },
  );
  if (result.status !== 0) {
    throw new Error(
      `ffprobe could not read ${videoPath}: ${(result.stderr ?? "").trim() || String(result.error ?? result.signal)}`,
    );
  }
  const stream = JSON.parse(result.stdout || "{}").streams?.[0] ?? {};
  const level =
    typeof stream.level === "number" && stream.level > 0
      ? (stream.level / 10).toFixed(1)
      : undefined;
  const pick = (/** @type {string} */ key) =>
    typeof stream[key] === "string" ? stream[key] : undefined;
  /** @type {Record<string, string>} */
  const info = {};
  for (const [key, value] of [
    ["codec", pick("codec_name")],
    ["profile", pick("profile")],
    ["level", level],
    ["pix_fmt", pick("pix_fmt")],
    ["color_space", pick("color_space")],
    ["color_transfer", pick("color_transfer")],
    ["color_primaries", pick("color_primaries")],
  ]) {
    if (value !== undefined) {
      info[/** @type {string} */ (key)] = value;
    }
  }
  return info;
}

/**
 * Derive a delivery from the master with ffmpeg.
 * @param {Capture} captured @param {string} videoPath
 * @param {import("./core/profiles.mjs").ProfileName} profileName
 * @returns {Promise<string[]>}
 */
export async function deliver(captured, videoPath, profileName) {
  const chosen = getProfile(profileName);
  const args = chosen.deriveArgs({
    width: captured.width,
    height: captured.height,
    fps: captured.fps,
    scale: captured.scale,
  });
  fs.mkdirSync(path.dirname(videoPath), { recursive: true });
  const temporary = `${videoPath}.partial${chosen.extension}`;
  try {
    const child = spawn(
      "ffmpeg",
      ["-y", "-loglevel", "error", "-i", captured.master, ...args, temporary],
      { stdio: ["ignore", "inherit", "inherit"] },
    );
    await exited(child, "ffmpeg");
    fs.renameSync(temporary, videoPath);
  } catch (error) {
    fs.rmSync(temporary, { force: true });
    throw error;
  }
  return args;
}

/**
 * Capture a take and deliver the web MP4 and the GIF, each with a receipt beside it:
 * `demo.mp4` → `demo.mp4.json`, as cli-animate names them.
 * @param {string} takeDir @param {string} out the deliveries' path, without an extension
 * @param {(line: string) => void} [log] @param {number} [workers] Chrome windows, if not
 *   `RENDER_WORKERS`
 */
export async function render(
  takeDir,
  out,
  log = () => {},
  workers = undefined,
  overlays = undefined,
) {
  const master = `${out}.master.mp4`;
  const { composite, ...captured } = await capture(takeDir, master, {
    fps: FPS,
    workers,
    overlays,
    onProgress: (done, total) => {
      if (done % (FPS * 5) === 0) {
        log(`  captured ${Math.round(done / FPS)} of ${Math.round(total / FPS)} s`);
      }
    },
  });
  fs.writeFileSync(
    `${out}.composite.jsonl`,
    `${composite.map((line) => JSON.stringify(line)).join("\n")}\n`,
  );
  const ffmpeg = execFileSync("ffmpeg", ["-version"], {
    encoding: "utf8",
    timeout: PROBE_BOUND_MS,
  }).split("\n")[0];
  const relative = (/** @type {string} */ file) => path.relative(REPO, file);
  // The deliveries read the master and nothing else, so they encode at once: the web MP4
  // (x264 `slow`, 42 s here) and the GIF (19 s) took 61 s one after the other, and the
  // slower of the two is the wait when they overlap.
  const wanted =
    /** @type {[import("./core/profiles.mjs").ProfileName, string, string[] | null][]} */ ([
      ["master", master, masterArgs(captured.fps)],
      ["web", `${out}.mp4`, null],
      ["gif", `${out}.gif`, null],
    ]);
  const made = await Promise.all(
    wanted.map(async ([name, video, args]) => {
      const encoding = performance.now();
      const encoderArgs = args ?? (await deliver(captured, video, name));
      if (args === null) {
        log(`  ${name} encoded in ${Math.round((performance.now() - encoding) / 100) / 10} s`);
      }
      const receipt = {
        kind: "gui-demo.render",
        video: relative(video),
        take: relative(takeDir),
        profile: name,
        bytes: fs.statSync(video).size,
        capture: { ...captured, master: relative(master) },
        encoder_args: encoderArgs,
        stream: probe(video),
        tools: { chromium: captured.chromium, ffmpeg, node: process.version },
      };
      fs.writeFileSync(`${video}.json`, `${JSON.stringify(receipt, null, 2)}\n`);
      return /** @type {const} */ ([name, video, receipt]);
    }),
  );
  /** @type {Record<string, any>} */
  const receipts = {};
  for (const [name, video, receipt] of made) {
    receipts[name] = receipt;
    log(`  ${name}: ${relative(video)} (${(receipt.bytes / 1e6).toFixed(1)} MB)`);
  }
  return receipts;
}

/**
 * A still: the take's last moment drawn once, the window alone on a transparent background
 * with room for its shadow (stage.html, `still=1`), as a PNG at the window's scale.
 * @param {string} takeDir @param {string} file the PNG to write
 * @returns {Promise<{file: string, width: number, height: number, bytes: number}>}
 */
export async function renderStill(takeDir, file) {
  const data = composeStage(takeDir);
  fs.writeFileSync(path.join(takeDir, "stage.json"), `${JSON.stringify(data)}\n`);
  const size = stageSize(data, { still: true });
  const server = await startStageServer(takeDir);
  const closeServer = onStop(server.close);
  /** @type {import("./backends/chrome/browser.mjs").Browser | null} */
  let browser = null;
  try {
    browser = await openBrowser({
      profiles: path.join(OUT, "profiles"),
      window: { ...size, scale: data.window.scale, theme: "light" },
    });
    await browser.send("Emulation.setDefaultBackgroundColorOverride", {
      color: { r: 0, g: 0, b: 0, a: 0 },
    });
    await browser.send("Page.navigate", { url: `${server.url}/stage.html?mode=capture&still=1` });
    const loaded = Date.now() + 30000;
    while (!(await browser.evaluate("'stageReady' in window || 'stageError' in window"))) {
      if (Date.now() > loaded) {
        throw new Error("the stage did not load in 30 s");
      }
      await new Promise((resolve) => setTimeout(resolve, 50));
    }
    const failure = await browser.evaluate("window.stageError");
    if (failure) {
      throw new Error(`stage failed: ${failure}`);
    }
    const drawn = await browser.evaluate("window.stage.size");
    if (drawn.width !== size.width || drawn.height !== size.height) {
      throw new Error(
        `the stage is ${drawn.width}x${drawn.height}, not ${size.width}x${size.height}`,
      );
    }
    await browser.evaluate("window.stage.seek(window.stage.duration)");
    const { data: png } = await browser.send("Page.captureScreenshot", { format: "png" });
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, Buffer.from(png, "base64"));
  } finally {
    await browser?.close();
    await closeServer();
  }
  return {
    file,
    width: size.width * data.window.scale,
    height: size.height * data.window.scale,
    bytes: fs.statSync(file).size,
  };
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  await runBounded(RENDER_BOUND_MS, async () => {
    const argv = process.argv.slice(2);
    const defaults = defaultVideoPaths();
    const takeDir = path.resolve(option(argv, "--take", defaults.take));
    const stillFile = option(argv, "--still", "");
    if (stillFile !== "") {
      const made = await renderStill(takeDir, path.resolve(stillFile));
      console.log(
        `still: ${path.relative(REPO, made.file)} (${made.width}x${made.height}, ` +
          `${(made.bytes / 1e6).toFixed(2)} MB)`,
      );
      return;
    }
    const out = path.resolve(option(argv, "--out", defaults.out));
    console.log(`rendering ${path.relative(REPO, takeDir)}`);
    const workers = option(argv, "--workers", "");
    await render(
      takeDir,
      out,
      (line) => console.log(line),
      workers === "" ? undefined : Number(workers),
      overlaysFlag(argv),
    );
  });
}
