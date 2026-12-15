const { withOperationalRequests } = require("./operational-requests-fixture.js");
// Browserless session: a pull request's changed files as a tree, through the production code.
//
// Every answer here is one the route gave while a fake gh replayed full-size pages of changed
// files, recorded in tests/fixtures/github-pull-files-responses.json by
// tests/test_github_pull_files_tree_session.py, which fails when the recording drifts. A list
// filling was read between its pages, as a tree polling while it fills reads it.
//
// builtin_plugins/github/pull-files-tree.js loads whole, over the shell's changed-files tree
// (static/changed-files-tree.js), which it shares with a diff's Diff summary, and pulls-panel.js
// for the words a failed refresh is given. Each story prints what the tree would show: the
// window it asks for next, the count, the state, and its visible rows, a folder as "v" open or
// ">" closed with the files under it and their line counts rolled up, a file as its change
// badge, its name, and its line counts. A long run of files in one folder is shown by its ends.

const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

const repoRoot = path.resolve(__dirname, "../..");
const recorded = JSON.parse(
  fs.readFileSync(path.join(repoRoot, "tests/fixtures/github-pull-files-responses.json"), "utf8"),
);
// The recording holds each row as one line of JSON.
for (const envelope of Object.values(recorded)) {
  envelope.rows = envelope.rows.map((row) => JSON.parse(row));
}
const treePath = path.join(repoRoot, "src/metabrowser/builtin_plugins/github/pull-files-tree.js");
// The shared tree, as the `changed-files-tree` bundle installs it.
const shared = require("./changed-files-tree-fixture.js").changedFilesTree();
// Open every folder up to this many files. The panel's measured threshold is the next step's;
// here one list is under the first and over the second.
const LARGE = 300;
const AUTO_EXPAND_FILES = 150;

/** A path with every character outside printable ASCII spelled as its code point. */
function escaped(text) {
  return [...text]
    .map((ch) =>
      /^[\x20-\x7e]$/.test(ch)
        ? ch
        : `<U+${ch.codePointAt(0).toString(16).toUpperCase().padStart(4, "0")}>`,
    )
    .join("");
}

function line(row) {
  const indent = "  ".repeat(row.depth);
  // Its counts as its row writes them (`changeStats`), a total of zero left out (mb-ox6a).
  const stats = shared.changeStats(row, String);
  const counts = stats === null ? "" : ` ${stats.text}`;
  if (row.kind === "folder") {
    const unknown = row.unknown > 0 ? `, ${row.unknown} without counts` : "";
    return `${indent}${row.expanded ? "v" : ">"} ${row.name}/ (${row.files}${unknown})${counts}`;
  }
  const from = row.previousName === null ? "" : ` (from ${row.previousName})`;
  return `${indent}${row.badge} ${row.name}${from}${counts}${row.current ? "  <- current" : ""}`;
}

/** Visible rows as lines, a run of more than six files at one depth shown by its ends. */
function show(rows) {
  const lines = [];
  let index = 0;
  while (index < rows.length) {
    let end = index;
    while (
      end < rows.length &&
      rows[end].kind === "file" &&
      rows[end].depth === rows[index].depth &&
      !rows[end].current
    ) {
      end += 1;
    }
    if (end - index > 6) {
      lines.push(...rows.slice(index, index + 3).map(line));
      lines.push(`${"  ".repeat(rows[index].depth)}… ${end - index - 5} more`);
      lines.push(...rows.slice(end - 2, end).map(line));
      index = end;
    } else {
      lines.push(line(rows[index]));
      index += 1;
    }
  }
  return lines;
}

