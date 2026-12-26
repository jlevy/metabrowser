// Pure DOM-free model for the `Contributors` (`C`) folder view, in-app Contributor Profile
// panel, and Overview `Top Contributors` GitHub identity merging.
//
// Deterministically merges local Git normalized-email contributors (`GET /api/git/contributors`)
// with cached GitHub attributions, profiles, and SQLite PR stats
// (`GET /api/plugin/github/contributors`), never leaking raw personal emails outside the
// explicit merged-identities disclosure (`include_identities=1`).

import { noticeOffer } from "./github-notice.js";
import {
  buildResponsiveAxisTicks,
  describeBucketUnit,
  formatBucketTooltip,
  formatBucketSpan as formatTimelineBucketSpan,
  inferBucketStep,
  normalizeBucketUnit,
} from "./pulse-timeline-chart.js";

export const CONTRIBUTOR_WINDOWS = Object.freeze([
  Object.freeze({ id: "all", label: "All time" }),
  Object.freeze({ id: "1y", label: "1y" }),
  Object.freeze({ id: "90d", label: "90d" }),
  Object.freeze({ id: "30d", label: "30d" }),
]);

export const CONTRIBUTOR_SCOPES = Object.freeze([
  Object.freeze({ id: "default", label: "Default branch" }),
  Object.freeze({ id: "all", label: "All branches" }),
]);

export const CONTRIBUTOR_SORTS = Object.freeze([
  Object.freeze({ id: "commits", label: "Commits", githubOnly: false }),
  Object.freeze({ id: "recent", label: "Recent activity", githubOnly: false }),
  Object.freeze({ id: "pulls", label: "Pull requests", githubOnly: true }),
  Object.freeze({ id: "name", label: "Name", githubOnly: false }),
]);

// Matches `PULSE_CONTRIBUTORS_DEFAULT_LIMIT` in `src/metabrowser/settings.py` and avoids any 100-row cap.
export const CONTRIBUTORS_PAGE_LIMIT = 50;
// Matches `CONTRIBUTOR_PROFILE_BATCH_SIZE` in `src/metabrowser/settings.py`.
export const CONTRIBUTORS_ENRICH_BATCH_SIZE = 20;
// Matches `MAX_CONTRIBUTOR_DETAIL_IDS` in `src/metabrowser/git/pulse.py`.
export const MAX_CONTRIBUTOR_DETAIL_IDS = 16;

const FULL_OID_RE = /^[0-9a-f]{40}(?:[0-9a-f]{24})?$/i;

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

/** @returns {Pick<MetabrowserPublicSdk, "isKnownRefreshFailure" | "refreshOutcomePolicy" | "rateLimitText" | "refreshFailureText" | "refreshHoldText" | "refreshWork">} */
function refreshOutcomeSdk() {
  const sdk = globalThis.window?.metabrowser;
  if (!sdk || typeof sdk.refreshOutcomePolicy !== "function") {
    throw new Error("window.metabrowser refresh-outcome helpers are not loaded");
  }
  return sdk;
}

/**
 * @typedef {"all" | "1y" | "90d" | "30d"} ContributorWindow
 * @typedef {"default" | "all"} ContributorScope
 * @typedef {"commits" | "recent" | "pulls" | "name"} ContributorSort
 *
 * @typedef {Readonly<{
 *   open: number,
 *   merged: number,
 *   closed: number,
 *   total: number,
 *   reviews: number | null,
 * }>} ContributorPullStats
 *
 * @typedef {Readonly<{
 *   open: number,
 *   completed: number,
 *   notPlanned: number,
 *   closed: number,
 *   total: number,
 * }>} ContributorIssueStats
 *
 * @typedef {Readonly<{
 *   login: string,
 *   name: string | null,
 *   avatarUrl: string | null,
 *   avatarUrlLarge: string | null,
 *   isBot: boolean,
 *   bio: string | null,
 *   company: string | null,
 *   location: string | null,
 *   websiteUrl: string | null,
 *   htmlUrl: string | null,
 *   followers: number | null,
 *   publicRepos: number | null,
 *   createdAt: string | null,
 *   fetchedAt: string | null,
 *   stale: boolean,
 * }>} GitHubProfileRecord
 *
 * @typedef {Readonly<{
 *   commits: number,
 *   heightPct: number,
 *   tooltip: string,
 * }>} SparklineBucketView
 *
 * @typedef {Readonly<{
 *   start: string,
 *   end: string,
 *   commits: number,
 *   authors: number,
 *   heightPct: number,
 *   tooltip: string,
 * }>} TimelineBucketView
 *
 * What GitHub has said of a contributor's account. `linked` has a login. `unlinked` is
 * GitHub's own answer that it has the contributor's sample commit and links its author to
 * no account (`null` under the commit in `attributions_by_oid`). `unknown` is everything
 * else: not asked yet, being asked, held, failed, or a commit GitHub does not have. Only
 * `unlinked` is drawn as "Unlinked"; an unknown identity says nothing.
 *
 * @typedef {"linked" | "unlinked" | "unknown"} ContributorIdentity
 *
 * @typedef {Readonly<{
 *   rank: number,
 *   id: string,
 *   gitIds: readonly string[],
 *   gitNames: readonly string[],
 *   name: string,
 *   login: string | null,
 *   avatarUrl: string | null,
 *   avatarUrlLarge: string | null,
 *   isBot: boolean,
 *   identity: ContributorIdentity,
 *   commits: number,
 *   coauthoredCommits: number,
 *   share: number,
 *   sharePct: number,
 *   shareLabel: string,
 *   firstCommitAt: string | null,
 *   lastCommitAt: string | null,
 *   lastActiveEpoch: number | null,
 *   activeSpanLabel: string | null,
 *   emailsCount: number,
 *   sampleCommitOid: string | null,
 *   sampleCommitOids: readonly string[],
 *   profile: GitHubProfileRecord | null,
 *   pulls: ContributorPullStats | null,
 *   issues: ContributorIssueStats | null,
 *   sparklineCounts: readonly number[],
 *   sparkline: readonly SparklineBucketView[],
 *   href: string,
 * }>} MergedContributorRow
 *
 * @typedef {Readonly<{
 *   window: ContributorWindow,
 *   scope: ContributorScope,
 *   sort: ContributorSort,
 *   q: string,
 *   includeBots: boolean,
 *   includeCoauthors: boolean,
 *   selectedId: string | null,
 * }>} ContributorsUiState
 *
 * @typedef {Readonly<{
 *   status: "loading" | "ready" | "empty" | "not_repo" | "error",
 *   errorMessage: string | null,
 *   errorRetryable: boolean,
 *   isGithub: boolean,
 *   window: ContributorWindow,
 *   scope: ContributorScope,
 *   defaultBranch: string | null,
 *   sort: ContributorSort,
 *   q: string,
 *   includeBots: boolean,
 *   includeCoauthors: boolean,
 *   shallow: boolean,
 *   shallowSince: string | null,
 *   truncated: boolean,
 *   freshness: Readonly<{
 *     updatedAt: string | null,
 *     updatedEpoch: number | null,
 *     refreshing: boolean,
 *   }>,
 *   githubNotice: import("./github-notice.js").GitHubNotice,
 *   identitiesPending: boolean,
 *   summary: Readonly<{
 *     contributorsTotal: number,
 *     contributorsMatching: number,
 *     contributorsActive30d: number,
 *     commitsInScope: number,
 *     commitsDefault: number,
 *     commitsAll: number,
 *     timeframeLabel: string | null,
 *   }>,
 *   axis: Readonly<{
 *     start: string | null,
 *     end: string | null,
 *     startLabel: string | null,
 *     endLabel: string | null,
 *     unit: import("./pulse-timeline-chart.js").TimelineBucketUnit,
 *     bucketStep: number,
 *     caption: string,
 *     bucketCount: number,
 *     ticks: import("./pulse-timeline-chart.js").ResponsiveTimelineTickSet,
 *   }>,
 *   timeline: readonly TimelineBucketView[],
 *   rows: readonly MergedContributorRow[],
 *   pagination: Readonly<{
 *     hasMore: boolean,
 *     nextAfter: string | null,
 *     loadedCount: number,
 *     totalMatching: number,
 *     scannedCount: number,
 *     clientFiltered: boolean,
 *   }>,
 *   selectedId: string | null,
 *   selectedRow: MergedContributorRow | null,
 * }>} ContributorsViewDescription
 *
 * @typedef {Readonly<{
 *   status: "empty" | "loading" | "ready" | "error",
 *   errorMessage: string | null,
 *   errorRetryable: boolean,
 *   id: string | null,
 *   name: string,
 *   login: string | null,
 *   isBot: boolean,
 *   identity: ContributorIdentity,
 *   avatarUrl: string | null,
 *   avatarUrlLarge: string | null,
 *   githubProfileUrl: string | null,
 *   bio: string | null,
 *   facts: Readonly<{
 *     company: string | null,
 *     location: string | null,
 *     website: Readonly<{url: string, label: string}> | null,
 *     memberSince: string | null,
 *     publicRepos: number | null,
 *     followers: number | null,
 *   }>,
 *   identities: Readonly<{
 *     count: number,
 *     gitIds: readonly string[],
 *     label: string,
 *     status: "loading" | "ready" | "unavailable",
 *     items: readonly Readonly<{
 *       contributorId: string,
 *       name: string,
 *       email: string | null,
 *       commits: number,
 *     }>[],
 *   }>,
 *   metrics: Readonly<{
 *     commitsScope: number,
 *     commitsDefault: number | null,
 *     commitsAll: number | null,
 *     coauthoredCommits: number,
 *     shareLabel: string,
 *     firstCommitLabel: string | null,
 *     lastCommitLabel: string | null,
 *     lastActiveEpoch: number | null,
 *     pulls: ContributorPullStats | null,
 *     issues: ContributorIssueStats | null,
 *   }>,
 *   areas: Readonly<{
 *     loading: boolean,
 *     items: readonly Readonly<{
 *       path: string,
 *       commits: number,
 *       sharePct: number,
 *       barPct: number,
 *     }>[],
 *     commitsScanned: number,
 *     truncated: boolean,
 *     unavailableReason: string | null,
 *   }>,
 *   recentCommits: readonly Readonly<{
 *     id: string,
 *     shortId: string,
 *     href: string,
 *     title: string,
 *     updatedAt: string | null,
 *     updatedEpoch: number | null,
 *   }>[],
 *   recentPulls: readonly Readonly<{
 *     number: number,
 *     title: string,
 *     state: string,
 *     href: string,
 *     updatedAt: string | null,
 *     updatedEpoch: number | null,
 *     mergedAt: string | null,
 *     readiness: Readonly<{verdict: string, tone: string, label: string}> | null,
 *   }>[],
 *   recentIssues: readonly Readonly<{
 *     number: number,
 *     title: string,
 *     state: string,
 *     stateReason: string | null,
 *     displayState: "open" | "completed" | "not_planned",
 *     href: string,
 *     updatedAt: string | null,
 *     updatedEpoch: number | null,
 *     closedAt: string | null,
 *     commentsCount: number,
 *   }>[],
 * }>} ContributorProfileDescription
 */

