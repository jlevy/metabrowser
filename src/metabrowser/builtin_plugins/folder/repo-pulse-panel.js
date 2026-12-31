// Repository Pulse & Recent Activity Overview panels (amended RP-1):
// two distinct sibling `mb.folderOverview` summary panels rendered above `File Overview`
// and `README`:
// 1. `repo.pulse` (`Pulse Overview`, `data-section="pulse-overview"`) — abbreviated
//    projection of `Pulse` (`L`): About strip + wide-pane 15 rem rail (releases and
//    community files; description, topic tags, and homepage live in the root view header),
//    recent releases with ages, community files), shared KPI strip, compact stacked
//    per-commit or bucketed commit timeline, and concise Top Contributors and Branches
//    summary.
// 2. `repo.recent-activity` (`Recent Activity`, `data-section="recent-activity"`) —
//    abbreviated projection of `Activity` (`Y`): top recent changes across commits, pull
//    requests, releases, branches and tags, and issues from `/api/updates` using shared
//    `pulse-digest-rows.js` rows.
//
// Both panels share `mb.objects` projections (`"git-pulse"`, `"updates"`, `"repo-metadata"`,
// `"github-contributors"`, and `"pulls"`) with zero duplicate fetches. Plain folders and
// subfolders return `null` from `resolve()` and issue zero requests.

import {
  createFolderHealthReporter,
  createGitHubNoticePainter,
  describeFolderGitHubState,
  pickWorstFolderHealth,
} from "./github-notice.js";
import {
  createStaticRefChip,
  deduplicateContributorTotals,
  describeEventVerb,
  exactTimestampTip,
  headingTallyHtml,
  normalizeActorWithLookup,
  paintRecentActivityList,
  paintTopContributorsList,
  parseGitHubIdentityLookup,
} from "./pulse-digest-rows.js";
import { paintPulseKpiStrip } from "./pulse-kpi-strip.js";
import {
  buildResponsiveAxisTicks,
  canRequestCommitBars,
  describeBucketUnit,
  describeBucketUnitPlural,
  describeCommitBarsChart,
  formatBucketTooltip,
  inferBucketStep,
  normalizeBucketUnit,
  paintTimelineBars,
  renderStackedCommitChart,
  renderTimelineAxis,
  renderTimelineCaption,
} from "./pulse-timeline-chart.js";
import { sanitizeFolderRollupState } from "./rollup-controls.js";
import { warmTreemapRollup } from "./treemap-map.js";

// Bounded Overview digest row counts (docs/project/specs/done/plan-2026-12-14-repository-pulse-and-overview.md).
// One shared preview cap keeps every Overview summary list balanced so README stays visible on first paint.
export const OVERVIEW_PREVIEW_LIMIT = 4;
export const OVERVIEW_TOP_CONTRIBUTORS = OVERVIEW_PREVIEW_LIMIT;
export const OVERVIEW_RECENT_ITEMS = OVERVIEW_PREVIEW_LIMIT;
export const OVERVIEW_ACTIVE_BRANCHES = OVERVIEW_PREVIEW_LIMIT;
export const OVERVIEW_RECENT_RELEASES = OVERVIEW_PREVIEW_LIMIT;
// Mirrors FIRST_ROLLUP_WAIT_MS in file-overview-panel.js: fast cached pulse answers paint on
// frame 0 without growing the panel after commit; slower indexing paints the loading skeleton.
export const FIRST_PULSE_WAIT_MS = 100;
// Idle preload fires on the next idle browser frame via `mb.warmup` T2 (falling back to
// `mb.whenIdle` when the coordinator is absent), warming sibling root tabs only after
// Overview has painted and cleanly cancelling on disposal before it runs.
const OVERVIEW_IDLE_PRELOAD_TIMEOUT_MS = 1500;
// Matches `CONTRIBUTORS_PAGE_LIMIT` in `contributors-model.js` so warming `"git-contributors"`
// hits the exact projection key `Contributors (C)` acquires on first click.
const OVERVIEW_CONTRIBUTORS_PRELOAD_LIMIT = "50";
const OVERVIEW_PRIMARY_SETTLED_EVENT = "metabrowser:overview-primary-settled";

/** @type {WeakSet<Document>} */
const preloadedTabStylesByDoc = new WeakSet();
/** @type {WeakMap<Document, Promise<void>>} */
const preloadingTabStylesByDoc = new WeakMap();
/** @type {Promise<typeof import("./pulse-view.js") | null> | null} */
let pulseViewModPromise = null;
/** @type {Promise<typeof import("./activity-view.js") | null> | null} */
let activityViewModPromise = null;
/** @type {Promise<typeof import("./contributors-view.js") | null> | null} */
let contributorsViewModPromise = null;
/** @type {Promise<typeof import("./pulse-model.js") | null> | null} */
let pulseModelModPromise = null;
/** @type {typeof import("./pulse-model.js") | null} */
let loadedPulseModelMod = null;
/** @type {WeakMap<MetabrowserObjectsApi, string>} */
const notifiedOverviewSettledRevByStore = new WeakMap();

/** @returns {Promise<typeof import("./pulse-view.js") | null>} */
function loadPulseViewMod() {
  if (!pulseViewModPromise) {
    const p = import("./pulse-view.js").catch(() => {
      if (pulseViewModPromise === p) {
        pulseViewModPromise = null;
      }
      return null;
    });
    pulseViewModPromise = p;
  }
  return pulseViewModPromise;
}

/** @returns {Promise<typeof import("./activity-view.js") | null>} */
function loadActivityViewMod() {
  if (!activityViewModPromise) {
    const p = import("./activity-view.js").catch(() => {
      if (activityViewModPromise === p) {
        activityViewModPromise = null;
      }
      return null;
    });
    activityViewModPromise = p;
  }
  return activityViewModPromise;
}

/** @returns {Promise<typeof import("./contributors-view.js") | null>} */
function loadContributorsViewMod() {
  if (!contributorsViewModPromise) {
    const p = import("./contributors-view.js").catch(() => {
      if (contributorsViewModPromise === p) {
        contributorsViewModPromise = null;
      }
      return null;
    });
    contributorsViewModPromise = p;
  }
  return contributorsViewModPromise;
}

/**
 * Notify deferred hidden panels (such as the sidebar Pulls panel) once Overview's primary
 * projections (`git-pulse` and `updates`) have settled for the current scope revision.
 *
 * @param {MetabrowserPublicSdk} mb
 */
function notifyOverviewPrimarySettled(mb) {
  const store = mb.objects;
  if (!store || typeof store.peekProjection !== "function") {
    return;
  }
  const rev = String(store.scope?.().revision ?? "");
  if (notifiedOverviewSettledRevByStore.get(store) === rev) {
    return;
  }
  const pulseSnap = store.peekProjection({
    name: "git-pulse",
    params: { window: "all", scope: "default", include_churn: "0", sync: "0" },
  });
  if (!pulseSnap || typeof pulseSnap !== "object") {
    return;
  }
  const pulseRec = /** @type {Record<string, unknown>} */ (pulseSnap);
  const pulseDone =
    pulseRec.is_repo === false ||
    (pulseRec.progress &&
      typeof pulseRec.progress === "object" &&
      /** @type {Record<string, unknown>} */ (pulseRec.progress).state === "ready");
  if (!pulseDone) {
    return;
  }
  const updatesSnap = store.peekProjection({
    name: "updates",
    params: { window: "30d", scope: "default" },
  });
  if (pulseRec.is_repo !== false && (!updatesSnap || typeof updatesSnap !== "object")) {
    return;
  }
  notifiedOverviewSettledRevByStore.set(store, rev);
  if (typeof window !== "undefined" && typeof window.dispatchEvent === "function") {
    try {
      window.dispatchEvent(new Event(OVERVIEW_PRIMARY_SETTLED_EVENT));
    } catch {
      // Ignore in minimal browserless harnesses without `Event`.
    }
  }
}

/**
 * Lazily import `pulse-model.js` once (strictly during root-repo T2 idle preload).
 * Clears the cached promise on rejection so subsequent attempts can retry.
 *
 * @returns {Promise<typeof import("./pulse-model.js") | null>}
 */
function loadPulseModelLazy() {
  if (loadedPulseModelMod) {
    return Promise.resolve(loadedPulseModelMod);
  }
  if (!pulseModelModPromise) {
    const p = import("./pulse-model.js")
      .then((mod) => {
        loadedPulseModelMod = mod;
        return mod;
      })
      .catch(() => {
        if (pulseModelModPromise === p) {
          pulseModelModPromise = null;
        }
        return null;
      });
    pulseModelModPromise = p;
  }
  return pulseModelModPromise;
}

/**
 * Schedule a T2 idle warmup task via `mb.warmup.registerWarmup("T2", ...)` when available,
 * falling back to `mb.whenIdle` in stripped standalone harnesses.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {string} id
 * @param {(ctx: {signal?: AbortSignal, generation?: number}) => void | Promise<unknown>} fn
 * @param {{priority?: number, scope?: string, signal?: AbortSignal, timeoutMs?: number}} [options]
 * @returns {(() => void) | null}
 */
function scheduleT2Warmup(mb, id, fn, options = {}) {
  const warmup = /** @type {any} */ (mb)?.warmup;
  if (warmup && typeof warmup.registerWarmup === "function") {
    try {
      return warmup.registerWarmup("T2", id, fn, options);
    } catch {
      // Fall back to `mb.whenIdle` below.
    }
  }
  if (typeof mb.whenIdle !== "function") {
    return null;
  }
  try {
    return mb.whenIdle(
      () => {
        if (options.signal?.aborted) {
          return undefined;
        }
        try {
          const out = fn({ signal: options.signal });
          if (out && typeof (/** @type {Promise<unknown>} */ (out).catch) === "function") {
            return /** @type {Promise<unknown>} */ (out).catch(() => {});
          }
          return out;
        } catch {
          // Ignore synchronous warmup errors in stripped harnesses.
          return undefined;
        }
      },
      { timeout: options.timeoutMs ?? OVERVIEW_IDLE_PRELOAD_TIMEOUT_MS },
    );
  } catch {
    return null;
  }
}

/**
 * Preload sibling root tab JS modules and attach their class-scoped stylesheets non-blockingly
 * during T2 idle (zero API cost) so `ensurePulseStyles` / `ensureActivityStyles` /
 * `ensureContributorsStyles` resolve synchronously on first tab click with 0 FOUC / 0 BUSY frames.
 * Strictly invoked from Git / GitHub repository root Overview (`path === ""`, `is_repo === true`).
 * Latches `preloadedTabStylesByDoc` only after all modules and stylesheets settle cleanly so
 * transient import or stylesheet failures can retry.
 *
 * @param {Document} doc
 * @returns {Promise<void>}
 */
export function preloadRootTabAssets(doc) {
  const canAttachStyles = Boolean(
    doc?.head && typeof doc.head.append === "function" && typeof doc.createElement === "function",
  );
  const pPulse = loadPulseViewMod();
  const pActivity = loadActivityViewMod();
  const pContrib = loadContributorsViewMod();
  void loadPulseModelLazy();
  if (!canAttachStyles || preloadedTabStylesByDoc.has(doc)) {
    return Promise.all([pPulse, pActivity, pContrib]).then(() => undefined);
  }
  const existingJob = preloadingTabStylesByDoc.get(doc);
  if (existingJob) {
    return existingJob;
  }
  const job = Promise.all([pPulse, pActivity, pContrib])
    .then(async ([pulseMod, activityMod, contributorsMod]) => {
      await Promise.all([
        pulseMod?.ensurePulseStyles?.(doc, { nonBlocking: true }),
        activityMod?.ensureActivityStyles?.(doc, { nonBlocking: true }),
        contributorsMod?.ensureContributorsStyles?.(doc, { nonBlocking: true }),
      ]);
      const allAttached =
        typeof doc.querySelector !== "function" ||
        ["./pulse-tab.css", "./activity.css", "./contributors.css"].every((rel) =>
          Boolean(
            doc.querySelector(
              `link[rel="stylesheet"][href="${new URL(rel, import.meta.url).href}"]`,
            ),
          ),
        );
      if (pulseMod && activityMod && contributorsMod && allAttached) {
        preloadedTabStylesByDoc.add(doc);
      } else {
        preloadedTabStylesByDoc.delete(doc);
      }
    })
    .catch(() => {
      preloadedTabStylesByDoc.delete(doc);
    })
    .finally(() => {
      if (preloadingTabStylesByDoc.get(doc) === job) {
        preloadingTabStylesByDoc.delete(doc);
      }
    });
  preloadingTabStylesByDoc.set(doc, job);
  return job;
}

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

/**
 * Well-known root community files checked in order against `mb.fileCatalog` with zero extra
 * HTTP requests.
 *
 * @type {readonly Readonly<{kind: string, label: string, names: readonly string[]}>[]}
 */
const COMMUNITY_FILE_SPECS = Object.freeze([
  Object.freeze({
    kind: "license",
    label: "License",
    names: Object.freeze([
      "license",
      "license.md",
      "license.txt",
      "licence",
      "licence.md",
      "licence.txt",
      "copying",
      "copying.md",
      "copying.txt",
    ]),
  }),
  Object.freeze({
    kind: "contributing",
    label: "Contributing",
    names: Object.freeze([
      "contributing.md",
      "contributing",
      "contributing.txt",
      ".github/contributing.md",
    ]),
  }),
  Object.freeze({
    kind: "security",
    label: "Security",
    names: Object.freeze(["security.md", "security", ".github/security.md"]),
  }),
  Object.freeze({
    kind: "code-of-conduct",
    label: "Code of Conduct",
    names: Object.freeze(["code_of_conduct.md", "code_of_conduct", ".github/code_of_conduct.md"]),
  }),
]);

/**
 * @typedef {Readonly<{
 *   kind: string,
 *   label: string,
 *   path: string,
 *   href: string,
 * }>} CommunityFileLink
 * @typedef {Readonly<{
 *   start: string,
 *   end: string,
 *   commits: number,
 *   authors: number,
 *   heightPct: number,
 *   tooltip: string,
 * }>} CadenceBucketView
 * @typedef {Readonly<{
 *   id: string,
 *   name: string,
 *   login: string | null,
 *   avatarUrl: string | null,
 *   isBot: boolean,
 *   commits: number,
 *   sharePct: number,
 *   barPct: number,
 *   lastActiveAt: string | null,
 *   lastActiveEpoch: number | null,
 *   href: string,
 * }>} ContributorDigestRow
 * @typedef {Readonly<{
 *   name: string,
 *   label: string,
 *   kind: "local" | "remote" | "tag",
 * }>} PulseRefPill
 * @typedef {Readonly<{
 *   id: string,
 *   kind: "commit" | "pull" | "branch" | "release" | "issue" | "stack",
 *   eventKind: string,
 *   tier: import("./pulse-digest-rows.js").EventVerbTier,
 *   icon: string,
 *   verb: string,
 *   verbLabel: string,
 *   verbTone: import("./pulse-digest-rows.js").EventVerbTone,
 *   entityRef: string | null,
 *   title: string,
 *   subtitle: string | null,
 *   refPill: PulseRefPill | null,
 *   refPlacement: "lead" | "trail" | null,
 *   commitSha: string | null,
 *   commentCount: number,
 *   conversationHref: string | null,
 *   associatedCount: number,
 *   actorName: string | null,
 *   actorLogin: string | null,
 *   avatarUrl: string | null,
 *   href: string | null,
 *   external: boolean,
 *   updatedAt: string | null,
 *   updatedEpoch: number | null,
 * }>} RecentActivityRow
 * @typedef {Readonly<{
 *   kind: "branches" | "tags" | "releases" | "pulls" | "issues",
 *   count: number,
 *   label: string,
 *   href: string | null,
 *   external: boolean,
 *   action: "refs" | "pulls" | "issues" | "releases" | null,
 *   readyCount?: number | null,
 *   failingCount?: number | null,
 * }>} RepoCountItem
 * @typedef {Readonly<{
 *   name: string,
 *   oid: string,
 *   shortId: string,
 *   href: string,
 *   isDefault: boolean,
 *   updatedAt: string | null,
 *   updatedEpoch: number | null,
 * }>} ActiveBranchSummary
 * @typedef {Readonly<{
 *   tagName: string,
 *   title: string,
 *   publishedAt: string | null,
 *   publishedEpoch: number | null,
 *   href: string | null,
 *   isPrerelease: boolean,
 * }>} OverviewReleaseSummary
 * @typedef {Readonly<{
 *   state: "loading" | "ready" | "empty" | "not_repo" | "error",
 *   errorMessage: string | null,
 *   errorRetryable: boolean,
 *   metadataStatus: Readonly<{
 *     state: string,
 *     pending: boolean,
 *     showNotice: boolean,
 *     noticeText: string | null,
 *     severity: "error" | "warning" | null,
 *     health: import("./github-notice.js").FolderGitHubHealth | null,
 *   }> & import("./github-notice.js").GitHubNoticeOffer,
 *   about: Readonly<{
 *     description: string | null,
 *     homepage: Readonly<{url: string, label: string}> | null,
 *     topics: readonly string[],
 *     releasesTotal: number | null,
 *     recentReleases: readonly OverviewReleaseSummary[],
 *     latestRelease: OverviewReleaseSummary | null,
 *     communityFiles: readonly CommunityFileLink[],
 *     hasRail: boolean,
 *   }>,
 *   history: Readonly<{
 *     defaultBranch: string | null,
 *     commitsDefault: number | null,
 *     commitsAll: number | null,
 *     showAllCommits: boolean,
 *     truncated: boolean,
 *     shallow: boolean,
 *     shallowSince: string | null,
 *     timeframe: Readonly<{label: string, duration: string | null}> | null,
 *     latestCommit: Readonly<{
 *       id: string,
 *       shortId: string,
 *       href: string,
 *       title: string,
 *       updatedAt: string | null,
 *       updatedEpoch: number | null,
 *       actorName: string | null,
 *       actorLogin: string | null,
 *       avatarUrl: string | null,
 *     }> | null,
 *   }>,
 *   counts: readonly RepoCountItem[],
 *   activeBranches: readonly ActiveBranchSummary[],
 *   cadence: Readonly<{
 *     unit: import("./pulse-timeline-chart.js").TimelineBucketUnit,
 *     bucketStep: number,
 *     caption: string,
 *     maxCommits: number,
 *     totalCommits: number,
 *     buckets: readonly CadenceBucketView[],
 *     ticks: import("./pulse-timeline-chart.js").ResponsiveTimelineTickSet,
 *   }>,
 *   commitBars: import("./pulse-timeline-chart.js").CommitBarsChartModel,
 *   topContributors: Readonly<{
 *     total: number,
 *     rows: readonly ContributorDigestRow[],
 *   }>,
 *   recentActivity: Readonly<{
 *     total: number,
 *     rows: readonly RecentActivityRow[],
 *   }>,
 * }>} RepoPulseDescription
 */

