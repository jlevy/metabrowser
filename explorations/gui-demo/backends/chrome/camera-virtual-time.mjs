// The stepping camera: the page's clock is virtual and stands still except when this
// camera grants it one output frame's worth, and after each grant a screenshot is taken.
// The take is therefore not in real time, and the camera is also the take's clock: the
// driver paces input by frames granted, not by the machine's time.
//
// This is the research brief's short-list option 2, kept for comparison. What it measured
// on Chrome 152 on macOS is in README.md; the choices below come from that:
//
// - The policy is `advance`. Under `pauseIfNetworkFetchesPending` a grant never expired:
//   the shell keeps one request open for as long as the page lives (`/api/events`), so a
//   fetch is always pending.
// - Animations must run on the main thread (`--disable-threaded-animation`). On the
//   compositor they keep the machine's clock: the navigation pane's 180 ms slide was over,
//   on the real clock, between one grant's screenshot and the next.
// - Stock Chrome on macOS has no `HeadlessExperimental.beginFrame`, so a frame is whatever
//   a screenshot finds, and the machine's time still passes while it is taken.
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { imageSize } from "./camera-screencast.mjs";

// One output frame at 60 a second, in milliseconds of virtual time.
export const STEP_MS = 1000 / 60;
// The bound on one grant and on one screenshot. A grant expired in 1 to 4 ms and a
// screenshot of the 2400x1640 window took 80 to 150 ms here; either taking this long is the
// hang the brief's probe saw, and fails the take.
const STEP_BOUND_MS = 10000;

const DETERMINISTIC_ARGS = [
  "--disable-threaded-animation",
  "--disable-threaded-scrolling",
  "--disable-checker-imaging",
  "--disable-image-animation-resync",
];

/**
 * @param {{mainThreadAnimations: boolean}} options whether Chrome is started with the
 *   flags that keep animations off the compositor
 * @returns {import("./camera-screencast.mjs").Camera}
 */
export function steppedCamera({ mainThreadAnimations }) {
  /** @type {(import("./camera-screencast.mjs").CapturedFrame & {sha256: string})[]} */
  const frames = [];
  /** @type {import("./browser.mjs").Browser | null} */
  let filming = null;
  let framesDir = "";
  let steps = 0;
  let startEpoch = 0;
  let width = 0;
  let height = 0;
  let grantMs = 0;
  let shotMs = 0;
  let startedAt = 0;
  /** @type {(() => void) | null} */
  let expired = null;

  /** Grant one frame of virtual time, wait for it to run out, and photograph the page. */
  const step = async () => {
    const browser = /** @type {import("./browser.mjs").Browser} */ (filming);
    const granted = performance.now();
    /** @type {NodeJS.Timeout | undefined} */
    let bound;
    const ran = new Promise((resolve, reject) => {
      expired = () => resolve(undefined);
      bound = setTimeout(
        () =>
          reject(
            new Error(`virtual time did not run ${STEP_MS.toFixed(1)} ms in ${STEP_BOUND_MS} ms`),
          ),
        STEP_BOUND_MS,
      );
    });
    await browser.send("Emulation.setVirtualTimePolicy", { policy: "advance", budget: STEP_MS });
    await ran.finally(() => clearTimeout(bound));
    const shot = performance.now();
    grantMs += shot - granted;
    const { data } = await browser.send("Page.captureScreenshot", { format: "png" }, STEP_BOUND_MS);
    shotMs += performance.now() - shot;
    steps += 1;
    const image = Buffer.from(data, "base64");
    if (frames.length === 0) {
      ({ width, height } = imageSize(image));
    }
    const index = frames.length;
    const file = `${String(index).padStart(6, "0")}.png`;
    fs.writeFileSync(path.join(framesDir, file), image);
    frames.push({
      index,
      // On the page's own clock, which this camera keeps: no wall clock comes into it.
      wall_ms: startEpoch + steps * STEP_MS,
      received_ms: startEpoch + steps * STEP_MS,
      file,
      bytes: image.length,
      sha256: crypto.createHash("sha256").update(image).digest("hex"),
    });
  };

  return {
    name: mainThreadAnimations ? "stepped-main-thread" : "stepped",
    realTime: false,
    chromeArgs: mainThreadAnimations ? DETERMINISTIC_ARGS : [],
    emulateScale: true,
    async start(browser, dir, driver) {
      framesDir = dir;
      startedAt = performance.now();
      fs.mkdirSync(dir, { recursive: true });
      browser.on("Emulation.virtualTimeBudgetExpired", () => expired?.());
      await browser.send("Emulation.setVirtualTimePolicy", { policy: "pause" });
      filming = browser;
      startEpoch = await driver.helper("epoch()");
      driver.clock = {
        now: () => steps * STEP_MS,
        async sleepUntil(ms) {
          // Half a frame's slack, so a time that is a whole number of frames is not missed
          // by the rounding of 1000 / 60.
          while (steps * STEP_MS < ms - STEP_MS / 2) {
            await step();
          }
        },
        async until(pending) {
          let settled = false;
          const mark = () => {
            settled = true;
          };
          pending.then(mark, mark);
          while (!settled) {
            await step();
          }
          return pending;
        },
        pageNow: () => startEpoch + steps * STEP_MS,
      };
      await step();
    },
    async stop() {
      const browser = filming;
      filming = null;
      const drift =
        browser === null
          ? 0
          : (await browser.evaluate("window.__guiDemo.epoch()")) - (startEpoch + steps * STEP_MS);
      return {
        frames,
        width,
        height,
        clock: "page",
        stats: {
          steps,
          grant_ms_per_step: Math.round((grantMs / Math.max(steps, 1)) * 10) / 10,
          screenshot_ms_per_step: Math.round((shotMs / Math.max(steps, 1)) * 10) / 10,
          wall_seconds: Math.round(performance.now() - startedAt) / 1000,
          virtual_seconds: Math.round(steps * STEP_MS) / 1000,
          page_clock_drift_ms: Math.round(drift * 1000) / 1000,
        },
      };
    },
  };
}
