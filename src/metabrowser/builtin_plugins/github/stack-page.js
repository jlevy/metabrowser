// A native stack's page at /stack/<n>: the whole stack as one comparison.
//
// The stack route (`GET stack`, pull_stack.py) answers the stack's members and its combined
// comparison: from the bottom member's merge base to the top member's head, restricted to
// the files some layer changes. The page is a pull request's page made of the same parts
// (docs/design-system.md, "Stacks" and "Page Headers"): a header, a tab bar, and a body.
//
// The header is a page header, in a pull request's order: the Layers glyph in the state
// icon's slot, "Stack", and the number, with the View on GitHub button beside it (the
// SDK's `mountCounterpart`, which asks the server where `/stack/<n>` goes: GitHub's page of
// the whole stack); the members as a stack, top first, each the stack menu's member row
// (stack-member-row.js), in a card; the merge the stack makes, the top member's head → the
// base; boxed notices while the page has something to say; the size line, "1 file
// changed"; and the Diff summary as the last line, drawn from the comparison the page shows,
// closed, as a pull request's page draws its own. The header, its title,
// its numbered controls, and its pending placeholders are built with the pull request
// page's own builders (`pageHeaderParts`, `titleHeading`,
// `numberHeaderControls`, `summaryPlaceholders`), so they are a pull request's by
// construction. Every row but the notices is decided at first paint (`stackHeader`):
// the members come from the shared stack snapshot (pull-stacks.js) before the stack's own
// answer, and the size line and the summary hold the shell's pending placeholder until
// theirs, so nothing under the title moves as the answer lands.
//
// Its tabs are a pull request's Guided Review, Docs, and Changes, with Guided Review only
// when a member's description carries the stack's guide; Conversation and Checks are each
// member's own, and the list of files is the header's Diff summary, as on a pull request's:
//
// - **Guided Review** (`/stack/<n>/guided`), the front page when the stack has a guide: the
//   guide's steps (guided-review.js), read against the stack's comparison
//   (`guided-review?stack=`), opening on its first step, since no member's description
//   introduces the stack.
// - **Docs** (`/stack/<n>/docs`): the documents alone, drawn as a pull request's Docs draws
//   them (`DOCS_DRAWING`, diff-drawing.js).
// - **Changes** (`/stack/<n>/changes[/<path>]`), the front page otherwise: every file, as a
//   pull request's Changes.
//
// Docs and Changes draw the combined diff exactly as a pull request's tabs draw its own:
// the same drawings, and the same hold (`holdDiff`), out of sight until the first screen's
// Markdown waits no more, at most `CHANGES_FIRST_SCREEN_MS`, so the first screen the reader
// sees is the one that stays.
//
// The page reads the stack route on a poll, as a pull request's page reads its own, while
// it is in sight. It asks `pull-refresh` for each member the answer names as pending, a
// member with no record as the reader's own open of it, and asks again, later each time,
// for one whose ask the server refused or that did not reach it (`refreshAsks`,
// `askAnswered`). A member whose fetch ended without a usable record is named, with a
// Retry (`asksAfterRead`). While it is open it sends the top member's automatic ask, which
// keeps the repository's list probed so that the catalog keeps reporting every member's
// head (docs/project/specs/done/plan-2026-11-24-stack-review.md, "Staying Current").
//
// A comparison follows the stack automatically through the SDK's `resolveLiveComparison`
// (`answerAction`), matching single-PR Changes (`filesAction` in pull-page.js). One the
// reader would see no difference in, the same two commits and the same files, stays drawn
// while the server still retains it (`since` / `pull_stack_retained.py`). While a member it
// waits on is actively fetching and the drawn pair is still retained, the new comparison is
// held briefly so the page does not repaint twice mid-refresh; once settled (or if the drawn
// pair was evicted), it is adopted automatically with a quiet note naming what changed
// (`changeText`) and a link back to the earlier comparison when retained. Only when the
// reader explicitly clicks "Show earlier comparison" (`pinned: true`) does `answerAction`
// return `"offer"` with "Show the new comparison".
// `bodyPlan` decides what the body does with each answer, and a file is scrolled to once,
// when the reader opens it, never again by a later answer. Guided Review stays with it
// (`guideShown`): the guide is read again when the comparison updates, or when the
// description that carries it changes.
//
// tests/dom/github-stack-page-session.js runs the pure parts and the controller here from
// the command line.

import { comparisonKey, documentComparisons } from "./comparison-prefetch.js";
import { refreshFailureText } from "./copy.js";
import { CHANGES_DRAWING, citedPullComparison, DOCS_DRAWING, DOCS_GROUP } from "./diff-drawing.js";
import { GUIDE_DOCUMENT_HOLD_MS, guideAsks, guideReads } from "./guide-reads.js";
import { browserRequests, createOperationalRequests } from "./operational-requests.js";
import {
  actionText,
  actorSentence,
  agesLine,
  attachTabKeys,
  authorLabel,
  CHANGES_FIRST_SCREEN_MS,
  changedPaths,
  changesDocuments,
  describeLabel,
  detailEyebrow,
  FAST_POLL_MS,
  h,
  headerSentence,
  holdDiff,
  isPlainClick,
  keepPlace,
  labelChip,
  manifestFiles,
  noFiles,
  numberHeaderControls,
  offlineFetchNote,
  PREFETCH_IDLE_TIMEOUT_MS,
  pageHeaderParts,
  paintSizeLine,
  pullAge,
  relativeAge,
  repoNameFromSource,
  retellAges,
  rowStrut,
  SLOW_POLL_MS,
  setSubTabHostState,
  showNote,
  stackMemberAuthor,
  stackMemberIdentity,
  stateBadge,
  summaryPlaceholders,
  textRefusalNote,
  textRouteOpening,
  titleHeading,
} from "./pull-page.js";
import {
  STACK_OVERVIEW,
  stackLabel,
  stackMenuOrder,
  stackPosition,
  watchStacks,
} from "./pull-stacks.js";
import { listedState, PULL_STATES, STACK_STATE_ORDER } from "./pull-state.js";
import { createRowReadiness, PULL_STATUSES_ROUTE } from "./row-readiness.js";
import { stackMemberRow } from "./stack-member-row.js";

export const STACK_ROUTE = "/api/plugin/github/stack";
const REFRESH_ROUTE = "/api/plugin/github/pull-refresh";
const STACK_KEEP_MAX = 12;

/**
 * @param {unknown} sdk
 * @returns {{
 *   registerWarmup?: (
 *     tier: "T1" | "T2" | "T3",
 *     id: string,
 *     fn: (ctx: {signal: AbortSignal, generation: number}) => void | Promise<unknown>,
 *     options?: {priority?: number, scope?: string, signal?: AbortSignal, timeoutMs?: number},
 *   ) => () => void,
 *   pauseForNavigation?: (reason?: string) => number,
 *   resumeWhenIdle?: () => void,
 *   generation?: () => number,
 *   cancelScope?: (scope: string) => void,
 * } | null}
 */
function warmupOf(sdk) {
  const api = /** @type {any} */ (sdk)?.warmup;
  return api && typeof api === "object" ? api : null;
}

/**
 * @param {ReturnType<typeof warmupOf>} warmup
 * @param {number | undefined} pauseGen
 */
function resumeWarmupIfCurrent(warmup, pauseGen) {
  if (
    typeof warmup?.resumeWhenIdle === "function" &&
    (pauseGen === undefined ||
      typeof warmup?.generation !== "function" ||
      warmup.generation() === pauseGen)
  ) {
    warmup.resumeWhenIdle();
  }
}

/**
 * @typedef {{
 *   envelope: StackEnvelope,
 *   etag: string | null,
 *   fetchedAt: number,
 *   fromPrefetch?: boolean,
 * }} KeptStackEntry
 */

/**
 * Bounded LRU keep of recently prefetched or viewed stack envelopes (max 12 stacks),
 * cleared automatically on `mb.savedGitHubData` reset so opening a warmed stack renders
 * frame 0 with 0 post-click fetches.
 *
 * @param {{max?: number}} [options]
 */
export function createStackKeep(options = {}) {
  const max = options.max ?? STACK_KEEP_MAX;
  /** @type {Map<number, KeptStackEntry>} */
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

  /** @param {number} number @param {KeptStackEntry} entry */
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
    delete: del,
    clear,
    bindSavedData,
    generation: () => gen,
    size: () => entries.size,
  });
}

export const documentStacks = createStackKeep({ max: STACK_KEEP_MAX });

/** @type {Map<number, {promise: Promise<StackEnvelope | null>, responsePromise: Promise<{status: number, etag: string | null, body: StackEnvelope} | null>, controller: AbortController, askers: number, generation: number}>} */
const inflightStackPrefetches = new Map();

/**
 * Join an in-flight `prefetchStack` GET for *number* if active for the current `documentStacks`
 * generation, preserving its ref-count until settled or *signal* aborts. Returns `null`
 * synchronously when no matching prefetch is in flight.
 *
 * @param {number} number
 * @param {AbortSignal | undefined} signal
 * @returns {Promise<{status: number, etag: string | null, body: StackEnvelope} | null> | null}
 */
function joinInflightStack(number, signal) {
  const active = inflightStackPrefetches.get(number);
  if (
    active === undefined ||
    active.generation !== documentStacks.generation() ||
    active.controller.signal.aborted
  ) {
    return null;
  }
  if (signal?.aborted) {
    return Promise.reject(new DOMException("The stack read was cancelled.", "AbortError"));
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
      reject(new DOMException("The stack read was cancelled.", "AbortError"));
    };
    signal?.addEventListener("abort", detach, { once: true });
    active.responsePromise.then(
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
 * Single-flight, abortable warmer for `GET /api/plugin/github/stack?number=<n>` into
 * `documentStacks` plus `mb.prefetchCounterpart('/stack/<n>')`.
 *
 * @param {number} number
 * @param {AbortSignal} [signal]
 * @param {Partial<MetabrowserPublicSdk> | null | undefined} [mb]
 * @returns {Promise<StackEnvelope | null>}
 */
export function prefetchStack(number, signal = undefined, mb = undefined) {
  if (!Number.isSafeInteger(number) || number <= 0 || signal?.aborted) {
    return Promise.resolve(null);
  }
  documentStacks.bindSavedData(mb?.savedGitHubData ?? null);
  void mb?.prefetchCounterpart?.(`/stack/${number}`)?.catch?.(() => {});
  const gen = documentStacks.generation();
  const existing = documentStacks.get(number);
  if (existing !== undefined) {
    const windowMs =
      existing.envelope.probe !== null &&
      typeof existing.envelope.probe.every_s === "number" &&
      existing.envelope.probe.every_s > 0
        ? existing.envelope.probe.every_s * 1000
        : SLOW_POLL_MS;
    const isFresh =
      existing.envelope.state === "current" &&
      existing.envelope.pending.length === 0 &&
      !existing.envelope.members.some((m) => m.fetching === true) &&
      Date.now() - existing.fetchedAt < windowMs;
    if (isFresh) {
      return Promise.resolve(existing.envelope);
    }
  }
  const active = inflightStackPrefetches.get(number);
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
  /** @type {(value: {status: number, etag: string | null, body: StackEnvelope} | null) => void} */
  let resolveResponse = () => {};
  /** @type {Promise<{status: number, etag: string | null, body: StackEnvelope} | null>} */
  const responsePromise = new Promise((resolve) => {
    resolveResponse = resolve;
  });
  const entry = {
    promise: /** @type {Promise<StackEnvelope | null>} */ (Promise.resolve(null)),
    responsePromise,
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
      const response = await fetch(`${STACK_ROUTE}?number=${encodeURIComponent(String(number))}`, {
        method: "GET",
        signal: controller.signal,
      });
      if (!response.ok || controller.signal.aborted || gen !== documentStacks.generation()) {
        resolveResponse(null);
        return null;
      }
      const body = await response.json().catch(() => null);
      if (
        !isStackEnvelope(body) ||
        controller.signal.aborted ||
        gen !== documentStacks.generation()
      ) {
        resolveResponse(null);
        return null;
      }
      const etag = response.headers.get("etag");
      documentStacks.set(number, {
        envelope: body,
        etag,
        fetchedAt: Date.now(),
        fromPrefetch: true,
      });
      resolveResponse({ status: 200, etag, body });
      return body;
    } catch {
      resolveResponse(null);
      return null;
    } finally {
      resolveResponse(null);
      signal?.removeEventListener("abort", detach);
      if (inflightStackPrefetches.get(number) === entry) {
        inflightStackPrefetches.delete(number);
      }
    }
  })();

  inflightStackPrefetches.set(number, entry);
  return entry.promise;
}
// How long an ask the server refused (`too_many` while its reader jobs are all taken,
// `MAX_PULL_JOBS` in mirror_refresh.py), or that did not reach it, waits before it is sent
// again: doubling from the pull page's fast poll to its slow one, so a cold stack of more
// members than the server fetches at once is asked for as its jobs end, and a server that
// is down is asked at most every thirty seconds.
export const ASK_BACKOFF_MS = Object.freeze([2000, 4000, 8000, 16000, SLOW_POLL_MS]);
// What the page says while the stack route cannot be read. The poll keeps asking, so it offers
// no remedy, and the last answer read stays drawn beneath it.
export const UNREADABLE = "Could not read this stack.";

/** The tabs, in the order the bar shows them; their ids are the route's segments. Guided
 * Review shows only for a stack with a guide, and leads, as the author's reading order. The
 * change set's files are the header's Diff summary, as on a pull request's page, so no tab
 * lists them. */
export const STACK_TABS = Object.freeze([
  Object.freeze({ id: "guided", label: "Guided Review" }),
  Object.freeze({ id: "docs", label: "Docs" }),
  Object.freeze({ id: "changes", label: "Changes" }),
]);

/**
 * @typedef {{number: number, place: number, title: string | null, state: "open" | "draft" | "merged" | "closed" | null, author: string | null, avatar: string | null, base: string | null, head: string | null, in_top: boolean | null, pending: boolean, fetching?: boolean}} StackMember
 * @typedef {{left: string, right: string, key: string, route: string, image_route: string, rendered_route: string}} StackComparison
 * @typedef {{path: string, layers: Array<{number: number, place: number, path: string}>}} StackFile
 * @typedef {{
 *   state: "absent" | "pending" | "current",
 *   reason: string | null,
 *   number: number,
 *   base_ref: string | null,
 *   head_ref: string | null,
 *   open: boolean | null,
 *   members: StackMember[],
 *   pending: number[],
 *   lacking: number[],
 *   states: StackStates,
 *   opened_at: string | null,
 *   updated_at: string | null,
 *   authors: StackPerson[],
 *   mergers: StackPerson[],
 *   fetched_at: string | null,
 *   labels: Array<{name: string, color: string | null, description: string | null}> | null,
 *   commits: number | null,
 *   size: {pushed_bytes: number, diff_bytes: number} | null,
 *   comparison: StackComparison | null,
 *   totals: {files: number, additions: number | null, deletions: number | null, exact: boolean} | null,
 *   truncated: boolean,
 *   files: StackFile[],
 *   guide: {number: number, revision: string} | null,
 *   github_url: string | null,
 *   probe: {number: number, held: string | null, every_s: number} | null,
 *   moved: StackMoved | null,
 * }} StackEnvelope
 * @typedef {{open: number, draft: number, merged: number, closed: number}} StackStates
 *   How many members are in each state.
 * @typedef {{login: string, avatar: string | null}} StackPerson An author or a merger.
 * @typedef {{since: string, members: Array<{number: number, commits: number | null}>}} StackMoved
 *   Asked `since` a comparison the route gave before: each member, in both, whose head moved
 *   from it, with the commits its new head adds, or null when its branch was rewritten.
 */

/**
 * @typedef {{number: number, revision: string}} StackGuide The member whose description
 * carries the stack's guide, and the revision of its record.
 */

/**
 * The guide the page shows: the stack's answer's while the stack is current, and the one
 * it showed while the stack is pending or cannot be shown, as the comparison drawn stays
 * then, so a member's push does not take Guided Review away while it is fetched.
 *
 * @param {StackGuide | null} kept The guide shown before this answer.
 * @param {StackEnvelope | null} envelope
 * @returns {StackGuide | null}
 */
export function guideShown(kept, envelope) {
  if (envelope === null) {
    return kept;
  }
  return envelope.state === "current" ? envelope.guide : (envelope.guide ?? kept);
}

/**
 * The tab a route shows: its own, or the front page's, Guided Review when a member's
 * description carries the stack's guide (`guideShown`) and Changes otherwise. Before the
 * stack is read, the front page shows none, so no tab is marked that the answer then moves
 * from; Guided Review's own address shows Changes for a stack with no guide.
 *
 * @param {string} tab The route's tab, "" for the front page.
 * @param {StackEnvelope | null} envelope
 * @param {StackGuide | null} guide
 * @returns {StackTab}
 */
export function shownTab(tab, envelope, guide) {
  if (tab === "docs" || tab === "changes") {
    return tab;
  }
  if (envelope === null) {
    return tab === "guided" ? "guided" : "";
  }
  return guide === null ? "changes" : "guided";
}

/**
 * What a reader sees of an answer's comparison, as one string: its two commits, and the files
 * the stack's comparison keeps with their totals. Docs, Changes, and the Diff summary are
 * drawn from these alone, since each file's diff is the two commits', so two comparisons
 * with the same look draw the same body; null for an answer that draws none.
 *
 * @param {StackEnvelope | null} envelope
 * @returns {string | null}
 */
export function comparisonLook(envelope) {
  if (envelope === null || envelope.state !== "current" || envelope.comparison === null) {
    return null;
  }
  const { left, right } = envelope.comparison;
  const paths = envelope.files.map((file) => file.path);
  return JSON.stringify([left, right, paths, envelope.totals, envelope.truncated]);
}

/**
 * What a new answer does to the comparison the body draws, delegated to the shared SDK
 * contract `window.metabrowser.resolveLiveComparison`: `wait` while there is none to show,
 * `show` the first, `keep` while pending/absent or while an equivalent look stays retained,
 * `hold` while a member it waits on is actively fetching and the drawn pair is retained,
 * `adopt` automatically once settled (or if the drawn pair was evicted), and `offer` only
 * when the reader explicitly pinned an earlier comparison (`body.pinned === true`).
 *
 * @param {StackBody} body
 * @param {StackEnvelope | null} envelope
 * @param {number[]} failed The members whose fetch ended without a usable record.
 * @param {{since?: string | null, resolve?: Window["metabrowser"]["resolveLiveComparison"]}} [options]
 * @returns {"wait" | "show" | "keep" | "adopt" | "hold" | "offer"}
 */
export function answerAction(body, envelope, failed, options = {}) {
  const next = envelope?.state === "current" ? (envelope.comparison ?? null) : null;
  const drawnKey = body.drawn?.key ?? null;
  const retained =
    envelope !== null && envelope.moved !== null && envelope.moved.since === drawnKey;
  const equivalent =
    next !== null &&
    body.drawn !== null &&
    comparisonLook(envelope) === comparisonLook(body.answer);
  const askedForDrawn = options.since === undefined || options.since === drawnKey;
  const kept = retained || (!askedForDrawn && equivalent);
  const resolve = options.resolve ?? window.metabrowser.resolveLiveComparison;
  const decision = resolve({
    drawnKey,
    nextKey: next?.key ?? null,
    equivalent,
    pending: envelope?.pending.some((number) => !failed.includes(number)) ?? false,
    pinned: body.pinned === true,
    kept,
  });
  return decision === "follow" ? "adopt" : decision;
}

// How many changes a notice of a new comparison names before it counts the rest.
export const CHANGES_NAMED = 3;
// What the notice says when the two answers name no change of a member.
const CHANGED = "This stack has changed since its comparison was drawn.";

/**
 * *items* as one list a sentence reads: "a", "a and b", "a, b, and c".
 *
 * @param {string[]} items
 */
function joined(items) {
  return items.length === 1
    ? items[0]
    : `${items.slice(0, -1).join(", ")}${items.length > 2 ? "," : ""} and ${items.at(-1)}`;
}

/**
 * What became of one member, in both answers, since the comparison drawn, or null.
 *
 * @param {StackMember} was
 * @param {StackMember} now
 * @param {Map<number, number | null> | null} added The commits each moved member's new head
 *   adds, or null when the answer does not say.
 * @returns {string | null}
 */
function memberChange(was, now, added) {
  const pull = `#${now.number}`;
  if (was.state !== now.state) {
    if (now.state === "merged") {
      return `${pull} was merged`;
    }
    if (now.state === "closed") {
      return `${pull} was closed`;
    }
    if (was.state === "merged" || was.state === "closed") {
      return `${pull} was reopened`;
    }
  }
  if (was.head !== now.head) {
    const commits = added?.get(now.number);
    if (commits === 0) {
      // Its new head adds nothing the comparison drawn did not show: its record caught up.
      return null;
    }
    if (typeof commits === "number") {
      return `${pull} has ${commits} new ${commits === 1 ? "commit" : "commits"}`;
    }
    return commits === null ? `${pull} was rewritten` : `${pull} was updated`;
  }
  return was.base === now.base ? null : `${pull} was updated`;
}

/**
 * What the notice of a new comparison says: what became of each member since the comparison
 * drawn, top first, in one sentence, "#845 has 2 new commits, #843 was merged, and #848
 * joined the stack.", naming at most `CHANGES_NAMED` changes and counting the rest. A
 * member's new commits come from the answer's `moved`, when it was asked `since` the
 * comparison drawn.
 *
 * @param {StackEnvelope | null} drawn The answer whose comparison is drawn.
 * @param {StackEnvelope} envelope The answer whose comparison is offered.
 * @returns {string}
 */
export function changeText(drawn, envelope) {
  const before = new Map((drawn?.members ?? []).map((member) => [member.number, member]));
  const after = new Set(envelope.members.map((member) => member.number));
  const since = drawn?.comparison?.key ?? null;
  const added =
    envelope.moved !== null && envelope.moved.since === since
      ? new Map(envelope.moved.members.map((member) => [member.number, member.commits]))
      : null;
  /** @type {string[]} */
  const changes = [];
  for (const member of topFirst(envelope)) {
    const was = before.get(member.number);
    const change =
      was === undefined ? `#${member.number} joined the stack` : memberChange(was, member, added);
    if (change !== null) {
      changes.push(change);
    }
  }
  for (const member of topFirst(drawn)) {
    if (!after.has(member.number)) {
      changes.push(`#${member.number} left the stack`);
    }
  }
  if (
    changes.length === 0 &&
    drawn !== null &&
    drawn.members.map((member) => member.number).join() !== [...after].join()
  ) {
    changes.push("the stack’s order changed");
  }
  if (changes.length === 0) {
    return CHANGED;
  }
  const named =
    changes.length > CHANGES_NAMED
      ? [
          ...changes.slice(0, CHANGES_NAMED - 1),
          `${changes.length - CHANGES_NAMED + 1} more pull requests changed`,
        ]
      : changes;
  const sentence = joined(named);
  return `${sentence[0].toUpperCase()}${sentence.slice(1)}.`;
}

