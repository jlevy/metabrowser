// The production pull controller, its SDK waits, and record envelopes from the real routes.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { manualDeadlines } = require("./request-deadlines.js");
const { requestErrors } = require("./operational-requests-fixture.js");

async function run() {
  const { createPullController } = await import(
    "../../src/metabrowser/builtin_plugins/github/pull-page.js"
  );
  const { current } = JSON.parse(
    fs.readFileSync(path.join(__dirname, "../fixtures/github-pull-page-responses.json")),
  );
  const body = { ...current.body, probe_every_s: null };
  const clock = manualDeadlines();
  const calls = [];
  const paints = [];
  const timers = new Map();
  let reply;
  function page(reader) {
    return createPullController(
      {
        errors: requestErrors(() => clock.signals),
        async request(method, route, options) {
          const response = reply;
          calls.push({ method, route, signal: options.signal });
          return {
            status: method === "GET" ? 200 : 202,
            etag: '"record"',
            body: await response.json(),
          };
        },
        render(model) {
          paints.push(model);
        },
        renderMarkdown() {},
        schedule(callback, delay, kind) {
          timers.set(callback, { delay, kind });
          return callback;
        },
        cancel: (callback) => timers.delete(callback),
        now: () => Date.parse("2026-09-17T12:00:30Z"),
        isVisible: () => true,
      },
      { number: body.number, tab: "conversation", reader },
    );
  }
  const held = Promise.withResolvers();
  reply = { json: () => held.promise };
  const record = page(null);
  const first = record.start();
  clock.expireLast();
  await first;
  assert.equal(paints.at(-1).contentReady, true);
  assert.equal(paints.at(-1).retryRead, true);
  assert.equal(paints.at(-1).canRefresh, true);
  reply = Response.json(body);
  const retry = record.requestRefresh();
  assert.equal(paints.at(-1).canRefresh, false);
  assert.equal(paints.at(-1).revalidating, true);
  await retry;
  const title = paints.at(-1).pull.title;
  assert.deepEqual(
    calls.map((call) => call.method),
    ["GET", "GET"],
  );
  held.reject(new Error("the expired body eventually failed"));
  const waiting = Promise.withResolvers();
  reply = { json: () => waiting.promise };
  const post = record.requestRefresh();
  const sent = calls.at(-1);
  clock.expireLast();
  await post;
  assert.equal(sent.method, "POST");
  assert.equal(paints.at(-1).pull.title, title);
  assert.equal(paints.at(-1).refreshFailed, true);
  const poll = [...timers].find(([, timer]) => timer.delay === 0 && !timer.kind);
  assert.ok(poll, "uncertain admission scheduled no immediate record read");
  reply = Response.json({ ...body, refreshing: true });
  timers.delete(poll[0]);
  poll[0]();
  await new Promise(setImmediate);
  assert.deepEqual(
    calls.map((call) => call.method),
    ["GET", "GET", "POST", "GET"],
  );
  assert.equal(paints.at(-1).refreshFailed, false);
  waiting.resolve({ pull: { ...body, record: null } });
  await new Promise(setImmediate);
  assert.equal(paints.at(-1).pull.title, title);
  record.dispose();

  // A new page can leave a sent admission before the server acknowledges it.
  reply = Response.json(body);
  const leaving = page(null);
  await leaving.start();
  const late = Promise.withResolvers();
  reply = { json: () => late.promise };
  const acknowledgement = leaving.requestRefresh();
  const admission = calls.at(-1);
  const renders = paints.length;
  leaving.dispose();
  await acknowledgement;
  assert.equal(admission.signal.aborted, false);
  late.resolve({ pull: body });
  await new Promise(setImmediate);
  assert.equal(paints.length, renders);

  const selected = Promise.withResolvers();
  let abandoned = 0;
  const joined = page({
    pending: selected.promise,
    initial: null,
    fetchAfterMs: 0,
    abandon() {
      abandoned++;
    },
  });
  reply = Response.json(body);
  const opened = joined.start();
  clock.expireLast();
  await opened;
  assert.equal(abandoned, 1);
  assert.equal(paints.at(-1).pull.title, title);
  const unread = Promise.withResolvers();
  reply = { json: () => unread.promise };
  const owned = joined.poll();
  const read = calls.at(-1);
  joined.dispose();
  await owned;
  assert.equal(read.signal.aborted, true);
  const afterDispose = paints.length;
  unread.resolve(null);
  selected.resolve(null);
  await new Promise(setImmediate);
  assert.equal(paints.length, afterDispose);
  console.log(
    JSON.stringify({
      requests: calls.map((call) => call.method),
      keptRecord: title,
      disposedReadAborted: read.signal.aborted,
      sentAskAborted: admission.signal.aborted,
      abandonedSelections: abandoned,
    }),
  );
}

run().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
