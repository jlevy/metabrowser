const { withOperationalRequests } = require("./operational-requests-fixture.js");
// A pull request's tree of changed files opens once, at its height, and updates automatically
// whenever later pages or refreshed lists arrive: the exact production controller waits
// briefly (`FILES_OPEN_HOLD_MS`) for the cached list it reads on opening, then applies every
// subsequent page or refresh in place without withholding rows behind a manual offer button.
// The answers are the recorded route's (tests/fixtures/github-pull-files-responses.json);
// time and timers are the session's.
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

const root = path.resolve(__dirname, "../..");
const recorded = JSON.parse(
  fs.readFileSync(path.join(root, "tests/fixtures/github-pull-files-responses.json"), "utf8"),
);
for (const envelope of Object.values(recorded)) {
  envelope.rows = envelope.rows.map((row) => JSON.parse(row));
}

async function settle() {
  for (let turn = 0; turn < 20; turn += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
}

/**
 * Every model any story's tree rendered, for the invariants `run` holds across them all.
 *
 * @type {object[]}
 */
const rendered = [];

const REFRESH_STARTED = { status: 202, body: { refresh: "started", files: recorded.pending } };
const REFRESH_NOT_DUE = {
  status: 200,
  body: { refresh: "not_due", files: { ...recorded.comparison, limit: 0 } },
};

/** @param {string} route */
function offsetOf(route) {
  return Number(new URLSearchParams(route.split("?")[1]).get("offset"));
}

/**
 * One tree; *answers* is what each read of the list answers, in order ("fail", `{afterMs, body}`,
 * a function of the route, or an envelope), and a refresh POST answers *refresh*.
 */
function story(tree, answers, refresh = REFRESH_STARTED) {
  let now = 0;
  const timers = new Map();
  let next = 1;
  const painted = [];
  let shown = "closed";
  let lastModel = null;
  let drawnAt = null;
  const reads = [];
  const readTimes = [];
  const spans = [];
  const schedule = (callback, delayMs) => {
    const handle = next;
    next += 1;
    timers.set(handle, { callback, at: now + delayMs });
    return handle;
  };
  const controller = tree.createFileTreeController(
    {
      tree: require("./changed-files-tree-fixture.js").changedFilesTree(),
      request(method, route) {
        if (method === "POST") {
          return Promise.resolve({
            status: refresh.status,
            etag: null,
            body: { ...refresh.body, files: { ...refresh.body.files, rows: [] } },
          });
        }
        reads.push(route);
        readTimes.push(now);
        const item = answers.shift();
        const answer = typeof item === "function" ? item(route) : item;
        if (answer === "fail") {
          return Promise.reject(new Error("the server did not answer"));
        }
        if (answer?.afterMs !== undefined) {
          return new Promise((resolve) =>
            schedule(() => resolve({ status: 200, etag: null, body: answer.body }), answer.afterMs),
          );
        }
        return answer === undefined
          ? new Promise(() => {})
          : Promise.resolve({ status: 200, etag: null, body: answer });
      },
      schedule,
      cancel: (handle) => timers.delete(handle),
      now: () => now,
      isVisible: () => true,
      formatTime: (iso) => iso,
      formatCount: (count) => count.toLocaleString("en-US"),
      render(model) {
        lastModel = model;
        rendered.push(model);
        if (drawnAt === null && model.expanded && model.rows.length > 0) {
          drawnAt = now;
        }
        shown =
          !model.expanded || model.opening
            ? "closed"
            : model.rows.length > 0
              ? `${model.rows.length} rows`
              : model.loading
                ? "loading line"
                : model.notice !== null
                  ? `notice: ${model.notice.text}`
                  : "empty";
      },
      markAnchor() {},
      markCurrent() {},
      markMuted() {},
      page: () => null,
      open() {},
      leave() {},
      held: (hold, heldMs, outcome) => spans.push(`${hold} ${outcome} ${heldMs} ms`),
    },
    { number: 7, autoExpandFiles: 3000 },
  );
  const frame = () => {
    if (painted.at(-1) !== shown) {
      painted.push(shown);
    }
  };
  return {
    controller,
    painted,
    reads,
    readTimes,
    spans,
    frame,
    last: () => lastModel,
    drawnAt: () => drawnAt,
    async advance(target) {
      for (;;) {
        const due = [...timers.entries()]
          .filter(([, timer]) => timer.at <= target)
          .sort((a, b) => a[1].at - b[1].at)[0];
        if (due === undefined) {
          break;
        }
        timers.delete(due[0]);
        now = due[1].at;
        due[1].callback();
        await settle();
        frame();
      }
      now = target;
    },
  };
}

async function run() {
  const tree = await import(
    pathToFileURL(path.join(root, "src/metabrowser/builtin_plugins/github/pull-files-tree.js")).href
  ).then(withOperationalRequests);
  const facts = {};
  const spans = {};

  // A list the cache holds: one step from closed to its rows, at the click.
  {
    const cached = story(tree, [recorded.comparison]);
    cached.controller.expand();
    cached.frame();
    await settle();
    cached.frame();
    facts.cached = cached.painted;
    spans.cached = cached.spans;
  }

  // A list a GitHub job fills two seconds after the click: loading line gives way to rows.
  {
    const late = story(tree, [recorded.absent, recorded.pending, recorded.comparison]);
    late.controller.expand();
    late.frame();
    await settle();
    late.frame();
    await late.advance(tree.FILES_POLL_MS);
    await late.advance(2 * tree.FILES_POLL_MS);
    facts.lateRows = late.painted;
    spans.lateRows = late.spans;
  }

  // Slow cached read past FILES_OPEN_HOLD_MS: loading line gives way to rows automatically.
  {
    const slow = story(tree, [{ afterMs: 600, body: recorded.comparison }]);
    slow.controller.expand();
    slow.frame();
    await settle();
    slow.frame();
    await slow.advance(tree.FILES_POLL_MS);
    facts.slowCachedRead = slow.painted;
    spans.slowCachedRead = slow.spans;
  }

  // Failed first read, recovered on next poll: failure notice gives way to rows automatically.
  {
    const recovered = story(tree, ["fail", recorded.comparison]);
    recovered.controller.expand();
    recovered.frame();
    await settle();
    recovered.frame();
    await recovered.advance(tree.FILES_POLL_MS);
    facts.afterFailedRead = recovered.painted;
  }

  // Reopened before and after GitHub finishes listing.
  {
    const reopened = story(tree, [recorded.absent, recorded.pending, recorded.comparison]);
    reopened.controller.expand();
    reopened.frame();
    await settle();
    reopened.frame();
    await reopened.advance(300);
    reopened.controller.collapse();
    reopened.frame();
    await reopened.advance(5000);
    reopened.controller.expand();
    reopened.frame();
    await settle();
    reopened.frame();
    await reopened.advance(5000 + tree.FILES_POLL_MS);
    facts.reopened = reopened.painted;
    spans.reopened = reopened.spans;
  }

  {
    const filled = story(tree, [recorded.absent, recorded.comparison]);
    filled.controller.expand();
    filled.frame();
    await settle();
    filled.frame();
    await filled.advance(300);
    filled.controller.collapse();
    filled.frame();
    await filled.advance(5000);
    filled.controller.expand();
    filled.frame();
    await settle();
    filled.frame();
    facts.reopenedFilled = filled.painted;
  }

  // Panel hidden and shown again: rows arrive and draw automatically.
  {
    const restored = story(tree, [recorded.absent, recorded.comparison]);
    restored.controller.expand();
    restored.frame();
    await settle();
    restored.frame();
    await restored.advance(300);
    restored.controller.setShown(false);
    await restored.advance(10_000);
    restored.controller.setShown(true);
    await settle();
    restored.frame();
    facts.shownAgain = restored.painted;
  }

  // Refresh not due (another request already listed the files): read immediately, retry backoff on failure.
  {
    const horizon = recorded.comparison.fresh_for_s * 1000 + tree.FILES_POLL_MS;
    const notDue = story(tree, [recorded.absent, recorded.comparison], REFRESH_NOT_DUE);
    notDue.controller.expand();
    notDue.frame();
    await settle();
    notDue.frame();
    const between = notDue.last();
    await notDue.advance(horizon);
    facts.refreshNotDue = {
      painted: notDue.painted,
      betweenReplies: { loading: between.loading, line: between.line, rows: between.rows.length },
      drawnAt: notDue.drawnAt(),
    };

    const window = recorded.comparison.fresh_for_s * 1000;
    const answers = [recorded.absent, ...Array.from({ length: 200 }, () => "fail")];
    const failing = story(tree, answers, REFRESH_NOT_DUE);
    failing.controller.expand();
    failing.frame();
    await settle();
    failing.frame();
    await failing.advance(10_000);
    const readsBy10s = failing.readTimes.length;
    const shown = failing.last();
    await failing.advance(2 * window + tree.FILES_POLL_MS);
    const readsByTwoWindows = failing.readTimes.length;
    answers.splice(0, answers.length, recorded.comparison);
    await failing.controller.retry();
    await settle();
    failing.frame();
    await failing.advance(2 * window + 2 * tree.FILES_POLL_MS);
    facts.refreshNotDueFailing = {
      readsAt: failing.readTimes.slice(0, 5),
      readsBy10s,
      readsByTwoWindows,
      notice: { text: shown.notice?.text ?? null, action: shown.notice?.action ?? null },
      painted: failing.painted,
      drawnAt: failing.drawnAt(),
    };
  }

  // Multi-page fill: every page draws automatically as it arrives, with zero user input.
  {
    const pages = [
      recorded.absent,
      recorded["filling 0"],
      recorded["filling 1"],
      recorded["filling 2"],
      recorded.filled,
    ].map((envelope) => structuredClone(envelope));
    const fill = story(tree, pages);
    fill.controller.expand();
    fill.frame();
    await settle();
    fill.frame();
    await fill.advance(2 * tree.FILES_POLL_MS);
    const drawnFirst = fill.controller.snapshot().rows;
    await fill.advance(6 * tree.FILES_POLL_MS);
    facts.fill = {
      painted: fill.painted,
      drawnFirst,
      drawnAfterFill: fill.controller.snapshot().rows,
    };
    spans.fill = fill.spans;
  }

  // Complete drawn list whose later refresh adds a file: draws automatically in place.
  {
    const changed = structuredClone(recorded.comparison);
    changed.generation = `${"0".repeat(31)}4`;
    changed.fetched += 1;
    changed.rows = [
      ...changed.rows,
      { ...changed.rows[0], path: "docs/added.md", display: "docs/added.md" },
    ];
    const refreshed = story(tree, [structuredClone(recorded.comparison), changed]);
    refreshed.controller.expand();
    refreshed.frame();
    await settle();
    refreshed.frame();
    await refreshed.advance(recorded.comparison.fresh_for_s * 1000);
    facts.refreshed = refreshed.painted;
  }

  // Refresh that lists no files replaces the drawn rows immediately and shows "No changed files.".
  {
    const window = recorded.comparison.fresh_for_s * 1000;
    const none = {
      ...structuredClone(recorded.comparison),
      generation: `${"0".repeat(31)}7`,
      fetched: 0,
      rows: [],
    };
    const emptied = story(tree, [
      structuredClone(recorded.comparison),
      (route) => ({ ...none, offset: offsetOf(route) }),
    ]);
    emptied.controller.expand();
    emptied.frame();
    await settle();
    emptied.frame();
    await emptied.advance(window);
    const shown = emptied.last();
    facts.refreshListsNone = {
      painted: emptied.painted,
      shown: { rows: shown.rows.length, line: shown.line },
      reads: emptied.reads,
    };

    const notDue = story(
      tree,
      [
        structuredClone(recorded.comparison),
        (route) => ({
          ...structuredClone(recorded.comparison),
          state: "stale",
          offset: offsetOf(route),
          rows: [],
        }),
      ],
      { status: 200, body: { refresh: "not_due", files: { ...none, limit: 0 } } },
    );
    notDue.controller.expand();
    notDue.frame();
    await settle();
    notDue.frame();
    await notDue.advance(window);
    const answered = notDue.last();
    facts.refreshNotDueListsNone = {
      painted: notDue.painted,
      shown: { rows: answered.rows.length, line: answered.line },
    };
  }

  // List gone (`listed_from` null): clears stale rows immediately, shows loading while re-listing,
  // and draws the new rows once GitHub returns them (or unavailable notice if not listed).
  {
    const window = recorded.comparison.fresh_for_s * 1000;
    const again = { ...structuredClone(recorded.comparison), generation: `${"0".repeat(31)}8` };
    const at = (envelope) => (route) => ({ ...structuredClone(envelope), offset: offsetOf(route) });
    const relisted = story(tree, [
      structuredClone(recorded.comparison),
      at(recorded.absent),
      at(recorded.pending),
      again,
    ]);
    relisted.controller.expand();
    relisted.frame();
    await settle();
    relisted.frame();
    await relisted.advance(window);
    await relisted.advance(window + 2 * tree.FILES_POLL_MS);
    facts.listGone = relisted.painted;

    const unavailable = story(
      tree,
      [
        structuredClone(recorded.comparison),
        ...Array.from({ length: 5 }, () => at(recorded.absent)),
      ],
      { status: 200, body: { refresh: "not_due", files: recorded.absent } },
    );
    unavailable.controller.expand();
    unavailable.frame();
    await settle();
    unavailable.frame();
    await unavailable.advance(window);
    facts.listGoneUnavailable = unavailable.painted;
  }

  // Unchanged refresh draws the same rows cleanly.
  {
    const cached = { ...structuredClone(recorded.comparison), state: "stale" };
    const generation = `${"0".repeat(31)}9`;
    const past = {
      ...structuredClone(recorded.comparison),
      generation,
      offset: cached.rows.length,
      rows: [],
    };
    const same = { ...structuredClone(recorded.comparison), generation };
    const unchanged = story(tree, [cached, past, same], {
      status: 202,
      body: { refresh: "started", files: { ...cached, refreshing: true } },
    });
    unchanged.controller.expand();
    unchanged.frame();
    await settle();
    unchanged.frame();
    await unchanged.advance(3 * tree.FILES_POLL_MS);
    facts.unchangedRefresh = {
      painted: unchanged.painted,
      reads: unchanged.reads.length,
    };
  }

  // First read fails: opening hold ends as failed.
  {
    const failing = story(tree, ["fail"]);
    failing.controller.expand();
    await settle();
    spans.failedRead = failing.spans;
  }

  // Slow first read past FILES_OPEN_HOLD_MS: opens on loading line.
  {
    const slow = story(tree, []);
    slow.controller.expand();
    slow.frame();
    await settle();
    slow.frame();
    await slow.advance(tree.FILES_OPEN_HOLD_MS);
    facts.slowRead = slow.painted;
    spans.slowRead = slow.spans;
  }

  facts.spans = spans;
  const empty = rendered.filter((model) => model.expanded && model.rows.length === 0);
  facts.invariants = {
    "no model ever carries a manual offer": rendered.every((model) => !("offer" in model)),
    "an open tree with no rows drawn shows progress, a notice, or its line": empty
      .filter((model) => !model.opening)
      .every((model) => model.loading || model.notice !== null || model.line !== null),
    "rows drawn never stand under the line of a list with no files": rendered
      .filter((model) => model.expanded && model.rows.length > 0)
      .every((model) => model.line !== "No changed files."),
    "rows drawn never sit under progress": rendered
      .filter((model) => model.expanded && model.rows.length > 0)
      .every((model) => !model.loading),
  };
  return facts;
}

run()
  .then((result) => process.stdout.write(`${JSON.stringify(result, null, 2)}\n`))
  .catch((error) => {
    process.stderr.write(`${error.stack}\n`);
    process.exitCode = 1;
  });
