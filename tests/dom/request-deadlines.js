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

module.exports = { manualDeadlines };
