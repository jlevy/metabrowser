// Pull Request `Commits` (`M`) tab (`/pull/<n>/commits`) and single-commit PR view
// (`/pull/<n>/commits/<sha>`).
//
// Reads offline `GET /api/plugin/github/pull-commits?number=<n>`, triggers bounded
// single-flight `POST /api/plugin/github/pull-commits-refresh` when absent or stale, and
// mounts the `diff` plugin against `GET /api/plugin/github/pull-commit-comparison` on
// single-commit views so mirrors and checkout overlay stores (including fork PRs) render
// full diffs, rendered Markdown diffs, and images.
//
// Loaded on demand inside `builtin_plugins/github/` (zero eager startup bytes; built purely
// with DOM nodes).

import { refreshFailureText } from "./copy.js";
import {
  authorLabel,
  avatarUrl,
  botBadge,
  commitRef,
  h,
  isPlainClick,
  pullAge,
} from "./github-ui.js";
import { nextReadMs, routeStatus, UNANSWERED_READ_MAX_MS } from "./operational-requests.js";

export const PULL_COMMITS_ROUTE = "/api/plugin/github/pull-commits";
export const PULL_COMMITS_REFRESH_ROUTE = "/api/plugin/github/pull-commits-refresh";
export const PULL_COMMIT_COMPARISON_ROUTE = "/api/plugin/github/pull-commit-comparison";

// How often a job that saves the list is read. One that only runs Git ends soon, so the
// first reads come quickly. One that reads GitHub's pages can outlast QUICK_POLLS of them,
// which take over a minute, and is then read every `UNANSWERED_READ_MAX_MS` until it ends.
const POLL_BASE_MS = 350;
const POLL_MAX_MS = 2000;
const QUICK_POLLS = 40;
// How long the view waits for one answer of its routes. Neither waits for GitHub: a read
// answers from what is saved, and an ask once its job is admitted. What either can wait
// for is the store (`SEED_READ_WAIT_S`, provider_seed.py, and `BUSY_TIMEOUT_MS`,
// cache/local_sqlite.py) and the Git that lists a pull request held locally
// (`LOCAL_COMMITS_TIMEOUT_S`, pull_commits.py), which an ask that starts no job can run
// twice. `tests/test_github_pull_commits.py` counts Git's runs on each route and holds
// this above all of them together.
//
// Measured 2026-12-26 (Linux, 4 CPUs, a load of 7): with no list saved, 600 answers of each
// route on the real server took 59 ms at most. Git took 3 s to list 180 commits of this
// repository, so the first read of a long pull request takes seconds with nothing lost.
const COMMITS_RESPONSE_TIMEOUT_MS = 60_000;
const FULL_SHA_RE = /^[0-9a-f]{40}(?:[0-9a-f]{24})?$/i;
const SHA1_EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904";
const SHA256_EMPTY_TREE = "6ef19b41225c5369f1c104d45d8d85efa9b057b53b14b4b9b939dd74decc5321";
const ALLOWED_CHECK_STATES = new Set(["pass", "fail", "pending", "neutral"]);
const MAX_DAY_FORMATTERS = 16;

/** @type {Map<string, {keyFmt: Intl.DateTimeFormat, labelFmt: Intl.DateTimeFormat}>} */
const DAY_FORMATTERS = new Map();

/** @type {Map<string, Element>} */
const PULSE_SVG_CACHE = new Map();

const PULL_COMMITS_CACHE_MAX = 16;
export const PULL_COMMITS_CACHE_FRESH_MS = 60_000;

/**
 * @typedef {{
 *   envelope: PullCommitsEnvelope,
 *   etag: string,
 *   fetchedAt: number,
 * }} CachedPullCommits
 *
 * @typedef {{
 *   promise: Promise<PullCommitsEnvelope | null>,
 *   controller: AbortController,
 *   askers: number,
 *   generation: number,
 * }} InflightCommitsEntry
 *
 * @typedef {{
 *   cache: Map<string, CachedPullCommits>,
 *   inflight: Map<string, InflightCommitsEntry>,
 *   generation: number,
 *   boundSavedData: WeakSet<object>,
 * }} CommitsCacheBucket
 */

/** @type {Map<string, CachedPullCommits>} */
export const pullCommitsCache = new Map();
/** @type {CommitsCacheBucket} */
const defaultCommitsBucket = {
  cache: pullCommitsCache,
  inflight: new Map(),
  generation: 0,
  boundSavedData: new WeakSet(),
};
/** @type {WeakMap<object, CommitsCacheBucket>} */
const commitsBucketBySdk = new WeakMap();

/**
 * Resolve the bounded commits cache bucket for *mb* (scoped per SDK instance so independent
 * browserless tests never share cached envelopes or in-flight prefetches, while the browser
 * singleton `window.metabrowser` shares one bucket across T3 warmups and view mounts).
 *
 * @param {object | null | undefined} [mb]
 * @returns {CommitsCacheBucket}
 */
function commitsBucketFor(mb) {
  if (!mb || typeof mb !== "object") {
    return defaultCommitsBucket;
  }
  if (typeof window !== "undefined" && mb === window.metabrowser) {
    return defaultCommitsBucket;
  }
  let bucket = commitsBucketBySdk.get(mb);
  if (bucket === undefined) {
    bucket = {
      cache: new Map(),
      inflight: new Map(),
      generation: 0,
      boundSavedData: new WeakSet(),
    };
    commitsBucketBySdk.set(mb, bucket);
  }
  return bucket;
}

/** @param {CommitsCacheBucket} bucket */
function clearCommitsBucket(bucket) {
  bucket.generation += 1;
  bucket.cache.clear();
  for (const entry of bucket.inflight.values()) {
    entry.controller.abort();
  }
  bucket.inflight.clear();
}

/**
 * Bind `savedGitHubData` persistently (`WeakSet`-deduped) so resets clear *bucket* even when
 * only `prefetchPullCommits` ran or after a mounted commits view has disposed.
 *
 * @param {CommitsCacheBucket} bucket
 * @param {Pick<MetabrowserSavedGitHubData, "subscribe"> | null | undefined} savedData
 */
function bindSavedDataForCommits(bucket, savedData) {
  if (
    !savedData ||
    typeof savedData.subscribe !== "function" ||
    bucket.boundSavedData.has(savedData)
  ) {
    return;
  }
  bucket.boundSavedData.add(savedData);
  savedData.subscribe(() => {
    clearCommitsBucket(bucket);
  });
}

/** @param {CachedPullCommits | null} entry */
function isFreshPullCommits(entry) {
  return (
    entry !== null &&
    entry.envelope.state === "current" &&
    !entry.envelope.refreshing &&
    Date.now() - entry.fetchedAt < PULL_COMMITS_CACHE_FRESH_MS
  );
}

/** @param {number} number @param {string | null | undefined} [headSha] */
function pullCommitsCacheKey(number, headSha = "") {
  const sha = typeof headSha === "string" ? headSha.trim().toLowerCase() : "";
  return `${number}:${sha}`;
}

/** @param {Map<string, CachedPullCommits>} cache @param {string} key @param {CachedPullCommits} value */
function rememberPullCommits(cache, key, value) {
  if (cache.has(key)) {
    cache.delete(key);
  }
  cache.set(key, value);
  while (cache.size > PULL_COMMITS_CACHE_MAX) {
    const oldest = cache.keys().next().value;
    if (oldest === undefined) {
      break;
    }
    cache.delete(oldest);
  }
}

/**
 * Look up a cached commits envelope for PR *number* (matching *headSha* when given).
 *
 * @param {Map<string, CachedPullCommits>} cache
 * @param {number} number
 * @param {string | null | undefined} [headSha]
 * @returns {CachedPullCommits | null}
 */
