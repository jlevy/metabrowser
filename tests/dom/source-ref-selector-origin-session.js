// The production origin-list lifecycle on responses recorded from real route handlers.
const fs = require("node:fs");
const path = require("node:path");
const {
  assert,
  createPage,
  repoRoot,
  selectorRuntime,
  settle,
} = require("./source-ref-selector-harness.js");
const recording = JSON.parse(
  fs.readFileSync(
    path.join(repoRoot, "tests/fixtures/source-ref-selector-origin-responses.json"),
    "utf8",
  ),
);
const plain = JSON.parse(
  fs.readFileSync(
    path.join(repoRoot, "tests/fixtures/source-ref-selector-checkout-responses.json"),
    "utf8",
  ),
);
const checkout = (shown) => ({ shown, checkout: true, workingBranch: "trunk" });

async function run() {
  const steps = [];
  let page = createPage({ view: recording.views.m, manualOrigin: true });
  let selector = selectorRuntime.createSelector(page.deps, checkout(null));
  let opening = selector.open();
  await page.answer(recording.working_tree);
  await opening;
  steps.push(page.observe("the working tree's tab reads no store, so it asks nothing"));
  const own = selector.setKind("branch");
  await page.answer(recording.branches);
  await own;
  steps.push(page.observe("the checkout's own branches read no store, so their list asks nothing"));

  const remotes = selector.setKind("remote");
  await page.answer(recording.remotes);
  await remotes;
  await settle();
  steps.push(page.observe("entering Remotes fetches even when the store is recently fetched"));
  await page.answer(recording.recent_refresh_started);
  steps.push(page.observe("the accepted fetch rereads the cached list"));
  await page.answer(recording.remotes_refreshing);
  steps.push(
    page.observe("cached rows and the last successful age stay while the origin is fetched"),
  );

  const tags = selector.setKind("tag");
  await page.answer(recording.tags_refreshing);
  await tags;
  steps.push(page.observe("Tags explicitly joins the running origin operation"));
  const back = selector.setKind("remote");
  await page.answer(recording.remotes_refreshing, 1);
  await back;
  steps.push(page.observe("returning to Remotes shares the pending join request"));
  await page.answer(recording.refresh_joined);
  await page.answer(recording.remotes_refreshing);
  await page.fireTimer(selectorRuntime.PULLS_POLL_MS);
  await page.answer(recording.recent_fetched);
  steps.push(page.observe("a completed fetch leaves only its successful timestamp"));

  const drawn = page.renders();
  const rereading = selector.reread();
  await page.answer(recording.recent_fetched);
  await rereading;
  steps.push({
    ...page.observe("an unchanged list keeps its rows and focus"),
    drawnAgain: page.renders() - drawn,
  });

  const fetching = selector.fetchOrigin({ refs: true });
  assert(
    fetching === selector.fetchOrigin({ refs: true }),
    "concurrent refreshes did not share one acknowledgment",
  );
  steps.push(page.observe("Refresh shares one in-flight origin request"));
  await page.answer(recording.refresh_started);
  await page.answer(recording.remotes_refreshing_after_move);
  await fetching;
  steps.push(page.observe("the refresh observes its latest cached refs"));
  await page.fireTimer(selectorRuntime.PULLS_POLL_MS);
  await page.answer(recording.remotes_failed);
  steps.push(
    page.observe(
      "after an unshown successful fetch, failure keeps cached rows and that last-success time with Retry",
    ),
  );

  selector.close();
  page.observe("closed");
  const behind = selector.fetchOrigin();
  await page.answer(recording.refresh_started);
  await behind;
  steps.push(page.observe("with the chooser closed Refresh fetches and lists nothing"));
  opening = selector.open();
  await page.answer(recording.working_tree);
  await opening;
  const again = selector.setKind("remote");
  await page.answer(recording.remotes_fetching);
  await again;
  page.observe("reopening explicitly joins the fetch already running");
  await page.answer(recording.refresh_joined);
  await page.answer(recording.remotes_fetching);
  await page.fireTimer(selectorRuntime.PULLS_POLL_MS);
  await page.answer(recording.remotes_fetched);
  page.observe("settled before choosing");
  const choosing = selector.choose("refs/remotes/origin/trunk");
  steps.push(page.observe("an origin branch is asked for by its ref"));
  await page.answer(recording.switch_origin_branch);
  await choosing;
  steps.push(page.observe("the page goes to the same file in the origin's revision"));
  selector.dispose();

  for (const [answer, step] of [
    [recording.acquiring_remotes, "an acquisition already running is explicitly joined"],
    [
      recording.not_fetched_remotes,
      "an origin not yet fetched offers its operation without hiding checkout refs",
    ],
    [recording.refused_remotes, "an unavailable origin keeps checkout refs and a recovery action"],
  ]) {
    page = createPage({ view: recording.views.m, manualOrigin: true });
    selector = selectorRuntime.createSelector(page.deps, checkout(null));
    opening = selector.open();
    await page.answer(recording.working_tree);
    await opening;
    page.observe("opened");
    const listed = selector.setKind("remote");
    await page.answer(answer);
    await listed;
    if (answer.body.origin.refreshing) {
      await page.answer(recording.refresh_joined);
      await page.answer(answer);
    } else {
      await page.fail();
    }
    steps.push(page.observe(step));
    selector.dispose();
  }

  page = createPage({ view: null, manualOrigin: true });
  selector = selectorRuntime.createSelector(page.deps, checkout(null));
  opening = selector.open();
  await page.answer(plain.working_tree);
  await opening;
  page.observe("opened a checkout with no origin store");
  const localRemotes = selector.setKind("remote");
  await page.answer(plain.remotes);
  await localRemotes;
  const quiet = page.observe("a checkout without an origin store makes no fetch request");
  assert(quiet.requests.length === 1, "a local-only checkout requested an origin fetch");
  const model = selectorRuntime.describe(selector.snapshot());
  selector.dispose();

  const listed = recording.remotes.body;
  const tips = (shift) =>
    selectorRuntime
      .describe({
        shown: null,
        open: true,
        kind: "remote",
        query: "",
        loading: false,
        switching: false,
        error: null,
        checkout: true,
        originRequesting: false,
        originError: null,
        listing: {
          ...listed,
          refs: listed.refs.map((row) =>
            row.checkout?.commit
              ? {
                  ...row,
                  checkout: { ...row.checkout, committed_at: shift(row.checkout.committed_at) },
                }
              : row,
          ),
        },
      })
      .rows.map((row) => (row.own === null ? null : `${row.own.text}: ${row.own.tip}`));
  const ownDifference = {
    asRecorded: tips((at) => at),
    yoursEarlier: tips((at) => at - 86400)[0],
    yoursLater: tips((at) => at + 86400)[0],
    ownBranches: selectorRuntime
      .describe({ ...selector.snapshot(), listing: recording.branches.body, kind: "branch" })
      .rows.map((row) => row.own),
  };
  return {
    steps,
    quietWithoutAStore: { asked: quiet.requests.slice(1), origin: model.origin },
    ownDifference,
  };
}

run().then(
  (result) => process.stdout.write(`${JSON.stringify(result, null, 2)}\n`),
  (error) => {
    process.stderr.write(`${error.stack ?? error}\n`);
    process.exitCode = 1;
  },
);
