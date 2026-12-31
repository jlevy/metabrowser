const { withOperationalRequests } = require("./operational-requests-fixture.js");
// Changed-files prefetch in the Pulls panel: the rows a reader is likely to expand, those in
// view and the one the pointer or focus rests on, have their lists read behind the reader, so a
// first expansion draws from the cache. The exact production panel and file-tree controllers
// run on a virtual clock, as tests/dom/github-pr-prefetch-behavior.js runs the panel's metadata
// preparation, against a stand-in server: its prefetch lane reads one list at a time, a
// GitHub list takes LIST_MS, a reader's own list starts at once, and the budget's floor is a
// switch. The rows are the recorded Pulls answer's; the lists are the recorded route's shape.
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

const root = path.resolve(__dirname, "../..");
const panelAnswer = require("../fixtures/github-pulls-panel-responses.json").open_current.body;
const filesAnswers = require("../fixtures/github-pull-files-responses.json");

const PREFETCH = "/api/plugin/github/pulls-prefetch";
const FILES = "/api/plugin/github/pull-files";
const FILES_REFRESH = "/api/plugin/github/pull-files-refresh";
const CORES = "/api/plugin/github/pull-cores-prepare";
// What one GitHub list of one page takes: 1.2 to 1.6 s a page was measured on a real pull
// request (pull-files-tree.js, FILES_POLL_MS), and 2 to 5 s a list (LATE_ROWS_MS).
const LIST_MS = 1500;
// What GitHub takes for a batch of the rows' metadata, when the cache lacks it.
const CORE_MS = 2000;

const rows = panelAnswer.rows.map((row) => JSON.parse(row));

