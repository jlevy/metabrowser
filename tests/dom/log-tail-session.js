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
  const cursors = [];
  let setActive;
  let releaseRead;
  let retryRead;
  let watcher;
  let releases = 0;
  const frames = [
    new Error("Synthetic disconnection"),
    { resume: "first", lines: [{ text: "initial" }] },
    { resume: "more", lines: [{ text: "after pause" }] },
    { resume: "visible", lines: [{ text: "after hidden" }], omitted: true },
    { resume: "selected", lines: [{ text: "after selection" }] },
    { resume: "scrolled", lines: [{ text: "after scrollback" }] },
    { resume: "reset", lines: [{ text: "new file" }], reset: true },
  ];
  const mb = {
    sourceKind: () => "filesystem",
    icons: {},
    filterControls: {
      toggleHtml: () => '<button aria-label="Follow live">Live</button>',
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
      assert.equal(listener.generation, "generation");
      watcher = listener;
      listener.onState("live");
      return () => {
        releases += 1;
      };
    },
    async fetchPluginData(plugin, route, params) {
      assert.equal(plugin, "log-tail");
      assert.equal(route, "records");
      cursors.push(params.after ?? null);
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
  const toggle = container.querySelector("button");
  const output = container.querySelector("pre");
  const status = container.querySelector("[role=status]");
  const scroller = output.parentElement;

  assert.equal(status.textContent, "Could not read the file.");
  retryRead();
  await new Promise(setImmediate);
  assert.equal(output.textContent, "initial");
  toggle.click();
  watcher.onChange({ generation: "next" });
  assert.equal(toggle.getAttribute("aria-pressed"), "false");
  assert.equal(status.textContent, "Paused");
  assert.deepEqual(cursors, [null, null]);

  toggle.click();
  await new Promise(setImmediate);
  assert.deepEqual(cursors, [null, null, "first"]);
  assert.equal(output.textContent, "initial\nafter pause");

  setActive(false);
  assert.equal(releases, 1);
  watcher.onChange({ generation: "offscreen" });
  assert.equal(cursors.length, 3);
  setActive(true);
  await new Promise(setImmediate);
  assert.equal(cursors.at(-1), "more");
  assert.match(output.textContent, /oversize record omitted …\nafter hidden$/);

  selection = { isCollapsed: false, anchorNode: output, focusNode: output };
  watcher.onChange({ generation: "while-selected" });
  assert.equal(cursors.length, 4);
  assert.match(output.textContent, /after hidden$/);
  selection = null;
  document.dispatchEvent({ type: "selectionchange" });
  await new Promise(setImmediate);
  assert.match(output.textContent, /after selection$/);

  scroller.scrollHeight = 200;
  scroller.clientHeight = 100;
  scroller.scrollTop = 10;
  watcher.onChange({ generation: "while-scrolled" });
  assert.equal(cursors.length, 5);
  scroller.scrollTop = 100;
  scroller.dispatchEvent({ type: "scroll" });
  await new Promise(setImmediate);
  assert.match(output.textContent, /after scrollback$/);

  watcher.onChange({ generation: "replacement" });
  await new Promise(setImmediate);
  assert.equal(output.textContent, "new file");
  assert.match(status.textContent, /File replaced/);

  watcher.onChange({ generation: "late" });
  controller.abort();
  releaseRead();
  await new Promise(setImmediate);
  assert.equal(output.textContent, "new file");
  assert.equal(releases, 2);
  assert.equal(setActive, undefined);
  console.log("Tail retried, held its cursor while reading, resumed, and released its watch.");
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
