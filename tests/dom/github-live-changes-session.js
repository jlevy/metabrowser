// Production classification and the shared animation lifecycle, without a browser.
const assert = require("node:assert/strict");
const { pathToFileURL } = require("node:url");
const path = require("node:path");
const { createSdkSandbox } = require("./sdk-sandbox.js");
const recorded = require("../fixtures/github-pull-page-responses.json");
const root = path.resolve(__dirname, "../..");

(async () => {
  const { describePull } = await import(
    pathToFileURL(path.join(root, "src/metabrowser/builtin_plugins/github/pull-page.js"))
  );
  const { livePullChanges } = await import(
    pathToFileURL(path.join(root, "src/metabrowser/builtin_plugins/github/pull-live-changes.js"))
  );
  const base = describePull(recorded.current.body, {
    number: 7,
    tab: "",
    nowMs: Date.parse(recorded.current.body.fetched_at),
  });
  const shown = (before, next) => {
    const result = livePullChanges(before, next);
    return {
      headers: [...result.headers],
      description: result.description,
      events: [...result.events],
      threads: [...result.threads],
      checks: [...result.checks],
    };
  };
  const quiet = shown(null, base);
  const steps = [];
  const step = (name, before, next) => {
    const result = shown(before, next);
    steps.push({ name, ...result });
    return result;
  };
  assert.deepEqual(step("initial", null, base), quiet);
  assert.deepEqual(step("identical refresh", base, structuredClone(base)), quiet);
  const metadata = {
    ...base,
    recordRevision: "new",
    textRevision: "new",
    freshness: "now",
    pull: { ...base.pull, updated: "2099-01-01T00:00:00Z", headSha: "b".repeat(40) },
  };
  assert.deepEqual(step("cache metadata only", base, metadata), quiet);
  const edited = structuredClone(base);
  edited.pull.title += " edited";
  edited.pull.text += "\nAn update.";
  edited.timeline[0].text += " edited";
  edited.timeline.push({
    ...edited.timeline[0],
    id: 999999,
    part: "issue_comment/999999",
    text: "New comment",
  });
  edited.reviewComments[0].text += " edited";
  const changed = step("visible edits and a new comment", base, edited);
  assert.deepEqual(changed.headers, ["title"]);
  assert.equal(changed.description, true);
  assert.equal(changed.events.length, 2);
  assert.equal(changed.threads.length, 1);
  assert.deepEqual(step("same edit seen again", edited, structuredClone(edited)), quiet);
  assert.deepEqual(
    step("first full record after preview", { ...base, corePreview: true }, edited),
    quiet,
  );
  assert.deepEqual(step("navigation remount", { ...base, tab: "files" }, edited), quiet);
  const checkBase = {
    ...base,
    tab: "checks",
    checks: {
      headline: "Pending",
      counts: {},
      items: [
        { name: "Build", label: "Pending" },
        { name: "Lint", label: "Pass" },
      ],
    },
  };
  const checkEdit = structuredClone(checkBase);
  checkEdit.checks.items[0].label = "Pass";
  assert.deepEqual(step("one check changed", checkBase, checkEdit).checks, [0]);
  const repeatedNames = {
    ...checkBase,
    checks: {
      ...checkBase.checks,
      items: [checkBase.checks.items[0], { ...checkBase.checks.items[0], label: "Pass" }],
    },
  };
  assert.deepEqual(
    step("identical checks with duplicate names", repeatedNames, structuredClone(repeatedNames)),
    quiet,
  );
  const secondCheck = structuredClone(repeatedNames);
  secondCheck.checks.items[1].label = "Fail";
  assert.deepEqual(step("second duplicate check changed", repeatedNames, secondCheck).checks, [1]);
  const bucketed = structuredClone(recorded.current.body);
  bucketed.checks.items = bucketed.checks.items
    .slice(0, 2)
    .map((item) => ({ ...item, name: "Build" }));
  const checksModel = (body) =>
    describePull(body, {
      number: 7,
      tab: "checks",
      nowMs: Date.parse(body.fetched_at),
    });
  const beforeBucket = checksModel(bucketed);
  const movedCheck = bucketed.checks.items[1];
  assert.equal(
    beforeBucket.checks.items[0].action.href,
    movedCheck.details_url,
    "pending is sorted ahead of the unchanged passed check",
  );
  Object.assign(movedCheck, { bucket: "pass", status: "COMPLETED", conclusion: "SUCCESS" });
  const afterBucket = checksModel(bucketed);
  assert.equal(
    afterBucket.checks.items[1].action.href,
    movedCheck.details_url,
    "both now pass, so source order puts the changed check second",
  );
  assert.deepEqual(
    step("duplicate check moves from pending to passed", beforeBucket, afterBucket).checks,
    [1],
  );
  assert.deepEqual(
    step(
      "first checks listing",
      { ...checkBase, checks: { ...checkBase.checks, listing: true } },
      checkEdit,
    ),
    quiet,
  );

  const { highlightChange, clearChangeHighlight } = createSdkSandbox().metabrowser;
  const animation = () => {
    let finish;
    const finished = new Promise((resolve) => {
      finish = resolve;
    });
    return { animationName: "tree-row-flash-in", currentTime: 450, finished, finish };
  };
  class Item {
    classes = new Set();
    classList = {
      add: (name) => this.classes.add(name),
      remove: (name) => this.classes.delete(name),
    };
    animation = animation();
    getAnimations() {
      return [this.animation];
    }
  }
  const item = new Item();
  const hidden = new Item();
  hidden.getAnimations = () => [];
  highlightChange(hidden);
  assert.equal(
    hidden.classes.size,
    0,
    "a hidden item consumes its change without retaining a flash mark",
  );
  const otherAnimation = new Item();
  otherAnimation.animation.animationName = "another-animation";
  highlightChange(otherAnimation);
  assert.equal(otherAnimation.classes.size, 0, "unrelated motion cannot own the flash mark");
  const owner = new AbortController();
  highlightChange(item, { signal: owner.signal });
  assert(item.classes.has("tree-item-flash-in"));
  const child = new Item();
  child.animation.finish();
  await Promise.resolve();
  assert(item.classes.has("tree-item-flash-in"), "child and unrelated animations do not end it");
  highlightChange(item, { signal: owner.signal });
  assert.equal(item.animation.currentTime, 0, "a repeated real change restarts the tint");
  item.animation.finish();
  await Promise.resolve();
  assert.equal(item.classes.size, 0);
  item.animation = animation();
  highlightChange(item, { signal: owner.signal });
  owner.abort();
  assert.equal(item.classes.size, 0, "disposal clears an in-flight tint");
  highlightChange(item, { signal: owner.signal });
  assert.equal(item.classes.size, 0, "a disposed owner cannot restart it");
  highlightChange(item);
  clearChangeHighlight(item);
  assert.equal(item.classes.size, 0);
  const old = item.animation;
  item.animation = animation();
  highlightChange(item);
  old.finish();
  await Promise.resolve();
  assert(
    item.classes.has("tree-item-flash-in"),
    "an old canceled animation cannot clear a new tint",
  );
  item.animation.finish();
  await Promise.resolve();
  assert.equal(item.classes.size, 0);
  console.log(
    JSON.stringify(
      {
        steps,
        lifecycle: "restart, own animation end, hidden consumption, clear and disposal passed",
      },
      null,
      2,
    ),
  );
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
