// What the document has read of changed files' rendered views (`GET github/pull-rendered-diff`
// and its kind), so a view asked for ahead of the reader is the one the tab then draws.
//
// A tab draws its first screen's Markdown from these answers, and a page asks for that first
// screen while the reader is on another tab (`prefetchMarkdown` in index.js). The route keeps
// each file's projection, but answers `no-store`, and before this keep every mount of Docs or
// Changes asked for each first-screen file again: measured 2026-11-30 in headless Chrome on
// this repository's pull request 974 at a load average of 90, Docs read its three documents
// after the press, 4 to 19 ms each one after another, and showed its spinner from 71 to
// 166 ms, though the page had asked for the same files in Concise; a second visit, its
// comparison kept, read them again.
//
// An answer is kept under its exact ask, the route's parameters but `prefetch`, which only
// says that no reader waits for it. Those parameters name the pull request, both commits, the
// store, the file, and the view, so an answer kept under them is the answer for as long as
// the page is: a page of another build is a reload, which empties the keep. Only an answer
// that is ready is kept; a refusal can be one the route asks again later (`_STOPPED_TTL_S`
// there), and is asked again here too.
//
// A request is shared by everyone who asks for the same key while it is on its way, and runs
// to its end even when they have all gone: it is one file's answer, which the route bounds,
// and the next asker finds it kept. An asker's own signal ends only its own wait.

/** @typedef {{payload: unknown, chars: number}} KeptAnswer */

// Characters of answer JSON the keep holds, least recently used out first: the route's own
// bound on what it keeps (`_MAX_KEPT_BYTES` in pull_rendered_diff.py, four answers at its
// largest), where the 434 Markdown pairs of this repository's history answer at most 120 KiB.
// The parsed answer holds about its JSON length again in the heap (`KEPT_COMPARISON_CHARS` in
// comparison-prefetch.js measured 0.97 to 1.66 times), so this is at most about 14 MiB.
export const KEPT_RENDERED_CHARS = 8 * 1024 * 1024;
// An answer larger than this is handed on and not kept, so one cannot push out every other.
export const KEPT_RENDERED_ENTRY_CHARS = KEPT_RENDERED_CHARS / 4;

/**
 * The key an ask is kept under: its parameters in order, without `prefetch`.
 *
 * @param {string} plugin
 * @param {string} hook
 * @param {Record<string, string>} params
 */
export function renderedKey(plugin, hook, params) {
  const named = Object.entries(params)
    .filter(([name, value]) => name !== "prefetch" && value !== undefined)
    .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
  return `${plugin}/${hook}?${new URLSearchParams(named).toString()}`;
}

/** Whether *payload* is an answer to keep: a projection that is ready. @param {unknown} payload */
export function isReadyAnswer(payload) {
  return (
    payload !== null &&
    typeof payload === "object" &&
    /** @type {{status?: unknown}} */ (payload).status === "ready"
  );
}

/**
 * @param {{maxChars?: number, entryChars?: number, measure?: (payload: unknown) => number}} [options]
 */
export function createRenderedKeep(options = {}) {
  const maxChars = options.maxChars ?? KEPT_RENDERED_CHARS;
  const entryChars = options.entryChars ?? KEPT_RENDERED_ENTRY_CHARS;
  const measure = options.measure ?? ((payload) => JSON.stringify(payload)?.length ?? 0);
  /** @type {Map<string, KeptAnswer>} */
  const kept = new Map();
  /** @type {Map<string, Promise<unknown>>} */
  const pending = new Map();
  let chars = 0;
  let generation = 0;

  /** @param {string} key @param {unknown} payload */
  function keep(key, payload) {
    let size;
    try {
      size = measure(payload);
    } catch {
      return;
    }
    const previous = kept.get(key);
    if (previous !== undefined) {
      kept.delete(key);
      chars -= previous.chars;
    }
    if (size > entryChars) {
      return;
    }
    kept.set(key, { payload, chars: size });
    chars += size;
    for (const [oldest, entry] of kept) {
      if (chars <= maxChars) {
        break;
      }
      kept.delete(oldest);
      chars -= entry.chars;
    }
  }

  /**
   * This asker's wait on *promise*, which ends early when *signal* aborts.
   *
   * @param {Promise<unknown>} promise
   * @param {AbortSignal | undefined} signal
   * @returns {Promise<unknown>}
   */
  function wait(promise, signal) {
    if (signal === undefined) {
      return promise;
    }
    if (signal.aborted) {
      return Promise.reject(
        new DOMException("The rendered file is no longer wanted.", "AbortError"),
      );
    }
    return new Promise((resolve, reject) => {
      const leave = () =>
        reject(new DOMException("The rendered file is no longer wanted.", "AbortError"));
      signal.addEventListener("abort", leave, { once: true });
      promise.then(
        (payload) => {
          signal.removeEventListener("abort", leave);
          resolve(payload);
        },
        (error) => {
          signal.removeEventListener("abort", leave);
          reject(error);
        },
      );
    });
  }

  return Object.freeze({
    /**
     * The kept answer, the request on its way, or *load*'s, kept when it is ready.
     *
     * @param {string} key
     * @param {() => Promise<unknown>} load
     * @param {AbortSignal} [signal]
     * @returns {Promise<unknown>}
     */
    read(key, load, signal) {
      const held = kept.get(key);
      if (held !== undefined) {
        kept.delete(key);
        kept.set(key, held);
        return Promise.resolve(held.payload);
      }
      let promise = pending.get(key);
      if (promise === undefined) {
        const asked = generation;
        const fresh = load().then(
          (payload) => {
            pending.delete(key);
            if (asked === generation && isReadyAnswer(payload)) {
              keep(key, payload);
            }
            return payload;
          },
          (error) => {
            pending.delete(key);
            throw error;
          },
        );
        // Every asker handles its own rejection; this marks the shared one handled.
        fresh.catch(() => {});
        pending.set(key, fresh);
        promise = fresh;
      }
      return wait(promise, signal);
    },
    /** Forget everything; an answer on its way is not kept. */
    clear() {
      generation += 1;
      kept.clear();
      pending.clear();
      chars = 0;
    },
    snapshot: () => ({ kept: [...kept.keys()], chars, pending: [...pending.keys()] }),
  });
}

/** The document's keep, which every diff on the page shares. */
export const documentRendered = createRenderedKeep();