function lookupPullCommits(cache, number, headSha = "") {
  const sha = typeof headSha === "string" ? headSha.trim().toLowerCase() : "";
  const exactKey = pullCommitsCacheKey(number, sha);
  const exact = cache.get(exactKey);
  if (exact !== undefined) {
    cache.delete(exactKey);
    cache.set(exactKey, exact);
    return exact;
  }
  if (sha === "") {
    const prefix = `${number}:`;
    for (const [k, v] of cache) {
      if (k.startsWith(prefix)) {
        cache.delete(k);
        cache.set(k, v);
        return v;
      }
    }
    return null;
  }
  const fallbackKey = `${number}:`;
  const fallback = cache.get(fallbackKey);
  if (
    fallback !== undefined &&
    (!fallback.envelope.head || fallback.envelope.head.toLowerCase() === sha)
  ) {
    cache.delete(fallbackKey);
    cache.set(fallbackKey, fallback);
    return fallback;
  }
  return null;
}

/** Evict every cached commits entry and in-flight prefetch for PR *number* (used on explicit `reload()`). @param {CommitsCacheBucket} bucket @param {number} number */
function evictPullCommitsFor(bucket, number) {
  const prefix = `${number}:`;
  for (const key of [...bucket.cache.keys()]) {
    if (key.startsWith(prefix)) {
      bucket.cache.delete(key);
    }
  }
  for (const [key, entry] of [...bucket.inflight.entries()]) {
    if (key.startsWith(prefix)) {
      entry.controller.abort();
      bucket.inflight.delete(key);
    }
  }
}

/** Clear the commits cache for *mb* (or the default singleton cache when omitted). @param {object | null | undefined} [mb] */
export function clearPullCommitsCache(mb = undefined) {
  clearCommitsBucket(defaultCommitsBucket);
  if (mb && typeof mb === "object") {
    const bucket = commitsBucketBySdk.get(mb);
    if (bucket !== undefined && bucket !== defaultCommitsBucket) {
      clearCommitsBucket(bucket);
    }
  }
}

/**
 * Single-flight T3 warmer for `GET /api/plugin/github/pull-commits?number=<n>` so clicking
 * a PR's `Commits` tab renders immediately from `pullCommitsCache` with 0 fetches.
 *
 * @param {number} number
 * @param {string | null | undefined} [headSha]
 * @param {AbortSignal} [signal]
 * @param {Partial<MetabrowserPublicSdk> | null | undefined} [mb]
 * @returns {Promise<PullCommitsEnvelope | null>}
 */
export function prefetchPullCommits(number, headSha = "", signal = undefined, mb = undefined) {
  if (!Number.isSafeInteger(number) || number <= 0 || signal?.aborted) {
    return Promise.resolve(null);
  }
  const bucket = commitsBucketFor(mb);
  bindSavedDataForCommits(bucket, mb?.savedGitHubData ?? null);
  const { cache, inflight } = bucket;
  const existing = lookupPullCommits(cache, number, headSha);
  if (isFreshPullCommits(existing)) {
    return Promise.resolve(/** @type {CachedPullCommits} */ (existing).envelope);
  }
  const key = pullCommitsCacheKey(number, headSha);
  const gen = bucket.generation;
  const active = inflight.get(key);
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
  const entry = {
    promise: /** @type {Promise<PullCommitsEnvelope | null>} */ (Promise.resolve(null)),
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
      const response = await fetch(
        `${PULL_COMMITS_ROUTE}?number=${encodeURIComponent(String(number))}`,
        { method: "GET", cache: "no-store", signal: controller.signal },
      );
      if (!response.ok || controller.signal.aborted || gen !== bucket.generation) {
        return null;
      }
      const body = /** @type {PullCommitsEnvelope | null} */ (
        await response.json().catch(() => null)
      );
      if (!body || typeof body !== "object" || gen !== bucket.generation) {
        return null;
      }
      const etag = response.headers.get("etag") ?? "";
      const storeKey = pullCommitsCacheKey(number, headSha || body.head || "");
      rememberPullCommits(cache, storeKey, { envelope: body, etag, fetchedAt: Date.now() });
      return body;
    } catch {
      return null;
    } finally {
      signal?.removeEventListener("abort", detach);
      if (inflight.get(key) === entry) {
        inflight.delete(key);
      }
    }
  })();

  inflight.set(key, entry);
  return entry.promise;
}

/**
 * @typedef {{key: string, value: string}} CommitTrailerWire
 * @typedef {{
 *   sha: string,
 *   short_sha: string,
 *   subject: string,
 *   body: string,
 *   body_truncated: boolean,
 *   trailers: CommitTrailerWire[],
 *   author_name: string,
 *   author_login: string | null,
 *   author_avatar_url: string | null,
 *   author_is_bot: boolean,
 *   committer_name: string,
 *   committer_login: string | null,
 *   authored_at: string | null,
 *   committed_at: string | null,
 *   parents: string[],
 *   additions: number | null,
 *   deletions: number | null,
 *   changed_files: number | null,
 *   verified: boolean | null,
 *   href: string,
 *   html_url: string | null,
 * }} PullCommitWire
 *
 * @typedef {{
 *   total: number,
 *   passed: number,
 *   failed: number,
 *   pending: number,
 *   state: "pass" | "fail" | "pending" | "neutral",
 * }} HeadChecksWire
 *
 * @typedef {{
 *   source: string,
 *   number: number,
 *   state: "absent" | "pending" | "current" | "stale",
 *   reason: string | null,
 *   commit_source: "local" | "github" | null,
 *   head: string | null,
 *   base: string | null,
 *   base_ref: string | null,
 *   fetched_at: string | null,
 *   reader: string | null,
 *   complete: boolean,
 *   capped: boolean,
 *   truncated: boolean,
 *   total: number,
 *   refreshing: boolean,
 *   last_refresh: {outcome: string, message?: string | null, at?: string | null} | null,
 *   comparison_available: boolean,
 *   head_checks: HeadChecksWire | null,
 *   commits: PullCommitWire[],
 * }} PullCommitsEnvelope
 *
 * @typedef {{
 *   dayKey: string,
 *   dayLabel: string,
 *   newestAt: string | null,
 *   commits: PullCommitWire[],
 * }} CommitDayGroup
 *
 * @typedef {{
 *   mode: "list" | "detail",
 *   state: PullCommitsEnvelope["state"],
 *   total: number,
 *   days: CommitDayGroup[],
 *   selected: PullCommitWire | null,
 *   selectedIndex: number,
 *   prevSha: string | null,
 *   nextSha: string | null,
 *   missingSelectedSha: string | null,
 *   noticeText: string | null,
 *   cappedNote: string | null,
 *   canRetry: boolean,
 *   comparisonAvailable: boolean,
 * }} PullCommitsViewDescription
 */

/**
 * Parse a trusted SDK SVG glyph string once per markup and return an inert clone.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {string} name
 * @returns {Node | null}
 */
function pulseSvg(mb, name) {
  const markup = typeof mb.pulseGlyph === "function" ? mb.pulseGlyph(name) : "";
  if (typeof markup !== "string" || !markup) {
    return null;
  }
  let template = PULSE_SVG_CACHE.get(markup);
  if (template === undefined) {
    const svg = new DOMParser().parseFromString(markup, "text/html").body.querySelector("svg");
    if (!svg) {
      return null;
    }
    template = svg;
    PULSE_SVG_CACHE.set(markup, template);
  }
  return document.importNode(template, true);
}

/**
 * Return cached `(YYYY-MM-DD, "Dec 24, 2026")` formatters for `(locale, timeZone)`.
 *
 * @param {string} locale
 * @param {string | undefined} timeZone
 * @returns {{keyFmt: Intl.DateTimeFormat, labelFmt: Intl.DateTimeFormat}}
 */
