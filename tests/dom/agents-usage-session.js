// Browserless session: usage 3-arc OKLCH palette, plot geometry, request state machine,
// SSE nudges, optional pricing params, and Human/Automated overview roster grouping.
const assert = require("node:assert/strict");

const emitWarning = process.emitWarning;
process.emitWarning = (warning, ...rest) => {
  if (String(warning).includes("is not specified and it doesn't parse as CommonJS")) {
    return;
  }
  emitWarning.call(process, warning, ...rest);
};

async function checkUsagePalette() {
  const { FakeDocument } = require("./key-reveal-dom.js");
  const { createSdkSandbox } = require("./sdk-sandbox.js");
  const { paintUsageTone } = await import(
    "../../src/metabrowser/builtin_plugins/agents/usage-colors.js"
  );
  const { metabrowser } = createSdkSandbox();
  const document = new FakeDocument();
  document.defaultView.metabrowser = {
    ...metabrowser,
    fileTypes: {
      ...metabrowser.fileTypes,
      distributionColor(key) {
        if (key === "family:go") {
          return Object.freeze({ light: "oklch(0.6 0.1 224)", dark: "oklch(0.8 0.1 224)" });
        }
        return null;
      },
    },
  };
  const mark = document.createElement("i");
  paintUsageTone(mark, { family: "go", strength: 100 });
  assert.equal(mark.style.getPropertyValue("--mb-distribution-color-light"), "oklch(0.6 0.1 224)");
  assert.equal(mark.style.getPropertyValue("--mb-distribution-color-dark"), "oklch(0.8 0.1 224)");

  const shaded = document.createElement("i");
  paintUsageTone(shaded, { family: "go", strength: 80 });
  assert.ok(
    shaded.style.getPropertyValue("--mb-distribution-color-light").includes("oklch(0.6 0.1 224)"),
  );

  for (const tone of [null, { family: "missing", strength: 100 }]) {
    const neutral = document.createElement("i");
    paintUsageTone(neutral, tone);
    assert.ok(neutral.classList.contains("mb-distribution-other"));
    assert.equal(neutral.style.getPropertyValue("--mb-distribution-color-light"), "");
  }
  document.defaultView = null;
  const detached = document.createElement("i");
  paintUsageTone(detached, { family: "go", strength: 100 });
  assert.ok(detached.classList.contains("mb-distribution-other"));
}

