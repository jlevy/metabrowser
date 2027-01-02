// A GitHub issue's page at `/issue/<n>`: header, unified conversation and timeline, inert
// KPress Markdown + Mermaid diagrams, and responsive 15 rem right-hand metadata rail.
//
// Built strictly from `GET /api/plugin/github/issue?number=<n>`, `POST issue-refresh`,
// `GET issue-markdown`, and `POST issue-timeline`, sharing all primitives with `pull-page.js`
// through `github-ui.js`, `conversation-view.js`, and `metadata-rail.js`.
//
// Pure decisions live in `describeIssue` and `createIssueController` so browserless sessions
// exercise them directly without a DOM.

import { nextAskAt, rateLimitLifts } from "./automatic-asks.js";
import {
  buildConversationCard,
  parseUnifiedTimelineProjection,
  renderTimelineEventRow,
  reportResponseBytes,
  scrollToCommentFragment,
  sharedRenderedTextCache,
} from "./conversation-view.js";
import {
  rateLimitText,
  refreshFailureText,
  refreshRefusedText,
  setupHelp,
  shouldPauseRefreshWatch,
  unavailableText,
} from "./copy.js";
import { createDetailCommentAnchor, scrollToConversationTarget } from "./entity-presentation.js";
import {
  actionText,
  actorSentence,
  agesLine,
  authorLabel,
  avatarUrl,
  describeLabel,
  detailEyebrow,
  h,
  holdLiftText,
  issueStateBadge,
  issueTypeBadge,
  knownLabels,
  labelChip,
  notice,
  pageHeaderParts,
  pendingSection,
  placeChildren,
  pullAge,
  relativeAge,
  repoNameFromSource,
  retellAges,
  rowStrut,
  safeInternalHref,
  showNote,
  statusLine,
  titleHeading,
} from "./github-ui.js";
import {
  displayIssueState,
  ISSUE_STATES,
  issueStateIcon,
  listedIssueAnywhere,
  listedIssueState,
} from "./issue-state.js";
import { renderMetadataRail } from "./metadata-rail.js";
import { nextReadMs, routeStatus } from "./operational-requests.js";

const ISSUE_ROUTE = "/api/plugin/github/issue";
const ISSUE_REFRESH_ROUTE = "/api/plugin/github/issue-refresh";
const ISSUE_MARKDOWN_ROUTE = "/api/plugin/github/issue-markdown";
const ISSUE_TIMELINE_ROUTE = "/api/plugin/github/issue-timeline";
const LABELS_REFRESH_ROUTE = "/api/plugin/github/labels-refresh";
const VERIFIED_HEADER = "x-metabrowser-verified";
const VERIFIED_RE = /^(catalog|fetch|probe) (\S+)(?: scanning)?$/u;
const RECORD_REVISION_RE = /^[0-9a-f]{64}$/;
const REDIRECT_PULL_RE = /^\/pull\/[1-9][0-9]{0,9}$/;

export const ISSUE_FAST_POLL_MS = 1000;
export const ISSUE_SLOW_POLL_MS = 30_000;
export const ISSUE_MARKDOWN_CONCURRENCY = 2;
const RECORD_RESPONSE_TIMEOUT_MS = 30_000;
const REFRESH_ASK_MS = 500;
const TEXT_DIAGRAM = 'pre[lang="mermaid"]';

const REFRESH_FAILURES = Object.freeze({
  not_found_or_private: "GitHub could not find this issue, or this account cannot read it.",
  rate_limited: "GitHub rate-limited this request.",
});
const REFRESH_FAILED = "Could not refresh this issue.";
const ABSENT_REASONS = Object.freeze({
  not_github: "This folder is not a GitHub repository.",
  not_cached: "This issue has not been fetched yet.",
  missing: "This issue has not been fetched yet.",
  unreadable: "The saved issue data could not be read; fetch again to replace it.",
  corrupt: "The saved issue data could not be read; fetch again to replace it.",
  schema_mismatch: "The saved issue data is from an older format; fetch again to update it.",
  incompatible: "The saved issue data is from an older format; fetch again to update it.",
  incompatible_schema: "The saved issue data is from an older format; fetch again to update it.",
  too_large: "This issue is larger than the local size limit.",
});
const AUTO_FETCH_ABSENT_REASONS = new Set([
  "not_cached",
  "missing",
  "corrupt",
  "unreadable",
  "incompatible",
  "incompatible_schema",
  "schema_mismatch",
]);
const TERMINAL_ABSENT_OUTCOMES = new Set([
  "not_found_or_private",
  "gh_missing",
  "gh_too_old",
  "not_logged_in",
  "rate_limited",
]);

const renderedCache = sharedRenderedTextCache;
let kpressStylesSettled = false;
/** @type {MetabrowserRepositoryLinksRuntime | null | undefined} */
let repositoryLinksAnswer;

const ISSUE_KEEP_MAX = 16;

/**
 * @typedef {{
 *   envelope: IssueEnvelope,
 *   etag: string | null,
 *   verified: string | null,
 *   fetchedAt: number,
 *   timeline: import("./conversation-view.js").UnifiedTimelineProjection | null,
 *   timelineRevision?: string | null,
 * }} KeptIssueEntry
 */

/**
 * Bounded LRU keep of recently prefetched or viewed issue envelopes and cached timelines,
 * cleared automatically whenever `mb.savedGitHubData` resets so clicking a warmed issue
 * renders frame 0 with 0 post-click fetches.
 *
 * @param {{max?: number}} [options]
 */
export function createIssueKeep(options = {}) {
  const max = options.max ?? ISSUE_KEEP_MAX;
  /** @type {Map<number, KeptIssueEntry>} */
  const entries = new Map();
  /** @type {WeakSet<object>} */
  const boundSavedData = new WeakSet();
  let gen = 0;

  /** @param {number} number */
  function get(number) {
    const entry = entries.get(number);
    if (entry === undefined) {
      return undefined;
    }
    entries.delete(number);
    entries.set(number, entry);
    return entry;
  }

  /** @param {number} number @param {KeptIssueEntry} entry */
  function set(number, entry) {
    if (entries.has(number)) {
      entries.delete(number);
    }
    entries.set(number, entry);
    while (entries.size > max) {
      const oldest = entries.keys().next().value;
      if (oldest === undefined) {
        break;
      }
      entries.delete(oldest);
    }
  }

  /**
   * @param {number} number
   * @param {string} revision
   * @param {import("./conversation-view.js").UnifiedTimelineProjection} projection
   */
  function setTimeline(number, revision, projection) {
    const entry = entries.get(number);
    if (entry !== undefined && entry.envelope.record_revision === revision) {
      entries.set(number, { ...entry, timeline: projection, timelineRevision: revision });
    }
  }

  /** @param {number} number */
  function del(number) {
    entries.delete(number);
  }

  function clear() {
    gen += 1;
    entries.clear();
  }

  /** @param {Pick<MetabrowserSavedGitHubData, "subscribe"> | null | undefined} savedData */
  function bindSavedData(savedData) {
    if (!savedData || typeof savedData.subscribe !== "function" || boundSavedData.has(savedData)) {
      return;
    }
    boundSavedData.add(savedData);
    savedData.subscribe(() => {
      clear();
    });
  }

  return Object.freeze({
    get,
    set,
    setTimeline,
    delete: del,
    clear,
    bindSavedData,
    generation: () => gen,
    size: () => entries.size,
  });
}

export const issueKeep = createIssueKeep({ max: ISSUE_KEEP_MAX });

/**
 * @typedef {{
 *   status: number,
 *   etag: string | null,
 *   verified: string | null,
 *   body: IssueEnvelope,
 * }} JoinedIssueResponse
 */

/** @type {Map<number, {promise: Promise<KeptIssueEntry | null>, envelopePromise: Promise<JoinedIssueResponse | null>, controller: AbortController, askers: number, generation: number}>} */
const inflightIssuePrefetches = new Map();

/**
 * Join an in-flight `prefetchIssueBundle` GET for *number* if active for the current
 * `issueKeep` generation, preserving its ref-count until the envelope resolves or *signal* aborts.
 * Returns `null` synchronously when no matching prefetch is in flight so callers avoid adding
 * an unnecessary microtask before starting a fresh fetch.
 *
 * @param {number} number
 * @param {AbortSignal | undefined} signal
 * @returns {Promise<JoinedIssueResponse | null> | null}
 */
function joinInflightIssue(number, signal) {
  const active = inflightIssuePrefetches.get(number);
  if (
    active === undefined ||
    active.generation !== issueKeep.generation() ||
    active.controller.signal.aborted
  ) {
    return null;
  }
  if (signal?.aborted) {
    return Promise.reject(new DOMException("The issue read was cancelled.", "AbortError"));
  }
  active.askers += 1;
  return new Promise((resolve, reject) => {
    let done = false;
    const detach = () => {
      if (done) {
        return;
      }
      done = true;
      active.askers -= 1;
      if (active.askers <= 0) {
        active.controller.abort();
      }
      reject(new DOMException("The issue read was cancelled.", "AbortError"));
    };
    signal?.addEventListener("abort", detach, { once: true });
    active.envelopePromise.then(
      (result) => {
        if (done) {
          return;
        }
        done = true;
        signal?.removeEventListener("abort", detach);
        active.askers -= 1;
        resolve(result);
      },
      () => {
        if (done) {
          return;
        }
        done = true;
        signal?.removeEventListener("abort", detach);
        active.askers -= 1;
        resolve(null);
      },
    );
  });
}

/**
 * Single-flight, abortable browser-side warmer for one issue:
 * 1) `GET /api/plugin/github/issue?number=<n>` -> `issueKeep`
 * 2) `GET /api/plugin/github/issue-markdown?number=<n>&part=body` -> `sharedRenderedTextCache`
 * 3) `POST /api/plugin/github/issue-timeline` (`cached_only: true`) -> `issueKeep`
 * 4) `mb.prefetchCounterpart('/issue/<n>')`
 *
 * @param {number} number
 * @param {Partial<MetabrowserPublicSdk> | null | undefined} [mb]
 * @param {AbortSignal} [signal]
 * @returns {Promise<KeptIssueEntry | null>}
 */
