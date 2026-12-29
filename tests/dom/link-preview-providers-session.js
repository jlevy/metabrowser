// Browserless session for what a link card says of each kind of page, and what a rest on
// the link starts loading (static/link-preview-providers.js).
//
// The exact production module runs whole, with the exact modules it reads: the Commits
// panel (static/git-panel.js, over the graph and history window it needs to evaluate), whose
// commit summary and prefetch it calls; the shared formatters, whose age a commit's card
// tells; and the GitPath codec, which spells a pin's paths. The card's registry is a stand-in that keeps what each provider
// registers, as static/link-previews.js keeps it, and the session calls each as the card
// does once the pointer rests on a link. Every read replays the server's own answer:
// tests/fixtures/link-preview-providers-responses.json, which
// tests/test_link_preview_providers_session.py records from the real routes, and the stacks
// snapshot the Pulls tab's session replays (github-stacks-responses.json). The file
// metadata fixtures cover an ordinary file, an unlisted file, and an undated Git blob.
//
// It prints each kind's summary, what its provider said as the pointer arrived (`known`),
// and the reads each rest made, and what each prefetch loaded, then every request in order
// and how many were aborted. The registry keeps no answer, so these show each provider's own
// keeping: what it reuses, for how long, and what it reads again because it failed, was not
// yet known, or went stale.

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const repoRoot = path.resolve(__dirname, "../..");

function assert(condition, message) {
  if (!condition) {
    throw new Error(message);
  }
}
const fixture = (name) =>
  JSON.parse(fs.readFileSync(path.join(repoRoot, "tests/fixtures", name), "utf8"));
const recorded = fixture("link-preview-providers-responses.json");
const stackSnapshots = fixture("github-stacks-responses.json");

// The time ages are told at: six days after the recording's one commit date.
let now = Date.parse("2026-11-26T12:00:00Z");
class SessionDate extends Date {
  static now() {
    return now;
  }
}

/**
 * Every request any module made, in order, and whether its signal aborted it before its
 * answer came: what the page's `fetch_aborts` budget counts. A signal aborted after its
 * answer, as a preparation's is when another replaces it, aborts nothing.
 */
const requests = [];
/** The requests one step made, by the line each is printed as. */
let asked = [];
/** @returns {() => void} what marks the request answered */
function request(method, url, signal) {
  const line = `${method} ${url}`;
  const entry = { line, answered: false, aborted: false };
  requests.push(entry);
  asked.push(line);
  entry.aborted = signal?.aborted === true;
  signal?.addEventListener("abort", () => {
    entry.aborted ||= !entry.answered;
  });
  return () => {
    entry.answered = true;
  };
}

// The addresses whose next read fails, as a read does when the network does: the recording
// is not consulted, and the next read of the same address is.
const failing = new Set();
function failOnce(url) {
  if (failing.delete(url)) {
    throw new TypeError(`Failed to fetch ${url}`);
  }
}

// `GET /api/plugin/<plugin>/<route>`, as `metabrowser.fetchPluginData` asks for it.
const pluginAnswers = new Map([
  ...Object.entries(recorded)
    .filter(
      ([name]) =>
        name.startsWith("pulls?") ||
        name.startsWith("pull?") ||
        name.startsWith("issues?") ||
        name.startsWith("issue?"),
    )
    .map(([name, answer]) => [`/api/plugin/github/${name}`, answer]),
  ...[recorded["commit comparison"], recorded["first commit comparison"]].map((answer) => [
    `/api/plugin/diff/comparison?revision=${answer.revision}`,
    answer,
  ]),
]);
let stacksAnswer = stackSnapshots.shared;
// `GET /api/git/commit/<id>`, as the Commits panel asks for it.
const commitAnswers = new Map(
  [recorded.commit, recorded["first commit"], recorded["commit absent"]].map((answer) => [
    `/api/git/commit/${answer.revision}`,
    answer,
  ]),
);
const fileSizes = new Map([
  ["docs/guide.md", 48],
  ["notes/100%25.md", 64],
  [".github/CONTRIBUTING.md", 96],
  ["build/report.md", 128],
  ["alias.md", 48],
  ["g1-ZG9jcw/g1-Z3VpZGUubWQ", 48],
]);
const modified = Date.parse("2026-11-25T12:00:00Z") / 1000;

