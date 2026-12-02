// Chrome's screencast as a camera: `Page.startScreencast` hands over a frame each time the
// compositor draws one, encoded inside the browser, with the wall-clock time it was drawn.
// The take runs in real time and the camera only listens, so the take's pace is the app's.
//
// Chrome sends nothing while the page does not change, and stops sending after a few
// frames it has not had acknowledged, so each frame is acknowledged the moment it arrives
// and written to disk without the handler waiting on the write.
import fs from "node:fs";
import path from "node:path";
import { performance } from "node:perf_hooks";

/**
 * @typedef {{index: number, wall_ms: number, received_ms: number, file: string, bytes: number,
 *   sha256?: string, picture?: string}} CapturedFrame
 *   `wall_ms` is when Chrome drew the frame and `received_ms` when it reached this process,
 *   both in epoch milliseconds, on the wall clock unless the capture says `clock: "page"`.
 *   `picture`, where a camera decoded the frame, hashes its pixels (core/frames.mjs).
 * @typedef {{frames: CapturedFrame[], width: number, height: number, clock?: "page",
 *   stats?: Record<string, number>,
 *   windowFrame?: {top: number, titleBars: {wall_ms: number, file: string}[]}}} Capture
 *   `windowFrame` is the window's title bar, from a camera that films it: its height in
 *   CSS pixels and its stills on the same clock as the frames
 * @typedef {{
 *   name: string,
 *   realTime: boolean,
 *   chromeArgs?: string[],
 *   emulateScale?: boolean,
 *   start: (browser: import("./browser.mjs").Browser, framesDir: string,
 *     driver: import("./driver.mjs").ChromeDriver) => Promise<void>,
 *   stop: () => Promise<Capture>,
 * }} Camera `chromeArgs` are flags the camera needs Chrome started with, and `emulateScale`
 *   asks for the window's scale to be emulated, not Chrome's own (browser.mjs). A camera
 *   that is not `realTime` replaces the driver's clock when it starts.
 */

/**
 * The pixel size of a PNG or JPEG, from its header.
 * @param {Buffer} image
 * @returns {{width: number, height: number}}
 */
export function imageSize(image) {
  if (image.readUInt32BE(0) === 0x89504e47) {
    return { width: image.readUInt32BE(16), height: image.readUInt32BE(20) };
  }
  // JPEG: walk the segments to the start-of-frame marker, which holds the size.
  for (let at = 2; at + 9 < image.length; ) {
    const marker = image[at + 1];
    if (marker >= 0xc0 && marker <= 0xcf && marker !== 0xc4 && marker !== 0xc8 && marker !== 0xcc) {
      return { width: image.readUInt16BE(at + 7), height: image.readUInt16BE(at + 5) };
    }
    at += 2 + image.readUInt16BE(at + 2);
  }
  throw new Error("not a PNG or JPEG with a readable size");
}

/**
 * @param {{format: "jpeg" | "png", quality?: number}} options `quality` is the JPEG quality,
 *   0 to 100; Chrome ignores it for PNG.
 * @returns {Camera}
 */
export function screencastCamera({ format, quality = 90 }) {
  /** @type {CapturedFrame[]} */
  const frames = [];
  /** @type {Promise<void>[]} */
  const writes = [];
  /** @type {import("./browser.mjs").Browser | null} */
  let filming = null;
  let width = 0;
  let height = 0;
  return {
    name: format === "jpeg" ? `screencast-jpeg-q${quality}` : "screencast-png",
    realTime: true,
    async start(browser, framesDir) {
      fs.mkdirSync(framesDir, { recursive: true });
      filming = browser;
      browser.on("Page.screencastFrame", ({ data, metadata, sessionId }) => {
        if (filming !== browser) {
          return;
        }
        // Unacknowledged frames stop the stream, and a late answer is only this frame's.
        browser.send("Page.screencastFrameAck", { sessionId }).catch(() => {});
        const image = Buffer.from(data, "base64");
        if (frames.length === 0) {
          ({ width, height } = imageSize(image));
        }
        const index = frames.length;
        const file = `${String(index).padStart(6, "0")}.${format === "jpeg" ? "jpg" : "png"}`;
        frames.push({
          index,
          wall_ms: metadata.timestamp * 1000,
          received_ms: performance.timeOrigin + performance.now(),
          file,
          bytes: image.length,
        });
        writes.push(fs.promises.writeFile(path.join(framesDir, file), image));
      });
      const { window } = browser;
      await browser.send("Page.startScreencast", {
        format,
        quality,
        maxWidth: window.width * window.scale,
        maxHeight: window.height * window.scale,
        everyNthFrame: 1,
      });
    },
    async stop() {
      const browser = filming;
      filming = null;
      await browser?.send("Page.stopScreencast");
      await Promise.all(writes);
      return { frames, width, height };
    },
  };
}