/**
 * One member's ask, by the member's number and the head its record has: in flight
 * (`asking`), refused or unanswered and sent again at `due` (`waiting`), taken by the
 * server, which answered once a read sent after the `after`th saw it (`accepted`), or
 * ended without a usable record (`failed`). `checked` marks a reader's ask whose fetch one
 * answer showed ended, which the next read confirms before the page names it failed.
 *
 * @typedef {{number: number, retry: boolean, phase: "asking" | "waiting" | "accepted" | "failed", tries: number, due: number, after: number, checked: boolean}} MemberAsk
 */

/**
 * A member without a usable comparison needs a reader's fetch. An automatic refresh
 * can only refresh a record the server already holds.
 * @param {StackMember} member
 */
export function stackMemberRefresh(member) {
  return {
    number: member.number,
    key: `${member.number}:${member.head ?? ""}`,
    retry: member.head === null,
  };
}

/**
 * The members to ask `pull-refresh` for now: each that the answer names as pending and
 * that has no ask of its head yet, or whose refused ask is due again. *asks* holds each
 * member's ask by its key, its number and the head its record has (none, for a member
 * with no record).
 *
 * A member with no record is asked as the reader's own open of it (`retry`), as a pull
 * request's page asks for one opened by a direct link: an automatic ask refreshes only a
 * record the server holds, and answers `not_cached` for one it does not. A member whose
 * record a newer head has passed is asked automatically, which the catalog's newer row
 * makes due at once.
 *
 * @param {StackEnvelope | null} envelope
 * @param {ReadonlyMap<string, MemberAsk>} asks
 * @param {number} now
 * @returns {Array<{number: number, key: string, retry: boolean}>}
 */
export function refreshAsks(envelope, asks, now) {
  if (envelope === null || envelope.state === "absent") {
    return [];
  }
  return envelope.members
    .filter((member) => member.pending)
    .map(stackMemberRefresh)
    .filter((due) => {
      const ask = asks.get(due.key);
      return ask === undefined || (ask.phase === "waiting" && now >= ask.due);
    });
}

/**
 * A member's ask once the server answered it: taken when it started or joined a fetch
 * (202), and otherwise to be sent again after `ASK_BACKOFF_MS`, longer each time, up to
 * `ASK_BACKOFF_MS.length` retries before settling to `"failed"` so persistent failures
 * surface Retry instead of looping indefinitely. *status* is null for an ask that did not
 * reach the server; *reads* is how many reads of the stack the page had sent when the
 * answer came.
 *
 * @param {MemberAsk} ask
 * @param {number | null} status
 * @param {number} now
 * @param {number} reads
 * @returns {MemberAsk}
 */
export function askAnswered(ask, status, now, reads) {
  if (status === 202) {
    return { ...ask, phase: "accepted", after: reads, checked: false };
  }
  if (ask.tries >= ASK_BACKOFF_MS.length) {
    return { ...ask, phase: "failed", tries: ask.tries + 1, due: 0 };
  }
  const wait = ASK_BACKOFF_MS[ask.tries];
  return { ...ask, phase: "waiting", tries: ask.tries + 1, due: now + wait };
}

/**
 * Each member's ask once an answer is read: one whose fetch ended, by an answer read after
 * the server took it, with the member still pending and no fetch of it running, has
 * `failed` when it was the reader's own (the page names the member, with a Retry, rather
 * than say it is fetching), once one more read finds it so, and otherwise waits to be sent
 * again, since the server decides when an automatic one is due. The ask of a member no
 * longer pending at that head is dropped.
 *
 * @param {StackEnvelope | null} envelope
 * @param {ReadonlyMap<string, MemberAsk>} asks
 * @param {number} read Which read of the stack the answer is, counting from 1.
 * @param {number} now
 * @param {number} reads How many reads have been sent.
 * @returns {Map<string, MemberAsk>}
 */
export function asksAfterRead(envelope, asks, read, now, reads) {
  /** @type {Map<string, MemberAsk>} */
  const next = new Map();
  for (const member of envelope?.members ?? []) {
    const { key } = stackMemberRefresh(member);
    const ask = asks.get(key);
    if (ask === undefined || !member.pending) {
      continue;
    }
    // An absent answer carries its members and their fetches too, so an ask the server took
    // before the stack stopped being one comparison ends as any other does.
    const ended = member.fetching !== true && ask.phase === "accepted" && read > ask.after;
    if (!ended) {
      next.set(key, ask);
    } else if (!ask.retry) {
      next.set(key, askAnswered(ask, null, now, reads));
    } else if (!ask.checked) {
      // The next read confirms it: a record written as the fetch ended is then read too.
      next.set(key, { ...ask, checked: true, after: read });
    } else {
      next.set(key, { ...ask, phase: "failed" });
    }
  }
  return next;
}

/**
 * The members whose fetch failed, in stack order.
 *
 * @param {StackEnvelope | null} envelope
 * @param {ReadonlyMap<string, MemberAsk>} asks
 * @returns {number[]}
 */
export function failedMembers(envelope, asks) {
  return (envelope?.members ?? []).flatMap((member) =>
    asks.get(stackMemberRefresh(member).key)?.phase === "failed" ? [member.number] : [],
  );
}

/**
 * *numbers* as a reader reads a list of them: "#7", "#7 and #9", "#7, #8, and #9".
 *
 * @param {number[]} numbers
 */
function named(numbers) {
  return joined(numbers.map((number) => `#${number}`));
}

/**
 * The line about members the top's head does not contain, whose changes the comparison
 * leaves out, or null when it contains them all.
 *
 * @param {StackEnvelope | null} envelope
 * @returns {string | null}
 */
export function lackingText(envelope) {
  const lacking = envelope?.lacking ?? [];
  if (lacking.length === 0) {
    return null;
  }
  return lackingParts(lacking)
    .map((part) => (typeof part === "number" ? `#${part}` : part))
    .join("");
}

/** The warning's typed pull numbers become links without parsing reader copy.
 * @param {number[]} numbers
 * @returns {Array<string | number>}
 */
function lackingParts(numbers) {
  /** @type {Array<string | number>} */
  const result = ["The top branch does not include the latest revisions of "];
  numbers.forEach((number, index) => {
    if (index > 0) {
      result.push(index === numbers.length - 1 ? (index === 1 ? " and " : ", and ") : ", ");
    }
    result.push(number);
  });
  result.push(". This overview may omit some of their changes.");
  return result;
}

/** @type {Readonly<Record<string, string>>} */
const ABSENT = Object.freeze({
  not_github: "This server does not serve a GitHub repository.",
  not_stacked:
    "No stack with this number is known for this repository yet. Open the Pulls tab to look for it.",
  no_store: "This repository’s commits are not fetched yet. Open one of its pull requests first.",
  not_linear:
    "This stack’s changes cannot be shown together. Open each pull request for its changes.",
  commits_unavailable: "Could not read the Git commits needed for this comparison.",
});

/**
 * What the page says for a stack it cannot show as one comparison.
 *
 * @param {string | null} reason
 */
export function absentText(reason) {
  if (reason === null) {
    return "This stack cannot be shown.";
  }
  return refreshFailureText(reason, ABSENT, "This stack cannot be shown.");
}

/**
 * The poll's next delay, or null for none: a page out of sight reads nothing, as a pull
 * request's does, and reads again when it comes back. In sight it reads soon while a
 * member's fetch is asked for or running, backs off exponentially up to `SLOW_POLL_MS`
 * across consecutive read errors, and otherwise reads at the top member's probe interval.
 *
 * @param {StackEnvelope | null} envelope
 * @param {boolean} visible
 * @param {boolean} [busy] Whether an ask is in flight or a member's fetch runs.
 * @param {number} [consecutiveErrors] Consecutive failed stack reads.
 * @returns {number | null}
 */
export function pollDelay(envelope, visible, busy = false, consecutiveErrors = 0) {
  if (!visible) {
    return null;
  }
  const baseDelay =
    envelope === null || busy || envelope.members.some((member) => member.fetching === true)
      ? FAST_POLL_MS
      : envelope.probe === null
        ? SLOW_POLL_MS
        : envelope.probe.every_s * 1000;
  if (consecutiveErrors > 0) {
    return Math.max(baseDelay, Math.min(SLOW_POLL_MS, FAST_POLL_MS * 2 ** consecutiveErrors));
  }
  return baseDelay;
}

/**
 * A boxed notice about the stack: a failed read, a comparison it offers, the stack
 * moving or ceasing to be one comparison while one stays drawn, members its top lacks,
 * members it could not fetch, or an offline cold load with nothing drawn yet. `take` shows
 * the new comparison; `retry` asks again for the members named.
 *
 * @typedef {{kind: "read" | "change" | "absent" | "lacking" | "failed" | "offline", text: string, severity: "error" | "warning" | null, action: "take" | "earlier" | "retry" | null, pulls?: number[]}} StackNotice
 */

/**
 * @param {number[]} failed
 * @returns {StackNotice[]}
 */
function failedNotices(failed) {
  return failed.length === 0
    ? []
    : [
        {
          kind: "failed",
          text: `Could not fetch ${named(failed)} from GitHub.`,
          severity: "warning",
          action: "retry",
        },
      ];
}

/**
 * A comparison already drawn needs one activity mark only while a replacement is blocked
 * by a confirmed fetch. A queued member or a cached fetching flag alone is insufficient.
 * @param {StackEnvelope | null} envelope
 * @param {StackBody} body
 * @param {number[]} failed
 * @param {boolean} active
 */
export function stackUpdating(envelope, body, failed, active) {
  return (
    active &&
    envelope !== null &&
    body.drawn !== null &&
    envelope.state !== "absent" &&
    (envelope.state === "pending" || answerAction(body, envelope, failed) === "hold") &&
    envelope.members.some(
      (member) =>
        member.fetching === true &&
        envelope.pending.includes(member.number) &&
        !failed.includes(member.number),
    )
  );
}

/**
 * Whether *pathname* belongs to stack *number* (`/stack/<n>`, `/stack/<n>/<tab>`, or
 * `/stack/<n>/changes/<path>`). Pure.
 *
 * @param {string} pathname
 * @param {number} number
 * @param {string} tab
 */
export function onStackRoute(pathname, number, tab) {
  const base = `/stack/${number}`;
  const here = pathname.replace(/\/$/, "");
  if (here === base) {
    return true;
  }
  const route = `${base}/${tab}`;
  return here === route || (tab === "changes" && here.startsWith(`${route}/`));
}

/**
 * What the header's notice boxes say, in order: the read's failure, then what became of
 * the stack since the drawn comparison (`body.offer` when pinned, or `body.followed` after
 * an automatic follow with a way back when retained), then the members its top lacks and
 * terminal fetch failures.
 *
 * @param {StackEnvelope | null} envelope
 * @param {StackBody} body What the body draws.
 * @param {string | null} error
 * @param {number[]} failed The members whose fetch ended without a usable record.
 * @returns {StackNotice[]}
 */
export function statusNotices(envelope, body, error, failed) {
  /** @type {StackNotice[]} */
  const notices = [];
  if (error !== null) {
    // A failed read keeps the last answer drawn, so it is a warning; with none, an error.
    notices.push({
      kind: "read",
      text: error,
      severity: envelope === null ? "error" : "warning",
      action: null,
    });
  }
  if (envelope === null || body.drawn === null) {
    return notices;
  }
  if (body.offer != null && envelope.state === "current") {
    const preserved =
      envelope.moved?.since !== body.drawn.key &&
      body.pinnedText != null &&
      body.offer.key === body.pinnedText.key
        ? body.pinnedText.text
        : null;
    notices.push({
      kind: "change",
      text: preserved ?? changeText(body.answer, envelope),
      severity: null,
      action: "take",
    });
  } else if (body.followed !== null && envelope.state === "current") {
    notices.push({
      kind: "change",
      text: body.followed.text,
      severity: null,
      action: body.followed.earlier !== null ? "earlier" : null,
    });
  }
  // Omissions describe the comparison on screen, including while a replacement waits.
  const lacking = lackingText(body.answer);
  if (lacking !== null) {
    notices.push({
      kind: "lacking",
      text: lacking,
      severity: "warning",
      action: null,
      pulls: body.answer?.lacking ?? [],
    });
  }
  if (envelope.state === "absent") {
    notices.push({
      kind: "absent",
      text: absentText(envelope.reason),
      severity: "warning",
      action: null,
    });
    return notices;
  }
  notices.push(...failedNotices(failed));
  return notices;
}

/**
 * What the body shows and has shown: the comparison drawn and the answer that named it, the
 * key of what is mounted ("" for nothing or a notice), whether that mount has finished, a
 * file to scroll to once, whether the reader explicitly pinned an earlier comparison, and
 * what changed when the page automatically followed a newer comparison.
 *
 * @typedef {{drawn: StackComparison, answer: StackEnvelope}} EarlierStackComparison
 * @typedef {{text: string, earlier: EarlierStackComparison | null}} FollowedStackChange
 * @typedef {{key: string, text: string}} PinnedOfferText
 * @typedef {{drawn: StackComparison | null, answer: StackEnvelope | null, shown: string,
 *   ready: boolean, jump: string | null, pinned: boolean,
 *   followed: FollowedStackChange | null, pinnedText?: PinnedOfferText | null,
 *   offer?: StackComparison | null}} StackBody
 */

/** The body before any answer. @type {StackBody} */
export const NO_BODY = Object.freeze({
  drawn: null,
  answer: null,
  shown: "",
  ready: false,
  jump: null,
  pinned: false,
  followed: null,
  pinnedText: null,
  offer: null,
});

/**
 * Project *body* onto the shared SDK live-comparison state shape.
 *
 * @param {StackBody} body
 * @returns {MetabrowserPublicLiveComparisonState<StackComparison>}
 */
function toLiveState(body) {
  return {
    drawn: body.drawn,
    pinned: body.pinned === true,
    followed: body.followed?.earlier?.drawn ?? null,
    offer: body.offer ?? null,
  };
}

/**
 * The body after a new answer: its first comparison is drawn, and a later settled one is
 * adopted automatically unless the reader explicitly pinned an earlier comparison
 * (`transitionLiveComparison`). Adopting a visually different comparison records a quiet
 * change note (`followed`) with the prior pair when the server retained it
 * (`envelope.moved?.since === body.drawn.key`).
 *
 * @param {StackBody} body
 * @param {StackEnvelope | null} envelope
 * @param {number[]} failed The members whose fetch ended without a usable record.
 * @param {{
 *   since?: string | null,
 *   resolve?: Window["metabrowser"]["resolveLiveComparison"],
 *   transition?: Window["metabrowser"]["transitionLiveComparison"],
 * }} [options]
 * @returns {StackBody}
 */
export function bodyAnswered(body, envelope, failed, options = {}) {
  if (envelope === null) {
    return body;
  }
  const next = envelope.state === "current" ? (envelope.comparison ?? null) : null;
  const drawnKey = body.drawn?.key ?? null;
  const retained = envelope.moved !== null && envelope.moved.since === drawnKey;
  const equivalent =
    next !== null &&
    body.drawn !== null &&
    comparisonLook(envelope) === comparisonLook(body.answer);
  const askedForDrawn = options.since === undefined || options.since === drawnKey;
  const kept = retained || (!askedForDrawn && equivalent);
  const pending = envelope.pending.some((number) => !failed.includes(number));
  const transition = options.transition ?? window.metabrowser.transitionLiveComparison;
  const result = transition(toLiveState(body), {
    type: "answer",
    next,
    equivalent,
    pending,
    kept,
    keepEarlier: envelope.state !== "absent" && (!equivalent || retained),
  });
  if (result.action === "show") {
    return {
      ...body,
      drawn: result.drawn,
      answer: envelope,
      pinned: false,
      pinnedText: null,
      followed: null,
      offer: null,
    };
  }
  if (result.action === "follow") {
    const followed = equivalent
      ? body.followed === null
        ? null
        : result.followed !== null
          ? body.followed
          : { ...body.followed, earlier: null }
      : {
          text: changeText(body.answer, envelope),
          earlier:
            retained && body.drawn !== null && body.answer !== null
              ? { drawn: body.drawn, answer: body.answer }
              : null,
        };
    return {
      ...body,
      drawn: result.drawn,
      answer: envelope,
      pinned: false,
      pinnedText: null,
      followed,
      offer: null,
    };
  }
  if (result.action === "offer") {
    return {
      ...body,
      pinned: true,
      followed: null,
      offer: result.offer,
    };
  }
  if (envelope.state === "absent") {
    return body.followed === null && (body.offer ?? null) === null
      ? body
      : { ...body, followed: null, offer: null };
  }
  if (
    result.action !== "keep" ||
    next === null ||
    body.drawn === null ||
    (body.answer === envelope && !body.pinned && (body.offer ?? null) === null)
  ) {
    return (body.offer ?? null) === result.offer ? body : { ...body, offer: result.offer };
  }
  return {
    ...body,
    answer: next.key === body.drawn.key ? envelope : { ...envelope, comparison: body.drawn },
    pinned: result.pinned,
    pinnedText: result.pinned ? (body.pinnedText ?? null) : null,
    followed: result.pinned ? null : body.followed,
    offer: result.offer,
  };
}

/**
 * The body after the reader takes the comparison offered: unpins and adopts the answer's
 * own comparison.
 *
 * @param {StackBody} body
 * @param {StackEnvelope | null} envelope
 * @param {{transition?: Window["metabrowser"]["transitionLiveComparison"]}} [options]
 * @returns {StackBody}
 */
export function bodyTaken(body, envelope, options = {}) {
  const next = envelope?.state === "current" ? (envelope.comparison ?? null) : null;
  const transition = options.transition ?? window.metabrowser.transitionLiveComparison;
  const result = transition(toLiveState(body), { type: "takeLatest", target: next });
  if (envelope === null || result.action !== "takeLatest" || result.drawn === null) {
    if (
      result.action === "keep" &&
      (result.pinned !== body.pinned || (result.offer ?? null) !== (body.offer ?? null))
    ) {
      return {
        ...body,
        pinned: result.pinned,
        pinnedText: result.pinned ? (body.pinnedText ?? null) : null,
        offer: result.offer,
      };
    }
    return body;
  }
  return {
    ...body,
    drawn: result.drawn,
    answer: envelope,
    pinned: false,
    pinnedText: null,
    followed: null,
    offer: null,
  };
}

/**
 * The body after the reader explicitly goes back to the earlier comparison named by a
 * quiet auto-follow note: pins that earlier comparison so later polls offer instead of
 * overwriting it.
 *
 * @param {StackBody} body
 * @param {StackEnvelope | null} [envelope]
 * @param {{transition?: Window["metabrowser"]["transitionLiveComparison"]}} [options]
 * @returns {StackBody}
 */
export function bodyEarlier(body, envelope = null, options = {}) {
  const earlier = body.followed?.earlier ?? null;
  if (earlier === null) {
    return body;
  }
  const latest = envelope?.state === "current" ? (envelope.comparison ?? body.drawn) : body.drawn;
  const transition = options.transition ?? window.metabrowser.transitionLiveComparison;
  const result = transition(toLiveState(body), {
    type: "goBack",
    target: earlier.drawn,
    offer: latest,
  });
  if ((result.action !== "goBack" && result.action !== "follow") || result.drawn === null) {
    return body;
  }
  const answer =
    result.action === "follow" &&
    envelope?.state === "current" &&
    envelope.comparison?.key === result.drawn.key
      ? envelope
      : earlier.answer;
  return {
    ...body,
    drawn: result.drawn,
    answer,
    pinned: result.pinned,
    pinnedText:
      !result.pinned || result.offer === null || body.followed === null
        ? null
        : { key: result.offer.key, text: body.followed.text },
    followed: null,
    offer: result.offer,
  };
}

/**
 * Retire an expired earlier-comparison backtrack link while retaining the currently drawn
 * comparison and quiet change note text.
 *
 * @param {StackBody} body
 * @param {{transition?: Window["metabrowser"]["transitionLiveComparison"]}} [options]
 * @returns {StackBody}
 */
export function bodyRetireEarlier(body, options = {}) {
  if (body.followed === null || body.followed.earlier === null) {
    return body;
  }
  const transition = options.transition ?? window.metabrowser.transitionLiveComparison;
  const result = transition(toLiveState(body), { type: "retireEarlier" });
  return {
    ...body,
    pinned: result.pinned,
    offer: result.offer,
    followed: { ...body.followed, earlier: null },
  };
}

/**
 * Classify a provisional probe of whether *earlierKey* is still retained on the server
 * before committing a backtrack from the currently drawn comparison.
 *
 * @param {string} earlierKey
 * @param {{status: number, body: unknown}} response
 * @returns {
 *   | {outcome: "retained", envelope: StackEnvelope}
 *   | {outcome: "reverted", envelope: StackEnvelope}
 *   | {outcome: "expired", envelope: StackEnvelope | null}
 *   | {outcome: "unknown", envelope: StackEnvelope | null}
 * }
 */
export function earlierProbeResult(earlierKey, response) {
  if (response.status === 410) {
    return { outcome: "expired", envelope: null };
  }
  if (response.status === 200 && isStackEnvelope(response.body)) {
    const answer = response.body;
    if (answer.state === "absent") {
      return { outcome: "expired", envelope: answer };
    }
    if (answer.state === "current" && answer.comparison !== null) {
      if (answer.comparison.key === earlierKey) {
        return { outcome: "reverted", envelope: answer };
      }
      if (answer.moved !== null && answer.moved.since === earlierKey) {
        return { outcome: "retained", envelope: answer };
      }
      return { outcome: "expired", envelope: answer };
    }
    return { outcome: "unknown", envelope: answer };
  }
  return { outcome: "unknown", envelope: null };
}

/**
 * Whether the comparison drawn is the stack's own, as Guided Review reads its guide: true
 * when the answer's comparison is the one drawn or looks the same (`comparisonLook`), so an
 * edit of the description that carries the guide is read at the comparison drawn; false
 * when the stack has moved past it, so a guide its carrier's move changed is not read there;
 * null while the answer has none or nothing is drawn.
 *
 * @param {StackBody} body
 * @param {StackEnvelope | null} envelope
 * @returns {boolean | null}
 */
export function drawnCurrent(body, envelope) {
  const current = envelope?.state === "current" ? (envelope.comparison ?? null) : null;
  if (current === null || body.drawn === null) {
    return null;
  }
  return current.key === body.drawn.key || comparisonLook(envelope) === comparisonLook(body.answer);
}