function dayFormatters(locale, timeZone) {
  const cacheKey = `${locale}\0${timeZone ?? ""}`;
  let pair = DAY_FORMATTERS.get(cacheKey);
  if (pair === undefined) {
    if (DAY_FORMATTERS.size >= MAX_DAY_FORMATTERS) {
      const oldest = DAY_FORMATTERS.keys().next().value;
      if (oldest !== undefined) {
        DAY_FORMATTERS.delete(oldest);
      }
    }
    pair = {
      keyFmt: new Intl.DateTimeFormat("en-CA", {
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
        ...(timeZone ? { timeZone } : {}),
      }),
      labelFmt: new Intl.DateTimeFormat(locale, {
        month: "short",
        day: "numeric",
        year: "numeric",
        ...(timeZone ? { timeZone } : {}),
      }),
    };
    DAY_FORMATTERS.set(cacheKey, pair);
  }
  return pair;
}

/**
 * Build a validated in-app `/pull/<n>/commits/<sha>` link, or `#` if invalid.
 *
 * @param {number} number
 * @param {string} sha
 * @returns {string}
 */
function safeCommitHref(number, sha) {
  if (typeof sha !== "string" || !FULL_SHA_RE.test(sha)) {
    return `/pull/${encodeURIComponent(String(number))}/commits`;
  }
  return `/pull/${encodeURIComponent(String(number))}/commits/${encodeURIComponent(sha.toLowerCase())}`;
}

/**
 * Rewrite a PR comparison's `rendered_route` or `image_route` template to scope `left`
 * and `right` to one admitted commit (using the empty tree OID for a root commit).
 *
 * @param {string | undefined} templateRoute
 * @param {string} left
 * @param {string} right
 * @returns {string | null}
 */
export function commitScopedRoute(templateRoute, left, right) {
  if (
    typeof templateRoute !== "string" ||
    !templateRoute ||
    !FULL_SHA_RE.test(left) ||
    !FULL_SHA_RE.test(right)
  ) {
    return null;
  }
  try {
    const parsed = new URL(templateRoute, "http://metabrowser.local");
    parsed.searchParams.set("left", left.toLowerCase());
    parsed.searchParams.set("right", right.toLowerCase());
    return `${parsed.pathname}${parsed.search}`;
  } catch {
    return null;
  }
}

/**
 * Resolve the left comparison OID for a single commit: its first parent, or the matching
 * repository empty-tree OID for a root commit.
 *
 * @param {PullCommitWire} commit
 * @returns {string}
 */
function commitLeftOid(commit) {
  const firstParent = Array.isArray(commit.parents) ? commit.parents[0] : undefined;
  if (typeof firstParent === "string" && FULL_SHA_RE.test(firstParent)) {
    return firstParent.toLowerCase();
  }
  return commit.sha.length === 64 ? SHA256_EMPTY_TREE : SHA1_EMPTY_TREE;
}

/**
 * Format an ISO timestamp into a deterministic day key (`YYYY-MM-DD`) and readable heading
 * (`Dec 24, 2026`).
 *
 * @param {string | null} iso
 * @param {{locale?: string, timeZone?: string}} [options]
 * @returns {{key: string, label: string}}
 */
function commitDayBucket(iso, options = {}) {
  const ms = typeof iso === "string" ? Date.parse(iso) : Number.NaN;
  if (!Number.isFinite(ms)) {
    return { key: "unknown", label: "Unknown date" };
  }
  const date = new Date(ms);
  const { keyFmt, labelFmt } = dayFormatters(options.locale ?? "en-US", options.timeZone);
  const parts = keyFmt.formatToParts(date);
  const y = parts.find((p) => p.type === "year")?.value ?? "0000";
  const m = parts.find((p) => p.type === "month")?.value ?? "01";
  const d = parts.find((p) => p.type === "day")?.value ?? "01";
  const label = labelFmt.format(date);
  return { key: `${y}-${m}-${d}`, label };
}

/**
 * Group ordered pull-request commits by calendar day, preserving commit order within each
 * day group and across consecutive runs. Pure.
 *
 * @param {ReadonlyArray<PullCommitWire>} commits
 * @param {{locale?: string, timeZone?: string}} [options]
 * @returns {CommitDayGroup[]}
 */
export function groupCommitsByDay(commits, options = {}) {
  /** @type {CommitDayGroup[]} */
  const groups = [];
  for (const commit of commits) {
    const stamp = commit.committed_at || commit.authored_at || null;
    const { key, label } = commitDayBucket(stamp, options);
    const tail = groups[groups.length - 1];
    if (tail && tail.dayKey === key) {
      tail.commits.push(commit);
      if (stamp && (!tail.newestAt || Date.parse(stamp) > Date.parse(tail.newestAt))) {
        tail.newestAt = stamp;
      }
    } else {
      groups.push({ dayKey: key, dayLabel: label, newestAt: stamp, commits: [commit] });
    }
  }
  return groups;
}

/**
 * Resolve *wantedSha* (full 40/64-char hash or 7+ char prefix) within *commits*. Pure.
 *
 * @param {ReadonlyArray<PullCommitWire>} commits
 * @param {string | null | undefined} wantedSha
 * @returns {{commit: PullCommitWire, index: number} | null}
 */
export function findCommitInList(commits, wantedSha) {
  const query = typeof wantedSha === "string" ? wantedSha.trim().toLowerCase() : "";
  if (!query) {
    return null;
  }
  const exactIdx = commits.findIndex((c) => c.sha.toLowerCase() === query);
  if (exactIdx >= 0) {
    return { commit: commits[exactIdx], index: exactIdx };
  }
  if (query.length >= 7) {
    const matches = commits
      .map((commit, index) => ({ commit, index }))
      .filter((entry) => entry.commit.sha.toLowerCase().startsWith(query));
    if (matches.length === 1) {
      return matches[0];
    }
  }
  return null;
}

const COMMITS_FAILURES = Object.freeze({
  rate_limited:
    "GitHub’s rate limit temporarily paused fetching commits. Try again after the limit resets.",
  not_logged_in:
    "Sign in with the GitHub CLI (gh auth login) to fetch commits for this pull request.",
  gh_missing: "Install and sign in to the GitHub CLI (gh) to fetch commits for this pull request.",
  gh_too_old: "Update the GitHub CLI (gh) to fetch commits for this pull request.",
  not_found_or_private:
    "Could not read commits for this pull request; check repository access in gh.",
  github_unavailable: "GitHub is temporarily unavailable. Try again shortly.",
  account_changed: "The active GitHub CLI account changed while reading commits. Retry to refresh.",
  cache_unwritable: "Could not save commits locally.",
  newer_cache: "Could not save commits locally.",
  unknown_cache: "Could not save commits locally.",
});
const COMMITS_REFRESH_FAILED = "Could not read the commits for this pull request.";

/**
 * Map a failed `last_refresh.outcome` to concise, actionable reader guidance.
 *
 * @param {string} outcome
 * @returns {string}
 */
function failureNoticeForOutcome(outcome) {
  return refreshFailureText(outcome, COMMITS_FAILURES, COMMITS_REFRESH_FAILED);
}

/**
 * Pure projection of the PR Commits tab state, day groups, single-commit selection, and
 * `Prev`/`Next` navigation links.
 *
 * @param {PullCommitsEnvelope | null} envelope
 * @param {string | null | undefined} selectedSha
 * @param {{locale?: string, timeZone?: string}} [options]
 * @returns {PullCommitsViewDescription}
 */
