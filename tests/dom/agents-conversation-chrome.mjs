import assert from "node:assert/strict";
import { appendFile, writeFile } from "node:fs/promises";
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

async function checkTreeDirections(tree) {
  const root = `${tree} .srow-container[data-path="$"]`;
  const glyph = `${root} .srow-chevron > svg`;
  const direction = () =>
    chrome.evaluate(`(async () => {
    const icon = document.querySelector(${selector(glyph)});
    const wrapper = icon.parentElement;
    await new Promise(requestAnimationFrame);
    await Promise.all([...icon.getAnimations(), ...wrapper.getAnimations()].map(a => a.finished));
    const matrix = node => new DOMMatrixReadOnly(getComputedStyle(node).transform === "none"
      ? undefined : getComputedStyle(node).transform);
    const angle = matrix(wrapper).multiply(matrix(icon));
    return [Math.round(angle.a), Math.round(angle.b)];
  })()`);
  await wait(`${root}[aria-expanded="true"]`);
  assert.deepEqual(await direction(), [0, 1], "expanded chevron points down");
  await click(root);
  await wait(`${root}[aria-expanded="false"]`);
  assert.deepEqual(await direction(), [1, 0], "collapsed chevron points right");
  await click(root);
}

async function revealActivity(css) {
  await chrome.evaluate(`(() => {
    let node = document.querySelector(${selector(css)})?.parentElement;
    while (node) {
      if (node instanceof HTMLDetailsElement) node.open = true;
      node = node.parentElement;
    }
  })()`);
}

