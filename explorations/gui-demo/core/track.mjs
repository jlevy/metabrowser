// The take format: a directory holding `track.jsonl`, the camera's frames under `frames/`,
// and `receipt.json`. The track is JSON lines, one record a line, every record with `t`,
// seconds on the take's one clock, and sorted by it.
//
// The clock is the page's own (`performance.timeOrigin + performance.now()`, as epoch
// milliseconds), counted from the take's start. Input events and page frames are born on
// it. A driver in another process and a camera on the wall clock are mapped onto it by
// offsets measured at the take's start, which the `take` record keeps.
//
// Records, by `kind`:
//
// | Kind | Written by | Holds |
// | --- | --- | --- |
// | `take` | take.mjs, first line | title, backend, window, seeds, the clock's epoch and offsets, tools |
// | `step` | driver | a step's `begin` or `end`: its index, verb, and argument |
// | `chapter`, `caption`, `zoom` | driver | a step's annotations, for the stage; `zoom` carries the target's rectangle |
// | `target` | page helper | a named target's rectangle, the point pressed, and whether a press there reaches it |
// | `sent` | driver | one input event as dispatched |
// | `input` | page helper | one input event as the page saw it: its type, whether trusted, and for the pointer its place and the CSS cursor under it |
// | `wait` | page helper | a wait's outcome, with the step's latency from its input |
// | `page` | page helper | one page frame: DOM changes, whether a region moved, running animations, busy states shown |
// | `region` | page helper | a named region's box, when it changes |
// | `busy` | page helper | the busy selectors shown, when the set changes |
// | `fetch` | page helper | one request the page made with `fetch`, where it started: its method, address, body hash, status, and how long it took |
// | `text` | page helper | the visible text and title, for the hygiene scan: at the start, during and after each wait, after each hold, and during and at the end of the tail |
// | `frame` | camera | one captured frame: its file under `frames/` and its size |
// | `end` | take.mjs, last line | whether every step and wait succeeded, and the take's length |
import fs from "node:fs";
import path from "node:path";

export const TRACK_VERSION = 1;

/**
 * @typedef {{t: number, kind: string, [field: string]: any}} TrackRecord
 */

/** Collects a take's records in memory and writes them sorted, since they arrive unsorted:
 * the page's log is drained after each step and a camera's frames come as they are made. */
export class Track {
  /** @param {number} epochMs the take's start on the page clock, epoch milliseconds */
  constructor(epochMs) {
    this.epochMs = epochMs;
    /** @type {TrackRecord[]} */
    this.records = [];
  }

  /**
   * Seconds on the take clock for a page-clock time in epoch milliseconds.
   * @param {number} epochMs
   */
  at(epochMs) {
    return (epochMs - this.epochMs) / 1000;
  }

  /**
   * @param {number} epochMs @param {string} kind @param {Record<string, unknown>} [fields]
   * @returns {TrackRecord}
   */
  add(epochMs, kind, fields = {}) {
    const record = { t: Math.round(this.at(epochMs) * 1e6) / 1e6, kind, ...fields };
    this.records.push(record);
    return record;
  }

  /** The records in time order; records at one instant keep the order they were added in. */
  sorted() {
    return this.records
      .map((record, index) => ({ record, index }))
      .sort((a, b) => a.record.t - b.record.t || a.index - b.index)
      .map(({ record }) => record);
  }

  /**
   * @param {string} file @param {TrackRecord} take the `take` record, written first,
   *   whatever came before the take's clock started
   */
  write(file, take) {
    fs.mkdirSync(path.dirname(file), { recursive: true });
    const lines = [take, ...this.sorted()].map((record) => JSON.stringify(record));
    fs.writeFileSync(file, `${lines.join("\n")}\n`);
  }
}

/**
 * @param {string} file
 * @returns {TrackRecord[]}
 */
export function readTrack(file) {
  return fs
    .readFileSync(file, "utf8")
    .split("\n")
    .filter((line) => line !== "")
    .map((line) => JSON.parse(line));
}

/**
 * @param {TrackRecord[]} records @param {string} kind
 * @returns {TrackRecord[]}
 */
export const ofKind = (records, kind) => records.filter((record) => record.kind === kind);
