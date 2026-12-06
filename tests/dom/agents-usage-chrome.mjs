// A real Agents home, with two metering formats and a late file append. The browser
// starts before the fixtures receive recent timestamps so cold Chrome starts cost no bins.
import assert from "node:assert/strict";
import { appendFile, writeFile } from "node:fs/promises";
import { basename, join } from "node:path";
import { launchChrome } from "./chrome-session.mjs";

const [base, codex, claude, earlierAt] = process.argv.slice(2);
const chrome = await launchChrome(process.env.CHROME_BIN, {
  profiles: process.env.CHROME_PROFILES,
  width: 1280,
  height: 900,
});
// Exclude the candidate that the shell is still preparing in its inert stage.
const committedPane = "#preview-pane > [data-active-view=true]";
const meter = `document.querySelector("${committedPane} .agents-meter")`;
const timestamp = (offset = 0) => new Date(Date.now() + offset).toISOString();
const append = (path, records) =>
  appendFile(path, records.map((r) => `${JSON.stringify(r)}\n`).join(""));
function assistant(id, model, offset, input, output) {
  return {
    type: "assistant",
    timestamp: timestamp(offset),
    sessionId: basename(claude, ".jsonl"),
    message: {
      id,
      model,
      role: "assistant",
      content: [{ type: "text", text: "Synthetic response" }],
      usage: {
        input_tokens: input,
        output_tokens: output,
        cache_read_input_tokens: 5,
        cache_creation_input_tokens: 2,
      },
    },
  };
}
async function hover(x, y) {
  await chrome.send("Input.dispatchMouseEvent", { type: "mouseMoved", x, y });
}
async function capture(name) {
  const dir = process.env.METABROWSER_USAGE_SHOTS;
  if (dir) {
    const { data } = await chrome.send("Page.captureScreenshot", { format: "png" });
    await writeFile(join(dir, `${name}.png`), Buffer.from(data, "base64"));
  }
}

const overviewBoxes = `(() => {
  const home = document.querySelector("${committedPane} .agents-home");
  const elements = home?.querySelectorAll(".agents-section:not(.agents-recent,.agents-live), .agents-meter-lanes, .agents-meter-feed, .agents-meter-history-head, .agents-history-note, .agents-history-legend, .agents-history-canvas, .agents-bars, .agents-histogram") || [];
  return [...elements].map(el => {
    const r = el.getBoundingClientRect();
    // Session lists grow independently below these landmarks.
    return [el.className, Math.round(r.y-home.getBoundingClientRect().y), Math.round(r.height)];
  });
})`;
const layouts = {};
let pauseRequest;
chrome.on("Fetch.requestPaused", ({ requestId, request }) =>
  pauseRequest?.(requestId, request.url),
);
const usageReplies = [];
chrome.on("Network.responseReceived", ({ response }) => {
  const url = new URL(response.url);
  if (url.pathname === "/api/plugin/agents/usage") {
    usageReplies.push([url.search, response.status]);
  }
});

async function delayRequest(...patterns) {
  const held = [];
  pauseRequest = (requestId, url) => held.push({ requestId, url });
  await chrome.send("Fetch.enable", { patterns: patterns.map((urlPattern) => ({ urlPattern })) });
  return async () => {
    for (const { requestId } of held) {
      await chrome.send("Fetch.continueRequest", { requestId });
    }
    await chrome.send("Fetch.disable");
    pauseRequest = null;
    assert.ok(held.length, `No request matched ${patterns.join(", ")}`);
    return held.map(({ url }) => new URL(url).pathname);
  };
}

async function inspectInitialLayout() {
  await chrome.send("Emulation.setDeviceMetricsOverride", {
    width: 640,
    height: 900,
    deviceScaleFactor: 1,
    mobile: false,
  });
  // Mount the real overview in the laid-out reader after the live stream test.
  // All data still comes from the fixture server. Gate only the first live read
  // so the assertion measures the layout, independent of navigation and font loading.
  const requested = await chrome.evaluate(`(async () => {
    const view = document.querySelector("${committedPane}");
    const { mountHome } = await import("/plugin-static/agents/home.js");
    const sdk = window.metabrowser;
    const probe = document.createElement("div");
    probe.className = view.className;
    probe.dataset.activeView = "true";
    view.hidden = true;
    view.dataset.activeView = "false";
    view.after(probe);
    let release;
    const pending = new Promise(resolve => { release = resolve; });
    let held = false;
    const handle = mountHome(probe, { path: "" }, {
      ...sdk,
      viewState: {
        isActive: () => true,
        subscribeActive: (_view, listener) => { listener(true); return () => {}; },
      },
      async fetchPluginData(plugin, route, params, options) {
        if (!held && route === "usage" && params.range === "live") {
          held = true;
          await pending;
        }
        return sdk.fetchPluginData(plugin, route, params, options);
      },
    });
    window.usageLayoutProbe = { release, dispose: () => handle.dispose() };
    await handle.ready;
    return held;
  })()`);
  try {
    assert.equal(requested, true, "the first live response was held");
    await chrome.waitFor(`document.querySelector("${committedPane} .agents-home .agents-bars")`);
    layouts.initial = { waiting: await chrome.evaluate(`${overviewBoxes}(true)`) };
    await capture("layout-initial-pending");
  } finally {
    await chrome.evaluate("window.usageLayoutProbe.release()");
  }
  // Test first paint as the live reading lands. inspectRangeLayout already
  // waits for the historical charts to finish before checking their positions.
  await chrome.waitFor(`Boolean(${meter}?.querySelector(".agents-meter-scale")?.textContent)`);
  layouts.initial.settled = await chrome.evaluate(`${overviewBoxes}(true)`);
  assert.deepEqual(
    layouts.initial.settled,
    layouts.initial.waiting,
    "initial usage and catalog discovery moved an overview landmark",
  );
  await chrome.evaluate("window.usageLayoutProbe.dispose()");
  if (process.env.METABROWSER_USAGE_SHOTS) {
    await writeFile(
      join(process.env.METABROWSER_USAGE_SHOTS, "overview-layout.json"),
      JSON.stringify(layouts, null, 2),
    );
  }
}

