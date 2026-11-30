// The retry an inventory answer asks for (docs/project/architecture/arch-browser-shell.md,
// "Inventory Retry").
//
// A route that reads the inventory answers 503 when it could not answer now: no single
// version of the inventory could give the answer, its provider failed or is being
// replaced, or the inventory is unavailable, as a root left failed is until the server
// probes it again and a closed inventory is for good. The body's `code` starts with
// `inventory_`, its `error` is a sentence for the reader, and `Retry-After` says how long
// to wait when asking again can help; an answer nothing will change has none
// (src/metabrowser/inventory_moved.py, and the handler server.py registers).
// `fetchInventory` in plugin-sdk.js, the `fetch` the shell's and the SDK's inventory reads
// go through (the doc above names the two loops that keep their own pacing), hands such an
// answer to `follow` here, which waits as long as the server says, no longer than
// INVENTORY_RETRY_MAX_WAIT_MS, and asks again, at most INVENTORY_RETRY_MAX_ATTEMPTS times.
// An answer without Retry-After, or the last one, is the request's answer, as `fetch` would
// have given it, and `failureHtml` draws the Files panel's failure from its sentence.
//
// The request's own signal, and the retry's when its caller gives one, end the retries:
// the wait's timer is cleared, its status is taken down, and the request rejects as an
// aborted `fetch` does. A view that is replaced or disposed aborts one of them.
//
// On demand, as the `inventory-retry` bundle in server.py, not a startup script: a page
// fetches it at its first such answer, which is rare, and the retry then waits as long as
// the server asks, a second for a moved version (`INVENTORY_RETRY_AFTER_S`), so the fetch
// of this file adds little to a request that waits anyway. The startup code that hands the
// answer over is the hook in plugin-sdk.js and its callers' few lines.

