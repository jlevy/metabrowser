// Bounded waits for the GitHub plugin's small navigation metadata and admission replies.
// Loaded with the plugin, never on the shell's eager path. Comparison payloads and the
// server jobs an admission starts have their own owners and are outside this policy.

// Measured 2026-11-13 on 5,000 cataloged PRs: cache checks took 14–34 ms idle and
// 0.47 s (at most 0.73 s) beside eight 1000-row list reads. The slowest logged was
// 6.5 s before those checks cost 2.5 times less. Summary costs are recorded in
// row-lines.js and stack-lines.js. Keep one visible metadata allowance across these
// cache reads and the acknowledgements that only admit work, not wait for its result.
export const VISIBLE_METADATA_TIMEOUT_MS = 10000;

/**
 * Observe a promise until this waiter leaves. The promise's actual work belongs to its
 * producer: callers may pass the same signal to cooperative transport, or only observe
 * a shared comparison without cancelling it. Late failures remain observed.
 *
 * @template T
 * @param {Promise<T>} promise
 * @param {AbortSignal} signal
 * @returns {Promise<T>}
 */
export function waitForSignal(promise, signal) {
  return new Promise((resolve, reject) => {
    const abort = () => reject(signal.reason);
    if (signal.aborted) {
      abort();
    } else {
      signal.addEventListener("abort", abort, { once: true });
    }
    promise.then(
      (value) => {
        signal.removeEventListener("abort", abort);
        resolve(value);
      },
      (error) => {
        signal.removeEventListener("abort", abort);
        reject(error);
      },
    );
  });
}

/**
 * A metadata read belongs to the current view; expiry is a failed read, not disposal
 * of that owner. Bound the wait as well as cooperative transport so a queued consumer
 * can proceed even if its adapter does not observe the signal.
 * @template T
 * @param {(signal: AbortSignal) => Promise<T>} read
 * @param {AbortSignal} owner
 * @returns {Promise<T>}
 */
export function readMetadata(read, owner) {
  owner.throwIfAborted();
  const signal = AbortSignal.any([owner, AbortSignal.timeout(VISIBLE_METADATA_TIMEOUT_MS)]);
  return waitForSignal(read(signal), signal);
}

/**
 * A sent refresh may already have admitted work on another consumer's behalf. Only
 * its acknowledgement deadline ends this wait; disposing a view stops unsent asks.
 * @template T
 * @param {(signal: AbortSignal) => Promise<T>} send
 * @returns {Promise<T>}
 */
export function acknowledge(send) {
  const signal = AbortSignal.timeout(VISIBLE_METADATA_TIMEOUT_MS);
  return waitForSignal(send(signal), signal);
}
