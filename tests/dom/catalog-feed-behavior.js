// Behavior contract for static/catalog-feed.js: connect-then-fetch
// ordering, delta buffering and replay, sentinel/resync refetch, and
// retry without data loss. Run under Node with a stubbed fetch — the
// module owns no EventSource and no DOM.

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { manualDeadlines } = require("./request-deadlines.js");

const repoRoot = path.resolve(__dirname, "../..");
const sandbox = {};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
vm.createContext(sandbox);

const sourcePath = path.join(repoRoot, "src/metabrowser/static/catalog-feed.js");
const source = fs.readFileSync(sourcePath, "utf-8");
vm.runInContext(source, sandbox, { filename: sourcePath });

const failures = [];
// What the session observed at each checkpoint, in run order: how many fetches the
// feed had begun, and what it had delivered to the catalog since the checkpoint
// before. The golden pins these values, so a changed fetch count or delivery shows
// in the transcript; the condition beside each one says which expectation it broke.
const observed = [];
// The catalog double and fetch double of the scenario that is running.
let scene = { calls: [], pending: [], seen: 0 };

function sceneEvidence() {
  const delivered = scene.calls.slice(scene.seen);
  scene.seen = scene.calls.length;
  return { fetches: scene.pending.length, delivered };
}

function check(label, condition, evidence = sceneEvidence()) {
  // Serialized now: a later delivery must not rewrite what this checkpoint saw.
  const seen = JSON.stringify(evidence);
  if (observed.some(([recorded]) => recorded === label)) {
    failures.push(`${label}: recorded twice`);
  }
  observed.push([label, seen]);
  if (!condition) {
    failures.push(`${label}: observed ${seen}`);
  }
}

/** A recording catalog double for the feed target. */
function makeCatalog() {
  const calls = [];
  scene = { calls, pending: [], seen: 0 };
  return {
    calls,
    beginBulkSnapshot(files, coverage, authoritative) {
      let done = false;
      const buffered = [];
      return {
        cancel() {
          done = true;
        },
        enqueueCatalogChange(payload) {
          buffered.push(payload);
        },
        step() {
          if (!done) {
            calls.push({ kind: "bulk", files, coverage, authoritative, buffered: [...buffered] });
            done = true;
          }
          return { candidateVisits: 0, cancelled: false, done: true, workItems: files.length };
        },
      };
    },
    beginCatalogChange() {
      return null;
    },
    beginEventChange() {
      return null;
    },
    applyCatalogChange(payload) {
      calls.push({ kind: "change", payload });
      return { candidateVisits: 0, changed: true, workItems: 1 };
    },
    applyEventChange(ops) {
      calls.push({ kind: "event-change", ops });
      return { candidateVisits: 0, changed: true, workItems: ops.length };
    },
    markComplete() {
      calls.push({ kind: "markComplete" });
    },
    markIncomplete() {
      calls.push({ kind: "markIncomplete" });
    },
    markTruncated() {
      calls.push({ kind: "markTruncated" });
    },
  };
}

/** A controllable fetch double: each call returns a pending promise. */
function makeFetch() {
  const pending = [];
  scene.pending = pending;
  const impl = () => {
    let resolve;
    let reject;
    const promise = new Promise((res, rej) => {
      resolve = res;
      reject = rej;
    });
    pending.push({ resolve, reject });
    return promise;
  };
  return { impl, pending };
}

function jsonResponse(payload, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: () => Promise.resolve(JSON.stringify(payload)),
    json: async () => payload,
  };
}

const tick = () => new Promise((resolve) => setImmediate(resolve));

