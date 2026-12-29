// Pure DOM-free model for the streamlined `Activity` (`Y`) root folder view.
//
// Owns ONLY the dedicated chronological Activity Feed (immediately visible at the top of the
// tab with zero telemetry, releases, or branch/tag bands above it), projecting the shared
// `"updates"` snapshot (plus `"github-activity"` and `"github-contributors"` on GitHub roots).
//
// Mirrors `src/metabrowser/updates/verbs.py` as the single-source verb/badge/tone/tier table
// (parity-pinned in `tests/test_activity_session.py`).

import { normalizeActorWithLookup, parseGitHubIdentityLookup } from "./pulse-digest-rows.js";
import {
  describeGitHubActivityState,
  fallbackFormatInteger,
  fallbackShortCommit,
  formatUtcDay,
  isPulseWindow,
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
  PULSE_WINDOWS as ACTIVITY_WINDOWS,
  parseUtcEpochSeconds,
  safeHttpsUrl,
  safeHttpUrl,
  safeRelativeHref,
};

// Decision D10: Activity defaults to `All` (page 1 is bounded by `UPDATES_COMMITS_CAP` and
// virtualized infinite scrolling fetches 50 rows per page).
export const ACTIVITY_DEFAULT_WINDOW = "all";

// Matches `UPDATES_DEFAULT_LIMIT` in `src/metabrowser/settings.py`.
export const ACTIVITY_FEED_PAGE_LIMIT = 50;

export const ACTIVITY_SOURCE_HORIZON_LABEL =
  "GitHub comment and branch events end here; showing commits, pull requests, issues, and releases";

/** @type {Readonly<Record<import("./pulse-model.js").PulseWindow, import("./pulse-model.js").PulseWindow | null>>} */
export const ACTIVITY_NEXT_WINDOW = Object.freeze({
  "24h": "7d",
  "7d": "30d",
  "30d": "90d",
  "90d": "1y",
  "1y": "all",
  all: null,
});

export const ACTIVITY_KIND_GROUPS = Object.freeze([
  Object.freeze({
    id: "all",
    label: "All",
    kinds: Object.freeze([]),
    githubOnly: false,
    autoUngroup: false,
    conditionalOnCount: false,
  }),
  Object.freeze({
    id: "pulls",
    label: "Pull Requests",
    kinds: Object.freeze([
      "stack-merged",
      "stack-opened",
      "opened",
      "ready-for-review",
      "merged",
      "closed",
      "approved",
      "changes-requested",
    ]),
    githubOnly: true,
    autoUngroup: false,
    conditionalOnCount: false,
  }),
  Object.freeze({
    id: "stacks",
    label: "Stacks",
    kinds: Object.freeze(["stack-merged", "stack-opened"]),
    githubOnly: true,
    autoUngroup: false,
    conditionalOnCount: true,
  }),
  Object.freeze({
    id: "comments",
    label: "Comments",
    kinds: Object.freeze(["comment", "issue-comment"]),
    githubOnly: true,
    autoUngroup: false,
    conditionalOnCount: false,
  }),
  Object.freeze({
    id: "issues",
    label: "Issues",
    kinds: Object.freeze(["issue-opened", "issue-closed", "issue-comment"]),
    githubOnly: true,
    autoUngroup: false,
    conditionalOnCount: false,
  }),
  Object.freeze({
    id: "releases",
    label: "Releases",
    kinds: Object.freeze(["release"]),
    githubOnly: true,
    autoUngroup: false,
    conditionalOnCount: false,
  }),
  Object.freeze({
    id: "commits",
    label: "Commits",
    kinds: Object.freeze(["commit", "push"]),
    githubOnly: false,
    autoUngroup: true,
    conditionalOnCount: false,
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
    autoUngroup: true,
    conditionalOnCount: false,
  }),
]);

const SIGNED_OUT_OUTCOMES = new Set(["not_logged_in", "gh_missing"]);
const ZERO_OID_RE = /^0{40}(?:0{24})?$/;
const FULL_HEX_OID_RE = /^[0-9a-f]{40}(?:[0-9a-f]{24})?$/i;