/**
 * The body after the reader opens a tab (*file* "") or a file in Changes, which is scrolled
 * to once.
 *
 * @param {StackBody} body
 * @param {string} file
 * @returns {StackBody}
 */
export function bodyOpened(body, file) {
  return { ...body, jump: file === "" ? null : file };
}

/**
 * @typedef {{do: "wait"} | {do: "notice", notices: StackNotice[], pending: boolean} | {do: "keep"} | {do: "scroll", file: string} | {do: "mount", key: string, tab: "guided" | "docs" | "changes", comparison: StackComparison}} BodyAction
 * @typedef {"" | "guided" | "docs" | "changes"} StackTab The tab the page shows, ""
 * while the front page waits for the stack's answer to choose one.
 */

/**
 * Whether the body is set in the reading column, as a pull request's is (pull-page.js, where
 * Conversation, Guided Review, Checks, and a page with no record take the column, and Docs
 * and Changes the full pane): Guided Review, a notice, and a body with nothing drawn yet
 * start and end where the header and the tab bar do, and Docs and Changes keep the full
 * pane so a diff has room for Split. In the full pane Guided Review's cards ran 233.75 px
 * past the header's end in a 1280 px window with the navigation pane shown (Chrome 152,
 * 2026-11-25; docs/design-system.md, "The Stack Page").
 *
 * @param {StackBody} body
 * @param {StackTab} tab
 */
export function bodyInColumn(body, tab) {
  return body.drawn === null || (tab !== "docs" && tab !== "changes");
}

/**
 * What the body does now, and the body once it has: `wait` before any answer or a tab, a
 * `notice` while nothing is drawn, `mount` the drawn comparison in the tab when that is
 * not what is mounted (Guided Review reads its guide against the stack's comparison, and
 * mounts again when another is drawn), `scroll` to a file the reader opened once the mount
 * is ready, and otherwise `keep`, so an answer that changes nothing the body shows leaves
 * the reader where they are.
 *
 * @param {StackBody} body
 * @param {StackEnvelope | null} envelope
 * @param {StackTab} tab
 * @param {number[]} failed
 * @param {boolean} [active] Whether the browser can confirm activity.
 * @returns {{action: BodyAction, body: StackBody}}
 */
export function bodyPlan(body, envelope, tab, failed, active = true) {
  if (body.drawn === null) {
    /** @type {StackNotice[]} */
    const notices = [];
    if (envelope?.state === "absent") {
      notices.push({
        kind: "absent",
        text: absentText(envelope.reason),
        severity: "warning",
        action: null,
      });
    } else {
      notices.push(...failedNotices(failed));
    }
    const pending =
      active &&
      (envelope === null ||
        (envelope.state === "pending" &&
          envelope.pending.some((number) => !failed.includes(number))));
    if (!active && notices.length === 0 && (envelope === null || envelope.state === "pending")) {
      notices.push({
        kind: "offline",
        text: "Offline. Stack changes cannot be fetched until you reconnect.",
        severity: "warning",
        action: null,
      });
    }
    return {
      action: { do: "notice", notices, pending },
      body: { ...body, shown: "", ready: false },
    };
  }
  if (tab === "") {
    return { action: { do: "wait" }, body };
  }
  const key = JSON.stringify([tab, body.drawn.key]);
  if (key !== body.shown) {
    return {
      action: { do: "mount", key, tab, comparison: body.drawn },
      body: { ...body, shown: key, ready: false },
    };
  }
  if (body.ready && body.jump !== null && tab === "changes") {
    return { action: { do: "scroll", file: body.jump }, body: { ...body, jump: null } };
  }
  return { action: { do: "keep" }, body };
}

/**
 * The body once the mount of *key* has finished: ready, and the file to scroll to then,
 * once, if the reader opened one in Changes.
 *
 * @param {StackBody} body
 * @param {string} key
 * @returns {{scroll: string | null, body: StackBody}}
 */
export function bodyMounted(body, key) {
  if (key !== body.shown) {
    return { scroll: null, body };
  }
  const changes = JSON.parse(key)[0] === "changes";
  return {
    scroll: changes ? body.jump : null,
    body: { ...body, ready: true, jump: changes ? null : body.jump },
  };
}

/**
 * @typedef {{status: number, etag: string | null, body: unknown}} StackResponse
 * @typedef {{envelope: StackEnvelope | null, error: string | null, failed: number[], since?: string | null}} StackModel
 * @typedef {{
 *   requests?: import("./operational-requests.js").OperationalRequests,
 *   savedData?: Pick<MetabrowserSavedGitHubData, "subscribe">,
 *   keep?: ReturnType<typeof createStackKeep> | null,
 *   request(method: "GET" | "POST", route: string, options: {etag?: string | null, body?: unknown, signal: AbortSignal}): Promise<StackResponse>,
 *   schedule(callback: () => void, delayMs: number): unknown,
 *   cancel(handle: unknown): void,
 *   now(): number,
 *   isVisible(): boolean,
 *   isOnline?(): boolean,
 *   since(): string | null,
 *   render(model: StackModel): void,
 * }} StackDependencies
 */

/**
 * The poll and the asks of one stack's page. It reads the stack route while the page is in
 * sight, one read at a time, `since` the comparison the page draws (`deps.since`), so the
 * answer says how each member moved from it; asks for each pending member and again for one
 * refused, sends the top member's automatic ask at its interval, and renders each answer
 * that changed and each change in which members it could not fetch.
 *
 * @param {StackDependencies} deps
 * @param {{number: number, initial?: KeptStackEntry | null}} options
 */
export function createStackController(deps, options) {
  const requests = deps.requests ?? browserRequests;
  const online = () => deps.isOnline?.() !== false;
  const stackRoute = `${STACK_ROUTE}?number=${options.number}`;
  const seeded = options.initial ?? null;
  /** @type {StackEnvelope | null} */
  let envelope = seeded?.envelope ?? null;
  /** The `since` key that produced `envelope`. @type {string | null} */
  let answeredSince = null;
  /** @type {string | null} */
  let error = null;
  let consecutiveReadErrors = 0;
  /** @type {string | null} */
  let etag = seeded?.etag ?? null;
  /** The exact request route (including `since`) that `etag` and `envelope` belong to.
   * @type {string | null} */
  let etagRoute = seeded !== null ? stackRoute : null;
  /** Each member's ask, by its number and the head its record has. @type {Map<string, MemberAsk>} */
  const asks = new Map();
  /** The members whose fetch ended without a usable record, as last rendered. */
  let failedShown = "[]";
  /** When the top member was last asked for, by `deps.now()`. @type {number | null} */
  let probedAt = null;
  /** @type {unknown} */
  let timer = null;
  let disposed = false;
  let paused = false;
  let dirty = false;
  /** When the controller last confirmed the stack with a 200 or 304 answer, by `deps.now()`.
   * @type {number | null} */
  let lastAnsweredAt = seeded?.fetchedAt ?? null;
  const owner = new AbortController();
  // One read at a time: a read asked for while one is on its way is made after it, since
  // the one on its way may have left before what the new one is for.
  /** @type {Promise<void> | null} */
  let activeRead = null;
  /** Per-read abort controller for the active GET read (poll or probe).
   * @type {AbortController | null} */
  let activeAbort = null;
  let readAgain = false;
  // How many reads have been sent, which an ask's answer records so that only a read sent
  // after it counts as seeing its fetch end.
  let reads = 0;

  function cancelTimer() {
    if (timer !== null) {
      deps.cancel(timer);
      timer = null;
    }
  }

  /** @param {number | null} [maxDelay] */
  function schedulePoll(maxDelay = null) {
    cancelTimer();
    let delay = nextDelay();
    if (delay !== null && maxDelay !== null) {
      delay = Math.min(delay, Math.max(0, maxDelay));
    }
    if (delay !== null && !disposed && !paused) {
      timer = deps.schedule(() => {
        timer = null;
        void start();
      }, delay);
    }
  }

  /**
   * Milliseconds remaining in the current stack's freshness window, or <= 0 when the
   * controller must poll immediately on resume (`C2`).
   */
  function freshnessRemainingMs() {
    if (
      envelope === null ||
      envelope.state !== "current" ||
      envelope.pending.length > 0 ||
      envelope.members.some((member) => member.fetching === true) ||
      /** @type {{ refreshing?: boolean }} */ (envelope).refreshing === true ||
      consecutiveReadErrors > 0 ||
      error !== null
    ) {
      return 0;
    }
    const fetchedMs =
      typeof envelope.fetched_at === "string" ? Date.parse(envelope.fetched_at) : Number.NaN;
    if (!Number.isFinite(fetchedMs)) {
      return 0;
    }
    const explicitFreshS = /** @type {{ fresh_for_s?: unknown }} */ (envelope).fresh_for_s;
    if (typeof explicitFreshS === "number" && Number.isFinite(explicitFreshS)) {
      return fetchedMs + explicitFreshS * 1000 - deps.now();
    }
    const windowMs =
      envelope.probe !== null &&
      typeof envelope.probe.every_s === "number" &&
      Number.isFinite(envelope.probe.every_s) &&
      envelope.probe.every_s > 0
        ? envelope.probe.every_s * 1000
        : SLOW_POLL_MS;
    const anchorMs = lastAnsweredAt !== null ? Math.max(lastAnsweredAt, fetchedMs) : fetchedMs;
    return anchorMs + windowMs - deps.now();
  }

  /**
   * @param {number} read
   * @param {boolean} answered
   */
  function finishRead(read, answered) {
    if (answered) {
      const next = asksAfterRead(envelope, asks, read, deps.now(), reads);
      asks.clear();
      for (const [key, ask] of next) {
        asks.set(key, ask);
      }
    }
    const failed = failedMembers(envelope, asks);
    const serialized = JSON.stringify(failed);
    const failedChanged = serialized !== failedShown;
    if (failedChanged) {
      failedShown = serialized;
    }
    return { failed, failedChanged };
  }

  /** @param {number} number @param {string | null} held @param {boolean} retry */
  async function send(number, held, retry) {
    try {
      owner.signal.throwIfAborted();
      const response = await requests.acknowledge((signal) =>
        deps.request("POST", REFRESH_ROUTE, {
          body: { number, ...(retry ? { retry: true } : {}), ...(held === null ? {} : { held }) },
          signal,
        }),
      );
      return response.status;
    } catch {
      return null;
    }
  }

  /** @param {{number: number, key: string, retry: boolean}} due */
  async function ask(due) {
    const before = asks.get(due.key);
    asks.set(due.key, {
      number: due.number,
      retry: due.retry,
      phase: "asking",
      tries: before?.tries ?? 0,
      due: 0,
      after: 0,
      checked: false,
    });
    const status = await send(due.number, null, due.retry);
    const asked = asks.get(due.key);
    if (disposed || asked === undefined || asked.phase !== "asking") {
      return;
    }
    const settled = askAnswered(asked, status, deps.now(), reads);
    asks.set(due.key, settled);
    if (settled.phase === "failed") {
      const failed = failedMembers(envelope, asks);
      const serialized = JSON.stringify(failed);
      if (serialized !== failedShown) {
        failedShown = serialized;
        deps.render({ envelope, error, failed, since: answeredSince });
      }
      if (activeRead === null) {
        schedulePoll();
      }
    }
  }

  function askWhatIsDue() {
    if (paused || !online()) {
      return;
    }
    for (const due of refreshAsks(envelope, asks, deps.now())) {
      void ask(due);
    }
    const probe = envelope?.probe ?? null;
    if (
      probe !== null &&
      deps.isVisible() &&
      (probedAt === null || deps.now() - probedAt >= probe.every_s * 1000)
    ) {
      probedAt = deps.now();
      void send(probe.number, probe.held, false);
    }
  }

  /**
   * The next delay: the poll's, or sooner when a refused ask is due before it. An absent
   * stack or an offline browser sends no ask (`askWhatIsDue`), so waiting asks set no delay.
   */
  function nextDelay() {
    const sends = online() && envelope !== null && envelope.state !== "absent";
    let busy = false;
    let delay = pollDelay(envelope, deps.isVisible(), false, consecutiveReadErrors);
    for (const ask of asks.values()) {
      busy ||= ask.phase === "asking" || ask.phase === "accepted";
      if (sends && delay !== null && ask.phase === "waiting") {
        delay = Math.min(delay, Math.max(0, ask.due - deps.now()));
      }
    }
    return busy ? pollDelay(envelope, deps.isVisible(), true, consecutiveReadErrors) : delay;
  }

  async function poll() {
    cancelTimer();
    if (disposed || paused) {
      return;
    }
    reads += 1;
    const read = reads;
    const readController = new AbortController();
    activeAbort = readController;
    const onOwnerAbort = () => readController.abort();
    owner.signal.addEventListener("abort", onOwnerAbort, { once: true });
    let changed = false;
    let answered = false;
    try {
      const since = deps.since();
      const route = since === null ? stackRoute : `${stackRoute}&since=${since}`;
      const requestEtag = etagRoute === route ? etag : null;
      const response = await requests.readMetadata(
        (signal) => deps.request("GET", route, { etag: requestEtag, signal }),
        readController.signal,
      );
      if (disposed || read !== reads) {
        return;
      }
      if (response.status === 200 && isStackEnvelope(response.body)) {
        envelope = response.body;
        answeredSince = since;
        etag = response.etag;
        etagRoute = route;
        lastAnsweredAt = deps.now();
        error = null;
        consecutiveReadErrors = 0;
        changed = true;
        answered = true;
      } else if (response.status === 304) {
        answered = true;
        lastAnsweredAt = deps.now();
        consecutiveReadErrors = 0;
        if (answeredSince !== since) {
          answeredSince = since;
          changed = true;
        }
        // The answer held is the current one again, so a failure said before is over.
        if (error !== null) {
          error = null;
          changed = true;
        }
      } else {
        consecutiveReadErrors += 1;
        if (error === null) {
          // The route's own `error` is for `metab --api`, never the page's sentence.
          error = UNREADABLE;
          changed = true;
        }
      }
    } catch {
      if (disposed || read !== reads) {
        return;
      }
      consecutiveReadErrors += 1;
      if (error === null) {
        error = UNREADABLE;
        changed = true;
      }
    } finally {
      owner.signal.removeEventListener("abort", onOwnerAbort);
      if (activeAbort === readController) {
        activeAbort = null;
      }
    }
    const { failed, failedChanged } = finishRead(read, answered);
    if (failedChanged) {
      changed = true;
    }
    if (changed) {
      deps.render({ envelope, error, failed, since: answeredSince });
    }
    if (disposed || paused) {
      return;
    }
    askWhatIsDue();
    if (readAgain) {
      readAgain = false;
      return poll();
    }
    schedulePoll();
  }

  /**
   * Track *run* as the single active read without letting a superseded read clear a newer one.
   *
   * @param {Promise<void>} run
   */
  function trackRead(run) {
    /** @type {Promise<void>} */
    const tracked = run.finally(() => {
      if (activeRead === tracked) {
        activeRead = null;
      }
    });
    activeRead = tracked;
    return tracked;
  }

  /**
   * The repository's saved GitHub data was cleared, from whichever surface: the stack's
   * tag, its members' asks, and the read on its way are from before, so they go and the
   * stack is read again. What the page shows stays until that read answers.
   */
  function savedDataCleared() {
    if (disposed) {
      return;
    }
    deps.keep?.clear();
    cancelTimer();
    readAgain = false;
    activeAbort?.abort();
    etag = null;
    etagRoute = null;
    lastAnsweredAt = null;
    asks.clear();
    probedAt = null;
    if (paused) {
      dirty = true;
      return;
    }
    void trackRead(poll());
  }
  const unsubscribeSavedData = deps.savedData?.subscribe(savedDataCleared) ?? (() => {});

  /**
   * Read the stack now, as the first read and a page coming back into sight do.
   *
   * @param {{skipIfFresh?: boolean}} [startOpts]
   */
  function start(startOpts = {}) {
    if (disposed || paused) {
      return Promise.resolve();
    }
    cancelTimer();
    const currentSince = deps.since();
    if (
      startOpts.skipIfFresh === true &&
      !dirty &&
      envelope !== null &&
      (currentSince === null || currentSince === envelope.comparison?.key) &&
      freshnessRemainingMs() > 0
    ) {
      const remaining = freshnessRemainingMs();
      schedulePoll(remaining > 0 ? remaining : null);
      return Promise.resolve();
    }
    if (activeRead !== null) {
      readAgain = true;
      return activeRead;
    }
    return trackRead(poll());
  }

  /**
   * Pause polling timers and cancel the active GET read without disposing the controller or
   * unsubscribing `savedData`.
   */
  function pause() {
    if (disposed || paused) {
      return;
    }
    paused = true;
    cancelTimer();
    readAgain = false;
    activeAbort?.abort();
  }

  /**
   * Resume a paused controller, optionally polling immediately when stale or empty.
   *
   * @param {{pollIfStale?: boolean}} [options]
   */
  function resume({ pollIfStale = false } = {}) {
    if (disposed || !paused) {
      return;
    }
    paused = false;
    const wasDirty = dirty;
    dirty = false;
    if (!deps.isVisible()) {
      dirty = wasDirty;
      return;
    }
    const remaining = freshnessRemainingMs();
    const stale = wasDirty || envelope === null || remaining <= 0;
    if ((pollIfStale && stale) || envelope === null || wasDirty) {
      void start();
    } else {
      schedulePoll(remaining > 0 ? remaining : null);
    }
  }

  /**
   * Probe whether *earlierKey* is still retained on the server under the controller's
   * single-flight ownership, superseding any in-flight poll and keeping `envelope`,
   * `answeredSince`, `etag`, `etagRoute`, and `error` single-sourced.
   *
   * @param {string} earlierKey
   * @param {(
   *   probed: ReturnType<typeof earlierProbeResult>,
   *   commit: (nextEnvelope: StackEnvelope) => StackModel,
   * ) => "applied" | "repoll" | "retired" | "ignore"} onProbed
   */
  function probe(earlierKey, onProbed) {
    if (disposed || paused) {
      return Promise.resolve();
    }
    cancelTimer();
    readAgain = false;
    activeAbort?.abort();
    reads += 1;
    const read = reads;
    const readController = new AbortController();
    activeAbort = readController;
    const onOwnerAbort = () => readController.abort();
    owner.signal.addEventListener("abort", onOwnerAbort, { once: true });
    const route = `${stackRoute}&since=${earlierKey}`;
    return trackRead(
      (async () => {
        let applied = false;
        let repoll = false;
        try {
          const response = await requests.readMetadata(
            (signal) => deps.request("GET", route, { etag: null, signal }),
            readController.signal,
          );
          if (disposed || read !== reads) {
            return;
          }
          const probed = earlierProbeResult(earlierKey, response);
          if (probed.outcome !== "unknown") {
            const decision = onProbed(probed, (nextEnvelope) => {
              envelope = nextEnvelope;
              answeredSince = earlierKey;
              etag = response.etag;
              etagRoute = route;
              lastAnsweredAt = deps.now();
              error = null;
              consecutiveReadErrors = 0;
              const { failed } = finishRead(read, true);
              applied = true;
              return { envelope, error, failed, since: answeredSince };
            });
            repoll = decision === "repoll";
          }
        } catch {
          if (disposed || read !== reads) {
            return;
          }
          // Temporarily unknown: retain the current comparison and controller state.
        } finally {
          owner.signal.removeEventListener("abort", onOwnerAbort);
          if (activeAbort === readController) {
            activeAbort = null;
          }
        }
        if (disposed || read !== reads) {
          return;
        }
        if (applied) {
          askWhatIsDue();
        }
        if (repoll || readAgain) {
          readAgain = false;
          return poll();
        }
        schedulePoll();
      })(),
    );
  }

  /** The browser's network came or went: online resets backoff/asks and polls; offline stops waiting-ask wakeups. */
  function onConnectivityChange() {
    if (disposed || paused) {
      return Promise.resolve();
    }
    if (online()) {
      consecutiveReadErrors = 0;
      for (const [key, ask] of asks) {
        if (ask.phase === "waiting" || ask.phase === "failed") {
          asks.delete(key);
        }
      }
      if (failedShown !== "[]") {
        failedShown = "[]";
        deps.render({ envelope, error, failed: [], since: answeredSince });
      }
      return start();
    }
    if (activeRead === null) {
      schedulePoll();
    }
    return Promise.resolve();
  }

  return Object.freeze({
    start,
    pause,
    resume,
    probe,
    reading: () => activeRead !== null,
    onConnectivityChange,
    /** Ask again for each member whose fetch failed, as the reader's Retry does. */
    retry() {
      if (disposed || paused) {
        return Promise.resolve();
      }
      consecutiveReadErrors = 0;
      for (const [key, ask] of asks) {
        if (ask.phase === "failed") {
          asks.delete(key);
        }
      }
      if (failedShown !== "[]") {
        failedShown = "[]";
        deps.render({ envelope, error, failed: [], since: answeredSince });
      }
      return start();
    },
    envelope: () => envelope,
    dispose() {
      disposed = true;
      paused = false;
      unsubscribeSavedData();
      owner.abort();
      cancelTimer();
    },
  });
}

/**
 * The members in the one order every surface lists a stack's in, the top first
 * (`stackMenuOrder`).
 *
 * @param {StackEnvelope | null} envelope
 * @returns {StackMember[]}
 */
export function topFirst(envelope) {
  const members = envelope?.members ?? [];
  const byNumber = new Map(members.map((member) => [member.number, member]));
  const stack = {
    number: envelope?.number ?? 0,
    base_ref: envelope?.base_ref ?? "",
    open: envelope?.open ?? false,
    pulls: members.map((member) => member.number),
    titles: members.map((member) => member.title),
  };
  return stackMenuOrder(stack).flatMap((number) => byNumber.get(number) ?? []);
}

/**
 * Whether *value* is the stack route's answer, as far as the page reads it.
 *
 * @param {unknown} value
 * @returns {value is StackEnvelope}
 */
export function isStackEnvelope(value) {
  const answer = /** @type {Partial<StackEnvelope> | null} */ (value);
  return (
    answer !== null &&
    typeof answer === "object" &&
    (answer.state === "absent" || answer.state === "pending" || answer.state === "current") &&
    Array.isArray(answer.members) &&
    Array.isArray(answer.files) &&
    Array.isArray(answer.pending) &&
    Array.isArray(answer.lacking)
  );
}

/**
 * @typedef {import("./pull-stacks.js").NativeStack} NativeStack
 * @typedef {import("./stack-member-row.js").StackMemberLine} StackMemberLine
 * @typedef {{state: import("./pull-state.js").PullState, title?: string | null} | null} ListedPull
 */

