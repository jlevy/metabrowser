// The one GitHub notice of Overview, Pulse, Activity, and Contributors
// (builtin_plugins/folder/github-notice.js), run on a stand-in for the few DOM calls it
// makes: its button comes back after every answer, a reset clears before it fetches, and a
// second click while one runs asks nothing.
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

class Element {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.attributes = new Map();
    this.hidden = false;
    this.disabled = false;
    this.textContent = "";
    this.ownerDocument = { createElement: (name) => new Element(name) };
  }
  setAttribute(name, value) {
    this.attributes.set(name, value);
  }
  append(...nodes) {
    this.children.push(...nodes);
  }
  replaceChildren(...nodes) {
    this.children = nodes;
  }
  addEventListener(_name, listener) {
    this.click = listener;
  }
}

const RESET = {
  show: true,
  severity: "error",
  message: "Saved GitHub data was written by a newer version of Metabrowser.",
};

async function main() {
  const { createGitHubNoticePainter, noticeOffer } = await import(
    pathToFileURL(
      path.resolve(__dirname, "../../src/metabrowser/builtin_plugins/folder/github-notice.js"),
    ).href
  );
  const calls = [];
  let answer = async () => ({ ok: true });
  globalThis.fetch = (url, options) => {
    calls.push(`${options.method} ${url}`);
    return answer();
  };
  const refresh = async () => {
    calls.push("refresh");
  };
  const painted = (notice, onRefresh = refresh) => {
    const slot = new Element("div");
    const paint = createGitHubNoticePainter(slot, "test-notice");
    paint(notice, onRefresh);
    const [message, button] = slot.children[0]?.children ?? [];
    return { slot, paint, message, button };
  };

  // A reset clears, then fetches. The same failure standing afterward paints nothing, so the
  // button must come back by itself.
  const notice = { ...RESET, ...noticeOffer("reset_data") };
  const reset = painted(notice);
  const running = reset.button.click();
  assert.equal(reset.button.disabled, true, "held while the reset runs");
  await reset.button.click();
  await running;
  reset.paint(notice, refresh);
  assert.deepEqual(calls, ["POST /api/plugin/github/cache-clear", "refresh"]);
  assert.equal(reset.button.disabled, false, "the button comes back under an unchanged notice");

  // A refused or unreachable reset says so in fixed words, fetches nothing, and can be retried.
  for (const failure of [
    async () => ({ ok: false }),
    async () => {
      throw new TypeError("Failed to fetch");
    },
  ]) {
    calls.length = 0;
    answer = failure;
    const failed = painted(notice);
    await failed.button.click();
    assert.deepEqual(calls, ["POST /api/plugin/github/cache-clear"]);
    assert.equal(failed.message.textContent, "Could not reset saved GitHub data.");
    assert.equal(failed.button.disabled, false);
  }

  // Retry never clears, and a refresh that fails still hands the button back.
  calls.length = 0;
  const retry = painted({ ...RESET, ...noticeOffer("retry") }, async () => {
    calls.push("refresh");
    throw new Error("offline");
  });
  await retry.button.click();
  assert.deepEqual(calls, ["refresh"]);
  assert.equal(retry.button.disabled, false);

  // A view that gains its handle later gains the button, under the same notice.
  const late = painted(notice, null);
  assert.equal(late.button, undefined);
  late.paint(notice, refresh);
  assert.equal(late.slot.children[0].children.length, 2);
  late.paint({ show: false, severity: null, message: null, ...noticeOffer(null) }, refresh);
  assert.equal(late.slot.hidden, true);
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