async function settle() {
  for (let turn = 0; turn < 20; turn += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
}

/** A GitHub list of *number*'s changed files, as the route answers a cached one. */
function listOf(number) {
  const base = filesAnswers["same second before"];
  const paths = [`src/part-${number}.txt`, "docs/guide.md"];
  return {
    ...base,
    number,
    generation: String(number).padStart(32, "0"),
    fetched: paths.length,
    limit: 3000,
    rows: paths.map((file) => ({
      path: file,
      previous_path: null,
      status: "modified",
      additions: 1,
      deletions: 0,
      display: file,
      previous_display: null,
    })),
  };
}

function rig({
  coldCores = false,
  belowFloor = false,
  holdPrefetch = false,
  stackFiles = undefined,
} = {}) {
  let now = 0;
  let serial = 0;
  /** @type {Map<number, {fn: () => void, at: number}>} */
  const timers = new Map();
  const schedule = (fn, delay) => {
    serial += 1;
    timers.set(serial, { fn, at: now + delay });
    return serial;
  };
  const server = {
    belowFloor,
    holdPrefetch,
    /** Numbers whose list is cached. */
    lists: new Set(),
    /** Lists GitHub is reading now, by number, and for whom. */
    jobs: new Map(),
    /** Every list GitHub was asked for: when, which, and for whom. */
    gh: [],
    lane: { queue: [], running: null, recent: [] },
    coresCached: new Set(coldCores ? [] : rows.map((row) => row.number)),
    coreJobs: new Map(),
    /** Every request, with when it was made. */
    requests: [],
    /** Prefetch POSTs left unanswered while `holdPrefetch` is set. */
    held: [],
    /** Whether a metadata admission's answer is held, and the answers held. */
    holdCores: false,
    heldCores: [],
  };

  /** Start GitHub's read of *number*'s list; *done* runs when it is cached. */
  function startList(number, by, done = () => {}) {
    server.gh.push({ at: now, number, by });
    server.jobs.set(number, by);
    schedule(() => {
      server.jobs.delete(number);
      server.lists.add(number);
      done();
    }, LIST_MS);
  }

  /** The lane: one list at a time, each read again before it runs, stopping at the floor. */
  function runLane() {
    const lane = server.lane;
    while (lane.running === null && lane.queue.length > 0) {
      if (server.belowFloor) {
        lane.queue = [];
        return;
      }
      const number = lane.queue.shift();
      if (server.lists.has(number) || server.jobs.has(number)) {
        continue;
      }
      lane.running = number;
      startList(number, "prefetch", () => {
        lane.running = null;
        // The report's last outcomes, as pull_prefetch.py keeps them (`MAX_RECENT`).
        lane.recent = [
          ...lane.recent,
          { kind: "files", number, outcome: "refreshed", at: `t${now}` },
        ].slice(-16);
        runLane();
      });
    }
  }

  function filesEnvelope(number) {
    if (server.lists.has(number)) {
      return listOf(number);
    }
    const absent = filesAnswers.absent;
    return server.jobs.has(number)
      ? { ...filesAnswers.pending, number, rows: [] }
      : { ...absent, number, rows: [] };
  }

  async function request(method, route, options = {}) {
    server.requests.push({ at: now, method, route, body: options.body ?? null });
    const url = new URL(route, "http://localhost");
    if (url.pathname === PREFETCH && method === "POST") {
      // A held ask is answered as the budget stands when it is released.
      const answer = () => {
        if (server.belowFloor) {
          return {
            status: 200,
            etag: null,
            body: { prefetch: "deferred", queued: 0, reason: "below_floor" },
          };
        }
        server.lane.queue = [...options.body.files];
        const started = server.lane.running === null ? "started" : "joined";
        runLane();
        return { status: 202, etag: null, body: { prefetch: started, queued: 1 } };
      };
      if (server.holdPrefetch) {
        return new Promise((resolve) => server.held.push(() => resolve(answer())));
      }
      return answer();
    }
    if (url.pathname === PREFETCH) {
      const lane = server.lane;
      return {
        status: 200,
        etag: null,
        body: {
          running: lane.running === null ? null : { kind: "files", number: lane.running },
          queued: lane.queue.map((number) => ({ kind: "files", number })),
          recent: lane.recent,
          governor: { admits: !server.belowFloor },
          files: { per_hour: 100, hour_used: 0 },
        },
      };
    }
    if (url.pathname === CORES) {
      const numbers = options.body.numbers;
      if (numbers.length === 0) {
        return { status: 200, etag: null, body: { preparation: "released" } };
      }
      const missing = numbers.filter((number) => !server.coresCached.has(number));
      if (missing.length === 0) {
        return {
          status: 200,
          etag: null,
          body: { preparation: "ready", ready_numbers: numbers, skipped_numbers: [] },
        };
      }
      const key = missing.join(",");
      if (!server.coreJobs.has(key)) {
        server.coreJobs.set(key, now);
        schedule(() => {
          for (const number of missing) {
            server.coresCached.add(number);
          }
          server.coreJobs.delete(key);
        }, CORE_MS);
      }
      const admitted = { status: 202, etag: null, body: { preparation: "joined" } };
      if (server.holdCores) {
        // GitHub is read from now on, but the answer that says so is held.
        return new Promise((resolve) => server.heldCores.push(() => resolve(admitted)));
      }
      return admitted;
    }
    if (url.pathname === FILES && method === "GET") {
      const envelope = filesEnvelope(Number(url.searchParams.get("number")));
      const offset = Number(url.searchParams.get("offset") ?? 0);
      return {
        status: 200,
        etag: null,
        body: { ...envelope, offset, rows: envelope.rows.slice(offset) },
      };
    }
    if (url.pathname === FILES_REFRESH) {
      const number = options.body.number;
      if (server.lists.has(number)) {
        return {
          status: 200,
          etag: null,
          body: { refresh: "not_due", files: { ...listOf(number), limit: 0, rows: [] } },
        };
      }
      const joined = server.jobs.has(number);
      if (!joined) {
        startList(number, "reader");
      }
      return {
        status: 202,
        etag: null,
        body: { refresh: joined ? "joined" : "started", files: filesEnvelope(number) },
      };
    }
    if (url.pathname.endsWith("/pull")) {
      return { status: 404, etag: null, body: null };
    }
    if (method === "POST") {
      return { status: 200, etag: null, body: { pulls: { ...panelAnswer, rows } } };
    }
    return { status: 200, etag: null, body: { ...panelAnswer, rows } };
  }

  const opened = [];
  /** The numbers whose refreshed lists the panel passed on to its stack lines. */
  const listedForStacks = [];
  /** Each ask of the page's comparison warmer, the numbers it named. */
  const warmAsks = [];
  /** Each read ahead of the rows a reveal draws: its rows, their stacks, and its source. */
  const revealAsks = [];
  return {
    server,
    now: () => now,
    timers,
    warmAsks,
    revealAsks,
    deps: {
      request,
      schedule,
      cancel: (id) => timers.delete(id),
      now: () => now,
      isVisible: () => true,
      isOnline: () => true,
      formatCount: (count) => count.toLocaleString("en-US"),
      render() {},
      markCurrent() {},
      markAnchor() {},
      reveal() {},
      open(route) {
        opened.push(route.number);
      },
      filterChanged() {},
      warmComparisons(numbers) {
        warmAsks.push(numbers);
      },
      readAhead(numbers, stacks, source) {
        revealAsks.push({ numbers, stacks: stacks.map((stack) => stack.number), source });
      },
      ...(stackFiles === undefined
        ? {}
        : {
            stackFiles: () => stackFiles,
            filesListed: (number) => listedForStacks.push(number),
          }),
    },
    /** The lists the panel passed on to its stack lines as the lane refreshed them. */
    listedForStacks,
    /** The reader's tree of *number*'s files, with when its rows were first drawn. */
    tree(module, number) {
      const tree = { drawnAt: null, model: null };
      tree.controller = module.createFileTreeController(
        {
          tree: require("./changed-files-tree-fixture.js").changedFilesTree(),
          request,
          schedule,
          cancel: (id) => timers.delete(id),
          now: () => now,
          isVisible: () => true,
          formatCount: (count) => count.toLocaleString("en-US"),
          render(model) {
            tree.model = model;
            if (
              tree.drawnAt === null &&
              model.expanded &&
              !model.opening &&
              model.rows.length > 0
            ) {
              tree.drawnAt = now;
            }
          },
          markAnchor() {},
          markCurrent() {},
          markMuted() {},
          page: () => null,
          open() {},
          leave() {},
          lastInput: () => null,
          held() {},
        },
        { number, autoExpandFiles: 3000 },
      );
      return tree;
    },
    /** Run every timer due within *ms*, in order, then stand at the end of it. */
    async advance(ms) {
      const end = now + ms;
      for (;;) {
        await settle();
        const due = [...timers.entries()]
          .filter(([, timer]) => timer.at <= end)
          .sort((a, b) => a[1].at - b[1].at || a[0] - b[0])[0];
        if (due === undefined) {
          break;
        }
        timers.delete(due[0]);
        now = Math.max(now, due[1].at);
        due[1].fn();
      }
      now = end;
      await settle();
    },
    /** Where the requests made so far end, for `asks` to start from. */
    mark: () => server.requests.length,
    /** The prefetch asks made since *mark*, with their time and the files they name. */
    asks(mark = 0) {
      return server.requests
        .slice(mark)
        .filter((entry) => entry.route === PREFETCH && entry.method === "POST")
        .map((entry) => ({ at: entry.at, files: entry.body.files }));
    },
    async release() {
      for (const answer of server.held.splice(0)) {
        answer();
      }
      await settle();
    },
    async releaseCores() {
      server.holdCores = false;
      for (const answer of server.heldCores.splice(0)) {
        answer();
      }
      await settle();
    },
  };
}

/** Each story, by name, with the facts it pins; `node <this> <name>` runs one alone. */
const stories = {
  // ── A visible row's files are prefetched ─────────────────────
  // The panel shows its first twenty rows, landed on rather than scrolled to: it names their
  // files at once, up to the sixteen one ask may name, and the lane reads them one at a time
  // behind the reader. The pointer then rests on the eighteenth row, past what that ask
  // named: it is asked for at once, first, and read as soon as the list being read ends.
  async visible({ panel, inView }, facts) {
    const seen = rig();
    const controller = panel.createPullsController(seen.deps, { filter: "open" });
    await controller.start({ shown: true });
    await seen.advance(0);
    const shownAt = seen.now();
    const shownMark = seen.mark();
    controller.prepareVisible(inView);
    await seen.advance(0);
    const visibleAsk = seen.asks(shownMark)[0];
    assert(visibleAsk !== undefined, "the rows in view have their files asked for");
    facts.visibleAsk = { afterMs: visibleAsk.at - shownAt, files: visibleAsk.files };
    assert.equal(visibleAsk.at - shownAt, 0);
    assert.equal(visibleAsk.files.length, panel.PREFETCH_FILES);
    assert(visibleAsk.files.every((number) => inView.includes(number)));
    await seen.advance(2 * LIST_MS);
    const rested = inView[17];
    const restedFrom = seen.now();
    const restedMark = seen.mark();
    // The lists started so far, the last of them still being read.
    const startedBefore = seen.server.gh.length;
    controller.peek(rested);
    await seen.advance(0);
    const restedAsk = seen.asks(restedMark)[0];
    assert(restedAsk !== undefined, "a row rested on has its files asked for");
    facts.restedAsk = { afterMs: restedAsk.at - restedFrom, first: restedAsk.files[0] };
    assert.equal(restedAsk.files[0], rested);
    await seen.advance(20 * LIST_MS);
    facts.listed = seen.server.gh.map((read) => `${read.number} by ${read.by}`);
    assert.deepEqual(
      seen.server.gh.map((read) => read.by),
      seen.server.gh.map(() => "prefetch"),
    );
    assert.equal(
      seen.server.gh[startedBefore].number,
      rested,
      "the rested row is read as soon as the list being read ends",
    );
    assert.equal(seen.server.lane.running, null, "the lane ends with the rows asked for");
    controller.dispose();
  },

  // ── A pick reads ahead the rows its reveal draws ──────────────
  // Quick Search selects a pull request far down the list. Opening it moves the list there, to
  // rows the panel had not drawn: their change lines and stacks' lines are read before Enter,
  // nearest the picked row first, REVEAL_ROWS each side, and their lists are asked of the
  // lane after the open row's, the picked row's first. A pick of a pull request the list does
  // not hold reads nothing, and the pick of the open one clears the read.
  async picked({ panel, numbers }, facts) {
    const seen = rig();
    const controller = panel.createPullsController(seen.deps, { filter: "open" });
    await controller.start({ shown: true });
    await seen.advance(0);
    const far = numbers[40];
    const mark = seen.mark();
    controller.pick(far);
    await seen.advance(0);
    const reads = seen.revealAsks;
    assert.equal(reads.length, 1, "one read ahead for the pick");
    const read = { numbers: reads[0].numbers.map((row) => row.number) };
    facts.revealAsk = {
      first: read.numbers[0],
      count: read.numbers.length,
      aroundPicked: read.numbers.every(
        (number) => Math.abs(numbers.indexOf(number) - 40) <= panel.REVEAL_ROWS,
      ),
    };
    assert.equal(read.numbers[0], far, "the picked row is read first");
    assert.deepEqual(read.numbers.slice(1, 3), [numbers[41], numbers[39]], "then its neighbours");
    assert.equal(read.numbers.length, 2 * panel.REVEAL_ROWS + 1);
    assert(facts.revealAsk.aroundPicked);
    const lists = seen.asks(mark).flatMap((ask) => ask.files);
    assert(lists.includes(far), "the picked row's list is asked of the lane");
    assert(lists.indexOf(far) < lists.indexOf(numbers[39]), "nearest first");
    controller.pick(far);
    await seen.advance(0);
    assert.equal(seen.revealAsks.length, 1, "the same pick reads nothing more");
    controller.setCurrent(far);
    await seen.advance(0);
    assert.deepEqual(
      seen.revealAsks.at(-1).numbers.map((row) => row.number),
      read.numbers,
      "opening the pick keeps its predicted rows while the old viewport is still measured",
    );
    controller.prepareVisible([numbers[39], far, numbers[41]]);
    await seen.advance(0);
    assert.deepEqual(
      seen.revealAsks.at(-1).numbers,
      [],
      "the new measured viewport takes over the picked row's neighbors",
    );
    controller.pick(999999);
    await seen.advance(0);
    facts.revealUnknown = seen.revealAsks.at(-1).numbers;
    assert.deepEqual(facts.revealUnknown, [], "a pull request the list lacks reads nothing");
    controller.dispose();
  },

  // ── A pick the list lacks reads its list ahead ────────────────
  // The pull request Quick Search selects is in no row the list holds: opening it reads its
  // place in All, then All's first window and each window after it up to the one that holds
  // it. Those reads are made at the pick, kept, and used once by the reveal's own, which
  // finds them answered; the rows around it have their lines read ahead with their heads.
  async pickedFar({ panel }, facts) {
    const seen = rig();
    const far = 700001;
    const page = (from, count, after) => ({
      ...panelAnswer,
      total: 300,
      next_after: after,
      rows: Array.from({ length: count }, (_, i) => ({
        ...rows[0],
        id: String(from - i),
        href: `/pull/${from - i}`,
        number: from - i,
        head: { ...rows[0].head, sha: String(from - i).padStart(40, "a") },
      })),
    });
    const gets = [];
    const request = seen.deps.request;
    seen.deps.request = async (method, url, options) => {
      const text = String(url);
      if (method === "GET" && text.includes("/pulls?")) {
        gets.push(text.replace(/.*\/pulls\?/, ""));
        const query = new URL(text, "http://x").searchParams;
        if (query.has("at")) {
          return {
            status: 200,
            etag: null,
            body: {
              ...page(far, 1, null),
              position: 150,
              rows: [{ ...rows[0], number: far, state: "closed" }],
            },
          };
        }
        const after = query.get("after");
        if (query.get("state") === "open") {
          return { status: 200, etag: null, body: page(900000, 30, null) };
        }
        return {
          status: 200,
          etag: null,
          body:
            after === null
              ? page(900000, 100, "c1")
              : after === "c1"
                ? page(880100, 100, "c2")
                : page(700100, 100, "c3"),
        };
      }
      return request(method, url, options);
    };
    const controller = panel.createPullsController(seen.deps, { filter: "open" });
    await controller.start({ shown: true });
    await seen.advance(0);
    gets.length = 0;
    controller.pick(far);
    for (let turn = 0; turn < 8; turn += 1) {
      await seen.advance(0);
    }
    facts.farReads = [...gets];
    assert(
      gets[0].startsWith("state=all&limit=500&at=700001"),
      "the catalog's place is read first",
    );
    assert(
      gets.some((read) => read.includes("state=all&limit=100&after=c1")),
      `windows follow ${gets.join(" ")}`,
    );
    const [read] = seen.revealAsks.slice(-1);
    assert.equal(read.numbers[0].number, far, "the rows around the picked row are read ahead");
    assert.equal(read.numbers[0].head, String(far).padStart(40, "a"), "with their heads");
    assert.equal(read.numbers.length, panel.REVEAL_ROWS + 1, "the pages end at the picked row");
    controller.dispose();
  },

  // ── Rows scrolled to wait until they stay put ────────────────
  // The tab's first rows are asked for at once. Rows the reader scrolls to are not, so a
  // scroll past rows starts no list for them: they are asked for once they stay put. A
  // scroll that moves on before then asks for none of the rows it passed.
  async scrolled({ panel, inView }, facts) {
    const seen = rig();
    const controller = panel.createPullsController(seen.deps, { filter: "open" });
    await controller.start({ shown: true });
    await seen.advance(0);
    controller.prepareVisible(inView.slice(0, 10));
    await seen.advance(0);
    await seen.advance(20 * LIST_MS);
    const from = seen.mark();
    controller.prepareVisible(inView.slice(2, 12));
    await seen.advance(panel.FILES_DWELL_MS - 100);
    controller.prepareVisible(inView.slice(10, 20));
    await seen.advance(panel.FILES_DWELL_MS - 1);
    const beforeDwell = seen.asks(from).length;
    await seen.advance(1);
    const asked = seen.asks(from);
    facts.scrolled = { asksBeforeDwell: beforeDwell, asks: asked.length };
    assert.equal(beforeDwell, 0, "rows scrolled to wait until they stay put");
    assert.equal(asked.length, 1);
    assert(inView.slice(10, 20).every((number) => asked[0].files.includes(number)));
    assert(!asked[0].files.includes(inView[2]), "rows scrolled past are not asked for");
    controller.dispose();
  },

  // ── A drawn stack's members are listed too ───────────────────
  // The stack headings' lines wait for members whose lists are not cached, which no row in
  // view shows: a collapsed stack's. A files ask names them after the reader's own rows, in
  // the places kept for them, and each list the lane refreshes is passed on, so the stacks
  // that hold it are read again (B1 and B2 of review B on #484).
  async stacks({ panel, inView }, facts) {
    const members = [9001, 9002, 9003, 9004, 9005, 9006];
    const seen = rig({ stackFiles: members });
    const controller = panel.createPullsController(seen.deps, { filter: "open" });
    await controller.start({ shown: true });
    await seen.advance(0);
    const mark = seen.mark();
    controller.prepareVisible(inView);
    await seen.advance(panel.FILES_DWELL_MS);
    const ask = seen.asks(mark)[0];
    assert(ask !== undefined, "the rows in view and the stacks' members are asked for");
    facts.stackAsk = ask.files;
    assert.equal(ask.files.length, panel.PREFETCH_FILES);
    assert(
      ask.files
        .slice(0, panel.PREFETCH_FILES - panel.PREFETCH_STACK_FILES)
        .every((number) => inView.includes(number)),
      "the reader's own rows come first",
    );
    assert.deepEqual(
      ask.files.slice(-panel.PREFETCH_STACK_FILES),
      members.slice(0, panel.PREFETCH_STACK_FILES),
      "then the members, in the places kept for them",
    );
    await seen.advance(20 * LIST_MS);
    facts.listedForStacks = [...seen.listedForStacks];
    assert.deepEqual(
      [...seen.listedForStacks].sort((left, right) => left - right),
      [...ask.files].sort((left, right) => left - right),
      "every list the lane refreshed is passed on once",
    );
    controller.dispose();
  },

  // ── An expansion after prefetch draws with no request ────────
  // The reader expands the sixth row in view once the lane has read the rows in view: its
  // first read of the list finds it cached, so the tree opens with its rows at the click's own
  // time, asks for no refresh, and GitHub is not read for it. A row out of view, never rested
  // on, is still the reader's own first read: the tree asks, GitHub lists it, and the tree
  // draws it at its next read after that.
  async expansion({ panel, tree: treeModule, inView, numbers }, facts) {
    const seen = rig();
    const controller = panel.createPullsController(seen.deps, { filter: "open" });
    await controller.start({ shown: true });
    await seen.advance(0);
    controller.prepareVisible(inView);
    await seen.advance(panel.FILES_DWELL_MS + 20 * LIST_MS);
    async function expand(number) {
      const from = seen.now();
      const ghBefore = seen.server.gh.length;
      const tree = seen.tree(treeModule, number);
      tree.controller.expand();
      controller.activate(number);
      await seen.advance(0);
      for (let step = 0; step < 20 && tree.drawnAt === null; step += 1) {
        await seen.advance(250);
      }
      const asked = seen.server.requests.filter(
        (entry) => entry.at >= from && entry.route.startsWith(FILES),
      );
      const result = {
        drawnAfterMs: tree.drawnAt === null ? null : tree.drawnAt - from,
        rows: tree.model?.rows.length ?? 0,
        refreshAsks: asked.filter((entry) => entry.route === FILES_REFRESH).length,
        githubReads: seen.server.gh
          .slice(ghBefore)
          .filter((read) => read.number === number)
          .map((read) => read.by),
      };
      tree.controller.dispose();
      return result;
    }
    facts.expandedAfterPrefetch = await expand(inView[5]);
    assert.deepEqual(facts.expandedAfterPrefetch, {
      drawnAfterMs: 0,
      // Two files, each in its folder.
      rows: 4,
      refreshAsks: 0,
      githubReads: [],
    });
    const outOfView = numbers.find(
      (number) => !inView.includes(number) && !seen.server.lists.has(number),
    );
    facts.expandedOutOfView = await expand(outOfView);
    assert.equal(facts.expandedOutOfView.refreshAsks, 1);
    assert.deepEqual(facts.expandedOutOfView.githubReads, ["reader"]);
    assert(facts.expandedOutOfView.drawnAfterMs >= LIST_MS);
    controller.dispose();
  },

  // ── Prefetch stops below the budget floor ───────────────────
  // The account is below the floor: the server refuses the first ask, the scan's, from
  // memory, and the panel asks nothing more for a slow poll, however the rows in view and the
  // pointer move. Once the budget is back and the hold is over, the next row rested on is
  // asked for and read.
  async floor({ panel, inView }, facts) {
    const low = rig({ belowFloor: true });
    const starved = panel.createPullsController(low.deps, { filter: "open" });
    await starved.start({ shown: true });
    await low.advance(0);
    starved.prepareVisible(inView);
    await low.advance(panel.FILES_DWELL_MS);
    for (const number of inView.slice(0, 6)) {
      starved.peek(number);
      await low.advance(1000);
    }
    facts.belowFloor = { asks: low.asks().length, githubReads: low.server.gh.length };
    assert.deepEqual(facts.belowFloor, { asks: 1, githubReads: 0 });
    low.server.belowFloor = false;
    await low.advance(30_000);
    const back = low.mark();
    starved.peek(inView[9]);
    await low.advance(LIST_MS);
    facts.afterFloor = {
      asks: low.asks(back).length,
      firstRead: low.server.gh[0]?.number ?? null,
    };
    assert.deepEqual(facts.afterFloor, { asks: 1, firstRead: inView[9] });
    starved.dispose();
  },

  // ── Prefetch never delays a reader's request ─────────────────
  // The rows in view lack their metadata, which GitHub reads for the reader while their titles
  // breathe: no list is asked for, or read, until those batches settle. A held key walks the
  // rows past the moment the rows in view would be asked for: no files ask is sent while it
  // walks, and the landing's, once it stops, names them too. A prefetch the server has not
  // answered holds up none of the reader's reads: a click reads its tree's list and its record
  // at once.
  async reader({ panel, tree: treeModule, inView }, facts) {
    const cold = rig({ coldCores: true });
    const waiting = panel.createPullsController(cold.deps, { filter: "open" });
    await waiting.start({ shown: true });
    await cold.advance(0);
    const coldFrom = cold.now();
    const coldMark = cold.mark();
    // The scan's own ask, before the rows came into view, named the anchored row's neighbour.
    const readsBefore = cold.server.gh.length;
    waiting.prepareVisible(inView.slice(0, 16));
    await cold.advance(20_000);
    const settled = cold.server.requests
      .filter((entry) => entry.route === CORES && entry.body.numbers.length > 0)
      .at(-1).at;
    const firstFiles = cold.asks(coldMark)[0];
    facts.behindMetadata = {
      metadataSettledMs: settled - coldFrom,
      filesAskedMs: firstFiles === undefined ? null : firstFiles.at - coldFrom,
      listsBeforeSettled: cold.server.gh.slice(readsBefore).filter((read) => read.at < settled)
        .length,
    };
    assert(firstFiles !== undefined, "the files are asked for once the metadata settles");
    assert(facts.behindMetadata.filesAskedMs >= facts.behindMetadata.metadataSettledMs);
    assert.equal(facts.behindMetadata.listsBeforeSettled, 0);
    waiting.dispose();

    const walked = rig({ holdPrefetch: true });
    const walker = panel.createPullsController(walked.deps, { filter: "open" });
    await walker.start({ shown: true });
    await walked.advance(0);
    await walked.release();
    walked.server.holdPrefetch = false;
    walker.prepareVisible(inView);
    walker.setCurrent(inView[0]);
    await walked.advance(panel.FILES_DWELL_MS - 100);
    const walkFrom = walked.mark();
    for (let step = 0; step < 8; step += 1) {
      walker.move(1, { repeat: true });
      await walked.advance(50);
    }
    facts.asksDuringWalk = walked.asks(walkFrom).length;
    await walked.advance(panel.WALK_SETTLE_MS + panel.OPEN_WAIT_MS);
    const landing = walked.asks(walkFrom);
    facts.asksOnceStopped = landing.length;
    assert.equal(facts.asksDuringWalk, 0);
    assert.equal(landing.length, 1);
    assert(
      inView.slice(10, 16).every((number) => landing[0].files.includes(number)),
      "the landing's ask names the rows in view",
    );
    walked.server.holdPrefetch = true;
    walker.peek(inView[14]);
    // A press follows the pointer's rest by about 200 ms.
    await walked.advance(200);
    assert.equal(walked.server.held.length, 1, "the rested row's ask is on its way, unanswered");
    const clickAt = walked.now();
    const tree = walked.tree(treeModule, inView[14]);
    tree.controller.expand();
    walker.activate(inView[14]);
    await walked.advance(0);
    facts.readerReadsWhileAskHeld = walked.server.requests
      .filter((entry) => entry.at === clickAt && entry.method === "GET")
      .map((entry) => `${entry.route.split("?")[0].replace("/api/plugin/github/", "")} +0 ms`);
    assert.deepEqual(facts.readerReadsWhileAskHeld, ["pull-files +0 ms", "pull +0 ms"]);
    tree.controller.dispose();
    await walked.release();
    walker.dispose();
  },

  // ── A files ask that waits keeps its checks ──────────────────
  // A files ask made while another prefetch is on its way waits for that one's answer, and
  // goes through the files ask's checks again when it comes: a walk begun meanwhile, a read
  // of the rows in view the server admitted meanwhile, and a hold the answer itself sets
  // each keep it from being sent.
  async pending({ panel, inView }, facts) {
    async function waiting(change) {
      const held = rig({ holdPrefetch: true });
      const controller = panel.createPullsController(held.deps, { filter: "open" });
      await controller.start({ shown: true });
      await held.advance(0);
      // The scan's ask is on its way, unanswered, and a rested row's ask waits behind it.
      assert.equal(held.server.held.length, 1);
      const mark = held.mark();
      controller.prepareVisible(inView.slice(0, 12));
      controller.peek(inView[3]);
      await held.advance(0);
      assert.equal(held.asks(mark).length, 0, "the rested row's ask waits");
      const until = await change(held, controller);
      held.server.holdPrefetch = false;
      await held.release();
      const sentWhile = held.asks(mark).filter((ask) => ask.at < until).length;
      await held.advance(Math.max(0, until - held.now()));
      const after = held.asks(mark).filter((ask) => ask.at >= until).length;
      controller.dispose();
      return { sentWhile, sentAfter: after };
    }
    facts.pendingThenWalk = await waiting(async (held, controller) => {
      controller.setCurrent(inView[0]);
      controller.move(1, { repeat: true });
      // The walk ends WALK_SETTLE_MS after its last key, with the landing's own ask.
      return held.now() + panel.WALK_SETTLE_MS;
    });
    assert.deepEqual(facts.pendingThenWalk, { sentWhile: 0, sentAfter: 1 });
    facts.pendingThenMetadata = await waiting(async (held, controller) => {
      for (const number of inView.slice(0, 12)) {
        held.server.coresCached.delete(number);
      }
      controller.prepareVisible(inView.slice(0, 8));
      await held.advance(0);
      // GitHub reads the rows' metadata for CORE_MS from here.
      return held.now() + CORE_MS;
    });
    assert.equal(facts.pendingThenMetadata.sentWhile, 0, "no files ask while the rows breathe");
    assert.equal(facts.pendingThenMetadata.sentAfter, 1, "the files ask goes once they settle");
    facts.pendingThenDeferred = await waiting(async (held) => {
      held.server.belowFloor = true;
      return held.now() + 20_000;
    });
    assert.deepEqual(facts.pendingThenDeferred, { sentWhile: 0, sentAfter: 0 });
  },

  // ── The comparisons a reader opens next are warmed ───────────
  // A pull request opened from the list names itself and its neighbours in the list to the
  // page's comparison warmer (comparison-prefetch.js): itself first, so its page joins a warm
  // of it already on its way. A row the pointer or focus rests on comes next, the two newest
  // rests ahead of the neighbours. Once the stacks are known, the open pull request's
  // neighbours in its stack follow the rests, base side last: the members a Control-N or
  // Control-P reaches. A panel hidden, parked, or offline asks for nothing, which empties the
  // warmer's queue, and a hidden one names nothing more, unless it reads ahead: then it
  // names its landing and a picked pull request.
  async comparisons({ panel, inView }, facts) {
    const { createStackIndex } = await import(
      pathToFileURL(path.join(root, "src/metabrowser/builtin_plugins/github/pull-stacks.js")).href
    ).then(withOperationalRequests);
    const seen = rig();
    const controller = panel.createPullsController(seen.deps, { filter: "open" });
    await controller.start({ shown: true });
    await seen.advance(0);
    const opened = inView[3];
    controller.activate(opened);
    await seen.advance(panel.OPEN_WAIT_MS);
    facts.warmOnOpen = { opened, named: seen.warmAsks.at(-1) };
    assert.deepEqual(facts.warmOnOpen.named, [opened, inView[2], inView[4]]);
    controller.peek(inView[8]);
    controller.peek(inView[9]);
    await seen.advance(0);
    facts.warmOnRest = seen.warmAsks.at(-1);
    assert.deepEqual(facts.warmOnRest, [opened, inView[9], inView[8], inView[2], inView[4]]);
    const stack = [inView[12], opened, inView[15]];
    controller.setStacks(
      createStackIndex({
        source: panelAnswer.source,
        reader: panelAnswer.reader,
        reason: null,
        fresh_for_s: 60,
        refreshing: false,
        stacks: [{ number: 286, pulls: stack }],
      }),
    );
    await seen.advance(0);
    facts.warmWithStack = { stack, named: seen.warmAsks.at(-1) };
    assert.deepEqual(facts.warmWithStack.named.slice(0, 5), [
      opened,
      inView[9],
      inView[8],
      inView[15],
      inView[12],
    ]);
    // Hidden or parked, the panel empties the warmer's queue with an empty ask, and a hidden
    // one names nothing more. Going offline preserves local comparison warming.
    const stops = {};
    for (const [why, stop] of [
      ["hidden", () => controller.setShown(false)],
      ["parked", () => controller.pause()],
      ["offline", () => controller.onOffline()],
    ]) {
      const before = seen.warmAsks.length;
      stop();
      if (why === "hidden") {
        controller.peek(inView[10]);
      }
      await seen.advance(0);
      stops[why] = seen.warmAsks.slice(before);
    }
    facts.warmStops = stops;
    assert.deepEqual(facts.warmStops, { hidden: [[]], parked: [[]], offline: [] });
    controller.dispose();
    // A tab hidden but reading ahead warms the top PRs (`PREFETCH_TOP_ROWS`), starting with
    // its landing, and puts a pull request picked in Quick Search first.
    const ahead = rig();
    const hidden = panel.createPullsController(ahead.deps, { filter: "open" });
    await hidden.start({ refreshAhead: true });
    await ahead.advance(0);
    const landing = hidden.topPull();
    const topHidden = inView.slice(0, panel.PREFETCH_TOP_ROWS);
    facts.warmHidden = { landing, named: ahead.warmAsks.at(-1) ?? null };
    assert.equal(facts.warmHidden.named[0], landing);
    assert.deepEqual(facts.warmHidden.named, topHidden);
    hidden.pick(inView[5]);
    await ahead.advance(0);
    facts.warmHiddenPicked = ahead.warmAsks.at(-1);
    assert.deepEqual(facts.warmHiddenPicked, [inView[5], ...topHidden]);
    hidden.dispose();
  },

  // ── A metadata admission still unanswered counts as reader work ──
  // The rows in view lack their metadata; the server starts reading it from GitHub, but its
  // answer that says so is held. Neither a rested row's ask nor the rows' own dwell sends
  // files meanwhile; once the answer is in and the read settles, they are asked for.
  async admission({ panel, inView }, facts) {
    const slow = rig({ coldCores: true });
    const controller = panel.createPullsController(slow.deps, { filter: "open" });
    await controller.start({ shown: true });
    await slow.advance(0);
    const from = slow.now();
    const mark = slow.mark();
    slow.server.holdCores = true;
    controller.prepareVisible(inView.slice(0, 8));
    controller.peek(inView[2]);
    await slow.advance(panel.FILES_DWELL_MS + 1000);
    assert.equal(slow.server.heldCores.length, 1, "the admission's answer is held");
    facts.admissionHeld = { asks: slow.asks(mark).length };
    await slow.releaseCores();
    await slow.advance(2 * CORE_MS);
    const first = slow.asks(mark)[0];
    facts.admissionAnswered = {
      askedAfterMs: first === undefined ? null : first.at - from,
      first: first?.files[0] ?? null,
    };
    assert.deepEqual(facts.admissionHeld, { asks: 0 });
    assert(first !== undefined, "the files are asked for once the read settles");
    assert(facts.admissionAnswered.askedAfterMs >= CORE_MS);
    assert.equal(facts.admissionAnswered.first, inView[2]);
    controller.dispose();
  },
};

(async () => {
  const panel = await import(
    pathToFileURL(path.join(root, "src/metabrowser/builtin_plugins/github/pulls-panel.js")).href
  ).then(withOperationalRequests);
  const tree = await import(
    pathToFileURL(path.join(root, "src/metabrowser/builtin_plugins/github/pull-files-tree.js")).href
  ).then(withOperationalRequests);
  const numbers = rows.map((row) => row.number);
  // A list pane of twenty rows: the rows in view, top first.
  const context = { panel, tree, numbers, inView: numbers.slice(0, 20) };
  const only = process.argv[2];
  if (only !== undefined && !(only in stories)) {
    throw new Error(`no story ${only}: ${Object.keys(stories).join(", ")}`);
  }
  const facts = {};
  for (const [name, story] of Object.entries(stories)) {
    if (only === undefined || only === name) {
      await story(context, facts);
    }
  }
  console.log(JSON.stringify(facts, null, 2));
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
