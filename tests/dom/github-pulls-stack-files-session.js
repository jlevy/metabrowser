const { withOperationalRequests } = require("./operational-requests-fixture.js");
// Browserless session: a native stack's combined changed files, under its Stack Overview row
// in the Pulls tab (mb-odt4), through the production code.
//
// builtin_plugins/github/stack-files.js reads them as the stack's own page reads the files
// of its Diff summary: the stack (`GET stack`), then the stack's comparison, once for each
// comparison, and answers them as a list of changed files in the envelope a pull request's
// `pull-files` route answers, so the production tree controller of a pull request's files
// (pull-files-tree.js, which tests/dom/github-pull-files-tree-session.js runs on its own
// list) draws them. This session mounts that controller on a stack's list.
//
// The stack's answers are the `stack` route's own, recorded in
// tests/fixtures/github-stack-responses.json by tests/test_cli_github_stack_golden.py, which
// records the comparison its `current` answer names too, as `stack-comparison` gave it
// (tests/fixtures/github-stack-comparison-responses.json). The rows of that comparison are
// made here as the Pulls tab makes them, by the diff view's own `summaryRows`
// (builtin_plugins/diff/index.js), loaded whole, so they are the Diff summary's rows of it,
// counts and statuses included. No comparison is recorded for the answer the stack moves
// to, `grown`: each file that answer names stands in as a modified one with no counts, so
// that step holds which files are listed and when each read is made, not their counts.
// The panel's own path from the view to the tree (`comparisonRows` in pulls-panel.js) runs
// only in a browser: tests/test_github_stack_page_chrome.py holds there that a press lists
// the rows the stack page's Diff summary lists. Each step prints what was asked, which
// comparisons were read, and what the tree shows.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

const repoRoot = path.resolve(__dirname, "../..");
const GITHUB = path.join(repoRoot, "src/metabrowser/builtin_plugins/github");
const DIFF_VIEW = "src/metabrowser/builtin_plugins/diff/index.js";
// The shared tree, as the `changed-files-tree` bundle installs it.
const shared = require("./changed-files-tree-fixture.js").changedFilesTree();

// The comparison the recorded `current` answer names, as its route gave it.
const recordedComparisons = JSON.parse(
  fs.readFileSync(
    path.join(repoRoot, "tests/fixtures/github-stack-comparison-responses.json"),
    "utf8",
  ),
);

/** A row as drawn: a folder "v" open or ">" closed with its file count, a file its badge,
 * each with its counts as its row writes them (`changeStats`). */
function line(row) {
  const indent = "  ".repeat(row.depth);
  const stats = shared.changeStats(row, String);
  const counts = stats === null ? "" : ` ${stats.text}`;
  return row.kind === "folder"
    ? `${indent}${row.expanded ? "v" : ">"} ${row.name}/ (${row.files})${counts}`
    : `${indent}${row.badge} ${row.name}${counts}`;
}

/**
 * The diff plugin's view, as the page registers it: its module loaded whole over a stand-in
 * for the SDK that hands it the shared changed-files tree, which is all `summaryRows` asks
 * of it.
 */
async function loadDiffView() {
  let view = null;
  const sdk = new Proxy(
    {
      registerView: (_kind, _name, spec) => {
        view = spec;
      },
      loadChangedFilesTree: async () => shared,
    },
    { get: (target, name) => target[name] ?? (() => undefined) },
  );
  const saved = Object.getOwnPropertyDescriptor(globalThis, "window");
  Object.defineProperty(globalThis, "window", {
    value: { metabrowser: sdk },
    configurable: true,
    writable: true,
  });
  try {
    await import(pathToFileURL(path.join(repoRoot, DIFF_VIEW)).href).then(withOperationalRequests);
  } finally {
    if (saved === undefined) {
      delete globalThis.window;
    } else {
      Object.defineProperty(globalThis, "window", saved);
    }
  }
  assert.equal(typeof view?.summaryRows, "function", "the diff view has summaryRows");
  return view;
}

