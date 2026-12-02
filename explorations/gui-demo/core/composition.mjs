// A take's track as the stage's data (`StageData`, core/overlays.mjs): which captured
// frame shows when, the pointer's samples, clicks, shortcut keys, captions, zooms, and
// chapters. Everything here is read from the track, so the composite can be restyled, or
// rebuilt at another frame rate, without a new take.
import { spawnSync } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { LOOK } from "./overlays.mjs";
import { ofKind, readTrack } from "./track.mjs";

// How long a caption stays when its scenario does not say: long enough to read a line.
// The stage and verify.mjs's readability check both read it through `captionMinSeconds`.
export const CAPTION_SECONDS = 2.5;

/**
 * The least time a caption stays on screen: the scenario's `captions.min_seconds`, or
 * CAPTION_SECONDS.
 * @param {{captions?: {min_seconds?: number}}} take the take's record, which carries the
 *   scenario's `captions`
 * @returns {number}
 */
export function captionMinSeconds(take) {
  return take.captions?.min_seconds ?? CAPTION_SECONDS;
}

// The bound on decoding one captured frame: a 2400x1704 JPEG of quick-macos-frame decoded
// to RGB in 0.12 s here at a load average of 20 (2026-12-01).
const DECODE_FRAME_BOUND_MS = 30000;

/**
 * A frame file's pixels as packed RGB, decoded by ffmpeg.
 * @param {string} file @param {number} bytes the size the pixels must come to
 */
