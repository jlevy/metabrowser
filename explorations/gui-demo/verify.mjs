// The checks a video must pass: the frame-exact check on the lossless master, and the take
// checks of the research brief's question 8 that are cheap now.
//
//   node explorations/gui-demo/verify.mjs [--take DIR] [--out PATH-WITHOUT-EXTENSION]
//     [--overlays | --no-overlays]
//   node explorations/gui-demo/verify.mjs [--take DIR] --still FILE.png
//
// A still runs the checks of the take (waits, input, holds, hygiene) and `still`: the PNG
// is the size the stage draws a still and keeps its alpha, so the shadow sits on whatever
// page shows it.
//
// | Check | Brief | Holds when |
// | --- | --- | --- |
// | `waits` | 1 | every wait resolved before its bound |
// | `input` | 2 | every event the driver sent reached the page, trusted, and nothing untrusted did |
// | `holds` | 4 | no hold shows a busy state (targets.yaml, `busy`) |
// | `loading` | 4 | nothing filmed shows a busy state, in a wait, a hold, or the tail |
// | `frames` | 5 | the master changes on exactly the frames where the stage's state does |
// | `cursor` | 6 | the page saw one press for each click step, and at each press's frame the modelled and drawn cursor's tip is inside the target's rectangle; with no click and no press, not applicable |
// | `captions` | 7 | no caption covers the cursor or a target, and each stays long enough to read; with overlays off, none is drawn |
// | `hygiene` | 8 | nothing a viewer could read names this machine, its user, or its paths, outside the scenario's allowed strings, which never pass a path |
// | `delivery` | 10 | the web MP4 has the level, pixel format, and color tags its profile sets |
//
// Checks 3 and 9, promptness and camera weight, need bounds that come from measurements;
// the README's results table has the measurements. The step latencies are printed here
// without a verdict.
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { captionMinSeconds, composeStage } from "./core/composition.mjs";
import { changedFramesByHash, expectedChangeFrames, firstFrameAtOrAfter } from "./core/frames.mjs";
import { cursorAt, eventTimes, stageSize, zoomAt } from "./core/overlays.mjs";
import { h264Level } from "./core/profiles.mjs";
import { loadScenario } from "./core/scenario.mjs";
import { ofKind, readTrack } from "./core/track.mjs";
import { CORPUS, DEMO_HOME, REPO } from "./corpus.mjs";
import { runBounded } from "./lifecycle.mjs";
import { probe } from "./render.mjs";
import { defaultVideoPaths, option, overlaysFlag } from "./take.mjs";

/**
 * @typedef {{name: string, ok: boolean, summary: string, details: string[]}} Check
 * @typedef {{x: number, y: number, w: number, h: number}} Rect
 */

// The bound on decoding the master to hash its frames: 73 s for the 1,548 frames of a
// 2400x1704 master of a 26 s take (quick-macos-frame) at a load average of 20 on 10 cores
// (2026-12-01), so about 0.05 s a frame. The longest take TAKE_BOUND_MS lets run, 240 s,
// is about 14,400 frames at 60 fps, which comes to about 670 s.
const FRAMEHASH_BOUND_MS = 900000;
// The bound on the whole command: the frame hash, and a minute for the rest, which reads
// the track and the composite and runs one ffprobe and, under a zoom, a decode a frame
// (each bounded where it runs). It is the bound make.mjs gives this step.
export const VERIFY_BOUND_MS = FRAMEHASH_BOUND_MS + 60000;

// How far outside a rectangle a point may be and still count as on it: half a device
// pixel at scale 2, which is how finely the cursor and a rectangle's edges are placed.
const EDGE_PX = 0.5;
/** The driver's name for each event and the page's. */
const SEEN_AS = /** @type {Record<string, string>} */ ({
  mousePressed: "mousedown",
  mouseReleased: "mouseup",
  mouseMoved: "mousemove",
  mouseWheel: "wheel",
  keyDown: "keydown",
  keyUp: "keyup",
});

/** @param {Rect} a @param {Rect} b */
const overlap = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
/** @param {{x: number, y: number}} point @param {Rect} rect @param {number} slack */
const inside = (point, rect, slack) =>
  point.x >= rect.x - slack &&
  point.x <= rect.x + rect.w + slack &&
  point.y >= rect.y - slack &&
  point.y <= rect.y + rect.h + slack;
