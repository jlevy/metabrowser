// Repository Pulse & Recent Activity Overview panels (amended RP-1):
// two distinct sibling `mb.folderOverview` summary panels rendered above `File Overview`
// and `README`:
// 1. `repo.pulse` (`Pulse Overview`, `data-section="pulse-overview"`) — abbreviated
//    projection of `Pulse` (`L`): About strip + wide-pane 15 rem rail (homepage, topics,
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
  createStaticRefChip,
  deduplicateContributorTotals,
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

// Bounded Overview digest row counts (docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md).
// One shared preview cap keeps every Overview summary list balanced so README stays visible on first paint.
export const OVERVIEW_PREVIEW_LIMIT = 4;
export const OVERVIEW_TOP_CONTRIBUTORS = OVERVIEW_PREVIEW_LIMIT;
export const OVERVIEW_RECENT_ITEMS = OVERVIEW_PREVIEW_LIMIT;
export const OVERVIEW_ACTIVE_BRANCHES = OVERVIEW_PREVIEW_LIMIT;
export const OVERVIEW_RECENT_RELEASES = OVERVIEW_PREVIEW_LIMIT;
// Cap topic chips painted in the compact 15 rem Overview rail so up to 20 repository topics
// stay concise and never push the rail taller than a typical Repository Pulse body.
export const OVERVIEW_RAIL_MAX_TOPICS = 6;
// Mirrors FIRST_ROLLUP_WAIT_MS in file-overview-panel.js: fast cached pulse answers paint on
// frame 0 without growing the panel after commit; slower indexing paints the loading skeleton.
export const FIRST_PULSE_WAIT_MS = 100;
// Idle preload fires on the next idle browser frame via `requestIdleCallback` (bounded by this
// ceiling on browsers without `requestIdleCallback`), warming sibling root tabs only after
// Overview has painted and cleanly cancelling on disposal before it runs.
const OVERVIEW_IDLE_PRELOAD_TIMEOUT_MS = 1500;
// `repo-metadata` already embeds the latest 10 releases; only warm full `"github-releases"`
// pagination when the repository has more releases than that preview carries.
const OVERVIEW_RELEASES_PRELOAD_THRESHOLD = 10;
// Matches `CONTRIBUTORS_PAGE_LIMIT` in `contributors-model.js` so warming `"git-contributors"`
// hits the exact projection key `Contributors (C)` acquires on first click.
const OVERVIEW_CONTRIBUTORS_PRELOAD_LIMIT = "50";
const OVERVIEW_PRIMARY_SETTLED_EVENT = "metabrowser:overview-primary-settled";

/** @type {WeakSet<Document>} */
const preloadedTabStylesByDoc = new WeakSet();
let tabModulesPreloaded = false;
/** @type {WeakMap<MetabrowserObjectsApi, string>} */
const notifiedOverviewSettledRevByStore = new WeakMap();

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
 * Whether a GitHub projection snapshot currently carries a refresh-outcome hold (`autoPause`),
 * an active `rate_limited` hold, or `not_github` status so idle speculative warming stays silent.
 *
 * @param {unknown} snapshot
 * @returns {boolean}
 */
function isGitHubSnapshotAutoPaused(snapshot) {
  if (!snapshot || typeof snapshot !== "object") {
    return false;
  }
  const rec = /** @type {Record<string, unknown>} */ (snapshot);
  if (rec.state === "not_github") {
    return true;
  }
  const { refreshOutcomePolicy } = refreshOutcomeSdk();
  const reason = typeof rec.reason === "string" ? rec.reason : "";
  if (refreshOutcomePolicy(reason)?.autoPause === true) {
    return true;
  }
  const last =
    rec.last_refresh && typeof rec.last_refresh === "object"
      ? /** @type {Record<string, unknown>} */ (rec.last_refresh)
      : null;
  const outcome = typeof last?.outcome === "string" ? last.outcome : "";
  if (refreshOutcomePolicy(outcome)?.autoPause === true) {
    return true;
  }
  if (reason === "rate_limited" || outcome === "rate_limited") {
    const rawReset =
      typeof rec.rate_limit_reset_at === "string" && rec.rate_limit_reset_at
        ? rec.rate_limit_reset_at
        : typeof last?.reset_at === "string" && last.reset_at
          ? last.reset_at
          : null;
    if (!rawReset) {
      return true;
    }
    const resetMs = Date.parse(rawReset);
    return !Number.isFinite(resetMs) || resetMs > Date.now();
  }
  return false;
}

