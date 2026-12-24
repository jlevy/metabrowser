// Pure DOM-free model for the `Activity` (`Y`) root folder view.
//
// Projects the shared `mb.objects` snapshots (`"git-pulse"`, `"updates"`, and on GitHub
// roots `"github-activity"`, `"github-releases"`, and `"repo-metadata"`) alongside
// `/api/source/refs` branch/tag listings into one frozen view description covering Band 1
// (Pulse Summary), Band 2 (Standalone Releases), Band 3 (Two-Column Branches and Tags),
// and Band 4 (Unified News Feed).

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

export const ACTIVITY_WINDOWS = Object.freeze([
  Object.freeze({ id: "24h", label: "24h" }),
  Object.freeze({ id: "7d", label: "7d" }),
  Object.freeze({ id: "30d", label: "30d" }),
  Object.freeze({ id: "90d", label: "90d" }),
  Object.freeze({ id: "1y", label: "1y" }),
  Object.freeze({ id: "all", label: "All" }),
]);

export const ACTIVITY_DEFAULT_WINDOW = "30d";
// Net default-branch churn is bounded to windows <= 90d so `git diff --shortstat` stays fast.
export const ACTIVITY_CHURN_WINDOWS = new Set(["24h", "7d", "30d", "90d"]);
// Matches `UPDATES_DEFAULT_LIMIT` in `src/metabrowser/settings.py`.
export const ACTIVITY_FEED_PAGE_LIMIT = 50;
// Matches `REPO_ACTIVITY_BRANCHES_MAX` in `src/metabrowser/settings.py`.
export const ACTIVITY_MAX_BRANCHES_QUERY = 20;
// Matches `_MAX_BRANCH_LEN` in `src/metabrowser/builtin_plugins/github/activity.py`.
export const ACTIVITY_MAX_BRANCH_NAME_CHARS = 256;
// Concise inline preview cap for Band 2 Releases before expanding with "Show all" / "Load more".
export const ACTIVITY_RELEASES_PREVIEW_LIMIT = 5;
// Initial visible items per column in Band 3 Branches | Tags before expanding inline.
export const ACTIVITY_REFS_COLUMN_INITIAL_LIMIT = 15;

export const WEEKDAY_LABELS = Object.freeze(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]);

export const ACTIVITY_KIND_GROUPS = Object.freeze([
  Object.freeze({
    id: "all",
    label: "All",
    kinds: Object.freeze([]),
    githubOnly: false,
  }),
  Object.freeze({
    id: "commits",
    label: "Commits",
    kinds: Object.freeze(["commit", "push"]),
    githubOnly: false,
  }),
  Object.freeze({
    id: "pulls",
    label: "Pull Requests",
    kinds: Object.freeze([
      "opened",
      "merged",
      "closed",
      "approved",
      "changes-requested",
      "comment",
    ]),
    githubOnly: true,
  }),
  Object.freeze({
    id: "refs",
    label: "Branches and Tags",
    kinds: Object.freeze([
      "branch-created",
      "branch-deleted",
      "force-push",
      "ref-moved",
      "tag-created",
    ]),
    githubOnly: false,
  }),
  Object.freeze({
    id: "releases",
    label: "Releases",
    kinds: Object.freeze(["release"]),
    githubOnly: true,
  }),
  Object.freeze({
    id: "issues",
    label: "Issues",
    kinds: Object.freeze(["issue-opened", "issue-closed", "issue-comment"]),
    githubOnly: true,
  }),
]);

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

const SIGNED_OUT_OUTCOMES = new Set(["not_logged_in", "gh_missing"]);

/** @returns {Pick<MetabrowserPublicSdk, "isKnownRefreshFailure" | "refreshOutcomePolicy" | "rateLimitText" | "refreshFailureText">} */
function refreshOutcomeSdk() {
  const sdk = globalThis.window?.metabrowser;
  if (!sdk || typeof sdk.refreshOutcomePolicy !== "function") {
    throw new Error("window.metabrowser refresh-outcome helpers are not loaded");
  }
  return sdk;
}

