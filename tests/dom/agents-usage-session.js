// Range changes, the held clock, stale replies and disposal use the real meter state.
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
  const { createUsageState, DEFAULT_HISTORY_RANGE } = await import(
    "../../src/metabrowser/builtin_plugins/agents/usage-state.js"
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
  const timers = new Set();
  let visible = true;
  const listeners = new Set();
  const historyFailures = [];
  const historyLoading = [];
  async function tick() {
    assert.equal(timers.size, 1);
    const [timer] = timers;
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
      setTimer: (callback) => {
        timers.add(callback);
        return callback;
      },
      clearTimer: (callback) => timers.delete(callback),
    },
    {
      fetch: (params, signal) =>
        new Promise((resolve, reject) => requests.push({ params, signal, resolve, reject })),
      live: (usage) => painted.push(`meter ${usage.now}`),
      history: async (usage) => painted.push(`history ${usage.range} at ${usage.now}`),
      following: (on) => states.push(on ? "following" : "paused"),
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
  assert.ok(!("now" in requests[5].params), "following requests reuse a moving-range index job");
  answer(5, 107);
  await new Promise(setImmediate);
  state.choose("live");
  state.choose("live");
  assert.deepEqual(requests.at(-1).params, { folder: "both", range: "live" });
  answer(latestRequest(), 107);
  await new Promise(setImmediate);
  state.toggle();
  state.chooseBucket("30s");
  const replacedInterval = requests.at(-1);
  state.chooseBucket("10s");
  assert.ok(replacedInterval.signal.aborted, "replacing a live interval cancels its read");
  assert.deepEqual(requests.at(-1).params, {
    folder: "both",
    range: "live",
    bucket: "10s",
    now: 107,
  });
  const selected = latestRequest();
  state.chooseBucket("10s");
  state.chooseBucket("2s");
  assert.equal(
    latestRequest(),
    selected,
    "an unchanged or unsupported choice leaves the read alone",
  );
  answer(selected - 1, 999);
  answer(selected, 107);
  await new Promise(setImmediate);
  assert.equal(timers.size, 0, "changing a paused interval does not restart polling");
  assert.equal(painted.at(-1), "meter 107");
  state.chooseBucket("1m");
  const heldRead = latestRequest();
  state.toggle();
  assert.ok(requests[heldRead].signal.aborted, "resuming cancels the held interval read");
  assert.deepEqual(requests.at(-1).params, { folder: "both", range: "live", bucket: "1m" });
  answer(latestRequest(), 110);
  await new Promise(setImmediate);
  answer(heldRead, 107);
  await new Promise(setImmediate);
  assert.equal(painted.at(-1), "meter 110", "an older held reply cannot repaint the live meter");
  state.chooseBucket("30s");
  const advancingRead = latestRequest();
  state.toggle();
  assert.ok(requests[advancingRead].signal.aborted, "pausing cancels the advancing clock");
  assert.deepEqual(
    requests.at(-1).params,
    {
      folder: "both",
      range: "live",
      bucket: "30s",
      now: 110,
    },
    "pausing while an interval loads finishes that selection using the held clock",
  );
  answer(latestRequest(), 110);
  answer(advancingRead, 114);
  await new Promise(setImmediate);
  assert.equal(painted.at(-1), "meter 110");
  state.choose("6h");
  answer(latestRequest(), 110, "indexing");
  await new Promise(setImmediate);
  visible = false;
  const beforeHidden = requests.length;
  await tick();
  assert.equal(requests.length, beforeHidden, "hidden history makes no request");
  visible = true;
  for (const listener of listeners) {
    listener();
  }
  assert.equal(requests.at(-1).params.now, 110, "indexing continues at the held clock");
  requests.at(-1).reject(new Error("network down"));
  await new Promise(setImmediate);
  assert.equal(historyFailures.at(-1).preserveCharts, true);
  await tick();
  answer(latestRequest(), 110, "ready");
  await new Promise(setImmediate);
  assert.equal(timers.size, 0, "completed history leaves no timer while the meter is held");

  state.choose("24h");
  answer(latestRequest(), 110, "indexing");
  await new Promise(setImmediate);
  await tick();
  const replacedHistory = latestRequest();
  state.choose("15m");
  assert.ok(
    requests[replacedHistory].signal.aborted,
    "replacing a range cancels its progress read",
  );
  answer(replacedHistory, 999, "indexing");
  answer(latestRequest(), 110, "error");
  await new Promise(setImmediate);
  assert.equal(timers.size, 0, "a terminal index error ends the heartbeat");
  state.choose("30d");
  answer(latestRequest(), 110, "indexing");
  await new Promise(setImmediate);
  await tick();
  const paintedBeforeDispose = [...painted];
  state.dispose();
  assert.ok(requests.at(-1).signal.aborted, "disposing cancels the index progress request");
  answer(latestRequest(), 111);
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