async function inspectRangeLayout(width) {
  const before = await chrome.evaluate(`${overviewBoxes}()`);
  const release = await delayRequest("*/api/plugin/agents/usage?*range=6h*");
  try {
    await chrome.evaluate(`${radio("6h")}.click()`);
    await chrome.waitFor(`${meter}.querySelector('.agents-history-plots[aria-busy="true"]')`);
    await chrome.waitFor(
      `${meter}.querySelector(".agents-history-progress .index-progress-spinner")`,
    );
    assert.match(
      await chrome.evaluate(`${meter}.querySelector(".agents-history-progress").textContent`),
      /Reading 6h history/,
      "the progress message names the requested history while the previous chart stays visible",
    );
    const waiting = await chrome.evaluate(`${overviewBoxes}()`);
    layouts[width] = { before, waiting };
    await capture(`layout-${width}-waiting`);
  } finally {
    await release();
  }
  await chrome.waitFor(`${inputChart}?.getAttribute("aria-label").includes("last 6h")`);
  await chrome.waitFor(
    `!${meter}.querySelector(".agents-history-progress .index-progress-spinner")`,
  );
  layouts[width].settled = await chrome.evaluate(`${overviewBoxes}()`);
  await selectRange("7d", "archive-model");
}

async function inspectWidths() {
  const recentAges = `${meter}.closest('.agents-home').querySelectorAll('.agents-row-age > span')`;
  await chrome.waitFor(`${recentAges}.length > 0`, 60000);
  assert.ok(
    await chrome.evaluate(`[...${recentAges}].every(age => {
    const title = age.closest('.agents-row-line').querySelector('.agents-row-title');
    return parseFloat(getComputedStyle(age).fontSize) < parseFloat(getComputedStyle(title).fontSize);
  })`),
    "the shared compact timestamp is smaller than the session title",
  );
  for (const width of [1280, 640]) {
    await chrome.send("Emulation.setDeviceMetricsOverride", {
      width,
      height: 900,
      deviceScaleFactor: 1,
      mobile: false,
    });
    await chrome.evaluate(`${meter}.closest(".agents-home").scrollIntoView({block:"start"})`);
    for (const theme of ["light", "dark"]) {
      await chrome.evaluate(`document.querySelector('[data-theme-choice="${theme}"]').click()`);
      await chrome.evaluate(
        "new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))",
      );
      await chrome.evaluate(`Promise.all(document.getAnimations()
        .filter(animation => animation.effect?.getComputedTiming().iterations !== Infinity)
        .map(animation => animation.finished.catch(() => null)))`);
      const outside = await chrome.evaluate(`(() => {
        const root = ${meter}.getBoundingClientRect();
        return [...${meter}.querySelectorAll(".agents-meter-lane, .agents-meter-range button, canvas")].filter(el => {
          const r = el.getBoundingClientRect();
          return r.width && (r.left < root.left - 1 || r.right > root.right + 1);
        }).map(el => el.className || el.tagName);
      })()`);
      await capture(`meter-${width}-${theme}`);
      assert.deepEqual(outside, [], `meter at ${width}px`);
      const obscured =
        await chrome.evaluate(`[...${meter}.querySelectorAll(".agents-meter-reading")].filter(reading => {
        const range = document.createRange();
        range.selectNodeContents(reading);
        const plot = reading.closest(".agents-meter-lane").querySelector(".agents-meter-plot").getBoundingClientRect();
        return [...range.getClientRects()].some(r => r.left < plot.right && r.right > plot.left &&
          r.top < plot.bottom && r.bottom > plot.top);
      }).map(reading => reading.textContent)`);
      assert.deepEqual(obscured, [], `rate obscured by plot at ${width}px`);
      const grid = await chrome.evaluate(`(() => {
        const layout = ${meter}.querySelector(".agents-meter-lanes");
        const [requests, tokens] = layout.querySelectorAll(".agents-meter-plot");
        const edges = plot => {
          const {left, right, top, bottom} = plot.getBoundingClientRect();
          return {left, right, top, bottom};
        };
        const readings = [...layout.querySelectorAll(".agents-meter-reading")].map(reading => ({
          ...edges(reading), label: reading.firstElementChild.textContent,
        }));
        const rulers = [...layout.querySelectorAll(".agents-meter-ruler")].map(edges);
        const slots = plot => [...plot.querySelectorAll(".agents-meter-bin")].map(bin => {
          const {left, right} = edges(bin);
          return [bin.dataset.start, left, right];
        });
        return {layout: edges(layout), requests: edges(requests), tokens: edges(tokens), readings, rulers,
          flow: edges(layout.querySelector(".agents-meter-flow")),
          feed: edges(layout.querySelector(".agents-meter-feed")),
          requestSlots: slots(requests), tokenSlots: slots(tokens),
          surrounding: [layout, requests, tokens].map(element => getComputedStyle(element).backgroundColor)};
      })()`);
      assert.ok(grid.requests.bottom < grid.tokens.top, "requests are above tokens");
      assert.deepEqual(
        grid.requestSlots,
        grid.tokenSlots,
        "all three charts share their time slots",
      );
      assert.deepEqual(
        grid.readings.map(({ label }) => label),
        ["Requests per minute", "Input tokens per minute", "Output tokens per minute"],
      );
      assert.ok(
        grid.readings.every(
          ({ left, right }) => left > grid.tokens.right && right === grid.layout.right,
        ),
      );
      const [requests, input, output] = grid.readings;
      assert.ok(grid.flow.bottom <= requests.top, "the flow is above the per-minute readings");
      assert.ok(grid.flow.left >= requests.left && grid.flow.right <= requests.right);
      assert.ok(grid.feed.right <= grid.flow.left, "requests scroll to the left of the diagram");
      const near = (a, b) => Math.abs(a - b) < 1;
      assert.ok(
        near(requests.top, grid.requests.top) && near(requests.bottom, grid.requests.bottom),
      );
      assert.ok(near(input.top, grid.tokens.top) && near(output.bottom, grid.tokens.bottom));
      assert.ok(
        near(grid.rulers[0].bottom, grid.requests.bottom) &&
          near(grid.rulers[1].bottom, grid.tokens.bottom),
      );
      assert.ok(grid.surrounding.every((color) => color === "rgba(0, 0, 0, 0)"));
    }
  }
  const widths = await chrome.evaluate(`(() => {
    const pane = ${meter}.closest(".preview-pane");
    return [pane, ...pane.querySelectorAll(".agents-section")].map(el => ({
      name: el.className, width: el.clientWidth, scroll: el.scrollWidth,
      protruding: [...el.querySelectorAll(".agents-chart-anchor")].filter(a => a.getBoundingClientRect().right > el.getBoundingClientRect().right + 1).map(a=>a.style.left),
    }));
  })()`);
  await inspectRangeLayout(640);
  await chrome.send("Emulation.setDeviceMetricsOverride", {
    width: 1280,
    height: 900,
    deviceScaleFactor: 1,
    mobile: false,
  });
  await chrome.evaluate(
    "new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))",
  );
  await inspectRangeLayout(1280);
  if (process.env.METABROWSER_USAGE_SHOTS) {
    await writeFile(
      join(process.env.METABROWSER_USAGE_SHOTS, "narrow-layout.json"),
      JSON.stringify(widths, null, 2),
    );
  }
  assert.deepEqual(
    widths.filter(({ width, scroll }) => scroll > width),
    [],
    "the full Agents preview fits the narrow pane",
  );
  for (const width of [1280, 640]) {
    assert.deepEqual(
      layouts[width].waiting,
      layouts[width].before,
      `range loading moved the overview at ${width}px`,
    );
    assert.deepEqual(
      layouts[width].settled,
      layouts[width].before,
      `range completion moved the overview at ${width}px`,
    );
  }
}

