// Let a session expire a production request at a particular response boundary.
function manualDeadlines() {
  const deadlines = [];
  return {
    signals: class extends AbortSignal {
      static any(signals) {
        return AbortSignal.any(signals);
      }
      static timeout() {
        const controller = new AbortController();
        deadlines.push(controller);
        return controller.signal;
      }
    },
    expireLast() {
      deadlines.at(-1).abort(new DOMException("Request timed out", "TimeoutError"));
    },
    /** Every deadline given so far passes: a request already answered is not listening. */
    expireAll() {
      for (const deadline of deadlines.splice(0)) {
        deadline.abort(new DOMException("Request timed out", "TimeoutError"));
      }
    },
  };
}

/**
 * Request deadlines armed on a session's recorded clock (`createClock` in
 * github-refresh-recorded-server.js), so a story passes one by moving the clock.
 *
 * `lengths` is every length a request was given, and `bounds` tells whether a request's
 * signal ends at one.
 */
function clockDeadlines(clock) {
  /** @type {Set<number>} */
  const lengths = new Set();
  /** @type {WeakSet<AbortSignal>} the signals a deadline ends */
  const bounded = new WeakSet();
  return {
    lengths: () => [...lengths],
    bounds: (signal) => bounded.has(signal),
    signals: class extends AbortSignal {
      static any(signals) {
        const any = AbortSignal.any(signals);
        if (signals.some((signal) => bounded.has(signal))) {
          bounded.add(any);
        }
        return any;
      }
      static timeout(ms) {
        lengths.add(ms);
        const controller = new AbortController();
        bounded.add(controller.signal);
        clock.after(ms, () =>
          controller.abort(new DOMException("signal timed out", "TimeoutError")),
        );
        return controller.signal;
      }
    },
  };
}

module.exports = { clockDeadlines, manualDeadlines };
