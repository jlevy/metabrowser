// The notice Overview, Pulse, Activity, and Contributors show when GitHub data could not be
// refreshed: what it offers, from the shared refresh-outcome policy, the Two-Tier Error UX
// Grammar (Tier 1 suppresses ambient connectivity/transient/rate-limit banners over healthy
// local Git or cached GitHub content and routes them to the Cloud Status control via
// `mb.objects.registerHealthProvider`; Tier 2 preserves honest inline notices when nothing
// renders or saved data needs `Reset saved data`), and the one box and button that offer it.
// "Reset saved data" is the page's one reset (`metabrowser.savedGitHubData`,
// static/plugin-sdk-views.js), which every surface that shows saved GitHub data answers, so a
// press here asks nothing of this view's own.

/**
 * @typedef {Readonly<{
 *   actionLabel: string | null,
 *   actionKind?: "retry" | "reset_data",
 * }>} GitHubNoticeOffer
 * @typedef {Readonly<{
 *   show: boolean,
 *   severity: "warning" | "error" | null,
 *   message: string | null,
 * }> & GitHubNoticeOffer} GitHubNotice
 * @typedef {Readonly<{
 *   level: "offline" | "degraded",
 *   summary: string,
 *   resetAt: string | null,
 *   refreshing: boolean,
 * }>} FolderGitHubHealth
 * @typedef {Readonly<{
 *   notice: GitHubNotice,
 *   health: FolderGitHubHealth | null,
 * }>} FolderGitHubState
 * @typedef {Readonly<{
 *   id: string,
 *   level: "online" | "degraded" | "offline" | "disconnected",
 *   summary: string,
 *   refreshing: boolean,
 *   reset_at: string | null,
 *   dependsOnRemote: boolean,
 * }>} FolderHealthSnapshot
 * @typedef {MetabrowserObjectsApi & {
 *   registerHealthProvider?: (partId: string, fn: () => FolderHealthSnapshot) => () => void,
 * }} ObjectsWithHealthProvider
 */

/** @type {GitHubNotice} */
const NO_NOTICE = Object.freeze({ show: false, severity: null, message: null, actionLabel: null });

/**
 * Saved-data compatibility/storage failures that always remain visible inline (Tier 2) so
 * the reader can trigger `Reset saved data` or retry even when stale or local data renders.
 */
const CACHE_FAILURE_OUTCOMES = new Set(["newer_cache", "unknown_cache", "cache_unwritable"]);

/**
 * Ambient offline/transport outcomes: suppressed inline when local Git or cached GitHub data
 * already renders (Tier 1) and reported to the Cloud Status control as `"offline"`.
 */
const AMBIENT_OFFLINE_OUTCOMES = new Set([
  "offline",
  "network_error",
  "network_unreachable",
  "connection_interrupted",
  "timeout",
  "timed_out",
  "tls_failed",
  "proxy_auth_required",
]);

/**
 * Ambient transient/rate-limit outcomes: suppressed inline when local Git or cached GitHub
 * data already renders (Tier 1) and reported to the Cloud Status control as `"degraded"`.
 */
const AMBIENT_DEGRADED_OUTCOMES = new Set([
  "rate_limited",
  "github_unavailable",
  "server_error",
  "origin_unavailable",
]);

/** @returns {Pick<MetabrowserSavedGitHubData, "label" | "failed">} */
function savedDataCopy() {
  const reset = globalThis.window?.metabrowser?.savedGitHubData;
  if (!reset) {
    throw new Error("window.metabrowser.savedGitHubData is not loaded");
  }
  return reset;
}

/** @returns {Pick<MetabrowserPublicSdk, "isKnownRefreshFailure" | "refreshOutcomePolicy" | "rateLimitText" | "refreshFailureText" | "refreshHoldText" | "refreshWork">} */
export function refreshOutcomeSdk() {
  const sdk = globalThis.window?.metabrowser;
  if (!sdk || typeof sdk.refreshOutcomePolicy !== "function") {
    throw new Error("window.metabrowser refresh-outcome helpers are not loaded");
  }
  return sdk;
}

