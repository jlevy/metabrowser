// Shared on-demand timeline chart helpers and DOM builders for Repository Pulse surfaces
// (`Overview` cadence sparkline, `Activity` commit cadence & weekday charts, and
// `Contributors` aggregate timeline + aligned per-row sparklines).
//
// Strictly on-demand inside `builtin_plugins/folder/` (zero startup script bytes).
// Pure helpers (`describeBucketUnit`, `pickAxisTicks`, `buildResponsiveAxisTicks`,
// `normalizeHourlyBuckets`, `formatBucketSpan`, `formatBucketTooltip`,
// `canRequestCommitBars`, `assignCommitGroups`, `describeCommitBarsChart`) are DOM-free
// so browserless Node sessions can assert exact captions, tick densities, stacked bar
// scaling, PR/stack brackets, and UTC labels.

import { normalizeActorWithLookup, parseGitHubIdentityLookup } from "./pulse-digest-rows.js";

// Matches `PULSE_COMMIT_BARS_MAX_COMMITS` in `src/metabrowser/settings.py`.
export const PULSE_COMMIT_BARS_MAX_COMMITS = 200;

const UTC_MONTHS = Object.freeze([
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
]);

/** @type {readonly ("narrow" | "medium" | "wide")[]} */
export const TIMELINE_DENSITIES = Object.freeze(["narrow", "medium", "wide"]);

/**
 * Maximum hourly span (7 days = 168 hours) that `normalizeHourlyBuckets` will expand
 * into contiguous 1-hour slots. Skewed or malformed inputs spanning more than 168 hours
 * pass through unchanged so a bad timestamp can never allocate thousands of bar nodes.
 */
export const MAX_HOURLY_SPAN = 168;

/**
 * Minimum fractional horizontal spacing (`0..1` of axis width) enforced between adjacent
 * ticks — including edge-to-interior clearances — for each `@container pulse-timeline`
 * breakpoint (`28rem = 448px` medium -> >= 89.6px; `44rem = 704px` wide -> >= 98.5px).
 */
const MIN_TICK_GAP = Object.freeze({
  narrow: 0.3,
  medium: 0.2,
  wide: 0.14,
});

/**
 * @typedef {"hour" | "day" | "week" | "month"} TimelineBucketUnit
 * @typedef {"narrow" | "medium" | "wide"} TimelineDensity
 * @typedef {Readonly<{
 *   start?: string | null,
 *   end?: string | null,
 *   commits?: number,
 *   authors?: number,
 * }>} TimelineBucketLike
 * @typedef {Readonly<{
 *   index: number,
 *   label: string,
 *   positionPct: number,
 *   align: "start" | "center" | "end",
 * }>} TimelineAxisTick
 * @typedef {Readonly<{
 *   index: number,
 *   label: string,
 *   positionPct: number,
 *   align: "start" | "center" | "end",
 *   densities: readonly TimelineDensity[],
 * }>} ResponsiveTimelineTick
 * @typedef {Readonly<{
 *   narrow: readonly TimelineAxisTick[],
 *   medium: readonly TimelineAxisTick[],
 *   wide: readonly TimelineAxisTick[],
 *   merged: readonly ResponsiveTimelineTick[],
 * }>} ResponsiveTimelineTickSet
 */