async function run() {
  await checkUsagePalette();
  const { createUsageState, DEFAULT_HISTORY_RANGE, USAGE_POLL_MS } = await import(
    "../../src/metabrowser/builtin_plugins/agents/usage-state.js"
  );
  const { PROGRESS_POLL_MS } = await import(
    "../../src/metabrowser/builtin_plugins/agents/poller.js"
  );
  const {
    clockBins,
    DEFAULT_LIVE_BUCKET,
    expandedCeiling,
    meterCeilings,
    meterStartCeilings,
    packetParts,
    perMinute,
    RANGES,
  } = await import("../../src/metabrowser/builtin_plugins/agents/usage-model.js");
  const { createModelTones, describeModel, modelTone, usageModelLabel } = await import(
    "../../src/metabrowser/builtin_plugins/agents/usage-colors.js"
  );
  const { sessionGroupsHtml } = await import(
    "../../src/metabrowser/builtin_plugins/agents/session-rows.js"
  );
  const { createSdkSandbox } = require("./sdk-sandbox.js");

  assert.ok(RANGES.includes("all"), "all-time range is available");

  // Three disjoint provider arcs: warm Claude, botanical Gemini/Antigravity, cool OpenAI/Codex.
  const claudeDesc = describeModel({ agent: "claude", model: "claude-sonnet-4-6" });
  const geminiDesc = describeModel({ agent: "antigravity", model: "gemini-2.5-pro" });
  const openaiDesc = describeModel({ agent: "codex", model: "gpt-5" });
  assert.equal(claudeDesc.provider, "claude");
  assert.equal(geminiDesc.provider, "gemini");
  assert.equal(openaiDesc.provider, "openai");
  const claudeSet = new Set(claudeDesc.hues);
  const geminiSet = new Set(geminiDesc.hues);
  const openaiSet = new Set(openaiDesc.hues);
  assert.equal(claudeSet.size, 5);
  assert.equal(geminiSet.size, 5);
  assert.equal(openaiSet.size, 5);
  assert.equal([...claudeSet].filter((h) => geminiSet.has(h) || openaiSet.has(h)).length, 0);
  assert.equal([...geminiSet].filter((h) => openaiSet.has(h)).length, 0);
  assert.ok(
    modelTone({ agent: "gemini", model: "gemini-2.5-flash" }).strength <
      modelTone({ agent: "gemini", model: "gemini-2.5-pro" }).strength,
    "compact flash sits below large pro within botanical arc",
  );

  const namedModels = [
    { agent: "codex", model: "codex-auto-review" },
    { agent: "codex", model: "gpt-6.2-astra" },
    { agent: "claude", model: "anthropic/CLAUDE-4.6-SONNET" },
    { agent: "antigravity", model: "gemini-2.5-pro" },
  ];
  assert.deepEqual(
    namedModels.map((group) => usageModelLabel(group, namedModels)),
    namedModels.map((group) => group.model),
  );
  const shared = { agent: "claude", model: namedModels[1].model };
  const ambiguous = [...namedModels, shared];
  assert.equal(usageModelLabel(namedModels[1], ambiguous), "gpt-6.2-astra (Codex)");
  assert.equal(usageModelLabel(shared, ambiguous), "gpt-6.2-astra (Claude Code)");
  assert.equal(usageModelLabel({ agent: "gemini", model: null }), "Gemini CLI");
  assert.equal(usageModelLabel({ agent: "antigravity", model: null }), "Antigravity");

  const palette = createModelTones();
  const assigned = palette.assign(namedModels);
  assert.equal(
    new Set([...assigned.values()].map((t) => JSON.stringify(t))).size,
    namedModels.length,
    "distinct tones across all providers",
  );
  assert.deepEqual(
    createModelTones().assign([...namedModels].reverse()),
    assigned,
    "order-independent tone reservation",
  );

  // State machine: live polling, SSE nudge, history range/pricing, bucket switching, disposal.
  const requests = [];
  const painted = [];
  const states = [];
  const timers = new Map();
  let visible = true;
  const listeners = new Set();
  const historyFailures = [];
  let historyLoadingCount = 0;

  async function tick(delay) {
    const scheduled = [...timers].filter(([, ms]) => ms === delay);
    assert.equal(scheduled.length, 1);
    const [[timer]] = scheduled;
    timers.delete(timer);
    timer();
    await new Promise(setImmediate);
  }

  const state = createUsageState(
    "both",
    {
      now: () => 0,
      isVisible: () => visible,
      subscribeVisibility: (fn) => {
        listeners.add(fn);
        return () => listeners.delete(fn);
      },
      setTimer: (callback, delay) => {
        timers.set(callback, delay);
        return callback;
      },
      clearTimer: (callback) => timers.delete(callback),
    },
    {
      fetch: (params, signal) =>
        new Promise((resolve, reject) => requests.push({ params, signal, resolve, reject })),
      live: (usage) => painted.push(`meter ${usage.now}`),
      history: async (usage) => painted.push(`history ${usage.range} at ${usage.now}`),
      following: (on) => states.push(on ? "history following" : "history paused"),
      chosen: (range) => states.push(range),
      bucketChosen: (bucket) => states.push(`bar interval ${bucket}`),
      error: () => assert.fail("unexpected route failure"),
      historyStatus: (message, preserveCharts = false, reading = false) => {
        if (reading) {
          historyLoadingCount += 1;
        } else {
          historyFailures.push({ message, preserveCharts });
        }
      },
    },
  );
  const answer = (index, now, historyState = "ready") => {
    const range = requests[index].params.range;
    requests[index].resolve({
      range,
      now,
      bucket_seconds: 5,
      coverage: range === "live" ? {} : { history_state: historyState },
    });
  };
  const latestRequest = () => requests.length - 1;

  const first = state.start();
  assert.equal(requests[0].params.bucket, DEFAULT_LIVE_BUCKET);
  answer(0, 101);
  await new Promise(setImmediate);
  assert.equal(requests[1].params.range, DEFAULT_HISTORY_RANGE);
  assert.equal(requests[1].params.pricing, undefined, "short ranges omit pricing=1");
  answer(1, 101);
  await first;
  await new Promise(setImmediate);

  // SSE nudge triggers an immediate live read between ticks.
  state.nudgeLive();
  assert.deepEqual(requests.at(-1).params, { folder: "both", range: "live", bucket: "5s" });
  answer(latestRequest(), 102);
  await new Promise(setImmediate);

  // Pause history, advance meter, switch to cold range (requests pricing=1) then short range.
  state.toggleHistory();
  await tick(USAGE_POLL_MS);
  answer(latestRequest(), 107);
  await new Promise(setImmediate);
  state.choose("7d");
  assert.equal(requests.at(-1).params.pricing, "1", "cold ranges request optional pricing=1");
  state.choose("5m");
  assert.ok(requests[4].signal.aborted);
  answer(4, 999);
  answer(5, 101);
  await new Promise(setImmediate);
  assert.equal(requests[5].params.now, 101, "paused range holds the history clock");

  // Resume following and switch live bucket interval cleanly.
  state.toggleHistory();
  answer(latestRequest(), 107);
  await new Promise(setImmediate);
  state.chooseBucket("30s");
  const replacedInterval = requests.at(-1);
  state.chooseBucket("10s");
  assert.ok(replacedInterval.signal.aborted);
  answer(latestRequest(), 114);
  await new Promise(setImmediate);

  // Hidden visibility pauses both pollers; disposal aborts in-flight work.
  state.choose("all");
  assert.equal(requests.at(-1).params.pricing, "1");
  answer(latestRequest(), 114, "indexing");
  await new Promise(setImmediate);
  visible = false;
  const beforeHidden = requests.length;
  await tick(USAGE_POLL_MS);
  await tick(PROGRESS_POLL_MS);
  assert.equal(requests.length, beforeHidden);
  visible = true;
  for (const listener of listeners) {
    listener();
  }
  const lastBeforeDispose = latestRequest();
  state.dispose();
  assert.ok(requests[lastBeforeDispose].signal.aborted);
  assert.equal(timers.size, 0);

  // Stale-while-revalidate cache hydration: returning to a previously viewed folder paints
  // cached live + range history immediately without a loading flash, skips redundant history
  // repaint on bucket switches, and resumes indexing ranges automatically.
  const cachedLive = {
    range: "live",
    now: 200,
    bucket_seconds: 5,
    latest: { id: "r1" },
    coverage: {},
  };
  const cached15m = {
    range: "15m",
    now: 200,
    bucket_seconds: 60,
    totals: { responses: 12, input: 1000, output: 200 },
    coverage: { history_state: "ready" },
  };
  const cached24h = {
    range: "24h",
    now: 200,
    bucket_seconds: 1800,
    totals: { responses: 99, input: 9000, output: 1000 },
    coverage: { history_state: "ready" },
  };
  const cacheRequests = [];
  const cachePainted = [];
  let cacheLoadingFlashes = 0;
  let lastSnapshot = null;
  const cachedState = createUsageState(
    "both",
    {
      now: () => 0,
      isVisible: () => true,
      subscribeVisibility: () => () => {},
      setTimer: () => 1,
      clearTimer: () => {},
    },
    {
      fetch: (params, signal) =>
        new Promise((resolve, reject) => cacheRequests.push({ params, signal, resolve, reject })),
      live: (usage) => cachePainted.push(`live:${usage.now}`),
      history: async (usage) => cachePainted.push(`history:${usage.range}:${usage.now}`),
      following: () => {},
      chosen: () => {},
      bucketChosen: () => {},
      error: () => assert.fail("unexpected cache route failure"),
      historyStatus: (_message, _preserve, reading) => {
        if (reading) {
          cacheLoadingFlashes += 1;
        }
      },
    },
    {
      cache: {
        range: "15m",
        bucket: "5s",
        live: cachedLive,
        historyByRange: { "15m": cached15m, "24h": cached24h },
      },
      onSnapshot: (snap) => {
        lastSnapshot = snap;
      },
    },
  );
  const startCached = cachedState.start();
  assert.deepEqual(
    cachePainted,
    ["live:200", "history:15m:200"],
    "paints cached live and history on mount",
  );
  assert.equal(cacheLoadingFlashes, 0, "cached mount emits no loading flash");
  cacheRequests[0].resolve({ ...cachedLive, now: 202 });
  await startCached;
  assert.equal(
    cacheRequests.length,
    2,
    "stale-while-revalidate performs one background history check on initial mount",
  );
  assert.equal(cacheRequests[1].params.range, "15m");
  // An empty re-indexing stub must not overwrite a settled ready snapshot in the cache.
  cacheRequests[1].resolve({
    range: "15m",
    now: 202,
    bucket_seconds: 60,
    totals: { responses: 0, input: 0, output: 0 },
    coverage: { history_state: "indexing" },
  });
  await new Promise(setImmediate);
  assert.equal(
    lastSnapshot?.historyByRange["15m"]?.totals?.responses,
    12,
    "empty indexing stub preserves settled ready snapshot",
  );
  cachedState.chooseBucket("10s");
  assert.equal(
    cachePainted.filter((entry) => entry.startsWith("history:")).length,
    2,
    "changing live bucket does not repaint history charts",
  );
  cacheRequests[2].resolve({ ...cachedLive, now: 204, bucket_seconds: 10 });
  await new Promise(setImmediate);
  cachedState.choose("24h");
  assert.equal(cacheLoadingFlashes, 0, "switching to a cached range skips loading flash");
  assert.equal(
    cachePainted.at(-1),
    "history:24h:200",
    "paints cached 24h immediately while revalidating",
  );
  assert.equal(lastSnapshot?.range, "24h");
  assert.equal(lastSnapshot?.bucket, "10s");
  cachedState.dispose();

  // Geometry invariants.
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
        groups: [
          { agent: "codex", model: "gpt-test", responses: 1, input: 4, output: 3 },
          { agent: "claude", model: "claude-test", responses: 1, input: 0, output: 6 },
          { agent: "antigravity", model: "gemini-omitted", responses: 1, input: 3, output: 2 },
        ],
        segments: [
          { agent: "codex", model: "gpt-test", input: 4, output: 3 },
          { agent: "claude", model: "claude-test", input: 0, output: 6 },
        ],
        segments_omitted: 1,
      },
    ],
  };
  const bins = clockBins(sample);
  assert.equal(bins.length, 13);
  assert.equal(perMinute(3, sample), 3);
  assert.deepEqual(
    meterStartCeilings(10),
    Object.fromEntries(Object.entries(meterStartCeilings(5)).map(([k, v]) => [k, v * 2])),
  );
  const ceilings = meterCeilings({ responses: 10, input: 100, output: 100 }, [
    { responses: 2, input: 30, output: 201 },
  ]);
  assert.deepEqual(ceilings, { responses: 10, input: 100, output: 400 });
  assert.equal(expandedCeiling(10, 23), 40);
  const parts = Object.fromEntries(
    ["responses", "input", "output"].map((metric) => {
      const packet = packetParts(bins.at(-1), metric);
      assert.equal(
        packet.reduce((sum, part) => sum + part.amount, 0),
        sample.buckets[0][metric],
      );
      return [
        metric,
        packet.map((part) => ({
          model: part.group?.model ?? null,
          amount: part.amount,
          combined: part.combined,
        })),
      ];
    }),
  );

  // Human-started vs Automated (+ Origin unconfirmed) overview grouping.
  const { metabrowser } = createSdkSandbox();
  const groupHtml = sessionGroupsHtml(
    metabrowser,
    [
      {
        agent: "claude",
        session_id: "s1",
        home: ".claude",
        group: "human",
        title: "Interactive session",
        path: ".claude/projects/-p/s1.jsonl",
        at: 1_799_999_990,
        project: "/work/a",
        models: ["claude-sonnet-4-6"],
        status: null,
      },
      {
        agent: "codex",
        session_id: "t3",
        home: ".codex",
        group: "automated",
        title: "Nightly review",
        path: ".codex/sessions/2026/11/18/rollout-t3.jsonl.zst",
        at: 1_799_999_980,
        project: "/work/b",
        models: ["gpt-5"],
        status: null,
      },
      {
        agent: "claude",
        session_id: "s9",
        home: ".claude",
        group: "unknown",
        title: "Unsummarized Claude",
        path: ".claude/projects/-p/s9.jsonl",
        at: 1_799_999_970,
        project: null,
        models: [],
        status: null,
      },
    ],
    { label: "Active sessions", empty: "No active sessions.", now: 1_800_000_000 },
  );
  assert.ok(groupHtml.includes('data-agents-group="human"'));
  assert.ok(groupHtml.includes('data-agents-group="automated"'));
  assert.ok(groupHtml.includes("Origin unconfirmed"));
  assert.ok(groupHtml.includes('class="agents-session-item"'));

  console.log(
    JSON.stringify(
      {
        providers: {
          claude: claudeDesc.hues,
          gemini: geminiDesc.hues,
          openai: openaiDesc.hues,
        },
        states,
        historyLoadingCount,
        historyFailures,
        requests: requests.map(({ params, signal }) => ({ ...params, cancelled: signal.aborted })),
        painted,
        window: [bins[0].start, bins.at(-1).start],
        emptyBins: bins.filter((b) => !b.responses).length,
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
