// Shared on-demand identity normalization, single-source event verb descriptors, and digest
// row primitives for Repository Pulse surfaces (`Overview`, `Pulse`, `Activity`, and
// `Contributors`).
//
// Owns:
// - Single-source event taxonomy and verb/badge/tone/tier descriptors (`CANONICAL_EVENT_VERBS`,
//   `describeEventVerb`), mirroring `src/metabrowser/updates/verbs.py` 1-to-1 and re-exported by
//   `activity-model.js` so Overview and Activity share one verb table with zero extra module
//   fetches on plain folders or subfolders.
// - Pure GitHub identity normalization (`parseGitHubIdentityLookup`, `normalizeActorWithLookup`,
//   `deduplicateContributorTotals`) honoring backend alias precedence (`attributions_by_git_id`
//   > `attributions_by_oid` > explicit login > local Git fallback) with zero raw email leakage.
// - Shared avatar-preserving actor identity patching (`patchPreservedActorIdentity`), heading
//   tallies (`headingTallyHtml`), exact-timestamp age tooltips (`exactTimestampTip`), and
//   static `.git-ref` chips (`createStaticRefChip`).
// - Shared Top Contributors digest list (`paintTopContributorsList`), Recent Activity digest
//   list (`paintRecentActivityList`), expanded clumped activity member list
//   (`buildActivityMemberList`), and compact digest link rows (`renderDigestLinkRow`).
//
// Strictly on-demand inside `builtin_plugins/folder/` (zero startup script bytes).

const FULL_OID_RE = /^[0-9a-f]{40}(?:[0-9a-f]{24})?$/i;

/**
 * @typedef {"neutral" | "success" | "warning" | "danger" | "info" | "merged"} EventVerbTone
 * @typedef {1 | 2 | 3} EventVerbTier
 *
 * @typedef {Readonly<{
 *   icon: string,
 *   verb: string,
 *   badge: string,
 *   tone: EventVerbTone,
 *   tier: EventVerbTier,
 * }>} EventVerbDescriptor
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
    tone: "success",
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
    tone: "success",
    tier: 1,
  }),
  "ready-for-review": Object.freeze({
    icon: "pull",
    verb: "marked ready for review",
    badge: "Ready",
    tone: "success",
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
    icon: "fileCheck",
    verb: "approved",
    badge: "Approved",
    tone: "success",
    tier: 1,
  }),
  "changes-requested": Object.freeze({
    icon: "fileDiff",
    verb: "requested changes on",
    badge: "Changes requested",
    tone: "danger",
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
    tone: "success",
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
    icon: "gitCommitVertical",
    verb: "committed",
    badge: "Committed",
    tone: "neutral",
    tier: 2,
  }),
  push: Object.freeze({
    icon: "gitCommitVertical",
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
        tone: "success",
        tier: 1,
      });
    }
    if (info.draft === true) {
      return Object.freeze({
        icon: "gitPullRequestDraft",
        verb: "opened draft",
        badge: "Draft",
        tone: "neutral",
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
        tone: "success",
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
        icon: "gitCommitVertical",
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
 * @typedef {Readonly<{
 *   login: string,
 *   name: string | null,
 *   avatarUrl: string | null,
 *   isBot: boolean,
 * }>} NormalizedGitHubProfile
 *
 * @typedef {Readonly<{
 *   attributionsByGitId: ReadonlyMap<string, string>,
 *   attributionsByOid: ReadonlyMap<string, string | null>,
 *   profilesByLower: ReadonlyMap<string, NormalizedGitHubProfile>,
 * }>} GitHubIdentityLookup
 *
 * @typedef {Readonly<{
 *   id: string | null,
 *   name: string | null,
 *   login: string | null,
 *   avatarUrl: string | null,
 *   isBot: boolean,
 * }>} NormalizedActor
 *
 * @typedef {Readonly<{
 *   name: string,
 *   label: string,
 *   kind: "local" | "remote" | "tag",
 *   ref?: string,
 * }>} DigestRefPill
 *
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
 * }>} TopContributorDigestItem
 *
 * @typedef {Readonly<{
 *   id: string,
 *   kind: "commit" | "pull" | "branch" | "release" | "issue" | "stack",
 *   eventKind?: string,
 *   tier?: EventVerbTier,
 *   icon: string,
 *   verb?: string,
 *   verbLabel?: string,
 *   verbTone?: EventVerbTone,
 *   entityRef?: string | null,
 *   title: string,
 *   subtitle: string | null,
 *   refPill: DigestRefPill | null,
 *   refPlacement?: "lead" | "trail" | null,
 *   commitSha: string | null,
 *   commentCount?: number,
 *   conversationHref?: string | null,
 *   associatedCount?: number,
 *   actorName: string | null,
 *   actorLogin: string | null,
 *   avatarUrl: string | null,
 *   href: string | null,
 *   external: boolean,
 *   updatedAt: string | null,
 *   updatedEpoch: number | null,
 * }>} RecentActivityDigestItem
 *
 * @typedef {{
 *   itemEl: HTMLLIElement,
 *   row: HTMLAnchorElement,
 *   avatarUrl: string | null,
 *   actorWrap: HTMLSpanElement,
 *   identityEl: HTMLElement | null,
 *   loginEl: HTMLSpanElement,
 *   countEl: HTMLSpanElement,
 *   barFill: HTMLSpanElement,
 *   ageEl: HTMLSpanElement,
 * }} TopContributorDomEntry
 *
 * @typedef {{
 *   itemEl: HTMLLIElement,
 *   row: HTMLElement,
 *   href: string | null,
 *   external: boolean,
 *   conversationHref: string | null,
 *   iconEl: HTMLSpanElement,
 *   lastIcon: string,
 *   badgeEl: HTMLSpanElement,
 *   entityRefEl: HTMLSpanElement,
 *   leadRefSlot: HTMLSpanElement,
 *   shaEl: HTMLElement,
 *   titleEl: HTMLSpanElement,
 *   trailRefSlot: HTMLSpanElement,
 *   commentTallyEl: HTMLSpanElement,
 *   commentNumEl: HTMLSpanElement,
 *   actorSlot: HTMLSpanElement,
 *   actorState: PreservedActorState,
 *   ageWrap: HTMLSpanElement,
 *   lastSig: string,
 * }} RecentActivityDomEntry
 *
 * @typedef {{
 *   avatarUrl: string | null,
 *   placeholder: boolean,
 *   iconOnly: boolean,
 *   identityEl: HTMLElement | null,
 *   loginEl: HTMLSpanElement | null,
 * }} PreservedActorState
 */

