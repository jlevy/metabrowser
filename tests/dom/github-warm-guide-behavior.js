// The Pulls tab's warmer reads the guide's first step of a pull request it warms, when the
// description carries a guide, since such a pull request opens on it (`warmGuide` in
// pull-page.js). One read for the document: a second warm, and the page's own read, join it.
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

const root = path.resolve(__dirname, "../..");
const settle = async () => {
  for (let turn = 0; turn < 10; turn += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
};

(async () => {
  const asked = [];
  globalThis.fetch = async (url) => {
    asked.push(String(url));
    if (String(url).includes("pull-markdown")) {
      return {
        ok: true,
        json: async () => ({ html: "<p>Why.</p>", record_revision: "r".repeat(64) }),
      };
    }
    const step = { step: 1, record_revision: "r".repeat(64), references: [] };
    return { ok: true, text: async () => JSON.stringify(step) };
  };
  const github = path.join(root, "src/metabrowser/builtin_plugins/github");
  const page = await import(pathToFileURL(path.join(github, "pull-page.js")).href);
  const { guideReads, guideAsks } = await import(
    pathToFileURL(path.join(github, "guide-reads.js")).href
  );
  const envelope = (number, body, revision = "r".repeat(64)) => ({
    number,
    source: "source",
    record_revision: revision,
    head_moved: false,
    record: { pull: { body } },
  });
  const guided = "Why.\n\n```guided-review\nsteps: []\n```\n";

  page.warmGuide(envelope(7, guided));
  page.warmGuide(envelope(7, guided));
  page.warmGuide(envelope(8, "No guide here."));
  page.warmGuide(envelope(9, guided, null));
  page.warmGuide({ ...envelope(10, guided), record: null });
  await settle();
  const reads = [
    "/api/plugin/github/guided-review?number=7&step=1",
    "/api/plugin/github/pull-markdown?number=7&part=body",
  ];
  assert.deepEqual(asked, reads);
  assert.equal(page.renderedText("source", 7, "body", guided)?.html, "<p>Why.</p>");
  page.warmGuide(envelope(7, guided));
  // The page's own read of the step at that revision is the one already made.
  await guideReads.read(guideAsks({ kind: "pull", number: 7 }), 1, "r".repeat(64), false);
  assert.deepEqual(asked, reads);
  // A response from a different record revision must never paint an older description.
  page.warmGuide(envelope(11, guided, "s".repeat(64)));
  await settle();
  assert.equal(page.renderedText("source", 11, "body", guided), null);
  process.stdout.write(`${JSON.stringify({ asked: reads })}\n`);
})().catch((error) => {
  process.stderr.write(`${error?.stack || error}\n`);
  process.exit(1);
});