async function main() {
  const tree = await import(pathToFileURL(treePath).href).then(withOperationalRequests);
  const formatTime = (iso) => iso;
  const describe = (envelope) => {
    const model = tree.describeFileList(envelope, (count) => count.toLocaleString("en-US"));
    const failure = tree.fileListFailure(envelope, formatTime, (count) =>
      count.toLocaleString("en-US"),
    );
    return { ...model, failure: model.failure?.outcome ?? null, says: failure?.text ?? null };
  };
  const stories = {};

  // A first list fills page by page; the tree asks only for the rows it does not hold.
  const holder = tree.holdFileList(106);
  let expansion = null;
  const fill = [];
  for (const name of ["absent", "filling 0", "filling 1", "filling 2", "filled"]) {
    const asked = holder.query();
    const envelope = recorded[name];
    const changed = holder.accept(envelope);
    const built = shared.buildFileTree(holder.rows());
    // How folders start is decided once, when the first rows arrive, by the list's own count.
    if (expansion === null && built.files > 0) {
      expansion = tree.initialExpansion(envelope, LARGE);
    }
    const rows = shared.visibleRows(built, expansion ?? tree.initialExpansion(envelope, LARGE));
    fill.push({
      answer: name,
      asked,
      window: `offset ${envelope.offset}, ${envelope.rows.length} rows`,
      changed,
      ...describe(envelope),
      rows: show(rows),
    });
  }
  stories["a list fills page by page"] = fill;
  const replacement = tree.holdFileList(106);
  replacement.accept(recorded["same second before"]);
  const atOldEnd = replacement.query();
  if (replacement.accept(recorded["same second continuation"])) {
    throw Error("a replacement continuation must not append");
  }
  const restart = replacement.query();
  if (restart !== "number=106&offset=0" || replacement.rows()[0].path !== "before.js") {
    throw Error("a same-second replacement must restart at zero while retaining the old rows");
  }
  replacement.accept(recorded["same second after"]);
  if (replacement.rows()[0].path !== "after.js" || replacement.rows().length !== 1) {
    throw Error("the replacement's first window must replace the old rows");
  }
  for (const owner of [{ source: "https://github.com/other/repo" }, { reader: "gh:other" }]) {
    const owned = tree.holdFileList(106);
    owned.accept(recorded["filling 1"]);
    if (
      owned.accept({ ...recorded["filling 2"], ...owner }) ||
      owned.query() !== "number=106&offset=0"
    ) {
      throw Error("different source or reader rows must not join the held list");
    }
  }
  stories["same-second equally sized refreshes replace the held list"] = {
    atOldEnd,
    restart,
    rows: replacement.rows().map((row) => row.path),
  };
  const sameRead = tree.holdFileList(106);
  sameRead.accept(recorded["filling 1"]);
  if (
    !sameRead.accept({ ...recorded["filling 2"], fetched_at: "2026-09-17T12:30:00Z" }) ||
    sameRead.rows().length !== 200
  ) {
    throw Error("timestamps must not split the same progressive generation");
  }
  const rowExpansion = tree.createRowExpansion();
  const expandedRows = [rowExpansion.shown(7, "a.py"), rowExpansion.shown(8, "b.py")];
  rowExpansion.expand(8);
  expandedRows.push(rowExpansion.shown(9, "c.py"));
  if (!rowExpansion.isExpanded(8)) {
    throw Error("a reader's expansion must survive page replacement");
  }
  stories["only file-address expansions close when the page moves"] = expandedRows;
  const routes = tree.createRowExpansion();
  routes.shown(7, "a.py");
  routes.shown(7, null);
  if (!routes.isExpanded(7)) {
    throw Error("returning to the same PR preview preserves disclosure");
  }
  routes.collapse(7);
  routes.shown(7, "a.py");
  routes.collapse(7);
  if (routes.shown(7, "a.py").expand.length !== 0) {
    throw Error("a repeated file notification must respect manual collapse");
  }
  if (routes.shown(7, "b.py").expand[0] !== 7) {
    throw Error("a different file address must reveal its collapsed owner");
  }
  routes.expand(7);
  if (routes.shown(8, "c.py").collapse.length !== 0 || !routes.isExpanded(7)) {
    throw Error("reader-owned expansion survives navigation to another PR");
  }

  stories["a long tree draws only its viewport and overscan"] = [0, 12000, 200000].map((top) =>
    shared.windowRange({
      count: 4539,
      rowHeight: 24,
      viewTop: top,
      viewBottom: top + 700,
      listTop: 0,
      overscan: 40,
    }),
  );
  const whole = shared.buildFileTree(holder.rows());

  // The chain a reader closes stays closed for every folder in it.
  const chain = shared.visibleRows(whole, expansion).find((row) => row.name === "src/app");
  const closed = shared.toggleFolder(expansion, chain);
  const reopened = shared.toggleFolder(closed, { ...chain, expanded: false });
  stories["a chain row toggles as one"] = {
    closed: show(shared.visibleRows(whole, closed)),
    reopened: show(shared.visibleRows(whole, reopened)).slice(0, 8),
  };

  // Past the threshold, only the top level shows, from the first page on, since GitHub's Link
  // said three pages; the page's file is revealed and current.
  const top = tree.initialExpansion(recorded["filling 1"], AUTO_EXPAND_FILES);
  const shown = "weird/bell\u0007name.txt";
  stories["past the threshold only the top level shows"] = show(shared.visibleRows(whole, top));
  stories["the file a page shows is revealed and current"] = show(
    shared.visibleRows(whole, shared.revealPath(top, shown), { current: shown }),
  );
  stories["a name is the server's display, and its path the identity"] = shared
    .visibleRows(whole, shared.revealPath(top, shown))
    .filter((row) => row.kind === "file" && row.path.startsWith("weird/"))
    .map((row) => ({
      path: escaped(row.path),
      name: row.name,
      badge: row.badge,
      label: row.statusLabel,
    }));

  // Other lists, and each way a refresh can end.
  const local = recorded.comparison;
  const localHolder = tree.holdFileList(local.number);
  localHolder.accept(local);
  const changedBase = {
    ...local,
    base: local.base === "b".repeat(40) ? "c".repeat(40) : "b".repeat(40),
    offset: local.rows.length,
    rows: [],
  };
  if (localHolder.accept(changedBase)) {
    throw Error("rows from a different local base must not append");
  }
  if (!localHolder.query().endsWith("offset=0")) {
    throw Error("a changed local base must restart the window");
  }
  stories["an unchanged head with a different local base starts again at zero"] =
    localHolder.query();
  stories["a list from the local comparison"] = {
    ...describe(local),
    rows: show(
      shared.visibleRows(shared.buildFileTree(local.rows), tree.initialExpansion(local, 150)),
    ),
  };
  stories["GitHub stops at 3,000 files"] = describe(recorded.capped);
  stories["a list asked for and not yet arrived"] = describe(recorded.pending);
  stories["a list that stopped part-way"] = describe(recorded.stopped);
  stories["a list the pull request has changed since"] = describe(recorded.stale);
  // Rows already listed are never covered by progress, and a stale list says nothing of being
  // stale: its refresh, asked for or running, is `refreshing`, which the paint breathes on the
  // names, with no line; the spinner (`loading`) is only for a list with no rows yet.
  const shownRows = shared.visibleRows(whole, tree.initialExpansion(recorded.filled, LARGE));
  const quietStale = { ...recorded.stale, last_refresh: null };
  const shows = (envelope, rows, asking) => {
    const model = tree.describeFileTree(envelope, {
      number: 106,
      expanded: true,
      rows,
      rowsVersion: 1,
      asking,
      error: null,
      formatTime,
      formatCount: (count) => count.toLocaleString("en-US"),
    });
    return {
      line: model.line,
      loading: model.loading,
      refreshing: model.refreshing,
      notice: model.notice?.text ?? null,
    };
  };
  stories["a stale list's rows are never covered by progress"] = {
    "its refresh about to be asked for": shows(quietStale, shownRows, false),
    "its refresh asked for": shows(quietStale, shownRows, true),
    "its refresh running": shows({ ...quietStale, refreshing: true }, shownRows, false),
    "no rows yet, while listing": shows(recorded.pending, [], true),
  };
  stories["a server with no GitHub repository"] = describe(recorded.not_github);
  stories["each way a refresh can fail"] = Object.fromEntries(
    Object.keys(recorded)
      .filter((name) => name.startsWith("failed "))
      .map((name) => [name.slice("failed ".length), describe(recorded[name])]),
  );

  // An answer for another read is not joined to what is held.
  const other = { ...recorded["filling 2"], generation: "f".repeat(32) };
  const restarted = tree.holdFileList(106);
  restarted.accept(recorded["filling 1"]);
  const joined = restarted.accept(other);
  stories["an answer for another read starts again at 0"] = {
    joined,
    asked: restarted.query(),
    held: restarted.rows().length,
  };

  // Relations a reviewer can break the model against.
  const listRows = [
    ...recorded["filling 1"].rows,
    ...recorded["filling 2"].rows,
    ...recorded.filled.rows,
  ];
  const nodes = new Map();
  const walk = (folder) => {
    nodes.set(folder.id, folder);
    for (const child of folder.children) {
      if (child.kind === "folder") {
        walk(child);
      }
    }
  };
  walk(whole.root);
  const everything = shared.visibleRows(whole, { all: true, toggled: new Map() });
  const displayOf = new Map(listRows.map((row) => [row.path, row.display.split("/").at(-1)]));
  const invariants = {
    "filled rows are the list's rows":
      JSON.stringify(holder.rows().map((row) => row.path)) ===
        JSON.stringify(listRows.map((row) => row.path)) &&
      holder.rows().length === recorded.filled.fetched,
    "no single-child folder is its own row": everything
      .filter((row) => row.kind === "folder")
      .every((row) => {
        const node = nodes.get(row.id);
        return !(node.children.length === 1 && node.children[0].kind === "folder");
      }),
    "each folder counts the files under it": whole.folderIds.every(
      (id) => nodes.get(id).files === listRows.filter((row) => row.path.startsWith(id)).length,
    ),
    "each folder's lines are the sum of its files' lines": whole.folderIds.every((id) => {
      const under = listRows.filter((row) => row.path.startsWith(id));
      const sum = (side) => {
        const known = under.filter((row) => row[side] !== null);
        return known.length === 0 ? null : known.reduce((total, row) => total + row[side], 0);
      };
      const node = nodes.get(id);
      return node.additions === sum("additions") && node.deletions === sum("deletions");
    }),
    "every name is the server's display": everything
      .filter((row) => row.kind === "file")
      .every((row) => row.name === displayOf.get(row.path)),
    "a list for another read starts again at 0":
      !joined && restarted.query() === "number=106&offset=0",
  };
  for (const [name, holds] of Object.entries(invariants)) {
    if (holds !== true) {
      throw new Error(`invariant broken: ${name}`);
    }
  }
  process.stdout.write(
    `${JSON.stringify({ stories, controller: await controllerStory(tree), invariants }, null, 2)}\n`,
  );
}