export function describePullCommitsView(envelope, selectedSha, options = {}) {
  const query = typeof selectedSha === "string" ? selectedSha.trim().toLowerCase() : "";
  if (envelope === null) {
    return {
      mode: query ? "detail" : "list",
      state: "pending",
      total: 0,
      days: [],
      selected: null,
      selectedIndex: -1,
      prevSha: null,
      nextSha: null,
      missingSelectedSha: null,
      noticeText: null,
      cappedNote: null,
      canRetry: false,
      comparisonAvailable: false,
    };
  }
  const commits = Array.isArray(envelope.commits) ? envelope.commits : [];
  const mode = query ? "detail" : "list";
  // Skip day-bucket formatting in single-commit detail mode where `days` is unused.
  const days = mode === "list" ? groupCommitsByDay(commits, options) : [];
  const found = query ? findCommitInList(commits, query) : null;
  const selected = found?.commit ?? null;
  const selectedIndex = found?.index ?? -1;
  const prevSha = selectedIndex > 0 ? commits[selectedIndex - 1].sha : null;
  const nextSha =
    selectedIndex >= 0 && selectedIndex + 1 < commits.length
      ? commits[selectedIndex + 1].sha
      : null;

  /** @type {string | null} */
  let noticeText = null;
  let canRetry = false;
  if (envelope.reason === "not_github") {
    noticeText = "Commits for a pull request are only available for GitHub repositories.";
  } else if (
    envelope.last_refresh &&
    envelope.last_refresh.outcome !== "succeeded" &&
    envelope.commits.length === 0
  ) {
    noticeText = failureNoticeForOutcome(envelope.last_refresh.outcome);
    canRetry = !envelope.refreshing;
  } else if (envelope.state === "absent" && !envelope.refreshing) {
    noticeText = "Commits for this pull request have not been fetched yet.";
    canRetry = true;
  } else if (envelope.state === "current" && commits.length === 0) {
    noticeText = "No commits found in this pull request.";
  }

  /** @type {string | null} */
  let cappedNote = null;
  if (envelope.capped) {
    cappedNote =
      envelope.commit_source === "local"
        ? "Showing the newest 250 commits."
        : "Showing the first 250 commits.";
  } else if (envelope.truncated) {
    cappedNote = "Some commits could not be listed.";
  }

  const missingSelectedSha =
    query && !found && (envelope.state === "current" || envelope.state === "stale") ? query : null;

  return {
    mode,
    state: envelope.state,
    total: commits.length,
    days,
    selected,
    selectedIndex,
    prevSha,
    nextSha,
    missingSelectedSha,
    noticeText,
    cappedNote,
    canRetry,
    comparisonAvailable: envelope.comparison_available === true,
  };
}

/**
 * Render an inline check-status pill for the head commit (`✓ 3/10`, `✕ 1/10`, `● 2/10`).
 *
 * @param {HeadChecksWire} checks
 * @param {MetabrowserPublicSdk} mb
 * @returns {HTMLElement | null}
 */
function renderHeadChecksPill(checks, mb) {
  if (!checks || checks.total <= 0) {
    return null;
  }
  const state = ALLOWED_CHECK_STATES.has(checks.state) ? checks.state : "neutral";
  const iconName =
    state === "pass"
      ? "circleCheck"
      : state === "fail"
        ? "circleX"
        : state === "pending"
          ? "clock"
          : null;
  const icon = iconName ? pulseSvg(mb, iconName) : null;
  const ratio = `${mb.formatInteger(checks.passed)}/${mb.formatInteger(checks.total)}`;
  const tip = `${mb.formatInteger(checks.passed)} passed, ${mb.formatInteger(checks.failed)} failed, ${mb.formatInteger(checks.pending)} pending`;
  return h(
    "span",
    {
      class: `github-commit-checks-pill github-commit-checks-${state}`,
      "data-tip-text": tip,
      "aria-label": `Checks: ${tip}`,
    },
    [
      icon
        ? h("span", { class: "github-commit-checks-icon", "aria-hidden": "true" }, [icon])
        : null,
      h("span", { class: "github-commit-checks-count" }, [ratio]),
    ],
  );
}

/**
 * Render commit body + muted `.git-commit-trailers` block.
 *
 * @param {PullCommitWire} commit
 * @returns {HTMLElement | null}
 */
function renderCommitDetailsBlock(commit) {
  const hasBody = typeof commit.body === "string" && commit.body.length > 0;
  const trailers = Array.isArray(commit.trailers) ? commit.trailers : [];
  if (!hasBody && trailers.length === 0) {
    return null;
  }
  /** @type {Array<Node | string | null>} */
  const children = [];
  if (hasBody) {
    children.push(h("pre", { class: "github-commit-body-pre" }, [commit.body]));
    if (commit.body_truncated) {
      children.push(h("p", { class: "github-pull-quiet" }, ["Message truncated."]));
    }
  }
  if (trailers.length > 0) {
    const dl = h("dl", { class: "git-commit-trailers github-commit-trailers" });
    for (const item of trailers) {
      dl.append(
        h("div", { class: "git-commit-trailer-row" }, [
          h("dt", { class: "git-commit-trailer-key" }, [`${item.key}:`]),
          h("dd", { class: "git-commit-trailer-value" }, [item.value]),
        ]),
      );
    }
    children.push(dl);
  }
  return h("div", { class: "github-commit-details" }, children);
}

/**
 * Render per-commit `+add −del` and file count summary when local stats exist.
 *
 * @param {PullCommitWire} commit
 * @param {MetabrowserPublicSdk} mb
 * @returns {HTMLElement | null}
 */
function renderCommitStats(commit, mb) {
  if (commit.additions === null && commit.deletions === null && commit.changed_files === null) {
    return null;
  }
  /** @type {Array<Node | string | null>} */
  const parts = [];
  if (typeof commit.changed_files === "number") {
    parts.push(
      h("span", { class: "github-commit-stat-files" }, [mb.formatFileCount(commit.changed_files)]),
    );
  }
  /** @type {Array<Node | string | null>} */
  const lineParts = [];
  if (typeof commit.additions === "number") {
    lineParts.push(
      h("span", { class: "diff-stat-add" }, [`+${mb.formatInteger(commit.additions)}`]),
    );
  }
  if (typeof commit.deletions === "number") {
    lineParts.push(
      h("span", { class: "diff-stat-del" }, [`−${mb.formatInteger(commit.deletions)}`]),
    );
  }
  if (lineParts.length > 0) {
    // Wrap +/- spans inside `.change-line-stats` so shell status-success/error ink applies.
    parts.push(h("span", { class: "change-line-stats" }, lineParts));
  }
  return h("span", { class: "github-commit-stats" }, parts);
}

/**
 * Compute a stable signature for one commit list row so unchanged rows keep their DOM
 * nodes (and avatar `<img>` elements) intact across refresh polls.
 *
 * @param {PullCommitWire} commit
 * @param {HeadChecksWire | null} checks
 * @returns {string}
 */
function commitRowSignature(commit, checks) {
  return JSON.stringify([
    commit.sha,
    commit.subject,
    commit.body,
    commit.body_truncated,
    commit.trailers,
    commit.author_login,
    commit.author_name,
    commit.author_avatar_url,
    commit.author_is_bot,
    commit.committed_at,
    commit.authored_at,
    commit.additions,
    commit.deletions,
    commit.changed_files,
    checks,
  ]);
}

/**
 * Mount the Pull Request `Commits` tab and single-commit view inside *host*.
 *
 * @param {HTMLElement} host
 * @param {{
 *   number: number,
 *   mb: MetabrowserPublicSdk,
 *   signal?: AbortSignal,
 *   initialCommitSha?: string,
 *   onOpenCommit?: (sha: string) => void,
 *   onBackToList?: () => void,
 *   onOpenAllChanges?: () => void,
 *   getPullRoutes?: () => {image_route?: string, rendered_route?: string} | null,
 *   changesDrawing?: Record<string, unknown>,
 *   headSha?: string,
 *   locale?: string,
 *   timeZone?: string,
 * }} options
 * @returns {{
 *   showCommit: (sha: string) => void,
 *   reload: () => Promise<void>,
 *   refresh: (retry?: boolean) => Promise<void>,
 *   settled: () => Promise<void>,
 *   state: () => PullCommitsViewDescription,
 *   suspend: () => void,
 *   resume: () => void,
 *   dispose: () => void,
 * }}
 */
