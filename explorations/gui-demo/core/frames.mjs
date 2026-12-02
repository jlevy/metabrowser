// Borrowed from fdu: packages/cli-animate/src/verify.ts at commit 9d6dba3c. The
// frame-placement arithmetic of `verify`, ported from TypeScript to JavaScript with JSDoc
// types and this repository's formatting: `firstFrameAtOrAfter`, `expectedChangeFrames`,
// and `parseChangedFrames` are unchanged. The `verify` function itself is not borrowed:
// it reads a terminal cast, and this toolkit's own `verify.mjs` reads a take.
// `changedFramesByHash` is new, and says below why a composite needs it, and so is
// `pruneRepeatedFrames`, which is not arithmetic. Borrowed code is folded back into
// cli-animate when the core is extracted (see README.md, "Borrowed Files").
import { execFile } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { promisify } from "node:util";

const run = promisify(execFile);

/**
 * The frame an event appears in: the first i with event <= i / fps. This repeats the
 * renderer's own float comparison; a tolerance would disagree with it for events that sum,
 * through float noise, to just past a frame boundary.
 * @param {number} event @param {number} fps
 * @returns {number}
 */
export function firstFrameAtOrAfter(event, fps) {
  let i = Math.ceil(event * fps);
  while (i > 0 && event <= (i - 1) / fps) {
    i--;
  }
  while (event > i / fps) {
    i++;
  }
  return i;
}

/**
 * @param {number[]} eventTimes @param {number} fps
 * @returns {Set<number>}
 */
export function expectedChangeFrames(eventTimes, fps) {
  const frames = new Set(eventTimes.map((t) => firstFrameAtOrAfter(t, fps)));
  frames.delete(0);
  return frames;
}

/**
 * Parse ffmpeg's per-frame YMAX of consecutive-frame differences; tblend frame k compares k and k+1.
 * @param {string} metadata
 * @returns {Set<number>}
 */
export function parseChangedFrames(metadata) {
  /** @type {Set<number>} */
  const changed = new Set();
  /** @type {number | undefined} */
  let frame;
  for (const line of metadata.split("\n")) {
    const header = /^frame:(\d+)/.exec(line);
    if (header) {
      frame = Number(header[1]);
    }
    const ymax = /YMAX=([\d.]+)/.exec(line);
    if (ymax && frame !== undefined && Number(ymax[1]) > 0) {
      changed.add(frame + 1);
    }
  }
  return changed;
}

/**
 * The frames whose decoded pixels differ from the frame before, from ffmpeg's `framehash`
 * output of the master decoded to RGB (one line per frame, the hash last).
 *
 * cli-animate reads change from a gray difference (`parseChangedFrames`), which is exact
 * for terminal text. A composite also changes by a faint color step, such as a row's
 * hover tint or an overlay one step into a fade, and a gray conversion can round that to
 * no difference. A hash of the RGB frame sees every change.
 * @param {string} framehash
 * @returns {{changed: Set<number>, frames: number}}
 */
export function changedFramesByHash(framehash) {
  /** @type {Set<number>} */
  const changed = new Set();
  /** @type {string | undefined} */
  let previous;
  let frames = 0;
  for (const line of framehash.split("\n")) {
    if (line === "" || line.startsWith("#")) {
      continue;
    }
    const hash = line.slice(line.lastIndexOf(",") + 1).trim();
    if (previous !== undefined && hash !== previous) {
      changed.add(frames);
    }
    previous = hash;
    frames += 1;
  }
  return { changed, frames };
}

// The bound on decoding a take's frames to compare their pictures: about 15 s for 1,435
// frames of 2400x1640 JPEG at a load average of 50 on 10 cores, about 0.01 s a frame. A
// window camera delivers about 57 frames a second, so a take of T seconds decodes in about
// 0.6 T; a take that fits TAKE_BOUND_MS (take.mjs, 240 s) with its decode is at most about
// 150 s long and decodes in about 90 s. This stays under the take's bound, and the decode
// runs asynchronously, so the take's own bound can still fire while it runs.
const DECODE_BOUND_MS = 120000;

