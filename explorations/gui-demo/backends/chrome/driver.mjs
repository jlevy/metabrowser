// The Chrome backend's driver: a scenario's verbs as trusted input over the DevTools
// protocol, with the page helper (core/helper.js) for targets, waits, and what the page
// saw. It moves no real pointer and needs no permission.
//
// Input is paced by the seeded pointer and typing models and dispatched in real time, or
// on whatever clock the take's camera keeps (`Clock` below): a real-time camera lets the
// machine's clock run, and the stepping camera owns a virtual one.
import fs from "node:fs";
import { performance } from "node:perf_hooks";
import { DEFAULT_POINTER, pointerMove, Rng } from "../../core/pointer.mjs";
import { parseReference } from "../../core/scenario.mjs";
import { DEFAULT_PROFILE, enterPause, keyIntervals } from "../../core/typing.mjs";

const HELPER = fs.readFileSync(new URL("../../core/helper.js", import.meta.url), "utf8");

// How many frames in a row the page must stay still before a wait resolves: at 60 Hz, 67 ms
// with no DOM change, no region moving, and no finite animation. Two frames resolved waits
// between the two halves of a view that arrives in parts; four did not in 25 takes.
export const STILL_FRAMES = 4;
// The bound on one wait. The slowest wait in the spike's takes was a pull request's
// Changes tab at 1.9 s, at a load average of 14 to 17; a wait this long has failed.
export const WAIT_BOUND_MS = 20000;
// The bound on one wait in the setup's run from an empty cache (setup.mjs), which reads
// from GitHub what every take then reads from the cache. On 2026-12-01, at a load average of
// 20, pull request #974's Changes tab read cold took 35.5 s, and its comparison
// fetches the pull request's commits. The setup films nothing, so a slow read costs only
// time, and the bound is there to end a run that has stopped, not to judge it.
export const COLD_WAIT_BOUND_MS = 120000;
// How long a wheel gesture lasts, and how far one wheel event turns at most, CSS pixels.
const SCROLL_SECONDS = 0.5;
const SCROLL_TICK_PX = 40;

/**
 * The clock input is paced on, and the page clock a dispatch is logged at.
 * @typedef {{
 *   now: () => number,
 *   sleepUntil: (ms: number) => Promise<void>,
 *   until: <T>(pending: Promise<T>) => Promise<T>,
 *   pageNow: () => number,
 * }} Clock `now` and `sleepUntil` are in milliseconds on the clock's own scale; `until`
 *   lets time pass until a page promise settles; `pageNow` is the page clock, in epoch
 *   milliseconds, at this instant.
 */

/** The machine's clock in epoch milliseconds, as the page helper keeps the page's. */
export const nodeEpoch = () => performance.timeOrigin + performance.now();

/**
 * The real-time clock: the machine's, with the page clock `pageAheadMs` ahead of it.
 * @param {number} pageAheadMs
 * @returns {Clock}
 */
export function realTimeClock(pageAheadMs) {
  return {
    now: () => performance.now(),
    sleepUntil: (ms) =>
      new Promise((resolve) => setTimeout(resolve, Math.max(0, ms - performance.now()))),
    until: (pending) => pending,
    pageNow: () => nodeEpoch() + pageAheadMs,
  };
}

/** @typedef {{key: string, code: string, windowsVirtualKeyCode: number, text?: string, modifiers?: number}} KeyEvent */

/** @type {Record<string, KeyEvent>} */
const NAMED_KEYS = {
  Enter: { key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, text: "\r" },
  Escape: { key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 },
  Tab: { key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 },
  ArrowDown: { key: "ArrowDown", code: "ArrowDown", windowsVirtualKeyCode: 40 },
  ArrowUp: { key: "ArrowUp", code: "ArrowUp", windowsVirtualKeyCode: 38 },
  ArrowRight: { key: "ArrowRight", code: "ArrowRight", windowsVirtualKeyCode: 39 },
  ArrowLeft: { key: "ArrowLeft", code: "ArrowLeft", windowsVirtualKeyCode: 37 },
};
// US QWERTY punctuation: the character, its key's code, and the key's virtual key code.
/** @type {Record<string, [string, number]>} */
const PUNCTUATION = {
  " ": ["Space", 32],
  "-": ["Minus", 189],
  "=": ["Equal", 187],
  "[": ["BracketLeft", 219],
  "]": ["BracketRight", 221],
  "\\": ["Backslash", 220],
  ";": ["Semicolon", 186],
  "'": ["Quote", 222],
  ",": ["Comma", 188],
  ".": ["Period", 190],
  "/": ["Slash", 191],
  "`": ["Backquote", 192],
};
// The characters Shift types, and the unshifted character of the same key.
const SHIFTED = '~!@#$%^&*()_+{}|:"<>?';
const UNSHIFTED = "`1234567890-=[]\\;',./";
const SHIFT = 8;