/** @param {unknown} raw @returns {string | null} */
function safeHttpUrl(raw) {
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

/**
 * Keep only safe root-relative internal paths (`/` excluding protocol-relative `//`, `/\`,
 * control characters, and leading/trailing whitespace), matching `isSafeObjectHref`.
 *
 * @param {unknown} raw
 * @returns {string | null}
 */
function safeRelativeHref(raw) {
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

/** @param {string} url @returns {string} */
function formatHomepageLabel(url) {
  try {
    const parsed = new URL(url);
    const path = parsed.pathname === "/" ? "" : parsed.pathname.replace(/\/+$/, "");
    return `${parsed.host}${path}`;
  } catch {
    return url;
  }
}

/** @param {string} path @returns {string} */
function encodeViewPath(path) {
  return path
    .split("/")
    .map((segment) => encodeURIComponent(segment))
    .join("/");
}

/** @param {string} raw @param {"local" | "remote" | "tag"} [defaultKind] @returns {PulseRefPill | null} */
function buildPulseRefPill(raw, defaultKind = "local") {
  const trimmed = raw.trim();
  if (!trimmed) {
    return null;
  }
  if (trimmed.startsWith("refs/tags/")) {
    const label = trimmed.slice("refs/tags/".length);
    return label ? Object.freeze({ name: label, label, kind: "tag" }) : null;
  }
  if (trimmed.startsWith("refs/remotes/")) {
    const label = trimmed.slice("refs/remotes/".length);
    return label ? Object.freeze({ name: label, label, kind: "remote" }) : null;
  }
  if (trimmed.startsWith("refs/heads/")) {
    const label = trimmed.slice("refs/heads/".length);
    return label ? Object.freeze({ name: label, label, kind: "local" }) : null;
  }
  const kind =
    defaultKind === "tag" ? "tag" : trimmed.startsWith("origin/") ? "remote" : defaultKind;
  return Object.freeze({ name: trimmed, label: trimmed, kind });
}

/** @param {number} value @returns {string} */
function fallbackFormatInteger(value) {
  const n = Math.trunc(Number.isFinite(value) ? value : 0);
  return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

/** @param {unknown} raw @returns {number | null} */
function parseUtcEpochSeconds(raw) {
  if (typeof raw !== "string" || !raw.trim()) {
    return null;
  }
  const ms = Date.parse(raw);
  return Number.isFinite(ms) ? Math.floor(ms / 1000) : null;
}

/** @param {number} epochSeconds @returns {string} */
function formatUtcMonthYear(epochSeconds) {
  const date = new Date(epochSeconds * 1000);
  return `${UTC_MONTHS[date.getUTCMonth()]} ${date.getUTCFullYear()}`;
}

/**
 * Format repository commit span (`Nov 2024 – Dec 2024` + duration) deterministically in UTC.
 *
 * @param {string | null | undefined} firstIso
 * @param {string | null | undefined} lastIso
 * @returns {Readonly<{label: string, duration: string | null}> | null}
 */
export function formatTimeframe(firstIso, lastIso) {
  const firstEpoch = parseUtcEpochSeconds(firstIso);
  const lastEpoch = parseUtcEpochSeconds(lastIso);
  if (firstEpoch === null || lastEpoch === null) {
    return null;
  }
  const start = Math.min(firstEpoch, lastEpoch);
  const end = Math.max(firstEpoch, lastEpoch);
  const firstLabel = formatUtcMonthYear(start);
  const lastLabel = formatUtcMonthYear(end);
  const label = firstLabel === lastLabel ? firstLabel : `${firstLabel} – ${lastLabel}`;
  const diffDays = Math.max(0, Math.round((end - start) / 86400));
  /** @type {string | null} */
  let duration = null;
  if (diffDays === 0) {
    duration = "< 1 day";
  } else if (diffDays < 45) {
    duration = diffDays === 1 ? "1 day" : `${diffDays} days`;
  } else if (diffDays < 548) {
    const months = Math.max(1, Math.round(diffDays / 30.4375));
    duration = months === 1 ? "1 month" : `${months} months`;
  } else {
    const years = Math.round((diffDays / 365.25) * 10) / 10;
    const rounded = years % 1 === 0 ? String(Math.trunc(years)) : years.toFixed(1);
    duration = rounded === "1" ? "1 year" : `${rounded} years`;
  }
  return Object.freeze({ label, duration });
}

/**
 * Detect root community files (`LICENSE`, `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`)
 * from a list of known repository file paths with zero extra network calls.
 *
 * @param {readonly string[] | null | undefined} rootFiles
 * @returns {readonly CommunityFileLink[]}
 */
export function detectCommunityFiles(rootFiles) {
  if (!Array.isArray(rootFiles) || rootFiles.length === 0) {
    return Object.freeze([]);
  }
  /** @type {Map<string, string>} */
  const byLower = new Map();
  for (const raw of rootFiles) {
    if (typeof raw !== "string" || !raw) {
      continue;
    }
    const lower = raw.toLowerCase();
    if (!byLower.has(lower)) {
      byLower.set(lower, raw);
    }
  }
  /** @type {CommunityFileLink[]} */
  const found = [];
  for (const spec of COMMUNITY_FILE_SPECS) {
    for (const candidate of spec.names) {
      const matched = byLower.get(candidate);
      if (matched) {
        found.push(
          Object.freeze({
            kind: spec.kind,
            label: spec.label,
            path: matched,
            href: `/view/${encodeViewPath(matched)}`,
          }),
        );
        break;
      }
    }
  }
  return Object.freeze(found);
}

/**
 * Read the server-written root kind (`"folder" | "git" | "mirror"`) from `#header-root-kind`,
 * falling back cleanly in browserless environments.
 *
 * @param {Document | null | undefined} [doc]
 * @returns {"folder" | "git" | "mirror" | null}
 */
export function detectRootKind(doc) {
  const targetDoc = doc !== undefined ? doc : typeof document !== "undefined" ? document : null;
  const raw = targetDoc?.getElementById?.("header-root-kind")?.getAttribute?.("data-root-kind");
  if (raw === "folder" || raw === "git" || raw === "mirror") {
    return raw;
  }
  if (typeof window !== "undefined") {
    const sourceKind = /** @type {unknown} */ (window.METABROWSER_SOURCE_KIND);
    if (sourceKind === "git_revision") {
      return "git";
    }
  }
  return null;
}

/**
 * Parse one non-draft release record from `repo-metadata` (`meta.releases` or
 * `standing.latest_release`).
 *
 * @param {unknown} raw
 * @returns {OverviewReleaseSummary | null}
 */
function parseOverviewRelease(raw) {
  if (!raw || typeof raw !== "object") {
    return null;
  }
  const rel = /** @type {Record<string, unknown>} */ (raw);
  if (rel.is_draft === true) {
    return null;
  }
  const tagName = typeof rel.tag_name === "string" ? rel.tag_name.trim() : "";
  if (!tagName) {
    return null;
  }
  const publishedAt =
    typeof rel.published_at === "string" && rel.published_at
      ? rel.published_at
      : typeof rel.updated_at === "string" && rel.updated_at
        ? rel.updated_at
        : null;
  return Object.freeze({
    tagName,
    title: typeof rel.title === "string" && rel.title.trim() ? rel.title.trim() : tagName,
    publishedAt,
    publishedEpoch: parseUtcEpochSeconds(publishedAt),
    href: safeHttpUrl(rel.url ?? rel.href),
    isPrerelease: rel.is_prerelease === true,
  });
}

const FULL_HEX_OID_RE = /^[0-9a-f]{40}(?:[0-9a-f]{24})?$/i;
const ZERO_OID_RE = /^0{40}(?:0{24})?$/;

/** @param {unknown} value @returns {number | null} */
function positiveInt(value) {
  if (typeof value === "number" && Number.isFinite(value) && value >= 1) {
    return Math.trunc(value);
  }
  if (typeof value === "string" && /^[1-9][0-9]{0,9}$/.test(value.trim())) {
    return Number.parseInt(value.trim(), 10);
  }
  return null;
}

/** @param {unknown} value @returns {number} */
function nonNegativeInt(value) {
  if (typeof value === "number" && Number.isFinite(value) && value >= 0) {
    return Math.trunc(value);
  }
  return 0;
}

/**
 * Resolve the canonical `/api/updates` event kind for a raw `EventRow`, `UpdateRow`, or
 * mapped `RecentActivityRow`.
 *
 * @param {Record<string, unknown>} rec
 * @returns {string}
 */
function inferCanonicalEventKind(rec) {
  if (typeof rec.eventKind === "string" && rec.eventKind) {
    return rec.eventKind;
  }
  const rowType = rec.type === "update" ? "update" : rec.type === "event" ? "event" : null;
  if (rowType === "event" && typeof rec.kind === "string" && rec.kind) {
    return rec.kind;
  }
  const subjectObj =
    rec.subject && typeof rec.subject === "object"
      ? /** @type {Record<string, unknown>} */ (rec.subject)
      : null;
  const subjectType = typeof subjectObj?.type === "string" ? subjectObj.type : "";
  if (rowType === "update") {
    const countsObj =
      rec.counts && typeof rec.counts === "object"
        ? /** @type {Record<string, unknown>} */ (rec.counts)
        : {};
    if (typeof countsObj.pushes === "number") {
      return "push";
    }
    if (typeof countsObj.commits === "number") {
      return "commit";
    }
    if (typeof countsObj.comments === "number") {
      return subjectType === "issue" ? "issue-comment" : "comment";
    }
    if (typeof countsObj.reviews === "number") {
      return "approved";
    }
    if (subjectType === "pull-request") {
      return "comment";
    }
    if (subjectType === "issue") {
      return "issue-comment";
    }
    if (subjectType === "release") {
      return "release";
    }
    if (subjectType === "commit") {
      return "commit";
    }
    const firstKey = Object.keys(countsObj)[0];
    if (firstKey) {
      return firstKey;
    }
    return "commit";
  }
  if (typeof rec.kind === "string" && rec.kind) {
    if (rec.kind === "pull") {
      return "opened";
    }
    if (rec.kind === "issue") {
      return "issue-opened";
    }
    if (rec.kind === "stack") {
      return "stack-merged";
    }
    if (rec.kind === "branch") {
      return "ref-moved";
    }
    return rec.kind;
  }
  return "commit";
}

/**
 * Resolve a row's elevation tier (`1`, `2`, or `3`), honoring an explicit wire `tier` before
 * falling back to the single-source `describeEventVerb` descriptor.
 *
 * @param {Record<string, unknown>} rec
 * @returns {import("./pulse-digest-rows.js").EventVerbTier}
 */
function resolveRowTier(rec) {
  if (rec.tier === 1 || rec.tier === 2 || rec.tier === 3) {
    return rec.tier;
  }
  const detailObj =
    rec.detail && typeof rec.detail === "object"
      ? /** @type {Record<string, unknown>} */ (rec.detail)
      : null;
  return describeEventVerb(inferCanonicalEventKind(rec), detailObj).tier;
}

/**
 * True when a row carries explicit subsumption provenance (`subsumed_by` or
 * `detail.parent_event`) indicating a higher-level parent event already represents it.
 *
 * @param {Record<string, unknown>} rec
 * @returns {boolean}
 */
function isSubsumedRow(rec) {
  if (rec.subsumed_by || rec.subsumedBy) {
    return true;
  }
  const detailObj =
    rec.detail && typeof rec.detail === "object"
      ? /** @type {Record<string, unknown>} */ (rec.detail)
      : null;
  return Boolean(detailObj?.parent_event);
}

/**
 * Select up to `limit` (default `OVERVIEW_RECENT_ITEMS`, 4) high-signal events for
 * Repository Overview's `Recent Activity` panel:
 *
 * 1. Exclude already-subsumed rows (`subsumed_by` / `detail.parent_event`) whenever
 *    unsubsumed rows exist.
 * 2. Prioritize Tier-1 workflow milestones (stacks landed/opened, releases, PR
 *    lifecycle/reviews/comments, issues, comments) first, then standalone Tier-2 Git events
 *    (direct commits, unsubsumed tags, pushes).
 * 3. Suppress Tier-3 ref plumbing (`branch-created`, `branch-deleted`, `force-push`,
 *    `ref-moved`, `file-modified`) whenever at least one Tier-1 or Tier-2 event exists;
 *    fall back gracefully to Tier-3 rows only when nothing higher exists.
 * 4. Preserve newest-first chronological order among the selected rows.
 *
 * Accepts either raw `/api/updates` rows (`EventRow` / `UpdateRow`) or mapped
 * `RecentActivityRow` records.
 *
 * @template T
 * @param {readonly T[]} rows
 * @param {{limit?: number}} [options]
 * @returns {T[]}
 */
export function selectOverviewEvents(rows, options = {}) {
  const limit =
    typeof options.limit === "number" && Number.isFinite(options.limit)
      ? Math.max(0, Math.trunc(options.limit))
      : OVERVIEW_RECENT_ITEMS;
  if (!Array.isArray(rows) || rows.length === 0 || limit === 0) {
    return [];
  }

  /** @type {Array<{row: T, rec: Record<string, unknown>, idx: number, epoch: number | null, tier: import("./pulse-digest-rows.js").EventVerbTier, subsumed: boolean}>} */
  const entries = [];
  for (let i = 0; i < rows.length; i += 1) {
    const row = rows[i];
    if (!row || typeof row !== "object") {
      continue;
    }
    const rec = /** @type {Record<string, unknown>} */ (/** @type {unknown} */ (row));
    const epoch =
      typeof rec.updatedEpoch === "number" && Number.isFinite(rec.updatedEpoch)
        ? Math.trunc(rec.updatedEpoch)
        : parseUtcEpochSeconds(rec.updated_at ?? rec.updatedAt);
    entries.push({
      row,
      rec,
      idx: i,
      epoch,
      tier: resolveRowTier(rec),
      subsumed: isSubsumedRow(rec),
    });
  }
  if (entries.length === 0) {
    return [];
  }

  const unsubsumed = entries.filter((entry) => !entry.subsumed);
  const pool = unsubsumed.length > 0 ? unsubsumed : entries;

  /** @type {(a: (typeof entries)[number], b: (typeof entries)[number]) => number} */
  const byNewestFirst = (a, b) => {
    const ea = a.epoch ?? -1;
    const eb = b.epoch ?? -1;
    if (eb !== ea) {
      return eb - ea;
    }
    return a.idx - b.idx;
  };

  const ordered = [...pool].sort(byNewestFirst);
  const tier1 = ordered.filter((entry) => entry.tier === 1);
  const tier2 = ordered.filter((entry) => entry.tier === 2);
  const tier3 = ordered.filter((entry) => entry.tier === 3);

  /** @type {typeof entries} */
  let picked;
  if (tier1.length > 0 || tier2.length > 0) {
    picked = tier1.slice(0, limit);
    if (picked.length < limit) {
      picked.push(...tier2.slice(0, limit - picked.length));
    }
  } else {
    picked = tier3.slice(0, limit);
  }

  picked.sort(byNewestFirst);
  return picked.map((entry) => entry.row);
}

/**
 * Map and select up to `OVERVIEW_RECENT_ITEMS` high-signal rows from a cached `/api/updates`
 * snapshot into verb-first Overview `RecentActivityRow` records so `Recent Activity` can paint
 * immediately without waiting on `git-pulse` indexing to complete.
 *
 * @param {unknown} updatesSnapshot
 * @param {ReturnType<typeof parseGitHubIdentityLookup>} ghLookup
 * @param {(oid: string) => string} fmtCommit
 * @param {(n: number) => string} [fmt]
 * @returns {RecentActivityRow[]}
 */
function mapUpdatesRowsToRecentActivity(
  updatesSnapshot,
  ghLookup,
  fmtCommit,
  fmt = fallbackFormatInteger,
) {
  const rawUpdatesRows =
    updatesSnapshot &&
    typeof updatesSnapshot === "object" &&
    Array.isArray(/** @type {Record<string, unknown>} */ (updatesSnapshot).rows)
      ? /** @type {readonly unknown[]} */ (
          /** @type {Record<string, unknown>} */ (updatesSnapshot).rows
        ).filter((item) => {
          if (!item || typeof item !== "object") {
            return false;
          }
          const r = /** @type {Record<string, unknown>} */ (item);
          return (
            (r.type === "event" || r.type === "update") && typeof r.id === "string" && r.id !== ""
          );
        })
      : [];
  const selectedRaw = selectOverviewEvents(rawUpdatesRows, { limit: OVERVIEW_RECENT_ITEMS });
  /** @type {RecentActivityRow[]} */
  const updatesMapped = [];
  for (const raw of selectedRaw) {
    if (!raw || typeof raw !== "object") {
      continue;
    }
    const rec = /** @type {Record<string, unknown>} */ (raw);
    const rowType = rec.type === "update" ? "update" : rec.type === "event" ? "event" : null;
    const id = typeof rec.id === "string" && rec.id ? rec.id : "";
    const rawTitle = typeof rec.title === "string" && rec.title.trim() ? rec.title.trim() : "";
    if (!rowType || !id) {
      continue;
    }
    const subjectObj =
      rec.subject && typeof rec.subject === "object"
        ? /** @type {Record<string, unknown>} */ (rec.subject)
        : null;
    const subjectType = typeof subjectObj?.type === "string" ? subjectObj.type : "";
    const detailObj =
      rec.detail && typeof rec.detail === "object"
        ? /** @type {Record<string, unknown>} */ (rec.detail)
        : null;
    const countsObj =
      rec.counts && typeof rec.counts === "object"
        ? /** @type {Record<string, unknown>} */ (rec.counts)
        : {};
    const primaryKind = inferCanonicalEventKind(rec);
    const verbMeta = describeEventVerb(primaryKind, detailObj);
    const verb = typeof rec.verb === "string" && rec.verb.trim() ? rec.verb.trim() : verbMeta.verb;
    const verbLabel =
      typeof rec.verb_label === "string" && rec.verb_label.trim()
        ? rec.verb_label.trim()
        : verbMeta.badge;
    const rawVerbTone = typeof rec.verb_tone === "string" ? rec.verb_tone : "";
    /** @type {import("./pulse-digest-rows.js").EventVerbTone} */
    const verbTone =
      rawVerbTone === "neutral" ||
      rawVerbTone === "success" ||
      rawVerbTone === "warning" ||
      rawVerbTone === "danger" ||
      rawVerbTone === "info" ||
      rawVerbTone === "merged"
        ? rawVerbTone
        : verbMeta.tone;
    const tier = rec.tier === 1 || rec.tier === 2 || rec.tier === 3 ? rec.tier : verbMeta.tier;

    /** @type {RecentActivityRow["kind"]} */
    let kind = "commit";
    if (primaryKind === "stack-merged" || primaryKind === "stack-opened") {
      kind = "stack";
    } else if (
      primaryKind === "opened" ||
      primaryKind === "ready-for-review" ||
      primaryKind === "merged" ||
      primaryKind === "closed" ||
      primaryKind === "approved" ||
      primaryKind === "changes-requested" ||
      primaryKind === "comment"
    ) {
      kind = "pull";
    } else if (
      primaryKind === "issue-opened" ||
      primaryKind === "issue-closed" ||
      primaryKind === "issue-comment"
    ) {
      kind = "issue";
    } else if (primaryKind === "release") {
      kind = "release";
    } else if (
      primaryKind === "branch-created" ||
      primaryKind === "branch-deleted" ||
      primaryKind === "force-push" ||
      primaryKind === "ref-moved" ||
      primaryKind === "tag-created"
    ) {
      kind = "branch";
    }

    /** @type {string | null} */
    let entityRef = null;
    /** @type {PulseRefPill | null} */
    let refPill = null;
    /** @type {"lead" | "trail" | null} */
    let refPlacement = null;
    let rowTitle = rawTitle;

    if (kind === "stack") {
      const snum = positiveInt(detailObj?.stack_number ?? subjectObj?.id);
      if (snum !== null) {
        entityRef = `Stack #${fmt(snum)}`;
        const prefixRe = new RegExp(`^Stack\\s+#${snum}(?:\\s*[:·-]\\s*)?`, "i");
        const stripped = rawTitle.replace(prefixRe, "").trim();
        const prCount = positiveInt(detailObj?.pr_count);
        rowTitle =
          stripped || (prCount !== null ? `${fmt(prCount)} ${prCount === 1 ? "PR" : "PRs"}` : "");
      }
      if (typeof detailObj?.base_ref === "string" && detailObj.base_ref.trim()) {
        refPill = buildPulseRefPill(detailObj.base_ref, "local");
        refPlacement = refPill ? "trail" : null;
      }
    } else if (kind === "pull" || kind === "issue") {
      const num = positiveInt(
        detailObj?.number ??
          (subjectType === "pull-request" || subjectType === "issue" ? subjectObj?.id : null),
      );
      if (num !== null) {
        entityRef = `#${fmt(num)}`;
      }
    } else if (kind === "release") {
      if (typeof detailObj?.tag_name === "string" && detailObj.tag_name.trim()) {
        refPill = buildPulseRefPill(detailObj.tag_name, "tag");
        refPlacement = refPill ? "lead" : null;
        if (refPill && rowTitle === refPill.label) {
          rowTitle = "";
        }
      }
    } else if (kind === "branch") {
      if (typeof detailObj?.tag_name === "string" && detailObj.tag_name.trim()) {
        refPill = buildPulseRefPill(detailObj.tag_name, "tag");
      } else if (typeof detailObj?.branch === "string" && detailObj.branch.trim()) {
        refPill = buildPulseRefPill(detailObj.branch, "local");
      } else if (subjectType === "ref" && typeof subjectObj?.id === "string") {
        refPill = buildPulseRefPill(
          subjectObj.id,
          subjectObj.id.startsWith("refs/tags/") ? "tag" : "local",
        );
      }
      if (refPill) {
        refPlacement = "lead";
        if (
          rowTitle === refPill.label ||
          rowTitle === refPill.name ||
          rowTitle === subjectObj?.id
        ) {
          rowTitle = "";
        }
      }
    } else {
      // Commits and branch pushes (Tier 2).
      if (typeof detailObj?.branch === "string" && detailObj.branch.trim()) {
        refPill = buildPulseRefPill(detailObj.branch, "local");
      } else if (subjectType === "ref" && typeof subjectObj?.id === "string") {
        refPill = buildPulseRefPill(subjectObj.id, "local");
      }
      if (refPill) {
        const matchesRef =
          rowTitle === refPill.label || rowTitle === refPill.name || rowTitle === subjectObj?.id;
        refPlacement = matchesRef ? "lead" : "trail";
        if (matchesRef) {
          const pushCount = rowType === "update" ? positiveInt(countsObj.pushes) : null;
          rowTitle = pushCount !== null && pushCount > 1 ? `${fmt(pushCount)} pushes` : "";
        }
      }
      const ctxPr = positiveInt(detailObj?.pull_number);
      if (ctxPr !== null) {
        entityRef = `#${fmt(ctxPr)}`;
      }
    }

    const fullCommitOid =
      subjectType === "commit" && typeof subjectObj?.id === "string" && subjectObj.id.trim()
        ? subjectObj.id.trim()
        : typeof detailObj?.oid === "string" && detailObj.oid.trim()
          ? detailObj.oid.trim()
          : typeof detailObj?.sha === "string" && detailObj.sha.trim()
            ? detailObj.sha.trim()
            : typeof detailObj?.commit === "string" && detailObj.commit.trim()
              ? detailObj.commit.trim()
              : typeof detailObj?.after === "string" &&
                  FULL_HEX_OID_RE.test(detailObj.after) &&
                  !ZERO_OID_RE.test(detailObj.after)
                ? detailObj.after.trim()
                : primaryKind === "branch-deleted" &&
                    typeof detailObj?.before === "string" &&
                    FULL_HEX_OID_RE.test(detailObj.before) &&
                    !ZERO_OID_RE.test(detailObj.before)
                  ? detailObj.before.trim()
                  : null;
    // Compact Overview rows show short SHAs for commits/tags/branches via the single-source
    // `shortCommit` formatter; PRs, issues, stacks, and releases already lead with `#N`,
    // `Stack #N`, or tag chips.
    const commitSha =
      (kind === "commit" || kind === "branch") && fullCommitOid ? fmtCommit(fullCommitOid) : null;
    if (!rowTitle && !entityRef && !refPill && !commitSha) {
      rowTitle = verbLabel;
    }

    const rawRelHref = safeRelativeHref(rec.href);
    const relHref =
      kind === "release" && rawRelHref === "/view/" ? "/view/#pulse-releases" : rawRelHref;
    const extHref = relHref ? null : safeHttpUrl(rec.href);

    const commentCount = nonNegativeInt(
      detailObj?.comments_count ??
        rec.comment_count ??
        (rowType === "update" ? countsObj.comments : null),
    );
    /** @type {string | null} */
    let conversationHref = null;
    if (
      commentCount > 0 &&
      relHref &&
      (subjectType === "pull-request" || subjectType === "issue")
    ) {
      const baseHref = relHref.split("#")[0];
      if (baseHref.startsWith("/pull/") || baseHref.startsWith("/issue/")) {
        conversationHref = `${baseHref}#conversation`;
      }
    }

    const associatedCount = Math.max(
      Array.isArray(rec.associated) ? rec.associated.length : 0,
      nonNegativeInt(rec.associated_count),
    );

    const normalizedActor = normalizeActorWithLookup(rec.actor, ghLookup, {
      commitOid: fullCommitOid,
    });
    const updatedAt = typeof rec.updated_at === "string" ? rec.updated_at : null;
    updatesMapped.push(
      Object.freeze({
        id: `${rowType}:${id}`,
        kind,
        eventKind: primaryKind,
        tier,
        icon: verbMeta.icon,
        verb,
        verbLabel,
        verbTone,
        entityRef,
        title: rowTitle,
        subtitle: null,
        refPill,
        refPlacement,
        commitSha,
        commentCount,
        conversationHref,
        associatedCount,
        actorName: normalizedActor.name,
        actorLogin: normalizedActor.login,
        avatarUrl: normalizedActor.avatarUrl,
        href: relHref ?? extHref,
        external: Boolean(extHref && !relHref),
        updatedAt,
        updatedEpoch: parseUtcEpochSeconds(updatedAt),
      }),
    );
  }
  return updatesMapped;
}

/**
 * Pure model describing every band of the `Repository Pulse` Overview panel from the shared
 * `"git-pulse"` projection, `"repo-metadata"` projection / canonical repository object, and
 * optional cached `"pulls"` collection.
 *
 * @param {unknown} pulseSnapshot
 * @param {unknown} metadataSnapshot
 * @param {{rows?: readonly unknown[]} | null | undefined} [pullsSnapshot]
 * @param {{
 *   isGithub?: boolean,
 *   repoContext?: Window["METABROWSER_REPOSITORY_CONTEXT"],
 *   rootFiles?: readonly string[],
 *   formatInteger?: (n: number) => string,
 *   shortCommit?: (commit: string) => string,
 *   nowMs?: number,
 *   pulseError?: unknown,
 *   metadataWork?: RefreshWork,
 *   metadataError?: unknown,
 *   pinStale?: boolean,
 *   githubContributorsSnapshot?: unknown,
 *   mergeOverviewTopContributors?: typeof import("./contributors-model.js").mergeOverviewTopContributors,
 *   updatesSnapshot?: unknown,
 *   commitBarsSnapshot?: unknown,
 *   commitGroups?: unknown,
 * }} [options]
 * @returns {RepoPulseDescription}
 */
export function describeRepoPulse(
  pulseSnapshot,
  metadataSnapshot,
  pullsSnapshot = null,
  options = {},
) {
  const fmt = options.formatInteger ?? fallbackFormatInteger;
  const fmtCommit =
    options.shortCommit ??
    (typeof window !== "undefined" && typeof window.metabrowser?.shortCommit === "function"
      ? window.metabrowser.shortCommit
      : (/** @type {string} */ value) => value);
  const isGithub = options.isGithub === true;
  const repoContext = options.repoContext ?? null;

  const pulse =
    pulseSnapshot && typeof pulseSnapshot === "object"
      ? /** @type {Record<string, unknown>} */ (pulseSnapshot)
      : null;
  const meta =
    metadataSnapshot && typeof metadataSnapshot === "object"
      ? /** @type {Record<string, unknown>} */ (metadataSnapshot)
      : null;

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

  // Metadata status notice and Cloud Status health derived from the shared Two-Tier Error UX
  // Grammar (`describeFolderGitHubState`). Never reads `last_refresh.message` into reader UI;
  // cache-compatibility failures stay inline even when stale standing or local Git data renders.
  const metaState = typeof meta?.state === "string" ? meta.state : standing ? "current" : "absent";
  const progress =
    pulse?.progress && typeof pulse.progress === "object"
      ? /** @type {Record<string, unknown>} */ (pulse.progress)
      : null;
  const progressState = typeof progress?.state === "string" ? progress.state : "";
  const rawTotals =
    pulse?.totals && typeof pulse.totals === "object"
      ? /** @type {Record<string, unknown>} */ (pulse.totals)
      : null;
  const localHasCommits =
    (typeof rawTotals?.commits_default === "number" && rawTotals.commits_default > 0) ||
    (typeof rawTotals?.commits_all === "number" && rawTotals.commits_all > 0);
  const hasLocalData = Boolean(
    pulse && pulse.is_repo !== false && progressState === "ready" && localHasCommits,
  );

  // What the standing's request is doing (`mb.refreshWork`): the only source of its
  // skeleton, its failure, and its hold.
  const metadataWork = options.metadataWork ?? null;
  const pinStale = options.pinStale === true;
  const metaGitHub = describeFolderGitHubState(meta, {
    isGithub,
    pinStale,
    hasLocalData,
    hasCachedData: Boolean(standing),
    error: metadataWork?.state === "failed" ? (options.metadataError ?? true) : null,
    hold: metadataWork?.hold ?? null,
    fallbackText: "Could not load GitHub repository metadata.",
    nowMs: options.nowMs,
  });

  // About & right rail model.
  const description =
    typeof standing?.description === "string" && standing.description.trim()
      ? standing.description.trim()
      : null;
  const homepageUrl = safeHttpUrl(standing?.homepage_url);
  const homepage = homepageUrl
    ? Object.freeze({ url: homepageUrl, label: formatHomepageLabel(homepageUrl) })
    : null;
  const topics = Array.isArray(standing?.topics)
    ? Object.freeze(
        standing.topics
          .filter((t) => typeof t === "string" && t.trim().length > 0)
          .map((t) => t.trim())
          .slice(0, 20),
      )
    : Object.freeze([]);
  /** @type {OverviewReleaseSummary[]} */
  const recentReleasesList = [];
  /** @type {Set<string>} */
  const seenReleaseTags = new Set();
  const rawMetaReleases = Array.isArray(meta?.releases) ? meta.releases : [];
  for (const rawRel of rawMetaReleases) {
    if (recentReleasesList.length >= OVERVIEW_RECENT_RELEASES) {
      break;
    }
    const parsed = parseOverviewRelease(rawRel);
    if (!parsed || seenReleaseTags.has(parsed.tagName)) {
      continue;
    }
    seenReleaseTags.add(parsed.tagName);
    recentReleasesList.push(parsed);
  }
  if (recentReleasesList.length === 0) {
    const fallbackLatest = parseOverviewRelease(standing?.latest_release);
    if (fallbackLatest) {
      recentReleasesList.push(fallbackLatest);
    }
  }
  const recentReleases = Object.freeze(recentReleasesList);
  const latestRelease = recentReleases[0] ?? null;
  const releasesTotal =
    typeof meta?.releases_total === "number" && Number.isFinite(meta.releases_total)
      ? Math.max(0, Math.trunc(meta.releases_total))
      : typeof standing?.releases_total === "number" && Number.isFinite(standing.releases_total)
        ? Math.max(0, Math.trunc(standing.releases_total))
        : null;
  const communityFiles = detectCommunityFiles(options.rootFiles);
  const hasRail = Boolean(recentReleases.length > 0 || communityFiles.length > 0);
  const about = Object.freeze({
    description,
    homepage,
    topics,
    releasesTotal,
    recentReleases,
    latestRelease,
    communityFiles,
    hasRail,
  });

  const emptyHistory = Object.freeze({
    defaultBranch: null,
    commitsDefault: null,
    commitsAll: null,
    showAllCommits: false,
    truncated: false,
    shallow: false,
    shallowSince: null,
    timeframe: null,
    latestCommit: null,
  });
  const emptyCadence = Object.freeze({
    unit: /** @type {import("./pulse-timeline-chart.js").TimelineBucketUnit} */ ("week"),
    bucketStep: 1,
    caption: describeBucketUnit("week", 1, "all"),
    maxCommits: 0,
    totalCommits: 0,
    buckets: Object.freeze([]),
    ticks: buildResponsiveAxisTicks([]),
  });
  const emptyCommitBars = describeCommitBarsChart(null, null, { windowKey: "all" });
  const metaPending = isGithub && !standing && !pinStale && metadataWork?.state === "in_flight";
  const metadataStatus = Object.freeze({
    state: metaState,
    pending: metaPending,
    showNotice: metaGitHub.notice.show,
    noticeText: metaGitHub.notice.message,
    actionLabel: metaGitHub.notice.actionLabel,
    ...(metaGitHub.notice.actionKind !== undefined
      ? { actionKind: metaGitHub.notice.actionKind }
      : {}),
    severity: metaGitHub.notice.severity,
    health: metaGitHub.health,
  });

  const updatesObj =
    options.updatesSnapshot && typeof options.updatesSnapshot === "object"
      ? /** @type {Record<string, unknown>} */ (options.updatesSnapshot)
      : null;
  const ghLookup = parseGitHubIdentityLookup(options.githubContributorsSnapshot);

  if ((pulse && pulse.is_repo === false) || updatesObj?.is_repo === false) {
    return Object.freeze({
      state: "not_repo",
      errorMessage: null,
      errorRetryable: false,
      metadataStatus,
      about,
      history: emptyHistory,
      counts: Object.freeze([]),
      activeBranches: Object.freeze([]),
      cadence: emptyCadence,
      commitBars: emptyCommitBars,
      topContributors: Object.freeze({ total: 0, rows: Object.freeze([]) }),
      recentActivity: Object.freeze({ total: 0, rows: Object.freeze([]) }),
    });
  }

  if ((!pulse || progressState === "indexing") && pinStale) {
    return Object.freeze({
      state: "error",
      errorMessage: "Another revision is now served. Reload the page to view repository pulse.",
      errorRetryable: false,
      metadataStatus,
      about,
      history: emptyHistory,
      counts: Object.freeze([]),
      activeBranches: Object.freeze([]),
      cadence: emptyCadence,
      commitBars: emptyCommitBars,
      topContributors: Object.freeze({ total: 0, rows: Object.freeze([]) }),
      recentActivity: Object.freeze({ total: 0, rows: Object.freeze([]) }),
    });
  }

  if ((!pulse || progressState === "indexing") && options.pulseError) {
    return Object.freeze({
      state: "error",
      errorMessage: "Could not load repository pulse.",
      errorRetryable: true,
      metadataStatus,
      about,
      history: emptyHistory,
      counts: Object.freeze([]),
      activeBranches: Object.freeze([]),
      cadence: emptyCadence,
      commitBars: emptyCommitBars,
      topContributors: Object.freeze({ total: 0, rows: Object.freeze([]) }),
      recentActivity: Object.freeze({ total: 0, rows: Object.freeze([]) }),
    });
  }

  if (!pulse || progressState === "indexing") {
    const earlyUpdates = mapUpdatesRowsToRecentActivity(
      options.updatesSnapshot,
      ghLookup,
      fmtCommit,
      fmt,
    );
    return Object.freeze({
      state: "loading",
      errorMessage: null,
      errorRetryable: false,
      metadataStatus,
      about,
      history: emptyHistory,
      counts: Object.freeze([]),
      activeBranches: Object.freeze([]),
      cadence: emptyCadence,
      commitBars: emptyCommitBars,
      topContributors: Object.freeze({ total: 0, rows: Object.freeze([]) }),
      recentActivity: Object.freeze({
        total: earlyUpdates.length,
        rows: Object.freeze(earlyUpdates),
      }),
    });
  }

  if (progressState === "failed") {
    const reason =
      typeof progress?.reason === "string" && progress.reason.trim()
        ? progress.reason.trim()
        : "Could not compute repository pulse.";
    return Object.freeze({
      state: "error",
      errorMessage: reason,
      errorRetryable: true,
      metadataStatus,
      about,
      history: emptyHistory,
      counts: Object.freeze([]),
      activeBranches: Object.freeze([]),
      cadence: emptyCadence,
      commitBars: emptyCommitBars,
      topContributors: Object.freeze({ total: 0, rows: Object.freeze([]) }),
      recentActivity: Object.freeze({ total: 0, rows: Object.freeze([]) }),
    });
  }

  const totals =
    pulse.totals && typeof pulse.totals === "object"
      ? /** @type {Record<string, unknown>} */ (pulse.totals)
      : {};
  const commitsDefault =
    typeof totals.commits_default === "number" && Number.isFinite(totals.commits_default)
      ? Math.max(0, Math.trunc(totals.commits_default))
      : 0;
  const commitsAll =
    typeof totals.commits_all === "number" && Number.isFinite(totals.commits_all)
      ? Math.max(0, Math.trunc(totals.commits_all))
      : commitsDefault;
  const branchesCount =
    typeof totals.branches === "number" && Number.isFinite(totals.branches)
      ? Math.max(0, Math.trunc(totals.branches))
      : 0;
  const tagsCount =
    typeof totals.tags === "number" && Number.isFinite(totals.tags)
      ? Math.max(0, Math.trunc(totals.tags))
      : 0;
  const contributorsTotal =
    typeof totals.contributors_total === "number" && Number.isFinite(totals.contributors_total)
      ? Math.max(0, Math.trunc(totals.contributors_total))
      : 0;

  const defaultBranch =
    typeof pulse.default_branch === "string" && pulse.default_branch.trim()
      ? pulse.default_branch.trim()
      : typeof pulse.served_ref === "string" && pulse.served_ref.trim()
        ? pulse.served_ref.trim()
        : null;
  const shallow = pulse.shallow === true;
  const rawShallowSince = typeof pulse.shallow_since === "string" ? pulse.shallow_since.trim() : "";
  const shallowSince = rawShallowSince ? rawShallowSince.slice(0, 10) : null;

  const tf =
    pulse.timeframe && typeof pulse.timeframe === "object"
      ? /** @type {Record<string, unknown>} */ (pulse.timeframe)
      : null;
  const timeframe = formatTimeframe(
    typeof tf?.first_commit_at === "string" ? tf.first_commit_at : null,
    typeof tf?.last_commit_at === "string" ? tf.last_commit_at : null,
  );

  let latestCommit = null;
  if (pulse.latest_commit && typeof pulse.latest_commit === "object") {
    const lc = /** @type {Record<string, unknown>} */ (pulse.latest_commit);
    const id = typeof lc.id === "string" ? lc.id.trim() : "";
    const href = safeRelativeHref(lc.href) ?? (id ? `/commit/${encodeURIComponent(id)}` : "");
    if (id && href) {
      const normalized = normalizeActorWithLookup(lc.actor, ghLookup, { commitOid: id });
      const updatedAt = typeof lc.updated_at === "string" ? lc.updated_at : null;
      const shortId = fmtCommit(id);
      latestCommit = Object.freeze({
        id,
        shortId,
        href,
        title: typeof lc.title === "string" && lc.title.trim() ? lc.title.trim() : shortId,
        updatedAt,
        updatedEpoch: parseUtcEpochSeconds(updatedAt),
        actorName: normalized.name,
        actorLogin: normalized.login,
        avatarUrl: normalized.avatarUrl,
      });
    }
  }

  const history = Object.freeze({
    defaultBranch,
    commitsDefault,
    commitsAll,
    showAllCommits: commitsAll !== commitsDefault,
    truncated: progress?.truncated === true,
    shallow,
    shallowSince,
    timeframe,
    latestCommit,
  });

  // Repository counts band (each dimension links straight to its peer tab/section).
  /** @type {RepoCountItem[]} */
  const counts = [];
  counts.push(
    Object.freeze({
      kind: "branches",
      count: branchesCount,
      label: branchesCount === 1 ? "branch" : "branches",
      href: "/view/#pulse-refs",
      external: false,
      action: "refs",
    }),
  );
  counts.push(
    Object.freeze({
      kind: "tags",
      count: tagsCount,
      label: tagsCount === 1 ? "tag" : "tags",
      href: "/view/#pulse-refs",
      external: false,
      action: "refs",
    }),
  );
  if (releasesTotal !== null) {
    counts.push(
      Object.freeze({
        kind: "releases",
        count: releasesTotal,
        label: releasesTotal === 1 ? "release" : "releases",
        href: "/view/#pulse-releases",
        external: false,
        action: "releases",
      }),
    );
  }
  const openPullsCount =
    typeof standing?.open_pull_requests === "number" && Number.isFinite(standing.open_pull_requests)
      ? Math.max(0, Math.trunc(standing.open_pull_requests))
      : null;
  if (isGithub && openPullsCount !== null) {
    let openReady = 0;
    let openFailing = 0;
    let hasReadiness = false;
    if (Array.isArray(pullsSnapshot?.rows)) {
      for (const raw of pullsSnapshot.rows) {
        if (!raw || typeof raw !== "object") {
          continue;
        }
        const rec = /** @type {Record<string, unknown>} */ (raw);
        const readinessObj =
          rec.readiness && typeof rec.readiness === "object"
            ? /** @type {Record<string, unknown>} */ (rec.readiness)
            : null;
        const verdict =
          typeof readinessObj?.verdict === "string"
            ? readinessObj.verdict
            : typeof rec.readiness === "string"
              ? rec.readiness
              : null;
        if (!verdict) {
          continue;
        }
        hasReadiness = true;
        if (verdict === "ready") {
          openReady += 1;
        } else if (verdict === "checks_failing" || verdict === "queue_failing") {
          openFailing += 1;
        }
      }
    }
    counts.push(
      Object.freeze({
        kind: "pulls",
        count: openPullsCount,
        label: openPullsCount === 1 ? "open pull request" : "open pull requests",
        href: "/pulls",
        external: false,
        action: "pulls",
        readyCount: hasReadiness ? openReady : null,
        failingCount: hasReadiness ? openFailing : null,
      }),
    );
  }
  if (
    isGithub &&
    standing?.has_issues_enabled !== false &&
    typeof standing?.open_issues === "number" &&
    Number.isFinite(standing.open_issues)
  ) {
    const openIssues = Math.max(0, Math.trunc(standing.open_issues));
    counts.push(
      Object.freeze({
        kind: "issues",
        count: openIssues,
        label: openIssues === 1 ? "open issue" : "open issues",
        href: "/issues",
        external: false,
        action: "issues",
      }),
    );
  }

  // Cadence sparkline buckets.
  const rawCadence =
    pulse.cadence && typeof pulse.cadence === "object"
      ? /** @type {Record<string, unknown>} */ (pulse.cadence)
      : null;
  const cadenceUnit = normalizeBucketUnit(rawCadence?.unit, "week");
  const rawBuckets = Array.isArray(rawCadence?.buckets) ? rawCadence.buckets : [];
  const cadenceBucketStep = inferBucketStep(cadenceUnit, rawBuckets, rawCadence?.bucket_step);
  let maxCommits = 0;
  let totalCadenceCommits = 0;
  for (const raw of rawBuckets) {
    if (raw && typeof raw === "object") {
      const c = Number(/** @type {Record<string, unknown>} */ (raw).commits) || 0;
      if (c > maxCommits) {
        maxCommits = c;
      }
      totalCadenceCommits += Math.max(0, Math.trunc(c));
    }
  }
  /** @type {CadenceBucketView[]} */
  const buckets = [];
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
      commits === 0 || maxCommits === 0
        ? 0
        : Math.max(10, Math.round((commits / maxCommits) * 100));
    const startEpoch = parseUtcEpochSeconds(start);
    const endEpoch = parseUtcEpochSeconds(end);
    const { tooltip } = formatBucketTooltip(startEpoch, endEpoch, {
      unit: cadenceUnit,
      bucketStep: cadenceBucketStep,
      commits,
      authors,
      fallbackSpan: start || "Bucket",
      formatInteger: fmt,
    });
    buckets.push(Object.freeze({ start, end, commits, authors, heightPct, tooltip }));
  }
  const frozenBuckets = Object.freeze(buckets);
  const cadenceTicks = buildResponsiveAxisTicks(frozenBuckets, {
    bucket: cadenceUnit,
    bucketStep: cadenceBucketStep,
  });
  const cadence = Object.freeze({
    unit: cadenceUnit,
    bucketStep: cadenceBucketStep,
    caption: describeBucketUnit(cadenceUnit, cadenceBucketStep, "all", frozenBuckets),
    maxCommits,
    totalCommits: totalCadenceCommits,
    buckets: frozenBuckets,
    ticks: cadenceTicks,
  });

  const pulseWindow = typeof pulse.window === "string" && pulse.window ? pulse.window : "all";
  const commitBars = describeCommitBarsChart(
    options.commitBarsSnapshot ?? null,
    options.commitGroups ?? null,
    {
      windowKey: pulseWindow,
      formatInteger: fmt,
      shortCommit: fmtCommit,
      githubContributorsSnapshot: options.githubContributorsSnapshot,
      allowPrLinks: isGithub,
    },
  );

  // Top Contributors digest (up to OVERVIEW_TOP_CONTRIBUTORS).
  const rawContributors = Array.isArray(pulse.top_contributors) ? pulse.top_contributors : [];
  /** @type {ContributorDigestRow[]} */
  let contributorRows = [];
  let adjustedContributorsTotal = contributorsTotal;

  if (
    typeof options.mergeOverviewTopContributors === "function" &&
    options.githubContributorsSnapshot !== undefined &&
    options.githubContributorsSnapshot !== null
  ) {
    const mergedTop = options.mergeOverviewTopContributors(
      rawContributors,
      options.githubContributorsSnapshot,
      {
        limit: OVERVIEW_TOP_CONTRIBUTORS,
        totalCommits: commitsDefault > 0 ? commitsDefault : commitsAll,
      },
    );
    contributorRows = [...mergedTop.rows];
    adjustedContributorsTotal = Math.max(
      contributorRows.length,
      contributorsTotal - mergedTop.mergedDuplicates,
    );
  } else {
    /**
     * @type {Map<string, {
     *   id: string,
     *   name: string,
     *   login: string | null,
     *   avatarUrl: string | null,
     *   isBot: boolean,
     *   commits: number,
     *   shareSum: number,
     *   hasShare: boolean,
     *   lastActiveAt: string | null,
     *   lastActiveEpoch: number | null,
     *   href: string,
     * }>}
     */
    const grouped = new Map();
    let validRawCount = 0;
    for (let i = 0; i < rawContributors.length; i += 1) {
      const raw = rawContributors[i];
      if (!raw || typeof raw !== "object") {
        continue;
      }
      validRawCount += 1;
      const rec = /** @type {Record<string, unknown>} */ (raw);
      const rawId = typeof rec.id === "string" && rec.id ? rec.id : `contrib-${i}`;
      const sampleOid =
        typeof rec.sample_commit_oid === "string" && rec.sample_commit_oid.trim()
          ? rec.sample_commit_oid.trim()
          : null;
      const normalized = normalizeActorWithLookup(rec.actor, ghLookup, {
        gitId: rawId,
        commitOid: sampleOid,
      });
      const id = normalized.id ?? rawId;
      const key = normalized.login ? `gh:${normalized.login.toLowerCase()}` : id.toLowerCase();
      const name =
        normalized.name ??
        (typeof rec.title === "string" && rec.title.trim() ? rec.title.trim() : "Contributor");
      const login = normalized.login;
      const avatarUrl = normalized.avatarUrl;
      const isBot = rec.is_bot === true || normalized.isBot;
      const commits = Math.max(0, Math.trunc(Number(rec.commits) || 0));
      const hasShare = typeof rec.share === "number" && Number.isFinite(rec.share);
      const share = hasShare ? /** @type {number} */ (rec.share) : 0;
      const lastActiveAt =
        typeof rec.last_commit_at === "string"
          ? rec.last_commit_at
          : typeof rec.updated_at === "string"
            ? rec.updated_at
            : null;
      const lastActiveEpoch = parseUtcEpochSeconds(lastActiveAt);
      const href = normalized.login
        ? `/view/#contributor=${encodeURIComponent(id)}`
        : (safeRelativeHref(rec.href) ?? `/view/#contributor=${encodeURIComponent(id)}`);
      const existing = grouped.get(key);
      if (existing) {
        existing.commits += commits;
        existing.isBot = existing.isBot || isBot;
        if (hasShare) {
          existing.shareSum += share;
          existing.hasShare = true;
        }
        if (!existing.avatarUrl && avatarUrl) {
          existing.avatarUrl = avatarUrl;
        }
        if (!existing.login && login) {
          existing.login = login;
          existing.id = id;
          existing.href = href;
        }
        if (
          lastActiveEpoch !== null &&
          (existing.lastActiveEpoch === null || lastActiveEpoch > existing.lastActiveEpoch)
        ) {
          existing.lastActiveAt = lastActiveAt;
          existing.lastActiveEpoch = lastActiveEpoch;
        }
      } else {
        grouped.set(key, {
          id,
          name,
          login,
          avatarUrl,
          isBot,
          commits,
          shareSum: share,
          hasShare,
          lastActiveAt,
          lastActiveEpoch,
          href,
        });
      }
    }
    const mergedAll = [...grouped.values()];
    mergedAll.sort((a, b) => {
      if (b.commits !== a.commits) {
        return b.commits - a.commits;
      }
      const ea = a.lastActiveEpoch ?? -1;
      const eb = b.lastActiveEpoch ?? -1;
      if (eb !== ea) {
        return eb - ea;
      }
      return a.id.localeCompare(b.id);
    });
    const topMerged = mergedAll.slice(0, OVERVIEW_TOP_CONTRIBUTORS);
    const totalScopeCommits = commitsDefault > 0 ? commitsDefault : commitsAll;
    let maxContribCommits = 0;
    for (const row of topMerged) {
      if (row.commits > maxContribCommits) {
        maxContribCommits = row.commits;
      }
    }
    for (const row of topMerged) {
      const shareRatio = row.hasShare
        ? row.shareSum
        : totalScopeCommits > 0
          ? row.commits / totalScopeCommits
          : 0;
      const sharePct = Math.min(100, Math.round(shareRatio * 100));
      const barPct =
        row.commits === 0 || maxContribCommits === 0
          ? 0
          : Math.max(6, Math.round((row.commits / maxContribCommits) * 100));
      contributorRows.push(
        Object.freeze({
          id: row.id,
          name: row.name,
          login: row.login,
          avatarUrl: row.avatarUrl,
          isBot: row.isBot,
          commits: row.commits,
          sharePct,
          barPct,
          lastActiveAt: row.lastActiveAt,
          lastActiveEpoch: row.lastActiveEpoch,
          href: row.href,
        }),
      );
    }
    const mergedDuplicates = Math.max(0, validRawCount - mergedAll.length);
    const dedupedTotals = deduplicateContributorTotals(
      { active: contributorsTotal, total: contributorsTotal },
      rawContributors,
      options.githubContributorsSnapshot,
    );
    adjustedContributorsTotal = Math.max(
      contributorRows.length,
      Math.min(dedupedTotals.total, Math.max(0, contributorsTotal - mergedDuplicates)),
    );
  }

  // Recent Activity digest (up to OVERVIEW_RECENT_ITEMS): prefer the shared `/api/updates`
  // projection when populated; fall back to local pulse + cached open PRs + latest release for
  // zero-CLS first paint and offline/standalone compatibility.
  const updatesMapped = mapUpdatesRowsToRecentActivity(
    options.updatesSnapshot,
    ghLookup,
    fmtCommit,
    fmt,
  );

  /** @type {RecentActivityRow[]} */
  const activityCandidates = [];
  /** @type {Set<string>} */
  const seenActivityKeys = new Set();

  if (updatesMapped.length === 0 && latestCommit) {
    seenActivityKeys.add(`commit:${latestCommit.id}`);
    const commitVerb = describeEventVerb("commit");
    const defaultPill = defaultBranch ? buildPulseRefPill(defaultBranch, "local") : null;
    activityCandidates.push(
      Object.freeze({
        id: `commit:${latestCommit.id}`,
        kind: "commit",
        eventKind: "commit",
        tier: commitVerb.tier,
        icon: commitVerb.icon,
        verb: commitVerb.verb,
        verbLabel: commitVerb.badge,
        verbTone: commitVerb.tone,
        entityRef: null,
        title: latestCommit.title,
        subtitle: defaultBranch
          ? `${defaultBranch} · ${latestCommit.shortId}`
          : latestCommit.shortId,
        refPill: defaultPill,
        refPlacement: defaultPill ? "trail" : null,
        commitSha: latestCommit.shortId,
        commentCount: 0,
        conversationHref: null,
        associatedCount: 0,
        actorName: latestCommit.actorName,
        actorLogin: latestCommit.actorLogin,
        avatarUrl: latestCommit.avatarUrl,
        href: latestCommit.href,
        external: false,
        updatedAt: latestCommit.updatedAt,
        updatedEpoch: latestCommit.updatedEpoch,
      }),
    );
  }

  const rawPullRows =
    updatesMapped.length === 0 && Array.isArray(pullsSnapshot?.rows) ? pullsSnapshot.rows : [];
  for (const raw of rawPullRows.slice(0, OVERVIEW_RECENT_ITEMS)) {
    if (!raw || typeof raw !== "object") {
      continue;
    }
    const rec = /** @type {Record<string, unknown>} */ (raw);
    const id = typeof rec.id === "string" ? rec.id : String(rec.number ?? "");
    const title = typeof rec.title === "string" ? rec.title.trim() : "";
    const href = safeRelativeHref(rec.href);
    if (!id || !title || !href) {
      continue;
    }
    const key = `pull:${id}`;
    if (seenActivityKeys.has(key)) {
      continue;
    }
    seenActivityKeys.add(key);
    const normalizedPullActor = normalizeActorWithLookup(rec.actor, ghLookup);
    const updatedAt = typeof rec.updated_at === "string" ? rec.updated_at : null;
    const rawState = typeof rec.state === "string" ? rec.state.toLowerCase() : "";
    const pullEventKind =
      rawState === "merged" ? "merged" : rawState === "closed" ? "closed" : "opened";
    const pullVerb = describeEventVerb(pullEventKind, {
      draft: rawState === "draft" || rec.draft === true,
    });
    const pullNum = positiveInt(rec.number ?? id);
    const pullCommentCount = nonNegativeInt(rec.comments_count ?? rec.comment_count);
    activityCandidates.push(
      Object.freeze({
        id: key,
        kind: "pull",
        eventKind: pullEventKind,
        tier: pullVerb.tier,
        icon: pullVerb.icon,
        verb: pullVerb.verb,
        verbLabel: pullVerb.badge,
        verbTone: pullVerb.tone,
        entityRef: pullNum !== null ? `#${fmt(pullNum)}` : `#${id}`,
        title,
        subtitle: `#${id}`,
        refPill: null,
        refPlacement: null,
        commitSha: null,
        commentCount: pullCommentCount,
        conversationHref:
          pullCommentCount > 0 && href.startsWith("/pull/")
            ? `${href.split("#")[0]}#conversation`
            : null,
        associatedCount: 0,
        actorName: normalizedPullActor.name,
        actorLogin: normalizedPullActor.login,
        avatarUrl: normalizedPullActor.avatarUrl,
        href,
        external: false,
        updatedAt,
        updatedEpoch: parseUtcEpochSeconds(updatedAt),
      }),
    );
  }

  if (updatesMapped.length === 0 && latestRelease) {
    const key = `release:${latestRelease.tagName}`;
    if (!seenActivityKeys.has(key)) {
      seenActivityKeys.add(key);
      const releaseVerb = describeEventVerb("release", {
        is_prerelease: latestRelease.isPrerelease,
      });
      const releasePill = buildPulseRefPill(latestRelease.tagName, "tag");
      activityCandidates.push(
        Object.freeze({
          id: key,
          kind: "release",
          eventKind: "release",
          tier: releaseVerb.tier,
          icon: releaseVerb.icon,
          verb: releaseVerb.verb,
          verbLabel: releaseVerb.badge,
          verbTone: releaseVerb.tone,
          entityRef: null,
          title: latestRelease.title !== latestRelease.tagName ? latestRelease.title : "",
          subtitle: latestRelease.isPrerelease ? "Pre-release" : "Release",
          refPill: releasePill,
          refPlacement: releasePill ? "lead" : null,
          commitSha: null,
          commentCount: 0,
          conversationHref: null,
          associatedCount: 0,
          actorName: null,
          actorLogin: null,
          avatarUrl: null,
          href: "/view/#pulse-releases",
          external: false,
          updatedAt: latestRelease.publishedAt,
          updatedEpoch: latestRelease.publishedEpoch,
        }),
      );
    }
  }

  const rawBranches =
    updatesMapped.length === 0 && Array.isArray(pulse.active_branches) ? pulse.active_branches : [];
  for (const raw of rawBranches) {
    if (!raw || typeof raw !== "object") {
      continue;
    }
    const rec = /** @type {Record<string, unknown>} */ (raw);
    const name = typeof rec.name === "string" ? rec.name.trim() : "";
    const oid = typeof rec.oid === "string" ? rec.oid.trim() : "";
    if (!name || !oid) {
      continue;
    }
    if (latestCommit && oid === latestCommit.id && rec.is_default === true) {
      continue;
    }
    const key = `branch:${name}:${oid}`;
    if (seenActivityKeys.has(key)) {
      continue;
    }
    seenActivityKeys.add(key);
    const updatedAt = typeof rec.updated_at === "string" ? rec.updated_at : null;
    const branchVerb = describeEventVerb("ref-moved");
    const branchPill = buildPulseRefPill(name, "local");
    activityCandidates.push(
      Object.freeze({
        id: key,
        kind: "branch",
        eventKind: "ref-moved",
        tier: branchVerb.tier,
        icon: branchVerb.icon,
        verb: branchVerb.verb,
        verbLabel: branchVerb.badge,
        verbTone: branchVerb.tone,
        entityRef: null,
        title: "",
        subtitle: fmtCommit(oid),
        refPill: branchPill,
        refPlacement: branchPill ? "lead" : null,
        commitSha: fmtCommit(oid),
        commentCount: 0,
        conversationHref: null,
        associatedCount: 0,
        actorName: null,
        actorLogin: null,
        avatarUrl: null,
        href: `/commit/${encodeURIComponent(oid)}`,
        external: false,
        updatedAt,
        updatedEpoch: parseUtcEpochSeconds(updatedAt),
      }),
    );
  }

  const recentRows =
    updatesMapped.length > 0
      ? Object.freeze(updatesMapped.slice(0, OVERVIEW_RECENT_ITEMS))
      : Object.freeze(selectOverviewEvents(activityCandidates, { limit: OVERVIEW_RECENT_ITEMS }));

  const rawPulseBranches = Array.isArray(pulse.active_branches) ? pulse.active_branches : [];
  /** @type {ActiveBranchSummary[]} */
  const activeBranches = [];
  for (const raw of rawPulseBranches) {
    if (activeBranches.length >= OVERVIEW_ACTIVE_BRANCHES) {
      break;
    }
    if (!raw || typeof raw !== "object") {
      continue;
    }
    const rec = /** @type {Record<string, unknown>} */ (raw);
    const name = typeof rec.name === "string" ? rec.name.trim() : "";
    const oid = typeof rec.oid === "string" ? rec.oid.trim() : "";
    if (!name || !oid) {
      continue;
    }
    const updatedAt = typeof rec.updated_at === "string" ? rec.updated_at : null;
    activeBranches.push(
      Object.freeze({
        name,
        oid,
        shortId: fmtCommit(oid),
        href: "/view/#pulse-refs",
        isDefault: rec.is_default === true || (defaultBranch !== null && name === defaultBranch),
        updatedAt,
        updatedEpoch: parseUtcEpochSeconds(updatedAt),
      }),
    );
  }

  const state = commitsDefault === 0 && commitsAll === 0 ? "empty" : "ready";
  return Object.freeze({
    state,
    errorMessage: null,
    errorRetryable: false,
    metadataStatus,
    about,
    history,
    counts: Object.freeze(counts),
    activeBranches: Object.freeze(activeBranches),
    cadence,
    commitBars,
    topContributors: Object.freeze({
      total: adjustedContributorsTotal,
      rows: Object.freeze(contributorRows),
    }),
    recentActivity: Object.freeze({
      total: recentRows.length,
      rows: recentRows,
    }),
  });
}

/**
 * Switch to a main navigation tab (`git`, `pulls`, or `issues`) or open an internal route cleanly.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {"git" | "pulls" | "issues"} tabId
 * @param {string | null} fallbackHref
 */
function openMainSurface(mb, tabId, fallbackHref) {
  if (fallbackHref && typeof mb.navigation?.openRoute === "function") {
    if (mb.navigation.openRoute(fallbackHref)) {
      return;
    }
  }
  const btn = document.querySelector(`.nav-tab-bar .tab-btn[data-tab="${tabId}"]`);
  if (btn instanceof HTMLElement) {
    btn.click();
  }
}

/** @param {MouseEvent} mouse @returns {boolean} */
function isPlainPrimaryClick(mouse) {
  return (
    !mouse.defaultPrevented &&
    mouse.button === 0 &&
    !mouse.metaKey &&
    !mouse.ctrlKey &&
    !mouse.shiftKey &&
    !mouse.altKey
  );
}

/**
 * Mount the `Pulse Overview` (`repo.pulse`, `data-section="pulse-overview"`) panel into *container*.
 *
 * Projects `Pulse` (`L`): About strip + wide-pane 15 rem right rail (with recent releases
 * and ages), shared KPI tally strip, compact stacked per-commit or bucketed commit timeline,
 * and concise Top Contributors and Branches summary. Recent activity renders in its own
 * sibling panel (`repo.recent-activity`, `mountRepoRecentActivityPanel`).
 *
 * @param {HTMLElement} container
 * @param {{path?: string, raw?: unknown}} context
 * @param {{root?: boolean, isGithub?: boolean}} data
 * @param {MetabrowserPublicSdk} mb
 * @param {{signal?: AbortSignal}} [options]
 */
export function mountRepoPulsePanel(container, context, data, mb, options = {}) {
  const doc = container.ownerDocument ?? document;
  container.classList.add("repo-pulse-body");
  const isGithub = data?.isGithub === true;
  const isRootPath = (context?.path || "") === "";

  const mainEl = doc.createElement("div");
  mainEl.className = "repo-pulse-main";
  const railEl = doc.createElement("aside");
  railEl.className = "repo-pulse-rail";
  railEl.setAttribute("aria-label", "Repository details");
  railEl.hidden = true;

  // Persistent child regions inside `mainEl` so repaints patch in place and keep avatar <img> nodes.
  const noticeSlot = doc.createElement("div");
  noticeSlot.className = "repo-pulse-notice-slot";
  noticeSlot.hidden = true;

  const historyEl = doc.createElement("div");
  historyEl.className = "repo-pulse-history";

  const digestEl = doc.createElement("div");
  digestEl.className = "repo-pulse-digest";
  digestEl.hidden = true;

  const contributorsCol = doc.createElement("div");
  contributorsCol.className = "repo-pulse-col repo-pulse-contributors";
  const contributorsColHead = doc.createElement("div");
  contributorsColHead.className = "section-heading-row repo-pulse-col-head";
  const contributorsHeading = doc.createElement("h3");
  contributorsHeading.className = "section-heading repo-pulse-col-heading";
  const allContributorsLink = doc.createElement("a");
  allContributorsLink.className = "repo-pulse-col-action repo-pulse-all-contributors";
  allContributorsLink.setAttribute("href", "/view/#contributors");
  allContributorsLink.textContent = "All contributors";
  allContributorsLink.addEventListener("click", (event) => {
    const mouse = /** @type {MouseEvent} */ (event);
    if (!isPlainPrimaryClick(mouse)) {
      return;
    }
    if (typeof mb.navigation?.open === "function") {
      mouse.preventDefault();
      void mb.navigation.open({ path: "" }, { viewId: "contributors" });
    }
  });
  contributorsColHead.append(contributorsHeading, allContributorsLink);
  const contributorsList = doc.createElement("ul");
  contributorsList.className = "repo-pulse-list repo-pulse-contributors-list";
  contributorsCol.append(contributorsColHead, contributorsList);

  const branchesCol = doc.createElement("div");
  branchesCol.className = "repo-pulse-col repo-pulse-branches";
  branchesCol.hidden = true;
  const branchesColHead = doc.createElement("div");
  branchesColHead.className = "section-heading-row repo-pulse-col-head";
  const branchesHeading = doc.createElement("h3");
  branchesHeading.className = "section-heading repo-pulse-col-heading";
  const allBranchesLink = doc.createElement("a");
  allBranchesLink.className = "repo-pulse-col-action repo-pulse-all-branches";
  allBranchesLink.setAttribute("href", "/view/#pulse-refs");
  allBranchesLink.textContent = "All branches";
  allBranchesLink.addEventListener("click", (event) => {
    const mouse = /** @type {MouseEvent} */ (event);
    if (!isPlainPrimaryClick(mouse)) {
      return;
    }
    if (typeof mb.navigation?.open === "function") {
      mouse.preventDefault();
      void mb.navigation.open({ path: "", fragment: "pulse-refs" }, { viewId: "pulse" });
    }
  });
  branchesColHead.append(branchesHeading, allBranchesLink);
  const branchesList = doc.createElement("ul");
  branchesList.className = "repo-pulse-list repo-pulse-branches-list";
  branchesCol.append(branchesColHead, branchesList);

  digestEl.append(contributorsCol, branchesCol);
  mainEl.append(noticeSlot, historyEl, digestEl);
  container.replaceChildren(mainEl, railEl);

  const pulseHandle = mb.objects.projection({
    name: "git-pulse",
    params: { window: "all", scope: "default", include_churn: "0", sync: "0" },
  });
  const metadataHandle = isGithub ? mb.objects.projection({ name: "repo-metadata" }) : null;
  const githubContributorsHandle = isGithub
    ? mb.objects.projection({ name: "github-contributors" })
    : null;

  /**
   * Lazily load `contributors-model.js` ONLY when mounting on a GitHub repository root so plain
   * folders, subfolders, and local-only Git repositories never fetch `contributors-*.js`.
   *
   * @type {typeof import("./contributors-model.js") | null}
   */
  let contributorsModel = null;
  /**
   * The panel's standing ask for its top contributors' GitHub identities, once the model
   * that words it has loaded.
   *
   * @type {ReturnType<typeof import("./contributors-model.js").createIdentityAsk> | null}
   */
  let identityAsk = null;
  // Whether Overview is the tab in view, which decides how the rows are asked about: a
  // panel kept behind another tab asks from the share for work nobody is looking at. The
  // active-view subscription below says so at once, before anything is asked, and says of
  // a tab the shell never marked as the one in front that it is not in view. This first
  // value only keeps that first report from counting as coming into view.
  let inView = true;
  if (isGithub) {
    void import("./contributors-model.js")
      .then((mod) => {
        if (disposed) {
          return;
        }
        contributorsModel = mod;
        if (githubContributorsHandle) {
          identityAsk = mod.createIdentityAsk(githubContributorsHandle, mb, { revisit: repaint });
        }
        repaint();
      })
      .catch(() => {});
  }

  /** @type {MetabrowserProjectionHandle | null} */
  let commitBarsHandle = null;
  /** @type {() => void} */
  let unsubCommitBars = () => {};
  let lastAutoCommitBarsRevision = mb.objects.scope().revision;

  function ensureCommitBarsHandle() {
    if (commitBarsHandle || disposed) {
      return;
    }
    try {
      commitBarsHandle = mb.objects.projection({
        name: "git-pulse-commits",
        params: { window: "all", scope: "default", sync: "0" },
      });
      lastAutoCommitBarsRevision = mb.objects.scope().revision;
      unsubCommitBars = commitBarsHandle.subscribe(repaint);
    } catch {
      commitBarsHandle = null;
    }
  }

  function releaseCommitBarsHandle() {
    unsubCommitBars();
    unsubCommitBars = () => {};
    commitBarsHandle?.release();
    commitBarsHandle = null;
  }

  /** @type {MetabrowserCollectionHandle | null} */
  let pullsHandle = null;
  if (isGithub) {
    try {
      pullsHandle = mb.objects.collection({ name: "pulls", params: { state: "open" } });
    } catch {
      // GitHub pulls collection registers only when the GitHub plugin initializes; safe to skip.
      pullsHandle = null;
    }
  }

  /**
   * Preserved contributor row DOM cache so async repaints never recreate unchanged avatar
   * `<img>` elements ("A Repaint Keeps Its Images").
   *
   * @type {Map<string, import("./pulse-digest-rows.js").TopContributorDomEntry>}
   */
  const contributorCache = new Map();

  let disposed = false;
  const healthReporter = createFolderHealthReporter(mb, "folder.overview");
  const paintMetadataNotice = createGitHubNoticePainter(
    noticeSlot,
    "notice repo-pulse-notice",
    mb.savedGitHubData,
  );
  let lastRailSig = "";
  let lastHistorySig = "";
  let lastContributorsSig = "";
  let lastBranchesSig = "";
  /** @type {() => void} */
  let resolveInitial = () => {};
  const initialSettled = new Promise((resolve) => {
    resolveInitial = () => resolve(undefined);
  });

  /** @returns {readonly string[]} */
  function currentRootFiles() {
    const files = mb.fileCatalog?.snapshot?.()?.files;
    if (!Array.isArray(files)) {
      return [];
    }
    /** @type {string[]} */
    const out = [];
    for (const file of files) {
      if (file && typeof file.path === "string") {
        if (!file.path.includes("/") || file.path.toLowerCase().startsWith(".github/")) {
          out.push(file.path);
        }
      }
    }
    return out;
  }

  /** @param {RepoPulseDescription["metadataStatus"]} status */
  function paintNotice(status) {
    paintMetadataNotice(
      {
        show: status.showNotice,
        severity: status.severity,
        message: status.noticeText,
        actionLabel: status.actionLabel,
        actionKind: status.actionKind,
      },
      metadataHandle === null ? null : () => metadataHandle.refresh(),
    );
  }

  /**
   * @param {RepoPulseDescription["about"]} about
   */
  function paintRail(about) {
    const railSig = JSON.stringify({
      releasesTotal: about.releasesTotal,
      recentReleases: about.recentReleases,
      communityFiles: about.communityFiles,
    });
    if (railSig === lastRailSig) {
      return;
    }
    lastRailSig = railSig;
    if (!about.hasRail) {
      railEl.replaceChildren();
      railEl.hidden = true;
      return;
    }

    /** @type {Node[]} */
    const railNodes = [];
    if (about.recentReleases.length > 0) {
      /** @param {Event} event */
      const openPulseReleases = (event) => {
        const mouse = /** @type {MouseEvent} */ (event);
        if (!isPlainPrimaryClick(mouse)) {
          return;
        }
        if (typeof mb.navigation?.open === "function") {
          mouse.preventDefault();
          void mb.navigation.open({ path: "", fragment: "pulse-releases" }, { viewId: "pulse" });
        }
      };

      const section = doc.createElement("div");
      section.className = "repo-pulse-rail-group repo-pulse-rail-releases";

      const head = doc.createElement("div");
      head.className = "section-heading-row repo-pulse-rail-releases-head";
      const label = doc.createElement("h3");
      label.className = "section-heading repo-pulse-rail-label";
      label.innerHTML = headingTallyHtml(
        "Releases",
        about.releasesTotal !== null && about.releasesTotal > 0
          ? mb.formatInteger(about.releasesTotal)
          : null,
        "Total",
      );
      const allLink = doc.createElement("a");
      allLink.className = "repo-pulse-rail-link repo-pulse-all-releases";
      allLink.setAttribute("href", "/view/#pulse-releases");
      allLink.textContent = "All releases";
      allLink.addEventListener("click", openPulseReleases);
      head.append(label, allLink);

      const list = doc.createElement("ul");
      list.className = "repo-pulse-rail-releases-list";
      for (const rel of about.recentReleases) {
        const li = doc.createElement("li");
        li.className = "repo-pulse-rail-release-item";
        const link = doc.createElement("a");
        link.className = "repo-pulse-rail-release-link";
        link.setAttribute("href", "/view/#pulse-releases");
        const tipTitle =
          rel.title && rel.title !== rel.tagName
            ? rel.isPrerelease
              ? `${rel.title} (Pre-release)`
              : rel.title
            : rel.isPrerelease
              ? `${rel.tagName} (Pre-release)`
              : null;
        if (tipTitle) {
          link.setAttribute("data-tip-text", tipTitle);
        }
        link.addEventListener("click", openPulseReleases);

        const tagSlot = doc.createElement("span");
        tagSlot.className = "repo-pulse-rail-release-tag";
        tagSlot.append(
          createStaticRefChip(mb, doc, {
            name: rel.tagName,
            label: rel.tagName,
            kind: "tag",
          }),
        );
        const ageSlot = doc.createElement("span");
        ageSlot.className = "repo-pulse-rail-release-age";
        if (rel.publishedEpoch !== null) {
          ageSlot.append(
            mb.ageLabel(rel.publishedEpoch, {
              style: "relative",
              tip: exactTimestampTip(mb, rel.publishedEpoch),
            }),
          );
        }
        link.append(tagSlot, ageSlot);
        li.append(link);
        list.append(li);
      }

      section.append(head, list);
      railNodes.push(section);
    }
    if (about.communityFiles.length > 0) {
      const section = doc.createElement("div");
      section.className = "repo-pulse-rail-group repo-pulse-community";
      for (const file of about.communityFiles) {
        const link = doc.createElement("a");
        link.className = "repo-pulse-rail-link repo-pulse-community-link";
        link.setAttribute("href", file.href);
        link.textContent = file.label;
        link.addEventListener("click", (event) => {
          const mouse = /** @type {MouseEvent} */ (event);
          if (
            mouse.defaultPrevented ||
            mouse.button !== 0 ||
            mouse.metaKey ||
            mouse.ctrlKey ||
            mouse.shiftKey ||
            mouse.altKey
          ) {
            return;
          }
          if (typeof mb.navigation?.open === "function") {
            mouse.preventDefault();
            void mb.navigation.open({ path: file.path });
          }
        });
        section.append(link);
      }
      railNodes.push(section);
    }
    railEl.replaceChildren(...railNodes);
    railEl.hidden = false;
  }

  /** @param {RepoPulseDescription} desc */
  function paintHistoryAndCadence(desc) {
    const sig =
      desc.state === "loading"
        ? "loading"
        : JSON.stringify({
            state: desc.state,
            errorMessage: desc.errorMessage,
            errorRetryable: desc.errorRetryable,
            history: desc.history,
            counts: desc.counts,
            contributorsTotal: desc.topContributors.total,
            cadence: desc.cadence,
            commitBars: desc.commitBars,
          });
    if (sig === lastHistorySig) {
      return;
    }
    lastHistorySig = sig;

    if (desc.state === "loading") {
      const loading = mb.createLoadingProgress("missing", "Loading repository pulse");
      loading.classList.add("repo-pulse-loading");
      historyEl.replaceChildren(loading);
      return;
    }
    if (desc.state === "error") {
      const alert = doc.createElement("div");
      alert.className = "notice repo-pulse-error";
      alert.setAttribute("data-severity", "error");
      alert.setAttribute("role", "alert");
      const msg = doc.createElement("span");
      msg.textContent = desc.errorMessage ?? "Could not compute repository pulse.";
      alert.append(msg);
      if (desc.errorRetryable) {
        const retry = doc.createElement("button");
        retry.type = "button";
        retry.className = "btn";
        retry.textContent = "Retry";
        retry.addEventListener("click", () => {
          void pulseHandle.refresh().catch(() => {});
        });
        alert.append(retry);
      }
      historyEl.replaceChildren(alert);
      return;
    }
    if (desc.state === "empty") {
      const empty = doc.createElement("p");
      empty.className = "repo-pulse-empty";
      empty.textContent = "No commits yet in this repository.";
      historyEl.replaceChildren(empty);
      return;
    }

    /** @type {Node[]} */
    const blocks = [];

    // Shared compact KPI tally strip (`pulse-kpi-strip.js`): exact same calm hairline cards
    // as Activity Band 1, with distinct tallies navigating straight to their peer tab/section.
    const countsByKind = new Map(desc.counts.map((item) => [item.kind, item]));
    const defaultCount = desc.history.commitsDefault ?? 0;
    const commitWord = defaultCount === 1 ? "commit" : "commits";
    /** @type {import("./pulse-kpi-strip.js").PulseKpiItem[]} */
    const kpiItems = [];

    // 1. Commits KPI -> Commits (`H`)
    const commitsTipParts = [
      `${mb.formatInteger(defaultCount)} ${commitWord}`,
      ...(desc.history.defaultBranch ? [`on ${desc.history.defaultBranch}`] : []),
    ];
    if (desc.history.showAllCommits && desc.history.commitsAll !== null) {
      commitsTipParts.push(`(${mb.formatInteger(desc.history.commitsAll)} across all branches)`);
    }
    kpiItems.push({
      key: "commits",
      label: "Commits",
      className: "repo-pulse-commits-btn",
      primaryNodes: mb.countPartsNodes([{ number: mb.formatInteger(defaultCount) }]),
      secondaryNodes:
        desc.history.showAllCommits && desc.history.commitsAll !== null
          ? mb.countPartsNodes([
              { number: mb.formatInteger(desc.history.commitsAll) },
              " all branches",
            ])
          : desc.history.defaultBranch
            ? [doc.createTextNode(desc.history.defaultBranch)]
            : [],
      href: desc.history.latestCommit?.href ?? null,
      onClick: () => openMainSurface(mb, "git", desc.history.latestCommit?.href ?? null),
      tip: commitsTipParts.join(" "),
    });

    // 2. Contributors KPI -> Contributors (`C`)
    kpiItems.push({
      key: "contributors",
      label: "Contributors",
      className: "repo-pulse-count-contributors",
      primaryNodes: mb.countPartsNodes([{ number: mb.formatInteger(desc.topContributors.total) }]),
      href: "/view/#contributors",
      onClick: () => {
        if (typeof mb.navigation?.open === "function") {
          void mb.navigation.open({ path: "" }, { viewId: "contributors" });
        }
      },
    });

    // 3. Pulls KPI (GitHub) -> Pulls (`P`), with optional readiness tally when cached
    const pullsCount = countsByKind.get("pulls");
    if (pullsCount) {
      /** @type {Array<Node | string>} */
      const pullsSub = [];
      if (typeof pullsCount.readyCount === "number" && pullsCount.readyCount > 0) {
        pullsSub.push(
          ...mb.countPartsNodes([{ number: mb.formatInteger(pullsCount.readyCount) }, " ready"]),
        );
      }
      if (typeof pullsCount.failingCount === "number" && pullsCount.failingCount > 0) {
        if (pullsSub.length > 0) {
          pullsSub.push(...mb.countPartsNodes([" ", { separator: "·", spoken: ", " }, " "]));
        }
        pullsSub.push(
          ...mb.countPartsNodes([
            { number: mb.formatInteger(pullsCount.failingCount) },
            " failing",
          ]),
        );
      }
      kpiItems.push({
        key: "pulls",
        label: "Pulls",
        className: "repo-pulse-count-pulls",
        primaryNodes: mb.countPartsNodes([{ number: mb.formatInteger(pullsCount.count) }, " open"]),
        secondaryNodes: pullsSub,
        href: pullsCount.href,
        onClick: () => openMainSurface(mb, "pulls", pullsCount.href),
      });
    }

    // 4. Issues KPI (GitHub) -> in-app `/issues`
    const issuesCount = countsByKind.get("issues");
    if (issuesCount) {
      kpiItems.push({
        key: "issues",
        label: "Issues",
        className: "repo-pulse-count-issues",
        primaryNodes: mb.countPartsNodes([
          { number: mb.formatInteger(issuesCount.count) },
          " open",
        ]),
        href: issuesCount.href,
        external: issuesCount.external,
        onClick: issuesCount.external
          ? undefined
          : () => openMainSurface(mb, "issues", issuesCount.href),
      });
    }

    // 5. Branches (& Tags) KPI -> Pulse (`L`) `#pulse-refs` (never bundled with Releases)
    const branchesItem = countsByKind.get("branches");
    const tagsItem = countsByKind.get("tags");
    if (branchesItem || tagsItem) {
      const bCount = branchesItem?.count ?? 0;
      const tCount = tagsItem?.count ?? 0;
      const branchTip =
        tCount > 0
          ? `${mb.formatInteger(bCount)} ${bCount === 1 ? "branch" : "branches"} · ${mb.formatInteger(tCount)} ${tCount === 1 ? "tag" : "tags"}`
          : `${mb.formatInteger(bCount)} ${bCount === 1 ? "branch" : "branches"}`;
      kpiItems.push({
        key: "branches",
        label: "Branches",
        className: "repo-pulse-count-branches",
        primaryNodes: mb.countPartsNodes([{ number: mb.formatInteger(bCount) }]),
        secondaryNodes:
          tCount > 0
            ? mb.countPartsNodes([
                { number: mb.formatInteger(tCount) },
                tCount === 1 ? " tag" : " tags",
              ])
            : [],
        href: "/view/#pulse-refs",
        onClick: () => {
          if (typeof mb.navigation?.open === "function") {
            void mb.navigation.open({ path: "", fragment: "pulse-refs" }, { viewId: "pulse" });
          }
        },
        tip: branchTip,
      });
    }

    // 6. Releases KPI (GitHub) -> Pulse (`L`) `#pulse-releases`
    const releasesCount = countsByKind.get("releases");
    if (releasesCount) {
      kpiItems.push({
        key: "releases",
        label: "Releases",
        className: "repo-pulse-count-releases",
        primaryNodes: mb.countPartsNodes([{ number: mb.formatInteger(releasesCount.count) }]),
        href: "/view/#pulse-releases",
        onClick: () => {
          if (typeof mb.navigation?.open === "function") {
            void mb.navigation.open({ path: "", fragment: "pulse-releases" }, { viewId: "pulse" });
          }
        },
      });
    }

    const kpiStripEl = doc.createElement("div");
    paintPulseKpiStrip(doc, kpiStripEl, kpiItems, {
      density: "compact",
      className: "repo-pulse-kpi-strip",
      ariaLabel: "Repository summary tallies",
    });
    blocks.push(kpiStripEl);

    // Quiet single-line history metadata (timeframe + shallow/capped badges) when present.
    if (desc.history.timeframe || desc.history.shallow || desc.history.truncated) {
      const metaRow = doc.createElement("div");
      metaRow.className = "repo-pulse-meta-row";
      if (desc.history.timeframe) {
        const tfSpan = doc.createElement("span");
        tfSpan.className = "repo-pulse-meta-item repo-pulse-timeframe";
        const tfParts = desc.history.timeframe.duration
          ? [
              desc.history.timeframe.label,
              " ",
              { separator: "·", spoken: ", " },
              " ",
              desc.history.timeframe.duration,
            ]
          : [desc.history.timeframe.label];
        tfSpan.append(...mb.countPartsNodes(tfParts));
        metaRow.append(tfSpan);
      }
      if (desc.history.shallow) {
        const label = desc.history.shallowSince
          ? `Shallow since ${desc.history.shallowSince}`
          : "Shallow clone";
        const badge = mb.statusBadge(label, { className: "repo-pulse-shallow-badge", doc });
        metaRow.append(badge);
      }
      if (desc.history.truncated) {
        const badge = mb.statusBadge("History window capped", {
          className: "repo-pulse-shallow-badge",
          doc,
        });
        metaRow.append(badge);
      }
      blocks.push(metaRow);
    }

    // Compact commit timeline: upgrades automatically to stacked per-commit add/del/merge
    // bars when the repo window fits within `PULSE_COMMIT_BARS_MAX_COMMITS` (keeping exact
    // 36px sparkline height and 1-line header for zero README CLS), degrading cleanly to
    // bucketed cadence bars on busier or shallow repositories.
    if (desc.commitBars.available) {
      const openPulse = () => {
        if (typeof mb.navigation?.open === "function") {
          void mb.navigation.open({ path: "" }, { viewId: "pulse" });
        }
      };
      blocks.push(
        renderStackedCommitChart(doc, desc.commitBars, {
          compact: true,
          mb,
          className: "repo-pulse-timeline",
          chartClassName: "repo-pulse-sparkline",
          captionClassName: "repo-pulse-cadence-caption",
          axisClassName: "repo-pulse-axis-labels",
          onBackgroundClick: openPulse,
        }),
      );
    } else if (desc.cadence.buckets.length > 0) {
      const timelineWrap = doc.createElement("div");
      timelineWrap.className = "pulse-timeline repo-pulse-timeline";
      timelineWrap.setAttribute("data-timeline-mode", "bucketed");

      const captionEl = renderTimelineCaption(doc, desc.cadence.caption, {
        className: "repo-pulse-cadence-caption",
      });

      const sparkWrap = doc.createElement("a");
      sparkWrap.className = "repo-pulse-sparkline";
      sparkWrap.href = "/view/#pulse";
      sparkWrap.style.setProperty("--pulse-buckets", String(desc.cadence.buckets.length));
      const unitPlural = describeBucketUnitPlural(
        desc.cadence.unit,
        desc.cadence.buckets.length,
        desc.cadence.bucketStep,
        desc.cadence.buckets,
      );
      sparkWrap.setAttribute(
        "aria-label",
        `${desc.cadence.caption} across ${mb.formatInteger(desc.cadence.buckets.length)} ${unitPlural}. Open Pulse view.`,
      );
      sparkWrap.addEventListener("click", (event) => {
        const mouse = /** @type {MouseEvent} */ (event);
        if (
          mouse.defaultPrevented ||
          mouse.button !== 0 ||
          mouse.metaKey ||
          mouse.ctrlKey ||
          mouse.shiftKey ||
          mouse.altKey
        ) {
          return;
        }
        if (typeof mb.navigation?.open === "function") {
          mouse.preventDefault();
          void mb.navigation.open({ path: "" }, { viewId: "pulse" });
        }
      });
      paintTimelineBars(doc, sparkWrap, desc.cadence.buckets, {
        slotClass: "repo-pulse-spark-slot",
        barClass: "repo-pulse-spark-bar",
        activeBarClass: "repo-pulse-spark-bar-active",
        zeroBarClass: "repo-pulse-spark-bar-zero",
      });

      const axisEl = renderTimelineAxis(doc, desc.cadence.ticks, {
        className: "repo-pulse-axis-labels",
      });
      timelineWrap.append(captionEl, sparkWrap, axisEl);
      blocks.push(timelineWrap);
    }

    historyEl.replaceChildren(...blocks);
  }

  /** @param {RepoPulseDescription["topContributors"]} top */
  function paintContributors(top) {
    const sig = JSON.stringify(top);
    if (sig === lastContributorsSig) {
      return;
    }
    lastContributorsSig = sig;

    contributorsHeading.innerHTML = headingTallyHtml(
      "Top Contributors",
      top.total > 0 ? mb.formatInteger(top.total) : null,
      "Total",
    );
    paintTopContributorsList(mb, doc, contributorsList, top.rows, contributorCache);
  }

  /** @param {RepoPulseDescription} desc */
  function paintBranchesSummary(desc) {
    const branchesCount = desc.counts.find((c) => c.kind === "branches")?.count ?? 0;
    const visibleBranches = desc.activeBranches;
    const sig = JSON.stringify({
      branchesCount,
      visibleBranches,
    });
    if (sig === lastBranchesSig) {
      return;
    }
    lastBranchesSig = sig;

    if (visibleBranches.length > 0) {
      branchesHeading.innerHTML = headingTallyHtml(
        "Recent Branches",
        branchesCount > 0 ? mb.formatInteger(branchesCount) : null,
        "Total",
      );
      /** @type {HTMLLIElement[]} */
      const branchNodes = [];
      for (const branch of visibleBranches) {
        const li = doc.createElement("li");
        li.className = "pulse-digest-item repo-pulse-branch-item";
        const row = doc.createElement("a");
        row.className = "repo-pulse-branch-row";
        row.setAttribute("href", branch.href);
        row.addEventListener("click", (event) => {
          const mouse = /** @type {MouseEvent} */ (event);
          if (!isPlainPrimaryClick(mouse)) {
            return;
          }
          if (typeof mb.navigation?.open === "function") {
            mouse.preventDefault();
            void mb.navigation.open({ path: "", fragment: "pulse-refs" }, { viewId: "pulse" });
          }
        });
        const branchTagSlot = doc.createElement("span");
        branchTagSlot.className = "repo-pulse-branch-tag";
        branchTagSlot.append(
          createStaticRefChip(mb, doc, {
            name: branch.name,
            label: branch.name,
            kind: "local",
          }),
        );
        const shaEl = doc.createElement("code");
        shaEl.className = "git-commit-sha repo-pulse-cue-meta";
        shaEl.textContent = branch.shortId;
        const ageWrap = doc.createElement("span");
        ageWrap.className = "repo-pulse-cue-age";
        if (branch.updatedEpoch !== null) {
          ageWrap.append(
            mb.ageLabel(branch.updatedEpoch, {
              style: "relative",
              tip: exactTimestampTip(mb, branch.updatedEpoch),
            }),
          );
        }
        row.append(branchTagSlot, shaEl, ageWrap);
        li.append(row);
        branchNodes.push(li);
      }
      branchesList.replaceChildren(...branchNodes);
      branchesCol.hidden = false;
    } else {
      branchesList.replaceChildren();
      branchesCol.hidden = true;
    }
  }

  let lastAutoPulseRevision = mb.objects.scope().revision;
  let pinChangedEventSeen = window.MetabrowserSourcePinGuard?.hasChanged?.() === true;

  // Idle root-Overview T2 preloader: strictly gated on repository root (`path === ""`,
  // `is_repo === true`, `!pinStale`) after Overview's initial paint settles. Warms the exact
  // projection keys, stylesheets, object-list module, rollup, and counterparts consumed on
  // first click by Treemap, Pulse, Activity, and Contributors.
  /** @type {MetabrowserProjectionHandle[]} */
  const preloadHandles = [];
  /** @type {Array<() => void>} */
  const preloadUnsubscribers = [];
  /** @type {(() => void) | null} */
  let cancelIdlePreload = null;
  /** @type {AbortController | null} */
  let preloadAbortController = null;
  let idlePreloadScheduled = false;
  let idlePreloadExecuted = false;
  let idlePreloadCompleted = false;
  let t2Running = false;
  let githubWarmupInFlight = false;
  /** @type {MetabrowserProjectionHandle | null} */
  let pulse30dHandle = null;
  /** @type {MetabrowserProjectionHandle | null} */
  let pulse30dCommitBarsHandle = null;
  /** @type {MetabrowserProjectionHandle | null} */
  let updatesAllHandle = null;
  /** @type {MetabrowserProjectionHandle | null} */
  let contributorsDirHandle = null;
  /** @type {MetabrowserProjectionHandle | null} */
  let ghActivityAllHandle = null;
  /** @type {MetabrowserProjectionHandle | null} */
  let ghActivity30dHandle = null;
  /** @type {MetabrowserProjectionHandle | null} */
  let ghReleasesHandle = null;
  /** @type {MetabrowserProjectionHandle | null} */
  let row0DetailHandle = null;
  let row0DetailKey = "";
  /** @type {MetabrowserProjectionHandle | null} */
  let row0GhHandle = null;
  let row0GhLogin = "";
  let pulse30dCommitBarsWarmed = false;
  let activity30dWarmed = false;
  let activity30dWarming = false;
  let activityAllWarmed = false;
  let releasesWarmed = false;
  /** @type {Set<string>} */
  const warmedCounterparts = new Set();
  let lastRefreshedUpdatesAllGhRev = "";

  function isPinStaleNow() {
    return pinChangedEventSeen || window.MetabrowserSourcePinGuard?.hasChanged?.() === true;
  }

  /** @returns {unknown} */
  function currentMetaSnapshot() {
    return (
      metadataHandle?.get() ??
      (isGithub ? (mb.objects.get({ type: "repository", id: "root" }) ?? null) : null)
    );
  }

  /**
   * Wait until *handle* completes its current fetch (or full refresh when `waitForRefresh` is
   * true), or immediately when *signal* aborts or the panel is disposed.
   *
   * @param {MetabrowserProjectionHandle | null} handle
   * @param {AbortSignal | undefined} signal
   * @param {{waitForRefresh?: boolean}} [waitOpts]
   * @returns {Promise<void>}
   */
  function waitForProjectionSettle(handle, signal, waitOpts = {}) {
    if (!handle || disposed || signal?.aborted) {
      return Promise.resolve();
    }
    const waitForRefresh = waitOpts.waitForRefresh === true;
    const isSettled = () => {
      const f = handle.freshness();
      if (f === "current" || f === "stale" || f === "error" || handle.error()) {
        return true;
      }
      if (!waitForRefresh && handle.get() !== undefined) {
        return true;
      }
      return false;
    };
    if (isSettled()) {
      return Promise.resolve();
    }
    return new Promise((resolve) => {
      let done = false;
      const finish = () => {
        if (done) {
          return;
        }
        done = true;
        unsub();
        signal?.removeEventListener("abort", finish);
        resolve();
      };
      const unsub = handle.subscribe(() => {
        if (disposed || isSettled()) {
          finish();
        }
      });
      signal?.addEventListener("abort", finish, { once: true });
      if (disposed || signal?.aborted || isSettled()) {
        finish();
      }
    });
  }

  /**
   * @param {MetabrowserProjectionHandle} handle
   * @param {() => void} [onUpdate]
   * @returns {MetabrowserProjectionHandle}
   */
  function trackPreloadHandle(handle, onUpdate) {
    preloadHandles.push(handle);
    if (onUpdate) {
      preloadUnsubscribers.push(handle.subscribe(onUpdate));
    }
    return handle;
  }

  function clearIdlePreload() {
    if (preloadAbortController) {
      preloadAbortController.abort();
      preloadAbortController = null;
    }
    if (cancelIdlePreload) {
      cancelIdlePreload();
      cancelIdlePreload = null;
    }
    for (const unsub of preloadUnsubscribers.splice(0)) {
      unsub();
    }
    for (const handle of preloadHandles.splice(0)) {
      handle.release();
    }
    row0DetailHandle?.release();
    row0DetailHandle = null;
    row0DetailKey = "";
    row0GhHandle?.release();
    row0GhHandle = null;
    row0GhLogin = "";
    pulse30dHandle = null;
    pulse30dCommitBarsHandle = null;
    updatesAllHandle = null;
    contributorsDirHandle = null;
    ghActivityAllHandle = null;
    ghActivity30dHandle = null;
    ghReleasesHandle = null;
    pulse30dCommitBarsWarmed = false;
    activity30dWarmed = false;
    activity30dWarming = false;
    activityAllWarmed = false;
    releasesWarmed = false;
    warmedCounterparts.clear();
    lastRefreshedUpdatesAllGhRev = "";
    idlePreloadCompleted = false;
    idlePreloadScheduled = false;
  }

  function onPulse30dPreloadUpdate() {
    if (disposed || t2Running || !idlePreloadExecuted || isPinStaleNow() || !pulse30dHandle) {
      return;
    }
    const snap = pulse30dHandle.get();
    if (canRequestCommitBars(snap) && !pulse30dCommitBarsWarmed) {
      pulse30dCommitBarsWarmed = true;
      try {
        pulse30dCommitBarsHandle = trackPreloadHandle(
          mb.objects.projection({
            name: "git-pulse-commits",
            params: { window: "30d", scope: "default", sync: "0" },
          }),
        );
      } catch {
        pulse30dCommitBarsHandle = null;
      }
    }
    if (isGithub) {
      void maybeWarmGitHub(currentMetaSnapshot());
    }
  }

  /**
   * Once `github-activity` (`window: "all"`) settles to `"current"` during T2, refresh
   * `updates` (`window: "all"`) once if its cached snapshot still lists `github-activity` as
   * pending so clicking `Activity` paints with 0 post-click requests.
   */
  function onGhActivityAllPreloadUpdate() {
    if (disposed || !idlePreloadExecuted || isPinStaleNow() || !ghActivityAllHandle) {
      return;
    }
    if (!updatesAllHandle) {
      return;
    }
    const ghSnap = ghActivityAllHandle.get();
    if (!ghSnap || typeof ghSnap !== "object") {
      return;
    }
    const ghRec = /** @type {Record<string, unknown>} */ (ghSnap);
    if (ghRec.state !== "current" || ghRec.refreshing === true) {
      return;
    }
    const rev = typeof ghRec.revision === "string" ? ghRec.revision : "";
    if (!rev || rev === lastRefreshedUpdatesAllGhRev) {
      return;
    }
    const updatesSnap = updatesAllHandle.get();
    const hasPendingGh = Boolean(
      updatesSnap &&
        typeof updatesSnap === "object" &&
        Array.isArray(/** @type {Record<string, unknown>} */ (updatesSnap).sources) &&
        /** @type {Array<Record<string, unknown>>} */ (
          /** @type {Record<string, unknown>} */ (updatesSnap).sources
        ).some((s) => s && s.id === "github-activity" && s.state !== "ready"),
    );
    if (hasPendingGh) {
      lastRefreshedUpdatesAllGhRev = rev;
      void updatesAllHandle.refresh().catch(() => {});
    }
  }

  /**
   * Warm the exact row #1 detail projections (`git-contributor` + on GitHub
   * `github-contributors?login=<login>&recent_limit=10`) that `Contributors` auto-selects on
   * first click, sequentially and honoring *opts.signal*.
   *
   * @param {{signal?: AbortSignal, includeGithub?: boolean}} [opts]
   * @returns {Promise<void>}
   */
  async function maybeWarmFirstContributor(opts = {}) {
    const signal = opts.signal;
    const includeGithub = opts.includeGithub !== false;
    if (
      disposed ||
      !idlePreloadExecuted ||
      isPinStaleNow() ||
      signal?.aborted ||
      !contributorsDirHandle
    ) {
      return;
    }
    const dirSnap = contributorsDirHandle.get();
    if (!dirSnap || typeof dirSnap !== "object") {
      return;
    }
    const dirObj = /** @type {Record<string, unknown>} */ (dirSnap);
    const dirProg =
      dirObj.progress && typeof dirObj.progress === "object"
        ? /** @type {Record<string, unknown>} */ (dirObj.progress)
        : null;
    if (dirObj.is_repo === false || dirProg?.state !== "ready") {
      return;
    }
    const rawRows = Array.isArray(dirObj.rows) ? dirObj.rows : [];
    if (rawRows.length === 0) {
      return;
    }
    let mod = contributorsModel;
    if (!mod) {
      try {
        mod = await import("./contributors-model.js");
        if (!disposed) {
          contributorsModel ??= mod;
        }
      } catch {
        return;
      }
    }
    if (disposed || !idlePreloadExecuted || isPinStaleNow() || signal?.aborted || !mod) {
      return;
    }
    const ghSnap = githubContributorsHandle?.get() ?? null;
    const desc = mod.describeContributorsView(
      dirSnap,
      ghSnap,
      {
        window: "all",
        scope: "default",
        sort: "commits",
        q: "",
        includeBots: true,
        includeCoauthors: false,
        selectedId: null,
      },
      {
        isGithub,
        accumulatedRows: rawRows,
        formatInteger: mb.formatInteger,
      },
    );
    const row0 = desc.selectedRow ?? mod.resolveSelectedContributor(desc.rows, null);
    if (!row0 || row0.gitIds.length === 0) {
      return;
    }
    const idParam = mod.capDetailGitIds(row0.gitIds).join(",");
    if (idParam && idParam !== row0DetailKey) {
      row0DetailHandle?.release();
      row0DetailHandle = null;
      row0DetailKey = idParam;
      try {
        row0DetailHandle = mb.objects.projection({
          name: "git-contributor",
          params: {
            id: idParam,
            scope: "default",
            commits_limit: "10",
            include_identities: "0",
            sync: "0",
          },
        });
      } catch {
        row0DetailHandle = null;
      }
    }
    await waitForProjectionSettle(row0DetailHandle, signal);
    if (!includeGithub || disposed || !idlePreloadExecuted || isPinStaleNow() || signal?.aborted) {
      return;
    }
    const login = isGithub && row0.login ? row0.login : "";
    if (
      login &&
      login.toLowerCase() !== row0GhLogin.toLowerCase() &&
      !mb.autoRefreshHeld(currentMetaSnapshot())
    ) {
      row0GhHandle?.release();
      row0GhHandle = null;
      row0GhLogin = login;
      try {
        row0GhHandle = mb.objects.projection(
          {
            name: "github-contributors",
            params: { login, recent_limit: "10" },
          },
          { speculative: true },
        );
      } catch {
        row0GhHandle = null;
      }
    }
    await waitForProjectionSettle(row0GhHandle, signal, { waitForRefresh: true });
  }

  /**
   * Warm Pulse's `github-activity` (`window: "30d"`) with the exact `branch` list extracted
   * from `pulse30dHandle` once it settles, matching `pulse-view.js`'s first-click key.
   *
   * @param {unknown} metaSnap
   * @param {AbortSignal | undefined} [signal]
   * @returns {Promise<void>}
   */
  async function maybeWarmPulse30dGitHubActivity(metaSnap, signal) {
    if (
      !isGithub ||
      disposed ||
      !idlePreloadExecuted ||
      activity30dWarmed ||
      activity30dWarming ||
      isPinStaleNow() ||
      signal?.aborted ||
      mb.autoRefreshHeld(metaSnap)
    ) {
      return;
    }
    const snap = pulse30dHandle?.get() ?? null;
    const fresh = pulse30dHandle?.freshness() ?? "absent";
    if (pulse30dHandle && !snap && fresh !== "error" && !pulse30dHandle.error()) {
      return;
    }
    const rec =
      snap && typeof snap === "object" ? /** @type {Record<string, unknown>} */ (snap) : null;
    if (rec?.is_repo === false) {
      return;
    }
    const progress =
      rec?.progress && typeof rec.progress === "object"
        ? /** @type {Record<string, unknown>} */ (rec.progress)
        : null;
    const rawBranches = Array.isArray(rec?.active_branches) ? rec.active_branches : [];
    if (progress?.state === "indexing" && rawBranches.length === 0) {
      return;
    }
    /** @type {readonly string[]} */
    let branches = [];
    if (rawBranches.length > 0) {
      if (loadedPulseModelMod) {
        branches = loadedPulseModelMod.extractActiveBranchNames(rec);
      } else {
        activity30dWarming = true;
        try {
          const mod = await loadPulseModelLazy();
          if (mod) {
            branches = mod.extractActiveBranchNames(rec);
          }
        } finally {
          activity30dWarming = false;
        }
      }
    }
    if (
      disposed ||
      !idlePreloadExecuted ||
      activity30dWarmed ||
      isPinStaleNow() ||
      signal?.aborted ||
      mb.autoRefreshHeld(currentMetaSnapshot())
    ) {
      return;
    }
    activity30dWarmed = true;
    /** @type {Record<string, string | readonly string[]>} */
    const params = { window: "30d" };
    if (branches.length > 0) {
      params.branch = branches;
    }
    try {
      ghActivity30dHandle = trackPreloadHandle(
        mb.objects.projection({ name: "github-activity", params }, { speculative: true }),
      );
    } catch {
      ghActivity30dHandle = null;
    }
    await waitForProjectionSettle(ghActivity30dHandle, signal, { waitForRefresh: true });
  }

  /**
   * Warm sibling GitHub projections (`github-activity` for `all` and `30d`+`branch`,
   * `github-releases` unconditionally, and row #1 `github-contributors?login=`) sequentially
   * once the T2 idle preload has run and repository metadata holds no automatic ask. A paint
   * after its hold lifts warms them then, so a hold at the idle moment defers the warm-up
   * rather than skipping it.
   *
   * @param {unknown} metaSnap
   * @param {AbortSignal | undefined} [signal]
   * @returns {Promise<void>}
   */
  async function maybeWarmGitHub(metaSnap, signal) {
    if (
      !isGithub ||
      disposed ||
      !idlePreloadExecuted ||
      githubWarmupInFlight ||
      isPinStaleNow() ||
      signal?.aborted ||
      mb.autoRefreshHeld(metaSnap)
    ) {
      return;
    }
    const stopped = () =>
      disposed ||
      !idlePreloadExecuted ||
      isPinStaleNow() ||
      Boolean(signal?.aborted) ||
      mb.autoRefreshHeld(currentMetaSnapshot());
    githubWarmupInFlight = true;
    try {
      if (!activityAllWarmed && !stopped()) {
        activityAllWarmed = true;
        try {
          ghActivityAllHandle = trackPreloadHandle(
            mb.objects.projection(
              { name: "github-activity", params: { window: "all" } },
              { speculative: true },
            ),
            onGhActivityAllPreloadUpdate,
          );
          onGhActivityAllPreloadUpdate();
        } catch {
          ghActivityAllHandle = null;
        }
        await waitForProjectionSettle(ghActivityAllHandle, signal, { waitForRefresh: true });
      }
      if (stopped()) {
        return;
      }
      await maybeWarmPulse30dGitHubActivity(currentMetaSnapshot(), signal);
      if (stopped()) {
        return;
      }
      if (!releasesWarmed) {
        releasesWarmed = true;
        try {
          ghReleasesHandle = trackPreloadHandle(
            mb.objects.projection({ name: "github-releases" }, { speculative: true }),
          );
        } catch {
          ghReleasesHandle = null;
        }
        await waitForProjectionSettle(ghReleasesHandle, signal, { waitForRefresh: true });
      }
      if (stopped()) {
        return;
      }
      await maybeWarmFirstContributor({ signal, includeGithub: true });
    } finally {
      githubWarmupInFlight = false;
    }
  }

  function scheduleRootIdlePreload() {
    const hasScheduler =
      typeof (/** @type {any} */ (mb)?.warmup?.registerWarmup) === "function" ||
      typeof mb.whenIdle === "function";
    if (
      !isRootPath ||
      disposed ||
      suspended ||
      idlePreloadScheduled ||
      idlePreloadCompleted ||
      detectRootKind() === "folder" ||
      !hasScheduler
    ) {
      return;
    }
    idlePreloadScheduled = true;
    cancelIdlePreload = scheduleT2Warmup(
      mb,
      "folder:root-tabs",
      async (ctx) => {
        if (
          disposed ||
          suspended ||
          ctx?.signal?.aborted ||
          !isRootPath ||
          detectRootKind() === "folder" ||
          isPinStaleNow()
        ) {
          cancelIdlePreload = null;
          if (!disposed && !idlePreloadCompleted) {
            idlePreloadScheduled = false;
          }
          return;
        }
        const livePulse = pulseHandle.get();
        if (
          !livePulse ||
          typeof livePulse !== "object" ||
          /** @type {Record<string, unknown>} */ (livePulse).is_repo === false
        ) {
          cancelIdlePreload = null;
          return;
        }
        idlePreloadExecuted = true;
        t2Running = true;
        const controller = typeof AbortController === "function" ? new AbortController() : null;
        preloadAbortController = controller;
        const onT2Abort = () => controller?.abort();
        ctx?.signal?.addEventListener("abort", onT2Abort, { once: true });
        const warmSignal = controller?.signal ?? ctx?.signal;
        const shouldStop = () =>
          disposed ||
          suspended ||
          Boolean(warmSignal?.aborted) ||
          !isRootPath ||
          detectRootKind() === "folder" ||
          isPinStaleNow();

        try {
          // 1. Zero-API-cost asset prefetch (tab modules + non-blocking stylesheet attach + object-list).
          await preloadRootTabAssets(doc);
          if (shouldStop()) {
            return;
          }
          try {
            mb.objects?.prefetchList?.();
          } catch {
            // Ignore in stripped harnesses.
          }

          // 2. Local counterpart prefetch (0 GitHub API cost; runs even under GitHub rate-limit holds).
          if (typeof mb.prefetchCounterpart === "function") {
            for (const view of ["pulse", "activity", "contributors"]) {
              if (shouldStop()) {
                return;
              }
              if (warmedCounterparts.has(view)) {
                continue;
              }
              try {
                await mb.prefetchCounterpart("/view/", { view });
                if (!shouldStop()) {
                  warmedCounterparts.add(view);
                }
              } catch {
                // Ignore counterpart prefetch errors in T2 warmup.
              }
            }
          }
          if (shouldStop()) {
            return;
          }

          // 3. Local Treemap full rollup warming (0 GitHub API cost).
          if (typeof mb.fetchRollup === "function") {
            try {
              const rollupPref = sanitizeFolderRollupState(mb.prefs?.get?.("folder.rollup", null));
              await warmTreemapRollup(mb, "", rollupPref.includeIgnored, { signal: warmSignal });
            } catch {
              // Ignore in stripped harnesses.
            }
          }
          if (shouldStop()) {
            return;
          }

          // 4. Local `git-pulse` (30d + churn) and `git-pulse-commits` (30d) projections.
          if (!pulse30dHandle) {
            try {
              pulse30dHandle = trackPreloadHandle(
                mb.objects.projection({
                  name: "git-pulse",
                  params: { window: "30d", scope: "default", include_churn: "1", sync: "0" },
                }),
                onPulse30dPreloadUpdate,
              );
            } catch {
              pulse30dHandle = null;
            }
          }
          await waitForProjectionSettle(pulse30dHandle, warmSignal);
          if (shouldStop()) {
            return;
          }
          if (
            pulse30dHandle &&
            canRequestCommitBars(pulse30dHandle.get()) &&
            !pulse30dCommitBarsWarmed
          ) {
            pulse30dCommitBarsWarmed = true;
            try {
              pulse30dCommitBarsHandle = trackPreloadHandle(
                mb.objects.projection({
                  name: "git-pulse-commits",
                  params: { window: "30d", scope: "default", sync: "0" },
                }),
              );
            } catch {
              pulse30dCommitBarsHandle = null;
            }
          }
          await waitForProjectionSettle(pulse30dCommitBarsHandle, warmSignal);
          if (shouldStop()) {
            return;
          }

          // 5. Local `updates` (all) projection.
          if (!updatesAllHandle) {
            try {
              updatesAllHandle = trackPreloadHandle(
                mb.objects.projection({
                  name: "updates",
                  params: { window: "all", scope: "default" },
                }),
              );
            } catch {
              updatesAllHandle = null;
            }
          }
          await waitForProjectionSettle(updatesAllHandle, warmSignal);
          if (shouldStop()) {
            return;
          }

          // 6. Local `git-contributors` (all) + row #1 `git-contributor` detail projection.
          if (!contributorsDirHandle) {
            try {
              contributorsDirHandle = trackPreloadHandle(
                mb.objects.projection({
                  name: "git-contributors",
                  params: {
                    window: "all",
                    scope: "default",
                    sort: "commits",
                    include_bots: "1",
                    include_coauthors: "0",
                    limit: OVERVIEW_CONTRIBUTORS_PRELOAD_LIMIT,
                    sync: "0",
                  },
                }),
                () => {
                  if (!t2Running) {
                    void maybeWarmFirstContributor();
                  }
                },
              );
            } catch {
              contributorsDirHandle = null;
            }
          }
          await waitForProjectionSettle(contributorsDirHandle, warmSignal);
          if (shouldStop()) {
            return;
          }
          await maybeWarmFirstContributor({ signal: warmSignal, includeGithub: false });
          if (shouldStop()) {
            return;
          }

          // 7. Fallback `/api/source/refs` warm for Pulse Band 3 when `source-ref-selector.js`
          // is absent/unmounted and has not yet cached both `"branch"` and `"tag"`. When a
          // mounted `source-ref-selector` is present, its own T1 `chrome:source-refs` warmup
          // (and open-popover / `pull_requests.refreshing` guard) already owns `/api/source/refs`.
          if (
            typeof window !== "undefined" &&
            typeof window.location?.origin === "string" &&
            window.location.origin.startsWith("http")
          ) {
            const selector = /** @type {any} */ (window).MetabrowserSourceRefSelector;
            const selectorOwnsRefs =
              typeof selector?.prefetchRefs === "function" && Boolean(selector?.mounted?.());
            const refsAlreadyWarm =
              selectorOwnsRefs ||
              (typeof selector?.readCachedRefs === "function" &&
                selector.readCachedRefs("branch") !== null &&
                selector.readCachedRefs("tag") !== null);
            if (!refsAlreadyWarm) {
              const pulseMod = await loadPulseViewMod();
              if (shouldStop()) {
                return;
              }
              await pulseMod?.prefetchPulseRefs?.(mb, { signal: warmSignal });
            }
          }
          if (shouldStop()) {
            return;
          }

          // 8. Speculative GitHub warming (sequential, honoring autoPause / rate-limit holds).
          if (isGithub) {
            await maybeWarmGitHub(currentMetaSnapshot(), warmSignal);
          }
          if (!shouldStop()) {
            idlePreloadCompleted = true;
          }
        } finally {
          t2Running = false;
          ctx?.signal?.removeEventListener("abort", onT2Abort);
          if (preloadAbortController === controller) {
            preloadAbortController = null;
          }
          cancelIdlePreload = null;
          if (!disposed && !idlePreloadCompleted) {
            idlePreloadScheduled = false;
          }
        }
      },
      { scope: "route:/view/", timeoutMs: OVERVIEW_IDLE_PRELOAD_TIMEOUT_MS },
    );
  }

  function repaint() {
    if (disposed) {
      return;
    }
    if (suspended) {
      dirtyWhileSuspended = true;
      return;
    }
    const pinStale =
      pinChangedEventSeen || window.MetabrowserSourcePinGuard?.hasChanged?.() === true;
    if (pinStale) {
      clearIdlePreload();
    }
    const currentRevision = mb.objects.scope().revision;
    // Re-fetch at most once per distinct revision when a non-stale scope switch invalidates git-pulse.
    // Never auto-retry on a stale-pinned page (`409 pin_changed`): every guarded request would be refused.
    if (
      !pinStale &&
      pulseHandle.freshness() === "absent" &&
      pulseHandle.get() === undefined &&
      currentRevision !== lastAutoPulseRevision
    ) {
      lastAutoPulseRevision = currentRevision;
      void pulseHandle.refresh().catch(() => {});
    }
    const pulseSnap = pulseHandle.get() ?? null;
    const pulseObj =
      pulseSnap && typeof pulseSnap === "object"
        ? /** @type {Record<string, unknown>} */ (pulseSnap)
        : null;
    const pulseProgress =
      pulseObj?.progress && typeof pulseObj.progress === "object"
        ? /** @type {Record<string, unknown>} */ (pulseObj.progress)
        : null;
    if (!pinStale && pulseObj && pulseObj.is_repo !== false && pulseProgress?.state === "ready") {
      if (canRequestCommitBars(pulseObj)) {
        ensureCommitBarsHandle();
        if (
          commitBarsHandle &&
          commitBarsHandle.freshness() === "absent" &&
          commitBarsHandle.get() === undefined &&
          currentRevision !== lastAutoCommitBarsRevision
        ) {
          lastAutoCommitBarsRevision = currentRevision;
          void commitBarsHandle.refresh().catch(() => {});
        }
      } else if (commitBarsHandle) {
        releaseCommitBarsHandle();
      }
    }
    const pulseError = pulseHandle.error() ?? (pulseHandle.freshness() === "error" ? true : null);
    const commitBarsSnap = commitBarsHandle?.get() ?? null;
    const metaSnap =
      metadataHandle?.get() ??
      (isGithub ? (mb.objects.get({ type: "repository", id: "root" }) ?? null) : null);
    const metadataWork = metadataHandle ? mb.refreshWork(metadataHandle) : undefined;
    const metadataError = metadataHandle?.error() ?? null;
    const pullsRows = pullsHandle ? pullsHandle.rows() : [];
    const pullsSnap = pullsHandle && pullsRows.length > 0 ? { rows: pullsRows } : null;
    const ghContribSnap = githubContributorsHandle?.get() ?? null;

    // The panel's standing ask for the identities its top contributors lack, once pulse
    // resolves on a GitHub root.
    if (
      !pinStale &&
      identityAsk &&
      contributorsModel &&
      pulseSnap &&
      typeof pulseSnap === "object"
    ) {
      const pulseRec = /** @type {Record<string, unknown>} */ (pulseSnap);
      const rawTop = Array.isArray(pulseRec.top_contributors) ? pulseRec.top_contributors : [];
      identityAsk.want(
        contributorsModel.collectEnrichmentTargets(rawTop, ghContribSnap, {
          maxBatch: OVERVIEW_TOP_CONTRIBUTORS * 2,
        }),
        { inView },
      );
    }

    const desc = describeRepoPulse(pulseSnap, metaSnap, pullsSnap, {
      isGithub,
      repoContext: window.METABROWSER_REPOSITORY_CONTEXT,
      rootFiles: currentRootFiles(),
      formatInteger: mb.formatInteger,
      shortCommit: mb.shortCommit,
      pulseError,
      metadataWork,
      metadataError,
      pinStale,
      githubContributorsSnapshot: ghContribSnap,
      mergeOverviewTopContributors: contributorsModel?.mergeOverviewTopContributors,
      commitBarsSnapshot: commitBarsSnap,
    });

    const slot = container.closest(".folder-overview-panel");
    if (desc.state === "not_repo") {
      healthReporter.update(null, { isGithub: false });
      if (slot instanceof HTMLElement) {
        slot.hidden = true;
      }
      paintMetadataNotice({ show: false, severity: null, message: null, actionLabel: null }, null);
      railEl.replaceChildren();
      railEl.hidden = true;
      historyEl.replaceChildren();
      contributorsList.replaceChildren();
      branchesList.replaceChildren();
      branchesCol.hidden = true;
      contributorCache.clear();
      digestEl.hidden = true;
      lastRailSig = "";
      lastHistorySig = "";
      lastContributorsSig = "";
      lastBranchesSig = "";
      resolveInitial();
      return;
    }
    if (slot instanceof HTMLElement) {
      slot.hidden = false;
    }

    const contribObj =
      ghContribSnap && typeof ghContribSnap === "object"
        ? /** @type {Record<string, unknown>} */ (ghContribSnap)
        : null;
    const contribError = githubContributorsHandle
      ? (githubContributorsHandle.error() ??
        (githubContributorsHandle.freshness() === "error" ? true : null))
      : null;
    const contribHealth = isGithub
      ? describeFolderGitHubState(contribObj, {
          isGithub,
          pinStale,
          hasLocalData: true,
          hasCachedData: contribObj?.state === "current" || contribObj?.state === "stale",
          error: contribError,
          fallbackText: "Could not load GitHub contributor profiles.",
        }).health
      : null;
    healthReporter.update(pickWorstFolderHealth(desc.metadataStatus.health, contribHealth), {
      isGithub,
      refreshing: desc.metadataStatus.pending,
    });

    paintNotice(desc.metadataStatus);
    paintRail(desc.about);
    paintHistoryAndCadence(desc);

    const showDigest =
      desc.state === "ready" &&
      (desc.topContributors.rows.length > 0 || desc.activeBranches.length > 0);
    digestEl.hidden = !showDigest;
    if (showDigest) {
      contributorsCol.hidden = desc.topContributors.rows.length === 0;
      if (desc.topContributors.rows.length > 0) {
        paintContributors(desc.topContributors);
      }
      paintBranchesSummary(desc);
    }

    if (desc.state !== "loading") {
      resolveInitial();
      notifyOverviewPrimarySettled(mb);
    }
    if (!pinStale && desc.state === "ready" && pulseObj && pulseObj.is_repo !== false) {
      scheduleRootIdlePreload();
      if (!t2Running) {
        void maybeWarmGitHub(metaSnap);
        void maybeWarmFirstContributor();
      }
    }
  }

  const onPinChanged = () => {
    pinChangedEventSeen = true;
    repaint();
  };
  if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
    window.addEventListener("metabrowser:pin-changed", onPinChanged);
  }

  const unsubPulse = pulseHandle.subscribe(repaint);
  const unsubMeta = metadataHandle ? metadataHandle.subscribe(repaint) : () => {};
  const unsubGhContrib = githubContributorsHandle
    ? githubContributorsHandle.subscribe(repaint)
    : () => {};
  const unsubRepoObj = isGithub
    ? mb.objects.subscribe({ type: "repository", id: "root" }, repaint)
    : () => {};
  const unsubPulls = pullsHandle ? pullsHandle.subscribe(repaint) : () => {};
  const unsubCatalog =
    typeof mb.fileCatalog?.subscribe === "function" ? mb.fileCatalog.subscribe(repaint) : () => {};
  const unsubActive = mb.viewState.subscribeActive(
    /** @type {HTMLElement} */ (container.closest("[data-tab-content]") ?? container),
    (active) => {
      const cameIntoView = active && !inView;
      inView = active;
      if (cameIntoView && !disposed) {
        // Coming into view, the panel asks afresh as the page the reader is looking at.
        identityAsk?.forget();
        repaint();
      }
    },
  );

  let suspended = false;
  let dirtyWhileSuspended = false;

  repaint();

  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let readyTimer;
  const ready = Promise.race([
    initialSettled,
    new Promise((resolve) => {
      readyTimer = setTimeout(resolve, FIRST_PULSE_WAIT_MS);
    }),
  ]).then(() => {
    clearTimeout(readyTimer);
  });

  function suspend() {
    if (disposed || suspended) {
      return;
    }
    suspended = true;
    inView = false;
    if (preloadAbortController) {
      preloadAbortController.abort();
      preloadAbortController = null;
    }
    if (cancelIdlePreload) {
      cancelIdlePreload();
      cancelIdlePreload = null;
    }
    if (!idlePreloadCompleted) {
      idlePreloadScheduled = false;
    }
    if (typeof window !== "undefined" && typeof window.removeEventListener === "function") {
      window.removeEventListener("metabrowser:pin-changed", onPinChanged);
    }
    mb.tooltip?.hide?.(container);
  }

  function resume() {
    if (disposed || !suspended) {
      return;
    }
    suspended = false;
    if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
      window.addEventListener("metabrowser:pin-changed", onPinChanged);
    }
    if (window.MetabrowserSourcePinGuard?.hasChanged?.() === true) {
      pinChangedEventSeen = true;
      dirtyWhileSuspended = true;
    }
    const activeHost = /** @type {HTMLElement} */ (
      container.closest("[data-tab-content]") ?? container
    );
    const active = mb.viewState.isActive(activeHost);
    const cameIntoView = active && !inView;
    inView = active;
    if (cameIntoView) {
      identityAsk?.forget();
    }
    if (dirtyWhileSuspended || cameIntoView) {
      dirtyWhileSuspended = false;
      repaint();
    }
  }

  function dispose() {
    if (disposed) {
      return;
    }
    disposed = true;
    suspended = false;
    healthReporter.dispose();
    clearIdlePreload();
    clearTimeout(readyTimer);
    resolveInitial();
    if (typeof window !== "undefined" && typeof window.removeEventListener === "function") {
      window.removeEventListener("metabrowser:pin-changed", onPinChanged);
    }
    unsubActive();
    unsubCatalog();
    releaseCommitBarsHandle();
    unsubPulls();
    unsubRepoObj();
    unsubGhContrib();
    unsubMeta();
    unsubPulse();
    pullsHandle?.release();
    githubContributorsHandle?.release();
    metadataHandle?.release();
    pulseHandle.release();
    contributorCache.clear();
  }

  if (options.signal) {
    if (options.signal.aborted) {
      dispose();
    } else {
      options.signal.addEventListener("abort", dispose, { once: true });
    }
  }

  return Object.freeze({
    dispose,
    suspend,
    resume,
    ready,
    update() {
      repaint();
    },
    async refresh() {
      /** @type {Promise<unknown>[]} */
      const jobs = [pulseHandle.refresh().catch(() => undefined)];
      if (commitBarsHandle) {
        jobs.push(commitBarsHandle.refresh().catch(() => undefined));
      }
      if (metadataHandle) {
        jobs.push(metadataHandle.refresh().catch(() => undefined));
      }
      if (githubContributorsHandle) {
        const pulseSnap = pulseHandle.get();
        const rawTop =
          pulseSnap &&
          typeof pulseSnap === "object" &&
          Array.isArray(/** @type {Record<string, unknown>} */ (pulseSnap).top_contributors)
            ? /** @type {readonly unknown[]} */ (
                /** @type {Record<string, unknown>} */ (pulseSnap).top_contributors
              )
            : [];
        const targets = contributorsModel
          ? contributorsModel.collectEnrichmentTargets(rawTop, null, {
              maxBatch: OVERVIEW_TOP_CONTRIBUTORS * 2,
            })
          : null;
        const opts =
          targets && (targets.sampleOids.length > 0 || targets.logins.length > 0)
            ? {
                sample_oids: [...targets.sampleOids],
                logins: [...targets.logins],
                retry: true,
              }
            : undefined;
        // The pulse lists at most `OVERVIEW_TOP_CONTRIBUTORS` rows and the batch holds
        // twice that, so this names every row and the panel's standing ask stays as it
        // is. The Contributors tab's Refresh cannot always name every row, and sends its
        // own through `refreshForReader` (contributors-model.js).
        jobs.push(githubContributorsHandle.refresh(opts).catch(() => undefined));
      }
      await Promise.all(jobs);
    },
  });
}

