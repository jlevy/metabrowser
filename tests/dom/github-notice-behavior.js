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
  const {
    createFolderHealthReporter,
    createGitHubNoticePainter,
    describeFolderGitHubState,
    noticeOffer,
    retryWith,
  } = await import(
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

  // Rate-limit holds stay quiet over cached GitHub data (`hasCachedData: true`), explain why
  // GitHub data is missing when `hasCachedData: false` (matching test_refresh_hold_notices.py),
  // and always surface `"degraded"` health in Cloud Status.
  const nowMs = Date.parse("2026-12-27T10:00:00Z");
  const rateHold = { reason: "rate_limit", retry_at: "2026-12-27T10:15:00Z" };
  const cachedRateHold = describeFolderGitHubState(
    { refreshing: false },
    {
      isGithub: true,
      hasLocalData: true,
      hasCachedData: true,
      hold: rateHold,
      fallbackText: "Could not refresh GitHub data.",
      nowMs,
    },
  );
  assert.equal(
    cachedRateHold.notice.show,
    false,
    "rate_limit hold stays quiet when cached GitHub data is already shown",
  );
  assert.equal(cachedRateHold.health?.level, "degraded");
  assert.equal(cachedRateHold.health?.resetAt, rateHold.retry_at);

  const absentGitHubRateHold = describeFolderGitHubState(
    { refreshing: false },
    {
      isGithub: true,
      hasLocalData: true,
      hasCachedData: false,
      hold: rateHold,
      fallbackText: "Could not refresh GitHub data.",
      nowMs,
    },
  );
  assert.equal(
    absentGitHubRateHold.notice.show,
    true,
    "rate_limit hold shows inline notice when GitHub data is absent",
  );
  assert.equal(absentGitHubRateHold.health?.level, "degraded");

  const emptyRateHold = describeFolderGitHubState(
    { refreshing: false },
    {
      isGithub: true,
      hasLocalData: false,
      hasCachedData: false,
      hold: rateHold,
      fallbackText: "Could not refresh GitHub data.",
      nowMs,
    },
  );
  assert.equal(emptyRateHold.notice.show, true, "rate_limit hold shows inline notice when empty");
  assert.equal(emptyRateHold.health?.level, "degraded");

  const budgetHold = { reason: "budget_floor", retry_at: "2026-12-27T10:15:00Z" };
  const overridableHold = describeFolderGitHubState(
    { refreshing: false },
    {
      isGithub: true,
      hasLocalData: true,
      hasCachedData: false,
      hold: budgetHold,
      fallbackText: "Could not refresh GitHub data.",
      nowMs,
    },
  );
  assert.equal(overridableHold.notice.show, true, "overridable budget_floor hold stays visible");

  // A8: createFolderHealthReporter.update replaces the registered provider without an
  // intermediate unregister gap (provider never drops out, emit fires once per transition).
  const providers = new Map();
  let emitCount = 0;
  let sawMissingProvider = false;
  const reporterMb = {
    objects: {
      registerHealthProvider(partId, fn) {
        providers.set(partId, fn);
        emitCount += 1;
        return () => {
          if (providers.get(partId) === fn) {
            providers.delete(partId);
            emitCount += 1;
            sawMissingProvider = true;
          }
        };
      },
    },
  };
  const reporter = createFolderHealthReporter(reporterMb, "folder.activity");
  reporter.update(
    { level: "degraded", summary: "GitHub rate limit reached.", resetAt: null, refreshing: false },
    { isGithub: true },
  );
  reporter.update(
    { level: "offline", summary: "Could not reach GitHub.", resetAt: null, refreshing: false },
    { isGithub: true },
  );
  reporter.update(null, { isGithub: true });
  assert.equal(sawMissingProvider, false, "provider never drops during in-place update");
  assert.equal(emitCount, 3, "exactly one emit per state transition");
  assert.equal(providers.get("folder.activity")?.().level, "online");
  reporter.dispose();
  assert.equal(providers.has("folder.activity"), false);
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