/**
 * Classify *outcome* into its Cloud Status level when it is an ambient connectivity,
 * transient, or rate-limit failure; returns `null` for non-ambient outcomes.
 *
 * @param {string} outcome
 * @returns {"offline" | "degraded" | null}
 */
export function ambientHealthLevel(outcome) {
  if (AMBIENT_OFFLINE_OUTCOMES.has(outcome)) {
    return "offline";
  }
  if (AMBIENT_DEGRADED_OUTCOMES.has(outcome)) {
    return "degraded";
  }
  return null;
}

/**
 * Classify a projection handle fetch error into its Two-Tier notice & Cloud Status health.
 * Returns `null` for HTTP 409 (`pin_changed`), which is handled by the stale-pin flow.
 *
 * @param {unknown} error
 * @param {ReturnType<typeof refreshOutcomeSdk>} sdk
 * @param {string} fallbackText
 * @param {number | undefined} nowMs
 * @returns {Readonly<{ambient: boolean, level: "offline" | "degraded", severity: "warning" | "error", message: string}> | null}
 */
function classifyFetchError(error, sdk, fallbackText, nowMs) {
  if (!error) {
    return null;
  }
  const errObj =
    typeof error === "object" && error !== null
      ? /** @type {{status?: unknown, code?: unknown}} */ (error)
      : null;
  const errStatus = errObj && "status" in errObj ? Number(errObj.status) : 0;
  const errCode = typeof errObj?.code === "string" ? errObj.code : "";
  if (errStatus === 409) {
    return null;
  }
  if (errStatus === 429 || errCode === "too_many") {
    return Object.freeze({
      ambient: true,
      level: "degraded",
      severity: "warning",
      message: sdk.rateLimitText(null, nowMs),
    });
  }
  if (errStatus >= 500) {
    return Object.freeze({
      ambient: true,
      level: "degraded",
      severity: "error",
      message: fallbackText,
    });
  }
  if (!Number.isFinite(errStatus) || errStatus === 0) {
    const codeLevel = ambientHealthLevel(errCode);
    return Object.freeze({
      ambient: true,
      level: codeLevel ?? "offline",
      severity: "error",
      message: fallbackText,
    });
  }
  return Object.freeze({
    ambient: false,
    level: "degraded",
    severity: "error",
    message: fallbackText,
  });
}

/**
 * Shared Two-Tier Error UX Grammar evaluation for folder views (Overview, Pulse, Activity,
 * Contributors, and Releases):
 * - Tier 1 (local Git data or cached GitHub snapshot already renders): ambient connectivity,
 *   transient, and rate-limit failures (`offline`, `network_error`, `rate_limited`,
 *   `github_unavailable`, `timeout`, HTTP 429/5xx, transport errors, `rate_limit` holds)
 *   suppress inline banners and return a structured `health` payload for the Cloud Status
 *   control (`mb.objects.registerHealthProvider`).
 * - Tier 2 (empty/unfetched view, corrupt/incompatible saved data `newer_cache` /
 *   `unknown_cache` / `cache_unwritable`, or actionable user-overridable holds): preserves
 *   the honest inline notice and its single primary action (`Reset saved data` or `Retry`).
 *
 * Never reads `last_refresh.message` into reader UI.
 *
 * @param {Record<string, unknown> | null} snapshot
 * @param {{
 *   isGithub: boolean,
 *   pinStale?: boolean,
 *   hasLocalData?: boolean,
 *   hasCachedData?: boolean,
 *   error?: unknown,
 *   hold?: RefreshHold | null,
 *   fallbackText: string,
 *   nowMs?: number,
 * }} options
 * @returns {FolderGitHubState}
 */
