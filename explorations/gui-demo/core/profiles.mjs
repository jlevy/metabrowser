// Borrowed from fdu: packages/cli-animate/src/profiles.ts at commit 9d6dba3c.
// A port from TypeScript to JavaScript with JSDoc types and this repository's formatting;
// the level table and the comments are unchanged, so consolidating the two is a diff.
//
// One change to the arguments, made twice and marked where it is made: a `setparams`
// filter that tags each frame with the primaries and transfer the profile names. With
// ffmpeg 7.1.1 the `-color_primaries` and `-color_trc` output options alone leave both
// unknown in the stream, on the master and on `web` alike (ffprobe, 2026-11-30): the
// encoder takes them from the frames it is handed, and neither piped PNGs nor `scale` set
// them. The spike's `verify` checks the tags, which cli-animate lists as a follow-up; the
// same fix belongs in cli-animate. Borrowed code is folded back into cli-animate when the
// core is extracted (see README.md, "Borrowed Files").

/**
 * Delivery profiles. `render` captures once, to a lossless RGB master, and derives every
 * other delivery from the master, so `verify` and every delivery see the same frames.
 *
 * - The master keeps the screenshots exactly (RGB, lossless) and is tagged sRGB.
 * - `web` converts with an explicit BT.709 matrix to limited range and tags the stream:
 *   untagged video of 720 lines or more is read as BT.709, so a BT.601 conversion (ffmpeg's
 *   default) shifts saturated terminal colours. The H.264 level is pinned to the lowest
 *   the frame size and rate allow; left alone, `-tune animation` raises the reference
 *   frames and x264 tags levels many hardware decoders refuse. B-frames are off, since
 *   some players freeze on the first frame with them.
 * - `gif` is for READMEs: 50 fps, a 256-colour palette without dithering, at 1× width. A GIF
 *   delay is whole centiseconds and browsers play 1 cs or less as 10 cs, so 2 cs (50 fps)
 *   is the smoothest rate that plays as encoded. On the 25.3 s framed macOS take (1200 px
 *   wide), 25 fps came to 9.7 MB, 33⅓ fps (3 cs) to 12.3 MB, and 50 fps to 15.4 MB; a
 *   palette with a transparent entry made the same bytes.
 */

export const PROFILE_NAMES = /** @type {const} */ (["web", "master", "gif"]);
/** @typedef {(typeof PROFILE_NAMES)[number]} ProfileName */

/**
 * @typedef {{
 *   name: ProfileName,
 *   extension: ".mp4" | ".gif",
 *   description: string,
 *   deriveArgs: (info: {width: number, height: number, fps: number, scale: number}) => string[],
 * }} Profile `deriveArgs` gives the ffmpeg output arguments to make this profile from the
 *   master.
 */

/**
 * Arguments that encode piped PNG frames into the lossless RGB master.
 * @param {number} fps
 * @returns {string[]}
 */
export function masterArgs(fps) {
  // biome-ignore format: one ffmpeg option and its value per group, as in the original
  return [
    // Not in the original: see the header.
    "-vf", "setparams=color_primaries=bt709:color_trc=iec61966-2-1",
    "-c:v", "libx264rgb", "-preset", "medium", "-crf", "0", "-g", String(fps * 10),
    "-color_primaries", "bt709", "-color_trc", "iec61966-2-1", "-colorspace", "rgb",
    "-movflags", "+faststart",
  ];
}

// H.264 Annex A limits: [level, max macroblocks per second, max frame size in macroblocks].
/** @type {[string, number, number][]} */
const H264_LEVELS = [
  ["3.1", 108_000, 3_600],
  ["3.2", 216_000, 5_120],
  ["4.0", 245_760, 8_192],
  ["4.1", 245_760, 8_192],
  ["4.2", 522_240, 8_704],
  ["5.0", 589_824, 22_080],
  ["5.1", 983_040, 36_864],
  ["5.2", 2_073_600, 36_864],
  ["6.0", 4_177_920, 139_264],
  ["6.1", 8_355_840, 139_264],
  ["6.2", 16_711_680, 139_264],
];

/**
 * The lowest H.264 level whose frame-size and macroblock-rate limits admit this video.
 * @param {number} width @param {number} height @param {number} fps
 * @returns {string}
 */
export function h264Level(width, height, fps) {
  const frame = Math.ceil(width / 16) * Math.ceil(height / 16);
  const found = H264_LEVELS.find(([, mbps, fs]) => frame <= fs && frame * fps <= mbps);
  if (!found) {
    throw new Error(`no H.264 level admits ${width}x${height} at ${fps} fps`);
  }
  return found[0];
}

/** @type {Record<ProfileName, Profile>} */
export const PROFILES = {
  web: {
    name: "web",
    extension: ".mp4",
    description: "H.264 High 4:2:0, CRF 16, pinned level, no B-frames, BT.709; plays everywhere",
    // biome-ignore format: one ffmpeg option and its value per group, as in the original
    deriveArgs: ({ width, height, fps }) => [
      // The `setparams` filter is not in the original: see the header.
      "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709",
      "-c:v", "libx264", "-preset", "slow", "-crf", "16", "-tune", "animation",
      "-profile:v", "high", "-level:v", h264Level(width, height, fps), "-bf", "0", "-g", String(fps * 5),
      "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
      "-an", "-movflags", "+faststart",
    ],
  },
  master: {
    name: "master",
    extension: ".mp4",
    description: "lossless RGB H.264, sRGB; the capture itself, used by verify",
    deriveArgs: () => ["-c", "copy"],
  },
  gif: {
    name: "gif",
    extension: ".gif",
    description: "50 fps, 256 colours, no dithering, 1× width; for READMEs",
    deriveArgs: ({ width, scale }) => [
      "-vf",
      `fps=50,scale=${Math.round(width / scale)}:-1:flags=lanczos,split[a][b];` +
        "[a]palettegen=max_colors=256:stats_mode=full[p];[b][p]paletteuse=dither=none:diff_mode=rectangle",
      "-loop",
      "0",
    ],
  },
};

/**
 * @param {string} name
 * @returns {Profile}
 */
export function profile(name) {
  if (!(/** @type {readonly string[]} */ (PROFILE_NAMES).includes(name))) {
    throw new Error(`unknown profile "${name}"; choose one of ${PROFILE_NAMES.join(", ")}`);
  }
  return PROFILES[/** @type {ProfileName} */ (name)];
}
