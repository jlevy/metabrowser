// The native backend's permission-free camera: `WKWebView.takeSnapshot` on a cadence, in
// the host (Drive.swift, `filmLoop`). It films the web content alone, at the window's
// backing scale, and writes only a snapshot that differs from the one before, as Chrome's
// screencast sends only frames that changed. A frame's time is when its snapshot returned,
// on the wall clock.
import fs from "node:fs";
import path from "node:path";

// The cadence asked of the host, frames a second. A snapshot of a 2x 1200x820 window took
// 15 to 126 ms here, median 22, so the host made about 37 a second at a load average of 40
// to 86 on 10 cores; it takes the next snapshot at once whenever one runs late. Each one
// is drawn by the page's web process, which is what it costs the app (results/exp5.json:
// steps took a median 1.9 times as long while it filmed).
const SNAPSHOT_FPS = 60;

/**
 * @param {{format: "jpeg" | "png", quality?: number, afterScreenUpdates?: boolean}} options
 * @returns {import("../chrome/camera-screencast.mjs").Camera & {backend: "macos"}}
 */
export function snapshotCamera({ format, quality = 90, afterScreenUpdates = true }) {
  /** @type {any} */
  let host = null;
  /** @type {string} */
  let dir = "";
  return {
    name: `snapshot-${format}${format === "jpeg" ? `-q${quality}` : ""}`,
    backend: "macos",
    realTime: true,
    async start(browser, framesDir) {
      host = browser;
      dir = framesDir;
      fs.mkdirSync(framesDir, { recursive: true });
      await host.film({ dir: framesDir, format, quality, fps: SNAPSHOT_FPS, afterScreenUpdates });
    },
    async stop() {
      const filmed = await host.stopFilm();
      // A snapshot that failed ended the host's film loop (Drive.swift, `filmLoop`): every
      // frame after it is missing, and the video would hold the last one.
      if (filmed.error != null) {
        throw new Error(`the snapshot camera stopped early: ${filmed.error}`);
      }
      if (filmed.errors.length > 0) {
        throw new Error(`the snapshot camera could not write: ${filmed.errors.join("; ")}`);
      }
      /** @type {{index: number, wall_ms: number, requested_ms: number, file: string, width: number, height: number}[]} */
      const shot = filmed.frames;
      const frames = shot.map((frame) => ({
        index: frame.index,
        wall_ms: frame.wall_ms,
        received_ms: frame.wall_ms,
        file: frame.file,
        bytes: fs.statSync(path.join(dir, frame.file)).size,
      }));
      const gaps = shot.slice(1).map((frame, i) => frame.wall_ms - shot[i].wall_ms);
      return {
        frames,
        width: shot[0]?.width ?? 0,
        height: shot[0]?.height ?? 0,
        stats: {
          snapshots: filmed.snapshots,
          snapshot_ms_min: Math.round(filmed.latency_ms.min * 10) / 10,
          snapshot_ms_median: Math.round(filmed.latency_ms.median * 10) / 10,
          snapshot_ms_max: Math.round(filmed.latency_ms.max * 10) / 10,
          largest_gap_ms: Math.round(Math.max(0, ...gaps) * 10) / 10,
        },
      };
    },
  };
}