/** @param {number} value */
const ms = (value) => `${Math.round(value * 10) / 10} ms`;
/** @param {string} text */
const literal = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** @param {import("./core/track.mjs").TrackRecord[]} records @returns {Check} */
function checkWaits(records) {
  const waits = ofKind(records, "wait");
  const failed = waits.filter((wait) => !wait.ok);
  return {
    name: "waits",
    ok: failed.length === 0 && ofKind(records, "end")[0]?.ok === true,
    summary: `${waits.length - failed.length} of ${waits.length} waits resolved before their bound`,
    details: failed.map(
      (wait) => `step ${wait.step + 1} ${wait.wait}: ${wait.failing?.join("; ")}`,
    ),
  };
}

/** @param {import("./core/track.mjs").TrackRecord[]} records @returns {Check} */
function checkInput(records) {
  const inputs = ofKind(records, "input");
  const untrusted = inputs.filter((input) => !input.trusted);
  /** @type {string[]} */
  const details = untrusted.map((input) => `untrusted ${input.type} at ${input.t} s`);
  /** @type {number[]} */
  const delays = [];
  let matched = 0;
  let sentCount = 0;
  for (const [sentType, seenType] of Object.entries(SEEN_AS)) {
    const sent = ofKind(records, "sent").filter((event) => event.type === sentType);
    const seen = inputs.filter((input) => input.type === seenType);
    sentCount += sent.length;
    if (seenType === "mousemove" || seenType === "wheel") {
      // A browser may hand a page several moves or wheel turns as one event.
      if (seen.length > sent.length || (sent.length > 0 && seen.length === 0)) {
        details.push(`${sent.length} ${sentType} sent, ${seen.length} ${seenType} seen`);
      } else {
        matched += sent.length;
      }
      continue;
    }
    if (sent.length !== seen.length) {
      details.push(`${sent.length} ${sentType} sent, ${seen.length} ${seenType} seen`);
      continue;
    }
    sent.forEach((event, index) => {
      const arrived = seen[index];
      if (event.key !== undefined && event.key !== arrived.key) {
        details.push(`sent key ${event.key}, the page saw ${arrived.key}`);
      } else {
        matched += 1;
        delays.push((arrived.t - event.t) * 1000);
      }
    });
  }
  const sorted = delays.toSorted((a, b) => a - b);
  const spread =
    sorted.length === 0
      ? ""
      : `; the page's event time minus the driver's send time: ${ms(sorted[0])} to ${ms(/** @type {number} */ (sorted.at(-1)))}, median ${ms(sorted[sorted.length >> 1])}`;
  return {
    name: "input",
    ok: details.length === 0 && sentCount > 0,
    summary: `${matched} of ${sentCount} events sent arrived, ${inputs.length - untrusted.length} of ${inputs.length} seen were trusted${spread}`,
    details,
  };
}

/** @param {import("./core/track.mjs").TrackRecord[]} records @returns {Check} */
function checkHolds(records) {
  const steps = ofKind(records, "step");
  const busy = ofKind(records, "busy");
  /** @type {string[]} */
  const details = [];
  let holds = 0;
  for (const begin of steps.filter((step) => step.phase === "begin" && step.hold > 0)) {
    const end = steps.find((step) => step.phase === "end" && step.step === begin.step);
    if (end === undefined) {
      continue;
    }
    holds += 1;
    // The hold is the step's last `hold` seconds: whatever came before it was the wait.
    const from = end.t - begin.hold;
    busy.forEach((state, index) => {
      const until = busy[index + 1]?.t ?? Number.POSITIVE_INFINITY;
      const shown = Math.min(until, end.t) - Math.max(state.t, from);
      if (state.busy.length > 0 && shown > 0) {
        details.push(
          `step ${begin.step + 1} (${begin.verb} ${begin.argument}): ${state.busy.join(", ")} ` +
            `shown for ${Math.round(shown * 1000)} ms of its ${begin.hold} s hold`,
        );
      }
    });
  }
  return {
    name: "holds",
    ok: details.length === 0,
    summary: `${holds} holds, ${details.length} busy states shown in them`,
    details,
  };
}

