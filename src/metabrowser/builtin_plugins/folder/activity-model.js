// Pure DOM-free model for the streamlined `Activity` (`Y`) root folder view.
//
// Owns ONLY the dedicated chronological Activity Feed (immediately visible at the top of the
// tab with zero telemetry, releases, or branch/tag bands above it), projecting the shared
// `"updates"` snapshot (plus `"github-activity"` and `"github-contributors"` on GitHub roots).

import { normalizeActorWithLookup, parseGitHubIdentityLookup } from "./pulse-digest-rows.js";
import {
  describeGitHubActivityState,
  fallbackFormatInteger,
  fallbackShortCommit,
  formatUtcDay,
  isPulseWindow,
  PULSE_DEFAULT_WINDOW,
  PULSE_WINDOWS,
  parseUtcEpochSeconds,
  safeHttpsUrl,
  safeHttpUrl,
  safeRelativeHref,
  UTC_MONTHS,
} from "./pulse-model.js";

export {
  formatUtcDay,
  isPulseWindow as isActivityWindow,
  PULSE_DEFAULT_WINDOW as ACTIVITY_DEFAULT_WINDOW,
  PULSE_WINDOWS as ACTIVITY_WINDOWS,
  parseUtcEpochSeconds,
  safeHttpsUrl,
  safeHttpUrl,
  safeRelativeHref,
};

// Matches `UPDATES_DEFAULT_LIMIT` in `src/metabrowser/settings.py`.
export const ACTIVITY_FEED_PAGE_LIMIT = 50;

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

const SIGNED_OUT_OUTCOMES = new Set(["not_logged_in", "gh_missing"]);

/**
 * @typedef {import("./pulse-model.js").PulseWindow} ActivityWindow
 * @typedef {import("./pulse-model.js").PulseScope} ActivityScope
 * @typedef {"all" | "commits" | "pulls" | "refs" | "releases" | "issues"} ActivityKindGroupId
 * @typedef {"neutral" | "success" | "warning" | "danger" | "info" | "merged"} ActivityTone
 *
 * @typedef {Readonly<{
 *   matched: boolean,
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
 * }>} ActivityUiState
 *
 * @typedef {Readonly<{
 *   status: "loading" | "ready" | "not_repo" | "error",
 *   errorMessage: string | null,
 *   errorRetryable: boolean,
 *   isGithub: boolean,
 *   window: ActivityWindow,
 *   scope: ActivityScope,
 *   defaultBranch: string | null,
 *   kindGroup: ActivityKindGroupId,
 *   actorFilter: string | null,
 *   actorLabel: string | null,
 *   truncated: boolean,
 *   freshness: Readonly<{
 *     updatedAt: string | null,
 *     updatedEpoch: number | null,
 *     refreshing: boolean,
 *   }>,
 *   githubNotice: import("./pulse-model.js").GitHubActivityNotice,
 *   githubHealth: import("./github-notice.js").FolderGitHubHealth | null,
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

/**
 * Parse `#activity`, `#activity&actor=...`, or `#activity?actor=...`.
 *
 * @param {string | null | undefined} fragment
 * @returns {ParsedActivityFragment}
 */
export function parseActivityFragment(fragment) {
  if (typeof fragment !== "string" || !fragment) {
    return Object.freeze({ matched: false, actor: null });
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
    return Object.freeze({ matched: true, actor: null });
  }
  if (/^activity[?&]/.test(raw)) {
    const params = new URLSearchParams(raw.slice("activity".length + 1));
    const rawActor = params.get("actor")?.trim() ?? "";
    const actor = rawActor && rawActor.length <= 128 && !/\p{Cc}/u.test(rawActor) ? rawActor : null;
    return Object.freeze({ matched: true, actor });
  }
  return Object.freeze({ matched: false, actor: null });
}

/**
 * Format a canonical Activity URL fragment for `mb.navigation.open`.
 *
 * @param {{actor?: string | null}} [options]
 * @returns {string}
 */
