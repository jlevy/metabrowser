// Isolated diagnostic observer. No polling; export and hashing happen after timed work.
(() => {
  const config = globalThis.__mbTaskConfig;
  if (!config || !["bare", "mount", "app"].includes(config.condition)) return;
  const cap = 128, events = [], groups = new Map();
  let dropped = 0, payload = null, closed = false;
  const mark = (label, at = performance.now(), detail = undefined) => {
    if (closed) return;
    if (events.length < cap) events.push({label, at_ms: at, ...(detail ?? {})}); else dropped++;
  };
  globalThis.__mbTaskMark = mark;
  globalThis.__mbTaskAsset = (name, edge, url) => mark(`asset.${name}.${edge}`, performance.now(), {url});
  globalThis.__mbTaskPayload = value => { payload = value; };
  const names = ["view-composition", "plugin-sdk-views", "view-header"];
  const loaded = event => {
    const src = event.detail?.src;
    if (typeof src !== "string") return;
    const pathname = new URL(src, location.href).pathname;
    const name = names.find(n => pathname === `/static/${n}.js`);
    if (name) globalThis.__mbTaskAsset(name, "load", new URL(src, location.href).href);
  };
  addEventListener("metabrowser:optional-asset-loaded", loaded);
  // Allocate channels before the marked rAF callbacks, identically in every condition.
  for (const name of ["pre", "post"]) {
    let resolve;
    const done = new Promise(r => { resolve = r; });
    const channel = new MessageChannel();
    const group = {name, done, resolve, channel, started: false, seen: new Set()};
    channel.port1.onmessage = () => lane(group, "message");
    groups.set(name, group);
  }
  function lane(group, name) {
    if (group.seen.has(name)) { dropped++; return; }
    group.seen.add(name);
    mark(`task.${group.name}.${name}`);
    if (name === "message") { group.channel.port1.close(); group.channel.port2.close(); }
    if (group.seen.size === 3) group.resolve();
  }
  globalThis.__mbTaskRaf = (name, usesStockTimer = false) => {
    const group = groups.get(name);
    if (!group || group.started) return;
    group.started = true;
    mark(`task.${name}.raf`);
    Promise.resolve().then(() => lane(group, "microtask"));
    group.channel.port2.postMessage(0);
    if (!usesStockTimer) setTimeout(() => lane(group, "timer"), 0);
  };
  globalThis.__mbTaskTimer = name => {
    const group = groups.get(name);
    if (group?.started && !group.seen.has("timer")) lane(group, "timer");
  };
  requestAnimationFrame(() => globalThis.__mbTaskRaf("pre"));
  const resource = entry => ({name: entry.name, initiator_type: entry.initiatorType,
    start_ms: entry.startTime, response_start_ms: entry.responseStart, response_end_ms: entry.responseEnd,
    encoded_bytes: entry.encodedBodySize, decoded_bytes: entry.decodedBodySize});
  const digest = async text => Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text))))
    .map(x => x.toString(16).padStart(2, "0")).join("");
  globalThis.__mbTaskFinish = async () => {
    let deadline;
    await Promise.race([
      Promise.all([...groups.values()].map(g => g.done)),
      new Promise((_, reject) => { deadline = setTimeout(() => reject(Error("task observer incomplete after timed work")), 10000); }),
    ]).finally(() => clearTimeout(deadline));
    closed = true;
    removeEventListener("metabrowser:optional-asset-loaded", loaded);
    const resources = performance.getEntriesByType("resource");
    const file = resources.filter(entry => {
      const url = new URL(entry.name);
      return url.origin === location.origin && url.pathname === "/api/file" && url.searchParams.get("path") === "minified-2mib.txt";
    });
    const assets = resources.filter(entry => names.some(name => new URL(entry.name).pathname === `/static/${name}.js`));
    if (!payload || typeof payload.content !== "string") throw Error("exact file payload not retained");
    let loadedDom = null;
    if (config.condition === "app") {
      const codes = document.querySelectorAll(".metabrowser-source-host pre.code-block > code");
      const text = codes.length === 1 ? Array.from(codes[0].childNodes)
        .filter(node => node.nodeType === 3).map(node => node.textContent ?? "").join("") : "";
      loadedDom = {matches:codes.length,own_text_chars:text.length,own_text_sha256:await digest(text),own_text_equals_payload:text===payload.content};
    }
    return {schema: "native-source-task-receipt/v1", condition: config.condition, slot: config.slot,
      asset_order: globalThis.__mbAssetOrderFinish(),
      time_origin_ms: performance.timeOrigin, page_url: location.href, page_origin: location.origin, events, dropped,
      requests: file.slice(0, 8).map(resource), request_count: file.length,
      assets: assets.slice(0, 16).map(resource), asset_count: assets.length,
      loaded_dom: loadedDom,
      payload: {content_chars: payload.content.length, content_utf8_bytes: new TextEncoder().encode(payload.content).length,
        content_sha256: await digest(payload.content), canonical_json_sha256: await digest(JSON.stringify(payload))},
      identity_note: "canonical parsed JSON hash, not a retained prior wire digest; original wire count checked independently"};
  };
})();
