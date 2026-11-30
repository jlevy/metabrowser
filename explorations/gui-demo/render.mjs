// Take to master to deliveries.
//
//   node explorations/gui-demo/render.mjs [--take DIR] [--out PATH-WITHOUT-EXTENSION]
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
//
// Capture happens once, into a lossless RGB master: the frame at time t is the stage's
// drawing after seeking to t, so no frame depends on how fast this machine renders. Every
// delivery is then derived from the master by ffmpeg, so `verify`, which reads the master,
// checks the same frames every delivery shows. Nothing borrowed outlives the spike (see
// README.md, "Borrowed Files").
import { execFileSync, spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { openBrowser } from "./backends/chrome/browser.mjs";
import { composeStage } from "./core/composition.mjs";
import { LOOK } from "./core/overlays.mjs";
import { profile as getProfile, masterArgs } from "./core/profiles.mjs";
import { HERE, OUT, REPO } from "./corpus.mjs";
import { onStop, runBounded } from "./lifecycle.mjs";
import { option } from "./take.mjs";

// The bound on one render: about 900 screenshots of a 2560x1960 stage at 0.15 to 0.3 s
// each, and three encodes. A render of the quick scenario took 4 to 6 minutes here.
const RENDER_BOUND_MS = 900000;
// The output's frames a second: a 60 Hz display's, and the rate Chrome draws the app at.
const FPS = 60;
// Seconds the last frame is held after the take ends. The scenario's own `tail` is already
// in the take; this only keeps a player from cutting the last frame short.
const HOLD_END = 0.5;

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
 *   capture_seconds: number, chromium: string,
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
 * Capture a take into a lossless RGB master at `masterPath`.
 * @param {string} takeDir @param {string} masterPath
 * @param {{fps?: number, holdEnd?: number, onProgress?: (done: number, total: number) => void}} [options]
 * @returns {Promise<Capture & {composite: object[]}>}
 */
export async function capture(takeDir, masterPath, options = {}) {
  const data = composeStage(takeDir);
  fs.writeFileSync(path.join(takeDir, "stage.json"), `${JSON.stringify(data)}\n`);
  const fps = options.fps ?? 60;
  const { scale } = data.window;
  const size = {
    width: 2 * Math.ceil((data.window.width + 2 * LOOK.margin.side) / 2),
    height: 2 * Math.ceil((data.window.height + LOOK.margin.top + LOOK.margin.bottom) / 2),
  };

  const server = await startStageServer(takeDir);
  const closeServer = onStop(server.close);
  const browser = await openBrowser({
    profiles: path.join(OUT, "profiles"),
    window: { ...size, scale, theme: "light" },
  });
  const closeBrowser = onStop(browser.close);
  const started = performance.now();
  fs.mkdirSync(path.dirname(masterPath), { recursive: true });
  const temporary = `${masterPath}.partial.mp4`;
  try {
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
    const stage = await browser.evaluate(
      "({ size: window.stage.size, duration: window.stage.duration, eventTimes: window.stage.eventTimes })",
    );
    if (stage.size.width !== size.width || stage.size.height !== size.height) {
      throw new Error(`the stage is ${stage.size.width}x${stage.size.height}, not the window`);
    }

    const total = Math.ceil((stage.duration + (options.holdEnd ?? HOLD_END)) * fps);
    const child = spawn(
      "ffmpeg",
      // biome-ignore format: the pipe's arguments in one row, as in the original
      ["-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", String(fps), "-i", "-", ...masterArgs(fps), "-r", String(fps), temporary],
      { stdio: ["pipe", "inherit", "inherit"] },
    );
    // If ffmpeg dies, report its exit status rather than a broken pipe.
    /** @type {Error | undefined} */
    let failed;
    const done = exited(child, "ffmpeg").catch((error) => {
      failed = error;
    });
    const stdin = /** @type {import("node:stream").Writable} */ (child.stdin);
    stdin.on("error", () => undefined);
    /** @param {Buffer} frame @returns {Promise<void>} */
    const send = (frame) => {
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
    };

    /** @type {Buffer | undefined} */
    let frame;
    let cursor = 0;
    let screenshots = 0;
    /** @type {object[]} */
    const composite = [];
    for (let i = 0; i < total; i++) {
      const t = Math.min(i / fps, stage.duration);
      let changed = frame === undefined;
      while (cursor < stage.eventTimes.length && stage.eventTimes[cursor] <= t) {
        cursor++;
        changed = true;
      }
      if (changed) {
        const drawn = await browser.evaluate(
          `window.stage.seek(${t}).then(() => window.stage.describe())`,
        );
        composite.push({ frame: i, t, ...drawn });
        const shot = await browser.send("Page.captureScreenshot", {
          format: "png",
          optimizeForSpeed: true,
        });
        frame = Buffer.from(shot.data, "base64");
        screenshots++;
      }
      await send(/** @type {Buffer} */ (frame));
      if (i % fps === 0) {
        options.onProgress?.(i, total);
      }
    }
    stdin.end();
    await done;
    if (failed) {
      throw failed;
    }
    fs.renameSync(temporary, masterPath);
    return {
      master: masterPath,
      fps,
      scale,
      width: stage.size.width * scale,
      height: stage.size.height * scale,
      frames: total,
      screenshots,
      take_duration_seconds: stage.duration,
      capture_seconds: Math.round(performance.now() - started) / 1000,
      chromium: browser.version,
      composite,
    };
  } catch (error) {
    fs.rmSync(temporary, { force: true });
    throw error;
  } finally {
    await closeBrowser();
    await closeServer();
  }
}

/**
 * Codec, level, and colour tags of the first video stream, as ffprobe reports them.
 * @param {string} videoPath
 * @returns {StreamInfo}
 */
export function probe(videoPath) {
  const result = spawnSync(
    "ffprobe",
    // biome-ignore format: ffprobe's arguments in one row, as in the original
    ["-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name,profile,level,pix_fmt,color_space,color_transfer,color_primaries", "-of", "json", videoPath],
    { encoding: "utf8" },
  );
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
 * @param {(line: string) => void} [log]
 */
export async function render(takeDir, out, log = () => {}) {
  const master = `${out}.master.mp4`;
  const { composite, ...captured } = await capture(takeDir, master, {
    fps: FPS,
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
  const ffmpeg = execFileSync("ffmpeg", ["-version"], { encoding: "utf8" }).split("\n")[0];
  const relative = (/** @type {string} */ file) => path.relative(REPO, file);
  /** @type {Record<string, any>} */
  const receipts = {};
  for (const [
    name,
    video,
    args,
  ] of /** @type {[import("./core/profiles.mjs").ProfileName, string, string[] | null][]} */ ([
    ["master", master, masterArgs(captured.fps)],
    ["web", `${out}.mp4`, null],
    ["gif", `${out}.gif`, null],
  ])) {
    const encoderArgs = args ?? (await deliver(captured, video, name));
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
    receipts[name] = receipt;
    log(`  ${name}: ${relative(video)} (${(receipt.bytes / 1e6).toFixed(1)} MB)`);
  }
  return receipts;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  await runBounded(RENDER_BOUND_MS, async () => {
    const argv = process.argv.slice(2);
    const takeDir = path.resolve(option(argv, "--take", path.join(OUT, "takes", "quick")));
    const out = path.resolve(option(argv, "--out", path.join(OUT, "quick-chrome")));
    console.log(`rendering ${path.relative(REPO, takeDir)}`);
    await render(takeDir, out, (line) => console.log(line));
  });
}
