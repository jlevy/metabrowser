// The one GitHub notice of Overview, Pulse, Activity, and Contributors
// (builtin_plugins/folder/github-notice.js), run on a stand-in for the few DOM calls it
// makes: a reset presses the page's one reset and fetches nothing of its own, a refused
// reset says the reset's fixed sentence until the next press or another notice, the button
// comes back after every answer and asks nothing while one runs, and its box, sentence, and
// button are kept across paints, so the focus stays on the button and moves to the main
// pane when the button goes.
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { createSdkSandbox } = require("./sdk-sandbox.js");

const { createNoticeDocument, noticeSlot } = require("./notice-dom-fixture.js");

const doc = createNoticeDocument();
const settle = () => new Promise((resolve) => setImmediate(resolve));

async function main() {
  // The notice's words for its offer come from the page's one reset.
  globalThis.window = { metabrowser: createSdkSandbox().metabrowser };
  const { createGitHubNoticePainter, noticeOffer, retryWith } = await import(
    pathToFileURL(
      path.resolve(__dirname, "../../src/metabrowser/builtin_plugins/folder/github-notice.js"),
    ).href
  );
  const RESET = {
    show: true,
    severity: "error",
    message: "Saved GitHub data was written by a newer version of Metabrowser.",
    ...noticeOffer("reset_data"),
  };
  assert.equal(RESET.actionLabel, globalThis.window.metabrowser.savedGitHubData.label);
  const calls = [];
  /** The page's reset, answered when a story says. */
  const savedData = {
    failed: globalThis.window.metabrowser.savedGitHubData.failed,
    answer: null,
    reset() {
      calls.push("reset");
      return new Promise((resolve) => {
        savedData.answer = resolve;
      });
    },
  };
  const refresh = async () => {
    calls.push("refresh");
  };
  const painted = (notice, onRefresh = refresh) => {
    const { pane, slot } = noticeSlot(doc);
    const paint = createGitHubNoticePainter(slot, "notice test-notice", savedData);
    paint(notice, onRefresh);
    const [box] = slot.children;
    const [message, button] = box?.children ?? [];
    return { pane, slot, paint, box, message, button };
  };

  // A reset presses the page's reset, and only that: every surface reads again from its
  // announcement. The button is held while it runs, a second press asks nothing, and the
  // same notice standing afterward still gets the button back.
  const reset = painted(RESET);
  reset.button.click();
  assert.equal(reset.button.getAttribute("aria-disabled"), "true", "held while the reset runs");
  reset.button.click();
  reset.paint({ ...RESET }, refresh);
  assert.equal(reset.button.getAttribute("aria-disabled"), "true", "a repaint keeps it held");
  savedData.answer(true);
  await settle();
  assert.deepEqual(calls, ["reset"]);
  assert.equal(reset.button.getAttribute("aria-disabled"), "false", "the button comes back");
  assert.equal(reset.message.textContent, RESET.message);

  // A refused or unreachable reset says the reset's fixed sentence, which a repaint of the
  // same notice keeps, and the next press takes back; a later success leaves the notice's own.
  calls.length = 0;
  const refused = painted(RESET);
  refused.button.click();
  savedData.answer(false);
  await settle();
  assert.deepEqual(calls, ["reset"]);
  assert.equal(refused.message.textContent, "Could not reset saved GitHub data.");
  refused.paint({ ...RESET }, refresh);
  assert.equal(refused.message.textContent, "Could not reset saved GitHub data.");
  assert.equal(refused.button.getAttribute("aria-disabled"), "false");
  refused.button.click();
  assert.equal(refused.message.textContent, RESET.message, "a press takes the failure back");
  savedData.answer(true);
  await settle();
  assert.equal(refused.message.textContent, RESET.message, "a success says the notice's own");
  refused.button.click();
  savedData.answer(false);
  await settle();
  refused.paint({ ...RESET, message: "GitHub rate limit reached." }, refresh);
  assert.equal(refused.message.textContent, "GitHub rate limit reached.", "another notice");

  // Retry refreshes the view's own handle and never resets; a refresh that fails still hands
  // the button back.
  calls.length = 0;
  const handle = {
    async refresh(options) {
      calls.push(`refresh ${JSON.stringify(options)}`);
      throw new Error("offline");
    },
  };
  const retry = painted({ ...RESET, ...noticeOffer("retry") }, retryWith(handle));
  retry.button.click();
  await settle();
  assert.deepEqual(calls, ['refresh {"retry":true}']);
  assert.equal(retry.button.getAttribute("aria-disabled"), "false");
  assert.equal(retryWith(null), null);

  // A view that gains its handle later gains the button, under the same notice and box.
  const late = painted(RESET, null);
  assert.equal(late.button.hidden, true);
  late.paint(RESET, refresh);
  assert.equal(late.button.hidden, false);
  assert.equal(late.slot.children[0], late.box, "the box is kept");

  // The focus stays on the button while its answer comes, and moves to the main pane when
  // the notice goes with it.
  const focused = painted(RESET);
  focused.button.focus();
  focused.button.click();
  focused.paint({ ...RESET }, refresh);
  assert.equal(doc.activeElement, focused.button);
  focused.paint({ show: false, severity: null, message: null, ...noticeOffer(null) }, refresh);
  assert.equal(focused.slot.hidden, true);
  assert.equal(doc.activeElement, focused.pane, "focus moves to the main pane");
  savedData.answer(true);
  await settle();
  assert.equal(focused.slot.hidden, true);
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
