(() => {
  'use strict';
  if (Object.hasOwn(globalThis, '__binaryLayoutClock')) throw Error('duplicate document clock injection');
  const pageDocument = document, pagePerformance = performance;
  const token = crypto.randomUUID(), origin = performance.timeOrigin, injectedAt = performance.now();
  const markName = `binary-layout-document-${token}`;
  performance.mark(markName);
  const exits = [],visibility_events=[];let hidden_seen=document.visibilityState!=='visible',visibility_overflow=0;
  document.addEventListener('visibilitychange',()=>{const visibility=document.visibilityState;if(visibility!=='visible')hidden_seen=true;if(visibility_events.length<16)visibility_events.push({visibility,at_ms:performance.now()});else visibility_overflow++;});
  for (const event of ['pagehide', 'popstate', 'hashchange']) {
    addEventListener(event, () => { if (exits.length < 8) exits.push({event, at_ms: performance.now()}); });
  }
  const snapshot = () => ({
    token, sampled_time_origin: origin, fresh_time_origin: performance.timeOrigin,
    injected_at_ms: injectedAt, at_ms: performance.now(), page_url: location.href,
    same_document: document === pageDocument, same_performance: performance === pagePerformance,
    visibility: document.visibilityState,hidden_seen,visibility_overflow,visibility_events:visibility_events.slice(),exits: exits.slice(),
    marker: performance.getEntriesByName(markName, 'mark').map(x => ({name: x.name, start_ms: x.startTime})),
    navigation: performance.getEntriesByType('navigation').map(x => ({name: x.name, start_ms: x.startTime, type: x.type})),
  });
  Object.defineProperty(globalThis, '__binaryLayoutClock', {
    value: Object.freeze({snapshot,origin}), configurable: false, writable: false,
  });
})();