/**
 * The stack numbered *number* in the Pulls tab's snapshot of the repository's stacks
 * (`watchStacks`), or null where the snapshot does not hold it.
 *
 * @param {import("./pull-stacks.js").StackIndex} index
 * @param {number} number
 * @returns {NativeStack | null}
 */
export function knownStack(index, number) {
  for (const stacks of index.byPull.values()) {
    const found = stacks.find((stack) => stack.number === number);
    if (found !== undefined) {
      return found;
    }
  }
  return null;
}

/**
 * The members as the header lists them, top first, each a member row's line
 * (stack-member-row.js): the stack's answer's once it names them, and before that the
 * stack the Pulls tab knows (*known*), titled and stated as its lists last read them
 * (*listed*), so the list the answer lands on is the list the first paint drew. Null while
 * neither names a member.
 *
 * A member's author is the answer's, its record's or else its cached list row's
 * (pull_stack.py), and before the answer the one the stack menu draws, the stacks route's
 * (`stackMemberAuthor`), read from the same cached list. The answer's falls back to the
 * stacks route's too, so an answer never takes away an author the first paint drew; neither
 * names one for a member with no record and no cached row.
 *
 * @param {StackEnvelope | null} envelope
 * @param {NativeStack | null} known
 * @param {(number: number) => ListedPull} listed
 * @returns {StackMemberLine[] | null}
 */
export function memberLines(envelope, known, listed) {
  const members = envelope?.members ?? [];
  /** @param {number} number */
  const knownTitle = (number) => known?.titles?.[known.pulls.indexOf(number)] ?? null;
  /** @param {number} number */
  const author = (number) => {
    const at = known === null ? -1 : known.pulls.indexOf(number);
    return known === null || at < 0 ? null : stackMemberAuthor(known, at, null);
  };
  if (members.length > 0) {
    // A member whose record the server has not read yet keeps the title and the state the
    // Pulls tab gave it, so the answer that says it is being fetched blanks no row.
    return topFirst(envelope).map((member) => ({
      number: member.number,
      place: stackPosition(member.place - 1, members.length),
      title: member.title ?? knownTitle(member.number) ?? listed(member.number)?.title ?? null,
      state: member.state ?? listed(member.number)?.state ?? null,
      author: member.author
        ? { login: member.author, avatar: member.avatar ?? null }
        : author(member.number),
    }));
  }
  if (known === null || known.pulls.length === 0) {
    return null;
  }
  return stackMenuOrder(known).map((number) => {
    const at = known.pulls.indexOf(number);
    const row = listed(number);
    return {
      number,
      place: stackPosition(at, known.pulls.length),
      title: knownTitle(number) ?? row?.title ?? null,
      state: row?.state ?? null,
      author: author(number),
    };
  });
}

/**
 * The tally that leads the row of ages, where a pull request's state badge is
 * (docs/design-system.md, "The Stack Page"): a badge for each state some member is in, in
 * its state's ink, in the order a stack's members run from its top (`STACK_STATE_ORDER`),
 * "5 Pulls Draft", "2 Pulls Open", and none for a state no member is in, nor while the
 * answer is on its way. A badge's `words` are its count, its noun, and its state's word, and
 * its `label` is those said together, so the badge drawn from the words (`tallyBadge`) and
 * its name never differ.
 *
 * @param {StackEnvelope | null} envelope
 * @returns {Array<{state: import("./pull-state.js").PullState, words: [string, string, string], label: string}>}
 */
export function stateTally(envelope) {
  if (envelope === null) {
    return [];
  }
  return STACK_STATE_ORDER.flatMap((state) => {
    const count = envelope.states[state];
    if (count === 0) {
      return [];
    }
    /** @type {[string, string, string]} */
    const words = [String(count), count === 1 ? "Pull" : "Pulls", PULL_STATES[state].label];
    return [{ state, words, label: words.join(" ") }];
  });
}

/**
 * One badge of the tally (`stateTally`), a state's badge (`stateBadge`) whose words are
 * apart: the noun is a part of its own, which a row too narrow for a tally of every state
 * leaves out, "12 Merged", so the four badges still differ by their words and not by ink
 * alone (github/styles.css, `.github-pull-stack-tally-noun`). Its tooltip is its whole
 * label, which the shell shows only while the badge is cut short (docs/design-system.md,
 * "Tooltips Add Information").
 *
 * @param {ReturnType<typeof stateTally>[number]} badge
 */
export function tallyBadge({ state, words: [count, noun, word], label }) {
  const badge = stateBadge(state, label);
  badge.replaceChildren(
    `${count} `,
    h("span", { class: "github-pull-stack-tally-noun" }, [`${noun} `]),
    word,
  );
  badge.dataset.tipText = label;
  return badge;
}

/**
 * One actor of the stack's sentence: the pull request page's (`authorLabel`), its name its
 * own tooltip, which the shell shows only while the name is cut short (docs/design-system.md,
 * "Tooltips Add Information"). A sentence of several names cuts each to its floor in a
 * narrow pane, an avatar and a letter or two (github/styles.css, `.github-pull-identity`).
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {StackPerson} actor
 */
export function sentenceActor(mb, actor) {
  const identity = authorLabel(mb, actor.login, actor.avatar, "", { loading: "eager" });
  const name = identity.querySelector(".github-pull-author");
  if (name instanceof HTMLElement) {
    name.dataset.tipText = actor.login;
  }
  return identity;
}

/**
 * The author's row's sentence, a pull request's said of the stack (`headerSentence`): every
 * member's author, each once, top first, and the commits of the members the top contains,
 * "wants to merge 12 commits", "want to merge" after two or more; once every member is
 * merged, every merger, "merged 12 commits", and none where no merger is known, so the
 * action is said alone rather than crediting the authors, as a pull request's is. Null while
 * the answer is on its way, and for a stack not merged whose authors are not known yet,
 * before any member's record or list row is read.
 *
 * @param {StackEnvelope | null} envelope
 * @returns {{actors: StackPerson[], action: string} | null}
 */
export function stackSentence(envelope) {
  if (envelope === null || envelope.members.length === 0) {
    return null;
  }
  const merged = envelope.states.merged === envelope.members.length;
  if (!merged && envelope.authors.length === 0) {
    return null;
  }
  return headerSentence(merged, envelope.authors, envelope.mergers, envelope.commits);
}

/**
 * The labels the Pulls tab's snapshot of the stack names (`labels` of the stacks route), the
 * members' each once, top first, before the stack's answer says them: by name alone, as a
 * cached list row gives them. Null where it does not know them all, as for a member with
 * neither a record nor a list row, so the labels row is held until the answer says.
 *
 * @param {NativeStack | null} known
 * @returns {Array<{name: string, color: null, description: null}> | null}
 */
export function knownLabels(known) {
  if (known === null || !Array.isArray(known.labels)) {
    return null;
  }
  const names = new Set();
  for (const number of stackMenuOrder(known)) {
    const each = known.labels[known.pulls.indexOf(number)];
    if (!Array.isArray(each)) {
      return null;
    }
    for (const name of each) {
      names.add(name);
    }
  }
  return [...names].map((name) => ({ name, color: null, description: null }));
}

/**
 * The size line's counts for the comparison drawn, as `mb.changeSizeLine` takes them: the
 * commits and the sizes of the answer that names it (`StackBody`'s `answer`), each left out
 * while not known, and the files its Diff summary counts.
 *
 * @param {StackEnvelope | null} answer
 * @param {number | null} files
 */
export function stackSizeInput(answer, files) {
  const commits = answer?.commits ?? null;
  const size = answer?.size ?? null;
  return {
    ...(commits === null ? {} : { commits }),
    files,
    pushedBytes: size?.pushed_bytes ?? null,
    diffBytes: size?.diff_bytes ?? null,
  };
}

/**
 * The header a paint draws, row by row, a pull request's page's header made of the parts a
 * stack has, in the five-tier order (docs/design-system.md, "Page Headers" and
 * arch-plugin-github-interface.md, "The Stack Page"):
 * 1. its title and its View on GitHub button (`title`);
 * 2. the author and ages row (`meta`): its sentence (`stackSentence`), when a member was last
 *    opened and last updated (`ages`), and the offline note when needed;
 * 3. the unified badges and labels row (`labels`): led by the tally of its members' states
 *    (`stateTally`) followed by the union of labels its members carry, each once;
 * 4. the merge the stack makes (`merge`);
 * 5. the status line (`status`, only while it has something to say), the size line (`size`),
 *    the members toggle (`members`, "**12** Pulls"), and the Diff summary (`summary`).
 * `comparison` says whether the size line and the Diff summary hold the comparison's pending
 * placeholder (`pending`), their lines (`drawn`), or are not there (`none`), for a stack that
 * cannot be shown as one comparison and has none drawn.
 *
 * Every row but the status line is decided at first paint, as a pull request's are: the
 * members and the labels from what the Pulls tab knows of the stack (`knownLabels`), and the
 * rest held a line tall until the answer fills them. The members' toggle is held, its words
 * empty, while neither the Pulls tab nor the answer names a member. The unified badges and
 * labels row (`labels`) is always present because every loaded stack carries state tally badges.
 * Until the answer the page is `cold`, held out of sight for the quiet period as a pull
 * request's page with no record in hand is (`.github-pull-cold`), so an answer that lands
 * within it is the first header the reader sees.
 *
 * The notice gives the oldest cached record's fetch when the browser reports no network
 * (*offline*) and a member's record needs refreshing (`pending`).
 *
 * @param {StackEnvelope | null} envelope
 * @param {NativeStack | null} known
 * @param {(number: number) => ListedPull} listed
 * @param {StackNotice[]} status
 * @param {boolean} drawn Whether a comparison is drawn.
 * @param {number} nowMs The time the note's age is said at.
 * @param {boolean} [offline] Whether the browser reports no network.
 */
export function stackHeader(envelope, known, listed, status, drawn, nowMs, offline = false) {
  const members = memberLines(envelope, known, listed);
  const base = envelope?.base_ref ?? known?.base_ref ?? null;
  const head = envelope?.head_ref ?? null;
  /** @type {"pending" | "drawn" | "none"} */
  const comparison = drawn
    ? "drawn"
    : envelope === null || envelope.state !== "absent"
      ? "pending"
      : "none";
  const tally = stateTally(envelope);
  const labels =
    (envelope?.labels ?? knownLabels(known))?.map((label) => describeLabel(label)) ?? null;
  const sized = comparison === "none" ? [] : ["size"];
  const hasBadgesOrLabels =
    envelope === null || tally.length > 0 || labels === null || labels.length > 0;
  return {
    cold: envelope === null,
    rows: [
      "title",
      "meta",
      ...(hasBadgesOrLabels ? ["labels"] : []),
      "merge",
      ...(status.length === 0 ? [] : ["status"]),
      ...sized,
      ...(members === null && envelope !== null ? [] : ["members"]),
      ...(comparison === "none" ? [] : ["summary"]),
    ],
    tally,
    ages: envelope === null ? null : { opened: envelope.opened_at, updated: envelope.updated_at },
    sentence: stackSentence(envelope),
    note:
      offline && envelope !== null && envelope.pending.length > 0 && envelope.fetched_at !== null
        ? offlineFetchNote(relativeAge(envelope.fetched_at, nowMs))
        : null,
    labels,
    members,
    merge: head === null || base === null ? null : { head, base },
    status,
    comparison,
  };
}

/**
 * The diff view's comparison for the stack's: direct, since the bottom's merge base is an
 * ancestor of the top's head, at the routes the answer names, and with no View file controls,
 * since no one branch holds a stack.
 *
 * @param {StackComparison} comparison
 */
export function diffComparison(comparison) {
  return {
    left: comparison.left,
    right: comparison.right,
    base_policy: /** @type {const} */ ("direct"),
    route: comparison.route,
    image_route: comparison.image_route,
    rendered_route: comparison.rendered_route,
    branch: null,
  };
}

/**
 * What the page passes the diff view's `render` for Docs or Changes: a pull request's Docs
 * and Changes drawings (diff-drawing.js), with no summary of the diff's own, since the
 * header has it, and the first screen's Markdown waiting for Rendered at most
 * `CHANGES_FIRST_SCREEN_MS`, while the page holds the diff out of sight. Changes takes the
 * comparison the Diff summary read (*raw*) and keeps the reader's File type choice across
 * tabs; Docs reads its documents itself.
 *
 * @param {"docs" | "changes"} tab
 * @param {StackComparison} comparison
 * @param {{signal: AbortSignal, raw?: unknown, types?: string[] | null,
 *   onTypes?: (types: string[] | null) => void,
 *   onDocument?: (document: unknown) => void}} using
 */
export function diffDrawing(tab, comparison, using) {
  return {
    comparisonSignal: using.signal,
    comparison: diffComparison(comparison),
    ...(using.raw === undefined ? {} : { raw: using.raw }),
    summary: false,
    ...(tab === "docs"
      ? {
          group: DOCS_GROUP,
          ...DOCS_DRAWING,
          emptyText: "No documents changed in this stack.",
        }
      : {
          ...CHANGES_DRAWING,
          ...(using.types === undefined ? {} : { types: using.types }),
          ...(using.onTypes === undefined ? {} : { onTypes: using.onTypes }),
        }),
    ...(using.onDocument === undefined ? {} : { onDocument: using.onDocument }),
    markdownHoldMs: CHANGES_FIRST_SCREEN_MS,
  };
}

/**
 * Mount a stack's page.
 *
 * @param {HTMLElement} container
 * @param {MetabrowserPublicRenderContext} ctx The shell's: the stack's number, the route's
 *   tab, and `open`, which goes to a tab of this page or to a member's page.
 * @param {MetabrowserPublicSdk} mb
 */
