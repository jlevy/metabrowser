// The live Conversation view in headless Chrome against a live `metab` serving synthetic homes.
//
//   CHROME_BIN=/path/to/chrome CHROME_PROFILES=/dir/the/caller/removes \
//     node tests/dom/agents-conversation-chrome.mjs <server base URL> <expectations JSON>
//
// Verifies what only a real browser engine can check:
// - Default Conversation mode mount with lazy Markdown and inline JSON Tree rendering
// - Collapsible Activity groups and 1:1 tool call <-> output jump
// - Native <dialog> JSON source inspection with focus restoration
// - Loaded-record search highlighting and match stepping
// - Inline subagent expansion and full-pane drill-down with Back-to-parent focus/scroll restore
// - Live file append streaming via /api/events/watch + SessionMonitor, and pause suppression
// - Compressed Codex indexed rollout, Antigravity transcript, and Gemini CLI JSON chat rendering
import fs from "node:fs";
import { launchChrome } from "./chrome-session.mjs";

const [base, expectationsJson] = process.argv.slice(2);
const profiles = process.env.CHROME_PROFILES;
if (!base || !expectationsJson || !process.env.CHROME_BIN || !profiles) {
  throw new Error(
    "usage: CHROME_BIN CHROME_PROFILES agents-conversation-chrome.mjs <URL> <expectations>",
  );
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

async function until(chrome, expression, ms = 20000) {
  try {
    await chrome.waitFor(expression, ms);
    return true;
  } catch {
    return false;
  }
}

async function open(chrome, url) {
  await chrome.send("Page.navigate", { url });
  await until(chrome, "Boolean(window.metabrowser?.registerView)");
  await until(chrome, `Boolean(${SHOWN})`);
}

const chrome = await launchChrome(process.env.CHROME_BIN, { profiles, width: 1280, height: 900 });
step("launched");
try {
  await chrome.send("Page.enable");
  // Observe the exact moment assistant prose rows first enter the DOM so we can assert
  // zero raw-Markdown flash (FOUC) and loaded KPress stylesheets on Frame 1.
  await chrome.send("Page.addScriptToEvaluateOnNewDocument", {
    source: `(() => {
      window.__mbConvFouc = {
        observedMarkdownOnFirstInsert: 0,
        observedUnformattedProseOnFirstInsert: 0,
        kpressSheetLoadedOnFirstInsert: 0,
      };
      const isJsonPayload = (text) => {
        const trimmed = (text || "").trim();
        const fence = /^(\`{3,}|~{3,})[ \\t]*json[ \\t]*\\r?\\n([\\s\\S]*?)\\r?\\n\\1$/i.exec(trimmed);
        try {
          const parsed = JSON.parse(fence ? fence[2] : trimmed);
          return parsed !== null && typeof parsed === "object";
        } catch {
          return false;
        }
      };
      const hasKpressStylesheet = () =>
        [...document.querySelectorAll('link[rel="stylesheet"]')].some(
          (link) => (link.href || "").includes("/kpress-static/") && Boolean(link.sheet),
        );
      const scanNode = (node) => {
        if (!(node instanceof Element)) return;
        const targets = node.matches?.(".agents-conversation-text.agents-conversation-rich-text")
          ? [node]
          : [...node.querySelectorAll(".agents-conversation-text.agents-conversation-rich-text")];
        for (const el of targets) {
          if (el.dataset.mbFoucSeen) continue;
          el.dataset.mbFoucSeen = "1";
          if (el.classList.contains("agents-conversation-markdown") && el.querySelector(".kpress-prose")) {
            window.__mbConvFouc.observedMarkdownOnFirstInsert += 1;
            if (hasKpressStylesheet()) {
              window.__mbConvFouc.kpressSheetLoadedOnFirstInsert += 1;
            }
          } else if (!isJsonPayload(el.textContent || "")) {
            window.__mbConvFouc.observedUnformattedProseOnFirstInsert += 1;
          }
        }
      };
      new MutationObserver((records) => {
        for (const rec of records) {
          for (const added of rec.addedNodes) scanNode(added);
        }
      }).observe(document, { childList: true, subtree: true });
    })();`,
  });

  // -- 1. Claude rich transcript: Markdown, inline JSON tree, Activity, 1:1 tool jump,
  //       JSON source modal + focus restore, Find bar, inline & full-pane subagents, live tail.
  await open(chrome, `${base}/view/${expected.richClaude}`);
  check(
    "Session opens on Conversation tab by default",
    await until(
      chrome,
      `${SHOWN}?.view.querySelector('[data-agents-mode="conversation"][aria-selected="true"]') !== null && ` +
        `${SHOWN}?.view.querySelectorAll(".agents-conversation-event").length >= 3`,
    ),
  );

  // Batched KPress prose renders synchronously on Frame 1 with zero raw-Markdown flash,
  // while inline JSON Tree still settles cleanly on structured assistant messages.
  check(
    "assistant Markdown fragment renders into rich prose",
    await until(
      chrome,
      `${SHOWN}?.view.querySelector(".agents-conversation-markdown strong") !== null`,
    ),
  );
  const foucCheck = await chrome.evaluate(`(() => ({
    ...window.__mbConvFouc,
    kpressPosts: performance.getEntriesByType("resource").filter((e) => e.name.includes("/api/kpress/render")).length,
  }))()`);
  check(
    "all 4 assistant Markdown messages mount pre-formatted on first DOM insertion via 1 batch POST with KPress CSS loaded",
    foucCheck.observedMarkdownOnFirstInsert >= 4 &&
      foucCheck.observedUnformattedProseOnFirstInsert === 0 &&
      foucCheck.kpressSheetLoadedOnFirstInsert >= 4 &&
      foucCheck.kpressPosts === 1,
    foucCheck,
  );
  check(
    "assistant JSON message renders inline structured tree",
    await until(
      chrome,
      `${SHOWN}?.view.querySelector(".agents-conversation-structured .structured-tree-mount") !== null`,
    ),
  );

  // Check theme cascade in light and dark mode (no broken/unrendered text, distinct surface tokens).
  const surfaces = {};
  for (const theme of ["light", "dark"]) {
    await chrome.evaluate(`document.documentElement.setAttribute("data-theme", "${theme}")`);
    surfaces[theme] = await chrome.evaluate(`(() => {
      const el = ${SHOWN}?.view.querySelector(".agents-conversation-prompt");
      return el ? getComputedStyle(el).backgroundColor : null;
    })()`);
  }
  if (!surfaces.light) {
    const diag = await chrome.evaluate(`(() => ({
      url: location.href,
      tabs: [...document.querySelectorAll(".tab-btn")].map((b) => [b.dataset.tab, b.className]),
      html: ${SHOWN}?.view.innerHTML.slice(0, 1200) ?? document.querySelector(".preview-pane")?.innerHTML.slice(0, 1200) ?? "",
    }))()`);
    step(`diag=${JSON.stringify(diag)}`);
  }
  check(
    "prompt bubble adapts across light and dark themes",
    Boolean(surfaces.light) && Boolean(surfaces.dark) && surfaces.light !== surfaces.dark,
    surfaces,
  );
  await chrome.evaluate(`document.documentElement.setAttribute("data-theme", "light")`);

  // Collapsible Activity block holds tool call + result with 1:1 Go-to-output / Go-to-call link.
  check(
    "consecutive tool steps collapse into an Activity disclosure",
    await until(
      chrome,
      `${SHOWN}?.view.querySelector(".agents-conversation-activity > details") !== null`,
    ),
  );
  const peerWorked = await chrome.evaluate(`(() => {
    const view = ${SHOWN}.view;
    const activity = view.querySelector(".agents-conversation-activity > details");
    activity.open = true;
    const nested = [...activity.querySelectorAll("details")];
    for (const d of nested) d.open = true;
    const goOut = [...activity.querySelectorAll(".agents-conversation-tool-peer")]
      .find((b) => !b.hidden && b.textContent === "Go to output");
    const goCall = [...activity.querySelectorAll(".agents-conversation-tool-peer")]
      .find((b) => !b.hidden && b.textContent === "Go to call");
    if (!goOut || !goCall) return { ok: false, hasOut: Boolean(goOut), hasCall: Boolean(goCall) };
    goOut.click();
    const outSummary = document.activeElement;
    const focusedResult =
      outSummary?.tagName === "SUMMARY" &&
      outSummary.closest("li")?.contains(goCall) === true;
    goCall.click();
    const callSummary = document.activeElement;
    const focusedCall =
      callSummary?.tagName === "SUMMARY" &&
      callSummary.closest("li")?.contains(goOut) === true;
    return { ok: focusedResult && focusedCall, focusedResult, focusedCall };
  })()`);
  check(
    "1:1 tool call and output links wire, jump, and move focus",
    peerWorked?.ok === true,
    peerWorked,
  );

  // `{}` JSON source modal opens with structured tree and restores focus on Close.
  const dialogCheck = await chrome.evaluate(`(async () => {
    const view = ${SHOWN}.view;
    const btn = view.querySelector(".agents-conversation-json");
    btn.focus();
    btn.click();
    const dialog = view.querySelector("dialog.agents-conversation-source-dialog");
    return { opened: Boolean(dialog?.open), label: dialog?.getAttribute("aria-label") };
  })()`);
  check(
    "{} button opens native JSON source dialog",
    dialogCheck?.opened === true && dialogCheck?.label === "JSON source",
    dialogCheck,
  );
  check(
    "JSON source dialog mounts structured tree",
    await until(
      chrome,
      `${SHOWN}?.view.querySelector("dialog.agents-conversation-source-dialog .structured-tree-mount") !== null`,
    ),
  );
  const focusRestored = await chrome.evaluate(`(() => {
    const view = ${SHOWN}.view;
    const btn = view.querySelector(".agents-conversation-json");
    const dialog = view.querySelector("dialog.agents-conversation-source-dialog");
    const closeBtn = dialog.querySelector("header button");
    closeBtn.click();
    return { closed: !dialog.open, restored: document.activeElement === btn };
  })()`);
  check(
    "closing JSON source dialog restores focus to invoker",
    focusRestored?.closed === true && focusRestored?.restored === true,
    focusRestored,
  );

  // Loaded-record search finds and highlights matching record.
  const findState = await chrome.evaluate(`(() => {
    const view = ${SHOWN}.view;
    const findDetails = view.querySelector(".agents-conversation-find");
    findDetails.open = true;
    const input = findDetails.querySelector('input[type="search"]');
    input.value = "NeedleToken99";
    input.dispatchEvent(new Event("input", { bubbles: true }));
    const nextBtn = [...findDetails.querySelectorAll("button")].find((b) => b.textContent === "Next match");
    nextBtn.click();
    const status = findDetails.querySelector('[role="status"]').textContent;
    const matched = view.querySelectorAll("[data-conversation-match]").length;
    findDetails.open = false;
    return { status, matched };
  })()`);
  check(
    "Find in loaded records highlights and counts matches",
    findState?.matched === 1 && /1 of 1 matches/.test(findState?.status ?? ""),
    findState,
  );

  // Live file append streams into Conversation automatically while Live is ON,
  // and does not auto-append while paused.
  fs.appendFileSync(expected.richClaudeDiskPath, `${expected.liveLine1}\n`, "utf8");
  check(
    "live append streams new assistant message into open Conversation",
    await until(
      chrome,
      `${SHOWN}?.view.textContent?.includes("LiveStreamedReplyOne") === true`,
      15000,
    ),
  );
  // Pause Live toggle, append a second line, verify it does not appear while paused,
  // then resume and verify it streams right in!
  await chrome.evaluate(`(() => {
    const view = ${SHOWN}.view;
    const liveBtn = view.querySelector('.agents-conversation-toolbar button[aria-pressed]');
    liveBtn.click();
  })()`);
  check(
    "clicking Live toggle pauses live follow",
    await until(
      chrome,
      `${SHOWN}?.view.querySelector('.agents-conversation-status[role="status"]')?.textContent === "Paused"`,
    ),
  );
  fs.appendFileSync(expected.richClaudeDiskPath, `${expected.liveLine2}\n`, "utf8");
  await new Promise((resolve) => setTimeout(resolve, 1500));
  const pausedHidden = await chrome.evaluate(
    `${SHOWN}?.view.textContent?.includes("LiveStreamedReplyTwo") === false`,
  );
  check("paused Conversation suppresses live appends", pausedHidden === true, pausedHidden);
  await chrome.evaluate(`(() => {
    const view = ${SHOWN}.view;
    const liveBtn = view.querySelector('.agents-conversation-toolbar button[aria-pressed]');
    liveBtn.click();
  })()`);
  check(
    "resuming Live toggle catches up appended records",
    await until(
      chrome,
      `${SHOWN}?.view.textContent?.includes("LiveStreamedReplyTwo") === true`,
      15000,
    ),
  );
  const afterLiveFouc = await chrome.evaluate("window.__mbConvFouc");
  check(
    "live-streamed assistant replies also mount pre-formatted with zero raw-Markdown flash",
    afterLiveFouc.observedMarkdownOnFirstInsert >= 6 &&
      afterLiveFouc.observedUnformattedProseOnFirstInsert === 0,
    afterLiveFouc,
  );
  step("rich Claude + live tail");

  // -- 2. Antigravity transcript + subagent drill-down and Back-to-parent focus restore.
  await open(chrome, `${base}/view/${expected.antigravity}`);
  check(
    "Antigravity transcript opens Conversation with subagents disclosure",
    await until(
      chrome,
      `${SHOWN}?.view.querySelectorAll(".agents-conversation-event").length >= 2 && ` +
        `[...${SHOWN}.view.querySelectorAll("details summary")].some((s) => /Subagents \\(1\\)/.test(s.textContent))`,
    ),
  );
  const drill = await chrome.evaluate(`(() => {
    const view = ${SHOWN}.view;
    const sub = [...view.querySelectorAll("details")].find((d) =>
      /Subagents \\(1\\)/.test(d.querySelector("summary")?.textContent ?? ""),
    );
    sub.open = true;
    const btn = sub.querySelector("ul.agents-conversation-family button");
    btn.dataset.testSubagentInvoker = "1";
    btn.click();
    return Boolean(btn);
  })()`);
  check("clicking family subagent drills into full-pane child frame", drill === true);
  check(
    "child frame renders Back to parent and child conversation",
    await until(
      chrome,
      `${SHOWN}?.view.querySelectorAll(".agents-conversation-frame").length === 2 && ` +
        `${SHOWN}?.view.querySelector(".agents-conversation-frame:last-child h3")?.textContent === ${JSON.stringify(expected.antigravityChildTitle)}`,
    ),
  );
  const backRestored = await chrome.evaluate(`(() => {
    const backBtn = [...${SHOWN}.view.querySelectorAll(".agents-conversation-frame:last-child button")]
      .find((b) => b.textContent === "Back to parent");
    backBtn.click();
    const invoker = ${SHOWN}.view.querySelector('[data-test-subagent-invoker="1"]');
    return {
      frames: ${SHOWN}.view.querySelectorAll(".agents-conversation-frame").length,
      parentVisible: !${SHOWN}.view.querySelector(".agents-conversation-frame").hidden,
      focusRestored: document.activeElement === invoker,
    };
  })()`);
  check(
    "Back to parent disposes child frame, restores parent frame, and restores invoker focus",
    backRestored?.frames === 1 &&
      backRestored?.parentVisible === true &&
      backRestored?.focusRestored === true,
    backRestored,
  );
  step("Antigravity subagent drill-down");

  // -- 3. Gemini CLI single-document JSON chat.
  await open(chrome, `${base}/view/${expected.gemini}`);
  check(
    "Gemini CLI JSON chat opens Conversation directly",
    await until(
      chrome,
      `${SHOWN}?.view.querySelector('[data-agents-mode="conversation"][aria-selected="true"]') !== null && ` +
        `${SHOWN}?.view.textContent?.includes("Summarize the build scripts") === true`,
    ),
  );
  step("Gemini CLI document");

  // -- 4. Compressed Codex rollout backed by indexed SQLite history.
  await open(chrome, `${base}/view/${expected.codexIndexed}`);
  check(
    "Compressed Codex rollout opens Conversation from indexed SQLite history",
    await until(
      chrome,
      `${SHOWN}?.view.querySelector('[data-agents-mode="conversation"][aria-selected="true"]') !== null && ` +
        `${SHOWN}?.view.querySelectorAll(".agents-conversation-event").length >= 2`,
    ),
  );
  step("Codex indexed");

  // -- 5. Long (> 8 prose turns) Claude transcript: top 8 turns mount pre-formatted on
  //       Frame 1 at scrollTop = 0, and deferred lower turns hydrate in 1 background batch
  //       without firing individual single-fragment fallback POSTs.
  await open(chrome, `${base}/view/${expected.longClaude}`);
  check(
    "12-turn transcript hydrates all 12 assistant Markdown replies",
    await until(
      chrome,
      `${SHOWN}?.view.querySelectorAll(".agents-conversation-markdown").length === 12`,
      15000,
    ),
  );
  const longCheck = await chrome.evaluate(`(() => {
    const view = ${SHOWN}.view;
    const items = [...view.querySelectorAll(".agents-conversation-text.agents-conversation-rich-text")];
    const kpressPosts = performance.getEntriesByType("resource")
      .filter((e) => e.name.includes("/api/kpress/render")).length;
    return {
      total: items.length,
      rendered: view.querySelectorAll(".agents-conversation-markdown").length,
      observedMarkdownOnFirstInsert: window.__mbConvFouc.observedMarkdownOnFirstInsert,
      observedUnformattedProseOnFirstInsert: window.__mbConvFouc.observedUnformattedProseOnFirstInsert,
      kpressPosts,
    };
  })()`);
  check(
    "12-turn transcript mounts top 8 turns pre-formatted on Frame 1 and hydrates remaining 4 via 1 deferred batch (2 POSTs total)",
    longCheck.total === 12 &&
      longCheck.rendered === 12 &&
      longCheck.observedMarkdownOnFirstInsert === 8 &&
      longCheck.kpressPosts === 2,
    longCheck,
  );
  step("Long 12-turn transcript");
} finally {
  await chrome.close();
}

if (failures.length > 0) {
  process.stderr.write(`${failures.join("\n")}\n`);
  process.exitCode = 1;
} else {
  process.stdout.write(`agents conversation in Chrome: ${checks} checks passed\n`);
}