async function main() {
  // ── Buffering before the bulk payload, folded at commit ─────
  {
    const catalog = makeCatalog();
    const { impl, pending } = makeFetch();
    const feed = sandbox.MetabrowserCatalogFeed.create({ catalog, fetchImpl: impl });

    feed.onCatalogChange({ upserts: [{ p: "early.txt", e: ".txt" }], removes: [] });
    check("no apply before start", catalog.calls.length === 0);

    feed.start();
    await tick();
    check("first start begins one fetch", pending.length === 1);

    feed.onCatalogChange({ upserts: [{ p: "during.txt", e: ".txt" }], removes: [] });
    check("changes during fetch stay buffered", catalog.calls.length === 0);

    pending[0].resolve(jsonResponse({ complete: true, files: [{ p: "bulk.txt", e: ".txt" }] }));
    await tick();
    await tick();

    check("bulk applies first", catalog.calls[0]?.kind === "bulk");
    check("bulk carries completeness", catalog.calls[0]?.coverage === "complete");
    check(
      "buffered changes fold into the bulk in order",
      catalog.calls.length === 1 &&
        catalog.calls[0].buffered[0].upserts[0].p === "early.txt" &&
        catalog.calls[0].buffered[1].upserts[0].p === "during.txt",
    );

    feed.onCatalogChange({
      non_file_paths: ["replaced-link"],
      upserts: [{ p: "live.txt", e: ".txt" }],
      removes: [],
    });
    check(
      "small post-fetch changes use the direct point path",
      catalog.calls.length === 2 &&
        catalog.calls[1].payload.upserts[0].p === "live.txt" &&
        catalog.calls[1].payload.non_file_paths[0] === "replaced-link",
    );
    feed.onEventChange([{ op: "remove", path: "old-dir" }]);
    check(
      "fs.change uses the same scheduler-backed delivery seam",
      catalog.calls.length === 3 &&
        catalog.calls[2].kind === "event-change" &&
        catalog.calls[2].ops[0].path === "old-dir",
    );
  }

  // ── Held: a page with no use for the catalog fetches none until it has one ──
  {
    const catalog = makeCatalog();
    const { impl, pending } = makeFetch();
    const feed = sandbox.MetabrowserCatalogFeed.create({ catalog, fetchImpl: impl });

    feed.hold();
    feed.start();
    await tick();
    check("a held feed fetches nothing on start", pending.length === 0);
    // A watcher busy while the reader stays on the page: nothing is journaled, since the
    // fetch that release starts says what is there.
    for (let count = 0; count < 3; count += 1) {
      feed.onCatalogChange({ upserts: [{ p: `while-held-${count}.txt`, e: ".txt" }], removes: [] });
      feed.onEventChange([{ op: "remove", path: `held-dir-${count}` }]);
    }
    feed.release();
    await tick();
    check("release runs the start it held", pending.length === 1);
    feed.release();
    await tick();
    check("a second release fetches nothing more", pending.length === 1);
    pending[0].resolve(jsonResponse({ complete: true, files: [{ p: "bulk.txt", e: ".txt" }] }));
    await tick();
    await tick();
    check("what a held feed fetches applies as ever", catalog.calls[0]?.kind === "bulk");
    check(
      "changes that arrived while held are not replayed over it",
      catalog.calls[0]?.buffered.length === 0 &&
        !catalog.calls.some((call) => call.kind === "change" || call.kind === "event-change"),
    );

    // Held while the index is still being built (Qodo on #284): the changes dropped while
    // held are for files the walker had reached, and the fetch the release starts lists
    // every file the index holds, those among them, as a prefix; the files reached after
    // the release arrive as changes, since nothing is held. So the completion that follows
    // marks the catalog complete with no refetch, and nothing is missing from it.
    const indexing = makeCatalog();
    const indexingFetch = makeFetch();
    const early = sandbox.MetabrowserCatalogFeed.create({
      catalog: indexing,
      fetchImpl: indexingFetch.impl,
    });
    early.hold();
    early.start();
    early.onCatalogChange({ upserts: [{ p: "reached-while-held.txt", e: ".txt" }], removes: [] });
    early.release();
    await tick();
    indexingFetch.pending[0].resolve(
      jsonResponse({ complete: false, files: [{ p: "reached-while-held.txt", e: ".txt" }] }),
    );
    await tick();
    await tick();
    check(
      "a release fetch during indexing is the index so far, merged",
      indexing.calls[0]?.kind === "bulk" &&
        indexing.calls[0].coverage === "partial" &&
        indexing.calls[0].authoritative === false &&
        indexing.calls[0].files[0].p === "reached-while-held.txt",
    );
    early.onCatalogChange({
      upserts: [{ p: "reached-after-release.txt", e: ".txt" }],
      removes: [],
    });
    await tick();
    check(
      "a change after the release applies",
      indexing.calls.at(-1)?.kind === "change" &&
        indexing.calls.at(-1).payload.upserts[0].p === "reached-after-release.txt",
    );
    early.onIndexComplete();
    await tick();
    check(
      "completion after a release fetch during indexing is complete with no refetch",
      indexingFetch.pending.length === 1 && indexing.calls.at(-1)?.kind === "markComplete",
    );

    const idleCatalog = makeCatalog();
    const neverStarted = makeFetch();
    const idle = sandbox.MetabrowserCatalogFeed.create({
      catalog: idleCatalog,
      fetchImpl: neverStarted.impl,
    });
    idle.hold();
    idle.release();
    await tick();
    check("release with no start waiting fetches nothing", neverStarted.pending.length === 0);
    idle.start();
    await tick();
    check("a start after release is an ordinary start", neverStarted.pending.length === 1);
  }

  // ── Sentinel snapshots: first is not a continuity break ───────
  {
    const catalog = makeCatalog();
    const { impl, pending } = makeFetch();
    const feed = sandbox.MetabrowserCatalogFeed.create({ catalog, fetchImpl: impl });

    feed.onSentinelSnapshot();
    check("sentinel before first fetch does nothing", pending.length === 0);

    feed.start();
    feed.onSentinelSnapshot();
    await tick();
    pending[0].resolve(jsonResponse({ complete: true, files: [] }));
    await tick();
    await tick();

    feed.onSentinelSnapshot();
    await tick();
    check("sentinel after a completed fetch refetches", pending.length === 2);

    // Changes during the refetch buffer and replay after it.
    feed.onCatalogChange({ upserts: [{ p: "gap.txt", e: ".txt" }], removes: [] });
    const applied = catalog.calls.length;
    pending[1].resolve(jsonResponse({ complete: true, files: [] }));
    await tick();
    await tick();
    check(
      "refetch folds changes buffered during it",
      catalog.calls.length === applied + 1 &&
        catalog.calls.at(-1).buffered[0].upserts[0].p === "gap.txt",
    );
  }

  // ── Reconnect during a fresh scan converges at completion ──────
  {
    const catalog = makeCatalog();
    const { impl, pending } = makeFetch();
    const feed = sandbox.MetabrowserCatalogFeed.create({ catalog, fetchImpl: impl });

    feed.start();
    feed.onSentinelSnapshot();
    await tick();
    pending[0].resolve(
      jsonResponse({ complete: true, files: [{ p: "deleted-while-away.txt", e: ".txt" }] }),
    );
    await tick();
    await tick();

    // A later open is a reconnect. Its first payload may be only a
    // prefix while the restarted server scans, so it cannot remove a
    // path that disappeared while the stream was down.
    feed.start();
    check(
      "reconnect marks catalog coverage incomplete",
      catalog.calls.some((call) => call.kind === "markIncomplete"),
    );
    await tick();
    check("reconnect open refetches before its sentinel", pending.length === 2);
    feed.onSentinelSnapshot();
    await tick();
    check("reconnect sentinel does not duplicate the open refetch", pending.length === 2);
    pending[1].resolve(jsonResponse({ complete: false, files: [] }));
    await tick();
    await tick();

    feed.onIndexComplete();
    feed.onIndexComplete();
    await tick();
    check("completion after a partial reconnect payload refetches", pending.length === 3);
    check("duplicate completion signals share one authoritative refetch", pending.length === 3);
    check(
      "partial reconnect does not claim completion before an authoritative payload",
      !catalog.calls.some((call) => call.kind === "markComplete"),
    );

    if (pending[2]) {
      pending[2].resolve(jsonResponse({ complete: true, files: [] }));
      await tick();
      await tick();
      const finalBulk = catalog.calls[catalog.calls.length - 1];
      check(
        "completion refetch applies authoritative membership",
        finalBulk?.kind === "bulk" &&
          finalBulk.coverage === "complete" &&
          finalBulk.authoritative === true,
      );
    }
  }

  // ── A capped scan still repairs reconnect membership ──────────
  {
    const catalog = makeCatalog();
    const { impl, pending } = makeFetch();
    const feed = sandbox.MetabrowserCatalogFeed.create({ catalog, fetchImpl: impl });

    feed.start();
    feed.onSentinelSnapshot();
    await tick();
    pending[0].resolve(
      jsonResponse({ complete: true, files: [{ p: "deleted-while-away.txt", e: ".txt" }] }),
    );
    await tick();
    await tick();

    feed.start();
    feed.onSentinelSnapshot();
    await tick();
    pending[1].resolve(jsonResponse({ complete: false, files: [] }));
    await tick();
    await tick();

    feed.onIndexComplete(true);
    await tick();
    check("truncated completion repairs reconnect membership", pending.length === 3);
    check(
      "truncated completion never claims complete root coverage",
      !catalog.calls.some((call) => call.kind === "markComplete"),
    );

    if (pending[2]) {
      pending[2].resolve(jsonResponse({ complete: true, truncated: true, files: [] }));
      await tick();
      await tick();
      const finalBulk = catalog.calls[catalog.calls.length - 1];
      check(
        "truncated completion refetch is authoritative but incomplete",
        finalBulk?.kind === "bulk" &&
          finalBulk.coverage === "truncated" &&
          finalBulk.authoritative === true,
      );
    }
  }

  // ── Reconnect invalidates the unfinished initial fetch ─────────
  {
    const catalog = makeCatalog();
    const { impl, pending } = makeFetch();
    const feed = sandbox.MetabrowserCatalogFeed.create({ catalog, fetchImpl: impl });

    feed.start();
    feed.onSentinelSnapshot();
    await tick();

    // The stream reconnects before the original bulk response lands.
    // start() must invalidate that response even though fetchedOnce is
    // still false; waiting for the sentinel would miss this gap.
    feed.start();
    feed.onSentinelSnapshot();
    pending[0].resolve(
      jsonResponse({ complete: true, files: [{ p: "before-reconnect.txt", e: ".txt" }] }),
    );
    await tick();
    await tick();
    check(
      "reconnect discards an unfinished initial response",
      !catalog.calls.some(
        (call) =>
          call.kind === "bulk" && call.files.some((file) => file.p === "before-reconnect.txt"),
      ),
    );
    check("reconnect queues a replacement for the initial fetch", pending.length === 2);

    pending[1].resolve(
      jsonResponse({ complete: true, files: [{ p: "after-reconnect.txt", e: ".txt" }] }),
    );
    await tick();
    await tick();
    check(
      "replacement initial fetch applies",
      catalog.calls.some(
        (call) =>
          call.kind === "bulk" && call.files.some((file) => file.p === "after-reconnect.txt"),
      ),
    );
  }

  // ── Conditional reconnect fetch preserves prior coverage ──────
  {
    const catalog = makeCatalog();
    const { impl, pending } = makeFetch();
    const feed = sandbox.MetabrowserCatalogFeed.create({ catalog, fetchImpl: impl });

    feed.start();
    feed.onSentinelSnapshot();
    await tick();
    pending[0].resolve(jsonResponse({ complete: true, files: [] }));
    await tick();
    await tick();

    feed.start();
    feed.onSentinelSnapshot();
    await tick();
    pending[1].resolve(jsonResponse({}, 304));
    await tick();
    await tick();
    const reconnectCalls = catalog.calls.slice(1).map((call) => call.kind);
    check(
      "304 reconnect restores known complete coverage",
      reconnectCalls.includes("markIncomplete") &&
        catalog.calls.at(-1)?.kind === "bulk" &&
        catalog.calls.at(-1)?.coverage === "complete",
    );
  }

  {
    const catalog = makeCatalog();
    const { impl, pending } = makeFetch();
    const feed = sandbox.MetabrowserCatalogFeed.create({ catalog, fetchImpl: impl });

    feed.start();
    feed.onSentinelSnapshot();
    await tick();
    pending[0].resolve(jsonResponse({ complete: true, truncated: true, files: [] }));
    await tick();
    await tick();

    feed.start();
    feed.onSentinelSnapshot();
    await tick();
    pending[1].resolve(jsonResponse({}, 304));
    await tick();
    await tick();
    check(
      "304 reconnect keeps capped coverage incomplete",
      !catalog.calls.some((call) => call.kind === "markComplete"),
    );
    check(
      "304 reconnect restores known truncated coverage",
      catalog.calls.at(-1)?.kind === "bulk" && catalog.calls.at(-1)?.coverage === "truncated",
    );
  }

  // ── Resync rebuilds from scratch ──────────────────────────────
  {
    const catalog = makeCatalog();
    const { impl, pending } = makeFetch();
    const feed = sandbox.MetabrowserCatalogFeed.create({ catalog, fetchImpl: impl });
    feed.start();
    feed.onSentinelSnapshot();
    await tick();
    pending[0].resolve(jsonResponse({ complete: true, files: [] }));
    await tick();
    await tick();

    feed.onResync();
    await tick();
    check("resync refetches", pending.length === 2);
    feed.onCatalogChange({ upserts: [{ p: "afterswap.txt", e: ".txt" }], removes: [] });
    const before = catalog.calls.length;
    pending[1].resolve(jsonResponse({ complete: false, files: [] }));
    await tick();
    await tick();
    check(
      "changes during resync refetch fold into its commit",
      catalog.calls.length === before + 1 &&
        catalog.calls.at(-1).buffered[0].upserts[0].p === "afterswap.txt",
    );
  }

  // ── Retry on failure without losing buffered deltas ───────────
  {
    const catalog = makeCatalog();
    const { impl, pending } = makeFetch();
    const retries = [];
    const feed = sandbox.MetabrowserCatalogFeed.create({
      catalog,
      fetchImpl: impl,
      scheduleRetry: (callback, delayMs) => {
        retries.push({ callback, delayMs });
        return retries.length;
      },
      cancelRetry: () => {},
    });
    feed.start();
    await tick();
    feed.onCatalogChange({ upserts: [{ p: "kept.txt", e: ".txt" }], removes: [] });
    pending[0].reject(new Error("network down"));
    await tick();
    await tick();
    check("failure schedules a retry", retries.length === 1);
    check("nothing applied on failure", catalog.calls.length === 0);

    retries[0].callback();
    await tick();
    pending[1].resolve(jsonResponse({ complete: true, files: [{ p: "bulk.txt", e: ".txt" }] }));
    await tick();
    await tick();
    check(
      "retry folds the delta buffered across the failure into its bulk",
      catalog.calls.length === 1 &&
        catalog.calls[0].kind === "bulk" &&
        catalog.calls[0].buffered[0].upserts[0].p === "kept.txt",
    );
  }

  // ── Resync invalidates an in-flight fetch (Bugbot R4) ─────────
  {
    const catalog = makeCatalog();
    const { impl, pending } = makeFetch();
    const feed = sandbox.MetabrowserCatalogFeed.create({ catalog, fetchImpl: impl });
    feed.start();
    await tick();

    // Root swap arrives while the first bulk fetch is still in
    // flight. The old response must be discarded — it describes the
    // previous root — and a fresh fetch must still happen.
    feed.onResync();
    pending[0].resolve(
      jsonResponse({ complete: true, files: [{ p: "stale-root.txt", e: ".txt" }] }),
    );
    await tick();
    await tick();
    check(
      "stale pre-resync response is never applied",
      !catalog.calls.some(
        (call) => call.kind === "bulk" && call.files.some((f) => f.p === "stale-root.txt"),
      ),
    );
    check("resync during a fetch still queues a follow-up fetch", pending.length === 2);

    pending[1].resolve(jsonResponse({ complete: true, files: [{ p: "new-root.txt", e: ".txt" }] }));
    await tick();
    await tick();
    check(
      "follow-up fetch applies the new root's catalog",
      catalog.calls.some(
        (call) => call.kind === "bulk" && call.files.some((f) => f.p === "new-root.txt"),
      ),
    );
  }

  // ── Sentinel during a fetch is not swallowed (Bugbot R5) ──────
  {
    const catalog = makeCatalog();
    const { impl, pending } = makeFetch();
    const feed = sandbox.MetabrowserCatalogFeed.create({ catalog, fetchImpl: impl });
    feed.start();
    feed.onSentinelSnapshot();
    await tick();
    pending[0].resolve(jsonResponse({ complete: true, files: [] }));
    await tick();
    await tick();

    feed.onSentinelSnapshot();
    await tick();
    check("first sentinel refetches", pending.length === 2);

    // A second reconnect lands while the refetch is still in
    // flight: its response may predate the dropped deltas, so it
    // must be discarded and another fetch queued once it settles.
    feed.onSentinelSnapshot();
    pending[1].resolve(jsonResponse({ complete: true, files: [{ p: "pre-drop.txt", e: ".txt" }] }));
    await tick();
    await tick();
    check(
      "response overtaken by a second sentinel is discarded",
      !catalog.calls.some(
        (call) => call.kind === "bulk" && call.files.some((f) => f.p === "pre-drop.txt"),
      ),
    );
    check("sentinel during a fetch queues a follow-up", pending.length === 3);
    pending[2].resolve(
      jsonResponse({ complete: true, files: [{ p: "post-drop.txt", e: ".txt" }] }),
    );
    await tick();
    await tick();
    check(
      "queued follow-up applies",
      catalog.calls.some(
        (call) => call.kind === "bulk" && call.files.some((f) => f.p === "post-drop.txt"),
      ),
    );
  }

  // ── Completion flag and disposal ──────────────────────────────
  {
    const catalog = makeCatalog();
    const { impl, pending } = makeFetch();
    const feed = sandbox.MetabrowserCatalogFeed.create({ catalog, fetchImpl: impl });
    feed.onIndexComplete();
    check("index completion marks the catalog", catalog.calls[0]?.kind === "markComplete");

    feed.start();
    await tick();
    feed.dispose();
    pending[0].resolve(jsonResponse({ complete: true, files: [{ p: "x", e: "" }] }));
    await tick();
    await tick();
    check("disposed feed applies nothing", catalog.calls.length === 1);
  }

  // The lightweight progress poll is a second source of terminal catalog
  // repair when the SSE capability event is dropped. Inactive is broader than
  // complete: provider failure is inactive but must not promote a partial
  // catalog. Execute the actual app.js function so this wiring cannot regress
  // behind a source-string assertion.
  {
    const appSource = fs.readFileSync(
      path.join(repoRoot, "src/metabrowser/static/app.js"),
      "utf-8",
    );
    const refreshSource = appSource.match(
      /^async function refreshIndexProgress\(force\) \{[\s\S]*?^\}/m,
    )?.[0];
    check("progress poll function is extractable", typeof refreshSource === "string", {
      refreshIndexProgress: typeof refreshSource,
    });

    function progressSession(fetch, clock = manualDeadlines()) {
      const completed = [];
      const rendered = [];
      const session = {
        console,
        DOMException,
        AbortSignal: clock.signals,
        _METABROWSER_SETTINGS: { STATUS_REQUEST_TIMEOUT_MS: 10000 },
        indexProgressInFlight: false,
        indexScanActive: false,
        fetch,
        shouldRenderIndexProgress: () => true,
        renderIndexProgress: (meta) => rendered.push(meta?.status ?? "hidden"),
        indexProgressIsActive: (meta) => meta.status === "scanning",
        ensureTreeTruncationNote() {},
        quickFileCatalogFeed: { onIndexComplete: (truncated) => completed.push(truncated) },
        announcements: 0,
        stops: 0,
        announceScanCompletion: () => session.announcements++,
        refreshTreeIfPendingTallies: async () => {},
        stopIndexProgressPolling: () => session.stops++,
      };
      session.window = session;
      vm.createContext(session);
      const errors = path.join(repoRoot, "src/metabrowser/static/request-error.js");
      vm.runInContext(fs.readFileSync(errors, "utf8"), session, { filename: errors });
      vm.runInContext(refreshSource, session, { filename: "app.js:refreshIndexProgress" });
      return { session, rendered, completed };
    }

    async function completionCalls(meta) {
      const { session, completed } = progressSession(async () => jsonResponse(meta));
      await session.refreshIndexProgress(false);
      return completed;
    }

    for (const phase of ["headers", "body"]) {
      const clock = manualDeadlines();
      const held = Promise.withResolvers();
      let requests = 0;
      const { session, rendered, completed } = progressSession(async () => {
        requests += 1;
        if (requests === 1) {
          return jsonResponse({ status: "scanning" });
        }
        if (requests === 2) {
          return phase === "headers" ? held.promise : { ok: true, json: () => held.promise };
        }
        return jsonResponse({ status: "done", complete: true });
      }, clock);
      await session.refreshIndexProgress(false);
      const pending = session.refreshIndexProgress(false);
      await tick();
      await session.refreshIndexProgress(false);
      clock.expireLast();
      await pending;
      const keptPolling = session.stops === 0 && !session.indexProgressInFlight;
      // A stalled root enumeration has no claim on the metadata lane.
      session.refreshTreeIfPendingTallies = () => new Promise(() => {});
      await session.refreshIndexProgress(false);
      const stale = { status: "scanning" };
      held.resolve(phase === "headers" ? jsonResponse(stale) : stale);
      await tick();
      check(
        `a stalled ${phase} read releases the next index poll`,
        keptPolling &&
          requests === 3 &&
          rendered.join() === "scanning,hidden,done" &&
          session.announcements === 1 &&
          completed.length === 1 &&
          session.stops === 1,
        { requests, rendered, announcements: session.announcements, completed },
      );
    }

    const failedCalls = await completionCalls({
      status: "failed",
      complete: false,
      truncated: false,
    });
    check("failed progress does not complete the catalog", failedCalls.length === 0, {
      onIndexComplete: failedCalls,
    });

    const cappedCalls = await completionCalls({
      status: "truncated",
      complete: true,
      truncated: true,
      max_files: 100,
    });
    check(
      "capped progress repairs without claiming complete coverage",
      cappedCalls.length === 1 && cappedCalls[0] === true,
      { onIndexComplete: cappedCalls },
    );
  }

  // A walk that stopped at the max-files cap reports complete AND truncated.
  // Files past the cap were never indexed, so the catalog is not a complete
  // view of the root and must not claim to be (senior review R10).
  {
    const catalog = makeCatalog();
    const { impl, pending } = makeFetch();
    const feed = sandbox.MetabrowserCatalogFeed.create({ catalog, fetchImpl: impl });
    feed.start();
    await tick();
    pending[0].resolve(
      jsonResponse({ complete: true, truncated: true, files: [{ p: "capped.txt", e: ".txt" }] }),
    );
    await tick();
    await tick();
    check("truncated bulk applies its files", catalog.calls[0]?.kind === "bulk");
    check(
      "a truncated catalog is not reported complete",
      catalog.calls[0]?.coverage === "truncated",
    );
    feed.onIndexComplete(true);
    check(
      "a truncated terminal event does not mark the catalog complete",
      !catalog.calls.some((call) => call.kind === "markComplete"),
    );
  }

  // A capped walk that finishes after a partial initial payload is terminal.
  // Consumers waiting for a final revision, such as Markdown fallback links,
  // must see that state rather than wait forever for complete coverage.
  {
    const catalog = makeCatalog();
    const { impl, pending } = makeFetch();
    const feed = sandbox.MetabrowserCatalogFeed.create({ catalog, fetchImpl: impl });
    feed.start();
    await tick();
    pending[0].resolve(jsonResponse({ complete: false, files: [{ p: "early.txt", e: ".txt" }] }));
    await tick();
    await tick();
    feed.onIndexComplete(true);
    check(
      "a truncated terminal event marks the catalog truncated",
      catalog.calls.at(-1)?.kind === "markTruncated" && pending.length === 1,
    );
  }

  // ── Scan-time continuity refetch cooldown stops resync+onopen storms ──
  {
    const catalog = makeCatalog();
    const { impl, pending } = makeFetch();
    let clockMs = 1_000;
    const timers = [];
    const cancelled = [];
    const feed = sandbox.MetabrowserCatalogFeed.create({
      catalog,
      fetchImpl: impl,
      now: () => clockMs,
      partialRefetchCooldownMs: 15_000,
      scheduleRetry: (callback, delayMs) => {
        const handle = timers.length + 1;
        timers.push({ handle, callback, delayMs, active: true });
        return handle;
      },
      cancelRetry: (handle) => {
        cancelled.push(handle);
        const timer = timers.find((item) => item.handle === handle);
        if (timer) {
          timer.active = false;
        }
      },
    });
    feed.start();
    feed.onSentinelSnapshot();
    await tick();
    pending[0].resolve(jsonResponse({ complete: false, files: [{ p: "a.txt", e: ".txt" }] }));
    await tick();
    await tick();

    // fs.resync_required calls onResync() immediately, then SSE reconnects 1 s later
    // and calls start(). During a partial scan, start() must not abort the resync
    // fetch or issue a duplicate fetch; it coalesces onto one deferred cooldown timer.
    clockMs = 2_000;
    feed.onResync();
    await tick();
    clockMs = 3_000;
    feed.start();
    feed.onSentinelSnapshot();
    clockMs = 5_000;
    feed.start();
    await tick();
    check(
      "resync plus partial reconnects coalesce instead of double-fetching",
      pending.length === 2 && timers.length === 1 && timers[0].delayMs === 14_000,
      { fetches: pending.length, timers: timers.map((t) => t.delayMs) },
    );

    pending[1].resolve(jsonResponse({ complete: false, files: [{ p: "resync.txt", e: ".txt" }] }));
    await tick();
    await tick();
    check(
      "in-flight resync snapshot still applies while reconnect waits on cooldown",
      catalog.calls.some(
        (call) => call.kind === "bulk" && call.files.some((file) => file.p === "resync.txt"),
      ),
    );

    // Terminal completion cancels any pending partial cooldown and fetches immediately.
    feed.onIndexComplete();
    await tick();
    check(
      "completion cancels partial cooldown and fetches authoritative snapshot immediately",
      cancelled.includes(timers[0].handle) && pending.length === 3,
      { fetches: pending.length, cancelled },
    );
    pending[2].resolve(jsonResponse({ complete: true, files: [{ p: "final.txt", e: ".txt" }] }));
    await tick();
    await tick();
    check(
      "authoritative completion applies after cancelled partial cooldown",
      catalog.calls.at(-1)?.kind === "bulk" && catalog.calls.at(-1)?.authoritative === true,
    );
  }

  // ── Deferred cooldown invariants: authoritative repair, journal rotation, timer, clock skew, onResync ETag ──
  {
    const catalog = makeCatalog();
    const seenHeaders = [];
    const pending = [];
    scene.pending = pending;
    const impl = (_endpoint, init) => {
      seenHeaders.push(init?.headers || {});
      let resolve;
      let reject;
      const promise = new Promise((res, rej) => {
        resolve = res;
        reject = rej;
      });
      pending.push({ resolve, reject });
      return promise;
    };
    let clockMs = 10_000;
    const timers = [];
    const feed = sandbox.MetabrowserCatalogFeed.create({
      catalog,
      fetchImpl: impl,
      now: () => clockMs,
      partialRefetchCooldownMs: 15_000,
      scheduleRetry: (callback, delayMs) => {
        const handle = timers.length + 1;
        timers.push({ handle, callback, delayMs, active: true });
        return handle;
      },
      cancelRetry: (handle) => {
        const timer = timers.find((item) => item.handle === handle);
        if (timer) {
          timer.active = false;
        }
      },
    });
    // Initial fetch with ETag establishes appliedEtag.
    feed.start();
    feed.onSentinelSnapshot();
    await tick();
    pending[0].resolve({
      ok: true,
      status: 200,
      headers: { get: (k) => (k.toLowerCase() === "etag" ? '"etag-1"' : null) },
      text: () =>
        Promise.resolve(JSON.stringify({ complete: true, files: [{ p: "a.txt", e: ".txt" }] })),
    });
    await tick();
    await tick();

    // onResync() drops appliedEtag (so a cleared catalog never gets a 304) and starts Fetch #1.
    clockMs = 11_000;
    feed.onResync();
    await tick();
    check(
      "onResync drops stale If-None-Match so a cleared catalog receives a 200 body",
      !("If-None-Match" in seenHeaders[1]),
      { headers: seenHeaders[1] },
    );

    // Pre-gap delta buffers while Fetch #1 is in flight, then SSE reconnects under cooldown.
    feed.onCatalogChange({ upserts: [{ p: "ghost-deleted.txt", e: ".txt" }], removes: [] });
    clockMs = 12_000;
    feed.start();
    await tick();
    // Fetch #1 returns authoritative complete: true from BEFORE the reconnect gap.
    // Because a continuity refetch was deferred, the feed must immediately fire a
    // post-reconnect repair fetch and must NOT replay the pre-gap ghost-deleted.txt delta.
    pending[1].resolve(jsonResponse({ complete: true, files: [{ p: "pre-gap.txt", e: ".txt" }] }));
    await tick();
    await tick();
    check(
      "pre-reconnect authoritative fetch triggers immediate repair without replaying pre-gap deltas",
      pending.length === 3 &&
        !catalog.calls.some(
          (call) =>
            call.kind === "bulk" &&
            call.buffered?.some((b) => b.upserts?.some((u) => u.p === "ghost-deleted.txt")),
        ),
      { fetches: pending.length },
    );
    pending[2].resolve(
      jsonResponse({ complete: false, files: [{ p: "post-gap.txt", e: ".txt" }] }),
    );
    await tick();
    await tick();

    // First partial reconnect starts immediately; second within cooldown coalesces on a timer.
    clockMs = 13_000;
    feed.start();
    await tick();
    pending[3].resolve(jsonResponse({ complete: false, files: [] }));
    await tick();
    await tick();
    clockMs = 14_000;
    feed.start();
    await tick();
    const activeCooldown = timers.at(-1);
    check(
      "second partial reconnect coalesces onto a cooldown timer",
      pending.length === 4 && activeCooldown?.active === true && activeCooldown.delayMs === 14_000,
      { fetches: pending.length, delayMs: activeCooldown?.delayMs },
    );
    // Firing the cooldown timer runs the single deferred continuity refetch.
    clockMs = 28_000;
    activeCooldown.callback();
    await tick();
    check("cooldown timer expiry runs the deferred continuity refetch", pending.length === 5, {
      fetches: pending.length,
    });
    // Failure clears cooldown so a reconnect recovers immediately without waiting 15 s.
    pending[4].reject(new Error("transient outage"));
    await tick();
    await tick();
    clockMs = 28_500;
    feed.start();
    await tick();
    check("reconnect after fetch failure bypasses cooldown immediately", pending.length === 6, {
      fetches: pending.length,
    });
    pending[5].resolve(jsonResponse({ complete: false, files: [] }));
    await tick();
    await tick();
    // Backward clock jump (clockMs < lastPartialContinuityAt) fails open immediately.
    clockMs = 1_000;
    feed.start();
    await tick();
    check("backward clock skew fails open instead of pinning cooldown", pending.length === 7, {
      fetches: pending.length,
    });
    feed.dispose();
  }
}

