(() => {
  'use strict';
  if (Object.hasOwn(globalThis, '__behaviorClock')) throw Error('duplicate document clock injection');
  const pageDocument = document, pagePerformance = performance;
  const token = crypto.randomUUID(), origin = performance.timeOrigin, injectedAt = performance.now();
  const markName = `behavior-document-${token}`;
  performance.mark(markName);
  const exits = [];
  for (const event of ['pagehide', 'popstate', 'hashchange']) {
    addEventListener(event, () => { if (exits.length < 8) exits.push({event, at_ms: performance.now()}); });
  }
  const snapshot = () => ({
    token, sampled_time_origin: origin, fresh_time_origin: performance.timeOrigin,
    injected_at_ms: injectedAt, at_ms: performance.now(), page_url: location.href,
    same_document: document === pageDocument, same_performance: performance === pagePerformance,
    visibility: document.visibilityState, exits: exits.slice(),
    marker: performance.getEntriesByName(markName, 'mark').map(x => ({name: x.name, start_ms: x.startTime})),
    navigation: performance.getEntriesByType('navigation').map(x => ({name: x.name, start_ms: x.startTime, type: x.type})),
  });
  Object.defineProperty(globalThis, '__behaviorClock', {
    value: Object.freeze({snapshot}), configurable: false, writable: false,
  });
})();
