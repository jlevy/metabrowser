// A pull request's page: header, conversation, reviews, review comments, checks, and
// Files changed, from the cached record alone. The number is the page's one input, and
// every route it asks names it, so a page for any number opens the same way.
//
// Every decision lives here without a DOM. `describePull` turns one answer of
// `GET /api/plugin/github/pull` into what the page shows; `createPullController` owns
// polling that route while the page is visible (quickly while a refresh runs or the
// record is pending, slowly otherwise, with If-None-Match so an unchanged answer is a
// 304), the refresh a stale page asks for and offers and an absent page offers
// (`POST /api/plugin/github/pull-refresh`), the switch to the pull request's head
// (`POST /api/source/pin`, through the diff plugin's one switch), the tab, and the Markdown
// of each text, asked for one part at a time from
// `GET /api/plugin/github/pull-markdown` and kept only for the record it was rendered
// from. `mountPullPage` is the browser glue: real fetch, timers, and paint.
// tests/dom/github-pull-page-session.js runs the same functions from the command line.
//
// What starts a fetch: a page opened at an address shows what is cached, whether the address
// was typed, followed from rendered content, or reached by Back, so only a reader's press of
// Fetch adds a pull request to the cache. A page with a record refreshes it by itself while
// it is visible and stale, as a stale mirror does, each time it goes stale and at most once a
// freshness window, the first time only once a reader has stayed on it; the server holds each
// number to one attempt per window, and a rate limit or a lost network holds the page too.
// Content the page already shows stays as it is while it refreshes, with no spinner: only
// the progress text breathes (`.mb-refreshing`, "Refreshing Content" in docs/design-system.md).
//
// All text is the pull request's own and untrusted. Paint writes it with textContent;
// only KPress's Markdown HTML is parsed, and only after it is reduced to an allowlist of
// plain markup twice: by the hook on the server (src/metabrowser/inert_html.py), and by
// static/inert-html.js, which rebuilds the inserted nodes from an inert template. No
// class, id, data, style, or event attribute survives, but for the image fallback's own,
// nor any SVG, media, stylesheet, frame, form, or input but a disabled checkbox in the
// shape of a task list's box, wherever the text writes one; an image written in full over
// https is kept, with no referrer sent, unless the reader has turned that off, and any
// other is its alt text in a chip inside its link; a link is made absolute against the
// pull request's github.com page, kept only for http(s), and opened in a new tab with
// rel="noopener noreferrer"; and no KPress script is loaded for a text, but for one with a
// Mermaid block (a `pre` keeps `lang="mermaid"`), KPress's diagram modules, which draw
// each block as an image laid out in a frame whose policy loads nothing
// (`drawTextDiagrams`). KPress's stylesheets are, the route's one fixed list, and the page
// sets the rebuilt nodes in a KPress article of its own making, so a text reads as the
// same Markdown in a file does.

import { asksHeldUntil, nextAskAt, rateLimitLifts } from "./automatic-asks.js";
import {
  comparisonKey,
  createComparisonPrefetch,
  diffComparisonLoader,
  documentComparisons,
  documentPullSizes,
  pullSizeLoader,
} from "./comparison-prefetch.js";
import {
  extractSuggestionBlocks,
  groupReviewThreads,
  parseUnifiedTimelineProjection,
  RENDERED_DESCRIPTION_CHARS,
  RENDERED_DESCRIPTIONS,
  RENDERED_PART_CHARS,
  RENDERED_PARTS,
  renderSuggestionPreview,
  renderTimelineEventRow,
  reportResponseBytes,
  scrollToCommentFragment,
  sharedRenderedTextCache,
  wrapResolvedThread,
} from "./conversation-view.js";
import {
  rateLimitText,
  refreshFailureText,
  refreshOutcomePolicy,
  refreshRefusedText,
  savedDataCopy,
  setupHelp,
  unavailableText,
} from "./copy.js";
import { CHANGES_DRAWING, citedPullComparison, DOCS_DRAWING, DOCS_GROUP } from "./diff-drawing.js";
import {
  createDetailCommentAnchor,
  pullCommentBreakdown,
  pullCommentsCount,
  scrollToConversationTarget,
} from "./entity-presentation.js";
import {
  actionText,
  actorSentence,
  agesLine,
  authorAssociationBadge,
  authorLabel,
  avatarUrl,
  botBadge,
  commitRef,
  describeLabel,
  detailEyebrow,
  editedCue,
  h,
  holdLiftText,
  isPlainClick,
  knownLabels,
  labelChip,
  labelColorProperties,
  minimizedDisclosure,
  outside,
  pageHeaderParts,
  placeChildren,
  pullAge,
  reactionsBar,
  relativeAge,
  repoNameFromSource,
  retellAges,
  rowStrut,
  safeInternalHref,
  safeLink,
  showNote,
  stateBadge,
  statusLine,
  tipWhenCut,
  titleHeading,
  widestNote,
} from "./github-ui.js";
import {
  GUIDE_DOCUMENT_HOLD_MS,
  GUIDE_INTRODUCTION_HOLD_MS,
  guideAsks,
  guideReads,
} from "./guide-reads.js";
import { renderMetadataRail } from "./metadata-rail.js";
import { createOperationalRequests } from "./operational-requests.js";
import { livePullChanges } from "./pull-live-changes.js";
import {
  checkBadge,
  readinessBadge,
  readinessForState,
  requirementBadge,
  STATUS_ORDER,
  statusWord,
  TONES,
} from "./pull-readiness.js";
import {
  createStackIndex,
  memberRoute,
  namedStackPosition,
  STACK_OVERVIEW,
  stackEntries,
  stackLabel,
  stackMembership,
  stackMenuOrder,
  stackPosition,
  stackPositionHint,
  watchStacks,
} from "./pull-stacks.js";
import {
  displayState,
  listedAnywhere,
  listedState,
  noteRecord,
  pullStateIcon,
  withListedState,
} from "./pull-state.js";
import { briefLine, createSummaryBrief, PULL_FILES_SUMMARY_ROUTE } from "./pull-summary-brief.js";
import { createRowReadiness, documentReadiness, PULL_STATUSES_ROUTE } from "./row-readiness.js";
import { stackMemberRow } from "./stack-member-row.js";

// The same intervals as the freshness row (static/source-freshness.js), measured there:
// one second while a refresh runs makes its end visible promptly, and thirty seconds
// otherwise bounds how late a page learns of a refresh another tab started.
export const FAST_POLL_MS = 1000;
export const SLOW_POLL_MS = 30000;
// Markdown renders asked for at once. A render is one bounded body through KPress:
// 4 to 7 ms warm for a short comment (KPress 0.3.5, measured 2026-09-24 in-process on a
// loaded development machine), and a text nears the view before it is asked for, so two
// keep a long conversation filling in without queueing ahead of the page's polls.
export const MARKDOWN_CONCURRENCY = 2;
// How far from the view a text's Markdown is asked for: one pane's height above and below
// it, as an IntersectionObserver margin. A text asked for only once it is on screen shows
// its raw Markdown until the answer comes, which a fast scroll can catch. A render request
// took about 10 to 15 ms in a browser (2026-11-01), so one screen ahead is plenty, and it
// stays lazy: what is further off is not asked for until the reader comes nearer.
export const MARKDOWN_AHEAD = "100% 0px";
// A Mermaid block in a text's Markdown: the inert allowlist reduces KPress's figure to
// GitHub's own fallback markup and keeps that one language (src/metabrowser/inert_html.py).
const TEXT_DIAGRAM = 'pre[lang="mermaid"]';
// How long a conversation's first paint waits, out of sight, for the Markdown of the texts
// its first screen shows, so each is final when it first shows; kept renders wait for
// nothing. A core preview's first paint waits for its description the same way. Past this
// the page shows, each text still waiting a placeholder until its Markdown comes, and never
// its source (`showPending`). A page replacing another keeps that one on screen meanwhile.
// Measured 2026-11-12 in headless Chrome 152 against a local server on this repository, from
// the hold's `githubPull:firstPaintHold` span, each pull request clicked from the previous
// conversation scrolled by 1,500 px, two documents of five, load average 4 to 7: 23 to 155 ms
// (median 34, n 10), the 100 and 155 ms holds being a document's first pull request, which also
// loads `inert-html` and KPress's stylesheets; every one waited for one text, the description
// filling the first screen. None reached this bound. A first screen of several texts waits a
// round trip per `MARKDOWN_CONCURRENCY` texts: three texts at 40 ms an answer held 84 to 86 ms
// in a scratch page (review D), so a cold document's first page with several texts leaves less
// room than these figures. The exp-065 pilot also waited for a `cached_only` timeline read,
// which ran to the bound, so commits no longer hold the paint.
export const DESCRIPTION_HOLD_MS = 200;
// How many plain texts past a held first screen are asked for with it, not waited on: a
// render shorter than its plain text brings the texts below it up into the screen, and one
// already asked for is on its way when it does.
export const FIRST_SCREEN_AHEAD = 3;
// Rendered texts kept across pages, the newest first: a revisit, Back, or Forward, and a
// refreshed record whose text did not change, show the Markdown at once instead of asking
// again. Descriptions and the other parts are kept apart, so reading one long conversation
// does not push every other pull request's description out. Each bound counts entries and
// UTF-16 code units of HTML and source text together (2 bytes each), and an entry keeps
// only its HTML: the stylesheet manifest (1,420 characters of JSON) is the same for every
// text and is kept once. Measured 2026-11-12 on this repository's 75 cached records, through
// the Markdown route: a description rendered to 485 to 18,588 characters (median 2,691, p90
// 8,515), any other part to 51 to 45,679 (median 2,000, p90 13,973), and a pull request had
// 1 to 56 parts (median 5, p90 21). So the descriptions' bound holds 64 near p90 with their
// texts, and the others' about 230 at the mean, some 25 conversations: at most 3 million
// code units, 6 MB, in all.
export {
  actionText,
  actorSentence,
  agesLine,
  authorLabel,
  avatarUrl,
  describeLabel,
  detailEyebrow,
  h,
  holdLiftText,
  isPlainClick,
  labelChip,
  labelColorProperties,
  pageHeaderParts,
  pullAge,
  RENDERED_DESCRIPTION_CHARS,
  RENDERED_DESCRIPTIONS,
  RENDERED_PART_CHARS,
  RENDERED_PARTS,
  relativeAge,
  repoNameFromSource,
  retellAges,
  rowStrut,
  safeInternalHref,
  safeLink,
  showNote,
  stateBadge,
  statusLine,
  tipWhenCut,
  titleHeading,
  widestNote,
};
// How long Changes keeps a comparison with rendered Markdown out of sight while its first
// screen's Markdown files wait for Rendered, so they first show at the height they keep and
// the files below them never move by themselves. A file still waiting at this bound shows
// its bar and goes on waiting, with nothing after it in the diff shown until its answer
// comes (`WAITING_CLASS` in diff/diff-markdown.js), so what the reader is shown here never
// moves either. It is the screen it lands on: a file the
// address names is landed before the wait. Measured 2026-11-12 in headless Chrome 152 in the
// same runs as DESCRIPTION_HOLD_MS, from the `githubPull:changesHold` span: 29 to 170 ms
// (median 39, p90 90, n 24), none at this bound; the two above 100 ms were one pull
// request's, in two of the three documents.
export const CHANGES_FIRST_SCREEN_MS = 200;
// How much of a review comment's diff hunk it shows; the rest is behind a disclosure.
// GitHub's `diff_hunk` runs from the hunk's `@@` line to the commented line, which is
// last, however long the hunk: on pallets/click#3030 (read 2026-11-01), 37 hunks of up to
// 253 lines took 35,104 px of a 62,117 px page. The tail is what is shown because that
// is where the comment anchors, and github.com shows the same end of it. Eight lines is
// a display choice, enough to read what a comment is about, and not a bound on any cost.
export const HUNK_TAIL_LINES = 8;
// The most of a hunk a comment shows, however long its range; the rest is behind the same
// disclosure. Unlike the tail this bounds a cost, as a commenter picks the range and a line
// shown is two nodes in a grid. Measured 2026-11-02 in headless Chrome 152 on a loaded
// development machine, a fresh process a run, from mount through layout: 250 comments of
// 16 KiB of blank lines, each with a range over all of them, took 26 to 28 s unbounded and
// 0.6 s here. The worst a record can do at this bound, 1,000 comments past it, took 1.6 to
// 1.8 s, and 1.0 s at 50, 2.7 s at 200, and 5.0 to 5.4 s at 400, so the cost is linear in it.
// It cuts little: of 1,858 multi-line comments read that day across 14 repositories, the
// 99th percentile was 34 lines, and 2 passed 100, both of 129.
export const HUNK_RANGE_LINES = 100;
// How long the pane stays still before its place is written to the history entry. A click
// writes at once, so this only keeps a moving pane from calling `history.replaceState`,
// which Safari limits to 100 calls in 30 s, and past that throws. Writes this long after the
// last move are at least this far apart, so 350 ms allows 85 in 30 s, however the reader
// paces their moves; 100 ms allowed 297 to a reader moving the pane in short tugs.
export const PLACE_WRITE_MS = 350;
// How long a landing holds its place after the page last changed height, for a page still
// rendering what it fetches. Measured 2026-11-02 in Chrome 152, Back onto a page loaded
// again, the widest gap between two changes in height: 231 ms for 34 files, 501 ms for a
// PR of 137 files whose diffs load as they come near, and 17 ms for a conversation of 120
// texts. A page that changes later than this keeps its place by the browser's own scroll
// anchoring, except in a browser without it.
export const LANDING_SETTLE_MS = 2000;
// How long a stale page reached by an address or a key is shown before it first asks for its
// refresh; a click asks at once, and a page left open asks again at once. A reader who walks
// past pages, holding Back or a key, spends no refresh on one they did not stop at: in Chrome
// (2026-11-02) ten pages opened 30 ms apart started eight refreshes when each asked at once,
// and each is eight gh processes and a fetch that take about 5 s. It is a choice, longer than
// a press of Back takes and short beside the refresh it delays. The wait shows nothing: the
// page is already painted refreshing.
export const REFRESH_ASK_MS = 500;
// The least a probe ask waits after the last one answered. Asks recur every
// `probe_every_s` from when each was sent, so an answer slower than that interval would
// otherwise be followed by the next ask at once, back to back for as long as answers are
// slow. It is a choice: a second is short beside the interval and long beside a request.
export const PROBE_ASK_GAP_MS = 1000;
// The blocks a place is counted in: the conversation's cards and sections, and Files
// changed's files, which keep their order for as long as the page shows one comparison.
// A place is an index, so a refresh that adds a card above it while a landing holds puts the
// pane one block off. Accepted: it takes a refresh completing inside the settle window.
const PLACE_BLOCKS = ".github-pull-card, .github-pull-section, .diff-file";
// The keys a browser moves a pane with. Tab is one, since moving focus scrolls to what takes it.
const PANE_KEYS = new Set([
  "ArrowUp",
  "ArrowDown",
  "PageUp",
  "PageDown",
  "Home",
  "End",
  " ",
  "Tab",
]);
// The key of a place in `history.state`, which no other code of the shell writes into.
const PLACE_KEY = "pullPlace";
// The key of what an entry's diff, on Changes or Docs, last showed (`rememberedChanges`),
// beside its place.
const CHANGES_KEY = "pullChanges";

// How long an idle browser may take before Files changed is fetched anyway. A page rendering
// its conversation is not idle, and the comparison should not wait for all of it.
export const PREFETCH_IDLE_TIMEOUT_MS = 300;

/**
 * A comparison's file count, from the manifest of what was read of it, or null.
 *
 * @param {unknown} raw
 * @returns {number | null}
 */
export function manifestFiles(raw) {
  const files = /** @type {{manifest?: {totals?: {files?: unknown}}} | null} */ (raw)?.manifest
    ?.totals?.files;
  return typeof files === "number" && Number.isInteger(files) && files >= 0 ? files : null;
}

/**
 * The paths a comparison changes at its head. Text links address the head, so deletion,
 * rename-source, and copy-source paths cannot select a diff for another path. Null when
 * the manifest lists no files. A list cut short at its bound (`MAX_MANIFEST_FILES` in
 * diff/adapters/git.py) names only its first page, and a link to a later file stays the
 * github.com link to it.
 *
 * @param {unknown} raw
 * @returns {ReadonlySet<string> | null}
 */
export function changedPaths(raw) {
  const files = /** @type {{manifest?: {files?: unknown}} | null} */ (raw)?.manifest?.files;
  if (!Array.isArray(files)) {
    return null;
  }
  /** @type {Set<string>} */
  const paths = new Set();
  for (const change of files) {
    const path = /** @type {{new?: {path?: unknown}} | null} */ (change)?.new?.path;
    if (typeof path === "string" && path !== "") {
      paths.add(path);
    }
  }
  return paths;
}

/**
 * What a page's `open` takes to show the pull request, stack, tab, or changed file a link in
 * a text names (`pull` of static/repository-links.js's route, which static/pull-route.js's
 * `open` takes as a route), or null for a route that names none, a commit's or the list's,
 * which the shell opens (`metabrowser.navigation.openRoute`). Pure.
 *
 * @param {Extract<MetabrowserRepositoryLinkTarget, {kind: "route"}>} route
 * @returns {{number: number, tab: string, file?: string, stack?: true} | null}
 */
export function textRouteOpening(route) {
  const pull = route.pull;
  if (pull === null) {
    return null;
  }
  return {
    number: pull.number,
    tab: pull.tab,
    ...(pull.file ? { file: pull.file } : {}),
    ...(pull.stack ? { stack: /** @type {const} */ (true) } : {}),
  };
}

const PULL_ROUTE = "/api/plugin/github/pull";
const REFRESH_ROUTE = "/api/plugin/github/pull-refresh";
// A 26 KiB local record took 7.8 ms; decoding a synthetic 16 MiB response took
// 13–21 ms in Node. Both routes can answer with the capped record. Allow transfer
// time and the server's intentional CORE_WAIT_TIMEOUT_S and FULL_WAIT_TIMEOUT_S.
const RECORD_RESPONSE_TIMEOUT_MS = 30_000;
// Bounded wait for Markdown body/comment renders (`pull-markdown`) so two hung
// renders can never permanently exhaust `MARKDOWN_CONCURRENCY`.
export const MARKDOWN_REQUEST_TIMEOUT_MS = 15_000;
// The repository's list of pull requests, whose scan says which records GitHub changed.
const CATALOG_REFRESH_ROUTE = "/api/plugin/github/pulls-refresh";
const LABELS_REFRESH_ROUTE = "/api/plugin/github/labels-refresh";
// How the server says, on a 200 and a 304 alike, when the record was last checked and how.
const VERIFIED_HEADER = "x-metabrowser-verified";
const MARKDOWN_ROUTE = "/api/plugin/github/pull-markdown";
const TIMELINE_ROUTE = "/api/plugin/github/pull-timeline";
const TIMELINE_REFRESH_ROUTE = "/api/plugin/github/pull-timeline-refresh";
// Give a transient queue or provider failure one chance to clear while the reader stays.
export const TIMELINE_RETRY_MS = 1000;
// Bounded polling backoff while a coordinator timeline refresh job runs (`refreshing: true`).
const TIMELINE_POLL_BASE_MS = 1000;
const TIMELINE_POLL_CAP_MS = 8000;
const MAX_TIMELINE_POLLS = 12;
// Guided Review leads, when the description carries a guide: it is the author's reading order.
export const TABS = Object.freeze([
  "guided",
  "",
  "conversation",
  "commits",
  "docs",
  "files",
  "checks",
]);
/** How far a title may overhang its two-line box and still be whole: its descenders. */
const TITLE_OVERHANG_PX = 4;
/**
 * Each tab's label and key, in `TABS` order. Conversation, the default, keeps its C, and
 * Docs its D. Guided Review takes the R of gui-ded P-*r*, a review's letter, since Docs holds
 * D. The other two also start with C, so they take a free letter of their label:
 * chan-*g*es, and ch-*e*-cks, whose H is the Commits tab's (History) and whose K moves a
 * row up (docs/design-system.md, "Keyboard Shortcuts"). `C` is also the Charts tab's,
 * which is never shown beside a page.
 */
const PULL_TABS = Object.freeze([
  Object.freeze({ id: "guided", label: "Guided Review", key: "r" }),
  Object.freeze({ id: "", label: "Conversation", key: "c" }),
  Object.freeze({ id: "commits", label: "Commits", key: "m" }),
  Object.freeze({ id: "docs", label: "Docs", key: "d" }),
  Object.freeze({ id: "files", label: "Changes", key: "g" }),
  Object.freeze({ id: "checks", label: "Checks", key: "e" }),
]);
// A cheap tab visibility hint, which does not parse: the server's Markdown parser decides if a
// guide exists, and counts only a top-level fence, so a description that shows the format inside
// another fence gets a tab that says there is no guide (arch-plugin-github.md, "Guided Review").
const GUIDED_FENCE = /^ {0,3}(?:`{3,}|~{3,})[ \t]*guided-review[ \t]*$/m;
// The same hint for a native stack's guide, a `stack-review` block, which the stack's page
// reads (`stack_guided_review` in guided_review.py) and Conversation names in its place.
const STACK_GUIDE_FENCE = /^ {0,3}(?:`{3,}|~{3,})[ \t]*stack-review[ \t]*$/m;

/** Description renders in flight for the Pulls tab's predicted pages. @type {Set<string>} */
const warmingDescriptions = new Set();

/**
 * Read the guide's first step of the pull request *envelope* holds the record of, when its
 * description carries a guide: the front page such a pull request opens on (`shownTabFor`),
 * so a pull request the reader is likely to open next draws its guide at once. The page's
 * own read of the step joins this one, or finds it kept (guide-reads.js).
 *
 * @param {PullEnvelope} envelope
 */
export function warmGuide(envelope) {
  const revision = envelope.record_revision;
  const description = envelope.record?.pull?.body;
  if (revision === null || typeof description !== "string" || !GUIDED_FENCE.test(description)) {
    return;
  }
  guideReads.prefetch(
    guideAsks({ kind: "pull", number: envelope.number }),
    1,
    revision,
    envelope.head_moved === true,
  );
  // The overview waits for both the guide module and the rendered description. Start
  // both beside its first step, while the landing or Quick Search pick is still hidden.
  void import("./guided-review.js").catch(() => {});
  const { source, number } = envelope;
  const key = JSON.stringify([source, number, revision]);
  if (
    source === null ||
    renderedText(source, number, "body", description) ||
    warmingDescriptions.has(key)
  ) {
    return;
  }
  warmingDescriptions.add(key);
  const runWarm = async (/** @type {AbortSignal | undefined} */ signal) => {
    const response = await fetch(`${MARKDOWN_ROUTE}?number=${number}&part=body`, {
      cache: "no-store",
      signal,
    });
    if (response.ok) {
      const body = await response.json();
      if (body.record_revision === revision) {
        rememberRendered(source, number, "body", description, body);
      }
    }
  };
  const deadline = globalThis.window?.MetabrowserRequestErrors?.withRequestDeadline;
  const canDeadline =
    typeof deadline === "function" &&
    typeof AbortSignal === "function" &&
    typeof AbortSignal.timeout === "function" &&
    typeof AbortSignal.any === "function";
  void (
    canDeadline ? deadline(runWarm, { timeoutMs: MARKDOWN_REQUEST_TIMEOUT_MS }) : runWarm(undefined)
  )
    .catch(() => {})
    .finally(() => warmingDescriptions.delete(key));
}

/**
 * The tab a route shows, by its id in `PULL_TABS`. `/pull/<n>` is the pull request's front
 * page: Guided Review when the description has a guide, by the same hint the tab bar reads,
 * and Conversation otherwise. `/pull/<n>/conversation` names Conversation, whose id is "",
 * so a guided pull request's Conversation has an address that always shows it.
 *
 * @param {string} route The route's tab: "", "conversation", or another tab's id.
 * @param {string | null} description The description, or null before the record.
 * @returns {string}
 */
export function shownTabFor(route, description) {
  if (route === "conversation") {
    return "";
  }
  if (route === "") {
    return GUIDED_FENCE.test(description ?? "") ? "guided" : "";
  }
  return route;
}

/**
 * The tab a stack move keeps: the same tab on the next pull request, except that Guided Review
 * goes to its front page, which is its guide when it has one and Conversation otherwise.
 *
 * @param {string} tab The tab on screen.
 */
export function stackTab(tab) {
  return tab === "guided" ? "" : tab;
}

/**
 * The route that shows a tab: the front page's address for the tab the front page shows,
 * so its link and key go to the page already on screen rather than to a second entry of it,
 * and Conversation's is `/pull/<n>/conversation` when the front page is Guided Review
 * (`shownTabFor`).
 *
 * @param {string} id The tab's id in `PULL_TABS`.
 * @param {string | null} description
 * @returns {string}
 */
export function routeForTab(id, description) {
  const front = shownTabFor("", description);
  if (id === front) {
    return "";
  }
  return id === "" ? "conversation" : id;
}

/**
 * Whether *tab* shows the pull request's diff: Changes, every changed file, or Docs, its
 * documents alone (`DOCS_GROUP`). Both read the comparison themselves and own its fetch.
 *
 * @param {string | undefined} tab
 */
export function diffTab(tab) {
  return tab === "files" || tab === "docs";
}

/**
 * Whether a diff document lists no changed file, and its list was not cut short at its
 * bounds: a Docs tab with no document to show.
 *
 * @param {unknown} document_
 */
export function noFiles(document_) {
  const manifest = /** @type {{manifest?: {files?: unknown, truncated?: unknown}} | null} */ (
    document_
  )?.manifest;
  return (
    Array.isArray(manifest?.files) && manifest.files.length === 0 && manifest.truncated !== true
  );
}

/**
 * Whether a comparison's File type counts (the diff route's `view=types`) say it changes a
 * document: its `docs` preset row, the group the Docs tab shows. Null where the answer does
 * not say, and where it counts none of a list cut short at its bounds, which may have left
 * its documents out.
 *
 * @param {unknown} counts
 * @returns {boolean | null}
 */
export function changesDocuments(counts) {
  const answer = /** @type {{type_presets?: unknown, truncated?: unknown} | null} */ (counts);
  const rows = answer?.type_presets;
  if (!Array.isArray(rows)) {
    return null;
  }
  const row = rows.find((entry) => Array.isArray(entry) && entry[0] === "docs");
  if (!Array.isArray(row) || typeof row[1] !== "number") {
    return null;
  }
  if (row[1] > 0) {
    return true;
  }
  return answer?.truncated === true ? null : false;
}

/** @type {Readonly<Record<string, string>>} */
const ABSENCE = Object.freeze({
  not_github: "This server serves no GitHub repository.",
  not_cached: "This pull request has not been fetched yet.",
  schema_mismatch: "The saved copy of this pull request is from another version.",
  unreadable: "The saved copy of this pull request could not be read.",
});

/**
 * What the page says of a refresh's outcome that it words itself, beside copy.js's shared
 * words, and of any other, in one sentence each beside Retry. The job's own message stays
 * in the envelope's `last_refresh.message`, and the failure's Details shows what the event
 * log holds of it.
 * @type {Readonly<Record<string, string>>}
 */
const REFRESH_FAILURES = Object.freeze({
  not_found_or_private: "GitHub could not find this pull request, or this account cannot read it.",
  lender_missing: "The checkout cannot supply these changes.",
});
const REFRESH_FAILED = "Could not refresh this pull request.";
/**
 * Ambient connectivity and rate-limit outcomes: when a cached pull request is already
 * displayed, these surface through the Cloud Status health provider rather than injecting
 * an inline error banner into the header.
 */
export const AMBIENT_CONNECTIVITY_OUTCOMES = new Set([
  "offline",
  "network_error",
  "rate_limited",
  "github_unavailable",
  "timeout",
]);

/**
 * A review's state, said by a chip after its heading where the verb does not say it
 * (mb-novh): every review's heading reads "author reviewed age", as a comment's reads
 * "author commented age", and Approved, Changes requested, and Dismissed are the review's
 * own states, as GitHub marks them. A plain review (COMMENTED) is all in its verb, and a
 * pending one in its "(pending)", so neither has a chip. A state GitHub adds later is
 * shown as itself.
 *
 * @type {Readonly<Record<string, string | null>>}
 */
const REVIEW_STATES = Object.freeze({
  APPROVED: "approved",
  CHANGES_REQUESTED: "changes requested",
  COMMENTED: null,
  DISMISSED: "dismissed",
  PENDING: null,
});

/** @type {Readonly<Record<string, string>>} */
const UNAVAILABLE = Object.freeze({
  comparison: "changes",
});

/** @type {Readonly<Record<string, string>>} */
const TRUNCATED = Object.freeze({
  issue_comments: "comments",
  reviews: "reviews",
  review_comments: "review comments",
});

/**
 * @typedef {{
 *   state: "absent" | "pending" | "current" | "stale",
 *   reason: string | null,
 *   source: string | null,
 *   number: number,
 *   pin: string | null,
 *   pin_ref: string | null,
 *   fetched_at: string | null,
 *   refresh_timing?: MetabrowserRefreshTooltipTiming | null,
 *   verified_at?: string | null,
 *   verified_by?: "catalog" | "fetch" | "probe" | null,
 *   head_moved?: boolean,
 *   changed?: boolean,
 *   checks_pending?: boolean,
 *   fresh_for_s: number,
 *   probe_every_s: number | null,
 *   record_revision: string | null,
 *   refreshing: boolean,
 *   preparing_comparison?: true,
 *   promotable_prefetch?: true,
 *   last_refresh: {outcome: string, message: string | null, reset_at: string | null, at: string} | null,
 *   comparison_route: string | null,
 *   image_route: string | null,
 *   rendered_route?: string | null,
 *   record: Record<string, any> | null,
 *   core_preview: {source: string, number: number, reader: string, observed_at: string,
 *     revision: string, pull: Record<string, any>, comparison_state: "pending" | "no_store" | "not_started"} | null,
 *   repository_labels?: RepositoryLabel[],
 *   labels_pending?: boolean,
 *   no_store?: true,
 *   status?: Record<string, any> | null,
 *   readiness?: PullReadiness | null,
 *   checks?: PullChecks | null,
 *   status_unavailable?: string | null,
 * }} PullEnvelope
 */

/**
 * A head's checks as the server keeps them beside the record (`PullChecks` in
 * pull_status.py): each the latest run of one check, in the bucket `gh pr checks` sorts it
 * into, which only the server decides.
 *
 * @typedef {{name: string, kind: "run" | "status", bucket: string, status?: string | null,
 *   conclusion?: string | null, required?: boolean | null, details_url?: string | null,
 *   app?: string | null, description?: string | null}} PullCheckItem
 * @typedef {{number: number, head: string, observed_at: string, items: PullCheckItem[],
 *   truncated?: boolean}} PullChecks
 */

/**
 * The server's verdict on a pull request's head and the requirements behind it
 * (`Readiness` in pull_readiness.py).
 *
 * @typedef {{kind: string, status: string, summary: string, github_url?: string | null,
 *   tone?: string}} PullRequirement
 * @typedef {{verdict: string, tone: string, label: string, head: string,
 *   observed_at?: string | null, requirements?: PullRequirement[],
 *   auto_merge_summary?: string | null}} PullReadiness
 */

/**
 * Where a requirement's row on the Checks tab links (`readinessModel`): a page on GitHub, as
 * a check's action is (`CheckAction`); a check in the list below it, by its place in that
 * list (`at`), since two checks can share a name, and named by its name (`check`); or a tab
 * of this page. `label` is the link's text and `name` its accessible name: its text, then
 * what it opens.
 *
 * @typedef {CheckAction | {kind: "check", at: number, check: string, label: string, name: string}
 *   | {kind: "tab", tab: string, label: string, name: string}} RequirementLink
 */

/**
 * A pull request's readiness as its page shows it (`readinessModel`): the header's badge, its
 * accessible name and its tooltip, and the Checks tab's Merge status section, the verdict's
 * sentence, a row for each requirement, and auto-merge's. Everything said is the server's
 * (`Readiness` in pull_readiness.py); the page decides only where each row links.
 *
 * @typedef {{kind: string, status: string, tone: import("./pull-readiness.js").ReadinessTone,
 *   word: string, summary: string, link: RequirementLink | null}} RequirementRow
 * @typedef {{verdict: import("./pull-readiness.js").ReadinessVerdict,
 *   tone: import("./pull-readiness.js").ReadinessTone, label: string, name: string,
 *   tip: string | null, sentence: string | null, rows: RequirementRow[],
 *   autoMerge: string | null}} ReadinessModel
 */

/**
 * @typedef {{
 *   kind: "comment" | "review",
 *   id: string,
 *   part: string,
 *   author: string,
 *   avatar: string | null,
 *   at: string | null,
 *   text: string,
 *   truncated: boolean,
 *   review: {state: string, label: string | null} | null,
 * }} TimelineItem
 */

/**
 * @typedef {{kind: "commit", oid: string, subject: string, committed_at: string | null}} TimelineCommit
 * @typedef {import("./conversation-view.js").UnifiedTimelineEvent} TimelineEvent
 * @typedef {import("./conversation-view.js").UnifiedTimelineProjection} TimelineProjection
 */

/**
 * @typedef {{kind: "hunk" | "add" | "del" | "context" | "note", text: string}} HunkLine
 * @typedef {{earlier: string, earlierLines: number, shown: HunkLine[]}} HunkView
 */

/**
 * @typedef {{
 *   id: number,
 *   part: string,
 *   path: string,
 *   line: number | null,
 *   outdated: boolean,
 *   reply: boolean,
 *   author: string,
 *   avatar: string | null,
 *   at: string,
 *   text: string,
 *   truncated: boolean,
 *   hunk: HunkView | null,
 *   hunkTruncated: boolean,
 * }} ReviewCommentItem
 */

/**
 * Where a check's details open, decided once for its link text, its look and its icon.
 * `actions` is a GitHub Actions run, `github` any other page the shell marks as GitHub's,
 * and `external` the check's own site. `name` is the link's accessible name: its text,
 * then the check's.
 *
 * @typedef {{kind: "actions" | "github" | "external", href: string, label: string, name: string}} CheckAction
 */

/**
 * One row of the Checks tab. `bucket` is the server's, and gives the badge its glyph and its
 * tone (`checkBadge` in pull-readiness.js); `label` is the check's own state in words.
 *
 * @typedef {{name: string, detail: string | null, bucket: string, label: string,
 *   required: boolean, action: CheckAction | null}} CheckItem
 */

/**
 * What Browse code is. One server has one pin, and other tabs share it, so opening a pull
 * request moves nothing: a `link` goes to the root of what is served, and a `switch` first
 * serves this pull request's head, by its commit and under its ref. `at` is the full ID of the
 * commit that opens, which a tooltip names short (`mb.shortCommit`).
 *
 * @typedef {{kind: "link", at: string} | {kind: "switch", ref: string, head: string, at: string}} BrowseCode
 */

/**
 * @typedef {{
 *   number: number,
 *   tab: string,
 *   status: "loading" | "absent" | "pending" | "current" | "stale" | "unavailable",
 *   recordRevision: string | null,
 *   textRevision: string | null,
 *   corePreview: boolean,
 *   contentReady: boolean,
 *   message: string | null,
 *   refreshing: boolean,
 *   revalidating: boolean,
 *   refreshingProgress: boolean,
 *   canRefresh: boolean,
 *   retryRead?: true,
 *   canRetryComparison: boolean,
 *   canFetchComparison: boolean,
 *   freshness: string | null,
 *   failure: string | null,
 *   failureOutcome?: string | null,
 *   failureAt?: string | null,
 *   failureHelp?: "install" | "update",
 *   failureAction?: "reset_data",
 *   failureHold?: true,
 *   resetting?: true,
 *   refreshFailed: boolean,
 *   pull: null | {
 *     title: string, number: number, state: import("./pull-state.js").PullState, stateLabel: string, author: string,
 *     avatar: string | null, actorAvatar: string | null, baseRef: string, headRef: string,
 *     baseRepository: string | null, headRepository: string | null, headSha: string,
 *     actor: string | null, action: string,
 *     base: string, head: string, htmlUrl: string, created: string, updated: string,
 *     closed: string | null, closedLabel: string | null, labels: PullLabel[],
 *     text: string, truncated: boolean, commits: number | null,
 *   },
 *   timeline: TimelineItem[],
 *   reviewComments: ReviewCommentItem[],
 *   commentsCount: number,
 *   commentBreakdown: import("./entity-presentation.js").CommentBreakdown | null,
 *   checks: {headline: string, counts: Record<string, number>, items: CheckItem[],
 *     listing?: true} | null,
 *   checkNotes: string[],
 *   readiness: ReadinessModel | null,
 *   notes: string[],
 *   comparison: {left: string, right: string, route?: string, image_route?: string, rendered_route?: string, size_route?: string, branch: {ref: string | null} | null} | null,
 *   comparisonComing: boolean,
 *   head: string | null,
 *   baseRef: string | null,
 *   browse: BrowseCode | null,
 *   filesUnavailable: string,
 *   changesPending: boolean,
 *   checkoutAtHead: string | null,
 *   newCommits: string | null,
 * }} PullModel
 */

/** @param {unknown} value */
function text(value) {
  return typeof value === "string" ? value : "";
}

/** @param {unknown} value */
function list(value) {
  return Array.isArray(value) ? value : [];
}

/** @param {unknown} login */
function who(login) {
  return typeof login === "string" && login ? login : "ghost";
}

/**
 * @typedef {import("./github-ui.js").PullLabel} PullLabel
 * @typedef {import("./github-ui.js").RepositoryLabel} RepositoryLabel
 */

/**
 * Whether the record or core the envelope shows names a label without a usable color that
 * `repository_labels` has no entry for, as a record cached before label colors does while
 * the repository's set lacks it (`mb-varu`).
 *
 * @param {PullEnvelope} envelope
 * @returns {boolean}
 */
function labelsMissing(envelope) {
  const pull = envelope.record !== null ? envelope.record.pull : envelope.core_preview?.pull;
  const known = knownLabels(envelope.repository_labels);
  return list(pull?.labels).some((value) => {
    const label =
      value !== null && typeof value === "object"
        ? /** @type {Record<string, unknown>} */ (value)
        : {};
    return labelColorProperties(label.color) === null && !known.has(text(label.name));
  });
}

// The order `gh pr checks` lists a head's checks in (`pkg/cmd/pr/checks/output.go` in gh
// 2.97.0): failing first, then pending, then the rest, each group in the order the server
// kept them. The bucket is the server's (`state_bucket` in pull_status.py), so the page
// sorts no check into one of its own.
/** @type {readonly string[]} */
const CHECK_ORDER = Object.freeze(["fail", "pending"]);

// `gh pr checks`'s summary of the checks it lists, in the words and the order of precedence
// `checks_sentence` in pull_readiness.py gives the server's counts: its headline is the
// first of these whose bucket has a check, and "All checks were successful" when none
// does; its tallies are each bucket's count in this order, zeros left out.
// tests/test_github_check_summary.py holds the two to the same words.
/** @type {ReadonlyArray<readonly [string, string]>} */
const CHECK_HEADLINES = Object.freeze([
  ["fail", "Some checks were not successful"],
  ["pending", "Some checks are still pending"],
  ["cancel", "Some checks were cancelled"],
]);
const ALL_CHECKS_PASSED = "All checks were successful";
/** @type {ReadonlyArray<readonly [string, string]>} */
const CHECK_TALLIES = Object.freeze([
  ["cancel", "cancelled"],
  ["fail", "failing"],
  ["pass", "successful"],
  ["skipping", "skipped"],
  ["pending", "pending"],
]);

/**
 * The words a check's badge says: its own state as GitHub named it, in lower case. A run
 * says its conclusion once it completed and its status before; a commit status its state.
 *
 * @param {PullCheckItem} item
 */
export function checkLabel(item) {
  const status = text(item.status);
  const state = item.kind === "run" && status !== "COMPLETED" ? status : text(item.conclusion);
  return (state || status).toLowerCase().replaceAll("_", " ") || "unknown";
}

/**
 * *items* in the order `gh pr checks` lists them (`CHECK_ORDER`). Pure, and stable.
 *
 * @template {{bucket: string}} T
 * @param {readonly T[]} items
 * @returns {T[]}
 */
export function checksInOrder(items) {
  const rank = (/** @type {T} */ item) => {
    const at = CHECK_ORDER.indexOf(item.bucket);
    return at < 0 ? CHECK_ORDER.length : at;
  };
  return items
    .map((item, at) => ({ item, at }))
    .sort((left, right) => rank(left.item) - rank(right.item) || left.at - right.at)
    .map(({ item }) => item);
}

/**
 * The summary over *items*' buckets: `gh pr checks`'s headline and each bucket's tally,
 * in `CHECK_TALLIES`' order with zeros left out. Pure.
 *
 * @param {ReadonlyArray<{bucket: string}>} items
 * @returns {{headline: string, counts: Record<string, number>}}
 */
export function checksSummary(items) {
  /** @type {Record<string, number>} */
  const counted = {};
  for (const item of items) {
    counted[item.bucket] = (counted[item.bucket] ?? 0) + 1;
  }
  return bucketsSummary(counted);
}

/**
 * The summary `checksSummary` gives, over each bucket's count rather than the checks in it:
 * the server's counts of a head whose checks are not listed yet. Pure.
 *
 * @param {Readonly<Record<string, number>>} counted
 * @returns {{headline: string, counts: Record<string, number>}}
 */
export function bucketsSummary(counted) {
  const first = CHECK_HEADLINES.find(([bucket]) => (counted[bucket] ?? 0) > 0);
  /** @type {Record<string, number>} */
  const counts = {};
  for (const [bucket, word] of CHECK_TALLIES) {
    if ((counted[bucket] ?? 0) > 0) {
      counts[word] = counted[bucket];
    }
  }
  return { headline: first === undefined ? ALL_CHECKS_PASSED : first[1], counts };
}

/**
 * A side of the pull request as github.com's header names it: the bare branch when head
 * and base are one repository, and `owner:branch` on both sides when they are not, as
 * in "into cli:trunk from 00200200:fix/…". A head whose fork was deleted names no
 * repository, so it differs from the base and the base is qualified too.
 *
 * @param {{ref?: unknown, repository?: unknown} | undefined} side
 * @param {boolean} crossRepository
 */
function sideName(side, crossRepository) {
  const ref = text(side?.ref);
  const repository = typeof side?.repository === "string" ? side.repository : null;
  if (repository === null) {
    return `${ref} (deleted fork)`;
  }
  return crossRepository ? `${repository.split("/")[0]}:${ref}` : ref;
}

/**
 * The conversation: comments and submitted reviews, oldest first. A review with no
 * body and only review comments still appears, as GitHub shows it.
 *
 * @param {Record<string, any>} record
 * @returns {TimelineItem[]}
 */
function timeline(record) {
  /** @type {TimelineItem[]} */
  const items = [];
  for (const comment of list(record.issue_comments)) {
    const id = text(comment.timeline_id) || String(comment.id);
    items.push({
      kind: "comment",
      id,
      part: `issue_comment/${id}`,
      author: who(comment.author),
      avatar: avatarUrl(comment.author_avatar_url),
      at: text(comment.created_at) || null,
      text: text(comment.body),
      truncated: comment.body_truncated === true,
      review: null,
    });
  }
  for (const review of list(record.reviews)) {
    const state = text(review.state);
    const id = text(review.timeline_id) || String(review.id);
    items.push({
      kind: "review",
      id,
      part: `review/${id}`,
      author: who(review.author),
      avatar: avatarUrl(review.author_avatar_url),
      at: typeof review.submitted_at === "string" ? review.submitted_at : null,
      text: text(review.body),
      truncated: review.body_truncated === true,
      review: {
        state,
        label: Object.hasOwn(REVIEW_STATES, state) ? REVIEW_STATES[state] : state.toLowerCase(),
      },
    });
  }
  // A pending review has no time and sorts last; ties keep comments before reviews,
  // then ID order, so the order never depends on the engine's sort.
  return items.sort(
    (left, right) =>
      (left.at ?? "￿").localeCompare(right.at ?? "￿") ||
      (left.kind === right.kind
        ? left.id.length - right.id.length || left.id.localeCompare(right.id)
        : left.kind === "comment"
          ? -1
          : 1),
  );
}

/**
 * Pure projection of PR metadata rail inputs and per-card enrichment (role/bot badges,
 * reactions, edited timestamps, minimized flags, closing issues, review thread resolution)
 * from the cached `PullEnvelope` and optional `UnifiedTimelineProjection`.
 *
 * @param {PullEnvelope | null} envelope
 * @param {import("./conversation-view.js").UnifiedTimelineProjection | null} [projection]
 */
export function describePullMetadata(envelope, projection = null) {
  const record = envelope?.record ?? null;
  const pull = record?.pull ?? null;
  if (!record || !pull) {
    return null;
  }
  const known = knownLabels(envelope?.repository_labels);
  /** @type {Map<string, {login: string, avatar_url: string | null, state: string | null}>} */
  const reviewerMap = new Map();
  for (const rev of list(record.reviews)) {
    const login = typeof rev?.author === "string" ? rev.author : "";
    if (!login || login === pull.author) {
      continue;
    }
    const st = typeof rev.state === "string" ? rev.state.toUpperCase() : "COMMENTED";
    if (st !== "PENDING") {
      reviewerMap.set(login, {
        login,
        avatar_url: avatarUrl(rev.author_avatar_url),
        state: st,
      });
    }
  }
  for (const req of list(pull.requested_reviewers)) {
    const login = typeof req?.login === "string" ? req.login : "";
    if (login && !reviewerMap.has(login)) {
      reviewerMap.set(login, {
        login,
        avatar_url: avatarUrl(req.avatar_url),
        state: "PENDING",
      });
    }
  }
  const requestedTeams = list(pull.requested_teams)
    .filter((t) => t && typeof t.slug === "string")
    .map((t) => ({ slug: t.slug, name: typeof t.name === "string" ? t.name : null }));
  const assignees = list(pull.assignees)
    .filter((a) => a && typeof a.login === "string")
    .map((a) => ({ login: a.login, avatar_url: avatarUrl(a.avatar_url) }));
  const participants = list(pull.participants)
    .filter((p) => p && typeof p.login === "string")
    .map((p) => ({
      login: p.login,
      avatar_url: avatarUrl(p.avatar_url),
      is_bot: p.is_bot === true,
    }));
  const milestone =
    pull.milestone && typeof pull.milestone === "object" && typeof pull.milestone.title === "string"
      ? {
          number: typeof pull.milestone.number === "number" ? pull.milestone.number : null,
          title: pull.milestone.title,
          state: typeof pull.milestone.state === "string" ? pull.milestone.state : null,
          open_issues:
            typeof pull.milestone.open_issues === "number" ? pull.milestone.open_issues : null,
          closed_issues:
            typeof pull.milestone.closed_issues === "number" ? pull.milestone.closed_issues : null,
        }
      : null;

  /** @type {Map<string, {association: string, isBot: boolean, reactions: import("./github-ui.js").ReactionSummary[], editedAt: string | null, isMinimized: boolean, minimizedReason: string | null}>} */
  const cardMeta = new Map();
  const extraMeta = projection?.commentMeta ?? {};
  const collectMeta = (
    /** @type {string} */ key,
    /** @type {Record<string, any>} */ entry,
    /** @type {string} */ idKey,
  ) => {
    const enrich = extraMeta[idKey];
    cardMeta.set(key, {
      association: text(entry.author_association) || "none",
      isBot: entry.author_is_bot === true,
      reactions: list(entry.reactions)
        .filter((r) => r && typeof r.content === "string" && typeof r.count === "number")
        .map((r) => ({ content: r.content, count: r.count })),
      editedAt:
        enrich?.last_edited_at ??
        (typeof entry.last_edited_at === "string" ? entry.last_edited_at : null),
      isMinimized: enrich?.is_minimized === true || entry.is_minimized === true,
      minimizedReason:
        enrich?.minimized_reason ??
        (typeof entry.minimized_reason === "string" ? entry.minimized_reason : null),
    });
  };
  for (const comment of list(record.issue_comments)) {
    const id = text(comment.timeline_id) || String(comment.id);
    collectMeta(`comment/${id}`, comment, `comment:${id}`);
  }
  for (const review of list(record.reviews)) {
    const id = text(review.timeline_id) || String(review.id);
    collectMeta(`review/${id}`, review, `review:${id}`);
  }
  for (const rc of list(record.review_comments)) {
    const id = String(rc.id);
    collectMeta(`review_comment/${id}`, rc, `review_comment:${id}`);
  }

  return {
    rail: /** @type {import("./metadata-rail.js").MetadataRailInput} */ ({
      kind: "pull",
      reviewers: [...reviewerMap.values()],
      requestedTeams,
      assignees,
      milestone,
      development:
        projection === null || projection.state === "unavailable" ? null : projection.closingIssues,
      participants,
      locked: pull.locked === true,
      activeLockReason:
        typeof pull.active_lock_reason === "string" ? pull.active_lock_reason : null,
    }),
    description: {
      association: text(pull.author_association) || "none",
      isBot: pull.author_is_bot === true,
      reactions: (() => {
        const rest = list(pull.reactions)
          .filter((r) => r && typeof r.content === "string" && typeof r.count === "number")
          .map((r) => ({ content: r.content, count: r.count }));
        return rest.length > 0 ? rest : list(projection?.descriptionReactions);
      })(),
      editedAt:
        projection?.descriptionEditedAt ??
        (typeof pull.last_edited_at === "string" ? pull.last_edited_at : null),
    },
    cardMeta,
    knownLabels: known,
  };
}

/** @param {unknown} value @param {string} revision @returns {import("./conversation-view.js").UnifiedTimelineProjection | null} */
function readTimelineProjection(value, revision) {
  return parseUnifiedTimelineProjection(value, revision);
}

/**
 * What one line of a diff hunk is, by its first character. `\ No newline at end of file`
 * is a note about the line before it.
 *
 * @param {string} line
 * @returns {HunkLine["kind"]}
 */
function hunkLineKind(line) {
  if (line.startsWith("@@")) {
    return "hunk";
  }
  if (line.startsWith("+")) {
    return "add";
  }
  if (line.startsWith("-")) {
    return "del";
  }
  return line.startsWith("\\") ? "note" : "context";
}

/**
 * @param {string} line
 * @returns {HunkLine}
 */
function hunkLine(line) {
  return { kind: hunkLineKind(line), text: line };
}

/**
 * How many lines of its side a review comment covers: one, or a multi-line comment's
 * range. `original_*` number the commit the hunk is from, and `line` and `start_line` the
 * head, or are gone when the comment is outdated. A later commit can change the distance
 * between them, so the larger is taken: a line too many costs nothing, and a range cut
 * short is what this exists to prevent.
 *
 * @param {Record<string, any>} comment
 */
function commentedSpan(comment) {
  /** @param {unknown} start @param {unknown} end */
  const span = (start, end) =>
    typeof start === "number" && typeof end === "number" && end >= start ? end - start + 1 : 1;
  return Math.max(
    span(comment.start_line, comment.line),
    span(comment.original_start_line, comment.original_line),
  );
}

/**
 * What a review comment shows of its hunk: `shown` is the tail, from the start of the
 * commented range if that is further back than `HUNK_TAIL_LINES` and no further than
 * `HUNK_RANGE_LINES`, and `earlier` is the text of the rest, `earlierLines` of them, for
 * the disclosure. One string and not a line each, as this runs on every poll and the page
 * compares what it answers as JSON: a line's kind is worked out when it is painted.
 * Counted back from the end, where the commented line is, along the comment's side of the
 * diff, because a hunk cut to fit the record has lost its `@@` line and the numbers it
 * starts from. A range reaching above what the record kept shows all of it. A comment is
 * on one side here: the record does not keep `start_side`, so a range starting on the
 * other side is counted on this one, and any of it that falls outside the tail is in the
 * disclosure.
 *
 * @param {string} hunk
 * @param {Record<string, any>} comment
 * @returns {HunkView}
 */
export function hunkView(hunk, comment) {
  const lines = hunk.replace(/\n$/, "").split("\n");
  const side = comment.side === "LEFT" ? "del" : "add";
  const furthest = Math.max(0, lines.length - HUNK_RANGE_LINES);
  let remaining = commentedSpan(comment);
  let rangeStart = lines.length;
  for (let index = lines.length - 1; index >= furthest && remaining > 0; index -= 1) {
    const kind = hunkLineKind(lines[index]);
    if (kind === "context" || kind === side) {
      remaining -= 1;
      rangeStart = index;
    }
  }
  const first = Math.min(rangeStart, lines.length - HUNK_TAIL_LINES);
  // A disclosure is a row of its own, so it never hides less than a row's worth: one
  // line, in practice the `@@` line of a hunk just past the tail.
  const cut = first <= 1 ? 0 : first;
  return {
    earlier: lines.slice(0, cut).join("\n"),
    earlierLines: cut,
    shown: lines.slice(cut).map(hunkLine),
  };
}

/**
 * A disclosure's lines are one text node until it is first opened, when they become a line
 * each and take their tints, because a record can hold 2,048,000 lines no one opens: 250
 * comments of 16 KiB of blank lines made 4.1M nodes and took 3.4 s, and take 28,000 and 0.4 s
 * this way (`HUNK_RANGE_LINES` says how that was measured). One node and not none, so its
 * text stays in the page for search, and so nothing moves in the frame the browser paints
 * before it fires `toggle`: the node is as tall as the lines will be. Once, as the lines
 * stay; a repaint replaces the disclosure, with its listener, and starts it closed.
 *
 * @param {EventTarget} details
 * @param {ChildNode} plain What it holds until then.
 * @param {string} earlier
 * @param {(lines: HunkLine[]) => Node} paintLines
 */
export function tintOnFirstOpen(details, plain, earlier, paintLines) {
  details.addEventListener(
    "toggle",
    () => plain.replaceWith(paintLines(earlier.split("\n").map(hunkLine))),
    { once: true },
  );
}

/**
 * Review comments by file, each thread's first comment before its replies.
 *
 * @param {Record<string, any>} record
 * @returns {ReviewCommentItem[]}
 */
function reviewComments(record) {
  /** @type {Map<number, Record<string, any>>} */
  const byId = new Map(list(record.review_comments).map((comment) => [comment.id, comment]));
  /** @param {Record<string, any>} comment */
  const root = (comment) => {
    let current = comment;
    const seen = new Set();
    while (typeof current.in_reply_to === "number" && byId.has(current.in_reply_to)) {
      if (seen.has(current.id)) {
        break;
      }
      seen.add(current.id);
      current = /** @type {Record<string, any>} */ (byId.get(current.in_reply_to));
    }
    return current;
  };
  return [...byId.values()]
    .map((comment) => ({ comment, thread: root(comment) }))
    .sort(
      (left, right) =>
        text(left.thread.path).localeCompare(text(right.thread.path)) ||
        left.thread.id - right.thread.id ||
        text(left.comment.created_at).localeCompare(text(right.comment.created_at)) ||
        left.comment.id - right.comment.id,
    )
    .map(({ comment }) => ({
      id: comment.id,
      part: `review_comment/${comment.id}`,
      path: text(comment.path),
      line: typeof comment.line === "number" ? comment.line : null,
      outdated: typeof comment.line !== "number",
      reply: typeof comment.in_reply_to === "number",
      author: who(comment.author),
      avatar: avatarUrl(comment.author_avatar_url),
      at: text(comment.created_at),
      text: text(comment.body),
      truncated: comment.body_truncated === true,
      hunk: text(comment.diff_hunk) === "" ? null : hunkView(text(comment.diff_hunk), comment),
      hunkTruncated: comment.diff_hunk_truncated === true,
    }));
}

const CHECK_ACTION_LABELS = {
  actions: "View action on GitHub",
  github: "View on GitHub",
  external: "View details",
};
// GitHub serves a run's job page under the repository's /actions/ path on github.com.
const ACTIONS_PATH = /^\/[^/]+\/[^/]+\/actions\//;
// The hosts whose links the shell marks with GitHub's icon: `githubHosts` and
// `githubDestination` in static/plugin-sdk-views.js, which also leave out an address with
// a port or credentials. A check is GitHub's by the same rule, so its look and its mark
// agree; the Checks session asserts that they do for each kind of address.
const GITHUB_HOSTS = new Set([
  "github.com",
  "www.github.com",
  "cli.github.com",
  "docs.github.com",
  "gist.github.com",
  "api.github.com",
]);
const ACTIONS_APP = "GitHub Actions";

/**
 * A check's action, or `null` when its address is not one a page may follow (absent, or
 * not http(s)), so that no link text names an action that does not exist.
 *
 * @param {string} name
 * @param {unknown} url
 * @param {string} base
 * @returns {CheckAction | null}
 */
function checkAction(name, url, base) {
  const href = safeLink(typeof url === "string" ? url : null, base);
  if (href === null) {
    return null;
  }
  const { hostname, pathname, port, username, password } = new URL(href);
  /** @type {CheckAction["kind"]} */
  const kind =
    !GITHUB_HOSTS.has(hostname) || port || username || password
      ? "external"
      : (hostname === "github.com" || hostname === "www.github.com") && ACTIONS_PATH.test(pathname)
        ? "actions"
        : "github";
  const label = CHECK_ACTION_LABELS[kind];
  return { kind, href, label, name: `${label}: ${name}` };
}

/**
 * The checks of the head shown, as the Checks tab lists them, or `null` when the server
 * keeps none of that head: a status is never shown for a head it does not describe.
 *
 * @param {PullChecks | null | undefined} kept the envelope's `checks`
 * @param {string} head the head the record or core shown names
 * @param {string} base The pull request's page.
 */
function checks(kept, head, base) {
  if (kept === null || kept === undefined || head === "" || kept.head !== head) {
    return null;
  }
  /** @type {CheckItem[]} */
  const items = checksInOrder(list(kept.items)).map((check) => {
    const name = text(check.name);
    const action = checkAction(name, check.details_url, base);
    const app = typeof check.app === "string" ? check.app : null;
    const description = typeof check.description === "string" ? check.description : null;
    return {
      name,
      // An Actions link already says where the run is; any other app is named.
      detail:
        check.kind === "run"
          ? app === ACTIONS_APP && action?.kind === "actions"
            ? null
            : app
          : description,
      bucket: text(check.bucket),
      label: checkLabel(check),
      // Only true is required: a check the server could not say of is drawn as one no rule
      // requires, as GitHub's list draws it (`CheckItem.required` in pull_status.py).
      required: check.required === true,
      action,
    };
  });
  return { ...checksSummary(items), items };
}

/**
 * The one note over the checks, when they are missing or cut short: what the status's
 * last read left (`status_unavailable`), when it left nothing of the head shown, or the
 * list cut at its bound.
 *
 * @param {PullEnvelope} envelope
 * @param {string} head
 * @returns {string[]}
 */
function checkNotes(envelope, head) {
  const kept = envelope.checks;
  const shown = kept !== null && kept !== undefined && head !== "" && kept.head === head;
  if (shown && kept.truncated === true) {
    return ["Only some checks are shown."];
  }
  return !shown && typeof envelope.status_unavailable === "string"
    ? [
        envelope.status_unavailable === "rate_limited"
          ? rateLimitText(null)
          : refreshFailureText(envelope.status_unavailable, {}, "Checks could not be loaded."),
      ]
    : [];
}

/**
 * The summary of the head shown's checks while the page has no list of them: the status's
 * counts, when the status describes that head and no read has listed its checks yet
 * (`ChecksSummary.listed_at` in pull_status.py), as the Pulls tab's scan leaves it until the
 * page's own read lists them. `null` when there is a list, or no status of the head, or it
 * counts no check. A scan's status is drawn as a read's is: who observed it changes nothing
 * it says.
 *
 * @param {PullEnvelope} envelope
 * @param {string} head
 * @returns {PullModel["checks"]}
 */
function checksListing(envelope, head) {
  const status = envelope.status;
  const summary = status?.checks;
  if (
    envelope.checks != null ||
    head === "" ||
    status?.head !== head ||
    summary === null ||
    typeof summary !== "object" ||
    summary.listed_at != null
  ) {
    return null;
  }
  /** @type {Record<string, number>} */
  const counted = {};
  for (const [bucket, count] of Object.entries(summary.counts ?? {})) {
    if (typeof count === "number" && count > 0) {
      counted[bucket] = count;
    }
  }
  if (Object.keys(counted).length === 0) {
    return null;
  }
  return { ...bucketsSummary(counted), items: [], listing: true };
}

// What a requirement's in-page link says: a check in the list, or the review that asked for
// changes, on the Conversation tab.
const CHECK_TARGET = "View check";
const REVIEW_TARGET = "View in Conversation";

/**
 * Where a requirement's row links, by its kind and its status: Checks to the first failing or
 * running check in the list below it, Reviews that asked for changes to the Conversation tab
 * when it shows a review that did, and anything else to the page the server names on GitHub
 * (`github_url`), where the reader can act on it. A met requirement asks nothing, and links
 * nowhere. Pure.
 *
 * @param {PullRequirement} requirement
 * @param {PullModel["checks"]} shownChecks
 * @param {TimelineItem[]} shownTimeline
 * @param {string} base The pull request's page.
 * @returns {RequirementLink | null}
 */
function requirementLink(requirement, shownChecks, shownTimeline, base) {
  const status = text(requirement.status);
  if (status === "met") {
    return null;
  }
  const kind = text(requirement.kind);
  if (kind === "checks") {
    const items = shownChecks?.items ?? [];
    const at = items.findIndex((item) => item.bucket === (status === "unmet" ? "fail" : "pending"));
    if (at >= 0) {
      return {
        kind: "check",
        at,
        check: items[at].name,
        label: CHECK_TARGET,
        name: `${CHECK_TARGET}: ${items[at].name}`,
      };
    }
  }
  if (
    kind === "reviews" &&
    status === "unmet" &&
    shownTimeline.some((item) => item.review?.state === "CHANGES_REQUESTED")
  ) {
    return {
      kind: "tab",
      tab: "",
      label: REVIEW_TARGET,
      name: `${REVIEW_TARGET}: ${text(requirement.summary)}`,
    };
  }
  return checkAction(statusWord(kind), requirement.github_url, base);
}

/**
 * A pull request's readiness as its page shows it, or `null` with none: a closed or merged
 * pull request, or one the server judged nothing of (`judged_readiness` in pull_route.py).
 * Pure.
 *
 * - The header's badge says the server's label, its accessible name adds auto-merge's
 *   sentence while it is on, and its tooltip (`tip`) the requirements that are not met,
 *   which the badge abbreviates. A clear draft's tooltip explains how to leave draft mode.
 * - The Merge status section's sentence is the requirement that heads the verdict: the first,
 *   in the server's order, at the worst status among them (`STATUS_ORDER`, the server's), as
 *   the server chose the verdict by. For a clear draft, it explains how to leave draft mode.
 * - Each requirement's row is its chip, the glyph of the verdict it heads and its status's
 *   word in the tone the server gave it, then the server's sentence and its link
 *   (`requirementLink`). A row with a status or a tone this build does not draw is left out.
 *
 * @param {PullReadiness | null | undefined} readiness
 * @param {PullModel["checks"]} shownChecks
 * @param {TimelineItem[]} shownTimeline
 * @param {string} base The pull request's page.
 * @param {boolean} [statusReadFailed]
 * @returns {ReadinessModel | null}
 */
export function readinessModel(
  readiness,
  shownChecks,
  shownTimeline,
  base,
  statusReadFailed = false,
) {
  if (readiness === null || readiness === undefined || typeof readiness !== "object") {
    return null;
  }
  const label = text(readiness.label);
  const verdict = /** @type {ReadinessModel["verdict"]} */ (text(readiness.verdict));
  let note = null;
  if (verdict === "ready_for_review") {
    note = "This PR is a draft. Mark it ready for review on GitHub before merging.";
  } else if (verdict === "status_unavailable") {
    note = statusReadFailed
      ? "Merge status could not be loaded. Use Refresh to try again."
      : "There is no merge status for the current commit and base branch yet.";
  }
  const autoMerge = text(readiness.auto_merge_summary) || null;
  /** @type {RequirementRow[]} */
  const rows = list(readiness.requirements)
    .filter(
      (requirement) =>
        STATUS_ORDER.includes(
          /** @type {import("./pull-readiness.js").RequirementStatus} */ (
            text(requirement?.status)
          ),
        ) &&
        TONES.includes(
          /** @type {import("./pull-readiness.js").ReadinessTone} */ (text(requirement?.tone)),
        ),
    )
    .map((requirement) => {
      const status = text(requirement.status);
      return {
        kind: text(requirement.kind),
        status,
        tone: /** @type {import("./pull-readiness.js").ReadinessTone} */ (text(requirement.tone)),
        word: statusWord(status),
        summary: text(requirement.summary),
        link: requirementLink(requirement, shownChecks, shownTimeline, base),
      };
    });
  const unmet = rows.filter((row) => row.status !== "met");
  const worst = STATUS_ORDER.find((status) => unmet.some((row) => row.status === status));
  return {
    // The server's, as it named them: the page draws a verdict and a tone it was given.
    verdict,
    tone: /** @type {ReadinessModel["tone"]} */ (text(readiness.tone)),
    label,
    name: autoMerge === null ? label : `${label}. ${autoMerge}`,
    tip: unmet.length === 0 ? note : unmet.map((row) => row.summary).join(" "),
    sentence: rows.find((row) => row.status === worst)?.summary ?? note,
    rows,
    autoMerge,
  };
}

/**
 * "a", "a and b", or "a, b, and c".
 *
 * @param {string[]} words
 */
function joinedWords(words) {
  return words.length < 3
    ? words.join(" and ")
    : `${words.slice(0, -1).join(", ")}, and ${words.at(-1)}`;
}

/**
 * The one note over the conversation when part of it is missing or cut short: at most one
 * sentence, never one per part. A part that could not be read at all outweighs a list or
 * text that was cut, which still shows what it holds. Why a part could not be read stays
 * in the record's `unavailable`, and Files changed says why its Changes are missing
 * (`filesUnavailableText`). The checks are the status's, with a note of their own
 * (`checkNotes`).
 *
 * @param {Record<string, any>} record
 * @returns {string[]}
 */
function notes(record) {
  const truncated = record.truncated ?? {};
  const missing = Object.entries(record.unavailable ?? {})
    .filter(([part, why]) => !(part === "comparison" && why === "no_store"))
    .map(([part]) => (Object.hasOwn(UNAVAILABLE, part) ? UNAVAILABLE[part] : "some details"));
  if (missing.length > 0) {
    const parts = joinedWords([...new Set(missing)]);
    return [`${parts.charAt(0).toUpperCase()}${parts.slice(1)} could not be loaded.`];
  }
  const cut = Object.keys(TRUNCATED).filter((name) => truncated[name] === true);
  const textCut = truncated.text === true;
  if (cut.length > 0 && textCut) {
    return ["Only part of this conversation is shown."];
  }
  if (cut.length > 0) {
    return [`Only some ${joinedWords(cut.map((name) => TRUNCATED[name]))} are shown.`];
  }
  return textCut ? ["Some long text is shortened."] : [];
}

/**
 * What Files changed says in place of a diff, from the state the record names. Pure.
 *
 * One statement in a reader's terms, with the one remedy that can work. A merge base the
 * store's shallow history cannot settle is not a failure to read: the diff could be
 * computed and would be a guess, so the page shows none, and a refresh fetches the history
 * that settles it. The reason itself stays in the record's `unavailable.comparison`, which
 * docs/reference-plugin-github.md explains.
 *
 * @param {unknown} why The record's `unavailable.comparison`.
 * @returns {string}
 */
export function filesUnavailableText(why) {
  if (why === "base_uncertain") {
    return "Changes need more of this checkout’s history. Refresh to fetch it.";
  }
  if (why === "no_store") {
    return "Changes could not be fetched.";
  }
  if (why === "comparison_timeout") {
    return "Changes took too long to prepare. Refresh to try again.";
  }
  if (why === "comparison_too_large") {
    return "Changes are too large to show here. GitHub shows them.";
  }
  if (why === "commits_unavailable") {
    return "Changes need commits that are missing here. Refresh to fetch them.";
  }
  if (why === "no_merge_base") {
    return "Changes cannot be shown because this pull request’s branches share no history.";
  }
  return "Changes could not be shown.";
}

/** What Changes says for a record without a store before anything has failed. */
const CHANGES_NOT_FETCHED = "Changes have not been fetched.";

/**
 * Failures that another automatic attempt would only repeat: the store's acquisition
 * (`checkout.py`'s `_acquire_comparison`), and an origin or pull request that cannot be
 * read, which the comparison job's own metadata read would meet again.
 */
const HELD_COMPARISON_FAILURES = new Set([
  "lender_missing",
  "git_failed",
  "fetch_failed",
  "not_found_or_private",
]);

/**
 * Whether the recorded outcome holds Changes' automatic comparison attempt for the
 * reader's Retry of Changes: GitHub's rate limit before it lifts, which the job's metadata
 * read would meet, or one of `HELD_COMPARISON_FAILURES` recorded since the record was
 * written, which a new visit would only repeat. A request with `retry` bypasses the
 * server's own guards, so the page holds itself. Pure.
 *
 * @param {PullEnvelope | null} envelope
 * @param {number} nowMs
 */
export function comparisonHeld(envelope, nowMs) {
  const last = envelope?.last_refresh ?? null;
  if (last === null) {
    return false;
  }
  if (last.outcome === "rate_limited") {
    return last.reset_at !== null && Date.parse(last.reset_at) > nowMs;
  }
  // An unreadable stamp cannot show the record is newer, so the outcome still holds.
  return (
    HELD_COMPARISON_FAILURES.has(last.outcome) &&
    !(Date.parse(last.at) < Date.parse(envelope?.record?.fetched_at ?? ""))
  );
}

/**
 * Whether Changes will ask for the record's missing comparison by itself: the page is on
 * Changes at its own address, has not asked yet, and no recorded outcome holds the ask.
 * The controller asks only on this, once the page is visible, its read succeeded, nothing
 * else is in flight, and the address names Changes; `describePull` shows progress only on
 * it, so the page never spins for an attempt that will not run. A Pulls-tab file walk
 * that will settle on Changes owns it for display, since its address follows. Pure.
 *
 * @param {PullEnvelope | null} envelope
 * @param {{tab: string, nowMs: number, ownsChanges?: boolean, comparisonAttempted?: boolean, online?: boolean}} page
 */
export function comparisonQueued(envelope, page) {
  return (
    page.online !== false &&
    diffTab(page.tab) &&
    page.ownsChanges !== false &&
    page.comparisonAttempted !== true &&
    envelope?.record?.unavailable?.comparison === "no_store" &&
    !comparisonHeld(envelope, page.nowMs)
  );
}

/**
 * The header sentence's action, a verb and the commits it moves: "wants to merge 1 commit",
 * "merged 6 commits", or the verb alone where the count is not known. A pull request's page
 * and a stack's say it alike (docs/design-system.md, "The Stack Page").
 *
 * @param {string} verb
 * @param {number | null} commits
 */
export function actionWords(verb, commits) {
  return commits === null ? verb : `${verb} ${commits} commit${commits === 1 ? "" : "s"}`;
}

/**
 * The header sentence's actors and action, a pull request's and a stack's alike: once merged,
 * its mergers, "merged 6 commits", and none where no merger is known, so the action is said
 * alone rather than crediting anyone; otherwise its authors, "wants to merge 1 commit", or
 * "want to merge" after two or more.
 *
 * @template T
 * @param {boolean} merged
 * @param {T[]} authors
 * @param {T[]} mergers
 * @param {number | null} commits
 * @returns {{actors: T[], action: string}}
 */
export function headerSentence(merged, authors, mergers, commits) {
  const actors = merged ? mergers : authors;
  const verb = merged ? "merged" : actors.length > 1 ? "want to merge" : "wants to merge";
  return { actors, action: actionWords(verb, commits) };
}

/**
 * An offline page explains where its cached content came from.
 *
 * @param {string} age
 */
export function offlineFetchNote(age) {
  return `Offline · fetched ${age} via GitHub CLI`;
}

/** Header and description fields shared by a full record and a validated core preview.
 * @param {Record<string, any>} pull
 * @param {ReadonlyMap<string, RepositoryLabel>} [known] the repository's labels, by name,
 *   for a label the record names without a color
 * @returns {NonNullable<PullModel["pull"]>}
 */
function describeCore(pull, known = new Map()) {
  const crossRepository = pull.head?.repository !== pull.base?.repository;
  const state = displayState(pull);
  const commits = typeof pull.commits === "number" ? pull.commits : null;
  // "<merger> merged 6 commits", and for an open, draft, or closed pull request
  // "<author> wants to merge 1 commit", with "<head> → <base>" on the branch line under it.
  // The verbs are github.com's; the branches read source → target, never github.com's
  // "into <base> from <head>" (docs/design-system.md, "Merge Direction"). An account GitHub
  // deleted is its "ghost"; a record that names no merger at all says only "merged 6
  // commits", rather than crediting anyone (`headerSentence`, which a stack's says too).
  const sentence = headerSentence(
    state === "merged",
    [who(pull.author)],
    typeof pull.merged_by === "string" && pull.merged_by ? [pull.merged_by] : [],
    commits,
  );
  return {
    title: text(pull.title),
    number: pull.number,
    state,
    stateLabel: state[0].toUpperCase() + state.slice(1),
    author: who(pull.author),
    avatar: avatarUrl(pull.author_avatar_url),
    actorAvatar: avatarUrl(state === "merged" ? pull.merged_by_avatar_url : pull.author_avatar_url),
    baseRef: text(pull.base?.ref),
    headRef: text(pull.head?.ref),
    baseRepository: text(pull.base?.repository) || null,
    headRepository: text(pull.head?.repository) || null,
    headSha: text(pull.head?.sha),
    actor: sentence.actors[0] ?? null,
    action: sentence.action,
    base: sideName(pull.base, crossRepository),
    head: sideName(pull.head, crossRepository),
    htmlUrl: text(pull.html_url),
    created: text(pull.created_at),
    updated: text(pull.updated_at),
    closed: state === "merged" ? pull.merged_at : state === "closed" ? pull.closed_at : null,
    closedLabel: state === "merged" ? "merged" : state === "closed" ? "closed" : null,
    labels: list(pull.labels).map((label) => describeLabel(label, known)),
    // The header's size line opens with it (docs/design-system.md, "Change Size Line").
    commits,
    text: text(pull.body),
    truncated: pull.body_truncated === true,
  };
}

/**
 * What the page shows for one answer of the pull route. Pure.
 *
 * @param {PullEnvelope | null} envelope
 * *checkoutHead* is the served checkout's `HEAD`, on a folder, which has no pin.
 * *checkoutPin* marks a checkout's revision, which can open files at its own commit.
 *
 * The controller says what it will send. *fetchQueued* is a selected fetch not asked
 * for yet that the page will send once it is visible or the reader stops; *ownsChanges*
 * is whether the address names Changes, which an automatic comparison needs (see
 * `comparisonQueued`); *comparisonRefusal* is why the page's last comparison request
 * was refused, kept until it asks again. *refreshDue* is the page's own automatic refresh of
 * a stale record, scheduled or on its way, and *readerRefresh* a refresh the reader asked
 * for that the server is still running; and *online* is false when the browser reports no
 * network.
 *
 * Content already shown is never covered by progress: while a refresh runs or is about to,
 * `revalidating` says so, and the page breathes its progress text. A cached page can
 * explain why it cannot refresh when offline, rate limited, or waiting for a retry.
 *
 * *listed* is what the repository's list said of this pull request, whose state is shown
 * when the list saw a later update than the record or preview did.
 *
 * `comparisonComing` is a comparison on its way that the page has none of yet, so the Diff
 * summary's row waits for it (mb-onr2), from the page's first paint (mb-30dz): before
 * anything is read, until a read fails; with no record or core, while the selected read
 * runs or will be sent, or the page waits for the reader to send it; a core preview while a
 * read that brings its record runs or will be sent, unless the server said it has no store
 * to compare in (`comparison_state: "no_store"`); and a record whose comparison is not in
 * the store and that the page asked the server to prepare, as Conversation's idle work does
 * (`preparing_comparison`) and Changes does while it fetches it. A pull request that is not
 * GitHub's, a server or core with no store (`no_store`), and a read that failed with nothing
 * running have none coming until Changes asks, so the placeholder never outlives its wait.
 *
 * `head` is the head commit the page knows, the one its Diff summary is drawn for: the
 * comparison's, else the record's or the core's, and null before either; `baseRef` is the
 * record's or the core's base branch.
 *
 * @param {{number: number, tab: string, nowMs: number, error?: string | null, errorFromComparison?: boolean, errorFromRefresh?: boolean, fetching?: boolean, fetchQueued?: boolean, refreshPending?: boolean, resetting?: boolean, readerRefresh?: boolean, refreshDue?: boolean, online?: boolean, ownsChanges?: boolean, comparisonAttempted?: boolean, comparisonRefusal?: string | null, waitForReader?: boolean, checkoutHead?: string | null, checkoutPin?: boolean, sourceRoutes?: boolean, listed?: {state: import("./pull-state.js").PullState, updatedAt: string} | null, listedComments?: number | null}} page
 * @returns {PullModel}
 */
export function describePull(envelope, page) {
  /** @type {PullModel} */
  const model = {
    number: page.number,
    tab: page.tab,
    status: "unavailable",
    recordRevision: null,
    textRevision: null,
    corePreview: false,
    contentReady: Boolean(page.error),
    message: page.error ?? null,
    refreshing: false,
    revalidating: false,
    refreshingProgress: false,
    canRefresh: false,
    canRetryComparison: false,
    canFetchComparison: false,
    freshness: null,
    failure: null,
    refreshFailed: false,
    pull: null,
    timeline: [],
    reviewComments: [],
    commentsCount: 0,
    commentBreakdown: null,
    checks: null,
    checkNotes: [],
    readiness: null,
    notes: [],
    comparison: null,
    comparisonComing: false,
    head: null,
    baseRef: null,
    browse: null,
    filesUnavailable: filesUnavailableText(null),
    changesPending: false,
    checkoutAtHead: null,
    newCommits: null,
  };
  if (envelope === null) {
    // Nothing read yet: the page shows a skeleton, and an error once a read failed.
    model.status = page.error ? "unavailable" : "loading";
    // The first read brings the record, or the core whose read prepares its comparison, so
    // the Diff summary's row waits from the first paint rather than empty until the core.
    // Until it answers the page cannot know that the server has no store (`no_store`) or
    // serves no GitHub repository: on such a server the placeholder ends with that answer.
    model.comparisonComing = !page.error;
    return model;
  }
  model.status = envelope.state;
  // A refresh is said while it runs only when it is news: GitHub changed the pull request
  // since the record (`changed`, `head_moved`), the reader asked for it (`readerRefresh`), or
  // there is no record yet. One the clock alone asks for, of a record nothing says changed,
  // runs without a word, and a record it brings is painted when it comes: measured
  // 2026-11-30 in headless Chrome, a pull request merged a day earlier said "Refreshing…"
  // for 1.3 s on open and 3.4 s more on Changes, and the refresh changed nothing.
  const news =
    envelope.record === null ||
    envelope.changed === true ||
    envelope.head_moved === true ||
    page.readerRefresh === true;
  model.refreshing =
    (envelope.refreshing && news && (diffTab(page.tab) || !envelope.preparing_comparison)) ||
    page.refreshPending === true;
  model.revalidating = model.refreshing || (page.refreshDue === true && news);
  const offline = page.online === false;
  const last = envelope.last_refresh;
  // What the last attempt said stays until a refresh actually runs, so an automatic ask that
  // the server answers at once does not blink it.
  // A rate limit holds the automatic refresh, which asks again by itself when it lifts.
  const heldUntil = rateLimitLifts(envelope);
  const held = heldUntil > page.nowMs;
  if (last?.outcome === "rate_limited" && !envelope.refreshing) {
    // Held, not failed: the time named is the one the page next asks at. It begins and
    // lifts by itself and asks nothing of the reader, so it keeps the row to one line.
    model.failureHold = true;
    model.failureOutcome = "rate_limited";
    model.failure = rateLimitText(
      Number.isFinite(heldUntil) ? new Date(heldUntil).toISOString() : null,
      page.nowMs,
    );
  } else if (last !== null && last.outcome !== "succeeded" && !envelope.refreshing) {
    // The pull request shown stays, so the sentence says only what went wrong.
    model.failure = refreshFailureText(last.outcome, REFRESH_FAILURES, REFRESH_FAILED);
    model.failureOutcome = last.outcome;
    model.failureAt = last.at ?? null;
    const help = setupHelp(last.outcome);
    if (help !== undefined) {
      model.failureHelp = help;
    }
    if (refreshOutcomePolicy(last.outcome)?.action === "reset_data") {
      model.failureAction = "reset_data";
    }
  }
  if (page.resetting === true) {
    model.resetting = true;
  }
  // What Retry on the status row asks again for (mb-ablv): a refresh that failed, but not a
  // rate limit's hold, which lifts by itself, or a reader's refresh that was refused or
  // failed to reach the server.
  model.refreshFailed =
    (model.failure !== null && model.failureHold !== true) ||
    (Boolean(page.error) && page.errorFromRefresh === true);
  const record = envelope.record;
  if (record === null && envelope.core_preview !== null) {
    const preview = envelope.core_preview;
    model.pull = describeCore(
      withListedState(preview.pull, page.listed),
      knownLabels(envelope.repository_labels),
    );
    model.corePreview = true;
    model.commentBreakdown = null;
    model.commentsCount = pullCommentsCount(null, page.listedComments ?? null);
    model.textRevision = textRevision(envelope);
    model.head = text(preview.pull?.head?.sha) || null;
    model.baseRef = text(preview.pull?.base?.ref) || null;
    // The verdict is the status's, beside the core as beside a record: the header says it
    // while the record is on its way, and the Checks tab has no list to link into yet. It
    // judged the core's state, so a state the list says instead draws none.
    model.readiness = readinessForState(
      readinessModel(
        envelope.readiness,
        null,
        [],
        model.pull.htmlUrl,
        typeof envelope.status_unavailable === "string",
      ),
      displayState(preview.pull),
      model.pull.state,
    );
    model.contentReady = true;
    model.message = page.error ?? null;
    model.refreshingProgress = model.refreshing && model.failure === null;
    if (offline) {
      model.freshness = `Offline · description fetched ${relativeAge(preview.observed_at, page.nowMs)} via GitHub CLI`;
    }
    model.canRefresh =
      envelope.state === "absent" &&
      envelope.reason !== "not_github" &&
      !envelope.refreshing &&
      !page.fetching &&
      !offline;
    // Only the selected fetch on its way, or still to be sent, prepares the record. A refused
    // or failed one leaves nothing running, which the navigation's Refresh then starts.
    model.changesPending =
      model.refreshing ||
      (diffTab(page.tab) && (page.fetching === true || page.fetchQueued === true));
    model.filesUnavailable =
      "Changes are unavailable because the full pull request could not be loaded.";
    // The record follows the core, and its comparison with it unless the server has no store;
    // a core read from the cache (`not_started`) has its record coming once a read runs.
    model.comparisonComing =
      preview.comparison_state !== "no_store" &&
      envelope.no_store !== true &&
      (envelope.refreshing || page.fetching === true || page.fetchQueued === true);
    return model;
  }
  if (record === null) {
    const fetching = envelope.state === "pending" || page.fetching === true;
    if (fetching) {
      model.status = "pending";
    }
    model.message = fetching
      ? null
      : (page.error ?? ABSENCE[envelope.reason ?? ""] ?? ABSENCE.not_cached);
    // Nothing is shown to refresh: the skeleton or the message is all there is.
    model.revalidating = false;
    model.contentReady = Boolean(page.error) || (!fetching && !page.waitForReader);
    // The selected read, running, still to be sent, or waiting for the reader, brings the
    // core and then the record; nothing running after a failure brings neither.
    model.comparisonComing =
      envelope.reason !== "not_github" &&
      envelope.no_store !== true &&
      (fetching || page.fetchQueued === true || page.waitForReader === true);
    model.canRefresh =
      !fetching &&
      envelope.state === "absent" &&
      envelope.reason !== "not_github" &&
      !envelope.refreshing &&
      !offline;
    return model;
  }
  model.recordRevision = envelope.record_revision;
  model.textRevision = textRevision(envelope);
  model.contentReady = true;
  // A comparison's refusal is said where its Retry is, in the Changes body (below), not on
  // the header's status line, which then showed it on Changes alone and moved the tab bar
  // 27 px between tabs (B5 of review B on #506). Any other error is the header's, on every
  // tab, a refused Refresh's among them, whatever its words (C3 of review C).
  model.message = page.error && page.errorFromComparison !== true ? page.error : null;
  // A refresh the page is about to ask for, said or not, is not offered as well.
  model.canRefresh =
    !envelope.refreshing && !model.revalidating && page.refreshDue !== true && !held && !offline;
  const stamp = record.fetched_at ?? envelope.fetched_at ?? null;
  model.refreshingProgress =
    model.failure === null && (model.revalidating || (envelope.refreshing && news));
  if (offline && envelope.state === "stale") {
    model.freshness = offlineFetchNote(relativeAge(record.fetched_at ?? null, page.nowMs));
  } else if (model.refreshingProgress && stamp !== null) {
    model.freshness = `Updated ${relativeAge(stamp, page.nowMs)}`;
  }
  if (envelope.head_moved === true) {
    // The diff on screen stays until the reader takes the newer one, which a refresh offers.
    model.newCommits = model.revalidating
      ? "New commits were pushed; updating."
      : "New commits were pushed to this pull request.";
  }
  const pull = record.pull ?? {};
  model.pull = describeCore(
    withListedState(pull, page.listed),
    knownLabels(envelope.repository_labels),
  );
  model.timeline = timeline(record);
  model.reviewComments = reviewComments(record);
  model.commentBreakdown = pullCommentBreakdown(record);
  model.commentsCount = pullCommentsCount(record, page.listedComments ?? null);
  const head = text(pull.head?.sha);
  // The checks and the verdict are the status's, beside the record: a check that finishes
  // changes them and leaves the record, and the conversation drawn from it, alone. The
  // verdict judged the record's state, so a state the list says instead draws none.
  model.checks = checks(envelope.checks, head, model.pull.htmlUrl) ?? checksListing(envelope, head);
  model.checkNotes = checkNotes(envelope, head);
  model.readiness = readinessForState(
    readinessModel(
      envelope.readiness,
      model.checks,
      model.timeline,
      model.pull.htmlUrl,
      typeof envelope.status_unavailable === "string",
    ),
    displayState(pull),
    model.pull.state,
  );
  model.notes = notes(record);
  model.head = head || null;
  model.baseRef = text(pull.base?.ref) || null;
  const headRef = `refs/pull/${pull.number}/head`;
  // The PR's head ref belongs to a mirror. A checkout can link to a PR
  // head that it is already serving.
  const canOpenHead = page.checkoutPin !== true || envelope.pin === head;
  if (page.sourceRoutes === true && head !== "") {
    model.browse = { kind: "link", at: head };
  } else if (canOpenHead && envelope.pin !== null && head !== "") {
    model.browse = { kind: "link", at: envelope.pin };
    if (envelope.pin !== head) {
      // A branch, a tag, or another pull request. Nothing is wrong, so nothing is said:
      // reading a pull request does not need its code served. A pin on this pull request's
      // own head is here only until the server has followed the head a refresh just read
      // (`follows_moves` in mirror_refresh.py), and the page then reloads on it.
      model.browse = { kind: "switch", ref: headRef, head, at: head };
    }
  }
  if (envelope.pin === null && head !== "" && page.checkoutHead === head) {
    // A checkout has no pin, so no Browse code: its working tree is not the pull request's
    // code. When its HEAD is this pull request's head, that much is so, and the page says it.
    model.checkoutAtHead = "This checkout’s HEAD is this pull request’s head.";
  }
  model.filesUnavailable = filesUnavailableText(record.unavailable?.comparison ?? null);
  if (record.unavailable?.comparison === "no_store" && diffTab(page.tab)) {
    // Progress only for an attempt running or still to be sent, Retry only once one
    // failed or a recorded outcome holds it, and Fetch only when nothing will ask.
    // A failed read before any attempt waits for the next good one, which then asks.
    const queued = comparisonQueued(envelope, page);
    const failed = page.comparisonAttempted === true || comparisonHeld(envelope, page.nowMs);
    model.changesPending = model.refreshing || (queued && !page.error);
    model.canRetryComparison = !offline && !model.changesPending && failed;
    model.canFetchComparison = !offline && !model.changesPending && !failed && !queued;
    model.canRefresh = false;
    if (!model.changesPending) {
      if (!failed) {
        model.filesUnavailable = CHANGES_NOT_FETCHED;
      } else if (typeof page.comparisonRefusal === "string") {
        // A later read clears the refusal's error; its reason stays until the page asks again.
        // Each refusal is one sentence (copy.js), so the two make the message's limit of two.
        model.filesUnavailable = `${model.filesUnavailable} ${page.comparisonRefusal}`;
      }
    }
  }
  const comparison = pullComparison(envelope);
  if (comparison !== null) {
    // The Diff summary's head: the comparison's, which a record read at a newer head keeps.
    model.head = comparison.right;
    model.comparison = {
      ...comparison,
      // What View on branch opens: the pull request's head, under its ref, when the diff
      // shows that head. A diff of another commit has no branch it is on. A checkout can
      // open only the head it serves, and then under no ref of its own.
      branch:
        (canOpenHead || page.sourceRoutes === true) && head !== "" && comparison.right === head
          ? { ref: page.checkoutPin === true && page.sourceRoutes !== true ? null : headRef }
          : null,
    };
  }
  model.comparisonComing =
    model.comparison === null &&
    record.unavailable?.comparison === "no_store" &&
    (envelope.preparing_comparison === true || (diffTab(page.tab) && model.changesPending));
  return model;
}

/**
 * Project a pull request page's model into a Cloud Status subsystem snapshot for
 * `mb.objects.registerHealthProvider("github-pull", ...)`. Pure.
 *
 * @param {PullModel | null} model
 * @param {PullEnvelope | null} [envelope]
 * @param {boolean} [online]
 */
export function describePullHealth(model, envelope = null, online = true) {
  if (model === null || model.status === "loading") {
    return Object.freeze({
      id: "github-pull",
      level: /** @type {"online" | "degraded" | "offline"} */ ("online"),
      summary: "",
      last_ok_at: envelope?.fetched_at ?? null,
      refreshing: false,
      reset_at: null,
      dependsOnRemote: true,
    });
  }
  if (model.status === "absent" && model.message === ABSENCE.not_github) {
    return Object.freeze({
      id: "github-pull",
      level: /** @type {"online" | "degraded" | "offline"} */ ("online"),
      summary: "",
      last_ok_at: null,
      refreshing: false,
      reset_at: null,
      dependsOnRemote: false,
    });
  }
  const lastOkAt = envelope?.fetched_at ?? envelope?.record?.fetched_at ?? null;
  const resetAt = envelope?.last_refresh?.reset_at ?? null;
  if (!online) {
    return Object.freeze({
      id: "github-pull",
      level: /** @type {"online" | "degraded" | "offline"} */ ("offline"),
      summary: model.failure ?? "Offline.",
      last_ok_at: lastOkAt,
      refreshing: false,
      reset_at: resetAt,
      dependsOnRemote: true,
    });
  }
  if (model.failure !== null) {
    const level =
      model.failureOutcome === "network_error" || model.failureOutcome === "timeout"
        ? "offline"
        : "degraded";
    return Object.freeze({
      id: "github-pull",
      level: /** @type {"online" | "degraded" | "offline"} */ (level),
      summary: model.failure,
      last_ok_at: lastOkAt,
      refreshing: model.refreshing,
      reset_at: resetAt,
      dependsOnRemote: true,
    });
  }
  if (model.message !== null && (model.status === "unavailable" || model.retryRead === true)) {
    return Object.freeze({
      id: "github-pull",
      level: /** @type {"online" | "degraded" | "offline"} */ ("degraded"),
      summary: model.message,
      last_ok_at: lastOkAt,
      refreshing: model.refreshing,
      reset_at: null,
      dependsOnRemote: true,
    });
  }
  return Object.freeze({
    id: "github-pull",
    level: /** @type {"online" | "degraded" | "offline"} */ ("online"),
    summary: "",
    last_ok_at: lastOkAt,
    refreshing: model.refreshing,
    reset_at: null,
    dependsOnRemote: true,
  });
}

/**
 * The comparison an envelope's record names, with the routes that answer it, or null. The
 * page reads it for its Diff summary and Changes, and the Pulls tab to warm it ahead of a
 * click (comparison-prefetch.js, `createComparisonWarmer`). Pure.
 *
 * @param {unknown} envelope
 * @returns {{left: string, right: string, route?: string, image_route?: string, rendered_route?: string, size_route?: string} | null}
 */
export function pullComparison(envelope) {
  const shaped = /** @type {Record<string, any> | null} */ (
    envelope !== null && typeof envelope === "object" ? envelope : null
  );
  const comparison = shaped?.record?.comparison;
  if (!comparison || typeof comparison.base !== "string" || typeof comparison.head !== "string") {
    return null;
  }
  return {
    left: comparison.base,
    right: comparison.head,
    ...(typeof shaped?.comparison_route === "string" ? { route: shaped.comparison_route } : {}),
    // Where rendered Markdown in Changes loads the head's images from.
    ...(typeof shaped?.image_route === "string" ? { image_route: shaped.image_route } : {}),
    // Where Changes asks for one Markdown file's rendered redline.
    ...(typeof shaped?.rendered_route === "string"
      ? { rendered_route: shaped.rendered_route }
      : {}),
    // Where the header's size line asks what the comparison pushes (pull_size.py).
    ...(typeof shaped?.size_route === "string" ? { size_route: shaped.size_route } : {}),
  };
}

/**
 * Whether *response* is the pin guard's refusal of a page whose pin moved. The guard
 * answers it by reloading the page onto the commit now served, so the page says nothing
 * of its own meanwhile: a page Back restores polls before the guard's check, and its
 * "unavailable" would be on screen only until the reload.
 *
 * @param {{status: number, body: unknown}} response
 */
function pinChanged(response) {
  const body = /** @type {Record<string, unknown> | null} */ (
    response.body !== null && typeof response.body === "object" ? response.body : null
  );
  return response.status === 409 && body?.code === "pin_changed";
}

/** @param {unknown} value @param {Record<string, unknown>} envelope */
function isCorePreview(value, envelope) {
  if (value === null || typeof value !== "object") {
    return false;
  }
  const preview = /** @type {Record<string, any>} */ (value);
  return (
    preview.source === envelope.source &&
    preview.number === envelope.number &&
    typeof preview.reader === "string" &&
    preview.reader.startsWith("gh:") &&
    typeof preview.observed_at === "string" &&
    typeof preview.revision === "string" &&
    /^[a-f0-9]{64}$/.test(preview.revision) &&
    preview.pull !== null &&
    typeof preview.pull === "object" &&
    preview.pull.number === envelope.number &&
    (preview.comparison_state === "pending" ||
      preview.comparison_state === "no_store" ||
      preview.comparison_state === "not_started")
  );
}

/**
 * @param {unknown} value
 * @returns {value is PullEnvelope}
 */
export function isEnvelope(value) {
  if (value === null || typeof value !== "object") {
    return false;
  }
  const envelope = /** @type {Record<string, unknown>} */ (value);
  return (
    typeof envelope.state === "string" &&
    typeof envelope.refreshing === "boolean" &&
    Number.isInteger(envelope.number) &&
    Number(envelope.number) > 0 &&
    (envelope.record === null || typeof envelope.record === "object") &&
    (envelope.core_preview === null || isCorePreview(envelope.core_preview, envelope)) &&
    (envelope.record === null
      ? envelope.record_revision === null
      : typeof envelope.record_revision === "string" &&
        /^[a-f0-9]{64}$/.test(envelope.record_revision))
  );
}

// ── Texts the server would not render ─────────────────────────

/**
 * What a text's notice says when the Markdown route will not render it, or null when
 * its answer says nothing a reader needs: a record the page no longer shows, say, whose
 * text stays plain until the newer record's is asked for. The server renders a text in
 * its Markdown child under a deadline (`pull_markdown.render_part`), and refuses one that
 * runs past it, whose renderer stops, whose renderer cannot start, or that arrives while
 * the renderer has as many other texts as it takes; KPress can also fail on a text. Each
 * shows the text as written, with this line saying so, and a reload only where the next
 * attempt can differ: a renderer that could not start or was busy. The code and the
 * deadline stay in the route's answer.
 *
 * @param {number} status
 * @param {Record<string, any> | null} body
 * @returns {string | null}
 */
export function refusedTextNote(status, body) {
  if (status === 200 || body === null || typeof body.code !== "string") {
    return null;
  }
  return textRefusalNote(body.code);
}

/**
 * What a text's notice says for the refusal *code* the Markdown route answers, or null for
 * a code with nothing a reader needs (`refusedTextNote`). Guided Review says the same under
 * a note whose render was refused (`note_refusal` in guided_review.py).
 *
 * @param {string} code
 * @returns {string | null}
 */
export function textRefusalNote(code) {
  switch (code) {
    case "render_deadline":
      return "This text took too long to render, so it is shown as written.";
    case "renderer_exited":
    case "render_failed":
      return "This text could not be rendered, so it is shown as written.";
    case "renderer_unavailable":
    case "renderer_busy":
      return "This text could not be rendered, so it is shown as written. Reload the page to try again.";
    default:
      return null;
  }
}

// ── Rendered texts, across pages ──────────────────────────────

/**
 * Rendered Markdown by what it renders. The server renders a text from the pull request's
 * number, the part, and the text alone (`pull_markdown.render_part`), so an entry serves any
 * record or core preview of that source with the same text, and never another text: the
 * entry holds the text it was rendered from, and a lookup compares it. Two pools, for
 * descriptions and for every other part, each with its own bounds.
 *
 * @typedef {{entries: Map<string, {text: string, html: string, size: number}>, chars: number,
 *   maxEntries: number, maxChars: number}} RenderedPool
 */
// KPress's stylesheets for texts have loaded, or failed to, on some page of this document:
// they are the same for every text, so a later page inserts a kept render at once.
let kpressStylesSettled = false;
// What `metabrowser.loadRepositoryLinks()` answered on some page of this document, the
// resolver of what a text's links open (static/repository-links.js) or null, and undefined
// until it has: a later page inserts a kept render at once, its links read with this answer,
// and reads them again if its own ask answers otherwise. A text inserted before any answer
// would keep its links as github.com links.
/** @type {MetabrowserRepositoryLinksRuntime | null | undefined} */
let repositoryLinksAnswer;

const renderedCache = sharedRenderedTextCache;

/**
 * Keep a text's render for later pages, dropping the oldest past the bounds.
 * Backed by `createRenderedTextCache` in `./conversation-view.js`.
 *
 * @param {string | null} source
 * @param {number} number
 * @param {string} part
 * @param {string} text
 * @param {Record<string, any>} rendered
 */
export function rememberRendered(source, number, part, text, rendered) {
  renderedCache.remember(source, "pull", number, part, text, rendered);
}

/**
 * The render kept for exactly this text, or null.
 *
 * @param {string | null} source
 * @param {number} number
 * @param {string} part
 * @param {string} text
 * @returns {Record<string, any> | null}
 */
export function renderedText(source, number, part, text) {
  return renderedCache.lookup(source, "pull", number, part, text);
}

/**
 * The text a part names in *record*, as the server's `part_text` reads it, or null. A
 * comment's or review's part is named as `timeline` names it.
 *
 * @param {Record<string, any> | null} record
 * @param {string} part
 * @returns {string | null}
 */
export function partText(record, part) {
  if (record === null) {
    return null;
  }
  if (part === "body") {
    return text(record.pull?.body);
  }
  const [kind, ident] = part.split("/");
  const items =
    kind === "issue_comment"
      ? record.issue_comments
      : kind === "review"
        ? record.reviews
        : kind === "review_comment"
          ? record.review_comments
          : null;
  const item = list(items).find(
    (entry) =>
      (kind === "review_comment"
        ? String(entry.id)
        : text(entry.timeline_id) || String(entry.id)) === ident,
  );
  return item === undefined ? null : text(item.body);
}

/**
 * What a page's texts are read from: the record, or with no record the core preview, whose
 * description is the one text it has. Null with neither.
 *
 * @param {PullEnvelope | null} envelope
 * @returns {Record<string, any> | null}
 */
export function textSource(envelope) {
  if (envelope === null) {
    return null;
  }
  if (envelope.record !== null) {
    return envelope.record;
  }
  return envelope.core_preview === null ? null : { pull: envelope.core_preview.pull };
}

/**
 * The revision a page's texts are asked under: the record's, or with no record the core
 * preview's, so a preview's description renders while its record is fetched (mb-d59o).
 *
 * @param {PullEnvelope | null} envelope
 * @returns {string | null}
 */
export function textRevision(envelope) {
  if (envelope === null) {
    return null;
  }
  if (envelope.record !== null) {
    return envelope.record_revision;
  }
  return envelope.core_preview?.revision ?? null;
}

/** How much the kept renders hold, for tests of the bounds. */
export function renderedTextsHeld() {
  return renderedCache.stats();
}

/**
 * @typedef {{status: number, etag: string | null, body: unknown, verified?: string | null}} PullResponse
 * @typedef {{
 *   errors: Pick<MetabrowserPublicSdk["errors"], "withRequestDeadline" | "waitForSignal">,
 *   savedData?: Pick<MetabrowserSavedGitHubData, "reset" | "subscribe">,
 *   request(method: "GET" | "POST", route: string, options: {etag?: string | null, body?: unknown, signal?: AbortSignal}): Promise<PullResponse>,
 *   schedule(callback: () => void, delayMs: number, kind?: "ask"): unknown,
 *   cancel(handle: unknown): void,
 *   now(): number,
 *   isVisible(): boolean,
 *   isOnline?(): boolean,
 *   ownsChanges?(): boolean,
 *   ownsConversation?(): boolean,
 *   scheduleComparison?(callback: () => void): () => void,
 *   render(model: PullModel, identity: import("./pull-stacks.js").StackIdentity | null, envelope?: PullEnvelope | null): void,
 *   onRawPayloadBytes?: (bytes: number) => void,
 *   renderMarkdown(part: string, rendered: Record<string, any>, text: string): void,
 *   textUnavailable?(part: string, text: string, note?: string | null): void,
 *   listed?(source: string | null, number: number): {state: import("./pull-state.js").PullState, updatedAt: string} | null,
 *   listedComments?(number: number): number | null,
 *   noteRecord?(source: string, pull: Record<string, any>): void,
 *   heardStatus?(source: string, number: number, observedAt: string): void,
 *   refreshDetailChanged?(): void,
 *   timelineStateChanged?(): void,
 *   switchPin(selection: {oid: string, under: string, view?: string}, wanted: () => boolean): Promise<{kind: "switched", href: string | null} | {kind: "busy"} | {kind: "abandoned"} | {kind: "refused", message: string}>,
 *   navigate(href: string): void,
 * }} PullDependencies
 */

/**
 * The polling, refresh, tab, and Markdown state machine for one page.
 *
 * @param {PullDependencies} deps
 * @param {{
 *   number: number,
 *   tab: string,
 *   reader?: {
 *     fetchAfterMs: number,
 *     initial: {etag: string | null, body: unknown, verified?: string | null, at?: number} | null,
 *     pending?: Promise<{etag: string | null, body: unknown, verified?: string | null, at?: number} | null> | null,
 *     abandon?: () => void,
 *     walking?: () => boolean,
 *   } | null,
 *   checkoutHead?: string | null,
 *   checkoutPin?: boolean,
 *   sourceRoutes?: boolean,
 * }} options
 */
export function createPullController(deps, options) {
  const pullRoute = `${PULL_ROUTE}?number=${options.number}`;
  const owner = new AbortController();
  const requests = createOperationalRequests(deps.errors);
  /** @param {string} route @param {Record<string, unknown>} body */
  function acknowledge(route, body) {
    const reply = deps.errors.withRequestDeadline(
      (signal) => deps.request("POST", route, { body, signal }),
      { timeoutMs: RECORD_RESPONSE_TIMEOUT_MS },
    );
    return deps.errors.waitForSignal(reply, owner.signal);
  }
  /** @type {PullEnvelope | null} */
  let envelope = null;
  /** @type {string | null} */
  let etag = null;
  // What the address asks for: a tab, or "" for the front page, which `shownTab` resolves.
  let routeTab = TABS.includes(options.tab) ? options.tab : "";
  /**
   * The tab on screen: the route's, with the front page resolved against the description the
   * page shows, the record's or before it the core preview's (`textSource`), as the page
   * resolves its address against the model's (`addressShows`), so the two never disagree.
   */
  const shownTab = () => shownTabFor(routeTab, partText(textSource(envelope), "body"));
  /** @type {unknown} */
  let timer = null;
  /** When `timer` fires, by `deps.now()`. */
  let timerDue = 0;
  let polling = false;
  // A render from a revision newer than the page's answered while a read was on its way
  // (`pollNow`): the page reads again as soon as that read answers.
  let readAgain = false;
  let hasPolled = false;
  let failedRead = 0;
  let consecutiveReadErrors = 0;
  let inFlightRefreshes = 0;
  let disposed = false;
  let paused = false;
  let dirty = false;

  /** @returns {MetabrowserRefreshTooltipTiming | null} */
  function refreshDetail() {
    if (disposed || envelope === null) {
      return null;
    }
    const { record, core_preview: preview, refresh_timing: timing } = envelope;
    if (
      record !== null &&
      typeof timing?.finished_at === "string" &&
      Number.isFinite(Date.parse(timing.finished_at))
    ) {
      return timing;
    }
    // Verification leaves the timestamp of the actual record or description fetch intact.
    const at = record === null ? preview?.observed_at : (record.fetched_at ?? envelope.fetched_at);
    if (typeof at !== "string" || !Number.isFinite(Date.parse(at))) {
      return null;
    }
    const reader = record?.reader ?? preview?.reader;
    return {
      finished_at: at,
      label: record === null ? "Description fetched" : "Last fetched",
      ...(typeof reader === "string" && reader.startsWith("gh:") ? { provider: "github_cli" } : {}),
    };
  }
  // When this page last sent an automatic ask of its own, by `deps.now()`. While it shows a
  // record it asks every `probe_every_s`, current or stale: the server probes the record, a
  // free conditional read, or reads it in full when that is due, and holds each number to
  // its own attempt windows, so a stale page whose refresh cannot run is not refreshed on
  // every ask. Without `probe_every_s` it asks only for a stale record, once a window.
  /** @type {number | null} */
  let autoAskedAt = null;
  /** When that ask was answered, or failed, by `deps.now()`. @type {number | null} */
  let autoAnsweredAt = null;
  // When the page last sent an automatic ask for a stale record. A stale record asks once
  // a window from this, not from the last probe ask: a probed record goes stale when its
  // full read comes due, a few seconds before the next probe ask would start that read,
  // and waiting a window from that probe ask showed it stale for most of a minute.
  /** @type {number | null} */
  let staleAskedAt = null;
  /** That ask: none, scheduled (waiting in `askTimer`), or sent and not yet answered. */
  /** @type {"none" | "scheduled" | "sent"} */
  let autoAsk = "none";
  // Whether that ask was for a stale record, which the header shows as refreshing, or a
  // probe of a current one, which changes nothing the page shows unless it finds a change.
  let autoAskStale = false;
  // Once the repository's list of pull requests has vouched for this record, the page keeps
  // that list scanned while it is visible, so the record stays current without being read
  // again: when the check lapses it asks for the next scan, once a window, before it reads.
  // While probes vouch for the record the envelope's check is theirs and never lapses, so
  // a probing page asks for no scan (`catalogScanDue`).
  let catalogBacked = false;
  /** When the page last asked for the catalog's scan, by `deps.now()`. @type {number | null} */
  let catalogAskedAt = null;
  // The last answer said the catalog vouched while its next scan ran: the page reads again
  // in a fast poll, so a change that scan publishes is refreshed then, not a slow poll later.
  let catalogScanning = false;
  // A label the page shows without its color, which the envelope has no entry for, asks
  // for the repository's label set once a page (`mb-varu`); the server reads it only when
  // it is absent or due. Once the set's job started or was joined, the page reads again in
  // a fast poll, which says from then on whether the job still runs (`labels_pending`).
  let labelsAsked = false;
  let labelsComing = false;
  /** The ask that waits for `REFRESH_ASK_MS`. @type {unknown} */
  let askTimer = null;
  /** @type {string | null} */
  let error = null;
  // Whether `error` is a comparison's refusal, which Changes says beside its Retry, so the
  // header leaves it out. Told apart by the ask that met it, not by its words: a refused
  // Refresh says the same words, and the header must say those (C3 of review C on #506).
  let errorFromComparison = false;
  // Whether `error` is a reader's refresh that was refused or failed, which the status row
  // offers Retry for. A record read has its own retry and never starts a refresh.
  let errorFromRefresh = false;
  /** @type {string | null} */
  let painted = null;
  /** The reader's selection in the Pulls tab that opened this page, if one did. */
  const reader = options.reader ?? null;
  let readerAsked = false;
  let selectedFetchRequested = false;
  /** Asked for by a reader's selection, and the ask is on its way. */
  let fetching = false;
  let refreshPending = false;
  let resetting = false;
  // A refresh the reader asked for started, and no answer has said it ended: it is said
  // while it runs whatever it brings (`describePull`).
  let readerRefresh = false;
  // A refused automatic comparison stays a retry, even when later GETs clear the error.
  let comparisonAttempted = false;
  /** @type {string | null} */
  let idleAttemptedRevision = null;
  /** @type {(() => void) | null} */
  let cancelComparison = null;
  /** Why the last comparison request was refused, until the page asks again. @type {string | null} */
  let comparisonRefusal = null;
  // A Pulls-tab walk showed Changes and will move the address there once it stops.
  let walkSettling = false;
  // Only this page's acknowledged selected refresh can opt in to a settlement read.
  let waitForFull = false;
  /**
   * Markdown by part, for `markdownFor`, with the text it renders. `markdownFor` is the
   * revision the page's texts are asked under: the record's, or with no record the core
   * preview's, whose description the route renders from the core (`textRevision`).
   *
   * @type {Map<string, {rendered: Record<string, any>, text: string}>}
   */
  const markdown = new Map();
  /** @type {string | null} */
  let markdownFor = null;
  /** @type {string[]} */
  const queue = [];
  /**
   * The parts asked for, with the text and the revision each was asked for: an answer
   * rendered from another revision is not the render of that text. A part `joined` sent
   * nothing of its own: the same text was already on its way under an earlier revision, and
   * that render serves it, or the part is asked again if it fails.
   *
   * @type {Map<string, {text: string | null, revision: string | null, joined?: boolean}>}
   */
  const asked = new Map();
  /**
   * How many requests for each part's text are on their way: queued, sent and not answered,
   * or answered from a revision the page has not read yet (`ahead`). The glue shows such a
   * text as a placeholder, never as its source (`pending`), until every one has settled.
   *
   * @type {Map<string, Map<string, number>>}
   */
  const coming = new Map();
  /**
   * Renders answered from a revision newer than the page's, by part: a record that landed
   * between the page's read and the route's. Each serves its part once the page reads that
   * revision, and keeps the text it was asked for pending until then.
   *
   * @type {Map<string, {revision: string, rendered: Record<string, any>, text: string}>}
   */
  const ahead = new Map();
  let inFlight = 0;

  /**
   * @param {string} part
   * @param {string} text
   * @param {number} step 1 for a request on its way, -1 for one settled.
   */
  function counted(part, text, step) {
    const texts = coming.get(part) ?? new Map();
    const count = (texts.get(text) ?? 0) + step;
    if (count > 0) {
      texts.set(text, count);
      coming.set(part, texts);
    } else {
      texts.delete(text);
      if (texts.size === 0) {
        coming.delete(part);
      }
    }
  }

  function promotablePrefetch() {
    return shownTab() === "" && envelope?.promotable_prefetch === true;
  }

  /** A direct link's cold miss or queued prefetch, which it asks for once visible. */
  function coldMiss() {
    return (
      reader === null &&
      error === null &&
      envelope?.last_refresh === null &&
      (promotablePrefetch() ||
        (envelope.state === "absent" && envelope.reason === "not_cached" && !envelope.refreshing))
    );
  }

  function directColdMiss() {
    return deps.isVisible() && coldMiss();
  }

  /** The selected fetch `fetchForReader` has still to ask for, once the page can. */
  function fetchQueued() {
    if (!online() || selectedFetchRequested || envelope === null) {
      return false;
    }
    if (promotablePrefetch()) {
      return deps.isVisible() && (reader !== null || coldMiss());
    }
    return (
      !readerAsked &&
      (reader === null
        ? coldMiss()
        : envelope.state === "absent" && envelope.reason !== "not_github" && !envelope.refreshing)
    );
  }

  /** Whether the address names Changes, which the automatic comparison waits for. */
  function ownsChanges() {
    return deps.ownsChanges?.() !== false;
  }

  /** Whether the browser reports a network; offline, nothing is asked by itself. */
  function online() {
    return deps.isOnline?.() !== false;
  }

  /**
   * How long until the page's next automatic ask, or null when none is due without another
   * read: visible, online, nothing on its way or running, and not held (`asksHeldUntil`). A
   * stale record is asked for, and so is a current one while the envelope names
   * `probe_every_s`; a later ask for a current record waits that long after the last, and
   * one for a stale record as `nextAskAt` says.
   *
   * @returns {number | null}
   */
  function automaticAskWait() {
    const probeIntervalMs =
      typeof envelope?.probe_every_s === "number" ? envelope.probe_every_s * 1000 : null;
    if (
      disposed ||
      paused ||
      !deps.isVisible() ||
      !online() ||
      envelope === null ||
      !(envelope.state === "stale" || (envelope.state === "current" && probeIntervalMs !== null)) ||
      envelope.refreshing ||
      fetching ||
      autoAsk !== "none" ||
      askTimer !== null ||
      asksHeldUntil(envelope, autoAskedAt) > deps.now() ||
      (envelope.record?.unavailable?.comparison === "no_store" &&
        (diffTab(shownTab()) ||
          (shownTab() === "" &&
            deps.ownsConversation?.() === true &&
            hasFreshComparisonMetadata())))
    ) {
      return null;
    }
    if (autoAskedAt === null) {
      return 0;
    }
    if (envelope.state === "current" && probeIntervalMs !== null) {
      return Math.max(
        0,
        autoAskedAt + probeIntervalMs - deps.now(),
        (autoAnsweredAt ?? autoAskedAt) + PROBE_ASK_GAP_MS - deps.now(),
      );
    }
    // A stale record asks again once a window has passed since the last ask for a stale
    // record (`staleAskedAt`), on the poll that finds it so: the server answers a probe ask
    // that finds a change, or a record past its full-read interval, with a refresh at once,
    // so a record still stale after such an ask is one whose refresh failed or was not due.
    return nextAskAt(envelope, staleAskedAt) <= deps.now() ? 0 : null;
  }

  /**
   * Schedule the page's next automatic ask (`automaticAskWait`). The first ask of a page
   * waits for the reader to stay on it, as long as the Pulls tab's opening said (none for a
   * click) or `REFRESH_ASK_MS` for an address, which holding Back walks through; a later one,
   * on a page left open, asks when its interval has passed, and each answer schedules the
   * next. Any of them waits while a key that opened the page is held.
   */
  function askIfStale() {
    if (autoAsk === "scheduled" && !autoAskStale && envelope?.state === "stale") {
      // A probe ask was waiting for a current record that has since gone stale: the stale
      // record asks when its own wait says, which is at once on a page left open.
      cancelAsk();
    }
    const waitMs = automaticAskWait();
    if (waitMs === null) {
      return;
    }
    const delayMs =
      autoAskedAt !== null ? waitMs : Math.max(waitMs, reader?.fetchAfterMs ?? REFRESH_ASK_MS);
    autoAsk = "scheduled";
    const forStale = envelope?.state === "stale";
    autoAskStale = forStale;
    askAfter(async () => {
      autoAsk = "none";
      if (!online()) {
        render();
        return;
      }
      if (!forStale) {
        // A probe ask recurs, and what it waited for may have changed meanwhile: a refresh
        // started, the page fetched, or a limit took hold. Then it asks again when that is
        // due, not now. An ask for a stale record is sent as it was scheduled.
        const stillWaitMs = automaticAskWait();
        if (stillWaitMs === null || stillWaitMs > 0) {
          askIfStale();
          return;
        }
      }
      autoAsk = "sent";
      autoAskStale = envelope?.state === "stale";
      autoAskedAt = deps.now();
      if (autoAskStale) {
        staleAskedAt = autoAskedAt;
      }
      try {
        // The ask names the record the page shows, so an answer about that record comes
        // without it (`withHeldRecord`).
        const held = envelope?.record != null ? envelope.record_revision : null;
        await askForRefresh(
          { number: options.number, ...(held === null ? {} : { held }) },
          { automatic: true },
        );
      } finally {
        autoAsk = "none";
        autoAnsweredAt = deps.now();
      }
      if (!disposed) {
        render();
        askIfStale();
      }
    }, delayMs);
  }

  /**
   * Whether the page asks for the catalog's next scan before it reads: the catalog vouched
   * for this record before, its check is a window old, and none was asked within a window.
   * The server starts it only once a window, and a record it is scanning for stays current.
   * The check is the envelope's newest, the catalog's or a probe's: while probes vouch for
   * the record no scan is needed for it, and once they stop, the catalog's own older check
   * is the one the envelope carries, and the next poll asks for a scan.
   */
  function catalogScanDue() {
    if (
      disposed ||
      paused ||
      !catalogBacked ||
      envelope === null ||
      !deps.isVisible() ||
      !online()
    ) {
      return false;
    }
    const windowMs = envelope.fresh_for_s * 1000;
    const checked = Date.parse(envelope.verified_at ?? "");
    return (
      Number.isFinite(checked) &&
      deps.now() - checked >= windowMs &&
      (catalogAskedAt === null || deps.now() - catalogAskedAt >= windowMs)
    );
  }

  /**
   * Take the verdict a 304 carried in its header, `<verified_by> <verified_at>`: the
   * catalog's scans move it once a window and nothing else the page shows.
   *
   * @param {string | null | undefined} value
   */
  function adoptVerified(value) {
    const found = /^(catalog|fetch|probe) (\S+)(?: scanning)?$/u.exec(value ?? "");
    if (envelope === null || envelope.record === null || found === null) {
      return;
    }
    const by = /** @type {"catalog" | "fetch" | "probe"} */ (found[1]);
    envelope = { ...envelope, verified_by: by, verified_at: found[2] };
    catalogBacked = catalogBacked || by === "catalog";
  }

  /** What `describePull` and `comparisonQueued` read of this page. */
  function pageState() {
    return {
      number: options.number,
      tab: shownTab(),
      nowMs: deps.now(),
      error,
      errorFromComparison,
      errorFromRefresh,
      fetching: fetching || refreshPending,
      fetchQueued: fetchQueued(),
      refreshPending,
      resetting,
      readerRefresh,
      refreshDue: autoAsk !== "none" && autoAskStale,
      online: online(),
      ownsChanges: walkSettling || ownsChanges(),
      comparisonAttempted,
      comparisonRefusal,
      waitForReader: reader !== null && !readerAsked && envelope?.reason !== "not_github",
      checkoutHead: options.checkoutHead ?? null,
      checkoutPin: options.checkoutPin === true,
      sourceRoutes: options.sourceRoutes === true,
      listed: deps.listed?.(envelope?.source ?? null, options.number) ?? null,
      listedComments: deps.listedComments?.(options.number) ?? null,
    };
  }

  function model() {
    const next = describePull(envelope, pageState());
    if (failedRead) {
      next.canRefresh = !polling && online();
      next.retryRead = true;
      next.revalidating = polling;
    }
    if (inFlightRefreshes > 0) {
      // A click waits for no refresh, so no button is shown until this one answers.
      next.canRetryComparison = false;
      next.canFetchComparison = false;
    }
    if (refreshPending) {
      // The selected refresh has not acknowledged a core yet. Its POST being in flight
      // must not turn the still-absent envelope into a ready replacement surface.
      if (!next.pull) {
        next.contentReady = false;
      }
      next.canRefresh = false;
      next.canRetryComparison = false;
      next.canFetchComparison = false;
    }
    if (resetting) {
      next.canRefresh = false;
      next.canRetryComparison = false;
      next.canFetchComparison = false;
      next.resetting = true;
    }
    return next;
  }

  function render() {
    // The record's state, noted back over a list's older word, so another member's stack
    // menu draws what this record holds rather than what the list said before it changed.
    const recorded = envelope?.record?.pull;
    if (recorded && typeof envelope?.source === "string") {
      deps.noteRecord?.(envelope.source, recorded);
    }
    // The status this page read of its own pull request, for every row in the document that
    // draws its readiness (row-readiness.js, `heard`): one newer than the document's answer
    // has it read again, so a Pulls row says what this header says without waiting for a scan.
    const observed = envelope?.status?.observed_at;
    if (typeof envelope?.source === "string" && typeof observed === "string") {
      deps.heardStatus?.(envelope.source, options.number, observed);
    }
    const next = model();
    const owner = envelope?.record ?? envelope?.core_preview;
    const identity = owner
      ? {
          source: typeof owner.source === "string" ? owner.source : null,
          reader: typeof owner.reader === "string" ? owner.reader : null,
        }
      : null;
    const key = JSON.stringify([next, identity]);
    if (key !== painted) {
      painted = key;
      deps.render(next, identity, envelope);
    }
  }

  function cancelIdleComparison() {
    cancelComparison?.();
    cancelComparison = null;
  }

  function clearTimer() {
    if (timer !== null) {
      deps.cancel(timer);
      timer = null;
    }
  }

  /**
   * Whether an ask for a stale record is waiting, so a refresh may follow. A waiting probe
   * ask, for a current record, is not one: it waits on every visible current page, and
   * the probe it asks for is answered without a refresh unless GitHub changed.
   */
  function refreshAskWaiting() {
    return askTimer !== null && autoAskStale;
  }

  function cancelAsk() {
    if (askTimer !== null) {
      deps.cancel(askTimer);
      askTimer = null;
      if (autoAsk === "scheduled") {
        // Not sent, so not asked: the page asks again when it is due, or is shown again.
        autoAsk = "none";
      }
    }
  }

  /**
   * Ask after *delayMs*, and not while a key that opened this page is still held: the walk
   * has left it, and where it stops opens a page of its own, or this one again.
   *
   * @param {() => void} ask
   * @param {number} delayMs
   */
  function askAfter(ask, delayMs) {
    askTimer = deps.schedule(
      () => {
        if (!disposed && reader?.walking?.() === true) {
          askAfter(ask, delayMs);
          return;
        }
        askTimer = null;
        ask();
      },
      delayMs,
      "ask",
    );
  }

  /** @param {number} [fastDelay] @param {number | null} [maxDelay] */
  function scheduleNext(fastDelay = FAST_POLL_MS, maxDelay = null) {
    clearTimer();
    if (disposed || paused || !deps.isVisible()) {
      return;
    }
    const baseDelay = pollsFast() ? fastDelay : SLOW_POLL_MS;
    const delay =
      consecutiveReadErrors > 0
        ? Math.max(baseDelay, Math.min(SLOW_POLL_MS, FAST_POLL_MS * 2 ** consecutiveReadErrors))
        : baseDelay;
    const lifts = untilHoldLifts();
    let next = lifts === null ? delay : Math.min(delay, lifts);
    if (maxDelay !== null) {
      next = Math.min(next, Math.max(0, maxDelay));
    }
    timerDue = deps.now() + next;
    timer = deps.schedule(() => {
      timer = null;
      void poll();
    }, next);
  }

  /**
   * Milliseconds remaining in the current envelope's freshness window, or <= 0 when the
   * controller must poll immediately on resume (`A3`).
   */
  function freshnessRemainingMs() {
    if (
      envelope === null ||
      envelope.state !== "current" ||
      envelope.refreshing ||
      refreshPending ||
      consecutiveReadErrors > 0 ||
      failedRead > 0
    ) {
      return 0;
    }
    const stamp =
      typeof envelope.verified_at === "string" && envelope.verified_at.length > 0
        ? envelope.verified_at
        : envelope.fetched_at;
    if (typeof stamp !== "string" || stamp.length === 0) {
      return 0;
    }
    const parsed = Date.parse(stamp);
    if (!Number.isFinite(parsed)) {
      return 0;
    }
    const freshMs =
      typeof envelope.fresh_for_s === "number" && Number.isFinite(envelope.fresh_for_s)
        ? envelope.fresh_for_s * 1000
        : 0;
    return parsed + freshMs - deps.now();
  }

  function pollsFast() {
    // Optional comparison work says nothing to Conversation, so it is polled slowly there.
    const quiet = envelope?.preparing_comparison === true && !diffTab(shownTab());
    return (
      envelope === null ||
      (envelope.refreshing && !quiet) ||
      envelope.state === "pending" ||
      // The repository's labels are being read, so a chip still drawn without its color
      // takes it at once (`mb-varu`).
      envelope.labels_pending === true ||
      labelsComing ||
      catalogScanning
    );
  }

  /**
   * How long until a rate limit stops holding this page's automatic comparison or its stale
   * record's refresh, or null when none holds either. The page reads again then, so it asks
   * without waiting for a slow poll and does not keep a hold or a Retry painted past it.
   */
  function untilHoldLifts() {
    const last = envelope?.last_refresh;
    const resetMs = last?.outcome === "rate_limited" ? Date.parse(last.reset_at ?? "") : Number.NaN;
    const nowMs = deps.now();
    /** @type {number[]} */
    const waits = [];
    if (
      resetMs > nowMs &&
      comparisonQueued(envelope, { ...pageState(), ownsChanges: ownsChanges(), nowMs: resetMs })
    ) {
      waits.push(resetMs - nowMs);
    }
    // The stale record's refresh is asked for when its hold lifts, the time the page names.
    const recordLifts = rateLimitLifts(envelope);
    if (envelope?.state === "stale" && recordLifts > nowMs) {
      waits.push(recordLifts - nowMs);
    }
    return waits.length === 0 ? null : Math.min(...waits);
  }

  // Every request that answers an envelope is numbered when it is sent. A slow poll sent
  // before a refresh started must not replace the refresh's answer when it lands after
  // it, so an answer older than the one the page shows is dropped.
  let sent = 0;
  let shownRequest = 0;

  /**
   * @param {PullEnvelope} next
   * @param {number} request The number of the request that answered it.
   * @returns {boolean} Whether the page now shows it.
   */
  function accept(next, request) {
    if (next.number !== options.number || request < shownRequest) {
      return false;
    }
    shownRequest = request;
    const previousTiming = JSON.stringify(refreshDetail());
    envelope = next;
    reportResponseBytes(deps.onRawPayloadBytes, next);
    if (JSON.stringify(refreshDetail()) !== previousTiming) {
      deps.refreshDetailChanged?.();
    }
    catalogBacked = catalogBacked || next.verified_by === "catalog";
    if (next.record !== null || !next.refreshing) {
      waitForFull = false;
    }
    if (!next.refreshing) {
      readerRefresh = false;
    }
    const revision = textRevision(next);
    if (revision !== markdownFor) {
      cancelIdleComparison();
      // Another record or preview: its texts may differ, so nothing rendered from the last
      // one is shown again. The page asks again for the parts a reader sees. A render still
      // on its way is answered all the same, and serves the part if its text is unchanged;
      // the same text asked again joins it (`requestMarkdown`).
      markdownFor = revision;
      markdown.clear();
      for (const part of queue) {
        const text = asked.get(part)?.text;
        if (typeof text === "string") {
          counted(part, text, -1);
        }
      }
      asked.clear();
      queue.length = 0;
      // A render answered from this revision before the page read it is this revision's
      // render of its part's text; one from any other revision serves nothing now.
      const source = textSource(next);
      for (const [part, early] of ahead) {
        const text = partText(source, part);
        if (early.revision === revision && text !== null) {
          markdown.set(part, { rendered: early.rendered, text });
          rememberRendered(next.source ?? null, options.number, part, text, early.rendered);
        }
        counted(part, early.text, -1);
      }
      ahead.clear();
    }
    return true;
  }

  /**
   * The envelope a refresh answered, with the record the page holds put back where the
   * answer left it out. An ask that names `held`, the revision of the record the page
   * shows, is answered `record_held` in place of that record when the server's is the
   * same one, which is nearly every answer of a page left open (`refresh_answer_pull` in
   * pull_route.py records what the whole envelope cost each `probe_every_s`).
   *
   * The revision leaves out the record's `fetched_at`, which a read that found the same
   * content moves, so the record takes the answer's: the envelope's `fetched_at` is its
   * record's, and Refresh reports its age.
   *
   * Null when the page no longer holds that record as the server has it: another revision
   * since the ask, or a record whose comparison a server with no store drops (`no_store`),
   * which shares its revision with the one a store keeps. The page then reads the route.
   *
   * @param {unknown} pull
   * @returns {unknown} An envelope to check with `isEnvelope`, or null.
   */
  function withHeldRecord(pull) {
    if (pull === null || typeof pull !== "object" || !("record_held" in pull)) {
      return pull;
    }
    const { record_held: _held, ...rest } = /** @type {Record<string, unknown>} */ (pull);
    if (
      envelope === null ||
      envelope.record === null ||
      envelope.record_revision !== rest.record_revision ||
      "no_store" in envelope !== "no_store" in rest
    ) {
      return null;
    }
    return { ...rest, record: { ...envelope.record, fetched_at: rest.fetched_at } };
  }

  /**
   * Read the pull route. A hidden page does not poll; *first* is the page's own first
   * read, which a page opened in the background needs as much as a visible one.
   *
   * @param {boolean} [first]
   */
  async function poll(first = false) {
    // Until the explicit POST is acknowledged, a newer GET could still see the pre-job
    // record. Keep it from outranking the job's acknowledgement in latest-wins metadata.
    if (disposed || paused || polling || refreshPending || (!first && !deps.isVisible())) {
      return;
    }
    polling = true;
    if (failedRead) {
      render();
    }
    if (!first && catalogScanDue()) {
      // Asked first, so the read below already sees the scan running and the record current.
      // The list is read for this page's record, not shown on it: the attended lane.
      catalogAskedAt = deps.now();
      try {
        await acknowledge(CATALOG_REFRESH_ROUTE, { background: true, lane: "attended" });
      } catch {
        // The read below still answers; the next window asks again.
      }
      if (disposed) {
        polling = false;
        return;
      }
    }
    const request = ++sent;
    const coreRevision =
      !first && waitForFull && envelope?.refreshing && envelope.record === null
        ? envelope.core_preview?.revision
        : undefined;
    const route =
      coreRevision === undefined ? pullRoute : `${pullRoute}&wait_full_after=${coreRevision}`;
    const waitStarted = coreRevision === undefined ? null : deps.now();
    try {
      const response = await deps.errors.withRequestDeadline(
        (signal) => deps.request("GET", route, { etag, signal }),
        { owner: owner.signal, timeoutMs: RECORD_RESPONSE_TIMEOUT_MS },
      );
      if (disposed) {
        return;
      }
      take(response, request);
    } catch {
      if (!disposed && request >= shownRequest) {
        failedRead = request;
        consecutiveReadErrors += 1;
        catalogScanning = false;
        error = "The server did not answer.";
        errorFromComparison = false;
        errorFromRefresh = false;
      }
    } finally {
      polling = false;
      hasPolled = true;
    }
    if (disposed) {
      return;
    }
    const again = readAgain;
    readAgain = false;
    // A waiting read spent part (or all) of the interval already.
    afterRead(
      waitStarted === null
        ? FAST_POLL_MS
        : Math.max(0, FAST_POLL_MS - Math.max(0, deps.now() - waitStarted)),
    );
    if (again) {
      pollNow();
    }
  }

  /**
   * One answer of the pull route, as a poll takes it.
   *
   * @param {PullResponse} response
   * @param {number} request
   */
  function take(response, request) {
    if (request < shownRequest) {
      return;
    }
    catalogScanning = false;
    labelsComing = false;
    failedRead = 0;
    if (response.status === 200 && isEnvelope(response.body)) {
      if (accept(response.body, request)) {
        etag = response.etag;
        catalogScanning = / scanning$/u.test(response.verified ?? "");
      }
      consecutiveReadErrors = 0;
      error = null;
      errorFromComparison = false;
      errorFromRefresh = false;
    } else if (response.status === 304 || pinChanged(response)) {
      if (response.status === 304) {
        adoptVerified(response.verified);
        catalogScanning = / scanning$/u.test(response.verified ?? "");
      }
      consecutiveReadErrors = 0;
      error = null;
      errorFromComparison = false;
      errorFromRefresh = false;
    } else {
      failedRead = request;
      consecutiveReadErrors += 1;
      error = unavailableText("The pull request");
      errorFromComparison = false;
      errorFromRefresh = false;
    }
  }

  /** The page is waiting on the Pulls tab's read, which it would end if it went. */
  let joining = false;

  /**
   * The page's first read is the Pulls tab's, when the selection that opened it read the
   * record: one still on its way is joined, and one that answered within a fast poll is as
   * current as a read of the page's own would be, so a click reads the record once. Anything
   * else, a direct link or an answer read ahead long ago, is read again.
   *
   * @returns {Promise<void>}
   */
  async function firstRead() {
    const answered = reader?.initial ?? null;
    if (reader?.pending) {
      polling = true;
      joining = true;
      const request = ++sent;
      /** @type {{etag: string | null, body: unknown, verified?: string | null, at?: number} | null} */
      let joined = null;
      try {
        const pending = reader.pending;
        joined = await deps.errors.withRequestDeadline(() => pending, {
          owner: owner.signal,
          timeoutMs: RECORD_RESPONSE_TIMEOUT_MS,
        });
      } catch {
        if (!disposed) {
          reader.abandon?.();
        }
        joined = null;
      } finally {
        polling = false;
        joining = false;
      }
      if (disposed) {
        return;
      }
      if (joined === null || !isEnvelope(joined.body) || joined.body.number !== options.number) {
        return poll(true);
      }
      take(
        { status: 200, etag: joined.etag, body: joined.body, verified: joined.verified },
        request,
      );
      // An answer that landed longer than a fast poll before the page started is not its first
      // read: it is read again, with its tag, as an older adopted answer is.
      const joinedAge = deps.now() - Number(joined.at ?? deps.now());
      if (!(joinedAge < FAST_POLL_MS)) {
        return poll(true);
      }
      hasPolled = true;
      afterRead(FAST_POLL_MS - Math.max(0, joinedAge));
      return;
    }
    const age = answered === null ? Number.NaN : deps.now() - Number(answered.at);
    if (envelope !== null && shownRequest === 0 && age >= 0 && age < FAST_POLL_MS) {
      hasPolled = true;
      afterRead(FAST_POLL_MS - age);
      return;
    }
    return poll(true);
  }

  /**
   * What follows any read the page counts as its own: its next poll in *fastMs* or the slow
   * interval, the asks that read may make due, and the paint.
   *
   * @param {number} fastMs
   */
  function afterRead(fastMs) {
    scheduleNext(fastMs);
    askForLabels();
    fetchForReader();
    fetchSelectedChanges();
    // Decided before the paint, so a record that just went stale is painted refreshing and
    // never offers a Refresh it is about to make.
    askIfStale();
    render();
    deps.timelineStateChanged?.();
    fetchIdleChanges();
  }

  /**
   * Ask once for the repository's label set when the page shows a label named alone that
   * the envelope has no entry for, at once on the first read that shows it, and not while
   * the set's job already runs. The server reads the set only when it is absent or due; a
   * job it started or joined makes the next read a fast poll.
   */
  function askForLabels() {
    if (
      labelsAsked ||
      disposed ||
      paused ||
      envelope === null ||
      envelope.labels_pending === true ||
      !deps.isVisible() ||
      !online() ||
      !labelsMissing(envelope)
    ) {
      return;
    }
    labelsAsked = true;
    void (async () => {
      let started = false;
      try {
        const response = await deps.errors.waitForSignal(
          requests.acknowledge((signal) =>
            deps.request("POST", LABELS_REFRESH_ROUTE, { body: {}, signal }),
          ),
          owner.signal,
        );
        started = response.status === 202;
      } catch {
        // The chips keep their neutral color; the page's next visit asks again.
      }
      if (started && !disposed) {
        labelsComing = true;
        scheduleNext();
      }
    })();
  }

  /**
   * The selected PR can fill its cache once. A direct link waits for a visible cold miss,
   * and a row reached by keyboard waits for the reader to stop there.
   */
  function fetchForReader() {
    const promoting = promotablePrefetch();
    if (
      paused ||
      !online() ||
      selectedFetchRequested ||
      (readerAsked && !promoting) ||
      envelope === null ||
      (reader === null && !directColdMiss())
    ) {
      return;
    }
    const queued = fetchQueued();
    readerAsked = true;
    if (!queued) {
      return;
    }
    selectedFetchRequested = true;
    fetching = true;
    render();
    askAfter(() => {
      fetching = false;
      if (
        !online() ||
        (reader === null && !directColdMiss()) ||
        (promoting &&
          (!deps.isVisible() || (!promotablePrefetch() && envelope?.state !== "absent")))
      ) {
        readerAsked = false;
        selectedFetchRequested = false;
        render();
        return;
      }
      void askForRefresh({ number: options.number, retry: true, wait_core: true });
    }, reader?.fetchAfterMs ?? 0);
  }

  /**
   * Ask the server for a refresh and take the envelope it answers with. A refusal of the
   * page's own request says nothing to the reader, whose page still shows what it did, and
   * which the navigation's Refresh still reaches.
   *
   * An automatic ask (*automatic*), a visible page's recurring probe or its ask for a stale
   * record, restarts the poll only when it started a refresh or the poll should be fast and
   * is not: the poll keeps its own interval, so a server that stops answering is reported
   * by it, and by the failed ask itself.
   *
   * @param {{number: number, retry?: boolean, wait_core?: boolean, comparison?: boolean, prepare_comparison?: string, recovery?: {base: string, head: string}, held?: string}} ask
   * @param {{automatic?: boolean}} [how]
   */
  async function askForRefresh(ask, { automatic = false } = {}) {
    const idle = ask.prepare_comparison !== undefined;
    if (!idle) {
      inFlightRefreshes += 1;
    }
    if (ask.retry) {
      refreshPending = true;
    }
    if (!idle) {
      // While it is on its way, Changes paints no button whose click would wait for it.
      render();
      cancelAsk();
    }
    const request = ++sent;
    // A bounded core wait must not shift the first ordinary poll by its response time.
    const fastSince = ask.wait_core === true ? deps.now() : null;
    let started = false;
    // The answer left out a record the page no longer holds: the route is read at once.
    let reread = false;
    try {
      const response = await acknowledge(REFRESH_ROUTE, ask);
      if (disposed) {
        return;
      }
      const body = /** @type {{pull?: unknown, code?: unknown} | null} */ (response.body);
      const pull = body === null ? null : withHeldRecord(body.pull);
      if (request < failedRead) {
        reread = true;
      } else if (
        (response.status === 202 || response.status === 200) &&
        body !== null &&
        pull === null &&
        body.pull != null
      ) {
        etag = null;
        reread = true;
        if (!idle) {
          error = null;
          errorFromComparison = false;
          errorFromRefresh = false;
        }
      } else if (
        (response.status === 202 || response.status === 200) &&
        body !== null &&
        isEnvelope(pull)
      ) {
        if (accept(pull, request)) {
          failedRead = 0;
          consecutiveReadErrors = 0;
          readerRefresh = readerRefresh || (ask.retry === true && pull.refreshing);
          waitForFull =
            response.status === 202 &&
            ask.wait_core === true &&
            pull.record === null &&
            pull.refreshing;
        }
        if (response.status === 202) {
          // The answer changed; the next poll must not be answered by a 304.
          etag = null;
          started = true;
        }
        if (!idle) {
          error = null;
          errorFromComparison = false;
          errorFromRefresh = false;
        }
      } else if (ask.retry) {
        const code = body !== null && typeof body.code === "string" ? body.code : null;
        error = refreshRefusedText("The refresh", code);
        errorFromComparison = ask.comparison === true;
        errorFromRefresh = ask.comparison !== true;
        if (ask.comparison) {
          comparisonRefusal = error;
        }
      }
    } catch (failure) {
      if (disposed) {
        return;
      }
      // A sent manual ask or expired reply can already have admitted a refresh.
      // A fast failure of a background probe keeps the ordinary polling backoff.
      if (ask.retry || (failure instanceof DOMException && failure.name === "TimeoutError")) {
        shownRequest = Math.max(shownRequest, request);
        etag = null;
        reread = true;
      }
      if (automatic) {
        // As a failed poll is: the server did not answer this page's own ask.
        error = "The server did not answer.";
        errorFromComparison = false;
        errorFromRefresh = false;
      }
      if (ask.retry) {
        readerRefresh = true;
        error = "The refresh request could not be confirmed.";
        errorFromComparison = ask.comparison === true;
        errorFromRefresh = ask.comparison !== true;
        if (ask.comparison) {
          comparisonRefusal = error;
        }
      }
    } finally {
      if (!idle) {
        inFlightRefreshes -= 1;
      }
      if (ask.retry) {
        refreshPending = false;
      }
    }
    if (!disposed) {
      fetchSelectedChanges();
      render();
      if (reread) {
        pollNow();
      } else if (
        !automatic ||
        started ||
        timer === null ||
        (pollsFast() && timerDue - deps.now() > FAST_POLL_MS)
      ) {
        scheduleNext(
          fastSince === null
            ? FAST_POLL_MS
            : FAST_POLL_MS - (Math.max(0, deps.now() - fastSince) % FAST_POLL_MS),
        );
      }
      deps.timelineStateChanged?.();
      fetchIdleChanges();
    }
  }

  /**
   * A reader's own press of the navigation's Refresh, or of Retry or Fetch on the status row
   * (mb-ablv). Files names the comparison still displayed, which can be older than the
   * latest metadata the page has polled.
   * @param {{base: string, head: string} | undefined} [recovery]
   */
  async function requestRefresh(recovery) {
    if (!disposed && model().canRefresh) {
      if (failedRead) {
        await poll(true);
        return;
      }
      await askForRefresh({
        number: options.number,
        retry: true,
        ...(recovery === undefined
          ? envelope?.record === null
            ? { wait_core: true }
            : {}
          : { recovery }),
      });
    }
  }

  /** How many clears of the saved data this page has heard announced. */
  let clearsHeard = 0;

  /**
   * Press the page's one reset of saved GitHub data (`deps.savedData`), when the
   * record's failure offers it. A press on any surface clears for all of them, and this
   * page reads again from its own announcement (`savedDataCleared`), so a press here has
   * nothing more to do on success. A reset that did not clear says the reset's fixed
   * sentence, never the server's words, and nothing reads again.
   */
  async function resetSavedData() {
    const current = model();
    if (
      disposed ||
      deps.savedData === undefined ||
      resetting ||
      !current.canRefresh ||
      current.retryRead ||
      current.failureAction !== "reset_data"
    ) {
      return;
    }
    resetting = true;
    error = null;
    errorFromComparison = false;
    errorFromRefresh = false;
    render();
    const savedData = deps.savedData;
    const heard = clearsHeard;
    let cleared = false;
    try {
      // The page stops waiting when it goes or at the acknowledgement deadline, which says
      // the reset failed; a clear that answers later still reaches it through its
      // announcement.
      cleared = await deps.errors.waitForSignal(
        requests.acknowledge(() => savedData.reset()),
        owner.signal,
      );
    } catch {
      cleared = false;
    } finally {
      resetting = false;
    }
    if (disposed) {
      return;
    }
    // A clear announced while the page waited did succeed, whatever the wait came to.
    if (!cleared && clearsHeard === heard) {
      error = savedDataCopy().failed;
      errorFromComparison = false;
      errorFromRefresh = true;
    }
    render();
  }

  /**
   * The repository's saved GitHub data was cleared, from whichever surface: the envelope
   * and its tag are from before, and so is any answer on its way, which the request
   * number now outranks, so the page drops them and asks for the record again.
   */
  function savedDataCleared() {
    if (disposed) {
      return;
    }
    clearsHeard += 1;
    cancelAsk();
    shownRequest = ++sent;
    envelope = null;
    etag = null;
    failedRead = 0;
    consecutiveReadErrors = 0;
    comparisonAttempted = false;
    comparisonRefusal = null;
    catalogBacked = false;
    error = null;
    errorFromComparison = false;
    errorFromRefresh = false;
    if (paused) {
      dirty = true;
      return;
    }
    void askForRefresh({ number: options.number, retry: true, wait_core: true });
  }
  const unsubscribeSavedData = deps.savedData?.subscribe(savedDataCleared) ?? (() => {});

  function fetchComparison() {
    comparisonAttempted = true;
    comparisonRefusal = null;
    return askForRefresh({ number: options.number, retry: true, comparison: true });
  }

  /**
   * Open Changes as soon as the selected pull's record can name the comparison. What it
   * waits for besides `comparisonQueued`, which also decides what the page shows, is only
   * timing: a visible page, a read that succeeded, and nothing else in flight.
   */
  function fetchSelectedChanges() {
    if (
      !disposed &&
      !paused &&
      deps.isVisible() &&
      hasPolled &&
      !polling &&
      !fetching &&
      inFlightRefreshes === 0 &&
      comparisonDue()
    ) {
      void fetchComparison();
    }
  }

  /**
   * The automatic comparison, due once its read succeeded and the address names Changes.
   * A running idle preparation is promoted by the same request.
   */
  function comparisonDue() {
    return (
      online() &&
      error === null &&
      envelope !== null &&
      (envelope.preparing_comparison === true || !envelope.refreshing) &&
      comparisonQueued(envelope, { ...pageState(), ownsChanges: ownsChanges() })
    );
  }

  function hasFreshComparisonMetadata() {
    return (
      envelope?.fetched_at != null &&
      deps.now() - Date.parse(envelope.fetched_at) <= envelope.fresh_for_s * 1000
    );
  }

  /**
   * The record revision whose comparison this page may ask for as idle work, or null. Only
   * a server with an attached store prepares one, and there a fresh record written without
   * a store is `stale` (see `pull_state`), so a checkout with no store is never asked.
   * Measured 2026-11-11 with a logging Git and a local origin: asking a checkout with no
   * store acquired one, 21 Git calls fetching every branch the checkout lacked, after which
   * each Conversation refresh ran 18 to 22 Git calls with one or two origin fetches. With a
   * store attached, the job fetches only the pull request's head and base commit.
   */
  function idleCandidate() {
    if (
      disposed ||
      paused ||
      shownTab() !== "" ||
      !deps.isVisible() ||
      !online() ||
      deps.ownsConversation?.() !== true ||
      !hasPolled ||
      polling ||
      fetching ||
      refreshAskWaiting() ||
      inFlightRefreshes > 0 ||
      error !== null ||
      envelope === null ||
      envelope.refreshing ||
      envelope.state !== "stale" ||
      envelope.record?.unavailable?.comparison !== "no_store" ||
      envelope.record_revision === idleAttemptedRevision ||
      !hasFreshComparisonMetadata()
    ) {
      return null;
    }
    return envelope.record_revision;
  }

  /** Only the activated Conversation page can name one idle candidate. */
  function fetchIdleChanges() {
    const revision = idleCandidate();
    if (revision === null || cancelComparison !== null || !deps.scheduleComparison) {
      return;
    }
    cancelComparison = deps.scheduleComparison(() => {
      cancelComparison = null;
      if (idleCandidate() === revision) {
        idleAttemptedRevision = revision;
        void askForRefresh({ number: options.number, prepare_comparison: revision });
      }
    });
  }

  /**
   * A reader's Retry or Fetch of Changes, which the address need not name. What the
   * button was painted from can be older than the model: a hold lifts by the clock alone,
   * and a failed read stops the automatic attempt without repainting. So the click sends
   * whenever the record still lacks its store and nothing else is on its way.
   */
  async function requestComparison() {
    if (
      !disposed &&
      online() &&
      diffTab(shownTab()) &&
      deps.isVisible() &&
      inFlightRefreshes === 0 &&
      envelope?.refreshing === false &&
      envelope.record?.unavailable?.comparison === "no_store"
    ) {
      await fetchComparison();
    }
  }

  /**
   * Serve the pull request's head, by its commit and under its ref, and then go on. The
   * switch is the page's one switch, which the diff's View on branch shares
   * (`createPinSwitch` in the diff plugin): one at a time, and a refusal said in its words,
   * after which the page stays as it was.
   *
   * @param {{head: string, ref: string}} at
   * @param {string} view The `/view/` address the page goes to.
   * @param {(moved: string | null) => void} then Given where the server says *view* is on
   *   the head, when it says.
   */
  async function serveHead(at, view, then) {
    if (disposed) {
      return;
    }
    const outcome = await deps.switchPin({ oid: at.head, under: at.ref, view }, () => !disposed);
    if (disposed || outcome.kind === "busy" || outcome.kind === "abandoned") {
      return;
    }
    if (outcome.kind === "switched") {
      then(outcome.href);
      return;
    }
    error = outcome.message;
    errorFromComparison = false;
    errorFromRefresh = false;
    render();
  }

  /**
   * Open code of this pull request at *href*, when the pin is elsewhere: its head is served
   * first, and the address loads as a new document. Back then lands on this page, rendered
   * for the earlier pin, which the shell's history guard reloads.
   *
   * @param {string} href
   */
  async function browseCode(href) {
    const browse = model().browse;
    if (browse?.kind === "switch") {
      await serveHead(browse, href, (moved) => {
        // The server's address for the file on the head, or its root when the head has no
        // such file; the address asked for when it is the same file, which keeps its line.
        deps.navigate(moved !== null && moved !== href.split(/[?#]/, 1)[0] ? moved : href);
      });
    }
  }

  /**
   * *settling* says a Pulls-tab file walk showed this tab and will move the address there
   * once it stops; any other call, the route's own among them, ends that.
   *
   * @param {string} next
   * @param {{settling?: boolean}} [how]
   */
  function setTab(next, how = {}) {
    if (disposed || !TABS.includes(next)) {
      return;
    }
    routeTab = next;
    cancelIdleComparison();
    walkSettling = next === "files" && how.settling === true;
    // Whichever call leaves the address owning Changes under a hold, the route's confirmation
    // of a walk's tab among them, wakes the page at the lift if the poll set is later.
    const lifts = untilHoldLifts();
    if (timer !== null && lifts !== null && deps.now() + lifts < timerDue) {
      scheduleNext();
    }
    fetchSelectedChanges();
    render();
    fetchIdleChanges();
  }

  /** The walk that showed Changes stopped without moving the address there. */
  function walkCancelled() {
    if (!disposed && walkSettling) {
      walkSettling = false;
      render();
    }
  }

  function pump() {
    while (!disposed && inFlight < MARKDOWN_CONCURRENCY && queue.length > 0) {
      const part = /** @type {string} */ (queue.shift());
      const { text, revision } = asked.get(part) ?? { text: null, revision: null };
      const source = envelope?.source ?? null;
      inFlight += 1;
      void deps.errors
        .withRequestDeadline(
          (signal) =>
            deps.request(
              "GET",
              `${MARKDOWN_ROUTE}?number=${options.number}&part=${encodeURIComponent(part)}`,
              { signal },
            ),
          { owner: owner.signal, timeoutMs: MARKDOWN_REQUEST_TIMEOUT_MS },
        )
        .then((response) => {
          const body = /** @type {Record<string, any> | null} */ (response.body);
          if (text !== null) {
            counted(part, text, -1);
          }
          const rendered =
            !disposed &&
            response.status === 200 &&
            body !== null &&
            typeof body.html === "string" &&
            text !== null;
          const from = rendered ? (body.record_revision ?? body.core_revision ?? null) : null;
          const shows = partText(textSource(envelope), part);
          // A render is of its revision's text alone (`pull_markdown.render_part`). One of the
          // revision it was asked under renders the text asked for, and one of the revision
          // the page shows renders the text the page shows: either serves the part while the
          // page shows that text. The full record that follows a core preview usually has its
          // description unchanged, and may land between the page's read and the route's.
          const current =
            rendered &&
            ((from === revision && (revision === markdownFor || shows === text)) ||
              (from !== null && from === markdownFor && shows === text));
          if (current && text !== null) {
            markdown.set(part, { rendered: body, text });
            rememberRendered(source, options.number, part, text, body);
            deps.renderMarkdown(part, body, text);
            return;
          }
          if (rendered && from !== null && from !== revision && from !== markdownFor) {
            // Rendered from a revision the page has not read: the route read a record that
            // landed after the page's read. The text stays a placeholder, and the page reads
            // now; that revision's read lets this render serve its part (`accept`).
            const early = ahead.get(part);
            if (early !== undefined) {
              counted(part, early.text, -1);
            }
            ahead.set(part, { revision: from, rendered: body, text: /** @type {string} */ (text) });
            counted(part, /** @type {string} */ (text), 1);
            pollNow();
            return;
          }
          if (unanswered(part, text, revision)) {
            return;
          }
          // A render of a text the page no longer shows, or none at all: the
          // plain text stays, and a newer record is asked for again. A text the
          // server would not render says why.
          if (!disposed && text !== null) {
            deps.textUnavailable?.(part, text, refusedTextNote(response.status, body));
          }
        })
        .catch(() => {
          if (text !== null) {
            counted(part, text, -1);
          }
          if (unanswered(part, text, revision)) {
            return;
          }
          if (!disposed && text !== null) {
            deps.textUnavailable?.(part, text);
          }
        })
        .finally(() => {
          inFlight -= 1;
          pump();
        });
    }
  }

  /**
   * Whether a part that joined this answer's request under a newer revision is asked again
   * now, as its own request: the request it joined did not render, and the part has nothing
   * else on its way. Once only, so a text the newer revision cannot render either says why.
   *
   * @param {string} part
   * @param {string | null} text
   * @param {string | null} revision The revision the answer was asked under.
   */
  function unanswered(part, text, revision) {
    const now = asked.get(part);
    if (
      disposed ||
      text === null ||
      now === undefined ||
      now.joined !== true ||
      now.text !== text ||
      now.revision === revision
    ) {
      return false;
    }
    asked.set(part, { text, revision: now.revision });
    counted(part, text, 1);
    queue.push(part);
    return true;
  }

  /** Read the pull route now, as a render from a newer revision shows one has landed. */
  function pollNow() {
    if (disposed || paused) {
      return;
    }
    if (polling) {
      // A read on its way may have left before that revision landed: read again after it.
      readAgain = true;
      return;
    }
    clearTimer();
    timer = deps.schedule(() => {
      timer = null;
      void poll();
    }, 0);
  }

  /**
   * Ask for one part's Markdown once per record. The glue asks when the part is within
   * `MARKDOWN_AHEAD` of the view, so a long conversation renders what a reader reaches.
   * A render an earlier page kept for the same text answers at once, a core preview's too.
   *
   * @param {string} part
   * @param {string} [shownText] The text the page shows for it; the record's when absent.
   */
  function requestMarkdown(part, shownText) {
    if (disposed) {
      return;
    }
    // A part the record does not name is still asked for, and its answer is kept by no text.
    const text = shownText ?? partText(textSource(envelope), part);
    const done = markdown.get(part);
    if (done !== undefined && done.text === text) {
      deps.renderMarkdown(part, done.rendered, done.text);
      return;
    }
    const kept =
      text === null ? null : renderedText(envelope?.source ?? null, options.number, part, text);
    if (kept !== null && text !== null) {
      deps.renderMarkdown(part, kept, text);
      return;
    }
    if (markdownFor === null || asked.has(part)) {
      return;
    }
    if (text !== null && (coming.get(part)?.get(text) ?? 0) > 0) {
      // The same text is on its way under an earlier revision, the core preview's whose
      // record has just landed: its render serves this part, so the text is rendered once.
      asked.set(part, { text, revision: markdownFor, joined: true });
      return;
    }
    asked.set(part, { text, revision: markdownFor });
    if (text !== null) {
      counted(part, text, 1);
    }
    queue.push(part);
    pump();
  }

  /**
   * Whether *text*'s Markdown is on its way for *part*: queued, asked and not answered, or
   * answered from a revision the page is reading now.
   *
   * @param {string} part
   * @param {string} text
   */
  function pending(part, text) {
    return !disposed && (coming.get(part)?.get(text) ?? 0) > 0;
  }

  /**
   * The render kept for *text*, by this page or an earlier one, or null.
   *
   * @param {string} part
   * @param {string} text
   */
  function renderedFor(part, text) {
    const done = markdown.get(part);
    return done !== undefined && done.text === text
      ? done.rendered
      : renderedText(envelope?.source ?? null, options.number, part, text);
  }

  function onVisibilityChange() {
    if (disposed || paused) {
      return;
    }
    if (!deps.isVisible()) {
      clearTimer();
      cancelAsk();
      cancelIdleComparison();
      if (fetching) {
        fetching = false;
        readerAsked = false;
        selectedFetchRequested = false;
      }
      return;
    }
    return poll();
  }

  /** The browser's network came or went: online resets latches and polls; offline cancels asks and idle work. */
  function onConnectivityChange() {
    if (disposed || paused) {
      return;
    }
    if (online()) {
      staleAskedAt = null;
      catalogAskedAt = null;
      labelsAsked = false;
      selectedFetchRequested = false;
      readerAsked = false;
      comparisonAttempted = false;
      comparisonRefusal = null;
      idleAttemptedRevision = null;
      consecutiveReadErrors = 0;
      pollNow();
      return;
    }
    cancelAsk();
    cancelIdleComparison();
    if (fetching) {
      fetching = false;
      readerAsked = false;
      selectedFetchRequested = false;
    }
    render();
    deps.timelineStateChanged?.();
  }

  /**
   * Pause recurring polling, scheduled asks, and idle comparison work while the surface is
   * retained off-screen, without aborting `owner` or unsubscribing `savedData`.
   */
  function pause() {
    if (disposed || paused) {
      return;
    }
    paused = true;
    clearTimer();
    cancelAsk();
    cancelIdleComparison();
    if (fetching) {
      fetching = false;
      readerAsked = false;
      selectedFetchRequested = false;
    }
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
      void poll();
    } else {
      scheduleNext(FAST_POLL_MS, remaining > 0 ? remaining : null);
      askIfStale();
      fetchSelectedChanges();
      fetchIdleChanges();
    }
  }

  function dispose() {
    disposed = true;
    paused = false;
    unsubscribeSavedData();
    owner.abort();
    // The Pulls tab's read this page joined is its own now: a page that goes ends it.
    if (joining) {
      reader?.abandon?.();
    }
    clearTimer();
    cancelAsk();
    cancelIdleComparison();
    queue.length = 0;
  }

  return Object.freeze({
    start: () => {
      // What the Pulls tab read when the row was chosen: the page paints with no empty frame,
      // and its first read then asks whether that is still so, unless that read was it.
      const initial = reader?.initial?.body;
      if (isEnvelope(initial) && accept(initial, 0)) {
        etag = reader?.initial?.etag ?? null;
        catalogScanning = / scanning$/u.test(reader?.initial?.verified ?? "");
        // A stale record the row read is painted refreshing from its first frame, never with
        // a Refresh it is about to make; the ask still waits as long as the opening said.
        askIfStale();
      }
      render();
      return firstRead();
    },
    poll: () => poll(),
    pause,
    resume,
    timelineAllowed: () =>
      online() &&
      hasPolled &&
      !refreshAskWaiting() &&
      inFlightRefreshes === 0 &&
      (envelope?.refreshing === false || envelope?.preparing_comparison === true),
    fetchIdleChanges,
    requestRefresh,
    resetSavedData,
    refreshDetail,
    health: () => describePullHealth(model(), envelope, online()),
    requestComparison,
    browseCode,
    requestMarkdown,
    renderedFor,
    pending,
    setTab,
    walkCancelled,
    onVisibilityChange,
    onConnectivityChange,
    dispose,
    snapshot: () => ({
      state: envelope?.state ?? null,
      etag,
      tab: shownTab(),
      timer: timer === null ? null : pollsFast() ? "fast" : "slow",
      markdown: [...markdown.keys()],
      queued: [...queue],
      inFlight,
      error,
      settling: walkSettling,
    }),
  });
}

// ── A reader's place in the pane ────────────────────────────────

/**
 * Where a reader was in a page: the block at the pane's top and how far into it.
 *
 * A block rather than a scroll offset, because the pixels above a place depend on what has
 * rendered: a text is plain until it comes near the view, a file's diff is empty until it
 * does, and a page opened again renders only what is near where it lands. `block` is -1
 * above the first block, in the header, where `top`, the scroll offset, says where.
 *
 * In Changes a block is a file, and `file` names it, so a place holds its file when the
 * diff is another one: a pull request whose head moved shows other files above it.
 *
 * @typedef {{block: number, offset: number, top: number, file?: string}} PanePlace
 */

/**
 * The place a pane shows, measuring blocks lazily by binary search instead of reading every
 * block's layout box. Blocks are in document order, so laid-out tops are non-decreasing;
 * blocks with no layout box (`width === 0 && height === 0`, such as `display: none`) are
 * stepped past so their zero rect cannot hijack the search.
 *
 * @param {number} count
 * @param {(index: number) => { top: number, width?: number, height?: number }} boxAt
 * @param {number} viewTop
 * @param {number} scrollTop
 * @returns {PanePlace}
 */
export function placeAtBlocks(count, boxAt, viewTop, scrollTop) {
  let block = -1;
  let blockTop = 0;
  let low = 0;
  let high = count - 1;
  while (low <= high) {
    const mid = (low + high) >> 1;
    let probe = mid;
    let rect = boxAt(probe);
    while (rect.width === 0 && rect.height === 0 && probe < high) {
      probe += 1;
      rect = boxAt(probe);
    }
    if (rect.width === 0 && rect.height === 0) {
      high = mid - 1;
    } else {
      const top = rect.top - viewTop + scrollTop;
      if (top <= scrollTop) {
        block = probe;
        blockTop = top;
        low = probe + 1;
      } else {
        high = mid - 1;
      }
    }
  }
  const offset = block < 0 ? 0 : scrollTop - blockTop;
  return { block, offset: Math.round(offset), top: Math.round(scrollTop) };
}

/**
 * The place a pane shows. Pure.
 *
 * @param {number[]} tops Each block's top in the pane's scroll coordinates, in page order.
 * @param {number} scrollTop
 * @returns {PanePlace}
 */
export function placeAt(tops, scrollTop) {
  let block = -1;
  for (let index = 0; index < tops.length && tops[index] <= scrollTop; index += 1) {
    block = index;
  }
  const offset = block < 0 ? 0 : scrollTop - tops[block];
  return { block, offset: Math.round(offset), top: Math.round(scrollTop) };
}

/**
 * The scroll offset that shows *place*, reading only the single target block's top.
 *
 * @param {PanePlace} place
 * @param {number} count
 * @param {(index: number) => number} topAt
 * @param {number} [fileBlock]
 * @returns {number | null}
 */
export function scrollTopOfBlocks(place, count, topAt, fileBlock) {
  if (count === 0) {
    return null;
  }
  if (place.block < 0) {
    return Math.min(place.top, topAt(0));
  }
  if (fileBlock !== undefined && fileBlock >= 0 && fileBlock < count) {
    return topAt(fileBlock) + place.offset;
  }
  const top = topAt(Math.min(place.block, count - 1));
  return fileBlock === undefined ? top + place.offset : top;
}

/**
 * The scroll offset that shows *place*, or null while the page has no blocks to place it
 * in. A page that now has fewer blocks than it did shows its last.
 *
 * A place in the header goes no further than the first block's top: the header can be
 * shorter than it was, as it is when the Diff summary in it was open, tens of thousands of
 * pixels of rows, and a page opened again draws it closed, so the same offset would land
 * that far into the page.
 *
 * *fileBlock* is where the place's file is now, when the page can say: the place is in
 * that block, whichever block it was. `-1` is a page that has no such file, a newer diff
 * the file is not in: the place is the top of the block at its index, since the offset was
 * a line of a file that is gone. Left out, the page cannot say, as before its diff has
 * mounted, and the place is at its index as it was.
 *
 * @param {PanePlace} place
 * @param {number[]} tops
 * @param {number} [fileBlock]
 * @returns {number | null}
 */
export function scrollTopOf(place, tops, fileBlock) {
  return scrollTopOfBlocks(place, tops.length, (index) => tops[index], fileBlock);
}

/**
 * @param {unknown} value
 * @returns {value is PanePlace}
 */
function isPanePlace(value) {
  const place = /** @type {Record<string, unknown> | null} */ (value);
  return (
    typeof value === "object" &&
    place !== null &&
    Number.isInteger(place.block) &&
    Number.isFinite(place.offset) &&
    Number.isFinite(place.top) &&
    (place.file === undefined || typeof place.file === "string")
  );
}

/**
 * Whether a key press can move the pane, and so ends a landing's hold. A bare modifier cannot,
 * and in a field typing a letter or moving the caret does not, so a reader who starts typing
 * in a filter during the settle window keeps their place. Pure.
 *
 * @param {string} key
 * @param {{closest?: (selector: string) => unknown} | null} target
 */
export function keyMovesPane(key, target) {
  if (!PANE_KEYS.has(key)) {
    return false;
  }
  return key === "Tab" || !target?.closest?.("input, textarea, select, [contenteditable]");
}

/**
 * @typedef {{
 *   read(): unknown,
 *   write(place: PanePlace): void,
 *   measure(): PanePlace,
 *   apply(place: PanePlace): boolean,
 *   anchored(): boolean,
 *   toTop(): void,
 *   schedule(callback: () => void, delayMs: number, kind?: "ask"): unknown,
 *   cancel(handle: unknown): void,
 * }} ScrollKeeperDependencies
 */

/**
 * Keeps a reader's place in a history entry and puts them back when history lands there.
 *
 * Only an entry the reader has been on holds a place, because a new entry's state is null:
 * so a fresh navigation starts at the top, a reload or a Back that loads the page again
 * lands where it was, and no navigation type needs reading. A kept page restored from the
 * back/forward cache never lands, since the browser kept its scroll.
 *
 * A landing holds its place while the page renders: each change in height puts the pane
 * back, until the reader moves it or the page has been still for `LANDING_SETTLE_MS`. An
 * address with a fragment names its own place, so a landing on one leaves the pane alone.
 *
 * *apply* answers whether the page has anything to place the pane in yet.
 *
 * @param {ScrollKeeperDependencies} deps
 */
export function createScrollKeeper(deps) {
  /** The place a landing is holding. @type {PanePlace | null} */
  let holding = null;
  /** @type {unknown} */
  let writeTimer = null;
  /** @type {unknown} */
  let settleTimer = null;
  let disposed = false;

  function cancelWrite() {
    if (writeTimer !== null) {
      deps.cancel(writeTimer);
      writeTimer = null;
    }
  }

  function cancelSettle() {
    if (settleTimer !== null) {
      deps.cancel(settleTimer);
      settleTimer = null;
    }
  }

  function hold() {
    if (holding === null || !deps.apply(holding)) {
      return;
    }
    cancelSettle();
    settleTimer = deps.schedule(() => {
      settleTimer = null;
      holding = null;
    }, LANDING_SETTLE_MS);
  }

  /**
   * Hold a place the page chose for the reader, as a landing's is held: where they were in a
   * diff that Changes is about to replace. Written at once, so a reload lands there too, and
   * put when the page next changes height, which is the new diff arriving: the page is asked
   * for nothing now, while it still shows the diff being replaced, and a scroll before then,
   * the emptied pane's clamp to its top, is the hold's and writes nothing.
   *
   * @param {PanePlace} place
   */
  function holdAt(place) {
    if (disposed) {
      return;
    }
    cancelWrite();
    cancelSettle();
    holding = place;
    deps.write(place);
  }

  return Object.freeze({
    /** History arrived at an entry, or the page opened on one. */
    land() {
      if (disposed) {
        return;
      }
      // A write still waiting belongs to the entry history just left.
      cancelWrite();
      cancelSettle();
      holding = null;
      if (deps.anchored()) {
        return;
      }
      const saved = deps.read();
      if (isPanePlace(saved)) {
        holding = saved;
        hold();
      } else {
        deps.toTop();
      }
    },
    /** Hold a place the page chose for the reader (`holdAt`). */
    holdAt,
    /**
     * Hold the reader's place through a diff's replacement, as `holdAt`: where they are now,
     * or, when the page has nothing to measure (*measurable* false, as while the diff being
     * replaced is itself still being read), the place held, else the one the entry has, which
     * a landing there would hold. Measured then, the emptied page says only that the pane is
     * at its top. A second follow during the read finds the place still held, and a press of
     * a button over the read, the followed note's, finds it in the entry: the press ended
     * the hold first, as any input in the pane does (B1 of review B on #745).
     *
     * @param {boolean} measurable
     */
    holdThrough(measurable) {
      if (disposed) {
        return;
      }
      if (measurable) {
        holdAt(deps.measure());
        return;
      }
      const kept = holding ?? deps.read();
      holdAt(isPanePlace(kept) ? kept : deps.measure());
    },
    /** The page changed height. */
    contentChanged() {
      if (!disposed) {
        hold();
      }
    },
    /** The reader moved the pane, or may have: from here the place is theirs. */
    readerMoved() {
      holding = null;
      cancelSettle();
    },
    /** The pane scrolled. A place being held is not the reader's doing, so it is not written. */
    scrolled() {
      if (disposed || holding !== null) {
        return;
      }
      cancelWrite();
      writeTimer = deps.schedule(() => {
        writeTimer = null;
        deps.write(deps.measure());
      }, PLACE_WRITE_MS);
    },
    /** Write a waiting place now, before a click can move history on from this entry. */
    flush() {
      if (writeTimer !== null) {
        cancelWrite();
        deps.write(deps.measure());
      }
    },
    dispose() {
      disposed = true;
      holding = null;
      cancelWrite();
      cancelSettle();
    },
    snapshot: () => ({
      holding,
      writing: writeTimer !== null,
      settling: settleTimer !== null,
    }),
  });
}

// ── Browser glue ────────────────────────────────────────────────

/**
 * The GitPath wire of a slash-separated repository path, as `/view/` addresses a file
 * on a pinned revision, by the route codec's encoder. A path that is not one a tree
 * entry has (an empty segment) has no wire and addresses the root. Null when the page
 * has no codec, as a folder's does not: nothing is addressed then, not the root.
 *
 * @param {string} path
 * @returns {string | null}
 */
export function gitPathWire(path) {
  const codec = window.MetabrowserGitPath;
  return codec ? (codec.wire(path) ?? "") : null;
}

/**
 * Whether *pathname* is this page's entry on *tab*. A selected file beneath
 * `/pull/<n>/files/<path>` also belongs to Changes. Pure.
 *
 * @param {string} pathname
 * @param {number} number
 * @param {string} tab
 */
export function onPageRoute(pathname, number, tab) {
  const route = `/pull/${number}${tab ? `/${tab}` : ""}`;
  const here = pathname.replace(/\/$/, "");
  return here === route || (tab === "files" && here.startsWith(`${route}/`));
}

/**
 * @typedef {{left: string, right: string, route?: string, image_route?: string, rendered_route?: string, size_route?: string}} ShownComparison
 */

/**
 * A comparison item carried through `window.metabrowser.transitionLiveComparison`.
 *
 * @typedef {ShownComparison & {key: string, branch?: {ref: string | null} | null}} PullComparisonItem
 * @typedef {MetabrowserPublicLiveComparisonState<PullComparisonItem>} PullComparisonState
 */

/** @type {PullComparisonState} */
export const NO_PULL_COMPARISON = Object.freeze({
  drawn: null,
  pinned: false,
  followed: null,
  offer: null,
});

/**
 * Wrap a PR comparison with its stable identity key for `transitionLiveComparison`. Pure.
 *
 * @param {(ShownComparison & {branch?: {ref: string | null} | null}) | null | undefined} comparison
 * @returns {PullComparisonItem | null}
 */
export function pullComparisonItem(comparison) {
  if (comparison == null) {
    return null;
  }
  const base = shownComparison(comparison);
  if (base === null) {
    return null;
  }
  return {
    ...base,
    ...(comparison.branch === undefined ? {} : { branch: comparison.branch }),
    key: `${base.left}\0${base.right}\0${base.route ?? ""}`,
  };
}

/**
 * Advance a pull request's comparison state through the shared SDK transition. Pure.
 *
 * @param {PullComparisonState} state
 * @param {MetabrowserPublicLiveComparisonEvent<PullComparisonItem>} event
 * @param {Window["metabrowser"]["transitionLiveComparison"]} [transition]
 * @returns {MetabrowserPublicLiveComparisonTransition<PullComparisonItem>}
 */
export function transitionPullComparison(
  state,
  event,
  transition = window.metabrowser.transitionLiveComparison,
) {
  return transition(state, event);
}

/**
 * What Changes does with the record's comparison. Pure.
 *
 * Changes follows the pull request, as its served code follows the head (`follows_moves`
 * in mirror_refresh.py): a record read at a newer head, or against a base that moved,
 * replaces the diff shown, and a note names both heads with the way back
 * (`followedNote`). A reader who took the way back chose the earlier diff (*chosen*), so
 * it stays, and the record's is offered.
 *
 * @param {{left: string, right: string, route?: string} | null} mounted The comparison the diff shows.
 * @param {{left: string, right: string, route?: string} | null} comparison The record's.
 * @param {boolean} [chosen] Whether the reader went back to the diff shown.
 * @param {Window["metabrowser"]["resolveLiveComparison"]} [resolve]
 * @returns {"unavailable" | "mount" | "keep" | "follow" | "offer"}
 */
export function filesAction(
  mounted,
  comparison,
  chosen = false,
  resolve = window.metabrowser.resolveLiveComparison,
) {
  if (comparison === null) {
    return "unavailable";
  }
  const key = (/** @type {{left: string, right: string, route?: string}} */ pair) =>
    `${pair.left}\0${pair.right}\0${pair.route ?? ""}`;
  const decision = resolve({
    drawnKey: mounted === null ? null : key(mounted),
    nextKey: key(comparison),
    pinned: chosen,
  });
  if (decision === "show") {
    return "mount";
  }
  if (decision === "keep" || decision === "offer") {
    return decision;
  }
  return "follow";
}

/**
 * The diff Changes replaced without the reader asking, which its note names, or null. Pure.
 *
 * *last* is the comparison Changes last showed, on this page or, for a page loaded again,
 * as its history entry remembers it (`rememberedChanges`); a served head that moved
 * reloads the page, so the entry is what carries the note across. A mount of other commits
 * than *last* replaced it. A mount of the same commits keeps the diff its note already
 * named (*from*), unless that is the one now shown.
 *
 * @param {ShownComparison | null} last
 * @param {ShownComparison | null} from
 * @param {{left: string, right: string}} next
 * @returns {ShownComparison | null}
 */
export function followedFrom(last, from, next) {
  const same = (/** @type {ShownComparison | null} */ other) =>
    other !== null && other.left === next.left && other.right === next.right;
  if (last !== null && !same(last)) {
    return last;
  }
  return from !== null && !same(from) ? from : null;
}

/**
 * What Changes says over a diff that replaced another, or null when it replaced none. Pure.
 *
 * `head` is a diff of another head, which the note calls newer commits; `base` is the same
 * head compared from another merge base. Both heads stay on the note, as its identity and in
 * history (`rememberedChanges`), and never in its sentence.
 *
 * @param {{left: string, right: string} | null} from
 * @param {{left: string, right: string}} to
 * @returns {{kind: "head", from: string, to: string} | {kind: "base"} | null}
 */
export function followedNote(from, to) {
  if (from === null || (from.left === to.left && from.right === to.right)) {
    return null;
  }
  return from.right === to.right
    ? { kind: "base" }
    : { kind: "head", from: from.right, to: to.right };
}

/**
 * What a history entry remembers of its diff, on Changes or Docs, read back from
 * `history.state`, or null for anything else: the comparison it showed, the one its note
 * named, and whether the one shown is the earlier diff the reader went back to. Pure.
 *
 * @param {unknown} value
 * @returns {{shown: ShownComparison, from: ShownComparison | null, chosen: boolean} | null}
 */
export function rememberedChanges(value) {
  const memory = /** @type {{shown?: unknown, from?: unknown, chosen?: unknown} | null} */ (value);
  if (typeof value !== "object" || memory === null) {
    return null;
  }
  const shown = shownComparison(memory.shown);
  return shown === null
    ? null
    : { shown, from: shownComparison(memory.from), chosen: memory.chosen === true };
}

/**
 * The earlier diff a reader went back to, which a page loaded again on the entry shows in
 * place of the record's, or null. Pure.
 *
 * The choice stays until the reader takes the newer changes, and on a repository URL every
 * later push reloads the page, so the entry holds it. A record that names the remembered
 * commits again has nothing earlier to show.
 *
 * @param {{shown: ShownComparison, chosen: boolean} | null} memory
 * @param {{left: string, right: string}} comparison The record's.
 * @returns {ShownComparison | null}
 */
export function chosenEarlier(memory, comparison) {
  if (memory === null || !memory.chosen) {
    return null;
  }
  const { shown } = memory;
  return shown.left === comparison.left && shown.right === comparison.right ? null : shown;
}

/**
 * A comparison as Changes mounts it, with nothing but its commits and routes. Pure.
 *
 * @param {unknown} value
 * @returns {ShownComparison | null}
 */
export function shownComparison(value) {
  const given = /** @type {Record<string, unknown> | null} */ (value);
  if (typeof value !== "object" || given === null) {
    return null;
  }
  const { left, right } = given;
  if (typeof left !== "string" || typeof right !== "string") {
    return null;
  }
  /** @type {ShownComparison} */
  const shown = { left, right };
  for (const route of /** @type {const} */ ([
    "route",
    "image_route",
    "rendered_route",
    "size_route",
  ])) {
    const address = given[route];
    if (typeof address === "string") {
      shown[route] = address;
    }
  }
  return shown;
}

/**
 * What the conversation shows, as one comparable string. Pure.
 *
 * @param {PullModel} model
 */
export function conversationKey(model) {
  return JSON.stringify([
    model.pull,
    model.corePreview,
    ...(model.corePreview ? [model.refreshing] : []),
    model.timeline,
    model.reviewComments,
    model.notes,
    // A review comment's file is a link or a button by this.
    model.browse?.kind ?? null,
  ]);
}

/**
 * What the conversation does when the page paints. Pure.
 *
 * It rebuilds only when what it shows changed, so the header's age ticking over does not
 * rebuild the comments under the reader. A refresh that changed no text keeps what is
 * rendered and asks again for the texts still plain, whose renders of the older record
 * were dropped.
 *
 * @param {{key: string, textRevision: string | null}} previous
 * @param {{key: string, textRevision: string | null}} next
 * @returns {"repaint" | "reask" | "keep"}
 */
export function conversationAction(previous, next) {
  if (previous.key !== next.key) {
    return "repaint";
  }
  return previous.textRevision !== next.textRevision ? "reask" : "keep";
}

/**
 * Whether a click on a link is the page's to handle: a modified or middle click opens
 * the link's own address the browser's way.
 *
 * @param {Event} event
 */
/** The shell's keyframes for refreshing text (static/styles.css, `.mb-refreshing`). */
const REFRESHING = "mb-refreshing-text";

/**
 * Bring every refreshing breath under *root* to one beat. CSS starts an animation when its
 * element first matches, so a row drawn into a refreshing list, by a scroll of a windowed list
 * or a row whose text changed, would otherwise breathe out of step with the rest. The earliest
 * start among them is the beat; a browser without the Web Animations API keeps its own.
 *
 * @param {Element} root
 */
export function alignRefreshing(root) {
  if (typeof root.getAnimations !== "function") {
    return;
  }
  const breaths = root
    .getAnimations({ subtree: true })
    .filter((animation) => "animationName" in animation && animation.animationName === REFRESHING);
  /** @type {number | null} */
  let beat = null;
  for (const animation of breaths) {
    const start = animation.startTime;
    if (typeof start === "number" && (beat === null || start < beat)) {
      beat = start;
    }
  }
  if (beat !== null) {
    for (const animation of breaths) {
      if (animation.startTime !== beat) {
        animation.startTime = beat;
      }
    }
  }
}

/**
 * A stack member's author, as the stack menu and a stack's page draw it at the end of its
 * member row (`stackMemberRow`). The login stays visible when there is no avatar box.
 *
 * @param {MetabrowserPublicSdk} mb
 * @returns {(login: string, avatar: string | null) => HTMLElement}
 */
export function stackMemberIdentity(mb) {
  return (login, avatar) =>
    authorLabel(mb, login, avatar, "github-pull-stack-member-author", { placeholder: true });
}

/**
 * Write the size line's *counts* into *row* (`mb.changeSizeLine`), only when what it says
 * changes: its text and its bytes, since rounded sizes can share text across the file size
 * style's threshold. A pull request's page and a stack's write theirs alike.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {HTMLElement} row
 * @param {{commits?: number, files: number | null, pushedBytes: number | null,
 *   diffBytes: number | null}} counts
 */
export function paintSizeLine(mb, row, counts) {
  const line = mb.changeSizeLine(counts);
  const key = JSON.stringify([line.text, counts.pushedBytes, counts.diffBytes]);
  if (row.dataset.sizeKey !== key) {
    row.dataset.sizeKey = key;
    row.replaceChildren(...mb.changeSizeLineNodes(line));
  }
}

/**
 * The pending placeholders of a header's Diff summary and size line, while the comparison
 * they are drawn from is on its way (mb-onr2): the navigation tally's gray block and slow
 * pulse (`.tally-pending`), after the quiet period (`.mb-delayed-loading`), where the
 * summary's header and the size line will be. The reveal wrapper and the block are separate
 * nodes, as a pending section's are; a page keeps them across paints, so a wait's quiet
 * period and pulse run once.
 */
export function summaryPlaceholders() {
  return {
    summary: h(
      "span",
      {
        class: "mb-delayed-loading github-pull-summary-pending",
        role: "status",
        "aria-label": "Loading the summary of changes",
      },
      [h("span", { class: "tally-pending", "aria-hidden": "true" })],
    ),
    size: h("span", { class: "mb-delayed-loading github-pull-size-pending" }, [
      h("span", { class: "tally-pending", "aria-hidden": "true" }),
    ]),
  };
}

/**
 * Docs or Changes held as a pull request's page holds them, in *body*: the diff's host,
 * and under it the shell's delayed loading block, so progress cannot move the diff's first
 * row. `hold` keeps the diff out of sight (`.github-pull-diff-holding`) from its first
 * draw; `firstScreen` waits until its first screen's Markdown waits no more, at most
 * `CHANGES_FIRST_SCREEN_MS`, and says which came first, "met" or "bound", or null for a
 * mount with no first screen to wait for, so the first screen the reader sees is the one
 * that stays; `release` takes the block away and shows the diff.
 *
 * @param {HTMLElement} body
 * @param {{inHand?: boolean}} [options] *inHand*: every read the diff needs is in hand, so
 *   the block shows only after `CHANGES_FIRST_SCREEN_MS` and then the usual quiet period.
 */
export function holdDiff(body, { inHand = false } = {}) {
  const host = h("div", { class: "github-pull-diff metabrowser-diff-host" });
  const loading = h(
    "div",
    {
      class: "loading mb-delayed-loading github-pull-diff-loading",
      role: "status",
      "aria-label": "Loading changes",
    },
    [h("span", { class: "spinner", "aria-hidden": "true" })],
  );
  if (inHand) {
    // Nothing is on its way: the comparison is read and the first screen's Markdown, if it is
    // not, is bounded by `CHANGES_FIRST_SCREEN_MS`, so what remains is drawing, whose cost is
    // the machine's. Measured 2026-12-01 in headless Chrome 152 on the GitHub stand-in, `g`
    // from a settled pull request page with every read in hand: first paint 39 to 74 ms after
    // the key, 93 to 290 ms at twice the CPU cost, where the usual 50 ms quiet period showed
    // the block on 11 of 20 opens. Progress is for a wait on something; the same bound that
    // ends the hold, then the usual quiet period, is what it waits.
    loading.setAttribute(
      "style",
      `animation-delay: calc(${CHANGES_FIRST_SCREEN_MS}ms + var(--loading-state-delay))`,
    );
  }
  body.replaceChildren(host, loading);
  return {
    host,
    loading,
    hold() {
      host.classList.add("github-pull-diff-holding");
    },
    /**
     * @param {unknown} mounted
     * @returns {Promise<"met" | "bound" | null>}
     */
    async firstScreen(mounted) {
      const firstScreen = /** @type {{firstScreen?: () => Promise<void>} | null} */ (mounted)
        ?.firstScreen;
      if (typeof firstScreen !== "function") {
        return null;
      }
      /** @type {ReturnType<typeof window.setTimeout> | undefined} */
      let bound;
      const outcome = await Promise.race([
        firstScreen.call(mounted).then(() => /** @type {const} */ ("met")),
        new Promise((resolve) => {
          bound = window.setTimeout(() => resolve("bound"), CHANGES_FIRST_SCREEN_MS);
        }),
      ]);
      window.clearTimeout(bound);
      return /** @type {"met" | "bound"} */ (outcome);
    },
    release() {
      loading.remove();
      host.classList.remove("github-pull-diff-holding");
    },
  };
}

/** Whether a destination is this exact known pull request, including its subpages.
 * @param {string} href
 * @param {string} pullUrl
 */
export function samePullDestination(href, pullUrl) {
  const path = /^\/([A-Za-z0-9-]+)\/([A-Za-z0-9_.-]+)\/pull\/([1-9]\d*)(?:\/|$)/;
  try {
    const target = new URL(href);
    const known = new URL(pullUrl);
    if (
      target.hostname !== "github.com" ||
      known.hostname !== "github.com" ||
      !/^https?:$/.test(target.protocol) ||
      target.username ||
      target.password ||
      target.port
    ) {
      return false;
    }
    const a = path.exec(target.pathname);
    const b = path.exec(known.pathname);
    return (
      a !== null &&
      b !== null &&
      a[1].toLowerCase() === b[1].toLowerCase() &&
      a[2].toLowerCase() === b[2].toLowerCase() &&
      a[3] === b[3]
    );
  } catch {
    return false;
  }
}

/** @param {HTMLElement} anchor @param {PullModel["pull"]} pull @param {MetabrowserPublicSdk} mb */
export function decoratePullLink(anchor, pull, mb) {
  const known =
    pull !== null && samePullDestination(anchor.getAttribute("href") ?? "", pull.htmlUrl);
  return mb.decorateExternalLink(
    anchor,
    known ? { icon: pullStateIcon(pull.state, { named: false }) } : {},
  );
}

let stackMenuSerial = 0;

/**
 * A stack member's state for the stack menu's line: the page's own for the pull request it
 * shows, as its header says it, and what the repository's list of pull requests last said of
 * any other (`listedState`), or null where the list has not said, as for a member it has not
 * reached.
 *
 * @param {string | null} source
 * @param {number} target
 * @param {number} number The page's pull request.
 * @param {import("./pull-state.js").PullState | null} current The page's state for it.
 * @returns {import("./pull-state.js").PullState | null}
 */
export function stackMemberState(source, target, number, current) {
  return target === number ? current : (listedState(source, target)?.state ?? null);
}

/**
 * A stack member's author for the stack menu's line (mb-x0z1): *own*, the page's author, for
 * the pull request the page shows, and for any other the author the stacks route read with
 * its title from the repository's cached list (pull_stacks_route.py), or null where the
 * list does not hold the member.
 *
 * @param {import("./pull-stacks.js").NativeStack} stack
 * @param {number} at The member's index in `stack.pulls`.
 * @param {{login: string, avatar: string | null} | null} own
 * @returns {{login: string, avatar: string | null} | null}
 */
export function stackMemberAuthor(stack, at, own) {
  if (own !== null) {
    return own;
  }
  const login = stack.authors[at];
  return login ? { login, avatar: stack.avatars[at] ?? null } : null;
}

/**
 * The native stack's compact trigger and lazy, keyboard-navigable member menu. Its words
 * are the shared stack design's (docs/design-system.md, "Stacks"): the trigger is the
 * position badge, the menu's heading is the stack's label, and its members come in
 * `stackMenuOrder`, the order the Pulls tab's stack groups list them in.
 *
 * Every member is one line in one layout (mb-as06): the pull request's state icon, its title,
 * the SDK's `titleNodes` (docs/design-system.md, "Titles"), cut short with the whole title in
 * its tip, and at the line's end its place in the stack in bold, "14/15", a muted dot, its
 * number, and another dot and its author, in a Pulls row's order (mb-pw8t, mb-x0z1). The state
 * is `deps.state`'s, read again each time the menu opens or the page repaints, and the author
 * the stack's (`stackMemberAuthor`), the page's own, `deps.author`'s, for its pull request; a
 * member whose state is not known yet keeps the icon's slot empty, so every member's place
 * starts at one edge, and one whose author is not known has no dot and no author. With
 * `deps.readiness`, each member's line ends with its readiness's glyph, the page's own for its
 * pull request and the server's for each other (row-readiness.js), read again each time the
 * menu opens (`deps.onOpen`) and drawn again as it arrives (`repaint`). The current
 * member is marked by the Pulls list's current-row mark and
 * `aria-current`, not by a check before its icon.
 *
 * A pull request in more than one stack has a trigger for each, and each then names its
 * stack before its position, "300 2/2", as a Pulls row's place names every stack but its
 * own (`named`, and `update`'s): two bare positions told the stacks apart only by their
 * tips. However it opens, by a press, Enter, Space, `↓`, or `↑`, focus lands on the
 * current member, the row marked, as a filter's menu opens on its checked row
 * (docs/design-system.md, "Keys in a Menu"); Escape closes it and gives focus back to the
 * trigger.
 *
 * With `wholeStack`, the menu's first row, **Stack Overview**, opens the stack's own page
 * (`/stack/<n>`, stack-page.js), before the members, in `stackEntries`' order, which an open
 * stack's rows in the Pulls tab take too, and in a member's row grid: the stack's Layers
 * glyph in the icon's slot, and its words where every member's title starts (mb-7cn4).
 * @param {import("./pull-stacks.js").NativeStack} initial
 * @param {number} number
 * @param {{link(number: number): HTMLElement, wholeStack?: (stack: number) => HTMLElement, icon: Element | null, currentTitle: string, titleNodes(title: string): Array<Node | string>, onOpen(): void, named?: boolean, state?(number: number): import("./pull-state.js").PullState | null, author?(): {login: string, avatar: string | null} | null, identity?(login: string, avatar: string | null): HTMLElement, readiness?(number: number): import("./pull-readiness.js").ShownReadiness | null, menus?: MetabrowserMenus}} deps
 */
export function createStackMenu(initial, number, deps) {
  let stack = initial;
  let currentTitle = deps.currentTitle;
  let named = deps.named === true;
  const position = stack.pulls.indexOf(number);
  /** The trigger's position, named by its stack when the pull request is in another too.
   * @param {number} at */
  const shownPosition = (at) =>
    namedStackPosition(stackPosition(at, stack.pulls.length), named ? stack.number : null);
  const count = h("span", { class: "github-pull-stack-position" }, [shownPosition(position)]);
  const menuId = `github-pull-stack-menu-${++stackMenuSerial}`;
  const root = /** @type {HTMLDetailsElement} */ (
    h("details", { class: "github-pull-stack-disclosure" })
  );
  const trigger = h(
    "summary",
    {
      class: "btn github-pull-stack-trigger disclosure-toggle",
      "aria-label": `Navigate ${stackPositionHint(stack, position)}`,
      // The tip says in words the stack and the place the glyph and position show.
      "data-tip-text": stackPositionHint(stack, position),
      "aria-haspopup": "menu",
      "aria-controls": menuId,
      "aria-expanded": "false",
    },
    [
      deps.icon === null
        ? null
        : h("span", { class: "github-pull-stack-icon", "aria-hidden": "true" }, [deps.icon]),
      count,
    ],
  );
  // The menu's rows are all one group, so its heading names the menu itself
  // (docs/design-system.md, "Groups in a Menu"): one name, read once.
  const labelId = `${menuId}-heading`;
  const menu = h("div", {
    class: "menu github-pull-stack-menu",
    id: menuId,
    role: "menu",
    "aria-labelledby": labelId,
  });
  root.append(trigger);
  const listening = new AbortController();
  const signal = listening.signal;
  // It closes as every menu does (docs/design-system.md, "Every Menu Closes Alike").
  const dismissal = deps.menus?.dismissible({
    name: "github-pull-stack-menu",
    trigger,
    inside: (node) => menu.contains(node),
    isOpen: () => root.open,
    close: () => close(),
  });
  /** @type {HTMLElement[]} */
  const links = [];
  /**
   * Each member's row (`stackMemberRow`), which changes only what a repaint changes.
   * @type {Map<number, import("./stack-member-row.js").StackMemberRow>}
   */
  const rows = new Map();
  // The members under the heading that names them and the menu: the host's group
  // look, with no group role, since a menu of one group is named by its heading. The
  // heading is the stack's label, which a Pulls stack group's row is headed by too
  // (docs/design-system.md, "Stacks").
  const label = h("div", { class: "group-heading github-pull-stack-label", id: labelId }, [
    stackLabel(stack.number),
  ]);
  const group = h("div", { class: "menu-group" });
  /** The Stack Overview row, made once, for the stack the menu was made for. It is no member,
   * so it takes none of a member's classes, and the keys move over it as over a member.
   * @type {HTMLElement | null} */
  let whole = null;
  let populated = false;

  // The Stack Overview row is in a member's row grid (github/styles.css,
  // `.github-pull-stack-whole`; mb-7cn4): the stack's Layers glyph in the state icon's slot,
  // as a Pulls stack's row has it, and its words where every member's title starts.
  function wholeRow() {
    if (whole === null && deps.wholeStack) {
      whole = deps.wholeStack(stack.number);
      whole.setAttribute("class", "menu-item github-pull-stack-whole");
      whole.setAttribute("role", "menuitem");
      whole.setAttribute("tabindex", "-1");
      whole.replaceChildren(
        h("span", { class: "github-pull-stack-icon", "aria-hidden": "true" }, [
          deps.icon === null ? null : document.importNode(deps.icon, true),
        ]),
        h("span", { class: "github-pull-row-copy" }, [
          h("span", { class: "github-pull-stack-member-title" }, [STACK_OVERVIEW]),
        ]),
      );
    }
    return whole;
  }

  /**
   * Each drawn member's line, from the stack, `deps.state`, and its author
   * (`stackMemberAuthor`): its title, or the page's own for its pull request, its place,
   * its state, and its author where the menu has an identity to draw it with.
   */
  function updateMembers() {
    for (let at = 0; at < stack.pulls.length; at += 1) {
      const target = stack.pulls[at];
      const row = rows.get(target);
      if (!row) {
        continue;
      }
      row.show({
        number: target,
        place: stackPosition(at, stack.pulls.length),
        title: stack.titles?.[at] || (target === number ? currentTitle : null),
        state: deps.state?.(target) ?? null,
        author:
          deps.identity === undefined
            ? null
            : stackMemberAuthor(stack, at, target === number ? (deps.author?.() ?? null) : null),
        ...(deps.readiness === undefined ? {} : { readiness: deps.readiness(target) }),
      });
    }
  }

  /** @param {boolean} [reorder] */
  function populate(reorder = false) {
    if (populated && !reorder) {
      // Opened again: the members as they are now, a state the Pulls list has learned since.
      updateMembers();
      return;
    }
    const focused = document.activeElement;
    const restore = focused instanceof HTMLElement && menu.contains(focused);
    const scroll = menu.scrollTop;
    const retained = new Set(stack.pulls);
    for (const target of rows.keys()) {
      if (!retained.has(target)) {
        rows.delete(target);
      }
    }
    links.length = 0;
    // The stack's rows in the one order the Pulls tab's open stack has them too
    // (`stackEntries`): the Stack Overview row, where the menu has one, then the members.
    for (const target of stackEntries(stackMenuOrder(stack))) {
      if (target === null) {
        const entry = wholeRow();
        if (entry !== null) {
          links.push(entry);
        }
        continue;
      }
      let row = rows.get(target);
      if (!row) {
        const link = deps.link(target);
        link.setAttribute("class", "menu-item github-pull-stack-member");
        link.setAttribute("role", "menuitem");
        link.setAttribute("tabindex", "-1");
        if (target === number) {
          link.setAttribute("aria-current", "page");
        }
        // Use the same member row as the stack page.
        row = stackMemberRow(link, deps.titleNodes, deps.identity);
        rows.set(target, row);
      }
      links.push(row.link);
    }
    updateMembers();
    group.replaceChildren(label, ...links);
    if (!populated) {
      menu.append(group);
      root.append(menu);
      populated = true;
    }
    if (restore) {
      const target = links.includes(focused)
        ? focused
        : links.find((link) => link.getAttribute("aria-current") === "page");
      target?.focus({ preventScroll: true });
    }
    menu.scrollTop = scroll;
  }

  /** @param {boolean} [focus] */
  function close(focus = false) {
    root.open = false;
    dismissal?.closed();
    trigger.setAttribute("aria-expanded", "false");
    if (focus && trigger.isConnected) {
      trigger.focus({ preventScroll: true });
    }
  }

  /** Bring *link* into the menu's own view, scrolling the menu and never the page: the
   * menu opening is not a reason to move the page under it.
   * @param {HTMLElement} link */
  function reveal(link) {
    const top = link.offsetTop;
    const bottom = top + link.offsetHeight;
    if (top < menu.scrollTop) {
      menu.scrollTop = top;
    } else if (bottom > menu.scrollTop + menu.clientHeight) {
      menu.scrollTop = bottom - menu.clientHeight;
    }
  }

  /** Put focus on the current member, the row the menu opens on, or the first row. */
  function focusCurrent() {
    const target = links.find((link) => link.getAttribute("aria-current") === "page") ?? links[0];
    if (target) {
      target.focus({ preventScroll: true });
      reveal(target);
    }
  }

  root.addEventListener(
    "toggle",
    () => {
      trigger.setAttribute("aria-expanded", String(root.open));
      if (root.open && !signal.aborted) {
        dismissal?.opened();
        populate();
        deps.onOpen();
        // A press opens the menu here, with focus on the trigger; a key that opened it
        // has put focus in it already.
        if (!menu.contains(document.activeElement)) {
          focusCurrent();
        }
      }
    },
    { signal },
  );
  root.addEventListener(
    "keydown",
    (event) => {
      // A key held with Command, Control, or Option is the browser's: Command-R
      // reloads, Command-Left goes back, and Command-Down scrolls to the end.
      if (event.altKey || event.ctrlKey || event.metaKey) {
        return;
      }
      const key = event.key;
      if (event.target === trigger && (key === "Enter" || key === " ")) {
        event.preventDefault();
        event.stopPropagation();
        if (root.open) {
          close();
        } else {
          root.open = true;
          trigger.setAttribute("aria-expanded", "true");
          dismissal?.opened();
          populate();
          deps.onOpen();
          focusCurrent();
        }
        return;
      }
      if (key === "Tab" && root.open) {
        close(true);
        return;
      }
      if (key === " " && links.includes(/** @type {HTMLElement} */ (document.activeElement))) {
        event.preventDefault();
        event.stopPropagation();
        /** @type {HTMLElement} */ (document.activeElement).click();
        return;
      }
      if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(key)) {
        return;
      }
      const at = links.indexOf(/** @type {HTMLElement} */ (document.activeElement));
      // On the trigger, Home and End are left alone, as on a filter's trigger: the arrows
      // open the menu, on its current member, and Home and End move within it.
      if (at < 0 && (key === "Home" || key === "End")) {
        return;
      }
      event.preventDefault();
      event.stopPropagation();
      if (at < 0) {
        root.open = true;
        trigger.setAttribute("aria-expanded", "true");
        dismissal?.opened();
        populate();
        deps.onOpen();
        focusCurrent();
        return;
      }
      const next =
        key === "Home"
          ? 0
          : key === "End"
            ? links.length - 1
            : (at + (key === "ArrowUp" ? -1 : 1) + links.length) % links.length;
      links[next]?.focus({ preventScroll: true });
      links[next]?.scrollIntoView({ block: "nearest" });
    },
    { signal },
  );
  // Run before the member link navigates and can replace this page. Only move
  // focus when it would otherwise remain inside the closed disclosure.
  menu.addEventListener("click", () => close(menu.contains(document.activeElement)), {
    capture: true,
    signal,
  });
  return Object.freeze({
    element: root,
    close,
    /** A title or membership update keeps the menu open and retains surviving link focus.
     * A repaint with neither still draws a member's state anew where it changed, as the
     * page's own does when another actor merges it.
     * @param {import("./pull-stacks.js").NativeStack} next
     * @param {string} title
     * @param {boolean} [nextNamed] Whether the pull request is in another stack too.
     */
    update(next, title, nextNamed = false) {
      if (next === stack && title === currentTitle && nextNamed === named) {
        updateMembers();
        return;
      }
      const reordered =
        stack.pulls.length !== next.pulls.length ||
        stack.pulls.some((target, index) => target !== next.pulls[index]);
      stack = next;
      currentTitle = title;
      named = nextNamed;
      const at = stack.pulls.indexOf(number);
      count.textContent = shownPosition(at);
      trigger.setAttribute("aria-label", `Navigate ${stackPositionHint(stack, at)}`);
      trigger.setAttribute("data-tip-text", stackPositionHint(stack, at));
      if (populated && reordered) {
        populate(true);
      } else {
        updateMembers();
      }
    },
    /** Each drawn member's line drawn again, as a readiness that arrived says it. */
    repaint() {
      if (populated) {
        updateMembers();
      }
    },
    dispose() {
      listening.abort();
      close();
      dismissal?.dispose();
    },
  });
}

/**
 * Give the page's tab links their keys through the SDK's shortcut
 * surface. A key runs `setTab`, the page handle's own path, which moves the address as a
 * click on the link does. The links are kept across paints, so each key lasts until
 * `signal` aborts, as the page's disposal aborts it. Returns one handle per link, in
 * order, or none on a host without the surface.
 *
 * A stack's page gives its tabs the same keys, with its own word for whose tab it is.
 *
 * @param {MetabrowserPublicPluginShortcutsApi | undefined} shortcuts
 * @param {ReadonlyArray<{id: string, link: HTMLElement}>} tabLinks
 * @param {(tab: string) => void} setTab
 * @param {AbortSignal} signal
 * @param {string} [owner] Whose tabs they are, in Help's words.
 * @returns {MetabrowserPublicPluginShortcutHandle[]}
 */
export function attachTabKeys(shortcuts, tabLinks, setTab, signal, owner = "pull request") {
  if (typeof shortcuts?.attach !== "function") {
    return [];
  }
  return tabLinks.flatMap(({ id, link }, index) => {
    const tab = PULL_TABS.find((candidate) => candidate.id === id);
    if (!tab) {
      return [];
    }
    return [
      shortcuts.attach(link, {
        activate: () => setTab(id),
        copy: {
          action: tab.label,
          description: `Show the ${owner}’s ${tab.label} tab.`,
          hint: tab.label,
        },
        group: "view-tabs",
        id: `${owner === "stack" ? "github.stack" : "github.pull"}.tab.${id || "conversation"}`,
        key: tab.key,
        order: 10 + index,
        signal,
      }),
    ];
  });
}

/**
 * Number the header's situational controls, its links and one-off actions, through the
 * SDK's shortcut surface: each takes 1 to 9 from its place on screen, as the shell's
 * numbered controls do, so nothing here picks a digit (docs/design-system.md, "Keyboard
 * Shortcuts"). *held* maps what a control does, such as `remedy`, to its handle and the
 * action it runs now. Each paint passes every control it shows, and each runs the action
 * that paint gave it: a control the header kept is the same element, which keeps its
 * number; one the header built again because what it shows changed moves its number to
 * the new element; one no longer shown lets its number go, and one shown for the first
 * time takes one. Each lasts until *signal* aborts, as the page's disposal aborts it.
 *
 * @param {MetabrowserPublicPluginShortcutsApi | undefined} shortcuts
 * @param {Map<string, {handle: MetabrowserPublicPluginShortcutHandle, run: () => unknown}>} held
 * @param {ReadonlyMap<string, {element: HTMLElement, run: () => unknown}>} controls
 * @param {AbortSignal} signal
 */
export function numberHeaderControls(shortcuts, held, controls, signal) {
  if (typeof shortcuts?.attach !== "function") {
    return;
  }
  for (const [name, entry] of held) {
    if (!controls.has(name)) {
      entry.handle.detach();
      held.delete(name);
    }
  }
  for (const [name, control] of controls) {
    const entry = held.get(name);
    if (entry) {
      entry.run = control.run;
      entry.handle.retarget(control.element);
      continue;
    }
    /** @type {{handle: MetabrowserPublicPluginShortcutHandle, run: () => unknown}} */
    const next = {
      handle: shortcuts.attach(control.element, {
        activate: () => next.run(),
        id: `github.pull.header.${name}`,
        numbered: true,
        signal,
      }),
      run: control.run,
    };
    held.set(name, next);
  }
}

/**
 * The dot between the Checks summary's counts, "3 success · 1 failure": muted and hidden
 * from a screen reader, which is told a comma in its place.
 */
const CHECKS_SEPARATOR = Object.freeze({ separator: "·", spoken: ", " });

/**
 * Check whether *el* carries CSS class *name* across real DOM and minimal fake-DOM test nodes.
 *
 * @param {Element} el
 * @param {string} name
 */
function hasClass(el, name) {
  if (typeof el.classList?.contains === "function") {
    return el.classList.contains(name);
  }
  const classes = /** @type {{ classes?: Set<string> }} */ (/** @type {unknown} */ (el)).classes;
  if (classes instanceof Set) {
    return classes.has(name);
  }
  return typeof el.className === "string" && el.className.split(/\s+/).includes(name);
}

/**
 * Apply active or suspended state to a sibling sub-tab host in-flow without flipping `position`.
 *
 * @param {HTMLElement} host
 * @param {"active" | "suspended"} state
 */
export function setSubTabHostState(host, state) {
  const suspended = state === "suspended";
  host.setAttribute("data-subtab-state", state);
  if (host.dataset && host.dataset.subtabState !== state) {
    host.dataset.subtabState = state;
  }
  if (suspended) {
    host.setAttribute("inert", "");
    host.setAttribute("aria-hidden", "true");
  } else {
    host.removeAttribute("inert");
    host.removeAttribute("aria-hidden");
  }
  try {
    host.inert = suspended;
  } catch {
    // Browserless test elements may expose a getter-only `inert` reflecting attributes.
  }
}

/**
 * Mount the page into *container*. Browser only.
 *
 * @param {HTMLElement} container
 * @param {MetabrowserPublicRenderContext} ctx
 * @param {MetabrowserPublicSdk} mb
 */
export function mountPullPage(container, ctx, mb) {
  const warmup = /** @type {{
    registerWarmup?: (
      tier: "T1" | "T2" | "T3",
      id: string,
      fn: (ctx: {signal: AbortSignal, generation: number}) => void | Promise<unknown>,
      options?: {priority?: number, scope?: string, signal?: AbortSignal, timeoutMs?: number},
    ) => () => void,
    pauseForNavigation?: (reason?: string) => number,
    resumeWhenIdle?: () => void,
    generation?: () => number,
    cancelScope?: (scope: string) => void,
  } | null | undefined} */ (/** @type {any} */ (mb)?.warmup);
  const mountWarmupGen = warmup?.generation?.();
  /** @param {number | undefined} pauseGen */
  const resumeWarmupIfCurrent = (pauseGen) => {
    if (
      typeof warmup?.resumeWhenIdle === "function" &&
      (pauseGen === undefined ||
        typeof warmup?.generation !== "function" ||
        warmup.generation() === pauseGen)
    ) {
      warmup.resumeWhenIdle();
    }
  };
  const requests = createOperationalRequests(mb.errors);
  // Page-lifetime abort controller, aborted ONLY on terminal `dispose()` (or legacy
  // `cancelPending()`). Active-session listeners and shortcuts attach to `sessionAbort`,
  // which is aborted on `suspend()` and recreated on `resume()`.
  const listening = new AbortController();
  let sessionAbort = new AbortController();
  let pageSuspended = false;
  let disposed = false;
  let cancelled = false;
  const number = typeof ctx.number === "number" ? ctx.number : 0;
  const checkoutPin = window.METABROWSER_SOURCE_CHECKOUT?.working_tree === false;
  const open = typeof ctx.open === "function" ? ctx.open : () => {};
  container.classList.add("github-pull");
  // The shared page header's lines follow the 5-tier hierarchy (docs/design-system.md,
  // "Page Headers"): Title -> Who & when (`meta`) -> Badges & labels (`labels`) ->
  // Branches & browsing (`branches`) -> Details of the change (`size`, `summary`).
  const {
    header,
    meta,
    labels: { row: labelsRow, list: labelList },
    branches: branchesRow,
    status,
    comments: commentsRow,
    size: sizeRow,
    summary: summaryRow,
  } = pageHeaderParts();
  const { row: stateRow, primary: statePrimary, details: stateDetails } = meta;
  const body = h("div", { class: "github-pull-body github-pull-body-tabbed" });
  // The header's box is decided at first paint: every tier is held at its row envelope so
  // nothing that arrives later—a stack chip, a label's color, an age tick, or a rate limit's
  // hold—moves the tab bar or rows below it. Because Tier 3 (`labelsRow`) always carries the
  // state badge (plus readiness when open and any GitHub labels), even an unlabelled pull
  // request keeps that row on landing with zero layout shift. Only the status line comes and
  // goes for a failure, a message, or an offer (`mb-ne91`).
  // Stack buttons live on line 1 in `.github-pull-title-row` immediately beside the View on
  // GitHub split button, matching its 24 px height (`--view-header-counterpart-height`) and
  // 16 px icon (`--counterpart-icon-size`, `mb-wzpf`). Hidden when the PR is not in a stack so
  // non-stacked PRs leave zero dead gap before View on GitHub; Tier 2 (`stateRow`) holds a
  // zero-width `metaStrut` mirroring `issue-page.js` so its row envelope never shifts.
  const metaStrut = rowStrut();
  const stackColumn = h("div", { class: "github-pull-stacks", hidden: "" });
  const stateSlot = h("span", { class: "github-pull-state-slot" });
  // An open pull request's readiness follows its state's badge in Tier 3 (`paintReadiness`),
  // sized naturally to its own label and glyph. A closed or merged pull request, and a page
  // with no readiness yet, has no slot.
  const readinessSlot = h("span", { class: "github-pull-readiness-slot" });
  // Keep the author's line in place while the first record is coming. The existing
  // freshness line remains available for the age and connectivity notices.
  const authorPending = mb.createLoadingProgress("missing", "Loading the pull request");
  authorPending.classList.add("github-pull-author-pending");
  const refreshProgress = mb.createLoadingProgress("updating", "Refreshing pull request");
  const checksListingPending = mb.createLoadingProgress("missing", "Reading checks");
  const changesPendingNode = mb.createLoadingProgress("missing", "Fetching changes");
  changesPendingNode.classList.add("github-pull-changes-pending");
  // The navigation's Refresh button reports the completed fetch.
  // Tier 4 (`branchesRow`) holds `<head> → <base>` on the left and `Browse code` on the right.
  // The pull request's Diff summary, the header's last row, above the tabs and on every one
  // of them (mb-pb35): its header the change set's file and line totals, its tree the
  // changed files. Its row is held from first paint, so the summary arriving with the
  // comparison moves nothing (`summaryRow`).
  // While the page waits for the comparison its summary is drawn from, the row holds the
  // shell's pending placeholder (`summaryPlaceholders`).
  const { summary: summaryPending, size: sizePending } = summaryPlaceholders();
  // The change set's size line, the header's line above its Diff summary
  // (docs/design-system.md, "Change Size Line"): "2 commits · 36 files changed · 1.8 MB
  // compressed (6.2 MB raw diff)". It is there whenever the summary's row is, holding the
  // same pending placeholder while the summary waits, so neither row moves the tabs
  // (`sizeRow`). Slow summary waits report into `/api/event-log` and surface in the Cloud
  // Status popover rather than injecting an inline late banner.
  header.append(stateRow);
  // The status line: what the page has to say beyond the note, a failure and its remedy, a
  // message, and the offers, one of the header's metadata lines, a line tall as the author's
  // row is, there only while it has something to say. Its controls are text actions, a line
  // tall (mb-2u08). The row of ages is a stack chip's height (mb-646g). It is `status`.
  let stackIndex = createStackIndex(null);
  /** @type {import("./pull-stacks.js").StackIdentity | null} */
  let stackIdentity = null;
  let stackKey = "";
  let preferredStack = 0;
  /** The state the page shows, which its stack menus give its own member: the header's.
   * @type {import("./pull-state.js").PullState | null} */
  let stackPullState = null;
  /** The author the page shows, which its stack menus give its own member (mb-x0z1).
   * @type {{login: string, avatar: string | null} | null} */
  let stackPullAuthor = null;
  /** The readiness the page shows, which its stack menus give its own member (mb-3n21).
   * @type {import("./pull-readiness.js").ShownReadiness | null} */
  let stackPullReadiness = null;
  /** @type {Map<number, ReturnType<typeof createStackMenu>>} */
  const stackMenus = new Map();
  // Each other member's readiness in the stack menus (row-readiness.js): read for a menu's
  // members as it opens, from the cache alone, when the browser is idle, and kept for the
  // document with what the Pulls tab read, so a member the list drew draws its glyph at once.
  // An SDK without `whenIdle` reads none, and its menus draw no readiness.
  /** @type {ReturnType<typeof createRowReadiness> | null} */
  let stackReadiness = null;
  function createStackReadiness() {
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
      changed() {
        for (const menu of stackMenus.values()) {
          menu.repaint();
        }
      },
    });
  }
  /**
   * A member as the stack menus' readiness reads it: its number, and the state the Pulls list
   * last said, with no head, which the menus do not know.
   * @param {number} target
   * @returns {import("./row-readiness.js").ReadinessRow}
   */
  const memberReadinessRow = (target) => ({
    number: target,
    head: null,
    state: listedState(stackIdentity?.source ?? null, target)?.state ?? null,
  });
  const live = h("span", { class: "sr-only", "aria-live": "polite" });
  const railSlot = h("div", { class: "github-rail-slot page-reading-column", hidden: "" });
  body.classList.add("github-detail-main");
  const detailLayout = h("div", { class: "github-detail-layout" }, [body, railSlot]);
  const eyebrow = detailEyebrow({ entity: "pull", mb, signal: listening.signal });
  // Follow the reading column at every width; Files changed keeps the full pane.
  const tabBar = h("div", { class: "tab-bar", role: "tablist", "aria-label": "Pull request" });
  const tabColumn = h("div", { class: "page-reading-column" }, [tabBar]);
  container.replaceChildren(eyebrow.element, header, detailLayout, live);

  /** @type {PullEnvelope | null} */
  let latestEnvelope = null;
  let pendingConversationScroll = false;
  let inSetTab = false;
  /** @type {number | null} */
  let knownFilesCount = null;
  /** @type {PullModel | null} */
  let shown = null;
  /** The conversation actually drawn, while a replacement may still await Markdown.
   * @type {PullModel | null} */
  let drawnConversation = null;
  let bodyKey = "";
  let settledReady = false;
  /** @type {() => void} */
  let resolveReady = () => {};
  const ready = new Promise((resolve) => {
    resolveReady = () => {
      if (!settledReady) {
        settledReady = true;
        resumeWarmupIfCurrent(mountWarmupGen);
      }
      resolve(undefined);
    };
  });
  /** The record or core preview the conversation last asked for Markdown from. @type {string | null} */
  let markdownRevision = null;
  /** @type {Map<string, HTMLElement>} */
  const texts = new Map();
  /** The text each text element shows, which its Markdown must be of. @type {WeakMap<Element, string>} */
  const textOf = new WeakMap();
  /**
   * Why a text shows plain, by part, while that text is the one shown: a text element
   * rebuilt on the same record is not asked for its Markdown again, so it says why from
   * here, and a render that arrives later takes the note away.
   *
   * @type {Map<string, {text: string, note: string}>}
   */
  const refusedNotes = new Map();
  /** The conversation's sections as last painted, by what each shows. @type {Map<string, HTMLElement>} */
  let sections = new Map();
  /**
   * `fresh` while the task that painted the discussion runs: commits placed then are part
   * of its first paint, and any placed later only follow what is painted.
   *
   * @type {{description: HTMLElement, cards: Map<string, {node: HTMLElement, pending: boolean}>,
   *   inserts: Map<string, HTMLElement>, projection: TimelineProjection | null, fresh: boolean} | null}
   */
  let discussion = null;
  /**
   * The conversation's first paint of a full record, waiting at most `DESCRIPTION_HOLD_MS` for
   * the Markdown of the texts it shows. Spent once a page. Two ways, by what the body showed:
   *
   * - `hidden`, over nothing or the loading blocks: the conversation is painted and laid out
   *   out of sight, and waits for every text that is plain and on its first screen, measured
   *   from the page's own top (`parts`, all it waited for). Its kept renders are already
   *   final. A text whose Markdown cannot come is `failed` and waits no longer. The header
   *   paints the record at once, so the title shows without waiting; loading blocks that had
   *   shown stay over the body (`cover`) until it shows, so it never blinks empty.
   * - `delayed`, over a core preview: the preview stays as it is, and the full record paints
   *   once its description's Markdown can be inserted with it (`text`), or `plain` can.
   *
   * @type {{
   *   mode: "hidden" | "delayed",
   *   text: string,
   *   plain: boolean,
   *   parts: Set<string>,
   *   failed: Set<string>,
   *   cover: HTMLElement | null,
   *   since: number,
   *   timer: ReturnType<typeof window.setTimeout>,
   * } | null}
   */
  let firstPaint = null;
  let firstPaintSpent = false;
  /** What the body last painted: another tab's content is never held on screen. */
  /** @type {"none" | "loading" | "conversation" | "commits" | "checks" | "files" | "guided"} */
  let bodyShows = "none";
  /**
   * The Guided Review tab while it shows: the guide's view once its module loads, and the
   * description that introduces it.
   *
   * @typedef {{view: ReturnType<typeof import("./guided-review.js").mountGuidedReview> | null,
   *   introduction: {node: HTMLElement, key: string | null, block: HTMLElement | null}}} GuidedMount
   */
  /** @type {GuidedMount | null} */
  let guided = null;
  let active = false;
  /** @type {{revision: string, source: string, projection: TimelineProjection | null,
   *   etag: string | null, settled: boolean, cacheChecked: boolean, refreshRequested: boolean,
   *   retryPending: boolean, transientRetrySpent: boolean, polling: boolean, pollAttempts: number,
   *   heldUntil: number | null, heldMs: number,
   *   read: {kind: "cache" | "refresh" | "poll", abort: AbortController} | null} | null} */
  let commitTimeline = null;
  // The allowlist a text's Markdown passes through before it is inserted, and what its links
  // open (`inertProse`); a text stays plain if the allowlist cannot load, and keeps its
  // links as github.com links if the second cannot. A page with no repository identity asks
  // for no resolver, which it would answer with none.
  /** The resolver the page's texts' links are read with (`linkText`), the loader's answer. */
  let repositoryLinks = repositoryLinksAnswer ?? null;
  const repositoryLinksReady = (
    mb.repository ? mb.loadRepositoryLinks() : Promise.resolve(null)
  ).then((links) => {
    repositoryLinksAnswer = links;
    if (links !== repositoryLinks) {
      // A text inserted with an earlier page's answer reads its links again with this one.
      repositoryLinks = links;
      textsLinkedFor = "";
      relinkTexts();
    }
  });
  /** @type {Promise<MetabrowserInertHtmlRuntime | null>} */
  const inertReady = Promise.all([mb.ensureAsset("inert-html"), repositoryLinksReady])
    .then(() => window.MetabrowserInertHtml ?? null)
    .catch(() => null);
  /**
   * 6 independent sibling sub-tab slots inside `body`, lazily created on first activation
   * and suspended in-flow via `data-subtab-state="suspended"` so switching tabs preserves
   * mounted DOM trees with 0 rebuild when `!slot.dirty`.
   *
   * @typedef {"guided" | "conversation" | "commits" | "docs" | "files" | "checks"} PullSubTabId
   * @typedef {{
   *   id: PullSubTabId,
   *   host: HTMLElement,
   *   mounted: boolean,
   *   dirty: boolean,
   *   suspended: boolean,
   *   themeDirty: boolean,
   *   renderedKey: string | null,
   *   handle: { suspend?: () => void, resume?: () => void, dispose?: () => void } | null,
   * }} PullSubTabSlot
   */
  /** @type {Map<PullSubTabId, PullSubTabSlot>} */
  const subTabSlots = new Map();
  /** @type {PullSubTabId | null} */
  let activeSubTabId = null;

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

  /** @param {Element} host */
  function refreshMathIn(host) {
    if (
      typeof host.querySelector === "function" &&
      host.querySelector(".kpress-math-render") === null
    ) {
      return;
    }
    if (typeof mb.kpressInitMath === "function") {
      void mb.kpressInitMath(host, { force: true });
      return;
    }
    const kpressMath =
      /** @type {{ kpressInitMath?: (el: Element, opts?: { force?: boolean }) => void }} */ (window)
        .kpressInitMath;
    if (typeof kpressMath === "function") {
      kpressMath(host, { force: true });
    }
  }

  /** @param {PullSubTabSlot} slot */
  function refreshSubTabTheme(slot) {
    for (const [element, entry] of [...textDiagrams.entries()]) {
      if (hostContains(slot.host, element)) {
        drawTextDiagrams(element, entry.article);
      }
    }
    refreshMathIn(slot.host);
  }

  /** @param {string} tab @returns {PullSubTabId} */
  function subTabIdFor(tab) {
    if (
      tab === "guided" ||
      tab === "commits" ||
      tab === "docs" ||
      tab === "files" ||
      tab === "checks"
    ) {
      return tab;
    }
    return "conversation";
  }

  /** @returns {PullSubTabSlot | null} */
  function activeSubTabSlot() {
    return activeSubTabId === null ? null : (subTabSlots.get(activeSubTabId) ?? null);
  }

  /** @param {PullSubTabId} id @returns {PullSubTabSlot} */
  function ensureSubTabSlot(id) {
    let slot = subTabSlots.get(id);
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
      renderedKey: null,
      handle: null,
    };
    subTabSlots.set(id, slot);
    return slot;
  }

  /**
   * Separate `docs` and `files` diff state so switching Docs ↔ Changes preserves BOTH
   * mounted diff DOM trees without singleton handle collisions.
   *
   * @typedef {{
   *   for: (ShownComparison & {branch?: {ref: string | null} | null}) | null,
   *   handle: {
   *     cancelPending?: () => void,
   *     dispose?: () => void,
   *     suspend?: () => void,
   *     resume?: () => void,
   *     scrollToFile?: (path: string) => import("../diff/diff-view.js").FileJump,
   *     fileForPath?: (path: string) => import("../diff/diff-view.js").FileLookup,
   *     currentFile?: () => Extract<import("../diff/diff-view.js").FileLookup, {kind: "file"}> | null,
   *     pathForSection?: (section: Element) => string | null,
   *     sectionForPath?: (path: string) => Element | null,
   *     onCurrentFile?: (listener: (file: Extract<import("../diff/diff-view.js").FileLookup, {kind: "file"}> | null) => void) => () => void,
   *   } | null,
   *   host: HTMLElement | null,
   *   mounted: Promise<void>,
   *   claim: number,
   *   renderAbort: AbortController | null,
   * }} DiffSlotState
   */
  /** @type {{ docs: DiffSlotState, files: DiffSlotState }} */
  const diffSlots = {
    docs: {
      for: null,
      handle: null,
      host: null,
      mounted: Promise.resolve(),
      claim: 0,
      renderAbort: null,
    },
    files: {
      for: null,
      handle: null,
      host: null,
      mounted: Promise.resolve(),
      claim: 0,
      renderAbort: null,
    },
  };

  /** @returns {DiffSlotState | null} */
  function activeDiffSlot() {
    if (activeSubTabId === "docs") {
      return diffSlots.docs;
    }
    if (activeSubTabId === "files") {
      return diffSlots.files;
    }
    return null;
  }

  /** The comparison asked whether it changes a document (`askDocs`), and what it said. */
  let docsFor = "";
  /** @type {boolean | null} */
  let docsChanged = null;
  /** @type {AbortController | null} */
  let docsAsking = null;
  /**
   * The File type choice of Changes, null for every type: the page's, kept while the reader
   * is on another tab and given to each mount (the diff plugin's `ctx.types`).
   *
   * @type {Array<string> | null}
   */
  let diffTypes = null;
  /** @type {Set<(file: Extract<import("../diff/diff-view.js").FileLookup, {kind: "file"}> | null) => void>} */
  const currentFileListeners = new Set();
  /** @type {(() => void) | null} */
  let unwatchCurrentFile = null;
  /** @type {number | null} */
  let currentFileFrame = null;
  /** @type {ReturnType<typeof window.setTimeout> | null} */
  let currentFileTimer = null;
  let currentFileGeneration = 0;

  function cancelCurrentFileBridge() {
    currentFileGeneration += 1;
    if (currentFileFrame !== null) {
      window.cancelAnimationFrame(currentFileFrame);
      currentFileFrame = null;
    }
    if (currentFileTimer !== null) {
      window.clearTimeout(currentFileTimer);
      currentFileTimer = null;
    }
  }

  /**
   * The diff subscription immediately measures its current file. Let the mounted bars
   * paint first, so that read does not force their layout into the mounting task. The
   * page's explicit currentFile/onCurrentFile calls retain their immediate snapshot.
   *
   * @param {"docs" | "files"} which
   * @param {HTMLElement} host
   * @param {DiffSlotState["handle"]} handle
   */
  function watchCurrentFileAfterPaint(which, host, handle) {
    cancelCurrentFileBridge();
    const generation = currentFileGeneration;
    const owns = () =>
      generation === currentFileGeneration &&
      !pageSuspended &&
      !listening.signal.aborted &&
      activeSubTabId === which &&
      diffSlots[which].host === host &&
      diffSlots[which].handle === handle;
    const subscribe = () => {
      if (!owns()) {
        return;
      }
      const unwatch =
        handle?.onCurrentFile?.((file) => {
          if (owns()) {
            reportCurrentFile(file);
          }
        }) ?? null;
      if (owns()) {
        unwatchCurrentFile = unwatch;
      } else {
        unwatch?.();
      }
    };
    if (typeof window.requestAnimationFrame === "function") {
      currentFileFrame = window.requestAnimationFrame(() => {
        if (!owns()) {
          return;
        }
        currentFileFrame = window.requestAnimationFrame(() => {
          if (owns()) {
            currentFileFrame = null;
            subscribe();
          }
        });
      });
    } else {
      // No animation frames in a nonvisual host. Readiness never waits for this task.
      currentFileTimer = window.setTimeout(() => {
        if (owns()) {
          currentFileTimer = null;
          subscribe();
        }
      }, 0);
    }
  }
  /** @type {string | null} */
  let reportedFileId = null;
  /** @param {Extract<import("../diff/diff-view.js").FileLookup, {kind: "file"}> | null} file */
  function reportCurrentFile(file) {
    const id = file?.fileId ?? null;
    if (id === reportedFileId) {
      return;
    }
    reportedFileId = id;
    for (const listener of currentFileListeners) {
      listener(file);
    }
    // The shell's listener moved the address to the file; the button follows it.
    followCounterpart();
  }
  /** The mounted diff's answer, without asking it to render anything. */
  function currentDiffFile() {
    if (pageSuspended) {
      return null;
    }
    return activeDiffSlot()?.handle?.currentFile?.() ?? null;
  }
  const pane = /** @type {HTMLElement | null} */ (container.closest("[data-kpress-viewport]"));
  // Rooted in the pane that scrolls, which the shell marks. With no root the root is the
  // window, and a margin on it does nothing here: a text past the pane's edge is clipped
  // by the pane on its way to the window, before the window's margin is applied.
  const observer =
    typeof IntersectionObserver === "function"
      ? new IntersectionObserver(
          (entries) => {
            for (const entry of entries) {
              const part = entry.isIntersecting ? entry.target.getAttribute("data-part") : null;
              const value = textOf.get(entry.target);
              if (part !== null && value !== undefined) {
                observer?.unobserve(entry.target);
                controller.requestMarkdown(part, value);
                showPending(/** @type {HTMLElement} */ (entry.target), part, value);
              }
            }
          },
          { root: pane, rootMargin: MARKDOWN_AHEAD },
        )
      : null;

  /**
   * An age, the one this page and a stack's page draw (`pullAge`).
   *
   * @param {string} iso
   * @param {{label: string, iso: string} | null} [also]
   */
  const age = (iso, also = null) => pullAge(mb, iso, also);

  /**
   * A check's action. A GitHub destination is the quiet GitHub action, its mark leading;
   * the check's own site is an ordinary link, so it never reads as the description after
   * it. The accessible name adds the check's, so a list of links tells the rows apart.
   *
   * @param {CheckAction} action
   */
  const checkLink = (action) => {
    const github = action.kind !== "external";
    const link = outside(
      mb,
      action.href,
      "",
      [action.label],
      github ? "github-pull-external-action" : "",
    );
    link.setAttribute("aria-label", action.name);
    return github ? mb.decorateExternalLink(link, { icon: "github" }) : link;
  };

  /** The text elements a section being built makes, which it keeps with it. @type {HTMLElement[] | null} */
  let collecting = null;
  /** @type {WeakMap<Element, HTMLElement[]>} */
  const sectionTexts = new WeakMap();

  /**
   * A text of the pull request: its Markdown when a render of this very text is kept and can
   * be inserted now, and otherwise plain until its Markdown arrives. The conversation asks
   * for what is still plain once its sections are placed.
   *
   * @param {string} part
   * @param {string} value
   * @param {boolean} truncated
   */
  function textBlock(part, value, truncated) {
    // A message about the content, so sans under either reading font: the host's chrome
    // prose (docs/design-system.md, "Serif Is for Documents").
    const element = h("div", { class: "github-pull-text chrome-prose", "data-part": part });
    if (value.trim() === "") {
      element.append(
        h("p", { class: "github-pull-empty" }, [
          part === "body" ? "No description provided." : "No text.",
        ]),
      );
      return element;
    }
    textOf.set(element, value);
    collecting?.push(element);
    const kept = controller.renderedFor(part, value);
    const inert = insertableNow(kept) ? window.MetabrowserInertHtml : undefined;
    if (kept !== null && inert !== undefined) {
      element.append(kpressHost(inert, kept, element));
    } else {
      element.append(h("div", { class: "github-pull-plain" }, [value]));
      const refused = refusedNotes.get(part);
      if (refused?.text === value) {
        element.append(refusalNotice(refused.note));
      }
      showPending(element, part, value);
    }
    if (truncated) {
      element.append(notice("warning", ["This text was cut; the rest is on GitHub."]));
    }
    return element;
  }

  /**
   * Ask for the Markdown of the texts still plain: the description and the texts within
   * `MARKDOWN_AHEAD` of the view now, and the rest as they near it. The observer reports only
   * after the frame paints, so a text in view it asked for would show its source for a frame
   * first: a record's comments when it follows a core preview, whose first paint is spent.
   * Those are asked for here and marked pending before the frame. A hidden first paint asks
   * for its own first screen (`settleFirstPaint`), laid out where it will show.
   *
   * @param {HTMLElement[]} elements
   */
  function askForTexts(elements) {
    /** @type {[string, string, HTMLElement][]} */
    const plain = [];
    for (const element of elements) {
      const part = element.getAttribute("data-part");
      const value = textOf.get(element);
      if (part === null || value === undefined) {
        continue;
      }
      texts.set(part, element);
      if (element.querySelector(":scope > .github-pull-plain") !== null) {
        plain.push([part, value, element]);
      }
    }
    // Every box is read before any text is marked, so the layout is taken once.
    const now =
      observer === null || firstPaint?.mode === "hidden"
        ? null
        : plain.map(([part, , element]) => part !== "body" && nearViewNow(element));
    plain.forEach(([part, value, element], index) => {
      if (part === "body" || observer === null || now?.[index] === true) {
        controller.requestMarkdown(part, value);
        showPending(element, part, value);
      } else {
        observer.observe(element);
      }
    });
  }

  /**
   * Whether *element* is within `MARKDOWN_AHEAD` of the pane's view now, one view's height
   * above or below it, where the observer would find it after this frame. Not laid out, it
   * is not: the observer asks once it shows.
   *
   * @param {HTMLElement} element
   */
  function nearViewNow(element) {
    const box = boxOf(element);
    if (box === null || (box.width === 0 && box.height === 0)) {
      return false;
    }
    const top = (pane === null ? null : boxOf(pane))?.top ?? 0;
    const height = pane?.clientHeight || window.innerHeight || 0;
    return height > 0 && box.bottom > top - height && box.top < top + 2 * height;
  }

  /**
   * Renders answered and waiting to be inserted, for the allowlist and KPress's stylesheets,
   * by part, with the text each renders.
   *
   * @type {Map<string, string>}
   */
  const inserting = new Map();

  /**
   * Show a plain text as the placeholder while its Markdown is on its way: asked and not yet
   * answered, or answered and waiting to be inserted. Its source keeps its box out of sight
   * (`.github-pull-plain-pending`), so a text's first sight is its render; the source shows
   * only once its Markdown will not come, with the notice that says why. A text not asked for
   * yet, past `MARKDOWN_AHEAD` below the view, stays plain, so find-in-page reaches it.
   *
   * @param {HTMLElement} element
   * @param {string} part
   * @param {string} value
   */
  function showPending(element, part, value) {
    const plain = element.querySelector(":scope > .github-pull-plain");
    if (plain !== null && textOf.get(element) === value) {
      // A text already refused shows its source and says why while it is asked again, rather
      // than turn back into a placeholder under that line.
      plain.classList.toggle(
        "github-pull-plain-pending",
        refusedNotes.get(part)?.text !== value &&
          (controller.pending(part, value) || inserting.get(part) === value),
      );
    }
    textsChanged();
  }

  /** Tell each wait on texts (`textsSettled`) that one may have stopped waiting. */
  function textsChanged() {
    for (const check of [...pendingWatchers]) {
      check();
    }
  }

  /**
   * What waits for texts to stop waiting for their Markdown (`textsSettled`), told each time
   * one may have (`textsChanged`): as `showPending` marks a text, as a render replaces one
   * (`renderMarkdown`), or when the page is disposed.
   *
   * @type {Set<() => void>}
   */
  const pendingWatchers = new Set();

  /** @param {string} part */
  function showPendingPart(part) {
    const element = texts.get(part);
    const value = element === undefined ? undefined : textOf.get(element);
    if (element !== undefined && value !== undefined) {
      showPending(element, part, value);
    }
  }

  /** KPress's stylesheets, once. A text stays readable under the shell's if they fail. */
  /** @type {Promise<void> | null} */
  let documentStyles = null;

  /**
   * Load KPress's stylesheets for the page's texts, once, from the manifest a route answers
   * with: the Markdown route's for a description or comment, the guide's for Guided Review. Both
   * are `kpress_adapter.document_stylesheets`, so no text chooses what the page loads.
   *
   * @param {Parameters<MetabrowserPublicSdk["loadKpressAssets"]>[0]} assets
   * @returns {Promise<void>}
   */
  function textStyles(assets) {
    if (documentStyles === null) {
      // Only a load that succeeded lets later pages insert kept renders without asking again.
      documentStyles = mb.loadKpressAssets(assets).then(
        () => {
          kpressStylesSettled = true;
        },
        (error) => {
          console.warn("metabrowser github: the text styles did not load", error);
        },
      );
    }
    return documentStyles;
  }

  /**
   * Whether *rendered* can be inserted in this task: the allowlist and the stylesheets an
   * earlier render loaded are in place, so it is final when it first shows.
   *
   * @param {Record<string, any> | null} rendered
   * @returns {boolean}
   */
  function insertableNow(rendered) {
    return (
      rendered !== null &&
      kpressStylesSettled &&
      repositoryLinksAnswer !== undefined &&
      window.MetabrowserInertHtml !== undefined
    );
  }

  /**
   * KPress's Markdown HTML, reduced to the allowlist on the server; GitHub's own body_html is
   * never used, and no KPress script is loaded for it but the diagram modules a Mermaid block
   * asks for (`drawTextDiagrams`). static/inert-html.js parses it into an inert template and
   * inserts only nodes rebuilt from the same allowlist, links made absolute against the pull
   * request. The article and the classes on its tables and code blocks are the page's own.
   *
   * @param {MetabrowserInertHtmlRuntime} inert
   * @param {Record<string, any>} rendered
   * @param {Element} element The text element the host goes in.
   */
  function kpressHost(inert, rendered, element) {
    const article = h("article", { class: "kpress kpress-inert" }, [
      inertProse(inert, String(rendered.html)),
    ]);
    drawTextDiagrams(element, article);
    return h("div", { class: "metabrowser-kpress-host" }, [article]);
  }

  /**
   * A text's inert HTML in KPress's prose element, as `kpressHost` sets a description's and
   * Guided Review sets a note's (`DrawProse` in guided-review.js): rebuilt from the allowlist,
   * links absolute against the pull request, then each link into the repository opening its
   * page here (static/repository-links.js). A path-relative reference, which github.com
   * resolves under the pull request's page, names the head's file: in place at the served
   * head, in Changes for a file the comparison changes, and on github.com otherwise
   * (`textReading`).
   *
   * @param {MetabrowserInertHtmlRuntime} inert
   * @param {string} html
   */
  function inertProse(inert, html) {
    const prose = inert.kpressProse(
      inert.sanitizeHtml(html, shown?.pull?.htmlUrl ?? "https://github.com/", true),
      document,
    );
    textProses.add(prose);
    linkText(prose, textReading().text);
    return prose;
  }

  /**
   * The prose elements `inertProse` made, which `relinkTexts` reads again: a weak set, so a
   * text the page lets go is not held by it.
   *
   * @type {WeakSet<Element>}
   */
  const textProses = new WeakSet();
  /**
   * The paths the comparison the page shows changes, by that comparison's key, once a read
   * of all of it is in hand (`learnChangedPaths`), or null before.
   *
   * @type {{key: string, paths: ReadonlySet<string>} | null}
   */
  let changedFiles = null;
  /** What the drawn texts' links were last read with (`textReading`'s key). */
  let textsLinkedFor = "";
  let textViewsOpen = !window.MetabrowserSourcePinGuard?.hasChanged();

  /**
   * What a text of this pull request describes, for its links (static/repository-links.js),
   * and its key: the head of the comparison the page shows, or the record's head before it
   * names one, and the paths that comparison changes once they are read, so a path-relative
   * link to a changed file opens it in Changes. One comparison names both, so a link never
   * pairs one head with another comparison's files.
   *
   * @returns {{text: MetabrowserRepositoryTextContext, key: string}}
   */
  function textReading() {
    const comparison = shown?.comparison ?? null;
    if (comparison === null) {
      const head = shown?.pull?.headSha || null;
      return { text: { head }, key: JSON.stringify([head, null]) };
    }
    const key = comparisonKey(comparison);
    return changedFiles !== null && changedFiles.key === key
      ? {
          text: {
            head: comparison.right,
            changes: { number, stack: false, files: changedFiles.paths },
          },
          key: JSON.stringify([comparison.right, key]),
        }
      : { text: { head: comparison.right }, key: JSON.stringify([comparison.right, null]) };
  }

  /**
   * Make *prose*'s links open what *text* says they open, and mark each outside link. Only
   * this sanitized message is visited. Authored SVG and state attributes have already been
   * discarded; known state comes from our record. Each link that opens here has its link
   * card, registered with *prose*, the text's own element, which `unlinkTexts` puts away
   * when the page lets the text go.
   *
   * @param {Element} prose
   * @param {MetabrowserRepositoryTextContext} text
   */
  function linkText(prose, text) {
    repositoryLinks?.enhance(prose, mb, { text, open: openTextRoute, views: textViewsOpen });
    for (const anchor of prose.querySelectorAll("a[href]")) {
      decoratePullLink(/** @type {HTMLElement} */ (anchor), shown?.pull ?? null, mb);
    }
  }

  /**
   * Read the drawn texts' links again once what they describe has changed since they were
   * read (`textReading`): the comparison's head, or the paths it changes, which arrive after
   * the texts drawn before them, so a link to a changed file becomes Changes's in place,
   * never at its click, and its `href` is what a click opens. A text drawn since was read
   * with the same, so it is one pass for each change, over the texts drawn: what the page
   * shows, Guided Review's notes among them, and the conversation's sections kept for a
   * return to Conversation.
   */
  function relinkTexts() {
    const { text, key } = textReading();
    if (key === textsLinkedFor || listening.signal.aborted) {
      return;
    }
    textsLinkedFor = key;
    /** @type {Set<Element>} */
    const drawn = new Set();
    for (const holder of [container, ...sections.values()]) {
      for (const prose of holder.querySelectorAll(".kpress-prose")) {
        if (textProses.has(prose)) {
          drawn.add(prose);
        }
      }
    }
    for (const prose of drawn) {
      linkText(prose, text);
    }
  }

  /**
   * Put away the link cards of the texts drawn in *holders* (`linkText`), and the one up on
   * any of their links, as the page lets those texts go: a section the conversation drops,
   * and every text, Guided Review's notes among them, at the page's end.
   *
   * @param {Iterable<Element>} holders
   */
  function unlinkTexts(holders) {
    for (const holder of holders) {
      for (const prose of holder.querySelectorAll(".kpress-prose")) {
        if (textProses.has(prose)) {
          mb.disposePreviews(prose);
        }
      }
    }
  }

  /**
   * Keep the paths *comparison* changes from *raw*, a read of all of it, the prefetch's or
   * Changes's own, while it is the comparison the page shows, and read the drawn texts'
   * links again with them. A read of another, an older diff Changes still shows, changes
   * nothing.
   *
   * @param {{left: string, right: string, route?: string}} comparison
   * @param {unknown} raw
   */
  function learnChangedPaths(comparison, raw) {
    const key = comparisonKey(comparison);
    const current = shown?.comparison ?? null;
    if (
      listening.signal.aborted ||
      current === null ||
      comparisonKey(current) !== key ||
      changedFiles?.key === key
    ) {
      return;
    }
    const paths = changedPaths(raw);
    if (paths !== null) {
      changedFiles = { key, paths };
      relinkTexts();
    }
  }

  /**
   * The Mermaid diagrams each text with one draws, by its text element. A binding lasts as
   * long as its text's section: a section kept across polls and tabs keeps its drawings live,
   * one the conversation drops ends them (`paintConversation`), and so does the page's end.
   *
   * @type {Map<Element, {article: HTMLElement, suspend(): void, resume(): void, dispose(): void}>}
   */
  const textDiagrams = new Map();

  /**
   * Draw the Mermaid blocks of a text's Markdown, placed in *article*, as github.com draws
   * them in a description or comment. A text is untrusted, so each is an image, which runs
   * no script and loads nothing. A text with no block asks for nothing.
   *
   * On every page, a folder's served trusted among them, with no Content-Security-Policy.
   * Mermaid lays a diagram out in a document before it becomes an image, and there the
   * diagram's own CSS is live: its image shape, a `themeCSS` directive, and a state
   * diagram's `classDef` each load their URL. So each text's diagrams are laid out in the
   * Markdown plugin's diagram frame (`isolated: true`), whose own policy admits nothing but
   * its scripts, inline style, and `data:` images, under either profile
   * (markdown/diagram-frame.js has the measurement), as the text's other Markdown keeps
   * every other load away. A block whose image the frame refuses shows its error and
   * source.
   *
   * The Markdown plugin owns the host for KPress's diagrams (markdown/diagrams.js) and
   * exports it as `drawDiagrams`, which this plugin, declaring markdown in `requires`,
   * gets from `mb.plugins.load("markdown")` (docs/plugin-sdk-reference.md, "Declared Dependencies"),
   * so it neither imports another plugin's files nor keeps a second copy of the adapter.
   * That plugin's static modules come with the first diagram, beside KPress's diagram
   * modules and Mermaid, which are far larger.
   *
   * @param {Element} element
   * @param {HTMLElement} article
   */
  function drawTextDiagrams(element, article) {
    disposeTextDiagrams(element);
    if (article.querySelector(TEXT_DIAGRAM) === null) {
      return;
    }
    let diagramDisposed = false;
    let diagramSuspended = pageSuspended;
    /** @type {{suspend?: () => void, resume?: () => void, dispose(): void} | null} */
    let drawn = null;
    textDiagrams.set(element, {
      article,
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
          drawn = markdown.drawDiagrams(article, { isolated: true });
          if (diagramSuspended) {
            drawn?.suspend?.();
          }
        }
      })
      .catch((error) => {
        // The text stays as it is, its block showing the diagram's source.
        console.warn("metabrowser github: a text's diagrams could not be drawn", error);
      });
  }

  /** @param {Element} element */
  function disposeTextDiagrams(element) {
    textDiagrams.get(element)?.dispose();
    textDiagrams.delete(element);
  }

  /**
   * Say under a text's plain text why its Markdown will not come, in one notice.
   *
   * @param {string} part
   * @param {string} text The text the server would not render.
   * @param {string} note
   */
  function refusedText(part, text, note) {
    refusedNotes.set(part, { text, note });
    const element = texts.get(part);
    const plain =
      element === undefined || textOf.get(element) !== text
        ? null
        : element.querySelector(":scope > .github-pull-plain");
    if (plain) {
      // One notice, saying the latest refusal's reason.
      element?.querySelector(":scope > .github-pull-text-refused")?.remove();
      plain.after(refusalNotice(note));
    }
  }

  /**
   * The line under a plain text that says why its Markdown will not come.
   *
   * @param {string} note
   */
  function refusalNotice(note) {
    const said = notice("warning", [note]);
    said.classList.add("github-pull-text-refused");
    said.setAttribute("role", "status");
    return said;
  }

  /**
   * @param {string} part
   * @param {Record<string, any>} rendered
   * @param {string} text The text it is the render of.
   */
  function renderMarkdown(part, rendered, text) {
    const element = texts.get(part);
    inserting.set(part, text);
    void Promise.all([inertReady, textStyles(rendered.assets)]).then(([inert]) => {
      // However this ends, a wait on the text hears of it: the render replaces the plain text
      // whose pending mark it was waiting on, and `showPending` sees no plain text after.
      try {
        if (inserting.get(part) === text) {
          inserting.delete(part);
        }
        if (listening.signal.aborted) {
          return;
        }
        const held = firstPaint;
        // The description a delayed first paint waits for may be insertable now, or never.
        if (held?.mode === "delayed" && part === "body" && held.text === text) {
          held.plain ||= inert === null;
          if (firstPaintReady()) {
            settleFirstPaint();
            return;
          }
        }
        const plain =
          element === undefined || texts.get(part) !== element || textOf.get(element) !== text
            ? null
            : element.querySelector(":scope > .github-pull-plain");
        if (plain && element !== undefined && inert !== null) {
          plain.replaceWith(kpressHost(inert, rendered, element));
          // The text is rendered now, so what said why it was plain goes with the plain text.
          element?.querySelector(":scope > .github-pull-text-refused")?.remove();
          if (refusedNotes.get(part)?.text === text) {
            refusedNotes.delete(part);
          }
        } else if (inert === null) {
          held?.failed.add(part);
        }
        // A text still plain shows its source now if no other render of it is on its way.
        showPendingPart(part);
        if (held?.mode === "hidden") {
          settleFirstPaint();
        }
      } finally {
        textsChanged();
      }
    });
  }

  /**
   * A text action's tooltip and accessible name: which commit opens, and whether the pin
   * switches, since the link and the button look the same.
   *
   * @param {string} label The control's text.
   * @param {string} what What opens. A path reaches only these attributes, as text.
   * @param {BrowseCode | null} browse
   * @returns {Record<string, string>}
   */
  function opensAt(label, what, browse) {
    if (browse === null) {
      return {};
    }
    if (window.METABROWSER_SOURCE_ROUTES === true) {
      const detail = `Open ${what} on this pull request’s head`;
      return { "data-tip-text": detail, "aria-label": `${label}: ${detail}` };
    }
    const at = mb.shortCommit(browse.at);
    const detail =
      browse.kind === "link"
        ? `Open ${what} at ${at}, the commit this page shows`
        : `Switch to ${at}, this pull request's head, and open ${what}`;
    return { "data-tip-text": detail, "aria-label": `${label}: ${detail}` };
  }

  /**
   * A review comment's file, as this pull request has it and not as whatever the server
   * serves has it. So where Browse code moves the pin this does too, and is a button: a link
   * would open the file under the current pin on a modified click.
   *
   * @param {string} path
   * @param {number | null} line
   * @param {BrowseCode | null} browse
   */
  function fileLink(path, line, browse) {
    if (browse !== null && path && window.METABROWSER_SOURCE_ROUTES === true) {
      const href = mb.navigation.treeHref?.(
        "pull",
        String(number),
        path,
        line === null ? undefined : `L${line}`,
      );
      if (href) {
        const label = line === null ? path : `${path}:${line}`;
        return h("a", { href, class: "github-pull-file", ...opensAt(label, path, browse) }, [
          label,
        ]);
      }
    }
    const wire = mb.sourceKind() === "git_revision" && path !== "" ? gitPathWire(path) : null;
    if (wire === null || (checkoutPin && browse === null)) {
      return h("span", { class: "github-pull-file" }, [path]);
    }
    const target = { path: wire, ...(line === null ? {} : { fragment: `L${line}` }) };
    const href = mb.navigation.href(target);
    const label = line === null ? path : `${path}:${line}`;
    const tip = opensAt(label, path, browse);
    if (browse?.kind === "switch") {
      const button = h(
        "button",
        { type: "button", class: "github-pull-file github-pull-text-action", ...tip },
        [label],
      );
      button.addEventListener("click", () => void controller.browseCode(href));
      return button;
    }
    const link = h("a", { href, class: "github-pull-file", ...tip }, [label]);
    link.addEventListener("click", (event) => {
      if (isPlainClick(event)) {
        event.preventDefault();
        void mb.navigation.open(target);
      }
    });
    return link;
  }

  /**
   * Browse code, as the model says it is: a text action, the same to the eye either way.
   *
   * @param {BrowseCode} browse
   */
  function browseControl(browse) {
    const root =
      mb.navigation.treeHref?.("pull", String(number)) ?? mb.navigation.href({ path: "" });
    const tip = opensAt("Browse code", "the code", browse);
    if (browse.kind === "link") {
      return h("a", { href: root, ...tip }, ["Browse code"]);
    }
    const button = h("button", { type: "button", class: "github-pull-text-action", ...tip }, [
      "Browse code",
    ]);
    button.addEventListener("click", () => void controller.browseCode(root));
    return button;
  }

  /**
   * Whether the address is this page's and shows *tab*, by its id in `PULL_TABS`: the front
   * page, `/pull/<n>`, shows what `shownTabFor` resolves it to.
   *
   * @param {string} tab
   */
  function addressShows(tab) {
    const page = `/pull/${number}`;
    const here = window.location.pathname.replace(/\/$/, "");
    const route =
      here === page
        ? ""
        : (TABS.find((candidate) => candidate !== "" && onPageRoute(here, number, candidate)) ??
          null);
    return route !== null && shownTabFor(route, shown?.pull?.text ?? null) === tab;
  }

  /**
   * A link to a tab of this page or to another pull request's page. A plain click stays
   * in the app: the shell's `open` puts the route in the URL and shows it.
   *
   * @param {Parameters<NonNullable<MetabrowserPublicRenderContext["open"]>>[0]} route
   * @param {string} className
   * @param {Array<Node | string>} children
   */
  function pageLink(route, className, children) {
    const link = h(
      "a",
      { href: `/pull/${route.number}${route.tab ? `/${route.tab}` : ""}`, class: className },
      children,
    );
    link.addEventListener("click", (event) => {
      if (listening.signal.aborted || !isPlainClick(event)) {
        return;
      }
      event.preventDefault();
      void open(route);
    });
    return link;
  }

  /**
   * Open a pull request's page, tab, or changed file that a text links to in place, as
   * `pageLink` and a changed file's row do; answer false for any other route, a commit's or
   * the list's, which `enhance` then has the shell open (`metabrowser.navigation.openRoute`).
   *
   * @param {Extract<MetabrowserRepositoryLinkTarget, {kind: "route"}>} route
   */
  function openTextRoute(route) {
    const opening = textRouteOpening(route);
    if (opening === null || listening.signal.aborted) {
      return false;
    }
    void open(opening);
    return true;
  }

  /**
   * A link to a native stack's own page, `/stack/<n>`, which the host opens in place.
   * @param {number} id
   */
  function stackPageLink(id) {
    const link = h("a", { href: `/stack/${id}` });
    link.addEventListener("click", (event) => {
      if (listening.signal.aborted || !isPlainClick(event)) {
        return;
      }
      event.preventDefault();
      void open({ number: id, tab: "", stack: true });
    });
    return link;
  }

  /**
   * A box about the content, on the shell's primitive; its severity is its border.
   *
   * @param {"warning" | "error" | null} severity
   * @param {Array<Node | string>} children
   */
  const notice = (severity, children) =>
    h(
      "div",
      {
        class: "notice github-pull-notice",
        ...(severity === null ? {} : { "data-severity": severity }),
      },
      children,
    );

  /**
   * A section a description preview does not have yet, while its refresh runs: the shell's
   * neutral pulsing blocks after the quiet period, never a spinner or a sentence. The reveal
   * wrapper and the skeleton are separate nodes, as on a cold page.
   *
   * @param {{"aria-label": string}} named What is loading, for a screen reader only.
   */
  const pendingSection = (named) =>
    h("div", { class: "mb-delayed-loading", role: "status", ...named }, [
      h("div", {
        class: "recent-loading github-pull-loading github-pull-section-loading",
        "aria-hidden": "true",
      }),
    ]);

  /** Only shell-owned icon constants enter this parser, never pull-request content.
   * @param {"layers"} name
   */
  const onDemandGlyph = (name) =>
    new DOMParser().parseFromString(mb.pulseGlyph?.(name) || "", "text/html").body
      .firstElementChild;
  const stackSvg = onDemandGlyph("layers");

  /** One link per tab, kept across paints so a poll does not take focus from one. */
  const tabLinks = PULL_TABS.map(({ id, label }) => {
    // Conversation's route and Guided Review's are the front page's when it shows them, and
    // otherwise their own addresses (`routeForTab`); paintHeader keeps each link's route and
    // address current.
    /** @type {{number: number, tab: string}} */
    const route = { number, tab: id };
    const link = pageLink(route, "tab-btn", [label]);
    link.setAttribute("role", "tab");
    link.addEventListener("pointerdown", () => warmup?.pauseForNavigation?.("pull-tab"), {
      passive: true,
      signal: listening.signal,
    });
    if (id === "guided") {
      link.classList.add("github-pull-guide-tab");
    } else {
      tabBar.append(link);
    }
    return { id, link, route };
  });
  /** The links' keys, from `attachTabKeys` once the page can end them. @type {MetabrowserPublicPluginShortcutHandle[]} */
  let tabKeys = [];
  /** The header's numbered links and actions, by what each does; see `numberHeaderControls`.
   * @type {Map<string, {handle: MetabrowserPublicPluginShortcutHandle, run: () => unknown}>} */
  const headerNumbers = new Map();

  /** Optional membership retains its labels-row disclosure while other header details repaint.
   * @param {PullModel} model
   */
  function paintStacks(model) {
    paintStackGuideLinks();
    const memberships =
      model.pull === null ? [] : stackMembership(stackIndex, stackIdentity, number);
    const key = JSON.stringify([stackIdentity, model.tab]);
    if (key !== stackKey) {
      for (const menu of stackMenus.values()) {
        menu.dispose();
      }
      stackMenus.clear();
      stackKey = key;
    }
    const retained = new Set(memberships.map((stack) => stack.number));
    for (const [id, menu] of stackMenus) {
      if (!retained.has(id)) {
        menu.dispose();
        stackMenus.delete(id);
      }
    }
    // In more than one stack, each chip names its stack, as a Pulls row's place does.
    const named = memberships.length > 1;
    stackPullState = model.pull?.state ?? null;
    stackPullAuthor =
      model.pull === null ? null : { login: model.pull.author, avatar: model.pull.avatar };
    const readiness = model.readiness ?? null;
    stackPullReadiness =
      readiness === null
        ? null
        : { verdict: readiness.verdict, tone: readiness.tone, label: readiness.label };
    const nodes = memberships.map((stack) => {
      let menu = stackMenus.get(stack.number);
      if (menu) {
        menu.update(stack, model.pull?.title ?? "", named);
        return menu.element;
      }
      menu = createStackMenu(stack, number, {
        link: (target) => pageLink(memberRoute(target, stackTab(model.tab)), "", []),
        wholeStack: (id) => stackPageLink(id),
        icon: stackSvg === null ? null : document.importNode(stackSvg, true),
        currentTitle: model.pull?.title ?? "",
        named,
        titleNodes: mb.titleNodes,
        menus: mb.menus,
        state: (target) =>
          stackMemberState(stackIdentity?.source ?? null, target, number, stackPullState),
        author: () => stackPullAuthor,
        identity: stackMemberIdentity(mb),
        ...(typeof mb.whenIdle !== "function"
          ? {}
          : {
              readiness: (target) =>
                target === number
                  ? stackPullReadiness
                  : (stackReadiness?.readiness(
                      memberReadinessRow(target),
                      stackIdentity?.source ?? null,
                    ) ?? null),
            }),
        onOpen() {
          // The other members' readiness as it is now, each a minute old read again.
          stackReadiness?.refresh(
            stack.pulls.filter((target) => target !== number).map(memberReadinessRow),
            stackIdentity?.source ?? null,
          );
          preferredStack = stack.number;
          for (const [other, view] of stackMenus) {
            if (other !== stack.number) {
              view.close();
            }
          }
        },
      });
      stackMenus.set(stack.number, menu);
      return menu.element;
    });
    const hasStacks = nodes.length > 0;
    stackColumn.hidden = !hasStacks;
    if (
      nodes.length !== stackColumn.children.length ||
      nodes.some((node, at) => node !== stackColumn.children[at])
    ) {
      const focused = document.activeElement;
      const restore = focused instanceof HTMLElement && stackColumn.contains(focused);
      stackColumn.replaceChildren(...nodes);
      if (restore && focused.isConnected) {
        focused.focus({ preventScroll: true });
      }
    }
  }

  /**
   * The menu most recently used chooses a stack when a PR has several memberships.
   */
  function currentStack() {
    if (
      !active ||
      pageSuspended ||
      listening.signal.aborted ||
      shown === null ||
      shown.pull === null ||
      document.visibilityState !== "visible" ||
      !addressShows(controller.snapshot().tab)
    ) {
      return null;
    }
    const memberships = stackMembership(stackIndex, stackIdentity, number);
    return memberships.find((stack) => stack.number === preferredStack) ?? memberships[0] ?? null;
  }

  /** The header's parts as last built, each with the inputs it was built from, as JSON.
   * @type {Map<string, {inputs: string, node: unknown}>} */
  const headerParts = new Map();

  /**
   * The header's part *name*: the node last built for it while *inputs*, everything it
   * shows, are unchanged, and else a new one. A tab switch or a poll then builds only what
   * changed, and the node under the reader's pointer or focus stays: replaced on each tab
   * switch, a branch chip's focused copy button lost its focus to the page, and the chip
   * under the pointer gave the shell's tooltip a new anchor (docs/design-system.md, "A
   * Repaint Keeps Its Images").
   *
   * @template T
   * @param {string} name
   * @param {unknown} inputs
   * @param {() => T} build
   * @returns {T}
   */
  function headerPart(name, inputs, build) {
    const key = JSON.stringify(inputs);
    const held = headerParts.get(name);
    if (held !== undefined && held.inputs === key) {
      return /** @type {T} */ (held.node);
    }
    const node = build();
    headerParts.set(name, { inputs: key, node });
    return node;
  }

  /**
   * A title (`titleHeading`): the state's icon, the title, and its number. A
   * conventional-commit prefix is regular and the rest bold (docs/design-system.md,
   * "Titles").
   *
   * @param {import("./pull-state.js").PullState} state
   * @param {string} title
   * @param {number} number
   */
  function pullTitle(state, title, number) {
    return titleHeading(pullStateIcon(state, { named: false }), mb.titleNodes(title), number);
  }

  /**
   * The readiness slot's badge (`readinessBadge`): a link to the Checks tab, which the Merge
   * status section opens, named by the server's label and auto-merge's sentence while it is
   * on, its tooltip the requirements that are not met. Kept across paints while what it says
   * is the same. Because it sits on the unified wrapping badges & labels row (Tier 3), it
   * always shows its full legible badge rather than collapsing to an unlabeled icon.
   * Answers whether there is one to show.
   *
   * @param {ReadinessModel | null} readiness
   */
  function paintReadiness(readiness) {
    if (readiness === null) {
      return false;
    }
    const { verdict, tone, label, name, tip } = readiness;
    placeChildren(readinessSlot, [
      headerPart("readiness", [verdict, tone, label, name, tip], () => {
        const link = pageLink({ number, tab: "checks" }, "github-pull-readiness-link", [
          readinessBadge({ verdict, tone, label }) ?? label,
        ]);
        link.setAttribute("aria-label", name);
        if (tip !== null) {
          link.dataset.tipText = tip;
          link.setAttribute("aria-description", tip);
        }
        return link;
      }),
    ]);
    return true;
  }

  /** Paint Tier 2 author sentence, Tier 3 state badge, and Tier 4 branches + Browse code.
   * @param {NonNullable<PullModel["pull"]>} pull
   * @param {HTMLElement[]} openedNodes
   * @param {HTMLElement | null} browseNode
   */
  function paintStateRows(pull, openedNodes, browseNode) {
    stateRow.hidden = false;
    placeChildren(stateSlot, [
      headerPart("badge", [pull.state, pull.stateLabel], () =>
        stateBadge(pull.state, pull.stateLabel),
      ),
    ]);
    const actor = pull.actor;
    statePrimary.hidden = false;
    stateDetails.hidden = false;
    placeChildren(
      stateDetails,
      actorSentence(
        actor === null ? [] : [{ login: actor, avatar: pull.actorAvatar }],
        (one) =>
          headerPart("identity", [one.login, one.avatar], () =>
            authorLabel(mb, one.login, one.avatar, "", { loading: "eager" }),
          ),
        headerPart("action", [actor === null, pull.action], () =>
          actionText(pull.action, actor !== null),
        ),
      ),
    );
    placeChildren(statePrimary, [stateDetails, ...openedNodes]);
    placeChildren(stateRow, [meta.lead, metaStrut]);
    const mergeNode = headerPart(
      "branches",
      [
        pull.headRef,
        pull.head,
        pull.headRepository,
        pull.headSha,
        pull.baseRef,
        pull.base,
        pull.baseRepository,
      ],
      () => {
        const sameRepository =
          pull.headRepository !== null && pull.headRepository === pull.baseRepository;
        const snapshot = !sameRepository && mb.sourceKind() === "git_revision" ? pull.headSha : "";
        const headRef = sameRepository
          ? `refs/remotes/origin/${pull.headRef}`
          : snapshot
            ? `refs/pull/${pull.number}/head`
            : undefined;
        const baseRef = `refs/remotes/origin/${pull.baseRef}`;
        return mb.mergeRefs(
          {
            name: pull.headRef,
            label: pull.head,
            repository: pull.headRepository,
            ref: headRef,
            snapshot: snapshot || undefined,
          },
          {
            name: pull.baseRef,
            label: pull.base,
            repository: pull.baseRepository,
            ref: baseRef,
          },
          { kind: "remote", size: "standard" },
        );
      },
    );
    placeChildren(branchesRow, [mergeNode, ...(browseNode === null ? [] : [browseNode])]);
  }

  /**
   * Breathe the existing factual age line while a refresh of what is shown runs or is due,
   * or mount the delayed neutral spinner in the note slot when a core preview has no
   * full-record age yet.
   *
   * @param {PullModel | null} model
   */
  function paintRefreshing(model) {
    const busy =
      model !== null &&
      model.pull !== null &&
      model.refreshingProgress === true &&
      model.failureHold !== true;
    const hasAge = busy && model.freshness !== null;
    meta.line.classList.toggle("mb-refreshing", hasAge);
    // Busy belongs to the breathing age line; the header controls stay usable.
    if (hasAge) {
      meta.line.setAttribute("aria-busy", "true");
    } else {
      meta.line.removeAttribute("aria-busy");
    }
    if (busy && !hasAge) {
      meta.note.hidden = false;
      meta.sep.hidden = false;
      if (refreshProgress.parentNode !== meta.note) {
        meta.note.append(refreshProgress);
      }
    } else {
      refreshProgress.remove();
    }
  }

  /**
   * Refresh what the page shows: on Changes, the comparison on screen with the record.
   * Settles when the refresh it asked for has been answered.
   *
   * @returns {Promise<void>}
   */
  async function refreshShown() {
    if (listening.signal.aborted || shown?.canRefresh !== true) {
      return;
    }
    const displayed =
      shown.tab === "docs"
        ? diffSlots.docs.for
        : shown.tab === "files"
          ? diffSlots.files.for
          : null;
    filesRefresh = displayed;
    await controller.requestRefresh(
      displayed === null ? undefined : { base: displayed.left, head: displayed.right },
    );
  }

  /**
   * Reset saved repository GitHub data when the current failure policy asks for it.
   *
   * @returns {Promise<void>}
   */
  async function resetSaved() {
    if (listening.signal.aborted || shown?.failureAction !== "reset_data") {
      return;
    }
    await controller.resetSavedData();
  }

  /**
   * Whether the cold page is held: null before the header's first paint, true from a first
   * paint with no record or core in hand until the header first paints one, false after.
   *
   * @type {boolean | null}
   */
  let coldHeld = null;

  /**
   * The cold header's title, decided at its first paint and kept: the Pulls tab's row for
   * this pull request where the list has one, so the cold title is the record's, its icon,
   * text, and number, and has the record's lines; null where the list has none, and the cold
   * title is "Pull request #7", held at the two lines a record's title takes at most.
   * Undefined before the first cold paint.
   *
   * @type {{state: import("./pull-state.js").PullState, title: string} | null | undefined}
   */
  let coldSeed;

  /**
   * Whether the cold header has been seen: the shell's quiet period, the hold's animation,
   * is over. Without the animation API, in a document no browser lays out, nothing has been
   * seen.
   */
  function coldHeaderShown() {
    return (
      typeof header.getAnimations === "function" &&
      !header
        .getAnimations()
        .some(
          (animation) =>
            typeof CSSAnimation === "function" &&
            animation instanceof CSSAnimation &&
            animation.animationName === "github-pull-cold-hold",
        )
    );
  }

  /**
   * A page mounted with no record in hand keeps its header and tab column out of sight for
   * the shell's quiet period (`.github-pull-cold`, `--loading-state-delay`), and shows them
   * at once with the first header that has a record or core. A read that lands within the
   * quiet period then never shows the cold header, whose labels row a pull request with no
   * labels drops as it lands; a slower one shows the cold header as it is, rows held, once
   * the quiet period is over. Opacity alone, so the rows keep their layout and the tab keys
   * stay live (docs/design-system.md, "Layout").
   *
   * A cold header that was seen with its title held at two lines, the Pulls tab having no row
   * to title it with, has the record's title keep those two lines for the page's life
   * (`.github-pull-title-held`), so the record lands moving nothing; a record that lands
   * unseen, or under its row's title, has its own lines.
   *
   * @param {PullModel} model
   */
  function holdColdPage(model) {
    const cold = model.pull === null;
    if (coldHeld === null) {
      coldHeld = cold;
      if (!cold) {
        return;
      }
    } else if (!coldHeld || cold) {
      return;
    } else {
      coldHeld = false;
      if (coldSeed === null && coldHeaderShown()) {
        header.classList.add("github-pull-title-held");
      }
    }
    for (const part of [header, tabColumn]) {
      part.classList.toggle("github-pull-cold", coldHeld);
    }
  }

  // The slot beside the title that holds the View on GitHub button every page with a github.com
  // counterpart has (docs/design-system.md, "View on GitHub"), right after the title and its
  // number (github/styles.css). Each tab, and each changed file the Files tab is at, has its own
  // counterpart, so the button follows the page's address: the SDK asks once per address.
  const counterpartSlot = h("span", { class: "view-header-end", "data-counterpart": "" });
  const titleActions = h("span", { class: "github-pull-title-actions" }, [
    stackColumn,
    counterpartSlot,
  ]);
  // The title's row, one node for the page's life: a new one each paint would take the button
  // out of the page and back, closing its menu and dropping its focus.
  const titleRow = h("div", { class: "github-pull-title-row" });
  /** Ask for the button of the address the page is at now. */
  function followCounterpart() {
    if (typeof mb.mountCounterpart === "function") {
      void mb.mountCounterpart(counterpartSlot, window.location.pathname);
    }
  }

  /** Mark after insertion, only while this page remains the reader's active page. */
  /** @param {HTMLElement} node */
  function highlightShownChange(node) {
    queueMicrotask(() => {
      if (
        active &&
        !listening.signal.aborted &&
        node.isConnected &&
        document.visibilityState === "visible" &&
        addressShows(shown?.tab ?? "")
      ) {
        mb.highlightChange(node, { signal: listening.signal });
      }
    });
  }

  /** @param {PullModel} model @param {Set<string>} [changes] */
  function paintHeader(model, changes = new Set()) {
    const repo = model.pull?.baseRepository ?? repoNameFromSource(latestEnvelope?.source ?? null);
    if (repo !== null) {
      eyebrow.setRepo(repo);
    }
    holdColdPage(model);
    /** @type {Element[]} */
    const children = [];
    const pull = model.pull;
    /** The situational controls this paint draws, by what each does, for their numbers.
     * @type {Map<string, {element: HTMLElement, run: () => unknown}>} */
    const numbered = new Map();
    // The page has no Refresh of its own (mb-ablv): the navigation's Refresh is the one
    // Refresh, and refreshes this page first (`refresh` on the page's handle, the page's
    // part of static/refresh-plan.js).
    // Its slot at the end of the row of ages held the stack chip a Refresh's width short of
    // the title's number (mb-dwha). What a sentence on the status row tells the reader to do
    // is on that row instead, after it (`remedy`, below), so a reader with the navigation
    // pane hidden still has it.
    if (pull !== null) {
      // The updated age is left out where it reads the same as the merged or closed age
      // beside it, or else the opened age; its exact time joins the tooltip of the age it
      // repeats. A merged pull request was usually last updated by its merge.
      const updated = age(pull.updated).textContent;
      const closedAt = pull.closed && pull.closedLabel ? pull.closed : null;
      const repeatsClosed = closedAt !== null && age(closedAt).textContent === updated;
      const repeatsOpened = !repeatsClosed && age(pull.created).textContent === updated;
      const also = { label: "updated", iso: pull.updated };
      const title = headerPart("title", [pull.state, pull.title, pull.number], () => {
        const { heading, titleText } = pullTitle(pull.state, pull.title, pull.number);
        // Two lines at most: a title cut short there carries the whole of it in its
        // tooltip. Cut short is a line or more hidden; a title of two lines that fit
        // overhangs its box by a pixel or two of descender (62 against 60 px, Chrome 152).
        heading.addEventListener("pointerenter", () => {
          if (titleText.scrollHeight - titleText.clientHeight > TITLE_OVERHANG_PX) {
            heading.dataset.tipText = `${pull.title} #${pull.number}`;
          } else {
            delete heading.dataset.tipText;
          }
        });
        return heading;
      });
      if (changes.has("title")) {
        highlightShownChange(title);
      }
      const root = mb.navigation.href({ path: "" });
      const convTab = routeForTab("", pull.text);
      const convHref = `/pull/${pull.number}${convTab ? `/${convTab}` : ""}#conversation`;
      // Tier 2 ages: told again in place below when kept; which ages show is among its inputs.
      // Comments live on their own dark-font row (`commentsRow`) above commits/size (`mb-2zzb`),
      // and Browse code lives on Tier 4 (`branchesRow`), each memoized on its own.
      const opened = headerPart(
        "opened",
        [pull.created, pull.updated, closedAt, pull.closedLabel, repeatsOpened, repeatsClosed],
        () =>
          agesLine([
            " · Opened ",
            age(pull.created, repeatsOpened ? also : null),
            ...(repeatsClosed || repeatsOpened ? [] : [" · updated ", age(pull.updated)]),
            ...(closedAt === null
              ? []
              : [` · ${pull.closedLabel} `, age(closedAt, repeatsClosed ? also : null)]),
          ]),
      );
      for (const node of opened) {
        retellAges(mb, node);
      }
      const commentLink = headerPart(
        "comments",
        [model.commentsCount, model.commentBreakdown, convHref],
        () =>
          createDetailCommentAnchor(model.commentsCount, {
            doc: document,
            mb,
            href: convHref,
            breakdown: model.commentBreakdown,
            onActivate: jumpToConversation,
            signal: listening.signal,
          }),
      );
      placeChildren(commentsRow, [commentLink]);
      const browseSpec = model.browse;
      const browse =
        browseSpec === null
          ? null
          : headerPart("browse", [browseSpec, root], () => browseControl(browseSpec));
      if (browse !== null) {
        const href = mb.navigation.treeHref?.("pull", String(number));
        numbered.set("browse", {
          element: browse,
          run: href
            ? () => window.location.assign(href)
            : model.browse?.kind === "link"
              ? () => mb.navigation.open({ path: "" })
              : () => controller.browseCode(root),
        });
      }
      paintStateRows(pull, opened, browse);
      const labelNodes = headerPart("labels", pull.labels, () =>
        pull.labels.map((label) => labelChip(label)),
      );
      // Tier 3: unified wrapping row of state badge, readiness badge (when open), and all
      // GitHub labels. Always present on a loaded pull request so unlabelled PRs keep zero CLS.
      placeChildren(labelList, [
        stateSlot,
        ...(paintReadiness(model.readiness) ? [readinessSlot] : []),
        ...labelNodes,
      ]);
      placeChildren(titleRow, [titleActions, title]);
      children.push(titleRow, stateRow, labelsRow, branchesRow);
      for (const [name, node] of /** @type {[string, HTMLElement][]} */ ([
        ["state", stateRow],
        ["labels", labelsRow],
        ["branches", branchesRow],
        ["readiness", readinessSlot],
      ])) {
        if (changes.has(name)) {
          highlightShownChange(node);
        }
      }
    } else {
      if (coldSeed === undefined) {
        const listed = listedAnywhere(model.number);
        coldSeed = listed?.title ? { state: listed.state, title: listed.title } : null;
      }
      const seed = coldSeed;
      placeChildren(titleRow, [
        titleActions,
        headerPart("loading title", [model.number, seed], () =>
          seed === null
            ? h("h1", { class: "page-heading github-pull-title" }, [
                `Pull request #${model.number}`,
              ])
            : pullTitle(seed.state, seed.title, model.number).heading,
        ),
      ]);
      children.push(titleRow);
      // While the record is on its way the header keeps all rows it will have, empty, at
      // their heights, so both labelled and unlabelled pull requests land with zero shift.
      if (model.status !== "unavailable") {
        placeChildren(stateSlot, []);
        placeChildren(readinessSlot, []);
        placeChildren(stateDetails, []);
        stateDetails.hidden = true;
        statePrimary.hidden = true;
        placeChildren(statePrimary, [stateDetails]);
        placeChildren(stateRow, [meta.lead, metaStrut]);
        placeChildren(labelList, [stateSlot]);
        placeChildren(branchesRow, []);
        placeChildren(commentsRow, []);
        children.push(stateRow, labelsRow, branchesRow);
      }
    }
    // Tier 1: when a cached pull request is already visible, ambient connectivity failures
    // surface through Cloud Status (`github-pull` health provider) rather than an inline banner.
    const ambientCachedFailure =
      pull !== null &&
      model.failure !== null &&
      model.failureHold !== true &&
      AMBIENT_CONNECTIVITY_OUTCOMES.has(model.failureOutcome ?? "");
    status.dataset.status = model.status;
    // The author's row can end in a progress or connectivity note. A rate limit's hold
    // begins and lifts by itself and asks nothing of the reader, so it
    // changes no row: on the status line it added one, moving the tab bar 27 px as it began
    // and lifted (A3 of review A on #506). Before a record is shown the note is the page's
    // word on it, which the status line then does not repeat, unless a failure goes with that
    // word, which then says it on the status line beside the failure (A10 of that review): on
    // the author's row it stood three empty rows above its failure. A header with no
    // author's row, a pull request that cannot be shown, says it on the status line, and so
    // does a page that offers Fetch, which follows that word there (`remedy`, below).
    const noteRow = children.includes(stateRow);
    const hold = model.failureHold === true ? model.failure : null;
    const offersFetch = pull === null && model.canRefresh;
    const noteText = !noteRow
      ? null
      : pull !== null
        ? (hold ?? model.freshness)
        : model.failure === null && !offersFetch
          ? model.message
          : null;
    const message = noteRow && pull === null && noteText !== null ? null : model.message;
    const failure =
      ambientCachedFailure || (hold !== null && noteText === hold) ? null : model.failure;
    // A failure is the one text the row lets wrap: it carries its remedy.
    statusLine.failed(status, failure !== null && model.failureHold !== true);
    // A hold is cut short with its text as a tooltip where it cannot be whole, rather than
    // leave the line as an age does, so the page always says why nothing refreshes (B3 of
    // review B on #506).
    const holdShown = hold !== null && noteText === hold;
    meta.line.classList.toggle("github-pull-freshness-held", holdShown);
    meta.lead.classList.toggle("github-pull-meta-lead-held", holdShown);
    // The dot joins the note to the author's sentence, so it is there only after one; the
    // note's slot is as wide as its widest age only while it says the age.
    showNote(meta, noteText, { sized: noteText === model.freshness, after: pull !== null });
    const authorMissing = noteRow && pull === null && model.status === "pending";
    if (authorMissing) {
      meta.note.hidden = false;
      if (authorPending.parentNode !== meta.note) {
        meta.note.append(authorPending);
      }
    } else {
      authorPending.remove();
    }
    paintRefreshing(model);
    const failureHelp = ambientCachedFailure ? undefined : model.failureHelp;
    // Offers end the status line, so a message or failure changing its width moves nothing
    // after it: the freshness text before them once moved an offer by 100 px.
    /** @type {Element[]} */
    const ending = [];
    // What the status row's sentence asks of the reader, first among its offers (mb-ablv):
    // Retry after an actionable refresh failure (`refreshFailed`), and Fetch, before a
    // record, after the word that the pull request has not been fetched. The Pulls tab's
    // Refresh does the same and refreshes the list too; this one is beside the sentence that
    // names its cause, so a reader with the navigation pane hidden, where the Pulls tab's keys
    // do nothing, still has it. A failed record read offers its own GET again.
    const asks =
      model.retryRead ||
      (pull === null
        ? (failure !== null && model.failureHold !== true) || message !== null
        : model.refreshFailed && !ambientCachedFailure);
    const resetData = !model.retryRead && model.failureAction === "reset_data";
    const remedyLabel = resetData
      ? savedDataCopy().label
      : model.status === "absent" && !model.retryRead
        ? "Fetch"
        : "Retry";
    const runRemedy = resetData ? resetSaved : refreshShown;
    const remedy = headerPart("remedy", true, () => {
      const button = statusLine.action(remedyLabel);
      // Held until a paint offers it, so a refresh already running as the page mounts shows
      // no waiting Retry that nothing had offered.
      button.hidden = true;
      button.addEventListener("click", () => {
        if (shown !== null && !shown.retryRead && shown.failureAction === "reset_data") {
          void resetSaved();
        } else {
          void refreshShown();
        }
      });
      return button;
    });
    if (remedy.textContent !== remedyLabel) {
      remedy.textContent = remedyLabel;
    }
    // A Retry that shows waits while the refresh it asked for has not yet started: its
    // failure stays until one runs, and a press does nothing, as its click does
    // (`refreshShown`). Shown and muted, `aria-disabled`, it keeps its number, so the offer
    // after it keeps its own (B2 of review B on #506).
    const waiting =
      asks &&
      ((!model.canRefresh && !remedy.hidden && model.revalidating) || model.resetting === true);
    const remedyShown = asks && (model.canRefresh || waiting);
    if (remedy.hidden !== !remedyShown) {
      remedy.hidden = !remedyShown;
    }
    if (waiting) {
      remedy.setAttribute("aria-disabled", "true");
    } else {
      remedy.removeAttribute("aria-disabled");
    }
    if (model.resetting === true) {
      remedy.setAttribute("aria-busy", "true");
    } else {
      remedy.removeAttribute("aria-busy");
    }
    if (remedyShown) {
      numbered.set("remedy", { element: remedy, run: runRemedy });
      ending.push(remedy);
    }
    const checkoutAtHead = model.checkoutAtHead;
    if (checkoutAtHead !== null) {
      const href = mb.navigation.href({ path: "" });
      const held = headerPart("checkout offer", [checkoutAtHead, href], () => {
        const link = h("a", { href }, ["Browse the checkout"]);
        return { offer: statusLine.offer([checkoutAtHead], link), link };
      });
      numbered.set("checkout", {
        element: held.link,
        run: () => mb.navigation.open({ path: "" }),
      });
      ending.push(held.offer);
    }
    const end = headerPart("status end", null, () => statusLine.end());
    placeChildren(end, ending);
    const resetFailed = message === savedDataCopy().failed;
    /** @type {Element[]} */
    const statusText = [];
    if (pull === null) {
      // Tier 2 unfetched/empty state: one unified calm sentence, never stacked spans or inline Details.
      const unified = resetFailed
        ? message
        : resetData && failure !== null
          ? failure
          : message !== null && failure !== null
            ? `${message} ${failure}`
            : (failure ?? message);
      if (unified !== null) {
        statusText.push(
          failure !== null || resetFailed
            ? headerPart("failure", unified, () => statusLine.failure(unified))
            : headerPart("message", unified, () => statusLine.message(unified)),
        );
      }
    } else {
      if (message !== null) {
        statusText.push(headerPart("message", message, () => statusLine.message(message)));
      }
      if (failure !== null) {
        statusText.push(headerPart("failure", failure, () => statusLine.failure(failure)));
      }
    }
    if (failureHelp !== undefined) {
      statusText.push(
        headerPart("failure help", failureHelp, () =>
          outside(mb, "https://cli.github.com/", "", [
            failureHelp === "install" ? "Install GitHub CLI" : "Update GitHub CLI",
          ]),
        ),
      );
    }
    placeChildren(status, [...statusText, end]);
    // The line is there only while it has something to say, from what this paint put on it:
    // the note says the rest. With no metadata row it holds the page’s message, so it is
    // there.
    status.hidden = noteRow && statusText.length === 0 && ending.length === 0;
    children.push(status);
    if (pull !== null || model.status !== "unavailable") {
      children.push(commentsRow, sizeRow, summaryRow);
    }
    paintSummaryWait(model);
    placeChildren(header, children);
    followCounterpart();
    if (model.pull === null && model.status === "unavailable") {
      tabColumn.remove();
    } else {
      const convCount = model.corePreview ? null : model.commentsCount;
      const checksCount = model.checks ? model.checks.items.length : null;
      const tabCounts = /** @type {Record<string, number | null>} */ ({
        "": convCount && convCount > 0 ? convCount : null,
        commits:
          model.pull?.commits !== null &&
          model.pull?.commits !== undefined &&
          model.pull.commits > 0
            ? model.pull.commits
            : null,
        files: knownFilesCount !== null && knownFilesCount > 0 ? knownFilesCount : null,
        checks: checksCount !== null && checksCount > 0 ? checksCount : null,
      });
      for (const [at, { id, link, route }] of tabLinks.entries()) {
        if (id === "" || id === "guided") {
          route.tab = routeForTab(id, model.pull?.text ?? null);
          link.setAttribute("href", `/pull/${number}${route.tab ? `/${route.tab}` : ""}`);
        }
        if (id === "guided") {
          if (model.tab !== id && !GUIDED_FENCE.test(model.pull?.text ?? "")) {
            link.remove();
          } else if (link.parentNode === null) {
            tabBar.insertBefore(link, tabLinks[at + 1].link);
            tabKeys[at]?.retarget(link);
          }
        }
        const count = tabCounts[id] ?? null;
        if (count !== null) {
          const formatted = mb.formatInteger(count);
          link.setAttribute("data-count", formatted);
          const label = PULL_TABS.find((t) => t.id === id)?.label ?? id;
          link.setAttribute("aria-label", `${label} (${formatted})`);
        } else {
          link.removeAttribute("data-count");
          link.removeAttribute("aria-label");
        }
        link.classList.toggle("active", model.tab === id);
        link.setAttribute("aria-selected", String(model.tab === id));
      }
      showDocsTab(model);
      const returning = tabColumn.parentNode === null;
      header.after(tabColumn);
      if (returning) {
        // The same links come back, keys and all; retargeting them badges them at once
        // if the reader is holding Shift.
        tabKeys.forEach((handle, at) => {
          handle.retarget(tabLinks[at].link);
        });
      }
    }
    const said = [message, failure].filter(Boolean).join(" ");
    // Said again only when it changes: a live region announces each change of its text.
    if (live.textContent !== said) {
      live.textContent = said;
    }
    if (!pageSuspended && !sessionAbort.signal.aborted) {
      numberHeaderControls(mb.shortcuts, headerNumbers, numbered, sessionAbort.signal);
    }
  }

  /**
   * Lines of a diff hunk, each its own text node, as all of a pull request's text is.
   *
   * @param {HunkLine[]} lines
   */
  const hunkLines = (lines) =>
    h(
      "pre",
      { class: "github-pull-hunk" },
      lines.map((line) =>
        h("span", { class: "github-pull-hunk-line", "data-kind": line.kind }, [line.text]),
      ),
    );

  /**
   * One commit's row, the one already shown for it when there is one.
   *
   * @param {TimelineCommit} event
   * @param {string} source
   * @param {Map<string, HTMLElement>} shownRows
   * @returns {HTMLElement | null}
   */
  /**
   * @param {{
   *   kind: "commit",
   *   oid: string,
   *   subject: string,
   *   committed_at: string | null,
   *   author?: string | null,
   *   author_avatar_url?: string | null,
   * }} event
   * @param {string} _source
   * @param {Map<string, HTMLElement>} shownRows
   */
  function commitRow(event, _source, shownRows) {
    const oid = event.oid.toLowerCase();
    const actorName = typeof event.author === "string" && event.author ? event.author : "";
    const actorAvatar = actorName ? avatarUrl(event.author_avatar_url) : null;
    const rowSig = JSON.stringify([oid, actorName, actorAvatar ?? "", event.subject]);
    const shownRow = shownRows.get(event.oid) ?? shownRows.get(oid);
    if (shownRow !== undefined && shownRow.dataset?.mbCommitSig === rowSig) {
      retellAges(mb, shownRow);
      return shownRow;
    }
    const href = `/pull/${number}/commits/${encodeURIComponent(oid)}`;
    const navigateToCommit = () => {
      wantedCommit = oid;
      void open({ number, tab: "commits", file: oid });
    };
    const openCommitInApp = (/** @type {Event} */ clickEvent) => {
      if (isPlainClick(clickEvent)) {
        clickEvent.preventDefault();
        navigateToCommit();
      }
    };
    // Attribute strictly to the commit's own author; never substitute the PR opener when
    // `event.author` is absent.
    const actorChip = actorName
      ? h("span", { class: "github-pull-commit-actor", "data-tip-text": actorName }, [
          authorLabel(mb, actorName, actorAvatar),
        ])
      : null;
    const subjectLink = h(
      "a",
      { href, class: "github-pull-commit-subject" },
      mb.titleNodes(event.subject || "Commit"),
    );
    subjectLink.addEventListener("click", openCommitInApp);
    const shaLink = commitRef({
      oid,
      href,
      onOpen: navigateToCommit,
      mb,
    });
    // An event on the Conversation's timeline, said as a card head says a comment: the
    // commit author's avatar (when attributed), the subject linking in-app to
    // `/pull/<n>/commits/<oid>`, when, and the 7-character short commit ID
    // (docs/design-system.md, "Conversation Timeline").
    const row = h("div", { class: "github-pull-commit github-pull-event" }, [
      actorChip,
      subjectLink,
      event.committed_at !== null && Number.isFinite(Date.parse(event.committed_at))
        ? h("span", {}, ["committed ", age(event.committed_at)])
        : null,
      shaLink,
    ]);
    if (row.dataset) {
      row.dataset.mbCommitSig = rowSig;
    }
    return row;
  }

  /** Remove the commit rows a superseded record's projection placed. */
  function retireRows() {
    if (discussion === null || discussion.inserts.size === 0) {
      return;
    }
    for (const node of discussion.inserts.values()) {
      node.remove();
    }
    discussion.inserts = new Map();
    discussion.projection = null;
  }

  /** @type {{key: string, node: HTMLElement | null}} */
  let railCache = { key: "", node: null };
  /** @type {string} */
  let lastTimelineEnrichmentKey = "";

  /**
   * Open a validated same-origin internal route, scrolling in place when targeting a
   * comment fragment on the currently open page.
   *
   * @param {string} href
   */
  function openSafeRoute(href) {
    const safe = safeInternalHref(href);
    if (safe === null) {
      return;
    }
    const hashIdx = safe.indexOf("#");
    if (hashIdx >= 0 && safe.slice(0, hashIdx) === window.location.pathname) {
      window.history?.pushState?.(window.history.state, "", safe);
      scrollToCommentFragment(body, mb, sessionAbort.signal);
      return;
    }
    if (typeof mb.navigation?.openRoute === "function") {
      void mb.navigation.openRoute(safe);
    } else {
      window.location.assign(safe);
    }
  }

  /**
   * Paint or update the responsive 15 rem right-hand metadata rail beside Conversation,
   * reusing the rendered rail node across tab switches and unchanged polls so avatar images
   * are never rebuilt needlessly.
   *
   * @param {PullModel} model
   */
  function paintMetadataRail(model) {
    if (model.tab !== "" || model.pull === null || model.corePreview) {
      railSlot.hidden = true;
      if (railSlot.firstChild !== null) {
        railSlot.replaceChildren();
      }
      return;
    }
    const meta = describePullMetadata(latestEnvelope, commitTimeline?.projection ?? null);
    if (!meta) {
      railSlot.hidden = true;
      if (railSlot.firstChild !== null) {
        railSlot.replaceChildren();
      }
      railCache = { key: "", node: null };
      return;
    }
    const key = JSON.stringify(meta.rail);
    if (railCache.key !== key) {
      railCache = {
        key,
        node: renderMetadataRail(meta.rail, {
          mb,
          onOpenRoute: openSafeRoute,
        }),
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

  /**
   * Install the provider order around the existing cards. Keep the focused card in
   * place and move its neighbors around it, so even a reordered review keeps focus.
   *
   * That is only while the discussion's own first paint is being made. A projection that
   * answers once it has painted moves nothing that is painted: the commit rows it adds go
   * after everything, in its order, and the cards keep theirs. A missing or unavailable
   * projection leaves what is shown, so a refreshed record keeps its rows until its own
   * projection replaces them.
   *
   * @param {import("./conversation-view.js").UnifiedTimelineProjection | null} projection
   * @param {string} source
   */
  function paintTimeline(projection, source) {
    if (
      discussion === null ||
      discussion.projection === projection ||
      projection === null ||
      projection.state === "unavailable"
    ) {
      return;
    }
    const { description, cards, inserts: previousInserts } = discussion;
    /** @type {Map<string, HTMLElement>} */
    const inserts = new Map();
    discussion.projection = projection;
    discussion.inserts = inserts;
    const sameRepo = mb.repository ? `${mb.repository.owner}/${mb.repository.name}` : null;
    const known = knownLabels(latestEnvelope?.repository_labels);
    const buildNonCardRow = (
      /** @type {import("./conversation-view.js").UnifiedTimelineEvent} */ ev,
      /** @type {number} */ idx,
    ) => {
      if (ev.kind === "commit" && typeof ev.oid === "string") {
        if (inserts.has(ev.oid)) {
          return null;
        }
        const row = commitRow(
          {
            kind: "commit",
            oid: ev.oid,
            subject: text(ev.subject),
            committed_at: typeof ev.committed_at === "string" ? ev.committed_at : null,
            author: typeof ev.author === "string" ? ev.author : null,
            author_avatar_url:
              typeof ev.author_avatar_url === "string" ? ev.author_avatar_url : null,
          },
          source,
          previousInserts,
        );
        return row ? { key: ev.oid, row } : null;
      }
      const key = `ev:${ev.kind}:${ev.id ?? idx}`;
      if (inserts.has(key)) {
        return null;
      }
      const prev = previousInserts.get(key);
      if (prev) {
        retellAges(mb, prev);
        return { key, row: prev };
      }
      const row = renderTimelineEventRow(ev, {
        mb,
        knownLabels: known,
        onOpenRoute: openSafeRoute,
        sameRepo,
      });
      return row ? { key, row } : null;
    };
    if (!discussion.fresh) {
      const convHost = ensureSubTabSlot("conversation").host;
      for (const [idx, event] of projection.events.entries()) {
        if (event.kind === "comment" || event.kind === "review") {
          continue;
        }
        const built = buildNonCardRow(event, idx);
        if (built !== null) {
          const prevNode = previousInserts.get(built.key);
          if (prevNode === undefined) {
            convHost.append(built.row);
          } else if (prevNode !== built.row) {
            convHost.insertBefore(built.row, prevNode);
            prevNode.remove();
          }
          inserts.set(built.key, built.row);
        }
      }
      if (projection.state === "partial") {
        const note =
          previousInserts.get("partial") ??
          h("p", { class: "github-pull-quiet" }, ["Some commits may be missing."]);
        if (!previousInserts.has("partial")) {
          convHost.append(note);
        }
        inserts.set("partial", note);
      }
      for (const [key, node] of previousInserts) {
        if (!inserts.has(key)) {
          node.remove();
        }
      }
      if (shown !== null) {
        paintMetadataRail(shown);
      }
      return;
    }
    const convHost = ensureSubTabSlot("conversation").host;
    const unmatched = new Map(cards);
    /** @type {HTMLElement[]} */
    const ordered = [];
    for (const [idx, event] of projection.events.entries()) {
      if (event.kind === "comment" || event.kind === "review") {
        const key = `${event.kind}/${event.id}`;
        const card = unmatched.get(key);
        if (card !== undefined && !card.pending) {
          ordered.push(card.node);
          unmatched.delete(key);
        }
        continue;
      }
      const built = buildNonCardRow(event, idx);
      if (built === null) {
        continue;
      }
      ordered.push(built.row);
      inserts.set(built.key, built.row);
    }
    for (const { node } of unmatched.values()) {
      ordered.push(node);
    }
    if (projection.state === "partial") {
      const note =
        previousInserts.get("partial") ??
        h("p", { class: "github-pull-quiet" }, ["Some commits may be missing."]);
      ordered.push(note);
      inserts.set("partial", note);
    }
    for (const [key, node] of previousInserts) {
      if (!inserts.has(key)) {
        node.remove();
      }
    }

    const focused = ordered.findIndex((node) => node.contains(document.activeElement));
    let next = ordered[focused];
    for (let index = focused - 1; index >= 0; index -= 1) {
      const node = ordered[index];
      if (next.previousElementSibling !== node) {
        convHost.insertBefore(node, next);
      }
      next = node;
    }
    let previous = ordered[focused] ?? description;
    for (let index = focused + 1; index < ordered.length; index += 1) {
      const node = ordered[index];
      if (previous.nextElementSibling !== node) {
        convHost.insertBefore(node, previous.nextElementSibling);
      }
      previous = node;
    }
    if (shown !== null) {
      paintMetadataRail(shown);
    }
  }

  /**
   * Paint the conversation in place. A section shown before with the same content keeps its
   * node, rendered Markdown and all, and where it is: nothing above the first section that
   * changed moves, and a full record replacing its core preview keeps the description it
   * already shows. Commit rows the timeline placed stay among the cards they follow.
   *
   * @param {PullModel} model
   * @param {ReturnType<typeof livePullChanges>} changes
   */
  function paintConversation(model, changes) {
    const pull = /** @type {NonNullable<PullModel["pull"]>} */ (model.pull);
    texts.clear();
    observer?.disconnect();
    /** @type {Map<string, HTMLElement>} */
    const next = new Map();
    /** @type {HTMLElement[]} */
    const order = [];
    /** @type {HTMLElement[]} */
    const textElements = [];
    /**
     * @param {unknown[]} what Everything the section shows.
     * @param {() => HTMLElement} build
     */
    const section = (what, build) => {
      const key = JSON.stringify(what);
      let node = sections.get(key);
      if (node === undefined || next.has(key)) {
        collecting = [];
        node = build();
        sectionTexts.set(node, collecting);
        collecting = null;
      } else {
        retellAges(mb, node);
      }
      next.set(key, node);
      order.push(node);
      textElements.push(...(sectionTexts.get(node) ?? []));
      return node;
    };
    const activeProjection = commitTimeline?.projection ?? null;
    const pullMeta = describePullMetadata(latestEnvelope, activeProjection);
    lastTimelineEnrichmentKey = JSON.stringify([
      activeProjection?.descriptionEditedAt ?? null,
      activeProjection?.descriptionReactions ?? [],
      activeProjection?.commentMeta ?? null,
      activeProjection?.reviewThreads ?? [],
    ]);
    const rawDescMeta = pullMeta?.description ?? null;
    const descMetaKey =
      rawDescMeta &&
      (rawDescMeta.association !== "none" ||
        rawDescMeta.isBot ||
        rawDescMeta.reactions.length > 0 ||
        rawDescMeta.editedAt !== null)
        ? rawDescMeta
        : null;
    const description = section(
      // A rendered text's links to this pull request show its state, so the state is named.
      [
        "description",
        pull.state,
        pull.author,
        pull.avatar,
        pull.created,
        pull.text,
        pull.truncated,
        descMetaKey,
      ],
      () =>
        descriptionCard(pull, textBlock("body", pull.text, pull.truncated), [
          ...(GUIDED_FENCE.test(pull.text) ? [guideCard(pull.text)] : []),
          ...(STACK_GUIDE_FENCE.test(pull.text) ? [stackGuideCard()] : []),
        ]),
    );
    if (changes.description) {
      highlightShownChange(description);
    }
    /** @type {Map<string, {node: HTMLElement, pending: boolean}>} */
    const cards = new Map();
    if (model.corePreview) {
      section(["discussion pending", model.refreshing], () =>
        h("section", { class: "github-pull-section" }, [
          h("h2", { class: "section-heading" }, ["Discussion"]),
          model.refreshing
            ? pendingSection({ "aria-label": "Loading comments and reviews" })
            : h("p", { class: "github-pull-quiet" }, [
                "Comments and reviews have not been fetched.",
              ]),
        ]),
      );
    }
    for (const item of model.corePreview ? [] : model.timeline) {
      const metaEntry = pullMeta?.cardMeta.get(`${item.kind}/${item.id}`) ?? null;
      const anchorId =
        item.kind === "comment" ? `issuecomment-${item.id}` : `pullrequestreview-${item.id}`;
      const card = section(["card", pull.state, item, metaEntry], () => {
        const head = h("div", { class: "github-pull-card-head" }, [
          authorLabel(mb, item.author, item.avatar),
        ]);
        const bot = botBadge(metaEntry?.isBot);
        if (bot) {
          head.append(" ", bot);
        }
        const role = authorAssociationBadge(metaEntry?.association);
        if (role) {
          head.append(" ", role);
        }
        if (item.author === pull.author) {
          const op = authorAssociationBadge("author");
          if (op) {
            head.append(" ", op);
          }
        }
        // Every event's heading reads alike: the author, a plain verb, and the age, and a
        // review's chip after them only for a state its verb does not say (mb-novh).
        head.append(item.review === null ? " commented " : " reviewed ");
        if (item.at === null) {
          head.append("(pending)");
        } else {
          const link = h(
            "a",
            {
              href: `#${anchorId}`,
              class: "github-comment-permalink",
              "data-tip-text": "Link to comment",
            },
            [age(item.at)],
          );
          link.addEventListener("click", (event) => {
            if (isPlainClick(event)) {
              event.preventDefault();
              window.history?.replaceState?.(window.history.state, "", `#${anchorId}`);
              scrollToCommentFragment(body, mb, sessionAbort.signal);
            }
          });
          head.append(link);
        }
        const edited = editedCue(metaEntry?.editedAt, mb);
        if (edited) {
          head.append(" · ", edited);
        }
        if (item.review !== null && item.review.label !== null) {
          head.append(" ", stateBadge(item.review.state, item.review.label, "review"));
        }
        const built = h(
          "section",
          {
            id: anchorId,
            class: `page-card github-pull-card github-pull-${item.kind} github-pull-event`,
          },
          [head],
        );
        /** @type {HTMLElement[]} */
        const inner = [];
        if (item.text.trim() !== "" || item.kind === "comment") {
          inner.push(textBlock(item.part, item.text, item.truncated));
        }
        const rx = reactionsBar(metaEntry?.reactions, mb);
        if (rx) {
          inner.push(rx);
        }
        if (metaEntry?.isMinimized) {
          built.append(
            minimizedDisclosure(
              metaEntry.minimizedReason,
              h("div", { class: "github-minimized-card-content" }, inner),
            ),
          );
        } else {
          built.append(...inner);
        }
        return built;
      });
      cards.set(`${item.kind}/${item.id}`, {
        node: card,
        pending: item.kind === "review" && (item.at === null || item.review?.state === "PENDING"),
      });
      if (changes.events.has(`${item.kind}/${item.id}`)) {
        highlightShownChange(card);
      }
    }
    if (!model.corePreview && model.reviewComments.length > 0) {
      const threadMeta = model.reviewComments.map((c) => pullMeta?.cardMeta.get(c.part) ?? null);
      section(
        [
          "threads",
          pull.state,
          model.reviewComments,
          model.browse,
          activeProjection?.reviewThreads ?? [],
          threadMeta,
        ],
        () => reviewThreads(model, changes),
      );
    }
    for (const [index, note] of (model.corePreview ? [] : model.notes).entries()) {
      section(["note", index, note], () => notice("warning", [note]));
    }
    // A section the conversation no longer shows takes its texts' diagrams and their links'
    // cards with it.
    const kept = new Set(order);
    for (const node of sections.values()) {
      if (!kept.has(node)) {
        for (const text of sectionTexts.get(node) ?? []) {
          disposeTextDiagrams(text);
        }
        unlinkTexts([node]);
      }
    }
    sections = next;

    const convHost = ensureSubTabSlot("conversation").host;
    const before = discussion;
    const inserts = model.corePreview ? new Map() : (before?.inserts ?? new Map());
    const rows = new Set(inserts.values());
    for (const row of rows) {
      retellAges(mb, row);
    }
    const placed = new Set(order);
    // The conversation slot holds only its sections and commit rows (any held first-paint
    // loading cover sits directly in `body` as a sibling of `.github-pull-subtab`).
    for (const child of [...convHost.childNodes]) {
      const node = /** @type {HTMLElement} */ (child);
      if (!placed.has(node) && !rows.has(node)) {
        node.remove();
      }
    }
    let cursor = convHost.firstChild;
    for (const node of order) {
      while (cursor !== null && cursor !== node && rows.has(/** @type {HTMLElement} */ (cursor))) {
        cursor = cursor.nextSibling;
      }
      if (cursor === node) {
        cursor = cursor.nextSibling;
      } else {
        convHost.insertBefore(node, cursor);
      }
    }
    const sameCards =
      before !== null &&
      before.cards.size === cards.size &&
      [...cards].every(([key, card]) => before.cards.get(key)?.node === card.node);
    discussion = model.corePreview
      ? null
      : {
          description,
          cards,
          inserts,
          projection: sameCards ? before.projection : null,
          fresh: true,
        };
    const painting = discussion;
    // Commits placed in this task are part of this paint; later ones follow what it painted.
    queueMicrotask(() => {
      if (painting !== null) {
        painting.fresh = false;
      }
    });
    askForTexts(textElements);
    paintMetadataRail(model);
    scrollToCommentFragment(convHost, mb, sessionAbort.signal);
  }

  /** @param {PullModel} model @param {ReturnType<typeof livePullChanges>} changes */
  function reviewThreads(model, changes) {
    // Review comments are spaced as the Conversation's events are (mb-w7rt). Its heading's
    // tally sits beside the name after the separator, as every heading's does (the shell's
    // `.heading-tally`, docs/design-system.md, "Heading Tallies").
    const threads = h("section", { class: "github-pull-section github-pull-threads" }, [
      h("h2", { class: "section-heading" }, [
        "Review comments",
        h("span", { class: "heading-tally" }, [
          " ",
          h("span", { class: "heading-tally-dot", "aria-hidden": "true" }, ["·"]),
          " ",
          h("span", { class: "heading-tally-figure" }, [
            mb.formatInteger(model.reviewComments.length),
          ]),
        ]),
      ]),
    ]);
    const pullMeta = describePullMetadata(latestEnvelope, commitTimeline?.projection ?? null);
    const grouped = groupReviewThreads(
      model.reviewComments,
      commitTimeline?.projection?.reviewThreads ?? [],
    );
    /** @param {ReviewCommentItem} comment */
    const buildCommentCard = (comment) => {
      const metaEntry = pullMeta?.cardMeta.get(comment.part) ?? null;
      const anchorId = `discussion_r${comment.id}`;
      const bot = botBadge(metaEntry?.isBot);
      const role = authorAssociationBadge(metaEntry?.association);
      const edited = editedCue(metaEntry?.editedAt, mb);
      const head = h("div", { class: "github-pull-card-head" }, [
        fileLink(comment.path, comment.line, model.browse),
        comment.outdated ? " " : "",
        comment.outdated ? stateBadge("outdated", "outdated", "review") : null,
        " ",
        authorLabel(mb, comment.author, comment.avatar),
        bot ? " " : null,
        bot,
        role ? " " : null,
        role,
        ` ${comment.reply ? "replied" : "commented"} `,
        age(comment.at),
        edited ? " · " : null,
        edited,
      ]);
      const card = h(
        "div",
        {
          id: anchorId,
          class: `page-card github-pull-card${comment.reply ? " github-pull-reply" : ""}`,
        },
        [head],
      );
      if (!comment.reply && comment.hunk !== null) {
        const { earlier, earlierLines, shown: tail } = comment.hunk;
        // One box scrolls all of a hunk sideways, however far it is opened.
        const box = h("div", { class: "github-pull-hunk-box" });
        if (earlierLines > 0) {
          // Native, so the browser opens and closes it and a repaint just closes it.
          const lines = `line${earlierLines === 1 ? "" : "s"}`;
          const plain = hunkLines([{ kind: "context", text: earlier }]);
          // The fold's glyph is `.fold-expander`'s, drawn from `details[open]`.
          const disclosure = h("details", { class: "github-pull-hunk-earlier" }, [
            h("summary", { class: "fold-expander disclosure-toggle" }, [
              h("span", { class: "github-pull-fold-closed" }, [`${earlierLines} earlier ${lines}`]),
              h("span", { class: "github-pull-fold-open" }, [`Hide ${earlierLines} ${lines}`]),
            ]),
            plain,
          ]);
          tintOnFirstOpen(disclosure, plain, earlier, hunkLines);
          box.append(disclosure);
        }
        box.append(hunkLines(tail));
        card.append(box);
        if (comment.hunkTruncated) {
          card.append(notice("warning", ["The start of this hunk was cut."]));
        }
      }
      card.append(textBlock(comment.part, comment.text, comment.truncated));
      const suggestions = extractSuggestionBlocks(comment.text);
      if (suggestions.length > 0) {
        for (const suggestion of suggestions) {
          const originalTail =
            !comment.reply &&
            !suggestion.includes("\n") &&
            comment.hunk &&
            comment.hunk.shown.length > 0
              ? comment.hunk.shown[comment.hunk.shown.length - 1].text
              : null;
          card.append(renderSuggestionPreview(suggestion, originalTail));
        }
      }
      const rx = reactionsBar(metaEntry?.reactions, mb);
      if (rx) {
        card.append(rx);
      }
      if (changes.threads.has(comment.part)) {
        highlightShownChange(card);
      }
      return card;
    };
    for (const thread of grouped) {
      const cards = [buildCommentCard(thread.root), ...thread.replies.map(buildCommentCard)];
      if (thread.resolved) {
        threads.append(
          wrapResolvedThread({
            path: thread.root.path,
            resolvedBy: thread.resolvedBy,
            replyCount: thread.replies.length,
            bodyNode: h("div", { class: "github-resolved-thread-body" }, cards),
            mb,
          }),
        );
      } else {
        for (const card of cards) {
          threads.append(card);
        }
      }
    }
    return threads;
  }

  /** @param {PullModel} model @param {NonNullable<PullModel["pull"]>} pull */
  /** @param {PullModel} model @param {ReturnType<typeof livePullChanges>} changes */
  function paintChecks(model, changes) {
    const summary = model.checks;
    const checksSection = h("section", { class: "github-pull-section" }, [
      h("h2", { class: "section-heading" }, ["Checks"]),
    ]);
    /** Each check's row, in the list's order, so the Merge status section's link to a check
     * finds the row of the item it names (`RequirementLink`'s `at`), whatever their names.
     * @type {HTMLElement[]} */
    let checkRows = [];
    if (summary !== null && (summary.items.length > 0 || summary.listing === true)) {
      // "Some checks are still pending: 3 successful · 1 pending": `gh pr checks`'s headline
      // (`checksSummary`), then a count summary in its parts, painted by the shell's one
      // painter of them (`mb.countPartsNodes`): its numbers bold, and its dots muted and
      // hidden from a screen reader, which is told a comma in each one's place, as a paragraph
      // has no name to say the line in words (docs/design-system.md, "Count Summaries Bold
      // Their Numbers"). A no-break space holds each dot to the count before it, so a line
      // that wraps never starts with one.
      /** @type {MetabrowserCountPart[]} */
      const counted = [
        `${summary.headline}: `,
        ...Object.entries(summary.counts).flatMap(([word, count], at) => [
          ...(at === 0 ? [] : ["\u00a0", CHECKS_SEPARATOR, " "]),
          { number: String(count) },
          ` ${word}`,
        ]),
      ];
      checksSection.append(h("p", { class: "github-pull-quiet" }, mb.countPartsNodes(counted)));
      if (summary.listing === true) {
        // The server counted the head's checks and has not listed them yet: the page's own
        // read lists them, and the counts and the verdict above stand meanwhile.
        checksSection.append(checksListingPending);
      }
      checkRows = summary.items.map((item) =>
        h("li", {}, [
          checkBadge(item),
          h("span", { class: "github-pull-check-said" }, [
            h("span", {}, [item.name]),
            // A rule on the base branch requires it: the compact outlined tag, muted, after the
            // name it qualifies (docs/design-system.md, "Chip Sizes").
            item.required ? h("span", { class: "github-pull-required" }, ["Required"]) : null,
            item.action === null ? null : checkLink(item.action),
            item.detail ? h("span", { class: "github-pull-quiet" }, [item.detail]) : null,
          ]),
        ]),
      );
      if (checkRows.length > 0) {
        checksSection.append(h("ul", { class: "github-pull-checks" }, checkRows));
      }
      for (const at of changes.checks) {
        const row = checkRows[at];
        if (row !== undefined) {
          highlightShownChange(row);
        }
      }
    } else if (summary !== null) {
      checksSection.append(
        h("p", { class: "github-pull-quiet" }, ["No checks or statuses reported."]),
      );
    } else if (model.checkNotes.length === 0) {
      // No status of the head shown yet: a prefetched record reads none, and the page's
      // next ask reads it (`status_missing` in pull_freshness.py).
      checksSection.append(
        model.refreshing
          ? pendingSection({ "aria-label": "Loading checks and statuses" })
          : h("p", { class: "github-pull-quiet" }, ["Checks and statuses have not been fetched."]),
      );
    }
    ensureSubTabSlot("checks").host.replaceChildren(
      ...(model.readiness === null ? [] : [mergeStatus(model, model.readiness, checkRows)]),
      checksSection,
      ...model.checkNotes.map((note) => notice("warning", [note])),
    );
  }

  /**
   * The Checks tab's Merge status section, which opens it (docs/design-system.md, "On the
   * Pull Request Page"): the verdict's chip and its sentence, then a row for each requirement, its
   * chip (`requirementBadge`), the server's sentence, and its link, and auto-merge's row while
   * it is on.
   *
   * @param {PullModel} model
   * @param {ReadinessModel} readiness
   * @param {ReadonlyArray<HTMLElement>} checkRows Each check's row in the list below, in its order.
   */
  function mergeStatus(model, readiness, checkRows) {
    const { verdict, tone, label } = readiness;
    const rows = h("ul", { class: "github-pull-requirements" });
    for (const row of readiness.rows) {
      rows.append(
        h("li", { "data-kind": row.kind }, [
          requirementBadge(row),
          // The sentence and its link share the row's second column, the link after the
          // sentence on its line, as a check's action follows its name.
          h("span", { class: "github-pull-requirement-said" }, [
            h("span", {}, [row.summary]),
            row.link === null ? null : requirementAnchor(model, row.link, checkRows),
          ]),
        ]),
      );
    }
    if (readiness.autoMerge !== null) {
      rows.append(
        h("li", { "data-kind": "auto_merge" }, [
          h("span", { class: "github-pull-requirement-said" }, [
            h("span", {}, [readiness.autoMerge]),
          ]),
        ]),
      );
    }
    return h("section", { class: "github-pull-section github-pull-merge-status" }, [
      h("h2", { class: "section-heading" }, ["Merge status"]),
      h("p", { class: "github-pull-verdict" }, [
        readinessBadge({ verdict, tone, label }),
        readiness.sentence === null ? null : h("span", {}, [readiness.sentence]),
      ]),
      ...(rows.children.length === 0 ? [] : [rows]),
    ]);
  }

  /**
   * A requirement's link (`RequirementLink`): to a check in the list below, which it brings
   * into view and focuses, to a tab of this page, or to GitHub, as a check's action is.
   *
   * @param {PullModel} model
   * @param {RequirementLink} link
   * @param {ReadonlyArray<HTMLElement>} checkRows
   */
  function requirementAnchor(model, link, checkRows) {
    if (link.kind === "tab") {
      const anchor = pageLink(
        { number, tab: routeForTab(link.tab, model.pull?.text ?? null) },
        "",
        [link.label],
      );
      anchor.setAttribute("aria-label", link.name);
      return anchor;
    }
    if (link.kind !== "check") {
      return checkLink(link);
    }
    const row = checkRows[link.at];
    if (row === undefined) {
      return null;
    }
    // The row takes focus, not the tab order, so a reader is put where the link said.
    row.setAttribute("tabindex", "-1");
    const anchor = h("a", { href: `/pull/${number}/checks`, "aria-label": link.name }, [
      link.label,
    ]);
    anchor.addEventListener("click", (event) => {
      if (listening.signal.aborted || !isPlainClick(event)) {
        return;
      }
      event.preventDefault();
      row.scrollIntoView({ block: "nearest" });
      row.focus({ preventScroll: true });
    });
    return anchor;
  }

  /** Settles when the diff last asked for has mounted, or was replaced. */
  let diffMounted = Promise.resolve();
  /** An explicit Files refresh waiting for its job; metadata polls alone never remount.
   * @type {{left: string, right: string, route?: string} | null}
   */
  let filesRefresh = null;
  /** Unified live-comparison state for Changes and Docs (`transitionLiveComparison`).
   * @type {PullComparisonState} */
  let changesState = NO_PULL_COMPARISON;
  const transitionComparison =
    mb.transitionLiveComparison ?? window.metabrowser.transitionLiveComparison;
  /** Whether the keeper holds the place of a diff the one mounting replaces. */
  let keptThrough = false;

  /** @param {"docs" | "files"} which */
  function disposeDiffSlot(which) {
    if (activeSubTabId === which) {
      cancelCurrentFileBridge();
      unwatchCurrentFile?.();
      unwatchCurrentFile = null;
      reportCurrentFile(null);
    }
    const slot = diffSlots[which];
    slot.claim += 1;
    slot.renderAbort?.abort();
    slot.renderAbort = null;
    slot.handle?.dispose?.();
    slot.handle = null;
    slot.host = null;
    slot.for = null;
    const sub = subTabSlots.get(which);
    if (sub !== undefined) {
      sub.handle = null;
      sub.mounted = false;
      sub.dirty = true;
      sub.suspended = false;
      sub.themeDirty = false;
      sub.renderedKey = null;
      sub.host.replaceChildren();
    }
  }

  function disposeAllDiffs() {
    disposeDiffSlot("docs");
    disposeDiffSlot("files");
  }

  function makePrefetch() {
    return createComparisonPrefetch({
      // The diff plugin spells the address, so the request `mountDiff` would make is this
      // one, byte for byte, and the browser's cache answers a Back from it.
      load: diffComparisonLoader(mb),
      warm(comparison) {
        // The shared changed-files tree every diff draws its paths and summary with, so Changes
        // never waits for it after its comparison (docs/dev-workflow.md, Asset Loading Tiers).
        void mb.loadChangedFilesTree().catch(() => {});
        // The diff's own on-demand modules too, the View file controls and the File type
        // filter, which its render otherwise imports and awaits after the key opens Changes.
        mb.ensureKindAssets("diff").then(
          () => {
            const view = /** @type {{preloadChanges?: (comparison: object) => void} | null} */ (
              mb.getRegisteredView("diff", "diff")
            );
            view?.preloadChanges?.({
              left: comparison.left,
              right: comparison.right,
              base_policy: "merge_base",
              branch: /** @type {{branch?: object | null}} */ (comparison).branch ?? null,
            });
          },
          () => {},
        );
      },
      // What it read is the page's Diff summary too, on every tab (mb-pb35); a read on its way
      // holds the summary's placeholder, and one that failed leaves its row empty (mb-onr2). A
      // comparison the document keeps is handed over in the paint that shows its record, so the
      // summary is drawn in that paint once the diff's view is registered, as it is after any
      // first read (mb-neg9). Its first screen's Markdown is this page's own to ask for, once it
      // is idle. The files it changes are what a text's links to them open (`learnChangedPaths`).
      reading: (comparison) => summaryReading(comparison),
      loaded(comparison, payload) {
        learnChangedPaths(comparison, payload);
        if (mb.getRegisteredView("diff", "diff")) {
          showSummary(comparison, payload);
          askMarkdown(comparison, payload);
        } else {
          void mb.ensureKindAssets("diff").then(
            () => {
              showSummary(comparison, payload);
              askMarkdown(comparison, payload);
            },
            () => summaryUnavailable(comparison),
          );
        }
      },
      failed: (comparison) => summaryUnavailable(comparison),
      schedule: (callback) =>
        typeof warmup?.registerWarmup === "function"
          ? warmup.registerWarmup("T3", `pull:${number}:diff`, ({ signal: s }) => callback(s), {
              scope: `pull:${number}`,
              timeoutMs: PREFETCH_IDLE_TIMEOUT_MS,
            })
          : mb.whenIdle(() => void callback(), { timeout: PREFETCH_IDLE_TIMEOUT_MS }),
      cancel: (cancel) => /** @type {() => void} */ (cancel)(),
      isVisible: () => !pageSuspended && document.visibilityState === "visible",
    });
  }

  function makeDocsPrefetch() {
    return createComparisonPrefetch({
      load: diffComparisonLoader(mb),
      warm() {
        void mb.ensureKindAssets("diff").catch(() => {});
      },
      loaded(comparison, payload) {
        askMarkdown(comparison, payload, "prefer-full");
      },
      schedule: (callback) =>
        typeof warmup?.registerWarmup === "function"
          ? warmup.registerWarmup("T3", `pull:${number}:docs`, ({ signal: s }) => callback(s), {
              scope: `pull:${number}`,
              timeoutMs: PREFETCH_IDLE_TIMEOUT_MS,
            })
          : mb.whenIdle(() => void callback(), { timeout: PREFETCH_IDLE_TIMEOUT_MS }),
      cancel: (cancel) => /** @type {() => void} */ (cancel)(),
      isVisible: () => !pageSuspended && document.visibilityState === "visible",
    });
  }

  let prefetch = makePrefetch();
  let docsPrefetch = makeDocsPrefetch();

  /**
   * A changed file at its address, `/pull/<n>/files/<path>`, the route a press on it in the
   * Pulls tab's tree takes, so the address names it and Back returns to where the reader was.
   * A path the route cannot spell, as one with a backslash, which Git allows in a name, has no
   * address: the diff goes to it in place instead.
   *
   * @param {string} path
   */
  function openChangedFile(path) {
    const opened = /** @type {{then?: unknown} | null | undefined} */ (
      open({ number, tab: "files", file: path, replace: false, jumped: false })
    );
    if (opened && typeof opened.then === "function") {
      void Promise.resolve(opened).then(undefined, () => goToFileInPlace(path));
    } else {
      goToFileInPlace(path);
    }
  }

  /**
   * Go to a changed file that has no address: the diff jumps to it in place, or, with no diff
   * mounted, as on Conversation and Checks, Changes opens at the page's own address and its
   * diff goes to the file once it mounts (`landFile`), so the press is not lost (A8 of review
   * A on #470).
   *
   * @param {string} path
   */
  function goToFileInPlace(path) {
    if (
      listening.signal.aborted ||
      (activeSubTabId === "files" && diffSlots.files.handle !== null)
    ) {
      jumpTo(path);
      return;
    }
    wantedFile = path;
    void Promise.resolve(open({ number, tab: "files", replace: false, jumped: false })).catch(
      () => {},
    );
  }

  /**
   * The page's Diff summary: the comparison it is drawn for, or being drawn for, the claim of
   * its latest draw, and the mount in the row.
   */
  let summaryShown = {
    key: "",
    claim: 0,
    handle: /** @type {{suspend?: () => void, resume?: () => void, dispose: () => void} | null} */ (
      null
    ),
  };
  /**
   * The comparison whose last read drew no Diff summary, whose row is left empty until a
   * read of it starts again (mb-pb35, mb-onr2).
   */
  let summaryFailed = "";
  const loadPullSize = pullSizeLoader();
  /** The file count of the Diff summary drawn, by its comparison, for the size line. */
  let summaryFiles = { key: "", files: /** @type {number | null} */ (null) };
  /**
   * The cached changed-files list's brief line, drawn in the Diff summary's row while the
   * comparison is on its way or read (pull-summary-brief.js, mb-z8ea), and the line drawn,
   * by the list's generation and the tree's breakdown having loaded. An SDK without the
   * change line's painters has none.
   */
  const summaryBrief =
    typeof mb.changeLine === "function" &&
    typeof mb.changeLineNodes === "function" &&
    typeof mb.countPartsNodes === "function" &&
    typeof mb.formatInteger === "function"
      ? createSummaryBrief({
          async read(asked, signal) {
            const response = await fetch(`${PULL_FILES_SUMMARY_ROUTE}?numbers=${asked}`, {
              signal,
            });
            return { status: response.status, body: response.ok ? await response.json() : null };
          },
          // What the line is painted with, as the summary that replaces it is: the diff
          // plugin's styles and the changed-files tree, whose breakdown says its letters.
          async ready() {
            const [, tree] = await Promise.all([
              mb.ensureKindAssets("diff"),
              mb.loadChangedFilesTree(),
            ]);
            return tree.statusBreakdown;
          },
          changed: () => paintSummaryWait(shown),
        })
      : null;
  let briefShown = {
    key: "",
    node: /** @type {HTMLElement | null} */ (null),
    files: /** @type {number | null} */ (null),
  };
  // Asked as the page mounts: a page opened from a Pulls row has the row's line in the
  // document's memory, by the repository its envelope names; any other asks the route once.
  const readerSource = /** @type {{source?: unknown} | null | undefined} */ (
    ctx.reader?.initial?.body
  )?.source;
  summaryBrief?.want(number, typeof readerSource === "string" ? readerSource : null);

  /**
   * The brief line for what *model*'s Diff summary is drawn for, or null: on Changes the
   * mounted diff's comparison, else the record's, or the record's or core's head and base
   * branch before it has one (`briefMatches`). The node drawn is kept while its list is the
   * same, so a repaint moves nothing.
   *
   * @param {PullModel | null} model
   */
  function briefFor(model) {
    const activeFor =
      model?.tab === "docs"
        ? diffSlots.docs.for
        : model?.tab === "files"
          ? diffSlots.files.for
          : null;
    const compared = activeFor ?? model?.comparison ?? null;
    const summary =
      summaryBrief?.summary({
        head: compared?.right ?? model?.head ?? null,
        base: compared?.left ?? null,
        baseRef: model?.baseRef ?? null,
      }) ?? null;
    if (summary === null || summaryBrief === null) {
      return null;
    }
    const breakdown = summaryBrief.breakdown();
    const key = `${summary.generation}:${summary.head}:${breakdown === null ? 0 : 1}`;
    if (briefShown.key !== key || briefShown.node === null) {
      briefShown = { key, node: briefLine(mb, h, summary, breakdown), files: summary.files };
    }
    return briefShown.node;
  }
  /**
   * The comparison whose first screen's Markdown this page asked for, and how to stop it, for
   * Changes' view and for Docs'.
   *
   * @type {Record<"concise" | "prefer-full", {key: string, controller: AbortController | null}>}
   */
  const markdownAsked = {
    concise: { key: "", controller: null },
    "prefer-full": { key: "", controller: null },
  };

  /**
   * Ask, once the browser is idle, for the first screen's rendered Markdown of *comparison*,
   * whose answer is *raw*, in the *view* its tab opens a document in, so the tab finds it
   * kept: Changes' Concise for the whole comparison, Docs' `prefer-full` for its documents.
   * It is asked apart from the comparison, which the document keeps for later pages and
   * whose request outlives this one, under a controller of this page's: a page that goes,
   * or a newer comparison, stops the rest. A comparison with no rendered route asks for
   * nothing.
   *
   * @param {{left: string, right: string, route?: string, rendered_route?: string}} comparison
   * @param {unknown} raw
   * @param {"concise" | "prefer-full"} [opens]
   */
  function askMarkdown(comparison, raw, opens = "concise") {
    const key = comparisonKey(comparison);
    const slot = markdownAsked[opens];
    if (listening.signal.aborted || comparison.rendered_route === undefined || slot.key === key) {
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
      const asked = {
        left: comparison.left,
        right: comparison.right,
        base_policy: "merge_base",
        ...(comparison.route === undefined ? {} : { route: comparison.route }),
        rendered_route: comparison.rendered_route,
      };
      return Promise.resolve(view.prefetchMarkdown(asked, raw, controller.signal, opens))
        .catch(() => {})
        .finally(() => {
          warmSignal?.removeEventListener("abort", onWarmAbort);
        });
    };
    const cancel =
      typeof warmup?.registerWarmup === "function"
        ? warmup.registerWarmup(
            "T3",
            `pull:${number}:md:${opens}`,
            ({ signal: s }) => runPrefetch(s),
            {
              scope: `pull:${number}`,
              timeoutMs: PREFETCH_IDLE_TIMEOUT_MS,
            },
          )
        : mb.whenIdle(() => void runPrefetch(undefined), { timeout: PREFETCH_IDLE_TIMEOUT_MS });
    controller.signal.addEventListener("abort", () => cancel(), { once: true });
  }

  /**
   * A wait the event log hears of only when it is late (static/event-reports.js, `wait`).
   * The reporter is an on-demand bundle, which may arrive after the wait began, so it is
   * told when the wait began; a wait over before it arrives was not late.
   *
   * @param {string} name
   * @param {{onLate?: (ms: number) => void}} [options]
   */
  function reportedWait(name, options = {}) {
    const startedAt = performance.now();
    /** @type {MetabrowserEventWait | null} */
    let handle = null;
    let ended = false;
    loadEventReports().then(
      () => {
        if (!ended && !listening.signal.aborted) {
          handle =
            mb.eventReports?.wait(name, { ...options, startedAt, detail: { number } }) ?? null;
        }
      },
      () => {},
    );
    return {
      /** @param {MetabrowserEventOutcome} [outcome] */
      end(outcome = "ok") {
        if (!ended) {
          ended = true;
          handle?.end(outcome);
        }
      },
    };
  }

  /** The `event-reports` bundle, which the shell asks for after the first usable tree. */
  const loadEventReports = () =>
    typeof mb.ensureAsset === "function"
      ? Promise.resolve(mb.ensureAsset("event-reports"))
      : Promise.resolve();

  /** @type {{end: (outcome?: MetabrowserEventOutcome) => void} | null} */
  let summaryWait = null;
  /** @type {{end: (outcome?: MetabrowserEventOutcome) => void} | null} */
  let refreshWait = null;

  /**
   * The Diff summary's row holds its placeholder while the reader is waiting; the event log
   * hears of it if the wait runs late (surfacing in the Cloud Status popover). It ends when
   * the row holds anything else: the summary (`ok`), nothing after a read that drew none
   * (`failed`), or the brief line or nothing because nothing is coming (`cancelled`).
   */
  function noteSummaryWait() {
    const held = summaryRow.firstChild;
    const waiting = held === summaryPending;
    if (waiting && summaryWait === null && !listening.signal.aborted) {
      summaryWait = reportedWait("githubPull:diffSummary");
    } else if (!waiting && summaryWait !== null) {
      summaryWait.end(
        summaryShown.handle !== null ? "ok" : summaryFailed !== "" ? "failed" : "cancelled",
      );
      summaryWait = null;
    }
  }

  /**
   * A refresh of what is shown runs: the event log hears of it if it runs late, and how it
   * ended.
   *
   * @param {PullModel} model
   */
  function noteRefreshWait(model) {
    if (model.refreshing && refreshWait === null && !listening.signal.aborted) {
      refreshWait = reportedWait("githubPull:refresh");
    } else if (!model.refreshing && refreshWait !== null) {
      refreshWait.end(model.failure !== null && model.failureHold !== true ? "failed" : "ok");
      refreshWait = null;
    }
  }

  /**
   * The Diff summary's row while no summary is drawn in it (mb-onr2). It waits on the read in
   * flight: on Changes the mounted diff's, which the summary is drawn from, and on every other
   * tab the record's comparison, which the prefetch reads; before the page has a comparison,
   * on one coming (`comparisonComing`). While it waits, the row holds the pending placeholder,
   * the same node from a core preview through its record to the read, so the wait has one
   * quiet period and one pulse; it is empty when nothing is coming or the read it waits on drew
   * no summary, so a placeholder never outlives its wait. A summary drawn stays while a newer
   * comparison is read, as content already shown does ("Refreshing Content"). The summary
   * replaces the placeholder in the row, which keeps its height.
   *
   * @param {PullModel | null} model
   */
  function paintSummaryWait(model) {
    if (summaryShown.handle !== null || listening.signal.aborted) {
      noteSummaryWait();
      return;
    }
    const awaited =
      model === null
        ? null
        : model.tab === "docs"
          ? diffSlots.docs.for
          : model.tab === "files"
            ? diffSlots.files.for
            : model.comparison;
    const waits =
      awaited === null
        ? model?.comparisonComing === true
        : comparisonKey(awaited) !== summaryFailed;
    // The cached list's line for the head the page knows takes the placeholder's place, and
    // stays when the wait ends with no summary; another head's is never shown.
    const brief = briefFor(model);
    const holds = brief ?? (waits ? summaryPending : null);
    if (holds !== null) {
      if (summaryRow.firstChild !== holds || summaryRow.childNodes.length !== 1) {
        summaryRow.replaceChildren(holds);
      }
    } else {
      summaryPending.remove();
      briefShown.node?.remove();
    }
    paintSize(model);
    noteSummaryWait();
  }

  /**
   * The size line for *model*: the commits, the file count of the Diff summary drawn or of
   * the cached list's brief line, and, once `size_route` answers, what the comparison pushes
   * and its patch's size. While the summary's row waits with no count, this row holds the
   * placeholder too; with nothing coming it is empty. A size is drawn only for the comparison
   * whose files the line counts.
   *
   * @param {PullModel | null} model
   */
  function paintSize(model) {
    if (listening.signal.aborted) {
      return;
    }
    const comparison = model?.comparison ?? null;
    const key = comparison === null ? "" : comparisonKey(comparison);
    const drawn = summaryShown.handle !== null;
    const files = drawn
      ? summaryFiles.key === summaryShown.key
        ? summaryFiles.files
        : null
      : summaryRow.firstChild === briefShown.node && briefShown.node !== null
        ? briefShown.files
        : null;
    if (files === null) {
      delete sizeRow.dataset.sizeKey;
      const waits = summaryRow.firstChild === summaryPending;
      if (waits ? sizeRow.firstChild !== sizePending : sizeRow.firstChild !== null) {
        sizeRow.replaceChildren(...(waits ? [sizePending] : []));
      }
      return;
    }
    const route = comparison?.size_route;
    const size =
      route === undefined || (drawn && summaryShown.key !== key) ? null : pullSize(route, model);
    const commits = model?.pull?.commits ?? null;
    paintSizeLine(mb, sizeRow, {
      ...(commits === null ? {} : { commits }),
      files,
      pushedBytes: size?.pushed_bytes ?? null,
      diffBytes: size?.diff_bytes ?? null,
    });
  }

  /**
   * The size *route* answered, kept across the document in `documentPullSizes` (shared with
   * Pulls panel warming), or null while it is on its way or failed; concurrent callers join
   * one fetch and a measured answer repaints the size line for the page shown.
   *
   * @param {string} route
   * @param {PullModel | null} model
   * @returns {{pushed_bytes: number | null, diff_bytes: number | null} | null}
   */
  function pullSize(route, model) {
    const kept = documentPullSizes.held(route);
    if (kept !== undefined) {
      return kept;
    }
    void documentPullSizes
      .read(route, (signal) => loadPullSize(route, signal), listening.signal)
      .then((size) => {
        if (size !== null && !listening.signal.aborted) {
          paintSize(shown ?? model);
        }
      })
      .catch(() => {
        // The line says its counts without a size; the next page asks again.
      });
    return null;
  }

  /**
   * *comparison* was read, or could not be, and drew no Diff summary: its row is empty, the
   * placeholder gone with its wait (mb-onr2). A summary of an earlier comparison is not left
   * in the row either, where it would read as this one's (A1 of review A on #470), when
   * *comparison* is the one the page shows; the next read of it draws it. A draw of this
   * comparison already under way answers for itself, and a failure of another comparison, as
   * an older one Changes shows while it is repaired, empties nothing.
   *
   * @param {{left: string, right: string, route?: string}} comparison
   */
  function summaryUnavailable(comparison) {
    if (listening.signal.aborted) {
      return;
    }
    const key = comparisonKey(comparison);
    summaryFailed = key;
    const current = shown?.comparison ?? null;
    if (current !== null && comparisonKey(current) === key && summaryShown.key !== key) {
      clearSummary();
    }
    paintSummaryWait(shown);
  }

  /**
   * A read of *comparison* starts: the prefetch's, or a Changes diff's, a Retry's included.
   * One whose last read drew no summary is waited for again.
   *
   * @param {{left: string, right: string, route?: string}} comparison
   */
  function summaryReading(comparison) {
    if (listening.signal.aborted) {
      return;
    }
    if (summaryFailed === comparisonKey(comparison)) {
      summaryFailed = "";
    }
    paintSummaryWait(shown);
  }

  /** Empty the summary's row, which keeps its held height, so nothing moves. */
  function clearSummary() {
    summaryShown.handle?.dispose();
    summaryShown = { key: "", claim: summaryShown.claim + 1, handle: null };
    summaryRow.replaceChildren();
    paintSize(shown);
    noteSummaryWait();
  }

  /**
   * Draw the page's Diff summary for *comparison* from what was read of it, once per
   * comparison, whichever read comes first: the prefetch, on any tab but Changes, or the
   * Changes diff's own. It is drawn out of sight and put in the header's held row in one
   * step, so it moves nothing; a newer comparison's replaces it the same way. One that draws
   * nothing, or fails, empties the row rather than leave an earlier comparison's there.
   *
   * @param {{left: string, right: string, route?: string}} comparison
   * @param {unknown} raw
   */
  function showSummary(comparison, raw) {
    const key = comparisonKey(comparison);
    if (listening.signal.aborted || summaryShown.key === key) {
      return;
    }
    if (raw === undefined || raw === null) {
      summaryUnavailable(comparison);
      return;
    }
    const view =
      /** @type {{summary?: (slot: HTMLElement, ctx: {raw: unknown, openFile: (path: string) => void}) => Promise<{suspend?: () => void, resume?: () => void, dispose: () => void} | null>} | null} */ (
        mb.getRegisteredView("diff", "diff")
      );
    if (typeof view?.summary !== "function") {
      summaryUnavailable(comparison);
      return;
    }
    const claim = summaryShown.claim + 1;
    summaryShown = { ...summaryShown, key, claim };
    const stage = h("div", {});
    void view.summary(stage, { raw, openFile: openChangedFile }).then(
      (handle) => {
        if (listening.signal.aborted || summaryShown.claim !== claim) {
          handle?.dispose();
          return;
        }
        if (handle === null) {
          clearSummary();
          summaryUnavailable(comparison);
          return;
        }
        summaryShown.handle?.dispose();
        summaryShown = { key, claim, handle };
        if (pageSuspended) {
          handle.suspend?.();
        }
        summaryFiles = { key, files: manifestFiles(raw) };
        // In place of the placeholder or an older summary, in one step.
        summaryRow.replaceChildren(...stage.childNodes);
        paintSize(shown);
        noteSummaryWait();
      },
      () => {
        if (!listening.signal.aborted && summaryShown.claim === claim) {
          clearSummary();
          summaryUnavailable(comparison);
        }
      },
    );
  }

  /**
   * The comparison is read on every tab but Changes, which reads it itself: the page's Diff
   * summary is drawn from it (mb-pb35). A page opened out of sight asks once it is shown.
   *
   * @param {PullModel} model
   */
  function wantComparison(model) {
    if (model.pull !== null && model.tab !== "files" && model.comparison !== null) {
      // The summary is the whole comparison's, on Docs too.
      prefetch.want(model.comparison);
    }
    // Docs, once the comparison is known to change a document.
    if (
      model.pull !== null &&
      model.tab !== "docs" &&
      model.comparison !== null &&
      docsChanged === true
    ) {
      docsPrefetch.want({ ...model.comparison, group: DOCS_GROUP });
    }
  }

  /**
   * Docs is offered only where the comparison changes a document: shown until its File
   * type counts say none changed, so the usual pull request's tab bar never moves, and
   * kept while the reader is on it, whose empty state says so.
   *
   * @param {PullModel} model
   */
  function showDocsTab(model) {
    const docs = tabLinks.find(({ id }) => id === "docs")?.link;
    if (docs) {
      docs.hidden = docsChanged === false && model.tab !== "docs";
    }
  }

  /**
   * Ask once per comparison whether it changes a document (`changesDocuments`), through the
   * diff view's `typeCounts`, at the comparison's own address with `view=types`.
   *
   * @param {PullModel} model
   */
  function askDocs(model) {
    const comparison = model.pull === null ? null : model.comparison;
    if (comparison === null) {
      return;
    }
    const key = JSON.stringify([comparison.left, comparison.right, comparison.route ?? ""]);
    if (key === docsFor) {
      return;
    }
    docsAsking?.abort();
    const asking = new AbortController();
    docsAsking = asking;
    docsFor = key;
    docsChanged = null;
    listening.signal.addEventListener("abort", () => asking.abort(), { once: true });
    void mb
      .ensureKindAssets("diff")
      .then(() => {
        const view = /** @type {MetabrowserPublicViewSpec | null} */ (
          mb.getRegisteredView("diff", "diff")
        );
        if (asking.signal.aborted || typeof view?.typeCounts !== "function") {
          return null;
        }
        return view.typeCounts(
          {
            left: comparison.left,
            right: comparison.right,
            base_policy: "merge_base",
            ...(comparison.route === undefined ? {} : { route: comparison.route }),
          },
          asking.signal,
        );
      })
      .then(
        (counts) => {
          if (asking.signal.aborted || docsFor !== key) {
            return;
          }
          docsChanged = changesDocuments(counts);
          if (shown !== null) {
            showDocsTab(shown);
            wantComparison(shown);
          }
        },
        // A count that did not come leaves Docs shown, as before it was asked.
        () => {},
      );
  }

  /** What this history entry remembers of its diff, for a page first mounting one on it. */
  function entryMemory() {
    // The entry's memory is kept with its place: by a page in the pane that scrolls.
    return changesState.drawn === null && pane !== null
      ? rememberedChanges(window.history.state?.[CHANGES_KEY])
      : null;
  }

  /**
   * Hold the reader's place through a diff's replacement, in its file where the next diff
   * has it. Held and written before the body is emptied: the pane then clamps to its top,
   * which arrives as a scroll, and with nothing held that top would be written as the
   * reader's place for as long as the next comparison takes to read, where the reload a
   * followed pin makes would land on it (A3 of review A on #745). While no diff is mounted,
   * as while the one being replaced is still read, the body has nothing to measure, and the
   * place is the one already kept (`holdThrough`).
   */
  function keepPlaceThrough() {
    if (place !== null) {
      place.keeper.holdThrough(activeDiffSlot()?.handle !== null);
      keptThrough = true;
    }
  }

  /** The way back a followed diff's note offers: the diff it replaced, which then stays. */
  function showEarlier() {
    if (changesState.followed === null || listening.signal.aborted) {
      return;
    }
    const latest =
      shown?.comparison != null ? pullComparisonItem(shown.comparison) : changesState.drawn;
    const next = transitionComparison(changesState, { type: "goBack", offer: latest });
    if ((next.action !== "goBack" && next.action !== "follow") || next.drawn === null) {
      return;
    }
    changesState = next;
    // An explicit choice of the earlier diff ends an older repair's hold on Changes.
    filesRefresh = null;
    const which = shown?.tab === "docs" ? "docs" : "files";
    disposeDiffSlot(which === "docs" ? "files" : "docs");
    keepPlaceThrough();
    diffMounted = mountDiff(next.drawn, which);
  }

  /** Adopt the latest offered comparison, clearing the pin and offer.
   * @param {PullComparisonItem} offered
   */
  function takeLatestChanges(offered) {
    const next = transitionComparison(changesState, {
      type: "takeLatest",
      target: offered,
      keepEarlier: true,
    });
    changesState = next;
    const which = shown?.tab === "docs" ? "docs" : "files";
    if (next.action === "takeLatest" && next.drawn !== null) {
      disposeDiffSlot(which === "docs" ? "files" : "docs");
      keepPlaceThrough();
      diffMounted = mountDiff(next.drawn, which);
    } else {
      rememberChanges();
    }
    const diffSubHost = subTabSlots.get(which)?.host ?? body;
    diffSubHost.querySelector(".github-pull-newer-offer")?.remove();
    paintFollowed(which);
  }

  /** Whether the address is this page's entry on a tab that shows the diff (`diffTab`). */
  function onDiffRoute() {
    return TABS.some((tab) => diffTab(tab) && onPageRoute(window.location.pathname, number, tab));
  }

  /**
   * What this entry's diff shows, for a page loaded again on it (`rememberedChanges`).
   * Changes and Docs draw one comparison and both follow a moved head, so an entry on
   * either remembers it, the diff its note names, and the reader's choice (mb-mzcj).
   */
  function rememberChanges() {
    // History can move on before this page is told, as for a place (`keepPlace`).
    if (pane === null || !onDiffRoute()) {
      return;
    }
    const memory = {
      shown: shownComparison(changesState.drawn),
      from: shownComparison(changesState.followed),
      chosen: changesState.pinned,
    };
    // An entry that already holds it is not written again: the host lands the page more
    // often than the memory changes, and Safari limits how often `replaceState` may run.
    if (JSON.stringify(window.history.state?.[CHANGES_KEY]) !== JSON.stringify(memory)) {
      window.history.replaceState({ ...window.history.state, [CHANGES_KEY]: memory }, "");
    }
  }

  /**
   * The host landed this page on an address of its own without mounting a diff, where the
   * memory is otherwise written. A key's walk of the Pulls tab's changed files replaces the
   * entry once it stops, and a click on a file or a tab pushes one, each with no state, so
   * the reload a followed pin makes there would lose the note and the reader's choice
   * (mb-eg5f). The diff mounted is what the entry remembers; with none mounted yet, the
   * mount writes it.
   */
  function rememberLanded() {
    if (activeDiffSlot()?.for !== null) {
      rememberChanges();
    }
  }

  /** @param {ShownComparison & {branch?: {ref: string | null} | null}} comparison @param {string} [tab] */
  async function mountDiff(comparison, tab = shown?.tab ?? "files") {
    if (listening.signal.aborted) {
      return;
    }
    /** @type {"docs" | "files"} */
    const which = tab === "docs" ? "docs" : "files";
    disposeDiffSlot(which);
    const sub = ensureSubTabSlot(which);
    const slot = diffSlots[which];
    const claim = ++slot.claim;
    const renderAbort = new AbortController();
    slot.renderAbort = renderAbort;
    const onListenAbort = () => renderAbort.abort();
    listening.signal.addEventListener("abort", onListenAbort, { once: true });
    // The diff's host, with progress kept below it so it cannot move the diff's first row
    // (`holdDiff`, which a stack's page holds its diff with too).
    // Docs is the comparison's documents alone, drawn whole: the whole comparison, which
    // the page's Diff summary describes, is read apart from it, as on Conversation.
    const docs = which === "docs";
    // A comparison the document keeps is in hand, and what the diff then waits on is the
    // browser's own drawing, which the progress block waits longer for (`holdDiff`).
    const held = holdDiff(sub.host, {
      inHand:
        documentComparisons.held(
          comparisonKey(docs ? { ...comparison, group: DOCS_GROUP } : comparison),
        ) !== undefined,
    });
    const { host, loading } = held;
    slot.host = host;
    slot.for = comparison;
    rememberChanges();
    if (docs) {
      prefetch.want(comparison);
    } else {
      // The page's Diff summary waits on this diff's read now, a Retry's too (mb-onr2).
      summaryReading(comparison);
    }
    const owns = () =>
      !listening.signal.aborted &&
      !renderAbort.signal.aborted &&
      slot.claim === claim &&
      slot.host === host;
    // Whether the diff read its document, which the page's Diff summary is drawn from: a
    // diff that could not leaves the summary's row empty rather than pending (mb-onr2).
    let documented = false;
    // Whether Docs found no document, which then points the reader to Changes.
    let emptied = false;
    try {
      const raw = docs
        ? docsPrefetch.take({ ...comparison, group: DOCS_GROUP })
        : prefetch.take(comparison);
      await mb.ensureKindAssets("diff");
      if (!owns()) {
        return;
      }
      const view = mb.getRegisteredView("diff", "diff");
      if (!view) {
        host.textContent = "Changes could not be shown. Reload the page to try again.";
        if (!docs) {
          summaryUnavailable(comparison);
        }
        return;
      }
      const prefetched = await raw;
      if (!owns()) {
        return;
      }
      // A comparison with rendered Markdown is laid out out of sight from its first draw until
      // its first screen's Markdown waits no more, at most its bound; progress stays below.
      const holds = comparison.rendered_route !== undefined;
      if (holds) {
        held.hold();
      }
      const handle = /** @type {DiffSlotState["handle"]} */ (
        await mb.perf.measureAsync(
          "githubPull:filesRender",
          async () =>
            view.render(host, {
              comparisonSignal: renderAbort.signal,
              comparison: {
                left: comparison.left,
                right: comparison.right,
                base_policy: "merge_base",
                ...(comparison.route === undefined ? {} : { route: comparison.route }),
                ...(comparison.image_route === undefined
                  ? {}
                  : { image_route: comparison.image_route }),
                ...(comparison.rendered_route === undefined
                  ? {}
                  : { rendered_route: comparison.rendered_route }),
                // A pull request's comparison: what its View on branch opens, if anything.
                branch: comparison.branch ?? null,
              },
              ...(prefetched === undefined ? {} : { raw: prefetched }),
              // The page draws the Diff summary at its top; the diff draws none (mb-pb35).
              summary: false,
              ...(docs
                ? {
                    // Docs: the documents alone, with no File type choice, drawn as Docs
                    // draws a document (`DOCS_DRAWING`).
                    group: DOCS_GROUP,
                    ...DOCS_DRAWING,
                    emptyText: "No documents changed in this pull request.",
                    onDocument: (/** @type {unknown} */ document_) => {
                      documented = true;
                      emptied = noFiles(document_);
                    },
                  }
                : {
                    // Changes: every file, drawn as Changes draws a file (`CHANGES_DRAWING`).
                    ...CHANGES_DRAWING,
                    // The File type choice is the page's: kept while the reader is on
                    // another tab, and gone with the page, as the diff's place is.
                    types: diffTypes,
                    onTypes: (/** @type {Array<string> | null} */ types) => {
                      diffTypes = types;
                    },
                    onDocument: (/** @type {unknown} */ document_) => {
                      documented = true;
                      learnChangedPaths(comparison, document_);
                      showSummary(comparison, document_);
                    },
                  }),
              ...(comparison.rendered_route === undefined
                ? {}
                : { markdownHoldMs: CHANGES_FIRST_SCREEN_MS }),
            }),
          { number },
        )
      );
      if (!owns()) {
        loading.remove();
        handle?.dispose?.();
        return;
      }
      if (!documented && !docs) {
        summaryUnavailable(comparison);
      }
      if (emptied) {
        host
          .querySelector(".diff-type-empty")
          ?.append(" ", pageLink({ number, tab: "files" }, "", ["Show every change"]));
      }
      slot.handle = handle;
      sub.handle = handle;
      sub.mounted = true;
      if (activeSubTabId === which && !pageSuspended) {
        sub.suspended = false;
        watchCurrentFileAfterPaint(which, host, handle);
        // Landed before the wait, so the first screen the Markdown layer reports is the one the
        // reader lands on: a file the address names, not the top of the diff.
        if (landFile() === null) {
          // A held place, a landing's or one kept through a replaced diff, can find its file
          // now that the diff says where each one is.
          place?.keeper.contentChanged();
        } else if (keptThrough) {
          // The file the reader asked for is where they are now: a place kept through the
          // replaced diff gives way to it, as it did when it was held only from here.
          place?.keeper.readerMoved();
        }
        keptThrough = false;
      } else {
        sub.suspended = true;
        handle?.suspend?.();
      }
      const since = Date.now();
      const outcome = holds ? await held.firstScreen(handle) : null;
      if (outcome !== null) {
        mb.perf.measure("githubPull:changesHold", () => {}, {
          number,
          heldMs: Date.now() - since,
          // A page that went during the wait settles its diff's first screen by disposing it.
          outcome: owns() ? outcome : "cancelled",
        });
      }
      if (!owns()) {
        // A page that went while its diff was held keeps it out of sight, as its conversation
        // does: the page replacing it shows it as it was until that one is ready.
        loading.remove();
        return;
      }
      held.release();
      // Failed diff loads resolve to a disposable notice without the public file API.
      // Do not report that surface, or a replaced mount, as useful Files readiness.
      if (owns() && typeof handle?.currentFile === "function") {
        mb.perf.measure("githubPull:filesReady", () => {}, { number });
      }
    } catch {
      if (!owns()) {
        return;
      }
      if (!documented && !docs) {
        summaryUnavailable(comparison);
      }
      held.release();
      const retry = h("button", { type: "button", class: "btn" }, ["Retry"]);
      retry.addEventListener("click", () => {
        if (owns()) {
          const run = mountDiff(comparison, which);
          slot.mounted = run;
          diffMounted = run;
        }
      });
      host.replaceChildren(
        notice("error", [docs ? "Docs could not load. " : "Changes could not load. ", retry]),
      );
    } finally {
      listening.signal.removeEventListener("abort", onListenAbort);
      if (slot.renderAbort === renderAbort) {
        slot.renderAbort = null;
      }
      loading.remove();
    }
  }

  /** The changed file an address or the Pulls tab asked to see, until the diff can show it. */
  /** @type {string | null} */
  let wantedFile = null;
  /** The PR commit hash `/pull/<n>/commits/<sha>` asked to show, or "" for the commit list. */
  let wantedCommit = (() => {
    const match =
      typeof window !== "undefined" && typeof window.location?.pathname === "string"
        ? window.location.pathname.match(
            /^\/pull\/([1-9][0-9]{0,9})\/commits\/([0-9a-f]{7,64})\/?$/i,
          )
        : null;
    return match && Number(match[1]) === number ? match[2].toLowerCase() : "";
  })();
  /** @type {{view: ReturnType<typeof import("./pull-commits-view.js").mountPullCommitsView> | null, claim: number, headSha: string}} */
  const commitsMount = { view: null, claim: 0, headSha: "" };

  function disposeCommitsView() {
    commitsMount.claim += 1;
    commitsMount.view?.dispose();
    commitsMount.view = null;
    commitsMount.headSha = "";
  }

  /**
   * Lazily mount `pull-commits-view.js` for `/pull/<n>/commits` and `/pull/<n>/commits/<sha>`.
   *
   * @param {PullModel} model
   */
  function paintCommits(model) {
    const sub = ensureSubTabSlot("commits");
    const nextHeadSha = model.pull?.headSha ?? "";
    if (commitsMount.view !== null) {
      const headChanged = commitsMount.headSha !== "" && nextHeadSha !== commitsMount.headSha;
      commitsMount.headSha = nextHeadSha;
      if (sub.suspended) {
        sub.suspended = false;
        commitsMount.view.resume?.();
      }
      commitsMount.view.showCommit(wantedCommit);
      if (headChanged) {
        void commitsMount.view.reload();
      }
      sub.handle = commitsMount.view;
      sub.mounted = true;
      return;
    }
    commitsMount.headSha = nextHeadSha;
    const claim = ++commitsMount.claim;
    const host = h("div", { class: "github-pull-commits-host" });
    sub.host.replaceChildren(host);
    void import("./pull-commits-view.js").then(
      ({ mountPullCommitsView }) => {
        if (listening.signal.aborted || commitsMount.claim !== claim) {
          return;
        }
        const view = mountPullCommitsView(host, {
          number,
          mb,
          headSha: nextHeadSha,
          signal: listening.signal,
          initialCommitSha: wantedCommit,
          onOpenCommit: (sha) => {
            wantedCommit = sha;
            void open({ number, tab: "commits", file: sha });
          },
          onBackToList: () => {
            wantedCommit = "";
            void open({ number, tab: "commits" });
          },
          onOpenAllChanges: () => {
            void open({ number, tab: "files" });
          },
          getPullRoutes: () =>
            shown?.comparison
              ? {
                  image_route: shown.comparison.image_route,
                  rendered_route: shown.comparison.rendered_route,
                }
              : null,
          changesDrawing: CHANGES_DRAWING,
        });
        commitsMount.view = view;
        sub.handle = view;
        sub.mounted = true;
        if (activeSubTabId !== "commits" || pageSuspended) {
          sub.suspended = true;
          view.suspend();
        } else {
          sub.suspended = false;
        }
      },
      () => {
        if (!listening.signal.aborted && commitsMount.claim === claim) {
          host.replaceChildren(
            h("p", { class: "github-pull-quiet", role: "status" }, [
              "Could not load the commits view.",
            ]),
          );
        }
      },
    );
    void model;
  }

  /**
   * Go to a file of the mounted diff. docs/project/architecture/arch-diff-pipeline.md,
   * "Hydration", says what it promises.
   *
   * @param {string} path
   * @returns {import("../diff/diff-view.js").FileJump | {kind: "no_diff", path: string}}
   */
  function jumpTo(path) {
    const jump = activeDiffSlot()?.handle?.scrollToFile;
    // A diff that did not load answers with no handle to jump in.
    if (typeof jump !== "function") {
      return { kind: "no_diff", path };
    }
    // A jump is the reader's own move, and a list beside the pane is not an input to it.
    place?.keeper.readerMoved();
    return jump(path);
  }

  /** Show the file asked for, once there is a diff to show it in. */
  function landFile() {
    if (wantedFile === null || activeSubTabId !== "files" || diffSlots.files.handle === null) {
      return null;
    }
    const path = wantedFile;
    wantedFile = null;
    return jumpTo(path);
  }

  /** @param {PullModel} model */
  function paintFiles(model) {
    /** @type {"docs" | "files"} */
    const which = model.tab === "docs" ? "docs" : "files";
    const sub = ensureSubTabSlot(which);
    const slot = diffSlots[which];
    const startMount = (
      /** @type {ShownComparison & {branch?: {ref: string | null} | null}} */ target,
    ) => {
      const run = mountDiff(target, which);
      slot.mounted = run;
      diffMounted = run;
      return run;
    };
    if (filesRefresh !== null) {
      const displayed = filesRefresh;
      if (model.refreshing) {
        // Returning from Conversation still has to render Files while repair runs, and
        // moving between Changes and Docs draws the other tab's diff of the same repair.
        if (
          slot.for === null ||
          pullComparisonItem(slot.for)?.key !== pullComparisonItem(displayed)?.key
        ) {
          startMount(displayed);
        } else {
          if (sub.suspended) {
            sub.suspended = false;
            slot.handle?.resume?.();
          }
          if (slot.host !== null && slot.handle !== null) {
            watchCurrentFileAfterPaint(which, slot.host, slot.handle);
          }
        }
        return;
      }
      filesRefresh = null;
      // A refresh that found another head is followed below, not repaired first.
      const follows = filesAction(displayed, model.comparison, changesState.pinned) === "follow";
      if (
        !follows &&
        (slot.for === null ||
          (model.failure === null && model.message === null && slot.for === displayed))
      ) {
        // Only an existing Files mount can supply the place this remount preserves.
        // A history arrival already owns its saved place; Conversation must not overwrite it.
        if (slot.for !== null) {
          place?.keeper.flush();
        }
        const run = startMount(displayed).then(() => {
          if (!listening.signal.aborted && shown?.tab === which && slot.for === displayed) {
            paintFiles(shown);
            place?.keeper.land();
          }
        });
        slot.mounted = run;
        diffMounted = run;
        return;
      }
      // The reader may have explicitly selected another comparison during the job.
      // Let the current route render normally instead of restoring the older repair.
    }
    const comparison = model.comparison;
    const nextItem = pullComparisonItem(comparison);
    if (comparison === null || nextItem === null) {
      disposeDiffSlot(which);
      disposeDiffSlot(which === "docs" ? "files" : "docs");
      changesState = transitionComparison(changesState, { type: "reset" });
      // The header was painted while the diff was mounted: its summary waited on that read.
      paintSummaryWait(model);
      if (model.changesPending) {
        // Nothing of Changes is cached yet and its shape is unknown: Case 2 breathing
        // placeholder after the quiet period, with the accessible name on aria-label only.
        if (sub.host.firstChild !== changesPendingNode || sub.host.childNodes.length !== 1) {
          sub.host.replaceChildren(changesPendingNode);
        }
        return;
      }
      const message = notice(model.corePreview ? null : "error", [model.filesUnavailable]);
      if (model.canRetryComparison || model.canFetchComparison) {
        const retry = model.canRetryComparison;
        const ask = h(
          "button",
          {
            type: "button",
            class: `btn ${retry ? "github-pull-retry-changes" : "github-pull-fetch-changes"}`,
          },
          [retry ? "Retry" : "Fetch"],
        );
        ask.addEventListener("click", () => void controller.requestComparison());
        message.append(ask);
      }
      sub.host.replaceChildren(message);
      return;
    }
    const hadDiff = slot.for !== null;
    if (!hadDiff && changesState.drawn === null) {
      const memory = entryMemory();
      const earlier = chosenEarlier(memory, comparison);
      if (earlier !== null) {
        const earlierItem = pullComparisonItem(earlier);
        changesState = transitionComparison(NO_PULL_COMPARISON, {
          type: "goBack",
          target: earlierItem,
          offer: nextItem,
        });
        startMount(earlier);
      } else if (memory !== null) {
        const rememberedShown = pullComparisonItem(memory.shown);
        if (rememberedShown !== null && rememberedShown.key !== nextItem.key) {
          changesState = {
            drawn: rememberedShown,
            pinned: false,
            followed: pullComparisonItem(memory.from),
            offer: null,
          };
        } else {
          const rememberedFrom = memory.chosen
            ? null
            : followedFrom(memory.shown, memory.from, comparison);
          changesState = {
            drawn: nextItem,
            pinned: false,
            followed: pullComparisonItem(rememberedFrom),
            offer: null,
          };
          startMount(comparison);
        }
      }
    }
    const transition = transitionComparison(changesState, {
      type: "answer",
      next: nextItem,
    });
    changesState = transition;
    const targetComparison =
      changesState.offer !== null ? (changesState.drawn ?? comparison) : comparison;
    const targetKey = pullComparisonItem(targetComparison)?.key ?? null;
    const slotKey = pullComparisonItem(slot.for)?.key ?? null;
    if (transition.action === "show" || transition.action === "follow") {
      if (transition.action === "follow") {
        // Accepted head_moved / newer comparison: immediately dispose the sibling diff slot
        // too so stale diff DOM never lingers offscreen.
        disposeDiffSlot(which === "docs" ? "files" : "docs");
        if (hadDiff) {
          keepPlaceThrough();
        }
      }
      if (slot.for === null || slotKey !== nextItem.key) {
        startMount(comparison);
      }
    } else if (slot.for === null || slotKey !== targetKey) {
      // First visit to this diff slot or comparison changed: mount it in its own slot while
      // leaving the sibling diff slot intact.
      startMount(targetComparison);
    } else {
      // Same comparison already mounted in this slot: 0 DOM rebuild — just resume it and keep
      // history state and notices in sync.
      if (sub.suspended) {
        sub.suspended = false;
        slot.handle?.resume?.();
      }
      if (slot.host !== null && slot.handle !== null && unwatchCurrentFile === null) {
        watchCurrentFileAfterPaint(which, slot.host, slot.handle);
      }
      rememberChanges();
    }
    sub.host.querySelector(".github-pull-newer-offer")?.remove();
    if (changesState.offer !== null) {
      const offered = changesState.offer;
      const offer = h("button", { type: "button", class: "btn github-pull-newer" }, [
        "Show the newer changes",
      ]);
      offer.addEventListener("click", () => {
        // A reader's explicit newer selection ends the older repair's UI ownership.
        filesRefresh = null;
        // What `whenFilesReady` waits for is the diff last asked for, this one included.
        takeLatestChanges(offered);
      });
      // The heads are on the record and the diff's own header, never in the sentence.
      const said = notice(null, [
        changesState.drawn?.right === offered.right
          ? "The comparison has changed. "
          : "This pull request has newer commits. ",
        offer,
      ]);
      said.classList.add("github-pull-newer-offer");
      sub.host.prepend(said);
    }
    paintFollowed(which);
    // The repository's list says the head moved before the record was read again: the diff
    // shown stays until the refresh brings the newer one, which Changes then follows.
    sub.host.querySelector(".github-pull-new-commits")?.remove();
    if (model.newCommits !== null && changesState.offer === null) {
      const said = notice(null, [model.newCommits]);
      said.classList.add("github-pull-new-commits");
      sub.host.prepend(said);
    }
    landFile();
  }

  function disposeGuided() {
    guided?.view?.dispose();
    guided = null;
  }

  /**
   * The description's card: who opened the pull request and when, then its text.
   * Conversation and Guided Review draw it alike.
   *
   * @param {NonNullable<PullModel["pull"]>} pull
   * @param {HTMLElement} text The description's text block.
   * @param {HTMLElement[]} after
   */
  function descriptionCard(pull, text, after) {
    const descMeta = describePullMetadata(
      latestEnvelope,
      commitTimeline?.projection ?? null,
    )?.description;
    const bot = botBadge(descMeta?.isBot);
    const role = authorAssociationBadge(descMeta?.association);
    const edited = editedCue(descMeta?.editedAt, mb);
    const rx = reactionsBar(descMeta?.reactions, mb);
    return h("section", { class: "page-card github-pull-card github-pull-event" }, [
      h("div", { class: "github-pull-card-head" }, [
        authorLabel(mb, pull.author, pull.avatar),
        bot ? " " : null,
        bot,
        role ? " " : null,
        role,
        " opened ",
        age(pull.created),
        edited ? " · " : null,
        edited,
      ]),
      text,
      rx,
      ...after,
    ]);
  }

  /**
   * Where Conversation's description had its guided-review block: the server renders the
   * description without it (`render_part`), and this says where the guide is read: the
   * front page, which shows it (`routeForTab`).
   *
   * @param {string} description
   */
  function guideCard(description) {
    return notice(null, [
      "This description has a guided review. ",
      pageLink({ number, tab: routeForTab("guided", description) }, "", ["Open Guided Review"]),
    ]);
  }

  /** Where Conversation's card about a stack's guide links the stacks that read it, and
   * the stacks it links, as JSON: filled when the card is drawn and again as the stacks
   * this pull request is a member of become known (`paintStacks`).
   * @type {{slot: HTMLElement, key: string} | null} */
  let stackGuideLinks = null;

  /**
   * Where Conversation's description had its stack-review block: the server renders the
   * description without it (`render_part`), and this says a stack guide is read on a
   * stack's page. It names a stack guide, not the stack's: a stack shows the block of its
   * top-most member that has one, which may be a member above this one.
   */
  function stackGuideCard() {
    const slot = h("span", { class: "github-pull-stack-guide-links" }, ["."]);
    stackGuideLinks = { slot, key: "" };
    paintStackGuideLinks();
    return notice(null, ["This description has a stack guide, read on its stack's page", slot]);
  }

  /** Link each stack this pull request is a member of from the stack guide's card, once
   * the stacks are known; with none, the card links nothing. */
  function paintStackGuideLinks() {
    const shownLinks = stackGuideLinks;
    if (shownLinks === null) {
      return;
    }
    const stacks = stackMembership(stackIndex, stackIdentity, number).map((stack) => stack.number);
    const key = JSON.stringify(stacks);
    if (key === shownLinks.key) {
      return;
    }
    shownLinks.key = key;
    shownLinks.slot.replaceChildren(
      ".",
      ...stacks.flatMap((id, at) => {
        const link = stackPageLink(id);
        link.append(`Open ${stackLabel(id)}`);
        return [at === 0 ? " " : " · ", link];
      }),
    );
  }

  /**
   * The guide's introduction: the description's card, as Conversation draws it, without
   * its guided-review block. It is drawn again only when its text or its render changes.
   *
   * @param {PullModel} model
   * @param {GuidedMount} mount
   */
  function paintGuideIntroduction(model, mount) {
    const pull = /** @type {NonNullable<PullModel["pull"]>} */ (model.pull);
    const key = JSON.stringify([
      pull.text,
      pull.truncated,
      pull.state,
      pull.author,
      pull.avatar,
      pull.created,
      model.textRevision,
    ]);
    const shown = mount.introduction;
    if (shown.key !== key || shown.block === null) {
      shown.key = key;
      shown.block = textBlock("body", pull.text, pull.truncated);
      shown.block.classList.add("github-pull-guide-introduction");
      shown.node.replaceChildren(descriptionCard(pull, shown.block, []));
    }
    // Each paint of the tab clears the page's texts: the description's is registered again
    // so its Markdown lands here.
    askForTexts([shown.block]);
    // A description drawn again, rendered from what the page kept, waits for nothing now.
    textsChanged();
  }

  /**
   * The record revision whose guide was read ahead, and whether the head had moved past it,
   * so it is read once for each (`readGuideAhead`).
   *
   * @type {string | null}
   */
  let guideAhead = null;
  /** @type {(() => void) | null} */
  let cancelGuideAhead = null;
  let commitsAheadKey = "";
  /** @type {(() => void) | null} */
  let cancelCommitsAhead = null;
  let counterpartsAheadKey = "";
  /** @type {(() => void) | null} */
  let cancelCounterpartsAhead = null;
  /** @type {(() => void) | null} */
  let cancelTimelineWarmup = null;

  /**
   * Read the guide ahead of the reader: once a full record whose description carries a guide
   * is shown on another tab, its module and its first step, when the page is idle, so Guided
   * Review draws whole the moment it is opened (guide-reads.js has the cost). Guided Review's
   * own tab reads its first step as it starts to import the module (`paintGuided`).
   *
   * @param {PullModel} model
   */
  function readGuideAhead(model) {
    const revision = model.recordRevision;
    const moved = model.newCommits !== null;
    const ahead = JSON.stringify([revision, moved]);
    if (
      revision === null ||
      model.corePreview ||
      guideAhead === ahead ||
      model.tab === "guided" ||
      !GUIDED_FENCE.test(model.pull?.text ?? "")
    ) {
      return;
    }
    guideAhead = ahead;
    cancelGuideAhead?.();
    const runGuide = async (/** @type {AbortSignal | undefined} */ warmSignal) => {
      cancelGuideAhead = null;
      if (listening.signal.aborted || warmSignal?.aborted) {
        return;
      }
      guideReads.prefetch(guideAsks({ kind: "pull", number }), 1, revision, moved);
      await import("./guided-review.js").catch(() => {});
    };
    cancelGuideAhead =
      typeof warmup?.registerWarmup === "function"
        ? warmup.registerWarmup("T3", `pull:${number}:guide`, ({ signal: s }) => runGuide(s), {
            scope: `pull:${number}`,
            timeoutMs: PREFETCH_IDLE_TIMEOUT_MS,
          })
        : mb.whenIdle(() => void runGuide(undefined), { timeout: PREFETCH_IDLE_TIMEOUT_MS });
  }

  /**
   * Warm `pull-commits-view.js` and `GET /api/plugin/github/pull-commits` in T3 idle time
   * while the reader is on Guided Review / Conversation / other tabs so clicking `Commits`
   * paints immediately with 0 fetches.
   *
   * @param {PullModel} model
   */
  function scheduleCommitsWarmup(model) {
    if (
      listening.signal.aborted ||
      pageSuspended ||
      model.pull === null ||
      model.corePreview ||
      model.tab === "commits"
    ) {
      return;
    }
    const headSha = model.pull.headSha ?? "";
    const key = `${number}:${headSha}`;
    if (key === commitsAheadKey) {
      return;
    }
    commitsAheadKey = key;
    cancelCommitsAhead?.();
    const runCommits = async (/** @type {AbortSignal | undefined} */ warmSignal) => {
      cancelCommitsAhead = null;
      if (listening.signal.aborted || pageSuspended || warmSignal?.aborted) {
        return;
      }
      const mod = await import("./pull-commits-view.js").catch(() => null);
      if (
        mod &&
        typeof mod.prefetchPullCommits === "function" &&
        !listening.signal.aborted &&
        !pageSuspended &&
        !warmSignal?.aborted
      ) {
        await mod.prefetchPullCommits(number, headSha, warmSignal ?? listening.signal, mb);
      }
    };
    if (typeof warmup?.registerWarmup === "function") {
      cancelCommitsAhead = warmup.registerWarmup(
        "T3",
        `pull:${number}:commits`,
        ({ signal: s }) => runCommits(s),
        { scope: `pull:${number}`, timeoutMs: PREFETCH_IDLE_TIMEOUT_MS },
      );
    } else if (typeof mb.whenIdle === "function") {
      const ac = new AbortController();
      const cancelIdle = mb.whenIdle(() => void runCommits(ac.signal), {
        timeout: PREFETCH_IDLE_TIMEOUT_MS,
      });
      cancelCommitsAhead = () => {
        ac.abort();
        cancelIdle();
      };
    }
  }

  /**
   * Warm sibling PR tab counterparts in T3 idle time so tab switches never refetch `/api/counterpart`.
   *
   * @param {PullModel} model
   */
  function schedulePullCounterpartsWarmup(model) {
    if (
      listening.signal.aborted ||
      pageSuspended ||
      model.pull === null ||
      typeof mb.prefetchCounterpart !== "function"
    ) {
      return;
    }
    const hasGuide = GUIDED_FENCE.test(model.pull.text ?? "");
    /** @type {string[]} */
    const pages = [];
    if (hasGuide && model.tab !== "guided") {
      pages.push(`/pull/${number}/guided`);
    }
    if (model.tab !== "") {
      pages.push(hasGuide ? `/pull/${number}/conversation` : `/pull/${number}`);
    }
    if (model.tab !== "commits") {
      pages.push(`/pull/${number}/commits`);
    }
    if (docsChanged !== false && model.tab !== "docs") {
      pages.push(`/pull/${number}/docs`);
    }
    if (model.tab !== "files") {
      pages.push(`/pull/${number}/files`);
    }
    if (model.tab !== "checks") {
      pages.push(`/pull/${number}/checks`);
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
    if (typeof warmup?.registerWarmup === "function") {
      cancelCounterpartsAhead = warmup.registerWarmup(
        "T3",
        `pull:${number}:counterparts`,
        ({ signal: s }) => run(s),
        { scope: `pull:${number}`, timeoutMs: PREFETCH_IDLE_TIMEOUT_MS },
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
   * Resolve once *node*'s texts show as they will stay: none of them waits, out of sight,
   * for its Markdown (`showPending`), so each is rendered, or shows its source with the line
   * that says why.
   *
   * @param {HTMLElement} node
   * @returns {Promise<void>}
   */
  function textsSettled(node) {
    const waits = () => node.querySelector(".github-pull-plain-pending") !== null;
    if (!waits()) {
      return Promise.resolve();
    }
    return new Promise((resolve) => {
      const check = () => {
        if (!waits() || listening.signal.aborted) {
          pendingWatchers.delete(check);
          resolve();
        }
      };
      pendingWatchers.add(check);
    });
  }

  /**
   * Resolve once the guide's introduction, *node*, shows as it will stay (`textsSettled`), or
   * once `GUIDE_INTRODUCTION_HOLD_MS` has passed, so a render that never ends never keeps the
   * guide out of sight: the overview then shows with the description's placeholder.
   *
   * @param {HTMLElement} node
   * @returns {Promise<void>}
   */
  function introductionSettled(node) {
    /** @type {number | undefined} */
    let timer;
    const bound = new Promise((resolve) => {
      timer = window.setTimeout(resolve, GUIDE_INTRODUCTION_HOLD_MS);
    });
    return Promise.race([textsSettled(node), bound]).then(() => {
      window.clearTimeout(timer);
    });
  }

  /** @param {PullModel} model */
  function paintGuided(model) {
    const sub = ensureSubTabSlot("guided");
    const moved = model.newCommits !== null;
    if (guided !== null) {
      paintGuideIntroduction(model, guided);
      guided.view?.show(model.recordRevision, moved);
      sub.mounted = true;
      return;
    }
    // The guide's first step is asked for now, beside the module's import, rather than
    // after it; the guide reads the same request (guide-reads.js).
    if (model.recordRevision !== null) {
      guideReads.prefetch(guideAsks({ kind: "pull", number }), 1, model.recordRevision, moved);
    }
    // The description shows with the guide's first answer, as its overview.
    const introduction = h("div", { hidden: "" }, []);
    const host = h(
      "section",
      { class: "github-pull-guided-review", "aria-label": "Guided Review" },
      [
        introduction,
        h(
          "div",
          { class: "mb-delayed-loading", role: "status", "aria-label": "Loading the guide" },
          [h("div", { class: "recent-loading github-pull-loading", "aria-hidden": "true" })],
        ),
      ],
    );
    /** @type {GuidedMount} */
    const mount = { view: null, introduction: { node: introduction, key: null, block: null } };
    guided = mount;
    sub.host.replaceChildren(host);
    sub.mounted = true;
    paintGuideIntroduction(model, mount);
    void import("./guided-review.js").then(
      ({ mountGuidedReview }) => {
        if (guided !== mount || shown === null) {
          return;
        }
        /** @type {import("./guided-review.js").GuideSubject} */
        const subject = { kind: "pull", number };
        // The guide's text is KPress prose and its excerpts are the diff plugin's rows.
        mount.view = mountGuidedReview(host, introduction, subject, {
          open: openChangedFile,
          // Another pull request a step cites, or a file in its Changes, opened as a stack
          // member's link opens it.
          openPull: (target, path) =>
            void open(
              path === null
                ? { number: target, tab: "" }
                : { number: target, tab: "files", file: path, replace: false, jumped: false },
            ),
          age: (iso) => age(iso),
          shortCommit: (sha) => mb.shortCommit(sha),
          // A cited pull request's title and author, as a stack menu's member draws them, and
          // the Layers glyph that names a stack other than the guide's.
          titleNodes: mb.titleNodes,
          stackGlyph: () => (stackSvg === null ? null : document.importNode(stackSvg, true)),
          identity: (login, avatar) =>
            authorLabel(mb, login, avatar, "github-pull-stack-member-author", {
              placeholder: true,
            }),
          loadStyles: (assets) =>
            Promise.all([
              textStyles(
                /** @type {Parameters<MetabrowserPublicSdk["loadKpressAssets"]>[0]} */ (assets),
              ),
              mb.ensureKindAssets("diff"),
            ]),
          // The diff plugin draws the excerpts, as it draws Changes (`requires` in
          // manifest.toml).
          loadDrawPatch: async () => {
            const diff = await mb.plugins.load("diff");
            return diff.guidePatchDrawer();
          },
          // A file a step cites whole that the rendered route renders is the diff plugin's
          // own view of it, from this page's comparison while it is the one the step was read
          // at, or, a file of another pull request, from that one's comparison, whose routes
          // the step's answer names: a Markdown file drawn as Docs draws it (`DOCS_DRAWING`),
          // and a YAML or JSON file as Changes does (`CHANGES_DRAWING`).
          loadDrawDocument: async () => {
            const diff = await mb.plugins.load("diff");
            /**
             * @param {{merge_base: string | null, head: string, route?: string,
             *   image_route?: string, rendered_route?: string}} pins
             */
            const at = (pins) => {
              const cited = citedPullComparison(pins);
              if (cited !== null) {
                return cited;
              }
              const comparison = shown?.comparison ?? null;
              return comparison !== null &&
                comparison.left === pins.merge_base &&
                comparison.right === pins.head
                ? { ...comparison, base_policy: /** @type {const} */ ("merge_base") }
                : null;
            };
            return {
              draws: (pins) => at(pins) !== null,
              source(path, pins) {
                const comparison = at(pins);
                return comparison === null
                  ? null
                  : {
                      path,
                      load: (signal) => diff.loadFullSource(comparison, path, signal),
                    };
              },
              mount(body, path, format, pins) {
                const comparison = at(pins);
                if (comparison === null) {
                  return { settled: Promise.resolve(false), dispose() {} };
                }
                return diff.mountRenderedFile(body, comparison, path, {
                  ...(format === "markdown" ? DOCS_DRAWING : CHANGES_DRAWING),
                  // Its rendered layer waits for Rendered with Source hidden for as long as
                  // the rendered route can take (`GUIDE_DOCUMENT_HOLD_MS`); a document not
                  // drawn by then shows Source and keeps it, so the step never moves.
                  markdownHoldMs: GUIDE_DOCUMENT_HOLD_MS,
                });
              },
            };
          },
          // A note's Markdown, which the route renders inert as it renders a description, is
          // inserted through the description's allowlist.
          loadDrawProse: async () => {
            const inert = await inertReady;
            if (inert === null) {
              throw new Error("the inert HTML allowlist did not load");
            }
            return (html) => inertProse(inert, html);
          },
          // A note the guide lets go, its step left for another, takes its links' cards with
          // it, as a text the conversation drops does.
          releaseProse: (prose) => mb.disposePreviews(prose),
          // A refused note says why in a description's words.
          refusalNote: textRefusalNote,
          // The overview shows the description once its Markdown is drawn, or its source
          // with the line that says why, never its source and then its rendering, waiting
          // at most `GUIDE_INTRODUCTION_HOLD_MS`.
          introductionReady: () => introductionSettled(introduction),
          // A step's neighbors are read when the page is idle, after what it shows.
          ahead: (run) => mb.whenIdle(run, { timeout: PREFETCH_IDLE_TIMEOUT_MS }),
        });
        mount.view.show(shown.recordRevision, shown.newCommits !== null);
      },
      () => {
        if (guided === mount) {
          // The description is kept out of sight for the guide's first answer, which never
          // comes now, so it shows here, above the line that says why.
          introduction.hidden = false;
          host.replaceChildren(
            introduction,
            h("p", { class: "github-pull-quiet", role: "status" }, [
              "Could not load Guided Review.",
            ]),
          );
        }
      },
    );
  }

  /**
   * The note over a diff that replaced another by itself, and the way back.
   * Kept as painted while it says the same, so focus on its button survives a repaint.
   *
   * @param {"docs" | "files"} [which]
   */
  function paintFollowed(which = shown?.tab === "docs" ? "docs" : "files") {
    const slot = diffSlots[which];
    const diffSubHost = ensureSubTabSlot(which).host;
    const note =
      slot.for === null || changesState.pinned
        ? null
        : followedNote(changesState.followed, slot.for);
    const key = JSON.stringify(note);
    const painted = /** @type {HTMLElement | null} */ (
      diffSubHost.querySelector(".github-pull-followed")
    );
    if (painted !== null && painted.dataset.note === key) {
      return;
    }
    painted?.remove();
    if (note === null) {
      return;
    }
    const back = h("button", { type: "button", class: "btn github-pull-earlier" }, [
      "Show the earlier changes",
    ]);
    back.addEventListener("click", () => {
      showEarlier();
      if (shown !== null) {
        paintFiles(shown);
      }
    });
    const said = notice(null, [
      note.kind === "head"
        ? "Changes now show this pull request’s newer commits. "
        : "The comparison has changed. ",
      back,
    ]);
    said.classList.add("github-pull-followed");
    said.dataset.note = key;
    diffSubHost.prepend(said);
  }

  /**
   * Suspend an outgoing or page-suspended sub-tab slot in-flow without destroying its DOM.
   *
   * @param {PullSubTabSlot} slot
   */
  function suspendSubTab(slot) {
    setSubTabHostState(slot.host, "suspended");
    const wasSuspended = slot.suspended;
    slot.suspended = true;
    if (slot.id === "conversation") {
      if (!wasSuspended) {
        slot.handle?.suspend?.();
      }
      observer?.disconnect();
    } else if (slot.id === "docs" || slot.id === "files") {
      const diffHandle = diffSlots[slot.id].handle;
      if (diffHandle === null) {
        // Leaving a diff tab before its initial mount completed retires its in-flight spinner.
        disposeDiffSlot(slot.id);
      } else if (!wasSuspended) {
        diffHandle.suspend?.();
      }
      cancelCurrentFileBridge();
      unwatchCurrentFile?.();
      unwatchCurrentFile = null;
      reportCurrentFile(null);
    } else if (slot.id === "commits") {
      if (!wasSuspended) {
        (commitsMount.view ?? slot.handle)?.suspend?.();
      }
    } else if (!wasSuspended) {
      slot.handle?.suspend?.();
    }
    for (const [element, entry] of textDiagrams) {
      if (hostContains(slot.host, element)) {
        entry.suspend();
      }
    }
  }

  /**
   * Resume a clean, already-mounted sub-tab slot with 0 DOM rebuild.
   *
   * @param {PullSubTabSlot} slot
   */
  function resumeSubTab(slot) {
    const wasSuspended = slot.suspended;
    slot.suspended = false;
    if (slot.id === "conversation") {
      if (wasSuspended) {
        slot.handle?.resume?.();
      }
      texts.clear();
      const keptTexts = [...sections.values()].flatMap((node) => sectionTexts.get(node) ?? []);
      askForTexts(keptTexts);
      retellAges(mb, slot.host);
    } else if (slot.id === "guided") {
      if (wasSuspended) {
        slot.handle?.resume?.();
      }
      if (guided?.introduction.block !== null && guided?.introduction.block !== undefined) {
        askForTexts([guided.introduction.block]);
      }
      retellAges(mb, slot.host);
    } else if (slot.id === "docs" || slot.id === "files") {
      const diffSlot = diffSlots[slot.id];
      if (wasSuspended) {
        (diffSlot.handle ?? slot.handle)?.resume?.();
      }
      if (diffSlot.host !== null && diffSlot.handle !== null) {
        watchCurrentFileAfterPaint(slot.id, diffSlot.host, diffSlot.handle);
      }
    } else if (slot.id === "commits") {
      if (wasSuspended) {
        (commitsMount.view ?? slot.handle)?.resume?.();
      }
      retellAges(mb, slot.host);
    } else if (slot.id === "checks") {
      if (wasSuspended) {
        slot.handle?.resume?.();
      }
      retellAges(mb, slot.host);
    } else if (wasSuspended) {
      slot.handle?.resume?.();
    }
    if (slot.themeDirty) {
      slot.themeDirty = false;
      refreshSubTabTheme(slot);
    } else {
      for (const [element, entry] of textDiagrams) {
        if (hostContains(slot.host, element)) {
          entry.resume();
        }
      }
    }
  }

  /**
   * Switch the active sibling sub-tab slot inside `body`.
   *
   * @param {PullSubTabId} nextId
   * @returns {{ slot: PullSubTabSlot, switched: boolean }}
   */
  function activateSubTab(nextId) {
    if (activeSubTabId === nextId) {
      const existing = ensureSubTabSlot(nextId);
      if (!pageSuspended && existing.host.getAttribute("data-subtab-state") !== "active") {
        setSubTabHostState(existing.host, "active");
        place?.invalidate?.();
      }
      return { slot: existing, switched: false };
    }
    if (activeSubTabId !== null) {
      const outgoing = subTabSlots.get(activeSubTabId);
      if (outgoing !== undefined) {
        suspendSubTab(outgoing);
      }
    }
    const incoming = ensureSubTabSlot(nextId);
    activeSubTabId = nextId;
    if (!pageSuspended) {
      setSubTabHostState(incoming.host, "active");
    }
    place?.invalidate?.();
    return { slot: incoming, switched: true };
  }

  /**
   * Compute the rendered key for a given sub-tab against *model* so background polls can
   * mark non-active mounted slots `dirty = true` without offscreen DOM churn.
   *
   * @param {PullSubTabId} id
   * @param {PullModel} model
   * @returns {string}
   */
  function subTabKeyFor(id, model) {
    if (id === "conversation") {
      return conversationKey(model);
    }
    if (id === "guided") {
      return JSON.stringify([
        model.recordRevision,
        model.newCommits !== null,
        model.pull?.text ?? "",
        model.pull?.truncated ?? false,
        model.pull?.state ?? "",
        model.pull?.author ?? "",
        model.pull?.avatar ?? null,
        model.pull?.created ?? "",
        model.textRevision,
      ]);
    }
    if (id === "commits") {
      return JSON.stringify(["commits", model.number, model.pull?.headSha ?? "", wantedCommit]);
    }
    if (id === "checks") {
      return JSON.stringify([
        "checks",
        model.corePreview,
        model.checks === null && model.refreshing,
        model.checks,
        model.checkNotes,
        model.readiness,
        model.pull?.htmlUrl ?? "",
      ]);
    }
    return JSON.stringify([
      id,
      pullComparisonItem(model.comparison)?.key ?? null,
      model.changesPending,
      model.filesUnavailable,
      model.canRetryComparison,
      model.canFetchComparison,
      model.newCommits,
      model.refreshing,
      pullComparisonItem(filesRefresh)?.key ?? null,
      changesState.pinned,
      changesState.offer?.key ?? null,
      changesState.followed?.key ?? null,
    ]);
  }

  /**
   * Mark non-active mounted slots dirty when their rendered key changed during a poll, and
   * immediately dispose stale `docs`/`files` diff slots when the comparison moved.
   *
   * @param {PullSubTabId} activeId
   * @param {PullModel} model
   */
  function reconcileInactiveSubTabs(activeId, model) {
    const nextCompKey = pullComparisonItem(model.comparison)?.key ?? null;
    for (const [id, slot] of subTabSlots) {
      if (id === activeId) {
        continue;
      }
      if (id === "docs" || id === "files") {
        const diffSlot = diffSlots[id];
        if (
          !changesState.pinned &&
          diffSlot.for !== null &&
          (nextCompKey === null || pullComparisonItem(diffSlot.for)?.key !== nextCompKey)
        ) {
          // Accepted head_moved / newer comparison while off-tab: dispose stale diff now.
          disposeDiffSlot(id);
          continue;
        }
      }
      if (slot.mounted) {
        const expected = subTabKeyFor(id, model);
        if (
          slot.renderedKey !== expected ||
          (id === "conversation" && model.textRevision !== markdownRevision)
        ) {
          slot.dirty = true;
        }
      }
    }
  }

  /** Remove any transient `model.pull === null` loading blocks not held as `firstPaint.cover`. */
  function removeTransientLoading() {
    const cover = firstPaint?.cover ?? null;
    for (const child of [...body.childNodes]) {
      const el = /** @type {HTMLElement} */ (child);
      if (
        el !== cover &&
        !hasClass(el, "github-pull-subtab") &&
        hasClass(el, "mb-delayed-loading")
      ) {
        el.remove();
      }
    }
  }

  /** Dispose all mounted sibling sub-tabs (when `model.pull === null` or terminal `dispose()`). */
  function resetAllSubTabs() {
    if (activeSubTabId !== null) {
      const outgoing = subTabSlots.get(activeSubTabId);
      if (outgoing !== undefined) {
        suspendSubTab(outgoing);
      }
      activeSubTabId = null;
    }
    disposeGuided();
    disposeCommitsView();
    disposeAllDiffs();
    for (const node of sections.values()) {
      for (const text of sectionTexts.get(node) ?? []) {
        disposeTextDiagrams(text);
      }
      unlinkTexts([node]);
    }
    sections = new Map();
    discussion = null;
    drawnConversation = null;
    texts.clear();
    observer?.disconnect();
    bodyKey = "";
    for (const slot of subTabSlots.values()) {
      slot.handle = null;
      slot.mounted = false;
      slot.dirty = true;
      slot.renderedKey = null;
      slot.host.replaceChildren();
      slot.host.remove();
    }
    subTabSlots.clear();
  }

  /** @param {PullModel} model */
  function paint(model) {
    const changes = livePullChanges(shown, model);
    if (model.pull === null) {
      drawnConversation = null;
    }
    container.dataset.corePreview = String(model.corePreview);
    shown = model;
    // The texts drawn read their links again if what they describe moved with the record.
    relinkTexts();
    noteRefreshWait(model);
    if (model.tab !== "commits") {
      wantedCommit = "";
    }
    if (model.tab !== "files") {
      wantedFile = null;
    }
    if (firstPaint !== null && (model.tab !== "" || model.pull === null)) {
      // Another tab holds the body now: the conversation paints as it is when it returns.
      releaseFirstPaint("closed");
    }
    const conversation = model.pull !== null && model.tab === "";
    const convSlotExisting = subTabSlots.get("conversation");
    const convKey = conversation ? conversationKey(model) : null;
    const action =
      convKey === null
        ? null
        : conversationAction(
            { key: convSlotExisting?.renderedKey ?? bodyKey, textRevision: markdownRevision },
            { key: convKey, textRevision: model.textRevision },
          );
    const hold = action === "repaint" ? holdFirstPaint(model) : null;
    // The header paints the record at once, held or not: only the body waits for its
    // Markdown, so the title shows as soon as the record is in hand (exp-099).
    paintHeader(model, changes.headers);
    askDocs(model);
    readGuideAhead(model);
    if (active) {
      scheduleCommitsWarmup(model);
      schedulePullCounterpartsWarmup(model);
      if (model.pull !== null && !model.corePreview && model.tab !== "") {
        followTimeline();
      }
    }
    paintStacks(model);
    // Conversation, Guided Review, and Checks use the reading column. Changes and Docs use the
    // full pane.
    body.classList.toggle("page-reading-column", model.pull === null || !diffTab(model.tab));
    paintMetadataRail(model);
    if (model.pull === null) {
      resetAllSubTabs();
      paintSummaryWait(model);
      // A known text layout uses the shell's neutral pulse. The reveal wrapper has its
      // own node so its animation does not replace the skeleton's pulse/reduced motion.
      body.replaceChildren(
        ...(model.status === "loading" || model.status === "pending"
          ? [
              h(
                "div",
                {
                  class: "mb-delayed-loading",
                  role: "status",
                  "aria-label": "Loading the pull request",
                },
                [h("div", { class: "recent-loading github-pull-loading", "aria-hidden": "true" })],
              ),
            ]
          : []),
      );
      bodyShows = "loading";
      return;
    }

    const nextId = subTabIdFor(model.tab);
    reconcileInactiveSubTabs(nextId, model);

    // When the page is suspended, record dirty flags on the active slot too without touching
    // offscreen DOM; `resume()` will reconcile lazily when visible again.
    if (pageSuspended) {
      const heldSlot = subTabSlots.get(nextId);
      if (heldSlot !== undefined) {
        const expected = subTabKeyFor(nextId, model);
        if (heldSlot.renderedKey !== expected) {
          heldSlot.dirty = true;
        }
      }
      return;
    }

    if (conversation && hold === "delayed") {
      return;
    }
    if (
      conversation &&
      action === "repaint" &&
      firstPaint?.mode === "hidden" &&
      firstPaint.cover === null
    ) {
      firstPaint.cover = shownLoading();
      firstPaint.cover?.classList.add("github-pull-loading-cover");
    }
    removeTransientLoading();

    const { slot, switched } = activateSubTab(nextId);
    const nextKey = subTabKeyFor(nextId, model);

    if (diffTab(model.tab)) {
      bodyShows = "files";
      const diffSlot = diffSlots[nextId === "docs" ? "docs" : "files"];
      if (!slot.dirty && slot.mounted && diffSlot.handle !== null && slot.renderedKey === nextKey) {
        if (switched) {
          resumeSubTab(slot);
        }
        landFile();
        return;
      }
      paintFiles(model);
      slot.dirty = false;
      slot.themeDirty = false;
      slot.renderedKey = nextKey;
      return;
    }

    wantComparison(model);

    if (nextId === "guided") {
      bodyShows = "guided";
      if (!slot.dirty && slot.mounted && guided !== null && slot.renderedKey === nextKey) {
        if (switched) {
          resumeSubTab(slot);
        }
        return;
      }
      paintGuided(model);
      slot.mounted = true;
      slot.dirty = false;
      slot.themeDirty = false;
      slot.renderedKey = nextKey;
      return;
    }

    if (nextId === "commits") {
      bodyShows = "commits";
      if (
        !slot.dirty &&
        slot.mounted &&
        commitsMount.view !== null &&
        slot.renderedKey === nextKey
      ) {
        if (switched) {
          resumeSubTab(slot);
        }
        return;
      }
      paintCommits(model);
      slot.dirty = false;
      slot.themeDirty = false;
      slot.renderedKey = nextKey;
      return;
    }

    if (nextId === "checks") {
      bodyShows = "checks";
      if (!slot.dirty && slot.mounted && slot.renderedKey === nextKey) {
        if (switched) {
          resumeSubTab(slot);
        }
        return;
      }
      paintChecks(model, changes);
      slot.mounted = true;
      slot.dirty = false;
      slot.themeDirty = false;
      slot.renderedKey = nextKey;
      return;
    }

    if (convKey === null) {
      return;
    }
    bodyKey = convKey;
    bodyShows = "conversation";
    if (!slot.dirty && slot.mounted && action === "keep") {
      if (switched) {
        resumeSubTab(slot);
      }
    } else if (action === "repaint" || !slot.mounted || slot.dirty) {
      paintConversation(model, livePullChanges(drawnConversation, model));
      drawnConversation = model;
      slot.mounted = true;
      slot.dirty = false;
      slot.themeDirty = false;
      slot.renderedKey = convKey;
    } else if (action === "reask") {
      if (switched) {
        resumeSubTab(slot);
      } else {
        askForTexts([...texts.values()]);
      }
    }
    if (firstPaint?.mode === "hidden") {
      body.classList.add("github-pull-body-holding");
    }
    markdownRevision = model.textRevision;
    if (pendingConversationScroll && !inSetTab && model.tab === "" && model.pull !== null) {
      pendingConversationScroll = false;
      scrollToConversation();
    }
  }

  function scrollToConversation() {
    const convHost = subTabSlots.get("conversation")?.host ?? body;
    const firstComment =
      convHost.querySelector(
        '[id^="issuecomment-"], [id^="pullrequestreview-"], [id^="discussion_r"]',
      ) ??
      convHost.querySelectorAll(".github-pull-card")[1] ??
      convHost.firstElementChild ??
      convHost;
    scrollToConversationTarget(firstComment);
  }

  function jumpToConversation() {
    if (shown?.tab === "") {
      scrollToConversation();
      return;
    }
    const targetTab = routeForTab("", shown?.pull?.text ?? null);
    pendingConversationScroll = true;
    if (typeof ctx.open === "function") {
      void open({ number, tab: targetTab });
    } else {
      controller.setTab(targetTab);
    }
  }

  /**
   * How the conversation's first paint of a full record waits, starting the wait when it is
   * the first (see `firstPaint`): `hidden` over nothing or the loading blocks, `delayed` over a
   * core preview, or null when it paints as it is. Its kept renders make a revisit final at
   * once. Meanwhile the page is not ready, so a page replacing another keeps that one on
   * screen. Commits wait for nothing: they are placed if held at this paint, and otherwise
   * follow what it painted.
   *
   * @param {PullModel} model
   * @returns {"hidden" | "delayed" | null}
   */
  function holdFirstPaint(model) {
    const pull = model.pull;
    // A core preview's is held too: its description renders from the core (mb-d59o).
    if (firstPaintSpent || model.textRevision === null || pull === null) {
      return null;
    }
    if (
      bodyShows === "files" ||
      bodyShows === "commits" ||
      bodyShows === "checks" ||
      bodyShows === "guided"
    ) {
      // A reader's own tab switch, from content that is not the conversation: paint now.
      firstPaintSpent = true;
      return null;
    }
    if (firstPaint !== null) {
      if (firstPaint.mode === "hidden") {
        // A newer record paints out of sight too, and its plain texts join the wait.
        return "hidden";
      }
      if (firstPaint.text !== pull.text) {
        firstPaint.plain = false;
        controller.requestMarkdown("body", pull.text);
      }
      firstPaint.text = pull.text;
      return "delayed";
    }
    const describedNow =
      pull.text.trim() === "" || insertableNow(controller.renderedFor("body", pull.text));
    const delayed = bodyShows === "conversation";
    if (delayed && describedNow) {
      firstPaintSpent = true;
      return null;
    }
    firstPaint = {
      mode: delayed ? "delayed" : "hidden",
      text: pull.text,
      plain: false,
      parts: new Set(),
      failed: new Set(),
      cover: null,
      since: Date.now(),
      timer: window.setTimeout(() => releaseFirstPaint("bound"), DESCRIPTION_HOLD_MS),
    };
    if (delayed) {
      controller.requestMarkdown("body", pull.text);
    }
    return firstPaint.mode;
  }

  /** Whether the description a delayed first paint waits for has come: it then shows final. */
  function firstPaintReady() {
    const held = firstPaint;
    if (held === null || held.mode !== "delayed") {
      return true;
    }
    return (
      held.plain ||
      held.text.trim() === "" ||
      insertableNow(controller.renderedFor("body", held.text))
    );
  }

  /**
   * An element's box, or null where nothing is laid out.
   *
   * @param {Element} element
   * @returns {DOMRect | null}
   */
  function boxOf(element) {
    return typeof element.getBoundingClientRect === "function"
      ? element.getBoundingClientRect()
      : null;
  }

  /**
   * The texts a hidden first paint still waits for: each plain, not failed, and on the page's
   * first screen, from the conversation's own layout, out of sight as it is. The screen is one
   * pane's height from the page's own top, where the page shows once installed, and not the
   * pane's view now: a page that replaces another is laid out where that one is scrolled to.
   * It is taken again at every check, since a text that renders changes height and moves the
   * texts below it. With no layout to measure, every plain text is waited for. The next
   * `FIRST_SCREEN_AHEAD` plain texts past the screen are `ahead`: asked for, not waited
   * on, so one that comes up as those above render is already on its way. A failed text on
   * the screen is among the texts waited for, and ends the wait as unavailable.
   *
   * @param {NonNullable<typeof firstPaint>} held
   * @returns {{waiting: [string, HTMLElement][], ahead: [string, HTMLElement][]}}
   */
  function firstScreenPlain(held) {
    const top = boxOf(container)?.top ?? null;
    const height = pane?.clientHeight || window.innerHeight || Number.POSITIVE_INFINITY;
    /** @type {[string, HTMLElement][]} */
    const waiting = [];
    /** @type {[string, HTMLElement][]} */
    const ahead = [];
    for (const [part, element] of texts) {
      if (element.querySelector(":scope > .github-pull-plain") === null) {
        continue;
      }
      const box = boxOf(element);
      if (box !== null && box.width === 0 && box.height === 0) {
        // Not laid out, so not shown.
        continue;
      }
      if (top === null || box === null || box.top - top < height) {
        if (held.failed.has(part)) {
          held.parts.add(part);
        } else {
          waiting.push([part, element]);
        }
      } else if (!held.failed.has(part) && ahead.length < FIRST_SCREEN_AHEAD) {
        ahead.push([part, element]);
      }
    }
    return { waiting, ahead };
  }

  /**
   * The loading blocks, once they have shown: a held first paint keeps them over itself, since
   * taking them away first would blink the body empty. Blocks not shown yet go at once.
   *
   * @returns {HTMLElement | null}
   */
  function shownLoading() {
    const blocks = /** @type {HTMLElement | null} */ (
      body.querySelector(":scope > .mb-delayed-loading")
    );
    return blocks !== null &&
      typeof window.getComputedStyle === "function" &&
      window.getComputedStyle(blocks).visibility === "visible"
      ? blocks
      : null;
  }

  /**
   * Release a held first paint whose wait is over. A hidden one asks for the first screen's
   * plain texts it finds, at its start and each time a text lands, until none is left.
   */
  function settleFirstPaint() {
    const held = firstPaint;
    if (held === null) {
      return;
    }
    if (held.mode === "hidden") {
      const { waiting, ahead } = firstScreenPlain(held);
      for (const [part] of waiting) {
        held.parts.add(part);
      }
      // The screen's texts first, then those just past it, as the Markdown queue allows.
      for (const [part, element] of [...waiting, ...ahead]) {
        const value = textOf.get(element);
        if (value !== undefined) {
          controller.requestMarkdown(part, value);
          showPending(element, part, value);
        }
      }
      if (waiting.length > 0) {
        return;
      }
    } else if (!firstPaintReady()) {
      return;
    }
    // Unavailable only for a text it waited for: one past the screen may fail unseen.
    const failedWaited = [...held.failed].some((part) => held.parts.has(part));
    releaseFirstPaint(failedWaited || held.plain ? "unavailable" : "met");
  }

  /**
   * Show the held conversation now, as it is: its wait was met, its bound passed, or another
   * tab took the body. The span says how long it held and why it ended, so a round can count
   * holds that ran to their bound.
   *
   * @param {"met" | "bound" | "unavailable" | "closed"} outcome
   * @param {boolean} [reveal] False for the page's own cancellation: its body stays as the
   *   page that is replacing it found it, out of sight, until that one is ready.
   */
  function releaseFirstPaint(outcome, reveal = true) {
    const held = firstPaint;
    if (held === null) {
      return;
    }
    window.clearTimeout(held.timer);
    firstPaint = null;
    firstPaintSpent = true;
    if (reveal) {
      body.classList.remove("github-pull-body-holding");
      held.cover?.remove();
    }
    mb.perf.measure("githubPull:firstPaintHold", () => {}, {
      number,
      heldMs: Date.now() - held.since,
      outcome,
      mode: held.mode,
      parts: held.parts.size,
    });
    if (outcome === "closed" || shown === null || listening.signal.aborted) {
      return;
    }
    const model = shown;
    if (held.mode === "delayed") {
      mb.perf.measure("githubPull:render", () => paint(model), { number });
    }
    painted(model);
  }

  function cancelTimeline() {
    cancelTimelineWarmup?.();
    cancelTimelineWarmup = null;
    if (commitTimeline?.read) {
      const { abort } = commitTimeline.read;
      commitTimeline.read = null;
      abort.abort();
    }
  }

  /** Timeline work follows an active Conversation with a full record (and Plane-A cache-only
   * reads may also warm ahead in T3 while viewing Guided Review or another PR sub-tab). */
  function followTimeline() {
    const revision = shown?.recordRevision ?? null;
    const source = stackIdentity?.source ?? null;
    if (commitTimeline?.revision !== revision || commitTimeline.source !== source) {
      cancelTimeline();
      commitTimeline =
        revision !== null && source !== null
          ? {
              revision,
              source,
              projection: null,
              etag: null,
              settled: false,
              cacheChecked: false,
              refreshRequested: false,
              retryPending: false,
              transientRetrySpent: false,
              polling: false,
              pollAttempts: 0,
              // When the wait the server named for a read its budget refused ends, in
              // `Date.now()` time; null for a transient failure's one retry. The wait
              // itself, which bounds what is left of it when the clock steps back.
              heldUntil: null,
              heldMs: 0,
              read: null,
            }
          : null;
    }
    const held = commitTimeline;
    paintTimeline(held?.projection ?? null, source ?? "");
    const onConversation = addressShows("");
    if (
      !active ||
      pageSuspended ||
      listening.signal.aborted ||
      held === null ||
      document.visibilityState !== "visible" ||
      (onConversation && discussion === null)
    ) {
      cancelTimeline();
      return;
    }
    if (held.settled) {
      cancelTimeline();
      return;
    }
    const isBrowserOnline =
      globalThis.navigator?.onLine !== false &&
      /** @type {{ __mbManualOffline?: boolean }} */ (window).__mbManualOffline !== true;
    const providerAllowed = isBrowserOnline && controller.timelineAllowed();
    /** @type {"cache" | "refresh" | "poll" | null} */
    let wantedKind = null;
    if (!held.cacheChecked) {
      // Cache-only GET is a Plane A local read: safe offline, while stale, and on any sub-tab.
      wantedKind = "cache";
    } else if (!onConversation) {
      // Keep upstream refresh & poll strictly gated on active Conversation.
      cancelTimeline();
      return;
    } else if (held.polling) {
      if (!isBrowserOnline || held.pollAttempts >= MAX_TIMELINE_POLLS) {
        held.polling = false;
        if (held.pollAttempts >= MAX_TIMELINE_POLLS) {
          held.settled = true;
        }
        cancelTimeline();
        return;
      }
      wantedKind = "poll";
    } else if (providerAllowed) {
      wantedKind = "refresh";
    }
    if (wantedKind === null) {
      cancelTimeline();
      return;
    }
    if (held.read?.kind === wantedKind) {
      return;
    }
    cancelTimeline();
    const kind = wantedKind;
    const retrying = kind === "refresh" && held.retryPending;
    const startRead = (/** @type {AbortSignal | undefined} */ warmSignal = undefined) => {
      if (
        !active ||
        pageSuspended ||
        listening.signal.aborted ||
        warmSignal?.aborted ||
        commitTimeline !== held ||
        held.settled ||
        (kind === "cache" && held.cacheChecked) ||
        (kind !== "cache" && !addressShows("")) ||
        held.read?.kind === kind
      ) {
        return;
      }
      const read = { kind, abort: new AbortController() };
      held.read = read;
      const onWarmAbort = () => read.abort.abort();
      warmSignal?.addEventListener("abort", onWarmAbort, { once: true });
      const owns = () =>
        commitTimeline === held && held.read === read && (kind === "cache" || addressShows(""));
      const adoptProjection = (/** @type {TimelineProjection | null} */ projection) => {
        if (
          projection !== null &&
          projection.state !== "unavailable" &&
          (held.projection === null ||
            projection.state === "complete" ||
            projection.events.length > held.projection.events.length)
        ) {
          const first = held.projection === null;
          const next = projection;
          held.projection = next;
          const nextEnrichmentKey = JSON.stringify([
            next.descriptionEditedAt ?? null,
            next.descriptionReactions ?? [],
            next.commentMeta ?? null,
            next.reviewThreads ?? [],
          ]);
          if (
            shown !== null &&
            shown.tab === "" &&
            shown.pull !== null &&
            !shown.corePreview &&
            nextEnrichmentKey !== lastTimelineEnrichmentKey
          ) {
            const wasFresh = discussion?.fresh ?? false;
            paintConversation(shown, livePullChanges(null, shown));
            if (discussion !== null) {
              discussion.fresh = wasFresh;
              discussion.projection = null;
            }
          }
          mb.perf.measure("githubPull:timelinePaint", () => paintTimeline(next, held.source), {
            number,
          });
          if (first) {
            mb.perf.measure("githubPull:timelineReady", () => {}, { number });
          }
        }
      };
      const timelineGetUrl = () =>
        `${TIMELINE_ROUTE}?number=${encodeURIComponent(String(number))}&record_revision=${encodeURIComponent(held.revision)}`;
      const load = async () => {
        if (!owns()) {
          return;
        }
        if (kind === "cache") {
          /** @type {TimelineProjection | null} */
          let projection = null;
          let ok = false;
          try {
            const response = await fetch(timelineGetUrl(), {
              method: "GET",
              headers: held.etag ? { "if-none-match": held.etag } : {},
              cache: "no-store",
              signal: read.abort.signal,
            });
            if (response.status === 200 && owns()) {
              held.etag = response.headers.get("etag") ?? held.etag;
              projection = readTimelineProjection(await response.json(), held.revision);
              ok = projection !== null;
            }
          } catch {
            // The held discussion is already readable when the optional projection fails.
          }
          if (!owns() || read.abort.signal.aborted) {
            if (held.read === read) {
              held.read = null;
            }
            return;
          }
          held.read = null;
          held.cacheChecked = true;
          adoptProjection(projection);
          if (!ok) {
            held.settled = true;
            if (held.projection === null) {
              retireRows();
            }
            return;
          }
          if (projection !== null && projection.state !== "unavailable" && !projection.retryable) {
            held.settled = true;
            return;
          }
          if (projection?.refreshing) {
            held.polling = true;
            held.pollAttempts = 0;
            followTimeline();
            return;
          }
          if (projection?.retryable && projection.heldMs !== null) {
            held.retryPending = true;
            held.heldMs = projection.heldMs;
            held.heldUntil = Date.now() + projection.heldMs;
          }
          followTimeline();
          return;
        }
        if (kind === "poll") {
          let status = 0;
          /** @type {TimelineProjection | null} */
          let projection = null;
          try {
            const response = await fetch(timelineGetUrl(), {
              method: "GET",
              headers: held.etag ? { "if-none-match": held.etag } : {},
              cache: "no-store",
              signal: read.abort.signal,
            });
            status = response.status;
            if (status === 200 && owns()) {
              held.etag = response.headers.get("etag") ?? held.etag;
              projection = readTimelineProjection(await response.json(), held.revision);
            }
          } catch {
            // Back off on transient transport errors while polling.
          }
          if (!owns()) {
            return;
          }
          held.read = null;
          if (status === 304) {
            held.pollAttempts += 1;
            followTimeline();
            return;
          }
          if (status !== 200 || projection === null) {
            held.pollAttempts += 1;
            if (held.pollAttempts >= MAX_TIMELINE_POLLS) {
              held.polling = false;
              held.settled = true;
              if (held.projection === null) {
                retireRows();
              }
            } else {
              followTimeline();
            }
            return;
          }
          adoptProjection(projection);
          if (projection.refreshing) {
            held.pollAttempts += 1;
            followTimeline();
            return;
          }
          held.polling = false;
          held.pollAttempts = 0;
          if (projection.state !== "unavailable" && !projection.retryable) {
            held.settled = true;
            return;
          }
          if (projection.retryable && projection.heldMs !== null) {
            held.settled = false;
            held.retryPending = true;
            held.heldMs = projection.heldMs;
            held.heldUntil = Date.now() + projection.heldMs;
            followTimeline();
            return;
          }
          if (projection.retryable && !held.transientRetrySpent) {
            held.settled = false;
            held.retryPending = true;
            held.heldUntil = null;
            held.heldMs = 0;
            followTimeline();
            return;
          }
          if (projection.state === "unavailable" && !held.refreshRequested) {
            // If an earlier in-flight job ended without publishing for this revision (e.g.
            // cancelled or superseded), issue one refresh request for this revision before
            // settling.
            followTimeline();
            return;
          }
          held.settled = true;
          if (held.projection === null) {
            retireRows();
          }
          return;
        }
        // kind === "refresh": coordinator-managed POST pull-timeline-refresh (Plane B upstream).
        if (
          !controller.timelineAllowed() ||
          navigator.onLine === false ||
          /** @type {{ __mbManualOffline?: boolean }} */ (window).__mbManualOffline === true
        ) {
          held.read = null;
          followTimeline();
          return;
        }
        if (retrying) {
          // The transient retry budget is spent when the provider request starts, even if aborted.
          // A read the server's budget held spent none: it is asked for until it is read.
          const afterHold = held.heldUntil !== null;
          held.retryPending = false;
          held.heldUntil = null;
          if (!afterHold) {
            held.transientRetrySpent = true;
          }
        }
        held.refreshRequested = true;
        let status = 0;
        /** @type {TimelineProjection | null} */
        let projection = null;
        try {
          const response = await fetch(TIMELINE_REFRESH_ROUTE, {
            method: "POST",
            headers: { "content-type": "application/json" },
            cache: "no-store",
            body: JSON.stringify({ number, record_revision: held.revision }),
            signal: read.abort.signal,
          });
          status = response.status;
          if ((status === 200 || status === 202) && owns()) {
            const decoded = await response.json();
            const rawTimeline =
              decoded !== null && typeof decoded === "object" && "timeline" in decoded
                ? decoded.timeline
                : decoded;
            projection = readTimelineProjection(rawTimeline, held.revision);
          }
        } catch {
          // The held discussion is already readable when the optional refresh fails.
        }
        if (!owns()) {
          return;
        }
        held.read = null;
        adoptProjection(projection);
        if (projection !== null && projection.state !== "unavailable" && !projection.retryable) {
          held.settled = true;
          return;
        }
        if (status === 202 || projection?.refreshing) {
          held.polling = true;
          held.pollAttempts = 0;
          followTimeline();
          return;
        }
        if (projection?.retryable && projection.heldMs !== null) {
          // The server's budget or rate limit refused the read: ask again when it says.
          held.settled = false;
          held.retryPending = true;
          held.heldMs = projection.heldMs;
          held.heldUntil = Date.now() + projection.heldMs;
          followTimeline();
          return;
        }
        if (projection?.retryable && !held.transientRetrySpent) {
          held.settled = false;
          held.retryPending = true;
          held.heldUntil = null;
          held.heldMs = 0;
          followTimeline();
          return;
        }
        held.settled = true;
        if (held.projection === null) {
          // This record has no projection, so the rows an earlier one placed are not its own.
          retireRows();
        }
      };
      if (kind === "poll") {
        const delay = Math.min(
          TIMELINE_POLL_CAP_MS,
          TIMELINE_POLL_BASE_MS * 2 ** held.pollAttempts,
        );
        const timer = window.setTimeout(() => void load(), delay);
        read.abort.signal.addEventListener("abort", () => window.clearTimeout(timer), {
          once: true,
        });
      } else if (retrying) {
        // A paint during a refresh ask cancels the wait (`timelineAllowed`), and the next one
        // waits only what is left of it, so the server's minute is a period, not a minimum
        // that each refresh ask starts again (review B3 of #737), and never more than the
        // server asked when the clock steps back (review D4).
        const delay =
          held.heldUntil === null
            ? TIMELINE_RETRY_MS
            : Math.min(held.heldMs, Math.max(0, held.heldUntil - Date.now()));
        const timer = window.setTimeout(() => void load(), delay);
        read.abort.signal.addEventListener("abort", () => window.clearTimeout(timer), {
          once: true,
        });
      } else if (kind === "cache" && !addressShows("")) {
        return load().finally(() => {
          warmSignal?.removeEventListener("abort", onWarmAbort);
        });
      } else if (typeof window.requestAnimationFrame === "function") {
        let frame = window.requestAnimationFrame(() => {
          frame = window.requestAnimationFrame(() => void load());
        });
        read.abort.signal.addEventListener("abort", () => window.cancelAnimationFrame(frame), {
          once: true,
        });
      } else {
        const timer = window.setTimeout(() => void load(), 0);
        read.abort.signal.addEventListener("abort", () => window.clearTimeout(timer), {
          once: true,
        });
      }
    };
    if (kind === "cache" && !onConversation) {
      const runWarmup = (/** @type {AbortSignal | undefined} */ warmSignal) => {
        cancelTimelineWarmup = null;
        if (!warmSignal?.aborted) {
          return startRead(warmSignal);
        }
      };
      if (typeof warmup?.registerWarmup === "function") {
        cancelTimelineWarmup = warmup.registerWarmup(
          "T3",
          `pull:${number}:timeline`,
          ({ signal: s }) => runWarmup(s),
          { scope: `pull:${number}`, timeoutMs: PREFETCH_IDLE_TIMEOUT_MS },
        );
      } else if (typeof mb.whenIdle === "function") {
        cancelTimelineWarmup = mb.whenIdle(() => void runWarmup(undefined), {
          timeout: PREFETCH_IDLE_TIMEOUT_MS,
        });
      } else {
        void startRead();
      }
      return;
    }
    void startRead();
  }

  /**
   * What follows a paint: the commits it may read, and once no first paint is held, the
   * page's readiness and its milestones. A held first paint that can paint now does, and
   * comes back here once.
   *
   * @param {PullModel} model
   */
  function painted(model) {
    followTimeline();
    if (firstPaint !== null) {
      settleFirstPaint();
      return;
    }
    if (model.contentReady) {
      resolveReady();
    }
    if (!listening.signal.aborted && shown === model && model.pull !== null && model.tab === "") {
      // DOM readiness is not a painted milestone; the browser probe observes that boundary.
      mb.perf.measure("githubPull:descriptionReady", () => {}, {
        number,
        preview: model.corePreview,
      });
      if (!model.corePreview) {
        mb.perf.measure("githubPull:conversationReady", () => {}, { number });
      }
    }
  }

  window.addEventListener?.(
    "metabrowser:pin-changed",
    () => {
      textViewsOpen = false;
      textsLinkedFor = "";
      relinkTexts();
    },
    { signal: listening.signal, once: true },
  );
  /** @type {Set<() => void>} */
  const refreshDetailListeners = new Set();
  const controller = createPullController(
    {
      errors: mb.errors,
      onRawPayloadBytes: ctx.onRawPayloadBytes,
      savedData: mb.savedGitHubData,
      async request(method, route, options) {
        /** @type {Record<string, string>} */
        const headers = {};
        if (method === "GET" && options.etag) {
          headers["if-none-match"] = options.etag;
        }
        if (method === "POST") {
          headers["content-type"] = "application/json";
        }
        const send = async (/** @type {AbortSignal} */ requestSignal) => {
          const response = await fetch(route, {
            method,
            headers,
            cache: "no-store",
            body: method === "POST" ? JSON.stringify(options.body ?? {}) : undefined,
            signal: requestSignal,
          });
          let decoded = null;
          if (response.status !== 304) {
            try {
              decoded = await mb.perf.measureAsync("githubPull:decode", () => response.json(), {
                route: route.split("?")[0],
              });
            } catch {
              decoded = null;
            }
          }
          return {
            status: response.status,
            etag: response.headers.get("etag"),
            body: decoded,
            verified: response.headers.get(VERIFIED_HEADER),
          };
        };
        if (options.signal) {
          return send(options.signal);
        }
        return mb.errors.withRequestDeadline(send, {
          owner: listening.signal,
          timeoutMs: MARKDOWN_REQUEST_TIMEOUT_MS,
        });
      },
      schedule: (callback, delayMs) => window.setTimeout(callback, delayMs),
      cancel: (handle) => window.clearTimeout(/** @type {number} */ (handle)),
      now: () => Date.now(),
      isVisible: () => !pageSuspended && document.visibilityState === "visible",
      isOnline: () =>
        globalThis.navigator?.onLine !== false &&
        /** @type {{ __mbManualOffline?: boolean }} */ (window).__mbManualOffline !== true,
      ownsChanges: () => !pageSuspended && onDiffRoute(),
      ownsConversation: () =>
        active && !pageSuspended && mb.sourceKind() === "filesystem" && addressShows(""),
      scheduleComparison(callback) {
        /** @type {(() => void) | undefined} */
        let cancelIdle;
        // Wait until the reader stops on this page, as with a stale metadata refresh.
        const timer = window.setTimeout(() => {
          cancelIdle = mb.whenIdle(callback);
        }, REFRESH_ASK_MS);
        return () => {
          window.clearTimeout(timer);
          cancelIdle?.();
        };
      },
      render(model, identity, rawEnvelope) {
        stackIdentity = identity;
        if (rawEnvelope !== undefined) {
          latestEnvelope = rawEnvelope;
          const fileCount = manifestFiles(rawEnvelope?.record?.comparison);
          if (fileCount !== null) {
            knownFilesCount = fileCount;
          }
        }
        mb.perf.measure("githubPull:render", () => paint(model), { number });
        painted(model);
      },
      // The diff plugin's one switch, which this page's Changes uses too, so a View on
      // branch and a Browse code never race, and both say a refusal in the same words. The
      // switch is in a module the diff plugin loads on demand, so the plugin's assets, or
      // that module, failing to load is said as a failed request, never left unhandled.
      async switchPin(selection, wanted) {
        const failed = /** @type {const} */ ({
          kind: "refused",
          message: "The switch request failed.",
        });
        try {
          await mb.ensureKindAssets("diff");
          const view = /** @type {{switchPin?: PullDependencies["switchPin"]} | null} */ (
            mb.getRegisteredView("diff", "diff")
          );
          return typeof view?.switchPin === "function"
            ? await view.switchPin(selection, wanted)
            : failed;
        } catch {
          return failed;
        }
      },
      navigate: (href) => window.location.assign(href),
      renderMarkdown,
      listed: listedState,
      listedComments(pullNumber) {
        const stored = mb.objects?.get?.({ type: "pull-request", id: String(pullNumber) });
        return stored && typeof stored.comments_count === "number" ? stored.comments_count : null;
      },
      noteRecord,
      heardStatus: documentReadiness.heard,
      refreshDetailChanged() {
        for (const listener of refreshDetailListeners) {
          listener();
        }
      },
      textUnavailable(part, text, note) {
        if (note) {
          refusedText(part, text, note);
        }
        showPendingPart(part);
        // A text a held first paint waits for will not come: it shows plain, and waits no longer.
        const held = firstPaint;
        if (held?.mode === "delayed" && part === "body" && held.text === text) {
          held.plain = true;
        } else if (held?.mode === "hidden") {
          // Only for the text the part shows now: a newer record's text is asked again.
          const element = texts.get(part);
          if (element !== undefined && textOf.get(element) === text) {
            held.failed.add(part);
          }
        }
        settleFirstPaint();
      },
      timelineStateChanged: followTimeline,
    },
    {
      number,
      tab: typeof ctx.tab === "string" ? ctx.tab : "",
      reader: ctx.reader ?? null,
      checkoutHead: mb.sourceKind() === "filesystem" ? (mb.repository?.revision ?? null) : null,
      checkoutPin,
      sourceRoutes: window.METABROWSER_SOURCE_ROUTES === true,
    },
  );
  /** @type {() => void} */
  let releaseHealth = () => {};
  /** @type {ReturnType<typeof watchStacks> | null} */
  let stacks = null;
  /** @type {ReturnType<typeof keepPlace> | null} */
  let place = null;

  // The browserless sessions' window has no event target; a browser's always does.
  const handleConnectivity = (/** @type {boolean} */ nowOnline) => {
    if (listening.signal.aborted || pageSuspended) {
      return;
    }
    if (!nowOnline) {
      cancelTimeline();
      if (commitTimeline !== null) {
        commitTimeline.polling = false;
      }
      controller.onConnectivityChange();
      return;
    }
    if (docsChanged === null) {
      docsFor = "";
    }
    if (
      commitTimeline !== null &&
      (commitTimeline.projection === null || commitTimeline.projection.retryable)
    ) {
      commitTimeline.settled = false;
      commitTimeline.refreshRequested = false;
      commitTimeline.retryPending = false;
      commitTimeline.transientRetrySpent = false;
      commitTimeline.heldUntil = null;
      commitTimeline.heldMs = 0;
      commitTimeline.polling = false;
      commitTimeline.pollAttempts = 0;
    }
    controller.onConnectivityChange();
    if (shown !== null) {
      askDocs(shown);
    }
    followTimeline();
  };

  function attachPlace() {
    if (pane === null || place !== null || pageSuspended || listening.signal.aborted) {
      return;
    }
    place = keepPlace(
      pane,
      body,
      () => !pageSuspended && addressShows(shown?.tab ?? ""),
      {
        pathOf: (block) => activeDiffSlot()?.handle?.pathForSection?.(block) ?? null,
        sectionOf(path) {
          const section = activeDiffSlot()?.handle?.sectionForPath;
          return typeof section === "function" ? section(path) : undefined;
        },
      },
      () => activeSubTabSlot()?.host ?? body,
    );
  }

  /**
   * Attach active-session shortcuts, health provider, document/window listeners, stack
   * watcher, and stack readiness. Called on initial mount and on `resume()`.
   */
  function attachActiveSession() {
    sessionAbort.abort();
    sessionAbort = new AbortController();
    const { signal } = sessionAbort;
    tabKeys = attachTabKeys(
      mb.shortcuts,
      tabLinks,
      (tab) => {
        // A hidden tab's key does nothing, as its link offers nothing.
        if (!tabLinks.some(({ id, link }) => id === tab && link.hidden)) {
          page.setTab(routeForTab(tab, shown?.pull?.text ?? null));
        }
      },
      signal,
    );
    releaseHealth();
    releaseHealth =
      mb.objects?.registerHealthProvider?.("github-pull", () => controller.health()) ?? (() => {});
    document.addEventListener(
      "visibilitychange",
      () => {
        controller.onVisibilityChange();
        if (document.visibilityState !== "visible") {
          for (const node of container.querySelectorAll(".tree-item-flash-in")) {
            mb.clearChangeHighlight(/** @type {HTMLElement} */ (node));
          }
        }
        followTimeline();
        // A page opened behind another tab is not prefetched until it is looked at: the
        // wish is not recorded while hidden, so it is asked again when shown, on every tab
        // that paints it (A2 of review A on #470).
        if (document.visibilityState === "visible" && shown !== null) {
          wantComparison(shown);
        }
      },
      { signal },
    );
    for (const type of ["online", "offline"]) {
      window.addEventListener?.(
        type,
        () => {
          handleConnectivity(
            type === "online" &&
              /** @type {{ __mbManualOffline?: boolean }} */ (window).__mbManualOffline !== true,
          );
        },
        { signal },
      );
    }
    window.addEventListener?.(
      "metabrowser:connectivity",
      () => {
        handleConnectivity(
          navigator.onLine !== false &&
            /** @type {{ __mbManualOffline?: boolean }} */ (window).__mbManualOffline !== true,
        );
      },
      { signal },
    );
    window.addEventListener?.(
      "hashchange",
      () => {
        if (shown?.tab === "") {
          scrollToCommentFragment(subTabSlots.get("conversation")?.host ?? body, mb, signal);
        }
      },
      { signal },
    );
    stackReadiness?.dispose();
    stackReadiness = createStackReadiness();
    stacks?.dispose();
    stacks = watchStacks(
      (index) => {
        stackIndex = index;
        if (shown !== null && !listening.signal.aborted && !pageSuspended) {
          paintStacks(shown);
        }
      },
      true,
      false,
      requests,
    );
  }

  attachActiveSession();
  void controller.start();

  function activate() {
    if (listening.signal.aborted || active) {
      return;
    }
    active = true;
    followTimeline();
    if (shown !== null) {
      scheduleCommitsWarmup(shown);
      schedulePullCounterpartsWarmup(shown);
    }
    controller.fetchIdleChanges();
    attachPlace();
    place?.keeper.land();
  }

  /**
   * Stop active-session work (shortcuts, listeners, health provider, timers, observers,
   * prefetches) without mutating mounted sub-tab DOM. Shared by reversible `suspend()` and
   * legacy handoff `cancelPending()`.
   */
  function stopActiveSession() {
    if (firstPaint !== null) {
      releaseFirstPaint("closed", false);
    }
    sessionAbort.abort();
    tabKeys = [];
    headerNumbers.clear();
    releaseHealth();
    releaseHealth = () => {};
    place?.dispose();
    place = null;
    controller.pause();
    cancelTimeline();
    cancelGuideAhead?.();
    cancelGuideAhead = null;
    guideAhead = null;
    cancelCommitsAhead?.();
    cancelCommitsAhead = null;
    commitsAheadKey = "";
    cancelCounterpartsAhead?.();
    cancelCounterpartsAhead = null;
    counterpartsAheadKey = "";
    warmup?.cancelScope?.(`pull:${number}`);
    observer?.disconnect();
    stacks?.dispose();
    stacks = null;
    stackReadiness?.dispose();
    stackReadiness = null;
    for (const menu of stackMenus.values()) {
      menu.close();
    }
    prefetch.dispose();
    docsPrefetch.dispose();
    markdownAsked.concise.controller?.abort();
    markdownAsked.concise = { key: "", controller: null };
    markdownAsked["prefer-full"].controller?.abort();
    markdownAsked["prefer-full"] = { key: "", controller: null };
    docsAsking?.abort();
    docsAsking = null;
    if (docsChanged === null) {
      docsFor = "";
    }
    cancelCurrentFileBridge();
    unwatchCurrentFile?.();
    unwatchCurrentFile = null;
    reportCurrentFile(null);
  }

  /**
   * Reversible surface suspension: tears down active-session shortcuts, listeners, health
   * provider, timers, observers, and active sub-tab observers WITHOUT aborting `listening`,
   * disposing `controller`, or destroying mounted sub-tab DOM trees.
   */
  function suspend() {
    if (disposed || pageSuspended) {
      return;
    }
    pageSuspended = true;
    stopActiveSession();
    summaryShown.handle?.suspend?.();
    for (const entry of textDiagrams.values()) {
      entry.suspend();
    }
    const currentSlot = activeSubTabSlot();
    if (currentSlot !== null) {
      suspendSubTab(currentSlot);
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
        ? /** @type {{ tab?: string, file?: string, commit?: string, jumped?: boolean, restore?: boolean }} */ (
            resumeCtx.route
          )
        : typeof resumeCtx.tab === "string"
          ? /** @type {{ tab: string, file?: string, commit?: string, jumped?: boolean, restore?: boolean }} */ (
              resumeCtx
            )
          : null;
    if (raw === null || typeof raw.tab !== "string") {
      return false;
    }
    const restore = resumeCtx.restore === true || raw.restore === true;
    const commitTarget =
      typeof raw.commit === "string" && raw.commit !== ""
        ? raw.commit
        : typeof raw.file === "string"
          ? raw.file
          : "";
    if (raw.jumped === true) {
      page.setTab(raw.tab);
    } else if (restore) {
      const target = raw.tab === "commits" ? commitTarget : (raw.file ?? "");
      page.land({ tab: raw.tab, ...(target ? { file: target } : {}) });
    } else if (raw.tab === "commits") {
      page.showCommit(commitTarget);
    } else if (raw.file) {
      page.showFile(raw.file);
    } else {
      page.setTab(raw.tab);
    }
    return true;
  }

  /**
   * Resume a suspended pull-request surface: recreates `sessionAbort`, re-attaches active
   * shortcuts, listeners, health provider, stack watcher, and `keepPlace`, reconciles
   * theme/ages/route, and resumes controller polling and timeline work.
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
    prefetch = makePrefetch();
    docsPrefetch = makeDocsPrefetch();
    attachActiveSession();
    summaryShown.handle?.resume?.();
    if (active) {
      attachPlace();
    }
    retellAges(mb, header);
    if (shown !== null) {
      paintHeader(shown);
      paintStacks(shown);
      askDocs(shown);
      wantComparison(shown);
    }
    if (resumeCtx?.themeEpochChanged === true) {
      for (const slot of subTabSlots.values()) {
        if (slot.mounted) {
          slot.themeDirty = true;
        }
      }
    }
    const currentSlot = activeSubTabSlot();
    const rawResumeRoute =
      resumeCtx && typeof resumeCtx === "object"
        ? "route" in resumeCtx && resumeCtx.route && typeof resumeCtx.route === "object"
          ? /** @type {{ tab?: string, file?: string }} */ (resumeCtx.route)
          : typeof resumeCtx.tab === "string"
            ? /** @type {{ tab: string, file?: string }} */ (resumeCtx)
            : null
        : null;
    const targetTabId =
      rawResumeRoute?.tab === "commits"
        ? "commits"
        : typeof rawResumeRoute?.file === "string" && rawResumeRoute.file !== ""
          ? "files"
          : typeof rawResumeRoute?.tab === "string"
            ? subTabIdFor(shownTabFor(rawResumeRoute.tab, shown?.pull?.text ?? null))
            : null;
    const switchingToOtherTab =
      targetTabId !== null && currentSlot !== null && targetTabId !== currentSlot.id;
    if (
      currentSlot !== null &&
      !switchingToOtherTab &&
      shown !== null &&
      shown.pull !== null &&
      (currentSlot.host.getAttribute("data-subtab-state") !== "active" || currentSlot.suspended)
    ) {
      setSubTabHostState(currentSlot.host, "active");
      place?.invalidate?.();
      if (currentSlot.dirty || !currentSlot.mounted) {
        paint(shown);
      } else {
        resumeSubTab(currentSlot);
      }
    }
    applyResumeRoute(resumeCtx);
    const visibleSlot = activeSubTabSlot();
    if (
      visibleSlot !== null &&
      shown !== null &&
      shown.pull !== null &&
      (visibleSlot.host.getAttribute("data-subtab-state") !== "active" || visibleSlot.suspended)
    ) {
      setSubTabHostState(visibleSlot.host, "active");
      place?.invalidate?.();
      if (visibleSlot.dirty || !visibleSlot.mounted) {
        paint(shown);
      } else {
        resumeSubTab(visibleSlot);
      }
    } else if (visibleSlot?.mounted && visibleSlot.themeDirty) {
      visibleSlot.themeDirty = false;
      refreshSubTabTheme(visibleSlot);
    }
    controller.resume({ pollIfStale: true });
    followTimeline();
  }

  /**
   * Evict one heavy sub-tab slot under composite weight pressure in priority order
   * (inactive `files` -> inactive `docs` -> inactive `commits` -> if suspended, active
   * `files`/`docs`). Returns true if a slot was evicted, false when none remain.
   *
   * @returns {boolean}
   */
  function trim() {
    if (disposed) {
      return false;
    }
    /** @type {Array<"files" | "docs" | "commits">} */
    const candidates = [];
    for (const id of /** @type {const} */ (["files", "docs", "commits"])) {
      if (id !== activeSubTabId) {
        candidates.push(id);
      }
    }
    if (pageSuspended && (activeSubTabId === "files" || activeSubTabId === "docs")) {
      candidates.push(activeSubTabId);
    }
    for (const id of candidates) {
      const slot = subTabSlots.get(id);
      if (slot === undefined) {
        continue;
      }
      if (id === "files" || id === "docs") {
        if (diffSlots[id].handle !== null || slot.mounted || slot.host.childNodes.length > 0) {
          disposeDiffSlot(id);
          return true;
        }
      } else if (id === "commits") {
        if (commitsMount.view !== null || slot.mounted || slot.host.childNodes.length > 0) {
          disposeCommitsView();
          slot.handle = null;
          slot.mounted = false;
          slot.dirty = true;
          slot.renderedKey = null;
          slot.host.replaceChildren();
          return true;
        }
      }
    }
    return false;
  }

  /** Stop ownership-bound work while preserving this page's inert handoff DOM (legacy path). */
  function cancelPending() {
    if (cancelled || disposed) {
      return;
    }
    cancelled = true;
    pageSuspended = true;
    resolveReady();
    filesRefresh = null;
    wantedFile = null;
    wantedCommit = "";
    stopActiveSession();
    disposeCommitsView();
    listening.abort();
    refreshDetailListeners.clear();
    // The handoff keeps the texts on screen, but their links' cards are this page's.
    unlinkTexts([container, ...sections.values()]);
    disposeGuided();
    for (const check of [...pendingWatchers]) {
      check();
    }
    summaryBrief?.dispose();
    // A disposed binding leaves its figures as drawn, so the handoff keeps them on screen.
    for (const text of [...textDiagrams.keys()]) {
      disposeTextDiagrams(text);
    }
    for (const node of body.querySelectorAll(".github-pull-diff-loading")) {
      node.remove();
    }
    controller.dispose();
    summaryShown.handle?.dispose();
    summaryShown = { key: "", claim: summaryShown.claim + 1, handle: null };
    // A wait the reader left before it ended never completed for them (reported if late).
    summaryWait?.end("never_completed");
    summaryWait = null;
    refreshWait?.end("never_completed");
    refreshWait = null;
    for (const menu of stackMenus.values()) {
      menu.dispose();
    }
    stackMenus.clear();
    diffSlots.docs.handle?.cancelPending?.();
    diffSlots.files.handle?.cancelPending?.();
    currentFileListeners.clear();
  }

  /** Idempotent terminal teardown of the entire pull-request page and all mounted sub-tabs. */
  function dispose() {
    if (disposed) {
      return;
    }
    disposed = true;
    pageSuspended = true;
    stopActiveSession();
    releaseFirstPaint("closed", false);
    resolveReady();
    filesRefresh = null;
    wantedFile = null;
    wantedCommit = "";
    listening.abort();
    refreshDetailListeners.clear();
    unlinkTexts([container, ...sections.values()]);
    disposeGuided();
    disposeCommitsView();
    for (const which of /** @type {const} */ (["docs", "files"])) {
      const diffSlot = diffSlots[which];
      diffSlot.claim += 1;
      diffSlot.renderAbort?.abort();
      diffSlot.renderAbort = null;
      diffSlot.handle?.dispose?.();
      diffSlot.handle = null;
      diffSlot.host = null;
      diffSlot.for = null;
    }
    for (const slot of subTabSlots.values()) {
      slot.handle = null;
      slot.mounted = false;
      slot.dirty = true;
      slot.suspended = false;
      slot.themeDirty = false;
      slot.renderedKey = null;
    }
    subTabSlots.clear();
    activeSubTabId = null;
    for (const check of [...pendingWatchers]) {
      check();
    }
    summaryBrief?.dispose();
    for (const text of [...textDiagrams.keys()]) {
      disposeTextDiagrams(text);
    }
    for (const node of body.querySelectorAll(".github-pull-diff-loading")) {
      node.remove();
    }
    controller.dispose();
    summaryShown.handle?.dispose();
    summaryShown = { key: "", claim: summaryShown.claim + 1, handle: null };
    summaryWait?.end("never_completed");
    summaryWait = null;
    refreshWait?.end("never_completed");
    refreshWait = null;
    for (const menu of stackMenus.values()) {
      menu.dispose();
    }
    stackMenus.clear();
    currentFileListeners.clear();
  }

  const page = Object.freeze({
    ready,
    activate,
    suspend,
    resume,
    trim,
    cancelPending,
    /** Whether the displayed PR has authoritative membership for stack navigation. */
    hasStack: () => currentStack() !== null,
    /** Move toward the base (-1) or top (+1), preserving the active PR tab.
     * Endpoints consume the command without navigating to an unrelated row.
     * @param {-1 | 1} delta
     */
    moveStack(delta) {
      const stack = currentStack();
      if (stack === null) {
        return false;
      }
      const at = stack.pulls.indexOf(number) + delta;
      if (at >= 0 && at < stack.pulls.length) {
        void open(memberRoute(stack.pulls[at], stackTab(controller.snapshot().tab)));
      }
      return true;
    },
    /**
     * Show a tab. A tab owns the address (Browser URL Grammar), so a call from beside the
     * page goes through the route, which moves the address and calls back here, and Back
     * then behaves as it does after a click; the route's own calls find the address in
     * place already.
     *
     * @param {string} next
     */
    setTab(next) {
      if (TABS.includes(next) && !onPageRoute(window.location.pathname, number, next)) {
        // A tab already on screen at another of the page's addresses, Guided Review on the
        // front page, stays where it is: its own address would be a second history entry
        // of the same view.
        if (!addressShows(shownTabFor(next, shown?.pull?.text ?? null))) {
          void open({ number, tab: next });
        }
        return;
      }
      const clearedCommit = next === "commits" && wantedCommit !== "";
      if (next === "commits") {
        wantedCommit = "";
      }
      const changed = controller.snapshot().tab !== shownTabFor(next, shown?.pull?.text ?? null);
      if (shownTabFor(next, shown?.pull?.text ?? null) !== "") {
        pendingConversationScroll = false;
      }
      inSetTab = true;
      try {
        controller.setTab(next);
      } finally {
        inSetTab = false;
      }
      if (clearedCommit) {
        const commitsSlot = subTabSlots.get("commits");
        if (commitsSlot !== undefined) {
          commitsSlot.dirty = true;
          commitsSlot.renderedKey = null;
        }
        commitsMount.view?.showCommit("");
      }
      const consumeConversationScroll =
        pendingConversationScroll && shown?.tab === "" && shown?.pull !== null;
      if (consumeConversationScroll) {
        pendingConversationScroll = false;
      }
      if ((changed || clearedCommit) && !consumeConversationScroll) {
        place?.keeper.land();
      }
      rememberLanded();
      if (consumeConversationScroll) {
        scrollToConversation();
      } else if (shown?.tab === "" && window.location.hash) {
        scrollToCommentFragment(
          subTabSlots.get("conversation")?.host ?? body,
          mb,
          sessionAbort.signal,
        );
      }
      resumeWarmupIfCurrent(warmup?.generation?.());
    },
    /**
     * History arrived at this route. Its saved position takes priority over a file start,
     * and stays held while a newly mounted diff changes height.
     * @param {{tab: string, file?: string}} route
     */
    land(route) {
      const landGen = warmup?.generation?.();
      if (route.tab === "commits") {
        wantedCommit = (route.file ?? "").trim().toLowerCase();
      } else {
        wantedCommit = "";
      }
      controller.setTab(route.tab);
      if (route.tab === "commits" && commitsMount.view !== null) {
        commitsMount.view.showCommit(wantedCommit);
      }
      place?.keeper.land();
      wantedFile =
        route.tab === "files" && !place?.keeper.snapshot().holding ? (route.file ?? null) : null;
      landFile();
      rememberLanded();
      if (shown?.tab === "" && window.location.hash) {
        scrollToCommentFragment(
          subTabSlots.get("conversation")?.host ?? body,
          mb,
          sessionAbort.signal,
        );
      }
      resumeWarmupIfCurrent(landGen);
    },
    /**
     * Show one commit of this pull request (`/pull/<n>/commits/<sha>`), or the commit list
     * when *sha* is empty.
     *
     * @param {string} sha
     */
    showCommit(sha) {
      const nextSha = (sha ?? "").trim().toLowerCase();
      const changedCommit = wantedCommit !== nextSha;
      wantedCommit = nextSha;
      const commitsSlot = subTabSlots.get("commits");
      if (commitsSlot !== undefined && changedCommit) {
        commitsSlot.dirty = true;
      }
      controller.setTab("commits");
      if (commitsMount.view !== null && changedCommit) {
        commitsMount.view.showCommit(wantedCommit);
      }
    },
    /** History is about to leave this entry: write its place now. */
    flush() {
      place?.keeper.flush();
    },
    /**
     * Go to a file of Files changed, for a list of the pull request's files beside the page.
     * docs/project/architecture/arch-diff-pipeline.md, "Hydration", says what it promises.
     *
     * @param {string} path
     * @returns {import("../diff/diff-view.js").FileJump | {kind: "no_diff", path: string}}
     */
    scrollToFile: jumpTo,
    /**
     * Show one changed file, as its address `/pull/<n>/files/<path>` names it: Files changed,
     * with the diff at that file. Whoever calls moves the address, the page host before it or
     * a walk of the Pulls tab's files once it stops, so this moves none. Until the diff has
     * mounted the file waits, and the newest asked for is the one shown. A reader's new
     * selection ends any earlier history landing's hold.
     *
     * The answer is the jump's, or `no_diff` for a file that waits for the diff.
     * *settling* is a walk's: Changes shows what the address it will settle on asks for,
     * until the route confirms the tab or `walkCancelled` says it will not.
     *
     * @param {string} path
     * @param {{settling?: boolean}} [how]
     * @returns {import("../diff/diff-view.js").FileJump | {kind: "no_diff", path: string}}
     */
    showFile(path, how = {}) {
      place?.keeper.readerMoved();
      const settling = how.settling === true;
      // A walk's every key repeats its claim, which would change nothing but cost a model.
      // Only Changes can be settling, so a repeated claim is already on it.
      if (!(settling && controller.snapshot().settling)) {
        controller.setTab("files", { settling });
      }
      wantedFile = path;
      // A walk's key moves no address: the walk lands the page once it stops (`setTab`).
      if (!settling) {
        rememberLanded();
      }
      return (activeSubTabId === "files" ? landFile() : null) ?? { kind: "no_diff", path };
    },
    /**
     * Whether Files changed holds a path, typed as `scrollToFile` is: `no_diff` while no
     * diff is mounted, else what the diff says, `file` or `not_in_comparison`.
     *
     * @param {string} path
     * @returns {import("../diff/diff-view.js").FileLookup | {kind: "no_diff", path: string}}
     */
    fileForPath(path) {
      if (activeSubTabId !== "files") {
        // Docs holds the documents alone, and other tabs do not display the full diff.
        return { kind: "no_diff", path };
      }
      const lookup = diffSlots.files.handle?.fileForPath;
      return typeof lookup === "function" ? lookup(path) : { kind: "no_diff", path };
    },
    /** A walk that showed a file with *settling* stopped without moving the address there. */
    walkCancelled() {
      controller.walkCancelled();
    },
    /** Settles when a diff asked for by `setTab("files")` has mounted. */
    whenFilesReady: () => diffMounted,
    currentFile: currentDiffFile,
    /** Follow the mounted diff across replacement and tab changes. @param {(file: Extract<import("../diff/diff-view.js").FileLookup, {kind: "file"}> | null) => void} listener */
    onCurrentFile(listener) {
      if (listening.signal.aborted) {
        return () => {};
      }
      currentFileListeners.add(listener);
      listener(currentDiffFile());
      return () => currentFileListeners.delete(listener);
    },
    /**
     * Whether the page can refresh now. The navigation checks this before it requests the
     * displayed pull request and, on Changes or Docs, its displayed comparison.
     */
    canRefresh: () => !listening.signal.aborted && !pageSuspended && shown?.canRefresh === true,
    /**
     * What the page's own Refresh did, which the navigation's one Refresh runs as the page's
     * part (static/refresh-plan.js, through the Pulls tab's list): the record, with the
     * comparison on screen on Changes and Docs, or Fetch before a record. Nothing while the
     * page cannot refresh. Settles when the refresh it asked for has been answered.
     */
    refresh: refreshShown,
    refreshDetail: controller.refreshDetail,
    /** @param {() => void} listener */
    onRefreshDetail(listener) {
      refreshDetailListeners.add(listener);
      return () => refreshDetailListeners.delete(listener);
    },
    dispose,
  });
  return page;
}

/**
 * Whether a batch of DOM mutations could add, remove, or hide/show a `PLACE_BLOCKS` container.
 * Diff hydration mutates inside `.diff-file-body`, which never changes the block list.
 *
 * @param {readonly MutationRecord[]} records
 */
export function mutationsAffectPlaceBlocks(records) {
  for (const record of records) {
    const target = record.target;
    if (target instanceof Element && target.closest?.(".diff-file-body") !== null) {
      continue;
    }
    if (record.type === "attributes") {
      if (
        target instanceof Element &&
        (record.attributeName === "data-subtab-state" || target.matches?.(PLACE_BLOCKS))
      ) {
        return true;
      }
      continue;
    }
    for (const list of [record.addedNodes, record.removedNodes]) {
      for (const node of list) {
        if (
          node instanceof Element &&
          (node.matches?.(PLACE_BLOCKS) || node.querySelector?.(PLACE_BLOCKS) !== null)
        ) {
          return true;
        }
      }
    }
  }
  return false;
}

/**
 * Wire a scroll keeper to the pane, its page, and the history entry. Browser only.
 *
 * @param {HTMLElement} pane
 * @param {HTMLElement} body
 * @param {() => boolean} owns Whether the address still shows this page's tab.
 * @param {{pathOf(block: Element): string | null, sectionOf(path: string): Element | null | undefined}} files
 *   Which changed file a block of Changes is, and the block of a file, as the mounted diff
 *   says, so a place there is its file's whichever diff shows it (`PanePlace`). *sectionOf*
 *   answers null for a file the diff lacks and undefined while no diff can say.
 * @param {() => HTMLElement | null | undefined} [activeRoot]
 *   Returns the active sibling sub-tab root so binary search never scans suspended sibling
 *   sub-tabs whose `top === 0` boxes would break monotonicity.
 */
export function keepPlace(pane, body, owns, files, activeRoot = () => body) {
  /** @type {Element[] | null} */
  let cachedBlocks = null;
  /** @type {number[] | null} */
  let cachedVisibleIndices = null;
  /** @type {HTMLElement | null} */
  let lastRoot = null;
  const invalidate = () => {
    cachedBlocks = null;
    cachedVisibleIndices = null;
  };
  const mutations =
    typeof MutationObserver === "function"
      ? new MutationObserver((records) => {
          if (mutationsAffectPlaceBlocks(records)) {
            invalidate();
          }
        })
      : null;
  mutations?.observe(body, {
    childList: true,
    subtree: true,
    attributes: true,
    attributeFilter: ["hidden", "data-subtab-state"],
  });
  const blocks = () => {
    const currentRoot = activeRoot() ?? body;
    if (currentRoot !== lastRoot) {
      invalidate();
      lastRoot = currentRoot;
    }
    if (mutations === null) {
      return Array.from(currentRoot.querySelectorAll(PLACE_BLOCKS));
    }
    // Drain queued records synchronously so a measurement in the same turn as a DOM
    // replacement never reads the detached block list.
    const pending = mutations.takeRecords();
    if (pending.length > 0 && mutationsAffectPlaceBlocks(pending)) {
      invalidate();
    }
    if (cachedBlocks === null) {
      cachedBlocks = Array.from(currentRoot.querySelectorAll(PLACE_BLOCKS));
      cachedVisibleIndices = null;
    }
    return cachedBlocks;
  };
  /** @param {Element[]} of */
  const visibleIndices = (of) => {
    if (mutations === null) {
      const indices = [];
      for (let i = 0; i < of.length; i += 1) {
        if (!(/** @type {HTMLElement} */ (of[i]).hidden)) {
          indices.push(i);
        }
      }
      return indices;
    }
    if (cachedVisibleIndices === null) {
      cachedVisibleIndices = [];
      for (let i = 0; i < of.length; i += 1) {
        if (!(/** @type {HTMLElement} */ (of[i]).hidden)) {
          cachedVisibleIndices.push(i);
        }
      }
    }
    return cachedVisibleIndices;
  };
  /** @returns {PanePlace} */
  const measure = () => {
    const of = blocks();
    const scrollTop = pane.scrollTop;
    if (of.length === 0) {
      return { block: -1, offset: 0, top: Math.round(scrollTop) };
    }
    const visible = visibleIndices(of);
    if (visible.length === 0) {
      return { block: -1, offset: 0, top: Math.round(scrollTop) };
    }
    const viewTop = pane.getBoundingClientRect().top;
    const at = placeAtBlocks(
      visible.length,
      (visiblePos) => of[visible[visiblePos]].getBoundingClientRect(),
      viewTop,
      scrollTop,
    );
    const blockIndex = at.block < 0 ? -1 : visible[at.block];
    const resolved = blockIndex === at.block ? at : { ...at, block: blockIndex };
    const file = blockIndex < 0 ? null : files.pathOf(of[blockIndex]);
    return file === null ? resolved : { ...resolved, file };
  };
  const keeper = createScrollKeeper({
    read: () => window.history?.state?.[PLACE_KEY],
    write(place) {
      // History can move on before this page is told: the entry is written only while
      // it is still this page's.
      if (owns() && typeof window.history?.replaceState === "function") {
        window.history.replaceState({ ...window.history.state, [PLACE_KEY]: place }, "");
      }
    },
    measure,
    apply(place) {
      const of = blocks();
      if (of.length === 0) {
        return false;
      }
      const section = place.file === undefined ? undefined : files.sectionOf(place.file);
      const fileBlock =
        section === undefined ? undefined : section === null ? -1 : of.indexOf(section);
      const viewTop = pane.getBoundingClientRect().top;
      const scrollTop = pane.scrollTop;
      const top = scrollTopOfBlocks(
        place,
        of.length,
        (index) => of[index].getBoundingClientRect().top - viewTop + scrollTop,
        fileBlock,
      );
      if (top === null) {
        return false;
      }
      pane.scrollTop = top;
      return true;
    },
    anchored: () => window.location.hash !== "",
    toTop() {
      pane.scrollTop = 0;
    },
    schedule: (callback, delayMs) => window.setTimeout(callback, delayMs),
    cancel: (handle) => window.clearTimeout(/** @type {number} */ (handle)),
  });
  const listening = new AbortController();
  const { signal } = listening;
  pane.addEventListener("scroll", keeper.scrolled, { passive: true, signal });
  // Any click: a nav row's is outside the pane, and leaves this entry all the same. A key on a
  // Pulls row reaches this through the page host's `open`, and no key may flush here: holding
  // one in the pane would write a place per repeat, past Safari's limit on `replaceState`.
  document.addEventListener("click", keeper.flush, { capture: true, signal });
  // Whatever a reader moves the pane with: a wheel, a finger, a scrollbar, a key. Only input
  // says so, since the browser's own scroll anchoring also moves a page that changes height.
  // So a scroll with no input the page can see, from assistive technology or the find bar, is
  // undone by the next change in height inside the settle window: telling it from anchoring
  // would end the hold on what the hold exists to override.
  for (const type of ["wheel", "touchstart", "pointerdown"]) {
    pane.addEventListener(type, keeper.readerMoved, { capture: true, passive: true, signal });
  }
  window.addEventListener(
    "keydown",
    (event) => {
      const target = /** @type {HTMLElement | null} */ (event.target);
      if (keyMovesPane(event.key, target)) {
        keeper.readerMoved();
      }
    },
    { capture: true, signal },
  );
  const heights = new ResizeObserver(() => keeper.contentChanged());
  heights.observe(body);
  return {
    keeper,
    measure,
    invalidate,
    dispose() {
      listening.abort();
      heights.disconnect();
      mutations?.disconnect();
      cachedBlocks = null;
      cachedVisibleIndices = null;
      lastRoot = null;
      keeper.dispose();
    },
  };
}