const sandbox = {
  console,
  Date: SessionDate,
  // What the Commits panel's teardown touches on a page: no history list, and the window's
  // own listeners.
  HTMLElement: class {},
  Element: class {},
  document: { getElementById: () => null, querySelector: () => null },
  addEventListener() {},
  removeEventListener() {},
  AbortController,
  URL,
  URLSearchParams,
  TextEncoder,
  TextDecoder,
  btoa,
  atob,
  setTimeout,
  clearTimeout,
  async fetch(url, options = {}) {
    const answered = request(options.method ?? "GET", url, options.signal);
    failOnce(url);
    let answer = commitAnswers.get(url);
    if (url.startsWith("/api/file?")) {
      const params = new URL(url, "https://localhost").searchParams;
      assert(params.get("metadata") === "1", `a card requested file content: ${url}`);
      const name = params.get("path");
      const size = fileSizes.get(name);
      answer =
        size === undefined
          ? { status: 404, body: { error: "Not found" } }
          : {
              status: 200,
              body: {
                size,
                ...(name.startsWith("g1-") ? {} : { mtime: modified }),
                ...(["docs/guide.md", "g1-ZG9jcw/g1-Z3VpZGUubWQ"].includes(name)
                  ? { title: "Getting Started" }
                  : {}),
              },
            };
    }
    if (answer === undefined) {
      throw new Error(`no recorded answer for ${url}`);
    }
    const settled = await answer;
    answered();
    return {
      ok: settled.status >= 200 && settled.status < 300,
      status: settled.status,
      headers: { get: () => null },
      json: async () => settled.body,
    };
  },
};
sandbox.window = sandbox;

// What a page holds of its files: the Quick File catalog's snapshot, whole, and the tree's
// folder totals, by each path as the inventory spells it, `%` as `%25` in a folder's. As the
// real catalog does, the stand-in lists only what the walker indexed and the catalog keeps, so
// a served folder's hidden, gitignored, and symlinked files, which a link opens all the same,
// are not in it (tests/dom/link-card-page.js, `SERVED_FILES`, says where each is left out).
const servedFiles = ["README.md", "docs/guide.md", "notes/100%25.md"];
const unlistedFiles = [".github/CONTRIBUTING.md", "build/report.md", "alias.md"];
const catalogOf = (paths) =>
  paths
    .map((file) => ({
      path: file,
      basename: file.slice(file.lastIndexOf("/") + 1),
      logicalExtension: null,
      source: "inventory",
    }))
    .sort((left, right) => (left.path < right.path ? -1 : left.path > right.path ? 1 : 0));
let knownFiles = catalogOf(servedFiles);
const folderTotals = new Map([
  ["", { files: 3, bytes: 112 }],
  ["docs", { files: 1, bytes: 48 }],
]);

/** What each prefetch asked for beyond its reads. */
let assets = [];
let counterparts = [];
let sourceKind = "filesystem";
let repository = { host: "github.com", owner: "octo", name: "demo" };

