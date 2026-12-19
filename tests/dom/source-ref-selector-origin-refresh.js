// Focused lifecycle invariants over the exact production chooser and recorded routes.
const fs = require("node:fs");
const path = require("node:path");
const {
  assert,
  createPage,
  repoRoot,
  selectorRuntime,
  settle,
} = require("./source-ref-selector-harness.js");
const answers = JSON.parse(
  fs.readFileSync(
    path.join(repoRoot, "tests/fixtures/source-ref-selector-origin-responses.json"),
    "utf8",
  ),
);
const mirror = JSON.parse(
  fs.readFileSync(path.join(repoRoot, "tests/fixtures/source-ref-selector-responses.json"), "utf8"),
);

async function run() {
  const checked = [];
  const page = createPage({ view: answers.views.m, manualOrigin: true });
  const selector = selectorRuntime.createSelector(page.deps, { checkout: true, shown: null });
  const opening = selector.open();
  await page.answer(answers.working_tree);
  await opening;
  page.observe("working tree");
  const tags = selector.setKind("tag");
  await page.answer(answers.tags);
  await tags;
  await settle();
  const entered = page.observe("enter tags while the store is recently fetched");
  assert(
    entered.requests.includes('POST /api/source/refresh {"for":"refs"}'),
    "Entering an origin-backed list must fetch even inside the page freshness window",
  );
  assert(
    entered.paint.origin.operation.state === "working",
    "the request had no operational progress",
  );
  assert(entered.paint.rows.length === answers.tags.body.refs.length, "fetching hid cached tags");
  const first = selector.fetchOrigin({ refs: true });
  assert(
    first === selector.fetchOrigin({ refs: true }),
    "the in-flight origin request was not shared",
  );
  assert(page.observe("joined").requests.length === 0, "joining sent another refresh request");
  const toRemotes = selector.setKind("remote");
  await page.answer(answers.remotes, 1);
  await toRemotes;
  assert(
    page
      .observe("origin tab changed before acknowledgment")
      .requests.every((line) => line.startsWith("GET ")),
    "changing origin tabs duplicated the pending request",
  );
  await page.answer(answers.recent_refresh_started);
  await page.answer(answers.remotes_refreshing);
  await first;
  await page.fireTimer(selectorRuntime.PULLS_POLL_MS);
  await page.answer(answers.recent_fetched);
  const settled = page.observe("settled");
  assert(
    settled.requests.every((line) => line.startsWith("GET ")),
    "polling fetched again",
  );
  assert(settled.paint.origin.operation === null, "success left a generic operation notice");
  selector.setQuery("v");
  await page.fireTimer();
  const filtered = page.observe("filter");
  assert(
    filtered.requests.length === 1 && filtered.requests[0].startsWith("GET "),
    "filtering fetched the origin",
  );
  checked.push(
    "forced entry, cached rows, acknowledgment deduplication, read-only polling and filtering",
  );
  selector.dispose();

  // Exercise a response already beyond AbortController's reach. An old POST must not
  // read or paint into the newly opened chooser or a local tab.
  for (const reopening of [true, false]) {
    const delayed = createPage({ view: answers.views.m, manualOrigin: true });
    const deps = {
      ...delayed.deps,
      request: (method, route, body) => delayed.deps.request(method, route, body),
    };
    const next = selectorRuntime.createSelector(deps, { checkout: true, shown: null });
    let reading = next.open();
    await delayed.answer(answers.working_tree);
    await reading;
    reading = next.setKind("tag");
    await delayed.answer(answers.tags);
    await reading;
    delayed.observe("fetch pending");
    if (reopening) {
      next.close();
      reading = next.open();
    } else {
      reading = next.setKind("branch");
    }
    delayed.observe("new local list pending");
    await delayed.answer(answers.recent_refresh_started);
    const ignored = delayed.observe("old response ignored");
    assert(ignored.requests.length === 0, "a stale origin response reread the new list");
    assert(
      next.snapshot().originRequesting === false,
      "an old request changed the new operation state",
    );
    await delayed.answer(reopening ? answers.working_tree : answers.branches);
    await reading;
    assert(
      delayed.observe("local").paint.origin === undefined,
      "a local list inherited origin status",
    );
    next.dispose();
  }
  checked.push("late acknowledgments cannot affect close/reopen or local-tab swaps");

  const stale = createPage({ view: null, manualOrigin: true });
  const tag = answers.tags.body.refs[0];
  const late = selectorRuntime.createSelector(
    { ...stale.deps, request: (method, route, body) => stale.deps.request(method, route, body) },
    {
      checkout: true,
      shown: { pin: tag.commit, ref: tag.ref },
    },
  );
  const oldOpen = late.open();
  late.close();
  const newOpen = late.open();
  stale.observe("two openings");
  await stale.answer(answers.tags);
  await oldOpen;
  assert(
    stale.observe("old listing").requests.length === 0 && late.snapshot().listing === null,
    "an old listing started a fetch in the reopened chooser",
  );
  await stale.answer(answers.tags);
  await newOpen;
  assert(
    stale.observe("current listing").requests.length === 1,
    "the current opening did not own its fetch",
  );
  late.dispose();
  checked.push("late listings cannot start a fetch for another opening");

  const typing = createPage({ view: null, manualOrigin: true });
  const typed = selectorRuntime.createSelector(
    { ...typing.deps, request: (method, route, body) => typing.deps.request(method, route, body) },
    {
      checkout: true,
      shown: { pin: tag.commit, ref: tag.ref },
    },
  );
  const initial = typed.open();
  typed.setQuery("v");
  await typing.fireTimer();
  typing.observe("filter superseded the opening request");
  await typing.answer(answers.tags_filtered, 1);
  const enteredByFilter = typing.observe("the first authoritative filtered listing");
  assert(
    enteredByFilter.requests.length === 1 &&
      enteredByFilter.requests[0] === 'POST /api/source/refresh {"for":"refs"}',
    "a filtered first listing lost the visit's fetch intent",
  );
  await typing.answer(answers.tags);
  await initial;
  assert(
    typing.observe("late initial listing").requests.length === 0,
    "the superseded opening consumed the visit twice",
  );
  typed.dispose();
  checked.push("typing over the initial request preserves one origin entry intent");

  const mirrored = createPage({ view: null, manualOrigin: true });
  const row = mirror.tags.body.refs[0];
  const remote = selectorRuntime.createSelector(mirrored.deps, {
    shown: { pin: row.commit, ref: row.ref },
  });
  const openingTags = remote.open();
  await mirrored.answer(mirror.tags);
  await openingTags;
  assert(
    mirrored.observe("mirror Tags").requests.includes('POST /api/source/refresh {"for":"refs"}'),
    "a mirror's Tags did not request a real fetch",
  );
  await mirrored.answer(mirror.refresh_started);
  await mirrored.answer(mirror.tags_refreshing);
  const branches = remote.setKind("branch");
  await mirrored.answer(mirror.branches_refreshing);
  await branches;
  assert(
    mirrored
      .observe("mirror Branches joins")
      .requests.includes('POST /api/source/refresh {"for":"refs"}'),
    "a later mirror visit did not promote or join the running origin operation",
  );
  await mirrored.answer(mirror.refresh_joined);
  await mirrored.answer(mirror.branches_refreshing);
  remote.dispose();
  checked.push("mirror Tags fetch and later Branches visits explicitly join running work");

  const observing = createPage({ view: null, manualOrigin: true });
  const observer = selectorRuntime.createSelector(observing.deps, {
    checkout: true,
    shown: {
      pin: answers.remotes.body.refs[0].commit,
      ref: answers.remotes.body.refs[0].ref,
    },
  });
  const observingOpen = observer.open();
  await observing.answer(answers.remotes);
  await observingOpen;
  const observingFetch = observer.fetchOrigin({ refs: true });
  await observing.answer(answers.recent_refresh_started);
  await observing.answer(answers.remotes_refreshing);
  await observingFetch;
  await observing.fireTimer(selectorRuntime.PULLS_POLL_MS);
  await observing.fail();
  const terminal = observing.observe("status observation failed");
  assert(
    !terminal.pullsPending && terminal.paint.origin.operation.action.disabled === false,
    "a failed observation did not stop at a bounded Retry state",
  );
  assert(
    observer.snapshot().originError.source === "status",
    "a failed observation lost its provenance",
  );
  const recover = observer.reread();
  await observing.answer(answers.remotes_fetched);
  await recover;
  assert(
    observer.snapshot().originError === null,
    "an authoritative success retained the status-read failure",
  );
  assert(
    observing.observe("recovered").paint.origin.operation === null,
    "successful recovery still showed failed",
  );
  const coherent = observer.snapshot().listing;
  const crossed = observer.reread();
  await observing.answer({ status: 503, body: { code: "source_refs_moved", retry_after_s: 1 } });
  await crossed;
  assert(observer.snapshot().listing === coherent, "an unsettled read replaced a complete listing");
  assert(
    observer.snapshot().originError === null,
    "a read collision was reported as fetch failure",
  );
  observing.observe("coherent listing retained");
  await observing.fireTimer(1000);
  assert(
    JSON.stringify(observing.observe("retry the read").requests) ===
      JSON.stringify(["GET /api/source/refs?kind=remote"]),
    "a read collision sent anything other than a new read",
  );
  await observing.answer(answers.remotes_fetched);
  const unconfirmed = observer.fetchOrigin({ refs: true });
  await observing.fail();
  await unconfirmed;
  const ordinaryRead = observer.reread();
  await observing.answer(answers.remotes_refreshing);
  await ordinaryRead;
  await observing.fireTimer(selectorRuntime.PULLS_POLL_MS);
  await observing.fail();
  assert(
    observer.snapshot().originError.source === "request",
    "an unchanged listing erased an unconfirmed request",
  );
  observer.dispose();
  checked.push("authoritative reads clear status failures without erasing unconfirmed requests");

  const base = selector.snapshot();
  for (const outcome of [
    "cancelled",
    "refreshing_elsewhere",
    "network_error",
    "timed_out",
    "not_found_or_private",
    "fetch_failed",
  ]) {
    const last = answers.remotes.body.origin;
    const failedState = {
      ...base,
      kind: "remote",
      query: "",
      originRequesting: false,
      listing: {
        ...answers.remotes.body,
        origin: {
          ...last,
          last_outcome: { operation: "refresh", outcome, at: "2026-09-17T13:00:00Z" },
        },
      },
    };
    const model = selectorRuntime.describe(failedState);
    assert(
      model.origin.fetchedAt === last.last_fetch_at,
      "a failed attempt replaced last-success time",
    );
    assert(
      model.origin.operation.state ===
        (["cancelled", "refreshing_elsewhere"].includes(outcome) ? "paused" : "failed"),
      "a typed refresh outcome lost its operation state",
    );
    assert(
      model.origin.operation.action.disabled === false,
      "a failed operation lost its recovery action",
    );
    for (const source of ["request", "status"]) {
      const currentFailure = selectorRuntime.describe({
        ...failedState,
        originError: { source, text: "The current request could not be confirmed." },
      });
      assert(
        currentFailure.origin.operation.state === "failed",
        "an old typed outcome overrode a current request or status failure",
      );
    }
  }
  checked.push("typed cancellation and failures retain last-success time and recovery");
  return { checked };
}

run().then(
  (result) => process.stdout.write(`${JSON.stringify(result, null, 2)}\n`),
  (error) => {
    process.stderr.write(`${error.stack ?? error}\n`);
    process.exitCode = 1;
  },
);