export function describeFolderGitHubState(snapshot, options) {
  if (!options.isGithub || options.pinStale === true) {
    return Object.freeze({ notice: NO_NOTICE, health: null });
  }
  const sdk = refreshOutcomeSdk();
  const env = snapshot && typeof snapshot === "object" ? snapshot : null;
  const hasCachedData = options.hasCachedData === true;
  const hasLocalData = options.hasLocalData === true;
  const hasRenderedData = hasCachedData || hasLocalData;
  const fallback = options.fallbackText;

  /** @type {GitHubNotice} */
  let notice = NO_NOTICE;
  /** @type {FolderGitHubHealth | null} */
  let health = null;

  if (env && env.refreshing !== true) {
    const envReason = typeof env.reason === "string" ? env.reason : "";
    const lastRefresh =
      env.last_refresh && typeof env.last_refresh === "object"
        ? /** @type {Record<string, unknown>} */ (env.last_refresh)
        : null;
    const lastOutcome = typeof lastRefresh?.outcome === "string" ? lastRefresh.outcome : "";
    const resetAt = typeof lastRefresh?.reset_at === "string" ? lastRefresh.reset_at : null;

    const lastPolicy = sdk.refreshOutcomePolicy(lastOutcome);
    const reasonPolicy = sdk.refreshOutcomePolicy(envReason);
    const lastAmbient = ambientHealthLevel(lastOutcome);
    const reasonAmbient = ambientHealthLevel(envReason);

    const failureKind =
      lastPolicy !== null || lastAmbient !== null
        ? lastOutcome
        : reasonPolicy !== null || reasonAmbient !== null
          ? envReason
          : "";
    const policy = lastPolicy !== null ? lastPolicy : lastAmbient !== null ? null : reasonPolicy;

    if (failureKind) {
      const isCacheFailure = CACHE_FAILURE_OUTCOMES.has(failureKind);
      const ambientLevel = ambientHealthLevel(failureKind);
      const summary =
        failureKind === "rate_limited"
          ? sdk.rateLimitText(resetAt, options.nowMs)
          : ambientLevel === "offline" && policy === null
            ? "Could not reach GitHub."
            : sdk.refreshFailureText(failureKind, {}, fallback);

      if (ambientLevel !== null) {
        health = Object.freeze({
          level: ambientLevel,
          summary,
          resetAt,
          refreshing: false,
        });
      }

      if (isCacheFailure) {
        notice = Object.freeze({
          show: true,
          severity: policy?.severity ?? "error",
          message: summary,
          ...noticeOffer(policy?.action ?? "reset_data"),
        });
      } else if (ambientLevel !== null) {
        if (!hasRenderedData) {
          notice = Object.freeze({
            show: true,
            severity: policy?.severity ?? (ambientLevel === "offline" ? "error" : "warning"),
            message: summary,
            ...noticeOffer(policy?.action ?? "retry"),
          });
        }
      } else if (policy?.noticeVisible && !hasCachedData) {
        notice = Object.freeze({
          show: true,
          severity: policy.severity,
          message: summary,
          ...noticeOffer(policy.action),
        });
      }
    }
  }

  // Handle-level fetch/poll failures outrank a stale `env.refreshing === true` flag.
  if (options.error) {
    const classified = classifyFetchError(options.error, sdk, fallback, options.nowMs);
    if (classified) {
      if (health === null) {
        health = Object.freeze({
          level: classified.level,
          summary: classified.message,
          resetAt: null,
          refreshing: false,
        });
      }
      if (!notice.show && !hasCachedData && (!hasLocalData || !classified.ambient)) {
        notice = Object.freeze({
          show: true,
          severity: classified.severity,
          message: classified.message,
          ...noticeOffer("retry"),
        });
      }
    }
  }

  // Server holds (`rate_limit`, `budget_floor`, `self_ceiling`, `backoff`).
  if (env?.refreshing !== true) {
    const hold =
      options.hold !== undefined ? options.hold : env ? sdk.refreshWork(null, env).hold : null;
    if (hold !== null) {
      const holdText = sdk.refreshHoldText(hold, options.nowMs);
      if (hold.reason === "rate_limit") {
        if (health === null) {
          health = Object.freeze({
            level: "degraded",
            summary: holdText,
            resetAt: hold.retry_at,
            refreshing: false,
          });
        }
        // Keep rate_limit quiet whenever cached GitHub data is present, while
        // still explaining why absent GitHub data (or Contributors without
        // GitHub identities) is missing (pinned in test_refresh_hold_notices.py).
        if (!notice.show && !hasCachedData) {
          notice = Object.freeze({
            show: true,
            severity: "warning",
            message: holdText,
            ...noticeOffer("retry"),
          });
        }
      } else if (!notice.show && !hasCachedData) {
        notice = Object.freeze({
          show: true,
          severity: "warning",
          message: holdText,
          ...noticeOffer("retry"),
        });
      }
    }
  }

  return Object.freeze({ notice, health });
}

