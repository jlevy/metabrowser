// Repository Pulse: concise repository overview above File Overview and README (RP-1 = B).
//
// Reads the shared `mb.objects` projections (`"git-pulse"` and, on GitHub repositories,
// `"repo-metadata"` plus any already-registered `"pulls"` collection), so root `.view-header`
// and Overview share one live store record with zero duplicate fetches. Plain folders and
// subfolders return `null` from `resolve()` and issue zero requests.

import {
  buildResponsiveAxisTicks,
  describeBucketUnit,
  describeBucketUnitPlural,
  formatBucketTooltip,
  inferBucketStep,
  normalizeBucketUnit,
  paintTimelineBars,
  renderTimelineAxis,
  renderTimelineCaption,
} from "./pulse-timeline-chart.js";

// Bounded Overview digest row counts (docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md).
// Five rows keep the two-column digest around 210–250 px so README stays visible on first paint.
export const OVERVIEW_TOP_CONTRIBUTORS = 5;
export const OVERVIEW_RECENT_ITEMS = 5;
// Cap topic chips painted in the compact 15 rem Overview rail so up to 20 repository topics
// stay concise and never push the rail taller than a typical Repository Pulse body.
export const OVERVIEW_RAIL_MAX_TOPICS = 6;
// Mirrors FIRST_ROLLUP_WAIT_MS in file-overview-panel.js: fast cached pulse answers paint on
// frame 0 without growing the panel after commit; slower indexing paints the loading skeleton.
export const FIRST_PULSE_WAIT_MS = 100;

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
 * }>} RepoCountItem
 * @typedef {Readonly<{
 *   state: "loading" | "ready" | "empty" | "not_repo" | "error",
 *   errorMessage: string | null,
 *   errorRetryable: boolean,
 *   metadataStatus: Readonly<{
 *     state: string,
 *     pending: boolean,
 *     showNotice: boolean,
 *     noticeText: string | null,
 *     actionLabel: "Fetch" | "Retry" | null,
 *     severity: "error" | "warning" | null,
 *   }>,
 *   about: Readonly<{
 *     description: string | null,
 *     homepage: Readonly<{url: string, label: string}> | null,
 *     topics: readonly string[],
 *     latestRelease: Readonly<{
 *       tagName: string,
 *       title: string,
 *       publishedAt: string | null,
 *       publishedEpoch: number | null,
 *       href: string | null,
 *       releasesTotal: number | null,
 *       isPrerelease: boolean,
 *     }> | null,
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
 *     }> | null,
 *   }>,
 *   counts: readonly RepoCountItem[],
 *   cadence: Readonly<{
 *     unit: import("./pulse-timeline-chart.js").TimelineBucketUnit,
 *     bucketStep: number,
 *     caption: string,
 *     maxCommits: number,
 *     totalCommits: number,
 *     buckets: readonly CadenceBucketView[],
 *     ticks: import("./pulse-timeline-chart.js").ResponsiveTimelineTickSet,
 *   }>,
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

/** @param {string} value @returns {string} */
function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

/**
 * Format an exact local-time tooltip string for an age label when `mb.formatTimestamp` is present.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {number | null | undefined} epochSeconds
 * @returns {string | undefined}
 */
function exactTimestampTip(mb, epochSeconds) {
  if (typeof epochSeconds !== "number" || !Number.isFinite(epochSeconds)) {
    return undefined;
  }
  if (typeof mb.formatTimestamp !== "function") {
    return undefined;
  }
  const formatted = mb.formatTimestamp(epochSeconds);
  return formatted || undefined;
}

/**
 * Format a Repository Pulse digest subheading with the shared `.heading-tally` sequence
 * (docs/design-system.md, "Heading Tallies").
 *
 * @param {string} label
 * @param {string | null} figure
 * @returns {string}
 */
function pulseHeadingHtml(label, figure) {
  const safeLabel = escapeHtml(label);
  if (!figure) {
    return `<span>${safeLabel}</span>`;
  }
  const safeFigure = escapeHtml(figure);
  return (
    `<span>${safeLabel}</span>` +
    `<span class="heading-tally"> <span class="heading-tally-dot" aria-hidden="true">·</span> <span class="heading-tally-figure">${safeFigure}</span></span>`
  );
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

/**
 * Build a static `.git-ref` chip via `mb.refChip(..., { menu: false })` for clickable Overview
 * rows and links, falling back cleanly if a minimal test mock omits `mb.refChip`.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {Document} doc
 * @param {PulseRefPill} pill
 * @returns {HTMLElement}
 */
function createStaticPulseRefChip(mb, doc, pill) {
  if (typeof mb.refChip === "function") {
    return mb.refChip(pill.name, { label: pill.label, kind: pill.kind, menu: false });
  }
  const span = doc.createElement("span");
  span.className = `git-ref git-ref-${pill.kind}`;
  const label = doc.createElement("span");
  label.className = "git-ref-label";
  label.textContent = pill.label;
  span.append(label);
  return span;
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
  /** @type {"Fetch" | "Retry" | null} */
  let actionLabel = null;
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
      actionLabel = policy.action === "retry" ? "Retry" : null;
      severity = policy.severity;
    }
  }
  if (isGithub && !standing && !showNotice && hasMetaError && !pinStale) {
    showNotice = true;
    noticeText = "Could not load GitHub repository metadata.";
    actionLabel = "Retry";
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
  let latestRelease = null;
  if (standing?.latest_release && typeof standing.latest_release === "object") {
    const rel = /** @type {Record<string, unknown>} */ (standing.latest_release);
    const tagName = typeof rel.tag_name === "string" ? rel.tag_name.trim() : "";
    if (tagName) {
      const publishedAt =
        typeof rel.published_at === "string" && rel.published_at
          ? rel.published_at
          : typeof rel.updated_at === "string" && rel.updated_at
            ? rel.updated_at
            : null;
      const releasesTotal =
        typeof standing.releases_total === "number" && Number.isFinite(standing.releases_total)
          ? Math.trunc(standing.releases_total)
          : null;
      latestRelease = Object.freeze({
        tagName,
        title: typeof rel.title === "string" && rel.title.trim() ? rel.title.trim() : tagName,
        publishedAt,
        publishedEpoch: parseUtcEpochSeconds(publishedAt),
        href: safeHttpUrl(rel.url ?? rel.href),
        releasesTotal,
        isPrerelease: rel.is_prerelease === true,
      });
    }
  }
  const communityFiles = detectCommunityFiles(options.rootFiles);
  const hasRail = Boolean(
    homepage || topics.length > 0 || latestRelease || communityFiles.length > 0,
  );
  const about = Object.freeze({
    description,
    homepage,
    topics,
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
    severity,
  });

  if (pulse && pulse.is_repo === false) {
    return Object.freeze({
      state: "not_repo",
      errorMessage: null,
      errorRetryable: false,
      metadataStatus,
      about,
      history: emptyHistory,
      counts: Object.freeze([]),
      cadence: emptyCadence,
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
      cadence: emptyCadence,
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
      cadence: emptyCadence,
      topContributors: Object.freeze({ total: 0, rows: Object.freeze([]) }),
      recentActivity: Object.freeze({ total: 0, rows: Object.freeze([]) }),
    });
  }

  if (!pulse || progressState === "indexing") {
    return Object.freeze({
      state: "loading",
      errorMessage: null,
      errorRetryable: false,
      metadataStatus,
      about,
      history: emptyHistory,
      counts: Object.freeze([]),
      cadence: emptyCadence,
      topContributors: Object.freeze({ total: 0, rows: Object.freeze([]) }),
      recentActivity: Object.freeze({ total: 0, rows: Object.freeze([]) }),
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
      cadence: emptyCadence,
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
      const actorObj =
        lc.actor && typeof lc.actor === "object"
          ? /** @type {Record<string, unknown>} */ (lc.actor)
          : null;
      const actorName =
        typeof actorObj?.name === "string" && actorObj.name.trim()
          ? actorObj.name.trim()
          : typeof actorObj?.login === "string" && actorObj.login.trim()
            ? actorObj.login.trim()
            : null;
      const updatedAt = typeof lc.updated_at === "string" ? lc.updated_at : null;
      const shortId = fmtCommit(id);
      latestCommit = Object.freeze({
        id,
        shortId,
        href,
        title: typeof lc.title === "string" && lc.title.trim() ? lc.title.trim() : shortId,
        updatedAt,
        updatedEpoch: parseUtcEpochSeconds(updatedAt),
        actorName,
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

  // Repository counts band.
  /** @type {RepoCountItem[]} */
  const counts = [];
  counts.push(
    Object.freeze({
      kind: "branches",
      count: branchesCount,
      label: branchesCount === 1 ? "branch" : "branches",
      href: null,
      external: false,
      action: "refs",
    }),
  );
  counts.push(
    Object.freeze({
      kind: "tags",
      count: tagsCount,
      label: tagsCount === 1 ? "tag" : "tags",
      href: null,
      external: false,
      action: "refs",
    }),
  );
  if (typeof standing?.releases_total === "number" && Number.isFinite(standing.releases_total)) {
    const releasesCount = Math.max(0, Math.trunc(standing.releases_total));
    counts.push(
      Object.freeze({
        kind: "releases",
        count: releasesCount,
        label: releasesCount === 1 ? "release" : "releases",
        href: "/view/#activity-releases",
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
    counts.push(
      Object.freeze({
        kind: "pulls",
        count: openPullsCount,
        label: openPullsCount === 1 ? "open pull request" : "open pull requests",
        href: "/pulls",
        external: false,
        action: "pulls",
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
    const slicedContributors = rawContributors.slice(0, OVERVIEW_TOP_CONTRIBUTORS);
    let maxContribCommits = 0;
    for (const raw of slicedContributors) {
      if (raw && typeof raw === "object") {
        const c = Math.max(
          0,
          Math.trunc(Number(/** @type {Record<string, unknown>} */ (raw).commits) || 0),
        );
        if (c > maxContribCommits) {
          maxContribCommits = c;
        }
      }
    }
    for (const raw of slicedContributors) {
      if (!raw || typeof raw !== "object") {
        continue;
      }
      const rec = /** @type {Record<string, unknown>} */ (raw);
      const actor =
        rec.actor && typeof rec.actor === "object"
          ? /** @type {Record<string, unknown>} */ (rec.actor)
          : null;
      const id =
        typeof rec.id === "string" && rec.id ? rec.id : `contrib-${contributorRows.length}`;
      const name =
        typeof actor?.name === "string" && actor.name.trim()
          ? actor.name.trim()
          : typeof rec.title === "string" && rec.title.trim()
            ? rec.title.trim()
            : "Contributor";
      const login =
        typeof actor?.login === "string" && actor.login.trim() ? actor.login.trim() : null;
      const avatarUrl =
        typeof actor?.avatar_url === "string" && actor.avatar_url.startsWith("https://")
          ? actor.avatar_url
          : null;
      const commits = Math.max(0, Math.trunc(Number(rec.commits) || 0));
      const share = typeof rec.share === "number" && Number.isFinite(rec.share) ? rec.share : 0;
      const sharePct = Math.round(share * 100);
      const barPct =
        commits === 0 || maxContribCommits === 0
          ? 0
          : Math.max(6, Math.round((commits / maxContribCommits) * 100));
      const lastActiveAt =
        typeof rec.last_commit_at === "string"
          ? rec.last_commit_at
          : typeof rec.updated_at === "string"
            ? rec.updated_at
            : null;
      const href = safeRelativeHref(rec.href) ?? `/view/#contributor=${encodeURIComponent(id)}`;
      contributorRows.push(
        Object.freeze({
          id,
          name,
          login,
          avatarUrl,
          isBot: rec.is_bot === true || actor?.is_bot === true,
          commits,
          sharePct,
          barPct,
          lastActiveAt,
          lastActiveEpoch: parseUtcEpochSeconds(lastActiveAt),
          href,
        }),
      );
    }
  }

  // Recent Activity digest (up to OVERVIEW_RECENT_ITEMS): prefer the shared `/api/updates`
  // projection when populated; fall back to local pulse + cached open PRs + latest release for
  // zero-CLS first paint and offline/standalone compatibility.
  /** @type {RecentActivityRow[]} */
  const updatesMapped = [];
  const rawUpdatesRows =
    options.updatesSnapshot &&
    typeof options.updatesSnapshot === "object" &&
    Array.isArray(/** @type {Record<string, unknown>} */ (options.updatesSnapshot).rows)
      ? /** @type {readonly unknown[]} */ (
          /** @type {Record<string, unknown>} */ (options.updatesSnapshot).rows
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
    /** @type {string | null} */
    let commitSha = null;
    if (subjectType === "commit" && typeof subjectObj?.id === "string" && subjectObj.id.trim()) {
      commitSha = fmtCommit(subjectObj.id.trim());
    } else if (typeof detailObj?.sha === "string" && detailObj.sha.trim()) {
      commitSha = fmtCommit(detailObj.sha.trim());
    }
    const relHref = safeRelativeHref(rec.href);
    const extHref = relHref ? null : safeHttpUrl(rec.href);
    const actor =
      rec.actor && typeof rec.actor === "object"
        ? /** @type {Record<string, unknown>} */ (rec.actor)
        : null;
    const actorName =
      typeof actor?.login === "string" && actor.login.trim()
        ? actor.login.trim()
        : typeof actor?.name === "string" && actor.name.trim()
          ? actor.name.trim()
          : null;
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
        actorName,
        href: relHref ?? extHref,
        external: Boolean(extHref && !relHref),
        updatedAt,
        updatedEpoch: parseUtcEpochSeconds(updatedAt),
      }),
    );
  }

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
    const actor =
      rec.actor && typeof rec.actor === "object"
        ? /** @type {Record<string, unknown>} */ (rec.actor)
        : null;
    const actorName =
      typeof actor?.login === "string" && actor.login
        ? actor.login
        : typeof actor?.name === "string" && actor.name
          ? actor.name
          : null;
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
        actorName,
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
          href: "/view/#activity-releases",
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

  const state = commitsDefault === 0 && commitsAll === 0 ? "empty" : "ready";
  return Object.freeze({
    state,
    errorMessage: null,
    errorRetryable: false,
    metadataStatus,
    about,
    history,
    counts: Object.freeze(counts),
    cadence,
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

/**
 * Open the shell's branch/tag ref chooser if mounted.
 */
function openRefChooser() {
  const trigger = document.querySelector("#source-ref-selector button");
  if (trigger instanceof HTMLElement) {
    trigger.click();
  }
}

/**
 * Mount the `Repository Pulse` Overview panel into *container*.
 *
 * @param {HTMLElement} container
 * @param {{path?: string, raw?: unknown}} _context
 * @param {{root?: boolean, isGithub?: boolean}} data
 * @param {MetabrowserPublicSdk} mb
 * @param {{signal?: AbortSignal}} [options]
 */
export function mountRepoPulsePanel(container, _context, data, mb, options = {}) {
  const doc = container.ownerDocument ?? document;
  container.classList.add("repo-pulse-body");
  const isGithub = data?.isGithub === true;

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
      void mb.navigation.open({ path: "" }, { viewId: "contributors" });
    }
  });
  contributorsColHead.append(contributorsHeading, allContributorsLink);
  const contributorsList = doc.createElement("ul");
  contributorsList.className = "repo-pulse-list repo-pulse-contributors-list";
  contributorsCol.append(contributorsColHead, contributorsList);

  const activityCol = doc.createElement("div");
  activityCol.className = "repo-pulse-col repo-pulse-activity";
  const activityColHead = doc.createElement("div");
  activityColHead.className = "repo-pulse-col-head";
  const activityHeading = doc.createElement("h3");
  activityHeading.className = "section-heading repo-pulse-col-heading";
  const fullActivityLink = doc.createElement("a");
  fullActivityLink.className = "repo-pulse-col-action repo-pulse-full-activity";
  fullActivityLink.setAttribute("href", "/view/#activity");
  fullActivityLink.textContent = "Full activity";
  fullActivityLink.addEventListener("click", (event) => {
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
      void mb.navigation.open({ path: "" }, { viewId: "activity" });
    }
  });
  activityColHead.append(activityHeading, fullActivityLink);
  const activityList = doc.createElement("ul");
  activityList.className = "repo-pulse-list repo-pulse-activity-list";
  activityCol.append(activityColHead, activityList);

  digestEl.append(contributorsCol, activityCol);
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

  /**
   * Shared `"updates"` projection (`window=30d&scope=default`) acquired once `git-pulse`
   * confirms a live ready repository so switching Overview -> Activity reuses the warm cache
   * with zero extra fetches and stale/error pages never fire speculative `/api/updates` calls.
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
   * Preserved contributor row DOM cache keyed by contributor `id` so async repaints never
   * recreate unchanged avatar `<img>` elements ("A Repaint Keeps Its Images").
   *
   * @type {Map<string, {
   *   itemEl: HTMLLIElement,
   *   row: HTMLAnchorElement,
   *   avatarUrl: string | null,
   *   actorWrap: HTMLSpanElement,
   *   loginEl: HTMLSpanElement,
   *   countEl: HTMLSpanElement,
   *   barFill: HTMLSpanElement,
   *   ageEl: HTMLSpanElement,
   * }>}
   */
  const contributorCache = new Map();

  let disposed = false;
  let lastNoticeSig = "";
  let lastAboutSig = "";
  let lastRailSig = "";
  let lastHistorySig = "";
  let lastContributorsSig = "";
  let lastActivitySig = "";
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
      latestRelease: about.latestRelease,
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
    if (about.latestRelease) {
      const section = doc.createElement("div");
      section.className = "repo-pulse-rail-group repo-pulse-rail-release";
      const label = doc.createElement("span");
      label.className = "repo-pulse-rail-label";
      label.textContent = "Release";
      const value = doc.createElement("span");
      value.className = "repo-pulse-rail-value";
      const link = doc.createElement("a");
      link.className = "repo-pulse-rail-link repo-pulse-rail-release-link";
      link.setAttribute("href", "/view/#activity-releases");
      link.append(
        createStaticPulseRefChip(mb, doc, {
          name: about.latestRelease.tagName,
          label: about.latestRelease.tagName,
          kind: "tag",
        }),
      );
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
          void mb.navigation.open(
            { path: "", fragment: "activity-releases" },
            { viewId: "activity" },
          );
        }
      });
      value.append(link);
      if (about.latestRelease.publishedEpoch !== null) {
        const age = mb.ageLabel(about.latestRelease.publishedEpoch, {
          style: "relative",
          tip: exactTimestampTip(mb, about.latestRelease.publishedEpoch),
        });
        if (age.textContent) {
          value.append(doc.createTextNode(" "), age);
        }
      }
      section.append(label, value);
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
    const sig = JSON.stringify({
      state: desc.state,
      errorMessage: desc.errorMessage,
      errorRetryable: desc.errorRetryable,
      history: desc.history,
      counts: desc.counts,
      cadence: desc.cadence,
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

    // Summary line: N commits on <branch> (M across all branches) · timeframe · shallow badge
    const summaryRow = doc.createElement("div");
    summaryRow.className = "repo-pulse-summary-row";

    const commitsAction = doc.createElement("button");
    commitsAction.type = "button";
    commitsAction.className = "btn repo-pulse-commits-btn";
    const defaultCount = desc.history.commitsDefault ?? 0;
    const commitWord = defaultCount === 1 ? "commit" : "commits";
    /** @type {MetabrowserCountParts} */
    const commitParts = [
      { number: mb.formatInteger(defaultCount) },
      ` ${commitWord}`,
      ...(desc.history.defaultBranch ? [` on ${desc.history.defaultBranch}`] : []),
    ];
    commitsAction.append(...mb.countPartsNodes(commitParts));
    commitsAction.addEventListener("click", () => {
      openMainSurface(mb, "git", desc.history.latestCommit?.href ?? null);
    });
    summaryRow.append(commitsAction);

    if (desc.history.showAllCommits && desc.history.commitsAll !== null) {
      const allSpan = doc.createElement("span");
      allSpan.className = "repo-pulse-meta-item";
      allSpan.append(
        ...mb.countPartsNodes([
          { number: mb.formatInteger(desc.history.commitsAll) },
          " across all branches",
        ]),
      );
      summaryRow.append(allSpan);
    }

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
      summaryRow.append(tfSpan);
    }

    if (desc.history.shallow) {
      const badge = doc.createElement("span");
      badge.className = "file-header-badge repo-pulse-shallow-badge";
      badge.textContent = desc.history.shallowSince
        ? `Shallow since ${desc.history.shallowSince}`
        : "Shallow clone";
      summaryRow.append(badge);
    }

    if (desc.history.truncated) {
      const badge = doc.createElement("span");
      badge.className = "file-header-badge repo-pulse-shallow-badge";
      badge.textContent = "History window capped";
      summaryRow.append(badge);
    }
    blocks.push(summaryRow);

    // Counts row: branches · tags · releases · open PRs · open issues
    if (desc.counts.length > 0) {
      const countsRow = doc.createElement("div");
      countsRow.className = "repo-pulse-counts-row";
      desc.counts.forEach((item, index) => {
        if (index > 0) {
          countsRow.append(...mb.countPartsNodes([{ separator: "·", spoken: ", " }]));
        }
        const parts = [{ number: mb.formatInteger(item.count) }, ` ${item.label}`];
        if (item.href) {
          const link = doc.createElement("a");
          link.className = `repo-pulse-count-link repo-pulse-count-${item.kind}`;
          link.setAttribute("href", item.href);
          if (item.external) {
            link.setAttribute("target", "_blank");
            link.setAttribute("rel", "noopener noreferrer");
          } else {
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
              if (item.action === "pulls") {
                mouse.preventDefault();
                openMainSurface(mb, "pulls", item.href);
              } else if (item.action === "releases") {
                if (typeof mb.navigation?.open === "function") {
                  mouse.preventDefault();
                  void mb.navigation.open(
                    { path: "", fragment: "activity-releases" },
                    { viewId: "activity" },
                  );
                }
              }
            });
          }
          link.append(...mb.countPartsNodes(parts));
          countsRow.append(link);
        } else if (item.action === "refs") {
          const btn = doc.createElement("button");
          btn.type = "button";
          btn.className = `chip repo-pulse-count-chip repo-pulse-count-${item.kind}`;
          btn.append(...mb.countPartsNodes(parts));
          btn.addEventListener("click", openRefChooser);
          countsRow.append(btn);
        } else {
          const span = doc.createElement("span");
          span.className = `repo-pulse-count-text repo-pulse-count-${item.kind}`;
          span.append(...mb.countPartsNodes(parts));
          countsRow.append(span);
        }
      });
      blocks.push(countsRow);
    }

    // Compact CSS commit-cadence sparkline with explicit unit caption and responsive X-axis
    // increment ticks (zero Chart.js); clicking the bars opens Activity (`Y`).
    if (desc.cadence.buckets.length > 0) {
      const timelineWrap = doc.createElement("div");
      timelineWrap.className = "pulse-timeline repo-pulse-timeline";

      const captionEl = renderTimelineCaption(doc, desc.cadence.caption, {
        className: "repo-pulse-cadence-caption",
      });

      const sparkWrap = doc.createElement("a");
      sparkWrap.className = "repo-pulse-sparkline";
      sparkWrap.href = "/view/#activity";
      sparkWrap.style.setProperty("--pulse-buckets", String(desc.cadence.buckets.length));
      const unitPlural = describeBucketUnitPlural(
        desc.cadence.unit,
        desc.cadence.buckets.length,
        desc.cadence.bucketStep,
        desc.cadence.buckets,
      );
      sparkWrap.setAttribute(
        "aria-label",
        `${desc.cadence.caption} across ${mb.formatInteger(desc.cadence.buckets.length)} ${unitPlural}. Open Activity view.`,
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
          void mb.navigation.open({ path: "" }, { viewId: "activity" });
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

    contributorsHeading.innerHTML = pulseHeadingHtml(
      "Top Contributors",
      top.total > 0 ? mb.formatInteger(top.total) : null,
    );

    /** @type {Set<string>} */
    const activeIds = new Set();
    /** @type {HTMLLIElement[]} */
    const orderedRows = [];

    for (const item of top.rows) {
      activeIds.add(item.id);
      let cached = contributorCache.get(item.id);
      if (!cached || cached.avatarUrl !== item.avatarUrl) {
        cached?.itemEl.remove();
        const itemEl = doc.createElement("li");
        itemEl.className = "repo-pulse-contributor-item";

        const row = doc.createElement("a");
        row.className = "repo-pulse-contributor-row";
        row.setAttribute("data-contributor-id", item.id);
        row.setAttribute("href", item.href);
        row.addEventListener("click", (event) => {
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
            const currentId = row.getAttribute("data-contributor-id") || item.id;
            void mb.navigation.open(
              { path: "", fragment: `contributor=${encodeURIComponent(currentId)}` },
              { viewId: "contributors" },
            );
          }
        });

        const actorWrap = doc.createElement("span");
        actorWrap.className = "repo-pulse-contributor-actor";
        const identity = mb.actorIdentity(item.name, {
          avatar: item.avatarUrl,
          className: "repo-pulse-actor",
          loading: "eager",
        });
        const loginEl = doc.createElement("span");
        loginEl.className = "repo-pulse-contributor-login";
        loginEl.hidden = true;
        actorWrap.append(identity, loginEl);

        const barTrack = doc.createElement("span");
        barTrack.className = "repo-pulse-share-track";
        barTrack.setAttribute("aria-hidden", "true");
        const barFill = doc.createElement("span");
        barFill.className = "repo-pulse-share-fill";
        barTrack.append(barFill);

        const countEl = doc.createElement("span");
        countEl.className = "repo-pulse-contributor-commits";

        const ageEl = doc.createElement("span");
        ageEl.className = "repo-pulse-contributor-age";

        row.append(actorWrap, barTrack, countEl, ageEl);
        itemEl.append(row);
        cached = {
          itemEl,
          row,
          avatarUrl: item.avatarUrl,
          actorWrap,
          loginEl,
          countEl,
          barFill,
          ageEl,
        };
        contributorCache.set(item.id, cached);
      }

      // Patch mutable fields in place without recreating the actor <img>!
      cached.row.setAttribute("data-contributor-id", item.id);
      cached.row.setAttribute("href", item.href);
      const nameNode = cached.actorWrap.querySelector(".actor-name");
      if (nameNode && nameNode.textContent !== item.name) {
        nameNode.textContent = item.name;
      }
      if (item.login && item.login.toLowerCase() !== item.name.toLowerCase()) {
        cached.loginEl.textContent = `@${item.login}`;
        cached.loginEl.hidden = false;
      } else {
        cached.loginEl.textContent = "";
        cached.loginEl.hidden = true;
      }
      cached.barFill.style.setProperty("--share-width", `${item.barPct}%`);
      cached.row.setAttribute(
        "data-tip-text",
        `${item.name}${item.login ? ` (@${item.login})` : ""}: ${mb.formatInteger(item.commits)} ${item.commits === 1 ? "commit" : "commits"} (${item.sharePct}%)`,
      );
      cached.countEl.replaceChildren(
        ...mb.countPartsNodes([{ number: mb.formatInteger(item.commits) }]),
      );
      if (item.lastActiveEpoch !== null) {
        const ageSpan = mb.ageLabel(item.lastActiveEpoch, {
          style: "relative",
          tip: exactTimestampTip(mb, item.lastActiveEpoch),
        });
        cached.ageEl.replaceChildren(ageSpan);
      } else {
        cached.ageEl.replaceChildren();
      }
      orderedRows.push(cached.itemEl);
    }

    // Drop evicted entries no longer in the top N.
    for (const [id, entry] of [...contributorCache.entries()]) {
      if (!activeIds.has(id)) {
        entry.itemEl.remove();
        contributorCache.delete(id);
      }
    }

    // Reconcile list order without detaching already-in-place nodes.
    for (let i = 0; i < orderedRows.length; i++) {
      const want = orderedRows[i];
      const current = contributorsList.children[i] ?? null;
      if (current !== want) {
        contributorsList.insertBefore(want, current);
      }
    }
    while (contributorsList.children.length > orderedRows.length) {
      contributorsList.lastElementChild?.remove();
    }
  }

  /** @param {RepoPulseDescription["recentActivity"]} recent */
  function paintRecentActivity(recent) {
    const sig = JSON.stringify(recent);
    if (sig === lastActivitySig) {
      return;
    }
    lastActivitySig = sig;

    activityHeading.innerHTML = pulseHeadingHtml("Recent Activity", null);

    /** @type {HTMLLIElement[]} */
    const rows = [];
    for (const item of recent.rows) {
      const li = doc.createElement("li");
      li.className = "repo-pulse-activity-item";
      const anchor = doc.createElement(item.href ? "a" : "span");
      anchor.className = "repo-pulse-activity-row";
      if (item.href) {
        anchor.setAttribute("href", item.href);
        if (item.external) {
          anchor.setAttribute("target", "_blank");
          anchor.setAttribute("rel", "noopener noreferrer");
        } else {
          anchor.addEventListener("click", (event) => {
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
            if (item.href?.startsWith("/view/#activity")) {
              if (typeof mb.navigation?.open === "function") {
                mouse.preventDefault();
                const hashIdx = item.href.indexOf("#");
                const fragment = hashIdx >= 0 ? item.href.slice(hashIdx + 1) : "activity";
                void mb.navigation.open({ path: "", fragment }, { viewId: "activity" });
              }
              return;
            }
            if (item.href && typeof mb.navigation?.openRoute === "function") {
              if (mb.navigation.openRoute(item.href)) {
                mouse.preventDefault();
              }
            }
          });
        }
      }

      const icon = doc.createElement("span");
      icon.className = "repo-pulse-inline-icon repo-pulse-activity-icon";
      icon.setAttribute("aria-hidden", "true");
      icon.innerHTML = mb.pulseGlyph(item.icon);

      const title = doc.createElement("span");
      title.className = "repo-pulse-activity-title";
      title.textContent = item.title;

      anchor.append(icon, title);

      if (item.refPill) {
        anchor.append(createStaticPulseRefChip(mb, doc, item.refPill));
      }

      if (item.commitSha) {
        const sha = doc.createElement("code");
        sha.className = "git-commit-sha repo-pulse-activity-sha";
        sha.textContent = item.commitSha;
        anchor.append(sha);
      }

      if (item.actorName) {
        const actor = doc.createElement("span");
        actor.className = "repo-pulse-activity-actor";
        actor.textContent = item.actorName;
        anchor.append(actor);
      }

      if (item.updatedEpoch !== null) {
        const ageWrap = doc.createElement("span");
        ageWrap.className = "repo-pulse-activity-age";
        ageWrap.append(
          mb.ageLabel(item.updatedEpoch, {
            style: "relative",
            tip: exactTimestampTip(mb, item.updatedEpoch),
          }),
        );
        anchor.append(ageWrap);
      }

      li.append(anchor);
      rows.push(li);
    }
    activityList.replaceChildren(...rows);
  }

  let lastAutoPulseRevision = mb.objects.scope().revision;
  let pinChangedEventSeen = window.MetabrowserSourcePinGuard?.hasChanged?.() === true;

  function repaint() {
    if (disposed) {
      return;
    }
    const pinStale =
      pinChangedEventSeen || window.MetabrowserSourcePinGuard?.hasChanged?.() === true;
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
      updatesSnapshot: updatesSnap,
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
      activityList.replaceChildren();
      contributorCache.clear();
      digestEl.hidden = true;
      lastNoticeSig = "";
      lastAboutSig = "";
      lastRailSig = "";
      lastHistorySig = "";
      lastContributorsSig = "";
      lastActivitySig = "";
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
      (desc.topContributors.rows.length > 0 || desc.recentActivity.rows.length > 0);
    digestEl.hidden = !showDigest;
    if (showDigest) {
      paintContributors(desc.topContributors);
      paintRecentActivity(desc.recentActivity);
    }

    if (desc.state !== "loading") {
      resolveInitial();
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
    clearTimeout(readyTimer);
    resolveInitial();
    if (typeof window !== "undefined" && typeof window.removeEventListener === "function") {
      window.removeEventListener("metabrowser:pin-changed", onPinChanged);
    }
    unsubCatalog();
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
      if (updatesHandle) {
        jobs.push(updatesHandle.refresh().catch(() => undefined));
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
 * Create the `repo.pulse` Folder Overview panel spec (`RP-1 = B`: expanded above expanded
 * `File Overview` and `README`, collapsible, hidden on plain folders and subfolders).
 *
 * @param {MetabrowserPublicSdk} mb
 */
export function createRepoPulsePanel(mb) {
  return Object.freeze({
    label: "Repository Pulse",
    placement: /** @type {const} */ ("summary"),
    order: -10,
    presentation: /** @type {const} */ ("surface"),
    required: false,
    collapsible: true,
    defaultExpanded: true,
    printable: false,
    /** @param {{path?: string, raw?: unknown}} context */
    resolve: (context) => {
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
    },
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
