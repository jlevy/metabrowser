const { withOperationalRequests } = require("./operational-requests-fixture.js");
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
(async () => {
  const { createStackController, createStackIndex, stackMembership, stackCaption, memberRoute } =
    await import(
      pathToFileURL(
        path.resolve(__dirname, "../../src/metabrowser/builtin_plugins/github/pull-stacks.js"),
      ).href
    ).then(withOperationalRequests);
  const identity = { source: "https://github.com/octo/demo", reader: "gh:octo-reader" };
  const cached = {
    ...identity,
    state: "current",
    reason: null,
    fetched_at: "2026-09-17T12:00:00Z",
    fresh_for_s: 300,
    refreshing: false,
    last_refresh: null,
    complete: true,
    stacks: [
      {
        number: 286,
        base_ref: "main",
        open: true,
        pulls: [7, 8, 9],
        titles: ["Base", "Middle", "Top"],
        authors: ["octo", null, "octo"],
        avatars: [null, null, null],
      },
      {
        number: 900,
        base_ref: "topic",
        open: true,
        pulls: [9, 10],
        titles: ["Top", "Next"],
        authors: ["octo", "octo"],
        avatars: [null, null],
      },
    ],
  };
  const index = createStackIndex(cached);
  assert.deepEqual(stackCaption(index, identity, 8), {
    text: "2/3",
    hint: "Stack #286, position 2 of 3",
    parts: [{ position: "2/3", stack: null }],
  });
  // A badge names every stack but its first, by the Layers glyph and its number, so two
  // positions never read alike (docs/design-system.md, "Stacks"); under a stack's row, that
  // stack comes first.
  assert.deepEqual(stackCaption(index, identity, 9), {
    text: "3/3 · 900 1/2",
    hint: "Stack #286, position 3 of 3; Stack #900, position 1 of 2",
    parts: [
      { position: "3/3", stack: null },
      { position: "1/2", stack: 900 },
    ],
  });
  assert.deepEqual(stackCaption(index, identity, 9, 900), {
    text: "1/2 · 286 3/3",
    hint: "Stack #900, position 1 of 2; Stack #286, position 3 of 3",
    parts: [
      { position: "1/2", stack: null },
      { position: "3/3", stack: 286 },
    ],
  });
  assert.deepEqual(stackCaption(index, identity, 8, 286), stackCaption(index, identity, 8));
  assert.equal(stackCaption(index, { ...identity, reader: "gh:other" }, 8), null);

  assert.deepEqual(
    stackMembership(index, identity, 8).map((stack) => stack.number),
    [286],
  );
  assert.deepEqual(
    stackMembership(index, identity, 9).map((stack) => stack.number),
    [286, 900],
  );
  assert.deepEqual(stackMembership(index, { ...identity, reader: "gh:other" }, 8), []);
  assert.deepEqual(
    stackMembership(index, { ...identity, source: "https://github.com/octo/other" }, 8),
    [],
  );
  assert.deepEqual(stackMembership(index, null, 8), []);
  assert.deepEqual(memberRoute(9, "files"), {
    number: 9,
    tab: "files",
    reader: { fetchAfterMs: 0, initial: null },
  });
  assert.deepEqual(memberRoute(9, "checks"), {
    number: 9,
    tab: "checks",
    reader: { fetchAfterMs: 0, initial: null },
  });
  let clock = Date.parse("2026-09-17T12:00:00Z");
  const timers = new Map();
  let nextTimer = 0;
  const calls = [];
  const pending = [];
  const controller = createStackController({
    request(method, route, options) {
      calls.push({ method, route, options });
      return new Promise((resolve) => pending.push(resolve));
    },
    now: () => clock,
    schedule(callback, delay) {
      const id = ++nextTimer;
      timers.set(id, { callback, delay });
      return id;
    },
    cancel(id) {
      timers.delete(id);
    },
    isVisible: () => true,
  });
  const seen = [];
  const first = controller.watch((value) => seen.push(value));
  const second = controller.watch(() => {});
  assert.equal(calls.length, 1, "two consumers share one read");
  const settle = async () => {
    await new Promise((resolve) => setImmediate(resolve));
  };
  pending.shift()({ status: 200, body: cached, etag: "v1" });
  await settle();
  assert.equal(calls.length, 1, "fresh cached stacks do not ask GitHub");
  assert.equal(seen.at(-1).byPull.get(8)[0].number, 286);
  const tick = async () => {
    const [id, timer] = timers.entries().next().value;
    timers.delete(id);
    timer.callback();
    await settle();
  };
  clock += 301000;
  await tick();
  pending.shift()({ status: 304, body: null, etag: "v1" });
  await settle();
  assert.equal(calls.at(-1).method, "POST");
  assert.equal(calls.at(-1).route, "/api/plugin/github/stacks-refresh");
  const failed = {
    ...cached,
    state: "stale",
    fresh_for_s: 0,
    last_refresh: {
      outcome: "network_error",
      message: "Offline",
      reset_at: null,
      at: new Date(clock).toISOString(),
    },
  };
  pending.shift()({ status: 200, body: { refresh: "not_due", stacks: failed }, etag: null });
  await settle();
  assert.equal(
    seen.at(-1).byPull.get(8)[0].number,
    286,
    "failed refresh preserves cached membership",
  );
  await tick();
  pending.shift()({ status: 200, body: failed, etag: "v3" });
  await settle();
  assert.equal(
    calls.filter((call) => call.method === "POST").length,
    1,
    "failure window prevents retry loops",
  );
  first.dispose();
  second.dispose();
  assert.equal(timers.size, 0);
  const reopened = controller.watch(() => {});
  const old = pending.shift();
  const oldSignal = calls.at(-1).options.signal;
  reopened.dispose();
  assert.equal(oldSignal.aborted, true);
  const again = controller.watch(() => {});
  assert.equal(calls.at(-1).method, "GET", "new owner reads without waiting for aborted request");
  pending.shift()({ status: 200, body: { ...cached, reader: "gh:new", stacks: [] }, etag: "new" });
  await settle();
  old({ status: 200, body: cached, etag: "old" });
  await settle();
  assert.equal(
    controller.snapshot().reader,
    "gh:new",
    "stale completion cannot overwrite new owner",
  );
  again.dispose();
  const beforeHidden = calls.length;
  const hidden = controller.watch(() => {}, false);
  assert.equal(calls.length, beforeHidden, "a hidden panel starts no optional read");
  hidden.setShown(true);
  pending.shift()({
    status: 200,
    etag: "missing",
    body: {
      ...cached,
      state: "absent",
      reason: "gh_stack_missing",
      reader: null,
      stacks: [],
      fresh_for_s: 300,
    },
  });
  await settle();
  assert.equal(
    calls.length,
    beforeHidden + 1,
    "unavailable optional tooling respects remaining backoff",
  );
  assert.equal(timers.size, 0, "missing optional tooling does not create a permanent poll loop");
  hidden.dispose();
  for (const failure of [
    new Error("the initial stack read failed"),
    { status: 503, body: null, etag: null },
    { status: 200, body: { malformed: true }, etag: null },
  ]) {
    const coldTimers = new Map();
    const coldCalls = [];
    const coldSeen = [];
    const cold = createStackController({
      request(method, route) {
        coldCalls.push({ method, route });
        if (coldCalls.length <= 2) {
          return failure instanceof Error ? Promise.reject(failure) : Promise.resolve(failure);
        }
        return Promise.resolve({ status: 200, body: cached, etag: "recovered" });
      },
      now: () => clock,
      schedule(callback, delay) {
        coldTimers.set(callback, delay);
        return callback;
      },
      cancel(timer) {
        coldTimers.delete(timer);
      },
      isVisible: () => true,
    });
    const reading = cold.watch((value) => coldSeen.push(value));
    await settle();
    assert.equal(cold.snapshot(), null);
    assert.equal(coldCalls.length, 1);
    assert.deepEqual([...coldTimers.values()], [30000], "initial failures retry at a bounded pace");
    reading.setShown(false);
    assert.equal(coldTimers.size, 0, "hiding cancels the cold retry");
    assert.equal(coldCalls.length, 1, "a hidden reader starts no retry");
    reading.setShown(true);
    await settle();
    assert.equal(coldCalls.length, 2, "showing resumes the cache read");
    assert.deepEqual([...coldTimers.values()], [30000]);
    const retry = coldTimers.keys().next().value;
    coldTimers.delete(retry);
    clock += 30000;
    retry();
    await settle();
    assert.equal(coldCalls.length, 3, "the scheduled retry recovers without another reader event");
    assert.ok(
      coldCalls.every(
        (call) => call.method === "GET" && call.route === "/api/plugin/github/stacks",
      ),
      "cold retries never start provider work",
    );
    assert.equal(coldSeen.at(-1).byPull.get(8)[0].number, 286);
    assert.deepEqual([...coldTimers.values()], [30000]);
    reading.dispose();
    assert.equal(coldTimers.size, 0, "disposal cancels the recovered poll");
  }
  // A hidden reader that reads ahead, a Pulls tab warmed behind the Files tab, reads the held
  // snapshot once, so it orders its rows by stack: no refresh, which may read GitHub, and no
  // poll. Shown later, it polls as a shown reader does.
  const aheadTimers = new Map();
  const aheadCalls = [];
  const aheadSeen = [];
  const ahead = createStackController({
    request(method, route) {
      aheadCalls.push({ method, route });
      return Promise.resolve({ status: 200, body: { ...cached, fresh_for_s: 0 }, etag: "v1" });
    },
    now: () => clock,
    schedule(callback, delay) {
      aheadTimers.set(callback, delay);
      return callback;
    },
    cancel(timer) {
      aheadTimers.delete(timer);
    },
    isVisible: () => true,
  });
  const warmed = ahead.watch((value) => aheadSeen.push(value), false, true);
  await settle();
  assert.deepEqual(
    aheadCalls.map((call) => `${call.method} ${call.route}`),
    ["GET /api/plugin/github/stacks"],
    "a hidden reader reading ahead reads the held snapshot once",
  );
  assert.equal(aheadSeen.at(-1).byPull.get(8)[0].number, 286);
  assert.equal(aheadTimers.size, 0, "reading ahead schedules nothing");
  const hiddenOnly = ahead.watch(() => {}, false, false);
  await settle();
  assert.equal(aheadCalls.length, 1, "a hidden reader that does not read ahead reads nothing");
  hiddenOnly.dispose();
  warmed.setShown(true);
  await settle();
  assert.deepEqual(
    aheadCalls.slice(1).map((call) => `${call.method} ${call.route}`),
    ["GET /api/plugin/github/stacks", "POST /api/plugin/github/stacks-refresh"],
    "shown, it reads as a shown reader does, and asks for the refresh that is due",
  );
  assert.equal(aheadTimers.size, 1, "and polls");
  warmed.dispose();
  // A pause, another reader hidden while the read ahead is on its way, leaves it to finish:
  // abandoned, it would show as a failed request, and it is one cache read.
  const slowSignals = [];
  const slowAnswers = [];
  const slow = createStackController({
    request(_method, _route, options) {
      slowSignals.push(options.signal);
      return new Promise((resolve) => slowAnswers.push(resolve));
    },
    now: () => clock,
    schedule: () => 0,
    cancel() {},
    isVisible: () => true,
  });
  const slowSeen = [];
  const slowAhead = slow.watch((value) => slowSeen.push(value), false, true);
  const other = slow.watch(() => {}, false);
  other.setShown(false);
  await settle();
  assert.equal(slowSignals[0].aborted, false, "a pause leaves the read ahead to finish");
  slowAnswers[0]({ status: 200, body: cached, etag: "v1" });
  await settle();
  assert.equal(slowSeen.at(-1).byPull.get(8)[0].number, 286, "and holds what it read");
  other.dispose();
  slowAhead.dispose();
  const noRepository = controller.watch(() => {});
  pending.shift()({
    status: 200,
    etag: "not-github",
    body: { ...cached, state: "absent", reason: "not_github", reader: null, stacks: [] },
  });
  await settle();
  assert.equal(timers.size, 0, "a non-GitHub source does not poll optional stacks");
  noRepository.dispose();
  console.log(
    JSON.stringify({
      rowCaptions: {
        single: stackCaption(index, identity, 8),
        shared: stackCaption(index, identity, 9),
        foreign: stackCaption(index, { ...identity, reader: "gh:other" }, 8),
      },
      authoritativeMembership: true,
      multipleStacks: true,
      identityGuard: true,
      tabAndReaderIntent: true,
      sharedRead: true,
      failureRetention: true,
      retryWindow: true,
      disposal: true,
      lateOwnerGuard: true,
      initialFailureRetry: true,
      hiddenReadAhead: true,
    }),
  );
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
