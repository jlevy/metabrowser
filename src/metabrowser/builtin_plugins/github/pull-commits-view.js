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

import {
  authorLabel,
  avatarUrl,
  botBadge,
  commitRef,
  h,
  isPlainClick,
  pullAge,
} from "./github-ui.js";

export const PULL_COMMITS_ROUTE = "/api/plugin/github/pull-commits";
export const PULL_COMMITS_REFRESH_ROUTE = "/api/plugin/github/pull-commits-refresh";
export const PULL_COMMIT_COMPARISON_ROUTE = "/api/plugin/github/pull-commit-comparison";

const POLL_BASE_MS = 350;
const POLL_MAX_MS = 2000;
const MAX_POLL_STEPS = 40;
const FULL_SHA_RE = /^[0-9a-f]{40}(?:[0-9a-f]{24})?$/i;
const SHA1_EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904";
const SHA256_EMPTY_TREE = "6ef19b41225c5369f1c104d45d8d85efa9b057b53b14b4b9b939dd74decc5321";
const ALLOWED_CHECK_STATES = new Set(["pass", "fail", "pending", "neutral"]);
const MAX_DAY_FORMATTERS = 16;

/** @type {Map<string, {keyFmt: Intl.DateTimeFormat, labelFmt: Intl.DateTimeFormat}>} */
const DAY_FORMATTERS = new Map();

/** @type {Map<string, Element>} */
const PULSE_SVG_CACHE = new Map();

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
    const { key, label } = commitDayBucket(commit.committed_at || commit.authored_at, options);
    const tail = groups[groups.length - 1];
    if (tail && tail.dayKey === key) {
      tail.commits.push(commit);
    } else {
      groups.push({ dayKey: key, dayLabel: label, commits: [commit] });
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

/**
 * Map a failed `last_refresh.outcome` to concise, actionable reader guidance.
 *
 * @param {string} outcome
 * @returns {string}
 */
function failureNoticeForOutcome(outcome) {
  switch (outcome) {
    case "rate_limited":
      return "GitHub’s rate limit temporarily paused fetching commits. Try again after the limit resets.";
    case "not_logged_in":
      return "Sign in with the GitHub CLI (gh auth login) to fetch commits for this pull request.";
    case "gh_missing":
      return "Install and sign in to the GitHub CLI (gh) to fetch commits for this pull request.";
    case "not_found_or_private":
      return "Could not read commits for this pull request; check repository access in gh.";
    case "github_unavailable":
      return "GitHub is temporarily unavailable. Try again shortly.";
    case "account_changed":
      return "The active GitHub CLI account changed while reading commits. Retry to refresh.";
    case "cache_unwritable":
    case "newer_cache":
    case "unknown_cache":
      return "Could not save commits locally.";
    default:
      return "Could not read the commits for this pull request.";
  }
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
 *   locale?: string,
 *   timeZone?: string,
 * }} options
 * @returns {{
 *   showCommit: (sha: string) => void,
 *   reload: () => Promise<void>,
 *   refresh: (retry?: boolean) => Promise<void>,
 *   settled: () => Promise<void>,
 *   state: () => PullCommitsViewDescription,
 *   dispose: () => void,
 * }}
 */