export function prefetchIssueBundle(number, mb, signal) {
  if (!Number.isSafeInteger(number) || number <= 0 || signal?.aborted) {
    return Promise.resolve(null);
  }
  issueKeep.bindSavedData(mb?.savedGitHubData ?? null);
  void mb?.prefetchCounterpart?.(`/issue/${number}`)?.catch?.(() => {});
  const gen = issueKeep.generation();
  const existing = issueKeep.get(number);
  const now = Date.now();
  const existingFresh =
    existing !== undefined &&
    existing.envelope.state === "current" &&
    !existing.envelope.refreshing &&
    now - existing.fetchedAt < existing.envelope.fresh_for_s * 1000;
  if (existingFresh) {
    const rawBody = issuePartText(existing.envelope.record ?? null, "body") ?? "";
    const bodyWarm =
      rawBody.trim() === "" ||
      renderedCache.lookup(existing.envelope.source ?? null, "issue", number, "body", rawBody) !==
        null;
    const timelineWarm = !existing.envelope.record_revision || existing.timeline !== null;
    if (bodyWarm && timelineWarm) {
      return Promise.resolve(existing);
    }
  }
  const active = inflightIssuePrefetches.get(number);
  if (active !== undefined && active.generation === gen && !active.controller.signal.aborted) {
    active.askers += 1;
    const detach = () => {
      active.askers -= 1;
      if (active.askers <= 0) {
        active.controller.abort();
      }
    };
    signal?.addEventListener("abort", detach, { once: true });
    return active.promise.finally(() => {
      signal?.removeEventListener("abort", detach);
    });
  }

  const controller = new AbortController();
  /** @type {(value: JoinedIssueResponse | null) => void} */
  let resolveEnvelope = () => {};
  /** @type {Promise<JoinedIssueResponse | null>} */
  const envelopePromise = new Promise((resolve) => {
    resolveEnvelope = resolve;
  });
  const entry = {
    promise: /** @type {Promise<KeptIssueEntry | null>} */ (Promise.resolve(null)),
    envelopePromise,
    controller,
    askers: 1,
    generation: gen,
  };
  const detach = () => {
    entry.askers -= 1;
    if (entry.askers <= 0) {
      controller.abort();
    }
  };
  signal?.addEventListener("abort", detach, { once: true });

  entry.promise = (async () => {
    try {
      /** @type {IssueEnvelope | null} */
      let envelope = existingFresh ? existing.envelope : null;
      /** @type {string | null} */
      let etag = existingFresh ? existing.etag : null;
      /** @type {string | null} */
      let verified = existingFresh ? existing.verified : null;
      let fetchedAt = existingFresh ? existing.fetchedAt : now;
      if (envelope === null) {
        const res = await fetch(`${ISSUE_ROUTE}?number=${encodeURIComponent(String(number))}`, {
          method: "GET",
          signal: controller.signal,
        });
        if (!res.ok || controller.signal.aborted || gen !== issueKeep.generation()) {
          resolveEnvelope(null);
          return null;
        }
        const parsed = await res.json().catch(() => null);
        if (
          !parsed ||
          typeof parsed !== "object" ||
          controller.signal.aborted ||
          gen !== issueKeep.generation()
        ) {
          resolveEnvelope(null);
          return null;
        }
        envelope = /** @type {IssueEnvelope} */ (parsed);
        etag = res.headers.get("etag");
        verified = res.headers.get(VERIFIED_HEADER);
        fetchedAt = Date.now();
      }
      resolveEnvelope({ status: 200, etag, verified, body: envelope });

      if (envelope.record === null || envelope.is_pull_request === true) {
        return null;
      }

      const prevTimeline =
        existing?.timeline && existing.envelope.record_revision === envelope.record_revision
          ? existing.timeline
          : null;
      /** @type {KeptIssueEntry} */
      let kept = {
        envelope,
        etag,
        verified,
        fetchedAt,
        timeline: prevTimeline,
        timelineRevision: prevTimeline !== null ? (envelope.record_revision ?? null) : null,
      };
      if (gen === issueKeep.generation()) {
        issueKeep.set(number, kept);
      }

      void mb?.ensureAsset?.("inert-html")?.catch?.(() => {});
      if (mb?.repository && typeof mb.loadRepositoryLinks === "function") {
        void mb.loadRepositoryLinks().catch(() => {});
      }

      const rawBody = issuePartText(envelope.record, "body") ?? "";
      if (
        !controller.signal.aborted &&
        gen === issueKeep.generation() &&
        rawBody.trim() !== "" &&
        renderedCache.lookup(envelope.source ?? null, "issue", number, "body", rawBody) === null
      ) {
        const mdRes = await fetch(
          `${ISSUE_MARKDOWN_ROUTE}?number=${encodeURIComponent(String(number))}&part=body`,
          { method: "GET", signal: controller.signal },
        ).catch(() => null);
        if (mdRes?.ok && !controller.signal.aborted && gen === issueKeep.generation()) {
          const rendered = await mdRes.json().catch(() => null);
          if (rendered && typeof rendered === "object" && gen === issueKeep.generation()) {
            renderedCache.remember(
              envelope.source ?? null,
              "issue",
              number,
              "body",
              rawBody,
              /** @type {Record<string, any>} */ (rendered),
            );
            const assets = /** @type {{assets?: unknown}} */ (rendered).assets;
            if (assets && typeof mb?.loadKpressAssets === "function") {
              void mb
                .loadKpressAssets(
                  /** @type {Parameters<MetabrowserPublicSdk["loadKpressAssets"]>[0]} */ (assets),
                )
                .catch(() => {});
            }
          }
        }
      }

      const revision = envelope.record_revision;
      if (
        !controller.signal.aborted &&
        gen === issueKeep.generation() &&
        typeof revision === "string" &&
        revision !== "" &&
        kept.timeline === null
      ) {
        const tlRes = await fetch(ISSUE_TIMELINE_ROUTE, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-Metabrowser-Same-Origin": "1",
          },
          body: JSON.stringify({ number, record_revision: revision, cached_only: true }),
          signal: controller.signal,
        }).catch(() => null);
        if (tlRes?.ok && !controller.signal.aborted && gen === issueKeep.generation()) {
          const tlBody = await tlRes.json().catch(() => null);
          const projection = parseUnifiedTimelineProjection(tlBody, revision);
          if (
            projection !== null &&
            projection.state !== "unavailable" &&
            gen === issueKeep.generation()
          ) {
            issueKeep.setTimeline(number, revision, projection);
            kept = { ...kept, timeline: projection, timelineRevision: revision };
          }
        }
      }

      return gen === issueKeep.generation() ? kept : null;
    } catch {
      resolveEnvelope(null);
      return null;
    } finally {
      resolveEnvelope(null);
      signal?.removeEventListener("abort", detach);
      if (inflightIssuePrefetches.get(number) === entry) {
        inflightIssuePrefetches.delete(number);
      }
    }
  })();

  inflightIssuePrefetches.set(number, entry);
  return entry.promise;
}

/**
 * @typedef {{
 *   state: "absent" | "pending" | "current" | "stale",
 *   reason: string | null,
 *   source: string | null,
 *   number: number,
 *   has_issues_enabled?: boolean,
 *   is_pull_request?: boolean,
 *   redirect_to?: string,
 *   fetched_at: string | null,
 *   verified_at: string | null,
 *   verified_by: string | null,
 *   changed?: boolean,
 *   record_revision: string | null,
 *   record_held?: boolean,
 *   fresh_for_s: number,
 *   probe_every_s?: number | null,
 *   refreshing: boolean,
 *   last_refresh: {outcome: string, message?: string | null, reset_at?: string | null, at?: string | null} | null,
 *   record: Record<string, any> | null,
 *   repository_labels?: unknown[],
 *   labels_pending?: boolean,
 * }} IssueEnvelope
 *
 * @typedef {{
 *   number: number,
 *   nowMs: number,
 *   online?: boolean,
 *   error?: string | null,
 *   errorFromRefresh?: boolean,
 *   fetching?: boolean,
 *   refreshPending?: boolean,
 *   refreshDue?: boolean,
 *   readerRefresh?: boolean,
 *   formatHold?: (liftMs: number, nowMs: number) => string,
 * }} IssuePageContext
 *
 * @typedef {{
 *   number: number,
 *   source: string | null,
 *   status: "loading" | "unavailable" | "absent" | "pending" | "current" | "stale",
 *   isPullRequest: boolean,
 *   redirectTo: string | null,
 *   hasIssuesEnabled: boolean,
 *   recordRevision: string | null,
 *   refreshing: boolean,
 *   revalidating: boolean,
 *   canRefresh: boolean,
 *   remedy: "refresh" | "read" | null,
 *   refreshFailed: boolean,
 *   needsLabels: boolean,
 *   freshness: string | null,
 *   message: string | null,
 *   failure: string | null,
 *   failureHold: boolean,
 *   failureHelp: string | null,
 *   issue: null | {
 *     number: number,
 *     title: string,
 *     body: string,
 *     bodyTruncated: boolean,
 *     state: "open" | "closed",
 *     stateReason: string | null,
 *     displayState: import("./issue-state.js").IssueDisplayState,
 *     stateLabel: string,
 *     author: string,
 *     avatar: string | null,
 *     authorAssociation: string,
 *     authorIsBot: boolean,
 *     createdAt: string,
 *     updatedAt: string,
 *     closedAt: string | null,
 *     closedBy: string | null,
 *     closedByAvatar: string | null,
 *     labels: import("./github-ui.js").PullLabel[],
 *     assignees: Array<{login: string, avatar_url: string | null}>,
 *     milestone: {number?: number | null, title: string, state?: string | null, open_issues?: number | null, closed_issues?: number | null} | null,
 *     issueType: {name: string, color?: string | null, description?: string | null} | null,
 *     reactions: import("./github-ui.js").ReactionSummary[],
 *     commentsCount: number,
 *     locked: boolean,
 *     activeLockReason: string | null,
 *     pinned: boolean,
 *     lastEditedAt: string | null,
 *     parentIssue: {number: number, title: string, state: string, state_reason?: string | null, repository?: string | null, href?: string | null} | null,
 *     subIssues: Array<{number: number, title: string, state: string, state_reason?: string | null, repository?: string | null, href?: string | null}>,
 *     subIssuesSummary: {total: number, completed: number} | null,
 *     linkedPrs: Array<{number: number, title: string, state: string, repository?: string | null, href?: string | null}> | null,
 *     participants: Array<{login: string, avatar_url: string | null, is_bot?: boolean}>,
 *     htmlUrl: string,
 *   },
 *   comments: Array<{
 *     id: string,
 *     part: string,
 *     author: string,
 *     avatar: string | null,
 *     authorAssociation: string,
 *     authorIsBot: boolean,
 *     text: string,
 *     truncated: boolean,
 *     reactions: import("./github-ui.js").ReactionSummary[],
 *     lastEditedAt: string | null,
 *     isMinimized: boolean,
 *     minimizedReason: string | null,
 *     at: string,
 *   }>,
 *   knownLabels: Map<string, import("./github-ui.js").RepositoryLabel>,
 *   notes: string[],
 * }} IssueModel
 */

/** @param {unknown} v */
function str(v) {
  return typeof v === "string" ? v : "";
}

/** @param {unknown} v */
function arr(v) {
  return Array.isArray(v) ? v : [];
}

/** @param {unknown} login */
function who(login) {
  return typeof login === "string" && login ? login : "ghost";
}

/**
 * Pure projection turning one `GET /api/plugin/github/issue` envelope + page state
 * into the view model painted by `mountIssuePage`.
 *
 * @param {IssueEnvelope | null} envelope
 * @param {IssuePageContext} page
 * @returns {IssueModel}
 */