const radio = (range) =>
  `${meter}.querySelector('.agents-meter-range [role="radio"][data-chip-value="${range}"]')`;
const intervalButton = (bucket) =>
  `${meter}.querySelector('[aria-label="Live bar interval"] [role="radio"][data-chip-value="${bucket}"]')`;
const inputChart = `${meter}.querySelector('canvas[aria-label^="Input tokens"]')`;
const tip = 'document.querySelector(".custom-tooltip.visible")';

async function inspectLiveBin() {
  const lane = `${meter}.querySelector('.agents-meter-lane[data-metric="tokens"]')`;
  const chosen = `[...${lane}.querySelectorAll('.agents-meter-token-plot > .agents-meter-bin')].find(node =>
    parseFloat(node.querySelector('.agents-meter-fill[data-metric="input"]').style.height) > 45)`;
  await chrome.waitFor(`Boolean(${chosen})`);
  await chrome.evaluate(`(${chosen}).scrollIntoView({block:"center"})`);
  await chrome.evaluate(
    `Promise.all((${chosen}).getAnimations().map(a => a.finished.catch(() => null)))`,
  );
  const bar = await chrome.evaluate(`(() => {
    const node = ${chosen};
    const b = node.getBoundingClientRect();
    const fill = node.querySelector('.agents-meter-fill[data-metric="input"]');
    const output = node.querySelector('.agents-meter-fill[data-metric="output"]');
    const inputZero = ${lane}.querySelector('.agents-meter-zero[data-metric="input"]').getBoundingClientRect().top;
    const outputZero = ${lane}.querySelector('.agents-meter-zero[data-metric="output"]').getBoundingClientRect().bottom;
    const gap = output.parentElement.getBoundingClientRect().top - fill.parentElement.getBoundingClientRect().bottom;
    const inputBox = fill.getBoundingClientRect();
    const outputBox = output.getBoundingClientRect();
    return {x:b.left + b.width / 2, y:b.top + b.height / 2, description:node.getAttribute("aria-label"),
      top:b.top, bottom:b.bottom, width:inputBox.width, outputWidth:outputBox.width,
      centers:[inputBox, outputBox].map(box => box.left + box.width / 2),
      inputZero, outputZero, gap, inputEnd:fill.getBoundingClientRect().bottom,
      outputStart:output.getBoundingClientRect().top,
      inputCeiling:Number(fill.dataset.ceiling), outputCeiling:Number(output.dataset.ceiling),
      filter:getComputedStyle(fill).filter};
  })()`);
  assert.ok(Math.abs(bar.inputEnd - bar.inputZero) < 2, "input ends on its own zero rule");
  assert.ok(Math.abs(bar.outputStart - bar.outputZero) < 2, "output starts on its own zero rule");
  assert.ok(bar.gap > 0 && Math.abs(bar.outputZero - bar.inputZero - bar.gap) < 2);
  assert.ok(bar.outputWidth > 0 && bar.outputWidth < bar.width);
  assert.ok(
    Math.abs(bar.centers[0] - bar.centers[1]) < 0.1,
    "width does not shift the output's slot",
  );
  assert.ok(bar.inputCeiling > bar.outputCeiling && bar.outputCeiling > 0);
  await hover(bar.x, bar.y);
  await chrome.waitFor(`${tip}?.textContent.includes("output tokens")`);
  const shown = await chrome.evaluate(`(() => {
    const box = ${tip}.getBoundingClientRect();
    const fill = (${chosen}).querySelector('.agents-meter-fill[data-metric="input"]');
    return {top:box.top, bottom:box.bottom, text:${tip}.innerText.split("\\n").filter(Boolean),
      width:fill.getBoundingClientRect().width, filter:getComputedStyle(fill).filter};
  })()`);
  assert.equal(shown.width, bar.width, "hover keeps the fill within its bin");
  assert.notEqual(shown.filter, bar.filter, "hover still changes the fill's shade");
  assert.match(
    await chrome.evaluate(`${meter}.querySelector(".agents-meter-scale").textContent`),
    /per bar.*separate token scales/i,
  );
  for (const fact of bar.description.split(", ")) {
    assert.ok(shown.text.join(" ").includes(fact), fact);
  }
  assert.ok(shown.bottom <= bar.top || shown.top >= bar.bottom, "live tooltip covers the bins");
  await capture("live-tooltip");
  await hover(1, 1);
}