/**
 * Mount the `Recent Activity` (`repo.recent-activity`, `data-section="recent-activity"`) panel
 * into *container*.
 *
 * Projects `Activity` (`Y`): concise top `OVERVIEW_RECENT_ITEMS` recent changes across commits,
 * pull requests, releases, branches and tags, and issues from `GET /api/updates` using shared
 * `pulse-digest-rows.js` rows. Shares `mb.objects` projections (`"git-pulse"`, `"updates"`,
 * `"repo-metadata"`, `"github-contributors"`, and `"pulls"`) with `Pulse Overview` and
 * `Activity` (`Y`) with zero duplicate fetches.
 *
 * @param {HTMLElement} container
 * @param {{path?: string, raw?: unknown}} context
 * @param {{root?: boolean, isGithub?: boolean}} data
 * @param {MetabrowserPublicSdk} mb
 * @param {{signal?: AbortSignal}} [options]
 */
export function mountRepoRecentActivityPanel(container, context, data, mb, options = {}) {
  const doc = container.ownerDocument ?? document;
  container.classList.add("repo-recent-activity-body");
  const isGithub = data?.isGithub === true;
  const isRootPath = (context?.path || "") === "";

  const statusSlot = doc.createElement("div");
  statusSlot.className = "repo-recent-activity-status";
  statusSlot.hidden = true;

  const activityList = doc.createElement("ul");
  activityList.className = "repo-pulse-list repo-recent-activity-list";
  activityList.hidden = true;

  container.replaceChildren(statusSlot, activityList);

  const pulseHandle = mb.objects.projection({
    name: "git-pulse",
    params: { window: "all", scope: "default", include_churn: "0", sync: "0" },
  });
  const metadataHandle = isGithub ? mb.objects.projection({ name: "repo-metadata" }) : null;
  const githubContributorsHandle = isGithub
    ? mb.objects.projection({ name: "github-contributors" })
    : null;

  /** @type {MetabrowserCollectionHandle | null} */
  let pullsHandle = null;
  if (isGithub) {
    try {
      pullsHandle = mb.objects.collection({ name: "pulls", params: { state: "open" } });
    } catch {
      pullsHandle = null;
    }
  }

  /**
   * Shared `"updates"` projection (`window=30d&scope=default`) acquired immediately on root
   * repository Overview mount (decoupled from waiting on `git-pulse` `ready`) so `/api/updates`
   * runs in parallel with indexing and switching Overview -> Activity reuses the warm cache
   * with zero extra fetches. Hides cleanly if `/api/updates` or `git-pulse` reports `is_repo: false`.
   *
   * @type {MetabrowserProjectionHandle | null}
   */
  let updatesHandle = null;
  /** @type {() => void} */
  let unsubUpdates = () => {};
  let lastAutoUpdatesRevision = mb.objects.scope().revision;

  function ensureUpdatesHandle() {
    if (updatesHandle || disposed) {
      return;
    }
    try {
      updatesHandle = mb.objects.projection({
        name: "updates",
        params: { window: "30d", scope: "default" },
      });
      lastAutoUpdatesRevision = mb.objects.scope().revision;
      unsubUpdates = updatesHandle.subscribe(repaint);
    } catch {
      updatesHandle = null;
    }
  }

  /** @type {Map<string, import("./pulse-digest-rows.js").RecentActivityDomEntry>} */
  const recentCache = new Map();

  let disposed = false;
  let suspended = false;
  let dirtyWhileSuspended = false;
  let lastStatusSig = "";
  let lastActivitySig = "";
  /** @type {() => void} */
  let resolveInitial = () => {};
  const initialSettled = new Promise((resolve) => {
    resolveInitial = () => resolve(undefined);
  });

  let lastAutoPulseRevision = mb.objects.scope().revision;
  let pinChangedEventSeen = window.MetabrowserSourcePinGuard?.hasChanged?.() === true;

  function repaint() {
    if (disposed) {
      return;
    }
    if (suspended) {
      dirtyWhileSuspended = true;
      return;
    }
    const pinStale =
      pinChangedEventSeen || window.MetabrowserSourcePinGuard?.hasChanged?.() === true;
    const currentRevision = mb.objects.scope().revision;
    if (
      !pinStale &&
      pulseHandle.freshness() === "absent" &&
      pulseHandle.get() === undefined &&
      currentRevision !== lastAutoPulseRevision
    ) {
      lastAutoPulseRevision = currentRevision;
      void pulseHandle.refresh().catch(() => {});
    }
    const pulseSnap = pulseHandle.get() ?? null;
    const pulseObj =
      pulseSnap && typeof pulseSnap === "object"
        ? /** @type {Record<string, unknown>} */ (pulseSnap)
        : null;
    if (!pinStale && isRootPath && detectRootKind() !== "folder" && pulseObj?.is_repo !== false) {
      ensureUpdatesHandle();
      if (
        updatesHandle &&
        updatesHandle.freshness() === "absent" &&
        updatesHandle.get() === undefined &&
        currentRevision !== lastAutoUpdatesRevision
      ) {
        lastAutoUpdatesRevision = currentRevision;
        void updatesHandle.refresh().catch(() => {});
      }
    }

    const pulseError = pulseHandle.error() ?? (pulseHandle.freshness() === "error" ? true : null);
    const updatesSnap = updatesHandle?.get() ?? null;
    const metaSnap =
      metadataHandle?.get() ??
      (isGithub ? (mb.objects.get({ type: "repository", id: "root" }) ?? null) : null);
    const pullsRows = pullsHandle ? pullsHandle.rows() : [];
    const pullsSnap = pullsHandle && pullsRows.length > 0 ? { rows: pullsRows } : null;
    const ghContribSnap = githubContributorsHandle?.get() ?? null;

    const desc = describeRepoPulse(pulseSnap, metaSnap, pullsSnap, {
      isGithub,
      repoContext: window.METABROWSER_REPOSITORY_CONTEXT,
      formatInteger: mb.formatInteger,
      shortCommit: mb.shortCommit,
      pulseError,
      pinStale,
      githubContributorsSnapshot: ghContribSnap,
      updatesSnapshot: updatesSnap,
    });

    const slot = container.closest(".folder-overview-panel");
    if (desc.state === "not_repo") {
      if (slot instanceof HTMLElement) {
        slot.hidden = true;
      }
      statusSlot.replaceChildren();
      statusSlot.hidden = true;
      activityList.replaceChildren();
      activityList.hidden = true;
      recentCache.clear();
      lastStatusSig = "";
      lastActivitySig = "";
      resolveInitial();
      notifyOverviewPrimarySettled(mb);
      return;
    }
    if (slot instanceof HTMLElement) {
      slot.hidden = false;
    }

    const updatesPending = Boolean(
      updatesHandle && updatesHandle.freshness() === "pending" && updatesSnap === null,
    );

    if (
      (desc.state === "loading" && desc.recentActivity.rows.length === 0) ||
      (desc.recentActivity.rows.length === 0 && updatesPending)
    ) {
      activityList.hidden = true;
      const sig = "loading";
      if (sig !== lastStatusSig) {
        lastStatusSig = sig;
        const loading = mb.createLoadingProgress("missing", "Loading recent activity");
        loading.classList.add("repo-recent-activity-loading");
        statusSlot.replaceChildren(loading);
        statusSlot.hidden = false;
      }
      return;
    }

    if (desc.state === "error") {
      activityList.hidden = true;
      const sig = JSON.stringify(["error", desc.errorMessage, desc.errorRetryable]);
      if (sig !== lastStatusSig) {
        lastStatusSig = sig;
        const alert = doc.createElement("div");
        alert.className = "notice repo-pulse-error";
        alert.setAttribute("data-severity", "error");
        alert.setAttribute("role", "alert");
        const msg = doc.createElement("span");
        msg.textContent = desc.errorMessage ?? "Could not load recent activity.";
        alert.append(msg);
        if (desc.errorRetryable) {
          const retry = doc.createElement("button");
          retry.type = "button";
          retry.className = "btn";
          retry.textContent = "Retry";
          retry.addEventListener("click", () => {
            void pulseHandle.refresh().catch(() => {});
            void updatesHandle?.refresh().catch(() => {});
          });
          alert.append(retry);
        }
        statusSlot.replaceChildren(alert);
        statusSlot.hidden = false;
      }
      resolveInitial();
      return;
    }

    if (desc.state === "empty" || desc.recentActivity.rows.length === 0) {
      activityList.hidden = true;
      const sig = "empty";
      if (sig !== lastStatusSig) {
        lastStatusSig = sig;
        const empty = doc.createElement("p");
        empty.className = "repo-pulse-empty";
        empty.textContent = "No recent activity yet in this repository.";
        statusSlot.replaceChildren(empty);
        statusSlot.hidden = false;
      }
      resolveInitial();
      notifyOverviewPrimarySettled(mb);
      return;
    }

    statusSlot.hidden = true;
    statusSlot.replaceChildren();
    lastStatusSig = "";
    activityList.hidden = false;

    const activitySig = JSON.stringify(desc.recentActivity);
    if (activitySig !== lastActivitySig) {
      lastActivitySig = activitySig;
      paintRecentActivityList(mb, doc, activityList, desc.recentActivity.rows, recentCache);
    }

    resolveInitial();
    notifyOverviewPrimarySettled(mb);
  }

  const onPinChanged = () => {
    pinChangedEventSeen = true;
    repaint();
  };
  if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
    window.addEventListener("metabrowser:pin-changed", onPinChanged);
  }

  const unsubPulse = pulseHandle.subscribe(repaint);
  const unsubMeta = metadataHandle ? metadataHandle.subscribe(repaint) : () => {};
  const unsubGhContrib = githubContributorsHandle
    ? githubContributorsHandle.subscribe(repaint)
    : () => {};
  const unsubRepoObj = isGithub
    ? mb.objects.subscribe({ type: "repository", id: "root" }, repaint)
    : () => {};
  const unsubPulls = pullsHandle ? pullsHandle.subscribe(repaint) : () => {};

  repaint();

  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let readyTimer;
  const ready = Promise.race([
    initialSettled,
    new Promise((resolve) => {
      readyTimer = setTimeout(resolve, FIRST_PULSE_WAIT_MS);
    }),
  ]).then(() => {
    clearTimeout(readyTimer);
  });

  function suspend() {
    if (disposed || suspended) {
      return;
    }
    suspended = true;
    if (typeof window !== "undefined" && typeof window.removeEventListener === "function") {
      window.removeEventListener("metabrowser:pin-changed", onPinChanged);
    }
    mb.tooltip?.hide?.(container);
  }

  function resume() {
    if (disposed || !suspended) {
      return;
    }
    suspended = false;
    if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
      window.addEventListener("metabrowser:pin-changed", onPinChanged);
    }
    if (window.MetabrowserSourcePinGuard?.hasChanged?.() === true) {
      pinChangedEventSeen = true;
      dirtyWhileSuspended = true;
    }
    if (dirtyWhileSuspended) {
      dirtyWhileSuspended = false;
      repaint();
    }
  }

  function dispose() {
    if (disposed) {
      return;
    }
    disposed = true;
    suspended = false;
    clearTimeout(readyTimer);
    resolveInitial();
    if (typeof window !== "undefined" && typeof window.removeEventListener === "function") {
      window.removeEventListener("metabrowser:pin-changed", onPinChanged);
    }
    unsubUpdates();
    unsubPulls();
    unsubRepoObj();
    unsubGhContrib();
    unsubMeta();
    unsubPulse();
    updatesHandle?.release();
    pullsHandle?.release();
    githubContributorsHandle?.release();
    metadataHandle?.release();
    pulseHandle.release();
    recentCache.clear();
  }

  if (options.signal) {
    if (options.signal.aborted) {
      dispose();
    } else {
      options.signal.addEventListener("abort", dispose, { once: true });
    }
  }

  return Object.freeze({
    dispose,
    suspend,
    resume,
    ready,
    update() {
      repaint();
    },
    async refresh() {
      /** @type {Promise<unknown>[]} */
      const jobs = [pulseHandle.refresh().catch(() => undefined)];
      if (updatesHandle) {
        jobs.push(updatesHandle.refresh().catch(() => undefined));
      }
      await Promise.all(jobs);
    },
  });
}