function decode(file, bytes) {
  const result = spawnSync(
    "ffmpeg",
    ["-loglevel", "error", "-i", file, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
    { maxBuffer: bytes + 1024, timeout: DECODE_FRAME_BOUND_MS },
  );
  if (result.status !== 0 || result.stdout.length !== bytes) {
    const why = String(result.stderr ?? "").trim() || String(result.error ?? result.signal);
    throw new Error(`ffmpeg could not decode ${file}: ${why}`);
  }
  return result.stdout;
}

/**
 * The rectangle that bounds every pixel two frames differ in, in window CSS pixels, or
 * null if they do not differ.
 * @param {Buffer} before @param {Buffer} after @param {number} width @param {number} height
 * @param {number} scale device pixels per CSS pixel
 * @returns {import("./overlays.mjs").Rect | null}
 */
export function damageBetween(before, after, width, height, scale) {
  const row = width * 3;
  let top = -1;
  let bottom = -1;
  let left = width;
  let right = -1;
  for (let y = 0; y < height; y++) {
    const from = y * row;
    if (before.compare(after, from, from + row, from, from + row) === 0) {
      continue;
    }
    top = top < 0 ? y : top;
    bottom = y;
    let first = from;
    while (before[first] === after[first]) {
      first++;
    }
    let last = from + row - 1;
    while (before[last] === after[last]) {
      last--;
    }
    left = Math.min(left, Math.floor((first - from) / 3));
    right = Math.max(right, Math.floor((last - from) / 3));
  }
  if (top < 0) {
    return null;
  }
  return {
    x: left / scale,
    y: top / scale,
    w: (right - left + 1) / scale,
    h: (bottom - top + 1) / scale,
  };
}

/**
 * @param {string} takeDir a take's directory
 * @param {{overlays?: boolean}} [options] `overlays` restyles the take with its text
 *   overlays on or off, whichever it was filmed with
 * @returns {import("./overlays.mjs").StageData}
 */
export function composeStage(takeDir, options = {}) {
  const records = readTrack(path.join(takeDir, "track.jsonl"));
  const take = records.find((record) => record.kind === "take");
  const end = records.find((record) => record.kind === "end");
  if (take === undefined || end === undefined) {
    throw new Error(`${takeDir}: the track has no take or no end record`);
  }
  const duration = end.t;
  const begins = ofKind(records, "step").filter((step) => step.phase === "begin");
  const ends = ofKind(records, "step").filter((step) => step.phase === "end");
  /** @param {number} step */
  const stepEnd = (step) => ends.find((record) => record.step === step)?.t ?? duration;

  // A frame captured before the take's clock started shows from its start. A frame whose
  // picture is the frame before's would be an event that changes nothing, so it is left
  // out. A frame's picture is its decoded pixels' hash where the camera recorded one
  // (`pruneRepeatedFrames`, core/frames.mjs), and its bytes' otherwise.
  /** @type {import("./overlays.mjs").StageFrame[]} */
  const frames = [];
  /** @type {string[]} each frame's hash, beside `frames` */
  const hashes = [];
  let lastHash = "";
  for (const frame of ofKind(records, "frame")) {
    const file = path.join("frames", frame.file);
    const hash =
      frame.picture ??
      frame.sha256 ??
      crypto
        .createHash("sha256")
        .update(fs.readFileSync(path.join(takeDir, file)))
        .digest("hex");
    if (hash === lastHash) {
      continue;
    }
    lastHash = hash;
    const t = Math.max(frame.t, 0);
    if (frames.length > 0 && /** @type {{t: number}} */ (frames.at(-1)).t === t) {
      frames.pop();
      hashes.pop();
    }
    frames.push({ t, file });
    hashes.push(hash);
  }
  // A frame whose bytes an earlier frame already had draws that earlier picture: a caret
  // that blinks off and on again sends frames 1, 2, and 3 with 3 equal to 1. An output
  // frame that steps from 1 straight to 3 then changes nothing, so the picture's identity
  // is the first frame with those bytes (`content`), not the frame's own index.
  /** @type {Map<string, number>} */
  const firstWith = new Map();
  for (const [index, frame] of frames.entries()) {
    const hash = hashes[index];
    if (!firstWith.has(hash)) {
      firstWith.set(hash, index);
    }
    frame.content = /** @type {number} */ (firstWith.get(hash));
  }

  const inputs = ofKind(records, "input");
  const pointer = inputs
    .filter((input) => input.x !== undefined && input.type !== "wheel")
    .map((input) => ({ t: input.t, x: input.x, y: input.y, cursor: input.cursor ?? "default" }));
  const clicks = inputs
    .filter((input) => input.type === "mousedown")
    .map((input) => ({ t: input.t, x: input.x, y: input.y }));
  // A badge for each shortcut a `key` step presses, at the moment the page saw the key go
  // down. Typed text shows in the field it is typed into and gets none.
  const keys = begins
    .filter((step) => step.verb === "key")
    .map((step) => {
      const down = inputs.find(
        (input) => input.type === "keydown" && input.t >= step.t && input.t <= stepEnd(step.step),
      );
      return down === undefined ? null : { t: down.t, label: String(step.argument) };
    })
    .filter((key) => key !== null);

  // A caption stays until its step ends, and at least long enough to read, but gives way
  // to the next caption and to the end of the take.
  const minSeconds = captionMinSeconds(take);
  const captionRecords = ofKind(records, "caption");
  const captions = captionRecords.map((caption, index) => {
    const next = captionRecords[index + 1]?.t ?? duration;
    const t1 = Math.min(Math.max(stepEnd(caption.step), caption.t + minSeconds), next, duration);
    return { t0: caption.t, t1, text: String(caption.text) };
  });

  // A zoom lasts from its record to the next `zoom: out`, or to where the take's last
  // frames leave it room to ease out.
  const zoomRecords = ofKind(records, "zoom");
  const zooms = zoomRecords
    .map((zoom, index) => {
      if (zoom.out === true) {
        return null;
      }
      const t1 = zoomRecords[index + 1]?.t ?? duration - LOOK.zoom.ramp;
      return { t0: zoom.t, t1, rect: zoom.rect, scale: zoom.scale };
    })
    .filter((zoom) => zoom !== null);

  // Under a zoom, a captured frame changes the picture only if it changed something in
  // view, so each frame that arrives while a zoom is on gets its damage: what differs from
  // the frame before, by ffmpeg's decoding of the two.
  const zoomed = (/** @type {number} */ t) =>
    zooms.some((zoom) => t >= zoom.t0 && t <= zoom.t1 + LOOK.zoom.ramp);
  const pixelWidth = take.window.width * take.window.scale;
  const pixelHeight = take.window.height * take.window.scale;
  /** @type {{index: number, pixels: Buffer} | null} */
  let decoded = null;
  for (const [index, frame] of frames.entries()) {
    if (index === 0 || !zoomed(frame.t)) {
      continue;
    }
    const size = pixelWidth * pixelHeight * 3;
    const before =
      decoded?.index === index - 1
        ? decoded.pixels
        : decode(path.join(takeDir, frames[index - 1].file), size);
    const after = decode(path.join(takeDir, frame.file), size);
    const damage = damageBetween(before, after, pixelWidth, pixelHeight, take.window.scale);
    // Two files that differ and decode alike change nothing anywhere.
    frame.damage = damage ?? { x: 0, y: 0, w: 0, h: 0 };
    decoded = { index, pixels: after };
  }

  // The window's frame, when the camera filmed it: its title-bar stills, each from when it
  // was drawn, the first from the take's start.
  const bars = ofKind(records, "title_bar");
  const windowFrame =
    bars.length === 0
      ? {}
      : {
          windowFrame: {
            top: Number(bars[0].top),
            bars: bars.map((bar, index) => ({
              t: index === 0 ? 0 : Math.max(bar.t, 0),
              file: path.join("frames", bar.file),
            })),
          },
        };

  return {
    ...windowFrame,
    title: String(take.title),
    // A take made before `overlays` was recorded drew them.
    overlays: options.overlays ?? take.overlays !== false,
    window: take.window,
    duration,
    frames,
    pointer,
    clicks,
    keys,
    captions,
    zooms,
    chapters: ofKind(records, "chapter").map((chapter) => ({ t: chapter.t, title: chapter.title })),
    // A target is in play from when it is located until the next step begins: a key step
    // after a click has nothing on screen a caption must keep clear of.
    targets: ofKind(records, "target").map((target) => ({
      t: target.t,
      t1: begins.find((step) => step.step > target.step)?.t ?? duration,
      step: target.step,
      name: target.name,
      rect: target.rect,
    })),
  };
}
