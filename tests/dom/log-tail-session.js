// Exercise the real Tail view against a page-shaped file watch and a bounded reader.
const assert = require("node:assert/strict");
const { FakeDocument } = require("./key-reveal-dom.js");

async function main() {
  const document = new FakeDocument();
  globalThis.document = document;
  const { mount } = await import("../../src/metabrowser/builtin_plugins/log_tail/tail-view.js");
  const container = document.createElement("div");
  document.body.append(container);
  const controller = new AbortController();
  const cursors = [];
  let releaseRead;
  let watcher;
  let unsubscribed = false;
  const frames = [
    { resume: "first", lines: [{ text: "initial" }] },
    { resume: "more", lines: [{ text: "after pause" }] },
    { resume: "reset", lines: [{ text: "new file" }], reset: true },
  ];
  const mb = {
    sourceKind: () => "filesystem",
    icons: {},
    filterControls: {
      toggleHtml: () => '<button aria-label="Follow live">Live</button>',
      setTogglePressed: (button, pressed) => button.setAttribute("aria-pressed", String(pressed)),
    },
    watchFile(path, listener) {
      assert.equal(path, "test.log");
      assert.equal(listener.generation, "generation");
      watcher = listener;
      listener.onState("live");
      return () => {
        unsubscribed = true;
      };
    },
    async fetchPluginData(plugin, route, params) {
      assert.equal(plugin, "log-tail");
      assert.equal(route, "records");
      cursors.push(params.after ?? null);
      const next = frames.shift();
      if (!next) {
        return await new Promise((resolve) => {
          releaseRead = () => resolve({ type: "follow_page", lines: [{ text: "stale" }] });
        });
      }
      return { type: "follow_page", generation: "generation", ...next };
    },
  };
  const mounted = mount(mb, container, { path: "test.log" }, controller.signal);
  document.head.querySelector("link").dispatchEvent({ type: "load" });
  await mounted;
  const toggle = container.querySelector("button");
  const output = container.querySelector("pre");
  const status = container.querySelector("[role=status]");

  assert.equal(output.textContent, "initial");
  toggle.click();
  watcher.onChange({ generation: "next" });
  assert.equal(toggle.getAttribute("aria-pressed"), "false");
  assert.equal(status.textContent, "Paused");
  assert.deepEqual(cursors, [null]);

  toggle.click();
  await new Promise(setImmediate);
  assert.deepEqual(cursors, [null, "first"]);
  assert.equal(output.textContent, "initial\nafter pause");

  watcher.onChange({ generation: "replacement" });
  await new Promise(setImmediate);
  assert.equal(output.textContent, "new file");
  assert.match(status.textContent, /File replaced/);

  watcher.onChange({ generation: "late" });
  controller.abort();
  releaseRead();
  await new Promise(setImmediate);
  assert.equal(output.textContent, "new file");
  assert.equal(unsubscribed, true);
  console.log("Tail paused at its cursor, resumed, reset on replacement, and released its watch.");
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