async function inspectLiveIntervals() {
  const follow = `${meter}.querySelector('.agents-meter-history-controls button[aria-label="Follow model history live"]')`;
  const plot = `${meter}.querySelector(".agents-meter-token-plot")`;
  const measure = `(() => {
    const plot = ${plot};
    const bins = [...plot.querySelectorAll(".agents-meter-bin")];
    const frame = plot.getBoundingClientRect();
    const reading = metric => {
      const element = ${meter}.querySelector('.agents-meter-reading[data-metric="' + metric + '"]');
      const box = element.getBoundingClientRect();
      return [box.left, box.top + box.height / 2];
    };
    return {frame: [frame.width, frame.height], labels: [reading("input"), reading("output")],
      bounds: [frame.right, frame.top, frame.top + frame.height / 2, frame.bottom],
      count: bins.length, width: bins[0].getBoundingClientRect().width,
      history: ${radio("15m")}.getAttribute("aria-checked")};
  })()`;
  assert.equal(
    await chrome.evaluate(`${intervalButton("5s")}.getAttribute("aria-checked")`),
    "true",
  );
  const before = await chrome.evaluate(measure);
  const [right, top, middle, bottom] = before.bounds;
  const [[inputX, inputY], [outputX, outputY]] = before.labels;
  assert.ok(
    inputX >= right && outputX >= right,
    "both token readings are to the right of the plot",
  );
  assert.ok(top < inputY && inputY < middle && middle < outputY && outputY < bottom);
  assert.ok(before.count > 20 && before.width * 20 < before.frame[0]);
  await chrome.evaluate(`${follow}.click()`);
  assert.equal(await chrome.evaluate(`${follow}.getAttribute("aria-pressed")`), "false");
  try {
    for (const [choice, width, windowMinutes] of [
      ["10s", 10, 4],
      ["30s", 30, 12],
      ["1m", 60, 24],
      ["5s", 5, 2],
    ]) {
      const release =
        choice === "10s" ? await delayRequest("*/api/plugin/agents/usage?*bucket=10s*") : null;
      try {
        await chrome.evaluate(`${intervalButton(choice)}.click()`);
        assert.equal(
          await chrome.evaluate(`${intervalButton(choice)}.getAttribute("aria-checked")`),
          "true",
          `the chooser selected ${choice}`,
        );
        if (release) {
          const scale = `${meter}.querySelector(".agents-meter-scale")`;
          await chrome.waitFor(`${scale}.querySelector(".index-progress-spinner")`);
          assert.match(await chrome.evaluate(`${scale}.textContent`), /Loading 10s bars/);
          assert.match(
            await chrome.evaluate(`${plot}.getAttribute("aria-label")`),
            /per 5 seconds/,
          );
          assert.deepEqual((await chrome.evaluate(measure)).frame, before.frame);
        }
      } finally {
        await release?.();
      }
      // A held query can wait behind the preceding range and activity reads. The
      // synthetic run saw requests take up to 23 seconds on a busy host.
      await chrome.waitFor(
        `${plot}.getAttribute("aria-label").includes("per ${width} seconds")`,
        60000,
      );
      assert.match(
        await chrome.evaluate(
          `${meter}.querySelector(".agents-meter-reading strong").dataset.tipText`,
        ),
        new RegExp(`in the last ${windowMinutes} min`),
      );
      const after = await chrome.evaluate(measure);
      assert.deepEqual(after.frame, before.frame, `choosing ${choice} resized the chart`);
      assert.equal(after.count, before.count);
      assert.equal(after.history, "true", "the independent model history range did not change");
    }
  } finally {
    await chrome.evaluate(`${follow}.click()`);
  }
}

async function selectRange(range, model) {
  await chrome.evaluate(`${radio(range)}.click()`);
  // Two background progress reads can be needed after the first partial answer.
  // Requests queued alongside catalog discovery took up to 15 s each in Chrome.
  await chrome.waitFor(
    `${radio(range)}.getAttribute("aria-checked") === "true" &&
    ${inputChart}?.getAttribute("aria-label").includes(${JSON.stringify(model)})`,
    60000,
  );
}

function slotMotion() {
  return chrome.evaluate(`(async () => {
    const { mountMeter } = await import("/plugin-static/agents/usage-meter.js");
    const probe = document.createElement("div");
    probe.className = "agents-meter";
    probe.style.inlineSize = "640px";
    ${meter}.after(probe);
    let tick;
    let now = 104;
    const completions = [];
    const clock = {
      now: () => now * 1000, isVisible: () => true, subscribeVisibility: () => () => {},
      setTimer: callback => (tick = callback), clearTimer: () => {},
    };
    const sdk = window.metabrowser;
    const handle = mountMeter(probe, {
      ...sdk,
      async fetchPluginData(_plugin, _route, { range, bucket }) {
        const summarize = segments => ({ responses: segments.length, input: 50000 * segments.length,
          output: 1000 * segments.length });
        return { range, now, start: now - 120, bucket_seconds: 5, groups: [], latest: null,
          totals: summarize(completions), coverage: { partial: true, sampled_files: 1,
            pending_homes: 0, notes: [], sources: [] },
          buckets: !bucket ? [] : [100, 105].map(start => {
            const segments = completions.filter(packet => packet.at >= start && packet.at < start + 5);
            return { start, segments, groups: [], segments_omitted: 0, ...summarize(segments) };
          }) };
      },
    }, "", clock);
    const mark = (at, model) => ({ at, model, agent: "codex", input: 50000, output: 1000 });
    const current = () => probe.querySelector(".agents-meter-token-plot [data-current]");
    const parts = () => [...current().querySelectorAll('[data-metric="input"] i')];
    const motion = element => element.getAnimations().map(animation => ({
      frames: animation.effect.getKeyframes().map(frame => frame.transform),
      ...animation.effect.getTiming(),
    }));
    try {
      await new Promise(resolve => setTimeout(resolve, 0));
      completions.push(mark(105.1, "model-one"), mark(105.2, "model-two"));
      now = 106;
      await tick();
      const [first, second] = parts();
      const slide = motion(current())[0];
      const reveals = [motion(first)[0], motion(second)[0]];
      const oldSlot = probe.querySelector('.agents-meter-token-plot [data-start="100"]');
      const oldOpacity = getComputedStyle(oldSlot).opacity;
      for (const animation of probe.getAnimations({ subtree: true })) animation.cancel();
      const before = current();
      completions.push(mark(106.5, "model-z-three"));
      now = 107;
      await tick();
      const next = parts();
      return { slide, reveals, oldOpacity, stays: before === current(),
        existingPartsStay: first === next[0] && second === next[1],
        arrivals: next.map(part => motion(part).length),
        newDelay: motion(next[2])[0]?.delay };
    } finally {
      handle.dispose();
      probe.remove();
    }
  })()`);
}