/**
 * The key event that types one character on a US keyboard.
 * @param {string} character
 * @returns {KeyEvent}
 */
export function keyForCharacter(character) {
  const shiftedAt = SHIFTED.indexOf(character);
  const base = shiftedAt >= 0 ? UNSHIFTED[shiftedAt] : character.toLowerCase();
  const shift = shiftedAt >= 0 || character !== base;
  /** @type {[string, number] | undefined} */
  let key;
  if (/^[a-z]$/.test(base)) {
    key = [`Key${base.toUpperCase()}`, base.toUpperCase().charCodeAt(0)];
  } else if (/^[0-9]$/.test(base)) {
    key = [`Digit${base}`, base.charCodeAt(0)];
  } else {
    key = PUNCTUATION[base];
  }
  if (key === undefined) {
    throw new Error(`no key types ${JSON.stringify(character)} on the driver's US keyboard`);
  }
  return {
    key: character,
    code: key[0],
    windowsVirtualKeyCode: key[1],
    text: character,
    ...(shift ? { modifiers: SHIFT } : {}),
  };
}

/**
 * The key event for a scenario's `key:`. A name such as `Enter` is that key. A single
 * letter is the key with that letter on it, pressed alone, so `T` types `t`: every
 * Metabrowser shortcut is a key with no modifier (docs/keyboard-shortcuts.md). Any other
 * single character is the key press that types it.
 * @param {string} name
 * @returns {KeyEvent}
 */
export function keyForName(name) {
  if (NAMED_KEYS[name] !== undefined) {
    return NAMED_KEYS[name];
  }
  if ([...name].length !== 1) {
    throw new Error(`"${name}" is not a key the driver knows`);
  }
  return keyForCharacter(/^[A-Z]$/.test(name) ? name.toLowerCase() : name);
}

/** A named target the page does not have, or that a press would miss. */
export class TargetError extends Error {}

/**
 * @typedef {{found: true, rect: {x: number, y: number, w: number, h: number},
 *   point: {x: number, y: number}, hit: boolean, scrolled: boolean, cursor: string}} Located
 * @typedef {{ok: boolean, input: number | null, first_change: number | null,
 *   ready?: number, resolved: number, frames: number, failing?: string[]}} WaitResult
 *   times in epoch milliseconds on the page clock
 * @typedef {{type: string, at: number, x?: number, y?: number, key?: string}} Sent
 *   one dispatched input event; `at` is the page clock in epoch milliseconds
 */

export class ChromeDriver {
  /**
   * @param {import("./browser.mjs").Browser} browser
   * @param {{
   *   map: import("../../core/scenario.mjs").TargetMapData,
   *   pointerSeed: number,
   *   typingSeed: number,
   *   wpm?: number,
   *   waitBoundMs?: number,
   * }} options `waitBoundMs` is WAIT_BOUND_MS, or COLD_WAIT_BOUND_MS for the setup's run.
   */
  constructor(browser, { map, pointerSeed, typingSeed, wpm, waitBoundMs = WAIT_BOUND_MS }) {
    this.browser = browser;
    this.waitBoundMs = waitBoundMs;
    this.map = map;
    this.pointerRng = new Rng(pointerSeed);
    this.typingRng = new Rng(typingSeed);
    this.typing = { ...DEFAULT_PROFILE, ...(wpm === undefined ? {} : { wpm }) };
    /** @type {Clock} */
    this.clock = realTimeClock(0);
    /** Where the pointer is, in CSS pixels. */
    this.pointer = { x: 0, y: 0 };
    /** @type {Sent[]} */
    this.sent = [];
  }

