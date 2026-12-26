// Pure DOM-free model for the `Pulse` (`L`) root folder view (Bands 1–3: Pulse Summary,
// Standalone Releases, and Two-Column Branches and Tags) plus shared pure helpers reused
// by `activity-model.js`.

import { noticeOffer } from "./github-notice.js";
import {
  deduplicateContributorTotals,
  normalizeActorWithLookup,
  parseGitHubIdentityLookup,
} from "./pulse-digest-rows.js";
import {
  buildResponsiveAxisTicks,
  describeBucketUnit,
  describeCommitBarsChart,
  describeWeekdayCaption,
  formatBucketTooltip,
  formatBucketSpan as formatTimelineBucketSpan,
  inferBucketStep,
  normalizeBucketUnit,
  normalizeHourlyBuckets,
} from "./pulse-timeline-chart.js";

export const PULSE_WINDOWS = Object.freeze([
  Object.freeze({ id: "24h", label: "24h" }),
  Object.freeze({ id: "7d", label: "7d" }),
  Object.freeze({ id: "30d", label: "30d" }),
  Object.freeze({ id: "90d", label: "90d" }),
  Object.freeze({ id: "1y", label: "1y" }),
  Object.freeze({ id: "all", label: "All" }),
]);

export const PULSE_DEFAULT_WINDOW = "30d";
// Net default-branch churn is bounded to windows <= 90d so `git diff --shortstat` stays fast.
export const PULSE_CHURN_WINDOWS = new Set(["24h", "7d", "30d", "90d"]);
// Matches `REPO_ACTIVITY_BRANCHES_MAX` in `src/metabrowser/settings.py`.
export const PULSE_MAX_BRANCHES_QUERY = 20;
// Matches `_MAX_BRANCH_LEN` in `src/metabrowser/builtin_plugins/github/activity.py`.
export const PULSE_MAX_BRANCH_NAME_CHARS = 256;
// Concise inline preview cap for Band 2 Releases before expanding with "Show all" / "Load more".
export const PULSE_RELEASES_PREVIEW_LIMIT = 5;
// Initial visible items per column in Band 3 Branches | Tags before expanding inline.
export const PULSE_REFS_COLUMN_INITIAL_LIMIT = 15;

export const WEEKDAY_LABELS = Object.freeze(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]);