/**
 * @typedef {import("./pulse-model.js").PulseWindow} ActivityWindow
 * @typedef {import("./pulse-model.js").PulseScope} ActivityScope
 * @typedef {"all" | "pulls" | "stacks" | "comments" | "issues" | "releases" | "commits" | "refs"} ActivityKindGroupId
 * @typedef {"neutral" | "success" | "warning" | "danger" | "info" | "merged"} ActivityTone
 * @typedef {1 | 2 | 3} ActivityTier
 *
 * @typedef {Readonly<{
 *   icon: string,
 *   verb: string,
 *   badge: string,
 *   tone: ActivityTone,
 *   tier: ActivityTier,
 * }>} EventVerbDescriptor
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
 *   label: string,
 *   href: string,
 *   external: boolean,
 *   kind: string | null,
 *   title: string | null,
 * }>} ActivityProvenanceLink
 *
 * @typedef {Readonly<{
 *   id: ActivityKindGroupId,
 *   label: string,
 *   kinds: readonly string[],
 *   count: number,
 *   active: boolean,
 *   autoUngroup: boolean,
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
 *   beforeRowKey: string,
 *   coversSince: string,
 *   coversSinceLabel: string | null,
 *   label: string,
 * }>} ActivitySourceHorizon
 *
 * @typedef {Readonly<{
 *   isAll: boolean,
 *   label: string,
 *   nextWindow: ActivityWindow | null,
 *   nextWindowLabel: string | null,
 *   showAllAction: boolean,
 * }>} ActivityEndOfWindow
 *
 * @typedef {Readonly<{
 *   type: "event" | "update",
 *   id: string,
 *   kind: string,
 *   tier: ActivityTier,
 *   icon: string,
 *   verb: string,
 *   verbLabel: string,
 *   verbTone: ActivityTone,
 *   badge: string,
 *   tone: ActivityTone,
 *   entityRef: string | null,
 *   title: string,
 *   hideTitleBesideRef: boolean,
 *   pill: string | null,
 *   stackBadge: string | null,
 *   refPill: ActivityRefPill | null,
 *   refPlacement: "title" | "meta" | null,
 *   baseRef: ActivityRefPill | null,
 *   commitSha: string | null,
 *   pullContextRef: Readonly<{label: string, href: string}> | null,
 *   commentCount: number,
 *   conversationHref: string | null,
 *   provenance: ActivityProvenanceLink | null,
 *   detailText: string | null,
 *   actorName: string | null,
 *   actorLogin: string | null,
 *   avatarUrl: string | null,
 *   updatedAt: string | null,
 *   updatedEpoch: number | null,
 *   href: string,
 *   external: boolean,
 *   expandable: boolean,
 *   associatedCount: number,
 *   associated: readonly MetabrowserObjectRecord[],
 *   associatedTruncated: boolean,
 *   memberCount: number,
 *   membersTruncated: boolean,
 * }>} ActivityFeedRowDescription
 *
 * @typedef {Readonly<{
 *   window: ActivityWindow,
 *   scope: ActivityScope,
 *   kindGroup: ActivityKindGroupId,
 *   actorFilter: string | null,
 *   rawMode?: boolean,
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
 *   rawMode: boolean,
 *   grouped: boolean,
 *   showRawToggle: boolean,
 *   actorFilter: string | null,
 *   actorLabel: string | null,
 *   anchoredNow: number | null,
 *   staleUpdateAvailable: boolean,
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
 *     sourceHorizon: ActivitySourceHorizon | null,
 *     endOfWindow: ActivityEndOfWindow,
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
 * Base descriptors mirroring `CANONICAL_EVENT_VERBS` in `src/metabrowser/updates/verbs.py`.
 *
 * @type {Readonly<Record<string, EventVerbDescriptor>>}
 */