/**
 * Pick the most severe folder GitHub health entry (`"offline"` outranks `"degraded"`).
 *
 * @param {...(FolderGitHubHealth | null | undefined)} items
 * @returns {FolderGitHubHealth | null}
 */
export function pickWorstFolderHealth(...items) {
  /** @type {FolderGitHubHealth | null} */
  let worst = null;
  for (const item of items) {
    if (!item) {
      continue;
    }
    if (item.level === "offline") {
      return item;
    }
    if (worst === null) {
      worst = item;
    }
  }
  return worst;
}

/**
 * Manage a `mb.objects.registerHealthProvider(partId, ...)` registration for one mounted
 * folder view on a GitHub repository root. Updates the Cloud Status monitor immediately
 * whenever the surface's health changes, stays silent on non-GitHub folders, and always
 * unregisters on `dispose()`.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {string} partId
 */
export function createFolderHealthReporter(mb, partId) {
  const objects = /** @type {ObjectsWithHealthProvider | undefined} */ (mb?.objects);
  const register =
    objects && typeof objects.registerHealthProvider === "function"
      ? objects.registerHealthProvider.bind(objects)
      : null;
  /** @type {(() => void) | null} */
  let unregister = null;
  let lastSig = "";

  /**
   * @param {FolderGitHubHealth | null} health
   * @param {{isGithub: boolean, refreshing?: boolean}} opts
   */
  function update(health, opts) {
    if (!register || !opts.isGithub) {
      if (unregister) {
        unregister();
        unregister = null;
        lastSig = "";
      }
      return;
    }
    /** @type {FolderHealthSnapshot} */
    const payload = health
      ? Object.freeze({
          id: partId,
          level: health.level,
          summary: health.summary,
          refreshing: health.refreshing || opts.refreshing === true,
          reset_at: health.resetAt,
          dependsOnRemote: true,
        })
      : Object.freeze({
          id: partId,
          level: "online",
          summary: "",
          refreshing: opts.refreshing === true,
          reset_at: null,
          dependsOnRemote: true,
        });
    const sig = JSON.stringify(payload);
    if (sig === lastSig) {
      return;
    }
    lastSig = sig;
    const prevUnregister = unregister;
    unregister = register(partId, () => payload);
    prevUnregister?.();
  }

  function dispose() {
    if (unregister) {
      unregister();
      unregister = null;
    }
    lastSig = "";
  }

  return Object.freeze({ update, dispose });
}

/**
 * What a notice offers for its outcome's policy action.
 *
 * @param {string | null | undefined} action
 * @returns {GitHubNoticeOffer}
 */
export function noticeOffer(action) {
  switch (action) {
    case "retry":
      return { actionLabel: "Retry", actionKind: "retry" };
    case "reset_data":
      return { actionLabel: savedDataCopy().label, actionKind: "reset_data" };
    default:
      return { actionLabel: null };
  }
}

