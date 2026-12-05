import assert from "node:assert/strict";
import { appendFile } from "node:fs/promises";
import { resolve } from "node:path";
import { launchChrome } from "./chrome-session.mjs";

const [base, root, pathsJson] = process.argv.slice(2);
const { codex, claude, claudeChild } = JSON.parse(pathsJson);
const chrome = await launchChrome(process.env.CHROME_BIN, {
  profiles: process.env.CHROME_PROFILES,
  width: 1280,
  height: 900,
});
const selector = (value) => JSON.stringify(value);
const wait = (css) => chrome.waitFor(`Boolean(document.querySelector(${selector(css)}))`);
const click = (css) => chrome.evaluate(`document.querySelector(${selector(css)}).click()`);
const text = (css) => chrome.evaluate(`document.querySelector(${selector(css)}).textContent`);
const visibleFrame = ".agents-conversation-frame:not([hidden])";

async function revealActivity(css) {
  await chrome.evaluate(`(() => {
    let node = document.querySelector(${selector(css)})?.parentElement;
    while (node) {
      if (node instanceof HTMLDetailsElement) node.open = true;
      node = node.parentElement;
    }
  })()`);
}

async function open(path, checkAutomaticConversation) {
  await chrome.send("Page.navigate", { url: `${base}/view/${path}` });
  // The shell mounts a focus-inert copy while it reads the session's initial events.
  // Only a committed tab in the requested file can receive a reader's key.
  const mode =
    `#preview-pane[data-rendered-path=${selector(path)}] > ` +
    '[data-active-view="true"] .agents-session-mode:not([hidden]) [data-agents-mode=conversation]';
  try {
    await wait(mode);
    await chrome.waitFor(
      `document.querySelector(${selector(mode)})?.getAttribute("aria-selected") === "true"`,
    );
    assert.deepEqual(
      await chrome.evaluate(
        `[...document.querySelector(${selector(mode)}).parentElement.children].map(tab => tab.textContent)`,
      ),
      ["Conversation", "Events"],
    );
    assert.equal(
      await chrome.evaluate(
        `performance.getEntriesByType("resource").some(entry => entry.name.includes("/api/plugin/agents/records?"))`,
      ),
      false,
      "a readable session opens on Conversation before fetching Events",
    );
    await checkAutomaticConversation?.(mode);
    await chrome.evaluate(`document.querySelector(${selector(mode)}).nextElementSibling.click()`);
    const untouched = await chrome.evaluate(`(() => {
      const tab = document.querySelector(${selector(mode)});
      const events = tab.nextElementSibling;
      events.focus();
      const modified = ["altKey", "ctrlKey", "metaKey", "shiftKey"].every(modifier => {
        const key = new KeyboardEvent("keydown", {
          key: "ArrowRight", [modifier]: true, bubbles: true, cancelable: true,
        });
        events.dispatchEvent(key);
        return !key.defaultPrevented && events.getAttribute("aria-selected") === "true";
      });
      return { focused: document.activeElement === events, modified };
    })()`);
    assert.equal(untouched.focused, true, "Events has keyboard focus before switching modes");
    assert.equal(
      untouched.modified,
      true,
      "presentation keys leave modified chords to the browser",
    );
    const right = { key: "ArrowRight", code: "ArrowRight", windowsVirtualKeyCode: 39 };
    await chrome.send("Input.dispatchKeyEvent", { type: "keyDown", ...right });
    await chrome.send("Input.dispatchKeyEvent", { type: "keyUp", ...right });
    await wait(".agents-conversation-events > li");
    assert.equal(
      await chrome.evaluate(`document.activeElement.matches(${selector(mode)}) &&
        document.activeElement.getAttribute("aria-selected") === "true"`),
      true,
      "keyboard tab switch selects and focuses Conversation",
    );
    for (const [key, code, expected] of [
      ["End", 35, "Events"],
      ["Home", 36, "Conversation"],
    ]) {
      const input = { key, code: key, windowsVirtualKeyCode: code };
      await chrome.send("Input.dispatchKeyEvent", { type: "keyDown", ...input });
      await chrome.send("Input.dispatchKeyEvent", { type: "keyUp", ...input });
      assert.equal(await chrome.evaluate("document.activeElement.textContent"), expected);
    }
  } catch (error) {
    const state = await chrome.evaluate(`({
      focused: document.activeElement?.outerHTML.slice(0, 160),
      active: document.querySelector('[data-active-view="true"]')?.dataset.tabContent,
      conversation: document.querySelector(".agents-session-conversation")?.textContent,
      selected: document.querySelector(${selector(mode)})?.getAttribute("aria-selected"),
      notices: [...document.querySelectorAll(".notice")].map(x=>x.textContent),
      resources: performance.getEntriesByType("resource").filter(x=>x.name.includes("/api/plugin/agents/"))
        .map(x=>[new URL(x.name).pathname,x.responseStatus]),
    })`);
    throw new Error(`Opening ${path}: ${JSON.stringify(state)}`, { cause: error });
  }
}