/**
 * Each captured frame's picture, as an MD5 of its decoded pixels, from one ffmpeg pass
 * over the files in order.
 * @param {string} dir @param {string[]} files
 * @returns {Promise<string[]>}
 */
export async function pictureHashes(dir, files) {
  if (files.length === 0) {
    return [];
  }
  const list = path.join(dir, ".pictures.txt");
  fs.writeFileSync(list, files.map((file) => `file '${file.replaceAll("'", "'\\''")}'\n`).join(""));
  try {
    /** @type {string} */
    let stdout;
    try {
      ({ stdout } = await run(
        "ffmpeg",
        // biome-ignore format: one row of arguments
        ["-v", "error", "-f", "concat", "-safe", "0", "-i", list, "-map", "0:v", "-pix_fmt", "rgb24", "-f", "framemd5", "-"],
        { encoding: "utf8", maxBuffer: 64 * 1024 * 1024, timeout: DECODE_BOUND_MS },
      ));
    } catch (error) {
      const failed = /** @type {Error & {stderr?: string, killed?: boolean}} */ (error);
      const why = failed.killed
        ? `not done in ${DECODE_BOUND_MS / 1000} s`
        : failed.stderr || failed.message;
      throw new Error(`ffmpeg could not decode the frames: ${why}`, { cause: error });
    }
    const hashes = stdout
      .split("\n")
      .filter((line) => line !== "" && !line.startsWith("#"))
      .map((line) => /** @type {string} */ (line.split(",").at(-1)).trim());
    if (hashes.length !== files.length) {
      throw new Error(`ffmpeg decoded ${hashes.length} of ${files.length} frames`);
    }
    return hashes;
  } finally {
    fs.rmSync(list, { force: true });
  }
}

/**
 * Delete each captured frame whose picture equals the frame before's, and give every
 * frame that stays its picture's hash (`picture`), which `composeStage` compares frames
 * by in place of their bytes.
 *
 * The disk policy for a take. A window camera delivers about 57 frames a second whether or
 * not the page changed (quick-window-frame: 1,487 frames of 2400x1640 JPEG at 0.6 MB each,
 * 850 MB for a 26 s take, of which 622 frames were distinct, 58% of them repeats). The
 * composite never uses a repeat, so deleting it right after capture leaves the video
 * identical and the take bounded by what changed, not by the camera's rate. Only
 * consecutive repeats go: a frame that equals an earlier one but not the one before (a
 * caret blinking back) is a change the stage must show and stays.
 *
 * Pictures are compared, not bytes: two JPEGs of slightly different pixels can decode to
 * the same picture, which a frame-exact check would then expect to see change and find
 * unchanged (quick-macos-frame, frames 895 and 896, on 2026-11-30). Lossy re-encoding is
 * not used: the frames are the footage, and a lower JPEG quality would change the master.
 * @template {{file: string, bytes: number}} Frame
 * @param {string} dir the frames directory
 * @param {Frame[]} frames in capture order
 * @returns {Promise<{kept: (Frame & {picture: string})[], dropped: number, bytes_before: number,
 *   bytes_after: number}>}
 */
export async function pruneRepeatedFrames(dir, frames) {
  const pictures = await pictureHashes(
    dir,
    frames.map((frame) => frame.file),
  );
  /** @type {(Frame & {picture: string})[]} */
  const kept = [];
  let previous = "";
  let bytesBefore = 0;
  let bytesAfter = 0;
  for (const [index, frame] of frames.entries()) {
    const picture = pictures[index];
    bytesBefore += frame.bytes;
    if (picture === previous) {
      fs.rmSync(path.join(dir, frame.file));
      continue;
    }
    previous = picture;
    bytesAfter += frame.bytes;
    kept.push({ ...frame, picture });
  }
  return {
    kept,
    dropped: frames.length - kept.length,
    bytes_before: bytesBefore,
    bytes_after: bytesAfter,
  };
}