/** @param {number} value @returns {string} */
function fallbackFormatInteger(value) {
  const n = Math.trunc(Number.isFinite(value) ? value : 0);
  return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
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

/** @param {string} url @returns {string} */
export function formatWebsiteLabel(url) {
  try {
    const parsed = new URL(url);
    const path = parsed.pathname === "/" ? "" : parsed.pathname.replace(/\/+$/, "");
    return `${parsed.host}${path}`;
  } catch {
    return url;
  }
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
export function formatUtcMonthYear(epochSeconds) {
  const date = new Date(epochSeconds * 1000);
  return `${UTC_MONTHS[date.getUTCMonth()]} ${date.getUTCFullYear()}`;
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
 * Format an active date span (`Jul 2024 – Dec 2024`, or `Dec 2024` when same month).
 *
 * @param {string | null | undefined} firstIso
 * @param {string | null | undefined} lastIso
 * @returns {string | null}
 */
export function formatActiveSpan(firstIso, lastIso) {
  const firstEpoch = parseUtcEpochSeconds(firstIso);
  const lastEpoch = parseUtcEpochSeconds(lastIso);
  if (firstEpoch === null && lastEpoch === null) {
    return null;
  }
  if (firstEpoch === null && lastEpoch !== null) {
    return formatUtcMonthYear(lastEpoch);
  }
  if (firstEpoch !== null && lastEpoch === null) {
    return formatUtcMonthYear(firstEpoch);
  }
  const start = Math.min(/** @type {number} */ (firstEpoch), /** @type {number} */ (lastEpoch));
  const end = Math.max(/** @type {number} */ (firstEpoch), /** @type {number} */ (lastEpoch));
  const a = formatUtcMonthYear(start);
  const b = formatUtcMonthYear(end);
  return a === b ? a : `${a} – ${b}`;
}

/**
 * Format a contributor's commit share as a concise percentage string without Intl.NumberFormat.
 *
 * @param {number} share
 * @returns {string}
 */
export function formatShareLabel(share) {
  if (!Number.isFinite(share) || share <= 0) {
    return "0%";
  }
  const pct = share * 100;
  if (pct < 0.1) {
    return "<0.1%";
  }
  if (pct < 1) {
    return `${pct.toFixed(1)}%`;
  }
  if (pct >= 99.95) {
    return "100%";
  }
  const rounded = Math.round(pct * 10) / 10;
  return rounded % 1 === 0 ? `${Math.trunc(rounded)}%` : `${rounded.toFixed(1)}%`;
}

/**
 * Parse `#contributor=<id>` (with or without leading `#`, URL-encoded or literal `:`).
 *
 * @param {string | null | undefined} fragment
 * @returns {string | null}
 */
export function parseContributorFragment(fragment) {
  if (typeof fragment !== "string" || !fragment) {
    return null;
  }
  const raw = fragment.startsWith("#") ? fragment.slice(1) : fragment;
  const match = /(?:^|&)contributor=([^&]+)/.exec(raw);
  if (!match) {
    return null;
  }
  try {
    const decoded = decodeURIComponent(match[1]).trim();
    return decoded || null;
  } catch {
    return match[1].trim() || null;
  }
}

/**
 * Build canonical fragment string (`contributor=<id>`) for `mb.navigation.open`.
 *
 * @param {string} id
 * @returns {string}
 */
export function formatContributorFragment(id) {
  return `contributor=${encodeURIComponent(id)}`;
}

/**
 * Normalize a cached GitHub contributors snapshot (`GET /api/plugin/github/contributors`) into
 * fast lookup maps with case-insensitive login resolution.
 *
 * @param {unknown} ghSnapshot
 */
function parseGitHubSnapshot(ghSnapshot) {
  /** @type {Map<string, string | null>} */
  const attributionsByOid = new Map();
  /** @type {Map<string, string>} */
  const attributionsByGitId = new Map();
  /** @type {Map<string, GitHubProfileRecord>} */
  const profilesByLower = new Map();
  /** @type {Map<string, ContributorPullStats>} */
  const pullsByLower = new Map();
  /** @type {Map<string, ContributorIssueStats>} */
  const issuesByLower = new Map();
  /** @type {Record<string, unknown> | null} */
  const env =
    ghSnapshot && typeof ghSnapshot === "object"
      ? /** @type {Record<string, unknown>} */ (ghSnapshot)
      : null;

  if (!env) {
    return {
      env: null,
      attributionsByOid,
      attributionsByGitId,
      profilesByLower,
      pullsByLower,
      issuesByLower,
    };
  }

  if (env.attributions_by_oid && typeof env.attributions_by_oid === "object") {
    for (const [oid, login] of Object.entries(
      /** @type {Record<string, unknown>} */ (env.attributions_by_oid),
    )) {
      const cleanOid = oid.trim().toLowerCase();
      if (!cleanOid) {
        continue;
      }
      if (typeof login === "string" && login.trim()) {
        attributionsByOid.set(cleanOid, login.trim());
      } else if (login === null) {
        attributionsByOid.set(cleanOid, null);
      }
    }
  }

  if (env.attributions_by_git_id && typeof env.attributions_by_git_id === "object") {
    for (const [gitId, login] of Object.entries(
      /** @type {Record<string, unknown>} */ (env.attributions_by_git_id),
    )) {
      if (typeof login === "string" && login.trim()) {
        attributionsByGitId.set(gitId.trim(), login.trim());
      }
    }
  }

  if (env.profiles && typeof env.profiles === "object") {
    for (const [key, raw] of Object.entries(
      /** @type {Record<string, unknown>} */ (env.profiles),
    )) {
      if (!raw || typeof raw !== "object") {
        continue;
      }
      const p = /** @type {Record<string, unknown>} */ (raw);
      const login = typeof p.login === "string" && p.login.trim() ? p.login.trim() : key.trim();
      if (!login) {
        continue;
      }
      const avatarUrl = safeHttpsUrl(p.avatar_url);
      const avatarUrlLarge = safeHttpsUrl(p.avatar_url_large) ?? avatarUrl;
      const record = Object.freeze({
        login,
        name: typeof p.name === "string" && p.name.trim() ? p.name.trim() : null,
        avatarUrl,
        avatarUrlLarge,
        isBot: p.is_bot === true || login.toLowerCase().endsWith("[bot]"),
        bio: typeof p.bio === "string" && p.bio.trim() ? p.bio.trim() : null,
        company: typeof p.company === "string" && p.company.trim() ? p.company.trim() : null,
        location: typeof p.location === "string" && p.location.trim() ? p.location.trim() : null,
        websiteUrl: safeHttpUrl(p.website_url),
        htmlUrl: safeHttpsUrl(p.html_url),
        followers:
          typeof p.followers === "number" && Number.isFinite(p.followers)
            ? Math.max(0, Math.trunc(p.followers))
            : null,
        publicRepos:
          typeof p.public_repos === "number" && Number.isFinite(p.public_repos)
            ? Math.max(0, Math.trunc(p.public_repos))
            : null,
        createdAt: typeof p.created_at === "string" && p.created_at ? p.created_at : null,
        fetchedAt: typeof p.fetched_at === "string" && p.fetched_at ? p.fetched_at : null,
        stale: p.stale === true,
      });
      profilesByLower.set(login.toLowerCase(), record);
    }
  }

  if (env.pulls_by_login && typeof env.pulls_by_login === "object") {
    for (const [key, raw] of Object.entries(
      /** @type {Record<string, unknown>} */ (env.pulls_by_login),
    )) {
      if (!raw || typeof raw !== "object") {
        continue;
      }
      const stats = /** @type {Record<string, unknown>} */ (raw);
      const open = Math.max(0, Math.trunc(Number(stats.open) || 0));
      const merged = Math.max(0, Math.trunc(Number(stats.merged) || 0));
      const closed = Math.max(0, Math.trunc(Number(stats.closed) || 0));
      const total = Math.max(
        open + merged + closed,
        Math.trunc(Number(stats.total) || open + merged + closed),
      );
      const reviews =
        typeof stats.reviews === "number" && Number.isFinite(stats.reviews)
          ? Math.max(0, Math.trunc(stats.reviews))
          : null;
      pullsByLower.set(
        key.trim().toLowerCase(),
        Object.freeze({ open, merged, closed, total, reviews }),
      );
    }
  }

  if (env.issues_by_login && typeof env.issues_by_login === "object") {
    for (const [key, raw] of Object.entries(
      /** @type {Record<string, unknown>} */ (env.issues_by_login),
    )) {
      if (!raw || typeof raw !== "object") {
        continue;
      }
      const stats = /** @type {Record<string, unknown>} */ (raw);
      const open = Math.max(0, Math.trunc(Number(stats.open) || 0));
      const completed = Math.max(0, Math.trunc(Number(stats.completed) || 0));
      const notPlanned = Math.max(0, Math.trunc(Number(stats.not_planned) || 0));
      const closed = Math.max(
        completed + notPlanned,
        Math.trunc(Number(stats.closed) || completed + notPlanned),
      );
      const total = Math.max(open + closed, Math.trunc(Number(stats.total) || open + closed));
      issuesByLower.set(
        key.trim().toLowerCase(),
        Object.freeze({ open, completed, notPlanned, closed, total }),
      );
    }
  }

  return {
    env,
    attributionsByOid,
    attributionsByGitId,
    profilesByLower,
    pullsByLower,
    issuesByLower,
  };
}

/**
 * Collect unresolved commit OIDs and missing/stale GitHub logins (up to `maxBatch`) from a list
 * of local Git contributor rows against the current cached GitHub contributors snapshot.
 * OIDs already marked `null` (definitively unlinked) in `attributions_by_oid` are skipped.
 * Rows are taken in order, the row `firstId` names ahead of the rest, so a capped batch
 * always covers the contributor a reader selected.
 *
 * @param {readonly unknown[]} gitRows
 * @param {unknown} ghSnapshot
 * @param {{maxBatch?: number, firstId?: string | null}} [options]
 * @returns {Readonly<{sampleOids: readonly string[], logins: readonly string[]}>}
 */
export function collectEnrichmentTargets(gitRows, ghSnapshot, options = {}) {
  const cap = Math.max(
    1,
    Math.min(CONTRIBUTORS_ENRICH_BATCH_SIZE, options.maxBatch ?? CONTRIBUTORS_ENRICH_BATCH_SIZE),
  );
  if (!Array.isArray(gitRows) || gitRows.length === 0) {
    return Object.freeze({ sampleOids: Object.freeze([]), logins: Object.freeze([]) });
  }
  const firstId = options.firstId ?? null;
  /** @param {unknown} raw @returns {boolean} */
  const isFirst = (raw) =>
    firstId !== null &&
    raw !== null &&
    typeof raw === "object" &&
    /** @type {Record<string, unknown>} */ (raw).id === firstId;
  const ordered = gitRows.some(isFirst)
    ? [...gitRows.filter(isFirst), ...gitRows.filter((raw) => !isFirst(raw))]
    : gitRows;
  const { attributionsByOid, attributionsByGitId, profilesByLower } =
    parseGitHubSnapshot(ghSnapshot);
  /** @type {string[]} */
  const sampleOids = [];
  /** @type {Set<string>} */
  const seenOids = new Set();
  /** @type {string[]} */
  const logins = [];
  /** @type {Set<string>} */
  const seenLogins = new Set();

  for (const raw of ordered) {
    if (!raw || typeof raw !== "object") {
      continue;
    }
    const row = /** @type {Record<string, unknown>} */ (raw);
    const gitId = typeof row.id === "string" ? row.id.trim() : "";
    const oidRaw =
      typeof row.sample_commit_oid === "string" ? row.sample_commit_oid.trim().toLowerCase() : "";
    const oid = FULL_OID_RE.test(oidRaw) ? oidRaw : "";
    const actor =
      row.actor && typeof row.actor === "object"
        ? /** @type {Record<string, unknown>} */ (row.actor)
        : null;
    const actorLogin =
      typeof actor?.login === "string" && actor.login.trim() ? actor.login.trim() : null;

    const attributedLogin =
      (gitId ? attributionsByGitId.get(gitId) : undefined) ??
      (oid ? attributionsByOid.get(oid) : undefined) ??
      actorLogin ??
      null;

    if (attributedLogin) {
      const lower = attributedLogin.toLowerCase();
      const profile = profilesByLower.get(lower);
      if ((!profile || profile.stale) && !seenLogins.has(lower) && logins.length < cap) {
        seenLogins.add(lower);
        logins.push(profile?.login ?? attributedLogin);
      }
      continue;
    }

    // If `attributionsByOid` already recorded `null`, GitHub has confirmed this OID is unlinked.
    if (oid && !attributionsByOid.has(oid) && !seenOids.has(oid) && sampleOids.length < cap) {
      seenOids.add(oid);
      sampleOids.push(oid);
    }
  }

  return Object.freeze({
    sampleOids: Object.freeze(sampleOids),
    logins: Object.freeze(logins),
  });
}

/**
 * A view's standing ask for the GitHub identities of the rows it shows. The view calls
 * `want` on every paint with what its rows still lack (`collectEnrichmentTargets`), and
 * one question is asked once for each hold its answers name:
 *
 * - Nothing is sent while GitHub is being asked or the snapshot's hold stands.
 * - A question is sent when it is new, or when the snapshot has named another hold than
 *   the last answer to it did: the backoff a failed job left has lifted, or a held ask is
 *   free to go. Asking used to spend the question whatever the answer, so a view answered
 *   with a failure never asked again (mb-fonb). The answer to one POST still never starts
 *   the next, whatever either clock says, because the same answer names the same hold.
 * - A hold is noticed on every paint, while it stands too. One that came and went between
 *   two asks, as the backoff of a reader's failed Retry does, would otherwise leave the
 *   snapshot naming what it named when the question was last put, and the view silent.
 * - An ask another run overtook, as a reader's Retry does, was never judged: it is
 *   forgotten, and `revisit` lets the view ask again once what overtook it has landed.
 * - A request that failed stays asked for the hold it was sent under, so a server that
 *   cannot answer is not asked in a loop; the view's notice offers Retry. So does one
 *   that was aborted with nothing in its place, or sent through a released handle: no
 *   run is on its way whose answer could differ, and forgetting it would ask at once,
 *   and again as each ask ended the same way (mb-euc2).
 * - A reader's Retry is an ask of its own, and leaves this one as it is. What it changes
 *   shows in the snapshot: rows that lack something else, or another hold.
 * - A reader's Refresh of the Contributors tab is an ask of its own too, and names only
 *   the tab's first rows (`CONTRIBUTORS_ENRICH_BATCH_SIZE`). Sent through
 *   `refreshForReader`, it forgets the question that stood once the projection has taken
 *   its answer, where that question names what the Refresh did not: a row past the batch
 *   that GitHub could not answer for is asked about again, and not left until the tab
 *   next comes into view (mb-v1ei). A Refresh that named all of it has asked GitHub
 *   itself, and one that failed forgets nothing. Overview's panel lists fewer
 *   contributors than its Refresh names, so its Refresh reaches every row.
 *
 * How an ask ended is what the projection says of that run (`refreshRun`), never what the
 * handle shows when the ask settles: the projection's other subscribers are told first,
 * and another view's ask may be on its way by then.
 *
 * The tab in view asks as a visible page. A view kept behind another tab asks
 * speculatively, from the share kept for work nobody is looking at (`gh_budget.py`), which
 * is refused without a word when that share is spent: `forget` when the view comes into
 * view asks again as the page the reader is looking at. `forget` is for what no answer
 * shows, which is that and a reset of saved data. The server alone knows which targets a
 * job took, so nothing here records them.
 *
 * @param {Pick<MetabrowserProjectionHandle, "get" | "freshness" | "error" | "refreshRun">} handle
 * @param {Pick<MetabrowserPublicSdk, "refreshWork" | "autoRefreshHeld">} sdk
 * @param {{revisit: () => void}} options `revisit` repaints the view, which asks again
 */
export function createIdentityAsk(handle, sdk, options) {
  /**
   * The question last put: its wording, the commits and accounts it names, the hold it
   * was put under, and whether its ask has ended.
   *
   * @type {{
   *   question: string,
   *   names: readonly string[],
   *   hold: string | null,
   *   answered: boolean,
   * } | null}
   */
  let last = null;

  /** @param {unknown} snapshot @returns {string | null} */
  const holdNamed = (snapshot) => {
    const hold = sdk.refreshWork(null, snapshot).hold;
    return hold === null ? null : `${hold.reason}@${hold.retry_at ?? ""}`;
  };

  return Object.freeze({
    /**
     * @param {Readonly<{sampleOids: readonly string[], logins: readonly string[]}>} targets
     * @param {{inView: boolean}} view
     */
    want(targets, view) {
      const snapshot = handle.get();
      if (!snapshot || (targets.sampleOids.length === 0 && targets.logins.length === 0)) {
        return;
      }
      const hold = holdNamed(snapshot);
      if (last?.answered && last.hold !== hold) {
        // Another hold than the answer named: the question is due once nothing holds it.
        last = null;
      }
      if (
        sdk.refreshWork(handle, snapshot).state === "in_flight" ||
        sdk.autoRefreshHeld(snapshot)
      ) {
        return;
      }
      // The question is what is asked about, in any order: choosing another of the same
      // rows asks nothing new.
      const question = JSON.stringify([[...targets.sampleOids].sort(), [...targets.logins].sort()]);
      if (last !== null && last.question === question) {
        return;
      }
      const names = [...targets.sampleOids, ...targets.logins];
      const mine = { question, names, hold, answered: false };
      last = mine;
      void handle
        .refreshRun({
          sample_oids: [...targets.sampleOids],
          logins: [...targets.logins],
          ...(view.inView ? {} : { speculative: true }),
        })
        .then((run) => {
          if (last !== mine) {
            return;
          }
          if (run.ended === "superseded") {
            last = null;
            options.revisit();
            return;
          }
          // An answer names its own hold. A request that failed or was aborted names
          // none, and stays asked for the hold it was sent under.
          if (run.ended === "applied") {
            mine.hold = holdNamed(run.snapshot);
          }
          mine.answered = true;
        })
        // `refreshRun` never rejects, so this is the view's own repaint failing in
        // `revisit`: said here, where nothing else would hear of it.
        .catch((error) => {
          console.error("contributors identity ask: the view could not be revisited", error);
        });
    },
    /** Forget what was asked, so the next `want` asks whatever its rows lack. */
    forget() {
      last = null;
    },
    /**
     * Send a reader's Refresh of the view's page for *targets*, the first of its rows,
     * as the reader's own ask. Once the projection has taken its answer, the question
     * that stood when it was sent is forgotten if it names anything the Refresh did not,
     * so the next `want` puts it again. A question put since that answer landed already
     * asks afresh, and stays. A Refresh that failed, was aborted or was overtaken forgets
     * nothing: forgetting there would send the question after every failure.
     *
     * @param {Readonly<{sampleOids: readonly string[], logins: readonly string[]}>} targets
     * @returns {Promise<MetabrowserRefreshRun>}
     */
    refreshForReader(targets) {
      const stood = last;
      const named = new Set([...targets.sampleOids, ...targets.logins]);
      const asked =
        named.size > 0
          ? { sample_oids: [...targets.sampleOids], logins: [...targets.logins], retry: true }
          : undefined;
      return handle.refreshRun(asked).then((run) => {
        if (
          run.ended === "applied" &&
          stood !== null &&
          last === stood &&
          stood.names.some((name) => !named.has(name))
        ) {
          last = null;
        }
        return run;
      });
    },
  });
}

/**
 * Whether any cached GitHub login or profile name matches *query* (so search can find contributors
 * by `@login` or GitHub profile display name even when local Git author names differ).
 *
 * @param {unknown} ghSnapshot
 * @param {string} query
 * @returns {boolean}
 */
export function hasGitHubQueryMatch(ghSnapshot, query) {
  const needle = query.trim().toLowerCase();
  if (!needle) {
    return false;
  }
  if (needle.startsWith("@")) {
    return true;
  }
  const clean = needle;
  const { attributionsByOid, attributionsByGitId, profilesByLower } =
    parseGitHubSnapshot(ghSnapshot);
  for (const login of attributionsByGitId.values()) {
    if (login.toLowerCase().includes(clean)) {
      return true;
    }
  }
  for (const login of attributionsByOid.values()) {
    if (login?.toLowerCase().includes(clean)) {
      return true;
    }
  }
  for (const profile of profilesByLower.values()) {
    if (
      profile.login.toLowerCase().includes(clean) ||
      profile.name?.toLowerCase().includes(clean)
    ) {
      return true;
    }
  }
  return false;
}

/**
 * Match a merged contributor row against a search query across display name, `@login`, GitHub
 * profile name, and local Git author names.
 *
 * @param {MergedContributorRow} row
 * @param {string} query
 * @returns {boolean}
 */
export function matchesContributorQuery(row, query) {
  const raw = query.trim().toLowerCase();
  if (!raw) {
    return true;
  }
  const needle = raw.startsWith("@") ? raw.slice(1) : raw;
  if (!needle) {
    return Boolean(row.login);
  }
  if (raw.startsWith("@")) {
    return Boolean(row.login?.toLowerCase().includes(needle));
  }
  if (row.name.toLowerCase().includes(needle)) {
    return true;
  }
  if (row.login?.toLowerCase().includes(needle)) {
    return true;
  }
  if (row.profile?.name?.toLowerCase().includes(needle)) {
    return true;
  }
  return row.gitNames.some((n) => n.toLowerCase().includes(needle));
}

/**
 * Pick the earlier of two ISO-8601 UTC timestamps.
 *
 * @param {string | null} a
 * @param {string | null} b
 * @returns {string | null}
 */
function minIso(a, b) {
  if (!a) {
    return b;
  }
  if (!b) {
    return a;
  }
  const ea = parseUtcEpochSeconds(a);
  const eb = parseUtcEpochSeconds(b);
  if (ea === null) {
    return b;
  }
  if (eb === null) {
    return a;
  }
  return ea <= eb ? a : b;
}

/**
 * Pick the later of two ISO-8601 UTC timestamps.
 *
 * @param {string | null} a
 * @param {string | null} b
 * @returns {string | null}
 */
function maxIso(a, b) {
  if (!a) {
    return b;
  }
  if (!b) {
    return a;
  }
  const ea = parseUtcEpochSeconds(a);
  const eb = parseUtcEpochSeconds(b);
  if (ea === null) {
    return b;
  }
  if (eb === null) {
    return a;
  }
  return ea >= eb ? a : b;
}

/**
 * Deterministically merge local Git contributor rows with GitHub attributions, profiles, and
 * SQLite pull-request stats into ranked `MergedContributorRow` records.
 *
 * @param {readonly unknown[]} gitRows
 * @param {unknown} ghSnapshot
 * @param {{
 *   totalWindowCommits?: number,
 *   includeBots?: boolean,
 *   sort?: ContributorSort,
 *   query?: string,
 *   clientFilterQuery?: boolean,
 *   bucketCount?: number,
 *   timelineBuckets?: readonly {start: string, end: string}[],
 *   axisUnit?: import("./pulse-timeline-chart.js").TimelineBucketUnit,
 *   bucketStep?: number,
 *   formatInteger?: (n: number) => string,
 * }} [options]
 * @returns {readonly MergedContributorRow[]}
 */
export function mergeGitAndGitHubContributors(gitRows, ghSnapshot, options = {}) {
  if (!Array.isArray(gitRows) || gitRows.length === 0) {
    return Object.freeze([]);
  }
  const fmt = options.formatInteger ?? fallbackFormatInteger;
  const sort = options.sort ?? "commits";
  const includeBots = options.includeBots !== false;
  const timelineBuckets = Array.isArray(options.timelineBuckets) ? options.timelineBuckets : [];
  const bucketCount = Math.max(0, options.bucketCount ?? timelineBuckets.length);
  const axisUnit = normalizeBucketUnit(options.axisUnit, "week");
  const bucketStep = inferBucketStep(axisUnit, timelineBuckets, options.bucketStep);
  const { attributionsByOid, attributionsByGitId, profilesByLower, pullsByLower, issuesByLower } =
    parseGitHubSnapshot(ghSnapshot);

  /**
   * @typedef {{
   *   groupKey: string,
   *   login: string | null,
   *   gitIds: Set<string>,
   *   gitIdCommits: Map<string, number>,
   *   gitNames: Set<string>,
   *   latestGitName: string,
   *   latestGitEpoch: number,
   *   fallbackAvatarUrl: string | null,
   *   commits: number,
   *   coauthoredCommits: number,
   *   firstCommitAt: string | null,
   *   lastCommitAt: string | null,
   *   isBot: boolean,
   *   rawEmailsSum: number,
   *   sampleCommitOids: string[],
   *   confirmedUnlinked: boolean,
   *   sparklineCounts: number[],
   * }} MutableGroup
   */

  /** @type {Map<string, MutableGroup>} */
  const groups = new Map();

  for (let index = 0; index < gitRows.length; index++) {
    const raw = gitRows[index];
    if (!raw || typeof raw !== "object") {
      continue;
    }
    const rec = /** @type {Record<string, unknown>} */ (raw);
    const actor =
      rec.actor && typeof rec.actor === "object"
        ? /** @type {Record<string, unknown>} */ (rec.actor)
        : null;
    const rawId = typeof rec.id === "string" && rec.id.trim() ? rec.id.trim() : `git:row-${index}`;
    const rawName =
      typeof actor?.name === "string" && actor.name.trim()
        ? actor.name.trim()
        : typeof rec.title === "string" && rec.title.trim()
          ? rec.title.trim()
          : "Contributor";
    const sampleOidRaw =
      typeof rec.sample_commit_oid === "string" ? rec.sample_commit_oid.trim().toLowerCase() : "";
    const sampleOid = FULL_OID_RE.test(sampleOidRaw) ? sampleOidRaw : null;
    const actorLogin =
      typeof actor?.login === "string" && actor.login.trim() ? actor.login.trim() : null;

    const resolvedLogin =
      attributionsByGitId.get(rawId) ??
      (sampleOid ? attributionsByOid.get(sampleOid) : undefined) ??
      actorLogin ??
      null;

    const lowerLogin = resolvedLogin ? resolvedLogin.toLowerCase() : null;
    const profile = lowerLogin ? (profilesByLower.get(lowerLogin) ?? null) : null;
    const canonicalLogin = profile?.login ?? resolvedLogin;
    const groupKey = lowerLogin ? `gh:${lowerLogin}` : rawId;

    const commits = Math.max(0, Math.trunc(Number(rec.commits) || 0));
    const coauthored = Math.max(0, Math.trunc(Number(rec.coauthored_commits) || 0));
    const firstCommitAt =
      typeof rec.first_commit_at === "string" && rec.first_commit_at ? rec.first_commit_at : null;
    const lastCommitAt =
      typeof rec.last_commit_at === "string" && rec.last_commit_at
        ? rec.last_commit_at
        : typeof rec.updated_at === "string" && rec.updated_at
          ? rec.updated_at
          : null;
    const lastEpoch = parseUtcEpochSeconds(lastCommitAt) ?? -1;
    const rowEmailsCount = Math.max(1, Math.trunc(Number(rec.emails_count) || 1));
    const rowBot =
      rec.is_bot === true ||
      actor?.is_bot === true ||
      (canonicalLogin ? canonicalLogin.toLowerCase().endsWith("[bot]") : false);
    const rowAvatar = safeHttpsUrl(actor?.avatar_url);
    const rawSpark = Array.isArray(rec.sparkline) ? rec.sparkline : [];
    const targetLen = Math.max(bucketCount, rawSpark.length);

    let group = groups.get(groupKey);
    if (!group) {
      group = {
        groupKey,
        login: canonicalLogin,
        gitIds: new Set(),
        gitIdCommits: new Map(),
        gitNames: new Set(),
        latestGitName: rawName,
        latestGitEpoch: lastEpoch,
        fallbackAvatarUrl: rowAvatar,
        commits: 0,
        coauthoredCommits: 0,
        firstCommitAt: null,
        lastCommitAt: null,
        isBot: Boolean(profile?.isBot),
        rawEmailsSum: 0,
        sampleCommitOids: [],
        // A group with no login is one Git row, so its one sample commit answers for it.
        confirmedUnlinked: sampleOid !== null && attributionsByOid.get(sampleOid) === null,
        sparklineCounts: new Array(targetLen).fill(0),
      };
      groups.set(groupKey, group);
    }

    if (canonicalLogin && !group.login) {
      group.login = canonicalLogin;
    }
    if (rawId.startsWith("git:")) {
      group.gitIds.add(rawId);
      group.gitIdCommits.set(rawId, (group.gitIdCommits.get(rawId) ?? 0) + commits);
    }
    group.gitNames.add(rawName);
    if (lastEpoch >= group.latestGitEpoch) {
      group.latestGitEpoch = lastEpoch;
      group.latestGitName = rawName;
    }
    if (!group.fallbackAvatarUrl && rowAvatar) {
      group.fallbackAvatarUrl = rowAvatar;
    }
    group.commits += commits;
    group.coauthoredCommits += coauthored;
    group.firstCommitAt = minIso(group.firstCommitAt, firstCommitAt);
    group.lastCommitAt = maxIso(group.lastCommitAt, lastCommitAt);
    group.isBot = group.isBot || rowBot;
    group.rawEmailsSum += rowEmailsCount;
    if (sampleOid && !group.sampleCommitOids.includes(sampleOid)) {
      group.sampleCommitOids.push(sampleOid);
    }
    if (group.sparklineCounts.length < targetLen) {
      while (group.sparklineCounts.length < targetLen) {
        group.sparklineCounts.push(0);
      }
    }
    for (let i = 0; i < rawSpark.length; i++) {
      const val = Math.max(0, Math.trunc(Number(rawSpark[i]) || 0));
      group.sparklineCounts[i] += val;
    }
  }

  let totalMergedCommits = 0;
  for (const group of groups.values()) {
    totalMergedCommits += group.commits;
  }
  const shareDenom =
    typeof options.totalWindowCommits === "number" && options.totalWindowCommits > 0
      ? options.totalWindowCommits
      : totalMergedCommits;

  /** @type {MergedContributorRow[]} */
  const merged = [];

  for (const group of groups.values()) {
    const login = group.login;
    const lowerLogin = login ? login.toLowerCase() : null;
    const profile = lowerLogin ? (profilesByLower.get(lowerLogin) ?? null) : null;
    const pulls = lowerLogin ? (pullsByLower.get(lowerLogin) ?? null) : null;
    const issues = lowerLogin ? (issuesByLower.get(lowerLogin) ?? null) : null;
    const isBot = group.isBot || Boolean(profile?.isBot);
    if (!includeBots && isBot) {
      continue;
    }
    const id = login ? `gh:${login}` : group.groupKey;
    const gitIds = Object.freeze(
      [...group.gitIds].sort((a, b) => {
        const cb = group.gitIdCommits.get(b) ?? 0;
        const ca = group.gitIdCommits.get(a) ?? 0;
        if (cb !== ca) {
          return cb - ca;
        }
        return a.localeCompare(b);
      }),
    );
    const gitNames = Object.freeze([...group.gitNames]);
    const name = profile?.name || group.latestGitName || login || "Contributor";
    const avatarUrl = profile?.avatarUrl ?? group.fallbackAvatarUrl;
    const avatarUrlLarge = profile?.avatarUrlLarge ?? avatarUrl;
    const share = shareDenom > 0 ? group.commits / shareDenom : 0;
    const sharePct = Math.round(share * 100);
    const shareLabel = formatShareLabel(share);
    const lastActiveEpoch = parseUtcEpochSeconds(group.lastCommitAt);
    const activeSpanLabel = formatActiveSpan(group.firstCommitAt, group.lastCommitAt);
    const emailsCount = Math.max(gitIds.length, group.rawEmailsSum, 1);

    const sparkCounts =
      bucketCount > 0 ? group.sparklineCounts.slice(0, bucketCount) : group.sparklineCounts;
    while (sparkCounts.length < bucketCount) {
      sparkCounts.push(0);
    }
    let rowMax = 0;
    for (const c of sparkCounts) {
      if (c > rowMax) {
        rowMax = c;
      }
    }
    /** @type {SparklineBucketView[]} */
    const sparkline = sparkCounts.map((commits, i) => {
      const heightPct =
        commits === 0 || rowMax === 0 ? 0 : Math.max(12, Math.round((commits / rowMax) * 100));
      const tb = timelineBuckets[i];
      const sEpoch = tb ? parseUtcEpochSeconds(tb.start) : null;
      const eEpoch = tb ? parseUtcEpochSeconds(tb.end) : null;
      const { tooltip } = formatBucketTooltip(sEpoch, eEpoch, {
        unit: axisUnit,
        bucketStep,
        commits,
        fallbackSpan: tb?.start || `Bucket ${i + 1}`,
        formatInteger: fmt,
      });
      return Object.freeze({
        commits,
        heightPct,
        tooltip,
      });
    });

    merged.push(
      Object.freeze({
        rank: 0,
        id,
        gitIds,
        gitNames,
        name,
        login,
        avatarUrl,
        avatarUrlLarge,
        isBot,
        identity: login ? "linked" : group.confirmedUnlinked ? "unlinked" : "unknown",
        commits: group.commits,
        coauthoredCommits: group.coauthoredCommits,
        share,
        sharePct,
        shareLabel,
        firstCommitAt: group.firstCommitAt,
        lastCommitAt: group.lastCommitAt,
        lastActiveEpoch,
        activeSpanLabel,
        emailsCount,
        sampleCommitOid: group.sampleCommitOids[0] ?? null,
        sampleCommitOids: Object.freeze(group.sampleCommitOids),
        profile,
        pulls,
        issues,
        sparklineCounts: Object.freeze(sparkCounts),
        sparkline: Object.freeze(sparkline),
        href: `/view/#${formatContributorFragment(id)}`,
      }),
    );
  }

  const filtered =
    options.clientFilterQuery && typeof options.query === "string" && options.query.trim()
      ? merged.filter((row) => matchesContributorQuery(row, /** @type {string} */ (options.query)))
      : merged;

  filtered.sort((a, b) => {
    if (sort === "recent") {
      const ea = a.lastActiveEpoch ?? -1;
      const eb = b.lastActiveEpoch ?? -1;
      if (eb !== ea) {
        return eb - ea;
      }
      if (b.commits !== a.commits) {
        return b.commits - a.commits;
      }
      return a.id.localeCompare(b.id);
    }
    if (sort === "pulls") {
      const pa = a.pulls?.total ?? 0;
      const pb = b.pulls?.total ?? 0;
      if (pb !== pa) {
        return pb - pa;
      }
      if (b.commits !== a.commits) {
        return b.commits - a.commits;
      }
      const ea = a.lastActiveEpoch ?? -1;
      const eb = b.lastActiveEpoch ?? -1;
      if (eb !== ea) {
        return eb - ea;
      }
      return a.id.localeCompare(b.id);
    }
    if (sort === "name") {
      const cmp = a.name.toLowerCase().localeCompare(b.name.toLowerCase());
      if (cmp !== 0) {
        return cmp;
      }
      return a.id.localeCompare(b.id);
    }
    // Default `"commits"`: (-commits, -lastActiveEpoch, id).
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

  return Object.freeze(filtered.map((row, idx) => Object.freeze({ ...row, rank: idx + 1 })));
}

/**
 * Shared helper for `Overview` (`repo-pulse-panel.js`): merge `pulse.top_contributors` with cached
 * GitHub attributions & profiles so Overview Top 5 Contributors show canonical GitHub names,
 * `@login`, avatars, merged multi-email counts, and `#contributor=gh:<login>` drill-down links.
 *
 * @param {readonly unknown[]} pulseContributors
 * @param {unknown} ghSnapshot
 * @param {{limit?: number, totalCommits?: number}} [options]
 * @returns {Readonly<{
 *   rows: readonly Readonly<{
 *     id: string,
 *     name: string,
 *     login: string | null,
 *     avatarUrl: string | null,
 *     isBot: boolean,
 *     commits: number,
 *     sharePct: number,
 *     barPct: number,
 *     lastActiveAt: string | null,
 *     lastActiveEpoch: number | null,
 *     href: string,
 *   }>[],
 *   mergedDuplicates: number,
 * }>}
 */
export function mergeOverviewTopContributors(pulseContributors, ghSnapshot, options = {}) {
  const limit = Math.max(1, options.limit ?? 5);
  if (!Array.isArray(pulseContributors) || pulseContributors.length === 0) {
    return Object.freeze({ rows: Object.freeze([]), mergedDuplicates: 0 });
  }
  const merged = mergeGitAndGitHubContributors(pulseContributors, ghSnapshot, {
    totalWindowCommits: options.totalCommits,
    includeBots: true,
    sort: "commits",
  });
  const mergedDuplicates = Math.max(0, pulseContributors.length - merged.length);
  const top = merged.slice(0, limit);
  let maxCommits = 0;
  for (const row of top) {
    if (row.commits > maxCommits) {
      maxCommits = row.commits;
    }
  }
  const rows = Object.freeze(
    top.map((row) =>
      Object.freeze({
        id: row.id,
        name: row.name,
        login: row.login,
        avatarUrl: row.avatarUrl,
        isBot: row.isBot,
        commits: row.commits,
        sharePct: row.sharePct,
        barPct:
          row.commits === 0 || maxCommits === 0
            ? 0
            : Math.max(6, Math.round((row.commits / maxCommits) * 100)),
        lastActiveAt: row.lastCommitAt,
        lastActiveEpoch: row.lastActiveEpoch,
        href: row.href,
      }),
    ),
  );
  return Object.freeze({ rows, mergedDuplicates });
}

/**
 * Resolve a selected contributor ID against merged rows, supporting exact match, case-insensitive
 * `gh:` login match, AND `git:<hash>` membership inside a merged `gh:<login>` contributor's
 * `gitIds` so selecting a local Git row survives subsequent GitHub unification!
 *
 * @param {readonly MergedContributorRow[]} rows
 * @param {string | null | undefined} selectedId
 * @returns {MergedContributorRow | null}
 */
export function resolveSelectedContributor(rows, selectedId) {
  if (!selectedId || !Array.isArray(rows) || rows.length === 0) {
    return null;
  }
  const exact = rows.find((row) => row.id === selectedId);
  if (exact) {
    return exact;
  }
  const lower = selectedId.toLowerCase();
  if (lower.startsWith("gh:")) {
    const byLogin = rows.find((row) => row.id.toLowerCase() === lower);
    if (byLogin) {
      return byLogin;
    }
  }
  const byGitId = rows.find((row) => row.gitIds.includes(selectedId));
  return byGitId ?? null;
}

/**
 * Cap merged local Git IDs sent to `/api/git/contributor` to `MAX_CONTRIBUTOR_DETAIL_IDS`,
 * preserving `gitIds`'s highest-commit-first priority order so prolific contributors with > 16
 * historical emails never fail profile detail loading with HTTP 400.
 *
 * @param {readonly string[]} gitIds
 * @param {number} [maxIds]
 * @returns {readonly string[]}
 */
export function capDetailGitIds(gitIds, maxIds = MAX_CONTRIBUTOR_DETAIL_IDS) {
  if (!Array.isArray(gitIds) || gitIds.length === 0) {
    return Object.freeze([]);
  }
  const cap = Math.max(1, Math.trunc(maxIds));
  return gitIds.length <= cap ? gitIds : Object.freeze(gitIds.slice(0, cap));
}

/**
 * Describe the full `Contributors` (`C`) view model from the Git contributors directory snapshot
 * (plus any loaded pagination pages), cached GitHub enrichment snapshot, and current UI state.
 *
 * @param {unknown} gitSnapshot
 * @param {unknown} ghSnapshot
 * @param {Partial<ContributorsUiState>} uiState
 * @param {{
 *   isGithub?: boolean,
 *   accumulatedRows?: readonly unknown[],
 *   clientFilterQuery?: boolean,
 *   formatInteger?: (n: number) => string,
 *   gitError?: unknown,
 *   ghError?: unknown,
 *   githubInFlight?: boolean,
 *   pinStale?: boolean,
 *   updatedAt?: string | null,
 *   nowMs?: number,
 * }} [options] `githubInFlight` is the GitHub contributors handle's `mb.refreshWork`
 *   verdict (`in_flight`), the only reason to say identities are on their way; `nowMs` is
 *   the clock a held attempt's time is said on.
 * @returns {ContributorsViewDescription}
 */
export function describeContributorsView(gitSnapshot, ghSnapshot, uiState = {}, options = {}) {
  const fmt = options.formatInteger ?? fallbackFormatInteger;
  const isGithub = options.isGithub === true;
  const windowVal =
    uiState.window === "1y" || uiState.window === "90d" || uiState.window === "30d"
      ? uiState.window
      : "all";
  const scopeVal = uiState.scope === "all" ? "all" : "default";
  const requestedSort =
    uiState.sort === "recent" || uiState.sort === "name" || (uiState.sort === "pulls" && isGithub)
      ? uiState.sort
      : "commits";
  const q = typeof uiState.q === "string" ? uiState.q : "";
  const includeBots = uiState.includeBots !== false;
  const includeCoauthors = uiState.includeCoauthors === true;
  const requestedSelectedId =
    typeof uiState.selectedId === "string" && uiState.selectedId.trim()
      ? uiState.selectedId.trim()
      : null;

  const git =
    gitSnapshot && typeof gitSnapshot === "object"
      ? /** @type {Record<string, unknown>} */ (gitSnapshot)
      : null;
  const gh =
    ghSnapshot && typeof ghSnapshot === "object"
      ? /** @type {Record<string, unknown>} */ (ghSnapshot)
      : null;

  const ghState = typeof gh?.state === "string" ? gh.state : "absent";
  const ghReason = typeof gh?.reason === "string" ? gh.reason : "";
  const ghLast =
    gh?.last_refresh && typeof gh.last_refresh === "object"
      ? /** @type {Record<string, unknown>} */ (gh.last_refresh)
      : null;
  const ghOutcome = typeof ghLast?.outcome === "string" ? ghLast.outcome : "";
  const ghHasData = ghState === "current" || ghState === "stale";

  /** @type {ContributorsViewDescription["githubNotice"]} */
  const noNotice = Object.freeze({
    show: false,
    severity: null,
    message: null,
    actionLabel: null,
  });
  /**
   * The notice for a tab whose GitHub data is missing, as Pulse and Activity say theirs: a
   * failure and its remedy, else the reason an automatic ask is held, with Retry. A tab
   * that shows GitHub's data says nothing of a paused update, and a failure of the saved
   * data itself is said whatever is shown.
   *
   * @param {boolean} dataMissing
   * @returns {ContributorsViewDescription["githubNotice"]}
   */
  const noticeWhen = (dataMissing) => {
    if (!isGithub || options.pinStale === true) {
      return noNotice;
    }
    const sdk = refreshOutcomeSdk();
    const lastPolicy = gh && gh.refreshing !== true ? sdk.refreshOutcomePolicy(ghOutcome) : null;
    const reasonPolicy = gh && gh.refreshing !== true ? sdk.refreshOutcomePolicy(ghReason) : null;
    const failureKind = lastPolicy !== null ? ghOutcome : reasonPolicy !== null ? ghReason : "";
    const policy = lastPolicy ?? reasonPolicy;
    const isCacheFailure =
      failureKind === "newer_cache" ||
      failureKind === "unknown_cache" ||
      failureKind === "cache_unwritable";
    const lastRefresh =
      gh?.last_refresh && typeof gh.last_refresh === "object"
        ? /** @type {{reset_at?: unknown}} */ (gh.last_refresh)
        : null;
    const resetAt = typeof lastRefresh?.reset_at === "string" ? lastRefresh.reset_at : null;
    if (policy?.noticeVisible && (dataMissing || isCacheFailure)) {
      return Object.freeze({
        show: true,
        severity: policy.severity,
        message:
          failureKind === "rate_limited"
            ? sdk.rateLimitText(resetAt, options.nowMs)
            : sdk.refreshFailureText(
                failureKind,
                {},
                "Could not load GitHub contributor profiles; showing local Git data.",
              ),
        ...noticeOffer(policy.action),
      });
    }
    if (dataMissing && options.ghError) {
      const errObj =
        typeof options.ghError === "object" && options.ghError !== null
          ? /** @type {{status?: unknown, code?: unknown}} */ (options.ghError)
          : null;
      const isRateLimited = errObj?.status === 429 || errObj?.code === "too_many";
      return Object.freeze({
        show: true,
        severity: isRateLimited ? "warning" : "error",
        message: isRateLimited
          ? sdk.rateLimitText(null)
          : "Could not load GitHub contributor profiles; showing local Git data.",
        ...noticeOffer("retry"),
      });
    }
    const hold = sdk.refreshWork(null, gh).hold;
    if (dataMissing && hold !== null) {
      return Object.freeze({
        show: true,
        severity: "warning",
        message: sdk.refreshHoldText(hold, options.nowMs),
        ...noticeOffer("retry"),
      });
    }
    return noNotice;
  };

  const ghUpdatedAt =
    typeof ghLast?.at === "string" && ghLast.at
      ? ghLast.at
      : typeof options.updatedAt === "string" && options.updatedAt
        ? options.updatedAt
        : null;
  const freshness = Object.freeze({
    updatedAt: ghUpdatedAt,
    updatedEpoch: parseUtcEpochSeconds(ghUpdatedAt),
    refreshing: gh?.refreshing === true,
  });

  const emptySummary = Object.freeze({
    contributorsTotal: 0,
    contributorsMatching: 0,
    contributorsActive30d: 0,
    commitsInScope: 0,
    commitsDefault: 0,
    commitsAll: 0,
    timeframeLabel: null,
  });
  const defaultAxisUnit =
    windowVal === "30d" || windowVal === "90d"
      ? /** @type {const} */ ("day")
      : /** @type {const} */ ("week");
  const emptyAxis = Object.freeze({
    start: null,
    end: null,
    startLabel: null,
    endLabel: null,
    unit: /** @type {import("./pulse-timeline-chart.js").TimelineBucketUnit} */ (defaultAxisUnit),
    bucketStep: 1,
    caption: describeBucketUnit(defaultAxisUnit, 1, windowVal),
    bucketCount: 0,
    ticks: buildResponsiveAxisTicks([]),
  });
  const emptyPagination = Object.freeze({
    hasMore: false,
    nextAfter: null,
    loadedCount: 0,
    totalMatching: 0,
    scannedCount: 0,
    clientFiltered: false,
  });

  /**
   * @param {ContributorsViewDescription["status"]} status
   * @param {string | null} errorMessage
   * @param {boolean} errorRetryable
   */
  const shellResult = (status, errorMessage, errorRetryable) =>
    Object.freeze({
      status,
      errorMessage,
      errorRetryable,
      isGithub,
      window: windowVal,
      scope: scopeVal,
      defaultBranch:
        typeof git?.default_branch === "string" && git.default_branch.trim()
          ? git.default_branch.trim()
          : typeof git?.served_ref === "string" && git.served_ref.trim()
            ? git.served_ref.trim()
            : null,
      sort: requestedSort,
      q,
      includeBots,
      includeCoauthors,
      shallow: git?.shallow === true,
      shallowSince:
        typeof git?.shallow_since === "string" && git.shallow_since.trim()
          ? git.shallow_since.trim().slice(0, 10)
          : null,
      truncated: false,
      freshness,
      githubNotice: noticeWhen(!ghHasData),
      identitiesPending: false,
      summary: emptySummary,
      axis: emptyAxis,
      timeline: Object.freeze([]),
      rows: Object.freeze([]),
      pagination: emptyPagination,
      selectedId: null,
      selectedRow: null,
    });

  if (git && git.is_repo === false) {
    return shellResult("not_repo", null, false);
  }

  const progress =
    git?.progress && typeof git.progress === "object"
      ? /** @type {Record<string, unknown>} */ (git.progress)
      : null;
  const progressState = typeof progress?.state === "string" ? progress.state : "";

  if ((!git || progressState === "indexing") && options.pinStale === true) {
    return shellResult(
      "error",
      "Another revision is now served. Reload the page to view contributors.",
      false,
    );
  }

  if ((!git || progressState === "indexing") && options.gitError) {
    return shellResult("error", "Could not load repository contributors.", true);
  }

  if (!git || progressState === "indexing") {
    return shellResult("loading", null, false);
  }

  if (progressState === "failed") {
    const reason =
      typeof progress?.reason === "string" && progress.reason.trim()
        ? progress.reason.trim()
        : "Could not compute repository contributors.";
    return shellResult("error", reason, true);
  }

  const totals =
    git.totals && typeof git.totals === "object"
      ? /** @type {Record<string, unknown>} */ (git.totals)
      : {};
  const contributorsTotalRaw = Math.max(0, Math.trunc(Number(totals.contributors_total) || 0));
  const contributorsMatchingRaw = Math.max(
    0,
    Math.trunc(Number(totals.contributors_matching) || 0),
  );
  const contributorsActive30d = Math.max(
    0,
    Math.trunc(Number(totals.contributors_active_30d) || 0),
  );
  const commitsDefault = Math.max(0, Math.trunc(Number(totals.commits_default) || 0));
  const commitsAll = Math.max(0, Math.trunc(Number(totals.commits_all) || 0));
  const commitsWindow = Math.max(0, Math.trunc(Number(totals.commits_window) || 0));

  const rawAxis =
    git.axis && typeof git.axis === "object"
      ? /** @type {Record<string, unknown>} */ (git.axis)
      : {};
  const axisStart = typeof rawAxis.start === "string" && rawAxis.start ? rawAxis.start : null;
  const axisEnd = typeof rawAxis.end === "string" && rawAxis.end ? rawAxis.end : null;
  const axisUnit = normalizeBucketUnit(rawAxis.unit, defaultAxisUnit);
  const rawTimeline = Array.isArray(git.timeline) ? git.timeline : [];
  const axisBucketStep = inferBucketStep(axisUnit, rawTimeline, rawAxis.bucket_step);
  const bucketCount = Math.max(0, Math.trunc(Number(rawAxis.bucket_count) || rawTimeline.length));

  let maxTimelineCommits = 0;
  for (const raw of rawTimeline) {
    if (raw && typeof raw === "object") {
      const c = Math.max(
        0,
        Math.trunc(Number(/** @type {Record<string, unknown>} */ (raw).commits) || 0),
      );
      if (c > maxTimelineCommits) {
        maxTimelineCommits = c;
      }
    }
  }

  /** @type {TimelineBucketView[]} */
  const timeline = [];
  for (const raw of rawTimeline) {
    if (!raw || typeof raw !== "object") {
      continue;
    }
    const rec = /** @type {Record<string, unknown>} */ (raw);
    const start = typeof rec.start === "string" ? rec.start : "";
    const end = typeof rec.end === "string" ? rec.end : "";
    const commits = Math.max(0, Math.trunc(Number(rec.commits) || 0));
    const authors = Math.max(0, Math.trunc(Number(rec.authors) || 0));
    const heightPct =
      commits === 0 || maxTimelineCommits === 0
        ? 0
        : Math.max(8, Math.round((commits / maxTimelineCommits) * 100));
    const sEpoch = parseUtcEpochSeconds(start);
    const eEpoch = parseUtcEpochSeconds(end);
    const { tooltip } = formatBucketTooltip(sEpoch, eEpoch, {
      unit: axisUnit,
      bucketStep: axisBucketStep,
      commits,
      authors,
      fallbackSpan: start || "Bucket",
      formatInteger: fmt,
    });
    timeline.push(Object.freeze({ start, end, commits, authors, heightPct, tooltip }));
  }

  const rawRows = Array.isArray(options.accumulatedRows)
    ? options.accumulatedRows
    : Array.isArray(git.rows)
      ? git.rows
      : [];

  const isClientFiltered = options.clientFilterQuery === true && Boolean(q.trim());
  const unfilteredMerged = mergeGitAndGitHubContributors(rawRows, gh, {
    totalWindowCommits: commitsWindow,
    includeBots,
    sort: requestedSort,
    bucketCount: timeline.length || bucketCount,
    timelineBuckets: timeline,
    axisUnit,
    bucketStep: axisBucketStep,
    formatInteger: fmt,
  });
  const mergedRows = isClientFiltered
    ? Object.freeze(
        unfilteredMerged
          .filter((row) => matchesContributorQuery(row, q))
          .map((row, idx) => Object.freeze({ ...row, rank: idx + 1 })),
      )
    : unfilteredMerged;

  // Whether the tab shows GitHub's word on any contributor, over every loaded row and
  // whatever a search hides, and whether any row is still to be asked about: one with a
  // commit to ask with and no answer. A snapshot can be `stale` on pull request counts
  // alone, so its state does not say whether an identity is on screen.
  let identitiesShown = false;
  let identitiesWanted = false;
  for (const row of unfilteredMerged) {
    if (row.identity !== "unknown") {
      identitiesShown = true;
    } else if (row.sampleCommitOid !== null) {
      identitiesWanted = true;
    }
  }
  const githubNotice = noticeWhen(!ghHasData || (identitiesWanted && !identitiesShown));
  // The mark for identities on their way: only while GitHub is being asked, and never
  // beside a notice, which already says what the tab is waiting for.
  const identitiesPending =
    isGithub && options.githubInFlight === true && identitiesWanted && !githubNotice.show;

  const mergedDelta = Math.max(0, rawRows.length - unfilteredMerged.length);
  const contributorsTotal = Math.max(unfilteredMerged.length, contributorsTotalRaw - mergedDelta);
  const contributorsActive30dDeduped =
    contributorsTotal > 0
      ? Math.min(contributorsTotal, contributorsActive30d)
      : contributorsActive30d;
  const totalUnfilteredMatching = Math.max(
    unfilteredMerged.length,
    contributorsMatchingRaw - mergedDelta,
  );

  // Layer 1 (`GitContributorsResponse`) sets `complete: true` on every `ready` page (meaning the
  // index is ready, not that pagination is exhausted); `next_after !== null` signals more pages.
  const nextAfter = typeof git.next_after === "string" && git.next_after ? git.next_after : null;
  const hasMore = nextAfter !== null;
  const contributorsMatching =
    isClientFiltered && !hasMore ? mergedRows.length : totalUnfilteredMatching;

  const startEpoch = parseUtcEpochSeconds(axisStart);
  const endEpoch = parseUtcEpochSeconds(axisEnd);
  const axisTicks = buildResponsiveAxisTicks(timeline, {
    bucket: axisUnit,
    bucketStep: axisBucketStep,
  });
  const fallbackStartLabel =
    startEpoch !== null
      ? axisUnit === "day"
        ? formatUtcDay(startEpoch)
        : formatUtcMonthYear(startEpoch)
      : null;
  const fallbackEndLabel =
    endEpoch !== null
      ? axisUnit === "day"
        ? formatUtcDay(endEpoch > 0 ? endEpoch - 1 : endEpoch)
        : formatUtcMonthYear(endEpoch > 0 ? endEpoch - 1 : endEpoch)
      : null;
  const axis = Object.freeze({
    start: axisStart,
    end: axisEnd,
    startLabel: axisTicks.wide[0]?.label ?? fallbackStartLabel,
    endLabel:
      axisTicks.wide.length > 0
        ? axisTicks.wide[axisTicks.wide.length - 1].label
        : fallbackEndLabel,
    unit: axisUnit,
    bucketStep: axisBucketStep,
    caption: describeBucketUnit(axisUnit, axisBucketStep, windowVal, timeline),
    bucketCount: timeline.length || bucketCount,
    ticks: axisTicks,
  });

  const summary = Object.freeze({
    contributorsTotal,
    contributorsMatching,
    contributorsActive30d: contributorsActive30dDeduped,
    commitsInScope: commitsWindow,
    commitsDefault,
    commitsAll,
    timeframeLabel: formatActiveSpan(axisStart, axisEnd),
  });

  const selectedRow =
    resolveSelectedContributor(mergedRows, requestedSelectedId) ?? mergedRows[0] ?? null;
  const selectedId = selectedRow?.id ?? null;

  const defaultBranch =
    typeof git.default_branch === "string" && git.default_branch.trim()
      ? git.default_branch.trim()
      : typeof git.served_ref === "string" && git.served_ref.trim()
        ? git.served_ref.trim()
        : null;
  const shallow = git.shallow === true;
  const shallowSince =
    typeof git.shallow_since === "string" && git.shallow_since.trim()
      ? git.shallow_since.trim().slice(0, 10)
      : null;

  const status = mergedRows.length === 0 && commitsWindow === 0 && !q.trim() ? "empty" : "ready";

  return Object.freeze({
    status,
    errorMessage: null,
    errorRetryable: false,
    isGithub,
    window: windowVal,
    scope: scopeVal,
    defaultBranch,
    sort: requestedSort,
    q,
    includeBots,
    includeCoauthors,
    shallow,
    shallowSince,
    truncated: progress?.truncated === true || git.truncated === true,
    freshness,
    githubNotice,
    identitiesPending,
    summary,
    axis,
    timeline: Object.freeze(timeline),
    rows: mergedRows,
    pagination: Object.freeze({
      hasMore,
      nextAfter,
      loadedCount: mergedRows.length,
      totalMatching: contributorsMatching,
      scannedCount: unfilteredMerged.length,
      clientFiltered: isClientFiltered,
    }),
    selectedId,
    selectedRow,
  });
}

/**
 * Describe the in-app Contributor Profile detail panel from the selected directory row, the
 * on-demand `/api/git/contributor` detail snapshot, and optional targeted GitHub snapshot.
 *
 * @param {MergedContributorRow | null | undefined} selectedRow
 * @param {unknown} gitDetailSnapshot
 * @param {unknown} ghProfileSnapshot
 * @param {{
 *   shortCommit?: (commit: string) => string,
 *   detailLoading?: boolean,
 *   detailError?: unknown,
 *   identitiesExpanded?: boolean,
 *   formatInteger?: (n: number) => string,
 * }} [options]
 * @returns {ContributorProfileDescription}
 */
export function describeContributorProfile(
  selectedRow,
  gitDetailSnapshot,
  ghProfileSnapshot,
  options = {},
) {
  const fmtCommit = options.shortCommit ?? ((/** @type {string} */ value) => value);
  const emptyFacts = Object.freeze({
    company: null,
    location: null,
    website: null,
    memberSince: null,
    publicRepos: null,
    followers: null,
  });
  const emptyIdentities = Object.freeze({
    count: 0,
    gitIds: Object.freeze([]),
    label: "",
    status: /** @type {const} */ ("unavailable"),
    items: Object.freeze([]),
  });
  const emptyMetrics = Object.freeze({
    commitsScope: 0,
    commitsDefault: null,
    commitsAll: null,
    coauthoredCommits: 0,
    shareLabel: "0%",
    firstCommitLabel: null,
    lastCommitLabel: null,
    lastActiveEpoch: null,
    pulls: null,
    issues: null,
  });
  const emptyAreas = Object.freeze({
    loading: false,
    items: Object.freeze([]),
    commitsScanned: 0,
    truncated: false,
    unavailableReason: null,
  });

  if (!selectedRow) {
    return Object.freeze({
      status: "empty",
      errorMessage: null,
      errorRetryable: false,
      id: null,
      name: "",
      login: null,
      isBot: false,
      identity: "unknown",
      avatarUrl: null,
      avatarUrlLarge: null,
      githubProfileUrl: null,
      bio: null,
      facts: emptyFacts,
      identities: emptyIdentities,
      metrics: emptyMetrics,
      areas: emptyAreas,
      recentCommits: Object.freeze([]),
      recentPulls: Object.freeze([]),
      recentIssues: Object.freeze([]),
    });
  }

  const detail =
    gitDetailSnapshot && typeof gitDetailSnapshot === "object"
      ? /** @type {Record<string, unknown>} */ (gitDetailSnapshot)
      : null;
  const detailContrib =
    detail?.contributor && typeof detail.contributor === "object"
      ? /** @type {Record<string, unknown>} */ (detail.contributor)
      : null;
  const detailProgress =
    detail?.progress && typeof detail.progress === "object"
      ? /** @type {Record<string, unknown>} */ (detail.progress)
      : null;
  const detailIndexing = detailProgress?.state === "indexing";

  const { profilesByLower, pullsByLower, issuesByLower } = parseGitHubSnapshot(ghProfileSnapshot);
  const lowerLogin = selectedRow.login ? selectedRow.login.toLowerCase() : null;
  const ghProfile =
    (lowerLogin !== null ? profilesByLower.get(lowerLogin) : undefined) ?? selectedRow.profile;
  const ghPulls =
    (lowerLogin !== null ? pullsByLower.get(lowerLogin) : undefined) ?? selectedRow.pulls;
  const ghIssues =
    (lowerLogin !== null ? issuesByLower.get(lowerLogin) : undefined) ?? selectedRow.issues ?? null;

  const login = ghProfile?.login ?? selectedRow.login;
  const name = ghProfile?.name || selectedRow.name;
  const avatarUrl = ghProfile?.avatarUrl ?? selectedRow.avatarUrl;
  const avatarUrlLarge = ghProfile?.avatarUrlLarge ?? selectedRow.avatarUrlLarge ?? avatarUrl;
  const isBot = selectedRow.isBot || Boolean(ghProfile?.isBot);
  const githubProfileUrl =
    ghProfile?.htmlUrl ??
    (login ? safeHttpsUrl(`https://github.com/${encodeURIComponent(login)}`) : null);

  const websiteUrl = ghProfile?.websiteUrl ?? null;
  const memberEpoch = parseUtcEpochSeconds(ghProfile?.createdAt);
  const facts = Object.freeze({
    company: ghProfile?.company ?? null,
    location: ghProfile?.location ?? null,
    website: websiteUrl
      ? Object.freeze({ url: websiteUrl, label: formatWebsiteLabel(websiteUrl) })
      : null,
    memberSince: memberEpoch !== null ? formatUtcMonthYear(memberEpoch) : null,
    publicRepos: ghProfile?.publicRepos ?? null,
    followers: ghProfile?.followers ?? null,
  });

  // Identities transparency (only reveals raw emails when detail returned `identities` for `include_identities=1`).
  const rawIdentities = Array.isArray(detailContrib?.identities) ? detailContrib.identities : [];
  /** @type {Readonly<{contributorId: string, name: string, email: string | null, commits: number}>[]} */
  const identityItems = [];
  for (const raw of rawIdentities) {
    if (!raw || typeof raw !== "object") {
      continue;
    }
    const item = /** @type {Record<string, unknown>} */ (raw);
    const cid = typeof item.contributor_id === "string" ? item.contributor_id : "";
    const iname = typeof item.name === "string" && item.name.trim() ? item.name.trim() : name;
    const email = typeof item.email === "string" && item.email.trim() ? item.email.trim() : null;
    const commits = Math.max(0, Math.trunc(Number(item.commits) || 0));
    identityItems.push(Object.freeze({ contributorId: cid, name: iname, email, commits }));
  }
  const identityCount = Math.max(
    selectedRow.gitIds.length,
    selectedRow.emailsCount,
    identityItems.length,
    1,
  );
  const identityWord = identityCount === 1 ? "Git author identity" : "Git author identities";
  const identityLabel =
    selectedRow.identity === "unlinked"
      ? `${identityCount} unlinked ${identityWord}`
      : selectedRow.identity === "unknown"
        ? `${identityCount} ${identityWord}`
        : identityCount > 1
          ? `${identityCount} ${identityWord} merged via GitHub`
          : `1 ${identityWord} linked via GitHub`;

  // Loading only while the detail that lists them is on its way; a detail that failed or
  // came back without them leaves the list unavailable, never a skeleton.
  const identities = Object.freeze({
    count: identityCount,
    gitIds: selectedRow.gitIds,
    label: identityLabel,
    status: /** @type {"loading" | "ready" | "unavailable"} */ (
      identityItems.length > 0
        ? "ready"
        : detailIndexing || options.detailLoading === true
          ? "loading"
          : "unavailable"
    ),
    items: Object.freeze(identityItems),
  });

  const commitsDefault =
    typeof detailContrib?.commits_default === "number" &&
    Number.isFinite(detailContrib.commits_default)
      ? Math.max(0, Math.trunc(detailContrib.commits_default))
      : null;
  const commitsAll =
    typeof detailContrib?.commits_all === "number" && Number.isFinite(detailContrib.commits_all)
      ? Math.max(0, Math.trunc(detailContrib.commits_all))
      : null;
  const firstEpoch = parseUtcEpochSeconds(
    typeof detailContrib?.first_commit_at === "string"
      ? detailContrib.first_commit_at
      : selectedRow.firstCommitAt,
  );
  const lastIso =
    typeof detailContrib?.last_commit_at === "string"
      ? detailContrib.last_commit_at
      : selectedRow.lastCommitAt;
  const lastEpoch = parseUtcEpochSeconds(lastIso);

  const metrics = Object.freeze({
    commitsScope: selectedRow.commits,
    commitsDefault,
    commitsAll,
    coauthoredCommits:
      typeof detailContrib?.coauthored_commits === "number"
        ? Math.max(selectedRow.coauthoredCommits, Math.trunc(detailContrib.coauthored_commits))
        : selectedRow.coauthoredCommits,
    shareLabel: selectedRow.shareLabel,
    firstCommitLabel: firstEpoch !== null ? formatUtcDay(firstEpoch) : null,
    lastCommitLabel: lastEpoch !== null ? formatUtcDay(lastEpoch) : null,
    lastActiveEpoch: lastEpoch,
    pulls: ghPulls,
    issues: ghIssues,
  });

  // Top touched areas.
  const rawAreas = Array.isArray(detail?.areas) ? detail.areas : [];
  let maxAreaCommits = 0;
  for (const raw of rawAreas) {
    if (raw && typeof raw === "object") {
      const c = Math.max(
        0,
        Math.trunc(Number(/** @type {Record<string, unknown>} */ (raw).commits) || 0),
      );
      if (c > maxAreaCommits) {
        maxAreaCommits = c;
      }
    }
  }
  const areaItems = Object.freeze(
    rawAreas
      .filter((raw) => raw && typeof raw === "object")
      .map((raw) => {
        const rec = /** @type {Record<string, unknown>} */ (raw);
        const path = typeof rec.path === "string" && rec.path ? rec.path : "(root)";
        const commits = Math.max(0, Math.trunc(Number(rec.commits) || 0));
        const share = typeof rec.share === "number" && Number.isFinite(rec.share) ? rec.share : 0;
        const sharePct = Math.round(share * 100);
        const barPct =
          commits === 0 || maxAreaCommits === 0
            ? 0
            : Math.max(6, Math.round((commits / maxAreaCommits) * 100));
        return Object.freeze({ path, commits, sharePct, barPct });
      }),
  );
  const areas = Object.freeze({
    loading: !detail || detailIndexing || options.detailLoading === true,
    items: areaItems,
    commitsScanned: Math.max(0, Math.trunc(Number(detail?.areas_commits_scanned) || 0)),
    truncated: detail?.areas_truncated === true,
    unavailableReason:
      typeof detail?.areas_unavailable_reason === "string" && detail.areas_unavailable_reason
        ? detail.areas_unavailable_reason
        : null,
  });

  // Recent commits linking to `/commit/<sha>`.
  const rawCommits = Array.isArray(detail?.recent_commits) ? detail.recent_commits : [];
  /** @type {ContributorProfileDescription["recentCommits"][number][]} */
  const recentCommits = [];
  for (const raw of rawCommits) {
    if (!raw || typeof raw !== "object") {
      continue;
    }
    const rec = /** @type {Record<string, unknown>} */ (raw);
    const id = typeof rec.id === "string" ? rec.id.trim() : "";
    const href = safeRelativeHref(rec.href) ?? (id ? `/commit/${encodeURIComponent(id)}` : null);
    if (!id || !href) {
      continue;
    }
    const shortId = fmtCommit(id);
    const title = typeof rec.title === "string" && rec.title.trim() ? rec.title.trim() : shortId;
    const updatedAt = typeof rec.updated_at === "string" ? rec.updated_at : null;
    recentCommits.push(
      Object.freeze({
        id,
        shortId,
        href,
        title,
        updatedAt,
        updatedEpoch: parseUtcEpochSeconds(updatedAt),
      }),
    );
  }

  // Recent pull requests from targeted `GET /api/plugin/github/contributors?login=...`.
  const ghObj =
    ghProfileSnapshot && typeof ghProfileSnapshot === "object"
      ? /** @type {Record<string, unknown>} */ (ghProfileSnapshot)
      : null;
  const rawPulls = Array.isArray(ghObj?.recent_pulls) ? ghObj.recent_pulls : [];
  /** @type {ContributorProfileDescription["recentPulls"][number][]} */
  const recentPulls = [];
  for (const raw of rawPulls) {
    if (!raw || typeof raw !== "object") {
      continue;
    }
    const rec = /** @type {Record<string, unknown>} */ (raw);
    const number = Math.trunc(Number(rec.number) || 0);
    const href = safeRelativeHref(rec.href) ?? (number > 0 ? `/pull/${number}` : null);
    if (number <= 0 || !href) {
      continue;
    }
    const title =
      typeof rec.title === "string" && rec.title.trim()
        ? rec.title.trim()
        : `Pull request #${number}`;
    const state = typeof rec.state === "string" && rec.state ? rec.state : "open";
    const updatedAt = typeof rec.updated_at === "string" ? rec.updated_at : null;
    const mergedAt = typeof rec.merged_at === "string" ? rec.merged_at : null;
    let readinessObj = null;
    if (rec.readiness && typeof rec.readiness === "object") {
      const r = /** @type {Record<string, unknown>} */ (rec.readiness);
      const label = typeof r.label === "string" && r.label.trim() ? r.label.trim() : "";
      if (label) {
        readinessObj = Object.freeze({
          verdict: typeof r.verdict === "string" ? r.verdict : "",
          tone: typeof r.tone === "string" ? r.tone : "attention",
          label,
        });
      }
    }
    recentPulls.push(
      Object.freeze({
        number,
        title,
        state,
        href,
        updatedAt,
        updatedEpoch: parseUtcEpochSeconds(updatedAt),
        mergedAt,
        readiness: readinessObj,
      }),
    );
  }

  // Recent issues from targeted `GET /api/plugin/github/contributors?login=...`.
  const rawIssues = Array.isArray(ghObj?.recent_issues) ? ghObj.recent_issues : [];
  /** @type {ContributorProfileDescription["recentIssues"][number][]} */
  const recentIssues = [];
  for (const raw of rawIssues) {
    if (!raw || typeof raw !== "object") {
      continue;
    }
    const rec = /** @type {Record<string, unknown>} */ (raw);
    const number = Math.trunc(Number(rec.number) || 0);
    const href = safeRelativeHref(rec.href) ?? (number > 0 ? `/issue/${number}` : null);
    if (number <= 0 || !href) {
      continue;
    }
    const title =
      typeof rec.title === "string" && rec.title.trim() ? rec.title.trim() : `Issue #${number}`;
    const state = rec.state === "closed" ? "closed" : "open";
    const stateReason =
      typeof rec.state_reason === "string" && rec.state_reason ? rec.state_reason : null;
    /** @type {"open" | "completed" | "not_planned"} */
    const displayState =
      state === "open"
        ? "open"
        : stateReason === "not_planned" || stateReason === "duplicate"
          ? "not_planned"
          : "completed";
    const updatedAt = typeof rec.updated_at === "string" ? rec.updated_at : null;
    const closedAt = typeof rec.closed_at === "string" ? rec.closed_at : null;
    const commentsCount = Math.max(0, Math.trunc(Number(rec.comments_count) || 0));
    recentIssues.push(
      Object.freeze({
        number,
        title,
        state,
        stateReason,
        displayState,
        href,
        updatedAt,
        updatedEpoch: parseUtcEpochSeconds(updatedAt),
        closedAt,
        commentsCount,
      }),
    );
  }

  let status = /** @type {ContributorProfileDescription["status"]} */ ("ready");
  /** @type {string | null} */
  let errorMessage = null;
  let errorRetryable = false;
  if (options.detailError && !detail) {
    status = "error";
    errorMessage = "Could not load contributor activity details.";
    errorRetryable = true;
  } else if (detailIndexing || (options.detailLoading === true && !detail)) {
    status = "loading";
  }

  return Object.freeze({
    status,
    errorMessage,
    errorRetryable,
    id: selectedRow.id,
    name,
    login,
    isBot,
    identity: selectedRow.identity,
    avatarUrl,
    avatarUrlLarge,
    githubProfileUrl,
    bio: ghProfile?.bio ?? null,
    facts,
    identities,
    metrics,
    areas,
    recentCommits: Object.freeze(recentCommits),
    recentPulls: Object.freeze(recentPulls),
    recentIssues: Object.freeze(recentIssues),
  });
}