async function inspectSlotMotion() {
  const setMotion = (value) =>
    chrome.send("Emulation.setEmulatedMedia", {
      features: [{ name: "prefers-reduced-motion", value }],
    });
  try {
    await setMotion("no-preference");
    const result = await slotMotion();
    assert.match(result.slide.frames[0], /translateX/);
    assert.ok(result.reveals.every((reveal) => reveal.frames[0] === "scaleY(0)"));
    assert.ok(result.reveals[0].delay >= result.slide.duration);
    assert.ok(result.reveals[1].delay > result.reveals[0].delay);
    assert.equal(result.oldOpacity, "1");
    assert.ok(result.stays && result.existingPartsStay);
    assert.deepEqual(result.arrivals, [0, 0, 1]);
    assert.equal(result.newDelay, 0, "filling an existing slot needs no horizontal slide");
    await setMotion("reduce");
    const reduced = await slotMotion();
    assert.equal(reduced.slide, undefined);
    assert.deepEqual(reduced.reveals, [null, null]);
    assert.deepEqual(reduced.arrivals, [0, 0, 0]);
  } finally {
    await chrome.send("Emulation.setEmulatedMedia", { features: [] });
  }
}

async function inspectModelStack() {
  const models = ["gpt-9-sol-4", "gpt-9-sol-7", "gpt-9-luna-2", "gpt-9-astra-6"];
  const at = timestamp(-2000);
  await append(
    codex,
    models.flatMap((model, index) => {
      const turn_id = `future-turn-${index}`;
      return [
        { type: "turn_context", timestamp: at, payload: { turn_id, model } },
        {
          type: "token_usage_record",
          timestamp: at,
          payload: {
            turn_id,
            response_id: `future-response-${index}`,
            usage: { input_tokens: 400, output_tokens: 100 },
          },
        },
      ];
    }),
  );
  await selectRange("5m", models[0]);
  const canvas = `${meter}.querySelector('canvas[aria-label^="Completed requests"]')`;
  const series = `(() => {
    const chart = Chart.getChart(${canvas});
    const models = ${JSON.stringify(models)};
    return models.map(model => chart.data.datasets.findIndex(d => d.label === model));
  })()`;
  await chrome.waitFor(`${series}.every(index => index >= 0)`);
  await chrome.waitFor(`(() => {
    const segments = [...${meter}.querySelectorAll(".agents-meter-token-plot .agents-meter-segment")];
    return ${JSON.stringify(models)}.every(model => segments.some(mark => mark.dataset.model === model));
  })()`);
  assert.equal(
    await chrome.evaluate(`${meter}.querySelectorAll(".agents-meter-feed li").length`),
    5,
  );
  const modelAxes = await chrome.evaluate(`(() => {
    return [...${meter}.querySelectorAll(".agents-history-model-bars canvas")].map(canvas => {
      const chart = Chart.getChart(canvas);
      const axis = chart.scales.y;
      const rows = chart.getDatasetMeta(0).data;
      const ticks = axis.ticks.map((tick, index) => ({
        label: tick.label, y: axis.getPixelForTick(index),
      }));
      return { labels: chart.data.labels, ticks, rows: rows.map(row => row.y), font: axis.options.ticks.font.size };
    });
  })()`);
  assert.equal(modelAxes.length, 2);
  for (const { labels, ticks, rows, font } of modelAxes) {
    assert.ok(labels.length > 5, "the fixture needs more models than the timeline's tick limit");
    assert.deepEqual(
      ticks.map(({ label }) => label),
      labels,
      "every model has an axis label",
    );
    assert.deepEqual(
      ticks.map(({ y }) => y),
      rows,
      "each label aligns with its own bar",
    );
    assert.ok(ticks.every(({ y }, index) => index === 0 || y - ticks[index - 1].y >= font));
  }
  for (const theme of ["light", "dark"]) {
    await chrome.evaluate(`document.querySelector('[data-theme-choice="${theme}"]').click()`);
    await chrome.evaluate(
      "new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))",
    );
    await chrome.evaluate(`Promise.all(document.getAnimations()
      .filter(animation => animation.effect?.getComputedTiming().iterations !== Infinity)
      .map(animation => animation.finished.catch(() => null)))`);
    const stacked = await chrome.evaluate(`(() => {
      const canvas = ${canvas};
      const chart = Chart.getChart(canvas);
      const datasets = ${series};
      const bars = datasets.map(ds => chart.data.datasets[ds]);
      const bin = bars[0].data.findIndex((value, index) => value && bars.every(bar => bar.data[index]));
      if (bin < 0) return null;
      const legend = [...${meter}.querySelectorAll(".agents-history-legend > span")];
      const context = canvas.getContext("2d");
      const box = canvas.getBoundingClientRect();
      const marks = datasets.map((ds) => {
        const bar = chart.getDatasetMeta(ds).data[bin];
        const legendMark = legend.find(entry => entry.textContent === chart.data.datasets[ds].label);
        const center = bar.getCenterPoint();
        const pixel = context.getImageData(Math.floor(center.x * canvas.width / box.width),
          Math.floor(center.y * canvas.height / box.height), 1, 1).data;
        const model = chart.data.datasets[ds].label;
        const live = [...${meter}.querySelectorAll(".agents-meter-token-plot .agents-meter-segment")]
          .filter(mark => mark.dataset.model === model).map(mark => getComputedStyle(mark).backgroundColor);
        return { model, color: bar.options.backgroundColor,
          legend: getComputedStyle(legendMark.querySelector("i")).backgroundColor,
          pixel: [...pixel], live };
      });
      return marks;
    })()`);
    assert.ok(stacked, "new models share a stack in the same time bucket");
    assert.ok(stacked.every((mark) => mark.color === mark.legend));
    assert.ok(
      stacked.every((mark) => mark.live.length === 2 && mark.live.every((c) => c === mark.legend)),
    );
    assert.equal(new Set(stacked.map(({ pixel }) => pixel.join(","))).size, models.length);
    const transfer =
      await chrome.evaluate(`[...${meter}.querySelectorAll(".agents-flow-arrows > span")]
      .map(mark => {
        const dot = getComputedStyle(mark.querySelector("i"));
        return {model:mark.dataset.model, color:dot.backgroundColor};
      })`);
    const current = stacked.find((mark) => mark.model === transfer[0].model);
    assert.ok(current, "the transfer markers identify the model from the latest completion");
    assert.ok(
      transfer.every(({ model, color }) => model === current.model && color === current.legend),
    );
    const requestPaint = await chrome.evaluate(`[...${meter}.querySelectorAll(
      '.agents-meter-lane[data-metric="responses"] .agents-meter-segment'
    )].map(mark => getComputedStyle(mark).backgroundColor)`);
    assert.equal(new Set(requestPaint).size, 1, "completed requests share one color");
    assert.ok(stacked.every((mark) => mark.legend !== requestPaint[0]));
    await capture(`related-models-${theme}`);
  }
  await chrome.evaluate("document.querySelector('[data-theme-choice=\"light\"]').click()");
}