const mb = {
  async fetchPluginData(plugin, route, params = {}, options = {}) {
    const query = new URLSearchParams(
      Object.entries(params).map(([name, value]) => [name, String(value)]),
    ).toString();
    const url = `/api/plugin/${plugin}/${route}${query ? `?${query}` : ""}`;
    const answered = request("GET", url, options.signal);
    failOnce(url);
    const answer = url === "/api/plugin/github/stacks" ? stacksAnswer : pluginAnswers.get(url);
    if (answer === undefined) {
      throw new Error(`no recorded answer for ${url}`);
    }
    const settled = await answer;
    answered();
    if (settled.status < 200 || settled.status >= 300) {
      throw Object.assign(new Error(`fetchPluginData ${plugin}/${route}: ${settled.status}`), {
        status: settled.status,
        payload: settled.body,
      });
    }
    return settled.body;
  },
  async ensureKindAssets(kind) {
    assets.push(kind);
  },
  async prefetchCounterpart(page) {
    counterparts.push(page);
  },
  get repository() {
    return repository;
  },
  sourceKind: () => sourceKind,
  navigation: {
    href: (target) => `/view/${target.path}`,
  },
  fileCatalog: {
    snapshot: () => ({
      complete: true,
      truncated: false,
      files: knownFiles,
      observedCount: knownFiles.length,
      revision: 1,
      sourceSummary: {},
    }),
  },
  directoryTotals: {
    get(folder) {
      const totals = folderTotals.get(folder);
      return totals === undefined
        ? null
        : {
            path: folder,
            revision: 1,
            state: "complete",
            totalFiles: totals.files,
            totalBytes: totals.bytes,
            unignoredFiles: totals.files,
            unignoredBytes: totals.bytes,
          };
    },
  },
  formatFileCount: (count) => sandbox.MetabrowserFormatters.formatFileCount(count),
};
// The Commits panel reads the SDK from the page, as it does in the shell.
sandbox.metabrowser = mb;

// The card's registry, as static/link-previews.js keeps what each provider registers.
const providers = new Map();
const provided = [];
sandbox.MetabrowserLinkPreviews = {
  provide(kind, provider) {
    provided.push(kind);
    providers.set(kind, provider);
  },
};

vm.createContext(sandbox);
for (const name of [
  "formatters.js",
  "git-path.js",
  "git-graph.js",
  "git-history-window.js",
  "git-panel.js",
  "repository-links.js",
  "link-preview-providers.js",
]) {
  const file = path.join(repoRoot, "src/metabrowser/static", name);
  vm.runInContext(fs.readFileSync(file, "utf8"), sandbox, { filename: file });
}
const panel = sandbox.MetabrowserGitPanel;

const settle = () => new Promise((resolve) => setTimeout(resolve, 0));

/**
 * A rest on a link, as the registry makes one: what its provider holds as the pointer
 * arrives, then its summary once the pointer has rested, and the reads that rest made.
 */
async function rest(subject) {
  asked = [];
  const provider = providers.get(subject.kind);
  const known = provider.known(subject, { mb });
  assert(asked.length === 0, "a provider read something to say what it holds");
  let summary;
  try {
    summary = await provider.summary(subject, { mb });
  } catch (error) {
    summary = { rejected: error?.name ?? String(error) };
  }
  // A file's card, and whether the page's whole catalog lists the file it opens.
  const listed =
    subject.kind === "file"
      ? { listed: knownFiles.some((each) => each.path === subject.target.path) }
      : {};
  return { subject, known, summary, asked, ...listed };
}

/** A prefetch on a rest: the reads it made, the assets it loaded, and the answers it asked. */
async function prefetch(subject) {
  asked = [];
  assets = [];
  counterparts = [];
  await providers.get(subject.kind).prefetch(subject, { mb });
  await settle();
  return { subject, asked, assets, counterparts };
}

const commit = recorded.commit.revision;
const absent = recorded["commit absent"].revision;
const pull = (number, tab = "", file = "") => ({ kind: "pull", number, tab, file });
const stack = (number) => ({ kind: "stack", number, file: "" });
// A file's or folder's subject as the card makes one from the resolver's answer for a
// github.com link to it on the served branch (static/link-previews.js, `subject`): its target
// is the resolver's own, spelled for the page's source kind, and its path the one shown.
const viewTarget = (shown, directory) =>
  sandbox.MetabrowserRepositoryLinks.localize(
    `https://github.com/octo/demo/${directory ? "tree" : "blob"}/main/${encodeURI(shown)}`,
    // The repository the link names, whatever the page's own context says, so a page with
    // none still has the subject a page with one would give the link.
    {
      host: "github.com",
      owner: "octo",
      name: "demo",
      branch: "main",
      revision: "a".repeat(40),
      served_prefix: "",
    },
    { sourceKind },
  ).target;
