// Browserless session: SDK progressive tally primitives (`formatIndexProgressText`,
// `createTallyProgress`, and `fetchPluginDataStream` in static/plugin-sdk-views.js).
//
// Runs the production plugin SDK in Node without a browser and verifies:
// - `createTallyProgress` mounts one persistent `.mb-delayed-loading` wrapper at t = 0
//   and upgrades Tier 1 -> Tier 2 in place without detaching or resetting delay.
// - `formatIndexProgressText` handles `count = 0 && total > 0`, multi-phase unit/verb
//   transitions, explicit empty `verb: ""` with no trailing space, and optional `detail`.
// - `fetchPluginDataStream` negotiates plain JSON and chunked NDJSON (split UTF-8 lines,
//   RAF-coalesced progress, non-coalesced batches, mid-stream error frames, pre-stream
//   HTTP errors, AbortSignal cancellation, truncated EOF, and non-streaming text fallback).

const assert = require("node:assert/strict");
const { FakeElement } = require("./pulls-test-dom.js");
const { createSdkSandbox } = require("./sdk-sandbox.js");

// Normalize VM-realm JSON objects to the host realm before strict deep comparisons.
const plain = (value) => JSON.parse(JSON.stringify(value));

class TrackedElement extends FakeElement {
  constructor(tag) {
    super(tag);
    this.delayedAddCount = 0;
    this.delayedRemoveCount = 0;
  }
  get classList() {
    const base = super.classList;
    const self = this;
    return {
      add(...names) {
        for (const name of names) {
          if (name === "mb-delayed-loading") {
            self.delayedAddCount += 1;
          }
        }
        base.add(...names);
      },
      remove(...names) {
        for (const name of names) {
          if (name === "mb-delayed-loading") {
            self.delayedRemoveCount += 1;
          }
        }
        base.remove(...names);
      },
      contains: (name) => base.contains(name),
      toggle: (name, on) => base.toggle(name, on),
    };
  }
  querySelector(selector) {
    const className = selector.startsWith(".") ? selector.slice(1) : "";
    const visit = (node) => {
      for (const child of node.childNodes ?? []) {
        if (child instanceof FakeElement) {
          if (className && child.classes.has(className)) {
            return child;
          }
          const nested = visit(child);
          if (nested) {
            return nested;
          }
        }
      }
      return null;
    };
    return visit(this);
  }
}

function makeDoc() {
  const doc = {
    documentElement: new TrackedElement("html"),
    head: new TrackedElement("head"),
    body: new TrackedElement("body"),
    createElement: (tag) => new TrackedElement(tag),
  };
  return doc;
}

function makeHeaders(entries) {
  const lower = new Map(Object.entries(entries).map(([k, v]) => [k.toLowerCase(), v]));
  return {
    get(name) {
      return lower.get(String(name).toLowerCase()) ?? null;
    },
  };
}

function makeChunkedBody(chunks, { onCancel, hangAfter } = {}) {
  let index = 0;
  let cancelled = false;
  let releaseLockCalled = false;
  return {
    get cancelled() {
      return cancelled;
    },
    get releaseLockCalled() {
      return releaseLockCalled;
    },
    getReader() {
      return {
        read() {
          if (cancelled) {
            return Promise.resolve({ done: true, value: undefined });
          }
          if (typeof hangAfter === "number" && index >= hangAfter) {
            return new Promise(() => {});
          }
          if (index >= chunks.length) {
            return Promise.resolve({ done: true, value: undefined });
          }
          const value = chunks[index];
          index += 1;
          return Promise.resolve({ done: false, value });
        },
        cancel() {
          cancelled = true;
          onCancel?.();
          return Promise.resolve();
        },
        releaseLock() {
          releaseLockCalled = true;
        },
      };
    },
  };
}