  /** Have every new document start with the helper and its configuration. */
  async install() {
    const config = {
      targets: this.map.targets,
      waits: this.map.waits,
      regions: this.map.regions,
      busy: this.map.busy,
      reading: this.map.reading,
      stillFrames: STILL_FRAMES,
    };
    await this.browser.send("Page.addScriptToEvaluateOnNewDocument", {
      source: `window.__guiDemoConfig = ${JSON.stringify(config)};\n${HELPER}`,
    });
  }

  /** @param {string} url */
  async open(url) {
    await this.browser.send("Page.navigate", { url });
    // The helper answers once the new document exists; nothing before that can be asked.
    const deadline = Date.now() + WAIT_BOUND_MS;
    while (!(await this.browser.evaluate("typeof window.__guiDemo === 'object'"))) {
      if (Date.now() > deadline) {
        throw new Error(`the page helper did not load at ${url}`);
      }
      await new Promise((resolve) => setTimeout(resolve, 20));
    }
  }

  /** @param {string} call an expression on the helper @param {number} [boundMs] */
  helper(call, boundMs) {
    return this.browser.evaluate(`window.__guiDemo.${call}`, boundMs);
  }

  /**
   * Measure the page clock against this process's and the wall clock's, and pace input in
   * real time from here on. The page clock's lead over this process's is taken from the
   * quickest of several round trips, where the page's reading falls nearest the middle.
   * @returns {Promise<{page_ahead_ms: number, round_trip_ms: number, wall_ahead_ms: number}>}
   */
  async syncClock() {
    let best = { page_ahead_ms: 0, round_trip_ms: Number.POSITIVE_INFINITY };
    for (let i = 0; i < 9; i++) {
      const before = nodeEpoch();
      const page = await this.helper("epoch()");
      const after = nodeEpoch();
      if (after - before < best.round_trip_ms) {
        best = { page_ahead_ms: page - (before + after) / 2, round_trip_ms: after - before };
      }
    }
    const wall_ahead_ms = await this.helper("wallAhead()");
    this.clock = realTimeClock(best.page_ahead_ms);
    return { ...best, wall_ahead_ms };
  }

  /**
   * A named target's rectangle and the point to press. Scrolls it into view, waits for the
   * page to stand still if that moved anything, and fails if the page lacks the target or
   * a press at the point would land on something else.
   * @param {string} reference
   * @returns {Promise<Located>}
   */
  async locate(reference) {
    const { name, args } = parseReference(reference);
    const call = `locate(${JSON.stringify(name)}, ${JSON.stringify(args)})`;
    let located = await this.helper(call);
    if (located.found && located.scrolled) {
      await this.wait("still", null);
      located = await this.helper(call);
    }
    if (!located.found) {
      throw new TargetError(`target ${reference}: the page has no such element`);
    }
    if (!located.hit || located.rect.w === 0 || located.rect.h === 0) {
      throw new TargetError(
        `target ${reference}: a press at ${located.point.x},${located.point.y} would miss it`,
      );
    }
    return located;
  }

  /** @param {"mouseMoved" | "mousePressed" | "mouseReleased"} type @param {number} x @param {number} y */
  async mouse(type, x, y) {
    const pressed = type === "mousePressed";
    this.sent.push({ type, at: this.clock.pageNow(), x, y });
    await this.browser.send("Input.dispatchMouseEvent", {
      type,
      x,
      y,
      button: type === "mouseMoved" ? "none" : "left",
      buttons: pressed ? 1 : 0,
      clickCount: type === "mouseMoved" ? 0 : 1,
    });
    this.pointer = { x, y };
  }

  /**
   * Put the pointer somewhere at once, with no path: where a take's pointer starts.
   * @param {{x: number, y: number}} point
   */
  async park(point) {
    await this.mouse("mouseMoved", point.x, point.y);
  }

  /**
   * Move the pointer to a point along a seeded path, a sample a frame.
   * @param {{x: number, y: number}} point @param {number} width the target's smaller side
   */
  async moveTo(point, width) {
    const move = pointerMove(this.pointer, point, width, this.pointerRng, DEFAULT_POINTER);
    const started = this.clock.now();
    for (const [index, sample] of move.samples.entries()) {
      // A sample whose successor is already due is skipped, as a browser coalesces the
      // moves a busy page has not handled: each is sent only once the last was, and on a
      // loaded machine sending all of them stretched a 0.7 s move to 4.5 s.
      const next = move.samples[index + 1];
      if (next !== undefined && this.clock.now() >= started + next.dt * 1000) {
        continue;
      }
      await this.clock.sleepUntil(started + sample.dt * 1000);
      await this.mouse("mouseMoved", sample.x, sample.y);
    }
    return move;
  }