const file = (shown, opens = "here") => ({
  kind: "file",
  path: shown,
  opens,
  target: viewTarget(shown, false),
});
const folder = (shown) => ({
  kind: "folder",
  path: shown,
  opens: "here",
  target: viewTarget(shown.replace(/\/$/, ""), true),
});

async function run() {
  const summaries = {};
  const prefetches = {};

  summaries["a pull request, open"] = await rest(pull(12));
  summaries["a draft"] = await rest(pull(13));
  // A read that fails is kept by no one, so the next rest reads again.
  failing.add("/api/plugin/github/pulls?q=14");
  summaries["a closed one, whose read fails"] = await rest(pull(14));
  summaries["the closed one, rested on again"] = await rest(pull(14));
  summaries["a merged one"] = await rest(pull(15));
  summaries["one the catalog does not hold"] = await rest(pull(99));
  summaries["the open one again"] = await rest(pull(12));
  summaries["a changed file in its Changes"] = await rest(pull(12, "files", "docs/guide.md"));
  // A catalog not yet whole may hold the number at the next rest: its answer of nothing is
  // not kept. The recorded answer for 99, as a catalog still filling gives it.
  const filling = "/api/plugin/github/pulls?q=98";
  pluginAnswers.set(filling, {
    ...recorded["pulls?q=99"],
    body: { ...recorded["pulls?q=99"].body, complete: false, refreshing: true },
  });
  summaries["one a catalog still filling does not hold"] = await rest(pull(98));
  summaries["the same, at the next rest"] = await rest(pull(98));
  // A kept summary is reused for as long as the Pulls tab waits between its reads, then
  // read again.
  now += 30_000;
  summaries["the open one, once its summary is too old to reuse"] = await rest(pull(12));

  summaries["a stack the snapshot holds"] = await rest(stack(286));
  summaries["another, from the same read"] = await rest(stack(290));
  summaries["one the snapshot does not hold"] = await rest(stack(300));
  now += 30_000;
  stacksAnswer = stackSnapshots.absent;
  summaries["a stack, once the read is too old to reuse"] = await rest(stack(286));
  // A snapshot being refreshed is reused for a second, as the Pulls tab's poller then waits.
  now += 30_000;
  stacksAnswer = {
    ...stackSnapshots.shared,
    body: { ...stackSnapshots.shared.body, refreshing: true },
  };
  summaries["a stack, from a snapshot being refreshed"] = await rest(stack(286));
  now += 1_000;
  stacksAnswer = stackSnapshots.shared;
  summaries["the same stack, a second later"] = await rest(stack(286));

  summaries["a commit the repository has"] = await rest({ kind: "commit", revision: commit });
  summaries["the same commit again"] = await rest({ kind: "commit", revision: commit });
  summaries["a commit it lacks"] = await rest({ kind: "commit", revision: absent });
  summaries["the missing commit again"] = await rest({ kind: "commit", revision: absent });
  // The card follows what the Commits panel keeps: once the panel lets it go, as its Refresh
  // and a fetch let go of what it knew is missing, the next rest asks the panel again.
  panel._internals.teardown();
  summaries["the missing commit, once the panel let go of what it knew"] = await rest({
    kind: "commit",
    revision: absent,
  });
  sandbox.MetabrowserGitPanel = undefined;
  summaries["a commit, before the Commits panel has loaded"] = await rest({
    kind: "commit",
    revision: commit,
  });
  sandbox.MetabrowserGitPanel = panel;

  summaries["a file the served tree holds"] = await rest(file("docs/guide.md"));
  summaries["the same file, opened in the served working tree"] = await rest(
    file("docs/guide.md", "working-tree"),
  );
  // Files the served folder opens and its whole catalog leaves out: a hidden one, a
  // gitignored one, and a symbolic link.
  for (const unlisted of unlistedFiles) {
    summaries[`a served file the catalog leaves out, ${unlisted}`] = await rest(file(unlisted));
  }
  summaries["a file the served folder lacks"] = await rest(file("docs/old-guide.md"));
  summaries["a name with a percent sign"] = await rest(file("notes/100%.md"));
  summaries["a folder the tree has totaled"] = await rest(folder("docs/"));
  summaries["the served root"] = await rest(folder(""));
  summaries["a folder it has not"] = await rest(folder("src/"));
  // A pin's inventory spells each path in the GitPath wire (static/git-path.js).
  sourceKind = "git_revision";
  knownFiles = catalogOf(["README.md", "docs/guide.md"].map(sandbox.MetabrowserGitPath.wire));
  summaries["a file of a pinned revision"] = await rest(file("docs/guide.md"));
  // A pin's catalog is its blobs alone, and a link with no closing slash is a file's link,
  // so its folder's, which the pin opens as a folder, is one the catalog lacks.
  summaries["a pinned revision's folder, linked with no closing slash"] = await rest(file("docs"));
  summaries["a file the pinned revision lacks"] = await rest(file("docs/old-guide.md"));
  knownFiles = catalogOf(servedFiles);
  sourceKind = "filesystem";

  summaries["the pull request list"] = await rest({ kind: "pulls" });
  summaries["an issue, open"] = await rest({ kind: "issue", number: 101 });
  summaries["an issue, completed"] = await rest({ kind: "issue", number: 102 });
  summaries["an issue, not planned"] = await rest({ kind: "issue", number: 103 });
  summaries["an issue link that names a cached pull request"] = await rest({
    kind: "issue",
    number: 15,
  });
  summaries["an issue the catalog does not hold"] = await rest({ kind: "issue", number: 999 });
  summaries["the open issue again"] = await rest({ kind: "issue", number: 101 });
  summaries["the issues list"] = await rest({ kind: "issues" });

  prefetches["a pull request"] = await prefetch(pull(12));
  prefetches["the same pull request again"] = await prefetch(pull(12, "files", "docs/guide.md"));
  prefetches["an issue"] = await prefetch({ kind: "issue", number: 101 });
  prefetches["the same issue again"] = await prefetch({ kind: "issue", number: 101 });
  prefetches["the issues list"] = await prefetch({ kind: "issues" });
  prefetches["a stack"] = await prefetch(stack(286));
  prefetches["a commit the repository has"] = await prefetch({ kind: "commit", revision: commit });
  prefetches["a commit it lacks"] = await prefetch({ kind: "commit", revision: absent });
  prefetches["a file"] = await prefetch(file("docs/guide.md"));
  prefetches["a folder"] = await prefetch(folder("docs/"));
  prefetches["the served root"] = await prefetch(folder(""));
  sourceKind = "git_revision";
  prefetches["a file of a pinned revision"] = await prefetch(file("docs/guide.md"));
  sourceKind = "filesystem";
  repository = null;
  prefetches["a file, on a page with no GitHub repository"] = await prefetch(file("README.md"));
  repository = { host: "github.com", owner: "octo", name: "demo" };
  prefetches["the pull request list"] = await prefetch({ kind: "pulls" });

  // A rest that starts a commit's card and its prefetch together reads its detail once.
  asked = [];
  assets = [];
  const together = { kind: "commit", revision: recorded["first commit"].revision };
  const [summary] = await Promise.all([
    providers.get("commit").summary(together, { mb }),
    providers.get("commit").prefetch(together, { mb }),
  ]);
  await settle();
  const sharedRest = { subject: together, summary, asked, assets };

  console.log(
    JSON.stringify(
      {
        provided,
        summaries,
        prefetches,
        "a commit's card and prefetch together": sharedRest,
        requests: requests.map((entry) => entry.line),
        aborted: requests.filter((entry) => entry.aborted).map((entry) => entry.line),
      },
      null,
      2,
    ),
  );
}

run().catch((error) => {
  console.error(error);
  process.exit(1);
});