(() => {
  if (window.MetabrowserInventoryRetry) {
    return;
  }

  /**
   * How many times one request is asked again before its last answer stands.
   *
   * Not measured: chosen to outlast the causes the server names. A moved version settles
   * within a retry or two of its one-second hint (`INVENTORY_RETRY_AFTER_S` in
   * inventory_moved.py), and the coordinator's supervisor replaces a failed provider within
   * `RECOVERY_ATTEMPT_DELAYS_S` (inventory_engine/coordinator.py) plus each reopen, a few
   * seconds in all. Past that, the condition is not passing, and the reader is told.
   */
  const INVENTORY_RETRY_MAX_ATTEMPTS = 5;

  /**
   * The longest one wait, whatever `Retry-After` says.
   *
   * Not measured: a bound on how long a page sleeps on one hint, so a far-off re-probe, or
   * a hint written in error, never leaves the reader waiting on a request nothing is
   * making. A server that still cannot answer says how much longer in its next answer.
   */
  const INVENTORY_RETRY_MAX_WAIT_MS = 30_000;

  const CODE_PREFIX = "inventory_";
  // A root left failed, which the server probes again after the wait it gives, or a closed
  // inventory, whose answer has no wait and stands.
  const UNAVAILABLE_CODE = "inventory_unavailable";
  // The sentence for an answer whose body carries none.
  const FALLBACK_SENTENCE = "Could not read the folder’s index.";

  /**
   * What an inventory answer asks of its reader.
   * @typedef {{ code: string, sentence: string, waitMs: number | null }} InventoryAnswer
   */
  /**
   * What the policy decides for one answer: wait and ask again, showing `status` while it
   * waits (none when null), or stop.
   * @typedef {{ action: "wait", attempt: number, waitMs: number, status: string | null }
   *   | { action: "stop", reason: "no-retry-after" | "attempts-used", attempts: number }} RetryDecision
   */

  /**
   * `Retry-After` in milliseconds, or null when there is none. Only delta-seconds are
   * read: the server sends nothing else, and sends none exactly when the body's
   * `retry_after_s` is null (`InventoryOutcome.headers` in inventory_moved.py).
   * @param {string | null} value
   * @returns {number | null}
   */
  function retryAfterMs(value) {
    const text = value?.trim() ?? "";
    return /^\d+$/.test(text) ? Number(text) * 1000 : null;
  }

  /**
   * The server's sentence, ending as a sentence does.
   * @param {unknown} text
   */
  function sentenceOf(text) {
    const sentence = typeof text === "string" ? text.trim() : "";
    if (!sentence) {
      return FALLBACK_SENTENCE;
    }
    return /[.!?…]$/.test(sentence) ? sentence : `${sentence}.`;
  }

  /**
   * The inventory's retryable answer in *response*, or null for any other answer.
   * @param {Response} response
   * @returns {Promise<InventoryAnswer | null>}
   */
  async function readAnswer(response) {
    if (response.status !== 503) {
      return null;
    }
    /** @type {unknown} */
    let body;
    try {
      body = await response.clone().json();
    } catch {
      return null;
    }
    const fields = /** @type {{ code?: unknown, error?: unknown } | null} */ (
      body && typeof body === "object" ? body : null
    );
    const code = fields?.code;
    if (typeof code !== "string" || !code.startsWith(CODE_PREFIX)) {
      return null;
    }
    return {
      code,
      sentence: sentenceOf(fields?.error),
      waitMs: retryAfterMs(response.headers.get("Retry-After")),
    };
  }

  /**
   * What the reader is told while a request waits to ask again, or null for nothing.
   *
   * A moved version or a provider being replaced usually answers at the first retry, so
   * its first wait says nothing, and only a second one, after a retry that did not answer,
   * says the index is busy. A root left failed waits for the server to probe it again,
   * which can be long, so it says so at once, and how long.
   *
   * @param {string} code
   * @param {number} waitMs
   * @param {number} attempt
   * @returns {string | null}
   */
  function retryStatus(code, waitMs, attempt) {
    if (code === UNAVAILABLE_CODE) {
      const seconds = Math.ceil(waitMs / 1000);
      return seconds > 0
        ? `The folder’s index is unavailable; retrying in ${seconds} s…`
        : "The folder’s index is unavailable; retrying…";
    }
    return attempt > 1 ? "The folder’s index is busy; retrying…" : null;
  }

  /**
   * One request's retries: given each inventory answer in turn, whether to wait and ask
   * again, how long, and what to tell the reader meanwhile, or to let the answer stand.
   *
   * @returns {{ next(answer: InventoryAnswer): RetryDecision }}
   */
  function createRetryPolicy() {
    let retries = 0;
    return {
      next(answer) {
        if (answer.waitMs === null) {
          return { action: "stop", reason: "no-retry-after", attempts: retries };
        }
        if (retries >= INVENTORY_RETRY_MAX_ATTEMPTS) {
          return { action: "stop", reason: "attempts-used", attempts: retries };
        }
        retries += 1;
        const waitMs = Math.min(answer.waitMs, INVENTORY_RETRY_MAX_WAIT_MS);
        return {
          action: "wait",
          attempt: retries,
          waitMs,
          status: retryStatus(answer.code, waitMs, retries),
        };
      },
    };
  }

  // The status line each host shows: one note, which the latest of its waiting requests
  // writes, taken down when the last of them ends.
  /** @type {WeakMap<Element, { note: HTMLElement | null, lines: Map<object, string> }>} */
  const boards = new WeakMap();

  /**
   * A writer of one request's line on *host*'s status note; null takes the line down.
   * @param {Element | null | undefined} host
   * @returns {(text: string | null) => void}
   */
  function statusLine(host) {
    if (!host) {
      return () => {};
    }
    const key = {};
    return (text) => {
      let board = boards.get(host);
      if (!board) {
        board = { note: null, lines: new Map() };
        boards.set(host, board);
      }
      board.lines.delete(key);
      if (text) {
        board.lines.set(key, text);
      }
      const shown = [...board.lines.values()].pop();
      if (!shown) {
        board.note?.remove();
        board.note = null;
        return;
      }
      if (!board.note) {
        // A remark on the list's metadata, as the Recent panel's out-of-date line is
        // (`.nav-metadata-note`, styles.css): it changes nothing on screen but itself.
        board.note = host.ownerDocument.createElement("div");
        board.note.className = "inventory-retry-note nav-metadata nav-metadata-note";
        board.note.setAttribute("role", "status");
      }
      if (!board.note.isConnected) {
        host.append(board.note);
      }
      if (board.note.textContent !== shown) {
        board.note.textContent = shown;
      }
    };
  }

  function cancelled() {
    return new DOMException("The retry was cancelled.", "AbortError");
  }

  /**
   * Wait *ms*, or reject as an aborted fetch does when one of *signals* aborts first.
   * @param {number} ms
   * @param {AbortSignal[]} signals
   * @returns {Promise<void>}
   */
  function wait(ms, signals) {
    return new Promise((resolve, reject) => {
      const release = () => {
        for (const signal of signals) {
          signal.removeEventListener("abort", stop);
        }
      };
      const stop = () => {
        window.clearTimeout(timer);
        release();
        reject(cancelled());
      };
      const timer = window.setTimeout(() => {
        release();
        resolve();
      }, ms);
      for (const signal of signals) {
        signal.addEventListener("abort", stop, { once: true });
      }
    });
  }

  // The sentence of each answer that ended its retries, for the surface that shows it.
  /** @type {WeakMap<object, string>} */
  const sentences = new WeakMap();

  /**
   * Follow *first*, the answer to `fetch(url, init)`, through the retries an inventory
   * answer asks for, and resolve the answer that stands: one that is not the inventory's
   * retryable answer, or the last that is.
   *
   * @param {Response} first
   * @param {string} url
   * @param {RequestInit | undefined} init Its `signal` ends the retries as it ends the
   *   request.
   * @param {MetabrowserInventoryRetryOptions} [retry] `signal` ends the retries alone, as
   *   a newer request for the same view does; `host` shows their status.
   * @returns {Promise<Response>}
   */
  async function follow(first, url, init, retry = {}) {
    const signals = [init?.signal, retry.signal].filter(
      /** @returns {s is AbortSignal} */ (s) => Boolean(s),
    );
    const show = statusLine(retry.host);
    const policy = createRetryPolicy();
    let response = first;
    try {
      for (;;) {
        if (signals.some((s) => s.aborted)) {
          throw cancelled();
        }
        const answer = await readAnswer(response);
        if (!answer) {
          return response;
        }
        const decision = policy.next(answer);
        if (decision.action === "stop") {
          console.warn(
            `inventory retry: ${answer.code} stands after ${decision.attempts} retries (${decision.reason})`,
          );
          sentences.set(response, answer.sentence);
          return response;
        }
        show(decision.status);
        await wait(decision.waitMs, signals);
        response = await fetch(url, init);
      }
    } finally {
      show(null);
    }
  }

  /**
   * The Files panel's failure for *answer*, one whose retries ended: the server's sentence
   * and the one remedy, in the box the panel's failures use (failTree in app.js). Null for
   * any other value, which the panel's own failure describes.
   * @param {unknown} answer
   * @returns {string | null}
   */
  function failureHtml(answer) {
    const sentence = answer && typeof answer === "object" ? sentences.get(answer) : undefined;
    if (!sentence) {
      return null;
    }
    const box = document.createElement("div");
    box.className = "preview-empty";
    box.setAttribute("role", "alert");
    box.textContent = `${sentence} Reload the page to try again.`;
    return box.outerHTML;
  }

  window.MetabrowserInventoryRetry = Object.freeze({
    limits: Object.freeze({
      maxAttempts: INVENTORY_RETRY_MAX_ATTEMPTS,
      maxWaitMs: INVENTORY_RETRY_MAX_WAIT_MS,
    }),
    createRetryPolicy,
    failureHtml,
    follow,
  });
})();
