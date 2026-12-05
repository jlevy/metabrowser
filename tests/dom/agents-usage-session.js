// Range changes, the held clock, stale replies and disposal use the real meter state.
// Only its I/O, page visibility and timer are replaced.
const assert = require("node:assert/strict");

async function run() {
  const { createUsageState, DEFAULT_HISTORY_RANGE } = await import(
    "../../src/metabrowser/builtin_plugins/agents/usage-state.js"
  );
  const { clockBins, expandedCeiling, packetParts } = await import(
    "../../src/metabrowser/builtin_plugins/agents/usage-model.js"
  );
  const requests = [];
  const painted = [];
  const states = [];
  const timers = new Set();
  const state = createUsageState(
    "both",
    {
      now: () => 0,
      isVisible: () => true,
      subscribeVisibility: () => () => {},
      setTimer: (callback) => {
        timers.add(callback);
        return callback;
      },
      clearTimer: (callback) => timers.delete(callback),
    },
    {
      fetch: (params, signal) =>
        new Promise((resolve) => requests.push({ params, signal, resolve })),
      live: (usage) => painted.push(`meter ${usage.now}`),
      history: async (usage) => painted.push(`history ${usage.range} at ${usage.now}`),
      following: (on) => states.push(on ? "following" : "paused"),
      chosen: (range) => states.push(range),
      error: () => assert.fail("unexpected route failure"),
      historyStatus: () => {},
    },
  );
  const answer = (index, now) =>
    requests[index].resolve({ range: requests[index].params.range, now, bucket_seconds: 5 });
  const first = state.start();
  answer(0, 101);
  await new Promise(setImmediate);
  assert.equal(requests[1].params.range, DEFAULT_HISTORY_RANGE);
  answer(1, 101);
  await first;
  state.toggle();
  assert.equal(timers.size, 0);
  state.choose("7d");
  state.choose("5m");
  assert.ok(requests[2].signal.aborted);
  answer(2, 999);
  answer(3, 101);
  await new Promise(setImmediate);
  assert.equal(requests[3].params.now, 101, "a paused range holds the observation clock");
  state.toggle();
  answer(4, 107);
  await new Promise(setImmediate);
  answer(5, 107);
  await new Promise(setImmediate);
  state.choose("live");
  state.choose("live");
  await new Promise(setImmediate);
  const paintedBeforeDispose = [...painted];
  state.choose("30d");
  state.dispose();
  assert.ok(requests[6].signal.aborted);
  answer(6, 111);
  await new Promise(setImmediate);
  assert.deepEqual(painted, paintedBeforeDispose);
  assert.ok(!painted.some((line) => line.includes("999")));
  assert.equal(timers.size, 0);
  const sample = {
    start: 41,
    now: 101,
    bucket_seconds: 5,
    buckets: [
      {
        start: 100,
        responses: 3,
        input: 7,
        output: 11,
        segments: [
          { input: 4, output: 3 },
          { input: 0, output: 6 },
        ],
        segments_omitted: 1,
      },
    ],
  };
  const bins = clockBins(sample);
  const ceilings = [10];
  for (const peak of [7, 23, 2, 101, 0]) {
    ceilings.push(expandedCeiling(ceilings.at(-1), peak));
  }
  assert.deepEqual(ceilings, [10, 10, 40, 40, 160, 160]);
  assert.equal(bins.length, 13);
  const parts = Object.fromEntries(
    ["responses", "input", "output"].map((metric) => {
      const packet = packetParts(bins.at(-1), metric);
      assert.equal(
        packet.reduce((a, b) => a + b, 0),
        sample.buckets[0][metric],
      );
      return [metric, packet];
    }),
  );
  console.log(
    JSON.stringify(
      {
        states,
        requests: requests.map(({ params, signal }) => ({ ...params, cancelled: signal.aborted })),
        painted,
        window: [bins[0].start, bins.at(-1).start],
        emptyBins: bins.filter((b) => !b.responses).length,
        ceilings,
        parts,
      },
      null,
      2,
    ),
  );
}
run().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