/**
 * Shared root-repository resolution gate for `repo.pulse` and `repo.recent-activity`:
 * returns `null` for non-root paths (`context.path !== ""`) and plain folders (`is_repo: false`).
 *
 * @param {{path?: string, raw?: unknown}} context
 */
export function resolveRepoRootPanel(context) {
  if ((context.path || "") !== "") {
    return null;
  }
  const rootKind = detectRootKind();
  if (rootKind === "folder") {
    return null;
  }
  const repoCtx = window.METABROWSER_REPOSITORY_CONTEXT;
  const isGithub = Boolean(
    repoCtx &&
      typeof repoCtx === "object" &&
      (typeof repoCtx.served_prefix !== "string" || repoCtx.served_prefix === "") &&
      typeof repoCtx.owner === "string" &&
      repoCtx.owner.length > 0 &&
      typeof repoCtx.name === "string" &&
      repoCtx.name.length > 0,
  );
  if (rootKind === null && !isGithub) {
    return null;
  }
  return Object.freeze({
    key: `repo-root:${isGithub ? "github" : "git"}`,
    data: Object.freeze({ root: true, isGithub }),
  });
}

/**
 * Create the `repo.pulse` (`Pulse Overview`) Folder Overview panel spec (amended RP-1:
 * expanded above `Recent Activity`, `File Overview`, and `README`, independently collapsible
 * with persisted collapsed state, hidden on plain folders and subfolders).
 *
 * @param {MetabrowserPublicSdk} mb
 */