// A steady staged change that finishes while a refetch is in flight must not
// discard the journal: changes that arrive after that fetch began have to
// replay over its payload, which predates them. Uses the production catalog.
async function stagedChangeDuringRefetch() {
  const catalogSource = fs.readFileSync(
    path.join(repoRoot, "src/metabrowser/static/known-file-catalog.js"),
    "utf-8",
  );
  vm.runInContext(catalogSource, sandbox, { filename: "known-file-catalog.js" });
  const catalog = sandbox.MetabrowserKnownFileCatalog.create();
  const { impl, pending } = makeFetch();
  const turns = [];
  const feed = sandbox.MetabrowserCatalogFeed.create({
    catalog,
    fetchImpl: impl,
    yieldControl: () => new Promise((resolve) => turns.push(resolve)),
  });
  async function settle() {
    for (let round = 0; round < 10_000; round += 1) {
      await tick();
      const turn = turns.shift();
      if (!turn) {
        await tick();
        if (turns.length === 0) {
          return;
        }
        continue;
      }
      turn();
    }
  }

  // Enough rows that a staged change copies its baseline across task slices.
  const baseline = Array.from({ length: 5_000 }, (_, index) => ({
    e: ".txt",
    p: `a/file-${String(index).padStart(4, "0")}.txt`,
  }));
  feed.start();
  await tick();
  pending[0].resolve(jsonResponse({ complete: false, files: baseline }));
  await settle();
  // A reconnect during the walk requires one terminal, authoritative payload.
  feed.start();
  await tick();
  pending[1].resolve(jsonResponse({ complete: false, files: baseline }));
  await settle();

  const bulk = Array.from({ length: 300 }, (_, index) => ({
    e: ".txt",
    p: `bulk/file-${String(index).padStart(3, "0")}.txt`,
  }));
  feed.onCatalogChange({ removes: [], upserts: bulk });
  await tick();
  check("a large steady change is staged", turns.length === 1, { yields: turns.length });
  feed.onIndexComplete();
  await tick();
  check("walk completion issues the authoritative refetch", pending.length === 3, {
    fetches: pending.length,
  });
  feed.onCatalogChange({ removes: [], upserts: [{ e: ".txt", p: "new.txt" }] });
  await settle();

  pending[2].resolve(jsonResponse({ complete: true, files: [...baseline, ...bulk] }));
  await settle();
  const paths = catalog.snapshot().files.map((file) => file.path);
  check(
    "a change after the refetch began survives its older authoritative payload",
    paths.includes("new.txt") &&
      paths.length === baseline.length + bulk.length + 1 &&
      catalog.snapshot().complete === true,
    {
      complete: catalog.snapshot().complete,
      files: paths.length,
      hasNew: paths.includes("new.txt"),
    },
  );
  feed.dispose();
}

main()
  .then(stagedChangeDuringRefetch)
  .then(() => {
    if (failures.length > 0) {
      process.stderr.write(`${failures.join("\n")}\n`);
      process.exit(1);
    }
    // One checkpoint a line, so a changed observation is a one-line diff.
    const lines = observed.map(([label, seen]) => `    ${JSON.stringify(label)}: ${seen}`);
    process.stdout.write(`{\n  "observed": {\n${lines.join(",\n")}\n  }\n}\n`);
  });