async function checkActivitySuspendsChild(inline, nestedBranch) {
  const childId = claudeChild
    .split("/")
    .at(-1)
    .replace(/\.jsonl$/, "");
  await chrome.evaluate(`(() => {
    const mb = window.metabrowser;
    const probe = window.activityChildProbe = {
      watchFile: mb.watchFile, fetchPage: window.fetch, active: 0, requests: [],
    };
    mb.watchFile = (path, options) => {
      if (path !== ${selector(claudeChild)}) return probe.watchFile(path, options);
      probe.active += 1;
      probe.change = options.onChange;
      options.onState?.("live");
      return () => { probe.active -= 1; };
    };
    window.fetch = async (input, options) => {
      const url = new URL(input instanceof Request ? input.url : input, location.href);
      if (url.pathname !== "/api/plugin/agents/conversation" ||
          (url.searchParams.get("id") !== ${selector(childId)} &&
           url.searchParams.get("path") !== ${selector(claudeChild)})) {
        return probe.fetchPage(input, options);
      }
      const request = { after: url.searchParams.get("after"), done: false };
      probe.requests.push(request);
      try {
        const response = await probe.fetchPage(input, options);
        request.cursor = (await response.clone().json()).after;
        return response;
      } finally {
        request.done = true;
      }
    };
  })()`);
  try {
    await click(`${inline} > summary`);
    await wait(`${nestedBranch} .agents-conversation-events > li`);
    await chrome.waitFor(`window.activityChildProbe.active === 1 &&
      window.activityChildProbe.requests.every(request => request.done)`);
    const held = await chrome.evaluate(`(() => {
      const probe = window.activityChildProbe;
      probe.branch = document.querySelector(${selector(nestedBranch)});
      probe.fold = document.querySelector(${selector(inline)});
      probe.activity = probe.fold.closest(".agents-conversation-activity").querySelector(":scope > details");
      return { cursor: probe.requests.at(-1).cursor, reads: probe.requests.length };
    })()`);
    const toggleActivity = (open) =>
      chrome.evaluate(`new Promise(resolve => {
        const activity = window.activityChildProbe.activity;
        activity.addEventListener("toggle", resolve, { once: true });
        activity.open = ${open};
      })`);
    await toggleActivity(false);
    assert.equal(
      await chrome.evaluate("window.activityChildProbe.active"),
      0,
      "collapsing Activity releases its expanded child's live watch",
    );
    const hiddenText = "Synthetic child reply appended while Activity is collapsed";
    await appendFile(
      resolve(root, claudeChild),
      `${JSON.stringify({
        type: "assistant",
        timestamp: new Date().toISOString(),
        isSidechain: true,
        message: { role: "assistant", content: [{ type: "text", text: hiddenText }] },
      })}\n`,
    );
    // Deliver a notification already queued at unwatch, then cross the read scheduler
    // and one paint frame. A suspended branch must remain silent at both boundaries.
    await chrome.evaluate(`(async () => {
      window.activityChildProbe.change({ path: ${selector(claudeChild)} });
      await new Promise(resolve => setTimeout(resolve, 0));
      await new Promise(requestAnimationFrame);
    })()`);
    assert.equal(await chrome.evaluate("window.activityChildProbe.requests.length"), held.reads);
    assert.doesNotMatch(await text(nestedBranch), new RegExp(hiddenText));
    assert.equal(await chrome.evaluate("window.activityChildProbe.fold.open"), true);
    await toggleActivity(true);
    await chrome.waitFor(
      `window.activityChildProbe.requests.length > ${held.reads} &&
       window.activityChildProbe.requests.every(request => request.done)`,
    );
    await chrome.evaluate(
      `document.querySelector(${selector(nestedBranch)})?.querySelector(".agents-conversation-events > li:last-child")?.scrollIntoView({block: "center"})`,
    );
    await chrome.waitFor(
      `document.querySelector(${selector(nestedBranch)})?.textContent.includes(${selector(hiddenText)})`,
    );
    assert.deepEqual(
      await chrome.evaluate(
        `window.activityChildProbe.requests.slice(${held.reads}).map(request => request.after)`,
      ),
      [held.cursor],
      "reopening Activity resumes once from the retained child's cursor",
    );
    assert.equal(
      await chrome.evaluate(
        `window.activityChildProbe.branch === document.querySelector(${selector(nestedBranch)})`,
      ),
      true,
      "Activity keeps the existing expanded child branch",
    );
    assert.equal((await text(nestedBranch)).split(hiddenText).length, 2);
  } finally {
    await chrome.evaluate(`(() => {
      const probe = window.activityChildProbe;
      window.metabrowser.watchFile = probe.watchFile;
      window.fetch = probe.fetchPage;
    })()`);
  }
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
  const find = ".agents-conversation-find";
  await click(`${find} > summary`);
  await chrome.waitFor(`document.activeElement === document.querySelector("${find} input")`);
  await chrome.evaluate(`(() => {
    const input = document.querySelector("${find} input");
    input.value = "spawn_agent";
    input.dispatchEvent(new Event("input", { bubbles: true }));
  })()`);
  assert.equal(
    await chrome.evaluate(`(() => {
      const input = document.querySelector("${find} input");
      return ["altKey", "ctrlKey", "metaKey", "isComposing"].every(modifier => {
        const event = new KeyboardEvent("keydown", {
          key: "Enter", bubbles: true, cancelable: true, [modifier]: true,
        });
        return input.dispatchEvent(event) && !document.querySelector("[data-conversation-match]");
      });
    })()`),
    true,
    "Find leaves browser chords and composition alone",
  );
  await chrome.evaluate(`document.querySelector("${find} input").dispatchEvent(
    new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }),
  )`);
  await wait("[data-conversation-match]");
  assert.match(await text("[data-conversation-match]"), /spawn_agent/);
  assert.equal(
    await chrome.evaluate(
      'document.querySelector("[data-conversation-match]").closest(".agents-conversation-activity > details").open',
    ),
    true,
  );
  await click(`${find} > summary`);
  await chrome.waitFor('!document.querySelector("[data-conversation-match]")');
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

  const pairedActivity = [
    {
      type: "assistant",
      message: {
        role: "assistant",
        content: [
          {
            type: "tool_use",
            id: "toolu_pair_chrome",
            name: "Bash",
            input: { command: "echo fixture" },
          },
        ],
      },
    },
    {
      type: "user",
      message: {
        role: "user",
        content: [
          {
            type: "tool_result",
            tool_use_id: "toolu_pair_chrome",
            content: JSON.stringify({ result: "Fixture pairing output" }),
          },
        ],
      },
    },
    {
      type: "user",
      message: {
        role: "user",
        content: [
          {
            type: "image",
            filename: "fixture-image.png",
            source: { type: "url", url: "https://example.invalid/private-fixture.png" },
          },
        ],
      },
    },
  ];
  await appendFile(
    resolve(root, claude),
    pairedActivity
      .map((record) => `${JSON.stringify({ ...record, timestamp: new Date().toISOString() })}\n`)
      .join(""),
  );
  await open(claude);
  const attachments = '.agents-conversation-attachments[aria-label="Attachments"]';
  await wait(attachments);
  assert.match(await text(attachments), /fixture-image\.png/);
  assert.equal(
    await chrome.evaluate(
      `document.querySelector(${selector(attachments)}).querySelector("img, a") === null`,
    ),
    true,
    "attachment labels render without opening recorded sources",
  );
  const paired = `Array.from(document.querySelectorAll(".agents-conversation-tool-peer:not([hidden])"))
    .find(button => button.parentElement.textContent.includes("echo fixture"))`;
  await chrome.waitFor(`Boolean(${paired})`);
  assert.equal(
    await chrome.evaluate(`Array.from((${paired}).parentElement.querySelectorAll("details"))
      .some(details => !details.open && details.querySelector("summary").textContent === "Arguments")`),
    true,
    "structured commands keep their full arguments one disclosure away",
  );
  await chrome.evaluate(`(() => {
    const button = ${paired};
    for (let node = button.parentElement; node; node = node.parentElement) {
      if (node instanceof HTMLDetailsElement) node.open = true;
    }
    button.click();
  })()`);
  assert.equal(await chrome.evaluate("document.activeElement.textContent"), "Tool output");
  await wait('.agents-conversation-structured[aria-label="Output"] .structured-tree');
  assert.match(
    await chrome.evaluate("document.activeElement.parentElement.textContent"),
    /Fixture pairing output/,
  );
  await wait(`${inline}:not([open])`);
  await revealActivity(inline);
  const nestedBranch = ".agents-conversation-nested .agents-conversation-branch";
  await checkActivitySuspendsChild(inline, nestedBranch);
  const live = `${nestedBranch} .agents-conversation-toolbar button`;
  await click(live);
  const newText = "Synthetic child reply appended while paused";
  const tallerMarkdown = [`**${newText}**`, ...Array(10).fill("Another paragraph.")].join("\n\n");
  const current = new Date().toISOString();
  await appendFile(
    resolve(root, claudeChild),
    `${JSON.stringify({
      type: "assistant",
      timestamp: current,
      isSidechain: true,
      message: { role: "assistant", content: [{ type: "text", text: tallerMarkdown }] },
    })}\n`,
  );
  assert.equal(
    await chrome.evaluate(`document.querySelector(${selector(live)}).getAttribute("aria-pressed")`),
    "false",
  );
  assert.doesNotMatch(await text(nestedBranch), new RegExp(newText));
  const latestMessage = `${nestedBranch} .agents-conversation-events > li:last-child`;
  const transcriptList = `${nestedBranch} .agents-conversation-events`;
  const beforeAppend = await chrome.evaluate(
    `document.querySelector(${selector(transcriptList)}).childElementCount`,
  );
  await chrome.evaluate(`(() => {
    const fetchPage = window.fetch;
    const list = document.querySelector(${selector(transcriptList)});
    // Make the appended row offscreen even on a viewport that fits this small transcript.
    list.style.paddingBlockStart = "150vh";
    document.querySelector(${selector(live)}).scrollIntoView({block: "center"});
    const probe = { count: 0, restore: () => { window.fetch = fetchPage; } };
    window.fragmentProbe = probe;
    window.fetch = async (url, options) => {
      if (new URL(url, location.href).pathname === "/api/kpress/render" &&
          options?.body?.includes(${selector(newText)})) {
        probe.count++;
        await new Promise(resolve => { probe.release = resolve; });
      }
      return fetchPage(url, options);
    };
  })()`);
  try {
    await click(live);
    await chrome.waitFor(
      `document.querySelector(${selector(transcriptList)})?.childElementCount > ${beforeAppend}`,
    );
    await chrome.evaluate(
      "new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))",
    );
    assert.equal(
      await chrome.evaluate("window.fragmentProbe.count"),
      0,
      "offscreen text defers rendering",
    );
    const jump = `${nestedBranch} .agents-conversation-toolbar button:not([hidden])`;
    await chrome.evaluate(`(() => {
      const jump = [...document.querySelectorAll(${selector(jump)})]
        .find(button => button.textContent.startsWith("Jump to latest"));
      if (!jump) throw new Error("Jump to latest is unavailable");
      jump.click();
    })()`);
    await chrome.waitFor("Boolean(window.fragmentProbe.release)");
    assert.doesNotMatch(await text(latestMessage), new RegExp(newText));
    assert.equal(
      await chrome.evaluate(
        `document.querySelector(${selector(latestMessage)})?.querySelector('[aria-busy="true"]') !== null`,
      ),
      true,
    );
  } finally {
    await chrome.evaluate("window.fragmentProbe.release?.(); window.fragmentProbe.restore()");
  }
  const emphasis = `${latestMessage} .agents-conversation-markdown strong`;
  await wait(emphasis);
  assert.equal(
    await text(emphasis),
    newText,
    "visible assistant Markdown uses the shared inert fragment renderer",
  );
  assert.equal(
    await chrome.evaluate(`(() => {
      const latest = document.querySelector(${selector(latestMessage)});
      const bottom = latest.getBoundingClientRect().bottom;
      let scroller = latest.parentElement;
      while (scroller && !["auto", "scroll"].includes(getComputedStyle(scroller).overflowY)) {
        scroller = scroller.parentElement;
      }
      const viewportBottom = scroller?.getBoundingClientRect().bottom ?? innerHeight;
      return bottom <= viewportBottom + 4;
    })()`),
    true,
    "a formatted reply keeps the reader at the end after Jump to latest",
  );
  assert.equal((await text(nestedBranch)).split(newText).length, 2);
  assert.equal(
    await chrome.evaluate(`(() => {
      const strong = document.querySelector(${selector(emphasis)});
      const prose = strong.closest(".chrome-prose");
      return !!prose && getComputedStyle(strong).fontFamily === getComputedStyle(prose).fontFamily;
    })()`),
    true,
    "Markdown computes the same sans face as the shared chrome prose role",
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
  const verdict = { risk_level: "low", result: { outcome: "allow" } };
  const structuredRecord = {
    type: "assistant",
    timestamp: new Date().toISOString(),
    isSidechain: true,
    message: {
      role: "assistant",
      content: [{ type: "text", text: `~~~json\n${JSON.stringify(verdict)}\n~~~` }],
    },
  };
  const countBeforeVerdict = await chrome.evaluate(
    `document.querySelector(${selector(transcriptList)}).childElementCount`,
  );
  await appendFile(resolve(root, claudeChild), `${JSON.stringify(structuredRecord)}\n`);
  await chrome.waitFor(
    `document.querySelector(${selector(transcriptList)})?.childElementCount > ${countBeforeVerdict}`,
  );
  await chrome.evaluate(
    `document.querySelector(${selector(latestMessage)}).scrollIntoView({block: "center"})`,
  );
  const outputTree = `${latestMessage} .agents-conversation-structured .structured-tree`;
  await wait(outputTree);
  assert.match(await text(outputTree), /risk_level/);
  assert.doesNotMatch(await text(latestMessage), /\{"risk_level":/);
  await checkTreeDirections(outputTree);
  await click(`${latestMessage} button.agents-conversation-json`);
  await wait(".agents-conversation-source-dialog[open] .structured-tree");
  assert.match(
    await text(".agents-conversation-source-dialog[open] .structured-tree"),
    /assistant/,
  );
  // An already-indexed fixture can reuse the opening read without a catalog retry.
  await chrome.send("Page.navigate", { url: `${base}/view/${codex}` });
  await wait(".agents-conversation-events > li");
  const startup = await chrome.evaluate(`(() => {
    const requests = performance.getEntriesByType("resource");
    const header = requests.find(request =>
      new URL(request.name).pathname === "/api/plugin/agents/session");
    const pages = requests.filter(request => {
      const url = new URL(request.name);
      return url.pathname === "/api/plugin/agents/conversation" &&
        !url.searchParams.has("before") && !url.searchParams.has("after");
    });
    return {
      openingBeforeHeader: Boolean(header && pages[0] && pages[0].startTime < header.responseEnd),
      openingRequests: pages.length,
    };
  })()`);
  assert.deepEqual(startup, { openingBeforeHeader: true, openingRequests: 1 });
  for (const [path, source] of [
    ["shape.json", '{"result":{"outcome":"allow"}}'],
    ["shape.yaml", "result:\n  outcome: allow"],
  ]) {
    await writeFile(resolve(root, path), source);
    await chrome.send("Page.navigate", { url: `${base}/view/${path}` });
    const treeTab = '#preview-pane > .tab-bar [data-tab="tree"]';
    await wait(treeTab);
    await click(treeTab);
    await checkTreeDirections('#preview-pane [data-active-view="true"] .structured-tree');
  }
  console.log("Nested Codex and Claude conversations, JSON Tree, focus and live resume passed");
} finally {
  await chrome.close();
}