/** The production controller's network, timers, keys, and address changes without a DOM. */
async function controllerStory(tree) {
  const timers = new Map();
  const reads = [];
  const requests = [];
  const jumps = [];
  // Each jump says whether a walk will settle there, and a cancelled walk says so.
  const settling = [];
  let cancelled = 0;
  // Paths the route cannot encode, as `tab.fileHref` answers null for them.
  const unroutable = new Set();
  const opens = [];
  let model = null;
  let nextTimer = 0;
  let visible = true;
  const controller = tree.createFileTreeController(
    {
      request: async (method, route, options) => {
        requests.push(
          `${method} ${route}${options.body ? ` ${JSON.stringify(options.body)}` : ""}`,
        );
        if (method === "POST") {
          return { status: 202, etag: null, body: { files: recorded["filling 0"] } };
        }
        const answer = reads.shift();
        if (answer === "failure") {
          throw Error("connection failed");
        }
        if (answer === undefined) {
          throw Error("no read scripted");
        }
        return { status: 200, etag: null, body: recorded[answer] };
      },
      schedule: (callback, delay) => {
        const key = ++nextTimer;
        timers.set(key, { callback, delay });
        return key;
      },
      cancel: (key) => timers.delete(key),
      now: () => Date.parse("2026-09-17T12:00:30Z"),
      isVisible: () => visible,
      formatTime: (iso) => iso,
      formatCount: (count) => count.toLocaleString("en-US"),
      render: (next) => {
        model = next;
      },
      markAnchor() {},
      markCurrent() {},
      markMuted() {},
      page: () => ({
        fileForPath: () => ({ kind: "file" }),
        showFile: (path, how) => {
          jumps.push(path);
          settling.push(how?.settling === true);
          return { kind: "jumped" };
        },
        walkCancelled: () => {
          cancelled += 1;
        },
      }),
      open: (route) => opens.push(route),
      routable: (path) => !unroutable.has(path),
      leave() {},
      tree: shared,
    },
    { number: 106, autoExpandFiles: 300 },
  );
  const settle = async () => {
    for (let at = 0; at < 10; at += 1) {
      await new Promise((resolve) => setImmediate(resolve));
    }
  };
  const fire = async (delay) => {
    const entry = [...timers].find(([, timer]) => timer.delay === delay);
    if (entry === undefined) {
      throw Error(`no timer at ${delay}`);
    }
    timers.delete(entry[0]);
    entry[1].callback();
    await settle();
  };
  const story = [];
  const look = (step) =>
    story.push({
      step,
      requests: requests.splice(0),
      held: controller.snapshot().held,
      current: controller.current(),
      notice: model.notice?.text ?? null,
      timers: [...timers.values()].map((timer) => timer.delay),
    });
  reads.push("failure");
  controller.expand();
  await settle();
  if (model.notice?.action !== "retry") {
    throw Error("a failed read needs Retry");
  }
  look("a failed first read offers Retry and keeps reading");
  reads.push("absent");
  await controller.retry();
  if (requests.filter((line) => line.startsWith("POST")).length !== 1) {
    throw Error("an expanded tree with a missing cache must ask exactly once");
  }
  if (!model.loading || model.notice !== null) {
    throw Error("an expanded tree lists automatically while showing progress");
  }
  look("Retry reads the cache and automatically lists missing files");
  for (const name of ["filling 1", "filling 2", "filled"]) {
    reads.push(name);
    await fire(tree.FILES_POLL_MS);
    look(name);
  }
  const file = model.rows.find((row) => row.kind === "file");
  controller.focused(file.id);
  const beforeWalk = requests.length;
  for (let at = 0; at < 8; at += 1) {
    controller.move(1, { repeat: true });
  }
  if (requests.length !== beforeWalk || opens.length !== 0) {
    throw Error("a held key moved the address or read");
  }
  controller.released();
  if (opens.length !== 1 || !opens[0].replace || !opens[0].jumped) {
    throw Error("a key's stop must replace one entry");
  }
  if (settling.length === 0 || settling.some((will) => !will) || cancelled !== 0) {
    throw Error("a walk's jumps will settle, and its stop cancels nothing");
  }
  story.push({
    step: "held keys jump every file but replace history once on release",
    jumps: jumps.length,
    opens: opens.splice(0),
  });
  controller.activateAnchor();
  if (opens.length !== 1 || opens[0].replace) {
    throw Error("Enter must push the file's address");
  }
  story.push({ step: "Enter pushes the focused file", opens: opens.splice(0) });
  const shown = "weird/bell\u0007name.txt";
  controller.followCurrent(shown);
  if (controller.current() !== shown || !model.rows.some((row) => row.id === shown)) {
    throw Error("a scrolled file must be revealed");
  }
  look("a file reported by the page is revealed without moving its address");
  const pairAt = model.rows.findIndex(
    (row, at) => row.kind === "file" && model.rows[at + 1]?.kind === "file",
  );
  const startWalk = () => {
    controller.focused(model.rows[pairAt].id);
    controller.move(1, { repeat: true });
    if (controller.snapshot().walking === null) {
      throw Error("the probe needs a pending file walk");
    }
  };
  startWalk();
  const target = controller.snapshot().walking;
  controller.followCurrent(target);
  controller.released();
  if (opens.length !== 1 || opens[0].file !== target) {
    throw Error("scroll feedback cancelled the active walk");
  }
  story.push({
    step: "the walk's own scroll report does not cancel its final address",
    opens: opens.splice(0),
  });
  startWalk();
  controller.setCurrent(shown);
  controller.released();
  if (controller.snapshot().walking !== null || opens.length !== 0) {
    throw Error("a later route must cancel the old walk");
  }
  if (cancelled !== 1) {
    throw Error("a cancelled walk must tell the page it will not settle");
  }
  look("a later route cancels a pending file walk");
  startWalk();
  controller.setShown(false);
  controller.released();
  if (controller.snapshot().walking !== null || opens.length !== 0) {
    throw Error("a hidden panel must cancel the old walk");
  }
  if (cancelled !== 2) {
    throw Error("hiding the panel must tell the page the walk will not settle");
  }
  startWalk();
  controller.activateAnchor();
  if (cancelled !== 2 || opens.length !== 1) {
    throw Error("Enter during a walk opens the file, which the page then owns");
  }
  opens.length = 0;
  look("hiding the panel cancels a pending file walk");
  controller.collapse();
  if (timers.size !== 0) {
    throw Error("a collapsed tree must stop polling");
  }
  visible = false;
  controller.onVisibilityChange();
  look("a closed or hidden tree has no timer");
  // A walk's other endings tell the page too: the page hidden, the tree collapsed, and the
  // tree disposed. A walk onto a file the route cannot encode claims no settling at all,
  // since no address will confirm it.
  const walkOn = () => {
    const at = model.rows.findIndex(
      (row, index) => row.kind === "file" && model.rows[index + 1]?.kind === "file",
    );
    controller.focused(model.rows[at].id);
    controller.move(1, { repeat: true });
    if (controller.snapshot().walking === null) {
      throw Error("the probe needs a pending file walk");
    }
    return model.rows[at + 1].path;
  };
  visible = true;
  controller.setShown(true);
  reads.push("filled");
  controller.expand();
  await settle();
  walkOn();
  visible = false;
  controller.onVisibilityChange();
  if (cancelled !== 3) {
    throw Error("a hidden page must tell the page the walk will not settle");
  }
  visible = true;
  reads.push("filled");
  controller.onVisibilityChange();
  await settle();
  walkOn();
  controller.collapse();
  if (cancelled !== 4) {
    throw Error("collapsing the tree must tell the page the walk will not settle");
  }
  reads.push("filled");
  controller.expand();
  await settle();
  const at = model.rows.findIndex(
    (row, index) => row.kind === "file" && model.rows[index + 1]?.kind === "file",
  );
  unroutable.add(model.rows[at + 1].path);
  settling.length = 0;
  walkOn();
  if (settling.at(-1) !== false) {
    throw Error("a walk onto a file the route cannot encode must claim no settling");
  }
  unroutable.clear();
  walkOn();
  controller.dispose();
  if (cancelled !== 5) {
    throw Error("disposing the tree must tell the page the walk will not settle");
  }
  await d4ReadRevisionRegressions(tree);
  return story;
}