export const CANONICAL_EVENT_VERBS = Object.freeze({
  // Tier 1: High-level workflow milestones
  "stack-merged": Object.freeze({
    icon: "layers",
    verb: "landed stack",
    badge: "Stack landed",
    tone: "merged",
    tier: 1,
  }),
  "stack-opened": Object.freeze({
    icon: "layers",
    verb: "opened stack",
    badge: "Stack opened",
    tone: "info",
    tier: 1,
  }),
  release: Object.freeze({
    icon: "tag",
    verb: "published release",
    badge: "Released",
    tone: "success",
    tier: 1,
  }),
  merged: Object.freeze({
    icon: "gitMerge",
    verb: "merged",
    badge: "Merged",
    tone: "merged",
    tier: 1,
  }),
  opened: Object.freeze({
    icon: "pull",
    verb: "opened",
    badge: "Opened",
    tone: "info",
    tier: 1,
  }),
  "ready-for-review": Object.freeze({
    icon: "pull",
    verb: "marked ready for review",
    badge: "Ready",
    tone: "info",
    tier: 1,
  }),
  closed: Object.freeze({
    icon: "gitPullRequestClosed",
    verb: "closed",
    badge: "Closed",
    tone: "danger",
    tier: 1,
  }),
  approved: Object.freeze({
    icon: "circleCheck",
    verb: "approved",
    badge: "Approved",
    tone: "success",
    tier: 1,
  }),
  "changes-requested": Object.freeze({
    icon: "circleX",
    verb: "requested changes on",
    badge: "Changes requested",
    tone: "warning",
    tier: 1,
  }),
  comment: Object.freeze({
    icon: "messageSquare",
    verb: "commented on",
    badge: "Commented",
    tone: "neutral",
    tier: 1,
  }),
  "issue-opened": Object.freeze({
    icon: "issue",
    verb: "opened issue",
    badge: "Issue opened",
    tone: "info",
    tier: 1,
  }),
  "issue-closed": Object.freeze({
    icon: "circleCheck",
    verb: "closed issue",
    badge: "Issue closed",
    tone: "merged",
    tier: 1,
  }),
  "issue-comment": Object.freeze({
    icon: "messageSquare",
    verb: "commented on issue",
    badge: "Commented",
    tone: "neutral",
    tier: 1,
  }),
  // Tier 2: Standalone Git changes
  commit: Object.freeze({
    icon: "gitCommitHorizontal",
    verb: "committed",
    badge: "Committed",
    tone: "neutral",
    tier: 2,
  }),
  push: Object.freeze({
    icon: "gitCommitHorizontal",
    verb: "pushed to",
    badge: "Pushed",
    tone: "info",
    tier: 2,
  }),
  "tag-created": Object.freeze({
    icon: "tag",
    verb: "tagged",
    badge: "Tagged",
    tone: "info",
    tier: 2,
  }),
  // Tier 3: Low-level ref and file lifecycle events
  "branch-created": Object.freeze({
    icon: "gitBranch",
    verb: "created branch",
    badge: "Branch created",
    tone: "info",
    tier: 3,
  }),
  "branch-deleted": Object.freeze({
    icon: "gitBranch",
    verb: "deleted branch",
    badge: "Branch deleted",
    tone: "warning",
    tier: 3,
  }),
  "force-push": Object.freeze({
    icon: "gitBranch",
    verb: "force-pushed",
    badge: "Force-pushed",
    tone: "warning",
    tier: 3,
  }),
  "ref-moved": Object.freeze({
    icon: "gitBranch",
    verb: "updated branch",
    badge: "Branch updated",
    tone: "neutral",
    tier: 3,
  }),
  "file-modified": Object.freeze({
    icon: "clock",
    verb: "modified",
    badge: "Modified",
    tone: "neutral",
    tier: 3,
  }),
});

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
 * True when selecting *id* auto-ungroups subsumption (`grouped=0`) per decision D8.
 *
 * @param {unknown} id
 * @returns {boolean}
 */
export function isAutoUngroupKindGroup(id) {
  return findActivityKindGroup(id).autoUngroup === true;
}

/**
 * Effective `grouped` boolean sent to `/api/updates` for a given filter chip and `Raw` toggle.
 *
 * @param {unknown} kindGroupId
 * @param {boolean} [rawMode]
 * @returns {boolean}
 */
export function effectiveActivityGrouped(kindGroupId, rawMode = false) {
  return rawMode !== true && !isAutoUngroupKindGroup(kindGroupId);
}

/**
 * Single-source verb, compact badge, semantic tone, icon, and elevation tier for *kind*
 * refined by structured *detail* attributes. Mirrors `describe_event_verb` in
 * `src/metabrowser/updates/verbs.py` 1-to-1.
 *
 * @param {string} kind
 * @param {Record<string, unknown> | null | undefined} [detail]
 * @returns {EventVerbDescriptor}
 */
export function describeEventVerb(kind, detail = null) {
  const info = detail && typeof detail === "object" ? detail : {};

  if (kind === "release") {
    if (info.is_prerelease === true) {
      return Object.freeze({
        icon: "tag",
        verb: "published pre-release",
        badge: "Pre-release",
        tone: "success",
        tier: 1,
      });
    }
    return CANONICAL_EVENT_VERBS.release;
  }

  if (kind === "opened") {
    if (info.action === "reopened") {
      return Object.freeze({
        icon: "pull",
        verb: "reopened",
        badge: "Reopened",
        tone: "info",
        tier: 1,
      });
    }
    if (info.draft === true) {
      return Object.freeze({
        icon: "gitPullRequestDraft",
        verb: "opened draft",
        badge: "Draft",
        tone: "info",
        tier: 1,
      });
    }
    return CANONICAL_EVENT_VERBS.opened;
  }

  if (kind === "issue-opened") {
    if (info.action === "reopened") {
      return Object.freeze({
        icon: "issue",
        verb: "reopened issue",
        badge: "Reopened",
        tone: "info",
        tier: 1,
      });
    }
    return CANONICAL_EVENT_VERBS["issue-opened"];
  }

  if (kind === "issue-closed") {
    const rawReason = info.state_reason;
    if (typeof rawReason === "string") {
      const normalized = rawReason.trim().toLowerCase();
      if (normalized === "completed") {
        return Object.freeze({
          icon: "circleCheck",
          verb: "completed issue",
          badge: "Completed",
          tone: "merged",
          tier: 1,
        });
      }
      if (normalized === "not_planned" || normalized === "duplicate") {
        return Object.freeze({
          icon: "circleSlash",
          verb: "closed issue (not planned)",
          badge: "Not planned",
          tone: "neutral",
          tier: 1,
        });
      }
    }
    return CANONICAL_EVENT_VERBS["issue-closed"];
  }

  if (kind === "commit") {
    if (info.is_merge === true) {
      return Object.freeze({
        icon: "gitCommitHorizontal",
        verb: "merged commit",
        badge: "Committed",
        tone: "neutral",
        tier: 2,
      });
    }
    return CANONICAL_EVENT_VERBS.commit;
  }

  if (Object.hasOwn(CANONICAL_EVENT_VERBS, kind)) {
    return CANONICAL_EVENT_VERBS[/** @type {keyof typeof CANONICAL_EVENT_VERBS} */ (kind)];
  }

  const words = kind.replaceAll("-", " ").trim() || "updated";
  return Object.freeze({
    icon: "clock",
    verb: words,
    badge: words[0].toUpperCase() + words.slice(1),
    tone: "neutral",
    tier: 2,
  });
}

