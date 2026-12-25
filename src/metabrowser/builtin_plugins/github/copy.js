// The words the GitHub plugin's three surfaces share when GitHub holds or refuses a
// request: the Pulls tab, a pull request's page, and a row's changed-files tree. Outcome
// policies live once on `window.metabrowser` (`static/plugin-sdk-views.js`,
// `REFRESH_OUTCOME_POLICIES`); this module delegates to them with zero duplicated tables.
// Pure, with no DOM, so the sessions pin it.

/** @returns {Pick<MetabrowserPublicSdk, "refreshOutcomePolicy" | "rateLimitText" | "refreshFailureText" | "setupHelp" | "shouldPauseRefreshWatch" | "savedGitHubData">} */
function outcomeSdk() {
  const sdk = globalThis.window?.metabrowser;
  if (!sdk || typeof sdk.refreshOutcomePolicy !== "function") {
    throw new Error("window.metabrowser refresh-outcome helpers are not loaded");
  }
  return sdk;
}

/**
 * Look up the shared policy for *outcome*, or null for unknown/non-failure codes.
 *
 * @param {string} outcome
 * @returns {RefreshOutcomePolicy | null}
 */
export function refreshOutcomePolicy(outcome) {
  return outcomeSdk().refreshOutcomePolicy(outcome);
}

/**
 * Whether background refresh watching should pause on *outcome*.
 *
 * @param {string} outcome
 * @returns {boolean}
 */
export function shouldPauseRefreshWatch(outcome) {
  return outcomeSdk().shouldPauseRefreshWatch(outcome);
}

/**
 * What a rate limit says to a reader. The time is the one the next attempt is made at, which
 * the SDK formats from the stamp; a limit with no known end names none. It opens with
 * "GitHub rate limit", whole, which the pull request page's held note keeps visible when it
 * must cut the rest (`.github-pull-meta-lead-held` in styles.css).
 *
 * @param {string | null} stamp The ISO 8601 instant the next attempt is made at.
 * @param {number} [nowMs] The caller's clock; the reader's when it has none.
 * @returns {string}
 */
export function rateLimitText(stamp, nowMs) {
  return outcomeSdk().rateLimitText(stamp, nowMs);
}

/**
 * What a refresh that ended with *outcome* says: the surface's own words for it, the
 * shared policy's fixed copy, or the surface's *fallback* for any outcome neither names.
 *
 * @param {string} outcome The `last_refresh.outcome`, never "succeeded" or "rate_limited".
 * @param {Readonly<Record<string, string>>} own The surface's words for the outcomes it
 *   says in its own terms, as `not_found_or_private` names what could not be found.
 * @param {string} fallback The surface's sentence for every other outcome.
 * @returns {string}
 */
export function refreshFailureText(outcome, own, fallback) {
  return outcomeSdk().refreshFailureText(outcome, own, fallback);
}

/**
 * The link that fixes a refresh's *outcome*, beside its sentence: GitHub CLI's download page
 * to install it or to update it, or none.
 *
 * @param {string} outcome
 * @returns {"install" | "update" | undefined}
 */
export function setupHelp(outcome) {
  return outcomeSdk().setupHelp(outcome);
}

/**
 * What the remedy for saved data this version cannot read says on its button, and what a
 * reset that did not clear says instead of the failure: the words of the page's one reset
 * (`metabrowser.savedGitHubData`), which the folder views' notices say too.
 *
 * @returns {Pick<MetabrowserSavedGitHubData, "label" | "failed">}
 */
export function savedDataCopy() {
  return outcomeSdk().savedGitHubData;
}

/**
 * A read the server did not answer with what was asked for: said as what could not be done.
 * The status stays out of the sentence; it is not something a reader can act on.
 *
 * @param {string} what The thing asked for, "The list of files".
 * @returns {string}
 */
export function unavailableText(what) {
  return `${what} could not be loaded.`;
}

/**
 * A refresh the server refused, from the answer's `code`: one sentence, which a surface may
 * follow with its own. A refusal because too many pull requests are already being fetched
 * (`too_many`) says so, since asking again once one finishes works, which the surface's own
 * Refresh, Reload, or Retry does; the server's own `error` stays in its answer.
 *
 * @param {string} what The refresh asked for, "The refresh".
 * @param {string | null} code The answer's `code`, or null when it gave none.
 * @returns {string}
 */
export function refreshRefusedText(what, code) {
  return code === "too_many"
    ? `${what} could not start while other pull requests are being fetched.`
    : `${what} could not be started.`;
}
