// What the stage draws over the footage, as pure functions of time: which captured frame
// is showing, where the cursor is and which one, click ripples, key badges, the caption,
// the chapter, and the zoom. The stage page (stage/stage.html) applies a state to the DOM;
// `verify.mjs` computes the same states to say which frames of the master must differ.
// Both import this file, as cli-animate's renderer and `verify` share one frame rule.
//
// Every value that reaches a pixel is rounded here first, to a step large enough that one
// step always changes the picture: a place to a device pixel, an opacity to a tenth or a
// twentieth, a zoom to a 250th of its travel. Two times with the same `stateKey` then draw
// the same frame, and two with different keys draw different ones, which is what lets the
// frame-exact check ask for a change exactly where the key changes.

/**
 * @typedef {{x: number, y: number, w: number, h: number}} Rect window CSS pixels
 * @typedef {{t: number, file: string, content?: number, damage?: Rect}} StageFrame a captured
 *   frame, shown from `t`; `content` is the index of the first frame with the same bytes,
 *   and `damage`, where it was worked out, bounds what differs from the frame before
 * @typedef {{t: number, x: number, y: number, cursor: string}} PointerPoint window CSS pixels
 * @typedef {{
 *   title: string,
 *   overlays: boolean,
 *   window: {width: number, height: number, scale: number},
 *   duration: number,
 *   frames: StageFrame[],
 *   pointer: PointerPoint[],
 *   clicks: {t: number, x: number, y: number}[],
 *   keys: {t: number, label: string}[],
 *   captions: {t0: number, t1: number, text: string}[],
 *   zooms: {t0: number, t1: number, rect: Rect, scale: number}[],
 *   chapters: {t: number, title: string}[],
 *   targets: {t: number, t1: number, step: number, name: string, rect: Rect}[],
 *   windowFrame?: {top: number, bars: {t: number, file: string}[]},
 * }} StageData times in seconds on the take clock; `overlays` is whether the stage draws its
 *   margin, chapter, title, key badges, and captions (scenario.mjs); `windowFrame`, when the camera filmed
 *   the window's frame, is the title bar's height in CSS pixels and its stills, each shown
 *   from `t`, and the stage then draws them above the content in place of a card
 * @typedef {{
 *   frame: number,
 *   seen: number,
 *   cursor: {x: number, y: number, kind: "arrow" | "hand" | "text"} | null,
 *   ripples: {x: number, y: number, radius: number, opacity: number}[],
 *   badges: {label: string, opacity: number}[],
 *   caption: {text: string, opacity: number} | null,
 *   chapter: string,
 *   zoom: {scale: number, x: number, y: number},
 *   titleBar: number,
 * }} StageState `titleBar` is the title-bar still to draw, or -1 for none; `frame` is the captured frame to draw, and `seen` the picture that shows:
 *   the `content` of the newest frame whose change is in view, which is `frame`'s own
 *   except under a zoom (`seenFrame`).
 */

/** The look of the composite: sizes in CSS pixels of the stage, times in seconds. */
export const LOOK = {
  // The background around the window: the chapter sits in the top band, the key badges
  // and the caption in the bottom one, so neither ever covers the app.
  margin: { top: 56, side: 40, bottom: 104 },
  // A still's margin: room for the window's shadow and nothing else. The framed window's
  // shadow (stage.html, `#window.framed`) blurs 56 px and falls 22 px, so it reaches 34 px
  // above the window, 56 px beside it, and 78 px below.
  stillMargin: { top: 36, side: 56, bottom: 80 },
  // With no text overlays (`overlays: false`), no margin: the video is the window, edge to
  // edge, with nothing added around it.
  bareMargin: { top: 0, side: 0, bottom: 0 },
  // A click's ripple: a ring that grows from `from` to `to` in radius while it fades.
  ripple: { seconds: 0.5, from: 5, to: 28, opacity: 0.6 },
  // A key's badge: how long it shows in all, and its fades in and out.
  badge: { seconds: 1.5, fadeIn: 0.1, fadeOut: 0.3 },
  // A caption's fades in and out; how long it shows is the scenario's.
  caption: { fade: 0.25 },
  // How long a zoom takes to arrive and to leave.
  zoom: { ramp: 0.6 },
  // Two pointer samples further apart than this are a rest between two moves, and the
  // cursor waits at the first; closer, it is drawn part-way between them.
  pointerGap: 0.06,
};

/** @param {number} value @param {number} step */
const snap = (value, step) => Math.round(value / step) * step;
/** @param {number} value */
const tidy = (value) => Math.round(value * 1000) / 1000;
/** @param {number} u */
const easeInOut = (u) => (u < 0.5 ? 4 * u * u * u : 1 - (-2 * u + 2) ** 3 / 2);