/**
 * Nothing the film shows is loading: the holds check's rule over the whole filmed time,
 * from the scenario's start to the take's `end` record, waits and the tail included. A
 * wait shows what it waits for, so a placeholder in one is on screen as surely as in a
 * hold (mb-8x43), and the film runs, and a still is drawn, up to the end record, past the
 * last step's end.
 * @param {import("./core/track.mjs").TrackRecord[]} records @returns {Check}
 */
export function checkLoading(records) {
  const steps = ofKind(records, "step");
  const busy = ofKind(records, "busy");
  const end =
    ofKind(records, "end")[0]?.t ?? steps.findLast((step) => step.phase === "end")?.t ?? 0;
  /** @type {string[]} */
  const details = [];
  busy.forEach((state, index) => {
    const from = Math.max(state.t, 0);
    const until = Math.min(busy[index + 1]?.t ?? Number.POSITIVE_INFINITY, end);
    if (state.busy.length === 0 || until <= from) {
      return;
    }
    const step = steps.findLast((each) => each.phase === "begin" && each.t <= from);
    const at =
      step === undefined
        ? "before the first step"
        : `step ${step.step + 1} (${step.verb} ${step.argument})`;
    const where = (state.where ?? []).slice(0, 2).map((each) => each.slice(0, 60));
    details.push(
      `${at}: ${state.busy.join(", ")} shown for ${Math.round((until - from) * 1000)} ms at ` +
        `${from.toFixed(2)} s${where.length > 0 ? `: ${where.join("; ")}` : ""}`,
    );
  });
  return {
    name: "loading",
    ok: details.length === 0,
    summary: `${details.length} busy states shown in ${end.toFixed(1)} s filmed`,
    details,
  };
}

/**
 * @param {import("./core/overlays.mjs").StageData} data @param {string} master
 * @param {number} fps @param {number} frames
 * @returns {Check}
 */
function checkFrames(data, master, fps, frames) {
  const expected = expectedChangeFrames(eventTimes(data, fps), fps);
  const result = spawnSync(
    "ffmpeg",
    ["-loglevel", "error", "-i", master, "-map", "0:v:0", "-f", "framehash", "-"],
    { encoding: "utf8", maxBuffer: 256 * 1024 * 1024, timeout: FRAMEHASH_BOUND_MS },
  );
  if (result.status !== 0) {
    return {
      name: "frames",
      ok: false,
      summary: `ffmpeg could not read ${master}`,
      details: [(result.stderr ?? "").trim() || String(result.error ?? result.signal)],
    };
  }
  const observed = changedFramesByHash(result.stdout);
  const missing = [...expected].filter((f) => !observed.changed.has(f)).sort((a, b) => a - b);
  const unexpected = [...observed.changed].filter((f) => !expected.has(f)).sort((a, b) => a - b);
  /** @type {string[]} */
  const details = [];
  if (observed.frames !== frames) {
    details.push(`the master has ${observed.frames} frames, the render wrote ${frames}`);
  }
  if (missing.length > 0) {
    details.push(`expected a change and saw none at frames ${missing.slice(0, 20).join(", ")}`);
  }
  if (unexpected.length > 0) {
    details.push(`saw a change none was expected at frames ${unexpected.slice(0, 20).join(", ")}`);
  }
  return {
    name: "frames",
    ok: details.length === 0,
    summary:
      `${expected.size} frames expected to change, ${observed.changed.size} changed, ` +
      `${missing.length} missing, ${unexpected.length} unexpected, of ${observed.frames}`,
    details,
  };
}

/**
 * A point of the stage as a point of the window's contents: out of the stage's margin,
 * then back through the zoom.
 * @param {{x: number, y: number}} point @param {Rect} frame
 * @param {{scale: number, x: number, y: number}} zoom
 */
const toWindow = (point, frame, zoom) => ({
  x: (point.x - frame.x - zoom.x) / zoom.scale,
  y: (point.y - frame.y - zoom.y) / zoom.scale,
});
/**
 * A rectangle of the window's contents as one of the stage.
 * @param {Rect} rect @param {Rect} frame @param {{scale: number, x: number, y: number}} zoom
 * @returns {Rect}
 */
