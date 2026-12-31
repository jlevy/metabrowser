// Exercise the real Tail view against a page-shaped file watch and a bounded reader.
const assert = require("node:assert/strict");
const { FakeDocument } = require("./key-reveal-dom.js");

async function main() {
  const document = new FakeDocument();
  globalThis.document = document;
  let selection = null;
  document.getSelection = () => selection;
  const { mount } = await import("../../src/metabrowser/builtin_plugins/log_tail/tail-view.js");
  const container = document.createElement("div");
  document.body.append(container);
  const controller = new AbortController();
  const requests = [];
  let setActive;
  let releaseRead;
  let retryRead;
  let watcher;
  let releases = 0;
  const frames = [
    new Error("Synthetic disconnection"),
    {
      resume: "first",
      earlier: true,
      earlier_cursor: "prev-1",
      lines: [{ text: "initial" }],
    },
    { resume: "more", lines: [{ text: "after pause" }] },
    { resume: "visible", lines: [{ text: "after hidden" }], omitted: true },
    { resume: "selected", lines: [{ text: "after selection" }] },
    { resume: "scrolled", lines: [{ text: "after scrollback" }] },
    { resume: "reset", lines: [{ text: "new file" }], reset: true, earlier_cursor: "prev-reset" },
    { resume: "after-before-reset", lines: [{ text: "after before reset" }] },
  ];
  const earlierFrames = [
    new Error("Transient earlier read failure"),
    {
      resume: "first",
      earlier: false,
      earlier_cursor: null,
      lines: [{ text: "older-1" }, { text: "older-2" }],
    },
    {
      resume: "reset-via-before",
      generation: "generation-2",
      earlier: false,
      earlier_cursor: null,
      reset: true,
      lines: [{ text: "replaced-on-before" }],
    },
  ];
  const mb = {
    sourceKind: () => "filesystem",
    icons: {},
    filterControls: {
      liveToggle(doc, pressed) {
        const btn = doc.createElement("button");
        btn.setAttribute("aria-label", "Follow live");
        btn.setAttribute("aria-pressed", String(pressed));
        btn.textContent = "Live";
        return btn;
      },
      setTogglePressed: (button, pressed) => button.setAttribute("aria-pressed", String(pressed)),
    },
    viewState: {
      subscribeActive(_container, callback) {
        setActive = callback;
        callback(true);
        return () => {
          setActive = undefined;
        };
      },
    },
    watchFile(path, listener) {
      assert.equal(path, "test.log");
      assert.ok(listener.generation === "generation" || listener.generation === "generation-2");
      watcher = listener;
      listener.onState("live");
      return () => {
        releases += 1;
      };
    },
    async fetchPluginData(plugin, route, params) {
      assert.equal(plugin, "log-tail");
      assert.equal(route, "records");
      if (params.before) {
        requests.push({ before: params.before });
        const prev = earlierFrames.shift();
        if (prev instanceof Error) {
          throw prev;
        }
        return { type: "follow_page", generation: "generation", reset: false, ...prev };
      }
      requests.push({ after: params.after ?? null });
      const next = frames.shift();
      if (next instanceof Error) {
        throw next;
      }
      if (!next) {
        return await new Promise((resolve) => {
          releaseRead = () => resolve({ type: "follow_page", lines: [{ text: "stale" }] });
        });
      }
      return { type: "follow_page", generation: "generation", ...next };
    },
  };
  const nativeSetTimeout = globalThis.setTimeout;
  globalThis.setTimeout = (callback) => {
    retryRead = callback;
    return nativeSetTimeout(() => {}, 0);
  };
  try {
    const mounted = mount(mb, container, { path: "test.log" }, controller.signal);
    document.head.querySelector("link").dispatchEvent({ type: "load" });
    await mounted;
    await new Promise(setImmediate);
  } finally {
    globalThis.setTimeout = nativeSetTimeout;
  }
  const toggle = container.querySelector("button[aria-label='Follow live']");
  const earlierBtn = container.querySelector("button.log-tail-earlier");
  const output = container.querySelector("pre");
  const status = container.querySelector("[role=status]");
  const scroller = output.parentElement;

  assert.equal(status.textContent, "Could not read the file.");
  retryRead();
  await new Promise(setImmediate);
  assert.equal(output.textContent, "initial");
  assert.equal(earlierBtn.hidden, false);

  // Failed load earlier surfaces error even while paused; retry succeeds and prepends older lines.
  earlierBtn.click();
  await new Promise(setImmediate);
  assert.match(status.textContent, /^Paused · Could not read earlier lines\./);
  assert.equal(earlierBtn.hidden, false);

  earlierBtn.click();
  await new Promise(setImmediate);
  assert.equal(output.textContent, "older-1\nolder-2\ninitial");
  assert.equal(earlierBtn.hidden, true);
  assert.equal(toggle.getAttribute("aria-pressed"), "false");
  assert.match(status.textContent, /^Paused/);
  assert.doesNotMatch(status.textContent, /Could not read earlier lines/);
  watcher.onChange({ generation: "next" });
  assert.deepEqual(requests, [
    { after: null },
    { after: null },
    { before: "prev-1" },
    { before: "prev-1" },
  ]);

  // Resume live follow from the last forward cursor.
  toggle.click();
  await new Promise(setImmediate);
  assert.deepEqual(requests.at(-1), { after: "first" });
  assert.equal(output.textContent, "older-1\nolder-2\ninitial\nafter pause");

  setActive(false);
  assert.equal(releases, 1);
  watcher.onChange({ generation: "offscreen" });
  assert.equal(requests.length, 5);
  setActive(true);
  await new Promise(setImmediate);
  assert.deepEqual(requests.at(-1), { after: "more" });
  assert.match(output.textContent, /oversize record omitted …\nafter hidden$/);

  // Selection starting outside scroller but ending (focusNode) inside scroller still pauses follow.
  selection = { isCollapsed: false, anchorNode: document.body, focusNode: output };
  watcher.onChange({ generation: "while-selected" });
  assert.equal(requests.length, 6);
  assert.match(output.textContent, /after hidden$/);
  selection = null;
  document.dispatchEvent({ type: "selectionchange" });
  await new Promise(setImmediate);
  assert.match(output.textContent, /after selection$/);

  scroller.scrollHeight = 200;
  scroller.clientHeight = 100;
  scroller.scrollTop = 10;
  watcher.onChange({ generation: "while-scrolled" });
  assert.equal(requests.length, 7);
  scroller.scrollTop = 100;
  scroller.dispatchEvent({ type: "scroll" });
  await new Promise(setImmediate);
  assert.match(output.textContent, /after scrollback$/);

  watcher.onChange({ generation: "replacement" });
  await new Promise(setImmediate);
  assert.equal(output.textContent, "new file");
  assert.match(status.textContent, /File replaced/);

  // Replacement detected during loadEarlier updates cursor/generation and re-watches.
  earlierBtn.click();
  await new Promise(setImmediate);
  assert.equal(output.textContent, "replaced-on-before");
  assert.equal(releases, 2);
  toggle.click();
  await new Promise(setImmediate);
  assert.deepEqual(requests.at(-1), { after: "reset-via-before" });
  assert.equal(output.textContent, "replaced-on-before\nafter before reset");

  watcher.onChange({ generation: "late" });
  controller.abort();
  releaseRead();
  await new Promise(setImmediate);
  assert.equal(output.textContent, "replaced-on-before\nafter before reset");
  assert.equal(releases, 3);
  assert.equal(setActive, undefined);
  console.log(
    "Tail retried, loaded earlier lines, held its cursor while reading, resumed, and released its watch.",
  );
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