export function createRepoPulsePanel(mb) {
  return Object.freeze({
    label: "Repo Summary",
    sectionName: "pulse-overview",
    placement: /** @type {const} */ ("summary"),
    order: -10,
    presentation: /** @type {const} */ ("surface"),
    required: false,
    collapsible: true,
    defaultExpanded: true,
    persistCollapsed: true,
    printable: false,
    headingAction: Object.freeze({
      label: "Full pulse",
      href: "/view/#pulse",
      viewId: "pulse",
      className: "repo-pulse-full-pulse",
    }),
    resolve: resolveRepoRootPanel,
    /** @param {HTMLElement} container @param {{path?: string, raw?: unknown}} context @param {unknown} data @param {{signal?: AbortSignal}} options */
    mount: (container, context, data, options) =>
      mountRepoPulsePanel(
        container,
        context,
        /** @type {{root?: boolean, isGithub?: boolean}} */ (data ?? {}),
        mb,
        options,
      ),
  });
}

/**
 * Create the `repo.recent-activity` (`Recent Activity`) Folder Overview panel spec (amended RP-1:
 * sibling collapsible summary section immediately after `Pulse Overview` and above `File Overview`
 * and `README`, independently collapsible with persisted collapsed state, hidden on plain folders
 * and subfolders).
 *
 * @param {MetabrowserPublicSdk} mb
 */
export function createRepoRecentActivityPanel(mb) {
  return Object.freeze({
    label: "Recent Activity",
    sectionName: "recent-activity",
    placement: /** @type {const} */ ("summary"),
    order: -5,
    presentation: /** @type {const} */ ("surface"),
    required: false,
    collapsible: true,
    defaultExpanded: true,
    persistCollapsed: true,
    printable: false,
    headingAction: Object.freeze({
      label: "All activity",
      href: "/view/#activity",
      viewId: "activity",
      className: "repo-pulse-all-activity",
    }),
    resolve: resolveRepoRootPanel,
    /** @param {HTMLElement} container @param {{path?: string, raw?: unknown}} context @param {unknown} data @param {{signal?: AbortSignal}} options */
    mount: (container, context, data, options) =>
      mountRepoRecentActivityPanel(
        container,
        context,
        /** @type {{root?: boolean, isGithub?: boolean}} */ (data ?? {}),
        mb,
        options,
      ),
  });
}