const toStage = (rect, frame, zoom) => ({
  x: frame.x + zoom.x + rect.x * zoom.scale,
  y: frame.y + zoom.y + rect.y * zoom.scale,
  w: rect.w * zoom.scale,
  h: rect.h * zoom.scale,
});

/**
 * Whether the cursor, modelled and drawn, is on its target at each press.
 *
 * A take that clicks nothing, no click step and no press the page saw, has nothing to
 * check: it passes, and its summary says the check did not apply. A take with a click
 * step must show the page one press for each, so a click the track lost fails rather
 * than leaving nothing to check.
 * @param {import("./core/track.mjs").TrackRecord[]} records
 * @param {import("./core/overlays.mjs").StageData} data @param {any[]} composite
 * @param {number} fps
 * @returns {Check}
 */
export function checkCursor(records, data, composite, fps) {
  const clicks = ofKind(records, "step").filter(
    (step) => step.phase === "begin" && step.verb === "click",
  );
  const presses = ofKind(records, "input").filter((input) => input.type === "mousedown");
  if (clicks.length === 0 && presses.length === 0) {
    return {
      name: "cursor",
      ok: true,
      summary: "not applicable: no clicks to check, as the scenario has no click step",
      details: [],
    };
  }
  /** @type {string[]} */
  const details = [];
  for (const press of presses) {
    const target = data.targets.findLast((candidate) => candidate.t <= press.t);
    if (target === undefined) {
      details.push(`a press at ${press.t} s has no target before it`);
      continue;
    }
    const frame = firstFrameAtOrAfter(press.t, fps);
    const t = Math.min(frame / fps, data.duration);
    // The cursor the model places, and the one the stage page measured in the picture
    // that frame shows: the last screenshot at or before it.
    const modelled = cursorAt(data, t);
    const drawn = composite.findLast((entry) => entry.frame <= frame);
    const measured =
      drawn?.tip == null ? null : toWindow(drawn.tip, drawn.window, zoomAt(data, drawn.t));
    for (const [what, tip] of /** @type {[string, {x: number, y: number} | null][]} */ ([
      ["modelled", modelled],
      ["drawn", measured],
    ])) {
      if (tip === null || !inside(tip, target.rect, EDGE_PX)) {
        details.push(
          `frame ${frame}, ${target.name}: the ${what} cursor is at ` +
            `${tip === null ? "nowhere" : `${tip.x.toFixed(1)},${tip.y.toFixed(1)}`}, outside ` +
            `${JSON.stringify(target.rect)}`,
        );
      }
    }
  }
  // A press's two misses, modelled and drawn, share the text before the first comma.
  const onTarget = presses.length - new Set(details.map((line) => line.split(",")[0])).size;
  if (presses.length !== clicks.length) {
    details.unshift(`${clicks.length} click steps, and the page saw ${presses.length} presses`);
  }
  return {
    name: "cursor",
    ok: details.length === 0,
    summary: `${presses.length} clicks, the cursor on its target at ${onTarget}`,
    details,
  };
}

/**
 * @param {import("./core/overlays.mjs").StageData} data @param {any[]} composite
 * @param {number} minSeconds
 * @returns {Check}
 */
export function checkCaptions(data, composite, minSeconds) {
  if (!data.overlays) {
    // No text overlays (scenario.mjs, `overlays`): no caption may be drawn at all.
    const drawn = composite.filter((entry) => entry.caption !== null).length;
    return {
      name: "captions",
      ok: drawn === 0,
      summary: `text overlays off: ${drawn} of ${composite.length} drawn frames show a caption`,
      details: drawn === 0 ? [] : [`${drawn} frames show a caption with overlays off`],
    };
  }
  /** @type {Set<string>} */
  const details = new Set();
  let frames = 0;
  for (const entry of composite) {
    if (entry.caption === null) {
      continue;
    }
    frames += 1;
    const zoom = zoomAt(data, entry.t);
    if (entry.tip !== null && inside(entry.tip, entry.caption, 0)) {
      details.add(`a caption covers the cursor at frame ${entry.frame}`);
    }
    // The target in play: located at or before this frame, by a step not yet over.
    const target = data.targets.findLast(
      (candidate) => candidate.t <= entry.t && entry.t < candidate.t1,
    );
    if (target !== undefined && overlap(entry.caption, toStage(target.rect, entry.window, zoom))) {
      details.add(`a caption covers ${target.name}, first at frame ${entry.frame}`);
    }
  }
  for (const caption of data.captions) {
    // The stage gives a caption way to the next one and to the end of the take
    // (core/composition.mjs). Only the end may cut one short: a caption the next replaces
    // before a viewer can read it is the scenario's to fix, by a longer hold or a later
    // caption.
    const cutByEnd = caption.t1 === data.duration;
    if (caption.t1 - caption.t0 < minSeconds - 1e-6 && !cutByEnd) {
      details.add(`"${caption.text}" shows for ${(caption.t1 - caption.t0).toFixed(2)} s`);
    }
  }
  const shortest = Math.min(...data.captions.map((caption) => caption.t1 - caption.t0));
  return {
    name: "captions",
    ok: details.size === 0 && data.captions.length > 0,
    summary:
      `${data.captions.length} captions over ${frames} drawn frames, the shortest ` +
      `${shortest.toFixed(2)} s; none covers the cursor or a target`,
    details: [...details],
  };
}