/** @param {string} value @returns {string} */
function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

/** @param {unknown} raw @returns {string | null} */
function safeHttpsUrl(raw) {
  if (typeof raw !== "string") {
    return null;
  }
  const trimmed = raw.trim();
  if (!trimmed || /\p{Cc}/u.test(trimmed)) {
    return null;
  }
  try {
    const parsed = new URL(trimmed);
    return parsed.protocol === "https:" ? parsed.href : null;
  } catch {
    return null;
  }
}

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
    return parsed.protocol === "http:" || parsed.protocol === "https:" ? parsed.href : null;
  } catch {
    return null;
  }
}

/** @param {unknown} raw @returns {string | null} */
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

/** @param {unknown} raw @returns {number | null} */
function parseUtcEpochSeconds(raw) {
  if (typeof raw !== "string" || !raw.trim()) {
    return null;
  }
  const ms = Date.parse(raw);
  return Number.isFinite(ms) ? Math.floor(ms / 1000) : null;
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
 * Format an exact local-time tooltip string for an age label when `mb.formatTimestamp` is present.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {number | null | undefined} epochSeconds
 * @returns {string | undefined}
 */
export function exactTimestampTip(mb, epochSeconds) {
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
 * Format a heading with the design system's exact `.heading-tally` sequence
 * (`docs/design-system.md`, "Heading Tallies").
 *
 * @param {string} label
 * @param {string | null} figure
 * @param {string} [suffix]
 * @returns {string}
 */
export function headingTallyHtml(label, figure, suffix = "") {
  const safeLabel = escapeHtml(label);
  if (!figure) {
    return `<span>${safeLabel}</span>`;
  }
  const safeFigure = escapeHtml(figure);
  const safeSuffix = suffix ? escapeHtml(suffix) : "";
  if (safeSuffix) {
    return (
      `<span>${safeLabel}</span>` +
      `<span class="heading-tally"> <span class="heading-tally-dot" aria-hidden="true">·</span> <span class="heading-tally-figure">${safeFigure}</span> ${safeSuffix}</span>`
    );
  }
  return (
    `<span>${safeLabel}</span>` +
    `<span class="heading-tally"> <span class="heading-tally-dot" aria-hidden="true">·</span> <span class="heading-tally-figure">${safeFigure}</span></span>`
  );
}

/**
 * Build a static `.git-ref` chip via `mb.refChip(..., { menu: false })` for clickable rows and
 * digest links, falling back cleanly if a stripped browserless test mock omits `mb.refChip`.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {Document} doc
 * @param {DigestRefPill} pill
 * @returns {HTMLElement}
 */
export function createStaticRefChip(mb, doc, pill) {
  if (typeof mb.refChip === "function") {
    return mb.refChip(pill.ref ?? pill.name, { label: pill.label, kind: pill.kind, menu: false });
  }
  const span = doc.createElement("span");
  span.className = `git-ref git-ref-${pill.kind}`;
  const label = doc.createElement("span");
  label.className = "git-ref-label";
  label.textContent = pill.label;
  span.append(label);
  return span;
}

/** @type {GitHubIdentityLookup} */
const EMPTY_GITHUB_LOOKUP = Object.freeze({
  attributionsByGitId: new Map(),
  attributionsByOid: new Map(),
  profilesByLower: new Map(),
});

/**
 * Parse a cached `/api/plugin/github/contributors` snapshot into fast, read-only lookup maps.
 *
 * @param {unknown} ghSnapshot
 * @returns {GitHubIdentityLookup}
 */
export function parseGitHubIdentityLookup(ghSnapshot) {
  if (!ghSnapshot || typeof ghSnapshot !== "object") {
    return EMPTY_GITHUB_LOOKUP;
  }
  const env = /** @type {Record<string, unknown>} */ (ghSnapshot);
  /** @type {Map<string, string>} */
  const attributionsByGitId = new Map();
  /** @type {Map<string, string | null>} */
  const attributionsByOid = new Map();
  /** @type {Map<string, NormalizedGitHubProfile>} */
  const profilesByLower = new Map();

  if (env.attributions_by_git_id && typeof env.attributions_by_git_id === "object") {
    for (const [gitId, login] of Object.entries(
      /** @type {Record<string, unknown>} */ (env.attributions_by_git_id),
    )) {
      const cleanId = gitId.trim();
      if (cleanId && typeof login === "string" && login.trim()) {
        attributionsByGitId.set(cleanId, login.trim());
      }
    }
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
      profilesByLower.set(
        login.toLowerCase(),
        Object.freeze({
          login,
          name: typeof p.name === "string" && p.name.trim() ? p.name.trim() : null,
          avatarUrl: safeHttpsUrl(p.avatar_url),
          isBot: p.is_bot === true || login.toLowerCase().endsWith("[bot]"),
        }),
      );
    }
  }

  return Object.freeze({ attributionsByGitId, attributionsByOid, profilesByLower });
}

/**
 * Normalize an actor payload (`{ name, login, avatar_url, contributor_id, is_bot }`) against
 * a cached GitHub identity lookup (honoring backend alias precedence: `attributions_by_git_id`
 * > `attributions_by_oid` > actor's explicit `login` > local Git fallback).
 *
 * @param {unknown} rawActor
 * @param {GitHubIdentityLookup | null | undefined} lookup
 * @param {{commitOid?: string | null, gitId?: string | null}} [options]
 * @returns {NormalizedActor}
 */
export function normalizeActorWithLookup(rawActor, lookup, options = {}) {
  const actor =
    rawActor && typeof rawActor === "object"
      ? /** @type {Record<string, unknown>} */ (rawActor)
      : null;

  const rawName = typeof actor?.name === "string" && actor.name.trim() ? actor.name.trim() : null;
  const rawLogin =
    typeof actor?.login === "string" && actor.login.trim() ? actor.login.trim() : null;
  const rawAvatar = safeHttpsUrl(actor?.avatar_url);
  const rawContributorId =
    typeof actor?.contributor_id === "string" && actor.contributor_id.trim()
      ? actor.contributor_id.trim()
      : typeof options.gitId === "string" && options.gitId.trim()
        ? options.gitId.trim()
        : null;
  const rawOid =
    typeof options.commitOid === "string" ? options.commitOid.trim().toLowerCase() : "";
  const commitOid = FULL_OID_RE.test(rawOid) ? rawOid : null;

  const ghFromContributorId = rawContributorId?.toLowerCase().startsWith("gh:")
    ? rawContributorId.slice(3).trim() || null
    : null;
  const gitId = rawContributorId?.startsWith("git:") ? rawContributorId : null;

  const attributedLogin =
    (gitId ? lookup?.attributionsByGitId.get(gitId) : undefined) ??
    (commitOid ? lookup?.attributionsByOid.get(commitOid) : undefined) ??
    rawLogin ??
    ghFromContributorId ??
    null;

  const profile = attributedLogin
    ? (lookup?.profilesByLower.get(attributedLogin.toLowerCase()) ?? null)
    : null;
  const canonicalLogin = profile?.login ?? attributedLogin;
  const canonicalName = profile?.name || rawName || canonicalLogin;
  const canonicalAvatar = profile?.avatarUrl ?? rawAvatar;
  const isBot =
    actor?.is_bot === true ||
    profile?.isBot === true ||
    Boolean(canonicalLogin?.toLowerCase().endsWith("[bot]"));
  const canonicalId = canonicalLogin ? `gh:${canonicalLogin}` : rawContributorId;

  return Object.freeze({
    id: canonicalId,
    name: canonicalName,
    login: canonicalLogin,
    avatarUrl: canonicalAvatar,
    isBot,
  });
}

/**
 * Deduplicate raw local-Git contributor totals (`contributors_window`, `contributors_total`)
 * using canonical GitHub identities resolved from `pulse.top_contributors` and optional
 * additional loaded contributor rows (`git-contributors`), so a person committing under two
 * local emails (or an aliased email + GitHub login) is counted once rather than twice.
 *
 * Only contributors actually present in the repository's local Git rows are deduplicated, so
 * unrelated global `config.yml` `contributor_aliases` entries never skew another repo's tally.
 *
 * @param {{active: number, total: number}} rawTotals
 * @param {readonly unknown[] | null | undefined} windowRows
 * @param {unknown} ghSnapshot
 * @param {readonly unknown[] | null | undefined} [extraAllRows]
 * @returns {Readonly<{active: number, total: number, mergedWindowDuplicates: number, mergedTotalDuplicates: number}>}
 */
export function deduplicateContributorTotals(
  rawTotals,
  windowRows,
  ghSnapshot,
  extraAllRows = null,
) {
  const rawActive = Math.max(0, Math.trunc(Number(rawTotals.active) || 0));
  const rawTotal = Math.max(0, Math.trunc(Number(rawTotals.total) || 0));
  const lookup = parseGitHubIdentityLookup(ghSnapshot);
  const hasMappings = lookup.attributionsByGitId.size > 0 || lookup.attributionsByOid.size > 0;

  if (!hasMappings) {
    return Object.freeze({
      active: rawActive,
      total: rawTotal,
      mergedWindowDuplicates: 0,
      mergedTotalDuplicates: 0,
    });
  }

  /**
   * Count how many local contributor identities in *rows* collapse onto an already-seen
   * canonical identity (`gh:<lower-login>` or `git:<hash>`).
   *
   * @param {readonly unknown[]} rows
   * @returns {{duplicates: number, canonicalCount: number}}
   */
  const countDuplicates = (rows) => {
    /** @type {Set<string>} */
    const seenRaw = new Set();
    /** @type {Set<string>} */
    const seenCanonical = new Set();
    for (let i = 0; i < rows.length; i += 1) {
      const raw = rows[i];
      if (!raw || typeof raw !== "object") {
        continue;
      }
      const rec = /** @type {Record<string, unknown>} */ (raw);
      const rawId = typeof rec.id === "string" && rec.id.trim() ? rec.id.trim() : `row-${i}`;
      if (seenRaw.has(rawId)) {
        continue;
      }
      seenRaw.add(rawId);
      const sampleOid = typeof rec.sample_commit_oid === "string" ? rec.sample_commit_oid : null;
      const actor = normalizeActorWithLookup(rec.actor, lookup, {
        gitId: rawId,
        commitOid: sampleOid,
      });
      const key = actor.login
        ? `gh:${actor.login.toLowerCase()}`
        : (actor.id ?? rawId).toLowerCase();
      seenCanonical.add(key);
    }
    return {
      duplicates: Math.max(0, seenRaw.size - seenCanonical.size),
      canonicalCount: seenCanonical.size,
    };
  };

  const winList = Array.isArray(windowRows) ? windowRows : [];
  const winStats = countDuplicates(winList);
  const allList =
    Array.isArray(extraAllRows) && extraAllRows.length > 0
      ? [...winList, ...extraAllRows]
      : winList;
  const allStats = countDuplicates(allList);

  const mergedWindowDuplicates = winStats.duplicates;
  const mergedTotalDuplicates = Math.max(winStats.duplicates, allStats.duplicates);

  const total =
    rawTotal === 0
      ? 0
      : Math.max(allStats.canonicalCount, rawTotal - mergedTotalDuplicates, rawTotal > 0 ? 1 : 0);
  const active =
    rawActive === 0
      ? 0
      : Math.min(
          total > 0 ? total : rawActive,
          Math.max(winStats.canonicalCount, rawActive - mergedWindowDuplicates, 1),
        );

  return Object.freeze({
    active,
    total,
    mergedWindowDuplicates,
    mergedTotalDuplicates,
  });
}

/**
 * Create a mutable state holder for `patchPreservedActorIdentity`.
 *
 * @returns {PreservedActorState}
 */
export function createPreservedActorState() {
  return {
    avatarUrl: null,
    placeholder: true,
    iconOnly: false,
    identityEl: null,
    loginEl: null,
  };
}

/**
 * Mount or update a normalized `mb.actorIdentity` inside *slot* while preserving the exact
 * avatar `<img>` DOM node whenever `avatarUrl`, `placeholder`, and `iconOnly` are unchanged
 * (`docs/design-system.md`, "A Repaint Keeps Its Images").
 *
 * Optionally appends a muted `@login` handle when `showLogin` is true (and `iconOnly` is
 * false) and `login` differs case-insensitively from `name`. When `iconOnly` is true, no
 * visible `.actor-name` or `@login` is rendered; `mb.actorIdentity` carries `role="img"`
 * and `aria-label`, and `data-tip-text` reveals the author name on hover.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {Document} doc
 * @param {HTMLElement} slot
 * @param {PreservedActorState} state
 * @param {{name: string | null, login?: string | null, avatarUrl?: string | null}} actor
 * @param {{
 *   className?: string,
 *   loginClassName?: string,
 *   showLogin?: boolean,
 *   placeholder?: boolean,
 *   avatarSize?: number,
 *   loading?: "eager" | "lazy",
 *   iconOnly?: boolean,
 * }} [options]
 * @returns {boolean} True when an actor was rendered; false when *slot* was cleared.
 */
export function patchPreservedActorIdentity(mb, doc, slot, state, actor, options = {}) {
  const name = actor.name?.trim() || actor.login?.trim() || null;
  if (!name) {
    state.identityEl = null;
    state.loginEl = null;
    state.avatarUrl = null;
    state.iconOnly = false;
    slot.replaceChildren();
    return false;
  }

  const avatarUrl = actor.avatarUrl ?? null;
  const placeholder = options.placeholder !== false;
  const iconOnly = options.iconOnly === true;
  const showLogin = !iconOnly && options.showLogin === true;

  if (
    !state.identityEl ||
    state.avatarUrl !== avatarUrl ||
    state.placeholder !== placeholder ||
    state.iconOnly !== iconOnly
  ) {
    const identity = mb.actorIdentity(name, {
      avatar: avatarUrl,
      className: options.className,
      placeholder,
      avatarSize: options.avatarSize,
      loading: options.loading ?? "eager",
      iconOnly,
    });
    state.identityEl = identity;
    state.avatarUrl = avatarUrl;
    state.placeholder = placeholder;
    state.iconOnly = iconOnly;
    if (showLogin) {
      const loginEl = doc.createElement("span");
      loginEl.className = options.loginClassName ?? "pulse-digest-actor-login";
      loginEl.hidden = true;
      state.loginEl = loginEl;
      slot.replaceChildren(identity, loginEl);
    } else {
      state.loginEl = null;
      slot.replaceChildren(identity);
    }
  } else if (iconOnly) {
    state.identityEl.setAttribute("role", "img");
    state.identityEl.setAttribute("aria-label", name);
    state.identityEl.removeAttribute("aria-hidden");
  } else {
    const nameNode = state.identityEl.querySelector(".actor-name");
    if (nameNode && nameNode.textContent !== name) {
      nameNode.textContent = name;
    }
  }

  if (iconOnly && state.identityEl) {
    const login = actor.login?.trim() || null;
    const tip = login && login.toLowerCase() !== name.toLowerCase() ? `${name} (@${login})` : name;
    state.identityEl.setAttribute("data-tip-text", tip);
  } else if (state.identityEl) {
    state.identityEl.removeAttribute("data-tip-text");
  }

  if (showLogin && state.loginEl) {
    const login = actor.login?.trim() || null;
    if (login && login.toLowerCase() !== name.toLowerCase()) {
      state.loginEl.textContent = `@${login}`;
      state.loginEl.hidden = false;
    } else {
      state.loginEl.textContent = "";
      state.loginEl.hidden = true;
    }
  }

  return true;
}

/**
 * Paint a normalized Top Contributors digest list into *listEl*, preserving avatar `<img>`
 * DOM nodes in *cache* across async repaints. Used by Overview.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {Document} doc
 * @param {HTMLElement} listEl
 * @param {readonly TopContributorDigestItem[]} rows
 * @param {Map<string, TopContributorDomEntry>} cache
 * @param {{onSelect?: (id: string) => void}} [options]
 */
export function paintTopContributorsList(mb, doc, listEl, rows, cache, options = {}) {
  listEl.classList.add("pulse-digest-contributors-list");
  /** @type {Set<string>} */
  const activeIds = new Set();
  /** @type {HTMLLIElement[]} */
  const orderedRows = [];

  for (const item of rows) {
    activeIds.add(item.id);
    let cached = cache.get(item.id);
    if (!cached || cached.avatarUrl !== item.avatarUrl) {
      cached?.itemEl.remove();
      const itemEl = doc.createElement("li");
      itemEl.className = "pulse-digest-item repo-pulse-contributor-item";

      const row = doc.createElement("a");
      row.className = "pulse-digest-contributor-row repo-pulse-contributor-row";
      row.setAttribute("data-contributor-id", item.id);
      row.setAttribute("href", item.href);
      row.addEventListener("click", (event) => {
        const mouse = /** @type {MouseEvent} */ (event);
        if (!isPlainPrimaryClick(mouse)) {
          return;
        }
        const currentId = row.getAttribute("data-contributor-id") || item.id;
        if (options.onSelect) {
          mouse.preventDefault();
          options.onSelect(currentId);
        } else if (typeof mb.navigation?.open === "function") {
          mouse.preventDefault();
          void mb.navigation.open(
            { path: "", fragment: `contributor=${encodeURIComponent(currentId)}` },
            { viewId: "contributors" },
          );
        }
      });

      const actorWrap = doc.createElement("span");
      actorWrap.className = "pulse-digest-contributor-actor repo-pulse-contributor-actor";
      const identity = mb.actorIdentity(item.name, {
        avatar: item.avatarUrl,
        className: "pulse-digest-actor repo-pulse-actor",
        loading: "eager",
      });
      const loginEl = doc.createElement("span");
      loginEl.className = "pulse-digest-actor-login repo-pulse-contributor-login";
      loginEl.hidden = true;
      actorWrap.append(identity, loginEl);

      const barTrack = doc.createElement("span");
      barTrack.className = "pulse-digest-share-track repo-pulse-share-track";
      barTrack.setAttribute("aria-hidden", "true");
      const barFill = doc.createElement("span");
      barFill.className = "pulse-digest-share-fill repo-pulse-share-fill";
      barTrack.append(barFill);

      const countEl = doc.createElement("span");
      countEl.className = "pulse-digest-contributor-commits repo-pulse-contributor-commits";

      const ageEl = doc.createElement("span");
      ageEl.className = "pulse-digest-age repo-pulse-contributor-age";

      row.append(actorWrap, barTrack, countEl, ageEl);
      itemEl.append(row);
      cached = {
        itemEl,
        row,
        avatarUrl: item.avatarUrl,
        actorWrap,
        identityEl: identity,
        loginEl,
        countEl,
        barFill,
        ageEl,
      };
      cache.set(item.id, cached);
    }

    // Patch mutable fields in place without recreating the actor `<img>` node.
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

  for (const [id, entry] of [...cache.entries()]) {
    if (!activeIds.has(id)) {
      entry.itemEl.remove();
      cache.delete(id);
    }
  }

  for (let i = 0; i < orderedRows.length; i += 1) {
    const want = orderedRows[i];
    const current = listEl.children[i] ?? null;
    if (current !== want) {
      listEl.insertBefore(want, current);
    }
  }
  while (listEl.children.length > orderedRows.length) {
    listEl.lastElementChild?.remove();
  }
}

/**
 * Paint a normalized Recent Activity digest list into *listEl*, preserving actor avatar
 * `<img>` DOM nodes in *cache* across repaints and rendering semantic icons, `.git-ref` /
 * `.git-commit-sha` pills, icon-only `mb.actorIdentity` (`iconOnly: true` with accessible
 * author label and hover tooltip), and right-aligned `mb.ageLabel` with exact timestamp
 * tooltips. Used by Overview.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {Document} doc
 * @param {HTMLElement} listEl
 * @param {readonly RecentActivityDigestItem[]} rows
 * @param {Map<string, RecentActivityDomEntry>} cache
 */
export function paintRecentActivityList(mb, doc, listEl, rows, cache) {
  /** @type {Set<string>} */
  const activeIds = new Set();
  /** @type {HTMLLIElement[]} */
  const orderedRows = [];

  for (const item of rows) {
    activeIds.add(item.id);
    let cached = cache.get(item.id);
    const needsLink = Boolean(item.href);
    const isLink = cached?.row.tagName === "A";

    if (!cached || isLink !== needsLink || cached.external !== item.external) {
      cached?.itemEl.remove();
      const itemEl = doc.createElement("li");
      itemEl.className = "pulse-digest-item repo-pulse-activity-item";

      const row = doc.createElement(needsLink ? "a" : "span");
      row.className = "pulse-digest-activity-row repo-pulse-activity-row";
      if (needsLink && item.href) {
        row.setAttribute("href", item.href);
        if (item.external) {
          row.setAttribute("target", "_blank");
          row.setAttribute("rel", "noopener noreferrer");
        } else {
          row.addEventListener("click", (event) => {
            const mouse = /** @type {MouseEvent} */ (event);
            if (!isPlainPrimaryClick(mouse)) {
              return;
            }
            const currentHref = row.getAttribute("href");
            if (currentHref?.startsWith("/view/#pulse")) {
              if (typeof mb.navigation?.open === "function") {
                mouse.preventDefault();
                const hashIdx = currentHref.indexOf("#");
                const fragment = hashIdx >= 0 ? currentHref.slice(hashIdx + 1) : "pulse";
                void mb.navigation.open({ path: "", fragment }, { viewId: "pulse" });
              }
              return;
            }
            if (currentHref?.startsWith("/view/#activity")) {
              if (typeof mb.navigation?.open === "function") {
                mouse.preventDefault();
                const hashIdx = currentHref.indexOf("#");
                const fragment = hashIdx >= 0 ? currentHref.slice(hashIdx + 1) : "activity";
                void mb.navigation.open({ path: "", fragment }, { viewId: "activity" });
              }
              return;
            }
            if (currentHref && typeof mb.navigation?.openRoute === "function") {
              if (mb.navigation.openRoute(currentHref)) {
                mouse.preventDefault();
              }
            }
          });
        }
      }

      const iconEl = doc.createElement("span");
      iconEl.className = "repo-pulse-inline-icon repo-pulse-activity-icon";
      iconEl.setAttribute("aria-hidden", "true");

      const badgeEl =
        typeof mb.statusBadge === "function"
          ? mb.statusBadge("", {
              className: "pulse-digest-verb-badge",
              compact: true,
              doc,
            })
          : (() => {
              const el = doc.createElement("span");
              el.className = "file-header-badge file-header-badge-compact pulse-digest-verb-badge";
              return el;
            })();
      badgeEl.hidden = true;

      const entityRefEl = doc.createElement("span");
      entityRefEl.className = "pulse-digest-entity-ref";
      entityRefEl.hidden = true;

      const leadRefSlot = doc.createElement("span");
      leadRefSlot.className = "pulse-digest-ref-slot pulse-digest-lead-ref";
      leadRefSlot.hidden = true;

      const shaEl = doc.createElement("code");
      shaEl.className = "git-commit-sha repo-pulse-activity-sha";
      shaEl.hidden = true;

      const titleEl = doc.createElement("span");
      titleEl.className = "repo-pulse-activity-title";

      const trailRefSlot = doc.createElement("span");
      trailRefSlot.className = "pulse-digest-ref-slot pulse-digest-trail-ref";
      trailRefSlot.hidden = true;

      const commentTallyEl = doc.createElement("span");
      commentTallyEl.className = "github-comment-count pulse-digest-comment-tally";
      commentTallyEl.hidden = true;
      const commentIconEl = doc.createElement("span");
      commentIconEl.className = "github-inline-meta-icon pulse-digest-comment-tally-icon";
      commentIconEl.setAttribute("aria-hidden", "true");
      commentIconEl.innerHTML = mb.pulseGlyph("messageSquare");
      const commentNumEl = doc.createElement("span");
      commentNumEl.className = "github-comment-count-num pulse-digest-comment-tally-num";
      commentTallyEl.append(commentIconEl, commentNumEl);

      const actorSlot = doc.createElement("span");
      actorSlot.className = "pulse-digest-activity-actor repo-pulse-activity-actor";
      actorSlot.hidden = true;

      const ageWrap = doc.createElement("span");
      ageWrap.className = "pulse-digest-age repo-pulse-activity-age";
      ageWrap.hidden = true;

      row.append(
        iconEl,
        badgeEl,
        leadRefSlot,
        shaEl,
        titleEl,
        trailRefSlot,
        actorSlot,
        ageWrap,
        commentTallyEl,
        entityRefEl,
      );
      itemEl.append(row);
      const entry = {
        itemEl,
        row,
        href: item.href,
        external: item.external,
        conversationHref: item.conversationHref ?? null,
        iconEl,
        lastIcon: "",
        badgeEl,
        entityRefEl,
        leadRefSlot,
        shaEl,
        titleEl,
        trailRefSlot,
        commentTallyEl,
        commentNumEl,
        actorSlot,
        actorState: createPreservedActorState(),
        ageWrap,
        lastSig: "",
      };
      commentTallyEl.addEventListener("click", (event) => {
        const mouse = /** @type {MouseEvent} */ (event);
        if (!entry.conversationHref || !isPlainPrimaryClick(mouse)) {
          return;
        }
        const targetHref = safeRelativeHref(entry.conversationHref);
        if (!targetHref) {
          return;
        }
        mouse.preventDefault();
        mouse.stopPropagation();
        if (typeof mb.navigation?.openRoute === "function") {
          const handled = mb.navigation.openRoute(targetHref);
          if (handled === true) {
            return;
          }
        }
        if (typeof doc.defaultView?.location?.assign === "function") {
          doc.defaultView.location.assign(targetHref);
        }
      });
      cached = entry;
      cache.set(item.id, cached);
    }

    if (item.href && cached.href !== item.href) {
      cached.row.setAttribute("href", item.href);
      cached.href = item.href;
    }

    const fallbackVerb =
      !item.verbLabel || !item.verbTone ? describeEventVerb(item.eventKind ?? item.kind) : null;
    const verbLabel = item.verbLabel ?? fallbackVerb?.badge ?? "";
    const verbTone = item.verbTone ?? fallbackVerb?.tone ?? "neutral";
    const entityRef = item.entityRef ?? null;
    const refPlacement = item.refPlacement ?? (item.refPill ? "trail" : null);
    const commentCount =
      typeof item.commentCount === "number" &&
      Number.isFinite(item.commentCount) &&
      item.commentCount > 0
        ? Math.trunc(item.commentCount)
        : 0;
    const conversationHref = commentCount > 0 ? (item.conversationHref ?? null) : null;
    cached.conversationHref = conversationHref;

    const rowSig = JSON.stringify({
      icon: item.icon,
      verbLabel,
      verbTone,
      entityRef,
      title: item.title,
      refPill: item.refPill,
      refPlacement,
      commitSha: item.commitSha,
      commentCount,
      conversationHref,
      actorName: item.actorName,
      actorLogin: item.actorLogin,
      avatarUrl: item.avatarUrl,
      updatedEpoch: item.updatedEpoch,
    });
    if (rowSig !== cached.lastSig) {
      cached.lastSig = rowSig;
      if (item.icon !== cached.lastIcon) {
        cached.lastIcon = item.icon;
        cached.iconEl.innerHTML = mb.pulseGlyph(item.icon);
      }
      cached.iconEl.className = `repo-pulse-inline-icon repo-pulse-activity-icon pulse-digest-tone-${verbTone}`;

      if (verbLabel) {
        cached.badgeEl.textContent = verbLabel;
        cached.badgeEl.className = `file-header-badge file-header-badge-compact pulse-digest-verb-badge pulse-digest-badge-${verbTone}`;
        cached.badgeEl.hidden = false;
      } else {
        cached.badgeEl.textContent = "";
        cached.badgeEl.hidden = true;
      }

      if (entityRef) {
        cached.entityRefEl.textContent = entityRef;
        cached.entityRefEl.hidden = false;
      } else {
        cached.entityRefEl.textContent = "";
        cached.entityRefEl.hidden = true;
      }

      if (item.refPill && refPlacement === "lead") {
        cached.leadRefSlot.replaceChildren(createStaticRefChip(mb, doc, item.refPill));
        cached.leadRefSlot.hidden = false;
      } else {
        cached.leadRefSlot.replaceChildren();
        cached.leadRefSlot.hidden = true;
      }

      if (item.commitSha) {
        cached.shaEl.textContent = item.commitSha;
        cached.shaEl.hidden = false;
      } else {
        cached.shaEl.textContent = "";
        cached.shaEl.hidden = true;
      }

      if (item.title) {
        if (typeof mb.titleNodes === "function") {
          cached.titleEl.replaceChildren(...mb.titleNodes(item.title));
        } else {
          cached.titleEl.textContent = item.title;
        }
      } else {
        cached.titleEl.replaceChildren();
      }

      if (item.refPill && refPlacement !== "lead") {
        cached.trailRefSlot.replaceChildren(createStaticRefChip(mb, doc, item.refPill));
        cached.trailRefSlot.hidden = false;
      } else {
        cached.trailRefSlot.replaceChildren();
        cached.trailRefSlot.hidden = true;
      }

      if (commentCount > 0) {
        const formatted = mb.formatInteger(commentCount);
        const word = commentCount === 1 ? "comment" : "comments";
        const tip = `${formatted} ${word}`;
        cached.commentNumEl.textContent = formatted;
        cached.commentTallyEl.setAttribute("aria-label", tip);
        cached.commentTallyEl.setAttribute("data-tip-text", tip);
        if (conversationHref) {
          cached.commentTallyEl.setAttribute("data-conversation-href", conversationHref);
          cached.commentTallyEl.classList.add("pulse-digest-comment-tally-link");
        } else {
          cached.commentTallyEl.removeAttribute("data-conversation-href");
          cached.commentTallyEl.classList.remove("pulse-digest-comment-tally-link");
        }
        cached.commentTallyEl.hidden = false;
      } else {
        cached.commentNumEl.textContent = "";
        cached.commentTallyEl.removeAttribute("aria-label");
        cached.commentTallyEl.removeAttribute("data-tip-text");
        cached.commentTallyEl.removeAttribute("data-conversation-href");
        cached.commentTallyEl.classList.remove("pulse-digest-comment-tally-link");
        cached.commentTallyEl.hidden = true;
      }

      const hasActor = patchPreservedActorIdentity(
        mb,
        doc,
        cached.actorSlot,
        cached.actorState,
        {
          name: item.actorName,
          login: item.actorLogin,
          avatarUrl: item.avatarUrl,
        },
        {
          className: "pulse-digest-actor",
          placeholder: true,
          loading: "eager",
          iconOnly: true,
        },
      );
      cached.actorSlot.hidden = !hasActor;

      if (item.updatedEpoch !== null) {
        cached.ageWrap.replaceChildren(
          mb.ageLabel(item.updatedEpoch, {
            style: "relative",
            tip: exactTimestampTip(mb, item.updatedEpoch),
          }),
        );
        cached.ageWrap.hidden = false;
      } else {
        cached.ageWrap.replaceChildren();
        cached.ageWrap.hidden = true;
      }
    }

    orderedRows.push(cached.itemEl);
  }

  for (const [id, entry] of [...cache.entries()]) {
    if (!activeIds.has(id)) {
      entry.itemEl.remove();
      cache.delete(id);
    }
  }

  for (let i = 0; i < orderedRows.length; i += 1) {
    const want = orderedRows[i];
    const current = listEl.children[i] ?? null;
    if (current !== want) {
      listEl.insertBefore(want, current);
    }
  }
  while (listEl.children.length > orderedRows.length) {
    listEl.lastElementChild?.remove();
  }
}

/**
 * Render an expanded clumped activity member list (`GET /api/updates/item` `member_summaries`)
 * with `.git-commit-sha` pills, normalized `mb.actorIdentity` (with avatar + canonical display
 * name / `@login`), and right-aligned `mb.ageLabel` with exact timestamp tooltips.
 * Used by Activity (`Y`) Band 4 inline clumped-update disclosures.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {Document} doc
 * @param {readonly unknown[]} summaries
 * @param {{githubContributorsSnapshot?: unknown}} [options]
 * @returns {HTMLUListElement}
 */
export function buildActivityMemberList(mb, doc, summaries, options = {}) {
  const lookup = parseGitHubIdentityLookup(options.githubContributorsSnapshot);
  const list = doc.createElement("ul");
  list.className = "pulse-digest-list folder-activity-children-list";

  for (const raw of summaries) {
    if (!raw || typeof raw !== "object") {
      continue;
    }
    const item = /** @type {Record<string, unknown>} */ (raw);
    const li = doc.createElement("li");
    li.className = "pulse-digest-item folder-activity-child-item";

    const rawHref = typeof item.href === "string" ? item.href : "";
    const relHref = safeRelativeHref(rawHref);
    const extHref = relHref ? null : safeHttpUrl(rawHref);
    const href = relHref ?? extHref;
    const rowEl = doc.createElement(href ? "a" : "span");
    rowEl.className = "pulse-digest-member-row folder-activity-child-row";

    if (href) {
      rowEl.setAttribute("href", href);
      if (extHref) {
        rowEl.setAttribute("target", "_blank");
        rowEl.setAttribute("rel", "noopener noreferrer");
      } else {
        rowEl.addEventListener("click", (event) => {
          const mouse = /** @type {MouseEvent} */ (event);
          if (!isPlainPrimaryClick(mouse)) {
            return;
          }
          if (typeof mb.navigation?.openRoute === "function" && mb.navigation.openRoute(href)) {
            mouse.preventDefault();
          }
        });
      }
    }

    const commitId =
      item.type === "commit" && typeof item.id === "string" && item.id ? item.id : "";
    if (commitId) {
      const sha = doc.createElement("code");
      sha.className = "git-commit-sha";
      sha.textContent = mb.shortCommit(commitId);
      rowEl.append(sha);
    }

    const titleSpan = doc.createElement("span");
    titleSpan.className = "folder-activity-child-title";
    const childTitle =
      typeof item.title === "string" && item.title.trim()
        ? item.title.trim()
        : String(item.id ?? "Item");
    if (typeof mb.titleNodes === "function") {
      titleSpan.replaceChildren(...mb.titleNodes(childTitle));
    } else {
      titleSpan.textContent = childTitle;
    }
    rowEl.append(titleSpan);

    const normalizedActor = normalizeActorWithLookup(item.actor, lookup, {
      commitOid: commitId || null,
    });
    if (normalizedActor.name) {
      const whoWrap = doc.createElement("span");
      whoWrap.className = "pulse-digest-member-actor folder-activity-child-actor";
      const actorState = createPreservedActorState();
      patchPreservedActorIdentity(mb, doc, whoWrap, actorState, normalizedActor, {
        className: "folder-activity-actor",
        loginClassName: "pulse-digest-actor-login",
        showLogin: true,
        loading: "eager",
      });
      rowEl.append(whoWrap);
    }

    const ep = parseUtcEpochSeconds(item.updated_at);
    if (ep !== null) {
      rowEl.append(
        mb.ageLabel(ep, {
          style: "relative",
          className: "folder-activity-child-age",
          tip: exactTimestampTip(mb, ep),
        }),
      );
    }

    li.append(rowEl);
    list.append(li);
  }

  return list;
}

/**
 * Render one compact digest link row (e.g. Contributor Profile Recent Commit or Recent Pull
 * Request) with leading metadata nodes, ellipsized title, optional trailing cue, and
 * right-aligned `mb.ageLabel` with exact-timestamp tooltip. Used by Contributors (`C`).
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {Document} doc
 * @param {{
 *   href: string,
 *   rowClassName: string,
 *   itemClassName?: string,
 *   title: string,
 *   titleClassName: string,
 *   ageClassName: string,
 *   updatedEpoch: number | null,
 *   leadNodes?: readonly Node[],
 *   trailNodes?: readonly Node[],
 * }} item
 * @returns {HTMLLIElement}
 */
export function renderDigestLinkRow(mb, doc, item) {
  const li = doc.createElement("li");
  li.className = item.itemClassName ?? "pulse-digest-item";
  const link = doc.createElement("a");
  link.className = item.rowClassName;
  link.setAttribute("href", item.href);
  link.addEventListener("click", (event) => {
    const mouse = /** @type {MouseEvent} */ (event);
    if (!isPlainPrimaryClick(mouse)) {
      return;
    }
    if (typeof mb.navigation?.openRoute === "function" && mb.navigation.openRoute(item.href)) {
      mouse.preventDefault();
    }
  });
  if (item.leadNodes && item.leadNodes.length > 0) {
    link.append(...item.leadNodes);
  }
  const titleEl = doc.createElement("span");
  titleEl.className = item.titleClassName;
  if (typeof mb.titleNodes === "function") {
    titleEl.replaceChildren(...mb.titleNodes(item.title));
  } else {
    titleEl.textContent = item.title;
  }
  link.append(titleEl);
  if (item.trailNodes && item.trailNodes.length > 0) {
    link.append(...item.trailNodes);
  }
  if (item.updatedEpoch !== null) {
    const ageEl = mb.ageLabel(item.updatedEpoch, {
      style: "relative",
      className: "pulse-digest-row-age",
      tip: exactTimestampTip(mb, item.updatedEpoch),
    });
    if (item.ageClassName && item.ageClassName !== "pulse-digest-row-age") {
      ageEl.classList.add(item.ageClassName);
    }
    link.append(ageEl);
  }
  li.append(link);
  return li;
}