/**
 * Alias for `describeEventVerb` kept for concise call sites and test compatibility.
 *
 * @param {string} kind
 * @param {Record<string, unknown> | null | undefined} [detail]
 * @returns {EventVerbDescriptor}
 */
export function describeActivityKind(kind, detail = null) {
  return describeEventVerb(kind, detail);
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
 * Summarize transitive non-PR associated events under a `stack-merged` or `stack-opened` row
 * into a concise factual disclosure label (e.g. `"5 merge commits, 5 deleted branches"`).
 *
 * @param {readonly unknown[]} plumbingRows
 * @param {{stackKind?: string, formatInteger?: (n: number) => string}} [options]
 * @returns {string}
 */
export function summarizeStackPlumbing(plumbingRows, options = {}) {
  const fmt = options.formatInteger ?? fallbackFormatInteger;
  const isMergedStack = options.stackKind === "stack-merged";
  /** @type {Record<string, number>} */
  const counts = {
    commit: 0,
    "branch-created": 0,
    push: 0,
    "branch-deleted": 0,
    "force-push": 0,
    other: 0,
  };
  for (const raw of plumbingRows) {
    if (!raw || typeof raw !== "object") {
      continue;
    }
    const kind = /** @type {Record<string, unknown>} */ (raw).kind;
    if (typeof kind === "string" && Object.hasOwn(counts, kind)) {
      counts[kind] += 1;
    } else {
      counts.other += 1;
    }
  }
  /** @type {string[]} */
  const parts = [];
  if (counts.commit > 0) {
    const noun = isMergedStack
      ? counts.commit === 1
        ? "merge commit"
        : "merge commits"
      : counts.commit === 1
        ? "commit"
        : "commits";
    parts.push(`${fmt(counts.commit)} ${noun}`);
  }
  if (counts["branch-created"] > 0) {
    const n = counts["branch-created"];
    parts.push(`${fmt(n)} created ${n === 1 ? "branch" : "branches"}`);
  }
  if (counts.push > 0) {
    const n = counts.push;
    parts.push(`${fmt(n)} ${n === 1 ? "push" : "pushes"}`);
  }
  if (counts["branch-deleted"] > 0) {
    const n = counts["branch-deleted"];
    parts.push(`${fmt(n)} deleted ${n === 1 ? "branch" : "branches"}`);
  }
  if (counts["force-push"] > 0) {
    const n = counts["force-push"];
    parts.push(`${fmt(n)} ${n === 1 ? "force-push" : "force-pushes"}`);
  }
  if (counts.other > 0) {
    const n = counts.other;
    parts.push(`${fmt(n)} other ${n === 1 ? "event" : "events"}`);
  }
  return parts.join(", ");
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
 * Parse a subsumed event's provenance reference (`detail.parent_event` or `subsumed_by`)
 * into a safe `"via #42"` / `"via Release vX"` / `"via Stack #N"` descriptor.
 *
 * @param {unknown} raw
 * @param {(n: number) => string} [fmt]
 * @returns {ActivityProvenanceLink | null}
 */
export function describeProvenance(raw, fmt = fallbackFormatInteger) {
  if (!raw || typeof raw !== "object") {
    return null;
  }
  const rec = /** @type {Record<string, unknown>} */ (raw);
  const kind = typeof rec.kind === "string" && rec.kind.trim() ? rec.kind.trim() : null;
  const title = typeof rec.title === "string" && rec.title.trim() ? rec.title.trim() : null;
  const rawHref = typeof rec.href === "string" ? rec.href : "";
  let relHref = safeRelativeHref(rawHref);
  if (kind === "release" && relHref === "/view/") {
    relHref = "/view/#pulse-releases";
  }
  const extHref = relHref ? null : safeHttpUrl(rawHref);
  const href = relHref ?? extHref ?? "#";
  const external = extHref !== null;

  let label = "";
  const pullMatch = relHref ? /^\/pull\/([1-9][0-9]*)(?:$|[/?#])/.exec(relHref) : null;
  const issueMatch = relHref ? /^\/issue\/([1-9][0-9]*)(?:$|[/?#])/.exec(relHref) : null;
  const stackMatch = relHref ? /^\/stack\/([1-9][0-9]*)(?:$|[/?#])/.exec(relHref) : null;
  const idStr = typeof rec.id === "string" ? rec.id : "";

  if (kind === "release") {
    const clean = title ? title.replace(/^release\s+/i, "").trim() : "";
    label = clean ? `via Release ${clean}` : "via Release";
  } else if (stackMatch || kind === "stack-merged" || kind === "stack-opened") {
    const snum = stackMatch
      ? positiveInt(stackMatch[1])
      : positiveInt(/^pull-stack\/([1-9][0-9]*)\//.exec(idStr)?.[1]);
    label = snum !== null ? `via Stack #${fmt(snum)}` : title ? `via ${title}` : "via Stack";
  } else if (pullMatch) {
    const pnum = positiveInt(pullMatch[1]);
    label = pnum !== null ? `via #${fmt(pnum)}` : "via Pull Request";
  } else if (issueMatch) {
    const inum = positiveInt(issueMatch[1]);
    label = inum !== null ? `via #${fmt(inum)}` : "via Issue";
  } else if (title) {
    label = `via ${title}`;
  } else {
    return null;
  }

  return Object.freeze({
    label,
    href,
    external,
    kind,
    title,
  });
}

/**
 * Pure row description for `mb.objects.mountList` views of `"event"` and `"update"` objects,
 * as well as associated child `EventRow` items inside expanded disclosures.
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
  const countsObj =
    rec.counts && typeof rec.counts === "object"
      ? /** @type {Record<string, unknown>} */ (rec.counts)
      : {};
  if (!kind && rowType === "update") {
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
  const kindMeta = describeEventVerb(kind, detail);
  const verb = typeof rec.verb === "string" && rec.verb.trim() ? rec.verb.trim() : kindMeta.verb;
  const verbLabel =
    typeof rec.verb_label === "string" && rec.verb_label.trim()
      ? rec.verb_label.trim()
      : kindMeta.badge;
  const rawVerbTone = typeof rec.verb_tone === "string" ? rec.verb_tone : "";
  /** @type {ActivityTone} */
  const verbTone =
    rawVerbTone === "neutral" ||
    rawVerbTone === "success" ||
    rawVerbTone === "warning" ||
    rawVerbTone === "danger" ||
    rawVerbTone === "info" ||
    rawVerbTone === "merged"
      ? rawVerbTone
      : kindMeta.tone;
  /** @type {ActivityTier} */
  const tier = rec.tier === 1 || rec.tier === 2 || rec.tier === 3 ? rec.tier : kindMeta.tier;

  const ghLookup = parseGitHubIdentityLookup(options.githubContributorsSnapshot);
  const mergeCommitObj =
    detail.merge_commit && typeof detail.merge_commit === "object"
      ? /** @type {Record<string, unknown>} */ (detail.merge_commit)
      : null;
  const rawCommitOid =
    subject?.type === "commit" && typeof subject.id === "string"
      ? subject.id
      : typeof mergeCommitObj?.id === "string"
        ? mergeCommitObj.id
        : typeof detail.oid === "string"
          ? detail.oid
          : typeof detail.sha === "string"
            ? detail.sha
            : typeof detail.commit === "string"
              ? detail.commit
              : typeof detail.after === "string" &&
                  FULL_HEX_OID_RE.test(detail.after) &&
                  !ZERO_OID_RE.test(detail.after)
                ? detail.after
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
  let entityRef = null;
  /** @type {string | null} */
  let pill = null;
  /** @type {string | null} */
  let stackBadge = null;
  /** @type {ActivityRefPill | null} */
  let refPill = null;
  /** @type {"title" | "meta" | null} */
  let refPlacement = null;
  /** @type {ActivityRefPill | null} */
  let baseRef = null;
  /** @type {string | null} */
  let commitSha = null;
  /** @type {Readonly<{label: string, href: string}> | null} */
  let pullContextRef = null;
  /** @type {string | null} */
  let detailText = null;
  let hideTitleBesideRef = false;

  const rawTitle = typeof rec.title === "string" && rec.title.trim() ? rec.title.trim() : verbLabel;
  let cleanTitle = rawTitle;

  if (rowType === "update") {
    const countsLabel = formatUpdateCounts(rec.counts, fmt);
    if (countsLabel) {
      pill = countsLabel;
    }
    if (subject?.type === "ref" && typeof subject.id === "string") {
      refPill = buildRefPill(subject.id, "local");
      refPlacement = refPill ? "meta" : null;
      detailText =
        refPill?.label ?? subject.id.replace(/^refs\/heads\//, "").replace(/^refs\/tags\//, "");
      if (refPill && (cleanTitle === refPill.label || cleanTitle === subject.id)) {
        hideTitleBesideRef = true;
        refPlacement = "title";
      }
    } else if (subject?.type === "pull-request" && typeof subject.id === "string") {
      const pnum = positiveInt(subject.id);
      entityRef = pnum !== null ? `#${fmt(pnum)}` : `#${subject.id}`;
      detailText = entityRef;
    } else if (subject?.type === "issue" && typeof subject.id === "string") {
      const inum = positiveInt(subject.id);
      entityRef = inum !== null ? `#${fmt(inum)}` : `#${subject.id}`;
      detailText = `Issue ${entityRef}`;
    }
    const ctxPr = positiveInt(detail.pull_number);
    if (ctxPr !== null && subject?.type === "ref") {
      pullContextRef = Object.freeze({ label: `#${fmt(ctxPr)}`, href: `/pull/${ctxPr}` });
    }
  } else {
    // EventRow
    if (kind === "stack-merged" || kind === "stack-opened") {
      const snum = positiveInt(detail.stack_number ?? subject?.id);
      if (snum !== null) {
        entityRef = `Stack #${fmt(snum)}`;
        const prefixRe = new RegExp(`^Stack\\s+#${snum}(?:\\s*[:·-]\\s*)?`, "i");
        const stripped = cleanTitle.replace(prefixRe, "").trim();
        cleanTitle = stripped;
      }
      const prCount = positiveInt(detail.pr_count);
      if (prCount !== null) {
        stackBadge = `${fmt(prCount)} ${prCount === 1 ? "PR" : "PRs"}`;
        pill = stackBadge;
      }
    } else if (kind === "release") {
      if (typeof detail.tag_name === "string" && detail.tag_name.trim()) {
        refPill = buildRefPill(detail.tag_name.trim(), "tag");
        refPlacement = refPill ? "meta" : null;
        pill = refPill?.label ?? detail.tag_name.trim();
      }
    } else {
      const num = positiveInt(
        detail.number ??
          (subject?.type === "pull-request" || subject?.type === "issue" ? subject.id : null),
      );
      if (num !== null) {
        entityRef = `#${fmt(num)}`;
        pill = entityRef;
      } else if (typeof detail.tag_name === "string" && detail.tag_name.trim()) {
        refPill = buildRefPill(detail.tag_name.trim(), "tag");
        refPlacement = refPill ? "title" : null;
        pill = refPill?.label ?? detail.tag_name.trim();
      } else if (typeof detail.branch === "string" && detail.branch.trim()) {
        refPill = buildRefPill(detail.branch.trim(), "local");
        refPlacement = refPill ? "title" : null;
        pill = refPill?.label ?? detail.branch.trim();
      } else if (subject?.type === "ref" && typeof subject.id === "string") {
        refPill = buildRefPill(subject.id, subject.id.startsWith("refs/tags/") ? "tag" : "local");
        refPlacement = refPill ? "title" : null;
        pill = refPill?.label ?? null;
      } else if (subject?.type === "commit" && typeof subject.id === "string" && subject.id) {
        commitSha = fmtCommit(subject.id);
        pill = commitSha;
      }

      if (
        refPill &&
        refPlacement === "title" &&
        (cleanTitle === refPill.label || cleanTitle === refPill.ref || cleanTitle === refPill.name)
      ) {
        hideTitleBesideRef = true;
      }

      // Single-PR stack context chip (`Stack #12 (2/5)`).
      const singleStackNum = positiveInt(detail.stack_number);
      if (singleStackNum !== null) {
        const pos = positiveInt(detail.stack_position);
        const size = positiveInt(detail.stack_size);
        stackBadge =
          pos !== null && size !== null
            ? `Stack #${fmt(singleStackNum)} (${fmt(pos)}/${fmt(size)})`
            : `Stack #${fmt(singleStackNum)}`;
      }

      // Open-PR contextualized push / force-push (Rule R5).
      const ctxPr = positiveInt(detail.pull_number);
      if (ctxPr !== null && subject?.type !== "pull-request") {
        pullContextRef = Object.freeze({ label: `#${fmt(ctxPr)}`, href: `/pull/${ctxPr}` });
      }
    }

    if (!commitSha) {
      if (typeof detail.merge_commit_short === "string" && detail.merge_commit_short.trim()) {
        commitSha = detail.merge_commit_short.trim();
      } else if (typeof mergeCommitObj?.id === "string" && mergeCommitObj.id.trim()) {
        commitSha = fmtCommit(mergeCommitObj.id.trim());
      } else if (typeof detail.short_id === "string" && detail.short_id.trim()) {
        commitSha = detail.short_id.trim();
      } else if (typeof detail.oid === "string" && detail.oid.trim()) {
        commitSha = fmtCommit(detail.oid.trim());
      } else if (typeof detail.sha === "string" && detail.sha.trim()) {
        commitSha = fmtCommit(detail.sha.trim());
      } else if (typeof detail.commit === "string" && detail.commit.trim()) {
        commitSha = fmtCommit(detail.commit.trim());
      } else if (
        typeof detail.after === "string" &&
        FULL_HEX_OID_RE.test(detail.after) &&
        !ZERO_OID_RE.test(detail.after)
      ) {
        commitSha = fmtCommit(detail.after);
      } else if (
        kind === "branch-deleted" &&
        typeof detail.before === "string" &&
        FULL_HEX_OID_RE.test(detail.before) &&
        !ZERO_OID_RE.test(detail.before)
      ) {
        commitSha = fmtCommit(detail.before);
      }
    }

    if (typeof detail.base_ref === "string" && detail.base_ref.trim()) {
      baseRef = buildRefPill(detail.base_ref.trim(), "local");
      detailText = `into ${baseRef?.label ?? detail.base_ref.trim()}`;
    } else if (detail.is_merge === true && kind === "commit") {
      detailText = "Merge commit";
    }
  }

  const commentCount = nonNegativeInt(
    detail.comments_count ??
      rec.comment_count ??
      (rowType === "update" ? countsObj.comments : null),
  );
  /** @type {string | null} */
  let conversationHref = null;
  if (
    commentCount > 0 &&
    resolvedRelHref &&
    (subject?.type === "pull-request" || subject?.type === "issue")
  ) {
    const baseHref = resolvedRelHref.split("#")[0];
    if (baseHref.startsWith("/pull/") || baseHref.startsWith("/issue/")) {
      conversationHref = `${baseHref}#conversation`;
    }
  }

  const provenance = describeProvenance(detail.parent_event ?? rec.subsumed_by, fmt);

  const rawAssociated = Array.isArray(rec.associated)
    ? /** @type {MetabrowserObjectRecord[]} */ (
        rec.associated.filter((item) => Boolean(item && typeof item === "object"))
      )
    : [];
  const associatedCount = Math.max(rawAssociated.length, nonNegativeInt(rec.associated_count));
  const associatedTruncated =
    rec.associated_truncated === true || associatedCount > rawAssociated.length;

  const members = Array.isArray(rec.members) ? rec.members : [];
  const updatedAt = typeof rec.updated_at === "string" ? rec.updated_at : null;

  return Object.freeze({
    type: rowType,
    id: typeof rec.id === "string" ? rec.id : "",
    kind,
    tier,
    icon: kindMeta.icon,
    verb,
    verbLabel,
    verbTone,
    badge: verbLabel,
    tone: verbTone,
    entityRef,
    title: cleanTitle,
    hideTitleBesideRef,
    pill,
    stackBadge,
    refPill,
    refPlacement,
    baseRef,
    commitSha,
    pullContextRef,
    commentCount,
    conversationHref,
    provenance,
    detailText,
    actorName,
    actorLogin,
    avatarUrl,
    updatedAt,
    updatedEpoch: parseUtcEpochSeconds(updatedAt),
    href,
    external,
    expandable:
      (rowType === "event" && associatedCount > 0) || (rowType === "update" && members.length > 0),
    associatedCount,
    associated: Object.freeze(rawAssociated),
    associatedTruncated,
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
 * Pure end-of-window completion descriptor for the Activity feed footer.
 *
 * @param {ActivityWindow} win
 * @returns {ActivityEndOfWindow}
 */
export function describeEndOfWindow(win) {
  const isAll = win === "all";
  const nextWindow = ACTIVITY_NEXT_WINDOW[win] ?? null;
  const winLabel = PULSE_WINDOWS.find((w) => w.id === win)?.label ?? win;
  const nextWindowLabel = nextWindow
    ? (PULSE_WINDOWS.find((w) => w.id === nextWindow)?.label ?? nextWindow)
    : null;
  return Object.freeze({
    isAll,
    label: isAll ? "End of repository history" : `End of ${winLabel} window`,
    nextWindow,
    nextWindowLabel,
    showAllAction: !isAll && nextWindow !== "all",
  });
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
 *   staleUpdateAvailable?: boolean,
 *   actorNameHint?: string | null,
 *   nowMs?: number,
 * }} [options]
 * @returns {ActivityViewDescription}
 */
export function describeActivityView(updatesSnapshot, ghActivitySnapshot, uiState, options = {}) {
  const isGithub = options.isGithub === true;
  const pinStale = options.pinStale === true;
  const rawMode = uiState.rawMode === true;
  const grouped = effectiveActivityGrouped(uiState.kindGroup, rawMode);
  const showRawToggle = uiState.kindGroup === "all";
  const endOfWindow = describeEndOfWindow(uiState.window);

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

  const anchoredNow =
    typeof updates?.anchored_now === "number" &&
    Number.isFinite(updates.anchored_now) &&
    updates.anchored_now >= 0
      ? Math.trunc(updates.anchored_now)
      : null;
  const staleUpdateAvailable =
    options.staleUpdateAvailable === true || updates?.stale_update_available === true;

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
    sourceHorizon: null,
    endOfWindow,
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
      rawMode,
      grouped,
      showRawToggle,
      actorFilter: uiState.actorFilter,
      actorLabel,
      anchoredNow,
      staleUpdateAvailable: false,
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
      rawMode,
      grouped,
      showRawToggle,
      actorFilter: uiState.actorFilter,
      actorLabel,
      anchoredNow,
      staleUpdateAvailable: false,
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
      rawMode,
      grouped,
      showRawToggle,
      actorFilter: uiState.actorFilter,
      actorLabel,
      anchoredNow,
      staleUpdateAvailable: false,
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
      rawMode,
      grouped,
      showRawToggle,
      actorFilter: uiState.actorFilter,
      actorLabel,
      anchoredNow,
      staleUpdateAvailable: false,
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
  const rawCountsByKind =
    updates.raw_counts_by_kind &&
    typeof updates.raw_counts_by_kind === "object" &&
    Object.keys(/** @type {Record<string, unknown>} */ (updates.raw_counts_by_kind)).length > 0
      ? /** @type {Record<string, unknown>} */ (updates.raw_counts_by_kind)
      : countsByKind;

  /** @param {Record<string, unknown>} table @returns {number} */
  const sumTable = (table) => {
    let total = 0;
    for (const val of Object.values(table)) {
      total += nonNegativeInt(val);
    }
    return total;
  };

  const activeAllTable = rawMode ? rawCountsByKind : countsByKind;
  const allKindsCount = sumTable(activeAllTable);

  /** @type {ActivityKindChip[]} */
  const kindChips = [];
  for (const group of ACTIVITY_KIND_GROUPS) {
    // Honest chip counts (D8, D9): auto-ungrouping lower-level chips (`Commits`,
    // `Branches and Tags`) and `Raw` mode sum from `raw_counts_by_kind` so clicking a
    // chip whose badge says N always displays N matching rows.
    const countTable = rawMode || group.autoUngroup ? rawCountsByKind : countsByKind;
    let count = 0;
    if (group.id === "all") {
      count = allKindsCount;
    } else {
      for (const k of group.kinds) {
        count += nonNegativeInt(countTable[k]);
      }
    }
    if (group.conditionalOnCount && count === 0 && uiState.kindGroup !== group.id) {
      continue;
    }
    if (!group.githubOnly || isGithub || count > 0 || uiState.kindGroup === group.id) {
      kindChips.push(
        Object.freeze({
          id: group.id,
          label: group.label,
          kinds: group.kinds,
          count,
          active: uiState.kindGroup === group.id,
          autoUngroup: group.autoUngroup,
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

  // Inline source-horizon divider where GitHub `/events` and `/activity` stop while commits,
  // PRs, issues, and releases continue deeper into history.
  const sourceHorizonsMap =
    updates.source_horizons && typeof updates.source_horizons === "object"
      ? /** @type {Record<string, unknown>} */ (updates.source_horizons)
      : null;
  const ghCoverageItem = coverage.find(
    (s) => s.id === "github-activity" && (s.state === "ready" || s.state === "stale"),
  );
  const ghHorizonIso =
    typeof sourceHorizonsMap?.["github-activity"] === "string" &&
    sourceHorizonsMap["github-activity"]
      ? sourceHorizonsMap["github-activity"]
      : (ghCoverageItem?.coversSince ?? null);
  const ghHorizonEpoch = parseUtcEpochSeconds(ghHorizonIso);
  /** @type {ActivitySourceHorizon | null} */
  let sourceHorizon = null;
  if (isGithub && !ghSignedOut && ghHorizonIso && ghHorizonEpoch !== null && feedRows.length > 0) {
    for (const row of feedRows) {
      const ep = parseUtcEpochSeconds(row.updated_at);
      if (ep !== null && ep < ghHorizonEpoch) {
        sourceHorizon = Object.freeze({
          beforeRowKey: `${row.type}\0${row.id}`,
          coversSince: ghHorizonIso,
          coversSinceLabel: formatUtcDay(ghHorizonEpoch),
          label: ACTIVITY_SOURCE_HORIZON_LABEL,
        });
        break;
      }
    }
  }

  const nextAfter =
    typeof updates.next_after === "string" && updates.next_after.length > 0
      ? updates.next_after
      : null;
  const hasMore = nextAfter !== null;

  const hasFilters = Boolean(uiState.kindGroup !== "all" || uiState.actorFilter);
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
    rawMode,
    grouped,
    showRawToggle,
    actorFilter: uiState.actorFilter,
    actorLabel,
    anchoredNow,
    staleUpdateAvailable,
    truncated,
    freshness,
    githubNotice,
    githubHealth,
    feed: Object.freeze({
      kindChips: Object.freeze(kindChips),
      coverage: Object.freeze(coverage),
      coverageSummary,
      sourceHorizon,
      endOfWindow,
      rows: feedRows,
      hasMore,
      nextAfter,
      loading: options.updatesLoading === true && !updates,
      error: feedError,
      emptyText,
    }),
  });
}