async function checkUnavailableChild(mode) {
  const details = ".agents-conversation-child > details";
  await wait(`${details}:not([open])`);
  assert.equal(
    await chrome.evaluate(`document.querySelector('.agents-conversation-activity > details').open`),
    false,
    "initial work is collapsed around the messages",
  );
  await revealActivity(details);
  assert.equal(
    await chrome.evaluate(`document.querySelectorAll(".agents-conversation-branch").length`),
    1,
    "a collapsed child has no transcript before its first expansion",
  );
  await click(`${details} > summary`);
  await wait(".agents-conversation-nested .agents-conversation-events > li");
  await chrome.evaluate(`(() => {
    const fetchPage = window.fetch;
    window.fetch = async (input, options) => {
      const url = new URL(input, location.href);
      const response = await fetchPage(input, options);
      if (url.pathname !== "/api/plugin/agents/conversation" || !url.searchParams.has("id")) {
        return response;
      }
      const page = await response.json();
      page.source = { ...page.source, kind: "unavailable", notices: [] };
      page.rows = [];
      return Response.json(page);
    };
    window.restoreConversationFetch = () => { window.fetch = fetchPage; };
  })()`);
  try {
    await click(".agents-conversation-nested > button");
    await chrome.waitFor(
      `document.querySelector(${selector(visibleFrame)})?.textContent.includes("Source unavailable")`,
    );
    assert.equal(
      await chrome.evaluate(
        `document.querySelector(${selector(mode)}).getAttribute("aria-selected")`,
      ),
      "true",
      "an unavailable child keeps the automatic Conversation selected",
    );
    await click(`${visibleFrame} > button`);
    await click(`${details} > summary`);
  } finally {
    await chrome.evaluate("window.restoreConversationFetch()");
  }
}