/**
 * @typedef {"24h" | "7d" | "30d" | "90d" | "1y" | "all"} ActivityWindow
 * @typedef {"default" | "all"} ActivityScope
 * @typedef {"all" | "commits" | "pulls" | "refs" | "releases" | "issues"} ActivityKindGroupId
 * @typedef {"neutral" | "success" | "warning" | "danger" | "info" | "merged"} ActivityTone
 *
 * @typedef {Readonly<{
 *   start: string,
 *   end: string,
 *   label: string,
 * }>} ActivityBucketFilter
 *
 * @typedef {Readonly<{
 *   matched: boolean,
 *   section: "releases" | "refs" | null,
 *   actor: string | null,
 * }>} ParsedActivityFragment
 *
 * @typedef {Readonly<{
 *   name: string,
 *   label: string,
 *   kind: "local" | "remote" | "tag",
 *   ref?: string,
 * }>} ActivityRefPill
 *
 * @typedef {Readonly<{
 *   start: string,
 *   end: string,
 *   commits: number,
 *   authors: number,
 *   heightPct: number,
 *   selected: boolean,
 *   label: string,
 *   tooltip: string,
 * }>} ActivityCadenceBucket
 *
 * @typedef {Readonly<{
 *   index: number,
 *   label: string,
 *   commits: number,
 *   heightPct: number,
 *   tooltip: string,
 * }>} ActivityWeekdayBar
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
 * }>} ActivityReleaseItem
 *
 * @typedef {Readonly<{
 *   number: number,
 *   title: string,
 *   state: "open" | "draft" | "merged" | "closed",
 *   href: string,
 * }>} ActivityBranchPullChip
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
 *   pulls: readonly ActivityBranchPullChip[],
 *   pullsTotal: number,
 * }>} ActivityBranchItem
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
 * }>} ActivityTagItem
 *
 * @typedef {Readonly<{
 *   id: ActivityKindGroupId,
 *   label: string,
 *   kinds: readonly string[],
 *   count: number,
 *   active: boolean,
 * }>} ActivityKindChip
 *
 * @typedef {Readonly<{
 *   id: string,
 *   label: string,
 *   state: string,
 *   coversSince: string | null,
 *   coversSinceLabel: string | null,
 *   reason: string | null,
 * }>} ActivitySourceItem
 *
 * @typedef {Readonly<{
 *   type: "event" | "update",
 *   id: string,
 *   kind: string,
 *   icon: string,
 *   badge: string,
 *   tone: ActivityTone,
 *   title: string,
 *   pill: string | null,
 *   refPill: ActivityRefPill | null,
 *   baseRef: ActivityRefPill | null,
 *   commitSha: string | null,
 *   detailText: string | null,
 *   actorName: string | null,
 *   actorLogin: string | null,
 *   avatarUrl: string | null,
 *   updatedAt: string | null,
 *   updatedEpoch: number | null,
 *   href: string,
 *   external: boolean,
 *   expandable: boolean,
 *   memberCount: number,
 *   membersTruncated: boolean,
 * }>} ActivityFeedRowDescription
 *
 * @typedef {Readonly<{
 *   window: ActivityWindow,
 *   scope: ActivityScope,
 *   kindGroup: ActivityKindGroupId,
 *   actorFilter: string | null,
 *   activeBucket: ActivityBucketFilter | null,
 *   cadenceMode?: "auto" | "commits" | "cadence",
 * }>} ActivityUiState
 *
 * @typedef {Readonly<{
 *   status: "loading" | "ready" | "empty" | "not_repo" | "error",
 *   errorMessage: string | null,
 *   errorRetryable: boolean,
 *   isGithub: boolean,
 *   window: ActivityWindow,
 *   scope: ActivityScope,
 *   defaultBranch: string | null,
 *   kindGroup: ActivityKindGroupId,
 *   actorFilter: string | null,
 *   actorLabel: string | null,
 *   activeBucket: ActivityBucketFilter | null,
 *   shallow: boolean,
 *   shallowSince: string | null,
 *   truncated: boolean,
 *   freshness: Readonly<{
 *     updatedAt: string | null,
 *     updatedEpoch: number | null,
 *     refreshing: boolean,
 *   }>,
 *   githubNotice: Readonly<{
 *     show: boolean,
 *     severity: "warning" | "error" | null,
 *     message: string | null,
 *     actionLabel: "Fetch" | "Retry" | null,
 *   }>,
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
 *       buckets: readonly ActivityCadenceBucket[],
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
 *       days: readonly ActivityWeekdayBar[],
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
 *     items: readonly ActivityReleaseItem[],
 *   }>,
 *   branches: Readonly<{
 *     total: number,
 *     items: readonly ActivityBranchItem[],
 *   }>,
 *   tags: Readonly<{
 *     total: number,
 *     items: readonly ActivityTagItem[],
 *   }>,
 *   feed: Readonly<{
 *     kindChips: readonly ActivityKindChip[],
 *     coverage: readonly ActivitySourceItem[],
 *     coverageSummary: string | null,
 *     rows: readonly MetabrowserObjectRecord[],
 *     hasMore: boolean,
 *     nextAfter: string | null,
 *     loading: boolean,
 *     error: Readonly<{message: string, retryable: boolean}> | null,
 *     emptyText: string,
 *   }>,
 * }>} ActivityViewDescription
 */