export function describeIssue(envelope, page) {
  const rawRedirect = typeof envelope?.redirect_to === "string" ? envelope.redirect_to : "";
  /** @type {IssueModel} */
  const model = {
    number: page.number,
    source: envelope?.source ?? null,
    status: "loading",
    isPullRequest: envelope?.is_pull_request === true,
    redirectTo: REDIRECT_PULL_RE.test(rawRedirect) ? rawRedirect : null,
    hasIssuesEnabled: envelope?.has_issues_enabled !== false,
    recordRevision: envelope?.record_revision ?? null,
    refreshing: false,
    revalidating: false,
    canRefresh: false,
    remedy: null,
    refreshFailed: false,
    needsLabels: false,
    freshness: null,
    message: page.error ?? null,
    failure: null,
    failureHold: false,
    failureHelp: null,
    issue: null,
    comments: [],
    knownLabels: knownLabels(envelope?.repository_labels),
    notes: [],
  };

  const requestError = page.error || null;
  if (envelope === null) {
    model.status = requestError ? "unavailable" : "loading";
    model.failure = requestError;
    model.remedy = requestError ? "read" : null;
    return model;
  }
  // The page's one button asks GitHub for what it lacks, or, when it is the server that did
  // not answer a read, reads again.
  const readAgain = requestError !== null && page.errorFromRefresh !== true ? "read" : null;

  model.status = envelope.state;
  const offline = page.online === false;
  const news = envelope.record === null || envelope.changed === true || page.readerRefresh === true;
  model.refreshing = (envelope.refreshing && news) || page.refreshPending === true;
  model.revalidating = model.refreshing || (page.refreshDue === true && news);

  const last = envelope.last_refresh;
  const heldUntil = rateLimitLifts(envelope);
  const held = Number.isFinite(heldUntil) && heldUntil > page.nowMs;
  if (requestError !== null) {
    model.failure = requestError;
  } else if (last?.outcome === "rate_limited" && !envelope.refreshing) {
    model.failureHold = true;
    model.failure = rateLimitText(
      Number.isFinite(heldUntil) ? (page.formatHold ?? holdLiftText)(heldUntil, page.nowMs) : null,
    );
  } else if (last !== null && last.outcome !== "succeeded" && !envelope.refreshing) {
    model.failure = refreshFailureText(last.outcome, REFRESH_FAILURES, REFRESH_FAILED);
    const help = setupHelp(last.outcome);
    if (help !== undefined) {
      model.failureHelp = help;
    }
  }
  model.refreshFailed =
    (last !== null &&
      last.outcome !== "succeeded" &&
      last.outcome !== "rate_limited" &&
      !envelope.refreshing) ||
    (requestError !== null && page.errorFromRefresh === true);

  const record = envelope.record;
  if (record === null || typeof record.issue !== "object" || record.issue === null) {
    if (model.isPullRequest && model.redirectTo) {
      model.message = `Issue #${page.number} is a pull request.`;
      return model;
    }
    if (!model.hasIssuesEnabled) {
      model.message = "Issues are disabled for this repository.";
      model.remedy = readAgain;
      return model;
    }
    if (!model.message && envelope.state === "absent" && !model.refreshing) {
      const reasonKey = /** @type {keyof typeof ABSENT_REASONS} */ (
        envelope.reason ?? "not_cached"
      );
      model.message = ABSENT_REASONS[reasonKey] ?? ABSENT_REASONS.not_cached;
    }
    model.canRefresh =
      envelope.reason !== "not_github" &&
      !envelope.refreshing &&
      !model.refreshing &&
      !page.fetching &&
      !offline &&
      !held;
    model.remedy = readAgain ?? (model.canRefresh ? "refresh" : null);
    return model;
  }

  const raw = record.issue;
  const known = model.knownLabels;
  const labels = arr(raw.labels).map((entry) => describeLabel(entry, known));
  model.needsLabels =
    !envelope.labels_pending &&
    arr(raw.labels).some((entry) => {
      const name = str(entry?.name);
      return Boolean(name) && !str(entry?.color) && !known.has(name);
    });

  const display = displayIssueState({
    state: raw.state === "closed" ? "closed" : "open",
    state_reason: typeof raw.state_reason === "string" ? raw.state_reason : null,
  });

  const subTotal = typeof raw.sub_issues_total === "number" ? raw.sub_issues_total : 0;
  const subCompleted = typeof raw.sub_issues_completed === "number" ? raw.sub_issues_completed : 0;
  const repoSlugFromUrl = (/** @type {unknown} */ value) => {
    if (typeof value !== "string") {
      return null;
    }
    const m = /^https:\/\/(?:www\.)?github\.com\/([A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+)(?:\/|$)/i.exec(
      value,
    );
    return m ? m[1] : null;
  };
  const sameRepoSlug = repoSlugFromUrl(envelope.source);
  const subIssueLink = (/** @type {Record<string, any>} */ item) => {
    const explicitRepo =
      typeof item.repository === "string" && item.repository ? item.repository : null;
    const urlRepo = repoSlugFromUrl(item.html_url);
    const repo = explicitRepo ?? urlRepo;
    const isCrossRepo =
      repo !== null && (sameRepoSlug === null || repo.toLowerCase() !== sameRepoSlug.toLowerCase());
    return {
      number: item.number,
      title: str(item.title),
      state: str(item.state) || "open",
      state_reason: typeof item.state_reason === "string" ? item.state_reason : null,
      repository: isCrossRepo ? repo : null,
      href: isCrossRepo
        ? str(item.html_url) || str(item.href) || null
        : str(item.href) || `/issue/${item.number}`,
    };
  };

  model.issue = {
    number: typeof raw.number === "number" ? raw.number : page.number,
    title: str(raw.title) || `Issue #${page.number}`,
    body: str(raw.body),
    bodyTruncated: raw.body_truncated === true,
    state: raw.state === "closed" ? "closed" : "open",
    stateReason: typeof raw.state_reason === "string" ? raw.state_reason : null,
    displayState: display,
    stateLabel: ISSUE_STATES[display].label,
    author: who(raw.author),
    avatar: avatarUrl(raw.author_avatar_url),
    authorAssociation: str(raw.author_association) || "none",
    authorIsBot: raw.author_is_bot === true,
    createdAt: str(raw.created_at),
    updatedAt: str(raw.updated_at),
    closedAt: typeof raw.closed_at === "string" ? raw.closed_at : null,
    closedBy: typeof raw.closed_by === "string" ? raw.closed_by : null,
    closedByAvatar: avatarUrl(raw.closed_by_avatar_url),
    labels,
    assignees: arr(raw.assignees)
      .filter((a) => a && typeof a.login === "string")
      .map((a) => ({ login: a.login, avatar_url: avatarUrl(a.avatar_url) })),
    milestone:
      raw.milestone && typeof raw.milestone === "object" && typeof raw.milestone.title === "string"
        ? {
            number: typeof raw.milestone.number === "number" ? raw.milestone.number : null,
            title: raw.milestone.title,
            state: typeof raw.milestone.state === "string" ? raw.milestone.state : null,
            open_issues:
              typeof raw.milestone.open_issues === "number" ? raw.milestone.open_issues : null,
            closed_issues:
              typeof raw.milestone.closed_issues === "number" ? raw.milestone.closed_issues : null,
          }
        : null,
    issueType:
      raw.issue_type &&
      typeof raw.issue_type === "object" &&
      typeof raw.issue_type.name === "string"
        ? {
            name: raw.issue_type.name,
            color: typeof raw.issue_type.color === "string" ? raw.issue_type.color : null,
            description:
              typeof raw.issue_type.description === "string" ? raw.issue_type.description : null,
          }
        : null,
    reactions: arr(raw.reactions)
      .filter((r) => r && typeof r.content === "string" && typeof r.count === "number")
      .map((r) => ({ content: r.content, count: r.count })),
    commentsCount:
      typeof raw.comments_count === "number" ? raw.comments_count : arr(record.comments).length,
    locked: raw.locked === true,
    activeLockReason: typeof raw.active_lock_reason === "string" ? raw.active_lock_reason : null,
    pinned: raw.pinned === true,
    lastEditedAt: typeof raw.last_edited_at === "string" ? raw.last_edited_at : null,
    parentIssue:
      raw.parent_issue &&
      typeof raw.parent_issue === "object" &&
      typeof raw.parent_issue.number === "number"
        ? subIssueLink(raw.parent_issue)
        : null,
    subIssues: arr(raw.sub_issues)
      .filter((item) => item && typeof item.number === "number")
      .map((item) => subIssueLink(item)),
    subIssuesSummary: subTotal > 0 ? { total: subTotal, completed: subCompleted } : null,
    // They come with the read that enriches a record, so one without it does not know them.
    linkedPrs:
      record.enriched === true
        ? arr(raw.linked_prs)
            .filter((item) => item && typeof item.number === "number")
            .map((item) => ({
              number: item.number,
              title: str(item.title),
              state: str(item.state) || "open",
              repository: typeof item.repository === "string" ? item.repository : null,
              href: str(item.href) || (item.repository ? null : `/pull/${item.number}`),
            }))
        : null,
    participants: arr(raw.participants)
      .filter((p) => p && typeof p.login === "string")
      .map((p) => ({
        login: p.login,
        avatar_url: avatarUrl(p.avatar_url),
        is_bot: p.is_bot === true,
      })),
    htmlUrl: str(raw.html_url) || "https://github.com/",
  };

  model.comments = arr(record.comments).map((entry) => {
    const ident = str(entry?.timeline_id) || String(entry?.id ?? "");
    return {
      id: ident,
      part: `issue_comment/${ident}`,
      author: who(entry?.author),
      avatar: avatarUrl(entry?.author_avatar_url),
      authorAssociation: str(entry?.author_association) || "none",
      authorIsBot: entry?.author_is_bot === true,
      text: str(entry?.body),
      truncated: entry?.body_truncated === true,
      reactions: arr(entry?.reactions)
        .filter((r) => r && typeof r.content === "string" && typeof r.count === "number")
        .map((r) => ({ content: r.content, count: r.count })),
      lastEditedAt: typeof entry?.last_edited_at === "string" ? entry.last_edited_at : null,
      isMinimized: entry?.is_minimized === true,
      minimizedReason: typeof entry?.minimized_reason === "string" ? entry.minimized_reason : null,
      at: str(entry?.created_at),
    };
  });

  if (record.truncated?.comments) {
    model.notes.push("Older or trailing comments were cut at the local comment limit.");
  }
  if (record.truncated?.text) {
    model.notes.push("Some long comment text was cut.");
  }

  const stamp = envelope.verified_at ?? envelope.fetched_at;
  if (offline && stamp) {
    model.freshness = `Offline · updated ${relativeAge(stamp, page.nowMs)}`;
  } else if (stamp) {
    model.freshness = `Updated ${relativeAge(stamp, page.nowMs)}`;
  }
  model.canRefresh = !envelope.refreshing && !page.fetching && !offline && !held;
  model.remedy = readAgain ?? (model.refreshFailed && model.canRefresh ? "refresh" : null);
  return model;
}

/** @type {WeakMap<object, Map<string, string>>} */
const commentBodyIndex = new WeakMap();

/**
 * Resolve one part's raw text from an IssueRecord dict (`body` or `issue_comment/<id>`)
 * in O(1) time via a per-record comment body index.
 *
 * @param {Record<string, any> | null} record
 * @param {string} part
 * @returns {string | null}
 */
export function issuePartText(record, part) {
  if (!record || typeof record !== "object") {
    return null;
  }
  if (part === "body") {
    return str(record.issue?.body);
  }
  const [kind, ident] = part.split("/");
  if (kind !== "issue_comment" || !ident) {
    return null;
  }
  let index = commentBodyIndex.get(record);
  if (index === undefined) {
    index = new Map();
    for (const entry of arr(record.comments)) {
      const id = str(entry?.timeline_id) || String(entry?.id ?? "");
      if (id) {
        index.set(id, str(entry?.body));
      }
    }
    commentBodyIndex.set(record, index);
  }
  return index.has(ident) ? (index.get(ident) ?? null) : null;
}

/**
 * Pure controller owning polling, conditional refresh, auto-fetch on absent records,
 * Markdown queue, and timeline projection for one issue page (`/issue/<n>`).
 * Browserless tests drive it directly.
 *
 * @param {{
 *   savedData?: Pick<MetabrowserSavedGitHubData, "reset" | "subscribe"> | null,
 *   keep?: ReturnType<typeof createIssueKeep> | null,
 *   request(method: "GET" | "POST", route: string, options?: {etag?: string | null, body?: unknown, signal?: AbortSignal}): Promise<{status: number, etag: string | null, body: unknown, verified?: string | null}>,
 *   schedule(callback: () => void, delayMs: number): unknown,
 *   cancel(handle: unknown): void,
 *   now(): number,
 *   isVisible(): boolean,
 *   isOnline?(): boolean,
 *   formatHold?(liftMs: number, nowMs: number): string,
 *   render(model: IssueModel): void,
 *   onRawPayloadBytes?: (bytes: number) => void,
 *   renderMarkdown(part: string, rendered: Record<string, any>, text: string): void,
 *   renderTimeline?(projection: import("./conversation-view.js").UnifiedTimelineProjection): void,
 *   textUnavailable?(part: string, text: string, note: string | null): void,
 * }} deps
 * @param {{number: number, initial?: KeptIssueEntry | null}} options
 */
export function createIssueController(deps, options) {
  const number = options.number;
  const seeded = options.initial ?? null;
  /** @type {IssueEnvelope | null} */
  let envelope = seeded?.envelope ?? null;
  /** @type {string | null} */
  let etag = seeded?.etag ?? null;
  /** @type {import("./conversation-view.js").UnifiedTimelineProjection | null} */
  let initialTimeline =
    seeded?.timeline &&
    envelope?.record_revision &&
    (seeded.timelineRevision === undefined ||
      seeded.timelineRevision === envelope.record_revision) &&
    seeded.timeline.state !== "unavailable"
      ? seeded.timeline
      : null;
  let paused = false;
  let dirty = false;
  let disposed = false;
  let fetching = false;
  let refreshPending = false;
  let readerRefresh = false;
  // When the page last asked by itself, by `deps.now()`, or null once that has brought an
  // answer: a current issue, or another revision of it. So an ask that brought nothing is
  // made again only in time (`nextAskAt`), and what goes stale after one that did is asked
  // for at once.
  /** @type {number | null} */
  let askedAt = null;
  let labelsAsked = false;
  /** @type {string | null} */
  let error = null;
  let errorFromRefresh = false;
  /** @type {unknown} */
  let pollTimer = null;
  /** @type {unknown} */
  let askTimer = null;
  // The read on its way, or null. There is one at a time, each in place of the one before,
  // and none is armed until it has ended, so the page never cuts its own read off.
  /** @type {AbortController | null} */
  let inflight = null;
  // Reads in a row that brought no answer, which is how far the next is put off.
  let unanswered = 0;

  /** @type {string[]} */
  const mdQueue = [];
  /** @type {Set<string>} */
  const mdPending = new Set();
  /** @type {Set<string>} */
  const mdDone = new Set();
  let mdInflight = 0;
  /** @type {string | null} */
  let mdRevision = envelope?.record_revision ?? null;

  // The record revision whose timeline was asked for last, and when it is due again: never,
  // while that ask is on its way and once it is in.
  /** @type {string | null} */
  let timelineRevision = initialTimeline !== null ? (envelope?.record_revision ?? null) : null;
  let timelineDueAt =
    initialTimeline?.retryable && envelope !== null
      ? deps.now() + (initialTimeline.heldMs ?? envelope.fresh_for_s * 1000)
      : Number.POSITIVE_INFINITY;

  const isOnline = () => (deps.isOnline ? deps.isOnline() : true);

  function currentModel() {
    return describeIssue(envelope, {
      number,
      nowMs: deps.now(),
      online: isOnline(),
      error,
      errorFromRefresh,
      fetching,
      refreshPending,
      readerRefresh,
      formatHold: deps.formatHold,
    });
  }

  function paint() {
    if (disposed) {
      return;
    }
    const model = currentModel();
    deps.render(model);
    if (model.needsLabels && !labelsAsked && isOnline()) {
      labelsAsked = true;
      void deps.request("POST", LABELS_REFRESH_ROUTE, { body: {} }).catch(() => {});
    }
    if (
      model.recordRevision &&
      model.issue &&
      unanswered === 0 &&
      (timelineRevision !== model.recordRevision || (timelineDueAt <= deps.now() && isOnline()))
    ) {
      timelineRevision = model.recordRevision;
      timelineDueAt = Number.POSITIVE_INFINITY;
      void loadTimeline(model.recordRevision);
    }
  }

  /**
   * Show the timeline of *revision*. One that did not come is asked for again, and one that
   * came in part, once a read is answered after the wait its answer names, or else after a
   * freshness window, as a refresh is. One that the server says asking again will not bring
   * is not. Offline only a saved one is asked for, so GitHub is asked as soon as it can be.
   * The events on show stay until others are in.
   *
   * @param {string} revision
   */
  async function loadTimeline(revision) {
    if (disposed || !deps.renderTimeline) {
      return;
    }
    const cachedOnly = !isOnline();
    const projection = await deps
      .request("POST", ISSUE_TIMELINE_ROUTE, {
        body: { number, record_revision: revision, cached_only: cachedOnly },
      })
      .then(
        (res) => (res.status === 200 ? parseUnifiedTimelineProjection(res.body, revision) : null),
        () => null,
      );
    if (disposed || envelope?.record_revision !== revision) {
      return;
    }
    const brought = projection !== null && projection.state !== "unavailable";
    if (brought) {
      deps.keep?.setTimeline(number, revision, projection);
      deps.renderTimeline(projection);
    }
    if (cachedOnly && !brought) {
      timelineDueAt = deps.now();
    } else if (projection === null || projection.retryable) {
      timelineDueAt = deps.now() + (projection?.heldMs ?? envelope.fresh_for_s * 1000);
    }
  }

  function clearPoll() {
    if (pollTimer !== null) {
      deps.cancel(pollTimer);
      pollTimer = null;
    }
  }

  function clearAsk() {
    if (askTimer !== null) {
      deps.cancel(askTimer);
      askTimer = null;
    }
  }

  function schedulePoll() {
    clearPoll();
    if (disposed || paused || inflight !== null || fetching || !deps.isVisible()) {
      return;
    }
    // An ask on its way answers with what a read would, so no poll runs beside it; only
    // what it started is read fast once the ask itself has ended.
    const fast =
      envelope === null || envelope.refreshing || envelope.state === "pending" || refreshPending;
    pollTimer = deps.schedule(
      () => {
        pollTimer = null;
        void poll();
      },
      nextReadMs(fast ? ISSUE_FAST_POLL_MS : ISSUE_SLOW_POLL_MS, unanswered),
    );
  }

  /**
   * Whether the page fetches an issue the server has no record of, as the reader's opening
   * of it: not one GitHub refused them, nor a number that cannot be one. Once it has asked,
   * an attempt that failed leaves the next to the reader's Fetch, as on a pull request's
   * page, and an ask that left no attempt behind is made again.
   *
   * @param {IssueEnvelope} next
   */
  function fetchesUnsaved(next) {
    return (
      next.state === "absent" &&
      next.has_issues_enabled !== false &&
      next.is_pull_request !== true &&
      next.reason !== "not_github" &&
      (next.reason === null || AUTO_FETCH_ABSENT_REASONS.has(next.reason)) &&
      !TERMINAL_ABSENT_OUTCOMES.has(next.last_refresh?.outcome ?? "") &&
      (askedAt === null || (next.last_refresh?.outcome ?? "succeeded") === "succeeded")
    );
  }

  /**
   * Ask by itself for what the answer just read does not have, once `nextAskAt` allows: an
   * issue not saved, now, and a saved one gone stale, when the reader has stayed on it for
   * `REFRESH_ASK_MS`. Every answered read decides it, a 304 too, for only time makes the
   * next ask due: a refresh that failed may leave nothing in the answer that changes. A
   * failure that asking again does not mend is asked about once.
   *
   * @returns {boolean} Whether it was sent now, and so has painted.
   */
  function askWhenDue() {
    if (
      paused ||
      envelope === null ||
      envelope.refreshing ||
      fetching ||
      askTimer !== null ||
      !isOnline() ||
      (askedAt !== null && shouldPauseRefreshWatch(envelope.last_refresh?.outcome ?? "")) ||
      !(nextAskAt(envelope, askedAt) <= deps.now())
    ) {
      return false;
    }
    if (fetchesUnsaved(envelope)) {
      void askRefresh({ retry: true, held: false });
      return true;
    }
    if (envelope.state === "stale") {
      askTimer = deps.schedule(() => {
        askTimer = null;
        void askRefresh({ retry: false, held: true });
      }, REFRESH_ASK_MS);
    }
    return false;
  }

  /**
   * Take *next*, the answer of a read or of an ask, as what the page shows.
   *
   * @param {IssueEnvelope} next
   */
  function accept(next) {
    const revised = next.record_revision !== mdRevision;
    envelope = next;
    reportResponseBytes(deps.onRawPayloadBytes, next);
    unanswered = 0;
    if (next.state === "current" || revised) {
      askedAt = null;
    }
    if (revised) {
      mdRevision = next.record_revision;
      mdQueue.length = 0;
      mdPending.clear();
      mdDone.clear();
    }
  }

  async function poll() {
    if (disposed || paused || fetching) {
      return;
    }
    clearPoll();
    inflight?.abort();
    const ac = new AbortController();
    inflight = ac;
    try {
      const res = await deps.request("GET", `${ISSUE_ROUTE}?number=${number}`, {
        etag,
        signal: ac.signal,
      });
      if (disposed || paused || ac.signal.aborted) {
        return;
      }
      if (res.status === 304 && envelope !== null) {
        unanswered = 0;
        const found = VERIFIED_RE.exec(res.verified ?? "");
        if (found !== null) {
          envelope = {
            ...envelope,
            verified_by: found[1],
            verified_at: found[2],
          };
        }
        if (envelope.record !== null && deps.savedData) {
          const prev = deps.keep?.get(number);
          deps.keep?.set(number, {
            envelope,
            etag,
            verified: res.verified ?? null,
            fetchedAt: deps.now(),
            timeline:
              prev?.timeline && prev.envelope.record_revision === envelope.record_revision
                ? prev.timeline
                : null,
          });
        }
        error = null;
        errorFromRefresh = false;
        if (!askWhenDue()) {
          paint();
        }
        return;
      }
      if (res.status === 200 && res.body && typeof res.body === "object") {
        const next = /** @type {IssueEnvelope} */ (res.body);
        accept(next);
        etag = res.etag;
        if (next.record !== null && next.is_pull_request !== true && deps.savedData) {
          const prev = deps.keep?.get(number);
          deps.keep?.set(number, {
            envelope: next,
            etag,
            verified: res.verified ?? null,
            fetchedAt: deps.now(),
            timeline:
              prev?.timeline && prev.envelope.record_revision === next.record_revision
                ? prev.timeline
                : null,
          });
        }
        if (!next.refreshing) {
          refreshPending = false;
          readerRefresh = false;
        }
        error = null;
        errorFromRefresh = false;
        if (!askWhenDue()) {
          paint();
        }
      } else {
        unanswered += 1;
        error = unavailableText("This issue");
        errorFromRefresh = false;
        paint();
      }
    } catch {
      if (!disposed && !ac.signal.aborted) {
        unanswered += 1;
        error = "Could not load this issue from the server.";
        errorFromRefresh = false;
        paint();
      }
    } finally {
      if (inflight === ac) {
        inflight = null;
      }
      schedulePoll();
    }
  }

  /** @param {{retry: boolean, held: boolean}} opts */
  async function askRefresh(opts) {
    if (disposed || fetching || !isOnline()) {
      return;
    }
    // The ask answers with what a read would, so it replaces any read on its way and no poll
    // is sent while it is on its way: its `finally` arms the next.
    clearPoll();
    clearAsk();
    inflight?.abort();
    inflight = null;
    askedAt = deps.now();
    fetching = true;
    refreshPending = true;
    if (opts.retry) {
      readerRefresh = true;
    }
    error = null;
    errorFromRefresh = false;
    paint();
    try {
      const heldRevision =
        opts.held &&
        typeof envelope?.record_revision === "string" &&
        RECORD_REVISION_RE.test(envelope.record_revision)
          ? envelope.record_revision
          : undefined;
      /** @type {{number: number, retry: boolean, held?: string}} */
      const requestBody = {
        number,
        retry: opts.retry,
        ...(heldRevision !== undefined ? { held: heldRevision } : {}),
      };
      const res = await deps.request("POST", ISSUE_REFRESH_ROUTE, {
        body: requestBody,
      });
      // Before what it brought is painted, which offers the reader's next ask.
      fetching = false;
      if (disposed) {
        return;
      }
      if (res.status >= 400) {
        refreshPending = false;
        readerRefresh = false;
        const code =
          res.body &&
          typeof res.body === "object" &&
          typeof (/** @type {Record<string, unknown>} */ (res.body).code) === "string"
            ? /** @type {string} */ (/** @type {Record<string, unknown>} */ (res.body).code)
            : null;
        error = refreshRefusedText("The refresh", code);
        errorFromRefresh = true;
        paint();
      } else {
        const answer =
          res.body && typeof res.body === "object"
            ? /** @type {Record<string, unknown>} */ (res.body)
            : null;
        const returnedIssue =
          answer?.issue && typeof answer.issue === "object"
            ? /** @type {IssueEnvelope} */ (answer.issue)
            : null;
        if (returnedIssue !== null) {
          const merged =
            returnedIssue.record_held === true && envelope?.record
              ? { ...returnedIssue, record: envelope.record }
              : returnedIssue;
          accept(merged);
          etag = null;
          if (merged.record !== null && merged.is_pull_request !== true && deps.savedData) {
            const prev = deps.keep?.get(number);
            deps.keep?.set(number, {
              envelope: merged,
              etag: null,
              verified: null,
              fetchedAt: deps.now(),
              timeline:
                prev?.timeline && prev.envelope.record_revision === merged.record_revision
                  ? prev.timeline
                  : null,
            });
          }
          // As a read's answer, it leaves no earlier read failure beside the issue it brought.
          error = null;
          errorFromRefresh = false;
          if (!merged.refreshing && answer?.refresh !== "started" && answer?.refresh !== "joined") {
            refreshPending = false;
            readerRefresh = false;
          }
          paint();
        } else {
          void poll();
        }
      }
    } catch {
      fetching = false;
      if (!disposed) {
        refreshPending = false;
        readerRefresh = false;
        error = "Could not start issue refresh.";
        errorFromRefresh = true;
        paint();
      }
    } finally {
      if (dirty && !paused && !disposed && !fetching && deps.isVisible()) {
        dirty = false;
        void poll();
      } else {
        schedulePoll();
      }
    }
  }

  function pumpMarkdown() {
    while (!disposed && mdInflight < ISSUE_MARKDOWN_CONCURRENCY && mdQueue.length > 0) {
      const part = /** @type {string} */ (mdQueue.shift());
      const env = envelope;
      const rev = env?.record_revision ?? null;
      const src = env?.source ?? null;
      const raw = issuePartText(env?.record ?? null, part);
      if (rev === null || raw === null) {
        mdPending.delete(part);
        continue;
      }
      const kept = renderedCache.lookup(src, "issue", number, part, raw);
      if (kept !== null) {
        mdPending.delete(part);
        mdDone.add(part);
        deps.renderMarkdown(part, kept, raw);
        continue;
      }
      mdInflight += 1;
      void deps
        .request("GET", `${ISSUE_MARKDOWN_ROUTE}?number=${number}&part=${encodeURIComponent(part)}`)
        .then((res) => {
          if (disposed || envelope?.record_revision !== rev) {
            return;
          }
          if (res.status === 200 && res.body && typeof res.body === "object") {
            const rendered = /** @type {Record<string, any>} */ (res.body);
            renderedCache.remember(src, "issue", number, part, raw, rendered);
            mdDone.add(part);
            deps.renderMarkdown(part, rendered, raw);
          } else {
            deps.textUnavailable?.(part, raw, "Could not render Markdown for this comment.");
          }
        })
        .catch(() => {
          if (!disposed && envelope?.record_revision === rev) {
            deps.textUnavailable?.(part, raw, "Could not render Markdown for this comment.");
          }
        })
        .finally(() => {
          mdInflight -= 1;
          mdPending.delete(part);
          pumpMarkdown();
        });
    }
  }

  /** @param {string} part */
  function requestMarkdown(part) {
    if (disposed || mdDone.has(part) || mdPending.has(part)) {
      return;
    }
    const raw = issuePartText(envelope?.record ?? null, part);
    if (raw === null) {
      return;
    }
    const kept = renderedCache.lookup(envelope?.source ?? null, "issue", number, part, raw);
    if (kept !== null) {
      mdDone.add(part);
      deps.renderMarkdown(part, kept, raw);
      return;
    }
    mdPending.add(part);
    mdQueue.push(part);
    pumpMarkdown();
  }

  /**
   * The repository's saved GitHub data was cleared: drop conditional tags, cancel any
   * in-flight read, and re-poll an active page (or mark a paused page dirty for resume).
   */
  function savedDataCleared() {
    if (disposed) {
      return;
    }
    deps.keep?.clear();
    clearPoll();
    clearAsk();
    inflight?.abort();
    inflight = null;
    etag = null;
    askedAt = null;
    labelsAsked = false;
    unanswered = 0;
    timelineRevision = null;
    timelineDueAt = Number.POSITIVE_INFINITY;
    if (paused || fetching) {
      dirty = true;
      return;
    }
    void poll();
  }

  const unsubscribeSavedData = deps.savedData?.subscribe(savedDataCleared) ?? (() => {});

  function isStaleByClock() {
    if (envelope === null) {
      return true;
    }
    const stamp = envelope.verified_at ?? envelope.fetched_at;
    if (typeof stamp !== "string" || stamp.length === 0) {
      return false;
    }
    const parsed = Date.parse(stamp);
    if (!Number.isFinite(parsed)) {
      return false;
    }
    return deps.now() - parsed >= envelope.fresh_for_s * 1000;
  }

  function pause() {
    if (disposed || paused) {
      return;
    }
    paused = true;
    clearPoll();
    clearAsk();
    inflight?.abort();
    inflight = null;
  }

  function resume() {
    if (disposed || !paused) {
      return;
    }
    paused = false;
    const needsPoll =
      dirty ||
      envelope === null ||
      envelope.state !== "current" ||
      envelope.refreshing ||
      refreshPending ||
      unanswered > 0 ||
      isStaleByClock();
    dirty = false;
    if (needsPoll && deps.isVisible() && !fetching) {
      void poll();
    } else {
      schedulePoll();
    }
  }

  /**
   * Read the issue from the start: the page opens, or its reader retries a read that failed.
   *
   * @param {{skipIfFresh?: boolean}} [startOpts]
   */
  function start(startOpts = {}) {
    error = null;
    errorFromRefresh = false;
    if (initialTimeline !== null) {
      const cachedTimeline = initialTimeline;
      initialTimeline = null;
      deps.renderTimeline?.(cachedTimeline);
    }
    if (envelope) {
      reportResponseBytes(deps.onRawPayloadBytes, envelope);
    }
    paint();
    if (
      startOpts.skipIfFresh === true &&
      envelope !== null &&
      envelope.state === "current" &&
      !envelope.refreshing &&
      !isStaleByClock()
    ) {
      schedulePoll();
      return;
    }
    void poll();
  }

  function refresh() {
    void askRefresh({ retry: true, held: false });
  }

  function onVisibility() {
    if (!disposed && !paused && deps.isVisible()) {
      if (!fetching) {
        void poll();
      }
    } else {
      clearPoll();
    }
  }

  /** The browser's network or Work offline changed: online wakes asks and events; offline cancels pending asks. */
  function onConnectivityChange() {
    if (disposed || paused) {
      return;
    }
    if (isOnline()) {
      if (!shouldPauseRefreshWatch(envelope?.last_refresh?.outcome ?? "")) {
        askedAt = null;
      }
      if (timelineDueAt !== Number.POSITIVE_INFINITY) {
        timelineDueAt = deps.now();
      }
      if (deps.isVisible() && !fetching) {
        void poll();
      }
      return;
    }
    clearAsk();
    paint();
  }

  function dispose() {
    if (disposed) {
      return;
    }
    disposed = true;
    unsubscribeSavedData();
    inflight?.abort();
    inflight = null;
    clearPoll();
    clearAsk();
  }

  return Object.freeze({
    start,
    poll,
    refresh,
    pause,
    resume,
    requestMarkdown,
    onVisibility,
    onConnectivityChange,
    snapshot: () => currentModel(),
    dispose,
  });
}

/**
 * How the page sends each request of its controller, whose deadline ends the request
 * itself, its body included: one never answered to the end is one that failed, not a wait
 * without end for what the controller does next.
 *
 * @param {Pick<MetabrowserPublicSdk, "errors">} mb
 * @param {AbortSignal} owner Ends the requests that name no signal of their own.
 * @returns {Parameters<typeof createIssueController>[0]["request"]}
 */
export function issueRequest(mb, owner) {
  return (method, route, options = {}) => {
    /** @type {Record<string, string>} */
    const headers = {};
    if (options.etag) {
      headers["If-None-Match"] = options.etag;
    }
    if (method === "POST") {
      headers["Content-Type"] = "application/json";
      headers["X-Metabrowser-Same-Origin"] = "1";
    }
    return mb.errors.withRequestDeadline(
      async (signal) => {
        const response = await fetch(route, {
          method,
          headers,
          body: method === "POST" ? JSON.stringify(options.body ?? {}) : undefined,
          signal,
        });
        const body = response.status === 304 ? null : await response.json().catch(() => null);
        return {
          status: routeStatus(response, body),
          etag: response.headers.get("etag"),
          verified: response.headers.get(VERIFIED_HEADER),
          body,
        };
      },
      { owner: options.signal ?? owner, timeoutMs: RECORD_RESPONSE_TIMEOUT_MS },
    );
  };
}

/**
 * Mount the `/issue/<n>` page into *container*. Browser only.
 *
 * @param {HTMLElement} container
 * @param {MetabrowserPublicRenderContext} ctx
 * @param {MetabrowserPublicSdk} mb
 */
export function mountIssuePage(container, ctx, mb) {
  const number = typeof ctx.number === "number" ? ctx.number : 0;
  const listening = new AbortController();
  const { signal } = listening;
  let sessionAbort = new AbortController();
  let suspended = false;
  let disposed = false;

  container.classList.add("github-pull", "github-issue-page");
  const {
    header,
    meta,
    labels: { row: labelsRow, list: labelList },
    status: statusRow,
    comments: commentsRow,
  } = pageHeaderParts();
  const { row: stateRow, primary: statePrimary, details: stateDetails } = meta;
  const metaStrut = rowStrut();

  const eyebrow = detailEyebrow({ entity: "issue", mb, signal });
  const counterpartCorner = h("span", { class: "view-header-end", "data-counterpart": "" });
  const titleActions = h("div", { class: "github-pull-title-actions" }, [counterpartCorner]);
  // One title-row wrapper for the page's lifetime so header repaints update children in place
  // without detaching `counterpartCorner` (dropping focus or closing its menu), matching `pull-page.js`.
  const titleRow = h("div", { class: "github-pull-title-row" });
  const body = h("div", { class: "github-pull-body github-detail-main page-reading-column" });
  const railSlot = h("div", { class: "github-rail-slot page-reading-column", hidden: "" });
  const layout = h("div", { class: "github-detail-layout" }, [body, railSlot]);
  const shell = h("div", { class: "github-detail-shell" }, [layout]);
  const live = h("span", { class: "sr-only", "aria-live": "polite" });
  const refreshProgress =
    typeof mb.createLoadingProgress === "function"
      ? mb.createLoadingProgress("updating", "Refreshing issue")
      : null;

  container.replaceChildren(eyebrow.element, header, shell, live);

  /** @type {IssueModel | null} */
  let shown = null;
  /** @type {import("./conversation-view.js").UnifiedTimelineProjection | null} */
  let timelineProjection = null;
  let redirected = false;
  let settledReady = false;
  const pageWarmup = /** @type {{
    resumeWhenIdle?: () => void,
    generation?: () => number,
  } | null | undefined} */ (/** @type {any} */ (mb)?.warmup);
  const mountWarmupGen = pageWarmup?.generation?.();
  /** @type {() => void} */
  let resolveReady = () => {};
  const ready = new Promise((resolve) => {
    resolveReady = () => {
      if (!settledReady) {
        settledReady = true;
        if (
          typeof pageWarmup?.resumeWhenIdle === "function" &&
          (mountWarmupGen === undefined ||
            typeof pageWarmup?.generation !== "function" ||
            pageWarmup.generation() === mountWarmupGen)
        ) {
          pageWarmup.resumeWhenIdle();
        }
        resolve(undefined);
      }
    };
  });

  /** @type {{state: import("./issue-state.js").IssueDisplayState, title: string} | null | undefined} */
  let coldSeed;
  /** @type {boolean | null} */
  let coldHeld = null;
  /** @type {string | null} */
  let mountedCounterpartPath = null;
  /** @type {string | null} */
  let lastHeaderKey = null;
  /** @type {string | null} */
  let lastBodyKey = null;
  /** @type {string | null} */
  let lastBodyRevision = null;
  /** @type {import("./conversation-view.js").UnifiedTimelineProjection | null} */
  let lastBodyTimeline = null;
  /** @type {{key: string, node: HTMLElement | null}} */
  let railCache = { key: "", node: null };

  /** @type {Map<string, HTMLElement>} */
  const textSlots = new Map();
  /** @type {Map<Element, {article: HTMLElement, suspend(): void, resume(): void, dispose(): void}>} */
  const textDiagrams = new Map();
  /** @type {Map<Element, Element>} */
  const textPreviews = new Map();
  /** @type {Promise<void> | null} */
  let documentStyles = null;
  /** @type {MetabrowserRepositoryLinksRuntime | null} */
  let repositoryLinks = repositoryLinksAnswer ?? null;

  const repositoryLinksReady = (
    mb.repository ? mb.loadRepositoryLinks() : Promise.resolve(null)
  ).then((links) => {
    repositoryLinksAnswer = links;
    repositoryLinks = links;
  });

  /** @type {Promise<MetabrowserInertHtmlRuntime | null>} */
  const inertReady = Promise.all([mb.ensureAsset("inert-html"), repositoryLinksReady])
    .then(() => window.MetabrowserInertHtml ?? null)
    .catch(() => null);

  /**
   * Look up a cached catalog summary for *number* so cold open paints the real title
   * and state glyph immediately while the full record fetches.
   *
   * @param {string | null} source
   * @returns {{state: import("./issue-state.js").IssueDisplayState, title: string} | null}
   */
  function resolveColdSeed(source) {
    if (coldSeed !== undefined) {
      return coldSeed;
    }
    const obj = mb.objects?.get?.({ type: "issue", id: String(number) });
    if (obj && typeof obj.title === "string" && obj.title.trim() !== "") {
      coldSeed = {
        state: displayIssueState(obj),
        title: obj.title,
      };
      return coldSeed;
    }
    const listed = listedIssueState(source, number) ?? listedIssueAnywhere(number);
    if (listed && typeof listed.title === "string" && listed.title.trim() !== "") {
      coldSeed = {
        state: listed.state,
        title: listed.title,
      };
      return coldSeed;
    }
    coldSeed = null;
    return null;
  }

  /** @param {string} href @param {{replace?: boolean}} [options] */
  function openRoute(href, options = {}) {
    const safe = safeInternalHref(href);
    if (safe === null) {
      return;
    }
    const replace = options?.replace === true;
    const hashIdx = safe.indexOf("#");
    if (hashIdx >= 0 && safe.slice(0, hashIdx) === window.location.pathname) {
      const historyMethod = replace ? "replaceState" : "pushState";
      window.history?.[historyMethod]?.(window.history.state, "", safe);
      scrollToCommentFragment(body, mb, sessionAbort.signal);
      return;
    }
    if (
      typeof mb.navigation?.openRoute === "function" &&
      mb.navigation.openRoute(safe, replace ? { replace: true } : undefined) === true
    ) {
      return;
    }
    if (replace && typeof window.location?.replace === "function") {
      window.location.replace(safe);
    } else {
      window.location.assign(safe);
    }
  }

  /** @param {string} anchorId */
  function onCommentAnchorClick(anchorId) {
    window.history?.replaceState?.(window.history.state, "", `#${anchorId}`);
    scrollToCommentFragment(body, mb, sessionAbort.signal);
  }

  function scrollToIssueConversation() {
    const firstComment =
      body.querySelector('[id^="issuecomment-"]') ?? body.firstElementChild ?? body;
    scrollToConversationTarget(firstComment);
  }

  /** @param {Parameters<MetabrowserPublicSdk["loadKpressAssets"]>[0]} assets */
  function ensureStyles(assets) {
    if (documentStyles === null && assets) {
      documentStyles = mb.loadKpressAssets(assets).then(
        () => {
          kpressStylesSettled = true;
        },
        (err) => {
          console.warn("metabrowser github: issue text styles did not load", err);
        },
      );
    }
    return documentStyles ?? Promise.resolve();
  }

  function disposeAllDiagrams() {
    for (const diagram of textDiagrams.values()) {
      diagram.dispose();
    }
    textDiagrams.clear();
  }

  /** @param {Element} slot */
  function disposeSlotPreviews(slot) {
    const prev = textPreviews.get(slot);
    if (prev !== undefined) {
      mb.disposePreviews?.(prev);
      textPreviews.delete(slot);
    }
  }

  function disposeAllPreviews() {
    for (const prose of textPreviews.values()) {
      mb.disposePreviews?.(prose);
    }
    textPreviews.clear();
  }

  /**
   * @param {Element} slot
   * @param {HTMLElement} article
   */
  function drawDiagrams(slot, article) {
    textDiagrams.get(slot)?.dispose();
    textDiagrams.delete(slot);
    if (article.querySelector(TEXT_DIAGRAM) === null) {
      return;
    }
    let gone = false;
    /** @type {{dispose(): void, suspend?: () => void, resume?: () => void} | null} */
    let drawn = null;
    textDiagrams.set(slot, {
      article,
      suspend() {
        if (!gone) {
          drawn?.suspend?.();
        }
      },
      resume() {
        if (!gone) {
          drawn?.resume?.();
        }
      },
      dispose() {
        gone = true;
        drawn?.dispose();
        drawn = null;
      },
    });
    void mb.plugins
      .load("markdown")
      .then((markdown) => {
        if (!gone && !signal.aborted) {
          drawn =
            /** @type {{dispose(): void, suspend?: () => void, resume?: () => void} | null} */ (
              markdown.drawDiagrams(article, { isolated: true })
            );
          if (suspended) {
            drawn?.suspend?.();
          }
        }
      })
      .catch(() => {});
  }

  /**
   * @param {string} part
   * @param {Record<string, any>} rendered
   * @param {string} rawText
   */
  function paintMarkdownPart(part, rendered, rawText) {
    const slot = textSlots.get(part);
    if (!slot || signal.aborted) {
      return;
    }
    void Promise.all([inertReady, ensureStyles(rendered.assets)]).then(([inert]) => {
      if (signal.aborted || !inert || textSlots.get(part) !== slot) {
        return;
      }
      const base = shown?.issue?.htmlUrl ?? "https://github.com/";
      const prose = inert.kpressProse(
        inert.sanitizeHtml(String(rendered.html), base, true),
        document,
      );
      disposeSlotPreviews(slot);
      repositoryLinks?.enhance(prose, mb, {
        text: { head: null },
        open: (target) => {
          if (target.kind === "route") {
            openRoute(target.href);
            return true;
          }
          return false;
        },
      });
      textPreviews.set(slot, prose);
      const article = h("article", { class: "kpress kpress-inert" }, [prose]);
      drawDiagrams(slot, article);
      slot.replaceChildren(h("div", { class: "metabrowser-kpress-host" }, [article]));
      slot.dataset.rendered = "1";
    });
    if (!kpressStylesSettled && rawText.trim() === "") {
      slot.replaceChildren(h("p", { class: "github-pull-quiet" }, ["No description provided."]));
    }
  }

  /**
   * @param {string} part
   * @param {string} rawText
   * @param {boolean} truncated
   * @param {Map<string, HTMLElement> | null} reusableSlots
   * @param {Map<string, HTMLElement>} nextSlots
   */
  function makeTextSlot(part, rawText, truncated, reusableSlots, nextSlots) {
    const reused = reusableSlots?.get(part);
    if (reused) {
      nextSlots.set(part, reused);
      return reused;
    }
    // Every issue description and comment is chrome prose, so it reads in sans even under
    // the serif reading font (docs/design-system.md, "Serif Is for Documents").
    const slot = h("div", { class: "github-pull-text chrome-prose", "data-part": part });
    if (rawText.trim() === "") {
      slot.append(
        h("p", { class: "github-pull-quiet" }, [
          part === "body" ? "No description provided." : "No comment text.",
        ]),
      );
    } else {
      const kept = renderedCache.lookup(shown?.source ?? null, "issue", number, part, rawText);
      if (kept !== null) {
        nextSlots.set(part, slot);
        textSlots.set(part, slot);
        paintMarkdownPart(part, kept, rawText);
      } else {
        slot.append(h("div", { class: "github-pull-plain" }, [rawText]));
        nextSlots.set(part, slot);
        textSlots.set(part, slot);
        controller.requestMarkdown(part);
      }
    }
    if (truncated) {
      slot.append(notice("warning", ["This text was cut at the local size limit."]));
    }
    nextSlots.set(part, slot);
    return slot;
  }

  /**
   * The end of the status line, with the button that does what *remedy* names, if anything.
   *
   * @param {IssueModel["remedy"]} remedy
   * @param {string} askLabel What asking GitHub is called there.
   */
  function remedyEnd(remedy, askLabel) {
    const end = statusLine.end();
    if (remedy !== null) {
      const button = statusLine.action(remedy === "read" ? "Retry" : askLabel);
      const act = remedy === "read" ? controller.start : controller.refresh;
      button.addEventListener("click", () => act(), { signal });
      end.append(button);
    }
    return end;
  }

  /**
   * Breathe the existing factual age line while a refresh runs, or mount the delayed
   * neutral spinner in the note slot when no age exists yet.
   *
   * @param {IssueModel} model
   */
  function paintRefreshing(model) {
    const busy = model.issue !== null && model.refreshing && !model.failureHold;
    const hasAge = busy && model.freshness !== null;
    meta.line.classList.toggle("mb-refreshing", hasAge);
    if (hasAge) {
      meta.line.setAttribute("aria-busy", "true");
    } else {
      meta.line.removeAttribute("aria-busy");
    }
    if (busy && !hasAge && refreshProgress !== null) {
      meta.note.hidden = false;
      meta.sep.hidden = false;
      if (refreshProgress.parentNode !== meta.note) {
        meta.note.append(refreshProgress);
      }
    } else {
      refreshProgress?.remove();
    }
  }

  /** @param {IssueModel} model */
  function paintHeader(model) {
    const repo = repoNameFromSource(model.source);
    if (repo !== null) {
      eyebrow.setRepo(repo);
    }
    const pathname = window.location.pathname;
    if (typeof mb.mountCounterpart === "function" && pathname !== mountedCounterpartPath) {
      mountedCounterpartPath = pathname;
      void mb.mountCounterpart(counterpartCorner, pathname);
    }
    const isColdWaiting =
      !model.issue &&
      (model.status === "loading" || model.status === "pending" || model.refreshing);
    if (coldHeld === null) {
      coldHeld = isColdWaiting;
    } else if (!isColdWaiting) {
      coldHeld = false;
    }
    header.classList.toggle("github-pull-cold", coldHeld);

    if (!model.issue) {
      const seed = resolveColdSeed(model.source);
      const coldKey = JSON.stringify([
        "cold",
        seed?.state ?? null,
        seed?.title ?? null,
        model.status,
        model.hasIssuesEnabled,
        model.isPullRequest,
        model.remedy,
        model.failure,
        model.message,
        model.freshness,
      ]);
      if (coldKey !== lastHeaderKey) {
        lastHeaderKey = coldKey;
        const heading =
          seed !== null
            ? titleHeading(
                issueStateIcon(seed.state, { named: true }),
                mb.titleNodes(seed.title),
                model.number,
              ).heading
            : h("h1", { class: "page-heading github-pull-title" }, [`Issue #${model.number}`]);
        const end = remedyEnd(model.remedy, "Fetch issue");
        const msgText = model.failure ?? model.message;
        placeChildren(statusRow, [
          ...(msgText
            ? [model.failure ? statusLine.failure(msgText, signal) : statusLine.message(msgText)]
            : []),
          end,
        ]);
        statusLine.failed(statusRow, Boolean(model.failure));
        statusRow.hidden = !msgText && model.remedy === null;
        showNote(meta, model.freshness, { sized: false, after: false });
        placeChildren(stateDetails, []);
        stateDetails.hidden = true;
        statePrimary.hidden = true;
        placeChildren(statePrimary, [stateDetails]);
        placeChildren(stateRow, [meta.lead, metaStrut]);
        placeChildren(titleRow, [titleActions, heading]);
        /** @type {HTMLElement[]} */
        const parts = [titleRow, stateRow];
        if (seed !== null) {
          placeChildren(labelList, [issueStateBadge(seed.state, ISSUE_STATES[seed.state].label)]);
          placeChildren(commentsRow, []);
          parts.push(labelsRow, commentsRow);
        } else if (
          model.status !== "unavailable" &&
          model.hasIssuesEnabled &&
          !model.isPullRequest
        ) {
          placeChildren(labelList, []);
          placeChildren(commentsRow, []);
          parts.push(labelsRow, commentsRow);
        }
        if (!statusRow.hidden) {
          parts.push(statusRow);
        }
        placeChildren(header, parts);
      } else {
        showNote(meta, model.freshness, { sized: false, after: false });
      }
      paintRefreshing(model);
      return;
    }

    const issue = model.issue;
    showNote(meta, model.failureHold ? model.failure : model.freshness, {
      sized: !model.failureHold,
      after: true,
    });
    paintRefreshing(model);
    retellAges(mb, header);

    const headerKey = JSON.stringify([
      "issue",
      issue.displayState,
      issue.title,
      issue.number,
      issue.author,
      issue.avatar,
      issue.createdAt,
      issue.updatedAt,
      issue.closedAt,
      issue.commentsCount,
      issue.issueType,
      issue.labels,
      model.remedy,
      model.failureHold,
      model.failure,
      model.message,
    ]);
    if (headerKey === lastHeaderKey) {
      return;
    }
    lastHeaderKey = headerKey;

    const { heading } = titleHeading(
      issueStateIcon(issue.displayState, { named: true }),
      mb.titleNodes(issue.title),
      issue.number,
    );

    // Tier 2: `<avatar> author opened 2d ago [· updated/closed ...]`
    // Comments live on their own dark-font row (`commentsRow`) below badges/labels (`mb-2zzb`).
    const commentLink = createDetailCommentAnchor(issue.commentsCount, {
      doc: document,
      mb,
      href: `/issue/${issue.number}#conversation`,
      onActivate: scrollToIssueConversation,
      signal,
    });
    /** @type {Array<Node | string>} */
    const ages = [];
    if (issue.createdAt) {
      placeChildren(stateDetails, [
        authorLabel(mb, issue.author, issue.avatar, "", { loading: "eager" }),
      ]);
      ages.push(" opened ", pullAge(mb, issue.createdAt));
    } else {
      placeChildren(
        stateDetails,
        actorSentence(
          [{ login: issue.author, avatar: issue.avatar }],
          (actor) => authorLabel(mb, actor.login, actor.avatar, "", { loading: "eager" }),
          actionText("opened this issue", true),
        ),
      );
    }
    if (issue.closedAt) {
      ages.push(" · closed ", pullAge(mb, issue.closedAt));
    } else if (issue.updatedAt && issue.updatedAt !== issue.createdAt) {
      ages.push(" · updated ", pullAge(mb, issue.updatedAt));
    }
    statePrimary.hidden = false;
    stateDetails.hidden = false;
    placeChildren(statePrimary, [stateDetails, ...agesLine(ages)]);
    placeChildren(stateRow, [meta.lead, metaStrut]);
    placeChildren(commentsRow, [commentLink]);

    // Tier 3: unified wrapping row of state badge, issue type (when present), and all labels.
    placeChildren(labelList, [
      issueStateBadge(issue.displayState, issue.stateLabel),
      ...(issue.issueType ? [issueTypeBadge(issue.issueType)] : []),
      ...issue.labels.map((lbl) => labelChip(lbl)),
    ]);

    const end = remedyEnd(model.remedy, "Retry");
    const statusMsg = !model.failureHold ? (model.failure ?? model.message) : model.message;
    placeChildren(statusRow, [
      ...(statusMsg
        ? [
            model.failure && !model.failureHold
              ? statusLine.failure(statusMsg, signal)
              : statusLine.message(statusMsg),
          ]
        : []),
      end,
    ]);
    statusLine.failed(statusRow, Boolean(model.failure && !model.failureHold));
    statusRow.hidden = !statusMsg && end.childNodes.length === 0;

    placeChildren(titleRow, [titleActions, heading]);
    /** @type {HTMLElement[]} */
    const headerChildren = [titleRow, stateRow, labelsRow, commentsRow];
    if (!statusRow.hidden) {
      headerChildren.push(statusRow);
    }
    placeChildren(header, headerChildren);
  }

  /** @param {IssueModel} model */
  function paintRail(model) {
    if (!model.issue) {
      railSlot.hidden = true;
      if (railSlot.firstChild !== null) {
        railSlot.replaceChildren();
      }
      railCache = { key: "", node: null };
      return;
    }
    const issue = model.issue;
    /** @type {import("./metadata-rail.js").MetadataRailInput} */
    const railInput = {
      kind: "issue",
      assignees: issue.assignees,
      issueType: issue.issueType,
      milestone: issue.milestone,
      parentIssue: issue.parentIssue,
      subIssues: issue.subIssues,
      subIssuesSummary: issue.subIssuesSummary,
      development: issue.linkedPrs,
      participants: issue.participants,
      locked: issue.locked,
      activeLockReason: issue.activeLockReason,
    };
    const railKey = JSON.stringify(railInput);
    if (railCache.key !== railKey) {
      railCache = {
        key: railKey,
        node: renderMetadataRail(railInput, { mb, onOpenRoute: openRoute }),
      };
    }
    const railNode = railCache.node;
    if (railNode === null) {
      railSlot.hidden = true;
      if (railSlot.firstChild !== null) {
        railSlot.replaceChildren();
      }
      return;
    }
    railSlot.hidden = false;
    if (railSlot.firstChild !== railNode) {
      railSlot.replaceChildren(railNode);
    }
  }

  /** @param {IssueModel} model */
  function paintBody(model) {
    if (!model.issue) {
      const loading = model.status === "loading" || model.status === "pending" || model.refreshing;
      const emptyKey = loading ? "empty:loading" : "empty:idle";
      if (lastBodyKey !== emptyKey) {
        disposeAllDiagrams();
        disposeAllPreviews();
        textSlots.clear();
        lastBodyKey = emptyKey;
        lastBodyRevision = null;
        lastBodyTimeline = null;
        if (loading) {
          body.replaceChildren(pendingSection({ "aria-label": "Loading issue" }));
        } else {
          body.replaceChildren();
        }
      }
      paintRail(model);
      return;
    }

    const issue = model.issue;
    const labelsKey = JSON.stringify([...model.knownLabels.entries()]);
    const notesKey = JSON.stringify(model.notes);
    const bodyKey = `${model.recordRevision ?? ""}\0${labelsKey}\0${notesKey}`;
    if (bodyKey === lastBodyKey && timelineProjection === lastBodyTimeline) {
      retellAges(mb, body);
      paintRail(model);
      return;
    }

    const sameRevision = model.recordRevision !== null && model.recordRevision === lastBodyRevision;
    const reusableSlots = sameRevision ? new Map(textSlots) : null;
    if (!sameRevision) {
      disposeAllDiagrams();
      disposeAllPreviews();
    }
    /** @type {Map<string, HTMLElement>} */
    const nextSlots = new Map();
    textSlots.clear();
    if (reusableSlots !== null) {
      for (const [part, slot] of reusableSlots) {
        textSlots.set(part, slot);
      }
    }

    /** @type {HTMLElement[]} */
    const cards = [];

    const descCard = buildConversationCard({
      kind: "description",
      author: issue.author,
      avatar: issue.avatar,
      association: issue.authorAssociation,
      isBot: issue.authorIsBot,
      verb: "opened",
      at: issue.createdAt || null,
      editedAt: timelineProjection?.descriptionEditedAt ?? issue.lastEditedAt,
      reactions: issue.reactions,
      bodyNode: makeTextSlot("body", issue.body, issue.bodyTruncated, reusableSlots, nextSlots),
      mb,
    });
    cards.push(descCard);

    /** @type {Map<string, HTMLElement>} */
    const commentCards = new Map();
    for (const comment of model.comments) {
      const metaInfo = timelineProjection?.commentMeta?.[`comment:${comment.id}`];
      const card = buildConversationCard({
        kind: "comment",
        anchorId: `issuecomment-${comment.id}`,
        author: comment.author,
        avatar: comment.avatar,
        association: comment.authorAssociation,
        isBot: comment.authorIsBot,
        isOriginalAuthor: comment.author === issue.author,
        verb: "commented",
        at: comment.at || null,
        editedAt: metaInfo?.last_edited_at ?? comment.lastEditedAt,
        reactions: comment.reactions,
        isMinimized: metaInfo?.is_minimized ?? comment.isMinimized,
        minimizedReason: metaInfo?.minimized_reason ?? comment.minimizedReason,
        bodyNode: makeTextSlot(
          comment.part,
          comment.text,
          comment.truncated,
          reusableSlots,
          nextSlots,
        ),
        onAnchorClick: onCommentAnchorClick,
        mb,
      });
      commentCards.set(comment.id, card);
    }

    // Reconcile active textSlots and dispose any Mermaid diagrams whose slot was dropped.
    textSlots.clear();
    /** @type {Set<Element>} */
    const keptSlotNodes = new Set();
    for (const [part, slot] of nextSlots) {
      textSlots.set(part, slot);
      keptSlotNodes.add(slot);
    }
    for (const [slot, diagram] of [...textDiagrams.entries()]) {
      if (!keptSlotNodes.has(slot)) {
        diagram.dispose();
        textDiagrams.delete(slot);
      }
    }
    for (const slot of [...textPreviews.keys()]) {
      if (!keptSlotNodes.has(slot)) {
        disposeSlotPreviews(slot);
      }
    }

    const sameRepo = mb.repository ? `${mb.repository.owner}/${mb.repository.name}` : null;
    if (timelineProjection && timelineProjection.events.length > 0) {
      /** @type {Set<string>} */
      const placedComments = new Set();
      for (const ev of timelineProjection.events) {
        if (ev.kind === "comment" && ev.id) {
          const card = commentCards.get(ev.id);
          if (card) {
            cards.push(card);
            placedComments.add(ev.id);
          }
          continue;
        }
        const row = renderTimelineEventRow(ev, {
          mb,
          knownLabels: model.knownLabels,
          onOpenRoute: openRoute,
          sameRepo,
        });
        if (row) {
          cards.push(row);
        }
      }
      for (const [id, card] of commentCards) {
        if (!placedComments.has(id)) {
          cards.push(card);
        }
      }
    } else {
      for (const card of commentCards.values()) {
        cards.push(card);
      }
    }

    for (const note of model.notes) {
      cards.push(notice("warning", [note]));
    }

    lastBodyKey = bodyKey;
    lastBodyRevision = model.recordRevision;
    lastBodyTimeline = timelineProjection;
    body.replaceChildren(...cards);
    retellAges(mb, body);
    scrollToCommentFragment(body, mb, sessionAbort.signal);
    paintRail(model);
  }

  issueKeep.bindSavedData(mb.savedGitHubData);
  const initialKept = issueKeep.get(number) ?? null;
  const baseRequest = issueRequest(mb, signal);
  const expectedIssueRoute = `${ISSUE_ROUTE}?number=${encodeURIComponent(String(number))}`;

  const controller = createIssueController(
    {
      savedData: mb.savedGitHubData,
      onRawPayloadBytes: ctx.onRawPayloadBytes,
      keep: issueKeep,
      request(method, route, options = {}) {
        if (method === "GET" && route === expectedIssueRoute && !options.etag) {
          const joined = joinInflightIssue(number, options.signal ?? signal);
          if (joined !== null) {
            return joined.then((result) =>
              result !== null ? result : baseRequest(method, route, options),
            );
          }
        }
        return baseRequest(method, route, options);
      },
      schedule: (cb, ms) => window.setTimeout(cb, ms),
      cancel: (handle) => window.clearTimeout(/** @type {number} */ (handle)),
      now: () => Date.now(),
      isVisible: () => !suspended && document.visibilityState === "visible",
      isOnline: () =>
        navigator.onLine !== false &&
        /** @type {{ __mbManualOffline?: boolean }} */ (window).__mbManualOffline !== true,
      render(model) {
        shown = model;
        if (model.isPullRequest && model.redirectTo && !redirected && !suspended && !disposed) {
          redirected = true;
          const hash =
            typeof window !== "undefined" &&
            typeof window.location?.hash === "string" &&
            window.location.hash.startsWith("#") &&
            !model.redirectTo.includes("#")
              ? window.location.hash
              : "";
          const candidate = `${model.redirectTo}${hash}`;
          const target =
            hash && safeInternalHref(candidate) !== null ? candidate : model.redirectTo;
          // Redirect before resolving readiness so the shell's replace-route call
          // invalidates this page's claim synchronously and issue-route never commits
          // or retains an empty redirected surface in the surface store.
          try {
            openRoute(target, { replace: true });
          } finally {
            resolveReady();
          }
          return;
        }
        paintHeader(model);
        paintBody(model);
        if (model.status !== "loading") {
          resolveReady();
        }
      },
      renderMarkdown(part, rendered, rawText) {
        paintMarkdownPart(part, rendered, rawText);
      },
      renderTimeline(projection) {
        timelineProjection = projection;
        if (shown) {
          paintBody(shown);
        }
      },
      textUnavailable(part, _raw, note) {
        const slot = textSlots.get(part);
        if (slot && note) {
          slot.append(notice("warning", [note]));
        }
      },
    },
    { number, initial: initialKept },
  );

  function attachSessionListeners() {
    const sessionSignal = sessionAbort.signal;
    document.addEventListener("visibilitychange", () => controller.onVisibility(), {
      signal: sessionSignal,
    });
    const handleIssueConnectivity = () => {
      controller.onConnectivityChange();
    };
    window.addEventListener("online", handleIssueConnectivity, { signal: sessionSignal });
    window.addEventListener("offline", handleIssueConnectivity, { signal: sessionSignal });
    window.addEventListener("metabrowser:connectivity", handleIssueConnectivity, {
      signal: sessionSignal,
    });
    window.addEventListener(
      "hashchange",
      () => {
        scrollToCommentFragment(body, mb, sessionAbort.signal);
      },
      { signal: sessionSignal },
    );
  }

  attachSessionListeners();
  controller.start({ skipIfFresh: true });

  function suspend() {
    if (suspended || disposed) {
      return;
    }
    suspended = true;
    sessionAbort.abort();
    for (const diagram of textDiagrams.values()) {
      diagram.suspend?.();
    }
    controller.pause();
  }

  /** @param {{themeEpochChanged?: boolean, fontEpochChanged?: boolean, reason?: string}} [resumeCtx] */
  function resume(resumeCtx) {
    if (!suspended || disposed) {
      return;
    }
    suspended = false;
    sessionAbort = new AbortController();
    attachSessionListeners();
    retellAges(mb, header);
    retellAges(mb, body);
    if (resumeCtx?.themeEpochChanged) {
      const entries = [...textDiagrams.entries()];
      disposeAllDiagrams();
      for (const [slot, entry] of entries) {
        drawDiagrams(slot, entry.article);
      }
      if (
        typeof body.querySelector === "function" &&
        body.querySelector(".kpress-math-render") !== null
      ) {
        void mb.kpressInitMath?.(body, { force: true });
      }
    } else {
      for (const diagram of textDiagrams.values()) {
        diagram.resume?.();
      }
    }
    if (typeof window !== "undefined" && window.location?.hash) {
      scrollToCommentFragment(body, mb, sessionAbort.signal);
    }
    controller.resume();
  }

  return {
    ready,
    suspend,
    resume,
    activate() {
      scrollToCommentFragment(body, mb, sessionAbort.signal);
    },
    refresh() {
      controller.refresh();
    },
    cancelPending() {
      resolveReady();
      sessionAbort.abort();
      listening.abort();
      controller.dispose();
    },
    dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      resolveReady();
      sessionAbort.abort();
      listening.abort();
      controller.dispose();
      disposeAllDiagrams();
      disposeAllPreviews();
    },
  };
}