/**
 * A hygiene rule: its name, its pattern, and whether an allowed string hides what it
 * finds. No allowance hides a path: a path names this machine wherever it appears.
 * @typedef {{name: string, pattern: RegExp, allowable: boolean}} HygieneRule
 */

/**
 * What the hygiene check denies in visible text.
 *
 * The demo server runs with the demo home as HOME, so the page shows the corpus as
 * `~/src/metabrowser` (corpus.mjs), which no rule denies. The demo home's own path, the
 * corpus's parent, is denied both absolute and as the developer's `~` writes it.
 * @param {string[]} deny the scenario's own words (`hygiene.deny`)
 * @returns {HygieneRule[]}
 */
export function hygieneRules(deny) {
  const home = os.homedir();
  const host = os.hostname().split(".")[0];
  const demoHomeFromHome = path.relative(home, DEMO_HOME);
  /** @param {string} name @param {RegExp} pattern @returns {HygieneRule} */
  const pathRule = (name, pattern) => ({ name, pattern, allowable: false });
  /** @param {string} name @param {RegExp} pattern @returns {HygieneRule} */
  const wordRule = (name, pattern) => ({ name, pattern, allowable: true });
  return [
    pathRule("the home directory", new RegExp(literal(home))),
    pathRule("a path under /Users or /home", /\/(?:Users|home)\/[\w.-]+/),
    // The name as a word of its own, in any case: `jlevy` on a public pull request is not
    // the user `levy`, and `Levy` is.
    wordRule(
      "the user name",
      new RegExp(`(?<![\\w-])${literal(os.userInfo().username)}(?![\\w-])`, "i"),
    ),
    wordRule("the host name", new RegExp(literal(host), "i")),
    pathRule("the checkout's path", new RegExp(literal(path.relative(home, REPO)))),
    pathRule("the demo home's real path", new RegExp(literal(DEMO_HOME))),
    ...(demoHomeFromHome.startsWith("..") || path.isAbsolute(demoHomeFromHome)
      ? []
      : [
          pathRule(
            "the demo home's real path from ~",
            new RegExp(literal(`~/${demoHomeFromHome}`)),
          ),
        ]),
    pathRule("an agent's worktree", /\.claude\/worktrees/),
    ...deny.map((denied) => wordRule(`"${denied}"`, new RegExp(literal(denied), "i"))),
  ];
}

/** What an allowed string's text becomes: neither a word's character nor a hyphen. */
const HYGIENE_MASK = "\0";

/**
 * Where a text breaks the hygiene rules: each rule's first match.
 *
 * Every exact occurrence of an allowed string (`hygiene.allow`) is masked before the
 * allowable rules run, with a character no rule matches as part of a word, so a name the
 * allowance covers passes and the same name anywhere else fails. The path rules read the
 * text unmasked. Masking keeps the text's length, so an index is the unmasked text's.
 * @param {string} text @param {HygieneRule[]} rules @param {string[]} allowed
 * @returns {{name: string, index: number}[]}
 */