/**
 * The captured frame showing at `t`: the last one at or before it, or -1 before the first.
 * A frame is shown from the first output frame at or after its own time, cli-animate's
 * rule.
 * @param {StageFrame[]} frames @param {number} t
 */
export function frameAt(frames, t) {
  let low = 0;
  let high = frames.length - 1;
  let found = -1;
  while (low <= high) {
    const middle = (low + high) >> 1;
    if (frames[middle].t <= t) {
      found = middle;
      low = middle + 1;
    } else {
      high = middle - 1;
    }
  }
  return found;
}

/**
 * Where the cursor's tip is at `t`, in window CSS pixels, on the device-pixel grid.
 * @param {StageData} stage @param {number} t
 * @returns {StageState["cursor"]}
 */
export function cursorAt(stage, t) {
  const points = stage.pointer;
  if (points.length === 0) {
    return null;
  }
  let at = 0;
  for (let low = 0, high = points.length - 1; low <= high; ) {
    const middle = (low + high) >> 1;
    if (points[middle].t <= t) {
      at = middle;
      low = middle + 1;
    } else {
      high = middle - 1;
    }
  }
  const from = points[at];
  const to = points[at + 1];
  let { x, y } = from;
  if (to !== undefined && t > from.t && to.t - from.t <= LOOK.pointerGap) {
    const u = (t - from.t) / (to.t - from.t);
    x = from.x + (to.x - from.x) * u;
    y = from.y + (to.y - from.y) * u;
  }
  const pixel = 1 / stage.window.scale;
  const kind = from.cursor === "pointer" ? "hand" : from.cursor === "text" ? "text" : "arrow";
  return { x: tidy(snap(x, pixel)), y: tidy(snap(y, pixel)), kind };
}

/** @param {StageData} stage @param {number} t @returns {StageState["ripples"]} */
export function ripplesAt(stage, t) {
  const { seconds, from, to, opacity } = LOOK.ripple;
  /** @type {StageState["ripples"]} */
  const ripples = [];
  for (const click of stage.clicks) {
    const u = (t - click.t) / seconds;
    if (u >= 0 && u < 1) {
      ripples.push({
        x: click.x,
        y: click.y,
        radius: tidy(snap(from + (to - from) * (1 - (1 - u) ** 3), 0.5)),
        opacity: tidy(Math.max(snap(opacity * (1 - u), 0.05), 0.05)),
      });
    }
  }
  return ripples;
}

/**
 * An overlay's opacity at `since` seconds into a life of `seconds`, in tenths.
 * @param {number} since @param {number} seconds @param {number} fadeIn @param {number} fadeOut
 */
function fade(since, seconds, fadeIn, fadeOut) {
  if (since < 0 || since >= seconds) {
    return 0;
  }
  const rising = fadeIn > 0 ? since / fadeIn : 1;
  const falling = fadeOut > 0 ? (seconds - since) / fadeOut : 1;
  return tidy(Math.max(snap(Math.min(rising, falling, 1), 0.1), 0.1));
}

/** @param {StageData} stage @param {number} t @returns {StageState["badges"]} */
export function badgesAt(stage, t) {
  const { seconds, fadeIn, fadeOut } = LOOK.badge;
  return stage.keys
    .map((key) => ({ label: key.label, opacity: fade(t - key.t, seconds, fadeIn, fadeOut) }))
    .filter((badge) => badge.opacity > 0);
}

/** @param {StageData} stage @param {number} t @returns {StageState["caption"]} */
export function captionAt(stage, t) {
  for (const caption of stage.captions) {
    const opacity = fade(
      t - caption.t0,
      caption.t1 - caption.t0,
      LOOK.caption.fade,
      LOOK.caption.fade,
    );
    if (opacity > 0) {
      return { text: caption.text, opacity };
    }
  }
  return null;
}

/**
 * The zoom at `t`: the transform of the window's contents, a scale about the top left
 * corner after a shift, which brings the zoomed rectangle's middle toward the window's
 * and never shows past the footage's edge.
 * @param {StageData} stage @param {number} t @returns {StageState["zoom"]}
 */
