const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { MessageChannel } = require("node:worker_threads");

const repoRoot = path.resolve(__dirname, "../..");
let fetchCalls = 0;
const sandbox = {
  AbortController,
  AbortSignal,
  MessageChannel,
  URLSearchParams,
  clearTimeout,
  fetch() {
    fetchCalls += 1;
    throw new Error("Local known-file search must not fetch");
  },
  setTimeout,
};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
vm.createContext(sandbox);

for (const filename of [
  "known-file-catalog.js",
  "catalog-feed.js",
  "file-fuzzy-match.js",
  "search-controller.js",
]) {
  vm.runInContext(
    fs.readFileSync(path.join(repoRoot, "src/metabrowser/static", filename), "utf-8"),
    sandbox,
    { filename },
  );
}

const failures = [];

function check(label, condition, detail = "") {
  if (!condition) {
    failures.push(`${label}${detail ? `: ${detail}` : ""}`);
  }
}

function equal(label, actual, expected) {
  check(label, JSON.stringify(actual) === JSON.stringify(expected), JSON.stringify(actual));
}

function fileResult(pathname, score) {
  const separator = pathname.lastIndexOf("/");
  return {
    description: separator >= 0 ? pathname.slice(0, separator) : "",
    id: `file:${pathname}`,
    kind: "file",
    label: pathname.slice(separator + 1),
    matchRanges: [],
    path: pathname,
    score,
  };
}