export function mountStackPage(container, ctx, mb) {
  const requests = createOperationalRequests(mb.errors);
  const number = Number(ctx.number);
  const given = /** @type {{open?: unknown}} */ (ctx).open;
  /** @type {(route: {number: number, tab: string, file?: string, stack?: boolean}) => Promise<unknown>} */
  const openRoute =
    typeof given === "function"
      ? /** @type {(route: {number: number, tab: string, file?: string, stack?: boolean}) => Promise<unknown>} */ (
          given
        )
      : async () => undefined;
  const listening = new AbortController();
  let sessionAbort = new AbortController();
  let pageSuspended = false;
  let disposed = false;
  let cancelled = false;
  container.classList.add("github-pull", "github-pull-stack-page");

  /** @param {{number: number, tab: string, file?: string, stack?: boolean}} route */
  const open = (route) => {
    const warmup = warmupOf(mb);
    const openGen = warmup?.pauseForNavigation?.("stack-tab");
    void Promise.resolve(openRoute(route)).finally(() => {
      resumeWarmupIfCurrent(warmup, openGen);
    });
  };

  /**
   * @param {{number: number, tab: string, file?: string, stack?: boolean}} route
   * @param {string} href
   * @param {string} className
   * @param {Array<Node | string>} children
   */
  function link(route, href, className, children) {
    const anchor = h("a", { href, class: className }, children);
    anchor.addEventListener(
      "click",
      (event) => {
        if (isPlainClick(event)) {
          event.preventDefault();
          open(route);
        }
      },
      { signal: listening.signal },
    );
    return anchor;
  }

  /**
   * Put *nodes* in *parent* when they are not what it holds already, so a paint that
   * changes nothing moves no node and takes no focus.
   *
   * @param {HTMLElement} parent
   * @param {Array<Node>} nodes
   */
  function place(parent, nodes) {
    const held = [...parent.childNodes];
    if (held.length !== nodes.length || held.some((node, at) => node !== nodes[at])) {
      parent.replaceChildren(...nodes);
    }
  }

  // The header: a pull request's page's (docs/design-system.md, "Page Headers"), made of
  // the rows a stack has, in the shared 5-tier hierarchy (`stackHeader`).
  const {
    header,
    meta,
    labels: { row: labelsRow, list: labelList },
    branches: branchesRow,
    status,
    size: sizeRow,
    summary: summaryRow,
  } = pageHeaderParts();
  // Tier 2 holds a hidden chip-height strut (`rowStrut`) matching a pull request's stack chip
  // slot, and Tier 3 (`labelsRow`) unites the state tally badges (`tallySlot`) and union labels.
  const tallySlot = h("span", { class: "github-pull-stack-tally" });
  const metaStrut = rowStrut();
  // The Layers glyph in the title's icon slot, where a pull request's state is, then the
  // stack's label, its number where a pull request's is.
  const layersMarkup = mb.pulseGlyph?.("layers") || "";
  const layers = layersMarkup
    ? new DOMParser().parseFromString(layersMarkup, "text/html").body.firstElementChild
    : null;
  const { heading: title } = titleHeading(
    h(
      "span",
      { class: "github-pull-state-icon github-pull-stack-title-icon", "aria-hidden": "true" },
      [layers === null ? null : document.importNode(layers, true)],
    ),
    [STACK_OVERVIEW],
    number,
  );
  // View on GitHub, beside the number: the SDK's control, which asks the server where this
  // page's address goes (`/api/counterpart`), the stack's own page.
  const counterpartSlot = h("span", { class: "view-header-end", "data-counterpart": "" });
  const titleActions = h("span", { class: "github-pull-title-actions" }, [counterpartSlot]);
  const titleRow = h("div", { class: "github-pull-title-row" }, [titleActions, title]);
  // The members, top first, each the stack menu's member row, so the stack reads here as
  // it does under a pull request's stack button. They sit on the page's ground with no card,
  // as the Diff summary's files under its toggle do; the border is the popover menu's alone
  // (the owner's word of 2026-11-26). No member is this page, so none is marked. They are shown by a toggle
  // above the Diff summary, "**12** Pulls", drawn as the summary's own header is, its words
  // and then the chevron, and closed at first, as the summary is; the reader's choice holds
  // for the page's life and is not saved.
  const memberList = h("ol", {
    class: "github-pull-stack-members",
    "aria-label": `Pull requests in ${stackLabel(number)}`,
  });
  const membersId = `github-pull-stack-members-${number}`;
  const membersBody = h(
    "div",
    {
      class: "github-pull-stack-members-body github-pull-stack-members-body-collapsed",
      id: membersId,
    },
    [memberList],
  );
  const membersWords = h("span", { class: "github-pull-stack-members-count" });
  const chevronSvg = mb.icons?.toggle
    ? new DOMParser().parseFromString(mb.icons.toggle, "text/html").body.firstElementChild
    : null;
  const chevron = () => (chevronSvg === null ? null : document.importNode(chevronSvg, true));
  const membersToggle = h(
    "button",
    {
      type: "button",
      class: "summary-toggle github-pull-stack-members-toggle disclosure-toggle collapsed",
      "aria-expanded": "false",
      "aria-controls": membersId,
    },
    [
      membersWords,
      h("span", { class: "summary-toggle-chevron", "aria-hidden": "true" }, [chevron()]),
    ],
  );
  const membersRow = h("div", { class: "github-pull-stack-members-row page-header-line" }, [
    membersToggle,
    membersBody,
  ]);
  let membersOpen = false;
  membersToggle.addEventListener(
    "click",
    () => {
      membersOpen = !membersOpen;
      showMembers();
    },
    { signal: listening.signal },
  );
  // The branches line holds the merge the stack makes, its top member's head → its base, a
  // line tall while the answer that names the head is on its way. The status line is there
  // only while it has something to say.
  status.hidden = true;
  status.classList.add("github-pull-stack-status");
  const { summary: summaryPending, size: sizePending } = summaryPlaceholders();
  const tabBar = h("div", { class: "tab-bar", role: "tablist", "aria-label": "Stack" });
  const tabColumn = h("div", { class: "page-reading-column" }, [tabBar]);
  // In the reading column until a diff tab draws (`bodyInColumn`), as a pull request's is.
  const body = h("div", { class: "github-pull-body github-pull-body-tabbed page-reading-column" });
  const bodyProgress = mb.createLoadingProgress("missing", "Loading the stack comparison");
  const headerProgress = mb.createLoadingProgress("updating", "Updating the stack comparison");
  const eyebrow = detailEyebrow({ entity: "pull", mb, signal: listening.signal });
  const live = h("span", { class: "sr-only", "aria-live": "polite", "aria-atomic": "true" });
  container.replaceChildren(eyebrow.element, header, tabColumn, body, live);

  documentStacks.bindSavedData(mb.savedGitHubData);
  const cachedStack = documentStacks.get(number) ?? null;
  const initialStack = cachedStack?.fromPrefetch === true ? cachedStack : null;
  if (initialStack !== null) {
    documentStacks.set(number, { ...initialStack, fromPrefetch: false });
  }

  // The route's tab, "" for the front page, and the tab it shows, which the front page's
  // choice decides once the stack is read.
  let routeTab = typeof ctx.tab === "string" ? ctx.tab : "";
  /** @type {StackEnvelope | null} */
  let envelope = initialStack?.envelope ?? null;
  /** The guide the page shows (`guideShown`). @type {StackGuide | null} */
  let guide = envelope !== null ? guideShown(null, envelope) : null;
  let tab = shownTab(routeTab, envelope, guide);
  /** @type {string | null} */
  let error = null;
  /** @type {number[]} */
  let failed = [];
  // Reconnecting does not confirm a cached fetching flag; the next successful read does.
  let activityConfirmed = true;
  let connectionGeneration = 0;
  /** The stack as the Pulls tab knows it, and the repository its lists are of.
   * @type {NativeStack | null} */
  let known = null;
  /** @type {string | null} */
  let knownSource = null;
  /** What the body shows (`bodyPlan`). @type {StackBody} */
  let shown = NO_BODY;
  const createClaim = mb.createMountClaim ?? window.metabrowser.createMountClaim;
  /**
   * 3 independent sibling sub-tab slots (`guided`, `docs`, `changes`) inside `body`,
   * suspended in-flow so switching tabs for the same `shown.drawn.key` preserves mounted
   * diff and guided-review DOM trees with 0 rebuild.
   *
   * @typedef {"guided" | "docs" | "changes"} StackSubTabId
   * @typedef {{
   *   dispose?: () => void,
   *   suspend?: () => void,
   *   resume?: () => void,
   *   scrollToFile?: (path: string) => unknown,
   *   pathForSection?: (section: Element) => string | null,
   *   sectionForPath?: (path: string) => Element | null,
   * }} StackSlotHandle
   * @typedef {{
   *   id: StackSubTabId,
   *   host: HTMLElement,
   *   mounted: boolean,
   *   dirty: boolean,
   *   suspended: boolean,
   *   themeDirty: boolean,
   *   comparisonKey: string | null,
   *   renderedKey: string | null,
   *   renderAbort: AbortController | null,
   *   mountClaim: ReturnType<typeof createClaim>,
   *   handle: StackSlotHandle | null,
   * }} StackSubTabSlot
   */
  /** @type {Map<StackSubTabId, StackSubTabSlot>} */
  const slots = new Map();
  /** @type {StackSubTabId | null} */
  let activeSlotId = null;

  /** @param {Element} host @param {Node} node */
  function hostContains(host, node) {
    if (typeof host.contains === "function") {
      return host.contains(node);
    }
    for (
      let cur = node;
      cur !== null && cur !== undefined;
      cur = /** @type {Node} */ (cur.parentNode)
    ) {
      if (cur === host) {
        return true;
      }
    }
    return false;
  }

  /** @type {Map<Element, {suspend(): void, resume(): void, dispose(): void}>} */
  const noteDiagrams = new Map();

  /** @param {Element} prose */
  function disposeNoteDiagrams(prose) {
    noteDiagrams.get(prose)?.dispose();
    noteDiagrams.delete(prose);
  }

  /** @param {HTMLElement} prose */
  function drawNoteDiagrams(prose) {
    disposeNoteDiagrams(prose);
    if (
      typeof prose.querySelector !== "function" ||
      prose.querySelector('pre[lang="mermaid"]') === null ||
      typeof mb.plugins?.load !== "function"
    ) {
      return;
    }
    let diagramDisposed = false;
    let diagramSuspended = pageSuspended;
    /** @type {{suspend?: () => void, resume?: () => void, dispose(): void} | null} */
    let drawn = null;
    noteDiagrams.set(prose, {
      suspend() {
        diagramSuspended = true;
        drawn?.suspend?.();
      },
      resume() {
        diagramSuspended = false;
        drawn?.resume?.();
      },
      dispose() {
        diagramDisposed = true;
        drawn?.dispose();
        drawn = null;
      },
    });
    void mb.plugins
      .load("markdown")
      .then((markdown) => {
        if (!diagramDisposed && !listening.signal.aborted) {
          drawn = markdown.drawDiagrams(prose, { isolated: true });
          if (diagramSuspended) {
            drawn?.suspend?.();
          }
        }
      })
      .catch((error) => {
        console.warn("metabrowser github: a stack note's diagrams could not be drawn", error);
      });
  }

  /** @param {StackSubTabSlot} slot */
  function refreshSlotTheme(slot) {
    for (const [prose] of [...noteDiagrams.entries()]) {
      if (hostContains(slot.host, prose)) {
        drawNoteDiagrams(/** @type {HTMLElement} */ (prose));
      }
    }
    if (
      typeof slot.host.querySelector === "function" &&
      slot.host.querySelector(".kpress-math-render") !== null
    ) {
      if (typeof mb.kpressInitMath === "function") {
        void mb.kpressInitMath(slot.host, { force: true });
      } else {
        const kpressMath =
          /** @type {{ kpressInitMath?: (el: Element, opts?: { force?: boolean }) => void }} */ (
            window
          ).kpressInitMath;
        if (typeof kpressMath === "function") {
          kpressMath(slot.host, { force: true });
        }
      }
    }
  }

  /** @returns {StackSubTabSlot | null} */
  function activeSlot() {
    return activeSlotId === null ? null : (slots.get(activeSlotId) ?? null);
  }

  /** @param {StackSubTabId} id @returns {StackSubTabSlot} */
  function ensureSlot(id) {
    let slot = slots.get(id);
    if (slot !== undefined) {
      if (slot.host.parentNode !== body) {
        body.append(slot.host);
      }
      return slot;
    }
    const host = h("div", {
      class: "github-pull-subtab",
      "data-subtab": id,
      "data-subtab-state": "suspended",
    });
    setSubTabHostState(host, "suspended");
    body.append(host);
    slot = {
      id,
      host,
      mounted: false,
      dirty: true,
      suspended: false,
      themeDirty: false,
      comparisonKey: null,
      renderedKey: null,
      renderAbort: null,
      mountClaim: createClaim(),
      handle: null,
    };
    slots.set(id, slot);
    return slot;
  }

  /** @param {StackSubTabSlot} slot */
  function suspendSlot(slot) {
    setSubTabHostState(slot.host, "suspended");
    if (!slot.mounted && slot.handle === null) {
      disposeSlot(slot.id);
      return;
    }
    if (!slot.suspended) {
      slot.suspended = true;
      slot.handle?.suspend?.();
    }
    for (const [prose, entry] of noteDiagrams) {
      if (hostContains(slot.host, prose)) {
        entry.suspend();
      }
    }
  }

  /** @param {StackSubTabSlot} slot */
  function resumeSlot(slot) {
    if (slot.suspended) {
      slot.suspended = false;
      slot.handle?.resume?.();
    }
    if (slot.id === "guided") {
      syncGuidedRevision();
    }
    if (slot.themeDirty) {
      slot.themeDirty = false;
      refreshSlotTheme(slot);
    } else {
      for (const [prose, entry] of noteDiagrams) {
        if (hostContains(slot.host, prose)) {
          entry.resume();
        }
      }
    }
    retellAges(mb, slot.host);
  }

  /** @param {StackSubTabId} nextId */
  function activateSlot(nextId) {
    if (activeSlotId === nextId) {
      const existing = ensureSlot(nextId);
      if (!pageSuspended && existing.host.getAttribute("data-subtab-state") !== "active") {
        setSubTabHostState(existing.host, "active");
        scrollPlace?.invalidate?.();
      }
      return { slot: existing, switched: false };
    }
    if (activeSlotId !== null) {
      const outgoing = slots.get(activeSlotId);
      if (outgoing !== undefined) {
        suspendSlot(outgoing);
      }
    }
    const incoming = ensureSlot(nextId);
    activeSlotId = nextId;
    if (!pageSuspended) {
      setSubTabHostState(incoming.host, "active");
    }
    scrollPlace?.invalidate?.();
    return { slot: incoming, switched: true };
  }

  const pane = /** @type {HTMLElement | null} */ (
    typeof container.closest === "function" ? container.closest("[data-kpress-viewport]") : null
  );
  /** @type {ReturnType<typeof keepPlace> | null} */
  let scrollPlace = null;
  function attachScrollPlace() {
    if (pane === null || scrollPlace !== null || pageSuspended || listening.signal.aborted) {
      return;
    }
    scrollPlace = keepPlace(
      pane,
      body,
      () =>
        !pageSuspended &&
        !listening.signal.aborted &&
        (tab === "changes" || tab === "docs") &&
        onStackRoute(window.location.pathname, number, tab),
      {
        pathOf: (block) => activeSlot()?.handle?.pathForSection?.(block) ?? null,
        sectionOf(path) {
          const section = activeSlot()?.handle?.sectionForPath;
          return typeof section === "function" ? section(path) : undefined;
        },
      },
      () => activeSlot()?.host ?? body,
    );
  }
  let keptThrough = false;
  let preservedGuideStep = 1;
  /** @type {StackTab | null} */
  let preservedTab = null;
  /** @type {{file: string | null} | null} */
  let preservedFocus = null;
  function clearHold() {
    scrollPlace?.keeper.readerMoved();
    keptThrough = false;
    preservedFocus = null;
  }
  let earlierProbeToken = 0;
  /** The guide's view while Guided Review is drawn, told each revision of the description
   * that carries the guide, and whether the stack has moved past the comparison drawn.
   * @type {{show: (revision: string | null, moved: boolean) => void,
   *   behind: (at: string | null) => void,
   *   currentStep: () => number} | null} */
  let guidedView = null;
  /** The revision of the guide read at the comparison drawn while that comparison was the
   * stack's current one. @type {string | null} */
  let guideRead = null;
  /** The allowlist a guide's notes are inserted through, loaded with the first guide.
   * @type {Promise<MetabrowserInertHtmlRuntime | null> | null} */
  let inertReady = null;
  /** What a note's links open (`linkNote`): `metabrowser.loadRepositoryLinks()`'s answer,
   * asked with the allowlist, or null.
   * @type {MetabrowserRepositoryLinksRuntime | null} */
  let repositoryLinks = null;
  /** Whether the page is held out of sight as cold: null before the first paint.
   * @type {boolean | null} */
  let coldHeld = null;
  let membersKey = "";
  /**
   * Each member's item and row (`stackMemberRow`), by number, kept while the member is, so
   * an answer that changes a line changes only its nodes and an author's avatar keeps its
   * image (docs/design-system.md, "A Repaint Keeps Its Images").
   * @type {Map<number, {item: HTMLElement, row: import("./stack-member-row.js").StackMemberRow}>}
   */
  const memberRows = new Map();
  let mergeKey = "";
  let agesKey = "";
  /** The ages shown on Tier 2 (`paintMeta`), kept while the same.
   * @type {HTMLElement[]} */
  let agesNodes = [];
  let metaKey = "";
  /** The sentence's actors, by login and avatar, kept while they are, so an avatar keeps its
   * image. @type {Map<string, HTMLElement>} */
  let actorNodes = new Map();
  let labelsKey = "";
  let countKey = "";
  /** The comparison read once for the Diff summary and Changes, by its key.
   * @type {{key: string, read: Promise<unknown>} | null} */
  let comparisonRead = null;
  /** The paths that read says the comparison changes, by its key (`changedPaths`): what a
   * note's path-relative link to one of them opens, the stack's Changes at it.
   * @type {{key: string, paths: ReadonlySet<string>} | null} */
  let changedFiles = null;
  /** Each note's prose the guide drew (`loadDrawProse`), by the comparison it was drawn for,
   * which `relinkNotes` reads again; weak, so a note the guide lets go is not held here.
   * @type {WeakMap<Element, StackComparison>} */
  const noteProses = new WeakMap();
  let noteViewsOpen = !window.MetabrowserSourcePinGuard?.hasChanged();
  window.addEventListener?.(
    "metabrowser:pin-changed",
    () => {
      noteViewsOpen = false;
      relinkNotes();
    },
    { signal: listening.signal, once: true },
  );
  /** The Diff summary: the comparison it is drawn for, the claim of its latest draw, its
   * mount, its file count for the size line, and whether its last draw failed. */
  let summary = {
    key: "",
    claim: 0,
    handle: /** @type {{suspend?: () => void, resume?: () => void, dispose: () => void} | null} */ (
      null
    ),
    files: /** @type {number | null} */ (null),
    failed: false,
  };
  /** Whether the drawn comparison changes a document (`changesDocuments`), null while not
   * known, so Docs is offered as a pull request's page offers it. @type {boolean | null} */
  let docsChanged = null;
  let docsFor = "";
  /** The reader's File type choice in Changes, kept across tabs as a pull request's is.
   * @type {string[] | null} */
  let diffTypes = null;
  const pageWarmup = warmupOf(mb);
  const mountWarmupGen = pageWarmup?.generation?.();
  let settledReady = false;
  let resolveReady = () => {};
  /** @type {Promise<void>} */
  const ready = new Promise((resolve) => {
    resolveReady = () => {
      if (!settledReady) {
        settledReady = true;
        resumeWarmupIfCurrent(pageWarmup, mountWarmupGen);
      }
      resolve(undefined);
    };
  });

  const take = h("button", { type: "button", class: "btn github-pull-stack-take" }, [
    "Show the new comparison",
  ]);
  take.addEventListener("click", () => takeComparison(), { signal: listening.signal });
  const earlier = /** @type {HTMLButtonElement} */ (
    h("button", { type: "button", class: "btn github-pull-stack-take" }, [
      "Show earlier comparison",
    ])
  );
  earlier.addEventListener("click", () => showEarlierComparison(), { signal: listening.signal });
  const retry = h("button", { type: "button", class: "btn github-pull-remedy" }, ["Retry"]);
  retry.addEventListener("click", () => retryStack(), { signal: listening.signal });
  /** The status line's numbered controls, as a pull request's (`numberHeaderControls`).
   * @type {Map<string, {handle: MetabrowserPublicPluginShortcutHandle, run: () => unknown}>} */
  const headerNumbers = new Map();
  // Each member's author, the stack menu's (`stackMemberIdentity`).
  const memberIdentity = stackMemberIdentity(mb);

  /** @param {number} member */
  function listed(member) {
    return listedState(knownSource, member);
  }

  function followCounterpart() {
    if (typeof mb.mountCounterpart === "function") {
      void mb.mountCounterpart(counterpartSlot, window.location.pathname);
    }
  }

  // Each member's readiness (row-readiness.js), at its line's end as in the stack menu: read
  // for the members the card lists, from the cache alone, when the browser is idle, again as
  // a member's record moves to a new head in the stack's answer, and otherwise at most once a
  // minute as the page polls, and kept for the document with what the Pulls tab and the stack
  // menus read. An SDK without `whenIdle` reads none, and the members draw no readiness.
  /** @type {ReturnType<typeof createRowReadiness> | null} */
  let memberReadiness = null;
  function createMemberReadiness() {
    if (typeof mb.whenIdle !== "function") {
      return null;
    }
    return createRowReadiness({
      requests,
      async read(numbers, signal) {
        const response = await fetch(`${PULL_STATUSES_ROUTE}?numbers=${numbers.join(",")}`, {
          signal,
        });
        return { status: response.status, body: response.ok ? await response.json() : null };
      },
      schedule: (callback) => mb.whenIdle(callback, { timeout: PREFETCH_IDLE_TIMEOUT_MS }),
      cancel: (cancel) => /** @type {() => void} */ (cancel)(),
      isVisible: () => !pageSuspended && document.visibilityState === "visible",
      now: () => Date.now(),
      changed: () => paintMembers(drawnLines),
    });
  }
  /** The members' lines last drawn, without their readiness. @type {StackMemberLine[] | null} */
  let drawnLines = null;
  /** Each member's record's head in the stack's answer last drawn. @type {Map<number, string | null>} */
  let memberHeads = new Map();

  /**
   * Each member as its readiness is read: its number and the state its line shows, with no
   * head. The head the stack's answer names is its record's, which can lag the head the list
   * of pull requests names and the server judges, so it gates nothing here: the member draws
   * the verdict on the head the server judged, as the Pulls row of it does.
   * @param {StackMemberLine} line
   * @returns {import("./row-readiness.js").ReadinessRow}
   */
  function readinessRow(line) {
    return { number: line.number, head: null, state: line.state };
  }

  /** @param {StackMemberLine[] | null} given */
  function paintMembers(given) {
    drawnLines = given;
    const rows = (given ?? []).map(readinessRow);
    // A member whose record moved to a new head since the answer last drawn may have a new
    // status with it: its readiness is read again.
    /** @type {Map<number, string | null>} */
    const heads = new Map();
    for (const line of given ?? []) {
      heads.set(
        line.number,
        envelope?.members.find((each) => each.number === line.number)?.head ?? null,
      );
    }
    const moved = [...heads].filter(
      ([number, head]) => memberHeads.has(number) && memberHeads.get(number) !== head,
    );
    memberHeads = heads;
    memberReadiness?.reread(
      moved.map(([number]) => number),
      knownSource,
    );
    memberReadiness?.refresh(rows, knownSource);
    const activeReadiness = memberReadiness;
    const lines =
      given === null || activeReadiness === null
        ? given
        : given.map((line, at) => ({
            ...line,
            readiness: activeReadiness.readiness(rows[at], knownSource),
          }));
    const key = JSON.stringify(lines);
    if (key === membersKey) {
      return;
    }
    membersKey = key;
    const drawn = (lines ?? []).map((line) => {
      let member = memberRows.get(line.number);
      if (member === undefined) {
        const anchor = link(
          { number: line.number, tab: "" },
          `/pull/${line.number}`,
          "menu-item",
          [],
        );
        // The stack menu's member row, its author drawn as the menu draws it.
        const row = stackMemberRow(anchor, mb.titleNodes, memberIdentity);
        member = { item: h("li", { class: "github-pull-stack-members-item" }, [anchor]), row };
        memberRows.set(line.number, member);
      }
      member.row.show(line);
      return member.item;
    });
    const kept = new Set((lines ?? []).map((line) => line.number));
    for (const number of [...memberRows.keys()]) {
      if (!kept.has(number)) {
        memberRows.delete(number);
      }
    }
    const shown = [...memberList.children];
    if (shown.length !== drawn.length || shown.some((item, at) => item !== drawn[at])) {
      memberList.replaceChildren(...drawn);
    }
  }

  /** @param {{head: string, base: string} | null} merge */
  function paintMerge(merge) {
    const key = JSON.stringify(merge);
    if (key === mergeKey) {
      return;
    }
    mergeKey = key;
    branchesRow.replaceChildren(
      ...(merge === null || typeof mb.mergeRefs !== "function"
        ? []
        : [
            mb.mergeRefs(
              { name: merge.head, ref: `refs/remotes/origin/${merge.head}` },
              { name: merge.base, ref: `refs/remotes/origin/${merge.base}` },
              { kind: "remote", size: "standard" },
            ),
          ]),
    );
  }

  /** Open or close the members, as the reader asked (`membersOpen`). */
  function showMembers() {
    membersToggle.setAttribute("aria-expanded", String(membersOpen));
    membersToggle.classList.toggle("collapsed", !membersOpen);
    membersToggle.classList.toggle("expanded", membersOpen);
    membersBody.classList.toggle("github-pull-stack-members-body-collapsed", !membersOpen);
  }

  /**
   * Tier 2 (Who & when): the stack's author sentence (`actorSentence`), each actor kept while
   * the same so its avatar keeps its image, followed by when a member was last opened and
   * updated (`pullAge`), the offline freshness note (`showNote`), and the chip-height strut.
   *
   * @param {ReturnType<typeof stackHeader>} model
   */
  function paintMeta(model) {
    const sentence = model.sentence;
    const sentenceKey = JSON.stringify(sentence);
    if (sentenceKey !== metaKey) {
      metaKey = sentenceKey;
      meta.details.hidden = sentence === null;
      /** @type {Map<string, HTMLElement>} */
      const kept = new Map();
      const nodes =
        sentence === null
          ? []
          : actorSentence(
              sentence.actors,
              (actor) => {
                const id = JSON.stringify([actor.login, actor.avatar]);
                const node = actorNodes.get(id) ?? sentenceActor(mb, actor);
                kept.set(id, node);
                return node;
              },
              actionText(sentence.action, sentence.actors.length > 0),
            );
      actorNodes = kept;
      place(meta.details, nodes);
    }
    const opened = model.ages?.opened ?? null;
    const updated = model.ages?.updated ?? null;
    const nextAgesKey = JSON.stringify([sentence !== null, opened, updated]);
    if (nextAgesKey !== agesKey) {
      agesKey = nextAgesKey;
      /** @type {Array<Node | string>} */
      const ages = [];
      if (opened !== null) {
        ages.push(`${sentence !== null ? " · " : ""}Last opened `, pullAge(mb, opened));
      }
      if (updated !== null) {
        ages.push(
          ages.length === 0 ? `${sentence !== null ? " · " : ""}Last update ` : " · Last update ",
          pullAge(mb, updated),
        );
      }
      agesNodes = agesLine(ages);
    } else {
      for (const node of agesNodes) {
        retellAges(mb, node);
      }
    }
    const hasPrimary = sentence !== null || agesNodes.length > 0;
    meta.primary.hidden = !hasPrimary;
    place(meta.primary, [meta.details, ...agesNodes]);
    showNote(meta, model.note, { sized: true, after: hasPrimary });
    place(meta.row, [meta.lead, metaStrut]);
  }

  /**
   * Tier 3 (Badges & labels): the state tally badges (`tallyBadge`) and the members' union
   * labels (`labelChip`) together on one unified wrapping chip row.
   *
   * @param {ReturnType<typeof stackHeader>} model
   */
  function paintLabels(model) {
    const key = JSON.stringify([model.tally, model.labels]);
    if (key !== labelsKey) {
      labelsKey = key;
      tallySlot.replaceChildren(...model.tally.map(tallyBadge));
      const chips = (model.labels ?? []).map((label) => labelChip(label));
      place(labelList, [...(model.tally.length === 0 ? [] : [tallySlot]), ...chips]);
    }
  }

  /**
   * The members toggle's words, a count summary's (docs/design-system.md, "Count Summaries
   * Bold Their Numbers"): "**12** Pulls". While no member is named the toggle holds its row,
   * out of sight and out of reach.
   *
   * @param {number | null} count
   */
  function paintMembersCount(count) {
    const key = String(count);
    if (key === countKey) {
      return;
    }
    countKey = key;
    membersToggle.classList.toggle("github-pull-stack-members-held", count === null);
    membersWords.replaceChildren(
      ...(count === null
        ? []
        : mb.countPartsNodes([
            { number: mb.formatInteger(count) },
            count === 1 ? " Pull" : " Pulls",
          ])),
    );
  }

  /** Each notice keeps its node while it exists.
   * @typedef {{row: HTMLElement, message: HTMLElement, copy: HTMLElement, key: string, notice: StackNotice}} NoticeRow
   * @type {Map<string, NoticeRow>}
   */
  const headerNotices = new Map();
  /** @type {Map<string, NoticeRow>} */
  const bodyNotices = new Map();

  /** @type {Map<string, string>} */
  const announcedNotices = new Map();
  /** @type {Map<StackNotice["kind"], string>} */
  let liveBatch = new Map();

  function announceNotices() {
    // Errors announce through their alert box; everything else uses this one live region.
    const current = new Map(
      [...headerNotices.values(), ...bodyNotices.values()]
        .filter(({ notice }) => notice.severity !== "error")
        .map(({ notice }) => [notice.kind, notice.text]),
    );
    const changed = [...current].filter(([kind, text]) => announcedNotices.get(kind) !== text);
    announcedNotices.clear();
    for (const [kind, text] of current) {
      announcedNotices.set(kind, text);
    }
    if (changed.length > 0) {
      liveBatch = new Map(changed);
      live.textContent = changed.map(([, text]) => text).join(" ");
    } else if ([...liveBatch].some(([kind, text]) => current.get(kind) !== text)) {
      liveBatch.clear();
      live.textContent = "";
    }
  }

  /**
   * Build one notice frame through `mb.renderInlineNotice` when available, falling back to
   * identical `.notice-row` + `.notice` markup in minimal harnesses.
   *
   * @param {StackNotice["severity"]} severity
   * @returns {{row: HTMLElement, message: HTMLElement, copy: HTMLElement}}
   */
  function createNoticeFrame(severity) {
    const copy = h("span");
    if (typeof mb.renderInlineNotice === "function") {
      const row = mb.renderInlineNotice({
        severity: severity ?? "neutral",
        text: "",
        doc: document,
      });
      row.classList.add("github-pull-stack-notice-row");
      const message = /** @type {HTMLElement} */ (row.firstElementChild);
      message.classList.add("github-pull-notice");
      if (severity !== "error") {
        // Non-error notices announce through the shared live region (`announceNotices`).
        message.removeAttribute("role");
      }
      message.replaceChildren(copy);
      return { row, message, copy };
    }
    const message = h("div", {
      class: "notice github-pull-notice",
      ...(severity === "error" ? { role: "alert" } : {}),
    });
    message.append(copy);
    const row = h("div", { class: "notice-row github-pull-stack-notice-row" }, [message]);
    return { row, message, copy };
  }

  /** Box each condition with its own remedy. Keep the separate progress shape in place
   * while it is active. The live region announces changed notices once.
   * @param {HTMLElement} parent
   * @param {StackNotice[]} notices
   * @param {Map<string, NoticeRow>} kept
   * @param {HTMLElement | null} progress
   */
  function paintNotices(parent, notices, kept, progress) {
    const kinds = new Set(notices.map((notice) => notice.kind));
    for (const kind of [...kept.keys()]) {
      if (!kinds.has(/** @type {StackNotice["kind"]} */ (kind))) {
        kept.delete(kind);
      }
    }
    for (const notice of notices) {
      let held = kept.get(notice.kind);
      if (held === undefined || held.notice.severity !== notice.severity) {
        const { row, message, copy } = createNoticeFrame(notice.severity);
        held = {
          row,
          message,
          copy,
          key: "",
          notice,
        };
        kept.set(notice.kind, held);
      }
      const key = JSON.stringify(notice);
      if (held.key !== key) {
        held.key = key;
        held.notice = notice;
        if (notice.severity === null) {
          held.message.removeAttribute("data-severity");
        } else {
          held.message.setAttribute("data-severity", notice.severity);
        }
        const words =
          notice.pulls === undefined
            ? [notice.text]
            : lackingParts(notice.pulls).map((part) =>
                typeof part === "number"
                  ? link({ number: part, tab: "files" }, `/pull/${part}/files`, "", [`#${part}`])
                  : part,
              );
        held.copy.replaceChildren(...words);
        const actionNodes =
          notice.action === "retry"
            ? [retry]
            : notice.action === "take"
              ? [take]
              : notice.action === "earlier"
                ? [earlier]
                : [];
        place(held.row, [held.message, ...actionNodes]);
      }
    }
    const rows = notices.map((notice) => /** @type {NoticeRow} */ (kept.get(notice.kind)).row);
    if (progress !== null) {
      rows.push(progress);
    }
    for (const child of [...parent.childNodes]) {
      if (!rows.includes(/** @type {HTMLElement} */ (child))) {
        child.remove();
      }
    }
    rows.forEach((row, index) => {
      const at = parent.childNodes[index] ?? null;
      if (at !== row) {
        parent.insertBefore(row, at);
      }
    });
    announceNotices();
  }

  /** @param {StackNotice[]} notices @param {boolean} updating */
  function paintStatus(notices, updating) {
    // Shortcut digits follow DOM order: Retry precedes Take, each beside its own copy.
    paintNotices(
      status,
      [
        ...notices.filter((notice) => notice.action !== "take" && notice.action !== "earlier"),
        ...notices.filter((notice) => notice.action === "take" || notice.action === "earlier"),
      ],
      headerNotices,
      updating ? headerProgress : null,
    );
    status.hidden = notices.length === 0 && !updating;
    /** @type {Map<string, {element: HTMLElement, run: () => unknown}>} */
    const numbered = new Map();
    if (notices.some((notice) => notice.action === "retry")) {
      numbered.set("remedy", { element: retry, run: retryStack });
    }
    if (notices.some((notice) => notice.action === "take")) {
      numbered.set("take", { element: take, run: takeComparison });
    } else if (notices.some((notice) => notice.action === "earlier")) {
      numbered.set("earlier", { element: earlier, run: showEarlierComparison });
    }
    if (!pageSuspended && !sessionAbort.signal.aborted) {
      numberHeaderControls(mb.shortcuts, headerNumbers, numbered, sessionAbort.signal);
    }
  }

  /**
   * Hold the header and the tab bar out of sight for the quiet period until the stack's
   * answer, and show them at once with the paint that has it.
   *
   * @param {boolean} cold
   */
  function holdCold(cold) {
    if (coldHeld === null) {
      coldHeld = cold;
    } else if (coldHeld && !cold) {
      coldHeld = false;
    } else {
      return;
    }
    for (const part of [header, tabColumn]) {
      part.classList.toggle("github-pull-cold", coldHeld);
    }
  }

  function isOffline() {
    const win =
      /** @type {{ navigator?: { onLine?: boolean }, __mbManualOffline?: boolean } | undefined} */ (
        typeof window !== "undefined" ? window : undefined
      );
    const nav = win?.navigator ?? globalThis.navigator;
    return (
      nav?.onLine === false ||
      win?.__mbManualOffline === true ||
      /** @type {{ __mbManualOffline?: boolean }} */ (globalThis).__mbManualOffline === true
    );
  }

  function paintHeader() {
    const repo = repoNameFromSource(knownSource ?? envelope?.github_url ?? null);
    if (repo !== null) {
      eyebrow.setRepo(repo);
    }
    const offline = isOffline();
    const rawNotices = statusNotices(envelope, shown, error, failed);
    // Tier 1: while offline with a rendered stack comparison already visible, suppress
    // noisy inline network/fetch banners and let Cloud Status (`github-stack`) hold them.
    const notices =
      offline && shown.drawn !== null
        ? rawNotices.filter((notice) => notice.kind !== "read" && notice.kind !== "failed")
        : rawNotices;
    const model = stackHeader(
      envelope,
      known,
      listed,
      notices,
      shown.drawn !== null,
      Date.now(),
      offline,
    );
    holdCold(model.cold);
    paintMeta(model);
    paintMembers(model.members);
    paintMembersCount(model.members?.length ?? null);
    paintMerge(model.merge);
    paintLabels(model);
    paintStatus(
      model.status,
      stackUpdating(envelope, shown, failed, !offline && activityConfirmed && error === null),
    );
    paintSummaryWait(model.comparison);
    paintSize();
    /** @type {Record<string, HTMLElement>} */
    const rows = {
      title: titleRow,
      meta: meta.row,
      labels: labelsRow,
      merge: branchesRow,
      status,
      size: sizeRow,
      members: membersRow,
      summary: summaryRow,
    };
    // The status line stays in the header while hidden, as a pull request's does, where it
    // would be: after the merge row.
    const after = model.rows.indexOf("merge") + 1;
    const names = model.rows.includes("status")
      ? model.rows
      : [...model.rows.slice(0, after), "status", ...model.rows.slice(after)];
    place(
      header,
      names.map((name) => rows[name]),
    );
    followCounterpart();
  }

  /**
   * The size line and the Diff summary's row while no summary is drawn: the shell's pending
   * placeholder while a comparison is on its way, as on a pull request's page, and empty
   * once a read of it failed or none is coming.
   *
   * @param {"pending" | "drawn" | "none"} comparison
   */
  function paintSummaryWait(comparison) {
    if (summary.handle !== null) {
      return;
    }
    const waits = comparison !== "none" && !summary.failed;
    delete sizeRow.dataset.sizeKey;
    if (waits) {
      if (summaryRow.firstChild !== summaryPending) {
        summaryRow.replaceChildren(summaryPending);
      }
      if (sizeRow.firstChild !== sizePending) {
        sizeRow.replaceChildren(sizePending);
      }
    } else {
      summaryRow.replaceChildren();
      sizeRow.replaceChildren();
    }
  }

  /**
   * The size line once the summary is drawn, a pull request's said of the comparison drawn
   * (`stackSizeInput`): "12 commits · 3 files changed · 6.5 KB compressed (30.4 KB raw
   * diff)", written only when it changes (`paintSizeLine`).
   */
  function paintSize() {
    if (
      summary.handle === null ||
      typeof mb.changeSizeLine !== "function" ||
      typeof mb.changeSizeLineNodes !== "function"
    ) {
      return;
    }
    paintSizeLine(mb, sizeRow, stackSizeInput(shown.answer, summary.files));
  }

  /**
   * The comparison whose first screen's Markdown this stack page asked for, and how to stop
   * it, for Changes' view and for Docs'.
   *
   * @type {Record<"concise" | "prefer-full", {key: string, controller: AbortController | null}>}
   */
  const markdownAsked = {
    concise: { key: "", controller: null },
    "prefer-full": { key: "", controller: null },
  };
  /** @type {{key: string, cancel: (() => void) | null}} */
  let docsPrefetch = { key: "", cancel: null };

  /**
   * Ask, once the browser is idle, for the first screen's rendered Markdown of *comparison*,
   * whose answer is *raw*, in the *view* its tab opens a document in, so the tab finds it
   * kept (`documentRendered`).
   *
   * @param {StackComparison} comparison
   * @param {unknown} raw
   * @param {"concise" | "prefer-full"} [opens]
   */
  function askMarkdown(comparison, raw, opens = "concise") {
    if (
      listening.signal.aborted ||
      (typeof mb.whenIdle !== "function" && warmupOf(mb)?.registerWarmup === undefined) ||
      typeof comparison.rendered_route !== "string" ||
      comparison.rendered_route === ""
    ) {
      return;
    }
    const target = diffComparison(comparison);
    const key = comparisonKey(target);
    const slot = markdownAsked[opens];
    if (slot.key === key) {
      return;
    }
    slot.controller?.abort();
    const controller = new AbortController();
    markdownAsked[opens] = { key, controller };
    const runPrefetch = (/** @type {AbortSignal | undefined} */ warmSignal) => {
      if (warmSignal?.aborted || controller.signal.aborted) {
        return;
      }
      const onWarmAbort = () => controller.abort();
      warmSignal?.addEventListener("abort", onWarmAbort, { once: true });
      const view =
        /** @type {{prefetchMarkdown?: (comparison: object, raw: unknown, signal: AbortSignal, view?: "concise" | "prefer-full") => Promise<void>} | null} */ (
          mb.getRegisteredView("diff", "diff")
        );
      if (typeof view?.prefetchMarkdown !== "function") {
        warmSignal?.removeEventListener("abort", onWarmAbort);
        return;
      }
      return Promise.resolve(view.prefetchMarkdown(target, raw, controller.signal, opens))
        .catch(() => {})
        .finally(() => {
          warmSignal?.removeEventListener("abort", onWarmAbort);
        });
    };
    const warmup = warmupOf(mb);
    const cancel =
      typeof warmup?.registerWarmup === "function"
        ? warmup.registerWarmup(
            "T3",
            `stack:${number}:md:${opens}`,
            ({ signal: s }) => runPrefetch(s),
            {
              scope: `stack:${number}`,
              timeoutMs: PREFETCH_IDLE_TIMEOUT_MS,
            },
          )
        : mb.whenIdle(() => void runPrefetch(undefined), { timeout: PREFETCH_IDLE_TIMEOUT_MS });
    controller.signal.addEventListener("abort", () => cancel(), { once: true });
  }

  /**
   * Read *comparison*'s whole or Docs-narrowed answer through `documentComparisons` so
   * switching tabs and revisiting the stack page answer immediately, including offline.
   *
   * @param {{prefetch: (comparison: any, signal: AbortSignal) => Promise<unknown>}} view
   * @param {StackComparison} comparison
   * @param {string | null} [group]
   */
  function readComparison(view, comparison, group = null) {
    const target =
      group === null ? diffComparison(comparison) : { ...diffComparison(comparison), group };
    const key = comparisonKey(target);
    const read = documentComparisons.read(
      key,
      (signal) => Promise.resolve(view.prefetch(target, signal)),
      listening.signal,
    );
    if (group === null) {
      if (comparisonRead?.key !== comparison.key) {
        comparisonRead = { key: comparison.key, read };
        // A read that failed is not kept, so the next asks again. One that answered says what
        // the comparison changes, which the notes drawn before it read their links with again.
        read.then(
          (raw) => {
            const paths = changedPaths(raw);
            if (!listening.signal.aborted && comparisonRead?.read === read && paths !== null) {
              changedFiles = { key: comparison.key, paths };
              relinkNotes();
            }
          },
          () => {
            if (comparisonRead?.read === read) {
              comparisonRead = null;
            }
          },
        );
      }
      return comparisonRead.read;
    }
    return read;
  }

  /**
   * Warm the Docs comparison into `documentComparisons` and prefetch its first-screen
   * rendered Markdown when idle, once `view=types` confirms the stack changes a document.
   *
   * @param {MetabrowserPublicViewSpec} view
   * @param {StackComparison} comparison
   */
  function wantDocsComparison(view, comparison) {
    if (
      listening.signal.aborted ||
      tab === "docs" ||
      docsChanged !== true ||
      typeof view.prefetch !== "function"
    ) {
      return;
    }
    const target = { ...diffComparison(comparison), group: DOCS_GROUP };
    const key = comparisonKey(target);
    const kept = documentComparisons.held(key);
    if (kept !== undefined) {
      askMarkdown(comparison, kept, "prefer-full");
      return;
    }
    const warmup = warmupOf(mb);
    if (
      docsPrefetch.key === key ||
      (typeof warmup?.registerWarmup !== "function" && typeof mb.whenIdle !== "function")
    ) {
      return;
    }
    docsPrefetch.cancel?.();
    const prefetchView =
      /** @type {{prefetch: (comparison: any, signal: AbortSignal) => Promise<unknown>}} */ (view);
    const runDocs = (/** @type {AbortSignal | undefined} */ warmSignal) => {
      if (docsPrefetch.key === key) {
        docsPrefetch.cancel = null;
      }
      if (listening.signal.aborted || warmSignal?.aborted) {
        return;
      }
      return readComparison(prefetchView, comparison, DOCS_GROUP).then(
        (raw) => {
          if (!listening.signal.aborted && !warmSignal?.aborted) {
            askMarkdown(comparison, raw, "prefer-full");
          }
        },
        () => {
          if (docsPrefetch.key === key) {
            docsPrefetch = { key: "", cancel: null };
          }
        },
      );
    };
    const cancel =
      typeof warmup?.registerWarmup === "function"
        ? warmup.registerWarmup("T3", `stack:${number}:docs`, ({ signal: s }) => runDocs(s), {
            scope: `stack:${number}`,
            timeoutMs: PREFETCH_IDLE_TIMEOUT_MS,
          })
        : mb.whenIdle(() => void runDocs(undefined), { timeout: PREFETCH_IDLE_TIMEOUT_MS });
    docsPrefetch = { key, cancel };
  }

  /**
   * What a note of the guide drawn at *comparison* describes, for its links
   * (static/repository-links.js): the comparison's head, the commit the guide reads, and the
   * paths it changes once read, so a path-relative link to a changed file opens it in the
   * stack's Changes.
   *
   * @param {StackComparison} comparison
   * @returns {MetabrowserRepositoryTextContext}
   */
  function noteText(comparison) {
    return changedFiles !== null && changedFiles.key === comparison.key
      ? { head: comparison.right, changes: { number, stack: true, files: changedFiles.paths } }
      : { head: comparison.right };
  }

  /**
   * Make a note's links open what *text* says they open, and mark each outside link as a
   * description's is. A pull request's or this stack's page opens in place through the
   * page's own `open`, which switches this page's tab without mounting it again; a commit's
   * or the list's through the shell's, which `enhance` falls back to. Each link that opens
   * here has its link card, registered with *prose*, the note's own element, which the
   * guide's end puts away (`disposeBody`).
   *
   * @param {Element} prose
   * @param {MetabrowserRepositoryTextContext} text
   */
  function linkNote(prose, text) {
    repositoryLinks?.enhance(prose, mb, {
      text,
      views: noteViewsOpen,
      open: (route) => {
        const opening = textRouteOpening(route);
        if (opening === null || listening.signal.aborted) {
          return false;
        }
        open(opening);
        return true;
      },
    });
    for (const anchor of prose.querySelectorAll("a[href]")) {
      mb.decorateExternalLink(/** @type {HTMLElement} */ (anchor), {});
    }
  }

  /**
   * Read the drawn notes' links again once the paths their comparison changes are read, so a
   * link to a changed file drawn before them becomes the stack's Changes in place, never at
   * its click: one pass for each read, over the notes the page shows.
   */
  function relinkNotes() {
    for (const prose of container.querySelectorAll(".kpress-prose")) {
      const drawnAt = noteProses.get(prose);
      if (drawnAt !== undefined && (!noteViewsOpen || drawnAt.key === changedFiles?.key)) {
        linkNote(prose, noteText(drawnAt));
      }
    }
  }

  /**
   * A read of *comparison* starts again, Changes's or a Retry's: a Diff summary whose last
   * draw failed is drawn again from it, as a pull request's page waits on its diff's read
   * (`summaryReading` in pull-page.js).
   *
   * @param {StackComparison} comparison
   */
  function summaryReading(comparison) {
    if (listening.signal.aborted || !summary.failed || summary.key !== comparison.key) {
      return;
    }
    summary = { ...summary, key: "", failed: false };
    paintSummaryWait("pending");
    void showSummary(comparison);
  }

  /**
   * Ask once per comparison whether it changes a document, through the diff view's
   * `typeCounts`, so Docs is offered as a pull request's page offers it.
   *
   * @param {MetabrowserPublicViewSpec} view
   * @param {StackComparison} comparison
   */
  function askDocs(view, comparison) {
    if (docsFor === comparison.key || typeof view.typeCounts !== "function") {
      return;
    }
    docsFor = comparison.key;
    docsChanged = null;
    void Promise.resolve(view.typeCounts(diffComparison(comparison), listening.signal)).then(
      (counts) => {
        if (!listening.signal.aborted && docsFor === comparison.key) {
          docsChanged = changesDocuments(counts);
          paintTabs();
          wantDocsComparison(view, comparison);
        }
      },
      // A count that did not come leaves Docs shown, and clears the latch so a later paint
      // or reconnect retries cleanly.
      () => {
        if (docsFor === comparison.key) {
          docsFor = "";
        }
      },
    );
  }

  /**
   * Draw the header's Diff summary for the comparison the body shows, once per comparison:
   * out of sight, then in the row's place in one step, so it moves nothing; a newer
   * comparison's replaces it the same way. One that draws nothing empties the row.
   *
   * @param {StackComparison} comparison
   */
  async function showSummary(comparison) {
    if (listening.signal.aborted || summary.key === comparison.key) {
      return;
    }
    const claim = summary.claim + 1;
    summary = { ...summary, key: comparison.key, claim, failed: false };
    const owns = () => !listening.signal.aborted && summary.claim === claim;
    const unavailable = () => {
      if (owns()) {
        summary.handle?.dispose();
        summary = { ...summary, handle: null, files: null, failed: true };
        paintSummaryWait("none");
      }
    };
    try {
      await mb.ensureKindAssets("diff");
      const view = /** @type {any} */ (mb.getRegisteredView("diff", "diff"));
      if (!owns()) {
        return;
      }
      if (typeof view?.summary !== "function" || typeof view?.prefetch !== "function") {
        unavailable();
        return;
      }
      askDocs(view, comparison);
      const raw = await readComparison(view, comparison);
      if (!owns()) {
        return;
      }
      if (tab !== "changes") {
        askMarkdown(comparison, raw, "concise");
      }
      wantDocsComparison(view, comparison);
      const stage = h("div", {});
      // The comparison read, and where a file the summary opens goes, as a pull request's
      // page passes them, so the summary starts collapsed, as every Diff summary does.
      const mounted = await view.summary(stage, {
        raw,
        openFile: (/** @type {string} */ path) =>
          open({ number, tab: "changes", file: path, stack: true }),
      });
      if (!owns()) {
        mounted?.dispose();
        return;
      }
      if (mounted === null) {
        unavailable();
        return;
      }
      summary.handle?.dispose();
      summary = { ...summary, handle: mounted, files: manifestFiles(raw) };
      if (pageSuspended) {
        mounted.suspend?.();
      }
      summaryRow.replaceChildren(...stage.childNodes);
      paintSize();
    } catch {
      unavailable();
    }
  }

  const tabLinks = STACK_TABS.map(({ id, label }) => {
    const anchor = link({ number, tab: id, stack: true }, `/stack/${number}/${id}`, "tab-btn", [
      label,
    ]);
    anchor.setAttribute("role", "tab");
    tabBar.append(anchor);
    return { id, anchor };
  });

  function paintTabs() {
    for (const { id, anchor } of tabLinks) {
      anchor.hidden =
        (id === "guided" && guide === null) ||
        (id === "docs" && docsChanged === false && tab !== "docs");
      anchor.classList.toggle("active", tab === id);
      anchor.setAttribute("aria-selected", String(tab === id));
    }
  }

  /**
   * Perform a stack route request with connection generation tracking and JSON decoding.
   *
   * @param {"GET" | "POST"} method
   * @param {string} route
   * @param {{etag?: string | null, body?: unknown, signal: AbortSignal}} options
   * @returns {Promise<StackResponse>}
   */
  async function fetchStack(method, route, options) {
    const generation = connectionGeneration;
    if (method === "GET" && route === `${STACK_ROUTE}?number=${number}` && !options.etag) {
      const pendingJoin = joinInflightStack(number, options.signal);
      if (pendingJoin !== null) {
        const joined = await pendingJoin;
        if (joined !== null) {
          const cached = documentStacks.get(number);
          if (cached?.fromPrefetch === true) {
            documentStacks.set(number, { ...cached, fromPrefetch: false });
          }
          if (generation === connectionGeneration && globalThis.navigator?.onLine !== false) {
            activityConfirmed = true;
          }
          return joined;
        }
      }
    }
    /** @type {Record<string, string>} */
    const headers = {};
    if (method === "GET" && options.etag) {
      headers["if-none-match"] = options.etag;
    }
    if (method === "POST") {
      headers["content-type"] = "application/json";
    }
    const response = await fetch(route, {
      method,
      headers,
      cache: "no-store",
      body: method === "POST" ? JSON.stringify(options.body ?? {}) : undefined,
      signal: options.signal,
    });
    let decoded = null;
    if (response.status !== 304) {
      try {
        decoded = await response.json();
      } catch {
        decoded = null;
      }
    }
    if (
      method === "GET" &&
      (response.status === 200 || response.status === 304) &&
      generation === connectionGeneration &&
      globalThis.navigator?.onLine !== false
    ) {
      activityConfirmed = true;
    }
    return { status: response.status, etag: response.headers.get("etag"), body: decoded };
  }

  function takeComparison() {
    earlierProbeToken += 1;
    const prev = shown.drawn?.key ?? null;
    shown = bodyTaken(shown, envelope);
    if (shown.drawn?.key !== prev) {
      disposeStaleSlots(shown.drawn?.key ?? null);
    }
    paintHeader();
    void paintBody();
    if (shown.drawn?.key !== prev && controller.reading()) {
      void controller.start();
    }
  }

  /**
   * Apply a settled controller model (`poll()` or `probe()`), synchronizing guide/tab
   * state, header/tabs/body, refresh detail listeners, and the earlier-button probe token.
   *
   * @param {StackModel} model
   * @param {(body: StackBody, env: StackEnvelope | null, fail: number[], since: string | null | undefined) => StackBody} updateBody
   */
  function applyModel(model, updateBody) {
    const fetchedAt = envelope?.fetched_at;
    envelope = model.envelope;
    if (fetchedAt !== envelope?.fetched_at) {
      for (const listener of refreshDetailListeners) {
        listener();
      }
    }
    error = model.error;
    failed = model.failed;
    const prevEarlier = shown.followed?.earlier?.drawn.key ?? null;
    shown = updateBody(shown, envelope, failed, model.since);
    if ((shown.followed?.earlier?.drawn.key ?? null) !== prevEarlier) {
      earlierProbeToken += 1;
      earlier.disabled = false;
    }
    guide = guideShown(guide, envelope);
    tab = shownTab(routeTab, envelope, guide);
    paintHeader();
    paintTabs();
    void paintBody();
    resolveReady();
  }

  /**
   * Probe whether the earlier pair is still retained before replacing the current comparison
   * and pinning it. Runs through `controller.probe` so concurrent polls cannot overwrite the
   * outcome and controller state stays single-sourced.
   */
  async function showEarlierComparison() {
    const target = shown.followed?.earlier ?? null;
    if (target === null || listening.signal.aborted) {
      return;
    }
    const probeToken = ++earlierProbeToken;
    const earlierKey = target.drawn.key;
    earlier.disabled = true;
    try {
      await controller.probe(earlierKey, (probed, commit) => {
        if (
          listening.signal.aborted ||
          probeToken !== earlierProbeToken ||
          shown.followed?.earlier?.drawn.key !== earlierKey
        ) {
          return "ignore";
        }
        if (probed.outcome === "retained") {
          applyModel(commit(probed.envelope), (body, env) => bodyEarlier(body, env));
          return "applied";
        }
        if (probed.outcome === "reverted") {
          applyModel(commit(probed.envelope), (body, env, fail, since) =>
            bodyAnswered(body, env, fail, { since }),
          );
          return "applied";
        }
        if (probed.outcome === "expired") {
          const movedOn =
            probed.envelope !== null &&
            probed.envelope.state === "current" &&
            probed.envelope.comparison?.key !== shown.drawn?.key;
          if (movedOn) {
            shown = bodyRetireEarlier(shown);
            paintHeader();
            void paintBody();
            return "repoll";
          }
          if (probed.envelope !== null) {
            applyModel(commit(probed.envelope), (body, env, fail, since) =>
              bodyAnswered(bodyRetireEarlier(body), env, fail, { since }),
            );
            return "applied";
          }
          shown = bodyRetireEarlier(shown);
          paintHeader();
          void paintBody();
          return "retired";
        }
        return "ignore";
      });
    } finally {
      if (probeToken === earlierProbeToken) {
        earlier.disabled = false;
      }
    }
  }

  /** Capture focus inside the active diff slot before a replacement so surviving files keep focus. */
  function captureDiffFocus() {
    const slot = activeSlot();
    const root = slot?.host ?? body;
    const active = document.activeElement;
    if (
      active === null ||
      active === undefined ||
      active === document.body ||
      !root.contains?.(active)
    ) {
      return null;
    }
    const section = typeof active.closest === "function" ? active.closest(".diff-file") : null;
    const file = section !== null ? (slot?.handle?.pathForSection?.(section) ?? null) : null;
    return { file };
  }

  /**
   * Restore focus inside the settled replacement diff when the reader did not move focus
   * outside the active slot during the load.
   *
   * @param {{file: string | null} | null} saved
   * @param {HTMLElement} host
   * @param {StackSlotHandle | null} slotHandle
   */
  function restoreDiffFocus(saved, host, slotHandle) {
    if (saved === null) {
      return;
    }
    const active = document.activeElement;
    if (
      active !== null &&
      active !== undefined &&
      active !== document.body &&
      !body.contains?.(active)
    ) {
      return;
    }
    const section = saved.file !== null ? (slotHandle?.sectionForPath?.(saved.file) ?? null) : null;
    const selector =
      "button:not([disabled]), a[href], summary, input:not([disabled]), [tabindex]:not([tabindex='-1'])";
    const target =
      section?.querySelector?.(selector) ??
      section ??
      host.querySelector?.(`.diff-file ${selector}`);
    if (target !== null && typeof (/** @type {HTMLElement} */ (target).focus) === "function") {
      /** @type {HTMLElement} */ (target).focus({ preventScroll: true });
    }
  }

  /** Retry: the stack read again, and a Diff summary whose draw failed drawn again. */
  function retryStack() {
    if (shown.drawn !== null) {
      summaryReading(shown.drawn);
    }
    return controller.retry();
  }

  /** Dispose one sub-tab slot and clear its DOM. @param {StackSubTabId} id */
  function disposeSlot(id) {
    const slot = slots.get(id);
    if (slot === undefined) {
      return;
    }
    slot.renderAbort?.abort();
    slot.renderAbort = null;
    if (id === "guided") {
      for (const prose of slot.host.querySelectorAll(".kpress-prose")) {
        disposeNoteDiagrams(prose);
        if (noteProses.has(prose)) {
          mb.disposePreviews(prose);
        }
      }
      guidedView = null;
    }
    slot.mountClaim.invalidate();
    slot.handle = null;
    slot.mounted = false;
    slot.dirty = true;
    slot.suspended = false;
    slot.themeDirty = false;
    slot.comparisonKey = null;
    slot.renderedKey = null;
    slot.host.replaceChildren();
  }

  /** Dispose any mounted slot whose comparison no longer matches *currentKey*.
   * Captures scroll place and focus before disposing an active diff slot so comparison
   * updates (auto-follow or Show the new comparison) restore the reader's place.
   * @param {string | null} currentKey
   */
  function disposeStaleSlots(currentKey) {
    for (const [id, slot] of slots) {
      if (slot.comparisonKey !== null && slot.comparisonKey !== currentKey) {
        if (id === "guided" && guidedView !== null) {
          preservedGuideStep = guidedView.currentStep();
        } else if (
          !pageSuspended &&
          id === activeSlotId &&
          (id === "changes" || id === "docs") &&
          slot.handle !== null
        ) {
          scrollPlace?.keeper.holdThrough(true);
          keptThrough = scrollPlace !== null;
          preservedFocus = captureDiffFocus();
        }
        disposeSlot(id);
      }
    }
  }

  function disposeAllSlots() {
    if (activeSlotId !== null) {
      const outgoing = slots.get(activeSlotId);
      if (outgoing !== undefined) {
        suspendSlot(outgoing);
      }
      activeSlotId = null;
    }
    for (const id of [...slots.keys()]) {
      disposeSlot(id);
      slots.get(id)?.host.remove();
    }
    slots.clear();
  }

  function removeDirectBodyNotices() {
    bodyNotices.clear();
    bodyProgress.remove();
    for (const child of [...body.childNodes]) {
      const el = /** @type {HTMLElement} */ (child);
      const isSubTab =
        typeof el.classList?.contains === "function"
          ? el.classList.contains("github-pull-subtab")
          : el.getAttribute?.("data-subtab") !== null;
      if (!isSubTab) {
        el.remove();
      }
    }
    announceNotices();
  }

  /**
   * The stack's guide (guided-review.js): its steps, read against *comparison*, the one this
   * page drew (`guided-review?stack=` with its commits and key), so the guide shows what
   * the Diff summary, Docs, and Changes show, and follows the reader to a new comparison only
   * when they take it. A file a step cites opens in this page's Changes, and another pull
   * request, or a file of it, in that pull request's page. A file the rendered route renders
   * is drawn whole from *comparison* while that is the one the step was read at, or, a file
   * of another pull request, from that one's. A note's links are absolute against the page
   * of the member that carries the guide, and marked as a description's are.
   *
   * @param {StackComparison} comparison
   * @param {HTMLElement} slotHost
   * @param {() => boolean} owns Whether the body still shows what this was drawn for.
   * @param {number} [initialStep] The step to preserve across compatible comparison updates.
   * @returns {Promise<ReturnType<import("./guided-review.js").mountGuidedReview> | null>} The
   *   guide's view, which the caller tells the guide's revision, or null when the body moved on.
   */
  async function paintGuided(comparison, slotHost, owns, initialStep = 1) {
    /** @type {import("./guided-review.js").GuideSubject} */
    const subject = {
      kind: "stack",
      number,
      at: { left: comparison.left, right: comparison.right, key: comparison.key },
    };
    // The guide's step is asked for now, beside the module's import, rather than
    // after it; the guide reads the same request (guide-reads.js). A stack's guide is shown
    // with no head moved past its record (`show`'s *moved*), since the stack's comparison
    // says what moved, so it is read ahead the same way.
    const targetStep = Math.max(1, initialStep);
    const readAt = guideReadAt();
    if (readAt !== null) {
      guideReads.prefetch(guideAsks(subject), targetStep, readAt, false);
    }
    const host = h(
      "section",
      { class: "github-pull-guided-review", "aria-label": "Guided Review" },
      [
        h(
          "div",
          { class: "mb-delayed-loading", role: "status", "aria-label": "Loading the guide" },
          [h("div", { class: "recent-loading github-pull-loading", "aria-hidden": "true" })],
        ),
      ],
    );
    slotHost.replaceChildren(host);
    const { mountGuidedReview } = await import("./guided-review.js");
    if (!owns()) {
      return null;
    }
    // The allowlist a note passes through, and what its links open (static/repository-links.js),
    // without which they stay github.com links; a page with no repository identity asks for
    // no resolver, which it would answer with none. A note is drawn once both have answered.
    inertReady ??= Promise.all([
      mb.ensureAsset("inert-html").then(() => window.MetabrowserInertHtml ?? null),
      mb.repository ? mb.loadRepositoryLinks() : null,
    ]).then(
      ([inert, links]) => {
        repositoryLinks = links;
        return inert;
      },
      () => null,
    );
    const prose = inertReady;
    const view = mountGuidedReview(host, null, subject, {
      initialStep: targetStep,
      open: (path) => open({ number, tab: "changes", file: path, stack: true }),
      openPull: (target, path) =>
        open(
          path === null
            ? { number: target, tab: "" }
            : { number: target, tab: "files", file: path },
        ),
      // A pull request's page's age, in its freshness ink.
      age: (iso) => pullAge(mb, iso),
      shortCommit: (sha) => mb.shortCommit(sha),
      // A cited pull request's title and author, as a stack menu's member draws them, and
      // the Layers glyph that names a stack other than the guide's.
      titleNodes: mb.titleNodes,
      renderInlineNotice: mb.renderInlineNotice,
      stackGlyph: () => (layers === null ? null : document.importNode(layers, true)),
      identity: (login, avatar) =>
        authorLabel(mb, login, avatar, "github-pull-stack-member-author", {
          placeholder: false,
        }),
      loadStyles: (assets) =>
        Promise.all([
          mb.loadKpressAssets(
            /** @type {Parameters<MetabrowserPublicSdk["loadKpressAssets"]>[0]} */ (assets),
          ),
          mb.ensureKindAssets("diff"),
        ]),
      loadDrawPatch: async () => {
        const diff = await mb.plugins.load("diff");
        return diff.guidePatchDrawer();
      },
      loadDrawDocument: async () => {
        const diff = await mb.plugins.load("diff");
        /**
         * @param {{merge_base: string | null, head: string, route?: string,
         *   image_route?: string, rendered_route?: string}} pins
         */
        const at = (pins) =>
          citedPullComparison(pins) ??
          (comparison.left === pins.merge_base && comparison.right === pins.head
            ? diffComparison(comparison)
            : null);
        return {
          draws: (pins) => at(pins) !== null,
          source(path, pins) {
            const shown = at(pins);
            return shown === null
              ? null
              : {
                  path,
                  load: (signal) => diff.loadFullSource(shown, path, signal),
                };
          },
          mount(body, path, format, pins) {
            const shown = at(pins);
            if (shown === null) {
              return { settled: Promise.resolve(false), dispose() {} };
            }
            return diff.mountRenderedFile(body, shown, path, {
              ...(format === "markdown" ? DOCS_DRAWING : CHANGES_DRAWING),
              // Rendered waits with Source hidden for as long as the rendered route can
              // take; a document not drawn by then shows Source and keeps it, so the step
              // never moves.
              markdownHoldMs: GUIDE_DOCUMENT_HOLD_MS,
            });
          },
        };
      },
      loadDrawProse: async () => {
        const inert = await prose;
        if (inert === null) {
          throw new Error("the inert HTML allowlist did not load");
        }
        // A note's links were made absolute against the member that carries the guide,
        // whose page the step names. A link into the repository opens its page here, and a
        // path-relative reference names the stack's head's file, the commit the guide reads:
        // in the stack's Changes when the comparison changes it (`noteText`), and on
        // github.com otherwise (static/repository-links.js); an outside link is marked as a
        // description's is.
        return (html, base) => {
          const prose = inert.kpressProse(
            inert.sanitizeHtml(html, base ?? envelope?.github_url ?? "https://github.com/", true),
            document,
          );
          noteProses.set(prose, comparison);
          linkNote(prose, noteText(comparison));
          drawNoteDiagrams(prose);
          return prose;
        };
      },
      // A note the guide lets go, its step left for another, takes its links' cards with it.
      releaseProse: (prose) => {
        disposeNoteDiagrams(prose);
        mb.disposePreviews(prose);
      },
      refusalNote: textRefusalNote,
      // The comparison drawn has moved, and may be gone: the stack is read now, so the
      // page draws its own comparison in its place or offers it (`answerAction`).
      moved: () => void controller.start(),
      // A step's neighbors are read when the page is idle, after what it shows.
      ahead: (run) => mb.whenIdle(run, { timeout: PREFETCH_IDLE_TIMEOUT_MS }),
    });
    return view;
  }

  /**
   * The revision of the guide that Guided Review reads at the comparison drawn, or null when
   * it reads none there: once the stack has moved past that comparison (`drawnCurrent`), only
   * the guide read there before (`behind` in guided-review.js, as `paintBody` tells it).
   *
   * @returns {string | null}
   */
  function guideReadAt() {
    if (guide === null) {
      return null;
    }
    if (drawnCurrent(shown, envelope) !== false) {
      return guide.revision;
    }
    return guideRead === null || guideRead === guide.revision ? guide.revision : null;
  }

  /** The comparison and guide revision read ahead, so each is read once (`readGuideAhead`). */
  let guideAhead = "";
  /** @type {(() => void) | null} */
  let cancelGuideAhead = null;
  let counterpartsAheadKey = "";
  /** @type {(() => void) | null} */
  let cancelCounterpartsAhead = null;

  /**
   * Read the guide ahead of the reader: while Docs or Changes shows a comparison and the
   * stack has a guide, its module and its first step at that comparison, when the page is
   * idle, so Guided Review draws whole the moment it is opened (guide-reads.js has the cost).
   * Guided Review's own tab reads its first step as it starts to import the module
   * (`paintGuided`).
   */
  function readGuideAhead() {
    const drawn = shown.drawn;
    const revision = drawn === null ? null : guideReadAt();
    if (tab === "guided" || drawn === null || revision === null) {
      return;
    }
    const key = JSON.stringify([drawn.key, revision]);
    if (guideAhead === key) {
      return;
    }
    guideAhead = key;
    cancelGuideAhead?.();
    /** @type {import("./guided-review.js").GuideSubject} */
    const subject = {
      kind: "stack",
      number,
      at: { left: drawn.left, right: drawn.right, key: drawn.key },
    };
    const runGuide = async (/** @type {AbortSignal | undefined} */ warmSignal) => {
      cancelGuideAhead = null;
      if (listening.signal.aborted || warmSignal?.aborted) {
        return;
      }
      guideReads.prefetch(guideAsks(subject), 1, revision, false);
      await import("./guided-review.js").catch(() => {});
    };
    const warmup = warmupOf(mb);
    cancelGuideAhead =
      typeof warmup?.registerWarmup === "function"
        ? warmup.registerWarmup("T3", `stack:${number}:guide`, ({ signal: s }) => runGuide(s), {
            scope: `stack:${number}`,
            timeoutMs: PREFETCH_IDLE_TIMEOUT_MS,
          })
        : mb.whenIdle(() => void runGuide(undefined), { timeout: PREFETCH_IDLE_TIMEOUT_MS });
  }

  /** Warm sibling stack tab counterparts in T3 idle time so tab switches never refetch counterpart. */
  function warmSiblingCounterparts() {
    if (listening.signal.aborted || pageSuspended || typeof mb.prefetchCounterpart !== "function") {
      return;
    }
    /** @type {string[]} */
    const pages = [];
    if (guide !== null && tab !== "guided") {
      pages.push(`/stack/${number}/guided`);
    }
    if (docsChanged !== false && tab !== "docs") {
      pages.push(`/stack/${number}/docs`);
    }
    if (tab !== "changes") {
      pages.push(`/stack/${number}/changes`);
    }
    const key = pages.join("|");
    if (key === "" || key === counterpartsAheadKey) {
      return;
    }
    counterpartsAheadKey = key;
    cancelCounterpartsAhead?.();
    const run = async (/** @type {AbortSignal | undefined} */ warmSignal) => {
      cancelCounterpartsAhead = null;
      for (const page of pages) {
        if (listening.signal.aborted || pageSuspended || warmSignal?.aborted) {
          return;
        }
        await Promise.resolve(mb.prefetchCounterpart?.(page)).catch(() => {});
      }
    };
    const warmup = warmupOf(mb);
    if (typeof warmup?.registerWarmup === "function") {
      cancelCounterpartsAhead = warmup.registerWarmup(
        "T3",
        `stack:${number}:counterparts`,
        ({ signal: s }) => run(s),
        { scope: `stack:${number}`, timeoutMs: PREFETCH_IDLE_TIMEOUT_MS },
      );
    } else if (typeof mb.whenIdle === "function") {
      const ac = new AbortController();
      const cancelIdle = mb.whenIdle(() => void run(ac.signal), {
        timeout: PREFETCH_IDLE_TIMEOUT_MS,
      });
      cancelCounterpartsAhead = () => {
        ac.abort();
        cancelIdle();
      };
    }
  }

  /**
   * Docs or Changes, drawn as a pull request's page draws its own (`mountDiff` in
   * pull-page.js) and held as it holds them (`holdDiff`): out of sight from its first draw
   * until its first screen's Markdown waits no more, with the shell's delayed loading block
   * below it, so the first screen the reader sees is the one that stays. Changes's read is
   * the Diff summary's, which a summary whose draw failed is drawn again from.
   *
   * @param {"docs" | "changes"} which
   * @param {StackComparison} comparison
   * @param {HTMLElement} slotHost
   * @param {() => boolean} owns
   * @param {(mounted: StackSlotHandle | null) => boolean} adopt
   * @param {() => Promise<void>} retryMount
   * @param {(host: HTMLElement, mounted: StackSlotHandle | null) => void} [onSettled]
   * @param {AbortSignal} [renderSignal]
   */
  async function paintDiff(
    which,
    comparison,
    slotHost,
    owns,
    adopt,
    retryMount,
    onSettled,
    renderSignal = listening.signal,
  ) {
    const docs = which === "docs";
    const held = holdDiff(slotHost, {
      inHand:
        documentComparisons.held(
          comparisonKey(
            docs
              ? { ...diffComparison(comparison), group: DOCS_GROUP }
              : diffComparison(comparison),
          ),
        ) !== undefined,
    });
    const { host, loading } = held;
    /** A view the diff drew and the page has not adopted yet, which a failure disposes.
     * @type {{dispose?: () => void} | null} */
    let unadopted = null;
    if (!docs) {
      summaryReading(comparison);
    }
    try {
      await mb.ensureKindAssets("diff");
      const view = /** @type {any} */ (mb.getRegisteredView("diff", "diff"));
      if (!owns() || renderSignal.aborted) {
        return;
      }
      if (!view) {
        loading.remove();
        host.replaceChildren(
          h(
            "div",
            { class: "notice github-pull-notice", "data-severity": "error", role: "alert" },
            [
              docs
                ? "Docs could not be shown. Reload the page to try again."
                : "Changes could not be shown. Reload the page to try again.",
            ],
          ),
        );
        return;
      }
      const raw =
        typeof view.prefetch !== "function"
          ? undefined
          : await readComparison(view, comparison, docs ? DOCS_GROUP : null).catch(() => undefined);
      if (!owns() || renderSignal.aborted) {
        return;
      }
      held.hold();
      let emptied = false;
      const mounted = await view.render(
        host,
        diffDrawing(which, comparison, {
          signal: renderSignal,
          ...(raw === undefined ? {} : { raw }),
          ...(docs
            ? {
                onDocument: (/** @type {unknown} */ document_) => {
                  emptied = noFiles(document_);
                },
              }
            : {
                types: diffTypes,
                onTypes: (/** @type {string[] | null} */ types) => {
                  diffTypes = types;
                },
              }),
        }),
      );
      if (!owns() || renderSignal.aborted) {
        loading.remove();
        mounted?.dispose?.();
        return;
      }
      if (pageSuspended) {
        mounted?.suspend?.();
      }
      unadopted = mounted;
      if (emptied) {
        host
          .querySelector(".diff-type-empty")
          ?.append(
            " ",
            link({ number, tab: "changes", stack: true }, `/stack/${number}/changes`, "", [
              "Show every change",
            ]),
          );
      }
      // Landed before the wait, so the first screen the Markdown layer reports is the one
      // the reader lands on: a file the address names, not the top of the diff.
      const adopted = adopt(mounted);
      unadopted = null;
      if (!adopted) {
        loading.remove();
        return;
      }
      await held.firstScreen(mounted);
      if (owns()) {
        held.release();
        onSettled?.(host, mounted);
      } else {
        loading.remove();
      }
    } catch (failure) {
      unadopted?.dispose?.();
      if (owns()) {
        console.error("metabrowser github: the stack's diff could not load", failure);
        held.release();
        // A pull request's error notice and its Retry, in its words (`mountDiff` in
        // pull-page.js), not a bare sentence in the diff's host. Retry issues a fresh
        // mount claim so an obsolete attempt can never reclaim the screen.
        const text = docs ? "Docs could not load." : "Changes could not load.";
        if (typeof mb.renderInlineNotice === "function") {
          const row = mb.renderInlineNotice({
            severity: "error",
            text,
            actionLabel: "Retry",
            onAction: () => {
              if (owns()) {
                void retryMount();
              }
            },
            doc: document,
          });
          row.firstElementChild?.classList.add("github-pull-notice");
          host.replaceChildren(row);
        } else {
          const retry = h("button", { type: "button", class: "btn" }, ["Retry"]);
          retry.addEventListener(
            "click",
            () => {
              if (owns()) {
                void retryMount();
              }
            },
            { signal: listening.signal },
          );
          host.replaceChildren(
            h(
              "div",
              { class: "notice github-pull-notice", "data-severity": "error", role: "alert" },
              [`${text} `, retry],
            ),
          );
        }
      }
    }
  }

  function syncGuidedRevision() {
    if (guidedView === null) {
      return;
    }
    const current = drawnCurrent(shown, envelope);
    if (current === true) {
      guidedView.behind(null);
      if (guide !== null) {
        guideRead = guide.revision;
        guidedView.show(guide.revision, false);
      }
    } else if (current === false) {
      guidedView.behind(guideRead);
    }
  }

  async function paintBody() {
    const plan = bodyPlan(
      shown,
      envelope,
      tab,
      failed,
      globalThis.navigator?.onLine !== false && activityConfirmed && error === null,
    );
    const action = plan.action;
    if (pageSuspended) {
      if (shown.drawn !== null) {
        disposeStaleSlots(shown.drawn.key);
      }
      if (action.do === "mount") {
        const targetSlot = slots.get(action.tab);
        if (targetSlot !== undefined && targetSlot.comparisonKey !== action.comparison.key) {
          targetSlot.dirty = true;
        }
      }
      return;
    }
    shown = plan.body;
    body.classList.toggle("page-reading-column", bodyInColumn(shown, tab));
    readGuideAhead();
    warmSiblingCounterparts();
    if (shown.drawn !== null) {
      disposeStaleSlots(shown.drawn.key);
      void showSummary(shown.drawn);
    }
    if (action.do === "keep") {
      // An edit of the description that carries the guide is read again while the
      // comparison drawn is the stack's current one, or looks the same (`drawnCurrent`). A
      // new comparison is offered, not swapped in: until the reader takes it, the guide
      // stays as it was read at the drawn one, as Docs and Changes stay, and a guide its
      // carrier's move changed is not read there (`behind` in guided-review.js).
      syncGuidedRevision();
      return;
    }
    if (action.do === "wait") {
      return;
    }
    if (action.do === "scroll") {
      slots.get("changes")?.handle?.scrollToFile?.(action.file);
      return;
    }
    if (action.do === "notice") {
      preservedTab = null;
      preservedGuideStep = 1;
      clearHold();
      disposeAllSlots();
      paintNotices(body, action.notices, bodyNotices, action.pending ? bodyProgress : null);
      return;
    }
    removeDirectBodyNotices();
    const key = action.key;
    const { slot } = activateSlot(action.tab);

    // 0-rebuild sibling retention hit: same comparison already mounted cleanly in this slot.
    if (
      slot.mounted &&
      !slot.dirty &&
      slot.comparisonKey === action.comparison.key &&
      slot.handle !== null
    ) {
      preservedTab = action.tab;
      clearHold();
      resumeSlot(slot);
      const done = bodyMounted(shown, key);
      shown = done.body;
      if (action.tab !== "guided" && done.scroll !== null) {
        slot.handle.scrollToFile?.(done.scroll);
      }
      return;
    }

    if (action.tab === "guided") {
      if (guidedView !== null) {
        preservedGuideStep = guidedView.currentStep();
      } else if (preservedTab !== "guided") {
        preservedGuideStep = 1;
      }
      clearHold();
    } else {
      preservedGuideStep = 1;
      if (preservedTab === action.tab) {
        if (!keptThrough && slot.handle !== null) {
          scrollPlace?.keeper.holdThrough(true);
          keptThrough = scrollPlace !== null;
          preservedFocus = captureDiffFocus();
        }
      } else {
        clearHold();
      }
    }
    preservedTab = action.tab;
    if (action.tab === "guided") {
      disposeSlot("guided");
      const carried = guide;
      if (carried === null) {
        return;
      }
      const claim = slot.mountClaim.claim();
      const owns = () => !listening.signal.aborted && slot.mountClaim.isCurrent(claim);
      /** @param {StackSlotHandle | null} mounted */
      const adoptGuided = (mounted) => {
        if (listening.signal.aborted) {
          slot.mountClaim.invalidate();
        }
        if (!slot.mountClaim.commit(claim, mounted)) {
          return false;
        }
        slot.handle = mounted;
        slot.mounted = true;
        slot.dirty = false;
        slot.themeDirty = false;
        slot.suspended = activeSlotId !== "guided" || pageSuspended;
        slot.comparisonKey = action.comparison.key;
        slot.renderedKey = key;
        const done = bodyMounted(shown, key);
        shown = done.body;
        if (slot.suspended) {
          mounted?.suspend?.();
        }
        return true;
      };
      try {
        const view = await paintGuided(action.comparison, slot.host, owns, preservedGuideStep);
        if (view !== null && adoptGuided(view)) {
          guidedView = view;
          // An answer that came while the guide was imported may name a newer revision,
          // which the keep path could not tell a view not yet mounted.
          const revision = (guide ?? carried).revision;
          if (drawnCurrent(shown, envelope) === false) {
            // Back on the tab while the stack has moved past the comparison drawn: the guide
            // is read there only if it is the one read there before.
            view.behind(guideRead ?? revision);
          } else {
            guideRead = revision;
          }
          view.show(revision, false);
        }
      } catch (failure) {
        if (owns()) {
          console.error("metabrowser github: the stack's guide could not load", failure);
          if (typeof mb.renderInlineNotice === "function") {
            const row = mb.renderInlineNotice({
              severity: "error",
              text: "Could not load Guided Review.",
              doc: document,
            });
            row.firstElementChild?.classList.add("github-pull-notice");
            slot.host.replaceChildren(row);
          } else {
            slot.host.replaceChildren(
              h(
                "div",
                { class: "notice github-pull-notice", "data-severity": "error", role: "alert" },
                ["Could not load Guided Review."],
              ),
            );
          }
        }
      }
      return;
    }
    const diffTab = action.tab;
    const diffComparisonTarget = action.comparison;
    /** Issue a fresh mount claim for this diff attempt or an explicit Retry.
     * @returns {Promise<void>}
     */
    const runDiffMount = () => {
      disposeSlot(diffTab);
      const renderAbort = new AbortController();
      slot.renderAbort = renderAbort;
      const onListenAbort = () => renderAbort.abort();
      listening.signal.addEventListener("abort", onListenAbort, { once: true });
      const claim = slot.mountClaim.claim();
      const owns = () =>
        !listening.signal.aborted &&
        !renderAbort.signal.aborted &&
        slot.mountClaim.isCurrent(claim);
      /** @param {StackSlotHandle | null} mounted */
      const adopt = (mounted) => {
        if (listening.signal.aborted || renderAbort.signal.aborted) {
          slot.mountClaim.invalidate();
        }
        if (!slot.mountClaim.commit(claim, mounted)) {
          return false;
        }
        slot.handle = mounted;
        slot.mounted = true;
        slot.dirty = false;
        slot.themeDirty = false;
        slot.comparisonKey = diffComparisonTarget.key;
        slot.renderedKey = key;
        const done = bodyMounted(shown, key);
        shown = done.body;
        if (activeSlotId === diffTab && !pageSuspended) {
          slot.suspended = false;
          if (done.scroll !== null) {
            if (keptThrough) {
              clearHold();
            }
            mounted?.scrollToFile?.(done.scroll);
          } else if (keptThrough) {
            scrollPlace?.keeper.contentChanged();
          }
        } else {
          slot.suspended = true;
          if (!pageSuspended) {
            mounted?.suspend?.();
          }
        }
        return true;
      };
      return paintDiff(
        diffTab,
        diffComparisonTarget,
        slot.host,
        owns,
        adopt,
        () => {
          if (!listening.signal.aborted && !pageSuspended && activeSlotId === diffTab) {
            return runDiffMount();
          }
          return Promise.resolve();
        },
        (host, mounted) => {
          if (activeSlotId === diffTab && !pageSuspended) {
            if (keptThrough) {
              scrollPlace?.keeper.contentChanged();
              keptThrough = false;
            }
            if (preservedFocus !== null) {
              const saved = preservedFocus;
              preservedFocus = null;
              restoreDiffFocus(saved, host, mounted);
            }
          }
        },
        renderAbort.signal,
      ).finally(() => {
        listening.signal.removeEventListener("abort", onListenAbort);
        if (slot.renderAbort === renderAbort) {
          slot.renderAbort = null;
        }
      });
    };
    await runDiffMount();
  }

  /** Project this stack page's live state into a Cloud Status subsystem snapshot. */
  function stackHealthSnapshot() {
    if (envelope?.state === "absent" && envelope.reason === "not_github") {
      return Object.freeze({
        id: "github-stack",
        level: "online",
        summary: "",
        last_ok_at: null,
        refreshing: false,
        dependsOnRemote: false,
      });
    }
    const lastOkAt = envelope?.fetched_at ?? null;
    if (isOffline()) {
      return Object.freeze({
        id: "github-stack",
        level: "offline",
        summary: "Offline. Local stack changes stay readable.",
        last_ok_at: lastOkAt,
        refreshing: false,
        dependsOnRemote: true,
      });
    }
    if (error !== null) {
      return Object.freeze({
        id: "github-stack",
        level: "degraded",
        summary: error,
        last_ok_at: lastOkAt,
        refreshing: false,
        dependsOnRemote: true,
      });
    }
    if (failed.length > 0) {
      return Object.freeze({
        id: "github-stack",
        level: "degraded",
        summary: `Could not fetch ${named(failed)} from GitHub.`,
        last_ok_at: lastOkAt,
        refreshing: false,
        dependsOnRemote: true,
      });
    }
    return Object.freeze({
      id: "github-stack",
      level: "online",
      summary: "",
      last_ok_at: lastOkAt,
      refreshing: stackUpdating(envelope, shown, failed, activityConfirmed && error === null),
      dependsOnRemote: true,
    });
  }

  /** @type {() => void} */
  let releaseHealth = () => {};
  /** @type {ReturnType<typeof watchStacks> | null} */
  let stacks = null;

  /** @type {Set<() => void>} */
  const refreshDetailListeners = new Set();
  const controller = createStackController(
    {
      requests,
      savedData: mb.savedGitHubData,
      keep: documentStacks,
      request: fetchStack,
      schedule: (callback, delayMs) => window.setTimeout(callback, delayMs),
      cancel: (timer) => window.clearTimeout(/** @type {number} */ (timer)),
      now: () => Date.now(),
      isVisible: () => !pageSuspended && document.visibilityState === "visible",
      isOnline: () => !isOffline(),
      since: () => shown.drawn?.key ?? null,
      render(model) {
        applyModel(model, (body, env, fail, since) => bodyAnswered(body, env, fail, { since }));
      },
    },
    { number, initial: initialStack },
  );

  // The browser's network came or went: the freshness note says "Offline" while a member's
  // record is behind and none can be refreshed, as a pull request's page does. The
  // browserless sessions' window has no event target; a browser's always does.
  const handleStackConnectivity = (/** @type {boolean} */ nowOnline) => {
    if (!listening.signal.aborted && !pageSuspended) {
      connectionGeneration += 1;
      activityConfirmed = false;
      paintHeader();
      void paintBody();
      const resumed = controller.onConnectivityChange();
      if (nowOnline) {
        if (docsChanged === null) {
          docsFor = "";
        }
        void resumed.then(() => {
          if (
            !listening.signal.aborted &&
            !pageSuspended &&
            !isOffline() &&
            activityConfirmed &&
            error === null
          ) {
            paintHeader();
            void paintBody();
          }
        });
      }
    }
  };

  /**
   * Attach active-session shortcuts, health provider, listeners, stack watcher, member
   * readiness, and `keepPlace`. Called on initial mount and on `resume()`.
   */
  function attachActiveSession() {
    sessionAbort.abort();
    sessionAbort = new AbortController();
    const { signal } = sessionAbort;
    // The tab keys a pull request's page gives its own tabs: Guided Review's R, Docs's D, and
    // Changes's G, Changes being the pull request's `files` tab.
    attachTabKeys(
      mb.shortcuts,
      tabLinks.map(({ id, anchor }) => ({ id: id === "changes" ? "files" : id, link: anchor })),
      (id) => {
        // A hidden tab's key does nothing, as its link offers nothing; the shell lands the
        // page on the tab, as a press of its link does.
        const next = id === "files" ? "changes" : id;
        if (!tabLinks.some((entry) => entry.id === next && entry.anchor.hidden)) {
          open({ number, tab: next, stack: true });
        }
      },
      signal,
      "stack",
    );
    releaseHealth();
    releaseHealth =
      mb.objects?.registerHealthProvider?.("github-stack", stackHealthSnapshot) ?? (() => {});
    attachScrollPlace();
    memberReadiness?.dispose();
    memberReadiness = createMemberReadiness();
    stacks?.dispose();
    // The stack as the Pulls tab knows it, which the first paint lists its members from; told
    // synchronously, so the first paint below has it.
    stacks = watchStacks(
      (index) => {
        known = knownStack(index, number);
        knownSource = index.source;
        if (!listening.signal.aborted && !pageSuspended) {
          paintHeader();
        }
      },
      true,
      false,
      requests,
    );
    const onVisible = () => {
      if (document.visibilityState === "visible") {
        void controller.start();
      }
    };
    document.addEventListener("visibilitychange", onVisible, { signal });
    for (const type of ["online", "offline"]) {
      window.addEventListener?.(
        type,
        () => {
          handleStackConnectivity(type === "online" && !isOffline());
        },
        { signal },
      );
    }
    window.addEventListener?.(
      "metabrowser:connectivity",
      () => {
        handleStackConnectivity(!isOffline());
      },
      { signal },
    );
  }

  attachActiveSession();
  if (initialStack !== null) {
    shown = bodyAnswered(shown, initialStack.envelope, failed, { since: null });
  }
  paintHeader();
  paintTabs();
  void paintBody();
  void controller.start({ skipIfFresh: initialStack !== null }).finally(resolveReady);

  /** @param {string} next */
  function setTab(next) {
    const tabGen = pageWarmup?.generation?.();
    const before = tab;
    routeTab = next;
    tab = shownTab(next, envelope, guide);
    if (tab !== before) {
      clearHold();
    }
    shown = bodyOpened(shown, "");
    paintTabs();
    void paintBody().finally(() => {
      resumeWarmupIfCurrent(pageWarmup, tabGen);
    });
  }

  /** @param {string} path */
  function showFile(path) {
    if (tab !== "changes") {
      clearHold();
    }
    routeTab = "changes";
    tab = "changes";
    shown = bodyOpened(shown, path);
    paintTabs();
    void paintBody();
  }

  function stopActiveSession() {
    sessionAbort.abort();
    headerNumbers.clear();
    releaseHealth();
    releaseHealth = () => {};
    earlierProbeToken += 1;
    scrollPlace?.dispose();
    scrollPlace = null;
    cancelGuideAhead?.();
    cancelGuideAhead = null;
    guideAhead = "";
    cancelCounterpartsAhead?.();
    cancelCounterpartsAhead = null;
    counterpartsAheadKey = "";
    docsPrefetch.cancel?.();
    docsPrefetch = { key: "", cancel: null };
    markdownAsked.concise.controller?.abort();
    markdownAsked.concise = { key: "", controller: null };
    markdownAsked["prefer-full"].controller?.abort();
    markdownAsked["prefer-full"] = { key: "", controller: null };
    warmupOf(mb)?.cancelScope?.(`stack:${number}`);
    controller.pause();
    stacks?.dispose();
    stacks = null;
    memberReadiness?.dispose();
    memberReadiness = null;
  }

  /** Reversible surface suspension preserving mounted sibling sub-tab DOM trees. */
  function suspend() {
    if (disposed || pageSuspended) {
      return;
    }
    pageSuspended = true;
    stopActiveSession();
    summary.handle?.suspend?.();
    const current = activeSlot();
    if (current !== null) {
      suspendSlot(current);
    }
  }

  /**
   * Apply a route passed via `resume(ctx)`.
   *
   * @param {Record<string, unknown> | undefined} resumeCtx
   * @returns {boolean}
   */
  function applyResumeRoute(resumeCtx) {
    if (!resumeCtx || typeof resumeCtx !== "object") {
      return false;
    }
    const raw =
      "route" in resumeCtx && resumeCtx.route && typeof resumeCtx.route === "object"
        ? /** @type {{ tab?: string, file?: string }} */ (resumeCtx.route)
        : typeof resumeCtx.tab === "string"
          ? /** @type {{ tab: string, file?: string }} */ (resumeCtx)
          : null;
    if (raw === null || typeof raw.tab !== "string") {
      return false;
    }
    if (raw.file) {
      showFile(raw.file);
    } else {
      setTab(raw.tab);
    }
    return true;
  }

  /**
   * Resume a suspended stack surface, re-attaching session shortcuts, health provider,
   * listeners, `keepPlace`, and active sub-tab slot.
   *
   * @param {Record<string, unknown>} [resumeCtx]
   */
  function resume(resumeCtx = {}) {
    if (disposed) {
      return;
    }
    if (!pageSuspended) {
      applyResumeRoute(resumeCtx);
      return;
    }
    pageSuspended = false;
    attachActiveSession();
    summary.handle?.resume?.();
    retellAges(mb, header);
    paintHeader();
    paintTabs();
    if (resumeCtx?.themeEpochChanged === true) {
      for (const slot of slots.values()) {
        if (slot.mounted) {
          slot.themeDirty = true;
        }
      }
    }
    const current = activeSlot();
    const rawResumeRoute =
      resumeCtx && typeof resumeCtx === "object"
        ? "route" in resumeCtx && resumeCtx.route && typeof resumeCtx.route === "object"
          ? /** @type {{ tab?: string, file?: string }} */ (resumeCtx.route)
          : typeof resumeCtx.tab === "string"
            ? /** @type {{ tab: string, file?: string }} */ (resumeCtx)
            : null
        : null;
    const targetTab =
      typeof rawResumeRoute?.file === "string" && rawResumeRoute.file !== ""
        ? "changes"
        : typeof rawResumeRoute?.tab === "string"
          ? shownTab(rawResumeRoute.tab, envelope, guide)
          : null;
    const switchingToOtherTab =
      targetTab !== null && targetTab !== "" && current !== null && targetTab !== current.id;
    if (
      current !== null &&
      !switchingToOtherTab &&
      (current.host.getAttribute("data-subtab-state") !== "active" || current.suspended)
    ) {
      setSubTabHostState(current.host, "active");
      scrollPlace?.invalidate?.();
      if (current.dirty || !current.mounted || current.comparisonKey !== shown.drawn?.key) {
        shown = { ...shown, shown: "", ready: false };
        void paintBody();
      } else {
        resumeSlot(current);
      }
    } else if (current === null && shown.drawn !== null) {
      void paintBody();
    }
    applyResumeRoute(resumeCtx);
    const visibleSlot = activeSlot();
    if (
      visibleSlot !== null &&
      (visibleSlot.host.getAttribute("data-subtab-state") !== "active" || visibleSlot.suspended)
    ) {
      setSubTabHostState(visibleSlot.host, "active");
      scrollPlace?.invalidate?.();
      if (
        visibleSlot.dirty ||
        !visibleSlot.mounted ||
        visibleSlot.comparisonKey !== shown.drawn?.key
      ) {
        shown = { ...shown, shown: "", ready: false };
        void paintBody();
      } else {
        resumeSlot(visibleSlot);
      }
    } else if (visibleSlot?.mounted && visibleSlot.themeDirty) {
      visibleSlot.themeDirty = false;
      refreshSlotTheme(visibleSlot);
    }
    controller.resume({ pollIfStale: true });
  }

  /**
   * Evict one heavy diff sub-tab slot under weight pressure (`changes` -> `docs`, inactive
   * first, then active when suspended).
   *
   * @returns {boolean}
   */
  function trim() {
    if (disposed) {
      return false;
    }
    /** @type {Array<"changes" | "docs">} */
    const candidates = [];
    for (const id of /** @type {const} */ (["changes", "docs"])) {
      if (id !== activeSlotId) {
        candidates.push(id);
      }
    }
    if (pageSuspended && (activeSlotId === "changes" || activeSlotId === "docs")) {
      candidates.push(activeSlotId);
    }
    for (const id of candidates) {
      const slot = slots.get(id);
      if (
        slot !== undefined &&
        (slot.handle !== null || slot.mounted || slot.host.childNodes.length > 0)
      ) {
        disposeSlot(id);
        if (id === activeSlotId) {
          shown = { ...shown, shown: "", ready: false };
        }
        return true;
      }
    }
    return false;
  }

  function stop() {
    if (cancelled || disposed) {
      return;
    }
    cancelled = true;
    pageSuspended = true;
    stopActiveSession();
    listening.abort();
    controller.dispose();
    refreshDetailListeners.clear();
  }

  function dispose() {
    if (disposed) {
      return;
    }
    disposed = true;
    pageSuspended = true;
    stopActiveSession();
    listening.abort();
    controller.dispose();
    refreshDetailListeners.clear();
    for (const [id, slot] of slots) {
      slot.renderAbort?.abort();
      slot.renderAbort = null;
      if (id === "guided") {
        for (const prose of slot.host.querySelectorAll(".kpress-prose")) {
          disposeNoteDiagrams(prose);
          if (noteProses.has(prose)) {
            mb.disposePreviews(prose);
          }
        }
        guidedView = null;
      }
      slot.mountClaim.invalidate();
      slot.handle = null;
      slot.mounted = false;
      slot.dirty = true;
      slot.suspended = false;
      slot.themeDirty = false;
      slot.comparisonKey = null;
      slot.renderedKey = null;
    }
    for (const prose of [...noteDiagrams.keys()]) {
      disposeNoteDiagrams(prose);
    }
    slots.clear();
    activeSlotId = null;
    summary.handle?.dispose();
  }

  return {
    ready,
    setTab,
    /** @param {{tab: string, file?: string}} route */
    land(route) {
      if (route.file) {
        showFile(route.file);
      } else {
        setTab(route.tab);
      }
    },
    showFile,
    suspend,
    resume,
    trim,
    canRefresh: () =>
      !listening.signal.aborted && !pageSuspended && globalThis.navigator?.onLine !== false,
    refresh: retryStack,
    refreshDetail() {
      return envelope?.fetched_at == null
        ? null
        : { finished_at: envelope.fetched_at, label: "Oldest stack member fetched" };
    },
    /** @param {() => void} listener */
    onRefreshDetail(listener) {
      refreshDetailListeners.add(listener);
      return () => refreshDetailListeners.delete(listener);
    },
    flush() {
      scrollPlace?.keeper.flush();
    },
    cancelPending: stop,
    dispose,
  };
}