function exerciseTallyProgress(mb, doc) {
  const host = doc.createElement("div");
  doc.body.append(host);

  const tally = mb.createTallyProgress(host, {
    kind: "missing",
    label: "Scanning commits",
    doc,
  });
  const wrapper = tally.element;
  assert.equal(wrapper.parentNode, host, "wrapper mounted into host at t = 0");
  assert.equal(wrapper.getAttribute("role"), "status");
  assert.equal(wrapper.getAttribute("aria-live"), "polite");
  assert.equal(wrapper.getAttribute("aria-label"), "Scanning commits");
  assert.equal(wrapper.classList.contains("mb-delayed-loading"), true);
  assert.equal(wrapper.classList.contains("mb-loading-block"), true);
  assert.equal(wrapper.textContent, "", "Tier 1 emits zero visible prose");
  assert.equal(wrapper.firstElementChild.className, "recent-loading");
  assert.equal(wrapper.firstElementChild.getAttribute("aria-hidden"), "true");

  // Empty progress keeps Tier 1 and updates aria-label.
  tally.update({ label: "Preparing commit log", count: null, unit: "commit" });
  assert.equal(wrapper.classList.contains("mb-loading-block"), true);
  assert.equal(wrapper.getAttribute("aria-label"), "Preparing commit log");
  assert.equal(wrapper.textContent, "");

  // Tier 1 -> Tier 2 upgrade with count = 0 && total = 861.
  tally.update({
    count: 0,
    total: 861,
    unit: "commit",
    showUnit: true,
    verb: "scanned",
  });
  assert.equal(tally.element, wrapper, "outer wrapper identity preserved");
  assert.equal(wrapper.parentNode, host, "outer wrapper never detached");
  assert.equal(wrapper.delayedAddCount, 1, ".mb-delayed-loading added once at mount");
  assert.equal(wrapper.delayedRemoveCount, 0, ".mb-delayed-loading never removed");
  assert.equal(wrapper.classList.contains("mb-delayed-loading"), true);
  assert.equal(wrapper.classList.contains("mb-loading-block"), false);
  assert.equal(wrapper.classList.contains("index-progress"), true);
  assert.equal(wrapper.getAttribute("aria-label"), null);

  const spinnerNode = wrapper.querySelector(".index-progress-spinner");
  const textNode = wrapper.querySelector(".index-progress-text");
  assert.ok(spinnerNode, "Tier 2 spinner mounted");
  assert.ok(textNode, "Tier 2 text mounted");
  const zeroOfTotal = textNode.textContent;
  assert.equal(zeroOfTotal, "0 of 861 commits scanned");

  // In-place count update keeps exact same spinner and text nodes.
  tally.update({
    count: 480,
    total: 861,
    unit: "commit",
    showUnit: true,
    verb: "scanned",
  });
  assert.equal(wrapper.querySelector(".index-progress-spinner"), spinnerNode);
  assert.equal(wrapper.querySelector(".index-progress-text"), textNode);
  const midCommits = textNode.textContent;
  assert.equal(midCommits, "480 of 861 commits scanned");

  // Phase change to files graphed keeps wrapper and inner nodes in place.
  tally.update({
    count: 1240,
    total: 2110,
    unit: "file",
    showUnit: true,
    verb: "graphed",
  });
  assert.equal(wrapper.querySelector(".index-progress-spinner"), spinnerNode);
  assert.equal(wrapper.querySelector(".index-progress-text"), textNode);
  const phaseGraphed = textNode.textContent;
  assert.equal(phaseGraphed, "1,240 of 2,110 files graphed");

  // Approximate count-only branch.
  tally.update({ count: 1200, unit: "file", approximate: true, verb: "graphed" });
  const approxCount = textNode.textContent;
  assert.equal(approxCount, "~1,200 files graphed");

  // Explicit empty verb omits trailing space (total branch and count-only branch).
  tally.update({ count: 18, total: 50, unit: "record", showUnit: true, verb: "" });
  const emptyVerbTotal = textNode.textContent;
  assert.equal(emptyVerbTotal, "18 of 50 records");

  tally.update({ count: 18, unit: "record", verb: "" });
  const emptyVerbCountOnly = textNode.textContent;
  assert.equal(emptyVerbCountOnly, "18 records");

  // Optional detail count (plural, singular, and zero).
  tally.update({
    count: 1420,
    unit: "file",
    verb: "searched",
    detail: { count: 38, unit: "match", pluralUnit: "matches" },
  });
  const detailPlural = textNode.textContent;
  assert.equal(detailPlural, "1,420 files searched · 38 matches");

  tally.update({
    count: 1420,
    unit: "file",
    verb: "searched",
    detail: { count: 1, unit: "match", pluralUnit: "matches" },
  });
  const detailSingular = textNode.textContent;
  assert.equal(detailSingular, "1,420 files searched · 1 match");

  tally.update({
    count: 1420,
    unit: "file",
    verb: "searched",
    detail: { count: 0, unit: "match", pluralUnit: "matches" },
  });
  const detailZero = textNode.textContent;
  assert.equal(detailZero, "1,420 files searched · 0 matches");

  // Empty progress after Tier 2 hides text and restores aria-label without losing delay.
  tally.update({ label: "Waiting for next phase", count: null, unit: "file" });
  assert.equal(textNode.hidden, true);
  assert.equal(textNode.textContent, "");
  assert.equal(wrapper.getAttribute("aria-label"), "Waiting for next phase");
  assert.equal(wrapper.delayedAddCount, 1);
  assert.equal(wrapper.delayedRemoveCount, 0);

  // Dispose removes wrapper cleanly and makes subsequent updates no-ops.
  tally.dispose();
  assert.equal(wrapper.parentNode, null, "dispose detaches wrapper");
  assert.equal(host.childNodes.length, 0);
  tally.update({ count: 99, total: 100, unit: "file", showUnit: true, verb: "graphed" });
  assert.equal(wrapper.parentNode, null, "update after dispose stays detached");
  assert.equal(host.childNodes.length, 0);

  // Busy + delayed:false keeps the original Tier 1 spinner node across upgrade, and clear() detaches.
  const busyHost = doc.createElement("div");
  doc.body.append(busyHost);
  const busy = mb.createTallyProgress(busyHost, {
    kind: "busy",
    label: "Graphing files",
    delayed: false,
    doc,
  });
  const busyWrapper = busy.element;
  assert.equal(busyWrapper.classList.contains("mb-delayed-loading"), false);
  assert.equal(busyWrapper.classList.contains("mb-loading-mark"), true);
  const busySpinner = busyWrapper.firstElementChild;
  assert.equal(busySpinner.className, "index-progress-spinner");
  busy.update({ count: 5, total: 10, unit: "file", showUnit: true, verb: "graphed" });
  assert.equal(busyWrapper.querySelector(".index-progress-spinner"), busySpinner);
  assert.equal(
    busyWrapper.querySelector(".index-progress-text").textContent,
    "5 of 10 files graphed",
  );
  busy.clear();
  assert.equal(busyWrapper.parentNode, null, "clear detaches wrapper");
  busy.update({ count: 9, total: 10, unit: "file", showUnit: true, verb: "graphed" });
  assert.equal(busyWrapper.parentNode, null, "update after clear is a no-op");
  busy.dispose();

  // Shared renderIndexProgress uses the same upgraded formatIndexProgressText.
  const inline = doc.createElement("span");
  mb.renderIndexProgress(inline, {
    label: "Indexing records",
    count: 18,
    total: 50,
    unit: "record",
    showUnit: true,
    verb: "",
  });
  const renderIndexText = inline.querySelector(".index-progress-text").textContent;
  assert.equal(renderIndexText, "18 of 50 records");

  return {
    wrapper_identity_preserved: true,
    delayed_added_once_never_removed:
      wrapper.delayedAddCount === 1 && wrapper.delayedRemoveCount === 0,
    busy_spinner_reused: true,
    dispose_and_clear_noop_after: true,
    texts: {
      zero_of_total: zeroOfTotal,
      mid_commits: midCommits,
      phase_graphed: phaseGraphed,
      approx_count: approxCount,
      empty_verb_total: emptyVerbTotal,
      empty_verb_count_only: emptyVerbCountOnly,
      detail_plural: detailPlural,
      detail_singular: detailSingular,
      detail_zero: detailZero,
      render_index_progress: renderIndexText,
    },
  };
}