/** @param {number} value @returns {string} */
function fallbackFormatInteger(value) {
  const n = Math.trunc(Number.isFinite(value) ? value : 0);
  return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

/** @param {number} value @returns {string} */
function pad2(value) {
  return value < 10 ? `0${value}` : String(value);
}

/** @param {unknown} raw @returns {number | null} */
export function parseUtcEpochSeconds(raw) {
  if (typeof raw !== "string" || !raw.trim()) {
    return null;
  }
  const ms = Date.parse(raw);
  return Number.isFinite(ms) ? Math.floor(ms / 1000) : null;
}

/** @param {number} epochSeconds @returns {string} */
export function formatUtcIsoSeconds(epochSeconds) {
  return new Date(epochSeconds * 1000).toISOString().replace(/\.\d{3}Z$/, "Z");
}

/** @param {number} epochSeconds @returns {string} */
export function formatUtcHour(epochSeconds) {
  const date = new Date(epochSeconds * 1000);
  return `${pad2(date.getUTCHours())}:${pad2(date.getUTCMinutes())}`;
}

/** @param {number} epochSeconds @returns {string} */
export function formatUtcMonthDay(epochSeconds) {
  const date = new Date(epochSeconds * 1000);
  return `${UTC_MONTHS[date.getUTCMonth()]} ${date.getUTCDate()}`;
}

/** @param {number} epochSeconds @returns {string} */
export function formatUtcDay(epochSeconds) {
  const date = new Date(epochSeconds * 1000);
  return `${UTC_MONTHS[date.getUTCMonth()]} ${date.getUTCDate()}, ${date.getUTCFullYear()}`;
}

/** @param {number} epochSeconds @returns {string} */
export function formatUtcMonthYear(epochSeconds) {
  const date = new Date(epochSeconds * 1000);
  return `${UTC_MONTHS[date.getUTCMonth()]} ${date.getUTCFullYear()}`;
}

/** @param {number} epochSeconds @returns {string} */
export function formatUtcYear(epochSeconds) {
  const date = new Date(epochSeconds * 1000);
  return String(date.getUTCFullYear());
}

/**
 * Normalize an arbitrary unit token into a supported `TimelineBucketUnit`.
 *
 * @param {unknown} raw
 * @param {TimelineBucketUnit} [fallback]
 * @returns {TimelineBucketUnit}
 */
export function normalizeBucketUnit(raw, fallback = "week") {
  if (raw === "hour" || raw === "day" || raw === "week" || raw === "month") {
    return raw;
  }
  return fallback;
}

/**
 * Resolve the integer step count per bucket (`1` for standard hour/day/week/month buckets,
 * or `2`, `3`, `6`, ... when multi-month/multi-unit folding is active).
 *
 * Prefers an explicit `bucket_step` from the backend when present, and falls back to
 * inferring the step cleanly from consecutive bucket timestamps so older fixtures and
 * multi-year histories report the true per-bar unit without backend changes.
 *
 * @param {unknown} rawUnit
 * @param {readonly TimelineBucketLike[] | null | undefined} [buckets]
 * @param {unknown} [explicitStep]
 * @returns {number}
 */
export function inferBucketStep(rawUnit, buckets = null, explicitStep = null) {
  if (typeof explicitStep === "number" && Number.isFinite(explicitStep) && explicitStep >= 1) {
    return Math.max(1, Math.trunc(explicitStep));
  }
  const unit = normalizeBucketUnit(rawUnit, "week");
  if (!Array.isArray(buckets) || buckets.length === 0) {
    return 1;
  }

  // Measure a single bucket's `[start, end)` span first so sparse inputs with missing quiet
  // buckets still report their true per-bucket width; fall back to consecutive starts only
  // when `end` is absent.
  /** @type {number | null} */
  let firstStart = null;
  /** @type {number | null} */
  let firstEnd = null;
  for (const bucket of buckets) {
    const s = parseUtcEpochSeconds(bucket?.start);
    const e = parseUtcEpochSeconds(bucket?.end);
    if (s !== null && e !== null && e > s) {
      firstStart = s;
      firstEnd = e;
      break;
    }
  }
  if (firstStart === null || firstEnd === null) {
    for (const bucket of buckets) {
      const s = parseUtcEpochSeconds(bucket?.start);
      if (s === null) {
        continue;
      }
      if (firstStart === null) {
        firstStart = s;
      } else if (s > firstStart) {
        firstEnd = s;
        break;
      }
    }
  }
  if (firstStart === null || firstEnd === null || firstEnd <= firstStart) {
    return 1;
  }

  if (unit === "month") {
    const d1 = new Date(firstStart * 1000);
    const d2 = new Date(firstEnd * 1000);
    const months =
      (d2.getUTCFullYear() - d1.getUTCFullYear()) * 12 + (d2.getUTCMonth() - d1.getUTCMonth());
    if (months >= 1) {
      return months;
    }
    return Math.max(1, Math.round((firstEnd - firstStart) / (30.4375 * 86400)));
  }
  if (unit === "week") {
    return Math.max(1, Math.round((firstEnd - firstStart) / (7 * 86400)));
  }
  if (unit === "day") {
    return Math.max(1, Math.round((firstEnd - firstStart) / 86400));
  }
  return Math.max(1, Math.round((firstEnd - firstStart) / 3600));
}

/**
 * Format the timeframe label accompanying a bucket-unit caption.
 *
 * @param {string | null | undefined} windowKey
 * @param {TimelineBucketUnit} [unit]
 * @returns {string | null}
 */
export function describeWindowTimeframe(windowKey, unit) {
  switch (windowKey) {
    case "24h":
      return "Last 24h (UTC)";
    case "7d":
      return "Last 7d";
    case "30d":
      return "Last 30d";
    case "90d":
      return "Last 90d";
    case "1y":
      return "Last 1y";
    case "all":
      return "All time";
    default:
      return unit === "hour" ? "UTC" : null;
  }
}

/**
 * Build a clear, explicit bucket-unit and timeframe caption for any commit timeline:
 * - `Commits per hour · Last 24h (UTC)`
 * - `Commits per day · Last 7d` / `Last 30d` / `Last 90d`
 * - `Commits per week · Last 90d` / `Last 1y` / `All time`
 * - `Commits per month · All time` / `Commits per 2 months · All time` / `Commits per quarter · All time`
 *
 * @param {unknown} bucket
 * @param {unknown} [bucketStep]
 * @param {string | null | undefined} [windowKey]
 * @param {readonly TimelineBucketLike[] | null | undefined} [buckets]
 * @returns {string}
 */
export function describeBucketUnit(bucket, bucketStep = null, windowKey = null, buckets = null) {
  const unit = normalizeBucketUnit(bucket, "week");
  const step = inferBucketStep(unit, buckets, bucketStep);

  /** @type {string} */
  let unitPhrase;
  if (unit === "hour") {
    unitPhrase = step === 1 ? "Commits per hour" : `Commits per ${step} hours`;
  } else if (unit === "day") {
    unitPhrase = step === 1 ? "Commits per day" : `Commits per ${step} days`;
  } else if (unit === "week") {
    unitPhrase = step === 1 ? "Commits per week" : `Commits per ${step} weeks`;
  } else if (step === 1) {
    unitPhrase = "Commits per month";
  } else if (step === 3) {
    unitPhrase = "Commits per quarter";
  } else if (step === 12) {
    unitPhrase = "Commits per year";
  } else {
    unitPhrase = `Commits per ${step} months`;
  }

  const timeframe = describeWindowTimeframe(windowKey, unit);
  return timeframe ? `${unitPhrase} · ${timeframe}` : unitPhrase;
}

/**
 * Describe a single bucket's unit label for accessible `aria-label` summaries.
 *
 * @param {unknown} bucket
 * @param {number} count
 * @param {unknown} [bucketStep]
 * @param {readonly TimelineBucketLike[] | null | undefined} [buckets]
 * @returns {string}
 */
export function describeBucketUnitPlural(bucket, count, bucketStep = null, buckets = null) {
  const unit = normalizeBucketUnit(bucket, "week");
  const step = inferBucketStep(unit, buckets, bucketStep);
  const plural = count !== 1;
  if (unit === "month" && step === 3) {
    return plural ? "quarters" : "quarter";
  }
  if (unit === "month" && step === 12) {
    return plural ? "years" : "year";
  }
  if (step > 1) {
    return `${step}-${unit} ${plural ? "buckets" : "bucket"}`;
  }
  return plural ? `${unit}s` : unit;
}

/**
 * Explicit caption for the Activity 7-bar Mon–Sun weekday chart.
 *
 * @param {string | null | undefined} windowKey
 * @returns {string}
 */
export function describeWeekdayCaption(windowKey) {
  const timeframe = describeWindowTimeframe(windowKey);
  return timeframe ? `Commits by weekday · ${timeframe}` : "Commits by weekday";
}

/**
 * Format a half-open `[startEpoch, endEpoch)` bucket interval into a crisp human span
 * appropriate for its bucket unit (`hour`, `day`, `week`, or `month`).
 *
 * @param {number} startEpoch
 * @param {number} endEpoch
 * @param {TimelineBucketUnit} [unit]
 * @param {number} [bucketStep]
 * @returns {string}
 */
export function formatBucketSpan(startEpoch, endEpoch, unit = "day", bucketStep = 1) {
  const s = new Date(startEpoch * 1000);
  if (unit === "hour") {
    const endVal = endEpoch > startEpoch ? endEpoch : startEpoch + Math.max(1, bucketStep) * 3600;
    const e = new Date(endVal * 1000);
    const sameUtcDay =
      s.getUTCFullYear() === e.getUTCFullYear() &&
      s.getUTCMonth() === e.getUTCMonth() &&
      s.getUTCDate() === e.getUTCDate();
    if (sameUtcDay) {
      return `${formatUtcMonthDay(startEpoch)}, ${formatUtcHour(startEpoch)}–${formatUtcHour(endVal)} UTC`;
    }
    return `${formatUtcMonthDay(startEpoch)}, ${formatUtcHour(startEpoch)} – ${formatUtcMonthDay(endVal)}, ${formatUtcHour(endVal)} UTC`;
  }

  const inclusiveEnd = endEpoch > startEpoch ? endEpoch - 1 : endEpoch;
  const e = new Date(inclusiveEnd * 1000);

  if (unit === "month") {
    const sameMonth =
      s.getUTCFullYear() === e.getUTCFullYear() && s.getUTCMonth() === e.getUTCMonth();
    if (sameMonth) {
      return formatUtcMonthYear(startEpoch);
    }
    if (s.getUTCFullYear() === e.getUTCFullYear()) {
      return `${UTC_MONTHS[s.getUTCMonth()]} – ${UTC_MONTHS[e.getUTCMonth()]} ${e.getUTCFullYear()}`;
    }
    return `${formatUtcMonthYear(startEpoch)} – ${formatUtcMonthYear(inclusiveEnd)}`;
  }

  if (
    s.getUTCFullYear() === e.getUTCFullYear() &&
    s.getUTCMonth() === e.getUTCMonth() &&
    s.getUTCDate() === e.getUTCDate()
  ) {
    return formatUtcDay(startEpoch);
  }
  if (s.getUTCFullYear() === e.getUTCFullYear()) {
    return `${UTC_MONTHS[s.getUTCMonth()]} ${s.getUTCDate()} – ${UTC_MONTHS[e.getUTCMonth()]} ${e.getUTCDate()}, ${e.getUTCFullYear()}`;
  }
  return `${formatUtcDay(startEpoch)} – ${formatUtcDay(inclusiveEnd)}`;
}

/**
 * Format a rich per-bar tooltip (`<date/hour/week/month range> · N commits (M authors)`).
 *
 * @param {number | null} startEpoch
 * @param {number | null} endEpoch
 * @param {{
 *   unit?: TimelineBucketUnit,
 *   bucketStep?: number,
 *   commits: number,
 *   authors?: number | null,
 *   fallbackSpan?: string,
 *   formatInteger?: (n: number) => string,
 * }} options
 * @returns {{span: string, tooltip: string}}
 */
export function formatBucketTooltip(startEpoch, endEpoch, options) {
  const fmt = options.formatInteger ?? fallbackFormatInteger;
  const unit = options.unit ?? "day";
  const step = options.bucketStep ?? 1;
  const span =
    startEpoch !== null && endEpoch !== null
      ? formatBucketSpan(startEpoch, endEpoch, unit, step)
      : options.fallbackSpan || "Bucket";
  const commits = Math.max(0, Math.trunc(options.commits || 0));
  const commitWord = commits === 1 ? "commit" : "commits";
  if (commits === 0) {
    return { span, tooltip: `${span} · 0 commits` };
  }
  const hasAuthors = typeof options.authors === "number" && Number.isFinite(options.authors);
  if (hasAuthors) {
    const authors = Math.max(0, Math.trunc(/** @type {number} */ (options.authors)));
    const authorWord = authors === 1 ? "author" : "authors";
    return {
      span,
      tooltip: `${span} · ${fmt(commits)} ${commitWord} (${fmt(authors)} ${authorWord})`,
    };
  }
  return { span, tooltip: `${span} · ${fmt(commits)} ${commitWord}` };
}

/**
 * Normalize a `24h` hourly cadence bucket array so every hour in the 24-hour window is
 * present in chronological order with explicit zero-commit placeholders when an input
 * omits quiet hours. Already-contiguous 24-hour arrays pass through untouched, and
 * malformed, non-monotonic, multi-hour, or wide-span (`> MAX_HOURLY_SPAN` hours) inputs
 * return `rawBuckets` unchanged so skewed timestamps stay bounded and intact.
 *
 * @param {readonly unknown[]} rawBuckets
 * @returns {readonly Record<string, unknown>[]}
 */
export function normalizeHourlyBuckets(rawBuckets) {
  if (!Array.isArray(rawBuckets) || rawBuckets.length === 0) {
    return Object.freeze([]);
  }
  const passthrough = /** @type {readonly Record<string, unknown>[]} */ (rawBuckets);
  const stepSec = 3600;
  /** @type {Array<{startEpoch: number, endEpoch: number, commits: number, authors: number, raw: Record<string, unknown>}>} */
  const parsed = [];
  for (const raw of rawBuckets) {
    if (!raw || typeof raw !== "object") {
      return passthrough;
    }
    const rec = /** @type {Record<string, unknown>} */ (raw);
    const startEpoch = parseUtcEpochSeconds(rec.start);
    const rawEnd = parseUtcEpochSeconds(rec.end);
    if (startEpoch === null) {
      return passthrough;
    }
    if (rawEnd !== null && (rawEnd <= startEpoch || rawEnd - startEpoch !== stepSec)) {
      return passthrough;
    }
    if (parsed.length > 0 && startEpoch < parsed[parsed.length - 1].startEpoch) {
      return passthrough;
    }
    const endEpoch = rawEnd !== null ? rawEnd : startEpoch + stepSec;
    parsed.push({
      startEpoch,
      endEpoch,
      commits: Math.max(0, Math.trunc(Number(rec.commits) || 0)),
      authors: Math.max(0, Math.trunc(Number(rec.authors) || 0)),
      raw: rec,
    });
  }
  if (parsed.length === 0) {
    return Object.freeze([]);
  }

  // Fast path: already 24 contiguous 1-hour buckets in chronological order.
  let contiguous24 = parsed.length === 24;
  if (contiguous24) {
    for (let i = 0; i < parsed.length; i += 1) {
      if (parsed[i].endEpoch - parsed[i].startEpoch !== stepSec) {
        contiguous24 = false;
        break;
      }
      if (i > 0 && parsed[i].startEpoch !== parsed[i - 1].endEpoch) {
        contiguous24 = false;
        break;
      }
    }
  }
  if (contiguous24) {
    return Object.freeze(parsed.map((item) => item.raw));
  }

  const maxEnd = parsed.reduce((acc, item) => Math.max(acc, item.endEpoch), parsed[0].endEpoch);
  const minStart = parsed[0].startEpoch;
  const rawSpanHours = Math.ceil((maxEnd - minStart) / stepSec);
  if (!Number.isFinite(rawSpanHours) || rawSpanHours <= 0 || rawSpanHours > MAX_HOURLY_SPAN) {
    return passthrough;
  }
  const spanHours = Math.max(24, rawSpanHours);
  const windowStart = maxEnd - spanHours * stepSec;

  /** @type {Array<{startEpoch: number, endEpoch: number, commits: number, authors: number}>} */
  const slots = [];
  for (let i = 0; i < spanHours; i += 1) {
    const startEpoch = windowStart + i * stepSec;
    slots.push({
      startEpoch,
      endEpoch: startEpoch + stepSec,
      commits: 0,
      authors: 0,
    });
  }

  for (const item of parsed) {
    const idx = Math.floor((item.startEpoch - windowStart) / stepSec);
    if (idx >= 0 && idx < slots.length) {
      slots[idx].commits += item.commits;
      slots[idx].authors = Math.max(slots[idx].authors, item.authors);
    }
  }

  return Object.freeze(
    slots.map((slot) =>
      Object.freeze({
        start: formatUtcIsoSeconds(slot.startEpoch),
        end: formatUtcIsoSeconds(slot.endEpoch),
        commits: slot.commits,
        authors: slot.authors,
      }),
    ),
  );
}

/**
 * Horizontal fractional position (`0..1`) of a tick on a `count`-bucket grid:
 * index `0` clamps to `0`, index `count - 1` clamps to `1`, and interior ticks center
 * over their bucket column `(index + 0.5) / count`.
 *
 * @param {number} index
 * @param {number} count
 * @returns {number}
 */
function tickPositionFraction(index, count) {
  if (count <= 1 || index === 0) {
    return 0;
  }
  if (index === count - 1) {
    return 1;
  }
  return (index + 0.5) / count;
}

/**
 * Smallest fractional horizontal gap between adjacent ticks in *indices*.
 *
 * @param {readonly number[]} indices
 * @param {number} count
 * @returns {number}
 */
function minTickPositionGap(indices, count) {
  let minGap = Number.POSITIVE_INFINITY;
  for (let i = 1; i < indices.length; i += 1) {
    const gap =
      tickPositionFraction(indices[i], count) - tickPositionFraction(indices[i - 1], count);
    if (gap < minGap) {
      minGap = gap;
    }
  }
  return minGap;
}

/**
 * Sample *target* monotonically increasing indices across `0..count-1` using *dividend*.
 *
 * @param {number} count
 * @param {number} target
 * @param {number} dividend
 * @returns {number[]}
 */
function sampleTickIndices(count, target, dividend) {
  if (target >= count) {
    return Array.from({ length: count }, (_, idx) => idx);
  }
  /** @type {number[]} */
  const picked = [];
  for (let k = 0; k < target; k += 1) {
    const idx =
      k === 0
        ? 0
        : k === target - 1
          ? count - 1
          : Math.min(count - 1, Math.round((k * dividend) / (target - 1)));
    if (picked.length === 0 || idx > picked[picked.length - 1]) {
      picked.push(idx);
    }
  }
  if (picked[picked.length - 1] !== count - 1) {
    picked.push(count - 1);
  }
  return picked;
}

/**
 * Choose monotonically increasing bucket indices for a density tier (`narrow` = 3,
 * `medium` = 4–5, `wide` = up to 7), always anchoring index `0` and index `count - 1`
 * while guaranteeing at least `MIN_TICK_GAP[density]` fractional spacing between every
 * adjacent pair (and between the last interior tick and the right edge) so medium bucket
 * counts (`count = 10, 11, 20`, etc.) never crowd at container breakpoints.
 *
 * @param {number} count
 * @param {TimelineDensity} density
 * @returns {number[]}
 */
function selectTickIndices(count, density) {
  if (count <= 0) {
    return [];
  }
  if (count === 1) {
    return [0];
  }
  if (count === 2) {
    return [0, 1];
  }

  /** @type {number} */
  let maxTarget;
  if (density === "narrow") {
    maxTarget = Math.min(count, 3);
  } else if (density === "medium") {
    maxTarget = count === 7 ? 4 : Math.min(count, 5);
  } else {
    maxTarget = count <= 7 ? count : 7;
  }

  const minGap = MIN_TICK_GAP[density];
  // Prefer `count` as the dividend for >= 12 buckets so standard calendar grids (24h, 30d,
  // 52w, 90d) land on clean human steps (4h/6h/12h, 5d/15d, 13w/26w), falling back to
  // `count - 1` (and reducing tick count cleanly) whenever any gap would fall under `minGap`.
  const dividends = count >= 12 ? [count, count - 1] : [count - 1];
  for (let target = maxTarget; target >= 3; target -= 1) {
    for (const dividend of dividends) {
      const candidate = sampleTickIndices(count, target, dividend);
      if (candidate.length === target && minTickPositionGap(candidate, count) >= minGap - 1e-9) {
        return candidate;
      }
    }
  }
  return [0, count - 1];
}

/**
 * Pick one consistent UTC label formatter across all provided index sets so every density
 * (`narrow`, `medium`, `wide`) uses the same precision and produces zero duplicate labels.
 *
 * @param {readonly (number | null)[]} startEpochs
 * @param {readonly (readonly number[])[]} indexSets
 * @param {TimelineBucketUnit} unit
 * @param {number} bucketStep
 * @returns {(epoch: number) => string}
 */
function chooseTickFormatter(startEpochs, indexSets, unit, bucketStep) {
  const validEpochs = startEpochs.filter((e) => e !== null);
  const firstEpoch = validEpochs.length > 0 ? /** @type {number} */ (validEpochs[0]) : null;
  const lastEpoch =
    validEpochs.length > 0 ? /** @type {number} */ (validEpochs[validEpochs.length - 1]) : null;
  const spanDays =
    firstEpoch !== null && lastEpoch !== null ? Math.max(0, (lastEpoch - firstEpoch) / 86400) : 0;

  /** @param {(epoch: number) => string} formatter @returns {boolean} */
  const isUniqueAcrossSets = (formatter) => {
    for (const indices of indexSets) {
      /** @type {Set<string>} */
      const seen = new Set();
      for (const idx of indices) {
        const epoch = startEpochs[idx];
        if (epoch === null) {
          continue;
        }
        const label = formatter(epoch);
        if (seen.has(label)) {
          return false;
        }
        seen.add(label);
      }
    }
    return true;
  };

  if (unit === "hour") {
    if (spanDays <= 1.05 && isUniqueAcrossSets(formatUtcHour)) {
      return formatUtcHour;
    }
    return (epoch) => `${formatUtcMonthDay(epoch)} ${formatUtcHour(epoch)}`;
  }

  if (unit === "day") {
    if (spanDays <= 360 && isUniqueAcrossSets(formatUtcMonthDay)) {
      return formatUtcMonthDay;
    }
    return formatUtcDay;
  }

  if (unit === "week") {
    if (spanDays <= 120 && isUniqueAcrossSets(formatUtcMonthDay)) {
      return formatUtcMonthDay;
    }
    if (isUniqueAcrossSets(formatUtcMonthYear)) {
      return formatUtcMonthYear;
    }
    if (spanDays <= 360 && isUniqueAcrossSets(formatUtcMonthDay)) {
      return formatUtcMonthDay;
    }
    return formatUtcDay;
  }

  // `unit === "month"`: use bare years on very long multi-decade histories when every
  // selected tick falls in a distinct year; otherwise use unambiguous `Mon YYYY`.
  if (bucketStep >= 6 && spanDays >= 365 * 6 && isUniqueAcrossSets(formatUtcYear)) {
    return formatUtcYear;
  }
  if (isUniqueAcrossSets(formatUtcMonthYear)) {
    return formatUtcMonthYear;
  }
  return formatUtcDay;
}

/**
 * Build frozen `TimelineAxisTick` items from chosen bucket *indices* and a chosen *formatter*.
 *
 * @param {readonly (number | null)[]} startEpochs
 * @param {readonly number[]} indices
 * @param {(epoch: number) => string} formatter
 * @returns {readonly TimelineAxisTick[]}
 */
function buildTicksFromIndices(startEpochs, indices, formatter) {
  const count = startEpochs.length;
  /** @type {TimelineAxisTick[]} */
  const ticks = [];
  for (const index of indices) {
    const epoch = startEpochs[index];
    const align = count === 1 || index === 0 ? "start" : index === count - 1 ? "end" : "center";
    const positionPct = Math.round(tickPositionFraction(index, count) * 10000) / 100;
    ticks.push(
      Object.freeze({
        index,
        label: epoch !== null ? formatter(epoch) : "",
        positionPct,
        align,
      }),
    );
  }
  return Object.freeze(ticks);
}

/**
 * Compute responsive X-axis increment ticks for *buckets* at a given `density`
 * (`narrow` = 3 ticks, `medium` = 4–5 ticks, `wide` = 6–8 ticks), cleanly aligned to
 * bucket positions (`positionPct`) with zero duplicate or ambiguous labels.
 *
 * @param {readonly TimelineBucketLike[] | null | undefined} buckets
 * @param {{
 *   bucket?: unknown,
 *   bucketStep?: unknown,
 *   density?: TimelineDensity,
 * }} [options]
 * @returns {readonly TimelineAxisTick[]}
 */
export function pickAxisTicks(buckets, options = {}) {
  if (!Array.isArray(buckets) || buckets.length === 0) {
    return Object.freeze([]);
  }
  const unit = normalizeBucketUnit(options.bucket, "week");
  const bucketStep = inferBucketStep(unit, buckets, options.bucketStep);
  const density =
    options.density === "narrow" || options.density === "medium" || options.density === "wide"
      ? options.density
      : "wide";

  const startEpochs = buckets.map((b) => parseUtcEpochSeconds(b?.start));
  const indices = selectTickIndices(buckets.length, density);
  const formatter = chooseTickFormatter(startEpochs, [indices], unit, bucketStep);
  return buildTicksFromIndices(startEpochs, indices, formatter);
}

/**
 * Compute all three responsive density tick sets (`narrow`, `medium`, `wide`) and their
 * deduplicated merged list tagged with the densities that display each tick. Container
 * queries toggle `[data-tick-densities~="..."]` in pure CSS with zero resize observer work.
 *
 * @param {readonly TimelineBucketLike[] | null | undefined} buckets
 * @param {{bucket?: unknown, bucketStep?: unknown}} [options]
 * @returns {ResponsiveTimelineTickSet}
 */
export function buildResponsiveAxisTicks(buckets, options = {}) {
  if (!Array.isArray(buckets) || buckets.length === 0) {
    return Object.freeze({
      narrow: Object.freeze([]),
      medium: Object.freeze([]),
      wide: Object.freeze([]),
      merged: Object.freeze([]),
    });
  }
  const unit = normalizeBucketUnit(options.bucket, "week");
  const bucketStep = inferBucketStep(unit, buckets, options.bucketStep);
  const startEpochs = buckets.map((b) => parseUtcEpochSeconds(b?.start));
  const narrowIdx = selectTickIndices(buckets.length, "narrow");
  const mediumIdx = selectTickIndices(buckets.length, "medium");
  const wideIdx = selectTickIndices(buckets.length, "wide");
  const formatter = chooseTickFormatter(
    startEpochs,
    [narrowIdx, mediumIdx, wideIdx],
    unit,
    bucketStep,
  );
  const narrow = buildTicksFromIndices(startEpochs, narrowIdx, formatter);
  const medium = buildTicksFromIndices(startEpochs, mediumIdx, formatter);
  const wide = buildTicksFromIndices(startEpochs, wideIdx, formatter);

  /** @type {Map<number, {tick: TimelineAxisTick, densities: TimelineDensity[]}>} */
  const byIndex = new Map();
  /** @param {readonly TimelineAxisTick[]} list @param {TimelineDensity} density */
  const merge = (list, density) => {
    for (const tick of list) {
      const existing = byIndex.get(tick.index);
      if (existing) {
        if (!existing.densities.includes(density)) {
          existing.densities.push(density);
        }
      } else {
        byIndex.set(tick.index, { tick, densities: [density] });
      }
    }
  };
  merge(narrow, "narrow");
  merge(medium, "medium");
  merge(wide, "wide");

  const merged = Object.freeze(
    [...byIndex.values()]
      .sort((a, b) => a.tick.index - b.tick.index)
      .map(({ tick, densities }) =>
        Object.freeze({
          index: tick.index,
          label: tick.label,
          positionPct: tick.positionPct,
          align: tick.align,
          densities: Object.freeze([...densities]),
        }),
      ),
  );

  return Object.freeze({ narrow, medium, wide, merged });
}

/**
 * Index merged responsive ticks by bucket index so vertical sparkline guide hairlines on
 * `Contributors` rows attach the exact matching `data-guide-densities` attribute.
 *
 * @param {ResponsiveTimelineTickSet | null | undefined} tickSet
 * @returns {Map<number, string>}
 */
export function buildGuideDensityMap(tickSet) {
  /** @type {Map<number, string>} */
  const map = new Map();
  if (!tickSet || !Array.isArray(tickSet.merged)) {
    return map;
  }
  for (const tick of tickSet.merged) {
    if (tick.densities.length > 0) {
      map.set(tick.index, tick.densities.join(" "));
    }
  }
  return map;
}

/**
 * Render an explicit bucket-unit / timeframe caption element (`.pulse-timeline-caption`).
 *
 * @param {Document} doc
 * @param {string} text
 * @param {{className?: string}} [options]
 * @returns {HTMLDivElement}
 */
export function renderTimelineCaption(doc, text, options = {}) {
  const el = doc.createElement("div");
  el.className = options.className
    ? `pulse-timeline-caption ${options.className}`
    : "pulse-timeline-caption";
  el.textContent = text;
  return el;
}

/**
 * Populate a responsive X-axis container element with positioned `.pulse-timeline-tick`
 * nodes driven by CSS `@container pulse-timeline` width breakpoints.
 *
 * @param {Document} doc
 * @param {HTMLElement} axisEl
 * @param {ResponsiveTimelineTickSet | null | undefined} tickSet
 */
export function paintTimelineAxis(doc, axisEl, tickSet) {
  const merged = tickSet?.merged ?? [];
  if (merged.length === 0) {
    axisEl.replaceChildren();
    axisEl.hidden = true;
    return;
  }
  /** @type {HTMLSpanElement[]} */
  const nodes = [];
  for (const tick of merged) {
    const span = doc.createElement("span");
    span.className = `pulse-timeline-tick pulse-timeline-tick-${tick.align}`;
    span.setAttribute("data-tick-index", String(tick.index));
    span.setAttribute("data-tick-align", tick.align);
    span.setAttribute("data-tick-densities", tick.densities.join(" "));
    span.style.setProperty("--tick-pos", `${tick.positionPct}%`);
    span.textContent = tick.label;
    nodes.push(span);
  }
  axisEl.replaceChildren(...nodes);
  axisEl.hidden = false;
}

/**
 * Create and populate a responsive X-axis element (`.pulse-timeline-axis`).
 *
 * @param {Document} doc
 * @param {ResponsiveTimelineTickSet | null | undefined} tickSet
 * @param {{className?: string}} [options]
 * @returns {HTMLDivElement}
 */
export function renderTimelineAxis(doc, tickSet, options = {}) {
  const axisEl = doc.createElement("div");
  axisEl.className = options.className
    ? `pulse-timeline-axis ${options.className}`
    : "pulse-timeline-axis";
  axisEl.setAttribute("aria-hidden", "true");
  paintTimelineAxis(doc, axisEl, tickSet);
  return axisEl;
}

/**
 * Render vertical bar slots into *chartEl* for Overview cadence, Activity cadence,
 * Contributors aggregate timeline, or Contributors per-row sparklines.
 *
 * @template {{commits: number, heightPct: number, tooltip: string}} TBucket
 * @param {Document} doc
 * @param {HTMLElement} chartEl
 * @param {readonly TBucket[]} buckets
 * @param {{
 *   slotClass: string,
 *   barClass: string,
 *   activeBarClass: string,
 *   zeroBarClass: string,
 *   guideDensities?: ReadonlyMap<number, string> | null,
 *   createSlot?: (doc: Document, bucket: TBucket, index: number) => HTMLElement,
 * }} options
 */
export function paintTimelineBars(doc, chartEl, buckets, options) {
  /** @type {HTMLElement[]} */
  const nodes = [];
  const guides = options.guideDensities ?? null;
  for (let i = 0; i < buckets.length; i += 1) {
    const bucket = buckets[i];
    const slot = options.createSlot
      ? options.createSlot(doc, bucket, i)
      : (() => {
          const el = doc.createElement("span");
          el.className = options.slotClass;
          return el;
        })();
    slot.setAttribute("data-bucket-index", String(i));
    slot.setAttribute("data-tip-text", bucket.tooltip);
    const guideDensity = guides?.get(i);
    if (guideDensity) {
      slot.setAttribute("data-guide-densities", guideDensity);
      const guideAlign = i === 0 ? "start" : i === buckets.length - 1 ? "end" : "center";
      slot.setAttribute("data-guide-align", guideAlign);
    }
    const bar = doc.createElement("span");
    bar.className =
      bucket.commits > 0
        ? `${options.barClass} ${options.activeBarClass}`
        : `${options.barClass} ${options.zeroBarClass}`;
    bar.style.setProperty("--bar-height", `${bucket.heightPct}%`);
    slot.append(bar);
    nodes.push(slot);
  }
  chartEl.replaceChildren(...nodes);
}

// ── Per-commit stacked add/del/merge bars & PR / PR-stack grouping (`mb-62nb`) ──

/**
 * @typedef {"diff" | "merge" | "empty"} CommitBarKind
 * @typedef {"full" | "compact" | "micro"} BracketLabelTier
 *
 * @typedef {Readonly<{
 *   number: number,
 *   title: string | null,
 *   state: "open" | "draft" | "merged" | "closed" | null,
 *   href: string,
 *   headOid: string | null,
 *   mergeCommitOid: string | null,
 *   stackNumber: number | null,
 *   fromCatalog: boolean,
 * }>} NormalizedPullGroup
 *
 * @typedef {Readonly<{
 *   number: number,
 *   title: string,
 *   href: string,
 *   baseRef: string | null,
 *   open: boolean,
 *   pullNumbers: readonly number[],
 * }>} NormalizedStackGroup
 *
 * @typedef {Readonly<{
 *   index: number,
 *   oid: string,
 *   shortOid: string,
 *   href: string,
 *   authoredAt: number,
 *   committedAt: number,
 *   subject: string,
 *   authorName: string,
 *   authorLogin: string | null,
 *   contributorId: string,
 *   isBot: boolean,
 *   additions: number,
 *   deletions: number,
 *   filesChanged: number,
 *   isMerge: boolean,
 *   parentCount: number,
 *   mergeParentOid: string | null,
 *   barKind: CommitBarKind,
 *   totalHeightPct: number,
 *   addPctOfBar: number,
 *   delPctOfBar: number,
 *   prNumber: number | null,
 *   prTitle: string | null,
 *   prState: "open" | "draft" | "merged" | "closed" | null,
 *   prHref: string | null,
 *   prFromCatalog: boolean,
 *   stackNumber: number | null,
 *   stackTitle: string | null,
 *   stackHref: string | null,
 *   tooltip: string,
 * }>} AssignedCommitBar
 *
 * @typedef {Readonly<{
 *   number: number,
 *   label: string,
 *   compactLabel: string,
 *   title: string | null,
 *   state: "open" | "draft" | "merged" | "closed" | null,
 *   href: string,
 *   fromCatalog: boolean,
 *   linkable: boolean,
 *   stackNumber: number | null,
 *   startIndex: number,
 *   endIndex: number,
 *   commitCount: number,
 *   startPct: number,
 *   widthPct: number,
 *   labelTier: BracketLabelTier,
 *   tooltip: string,
 * }>} CommitPrBracket
 *
 * @typedef {Readonly<{
 *   number: number,
 *   label: string,
 *   compactLabel: string,
 *   title: string,
 *   href: string,
 *   linkable: boolean,
 *   open: boolean,
 *   baseRef: string | null,
 *   pullNumbers: readonly number[],
 *   startIndex: number,
 *   endIndex: number,
 *   commitCount: number,
 *   startPct: number,
 *   widthPct: number,
 *   labelTier: BracketLabelTier,
 *   tooltip: string,
 * }>} CommitStackBracket
 *
 * @typedef {Readonly<{
 *   totalCommits: number,
 *   mergeCount: number,
 *   totalAdditions: number,
 *   totalDeletions: number,
 * }>} CommitBarsStats
 *
 * @typedef {Readonly<{
 *   commits: readonly AssignedCommitBar[],
 *   prBrackets: readonly CommitPrBracket[],
 *   stackBrackets: readonly CommitStackBracket[],
 *   hasPrGroups: boolean,
 *   hasStackGroups: boolean,
 *   caption: string,
 *   ticks: ResponsiveTimelineTickSet,
 *   stats: CommitBarsStats,
 * }>} AssignedCommitGroups
 *
 * @typedef {Readonly<{
 *   available: boolean,
 *   mode: "commits" | "bucketed",
 *   reason: string | null,
 *   totalCommits: number | null,
 *   cap: number,
 *   caption: string | null,
 *   commits: readonly AssignedCommitBar[],
 *   prBrackets: readonly CommitPrBracket[],
 *   stackBrackets: readonly CommitStackBracket[],
 *   hasPrGroups: boolean,
 *   hasStackGroups: boolean,
 *   ticks: ResponsiveTimelineTickSet,
 *   stats: CommitBarsStats,
 * }>} CommitBarsChartModel
 */

const FULL_COMMIT_OID_RE = /^[0-9a-f]{40}(?:[0-9a-f]{24})?$/i;

/** @param {unknown} raw @returns {number | null} */
function positiveInt(raw) {
  return typeof raw === "number" && Number.isInteger(raw) && raw >= 1 ? raw : null;
}

/** @param {unknown} raw @returns {string | null} */
function safeInternalHref(raw) {
  if (typeof raw !== "string" || raw.length === 0 || raw !== raw.trim()) {
    return null;
  }
  if (/\p{Cc}/u.test(raw)) {
    return null;
  }
  if (!raw.startsWith("/") || raw.startsWith("//") || raw.startsWith("/\\")) {
    return null;
  }
  return raw;
}

/** @param {unknown} raw @returns {string | null} */
function normalizeCommitOid(raw) {
  if (typeof raw !== "string") {
    return null;
  }
  const clean = raw.trim().toLowerCase();
  return FULL_COMMIT_OID_RE.test(clean) ? clean : null;
}

/** @param {MouseEvent} event @returns {boolean} */
function isPlainPrimaryClick(event) {
  return (
    !event.defaultPrevented &&
    event.button === 0 &&
    !event.metaKey &&
    !event.ctrlKey &&
    !event.shiftKey &&
    !event.altKey
  );
}

/**
 * Whether a ready `/api/git/pulse` snapshot qualifies to request on-demand per-commit
 * stacked bars from `GET /api/git/pulse/commits` without wasting network work on over-cap,
 * shallow, empty, or truncated windows.
 *
 * @param {unknown} pulseSnapshot
 * @param {number} [cap]
 * @returns {boolean}
 */
export function canRequestCommitBars(pulseSnapshot, cap = PULSE_COMMIT_BARS_MAX_COMMITS) {
  if (!pulseSnapshot || typeof pulseSnapshot !== "object") {
    return false;
  }
  const rec = /** @type {Record<string, unknown>} */ (pulseSnapshot);
  if (rec.is_repo === false) {
    return false;
  }
  const progress =
    rec.progress && typeof rec.progress === "object"
      ? /** @type {Record<string, unknown>} */ (rec.progress)
      : null;
  if (progress?.state !== "ready") {
    return false;
  }
  if (rec.shallow === true || progress.truncated === true) {
    return false;
  }
  const totals =
    rec.totals && typeof rec.totals === "object"
      ? /** @type {Record<string, unknown>} */ (rec.totals)
      : null;
  if (!totals) {
    return false;
  }
  const windowCount =
    typeof totals.commits_window === "number" && Number.isFinite(totals.commits_window)
      ? Math.trunc(totals.commits_window)
      : typeof totals.commits_default === "number" && Number.isFinite(totals.commits_default)
        ? Math.trunc(totals.commits_default)
        : null;
  return windowCount !== null && windowCount >= 1 && windowCount <= cap;
}

/**
 * Explicit caption for a per-commit stacked bar chart
 * (e.g. `19 commits · additions / deletions / merges · Last 24h (UTC)`).
 *
 * @param {number} commitCount
 * @param {string | null | undefined} [windowKey]
 * @param {{formatInteger?: (n: number) => string}} [options]
 * @returns {string}
 */
export function describeCommitBarsCaption(commitCount, windowKey = null, options = {}) {
  const fmt = options.formatInteger ?? fallbackFormatInteger;
  const count = Math.max(0, Math.trunc(commitCount || 0));
  const word = count === 1 ? "commit" : "commits";
  const timeframe = describeWindowTimeframe(windowKey);
  const base = `${fmt(count)} ${word} · additions / deletions / merges`;
  return timeframe ? `${base} · ${timeframe}` : base;
}

/**
 * Deduplicate identical adjacent/repeated labels in one tick list while preserving start/end
 * edge anchors so rapid commit bursts inside one minute or day never print duplicate ticks.
 *
 * @param {readonly TimelineAxisTick[]} ticks
 * @returns {readonly TimelineAxisTick[]}
 */
function deduplicateTickLabels(ticks) {
  if (ticks.length <= 1) {
    return ticks;
  }
  /** @type {TimelineAxisTick[]} */
  const kept = [];
  /** @type {Set<string>} */
  const seen = new Set();
  for (let i = 0; i < ticks.length; i += 1) {
    const tick = ticks[i];
    if (!tick.label) {
      continue;
    }
    const isLast = i === ticks.length - 1;
    if (seen.has(tick.label)) {
      // If the final tick collides with an interior tick (not start), replace that interior
      // tick with the edge-anchored final tick so the chart's right bound stays labeled.
      if (isLast && kept.length > 1 && kept[kept.length - 1].label === tick.label) {
        kept[kept.length - 1] = tick;
      }
      continue;
    }
    seen.add(tick.label);
    kept.push(tick);
  }
  return Object.freeze(kept);
}

/**
 * Compute responsive X-axis timestamp ticks (`narrow`, `medium`, `wide`, `merged`) aligned
 * directly to commit bar column positions with strictly unique UTC labels.
 *
 * @param {readonly {authoredAt: number}[]} commits
 * @param {string | null | undefined} [windowKey]
 * @returns {ResponsiveTimelineTickSet}
 */
export function buildCommitAxisTicks(commits, windowKey = null) {
  if (!Array.isArray(commits) || commits.length === 0) {
    return Object.freeze({
      narrow: Object.freeze([]),
      medium: Object.freeze([]),
      wide: Object.freeze([]),
      merged: Object.freeze([]),
    });
  }
  const startEpochs = commits.map((c) =>
    typeof c.authoredAt === "number" && Number.isFinite(c.authoredAt) ? c.authoredAt : null,
  );
  const valid = startEpochs.filter((e) => e !== null);
  const firstEpoch = valid.length > 0 ? /** @type {number} */ (valid[0]) : 0;
  const lastEpoch = valid.length > 0 ? /** @type {number} */ (valid[valid.length - 1]) : 0;
  const spanSeconds = Math.max(0, lastEpoch - firstEpoch);

  /** @type {TimelineBucketUnit} */
  let unit;
  if (windowKey === "24h" || spanSeconds <= 36 * 3600) {
    unit = "hour";
  } else if (spanSeconds <= 120 * 86400) {
    unit = "day";
  } else if (spanSeconds <= 400 * 86400) {
    unit = "week";
  } else {
    unit = "month";
  }

  const narrowIdx = selectTickIndices(commits.length, "narrow");
  const mediumIdx = selectTickIndices(commits.length, "medium");
  const wideIdx = selectTickIndices(commits.length, "wide");
  const formatter = chooseTickFormatter(startEpochs, [narrowIdx, mediumIdx, wideIdx], unit, 1);

  const narrow = deduplicateTickLabels(buildTicksFromIndices(startEpochs, narrowIdx, formatter));
  const medium = deduplicateTickLabels(buildTicksFromIndices(startEpochs, mediumIdx, formatter));
  const wide = deduplicateTickLabels(buildTicksFromIndices(startEpochs, wideIdx, formatter));

  /** @type {Map<number, {tick: TimelineAxisTick, densities: TimelineDensity[]}>} */
  const byIndex = new Map();
  /** @param {readonly TimelineAxisTick[]} list @param {TimelineDensity} density */
  const merge = (list, density) => {
    for (const tick of list) {
      const existing = byIndex.get(tick.index);
      if (existing) {
        if (!existing.densities.includes(density)) {
          existing.densities.push(density);
        }
      } else {
        byIndex.set(tick.index, { tick, densities: [density] });
      }
    }
  };
  merge(narrow, "narrow");
  merge(medium, "medium");
  merge(wide, "wide");

  const merged = Object.freeze(
    [...byIndex.values()]
      .sort((a, b) => a.tick.index - b.tick.index)
      .map(({ tick, densities }) =>
        Object.freeze({
          index: tick.index,
          label: tick.label,
          positionPct: tick.positionPct,
          align: tick.align,
          densities: Object.freeze([...densities]),
        }),
      ),
  );

  return Object.freeze({ narrow, medium, wide, merged });
}

/**
 * Pure DOM-free commit-bar scaling and hierarchical PR / PR-stack grouping engine (`mb-62nb`).
 *
 * Maps each `PulseCommitBar` to its PR by strict priority:
 * 1. Exact OID match against cached GitHub pulls (`merge_parent_oid == pull.head_oid`,
 *    `oid == pull.merge_commit_oid`, or `oid == pull.head_oid`),
 * 2. Cached catalog PR number match (`commit.pr_number == pull.number`),
 * 3. Unambiguous standalone `commit.pr_number` fallback (works even on local-only repositories
 *    without a GitHub cache).
 *
 * Resolves PR Stack membership from `commitGroups.stacks` / `pull.stack_number`, computes
 * log-balanced stacked green additions / red deletions / purple merge bar heights, and groups
 * contiguous runs into non-overlapping `PR #N` and `Stack #S` hierarchy brackets.
 *
 * @param {readonly unknown[] | null | undefined} rawCommits
 * @param {unknown} [commitGroups]
 * @param {{
 *   windowKey?: string | null,
 *   formatInteger?: (n: number) => string,
 *   shortCommit?: (oid: string) => string,
 *   githubContributorsSnapshot?: unknown,
 *   allowPrLinks?: boolean,
 * }} [options]
 * @returns {AssignedCommitGroups}
 */
export function assignCommitGroups(rawCommits, commitGroups = null, options = {}) {
  const fmt = options.formatInteger ?? fallbackFormatInteger;
  const fmtShort =
    options.shortCommit ??
    (typeof window !== "undefined" && typeof window.metabrowser?.shortCommit === "function"
      ? window.metabrowser.shortCommit
      : (/** @type {string} */ value) => value);
  const ghLookup = parseGitHubIdentityLookup(options.githubContributorsSnapshot);

  // Parse optional cached GitHub `commit_groups` overlay (`pulls` + `stacks`).
  const groupsObj =
    commitGroups && typeof commitGroups === "object"
      ? /** @type {Record<string, unknown>} */ (commitGroups)
      : null;
  const overlayAvailable = groupsObj?.available !== false && groupsObj !== null;
  const allowPrLinks =
    options.allowPrLinks !== undefined ? options.allowPrLinks === true : overlayAvailable;

  /** @type {Map<number, NormalizedStackGroup>} */
  const stacksByNumber = new Map();
  /** @type {Map<number, number>} */
  const stackNumberByPull = new Map();
  if (overlayAvailable && Array.isArray(groupsObj.stacks)) {
    for (const raw of groupsObj.stacks) {
      if (!raw || typeof raw !== "object") {
        continue;
      }
      const rec = /** @type {Record<string, unknown>} */ (raw);
      const num = positiveInt(rec.number);
      if (num === null || stacksByNumber.has(num)) {
        continue;
      }
      const rawPullNums = Array.isArray(rec.pull_numbers) ? rec.pull_numbers : [];
      /** @type {number[]} */
      const pullNums = [];
      for (const pn of rawPullNums) {
        const parsed = positiveInt(pn);
        if (parsed !== null && !pullNums.includes(parsed)) {
          pullNums.push(parsed);
          if (!stackNumberByPull.has(parsed)) {
            stackNumberByPull.set(parsed, num);
          }
        }
      }
      const href = safeInternalHref(rec.href) ?? `/stack/${num}`;
      const title =
        typeof rec.title === "string" && rec.title.trim() ? rec.title.trim() : `Stack #${num}`;
      const baseRef =
        typeof rec.base_ref === "string" && rec.base_ref.trim() ? rec.base_ref.trim() : null;
      stacksByNumber.set(
        num,
        Object.freeze({
          number: num,
          title,
          href,
          baseRef,
          open: rec.open === true,
          pullNumbers: Object.freeze(pullNums),
        }),
      );
    }
  }

  /** @type {Map<number, NormalizedPullGroup>} */
  const pullsByNumber = new Map();
  /** @type {Map<string, NormalizedPullGroup[]>} */
  const pullsByHeadOid = new Map();
  /** @type {Map<string, NormalizedPullGroup[]>} */
  const pullsByMergeOid = new Map();
  if (overlayAvailable && Array.isArray(groupsObj.pulls)) {
    for (const raw of groupsObj.pulls) {
      if (!raw || typeof raw !== "object") {
        continue;
      }
      const rec = /** @type {Record<string, unknown>} */ (raw);
      const num = positiveInt(rec.number);
      if (num === null || pullsByNumber.has(num)) {
        continue;
      }
      const rawState = rec.state;
      const state =
        rawState === "open" ||
        rawState === "draft" ||
        rawState === "merged" ||
        rawState === "closed"
          ? rawState
          : null;
      const headOid = normalizeCommitOid(rec.head_oid);
      const mergeCommitOid = normalizeCommitOid(rec.merge_commit_oid);
      const explicitStack = positiveInt(rec.stack_number);
      const stackNumber = explicitStack ?? stackNumberByPull.get(num) ?? null;
      if (stackNumber !== null && !stackNumberByPull.has(num)) {
        stackNumberByPull.set(num, stackNumber);
      }
      const pull = Object.freeze({
        number: num,
        title: typeof rec.title === "string" && rec.title.trim() ? rec.title.trim() : null,
        state,
        href: safeInternalHref(rec.href) ?? `/pull/${num}`,
        headOid,
        mergeCommitOid,
        stackNumber,
        fromCatalog: true,
      });
      pullsByNumber.set(num, pull);
      if (headOid) {
        const list = pullsByHeadOid.get(headOid) ?? [];
        list.push(pull);
        pullsByHeadOid.set(headOid, list);
      }
      if (mergeCommitOid) {
        const list = pullsByMergeOid.get(mergeCommitOid) ?? [];
        list.push(pull);
        pullsByMergeOid.set(mergeCommitOid, list);
      }
    }
  }

  /**
   * @param {readonly NormalizedPullGroup[] | undefined} candidates
   * @param {number | null} subjectPr
   * @returns {NormalizedPullGroup | null}
   */
  const pickCandidatePull = (candidates, subjectPr) => {
    if (!candidates || candidates.length === 0) {
      return null;
    }
    if (subjectPr !== null) {
      const exact = candidates.find((p) => p.number === subjectPr);
      if (exact) {
        return exact;
      }
    }
    return candidates[0];
  };

  // Pass 1: sanitize commits and compute balanced log scale ceiling.
  /** @type {Array<{
   *   oid: string,
   *   shortOid: string,
   *   authoredAt: number,
   *   committedAt: number,
   *   subject: string,
   *   authorName: string,
   *   contributorId: string,
   *   isBot: boolean,
   *   additions: number,
   *   deletions: number,
   *   filesChanged: number,
   *   isMerge: boolean,
   *   parentCount: number,
   *   mergeParentOid: string | null,
   *   subjectPr: number | null,
   * }>} */
  const cleanCommits = [];
  let maxLog = 0;
  if (Array.isArray(rawCommits)) {
    for (const raw of rawCommits) {
      if (!raw || typeof raw !== "object") {
        continue;
      }
      const rec = /** @type {Record<string, unknown>} */ (raw);
      const oid = normalizeCommitOid(rec.oid);
      if (!oid) {
        continue;
      }
      const shortOid =
        typeof rec.short_oid === "string" && rec.short_oid.trim()
          ? rec.short_oid.trim()
          : fmtShort(oid);
      const authoredAt =
        typeof rec.authored_at === "number" && Number.isFinite(rec.authored_at)
          ? Math.max(0, Math.trunc(rec.authored_at))
          : 0;
      const committedAt =
        typeof rec.committed_at === "number" && Number.isFinite(rec.committed_at)
          ? Math.max(0, Math.trunc(rec.committed_at))
          : authoredAt;
      const subject = typeof rec.subject === "string" ? rec.subject.trim() : "";
      const authorName =
        typeof rec.author_name === "string" && rec.author_name.trim()
          ? rec.author_name.trim()
          : "Unknown";
      const contributorId =
        typeof rec.contributor_id === "string" && rec.contributor_id.trim()
          ? rec.contributor_id.trim()
          : "";
      const additions = Math.max(0, Math.trunc(Number(rec.additions) || 0));
      const deletions = Math.max(0, Math.trunc(Number(rec.deletions) || 0));
      const filesChanged = Math.max(0, Math.trunc(Number(rec.files_changed) || 0));
      const parentCount = Math.max(0, Math.trunc(Number(rec.parent_count) || 0));
      const isMerge = rec.is_merge === true || parentCount > 1;
      const mergeParentOid = isMerge ? normalizeCommitOid(rec.merge_parent_oid) : null;
      const subjectPr = positiveInt(rec.pr_number);

      const lineTotal = additions + deletions;
      if (lineTotal > 0) {
        const logScore = Math.log1p(lineTotal);
        if (logScore > maxLog) {
          maxLog = logScore;
        }
      }
      cleanCommits.push({
        oid,
        shortOid,
        authoredAt,
        committedAt,
        subject,
        authorName,
        contributorId,
        isBot: rec.is_bot === true,
        additions,
        deletions,
        filesChanged,
        isMerge,
        parentCount,
        mergeParentOid,
        subjectPr,
      });
    }
  }

  if (cleanCommits.length === 0) {
    return Object.freeze({
      commits: Object.freeze([]),
      prBrackets: Object.freeze([]),
      stackBrackets: Object.freeze([]),
      hasPrGroups: false,
      hasStackGroups: false,
      caption: describeCommitBarsCaption(0, options.windowKey, { formatInteger: fmt }),
      ticks: buildCommitAxisTicks([], options.windowKey),
      stats: Object.freeze({
        totalCommits: 0,
        mergeCount: 0,
        totalAdditions: 0,
        totalDeletions: 0,
      }),
    });
  }

  const effectiveMaxLog = Math.max(maxLog, Math.log1p(1));
  let mergeCount = 0;
  let totalAdditions = 0;
  let totalDeletions = 0;

  // Pass 2: assign PR + Stack and compute balanced per-commit bar geometry & tooltip.
  /** @type {AssignedCommitBar[]} */
  const assignedCommits = [];
  for (let i = 0; i < cleanCommits.length; i += 1) {
    const c = cleanCommits[i];
    if (c.isMerge) {
      mergeCount += 1;
    }
    totalAdditions += c.additions;
    totalDeletions += c.deletions;

    // Priority 1: exact OID match (`merge_parent_oid == pull.head_oid`,
    // `oid == pull.merge_commit_oid`, or `oid == pull.head_oid`).
    /** @type {NormalizedPullGroup | null} */
    let matchedPull =
      (c.mergeParentOid
        ? pickCandidatePull(pullsByHeadOid.get(c.mergeParentOid), c.subjectPr)
        : null) ??
      pickCandidatePull(pullsByMergeOid.get(c.oid), c.subjectPr) ??
      pickCandidatePull(pullsByHeadOid.get(c.oid), c.subjectPr);

    // Priority 2: cached PR number match (`commit.pr_number == pull.number`).
    if (!matchedPull && c.subjectPr !== null) {
      matchedPull = pullsByNumber.get(c.subjectPr) ?? null;
    }

    // Priority 3: unambiguous standalone `commit.pr_number` fallback (works offline / local-only).
    if (!matchedPull && c.subjectPr !== null) {
      matchedPull = Object.freeze({
        number: c.subjectPr,
        title: null,
        state: null,
        href: `/pull/${c.subjectPr}`,
        headOid: null,
        mergeCommitOid: null,
        stackNumber: stackNumberByPull.get(c.subjectPr) ?? null,
        fromCatalog: false,
      });
    }

    const stackNum = matchedPull
      ? (matchedPull.stackNumber ?? stackNumberByPull.get(matchedPull.number) ?? null)
      : null;
    const matchedStack = stackNum !== null ? (stacksByNumber.get(stackNum) ?? null) : null;

    // Balanced log-scaled height (`Math.log1p`) keeps small commits visible beside large
    // refactors while preserving relative magnitude and exact `+A / -D` segment ratios.
    const lineTotal = c.additions + c.deletions;
    /** @type {CommitBarKind} */
    let barKind;
    let totalHeightPct = 12;
    let addPctOfBar = 0;
    let delPctOfBar = 0;
    if (c.isMerge) {
      barKind = "merge";
      // Standard 2-parent merge commits emit 0 numstat lines unless conflict edits exist;
      // hold a calm recognizable 40% height so purple merges stand out clearly at a glance.
      totalHeightPct =
        lineTotal > 0
          ? Math.max(20, Math.min(100, Math.round((Math.log1p(lineTotal) / effectiveMaxLog) * 100)))
          : 40;
    } else if (lineTotal > 0) {
      barKind = "diff";
      totalHeightPct = Math.max(
        14,
        Math.min(100, Math.round((Math.log1p(lineTotal) / effectiveMaxLog) * 100)),
      );
      if (c.additions > 0 && c.deletions === 0) {
        addPctOfBar = 100;
        delPctOfBar = 0;
      } else if (c.deletions > 0 && c.additions === 0) {
        addPctOfBar = 0;
        delPctOfBar = 100;
      } else {
        const rawAdd = Math.round((c.additions / lineTotal) * 100);
        addPctOfBar = Math.max(8, Math.min(92, rawAdd));
        delPctOfBar = 100 - addPctOfBar;
      }
    } else {
      barKind = "empty";
      totalHeightPct = 12;
    }

    const normalizedActor = normalizeActorWithLookup(
      {
        name: c.authorName,
        contributor_id: c.contributorId || null,
        is_bot: c.isBot,
      },
      ghLookup,
      { commitOid: c.oid, gitId: c.contributorId || null },
    );
    const authorDisplay = normalizedActor.name || c.authorName;
    const authorLogin = normalizedActor.login;
    const authorText =
      authorLogin && authorLogin.toLowerCase() !== authorDisplay.toLowerCase()
        ? `${authorDisplay} (@${authorLogin})`
        : authorDisplay;

    const whenText =
      c.authoredAt > 0 ? `${formatUtcDay(c.authoredAt)} ${formatUtcHour(c.authoredAt)} UTC` : null;
    const fileWord = c.filesChanged === 1 ? "file" : "files";
    let statText = "";
    if (c.isMerge) {
      statText =
        lineTotal > 0
          ? `Merge commit (+${fmt(c.additions)} \u2212${fmt(c.deletions)}, ${fmt(c.filesChanged)} ${fileWord})`
          : "Merge commit";
    } else if (lineTotal > 0) {
      statText = `+${fmt(c.additions)} \u2212${fmt(c.deletions)} (${fmt(c.filesChanged)} ${fileWord})`;
    } else if (c.filesChanged > 0) {
      statText = `${fmt(c.filesChanged)} ${fileWord} changed (binary or empty)`;
    } else {
      statText = "Empty commit";
    }

    /** @type {string[]} */
    const tipParts = [c.shortOid];
    if (c.subject) {
      tipParts.push(c.subject);
    }
    tipParts.push(authorText);
    if (whenText) {
      tipParts.push(whenText);
    }
    tipParts.push(statText);
    if (matchedPull) {
      tipParts.push(`Pull request #${matchedPull.number}`);
    }
    if (matchedStack) {
      tipParts.push(`Stack #${matchedStack.number}`);
    }

    assignedCommits.push(
      Object.freeze({
        index: i,
        oid: c.oid,
        shortOid: c.shortOid,
        href: `/commit/${encodeURIComponent(c.oid)}`,
        authoredAt: c.authoredAt,
        committedAt: c.committedAt,
        subject: c.subject,
        authorName: authorDisplay,
        authorLogin,
        contributorId: c.contributorId,
        isBot: c.isBot || normalizedActor.isBot,
        additions: c.additions,
        deletions: c.deletions,
        filesChanged: c.filesChanged,
        isMerge: c.isMerge,
        parentCount: c.parentCount,
        mergeParentOid: c.mergeParentOid,
        barKind,
        totalHeightPct,
        addPctOfBar,
        delPctOfBar,
        prNumber: matchedPull ? matchedPull.number : null,
        prTitle: matchedPull ? matchedPull.title : null,
        prState: matchedPull ? matchedPull.state : null,
        prHref: matchedPull ? matchedPull.href : null,
        prFromCatalog: matchedPull ? matchedPull.fromCatalog : false,
        stackNumber: matchedStack ? matchedStack.number : null,
        stackTitle: matchedStack ? matchedStack.title : null,
        stackHref: matchedStack ? matchedStack.href : null,
        tooltip: tipParts.join(" · "),
      }),
    );
  }

  // Pass 3: group contiguous runs into non-overlapping PR (`#N`) and PR-stack (`Stack #S`) brackets.
  const totalCount = assignedCommits.length;
  /** @type {CommitPrBracket[]} */
  const prBrackets = [];
  let idx = 0;
  while (idx < totalCount) {
    const first = assignedCommits[idx];
    if (first.prNumber === null) {
      idx += 1;
      continue;
    }
    let end = idx;
    while (end + 1 < totalCount && assignedCommits[end + 1].prNumber === first.prNumber) {
      end += 1;
    }
    const commitCount = end - idx + 1;
    const startPct = Math.round((idx / totalCount) * 10000) / 100;
    const widthPct = Math.round((commitCount / totalCount) * 10000) / 100;
    /** @type {BracketLabelTier} */
    const labelTier = widthPct >= 4 ? "full" : widthPct >= 2.2 ? "compact" : "micro";
    const commitWord = commitCount === 1 ? "commit" : "commits";
    /** @type {string[]} */
    const prTip = [
      first.prTitle
        ? `Pull request #${first.prNumber}: ${first.prTitle}`
        : `Pull request #${first.prNumber}`,
    ];
    prTip.push(`${fmt(commitCount)} ${commitWord}`);
    if (first.stackNumber !== null) {
      prTip.push(`Stack #${first.stackNumber}`);
    }
    prBrackets.push(
      Object.freeze({
        number: first.prNumber,
        label: `#${first.prNumber}`,
        compactLabel: `#${first.prNumber}`,
        title: first.prTitle,
        state: first.prState,
        href: first.prHref ?? `/pull/${first.prNumber}`,
        fromCatalog: first.prFromCatalog,
        linkable: allowPrLinks,
        stackNumber: first.stackNumber,
        startIndex: idx,
        endIndex: end,
        commitCount,
        startPct,
        widthPct,
        labelTier,
        tooltip: prTip.join(" · "),
      }),
    );
    idx = end + 1;
  }

  /** @type {CommitStackBracket[]} */
  const stackBrackets = [];
  idx = 0;
  while (idx < totalCount) {
    const first = assignedCommits[idx];
    if (first.stackNumber === null) {
      idx += 1;
      continue;
    }
    let end = idx;
    /** @type {number[]} */
    const runPullNums = [];
    while (end < totalCount && assignedCommits[end].stackNumber === first.stackNumber) {
      const pn = assignedCommits[end].prNumber;
      if (pn !== null && !runPullNums.includes(pn)) {
        runPullNums.push(pn);
      }
      if (end + 1 < totalCount && assignedCommits[end + 1].stackNumber === first.stackNumber) {
        end += 1;
      } else {
        break;
      }
    }
    const commitCount = end - idx + 1;
    const startPct = Math.round((idx / totalCount) * 10000) / 100;
    const widthPct = Math.round((commitCount / totalCount) * 10000) / 100;
    /** @type {BracketLabelTier} */
    const labelTier = widthPct >= 8 ? "full" : widthPct >= 3.5 ? "compact" : "micro";
    const stackInfo = stacksByNumber.get(first.stackNumber) ?? null;
    const commitWord = commitCount === 1 ? "commit" : "commits";
    /** @type {string[]} */
    const stackTip = [stackInfo?.title ?? `Stack #${first.stackNumber}`];
    if (runPullNums.length > 0) {
      stackTip.push(runPullNums.map((n) => `#${n}`).join(", "));
    }
    stackTip.push(`${fmt(commitCount)} ${commitWord}`);
    stackBrackets.push(
      Object.freeze({
        number: first.stackNumber,
        label: `Stack #${first.stackNumber}`,
        compactLabel: `S#${first.stackNumber}`,
        title: stackInfo?.title ?? `Stack #${first.stackNumber}`,
        href: stackInfo?.href ?? first.stackHref ?? `/stack/${first.stackNumber}`,
        linkable: allowPrLinks,
        open: stackInfo?.open === true,
        baseRef: stackInfo?.baseRef ?? null,
        pullNumbers: Object.freeze(runPullNums),
        startIndex: idx,
        endIndex: end,
        commitCount,
        startPct,
        widthPct,
        labelTier,
        tooltip: stackTip.join(" · "),
      }),
    );
    idx = end + 1;
  }

  const frozenCommits = Object.freeze(assignedCommits);
  return Object.freeze({
    commits: frozenCommits,
    prBrackets: Object.freeze(prBrackets),
    stackBrackets: Object.freeze(stackBrackets),
    hasPrGroups: prBrackets.length > 0,
    hasStackGroups: stackBrackets.length > 0,
    caption: describeCommitBarsCaption(frozenCommits.length, options.windowKey, {
      formatInteger: fmt,
    }),
    ticks: buildCommitAxisTicks(frozenCommits, options.windowKey),
    stats: Object.freeze({
      totalCommits: frozenCommits.length,
      mergeCount,
      totalAdditions,
      totalDeletions,
    }),
  });
}

/**
 * Pure wrapper converting a raw `GET /api/git/pulse/commits` snapshot + optional
 * `commit_groups` overlay into a ready stacked commit-bar chart model or a clean
 * `"bucketed"` graceful-degradation descriptor (`over_cap`, `shallow`, `indexing`, empty).
 *
 * @param {unknown} commitBarsSnapshot
 * @param {unknown} [commitGroups]
 * @param {{
 *   windowKey?: string | null,
 *   formatInteger?: (n: number) => string,
 *   shortCommit?: (oid: string) => string,
 *   githubContributorsSnapshot?: unknown,
 *   allowPrLinks?: boolean,
 * }} [options]
 * @returns {CommitBarsChartModel}
 */
export function describeCommitBarsChart(commitBarsSnapshot, commitGroups = null, options = {}) {
  const rec =
    commitBarsSnapshot && typeof commitBarsSnapshot === "object"
      ? /** @type {Record<string, unknown>} */ (commitBarsSnapshot)
      : null;
  const cap =
    typeof rec?.cap === "number" && Number.isFinite(rec.cap) && rec.cap >= 1
      ? Math.trunc(rec.cap)
      : PULSE_COMMIT_BARS_MAX_COMMITS;
  const reason = typeof rec?.reason === "string" && rec.reason ? rec.reason : null;
  const totalCommits =
    typeof rec?.total_commits === "number" && Number.isFinite(rec.total_commits)
      ? Math.max(0, Math.trunc(rec.total_commits))
      : null;
  const rawCommits = Array.isArray(rec?.commits) ? rec.commits : [];

  if (rec?.available !== true || rawCommits.length === 0) {
    return Object.freeze({
      available: false,
      mode: "bucketed",
      reason,
      totalCommits,
      cap,
      caption: null,
      commits: Object.freeze([]),
      prBrackets: Object.freeze([]),
      stackBrackets: Object.freeze([]),
      hasPrGroups: false,
      hasStackGroups: false,
      ticks: buildCommitAxisTicks([], options.windowKey),
      stats: Object.freeze({
        totalCommits: 0,
        mergeCount: 0,
        totalAdditions: 0,
        totalDeletions: 0,
      }),
    });
  }

  const assigned = assignCommitGroups(rawCommits, commitGroups, options);
  if (assigned.commits.length === 0) {
    return Object.freeze({
      available: false,
      mode: "bucketed",
      reason,
      totalCommits: 0,
      cap,
      caption: null,
      commits: Object.freeze([]),
      prBrackets: Object.freeze([]),
      stackBrackets: Object.freeze([]),
      hasPrGroups: false,
      hasStackGroups: false,
      ticks: buildCommitAxisTicks([], options.windowKey),
      stats: assigned.stats,
    });
  }

  return Object.freeze({
    available: true,
    mode: "commits",
    reason: null,
    totalCommits: assigned.commits.length,
    cap,
    caption: assigned.caption,
    commits: assigned.commits,
    prBrackets: assigned.prBrackets,
    stackBrackets: assigned.stackBrackets,
    hasPrGroups: assigned.hasPrGroups,
    hasStackGroups: assigned.hasStackGroups,
    ticks: assigned.ticks,
    stats: assigned.stats,
  });
}

/**
 * Bind an internal route click handler (`mb.navigation.openRoute`) onto an `<a>` element.
 *
 * @param {HTMLAnchorElement} linkEl
 * @param {string} href
 * @param {MetabrowserPublicSdk | null | undefined} mb
 */
function bindInternalRouteClick(linkEl, href, mb) {
  linkEl.addEventListener("click", (event) => {
    const mouse = /** @type {MouseEvent} */ (event);
    if (!isPlainPrimaryClick(mouse)) {
      return;
    }
    mouse.stopPropagation();
    if (typeof mb?.navigation?.openRoute === "function" && mb.navigation.openRoute(href)) {
      mouse.preventDefault();
    }
  });
}

/**
 * Paint stacked per-commit add/del/merge bar links into *chartEl* (`mb-62nb`).
 * Each commit is a real `<a href="/commit/<oid>">` slot with semantic green add,
 * red deletion, purple merge, or calm neutral empty segments and zero `scaleY` hover.
 *
 * @param {Document} doc
 * @param {HTMLElement} chartEl
 * @param {Pick<CommitBarsChartModel, "commits">} model
 * @param {{mb?: MetabrowserPublicSdk | null}} [options]
 */
export function paintStackedCommitBars(doc, chartEl, model, options = {}) {
  const commits = model.commits;
  chartEl.style.setProperty("--commit-bars", String(Math.max(1, commits.length)));
  chartEl.setAttribute("data-commit-density", commits.length > 60 ? "dense" : "normal");

  /** @type {HTMLAnchorElement[]} */
  const nodes = [];
  for (const commit of commits) {
    const slot = doc.createElement("a");
    slot.className = "pulse-commit-bar-slot";
    slot.setAttribute("href", commit.href);
    slot.setAttribute("data-commit-oid", commit.oid);
    slot.setAttribute("data-commit-kind", commit.barKind);
    slot.setAttribute("data-tip-text", commit.tooltip);
    slot.setAttribute("aria-label", commit.tooltip);
    if (commit.prNumber !== null) {
      slot.setAttribute("data-pr-number", String(commit.prNumber));
    }
    if (commit.stackNumber !== null) {
      slot.setAttribute("data-stack-number", String(commit.stackNumber));
    }
    bindInternalRouteClick(slot, commit.href, options.mb);

    const stack = doc.createElement("span");
    stack.className = `pulse-commit-bar-stack pulse-commit-bar-stack-${commit.barKind}`;
    stack.style.setProperty("--bar-height", `${commit.totalHeightPct}%`);

    if (commit.barKind === "merge") {
      const seg = doc.createElement("span");
      seg.className = "pulse-commit-seg pulse-commit-seg-merge";
      stack.append(seg);
    } else if (commit.barKind === "empty") {
      const seg = doc.createElement("span");
      seg.className = "pulse-commit-seg pulse-commit-seg-empty";
      stack.append(seg);
    } else {
      if (commit.addPctOfBar > 0) {
        const addSeg = doc.createElement("span");
        addSeg.className = "pulse-commit-seg pulse-commit-seg-add";
        addSeg.style.setProperty("--seg-height", `${commit.addPctOfBar}%`);
        stack.append(addSeg);
      }
      if (commit.delPctOfBar > 0) {
        const delSeg = doc.createElement("span");
        delSeg.className = "pulse-commit-seg pulse-commit-seg-del";
        delSeg.style.setProperty("--seg-height", `${commit.delPctOfBar}%`);
        stack.append(delSeg);
      }
    }

    slot.append(stack);
    nodes.push(slot);
  }
  chartEl.replaceChildren(...nodes);
}

/**
 * Render one CSS-grid-aligned hairline grouping bracket track (`PR #N` or `Stack #S`) directly
 * beneath stacked commit bars (`--commit-bars` columns keep left/right hairlines aligned to the
 * exact subpixel edges of their commit bars with zero overlap and zero ResizeObservers).
 *
 * @param {Document} doc
 * @param {"pr" | "stack"} kind
 * @param {readonly (CommitPrBracket | CommitStackBracket)[]} brackets
 * @param {number} commitCount
 * @param {MetabrowserPublicSdk | null | undefined} mb
 * @returns {HTMLDivElement}
 */
function renderBracketTrack(doc, kind, brackets, commitCount, mb) {
  const track = doc.createElement("div");
  track.className = `pulse-commit-brackets pulse-commit-brackets-${kind}`;
  track.style.setProperty("--commit-bars", String(Math.max(1, commitCount)));
  track.setAttribute("data-commit-density", commitCount > 60 ? "dense" : "normal");
  track.setAttribute("role", "group");
  track.setAttribute(
    "aria-label",
    kind === "pr" ? "Pull request commit groups" : "Pull request stack commit groups",
  );

  for (const bracket of brackets) {
    const isLink = bracket.linkable;
    const el = doc.createElement(isLink ? "a" : "span");
    el.className = `pulse-commit-bracket pulse-commit-bracket--${kind}`;
    el.style.setProperty("grid-column", `${bracket.startIndex + 1} / ${bracket.endIndex + 2}`);
    el.setAttribute("data-bracket-kind", kind);
    el.setAttribute("data-bracket-number", String(bracket.number));
    el.setAttribute("data-bracket-tier", bracket.labelTier);
    if (bracket.labelTier !== "full") {
      el.setAttribute("data-bracket-compact", "true");
    }
    el.setAttribute("data-tip-text", bracket.tooltip);
    el.setAttribute("aria-label", bracket.tooltip);
    if (isLink) {
      el.setAttribute("href", bracket.href);
      bindInternalRouteClick(/** @type {HTMLAnchorElement} */ (el), bracket.href, mb);
    }

    if (bracket.labelTier !== "micro") {
      const label = doc.createElement("span");
      label.className = "pulse-commit-bracket-label";
      label.textContent = bracket.labelTier === "full" ? bracket.label : bracket.compactLabel;
      el.append(label);
    }
    track.append(el);
  }
  return track;
}

/**
 * Render the complete shared stacked per-commit bar timeline (header with explicit caption +
 * compact legend swatches, stacked add/del/merge bars, optional hierarchical PR `#N` and
 * `Stack #S` brackets in full mode, and responsive X-axis timestamp ticks).
 *
 * @param {Document} doc
 * @param {CommitBarsChartModel} model
 * @param {{
 *   compact?: boolean,
 *   mb?: MetabrowserPublicSdk | null,
 *   className?: string,
 *   chartClassName?: string,
 *   captionClassName?: string,
 *   axisClassName?: string,
 *   onBackgroundClick?: (() => void) | null,
 * }} [options]
 * @returns {HTMLDivElement}
 */
export function renderStackedCommitChart(doc, model, options = {}) {
  const compact = options.compact === true;
  const wrap = doc.createElement("div");
  wrap.className = options.className
    ? `pulse-timeline pulse-commit-timeline ${options.className}`
    : "pulse-timeline pulse-commit-timeline";
  wrap.setAttribute("data-timeline-mode", "commits");

  const header = doc.createElement("div");
  header.className = compact
    ? "pulse-commit-header pulse-commit-header--compact"
    : "pulse-commit-header";
  const caption = renderTimelineCaption(doc, model.caption ?? "", {
    className: options.captionClassName,
  });

  const legend = doc.createElement("span");
  legend.className = "pulse-commit-legend";
  legend.setAttribute("aria-hidden", "true");
  for (const item of [
    { key: "add", label: "Added" },
    { key: "del", label: "Removed" },
    { key: "merge", label: "Merge" },
  ]) {
    const entry = doc.createElement("span");
    entry.className = "pulse-commit-legend-item";
    const swatch = doc.createElement("span");
    swatch.className = `pulse-commit-swatch pulse-commit-swatch-${item.key}`;
    entry.append(swatch, doc.createTextNode(item.label));
    legend.append(entry);
  }
  header.append(caption, legend);

  const chartEl = doc.createElement("div");
  const baseChartCls = compact
    ? "pulse-commit-bars pulse-commit-bars--compact"
    : "pulse-commit-bars";
  chartEl.className = options.chartClassName
    ? `${options.chartClassName} ${baseChartCls}`
    : baseChartCls;
  chartEl.setAttribute("role", "group");
  chartEl.setAttribute(
    "aria-label",
    model.caption
      ? `${model.caption}. Select a commit bar to inspect it.`
      : "Per-commit stacked additions, deletions, and merges.",
  );
  if (typeof options.onBackgroundClick === "function") {
    const onBg = options.onBackgroundClick;
    chartEl.addEventListener("click", (event) => {
      const mouse = /** @type {MouseEvent} */ (event);
      if (!isPlainPrimaryClick(mouse)) {
        return;
      }
      const target = /** @type {Element | null} */ (mouse.target);
      if (
        target &&
        typeof target.closest === "function" &&
        target.closest(".pulse-commit-bar-slot")
      ) {
        return;
      }
      mouse.preventDefault();
      onBg();
    });
  }
  paintStackedCommitBars(doc, chartEl, model, { mb: options.mb });

  wrap.append(header, chartEl);

  // Full mode (`Activity`) renders hierarchical `Commits -> PR #N -> Stack #S` brackets below
  // the bars; compact mode (`Overview`) keeps exact sparkline box height for zero README CLS.
  if (!compact && model.hasPrGroups) {
    wrap.append(renderBracketTrack(doc, "pr", model.prBrackets, model.commits.length, options.mb));
  }
  if (!compact && model.hasStackGroups) {
    wrap.append(
      renderBracketTrack(doc, "stack", model.stackBrackets, model.commits.length, options.mb),
    );
  }

  const axis = renderTimelineAxis(doc, model.ticks, {
    className: options.axisClassName,
  });
  wrap.append(axis);
  return wrap;
}
