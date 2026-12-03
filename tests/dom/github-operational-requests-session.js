const { withOperationalRequests } = require("./operational-requests-fixture.js");
// Production controllers over stalled transports and the real document comparison keep.
// Deadlines are explicitly expired; no wall-clock sleeps or mirrored state machines.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { pathToFileURL } = require("node:url");
const root = path.resolve(__dirname, "../..");
const github = path.join(root, "src/metabrowser/builtin_plugins/github");
const shared = require("./changed-files-tree-fixture.js").changedFilesTree();
const files = require("../fixtures/github-pull-files-responses.json");
for (const answer of Object.values(files)) {
  answer.rows = answer.rows.map((row) => (typeof row === "string" ? JSON.parse(row) : row));
}
const stacks = require("../fixtures/github-stack-responses.json");
const context = { atob, btoa, TextDecoder, TextEncoder, Uint8Array };
context.window = context;
for (const name of ["navigation.js", "git-path.js"]) {
  vm.runInNewContext(
    fs.readFileSync(path.join(root, "src/metabrowser/static", name), "utf8"),
    context,
  );
}
globalThis.window = context;
const load = (name) =>
  import(pathToFileURL(path.join(github, `${name}.js`)).href).then(withOperationalRequests);
const settle = async () => {
  for (let i = 0; i < 12; i += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
};
const never = () => new Promise(() => {});
const response = (body) => ({ status: 200, etag: null, body });
const nativeSignal = globalThis.AbortSignal;
const deadlines = [];
globalThis.AbortSignal = class extends nativeSignal {
  static timeout() {
    const controller = new AbortController();
    deadlines.push(controller);
    return controller.signal;
  }
};
const expire = (controller = deadlines.at(-1)) =>
  controller.abort(new DOMException("deadline", "TimeoutError"));

async function main() {
  const { createOperationalRequests } = await load("operational-requests");
  const { readMetadata, acknowledge, waitForSignal } = createOperationalRequests(
    require("./operational-requests-fixture.js").errors,
  );
  const { createFileTreeController } = await load("pull-files-tree");
  const { createRowReadiness, createReadinessIndex } = await load("row-readiness");
  const { createComparisonKeep } = await load("comparison-prefetch");
  const { createStackController } = await load("stack-page");
  const stories = [];
  const say = (story, state) => stories.push({ story, ...state });

  // The observer bounds an uncooperative transport too; late rejection is handled.
  const late = Promise.withResolvers();
  const owner = new AbortController();
  let transport;
  const failed = readMetadata((signal) => {
    transport = signal;
    return late.promise;
  }, owner.signal);
  const reason = new DOMException("deadline", "TimeoutError");
  const rejected = assert.rejects(failed, (error) => error === reason);
  deadlines.at(-1).abort(reason);
  await rejected;
  assert.equal(transport.aborted, true);
  assert.equal(owner.signal.aborted, false);
  late.reject(new Error("late transport rejection"));
  await settle();
  const cancelled = new AbortController();
  cancelled.abort();
  let started = false;
  await assert.rejects(() =>
    readMetadata(() => {
      started = true;
      return never();
    }, cancelled.signal),
  );
  assert.equal(started, false);
  const waitOwner = new AbortController();
  const result = waitForSignal(never(), waitOwner.signal);
  const left = assert.rejects(result, (error) => error === waitOwner.signal.reason);
  waitOwner.abort();
  await left;
  const ack = acknowledge(never);
  const ackFailure = assert.rejects(ack, { name: "TimeoutError" });
  expire();
  await ackFailure;
  say("bounded wait settles uncooperative transport", {
    owner: "alive",
    lateReply: "ignored",
    cancelledAsk: "not sent",
  });

  function mountFiles() {
    const script = [];
    const sent = [];
    const timers = new Map();
    let model;
    const controller = createFileTreeController(
      {
        request: async (method, route, options) => {
          sent.push({ method, route, signal: options.signal });
          const next = script.shift();
          assert.ok(next, "every request has an answer or an explicit stall");
          return typeof next === "function" ? next(options.signal) : response(next);
        },
        schedule: (callback, ms) => {
          timers.set(callback, ms);
          return callback;
        },
        cancel: (callback) => timers.delete(callback),
        now: () => Date.parse(files.filled.fetched_at),
        isVisible: () => true,
        formatTime: String,
        formatCount: String,
        render: (next) => {
          model = next;
        },
        markAnchor() {},
        markCurrent() {},
        markMuted() {},
        page: () => null,
        open() {},
        leave() {},
        tree: shared,
      },
      { number: 106, autoExpandFiles: 300 },
    );
    return {
      controller,
      script,
      sent,
      model: () => model,
      async poll() {
        const callback = [...timers].find(([, ms]) => ms >= 1000)?.[0];
        assert.ok(callback, "the controller schedules another observation");
        timers.delete(callback);
        callback();
        await settle();
      },
    };
  }
  const fresh = mountFiles();
  fresh.script.push(never);
  fresh.controller.expand();
  await settle();
  expire();
  await settle();
  assert.equal(fresh.model().loading, false);
  assert.equal(fresh.model().notice.action, "retry");
  fresh.script.push({ ...files.comparison, number: 106 });
  await fresh.controller.retry();
  assert.equal(fresh.sent.at(-1).method, "GET");
  assert.ok(fresh.model().rows.length > 0);
  say("PR Files read times out, Retry reads immediately", {
    loading: false,
    methods: fresh.sent.map((ask) => ask.method),
    rows: fresh.model().rows.length,
  });
  const kept = fresh.model().rows;
  fresh.script.push(never);
  await fresh.poll();
  expire();
  await settle();
  assert.deepEqual(fresh.model().rows, kept);
  assert.equal(fresh.model().notice.action, "retry");
  say("failed refresh read retains the drawn files", {
    rows: kept.length,
    action: fresh.model().notice.action,
  });
  fresh.controller.dispose();

  const post = mountFiles();
  post.script.push(files.absent, never);
  post.controller.expand();
  await settle();
  assert.equal(post.sent.at(-1).method, "POST");
  const sentPost = post.sent.at(-1).signal;
  expire();
  await settle();
  assert.equal(post.model().loading, false);
  assert.equal(post.model().notice.action, "retry");
  post.script.push(() => ({ status: 202, etag: null, body: { files: files.pending } }));
  await post.controller.retry();
  assert.equal(post.sent.at(-1).method, "POST");
  say("PR Files acknowledgement settles and Retry sends the failed operation", {
    methods: post.sent.map((ask) => ask.method),
    expired: sentPost.aborted,
  });
  post.controller.dispose();
  const closed = mountFiles();
  closed.script.push(files.absent, never);
  closed.controller.expand();
  await settle();
  const admitted = closed.sent.at(-1).signal;
  closed.controller.collapse();
  assert.equal(admitted.aborted, false);
  expire();
  await settle();
  assert.equal(closed.model().expanded, false);
  closed.controller.dispose();

  const comparison = Promise.withResolvers();
  const keep = createComparisonKeep({ later: (callback) => setImmediate(callback) });
  let comparisonSignal;
  const payload = keep.read("large", (signal) => {
    comparisonSignal = signal;
    return comparison.promise;
  });
  const index = createReadinessIndex();
  const idle = new Set();
  const asked = [];
  const deps = {
    keep,
    index,
    now: () => 1000,
    isVisible: () => true,
    changed() {},
    read: async (numbers) => {
      asked.push(numbers);
      return { status: 503, body: null };
    },
    schedule: (callback) => {
      idle.add(callback);
      return callback;
    },
    cancel: (callback) => idle.delete(callback),
  };
  const runIdle = async () => {
    for (const callback of [...idle]) {
      idle.delete(callback);
      callback();
    }
    await settle();
  };
  const first = createRowReadiness(deps);
  const second = createRowReadiness(deps);
  const row = (number) => ({ number, state: "open", head: null });
  first.want([row(7)], "repo");
  await runIdle();
  assert.equal(index.isReading("repo", 7), false, "waiting for a comparison owns no row claims");
  first.dispose();
  await settle();
  assert.equal(comparisonSignal.aborted, false, "leaving quiet wait does not cancel a comparison");
  assert.equal(first.snapshot().running, null);
  second.want([row(7)], "repo");
  await runIdle();
  second.want([row(8)], "repo");
  comparison.resolve({ files: [] });
  await payload;
  await settle();
  assert.deepEqual(
    asked,
    [[8]],
    "claim only the demand that remains after the comparison finishes",
  );
  assert.equal(index.isReading("repo", 7), false);
  assert.equal(index.isReading("repo", 8), false);
  say("disposed readiness waiter releases ownership without cancelling comparison", {
    comparison: "completed",
    reads: [...asked],
    claimed: false,
  });
  second.dispose();

  let attempt = 0;
  const bounded = createRowReadiness({
    ...deps,
    index: createReadinessIndex(),
    read: async (numbers) => {
      asked.push(numbers);
      if (++attempt === 1) {
        return never();
      }
      return { status: 503, body: null };
    },
  });
  bounded.want([row(10)], "repo");
  await runIdle();
  bounded.want([row(11)], "repo");
  expire();
  await settle();
  await runIdle();
  assert.equal(attempt, 2, "one stalled read cannot retain the lane before another row");
  assert.equal(bounded.snapshot().running, null);
  say("readiness timeout releases the serial lane", { reads: asked.slice(-2), running: null });
  bounded.dispose();

  const script = [never, response(stacks.current)];
  const sent = [];
  const painted = [];
  const timers = new Map();
  const stack = createStackController(
    {
      request: async (method, _route, options) => {
        sent.push({ method, signal: options.signal });
        const next = script.shift();
        assert.ok(next);
        return typeof next === "function" ? next() : next;
      },
      now: () => 1000,
      since: () => null,
      isVisible: () => true,
      schedule: (callback, ms) => {
        timers.set(callback, ms);
        return callback;
      },
      cancel: (callback) => timers.delete(callback),
      render: (model) => painted.push(model),
    },
    { number: 70 },
  );
  const start = stack.start();
  stack.start(); // A second intent waits behind the first request.
  expire();
  await start;
  assert.equal(sent.filter((ask) => ask.method === "GET").length, 2);
  assert.equal(painted[0].error !== null, true);
  assert.equal(painted.at(-1).envelope.state, "current");
  say("stack page read expires and queued intent runs", {
    first: "read failed",
    next: painted.at(-1).envelope.state,
  });
  script.push(never);
  const leaving = stack.start();
  stack.dispose();
  await leaving;
  assert.equal(sent.at(-1).signal.aborted, true);
  assert.equal(timers.size, 0);
  say("disposing stack page releases its metadata read", { timers: 0, read: "cancelled" });

  let clock = 1000;
  let postCount = 0;
  let stackRead = stacks.pending;
  const pendingDeadlines = [];
  const pendingSignals = [];
  const pendingStack = createStackController(
    {
      request: async (method, _route, options) => {
        if (method === "GET") {
          return response(stackRead);
        }
        postCount += 1;
        pendingDeadlines.push(deadlines.at(-1));
        pendingSignals.push(options.signal);
        return never();
      },
      now: () => clock,
      since: () => null,
      isVisible: () => true,
      schedule: () => null,
      cancel() {},
      render() {},
    },
    { number: 70 },
  );
  await pendingStack.start();
  const firstBatch = postCount;
  assert.ok(firstBatch > 0);
  for (const deadline of pendingDeadlines) {
    expire(deadline);
  }
  await settle();
  clock += 100000;
  await pendingStack.start();
  assert.equal(
    postCount,
    firstBatch * 2,
    "expiry releases asking into the existing admission backoff",
  );
  pendingStack.dispose();
  assert.equal(
    pendingSignals.at(-1).aborted,
    false,
    "disposing the page leaves an already sent admission alone",
  );
  for (const deadline of pendingDeadlines) {
    expire(deadline);
  }
  await settle();
  stackRead = stacks.current;
  say("stack page acknowledgement expires independently of page disposal", {
    attempts: postCount,
    next: "existing admission backoff",
    sentWork: "not cancelled by page",
  });
  const panel = await load("pulls-panel");
  const catalogAnswers = require("../fixtures/github-pulls-panel-responses.json");
  for (const answer of Object.values(catalogAnswers)) {
    if (Array.isArray(answer.body?.rows)) {
      answer.body.rows = answer.body.rows.map((row) =>
        typeof row === "string" ? JSON.parse(row) : row,
      );
    }
  }
  const catalogScript = [never, catalogAnswers.current, catalogAnswers.more_window];
  const catalogCalls = [];
  let catalogModel;
  const catalog = panel.createPullsController(
    {
      request: async (method, route, options) => {
        if (route.includes("pulls-prefetch")) {
          return response({ prefetch: "not_due" });
        }
        catalogCalls.push({ method, signal: options.signal });
        const next = catalogScript.shift();
        assert.ok(next, `scripted catalog ${method}`);
        return typeof next === "function" ? next() : next;
      },
      schedule: () => null,
      cancel() {},
      now: () => Date.parse(catalogAnswers.current.body.fetched_at),
      isVisible: () => true,
      isOnline: () => true,
      formatTime: String,
      formatCount: String,
      render: (next) => {
        catalogModel = next;
      },
      markCurrent() {},
      markAnchor() {},
      reveal() {},
      open() {},
      filterChanged() {},
    },
    { filter: "all" },
  );
  let catalogSettled = false;
  const catalogStart = catalog.start({ shown: true }).then(() => {
    catalogSettled = true;
  });
  expire();
  await settle();
  assert.equal(catalogSettled, true, "catalog timeout releases polling ownership");
  await catalogStart;
  await catalog.start({ shown: true });
  await settle();
  assert.ok(catalogModel.rows.length > 0);
  const catalogRows = catalogModel.rows;
  catalogScript.push(never);
  let refreshSettled = false;
  const catalogRefresh = catalog.refresh().then(() => {
    refreshSettled = true;
  });
  assert.equal(catalogCalls.at(-1).method, "POST");
  expire();
  await settle();
  assert.equal(refreshSettled, true, "catalog acknowledgement releases the Refresh latch");
  await catalogRefresh;
  assert.deepEqual(catalogModel.rows, catalogRows);
  catalogScript.push(catalogAnswers.not_due);
  await catalog.refresh();
  assert.deepEqual(
    catalogCalls.map((call) => call.method),
    ["GET", "GET", "GET", "POST", "POST"],
  );
  say("Pulls catalog recovers its read and Refresh owners", {
    methods: catalogCalls.map((call) => call.method),
    rowsKept: true,
  });
  catalog.dispose();

  const { createStackController: createStacksCatalog } = await load("pull-stacks");
  const stackCatalogAnswer = {
    state: "current",
    reason: null,
    source: "https://github.com/octo/demo",
    reader: null,
    fetched_at: null,
    fresh_for_s: 300,
    refreshing: false,
    complete: true,
    last_refresh: null,
    stacks: [
      {
        number: 70,
        base_ref: "main",
        open: true,
        pulls: [7],
        titles: ["Base"],
        authors: [null],
        avatars: [null],
      },
    ],
  };
  const stackCatalogScript = [never, response(stackCatalogAnswer)];
  const stackCatalogCalls = [];
  const stackCatalogTimers = new Map();
  let now = 0;
  const stackCatalog = createStacksCatalog({
    request: async (method, _route, options) => {
      stackCatalogCalls.push({ method, signal: options.signal });
      const next = stackCatalogScript.shift();
      assert.ok(next, `scripted stacks catalog ${method}`);
      return typeof next === "function" ? next() : next;
    },
    now: () => now,
    isVisible: () => true,
    schedule: (callback, ms) => {
      stackCatalogTimers.set(callback, ms);
      return callback;
    },
    cancel: (callback) => stackCatalogTimers.delete(callback),
  });
  const hidden = stackCatalog.watch(() => {}, false, true);
  const shown = stackCatalog.watch(() => {});
  assert.equal(stackCatalogCalls.length, 1, "visible reader joins the ahead read");
  expire();
  await settle();
  assert.equal(stackCatalogCalls.length, 2, "expired read-ahead releases the visible reader");
  assert.equal(stackCatalog.snapshot(), stackCatalogAnswer);
  now = 301000;
  stackCatalogScript.push({ status: 304, body: null, etag: null }, never);
  const pollCatalog = async () => {
    const callback = stackCatalogTimers.keys().next().value;
    assert.ok(callback, "stacks catalog continues polling");
    stackCatalogTimers.delete(callback);
    callback();
    await settle();
  };
  await pollCatalog();
  assert.equal(stackCatalogCalls.at(-1).method, "POST");
  const admission = stackCatalogCalls.at(-1).signal;
  expire();
  await settle();
  assert.equal(stackCatalogTimers.size, 1);
  assert.equal(
    stackCatalog.snapshot(),
    stackCatalogAnswer,
    "timeout retains positive stack membership",
  );
  stackCatalogScript.push({ status: 304, body: null, etag: null });
  await pollCatalog();
  assert.equal(stackCatalogCalls.at(-1).method, "GET");
  hidden.dispose();
  shown.dispose();
  say("stacks catalog releases ahead-read and acknowledgement latches", {
    methods: stackCatalogCalls.map((call) => call.method),
    membershipKept: true,
    expired: admission.aborted,
  });
  process.stdout.write(`${JSON.stringify(stories, null, 2)}\n`);
}
main()
  .catch((error) => {
    console.error(error);
    process.exitCode = 1;
  })
  .finally(() => {
    globalThis.AbortSignal = nativeSignal;
  });