  /** @param {Located} target */
  async hover(target) {
    return this.moveTo(target.point, Math.min(target.rect.w, target.rect.h));
  }

  /** Press and release the left button where the pointer is. */
  async press() {
    await this.mouse("mousePressed", this.pointer.x, this.pointer.y);
    await this.mouse("mouseReleased", this.pointer.x, this.pointer.y);
  }

  /** @param {KeyEvent} event */
  async stroke(event) {
    this.sent.push({ type: "keyDown", at: this.clock.pageNow(), key: event.key });
    await this.browser.send("Input.dispatchKeyEvent", {
      type: event.text === undefined ? "rawKeyDown" : "keyDown",
      ...event,
    });
    this.sent.push({ type: "keyUp", at: this.clock.pageNow(), key: event.key });
    await this.browser.send("Input.dispatchKeyEvent", { type: "keyUp", ...event, text: undefined });
  }

  /** @param {string} name a scenario's `key:` */
  async key(name) {
    await this.stroke(keyForName(name));
  }

  /**
   * Type text a key at a time, at the typing model's seeded intervals.
   * @param {string} text
   * @returns {Promise<number>} the helper's mark before the last key, for the step's wait
   */
  async type(text) {
    const characters = [...text];
    const intervals = keyIntervals(text, this.typingRng, this.typing);
    let due = this.clock.now();
    let mark = await this.mark();
    for (const [index, character] of characters.entries()) {
      due += intervals[index] * 1000;
      await this.clock.sleepUntil(due);
      if (index === characters.length - 1) {
        mark = await this.mark();
      }
      await this.stroke(keyForCharacter(character));
    }
    return mark;
  }

  /** The typing model's pause between the last typed key and Enter. */
  async pauseBeforeEnter() {
    await this.clock.sleepUntil(this.clock.now() + enterPause(this.typingRng) * 1000);
  }

  /**
   * Turn the wheel over a point by `by` CSS pixels in all, as one gesture that starts fast
   * and eases off.
   * @param {{x: number, y: number}} point @param {number} by
   */
  async scroll(point, by) {
    const ticks = Math.max(1, Math.round(Math.abs(by) / SCROLL_TICK_PX));
    const started = this.clock.now();
    let turned = 0;
    for (let tick = 1; tick <= ticks; tick++) {
      // Ease-out: the wheel has turned 1 - (1 - u)^2 of the way at fraction u of the time.
      const u = tick / ticks;
      const target = Math.round(by * (1 - (1 - u) * (1 - u)));
      await this.clock.sleepUntil(started + u * SCROLL_SECONDS * 1000);
      this.sent.push({ type: "mouseWheel", at: this.clock.pageNow(), x: point.x, y: point.y });
      await this.browser.send("Input.dispatchMouseEvent", {
        type: "mouseWheel",
        x: point.x,
        y: point.y,
        deltaX: 0,
        deltaY: target - turned,
      });
      turned = target;
    }
  }

  /** The helper's count of presses, releases, and wheel turns seen so far. */
  mark() {
    return this.helper("mark()");
  }

  /**
   * Wait for a named condition, counted from the first press, release, or wheel turn the
   * page saw after `mark`, or from now with no mark.
   * @param {string} reference `still`, `settled`, or a wait the target map names
   * @param {number | null} mark
   * @returns {Promise<WaitResult>}
   */
  wait(reference, mark) {
    const { name, args } = parseReference(reference);
    const call = `wait(${JSON.stringify(name)}, ${JSON.stringify(args)}, ${mark ?? -1}, ${this.waitBoundMs})`;
    return this.clock.until(this.helper(call, this.waitBoundMs + 10000));
  }

  /** Everything the helper logged since the last drain, and everything sent since. */
  async drain() {
    const seen = await this.helper("drain()");
    const sent = this.sent;
    this.sent = [];
    return { ...seen, sent };
  }

  /** @returns {Promise<{busy: string[], animating: boolean, frames: number, online: boolean}>} */
  state() {
    return this.helper("state()");
  }

  /** @returns {Promise<{title: string, text: string}>} */
  visibleText() {
    return this.helper("visibleText()");
  }
}