async function exerciseFetchStream() {
  const encoder = new TextEncoder();

  // Controlled RAF queue to prove coalescing and cancellation on settlement/error/abort.
  let nextRafId = 1;
  const rafCallbacks = new Map();
  let rafCancelled = 0;
  const flushRaf = () => {
    const entries = [...rafCallbacks.entries()];
    rafCallbacks.clear();
    for (const [, cb] of entries) {
      cb(16);
    }
  };

  let fetchImpl = () => Promise.reject(new Error("unconfigured fetch"));
  const doc = makeDoc();
  globalThis.document = doc;
  const sandbox = createSdkSandbox({
    document: doc,
    TextDecoder,
    requestAnimationFrame(cb) {
      const id = nextRafId;
      nextRafId += 1;
      rafCallbacks.set(id, cb);
      return id;
    },
    cancelAnimationFrame(id) {
      if (rafCallbacks.delete(id)) {
        rafCancelled += 1;
      }
    },
    fetch: (url, init) => fetchImpl(url, init),
  });
  const mb = sandbox.metabrowser;

  // (a) Plain application/json response (cached/fallback).
  let seenRequest = null;
  fetchImpl = async (url, init) => {
    seenRequest = { url, method: init.method, accept: init.headers.Accept };
    return {
      ok: true,
      status: 200,
      headers: makeHeaders({ "content-type": "application/json; charset=utf-8" }),
      json: async () => ({ ok: true, files: 42 }),
    };
  };
  let jsonProgressCalls = 0;
  let jsonBatchCalls = 0;
  const plainJson = await mb.fetchPluginDataStream(
    "code-analysis",
    "report",
    { path: "src", cols: ["a", "b"], ignored: null },
    {
      onProgress: () => {
        jsonProgressCalls += 1;
      },
      onBatch: () => {
        jsonBatchCalls += 1;
      },
    },
  );
  assert.equal(
    seenRequest.url,
    "http://localhost/api/plugin/code-analysis/report?path=src&cols=a&cols=b",
  );
  assert.equal(seenRequest.method, "GET");
  assert.equal(seenRequest.accept, "application/x-ndjson, application/json");
  assert.deepEqual(plainJson, { ok: true, files: 42 });
  assert.equal(jsonProgressCalls, 0);
  assert.equal(jsonBatchCalls, 0);

  // (b) Chunked application/x-ndjson with split multi-byte UTF-8 lines + RAF coalescing +
  //     immediate non-coalesced batch delivery + stale RAF cancellation on result.
  const line1 = `${JSON.stringify({ type: "progress", progress: { count: 120, total: 861, unit: "commit", showUnit: true, verb: "scanned" } })}\n`;
  const line2 = `${JSON.stringify({ type: "progress", progress: { count: 480, total: 861, unit: "commit", showUnit: true, verb: "scanned" } })}\n`;
  const line3 = `${JSON.stringify({ type: "batch", data: ["hit-1"], progress: { count: 500, unit: "file", verb: "searched", detail: { count: 1, unit: "match", pluralUnit: "matches" } } })}\n`;
  const line4 = `${JSON.stringify({ type: "batch", data: ["hit-2"] })}\n`;
  const line5 = `${JSON.stringify({ type: "progress", progress: { count: 861, total: 861, unit: "commit", showUnit: true, verb: "scanned" } })}\n`;
  const line6 = `${JSON.stringify({ type: "result", data: { summary: "café · —", commits: 861 } })}\n`;

  // Split line 6 right in the middle of the 2-byte UTF-8 'é' (0xC3 0xA9) and 3-byte '—'.
  const bytesLine6 = encoder.encode(line6);
  const splitIdx = bytesLine6.indexOf(0xc3) + 1;
  assert.ok(splitIdx > 0, "found multi-byte UTF-8 split boundary");

  let step = 0;
  let releaseChunk2;
  const chunk2Ready = new Promise((resolve) => {
    releaseChunk2 = resolve;
  });
  const ndjsonProgress = [];
  const ndjsonBatches = [];

  fetchImpl = async () => ({
    ok: true,
    status: 200,
    headers: makeHeaders({ "content-type": "application/x-ndjson" }),
    body: {
      getReader() {
        return {
          async read() {
            step += 1;
            if (step === 1) {
              // Two rapid progress frames in chunk 1: RAF coalesces 120 -> 480.
              return { done: false, value: encoder.encode(line1 + line2) };
            }
            if (step === 2) {
              await chunk2Ready;
              // Two batches + stale progress + first half of split UTF-8 result line.
              const head = encoder.encode(line3 + line4 + line5);
              const partA = bytesLine6.subarray(0, splitIdx);
              const merged = new Uint8Array(head.length + partA.length);
              merged.set(head, 0);
              merged.set(partA, head.length);
              return { done: false, value: merged };
            }
            if (step === 3) {
              return { done: false, value: bytesLine6.subarray(splitIdx) };
            }
            return { done: true, value: undefined };
          },
          cancel: () => Promise.resolve(),
          releaseLock() {},
        };
      },
    },
  });

  const streamPromise = mb.fetchPluginDataStream(
    "code-analysis",
    "history",
    {},
    {
      onProgress: (p) => ndjsonProgress.push(p),
      onBatch: (data, progress) => ndjsonBatches.push({ data, progress: progress ?? null }),
    },
  );
  // Let chunk 1 arrive and schedule RAF, then flush RAF once before releasing chunk 2.
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(ndjsonProgress.length, 0, "progress held until animation frame");
  flushRaf();
  assert.equal(ndjsonProgress.length, 1, "two rapid progress frames coalesced into one");
  assert.equal(ndjsonProgress[0].count, 480);

  releaseChunk2();
  const streamResult = await streamPromise;
  // Flushing RAF after resolution must not deliver the queued stale progress frame (861).
  flushRaf();
  assert.deepEqual(plain(streamResult), { summary: "café · —", commits: 861 });
  assert.equal(ndjsonProgress.length, 1, "stale RAF progress cancelled on result");
  assert.deepEqual(plain(ndjsonBatches), [
    {
      data: ["hit-1"],
      progress: {
        count: 500,
        unit: "file",
        verb: "searched",
        detail: { count: 1, unit: "match", pluralUnit: "matches" },
      },
    },
    { data: ["hit-2"], progress: null },
  ]);

  // (c) Mid-stream error frame rejects with .status and .payload, canceling pending RAF.
  let midErrStaleCalls = 0;
  fetchImpl = async () => ({
    ok: true,
    status: 200,
    headers: makeHeaders({ "content-type": "application/x-ndjson" }),
    body: makeChunkedBody([
      encoder.encode(
        `${JSON.stringify({ type: "progress", progress: { count: 10, unit: "commit", verb: "scanned" } })}\n${JSON.stringify({ type: "error", status: 504, error: { error: "git log timed out", code: "timeout" } })}\n`,
      ),
    ]),
  });
  let midStreamError = null;
  try {
    await mb.fetchPluginDataStream(
      "code-analysis",
      "history",
      {},
      {
        onProgress: () => {
          midErrStaleCalls += 1;
        },
      },
    );
  } catch (err) {
    midStreamError = { message: err.message, status: err.status, payload: err.payload };
  }
  flushRaf();
  assert.deepEqual(plain(midStreamError), {
    message: "git log timed out",
    status: 504,
    payload: { error: "git log timed out", code: "timeout" },
  });
  assert.equal(midErrStaleCalls, 0, "stale RAF cancelled on mid-stream error");

  // (d) Pre-stream HTTP 503 JSON error rejects with exact status and payload.
  fetchImpl = async () => ({
    ok: false,
    status: 503,
    headers: makeHeaders({ "content-type": "application/json" }),
    text: async () => JSON.stringify({ error: "fdu unavailable", code: "tool_missing" }),
  });
  let preStreamError = null;
  try {
    await mb.fetchPluginDataStream("code-analysis", "graph", {});
  } catch (err) {
    preStreamError = { message: err.message, status: err.status, payload: err.payload };
  }
  assert.deepEqual(plain(preStreamError), {
    message: "fetchPluginDataStream code-analysis/graph: 503",
    status: 503,
    payload: { error: "fdu unavailable", code: "tool_missing" },
  });

  // (e) AbortSignal cancellation mid-stream cancels reader + pending RAF and throws AbortError.
  let abortReaderCancelled = false;
  let abortStaleProgress = 0;
  const abortBody = makeChunkedBody(
    [
      encoder.encode(
        `${JSON.stringify({ type: "progress", progress: { count: 50, unit: "file", verb: "graphed" } })}\n`,
      ),
    ],
    {
      hangAfter: 1,
      onCancel: () => {
        abortReaderCancelled = true;
      },
    },
  );
  fetchImpl = async () => ({
    ok: true,
    status: 200,
    headers: makeHeaders({ "content-type": "application/x-ndjson" }),
    body: abortBody,
  });
  const controller = new AbortController();
  const abortPromise = mb.fetchPluginDataStream(
    "code-analysis",
    "graph",
    {},
    {
      signal: controller.signal,
      onProgress: () => {
        abortStaleProgress += 1;
      },
    },
  );
  await new Promise((resolve) => setImmediate(resolve));
  controller.abort();
  let abortOutcome = null;
  try {
    await abortPromise;
  } catch (err) {
    abortOutcome = { name: err.name, reader_cancelled: abortReaderCancelled };
  }
  flushRaf();
  assert.equal(abortOutcome.name, "AbortError");
  assert.equal(abortOutcome.reader_cancelled, true);
  assert.equal(abortStaleProgress, 0, "stale RAF cancelled on abort");

  // (f) Truncated EOF without terminal result or error frame rejects cleanly.
  let truncatedStaleProgress = 0;
  fetchImpl = async () => ({
    ok: true,
    status: 200,
    headers: makeHeaders({ "content-type": "application/x-ndjson" }),
    body: makeChunkedBody([
      encoder.encode(
        `${JSON.stringify({ type: "progress", progress: { count: 5, unit: "file", verb: "graphed" } })}\n`,
      ),
    ]),
  });
  let truncatedError = null;
  try {
    await mb.fetchPluginDataStream(
      "code-analysis",
      "graph",
      {},
      {
        onProgress: () => {
          truncatedStaleProgress += 1;
        },
      },
    );
  } catch (err) {
    truncatedError = err.message;
  }
  flushRaf();
  assert.match(truncatedError, /without a terminal frame/);
  assert.equal(truncatedStaleProgress, 0, "stale RAF cancelled on truncated EOF");

  // (g) Browserless fallback without requestAnimationFrame and without response.body.
  const noRafDoc = makeDoc();
  const noRafSandbox = createSdkSandbox({
    document: noRafDoc,
    TextDecoder,
    fetch: async () => ({
      ok: true,
      status: 200,
      headers: makeHeaders({ "content-type": "application/x-ndjson" }),
      body: null,
      text: async () =>
        `${JSON.stringify({ type: "progress", progress: { count: 7, total: 10, unit: "file", showUnit: true, verb: "graphed" } })}\n${JSON.stringify({ type: "result", data: { fallback: true } })}\n`,
    }),
  });
  const noRafProgress = [];
  const noRafResult = await noRafSandbox.metabrowser.fetchPluginDataStream(
    "code-analysis",
    "graph",
    {},
    { onProgress: (p) => noRafProgress.push(p) },
  );
  assert.deepEqual(plain(noRafResult), { fallback: true });
  assert.equal(noRafProgress.length, 1);
  assert.equal(noRafProgress[0].count, 7);

  return {
    plain_json: {
      url: seenRequest.url,
      accept: seenRequest.accept,
      result: plainJson,
    },
    ndjson_chunked: {
      coalesced_progress_counts: ndjsonProgress.map((p) => p.count),
      batch_count: ndjsonBatches.length,
      batches: ndjsonBatches,
      result: streamResult,
      raf_cancelled_count: rafCancelled,
    },
    mid_stream_error: midStreamError,
    pre_stream_http_503: preStreamError,
    abort: abortOutcome,
    truncated_eof_error: truncatedError,
    no_raf_text_fallback: {
      progress_counts: noRafProgress.map((p) => p.count),
      result: noRafResult,
    },
  };
}

async function main() {
  const doc = makeDoc();
  globalThis.document = doc;
  const { metabrowser } = createSdkSandbox({ document: doc, TextDecoder });
  const tally = exerciseTallyProgress(metabrowser, doc);
  const stream = await exerciseFetchStream();
  console.log(JSON.stringify({ tally, stream }, null, 2));
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
