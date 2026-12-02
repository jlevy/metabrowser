// The native backend's window camera: ScreenCaptureKit filming the host's own window
// (Drive.swift, `startCapture`). The window server composites the frame, so the page's web
// process draws nothing extra for it, unlike the snapshot camera, and a frame arrives only
// when the window changed, as Chrome's screencast sends only frames that changed. A frame's
// time is its presentation time on the wall clock.
//
// It needs no Screen Recording grant: `SCShareableContent.currentProcess` offers a process
// its own windows without asking, so the same command films from a terminal, CI, or any
// agent that can run it.
//
// It films the web content below the title bar, the same size and origin as the snapshot
// camera's and Chrome's frames. Two framings:
// - `window`: the content alone, which the stage sets in a plain card, for a video about
//   the web content.
// - `window-frame`: the content with the window's own title bar above it, traffic lights
//   and title as AppKit draws them, for a video that looks like the app on a Mac. The host
//   writes a still of the title bar when filming starts and each time the title changes,
//   and the stage draws the window's frame from them.
//
// The window is not filmed whole: while ScreenCaptureKit films a window, macOS draws its
// sharing indicator where the traffic lights are.
import fs from "node:fs";
import path from "node:path";
import { pruneRepeatedFrames } from "../../core/frames.mjs";

// The cadence asked of ScreenCaptureKit, frames a second: the output's rate. It delivers no
// more often than the window changes.
const WINDOW_FPS = 60;

/**
 * @param {{frame: boolean, format: "jpeg" | "png", quality?: number}} options
 * @returns {import("../chrome/camera-screencast.mjs").Camera & {backend: "macos"}}
 */
export function windowCamera({ frame, format, quality = 90 }) {
  /** @type {any} */
  let host = null;
  /** @type {string} */
  let dir = "";
  /** @type {{width: number, height: number, title_bar_points: number} | null} */
  let started = null;
  return {
    name: `${frame ? "window-frame" : "window"}-${format}${format === "jpeg" ? `-q${quality}` : ""}`,
    backend: "macos",
    realTime: true,
    async start(browser, framesDir) {
      host = browser;
      dir = framesDir;
      fs.mkdirSync(framesDir, { recursive: true });
      started = await host.capture({ dir: framesDir, format, quality, fps: WINDOW_FPS, frame });
    },
    async stop() {
      const filmed = await host.stopCapture();
      if (filmed.errors.length > 0) {
        throw new Error(`the window camera could not write: ${filmed.errors.join("; ")}`);
      }
      /** @type {{wall_ms?: number, file?: string, error?: string}[]} */
      const bars = filmed.title_bars;
      const failed = bars.filter((bar) => bar.error !== undefined);
      if (failed.length > 0) {
        throw new Error(`the window camera could not write a title bar: ${failed[0].error}`);
      }
      /** @type {{index: number, wall_ms: number, file: string, width: number, height: number}[]} */
      const shot = filmed.frames;
      const frames = shot.map((one) => ({
        index: one.index,
        wall_ms: one.wall_ms,
        received_ms: one.wall_ms,
        file: one.file,
        bytes: fs.statSync(path.join(dir, one.file)).size,
      }));
      // The cadence is the camera's, so the gaps come from every frame it delivered; only
      // then do repeats go (the disk policy, `pruneRepeatedFrames`).
      const gaps = shot.slice(1).map((one, i) => one.wall_ms - shot[i].wall_ms);
      const pruned = await pruneRepeatedFrames(dir, frames);
      return {
        frames: pruned.kept,
        width: shot[0]?.width ?? started?.width ?? 0,
        height: shot[0]?.height ?? started?.height ?? 0,
        stats: {
          idle: filmed.idle,
          delivered: frames.length,
          repeats_dropped: pruned.dropped,
          mb_delivered: Math.round(pruned.bytes_before / 1e5) / 10,
          mb_kept: Math.round(pruned.bytes_after / 1e5) / 10,
          largest_gap_ms: Math.round(Math.max(0, ...gaps) * 10) / 10,
          ...(frame ? { title_bars: bars.length } : {}),
        },
        ...(frame
          ? {
              windowFrame: {
                top: started?.title_bar_points ?? 0,
                titleBars: bars.map((bar) => ({
                  wall_ms: /** @type {number} */ (bar.wall_ms),
                  file: /** @type {string} */ (bar.file),
                })),
              },
            }
          : {}),
      };
    },
  };
}