export const UTC_MONTHS = Object.freeze([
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

/** @returns {Pick<MetabrowserPublicSdk, "isKnownRefreshFailure" | "refreshOutcomePolicy" | "rateLimitText" | "refreshFailureText" | "refreshHoldText" | "refreshWork">} */
export function refreshOutcomeSdk() {
  const sdk = globalThis.window?.metabrowser;
  if (!sdk || typeof sdk.refreshOutcomePolicy !== "function") {
    throw new Error("window.metabrowser refresh-outcome helpers are not loaded");
  }
  return sdk;
}

/**
 * @typedef {"24h" | "7d" | "30d" | "90d" | "1y" | "all"} PulseWindow
 * @typedef {"default" | "all"} PulseScope
 *
 * @typedef {Readonly<{
 *   matched: boolean,
 *   section: "releases" | "refs" | null,
 * }>} ParsedPulseFragment
 *
 * @typedef {import("./github-notice.js").GitHubNotice} GitHubActivityNotice
 *
 * @typedef {Readonly<{
 *   start: string,
 *   end: string,
 *   commits: number,
 *   authors: number,
 *   heightPct: number,
 *   label: string,
 *   tooltip: string,
 * }>} PulseCadenceBucket
 *
 * @typedef {Readonly<{
 *   index: number,
 *   label: string,
 *   commits: number,
 *   heightPct: number,
 *   tooltip: string,
 * }>} PulseWeekdayBar
 *
 * @typedef {Readonly<{
 *   id: string,
 *   tagName: string,
 *   title: string,
 *   publishedAt: string | null,
 *   publishedEpoch: number | null,
 *   isPrerelease: boolean,
 *   isDraft: boolean,
 *   isLatest: boolean,
 *   hasNotes: boolean,
 *   notesExcerpt: string | null,
 *   actor: Readonly<{name: string, login: string | null, avatarUrl: string | null}> | null,
 *   externalUrl: string | null,
 *   pinnableRef: string,
 *   isCurrentTag: boolean,
 *   oid: string | null,
 *   commitHref: string | null,
 * }>} PulseReleaseItem
 *
 * @typedef {Readonly<{
 *   number: number,
 *   title: string,
 *   state: "open" | "draft" | "merged" | "closed",
 *   href: string,
 * }>} PulseBranchPullChip
 *
 * @typedef {Readonly<{
 *   name: string,
 *   ref: string,
 *   chip: "local" | "remote",
 *   oid: string,
 *   shortOid: string,
 *   commitHref: string,
 *   updatedAt: string | null,
 *   updatedEpoch: number | null,
 *   isDefault: boolean,
 *   checkedOut: boolean,
 *   current: boolean,
 *   pulls: readonly PulseBranchPullChip[],
 *   pullsTotal: number,
 * }>} PulseBranchItem
 *
 * @typedef {Readonly<{
 *   name: string,
 *   ref: string,
 *   oid: string | null,
 *   shortOid: string | null,
 *   commitHref: string | null,
 *   updatedAt: string | null,
 *   updatedEpoch: number | null,
 *   current: boolean,
 * }>} PulseTagItem
 *
 * @typedef {Readonly<{
 *   window: PulseWindow,
 *   scope: PulseScope,
 *   cadenceMode?: "auto" | "commits" | "cadence",
 * }>} PulseUiState
 *
 * @typedef {Readonly<{
 *   status: "loading" | "ready" | "empty" | "not_repo" | "error",
 *   errorMessage: string | null,
 *   errorRetryable: boolean,
 *   isGithub: boolean,
 *   window: PulseWindow,
 *   scope: PulseScope,
 *   defaultBranch: string | null,
 *   shallow: boolean,
 *   shallowSince: string | null,
 *   truncated: boolean,
 *   freshness: Readonly<{
 *     updatedAt: string | null,
 *     updatedEpoch: number | null,
 *     refreshing: boolean,
 *   }>,
 *   githubNotice: GitHubActivityNotice,
 *   summary: Readonly<{
 *     commits: Readonly<{
 *       total: number,
 *       nonMerge: number,
 *       latestCommitHref: string | null,
 *     }>,
 *     contributors: Readonly<{
 *       active: number,
 *       total: number,
 *       href: string,
 *     }>,
 *     pulls: Readonly<{
 *       show: boolean,
 *       available: boolean,
 *       opened: number,
 *       merged: number,
 *       closed: number,
 *       openTotal: number | null,
 *       openReady: number,
 *       openFailing: number,
 *       limited: boolean,
 *       href: string,
 *       bars: Readonly<{openedPct: number, mergedPct: number, closedPct: number, total: number}>,
 *     }>,
 *     issues: Readonly<{
 *       show: boolean,
 *       openTotal: number | null,
 *       opened: number,
 *       closed: number,
 *       limited: boolean,
 *       bounded: boolean,
 *       coversSince: string | null,
 *       coversSinceLabel: string | null,
 *       href: string | null,
 *       bars: Readonly<{openedPct: number, closedPct: number, total: number}>,
 *     }>,
 *     refs: Readonly<{
 *       branchesCount: number,
 *       tagsCount: number,
 *       releasesCount: number | null,
 *     }>,
 *     churn: Readonly<{
 *       requested: boolean,
 *       state: string,
 *       files: number | null,
 *       additions: number | null,
 *       deletions: number | null,
 *       exact: boolean,
 *       reason: string | null,
 *       note: string | null,
 *     }>,
 *     cadence: Readonly<{
 *       unit: import("./pulse-timeline-chart.js").TimelineBucketUnit,
 *       bucketStep: number,
 *       caption: string,
 *       maxCommits: number,
 *       totalCommits: number,
 *       startLabel: string | null,
 *       endLabel: string | null,
 *       buckets: readonly PulseCadenceBucket[],
 *       ticks: import("./pulse-timeline-chart.js").ResponsiveTimelineTickSet,
 *     }>,
 *     commitBars: import("./pulse-timeline-chart.js").CommitBarsChartModel,
 *     cadenceMode: "commits" | "cadence",
 *     weekdays: Readonly<{
 *       ready: boolean,
 *       pending: boolean,
 *       caption: string,
 *       maxCommits: number,
 *       totalCommits: number,
 *       days: readonly PulseWeekdayBar[],
 *     }>,
 *   }>,
 *   releases: Readonly<{
 *     backing: "releases" | "repo_metadata" | "none",
 *     total: number,
 *     totalCount: number | null,
 *     cachedCount: number,
 *     complete: boolean,
 *     truncated: boolean,
 *     refreshing: boolean,
 *     hasMore: boolean,
 *     nextAfter: string | null,
 *     items: readonly PulseReleaseItem[],
 *   }>,
 *   branches: Readonly<{
 *     total: number,
 *     items: readonly PulseBranchItem[],
 *   }>,
 *   tags: Readonly<{
 *     total: number,
 *     items: readonly PulseTagItem[],
 *   }>,
 * }>} PulseViewDescription
 */

/** @param {number} value @returns {string} */
export function fallbackFormatInteger(value) {
  const n = Math.trunc(Number.isFinite(value) ? value : 0);
  return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

/** @param {string} value @returns {string} */
export function fallbackShortCommit(value) {
  return value.length > 7 ? value.slice(0, 7) : value;
}

/** @param {unknown} raw @returns {string | null} */
export function safeHttpUrl(raw) {
  if (typeof raw !== "string") {
    return null;
  }
  const trimmed = raw.trim();
  if (!trimmed || /\p{Cc}/u.test(trimmed)) {
    return null;
  }
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      return null;
    }
    return parsed.href;
  } catch {
    return null;
  }
}

/** @param {unknown} raw @returns {string | null} */
export function safeHttpsUrl(raw) {
  const valid = safeHttpUrl(raw);
  return valid?.startsWith("https://") ? valid : null;
}

/** @param {unknown} raw @returns {string | null} */
export function safeRelativeHref(raw) {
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

/** @param {unknown} raw @returns {number | null} */
export function parseUtcEpochSeconds(raw) {
  if (typeof raw !== "string" || !raw.trim()) {
    return null;
  }
  const ms = Date.parse(raw);
  return Number.isFinite(ms) ? Math.floor(ms / 1000) : null;
}

/**
 * Parse a `SourceRef` `committed_at` timestamp, which `/api/source/refs` emits as numeric UTC
 * epoch seconds (`float | None`) and older fixtures may supply as an ISO-8601 string.
 *
 * @param {unknown} raw
 * @returns {{iso: string | null, epoch: number | null}}
 */
function parseRefTimestamp(raw) {
  if (typeof raw === "number" && Number.isFinite(raw)) {
    const epoch = Math.floor(raw);
    const date = new Date(epoch * 1000);
    if (!Number.isFinite(date.getTime())) {
      return { iso: null, epoch: null };
    }
    return { iso: date.toISOString().replace(/\.\d{3}Z$/, "Z"), epoch };
  }
  if (typeof raw === "string" && raw.trim()) {
    const trimmed = raw.trim();
    return { iso: trimmed, epoch: parseUtcEpochSeconds(trimmed) };
  }
  return { iso: null, epoch: null };
}

/** @param {number} epochSeconds @returns {string} */
export function formatUtcDay(epochSeconds) {
  const date = new Date(epochSeconds * 1000);
  return `${UTC_MONTHS[date.getUTCMonth()]} ${date.getUTCDate()}, ${date.getUTCFullYear()}`;
}

/**
 * @param {number} startEpoch
 * @param {number} endEpoch
 * @param {import("./pulse-timeline-chart.js").TimelineBucketUnit} [unit]
 * @param {number} [bucketStep]
 * @returns {string}
 */
export function formatBucketSpan(startEpoch, endEpoch, unit = "day", bucketStep = 1) {
  return formatTimelineBucketSpan(startEpoch, endEpoch, unit, bucketStep);
}

/**
 * Validate whether *value* is a supported Pulse / Activity window token.
 *
 * @param {unknown} value
 * @returns {value is PulseWindow}
 */
export function isPulseWindow(value) {
  return (
    value === "24h" ||
    value === "7d" ||
    value === "30d" ||
    value === "90d" ||
    value === "1y" ||
    value === "all"
  );
}

/**
 * Parse `#pulse`, `#pulse-releases`, `#pulse-refs`, `#pulse&section=...`, or `#pulse?section=...`.
 *
 * @param {string | null | undefined} fragment
 * @returns {ParsedPulseFragment}
 */
export function parsePulseFragment(fragment) {
  if (typeof fragment !== "string" || !fragment) {
    return Object.freeze({ matched: false, section: null });
  }
  let raw = fragment.startsWith("#") ? fragment.slice(1) : fragment;
  if (/^pulse%2[6f]|^pulse%3f/i.test(raw)) {
    try {
      raw = decodeURIComponent(raw);
    } catch {
      // Keep raw string when percent-encoding is malformed.
    }
  }
  if (raw === "pulse") {
    return Object.freeze({ matched: true, section: null });
  }
  if (raw === "pulse-releases") {
    return Object.freeze({ matched: true, section: "releases" });
  }
  if (raw === "pulse-refs") {
    return Object.freeze({ matched: true, section: "refs" });
  }
  if (/^pulse[?&]/.test(raw)) {
    const params = new URLSearchParams(raw.slice("pulse".length + 1));
    const rawSection = params.get("section");
    const section = rawSection === "releases" || rawSection === "refs" ? rawSection : null;
    return Object.freeze({ matched: true, section });
  }
  return Object.freeze({ matched: false, section: null });
}

/**
 * Format a canonical Pulse URL fragment for `mb.navigation.open`.
 *
 * @param {{section?: "releases" | "refs" | null}} [options]
 * @returns {string}
 */
export function formatPulseFragment(options = {}) {
  if (options.section === "releases") {
    return "pulse-releases";
  }
  if (options.section === "refs") {
    return "pulse-refs";
  }
  return "pulse";
}

/**
 * Shared GitHub activity notice derivation from `window.metabrowser.REFRESH_OUTCOME_POLICIES`.
 * Never reads `last_refresh.message` into reader UI; cache-compatibility failures surface even
 * when stale data is present so they cannot go silent.
 *
 * @param {Record<string, unknown> | null} ghAct
 * @param {{
 *   isGithub: boolean,
 *   pinStale: boolean,
 *   ghError?: unknown,
 *   fallbackText?: string,
 *   nowMs?: number,
 * }} options `nowMs` is the clock a held attempt's time is said on.
 * @returns {GitHubActivityNotice}
 */
export function describeGitHubActivityNotice(ghAct, options) {
  const fallback =
    options.fallbackText ?? "Could not load GitHub activity; showing local Git data.";
  const ghReason = typeof ghAct?.reason === "string" ? ghAct.reason : "";
  const ghLast =
    ghAct?.last_refresh && typeof ghAct.last_refresh === "object"
      ? /** @type {Record<string, unknown>} */ (ghAct.last_refresh)
      : null;
  const ghOutcome = typeof ghLast?.outcome === "string" ? ghLast.outcome : "";
  const ghHasData = ghAct?.state === "current" || ghAct?.state === "stale";
  let showNotice = false;
  /** @type {"warning" | "error" | null} */
  let noticeSeverity = null;
  /** @type {string | null} */
  let noticeMessage = null;
  let offer = noticeOffer(null);

  if (options.isGithub && !options.pinStale) {
    const sdk = refreshOutcomeSdk();
    const lastPolicy =
      ghAct && ghAct.refreshing !== true ? sdk.refreshOutcomePolicy(ghOutcome) : null;
    const reasonPolicy =
      ghAct && ghAct.refreshing !== true ? sdk.refreshOutcomePolicy(ghReason) : null;
    const failureKind = lastPolicy !== null ? ghOutcome : reasonPolicy !== null ? ghReason : "";
    const policy = lastPolicy ?? reasonPolicy;
    const isCacheFailure =
      failureKind === "newer_cache" ||
      failureKind === "unknown_cache" ||
      failureKind === "cache_unwritable";
    const resetAt = typeof ghLast?.reset_at === "string" ? ghLast.reset_at : null;
    if (policy?.noticeVisible && (!ghHasData || isCacheFailure)) {
      showNotice = true;
      noticeSeverity = policy.severity;
      noticeMessage =
        failureKind === "rate_limited"
          ? sdk.rateLimitText(resetAt, options.nowMs)
          : sdk.refreshFailureText(failureKind, {}, fallback);
      offer = noticeOffer(policy.action);
    } else if (!ghHasData && options.ghError) {
      const errObj =
        typeof options.ghError === "object" && options.ghError !== null
          ? /** @type {{status?: unknown, code?: unknown}} */ (options.ghError)
          : null;
      const errStatus = errObj && "status" in errObj ? Number(errObj.status) : 0;
      if (errStatus === 429 || errObj?.code === "too_many") {
        showNotice = true;
        noticeSeverity = "warning";
        noticeMessage = sdk.rateLimitText(null);
        offer = noticeOffer("retry");
      } else if (errStatus !== 409) {
        showNotice = true;
        noticeSeverity = "error";
        noticeMessage = fallback;
        offer = noticeOffer("retry");
      }
    }
    // With nothing to show and nothing failed, an ask the server would refuse says why;
    // a reader's own Retry asks past every hold but a rate limit.
    const hold = sdk.refreshWork(null, ghAct).hold;
    if (!showNotice && !ghHasData && hold !== null) {
      showNotice = true;
      noticeSeverity = "warning";
      noticeMessage = sdk.refreshHoldText(hold, options.nowMs);
      offer = noticeOffer("retry");
    }
  }
  return Object.freeze({
    show: showNotice,
    severity: noticeSeverity,
    message: noticeMessage,
    ...offer,
  });
}

/**
 * Normalize branch names from `git-pulse` `active_branches` for repeatable
 * `GET /api/plugin/github/activity?branch=...` query parameters. Preserves valid comma-containing
 * Git branch names (such as `release/1,2`) while dropping control characters and oversized names.
 *
 * @param {unknown} pulseSnapshot
 * @returns {readonly string[]}
 */
export function extractActiveBranchNames(pulseSnapshot) {
  if (!pulseSnapshot || typeof pulseSnapshot !== "object") {
    return Object.freeze([]);
  }
  const rec = /** @type {Record<string, unknown>} */ (pulseSnapshot);
  const rawBranches = Array.isArray(rec.active_branches) ? rec.active_branches : [];
  /** @type {string[]} */
  const out = [];
  /** @type {Set<string>} */
  const seen = new Set();
  for (const item of rawBranches) {
    if (!item || typeof item !== "object") {
      continue;
    }
    const name = /** @type {Record<string, unknown>} */ (item).name;
    if (typeof name !== "string") {
      continue;
    }
    const clean = name.trim();
    if (
      !clean ||
      clean.length > PULSE_MAX_BRANCH_NAME_CHARS ||
      /\p{Cc}/u.test(clean) ||
      seen.has(clean)
    ) {
      continue;
    }
    seen.add(clean);
    out.push(clean);
    if (out.length >= PULSE_MAX_BRANCHES_QUERY) {
      break;
    }
  }
  return Object.freeze(out);
}

/** @param {unknown} raw @returns {"open" | "draft" | "merged" | "closed"} */
function normalizePullState(raw) {
  if (raw === "draft" || raw === "merged" || raw === "closed") {
    return raw;
  }
  return "open";
}

/** @param {unknown} raw @returns {readonly PulseBranchPullChip[]} */
function parseBranchPullChips(raw) {
  if (!Array.isArray(raw)) {
    return Object.freeze([]);
  }
  /** @type {PulseBranchPullChip[]} */
  const out = [];
  /** @type {Set<number>} */
  const seen = new Set();
  for (const item of raw) {
    if (!item || typeof item !== "object") {
      continue;
    }
    const rec = /** @type {Record<string, unknown>} */ (item);
    const num = Number(rec.number);
    if (!Number.isInteger(num) || num < 1 || seen.has(num)) {
      continue;
    }
    seen.add(num);
    const title = typeof rec.title === "string" && rec.title.trim() ? rec.title.trim() : `#${num}`;
    const state = normalizePullState(typeof rec.state === "string" ? rec.state.trim() : "open");
    out.push(
      Object.freeze({
        number: num,
        title,
        state,
        href: `/pull/${num}`,
      }),
    );
  }
  return Object.freeze(out);
}

/**
 * Pure model describing all three bands of the `Pulse` (`L`) folder view:
 * Band 1 (Pulse Summary), Band 2 (Standalone Releases), and Band 3 (Two-Column Branches and Tags).
 *
 * @param {unknown} pulseSnapshot
 * @param {unknown} ghActivitySnapshot
 * @param {unknown} metaSnapshot
 * @param {{branches?: readonly unknown[], tags?: readonly unknown[]} | null | undefined} refsSnapshot
 * @param {PulseUiState} uiState
 * @param {{
 *   isGithub?: boolean,
 *   isMirror?: boolean,
 *   releasesSnapshot?: unknown,
 *   commitBarsSnapshot?: unknown,
 *   githubContributorsSnapshot?: unknown,
 *   repoContext?: Window["METABROWSER_REPOSITORY_CONTEXT"],
 *   formatInteger?: (n: number) => string,
 *   shortCommit?: (oid: string) => string,
 *   pulseError?: unknown,
 *   ghError?: unknown,
 *   pinStale?: boolean,
 *   nowMs?: number,
 * }} [options]
 * @returns {PulseViewDescription}
 */
export function describePulseView(
  pulseSnapshot,
  ghActivitySnapshot,
  metaSnapshot,
  refsSnapshot,
  uiState,
  options = {},
) {
  const fmt = options.formatInteger ?? fallbackFormatInteger;
  const fmtCommit = options.shortCommit ?? fallbackShortCommit;
  const isGithub = options.isGithub === true;
  const isMirror = options.isMirror === true;
  const pinStale = options.pinStale === true;
  const repoContext = options.repoContext ?? null;

  const pulse =
    pulseSnapshot && typeof pulseSnapshot === "object"
      ? /** @type {Record<string, unknown>} */ (pulseSnapshot)
      : null;
  const ghAct =
    ghActivitySnapshot && typeof ghActivitySnapshot === "object"
      ? /** @type {Record<string, unknown>} */ (ghActivitySnapshot)
      : null;
  const meta =
    metaSnapshot && typeof metaSnapshot === "object"
      ? /** @type {Record<string, unknown>} */ (metaSnapshot)
      : null;
  const releasesEnv =
    options.releasesSnapshot && typeof options.releasesSnapshot === "object"
      ? /** @type {Record<string, unknown>} */ (options.releasesSnapshot)
      : null;
  const ghLookup = parseGitHubIdentityLookup(options.githubContributorsSnapshot);

  /** @type {Record<string, unknown> | null} */
  let standing = null;
  /** @type {string | null} */
  let repoUrl = null;
  if (meta) {
    if (meta.standing && typeof meta.standing === "object") {
      standing = /** @type {Record<string, unknown>} */ (meta.standing);
      repoUrl = safeHttpUrl(meta.url);
    } else if (meta.repository && typeof meta.repository === "object") {
      const repoObj = /** @type {Record<string, unknown>} */ (meta.repository);
      if (repoObj.standing && typeof repoObj.standing === "object") {
        standing = /** @type {Record<string, unknown>} */ (repoObj.standing);
      }
      repoUrl = safeHttpUrl(repoObj.url ?? meta.source);
    } else {
      repoUrl = safeHttpUrl(meta.source);
    }
  }
  if (!repoUrl && typeof ghAct?.source === "string") {
    repoUrl = safeHttpUrl(ghAct.source);
  }
  if (
    !repoUrl &&
    repoContext &&
    typeof repoContext.owner === "string" &&
    typeof repoContext.name === "string"
  ) {
    const host =
      typeof repoContext.host === "string" && repoContext.host ? repoContext.host : "github.com";
    repoUrl = safeHttpUrl(`https://${host}/${repoContext.owner}/${repoContext.name}`);
  }

  const latestCommitObj =
    pulse?.latest_commit && typeof pulse.latest_commit === "object"
      ? /** @type {Record<string, unknown>} */ (pulse.latest_commit)
      : null;
  const ghFetchedAt = typeof ghAct?.fetched_at === "string" ? ghAct.fetched_at : null;
  const updatedAt =
    ghFetchedAt ??
    (typeof latestCommitObj?.updated_at === "string" ? latestCommitObj.updated_at : null);
  const freshness = Object.freeze({
    updatedAt,
    updatedEpoch: parseUtcEpochSeconds(updatedAt),
    refreshing: ghAct?.refreshing === true,
  });

  const githubNotice = describeGitHubActivityNotice(ghAct, {
    isGithub,
    pinStale,
    ghError: options.ghError,
    fallbackText: "Could not load GitHub pulse data; showing local Git metrics.",
    nowMs: options.nowMs,
  });

  const defaultBranch =
    typeof pulse?.default_branch === "string" && pulse.default_branch.trim()
      ? pulse.default_branch.trim()
      : typeof pulse?.served_ref === "string" && pulse.served_ref.trim()
        ? pulse.served_ref.trim()
        : null;
  const shallow = pulse?.shallow === true;
  const rawShallowSince =
    typeof pulse?.shallow_since === "string" ? pulse.shallow_since.trim() : "";
  const shallowSince = rawShallowSince ? rawShallowSince.slice(0, 10) : null;
  const progress =
    pulse?.progress && typeof pulse.progress === "object"
      ? /** @type {Record<string, unknown>} */ (pulse.progress)
      : null;
  const progressState = typeof progress?.state === "string" ? progress.state : "";
  const truncated = progress?.truncated === true;

  const emptySummary = Object.freeze({
    commits: Object.freeze({ total: 0, nonMerge: 0, latestCommitHref: null }),
    contributors: Object.freeze({ active: 0, total: 0, href: "/view/#contributors" }),
    pulls: Object.freeze({
      show: false,
      available: false,
      opened: 0,
      merged: 0,
      closed: 0,
      openTotal: null,
      openReady: 0,
      openFailing: 0,
      limited: false,
      href: "/pulls",
      bars: Object.freeze({ openedPct: 0, mergedPct: 0, closedPct: 0, total: 0 }),
    }),
    issues: Object.freeze({
      show: false,
      openTotal: null,
      opened: 0,
      closed: 0,
      limited: false,
      bounded: true,
      coversSince: null,
      coversSinceLabel: null,
      href: null,
      bars: Object.freeze({ openedPct: 0, closedPct: 0, total: 0 }),
    }),
    refs: Object.freeze({ branchesCount: 0, tagsCount: 0, releasesCount: null }),
    churn: Object.freeze({
      requested: PULSE_CHURN_WINDOWS.has(uiState.window),
      state: "skipped",
      files: null,
      additions: null,
      deletions: null,
      exact: false,
      reason: null,
      note: null,
    }),
    cadence: Object.freeze({
      unit: /** @type {import("./pulse-timeline-chart.js").TimelineBucketUnit} */ (
        uiState.window === "24h"
          ? "hour"
          : uiState.window === "1y" || uiState.window === "all"
            ? "week"
            : "day"
      ),
      bucketStep: 1,
      caption: describeBucketUnit(
        uiState.window === "24h"
          ? "hour"
          : uiState.window === "1y" || uiState.window === "all"
            ? "week"
            : "day",
        1,
        uiState.window,
      ),
      maxCommits: 0,
      totalCommits: 0,
      startLabel: null,
      endLabel: null,
      buckets: Object.freeze([]),
      ticks: buildResponsiveAxisTicks([]),
    }),
    commitBars: describeCommitBarsChart(null, null, { windowKey: uiState.window }),
    cadenceMode: /** @type {"commits" | "cadence"} */ ("cadence"),
    weekdays: Object.freeze({
      ready: false,
      pending: true,
      caption: describeWeekdayCaption(uiState.window),
      maxCommits: 0,
      totalCommits: 0,
      days: Object.freeze([]),
    }),
  });
  const emptyReleases = Object.freeze({
    backing: /** @type {const} */ ("none"),
    total: 0,
    totalCount: null,
    cachedCount: 0,
    complete: true,
    truncated: false,
    refreshing: false,
    hasMore: false,
    nextAfter: null,
    items: Object.freeze([]),
  });
  const emptyBranches = Object.freeze({ total: 0, items: Object.freeze([]) });
  const emptyTags = Object.freeze({ total: 0, items: Object.freeze([]) });

  if (pulse && pulse.is_repo === false) {
    return Object.freeze({
      status: "not_repo",
      errorMessage: null,
      errorRetryable: false,
      isGithub,
      window: uiState.window,
      scope: uiState.scope,
      defaultBranch: null,
      shallow: false,
      shallowSince: null,
      truncated: false,
      freshness,
      githubNotice,
      summary: emptySummary,
      releases: emptyReleases,
      branches: emptyBranches,
      tags: emptyTags,
    });
  }

  if ((!pulse || progressState === "indexing") && pinStale) {
    return Object.freeze({
      status: "error",
      errorMessage: "Another revision is now served. Reload the page to view repository pulse.",
      errorRetryable: false,
      isGithub,
      window: uiState.window,
      scope: uiState.scope,
      defaultBranch,
      shallow,
      shallowSince,
      truncated,
      freshness,
      githubNotice,
      summary: emptySummary,
      releases: emptyReleases,
      branches: emptyBranches,
      tags: emptyTags,
    });
  }

  if ((!pulse || progressState === "indexing") && options.pulseError) {
    return Object.freeze({
      status: "error",
      errorMessage: "Could not load repository pulse.",
      errorRetryable: true,
      isGithub,
      window: uiState.window,
      scope: uiState.scope,
      defaultBranch,
      shallow,
      shallowSince,
      truncated,
      freshness,
      githubNotice,
      summary: emptySummary,
      releases: emptyReleases,
      branches: emptyBranches,
      tags: emptyTags,
    });
  }

  if (!pulse) {
    return Object.freeze({
      status: "loading",
      errorMessage: null,
      errorRetryable: false,
      isGithub,
      window: uiState.window,
      scope: uiState.scope,
      defaultBranch,
      shallow,
      shallowSince,
      truncated,
      freshness,
      githubNotice,
      summary: emptySummary,
      releases: emptyReleases,
      branches: emptyBranches,
      tags: emptyTags,
    });
  }

  if (progressState === "failed") {
    return Object.freeze({
      status: "error",
      errorMessage: "Could not compute repository pulse.",
      errorRetryable: true,
      isGithub,
      window: uiState.window,
      scope: uiState.scope,
      defaultBranch,
      shallow,
      shallowSince,
      truncated,
      freshness,
      githubNotice,
      summary: emptySummary,
      releases: emptyReleases,
      branches: emptyBranches,
      tags: emptyTags,
    });
  }

  const isIndexing = progressState === "indexing";

  // ── Band 1: Pulse Summary ──────────────────────────────────────────────
  const totals =
    pulse.totals && typeof pulse.totals === "object"
      ? /** @type {Record<string, unknown>} */ (pulse.totals)
      : {};
  const commitsWindow =
    typeof totals.commits_window === "number" && Number.isFinite(totals.commits_window)
      ? Math.max(0, Math.trunc(totals.commits_window))
      : 0;
  const nonMergeWindow =
    typeof totals.non_merge_window === "number" && Number.isFinite(totals.non_merge_window)
      ? Math.max(0, Math.trunc(totals.non_merge_window))
      : commitsWindow;
  const commitsDefault =
    typeof totals.commits_default === "number" && Number.isFinite(totals.commits_default)
      ? Math.max(0, Math.trunc(totals.commits_default))
      : 0;
  const commitsAll =
    typeof totals.commits_all === "number" && Number.isFinite(totals.commits_all)
      ? Math.max(0, Math.trunc(totals.commits_all))
      : commitsDefault;
  const contributorsWindowRaw =
    typeof totals.contributors_window === "number" && Number.isFinite(totals.contributors_window)
      ? Math.max(0, Math.trunc(totals.contributors_window))
      : 0;
  const contributorsTotalRaw =
    typeof totals.contributors_total === "number" && Number.isFinite(totals.contributors_total)
      ? Math.max(0, Math.trunc(totals.contributors_total))
      : 0;
  const dedupedContributors = deduplicateContributorTotals(
    { active: contributorsWindowRaw, total: contributorsTotalRaw },
    Array.isArray(pulse.top_contributors) ? pulse.top_contributors : null,
    options.githubContributorsSnapshot,
  );
  const contributorsWindow = dedupedContributors.active;
  const contributorsTotal = dedupedContributors.total;
  const branchesCount =
    typeof totals.branches === "number" && Number.isFinite(totals.branches)
      ? Math.max(0, Math.trunc(totals.branches))
      : 0;
  const tagsCount =
    typeof totals.tags === "number" && Number.isFinite(totals.tags)
      ? Math.max(0, Math.trunc(totals.tags))
      : 0;

  const latestCommitHref =
    typeof latestCommitObj?.href === "string"
      ? safeRelativeHref(latestCommitObj.href)
      : typeof latestCommitObj?.id === "string" && latestCommitObj.id
        ? `/commit/${encodeURIComponent(latestCommitObj.id)}`
        : null;

  // PR velocity
  const rawPullVel =
    ghAct?.pull_velocity && typeof ghAct.pull_velocity === "object"
      ? /** @type {Record<string, unknown>} */ (ghAct.pull_velocity)
      : null;
  const pullAvailable = rawPullVel?.available === true;
  const prOpened = pullAvailable ? Math.max(0, Math.trunc(Number(rawPullVel.opened) || 0)) : 0;
  const prMerged = pullAvailable ? Math.max(0, Math.trunc(Number(rawPullVel.merged) || 0)) : 0;
  const prClosed = pullAvailable ? Math.max(0, Math.trunc(Number(rawPullVel.closed) || 0)) : 0;
  const standingOpenPulls =
    typeof standing?.open_pull_requests === "number" && Number.isFinite(standing.open_pull_requests)
      ? Math.max(0, Math.trunc(standing.open_pull_requests))
      : null;
  const prOpenTotal = pullAvailable
    ? Math.max(0, Math.trunc(Number(rawPullVel.open_total) || 0))
    : standingOpenPulls;
  const prOpenReady = pullAvailable
    ? Math.max(0, Math.trunc(Number(rawPullVel.open_ready) || 0))
    : 0;
  const prOpenFailing = pullAvailable
    ? Math.max(0, Math.trunc(Number(rawPullVel.open_failing) || 0))
    : 0;
  const prBarTotal = prOpened + prMerged + prClosed;
  const prBars = Object.freeze({
    openedPct: prBarTotal > 0 ? Math.round((prOpened / prBarTotal) * 100) : 0,
    mergedPct: prBarTotal > 0 ? Math.round((prMerged / prBarTotal) * 100) : 0,
    closedPct: prBarTotal > 0 ? Math.round((prClosed / prBarTotal) * 100) : 0,
    total: prBarTotal,
  });

  // Issue velocity
  const rawIssueVel =
    ghAct?.issue_velocity && typeof ghAct.issue_velocity === "object"
      ? /** @type {Record<string, unknown>} */ (ghAct.issue_velocity)
      : null;
  const issuesEnabled =
    standing?.has_issues_enabled !== false && rawIssueVel?.has_issues_enabled !== false;
  const standingOpenIssues =
    typeof standing?.open_issues === "number" && Number.isFinite(standing.open_issues)
      ? Math.max(0, Math.trunc(standing.open_issues))
      : null;
  const issueOpenTotal =
    typeof rawIssueVel?.open_total === "number" && Number.isFinite(rawIssueVel.open_total)
      ? Math.max(0, Math.trunc(rawIssueVel.open_total))
      : standingOpenIssues;
  const issuesOpened = Math.max(0, Math.trunc(Number(rawIssueVel?.opened) || 0));
  const issuesClosed = Math.max(0, Math.trunc(Number(rawIssueVel?.closed) || 0));
  const issueCoversSince =
    typeof rawIssueVel?.covers_since === "string" && rawIssueVel.covers_since
      ? rawIssueVel.covers_since
      : null;
  const issueCoversEpoch = parseUtcEpochSeconds(issueCoversSince);
  const issueBarTotal = issuesOpened + issuesClosed;
  const issueBars = Object.freeze({
    openedPct: issueBarTotal > 0 ? Math.round((issuesOpened / issueBarTotal) * 100) : 0,
    closedPct: issueBarTotal > 0 ? Math.round((issuesClosed / issueBarTotal) * 100) : 0,
    total: issueBarTotal,
  });

  // Net default-branch churn (windows <= 90d).
  const churnRequested = PULSE_CHURN_WINDOWS.has(uiState.window);
  const rawChurn =
    pulse.churn && typeof pulse.churn === "object"
      ? /** @type {Record<string, unknown>} */ (pulse.churn)
      : null;
  const churnState = typeof rawChurn?.state === "string" ? rawChurn.state : "skipped";
  const churnReason = typeof rawChurn?.reason === "string" ? rawChurn.reason : null;
  let churnNote = null;
  if (churnRequested && churnState !== "ready") {
    if (churnReason === "too_many_commits") {
      churnNote = "Skipped for high commit volume";
    } else if (churnReason === "history_unavailable") {
      churnNote = "Unavailable in shallow history";
    } else if (churnReason === "indexing") {
      churnNote = "Indexing";
    } else if (churnReason && churnReason !== "not_requested") {
      churnNote = "Unavailable";
    }
  }
  const churn = Object.freeze({
    requested: churnRequested,
    state: churnState,
    files:
      churnState === "ready" && typeof rawChurn?.files === "number"
        ? Math.max(0, Math.trunc(rawChurn.files))
        : null,
    additions:
      churnState === "ready" && typeof rawChurn?.additions === "number"
        ? Math.max(0, Math.trunc(rawChurn.additions))
        : null,
    deletions:
      churnState === "ready" && typeof rawChurn?.deletions === "number"
        ? Math.max(0, Math.trunc(rawChurn.deletions))
        : null,
    exact: rawChurn?.exact === true,
    reason: churnReason,
    note: churnNote,
  });

  // Commit cadence histogram (`By period`)
  const rawCadence =
    pulse.cadence && typeof pulse.cadence === "object"
      ? /** @type {Record<string, unknown>} */ (pulse.cadence)
      : null;
  const fallbackUnit =
    uiState.window === "24h"
      ? "hour"
      : uiState.window === "1y" || uiState.window === "all"
        ? "week"
        : "day";
  const cadenceUnit = normalizeBucketUnit(rawCadence?.unit, fallbackUnit);
  const inputBuckets = Array.isArray(rawCadence?.buckets) ? rawCadence.buckets : [];
  const explicitBucketStep =
    typeof rawCadence?.bucket_step === "number" &&
    Number.isFinite(rawCadence.bucket_step) &&
    rawCadence.bucket_step >= 1
      ? Math.trunc(rawCadence.bucket_step)
      : null;
  const cadenceBucketStep = inferBucketStep(cadenceUnit, inputBuckets, explicitBucketStep);
  const rawBuckets =
    uiState.window === "24h" && cadenceUnit === "hour" && cadenceBucketStep === 1
      ? normalizeHourlyBuckets(inputBuckets)
      : inputBuckets;
  let maxCadenceCommits = 0;
  let totalCadenceCommits = 0;
  for (const raw of rawBuckets) {
    if (raw && typeof raw === "object") {
      const c = Math.max(
        0,
        Math.trunc(Number(/** @type {Record<string, unknown>} */ (raw).commits) || 0),
      );
      if (c > maxCadenceCommits) {
        maxCadenceCommits = c;
      }
      totalCadenceCommits += c;
    }
  }
  /** @type {PulseCadenceBucket[]} */
  const cadenceBuckets = [];
  for (const raw of rawBuckets) {
    if (!raw || typeof raw !== "object") {
      continue;
    }
    const rec = /** @type {Record<string, unknown>} */ (raw);
    const start = typeof rec.start === "string" ? rec.start : "";
    const end = typeof rec.end === "string" ? rec.end : "";
    const commits = Math.max(0, Math.trunc(Number(rec.commits) || 0));
    const authors = Math.max(0, Math.trunc(Number(rec.authors) || 0));
    const heightPct =
      commits === 0 || maxCadenceCommits === 0
        ? 0
        : Math.max(10, Math.round((commits / maxCadenceCommits) * 100));
    const startEpoch = parseUtcEpochSeconds(start);
    const endEpoch = parseUtcEpochSeconds(end);
    const { span: label, tooltip } = formatBucketTooltip(startEpoch, endEpoch, {
      unit: cadenceUnit,
      bucketStep: cadenceBucketStep,
      commits,
      authors,
      fallbackSpan: start || "Bucket",
      formatInteger: fmt,
    });
    cadenceBuckets.push(Object.freeze({ start, end, commits, authors, heightPct, label, tooltip }));
  }
  const frozenCadenceBuckets = Object.freeze(cadenceBuckets);
  const cadenceTicks = buildResponsiveAxisTicks(frozenCadenceBuckets, {
    bucket: cadenceUnit,
    bucketStep: cadenceBucketStep,
  });
  const cadence = Object.freeze({
    unit: cadenceUnit,
    bucketStep: cadenceBucketStep,
    caption: describeBucketUnit(
      cadenceUnit,
      cadenceBucketStep,
      uiState.window,
      frozenCadenceBuckets,
    ),
    maxCommits: maxCadenceCommits,
    totalCommits: totalCadenceCommits,
    startLabel: cadenceTicks.wide[0]?.label ?? null,
    endLabel:
      cadenceTicks.wide.length > 0 ? cadenceTicks.wide[cadenceTicks.wide.length - 1].label : null,
    buckets: frozenCadenceBuckets,
    ticks: cadenceTicks,
  });

  // Bounded per-commit stacked bars (`GET /api/git/pulse/commits`) + offline PR/stack overlay
  const commitBars = describeCommitBarsChart(
    options.commitBarsSnapshot ?? null,
    ghAct?.commit_groups ?? null,
    {
      windowKey: uiState.window,
      formatInteger: fmt,
      shortCommit: fmtCommit,
      githubContributorsSnapshot: options.githubContributorsSnapshot,
      allowPrLinks: isGithub,
    },
  );
  /** @type {"commits" | "cadence"} */
  const resolvedCadenceMode =
    commitBars.available && uiState.cadenceMode !== "cadence" ? "commits" : "cadence";

  // 7-bar Mon–Sun weekday chart (explicit pending while indexing or null).
  const rawWeekdays =
    Array.isArray(pulse.by_weekday) && pulse.by_weekday.length === 7 ? pulse.by_weekday : null;
  const weekdaysReady = !isIndexing && rawWeekdays !== null;
  let maxWeekday = 0;
  let totalWeekday = 0;
  /** @type {PulseWeekdayBar[]} */
  const weekdayBars = [];
  if (weekdaysReady && rawWeekdays) {
    const counts = rawWeekdays.map((v) => Math.max(0, Math.trunc(Number(v) || 0)));
    for (const c of counts) {
      if (c > maxWeekday) {
        maxWeekday = c;
      }
      totalWeekday += c;
    }
    for (let i = 0; i < 7; i += 1) {
      const c = counts[i];
      const heightPct =
        c === 0 || maxWeekday === 0 ? 0 : Math.max(10, Math.round((c / maxWeekday) * 100));
      const word = c === 1 ? "commit" : "commits";
      weekdayBars.push(
        Object.freeze({
          index: i,
          label: WEEKDAY_LABELS[i],
          commits: c,
          heightPct,
          tooltip: `${WEEKDAY_LABELS[i]} · ${fmt(c)} ${word}`,
        }),
      );
    }
  }
  const weekdays = Object.freeze({
    ready: weekdaysReady,
    pending: !weekdaysReady,
    caption: describeWeekdayCaption(uiState.window),
    maxCommits: maxWeekday,
    totalCommits: totalWeekday,
    days: Object.freeze(weekdayBars),
  });

  // ── Band 2 (Standalone Releases) & Band 3 (Two-Column Branches and Tags) ─
  /**
   * @type {Map<string, {
   *   name: string,
   *   ref: string,
   *   chip: "local" | "remote",
   *   oid: string | null,
   *   committedAt: string | null,
   *   committedEpoch: number | null,
   *   isDefault: boolean,
   *   checkedOut: boolean,
   *   current: boolean,
   *   pulls: readonly PulseBranchPullChip[],
   *   pullsTotal: number,
   * }>}
   */
  const branchRefMap = new Map();
  /** @type {Array<{
   *   name: string,
   *   ref: string,
   *   chip: "local" | "remote",
   *   oid: string | null,
   *   committedAt: string | null,
   *   committedEpoch: number | null,
   *   isDefault: boolean,
   *   checkedOut: boolean,
   *   current: boolean,
   *   pulls: readonly PulseBranchPullChip[],
   *   pullsTotal: number,
   * }>} */
  const orderedBranchRefs = [];
  if (Array.isArray(refsSnapshot?.branches)) {
    for (const raw of refsSnapshot.branches) {
      if (!raw || typeof raw !== "object") {
        continue;
      }
      const rec = /** @type {Record<string, unknown>} */ (raw);
      const refName = typeof rec.ref === "string" && rec.ref.trim() ? rec.ref.trim() : null;
      const shortName =
        typeof rec.short_name === "string" && rec.short_name.trim()
          ? rec.short_name.trim()
          : typeof rec.name === "string" && rec.name.trim()
            ? rec.name.trim()
            : null;
      if (!refName || !shortName) {
        continue;
      }
      const refCommit =
        typeof rec.commit === "string" && rec.commit.trim()
          ? rec.commit.trim()
          : typeof rec.oid === "string" && rec.oid.trim()
            ? rec.oid.trim()
            : null;
      const refTs = parseRefTimestamp(rec.committed_at);
      const parsedPulls = parseBranchPullChips(rec.pulls);
      const rawTotal =
        typeof rec.pulls_total === "number" && Number.isFinite(rec.pulls_total)
          ? Math.max(parsedPulls.length, Math.trunc(rec.pulls_total))
          : parsedPulls.length;
      /** @type {"local" | "remote"} */
      const chip = refName.startsWith("refs/remotes/") ? "remote" : "local";
      const entry = {
        name: shortName,
        ref: refName,
        chip,
        oid: refCommit,
        committedAt: refTs.iso,
        committedEpoch: refTs.epoch,
        isDefault: rec.default === true,
        checkedOut: rec.checked_out === true,
        current: rec.current === true,
        pulls: parsedPulls,
        pullsTotal: rawTotal,
      };
      const existing = branchRefMap.get(shortName);
      if (!existing) {
        branchRefMap.set(shortName, entry);
        orderedBranchRefs.push(entry);
      } else if (refName.startsWith("refs/heads/") && !existing.ref.startsWith("refs/heads/")) {
        branchRefMap.set(shortName, entry);
        const idx = orderedBranchRefs.indexOf(existing);
        if (idx >= 0) {
          orderedBranchRefs[idx] = entry;
        }
      }
    }
  }

  /** @type {Map<string, {name: string, ref: string, oid: string | null, committedAt: string | null, committedEpoch: number | null, current: boolean}>} */
  const tagRefMap = new Map();
  /** @type {PulseTagItem[]} */
  const tagItems = [];
  if (Array.isArray(refsSnapshot?.tags)) {
    for (const raw of refsSnapshot.tags) {
      if (!raw || typeof raw !== "object") {
        continue;
      }
      const rec = /** @type {Record<string, unknown>} */ (raw);
      const refName = typeof rec.ref === "string" && rec.ref.trim() ? rec.ref.trim() : null;
      const shortName =
        typeof rec.short_name === "string" && rec.short_name.trim()
          ? rec.short_name.trim()
          : typeof rec.name === "string" && rec.name.trim()
            ? rec.name.trim()
            : null;
      if (!refName || !shortName || tagRefMap.has(shortName)) {
        continue;
      }
      const tagCommit =
        typeof rec.commit === "string" && rec.commit.trim()
          ? rec.commit.trim()
          : typeof rec.oid === "string" && rec.oid.trim()
            ? rec.oid.trim()
            : null;
      const tagTs = parseRefTimestamp(rec.committed_at);
      const current = rec.current === true;
      const entry = {
        name: shortName,
        ref: refName,
        oid: tagCommit,
        committedAt: tagTs.iso,
        committedEpoch: tagTs.epoch,
        current,
      };
      tagRefMap.set(shortName, entry);
      tagItems.push(
        Object.freeze({
          name: shortName,
          ref: refName,
          oid: tagCommit,
          shortOid: tagCommit ? fmtCommit(tagCommit) : null,
          commitHref: tagCommit ? `/commit/${encodeURIComponent(tagCommit)}` : null,
          updatedAt: tagTs.iso,
          updatedEpoch: tagTs.epoch,
          current,
        }),
      );
    }
  }

  // Band 2: Standalone GitHub Releases ONLY — plain Git tags NEVER impersonate releases;
  // they belong exclusively in Band 3's Tags column.
  const hasReleasesProjection = Boolean(
    isGithub &&
      releasesEnv &&
      (releasesEnv.backing === "releases" ||
        (Array.isArray(releasesEnv.rows) && releasesEnv.rows.length > 0) ||
        releasesEnv.backing === "repo_metadata"),
  );
  const rawGhReleases = !isGithub
    ? []
    : hasReleasesProjection && Array.isArray(releasesEnv?.rows)
      ? releasesEnv.rows
      : Array.isArray(ghAct?.releases) && ghAct.releases.length > 0
        ? ghAct.releases
        : Array.isArray(meta?.releases)
          ? meta.releases
          : [];

  const latestReleaseId =
    hasReleasesProjection &&
    typeof releasesEnv?.latest_release_id === "string" &&
    releasesEnv.latest_release_id
      ? releasesEnv.latest_release_id
      : standing?.latest_release &&
          typeof standing.latest_release === "object" &&
          typeof (/** @type {Record<string, unknown>} */ (standing.latest_release).id) === "string"
        ? /** @type {string} */ (
            /** @type {Record<string, unknown>} */ (standing.latest_release).id
          )
        : null;

  /** @type {PulseReleaseItem[]} */
  const releaseItems = [];
  if (isGithub && rawGhReleases.length > 0) {
    let markedLatest = false;
    for (const raw of rawGhReleases) {
      if (!raw || typeof raw !== "object") {
        continue;
      }
      const rec = /** @type {Record<string, unknown>} */ (raw);
      const tagName = typeof rec.tag_name === "string" ? rec.tag_name.trim() : "";
      const id = typeof rec.id === "string" && rec.id.trim() ? rec.id.trim() : tagName;
      if (!tagName || !id) {
        continue;
      }
      const isDraft = rec.is_draft === true;
      const isPrerelease = rec.is_prerelease === true;
      const isLatest =
        !isDraft &&
        (latestReleaseId !== null ? id === latestReleaseId : !markedLatest && !isPrerelease);
      if (isLatest) {
        markedLatest = true;
      }
      const publishedAt =
        typeof rec.published_at === "string" && rec.published_at
          ? rec.published_at
          : typeof rec.updated_at === "string" && rec.updated_at
            ? rec.updated_at
            : null;
      const actorRaw =
        rec.actor && typeof rec.actor === "object"
          ? /** @type {Record<string, unknown>} */ (rec.actor)
          : null;
      const normReleaseActor = actorRaw ? normalizeActorWithLookup(actorRaw, ghLookup) : null;
      const actor = normReleaseActor?.name
        ? Object.freeze({
            name: normReleaseActor.name,
            login: normReleaseActor.login,
            avatarUrl: normReleaseActor.avatarUrl,
          })
        : null;
      const tagInfo = tagRefMap.get(tagName) ?? null;
      const notesExcerpt =
        typeof rec.notes_excerpt === "string" && rec.notes_excerpt.trim()
          ? rec.notes_excerpt.trim()
          : null;
      const hasNotes =
        rec.has_notes === true || Boolean(notesExcerpt) || Boolean(rec.notes_blob_key);
      releaseItems.push(
        Object.freeze({
          id,
          tagName,
          title: typeof rec.title === "string" && rec.title.trim() ? rec.title.trim() : tagName,
          publishedAt,
          publishedEpoch: parseUtcEpochSeconds(publishedAt),
          isPrerelease,
          isDraft,
          isLatest,
          hasNotes,
          notesExcerpt,
          actor,
          externalUrl: safeHttpUrl(rec.url ?? rec.href),
          pinnableRef: tagInfo?.ref ?? `refs/tags/${tagName}`,
          isCurrentTag: tagInfo?.current === true,
          oid: tagInfo?.oid ?? null,
          commitHref: tagInfo?.oid ? `/commit/${encodeURIComponent(tagInfo.oid)}` : null,
        }),
      );
    }
  }

  /** @type {"releases" | "repo_metadata" | "none"} */
  const releasesBacking = !isGithub
    ? "none"
    : hasReleasesProjection &&
        (releasesEnv?.backing === "releases" || releasesEnv?.backing === "repo_metadata")
      ? releasesEnv.backing
      : releaseItems.length > 0
        ? "repo_metadata"
        : "none";

  const rawProjTotal =
    hasReleasesProjection &&
    typeof releasesEnv?.total_count === "number" &&
    Number.isFinite(releasesEnv.total_count)
      ? Math.max(releaseItems.length, Math.trunc(releasesEnv.total_count))
      : null;
  const rawProjCached =
    hasReleasesProjection &&
    typeof releasesEnv?.cached_count === "number" &&
    Number.isFinite(releasesEnv.cached_count)
      ? Math.max(releaseItems.length, Math.trunc(releasesEnv.cached_count))
      : releaseItems.length;
  const fallbackTotal =
    typeof ghAct?.releases_total === "number" && Number.isFinite(ghAct.releases_total)
      ? Math.max(releaseItems.length, Math.trunc(ghAct.releases_total))
      : typeof standing?.releases_total === "number" && Number.isFinite(standing.releases_total)
        ? Math.max(releaseItems.length, Math.trunc(standing.releases_total))
        : null;
  const releasesTotalCount = isGithub ? (rawProjTotal ?? fallbackTotal) : null;
  const releasesCachedCount = isGithub ? rawProjCached : 0;
  const releasesTotal = releasesTotalCount ?? releasesCachedCount;
  const releasesNextAfter =
    hasReleasesProjection &&
    typeof releasesEnv?.next_after === "string" &&
    releasesEnv.next_after.length > 0
      ? releasesEnv.next_after
      : null;
  const releasesComplete = hasReleasesProjection
    ? releasesEnv?.complete === true
    : releasesTotalCount === null || releaseItems.length >= releasesTotalCount;
  const releasesTruncated = hasReleasesProjection ? releasesEnv?.truncated === true : false;
  const releasesRefreshing = isGithub && releasesEnv?.refreshing === true;

  // Band 3: Branches column
  const ghBranchPulls =
    ghAct?.branch_pulls && typeof ghAct.branch_pulls === "object"
      ? /** @type {Record<string, unknown>} */ (ghAct.branch_pulls)
      : {};
  const rawActiveBranches = Array.isArray(pulse.active_branches) ? pulse.active_branches : [];
  /** @type {Map<string, {oid: string, updatedAt: string | null, isDefault: boolean}>} */
  const pulseBranchMap = new Map();
  for (const raw of rawActiveBranches) {
    if (!raw || typeof raw !== "object") {
      continue;
    }
    const rec = /** @type {Record<string, unknown>} */ (raw);
    const name = typeof rec.name === "string" ? rec.name.trim() : "";
    const oid = typeof rec.oid === "string" ? rec.oid.trim() : "";
    if (!name || !oid || pulseBranchMap.has(name)) {
      continue;
    }
    pulseBranchMap.set(name, {
      oid,
      updatedAt: typeof rec.updated_at === "string" ? rec.updated_at : null,
      isDefault: rec.is_default === true,
    });
  }

  /** @type {PulseBranchItem[]} */
  const branchItems = [];
  /** @type {Set<string>} */
  const seenBranchNames = new Set();

  for (const refInfo of orderedBranchRefs) {
    const pulseEntry = pulseBranchMap.get(refInfo.name) ?? null;
    const oid = refInfo.oid ?? pulseEntry?.oid ?? "";
    if (!oid) {
      continue;
    }
    seenBranchNames.add(refInfo.name);
    const ghChips = parseBranchPullChips(ghBranchPulls[refInfo.name]);
    const pulls = refInfo.pulls.length > 0 ? refInfo.pulls : ghChips;
    const pullsTotal = Math.max(refInfo.pullsTotal, pulls.length);
    const updatedAt = refInfo.committedAt ?? pulseEntry?.updatedAt ?? null;
    const updatedEpoch = refInfo.committedEpoch ?? parseUtcEpochSeconds(updatedAt);
    branchItems.push(
      Object.freeze({
        name: refInfo.name,
        ref: refInfo.ref,
        chip: refInfo.chip,
        oid,
        shortOid: fmtCommit(oid),
        commitHref: `/commit/${encodeURIComponent(oid)}`,
        updatedAt,
        updatedEpoch,
        isDefault:
          refInfo.isDefault ||
          pulseEntry?.isDefault === true ||
          (defaultBranch !== null && refInfo.name === defaultBranch),
        checkedOut: refInfo.checkedOut,
        current: refInfo.current,
        pulls,
        pullsTotal,
      }),
    );
  }

  for (const raw of rawActiveBranches) {
    if (!raw || typeof raw !== "object") {
      continue;
    }
    const rec = /** @type {Record<string, unknown>} */ (raw);
    const name = typeof rec.name === "string" ? rec.name.trim() : "";
    const oid = typeof rec.oid === "string" ? rec.oid.trim() : "";
    if (!name || !oid || seenBranchNames.has(name)) {
      continue;
    }
    seenBranchNames.add(name);
    const pulls = parseBranchPullChips(ghBranchPulls[name]);
    const updatedAt = typeof rec.updated_at === "string" ? rec.updated_at : null;
    /** @type {"local" | "remote"} */
    const chip = isMirror ? "remote" : "local";
    const fullRef = isMirror ? `refs/remotes/origin/${name}` : `refs/heads/${name}`;
    branchItems.push(
      Object.freeze({
        name,
        ref: fullRef,
        chip,
        oid,
        shortOid: fmtCommit(oid),
        commitHref: `/commit/${encodeURIComponent(oid)}`,
        updatedAt,
        updatedEpoch: parseUtcEpochSeconds(updatedAt),
        isDefault: rec.is_default === true || (defaultBranch !== null && name === defaultBranch),
        checkedOut: false,
        current: false,
        pulls,
        pullsTotal: pulls.length,
      }),
    );
  }

  const isEmptyRepo =
    !isIndexing &&
    commitsDefault === 0 &&
    commitsAll === 0 &&
    branchItems.length === 0 &&
    tagItems.length === 0 &&
    releaseItems.length === 0;

  return Object.freeze({
    status: isEmptyRepo ? "empty" : "ready",
    errorMessage: null,
    errorRetryable: false,
    isGithub,
    window: uiState.window,
    scope: uiState.scope,
    defaultBranch,
    shallow,
    shallowSince,
    truncated,
    freshness,
    githubNotice,
    summary: Object.freeze({
      commits: Object.freeze({
        total: commitsWindow,
        nonMerge: nonMergeWindow,
        latestCommitHref,
      }),
      contributors: Object.freeze({
        active: contributorsWindow,
        total: contributorsTotal,
        href: "/view/#contributors",
      }),
      pulls: Object.freeze({
        show: isGithub && (pullAvailable || prOpenTotal !== null),
        available: pullAvailable,
        opened: prOpened,
        merged: prMerged,
        closed: prClosed,
        openTotal: prOpenTotal,
        openReady: prOpenReady,
        openFailing: prOpenFailing,
        limited: rawPullVel?.limited === true,
        href: "/pulls",
        bars: prBars,
      }),
      issues: Object.freeze({
        show:
          isGithub &&
          issuesEnabled &&
          (issueOpenTotal !== null || issuesOpened > 0 || issuesClosed > 0),
        openTotal: issueOpenTotal,
        opened: issuesOpened,
        closed: issuesClosed,
        // Its counts come from the list itself, and the list is held only in part.
        limited: rawIssueVel?.available === true && rawIssueVel.bounded === true,
        bounded: rawIssueVel?.bounded !== false,
        coversSince: issueCoversSince,
        coversSinceLabel: issueCoversEpoch !== null ? formatUtcDay(issueCoversEpoch) : null,
        href: "/issues",
        bars: issueBars,
      }),
      refs: Object.freeze({
        branchesCount:
          branchesCount > 0 ? Math.max(branchesCount, branchItems.length) : branchItems.length,
        tagsCount: tagsCount > 0 ? Math.max(tagsCount, tagItems.length) : tagItems.length,
        releasesCount:
          isGithub && (releasesTotalCount !== null || releaseItems.length > 0)
            ? releasesTotal
            : null,
      }),
      churn,
      cadence,
      commitBars,
      cadenceMode: resolvedCadenceMode,
      weekdays,
    }),
    releases: Object.freeze({
      backing: releasesBacking,
      total: releasesTotal,
      totalCount: releasesTotalCount,
      cachedCount: releasesCachedCount,
      complete: releasesComplete,
      truncated: releasesTruncated,
      refreshing: releasesRefreshing,
      hasMore: releasesNextAfter !== null,
      nextAfter: releasesNextAfter,
      items: Object.freeze(releaseItems),
    }),
    branches: Object.freeze({
      total: branchesCount > 0 ? Math.max(branchesCount, branchItems.length) : branchItems.length,
      items: Object.freeze(branchItems),
    }),
    tags: Object.freeze({
      total: tagsCount > 0 ? Math.max(tagsCount, tagItems.length) : tagItems.length,
      items: Object.freeze(tagItems),
    }),
  });
}