/**
 * Extract `releases_total` from a `"repo-metadata"` snapshot, returning `null` when unknown.
 *
 * @param {unknown} metaSnap
 * @returns {number | null}
 */
function readReleasesTotal(metaSnap) {
  if (!metaSnap || typeof metaSnap !== "object") {
    return null;
  }
  const rec = /** @type {Record<string, unknown>} */ (metaSnap);
  if (typeof rec.releases_total === "number" && Number.isFinite(rec.releases_total)) {
    return Math.max(0, Math.trunc(rec.releases_total));
  }
  const repo =
    rec.repository && typeof rec.repository === "object"
      ? /** @type {Record<string, unknown>} */ (rec.repository)
      : null;
  const standing =
    repo?.standing && typeof repo.standing === "object"
      ? /** @type {Record<string, unknown>} */ (repo.standing)
      : null;
  if (typeof standing?.releases_total === "number" && Number.isFinite(standing.releases_total)) {
    return Math.max(0, Math.trunc(standing.releases_total));
  }
  return null;
}

/**
 * Preload sibling root tab JS modules and stylesheets at idle with zero API cost.
 * Strictly invoked from Git / GitHub repository root Overview (`path === ""`, `is_repo === true`).
 *
 * @param {Document} doc
 */
export function preloadRootTabAssets(doc) {
  if (
    doc &&
    !preloadedTabStylesByDoc.has(doc) &&
    doc.head &&
    typeof doc.createElement === "function"
  ) {
    preloadedTabStylesByDoc.add(doc);
    for (const sheet of ["./pulse-tab.css", "./activity.css", "./contributors.css"]) {
      const href = new URL(sheet, import.meta.url).href;
      const exists =
        typeof doc.querySelector === "function" &&
        Boolean(
          doc.querySelector(`link[rel="stylesheet"][href="${href}"]`) ||
            doc.querySelector(`link[rel="preload"][href="${href}"]`),
        );
      if (exists) {
        continue;
      }
      const link = doc.createElement("link");
      link.rel = "preload";
      link.setAttribute("as", "style");
      link.href = href;
      doc.head.append(link);
    }
  }
  if (!tabModulesPreloaded) {
    tabModulesPreloaded = true;
    void import("./pulse-view.js").catch(() => {});
    void import("./activity-view.js").catch(() => {});
    void import("./contributors-view.js").catch(() => {});
  }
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

/** @returns {Pick<MetabrowserPublicSdk, "refreshOutcomePolicy" | "rateLimitText" | "refreshFailureText">} */
function refreshOutcomeSdk() {
  const sdk = globalThis.window?.metabrowser;
  if (!sdk || typeof sdk.refreshOutcomePolicy !== "function") {
    throw new Error("window.metabrowser refresh-outcome helpers are not loaded");
  }
  return sdk;
}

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
 *   kind: "commit" | "pull" | "branch" | "release" | "issue",
 *   icon: string,
 *   title: string,
 *   subtitle: string | null,
 *   refPill: PulseRefPill | null,
 *   commitSha: string | null,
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
 *   action: "refs" | "pulls" | "releases" | null,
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
 *     actionLabel: "Fetch" | "Retry" | "Reset saved data" | null,
 *     actionKind?: "retry" | "reset_data" | null,
 *     severity: "error" | "warning" | null,
 *   }>,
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

/**
 * Map up to `OVERVIEW_RECENT_ITEMS` rows from a cached `/api/updates` snapshot into Overview
 * `RecentActivityRow` records so `Recent Activity` can paint immediately without waiting on
 * `git-pulse` indexing to complete.
 *
 * @param {unknown} updatesSnapshot
 * @param {ReturnType<typeof parseGitHubIdentityLookup>} ghLookup
 * @param {(oid: string) => string} fmtCommit
 * @returns {RecentActivityRow[]}
 */