// The pointer comes from the bar's actual painted center. Moving within a single bar
// should never nudge the tooltip, and the tooltip must leave the hovered graph visible.
async function inspectChartTip() {
  await chrome.evaluate(`${inputChart}.scrollIntoView({block:"center"})`);
  const point = await chrome.evaluate(`(() => {
    const canvas = ${inputChart};
    const chart = Chart.getChart(canvas);
    const index = chart.data.labels.findIndex(label => label.includes("archive-model"));
    const bar = chart.getDatasetMeta(0).data[index];
    const rect = canvas.getBoundingClientRect();
    return {x: rect.left + (bar.x + bar.base) / 2, y: rect.top + bar.y};
  })()`);
  await hover(point.x, point.y);
  await chrome.waitFor(`${tip}?.textContent.includes("archive-model")`);
  const read = `(() => {
    const box = ${inputChart}.getBoundingClientRect();
    const rect = ${tip}.getBoundingClientRect();
    return {x: rect.x, y: rect.y, w: rect.width, h: rect.height,
      inside: rect.left >= 0 && rect.top >= 0 && rect.right <= innerWidth && rect.bottom <= innerHeight,
      separate: rect.top >= box.bottom || box.top >= rect.bottom || rect.left >= box.right || box.left >= rect.right};
  })()`;
  const before = await chrome.evaluate(read);
  assert.ok(before.inside && before.separate, JSON.stringify(before));
  await hover(point.x + 2, point.y);
  await chrome.evaluate(
    "new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))",
  );
  assert.deepEqual(await chrome.evaluate(read), before);
  await capture("history-tooltip");
  await hover(1, 1);
  await chrome.waitFor(`!${tip}?.textContent.includes("archive-model")`);
  // Sample the canvas itself so the check sees the color Chart.js actually paints.
  // Normalizing all channels by the brightest one distinguishes a shade from a change
  // in saturation. Two byte values allow for 8-bit rounding before and after shading.
  function sampleHistoricalBar(canvas) {
    const chart = Chart.getChart(canvas);
    const horizontal = chart.options.indexAxis === "y";
    const dataset = horizontal
      ? 0
      : chart.data.datasets.findIndex((d) => d.label.includes("codex-meter"));
    const index = horizontal
      ? chart.data.labels.indexOf("codex-meter")
      : chart.data.datasets[dataset].data.findIndex((n) => n > 0);
    const bar = chart.getDatasetMeta(dataset).data[index];
    const center = bar.getCenterPoint();
    const box = canvas.getBoundingClientRect();
    const x = Math.floor((center.x * canvas.width) / box.width);
    const y = Math.floor((center.y * canvas.height) / box.height);
    const pixel = canvas.getContext("2d").getImageData(x, y, 1, 1).data;
    return {
      x: box.x + center.x,
      y: box.y + center.y,
      rgba: [...pixel],
      shade: parseFloat(getComputedStyle(canvas).getPropertyValue("--viz-bar-hover-ink")) / 100,
      geometry: [bar.x, bar.y, bar.base, bar.width, bar.height],
      active: bar.active,
    };
  }

  async function inspectHistoricalHover() {
    for (const theme of ["light", "dark"]) {
      await chrome.evaluate(`document.querySelector('[data-theme-choice="${theme}"]').click()`);
      for (const title of ["Completed requests", "Input tokens"]) {
        const canvas = `${meter}.querySelector('canvas[aria-label^="${title}"]')`;
        await chrome.evaluate(`${canvas}.scrollIntoView({block:"center"})`);
        await hover(1, 1);
        const read = `(${sampleHistoricalBar.toString()})(${canvas})`;
        await chrome.waitFor(`!${read}.active`);
        const rest = await chrome.evaluate(read);
        await hover(rest.x, rest.y);
        await chrome.waitFor(`${read}.active`);
        const active = await chrome.evaluate(read);
        const detail = JSON.stringify({ theme, title, rest, active });
        assert.deepEqual(active.geometry, rest.geometry, detail);
        const rgb = rest.rgba.slice(0, 3);
        assert.equal(active.rgba[3], rest.rgba[3], detail);
        assert.ok(rest.shade > 0 && rest.shade < 1, detail);
        assert.ok(
          rgb.every((channel, i) => Math.abs(channel * rest.shade - active.rgba[i]) <= 2),
          detail,
        );
        await hover(1, 1);
      }
    }
  }
  await inspectHistoricalHover();
}