async function main() {
  const catalog = sandbox.MetabrowserKnownFileCatalog.create();
  catalog.observeRecent([
    { path: "src/application.js", type: "file" },
    { path: "src/app.js", type: "file", logical_ext: ".js" },
    { path: "examples/happy.js", type: "file" },
    { path: "app/config.js", type: "file" },
    { path: "docs/guide.md", type: "file" },
  ]);

  let yields = 0;
  const localProvider = sandbox.MetabrowserSearch.createLocalFileProvider({
    catalog,
    chunkSize: 2,
    matcher: sandbox.MetabrowserFileFuzzyMatch,
    maxResults: 2,
    syncThreshold: 2,
    yieldControl: async () => {
      yields += 1;
    },
  });
  const localBatch = await localProvider.search(
    { match: "fuzzy", query: "app", target: "file" },
    { requestId: 1 },
    new AbortController().signal,
  );
  equal(
    "local provider preserves fuzzy order and bounds results",
    localBatch.results.map((result) => result.path),
    ["src/app.js", "src/application.js"],
  );
  check("local coverage remains incomplete", localBatch.complete === false);
  check("result truncation is independent", localBatch.truncated === true);
  check("provider reports observed candidate count", localBatch.candidateCount === 5);
  equal(
    "incomplete results report matches and scope concisely",
    localBatch.statusMessage,
    "4 matches in 5 indexed files. Scanning continues.",
  );
  check("large local scans yield between chunks", yields === 2, String(yields));
  check("provider is DOM independent", !("document" in sandbox));
  check("local provider performs no search request", fetchCalls === 0, String(fetchCalls));
  const postedProvider = sandbox.MetabrowserSearch.createLocalFileProvider({
    catalog,
    chunkSize: 2,
    matcher: sandbox.MetabrowserFileFuzzyMatch,
    maxResults: 2,
    syncThreshold: 2,
  });
  const request = { match: "fuzzy", query: "app", target: "file" };
  const abortScan = new AbortController();
  const cancelled = postedProvider.search(request, { requestId: 2 }, abortScan.signal);
  abortScan.abort();
  const outcome = await cancelled.then(
    () => "published",
    (error) => error.name,
  );
  equal("a superseded posted-task scan never publishes", outcome, "AbortError");
  const postedBatch = await postedProvider.search(
    request,
    { requestId: 3 },
    new AbortController().signal,
  );
  equal("posted-task scans preserve the complete ranked batch", postedBatch, localBatch);

  const emptyIncompleteBatch = await localProvider.search(
    { match: "fuzzy", query: "not-present", target: "file" },
    { requestId: 2 },
    new AbortController().signal,
  );
  equal(
    "incomplete empty results report scope without repeated instructions",
    emptyIncompleteBatch.statusMessage,
    "No matches in 5 indexed files. Scanning continues.",
  );
  // A walk that stopped at the file cap is final, so the status must not promise
  // more files; coverage stays incomplete so the server fallback still runs.
  catalog.markTruncated();
  const cappedBatch = await localProvider.search(
    { match: "fuzzy", query: "app", target: "file" },
    { requestId: 3 },
    new AbortController().signal,
  );
  const emptyCappedBatch = await localProvider.search(
    { match: "fuzzy", query: "not-present", target: "file" },
    { requestId: 4 },
    new AbortController().signal,
  );
  equal(
    "a capped walk reports that indexing stopped",
    [cappedBatch.statusMessage, emptyCappedBatch.statusMessage],
    [
      "4 matches in 5 indexed files. Some files are not indexed.",
      "No matches in 5 indexed files. Some files are not indexed.",
    ],
  );
  check("a capped walk keeps local coverage incomplete", cappedBatch.complete === false);
  catalog.markIncomplete();
  const alreadyAborted = new AbortController();
  alreadyAborted.abort();
  let abortName = "";
  try {
    await localProvider.search(
      { match: "fuzzy", query: "app", target: "file" },
      { requestId: 2 },
      alreadyAborted.signal,
    );
  } catch (error) {
    abortName = error?.name || "";
  }
  check("local provider honors AbortSignal", abortName === "AbortError", abortName);

  const localController = sandbox.MetabrowserSearch.createController({ maxResults: 2 });
  const unregisterLocal = localController.registerProvider(localProvider);
  const localState = await localController.search({
    match: "fuzzy",
    query: "app",
    target: "file",
  });
  equal(
    "controller composes local file results",
    localState.results.map((result) => result.path),
    ["src/app.js", "src/application.js"],
  );
  check("controller preserves incomplete metadata", localState.complete === false);
  check("controller preserves truncation metadata", localState.truncated === true);
  check("controller state is immutable", Object.isFrozen(localState));
  unregisterLocal();
  localController.dispose();

  catalog.markComplete();
  const completeBatch = await localProvider.search(
    { match: "fuzzy", query: "guide", target: "file" },
    { requestId: 3 },
    new AbortController().signal,
  );
  equal("one complete result uses a singular match", completeBatch.statusMessage, "1 match.");

  let resolveFirst;
  let firstSignal;
  const delayedProvider = {
    id: "delayed",
    priority: 10,
    search(request, _context, signal) {
      if (request.query === "first") {
        firstSignal = signal;
        return new Promise((resolve) => {
          resolveFirst = resolve;
        });
      }
      return Promise.resolve({
        complete: true,
        providerId: "delayed",
        results: [fileResult("second.md", 1)],
        truncated: false,
      });
    },
    supports: () => true,
  };
  const cancellationController = sandbox.MetabrowserSearch.createController();
  cancellationController.registerProvider(delayedProvider);
  const publishedQueries = [];
  cancellationController.subscribe((state) => {
    if (state.request) {
      publishedQueries.push(state.request.query);
    }
  });
  const obsoleteSearch = cancellationController.search({
    match: "fuzzy",
    query: "first",
    target: "file",
  });
  await Promise.resolve();
  const currentSearch = cancellationController.search({
    match: "fuzzy",
    query: "second",
    target: "file",
  });
  const currentState = await currentSearch;
  check("new request aborts the previous signal", firstSignal?.aborted === true);
  equal(
    "current request publishes its result",
    currentState.results.map((result) => result.path),
    ["second.md"],
  );
  resolveFirst({
    complete: true,
    providerId: "delayed",
    results: [fileResult("first.md", 99)],
    truncated: false,
  });
  check("obsolete search resolves without state", (await obsoleteSearch) === null);
  check(
    "late result cannot replace current state",
    cancellationController.state() === currentState,
  );
  check(
    "obsolete completion is never published after the current result",
    publishedQueries[publishedQueries.length - 1] === "second",
    JSON.stringify(publishedQueries),
  );
  cancellationController.dispose();

  const compositionController = sandbox.MetabrowserSearch.createController({ maxResults: 3 });
  compositionController.registerProvider({
    id: "lower-priority",
    priority: 20,
    search: async () => ({
      complete: false,
      providerId: "lower-priority",
      results: [fileResult("same.md", 5), fileResult("z-last.md", 1)],
      truncated: true,
    }),
    supports: () => true,
  });
  compositionController.registerProvider({
    id: "higher-priority",
    priority: 10,
    search: async () => ({
      complete: true,
      providerId: "higher-priority",
      results: [fileResult("same.md", 8), fileResult("a-first.md", 1)],
      truncated: false,
    }),
    supports: () => true,
  });
  const composed = await compositionController.search({
    match: "fuzzy",
    query: "same",
    target: "file",
  });
  equal(
    "composition deduplicates by path and sorts stable ties by path",
    composed.results.map((result) => [result.path, result.providerId]),
    [
      ["same.md", "higher-priority"],
      ["a-first.md", "higher-priority"],
      ["z-last.md", "lower-priority"],
    ],
  );
  check("one incomplete provider keeps composition incomplete", composed.complete === false);
  check("one truncated provider keeps composition truncated", composed.truncated === true);
  compositionController.dispose();

  // Files answer first and pull requests later. Files keep the whole cap and lead, and
  // pull requests have rows of their own after them, so the late group is appended below
  // the painted rows: it never moves a file row or displaces one.
  const pullProvider = (numbers) => {
    let answer = () => {};
    return {
      answer: () => answer(),
      provider: {
        id: "pulls",
        priority: 15,
        search: () =>
          new Promise((resolve) => {
            answer = () =>
              resolve({
                complete: true,
                providerId: "pulls",
                results: numbers.map((number, index) => ({
                  id: `pull:${number}`,
                  kind: "pull",
                  label: `PR ${number}`,
                  matchRanges: [],
                  number,
                  providerId: "pulls",
                  score: numbers.length - index,
                  state: "open",
                })),
                truncated: false,
              });
          }),
      },
    };
  };
  const fileProvider = (names) => ({
    id: "files",
    priority: 10,
    search: async () => ({
      complete: true,
      providerId: "files",
      results: names.map((name, index) => fileResult(name, names.length - index)),
      truncated: false,
    }),
  });
  const rows = (state) =>
    state.results.map((result) => (result.kind === "file" ? result.path : `#${result.number}`));
  /** Search *files* and *pulls* at a cap of *maxResults*; the states published, and the last. */
  async function groupedSearchOf(maxResults, files, pulls) {
    const groupedController = sandbox.MetabrowserSearch.createController({ maxResults });
    const late = pullProvider(pulls);
    groupedController.registerProvider(fileProvider(files));
    groupedController.registerProvider(late.provider);
    const states = [];
    const unsubscribe = groupedController.subscribe((state) => {
      states.push(rows(state));
    });
    const search = groupedController.search({ match: "fuzzy", query: "x", target: "all" });
    await new Promise((resolve) => setImmediate(resolve));
    const beforePulls = states.at(-1);
    late.answer();
    const final = await search;
    unsubscribe();
    groupedController.dispose();
    return { beforePulls, final, states };
  }

  const grouped = await groupedSearchOf(4, ["a.md", "b.md", "c.md", "d.md"], [7, 8, 9]);
  equal("files paint the whole cap before pull requests answer", grouped.beforePulls, [
    "a.md",
    "b.md",
    "c.md",
    "d.md",
  ]);
  equal("pull requests are appended after the files", rows(grouped.final), [
    "a.md",
    "b.md",
    "c.md",
    "d.md",
    "#7",
    "#8",
    "#9",
  ]);
  check(
    "a late group never moves a painted row",
    grouped.states.every((state, index) =>
      grouped.states.slice(index + 1).every((later) => state.every((row, at) => later[at] === row)),
    ),
    JSON.stringify(grouped.states),
  );
  check("groups within their caps are not truncated", grouped.final.truncated === false);

  // With pull requests searched and none matching, a file query was cut to half
  // of its cap and marked truncated.
  const manyFiles = Array.from(
    { length: 100 },
    (_, index) => `f${String(index).padStart(3, "0")}.md`,
  );
  const noPulls = await groupedSearchOf(100, manyFiles, []);
  check(
    "a file query keeps its whole cap when no pull request matches",
    noPulls.final.results.length === 100 && noPulls.final.truncated === false,
    JSON.stringify({ rows: noPulls.final.results.length, truncated: noPulls.final.truncated }),
  );

  const limit = sandbox.MetabrowserSearch.PULL_RESULT_LIMIT;
  const manyPulls = Array.from({ length: limit + 5 }, (_, index) => 100 + index);
  const pastLimit = await groupedSearchOf(100, ["a.md"], manyPulls);
  check(
    "pull requests have their own rows after the files, and past them mark truncation",
    rows(pastLimit.final).length === 1 + limit &&
      rows(pastLimit.final)[0] === "a.md" &&
      pastLimit.final.truncated === true,
    JSON.stringify({ rows: rows(pastLimit.final).length, truncated: pastLimit.final.truncated }),
  );
  const pastFiles = await groupedSearchOf(4, ["a.md", "b.md", "c.md", "d.md", "e.md"], [7]);
  equal("files past the cap are cut there", rows(pastFiles.final), [
    "a.md",
    "b.md",
    "c.md",
    "d.md",
    "#7",
  ]);
  check("files past the cap mark the composition truncated", pastFiles.final.truncated === true);

  let fallbackCalls = 0;
  const fallbackController = sandbox.MetabrowserSearch.createController();
  let invalidActivationRejected = false;
  try {
    fallbackController.registerProvider({
      activation: "typo",
      id: "invalid-activation",
      search: async () => ({ complete: true, results: [], truncated: false }),
    });
  } catch (error) {
    invalidActivationRejected = error?.name === "TypeError";
  }
  check("unknown provider activation is rejected", invalidActivationRejected);
  fallbackController.registerProvider({
    id: "observed-files",
    priority: 10,
    search: async (request) => ({
      complete: false,
      providerId: "observed-files",
      results: request.query === "hit" ? [fileResult("local-hit.md", 2)] : [],
      truncated: false,
    }),
    supports: () => true,
  });
  fallbackController.registerProvider({
    activation: "fallback",
    id: "indexed-files",
    priority: 20,
    search: async () => {
      fallbackCalls += 1;
      return {
        complete: true,
        providerId: "indexed-files",
        results: [fileResult("server-hit.md", 1)],
        truncated: false,
      };
    },
    supports: () => true,
  });
  const localHit = await fallbackController.search({
    match: "fuzzy",
    query: "hit",
    target: "file",
  });
  equal(
    "a local hit does not start the deferred provider",
    localHit.results.map((result) => result.path),
    ["local-hit.md"],
  );
  check("deferred provider remains idle after a local hit", fallbackCalls === 0);
  const fallbackHit = await fallbackController.search({
    match: "fuzzy",
    query: "miss",
    target: "file",
  });
  equal(
    "an empty incomplete local batch starts the fallback provider",
    fallbackHit.results.map((result) => result.path),
    ["server-hit.md"],
  );
  check("fallback provider ran once", fallbackCalls === 1, String(fallbackCalls));
  await fallbackController.search(
    { match: "fuzzy", query: "hit", target: "file" },
    { includeFallback: true },
  );
  check("an explicit complete search includes fallback providers", fallbackCalls === 2);
  fallbackController.dispose();

  // A scan can yield while the catalog publishes several revisions. It keeps
  // one successor, and progress from a retired scan cannot replace the batch.
  const revisions = sandbox.MetabrowserSearch.createController();
  const scans = [];
  revisions.registerProvider({
    id: "local-known-files",
    search: (_request, context, signal) => {
      const scan = { ...Promise.withResolvers(), context, signal };
      scans.push(scan);
      return scan.promise;
    },
  });
  const revisionBatch = (revision, results = []) => ({
    complete: false,
    providerId: "local-known-files",
    results,
    revision,
    truncated: false,
  });
  const localOnly = (query) => ({ query, match: "fuzzy", target: "file" });
  const initialSearch = revisions.search(localOnly("docs"));
  const firstRequestId = revisions.state().requestId;
  revisions.refreshFiles(firstRequestId, 1);
  revisions.refreshFiles(firstRequestId, 2);
  check(
    "a chunked scan keeps running across catalog growth",
    scans.length === 1 && !scans[0].signal.aborted,
  );
  scans[0].resolve(revisionBatch(0));
  await new Promise(setImmediate);
  check("only the latest scheduled successor runs", scans.length === 2);
  revisions.refreshFiles(firstRequestId, 1);
  scans[1].resolve(revisionBatch(2, [fileResult("docs-new.md", 1)]));
  const byRevision = await initialSearch;
  scans[0].context.publishBatch(revisionBatch(0, [fileResult("docs-old.md", 1)]));
  check("a retired scan cannot republish", revisions.state() === byRevision && scans.length === 2);
  equal(
    "the latest catalog revision owns the result",
    byRevision.results.map((result) => result.path),
    ["docs-new.md"],
  );
  const otherSearch = revisions.search(localOnly("notes"));
  revisions.refreshFiles(firstRequestId, 3);
  check("a catalog refresh cannot target a superseding query", scans.length === 3);
  scans[2].resolve(revisionBatch(3, [fileResult("notes.md", 1)]));
  await otherSearch;
  revisions.dispose();

  const dynamicFallback = sandbox.MetabrowserSearch.createController();
  let localRevision = 0;
  const fallbackStarted = Promise.withResolvers();
  const fallbackRead = Promise.withResolvers();
  dynamicFallback.registerProvider({
    id: "local-known-files",
    search: () => revisionBatch(localRevision, localRevision ? [fileResult("local.md", 1)] : []),
  });
  dynamicFallback.registerProvider({
    activation: "fallback",
    id: "remote-files",
    search: (_request, _context, signal) => {
      fallbackStarted.resolve(signal);
      return fallbackRead.promise;
    },
  });
  const emptyThenLocal = dynamicFallback.search(localOnly("local"));
  const obsoleteFallback = await fallbackStarted.promise;
  localRevision = 1;
  dynamicFallback.refreshFiles(dynamicFallback.state().requestId, localRevision);
  const currentLocal = await emptyThenLocal;
  check("a local hit retires the implicit fallback", obsoleteFallback.aborted);
  fallbackRead.resolve({ complete: true, results: [fileResult("remote.md", 1)], truncated: false });
  await new Promise(setImmediate);
  check(
    "an obsolete fallback cannot change the current query",
    dynamicFallback.state() === currentLocal,
  );
  dynamicFallback.dispose();

  const reentrant = sandbox.MetabrowserSearch.createController();
  let revisionFromObserver = 0;
  reentrant.registerProvider({
    id: "local-known-files",
    search: () => revisionBatch(revisionFromObserver, [fileResult("stable.md", 1)]),
  });
  reentrant.subscribe((state) => {
    if (state.phase === "complete" && revisionFromObserver === 0) {
      revisionFromObserver = 1;
      reentrant.refreshFiles(state.requestId, revisionFromObserver);
    }
  });
  const staleDeliveries = [];
  reentrant.subscribe((state) => {
    if (state !== reentrant.state()) {
      staleDeliveries.push(state);
    }
  });
  const reentrantResult = await reentrant.search(localOnly("stable"));
  equal("later subscribers see only current states", staleDeliveries, []);
  equal("a reentrant refresh still completes", reentrantResult.batches[0]?.revision, 1);
  reentrant.dispose();

  // A renderer exception during asynchronous publication belongs to the
  // current search completion, including a refresh after the first completion.
  const failingController = sandbox.MetabrowserSearch.createController();
  const sibling = Promise.withResolvers();
  let siblingSignal;
  let failingRevision = 0;
  failingController.registerProvider({
    id: "local-known-files",
    search: async () => revisionBatch(failingRevision, [fileResult("visible.md", 1)]),
  });
  failingController.registerProvider({
    id: "sibling",
    supports: (request) => request.query === "pending",
    search: (_request, _context, signal) => {
      siblingSignal = signal;
      return sibling.promise;
    },
  });
  const subscriberError = new Error("fixture: could not render file row");
  const rejectWhenFilesPublish = (state) => {
    if (state.results.length > 0) {
      throw subscriberError;
    }
  };
  const unhandled = [];
  const recordUnhandled = (error) => unhandled.push(error);
  /** A detached failure must fail quickly even if it left the query unresolved. */
  const completionError = (operation) =>
    Promise.race([
      operation?.then(
        () => null,
        (error) => error,
      ),
      new Promise((resolve) => setImmediate(() => setImmediate(resolve))),
    ]);
  process.on("unhandledRejection", recordUnhandled);
  try {
    const unsubscribeFailure = failingController.subscribe(rejectWhenFilesPublish);
    const failingSearch = failingController.search(localOnly("pending"));
    check(
      "subscriber failure rejects the search and retires other jobs",
      (await completionError(failingSearch)) === subscriberError && siblingSignal?.aborted,
    );
    unsubscribeFailure();
    sibling.resolve({ complete: true, results: [], truncated: false });
    const recovered = await failingController.search(localOnly("retry"));
    const unsubscribeOnRefresh = failingController.subscribe((state) => {
      if (state.batches.some((batch) => batch.revision === 1)) {
        throw subscriberError;
      }
    });
    failingRevision = 1;
    const refresh = failingController.refreshFiles(recovered.requestId, failingRevision);
    check(
      "a late refresh delivers its subscriber failure",
      (await completionError(refresh)) === subscriberError,
    );
    check(
      "failed refresh retires its query before any further catalog change",
      failingController.refreshFiles(recovered.requestId, 2) === undefined,
    );
    unsubscribeOnRefresh();
    await new Promise(setImmediate);
    equal("subscriber failures create no unhandled rejections", unhandled, []);
  } finally {
    process.off("unhandledRejection", recordUnhandled);
    failingController.dispose();
  }

  sandbox.MetabrowserNavigationRoute = {
    displayPath(path) {
      if (path === "g1-ZG9jcw/g1-bm90ZS50eHQ") {
        return "docs/note.txt";
      }
      return path.replaceAll("%25", "%");
    },
  };
  const gitCatalog = sandbox.MetabrowserKnownFileCatalog.create();
  gitCatalog.observeNavigation("g1-ZG9jcw/g1-bm90ZS50eHQ", ".txt");
  gitCatalog.markComplete();
  const gitProvider = sandbox.MetabrowserSearch.createLocalFileProvider({
    catalog: gitCatalog,
    matcher: sandbox.MetabrowserFileFuzzyMatch,
    maxResults: 8,
    syncThreshold: 8,
  });
  const gitBatch = await gitProvider.search(
    { match: "fuzzy", query: "note", target: "file" },
    { requestId: 20 },
    new AbortController().signal,
  );
  equal(
    "GitPath search matches display names and keeps the wire identity",
    gitBatch.results.map((result) => [result.path, result.label, result.description]),
    [["g1-ZG9jcw/g1-bm90ZS50eHQ", "note.txt", "docs"]],
  );

  // Unified `#` Quick Search issue provider: offline GET mode=quick, state projection, and disabled short-circuit.
  {
    const seenIssueUrls = [];
    const issueProvider = sandbox.MetabrowserSearch.createIssueProvider({
      async fetch(url) {
        seenIssueUrls.push(String(url));
        return {
          ok: true,
          status: 200,
          async json() {
            return {
              has_issues_enabled: true,
              complete: true,
              limited: false,
              refreshing: false,
              truncated: false,
              rows: [
                { number: 101, title: "feat: add Issues tab", state: "open", state_reason: null },
                {
                  number: 99,
                  title: "chore: old task",
                  state: "closed",
                  state_reason: "not_planned",
                },
              ],
            };
          },
        };
      },
    });
    const issueController = sandbox.MetabrowserSearch.createController({ maxResults: 10 });
    issueController.registerProvider(issueProvider);
    const found = await issueController.search({
      match: "fuzzy",
      query: "#101",
      target: "all",
    });
    equal(
      "issue provider returns normalized issue results from mode=quick",
      found.results.map((r) => [r.kind, r.number, r.state]),
      [
        ["issue", 101, "open"],
        ["issue", 99, "not_planned"],
      ],
    );
    check(
      "issue provider queries offline mode=quick endpoint",
      seenIssueUrls.some(
        (u) => u.includes("/api/plugin/github/issues?") && u.includes("mode=quick"),
      ),
    );
    issueController.dispose();

    // A miss in the issues fetched so far leaves the rest unanswered, so it may not read
    // as a miss in all of them.
    async function noneFoundIn(complete) {
      const provider = sandbox.MetabrowserSearch.createIssueProvider({
        async fetch() {
          return {
            ok: true,
            status: 200,
            async json() {
              return {
                has_issues_enabled: true,
                complete,
                limited: false,
                refreshing: false,
                truncated: false,
                rows: [],
              };
            },
          };
        },
      });
      const batch = await provider.search(
        { match: "fuzzy", query: "#404", target: "all" },
        { requestId: 25 },
        new AbortController().signal,
      );
      return batch.statusMessage;
    }
    equal(
      "only a whole list of issues says that none matches",
      await noneFoundIn(true),
      "No matching issues.",
    );
    check(
      "a part of the list of issues says so when none matches",
      (await noneFoundIn(false)) !== (await noneFoundIn(true)),
    );

    let disabledCalls = 0;
    const disabledProvider = sandbox.MetabrowserSearch.createIssueProvider({
      async fetch() {
        disabledCalls += 1;
        return {
          ok: true,
          status: 200,
          async json() {
            return {
              has_issues_enabled: false,
              complete: true,
              limited: false,
              refreshing: false,
              truncated: false,
              rows: [],
            };
          },
        };
      },
    });
    const firstDisabled = await disabledProvider.search(
      { match: "fuzzy", query: "bug", target: "all" },
      { requestId: 30 },
      new AbortController().signal,
    );
    equal("disabled issues returns empty batch", firstDisabled.results, []);
    check(
      "disabled issues stops supporting subsequent searches",
      disabledProvider.supports({ match: "fuzzy", query: "bug", target: "all" }) === false &&
        disabledCalls === 1,
    );
  }

  if (failures.length > 0) {
    process.stderr.write(`${failures.join("\n")}\n`);
    process.exit(1);
  }
  process.stdout.write("OK headless search controller\n");
}

main().catch((error) => {
  process.stderr.write(`${error?.stack || error}\n`);
  process.exit(1);
});