export function hygieneBreaks(text, rules, allowed) {
  // One unit for one unit: indexOf counts UTF-16 units, and so does split("").
  const masked = text.split("");
  for (const each of allowed.filter((each) => each !== "")) {
    for (let at = text.indexOf(each); at !== -1; at = text.indexOf(each, at + 1)) {
      masked.fill(HYGIENE_MASK, at, at + each.length);
    }
  }
  const maskedText = masked.join("");
  /** @type {{name: string, index: number}[]} */
  const found = [];
  for (const rule of rules) {
    const match = rule.pattern.exec(rule.allowable ? maskedText : text);
    if (match) {
      found.push({ name: rule.name, index: match.index });
    }
  }
  return found;
}

/**
 * @param {import("./core/track.mjs").TrackRecord[]} records
 * @param {import("./core/overlays.mjs").StageData} data
 * @param {{deny?: string[], allow?: {text: string, reason: string}[]}} hygiene the
 *   scenario's `hygiene` block
 * @returns {Check}
 */
function checkHygiene(records, data, hygiene) {
  const rules = hygieneRules(hygiene.deny ?? []);
  const allowed = (hygiene.allow ?? []).map((allowance) => allowance.text);
  const texts = [
    ...ofKind(records, "text").map((text) => ({
      where: `step ${text.step + 1} ${text.when}`,
      text: `${text.title}\n${text.text}`,
    })),
    {
      where: "the stage's own words",
      text: [
        data.title,
        ...data.captions.map((c) => c.text),
        ...data.chapters.map((c) => c.title),
      ].join("\n"),
    },
  ];
  /** @type {string[]} */
  const details = [];
  let characters = 0;
  for (const { where, text } of texts) {
    characters += text.length;
    for (const { name, index } of hygieneBreaks(text, rules, allowed)) {
      details.push(
        `${where}: ${name} (${JSON.stringify(text.slice(Math.max(index - 20, 0), index + 40))})`,
      );
    }
  }
  return {
    name: "hygiene",
    ok: details.length === 0 && texts.length > 1,
    summary:
      `${texts.length} dumps of visible text, ${characters} characters, against ${rules.length} ` +
      `rules, with ${allowed.length} allowed strings masked`,
    details: details.slice(0, 12),
  };
}

/** @param {string} out @returns {Check} */
function checkDelivery(out) {
  const web = `${out}.mp4`;
  const receipt = JSON.parse(fs.readFileSync(`${web}.json`, "utf8"));
  const { width, height, fps } = receipt.capture;
  /** @type {import("./render.mjs").StreamInfo} */
  let stream;
  try {
    stream = probe(web);
  } catch (error) {
    // A delivery ffprobe cannot read fails this check, and the others still report.
    return {
      name: "delivery",
      ok: false,
      summary: `ffprobe could not read ${path.basename(web)}`,
      details: [/** @type {Error} */ (error).message],
    };
  }
  const wanted = {
    codec: "h264",
    profile: "High",
    level: h264Level(width, height, fps),
    pix_fmt: "yuv420p",
    color_space: "bt709",
    color_transfer: "bt709",
    color_primaries: "bt709",
  };
  const details = Object.entries(wanted)
    .filter(([key, value]) => /** @type {Record<string, string>} */ (stream)[key] !== value)
    .map(
      ([key, value]) =>
        `${key} is ${/** @type {Record<string, string>} */ (stream)[key]}, the web profile sets ${value}`,
    );
  return {
    name: "delivery",
    ok: details.length === 0,
    summary: `${path.basename(web)}: ${Object.values(stream).join(", ")}`,
    details,
  };
}

/**
 * The still's PNG: its pixel size is the still stage's at the window's scale, and it has
 * an alpha channel (colour type 6, RGBA), from its header.
 * @param {import("./core/overlays.mjs").StageData} data @param {string} file
 * @returns {Check}
 */
function checkStill(data, file) {
  if (!fs.existsSync(file)) {
    return { name: "still", ok: false, summary: `${path.basename(file)} is missing`, details: [] };
  }
  const header = fs.readFileSync(file).subarray(0, 26);
  const width = header.readUInt32BE(16);
  const height = header.readUInt32BE(20);
  const size = stageSize(data, { still: true });
  const want = { width: size.width * data.window.scale, height: size.height * data.window.scale };
  const details = [];
  if (header.toString("latin1", 1, 4) !== "PNG") {
    details.push("not a PNG");
  } else {
    if (width !== want.width || height !== want.height) {
      details.push(`${width}x${height}, where the still stage is ${want.width}x${want.height}`);
    }
    if (header[25] !== 6) {
      details.push(`colour type ${header[25]}, not RGBA, so the shadow has no transparency`);
    }
  }
  return {
    name: "still",
    ok: details.length === 0,
    summary: `${path.basename(file)}: ${width}x${height}, ${(fs.statSync(file).size / 1e6).toFixed(2)} MB`,
    details,
  };
}

