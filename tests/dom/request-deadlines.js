// Let a session expire a production request at a particular response boundary.
function manualDeadlines() {
  const deadlines = [];
  return {
    signals: {
      any: (signals) => AbortSignal.any(signals),
      timeout() {
        const controller = new AbortController();
        deadlines.push(controller);
        return controller.signal;
      },
    },
    expireLast() {
      deadlines.at(-1).abort(new DOMException("Request timed out", "TimeoutError"));
    },
  };
}

module.exports = { manualDeadlines };