function mapUpdatesRowsToRecentActivity(updatesSnapshot, ghLookup, fmtCommit) {
  /** @type {RecentActivityRow[]} */
  const updatesMapped = [];
  const rawUpdatesRows =
    updatesSnapshot &&
    typeof updatesSnapshot === "object" &&
    Array.isArray(/** @type {Record<string, unknown>} */ (updatesSnapshot).rows)
      ? /** @type {readonly unknown[]} */ (
          /** @type {Record<string, unknown>} */ (updatesSnapshot).rows
        )
      : [];
  for (const raw of rawUpdatesRows) {
    if (updatesMapped.length >= OVERVIEW_RECENT_ITEMS) {
      break;
    }
    if (!raw || typeof raw !== "object") {
      continue;
    }
    const rec = /** @type {Record<string, unknown>} */ (raw);
    const rowType = rec.type === "update" ? "update" : rec.type === "event" ? "event" : null;
    const id = typeof rec.id === "string" && rec.id ? rec.id : "";
    const title = typeof rec.title === "string" && rec.title.trim() ? rec.title.trim() : "";
    if (!rowType || !id || !title) {
      continue;
    }
    const subjectObj =
      rec.subject && typeof rec.subject === "object"
        ? /** @type {Record<string, unknown>} */ (rec.subject)
        : null;
    const subjectType = typeof subjectObj?.type === "string" ? subjectObj.type : "";
    let primaryKind = "commit";
    if (rowType === "event" && typeof rec.kind === "string" && rec.kind) {
      primaryKind = rec.kind;
    } else if (rowType === "update") {
      const countsObj =
        rec.counts && typeof rec.counts === "object"
          ? /** @type {Record<string, unknown>} */ (rec.counts)
          : {};
      if (typeof countsObj.pushes === "number" || typeof countsObj.commits === "number") {
        primaryKind = typeof countsObj.pushes === "number" ? "push" : "commit";
      } else if (typeof countsObj.comments === "number") {
        primaryKind = subjectType === "issue" ? "issue-comment" : "comment";
      } else if (typeof countsObj.reviews === "number") {
        primaryKind = "approved";
      } else if (subjectType === "pull-request") {
        primaryKind = "comment";
      } else if (subjectType === "issue") {
        primaryKind = "issue-comment";
      } else if (subjectType === "release") {
        primaryKind = "release";
      } else if (subjectType === "commit") {
        primaryKind = "commit";
      } else {
        const firstKey = Object.keys(countsObj)[0];
        if (firstKey) {
          primaryKind = firstKey;
        }
      }
    }
    /** @type {RecentActivityRow["kind"]} */
    let kind = "commit";
    let icon = "gitCommitHorizontal";
    if (
      primaryKind === "opened" ||
      primaryKind === "merged" ||
      primaryKind === "closed" ||
      primaryKind === "approved" ||
      primaryKind === "changes-requested" ||
      primaryKind === "comment"
    ) {
      kind = "pull";
      icon = "pull";
    } else if (
      primaryKind === "issue-opened" ||
      primaryKind === "issue-closed" ||
      primaryKind === "issue-comment"
    ) {
      kind = "issue";
      icon = "issue";
    } else if (primaryKind === "release") {
      kind = "release";
      icon = "tag";
    } else if (
      primaryKind === "branch-created" ||
      primaryKind === "branch-deleted" ||
      primaryKind === "force-push" ||
      primaryKind === "ref-moved" ||
      primaryKind === "tag-created"
    ) {
      kind = "branch";
      icon = primaryKind === "tag-created" ? "tag" : "gitBranch";
    }
    const detailObj =
      rec.detail && typeof rec.detail === "object"
        ? /** @type {Record<string, unknown>} */ (rec.detail)
        : null;
    /** @type {PulseRefPill | null} */
    let refPill = null;
    if (typeof detailObj?.tag_name === "string" && detailObj.tag_name.trim()) {
      refPill = buildPulseRefPill(detailObj.tag_name, "tag");
    } else if (typeof detailObj?.branch === "string" && detailObj.branch.trim()) {
      refPill = buildPulseRefPill(detailObj.branch, "local");
    } else if (subjectType === "ref" && typeof subjectObj?.id === "string") {
      refPill = buildPulseRefPill(subjectObj.id, "local");
    }
    const fullCommitOid =
      subjectType === "commit" && typeof subjectObj?.id === "string" && subjectObj.id.trim()
        ? subjectObj.id.trim()
        : typeof detailObj?.sha === "string" && detailObj.sha.trim()
          ? detailObj.sha.trim()
          : null;
    const commitSha = fullCommitOid ? fmtCommit(fullCommitOid) : null;
    const relHref = safeRelativeHref(rec.href);
    const extHref = relHref ? null : safeHttpUrl(rec.href);
    const normalizedActor = normalizeActorWithLookup(rec.actor, ghLookup, {
      commitOid: fullCommitOid,
    });
    const updatedAt = typeof rec.updated_at === "string" ? rec.updated_at : null;
    updatesMapped.push(
      Object.freeze({
        id: `${rowType}:${id}`,
        kind,
        icon,
        title,
        subtitle: null,
        refPill,
        commitSha,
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

  // Metadata status notice derived from the shared `REFRESH_OUTCOME_POLICIES` table.
  // Never reads `last_refresh.message` into reader UI; cache-compatibility failures surface
  // even when stale standing is present so they cannot go silent.
  const metaState = typeof meta?.state === "string" ? meta.state : standing ? "current" : "absent";
  const metaReason = typeof meta?.reason === "string" ? meta.reason : "";
  const lastRefresh =
    meta?.last_refresh && typeof meta.last_refresh === "object"
      ? /** @type {Record<string, unknown>} */ (meta.last_refresh)
      : null;
  const lastOutcome = typeof lastRefresh?.outcome === "string" ? lastRefresh.outcome : "";

  let showNotice = false;
  /** @type {string | null} */
  let noticeText = null;
  /** @type {"Fetch" | "Retry" | "Reset saved data" | null} */
  let actionLabel = null;
  /** @type {"retry" | "reset_data" | null} */
  let actionKind = null;
  /** @type {"error" | "warning" | null} */
  let severity = null;

  const hasMetaError = Boolean(options.metadataError);
  const pinStale = options.pinStale === true;
  if (isGithub && meta && meta.refreshing !== true && !pinStale) {
    const sdk = refreshOutcomeSdk();
    const lastPolicy = sdk.refreshOutcomePolicy(lastOutcome);
    const reasonPolicy = sdk.refreshOutcomePolicy(metaReason);
    const outcome = lastPolicy !== null ? lastOutcome : reasonPolicy !== null ? metaReason : "";
    const policy = lastPolicy ?? reasonPolicy;
    const isCacheFailure =
      outcome === "newer_cache" || outcome === "unknown_cache" || outcome === "cache_unwritable";
    const lastRefresh =
      meta.last_refresh && typeof meta.last_refresh === "object"
        ? /** @type {{reset_at?: unknown}} */ (meta.last_refresh)
        : null;
    const resetAt = typeof lastRefresh?.reset_at === "string" ? lastRefresh.reset_at : null;
    if (policy?.noticeVisible && (!standing || isCacheFailure)) {
      showNotice = true;
      noticeText =
        outcome === "rate_limited"
          ? sdk.rateLimitText(resetAt)
          : sdk.refreshFailureText(outcome, {}, "Could not load GitHub repository metadata.");
      actionLabel =
        policy.action === "reset_data"
          ? "Reset saved data"
          : policy.action === "retry"
            ? "Retry"
            : null;
      actionKind =
        policy.action === "reset_data" ? "reset_data" : policy.action === "retry" ? "retry" : null;
      severity = policy.severity;
    }
  }
  if (isGithub && !standing && !showNotice && hasMetaError && !pinStale) {
    showNotice = true;
    noticeText = "Could not load GitHub repository metadata.";
    actionLabel = "Retry";
    actionKind = "retry";
    severity = "error";
  }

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
  const hasRail = Boolean(
    homepage || topics.length > 0 || recentReleases.length > 0 || communityFiles.length > 0,
  );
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
  const metaPending =
    isGithub &&
    !standing &&
    !hasMetaError &&
    !pinStale &&
    (meta === null ||
      meta.refreshing === true ||
      (metaState === "absent" && metaReason === "not_cached" && lastRefresh === null));
  const metadataStatus = Object.freeze({
    state: metaState,
    pending: metaPending,
    showNotice,
    noticeText,
    actionLabel,
    ...(actionKind !== null ? { actionKind } : {}),
    severity,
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

  const progress =
    pulse?.progress && typeof pulse.progress === "object"
      ? /** @type {Record<string, unknown>} */ (pulse.progress)
      : null;
  const progressState = typeof progress?.state === "string" ? progress.state : "";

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
    typeof standing?.open_issues === "number" &&
    Number.isFinite(standing.open_issues)
  ) {
    const openIssues = Math.max(0, Math.trunc(standing.open_issues));
    counts.push(
      Object.freeze({
        kind: "issues",
        count: openIssues,
        label: openIssues === 1 ? "open issue" : "open issues",
        href: repoUrl ? safeHttpUrl(`${repoUrl.replace(/\/+$/, "")}/issues`) : null,
        external: true,
        action: null,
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
  );

  /** @type {RecentActivityRow[]} */
  const activityCandidates = [];
  /** @type {Set<string>} */
  const seenActivityKeys = new Set();

  if (updatesMapped.length === 0 && latestCommit) {
    seenActivityKeys.add(`commit:${latestCommit.id}`);
    activityCandidates.push(
      Object.freeze({
        id: `commit:${latestCommit.id}`,
        kind: "commit",
        icon: "gitCommitHorizontal",
        title: latestCommit.title,
        subtitle: defaultBranch
          ? `${defaultBranch} · ${latestCommit.shortId}`
          : latestCommit.shortId,
        refPill: defaultBranch ? buildPulseRefPill(defaultBranch, "local") : null,
        commitSha: latestCommit.shortId,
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
    activityCandidates.push(
      Object.freeze({
        id: key,
        kind: "pull",
        icon: "pull",
        title,
        subtitle: `#${id}`,
        refPill: null,
        commitSha: null,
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
      activityCandidates.push(
        Object.freeze({
          id: key,
          kind: "release",
          icon: "tag",
          title:
            latestRelease.title !== latestRelease.tagName
              ? `${latestRelease.tagName} — ${latestRelease.title}`
              : `Release ${latestRelease.tagName}`,
          subtitle: latestRelease.isPrerelease ? "Pre-release" : "Release",
          refPill: buildPulseRefPill(latestRelease.tagName, "tag"),
          commitSha: null,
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
    activityCandidates.push(
      Object.freeze({
        id: key,
        kind: "branch",
        icon: "gitBranch",
        title: `Branch ${name}`,
        subtitle: fmtCommit(oid),
        refPill: buildPulseRefPill(name, "local"),
        commitSha: fmtCommit(oid),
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

  activityCandidates.sort((a, b) => {
    const ea = a.updatedEpoch ?? -1;
    const eb = b.updatedEpoch ?? -1;
    if (eb !== ea) {
      return eb - ea;
    }
    return a.id.localeCompare(b.id);
  });
  const recentRows =
    updatesMapped.length > 0
      ? Object.freeze(updatesMapped.slice(0, OVERVIEW_RECENT_ITEMS))
      : Object.freeze(activityCandidates.slice(0, OVERVIEW_RECENT_ITEMS));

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
 * Switch to a main navigation tab (`git` or `pulls`) or open an internal route cleanly.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {"git" | "pulls"} tabId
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

  const aboutEl = doc.createElement("div");
  aboutEl.className = "repo-pulse-about";
  aboutEl.hidden = true;

  const historyEl = doc.createElement("div");
  historyEl.className = "repo-pulse-history";

  const digestEl = doc.createElement("div");
  digestEl.className = "repo-pulse-digest";
  digestEl.hidden = true;

  const contributorsCol = doc.createElement("div");
  contributorsCol.className = "repo-pulse-col repo-pulse-contributors";
  const contributorsColHead = doc.createElement("div");
  contributorsColHead.className = "repo-pulse-col-head";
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
  branchesColHead.className = "repo-pulse-col-head";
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
  mainEl.append(noticeSlot, aboutEl, historyEl, digestEl);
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
  let lastOverviewEnrichSig = "";
  if (isGithub) {
    void import("./contributors-model.js")
      .then((mod) => {
        if (disposed) {
          return;
        }
        contributorsModel = mod;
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
  let lastNoticeSig = "";
  let lastAboutSig = "";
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
    const sig = JSON.stringify(status);
    if (sig === lastNoticeSig) {
      return;
    }
    lastNoticeSig = sig;
    if (!status.showNotice || !status.noticeText) {
      noticeSlot.hidden = true;
      noticeSlot.replaceChildren();
      return;
    }
    const notice = doc.createElement("div");
    notice.className = "notice repo-pulse-notice";
    if (status.severity === "error") {
      notice.setAttribute("data-severity", "error");
      notice.setAttribute("role", "alert");
    } else {
      notice.setAttribute("data-severity", "warning");
      notice.setAttribute("role", "status");
    }
    const text = doc.createElement("span");
    text.textContent = status.noticeText;
    notice.append(text);
    if (status.actionLabel && metadataHandle) {
      const btn = doc.createElement("button");
      btn.type = "button";
      btn.className = "btn";
      btn.textContent = status.actionLabel;
      btn.addEventListener("click", () => {
        if (status.actionKind === "reset_data") {
          btn.disabled = true;
          void fetch("/api/plugin/github/cache-clear", {
            method: "POST",
            headers: { "content-type": "application/json" },
            body: "{}",
          })
            .then((response) => {
              if (!response.ok) {
                text.textContent = "Could not reset saved GitHub data.";
                btn.disabled = false;
                return;
              }
              return metadataHandle.refresh().catch(() => {});
            })
            .catch(() => {
              text.textContent = "Could not reset saved GitHub data.";
              btn.disabled = false;
            });
          return;
        }
        void metadataHandle.refresh().catch(() => {});
      });
      notice.append(btn);
    }
    noticeSlot.replaceChildren(notice);
    noticeSlot.hidden = false;
  }

  /**
   * @param {RepoPulseDescription["about"]} about
   * @param {boolean} metadataPending
   */
  function paintAboutAndRail(about, metadataPending) {
    const reserveAbout = metadataPending && !about.description;
    const aboutSig = JSON.stringify([about.description, reserveAbout]);
    if (aboutSig !== lastAboutSig) {
      lastAboutSig = aboutSig;
      if (about.description) {
        const p = doc.createElement("p");
        p.className = "repo-pulse-description";
        p.textContent = about.description;
        if (about.description.length > 80) {
          p.setAttribute("data-tip-text", about.description);
        }
        aboutEl.replaceChildren(p);
        aboutEl.hidden = false;
      } else if (reserveAbout) {
        aboutEl.replaceChildren();
        aboutEl.hidden = false;
      } else {
        aboutEl.replaceChildren();
        aboutEl.hidden = true;
      }
    }

    const railSig = JSON.stringify({
      homepage: about.homepage,
      topics: about.topics,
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
    if (about.homepage) {
      const section = doc.createElement("div");
      section.className = "repo-pulse-rail-group";
      const link = doc.createElement("a");
      link.className = "repo-pulse-rail-link repo-pulse-homepage";
      link.setAttribute("href", about.homepage.url);
      link.setAttribute("target", "_blank");
      link.setAttribute("rel", "noopener noreferrer");
      link.setAttribute("data-tip-text", about.homepage.url);
      link.textContent = about.homepage.label;
      section.append(link);
      railNodes.push(section);
    }
    if (about.topics.length > 0) {
      const section = doc.createElement("div");
      section.className = "repo-pulse-rail-group repo-pulse-topics";
      const visibleTopics = about.topics.slice(0, OVERVIEW_RAIL_MAX_TOPICS);
      const hiddenTopics = about.topics.slice(OVERVIEW_RAIL_MAX_TOPICS);
      for (const topic of visibleTopics) {
        const chip = doc.createElement("span");
        chip.className = "repo-pulse-topic";
        chip.textContent = topic;
        section.append(chip);
      }
      if (hiddenTopics.length > 0) {
        const moreChip = doc.createElement("span");
        moreChip.className = "repo-pulse-topic repo-pulse-topic-more";
        moreChip.textContent = `+${mb.formatInteger(hiddenTopics.length)} more`;
        moreChip.setAttribute("data-tip-text", hiddenTopics.join(", "));
        section.append(moreChip);
      }
      railNodes.push(section);
    }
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
      head.className = "repo-pulse-rail-releases-head";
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

    // 4. Issues KPI (GitHub) -> external GitHub Issues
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

  // Idle root-Overview preloader: strictly gated on repository root (`path === ""`,
  // `is_repo === true`, `!pinStale`) after Overview's initial paint settles.
  /** @type {MetabrowserProjectionHandle[]} */
  const preloadHandles = [];
  /** @type {(() => void) | null} */
  let cancelIdlePreload = null;
  /** @type {(() => void) | null} */
  let cancelReleasesPreload = null;
  let idlePreloadScheduled = false;
  let idlePreloadExecuted = false;
  let releasesPreloadScheduled = false;

  function clearIdlePreload() {
    if (cancelIdlePreload) {
      cancelIdlePreload();
      cancelIdlePreload = null;
    }
    if (cancelReleasesPreload) {
      cancelReleasesPreload();
      cancelReleasesPreload = null;
    }
    for (const handle of preloadHandles.splice(0)) {
      handle.release();
    }
  }

  /**
   * Schedule an idle callback via `mb.whenIdle` when available, ignoring stripped browserless
   * sandboxes whose VM global omits `performance` / `requestIdleCallback`.
   *
   * @param {() => void} fn
   * @returns {(() => void) | null}
   */
  function scheduleIdleTask(fn) {
    if (typeof mb.whenIdle !== "function") {
      return null;
    }
    try {
      return mb.whenIdle(fn, { timeout: OVERVIEW_IDLE_PRELOAD_TIMEOUT_MS });
    } catch {
      return null;
    }
  }

  /** @param {unknown} metaSnap */
  function maybeScheduleReleasesPreload(metaSnap) {
    if (
      !isGithub ||
      !isRootPath ||
      disposed ||
      releasesPreloadScheduled ||
      !idlePreloadExecuted ||
      pinChangedEventSeen ||
      window.MetabrowserSourcePinGuard?.hasChanged?.() === true ||
      typeof mb.whenIdle !== "function"
    ) {
      return;
    }
    if (isGitHubSnapshotAutoPaused(metaSnap)) {
      return;
    }
    const releasesTotal = readReleasesTotal(metaSnap);
    if (releasesTotal === null || releasesTotal <= OVERVIEW_RELEASES_PRELOAD_THRESHOLD) {
      return;
    }
    releasesPreloadScheduled = true;
    cancelReleasesPreload = scheduleIdleTask(() => {
      cancelReleasesPreload = null;
      if (
        disposed ||
        pinChangedEventSeen ||
        window.MetabrowserSourcePinGuard?.hasChanged?.() === true
      ) {
        return;
      }
      try {
        preloadHandles.push(
          mb.objects.projection({ name: "github-releases" }, { speculative: true }),
        );
      } catch {
        // Projection not registered in stripped harnesses.
      }
    });
  }

  function scheduleRootIdlePreload() {
    if (
      !isRootPath ||
      disposed ||
      idlePreloadScheduled ||
      detectRootKind() === "folder" ||
      typeof mb.whenIdle !== "function"
    ) {
      return;
    }
    idlePreloadScheduled = true;
    cancelIdlePreload = scheduleIdleTask(() => {
      cancelIdlePreload = null;
      if (
        disposed ||
        !isRootPath ||
        detectRootKind() === "folder" ||
        pinChangedEventSeen ||
        window.MetabrowserSourcePinGuard?.hasChanged?.() === true
      ) {
        return;
      }
      const livePulse = pulseHandle.get();
      if (
        !livePulse ||
        typeof livePulse !== "object" ||
        /** @type {Record<string, unknown>} */ (livePulse).is_repo === false
      ) {
        return;
      }
      idlePreloadExecuted = true;
      // 1. Zero-API-cost asset prefetch (tab modules + stylesheets).
      preloadRootTabAssets(doc);
      // 2. Local Git projection warming (0 GitHub API cost).
      try {
        preloadHandles.push(
          mb.objects.projection({
            name: "git-pulse",
            params: { window: "30d", scope: "default", include_churn: "1", sync: "0" },
          }),
        );
      } catch {
        // Ignore when projection is unavailable.
      }
      try {
        preloadHandles.push(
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
        );
      } catch {
        // Ignore when projection is unavailable.
      }
      // 3. Speculative GitHub warming (<= 3 core pts total, 0 GraphQL pts, honoring autoPause).
      if (isGithub) {
        const currentMeta =
          metadataHandle?.get() ?? mb.objects.get({ type: "repository", id: "root" }) ?? null;
        if (!isGitHubSnapshotAutoPaused(currentMeta)) {
          try {
            preloadHandles.push(
              mb.objects.projection(
                { name: "github-activity", params: { window: "30d" } },
                { speculative: true },
              ),
            );
          } catch {
            // Ignore when projection is unavailable.
          }
          maybeScheduleReleasesPreload(currentMeta);
        }
      }
    });
  }

  function repaint() {
    if (disposed) {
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
    const metadataError = metadataHandle
      ? (metadataHandle.error() ?? (metadataHandle.freshness() === "error" ? true : null))
      : null;
    const pullsRows = pullsHandle ? pullsHandle.rows() : [];
    const pullsSnap = pullsHandle && pullsRows.length > 0 ? { rows: pullsRows } : null;
    const ghContribSnap = githubContributorsHandle?.get() ?? null;

    // Trigger one bounded speculative top-5 OID enrichment once pulse resolves on GitHub roots.
    if (
      isGithub &&
      !pinStale &&
      githubContributorsHandle &&
      contributorsModel &&
      pulseSnap &&
      typeof pulseSnap === "object" &&
      ghContribSnap &&
      !contributorsModel.isGitHubEnrichmentHeld(ghContribSnap)
    ) {
      const ghRec = /** @type {Record<string, unknown>} */ (ghContribSnap);
      const pulseRec = /** @type {Record<string, unknown>} */ (pulseSnap);
      const rawTop = Array.isArray(pulseRec.top_contributors) ? pulseRec.top_contributors : [];
      if (ghRec.refreshing !== true && rawTop.length > 0) {
        const targets = contributorsModel.collectEnrichmentTargets(rawTop, ghContribSnap, {
          maxBatch: OVERVIEW_TOP_CONTRIBUTORS * 2,
        });
        if (targets.sampleOids.length > 0 || targets.logins.length > 0) {
          const enrichSig = JSON.stringify(targets);
          if (enrichSig !== lastOverviewEnrichSig) {
            lastOverviewEnrichSig = enrichSig;
            void githubContributorsHandle
              .refresh({
                sample_oids: [...targets.sampleOids],
                logins: [...targets.logins],
                speculative: true,
              })
              .catch(() => {});
          }
        }
      }
    }

    const desc = describeRepoPulse(pulseSnap, metaSnap, pullsSnap, {
      isGithub,
      repoContext: window.METABROWSER_REPOSITORY_CONTEXT,
      rootFiles: currentRootFiles(),
      formatInteger: mb.formatInteger,
      shortCommit: mb.shortCommit,
      pulseError,
      metadataError,
      pinStale,
      githubContributorsSnapshot: ghContribSnap,
      mergeOverviewTopContributors: contributorsModel?.mergeOverviewTopContributors,
      commitBarsSnapshot: commitBarsSnap,
    });

    const slot = container.closest(".folder-overview-panel");
    if (desc.state === "not_repo") {
      if (slot instanceof HTMLElement) {
        slot.hidden = true;
      }
      noticeSlot.replaceChildren();
      noticeSlot.hidden = true;
      aboutEl.replaceChildren();
      aboutEl.hidden = true;
      railEl.replaceChildren();
      railEl.hidden = true;
      historyEl.replaceChildren();
      contributorsList.replaceChildren();
      branchesList.replaceChildren();
      branchesCol.hidden = true;
      contributorCache.clear();
      digestEl.hidden = true;
      lastNoticeSig = "";
      lastAboutSig = "";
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

    paintNotice(desc.metadataStatus);
    paintAboutAndRail(desc.about, desc.metadataStatus.pending);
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
      maybeScheduleReleasesPreload(metaSnap);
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

  function dispose() {
    if (disposed) {
      return;
    }
    disposed = true;
    clearIdlePreload();
    clearTimeout(readyTimer);
    resolveInitial();
    if (typeof window !== "undefined" && typeof window.removeEventListener === "function") {
      window.removeEventListener("metabrowser:pin-changed", onPinChanged);
    }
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
    ready,
    update() {
      repaint();
    },
    async refresh() {
      lastOverviewEnrichSig = "";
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

  function dispose() {
    if (disposed) {
      return;
    }
    disposed = true;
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