try {
  await chrome.send("Network.enable");
  const releaseStartup = await delayRequest("*/api/tree*", "*/api/plugin/agents/catalog*");
  try {
    await chrome.send("Page.navigate", { url: `${base}/view/` });
    await chrome.waitFor(
      `Boolean(${meter}?.closest(".agents-home").querySelector(".agents-progress .index-progress-spinner"))`,
      45000,
    );
    await chrome.waitFor(
      `/\\d/.test(${meter}?.closest(".agents-home").querySelector(".agents-active-count")?.textContent ?? "")`,
    );
  } finally {
    const heldPaths = await releaseStartup();
    assert.ok(heldPaths.includes("/api/tree") && heldPaths.includes("/api/plugin/agents/catalog"));
  }
  await append(claude, [assistant("first", "claude-meter", -5000, 13, 7)]);
  const context = { turn_id: "meter-turn", model: "codex-meter" };
  await append(codex, [
    { type: "turn_context", timestamp: timestamp(-3000), payload: context },
    {
      type: "token_usage_record",
      timestamp: timestamp(-2500),
      payload: {
        turn_id: context.turn_id,
        response_id: "meter-first",
        usage: {
          input_tokens: 1100050,
          output_tokens: 7009,
          cached_input_tokens: 10,
          reasoning_output_tokens: 4,
        },
      },
    },
  ]);
  const newestRequest = `${meter}?.querySelector(".agents-meter-feed li:last-child")`;
  await chrome.waitFor(`${newestRequest}?.textContent.includes("codex-meter")`, 60000);
  assert.equal(await chrome.evaluate(`${radio("15m")}.getAttribute("aria-checked")`), "true");
  assert.doesNotMatch(await chrome.evaluate(`${meter}.innerText`), /Latest response|Last 2 min/);
  const packetLayout = `(() => {
    const root = ${meter};
    const box = (el) => {
      const {x,y,width,height} = el.getBoundingClientRect();
      return [x,y,width,height].map(Math.round);
    };
    return {
      boxes: [...root.querySelectorAll('.agents-meter-feed, .agents-meter-flow, .agents-meter-lanes')].map(box),
      fade: getComputedStyle(root.querySelector('.agents-meter-feed ol')).maskImage,
      scaleFont: getComputedStyle(root.querySelector('.agents-meter-scale')).fontSize,
      smallFont: getComputedStyle(root).getPropertyValue('--ui-small-font-size').trim(),
    };
  })()`;
  const beforePacket = await chrome.evaluate(packetLayout);
  assert.equal(beforePacket.scaleFont, beforePacket.smallFont);
  assert.match(beforePacket.fade, /linear-gradient/);
  assert.match(
    await chrome.evaluate(`${newestRequest}.getAttribute("aria-label")`),
    /codex-meter, 1,100,050 input tokens, 7,009 output tokens/,
  );
  assert.match(await chrome.evaluate(`${newestRequest}.innerText`), /↑ 1,100,050\s+↓ 7,009/);
  const requestReading = await chrome.evaluate(`(() => {
    const reading = ${meter}.querySelector('.agents-meter-reading[data-metric="responses"] strong');
    const decimal = new Intl.NumberFormat().formatToParts(1.5)
      .find((part) => part.type === "decimal").value;
    return { value: reading.textContent, tooltip: reading.dataset.tipText, decimal };
  })()`);
  const [wholeRequests, fractionalRequests, extra] = requestReading.value.split(
    requestReading.decimal,
  );
  assert.match(wholeRequests, /\p{Decimal_Number}/u);
  assert.match(fractionalRequests, /^\p{Decimal_Number}$/u);
  assert.equal(extra, undefined);
  assert.ok(
    requestReading.tooltip.startsWith(`${requestReading.value} completed requests per minute`),
  );
  const tokenReadouts = await chrome.evaluate(`[...${meter}.querySelectorAll(
      '.agents-meter-reading[data-metric="input"] strong, .agents-meter-reading[data-metric="output"] strong, .agents-meter-ruler [data-axis="limit"]'
    )].map(element => element.textContent.trim())`);
  assert.equal(tokenReadouts.length, 4);
  for (const reading of tokenReadouts) {
    assert.match(reading, /^(?:[↑↓] )?\d+(?:,\d{3})*$/);
  }
  const requestCenter = await chrome.evaluate(`(async () => {
    const row = ${newestRequest};
    await Promise.all(row.getAnimations().map(animation => animation.finished));
    const {x, y, width, height} = row.getBoundingClientRect();
    return [x + width / 2, y + height / 2];
  })()`);
  await hover(...requestCenter);
  await chrome.waitFor(`${tip}?.textContent.includes("1,100,050 input tokens")`);
  assert.deepEqual(await chrome.evaluate(`${tip}.innerText.split("\\n")`), [
    "codex-meter",
    "1,100,050 input tokens",
    "7,009 output tokens",
    "10 reused input tokens",
    "4 reasoning output tokens",
  ]);
  await hover(1, 1);
  const direction = `(() => {
    const flow = ${meter}.querySelector(".agents-meter-flow");
    return {
      label: flow.getAttribute("aria-label"),
      tooltip: flow.dataset.tipText,
      diameters: [...flow.querySelectorAll(".agents-flow-arrows i")].map(dot =>
        parseFloat(getComputedStyle(dot).width)),
      device: flow.querySelector("svg").getBoundingClientRect().width,
      glyph: parseFloat(getComputedStyle(flow).getPropertyValue("--icon-glyph")),
    };
  })()`;
  const firstFlow = await chrome.evaluate(direction);
  assert.equal(firstFlow.label, firstFlow.tooltip);
  assert.match(
    firstFlow.label,
    /1,100,050 input tokens to the server.*7,009 output tokens to the laptop/,
  );
  assert.ok(firstFlow.device > firstFlow.glyph);
  assert.equal(firstFlow.diameters[0], firstFlow.diameters[1]);
  assert.ok(firstFlow.diameters[0] > 0 && firstFlow.diameters[0] < firstFlow.glyph);
  await capture("live");
  await chrome.evaluate(`(() => {
    const animate = Element.prototype.animate;
    window.requestArrivals = [];
    Element.prototype.animate = function(frames, options) {
      if (this.matches(".agents-meter-feed li, .agents-flow-arrows i")) {
        window.requestArrivals.push(frames[0].transform);
      }
      return animate.call(this, frames, options);
    };
    window.restoreRequestAnimation = () => { Element.prototype.animate = animate; };
  })()`);
  try {
    await append(claude, [assistant("second", "claude-meter", 0, 23, 6)]);
    await chrome.waitFor(
      `${newestRequest}?.getAttribute("aria-label").includes("claude-meter, 30 input tokens")`,
      60000,
    );
    const arrivals = await chrome.evaluate("window.requestArrivals");
    assert.ok(arrivals.includes("translateY(100%)"), "new rows come in from below");
    assert.ok(arrivals.includes("translateY(6px)") && arrivals.includes("translateY(-6px)"));
  } finally {
    await chrome.evaluate("window.restoreRequestAnimation()");
  }
  assert.deepEqual(
    await chrome.evaluate(packetLayout),
    beforePacket,
    "new readings preserve the feed window and chart positions",
  );
  const nextFlow = await chrome.evaluate(direction);
  assert.match(nextFlow.label, /30 input tokens to the server.*6 output tokens to the laptop/);
  assert.deepEqual(
    nextFlow.diameters,
    firstFlow.diameters,
    "dot size does not encode token volume",
  );
  // Two input streams: 1,100,050 (including 10 cached) from Codex, then 20 and 30
  // (including cache reads/writes) from Claude. All three observations are recent.
  const liveTotals = await chrome.evaluate(
    `[...${meter}.querySelectorAll(".agents-meter-reading strong")].map(el=>el.textContent)`,
  );
  assert.deepEqual(
    liveTotals.map((s) => Number(s.replaceAll(",", ""))),
    [1.5, 550050, 3511],
  );
  await inspectLiveBin();
  await inspectLiveIntervals();
  await selectRange("5m", "codex-meter");
  assert.doesNotMatch(
    await chrome.evaluate(`${inputChart}.getAttribute("aria-label")`),
    /archive-model|earlier-model/,
  );
  // Observe the real index progress and the layout the browser paints at each update.
  await chrome.evaluate(`(() => {
    const home = ${meter}.closest(".agents-home");
    const history = home.querySelector(".agents-meter-history");
    const samples = [];
    const measure = () => {
      const status = history.querySelector("[role=status]")?.textContent;
      const top = home.getBoundingClientRect().top;
      const ys = [...home.querySelectorAll(".agents-history-canvas, .agents-totals, .agents-recent")].map(el => Math.round(el.getBoundingClientRect().top-top));
      const row = {status, ys};
      if (JSON.stringify(row) !== JSON.stringify(samples.at(-1))) samples.push(row);
    };
    const observer = new MutationObserver(() => requestAnimationFrame(measure));
    observer.observe(history, {subtree:true, childList:true, characterData:true});
    measure();
    window.readHistoryProgress = () => {observer.disconnect(); measure(); return samples};
  })()`);
  await chrome.evaluate(`${radio("6h")}.click()`);
  const sixHours = await chrome.evaluate(
    `fetch("/api/plugin/agents/usage?folder=&range=6h&sync=1").then(r=>r.json())`,
  );
  await chrome.waitFor(
    `${inputChart}?.getAttribute("aria-label").includes("earlier-model")`,
    60000,
  );
  const sixHourLabels = await chrome.evaluate(`${inputChart}.getAttribute("aria-label")`);
  assert.match(sixHourLabels, /earlier-model 310/);
  assert.doesNotMatch(sixHourLabels, /archive-model/);
  assert.deepEqual(
    [sixHours.totals.responses, sixHours.totals.input, sixHours.totals.output],
    [4, 1100410, 7039],
  );
  const step = sixHours.bucket_seconds;
  const recordBucket = Math.floor(Date.parse(earlierAt) / 1000 / step) * step;
  assert.equal(
    sixHours.buckets
      .find((b) => b.start === recordBucket)
      ?.groups.find((g) => g.model === "earlier-model")?.responses,
    1,
    "the backfilled record belongs to its completion time",
  );
  const earlierStack = await chrome.evaluate(`(() => {
    const canvas = ${meter}.querySelector('canvas[aria-label^="Completed requests"]');
    return Chart.getChart(canvas).data.datasets.find(d => d.label.includes("earlier-model"))?.data;
  })()`);
  // Direct route and chart may straddle a five-minute boundary. Check the earlier
  // half of the graph around three hours ago, independently of its formatted labels.
  assert.equal(
    earlierStack.reduce((a, b) => a + b, 0),
    1,
  );
  assert.ok(Math.abs(earlierStack.indexOf(1) - earlierStack.length / 2) <= 2);
  const progress = await chrome.evaluate("window.readHistoryProgress()");
  if (process.env.METABROWSER_USAGE_SHOTS) {
    await writeFile(
      join(process.env.METABROWSER_USAGE_SHOTS, "history-progress.json"),
      JSON.stringify(progress, null, 2),
    );
  }
  for (const sample of progress) {
    assert.deepEqual(sample.ys, progress[0].ys, "index progress moved the graphs or session lists");
  }
  await capture("six-hour-backfill");
  const activity = `${meter}.querySelector(".agents-turn-activity")`;
  await chrome.waitFor(
    `${activity}?.querySelector(".agents-turn-scale")?.textContent.includes("5 min per bar") &&
    ${activity}.querySelector(".agents-turn-plot [role=listitem]")?.getBoundingClientRect().height > 0`,
    45000,
  );
  const turnPlot = await chrome.evaluate(`(() => {
    const section = ${activity};
    const plot = section.querySelector(".agents-turn-plot");
    const {height,width} = plot.getBoundingClientRect();
    return {title: section.querySelector("h5").textContent, name: plot.getAttribute("aria-label"),
      height, width, description: section.querySelector(".agents-turn-description").textContent,
      scale: section.querySelector(".agents-turn-scale").textContent, bins:plot.childElementCount};
  })()`);
  assert.equal(turnPlot.title, "Active Codex sessions");
  assert.match(turnPlot.name, /Codex sessions.*turn in flight/);
  assert.ok(turnPlot.width > 0 && turnPlot.height > 0 && turnPlot.bins > 1);
  if (process.env.METABROWSER_USAGE_SHOTS) {
    await chrome.evaluate(`${activity}.scrollIntoView({block:"center"})`);
    await capture("six-hour-turn-activity");
    await writeFile(
      join(process.env.METABROWSER_USAGE_SHOTS, "turn-activity.json"),
      JSON.stringify(turnPlot, null, 2),
    );
  }
  const snapshot = await chrome.evaluate(
    `fetch("/api/plugin/agents/usage?folder=&range=7d&sync=1").then(r=>r.json())`,
  );
  assert.deepEqual(
    [snapshot.totals.responses, snapshot.totals.input, snapshot.totals.output],
    [5, 1100617, 7069],
  );
  await selectRange("7d", "archive-model");
  const labels = await chrome.evaluate(
    `[...${meter}.querySelectorAll("canvas")].map(c=>c.getAttribute("aria-label"))`,
  );
  assert.ok(
    labels.some((label) => label.includes("archive-model 207")),
    labels.join("\n"),
  );
  assert.ok(
    labels.some((label) => label.includes("archive-model 30")),
    labels.join("\n"),
  );
  // The catalog has compressed rollouts as well as the two readable metering files.
  const live = await chrome.evaluate(
    `fetch("/api/plugin/agents/usage?folder=&range=live").then(r=>r.json())`,
  );
  assert.equal(live.coverage.partial, true);
  const coverage = `${meter}.querySelector(".agents-meter-coverage details")`;
  await chrome.evaluate(`${coverage}.querySelector("summary").click()`);
  const explanation = await chrome.evaluate(`${coverage}.innerText`);
  assert.ok(
    live.coverage.notes.every((note) => explanation.includes(note)),
    explanation,
  );
  await chrome.evaluate(`${coverage}.querySelector("summary").click()`);
  await inspectChartTip();
  await inspectWidths();
  await inspectModelStack();
  await inspectSlotMotion();
  await inspectInitialLayout();
} catch (error) {
  await capture("failure");
  const state = await chrome.evaluate(`({meter: ${meter}?.innerText, tip:${tip}?.innerText})`);
  throw new Error(JSON.stringify({ ...state, usageReplies: usageReplies.slice(-12) }), {
    cause: error,
  });
} finally {
  await chrome.close();
}
