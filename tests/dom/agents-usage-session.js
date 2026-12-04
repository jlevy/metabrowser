// Range changes, the independent clocks, stale replies and disposal use the real meter state.
// Only its I/O, page visibility and timer are replaced.
const assert = require("node:assert/strict");

async function checkUsagePalette() {
  const { FakeDocument } = require("./key-reveal-dom.js");
  const { createSdkSandbox } = require("./sdk-sandbox.js");
  const { paintUsageTone } = await import(
    "../../src/metabrowser/builtin_plugins/agents/usage-colors.js"
  );
  const palette = [{ key: "family:go", light: "oklch(0.6 0.1 200)", dark: "oklch(0.8 0.1 200)" }];
  const { metabrowser } = createSdkSandbox({
    METABROWSER_SETTINGS: { DISTRIBUTION_COLORS: palette },
  });
  const pair = metabrowser.distributionColor(palette[0].key);
  assert.deepEqual({ ...pair }, { light: palette[0].light, dark: palette[0].dark });
  assert.ok(Object.isFrozen(pair));
  assert.equal(Reflect.set(pair, "light", "red"), false, "plugins cannot alter the host palette");
  assert.equal(metabrowser.distributionColor(palette[0].key).light, palette[0].light);
  assert.equal(metabrowser.distributionColor("missing"), null);
  assert.equal(createSdkSandbox().metabrowser.distributionColor(palette[0].key), null);
  assert.equal(
    createSdkSandbox({ METABROWSER_SETTINGS: undefined }).metabrowser.distributionColor(
      palette[0].key,
    ),
    null,
  );

  const document = new FakeDocument();
  document.defaultView.metabrowser = metabrowser;
  Object.defineProperty(document.defaultView, "METABROWSER_SETTINGS", {
    get() {
      throw new Error("the widget must use the public SDK");
    },
  });
  const mark = document.createElement("i");
  paintUsageTone(mark, { family: "go", strength: 100 });
  for (const theme of ["light", "dark"]) {
    assert.equal(
      mark.style.getPropertyValue(`--mb-distribution-color-${theme}`),
      palette[0][theme],
    );
  }
  const shaded = document.createElement("i");
  paintUsageTone(shaded, { family: "go", strength: 80 });
  for (const theme of ["light", "dark"]) {
    assert.ok(
      shaded.style.getPropertyValue(`--mb-distribution-color-${theme}`).includes(pair[theme]),
    );
  }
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
    groupKey,
    meterCeilings,
    meterStartCeilings,
    packetFlowScales,
    packetParts,
    perMinute,
  } = await import("../../src/metabrowser/builtin_plugins/agents/usage-model.js");
  const { createModelTones, modelTone, usageModelLabel } = await import(
    "../../src/metabrowser/builtin_plugins/agents/usage-colors.js"
  );
  const namedModels = [
    { agent: "codex", model: "codex-auto-review" },
    { agent: "codex", model: "gpt-6.2-astra" },
    { agent: "claude", model: "anthropic/CLAUDE-4.6-SONNET" },
  ];
  const identities = namedModels.map(groupKey);
  assert.deepEqual(
    namedModels.map((group) => usageModelLabel(group, namedModels)),
    namedModels.map((group) => group.model),
    "unambiguous model IDs stand alone, verbatim",
  );
  const shared = { agent: "claude", model: namedModels[1].model };
  const ambiguous = [...namedModels, shared];
  assert.equal(usageModelLabel(namedModels[1], ambiguous), "gpt-6.2-astra (Codex)");
  assert.equal(usageModelLabel(shared, ambiguous), "gpt-6.2-astra (Claude Code)");
  assert.equal(usageModelLabel(namedModels[0], ambiguous), "codex-auto-review");
  assert.equal(
    usageModelLabel(namedModels[1], [...namedModels, namedModels[1]]),
    namedModels[1].model,
  );
  assert.equal(
    usageModelLabel(namedModels[1], [...namedModels, { agent: "claude", model: "GPT-6.2-ASTRA" }]),
    namedModels[1].model,
    "only identical display names need provider disambiguation",
  );
  assert.equal(usageModelLabel({ agent: "codex", model: null }), "Codex");
  assert.equal(usageModelLabel({ agent: "claude", model: "" }), "Claude Code");
  assert.deepEqual(
    namedModels.map(groupKey),
    identities,
    "labels preserve canonical series identity",
  );
  const gpt = modelTone({ agent: "codex", model: "gpt-5" });
  const mini = modelTone({ agent: "codex", model: "gpt-5-mini" });
  const claude = modelTone({ agent: "claude", model: "claude-3-5-sonnet" });
  assert.ok(gpt.strength > mini.strength);
  assert.notEqual(gpt.family, claude.family);
  assert.deepEqual(gpt, modelTone({ agent: "claude", model: "gpt-5" }));
  assert.equal(modelTone({ agent: "codex", model: null }), null);
  const future = modelTone({ agent: "codex", model: "gpt-99.3-sol" });
  assert.deepEqual(future, modelTone({ agent: "claude", model: "OPENAI/GPT-101.7-SOL" }));
  for (const model of ["gpt-99", "codex-99", "openai:o42", "anthropic/CLAUDE-99-SONNET"]) {
    assert.deepEqual(modelTone({ agent: "codex", model }), modelTone({ agent: "claude", model }));
  }
  assert.ok(modelTone({ agent: "codex", model: "gpt-99-luna" }).strength < future.strength);
  assert.ok(modelTone({ agent: "codex", model: "gpt-99-astra" }).strength > future.strength);
  assert.equal(modelTone({ agent: "codex", model: "gpt-99-new-tier" }).strength, future.strength);
  for (const [agent, prefix, lineage, count] of [
    ["codex", "gpt-6", "sol", 6],
    ["claude", "claude-4", "sonnet", 5],
  ]) {
    const related = [2, 4, 6, 8, 20, 22]
      .slice(0, count)
      .map((release) => ({ agent, model: `${prefix}.${release}-${lineage}` }));
    const palette = createModelTones();
    const first = palette.assign(related);
    assert.equal(
      new Set([...first.values()].map((tone) => tone.family)).size,
      related.length,
      "the first related releases use distinct hues before subdividing their shades",
    );
    assert.deepEqual(palette.assign(related.slice(1)), new Map([...first].slice(1)));
    assert.deepEqual(palette.assign([...related].reverse()), first);
  }
  const groups = [
    "gpt-5-sol",
    "gpt-5.1-sol",
    ...Array.from({ length: 16 }, (_, index) => `gpt-test-${index}`),
    ...Array.from({ length: 6 }, (_, index) => `gpt-test-${index}-mini`),
    ...Array.from({ length: 6 }, (_, index) => `gpt-test-${index}-pro`),
    "claude-sonnet-4-5",
    "claude-sonnet-4-6",
    "claude-opus-4-5",
    "claude-opus-4-6",
  ].map((model) => ({ agent: model.startsWith("claude") ? "claude" : "codex", model }));
  const modelTones = createModelTones();
  const tones = modelTones.assign(groups);
  const uniqueTones = (values) => new Set([...values.values()].map((tone) => JSON.stringify(tone)));
  assert.equal(uniqueTones(tones).size, groups.length, "visible models have distinct tones");
  assert.deepEqual(
    createModelTones().assign([...groups].reverse()),
    tones,
    "input order does not pick colors",
  );
  const strengths = (suffix) =>
    groups
      .filter((group) => group.agent === "codex" && group.model.endsWith(suffix))
      .map((group) => tones.get(groupKey(group)).strength);
  const compact = strengths("-mini");
  const large = strengths("-pro");
  const standard = groups
    .filter((group) => group.agent === "codex" && !/(?:mini|pro)$/.test(group.model))
    .map((group) => tones.get(groupKey(group)).strength);
  assert.ok(Math.max(...compact) < Math.min(...standard), "compact collisions stay compact");
  assert.ok(Math.max(...standard) < Math.min(...large), "large collisions stay large");
  const narrow = modelTones.assign([groups[1]]);
  assert.deepEqual(narrow.get(groupKey(groups[1])), tones.get(groupKey(groups[1])));
  const extra = { agent: "codex", model: "OPENAI/GPT-5-SOL" };
  const otherAgent = { agent: "claude", model: groups[0].model };
  const restored = modelTones.assign([...groups, extra, otherAgent]);
  for (const group of groups) {
    assert.deepEqual(restored.get(groupKey(group)), tones.get(groupKey(group)));
  }
  assert.equal(
    uniqueTones(restored).size,
    groups.length + 2,
    "returning models retain colors and differently labeled series stay distinct",
  );
  const unknown = { agent: "codex", model: null };
  assert.equal(modelTones.assign([unknown]).get(groupKey(unknown)), null);
  modelTones.clear();
  assert.deepEqual(modelTones.assign([groups[1]]).get(groupKey(groups[1])), modelTone(groups[1]));
  const requests = [];
  const painted = [];
  const states = [];
  const timers = new Map();
  let visible = true;
  const listeners = new Set();
  const historyFailures = [];
  const historyLoading = [];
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
          historyLoading.push(message);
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
  answer(1, 101);
  await first;
  await new Promise(setImmediate);
  state.toggleHistory();
  await tick(USAGE_POLL_MS);
  assert.deepEqual(requests.at(-1).params, { folder: "both", range: "live", bucket: "5s" });
  answer(latestRequest(), 107);
  await new Promise(setImmediate);
  assert.equal(requests.length, 3, "the meter keeps moving without refreshing paused history");
  state.choose("7d");
  state.choose("5m");
  assert.ok(requests[3].signal.aborted);
  answer(3, 999);
  answer(4, 101);
  await new Promise(setImmediate);
  assert.equal(requests[4].params.now, 101, "a paused range holds the last history clock");
  state.toggleHistory();
  assert.deepEqual(requests.at(-1).params, { folder: "both", range: "5m" });
  answer(latestRequest(), 107);
  await new Promise(setImmediate);
  state.choose("live");
  state.choose("live");
  assert.deepEqual(requests.at(-1).params, { folder: "both", range: "live" });
  answer(latestRequest(), 109);
  await new Promise(setImmediate);
  state.chooseBucket("30s");
  const replacedInterval = requests.at(-1);
  state.chooseBucket("10s");
  assert.ok(replacedInterval.signal.aborted, "replacing a live interval cancels its read");
  assert.deepEqual(requests.at(-1).params, {
    folder: "both",
    range: "live",
    bucket: "10s",
  });
  const selected = latestRequest();
  state.chooseBucket("10s");
  state.chooseBucket("2s");
  assert.equal(
    latestRequest(),
    selected,
    "an unchanged or unsupported choice leaves the read alone",
  );
  state.toggleHistory();
  assert.equal(requests[selected].signal.aborted, false, "history cannot cancel a meter read");
  answer(selected - 1, 999);
  answer(selected, 114);
  await new Promise(setImmediate);
  assert.equal(painted.at(-1), "meter 114");
  await tick(USAGE_POLL_MS);
  assert.deepEqual(requests.at(-1).params, { folder: "both", range: "live", bucket: "10s" });
  answer(latestRequest(), 118);
  await new Promise(setImmediate);
  state.choose("6h");
  assert.equal(requests.at(-1).params.now, 109, "range changes use history's held clock");
  answer(latestRequest(), 109, "indexing");
  await new Promise(setImmediate);
  visible = false;
  const beforeHidden = requests.length;
  await tick(USAGE_POLL_MS);
  await tick(PROGRESS_POLL_MS);
  assert.equal(requests.length, beforeHidden, "the hidden page makes neither request");
  visible = true;
  for (const listener of listeners) {
    listener();
  }
  const shown = requests.slice(beforeHidden);
  const historyRead = shown.find(({ params }) => params.range === "6h");
  const meterRead = shown.findIndex(({ params }) => params.bucket === "10s");
  assert.equal(shown.length, 2);
  assert.equal(historyRead.params.now, 109, "indexing continues at the held clock");
  historyRead.reject(new Error("network down"));
  answer(beforeHidden + meterRead, 119);
  await new Promise(setImmediate);
  assert.equal(historyFailures.at(-1).preserveCharts, true);
  await tick(2 * PROGRESS_POLL_MS);
  answer(latestRequest(), 109, "ready");
  await new Promise(setImmediate);
  assert.deepEqual([...timers.values()], [USAGE_POLL_MS], "only the meter timer keeps running");

  state.choose("24h");
  answer(latestRequest(), 109, "indexing");
  await new Promise(setImmediate);
  await tick(PROGRESS_POLL_MS);
  const replacedHistory = latestRequest();
  state.choose("15m");
  assert.ok(
    requests[replacedHistory].signal.aborted,
    "replacing a range cancels its progress read",
  );
  answer(replacedHistory, 999, "indexing");
  answer(latestRequest(), 109, "error");
  await new Promise(setImmediate);
  assert.deepEqual([...timers.values()], [USAGE_POLL_MS], "terminal history stops its timer");
  state.choose("30d");
  answer(latestRequest(), 109, "indexing");
  await new Promise(setImmediate);
  await tick(PROGRESS_POLL_MS);
  const lastHistoryRead = latestRequest();
  await tick(USAGE_POLL_MS);
  const lastLiveRead = latestRequest();
  const paintedBeforeDispose = [...painted];
  state.dispose();
  assert.ok(
    requests[lastHistoryRead].signal.aborted,
    "disposing cancels the index progress request",
  );
  assert.ok(requests[lastLiveRead].signal.aborted, "disposing cancels the live meter request");
  answer(lastHistoryRead, 111);
  answer(lastLiveRead, 125);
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
        groups: [
          { agent: "codex", model: "gpt-test", responses: 1, input: 4, output: 3 },
          { agent: "claude", model: "claude-test", responses: 1, input: 0, output: 6 },
          { agent: "codex", model: "gpt-omitted", responses: 1, input: 3, output: 2 },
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
  assert.equal(perMinute(3, sample), 3);
  assert.equal(perMinute(3, { start: 1, now: 121 }), 1.5);
  assert.equal(perMinute(7, { start: 1, now: 241 }), 1.75);
  assert.deepEqual(
    meterStartCeilings(10),
    Object.fromEntries(
      Object.entries(meterStartCeilings(5)).map(([key, value]) => [key, value * 2]),
    ),
  );
  const ceilings = [10];
  for (const peak of [7, 23, 2, 101, 0]) {
    ceilings.push(expandedCeiling(ceilings.at(-1), peak));
  }
  assert.deepEqual(ceilings, [10, 10, 40, 40, 160, 160]);
  const expanded = meterCeilings({ responses: 10, input: 100, output: 100 }, [
    { responses: 2, input: 30, output: 201 },
  ]);
  assert.deepEqual(expanded, { responses: 10, input: 100, output: 400 });
  const expandedBoth = meterCeilings(expanded, [{ responses: 2, input: 301, output: 1 }]);
  assert.deepEqual(expandedBoth, { responses: 10, input: 400, output: 400 });
  assert.deepEqual(
    meterCeilings(expandedBoth, [{ responses: 1, input: 1, output: 1 }]),
    expandedBoth,
  );
  assert.equal(bins.length, 13);
  assert.deepEqual(packetFlowScales(null), { input: 0, output: 0 });
  assert.deepEqual(packetFlowScales({ input: 400, output: 100 }), { input: 1, output: 0.5 });
  assert.deepEqual(packetFlowScales({ input: 100, output: 400 }), { input: 0.5, output: 1 });
  assert.deepEqual(packetFlowScales({ input: 0, output: 400 }), { input: 0, output: 1 });
  const parts = Object.fromEntries(
    ["responses", "input", "output"].map((metric) => {
      const packet = packetParts(bins.at(-1), metric);
      assert.equal(
        packet.reduce((sum, part) => sum + part.amount, 0),
        sample.buckets[0][metric],
      );
      assert.deepEqual(
        packet.filter((part) => part.combined).map((part) => part.group?.model),
        ["gpt-omitted"],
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
  console.log(
    JSON.stringify(
      {
        states,
        requests: requests.map(({ params, signal }) => ({ ...params, cancelled: signal.aborted })),
        painted,
        historyFailures,
        historyLoading,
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