async function main() {
  const tree = await import(pathToFileURL(path.join(GITHUB, "pull-files-tree.js")).href).then(
    withOperationalRequests,
  );
  const stackFiles = await import(pathToFileURL(path.join(GITHUB, "stack-files.js")).href).then(
    withOperationalRequests,
  );
  const view = await loadDiffView();
  const answers = JSON.parse(
    fs.readFileSync(path.join(repoRoot, "tests/fixtures/github-stack-responses.json"), "utf8"),
  );
  const settle = async () => {
    for (let at = 0; at < 10; at += 1) {
      await new Promise((resolve) => setImmediate(resolve));
    }
  };
  const POLL = tree.FILES_POLL_MS;
  /** One tree over scripted answers of the stack route, by the recording's names. */
  function mount(refresh = () => ({ status: 202, etag: null, body: {} }), beforeRows = () => {}) {
    const timers = new Map();
    const reads = [];
    const requests = [];
    const comparisons = [];
    let last = null;
    let model = null;
    let nextTimer = 0;
    let now = Date.parse("2026-09-17T12:00:30Z");
    const request = async (method, route, options) => {
      requests.push(`${method} ${route}${options.body ? ` ${JSON.stringify(options.body)}` : ""}`);
      if (method === "POST") {
        return refresh(options.body, options.signal);
      }
      const name = reads.shift();
      if (name === undefined) {
        throw Error("no read scripted");
      }
      if (typeof name === "function") {
        return name(options.signal);
      }
      last = typeof name === "string" ? answers[name] : name;
      return { status: 200, etag: null, body: last };
    };
    const list = stackFiles.createStackFileList(
      {
        request,
        rows: async (comparison, signal) => {
          comparisons.push(`${comparison.left.slice(0, 7)}..${comparison.right.slice(0, 7)}`);
          await beforeRows(signal);
          if (last === answers.current) {
            // The comparison this answer names, read as the panel reads it.
            return view.summaryRows(recordedComparisons.current);
          }
          return last.files.map((file) => ({
            path: file.path,
            previous_path: null,
            status: "modified",
            additions: null,
            deletions: null,
            display: file.path,
            previous_display: null,
          }));
        },
        now: () => now,
      },
      70,
      "Changed files of Stack #70",
    );
    const controller = tree.createFileTreeController(
      {
        request,
        schedule: (callback, delay) => {
          const key = ++nextTimer;
          timers.set(key, { callback, delay });
          return key;
        },
        cancel: (key) => timers.delete(key),
        now: () => now,
        isVisible: () => true,
        formatTime: (iso) => iso,
        formatCount: (count) => count.toLocaleString("en-US"),
        render: (next) => {
          model = next;
        },
        markAnchor() {},
        markCurrent() {},
        markMuted() {},
        page: () => null,
        open() {},
        leave() {},
        tree: shared,
      },
      { number: -70.5, autoExpandFiles: 300, list },
    );
    const story = [];
    return {
      controller,
      reads,
      story,
      model: () => model,
      /** Run the tree's next poll, whatever it waits, and any read it asks for at once
       * after it, as a list that is not the one held is read again from its start. */
      async poll() {
        const due = (now) =>
          [...timers].find(([, timer]) => (now ? timer.delay === 0 : timer.delay >= POLL));
        for (let entry = due(false); entry !== undefined; entry = due(true)) {
          timers.delete(entry[0]);
          now += entry[1].delay;
          entry[1].callback();
          await settle();
        }
      },
      look(step) {
        story.push({
          step,
          requests: requests.splice(0),
          "comparisons read": comparisons.splice(0),
          label: model.label,
          loading: model.loading,
          notice: model.notice === null ? null : `${model.notice.text} [${model.notice.action}]`,
          line: model.line,
          rows: model.rows.map(line),
          "next poll in": [...timers.values()]
            .filter((timer) => timer.delay >= POLL)
            .map((timer) => timer.delay),
        });
      },
    };
  }

  // A stack whose members are not fetched yet, then fetched; read again, moved, and gone.
  const opened = mount();
  opened.reads.push("pending");
  opened.controller.expand();
  await settle();
  opened.look("opened on a stack whose members are not fetched: it asks for each, and waits");
  assert.equal(opened.model().loading, true);
  assert.equal(
    opened.story.at(-1).requests.filter((line) => line.includes('"retry":true')).length,
    answers.pending.members.length,
    "the first expansion can fetch every cold member",
  );
  opened.reads.push("current");
  await opened.poll();
  opened.look("the members arrive: the stack's comparison is read once, and its files are drawn");
  assert.equal(opened.model().loading, false);
  assert.ok(opened.model().rows.some((row) => row.kind === "file"));
  opened.reads.push("current");
  await opened.poll();
  opened.look("a freshness window on, the same comparison: the stack is read, and nothing else");
  assert.deepEqual(opened.story.at(-1)["comparisons read"], [], "a comparison is read once");
  assert.deepEqual(opened.story.at(-1).rows, opened.story.at(-2).rows);
  opened.reads.push("grown", "grown");
  await opened.poll();
  opened.look("the stack moves: another comparison, read once, replaces the files");
  assert.equal(opened.story.at(-1)["comparisons read"].length, 1);
  opened.reads.push("not_linear");
  await opened.poll();
  opened.look("the stack can no longer be shown as one comparison: no list, and Retry");
  assert.equal(opened.model().notice?.action, "retry");
  opened.controller.dispose();

  // A member whose fetch ends without a record: two reads on, the tree says so, with Retry.
  const failed = mount();
  failed.reads.push("pending");
  failed.controller.expand();
  await settle();
  failed.look("opened on a pending stack: each member is asked for");
  failed.reads.push("pending");
  await failed.poll();
  failed.look("one read on, still pending with no fetch running: it waits once more");
  assert.equal(failed.model().loading, true);
  failed.reads.push("pending");
  await failed.poll();
  failed.look("two reads on: the fetch is taken as failed, and the tree offers Retry");
  assert.equal(failed.model().notice?.action, "retry");
  failed.reads.push("pending");
  await failed.controller.retry();
  await settle();
  failed.look("Retry asks for each member again, as a reader's retry");
  assert.ok(
    failed.story.at(-1).requests.filter((line) => line.includes('"retry":true')).length === 2,
    "Retry asks for both members",
  );
  failed.controller.dispose();

  // A successful HTTP response can say the request started no job.
  const noJob = mount(() => ({ status: 200, etag: null, body: { refresh: "not_cached" } }));
  noJob.reads.push("pending");
  noJob.controller.expand();
  await settle();
  noJob.look("no member refresh started: the tree offers Retry without a spinner");
  assert.equal(noJob.model().loading, false);
  assert.equal(noJob.model().notice?.action, "retry");
  noJob.reads.push("pending");
  await noJob.poll();
  noJob.look("a freshness window later, the same pending members are not asked for again");
  assert.ok(noJob.story.at(-1).requests.every((line) => line.startsWith("GET ")));
  assert.equal(noJob.model().loading, false);
  noJob.controller.dispose();

  // A stack may have more members than the server can fetch at once. Admit idle members
  // even while a job is running, then use the first slot that frees up.
  const [active, idle] = answers.pending.members;
  const deferred = { ...idle, number: 12 };
  const fetching = {
    ...answers.pending,
    pending: [active.number, idle.number, deferred.number],
    members: [{ ...active, fetching: true }, idle, deferred],
  };
  const current = {
    ...answers.current,
    members: [
      ...answers.current.members,
      { ...answers.current.members[0], number: deferred.number },
    ],
  };
  let defer = true;
  const capped = mount(({ number }) => {
    if (number === deferred.number && defer) {
      defer = false;
      return { status: 429, etag: null, body: { code: "too_many" } };
    }
    return { status: 202, etag: null, body: { refresh: "started" } };
  });
  capped.reads.push(fetching);
  capped.controller.expand();
  await settle();
  capped.look("an external job is already active: the tree asks for both idle members");
  assert.equal(capped.story.at(-1).requests.filter((line) => line.startsWith("POST ")).length, 2);
  assert.equal(capped.model().loading, true);
  assert.equal(capped.model().notice, null);
  capped.reads.push({
    ...fetching,
    members: [fetching.members[0], { ...idle, fetching: true }, deferred],
  });
  await capped.poll();
  capped.look("both admitted jobs are fetching: the deferred member remains queued");
  assert.ok(capped.story.at(-1).requests.every((line) => line.startsWith("GET ")));
  capped.reads.push({
    ...answers.pending,
    pending: [idle.number, deferred.number],
    members: [answers.current.members[0], { ...idle, fetching: true }, deferred],
  });
  await capped.poll();
  capped.look("one slot frees while another job runs: the deferred member is asked for promptly");
  assert.equal(capped.story.at(-1).requests.filter((line) => line.startsWith("POST ")).length, 1);
  assert.equal(capped.model().loading, true);
  capped.reads.push(current);
  await capped.poll();
  capped.look("all members have arrived: the combined changed files are drawn");
  assert.equal(capped.model().loading, false);
  assert.ok(capped.model().rows.some((row) => row.kind === "file"));
  capped.controller.dispose();

  const blocked = mount(() => ({ status: 429, etag: null, body: { code: "too_many" } }));
  blocked.reads.push("pending");
  blocked.controller.expand();
  await settle();
  blocked.look("the queue is full before any stack job starts");
  assert.equal(blocked.story.at(-1).requests.filter((line) => line.startsWith("POST ")).length, 1);
  assert.equal(blocked.model().loading, false);
  assert.equal(blocked.model().notice?.action, "retry");
  blocked.reads.push("pending");
  await blocked.poll();
  blocked.reads.push("pending");
  await blocked.poll();
  blocked.look("nothing finished for this stack, so it stays idle");
  assert.ok(blocked.story.at(-1).requests.every((line) => line.startsWith("GET ")));
  assert.equal(blocked.model().loading, false);
  blocked.reads.push("current");
  await blocked.poll();
  assert.ok(blocked.model().rows.some((row) => row.kind === "file"));
  blocked.reads.push("pending");
  await blocked.poll();
  blocked.look(
    "a completed comparison ends the old admission block before the stack changes again",
  );
  assert.equal(blocked.story.at(-1).requests.filter((line) => line.startsWith("POST ")).length, 1);
  blocked.controller.dispose();

  const admitted = { status: 202, etag: null, body: { refresh: "started" } };
  const closingPost = Promise.withResolvers();
  const closed = mount(() => closingPost.promise);
  closed.reads.push("pending");
  closed.controller.expand();
  await settle();
  closed.controller.collapse();
  closingPost.resolve(admitted);
  await settle();
  closed.look("closing a tree leaves its sent request alone and drops the rest of the batch");
  assert.equal(closed.story.at(-1).requests.filter((line) => line.startsWith("POST ")).length, 1);
  assert.equal(closed.model().expanded, false);
  assert.deepEqual(closed.story.at(-1)["next poll in"], []);
  closed.controller.dispose();

  const movingPost = Promise.withResolvers();
  const moved = mount(() => movingPost.promise);
  moved.reads.push("pending");
  moved.controller.expand();
  await settle();
  moved.reads.push({
    ...answers.pending,
    pending: [active.number],
    members: [active, answers.current.members[1]],
  });
  await moved.poll();
  movingPost.resolve(admitted);
  await settle();
  moved.look("another member arrives mid-batch: its unsent request is dropped");
  assert.equal(moved.story.at(-1).requests.filter((line) => line.startsWith("POST ")).length, 1);
  moved.controller.dispose();

  const delayedPost = Promise.withResolvers();
  let asks = 0;
  const delayed = mount(() => (++asks === 1 ? delayedPost.promise : admitted));
  delayed.reads.push({ ...answers.pending, members: [{ ...active, fetching: true }, idle] });
  delayed.controller.expand();
  await settle();
  const partlyReady = {
    ...answers.pending,
    pending: [idle.number],
    members: [answers.current.members[0], idle],
  };
  delayed.reads.push(partlyReady);
  await delayed.poll();
  delayedPost.resolve({ status: 429, etag: null, body: { code: "too_many" } });
  await settle();
  delayed.look("an older queue refusal arrives after the tree observes a slot free");
  assert.equal(delayed.model().notice, null);
  delayed.reads.push(partlyReady);
  await delayed.poll();
  delayed.look("the tree uses the available capacity on its next read");
  assert.equal(delayed.story.at(-1).requests.filter((line) => line.startsWith("POST ")).length, 1);
  delayed.controller.dispose();

  const comparingPost = Promise.withResolvers();
  const comparisonRows = Promise.withResolvers();
  const comparing = mount(
    () => comparingPost.promise,
    () => comparisonRows.promise,
  );
  comparing.reads.push("pending");
  comparing.controller.expand();
  await settle();
  comparing.reads.push("current");
  await comparing.poll();
  comparingPost.resolve(admitted);
  await settle();
  comparing.look("a refresh reply arrives while the new comparison's rows are still loading");
  assert.equal(comparing.model().loading, true);
  assert.equal(comparing.model().notice, null);
  assert.deepEqual(comparing.model().rows, []);
  comparisonRows.resolve();
  await settle();
  comparing.look("the completed comparison supplies the rows");
  assert.equal(comparing.model().loading, false);
  assert.ok(comparing.model().rows.some((row) => row.kind === "file"));
  comparing.controller.dispose();

  let rowAttempts = 0;
  const readFailed = mount(undefined, () => {
    if (++rowAttempts === 1) {
      throw Error("comparison read failed");
    }
  });
  readFailed.reads.push("pending");
  readFailed.controller.expand();
  await settle();
  readFailed.reads.push("current");
  await readFailed.poll();
  readFailed.look("the comparison is known, but reading its rows failed");
  assert.equal(readFailed.model().notice?.action, "retry");
  readFailed.reads.push("current");
  await readFailed.controller.retry();
  await settle();
  readFailed.look("Retry immediately reads the comparison again without asking for members");
  assert.equal(rowAttempts, 2, "Retry immediately retries the failed comparison read");
  assert.ok(readFailed.story.at(-1).requests.every((request) => request.startsWith("GET ")));
  assert.equal(readFailed.model().notice, null);
  assert.ok(readFailed.model().rows.some((row) => row.kind === "file"));
  readFailed.controller.dispose();

  const lateAcknowledgement = Promise.withResolvers();
  let lateRowAttempts = 0;
  const lateReadFailed = mount(
    () => lateAcknowledgement.promise,
    () => {
      if (++lateRowAttempts === 1) {
        throw Error("comparison read failed before refresh acknowledgement");
      }
    },
  );
  lateReadFailed.reads.push("pending");
  lateReadFailed.controller.expand();
  await settle();
  lateReadFailed.reads.push("current");
  await lateReadFailed.poll();
  lateAcknowledgement.resolve(admitted);
  await settle();
  lateReadFailed.look("a late refresh acknowledgement cannot clear a failed comparison read");
  assert.equal(lateReadFailed.model().notice?.action, "retry");
  lateReadFailed.reads.push("current");
  await lateReadFailed.controller.retry();
  await settle();
  lateReadFailed.look("Retry still immediately reissues the failed read after the late reply");
  assert.equal(lateRowAttempts, 2, "a refresh acknowledgement does not replace a read's Retry");
  assert.ok(lateReadFailed.model().rows.some((row) => row.kind === "file"));
  lateReadFailed.controller.dispose();

  // Control request deadlines without timing the host. Actual comparison rows keep their
  // owner signal; only metadata and refresh acknowledgements use these child deadlines.
  const nativeSignal = globalThis.AbortSignal;
  const deadlines = [];
  globalThis.AbortSignal = class extends nativeSignal {
    static timeout(ms) {
      const controller = new AbortController();
      deadlines.push({ ms, controller });
      return controller.signal;
    }
  };
  const expire = (deadline) => {
    assert.ok(deadline, "a metadata request owns a deadline");
    assert.ok(deadline.ms > 0, "metadata has a finite allowance");
    deadline.controller.abort(new DOMException("metadata deadline", "TimeoutError"));
  };
  const untilAborted = (signal) =>
    new Promise((_resolve, reject) => {
      signal.addEventListener("abort", () => reject(signal.reason), { once: true });
    });
  const timeoutStories = {};
  try {
    let postSignal = null;
    let posts = 0;
    const stalled = mount((_body, signal) => {
      if (++posts === 1) {
        postSignal = signal;
        return signal === undefined ? new Promise(() => {}) : untilAborted(signal);
      }
      return admitted;
    });
    stalled.reads.push("pending");
    stalled.controller.expand();
    await settle();
    assert.ok(postSignal, "a refresh acknowledgement has a bounded transport signal");
    const deadline = deadlines.find((entry) => entry.controller.signal === postSignal);
    stalled.reads.push("pending");
    await stalled.poll();
    stalled.reads.push("pending");
    await stalled.poll();
    stalled.look("an unanswered refresh still owns progress while its deadline is pending");
    assert.equal(stalled.model().loading, true);
    expire(deadline);
    await settle();
    assert.equal(
      posts,
      1,
      "a lost acknowledgement pauses unsent members until admission is observed",
    );
    stalled.look("the acknowledgement times out: polling can still observe an admitted job");
    assert.equal(stalled.model().loading, true);
    stalled.reads.push("pending");
    await stalled.poll();
    stalled.reads.push("pending");
    await stalled.poll();
    stalled.look("later reads find no active job: the tree settles to Retry");
    assert.equal(stalled.model().loading, false);
    assert.equal(stalled.model().notice?.action, "retry");
    stalled.reads.push({
      ...answers.pending,
      members: answers.pending.members.map((member) => ({ ...member, fetching: true })),
    });
    await stalled.poll();
    stalled.look("a server-admitted job remains observable after its acknowledgement timed out");
    assert.equal(stalled.model().loading, true);
    stalled.reads.push("current");
    await stalled.poll();
    stalled.look("the admitted job finishes: the comparison's files arrive");
    assert.ok(stalled.model().rows.some((row) => row.kind === "file"));
    stalled.controller.dispose();
    timeoutStories["a stalled refresh acknowledgement"] = stalled.story;

    let closingSignal = null;
    let closingAsks = 0;
    const closing = mount((_body, signal) => {
      closingAsks += 1;
      closingSignal = signal;
      return untilAborted(signal);
    });
    closing.reads.push("pending");
    closing.controller.expand();
    await settle();
    closing.controller.collapse();
    assert.equal(closingSignal.aborted, false, "closing does not withdraw an already-sent POST");
    expire(deadlines.find((entry) => entry.controller.signal === closingSignal));
    await settle();
    assert.equal(closingAsks, 1, "closing drops every unsent ask after the bounded wait");
    closing.look("closing stops unsent asks and leaves the sent request to its own deadline");
    closing.controller.dispose();
    timeoutStories["closing during a stalled acknowledgement"] = closing.story;

    const metadata = mount();
    metadata.reads.push((signal) => untilAborted(signal));
    metadata.controller.expand();
    await settle();
    expire(deadlines.at(-1));
    await settle();
    metadata.look("the stack metadata read times out and offers Retry");
    assert.equal(metadata.model().loading, false);
    assert.equal(metadata.model().notice?.action, "retry");
    metadata.reads.push("current");
    await metadata.controller.retry();
    metadata.look("Retry immediately reissues the failed metadata read");
    assert.ok(metadata.model().rows.some((row) => row.kind === "file"));
    metadata.controller.dispose();
    timeoutStories["a stalled stack metadata read"] = metadata.story;

    const rowsReady = Promise.withResolvers();
    let rowsSignal = null;
    const slowRows = mount(undefined, (signal) => {
      rowsSignal = signal;
      return rowsReady.promise;
    });
    slowRows.reads.push("current");
    slowRows.controller.expand();
    await settle();
    expire(deadlines.at(-1));
    await settle();
    assert.equal(
      rowsSignal.aborted,
      false,
      "comparison downloads do not inherit metadata deadlines",
    );
    rowsReady.resolve();
    await settle();
    slowRows.look("a comparison download outlives the completed metadata request's deadline");
    assert.ok(slowRows.model().rows.some((row) => row.kind === "file"));
    slowRows.controller.dispose();
    assert.equal(rowsSignal.aborted, false, "a completed download has released its owner");
    timeoutStories["comparison downloads keep their owner signal"] = slowRows.story;

    const abandonedRows = Promise.withResolvers();
    let abandonedSignal = null;
    const abandoned = mount(undefined, (signal) => {
      abandonedSignal = signal;
      return abandonedRows.promise;
    });
    abandoned.reads.push("current");
    abandoned.controller.expand();
    await settle();
    abandoned.controller.collapse();
    assert.equal(abandonedSignal.aborted, true, "closing still cancels a comparison download");
    abandonedRows.resolve();
    await settle();
    assert.deepEqual(
      abandoned.model().rows,
      [],
      "late comparison rows cannot reopen a closed tree",
    );
    abandoned.look("closing a tree still cancels its comparison download");
    abandoned.controller.dispose();
    timeoutStories["comparison download cancellation"] = abandoned.story;
  } finally {
    globalThis.AbortSignal = nativeSignal;
  }

  process.stdout.write(
    `${JSON.stringify({ "a stack's files": opened.story, "a member that cannot be fetched": failed.story, "a refresh that starts no job": noJob.story, "the queue is at capacity": capped.story, "no jobs were admitted": blocked.story, "closing the tree mid-batch": closed.story, "the stack updates mid-batch": moved.story, "capacity becomes available mid-request": delayed.story, "the comparison is still loading": comparing.story, "retrying a failed comparison read": readFailed.story, "retrying after a late acknowledgement": lateReadFailed.story, ...timeoutStories }, null, 2)}\n`,
  );
}

main().catch((error) => {
  process.stderr.write(`${error.stack}\n`);
  process.exit(1);
});