/**
 * Run the checks that apply to a still: the take's, and the PNG's.
 * @param {string} takeDir @param {string} file the still's PNG
 * @returns {{ok: boolean, checks: Check[], latencies: any[]}}
 */
export function verifyStill(takeDir, file) {
  const records = readTrack(path.join(takeDir, "track.jsonl"));
  const take = records[0];
  const data = composeStage(takeDir);
  const { scenario } = loadScenario(path.join(REPO, take.scenario), { DEMO_CORPUS: CORPUS });
  const checks = [
    checkWaits(records),
    checkInput(records),
    checkHolds(records),
    checkLoading(records),
    checkHygiene(records, data, scenario.hygiene ?? {}),
    checkStill(data, file),
  ];
  return { ok: checks.every((check) => check.ok), checks, latencies: [] };
}

/**
 * Run every check on a take and the video rendered from it.
 * @param {string} takeDir @param {string} out the deliveries' path, without an extension
 * @param {{overlays?: boolean}} [options] the overlays the video was rendered with, when
 *   render.mjs restyled the take
 * @returns {{ok: boolean, checks: Check[], latencies: any[]}}
 */
export function verify(takeDir, out, options = {}) {
  const records = readTrack(path.join(takeDir, "track.jsonl"));
  const take = records[0];
  const data = composeStage(takeDir, options);
  const master = `${out}.master.mp4`;
  const captured = JSON.parse(fs.readFileSync(`${master}.json`, "utf8")).capture;
  const composite = fs
    .readFileSync(`${out}.composite.jsonl`, "utf8")
    .split("\n")
    .filter((line) => line !== "")
    .map((line) => JSON.parse(line));
  const { scenario } = loadScenario(path.join(REPO, take.scenario), { DEMO_CORPUS: CORPUS });
  const checks = [
    checkWaits(records),
    checkInput(records),
    checkHolds(records),
    checkLoading(records),
    checkFrames(data, master, captured.fps, captured.frames),
    checkCursor(records, data, composite, captured.fps),
    checkCaptions(data, composite, captionMinSeconds(take)),
    checkHygiene(records, data, scenario.hygiene ?? {}),
    checkDelivery(out),
  ];
  const latencies = ofKind(records, "wait").map((wait) => ({
    step: wait.step + 1,
    action: `${wait.verb} ${wait.argument}`.trim(),
    wait: wait.wait,
    first_change_ms: wait.first_change_ms,
    ready_ms: wait.ready_ms,
  }));
  return { ok: checks.every((check) => check.ok), checks, latencies };
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  await runBounded(VERIFY_BOUND_MS, async () => {
    const argv = process.argv.slice(2);
    const defaults = defaultVideoPaths();
    const takeDir = path.resolve(option(argv, "--take", defaults.take));
    const out = path.resolve(option(argv, "--out", defaults.out));
    const stillFile = option(argv, "--still", "");
    const result =
      stillFile === ""
        ? verify(takeDir, out, { overlays: overlaysFlag(argv) })
        : verifyStill(takeDir, path.resolve(stillFile));
    for (const check of result.checks) {
      console.log(`${check.ok ? "pass" : "FAIL"}  ${check.name.padEnd(9)} ${check.summary}`);
      for (const detail of check.details) {
        console.log(`      ${detail}`);
      }
    }
    if (result.latencies.length > 0) {
      console.log("step latencies, input to ready (no bound yet):");
    }
    for (const row of result.latencies) {
      console.log(
        `      ${String(row.step).padStart(2)} ${row.action.padEnd(44)} ${row.ready_ms} ms`,
      );
    }
    fs.writeFileSync(`${out}.verify.json`, `${JSON.stringify(result, null, 2)}\n`);
    console.log(result.ok ? "verify ok" : "VERIFY FAILED");
    process.exitCode = result.ok ? 0 : 1;
  });
}
