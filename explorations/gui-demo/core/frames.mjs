// Borrowed from fdu: packages/cli-animate/src/verify.ts at commit 9d6dba3c.
// The frame-placement arithmetic of `verify`, ported from TypeScript to JavaScript with
// JSDoc types and this repository's formatting: `firstFrameAtOrAfter`,
// `expectedChangeFrames`, and `parseChangedFrames` are unchanged. The `verify` function
// itself is not borrowed: it reads a terminal cast, and the spike's own `verify.mjs` reads
// a take. `changedFramesByHash` is new, and says below why a composite needs it. Nothing
// borrowed outlives the spike (see README.md, "Borrowed Files").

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