/**
 * D4 regressions: accepted-read revision per visit prevents a delayed POST 202
 * acknowledgment from erasing a newer GET snapshot or its read error, while normal
 * POST-before-GET and genuinely empty current lists still apply cleanly.
 */
async function d4ReadRevisionRegressions(tree) {
  const row = (path) => ({
    path,
    previous_path: null,
    status: "modified",
    additions: 1,
    deletions: 0,
    display: path,
    previous_display: null,
  });
  const baseEnvelope = (overrides = {}) => ({
    ...recorded.absent,
    rows: [],
    ...overrides,
  });
  const settleLocal = async () => {
    for (let i = 0; i < 10; i += 1) {
      await new Promise((resolve) => setImmediate(resolve));
    }
  };

  // Case 1: Absent GET triggers POST refresh; POST 202 (with listed_from: null) is delayed
  // until AFTER a 1 s GET poll draws 4 tree rows. Then the next GET fails.
  // The delayed 202 must settle asking=false without erasing the 4 rows, and the failed
  // next GET must keep the 4 rows visible alongside its error.
  {
    const timers = new Map();
    let timerId = 0;
    let clock = 0;
    let lastModel = null;
    let resolveDelayedPost = null;
    const fourRows = [row("a.py"), row("b.py"), row("c.py"), row("d.py")];
    const getQueue = [
      { status: 200, etag: null, body: baseEnvelope({ listed_from: null, state: "absent" }) },
      {
        status: 200,
        etag: null,
        body: baseEnvelope({
          listed_from: "github",
          generation: "d4-gen-1",
          state: "current",
          fetched: 4,
          complete: true,
          offset: 0,
          limit: 3000,
          rows: fourRows,
        }),
      },
      { status: 500, etag: null, body: null },
    ];
    const ctrl = tree.createFileTreeController(
      {
        tree: shared,
        request: async (method) => {
          if (method === "POST") {
            return new Promise((resolve) => {
              resolveDelayedPost = resolve;
            });
          }
          return getQueue.shift() ?? { status: 500, etag: null, body: null };
        },
        schedule: (cb, ms) => {
          const id = ++timerId;
          timers.set(id, { cb, at: clock + ms });
          return id;
        },
        cancel: (id) => timers.delete(id),
        now: () => clock,
        isVisible: () => true,
        render: (next) => {
          lastModel = next;
        },
        open: () => {},
        page: () => null,
        markAnchor: () => {},
        markCurrent: () => {},
        markMuted: () => {},
        leave: () => {},
        formatTime: () => "12:00",
        formatCount: (n) => String(n),
      },
      { number: 7, autoExpandFiles: 10 },
    );
    ctrl.setShown(true);
    ctrl.expand();
    await settleLocal();
    if (typeof resolveDelayedPost !== "function") {
      throw Error("D4 case 1: absent GET must start POST refresh");
    }
    if (!lastModel.loading) {
      throw Error("D4 case 1: absent tree with POST refresh in flight should show loading");
    }
    // 1 s GET poll returns 4 rows before the older POST 202 arrives.
    const nextTimer = [...timers.entries()][0];
    timers.delete(nextTimer[0]);
    clock = nextTimer[1].at;
    nextTimer[1].cb();
    await settleLocal();
    if (lastModel.rows.length !== 4) {
      throw Error(`D4 case 1: expected 4 rows after GET, got ${lastModel.rows.length}`);
    }
    // At 1.5 s the older POST 202 with listed_from: null resolves.
    clock += 500;
    resolveDelayedPost({
      status: 202,
      etag: null,
      body: { files: baseEnvelope({ listed_from: null, state: "pending", refreshing: true }) },
    });
    await settleLocal();
    if (lastModel.loading) {
      throw Error("D4 case 1: delayed POST 202 must not revert populated rows to loading");
    }
    if (lastModel.rows.length !== 4) {
      throw Error(`D4 case 1: delayed POST 202 erased newer GET rows (${lastModel.rows.length})`);
    }
    // Next GET fails: 4 rows must remain visible alongside the read error notice.
    const failTimer = [...timers.entries()][0];
    timers.delete(failTimer[0]);
    clock = failTimer[1].at;
    failTimer[1].cb();
    await settleLocal();
    if (lastModel.rows.length !== 4) {
      throw Error(
        `D4 case 1: failed GET after delayed 202 must keep 4 rows visible (${lastModel.rows.length})`,
      );
    }
    if (!lastModel.notice) {
      throw Error("D4 case 1: failed GET must surface read error notice");
    }
    ctrl.dispose();
  }

  // Case 2: Normal POST 202 arriving before GET updates envelope, then GET populates rows.
  // Case 3: A genuinely empty current file list (listed_from !== null, total: 0, complete: true)
  // clears prior rows and settles empty cleanly.
  {
    const timers = new Map();
    let timerId = 0;
    let clock = 0;
    let lastModel = null;
    const getQueue = [
      { status: 200, etag: null, body: baseEnvelope({ listed_from: null, state: "absent" }) },
      {
        status: 200,
        etag: null,
        body: baseEnvelope({
          listed_from: "github",
          generation: "d4-gen-2",
          state: "current",
          fetched: 2,
          complete: true,
          offset: 0,
          limit: 3000,
          rows: [row("x.py"), row("y.py")],
        }),
      },
      {
        status: 200,
        etag: null,
        body: baseEnvelope({
          listed_from: "github",
          generation: "d4-gen-3",
          state: "current",
          fetched: 0,
          complete: true,
          offset: 0,
          limit: 3000,
          rows: [],
        }),
      },
    ];
    const ctrl = tree.createFileTreeController(
      {
        tree: shared,
        request: async (method) => {
          if (method === "POST") {
            return {
              status: 202,
              etag: null,
              body: {
                files: baseEnvelope({ listed_from: null, state: "pending", refreshing: true }),
              },
            };
          }
          return getQueue.shift() ?? { status: 500, etag: null, body: null };
        },
        schedule: (cb, ms) => {
          const id = ++timerId;
          timers.set(id, { cb, at: clock + ms });
          return id;
        },
        cancel: (id) => timers.delete(id),
        now: () => clock,
        isVisible: () => true,
        render: (next) => {
          lastModel = next;
        },
        open: () => {},
        page: () => null,
        markAnchor: () => {},
        markCurrent: () => {},
        markMuted: () => {},
        leave: () => {},
        formatTime: () => "12:00",
        formatCount: (n) => String(n),
      },
      { number: 7, autoExpandFiles: 10 },
    );
    ctrl.setShown(true);
    ctrl.expand();
    await settleLocal();
    if (!lastModel.loading || lastModel.rows.length !== 0) {
      throw Error("D4 case 2: normal 202 before GET should show pending loading with 0 rows");
    }
    const poll1 = [...timers.entries()][0];
    timers.delete(poll1[0]);
    clock = poll1[1].at;
    poll1[1].cb();
    await settleLocal();
    if (lastModel.rows.length !== 2) {
      throw Error(`D4 case 2: GET after 202 should load 2 rows, got ${lastModel.rows.length}`);
    }
    const poll2 = [...timers.entries()][0];
    timers.delete(poll2[0]);
    clock = poll2[1].at;
    poll2[1].cb();
    await settleLocal();
    if (lastModel.rows.length !== 0 || lastModel.notice !== null) {
      throw Error("D4 case 3: genuinely empty current list must clear rows cleanly without notice");
    }
    ctrl.dispose();
  }

  // A3: Failed GET reads must advance readRevision so a delayed POST failure or 202
  // (listed_from: null) cannot overwrite a newer read error or erase held rows.
  for (const mode of ["post-error", "post-202-absent"]) {
    const timers = new Map();
    let timerId = 0;
    let clock = 0;
    let lastModel = null;
    let releasePost = null;
    const seenMethods = [];
    const initialEnvelope =
      mode === "post-error"
        ? baseEnvelope({ listed_from: null, state: "absent" })
        : baseEnvelope({
            listed_from: "github",
            generation: "a3-gen-1",
            state: "stale",
            fetched: 4,
            complete: true,
            offset: 0,
            limit: 3000,
            rows: [row("a.py"), row("b.py"), row("c.py"), row("d.py")],
          });
    let getCount = 0;
    const ctrl = tree.createFileTreeController(
      {
        tree: shared,
        request: (method) => {
          seenMethods.push(method);
          if (method === "POST") {
            return new Promise((resolve) => {
              releasePost = () =>
                resolve(
                  mode === "post-error"
                    ? { status: 503, etag: null, body: null }
                    : {
                        status: 202,
                        etag: null,
                        body: {
                          files: baseEnvelope({
                            listed_from: null,
                            state: "pending",
                            refreshing: true,
                          }),
                        },
                      },
                );
            });
          }
          getCount += 1;
          if (getCount === 1) {
            return Promise.resolve({ status: 200, etag: null, body: initialEnvelope });
          }
          return Promise.resolve({ status: 500, etag: null, body: null });
        },
        schedule: (cb, ms) => {
          const id = ++timerId;
          timers.set(id, { cb, at: clock + ms });
          return id;
        },
        cancel: (id) => timers.delete(id),
        now: () => clock,
        isVisible: () => true,
        render: (next) => {
          lastModel = next;
        },
        open: () => {},
        page: () => null,
        markAnchor: () => {},
        markCurrent: () => {},
        markMuted: () => {},
        leave: () => {},
        formatTime: () => "12:00",
        formatCount: (n) => String(n),
      },
      { number: 7, autoExpandFiles: 10 },
    );
    ctrl.setShown(true);
    ctrl.expand();
    await settleLocal();
    const pollFail = [...timers.entries()][0];
    timers.delete(pollFail[0]);
    clock = pollFail[1].at;
    pollFail[1].cb();
    await settleLocal();
    // Newer GET failed with 500; now resolve older POST.
    releasePost();
    await settleLocal();
    if (mode === "post-202-absent" && lastModel.rows.length !== 4) {
      throw Error(`A3 (${mode}): delayed POST 202 erased rows (${lastModel.rows.length})`);
    }
    seenMethods.length = 0;
    ctrl.retry();
    await settleLocal();
    if (seenMethods[0] !== "GET") {
      throw Error(`A3 (${mode}): Retry must repeat GET, got ${seenMethods[0]}`);
    }
    ctrl.dispose();
  }

  // B6: A stale POST rejected by readRevision must not call scheduleNext and cancel
  // poll()'s immediate 0ms list-restart timer.
  {
    const timers = new Map();
    let timerId = 0;
    let clock = 0;
    let releasePost = null;
    let getCount = 0;
    const ctrl = tree.createFileTreeController(
      {
        tree: shared,
        request: (method) => {
          if (method === "POST") {
            return new Promise((resolve) => {
              releasePost = () =>
                resolve({
                  status: 202,
                  etag: null,
                  body: {
                    files: baseEnvelope({
                      listed_from: "github",
                      generation: "b6-gen-1",
                      state: "stale",
                      fetched: 2,
                      complete: false,
                      refreshing: true,
                    }),
                  },
                });
            });
          }
          getCount += 1;
          if (getCount === 1) {
            return Promise.resolve({
              status: 200,
              etag: null,
              body: baseEnvelope({
                listed_from: "github",
                generation: "b6-gen-1",
                state: "stale",
                fetched: 2,
                complete: false,
                offset: 0,
                limit: 1,
                rows: [row("a.py")],
              }),
            });
          }
          // Mid-pagination GET returns a different list identity -> holder restarts at offset=0
          // and poll() schedules an immediate 0ms timer.
          return Promise.resolve({
            status: 200,
            etag: null,
            body: baseEnvelope({
              listed_from: "github",
              generation: "b6-gen-2",
              state: "current",
              fetched: 1,
              complete: true,
              offset: 1,
              limit: 1,
              rows: [row("b.py")],
            }),
          });
        },
        schedule: (cb, ms) => {
          const id = ++timerId;
          timers.set(id, { cb, ms, at: clock + ms });
          return id;
        },
        cancel: (id) => timers.delete(id),
        now: () => clock,
        isVisible: () => true,
        render: () => {},
        open: () => {},
        page: () => null,
        markAnchor: () => {},
        markCurrent: () => {},
        markMuted: () => {},
        leave: () => {},
        formatTime: () => "12:00",
        formatCount: (n) => String(n),
      },
      { number: 7, autoExpandFiles: 10 },
    );
    ctrl.setShown(true);
    ctrl.expand();
    await settleLocal();
    const page2 = [...timers.entries()][0];
    timers.delete(page2[0]);
    clock = page2[1].at;
    page2[1].cb();
    await settleLocal();
    const delaysBefore = [...timers.values()].map((t) => t.ms);
    if (delaysBefore.length !== 1 || delaysBefore[0] !== 0) {
      throw Error(
        `B6 setup: expected immediate 0ms restart timer, got ${JSON.stringify(delaysBefore)}`,
      );
    }
    releasePost();
    await settleLocal();
    const delaysAfter = [...timers.values()].map((t) => t.ms);
    if (delaysAfter.length !== 1 || delaysAfter[0] !== 0) {
      throw Error(
        `B6: stale POST must not replace 0ms restart timer, got ${JSON.stringify(delaysAfter)}`,
      );
    }
    ctrl.dispose();
  }
}

main().catch((error) => {
  process.stderr.write(`${error.stack}\n`);
  process.exit(1);
});