export function mountPullCommitsView(host, options) {
  const { number, mb } = options;
  const abort = new AbortController();
  options.signal?.addEventListener("abort", () => dispose(), { once: true });

  /** @type {PullCommitsEnvelope | null} */
  let envelope = null;
  let etag = "";
  let selectedSha = (options.initialCommitSha ?? "").trim().toLowerCase();
  let refreshAsked = false;
  /** @type {string | null} */
  let postErrorNotice = null;
  let disposed = false;
  /** @type {ReturnType<typeof setTimeout> | null} */
  let pollTimer = null;
  let pollSteps = 0;
  let requestSeq = 0;
  /** @type {AbortController | null} */
  let activeGetAbort = null;
  /** @type {{dispose?: () => void} | null} */
  let diffHandle = null;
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

  if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
    document.addEventListener(
      "keydown",
      (event) => {
        if (event.altKey || event.ctrlKey || event.metaKey) {
          return;
        }
        if (disposed || selectedSha === "" || event.key !== "Escape" || event.defaultPrevented) {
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
      { signal: abort.signal },
    );
  }

  function clearPoll() {
    if (pollTimer !== null) {
      clearTimeout(pollTimer);
      pollTimer = null;
    }
  }

  function disposeCommitDiff() {
    diffClaim += 1;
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
    diffCommitSha = commit.sha;
    diffMountSlot = slot;
    slot.replaceChildren(
      h("div", { class: "github-commits-diff-pending", role: "status" }, [
        mb.createLoadingProgress("missing", "Reading commit diff"),
      ]),
    );
    try {
      await mb.ensureKindAssets("diff");
      if (disposed || diffClaim !== claim) {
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
      const handle = /** @type {{dispose?: () => void} | null} */ (
        await view.render(diffHost, {
          comparisonSignal: abort.signal,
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
      if (disposed || diffClaim !== claim) {
        handle?.dispose?.();
        return;
      }
      diffHandle = handle;
    } catch {
      if (!disposed && diffClaim === claim) {
        slot.replaceChildren(
          h("p", { class: "github-pull-quiet", role: "status" }, [
            "Could not load the diff for this commit.",
          ]),
        );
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

    const actionsCol = h("div", { class: "github-commit-row-actions" }, [refChip]);
    return h("li", { class: "github-commit-row" }, [mainCol, actionsCol]);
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
    if (
      postErrorNotice === null &&
      (desc.state === "pending" || (envelope?.refreshing && desc.total === 0))
    ) {
      listRowCache.clear();
      root.append(
        h("div", { class: "github-commits-status", role: "status" }, [
          mb.createLoadingProgress("missing", "Reading commits"),
        ]),
      );
      return root;
    }

    const activeNotice = postErrorNotice ?? desc.noticeText;
    const isFailure =
      postErrorNotice !== null ||
      Boolean(envelope?.last_refresh && envelope.last_refresh.outcome !== "succeeded");
    if (activeNotice) {
      /** @type {Array<Node | string | null>} */
      const parts = [activeNotice];
      if (desc.canRetry || postErrorNotice !== null) {
        const retryBtn = h("button", { type: "button", class: "btn github-commits-retry-btn" }, [
          isFailure ? "Retry" : envelope?.state === "absent" ? "Fetch commits" : "Retry",
        ]);
        retryBtn.addEventListener("click", () => {
          void triggerRefresh(true);
        });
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
      const nodeIcon = pulseSvg(mb, "gitCommitHorizontal");
      const dayHead = h("h2", { class: "github-commits-day-head" }, [
        h("span", { class: "github-commits-day-icon", "aria-hidden": "true" }, [nodeIcon]),
        `Commits on ${day.dayLabel}`,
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
    const summaryCard = h(
      "section",
      { class: "page-reading-column page-card github-commit-detail-header" },
      [
        h(
          "h2",
          { class: "github-commit-detail-title" },
          mb.titleNodes(commit.subject || "(no subject)"),
        ),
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

    if (desc.state === "pending" && desc.selected === null && postErrorNotice === null) {
      root.append(
        h("div", { class: "page-reading-column github-commits-status", role: "status" }, [
          mb.createLoadingProgress("missing", "Reading commit"),
        ]),
      );
      return root;
    }

    if (desc.selected === null) {
      const msg =
        postErrorNotice ??
        (desc.missingSelectedSha
          ? "This commit is not part of this pull request."
          : (desc.noticeText ?? "Commit details are not available yet."));
      const retryBtn =
        postErrorNotice !== null
          ? h("button", { class: "btn github-pull-retry", type: "button" }, ["Retry"])
          : null;
      if (retryBtn !== null) {
        retryBtn.addEventListener("click", () => void triggerRefresh(true));
      }
      root.append(
        h("div", { class: "page-reading-column" }, [
          h(
            "div",
            {
              class: "notice github-pull-notice",
              "data-severity": postErrorNotice ? "error" : "warning",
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
      if (diffCommitSha !== commit.sha || diffMountSlot !== diffSlot) {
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
        envelope?.refreshing ?? false,
        postErrorNotice,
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

  function schedulePoll() {
    clearPoll();
    if (disposed || pollSteps >= MAX_POLL_STEPS) {
      return;
    }
    const delay = Math.min(POLL_MAX_MS, POLL_BASE_MS * 2 ** Math.min(pollSteps, 3));
    pollSteps += 1;
    pollTimer = setTimeout(() => {
      pollTimer = null;
      void fetchCommits();
    }, delay);
  }

  /**
   * Request a single-flight refresh of PR `#n`'s commits list.
   *
   * @param {boolean} [retry]
   */
  async function triggerRefresh(retry = false) {
    if (disposed) {
      return;
    }
    refreshAsked = true;
    pollSteps = 0;
    postErrorNotice = null;
    activeGetAbort?.abort();
    activeGetAbort = null;
    const seq = ++requestSeq;
    try {
      const response = await fetch(PULL_COMMITS_REFRESH_ROUTE, {
        method: "POST",
        headers: { "content-type": "application/json" },
        cache: "no-store",
        body: JSON.stringify({ number, ...(retry ? { retry: true } : {}) }),
        signal: abort.signal,
      });
      if (disposed || seq !== requestSeq) {
        return;
      }
      if (response.ok) {
        const body = await response.json();
        if (disposed || seq !== requestSeq) {
          return;
        }
        if (body && typeof body === "object" && body.commits) {
          // Clear cached ETag so the next conditional GET never matches a pre-refresh response.
          etag = "";
          envelope = /** @type {PullCommitsEnvelope} */ (body.commits);
          paint();
        }
        if (body?.refresh === "started" || body?.refresh === "joined" || envelope?.refreshing) {
          schedulePoll();
        }
      } else {
        postErrorNotice =
          response.status === 429
            ? "Too many requests are running; try again shortly."
            : "Could not start refreshing commits; try again.";
        paint();
      }
    } catch {
      if (!disposed && seq === requestSeq && !abort.signal.aborted && envelope === null) {
        postErrorNotice = "Could not start refreshing commits; try again.";
        paint();
      }
    }
  }

  async function fetchCommits() {
    if (disposed) {
      return;
    }
    activeGetAbort?.abort();
    const getAbort = new AbortController();
    activeGetAbort = getAbort;
    const onParentAbort = () => getAbort.abort();
    abort.signal.addEventListener("abort", onParentAbort, { once: true });
    const seq = ++requestSeq;
    try {
      /** @type {Record<string, string>} */
      const headers = {};
      if (etag) {
        headers["if-none-match"] = etag;
      }
      const route = `${PULL_COMMITS_ROUTE}?number=${encodeURIComponent(String(number))}`;
      const response = await fetch(route, {
        method: "GET",
        headers,
        cache: "no-store",
        signal: getAbort.signal,
      });
      if (disposed || seq !== requestSeq) {
        return;
      }
      if (response.status === 200) {
        etag = response.headers.get("etag") ?? "";
        postErrorNotice = null;
        envelope = /** @type {PullCommitsEnvelope} */ (await response.json());
        if (disposed || seq !== requestSeq) {
          return;
        }
        paint();
      } else if (response.status !== 304 && envelope === null) {
        postErrorNotice = "Could not load pull request commits.";
        paint();
      }
      resolveSettled();
      if (envelope !== null) {
        if (envelope.refreshing) {
          schedulePoll();
        } else if (
          !refreshAsked &&
          envelope.reason !== "not_github" &&
          (envelope.state === "absent" || envelope.state === "stale")
        ) {
          void triggerRefresh(false);
        }
      }
    } catch {
      if (!disposed && seq === requestSeq && !getAbort.signal.aborted && envelope === null) {
        postErrorNotice = "Could not load pull request commits.";
        paint();
      }
      resolveSettled();
    } finally {
      abort.signal.removeEventListener("abort", onParentAbort);
      if (activeGetAbort === getAbort) {
        activeGetAbort = null;
      }
    }
  }

  function reload() {
    refreshAsked = false;
    etag = "";
    pollSteps = 0;
    clearPoll();
    return fetchCommits();
  }

  function dispose() {
    if (disposed) {
      return;
    }
    disposed = true;
    clearPoll();
    activeGetAbort?.abort();
    activeGetAbort = null;
    disposeCommitDiff();
    listRowCache.clear();
    abort.abort();
  }

  paint();
  void fetchCommits();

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
    dispose,
  };
}
