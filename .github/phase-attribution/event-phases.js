// Diagnostic only: retain Event Timing phases without changing the product profiler.
(() => {
  const capacity = 1024;
  const sentinelId = "metabrowser-performance-input-sentinel";
  const entries = [];
  let seen = 0;
  let trustedClicks = 0;
  let firstClickMs = null;
  let lastClickMs = null;
  let everHidden = document.visibilityState !== "visible";
  const visibility = () => { everHidden ||= document.visibilityState !== "visible"; };
  const click = (event) => {
    if (!event.isTrusted || event.target?.id !== sentinelId) return;
    const now = performance.now();
    firstClickMs ??= now;
    lastClickMs = now;
    trustedClicks += 1;
  };
  const append = (batch) => {
    for (const entry of batch) {
      if (!(entry.interactionId > 0)) continue;
      seen += 1;
      if (entries.length >= capacity) continue;
      entries.push({
        interaction_id: entry.interactionId,
        name: entry.name,
        target_id: entry.target?.id ?? null,
        start_ms: entry.startTime,
        processing_start_ms: entry.processingStart,
        processing_end_ms: entry.processingEnd,
        duration_ms: entry.duration,
      });
    }
  };
  const observer = new PerformanceObserver((list) => append(list.getEntries()));
  observer.observe({ type: "event", buffered: true, durationThreshold: 16 });
  document.addEventListener("click", click, true);
  document.addEventListener("visibilitychange", visibility);
  globalThis.__phaseAttribution = {
    finish() {
      append(observer.takeRecords());
      observer.disconnect();
      document.removeEventListener("click", click, true);
      document.removeEventListener("visibilitychange", visibility);
      return {
        capacity,
        event_entries_seen: seen,
        event_entries_retained: entries.length,
        dropped: seen - entries.length,
        trusted_clicks: trustedClicks,
        first_click_ms: firstClickMs,
        last_click_ms: lastClickMs,
        finished_ms: performance.now(),
        ever_hidden: everHidden,
        entries,
      };
    },
  };
})();