export function mountPullCommitsView(host, options) {
  const { number, mb } = options;
  const bucket = commitsBucketFor(mb);
  const { cache } = bucket;
  bindSavedDataForCommits(bucket, mb?.savedGitHubData ?? null);
  const abort = new AbortController();
  options.signal?.addEventListener("abort", () => dispose(), { once: true });

  const seededCommits = lookupPullCommits(cache, number, options.headSha ?? "");
  /** @type {PullCommitsEnvelope | null} */
  let envelope = seededCommits?.envelope ?? null;
  let etag = seededCommits?.etag ?? "";
  let selectedSha = (options.initialCommitSha ?? "").trim().toLowerCase();
  let refreshAsked = false;
  // What the last request failed at, and what the reader's Retry does about it.
  /** @type {{notice: string, again: () => void} | null} */
  let failed = null;
  let disposed = false;
  let suspended = false;
  /** @type {AbortController | null} */
  let sessionAbort = null;
  // The view's one request on its way, which ends when another is sent.
  /** @type {{asks: boolean, end: AbortController} | null} */
  let sent = null;
  // The reads in a row that brought no answer.
  let unanswered = 0;
  /** @type {number | null} */
  let pollTimer = null;
  let polls = 0;
  /** @type {{dispose?: () => void, suspend?: () => void, resume?: () => void} | null} */
  let diffHandle = null;
  /** @type {AbortController | null} */
  let diffAbort = null;
  let diffPendingRetry = false;
  let diffCommitSha = "";
  /** @type {HTMLElement | null} */
  let diffMountSlot = null;
  /** @type {HTMLElement | null} */
  let detailHeaderSlot = null;
  let diffClaim = 0;
  /** @type {Set<string>} */
  const expandedShas = new Set();
  /** @type {Map<string, {sig: string, el: HTMLElement}>} */
  const listRowCache = new Map();
  let lastListSig = "";

  /** @type {() => void} */
  let resolveSettled = () => {};
  const firstLoad = new Promise((resolve) => {
    resolveSettled = /** @type {() => void} */ (resolve);
  });

  function attachSessionListeners() {
    sessionAbort?.abort();
    sessionAbort = new AbortController();
    const signal = sessionAbort.signal;
    if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
      document.addEventListener(
        "keydown",
        (event) => {
          if (suspended || disposed) {
            return;
          }
          if (event.altKey || event.ctrlKey || event.metaKey) {
            return;
          }
          if (selectedSha === "" || event.key !== "Escape" || event.defaultPrevented) {
            return;
          }
          const target = /** @type {HTMLElement | null} */ (event.target);
          if (
            target &&
            (target.tagName === "INPUT" ||
              target.tagName === "TEXTAREA" ||
              target.tagName === "SELECT" ||
              target.isContentEditable)
          ) {
            return;
          }
          if (
            typeof document.querySelector === "function" &&
            document.querySelector("dialog[open], [role='dialog'][aria-modal='true']")
          ) {
            return;
          }
          event.preventDefault();
          openList();
        },
        { signal },
      );
      document.addEventListener(
        "visibilitychange",
        () => {
          if (suspended || disposed) {
            return;
          }
          clearPoll();
          if (!document.hidden && sent === null && awaitsRead()) {
            void fetchCommits();
          }
        },
        { signal },
      );
    }
  }

  attachSessionListeners();

  function clearPoll() {
    if (pollTimer !== null) {
      window.clearTimeout(pollTimer);
      pollTimer = null;
    }
  }

  function disposeCommitDiff() {
    diffClaim += 1;
    diffAbort?.abort();
    diffAbort = null;
    diffPendingRetry = false;
    diffHandle?.dispose?.();
    diffHandle = null;
    diffCommitSha = "";
    diffMountSlot = null;
    detailHeaderSlot = null;
  }

  /** @param {string} sha */
  function openCommit(sha) {
    selectedSha = sha.trim().toLowerCase();
    if (options.onOpenCommit) {
      options.onOpenCommit(selectedSha);
    }
    paint();
  }

  function openList() {
    selectedSha = "";
    if (options.onBackToList) {
      options.onBackToList();
    }
    paint();
  }

  /**
   * Mount the `diff` plugin for one admitted commit in PR `#n`.
   *
   * @param {HTMLElement} slot
   * @param {PullCommitWire} commit
   */
  async function mountCommitDiff(slot, commit) {
    const claim = ++diffClaim;
    diffAbort?.abort();
    const renderAbort = new AbortController();
    diffAbort = renderAbort;
    diffPendingRetry = false;
    const onOwnerAbort = () => renderAbort.abort();
    abort.signal.addEventListener("abort", onOwnerAbort, { once: true });
    diffCommitSha = commit.sha;
    diffMountSlot = slot;
    slot.replaceChildren(
      h("div", { class: "github-commits-diff-pending", role: "status" }, [
        mb.createLoadingProgress("missing", "Reading commit diff"),
      ]),
    );
    try {
      await mb.ensureKindAssets("diff");
      if (disposed || suspended || renderAbort.signal.aborted || diffClaim !== claim) {
        return;
      }
      const view = mb.getRegisteredView("diff", "diff");
      if (!view) {
        slot.replaceChildren(
          h("p", { class: "github-pull-quiet", role: "status" }, [
            "Changes for this commit could not be shown.",
          ]),
        );
        return;
      }
      const pullRoutes = options.getPullRoutes?.() ?? null;
      const commitRight = commit.sha.toLowerCase();
      const commitLeft = commitLeftOid(commit);
      const comparisonRoute =
        `${PULL_COMMIT_COMPARISON_ROUTE}?number=${encodeURIComponent(String(number))}` +
        `&revision=${encodeURIComponent(commitRight)}`;
      const scopedImageRoute = commitScopedRoute(pullRoutes?.image_route, commitLeft, commitRight);
      const scopedRenderedRoute = commitScopedRoute(
        pullRoutes?.rendered_route,
        commitLeft,
        commitRight,
      );
      const diffHost = h("div", { class: "github-commit-diff-host metabrowser-diff-host" });
      slot.replaceChildren(diffHost);
      const handle =
        /** @type {{dispose?: () => void, suspend?: () => void, resume?: () => void} | null} */ (
          await view.render(diffHost, {
            comparisonSignal: renderAbort.signal,
            comparison: {
              left: commit.parents[0] ?? "",
              right: commitRight,
              base_policy: "direct",
              route: comparisonRoute,
              ...(scopedImageRoute ? { image_route: scopedImageRoute } : {}),
              ...(scopedRenderedRoute ? { rendered_route: scopedRenderedRoute } : {}),
            },
            ...(options.changesDrawing ?? {}),
          })
        );
      if (disposed || renderAbort.signal.aborted || diffClaim !== claim) {
        handle?.dispose?.();
        return;
      }
      diffHandle = handle;
      if (suspended) {
        diffHandle?.suspend?.();
      }
    } catch {
      if (!disposed && !suspended && !renderAbort.signal.aborted && diffClaim === claim) {
        slot.replaceChildren(
          h("p", { class: "github-pull-quiet", role: "status" }, [
            "Could not load the diff for this commit.",
          ]),
        );
      }
    } finally {
      abort.signal.removeEventListener("abort", onOwnerAbort);
      if (diffAbort === renderAbort) {
        diffAbort = null;
      }
    }
  }

  /**
   * Build one commit list `<li>` row, preserving expanded state from `expandedShas`.
   *
   * @param {PullCommitWire} commit
   * @param {HeadChecksWire | null} checksForCommit
   * @returns {HTMLElement}
   */
  function buildCommitRowElement(commit, checksForCommit) {
    const shaKey = commit.sha.toLowerCase();
    const href = safeCommitHref(number, commit.sha);
    const titleLink = h(
      "a",
      {
        href,
        class: "github-commit-row-title",
      },
      mb.titleNodes(commit.subject || "(no subject)"),
    );
    titleLink.addEventListener("click", (event) => {
      if (isPlainClick(event)) {
        event.preventDefault();
        openCommit(commit.sha);
      }
    });

    const detailsBlock = renderCommitDetailsBlock(commit);
    /** @type {HTMLElement | null} */
    let toggleBtn = null;
    if (detailsBlock !== null) {
      const initiallyExpanded = expandedShas.has(shaKey);
      detailsBlock.hidden = !initiallyExpanded;
      toggleBtn = h(
        "button",
        {
          type: "button",
          class: "action-btn disclosure-toggle github-commit-body-toggle",
          "aria-expanded": String(initiallyExpanded),
          "aria-label": "Toggle commit message",
          "data-tip-text": "Show commit message",
        },
        ["…"],
      );
      toggleBtn.addEventListener("click", () => {
        const expanded = detailsBlock.hidden;
        detailsBlock.hidden = !expanded;
        if (expanded) {
          expandedShas.add(shaKey);
        } else {
          expandedShas.delete(shaKey);
        }
        toggleBtn?.setAttribute("aria-expanded", String(expanded));
      });
    }

    const displayActor = commit.author_login || commit.author_name || "unknown";
    const actorNode = authorLabel(
      mb,
      displayActor,
      avatarUrl(commit.author_avatar_url),
      "github-commit-row-author",
    );
    const bot = botBadge(commit.author_is_bot);
    const when = pullAge(mb, commit.committed_at ?? commit.authored_at ?? "");
    const statsNode = renderCommitStats(commit, mb);
    const checksPill = checksForCommit !== null ? renderHeadChecksPill(checksForCommit, mb) : null;

    const mainCol = h("div", { class: "github-commit-row-main" }, [
      h("div", { class: "github-commit-row-title-line" }, [titleLink, toggleBtn]),
      detailsBlock,
      h("div", { class: "github-commit-row-meta" }, [
        actorNode,
        bot ? " " : null,
        bot,
        " committed ",
        when,
        statsNode ? " " : null,
        statsNode,
        checksPill ? " " : null,
        checksPill,
      ]),
    ]);

    const refChip = commitRef({
      oid: commit.sha,
      href,
      copyable: true,
      onOpen: () => openCommit(commit.sha),
      mb,
    });

    const isMerge = Array.isArray(commit.parents) && commit.parents.length > 1;
    const actionsCol = h("div", { class: "github-commit-row-actions" }, [refChip]);
    return h(
      "li",
      { class: isMerge ? "github-commit-row github-commit-row-merge" : "github-commit-row" },
      [mainCol, actionsCol],
    );
  }

  /**
   * Build the day-grouped `/pull/<n>/commits` list view, reusing unchanged row DOM nodes
   * in place across refreshes so avatars do not flicker and expanded messages stay open.
   *
   * @param {PullCommitsViewDescription} desc
   * @returns {HTMLElement}
   */
  function buildListView(desc) {
    const root = h("div", { class: "page-reading-column github-pull-commits-page" });
    if (desc.total === 0 && awaitsList(desc)) {
      listRowCache.clear();
      root.append(
        h("div", { class: "github-commits-status", role: "status" }, [
          mb.createLoadingProgress("missing", "Reading commits"),
        ]),
      );
      return root;
    }

    const activeNotice = failed?.notice ?? desc.noticeText;
    const isFailure =
      failed !== null ||
      Boolean(envelope?.last_refresh && envelope.last_refresh.outcome !== "succeeded");
    if (activeNotice) {
      /** @type {Array<Node | string | null>} */
      const parts = [activeNotice];
      if (desc.canRetry || failed !== null) {
        const retryBtn = h("button", { type: "button", class: "btn github-commits-retry-btn" }, [
          isFailure ? "Retry" : envelope?.state === "absent" ? "Fetch commits" : "Retry",
        ]);
        retryBtn.addEventListener("click", retry);
        parts.push(" ", retryBtn);
      }
      root.append(
        h(
          "div",
          {
            class: "notice github-pull-notice",
            "data-severity": isFailure ? "error" : "warning",
            role: "status",
          },
          parts,
        ),
      );
    }

    if (desc.cappedNote) {
      root.append(h("p", { class: "github-pull-quiet github-commits-cap" }, [desc.cappedNote]));
    }

    const headSha = envelope?.head?.toLowerCase() ?? null;
    const headChecks = envelope?.head_checks ?? null;
    /** @type {Set<string>} */
    const seenShas = new Set();

    for (const day of desc.days) {
      const nodeIcon = pulseSvg(mb, "gitCommitVertical");
      const dayAge =
        typeof day.newestAt === "string" && Number.isFinite(Date.parse(day.newestAt))
          ? pullAge(mb, day.newestAt)
          : null;
      /** @type {Array<Node | string>} */
      const metaParts = [];
      if (dayAge !== null) {
        metaParts.push(
          " ",
          h("span", { class: "github-commits-day-sep", "aria-hidden": "true" }, ["·"]),
          " ",
          dayAge,
        );
      }
      if (day.dayLabel) {
        metaParts.push(
          " ",
          h("span", { class: "github-commits-day-sep", "aria-hidden": "true" }, ["·"]),
          " ",
          day.dayLabel,
        );
      }
      const dayHead = h("h2", { class: "github-commits-day-head" }, [
        h("span", { class: "github-commits-day-icon", "aria-hidden": "true" }, [nodeIcon]),
        h("span", { class: "group-heading github-commits-day-label" }, ["Commits"]),
        metaParts.length > 0 ? h("span", { class: "github-commits-day-meta" }, metaParts) : null,
      ]);
      const list = h("ol", { class: "github-commits-list" });
      for (const commit of day.commits) {
        const shaKey = commit.sha.toLowerCase();
        seenShas.add(shaKey);
        const checksForCommit =
          headChecks !== null && headSha !== null && shaKey === headSha ? headChecks : null;
        const sig = commitRowSignature(commit, checksForCommit);
        const cached = listRowCache.get(shaKey);
        let rowEl;
        if (cached && cached.sig === sig) {
          rowEl = cached.el;
        } else {
          rowEl = buildCommitRowElement(commit, checksForCommit);
          listRowCache.set(shaKey, { sig, el: rowEl });
        }
        list.append(rowEl);
      }
      root.append(
        h("section", { class: "github-commits-day-group" }, [
          dayHead,
          h("div", { class: "page-card github-commits-card" }, [list]),
        ]),
      );
    }
    for (const key of listRowCache.keys()) {
      if (!seenShas.has(key)) {
        listRowCache.delete(key);
      }
    }
    return root;
  }

  /**
   * Build one SPA-routed "View all changes" link (each placement binds its own click handler).
   *
   * @returns {HTMLElement}
   */
  function createAllChangesLink() {
    const link = h(
      "a",
      {
        href: `/pull/${encodeURIComponent(String(number))}/files`,
        class: "action-btn github-commit-all-changes-link",
      },
      ["View all changes"],
    );
    link.addEventListener("click", (event) => {
      if (isPlainClick(event)) {
        event.preventDefault();
        options.onOpenAllChanges?.();
      }
    });
    return link;
  }

  /**
   * Build the detail header (`navBar` + `summaryCard`) so `paint()` can refresh navigation
   * counters, `Prev`/`Next`, and enriched actor metadata without tearing down a live diff.
   *
   * @param {PullCommitsViewDescription} desc
   * @returns {HTMLElement[]}
   */
  function buildDetailHeaderNodes(desc) {
    const backLink = h(
      "a",
      {
        href: `/pull/${encodeURIComponent(String(number))}/commits`,
        class: "action-btn github-commit-back-link",
      },
      ["← All commits"],
    );
    backLink.addEventListener("click", (event) => {
      if (isPlainClick(event)) {
        event.preventDefault();
        openList();
      }
    });

    const counterText =
      desc.selectedIndex >= 0
        ? `Commit ${mb.formatInteger(desc.selectedIndex + 1)} of ${mb.formatInteger(desc.total)}`
        : "";
    const prevBtn = h(
      "button",
      {
        type: "button",
        class: "btn github-commit-nav-btn",
        ...(desc.prevSha === null ? { disabled: "" } : {}),
      },
      ["Prev"],
    );
    if (desc.prevSha !== null) {
      const target = desc.prevSha;
      prevBtn.addEventListener("click", () => openCommit(target));
    }
    const nextBtn = h(
      "button",
      {
        type: "button",
        class: "btn github-commit-nav-btn",
        ...(desc.nextSha === null ? { disabled: "" } : {}),
      },
      ["Next"],
    );
    if (desc.nextSha !== null) {
      const target = desc.nextSha;
      nextBtn.addEventListener("click", () => openCommit(target));
    }

    const navBar = h("div", { class: "page-reading-column github-commit-detail-nav" }, [
      backLink,
      counterText ? h("span", { class: "github-commit-detail-counter" }, [counterText]) : null,
      h("div", { class: "github-commit-detail-nav-actions" }, [
        prevBtn,
        nextBtn,
        createAllChangesLink(),
      ]),
    ]);

    if (desc.selected === null) {
      return [navBar];
    }

    const commit = desc.selected;
    const displayActor = commit.author_login || commit.author_name || "unknown";
    const actorNode = authorLabel(
      mb,
      displayActor,
      avatarUrl(commit.author_avatar_url),
      "github-commit-detail-author",
    );
    const bot = botBadge(commit.author_is_bot);
    const when = pullAge(mb, commit.committed_at ?? commit.authored_at ?? "");
    const statsNode = renderCommitStats(commit, mb);
    const refChip = commitRef({ oid: commit.sha, copyable: true, mb });
    const verifiedBadge =
      commit.verified === true
        ? h("span", { class: "github-commit-verified-pill" }, ["Verified"])
        : null;

    /** @type {HTMLElement | null} */
    let parentRow = null;
    const validParents = Array.isArray(commit.parents)
      ? commit.parents.filter((p) => typeof p === "string" && FULL_SHA_RE.test(p))
      : [];
    if (validParents.length > 0) {
      /** @type {Array<Node | string | null>} */
      const parentNodes = [validParents.length === 1 ? "Parent " : "Parents "];
      for (let i = 0; i < validParents.length; i += 1) {
        if (i > 0) {
          parentNodes.push(" ");
        }
        const pSha = validParents[i].toLowerCase();
        const inPr = findCommitInList(envelope?.commits ?? [], pSha) !== null;
        parentNodes.push(
          commitRef({
            oid: pSha,
            href: inPr ? safeCommitHref(number, pSha) : `/commit/${encodeURIComponent(pSha)}`,
            onOpen: inPr ? () => openCommit(pSha) : undefined,
            mb,
          }),
        );
      }
      parentRow = h("span", { class: "github-commit-detail-parents" }, parentNodes);
    }

    const detailsBlock = renderCommitDetailsBlock(commit);
    const detailIcon = pulseSvg(mb, "gitCommitVertical");
    const summaryCard = h(
      "section",
      { class: "page-reading-column page-card github-commit-detail-header" },
      [
        h("h2", { class: "github-commit-detail-title" }, [
          detailIcon
            ? h("span", { class: "github-commit-detail-icon", "aria-hidden": "true" }, [detailIcon])
            : null,
          h(
            "span",
            { class: "github-commit-detail-title-text" },
            mb.titleNodes(commit.subject || "(no subject)"),
          ),
        ]),
        h("div", { class: "github-commit-detail-meta" }, [
          actorNode,
          bot ? " " : null,
          bot,
          " committed ",
          when,
          statsNode ? " · " : null,
          statsNode,
        ]),
        h("div", { class: "github-commit-detail-rev" }, [refChip, verifiedBadge, parentRow]),
        detailsBlock,
      ],
    );
    return [navBar, summaryCard];
  }

  /**
   * Build the single-commit `/pull/<n>/commits/<sha>` detail & diff view.
   *
   * @param {PullCommitsViewDescription} desc
   * @returns {HTMLElement}
   */
  function buildDetailView(desc) {
    const root = h("div", { class: "github-commit-detail-page" });
    const headerSlot = h("div", { class: "github-commit-detail-header-slot" }, [
      ...buildDetailHeaderNodes(desc),
    ]);
    detailHeaderSlot = headerSlot;
    root.append(headerSlot);

    if (desc.selected === null && desc.state !== "current" && awaitsList(desc)) {
      root.append(
        h("div", { class: "page-reading-column github-commits-status", role: "status" }, [
          mb.createLoadingProgress("missing", "Reading commit"),
        ]),
      );
      return root;
    }

    if (desc.selected === null) {
      const msg =
        failed?.notice ??
        (desc.missingSelectedSha
          ? "This commit is not part of this pull request."
          : (desc.noticeText ?? "Commit details are not available yet."));
      const retryBtn =
        failed !== null
          ? h("button", { class: "btn github-pull-retry", type: "button" }, ["Retry"])
          : null;
      retryBtn?.addEventListener("click", retry);
      root.append(
        h("div", { class: "page-reading-column" }, [
          h(
            "div",
            {
              class: "notice github-pull-notice",
              "data-severity": failed !== null ? "error" : "warning",
              role: "status",
            },
            [h("span", {}, [msg]), retryBtn ? " " : null, retryBtn],
          ),
        ]),
      );
      return root;
    }

    const commit = desc.selected;
    const diffSlot = h("div", { class: "github-commit-detail-diff" });
    root.append(diffSlot);

    if (desc.comparisonAvailable) {
      if (suspended) {
        diffPendingRetry = true;
      } else if (diffCommitSha !== commit.sha || diffMountSlot !== diffSlot) {
        disposeCommitDiff();
        detailHeaderSlot = headerSlot;
        void mountCommitDiff(diffSlot, commit);
      }
    } else {
      disposeCommitDiff();
      detailHeaderSlot = headerSlot;
      diffSlot.append(
        h("div", { class: "page-reading-column" }, [
          h(
            "div",
            {
              class: "notice github-pull-notice",
              "data-severity": "warning",
              role: "status",
            },
            [
              "Individual commit diffs require this repository’s history locally. ",
              createAllChangesLink(),
            ],
          ),
        ]),
      );
    }
    return root;
  }

  function paint() {
    if (disposed) {
      return;
    }
    const desc = describePullCommitsView(envelope, selectedSha, {
      locale: options.locale,
      timeZone: options.timeZone,
    });
    if (desc.mode === "list") {
      disposeCommitDiff();
      const headSha = envelope?.head?.toLowerCase() ?? null;
      const headChecks = envelope?.head_checks ?? null;
      const listSig = JSON.stringify([
        desc.state,
        awaitsList(desc),
        failed?.notice,
        desc.noticeText,
        desc.cappedNote,
        desc.canRetry,
        headSha,
        headChecks,
        desc.days.map((d) => [
          d.dayKey,
          d.dayLabel,
          d.commits.map((c) =>
            commitRowSignature(
              c,
              headChecks !== null && headSha !== null && c.sha.toLowerCase() === headSha
                ? headChecks
                : null,
            ),
          ),
        ]),
      ]);
      if (listSig === lastListSig && host.firstChild !== null) {
        return;
      }
      lastListSig = listSig;
      host.replaceChildren(buildListView(desc));
    } else {
      lastListSig = "";
      const keepDiff =
        desc.selected !== null &&
        desc.comparisonAvailable &&
        diffCommitSha === desc.selected.sha &&
        diffMountSlot !== null &&
        detailHeaderSlot !== null;
      if (keepDiff && detailHeaderSlot !== null) {
        // Keep the mounted diff untouched while updating Prev/Next, counter, and metadata.
        detailHeaderSlot.replaceChildren(...buildDetailHeaderNodes(desc));
      } else {
        disposeCommitDiff();
        host.replaceChildren(buildDetailView(desc));
      }
    }
  }

  /**
   * Whether a request or a job is bringing the list, with no failure to say instead.
   *
   * @param {PullCommitsViewDescription} desc
   */
  function awaitsList(desc) {
    return (
      failed === null &&
      (desc.state === "pending" || envelope?.refreshing === true || sent?.asks === true)
    );
  }

  /** Whether the list has a read to wait for: an answer at all, or the end of its job. */
  function awaitsRead() {
    return unanswered > 0 || envelope?.refreshing === true;
  }

  /**
   * Arm the next read the list waits for. Every request of the view ends in it, so one with
   * no answer ends no polling, and only a page somebody looks at reads.
   */
  function scheduleRead() {
    clearPoll();
    if (disposed || suspended || document.hidden || !awaitsRead()) {
      return;
    }
    const pollMs =
      polls < QUICK_POLLS
        ? Math.min(POLL_MAX_MS, POLL_BASE_MS * 2 ** polls)
        : UNANSWERED_READ_MAX_MS;
    polls += 1;
    pollTimer = window.setTimeout(
      () => {
        pollTimer = null;
        void fetchCommits();
      },
      nextReadMs(pollMs, unanswered),
    );
  }

  /**
   * Send the view's next request, in place of the one on its way and of the read that
   * waits. Its deadline ends the request itself, its body included.
   *
   * @param {string} route
   * @param {{method: "GET" | "POST", headers: Record<string, string>, body?: string}} init
   * @returns {Promise<{status: number, etag: string, body: any} | null | undefined>} The
   *   answer, null when there was none, or undefined once another request or the view's end
   *   has taken its place.
   */
  async function send(route, init) {
    clearPoll();
    sent?.end.abort();
    const own = { asks: init.method === "POST", end: new AbortController() };
    sent = own;
    const answer = await mb.errors
      .withRequestDeadline(
        async (signal) => {
          const response = await fetch(route, { ...init, cache: "no-store", signal });
          const body = response.ok ? await response.json() : null;
          return {
            status: routeStatus(response, body),
            etag: response.headers.get("etag") ?? "",
            body,
          };
        },
        { owner: own.end.signal, timeoutMs: COMMITS_RESPONSE_TIMEOUT_MS },
      )
      .catch(() => null);
    if (disposed || sent !== own) {
      return undefined;
    }
    sent = null;
    return answer;
  }

  /**
   * Request a single-flight refresh of PR `#n`'s commits list.
   *
   * @param {boolean} [asReader]
   */
  async function triggerRefresh(asReader = false) {
    if (disposed) {
      return;
    }
    refreshAsked = true;
    polls = 0;
    failed = null;
    const gen = bucket.generation;
    const asked = send(PULL_COMMITS_REFRESH_ROUTE, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ number, ...(asReader ? { retry: true } : {}) }),
    });
    paint();
    const answer = await asked;
    if (answer === undefined) {
      return;
    }
    if (answer?.body?.commits) {
      // Clear cached ETag so the next conditional GET never matches a pre-refresh response.
      etag = "";
      envelope = /** @type {PullCommitsEnvelope} */ (answer.body.commits);
      if (gen === bucket.generation) {
        rememberPullCommits(
          cache,
          pullCommitsCacheKey(number, options.headSha || envelope.head || ""),
          {
            envelope,
            etag,
            fetchedAt: Date.now(),
          },
        );
      }
      unanswered = 0;
    } else {
      failed = {
        notice:
          answer?.status === 429
            ? "Too many requests are running; try again shortly."
            : "Could not start refreshing commits; try again.",
        again: () => void triggerRefresh(true),
      };
    }
    paint();
    scheduleRead();
  }

  async function fetchCommits() {
    if (disposed) {
      return;
    }
    const gen = bucket.generation;
    const answer = await send(
      `${PULL_COMMITS_ROUTE}?number=${encodeURIComponent(String(number))}`,
      { method: "GET", headers: etag ? { "if-none-match": etag } : {} },
    );
    if (answer === undefined) {
      return;
    }
    if (answer?.status === 200) {
      etag = answer.etag;
      envelope = /** @type {PullCommitsEnvelope} */ (answer.body);
      if (gen === bucket.generation) {
        rememberPullCommits(
          cache,
          pullCommitsCacheKey(number, options.headSha || envelope.head || ""),
          {
            envelope,
            etag,
            fetchedAt: Date.now(),
          },
        );
      }
    }
    if (answer?.status === 200 || answer?.status === 304) {
      unanswered = 0;
      failed = null;
    } else {
      unanswered += 1;
      failed = { notice: "Could not load pull request commits.", again: readAgain };
    }
    paint();
    resolveSettled();
    if (
      failed === null &&
      envelope !== null &&
      !envelope.refreshing &&
      !refreshAsked &&
      envelope.reason !== "not_github" &&
      (envelope.state === "absent" || envelope.state === "stale")
    ) {
      void triggerRefresh(false);
    } else {
      scheduleRead();
    }
  }

  /** The reader's Retry of a read: the read the timer would have made, shown on its way. */
  function readAgain() {
    failed = null;
    const read = fetchCommits();
    paint();
    void read;
  }

  /** What the notice's button does: again what failed, or else ask for the list. */
  function retry() {
    if (failed !== null) {
      failed.again();
    } else {
      void triggerRefresh(true);
    }
  }

  function reload() {
    refreshAsked = false;
    etag = "";
    polls = 0;
    bucket.generation += 1;
    evictPullCommitsFor(bucket, number);
    return fetchCommits();
  }

  function suspend() {
    if (disposed || suspended) {
      return;
    }
    suspended = true;
    sessionAbort?.abort();
    sessionAbort = null;
    clearPoll();
    if (diffAbort !== null && diffHandle === null) {
      diffClaim += 1;
      diffAbort.abort();
      diffAbort = null;
      diffCommitSha = "";
      diffPendingRetry = true;
    } else {
      diffHandle?.suspend?.();
    }
  }

  function resume() {
    if (disposed || !suspended) {
      return;
    }
    suspended = false;
    attachSessionListeners();
    if (diffPendingRetry) {
      diffPendingRetry = false;
      paint();
    } else {
      diffHandle?.resume?.();
    }
    if (!document.hidden && sent === null && awaitsRead()) {
      scheduleRead();
    }
  }

  function dispose() {
    if (disposed) {
      return;
    }
    disposed = true;
    suspended = false;
    sessionAbort?.abort();
    sessionAbort = null;
    clearPoll();
    sent?.end.abort();
    sent = null;
    disposeCommitDiff();
    listRowCache.clear();
    abort.abort();
  }

  paint();
  if (isFreshPullCommits(seededCommits)) {
    resolveSettled();
  } else {
    void fetchCommits();
  }

  return {
    showCommit(sha) {
      selectedSha = (sha ?? "").trim().toLowerCase();
      paint();
    },
    reload,
    refresh: triggerRefresh,
    settled: () => firstLoad,
    state: () =>
      describePullCommitsView(envelope, selectedSha, {
        locale: options.locale,
        timeZone: options.timeZone,
      }),
    suspend,
    resume,
    dispose,
  };
}