try {
  await open(codex, checkUnavailableChild);
  for (const width of [1280, 640]) {
    await chrome.send("Emulation.setDeviceMetricsOverride", {
      width,
      height: 900,
      deviceScaleFactor: 1,
      mobile: false,
    });
    const layout = await chrome.evaluate(`(() => {
      const current = document.querySelector('#preview-pane > [data-active-view=true]');
      const header = current.querySelector('.agents-session-header').getBoundingClientRect();
      const transcript = current.querySelector('.agents-conversation').getBoundingClientRect();
      const prompt = current.querySelector('.agents-conversation-prompt').getBoundingClientRect();
      const style = getComputedStyle(current);
      const gutter = parseFloat(style.paddingInlineStart);
      const sansMeasure = ['--document-body-font-size', '--doc-max-chars', '--sans-char-advance']
        .map(name => parseFloat(style.getPropertyValue(name))).reduce((a,b) => a*b, 1);
      const view = current.getBoundingClientRect();
      const available = view.width - gutter - parseFloat(style.paddingInlineEnd);
      return { edge: view.left + gutter, header: header.left, transcript: transcript.left,
        width: transcript.width, cap: Math.min(available, sansMeasure),
        transcriptRight: transcript.right, promptRight: prompt.right };
    })()`);
    const near = (a, b) => Math.abs(a - b) < 1;
    assert.ok(
      near(layout.header, layout.edge),
      `single session gutter at ${width}: ${JSON.stringify(layout)}`,
    );
    assert.ok(
      near(layout.transcript, layout.edge),
      `start-aligned transcript at ${width}: ${JSON.stringify(layout)}`,
    );
    assert.ok(
      near(layout.width, layout.cap),
      `sans reading measure at ${width}: ${JSON.stringify(layout)}`,
    );
    assert.ok(
      near(layout.promptRight, layout.transcriptRight),
      `prompt at the transcript end at ${width}`,
    );
  }
  await chrome.send("Emulation.clearDeviceMetricsOverride");
  assert.match(await text(".agents-conversation-prompt .visually-hidden"), /User/);
  assert.match(
    await text(".agents-conversation-message:not(.agents-conversation-prompt) .visually-hidden"),
    /Assistant/,
  );
  const inline = ".agents-conversation-child > details";
  await wait(`${inline}:not([open])`);
  await click(`${inline} > summary`);
  await wait(".agents-conversation-nested .agents-conversation-events > li");
  const grandchild = `.agents-conversation-nested ${inline}`;
  await wait(`${grandchild}:not([open])`);
  await revealActivity(grandchild);
  await click(`${grandchild} > summary`);
  const grandchildRows =
    ".agents-conversation-nested .agents-conversation-nested .agents-conversation-events";
  await wait(`${grandchildRows} > li`);
  assert.match(await text(grandchildRows), /nested Codex reply/);
  await chrome.evaluate(
    `document.querySelector(${selector(`${grandchildRows} .agents-conversation-text`)}).scrollIntoView({ block: "center" })`,
  );
  const indexedMarkdown = `${grandchildRows} .agents-conversation-markdown strong`;
  await wait(indexedMarkdown);
  assert.equal(await text(indexedMarkdown), "nested Codex reply");
  await click(`${grandchildRows} button.agents-conversation-json`);
  await wait(".agents-conversation-source-dialog[open] .structured-tree");
  assert.match(await text(".agents-conversation-source-location"), /thread_history_1\.sqlite/);
  const sourceDisclosure = ".agents-conversation-source-dialog .modal-body > details";
  assert.equal(
    await chrome.evaluate(`document.querySelector(${selector(sourceDisclosure)}).open`),
    false,
    "source syntax highlighting is deferred until the reader expands it",
  );
  await click(`${sourceDisclosure} > summary`);
  await wait(".agents-conversation-source-dialog pre code");
  assert.deepEqual(
    JSON.parse(await text(".agents-conversation-source-dialog pre code")),
    { type: "agentMessage", text: "**nested Codex reply**" },
    "Source and the YAML-styled Tree inspect the same retained original record",
  );
  await click(
    ".agents-conversation-source-dialog .modal-close, .agents-conversation-source-dialog .modal-header button",
  );
  const openChild = ".agents-conversation-nested > button";
  await click(openChild);
  await wait(`${visibleFrame} > h3`);
  await click(`${visibleFrame} > button`);
  assert.equal(
    await chrome.evaluate(`document.activeElement.matches(${selector(openChild)})`),
    true,
    "return restores focus to the invoking Open conversation button",
  );
  await wait(`${grandchild}[open]`);

  await open(claude);
  await wait(`${inline}:not([open])`);
  await revealActivity(inline);
  await click(`${inline} > summary`);
  const nestedBranch = ".agents-conversation-nested .agents-conversation-branch";
  await wait(`${nestedBranch} .agents-conversation-events > li`);
  const live = `${nestedBranch} .agents-conversation-toolbar button`;
  await click(live);
  const newText = "Synthetic child reply appended while paused";
  const current = new Date().toISOString();
  await appendFile(
    resolve(root, claudeChild),
    `${JSON.stringify({
      type: "assistant",
      timestamp: current,
      isSidechain: true,
      message: { role: "assistant", content: [{ type: "text", text: `**${newText}**` }] },
    })}\n`,
  );
  assert.equal(
    await chrome.evaluate(`document.querySelector(${selector(live)}).getAttribute("aria-pressed")`),
    "false",
  );
  assert.doesNotMatch(await text(nestedBranch), new RegExp(newText));
  await click(live);
  await chrome.waitFor(
    `document.querySelector(${selector(nestedBranch)})?.textContent.includes(${selector(newText)})`,
  );
  assert.equal(
    (await text(nestedBranch)).split(newText).length,
    2,
    "the new child message appears once after resume",
  );
  const latestMessage = `${nestedBranch} .agents-conversation-events > li:last-child`;
  await chrome.evaluate(
    `document.querySelector(${selector(latestMessage)}).scrollIntoView({block: 'center'})`,
  );
  const emphasis = `${latestMessage} .agents-conversation-markdown strong`;
  await wait(emphasis);
  assert.equal(
    await text(emphasis),
    newText,
    "visible assistant Markdown uses the shared inert fragment renderer",
  );
  await chrome.evaluate(
    `window.conversationFragmentProbe = document.querySelector(${selector(emphasis)})`,
  );
  await click('#preview-pane > [data-active-view="true"] [data-agents-mode="events"]');
  assert.equal(
    await chrome.evaluate("window.conversationFragmentProbe.isConnected"),
    true,
    "a hidden conversation retains its finalized inert fragment",
  );
  await click('#preview-pane > [data-active-view="true"] [data-agents-mode="conversation"]');
  assert.equal(
    await chrome.evaluate(
      `window.conversationFragmentProbe === document.querySelector(${selector(emphasis)})`,
    ),
    true,
    "returning to Conversation preserves the rendered message node",
  );
  console.log("Nested Codex and Claude conversations, JSON Tree, focus and live resume passed");
} finally {
  await chrome.close();
}