/**
 * A notice's Retry for a projection handle: an explicit refresh, or null where the view has
 * no handle to refresh with.
 *
 * @param {MetabrowserProjectionHandle | null} handle
 * @returns {(() => Promise<unknown>) | null}
 */
export function retryWith(handle) {
  return handle === null ? null : () => handle.refresh({ retry: true });
}

/**
 * The painter of one view's notice slot. The box, its sentence, and its button are kept
 * from paint to paint, so a keyboard press keeps the focus on the button while the answer
 * comes, and the button is held with `aria-disabled` rather than `disabled`, which would
 * drop the focus. What the slot shows is the painter's state: the notice, whether a press
 * is answering, and the failure a reset said, which stands until the next press or another
 * notice. The button comes back after every answer. When the button goes with the focus on
 * it, the focus moves to the nearest `tabindex="-1"` ancestor, the main pane
 * (`#preview-pane`, the shell's focus fallback).
 *
 * @param {HTMLElement} slot
 * @param {string} className `notice` and the view's own class, which places the box
 * @param {Pick<MetabrowserSavedGitHubData, "reset" | "failed">} savedData the page's reset
 */
export function createGitHubNoticePainter(slot, className, savedData) {
  const doc = slot.ownerDocument;
  const box = doc.createElement("div");
  box.className = className;
  const message = doc.createElement("span");
  const button = doc.createElement("button");
  button.type = "button";
  button.className = "btn";
  box.append(message, button);

  let notice = NO_NOTICE;
  /** @type {(() => Promise<unknown> | undefined) | null} */
  let refresh = null;
  let answering = false;
  /** @type {string | null} */
  let failure = null;
  let painted = "";

  button.addEventListener("click", () => {
    void press();
  });

  async function press() {
    const kind = notice.actionKind;
    const retry = refresh;
    if (answering || button.hidden || kind === undefined || retry === null) {
      return;
    }
    answering = true;
    failure = null;
    draw();
    /** @type {string | null} */
    let failed = null;
    try {
      if (kind === "reset_data") {
        if (!(await savedData.reset())) {
          failed = savedData.failed;
        }
      } else {
        await retry();
      }
    } catch {
      // The view's own subscription paints a refresh's failure.
    } finally {
      answering = false;
      failure = failed;
      draw();
    }
  }

  function draw() {
    const signature = JSON.stringify([notice, refresh !== null, answering, failure]);
    if (signature === painted) {
      return;
    }
    painted = signature;
    const focused = doc.activeElement === button;
    const offered = Boolean(notice.actionLabel) && refresh !== null;
    if (!notice.show || !notice.message) {
      slot.hidden = true;
      slot.replaceChildren();
    } else {
      const failedNotice = notice.severity === "error";
      box.setAttribute("data-severity", failedNotice ? "error" : "warning");
      box.setAttribute("role", failedNotice ? "alert" : "status");
      message.textContent = failure ?? notice.message;
      button.hidden = !offered;
      button.textContent = notice.actionLabel ?? "";
      button.setAttribute("aria-disabled", String(answering));
      if (box.parentNode !== slot) {
        slot.replaceChildren(box);
      }
      slot.hidden = false;
    }
    if (focused && (slot.hidden || !offered)) {
      /** @type {HTMLElement | null} */ (slot.closest('[tabindex="-1"]'))?.focus({
        preventScroll: true,
      });
    }
  }

  /**
   * @param {GitHubNotice} next
   * @param {(() => Promise<unknown> | undefined) | null} nextRefresh fetches again, or null
   *   where the view has nothing to fetch with
   */
  return function paint(next, nextRefresh) {
    if (JSON.stringify(next) !== JSON.stringify(notice)) {
      failure = null;
    }
    notice = next;
    refresh = nextRefresh;
    draw();
  };
}