export function zoomAt(stage, t) {
  const { ramp } = LOOK.zoom;
  for (const zoom of stage.zooms) {
    const amount = Math.min((t - zoom.t0) / ramp, (zoom.t1 + ramp - t) / ramp, 1);
    if (amount <= 0) {
      continue;
    }
    const a = snap(easeInOut(amount), 1 / 250);
    if (a === 0) {
      continue;
    }
    const { width, height } = stage.window;
    const scale = 1 + (zoom.scale - 1) * a;
    const middleX = width / 2 + (zoom.rect.x + zoom.rect.w / 2 - width / 2) * a;
    const middleY = height / 2 + (zoom.rect.y + zoom.rect.h / 2 - height / 2) * a;
    return {
      scale: tidy(scale),
      x: tidy(Math.min(Math.max(width / 2 - middleX * scale, width - width * scale), 0)),
      y: tidy(Math.min(Math.max(height / 2 - middleY * scale, height - height * scale), 0)),
    };
  }
  return { scale: 1, x: 0, y: 0 };
}

/**
 * The newest captured frame, up to `frame`, that changed something inside what a zoom
 * shows. Zoomed in, a frame that changed only a part of the window now out of view draws
 * the same picture as the frame before it, so it is no change to ask the master for.
 * @param {StageData} stage @param {number} frame @param {StageState["zoom"]} zoom
 */
export function seenFrame(stage, frame, zoom) {
  if (zoom.scale === 1) {
    return frame;
  }
  const { width, height } = stage.window;
  const left = -zoom.x / zoom.scale;
  const top = -zoom.y / zoom.scale;
  const right = left + width / zoom.scale;
  const bottom = top + height / zoom.scale;
  let seen = frame;
  while (seen > 0) {
    const damage = stage.frames[seen].damage;
    const inView =
      damage === undefined ||
      (damage.x < right &&
        damage.x + damage.w > left &&
        damage.y < bottom &&
        damage.y + damage.h > top);
    if (inView) {
      break;
    }
    seen -= 1;
  }
  return seen;
}

/** @param {StageData} stage @param {number} t */
export function chapterAt(stage, t) {
  let title = "";
  for (const chapter of stage.chapters) {
    if (chapter.t <= t) {
      title = chapter.title;
    }
  }
  return title;
}

/**
 * The stage's size in CSS pixels: the window, its title bar when the frame is drawn, and
 * the margins, rounded up to even numbers, which 4:2:0 video needs. A still has the still
 * margins, and a stage with no text overlays none.
 * @param {StageData} stage @param {{still?: boolean}} [options]
 */
export function stageSize(stage, options = {}) {
  const even = (/** @type {number} */ n) => 2 * Math.ceil(n / 2);
  const { top, side, bottom } = marginOf(stage, options);
  return {
    width: even(stage.window.width + 2 * side),
    height: even(stage.window.height + (stage.windowFrame?.top ?? 0) + top + bottom),
  };
}

/**
 * The margin around the window: a still's, none with no text overlays, else the margin
 * the chapter, badges, and captions sit in.
 * @param {StageData} stage @param {{still?: boolean}} [options]
 */
export function marginOf(stage, options = {}) {
  if (options.still) {
    return LOOK.stillMargin;
  }
  return stage.overlays === false ? LOOK.bareMargin : LOOK.margin;
}

/** @param {StageData} stage @param {number} t @returns {StageState} */
export function stateAt(stage, t) {
  const frame = frameAt(stage.frames, t);
  const zoom = zoomAt(stage, t);
  const seen = seenFrame(stage, frame, zoom);
  return {
    frame,
    seen: stage.frames[seen]?.content ?? seen,
    cursor: cursorAt(stage, t),
    ripples: ripplesAt(stage, t),
    // With no text overlays, no key badge, caption, or chapter is drawn.
    badges: stage.overlays === false ? [] : badgesAt(stage, t),
    caption: stage.overlays === false ? null : captionAt(stage, t),
    chapter: stage.overlays === false ? "" : chapterAt(stage, t),
    zoom,
    titleBar: stage.windowFrame === undefined ? -1 : frameAt(stage.windowFrame.bars, t),
  };
}

/**
 * Two states with the same key draw the same picture: everything but which captured frame
 * is drawn, since `seen` says what of it shows.
 * @param {StageState} state
 */
export const stateKey = (state) => JSON.stringify({ ...state, frame: undefined });

/**
 * The time of every output frame whose picture differs from the frame before: the
 * stage's `eventTimes`, on the output's own grid. The renderer shows frame `i` at
 * `min(i / fps, duration)`, so the last frame is asked for at the duration itself.
 * @param {StageData} stage @param {number} fps
 * @returns {number[]}
 */
export function eventTimes(stage, fps) {
  /** @type {number[]} */
  const times = [];
  let previous = stateKey(stateAt(stage, 0));
  for (let i = 1; i <= Math.ceil(stage.duration * fps); i++) {
    const t = Math.min(i / fps, stage.duration);
    const key = stateKey(stateAt(stage, t));
    if (key !== previous) {
      times.push(t);
      previous = key;
    }
  }
  return times;
}
