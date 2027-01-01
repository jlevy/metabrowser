// Headless Chrome test for the live token speedometer, 3-arc model history charts,
// Codex turn-activity panel, Human/Automated session groups, and collapsible disclosures.
//
//   CHROME_BIN=/path/to/chrome CHROME_PROFILES=/dir/the/caller/removes \
//     node tests/dom/agents-usage-chrome.mjs <server base URL> <expectations JSON>

import { appendFile } from "node:fs/promises";
import { launchChrome } from "./chrome-session.mjs";

const [base, expectationsJson] = process.argv.slice(2);
const profiles = process.env.CHROME_PROFILES;
if (!base || !expectationsJson || !process.env.CHROME_BIN || !profiles) {
  throw new Error("usage: CHROME_BIN CHROME_PROFILES agents-usage-chrome.mjs <URL> <expectations>");
}
const expected = JSON.parse(expectationsJson);
const failures = [];
let checks = 0;
const check = (label, ok, detail = "") => {
  checks += 1;
  if (!ok) {
    failures.push(
      `${label}${detail ? `: ${typeof detail === "string" ? detail : JSON.stringify(detail)}` : ""}`,
    );
  }
};
const began = Date.now();
const step = (name) =>
  process.stderr.write(`${((Date.now() - began) / 1000).toFixed(1)} s ${name}\n`);

const SHOWN = `(() => {
  const pane = document.querySelector(".preview-pane");
  if (!pane || pane.querySelector(":scope > .preview-file-stage")) {
    return null;
  }
  const host = pane.querySelector(':scope > .preview-surface-host[data-surface-state="active"]') ?? pane;
  const tab = host.querySelector(":scope > .tab-bar > .tab-btn.active");
  const view = host.querySelector(':scope > [data-active-view="true"]');
  return tab && view && tab.dataset.tab === view.dataset.tabContent ? { pane: host, tab, view } : null;
})()`;

async function until(chrome, expression, ms = 25000) {
  try {
    await chrome.waitFor(expression, ms);
    return true;
  } catch {
    return false;
  }
}