/** @param {number} value @returns {string} */
function fallbackFormatInteger(value) {
  const n = Math.trunc(Number.isFinite(value) ? value : 0);
  return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

/** @param {string} value @returns {string} */
function fallbackShortCommit(value) {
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
 * Validate whether *value* is a supported Activity window token.
 *
 * @param {unknown} value
 * @returns {value is ActivityWindow}
 */
export function isActivityWindow(value) {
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
 * Parse `#activity`, `#activity-releases`, `#activity-refs`, `#activity&actor=...`, or
 * `#activity?actor=...`.
 *
 * @param {string | null | undefined} fragment
 * @returns {ParsedActivityFragment}
 */
export function parseActivityFragment(fragment) {
  if (typeof fragment !== "string" || !fragment) {
    return Object.freeze({ matched: false, section: null, actor: null });
  }
  let raw = fragment.startsWith("#") ? fragment.slice(1) : fragment;
  if (/^activity%2[6f]|^activity%3f/i.test(raw)) {
    try {
      raw = decodeURIComponent(raw);
    } catch {
      // Keep raw string when percent-encoding is malformed.
    }
  }
  if (raw === "activity") {
    return Object.freeze({ matched: true, section: null, actor: null });
  }
  if (raw === "activity-releases") {
    return Object.freeze({ matched: true, section: "releases", actor: null });
  }
  if (raw === "activity-refs") {
    return Object.freeze({ matched: true, section: "refs", actor: null });
  }
  if (/^activity[?&]/.test(raw)) {
    const params = new URLSearchParams(raw.slice("activity".length + 1));
    const rawActor = params.get("actor")?.trim() ?? "";
    const actor = rawActor && rawActor.length <= 128 && !/\p{Cc}/u.test(rawActor) ? rawActor : null;
    const rawSection = params.get("section");
    const section = rawSection === "releases" || rawSection === "refs" ? rawSection : null;
    return Object.freeze({ matched: true, section, actor });
  }
  return Object.freeze({ matched: false, section: null, actor: null });
}

/**
 * Format a canonical Activity URL fragment for `mb.navigation.open`.
 *
 * @param {{section?: "releases" | "refs" | null, actor?: string | null}} [options]
 * @returns {string}
 */
export function formatActivityFragment(options = {}) {
  const actor = typeof options.actor === "string" ? options.actor.trim() : "";
  const section =
    options.section === "releases" || options.section === "refs" ? options.section : null;
  if (section === "releases" && !actor) {
    return "activity-releases";
  }
  if (section === "refs" && !actor) {
    return "activity-refs";
  }
  if (actor) {
    const tail = section ? `&section=${section}` : "";
    return `activity&actor=${encodeURIComponent(actor)}${tail}`;
  }
  return "activity";
}

/**
 * Format a concise display label for an active contributor filter chip.
 *
 * @param {string | null} actorFilter
 * @param {string | null} [resolvedName]
 * @returns {string | null}
 */
export function formatActorChipLabel(actorFilter, resolvedName = null) {
  if (!actorFilter) {
    return null;
  }
  if (resolvedName?.trim()) {
    return resolvedName.trim();
  }
  if (actorFilter.startsWith("gh:") && actorFilter.length > 3) {
    return `@${actorFilter.slice(3)}`;
  }
  if (actorFilter.startsWith("git:")) {
    return "Selected contributor";
  }
  return actorFilter;
}

/**
 * Group a feed row into a local (or UTC when requested) day section heading (`Today`,
 * `Yesterday`, or `Dec 9, 2026`) for `mb.objects.mountList`'s `sectionOf`.
 *
 * @param {{updated_at?: unknown}} object
 * @param {{nowMs?: number, useUtc?: boolean}} [options]
 * @returns {{id: string, label: string, collapsible: false} | null}
 */
export function formatLocalDaySection(object, options = {}) {
  const epoch = parseUtcEpochSeconds(object?.updated_at);
  if (epoch === null) {
    return null;
  }
  const useUtc = options.useUtc === true;
  const nowDate = new Date(options.nowMs ?? Date.now());
  const rowDate = new Date(epoch * 1000);

  const rowYear = useUtc ? rowDate.getUTCFullYear() : rowDate.getFullYear();
  const rowMonth = useUtc ? rowDate.getUTCMonth() : rowDate.getMonth();
  const rowDay = useUtc ? rowDate.getUTCDate() : rowDate.getDate();

  const nowYear = useUtc ? nowDate.getUTCFullYear() : nowDate.getFullYear();
  const nowMonth = useUtc ? nowDate.getUTCMonth() : nowDate.getMonth();
  const nowDay = useUtc ? nowDate.getUTCDate() : nowDate.getDate();

  const rowMidnightUtc = Date.UTC(rowYear, rowMonth, rowDay);
  const nowMidnightUtc = Date.UTC(nowYear, nowMonth, nowDay);
  const dayDiff = Math.round((nowMidnightUtc - rowMidnightUtc) / 86_400_000);

  const id = `${rowYear}-${String(rowMonth + 1).padStart(2, "0")}-${String(rowDay).padStart(2, "0")}`;
  let label = `${UTC_MONTHS[rowMonth]} ${rowDay}, ${rowYear}`;
  if (dayDiff === 0) {
    label = "Today";
  } else if (dayDiff === 1) {
    label = "Yesterday";
  }
  return { id, label, collapsible: false };
}

/**
 * Look up the kind group definition for *id*, defaulting to `"all"`.
 *
 * @param {unknown} id
 * @returns {(typeof ACTIVITY_KIND_GROUPS)[number]}
 */
export function findActivityKindGroup(id) {
  for (const group of ACTIVITY_KIND_GROUPS) {
    if (group.id === id) {
      return group;
    }
  }
  return ACTIVITY_KIND_GROUPS[0];
}

/**
 * Map a canonical event kind (or clumped update) to its `mb.pulseGlyph` icon, concise badge
 * label, and semantic tone token.
 *
 * @param {string} kind
 * @returns {Readonly<{icon: string, badge: string, tone: ActivityTone}>}
 */
export function describeActivityKind(kind) {
  switch (kind) {
    case "commit":
      return Object.freeze({ icon: "gitCommitHorizontal", badge: "Commit", tone: "neutral" });
    case "push":
      return Object.freeze({ icon: "gitCommitHorizontal", badge: "Push", tone: "info" });
    case "opened":
      return Object.freeze({ icon: "pull", badge: "PR opened", tone: "info" });
    case "merged":
      return Object.freeze({ icon: "pull", badge: "Merged", tone: "merged" });
    case "closed":
      return Object.freeze({ icon: "pull", badge: "PR closed", tone: "danger" });
    case "approved":
      return Object.freeze({ icon: "circleCheck", badge: "Approved", tone: "success" });
    case "changes-requested":
      return Object.freeze({ icon: "circleX", badge: "Changes requested", tone: "warning" });
    case "comment":
      return Object.freeze({ icon: "pull", badge: "Comment", tone: "neutral" });
    case "branch-created":
      return Object.freeze({ icon: "gitBranch", badge: "Branch created", tone: "info" });
    case "branch-deleted":
      return Object.freeze({ icon: "gitBranch", badge: "Branch deleted", tone: "warning" });
    case "force-push":
      return Object.freeze({ icon: "gitBranch", badge: "History rewrite", tone: "warning" });
    case "ref-moved":
      return Object.freeze({ icon: "gitBranch", badge: "Branch moved", tone: "neutral" });
    case "tag-created":
      return Object.freeze({ icon: "tag", badge: "Tag", tone: "info" });
    case "release":
      return Object.freeze({ icon: "tag", badge: "Release", tone: "success" });
    case "issue-opened":
      return Object.freeze({ icon: "issue", badge: "Issue opened", tone: "info" });
    case "issue-closed":
      return Object.freeze({ icon: "circleCheck", badge: "Issue closed", tone: "success" });
    case "issue-comment":
      return Object.freeze({ icon: "issue", badge: "Issue comment", tone: "neutral" });
    default:
      return Object.freeze({ icon: "clock", badge: "Activity", tone: "neutral" });
  }
}

/**
 * Format a clumped `UpdateRow`'s `counts` map (e.g. `{ commits: 3 }` -> `"3 commits"`).
 *
 * @param {unknown} counts
 * @param {(n: number) => string} [fmt]
 * @returns {string | null}
 */
export function formatUpdateCounts(counts, fmt = fallbackFormatInteger) {
  if (!counts || typeof counts !== "object") {
    return null;
  }
  /** @type {string[]} */
  const parts = [];
  for (const [key, rawValue] of Object.entries(/** @type {Record<string, unknown>} */ (counts))) {
    const n = Math.max(0, Math.trunc(Number(rawValue) || 0));
    if (n <= 0) {
      continue;
    }
    let noun = key;
    if (n === 1) {
      if (key === "pushes") {
        noun = "push";
      } else if (key.endsWith("s")) {
        noun = key.slice(0, -1);
      }
    } else if (!key.endsWith("s")) {
      noun = key === "push" ? "pushes" : `${key}s`;
    }
    parts.push(`${fmt(n)} ${noun}`);
  }
  return parts.length > 0 ? parts.join(", ") : null;
}

/**
 * Classify a raw ref string or short ref name into a typed `ActivityRefPill` for `.git-ref`
 * rendering inside News Feed rows.
 *
 * @param {string} raw
 * @param {"local" | "remote" | "tag"} [defaultKind]
 * @returns {ActivityRefPill | null}
 */
function buildRefPill(raw, defaultKind = "local") {
  const trimmed = raw.trim();
  if (!trimmed) {
    return null;
  }
  if (trimmed.startsWith("refs/tags/")) {
    const label = trimmed.slice("refs/tags/".length);
    return label ? Object.freeze({ name: label, label, kind: "tag", ref: trimmed }) : null;
  }
  if (trimmed.startsWith("refs/remotes/")) {
    const label = trimmed.slice("refs/remotes/".length);
    return label ? Object.freeze({ name: label, label, kind: "remote", ref: trimmed }) : null;
  }
  if (trimmed.startsWith("refs/heads/")) {
    const label = trimmed.slice("refs/heads/".length);
    return label ? Object.freeze({ name: label, label, kind: "local", ref: trimmed }) : null;
  }
  const kind =
    defaultKind === "tag" ? "tag" : trimmed.startsWith("origin/") ? "remote" : defaultKind;
  const fullRef =
    kind === "tag"
      ? `refs/tags/${trimmed}`
      : kind === "remote"
        ? `refs/remotes/${trimmed}`
        : `refs/heads/${trimmed}`;
  return Object.freeze({ name: trimmed, label: trimmed, kind, ref: fullRef });
}

/**
 * Pure row description for `mb.objects.mountList` views of `"event"` and `"update"` objects.
 *
 * @param {MetabrowserObjectRecord} object
 * @param {{
 *   formatInteger?: (n: number) => string,
 *   shortCommit?: (oid: string) => string,
 *   githubContributorsSnapshot?: unknown,
 * }} [options]
 * @returns {ActivityFeedRowDescription}
 */
export function describeFeedRow(object, options = {}) {
  const fmt = options.formatInteger ?? fallbackFormatInteger;
  const fmtCommit = options.shortCommit ?? fallbackShortCommit;
  const rec = /** @type {Record<string, unknown>} */ (/** @type {unknown} */ (object));
  const rowType = rec.type === "update" ? "update" : "event";
  const detail =
    rec.detail && typeof rec.detail === "object"
      ? /** @type {Record<string, unknown>} */ (rec.detail)
      : {};
  const subject =
    rec.subject && typeof rec.subject === "object"
      ? /** @type {Record<string, unknown>} */ (rec.subject)
      : null;

  let kind = typeof rec.kind === "string" && rec.kind ? rec.kind : "";
  if (!kind && rowType === "update") {
    const countsObj =
      rec.counts && typeof rec.counts === "object"
        ? /** @type {Record<string, unknown>} */ (rec.counts)
        : {};
    if (typeof countsObj.pushes === "number") {
      kind = "push";
    } else if (typeof countsObj.comments === "number") {
      kind = subject?.type === "issue" ? "issue-comment" : "comment";
    } else if (typeof countsObj.reviews === "number") {
      kind = "approved";
    } else if (subject?.type === "pull-request") {
      kind = "comment";
    } else if (subject?.type === "issue") {
      kind = "issue-comment";
    } else if (subject?.type === "release") {
      kind = "release";
    } else {
      kind = "commit";
    }
  }
  const kindMeta = describeActivityKind(kind);

  const ghLookup = parseGitHubIdentityLookup(options.githubContributorsSnapshot);
  const rawCommitOid =
    subject?.type === "commit" && typeof subject.id === "string"
      ? subject.id
      : typeof detail.sha === "string"
        ? detail.sha
        : typeof detail.commit === "string"
          ? detail.commit
          : null;
  const normalizedActor = normalizeActorWithLookup(rec.actor, ghLookup, {
    commitOid: rawCommitOid,
  });
  const actorLogin = normalizedActor.login;
  const actorName = normalizedActor.name;
  const avatarUrl = normalizedActor.avatarUrl;

  const rawHref = typeof rec.href === "string" ? rec.href : "";
  const relHref = safeRelativeHref(rawHref);
  const extHref = relHref ? null : safeHttpUrl(rawHref);
  const href = relHref ?? extHref ?? "#";
  const external = extHref !== null;

  /** @type {string | null} */
  let pill = null;
  /** @type {ActivityRefPill | null} */
  let refPill = null;
  /** @type {ActivityRefPill | null} */
  let baseRef = null;
  /** @type {string | null} */
  let commitSha = null;
  /** @type {string | null} */
  let detailText = null;

  if (rowType === "update") {
    const countsLabel = formatUpdateCounts(rec.counts, fmt);
    if (countsLabel) {
      pill = countsLabel;
    }
    if (subject?.type === "ref" && typeof subject.id === "string") {
      refPill = buildRefPill(subject.id, "local");
      detailText =
        refPill?.label ?? subject.id.replace(/^refs\/heads\//, "").replace(/^refs\/tags\//, "");
    } else if (subject?.type === "pull-request" && typeof subject.id === "string") {
      detailText = `#${subject.id}`;
    } else if (subject?.type === "issue" && typeof subject.id === "string") {
      detailText = `Issue #${subject.id}`;
    }
  } else {
    if (typeof detail.number === "number" && Number.isFinite(detail.number)) {
      pill = `#${fmt(detail.number)}`;
    } else if (typeof detail.tag_name === "string" && detail.tag_name.trim()) {
      refPill = buildRefPill(detail.tag_name.trim(), "tag");
      pill = refPill?.label ?? detail.tag_name.trim();
    } else if (typeof detail.branch === "string" && detail.branch.trim()) {
      refPill = buildRefPill(detail.branch.trim(), "local");
      pill = refPill?.label ?? detail.branch.trim();
    } else if (subject?.type === "commit" && typeof subject.id === "string" && subject.id) {
      commitSha = fmtCommit(subject.id);
      pill = commitSha;
    }
    if (!commitSha && typeof detail.sha === "string" && detail.sha.trim()) {
      commitSha = fmtCommit(detail.sha.trim());
    } else if (!commitSha && typeof detail.commit === "string" && detail.commit.trim()) {
      commitSha = fmtCommit(detail.commit.trim());
    }

    if (typeof detail.base_ref === "string" && detail.base_ref.trim()) {
      baseRef = buildRefPill(detail.base_ref.trim(), "local");
      detailText = `into ${baseRef?.label ?? detail.base_ref.trim()}`;
    } else if (detail.is_prerelease === true) {
      detailText = "Pre-release";
    } else if (detail.is_merge === true) {
      detailText = "Merge commit";
    }
  }

  const members = Array.isArray(rec.members) ? rec.members : [];
  const updatedAt = typeof rec.updated_at === "string" ? rec.updated_at : null;

  return Object.freeze({
    type: rowType,
    id: typeof rec.id === "string" ? rec.id : "",
    kind,
    icon: kindMeta.icon,
    badge: kindMeta.badge,
    tone: kindMeta.tone,
    title: typeof rec.title === "string" && rec.title.trim() ? rec.title.trim() : kindMeta.badge,
    pill,
    refPill,
    baseRef,
    commitSha,
    detailText,
    actorName,
    actorLogin,
    avatarUrl,
    updatedAt,
    updatedEpoch: parseUtcEpochSeconds(updatedAt),
    href,
    external,
    expandable: rowType === "update" && members.length > 0,
    memberCount: members.length,
    membersTruncated: rec.members_truncated === true,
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
      clean.length > ACTIVITY_MAX_BRANCH_NAME_CHARS ||
      /\p{Cc}/u.test(clean) ||
      seen.has(clean)
    ) {
      continue;
    }
    seen.add(clean);
    out.push(clean);
    if (out.length >= ACTIVITY_MAX_BRANCHES_QUERY) {
      break;
    }
  }
  return Object.freeze(out);
}

/** @param {string} id @returns {string} */
function sourceDisplayLabel(id) {
  switch (id) {
    case "commits":
      return "Git commits";
    case "refs":
      return "Branches and tags";
    case "pull-requests":
      return "Pull requests";
    case "github-activity":
      return "GitHub activity";
    default:
      return id;
  }
}

/** @param {unknown} raw @returns {"open" | "draft" | "merged" | "closed"} */
function normalizePullState(raw) {
  if (raw === "draft" || raw === "merged" || raw === "closed") {
    return raw;
  }
  return "open";
}

/** @param {unknown} raw @returns {readonly ActivityBranchPullChip[]} */
function parseBranchPullChips(raw) {
  if (!Array.isArray(raw)) {
    return Object.freeze([]);
  }
  /** @type {ActivityBranchPullChip[]} */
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
 * Pure model describing all four bands of the `Activity` (`Y`) folder view:
 * Band 1 (Pulse Summary), Band 2 (Standalone Releases), Band 3 (Two-Column Branches and Tags),
 * and Band 4 (Unified News Feed).
 *
 * @param {unknown} pulseSnapshot
 * @param {unknown} updatesSnapshot
 * @param {unknown} ghActivitySnapshot
 * @param {unknown} metaSnapshot
 * @param {{branches?: readonly unknown[], tags?: readonly unknown[]} | null | undefined} refsSnapshot
 * @param {ActivityUiState} uiState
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
 *   updatesError?: unknown,
 *   ghError?: unknown,
 *   updatesLoading?: boolean,
 *   pinStale?: boolean,
 *   actorNameHint?: string | null,
 * }} [options]
 * @returns {ActivityViewDescription}
 */
export function describeActivityView(
  pulseSnapshot,
  updatesSnapshot,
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
  const updates =
    updatesSnapshot && typeof updatesSnapshot === "object"
      ? /** @type {Record<string, unknown>} */ (updatesSnapshot)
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

  // Freshness age cue (prefer GitHub activity fetched_at when present, else latest commit time).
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

  // GitHub activity notice derived from the shared `REFRESH_OUTCOME_POLICIES` table.
  // Never reads `last_refresh.message` into reader UI; cache-compatibility failures surface
  // even when stale cached activity is present so they cannot go silent.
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
  /** @type {"Fetch" | "Retry" | null} */
  let noticeAction = null;

  if (isGithub && !pinStale) {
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
          ? sdk.rateLimitText(resetAt)
          : sdk.refreshFailureText(
              failureKind,
              {},
              "Could not load GitHub activity; showing local Git activity.",
            );
      noticeAction = policy.action === "retry" ? "Retry" : null;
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
        noticeAction = "Retry";
      } else if (errStatus !== 409) {
        showNotice = true;
        noticeSeverity = "error";
        noticeMessage = "Could not load GitHub activity; showing local Git activity.";
        noticeAction = "Retry";
      }
    }
  }
  const githubNotice = Object.freeze({
    show: showNotice,
    severity: noticeSeverity,
    message: noticeMessage,
    actionLabel: noticeAction,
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
  const truncated = progress?.truncated === true || updates?.truncated === true;

  // Resolve actor display name from hint, cached GitHub contributor profile, or matching feed row.
  let resolvedActorName = options.actorNameHint ?? null;
  const rawFeedRows = Array.isArray(updates?.rows) ? updates.rows : [];
  if (uiState.actorFilter && !resolvedActorName) {
    if (uiState.actorFilter.startsWith("git:")) {
      const mappedLogin = ghLookup.attributionsByGitId.get(uiState.actorFilter);
      if (mappedLogin) {
        const prof = ghLookup.profilesByLower.get(mappedLogin.toLowerCase()) ?? null;
        const login = prof?.login ?? mappedLogin;
        resolvedActorName = prof?.name ? `${prof.name} (@${login})` : `@${login}`;
      }
    } else if (uiState.actorFilter.toLowerCase().startsWith("gh:")) {
      const loginKey = uiState.actorFilter.slice(3).trim().toLowerCase();
      const prof = loginKey ? (ghLookup.profilesByLower.get(loginKey) ?? null) : null;
      if (prof) {
        resolvedActorName = prof.name ? `${prof.name} (@${prof.login})` : `@${prof.login}`;
      }
    }
  }
  if (uiState.actorFilter && !resolvedActorName) {
    /** @type {string | null} */
    let fallbackActorLabel = null;
    for (const raw of rawFeedRows) {
      if (!raw || typeof raw !== "object") {
        continue;
      }
      const rowRec = /** @type {Record<string, unknown>} */ (raw);
      const actor = rowRec.actor;
      if (!actor || typeof actor !== "object") {
        continue;
      }
      const actorRec = /** @type {Record<string, unknown>} */ (actor);
      const cid = typeof actorRec.contributor_id === "string" ? actorRec.contributor_id : "";
      const norm = normalizeActorWithLookup(actorRec, ghLookup);
      const login = norm.login ?? "";
      const name = norm.name ?? "";
      const formatted =
        name && (!login || login.toLowerCase() !== name.toLowerCase())
          ? login
            ? `${name} (@${login})`
            : name
          : login
            ? `@${login}`
            : null;
      if (!fallbackActorLabel && formatted) {
        fallbackActorLabel = formatted;
      }
      if (
        cid.toLowerCase() === uiState.actorFilter.toLowerCase() ||
        (norm.id && norm.id.toLowerCase() === uiState.actorFilter.toLowerCase()) ||
        (login && login.toLowerCase() === uiState.actorFilter.replace(/^gh:/i, "").toLowerCase())
      ) {
        if (formatted) {
          resolvedActorName = formatted;
          break;
        }
      }
    }
    // Preserve contributor display name or @login for bookmarked `#activity&actor=git:<hash>`
    // deep links once Layer 2 attribution enriches feed rows from `git:<hash>` to `gh:<login>`.
    if (!resolvedActorName && fallbackActorLabel && uiState.actorFilter.startsWith("git:")) {
      resolvedActorName = fallbackActorLabel;
    }
  }
  const actorLabel = formatActorChipLabel(uiState.actorFilter, resolvedActorName);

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
      bounded: true,
      coversSince: null,
      coversSinceLabel: null,
      href: null,
      bars: Object.freeze({ openedPct: 0, closedPct: 0, total: 0 }),
    }),
    refs: Object.freeze({ branchesCount: 0, tagsCount: 0, releasesCount: null }),
    churn: Object.freeze({
      requested: ACTIVITY_CHURN_WINDOWS.has(uiState.window),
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
  const emptyFeed = Object.freeze({
    kindChips: Object.freeze([]),
    coverage: Object.freeze([]),
    coverageSummary: null,
    rows: Object.freeze([]),
    hasMore: false,
    nextAfter: null,
    loading: false,
    error: null,
    emptyText: "No activity in this time window.",
  });

  if (pulse && pulse.is_repo === false) {
    return Object.freeze({
      status: "not_repo",
      errorMessage: null,
      errorRetryable: false,
      isGithub,
      window: uiState.window,
      scope: uiState.scope,
      defaultBranch: null,
      kindGroup: uiState.kindGroup,
      actorFilter: uiState.actorFilter,
      actorLabel,
      activeBucket: uiState.activeBucket,
      shallow: false,
      shallowSince: null,
      truncated: false,
      freshness,
      githubNotice,
      summary: emptySummary,
      releases: emptyReleases,
      branches: emptyBranches,
      tags: emptyTags,
      feed: emptyFeed,
    });
  }

  if ((!pulse || progressState === "indexing") && pinStale) {
    return Object.freeze({
      status: "error",
      errorMessage: "Another revision is now served. Reload the page to view repository activity.",
      errorRetryable: false,
      isGithub,
      window: uiState.window,
      scope: uiState.scope,
      defaultBranch,
      kindGroup: uiState.kindGroup,
      actorFilter: uiState.actorFilter,
      actorLabel,
      activeBucket: uiState.activeBucket,
      shallow,
      shallowSince,
      truncated,
      freshness,
      githubNotice,
      summary: emptySummary,
      releases: emptyReleases,
      branches: emptyBranches,
      tags: emptyTags,
      feed: emptyFeed,
    });
  }

  if ((!pulse || progressState === "indexing") && options.pulseError) {
    return Object.freeze({
      status: "error",
      errorMessage: "Could not load repository activity.",
      errorRetryable: true,
      isGithub,
      window: uiState.window,
      scope: uiState.scope,
      defaultBranch,
      kindGroup: uiState.kindGroup,
      actorFilter: uiState.actorFilter,
      actorLabel,
      activeBucket: uiState.activeBucket,
      shallow,
      shallowSince,
      truncated,
      freshness,
      githubNotice,
      summary: emptySummary,
      releases: emptyReleases,
      branches: emptyBranches,
      tags: emptyTags,
      feed: emptyFeed,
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
      kindGroup: uiState.kindGroup,
      actorFilter: uiState.actorFilter,
      actorLabel,
      activeBucket: uiState.activeBucket,
      shallow,
      shallowSince,
      truncated,
      freshness,
      githubNotice,
      summary: emptySummary,
      releases: emptyReleases,
      branches: emptyBranches,
      tags: emptyTags,
      feed: emptyFeed,
    });
  }

  if (progressState === "failed") {
    return Object.freeze({
      status: "error",
      errorMessage: "Could not compute repository activity.",
      errorRetryable: true,
      isGithub,
      window: uiState.window,
      scope: uiState.scope,
      defaultBranch,
      kindGroup: uiState.kindGroup,
      actorFilter: uiState.actorFilter,
      actorLabel,
      activeBucket: uiState.activeBucket,
      shallow,
      shallowSince,
      truncated,
      freshness,
      githubNotice,
      summary: emptySummary,
      releases: emptyReleases,
      branches: emptyBranches,
      tags: emptyTags,
      feed: emptyFeed,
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
  // Deduplicate local Git contributor tallies against canonical GitHub attributions & aliases
  // so one contributor committing under multiple local emails is counted once, never twice.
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
  const churnRequested = ACTIVITY_CHURN_WINDOWS.has(uiState.window);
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

  // Commit cadence histogram (click-a-bar toggles bucket narrowing on Band 3).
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
  // Infer per-bucket step BEFORE hourly normalization so multi-hour buckets (`bucketStep > 1`)
  // stay intact instead of being expanded into 1-hour slots.
  const cadenceBucketStep = inferBucketStep(cadenceUnit, inputBuckets, explicitBucketStep);
  // Ensure `24h` 1-hour cadence keeps every UTC hour in chronological order (filling any
  // missing zero-commit hours rather than collapsing the 24-hour axis).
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
  /** @type {ActivityCadenceBucket[]} */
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
    const selected = Boolean(
      uiState.activeBucket &&
        uiState.activeBucket.start === start &&
        uiState.activeBucket.end === end,
    );
    cadenceBuckets.push(
      Object.freeze({ start, end, commits, authors, heightPct, selected, label, tooltip }),
    );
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
  // (`commit_groups` from `GET /api/plugin/github/activity`). Upgrades bounded windows
  // automatically to stacked bars while preserving bucketed cadence whenever over cap, shallow,
  // indexing, filtering by bucket, or explicitly switched to `By period`.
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
    commitBars.available && uiState.activeBucket === null && uiState.cadenceMode !== "cadence"
      ? "commits"
      : "cadence";

  // 7-bar Mon–Sun weekday chart (explicit pending while indexing or null).
  const rawWeekdays =
    Array.isArray(pulse.by_weekday) && pulse.by_weekday.length === 7 ? pulse.by_weekday : null;
  const weekdaysReady = !isIndexing && rawWeekdays !== null;
  let maxWeekday = 0;
  let totalWeekday = 0;
  /** @type {ActivityWeekdayBar[]} */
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
   *   pulls: readonly ActivityBranchPullChip[],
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
   *   pulls: readonly ActivityBranchPullChip[],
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
      // Prefer local refs/heads/<name> over remote tracking refs when both share short_name.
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
  /** @type {ActivityTagItem[]} */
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

  /** @type {ActivityReleaseItem[]} */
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

  // Band 3: Branches column (prefers `/api/source/refs?kind=branch` chooser rows with exact
  // `local`/`remote` chip kind, `default`/`checked_out`/`current` badges, and `pulls`/`pulls_total`;
  // seamlessly enriches from `github-activity.branch_pulls` and falls back to `pulse.active_branches`).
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

  /** @type {ActivityBranchItem[]} */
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

  // ── Band 3: Unified News Feed ──────────────────────────────────────────
  const countsByKind =
    updates?.counts_by_kind && typeof updates.counts_by_kind === "object"
      ? /** @type {Record<string, unknown>} */ (updates.counts_by_kind)
      : {};
  let allKindsCount = 0;
  for (const val of Object.values(countsByKind)) {
    const n = Math.max(0, Math.trunc(Number(val) || 0));
    allKindsCount += n;
  }

  /** @type {ActivityKindChip[]} */
  const kindChips = [];
  for (const group of ACTIVITY_KIND_GROUPS) {
    let count = 0;
    if (group.id === "all") {
      count = allKindsCount;
    } else {
      for (const k of group.kinds) {
        count += Math.max(0, Math.trunc(Number(countsByKind[k]) || 0));
      }
    }
    if (!group.githubOnly || isGithub || count > 0 || uiState.kindGroup === group.id) {
      kindChips.push(
        Object.freeze({
          id: group.id,
          label: group.label,
          kinds: group.kinds,
          count,
          active: uiState.kindGroup === group.id,
        }),
      );
    }
  }

  // Honest source coverage bar
  const rawSources = Array.isArray(updates?.sources) ? updates.sources : [];
  /** @type {ActivitySourceItem[]} */
  const coverage = [];
  for (const raw of rawSources) {
    if (!raw || typeof raw !== "object") {
      continue;
    }
    const rec = /** @type {Record<string, unknown>} */ (raw);
    const id = typeof rec.id === "string" ? rec.id : "";
    const state = typeof rec.state === "string" ? rec.state : "pending";
    if (!id) {
      continue;
    }
    const coversSince =
      typeof rec.covers_since === "string" && rec.covers_since ? rec.covers_since : null;
    const coversEpoch = parseUtcEpochSeconds(coversSince);
    coverage.push(
      Object.freeze({
        id,
        label: sourceDisplayLabel(id),
        state,
        coversSince,
        coversSinceLabel: coversEpoch !== null ? formatUtcDay(coversEpoch) : null,
        reason: typeof rec.reason === "string" ? rec.reason : null,
      }),
    );
  }

  const ghSignedOut =
    isGithub &&
    (SIGNED_OUT_OUTCOMES.has(ghReason) ||
      SIGNED_OUT_OUTCOMES.has(ghOutcome) ||
      coverage.some(
        (s) =>
          (s.id === "github-activity" || s.id === "pull-requests") &&
          s.reason !== null &&
          SIGNED_OUT_OUTCOMES.has(s.reason),
      ));

  /** @type {string | null} */
  let coverageSummary = null;
  if (!isGithub) {
    coverageSummary = "Local Git only";
  } else if (ghSignedOut) {
    coverageSummary = "Local Git only — sign in with gh for PR and GitHub activity";
  } else {
    const bounds = coverage
      .filter((s) => s.coversSinceLabel !== null)
      .map((s) => `${s.label} since ${s.coversSinceLabel}`);
    if (bounds.length > 0) {
      coverageSummary = bounds.join(" · ");
    } else if (coverage.some((s) => s.state === "pending" && s.id === "github-activity")) {
      coverageSummary = "Showing local Git activity while GitHub activity refreshes.";
    }
  }

  const feedRows = Object.freeze(
    /** @type {MetabrowserObjectRecord[]} */ (
      rawFeedRows.filter((row) => Boolean(row && typeof row === "object"))
    ),
  );
  const nextAfter =
    typeof updates?.next_after === "string" && updates.next_after.length > 0
      ? updates.next_after
      : null;
  const hasMore = nextAfter !== null;

  const hasFilters = Boolean(
    uiState.kindGroup !== "all" || uiState.actorFilter || uiState.activeBucket,
  );
  const emptyText = hasFilters
    ? "No matching activity for the current filters."
    : "No activity in this time window.";

  const feedError =
    options.updatesError && !updates
      ? Object.freeze({
          message: "Could not load the activity feed.",
          retryable: !pinStale,
        })
      : null;

  const isEmptyRepo =
    !isIndexing &&
    commitsDefault === 0 &&
    commitsAll === 0 &&
    feedRows.length === 0 &&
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
    kindGroup: uiState.kindGroup,
    actorFilter: uiState.actorFilter,
    actorLabel,
    activeBucket: uiState.activeBucket,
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
        show: isGithub && (issueOpenTotal !== null || issuesOpened > 0 || issuesClosed > 0),
        openTotal: issueOpenTotal,
        opened: issuesOpened,
        closed: issuesClosed,
        bounded: rawIssueVel?.bounded !== false,
        coversSince: issueCoversSince,
        coversSinceLabel: issueCoversEpoch !== null ? formatUtcDay(issueCoversEpoch) : null,
        href: repoUrl ? safeHttpUrl(`${repoUrl.replace(/\/+$/, "")}/issues`) : null,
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
    feed: Object.freeze({
      kindChips: Object.freeze(kindChips),
      coverage: Object.freeze(coverage),
      coverageSummary,
      rows: feedRows,
      hasMore,
      nextAfter,
      loading: options.updatesLoading === true && !updates,
      error: feedError,
      emptyText,
    }),
  });
}
