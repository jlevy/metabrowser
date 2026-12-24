// Shared on-demand timeline chart helpers and DOM builders for Repository Pulse surfaces
// (`Overview` cadence sparkline, `Activity` commit cadence & weekday charts, and
// `Contributors` aggregate timeline + aligned per-row sparklines).
//
// Strictly on-demand inside `builtin_plugins/folder/` (zero startup script bytes).
// Pure helpers (`describeBucketUnit`, `pickAxisTicks`, `buildResponsiveAxisTicks`,
// `normalizeHourlyBuckets`, `formatBucketSpan`, `formatBucketTooltip`) are DOM-free so
// browserless Node sessions can assert exact captions, tick densities, and UTC labels.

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