export function formatActivityFragment(options = {}) {
  const actor = typeof options.actor === "string" ? options.actor.trim() : "";
  if (actor) {
    return `activity&actor=${encodeURIComponent(actor)}`;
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
 * rendering inside Activity Feed rows.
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
 * Normalize a served repository descriptor (`{ owner, name }` or `"owner/name"`) to lowercase
 * `"owner/name"`, rejecting malformed or traversal segments.
 *
 * @param {unknown} value
 * @returns {string | null}
 */
function normalizeRepoSlug(value) {
  if (typeof value === "string") {
    const trimmed = value.trim().toLowerCase();
    const match = /^([a-z0-9][a-z0-9-]{0,38})\/([a-z0-9._-]{1,100})$/.exec(trimmed);
    if (!match || match[2] === "." || match[2] === "..") {
      return null;
    }
    return trimmed;
  }
  if (value && typeof value === "object") {
    const rec = /** @type {{owner?: unknown, name?: unknown}} */ (value);
    if (typeof rec.owner === "string" && typeof rec.name === "string") {
      return normalizeRepoSlug(`${rec.owner}/${rec.name}`);
    }
  }
  return null;
}

/**
 * Pure row description for `mb.objects.mountList` views of `"event"` and `"update"` objects.
 *
 * @param {MetabrowserObjectRecord} object
 * @param {{
 *   formatInteger?: (n: number) => string,
 *   shortCommit?: (oid: string) => string,
 *   githubContributorsSnapshot?: unknown,
 *   repository?: { owner?: string | null, name?: string | null } | string | null,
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
  let resolvedRelHref =
    rowType === "event" && kind === "release" && relHref === "/view/"
      ? "/view/#pulse-releases"
      : relHref;
  if (!resolvedRelHref && subject?.type === "issue" && typeof subject.id === "string") {
    const issueNum = /^[1-9][0-9]{0,9}$/.test(subject.id) ? subject.id : null;
    const servedRepo = normalizeRepoSlug(options.repository);
    const match =
      issueNum !== null && servedRepo !== null
        ? /^https?:\/\/(?:www\.)?github\.com\/([^/]+)\/([^/]+)\/issues\/([1-9][0-9]{0,9})(#issuecomment-[1-9][0-9]{0,19})?$/i.exec(
            rawHref,
          )
        : null;
    if (
      match !== null &&
      match[3] === issueNum &&
      `${match[1]}/${match[2]}`.toLowerCase() === servedRepo
    ) {
      const anchor = match[4] ? match[4].toLowerCase() : "";
      resolvedRelHref = `/issue/${issueNum}${anchor}`;
    }
  }
  const extHref = resolvedRelHref ? null : safeHttpUrl(rawHref);
  const href = resolvedRelHref ?? extHref ?? "#";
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

/** @param {string} id @returns {string} */
function sourceDisplayLabel(id) {
  switch (id) {
    case "commits":
      return "Git commits";
    case "refs":
      return "Branches and tags";
    case "pull-requests":
      return "Pull requests";
    case "issues":
      return "Issues";
    case "github-activity":
      return "GitHub activity";
    default:
      return id;
  }
}

/**
 * Pure model describing the streamlined `Activity` (`Y`) chronological Activity Feed.
 *
 * @param {unknown} updatesSnapshot
 * @param {unknown} ghActivitySnapshot
 * @param {ActivityUiState} uiState
 * @param {{
 *   isGithub?: boolean,
 *   defaultBranch?: string | null,
 *   githubContributorsSnapshot?: unknown,
 *   updatesError?: unknown,
 *   ghError?: unknown,
 *   updatesLoading?: boolean,
 *   githubInFlight?: boolean,
 *   pinStale?: boolean,
 *   actorNameHint?: string | null,
 *   nowMs?: number,
 * }} [options] `githubInFlight` is the GitHub activity handle's `mb.refreshWork` verdict
 *   (`in_flight`), the only reason to say GitHub activity is on its way; `nowMs` is the
 *   clock a held attempt's time is said on
 * @returns {ActivityViewDescription}
 */
export function describeActivityView(updatesSnapshot, ghActivitySnapshot, uiState, options = {}) {
  const isGithub = options.isGithub === true;
  const pinStale = options.pinStale === true;

  const updates =
    updatesSnapshot && typeof updatesSnapshot === "object"
      ? /** @type {Record<string, unknown>} */ (updatesSnapshot)
      : null;
  const ghAct =
    ghActivitySnapshot && typeof ghActivitySnapshot === "object"
      ? /** @type {Record<string, unknown>} */ (ghActivitySnapshot)
      : null;
  const ghLookup = parseGitHubIdentityLookup(options.githubContributorsSnapshot);

  const defaultBranch =
    typeof options.defaultBranch === "string" && options.defaultBranch.trim()
      ? options.defaultBranch.trim()
      : null;

  const rawFeedRows = Array.isArray(updates?.rows) ? updates.rows : [];
  const newestRowUpdatedAt =
    rawFeedRows.length > 0 &&
    rawFeedRows[0] &&
    typeof rawFeedRows[0] === "object" &&
    typeof (/** @type {Record<string, unknown>} */ (rawFeedRows[0]).updated_at) === "string"
      ? /** @type {string} */ (/** @type {Record<string, unknown>} */ (rawFeedRows[0]).updated_at)
      : null;
  const ghFetchedAt = typeof ghAct?.fetched_at === "string" ? ghAct.fetched_at : null;
  const updatedAt = ghFetchedAt ?? newestRowUpdatedAt;
  const freshness = Object.freeze({
    updatedAt,
    updatedEpoch: parseUtcEpochSeconds(updatedAt),
    refreshing: ghAct?.refreshing === true,
  });

  const hasLocalData = Boolean(updates && updates.is_repo !== false && rawFeedRows.length > 0);
  const ghState = describeGitHubActivityState(ghAct, {
    isGithub,
    pinStale,
    hasLocalData,
    ghError: options.ghError,
    fallbackText: "Could not load GitHub activity; showing local Git activity.",
    nowMs: options.nowMs,
  });
  const githubNotice = ghState.notice;
  const githubHealth = ghState.health;

  const truncated = updates?.truncated === true;

  // Resolve actor display name from hint, cached GitHub contributor profile, or matching feed row.
  let resolvedActorName = options.actorNameHint ?? null;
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
    if (!resolvedActorName && fallbackActorLabel && uiState.actorFilter.startsWith("git:")) {
      resolvedActorName = fallbackActorLabel;
    }
  }
  const actorLabel = formatActorChipLabel(uiState.actorFilter, resolvedActorName);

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

  if (updates && updates.is_repo === false) {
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
      truncated: false,
      freshness,
      githubNotice,
      githubHealth,
      feed: emptyFeed,
    });
  }

  if (!updates && pinStale) {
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
      truncated,
      freshness,
      githubNotice,
      githubHealth,
      feed: emptyFeed,
    });
  }

  if (!updates && options.updatesError) {
    return Object.freeze({
      status: "error",
      errorMessage: "Could not load the activity feed.",
      errorRetryable: true,
      isGithub,
      window: uiState.window,
      scope: uiState.scope,
      defaultBranch,
      kindGroup: uiState.kindGroup,
      actorFilter: uiState.actorFilter,
      actorLabel,
      truncated,
      freshness,
      githubNotice,
      githubHealth,
      feed: emptyFeed,
    });
  }

  if (!updates) {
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
      truncated,
      freshness,
      githubNotice,
      githubHealth,
      feed: emptyFeed,
    });
  }

  const countsByKind =
    updates.counts_by_kind && typeof updates.counts_by_kind === "object"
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
  const rawSources = Array.isArray(updates.sources) ? updates.sources : [];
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

  const ghReason = typeof ghAct?.reason === "string" ? ghAct.reason : "";
  const ghLast =
    ghAct?.last_refresh && typeof ghAct.last_refresh === "object"
      ? /** @type {Record<string, unknown>} */ (ghAct.last_refresh)
      : null;
  const ghOutcome = typeof ghLast?.outcome === "string" ? ghLast.outcome : "";
  const ghSignedOut =
    isGithub &&
    (SIGNED_OUT_OUTCOMES.has(ghReason) ||
      SIGNED_OUT_OUTCOMES.has(ghOutcome) ||
      coverage.some(
        (s) =>
          (s.id === "github-activity" || s.id === "pull-requests" || s.id === "issues") &&
          s.reason !== null &&
          SIGNED_OUT_OUTCOMES.has(s.reason),
      ));

  // A source without an answer leaves the feed empty of its rows, which is not to say that
  // there are none: the bar names it. It speaks of this feed, for a list that has arrived
  // since is in no feed read before it.
  /** @param {(source: ActivitySourceItem) => boolean} chosen */
  const labelsOf = (chosen) =>
    coverage
      .filter(chosen)
      .map((s) => s.label)
      .join(", ");
  const awaited = labelsOf((s) => s.state === "pending" || s.state === "held");
  const failed = labelsOf((s) => s.state === "failed" && !SIGNED_OUT_OUTCOMES.has(s.reason ?? ""));
  /** @type {string[]} */
  const said = [];
  if (!isGithub) {
    said.push("Local Git only");
  } else if (ghSignedOut) {
    said.push("Local Git only — sign in with gh for PR and GitHub activity");
  } else {
    for (const s of coverage) {
      if (s.coversSinceLabel !== null) {
        said.push(`${s.label} since ${s.coversSinceLabel}`);
      }
    }
    if (said.length === 0 && options.githubInFlight === true) {
      said.push("Showing local Git activity while GitHub activity refreshes.");
    } else if (awaited) {
      said.push(`${awaited} not loaded yet`);
    }
  }
  if (failed) {
    said.push(`${failed} could not be loaded`);
  }
  const coverageSummary = said.length > 0 ? said.join(" · ") : null;

  const feedRows = Object.freeze(
    /** @type {MetabrowserObjectRecord[]} */ (
      rawFeedRows.filter((row) => Boolean(row && typeof row === "object"))
    ),
  );
  const nextAfter =
    typeof updates.next_after === "string" && updates.next_after.length > 0
      ? updates.next_after
      : null;
  const hasMore = nextAfter !== null;

  const hasFilters = Boolean(uiState.kindGroup !== "all" || uiState.actorFilter);
  // That nothing matches is said only of a feed every source has answered. Until then the
  // feed says, in the bar's words, which have not: those signed out among them, which the
  // bar tells by sign-in.
  const unread = labelsOf((s) => s.state === "failed");
  const lacking = [
    ...(awaited ? [`${awaited} not loaded yet.`] : []),
    ...(unread ? [`${unread} could not be loaded.`] : []),
  ];
  const emptyText =
    lacking.length > 0
      ? lacking.join(" ")
      : hasFilters
        ? "No matching activity for the current filters."
        : "No activity in this time window.";

  const feedError =
    options.updatesError && !updates
      ? Object.freeze({
          message: "Could not load the activity feed.",
          retryable: !pinStale,
        })
      : null;

  return Object.freeze({
    status: "ready",
    errorMessage: null,
    errorRetryable: false,
    isGithub,
    window: uiState.window,
    scope: uiState.scope,
    defaultBranch,
    kindGroup: uiState.kindGroup,
    actorFilter: uiState.actorFilter,
    actorLabel,
    truncated,
    freshness,
    githubNotice,
    githubHealth,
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