const chrome = await launchChrome(process.env.CHROME_BIN, { profiles, width: 1280, height: 900 });
step("launched");
try {
  await chrome.send("Page.enable");
  await chrome.send("Page.navigate", { url: `${base}/view/` });
  await until(chrome, "Boolean(window.metabrowser?.registerView)");
  await until(chrome, `Boolean(${SHOWN}?.view.querySelector(".agents-meter"))`);

  // Progress line sits directly under the heading above the speedometer so crawl progress is visible above the fold.
  const orderCheck = await chrome.evaluate(`(() => {
    const view = ${SHOWN}?.view;
    const progress = view?.querySelector(".agents-progress")?.getBoundingClientRect();
    const meter = view?.querySelector(".agents-meter")?.getBoundingClientRect();
    return {
      hasBoth: Boolean(progress && meter),
      progressAboveMeter: Boolean(progress && meter && progress.top < meter.top),
    };
  })()`);
  check(
    "session crawl progress sits above the speedometer (above the fold)",
    orderCheck.hasBoth && orderCheck.progressAboveMeter,
    orderCheck,
  );

  // Wait for live meter bins, recent feed, and default 15m model history charts to paint.
  check(
    "live meter renders bins and recent feed",
    await until(
      chrome,
      `(() => {
        const view = ${SHOWN}?.view;
        return Boolean(view?.querySelector(".agents-meter-bin")) &&
          (view?.querySelectorAll(".agents-meter-feed li").length ?? 0) >= 2;
      })()`,
    ),
  );
  check(
    "model history renders 3 Chart.js canvases and multi-provider legend",
    await until(
      chrome,
      `(() => {
        const view = ${SHOWN}?.view;
        return (view?.querySelectorAll(".agents-history-canvas canvas").length ?? 0) === 3 &&
          (view?.querySelectorAll(".agents-history-legend .agents-model-mark").length ?? 0) >= 3;
      })()`,
    ),
  );
  check(
    "Codex turn-activity panel mounts and paints peak concurrency",
    await until(
      chrome,
      `(() => {
        const view = ${SHOWN}?.view;
        const section = view?.querySelector(".agents-turn-activity");
        return Boolean(section && !section.hidden && /Peak \\d+/.test(section.querySelector(".agents-turn-description")?.textContent ?? ""));
      })()`,
    ),
  );
  step("initial meter and charts");

  // 3-arc OKLCH colors + MenuMeters speedometer alignment:
  // - Claude, Gemini/Antigravity, and Codex marks resolve distinct colors in both themes.
  // - Shared `window.MetabrowserMeterPrimitives` loads on demand with idle 1px hairlines
  //   (`data-idle="true"`) on empty bins and directional `--meter-bw-up-text` /
  //   `--meter-bw-down-text` inks on active input/output readings, rulers, and feed cells.
  check(
    "shared MenuMeters primitives runtime loads on demand",
    await until(
      chrome,
      "typeof window.MetabrowserMeterPrimitives?.createConveyorClock === 'function'",
    ),
  );
  for (const theme of ["light", "dark"]) {
    await chrome.evaluate(`document.documentElement.setAttribute("data-theme", "${theme}")`);
    await chrome.evaluate(
      "new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))",
    );
    const visual = await chrome.evaluate(`(() => {
      const view = ${SHOWN}.view;
      const rootStyle = getComputedStyle(document.documentElement);
      const resolveToken = (varName) => {
        const probe = document.createElement("span");
        probe.style.color = "var(" + varName + ")";
        document.body.append(probe);
        const color = getComputedStyle(probe).color;
        probe.remove();
        return color;
      };
      const legendColors = [...view.querySelectorAll(".agents-history-legend > span")].map((entry) => {
        const mark = entry.querySelector(".agents-model-mark");
        return { label: entry.textContent.trim(), bg: getComputedStyle(mark).backgroundColor };
      });
      const inputReading = view.querySelector('.agents-meter-reading[data-metric="input"] strong');
      const outputReading = view.querySelector('.agents-meter-reading[data-metric="output"] strong');
      const inputRuler = view.querySelector('.agents-meter-ruler [data-metric="input"][data-axis="limit"]');
      const outputRuler = view.querySelector('.agents-meter-ruler [data-metric="output"][data-axis="limit"]');
      const feedUp = view.querySelector('.agents-meter-feed-rate[data-direction="up"][data-zero="false"]');
      const feedDown = view.querySelector('.agents-meter-feed-rate[data-direction="down"][data-zero="false"]');
      const idleBins = view.querySelectorAll('.agents-meter-bin[data-idle="true"], .agents-meter-half[data-idle="true"]').length;
      const activeBins = view.querySelectorAll('.agents-meter-bin[data-idle="false"], .agents-meter-half[data-idle="false"]').length;
      return {
        legendColors,
        upToken: resolveToken("--meter-bw-up-text"),
        downToken: resolveToken("--meter-bw-down-text"),
        mutedToken: resolveToken("--muted"),
        inputReadingColor: inputReading ? getComputedStyle(inputReading).color : null,
        outputReadingColor: outputReading ? getComputedStyle(outputReading).color : null,
        inputRulerColor: inputRuler ? getComputedStyle(inputRuler).color : null,
        outputRulerColor: outputRuler ? getComputedStyle(outputRuler).color : null,
        feedUpColor: feedUp ? getComputedStyle(feedUp).color : null,
        feedDownColor: feedDown ? getComputedStyle(feedDown).color : null,
        idleBins,
        activeBins,
        theme: rootStyle.colorScheme,
      };
    })()`);
    const unique = new Set(visual.legendColors.map((c) => c.bg));
    check(
      `3-arc model palette paints distinct non-transparent colors in ${theme} theme`,
      visual.legendColors.length >= 3 &&
        unique.size >= 3 &&
        ![...unique].includes("rgba(0, 0, 0, 0)"),
      visual.legendColors,
    );
    check(
      `token speedometer shares MenuMeters directional ↑/↓ accents and idle hairlines in ${theme} theme`,
      visual.idleBins > 0 &&
        visual.activeBins > 0 &&
        visual.upToken !== visual.mutedToken &&
        visual.downToken !== visual.mutedToken &&
        visual.upToken !== visual.downToken &&
        visual.inputReadingColor === visual.upToken &&
        visual.outputReadingColor === visual.downToken &&
        visual.inputRulerColor === visual.upToken &&
        visual.outputRulerColor === visual.downToken &&
        visual.feedUpColor === visual.upToken &&
        visual.feedDownColor === visual.downToken,
      visual,
    );
  }
  step("3-arc palette and MenuMeters alignment themes");

  // Live append appears in the recent feed without page reload.
  const appendRecord = {
    type: "assistant",
    sessionId: expected.claudeSessionId,
    uuid: "u-live-append",
    parentUuid: null,
    timestamp: new Date().toISOString(),
    message: {
      id: "msg_live_chrome_append",
      model: "claude-opus-4-6",
      role: "assistant",
      content: [{ type: "text", text: "live append" }],
      usage: { input_tokens: 777, output_tokens: 111 },
    },
  };
  await appendFile(expected.claudeLiveFile, `${JSON.stringify(appendRecord)}\n`);
  check(
    "live append streams into the speedometer recent feed",
    await until(
      chrome,
      `(() => {
        const items = [...(${SHOWN}?.view.querySelectorAll(".agents-meter-feed li") ?? [])];
        return items.some((li) => li.textContent.includes("claude-opus-4-6"));
      })()`,
      12000,
    ),
  );
  step("live append");

  // Switch live bucket interval (5s -> 10s) and history range (15m -> 24h -> all).
  await chrome.evaluate(
    `${SHOWN}.view.querySelector('.agents-meter-bucket [data-chip-value="10s"]').click()`,
  );
  check(
    "switching live bar interval updates bucket seconds to 10",
    await until(
      chrome,
      `${SHOWN}?.view.querySelector('.agents-meter-plot[data-bucket-seconds="10"]') !== null`,
    ),
  );
  await chrome.evaluate(
    `${SHOWN}.view.querySelector('.agents-meter-range [data-chip-value="all"]').click()`,
  );
  check(
    "switching history range to all updates chart summary",
    await until(
      chrome,
      `(${SHOWN}?.view.querySelector(".agents-history-note")?.textContent ?? "").includes("all time")`,
    ),
  );
  step("bucket and range switches");

  // Open Meter sources disclosure and confirm engine provenance & sampled paths.
  await chrome.evaluate(`${SHOWN}.view.querySelector(".agents-meter-coverage summary").click()`);
  const sourcesInfo = await chrome.evaluate(`(() => {
    const details = ${SHOWN}.view.querySelector(".agents-meter-coverage details");
    return {
      open: Boolean(details?.open),
      expanded: details?.querySelector("summary")?.getAttribute("aria-expanded"),
      paths: details?.querySelectorAll(".agents-meter-source-paths li").length ?? 0,
    };
  })()`);
  check(
    "Meter sources disclosure expands and lists sampled sources",
    sourcesInfo.open && sourcesInfo.expanded === "true" && sourcesInfo.paths >= 2,
    sourcesInfo,
  );

  // Collapsible section disclosure preserves mounted charts across collapse/expand.
  const toggleResult = await chrome.evaluate(`(() => {
    const section = ${SHOWN}.view.querySelector(".agents-meter .agents-disclosure-section");
    const button = section?.querySelector(".agents-section-toggle");
    const before = button?.getAttribute("aria-expanded");
    button?.click();
    const collapsed = section?.classList.contains("agents-section-collapsed") && button?.getAttribute("aria-expanded") === "false";
    button?.click();
    const reopened = !section?.classList.contains("agents-section-collapsed") && button?.getAttribute("aria-expanded") === "true";
    return { before, collapsed, reopened };
  })()`);
  check(
    "collapsible section disclosure toggles cleanly",
    toggleResult.before === "true" && toggleResult.collapsed && toggleResult.reopened,
    toggleResult,
  );

  // Human-started vs Automated two-column at 1280px, single-column and zero overflow at 640px.
  const wideGroups = await chrome.evaluate(`(() => {
    const cols = [...${SHOWN}.view.querySelectorAll(".agents-recent .agents-session-group")].map((el) => el.getBoundingClientRect());
    return { count: cols.length, sideBySide: cols.length === 2 && Math.abs(cols[0].top - cols[1].top) < 4 && cols[1].left > cols[0].right };
  })()`);
  check(
    "recent roster shows Human-started and Automated side by side at 1280px",
    wideGroups.sideBySide,
    wideGroups,
  );

  await chrome.send("Emulation.setDeviceMetricsOverride", {
    width: 640,
    height: 900,
    deviceScaleFactor: 1,
    mobile: false,
  });
  await chrome.evaluate(
    "new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))",
  );
  const narrowLayout = await chrome.evaluate(`(() => {
    const root = ${SHOWN}.view.querySelector(".agents-meter").getBoundingClientRect();
    const outside = [...${SHOWN}.view.querySelectorAll(".agents-meter-lane, .agents-meter-range button, .agents-history-canvas canvas")].filter((el) => {
      const r = el.getBoundingClientRect();
      return r.width > 0 && (r.left < root.left - 1 || r.right > root.right + 1);
    }).map((el) => el.className || el.tagName);
    const cols = [...${SHOWN}.view.querySelectorAll(".agents-recent .agents-session-group")].map((el) => el.getBoundingClientRect());
    return { outside, stacked: cols.length === 2 && cols[1].top >= cols[0].bottom - 2 };
  })()`);
  check(
    "narrow 640px layout has zero horizontal overflow",
    narrowLayout.outside.length === 0,
    narrowLayout,
  );
  check(
    "Human-started and Automated stack into one column at 640px",
    narrowLayout.stacked,
    narrowLayout,
  );
  step("responsive widths");

  // Navigating to a session and returning via history.back() restores the retained home
  // surface immediately (suspend/resume + stale-while-revalidate cache) without blanking.
  await chrome.evaluate(
    `${SHOWN}.view.querySelector(".agents-recent a[data-agents-open]").click()`,
  );
  check(
    "clicking a recent session opens the Session view",
    await until(chrome, `${SHOWN}?.tab.dataset.tab === "session"`),
  );
  await chrome.evaluate("window.history.back()");
  check(
    "returning to the Agents home restores totals and live meter bins cleanly",
    await until(
      chrome,
      `(() => {
        const view = ${SHOWN}?.view;
        return ${SHOWN}?.tab.dataset.tab === "agents" &&
          Boolean(view?.querySelector(".agents-meter-bin")) &&
          (view?.querySelector(".agents-stat-value")?.textContent ?? "—") !== "—";
      })()`,
    ),
  );
  step("back navigation resume");
} finally {
  await chrome.close();
}

if (failures.length > 0) {
  process.stderr.write(`${failures.join("\n")}\n`);
  process.exitCode = 1;
} else {
  process.stdout.write(`agents usage in Chrome: ${checks} checks passed\n`);
}
