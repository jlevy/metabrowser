// Bounded waits for the GitHub plugin's small navigation metadata and admission replies.
// Loaded with the plugin, never on the shell's eager path. Comparison payloads and the
// server jobs an admission starts have their own owners and are outside this policy.

// Measured 2026-11-13 on 5,000 cataloged PRs: cache checks took 14–34 ms idle and
// 0.47 s (at most 0.73 s) beside eight 1000-row list reads. The slowest logged was
// 6.5 s before those checks cost 2.5 times less. Summary costs are recorded in
// row-lines.js and stack-lines.js. Keep one visible metadata allowance across these
// cache reads and the acknowledgements that only admit work, not wait for its result.
export const VISIBLE_METADATA_TIMEOUT_MS = 10000;

// The longest a view waits to read again what a read brought no answer to: how often a
// page of the plugin reads with nothing to wait for (`ISSUE_SLOW_POLL_MS`, `SLOW_POLL_MS`),
// so a server that has stopped is met no more often than one with no news.
export const UNANSWERED_READ_MAX_MS = 30_000;

/**
 * How long a view that polls every *pollMs* waits before its next read, once *unanswered*
 * reads in a row have brought no answer. Each wait is twice the one before, so a poll that
 * failed is followed by another soon, and a server that cannot answer is not asked in a
 * loop.
 *
 * @param {number} pollMs
 * @param {number} unanswered
 */
export function nextReadMs(pollMs, unanswered) {
  return Math.min(UNANSWERED_READ_MAX_MS, pollMs * 2 ** unanswered);
}

/**
 * Whether *body* is what the dispatcher sends for a plugin's route that raised, or that
 * refused with a 5xx: HTTP 200 and this, in place of the data asked for
 * (`_plugin_error_response` in plugin_loader/static_assets.py). A view that goes by the
 * status alone takes it for the data.
 *
 * @param {unknown} body A route's answer, decoded.
 */
export function isPluginError(body) {
  return /** @type {{type?: unknown} | null} */ (body)?.type === "plugin_error";
}

/**
 * The status of a plugin route's answer, which is 500 for a `plugin_error`: that body names
 * no status of its own.
 *
 * @param {{status: number}} response
 * @param {unknown} body The answer's body, decoded.
 */
export function routeStatus(response, body) {
  return isPluginError(body) ? 500 : response.status;
}

/**
 * Route policy over the shell's shared ownership primitive. Each host supplies its own
 * SDK; the policy holds no active request, owner, queue, or mutable configuration.
 * @param {Pick<MetabrowserPublicSdk["errors"], "withRequestDeadline" | "waitForSignal">} errors
 */
export function createOperationalRequests(errors) {
  return Object.freeze({
    waitForSignal: errors.waitForSignal,
    /**
     * Small metadata belongs to its view. Expiry fails the read, not its owner.
     * @template T
     * @param {(signal: AbortSignal) => Promise<T>} read
     * @param {AbortSignal} owner
     * @returns {Promise<T>}
     */
    readMetadata: (read, owner) =>
      errors.withRequestDeadline(read, {
        owner,
        timeoutMs: VISIBLE_METADATA_TIMEOUT_MS,
      }),
    /**
     * A sent admission can already own shared server work. Its acknowledgement uses
     * only the deadline; owners stop unsent asks and ignore replies after disposal.
     * @template T
     * @param {(signal: AbortSignal) => Promise<T>} send
     * @returns {Promise<T>}
     */
    acknowledge: (send) =>
      errors.withRequestDeadline(send, {
        timeoutMs: VISIBLE_METADATA_TIMEOUT_MS,
      }),
  });
}

/** @typedef {ReturnType<typeof createOperationalRequests>} OperationalRequests */

// Direct browser services use the current document's public SDK at call time. Pure
// controller construction accepts an explicit policy instead; there is no alternate
// implementation or captured first host. No browser is needed merely to import a model.
/** @type {OperationalRequests} */
export const browserRequests = Object.freeze({
  readMetadata: (read, owner) =>
    createOperationalRequests(window.metabrowser.errors).readMetadata(read, owner),
  acknowledge: (send) => createOperationalRequests(window.metabrowser.errors).acknowledge(send),
  waitForSignal: (promise, owner) => window.metabrowser.errors.waitForSignal(promise, owner),
});
