// Shared, safe request error classification for browser surfaces.

(() => {
  class RequestError extends Error {
    /**
     * @param {string} message
     * @param {{status?: number, operation?: string, cause?: unknown}} [options]
     */
    constructor(message, options = {}) {
      super(message, options.cause === undefined ? undefined : { cause: options.cause });
      this.name = "RequestError";
      this.status = options.status ?? 0;
      this.operation = options.operation ?? "request";
    }
  }

  /** @param {unknown} error */
  function isAbortError(error) {
    return Boolean(
      error &&
        typeof error === "object" &&
        "name" in error &&
        /** @type {{name?: unknown}} */ (error).name === "AbortError",
    );
  }

  /** @param {unknown} error */
  function classifyRequestError(error) {
    const status = error instanceof RequestError ? error.status : 0;
    const retryable =
      status === 0 || status === 408 || status === 425 || status === 429 || status >= 500;
    return Object.freeze({
      message:
        error instanceof RequestError ? error.message : "The request could not be completed.",
      retryable,
    });
  }

  /**
   * @template T
   * @param {Promise<T>} promise
   * @param {{current?: {resolve(value: T): void; reject(error: unknown): void}}} observer
   */
  function forwardSettlement(promise, observer) {
    promise.then(
      (value) => observer.current?.resolve(value),
      (error) => observer.current?.reject(error),
    );
  }

  /**
   * @template T
   * @param {Promise<T>} promise
   * @param {AbortSignal} signal
   * @returns {Promise<T>}
   */
  function waitForSignal(promise, signal) {
    /** @type {{current?: {resolve(value: T): void; reject(error: unknown): void}}} */
    const observer = {};
    const abort = () => observer.current?.reject(signal.reason);
    const result = new Promise((resolve, reject) => {
      observer.current = { resolve, reject };
      if (signal.aborted) {
        abort();
      } else {
        signal.addEventListener("abort", abort, { once: true });
      }
    });
    // An abandoned promise retains only the emptied observer and can still reject.
    forwardSettlement(promise, observer);
    return result.finally(() => {
      delete observer.current;
      signal.removeEventListener("abort", abort);
    });
  }

  /**
   * Decode the response inside start so the deadline covers the body.
   * @template T
   * @param {(signal: AbortSignal) => Promise<T>} start
   * @param {{owner?: AbortSignal, timeoutMs: number}} options
   * @returns {Promise<T>}
   */
  async function withRequestDeadline(start, { owner, timeoutMs }) {
    owner?.throwIfAborted();
    const deadline = AbortSignal.timeout(timeoutMs);
    const signal = owner ? AbortSignal.any([owner, deadline]) : deadline;
    return waitForSignal(start(signal), signal);
  }

  window.MetabrowserRequestErrors = Object.freeze({
    waitForSignal,
    withRequestDeadline,
    RequestError,
    classifyRequestError,
    isAbortError,
  });
})();
